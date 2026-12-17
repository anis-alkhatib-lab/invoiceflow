import os
from io import BytesIO
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote
from typing import Annotated
from zipfile import ZipFile

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from filelock import FileLock
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from .automation import automation_router
from .exports import export_csv, export_xlsx
from .extract import languages
from .store import Batch, Conflict, Document, Incoming, Store, summary, view

Value = Annotated[str, StringConstraints(max_length=256)]


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supplier: Value | None = None
    invoice_number: Value | None = None
    invoice_date: Value | None = None
    currency: Value | None = None
    subtotal: Value | None = None
    tax: Value | None = None
    total: Value | None = None


class Update(BaseModel):
    version: int = Field(ge=0)
    fields: Correction | None = None
    approve: bool = False


def create_app(data=None, demo_zip=None):
    data = Path(data or os.environ.get("INVOICEFLOW_DATA", "data")).resolve()
    demo_zip = Path(demo_zip or os.environ.get("INVOICEFLOW_DEMO", "../fixtures/demo.zip"))

    @asynccontextmanager
    async def lifespan(app):
        data.mkdir(parents=True, exist_ok=True)
        with FileLock(data / "worker.lock", timeout=0):
            if not {"ara", "eng"} <= languages():
                raise RuntimeError("Tesseract requires the ara and eng language packs")
            store = app.state.store = Store(data)
            store.recover()
            store.worker.start()
            try:
                yield
            finally:
                store.stopping.set()
                store.wake.set()
                store.worker.join()
                store.engine.dispose()

    app = FastAPI(title="InvoiceFlow", lifespan=lifespan)
    app.include_router(automation_router())

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/api/batches")
    def batches(request: Request):
        store = request.app.state.store
        with Session(store.engine) as session:
            rows = session.scalars(select(Batch).order_by(Batch.created_at.desc())).all()
            return [{"id": row.id, "name": row.name, "created_at": row.created_at, "demo": row.demo,
                     "count": len(row.documents)} for row in rows]

    @app.get("/api/batches/{batch_id}")
    def batch(batch_id: str, request: Request):
        store = request.app.state.store
        with Session(store.engine) as session:
            row = session.get(Batch, batch_id)
            if not row:
                raise HTTPException(404, "not_found")
            return {"id": row.id, "name": row.name, "demo": row.demo, **summary(row.documents),
                    "documents": [view(document, store.files) for document in row.documents]}

    @app.post("/api/batches", status_code=201)
    def upload(
        request: Request,
        files: Annotated[list[UploadFile], File()],
        request_key: Annotated[str, Form(min_length=12, max_length=100)],
        name: Annotated[str, Form(max_length=100)] = "Invoice batch",
    ):
        if not 1 <= len(files) <= 30:
            raise HTTPException(400, "file_count")
        if request_key.startswith(("demo:", "mail:")):
            raise HTTPException(400, "request_conflict")
        payloads = [Incoming.read(file.filename or "document", file.file) for file in files]
        try:
            return {"id": request.app.state.store.upload(name.strip() or "Invoice batch", request_key, payloads)}
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/demo", status_code=201)
    def seed(request: Request):
        if not demo_zip.is_file():
            raise HTTPException(404, "demo_missing")
        with ZipFile(demo_zip) as archive:
            files = [Incoming.read(entry.filename, BytesIO(archive.read(entry)))
                     for entry in archive.infolist() if not entry.is_dir()]
        return {"id": request.app.state.store.upload("Demo batch", "demo:fixtures", files, demo=True)}

    @app.delete("/api/demo")
    def reset(request: Request):
        return {"removed": request.app.state.store.reset_demo()}

    @app.get("/api/documents/{row_id}")
    def document(row_id: int, request: Request):
        store = request.app.state.store
        with Session(store.engine) as session:
            row = session.get(Document, row_id)
            if not row:
                raise HTTPException(404, "not_found")
            return view(row, store.files, details=True)

    @app.patch("/api/documents/{row_id}")
    def edit(row_id: int, update: Update, request: Request):
        try:
            result = request.app.state.store.update(
                row_id, update.fields.model_dump(exclude_unset=True) if update.fields else None,
                update.version, update.approve,
            )
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        if result is None:
            raise HTTPException(404, "not_found")
        return result

    @app.get("/api/documents/{row_id}/source")
    @app.get("/api/documents/{row_id}/preview")
    def source(row_id: int, request: Request):
        store = request.app.state.store
        preview = request.url.path.endswith("/preview")
        with Session(store.engine) as session:
            row = session.get(Document, row_id)
            if not row:
                raise HTTPException(404, "not_found")
            extension = "png" if preview else "source"
            path = store.files / row.batch_id / f"{row.storage}.{extension}"
            if not path.is_file():
                raise HTTPException(404, "not_found")
            try:
                payload = path.read_bytes()
            except FileNotFoundError as exc:
                raise HTTPException(404, "not_found") from exc
            if preview:
                return Response(payload, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})
            return Response(payload, media_type="application/octet-stream", headers={
                "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row.name, safe="")
            })

    @app.get("/api/batches/{batch_id}/export/{format}")
    def export(batch_id: str, format: str, request: Request):
        if format not in ("csv", "xlsx"):
            raise HTTPException(404, "not_found")
        store = request.app.state.store
        with Session(store.engine) as session:
            if not session.get(Batch, batch_id):
                raise HTTPException(404, "not_found")
            records = list(session.scalars(select(Document.fields).where(
                Document.batch_id == batch_id, Document.status == "Approved",
            ).order_by(Document.id)))
        payload = export_csv(records) if format == "csv" else export_xlsx(records)
        media_type = ("text/csv; charset=utf-8" if format == "csv" else
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return Response(payload, media_type=media_type, headers={
            "Content-Disposition": f'attachment; filename="invoiceflow-{batch_id[:8]}.{format}"'
        })

    return app


app = create_app()

