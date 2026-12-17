"""Inspect a real Mailpit XLSX attachment against independent read-only SQL."""
import io
import json
import os
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime, time, timezone
from decimal import Decimal
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

mail_id, start, end, expected_count, locale = sys.argv[1:]
tz = ZoneInfo(os.environ["INVOICEFLOW_REPORT_TIMEZONE"])
begin, finish = (datetime.combine(date.fromisoformat(value), time.min, tz).astimezone(timezone.utc).isoformat()
                 for value in (start, end))
with sqlite3.connect("file:/data/invoices.sqlite3?mode=ro", uri=True) as db:
    fields = [json.loads(row[0]) for row in db.execute(
        """SELECT fields FROM documents
        WHERE status = 'Approved' AND approved_at >= ? AND approved_at < ? ORDER BY id""", (begin, finish)
    )]
assert len(fields) == int(expected_count)
origin = f"http://mailpit:8025/api/v1/message/{mail_id}"
with urlopen(origin, timeout=10) as response:
    mail = json.load(response)
assert f'dir="{"rtl" if locale == "ar" else "ltr"}"' in mail["HTML"]
assert len(mail["Attachments"]) == 1
part = mail["Attachments"][0]
assert part["FileName"].endswith(".xlsx")
with urlopen(origin + "/part/" + part["PartID"], timeout=10) as response:
    workbook = load_workbook(io.BytesIO(response.read()))
rows = iter(workbook.active.rows)
columns = tuple(cell.value for cell in next(rows))
assert columns == ("supplier", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total")
totals = defaultdict(lambda: [Decimal(0), Decimal(0)])
for record, row in zip(fields, rows, strict=True):
    assert [cell.data_type for cell in row] == list("ssssnnn")
    for field, cell in zip(columns, row, strict=True):
        if field in {"subtotal", "tax", "total"}:
            assert Decimal(str(cell.value)) == Decimal(record[field])
        else:
            assert cell.value == record[field]
    totals[record["currency"]][0] += Decimal(record["total"])
    totals[record["currency"]][1] += Decimal(record["tax"])
for code, (total, tax) in totals.items():
    assert f"<bdi>{code}</bdi>" in mail["HTML"]
    assert f"<bdi>{total:.2f}</bdi>" in mail["HTML"]
    assert f"<bdi>{tax:.2f}</bdi>" in mail["HTML"]
print(f"{len(fields)} genuine XLSX rows matched SQLite. Currency totals: {dict(totals)}")
