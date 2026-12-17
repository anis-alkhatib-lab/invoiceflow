# 90-second walkthrough

[Watch the captioned recording](walkthrough.webm).

| Time | Show |
| --- | --- |
| 0:00–0:21 | Upload the 30 synthetic files and watch the local worker populate the review queue. |
| 0:21–0:36 | Show two duplicates excluded from export, then open a mismatched invoice and point out the disabled approval action. |
| 0:36–1:02 | Compare the Arabic scan with the source, correct three amounts, and confirm five OCR results. |
| 1:02–1:22 | Upload the separate correction fixture. Change 115.02 to 115.00, save, and show the retained value in history. |
| 1:22–1:30 | Return to the demo and export 25 records. Check the separate SAR and AED totals. |

For a fresh take, use the isolated browser setup in the [README](../README.md), stop before running Playwright, and run `node scripts/walkthrough.mjs` from `frontend/` with the same environment variables. The script records the live application in Chromium.
