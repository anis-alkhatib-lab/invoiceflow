import base64
import hashlib
import hmac
import os
import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import ForeignKey, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import JSON

from .automation_mail import SENDER, report_email, review_email
from .exports import export_xlsx
from .extract import EXTENSIONS, MAX_BYTES
from .store import Base, Batch, Conflict, Document, Incoming, REVIEW_STATUSES, STATUSES, now

SCOPES = ("ingest", "review", "report")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAILBOX = re.compile(r"[a-zA-Z0-9._+%-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
SafeID = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9-]{1,80}$")]
HashID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class MailAttachment(Base):
    __tablename__ = "automation_attachments"
    id: Mapped[str] = mapped_column(primary_key=True)
    message_key: Mapped[str] = mapped_column(index=True)
    position: Mapped[int]
    filename: Mapped[str]
    size: Mapped[int]
    sha256: Mapped[str | None]
    reason: Mapped[str | None]
    created_at: Mapped[str]


class Delivery(Base):
    __tablename__ = "automation_deliveries"
    id: Mapped[str] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str]
    recipient: Mapped[str]
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    state: Mapped[str]
    lease: Mapped[str | None]
    attempts: Mapped[int]
    updated_at: Mapped[str]
    sent_at: Mapped[str | None]
    receipt: Mapped[str | None]


class AutomationRun(Base):
    __tablename__ = "automation_runs"
    scope: Mapped[str] = mapped_column(primary_key=True)
    id: Mapped[str] = mapped_column(primary_key=True)
    finished_at: Mapped[str] = mapped_column(index=True)
    counts: Mapped[dict] = mapped_column(JSON)
    outcome: Mapped[str]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Attachment(Input):
    part: SafeID
    filename: str = Field(max_length=1024)
    size: int = Field(ge=0)
    sha256: HashID | None = None


class Mail(Input):
    message_id: str = Field(min_length=1, max_length=998)
    mailbox_id: SafeID
    attachments: list[Attachment] = Field(max_length=100)


class ReviewClaim(Input):
    id: int = Field(gt=0)
    episode: int = Field(ge=0)
    status: Literal["Review", "Duplicate", "Failed"]


class ReportClaim(Input):
    recipient: str = Field(max_length=254)
    start: date | None = None
    end: date | None = None
    regeneration: SafeID | None = None


class DeliveryOutcome(Input):
    lease: SafeID
    state: Literal["sent", "uncertain", "retry", "rejected"]
    receipt: SafeID | None = None


class DeliveryRecovery(Input):
    lease: SafeID
    receipt: SafeID | None = None


class RunSummary(Input):
    counts: dict[str, Annotated[int, Field(ge=0, le=100_000)]] = Field(max_length=24)
    outcome: Literal["success", "partial", "failed"]


def digest(*values):
    return hashlib.sha256("\0".join(str(value) for value in values).encode()).hexdigest()


def utc():
    return datetime.now(timezone.utc)


def timestamp(value):
    return value.isoformat(timespec="microseconds")


def mailbox(value):
    value = value.strip().lower()
    if not MAILBOX.fullmatch(value):
        raise ValueError("Invalid automation mailbox")
    return value


def attachment_rows():
    return (select(MailAttachment, Document)
            .outerjoin(Batch, Batch.request_key == ("mail:" + MailAttachment.id))
            .outerjoin(Document, Document.batch_id == Batch.id))


def attachment_view(row, document):
    return {"id": row.id, "status": document.status if document else row.reason or "ready",
            "document_id": document.id if document else None,
            "created_at": row.created_at}


def period(data, tz):
    if (data.start is None) != (data.end is None):
        raise HTTPException(422, "supply_both_dates")
    end = data.end or utc().astimezone(tz).date()
    if end <= date.min + timedelta(days=1):
        raise HTTPException(422, "invalid_date_range")
    start = data.start or end - timedelta(days=1)
    if start <= date.min or end >= date.max or not 1 <= (end - start).days <= 31:
        raise HTTPException(422, "invalid_date_range")
    return start, end


def reporting_snapshot(session, start, end, tz):
    first, last = (
        datetime.combine(day, time.min, tz).astimezone(timezone.utc).isoformat(timespec="seconds") for day in (start, end)
    )
    cohort = session.execute(select(Document.status, func.count(), func.sum(Document.processing_ms),
                                   func.count(Document.processing_ms)).join(Batch).where(
        Batch.created_at >= first, Batch.created_at < last).group_by(Document.status)).all()
    counts = dict.fromkeys(STATUSES, 0)
    processing_ms = samples = 0
    for status, count, duration, timed in cohort:
        counts[status] = count
        processing_ms += duration or 0
        samples += timed
    approved = session.scalars(select(Document.fields).where(
        Document.status == "Approved", Document.approved_at >= first, Document.approved_at < last,
    ).order_by(Document.id)).all()
    outstanding = dict(session.execute(select(Document.status, func.count()).where(
        Document.status.in_(REVIEW_STATUSES)).group_by(Document.status)).all())
    currency = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    suppliers = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    for fields in approved:
        code = fields["currency"]
        for totals in (currency[code], suppliers[(fields["supplier"], code)]):
            totals[0] += 1
            totals[1] += Decimal(fields["total"])
            totals[2] += Decimal(fields["tax"])
    received = sum(counts.values())
    metrics = {
        "start": start.isoformat(), "end_exclusive": end.isoformat(), "timezone": str(tz),
        "received": received, "processed": sum(counts[key] for key in ("Review", "Duplicate", "Approved")),
        "counts": counts, "approved_in_period": len(approved),
        "approval_rate": f"{Decimal(counts['Approved']) * 100 / received:.1f}" if received else None,
        "average_processing_ms": round(processing_ms / samples) if samples else None,
        "outstanding": {status: outstanding.get(status, 0) for status in REVIEW_STATUSES},
        "currencies": [
            {"currency": key, "count": count, "total": f"{value:.2f}", "tax": f"{tax:.2f}"}
            for key, (count, value, tax) in sorted(currency.items())
        ],
        "suppliers": [
            {"supplier": supplier, "currency": code, "count": count, "total": f"{value:.2f}"}
            for (supplier, code), (count, value, _) in sorted(suppliers.items())
        ],
    }
    return metrics, approved


def mail_payload(delivery, content, attachment=None):
    subject, html = content
    message_id = f"{delivery.id}@invoiceflow.example.test"
    payload = {"From": {"Email": SENDER, "Name": "InvoiceFlow"},
               "To": [{"Email": delivery.recipient}], "Subject": subject, "HTML": html,
               "Headers": {"Message-ID": f"<{message_id}>", "X-InvoiceFlow-Automation": delivery.kind}}
    if attachment:
        filename, data = attachment
        payload["Attachments"] = [{"Filename": filename, "ContentType": XLSX_MIME,
                                   "Content": base64.b64encode(data).decode()}]
    return {"action": "send", "id": delivery.id, "lease": delivery.lease,
            "message_id": message_id, "mail": payload}


def claim(session, key, scope, kind, recipient, document_id=None):
    delivery = session.get(Delivery, key)
    instant = utc()
    if delivery:
        if delivery.state in ("sent", "rejected"):
            return None, {"action": "skip", "state": delivery.state}
        age = instant - datetime.fromisoformat(delivery.updated_at)
        if delivery.state == "sending" and age < timedelta(seconds=90):
            return None, {"action": "skip", "state": "in_progress"}
        if delivery.state in ("sending", "uncertain"):
            return None, {"action": "reconcile", "id": key, "lease": delivery.lease,
                          "message_id": f"{key}@invoiceflow.example.test"}
        backoff = 60 * 2 ** (delivery.attempts - 1) if delivery.attempts else 0
        if delivery.attempts >= 3 or age < timedelta(seconds=backoff):
            return None, {"action": "skip", "state": "retry_limit" if delivery.attempts >= 3 else "backoff"}
    else:
        delivery = Delivery(id=key, scope=scope, kind=kind, recipient=recipient, document_id=document_id,
                            attempts=0)
        session.add(delivery)
    delivery.lease = uuid4().hex
    delivery.state = "sending"
    delivery.attempts += 1
    delivery.updated_at = timestamp(instant)
    return delivery, None


def automation_router():
    router = APIRouter(prefix="/api/automation")
    keys = {scope: os.environ.get(f"INVOICEFLOW_{scope.upper()}_KEY", "") for scope in SCOPES}
    enabled = {scope for scope, key in keys.items() if len(key) >= 32 and list(keys.values()).count(key) == 1}
    inbox = mailbox(os.environ.get("INVOICEFLOW_INBOX", "invoices@example.test"))
    reviewer = mailbox(os.environ.get("INVOICEFLOW_REVIEWER", "reviewer@example.test"))
    recipients = list(dict.fromkeys(mailbox(value) for value in os.environ.get(
        "INVOICEFLOW_REPORT_RECIPIENTS", "management@example.test").split(",")))
    if len(recipients) > 10 or inbox in {reviewer, SENDER, *recipients}:
        raise ValueError("Use a dedicated invoice inbox and at most ten report recipients")
    locale = os.environ.get("INVOICEFLOW_MAIL_LOCALE", "en")
    if locale not in {"en", "ar"}:
        raise ValueError("INVOICEFLOW_MAIL_LOCALE must be en or ar")
    tz = ZoneInfo(os.environ.get("INVOICEFLOW_REPORT_TIMEZONE", "Asia/Damascus"))
    reminder_minutes = int(os.environ.get("INVOICEFLOW_REMINDER_MINUTES", "1440"))
    if not 0 <= reminder_minutes <= 43_200:
        raise ValueError("Invalid reminder delay")
    public_url = os.environ.get("INVOICEFLOW_PUBLIC_URL", "http://127.0.0.1:3000").rstrip("/")
    parsed = urlsplit(public_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
        raise ValueError("INVOICEFLOW_PUBLIC_URL must be a browser-accessible HTTP(S) URL")

    def access(scope, x_invoiceflow_key: Annotated[str, Header()] = ""):
        if scope not in enabled or not hmac.compare_digest(keys[scope].encode(), x_invoiceflow_key.encode()):
            raise HTTPException(401, "automation_unauthorized", headers={"WWW-Authenticate": "APIKey"})
        return scope

    def store_for(request: Request):
        return request.app.state.store

    @router.get("/status")
    def status(store=Depends(store_for)):
        with Session(store.engine) as session:
            workflows = {}
            for scope in SCOPES:
                run = session.scalar(select(AutomationRun).where(AutomationRun.scope == scope)
                                     .order_by(AutomationRun.finished_at.desc()).limit(1))
                workflows[scope] = {"configured": scope in enabled, "last_execution": run.finished_at if run else None,
                                    "outcome": run.outcome if run else None, "counts": run.counts if run else {}}
            recent = session.execute(attachment_rows().order_by(MailAttachment.created_at.desc()).limit(8))
            deliveries = session.scalars(select(Delivery).order_by(Delivery.updated_at.desc()).limit(12)).all()
            outstanding = session.scalar(select(func.count()).select_from(Document)
                                         .where(Document.status.in_(REVIEW_STATUSES)))
            return {"workflows": workflows, "attachments": [attachment_view(*row) for row in recent],
                    "deliveries": [{"kind": row.kind, "state": row.state, "updated_at": row.updated_at,
                                    "document_id": row.document_id} for row in deliveries],
                    "outstanding": outstanding}

    @router.get("/{scope}/config")
    def config(scope=Depends(access)):
        if scope == "ingest":
            return {"inbox": inbox, "sender": SENDER}
        if scope == "report":
            return {"recipients": recipients}
        return {"reminder_minutes": reminder_minutes}

    def require(actual, expected):
        if actual != expected:
            raise HTTPException(403, "automation_scope")

    @router.post("/{scope}/mail")
    def discover(data: Mail, scope=Depends(access), store=Depends(store_for)):
        require(scope, "ingest")
        message_key = digest(data.message_id.strip().strip("<>") or data.mailbox_id)
        with store.write() as session:
            results = []
            for index, part in enumerate(data.attachments or [None]):
                position = index if part else -1
                key = digest(message_key, position)
                saved = session.execute(attachment_rows().where(MailAttachment.id == key)).one_or_none()
                filename = part.filename.replace("\\", "/").rsplit("/", 1)[-1][:255] if part else ""
                size = part.size if part else 0
                checksum = part.sha256 if part else None
                if saved and part:
                    prior, prior_document = saved
                    prior_checksum = prior.sha256 or (prior_document.digest if prior_document else None)
                    if (filename != prior.filename or size != prior.size or
                            (checksum and prior_checksum and checksum != prior_checksum)):
                        key = digest(message_key, position, filename, size, checksum or "")
                        saved = session.execute(attachment_rows().where(MailAttachment.id == key)).one_or_none()
                existing = saved is not None
                if saved:
                    row, document = saved
                    if row.sha256 is None and checksum:
                        row.sha256 = checksum
                else:
                    reason = None
                    if not part:
                        reason = "no_attachment"
                    elif Path(filename).suffix.lower() not in EXTENSIONS:
                        reason = "unsupported_type"
                    elif part.size > MAX_BYTES:
                        reason = "size_limit"
                    elif not part.size:
                        reason = "unreadable"
                    row = MailAttachment(id=key, message_key=message_key, position=position, filename=filename,
                                         size=size, sha256=checksum, reason=reason, created_at=now())
                    session.add(row)
                    document = None
                results.append({**attachment_view(row, document), "existing": existing,
                                "mailbox_id": data.mailbox_id, "part": part.part if part else None})
            return {"attachments": results}

    @router.get("/{scope}/attachments/{key}")
    def attachment(key: HashID, scope=Depends(access), store=Depends(store_for)):
        require(scope, "ingest")
        with Session(store.engine) as session:
            row = session.execute(attachment_rows().where(MailAttachment.id == key)).one_or_none()
            if not row:
                raise HTTPException(404, "attachment_not_found")
            return attachment_view(*row)

    @router.post("/{scope}/attachments/{key}")
    def ingest(key: HashID, file: Annotated[UploadFile, File()], scope=Depends(access), store=Depends(store_for)):
        require(scope, "ingest")
        with Session(store.engine) as session:
            row = session.get(MailAttachment, key)
            if not row:
                raise HTTPException(404, "attachment_not_found")
            if row.reason:
                raise HTTPException(422, row.reason)
            filename, size, checksum = row.filename, row.size, row.sha256
        incoming = Incoming.read(filename, file.file)
        if len(incoming.payload) != size:
            raise HTTPException(422, "attachment_size_mismatch")
        if checksum and incoming.digest != checksum:
            raise HTTPException(422, "attachment_checksum_mismatch")
        try:
            store.upload("Email attachment", "mail:" + key, [incoming])
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        return attachment(key, scope, store)

    @router.get("/{scope}/candidates")
    def candidates(after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100),
                   scope=Depends(access), store=Depends(store_for)):
        require(scope, "review")
        with Session(store.engine) as session:
            rows = session.execute(select(Document.id, Document.review_episode, Document.status).where(
                Document.id > after, Document.status.in_((*REVIEW_STATUSES, "Failed")),
            ).order_by(Document.id).limit(limit)).all()
            return {"items": [{"id": row.id, "episode": row.review_episode, "status": row.status} for row in rows],
                    "next": rows[-1].id if len(rows) == limit else None}

    @router.post("/{scope}/review-claim")
    def claim_review(data: ReviewClaim, scope=Depends(access), store=Depends(store_for)):
        require(scope, "review")
        with store.write() as session:
            row = session.get(Document, data.id)
            if not row or row.status != data.status or row.review_episode != data.episode:
                return {"action": "skip", "state": "changed"}
            kind = "technical" if row.status == "Failed" else "initial"
            key = digest(kind, row.id, row.review_episode)
            initial = session.get(Delivery, key)
            if kind == "initial" and initial and initial.state == "sent":
                if utc() < datetime.fromisoformat(initial.sent_at) + timedelta(minutes=reminder_minutes):
                    return {"action": "skip", "state": "reminder_not_due"}
                kind = "reminder"
                key = digest(kind, row.id, row.review_episode)
            delivery, skipped = claim(session, key, scope, kind, reviewer, row.id)
            if skipped:
                return skipped
            return mail_payload(delivery, review_email(row, kind, public_url, locale))

    @router.post("/{scope}/report-claim")
    def claim_report(data: ReportClaim, scope=Depends(access), store=Depends(store_for)):
        require(scope, "report")
        recipient = data.recipient.strip().lower()
        if recipient not in recipients:
            raise HTTPException(422, "report_recipient_not_configured")
        start, end = period(data, tz)
        key = digest("daily", tz, start, end, recipient, data.regeneration or "")
        with store.write() as session:
            delivery, skipped = claim(session, key, scope, "report_regenerated" if data.regeneration else "report",
                                      recipient)
            if skipped:
                return skipped
            metrics, approved = reporting_snapshot(session, start, end, tz)
            session.flush()
            session.expunge(delivery)
        # Render after the snapshot transaction so export generation does not block the worker.
        try:
            content = report_email(metrics, locale, bool(data.regeneration))
            return {**mail_payload(delivery, content, (f"invoiceflow-{start}.xlsx", export_xlsx(approved))),
                    "metrics": metrics}
        except Exception:
            with store.write() as session:
                row = session.get(Delivery, key)
                if row.lease == delivery.lease and row.state == "sending":
                    row.state = "retry"
                    row.updated_at = now()
            raise

    @router.post("/{scope}/deliveries/{key}")
    def record_delivery(key: HashID, data: DeliveryOutcome, scope=Depends(access), store=Depends(store_for)):
        if scope not in {"review", "report"}:
            raise HTTPException(403, "automation_scope")
        if (data.state == "sent") != bool(data.receipt):
            raise HTTPException(422, "receipt_required_for_sent")
        with store.write() as session:
            delivery = session.get(Delivery, key)
            if not delivery or delivery.scope != scope:
                raise HTTPException(404, "delivery_not_found")
            if delivery.lease != data.lease:
                raise HTTPException(409, "delivery_claim_changed")
            if delivery.state in ("sending", "uncertain") and delivery.state != data.state:
                delivery.state = data.state
                if data.state != "uncertain":
                    delivery.updated_at = now()
                if data.state == "sent":
                    delivery.sent_at = delivery.updated_at
                    delivery.receipt = data.receipt
            return {"state": delivery.state, "kind": delivery.kind}

    @router.get("/{scope}/deliveries/{key}")
    def inspect_delivery(key: HashID, scope=Depends(access), store=Depends(store_for)):
        with Session(store.engine) as session:
            row = session.get(Delivery, key)
            if not row or row.scope != scope:
                raise HTTPException(404, "delivery_not_found")
            return {"id": row.id, "lease": row.lease, "state": row.state,
                    "message_id": f"{row.id}@invoiceflow.example.test", "updated_at": row.updated_at}

    @router.post("/{scope}/deliveries/{key}/recover")
    def recover_delivery(key: HashID, data: DeliveryRecovery, scope=Depends(access), store=Depends(store_for)):
        with store.write() as session:
            row = session.get(Delivery, key)
            if not row or row.scope != scope:
                raise HTTPException(404, "delivery_not_found")
            if row.lease != data.lease or row.state not in {"sending", "uncertain", "retry"}:
                raise HTTPException(409, "delivery_claim_changed")
            if utc() < datetime.fromisoformat(row.updated_at) + timedelta(seconds=90):
                raise HTTPException(409, "delivery_still_in_flight")
            row.updated_at = now()
            if data.receipt:
                row.state = "sent"
                row.sent_at = row.updated_at
                row.receipt = data.receipt
            else:
                row.state = "retry"
                row.attempts = 0
                row.lease = None
            return {"state": row.state}

    @router.post("/{scope}/runs/{run_id}")
    def finish_run(run_id: SafeID, data: RunSummary, scope=Depends(access), store=Depends(store_for)):
        if any(not re.fullmatch(r"[a-zA-Z_]{1,35}", key) for key in data.counts):
            raise HTTPException(422, "invalid_summary_keys")
        with store.write() as session:
            if not session.get(AutomationRun, (scope, run_id)):
                session.add(AutomationRun(scope=scope, id=run_id, finished_at=now(),
                                          counts=data.counts, outcome=data.outcome))
        return {"recorded": True, **data.model_dump()}

    return router
