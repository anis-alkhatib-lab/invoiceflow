# InvoiceFlow

InvoiceFlow turns supplier emails and uploaded invoices into reviewed, exportable records. It reads Arabic and English invoices, flags incorrect totals and duplicates, and gives a bookkeeper the original document beside the extracted fields. Self-hosted n8n sends review notices and delivers approved invoices in an Excel report.

![Python](https://img.shields.io/badge/Python-FastAPI-31577D) ![Next.js and TypeScript](https://img.shields.io/badge/Next.js-TypeScript-235A97) ![n8n](https://img.shields.io/badge/n8n-self--hosted-EA4B71) ![OCR](https://img.shields.io/badge/Tesseract-Arabic%20%2F%20English-4C3B91)

![The InvoiceFlow review workspace shows batch totals, a synthetic source invoice, extracted fields, and a financial validation error](docs/screenshots/invoice-review.png)

[Watch the 90-second automation demo](docs/automation-walkthrough.webm) · [Demo script](docs/demo-script.md) · [Run locally](#run-locally) · [Case study](docs/case-study.md)

An independent, noncommercial portfolio demonstration by **Anis Alkhatib**, under the **ProFlow Tech** portfolio brand. All examples use synthetic business documents.

## From email to reviewed invoice

Invoices reach accounting teams in inconsistent formats. Copying figures from email attachments into a spreadsheet makes it easy to repeat a document, overlook a bad total, or lose track of why a value changed. InvoiceFlow records each source and extraction, checks the figures, and keeps incomplete or uncertain records in a review queue.

```mermaid
flowchart LR
    Email[Email reception] --> Attachments[Attachment processing]
    Upload[Browser upload] --> Attachments
    Attachments --> Extract[Text extraction or OCR]
    Extract --> Check[Financial validation and duplicate checks]
    Check -->|Valid PDF text| Approved[Approval]
    Check -->|OCR or validation issue| Review[Human review]
    Review -->|Confirmed and valid| Approved
    Check -->|Duplicate or unreadable file| Excluded[Excluded from export]
    Approved --> Report[Excel reporting]
```

## n8n automation

The optional automation profile uses Mailpit as a local SMTP inbox and captures outgoing mail. InvoiceFlow owns extraction, validation, approval, and reporting data. n8n handles schedules, API calls, branching, and delivery.

| Workflow | Trigger | Business purpose | Main actions | Output |
| --- | --- | --- | --- | --- |
| [Automated Email Invoice Processing](n8n/workflows/email-invoice-processing.json) | Manual or every 5 minutes | Collect supplier invoices | Find applicable mail, inspect attachments, submit eligible files, and poll InvoiceFlow | Per-attachment outcomes and intake summary |
| [Invoice Validation and Human Review Automation](n8n/workflows/invoice-validation-and-review.json) | Manual or every 15 minutes | Surface work that needs a bookkeeper | Recheck eligibility, send a direct review link, and remind once when due | Bilingual review email or technical failure alert |
| [Automated Financial Reporting and Excel Delivery](n8n/workflows/financial-reporting-and-excel.json) | Manual or daily at 08:00 Damascus time by default | Deliver approved invoices | Use the previous local day or a manual range, claim the delivery, and attach the workbook | HTML report and XLSX with separate SAR and AED totals |

![Published email intake workflow with mailbox, attachment ledger, processing, and summary sections](n8n/screenshots/01-email-invoice-processing.png)

[Review workflow](n8n/screenshots/02-human-review.png) · [Reporting workflow](n8n/screenshots/03-financial-reporting.png) · [Successful execution](n8n/screenshots/04-successful-execution.png) · [Management email](n8n/screenshots/08-financial-management-email.png) · [Automation setup](n8n/README.md)

## Review and export

- Process up to 30 PDF, PNG, or JPEG files in a browser batch. The worker prefers usable embedded text and uses local Tesseract for scans.
- Review supplier, invoice identifier, date, currency, subtotal, VAT, and total alongside the original. InvoiceFlow records original values and corrections. OCR requires explicit approval.
- Validate arithmetic with decimal amounts and flag duplicate files or repeated supplier and invoice identifiers. The queue shows the status of each document and separate approved totals for SAR and AED.
- Export approved, unique records as XLSX or UTF-8 CSV. Excel stores invoice identifiers as text and financial amounts as numeric cells.

| Application views | Automation evidence |
| --- | --- |
| [Completed batch and invoice queue](docs/screenshots/completed-batch.png) · [Upload dialog](docs/screenshots/upload-invoices.png) | [Incoming supplier email](n8n/screenshots/05-incoming-invoice-mail.png) · [Processed scan](n8n/screenshots/06-invoiceflow-processing.png) |
| [Flagged total](docs/screenshots/invoice-review.png) · [Duplicate exclusion](docs/screenshots/duplicate-invoice.png) · [Correction and approval](docs/screenshots/correction-and-approval.png) | [Review notification](n8n/screenshots/07-human-review-notification.png) · [Error execution](n8n/screenshots/09-error-execution.png) |
| [Arabic OCR and RTL](docs/screenshots/arabic-ocr-review.png) · [Arabic mobile review](docs/screenshots/arabic-mobile-review.png) · [Excel and CSV controls](docs/screenshots/approved-exports.png) | [Automation activity](n8n/screenshots/11-automation-activity.png) · [Mailpit attachment](n8n/screenshots/15-mailpit-excel-attachment.png) · [Workbook preview](n8n/screenshots/16-excel-workbook.png) |

## Measured extraction benchmark

The synthetic 30-file benchmark covers two supported layouts. It scores seven fields on 27 unique readable documents before human corrections. One run used the bundled files and another changed amounts and punctuation and renamed and shuffled the inputs.

| Before correction | Field matches | Entire invoices matched |
| --- | ---: | ---: |
| Embedded PDF text | 154/154 (100%) | 22/22 |
| Scanned documents | 32/35 (91.4%) | 4/5 |
| All readable unique invoices | 186/189 (98.4%) | 26/27 |

Both runs initially produced 20 Approved, seven Review, two Duplicate, and one Failed. A single Arabic-digit scan needed three amount corrections. The bundled batch took **4.87 seconds** and the renamed, varied batch **5.47 seconds** on Docker Desktop with an AMD Ryzen 7 5800H. These measurements describe the tested layouts and dataset. [Method, timings, and reproduction commands](docs/BENCHMARKS.md)

## System architecture

```mermaid
flowchart LR
    Reviewer[Bookkeeper browser] --> Web[Next.js bilingual workspace]
    Web -->|Internal HTTP| API[FastAPI]
    API <--> DB[(InvoiceFlow SQLite)]
    API --> Files[(Private originals and previews)]
    API -->|Durable document jobs| Worker[Python worker]
    Worker --> Parser[PyMuPDF and Tesseract]
    Worker -->|Validated fields and state| DB
    Sender[Synthetic supplier] -->|SMTP| Mailpit[(Mailpit inbox)]
    Mailpit -->|REST search and attachments| N8N[n8n Community Edition]
    N8N <-->|Scoped API calls| API
    N8N -->|HTML notices and XLSX| Mailpit
    N8N <--> WorkflowDB[(Separate n8n storage)]
    API -->|Approved records| XLSX[OpenPyXL and CSV export]
```

**Stack.** Next.js, TypeScript, React, next-intl, and Tailwind for review. Python, FastAPI, SQLAlchemy, SQLite, PyMuPDF, Tesseract, and OpenPyXL for extraction and exports. Docker Compose runs the core and the optional n8n and Mailpit services. See [architecture and recovery](docs/architecture.md) and [third-party licensing](docs/third-party.md).

## Run locally

Install Docker with Compose. For the automation helper and fixture tooling, install Python 3.11 or later. On Windows, use `py` in place of `python`.

**Core workspace**

```sh
docker compose up --build -d --wait
```

Open the [review workspace](http://127.0.0.1:3000/en) and [API health endpoint](http://127.0.0.1:8000/health). Set `WEB_PORT` and `API_PORT` in a local `.env` if those ports are in use.

**With email automation**

```sh
python n8n/scripts/local.py init
docker compose --profile automation up --build -d --wait
```

Create a local owner in the [n8n editor](http://127.0.0.1:5679), then run:

```sh
python n8n/scripts/local.py install
python n8n/scripts/local.py send-demo --replay
python n8n/scripts/local.py run ingest
python n8n/scripts/local.py run review
python n8n/scripts/local.py run report
```

Open [Mailpit](http://127.0.0.1:8026) and [Automations](http://127.0.0.1:3000/en/automations). For today's approved invoices, set the report's manual start to today and end to tomorrow in the reporting timezone. The standard range is the previous local day. [Credential mapping, imports, and publishing](n8n/README.md#import-and-export)

### Synthetic examples

[English text PDF](n8n/examples/english-invoice.pdf) · [Arabic text PDF](n8n/examples/arabic-invoice.pdf) · [Arabic OCR scan](n8n/examples/arabic-ocr-scan.png) · [Generated Excel report](n8n/examples/management-report.xlsx) · [Complete 30-file batch](fixtures/demo.zip) · [Ground truth](fixtures/answer-key.json)

Use **Load demo batch** to try the browser workflow. Review scans 21–25 and confirm the values against the originals. In the bundled case, `INV-0022` needs **474.25**, **23.71**, and **497.96** for subtotal, VAT, and total. After approving the five scans, both spreadsheet exports contain 25 rows. For an independent correction exercise, upload [correction.pdf](fixtures/correction.pdf) and change 115.02 to 115.00.

**Reset demo** removes the seeded browser batch and its review history. Uploads and email batches remain. Use a separate Compose project for fresh storage. `docker compose --profile automation down` stops the services and preserves the volumes.

## Tests and reproducibility

<details>
<summary>Local checks</summary>

```sh
docker compose run --build --rm --no-deps api python -m pytest -q
docker compose run --rm --no-deps api tesseract --list-langs
```

From `frontend/` with Node.js 24:

```sh
npm ci
npm run build
npm run typecheck
npm run lint
npx playwright install chromium
```

The Playwright test uploads the full batch into an empty Compose project. From the repository root in PowerShell, choose free ports:

```powershell
$env:WEB_PORT = '18764'
$env:API_PORT = '18765'
docker compose -p invoiceflow-browser-check up --build -d --wait
Expand-Archive -LiteralPath fixtures/demo.zip -DestinationPath qa-results/demo-files -Force
$env:INVOICEFLOW_WEB = 'http://127.0.0.1:18764'
npm.cmd --prefix frontend run test:e2e
docker compose -p invoiceflow-browser-check down
```

[Full automation integration checks](n8n/docs/VERIFICATION.md) · [Independent finance and recovery audit](n8n/docs/AUDIT.md) · [Benchmark reproduction](docs/BENCHMARKS.md#reproduce)

</details>

## Supported scope

The demo targets two single-page invoice layouts, up to 5 MB per file, SAR and AED, and one tax amount. Unknown layouts go to review. Handwriting, line items, discounts, tax filing, and multi-workspace operation are outside the current scope. Arabic-Indic amounts may need correction. CSV readers should import the invoice number as text to preserve leading zeroes. [Supported layouts](docs/LAYOUTS.md)

## Author and license

**Anis Alkhatib · ProFlow Tech** · [GitHub profile](https://github.com/anis-alkhatib-lab)

InvoiceFlow is available under [GNU AGPLv3](LICENSE). See [third-party licenses](docs/third-party.md) and [publication checks](docs/releasing.md).
