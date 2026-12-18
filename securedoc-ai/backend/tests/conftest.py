import io
import os
import shutil
import tempfile
from pathlib import Path

import openpyxl
import pytest
import xlwt
from PIL import Image, ImageDraw
from reportlab.pdfgen import canvas as pdf_canvas

# Configure isolated test environment BEFORE importing app modules
_TEST_TMP = Path(tempfile.mkdtemp(prefix='securedoc_pytest_'))
os.environ['DATABASE_URL'] = f"sqlite:///{(_TEST_TMP / 'test.db').as_posix()}"
os.environ['STORAGE_DIR'] = str(_TEST_TMP / 'storage')
os.environ['ENVIRONMENT'] = 'development'
os.environ['EMAIL_INBOUND_SECRET'] = 'pytest-inbound-secret'
os.environ['HF_HUB_DISABLE_XET'] = '1'
os.environ['AI_PROVIDER'] = 'rules'

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope='session', autouse=True)
def cleanup_test_tempdir():
    """Remove temporary SQLite database and file storage after pytest session finishes."""
    yield
    shutil.rmtree(_TEST_TMP, ignore_errors=True)


@pytest.fixture(scope='session')
def client():
    """Provide a FastAPI TestClient bound to the isolated test database."""
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope='session')
def auth_headers(client):
    """Register and return Bearer headers for primary organization owner."""
    r = client.post(
        '/api/auth/register',
        json={
            'name': 'Tester One',
            'email': 'tester1@example.com',
            'password': 'Password123!',
            'organization_name': 'Org Alpha',
        },
    )
    assert r.status_code == 200, r.text
    return {'Authorization': f"Bearer {r.json()['token']}"}


@pytest.fixture(scope='session')
def second_org_headers(client):
    """Register and return Bearer headers for a second isolated tenant organization."""
    r = client.post(
        '/api/auth/register',
        json={
            'name': 'Tester Two',
            'email': 'tester2@example.com',
            'password': 'Password123!',
            'organization_name': 'Org Beta',
        },
    )
    assert r.status_code == 200, r.text
    return {'Authorization': f"Bearer {r.json()['token']}"}


def make_pdf_bytes(pages: list[list[str]]) -> bytes:
    """Create a multi-page ReportLab PDF from lists of text lines per page."""
    buf = io.BytesIO()
    c = pdf_canvas.Canvas(buf)
    for page_lines in pages:
        y = 760
        for line in page_lines:
            c.drawString(50, y, line)
            y -= 20
        c.showPage()
    c.save()
    return buf.getvalue()


def make_png_bytes(lines: list[str], size=(600, 300)) -> bytes:
    """Render an invoice PNG image fixture."""
    img = Image.new('RGB', size, 'white')
    draw = ImageDraw.Draw(img)
    y = 20
    for line in lines:
        draw.text((20, y), line, fill='black')
        y += 26
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def make_multiframe_tiff_bytes(pages: list[list[str]], size=(600, 260)) -> bytes:
    """Render a multi-frame TIFF image fixture."""
    frames = []
    for lines in pages:
        img = Image.new('RGB', size, 'white')
        draw = ImageDraw.Draw(img)
        y = 20
        for line in lines:
            draw.text((20, y), line, fill='black')
            y += 26
        frames.append(img)
    buf = io.BytesIO()
    frames[0].save(buf, format='TIFF', save_all=True, append_images=frames[1:])
    return buf.getvalue()


def make_xlsx_bytes(sheets: dict[str, list[list]]) -> bytes:
    """Create an XLSX workbook bytes buffer from a sheet->rows mapping."""
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(name)
        ws.title = name
        first = False
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_xls_bytes(sheets: dict[str, list[list]]) -> bytes:
    """Create a legacy BIFF8 XLS workbook bytes buffer via xlwt."""
    wb = xlwt.Workbook()
    for name, rows in sheets.items():
        ws = wb.add_sheet(name)
        for r_idx, row in enumerate(rows):
            for c_idx, val in enumerate(row):
                ws.write(r_idx, c_idx, val)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
