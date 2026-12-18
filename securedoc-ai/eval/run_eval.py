import json
import os
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / 'backend'
sys.path.insert(0, str(BACKEND_DIR))

from generate_dataset import generate_dataset  # noqa: E402


def _norm_str(v):
    return str(v).strip().lower() if v is not None else None


def _num_match(pred, gold, tol=0.05):
    if gold is None and pred is None:
        return True
    if gold is None or pred is None:
        return False
    try:
        return abs(float(pred) - float(gold)) <= tol
    except Exception:
        return False


def run_evaluation() -> dict:
    """Process the full labeled dataset through FastAPI TestClient and measure accuracy, latency, and rates."""
    eval_dir = Path(__file__).resolve().parent
    dataset_dir = eval_dir / 'dataset'
    manifest = generate_dataset(dataset_dir)

    tmp_dir = Path(tempfile.mkdtemp(prefix='securedoc_eval_'))
    os.environ['DATABASE_URL'] = f"sqlite:///{(tmp_dir / 'eval.db').as_posix()}"
    os.environ['STORAGE_DIR'] = str(tmp_dir / 'storage')
    os.environ['ENVIRONMENT'] = 'development'
    os.environ['HF_HUB_DISABLE_XET'] = '1'

    try:
        from fastapi.testclient import TestClient
        from app.main import app

        client = TestClient(app)
        reg = client.post(
            '/api/auth/register',
            json={
                'name': 'Eval Runner',
                'email': 'eval@example.com',
                'password': 'Password123!',
                'organization_name': 'Eval Org',
            },
        )
        assert reg.status_code == 200, reg.text
        hdr = {'Authorization': f"Bearer {reg.json()['token']}"}

        latencies_ms: list[float] = []
        per_doc_results: list[dict] = []

        fields_str = ['invoice_number', 'supplier_name', 'customer_name', 'invoice_date', 'currency']
        fields_num = ['subtotal', 'tax', 'total']
        field_correct = {f: 0 for f in fields_str + fields_num}
        field_total = {f: 0 for f in fields_str + fields_num}
        items_exact = 0
        items_total = 0

        success_count = 0
        failure_count = 0
        status_match_count = 0

        for entry in manifest:
            fpath = dataset_dir / 'files' / entry['filename']
            t0 = time.perf_counter()
            with fpath.open('rb') as fh:
                up = client.post(
                    '/api/documents/upload',
                    headers=hdr,
                    files={'file': (entry['filename'], fh, entry['mime_type'])},
                )
            doc_id = up.json()['document_id']
            st = client.get(f'/api/documents/{doc_id}/status', headers=hdr).json()
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(elapsed_ms)

            actual_status = st.get('status')
            expected_status = entry['expected_status']
            if actual_status == expected_status:
                status_match_count += 1

            if actual_status == 'FAILED':
                failure_count += 1
            else:
                success_count += 1

            gt = entry.get('ground_truth')
            if gt is not None and actual_status not in ('FAILED', 'UNSUPPORTED'):
                for f in fields_str:
                    field_total[f] += 1
                    if _norm_str(st.get(f)) == _norm_str(gt.get(f)):
                        field_correct[f] += 1
                for f in fields_num:
                    field_total[f] += 1
                    if _num_match(st.get(f), gt.get(f)):
                        field_correct[f] += 1
                items_total += 1
                if len(st.get('items') or []) == gt.get('items_count', 0):
                    items_exact += 1
            elif gt is not None and actual_status == 'FAILED':
                # Count missed fields on unexpected failures (e.g. missing Tesseract binary for PNG/TIFF)
                for f in fields_str + fields_num:
                    field_total[f] += 1
                items_total += 1

            per_doc_results.append({
                'filename': entry['filename'],
                'category': entry['category'],
                'expected_status': expected_status,
                'actual_status': actual_status,
                'latency_ms': round(elapsed_ms, 2),
                'error': st.get('error') or st.get('message'),
            })

        lat_sorted = sorted(latencies_ms)
        p50 = statistics.median(lat_sorted) if lat_sorted else 0.0
        p95 = lat_sorted[min(len(lat_sorted) - 1, int(0.95 * len(lat_sorted)))] if lat_sorted else 0.0
        mean_ms = statistics.mean(lat_sorted) if lat_sorted else 0.0

        summary = {
            'total_documents': len(manifest),
            'ai_provider': os.getenv('AI_PROVIDER', 'rules'),
            'status_match_count': status_match_count,
            'status_match_rate': round(status_match_count / len(manifest) * 100, 1),
            'success_count': success_count,
            'failure_count': failure_count,
            'success_rate': round(success_count / len(manifest) * 100, 1),
            'failure_rate': round(failure_count / len(manifest) * 100, 1),
            'p50_ms': round(p50, 2),
            'p95_ms': round(p95, 2),
            'mean_ms': round(mean_ms, 2),
            'field_accuracy': {
                f: {
                    'correct': field_correct[f],
                    'total': field_total[f],
                    'pct': round((field_correct[f] / field_total[f]) * 100, 1) if field_total[f] else 0.0,
                }
                for f in fields_str + fields_num
            },
            'line_item_count_match': {
                'correct': items_exact,
                'total': items_total,
                'pct': round((items_exact / items_total) * 100, 1) if items_total else 0.0,
            },
            'documents': per_doc_results,
        }

        report_lines = [
            '# SecureDoc AI — Evaluation Report',
            '',
            '## Summary Metrics (Measured)',
            '',
            f"- **Total Labeled Documents:** {summary['total_documents']}",
            f"- **Extraction Provider (`AI_PROVIDER`):** `{summary['ai_provider']}`",
            f"- **Document Processing Success Rate (non-FAILED):** {summary['success_rate']}% ({summary['success_count']}/{summary['total_documents']})",
            f"- **Document Failure Rate (`FAILED`):** {summary['failure_rate']}% ({summary['failure_count']}/{summary['total_documents']})",
            f"- **Expected Status Exact Match Rate:** {summary['status_match_rate']}% ({summary['status_match_count']}/{summary['total_documents']})",
            f"- **Latency:** p50 = `{summary['p50_ms']} ms`, p95 = `{summary['p95_ms']} ms`, mean = `{summary['mean_ms']} ms`",
            f"- **Line-Item Count Match Rate:** {summary['line_item_count_match']['pct']}% ({summary['line_item_count_match']['correct']}/{summary['line_item_count_match']['total']})",
            '',
            '## Per-Field Extraction Accuracy',
            '',
            '| Field | Correct | Total | Accuracy |',
            '| :--- | ---: | ---: | ---: |',
        ]
        for f, stats in summary['field_accuracy'].items():
            report_lines.append(f"| `{f}` | {stats['correct']} | {stats['total']} | {stats['pct']}% |")

        report_lines.extend([
            '',
            '## Per-Document Results',
            '',
            '| File | Category | Expected | Actual | Latency (ms) | Notes |',
            '| :--- | :--- | :--- | :--- | ---: | :--- |',
        ])
        for row in per_doc_results:
            note = (row['error'] or '').replace('\n', ' ')[:100]
            report_lines.append(
                f"| `{row['filename']}` | {row['category']} | {row['expected_status']} | {row['actual_status']} | {row['latency_ms']} | {note} |"
            )

        report_lines.extend([
            '',
            '## Honest Limitations',
            '- **Synthetic Dataset:** All 30 test invoices were programmatically generated (ReportLab PDFs, Pillow PNG/TIFF, OpenPyXL XLSX, XLWT XLS, CSV); real-world noisy vendor layouts and handwritten scans will exhibit lower accuracy.',
            '- **Small Sample Size:** 30 files validate core pipeline mechanics and regression checks, not statistical generalization across thousands of real vendor templates.',
            f"- **Provider & OCR Environment:** Evaluated with `AI_PROVIDER={summary['ai_provider']}` (deterministic regex/spreadsheet rules when no external LLM key is set). Image/TIFF OCR requires the system `tesseract` binary; if missing on the host, scanned PNG/TIFF documents fail explicitly with `FAILED` rather than silently succeeding.",
        ])

        report_path = eval_dir / 'REPORT.md'
        report_path.write_text('\n'.join(report_lines) + '\n', encoding='utf-8')
        print(json.dumps({k: v for k, v in summary.items() if k != 'documents'}, indent=2))
        return summary
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    run_evaluation()
