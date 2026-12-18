import asyncio
from decimal import Decimal

from app.services.ai import AIService, build_chat_completions_url, chunk_text, merge_chunk_results, parse_llm_json
from app.services.extractor import parse_invoice
from app.services.validation import cross_verify_invoices, validate_invoice
from tests.conftest import make_pdf_bytes, make_xlsx_bytes


def test_no_invented_values_in_parser_and_mocked_llm():
    """Missing fields must stay None and never invent dates, filenames, currencies, or 0.0."""
    res = parse_invoice('Invoice\nSome description text only', 'arbitrary_filename.pdf')
    assert res['invoice_number'] is None
    assert res['invoice_date'] is None
    assert res['supplier_name'] is None
    assert res['customer_name'] is None
    assert res['currency'] is None
    assert res['subtotal'] is None
    assert res['tax'] is None
    assert res['total'] is None
    assert 'invoice_number' in res['uncertain_fields']

    class MockNullLLM:
        async def extract_invoice(self, text: str, filename: str):
            return {
                'invoice_number': 'LLM-42',
                'invoice_date': None,
                'supplier_name': 'Mocked Supplier',
                'customer_name': None,
                'subtotal': 100.0,
                'discount': None,
                'tax': None,
                'total': 100.0,
                'currency': 'USD',
                'confidence': 88,
                'uncertain_fields': ['invoice_date', 'customer_name', 'tax'],
                'items': [{'description': 'Consulting', 'quantity': 1, 'unit_price': 100.0, 'total': 100.0}],
                'extraction_method': 'openai_compatible',
            }

    svc = AIService(provider=MockNullLLM())
    out = asyncio.run(svc.extract_invoice('raw text', 'inv.pdf'))
    assert out['invoice_number'] == 'LLM-42'
    assert out['invoice_date'] is None
    assert out['tax'] is None
    assert out['extraction_method'] == 'openai_compatible'


def test_chunking_and_merge_across_long_documents():
    """Long extracted text splits into overlapping chunks and merges cleanly."""
    long_text = '\n'.join(f'Service line {i} | 1 | $10.00 | $10.00' for i in range(1200))
    chunks = chunk_text(long_text, max_chars=15000, overlap=200)
    assert len(chunks) >= 3
    merged = merge_chunk_results([
        {'invoice_number': 'INV-LONG', 'supplier_name': 'BigCo', 'items': [{'description': 'A', 'quantity': 1, 'unit_price': 10, 'total': 10}], 'confidence': 80, 'uncertain_fields': ['total']},
        {'total': 50.0, 'items': [{'description': 'B', 'quantity': 2, 'unit_price': 20, 'total': 40}], 'confidence': 90, 'uncertain_fields': []},
    ])
    assert merged['invoice_number'] == 'INV-LONG'
    assert merged['total'] == 50.0
    assert len(merged['items']) == 2


def test_validation_rules_all_cases():
    """Verify missing fields, bad numerics, line-item math, subtotal mismatch, and total mismatch."""
    # Missing required fields
    v_missing = validate_invoice([], None, None, None, None, check_required=True)
    assert v_missing['valid'] is False
    assert any('invoice_number' in e for e in v_missing['errors'])
    assert any('total' in e for e in v_missing['errors'])

    # Bad numeric / negative
    v_bad = validate_invoice([], 'not-a-number', None, Decimal('-5'), Decimal('100'))
    assert v_bad['valid'] is False
    assert any('Non-numeric' in e for e in v_bad['errors'])
    assert any('Negative' in e for e in v_bad['errors'])

    # qty * price != line total AND sum(items) != subtotal
    v_item_bad = validate_invoice(
        [{'description': 'Widget', 'quantity': 2, 'unit_price': 50, 'total': 120}],
        Decimal('100'), Decimal('0'), Decimal('10'), Decimal('110')
    )
    assert v_item_bad['valid'] is False
    assert any('math mismatch' in e for e in v_item_bad['errors'])
    assert any('does not match extracted subtotal' in e for e in v_item_bad['errors'])

    # Valid invoice
    v_ok = validate_invoice(
        [{'description': 'Widget', 'quantity': 2, 'unit_price': 50, 'total': 100}],
        Decimal('100'), Decimal('0'), Decimal('10'), Decimal('110'),
        invoice_number='INV-1', supplier_name='Acme', invoice_date='2026-10-01', currency='USD', check_required=True
    )
    assert v_ok['valid'] is True
    assert v_ok['errors'] == []


def test_duplicate_detection_and_cross_verify(client, auth_headers):
    """Detect duplicates by hash and by invoice_number+supplier, and cross-verify PDF vs Excel."""
    pdf_a = make_pdf_bytes([[
        'Vendor: CrossCo',
        'Bill To: ClientZ',
        'Invoice #: CV-900',
        'Date: 2026-10-12',
        'Hardware Rack | 2 | $150.00 | $300.00',
        'Subtotal: $300.00',
        'Tax: $30.00',
        'Grand Total: $330.00',
    ]])
    r1 = client.post('/api/documents/upload', headers=auth_headers, files={'file': ('cv1.pdf', pdf_a, 'application/pdf')}).json()
    st1 = client.get(f"/api/documents/{r1['document_id']}/status", headers=auth_headers).json()
    assert st1['status'] == 'PROCESSED'

    # Re-upload identical file -> DUPLICATE
    r_dup = client.post('/api/documents/upload', headers=auth_headers, files={'file': ('cv1_copy.pdf', pdf_a, 'application/pdf')}).json()
    st_dup = client.get(f"/api/documents/{r_dup['document_id']}/status", headers=auth_headers).json()
    assert st_dup['status'] == 'DUPLICATE'
    assert st_dup['duplicate_of'] == st1['invoice_id']

    # Cross-verify against Excel with different total
    xlsx_b = make_xlsx_bytes({
        'Invoice': [
            ['Invoice Number', 'CV-900'],
            ['Vendor', 'CrossCo'],
            ['Bill To', 'ClientZ'],
            ['Invoice Date', '2026-10-12'],
            ['Currency', 'USD'],
            ['Description', 'Qty', 'Unit Price', 'Total'],
            ['Hardware Rack', 2, 150, 300],
            ['Subtotal', 300],
            ['Tax', 30],
            ['Grand Total', 400],
        ]
    })
    r_xl = client.post(
        '/api/documents/upload',
        headers=auth_headers,
        files={'file': ('cv2.xlsx', xlsx_b, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')},
    ).json()

    cv = client.post(
        '/api/invoices/cross-verify',
        headers=auth_headers,
        json={'document_id_a': r1['document_id'], 'document_id_b': r_xl['document_id']},
    ).json()
    assert cv['match'] is False
    assert any(m['field'] == 'total' for m in cv['mismatches'])

    # Pure unit check on cross_verify_invoices matching completely
    ok_cv = cross_verify_invoices(
        {'id': 1, 'filename': 'a.pdf'},
        {'invoice_number': '1', 'supplier_name': 'S', 'customer_name': 'C', 'invoice_date': '2026-01-01', 'currency': 'USD', 'subtotal': 100, 'tax': 10, 'total': 110},
        [{'description': 'Item', 'quantity': 1, 'total': 100}],
        {'id': 2, 'filename': 'b.xlsx'},
        {'invoice_number': '1', 'supplier_name': 'S', 'customer_name': 'C', 'invoice_date': '2026-01-01', 'currency': 'USD', 'subtotal': 100, 'tax': 10, 'total': 110},
        [{'description': 'Item', 'quantity': 1, 'total': 100}],
    )
    assert ok_cv['match'] is True


def test_openai_url_normalization_and_json_parsing():
    """Normalize AI_BASE_URL without doubling /chat/completions and parse fenced/wrapped LLM JSON."""
    assert build_chat_completions_url('https://generativelanguage.googleapis.com/v1beta/openai/') == 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions'
    assert build_chat_completions_url('https://example.com/v1/chat/completions/') == 'https://example.com/v1/chat/completions'
    parsed = parse_llm_json('Here is the result:\n```json\n{"invoice_number": "INV-9", "total": null}\n```')
    assert parsed['invoice_number'] == 'INV-9'
    assert parsed['total'] is None
