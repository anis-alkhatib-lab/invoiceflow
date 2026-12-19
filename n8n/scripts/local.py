"""Provision and run the local InvoiceFlow automation project."""
import argparse
import json
import os
import re
import secrets
import subprocess
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from build_workflows import IDS

ROOT = Path(__file__).resolve().parents[2]
FILES = dict(zip(IDS, (
    "email-invoice-processing.json", "invoice-validation-and-review.json", "financial-reporting-and-excel.json",
), strict=True))
KEYS = {scope: f"INVOICEFLOW_{scope.upper()}_KEY" for scope in IDS}
CREDENTIALS = {scope: f"InvoiceFlow-{scope}-key" for scope in IDS}


def run(command, *, payload=None, capture=False, check=True):
    return subprocess.run(command, cwd=ROOT, input=payload, text=True, encoding="utf-8",
                          capture_output=capture, check=check)


def settings(path):
    if not path.exists():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("'\"")
    return values


def initialize(path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((ROOT / ".env.example").read_text(encoding="utf-8-sig"), encoding="utf-8")
        path.chmod(0o600)
    configured = settings(path)
    with path.open("a", encoding="utf-8") as file:
        for name in (*KEYS.values(), "N8N_ENCRYPTION_KEY"):
            if not configured.get(name):
                file.write(f"\n{name}={secrets.token_hex(32)}\n")
    print(f"Local settings initialized in {path}")


def cli_input(compose, operation, records):
    # Use a private, ephemeral file inside the n8n container. Credentials never
    # appear in command arguments, workflow JSON or host-side export files.
    command = 'umask 077; f=$(mktemp); trap \'rm -f "$f"\' EXIT; cat > "$f"; n8n "$1" --input="$f"'
    run(compose + ["exec", "-T", "n8n", "sh", "-ec", command, "n8n-import", operation],
        payload=json.dumps(records, ensure_ascii=True))


def cli_export(compose, scope):
    result = run(compose + ["exec", "-T", "n8n", "sh", "-ec",
                           'f=$(mktemp); trap \'rm -f "$f"\' EXIT; n8n export:workflow --id="$1" --output="$f" >&2; cat "$f"',
                           "n8n-export", IDS[scope]], capture=True, check=False)
    if result.returncode:
        raise RuntimeError(f"Unable to export {scope}: {result.stderr.strip()}")
    return json.loads(result.stdout)[0]


def workflows(config):
    for scope, filename in FILES.items():
        workflow = json.loads((ROOT / "n8n/workflows" / filename).read_text(encoding="utf-8"))
        schedule = next(node for node in workflow["nodes"] if node["type"].endswith(".scheduleTrigger"))
        interval = schedule["parameters"]["rule"]["interval"][0]
        if scope == "report":
            interval["expression"] = config.get("INVOICEFLOW_REPORT_CRON", "0 8 * * *")
            tz = config.get("INVOICEFLOW_REPORT_TIMEZONE", "Asia/Damascus")
            # Windows Python may have no IANA database. InvoiceFlow itself validates the zone in Linux.
            if not re.fullmatch(r"[A-Za-z0-9_+./-]{1,80}", tz):
                raise ValueError("Invalid reporting timezone")
            try:
                ZoneInfo(tz)
            except ZoneInfoNotFoundError:
                if os.name != "nt":
                    raise
            workflow["settings"]["timezone"] = tz
        else:
            setting = "INVOICEFLOW_POLL_MINUTES" if scope == "ingest" else "INVOICEFLOW_REVIEW_POLL_MINUTES"
            interval["minutesInterval"] = int(config.get(setting, interval["minutesInterval"]))
            if not 1 <= interval["minutesInterval"] <= 59:
                raise ValueError(f"{setting} must be between 1 and 59")
        for node in workflow["nodes"]:
            if node["parameters"].get("genericAuthType") == "httpHeaderAuth":
                node["credentials"] = {"httpHeaderAuth": {"id": CREDENTIALS[scope],
                                                          "name": f"InvoiceFlow {scope} integration"}}
        yield scope, workflow


def provision(compose, config):
    keys = [config.get(key, "") for key in KEYS.values()]
    if any(len(key) < 32 for key in keys) or len(set(keys)) != len(KEYS):
        raise SystemExit("Run init to provision distinct integration keys before installing workflows.")
    if len(config.get("N8N_ENCRYPTION_KEY", "")) < 32:
        raise SystemExit("Set the persistent n8n encryption key before first startup.")
    records = [{"id": CREDENTIALS[scope], "name": f"InvoiceFlow {scope} integration",
                "type": "httpHeaderAuth", "data": {"name": "X-InvoiceFlow-Key", "value": config[key]}}
               for scope, key in KEYS.items()]
    cli_input(compose, "import:credentials", records)


def import_workflows(compose, config):
    for scope, desired in workflows(config):
        try:
            current = cli_export(compose, scope)
        except RuntimeError as error:
            if "not found" not in str(error).lower() and "no workflows" not in str(error).lower():
                raise
            current = {}
        if all(current.get(key) == value for key, value in desired.items()):
            print(f"{scope}: workflow already matches the bundled definition")
            continue
        cli_input(compose, "import:workflow", [desired])


def publish(compose):
    for scope, workflow in IDS.items():
        current = cli_export(compose, scope)
        if current.get("active") and current.get("activeVersionId") == current.get("versionId"):
            print(f"{scope}: current workflow is already published")
            continue
        run(compose + ["exec", "-T", "n8n", "n8n", "publish:workflow", f"--id={workflow}"])


def export_sanitized(compose, target):
    target.mkdir(parents=True, exist_ok=True)
    for scope, filename in FILES.items():
        template = json.loads((ROOT / "n8n/workflows" / filename).read_text(encoding="utf-8"))
        deployed = cli_export(compose, scope)
        result = {key: deployed[key] for key in template}
        deployed_nodes = {node["id"]: node for node in result["nodes"]}
        for template_node in template["nodes"]:
            node = deployed_nodes.get(template_node["id"])
            if not node:
                raise ValueError("The workflow graph changed. Update the reviewed template before exporting it.")
            node.pop("credentials", None)
            if node["name"] in ("Run on schedule", "Optional manual report dates"):
                node["parameters"] = template_node["parameters"]
        result["settings"] = template["settings"]
        if result != template:
            raise ValueError("The deployed workflow has unreviewed content. Review it in the source template first.")
        (target / filename).write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def recover(config, scope, delivery, allow_retry):
    if not re.fullmatch(r"[a-f0-9]{64}", delivery):
        raise ValueError("Supply the delivery ID shown in the n8n claim node")
    port = int(config.get("API_PORT", "8000"))
    mailpit = int(config.get("MAILPIT_WEB_PORT", "8026"))
    target = f"http://127.0.0.1:{port}/api/automation/{scope}/deliveries/{delivery}"
    auth = {"X-InvoiceFlow-Key": config[KEYS[scope]], "Content-Type": "application/json"}
    with urlopen(Request(target, headers=auth), timeout=12) as result:
        info = json.load(result)
    query = urlencode({"query": "message-id:" + info["message_id"], "limit": 5})
    with urlopen(f"http://127.0.0.1:{mailpit}/api/v1/search?{query}", timeout=12) as result:
        receipts = [row["ID"] for row in json.load(result).get("messages") or []
                    if row["MessageID"] == info["message_id"]]
    if not receipts and not allow_retry:
        raise SystemExit("No Mailpit receipt found. Confirm the original message was never delivered before using --confirm-retry.")
    if len(receipts) > 1:
        raise SystemExit("Multiple matching Mailpit receipts found. Inspect Mailpit before proceeding.")
    body = {"lease": info["lease"], "receipt": receipts[0] if receipts else None}
    with urlopen(Request(target + "/recover", headers=auth, data=json.dumps(body).encode()), timeout=12) as result:
        print(f"Delivery recovery recorded: {json.load(result)['state']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--project", default="invoiceflow")
    parser.add_argument("--compose-file", type=Path, action="append", default=[])
    commands = parser.add_subparsers(dest="action", required=True)
    for command in ("init", "install", "provision", "import", "publish"):
        commands.add_parser(command)
    sample = commands.add_parser("send-demo")
    sample.add_argument("--replay", action="store_true")
    trigger = commands.add_parser("run")
    trigger.add_argument("scope", choices=IDS)
    trigger.add_argument("--output", type=Path, help="Store private raw execution output locally")
    export = commands.add_parser("export")
    export.add_argument("destination", type=Path)
    recovery = commands.add_parser("recover")
    recovery.add_argument("scope", choices=("review", "report"))
    recovery.add_argument("delivery")
    recovery.add_argument("--confirm-retry", action="store_true")
    reset = commands.add_parser("reset-demo", help="Remove only the dedicated invoiceflow-n8n-demo project")
    reset.add_argument("--confirm", action="store_true", required=True)
    args = parser.parse_args()
    path = args.env_file.resolve()
    if args.action == "init":
        initialize(path)
        return
    config = {**settings(path), **os.environ}
    compose = ["docker", "compose", "--project-name", args.project, "--env-file", str(path),
               "-f", str(ROOT / "compose.yaml")]
    for extra in args.compose_file:
        compose += ["-f", str(extra.resolve())]
    compose += ["--profile", "automation"]
    if args.action in {"install", "provision"}:
        provision(compose, config)
    if args.action in {"install", "import"}:
        import_workflows(compose, config)
    if args.action in {"install", "publish"}:
        publish(compose)
    if args.action == "send-demo":
        source = (ROOT / "n8n/examples/send_demo.py").read_text(encoding="utf-8-sig")
        command = compose + ["exec", "-T", "api", "python", "-", "--host", "mailpit", "--port", "1025"]
        if args.replay:
            command.append("--replay")
        run(command, payload=source)
    if args.action == "run":
        broker_port = 30_000 + secrets.randbelow(25_000)
        result = run(compose + ["exec", "-T", "-e", f"N8N_RUNNERS_BROKER_PORT={broker_port}",
                                "n8n", "n8n", "execute", f"--id={IDS[args.scope]}", "--rawOutput"],
                     capture=True, check=False)
        if args.output:
            args.output.write_text(result.stdout, encoding="utf-8")
        if result.returncode:
            raise SystemExit(f"{args.scope} execution failed ({result.returncode}). Inspect n8n and InvoiceFlow run history.")
        print(f"{args.scope} workflow completed. Inspect InvoiceFlow run history for its outcome.")
    if args.action == "export":
        export_sanitized(compose, args.destination)
    if args.action == "recover":
        recover(config, args.scope, args.delivery, args.confirm_retry)
    if args.action == "reset-demo":
        if args.project != "invoiceflow-n8n-demo" or args.compose_file:
            raise SystemExit("Reset is limited to the invoiceflow-n8n-demo project and the checked-in Compose file.")
        run(compose + ["down", "--volumes"])


if __name__ == "__main__":
    main()
