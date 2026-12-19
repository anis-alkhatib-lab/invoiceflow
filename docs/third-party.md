# Third-party components

InvoiceFlow is a noncommercial portfolio demonstration. Copyright © 2026 Anis Alkhatib. The project is released under [GNU AGPLv3](../LICENSE). Dependency and container versions are recorded in the lockfiles and Compose configuration. The components below retain their upstream terms.

| Component | Role | Upstream terms |
| --- | --- | --- |
| PyMuPDF and MuPDF | PDF rendering and embedded text extraction | AGPLv3 or an Artifex commercial license. [Artifex licensing](https://pymupdf.io/licensing) |
| n8n Community Edition | Local workflow orchestration in a separate container | Sustainable Use License for the community distribution. [n8n license FAQ](https://support.n8n.io/article/can-i-use-your-license-for-my-use-case) |
| Tesseract | Local Arabic and English OCR | Apache-2.0. [Tesseract license](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE) |
| Mailpit | Local SMTP inbox, HTTP API, and delivery capture | MIT. [Mailpit license](https://github.com/axllent/mailpit/blob/develop/LICENSE) |
| OpenPyXL | XLSX generation and workbook verification | MIT. [OpenPyXL documentation](https://openpyxl.readthedocs.io/en/stable/) |
| Next.js and React | Browser workspace and application server | MIT. [Next.js license](https://github.com/vercel/next.js/blob/canary/license.md), [React license](https://github.com/facebook/react/blob/main/LICENSE) |
| DM Sans and Noto Sans Arabic | Browser typography | SIL Open Font License. [DM Sans](https://fontsource.org/fonts/dm-sans), [Noto Sans Arabic](https://fontsource.org/fonts/noto-sans-arabic) |

InvoiceFlow uses PyMuPDF under the AGPLv3 option. This repository provides application source, dependency pins, and build instructions. The locally pulled n8n image is a separate service under its own terms. Changes to distribution, including distributing built images or offering third parties hosted access, should be reviewed against the relevant upstream terms.
