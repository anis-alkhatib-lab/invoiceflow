import hashlib
import logging
import shutil
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from sqlalchemy import ForeignKey, create_engine, event, func, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship
from sqlalchemy.types import JSON

from .extract import EXTENSIONS, MAX_BYTES, DocumentError, extract
from .rules import FIELDS, INVALID_SHEET_TEXT, duplicate_key, issue, validate

LOGGER = logging.getLogger(__name__)
STATUSES = ("Pending", "Review", "Duplicate", "Approved", "Failed")


def now():
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    pass


class Batch(Base):
    __tablename__ = "batches"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    created_at: Mapped[str]
    request_key: Mapped[str] = mapped_column(unique=True)
    request_hash: Mapped[str]
    demo: Mapped[bool] = mapped_column(default=False)
    documents: Mapped[list["Document"]] = relationship(
        cascade="all, delete-orphan", order_by="Document.id",
    )


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("batches.id", ondelete="CASCADE"), index=True)
    name: Mapped[str]
    digest: Mapped[str]
    storage: Mapped[str]
    status: Mapped[str] = mapped_column(default="Pending")
    stage: Mapped[str] = mapped_column(default="queued")
    version: Mapped[int] = mapped_column(default=0)
    method: Mapped[str | None]
    layout: Mapped[str | None]
    raw_text: Mapped[str] = mapped_column(default="")
    raw_values: Mapped[dict] = mapped_column(JSON, default=dict)
    original: Mapped[dict] = mapped_column(JSON, default=dict)
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    fields: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    history: Mapped[list] = mapped_column(JSON, default=list)
    confirmed: Mapped[bool] = mapped_column(default=False)
    duplicate_of: Mapped[int | None]
    processing_ms: Mapped[int | None]
    approved_at: Mapped[str | None] = mapped_column(index=True)
    review_episode: Mapped[int] = mapped_column(default=0)


class DocumentSequence(Base):
    __tablename__ = "document_sequence"
    id: Mapped[int] = mapped_column(primary_key=True)
    last_id: Mapped[int]


class Conflict(Exception):
    pass


@dataclass(frozen=True)
class Incoming:
    name: str
    payload: bytes
    digest: str

    @classmethod
    def read(cls, name, stream):
        payload = stream.read(MAX_BYTES + 1)
        digest = hashlib.sha256(payload)
        if len(payload) > MAX_BYTES:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        return cls(name, payload, digest.hexdigest())


def view(row, root, *, details=False):
    data = {key: getattr(row, key) for key in (
        "id", "batch_id", "name", "digest", "status", "stage", "version", "method",
        "layout", "fields", "errors", "duplicate_of", "processing_ms",
    )}
    data["preview"] = (root / row.batch_id / f"{row.storage}.png").is_file()
    if details:
        data.update(raw_text=row.raw_text, raw_values=row.raw_values, original=row.original,
                    inputs=row.inputs, history=row.history)
    return data


def summary(rows):
    counts = dict.fromkeys(STATUSES, 0)
    totals = {"SAR": Decimal(0), "AED": Decimal(0)}
    for row in rows:
        counts[row.status] += 1
        if row.status == "Approved":
            totals[row.fields["currency"]] += Decimal(row.fields["total"])
    return {"counts": counts, "totals": {key: format(amount, ".2f") for key, amount in totals.items()}}


REVIEW_STATUSES = ("Review", "Duplicate")


def reconcile(session, rekeyed_id=None):
    """Allocate one eligible row per file hash and per normalized invoice identity."""
    rows = session.scalars(select(Document).where(Document.method.is_not(None)).order_by(Document.id)).all()
    hashes = {}
    unique = []
    outcomes = {}
    for row in rows:
        owner = hashes.setdefault(row.digest, row.id)
        if owner == row.id:
            unique.append(row)
        else:
            outcomes[row.id] = ("Duplicate", owner)

    identities = {}
    for row in sorted(unique, key=lambda row: (
        row.id == rekeyed_id, row.status != "Approved", row.status == "Duplicate", row.id,
    )):
        key = duplicate_key(row.fields)
        owner = identities.setdefault(key, row.id) if key else row.id
        if owner != row.id:
            outcomes[row.id] = ("Duplicate", owner)
        else:
            outcomes[row.id] = ("Approved" if row.confirmed and not row.errors else "Review", None)
    for row in rows:
        status, owner = outcomes[row.id]
        if (row.status, row.duplicate_of) != (status, owner):
            if status in REVIEW_STATUSES and row.status not in REVIEW_STATUSES:
                row.review_episode += 1
            if status != row.status:
                row.approved_at = now() if status == "Approved" else None
            row.status, row.duplicate_of = status, owner
            row.version += 1
        if status == "Duplicate":
            row.confirmed = False


class Store:
    def __init__(self, data):
        data.mkdir(parents=True, exist_ok=True)
        self.files = data / "documents"
        self.files.mkdir(exist_ok=True)
        self.engine = create_engine(f"sqlite:///{(data / 'invoices.sqlite3').as_posix()}")
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.worker = threading.Thread(target=self.work, name="invoiceflow-worker")

        @event.listens_for(self.engine, "connect")
        def configure(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=10000")

        with self.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        Base.metadata.create_all(self.engine)
        with self.write() as session:
            columns = {row.name for row in session.execute(text("PRAGMA table_info(documents)"))}
            if "approved_at" not in columns:
                session.execute(text("ALTER TABLE documents ADD COLUMN approved_at VARCHAR"))
                session.execute(text("CREATE INDEX ix_documents_approved_at ON documents (approved_at)"))
            if "review_episode" not in columns:
                session.execute(text("ALTER TABLE documents ADD COLUMN review_episode INTEGER NOT NULL DEFAULT 0"))
                session.execute(text("UPDATE documents SET review_episode = 1 WHERE status IN ('Review', 'Duplicate')"))
            attachment_columns = {row.name for row in session.execute(text("PRAGMA table_info(automation_attachments)"))}
            if attachment_columns and "sha256" not in attachment_columns:
                session.execute(text("ALTER TABLE automation_attachments ADD COLUMN sha256 VARCHAR"))
            if session.get(DocumentSequence, 1) is None:
                last_id = session.scalar(select(func.max(Document.id))) or 0
                session.add(DocumentSequence(id=1, last_id=last_id))

    @contextmanager
    def write(self):
        with Session(self.engine) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            yield session
            session.commit()

    def recover(self):
        with self.write() as session:
            for row in session.scalars(select(Document).where(Document.status == "Pending")):
                row.stage = "queued"
            for row in session.scalars(select(Document).where(Document.status == "Approved")):
                if any(INVALID_SHEET_TEXT.search(value) for value in row.fields.values()):
                    row.fields, row.errors = validate(row.inputs)
                    row.confirmed = False
                    row.status = "Review"
                    row.approved_at = None
                    row.review_episode += 1
                    row.version += 1
            session.flush()
            reconcile(session)
            batches = set(session.scalars(select(Batch.id)))
        for item in self.files.iterdir():
            if item.is_dir() and item.name not in batches:
                shutil.rmtree(item)

    def upload(self, name, request_key, files, *, demo=False):
        fingerprint = hashlib.sha256()
        fingerprint.update(name.encode() + b"\x00")
        prepared = []
        for file in files:
            filename = file.name.replace("\\", "/").rsplit("/", 1)[-1][:255] or "document"
            fingerprint.update(filename.encode("utf-8") + b"\x00" + bytes.fromhex(file.digest))
            prepared.append((filename, file.payload, file.digest))
        signature = fingerprint.hexdigest()
        folder = None
        try:
            with self.write() as session:
                existing = session.scalar(select(Batch).where(Batch.request_key == request_key))
                if existing:
                    if existing.request_hash != signature:
                        raise Conflict("request_conflict")
                    return existing.id
                batch_id = uuid4().hex
                folder = self.files / batch_id
                folder.mkdir()
                batch = Batch(id=batch_id, name=name, request_key=request_key,
                              request_hash=signature, created_at=now(), demo=demo)
                sequence = session.get(DocumentSequence, 1)
                for filename, payload, digest in prepared:
                    sequence.last_id += 1
                    extension = Path(filename).suffix.lower()
                    reason = None
                    if not payload:
                        reason = "unreadable"
                    elif len(payload) > MAX_BYTES:
                        reason = "size_limit"
                    elif extension not in EXTENSIONS:
                        reason = "unsupported_type"
                    unique_name = uuid4().hex
                    if not reason:
                        (folder / f"{unique_name}.source").write_bytes(payload)
                    batch.documents.append(Document(
                        id=sequence.last_id, name=filename, digest=digest, storage=unique_name,
                        status="Failed" if reason else "Pending",
                        stage="done" if reason else "queued",
                        errors=[issue(reason)] if reason else [],
                    ))
                session.add(batch)
        except Exception:
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        self.wake.set()
        return batch_id

    def reset_demo(self):
        with self.write() as session:
            batches = session.scalars(select(Batch).where(Batch.demo.is_(True))).all()
            ids = [batch.id for batch in batches]
            for batch in batches:
                session.delete(batch)
            session.flush()
            reconcile(session)
        for batch_id in ids:
            shutil.rmtree(self.files / batch_id, ignore_errors=True)
        return len(ids)

    def update(self, row_id, inputs, version, approve):
        with self.write() as session:
            row = session.get(Document, row_id)
            if row is None:
                return None
            if row.version != version:
                raise Conflict("stale_record")
            if row.status in {"Pending", "Failed"}:
                raise Conflict("not_editable")
            rekeyed_id = None
            if inputs is not None:
                cleaned = {key: inputs.get(key, row.inputs.get(key)) for key in FIELDS}
                changes = [{"field": key, "before": row.inputs.get(key), "after": cleaned[key]}
                           for key in FIELDS if (row.inputs.get(key) or "") != (cleaned[key] or "")]
                if changes:
                    old_key = duplicate_key(row.fields)
                    row.history = [*row.history, {"at": now(), "changes": changes}]
                    row.inputs = cleaned
                    row.fields, row.errors = validate(cleaned)
                    if duplicate_key(row.fields) != old_key:
                        rekeyed_id = row.id
                    row.confirmed = False
                    row.version += 1
            session.flush()
            reconcile(session, rekeyed_id)
            if approve:
                if row.errors or row.status == "Duplicate":
                    raise Conflict("approval_blocked")
                row.confirmed = True
                reconcile(session)
            return view(row, self.files, details=True)

    def work(self):
        while not self.stopping.is_set():
            try:
                if not self.process_one():
                    self.wake.wait(0.5)
                    self.wake.clear()
            except Exception:
                LOGGER.exception("Worker transaction failed")
                self.stopping.wait(1)

    def process_one(self):
        with self.write() as session:
            row = session.scalar(select(Document).where(Document.status == "Pending").order_by(Document.id).limit(1))
            if row is None:
                return False
            row.stage = "processing"
            row_id = row.id
            folder = self.files / row.batch_id
            source = folder / f"{row.storage}.source"
            preview = folder / f"{row.storage}.png"
            temporary = folder / f"{row.storage}.tmp.png"
            extension = Path(row.name).suffix.lower()

        start = time.monotonic()
        result = None
        error = None
        try:
            result = extract(source, temporary, extension)
        except DocumentError as exc:
            error = str(exc)
        except Exception:
            LOGGER.exception("Unexpected extraction error for document %s", row_id)
            error = "unreadable"

        with self.write() as session:
            row = session.get(Document, row_id)
            if row is None:
                temporary.unlink(missing_ok=True)
                return True
            if temporary.exists():
                temporary.replace(preview)
            row.processing_ms = round((time.monotonic() - start) * 1000)
            row.stage = "done"
            row.version += 1
            if result is None:
                row.errors = [issue(error)]
                row.status = "Failed"
            else:
                row.method = result.method
                row.layout = result.layout
                row.raw_text = result.raw_text
                row.raw_values = result.values
                row.fields, row.errors = validate(result.values)
                row.inputs = {key: row.fields[key] or result.values.get(key) for key in FIELDS}
                row.original = row.fields
                row.confirmed = row.method == "text" and bool(row.layout) and not row.errors
                session.flush()
                reconcile(session)
        return True
