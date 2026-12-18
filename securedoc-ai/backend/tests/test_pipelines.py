import io
from pathlib import Path
from unittest.mock import patch

import fitz
from PIL import Image

from app.services.excel_service import extract_excel_invoice_data
from app.services.extractor import (
    CorruptedFileError,
    extract_text_from_image,
    extract_text_from_pdf,
    preprocess_image_for_ocr,
)
from tests.conftest import (
    make_multiframe_tiff_bytes,
    make_pdf_bytes,
    make_png_bytes,
    make_xls_bytes,
    make_xlsx_bytes,
)


def test_digital_multipage_pdf_extraction(tmp_path):
    """Extract text cleanly across multi-page digital PDFs."""
    pdf_bytes = make_pdf_bytes([
        ['Vendor: Acme Corp', 'Invoice #: INV-P1', 'Date: 2026-10-01', 'Item A | 1 | $50.00 | $50.00'],
        ['Item B | 2 | $25.00 | $50.00', 'Subtotal: $100.00', 'Tax: $10.00', 'Grand Total: $110.00'],
    ])
    p = tmp_path / 'multi.pdf'
    p.write_bytes(pdf_bytes)
    txt = extract_text_from_pdf(str(p))
    assert '[PAGE 1 OF 2]' in txt
    assert '[PAGE 2 OF 2]' in txt
    assert 'INV-P1' in txt and 'Grand Total: $110.00' in txt


def test_mixed_pdf_runs_ocr_only_on_scanned_pages(tmp_path):
    """Run OCR per page when a PDF mixes digital text pages with image-only pages."""
    png_bytes = make_png_bytes(['Total: $100.00'])
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((50, 50), 'Vendor: MixCo\nInvoice #: MIX-1')
    p2 = doc.new_page()
    p2.insert_image(fitz.Rect(20, 20, 320, 180), stream=png_bytes)
    pdf_path = tmp_path / 'mixed.pdf'
    doc.save(str(pdf_path))
    doc.close()

    with patch('pytesseract.image_to_string', return_value='Total: $100.00') as mock_ocr:
        txt = extract_text_from_pdf(str(pdf_path))
        assert mock_ocr.call_count == 1
        assert 'MIX-1' in txt
        assert '(OCR)' in txt


def test_image_preprocessing_and_ocr(tmp_path):
    """Preprocess low-contrast rotated PNG and extract OCR text from all frames."""
    raw_bytes = make_png_bytes(['Vendor: ScanCo', 'Invoice #: SCN-01', 'Total: $75.00'])
    p = tmp_path / 'scan.png'
    p.write_bytes(raw_bytes)
    img = Image.open(p)
    proc = preprocess_image_for_ocr(img)
    assert proc.mode == 'L'
    assert set(proc.getdata()).issubset({0, 255})

    with patch('pytesseract.image_to_string', return_value='Vendor: ScanCo\nInvoice #: SCN-01\nTotal: $75.00'):
        txt = extract_text_from_image(str(p))
        assert 'SCN-01' in txt


def test_multiframe_tiff_ocr(tmp_path):
    """Extract text across every frame of a multi-frame TIFF image."""
    tiff_bytes = make_multiframe_tiff_bytes([
        ['Vendor: TiffSupplier', 'Invoice #: TF-100'],
        ['Item 1 | 1 | $80.00 | $80.00', 'Total: $80.00'],
    ])
    p = tmp_path / 'invoice.tiff'
    p.write_bytes(tiff_bytes)

    with patch('pytesseract.image_to_string', side_effect=['Vendor: TiffSupplier\nInvoice #: TF-100', 'Total: $80.00']) as mock_ocr:
        txt = extract_text_from_image(str(p))
        assert mock_ocr.call_count == 2
        assert 'TF-100' in txt and 'Total: $80.00' in txt


def test_xlsx_multisheet_and_uncached_formulas(tmp_path):
    """Process all sheets in XLSX and flag formulas lacking cached values."""
    xlsx_bytes = make_xlsx_bytes({
        'Header': [
            ['Invoice Number', 'INV-XLSX-9'],
            ['Vendor', 'SheetVendor'],
            ['Invoice Date', '2026-10-05'],
            ['Currency', 'USD'],
            ['Total', '=SUM(Items!D2:D3)'],
        ],
        'Items': [
            ['Description', 'Qty', 'Unit Price', 'Total'],
            ['Laptop Stand', 2, 40, 80],
            ['USB Hub', 1, 20, 20],
        ],
    })
    p = tmp_path / 'multisheet.xlsx'
    p.write_bytes(xlsx_bytes)
    res = extract_excel_invoice_data(str(p), 'multisheet.xlsx')
    assert res['is_supported'] is True
    assert len(res['items']) == 2
    assert len(res['uncached_formulas']) >= 1
    assert 'uncached_formulas' in res['uncertain_fields']


def test_xls_and_csv_parsers(tmp_path):
    """Parse legacy .xls via xlrd and .csv via unified spreadsheet parser."""
    xls_bytes = make_xls_bytes({
        'Invoice': [
            ['Invoice Number', 'INV-XLS-7'],
            ['Vendor', 'Legacy Excel Co'],
            ['Invoice Date', '2026-10-02'],
            ['Currency', 'USD'],
            ['Description', 'Qty', 'Unit Price', 'Total'],
            ['Maintenance', 1, 200, 200],
            ['Subtotal', 200],
            ['Tax', 20],
            ['Total', 220],
        ]
    })
    p_xls = tmp_path / 'legacy.xls'
    p_xls.write_bytes(xls_bytes)
    xls_res = extract_excel_invoice_data(str(p_xls), 'legacy.xls')
    assert xls_res['is_supported'] is True
    assert xls_res['invoice_number'] == 'INV-XLS-7'
    assert xls_res['total'] == 220.0

    p_csv = tmp_path / 'inv.csv'
    p_csv.write_text(
        'Invoice Number,INV-CSV-3\nVendor,CSV Co\nInvoice Date,2026-10-03\nCurrency,USD\n'
        'Description,Qty,Unit Price,Total\nHosting,3,100,300\nSubtotal,300\nTax,30\nTotal,330\n',
        encoding='utf-8',
    )
    csv_res = extract_excel_invoice_data(str(p_csv), 'inv.csv')
    assert csv_res['is_supported'] is True
    assert csv_res['invoice_number'] == 'INV-CSV-3'
    assert csv_res['total'] == 330.0


def test_corrupted_files_raise_or_fail_explicitly(client, auth_headers, tmp_path):
    """Corrupted PDF, XLSX, and images must return explicit FAILED status, not UNSUPPORTED."""
    bad_pdf = tmp_path / 'bad.pdf'
    bad_pdf.write_bytes(b'%PDF-1.4\ncorrupted garbage bytes')
    try:
        extract_text_from_pdf(str(bad_pdf))
        assert False, 'Expected CorruptedFileError'
    except CorruptedFileError:
        pass

    r_pdf = client.post(
        '/api/documents/upload',
        headers=auth_headers,
        files={'file': ('corrupt.pdf', b'%PDF-1.4\ncorrupted', 'application/pdf')},
    )
    assert r_pdf.status_code == 200
    st = client.get(f"/api/documents/{r_pdf.json()['document_id']}/status", headers=auth_headers).json()
    assert st['status'] == 'FAILED'

    r_xlsx = client.post(
        '/api/documents/upload',
        headers=auth_headers,
        files={'file': ('corrupt.xlsx', b'PK\x03\x04corrupted_zip', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')},
    )
    st_x = client.get(f"/api/documents/{r_xlsx.json()['document_id']}/status", headers=auth_headers).json()
    assert st_x['status'] == 'FAILED'
