import csv
import io
import json
import random
from pathlib import Path

import openpyxl
import xlwt
from PIL import Image, ImageDraw, ImageFilter
from reportlab.pdfgen import canvas as pdf_canvas


def _save_pdf(path: Path, pages: list[list[str]]) -> None:
    """Write a multi-page digital PDF invoice via ReportLab."""
    c = pdf_canvas.Canvas(str(path))
    for page_lines in pages:
        y = 760
        for line in page_lines:
            c.drawString(50, y, line)
            y -= 20
        c.showPage()
    c.save()


def _save_noisy_image(path: Path, lines: list[str], fmt: str = 'PNG', rotate_deg: float = 0.0) -> None:
    """Render a synthetic scanned image with slight rotation and Gaussian blur."""
    img = Image.new('RGB', (720, 420), (242, 242, 242))
    draw = ImageDraw.Draw(img)
    y = 30
    for line in lines:
        draw.text((35, y), line, fill=(25, 25, 25))
        y += 30
    if abs(rotate_deg) > 0:
        img = img.rotate(rotate_deg, expand=True, fillcolor=(242, 242, 242))
    img = img.filter(ImageFilter.GaussianBlur(radius=0.4))
    img.save(path, format=fmt)


def _save_multiframe_tiff(path: Path, pages: list[list[str]]) -> None:
    """Render a multi-frame TIFF invoice fixture."""
    frames = []
    for lines in pages:
        img = Image.new('RGB', (720, 360), 'white')
        draw = ImageDraw.Draw(img)
        y = 30
        for line in lines:
            draw.text((35, y), line, fill='black')
            y += 30
        frames.append(img)
    frames[0].save(path, format='TIFF', save_all=True, append_images=frames[1:])


def _save_xlsx(path: Path, sheets: dict[str, list[list]]) -> None:
    """Write an XLSX workbook with one or more sheets."""
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(name)
        ws.title = name
        first = False
        for row in rows:
            ws.append(row)
    wb.save(path)


def _save_xls(path: Path, sheets: dict[str, list[list]]) -> None:
    """Write a legacy binary .xls workbook via xlwt."""
    wb = xlwt.Workbook()
    for name, rows in sheets.items():
        ws = wb.add_sheet(name)
        for r_idx, row in enumerate(rows):
            for c_idx, val in enumerate(row):
                ws.write(r_idx, c_idx, val)
    wb.save(path)


def generate_dataset(out_dir: Path) -> list[dict]:
    """Generate 30 labeled synthetic documents across PDF, PNG, TIFF, XLSX, XLS, CSV, and failure cases."""
    files_dir = out_dir / 'files'
    files_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    manifest: list[dict] = []

    currencies = [('USD', '$'), ('EUR', '€'), ('GBP', '£'), ('BDT', 'BDT ')]
    suppliers = ['Apex Systems Ltd', 'Nordic Cloud AB', 'Delta Logistics Inc', 'Beacon Hardware Co', 'Vertex Consulting']
    customers = ['Acme Trading', 'Orion Retail', 'Summit Health', 'Vanguard Finance']

    # 1. 10 clean single-page digital PDFs
    for idx in range(1, 11):
        curr_code, sym = currencies[idx % len(currencies)]
        sup = suppliers[idx % len(suppliers)]
        cust = customers[idx % len(customers)]
        inv_num = f'INV-2026-{100 + idx}'
        inv_date = f'2026-10-{10 + idx:02d}'
        items = [
            {'description': f'Service Package {idx}A', 'quantity': 2.0, 'unit_price': 150.0, 'total': 300.0},
            {'description': f'Support Module {idx}B', 'quantity': 1.0, 'unit_price': 100.0 * idx, 'total': 100.0 * idx},
        ]
        subtotal = round(sum(i['total'] for i in items), 2)
        tax = round(subtotal * 0.10, 2)
        total = round(subtotal + tax, 2)
        fname = f'pdf_clean_{idx:02d}.pdf'
        lines = [
            f'Vendor: {sup}',
            f'Bill To: {cust}',
            f'Invoice #: {inv_num}',
            f'Date: {inv_date}',
            *[f"{i['description']} | {int(i['quantity'])} | {sym}{i['unit_price']:.2f} | {sym}{i['total']:.2f}" for i in items],
            f'Subtotal: {sym}{subtotal:.2f}',
            f'Tax: {sym}{tax:.2f}',
            f'Grand Total: {sym}{total:.2f}',
        ]
        _save_pdf(files_dir / fname, [lines])
        manifest.append({
            'filename': fname,
            'mime_type': 'application/pdf',
            'category': 'digital_pdf',
            'expected_status': 'PROCESSED',
            'ground_truth': {
                'invoice_number': inv_num,
                'supplier_name': sup,
                'customer_name': cust,
                'invoice_date': inv_date,
                'currency': curr_code,
                'subtotal': subtotal,
                'tax': tax,
                'total': total,
                'items_count': len(items),
            },
        })

    # 2. 2 multi-page PDFs (3 pages with page-break subtotals)
    for idx in range(1, 3):
        inv_num = f'INV-MP-{200 + idx}'
        sup = suppliers[idx]
        cust = customers[idx]
        inv_date = f'2026-11-0{idx}'
        pages = [
            [f'Vendor: {sup}', f'Bill To: {cust}', f'Invoice #: {inv_num}', f'Date: {inv_date}',
             'Rack Unit 1 | 2 | $200.00 | $400.00', 'Subtotal Carried Forward: $400.00', 'Page 1 of 3'],
            ['Rack Unit 2 | 1 | $300.00 | $300.00', 'Subtotal Carried Forward: $700.00', 'Page 2 of 3'],
            ['Rack Unit 3 | 3 | $100.00 | $300.00', 'Subtotal: $1000.00', 'Tax: $100.00', 'Grand Total: $1100.00', 'Page 3 of 3'],
        ]
        fname = f'pdf_multipage_{idx:02d}.pdf'
        _save_pdf(files_dir / fname, pages)
        manifest.append({
            'filename': fname,
            'mime_type': 'application/pdf',
            'category': 'multipage_pdf',
            'expected_status': 'PROCESSED',
            'ground_truth': {
                'invoice_number': inv_num,
                'supplier_name': sup,
                'customer_name': cust,
                'invoice_date': inv_date,
                'currency': 'USD',
                'subtotal': 1000.0,
                'tax': 100.0,
                'total': 1100.0,
                'items_count': 3,
            },
        })

    # 3. 2 incomplete / mismatch PDFs (NEEDS_REVIEW)
    _save_pdf(files_dir / 'pdf_mismatch_01.pdf', [[
        'Vendor: Mismatch Ltd', 'Bill To: Client A', 'Invoice #: INV-MIS-1', 'Date: 2026-10-20',
        'Sensor Kit | 2 | $50.00 | $100.00', 'Subtotal: $100.00', 'Tax: $10.00', 'Grand Total: $250.00'
    ]])
    manifest.append({
        'filename': 'pdf_mismatch_01.pdf',
        'mime_type': 'application/pdf',
        'category': 'validation_mismatch',
        'expected_status': 'NEEDS_REVIEW',
        'ground_truth': {
            'invoice_number': 'INV-MIS-1', 'supplier_name': 'Mismatch Ltd', 'customer_name': 'Client A',
            'invoice_date': '2026-10-20', 'currency': 'USD', 'subtotal': 100.0, 'tax': 10.0, 'total': 250.0, 'items_count': 1,
        },
    })

    _save_pdf(files_dir / 'pdf_missing_fields_02.pdf', [[
        'Invoice', 'Consulting Hours | 3 | $100.00 | $300.00', 'Total: $300.00'
    ]])
    manifest.append({
        'filename': 'pdf_missing_fields_02.pdf',
        'mime_type': 'application/pdf',
        'category': 'missing_fields',
        'expected_status': 'NEEDS_REVIEW',
        'ground_truth': {
            'invoice_number': None, 'supplier_name': None, 'customer_name': None,
            'invoice_date': None, 'currency': 'USD', 'subtotal': None, 'tax': None, 'total': 300.0, 'items_count': 1,
        },
    })

    # 4. 4 noisy PNG scans
    for idx in range(1, 5):
        inv_num = f'INV-PNG-{300 + idx}'
        sup = suppliers[idx % len(suppliers)]
        fname = f'scan_noisy_{idx:02d}.png'
        _save_noisy_image(
            files_dir / fname,
            [f'Vendor: {sup}', f'Invoice #: {inv_num}', 'Date: 2026-10-22', 'Audit Service | 1 | $250.00 | $250.00', 'Subtotal: $250.00', 'Tax: $25.00', 'Grand Total: $275.00'],
            fmt='PNG',
            rotate_deg=(-1.5 if idx % 2 else 1.5),
        )
        manifest.append({
            'filename': fname,
            'mime_type': 'image/png',
            'category': 'scanned_png',
            'expected_status': 'PROCESSED',
            'ground_truth': {
                'invoice_number': inv_num, 'supplier_name': sup, 'customer_name': None,
                'invoice_date': '2026-10-22', 'currency': 'USD', 'subtotal': 250.0, 'tax': 25.0, 'total': 275.0, 'items_count': 1,
            },
        })

    # 5. 2 TIFF images (1 single-frame, 1 multi-frame)
    _save_noisy_image(
        files_dir / 'scan_single_01.tiff',
        ['Vendor: TiffCorp', 'Invoice #: INV-TIF-401', 'Date: 2026-10-23', 'Item X | 2 | $100.00 | $200.00', 'Subtotal: $200.00', 'Tax: $20.00', 'Grand Total: $220.00'],
        fmt='TIFF',
    )
    manifest.append({
        'filename': 'scan_single_01.tiff',
        'mime_type': 'image/tiff',
        'category': 'tiff',
        'expected_status': 'PROCESSED',
        'ground_truth': {
            'invoice_number': 'INV-TIF-401', 'supplier_name': 'TiffCorp', 'customer_name': None,
            'invoice_date': '2026-10-23', 'currency': 'USD', 'subtotal': 200.0, 'tax': 20.0, 'total': 220.0, 'items_count': 1,
        },
    })

    _save_multiframe_tiff(
        files_dir / 'scan_multiframe_02.tiff',
        [
            ['Vendor: TiffCorp', 'Invoice #: INV-TIF-402', 'Date: 2026-10-24'],
            ['Item Y | 3 | $100.00 | $300.00', 'Subtotal: $300.00', 'Tax: $30.00', 'Grand Total: $330.00'],
        ],
    )
    manifest.append({
        'filename': 'scan_multiframe_02.tiff',
        'mime_type': 'image/tiff',
        'category': 'multiframe_tiff',
        'expected_status': 'PROCESSED',
        'ground_truth': {
            'invoice_number': 'INV-TIF-402', 'supplier_name': 'TiffCorp', 'customer_name': None,
            'invoice_date': '2026-10-24', 'currency': 'USD', 'subtotal': 300.0, 'tax': 30.0, 'total': 330.0, 'items_count': 1,
        },
    })

    # 6. 4 XLSX workbooks (clean, 15 items, multi-sheet, uncached formula)
    _save_xlsx(files_dir / 'xlsx_clean_01.xlsx', {
        'Invoice': [
            ['Invoice Number', 'INV-XL-501'], ['Vendor', 'ExcelPro Ltd'], ['Bill To', 'Beta Corp'],
            ['Invoice Date', '2026-10-25'], ['Currency', 'USD'],
            ['Description', 'Qty', 'Unit Price', 'Total'],
            ['License Seat', 5, 100, 500],
            ['Subtotal', 500], ['Tax', 50], ['Grand Total', 550],
        ]
    })
    manifest.append({
        'filename': 'xlsx_clean_01.xlsx',
        'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'category': 'xlsx',
        'expected_status': 'PROCESSED',
        'ground_truth': {
            'invoice_number': 'INV-XL-501', 'supplier_name': 'ExcelPro Ltd', 'customer_name': 'Beta Corp',
            'invoice_date': '2026-10-25', 'currency': 'USD', 'subtotal': 500.0, 'tax': 50.0, 'total': 550.0, 'items_count': 1,
        },
    })

    large_rows = [
        ['Invoice Number', 'INV-XL-502'], ['Vendor', 'BulkSupply Co'], ['Bill To', 'RetailMart'],
        ['Invoice Date', '2026-10-26'], ['Currency', 'USD'],
        ['Description', 'Qty', 'Unit Price', 'Total'],
    ] + [[f'SKU-{i:02d}', 2, 25, 50] for i in range(1, 16)] + [['Subtotal', 750], ['Tax', 75], ['Grand Total', 825]]
    _save_xlsx(files_dir / 'xlsx_large_02.xlsx', {'Invoice': large_rows})
    manifest.append({
        'filename': 'xlsx_large_02.xlsx',
        'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'category': 'xlsx_large',
        'expected_status': 'PROCESSED',
        'ground_truth': {
            'invoice_number': 'INV-XL-502', 'supplier_name': 'BulkSupply Co', 'customer_name': 'RetailMart',
            'invoice_date': '2026-10-26', 'currency': 'USD', 'subtotal': 750.0, 'tax': 75.0, 'total': 825.0, 'items_count': 15,
        },
    })

    _save_xlsx(files_dir / 'xlsx_multisheet_03.xlsx', {
        'Summary': [
            ['Invoice Number', 'INV-XL-503'], ['Vendor', 'MultiSheet Inc'], ['Bill To', 'Omni Group'],
            ['Invoice Date', '2026-10-27'], ['Currency', 'USD'], ['Subtotal', 300], ['Tax', 30], ['Grand Total', 330],
        ],
        'LineItems': [
            ['Description', 'Qty', 'Unit Price', 'Total'],
            ['Part Alpha', 2, 100, 200],
            ['Part Beta', 1, 100, 100],
        ],
    })
    manifest.append({
        'filename': 'xlsx_multisheet_03.xlsx',
        'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'category': 'xlsx_multisheet',
        'expected_status': 'PROCESSED',
        'ground_truth': {
            'invoice_number': 'INV-XL-503', 'supplier_name': 'MultiSheet Inc', 'customer_name': 'Omni Group',
            'invoice_date': '2026-10-27', 'currency': 'USD', 'subtotal': 300.0, 'tax': 30.0, 'total': 330.0, 'items_count': 2,
        },
    })

    _save_xlsx(files_dir / 'xlsx_uncached_formula_04.xlsx', {
        'Invoice': [
            ['Invoice Number', 'INV-XL-504'], ['Vendor', 'FormulaCo'], ['Invoice Date', '2026-10-28'], ['Currency', 'USD'],
            ['Description', 'Qty', 'Unit Price', 'Total'],
            ['Widget F', 2, 100, '=B7*C7'],
            ['Subtotal', '=SUM(D7:D7)'], ['Tax', 20], ['Grand Total', 220],
        ]
    })
    manifest.append({
        'filename': 'xlsx_uncached_formula_04.xlsx',
        'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'category': 'xlsx_uncached_formula',
        'expected_status': 'NEEDS_REVIEW',
        'ground_truth': {
            'invoice_number': 'INV-XL-504', 'supplier_name': 'FormulaCo', 'customer_name': None,
            'invoice_date': '2026-10-28', 'currency': 'USD', 'subtotal': None, 'tax': 20.0, 'total': 220.0, 'items_count': 1,
        },
    })

    # 7. 2 legacy .xls files
    for idx in range(1, 3):
        inv_num = f'INV-XLS-60{idx}'
        fname = f'legacy_{idx:02d}.xls'
        _save_xls(files_dir / fname, {
            'Invoice': [
                ['Invoice Number', inv_num], ['Vendor', 'Legacy Vendor Ltd'], ['Bill To', 'Client X'],
                ['Invoice Date', f'2026-10-2{idx}'], ['Currency', 'USD'],
                ['Description', 'Qty', 'Unit Price', 'Total'],
                ['Legacy Item', 2, 125, 250],
                ['Subtotal', 250], ['Tax', 25], ['Grand Total', 275],
            ]
        })
        manifest.append({
            'filename': fname,
            'mime_type': 'application/vnd.ms-excel',
            'category': 'xls',
            'expected_status': 'PROCESSED',
            'ground_truth': {
                'invoice_number': inv_num, 'supplier_name': 'Legacy Vendor Ltd', 'customer_name': 'Client X',
                'invoice_date': f'2026-10-2{idx}', 'currency': 'USD', 'subtotal': 250.0, 'tax': 25.0, 'total': 275.0, 'items_count': 1,
            },
        })

    # 8. 2 CSV files
    for idx in range(1, 3):
        inv_num = f'INV-CSV-70{idx}'
        fname = f'invoice_csv_{idx:02d}.csv'
        with open(files_dir / fname, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerows([
                ['Invoice Number', inv_num], ['Vendor', 'CloudCSV Corp'], ['Bill To', 'DataBuyer'],
                ['Invoice Date', f'2026-11-0{idx}'], ['Currency', 'USD'],
                ['Description', 'Qty', 'Unit Price', 'Total'],
                ['Storage GB', 10, 15, 150],
                ['Subtotal', 150], ['Tax', 15], ['Grand Total', 165],
            ])
        manifest.append({
            'filename': fname,
            'mime_type': 'text/csv',
            'category': 'csv',
            'expected_status': 'PROCESSED',
            'ground_truth': {
                'invoice_number': inv_num, 'supplier_name': 'CloudCSV Corp', 'customer_name': 'DataBuyer',
                'invoice_date': f'2026-11-0{idx}', 'currency': 'USD', 'subtotal': 150.0, 'tax': 15.0, 'total': 165.0, 'items_count': 1,
            },
        })

    # 9. 2 negative / corrupted cases (corrupt.pdf -> FAILED, monitoring.xlsx -> UNSUPPORTED)
    (files_dir / 'corrupt_01.pdf').write_bytes(b'%PDF-1.4\n%%corrupted binary payload')
    manifest.append({
        'filename': 'corrupt_01.pdf',
        'mime_type': 'application/pdf',
        'category': 'corrupted',
        'expected_status': 'FAILED',
        'ground_truth': None,
    })

    _save_xlsx(files_dir / 'monitoring_non_invoice.xlsx', {
        'Metrics': [
            ['URL', 'HTTP Code', 'Response Time', 'Uptime'],
            ['https://example.com', 200, 120, '99.9%'],
            ['https://api.example.com', 500, 450, '98.1%'],
        ]
    })
    manifest.append({
        'filename': 'monitoring_non_invoice.xlsx',
        'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'category': 'non_invoice',
        'expected_status': 'UNSUPPORTED',
        'ground_truth': None,
    })

    (out_dir / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return manifest


if __name__ == '__main__':
    base = Path(__file__).resolve().parent / 'dataset'
    items = generate_dataset(base)
    print(f'Generated {len(items)} synthetic evaluation documents in {base}')
