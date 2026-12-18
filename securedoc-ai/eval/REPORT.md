# SecureDoc AI — Evaluation Report

## Summary Metrics (Measured)

- **Total Labeled Documents:** 30
- **Extraction Provider (`AI_PROVIDER`):** `rules`
- **Document Processing Success Rate (non-FAILED):** 76.7% (23/30)
- **Document Failure Rate (`FAILED`):** 23.3% (7/30)
- **Expected Status Exact Match Rate:** 80.0% (24/30)
- **Latency:** p50 = `140.07 ms`, p95 = `467.23 ms`, mean = `506.0 ms`
- **Line-Item Count Match Rate:** 78.6% (22/28)

## Per-Field Extraction Accuracy

| Field | Correct | Total | Accuracy |
| :--- | ---: | ---: | ---: |
| `invoice_number` | 22 | 28 | 78.6% |
| `supplier_name` | 21 | 28 | 75.0% |
| `customer_name` | 22 | 28 | 78.6% |
| `invoice_date` | 22 | 28 | 78.6% |
| `currency` | 22 | 28 | 78.6% |
| `subtotal` | 22 | 28 | 78.6% |
| `tax` | 22 | 28 | 78.6% |
| `total` | 22 | 28 | 78.6% |

## Per-Document Results

| File | Category | Expected | Actual | Latency (ms) | Notes |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `pdf_clean_01.pdf` | digital_pdf | PROCESSED | PROCESSED | 10869.72 |  |
| `pdf_clean_02.pdf` | digital_pdf | PROCESSED | PROCESSED | 158.39 |  |
| `pdf_clean_03.pdf` | digital_pdf | PROCESSED | PROCESSED | 121.78 |  |
| `pdf_clean_04.pdf` | digital_pdf | PROCESSED | PROCESSED | 122.5 |  |
| `pdf_clean_05.pdf` | digital_pdf | PROCESSED | PROCESSED | 123.0 |  |
| `pdf_clean_06.pdf` | digital_pdf | PROCESSED | PROCESSED | 129.9 |  |
| `pdf_clean_07.pdf` | digital_pdf | PROCESSED | PROCESSED | 132.55 |  |
| `pdf_clean_08.pdf` | digital_pdf | PROCESSED | PROCESSED | 129.08 |  |
| `pdf_clean_09.pdf` | digital_pdf | PROCESSED | PROCESSED | 138.68 |  |
| `pdf_clean_10.pdf` | digital_pdf | PROCESSED | PROCESSED | 124.23 |  |
| `pdf_multipage_01.pdf` | multipage_pdf | PROCESSED | PROCESSED | 160.31 |  |
| `pdf_multipage_02.pdf` | multipage_pdf | PROCESSED | PROCESSED | 181.69 |  |
| `pdf_mismatch_01.pdf` | validation_mismatch | NEEDS_REVIEW | NEEDS_REVIEW | 165.83 |  |
| `pdf_missing_fields_02.pdf` | missing_fields | NEEDS_REVIEW | NEEDS_REVIEW | 141.47 |  |
| `scan_noisy_01.png` | scanned_png | PROCESSED | FAILED | 150.44 | Corrupted image frame: tesseract is not installed or it's not in your PATH. See README file for more |
| `scan_noisy_02.png` | scanned_png | PROCESSED | FAILED | 97.03 | Corrupted image frame: tesseract is not installed or it's not in your PATH. See README file for more |
| `scan_noisy_03.png` | scanned_png | PROCESSED | FAILED | 88.18 | Corrupted image frame: tesseract is not installed or it's not in your PATH. See README file for more |
| `scan_noisy_04.png` | scanned_png | PROCESSED | FAILED | 82.2 | Corrupted image frame: tesseract is not installed or it's not in your PATH. See README file for more |
| `scan_single_01.tiff` | tiff | PROCESSED | FAILED | 81.07 | Corrupted image frame: tesseract is not installed or it's not in your PATH. See README file for more |
| `scan_multiframe_02.tiff` | multiframe_tiff | PROCESSED | FAILED | 90.3 | Corrupted image frame: tesseract is not installed or it's not in your PATH. See README file for more |
| `xlsx_clean_01.xlsx` | xlsx | PROCESSED | PROCESSED | 163.95 |  |
| `xlsx_large_02.xlsx` | xlsx_large | PROCESSED | PROCESSED | 467.23 |  |
| `xlsx_multisheet_03.xlsx` | xlsx_multisheet | PROCESSED | PROCESSED | 251.19 |  |
| `xlsx_uncached_formula_04.xlsx` | xlsx_uncached_formula | NEEDS_REVIEW | NEEDS_REVIEW | 195.95 |  |
| `legacy_01.xls` | xls | PROCESSED | PROCESSED | 208.54 |  |
| `legacy_02.xls` | xls | PROCESSED | PROCESSED | 179.18 |  |
| `invoice_csv_01.csv` | csv | PROCESSED | PROCESSED | 149.87 |  |
| `invoice_csv_02.csv` | csv | PROCESSED | PROCESSED | 146.87 |  |
| `corrupt_01.pdf` | corrupted | FAILED | FAILED | 57.4 | Unable to open PDF file (corrupted or encrypted): Failed to open file 'C:\\Users\\Hp\\AppData\\Local |
| `monitoring_non_invoice.xlsx` | non_invoice | UNSUPPORTED | UNSUPPORTED | 71.54 | This spreadsheet could be opened successfully, but we couldn't identify it as an invoice. |

## Honest Limitations
- **Synthetic Dataset:** All 30 test invoices were programmatically generated (ReportLab PDFs, Pillow PNG/TIFF, OpenPyXL XLSX, XLWT XLS, CSV); real-world noisy vendor layouts and handwritten scans will exhibit lower accuracy.
- **Small Sample Size:** 30 files validate core pipeline mechanics and regression checks, not statistical generalization across thousands of real vendor templates.
- **Provider & OCR Environment:** Evaluated with `AI_PROVIDER=rules` (deterministic regex/spreadsheet rules when no external LLM key is set). Image/TIFF OCR requires the system `tesseract` binary; if missing on the host, scanned PNG/TIFF documents fail explicitly with `FAILED` rather than silently succeeding.

## Automated Test Suite Output (`pytest -v`)

Executed in `G:\SecureDoc_AI_Complete\securedoc-ai\backend` with `.venv\Scripts\python.exe -m pytest -v`:

```text
tests/test_api_and_search.py::test_full_api_lifecycle_correction_retry_and_search PASSED [  7%]
tests/test_api_and_search.py::test_security_auth_tenant_isolation_and_bad_uploads PASSED [ 15%]
tests/test_extraction_and_validation.py::test_no_invented_values_in_parser_and_mocked_llm PASSED [ 23%]
tests/test_extraction_and_validation.py::test_chunking_and_merge_across_long_documents PASSED [ 30%]
tests/test_extraction_and_validation.py::test_validation_rules_all_cases PASSED [ 38%]
tests/test_extraction_and_validation.py::test_duplicate_detection_and_cross_verify PASSED [ 46%]
tests/test_pipelines.py::test_digital_multipage_pdf_extraction PASSED    [ 53%]
tests/test_pipelines.py::test_mixed_pdf_runs_ocr_only_on_scanned_pages PASSED [ 61%]
tests/test_pipelines.py::test_image_preprocessing_and_ocr PASSED         [ 69%]
tests/test_pipelines.py::test_multiframe_tiff_ocr PASSED                 [ 76%]
tests/test_pipelines.py::test_xlsx_multisheet_and_uncached_formulas PASSED [ 84%]
tests/test_pipelines.py::test_xls_and_csv_parsers PASSED                 [ 92%]
tests/test_pipelines.py::test_corrupted_files_raise_or_fail_explicitly PASSED [100%]
====================== 13 passed, 120 warnings in 14.18s ======================
```

