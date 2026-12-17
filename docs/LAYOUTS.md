# Supported invoice layouts

Both layouts have seven labeled fields in two columns. Labels and values sit on the same row, on opposite sides of the page midpoint. Their order may vary. InvoiceFlow checks the visible labels and positions and requires at least four distinct recognized labels to assign a layout.

| Field | English layout, labels on left | Arabic layout, labels on right |
| --- | --- | --- |
| Supplier | Supplier | المورد |
| Invoice number | Invoice number | رقم الفاتورة |
| Invoice date | Invoice date | تاريخ الفاتورة |
| Currency | Currency | العملة |
| Subtotal | Subtotal | المجموع الفرعي |
| Tax | VAT | الضريبة |
| Total | Total | الإجمالي |

Use the [sample ZIP](../fixtures/demo.zip) for examples. It includes English and Arabic text PDFs, Arabic and English image scans, and an English image-only PDF. Use `2025-11-07` for unambiguous dates. The supported currencies are SAR and AED, including the Arabic names shown on the fixtures. Identifiers remain strings. Western, Arabic-Indic, and Eastern Arabic-Indic digits are normalized when recognizable.

InvoiceFlow keeps the raw text and the initial normalized result. It compares the subtotal plus VAT with the total at a tolerance of 0.01. Every OCR result requires human approval. Unrecognized or missing data requires correction. Handwriting, multiple pages, discounts, line items, arbitrary layouts, and tax filing are outside the demo scope.
