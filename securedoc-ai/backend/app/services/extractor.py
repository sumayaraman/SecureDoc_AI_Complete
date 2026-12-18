import re
from datetime import datetime
from pathlib import Path

def extract_excel_text(path: str, is_csv: bool = False) -> str:
    if is_csv:
        try:
            import csv
            lines = []
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                reader = csv.reader(f)
                for row in reader:
                    row_str = ' | '.join(str(cell).strip() for cell in row if str(cell).strip())
                    if row_str:
                        lines.append(row_str)
            return '\n'.join(lines)
        except Exception:
            return ''
    
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        lines = []
        for sheetname in wb.sheetnames:
            ws = wb[sheetname]
            lines.append(f"Sheet: {sheetname}")
            for row in ws.iter_rows(values_only=True):
                non_empty = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if non_empty:
                    lines.append(' | '.join(non_empty))
        return '\n'.join(lines)
    except Exception:
        pass

    try:
        import zipfile
        import xml.etree.ElementTree as ET
        with zipfile.ZipFile(path) as z:
            shared_strings = []
            if 'xl/sharedStrings.xml' in z.namelist():
                tree = ET.fromstring(z.read('xl/sharedStrings.xml'))
                for t in tree.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t'):
                    shared_strings.append(t.text or '')
            
            lines = []
            for name in z.namelist():
                if name.startswith('xl/worksheets/sheet') and name.endswith('.xml'):
                    tree = ET.fromstring(z.read(name))
                    for row in tree.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row'):
                        cells = []
                        for c in row.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c'):
                            t = c.get('t')
                            val_elem = c.find('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}v')
                            if val_elem is not None and val_elem.text:
                                if t == 's' and int(val_elem.text) < len(shared_strings):
                                    cells.append(shared_strings[int(val_elem.text)])
                                else:
                                    cells.append(val_elem.text)
                        if cells:
                            lines.append(' | '.join(cells))
            return '\n'.join(lines)
    except Exception:
        return ''

def extract_text(path:str,mime:str,filename:str='')->str:
    ext = Path(filename or path).suffix.lower()
    if mime == 'application/pdf' or ext == '.pdf':
        try:
            import fitz
            doc = fitz.open(path)
            pages_text = []
            for idx, page in enumerate(doc, 1):
                p_text = page.get_text()
                if p_text.strip():
                    pages_text.append(f"--- [PAGE {idx} OF {len(doc)}] ---\n{p_text}")
            text = '\n\n'.join(pages_text)
            if text.strip(): return text
            # OCR scanned PDF pages when pytesseract + poppler-like rendering is available.
            return ocr_image_document(path, is_pdf=True)
        except Exception: return ''
    if mime in ('text/csv', 'application/csv') or ext == '.csv':
        return extract_excel_text(path, is_csv=True)
    if 'spreadsheet' in mime or 'excel' in mime or ext in ('.xlsx', '.xls'):
        return extract_excel_text(path, is_csv=False)
    if mime.startswith('image/') or ext in ('.jpg', '.jpeg', '.png'):
        return ocr_image_document(path, is_pdf=False)
    return ''

def ocr_image_document(path:str,is_pdf:bool=False)->str:
    try:
        import pytesseract
        from PIL import Image
        if is_pdf:
            import fitz
            doc=fitz.open(path); chunks=[]
            for page in doc:
                pix=page.get_pixmap(matrix=fitz.Matrix(2,2),alpha=False)
                img=Image.frombytes('RGB',[pix.width,pix.height],pix.samples)
                chunks.append(pytesseract.image_to_string(img))
            return '\n'.join(chunks)
        return pytesseract.image_to_string(Image.open(path))
    except Exception:
        return ''

def money(text: str, labels: list[str]) -> float | None:
    """Extract the last monetary value matching any of the given field labels, or None if absent."""
    for label in labels:
        matches = list(re.finditer(rf'\b{re.escape(label)}\b\s*[:#|–-]?\s*(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*([0-9][0-9,]*(?:\.\d+)?)', text, re.I))
        if matches:
            last_match = matches[-1]
            try:
                return float(last_match.group(1).replace(',', ''))
            except Exception:
                pass
    return None

def classify_document(text: str, filename: str) -> dict:
    """Classify extracted text and filename to determine whether the document is a supported invoice or receipt."""
    combined = f'{filename}\n{text}'.lower()
    cv_signals = ['curriculum vitae', 'resume', 'work experience', 'education', 'skills', 
                  'employment history', 'personal profile', 'academic background', 'publications', 'references available']
    cv_matches = sum(1 for s in cv_signals if s in combined)
    invoice_signals = [
        'invoice', 'bill to', 'billed to', 'tax invoice', 'invoice no', 'invoice number', 
        'invoice #', 'due date', 'subtotal', 'total due', 'amount due', 'payment terms',
        'remit to', 'purchase order', 'po #', 'challan', 'vat reg', 'tin'
    ]
    receipt_signals = [
        'receipt', 'sales receipt', 'cash receipt', 'pos receipt', 'merchant',
        'cashier', 'tender', 'change due', 'transaction no'
    ]
    invoice_matches = sum(1 for s in invoice_signals if s in combined)
    receipt_matches = sum(1 for s in receipt_signals if s in combined)
    has_money = bool(re.search(r'(?:৳|bdt|usd|\$|eur|€|£|gbp|total)\s*[:#-]?\s*[0-9]+(?:\.[0-9]+)?', combined, re.I))

    if cv_matches >= 2 and invoice_matches == 0 and receipt_matches == 0:
        return {'is_supported': False, 'doc_type': 'resume', 'reason': 'Detected as a Resume / CV, not an invoice or receipt.'}
    if invoice_matches >= 1:
        return {'is_supported': True, 'doc_type': 'invoice', 'confidence': min(95.0, 50.0 + invoice_matches * 15.0)}
    if receipt_matches >= 1:
        return {'is_supported': True, 'doc_type': 'receipt', 'confidence': min(90.0, 50.0 + receipt_matches * 15.0)}
    if has_money and any(k in combined for k in ['vendor', 'supplier', 'date', 'total', 'item', 'price', 'qty', 'tax']):
        return {'is_supported': True, 'doc_type': 'invoice', 'confidence': 60.0}
    if any(k in filename.lower() for k in ['invoice', 'receipt', 'inv_']) and has_money:
        return {'is_supported': True, 'doc_type': 'invoice', 'confidence': 50.0}
    return {'is_supported': False, 'doc_type': 'unsupported', 'reason': "We couldn't identify this file as a supported invoice or receipt."}

def extract_simple_items(lines: list[str]) -> list[dict]:
    items = []
    # Patterns for table rows across single-page and multi-page documents
    pattern_space_desc_first = re.compile(
        r'^\s*([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\s+(\d+(?:\.\d+)?)\s+(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s+(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )
    pattern_space_qty_first = re.compile(
        r'^\s*(\d+(?:\.\d+)?)\s+([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\s+(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s+(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )
    pattern_pipe = re.compile(
        r'^\s*([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\s*\|\s*(\d+(?:\.\d+)?)\s*\|\s*(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*\|\s*(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )
    pattern_tab = re.compile(
        r'^\s*([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\t+(\d+(?:\.\d+)?)\t+(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\t+(?:৳|BDT|USD|\$|EUR|€)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )

    # Multi-page break headers & footer artifacts to ignore
    page_break_signals = [
        '--- [page', 'page carried forward', 'carried forward', 'brought forward',
        'continued on next page', 'continued from previous', 'subtotal carried',
        'sub-total carried', 'subtotal b/f', 'subtotal c/f', 'balance forward',
        'page of', 'page 1', 'page 2', 'page 3', 'page 4', 'page 5'
    ]

    header_signals = ['description', 'unit price', 'unit cost', 'subtotal', 'grand total', 'tax amount', 'rate', 'line total', 'ext amount']

    for line in lines:
        line_clean = line.strip()
        lower_line = line_clean.lower()

        # Skip multi-page separation markers and page-break running subtotals
        if any(sig in lower_line for sig in page_break_signals):
            continue

        # Try match pipe, tab, or space delimited columns
        m_pipe = pattern_pipe.match(line_clean)
        m_tab = pattern_tab.match(line_clean)
        m_space_desc = pattern_space_desc_first.match(line_clean)
        m_space_qty = pattern_space_qty_first.match(line_clean)

        if m_pipe or m_tab or m_space_desc:
            m = m_pipe or m_tab or m_space_desc
            desc = m.group(1).strip()
            # Skip if this is a repeated table header across pages
            if sum(1 for h in header_signals if h in desc.lower()) >= 2:
                continue
            if any(h in desc.lower() for h in ['description', 'item particulars', 'subtotal', 'grand total', 'total amount']):
                continue
            qty = float(m.group(2))
            price = float(m.group(3).replace(',', ''))
            tot = float(m.group(4).replace(',', ''))
            if qty > 0 and (price > 0 or tot > 0):
                items.append({'description': desc, 'quantity': qty, 'unit_price': price, 'total': tot})
        elif m_space_qty:
            qty = float(m_space_qty.group(1))
            desc = m_space_qty.group(2).strip()
            if sum(1 for h in header_signals if h in desc.lower()) >= 2:
                continue
            if any(h in desc.lower() for h in ['description', 'item particulars', 'subtotal', 'grand total']):
                continue
            price = float(m_space_qty.group(3).replace(',', ''))
            tot = float(m_space_qty.group(4).replace(',', ''))
            if qty > 0 and (price > 0 or tot > 0):
                items.append({'description': desc, 'quantity': qty, 'unit_price': price, 'total': tot})
    return items

def parse_invoice(text: str, filename: str) -> dict:
    """Parse structured invoice fields from raw text without inventing missing values."""
    clean = ' '.join(text.split())
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    uncertain_fields: list[str] = []

    # 1. Supplier / Vendor extraction (never invent 'Unknown Vendor' or generic headers)
    supplier: str | None = None
    for line in lines[:25]:
        m = re.search(r'^(?:vendor|supplier|seller|from)\s*[:#|–-]\s*([^|#\n]+)$', line, re.I)
        if m:
            candidate = m.group(1).strip()[:200]
            if candidate and candidate.lower() not in ('invoice', 'tax invoice', 'receipt', 'bill'):
                supplier = candidate
                break
    if not supplier:
        m = re.search(r'(?:vendor|supplier|seller)\s*[:#|–-]\s*([A-Za-z0-9 &.,_-]{2,80})', clean, re.I)
        if m:
            supplier = m.group(1).strip()[:200]
    if not supplier:
        for line in lines[:8]:
            low = line.lower()
            if not any(h in low for h in ['invoice', 'sheet', 'date', 'total', 'bill to', 'billed to', 'customer', 'tax', 'page', '---', 'qty', 'description']):
                cand = line.split('|')[0].strip()[:120]
                if cand and len(cand) > 2 and not re.match(r'^[\d\W]+$', cand):
                    supplier = cand
                    uncertain_fields.append('supplier_name')
                    break
    if not supplier:
        uncertain_fields.append('supplier_name')

    # 2. Customer Name extraction
    customer: str | None = None
    for idx, line in enumerate(lines[:35]):
        m = re.search(r'^(?:bill\s*to|billed\s*to|customer(?:\s*name)?|sold\s*to|client)\s*[:#|–-]?\s*(.*)$', line, re.I)
        if m:
            cand = m.group(1).strip().split('|')[0].strip()[:200]
            if cand and len(cand) > 1 and cand.lower() not in ('to', ':'):
                customer = cand
                break
            elif idx + 1 < len(lines):
                nxt = lines[idx + 1].split('|')[0].strip()[:200]
                if nxt and not any(k in nxt.lower() for k in ['invoice', 'date', 'subtotal', 'description']):
                    customer = nxt
                    break
    if not customer:
        uncertain_fields.append('customer_name')

    # 3. Invoice Number extraction (never invent filename)
    num: str | None = None
    m = re.search(r'invoice\s*(?:number|no\.?|#)\s*[:#|–-]?\s*([A-Za-z0-9/_-]{2,})', clean, re.I)
    if m and m.group(1).lower() not in ('date', 'due', 'number', 'no'):
        num = m.group(1).strip()
    else:
        m = re.search(r'(?:inv\.?\s*(?:no\.?|#)|invoice)\s*[:#|–-]\s*([A-Za-z0-9/_-]{2,})', clean, re.I)
        if m and m.group(1).lower() not in ('date', 'due', 'number', 'no'):
            num = m.group(1).strip()
    if not num:
        uncertain_fields.append('invoice_number')

    # 4. Dates (never invent today's date)
    inv_date: str | None = None
    m = re.search(r'(?:invoice\s*date|issue\s*date|date)\s*[:#|–-]?\s*(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4})', clean, re.I)
    if m:
        inv_date = m.group(1)
    else:
        uncertain_fields.append('invoice_date')

    due_date: str | None = None
    m = re.search(r'(?:due\s*date|payment\s*due)\s*[:#|–-]?\s*(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4})', clean, re.I)
    if m:
        due_date = m.group(1)

    # 5. Currency (never default to BDT/USD when absent)
    currency: str | None = None
    if re.search(r'৳|\bBDT\b', clean, re.I):
        currency = 'BDT'
    elif re.search(r'\$|\bUSD\b', clean, re.I):
        currency = 'USD'
    elif re.search(r'€|\bEUR\b', clean, re.I):
        currency = 'EUR'
    elif re.search(r'£|\bGBP\b', clean, re.I):
        currency = 'GBP'
    else:
        uncertain_fields.append('currency')

    # 6. Line items & totals (missing numerics stay None, never 0.0)
    items = extract_simple_items(lines)
    subtotal = money(clean, ['final subtotal', 'grand subtotal', 'subtotal', 'sub total'])
    discount = money(clean, ['discount'])
    tax = money(clean, ['tax', 'vat', 'gst'])
    total = money(clean, ['grand total', 'total amount', 'total due', 'net payable', 'balance due', 'total'])

    if subtotal is None:
        uncertain_fields.append('subtotal')
    if tax is None:
        uncertain_fields.append('tax')
    if total is None:
        uncertain_fields.append('total')

    core_present = sum(1 for v in (supplier, num, inv_date, total, currency) if v is not None)
    confidence = round(min(95.0, 20.0 + core_present * 15.0 + (5.0 if items else 0.0)), 1)

    return {
        'supplier_name': supplier,
        'vendor_name': supplier,
        'customer_name': customer,
        'invoice_number': num,
        'invoice_date': inv_date,
        'due_date': due_date,
        'subtotal': subtotal,
        'discount': discount,
        'tax': tax,
        'total': total,
        'currency': currency,
        'items': items,
        'confidence': confidence,
        'uncertain_fields': sorted(set(uncertain_fields)),
        'extraction_method': 'rules',
    }
