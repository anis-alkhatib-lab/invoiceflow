# Independent integration audit

The audit started from the public GitHub checkout and used dedicated Docker projects with disposable databases, a fresh n8n owner, and locally mapped credentials. The review used real n8n executions, Mailpit messages, and InvoiceFlow records. The test attachments were generated independently of the bundled demo with the documented English and Arabic layouts.

## Defects corrected

- Different attachments could share an RFC Message-ID and MIME position. The published workflow left two invoices unprocessed in a deliberately colliding mailbox. The intake ledger now distinguishes changed filename, size, or SHA-256, accepts exact replays under the existing key, and verifies the advertised SHA-256 before uploading. The SQLite schema change is additive, and existing document digests let older ledgers identify exact replays. [Mailpit attachment API schema](https://raw.githubusercontent.com/axllent/mailpit/v1.30.7/server/ui/api/v1/swagger.json)
- Repeating a receipt check without finding a message moved the earliest retry time. The 90-second wait now uses the original send claim. A receipt can still resolve an uncertain delivery, and release for a new attempt still requires an explicit operator recovery action.
- The intake canvas had overlapping labels at fit-to-screen zoom, and Arabic delivery rows could display the number sign in the wrong order. The canvas uses shorter labels and wider vertical spacing, and the delivery reference is isolated as left-to-right text.
- Workflow generation and export depended on the host's line endings. Both commands now emit LF, and Git checks out the public workflow JSON with LF so a Windows regeneration stays byte-for-byte identical.

Targeted backend regressions reproduced both failures against the original image and passed against the fixed image. The repaired n8n workflow recovered both previously missing invoices from the same retained mailbox.

## Intake, review, and workbook reconciliation

The independent mailbox included English and Arabic text PDFs, a scan, mixed attachment types, a same-byte copy under a different filename, a separately rendered copy of the same invoice, an oversized file, a corrupt PDF, an empty message, and an automation-sender loop candidate. Eleven documents settled at five Approved, three Review, two Duplicate, and one Failed. Unsupported and oversized attachments and the empty message kept separate skip outcomes. Repeated deliveries and overlapping workflow runs kept the same eleven document IDs. Automation-sender mail stayed out of intake.

Eleven English review messages comprised five initial notices, five reminders under the audit's zero-delay setting, and one technical failure notice. The review tests verified that unresolved validation errors prevent approval and unconfirmed OCR stays in Review. A reopened episode encountered a real Mailpit outage. Two uncertain executions left the deadline unchanged, and the confirmed retry produced one Arabic initial notice and one reminder. Reapproval invalidated the stale claim and stopped reminders. Mailpit review links were opened in both locales at 1,440 px and 375 px.

An intentionally delayed scan kept scheduled and manual intake runs active at the same time. Both recorded a processing timeout for the same queued document. With the API stopped, intake reported a failure in n8n history. After restart the worker recovered the pending scan under its original document ID and retained the OCR review requirement. A later poll across multiple Mailpit pages counted all 102 empty messages and preserved the 12 processed document IDs. With a temporary page size of two, the review workflow reached all seven test candidates.

The March 17, 2026 accounting-period test placed approval and receipt timestamps on and around both local date boundaries. A read-only SQLite query used Decimal arithmetic to compute the expected dashboard figures and approved rows. The delivered English and Arabic HTML tables and downloaded XLSX files matched those results. The received cohort contained nine records with a 44.4% current approval rate. Four approvals qualified for each workbook. The three supplier totals matched, and the two currencies remained separate.

| Currency | Workbook rows | Total | Tax |
| --- | ---: | ---: | ---: |
| AED | 2 | 797.48 | 37.98 |
| SAR | 2 | 379.91 | 49.55 |

The workbook kept `0042` and Arabic supplier text in text cells, financial values in numeric cells, and the literal supplier `=1+2` as text. The empty period delivered a headings-only workbook. Repeated report executions reused the recorded delivery.

## OCR regression

The pre-integration final image and the audited image had identical extraction, validation, and export module hashes. Each freshly run standard benchmark matched 154 of 154 embedded-text fields and 32 of 35 OCR fields before correction. Both passed the 30-record snapshot checker, including the five manual OCR approvals, and exported 25 approved rows totaling SAR 4,802.72 and AED 4,047.72. Batch times were 7.86 seconds on the comparison image and 9.12 seconds on the audited image. A separately generated varied and shuffled run matched the same field scores and exported SAR 4,025.32 and AED 3,392.52. The known three amount mismatches on the Arabic-digit scan remain in review until verified.

## Local boundaries

InvoiceFlow, n8n, and the Mailpit administration UI bind to loopback. SMTP on the Compose network passed. A host-side SMTP connection reached the port on the audit machine but timed out waiting for the banner. Use the documented Compose-based sender on that machine. The test host's Docker VM also needed its concurrent audit stacks serialized after an out-of-memory exit during one fresh n8n startup. The independent Compose projects used separate volumes and unused ports, with the original portfolio data preserved.

The repository uses a committed social-preview PNG. GitHub currently serves its generated preview. Applying the custom image requires the authenticated repository settings page.
