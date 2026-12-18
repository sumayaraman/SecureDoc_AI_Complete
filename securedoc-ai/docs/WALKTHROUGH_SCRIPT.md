# SecureDoc AI — Walkthrough Recording Script (6–8 Minutes)

**Target Duration:** ~7 minutes  
**Verified Baseline:** FastAPI (`127.0.0.1:8000`) + Next.js (`127.0.0.1:3000`), Tesseract OCR `5.4.0` configured via `backend/.env`, `AI_PROVIDER=rules` fallback active.

---

## Pre-Recording Setup (Before Pressing Record)

Start both servers cleanly from the repository root:

```powershell
# Terminal 1 — Backend API
cd securedoc-ai/backend
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Frontend UI
cd securedoc-ai/frontend
npm run dev
```

Confirm sample files are ready under `securedoc-ai/eval/dataset/files/`:
- `pdf_clean_01.pdf` (valid digital PDF invoice)
- `pdf_mismatch_01.pdf` (invoice with intentional total mismatch)
- `scan_noisy_03.png` (scanned PNG run through live Tesseract OCR)
- `scan_multiframe_02.tiff` (multi-frame TIFF invoice)
- `xlsx_multisheet_03.xlsx` (multi-sheet Excel invoice)
- `legacy_01.xls` (legacy `.xls` binary workbook)
- `invoice_csv_01.csv` (`.csv` invoice)
- `corrupt_01.pdf` (deliberately corrupted PDF)
- `monitoring_non_invoice.xlsx` (non-invoice website monitoring spreadsheet)

---

## Segment 1 — Introduction & Architecture (`0:00 – 0:45`)

- **On screen:** Open `securedoc-ai/README.md` and `securedoc-ai/docs/architecture.md` (Mermaid diagram).
- **What to say:**
  - Introduce **SecureDoc AI** as a multi-tenant document intelligence platform handling PDFs, images (`PNG`/`JPG`/`TIFF`), spreadsheets (`XLSX`/`XLS`/`CSV`), and `ZIP` batches.
  - Highlight the three core guarantees: asynchronous `BackgroundTasks` job queue, strict zero-fabrication extraction (`null` over guesses), and unified keyword + semantic (`all-MiniLM-L6-v2`) search.

---

## Segment 2 — Workspace Registration & Clean Auth (`0:45 – 1:15`)

- **On screen:** Navigate to `http://127.0.0.1:3000/login` -> click **Create an account** (`/register`).
- **What to say:**
  - Point out that login inputs have no pre-filled demo credentials and production mode disables demo account seeding.
  - Register a fresh organization workspace and land on `/dashboard`.

---

## Segment 3 — Multi-Format Upload, Polling & Failure Handling (`1:15 – 3:00`)

- **On screen:** Go to `http://127.0.0.1:3000/upload`.
- **Action:** Upload this batch of files from `securedoc-ai/eval/dataset/files/`:
  1. `pdf_clean_01.pdf` -> watch live polling move `QUEUED` -> `PROCESSING` -> **`PROCESSED`** (`INV-2026-101`, total `$440.00`, 2 line items).
  2. `xlsx_multisheet_03.xlsx`, `legacy_01.xls`, and `invoice_csv_01.csv` -> show all three normalize into the same invoice schema (`PROCESSED`).
  3. `scan_noisy_03.png` and `scan_multiframe_02.tiff` -> show live Tesseract OCR preprocessing & extraction routing honestly to **`NEEDS_REVIEW`** with `null` where OCR text is incomplete.
  4. `monitoring_non_invoice.xlsx` -> show **`UNSUPPORTED`** (`"This spreadsheet could be opened successfully, but we couldn't identify it as an invoice."`).
  5. `corrupt_01.pdf` -> show **`FAILED`** (`"Unable to open PDF file (corrupted or encrypted)."` with zero temp file paths or stack traces leaked), then click **Retry** to confirm failed-job reprocessing (`POST /api/processing-jobs/{id}/retry`).

---

## Segment 4 — Invoice Inspection, Line-Item Correction & Cross-Verify (`3:00 – 4:45`)

- **On screen:** Open `/documents` and navigate to `pdf_mismatch_01.pdf` (`/invoices/{id}`).
- **Action:**
  1. Show why `pdf_mismatch_01.pdf` is `NEEDS_REVIEW` (`Grand Total: $250.00` vs line-item subtotal `$100.00` + tax `$10.00`).
  2. Edit the total to `110.0` and update the line item description to `Calibrated Sensor Kit`, then save (`PATCH /api/invoices/{id}`).
  3. Show validation re-running automatically -> status updates to **`PROCESSED`** and `CorrectionHistory` records the audit diff.
  4. Open `/cross-verify`, select `pdf_clean_01.pdf` and `xlsx_multisheet_03.xlsx`, and run **Cross-Verify** (`POST /api/invoices/cross-verify`) to inspect structured field/line-item mismatch comparisons.

---

## Segment 5 — Keyword & Semantic Vector Search (`4:45 – 5:45`)

- **On screen:** Navigate to `/search` (or use the top header search bar).
- **Action:**
  1. Run a **Keyword** search for `Calibrated` (`GET /api/search?mode=keyword&q=Calibrated`) -> shows `INV-MIS-1`, proving manual `PATCH` corrections automatically reindex search.
  2. Toggle to **Semantic** mode and query `calibrated hardware sensor kit` (`GET /api/search?mode=semantic`) -> shows ranked cosine-similarity scores produced by `all-MiniLM-L6-v2`.

---

## Segment 6 — Tests, 30-Document Evaluation & Honest Limitations (`5:45 – 7:00`)

- **On screen:** Terminal + `securedoc-ai/eval/REPORT.md`.
- **Commands to show:**

```powershell
cd securedoc-ai/backend
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe ..\eval\run_eval.py
```

- **What to say:**
  - Show all `14 passed` tests in `pytest -v`.
  - Walk through `eval/REPORT.md`: **96.7% (`29/30`)** non-`FAILED` rate after enabling Tesseract `5.4.0` (vs `76.7%` pre-OCR), **80.0% (`24/30`)** expected-status exact-match rate, and `p50 = 122.84 ms` / `p95 = 455.29 ms` latency.
  - Conclude honestly with known limitations: synthetic 30-doc benchmark evaluated under `AI_PROVIDER=rules` (no live external LLM key), 3 tiny-bitmap rotated PNG/TIFF scans classified `UNSUPPORTED`, keyword-based `/assistant` endpoint, and compact HMAC tokens in `auth.py`.
