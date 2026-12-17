"use client";

import {
  BadgeCheck, ChevronDown, ChevronRight, CircleAlert, Clock3, Copy, Download,
  FileStack, FileText, FolderOpen, Globe2, Plus, Search, ShieldAlert, UploadCloud, Workflow, X,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorKey, formattedAmount, statuses, type Batch, type BatchInfo, type Status } from "@/lib/types";
import { ReviewPanel, StatusBadge } from "./review";
import { ErrorText, UploadDialog } from "./upload";
import { Button } from "./ui/button";
import { Modal } from "./ui/dialog";

type Filter = "All" | Status;
type Message = "saved" | "approved" | "resetDone";

const cards = [
  { filter: "All", icon: FileStack, tone: "all" },
  { filter: "Approved", icon: BadgeCheck, tone: "approved" },
  { filter: "Review", icon: CircleAlert, tone: "review" },
  { filter: "Duplicate", icon: Copy, tone: "duplicate" },
  { filter: "Failed", icon: ShieldAlert, tone: "failed" },
] as const;

export function Workspace() {
  const t = useTranslations();
  const locale = useLocale();
  const [batches, setBatches] = useState<BatchInfo[]>([]);
  const [active, setActive] = useState<string | null>(null);
  const [snapshot, setSnapshot] = useState<Batch | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [filter, setFilter] = useState<Filter>("All");
  const [search, setSearch] = useState("");
  const [showUpload, setShowUpload] = useState(false);
  const [showReset, setShowReset] = useState(false);
  const [showDiscard, setShowDiscard] = useState(false);
  const [reviewRevision, setReviewRevision] = useState(0);
  const [showExport, setShowExport] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState<Message | "">("");
  const queuedAction = useRef<(() => void) | null>(null);
  const exportControl = useRef<HTMLDivElement>(null);

  const updateBatches = useCallback(async () => {
    const items = await api<BatchInfo[]>("/batches");
    setBatches(items);
    return items;
  }, []);

  useEffect(() => {
    let alive = true;
    api<BatchInfo[]>("/batches").then((items) => {
      if (!alive) return;
      setBatches(items);
      const link = new URLSearchParams(window.location.search);
      const linked = items.find((item) => item.id === link.get("batch"));
      const saved = localStorage.getItem("invoiceflow.batch");
      const target = linked?.id ?? items.find((item) => item.id === saved)?.id ?? items[0]?.id ?? null;
      setActive(target);
      setSelected(Number(linked ? link.get("invoice") : localStorage.getItem("invoiceflow.record")) || null);
    }).catch((problem) => { if (alive) setError(errorKey(problem)); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const batch = await api<Batch>(`/batches/${active}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setSnapshot(batch);
        if (batch.counts.Pending) timer = setTimeout(read, 500);
      } catch (problem) {
        if (!controller.signal.aborted) setError(errorKey(problem));
      }
    }
    void read();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active, refresh]);

  useEffect(() => {
    if (!dirty) return;
    const beforeUnload = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [dirty]);

  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), 3800);
    return () => clearTimeout(timer);
  }, [message]);

  useEffect(() => {
    if (!showExport) return;
    const dismiss = (event: PointerEvent) => {
      if (!exportControl.current?.contains(event.target as Node)) setShowExport(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setShowExport(false);
        exportControl.current?.querySelector("button")?.focus();
      }
    };
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, [showExport]);

  const batch = active && snapshot?.id === active ? snapshot : null;
  const invoiceQuery = search.trim().toLocaleLowerCase(locale);
  const visible = (batch?.documents ?? []).filter((row) =>
    (filter === "All" || row.status === filter) &&
    [row.name, row.fields.supplier, row.fields.invoice_number].some((value) =>
      value?.toLocaleLowerCase(locale).includes(invoiceQuery)));
  const invoice = visible.find((row) => row.id === selected) ??
    ((filter === "All" && !invoiceQuery) ? visible.find((row) => row.status === "Review") : undefined) ??
    visible[0];
  const index = visible.findIndex((row) => row.id === invoice?.id);

  function guard(action: () => void) {
    if (!dirty) {
      action();
      return;
    }
    queuedAction.current = action;
    setShowDiscard(true);
  }

  function discard() {
    setShowDiscard(false);
    setDirty(false);
    setReviewRevision((value) => value + 1);
    queuedAction.current?.();
    queuedAction.current = null;
  }

  function selectRecord(id: number) {
    if (invoice?.id === id) return;
    guard(() => {
      setSelected(id);
      localStorage.setItem("invoiceflow.record", String(id));
    });
  }

  function openBatch(id: string | null) {
    setActive(id);
    setSearch("");
    setFilter("All");
    setSelected(null);
    setError("");
    if (id) localStorage.setItem("invoiceflow.batch", id);
    else localStorage.removeItem("invoiceflow.batch");
    localStorage.removeItem("invoiceflow.record");
  }

  async function seed() {
    setBusy(true);
    setError("");
    try {
      const item = await api<{ id: string }>("/demo", { method: "POST" });
      await updateBatches();
      openBatch(item.id);
      setRefresh((value) => value + 1);
    } catch (problem) {
      setError(errorKey(problem));
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    setBusy(true);
    setError("");
    try {
      await api("/demo", { method: "DELETE" });
      const remaining = await updateBatches();
      if (!remaining.some((item) => item.id === active)) openBatch(remaining[0]?.id ?? null);
      setShowReset(false);
      setMessage("resetDone");
      setRefresh((value) => value + 1);
    } catch (problem) {
      setError(errorKey(problem));
      setShowReset(false);
    } finally {
      setBusy(false);
    }
  }

  function uploaded(id: string) {
    setShowUpload(false);
    openBatch(id);
    void updateBatches().catch((problem) => setError(errorKey(problem)));
  }

  const batchName = (item: Pick<BatchInfo, "demo" | "name">) => item.demo ? t("demoBatch") : item.name;
  const demo = batches.find((item) => item.demo);
  const activeInfo = batch ?? batches.find((item) => item.id === active);
  const canExport = Boolean(batch?.counts.Approved);

  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href={`/${locale}`} onClick={(event) => {
          event.preventDefault(); guard(() => openBatch(batches[0]?.id ?? null));
        }}>
          <span className="brand-icon"><FileStack size={21} strokeWidth={2.2} /></span>
          <span dir="ltr">Invoice<span>Flow</span></span>
        </a>
        <div className="desktop-nav">
          <div className="nav-heading">{t("workspace")}</div>
          <div className="nav-current"><FolderOpen size={18} />{t("review")}</div>
        </div>
        <div className="batch-navigation">
          <div className="nav-heading">
            <label htmlFor="mobile-batches">{t("batches")}</label>
            <Button size="icon" variant="ghost" aria-label={t("newBatch")} type="button" onClick={() => guard(() => setShowUpload(true))}>
              <Plus size={16} />
            </Button>
          </div>
          <div className="batch-nav-list">
            {!batches.length && <span className="nav-empty">{t("noBatches")}</span>}
            {batches.map((item) => <button key={item.id} type="button" aria-current={active === item.id ? "page" : undefined}
              onClick={() => { if (active !== item.id) guard(() => openBatch(item.id)); }}>
              <FileStack size={16} /><bdi>{batchName(item)}</bdi><span>{item.count}</span>
            </button>)}
          </div>
          <select id="mobile-batches" aria-label={t("batches")} value={active ?? ""} onChange={(event) => {
            const id = event.target.value;
            guard(() => openBatch(id || null));
          }}>
            {!active && <option value="">{t("noBatches")}</option>}
            {batches.map((item) => <option key={item.id} value={item.id}>{batchName(item)}</option>)}
          </select>
        </div>
        <div className="sidebar-bottom">
          {demo ? <button type="button" onClick={() => guard(() => setShowReset(true))}><Copy size={16} />{t("resetDemo")}</button> :
            <button type="button" disabled={busy || loading} onClick={() => guard(() => { void seed(); })}>
              <FileStack size={16} />{t("loadDemo")}
            </button>}
        </div>
      </aside>

      <main className="main">
        <div className="topbar">
          <div className="breadcrumbs">
            <span>{t("workspace")}</span><ChevronRight size={14} className="directional" />
            <strong>{t("review")}</strong>
            <a className="automation-nav" href={`/${locale}/automations`} onClick={(event) => {
              if (!dirty) return;
              event.preventDefault();
              const href = event.currentTarget.href;
              guard(() => setTimeout(() => { location.href = href; }, 0));
            }}><Workflow size={15} />{t("automations.title")}</a>
          </div>
          <Button asChild size="small" variant="outline" className="language-toggle">
            <a href={locale === "en" ? "/ar" : "/en"} onClick={(event) => {
              if (dirty) {
                event.preventDefault();
                const href = event.currentTarget.href;
                guard(() => {
                  setDirty(false);
                  // The confirmed discard makes the unload prompt redundant.
                  setTimeout(() => { location.href = href; }, 0);
                });
              }
            }}>
              <Globe2 size={16} /><span lang={locale === "en" ? "ar" : "en"}>{locale === "en" ? "العربية" : "English"}</span>
            </a>
          </Button>
        </div>
        <div className="main-content">
          <header className="page-heading">
            <div>
              <h1>{t("review")}</h1>
              <p>{t("description")}</p>
            </div>
            <div className="page-actions">
              <div className="export-control" ref={exportControl}>
                <Button type="button" disabled={!canExport} aria-expanded={showExport} onClick={() => setShowExport(!showExport)}>
                  <Download size={17} />{t("exportXlsx")}<ChevronDown size={14} />
                </Button>
                {showExport && batch && <div className="export-menu">
                  {(["xlsx", "csv"] as const).map((format) => <a key={format}
                    href={`/api/batches/${batch.id}/export/${format}`} download onClick={() => setShowExport(false)}>
                    <Download size={15} />{t(format === "csv" ? "exportCsv" : "exportXlsx")}
                  </a>)}
                </div>}
              </div>
              <Button variant="primary" type="button" onClick={() => guard(() => setShowUpload(true))}>
                <Plus size={19} />{t("newBatch")}
              </Button>
            </div>
          </header>

          {error && <p className="notice notice-error global-notice" role="alert">
            <CircleAlert size={17} /><ErrorText code={error} />
            <Button variant="ghost" size="icon" aria-label={t("close")} type="button" onClick={() => setError("")}><X size={15} /></Button>
          </p>}

          {batch ? (
            <>
              <div className="batch-title">
                <div><FolderOpen size={17} /><h2><bdi>{batchName(batch)}</bdi></h2>
                  <span className="batch-count">{t("count", { count: batch.documents.length })}</span></div>
                {batch.counts.Pending > 0 && <span className="processing" role="status"><Clock3 size={15} />
                  {t("pendingCount", { count: batch.counts.Pending })}</span>}
              </div>
              <div className="metrics" aria-label={t("batch")}>
                {cards.map(({ filter: state, icon: Icon, tone }) => (
                  <button className={`metric metric-${tone}`} key={state} type="button" aria-pressed={filter === state}
                    onClick={() => { if (state !== filter) guard(() => setFilter(state)); }}>
                    <span className="metric-icon"><Icon size={18} /></span>
                    <div className="metric-text"><span>{state === "All" ? t("all") : t(`status.${state}`)}</span>
                      <strong data-testid={`count-${state}`}>{state === "All" ? batch.documents.length : batch.counts[state]}</strong></div>
                  </button>
                ))}
              </div>
              <div className="work-area">
                <section className="queue panel" aria-label={t("queue")}>
                  <div className="queue-heading"><h2>{t("queue")}</h2><span className="batch-count">{visible.length}</span></div>
                  <div className="queue-tools">
                    <label className="search-control"><Search size={16} />
                      <input aria-label={t("search")} placeholder={t("search")} value={search}
                        onChange={(event) => { const query = event.target.value; guard(() => setSearch(query)); }} />
                    </label>
                    <select aria-label={t("filter")} value={filter} onChange={(event) => {
                      const value = event.target.value as Filter;
                      guard(() => setFilter(value));
                    }}>
                      <option value="All">{t("all")}</option>
                      {statuses.map((status) => <option key={status} value={status}>{t(`status.${status}`)}</option>)}
                    </select>
                  </div>
                  {visible.length ? <ul className="invoice-list">
                    {visible.map((row) => <li key={row.id}><button type="button"
                      aria-current={invoice?.id === row.id ? "true" : undefined} onClick={() => selectRecord(row.id)}>
                      <span className="queue-file-icon"><FileText size={17} /></span>
                      <span className="queue-record">
                        <bdi>{row.fields.invoice_number || row.name}</bdi>
                        {row.fields.supplier && <bdi className="queue-supplier">{row.fields.supplier}</bdi>}
                        {row.status === "Pending" ?
                          <span className="stage"><span />{t(`stage.${row.stage}`)}</span> : <StatusBadge status={row.status} />}
                      </span>
                    </button></li>)}
                  </ul> : <p className="empty-filter">{t("emptyFilter")}</p>}
                  <div className="totals">
                    <span>{t("approvedTotals")}</span>
                    {(["SAR", "AED"] as const).map((currency) => <div key={currency}>
                      <bdi>{currency}</bdi><strong dir="ltr" data-testid={`total-${currency}`}>{formattedAmount(batch.totals[currency])}</strong>
                    </div>)}
                  </div>
                </section>
                {invoice ? <ReviewPanel key={`${invoice.id}-${reviewRevision}`} invoice={invoice} canPrevious={index > 0}
                  canNext={index < visible.length - 1} move={(offset) => {
                    const target = visible[index + offset];
                    if (target) selectRecord(target.id);
                  }} onDirty={setDirty} onUpdated={(text) => {
                    setMessage(text);
                    setRefresh((value) => value + 1);
                  }} /> :
                  <div className="panel empty-selection"><FileText size={29} /><p>{t("noSelection")}</p></div>}
              </div>
            </>
          ) : (
            <section className="empty-workspace panel">
              <div className="empty-icon">{loading || activeInfo ? <Clock3 size={32} /> : <UploadCloud size={35} />}</div>
              {loading || activeInfo ? <h2>{t("loading")}</h2> : <>
                <h2>{t("emptyTitle")}</h2>
                <p>{t("emptyDescription")}</p>
                <div className="empty-actions">
                  <Button variant="primary" type="button" onClick={() => setShowUpload(true)}>
                    <Plus size={18} />{t("newBatch")}
                  </Button>
                  <Button type="button" disabled={busy} onClick={() => { void seed(); }}>
                    <FileStack size={17} />{t("loadDemo")}
                  </Button>
                </div>
              </>}
            </section>
          )}
          {message && <div className="toast" role="status"><BadgeCheck size={19} />{t(message)}</div>}
        </div>
      </main>

      <UploadDialog open={showUpload} onClose={() => setShowUpload(false)} onUploaded={uploaded} />
      <Modal open={showReset} onOpenChange={setShowReset} title={t("resetTitle")} description={t("resetDescription")}>
        <div className="dialog-actions">
          <Button type="button" onClick={() => setShowReset(false)}>{t("cancel")}</Button>
          <Button variant="danger" type="button" disabled={busy} onClick={() => { void reset(); }}>{t("resetDemo")}</Button>
        </div>
      </Modal>
      <Modal open={showDiscard} onOpenChange={setShowDiscard} title={t("discardTitle")} description={t("discardDescription")}>
        <div className="dialog-actions">
          <Button type="button" onClick={() => setShowDiscard(false)}>{t("cancel")}</Button>
          <Button variant="danger" type="button" onClick={discard}>{t("discard")}</Button>
        </div>
      </Modal>
    </div>
  );
}
