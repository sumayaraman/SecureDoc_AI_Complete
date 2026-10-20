import json
import urllib.request
import urllib.error
from datetime import datetime
from typing import Any, Dict, List, Optional

def generate_quickbooks_bill(invoice: Any, items: List[Any]) -> Dict[str, Any]:
    lines = []
    for idx, item in enumerate(items, 1):
        desc = getattr(item, 'description', None) or item.get('description', f'Item {idx}')
        qty = float(getattr(item, 'quantity', None) or item.get('quantity', 1))
        unit_price = float(getattr(item, 'unit_price', None) or item.get('unit_price', 0))
        total = float(getattr(item, 'total', None) or item.get('total', qty * unit_price))
        lines.append({
            "LineNum": idx,
            "Description": desc,
            "Amount": total,
            "DetailType": "ItemBasedExpenseLineDetail",
            "ItemBasedExpenseLineDetail": {
                "UnitPrice": unit_price,
                "Qty": qty,
                "ItemRef": {
                    "name": desc[:50],
                    "value": str(idx)
                }
            }
        })
    if not lines:
        lines.append({
            "LineNum": 1,
            "Description": "Invoice Expense",
            "Amount": float(getattr(invoice, 'total', None) or invoice.get('total', 0)),
            "DetailType": "AccountBasedExpenseLineDetail",
            "AccountBasedExpenseLineDetail": {
                "AccountRef": {
                    "value": "AccountsPayable"
                }
            }
        })
    inv_num = getattr(invoice, 'invoice_number', None) or invoice.get('invoice_number', 'INV-DRAFT')
    vendor = getattr(invoice, 'vendor_name', None) or invoice.get('vendor_name', 'Vendor')
    inv_date = getattr(invoice, 'invoice_date', None) or invoice.get('invoice_date', datetime.utcnow().strftime('%Y-%m-%d'))
    due_date = getattr(invoice, 'due_date', None) or invoice.get('due_date', '')
    total_amt = float(getattr(invoice, 'total', None) or invoice.get('total', 0))
    currency = getattr(invoice, 'currency', None) or invoice.get('currency', 'USD')

    return {
        "Bill": {
            "DocNumber": inv_num,
            "TxnDate": inv_date,
            "DueDate": due_date or inv_date,
            "TotalAmt": total_amt,
            "CurrencyRef": {
                "value": currency
            },
            "VendorRef": {
                "name": vendor,
                "value": "VENDOR-" + "".join(c for c in vendor if c.isalnum()).upper()[:10]
            },
            "Line": lines,
            "PrivateNote": f"Auto-synced from SecureDoc AI - Invoice #{inv_num}"
        }
    }

def generate_xero_invoice(invoice: Any, items: List[Any]) -> Dict[str, Any]:
    lines = []
    for item in items:
        desc = getattr(item, 'description', None) or item.get('description', 'Item')
        qty = float(getattr(item, 'quantity', None) or item.get('quantity', 1))
        unit_price = float(getattr(item, 'unit_price', None) or item.get('unit_price', 0))
        lines.append({
            "Description": desc,
            "Quantity": qty,
            "UnitAmount": unit_price,
            "AccountCode": "200"
        })
    if not lines:
        lines.append({
            "Description": "General Invoice Expense",
            "Quantity": 1,
            "UnitAmount": float(getattr(invoice, 'total', None) or invoice.get('total', 0)),
            "AccountCode": "200"
        })
    inv_num = getattr(invoice, 'invoice_number', None) or invoice.get('invoice_number', 'INV-DRAFT')
    vendor = getattr(invoice, 'vendor_name', None) or invoice.get('vendor_name', 'Vendor')
    inv_date = getattr(invoice, 'invoice_date', None) or invoice.get('invoice_date', datetime.utcnow().strftime('%Y-%m-%d'))
    due_date = getattr(invoice, 'due_date', None) or invoice.get('due_date', '')
    currency = getattr(invoice, 'currency', None) or invoice.get('currency', 'USD')

    return {
        "Invoice": {
            "Type": "ACCPAY",
            "Contact": {
                "Name": vendor
            },
            "InvoiceNumber": inv_num,
            "Date": inv_date,
            "DueDate": due_date or inv_date,
            "CurrencyCode": currency,
            "Status": "AUTHORISED",
            "LineAmountTypes": "Exclusive",
            "LineItems": lines
        }
    }

def generate_sap_idoc(invoice: Any, items: List[Any]) -> Dict[str, Any]:
    item_rows = []
    for idx, item in enumerate(items, 1):
        desc = getattr(item, 'description', None) or item.get('description', f'Item {idx}')
        qty = float(getattr(item, 'quantity', None) or item.get('quantity', 1))
        total = float(getattr(item, 'total', None) or item.get('total', 0))
        item_rows.append({
            "INVOICE_DOC_ITEM": f"{idx:06d}",
            "ITEM_TEXT": desc[:50],
            "ITEM_AMOUNT": f"{total:.2f}",
            "QUANTITY": f"{qty:.3f}",
            "PO_UNIT": "PCE"
        })
    inv_num = getattr(invoice, 'invoice_number', None) or invoice.get('invoice_number', 'INV-DRAFT')
    vendor = getattr(invoice, 'vendor_name', None) or invoice.get('vendor_name', 'Vendor')
    inv_date = getattr(invoice, 'invoice_date', None) or invoice.get('invoice_date', datetime.utcnow().strftime('%Y-%m-%d'))
    total_amt = float(getattr(invoice, 'total', None) or invoice.get('total', 0))
    currency = getattr(invoice, 'currency', None) or invoice.get('currency', 'USD')

    return {
        "BAPI_INCOMINGINVOICE_CREATE": {
            "HEADERDATA": {
                "INVOICE_DOC_TYPE": "RE",
                "DOC_DATE": inv_date.replace('-', ''),
                "PSTNG_DATE": datetime.utcnow().strftime('%Y%m%d'),
                "REF_DOC_NO": inv_num[:16],
                "COMP_CODE": "1000",
                "DIFF_INV": vendor[:35],
                "GROSS_AMOUNT": f"{total_amt:.2f}",
                "CURRENCY": currency
            },
            "ITEMDATA": item_rows
        }
    }

def generate_netsuite_bill(invoice: Any, items: List[Any]) -> Dict[str, Any]:
    item_rows = []
    for item in items:
        desc = getattr(item, 'description', None) or item.get('description', 'Item')
        qty = float(getattr(item, 'quantity', None) or item.get('quantity', 1))
        rate = float(getattr(item, 'unit_price', None) or item.get('unit_price', 0))
        amount = float(getattr(item, 'total', None) or item.get('total', qty * rate))
        item_rows.append({
            "description": desc,
            "quantity": qty,
            "rate": rate,
            "amount": amount
        })
    inv_num = getattr(invoice, 'invoice_number', None) or invoice.get('invoice_number', 'INV-DRAFT')
    vendor = getattr(invoice, 'vendor_name', None) or invoice.get('vendor_name', 'Vendor')
    inv_date = getattr(invoice, 'invoice_date', None) or invoice.get('invoice_date', datetime.utcnow().strftime('%Y-%m-%d'))
    due_date = getattr(invoice, 'due_date', None) or invoice.get('due_date', '')
    total_amt = float(getattr(invoice, 'total', None) or invoice.get('total', 0))
    currency = getattr(invoice, 'currency', None) or invoice.get('currency', 'USD')

    return {
        "vendorBill": {
            "entity": {"entityId": vendor},
            "tranId": inv_num,
            "tranDate": inv_date,
            "dueDate": due_date or inv_date,
            "total": total_amt,
            "currency": {"name": currency},
            "memo": f"SecureDoc AI Processed Invoice #{inv_num}",
            "itemList": {
                "item": item_rows
            }
        }
    }

def get_erp_payload(system: str, invoice: Any, items: List[Any]) -> Dict[str, Any]:
    sys_lower = (system or '').lower().strip()
    if 'quickbooks' in sys_lower or sys_lower == 'qb':
        return generate_quickbooks_bill(invoice, items)
    elif 'xero' in sys_lower:
        return generate_xero_invoice(invoice, items)
    elif 'sap' in sys_lower:
        return generate_sap_idoc(invoice, items)
    elif 'netsuite' in sys_lower or 'ns' in sys_lower:
        return generate_netsuite_bill(invoice, items)
    else:
        # Default standard JSON format
        return {
            "standard_bill": {
                "invoice_number": getattr(invoice, 'invoice_number', None),
                "vendor_name": getattr(invoice, 'vendor_name', None),
                "invoice_date": getattr(invoice, 'invoice_date', None),
                "total": float(getattr(invoice, 'total', None) or 0),
                "currency": getattr(invoice, 'currency', 'USD'),
                "items": [
                    {
                        "description": getattr(i, 'description', ''),
                        "quantity": float(getattr(i, 'quantity', 1)),
                        "unit_price": float(getattr(i, 'unit_price', 0)),
                        "total": float(getattr(i, 'total', 0))
                    } for i in items
                ]
            }
        }

def dispatch_erp_webhook(webhook_url: str, payload: Dict[str, Any], secret: Optional[str] = None) -> Dict[str, Any]:
    data_bytes = json.dumps(payload).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'User-Agent': 'SecureDoc-AI-ERP-Sync/1.0'
    }
    if secret:
        headers['X-SecureDoc-Signature'] = secret

    req = urllib.request.Request(webhook_url, data=data_bytes, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=8) as res:
            res_body = res.read().decode('utf-8', errors='ignore')
            return {
                'success': True,
                'status_code': res.status,
                'response': res_body[:1000]
            }
    except urllib.error.HTTPError as e:
        return {
            'success': False,
            'status_code': e.code,
            'response': e.read().decode('utf-8', errors='ignore')[:1000]
        }
    except Exception as e:
        return {
            'success': False,
            'status_code': 0,
            'response': str(e)
        }
