# System Architecture

SecureDoc AI separates ingestion, multi-format extraction, LLM/rule structuring, validation, indexing, and UI presentation into distinct layers while keeping background processing responsive and database-backed.

```mermaid
flowchart TB
    subgraph Client["Next.js 14 Frontend (App Router)"]
        UI_Up["/upload\nMulti-file & ZIP Queue + Polling"]
        UI_Doc["/documents\nQueue & Reprocess"]
        UI_Inv["/invoices & /invoices/[id]\nInspection, Line-Item Edit, Review"]
        UI_Search["/search\nKeyword & Semantic Toggle"]
        UI_CV["/cross-verify\nPDF-PDF & PDF-Excel Diff"]
    end

    subgraph API["FastAPI Backend (/api)"]
        Auth["Bearer Auth & Tenant Context\n(HMAC-SHA256 + scrypt)"]
        UploadEP["POST /documents/upload\n(Stream 1MB chunks, Magic Bytes, ZIP guard)"]
        StatusEP["GET /documents/{id}/status\nGET /processing-jobs/{id}"]
        RetryEP["POST /processing-jobs/{id}/retry\nPOST /documents/{id}/reprocess"]
        InvEP["PATCH /invoices/{id}\nPOST /invoices/cross-verify"]
        SearchEP["GET /api/search?mode=keyword|semantic"]
    end

    subgraph Worker["Background Pipeline (FastAPI BackgroundTasks)"]
        direction TB
        PipeSel{"Format Router"}
        PDFPipe["PDF Pipeline (PyMuPDF)\nPage-by-page text + per-page OCR fallback"]
        ImgPipe["Image / Multi-frame TIFF Pipeline\nGrayscale -> Contrast -> Deskew -> Otsu -> Tesseract"]
        XlsPipe["Spreadsheet Pipeline (.xlsx, .xls, .csv)\nAll sheets, uncached formulas, invoice detector"]
        LLM["AIService\nOpenAI-Compatible / Ollama (Chunked >30k)\nExplicit fallback: RuleProvider"]
        Val["Validation Engine\nMissing fields, line math, totals, file/inv duplicates"]
        Embed["Semantic Indexer\nSentenceTransformer all-MiniLM-L6-v2"]
    end

    subgraph Storage["Persistence Layer"]
        Disk["Local File Storage\n(STORAGE_DIR)"]
        DB[("SQLite (WAL) / PostgreSQL\nDocuments, Invoices, Items,\nJobs, History, Corrections, Embeddings")]
    end

    Client -->|HTTPS + Bearer JWT| API
    UploadEP -->|Stream File| Disk
    UploadEP -->|Create Document + Job=QUEUED| DB
    UploadEP -->|Enqueue| Worker

    PipeSel -->|".pdf"| PDFPipe
    PipeSel -->|".png .jpg .tiff"| ImgPipe
    PipeSel -->|".xlsx .xls .csv"| XlsPipe

    PDFPipe --> LLM
    ImgPipe --> LLM
    XlsPipe --> LLM

    LLM --> Val
    Val -->|Persist Invoice, Validation, History| DB
    Val --> Embed
    Embed -->|Store L2 Vectors| DB

    InvEP -->|Revalidate + CorrectionHistory| DB
    InvEP -->|Reindex| Embed
    StatusEP -->|Read Status & Progress| DB
    RetryEP -->|Re-enqueue| Worker
    SearchEP -->|SQL LIKE / Cosine Similarity| DB
```

## Request & Background Lifecycle

1. **Upload Ingestion**: `POST /api/documents/upload` verifies extension, declared MIME type, magic bytes, and uncompressed ZIP limits, streaming bytes in 1 MB chunks to `STORAGE_DIR`.
2. **Immediate Queue Response**: A `documents` row (`UPLOADED`) and `processing_jobs` row (`QUEUED`, stage `UPLOADED`, progress `0`) are committed immediately, returning HTTP `200` with `document_id` and `processing_job_id` (or `BATCH_QUEUED` items for ZIP archives).
3. **Background Execution**: A fresh SQLAlchemy session executes extraction, writes incremental `processing_history` checkpoints (`15%` reading, `45%` extracted, `70%` AI/rule structuring, `85%` validation, `95%` embedding index, `100%` terminal status).
4. **Terminal States**:
   - `PROCESSED`: Valid invoice math, required fields present, no duplicate conflict.
   - `NEEDS_REVIEW`: Missing required fields, arithmetic mismatch, uncached Excel formula cells, or `uncertain_fields` flagged.
   - `DUPLICATE`: Matching `file_hash` or `(invoice_number, vendor_name)` within the same organization.
   - `UNSUPPORTED`: Readable non-invoice document/spreadsheet (e.g., monitoring dataset).
   - `FAILED`: Corrupted/encrypted file, empty unreadable payload, or missing OCR engine binary.
