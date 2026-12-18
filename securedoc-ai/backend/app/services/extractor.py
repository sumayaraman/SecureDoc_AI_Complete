import re
from pathlib import Path
from typing import Any


class CorruptedFileError(Exception):
    """Raised when an uploaded PDF, image, or spreadsheet cannot be decoded."""


def sanitize_error_message(raw: Any, fallback: str = "We couldn't process this document.") -> str:
    """Strip filesystem paths, internal temp locations, and Python tracebacks from error messages."""
    text = str(raw or '').strip()
    if not text:
        return fallback
    if 'Traceback (most recent call last):' in text or re.search(r'File\s+"[^"]+",\s+line\s+\d+', text):
        return fallback
    # Strip "Failed to open file '...'" tail emitted by PyMuPDF
    text = re.sub(r":?\s*Failed to open file\s+['\"][^'\"]+['\"].*", '', text, flags=re.I)
    # Redact Windows drive paths, UNC paths, and multi-segment POSIX paths
    text = re.sub(r'[A-Za-z]:\\[^\s\'"\)\],;]+', '[file]', text)
    text = re.sub(r'[A-Za-z]:/[^\s\'"\)\],;]+', '[file]', text)
    text = re.sub(r'\\\\[^\s\'"\)\],;]+', '[file]', text)
    text = re.sub(r'(^|[\s\'":(=])(/(?:[\w.-]+/)+[\w.-]*)', r'\1[file]', text)
    text = ' '.join(text.split())
    return text[:240] or fallback


def preprocess_image_for_ocr(img: Any) -> Any:
    """Apply grayscale conversion, auto-contrast enhancement, deskewing, and Otsu thresholding."""
    import numpy as np
    from PIL import Image, ImageEnhance, ImageOps

    gray = ImageOps.grayscale(img)
    enhanced = ImageOps.autocontrast(gray, cutoff=1)
    enhanced = ImageEnhance.Contrast(enhanced).enhance(1.5)

    # Estimate small skew angle via horizontal projection variance on a downscaled copy
    small_w = min(600, enhanced.width)
    scale = small_w / max(1, enhanced.width)
    small = enhanced.resize((max(1, small_w), max(1, int(enhanced.height * scale))))
    best_angle = 0.0
    best_score = -1.0
    for angle in (-4.0, -3.0, -2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0, 3.0, 4.0):
        rot = small.rotate(angle, expand=False, fillcolor=255)
        arr_s = np.asarray(rot, dtype=np.float32)
        row_sums = (255.0 - arr_s).sum(axis=1)
        score = float(np.var(row_sums))
        if score > best_score:
            best_score = score
            best_angle = angle

    if abs(best_angle) >= 0.5:
        enhanced = enhanced.rotate(best_angle, expand=True, fillcolor=255)

    # Otsu binarization threshold
    arr = np.asarray(enhanced, dtype=np.uint8)
    hist, _ = np.histogram(arr.ravel(), bins=256, range=(0, 256))
    total = arr.size
    if total > 0:
        sum_total = float(np.dot(np.arange(256), hist))
        sum_bg = 0.0
        w_bg = 0
        max_var = -1.0
        thresh = 128
        for t in range(256):
            w_bg += int(hist[t])
            if w_bg == 0:
                continue
            w_fg = total - w_bg
            if w_fg == 0:
                break
            sum_bg += t * int(hist[t])
            m_bg = sum_bg / w_bg
            m_fg = (sum_total - sum_bg) / w_fg
            between = float(w_bg) * float(w_fg) * (m_bg - m_fg) ** 2
            if between > max_var:
                max_var = between
                thresh = t
        binary = np.where(arr > thresh, 255, 0).astype(np.uint8)
        return Image.fromarray(binary, mode='L')
    return enhanced


def configure_tesseract_cmd() -> None:
    """Configure pytesseract binary from TESSERACT_CMD, PATH, or default Windows install directories."""
    import os
    import shutil
    import pytesseract

    env_cmd = os.getenv('TESSERACT_CMD', '').strip()
    if env_cmd:
        pytesseract.pytesseract.tesseract_cmd = env_cmd
        return
    if shutil.which('tesseract'):
        return
    for candidate in (
        r'C:\Program Files\Tesseract-OCR\tesseract.exe',
        r'C:\Program Files (x86)\Tesseract-OCR\tesseract.exe',
    ):
        if Path(candidate).is_file():
            pytesseract.pytesseract.tesseract_cmd = candidate
            return


def ocr_pil_image(img: Any) -> str:
    """Preprocess a PIL image and run Tesseract OCR."""
    import pytesseract

    configure_tesseract_cmd()
    processed = preprocess_image_for_ocr(img)
    return pytesseract.image_to_string(processed)


def extract_text_from_image(path: str) -> str:
    """Extract text via OCR across all frames of JPG, PNG, or multi-frame TIFF images."""
    from PIL import Image, ImageSequence, UnidentifiedImageError

    try:
        img = Image.open(path)
    except (UnidentifiedImageError, OSError, Exception) as exc:
        raise CorruptedFileError("Unable to read image file (corrupted or unsupported image data).") from exc

    chunks: list[str] = []
    try:
        for frame_idx, frame in enumerate(ImageSequence.Iterator(img), 1):
            frame.load()
            frame_rgb = frame.convert('RGB')
            text = ocr_pil_image(frame_rgb)
            if text.strip():
                chunks.append(f"--- [PAGE {frame_idx}] ---\n{text}")
    except CorruptedFileError:
        raise
    except OSError as exc:
        raise CorruptedFileError(f"Corrupted image frame: {sanitize_error_message(exc, 'invalid image stream')[:120]}") from exc
    except Exception as exc:
        raise RuntimeError(f"OCR processing failed: {sanitize_error_message(exc, 'OCR engine error')[:160]}") from exc
    finally:
        img.close()

    return '\n\n'.join(chunks)


def extract_text_from_pdf(path: str) -> str:
    """Stream PDF pages one by one, extracting native text or running per-page OCR when needed."""
    import fitz
    from PIL import Image

    try:
        doc = fitz.open(path)
    except Exception as exc:
        raise CorruptedFileError("Unable to open PDF file (corrupted or encrypted).") from exc

    if len(doc) == 0:
        doc.close()
        raise CorruptedFileError("PDF document contains zero pages.")

    total_pages = len(doc)
    pages_text: list[str] = []
    ocr_failures: list[str] = []

    try:
        for idx in range(total_pages):
            page = doc.load_page(idx)
            p_text = page.get_text() or ''
            if p_text.strip():
                pages_text.append(f"--- [PAGE {idx + 1} OF {total_pages}] ---\n{p_text}")
            else:
                pix = None
                try:
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    img = Image.frombytes('RGB', [pix.width, pix.height], pix.samples)
                    ocr_text = ocr_pil_image(img)
                    if ocr_text.strip():
                        pages_text.append(f"--- [PAGE {idx + 1} OF {total_pages} (OCR)] ---\n{ocr_text}")
                except Exception as exc:
                    ocr_failures.append(sanitize_error_message(exc, 'OCR engine error')[:100])
                finally:
                    pix = None
    except Exception as exc:
        raise CorruptedFileError(f"PDF page decoding failed: {sanitize_error_message(exc, 'unreadable PDF stream')[:120]}") from exc
    finally:
        doc.close()

    combined = '\n\n'.join(pages_text)
    if not combined.strip() and ocr_failures:
        raise RuntimeError(f"Scanned PDF OCR failed: {ocr_failures[0]}")
    return combined


def extract_text(path: str, mime: str, filename: str = '') -> str:
    """Extract text from PDF, raster images (including multi-frame TIFF), or plain spreadsheet fallback."""
    ext = Path(filename or path).suffix.lower()
    mime_low = (mime or '').lower()
    if mime_low == 'application/pdf' or ext == '.pdf':
        return extract_text_from_pdf(path)
    if mime_low.startswith('image/') or ext in ('.jpg', '.jpeg', '.png', '.tif', '.tiff'):
        return extract_text_from_image(path)
    raise CorruptedFileError(f"Unsupported document format for text extraction: {ext or mime_low}")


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
    cv_signals = [
        'curriculum vitae', 'resume', 'work experience', 'education', 'skills',
        'employment history', 'personal profile', 'academic background', 'publications', 'references available'
    ]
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
    """Extract tabular invoice line items across single-page and multi-page text lines."""
    items = []
    pattern_space_desc_first = re.compile(
        r'^\s*([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\s+(\d+(?:\.\d+)?)\s+(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s+(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )
    pattern_space_qty_first = re.compile(
        r'^\s*(\d+(?:\.\d+)?)\s+([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\s+(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s+(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )
    pattern_pipe = re.compile(
        r'^\s*([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\s*\|\s*(\d+(?:\.\d+)?)\s*\|\s*(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*\|\s*(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )
    pattern_tab = re.compile(
        r'^\s*([A-Za-z0-9\s.,&/\(\)-]{2,70}?)\t+(\d+(?:\.\d+)?)\t+(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\t+(?:৳|BDT|USD|\$|EUR|€|£|GBP)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*$',
        re.I
    )

    page_break_signals = [
        '--- [page', 'page carried forward', 'carried forward', 'brought forward',
        'continued on next page', 'continued from previous', 'subtotal carried',
        'sub-total carried', 'subtotal b/f', 'subtotal c/f', 'balance forward',
        'page of', 'page 1 of', 'page 2 of', 'page 3 of'
    ]
    header_signals = ['description', 'unit price', 'unit cost', 'subtotal', 'grand total', 'tax amount', 'rate', 'line total', 'ext amount']

    for line in lines:
        line_clean = line.strip()
        lower_line = line_clean.lower()
        if any(sig in lower_line for sig in page_break_signals):
            continue

        m_pipe = pattern_pipe.match(line_clean)
        m_tab = pattern_tab.match(line_clean)
        m_space_desc = pattern_space_desc_first.match(line_clean)
        m_space_qty = pattern_space_qty_first.match(line_clean)

        if m_pipe or m_tab or m_space_desc:
            m = m_pipe or m_tab or m_space_desc
            desc = m.group(1).strip()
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

    supplier: str | None = None
    for line in lines[:30]:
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
