from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.models.entities import Invoice, InvoiceWorkflow

def evaluate_approval_workflow(
    db: Session,
    invoice: Invoice,
    math_valid: bool,
    has_critical_anomaly: bool = False
) -> Dict[str, Any]:
    """
    Evaluates automated routing rules:
    - Invoices under $500 (or equivalent): auto-approve if math is 100% valid and no critical fraud alerts.
    - Invoices $500 - $5,000: standard review.
    - Invoices over $5,000: requires manager approval.
    """
    total = float(invoice.total or 0)
    currency = (invoice.currency or 'USD').upper()

    # Normalize to approximate USD comparison (1 USD ~ 120 BDT, ~0.92 EUR)
    equiv_usd = total
    if currency == 'BDT':
        equiv_usd = total / 120.0
    elif currency == 'EUR':
        equiv_usd = total / 0.92

    approval_tier = 'STANDARD'
    auto_approved = False
    requires_manager = False
    threshold_note = ''

    if equiv_usd <= 500.0:
        if math_valid and not invoice.duplicate and not has_critical_anomaly:
            approval_tier = 'AUTO_APPROVED'
            auto_approved = True
            threshold_note = f"Under $500 limit ({currency} {total:,.2f}) with 100% calculation validity. Auto-approved by SecureDoc AI policy."
            # Set invoice status to PROCESSED directly
            invoice.status = 'PROCESSED'
        else:
            approval_tier = 'STANDARD'
            reasons = []
            if not math_valid: reasons.append("calculation mismatch")
            if invoice.duplicate: reasons.append("duplicate detected")
            if has_critical_anomaly: reasons.append("security warning")
            threshold_note = f"Under $500 limit, but requires manual review due to {', '.join(reasons)}."
    elif equiv_usd > 5000.0:
        approval_tier = 'MANAGER_REQUIRED'
        requires_manager = True
        threshold_note = f"High-value invoice exceeding $5,000 threshold ({currency} {total:,.2f}). Requires manager/executive sign-off."
        # High value invoices must always stay in NEEDS_REVIEW until a manager approves
        if invoice.status == 'PROCESSED':
            invoice.status = 'NEEDS_REVIEW'
    else:
        approval_tier = 'STANDARD'
        threshold_note = f"Standard expense tier ({currency} {total:,.2f}). Ready for reviewer sign-off."

    wf = db.query(InvoiceWorkflow).filter_by(invoice_id=invoice.id).first()
    if not wf:
        wf = InvoiceWorkflow(
            invoice_id=invoice.id,
            organization_id=invoice.organization_id,
            approval_tier=approval_tier,
            auto_approved=auto_approved,
            requires_manager=requires_manager,
            threshold_note=threshold_note,
            approved_by="SecureDoc AI Auto-Policy" if auto_approved else None,
            approved_at=datetime.utcnow() if auto_approved else None
        )
        db.add(wf)
    else:
        wf.approval_tier = approval_tier
        wf.auto_approved = auto_approved
        wf.requires_manager = requires_manager
        wf.threshold_note = threshold_note
        if auto_approved:
            wf.approved_by = "SecureDoc AI Auto-Policy"
            wf.approved_at = datetime.utcnow()
    db.commit()

    return {
        'approval_tier': wf.approval_tier,
        'auto_approved': wf.auto_approved,
        'requires_manager': wf.requires_manager,
        'threshold_note': wf.threshold_note,
        'approved_by': wf.approved_by,
        'approved_at': wf.approved_at.isoformat() if wf.approved_at else None
    }
