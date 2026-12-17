"use client";

import {
  ArrowDownToLine, ArrowLeft, ArrowRight, BadgeCheck, CircleAlert, Clock3, Copy,
  FileImage, FileText, Minus, Plus, ScanLine, ShieldAlert,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { api, errorKey, keys, type Detail, type Field, type Invoice, type Status, type Values } from "@/lib/types";
import { Button } from "./ui/button";
import { ErrorText } from "./upload";

const statusIcons = { Pending: Clock3, Review: CircleAlert, Duplicate: Copy, Approved: BadgeCheck, Failed: ShieldAlert };

export function StatusBadge({ status }: { status: Status }) {
  const t = useTranslations("status");
  const Icon = statusIcons[status];
  return <span className={`status-pill status-${status.toLowerCase()}`}><Icon size={13} />{t(status)}</span>;
}

export function ReviewPanel({ invoice, canPrevious, canNext, move, onDirty, onUpdated }: {
  invoice: Invoice;
  canPrevious: boolean;
  canNext: boolean;
  move: (offset: number) => void;
  onDirty: (dirty: boolean) => void;
  onUpdated: (message: "saved" | "approved") => void;
}) {
  const t = useTranslations();
  const locale = useLocale();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [draft, setDraft] = useState<Values | null>(null);
  const [draftVersion, setDraftVersion] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"document" | "fields">("fields");
  const [zoom, setZoom] = useState(100);
  const [aspect, setAspect] = useState<number | null>(null);
  const [canvas, setCanvas] = useState({ width: 0, height: 0 });
  const previewStage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    api<Detail>(`/documents/${invoice.id}`, { signal: controller.signal }).then(setDetail).catch((problem) => {
      if (!controller.signal.aborted) setError(errorKey(problem));
    });
    return () => controller.abort();
  }, [invoice.id, invoice.version]);

  useEffect(() => {
    const stage = previewStage.current;
    if (!stage) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width > 0 && height > 0) setCanvas({ width, height });
    });
    observer.observe(stage);
    return () => observer.disconnect();
  }, []);

  const record = detail ?? invoice;
  const isImage = !/\.pdf$/i.test(record.name);
  const editable = Boolean(detail && !["Pending", "Failed"].includes(record.status));
  const values = draft ?? detail?.inputs ?? {};
  const dirty = draft !== null;
  const previous = locale === "ar" ? ArrowRight : ArrowLeft;
  const next = locale === "ar" ? ArrowLeft : ArrowRight;
  const PreviousIcon = previous;
  const NextIcon = next;
  const fitWidth = aspect && canvas.width ? Math.min(canvas.width, canvas.height * aspect) : null;

  function change(field: Field, value: string) {
    const nextDraft = { ...values, [field]: value };
    const changed = keys.some((key) => (nextDraft[key] ?? "") !== (detail?.inputs[key] ?? ""));
    setDraft(changed ? nextDraft : null);
    setDraftVersion(changed ? draftVersion ?? detail?.version ?? null : null);
    onDirty(changed);
  }

  async function submit(approve: boolean) {
    if (!detail || busy) return;
    setBusy(true);
    setError("");
    try {
      const updated = await api<Detail>(`/documents/${record.id}`, {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ version: draftVersion ?? detail.version, approve, fields: approve ? undefined : values }),
      });
      setDetail(updated);
      setDraft(null);
      setDraftVersion(null);
      onDirty(false);
      onUpdated(approve ? "approved" : "saved");
    } catch (problem) {
      setError(errorKey(problem));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="review-panel panel" aria-label={t("review")}>
      <header className="record-heading">
        <div className="record-identity">
          <span className="record-icon">{isImage ? <FileImage size={20} /> : <FileText size={20} />}</span>
          <div className="record-label">
            <h2><bdi>{record.fields.invoice_number || record.name}</bdi></h2>
            <p><bdi>{record.name}</bdi></p>
          </div>
        </div>
        <div className="record-actions">
          <StatusBadge status={record.status} />
          <div className="record-nav">
            <Button size="icon" type="button" aria-label={t("previous")} disabled={!canPrevious || busy}
              onClick={() => move(-1)}><PreviousIcon size={17} /></Button>
            <Button size="icon" type="button" aria-label={t("next")} disabled={!canNext || busy}
              onClick={() => move(1)}><NextIcon size={17} /></Button>
          </div>
        </div>
      </header>
      <div className="mobile-tabs" role="group" aria-label={t("review")}>
        <button type="button" aria-pressed={tab === "document"} onClick={() => setTab("document")}>{t("document")}</button>
        <button type="button" aria-pressed={tab === "fields"} onClick={() => setTab("fields")}>{t("fields")}</button>
      </div>
      <div className="review-columns">
        <section className={tab === "document" ? "viewer shown" : "viewer"} aria-label={t("document")}>
          <div className="section-bar">
            <span><FileText size={16} />{t("document")}</span>
            {record.preview && <Button asChild size="icon" variant="ghost">
              <a href={`/api/documents/${record.id}/source`} aria-label={t("originalFile")} download>
                <ArrowDownToLine size={17} />
              </a>
            </Button>}
          </div>
          <div className="preview-stage" dir="ltr" ref={previewStage}>
            {record.preview ?
              // The private API streams rendered, bounded images from the local service.
              // eslint-disable-next-line @next/next/no-img-element
              <img src={`/api/documents/${record.id}/preview?batch=${record.batch_id}`} alt={t("previewAlt", { name: record.name })}
                onLoad={(event) => {
                  const image = event.currentTarget;
                  if (image.naturalHeight > 0) setAspect(image.naturalWidth / image.naturalHeight);
                }}
                style={{ width: fitWidth ? `${fitWidth * zoom / 100}px` : `${zoom}%` }} /> :
              <div className="preview-empty"><FileImage size={25} /><p dir={locale === "ar" ? "rtl" : "ltr"}>
                {record.status === "Pending" ? t(`stage.${record.stage}`) : t("noPreview")}
              </p></div>}
          </div>
          {record.preview && <div className="viewer-controls">
            <Button size="icon" variant="ghost" type="button" aria-label={t("zoomOut")} disabled={zoom <= 60}
              onClick={() => setZoom(Math.max(60, zoom - 25))}><Minus size={17} /></Button>
            <output className="zoom-number" dir="ltr">{zoom}%</output>
            <Button size="icon" variant="ghost" type="button" aria-label={t("zoomIn")} disabled={zoom >= 250}
              onClick={() => setZoom(Math.min(250, zoom + 25))}><Plus size={17} /></Button>
            <span className="viewer-divider" />
            <Button size="small" variant="ghost" type="button" onClick={() => setZoom(100)}>{t("fit")}</Button>
          </div>}
        </section>
        <section className={tab === "fields" ? "field-panel shown" : "field-panel"} aria-label={t("fields")}>
          <div className="section-bar">
            <span>{t("fields")}</span>
            {record.method && <span className="method"><ScanLine size={14} />{t(`method.${record.method}`)}</span>}
          </div>
          {error && <p className="notice notice-error" role="alert"><CircleAlert size={16} /><ErrorText code={error} /></p>}
          {editable && detail ? (
            <form className="review-form" onSubmit={(event) => { event.preventDefault(); if (dirty) void submit(false); }}>
              {record.status === "Duplicate" && record.duplicate_of !== null &&
                <p className="notice notice-duplicate"><Copy size={16} />{t("duplicateNote", { id: record.duplicate_of })}</p>}
              {record.status === "Review" && <>
                {!record.layout && <p className="notice notice-info"><CircleAlert size={16} />{t("layoutNote")}</p>}
                {record.errors.length > 0 && <p className="notice notice-error"><CircleAlert size={16} />{t("validationNote")}</p>}
                {record.method === "ocr" && record.errors.length === 0 &&
                  <p className="notice notice-info"><ScanLine size={16} />{t("ocrNote")}</p>}
              </>}
              <div className="field-grid">
                {keys.map((field) => {
                  const input = values[field] ?? "";
                  const initial = detail.original[field] ?? detail.raw_values[field];
                  const issue = record.errors.find((item) => item.field === field);
                  const issueId = `issue-${record.id}-${field}`;
                  const originalId = `original-${record.id}-${field}`;
                  return (
                    <div className={`field-control field-${field}`} key={field}>
                      <label htmlFor={`field-${field}`}>{t(`field.${field}`)}</label>
                      {field === "currency" ? <select id={`field-${field}`} dir="ltr" value={input} disabled={busy}
                        aria-invalid={Boolean(issue)} aria-describedby={issue ? `${originalId} ${issueId}` : originalId}
                        onChange={(event) => change(field, event.target.value)}>
                        <option value="">—</option>
                        {input && !["SAR", "AED"].includes(input) && <option value={input}>{input}</option>}
                        <option value="SAR">SAR</option><option value="AED">AED</option>
                      </select> : <input id={`field-${field}`} dir={field === "supplier" ? "auto" : "ltr"}
                        value={input} disabled={busy} maxLength={256}
                        inputMode={["subtotal", "tax", "total"].includes(field) && !issue ? "decimal" : "text"}
                        placeholder={field === "invoice_date" ? "YYYY-MM-DD" : undefined}
                        aria-invalid={Boolean(issue)} aria-describedby={issue ? `${originalId} ${issueId}` : originalId}
                        onChange={(event) => change(field, event.target.value)} />}
                      <span className="original-value" id={originalId}>{t("original")} <bdi>{initial || t("originalUnavailable")}</bdi></span>
                      {issue && <span className="field-error" id={issueId}><ErrorText code={issue.code} /></span>}
                    </div>
                  );
                })}
              </div>
              {detail.history.length > 0 && <details className="audit">
                <summary>{t("revisionTitle")} <span>{t("revisionCount", { count: detail.history.length })}</span></summary>
                {detail.history.map((revision, index) => <div key={index} className="revision">
                  <time dateTime={revision.at} dir="ltr">{new Date(revision.at).toISOString().slice(0, 16).replace("T", " ")}</time>
                  {revision.changes.map((item) => <div key={item.field}>{t(`field.${item.field}`)} <bdi>{item.before || "—"}</bdi>
                    <span aria-hidden="true"> → </span><bdi>{item.after || "—"}</bdi></div>)}
                </div>)}
              </details>}
              {detail.raw_text && <details className="audit"><summary>{t("rawLabel")}</summary><pre dir="auto">{detail.raw_text}</pre></details>}
              <div className="review-footer">
                {dirty && <span className="muted">{t("editReady")}</span>}
                {record.status === "Approved" && !dirty && <span className="approved-note"><BadgeCheck size={16} />{t("approvedNote")}</span>}
                <div className="review-buttons">
                  <Button type="submit" disabled={!dirty || busy}>{t("save")}</Button>
                  {record.status !== "Approved" && <Button type="button" variant="primary"
                    disabled={dirty || busy || record.errors.length > 0 || record.status === "Duplicate"}
                    onClick={() => { void submit(true); }}><BadgeCheck size={16} />{t("approve")}</Button>}
                </div>
              </div>
            </form>
          ) : <div className="field-placeholder">
            {record.errors.length > 0 ?
              record.errors.map((item) => <p key={item.code} className="notice notice-error"><CircleAlert size={16} /><ErrorText code={item.code} /></p>) :
              <p>{record.status === "Pending" ? t(`stage.${record.stage}`) : t("loading")}</p>}
          </div>}
        </section>
      </div>
    </section>
  );
}
