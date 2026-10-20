import re
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.entities import Invoice, InvoiceItem, InvoiceAnomaly, VendorKnownDetail

def extract_bank_details(text: str) -> Dict[str, Optional[str]]:
    iban = None
    account_no = None
    routing = None

    # IBAN search (Standard International Bank Account Number)
    iban_match = re.search(r'\b([A-Z]{2}\d{2}[A-Z0-9]{11,30})\b', text)
    if iban_match:
        iban = iban_match.group(1).strip()

    # Bank account number
    acct_match = re.search(r'(?:account\s*(?:number|no\.?|#)|acct\s*(?:no\.?|#)|bank\s*a/c|a/c\s*no\.?)\s*[:#–-]?\s*([0-9A-Z-]{6,24})', text, re.I)
    if acct_match:
        account_no = acct_match.group(1).strip()

    # Routing / Sort code
    routing_match = re.search(r'(?:routing\s*(?:number|no\.?|#)?|sort\s*code|swift|bic)\s*[:#–-]?\s*([0-9A-Z-]{6,12})', text, re.I)
    if routing_match:
        routing = routing_match.group(1).strip()

    return {
        'iban': iban,
        'bank_account': account_no,
        'routing_number': routing
    }

def analyze_invoice_anomalies(
    db: Session,
    invoice: Invoice,
    items: List[Dict[str, Any]],
    raw_text: str = ''
) -> List[Dict[str, Any]]:
    anomalies: List[Dict[str, Any]] = []
    org_id = invoice.organization_id
    vendor_name = (invoice.vendor_name or '').strip()
    currency = invoice.currency or 'USD'
    curr_total = float(invoice.total or 0)

    if not vendor_name or vendor_name.lower() in ('unknown', 'unknown vendor', ''):
        return anomalies

    # 1. Check if First-Time Vendor
    prior_invoices = db.query(Invoice).filter(
        Invoice.organization_id == org_id,
        Invoice.vendor_name.ilike(vendor_name),
        Invoice.id != invoice.id
    ).all()

    if not prior_invoices:
        anom = {
            'anomaly_type': 'NEW_VENDOR',
            'severity': 'INFO',
            'title': f'First-Time Vendor: {vendor_name}',
            'description': f"This is the first invoice recorded for '{vendor_name}' in your organization. Please ensure supplier onboarding verification."
        }
        anomalies.append(anom)
    else:
        # Check for Unusual High Value (> 3x historical average for this vendor)
        prior_totals = [float(inv.total or 0) for inv in prior_invoices if float(inv.total or 0) > 0]
        if prior_totals:
            avg_total = sum(prior_totals) / len(prior_totals)
            if curr_total >= 3.0 * avg_total and curr_total > 1000:
                anom = {
                    'anomaly_type': 'HIGH_VALUE_FOR_VENDOR',
                    'severity': 'WARNING',
                    'title': f'Unusually High Invoice Amount',
                    'description': f"Invoice total ({currency} {curr_total:,.2f}) is significantly higher (avg: {currency} {avg_total:,.2f}) than typical invoices from {vendor_name}."
                }
                anomalies.append(anom)

    # 2. Check Bank Account / Remit Details for Fraud Prevention
    bank_info = extract_bank_details(raw_text)
    detected_acct = bank_info.get('bank_account') or bank_info.get('iban')

    if detected_acct:
        known_detail = db.query(VendorKnownDetail).filter(
            VendorKnownDetail.organization_id == org_id,
            VendorKnownDetail.vendor_name.ilike(vendor_name)
        ).first()

        if known_detail:
            recorded = known_detail.bank_account or known_detail.iban
            if recorded and detected_acct.replace('-', '').lower() != recorded.replace('-', '').lower():
                # Flag critical fraud warning!
                anom = {
                    'anomaly_type': 'NEW_BANK_ACCOUNT',
                    'severity': 'CRITICAL',
                    'title': '🚨 Suspicious Bank Account Details Detected',
                    'description': f"Payment remit details ({detected_acct}) DO NOT MATCH the registered bank records on file ({recorded}) for {vendor_name}. Review immediately before paying to prevent invoice redirect fraud."
                }
                anomalies.append(anom)
        else:
            # Register known bank details for future invoices from this vendor
            new_detail = VendorKnownDetail(
                organization_id=org_id,
                vendor_name=vendor_name,
                bank_account=bank_info.get('bank_account'),
                iban=bank_info.get('iban'),
                routing_number=bank_info.get('routing_number'),
                last_seen=datetime.utcnow()
            )
            db.add(new_detail)
            db.commit()

    # 3. Item Price Increase Detection vs Historical Purchases
    if items and prior_invoices:
        prior_invoice_ids = [inv.id for inv in prior_invoices]
        historical_items = db.query(InvoiceItem, Invoice.invoice_number, Invoice.invoice_date).join(
            Invoice, InvoiceItem.invoice_id == Invoice.id
        ).filter(
            InvoiceItem.invoice_id.in_(prior_invoice_ids)
        ).order_by(Invoice.created_at.desc()).all()

        for curr_item in items:
            curr_desc = (curr_item.get('description') or '').strip().lower()
            curr_price = float(curr_item.get('unit_price') or 0)
            if not curr_desc or curr_price <= 0:
                continue

            # Look for matching description in historical items
            for hist_item, hist_inv_num, hist_inv_date in historical_items:
                h_desc = (hist_item.description or '').strip().lower()
                h_price = float(hist_item.unit_price or 0)

                # Check if descriptions are identical or closely matching
                is_match = (curr_desc == h_desc) or (len(curr_desc) > 5 and curr_desc in h_desc) or (len(h_desc) > 5 and h_desc in curr_desc)
                if is_match and h_price > 0:
                    price_diff = curr_price - h_price
                    pct_increase = (price_diff / h_price) * 100.0
                    if pct_increase >= 10.0:  # 10% or more price increase
                        anom = {
                            'anomaly_type': 'PRICE_INCREASE',
                            'severity': 'WARNING',
                            'title': f"Price Increase: {curr_item.get('description')}",
                            'description': f"Unit price rose by {pct_increase:.1f}% (was {currency} {h_price:,.2f} on invoice #{hist_inv_num}, now {currency} {curr_price:,.2f})."
                        }
                        anomalies.append(anom)
                        break  # Report once per current item

    # Save anomalies to database
    for a in anomalies:
        record = InvoiceAnomaly(
            invoice_id=invoice.id,
            organization_id=org_id,
            anomaly_type=a['anomaly_type'],
            severity=a['severity'],
            title=a['title'],
            description=a['description']
        )
        db.add(record)
    db.commit()

    return anomalies
