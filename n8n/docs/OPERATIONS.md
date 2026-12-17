# Automation operations

## Workflow paths

```mermaid
flowchart LR
  Poll[Schedule or manual trigger] --> Inbox[Find invoice emails]
  Inbox --> Parts[Inspect MIME attachments]
  Parts --> Ledger[Register each attachment]
  Ledger --> Route{Intake status}
  Route -->|New supported file| Upload[Download and submit]
  Route -->|Pending| PollStatus[Poll stored outcome]
  Route -->|Completed or skipped| Summary[Summarize attachment outcomes]
  Upload --> PollStatus
  PollStatus --> Summary
```

```mermaid
flowchart LR
  Trigger[Schedule or manual trigger] --> Queue[Read unresolved invoices]
  Queue --> Reason[Categorize review or technical failure]
  Reason --> Claim[Recheck record and claim notification]
  Claim -->|New or due| Mail[Deliver localized HTML]
  Claim -->|Uncertain delivery| Receipt[Look up Mailpit receipt]
  Claim -->|Resolved or already sent| Summary[Record execution outcome]
  Mail --> Record[Persist delivery outcome]
  Receipt --> Record
  Record --> Summary
```

```mermaid
flowchart LR
  Trigger[Daily schedule or manual trigger] --> Period[Select local reporting period]
  Period --> Recipients[Read management recipients]
  Recipients --> Snapshot[Claim recipient and read metrics plus XLSX]
  Snapshot -->|New report| Delivery[Deliver HTML and XLSX]
  Snapshot -->|Uncertain delivery| Receipt[Look up Mailpit receipt]
  Snapshot -->|Already delivered| Summary[Record execution outcome]
  Delivery --> Record[Persist delivery outcome]
  Receipt --> Record
  Record --> Summary
```

## Reporting definitions

Each report uses half-open local dates, converted to UTC with its configured IANA timezone. The standard period is the entire previous local calendar day. A manual range can cover 1–31 calendar days. There are three independent groups.

| Group | Definition |
| --- | --- |
| Received invoices | All stored documents whose batch creation timestamp is in the range, regardless of intake channel. Unsupported attachments skipped before document creation stay in the intake ledger. |
| Received cohort by processing state | Current counts of Approved, Review, Duplicate, Failed and Pending among those received documents. Successfully extracted equals Approved + Review + Duplicate. |
| Approval rate | Currently approved members of the received cohort divided by all received members. The rate is unavailable for an empty cohort. |
| Processing duration | Mean worker duration for received records with a measurement, including measured failed attempts. It excludes queue time. |
| Approved in the period | Currently approved records whose most recent transition to Approved was in the range. This set drives the workbook, financial totals, tax totals and supplier breakdown. |
| Current review inventory | Current Review and Duplicate records across the workspace, regardless of receipt date. Technical failures are separate. |

InvoiceFlow uses the stored approval timestamp for period filtering and the original invoice date for the workbook field. An existing approval migrated from an earlier version has an unknown approval timestamp and stays available through ordinary batch export. After a later approval transition it participates in time-based reports. The workbook and report derive their currency-specific values from the same transactional snapshot. Each workbook contains text identifiers and supplier names, numeric amount cells, and approved unique records only. Empty periods produce a header-only XLSX.

## Idempotency and recovery

- **Intake.** The durable key hashes the RFC Message-ID and MIME attachment position. Repeated SMTP delivery and overlapping n8n runs use the same unique InvoiceFlow upload request key. InvoiceFlow checks file hashes and normalized supplier/invoice identity for duplicates across envelopes. A permanent rejection such as unsupported type or size is recorded in the ledger. A failed extraction is recorded on the actual invoice row.
- **Temporary intake failures.** Mailpit and InvoiceFlow requests have timeouts. Partial item failures flow back into the batch summary. Pending worker jobs are checked with increasing delays for up to six reads, then recorded as a processing timeout. The next poll resumes through the ledger. Retry by executing the intake workflow again while the original is still in Mailpit. For a corrected corrupt file, send a new email with a new Message-ID.
- **Review episodes.** A record enters an episode on transition into Review or Duplicate. Pending review notifications are rechecked transactionally at claim time. The review flow sends one initial message and one reminder after the configured delay. Approved records stop qualifying. A technical alert covers Failed records without sending a review reminder. OCR confirmation remains a bookkeeper action.
- **Delivery.** Each notification or report claims a unique durable row before sending. n8n sends a deterministic Message-ID and commits the Mailpit receipt. A connection loss or server-side failure can leave delivery uncertain. Later runs search for that same Message-ID and persist a verified receipt. Definitive rate limiting backs off for 60 and 120 seconds before the final attempt. Permanent payload rejections require identifying and fixing the cause.
- **Manual recovery.** Inspect the claim and Mailpit history in an isolated environment. Run `python n8n/scripts/local.py recover review DELIVERY_ID` or use `report` for that scope. The recovery command checks the exact Mailpit Message-ID. A successful lookup records the existing receipt. With a confirmed failed delivery, `--confirm-retry` releases an expired claim for safe retry. The ledger rejects recovery while the claim is still in flight. Inspect retained Mailpit messages before using the option because expired or deleted messages cannot prove absence.
- **Failure visibility.** Completed polls persist a run summary in InvoiceFlow. Operational failures that make it through the summary also fail the n8n execution. When the API is completely offline, n8n is the source of execution logs until the next successful poll. Invoice-level failures have a separate technical mail path, and these messages use a dedicated sender.
- **Restart.** The InvoiceFlow worker resumes Pending records. n8n stores definitions, publication state and encrypted credentials on its volume. Mailpit retains messages in its own SQLite database.

## Demo limits

Mailpit keeps the latest 1,000 messages in this configuration. Its REST intake searches that retained inbox. Large mailboxes and review queues above 2,000 candidate rows require an operational retention or pagination policy. One message supports up to 100 MIME attachments, and each eligible file retains InvoiceFlow's 5 MB limit and source format checks. Reusing a Message-ID with changed attachments is unsupported. Execution records and demo emails are local and use synthetic data. Report approvals reflect the current valid approval, rather than a historical snapshot of superseded invoice revisions.
