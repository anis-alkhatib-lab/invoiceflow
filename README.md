# InvoiceFlow

InvoiceFlow is a local Arabic and English invoice processing app for GCC bookkeeping teams. Upload invoices in the browser or receive them by email, review extracted fields against the source, and deliver approved records in Excel.

## n8n automation

The optional automation profile turns a supplier email into a tracked invoice review and reporting workflow.

- **Email invoice intake** retrieves PDF, PNG and JPEG attachments from Mailpit and submits them to InvoiceFlow. Repeated deliveries reuse the same intake records.
- **Human review** sends bilingual notifications for validation issues, OCR review and duplicates. Reviewers can open the exact invoice from the email.
- **Financial reporting** sends a daily management summary and an XLSX of approved unique invoices. SAR and AED have separate totals.

![Published email invoice intake workflow in the n8n editor](n8n/screenshots/01-email-invoice-processing.png)

[Human review workflow](n8n/screenshots/02-human-review.png) · [Financial reporting workflow](n8n/screenshots/03-financial-reporting.png) · [Automation setup and operations](n8n/README.md) · [90-second automation walkthrough](n8n/docs/WALKTHROUGH.md)

```sh
python n8n/scripts/local.py init
docker compose --profile automation up --build -d --wait
```

Create the local owner in the [n8n editor](http://127.0.0.1:5679), then run `python n8n/scripts/local.py install` and `python n8n/scripts/local.py send-demo --replay`. Open the [Mailpit inbox](http://127.0.0.1:8026) or the [InvoiceFlow Automations page](http://127.0.0.1:3000/en/automations). On Windows, use `py` in place of `python`. Set alternate host ports in `.env` when needed.

### Stack

Next.js, TypeScript, next-intl, Tailwind and shadcn/ui power the review workspace. FastAPI, SQLAlchemy and SQLite own invoice state. PyMuPDF and Tesseract extract embedded and scanned documents on a CPU. OpenPyXL writes numeric Excel amounts and text identifiers. n8n Community Edition orchestrates the workflows, and Mailpit captures local SMTP and report delivery.

```mermaid
flowchart LR
  Inbox[(Mailpit inbox)] -->|Invoice attachments| N8N[n8n Community Edition]
  N8N -->|Scoped REST calls| API[InvoiceFlow FastAPI]
  Web[Bilingual Next.js workspace] --> API
  API <--> DB[(InvoiceFlow SQLite and private documents)]
  API --> Worker[Local PyMuPDF and Tesseract worker]
  Worker --> DB
  API -->|Review state and approved workbook| N8N
  N8N -->|Review alerts and Excel reports| Inbox
```

## Start

Install Docker with Compose and run from this directory.

```sh
docker compose up --build -d --wait
```

Open [the review workspace](http://127.0.0.1:3000). The [API health endpoint](http://127.0.0.1:8000/health) returns `{"ok":true}`. Both ports bind to localhost. Compose installs Tesseract with Arabic and English data, plus local fonts. The first build downloads dependencies. Document processing then runs locally on a CPU.

If the default ports are in use, create a local `.env` file with free ports.

```dotenv
WEB_PORT=18760
API_PORT=18761
```

The named `invoiceflow-data` volume holds the SQLite database, document originals, and rendered previews. `docker compose down` stops the services and preserves the volume. The worker resumes Pending records after restart.

| Variable | Default | Purpose |
| --- | --- | --- |
| `WEB_PORT` | `3000` | Host port for the workspace |
| `API_PORT` | `8000` | Host port for FastAPI |
| `INVOICEFLOW_API` | `http://api:8000` in Compose | Internal API origin used by the web server |
| `INVOICEFLOW_DATA` | `/data` in Compose | API storage directory |
| `INVOICEFLOW_DEMO` | `/workspace/fixtures/demo.zip` in Compose | Path to the bundled synthetic batch |

## Demo

1. Select **Load demo batch**, or extract the [30-file sample ZIP](fixtures/demo.zip) and upload the individual files to a fresh workspace. See the [fixture answer key](fixtures/answer-key.json).
2. Wait for 20 Approved, seven Needs review, two Duplicate, and one Failed. Select either mismatch to see the approval block.
3. Review scans 21–25. The source for `INV-0022` prints **474.25**, **23.71**, and **497.96** for subtotal, VAT, and total. Enter those values, save, and approve. The four other scans can be confirmed as extracted.
4. Export XLSX or CSV. Each has 25 data rows. The approved totals are **SAR 4,802.72** and **AED 4,047.72**.
5. For a separate arithmetic demonstration, upload [correction.pdf](fixtures/correction.pdf). Change 115.02 to 115.00, save, and open **Correction history**. This keeps the original demo counts available.

Use **Reset demo** to delete the seeded batch, its originals, and its corrections. Manually uploaded batches, including uploads of the sample ZIP contents, stay in the workspace. Run the demo in a separate Compose project if you want to test manual uploads from a blank volume. Duplicate checks apply across batches in the same workspace.

```sh
curl -X POST http://127.0.0.1:8000/api/demo
curl -X DELETE http://127.0.0.1:8000/api/demo
```

[Layouts and scope](docs/LAYOUTS.md) · [Benchmark](docs/BENCHMARKS.md) · [90-second walkthrough](docs/WALKTHROUGH.md)

## Checks

Run the backend tests and inspect the OCR languages in the container.

```sh
docker compose run --rm --no-deps api python -m pytest -q
docker compose run --rm --no-deps api tesseract --list-langs
```

Run the frontend checks from `frontend/` with Node.js 24 and npm.

```sh
npm ci
npm run build
npm run typecheck
npm run lint
npx playwright install chromium
```

Playwright requires an empty, isolated Compose project because it checks the first-run state and uploads the complete sample batch. For example, from the repository root in PowerShell, using free ports:

```powershell
$env:WEB_PORT = '18764'
$env:API_PORT = '18765'
docker compose -p invoiceflow-browser-check up --build -d --wait
Expand-Archive -LiteralPath fixtures/demo.zip -DestinationPath qa-results/demo-files -Force
$env:INVOICEFLOW_WEB = 'http://127.0.0.1:18764'
npm.cmd --prefix frontend run test:e2e
docker compose -p invoiceflow-browser-check down
```

Choose a fresh project name for each browser run. Screenshots are saved to `qa-results/screenshots/`. View the handoff captures for [English desktop](docs/screenshots/review-en.png), [Arabic desktop](docs/screenshots/review-ar.png), [English mobile](docs/screenshots/mobile-en.png), and [Arabic mobile](docs/screenshots/mobile-ar.png).

## Export behavior and limits

- XLSX stores identifiers and names as text and amounts as numbers. CSV preserves identifiers as written. When opening CSV in spreadsheet software, import the invoice number column as text to preserve leading zeroes. Formula-like text is escaped in CSV and stored as text cells in XLSX.
- The demo covers two single-page layouts, SAR and AED, and one tax amount. Unknown layouts go to manual review. Arabic-Indic amounts on scans can require correction. See the benchmark for the measured case.
- The application has a single local workspace and worker. Use synthetic data for this portfolio demo.
