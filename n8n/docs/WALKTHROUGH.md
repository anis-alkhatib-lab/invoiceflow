# 90-second InvoiceFlow automation demo

Use an isolated project with today's local reporting range configured on the manual node. Have Mailpit, the review workspace, and the three n8n canvases open.

| Time | Show | Say |
| --- | --- | --- |
| 0–12s | Open the synthetic supplier's email in Mailpit. Show the English and Arabic attachments. | “A supplier sends invoices by email. This demo uses a local mailbox and synthetic documents.” |
| 12–30s | Run **Automated Email Invoice Processing** and show the attachment ledger. | “n8n finds the attachments and submits each to InvoiceFlow. The worker extracts the invoices, while the ledger makes repeated delivery safe.” |
| 30–48s | Open the review notification for the scan or arithmetic mismatch. Follow the invoice link. | “Invoices with validation problems or OCR uncertainty go to a human. The email explains the reason and opens the exact record.” |
| 48–63s | Compare the fields with the scanned source and confirm the invoice. | “The bookkeeper verifies the source and approves the record. InvoiceFlow keeps the extraction and the correction history.” |
| 63–82s | Run financial reporting for today's range. Open the management email and download the workbook. | “The report keeps SAR and AED separate and includes only approved unique invoices in the selected period.” |
| 82–90s | Open **Automations** in InvoiceFlow. | “The workspace shows the latest processing and delivery outcomes alongside the review inventory.” |
