import csv
import datetime
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SIGNAL_INVOICE_IDS = [
    'invoice', 'tax invoice', 'invoice no', 'invoice number', 'invoice #',
    'inv #', 'inv no', 'bill no', 'bill number', 'billing statement', 'commercial invoice'
]
SIGNAL_ENTITIES = [
    'bill to', 'billed to', 'ship to', 'vendor', 'supplier', 'seller',
    'remit to', 'customer', 'sold to', 'client name'
]
SIGNAL_TABLE_HEADERS = [
    'description', 'item', 'details', 'particulars', 'service', 'product',
    'qty', 'quantity', 'unit price', 'unit cost', 'price', 'rate',
    'amount', 'line total', 'total price', 'ext price'
]
SIGNAL_TOTALS = [
    'subtotal', 'sub-total', 'tax', 'vat', 'gst', 'discount',
    'grand total', 'total due', 'amount due', 'balance due', 'net total', 'shipping'
]

NEGATIVE_SIGNALS = {
    'monitoring': ['url', 'response time', 'http code', 'status code', 'uptime', 'latency', 'ping', 'endpoint', 'dns time'],
    'hr': ['employee id', 'department', 'designation', 'salary slip', 'leave balance', 'hire date', 'payroll id'],
    'analytics': ['metric', 'epoch', 'accuracy', 'precision', 'recall', 'f1-score', 'loss', 'dataset', 'confusion matrix'],
    'inventory_only': ['stock on hand', 'reorder level', 'warehouse bin', 'aisle', 'shelf location']
}


def clean_cell_str(val: Any) -> str:
    """Normalize a spreadsheet cell value to a trimmed string."""
    if val is None:
        return ''
    if isinstance(val, (datetime.date, datetime.datetime)):
        return val.strftime('%Y-%m-%d')
    return str(val).strip()


def parse_number(val: Any) -> Optional[float]:
    """Parse numeric cell value while stripping currency symbols and commas."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(',', '')
    s = re.sub(r'^[৳$€£¥\s]+', '', s)
    s = re.sub(r'[৳$€£¥\s]+$', '', s)
    try:
        return float(s)
    except (ValueError, TypeError):
        return None


def _read_csv_file(file_path: str) -> Dict[str, Any]:
    """Read a CSV file into normalized multi-sheet structure."""
    try:
        rows: List[List[Any]] = []
        non_empty = 0
        with open(file_path, 'r', encoding='utf-8-sig', errors='strict') as f:
            reader = csv.reader(f)
            for row in reader:
                cleaned = [c for c in row]
                rows.append(cleaned)
                non_empty += sum(1 for c in cleaned if c is not None and str(c).strip())
        if non_empty < 2:
            return {'success': False, 'error': 'Unable to read this CSV file. It contains no meaningful data.'}
        return {
            'success': True,
            'sheets': {'CSV': rows},
            'sheet_names': ['CSV'],
            'uncached_formulas': [],
            'non_empty_cells': non_empty,
            'error': None
        }
    except Exception:
        return {'success': False, 'error': 'Unable to read this CSV file (corrupted or invalid encoding).'}


def _read_xls_file(file_path: str) -> Dict[str, Any]:
    """Read a legacy binary .xls workbook via xlrd across all sheets."""
    try:
        import xlrd
        wb = xlrd.open_workbook(file_path)
        sheets_data: Dict[str, List[List[Any]]] = {}
        non_empty = 0
        for sheet in wb.sheets():
            rows: List[List[Any]] = []
            for r_idx in range(sheet.nrows):
                row_vals = []
                for c_idx in range(sheet.ncols):
                    cell = sheet.cell(r_idx, c_idx)
                    val = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            val = xlrd.xldate_as_datetime(val, wb.datemode).strftime('%Y-%m-%d')
                        except Exception:
                            pass
                    row_vals.append(val)
                    if val is not None and str(val).strip():
                        non_empty += 1
                rows.append(row_vals)
            sheets_data[sheet.name] = rows
        if non_empty < 2:
            return {'success': False, 'error': 'Unable to read this XLS file. The workbook contains no meaningful data.'}
        return {
            'success': True,
            'sheets': sheets_data,
            'sheet_names': list(sheets_data.keys()),
            'uncached_formulas': [],
            'non_empty_cells': non_empty,
            'error': None
        }
    except Exception as exc:
        err_msg = str(exc).lower()
        if 'encrypted' in err_msg or 'password' in err_msg:
            return {'success': False, 'error': 'Unable to read this Excel file. It appears to be password-protected.'}
        return {'success': False, 'error': 'Unable to read this Excel (.xls) file.'}


def validate_and_read_excel(file_path: str, filename: str = '') -> Dict[str, Any]:
    """Validate and read .xlsx, .xls, or .csv files safely across all sheets and detect uncached formulas."""
    p = Path(file_path)
    ext = Path(filename or file_path).suffix.lower()
    if not p.exists() or p.stat().st_size == 0:
        return {'success': False, 'error': 'Unable to read this spreadsheet file. The file is empty or missing.'}

    if ext == '.csv':
        return _read_csv_file(file_path)
    if ext == '.xls':
        return _read_xls_file(file_path)

    try:
        import openpyxl
        wb_val = openpyxl.load_workbook(file_path, data_only=True, read_only=True, keep_vba=False)
        wb_frm = openpyxl.load_workbook(file_path, data_only=False, read_only=True, keep_vba=False)
    except Exception as e:
        err_msg = str(e).lower()
        if 'encrypted' in err_msg or 'password' in err_msg:
            return {'success': False, 'error': 'Unable to read this Excel file. It appears to be password-protected.'}
        return {'success': False, 'error': 'Unable to read this Excel file.'}

    sheets_data: Dict[str, List[List[Any]]] = {}
    uncached_formulas: List[str] = []
    non_empty_cells = 0

    try:
        for name in wb_val.sheetnames:
            ws_val = wb_val[name]
            ws_frm = wb_frm[name] if name in wb_frm.sheetnames else None
            rows: List[List[Any]] = []
            frm_rows = list(ws_frm.iter_rows(values_only=True)) if ws_frm else []
            for r_idx, row in enumerate(ws_val.iter_rows(values_only=True)):
                cleaned_row = [c for c in row]
                rows.append(cleaned_row)
                frm_row = frm_rows[r_idx] if r_idx < len(frm_rows) else ()
                for c_idx, c in enumerate(cleaned_row):
                    if c is not None and str(c).strip():
                        non_empty_cells += 1
                    elif c is None and c_idx < len(frm_row):
                        f_val = frm_row[c_idx]
                        if isinstance(f_val, str) and f_val.startswith('='):
                            uncached_formulas.append(f"{name}!R{r_idx + 1}C{c_idx + 1} ({f_val[:40]})")
            sheets_data[name] = rows
        wb_val.close()
        wb_frm.close()
    except Exception:
        return {'success': False, 'error': 'Unable to read this Excel file.'}

    if non_empty_cells < 2:
        return {'success': False, 'error': 'Unable to read this Excel file. The workbook contains no meaningful data.'}

    return {
        'success': True,
        'sheets': sheets_data,
        'sheet_names': list(sheets_data.keys()),
        'uncached_formulas': uncached_formulas,
        'non_empty_cells': non_empty_cells,
        'error': None
    }


def score_invoice_likelihood(sheets_data: Dict[str, List[List[Any]]], filename: str) -> Dict[str, Any]:
    """Evaluate multi-signal invoice likelihood across all sheets and reject non-invoice datasets."""
    all_text_lines: List[str] = [filename.lower()]
    for sheet_name, rows in sheets_data.items():
        all_text_lines.append(sheet_name.lower())
        for row in rows[:80]:
            line_str = ' '.join(clean_cell_str(c).lower() for c in row if c is not None)
            if line_str:
                all_text_lines.append(line_str)

    combined_text = '\n'.join(all_text_lines)

    negative_matches: Dict[str, int] = {}
    for cat, terms in NEGATIVE_SIGNALS.items():
        matches = [t for t in terms if t in combined_text]
        if matches:
            negative_matches[cat] = len(matches)

    matched_ids = [s for s in SIGNAL_INVOICE_IDS if s in combined_text]
    matched_entities = [s for s in SIGNAL_ENTITIES if s in combined_text]
    matched_headers = [s for s in SIGNAL_TABLE_HEADERS if s in combined_text]
    matched_totals = [s for s in SIGNAL_TOTALS if s in combined_text]

    score = 0.0
    categories_hit = 0

    if matched_ids:
        score += min(40.0, len(matched_ids) * 20.0)
        categories_hit += 1
    if matched_entities:
        score += min(25.0, len(matched_entities) * 12.5)
        categories_hit += 1
    if matched_headers:
        score += min(25.0, len(matched_headers) * 8.0)
        categories_hit += 1
    if matched_totals:
        score += min(20.0, len(matched_totals) * 10.0)
        categories_hit += 1

    total_negative = sum(negative_matches.values())
    if total_negative >= 2 and len(matched_ids) == 0 and len(matched_entities) == 0:
        return {
            'is_supported': False,
            'doc_type': 'unsupported_spreadsheet',
            'score': 0.0,
            'reason': "This spreadsheet could be opened successfully, but we couldn't identify it as an invoice.",
            'details': f"Detected non-invoice dataset signals: {', '.join(negative_matches.keys())}"
        }

    if score >= 45.0 and categories_hit >= 2:
        return {
            'is_supported': True,
            'doc_type': 'invoice',
            'score': min(98.0, score),
            'reason': 'Invoice signals verified across metadata, line items, and financial totals.',
            'categories_matched': categories_hit
        }

    return {
        'is_supported': False,
        'doc_type': 'unsupported_spreadsheet',
        'score': score,
        'reason': "This spreadsheet could be opened successfully, but we couldn't identify it as an invoice.",
        'details': "Spreadsheet lacks required invoice headers, line-item pricing table, or billing totals."
    }


def find_primary_invoice_sheet(sheets_data: Dict[str, List[List[Any]]]) -> Tuple[str, List[List[Any]]]:
    """Identify the sheet most likely containing top-level invoice metadata."""
    best_sheet = list(sheets_data.keys())[0]
    best_score = -1.0

    for name, rows in sheets_data.items():
        sheet_text = f"{name}\n" + '\n'.join(' '.join(clean_cell_str(c).lower() for c in r) for r in rows[:40])
        score = 0.0
        if any(w in name.lower() for w in ['invoice', 'bill', 'tax', 'receipt']):
            score += 30.0
        score += sum(10 for s in SIGNAL_INVOICE_IDS if s in sheet_text)
        score += sum(5 for s in SIGNAL_TOTALS if s in sheet_text)
        score += sum(5 for s in SIGNAL_TABLE_HEADERS if s in sheet_text)
        if score > best_score:
            best_score = score
            best_sheet = name

    return best_sheet, sheets_data[best_sheet]


def parse_line_items_from_grid(grid: List[List[Any]]) -> Tuple[List[Dict[str, Any]], Optional[int], Optional[int]]:
    """Locate line-item table in a sheet grid and extract all rows."""
    header_row_idx = None
    col_desc = None
    col_qty = None
    col_unit_price = None
    col_total = None

    for r_idx, row in enumerate(grid[:50]):
        row_lower = [clean_cell_str(c).lower() for c in row]
        row_str = ' '.join(row_lower)

        has_desc = any(w in row_str for w in ['description', 'desc', 'particulars', 'item description', 'product', 'details', 'service', 'item'])
        has_qty = any(w in row_str for w in ['qty', 'quantity', 'count', 'hrs', 'hours', 'units'])
        has_price = any(w in row_str for w in ['unit price', 'price', 'rate', 'unit cost', 'price/unit'])
        has_amount = any(w in row_str for w in ['amount', 'line total', 'total price', 'total', 'ext price', 'subtotal'])

        if (has_desc and (has_qty or has_price or has_amount)) or (has_qty and has_price):
            header_row_idx = r_idx
            for c_idx, cell_str in enumerate(row_lower):
                if any(w == cell_str or f' {w}' in cell_str or f'{w} ' in cell_str for w in ['description', 'desc', 'particulars', 'item description', 'product', 'details', 'service', 'item']):
                    if col_desc is None: col_desc = c_idx
                elif any(w == cell_str or f' {w}' in cell_str or f'{w} ' in cell_str for w in ['qty', 'quantity', 'units', 'hours']):
                    if col_qty is None: col_qty = c_idx
                elif any(w == cell_str or f' {w}' in cell_str or f'{w} ' in cell_str for w in ['unit price', 'price', 'rate', 'unit cost']):
                    if col_unit_price is None: col_unit_price = c_idx
                elif any(w == cell_str or f' {w}' in cell_str or f'{w} ' in cell_str for w in ['total', 'amount', 'line total', 'total price', 'ext price']):
                    if col_total is None: col_total = c_idx
            break

    if header_row_idx is None:
        return [], None, None

    items: List[Dict[str, Any]] = []
    consecutive_empty = 0
    end_row_idx = header_row_idx + 1
    summary_keywords = ['subtotal', 'sub total', 'total due', 'grand total', 'balance due', 'tax (', 'vat (', 'terms & conditions', 'payment instructions', 'notes:', 'thank you']

    for r_idx in range(header_row_idx + 1, len(grid)):
        row = grid[r_idx]
        row_str = ' '.join(clean_cell_str(c).lower() for c in row)
        if any(sw in row_str for sw in summary_keywords):
            end_row_idx = r_idx
            break

        if not any(c is not None and str(c).strip() for c in row):
            consecutive_empty += 1
            if consecutive_empty >= 3 and len(items) > 0:
                end_row_idx = r_idx
                break
            continue
        consecutive_empty = 0

        desc = clean_cell_str(row[col_desc]) if (col_desc is not None and col_desc < len(row)) else ''
        if not desc:
            for c in row:
                s = clean_cell_str(c)
                if s and parse_number(s) is None and len(s) > 1:
                    desc = s
                    break

        if not desc or len(desc) < 2 or any(k in desc.lower() for k in ['subtotal', 'grand total', 'tax']):
            continue

        qty = 1.0
        if col_qty is not None and col_qty < len(row):
            q_num = parse_number(row[col_qty])
            if q_num is not None and q_num > 0:
                qty = q_num

        unit_price = parse_number(row[col_unit_price]) if (col_unit_price is not None and col_unit_price < len(row)) else None
        total = parse_number(row[col_total]) if (col_total is not None and col_total < len(row)) else None

        if total is None and unit_price is not None:
            total = round(qty * unit_price, 2)
        elif unit_price is None and total is not None and qty > 0:
            unit_price = round(total / qty, 2)

        if (total is not None and total > 0) or (unit_price is not None and unit_price > 0):
            items.append({
                'description': desc,
                'quantity': qty,
                'unit_price': float(unit_price or 0.0),
                'total': float(total or 0.0)
            })
            end_row_idx = r_idx

    return items, header_row_idx, end_row_idx


def _extract_metadata_from_sheets(
    ordered_sheets: List[Tuple[str, List[List[Any]]]],
    full_text: str
) -> Dict[str, Any]:
    """Scan all sheets in priority order to extract header fields and totals without inventing defaults."""
    uncertain_fields: List[str] = []
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    vendor_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    discount: Optional[float] = None
    tax: Optional[float] = None
    shipping: Optional[float] = None
    total: Optional[float] = None

    for _, grid in ordered_sheets:
        for r_idx, r in enumerate(grid):
            for c_idx, cell in enumerate(r):
                raw_val = clean_cell_str(cell)
                cs = raw_val.lower().strip()
                nxt = clean_cell_str(r[c_idx + 1]) if c_idx + 1 < len(r) and r[c_idx + 1] is not None else ''

                if not invoice_number and r_idx < 30 and any(k == cs or cs.startswith(k) for k in ['invoice no', 'invoice #', 'invoice number', 'inv no', 'inv #', 'bill no', 'bill number']):
                    m_same = re.search(r'(?:invoice\s*(?:no\.?|number|#)?|inv\s*(?:no\.?|#)?|bill\s*no\.?)\s*[:#|–-]\s*([A-Za-z0-9/_-]{3,})', raw_val, re.I)
                    if m_same and m_same.group(1).lower() not in ('date', 'due', 'number', 'no'):
                        invoice_number = m_same.group(1).strip()
                    elif nxt and len(nxt) >= 2 and nxt.lower() not in ('date', 'due', 'number', 'no'):
                        invoice_number = nxt

                if not invoice_date and any(k in cs for k in ['invoice date', 'date of invoice', 'issue date', 'bill date']):
                    if nxt:
                        invoice_date = nxt
                elif not due_date and any(k in cs for k in ['due date', 'payment due']):
                    if nxt:
                        due_date = nxt

                if not vendor_name and r_idx < 20 and any(k in cs for k in ['vendor', 'supplier', 'seller', 'from:']):
                    if nxt and len(nxt) > 2:
                        vendor_name = nxt

                if not customer_name and r_idx < 25 and any(k in cs for k in ['bill to', 'billed to', 'customer', 'client:']):
                    if nxt:
                        customer_name = nxt
                    elif r_idx + 1 < len(grid) and c_idx < len(grid[r_idx + 1]) and grid[r_idx + 1][c_idx] is not None:
                        next_row_val = clean_cell_str(grid[r_idx + 1][c_idx])
                        if next_row_val:
                            customer_name = next_row_val

                if any(k in cs for k in ['subtotal', 'sub total', 'net amount']):
                    val = parse_number(r[c_idx + 1] if c_idx + 1 < len(r) else None)
                    if val is not None:
                        subtotal = val
                elif any(k in cs for k in ['discount', 'rebate']):
                    val = parse_number(r[c_idx + 1] if c_idx + 1 < len(r) else None)
                    if val is not None:
                        discount = val
                elif any(k in cs for k in ['tax', 'vat', 'gst']) and not any(k in cs for k in ['tax invoice', 'vat reg', 'tax id']):
                    val = parse_number(r[c_idx + 1] if c_idx + 1 < len(r) else None)
                    if val is not None:
                        tax = val
                elif any(k in cs for k in ['shipping', 'freight', 'delivery']):
                    val = parse_number(r[c_idx + 1] if c_idx + 1 < len(r) else None)
                    if val is not None:
                        shipping = val
                elif cs.strip() in ('total', 'total:') or any(k in cs for k in ['grand total', 'total amount', 'total due', 'amount due', 'balance due', 'total:']):
                    val = parse_number(r[c_idx + 1] if c_idx + 1 < len(r) else None)
                    if val is not None:
                        total = val

    if not invoice_number:
        m = re.search(r'invoice\s*(?:no\.?|number|#)\s*[:#|–-]?\s*([A-Za-z0-9/_-]{3,})', full_text, re.I)
        if m and m.group(1).lower() not in ('date', 'details', 'number', 'no'):
            invoice_number = m.group(1).strip()
    if not invoice_number:
        uncertain_fields.append('invoice_number')

    if not invoice_date:
        m = re.search(r'(?:date)\s*[:#|–-]?\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})', full_text, re.I)
        if m:
            invoice_date = m.group(1)
    if not invoice_date:
        uncertain_fields.append('invoice_date')

    if not vendor_name:
        for _, grid in ordered_sheets[:1]:
            for r in grid[:4]:
                first_val = clean_cell_str(r[0]) if r and r[0] is not None else ''
                if first_val and len(first_val) > 2 and not any(k in first_val.lower() for k in ['invoice', 'bill to', 'date', 'page']):
                    vendor_name = first_val
                    uncertain_fields.append('supplier_name')
                    break
            if vendor_name:
                break
    if not vendor_name:
        uncertain_fields.append('supplier_name')
    if not customer_name:
        uncertain_fields.append('customer_name')

    currency: Optional[str] = None
    if re.search(r'৳|\bBDT\b', full_text, re.I):
        currency = 'BDT'
    elif re.search(r'\$|\bUSD\b', full_text, re.I):
        currency = 'USD'
    elif re.search(r'€|\bEUR\b', full_text, re.I):
        currency = 'EUR'
    elif re.search(r'£|\bGBP\b', full_text, re.I):
        currency = 'GBP'
    else:
        uncertain_fields.append('currency')

    if subtotal is None:
        uncertain_fields.append('subtotal')
    if tax is None:
        uncertain_fields.append('tax')
    if total is None:
        uncertain_fields.append('total')

    return {
        'invoice_number': invoice_number,
        'supplier_name': vendor_name,
        'vendor_name': vendor_name,
        'customer_name': customer_name,
        'invoice_date': invoice_date,
        'due_date': due_date,
        'currency': currency,
        'subtotal': subtotal,
        'discount': discount,
        'tax': tax,
        'shipping': shipping,
        'total': total,
        'uncertain_fields': uncertain_fields,
    }


def extract_excel_invoice_data(file_path: str, filename: str) -> Dict[str, Any]:
    """Extract normalized invoice fields and line items across all sheets of .xlsx, .xls, or .csv."""
    read_res = validate_and_read_excel(file_path, filename)
    if not read_res['success']:
        return {
            'is_supported': False,
            'status': 'FAILED',
            'doc_type': 'corrupted',
            'message': read_res['error']
        }

    sheets_data = read_res['sheets']
    uncached_formulas = read_res.get('uncached_formulas', [])
    cls = score_invoice_likelihood(sheets_data, filename)
    if not cls['is_supported']:
        return {
            'is_supported': False,
            'status': 'UNSUPPORTED',
            'doc_type': cls['doc_type'],
            'message': cls['reason'],
            'details': cls.get('details')
        }

    primary_name, primary_grid = find_primary_invoice_sheet(sheets_data)
    ordered_sheets = [(primary_name, primary_grid)] + [(k, v) for k, v in sheets_data.items() if k != primary_name]

    all_items: List[Dict[str, Any]] = []
    flat_lines: List[str] = []
    for s_name, s_grid in ordered_sheets:
        sheet_items, _, _ = parse_line_items_from_grid(s_grid)
        all_items.extend(sheet_items)
        flat_lines.append(f"=== Sheet: {s_name} ===")
        for r in s_grid:
            line = ' | '.join(clean_cell_str(c) for c in r if c is not None and str(c).strip())
            if line:
                flat_lines.append(line)

    full_text = '\n'.join(flat_lines)
    meta = _extract_metadata_from_sheets(ordered_sheets, full_text)

    if uncached_formulas and 'uncached_formulas' not in meta['uncertain_fields']:
        meta['uncertain_fields'].append('uncached_formulas')

    core_present = sum(1 for v in (meta['supplier_name'], meta['invoice_number'], meta['invoice_date'], meta['total'], meta['currency']) if v is not None)
    confidence = round(min(98.0, 25.0 + core_present * 14.0 + (5.0 if all_items else 0.0)), 1)

    return {
        'is_supported': True,
        'status': 'PROCESSED',
        'document_type': 'invoice',
        'sheet_name': primary_name,
        'sheets_processed': list(sheets_data.keys()),
        'uncached_formulas': uncached_formulas,
        **meta,
        'items': all_items,
        'confidence': confidence,
        'uncertain_fields': sorted(set(meta['uncertain_fields'])),
        'extraction_method': 'spreadsheet_parser',
        'full_text': full_text
    }
