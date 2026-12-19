# Fixture benchmark

The [independent answer key](../fixtures/answer-key.json) describes the printed values. Each run submits 30 files across the two [supported layouts](LAYOUTS.md): 22 unique text PDFs, five readable scans, two additional exact duplicates, and a corrupt file. The scorer compares seven fields on the 27 unique readable files before correction, including the printed amounts on two intentionally inconsistent invoices. It compares normalized supplier names, text identifiers with leading zeroes, ISO dates, uppercase currencies and two-decimal amounts. A missing field counts as a miss, and a document is exact when all seven fields match. Language grouping uses the fixture labels for evaluation only. The worker does not read the filenames to derive invoice values or access the answer key.

| Before correction | Field matches | Field accuracy | Exact invoices |
| --- | ---: | ---: | ---: |
| Embedded PDF text | 154 / 154 | 100% | 22 / 22 |
| OCR scans | 32 / 35 | 91.4% | 4 / 5 |
| All readable unique invoices | 186 / 189 | 98.4% | 26 / 27 |

Both latest runs produced the same language breakdown: **English 119/119 fields and 17/17 invoices**, **Arabic 67/70 fields and 9/10 invoices**. Both PDFs with embedded text and scans are included in these language totals.

Supplier, invoice number, invoice date, and currency each matched 27/27. Subtotal, VAT, and total each matched 26/27. In the baseline, the three amounts on `22-ar-scan.png` required entry from the source. Their original OCR readings remain in the record. A second run changed the amounts and label punctuation and shuffled and renamed the files. It produced the same field and document scores. On that run, the Arabic-digit total was read as `6001.00` instead of `405.56`, while the other two amounts were unreadable. The invoice remained in Review.

| Latest run | Batch elapsed | Elapsed per submitted file | Summed worker time | Approved SAR | Approved AED |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard fixture | 4.872 s | 0.162 s | 4.432 s | 4,802.72 | 4,047.72 |
| Renamed, varied and shuffled fixture | 5.474 s | 0.182 s | 4.921 s | 4,025.32 | 3,392.52 |

Batch elapsed includes submission, sequential processing, and polling until the last record settles. Elapsed per submitted file divides wall time by 30, including duplicates and the corrupt file. Worker time adds the recorded durations for extraction and validation. The runs used separate fresh SQLite volumes in Docker Desktop on an AMD Ryzen 7 5800H, Linux x86‑64 containers, Python 3.13.18, PyMuPDF 1.27.2 and Tesseract 5.3.0 with `ara` and `eng`. Fonts included Noto Arabic and DejaVu. These timings and accuracy figures describe the tested synthetic layouts and vary with the hardware and workload.

## Acceptance

- Both API runs started with 20 Approved, seven Review, two Duplicate, and one Failed. Only the five scans transitioned to Approved. The two mismatches stayed in Review.
- The API snapshots passed `tools/check_demo.py`. The scorer reopened both exports and compared all 25 rows against approved database-backed API records. Arabic names, text identifier `0007`, numeric XLSX cells, and the separate currency sums matched.
- Backend verification covered both sides of the 0.01 tolerance, missing fields and ambiguous dates, duplicate keys with different bytes, concurrent upload retries, original and revised values, restart recovery, unsupported layouts, file limits, and spreadsheet formula handling.

## Reproduce

From the repository root in PowerShell, start a dedicated project with a clean volume and choose a free API port. The benchmark writes its actual before and after snapshots, reports, and exports under `qa-results/`.

```powershell
$env:API_PORT = '18767'
docker compose -p invoiceflow-benchmark up --build -d --wait api
New-Item -ItemType Directory -Force qa-results | Out-Null
docker run --rm --network invoiceflow-benchmark_default -v "${PWD}/qa-results:/qa" invoiceflow-benchmark-api python tools/benchmark.py --api http://api:8000 --output /qa/benchmark
docker run --rm -v "${PWD}/qa-results:/qa" invoiceflow-benchmark-api python tools/check_demo.py /qa/benchmark/before.json /qa/benchmark/after.json
docker compose -p invoiceflow-benchmark down
```

For the varied run, stop the first project to free the API port, then run:

```powershell
docker compose -p invoiceflow-varied up --build -d --wait api
docker run --rm -v "${PWD}/qa-results:/qa" invoiceflow-varied-api python tools/generate_fixtures.py /qa/varied-fixtures --varied
docker run --rm --network invoiceflow-varied_default -v "${PWD}/qa-results:/qa" invoiceflow-varied-api python tools/benchmark.py --api http://api:8000 --fixtures /qa/varied-fixtures --output /qa/varied-benchmark --shuffled
docker compose -p invoiceflow-varied down
```

The benchmark itself also runs the snapshot checker inside the container.

## Independent final audit

Two new 30-file batches used independently generated documents and answer keys, with separate SQLite volumes. The first was dragged into the English workspace, reviewed in Chromium, and downloaded through the export menu. The second used different amounts, label punctuation, filenames, and upload order. Both included a raster PDF with an embedded footer and an Arabic-Indic amount scan. Scoring used the actual API records before review.

| Batch | PDF text | OCR | Exact documents | Batch elapsed | Worker time |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh browser batch | 154/154 | 32/35 | 26/27 | 7.49 s | 6.67 s |
| Fresh renamed and shuffled batch | 154/154 | 32/35 | 26/27 | 8.44 s | 7.23 s |
| Bundled demo rerun | 154/154 | 32/35 | 26/27 | 7.65 s | 7.18 s |

Both fresh batches matched 27/27 supplier names, identifiers, dates and currencies, and 26/27 subtotals, VAT amounts and totals. One Arabic-Indic scan in each batch needed three amount corrections. The varied run initially missed a further VAT amount because the OCR engine interpreted its Arabic label as Latin text. A bounded Arabic-only pass on the visible label restored that field. The recorded raw OCR and original values remained available after corrections.

Both fresh batches started with 20 Approved, seven Review, two Duplicate and one Failed. Only the five scans transitioned to Approved. Each generated XLSX and CSV matched all 25 approved SQLite rows. The inspection checked Arabic text, two different suppliers sharing `0007`, numeric XLSX amounts, and literal formula-like supplier text. The fresh browser totals were SAR 6,444.70 and AED 4,545.36. The varied totals were SAR 9,549.70 and AED 7,493.76. The bundled demo totals stayed SAR 4,802.72 and AED 4,047.72.

The audit also reproduced and fixed skipped OCR on PDFs with embedded footers, edits that displaced an approved duplicate owner, invalid characters that broke XLSX generation, document ID reuse after demo reset, and lost keyboard focus when closing the upload dialog. Legacy approved rows with unsupported spreadsheet characters return to Review on startup. A forced worker stop during OCR recovered all five queued scans under their original IDs. Upgrading the running demo preserved all 30 document IDs and its 25 approved rows.

Verification passed 16 backend tests, three Playwright tests, TypeScript, lint, production build, fresh Compose startup, and the snapshot checker for all three batches. Chromium was exercised in English and Arabic at 375 and 1440 pixels. The workspace holds the fresh fixture generator, independent answer keys, before and after snapshots, downloaded spreadsheets, inspection reports and screenshots under `qa-results/final-audit/`. The demo scope remains two single-page layouts and SAR/AED. Accuracy here measures the synthetic sample.
