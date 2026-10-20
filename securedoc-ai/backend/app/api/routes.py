import os, hashlib, csv, io, re, uuid, zipfile, base64, json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile, Query
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_
from app.database.db import get_db
from app.models.entities import *
from app.security.auth import hash_password, verify_password, make_token, current_context, require_role
from app.services.ai import AIService
from app.services.extractor import extract_text, classify_document
from app.services.excel_service import extract_excel_invoice_data
from app.services.validation import validate_invoice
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
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'application/vnd.ms-excel',
    'text/csv',
    'application/csv',
    'text/plain',
    'application/octet-stream',
    'application/zip',
    'application/x-zip-compressed',
}
ALLOWED_EXT = {'.pdf', '.jpg', '.jpeg', '.png', '.xlsx', '.xls', '.csv', '.zip'}
MAX = 10 * 1024 * 1024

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

class InvoiceUpdate(BaseModel):
    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    subtotal: float | None = None
    discount: float | None = None
    tax: float | None = None
    total: float | None = None
    currency: str | None = None
    status: str | None = None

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
    db.add(AuditLog(organization_id=org, user_id=user, action=action, resource=resource))
    db.commit()

def serialize_invoice(i, doc=None):
    return {
        'id': i.id,
        'document_id': i.document_id,
        'invoice_number': i.invoice_number,
        'vendor': i.vendor_name,
        'date': i.invoice_date,
        'due_date': i.due_date,
        'subtotal': float(i.subtotal or 0),
        'discount': float(i.discount or 0),
        'tax': float(i.tax or 0),
        'amount': float(i.total or 0),
        'currency': i.currency,
        'status': i.status,
        'confidence': float(i.confidence or 0),
        'duplicate': i.duplicate,
        'filename': doc.filename if doc else None,
        'created_at': i.created_at.isoformat()
    }

def safe_path(key):
    p = (STORAGE / key).resolve()
    if STORAGE not in p.parents:
        raise HTTPException(400, 'Invalid storage key')
    return p

def validate_result_payload(result):
    if not isinstance(result, dict):
        raise ValueError('AI returned invalid data')
    for k in ['subtotal', 'discount', 'tax', 'total', 'confidence']:
        try:
            result[k] = float(result.get(k) or 0)
        except Exception:
            result[k] = 0.0
    result['items'] = result.get('items') if isinstance(result.get('items'), list) else []
    return result

def process_single_invoice_data(
    data: bytes,
    filename: str,
    mime_type: str,
    org_id: int,
    user_id: int,
    db: Session
) -> dict:
    suffix = Path(filename).suffix.lower()
    digest = hashlib.sha256(data).hexdigest()
    key = f'{org_id}/{digest}_{uuid.uuid4().hex[:8]}{suffix}'
    path = safe_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

    is_excel = suffix in ('.xlsx', '.xls')
    initial_stage = 'READING_WORKBOOK' if is_excel else 'TEXT_EXTRACTION'
    doc = Document(
        organization_id=org_id,
        filename=filename,
        mime_type=mime_type or 'application/octet-stream',
        storage_key=key,
        file_hash=digest,
        status='PROCESSING'
    )
    db.add(doc)
    db.flush()
    job = ProcessingJob(document_id=doc.id, status='PROCESSING', stage=initial_stage)
    db.add(job)
    db.commit()

    try:
        if is_excel:
            job.stage = 'DETECTING_STRUCTURE'
            db.commit()
            excel_res = extract_excel_invoice_data(str(path), filename)
            if not excel_res.get('is_supported'):
                doc.status = 'UNSUPPORTED' if excel_res.get('status') != 'FAILED' else 'FAILED'
                job.stage = 'DOCUMENT_TYPE_DETECTION' if doc.status == 'UNSUPPORTED' else 'FILE_VALIDATION'
                job.status = 'FAILED'
                job.error_message = excel_res.get('message', "This Excel file could be opened successfully, but we couldn't identify it as an invoice.")
                db.commit()
                return {
                    'status': doc.status,
                    'document_id': doc.id,
                    'processing_job_id': job.id,
                    'id': doc.id,
                    'filename': doc.filename,
                    'document_type': excel_res.get('doc_type', 'unsupported_spreadsheet'),
                    'message': job.error_message,
                    'details': excel_res.get('reason', ''),
                    'created_at': doc.created_at.isoformat()
                }
            result = excel_res
            sheet_name = excel_res.get('sheet_name', 'Sheet1')
            text = f"Excel Invoice: {filename}\nSheet: {sheet_name}"
            doc.extracted_text = text
            db.commit()
        else:
            job.stage = 'TEXT_EXTRACTION'
            db.commit()
            text = extract_text(str(path), mime_type, filename)
            doc.extracted_text = text
            db.commit()

            job.stage = 'DOCUMENT_TYPE_DETECTION'
            db.commit()
            classification = classify_document(text, filename)
            if not classification.get('is_supported'):
                doc.status = 'UNSUPPORTED'
                job.stage = 'DOCUMENT_TYPE_DETECTION'
                job.status = 'FAILED'
                job.error_message = classification.get('reason', "This document could not be identified as an invoice or receipt.")
                db.commit()
                return {
                    'status': 'UNSUPPORTED',
                    'document_id': doc.id,
                    'processing_job_id': job.id,
                    'id': doc.id,
                    'filename': doc.filename,
                    'document_type': classification.get('doc_type', 'unsupported'),
                    'message': job.error_message,
                    'created_at': doc.created_at.isoformat()
                }

            job.stage = 'AI_EXTRACTION'
            db.commit()
            ai = AIService()
            raw_result = await_ai_or_rules(ai, text, filename)
            result = validate_result_payload(raw_result)

        job.stage = 'VALIDATING_TOTALS'
        db.commit()
        subtotal = Decimal(str(result.get('subtotal') or 0))
        discount = Decimal(str(result.get('discount') or 0))
        tax = Decimal(str(result.get('tax') or 0))
        total = Decimal(str(result.get('total') or 0))

        vr_data = validate_invoice(result.get('items', []), subtotal, discount, tax, total)
        review_reasons = []
        if not vr_data['valid']:
            review_reasons.append(f"Calculation difference of {vr_data['difference']} {result.get('currency', 'USD')}")
        if not result.get('vendor_name') or result.get('vendor_name') == 'Unknown Vendor':
            review_reasons.append("Vendor name could not be reliably extracted")
        if not result.get('invoice_number'):
            review_reasons.append("Invoice number missing")
        if float(result.get('confidence') or 0) < 65:
            review_reasons.append("Extraction confidence score is below review threshold")

        inv_status = 'PROCESSED' if not review_reasons else 'NEEDS_REVIEW'

        inv = Invoice(
            organization_id=org_id,
            document_id=doc.id,
            invoice_number=str(result.get('invoice_number') or filename.rsplit('.', 1)[0])[:120],
            vendor_name=str(result.get('vendor_name') or 'Unknown Vendor')[:200],
            invoice_date=str(result.get('invoice_date') or datetime.utcnow().date().isoformat())[:30],
            due_date=str(result.get('due_date') or '')[:30] if result.get('due_date') else None,
            subtotal=float(subtotal),
            discount=float(discount),
            tax=float(tax),
            total=float(total),
            currency=str(result.get('currency') or 'USD')[:8],
            status=inv_status,
            confidence=float(result.get('confidence') or 80.0),
            validation_difference=float(vr_data['difference']),
            duplicate=False
        )
        db.add(inv)
        db.flush()

        vr = ValidationResult(
            invoice_id=inv.id,
            valid=vr_data['valid'],
            difference=float(vr_data['difference']),
            message=vr_data['message']
        )
        db.add(vr)

        for item_data in result.get('items', []):
            db.add(InvoiceItem(
                invoice_id=inv.id,
                description=str(item_data.get('description', 'Item'))[:500],
                quantity=float(item_data.get('quantity', 1)),
                unit_price=float(item_data.get('unit_price', 0)),
                total=float(item_data.get('total', 0))
            ))
        db.commit()

        # DUPLICATE DETECTION
        job.stage = 'CHECKING_DUPLICATES'
        db.commit()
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
        if not dup and raw_inv_num and len(raw_inv_num) >= 3 and raw_inv_num.lower() not in ('unknown', 'n/a', 'none', 'null', 'undefined', 'no_invoice_num'):
            existing_inv = db.query(Invoice).filter(
                Invoice.organization_id == org_id,
                Invoice.invoice_number == raw_inv_num,
                Invoice.id != inv.id
            ).first()
            if existing_inv:
                dup = existing_inv

        if dup:
            inv.duplicate = True
            inv.status = 'DUPLICATE'

        items_serialized = [
            {'id': x.id, 'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)}
            for x in db.query(InvoiceItem).filter_by(invoice_id=inv.id).all()
        ]

        # VENDOR INTELLIGENCE & ANOMALY DETECTION
        anomalies_list = analyze_invoice_anomalies(db, inv, items_serialized, text or '')
        has_critical = any(a.get('severity') == 'CRITICAL' for a in anomalies_list)
        if has_critical:
            inv.status = 'NEEDS_REVIEW'

        # APPROVAL HIERARCHY & WORKFLOW RULES
        workflow_data = evaluate_approval_workflow(db, inv, vr.valid, has_critical)

        # ERP AUTO-SYNC IF APPROVED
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
        job.stage = 'COMPLETED'
        job.status = 'COMPLETED'
        job.completed_at = datetime.utcnow()
        db.add(Notification(organization_id=org_id, user_id=user_id, title='Invoice processed', message=f'{doc.filename} is ready for review.'))
        db.commit()
        audit(db, org_id, user_id, 'UPLOAD_PROCESS', f'invoice:{inv.id}')

        return {
            **serialize_invoice(inv, doc),
            'id': inv.id,
            'invoice_id': inv.id,
            'document_id': doc.id,
            'processing_job_id': job.id,
            'document_type': 'excel_invoice' if is_excel else 'invoice',
            'review_reasons': review_reasons,
            'validation': {'valid': vr.valid, 'difference': float(vr.difference), 'message': vr.message},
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
            'processing': {'status': job.status, 'stage': job.stage, 'error': job.error_message}
        }
    except Exception as e:
        db.rollback()
        doc = db.get(Document, doc.id)
        job = db.get(ProcessingJob, job.id)
        doc.status = 'FAILED'
        job.status = 'FAILED'
        job.stage = 'FAILED'
        job.error_message = str(e)[:500]
        db.commit()
        return {
            'status': 'FAILED',
            'document_id': doc.id,
            'processing_job_id': job.id,
            'id': doc.id,
            'filename': doc.filename,
            'document_type': 'unsupported',
            'message': "We couldn't process this document.",
            'error': str(e)[:200]
        }

def await_ai_or_rules(ai: AIService, text: str, filename: str) -> dict:
    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # If in async loop, create task or use rule fallback synchronously
            from app.services.extractor import parse_invoice
            return parse_invoice(text, filename)
        else:
            return loop.run_until_complete(ai.extract_invoice(text, filename))
    except Exception:
        from app.services.extractor import parse_invoice
        return parse_invoice(text, filename)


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
async def upload(file: UploadFile = File(...), authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    suffix = Path(file.filename or 'document').suffix.lower()
    if file.content_type not in ALLOWED and suffix not in ALLOWED_EXT:
        raise HTTPException(400, 'Only PDF, JPG, PNG, Excel (.xlsx, .xls), CSV, and ZIP archives are supported')
    data = await file.read()
    if len(data) > MAX:
        raise HTTPException(413, 'Maximum file size is 10 MB')

    # BATCH ZIP INTAKE
    if suffix == '.zip':
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                batch_results = []
                for entry_name in z.namelist():
                    if entry_name.endswith('/') or entry_name.startswith('__MACOSX') or Path(entry_name).name.startswith('.'):
                        continue
                    entry_suffix = Path(entry_name).suffix.lower()
                    if entry_suffix not in ALLOWED_EXT or entry_suffix == '.zip':
                        continue
                    entry_data = z.read(entry_name)
                    if len(entry_data) > MAX or len(entry_data) == 0:
                        continue
                    res = process_single_invoice_data(
                        data=entry_data,
                        filename=Path(entry_name).name,
                        mime_type='application/pdf' if entry_suffix == '.pdf' else 'application/octet-stream',
                        org_id=m.organization_id,
                        user_id=u.id,
                        db=db
                    )
                    batch_results.append(res)
                return {
                    'status': 'BATCH_COMPLETED',
                    'is_batch': True,
                    'filename': file.filename,
                    'total_files': len(batch_results),
                    'items': batch_results
                }
        except Exception as e:
            raise HTTPException(400, f'Invalid or corrupted ZIP archive: {str(e)[:150]}')

    # SINGLE DOCUMENT
    return process_single_invoice_data(
        data=data,
        filename=file.filename or 'document',
        mime_type=file.content_type or 'application/octet-stream',
        org_id=m.organization_id,
        user_id=u.id,
        db=db
    )


# EMAIL INBOUND INTAKE
@router.post('/documents/email-inbound')
def email_inbound(payload: EmailInboundPayload, db: Session = Depends(get_db)):
    # Identify organization by recipient address pattern (e.g. invoices+org1@securedoc.ai)
    org = None
    recipient = payload.recipient.lower()
    m_org = re.search(r'invoices\+(?:org)?(\d+)@', recipient)
    if m_org:
        org_id = int(m_org.group(1))
        org = db.get(Organization, org_id)

    if not org:
        # Default to first organization or demo
        org = db.query(Organization).first()
        if not org:
            raise HTTPException(404, 'No organization found for inbound email')

    # Get system user or first owner for audit/notification
    member = db.query(OrganizationMember).filter_by(organization_id=org.id).first()
    user_id = member.user_id if member else 1

    processed_items = []
    for att in payload.attachments:
        try:
            att_data = base64.b64decode(att.content_base64)
            res = process_single_invoice_data(
                data=att_data,
                filename=att.filename,
                mime_type=att.mime_type,
                org_id=org.id,
                user_id=user_id,
                db=db
            )
            processed_items.append(res)
        except Exception as e:
            processed_items.append({'filename': att.filename, 'status': 'FAILED', 'error': str(e)})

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
    u, m = current_context(db, authorization)
    doc = db.query(Document).filter_by(id=document_id, organization_id=m.organization_id).first()
    if not doc:
        raise HTTPException(404, 'Document not found')
    job = db.query(ProcessingJob).filter_by(document_id=doc.id).order_by(ProcessingJob.created_at.desc()).first()
    inv = db.query(Invoice).filter_by(document_id=doc.id).first()

    stage = job.stage if job else 'COMPLETED'
    job_status = job.status if job else doc.status
    error_msg = job.error_message if job else None

    res = {
        'document_id': doc.id,
        'id': inv.id if inv else doc.id,
        'invoice_id': inv.id if inv else None,
        'filename': doc.filename,
        'status': inv.status if inv else doc.status,
        'job_status': job_status,
        'stage': stage,
        'error': error_msg,
        'created_at': doc.created_at.isoformat()
    }

    if inv:
        res.update(serialize_invoice(inv, doc))
        res['document_type'] = 'excel_invoice' if doc.filename.endswith(('.xlsx', '.xls')) else 'invoice'
        vr = db.query(ValidationResult).filter_by(invoice_id=inv.id).first()
        items = db.query(InvoiceItem).filter_by(invoice_id=inv.id).all()
        wf = db.query(InvoiceWorkflow).filter_by(invoice_id=inv.id).first()
        anomalies = db.query(InvoiceAnomaly).filter_by(invoice_id=inv.id).all()

        res['validation'] = {'valid': vr.valid, 'difference': float(vr.difference), 'message': vr.message} if vr else None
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
    u, m = current_context(db, authorization)
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i: raise HTTPException(404, 'Invoice not found')
    d = db.get(Document, i.document_id)
    v = db.query(ValidationResult).filter_by(invoice_id=i.id).first()
    items = db.query(InvoiceItem).filter_by(invoice_id=i.id).all()
    job = db.query(ProcessingJob).filter_by(document_id=i.document_id).order_by(ProcessingJob.created_at.desc()).first()
    wf = db.query(InvoiceWorkflow).filter_by(invoice_id=i.id).first()
    anomalies = db.query(InvoiceAnomaly).filter_by(invoice_id=i.id).all()
    syncs = db.query(ERPSync).filter_by(invoice_id=i.id).order_by(ERPSync.created_at.desc()).all()

    return {
        **serialize_invoice(i, d),
        'validation': {'valid': v.valid, 'difference': float(v.difference), 'message': v.message} if v else None,
        'items': [{'id': x.id, 'description': x.description, 'quantity': float(x.quantity), 'unit_price': float(x.unit_price), 'total': float(x.total)} for x in items],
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
        'processing': {'status': job.status, 'stage': job.stage, 'error': job.error_message} if job else None
    }

@router.patch('/invoices/{invoice_id}')
def update_invoice(invoice_id: int, body: InvoiceUpdate, authorization: str | None = Header(None), db: Session = Depends(get_db)):
    u, m = current_context(db, authorization)
    require_role(m, 'owner', 'admin', 'member')
    i = db.query(Invoice).filter_by(id=invoice_id, organization_id=m.organization_id).first()
    if not i: raise HTTPException(404, 'Invoice not found')
    for k, v in body.model_dump(exclude_none=True).items(): setattr(i, k, v)
    if i.status == 'PROCESSED' and abs(float(i.validation_difference or 0)) > 0.01:
        i.status = 'NEEDS_REVIEW'
    db.commit()
    audit(db, m.organization_id, u.id, 'UPDATE', f'invoice:{i.id}')
    return serialize_invoice(i, db.get(Document, i.document_id))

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
    if 'pending' in q or 'review' in q:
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
        amount = float(query.with_entities(func.coalesce(func.sum(Invoice.total), 0)).scalar() or 0)
        answer = f'Total spending{f" with {vendor}" if vendor else ""} is {amount:,.2f} BDT.'
        sources = [x.id for x in query.order_by(Invoice.created_at.desc()).limit(10).all()]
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
