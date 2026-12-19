# InvoiceFlow automation

Self-hosted n8n connects a synthetic invoice inbox to the InvoiceFlow worker, a bilingual review queue, and scheduled Excel reporting. Use the editor to see each business step and Mailpit to inspect the messages it delivers.

The setup demonstrates how a bookkeeping team can collect supplier files, route OCR and financial exceptions to a reviewer, and send a period-end workbook. InvoiceFlow maintains document state, approval rules, reporting metrics and spreadsheet values. n8n controls when those steps run and when mail is sent.

![Published email intake workflow with its attachment and processing branches](screenshots/01-email-invoice-processing.png)

[Review workflow](screenshots/02-human-review.png) · [Financial reporting workflow](screenshots/03-financial-reporting.png) · [Successful execution](screenshots/04-successful-execution.png) · [Automation activity](screenshots/11-automation-activity.png)

## Architecture

```mermaid
flowchart LR
  Supplier[Synthetic supplier] -->|SMTP| Mailpit[(Mailpit inbox)]
  Mailpit -->|REST search and MIME parts| Ingest[n8n email intake]
  Ingest -->|Scoped REST credentials| API[InvoiceFlow FastAPI]
  Review[n8n review notifications] <-->|Review eligibility and delivery receipts| API
  Report[n8n financial reporting] <-->|Period metrics and approved XLSX| API
  API <--> DB[(InvoiceFlow SQLite and private files)]
  API --> Worker[PyMuPDF and Tesseract worker]
  Worker --> DB
  Review -->|HTML via REST| Mailpit
  Report -->|HTML and XLSX via REST| Mailpit
  Reviewer[Bookkeeper] -->|Review link and manual approval| Web[InvoiceFlow Next.js]
  Web --> API
  n8n[(n8n SQLite and encrypted credentials)] --- Ingest
  n8n --- Review
  n8n --- Report
```

| Workflow | Default schedule | Result |
| --- | --- | --- |
| [Automated Email Invoice Processing](workflows/email-invoice-processing.json) | Every 5 minutes | One durable intake record per attachment, with actual processing results |
| [Invoice Validation and Human Review Automation](workflows/invoice-validation-and-review.json) | Every 15 minutes | Initial notice, one eligible reminder, and separate technical failure alerts |
| [Automated Financial Reporting and Excel Delivery](workflows/financial-reporting-and-excel.json) | Daily at 08:00 | HTML management summary and an XLSX of current, unique approvals in the period |

The checked-in workflows target [n8n Community Edition 2.49.9](https://github.com/n8n-io/n8n/releases/tag/n8n%402.49.9) and the [Mailpit 1.30.7 release](https://github.com/axllent/mailpit/releases/tag/v1.30.7). The setup uses the [n8n server CLI](https://docs.n8n.io/hosting/cli-commands/), and the mailbox nodes use [Mailpit's v1 REST API](https://mailpit.axllent.org/docs/api-v1/) and [search filters](https://mailpit.axllent.org/docs/usage/search-filters/). Mailpit 1.30.7 serves its API contract at `/api/v1/swagger.json`.

## Start locally

Install Docker Compose and Python 3.11 or later. Run the following from the repository root. On Windows, use `py` in place of `python`.

```sh
python n8n/scripts/local.py init
docker compose --profile automation up --build -d --wait
```

Open the editor once and create an owner using n8n's setup form. Use a local demo email address and save its password. Then provision the three scoped HTTP Header Auth credentials, import the workflows, and publish them.

```sh
python n8n/scripts/local.py install
```

The supported setup commands are also available individually as `provision`, `import`, and `publish`. Run them in that order. Workflow and credential IDs are stable. Reinstalling an unchanged bundle reuses the same IDs and published definitions. Updates to a bundled workflow replace its draft, so keep local experiments in a separate workflow. Changed schedules take effect after publication and n8n reloads its schedule index. [n8n publication command](https://docs.n8n.io/hosting/cli-commands/#publish-or-unpublish-a-workflow)

| Service | Default host URL | Container address |
| --- | --- | --- |
| Review workspace | [127.0.0.1:3000/en](http://127.0.0.1:3000/en) | `web:3000` |
| Automation activity | [127.0.0.1:3000/en/automations](http://127.0.0.1:3000/en/automations) | `web:3000` |
| InvoiceFlow API | [127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) | `api:8000` |
| n8n editor | [127.0.0.1:5679](http://127.0.0.1:5679) | `n8n:5678` |
| Mailpit inbox | [127.0.0.1:8026](http://127.0.0.1:8026) | `mailpit:8025` |
| Mailpit SMTP | `127.0.0.1:1026` | `mailpit:1025` |

If LeadFlow or another stack uses any host port, edit the corresponding value in the generated `.env` file before startup. For example, set `WEB_PORT=18760`, `API_PORT=18761`, and `N8N_PORT=18762`. The service DNS names and internal ports stay the same. If Docker has exhausted all address pools, supply a local Compose override specifying an unused default network subnet with `networks.default.ipam.config`. Keep that machine-specific file out of Git and pass it to both Compose and `local.py --compose-file`.

Run `docker compose up --build -d --wait` to start the application without the automation profile. The three persistent volumes hold InvoiceFlow, n8n, and Mailpit data separately. `docker compose --profile automation down` stops the project and preserves all three. Keep the initialized `.env` private and preserve `N8N_ENCRYPTION_KEY` with the n8n volume. Rotating that value alone would make the existing credential store unusable. [n8n encryption key documentation](https://docs.n8n.io/hosting/configuration/configuration-examples/encryption-key/)

### Configuration

| Setting | Default | Purpose |
| --- | --- | --- |
| `INVOICEFLOW_INBOX` | `invoices@example.test` | Exact destination for intake |
| `INVOICEFLOW_REVIEWER` | `reviewer@example.test` | Reviewer and technical-alert recipient |
| `INVOICEFLOW_REPORT_RECIPIENTS` | `management@example.test` | Comma-separated report recipients, up to 10 |
| `INVOICEFLOW_PUBLIC_URL` | Browser loopback URL at `WEB_PORT` | Destination for review links |
| `INVOICEFLOW_MAIL_LOCALE` | `en` | Use `ar` for Arabic RTL messages |
| `INVOICEFLOW_REMINDER_MINUTES` | `1440` | Delay after the initial receipt; set `0` in isolated QA for a deterministic reminder |
| `INVOICEFLOW_POLL_MINUTES` | `5` | Intake interval |
| `INVOICEFLOW_REVIEW_POLL_MINUTES` | `15` | Review interval |
| `INVOICEFLOW_REPORT_CRON` | `0 8 * * *` | Schedule read when importing the report workflow |
| `INVOICEFLOW_REPORT_TIMEZONE` | `Asia/Damascus` | Report schedule timezone and local calendar boundaries |

Restart or recreate the API after changing its configuration. Re-run `install` after changing workflow settings. Each integration credential grants only its own workflow endpoints. The n8n editor has its own owner login and persists its encrypted credentials in a separate volume. The InvoiceFlow activity page displays configuration, n8n readiness, actual completed execution summaries, and recent delivery and intake records.

## Demo

From the repository root:

```sh
python n8n/scripts/local.py send-demo --replay
python n8n/scripts/local.py run ingest
python n8n/scripts/local.py run review
python n8n/scripts/local.py run report
```

The sender uses SMTP over the Compose network and reads the configured demo recipient. To send from the host, use `python n8n/examples/send_demo.py` with `--port` and `--to` for custom settings. The sample uses the project's synthetic invoice ZIP. It sends English and Arabic text PDFs, Arabic PNG and English JPEG scans, a mismatch, a corrupt PDF, an unsupported text file, a duplicate under a new envelope, and an empty email. `--replay` sends the first email twice with the exact same Message-ID. Watch the real records in InvoiceFlow and open outgoing messages in Mailpit.

| Workflow | Example input | Where to inspect output |
| --- | --- | --- |
| Email intake | A message to `invoices@example.test` with [English](examples/english-invoice.pdf) and [Arabic](examples/arabic-invoice.pdf) PDFs plus an unsupported attachment | [Mailpit inbound message](screenshots/05-incoming-invoice-mail.png), the attachment outcomes in Automations, and the InvoiceFlow record |
| Human review | The [Arabic scan](examples/arabic-ocr-scan.png) in Review needs a bookkeeper to confirm its fields | [Review email](screenshots/07-human-review-notification.png) and the invoice link in that email |
| Reporting | The selected local approval range and `management@example.test` | [Management email](screenshots/08-financial-management-email.png), [Excel attachment](screenshots/15-mailpit-excel-attachment.png), and a [preview of the workbook](screenshots/16-excel-workbook.png). [Download the synthetic XLSX](examples/management-report.xlsx) |

Open **Optional manual report dates** in the financial workflow to include today's approvals. Set `start` to today and `end` to tomorrow in the reporting timezone, then execute from the manual trigger. The end date is exclusive. A new `regeneration` label explicitly requests another copy for the same dates. Reusing the label retries that same delivery. Scheduled executions ignore those manual parameters.

[90-second recording](../docs/automation-walkthrough.webm) · [Workflow walkthrough](docs/WALKTHROUGH.md) · [Metric definitions and recovery](docs/OPERATIONS.md) · [Verification](docs/VERIFICATION.md) · [Independent audit](docs/AUDIT.md)

### Troubleshooting

- **An inbox run finds no work.** Check the configured recipient, the Mailpit message's To field, and the attachment outcome in Automations. The helper sends by SMTP inside Compose, which also works when Docker Desktop's published SMTP port connects without returning a banner.
- **Credential mapping or node execution fails.** Check that the local owner exists, run `install`, and check the n8n run history. The integration uses separate API keys for intake, review, and reporting.
- **A delivery is uncertain.** Check the receipt for the deterministic Message-ID before retrying. The [recovery procedure](docs/OPERATIONS.md#idempotency-and-recovery) explains the 90-second deadline and manual confirmation for a known failed send.
- **A daily workbook has no rows.** Verify the current approval timestamps and local date range. An empty approved period delivers a headings-only workbook. The report's received and approved cohorts are independent.

Mailpit retains 1,000 messages in the local profile. Review runs are bounded to 2,000 candidate rows. Each supported attachment stays subject to the 5 MB document limit. See [integration test commands](docs/VERIFICATION.md#reproduce) for scheduled, restart, and delivery-failure checks.

### Import and export

Use the setup script for the checked-in definitions. When importing through the editor, map every InvoiceFlow HTTP Request node in a workflow to that workflow's own Header Auth credential. The header is `X-InvoiceFlow-Key`. Mailpit HTTP nodes need no credential in the local profile. Keep the public JSON free of any environment-specific credential IDs or execution data.

```sh
python n8n/scripts/local.py export qa-results/sanitized-workflows
```

The exporter strips credential bindings, restores portable schedule and manual date settings, and checks the result against the checked-in workflow. Update the reviewed source definition and regenerate the JSON when changing a workflow. `python n8n/scripts/build_workflows.py` reproduces the checked-in artifacts.

## Isolated demo reset

Start and provision a dedicated project named `invoiceflow-n8n-demo`, using a separate env file and free ports.

```sh
python n8n/scripts/local.py --env-file .env.automation-demo init
docker compose --env-file .env.automation-demo -p invoiceflow-n8n-demo --profile automation up -d --wait
python n8n/scripts/local.py --env-file .env.automation-demo --project invoiceflow-n8n-demo install
```

Create its owner before running `install`. Reset that project's three demo volumes explicitly:

```sh
python n8n/scripts/local.py --env-file .env.automation-demo --project invoiceflow-n8n-demo reset-demo --confirm
```

This removes that project's demo mailbox, n8n owner and credentials, and demo invoices. The reset command rejects other project names. Use `docker compose down` to preserve your demo. The workspace's **Reset demo** action applies to the bundled browser sample, so it leaves email-ingested batches alone.

## Adapting the mail provider

For a private deployment, replace the polling and MIME-download portion with n8n's [Email Trigger (IMAP)](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.emailimap/). Configure a dedicated inbox, TLS, a provider-approved credential, attachment download, and an acknowledgment policy. Map a durable provider message identity and MIME attachment order to the intake ledger. Continue using the same scoped InvoiceFlow upload and status endpoints. Replace the Mailpit delivery and receipt steps with a transport that can trace a deterministic message ID. Keep the technical sender outside the intake route and test provider-specific timeout and acknowledgment behavior before accepting real data.
