import io
import zipfile

from tests.conftest import make_pdf_bytes


def test_full_api_lifecycle_correction_retry_and_search(client, auth_headers):
    """Test upload queue, background processing, manual correction + reindex, retry, and keyword/semantic search."""
    # Upload invoice with deliberate total mismatch -> NEEDS_REVIEW
    bad_pdf = make_pdf_bytes([[
        'Vendor: Nebula Robotics',
        'Bill To: Orbital Labs',
        'Invoice #: NEB-777',
        'Date: 2026-10-18',
        'Servo Actuator | 4 | $100.00 | $400.00',
        'Subtotal: $400.00',
        'Tax: $40.00',
        'Grand Total: $999.00',
    ]])
    up = client.post('/api/documents/upload', headers=auth_headers, files={'file': ('nebula.pdf', bad_pdf, 'application/pdf')})
    assert up.status_code == 200
    assert up.json()['status'] == 'QUEUED'
    doc_id = up.json()['document_id']
    job_id = up.json()['processing_job_id']

    st = client.get(f'/api/processing-jobs/{job_id}', headers=auth_headers).json()
    assert st['status'] == 'NEEDS_REVIEW'
    assert st['progress'] == 100
    assert len(st['history']) >= 4
    inv_id = st['invoice_id']

    # Correct total + item via PATCH -> revalidates to PROCESSED & logs correction history
    patched = client.patch(
        f'/api/invoices/{inv_id}',
        headers=auth_headers,
        json={
            'total': 440.0,
            'items': [{'description': 'Robotic Lidar Module', 'quantity': 4, 'unit_price': 100.0, 'total': 400.0}],
        },
    ).json()
    assert patched['status'] == 'PROCESSED'
    assert patched['validation']['valid'] is True
    assert len(patched['correction_history']) == 1

    # Search keyword (line item + customer) and semantic
    kw = client.get('/api/search?mode=keyword&q=Lidar', headers=auth_headers).json()
    assert kw['count'] >= 1
    assert any(x['invoice_number'] == 'NEB-777' for x in kw['items'])

    sem = client.get('/api/search?mode=semantic&q=autonomous+robotics+sensor+hardware', headers=auth_headers).json()
    assert sem['count'] >= 1
    assert sem['items'][0]['score'] is not None

    # Reprocess document
    rep = client.post(f'/api/documents/{doc_id}/reprocess', headers=auth_headers)
    assert rep.status_code == 200
    assert rep.json()['status'] == 'QUEUED'


def test_security_auth_tenant_isolation_and_bad_uploads(client, auth_headers, second_org_headers):
    """Enforce authentication, cross-tenant isolation, magic-byte upload filtering, and inbound secret."""
    # 1. Unauthenticated access rejected
    assert client.get('/api/invoices').status_code == 401
    assert client.get('/api/search?q=test').status_code == 401

    # 2. Create invoice in org1 and ensure org2 cannot access it
    pdf = make_pdf_bytes([[
        'Vendor: SecretVendor',
        'Invoice #: SEC-1',
        'Date: 2026-10-01',
        'Total: $50.00',
    ]])
    up = client.post('/api/documents/upload', headers=auth_headers, files={'file': ('sec.pdf', pdf, 'application/pdf')}).json()
    st = client.get(f"/api/documents/{up['document_id']}/status", headers=auth_headers).json()
    inv_id = st['invoice_id']

    assert client.get(f'/api/invoices/{inv_id}', headers=second_org_headers).status_code == 404
    assert client.get(f"/api/documents/{up['document_id']}/status", headers=second_org_headers).status_code == 404
    org2_search = client.get('/api/search?mode=keyword&q=SecretVendor', headers=second_org_headers).json()
    assert org2_search['count'] == 0

    # 3. Reject executable & bad magic bytes
    bad_exe = client.post(
        '/api/documents/upload',
        headers=auth_headers,
        files={'file': ('payload.exe', b'MZ\x90\x00', 'application/octet-stream')},
    )
    assert bad_exe.status_code == 400

    bad_magic = client.post(
        '/api/documents/upload',
        headers=auth_headers,
        files={'file': ('spoof.pdf', b'not-a-pdf', 'application/pdf')},
    )
    assert bad_magic.status_code == 400

    # 4. Reject ZIP path traversal
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, 'w') as z:
        z.writestr('../../evil.pdf', b'%PDF-1.4\ntest')
    bad_zip = client.post(
        '/api/documents/upload',
        headers=auth_headers,
        files={'file': ('traversal.zip', zbuf.getvalue(), 'application/zip')},
    )
    assert bad_zip.status_code == 400

    # 5. Reject inbound email without matching secret
    bad_email = client.post(
        '/api/documents/email-inbound',
        json={'sender': 'x@y.com', 'recipient': 'invoices+org1@securedoc.ai', 'attachments': []},
    )
    assert bad_email.status_code == 401


def test_error_sanitization_hides_paths_and_tracebacks(client, auth_headers):
    """Job notes and API error responses must never leak filesystem paths or Python tracebacks."""
    from unittest.mock import patch
    from app.services.extractor import sanitize_error_message

    assert 'C:\\' not in sanitize_error_message(r"Failed opening C:\Users\secret\file.pdf")
    assert '/app/secret' not in sanitize_error_message("Error at /app/secret/storage/doc.pdf")
    tb_res = sanitize_error_message('Traceback (most recent call last):\n  File "/app/main.py", line 10\nRuntimeError: boom')
    assert 'Traceback' not in tb_res and '/app/main.py' not in tb_res

    # Corrupted PDF upload must fail without leaking temp directory paths
    up_bad = client.post(
        '/api/documents/upload',
        headers=auth_headers,
        files={'file': ('leak_check.pdf', b'%PDF-1.4\n%%corrupt', 'application/pdf')},
    ).json()
    st_bad = client.get(f"/api/documents/{up_bad['document_id']}/status", headers=auth_headers).json()
    assert st_bad['status'] == 'FAILED'
    err_blob = f"{st_bad.get('error') or ''} {st_bad.get('history')}"
    assert 'AppData' not in err_blob and 'Temp' not in err_blob and 'C:\\' not in err_blob and 'G:\\' not in err_blob

    # Unexpected internal traceback with POSIX/Windows paths is sanitized on job status & history
    with patch(
        'app.api.routes.extract_text',
        side_effect=RuntimeError(r'Traceback (most recent call last): File "C:\secret\app.py", line 42'),
    ):
        up_exc = client.post(
            '/api/documents/upload',
            headers=auth_headers,
            files={'file': ('crash.pdf', make_pdf_bytes([['Invoice #: ERR-1']]), 'application/pdf')},
        ).json()
    job_st = client.get(f"/api/processing-jobs/{up_exc['processing_job_id']}", headers=auth_headers).json()
    assert job_st['status'] == 'FAILED'
    job_blob = f"{job_st.get('error') or ''} {job_st.get('history')}"
    assert 'Traceback' not in job_blob and r'C:\secret' not in job_blob


def test_assistant_spending_sums_per_currency_without_bdt_default(client):
    """Assistant spending query must group by actual currency and separate null-currency invoices without BDT fallback."""
    reg = client.post(
        '/api/auth/register',
        json={
            'name': 'Currency Tester',
            'email': 'currency_assist@example.com',
            'password': 'Password123!',
            'organization_name': 'Currency Org',
        },
    )
    assert reg.status_code == 200
    hdr = {'Authorization': f"Bearer {reg.json()['token']}"}

    eur_pdf = make_pdf_bytes([[
        'Vendor: EuroCloud GmbH',
        'Invoice #: EUR-101',
        'Date: 2026-11-01',
        'Hosting | 1 | €400.00 | €400.00',
        'Subtotal: €400.00',
        'Tax: €40.00',
        'Grand Total: €440.00',
    ]])
    usd_pdf = make_pdf_bytes([[
        'Vendor: USVendor LLC',
        'Invoice #: USD-202',
        'Date: 2026-11-02',
        'Support | 1 | $150.00 | $150.00',
        'Subtotal: $150.00',
        'Tax: $15.00',
        'Grand Total: $165.00',
    ]])
    null_curr_pdf = make_pdf_bytes([[
        'Vendor: NoCurrVendor',
        'Invoice #: NC-303',
        'Date: 2026-11-03',
        'Grand Total: 75.00',
    ]])

    for fname, data in [('eur.pdf', eur_pdf), ('usd.pdf', usd_pdf), ('nc.pdf', null_curr_pdf)]:
        up = client.post('/api/documents/upload', headers=hdr, files={'file': (fname, data, 'application/pdf')})
        assert up.status_code == 200

    res = client.post('/api/assistant/query', headers=hdr, json={'question': 'How much total spending?'})
    assert res.status_code == 200
    ans = res.json()['answer']
    assert 'BDT' not in ans
    assert 'EUR 440.00' in ans
    assert 'USD 165.00' in ans
    assert 'null currency' in ans and '75.00' in ans

    res_vendor = client.post('/api/assistant/query', headers=hdr, json={'question': 'How much spent with NoCurrVendor?'})
    assert res_vendor.status_code == 200
    ans_v = res_vendor.json()['answer']
    assert 'BDT' not in ans_v
    assert 'null currency' in ans_v and '75.00' in ans_v
