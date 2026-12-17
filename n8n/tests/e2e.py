"""Run a real SMTP → n8n → InvoiceFlow → Mailpit acceptance test on an empty demo project."""
import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from build_workflows import IDS
from local import KEYS, ROOT, cli_export, cli_input, import_workflows, publish, recover, settings, workflows


def get(url, path, *, key=None, data=None, method=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-InvoiceFlow-Key"] = key
    body = json.dumps(data).encode() if data is not None else None
    with urlopen(Request(url + path, headers=headers, data=body, method=method), timeout=20) as result:
        return json.load(result)


def poll(operation, predicate, *, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = operation()
            if predicate(result):
                return result
        except (OSError, HTTPError):
            pass
        time.sleep(1)
    raise AssertionError(f"Timed out waiting for {operation.__name__}")


def execute(compose, scope, *, failure=False):
    broker = 30_000 + secrets.randbelow(25_000)
    command = compose + ["exec", "-T", "-e", f"N8N_RUNNERS_BROKER_PORT={broker}", "n8n", "n8n", "execute",
                         f"--id={IDS[scope]}", "--rawOutput"]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=220, encoding="utf-8")
    if bool(result.returncode) != failure:
        if result.stderr:
            print(result.stderr.splitlines()[-1], file=sys.stderr)
        raise AssertionError(f"Unexpected n8n exit status for {scope}: {result.returncode}")


def parallel_runs(compose, config, scope):
    if "INVOICEFLOW_N8N_BROWSER_STATE" in os.environ or "INVOICEFLOW_N8N_OWNER_FILE" in os.environ:
        env = {**os.environ, "INVOICEFLOW_N8N_URL": "http://127.0.0.1:" + config.get("N8N_PORT", "5679")}
        subprocess.run(["node", str(SCRIPTS / "trigger.mjs"), scope, "2"], cwd=ROOT, env=env,
                       check=True, timeout=220)
        return
    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(lambda _: execute(compose, scope), range(2)))


def verify_excel(compose, mail_id, start, end, rows, locale):
    script = (Path(__file__).parent / "verify_workbook.py").read_text(encoding="utf-8")
    command = compose + ["exec", "-T", "api", "python", "-", mail_id, start, end, str(rows), locale]
    subprocess.run(command, cwd=ROOT, input=script, text=True, encoding="utf-8", check=True, timeout=40)


def test_all(compose, config, *, restart=False, schedule=False, delivery_failure=False):
    api = "http://127.0.0.1:" + config.get("API_PORT", "8000")
    mail = "http://127.0.0.1:" + config.get("MAILPIT_WEB_PORT", "8026")
    inbox = config.get("INVOICEFLOW_INBOX", "invoices@example.test")
    reviewer = config.get("INVOICEFLOW_REVIEWER", "reviewer@example.test")
    recipients = config.get("INVOICEFLOW_REPORT_RECIPIENTS", "management@example.test").split(",")
    assert len(recipients) == 1, "Use a single report recipient in the acceptance project"
    recipient = recipients[0].strip()
    locale = config.get("INVOICEFLOW_MAIL_LOCALE", "en")
    assert not get(api, "/api/batches"), "Use a fresh dedicated InvoiceFlow project"
    assert not get(mail, "/api/v1/messages")["count"], "Use a fresh dedicated Mailpit inbox"

    def documents():
        batches = get(api, "/api/batches")
        return [row for batch in batches for row in get(api, f"/api/batches/{batch['id']}")["documents"]]

    def search(query):
        return get(mail, "/api/v1/search?" + urlencode({"query": query, "limit": 100}))["messages"] or []

    def sent_to(destination):
        return search(f"to:{destination} from:automation@example.test")

    integration_script = (ROOT / "n8n/examples/send_demo.py").read_text(encoding="utf-8")
    smtp = compose + ["exec", "-T", "api", "python", "-", "--host", "mailpit", "--port", "1025", "--to", inbox, "--replay"]
    subprocess.run(smtp, cwd=ROOT, input=integration_script, text=True, encoding="utf-8", check=True, timeout=30)
    assert len(search(f"to:{inbox}")) == 6
    parallel_runs(compose, config, "ingest")
    rows = poll(documents, lambda values: len(values) == 7 and all(row["status"] != "Pending" for row in values))
    assert Counter(row["status"] for row in rows) == {"Approved": 2, "Review": 3, "Duplicate": 1, "Failed": 1}, rows
    assert {row["method"] for row in rows if row["name"].endswith((".png", ".jpg"))} == {"ocr"}
    assert any(not row["fields"]["supplier"].isascii() for row in rows if row["status"] == "Approved")
    execute(compose, "ingest")
    assert {row["id"] for row in documents()} == {row["id"] for row in rows}
    ledger = get(api, "/api/automation/status")["workflows"]["ingest"]["counts"]
    assert ledger.get("previously_processed") == 7 and ledger.get("unsupported_type") == 1 and ledger.get("no_attachment") == 1
    print("SMTP replay and concurrent ingestion retained exactly seven document rows.")

    parallel_runs(compose, config, "review")
    alerts = poll(lambda: sent_to(reviewer), lambda values: len(values) >= 5)
    assert len(alerts) == 5
    details = [get(mail, f"/api/v1/message/{item['ID']}") for item in alerts]
    assert all(f'dir="{"rtl" if locale == "ar" else "ltr"}"' in message["HTML"] for message in details)
    assert sum("review" in message["Subject"].lower() or "مراجعة" in message["Subject"]
               for message in details) == 4
    assert all("http://web:" not in message["HTML"] for message in details)
    assert all(not message["Attachments"] for message in details)

    candidates_url = "/api/automation/review/candidates"
    key = config[KEYS["review"]]
    stale = get(api, candidates_url, key=key)["items"]
    mismatch = next(row for row in rows if row["name"] == "26-en-text.pdf")
    fields = mismatch["fields"]
    from decimal import Decimal
    correction = str(Decimal(fields["subtotal"]) + Decimal(fields["tax"]))
    updated = get(api, f"/api/documents/{mismatch['id']}", data={
        "version": mismatch["version"], "fields": {"total": correction}, "approve": True,
    }, method="PATCH")
    assert updated["status"] == "Approved"
    claim = get(api, "/api/automation/review/review-claim", key=key,
                data=next(item for item in stale if item["id"] == mismatch["id"]))
    assert claim == {"action": "skip", "state": "changed"}
    execute(compose, "review")
    if int(config.get("INVOICEFLOW_REMINDER_MINUTES", "1440")) > 0:
        assert len(sent_to(reviewer)) == 5, "No reminder should be sent before its threshold"
    else:
        assert len(sent_to(reviewer)) == 8, "Only the three remaining unresolved episodes should receive reminders"
    print("Review notices, technical alert, concurrency and resolved eligibility verified in Mailpit.")

    execute(compose, "report")
    date_info = subprocess.run(compose + ["exec", "-T", "api", "python", "-c",
        "from datetime import datetime; from zoneinfo import ZoneInfo; import os; "
        "print(datetime.now(ZoneInfo(os.environ['INVOICEFLOW_REPORT_TIMEZONE'])).date())"],
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=20)
    today = datetime.strptime(date_info.stdout.strip(), "%Y-%m-%d").date()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    empty = sent_to(recipient)
    assert len(empty) == 1
    verify_excel(compose, empty[0]["ID"], str(yesterday), str(today), 0, locale)
    execute(compose, "report")
    assert len(sent_to(recipient)) == 1

    report = dict(workflows(config))["report"]
    manual = next(node for node in report["nodes"] if node["name"] == "Optional manual report dates")
    start, end, _ = manual["parameters"]["assignments"]["assignments"]
    start["value"], end["value"] = str(today), str(tomorrow)
    try:
        cli_input(compose, "import:workflow", [report])
        execute(compose, "report")
        execute(compose, "report")
        deliveries = sent_to(recipient)
        assert len(deliveries) == 2, deliveries
        verify_excel(compose, deliveries[0]["ID"], str(today), str(tomorrow), 3, locale)
    finally:
        import_workflows(compose, config)
        publish(compose)
    print("Empty and populated reports, receipt deduplication and XLSX/SQLite reconciliation passed.")

    missing = """from email.message import EmailMessage
from smtplib import SMTP
from email.utils import make_msgid
from os import environ
from tools.generate_fixtures import sample, make_pdf

language, fields = sample(10)
fields['supplier'] = ''
fields['invoice_number'] = ''
mail = EmailMessage()
mail['Message-ID'] = make_msgid(domain='example.test')
mail['From'] = 'supplier@example.test'
mail['To'] = environ['INVOICEFLOW_INBOX']
mail['Subject'] = 'Synthetic invoice with missing required information'
mail.set_content('Synthetic validation example.')
mail.add_attachment(make_pdf(fields, language), maintype='application', subtype='pdf',
                    filename='missing-information.pdf')
with SMTP('mailpit', 1025, timeout=15) as smtp:
    smtp.send_message(mail)
"""
    subprocess.run(compose + ["exec", "-T", "api", "python", "-"], cwd=ROOT, input=missing, encoding="utf-8",
                   text=True, check=True, timeout=30)
    execute(compose, "ingest")
    missing_row = next(row for row in documents() if row["name"] == "missing-information.pdf")
    assert missing_row["status"] == "Review"
    assert {issue["field"] for issue in missing_row["errors"] if issue["code"] == "required"} >= {
        "supplier", "invoice_number",
    }
    execute(compose, "review")
    notice = next(row for row in sent_to(reviewer) if row["Subject"].endswith(f"#{missing_row['id']}"))
    content = get(mail, f"/api/v1/message/{notice['ID']}")["HTML"]
    assert ("Missing required value" if locale == "en" else "قيمة مطلوبة مفقودة") in content
    print("A missing supplier and invoice number reached manual review through SMTP and n8n.")

    if schedule:
        scheduled = dict(workflows({**config, "INVOICEFLOW_REPORT_CRON": "* * * * *"}))["report"]
        record = lambda: get(api, "/api/automation/status")["workflows"]["report"]
        try:
            cli_input(compose, "import:workflow", [scheduled])
            publish(compose)
            before = record()["last_execution"]
            for _ in range(2):
                current = poll(record, lambda row: row["last_execution"] != before, timeout=100)
                assert current["counts"] == {"already_sent": 1}, current
                before = current["last_execution"]
            assert len(sent_to(recipient)) == 2
        finally:
            import_workflows(compose, config)
            publish(compose)
        print("Two live scheduled report executions reused the same period receipt.")

    if delivery_failure:
        fault = dict(workflows(config))["report"]
        inputs = next(node for node in fault["nodes"] if node["name"] == "Optional manual report dates")
        for field in inputs["parameters"]["assignments"]["assignments"]:
            field["value"] = {"start": str(today), "end": str(tomorrow),
                              "regeneration": "verify-mailpit-outage"}[field["name"]]
        delivery = hashlib.sha256("\0".join(("daily", config.get("INVOICEFLOW_REPORT_TIMEZONE", "Asia/Damascus"),
                                               str(today), str(tomorrow), recipient, "verify-mailpit-outage"))
                                  .encode()).hexdigest()
        try:
            cli_input(compose, "import:workflow", [fault])
            subprocess.run(compose + ["stop", "mailpit"], cwd=ROOT, check=True, timeout=40)
            try:
                execute(compose, "report", failure=True)
            finally:
                subprocess.run(compose + ["up", "-d", "--wait", "mailpit"], cwd=ROOT, check=True, timeout=60)
            state = get(api, f"/api/automation/report/deliveries/{delivery}", key=config[KEYS["report"]])
            assert state["state"] == "uncertain", state
            assert len(sent_to(recipient)) == 2
            deadline = datetime.fromisoformat(state["updated_at"]) + timedelta(seconds=91)
            delay = (deadline - datetime.now(deadline.tzinfo)).total_seconds()
            if delay > 0:
                time.sleep(delay)
            recover(config, "report", delivery, allow_retry=True)
            execute(compose, "report")
            execute(compose, "report")
            deliveries = sent_to(recipient)
            assert len(deliveries) == 3
            verify_excel(compose, deliveries[0]["ID"], str(today), str(tomorrow), 3, locale)
        finally:
            import_workflows(compose, config)
            publish(compose)
        print("A real Mailpit outage produced an uncertain claim, then recovered through a verified safe retry.")

    if restart:
        subprocess.run(compose + ["stop", "api"], cwd=ROOT, check=True, timeout=80)
        try:
            execute(compose, "ingest", failure=True)
        finally:
            subprocess.run(compose + ["up", "-d", "--wait", "api"], cwd=ROOT, check=True, timeout=100)
        execute(compose, "ingest")
        assert len(documents()) == 8
        subprocess.run(compose + ["restart", "n8n", "api", "mailpit"], cwd=ROOT, check=True, timeout=100)
        poll(lambda: get(api, "/health"), lambda result: result["ok"])
        n8n = "http://127.0.0.1:" + config.get("N8N_PORT", "5679")
        poll(lambda: get(n8n, "/healthz/readiness"), lambda result: result["status"] == "ok")
        assert all(cli_export(compose, scope)["active"] for scope in IDS)
        execute(compose, "report")
        assert len(sent_to(recipient)) == (3 if delivery_failure else 2)
        print("Temporary API outage, API and n8n restart, credentials, schedules and receipts verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--compose-file", type=Path, action="append", default=[])
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--schedule", action="store_true")
    parser.add_argument("--delivery-failure", action="store_true")
    args = parser.parse_args()
    if args.project in {"invoiceflow", "invoiceflow-automation-dev"}:
        parser.error("Use a fresh, disposable acceptance project")
    config = settings(args.env_file)
    compose = ["docker", "compose", "-p", args.project, "--env-file", str(args.env_file.resolve()),
               "-f", str(ROOT / "compose.yaml")]
    for extra in args.compose_file:
        compose += ["-f", str(extra.resolve())]
    test_all(compose + ["--profile", "automation"], config, restart=args.restart,
             schedule=args.schedule, delivery_failure=args.delivery_failure)


if __name__ == "__main__":
    main()
