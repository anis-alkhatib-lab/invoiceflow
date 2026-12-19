# InvoiceFlow architecture

```mermaid
flowchart TB
    subgraph LocalApp[InvoiceFlow services]
        Web[Next.js review workspace] -->|API proxy| API[FastAPI]
        API --> SQL[(SQLite invoice state)]
        API --> Store[(Private original and preview files)]
        API --> Jobs[Single durable worker]
        Jobs --> Text[PDF preview and embedded text]
        Text -->|Scan or image| OCR[Tesseract Arabic and English]
        Text --> Rules[Parsing and Decimal validation]
        OCR --> Rules
        Rules --> SQL
        SQL --> Exports[Approved XLSX or CSV]
    end
    subgraph Automation[Optional automation profile]
        Mailpit[(Mailpit SMTP and HTTP API)] -->|Fetch messages and MIME parts| N8N[n8n]
        N8N -->|Send HTML and attachments| Mailpit
        N8N <--> N8NStore[(Workflow and credential storage)]
    end
    N8N <-->|Scope-specific HTTP authentication| API
```

## Application responsibilities

The Next.js App Router provides English and Arabic views with right-to-left layout for Arabic. It proxies HTTP calls to FastAPI on the Compose network, displays the worker state, and submits versioned corrections. The source preview and editable fields share a desktop workspace. A mobile reviewer can switch between those views.

FastAPI validates request sizes and file types. A batch groups documents, and the database keeps the file digest, extracted and normalized values, correction history, job status, and approval timestamp. Files live under generated names in a private named volume, outside the frontend's public directory. SQLite and the file volume persist across service restarts. A single worker resumes unfinished jobs and contains processing failures to the affected records.

PyMuPDF renders PDF previews and reads embedded characters with their coordinates. The worker renders and checks page dimensions before using local Tesseract for scans and images. It groups tokens spatially and maps visible labels to fields, preserving invoice identifiers as strings. Embedded-text and OCR output use the same normalization and financial rules. The production extraction path has no dependency on the benchmark answer key.

Financial amounts use `Decimal`. The application checks required fields, supported currencies, dates, and the total arithmetic. The duplicate owner is tracked across the workspace by file hash and normalized supplier/identifier pair. Human corrections retain originals and rerun the rules. OCR requires an explicit approval action.

## Orchestration and state

- **Intake.** Local SMTP enters Mailpit. n8n queries the Mailpit REST API and filters for the dedicated inbox. The API registers message and attachment identity, validates file metadata, and creates a durable upload job. Polling follows the stored job status. Attachment-specific outcomes keep a bad file from blocking other files in the same email.
- **Review.** n8n asks the API for eligible records and claims a delivery. InvoiceFlow rechecks the status at claim time. A review episode permits one initial notice and one eligible reminder. Failed processing can generate a separate technical alert.
- **Reports.** n8n schedules requests and sends the returned HTML and XLSX. The API derives report metrics and workbook rows from a shared SQLite snapshot. Received records use their batch arrival date, approved figures use the current approval timestamp, and the outstanding review count reflects the current workspace. Monetary amounts stay grouped by currency.
- **Recovery.** API timeouts and bounded status polls record operational failures. The same upload identity can be polled again. A delivery claim and exact Message-ID receipt check protect uncertain mail outcomes. A confirmed retry can release an expired claim. n8n persists published workflows and encrypted credentials in a volume separate from InvoiceFlow and Mailpit.

The public workflow JSON contains Docker service URLs and authentication configuration placeholders. Setup maps live scoped credentials. Host-facing services bind to loopback. [Metric definitions, retry timing, and recovery commands](../n8n/docs/OPERATIONS.md)
