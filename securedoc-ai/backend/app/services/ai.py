import json, os, re
from typing import Any, Protocol
from app.services.extractor import parse_invoice

SCHEMA_HINT = '''Return ONLY valid JSON with keys: invoice_number, invoice_date, due_date, supplier_name, customer_name, subtotal, discount, tax, total, currency, confidence, uncertain_fields, items.
- items is an array of {description, quantity, unit_price, total}.
- STRICT RULE: Return null for ANY field not explicitly present in the document text.
- NEVER guess, invent values, substitute today's date, use the filename as invoice_number, invent a currency, or replace a missing numeric field with 0.0.
- List any ambiguous or low-confidence field names in uncertain_fields (array of strings).
- confidence is 0-100.'''


def chunk_text(text: str, max_chars: int = 30000, overlap: int = 800) -> list[str]:
    """Split long extracted text into overlapping line-aligned chunks for LLM processing."""
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            nl = text.rfind('\n', start + max_chars // 2, end)
            if nl > start:
                end = nl + 1
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    return chunks


def merge_chunk_results(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge structured extraction results across multiple document chunks without inventing missing fields."""
    if len(results) == 1:
        return results[0]
    merged: dict[str, Any] = {
        'invoice_number': None,
        'invoice_date': None,
        'due_date': None,
        'supplier_name': None,
        'customer_name': None,
        'subtotal': None,
        'discount': None,
        'tax': None,
        'total': None,
        'currency': None,
        'confidence': 0.0,
        'uncertain_fields': [],
        'items': [],
        'extraction_method': results[0].get('extraction_method', 'llm'),
    }
    seen_items: set[tuple[str, float, float, float]] = set()
    confidences: list[float] = []
    uncertain: set[str] = set()

    for idx, r in enumerate(results):
        for key in ('invoice_number', 'invoice_date', 'due_date', 'supplier_name', 'customer_name', 'currency'):
            if merged[key] is None and r.get(key) is not None:
                merged[key] = r.get(key)
        # Prefer totals from later/final chunks where grand summaries usually reside
        for num_key in ('subtotal', 'discount', 'tax', 'total'):
            if r.get(num_key) is not None:
                merged[num_key] = r.get(num_key)
        for it in r.get('items') or []:
            sig = (
                str(it.get('description', '')).strip().lower(),
                float(it.get('quantity') or 0),
                float(it.get('unit_price') or 0),
                float(it.get('total') or 0),
            )
            if sig not in seen_items:
                seen_items.add(sig)
                merged['items'].append(it)
        if r.get('confidence') is not None:
            confidences.append(float(r['confidence']))
        for u in r.get('uncertain_fields') or []:
            uncertain.add(str(u))

    merged['confidence'] = round(sum(confidences) / len(confidences), 1) if confidences else 0.0
    # Clear uncertain flags for fields resolved in another chunk
    for key in ('invoice_number', 'invoice_date', 'supplier_name', 'customer_name', 'subtotal', 'tax', 'total', 'currency'):
        if merged[key] is not None and key in uncertain and len(results) > 1:
            uncertain.discard(key)
    merged['uncertain_fields'] = sorted(uncertain)
    return merged


class AIProvider(Protocol):
    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]: ...


class RuleProvider:
    """Deterministic regex-based invoice parser used as fallback when no LLM is configured."""

    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]:
        """Extract invoice fields using regex heuristics."""
        res = parse_invoice(text, filename)
        res['extraction_method'] = 'rules'
        return res


def build_chat_completions_url(base_url: str | None) -> str:
    """Normalize an OpenAI-compatible base URL without duplicating /chat/completions."""
    base = (base_url or 'https://api.openai.com/v1').strip().rstrip('/')
    if not base:
        base = 'https://api.openai.com/v1'
    if base.endswith('/chat/completions'):
        return base
    return f'{base}/chat/completions'


def parse_llm_json(content: str) -> dict[str, Any]:
    """Extract and parse a JSON object from raw or markdown-fenced LLM output."""
    cleaned = (content or '').strip()
    if cleaned.startswith('```'):
        cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned, flags=re.I)
        cleaned = re.sub(r'\s*```$', '', cleaned).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start:end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError('LLM response did not contain a valid JSON object')


class OpenAICompatibleProvider:
    """LLM-based invoice extractor using OpenAI-compatible chat completions API with chunking."""

    async def _extract_chunk(self, chunk: str, filename: str, chunk_idx: int, total_chunks: int) -> dict[str, Any]:
        """Call OpenAI-compatible chat completion API for a single text chunk."""
        import httpx
        endpoint = build_chat_completions_url(os.getenv('AI_BASE_URL'))
        key = os.getenv('AI_API_KEY', '')
        model = os.getenv('AI_MODEL', 'gpt-4o-mini')
        if not key:
            raise RuntimeError('AI_API_KEY is not configured')
        prompt = f"{SCHEMA_HINT}\nFilename: {filename} (Chunk {chunk_idx}/{total_chunks})\nInvoice text:\n{chunk}"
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
            r = await client.post(endpoint, headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
        content = data['choices'][0]['message']['content']
        result = parse_llm_json(content)
        result.setdefault('items', [])
        result.setdefault('uncertain_fields', [])
        result.setdefault('confidence', 0)
        result['extraction_method'] = 'openai_compatible'
        return result

    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]:
        """Extract invoice JSON across all document chunks and merge."""
        chunks = chunk_text(text)
        chunk_results = [await self._extract_chunk(c, filename, i, len(chunks)) for i, c in enumerate(chunks, 1)]
        return merge_chunk_results(chunk_results)


class OllamaProvider:
    """LLM-based invoice extractor using a local Ollama server with chunking."""

    async def _extract_chunk(self, chunk: str, filename: str, chunk_idx: int, total_chunks: int) -> dict[str, Any]:
        """Call Ollama chat API for a single text chunk."""
        import httpx
        url = os.getenv('OLLAMA_URL', 'http://localhost:11434').rstrip('/') + '/api/chat'
        model = os.getenv('AI_MODEL', 'llama3.2')
        prompt = f"{SCHEMA_HINT}\nFilename: {filename} (Chunk {chunk_idx}/{total_chunks})\nInvoice text:\n{chunk}"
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
        result = parse_llm_json(data['message']['content'])
        result.setdefault('items', [])
        result.setdefault('uncertain_fields', [])
        result.setdefault('confidence', 0)
        result['extraction_method'] = 'ollama'
        return result

    async def extract_invoice(self, text: str, filename: str) -> dict[str, Any]:
        """Extract invoice JSON across all document chunks and merge."""
        chunks = chunk_text(text)
        chunk_results = [await self._extract_chunk(c, filename, i, len(chunks)) for i, c in enumerate(chunks, 1)]
        return merge_chunk_results(chunk_results)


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
