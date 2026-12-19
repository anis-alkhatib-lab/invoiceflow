# InvoiceFlow case study

InvoiceFlow is an independent portfolio demonstration for GCC bookkeeping workflows. Accounting firms, finance teams, and e-commerce merchants can use the demo to evaluate how a local system handles Arabic and English invoices from receipt through review and Excel delivery.

## The bookkeeping problem

Supplier invoices arrive as separate attachments and scans. A bookkeeper has to collect them, transcribe identifiers and amounts, check VAT arithmetic, match repeated submissions, and assemble approved records for reporting. When a figure is unclear, the person reviewing it needs the source and a record of what changed.

| Manual workflow | InvoiceFlow demonstration |
| --- | --- |
| Download, sort, and track attachments from email | n8n polls a dedicated Mailpit inbox. InvoiceFlow records each attachment and exposes its processing result. |
| Read and transcribe Arabic and English invoices | The worker extracts usable embedded text or runs Arabic and English OCR, then normalizes seven fields. |
| Check totals and identify duplicates before posting | Decimal validation checks subtotal plus VAT. A file hash detects identical files and a normalized supplier and invoice number detects logical duplicates. |
| Ask a reviewer to verify an unclear value | The reviewer receives a direct link and compares the original with editable fields. The original, corrections, and approval state remain available. |
| Compile approved figures and email a workbook | A scheduled workflow obtains a dated report and workbook from the API, then sends them through Mailpit with a recorded receipt. |

## Engineering decisions

The API owns the business rules. Browser uploads and authorized n8n requests use the same local worker and storage. PDF text takes priority where it is usable, and OCR runs on local previews. The two supported layouts use visible labels and positions. The parser normalizes the observed values and surfaces missing or uncertain fields for review.

Qualified text invoices can pass validation and move to Approved automatically. Scanned invoices require explicit confirmation. A total outside the 0.01 tolerance blocks approval while the discrepancy is open. Editing a record reruns validation and duplicate checks. The review workspace keeps the source visible alongside the revised fields.

A hash and the supplier/identifier pair serve different duplicate checks. A repeated attachment can reuse its prior processing job, and independently rendered copies can still be marked Duplicate. Automation uses durable delivery claims and exact receipt lookup because an interrupted connection may occur after a message was accepted.

## Verified outcomes

- The 30-file benchmark routed 20 records to Approved and seven to Review, marked two Duplicate, and isolated one corrupt file as Failed. Before corrections, 186 of 189 fields and 26 of 27 readable invoices matched the answer key. [Benchmark methodology](BENCHMARKS.md)
- After the five manual scan approvals, XLSX and CSV each contained 25 approved unique records. The API snapshots and spreadsheet rows reconciled to SAR 4,802.72 and AED 4,047.72 for the standard batch. [Benchmark acceptance checks](BENCHMARKS.md#acceptance)
- Independent automation runs exercised attachment replay, concurrent review claims, service restarts, and a Mailpit outage. English and Arabic reports reconciled against SQLite, with four qualifying workbook rows and separate currency totals in the controlled reporting period. [Independent integration audit](../n8n/docs/AUDIT.md)

## Scope

The demonstration covers two supported layouts, single-page files, and SAR and AED. OCR can misread Arabic-Indic amounts, and the reviewed benchmark includes such a case. Mailpit is a local mailbox and delivery sink. Deploying a real mailbox requires provider-specific authentication, delivery testing, and applicable licensing. All results are from synthetic data.

[System architecture](architecture.md) · [90-second demonstration](demo-script.md) · [Automation setup](../n8n/README.md)
