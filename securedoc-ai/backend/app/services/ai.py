import json, os
from typing import Any, Protocol
from app.services.extractor import parse_invoice

SCHEMA_HINT = '''Return ONLY valid JSON with keys: invoice_number, invoice_date, due_date, supplier_name, customer_name, subtotal, discount, tax, total, currency, confidence, uncertain_fields, items.
- items is an array of {description, quantity, unit_price, total}.
- STRICT RULE: Return null for ANY field not explicitly present in the document text.
- NEVER guess, invent values, substitute today's date, use the filename as invoice_number, invent a currency, or replace a missing numeric field with 0.0.
- List any ambiguous or low-confidence field names in uncertain_fields (array of strings).
- confidence is 0-100.'''


class AIProvider(Protocol):
    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]: ...


class RuleProvider:
    """Deterministic regex-based invoice parser used as fallback when no LLM is configured."""

    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]:
        """Extract invoice fields using regex heuristics."""
        res = parse_invoice(text, filename)
        res['extraction_method'] = 'rules'
        return res


class OpenAICompatibleProvider:
    """LLM-based invoice extractor using OpenAI-compatible chat completions API."""

    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]:
        """Extract invoice JSON from text using an OpenAI-compatible endpoint."""
        import httpx
        base = os.getenv('AI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
        key = os.getenv('AI_API_KEY', '')
        model = os.getenv('AI_MODEL', 'gpt-4o-mini')
        if not key:
            raise RuntimeError('AI_API_KEY is not configured')
        prompt = f"{SCHEMA_HINT}\nFilename: {filename}\nInvoice text:\n{text[:120000]}"
        headers = {'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'}
        payload = {
            'model': model,
            'temperature': 0,
            'messages': [
                {'role': 'system', 'content': 'You extract structured invoice data accurately. Never invent missing fields; use null.'},
                {'role': 'user', 'content': prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(f'{base}/chat/completions', headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
        content = data['choices'][0]['message']['content'].strip().replace('```json', '').replace('```', '').strip()
        result = json.loads(content)
        result.setdefault('items', [])
        result.setdefault('uncertain_fields', [])
        result.setdefault('confidence', 0)
        result['extraction_method'] = 'openai_compatible'
        return result


class OllamaProvider:
    """LLM-based invoice extractor using a local Ollama server."""

    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]:
        """Extract invoice JSON from text using Ollama chat endpoint."""
        import httpx
        url = os.getenv('OLLAMA_URL', 'http://localhost:11434').rstrip('/') + '/api/chat'
        model = os.getenv('AI_MODEL', 'llama3.2')
        prompt = f"{SCHEMA_HINT}\nFilename: {filename}\nInvoice text:\n{text[:120000]}"
        payload = {
            'model': model,
            'stream': False,
            'format': 'json',
            'messages': [
                {'role': 'system', 'content': 'You extract structured invoice data accurately. Never invent missing fields; use null.'},
                {'role': 'user', 'content': prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(url, json=payload)
            r.raise_for_status()
            data = r.json()
        result = json.loads(data['message']['content'])
        result.setdefault('items', [])
        result.setdefault('uncertain_fields', [])
        result.setdefault('confidence', 0)
        result['extraction_method'] = 'ollama'
        return result


class AIService:
    """Provider-independent invoice extraction facade with explicit rule-based fallback."""

    def __init__(self, provider: AIProvider | None = None):
        """Initialize configured AI provider or fall back to RuleProvider."""
        self.provider_name = os.getenv('AI_PROVIDER', 'rules').lower()
        if provider:
            self.provider = provider
        elif self.provider_name == 'ollama':
            self.provider = OllamaProvider()
        elif self.provider_name in ('openai', 'openai_compatible'):
            self.provider = OpenAICompatibleProvider()
        else:
            self.provider = RuleProvider()

    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]:
        """Run configured extraction provider, falling back explicitly to rules on provider error."""
        try:
            res = await self.provider.extract_invoice(text, filename)
            res.setdefault('extraction_method', self.provider_name)
            return res
        except Exception as exc:
            if isinstance(self.provider, RuleProvider):
                raise
            fallback = parse_invoice(text, filename)
            fallback['extraction_method'] = 'rules_fallback'
            fallback['extraction_fallback_reason'] = str(exc)[:200]
            return fallback
