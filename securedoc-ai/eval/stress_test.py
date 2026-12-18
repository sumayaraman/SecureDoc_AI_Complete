import datetime
import json
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx
import psutil
from reportlab.pdfgen import canvas as pdf_canvas

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / 'backend'
STRESS_DIR = Path(__file__).resolve().parent / 'stress'


def _find_free_port() -> int:
    """Bind an ephemeral localhost TCP port and return its port number."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return int(s.getsockname()[1])


def generate_1000_page_pdf(out_path: Path, pages: int = 1000) -> Path:
    """Generate a 1000-page digital ReportLab PDF mixing invoice headers, line items, and page subtotals."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    c = pdf_canvas.Canvas(str(out_path))
    running_subtotal = 0.0

    for p in range(1, pages + 1):
        y = 760
        c.drawString(50, y, f'Page {p} of {pages}')
        y -= 20

        if p == 1:
            for hdr_line in (
                'Vendor: Scale Systems Ltd',
                'Bill To: Enterprise Buyer Corp',
                'Invoice #: INV-SCALE-1000',
                'Date: 2026-12-18',
                'Currency: USD',
            ):
                c.drawString(50, y, hdr_line)
                y -= 20

        item_a = f'Scale Compute Node {p}A | 1 | $10.00 | $10.00'
        item_b = f'Scale Storage Block {p}B | 2 | $5.00 | $10.00'
        c.drawString(50, y, item_a)
        y -= 20
        c.drawString(50, y, item_b)
        y -= 20
        running_subtotal += 20.0

        if p % 10 == 0 and p < pages:
            c.drawString(50, y, 'Payment Terms: Net 30 | Multi-page billing schedule')
            y -= 20
        if p % 5 == 0 and p < pages:
            c.drawString(50, y, f'Subtotal Carried Forward: ${running_subtotal:,.2f}')
            y -= 20

        if p == pages:
            tax = round(running_subtotal * 0.10, 2)
            grand = round(running_subtotal + tax, 2)
            c.drawString(50, y, f'Subtotal: ${running_subtotal:.2f}')
            y -= 20
            c.drawString(50, y, f'Tax: ${tax:.2f}')
            y -= 20
            c.drawString(50, y, f'Grand Total: ${grand:.2f}')

        c.showPage()

    c.save()
    return out_path


def _process_rss_mb(proc: psutil.Process) -> float:
    """Measure total RSS in MB for the server process and any child processes."""
    try:
        rss = proc.memory_info().rss
        for ch in proc.children(recursive=True):
            try:
                rss += ch.memory_info().rss
            except psutil.Error:
                pass
        return rss / (1024 * 1024)
    except psutil.Error:
        return 0.0


def run_stress_test() -> dict:
    """Run a 1000-page digital PDF through live uvicorn upload + background processing."""
    pdf_path = STRESS_DIR / 'stress_1000p.pdf'
    generate_1000_page_pdf(pdf_path, pages=1000)
    size_bytes = pdf_path.stat().st_size
    size_mb = round(size_bytes / (1024 * 1024), 2)

    default_max_mb = 50
    max_upload_mb_raised = size_mb > default_max_mb
    effective_max_mb = int(size_mb + 10) if max_upload_mb_raised else default_max_mb

    run_tmp = Path(tempfile.mkdtemp(prefix='tmp_stress_', dir=str(STRESS_DIR)))
    storage_dir = run_tmp / 'storage'
    storage_dir.mkdir(parents=True, exist_ok=True)

    port = _find_free_port()
    base_url = f'http://127.0.0.1:{port}'

    env = os.environ.copy()
    env['DATABASE_URL'] = f"sqlite:///{(run_tmp / 'stress.db').as_posix()}"
    env['STORAGE_DIR'] = str(storage_dir)
    env['ENVIRONMENT'] = 'development'
    env['AI_PROVIDER'] = 'rules'
    env['MAX_UPLOAD_MB'] = str(effective_max_mb)
    env['HF_HUB_DISABLE_XET'] = '1'

    server_cmd = [
        sys.executable,
        '-m',
        'uvicorn',
        'app.main:app',
        '--host',
        '127.0.0.1',
        '--port',
        str(port),
    ]
    proc = subprocess.Popen(
        server_cmd,
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    ps_proc = psutil.Process(proc.pid)

    stop_monitors = threading.Event()
    peak_rss_mb = [0.0]
    health_latencies_ms: list[float] = []
    health_failures = [0]

    def rss_sampler() -> None:
        while not stop_monitors.is_set():
            cur = _process_rss_mb(ps_proc)
            if cur > peak_rss_mb[0]:
                peak_rss_mb[0] = cur
            time.sleep(0.2)

    def health_poller() -> None:
        with httpx.Client(trust_env=False, timeout=10.0) as hc:
            while not stop_monitors.is_set():
                t0 = time.perf_counter()
                try:
                    r = hc.get(f'{base_url}/health')
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    health_latencies_ms.append(dt_ms)
                    if r.status_code != 200:
                        health_failures[0] += 1
                except Exception:
                    health_failures[0] += 1
                stop_monitors.wait(1.0)

    try:
        with httpx.Client(trust_env=False, timeout=300.0) as c:
            # Wait for live uvicorn startup
            deadline = time.time() + 60.0
            ready = False
            while time.time() < deadline:
                try:
                    if c.get(f'{base_url}/health').status_code == 200:
                        ready = True
                        break
                except Exception:
                    pass
                time.sleep(0.3)
            if not ready:
                raise RuntimeError('uvicorn server failed to start within 60s')

            baseline_rss_mb = round(_process_rss_mb(ps_proc), 2)
            peak_rss_mb[0] = baseline_rss_mb

            reg = c.post(
                f'{base_url}/api/auth/register',
                json={
                    'name': 'Scale Tester',
                    'email': f'scale_{int(time.time())}@example.com',
                    'password': 'ScalePassword123!',
                    'organization_name': 'Scale Org',
                },
            )
            reg.raise_for_status()
            hdr = {'Authorization': f"Bearer {reg.json()['token']}"}

            t_rss = threading.Thread(target=rss_sampler, daemon=True)
            t_health = threading.Thread(target=health_poller, daemon=True)
            t_rss.start()
            t_health.start()

            t_start = time.perf_counter()
            with pdf_path.open('rb') as fh:
                up = c.post(
                    f'{base_url}/api/documents/upload',
                    headers=hdr,
                    files={'file': ('stress_1000p.pdf', fh, 'application/pdf')},
                )
            upload_http_status = up.status_code
            up_json = up.json()
            doc_id = up_json.get('document_id')

            final_status_payload: dict = up_json
            if upload_http_status == 200 and doc_id is not None:
                terminal = {'PROCESSED', 'COMPLETED', 'NEEDS_REVIEW', 'DUPLICATE', 'UNSUPPORTED', 'FAILED'}
                poll_deadline = time.time() + 600.0
                while time.time() < poll_deadline:
                    st_r = c.get(f'{base_url}/api/documents/{doc_id}/status', headers=hdr)
                    final_status_payload = st_r.json()
                    if final_status_payload.get('status') in terminal and final_status_payload.get('progress') == 100:
                        break
                    time.sleep(0.5)
                else:
                    final_status_payload = {**final_status_payload, 'status': 'TIMEOUT'}

            total_time_s = time.perf_counter() - t_start
            stop_monitors.set()
            t_rss.join(timeout=2.0)
            t_health.join(timeout=2.0)

        vm = psutil.virtual_memory()
        h_sorted = sorted(health_latencies_ms)
        h_p95 = h_sorted[min(len(h_sorted) - 1, int(0.95 * len(h_sorted)))] if h_sorted else 0.0

        inv_items = final_status_payload.get('items') or []
        result = {
            'run_date': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d'),
            'machine': {
                'processor': platform.processor() or platform.machine(),
                'physical_cores': psutil.cpu_count(logical=False),
                'logical_cpus': psutil.cpu_count(logical=True),
                'total_ram_gb': round(vm.total / (1024 ** 3), 2),
                'available_ram_gb_after': round(vm.available / (1024 ** 3), 2),
            },
            'pdf_pages': 1000,
            'pdf_size_bytes': size_bytes,
            'pdf_size_mb': size_mb,
            'max_upload_mb_default': default_max_mb,
            'max_upload_mb_raised': max_upload_mb_raised,
            'effective_max_upload_mb': effective_max_mb,
            'upload_http_status': upload_http_status,
            'total_time_s': round(total_time_s, 2),
            'pages_per_second': round(1000.0 / total_time_s, 2) if total_time_s > 0 else 0.0,
            'baseline_rss_mb': baseline_rss_mb,
            'peak_rss_mb': round(peak_rss_mb[0], 2),
            'final_status': final_status_payload.get('status'),
            'final_stage': final_status_payload.get('stage'),
            'invoice_number': final_status_payload.get('invoice_number'),
            'extracted_total': final_status_payload.get('total'),
            'extracted_items_count': len(inv_items),
            'error': final_status_payload.get('error') or final_status_payload.get('message'),
            'health_checks': {
                'count': len(health_latencies_ms),
                'failures': health_failures[0],
                'max_ms': round(max(health_latencies_ms), 2) if health_latencies_ms else 0.0,
                'p95_ms': round(h_p95, 2),
                'mean_ms': round(statistics.mean(health_latencies_ms), 2) if health_latencies_ms else 0.0,
            },
        }
        print(json.dumps(result, indent=2))
        return result
    finally:
        stop_monitors.set()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if proc.stderr:
            proc.stderr.close()
        shutil.rmtree(run_tmp, ignore_errors=True)


if __name__ == '__main__':
    run_stress_test()
