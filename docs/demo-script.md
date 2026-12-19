# 90-second InvoiceFlow demonstration

Use the isolated automation demo from the [setup guide](../n8n/README.md#demo). Open the English workspace, the three n8n canvases, and Mailpit. Set **Optional manual report dates** to today and tomorrow in the reporting timezone, using an unused regeneration label. Prepare a blank inbox with the workflows installed. Have a spreadsheet viewer available for the final attachment.

[Watch the recorded automation run](automation-walkthrough.webm). The recording uses a separate synthetic email with two invoices and one duplicate attachment. Its discrepancy is 115.02 on the source, corrected to 115.00 after checking subtotal and VAT.

| Time | Show | Suggested narration |
| --- | --- | --- |
| 0:00–0:08 | Open the Automations dashboard and show the three configured workflows. | “InvoiceFlow helps a bookkeeper turn an invoice inbox into reviewed records.” |
| 0:08–0:17 | Run `python n8n/scripts/local.py send-demo --replay` and show the English and Arabic attachments in Mailpit. | “The supplier sends a mix of text invoices and scans. The local demo uses synthetic documents.” |
| 0:17–0:29 | Run **Automated Email Invoice Processing** and show the successful n8n execution and attachment outcomes. | “n8n finds the attachments and submits eligible files to InvoiceFlow. The worker reads embedded text or runs OCR.” |
| 0:29–0:38 | Show the processed batch and the duplicate entry with its original record reference. | “A repeated attachment keeps its original job. A duplicate invoice stays out of the workbook.” |
| 0:38–0:50 | Run the review workflow and follow the review link for the flagged total. | “The reviewer sees what needs attention and opens the exact source beside the extracted fields.” |
| 0:50–1:05 | Set the mismatched English invoice total to `569.36`, save, show history, and approve. | “The source says 569.38, but subtotal plus VAT is 569.36. The change is recorded and revalidated before approval.” |
| 1:05–1:19 | Run financial reporting for today's approvals. Open the management email. | “The report combines approved records for the selected period and keeps SAR and AED totals separate.” |
| 1:19–1:30 | Download the attached XLSX and open it. Point out the Arabic supplier name, text invoice identifier, and numeric amounts. | “The workbook contains the approved unique invoices. It preserves the original identifiers and keeps financial values usable in Excel.” |

Workflow runs and mail can be queued before filming to keep the presentation within 90 seconds. Show the real results and use the exact manual reporting range. [Recorded application-only walkthrough](walkthrough.webm) · [Application walkthrough notes](WALKTHROUGH.md)
