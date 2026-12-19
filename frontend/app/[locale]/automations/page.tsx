import { ArrowUpRight, FileSpreadsheet, FileStack, Globe2, Inbox, ShieldCheck } from "lucide-react";
import { getTranslations } from "next-intl/server";
import { Button } from "@/components/ui/button";

const scopes = [
  { key: "ingest", icon: Inbox },
  { key: "review", icon: ShieldCheck },
  { key: "report", icon: FileSpreadsheet },
] as const;

type Execution = {
  configured: boolean;
  last_execution: string | null;
  outcome: "success" | "partial" | "failed" | null;
};

type Activity = {
  workflows: Record<(typeof scopes)[number]["key"], Execution>;
  attachments: { id: string; document_id: number | null; status: string; created_at: string }[];
  deliveries: { kind: string; state: string; document_id: number | null; updated_at: string }[];
  outstanding: number;
};

async function activity(): Promise<Activity | null> {
  const base = process.env.INVOICEFLOW_API ?? "http://127.0.0.1:8000";
  try {
    const response = await fetch(new URL("/api/automation/status", base), {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    return response.ok ? response.json() : null;
  } catch {
    return null;
  }
}

async function editorReady() {
  const internal = process.env.INVOICEFLOW_N8N_INTERNAL;
  if (!internal) return false;
  try {
    const result = await fetch(new URL("/healthz/readiness", internal), {
      cache: "no-store",
      signal: AbortSignal.timeout(1500),
    });
    return result.ok;
  } catch {
    return false;
  }
}

export default async function Automations({ params }: PageProps<"/[locale]/automations">) {
  const { locale } = await params;
  const [t, data] = await Promise.all([getTranslations({ locale, namespace: "automations" }), activity()]);
  const configured = data && Object.values(data.workflows).some((item) => item.configured);
  const ready = configured && await editorReady();
  const editor = process.env.INVOICEFLOW_N8N_URL ?? "http://127.0.0.1:5679";
  const format = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
  const timestamp = (value: string) => <time dateTime={value}><bdi>{format.format(new Date(value))} UTC</bdi></time>;
  const state = (key: string) => t.has(`states.${key}`) ? t(`states.${key}`) : key;

  return (
    <main className="automation-page">
      <nav className="automation-top">
        <a href={`/${locale}`} className="automation-nav"><FileStack size={17} />{t("workspace")}</a>
        <Button asChild size="small" variant="outline"><a href={locale === "en" ? "/ar/automations" : "/en/automations"}>
          <Globe2 size={16} /><span lang={locale === "en" ? "ar" : "en"}>{locale === "en" ? "العربية" : "English"}</span>
        </a></Button>
      </nav>
      <header className="automation-heading">
        <div>
          <p className="automation-eyebrow"><bdi dir="ltr">InvoiceFlow / n8n</bdi></p>
          <h1>{t("title")}</h1>
          <p>{t("description")}</p>
        </div>
        {ready && <Button asChild><a href={editor} target="_blank" rel="noreferrer">{t("editor")}<ArrowUpRight size={17} /></a></Button>}
      </header>
      <div className="automation-health" role="status">
        <strong>{!data ? t("error") : !configured ? t("disabled") : ready ? t("ready") : t("unavailable")}</strong>
        {data && <span>{t("outstanding", { count: data.outstanding })}</span>}
      </div>
      {data && <>
        <div className="automation-cards">
          {scopes.map(({ key, icon: Icon }) => {
            const run = data.workflows[key];
            return (
              <article key={key} className="automation-card">
                <div className="automation-card-top"><Icon size={20} /><span>{run.configured ? t("configured") : t("off")}</span></div>
                <h2>{t(`${key}.title`)}</h2>
                <p>{t(`${key}.description`)}</p>
                <div className="automation-run"><span>{run.outcome ? state(run.outcome) : t("noRuns")}</span>
                  {run.last_execution && timestamp(run.last_execution)}</div>
              </article>
            );
          })}
        </div>
        <div className="automation-activity">
          <section className="automation-card">
            <h2>{t("attachments")}</h2>
            {data.attachments.length ? <ul>
              {data.attachments.map(({ id, document_id, status, created_at }) => <li key={id}>
                <span>{document_id ? t("document", { id: document_id }) : t("attachment")}</span>
                <strong>{state(status)}</strong>{timestamp(created_at)}
              </li>)}
            </ul> : <p>{t("noAttachments")}</p>}
          </section>
          <section className="automation-card">
            <h2>{t("deliveries")}</h2>
            {data.deliveries.length ? <ul>
              {data.deliveries.map(({ kind, state: delivery, updated_at, document_id }, index) => (
                <li key={`${updated_at}-${index}`}>
                  <span>{state(kind)}{document_id && <>{" · "}<bdi dir="ltr">#{document_id}</bdi></>}</span>
                  <strong>{state(delivery)}</strong>{timestamp(updated_at)}
                </li>
              ))}
            </ul> : <p>{t("noDeliveries")}</p>}
          </section>
        </div>
      </>}
    </main>
  );
}
