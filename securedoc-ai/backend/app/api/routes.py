import os, hashlib, csv, io, re, uuid, zipfile, base64, json, asyncio, threading
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, HTTPException, UploadFile, Query
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from app.database.db import get_db, SessionLocal
from app.models.entities import *
from app.security.auth import hash_password, verify_password, make_token, current_context, require_role
from app.services.ai import AIService
from app.services.extractor import extract_text, classify_document, CorruptedFileError, sanitize_error_message
from app.services.excel_service import extract_excel_invoice_data
from app.services.validation import validate_invoice, cross_verify_invoices
from app.services.search_service import reindex_document, keyword_search, semantic_search
from app.services.erp_service import get_erp_payload, dispatch_erp_webhook
from app.services.anomaly_service import analyze_invoice_anomalies
from app.services.workflow_service import evaluate_approval_workflow

router = APIRouter()
STORAGE = Path(os.getenv('STORAGE_DIR', './storage')).resolve()
STORAGE.mkdir(parents=True, exist_ok=True)

ALLOWED = {
    'application/pdf',
    'image/jpeg',
    'image/png',
    'image/tiff',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.ms-excel',
    'text/csv',
    'application/csv',
    'application/zip',
    'application/x-zip-compressed',
}
ALLOWED_EXT = {'.pdf', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.xlsx', '.xls', '.csv', '.zip'}
MAX = int(os.getenv('MAX_UPLOAD_MB', '50')) * 1024 * 1024
MAX_ZIP_TOTAL = 100 * 1024 * 1024
CHUNK_READ_SIZE = 1024 * 1024


async def stream_upload_to_disk(file: UploadFile, suffix: str, org_id: int) -> tuple[Path, str, str, int]:
    """Stream an UploadFile directly to disk in 1 MB chunks while computing SHA-256 and checking magic bytes."""
    temp_key = f'{org_id}/tmp_{uuid.uuid4().hex}{suffix}'
    temp_path = safe_path(temp_key)
    temp_path.parent.mkdir(parents=True, exist_ok=True)
    hasher = hashlib.sha256()
    total_size = 0
    header = b''
    try:
        with temp_path.open('wb') as out:
            while True:
                chunk = await file.read(CHUNK_READ_SIZE)
                if not chunk:
                    break
                if not header:
                    header = chunk[:4096]
                    if not check_magic_bytes(header, suffix):
                        raise HTTPException(400, f'File contents do not match declared {suffix} format')
                total_size += len(chunk)
                if total_size > MAX:
                    raise HTTPException(413, f'Maximum file size is {MAX // (1024 * 1024)} MB')
                hasher.update(chunk)
                out.write(chunk)
        if total_size == 0:
            raise HTTPException(400, 'Uploaded file is empty')
        digest = hasher.hexdigest()
        final_key = f'{org_id}/{digest}_{uuid.uuid4().hex[:8]}{suffix}'
        final_path = safe_path(final_key)
        temp_path.replace(final_path)
        return final_path, final_key, digest, total_size
    except Exception:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise


def check_magic_bytes(data: bytes, suffix: str) -> bool:
    """Verify file magic bytes match the declared extension for security."""
    if not data:
        return False
    # Block obvious executables / scripts
    if data.startswith((b'MZ', b'\x7fELF', b'#!', b'<!DOCTYPE html', b'<html', b'<script')):
        return False
    if suffix == '.pdf':
        return data.lstrip()[:5] == b'%PDF-'
    if suffix in ('.jpg', '.jpeg'):
        return data[:3] == b'\xff\xd8\xff'
    if suffix == '.png':
        return data[:8] == b'\x89PNG\r\n\x1a\n'
    if suffix in ('.tif', '.tiff'):
        return data[:4] in (b'II*\x00', b'MM\x00*')
    if suffix in ('.xlsx', '.zip'):
        return data[:4] in (b'PK\x03\x04', b'PK\x05\x06', b'PK\x07\x08')
    if suffix == '.xls':
        return data[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' or data[:4] == b'PK\x03\x04'
    if suffix == '.csv':
        return b'\x00' not in data[:4096]
    return False


def validate_upload_file_meta(filename: str, content_type: str | None) -> str:
    """Validate uploaded filename extension and MIME type using strict OR filtering."""
    suffix = Path(filename or '').suffix.lower()
    mime = (content_type or '').split(';')[0].strip().lower()
    if suffix not in ALLOWED_EXT:
        raise HTTPException(400, 'Unsupported file extension. Supported: PDF, JPG, PNG, TIFF, XLSX, XLS, CSV, ZIP')
    if mime:
        csv_ok = suffix == '.csv' and mime in ('text/csv', 'application/csv', 'text/plain', 'application/vnd.ms-excel')
        if not csv_ok and mime not in ALLOWED:
            raise HTTPException(400, f'Unsupported MIME type ({mime}) for {suffix} upload')
    return suffix

class Register(BaseModel):
    name: str
    email: EmailStr
    password: str
    organization_name: str = 'My Organization'

class Login(BaseModel):
    email: EmailStr
    password: str

class AssistantQuery(BaseModel):
    question: str

class InvoiceItemUpdate(BaseModel):
    id: int | None = None
    description: str
    quantity: float = 1.0
    unit_price: float = 0.0
    total: float = 0.0

class InvoiceUpdate(BaseModel):
    vendor_name: str | None = None
    supplier_name: str | None = None
    customer_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    subtotal: float | None = None
    discount: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = None
    status: str | None = None
    items: list[InvoiceItemUpdate] | None = None

class CrossVerifyRequest(BaseModel):
    document_id_a: int
    document_id_b: int

class ReviewBody(BaseModel):
    approved: bool = True

class ERPSyncRequest(BaseModel):
    erp_system: str
    webhook_url: str | None = None

class WebhookCreate(BaseModel):
    name: str
    url: str
    erp_system: str = 'custom'
    secret: str | None = None
    auto_sync: bool = False

class EmailAttachmentPayload(BaseModel):
    filename: str
    content_base64: str
    mime_type: str = 'application/pdf'

class EmailInboundPayload(BaseModel):
    sender: str
    recipient: str
    subject: str = ''
    body: str = ''
    attachments: list[EmailAttachmentPayload] = []


def audit(db, org, user, action, resource):
    """Write an organization-scoped audit log entry."""
    db.add(AuditLog(organization_id=org, user_id=user, action=action, resource=resource))
    db.commit()

def serialize_invoice(i, doc=None):
    """Serialize an Invoice ORM record into API response JSON without fabricating missing values."""
    try:
        uncertain = json.loads(i.uncertain_fields) if i.uncertain_fields else []
    except Exception:
        uncertain = []
    return {
        'id': i.id,
        'document_id': i.document_id,
        'invoice_number': i.invoice_number,
        'supplier_name': i.vendor_name,
        'vendor': i.vendor_name,
        'customer_name': i.customer_name,
        'date': i.invoice_date,
        'invoice_date': i.invoice_date,
        'due_date': i.due_date,
        'subtotal': float(i.subtotal) if i.subtotal is not None else None,
        'discount': float(i.discount) if i.discount is not None else None,
        'tax': float(i.tax) if i.tax is not None else None,
        'amount': float(i.total) if i.total is not None else None,
        'total': float(i.total) if i.total is not None else None,
        'currency': i.currency,
        'status': i.status,
        'confidence': float(i.confidence or 0),
        'extraction_method': i.extraction_method,
        'uncertain_fields': uncertain,
        'duplicate': i.duplicate,
        'filename': doc.filename if doc else None,
        'created_at': i.created_at.isoformat()
    }

def safe_path(key):
    """Resolve storage key safely inside STORAGE root, blocking path traversal."""
    p = (STORAGE / key).resolve()
    if STORAGE not in p.parents:
        raise HTTPException(400, 'Invalid storage key')
    return p

def validate_result_payload(result):
    """Normalize extracted payload while keeping missing numeric values as None (never 0.0)."""
    if not isinstance(result, dict):
        raise ValueError('AI returned invalid data')
    uncertain = list(result.get('uncertain_fields') or [])
    for k in ['subtotal', 'discount', 'tax', 'total']:
        raw = result.get(k)
        if raw is None or raw == '':
            result[k] = None
        else:
            try:
                result[k] = float(raw)
            except Exception:
                result[k] = None
                if k not in uncertain:
                    uncertain.append(k)
    try:
        result['confidence'] = float(result.get('confidence') if result.get('confidence') is not None else 0.0)
    except Exception:
        result['confidence'] = 0.0
    if not result.get('supplier_name') and result.get('vendor_name'):
        result['supplier_name'] = result.get('vendor_name')
    result['uncertain_fields'] = sorted(set(str(x) for x in uncertain))
    result['items'] = result.get('items') if isinstance(result.get('items'), list) else []
    return result

def record_history(
    db: Session,
    doc_id: int,
    job_id: int,
    status: str,
    stage: str,
    progress: int,
    message: str | None = None
) -> None:
    """Persist a processing job stage transition and append an immutable ProcessingHistory entry."""
    job = db.get(ProcessingJob, job_id)
    if job:
        job.status = status
        job.stage = stage
        job.progress = progress
    db.add(ProcessingHistory(
        document_id=doc_id,
        job_id=job_id,
        status=status,
        stage=stage,
        progress=progress,
        message=message
    ))
    db.commit()


def create_queued_document(
    data: bytes | None,
    filename: str,
    mime_type: str,
    org_id: int,
    db: Session,
    pre_saved: tuple[Path, str, str] | None = None
) -> tuple[Document, ProcessingJob]:
    """Persist an uploaded file to disk and create Document + QUEUED ProcessingJob records."""
    suffix = Path(filename).suffix.lower()
    if pre_saved is not None:
        _, key, digest = pre_saved
    else:
        assert data is not None
        digest = hashlib.sha256(data).hexdigest()
        key = f'{org_id}/{digest}_{uuid.uuid4().hex[:8]}{suffix}'
        path = safe_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    doc = Document(
        organization_id=org_id,
        filename=filename,
        mime_type=mime_type or 'application/octet-stream',
        storage_key=key,
        file_hash=digest,
        status='QUEUED'
    )
    db.add(doc)
    db.flush()
    job = ProcessingJob(document_id=doc.id, status='QUEUED', stage='UPLOADED', progress=5)
    db.add(job)
    db.flush()
    record_history(db, doc.id, job.id, 'QUEUED', 'UPLOADED', 5, 'File uploaded and queued for processing')
    return doc, job


_SQLITE_BG_LOCK = threading.Lock()


def run_background_job(doc_id: int, job_id: int, user_id: int, bind: Any = None) -> None:
    """Thread-safe background worker entry point creating a fresh SQLAlchemy session."""
    from sqlalchemy.orm import sessionmaker
    target_bind = bind if bind is not None else SessionLocal.kw.get('bind')
    factory = sessionmaker(bind=bind, autoflush=False, autocommit=False) if bind is not None else SessionLocal
    is_sqlite = str(getattr(target_bind, 'url', '')).startswith('sqlite')

    def _run() -> None:
        db = factory()
        try:
            asyncio.run(execute_document_pipeline(doc_id, job_id, user_id, db))
        finally:
            db.close()

    if is_sqlite:
        with _SQLITE_BG_LOCK:
            _run()
    else:
        _run()


async def execute_document_pipeline(doc_id: int, job_id: int, user_id: int, db: Session) -> dict:
    """Execute extraction, classification, validation, duplicate detection, and DB updates for a queued document."""
    doc = db.get(Document, doc_id)
    job = db.get(ProcessingJob, job_id)
    if not doc or not job:
        return {'status': 'FAILED', 'message': 'Document or job record missing'}

    path = safe_path(doc.storage_key)
    filename = doc.filename
    mime_type = doc.mime_type
    org_id = doc.organization_id
    digest = doc.file_hash
    suffix = Path(filename).suffix.lower()
    is_spreadsheet = suffix in ('.xlsx', '.xls', '.csv')

    doc.status = 'PROCESSING'
    record_history(
        db, doc.id, job.id, 'PROCESSING',
        'READING_WORKBOOK' if is_spreadsheet else 'TEXT_EXTRACTION',
        15, 'Starting document processing'
    )

    # Remove any prior stale invoice for this document when reprocessing
    prior_inv = db.query(Invoice).filter_by(document_id=doc.id).first()
    if prior_inv:
        db.delete(prior_inv)
        db.commit()

    try:
        uncached_formulas: list[str] = []
        if is_spreadsheet:
            record_history(db, doc.id, job.id, 'PROCESSING', 'DETECTING_STRUCTURE', 35, 'Parsing workbook sheets')
            excel_res = extract_excel_invoice_data(str(path), filename)
            if not excel_res.get('is_supported'):
                terminal = 'FAILED' if excel_res.get('status') == 'FAILED' else 'UNSUPPORTED'
                stage = 'FILE_VALIDATION' if terminal == 'FAILED' else 'DOCUMENT_TYPE_DETECTION'
                err_msg = excel_res.get('message', "This spreadsheet could be opened, but was not identified as an invoice.")
                doc.status = terminal
                job.error_message = err_msg
                job.completed_at = datetime.utcnow()
                record_history(db, doc.id, job.id, terminal, stage, 100, err_msg)
                return {
                    'status': terminal,
                    'document_id': doc.id,
                    'processing_job_id': job.id,
                    'id': doc.id,
                    'filename': doc.filename,
                    'document_type': excel_res.get('doc_type', 'unsupported_spreadsheet'),
                    'message': err_msg,
                    'error': err_msg if terminal == 'FAILED' else None,
                    'details': excel_res.get('reason', ''),
                    'created_at': doc.created_at.isoformat()
                }
            result = validate_result_payload(excel_res)
            uncached_formulas = excel_res.get('uncached_formulas') or []
            sheet_name = excel_res.get('sheet_name', 'Sheet1')
            text = excel_res.get('full_text') or f"Spreadsheet Invoice: {filename}\nSheet: {sheet_name}"
            doc.extracted_text = text
            db.commit()
        else:
            text = extract_text(str(path), mime_type, filename)
            doc.extracted_text = text
            db.commit()

            record_history(db, doc.id, job.id, 'PROCESSING', 'DOCUMENT_TYPE_DETECTION', 40, 'Classifying extracted text')
            classification = classify_document(text, filename)
            if not classification.get('is_supported'):
                err_msg = classification.get('reason', "This document could not be identified as an invoice or receipt.")
                doc.status = 'UNSUPPORTED'
                job.error_message = err_msg
                job.completed_at = datetime.utcnow()
                record_history(db, doc.id, job.id, 'UNSUPPORTED', 'DOCUMENT_TYPE_DETECTION', 100, err_msg)
                return {
                    'status': 'UNSUPPORTED',
                    'document_id': doc.id,
                    'processing_job_id': job.id,
                    'id': doc.id,
                    'filename': doc.filename,
                    'document_type': classification.get('doc_type', 'unsupported'),
                    'message': err_msg,
                    'created_at': doc.created_at.isoformat()
                }

            record_history(db, doc.id, job.id, 'PROCESSING', 'AI_EXTRACTION', 60, 'Extracting structured fields')
            ai = AIService()
            raw_result = await ai.extract_invoice(text, filename)
            result = validate_result_payload(raw_result)

        record_history(db, doc.id, job.id, 'PROCESSING', 'VALIDATING_TOTALS', 75, 'Running mathematical and field validation')
        supplier = result.get('supplier_name') or result.get('vendor_name')
        vr_data = validate_invoice(
            result.get('items', []),
            result.get('subtotal'),
            result.get('discount'),
            result.get('tax'),
            result.get('total'),
            result.get('shipping'),
            invoice_number=result.get('invoice_number'),
            supplier_name=supplier,
            invoice_date=result.get('invoice_date'),
            currency=result.get('currency'),
            confidence=float(result.get('confidence') or 0.0),
            uncached_formulas=uncached_formulas,
            check_required=True,
        )
        review_reasons = list(vr_data.get('errors') or [])
        inv_status = 'PROCESSED' if not review_reasons else 'NEEDS_REVIEW'
        uncertain_fields = result.get('uncertain_fields') or []
        extraction_method = result.get('extraction_method') or 'rules'

        inv = Invoice(
            organization_id=org_id,
            document_id=doc.id,
            invoice_number=str(result['invoice_number'])[:120] if result.get('invoice_number') else None,
            vendor_name=str(supplier)[:200] if supplier else None,
            customer_name=str(result['customer_name'])[:200] if result.get('customer_name') else None,
            invoice_date=str(result['invoice_date'])[:30] if result.get('invoice_date') else None,
            due_date=str(result['due_date'])[:30] if result.get('due_date') else None,
            subtotal=float(result['subtotal']) if result.get('subtotal') is not None else None,
            discount=float(result['discount']) if result.get('discount') is not None else None,
            tax=float(result['tax']) if result.get('tax') is not None else None,
            total=float(result['total']) if result.get('total') is not None else None,
            currency=str(result['currency'])[:8] if result.get('currency') else None,
            status=inv_status,
            confidence=float(result.get('confidence') or 0.0),
            validation_difference=float(vr_data['difference']),
            extraction_method=str(extraction_method)[:40],
            uncertain_fields=json.dumps(uncertain_fields),
            duplicate=False
        )
        db.add(inv)
        db.flush()

        vr = ValidationResult(
            invoice_id=inv.id,
            valid=vr_data['valid'],
            difference=float(vr_data['difference']),
            message=vr_data['message'],
            errors=json.dumps(review_reasons)
        )
        db.add(vr)

        for item_data in result.get('items', []):
            db.add(InvoiceItem(
                invoice_id=inv.id,
                description=str(item_data.get('description', 'Item'))[:500],
                quantity=float(item_data.get('quantity') or 1),
                unit_price=float(item_data.get('unit_price') or 0),
                total=float(item_data.get('total') or 0)
            ))
        db.commit()

        # DUPLICATE DETECTION (File hash OR Invoice number + Supplier)
        record_history(db, doc.id, job.id, 'PROCESSING', 'CHECKING_DUPLICATES', 90, 'Checking duplicate records')
        dup = None

        existing_doc = db.query(Document).filter(
            Document.organization_id == org_id,
            Document.file_hash == digest,
            Document.id != doc.id
        ).order_by(Document.created_at.desc()).first()
        if existing_doc:
            existing_inv = db.query(Invoice).filter(
                Invoice.organization_id == org_id,
                Invoice.document_id == existing_doc.id,
                Invoice.id != inv.id
            ).first()
            if existing_inv:
                dup = existing_inv

        raw_inv_num = (inv.invoice_number or '').strip()
        raw_supp = (inv.vendor_name or '').strip()
        if not dup and raw_inv_num and len(raw_inv_num) >= 3 and raw_inv_num.lower() not in ('unknown', 'n/a', 'none', 'null', 'undefined', 'no_invoice_num'):
            q_dup = db.query(Invoice).filter(
                Invoice.organization_id == org_id,
                func.lower(Invoice.invoice_number) == raw_inv_num.lower(),
                Invoice.id != inv.id
            )
            if raw_supp:
                dup = q_dup.filter(func.lower(Invoice.vendor_name) == raw_supp.lower()).first()
            if not dup:
                dup = q_dup.first()

        if dup:
            inv.duplicate = True
            inv.status = 'DUPLICATE'
            review_reasons.append(f"Duplicate of existing invoice #{dup.invoice_number or dup.id}")
            vr.errors = json.dumps(review_reasons)
            vr.valid = False
            vr.message = review_reasons[-1]

        items_serialized = [
            {'id': x.id, 'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)}
            for x in db.query(InvoiceItem).filter_by(invoice_id=inv.id).all()
        ]

        anomalies_list = analyze_invoice_anomalies(db, inv, items_serialized, text or '')
        has_critical = any(a.get('severity') == 'CRITICAL' for a in anomalies_list)
        if has_critical and inv.status != 'DUPLICATE':
            inv.status = 'NEEDS_REVIEW'

        workflow_data = evaluate_approval_workflow(db, inv, vr.valid, has_critical)

        if inv.status == 'PROCESSED':
            auto_webhooks = db.query(WebhookEndpoint).filter_by(
                organization_id=org_id, active=True, auto_sync=True
            ).all()
            for wh in auto_webhooks:
                erp_payload = get_erp_payload(wh.erp_system, inv, items_serialized)
                sync_res = dispatch_erp_webhook(wh.url, erp_payload, wh.secret)
                db.add(ERPSync(
                    invoice_id=inv.id,
                    organization_id=org_id,
                    system=wh.erp_system,
                    status='SUCCESS' if sync_res['success'] else 'FAILED',
                    reference_id=f"{wh.erp_system.upper()}-{inv.id}",
                    payload=json.dumps(erp_payload),
                    response=sync_res.get('response')
                ))

        doc.status = inv.status
        final_job_status = 'NEEDS_REVIEW' if inv.status == 'NEEDS_REVIEW' else 'COMPLETED'
        job.completed_at = datetime.utcnow()
        record_history(db, doc.id, job.id, final_job_status, 'COMPLETED', 100, f'Invoice {inv.status}')
        db.add(Notification(organization_id=org_id, user_id=user_id, title='Invoice processed', message=f'{doc.filename} finished with status {inv.status}.'))
        db.commit()
        reindex_document(db, doc.id)
        audit(db, org_id, user_id, 'UPLOAD_PROCESS', f'invoice:{inv.id}')

        return {
            **serialize_invoice(inv, doc),
            'id': inv.id,
            'invoice_id': inv.id,
            'document_id': doc.id,
            'processing_job_id': job.id,
            'document_type': 'excel_invoice' if is_spreadsheet else 'invoice',
            'review_reasons': review_reasons,
            'validation': {'valid': vr.valid, 'difference': float(vr.difference), 'message': vr.message, 'errors': review_reasons},
            'items': items_serialized,
            'duplicate': inv.duplicate,
            'duplicate_of': dup.id if dup else None,
            'existing_invoice_id': dup.id if dup else None,
            'duplicate_invoice_id': dup.id if dup else None,
            'duplicate_invoice_number': dup.invoice_number if dup else None,
            'duplicate_vendor': dup.vendor_name if dup else None,
            'duplicate_total': float(dup.total or 0) if dup else None,
            'duplicate_date': dup.invoice_date if dup else None,
            'anomalies': anomalies_list,
            'workflow': workflow_data,
            'processing': {'status': job.status, 'stage': job.stage, 'progress': job.progress, 'error': job.error_message}
        }
    except CorruptedFileError as e:
        db.rollback()
        doc = db.get(Document, doc_id)
        job = db.get(ProcessingJob, job_id)
        safe_msg = sanitize_error_message(e, 'Unable to read uploaded file.')
        doc.status = 'FAILED'
        job.error_message = safe_msg
        job.completed_at = datetime.utcnow()
        record_history(db, doc.id, job.id, 'FAILED', 'FILE_VALIDATION', 100, safe_msg)
        return {
            'status': 'FAILED',
            'document_id': doc.id,
            'processing_job_id': job.id,
            'id': doc.id,
            'filename': doc.filename,
            'document_type': 'corrupted',
            'message': safe_msg,
            'error': safe_msg
        }
    except Exception as e:
        db.rollback()
        doc = db.get(Document, doc_id)
        job = db.get(ProcessingJob, job_id)
        safe_msg = sanitize_error_message(e, "We couldn't process this document.")
        doc.status = 'FAILED'
        job.error_message = safe_msg
        job.completed_at = datetime.utcnow()
        record_history(db, doc.id, job.id, 'FAILED', 'FAILED', 100, safe_msg)
        return {
            'status': 'FAILED',
            'document_id': doc.id,
            'processing_job_id': job.id,
            'id': doc.id,
            'filename': doc.filename,
            'document_type': 'unsupported',
            'message': "We couldn't process this document.",
            'error': safe_msg
        }


# AUTH ROUTES
@router.post('/auth/register')
def register(body: Register, db: Session = Depends(get_db)):
    if len(body.password) < 8:
        raise HTTPException(400, 'Password must be at least 8 characters')
    if db.query(User).filter_by(email=body.email.lower()).first():
        raise HTTPException(409, 'Email already registered')
    u = User(name=body.name.strip(), email=body.email.lower(), password_hash=hash_password(body.password))
    db.add(u)
    db.flush()
    o = Organization(name=body.organization_name.strip() or 'My Organization')
    db.add(o)
    db.flush()
    db.add(OrganizationMember(organization_id=o.id, user_id=u.id, role='owner'))
    db.commit()
    return {'token': make_token(u.id), 'user': {'id': u.id, 'name': u.name, 'email': u.email}, 'organization': {'id': o.id, 'name': o.name}, 'role': 'owner'}

@router.post('/auth/login')
def login(body: Login, db: Session = Depends(get_db)):
    u = db.query(User).filter_by(email=body.email.lower()).first()
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, 'Invalid email or password')
    m = db.query(OrganizationMember).filter_by(user_id=u.id).first()
    o = db.get(Organization, m.organization_id)
    return {'token': make_token(u.id), 'user': {'id': u.id, 'name': u.name, 'email': u.email}, 'organization': {'id': o.id, 'name': o.name}, 'role': m.role}

@router.get('/auth/me')
def me(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    o = db.get(Organization, m.organization_id)
    return {'user': {'id': u.id, 'name': u.name, 'email': u.email}, 'organization': {'id': o.id, 'name': o.name}, 'role': m.role}


# UPLOAD ROUTE (SINGLE & ZIP/BATCH)
@router.post('/documents/upload')
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    authorization: str | None = Header(None),
    db: Session = Depends(get_db)
):
    """Stream upload to disk, validate extension/MIME/magic bytes, enqueue background job(s), and return immediately."""
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    suffix = validate_upload_file_meta(file.filename or 'document', file.content_type)
    saved_path, saved_key, digest, _ = await stream_upload_to_disk(file, suffix, m.organization_id)
    bind = db.get_bind()

    # BATCH ZIP INTAKE
    if suffix == '.zip':
        try:
            with zipfile.ZipFile(saved_path) as z:
                total_uncompressed = 0
                valid_infos = []
                for info in z.infolist():
                    if info.is_dir() or info.filename.startswith('__MACOSX') or Path(info.filename).name.startswith('.'):
                        continue
                    if '..' in Path(info.filename).parts or Path(info.filename).is_absolute():
                        raise HTTPException(400, 'Unsafe file path inside ZIP archive')
                    entry_suffix = Path(info.filename).suffix.lower()
                    if entry_suffix not in ALLOWED_EXT or entry_suffix == '.zip':
                        continue
                    if info.file_size <= 0 or info.file_size > MAX:
                        raise HTTPException(413, f'ZIP entry {Path(info.filename).name} exceeds size limit')
                    total_uncompressed += info.file_size
                    if total_uncompressed > MAX_ZIP_TOTAL:
                        raise HTTPException(413, 'Total uncompressed ZIP size exceeds 100 MB limit')
                    valid_infos.append((info, entry_suffix))

                batch_items = []
                for info, entry_suffix in valid_infos:
                    entry_data = z.read(info.filename)
                    if not check_magic_bytes(entry_data, entry_suffix):
                        batch_items.append({
                            'status': 'FAILED',
                            'filename': Path(info.filename).name,
                            'message': 'File bytes do not match extension'
                        })
                        continue
                    mime_guess = 'application/pdf' if entry_suffix == '.pdf' else ('text/csv' if entry_suffix == '.csv' else 'application/octet-stream')
                    doc, job = create_queued_document(
                        data=entry_data,
                        filename=Path(info.filename).name,
                        mime_type=mime_guess,
                        org_id=m.organization_id,
                        db=db
                    )
                    background_tasks.add_task(run_background_job, doc.id, job.id, u.id, bind)
                    batch_items.append({
                        'status': 'QUEUED',
                        'stage': 'UPLOADED',
                        'progress': 5,
                        'document_id': doc.id,
                        'processing_job_id': job.id,
                        'id': doc.id,
                        'filename': doc.filename,
                    })
                saved_path.unlink(missing_ok=True)
                return {
                    'status': 'BATCH_QUEUED',
                    'is_batch': True,
                    'filename': file.filename,
                    'total_files': len(batch_items),
                    'items': batch_items
                }
        except HTTPException:
            saved_path.unlink(missing_ok=True)
            raise
        except Exception as e:
            saved_path.unlink(missing_ok=True)
            raise HTTPException(400, f'Invalid or corrupted ZIP archive: {sanitize_error_message(e, "corrupted archive")[:150]}')

    # SINGLE DOCUMENT: queue and return immediately
    doc, job = create_queued_document(
        data=None,
        filename=file.filename or 'document',
        mime_type=file.content_type or 'application/octet-stream',
        org_id=m.organization_id,
        db=db,
        pre_saved=(saved_path, saved_key, digest)
    )
    background_tasks.add_task(run_background_job, doc.id, job.id, u.id, bind)
    return {
        'status': 'QUEUED',
        'stage': 'UPLOADED',
        'progress': 5,
        'document_id': doc.id,
        'processing_job_id': job.id,
        'id': doc.id,
        'filename': doc.filename,
        'created_at': doc.created_at.isoformat()
    }


@router.post('/documents/{document_id}/reprocess')
def reprocess_document(
    document_id: int,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db)
):
    """Queue a stored document for reprocessing in the background worker."""
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    doc = db.query(Document).filter_by(id=document_id, organization_id=m.organization_id).first()
    if not doc:
        raise HTTPException(404, 'Document not found')
    p = safe_path(doc.storage_key)
    if not p.exists():
        raise HTTPException(404, 'Stored document file not found on disk')

    doc.status = 'QUEUED'
    job = ProcessingJob(document_id=doc.id, status='QUEUED', stage='QUEUED', progress=5)
    db.add(job)
    db.flush()
    record_history(db, doc.id, job.id, 'QUEUED', 'QUEUED', 5, 'Document queued for reprocessing')
    background_tasks.add_task(run_background_job, doc.id, job.id, u.id, db.get_bind())
    audit(db, m.organization_id, u.id, 'REPROCESS', f'document:{doc.id}')
    return {
        'status': 'QUEUED',
        'stage': 'QUEUED',
        'progress': 5,
        'document_id': doc.id,
        'processing_job_id': job.id,
        'filename': doc.filename,
    }


@router.post('/processing-jobs/{job_id}/retry')
def retry_processing_job(
    job_id: int,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db)
):
    """Retry a failed or completed processing job by enqueuing a fresh worker job."""
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(404, 'Job not found')
    doc = db.query(Document).filter_by(id=job.document_id, organization_id=m.organization_id).first()
    if not doc:
        raise HTTPException(404, 'Document not found')
    return reprocess_document(doc.id, background_tasks, authorization, db)


# EMAIL INBOUND INTAKE
@router.post('/documents/email-inbound')
async def email_inbound(
    payload: EmailInboundPayload,
    x_inbound_secret: str | None = Header(None, alias='X-Inbound-Secret'),
    db: Session = Depends(get_db)
):
    """Receive inbound email attachments protected by a shared secret header."""
    expected_secret = os.getenv('EMAIL_INBOUND_SECRET', '')
    if not expected_secret:
        raise HTTPException(503, 'Inbound email webhook secret is not configured')
    if not x_inbound_secret or not os.path.exists or not __import__('hmac').compare_digest(x_inbound_secret, expected_secret):
        raise HTTPException(401, 'Invalid inbound secret')

    org = None
    recipient = payload.recipient.lower()
    m_org = re.search(r'invoices\+(?:org)?(\d+)@', recipient)
    if m_org:
        org = db.get(Organization, int(m_org.group(1)))

    if not org:
        raise HTTPException(404, 'Organization not specified or not found for inbound email')

    member = db.query(OrganizationMember).filter_by(organization_id=org.id).first()
    if not member:
        raise HTTPException(403, 'Organization has no active members')
    user_id = member.user_id

    processed_items = []
    for att in payload.attachments:
        try:
            att_suffix = validate_upload_file_meta(att.filename, att.mime_type)
            att_data = base64.b64decode(att.content_base64, validate=True)
            if len(att_data) > MAX or not check_magic_bytes(att_data, att_suffix):
                raise ValueError('Invalid attachment size or file signature')
            doc, job = create_queued_document(
                data=att_data,
                filename=att.filename,
                mime_type=att.mime_type,
                org_id=org.id,
                db=db
            )
            res = await execute_document_pipeline(doc.id, job.id, user_id, db)
            processed_items.append(res)
        except Exception as e:
            processed_items.append({'filename': att.filename, 'status': 'FAILED', 'error': sanitize_error_message(e, 'Attachment processing failed.')})

    audit(db, org.id, user_id, 'EMAIL_INBOUND', f'sender:{payload.sender}, count:{len(processed_items)}')
    return {
        'ok': True,
        'organization_id': org.id,
        'sender': payload.sender,
        'processed_count': len(processed_items),
        'items': processed_items
    }


# DOCUMENT STATUS
@router.get('/documents/{document_id}/status')
def document_status(document_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    """Return current job progress, stage transitions, and extracted invoice/validation results."""
    u, m = current_context(db, authorization)
    doc = db.query(Document).filter_by(id=document_id, organization_id=m.organization_id).first()
    if not doc:
        raise HTTPException(404, 'Document not found')
    job = db.query(ProcessingJob).filter_by(document_id=doc.id).order_by(ProcessingJob.created_at.desc()).first()
    inv = db.query(Invoice).filter_by(document_id=doc.id).first()
    history_rows = db.query(ProcessingHistory).filter_by(document_id=doc.id).order_by(ProcessingHistory.created_at.asc()).all()

    stage = job.stage if job else 'COMPLETED'
    job_status = job.status if job else doc.status
    progress = job.progress if job else 100
    error_msg = job.error_message if job else None

    res = {
        'document_id': doc.id,
        'processing_job_id': job.id if job else None,
        'id': inv.id if inv else doc.id,
        'invoice_id': inv.id if inv else None,
        'filename': doc.filename,
        'status': inv.status if inv else doc.status,
        'job_status': job_status,
        'stage': stage,
        'progress': progress,
        'error': error_msg,
        'history': [
            {'status': h.status, 'stage': h.stage, 'progress': h.progress, 'message': h.message, 'created_at': h.created_at.isoformat()}
            for h in history_rows
        ],
        'created_at': doc.created_at.isoformat()
    }

    if inv:
        res.update(serialize_invoice(inv, doc))
        res['document_type'] = 'excel_invoice' if doc.filename.endswith(('.xlsx', '.xls', '.csv')) else 'invoice'
        vr = db.query(ValidationResult).filter_by(invoice_id=inv.id).first()
        items = db.query(InvoiceItem).filter_by(invoice_id=inv.id).all()
        wf = db.query(InvoiceWorkflow).filter_by(invoice_id=inv.id).first()
        anomalies = db.query(InvoiceAnomaly).filter_by(invoice_id=inv.id).all()

        try:
            vr_errors = json.loads(vr.errors) if vr and vr.errors else ([] if (vr and vr.valid) else ([vr.message] if vr else []))
        except Exception:
            vr_errors = [vr.message] if vr and not vr.valid else []
        res['review_reasons'] = vr_errors
        res['validation'] = {'valid': vr.valid, 'difference': float(vr.difference), 'message': vr.message, 'errors': vr_errors} if vr else None
        res['items'] = [{'id': x.id, 'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)} for x in items]
        res['anomalies'] = [{'id': a.id, 'anomaly_type': a.anomaly_type, 'severity': a.severity, 'title': a.title, 'description': a.description} for a in anomalies]
        res['workflow'] = {
            'approval_tier': wf.approval_tier if wf else 'STANDARD',
            'auto_approved': wf.auto_approved if wf else False,
            'requires_manager': wf.requires_manager if wf else False,
            'threshold_note': wf.threshold_note if wf else '',
            'approved_by': wf.approved_by if wf else None,
            'approved_at': wf.approved_at.isoformat() if wf and wf.approved_at else None
        }

        if inv.duplicate:
            dup = None
            raw_inv_num = (inv.invoice_number or '').strip()
            if raw_inv_num and len(raw_inv_num) >= 3 and raw_inv_num.lower() not in ('unknown', 'n/a', 'none', 'null', 'undefined', 'no_invoice_num'):
                dup = db.query(Invoice).filter(
                    Invoice.organization_id == m.organization_id,
                    Invoice.invoice_number == raw_inv_num,
                    Invoice.id != inv.id
                ).first()
            if not dup:
                existing_doc = db.query(Document).filter(
                    Document.organization_id == m.organization_id,
                    Document.file_hash == doc.file_hash,
                    Document.id != doc.id
                ).order_by(Document.created_at.desc()).first()
                if existing_doc:
                    dup = db.query(Invoice).filter(
                        Invoice.organization_id == m.organization_id,
                        Invoice.document_id == existing_doc.id,
                        Invoice.id != inv.id
                    ).first()
            if dup:
                res['duplicate'] = True
                res['duplicate_of'] = dup.id
                res['existing_invoice_id'] = dup.id
                res['duplicate_invoice_id'] = dup.id
                res['duplicate_invoice_number'] = dup.invoice_number
                res['duplicate_vendor'] = dup.vendor_name
                res['duplicate_total'] = float(dup.total or 0)
                res['duplicate_date'] = dup.invoice_date
    elif doc.status == 'UNSUPPORTED':
        res['document_type'] = 'unsupported_spreadsheet' if doc.filename.endswith(('.xlsx', '.xls')) else 'unsupported'
        res['message'] = error_msg or "This file could not be identified as an invoice."
    elif doc.status == 'FAILED':
        res['message'] = error_msg or "Processing failed."

    return res

@router.get('/processing-jobs/{job_id}')
def processing_job_status(job_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(404, 'Job not found')
    return document_status(job.document_id, authorization, db)


# DOCUMENTS LIST & DOWNLOAD
@router.get('/documents')
def documents(q: str | None = None, status: str | None = None, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    query = db.query(Document).filter_by(organization_id=m.organization_id)
    if q: query = query.filter(Document.filename.ilike(f'%{q}%'))
    if status: query = query.filter(Document.status == status)
    docs = query.order_by(Document.created_at.desc()).all()
    return {'items': [{'id': d.id, 'filename': d.filename, 'status': d.status, 'mime_type': d.mime_type, 'created_at': d.created_at.isoformat()} for d in docs]}

@router.get('/documents/{document_id}/download')
def download_document(document_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    d = db.query(Document).filter_by(id=document_id, organization_id=m.organization_id).first()
    if not d: raise HTTPException(404, 'Document not found')
    p = safe_path(d.storage_key)
    if not p.exists(): raise HTTPException(404, 'Stored document not found')
    return FileResponse(p, media_type=d.mime_type, filename=d.filename)


# INVOICES
@router.get('/invoices')
def invoices(q: str | None = None, status: str | None = None, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    query = db.query(Invoice).filter_by(organization_id=m.organization_id)
    if q: query = query.filter(or_(Invoice.invoice_number.ilike(f'%{q}%'), Invoice.vendor_name.ilike(f'%{q}%')))
    if status: query = query.filter(Invoice.status == status)
    rows = query.order_by(Invoice.created_at.desc()).all()
    return {'items': [serialize_invoice(i, db.get(Document, i.document_id)) for i in rows]}

@router.get('/invoices/{invoice_id}')
def invoice_detail(invoice_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    """Fetch complete invoice details, validation errors, items, processing history, and correction history."""
    u, m = current_context(db, authorization)
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i:
        raise HTTPException(404, 'Invoice not found')
    d = db.get(Document, i.document_id)
    v = db.query(ValidationResult).filter_by(invoice_id=i.id).first()
    items = db.query(InvoiceItem).filter_by(invoice_id=i.id).all()
    job = db.query(ProcessingJob).filter_by(document_id=i.document_id).order_by(ProcessingJob.created_at.desc()).first()
    wf = db.query(InvoiceWorkflow).filter_by(invoice_id=i.id).first()
    anomalies = db.query(InvoiceAnomaly).filter_by(invoice_id=i.id).all()
    syncs = db.query(ERPSync).filter_by(invoice_id=i.id).order_by(ERPSync.created_at.desc()).all()
    corrections = db.query(CorrectionHistory).filter_by(invoice_id=i.id).order_by(CorrectionHistory.created_at.desc()).all()
    history_rows = db.query(ProcessingHistory).filter_by(document_id=i.document_id).order_by(ProcessingHistory.created_at.asc()).all()

    try:
        vr_errors = json.loads(v.errors) if v and v.errors else ([] if (v and v.valid) else ([v.message] if v else []))
    except Exception:
        vr_errors = [v.message] if v and not v.valid else []

    return {
        **serialize_invoice(i, d),
        'validation': {'valid': v.valid, 'difference': float(v.difference), 'message': v.message, 'errors': vr_errors} if v else None,
        'review_reasons': vr_errors,
        'items': [{'id': x.id, 'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)} for x in items],
        'correction_history': [
            {'id': c.id, 'user_id': c.user_id, 'changes': json.loads(c.changes_json), 'created_at': c.created_at.isoformat()}
            for c in corrections
        ],
        'processing_history': [
            {'status': h.status, 'stage': h.stage, 'progress': h.progress, 'message': h.message, 'created_at': h.created_at.isoformat()}
            for h in history_rows
        ],
        'workflow': {
            'approval_tier': wf.approval_tier if wf else 'STANDARD',
            'auto_approved': wf.auto_approved if wf else False,
            'requires_manager': wf.requires_manager if wf else False,
            'threshold_note': wf.threshold_note if wf else '',
            'approved_by': wf.approved_by if wf else None,
            'approved_at': wf.approved_at.isoformat() if wf and wf.approved_at else None
        },
        'anomalies': [{'id': a.id, 'anomaly_type': a.anomaly_type, 'severity': a.severity, 'title': a.title, 'description': a.description} for a in anomalies],
        'erp_syncs': [{'id': s.id, 'system': s.system, 'status': s.status, 'reference_id': s.reference_id, 'created_at': s.created_at.isoformat()} for s in syncs],
        'processing': {'status': job.status, 'stage': job.stage, 'progress': job.progress, 'error': job.error_message} if job else None
    }


@router.patch('/invoices/{invoice_id}')
def update_invoice(invoice_id: int, body: InvoiceUpdate, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    """Apply manual corrections to invoice headers/line items, re-run validation, and record correction history."""
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i:
        raise HTTPException(404, 'Invoice not found')

    updates = body.model_dump(exclude_none=True)
    new_items = updates.pop('items', None)
    if 'supplier_name' in updates and 'vendor_name' not in updates:
        updates['vendor_name'] = updates.pop('supplier_name')
    else:
        updates.pop('supplier_name', None)

    diff_log: dict[str, Any] = {}
    for k, v in updates.items():
        old_val = getattr(i, k, None)
        if old_val != v:
            diff_log[k] = {'from': float(old_val) if isinstance(old_val, Decimal) else old_val, 'to': v}
            setattr(i, k, v)

    if new_items is not None:
        old_items = [
            {'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)}
            for x in db.query(InvoiceItem).filter_by(invoice_id=i.id).all()
        ]
        db.query(InvoiceItem).filter_by(invoice_id=i.id).delete()
        for it in new_items:
            db.add(InvoiceItem(
                invoice_id=i.id,
                description=str(it['description'])[:500],
                quantity=float(it['quantity']),
                unit_price=float(it['unit_price']),
                total=float(it['total']),
            ))
        diff_log['items'] = {'from_count': len(old_items), 'to_count': len(new_items)}

    db.flush()
    current_items = [
        {'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)}
        for x in db.query(InvoiceItem).filter_by(invoice_id=i.id).all()
    ]

    vr_data = validate_invoice(
        current_items,
        i.subtotal,
        i.discount,
        i.tax,
        i.total,
        invoice_number=i.invoice_number,
        supplier_name=i.vendor_name,
        invoice_date=i.invoice_date,
        currency=i.currency,
        check_required=True,
    )
    i.validation_difference = float(vr_data['difference'])
    vr = db.query(ValidationResult).filter_by(invoice_id=i.id).first()
    if not vr:
        vr = ValidationResult(invoice_id=i.id, valid=vr_data['valid'], difference=float(vr_data['difference']), message=vr_data['message'], errors=json.dumps(vr_data['errors']))
        db.add(vr)
    else:
        vr.valid = vr_data['valid']
        vr.difference = float(vr_data['difference'])
        vr.message = vr_data['message']
        vr.errors = json.dumps(vr_data['errors'])

    if not i.duplicate:
        i.status = 'PROCESSED' if vr_data['valid'] else 'NEEDS_REVIEW'
    doc = db.get(Document, i.document_id)
    if doc:
        doc.status = i.status

    if diff_log:
        db.add(CorrectionHistory(
            invoice_id=i.id,
            organization_id=m.organization_id,
            user_id=u.id,
            changes_json=json.dumps(diff_log)
        ))

    db.commit()
    reindex_document(db, i.document_id)
    audit(db, m.organization_id, u.id, 'UPDATE', f'invoice:{i.id}')
    return invoice_detail(i.id, authorization, db)


@router.get('/search')
def search_documents_and_invoices(
    q: str = '',
    mode: str = 'keyword',
    status: str | None = None,
    supplier: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    top_k: int = 20,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db)
):
    """Search invoices and documents using keyword filtering or semantic cosine similarity."""
    u, m = current_context(db, authorization)
    search_mode = (mode or 'keyword').lower().strip()
    if search_mode == 'semantic':
        items = semantic_search(db, m.organization_id, q, status, supplier, date_from, date_to, top_k=top_k)
    else:
        search_mode = 'keyword'
        items = keyword_search(db, m.organization_id, q, status, supplier, date_from, date_to, limit=top_k)
    return {'mode': search_mode, 'query': q, 'count': len(items), 'items': items}


@router.post('/invoices/cross-verify')
def cross_verify(body: CrossVerifyRequest, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    """Cross-verify two organization documents (PDF-PDF or PDF-Excel) and return mismatches."""
    u, m = current_context(db, authorization)
    doc_a = db.query(Document).filter_by(id=body.document_id_a, organization_id=m.organization_id).first()
    doc_b = db.query(Document).filter_by(id=body.document_id_b, organization_id=m.organization_id).first()
    if not doc_a or not doc_b:
        raise HTTPException(404, 'One or both documents not found')
    inv_a = db.query(Invoice).filter_by(document_id=doc_a.id).first()
    inv_b = db.query(Invoice).filter_by(document_id=doc_b.id).first()
    if not inv_a or not inv_b:
        raise HTTPException(400, 'Both documents must have extracted invoice data before cross-verification')

    items_a = [
        {'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)}
        for x in db.query(InvoiceItem).filter_by(invoice_id=inv_a.id).all()
    ]
    items_b = [
        {'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)}
        for x in db.query(InvoiceItem).filter_by(invoice_id=inv_b.id).all()
    ]

    return cross_verify_invoices(
        {'id': doc_a.id, 'filename': doc_a.filename, 'status': doc_a.status},
        serialize_invoice(inv_a, doc_a),
        items_a,
        {'id': doc_b.id, 'filename': doc_b.filename, 'status': doc_b.status},
        serialize_invoice(inv_b, doc_b),
        items_b,
    )

@router.post('/invoices/{invoice_id}/review')
def review_invoice(invoice_id: int, body: ReviewBody, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i: raise HTTPException(404, 'Invoice not found')
    if i.duplicate: raise HTTPException(400, 'Duplicate invoices must be resolved before approval')

    wf = db.query(InvoiceWorkflow).filter_by(invoice_id=i.id).first()
    if body.approved and wf and wf.requires_manager:
        if m.role not in ('owner', 'admin'):
            raise HTTPException(403, 'High-value invoice (> $5,000) requires manager or owner approval sign-off')

    i.status = 'PROCESSED' if body.approved else 'NEEDS_REVIEW'
    d = db.get(Document, i.document_id)
    d.status = i.status

    if wf:
        if body.approved:
            wf.approved_by = u.name
            wf.approved_at = datetime.utcnow()
        else:
            wf.approved_by = None
            wf.approved_at = None

    db.commit()
    audit(db, m.organization_id, u.id, 'REVIEW_APPROVED' if body.approved else 'REVIEW_REOPENED', f'invoice:{i.id}')
    return serialize_invoice(i, d)

@router.delete('/invoices/{invoice_id}')
def delete_invoice(invoice_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin')
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i: raise HTTPException(404, 'Invoice not found')
    d = db.get(Document, i.document_id)
    p = safe_path(d.storage_key)
    db.delete(i)
    db.delete(d)
    db.commit()
    if p.exists(): p.unlink()
    audit(db, m.organization_id, u.id, 'DELETE', f'invoice:{invoice_id}')
    return {'ok': True}


# ERP & ACCOUNTING INTEGRATIONS
@router.get('/invoices/{invoice_id}/erp-payload')
def erp_payload_endpoint(invoice_id: int, system: str = 'quickbooks', authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i: raise HTTPException(404, 'Invoice not found')
    items = db.query(InvoiceItem).filter_by(invoice_id=i.id).all()
    payload = get_erp_payload(system, i, items)
    return {'system': system, 'invoice_id': i.id, 'payload': payload}

@router.post('/invoices/{invoice_id}/sync-erp')
def sync_erp(invoice_id: int, body: ERPSyncRequest, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i: raise HTTPException(404, 'Invoice not found')
    if i.status != 'PROCESSED':
        raise HTTPException(400, 'Only approved and processed invoices can be synced with ERP systems')

    items = db.query(InvoiceItem).filter_by(invoice_id=i.id).all()
    payload = get_erp_payload(body.erp_system, i, items)

    webhook_url = body.webhook_url
    secret = None
    if not webhook_url:
        wh = db.query(WebhookEndpoint).filter_by(
            organization_id=m.organization_id, erp_system=body.erp_system.lower(), active=True
        ).first()
        if wh:
            webhook_url = wh.url
            secret = wh.secret

    if webhook_url:
        sync_res = dispatch_erp_webhook(webhook_url, payload, secret)
        status = 'SUCCESS' if sync_res['success'] else 'FAILED'
        resp_msg = sync_res.get('response', '')
    else:
        # Standard export generation
        status = 'SUCCESS'
        resp_msg = f"Ready for 1-click import into {body.erp_system.title()}"

    ref_id = f"{body.erp_system.upper()}-BILL-{i.id}"
    sync_record = ERPSync(
        invoice_id=i.id,
        organization_id=m.organization_id,
        system=body.erp_system,
        status=status,
        reference_id=ref_id,
        payload=json.dumps(payload),
        response=resp_msg
    )
    db.add(sync_record)
    db.commit()
    audit(db, m.organization_id, u.id, 'ERP_SYNC', f'{body.erp_system}:{i.id}')

    return {
        'ok': status == 'SUCCESS',
        'status': status,
        'system': body.erp_system,
        'reference_id': ref_id,
        'message': resp_msg,
        'payload': payload
    }


# SETTINGS & WEBHOOKS
@router.get('/settings/organization')
def org_settings(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    org = db.get(Organization, m.organization_id)
    webhooks_count = db.query(WebhookEndpoint).filter_by(organization_id=m.organization_id).count()
    return {
        'organization': {'id': org.id, 'name': org.name, 'created_at': org.created_at.isoformat()},
        'inbound_email': f"invoices+org{org.id}@securedoc.ai",
        'webhooks_count': webhooks_count,
        'approval_rules': {
            'auto_approve_under': 500.0,
            'manager_required_over': 5000.0,
            'enabled': True
        }
    }

@router.get('/settings/webhooks')
def get_webhooks(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    webhooks = db.query(WebhookEndpoint).filter_by(organization_id=m.organization_id).all()
    return {'items': [{'id': w.id, 'name': w.name, 'url': w.url, 'erp_system': w.erp_system, 'active': w.active, 'auto_sync': w.auto_sync, 'created_at': w.created_at.isoformat()} for w in webhooks]}

@router.post('/settings/webhooks')
def create_webhook(body: WebhookCreate, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin')
    wh = WebhookEndpoint(
        organization_id=m.organization_id,
        name=body.name.strip(),
        url=body.url.strip(),
        erp_system=body.erp_system.lower().strip(),
        secret=body.secret,
        active=True,
        auto_sync=body.auto_sync
    )
    db.add(wh)
    db.commit()
    audit(db, m.organization_id, u.id, 'WEBHOOK_CREATE', f'webhook:{wh.id}')
    return {'ok': True, 'id': wh.id, 'name': wh.name, 'erp_system': wh.erp_system}

@router.post('/settings/webhooks/{webhook_id}/test')
def test_webhook(webhook_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    wh = db.query(WebhookEndpoint).filter_by(id=webhook_id, organization_id=m.organization_id).first()
    if not wh: raise HTTPException(404, 'Webhook not found')
    test_payload = {
        'event': 'test.ping',
        'organization_id': m.organization_id,
        'erp_system': wh.erp_system,
        'timestamp': datetime.utcnow().isoformat(),
        'message': 'SecureDoc AI webhook verification ping.'
    }
    res = dispatch_erp_webhook(wh.url, test_payload, wh.secret)
    return res

@router.delete('/settings/webhooks/{webhook_id}')
def delete_webhook(webhook_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin')
    wh = db.query(WebhookEndpoint).filter_by(id=webhook_id, organization_id=m.organization_id).first()
    if not wh: raise HTTPException(404, 'Webhook not found')
    db.delete(wh)
    db.commit()
    return {'ok': True}


# ANALYTICS & ASSISTANT
@router.get('/analytics/overview')
def analytics(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    q = db.query(Invoice).filter_by(organization_id=m.organization_id)
    total = float(q.with_entities(func.coalesce(func.sum(Invoice.total), 0)).scalar() or 0)
    count = q.count()
    vendors = q.with_entities(func.count(func.distinct(Invoice.vendor_name))).scalar() or 0
    pending = q.filter(Invoice.status.in_(['NEEDS_REVIEW', 'DUPLICATE'])).count()
    anomalies_count = db.query(InvoiceAnomaly).filter_by(organization_id=m.organization_id).count()
    return {
        'total_documents': db.query(Document).filter_by(organization_id=m.organization_id).count(),
        'total_spending': total,
        'invoice_count': count,
        'vendors': int(vendors),
        'pending_review': pending,
        'anomalies_detected': anomalies_count
    }

@router.get('/analytics/spending')
def spending(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    rows = db.query(Invoice.invoice_date, func.sum(Invoice.total)).filter_by(organization_id=m.organization_id).group_by(Invoice.invoice_date).order_by(Invoice.invoice_date).all()
    vendors = db.query(Invoice.vendor_name, func.sum(Invoice.total)).filter_by(organization_id=m.organization_id).group_by(Invoice.vendor_name).order_by(func.sum(Invoice.total).desc()).limit(10).all()
    return {'by_date': [{'date': x[0], 'amount': float(x[1] or 0)} for x in rows], 'by_vendor': [{'vendor': x[0] or 'Unknown', 'amount': float(x[1] or 0)} for x in vendors]}

@router.get('/notifications')
def notifications(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    return {'items': [{'id': n.id, 'title': n.title, 'message': n.message, 'read': n.read, 'created_at': n.created_at.isoformat()} for n in db.query(Notification).filter_by(organization_id=m.organization_id, user_id=u.id).order_by(Notification.created_at.desc()).limit(20).all()]}

@router.post('/notifications/{notification_id}/read')
def notification_read(notification_id: int, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    n = db.query(Notification).filter_by(id=notification_id, organization_id=m.organization_id, user_id=u.id).first()
    if not n: raise HTTPException(404, 'Notification not found')
    n.read = True
    db.commit()
    return {'ok': True}

@router.get('/audit-logs')
def audit_logs(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    return {'items': [{'action': x.action, 'resource': x.resource, 'created_at': x.created_at.isoformat()} for x in db.query(AuditLog).filter_by(organization_id=m.organization_id).order_by(AuditLog.created_at.desc()).limit(100).all()]}

@router.post('/assistant/query')
def assistant(body: AssistantQuery, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    q = body.question.lower().strip()
    invq = db.query(Invoice).filter_by(organization_id=m.organization_id)
    sources = []
    if re.search(r'\b(pending|review)\b', q):
        query = invq.filter(Invoice.status.in_(['NEEDS_REVIEW', 'DUPLICATE']))
        answer = f'There are {query.count()} invoices needing review.'
        sources = [x.id for x in query.limit(10).all()]
    elif 'top' in q and 'vendor' in q:
        rows = db.query(Invoice.vendor_name, func.sum(Invoice.total).label('amount')).filter_by(organization_id=m.organization_id).group_by(Invoice.vendor_name).order_by(func.sum(Invoice.total).desc()).limit(5).all()
        answer = 'Top vendors by spending: ' + ', '.join(f'{x[0] or "Unknown"} — {float(x[1] or 0):,.2f}' for x in rows) if rows else 'There is not enough invoice data yet.'
    elif 'fraud' in q or 'anomaly' in q or 'alert' in q:
        anoms = db.query(InvoiceAnomaly).filter_by(organization_id=m.organization_id).order_by(InvoiceAnomaly.created_at.desc()).limit(5).all()
        if anoms:
            answer = f"Detected {len(anoms)} recent anomalies: " + "; ".join(f"[{a.severity}] {a.title}: {a.description}" for a in anoms)
            sources = [a.invoice_id for a in anoms]
        else:
            answer = "No security or fraud anomalies detected in your organization's invoices."
    elif any(w in q for w in ['how much', 'spend', 'spent', 'total spending']):
        vendor = None
        for i in invq.with_entities(Invoice.vendor_name).distinct().all():
            if i[0] and i[0].lower() in q:
                vendor = i[0]
                break
        query = invq.filter(Invoice.vendor_name == vendor) if vendor else invq
        matching = query.order_by(Invoice.created_at.desc()).all()
        currency_totals: dict[str, float] = {}
        missing_currency_count = 0
        missing_currency_sum = 0.0
        for inv in matching:
            if inv.total is None:
                continue
            curr = (inv.currency or '').strip().upper()
            if curr:
                currency_totals[curr] = currency_totals.get(curr, 0.0) + float(inv.total)
            else:
                missing_currency_count += 1
                missing_currency_sum += float(inv.total)
        scope_label = f' with {vendor}' if vendor else ''
        if currency_totals:
            totals_str = '; '.join(f'{curr} {amt:,.2f}' for curr, amt in sorted(currency_totals.items()))
            answer = f'Total spending{scope_label}: {totals_str}.'
            if missing_currency_count:
                answer += f' Excluded {missing_currency_count} invoice(s) with null currency (unconverted sum: {missing_currency_sum:,.2f}).'
        elif missing_currency_count:
            answer = f'No invoices with a known currency were found{f" for {vendor}" if vendor else ""}; {missing_currency_count} invoice(s) have null currency (unconverted sum: {missing_currency_sum:,.2f}).'
        else:
            answer = f'There is no spending data yet{f" for {vendor}" if vendor else ""}.'
        sources = [x.id for x in matching[:10]]
    elif 'count' in q or 'how many invoice' in q:
        answer = f'There are {invq.count()} invoices in your workspace.'
        sources = [x.id for x in invq.order_by(Invoice.created_at.desc()).limit(10).all()]
    else:
        answer = 'I can answer spending, vendor, invoice-count, review-status, and anomaly questions using your stored invoice data.'
    db.add(AIQuery(organization_id=m.organization_id, user_id=u.id, question=body.question, answer=answer))
    db.commit()
    return {'answer': answer, 'sources': sources}


# EXPORT REPORTS
def rows_for_org(db, m):
    return db.query(Invoice).filter_by(organization_id=m.organization_id).order_by(Invoice.created_at.desc()).all()

@router.get('/reports/export.csv')
def export_csv(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['Invoice Number', 'Vendor', 'Date', 'Due Date', 'Subtotal', 'Discount', 'Tax', 'Total', 'Currency', 'Status', 'Confidence'])
    for i in rows_for_org(db, m):
        w.writerow([i.invoice_number, i.vendor_name, i.invoice_date, i.due_date, i.subtotal, i.discount, i.tax, i.total, i.currency, i.status, i.confidence])
    return StreamingResponse(iter([out.getvalue()]), media_type='text/csv', headers={'Content-Disposition': 'attachment; filename=securedoc-invoices.csv'})

@router.get('/reports/export.xlsx')
def export_xlsx(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = 'Invoices'
    ws.append(['Invoice Number', 'Vendor', 'Date', 'Due Date', 'Subtotal', 'Discount', 'Tax', 'Total', 'Currency', 'Status', 'Confidence'])
    for i in rows_for_org(db, m):
        ws.append([i.invoice_number, i.vendor_name, i.invoice_date, i.due_date, float(i.subtotal or 0), float(i.discount or 0), float(i.tax or 0), float(i.total or 0), i.currency, i.status, float(i.confidence or 0)])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': 'attachment; filename=securedoc-invoices.xlsx'})

@router.get('/reports/export.pdf')
def export_pdf(authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    data = [['Invoice', 'Vendor', 'Date', 'Total', 'Status']]
    for i in rows_for_org(db, m):
        data.append([i.invoice_number or '-', i.vendor_name or 'Unknown', i.invoice_date or '-', f'{float(i.total or 0):,.2f} {i.currency or ""}', i.status])
    story = [
        Paragraph(f'{db.get(Organization, m.organization_id).name} — Invoice Report', styles['Title']),
        Spacer(1, 12),
        Paragraph(f'Generated {datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")}', styles['Normal']),
        Spacer(1, 12),
        Table(data, repeatRows=1)
    ]
    story[-1].setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#eef2ff')), ('GRID', (0, 0), (-1, -1), 0.4, colors.grey), ('FONTSIZE', (0, 0), (-1, -1), 8), ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    doc.build(story)
    buf.seek(0)
    return StreamingResponse(buf, media_type='application/pdf', headers={'Content-Disposition': 'attachment; filename=securedoc-invoice-report.pdf'})
