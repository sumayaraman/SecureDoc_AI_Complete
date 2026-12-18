# Database Schema

All relational models are defined in `backend/app/models/entities.py` using SQLAlchemy 2.0 `DeclarativeBase`. SQLite runs with `PRAGMA foreign_keys=ON` and `WAL` journal mode; PostgreSQL is supported via `DATABASE_URL`.

## Entity Relationship Diagram

```mermaid
erDiagram
    organizations ||--o{ organization_members : has
    users ||--o{ organization_members : belongs_to
    organizations ||--o{ documents : owns
    organizations ||--o{ vendors : tracks
    organizations ||--o{ invoices : owns
    organizations ||--o{ audit_logs : logs
    organizations ||--o{ notifications : sends
    organizations ||--o{ ai_queries : records

    documents ||--o{ processing_jobs : executes
    documents ||--o{ processing_history : logs
    processing_jobs ||--o{ processing_history : emits
    documents ||--o| invoices : produces
    documents ||--o{ document_embeddings : indexes

    vendors ||--o{ invoices : supplies
    invoices ||--o{ invoice_items : contains
    invoices ||--o{ validation_results : checked_by
    invoices ||--o{ correction_history : audited_by
    invoices ||--o{ document_embeddings : summarizes

    organizations {
        int id PK
        string name
        datetime created_at
    }
    users {
        int id PK
        string name
        string email UK
        string password_hash
        datetime created_at
    }
    organization_members {
        int id PK
        int organization_id FK
        int user_id FK
        string role
    }
    documents {
        int id PK
        int organization_id FK
        string filename
        string mime_type
        string storage_key UK
        string file_hash
        string status
        text extracted_text
        datetime created_at
    }
    processing_jobs {
        int id PK
        int document_id FK
        string status
        string stage
        int progress
        text error_message
        datetime created_at
        datetime completed_at
    }
    processing_history {
        int id PK
        int document_id FK
        int job_id FK
        string status
        string stage
        int progress
        text message
        datetime created_at
    }
    invoices {
        int id PK
        int organization_id FK
        int document_id FK
        int vendor_id FK
        string invoice_number
        string vendor_name
        string customer_name
        string invoice_date
        string due_date
        numeric subtotal
        numeric discount
        numeric tax
        numeric total
        string currency
        string status
        numeric confidence
        numeric validation_difference
        string extraction_method
        text uncertain_fields
        bool duplicate
        datetime created_at
    }
    invoice_items {
        int id PK
        int invoice_id FK
        string description
        numeric quantity
        numeric unit_price
        numeric total
    }
    validation_results {
        int id PK
        int invoice_id FK
        bool valid
        numeric difference
        text message
        text errors
    }
    correction_history {
        int id PK
        int invoice_id FK
        int organization_id FK
        int user_id FK
        text changes_json
        datetime created_at
    }
    document_embeddings {
        int id PK
        int organization_id FK
        int document_id FK
        int invoice_id FK
        int chunk_index
        text chunk_text
        text embedding_json
        string model_name
        datetime created_at
    }
```

## Core Table Reference

| Table | Purpose | Key Cascade / Constraints |
| :--- | :--- | :--- |
| `users` | Registered user accounts with `scrypt` password hashes | `email` unique & indexed |
| `organizations` | Multi-tenant workspace boundaries | Primary tenant scope |
| `organization_members` | Maps users to organizations with `role` | `UniqueConstraint(organization_id, user_id)` |
| `documents` | Uploaded file metadata, SHA-256 `file_hash`, and extracted plain text | `storage_key` unique |
| `vendors` | Normalized supplier records per organization | Scoped by `organization_id` |
| `invoices` | Structured invoice header, currency, confidence, `extraction_method`, `uncertain_fields` | `document_id` `CASCADE` |
| `invoice_items` | Normalized line items (`description`, `quantity`, `unit_price`, `total`) | `invoice_id` `CASCADE` |
| `processing_jobs` | Active/latest job state (`QUEUED`, `PROCESSING`, `PROCESSED`, `NEEDS_REVIEW`, `DUPLICATE`, `UNSUPPORTED`, `FAILED`) & `progress` | `document_id` `CASCADE` |
| `processing_history` | Append-only stage timeline (`progress`, `stage`, `message`) per document/job | `document_id` & `job_id` `CASCADE` |
| `validation_results` | Structured validation outcome (`valid`, `difference`, `errors` JSON array) | `invoice_id` `CASCADE` |
| `correction_history` | Audit log of manual header and line-item edits (`changes_json`) via `PATCH /api/invoices/{id}` | `invoice_id` `CASCADE` |
| `document_embeddings` | Chunked document & invoice summary vectors (`all-MiniLM-L6-v2` 384-d float JSON) | `document_id` & `invoice_id` `CASCADE` |
| `audit_logs`, `notifications`, `ai_queries` | Organization activity audit trail, review alerts, and assistant Q&A logs | Scoped by `organization_id` |

> **Note on Inherited Future-Work Tables:** `entities.py` also contains inherited tables (`erp_syncs`, `webhook_endpoints`, `invoice_workflows`, `invoice_anomalies`, `vendor_known_details`) belonging to out-of-scope features preserved without modification.
