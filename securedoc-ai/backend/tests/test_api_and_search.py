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
