import base64
import hashlib
import io
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from app import automation
from app.main import create_app
from app.store import Batch, Document
from test_pipeline import FIXTURES, fixture_pdf, submit, wait

API = "/api/automation"
KEYS = {scope: f"synthetic-{scope}-key".ljust(40, "x") for scope in ("ingest", "review", "report")}


def auth(scope):
    return {"X-InvoiceFlow-Key": KEYS[scope]}


@pytest.fixture
def automated(tmp_path, monkeypatch):
    for scope, key in KEYS.items():
        monkeypatch.setenv(f"INVOICEFLOW_{scope.upper()}_KEY", key)
    monkeypatch.setenv("INVOICEFLOW_MAIL_LOCALE", "ar")
    monkeypatch.setenv("INVOICEFLOW_REPORT_TIMEZONE", "Asia/Damascus")
    monkeypatch.setenv("INVOICEFLOW_PUBLIC_URL", "http://127.0.0.1:18760")
    with TestClient(create_app(tmp_path, FIXTURES)) as client:
        yield client


def test_mail_idempotency_scope_and_terminal_outcomes(automated):
    api = automated
    payload = fixture_pdf()
    data = {"message_id": "<synthetic@mail.test>", "mailbox_id": "mail-1", "attachments": [
        {"part": "1", "filename": "invoice.pdf", "size": len(payload)},
        {"part": "2", "filename": "notes.txt", "size": 20},
    ]}
    url = f"{API}/ingest/mail"
    assert api.post(url, json=data).status_code == 401
    assert api.post(url, json=data, headers=auth("review")).status_code == 401
    first = api.post(url, json=data, headers=auth("ingest")).json()["attachments"]
    replay = api.post(url, json={**data, "mailbox_id": "mail-2"}, headers=auth("ingest")).json()["attachments"]
    assert [row["id"] for row in first] == [row["id"] for row in replay]
    assert replay[0]["existing"] is True
    assert first[1]["status"] == "unsupported_type"
    attachment = f"{API}/ingest/attachments/{first[0]['id']}"
    with ThreadPoolExecutor(max_workers=4) as threads:
        rows = list(threads.map(lambda _: api.post(attachment, headers=auth("ingest"),
                                                 files={"file": ("invoice.pdf", payload)}).json(), range(8)))
    assert len({row["document_id"] for row in rows}) == 1
    assert len(api.get("/api/batches").json()) == 1
    assert api.post(attachment, headers=auth("ingest"), files={"file": ("invoice.pdf", b"wrong")}).status_code == 422
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if api.get(attachment, headers=auth("ingest")).json()["status"] == "Approved":
            break
        time.sleep(0.1)
    else:
        pytest.fail("Worker did not approve the synthetic text invoice")


def test_reused_message_id_distinguishes_same_size_attachments(automated):
    with ZipFile(FIXTURES) as archive:
        original, revised = (archive.read(name) for name in ("07-en-text.pdf", "06-ar-text.pdf"))
    size = max(len(original), len(revised))
    original, revised = (payload.ljust(size, b" ") for payload in (original, revised))
    api = automated
    url = f"{API}/ingest/mail"
    headers = auth("ingest")
    data = {"message_id": "<reused@mail.test>", "mailbox_id": "mail-1"}
    metadata = {"part": "1", "filename": "invoice.pdf", "size": size}
    old = api.post(url, json={**data, "attachments": [metadata]}, headers=headers).json()["attachments"][0]
    assert api.post(f"{API}/ingest/attachments/{old['id']}", headers=headers,
                    files={"file": ("invoice.pdf", original)}).status_code == 200
    revised_part = {**metadata, "sha256": hashlib.sha256(revised).hexdigest()}
    data = {**data, "mailbox_id": "mail-2", "attachments": [revised_part]}
    second = api.post(url, json=data, headers=headers).json()["attachments"][0]
    assert second["id"] != old["id"] and second["status"] == "ready"
    endpoint = f"{API}/ingest/attachments/{second['id']}"
    wrong = api.post(endpoint, headers=headers, files={"file": ("invoice.pdf", original)})
    assert wrong.status_code == 422 and wrong.json()["detail"] == "attachment_checksum_mismatch"
    assert api.post(endpoint, headers=headers, files={"file": ("invoice.pdf", revised)}).status_code == 200
    replay = api.post(url, json={**data, "mailbox_id": "mail-3"}, headers=headers).json()["attachments"][0]
    assert replay["id"] == second["id"] and replay["document_id"] is not None
    assert len(api.get("/api/batches").json()) == 2


def test_review_claim_rechecks_and_limits_reminders(automated, monkeypatch):
    api = automated
    with ZipFile(FIXTURES) as archive:
        row = wait(api, submit(api, [("mismatch.pdf", archive.read("26-en-text.pdf"))]))["documents"][0]
    endpoint = f"{API}/review"
    candidate = api.get(endpoint + "/candidates", headers=auth("review")).json()["items"][0]
    with ThreadPoolExecutor(max_workers=4) as threads:
        outcomes = list(threads.map(lambda _: api.post(endpoint + "/review-claim", json=candidate,
                                                      headers=auth("review")).json(), range(4)))
    claims = [outcome for outcome in outcomes if outcome["action"] == "send"]
    assert len(claims) == 1
    claim = claims[0]
    assert 'dir="rtl"' in claim["mail"]["HTML"]
    assert f"/ar?batch={row['batch_id']}&amp;invoice={row['id']}" in claim["mail"]["HTML"]
    assert "المجموع الفرعي والضريبة" in claim["mail"]["HTML"]
    sent = {"lease": claim["lease"], "state": "sent", "receipt": "synthetic-mailpit-receipt"}
    assert api.post(endpoint + f"/deliveries/{claim['id']}", json=sent, headers=auth("review")).json()["state"] == "sent"
    assert api.post(endpoint + "/review-claim", json=candidate,
                    headers=auth("review")).json()["state"] == "reminder_not_due"
    overdue = datetime.now(timezone.utc) + timedelta(days=2)
    monkeypatch.setattr(automation, "utc", lambda: overdue)
    reminder = api.post(endpoint + "/review-claim", json=candidate, headers=auth("review")).json()
    assert reminder["id"] != claim["id"] and reminder["mail"]["Headers"]["X-InvoiceFlow-Automation"] == "reminder"
    corrected = api.patch(f"/api/documents/{row['id']}", json={
        "version": row["version"], "fields": {"total": str(Decimal(row["fields"]["subtotal"]) +
                                                           Decimal(row["fields"]["tax"]))}, "approve": True,
    })
    assert corrected.json()["status"] == "Approved"
    assert api.post(endpoint + "/review-claim", json=candidate, headers=auth("review")).json()["state"] == "changed"


def test_report_local_boundaries_and_workbook(automated):
    api = automated
    with ZipFile(FIXTURES) as archive:
        filenames = ("06-ar-text.pdf", "07-en-text.pdf", "02-en-text.pdf", "29-copy.pdf", "26-en-text.pdf")
        batch_id = submit(api, [(name, archive.read(name)) for name in filenames])
    batch = wait(api, batch_id)
    assert batch["counts"] == {"Approved": 3, "Duplicate": 1, "Failed": 0, "Review": 1, "Pending": 0}
    store = api.app.state.store
    with store.write() as session:
        session.get(Batch, batch_id).created_at = "2026-03-16T21:00:00+00:00"
        docs = session.scalars(select(Document).order_by(Document.id)).all()
        docs[0].approved_at = "2026-03-16T21:00:00+00:00"
        docs[1].approved_at = "2026-03-17T20:59:59.999999+00:00"
        docs[2].approved_at = "2026-03-17T21:00:00+00:00"
        expected = [docs[index].fields.copy() for index in (0, 1)]
    data = {"recipient": "management@example.test", "start": "2026-03-17", "end": "2026-03-18"}
    endpoint = f"{API}/report/report-claim"
    claim = api.post(endpoint, json=data, headers=auth("report")).json()
    assert claim["action"] == "send"
    metrics = claim["metrics"]
    assert metrics["received"] == 5 and metrics["approved_in_period"] == 2 and metrics["approval_rate"] == "60.0"
    assert metrics["outstanding"] == {"Review": 1, "Duplicate": 1}
    assert [row["currency"] for row in metrics["currencies"]] == ["AED", "SAR"]
    assert 'dir="rtl"' in claim["mail"]["HTML"]
    attachment = claim["mail"]["Attachments"][0]
    sheet = load_workbook(io.BytesIO(base64.b64decode(attachment["Content"]))).active
    names = [cell.value for cell in sheet[1]]
    for cells, record in zip(list(sheet.rows)[1:], expected, strict=True):
        assert [cell.data_type for cell in cells] == list("ssssnnn")
        assert [cell.value for cell in cells] == [float(record[name]) if index >= 4 else record[name]
                                                  for index, name in enumerate(names)]
    assert api.post(endpoint, json=data, headers=auth("report")).json()["state"] == "in_progress"
    new = api.post(endpoint, json={**data, "regeneration": "verify-manual"}, headers=auth("report")).json()
    assert new["action"] == "send" and new["id"] != claim["id"]
    empty = api.post(endpoint, json={**data, "start": "2025-01-01", "end": "2025-01-02"},
                     headers=auth("report")).json()
    assert empty["metrics"]["received"] == 0 and not empty["metrics"]["currencies"]


def test_uncertain_delivery_reconciliation_never_sends_twice(automated):
    api = automated
    endpoint = f"{API}/report"
    options = {"recipient": "management@example.test", "start": "2026-03-17", "end": "2026-03-18"}
    claim = api.post(endpoint + "/report-claim", json=options, headers=auth("report")).json()
    delivery = endpoint + f"/deliveries/{claim['id']}"
    request = {"lease": claim["lease"], "state": "uncertain"}
    assert api.post(delivery, json=request, headers=auth("report")).json()["state"] == "uncertain"
    replay = api.post(endpoint + "/report-claim", json=options, headers=auth("report")).json()
    assert replay["action"] == "reconcile" and "mail" not in replay
    assert api.post(delivery, json={**request, "state": "sent", "receipt": "confirmed-mailpit-id"},
                    headers=auth("report")).json()["state"] == "sent"
    assert api.post(endpoint + "/report-claim", json=options, headers=auth("report")).json()["state"] == "sent"


def test_uncertain_lookups_preserve_recovery_deadline(automated, monkeypatch):
    api = automated
    clock = datetime(2026, 3, 18, 8, tzinfo=timezone.utc)
    monkeypatch.setattr(automation, "utc", lambda: clock)
    monkeypatch.setattr(automation, "now", lambda: clock.isoformat())
    endpoint = f"{API}/report"
    options = {"recipient": "management@example.test", "start": "2026-03-17", "end": "2026-03-18"}
    claim = api.post(endpoint + "/report-claim", json=options, headers=auth("report")).json()
    delivery = endpoint + f"/deliveries/{claim['id']}"
    request = {"lease": claim["lease"], "state": "uncertain"}
    clock += timedelta(seconds=15)
    assert api.post(delivery, json=request, headers=auth("report")).json()["state"] == "uncertain"
    clock += timedelta(seconds=70)
    assert api.post(endpoint + "/report-claim", json=options, headers=auth("report")).json()["action"] == "reconcile"
    assert api.post(delivery, json=request, headers=auth("report")).json()["state"] == "uncertain"
    clock += timedelta(seconds=6)
    result = api.post(delivery + "/recover", json={"lease": claim["lease"]}, headers=auth("report"))
    assert result.status_code == 200 and result.json()["state"] == "retry"
