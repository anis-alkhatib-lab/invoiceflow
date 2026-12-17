import csv
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import pymupdf
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select

from app.exports import export_csv, export_xlsx
from app.extract import MAX_BYTES
from app.main import create_app
from app.rules import AMOUNTS, FIELDS, duplicate_key, validate
from app.store import Document, Incoming, Store

FIXTURES = Path(os.environ.get("INVOICEFLOW_DEMO", Path(__file__).resolve().parents[2] / "fixtures" / "demo.zip"))
BASE = dict(zip(FIELDS, ("Atlas", "0007", "2025-11-07", "SAR", "100", "15", "115"), strict=True))


def fixture_pdf():
    with ZipFile(FIXTURES) as archive:
        return archive.read("07-en-text.pdf")


def text_pdf(supplier, number="0007"):
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=620, height=800)
        fields = {**BASE, "supplier": supplier, "invoice_number": number}
        labels = ("Supplier", "Invoice number", "Invoice date", "Currency", "Subtotal", "VAT", "Total")
        for index, (label, value) in enumerate(zip(labels, fields.values(), strict=True)):
            y = 130 + index * 55
            page.insert_text((60, y), label, fontsize=16)
            page.insert_text((344, y), value, fontsize=16)
        return pdf.tobytes()


def submit(client, files, key="request-key-0001"):
    response = client.post("/api/batches", data={"request_key": key}, files=[
        ("files", (name, data)) for name, data in files
    ])
    assert response.status_code == 201, response.text
    return response.json()["id"]


def wait(client, batch_id):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        batch = client.get(f"/api/batches/{batch_id}").json()
        if not batch["counts"]["Pending"]:
            return batch
        time.sleep(0.06)
    pytest.fail("Batch did not finish")


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, FIXTURES)) as api:
        yield api


@pytest.mark.parametrize(("total", "expected"), [
    ("115.01", False), ("114.99", False), ("115.02", True), ("114.98", True), ("115.00", False),
])
def test_tolerance(total, expected):
    _, errors = validate({**BASE, "total": total})
    assert any(error["code"] == "total_mismatch" for error in errors) is expected


def test_normalization_and_missing_data():
    fields, errors = validate({
        **BASE, "supplier": "  شركة   النور", "invoice_number": "٠٠٠٧",
        "invoice_date": "٠٢/٠٣/٢٠٢٥", "subtotal": "١٬٠٠٠٫٢٥", "tax": None, "total": "١١١٥٫٢٥",
    })
    assert fields["invoice_number"] == "0007"
    assert fields["supplier"] == "شركة النور"
    assert fields["subtotal"] == "1000.25"
    assert fields["tax"] is None
    assert errors == [{"code": "ambiguous_date", "field": "invoice_date"}, {"code": "required", "field": "tax"}]
    assert duplicate_key({**BASE, "supplier": "  ATLAS \u200f", "invoice_number": "٠٠٠٧"}) == ("atlas", "0007")


def test_export_text_and_formula_safety():
    rows = []
    for supplier in ("شركة النور", "=1+1", "   +1+1", "-1+1", "@SUM(1)"):
        rows.append(validate({**BASE, "supplier": supplier})[0])
    xlsx = list(load_workbook(io.BytesIO(export_xlsx(rows))).active.rows)[1:]
    csv_rows = list(csv.DictReader(io.StringIO(export_csv(rows).decode("utf-8-sig"))))
    for row, sheet, plain in zip(rows, xlsx, csv_rows, strict=True):
        assert [cell.value for cell in sheet] == [float(row[key]) if key in AMOUNTS else row[key] for key in FIELDS]
        assert [cell.data_type for cell in sheet] == ["s", "s", "s", "s", "n", "n", "n"]
        assert plain["invoice_number"] == "0007"
        assert plain["supplier"] == (row["supplier"] if not row["supplier"].isascii() else "'" + row["supplier"])


def test_type_content_pages_and_limits(client):
    with pymupdf.open() as doc:
        doc.new_page()
        doc.new_page()
        multi = doc.tobytes()
    pixels = io.BytesIO()
    Image.new("1", (4500, 4000)).save(pixels, "PNG")
    batch_id = submit(client, [
        ("foreign.txt", b"letters"), ("fake.png", fixture_pdf()), ("multi.pdf", multi),
        ("large.jpg", b"x" * (MAX_BYTES + 1)), ("pixels.png", pixels.getvalue()), ("valid.pdf", fixture_pdf()),
    ])
    rows = wait(client, batch_id)["documents"]
    assert [row["errors"][0]["code"] for row in rows[:-1]] == [
        "unsupported_type", "unreadable", "one_page", "size_limit", "pixel_limit",
    ]
    assert rows[-1]["status"] == "Approved"
    assert client.get(f"/api/documents/{rows[-1]['id']}/preview").headers["content-type"] == "image/png"
    assert client.get(f"/api/documents/{rows[-1]['id']}/source").content == fixture_pdf()


def test_concurrent_retries_and_logical_duplicates(client):
    files = [("one.pdf", text_pdf("Atlas"))]
    with ThreadPoolExecutor(max_workers=4) as executor:
        ids = list(executor.map(lambda _: submit(client, files), range(4)))
    assert len(set(ids)) == 1
    assert wait(client, ids[0])["counts"]["Approved"] == 1
    assert len(client.get("/api/batches").json()) == 1
    batch_id = submit(client, [
        ("changed.pdf", text_pdf("ATLAS ")), ("different.pdf", text_pdf("Another supplier")),
        ("exact.pdf", files[0][1]),
    ], "different-request")
    rows = wait(client, batch_id)["documents"]
    assert [row["status"] for row in rows] == ["Duplicate", "Approved", "Duplicate"]
    for row in (rows[0], rows[2]):
        assert client.patch(f"/api/documents/{row['id']}", json={
            "version": row["version"], "approve": True,
        }).status_code == 409


def test_edits_history_unknown_layout_and_stale_version(client):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((30, 70), "Entries from an unsupported document layout")
        unknown = pdf.tobytes()
    with ZipFile(FIXTURES) as archive:
        mismatch = archive.read("26-en-text.pdf")
    batch = wait(client, submit(client, [("unknown.pdf", unknown), ("error.pdf", mismatch)]))
    unknown_row, invalid_row = batch["documents"]
    assert unknown_row["layout"] is None and unknown_row["status"] == "Review"
    assert all(value is None for value in unknown_row["fields"].values())
    path = f"/api/documents/{invalid_row['id']}"
    attempt = {"version": invalid_row["version"], "approve": True}
    assert client.patch(path, json=attempt).status_code == 409
    fields = invalid_row["fields"]
    old_value = fields["total"]
    from decimal import Decimal
    fields["total"] = str(Decimal(fields["subtotal"]) + Decimal(fields["tax"]))
    updated = client.patch(path, json={
        "version": invalid_row["version"], "fields": {"total": fields["total"]},
    }).json()
    assert updated["errors"] == []
    assert client.patch(path, json=attempt).status_code == 409
    assert client.patch(path, json={"version": updated["version"], "approve": True}).json()["status"] == "Approved"
    detail = client.get(path).json()
    assert detail["original"]["total"] == old_value
    assert detail["history"][0]["changes"][0] == {"field": "total", "before": old_value, "after": fields["total"]}


def test_recover_pending_and_keep_user_uploads_on_demo_reset(tmp_path):
    store = Store(tmp_path)
    document = Incoming.read("text.pdf", io.BytesIO(text_pdf("Local company")))
    interrupted_id = store.upload("Recovery", "recovery-request", [document])
    with store.write() as session:
        session.scalar(select(Document)).stage = "processing"
    store.engine.dispose()
    with TestClient(create_app(tmp_path, FIXTURES)) as client:
        assert wait(client, interrupted_id)["counts"]["Approved"] == 1
        demo_id = client.post("/api/demo").json()["id"]
        assert client.delete("/api/demo").json() == {"removed": 1}
        assert client.get(f"/api/batches/{demo_id}").status_code == 404
        assert client.get(f"/api/batches/{interrupted_id}").status_code == 200
        assert not (tmp_path / "documents" / demo_id).exists()


def test_scanned_invoice_with_text_footer_still_uses_ocr(client):
    image = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("DejaVuSans.ttf", 36)
    labels = ("Supplier", "Invoice number", "Invoice date", "Currency", "Subtotal", "VAT", "Total")
    for index, (label, value) in enumerate(zip(labels, BASE.values(), strict=True)):
        y = 310 + index * 108
        draw.text((120, y), label, font=font, fill="black")
        draw.text((680, y), value, font=font, fill="black")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_image(page.rect, stream=buffer.getvalue())
        page.insert_text((68, 752), "Synthetic review copy from a local bookkeeping system")
        payload = pdf.tobytes(deflate=True)
    batch = wait(client, submit(client, [("scanned.pdf", payload)]))
    row, = batch["documents"]
    assert (row["method"], row["layout"], row["status"]) == ("ocr", "en", "Review")
    assert row["fields"]["invoice_number"] == "0007"


def test_rekey_does_not_displace_approved_invoice(client):
    batch_id = submit(client, [("old.pdf", text_pdf("Atlas", "OWN-01")),
                               ("owner.pdf", text_pdf("Atlas", "OWN-02"))])
    older, owner = wait(client, batch_id)["documents"]
    assert older["status"] == owner["status"] == "Approved"
    edited = client.patch(f"/api/documents/{older['id']}", json={
        "version": older["version"], "fields": {"invoice_number": "OWN-02"},
    }).json()
    assert (edited["status"], edited["duplicate_of"]) == ("Duplicate", owner["id"])
    owner_path = f"/api/documents/{owner['id']}"
    assert client.get(owner_path).json()["status"] == "Approved"
    updated = client.patch(owner_path, json={
        "version": owner["version"], "fields": {"total": "115.01"},
    }).json()
    assert updated["status"] == "Review"
    assert client.patch(owner_path, json={
        "version": updated["version"], "approve": True,
    }).json()["status"] == "Approved"


def test_invalid_spreadsheet_text_blocks_approval_without_breaking_export(client):
    batch_id = submit(client, [("one.pdf", text_pdf("Atlas")), ("two.pdf", text_pdf("Orchid"))])
    row, other = wait(client, batch_id)["documents"]
    path = f"/api/documents/{row['id']}"
    revision = client.patch(path, json={
        "version": row["version"], "fields": {"supplier": "Atlas\x01Books"},
    }).json()
    assert revision["status"] == "Review"
    assert revision["errors"] == [{"code": "invalid_text", "field": "supplier"}]
    assert client.patch(path, json={"version": revision["version"], "approve": True}).status_code == 409
    content = client.get(f"/api/batches/{batch_id}/export/xlsx")
    content.raise_for_status()
    exported = list(load_workbook(io.BytesIO(content.content)).active.values)
    assert len(exported) == 2 and exported[1][0] == other["fields"]["supplier"]


def test_reset_does_not_reuse_document_ids_after_restart(tmp_path):
    fixture = tmp_path / "one.zip"
    with ZipFile(fixture, "w") as archive:
        archive.writestr("demo.pdf", text_pdf("Atlas"))
    data = tmp_path / "data"
    with TestClient(create_app(data, fixture)) as client:
        old = client.post("/api/demo").json()["id"]
        row, = wait(client, old)["documents"]
        assert client.delete("/api/demo").json() == {"removed": 1}
    with TestClient(create_app(data, fixture)) as client:
        new = client.post("/api/demo").json()["id"]
        replacement, = wait(client, new)["documents"]
        assert replacement["id"] > row["id"]
        assert client.get(f"/api/documents/{row['id']}/preview").status_code == 404


def test_arabic_scan_recovers_misread_tax_label(client):
    image = Image.new("RGB", (1320, 1700), "#fafafa")
    draw = ImageDraw.Draw(image)
    labels = ("المورد", "رقم الفاتورة", "تاريخ الفاتورة", "العملة", "المجموع الفرعي", "الضريبة", "الإجمالي")
    values = ("شركة الهدى", "AX-224", "2026-11-24", "درهم إماراتي", "1045.74", "52.29", "1098.03")
    for index, (label, value) in enumerate(zip(labels, values, strict=True)):
        y = 325 + 120 * index
        draw.text((1095, y), label + " :", fill="#131313", anchor="rm",
                  font=ImageFont.truetype("NotoSansArabic-Regular.ttf", 39), direction="rtl")
        arabic = index in (0, 3)
        draw.text((158, y), value, fill="#131313", anchor="lm", direction="rtl" if arabic else "ltr",
                  font=ImageFont.truetype("NotoSansArabic-Regular.ttf" if arabic else "DejaVuSans.ttf", 39))
    payload = io.BytesIO()
    image.save(payload, format="JPEG", quality=91)
    batch = wait(client, submit(client, [("arabic.jpg", payload.getvalue())]))
    row, = batch["documents"]
    assert row["method"] == "ocr" and row["status"] == "Review"
    assert row["errors"] == []
    assert row["fields"]["tax"] == "52.29"

