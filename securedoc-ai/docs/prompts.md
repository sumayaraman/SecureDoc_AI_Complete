# Prompts Documentation

This document records:
1. **Runtime System Prompts** executed inside the SecureDoc AI extraction service (`backend/app/services/ai.py`).
2. **Development & Audit Prompt Summary** used with AI coding assistance while refactoring the system.

---

## 1. Runtime LLM Extraction Prompts (`backend/app/services/ai.py`)

Both `OpenAICompatibleProvider` and `OllamaProvider` use the exact same system prompt, schema instruction (`SCHEMA_HINT`), and per-chunk user prompt structure.

### System Prompt

```text
You extract structured invoice data accurately. Never invent missing fields; use null.
```

### Schema & Strict Anti-Fabrication Instruction (`SCHEMA_HINT`)

```text
Return ONLY valid JSON with keys: invoice_number, invoice_date, due_date, supplier_name, customer_name, subtotal, discount, tax, total, currency, confidence, uncertain_fields, items.
- items is an array of {description, quantity, unit_price, total}.
- STRICT RULE: Return null for ANY field not explicitly present in the document text.
- NEVER guess, invent values, substitute today's date, use the filename as invoice_number, invent a currency, or replace a missing numeric field with 0.0.
- List any ambiguous or low-confidence field names in uncertain_fields (array of strings).
- confidence is 0-100.
```

### User Prompt Template (Chunked Execution)

For documents exceeding `30,000` characters (`chunk_text`), text is split cleanly into overlapping windows rather than truncated, and each chunk is sent with:

```python
f"{SCHEMA_HINT}\nFilename: {filename} (Chunk {chunk_idx}/{total_chunks})\nInvoice text:\n{chunk}"
```

Chunk outputs are merged conservatively by `merge_chunk_results` (preserving the first non-null header fields, preferring the final summary totals, concatenating unique line items, and combining `uncertain_fields`).

If the configured LLM provider is unreachable, returns invalid JSON, or `AI_PROVIDER=rules`, SecureDoc AI records `extraction_method` transparently (`llm`, `rules`, or `rules_fallback`) and falls back to `RuleProvider`.

---

## 2. Summary of AI-Assisted Development Prompts

AI assistance was used across a phased refactoring plan starting from an earlier SecureDoc AI codebase:

1. **Codebase Audit Prompt**: Read-only inspection of backend and frontend against the 7-task take-home specification to surface async/event-loop bypass bugs, hardcoded defaults, missing formats, security gaps, and faked UI states.
2. **Phase 1 — Foundation & Honest Extraction**: Restored broken/stubbed frontend clients, removed Next.js build error suppression, eliminated fabricated extraction defaults (`today's date`, filename-as-invoice-number, `Unknown Vendor`, `0.0`), fixed async LLM invocation, added `customer_name` + `uncertain_fields`, and hardened CORS/upload/inbound-secret validation.
3. **Phase 2 — Multi-Format Ingestion Pipelines**: Added multi-frame TIFF OCR, per-page OCR fallback inside PDFs, grayscale/contrast/deskew/Otsu image preprocessing, legacy `.xls` (`xlrd`) and `.csv` parsing, all-sheet `.xlsx` extraction with uncached-formula detection, streaming chunked uploads, and explicit `FAILED` handling for corrupted files.
4. **Phase 3 — Background Processing, Validation & Corrections**: Switched uploads to asynchronous `BackgroundTasks` returning `QUEUED`, added `processing_history` timeline tracking, failed job retry and document reprocess endpoints, arithmetic + missing-field + duplicate validation, `PATCH /api/invoices/{id}` with correction audit logs, and PDF-PDF / PDF-Excel cross-verification.
5. **Phase 4 — Hybrid Keyword & Semantic Search**: Added `document_embeddings` storage, `all-MiniLM-L6-v2` chunk indexing (with offline fallback), reindexing on pipeline completion and manual corrections, and `GET /api/search?mode=keyword|semantic`.
6. **Phase 5 — Frontend Wiring**: Connected upload queue polling/retry, ZIP batch handling, real documents/analytics APIs, editable line items & validation display, dedicated keyword/semantic search page, and cross-verify comparison view.
7. **Phase 6 & 7 — Testing, Evaluation & Documentation**: Built the 13-test `pytest` suite, generated a 30-document multi-format synthetic dataset + real-pipeline evaluation runner (`eval/REPORT.md`), and wrote architecture/database/prompt documentation with explicit disclosure of limitations.
