# Verification

The verification uses the shipped synthetic invoices and the real Compose services. Incoming messages go to Mailpit over SMTP. n8n retrieves and processes the messages through the authenticated InvoiceFlow API. Workbook assertions download the real Mailpit attachment, use OpenPyXL, and compare each row and amount with a read-only SQLite query inside the test container.

## Reproduce

1. Initialize a separate environment file and select free host ports. This example uses `invoiceflow-automation-qa` as the Compose project.
2. Start the new project with `docker compose --env-file .env.automation-qa -p invoiceflow-automation-qa --profile automation up --build -d --wait`. Create its own local n8n owner and install the bundled workflows.
3. For editor-based overlapping executions, set `INVOICEFLOW_N8N_OWNER_FILE` to a private JSON file with `email` and `password` for the isolated owner. Set `INVOICEFLOW_N8N_BROWSER_STATE` to a private path such as `qa-results/n8n-qa-browser.json`. The browser script signs into the normal n8n editor and stores the authenticated test session locally.
4. Run the acceptance script. It requires an empty database and Mailpit inbox. It imports a temporary manual report range and restores the portable definition at the end.

```sh
python n8n/scripts/local.py --env-file .env.automation-qa init
python n8n/scripts/local.py --env-file .env.automation-qa --project invoiceflow-automation-qa install
python n8n/tests/e2e.py --env-file .env.automation-qa --project invoiceflow-automation-qa --restart
```

Add `--schedule` to verify two actual runs of a temporary accelerated schedule. Add `--delivery-failure` to stop the isolated Mailpit service, observe an uncertain delivery, and exercise receipt inspection and safe retry. These options take several minutes.

Install the repository's Playwright dependency and Chromium before using the editor-based option. The workflow runner can also use the n8n server CLI. For a default demonstration, choose `en` or `ar` in the test environment and keep the standard reminder delay. Re-run a completed demonstration review with `INVOICEFLOW_REMINDER_MINUTES=0` to generate deterministic reminders for the remaining unresolved cases.

Backend regression, browser regression, and fixture benchmark commands are listed in the [main README](../../README.md#checks) and [fixture benchmark](../../docs/BENCHMARKS.md#reproduce).

## Observations

- The SMTP demonstration created seven InvoiceFlow document records from a six-message mailbox, including a replay. The first run settled at two Approved, three Review, one Duplicate and one Failed. Unsupported attachments and an empty email were recorded in the intake ledger. Repeated polls preserved the seven records.
- Initial review delivered four actionable notices and one technical failure alert. After correction and approval of the mismatched invoice, a zero-delay demonstration delivered three Arabic reminders to the remaining unresolved reviews.
- The approved-period workbook contained three unique rows, including Arabic text and the identifier `0007` as text. The English report matched the independent SQLite export audit with **SAR 252.14** total and **SAR 32.89** tax, plus **AED 781.72** total and **AED 37.22** tax. The previous day's empty workbook contained its column headings and zero data rows.
- The original 30-file benchmark settled at **20 Approved, seven Review, two Duplicate and one Failed**. Its API snapshots passed the acceptance checker after five OCR confirmations. The resulting 25 approved rows totaled **SAR 4,802.72** and **AED 4,047.72**. Exact field matches were **154/154** for text and **32/35** for OCR. The passing run took **13.53 seconds** end to end on Docker Desktop. An earlier concurrent run hit a Tesseract timeout while builds were running.

Evidence captures are in [screenshots](../screenshots/). They use the actual local n8n editor, Mailpit and the application with synthetic data.
