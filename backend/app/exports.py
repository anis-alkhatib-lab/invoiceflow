import csv
import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .rules import AMOUNTS, FIELDS


def csv_cell(text):
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def export_csv(records):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(FIELDS)
    writer.writerows([csv_cell(record[key]) for key in FIELDS] for record in records)
    return buffer.getvalue().encode("utf-8-sig")


def export_xlsx(records):
    book = Workbook()
    sheet = book.active
    sheet.title = "Approved invoices"
    sheet.append(FIELDS)
    sheet.freeze_panes = "C2"
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="4436A4")
    for record in records:
        sheet.append([Decimal(record[key]) if key in AMOUNTS else record[key] for key in FIELDS])
        for key, cell in zip(FIELDS, sheet[sheet.max_row], strict=True):
            if key in AMOUNTS:
                cell.number_format = "#,##0.00"
            else:
                cell.data_type = "s"
                cell.number_format = "@"
                cell.alignment = Alignment(readingOrder=2 if key == "supplier" else 0)
    for index, width in enumerate((34, 22, 18, 14, 19, 19, 19), 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.auto_filter.ref = sheet.dimensions
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
