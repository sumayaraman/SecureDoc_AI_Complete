# SecureDoc AI — AI-Powered Document Intelligence System

Walkthrough video: https://youtu.be/17ZlcjraiNw

> **Repository Layout Note:** All application code lives inside the `securedoc-ai/` subfolder relative to the repository root (`securedoc-ai/backend`, `securedoc-ai/frontend`, `securedoc-ai/eval`, `securedoc-ai/docs`). All `cd securedoc-ai/...` commands below assume you start from the **repository root** (omit `securedoc-ai/` if you are already inside `securedoc-ai/`).

SecureDoc AI is a multi-tenant full-stack document intelligence platform for ingesting invoices and business spreadsheets across **PDF** (digital & scanned), **JPG**, **PNG**, **TIFF** (single & multi-frame), **XLSX** (multi-sheet & formula-aware), **XLS** (legacy binary Excel), **CSV**, and **ZIP** archives. It extracts structured invoice metadata and line items without fabricating missing fields, validates line-item and total arithmetic, flags duplicate documents, supports PDF-to-PDF and PDF-to-Excel cross-verification, indexes content for both **keyword** and **semantic** vector search (`all-MiniLM-L6-v2`), and provides manual review, inline correction, and job retry workflows.

---

## Architecture Overview

- **Backend (`securedoc-ai/backend/`)**: FastAPI, SQLAlchemy ORM (SQLite by default, PostgreSQL-compatible via `DATABASE_URL`), FastAPI `BackgroundTasks` worker, PyMuPDF (`fitz`), Pillow + NumPy OCR preprocessing, `pytesseract`, `openpyxl`, `xlrd`, `httpx` (OpenAI-compatible / Ollama LLM providers + explicit deterministic rule fallback), and `sentence-transformers` (`all-MiniLM-L6-v2`) embeddings.
- **Frontend (`securedoc-ai/frontend/`)**: Next.js App Router (TypeScript + Tailwind CSS) featuring drag-and-drop multi-file & ZIP upload, live background job polling & retry, document queue, invoice inspection & inline correction, keyword/semantic search, cross-document verification, analytics, and exportable reports.
- **Evaluation (`securedoc-ai/eval/`)**: Programmatic 30-document labeled synthetic dataset generator (`eval/generate_dataset.py`) and end-to-end evaluation harness (`eval/run_eval.py`) producing `eval/REPORT.md`.

Detailed diagrams and prompt records:
- [System Architecture](docs/architecture.md)
- [Database Schema & ER Diagram](docs/database.md)
- [System & Development Prompts](docs/prompts.md)
- [Evaluation Report](eval/REPORT.md)
- [Walkthrough Recording Script](docs/WALKTHROUGH_SCRIPT.md)

---

## Prerequisites & Setup

### 1. System Dependencies (Tesseract OCR)

OCR for scanned PDFs, PNG, JPG, and multi-frame TIFF images requires the **Tesseract OCR** system binary (`tesseract` on `PATH`, via `TESSERACT_CMD` in `backend/.env`, or in default Windows install folders):

- **Windows**: Install via [UB Mannheim Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) (e.g. `winget install UB-Mannheim.TesseractOCR`). Either add `C:\Program Files\Tesseract-OCR` to `PATH` or set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `backend/.env` (default Windows install paths are also auto-detected).
- **macOS**: `brew install tesseract`
- **Ubuntu / Debian**: `sudo apt-get update && sudo apt-get install -y tesseract-ocr`

Verify installation with `tesseract --version` (or `"C:\Program Files\Tesseract-OCR\tesseract.exe" --version` on Windows). When Tesseract is unavailable on the host, image and scanned-page OCR fails explicitly with `FAILED` and a diagnostic error message rather than returning fabricated text.

### 2. Backend Setup (`Python 3.11+` recommended; tested on `3.14`)

```bash
cd securedoc-ai/backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

### 3. Frontend Setup (`Node.js 18+`)

```bash
cd securedoc-ai/frontend
npm install
```

---

## Environment Variables

Configure `backend/.env` (never commit `.env` to git):

| Variable | Description | Default / Example |
| :--- | :--- | :--- |
| `DATABASE_URL` | SQLAlchemy connection string | `sqlite:///./securedoc.db` (or PostgreSQL URI) |
| `JWT_SECRET` | HMAC signing secret (required non-default in production) | `dev-only-change-this-secret` |
| `ENVIRONMENT` | `development` or `production` (gates demo user seeding & strict secrets) | `development` |
| `CORS_ORIGINS` | Comma-separated explicit allowed origins (no wildcards) | `http://localhost:3000,http://127.0.0.1:3000` |
| `STORAGE_DIR` | Local disk directory for streamed document uploads | `./storage` |
| `MAX_UPLOAD_MB` | Maximum allowed single upload / uncompressed ZIP size | `50` |
| `EMAIL_INBOUND_SECRET` | Shared secret header (`X-Inbound-Secret`) for `/api/documents/email-inbound` | *(empty disables inbound intake)* |
| `AI_PROVIDER` | Extraction provider: `rules`, `openai_compatible`, or `ollama` | `rules` |
| `AI_BASE_URL` | OpenAI-compatible API base URL | `https://api.openai.com/v1` |
| `AI_API_KEY` | API key for external LLM provider | *(unset)* |
| `AI_MODEL` | Model identifier when using `openai_compatible` or `ollama` | `gpt-4o-mini` / `llama3` |
| `OLLAMA_URL` | Local Ollama endpoint when `AI_PROVIDER=ollama` | `http://localhost:11434` |
| `TESSERACT_CMD` | Optional explicit path to `tesseract` executable (falls back to `PATH` and default Windows paths) | `C:\Program Files\Tesseract-OCR\tesseract.exe` |
| `HF_HOME` | Local cache directory for `all-MiniLM-L6-v2` weights | `backend/.hf_cache` |
| `HF_HUB_DISABLE_XET` | Avoid Xet transfer hangs in restricted environments | `1` |

Frontend (`frontend/.env.local`):

| Variable | Description | Default |
| :--- | :--- | :--- |
| `NEXT_PUBLIC_API_URL` | Backend FastAPI API base URL (must include `/api`) | `http://localhost:8000/api` |

---

## Running the Application

### Start Backend API

```bash
cd securedoc-ai/backend
# Windows PowerShell:
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
# macOS / Linux:
# ./.venv/bin/uvicorn app.main:app --reload --port 8000
```

Health check: `GET http://localhost:8000/health`

### Start Frontend Web App

```bash
cd securedoc-ai/frontend
npm run dev
```

Open `http://localhost:3000`, register a new organization account (`/register`), and upload documents from `/upload`.

### Production Frontend Build Check

```bash
cd securedoc-ai/frontend
npm run build
```

---

## Running Tests & Evaluation

### Automated `pytest` Suite

Covers multi-page digital PDFs, mixed scanned+digital PDFs, image preprocessing & OCR, multi-frame TIFFs, multi-sheet & uncached-formula `.xlsx`, legacy `.xls`, `.csv`, corrupted files, strict `null` extraction (mocked LLM + rules), validation arithmetic, duplicate detection, cross-verification, background lifecycle, manual correction + search reindexing, keyword & semantic search, tenant isolation, and upload security controls:

```bash
cd securedoc-ai/backend
.\.venv\Scripts\python.exe -m pytest -v
```

### 30-Document Labeled Evaluation

Generates 30 synthetic documents (PDF, multi-page PDF, noisy rotated PNG, TIFF, multi-frame TIFF, XLSX, multi-sheet XLSX, uncached-formula XLSX, XLS, CSV, corrupted PDF, non-invoice monitoring spreadsheet) and measures real per-field accuracy, line-item count match, status match rate, p50/p95 latency, success rate, and failure rate:

```bash
cd securedoc-ai/backend
.\.venv\Scripts\python.exe ..\eval\run_eval.py
```

Results are written to [eval/REPORT.md](eval/REPORT.md) (baseline pre-OCR report archived at [eval/REPORT_before_ocr.md](eval/REPORT_before_ocr.md)).

### Latest Measured Results (Tesseract 5.4.0 — Rules vs. gemini-3.5-flash-lite, 2026-12-18)

- **Automated Backend Suite (`pytest -v`)**: `16 passed` (61.40s; unit OCR/LLM calls mocked where appropriate)
- **Production Frontend Build (`npm run build`)**: `0` errors across all 16 Next.js routes
- **30-Document Synthetic Evaluation (`eval/run_eval.py`, Tesseract 5.4.0)**:
  - **Rules (`AI_PROVIDER=rules`)**: `96.7%` non-`FAILED` (`29/30`), `3.3%` `FAILED` (`1/30`), `80.0%` expected-status match (`24/30`), latency `p50 = 163.63 ms`, `p95 = 658.99 ms`, `mean = 3651.45 ms`, line-item match `88.0%` (`22/25`), `supplier_name` `84.0%` (`21/25`), hallucination rate `9.1%` (`1/11` absent GT fields)
  - **LLM (`openai_compatible` / `gemini-3.5-flash-lite`)**: `96.7%` non-`FAILED` (`29/30`), `3.3%` `FAILED` (`1/30`), `80.0%` expected-status match (`24/30`), latency `p50 = 1066.5 ms`, `p95 = 5038.17 ms`, `mean = 2620.24 ms`, line-item match `92.0%` (`23/25`), `supplier_name` `88.0%` (`22/25`), `currency` `88.0%` (`22/25`), hallucination rate `0.0%` (`0/11` absent GT fields), `17` LLM calls (`14` openai_compatible, `3` HTTP/provider fallbacks to `rules_fallback`, `0` invalid JSON)

---

## Key Design Decisions

1. **Strict Zero-Fabrication Extraction (`null` over guesses)**: Neither the LLM prompt (`SCHEMA_HINT`) nor rule/spreadsheet fallbacks substitute today's date, filenames as invoice numbers, placeholder vendor names, default currencies, or `0.0` for missing fields. Ambiguous fields populate `uncertain_fields` and trigger `NEEDS_REVIEW`.
2. **Real Asynchronous Background Processing**: `POST /api/documents/upload` streams uploads to disk in 1 MB chunks, inserts a `Document` and `ProcessingJob(QUEUED)` row immediately, records state transitions (`QUEUED` -> `PROCESSING` -> `COMPLETED`/`NEEDS_REVIEW`/`DUPLICATE`/`UNSUPPORTED`/`FAILED`) in `processing_history`, and processes OCR/LLM/validation in a fresh background DB session.
3. **Chunked Page-by-Page Processing**: PDFs are read incrementally page by page (running OCR only on pages lacking a text layer), and long texts (>30k chars) are chunked and merged rather than truncated at fixed limits.
4. **Unified Hybrid Search**: Reindexing on pipeline completion and invoice correction (`PATCH /api/invoices/{id}`) builds normalized chunk embeddings via `sentence-transformers` (`all-MiniLM-L6-v2`) with deterministic hashed 3-gram projection fallback if weights are unreachable offline.
5. **Conservative Spreadsheet Handling**: Every worksheet in `.xlsx`, `.xls`, and `.csv` files is inspected using invoice-likelihood signals (`invoice`, `vendor`, `qty`, `unit price`, `tax`, `total`, etc.) before duplicate checking. Non-invoice datasets return `UNSUPPORTED`. `.xlsx` files containing uncached formula cells (`None` under `data_only=True`) are flagged for human review rather than evaluated dynamically.

---

## Security Notes

- **Upload Hardening**: Validates extensions and magic bytes, rejects arbitrary `application/octet-stream` executables, enforces `MAX_UPLOAD_MB`, rejects ZIP path traversal (`..` / absolute paths) and ZIP bombs exceeding uncompressed limits.
- **Tenant Isolation**: Every document, invoice, job, search query, and cross-verify operation scopes queries by `organization_id` derived from the verified Bearer token.
- **CORS & Headers**: Explicit origin list only (`CORS_ORIGINS`); no wildcard regex with `allow_credentials=True`; security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`) applied via middleware.
- **Authentication & Production Guardrails**: `scrypt` per-user salted password hashes; startup refuses default `JWT_SECRET` when `ENVIRONMENT=production`; demo account seeding is disabled in production; `POST /api/documents/email-inbound` requires `X-Inbound-Secret`.

---

## Known Limitations

- **Synthetic & Small Evaluation Dataset (30 docs):** All 30 test documents in `eval/` are programmatically generated synthetic fixtures (ReportLab PDFs, Pillow PNG/TIFF, OpenPyXL XLSX, XLWT XLS, CSV); real-world noisy vendor layouts and handwriting are not represented.
- **Why 3 Tiny-Bitmap Scans Became `UNSUPPORTED`:** Under real Tesseract OCR, `scan_noisy_01.png`, `scan_noisy_02.png`, and `scan_single_01.tiff` (rendered with Pillow's tiny default bitmap font plus rotation/Gaussian blur) produced heavily degraded OCR strings lacking enough intact invoice keywords for `classify_document()`, so they were conservatively rejected as `UNSUPPORTED` rather than fabricating fields (`scan_noisy_03.png`, `scan_noisy_04.png`, and `scan_multiframe_02.tiff` extracted partial invoice data and routed to `NEEDS_REVIEW`).
- **Status Exact Match Is `80.0%`, Not `96.7%`:** `96.7%` (`29/30`) measures only the non-`FAILED` processing success rate (up from `76.7%` / `23/30` before Tesseract). The expected-status exact-match rate (`actual_status == expected_status`) is `80.0%` (`24/30`) in both runs.
- **Provider & Model Used per Run:** `eval/REPORT_before_ocr.md` ran with `AI_PROVIDER=rules` without Tesseract (`76.7%` non-`FAILED`); `eval/REPORT.md` compares `AI_PROVIDER=rules` (`supplier_name` `21/25 = 84.0%`, `1/11` hallucinated absent field) against `AI_PROVIDER=openai_compatible` (`AI_MODEL=gemini-3.5-flash-lite`, `supplier_name` `22/25 = 88.0%`, `line_item_count_match` `23/25 = 92.0%`, `0/11` hallucinations across `17` LLM calls with `3` `rules_fallback` events and `0` invalid JSON responses), both using Tesseract OCR 5.4.0 and `all-MiniLM-L6-v2` embeddings. During the LLM evaluation run, 3 PDFs (`pdf_multipage_01.pdf`, `pdf_multipage_02.pdf`, `pdf_mismatch_01.pdf`) also logged a Windows PyTorch `DefaultCPUAllocator: not enough memory` error during post-extraction embedding indexing.
- **Tesseract OCR System Dependency:** Live OCR for scanned PDFs, PNG, JPG, and TIFF files requires the `tesseract` binary (`TESSERACT_CMD`, `PATH`, or default Windows install folders); without it, scanned documents explicitly return `FAILED`.
- **Assistant Endpoint Is Keyword-Based, Not RAG:** `/api/assistant/query` (`/assistant`) routes queries via SQL summaries and keyword matching rather than RAG over `document_embeddings`.
- **Auth Uses HMAC Tokens, Not `PyJWT`:** `app/security/auth.py` signs compact HMAC-SHA256 base64 tokens rather than standard `PyJWT` tokens despite `PyJWT` appearing in `requirements.txt`.
- **In-Process Rate Limiter & Background Worker:** Rate limiting uses process-local memory and background jobs execute via FastAPI `BackgroundTasks` rather than a distributed queue.
- **Scale:** A 1000-page digital text PDF (`0.52 MB`, `2000` line items) was verified end-to-end via `eval/stress_test.py` (`AI_PROVIDER=rules`: `3.52 s`, `283.95 pages/sec`, `135.18 MB` peak RSS, `/health` max `188.73 ms`, final status `NEEDS_REVIEW`). A 1000-page scanned PDF (OCR on every page) was not tested and would be substantially slower and more CPU/memory-intensive. `MAX_UPLOAD_MB` (default `50`) must still be raised for files over `50 MB`.
- **Deployment:** The application was demonstrated locally (see the walkthrough video); it is not deployed to a live host.

---

## Future Work (Explicitly Out of Scope for Current Milestone)

The following capabilities exist only as partial/inherited stubs or design placeholders and were intentionally excluded from the core assessment scope:
- ERP accounting integrations & outbound sync workers (QuickBooks, Xero, SAP, NetSuite)
- Outbound webhook delivery & retry dispatchers
- Multi-tier automated approval workflow rules
- Live inbound email server / IMAP/SMTP polling
- Vendor price-anomaly & bank-account fraud detection engine
- Alembic database migration scripts
- Redis + Celery distributed worker queue and `pgvector` native indexing
- Upgrading auth tokens to `PyJWT` and connecting `/api/assistant/query` to full LLM+RAG retrieval

---

## AI-Assistance Disclosure

This repository builds upon an earlier project (**SecureDoc AI**), substantially refactored and extended to meet the AI-Powered Document Intelligence System specification. Claude (Anthropic) was used to plan the work, draft the agent prompts, and review audit reports. AI coding assistance (Google DeepMind Antigravity) was used to audit the inherited codebase, implement multi-format document/OCR/spreadsheet pipelines, eliminate fabricated defaults, add background job tracking/retry/search/cross-verification APIs, wire the Next.js UI, author the `pytest` suite and 30-document synthetic evaluation harness, and draft architecture/database/prompt documentation. All automated tests, builds, and evaluation metrics reported in this repository were directly executed against the actual codebase without fabricated numbers.