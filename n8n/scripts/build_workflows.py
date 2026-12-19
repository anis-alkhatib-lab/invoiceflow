"""Build the portable workflow exports. Concrete credential IDs are mapped at setup."""
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]
IDS = {scope: f"InvoiceFlow-{name}-v1" for scope, name in
       {"ingest": "Email", "review": "Review", "report": "Reports"}.items()}
API = "http://api:8000/api/automation/"
MAILPIT = "http://mailpit:8025/api/v1/"
EXPR = lambda value: "={{ " + value + " }}"


class Workflow:
    def __init__(self, scope, name, interval):
        self.scope = scope
        self.nodes = []
        self.connections = {}
        self.workflow = {"id": IDS[scope], "name": name, "nodes": self.nodes, "connections": self.connections,
                         "settings": {"executionOrder": "v1", "executionTimeout": 900,
                                      "saveManualExecutions": True, "timezone": "Asia/Damascus"}}
        self.add("Run manually", "manualTrigger", 1, (0, 320))
        self.add("Run on schedule", "scheduleTrigger", 1.2, (0, 520), {"rule": {"interval": [interval]}})

    def add(self, name, node, version, position, parameters=None, **options):
        self.nodes.append({"id": str(uuid5(NAMESPACE_URL, f"{IDS[self.scope]}/{name}")), "name": name,
                           "type": f"n8n-nodes-base.{node}", "typeVersion": version,
                           "position": list(position), "parameters": parameters or {}, **options})
        return name

    def connect(self, source, target, output=0):
        outputs = self.connections.setdefault(source, {"main": []})["main"]
        while len(outputs) <= output:
            outputs.append([])
        outputs[output].append({"node": target, "type": "main", "index": 0})

    def chain(self, *names):
        for source, target in zip(names, names[1:]):
            self.connect(source, target)

    def note(self, name, content, position, width, height, color):
        self.add(name, "stickyNote", 1, position, {"content": content, "width": width, "height": height,
                                                    "color": color})

    def http(self, name, position, path, *, api=True, method="GET", body=None, query=None, options=None,
             required=False, binary=False, multipart=False):
        url = (API + self.scope + "/" if api else MAILPIT) + path if not path.startswith("=") else path
        opts = {"timeout": 12_000, "redirect": {"redirect": {"followRedirects": False}}}
        opts.update(options or {})
        parameters = {"method": method, "url": url, "options": opts}
        if api:
            # Provisioning adds the HTTP Header Auth credential to these requests.
            parameters.update(authentication="genericCredentialType", genericAuthType="httpHeaderAuth")
        if not required or binary:
            response = {"neverError": not required, "responseFormat": "file" if binary else "json"}
            if binary:
                response["outputPropertyName"] = "data"
            opts["response"] = {"response": response}
        if query:
            parameters.update(sendQuery=True, queryParameters={"parameters": [
                {"name": key, "value": value} for key, value in query.items()
            ]})
        if body is not None:
            parameters.update(sendBody=True, specifyBody="json", jsonBody=EXPR(body))
        if multipart:
            parameters.update(sendBody=True, contentType="multipart-form-data", bodyParameters={"parameters": [
                {"parameterType": "formBinaryData", "name": "file", "inputDataFieldName": "data"}
            ]})
        return self.add(name, "httpRequest", 4.2, position, parameters,
                        **({} if required else {"onError": "continueRegularOutput"}))

    def status_http(self, name, position, path, **kwargs):
        self.http(name, position, path, **kwargs)
        self.nodes[-1]["parameters"]["options"]["response"]["response"]["fullResponse"] = True

    def code(self, name, position, js):
        self.add(name, "code", 2, position, {"jsCode": js})

    def condition(self, value, label):
        return {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
                "combinator": "and", "conditions": [
                    {"id": str(uuid5(NAMESPACE_URL, self.scope + label)), "leftValue": EXPR(value),
                     "operator": {"type": "boolean", "operation": "true", "singleValue": True}}
                ]}

    def branch(self, name, position, value, origin, yes, no):
        self.add(name, "if", 2.2, position, {"conditions": self.condition(value, name), "options": {}})
        if origin is not None:
            self.connect(origin, name)
        self.connect(name, yes, 0)
        self.connect(name, no, 1)

    def switch(self, name, position, origin, rules, fallback):
        self.add(name, "switch", 3.2, position,
                 {"rules": {"values": [
                     {"conditions": self.condition(predicate, name + label), "renameOutput": True,
                      "outputKey": label} for predicate, label, _ in rules
                 ]}, "options": {"fallbackOutput": "extra"}})
        if origin is not None:
            self.connect(origin, name)
        for index, (_, _, target) in enumerate(rules):
            self.connect(name, target, index)
        self.connect(name, fallback, len(rules))

    def result(self, name, position, outcome):
        self.add(name, "set", 3.4, position, {"assignments": {"assignments": [
            {"id": str(uuid5(NAMESPACE_URL, name)), "name": "outcome", "type": "string", "value": outcome}
        ]}})

    def loop(self, name, position, source):
        self.add(name, "splitInBatches", 3, position, {"batchSize": 1, "options": {}})
        self.connect(source, name)

    def summary(self, loop, position):
        x, y = position
        self.code("Summarize execution", position, """const counts = {};
const problems = new Set(['temporary_error', 'permanent_error', 'processing_timeout',
  'uncertain', 'retry', 'rejected', 'retry_limit', 'error']);
for (const {json} of $input.all()) {
  const outcome = json.outcome;
  if (outcome && outcome !== 'nothing_to_do') counts[outcome] = (counts[outcome] ?? 0) + 1;
}
const entries = Object.entries(counts);
const issues = entries.filter(([key]) => problems.has(key)).reduce((count, [, value]) => count + value, 0);
const total = entries.reduce((count, [, value]) => count + value, 0);
return [{json: {counts, outcome: issues === 0 ? 'success' : issues === total ? 'failed' : 'partial'}}];""")
        self.http("Record execution in InvoiceFlow", (x + 250, y),
                  EXPR(f"'{API}{self.scope}/runs/' + $execution.id"),
                  method="POST", body="$json", required=True)
        self.chain(loop, "Summarize execution", "Record execution in InvoiceFlow")
        self.add("Fail execution on operational errors", "stopAndError", 1, (x + 710, y + 180),
                 {"errorMessage": "InvoiceFlow automation recorded operational failures. See the execution summary."})
        self.result("Execution complete", (x + 710, y), EXPR("$json.outcome"))
        self.branch("Operational failures?", (x + 485, y), "$json.outcome !== 'success'",
                    "Record execution in InvoiceFlow", "Fail execution on operational errors", "Execution complete")

    def save(self, filename):
        (ROOT / "workflows" / filename).write_text(
            json.dumps(self.workflow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def paginated(param, value, finished, limit):
    return {"pagination": {"pagination": {
        "paginationMode": "updateAParameterInEachRequest",
        "parameters": {"parameters": [{"type": "qs", "name": param, "value": EXPR(value)}]},
        "paginationCompleteWhen": "other", "completeExpression": EXPR(finished),
        "limitPagesFetched": True, "maxRequests": limit, "requestInterval": 100
    }}}


def build_ingest():
    w = Workflow("ingest", "Automated Email Invoice Processing", {"field": "minutes", "minutesInterval": 5})
    w.note("Mailbox", "## 1 · Read the invoice mailbox\nPoll Mailpit by recipient. Ignore automated mail and inspect MIME attachment metadata.", (-35, 155), 1200, 530, 5)
    w.note("Ledger", "## 2 · Register individual attachments\nInvoiceFlow validates type, size and SHA-256. A reused Message-ID can carry a different attachment. Replays keep their stored outcomes.", (1170, 155), 1100, 530, 4)
    w.note("Worker", "## 3 · Route and process attachments\nPoll durable document status with increasing delays. Later runs resume pending attachments without uploading them again.", (2070, 730), 3000, 830, 5)
    w.note("Summary", "## 4 · Record the ingestion summary\nCounts distinguish approved, review, duplicate, failed, skipped and operational errors.", (3070, 155), 1220, 535, 6)
    w.http("Read invoice inbox settings", (220, 420), "config", required=True)
    for trigger in ("Run manually", "Run on schedule"):
        w.connect(trigger, "Read invoice inbox settings")
    w.http("Search Mailpit inbox", (460, 420), "search", api=False, required=True,
           query={"query": EXPR("'to:' + $json.inbox + ' !from:' + $json.sender"), "limit": 100},
           options=paginated("start", "$pageCount * 100", "($response.body.messages ?? []).length < 100", 11))
    w.code("Filter inbox", (680, 420), """const {inbox, sender} = $('Read invoice inbox settings').first().json;
const messages = $input.all().flatMap(({json}) => json.messages ?? []);
const unique = new Map();
for (const message of messages) {
  if (message.From?.Address?.toLowerCase() !== sender &&
      message.To?.some(({Address}) => Address?.toLowerCase() === inbox)) unique.set(message.ID, message);
}
return [...unique.values()].reverse().map(({ID, MessageID}) => ({json: {ID, MessageID}}))
  .concat(unique.size ? [] : [{json: {empty: true}}]);""")
    w.http("Read MIME attachment metadata", (1040, 420),
           EXPR(f"'{MAILPIT}message/' + encodeURIComponent($json.ID)"), api=False)
    w.http("Register message and attachments", (1260, 420), "mail", method="POST", body="""{
  message_id: $json.MessageID || $json.ID, mailbox_id: $json.ID,
  attachments: ($json.Attachments ?? []).map(part => ({
    part: part.PartID, filename: part.FileName || 'attachment', size: part.Size,
    sha256: part.Checksums?.SHA256 ?? null
  }))
}""")
    w.result("Mailbox is empty", (1560, 575), "nothing_to_do")
    w.chain("Read invoice inbox settings", "Search Mailpit inbox", "Filter inbox")
    w.branch("Invoices found?", (855, 420), "!$json.empty", "Filter inbox",
             "Read MIME attachment metadata", "Mailbox is empty")
    w.connect("Read MIME attachment metadata", "Register message and attachments")
    w.code("Expand intake ledger entries", (1510, 420), """const attachments = new Map();
const failures = [];
for (const {json} of $input.all()) {
  if (!Array.isArray(json.attachments)) failures.push({json: {outcome: 'temporary_error'}});
  else for (const attachment of json.attachments) attachments.set(attachment.id, {json: attachment});
}
return [...attachments.values(), ...failures];""")
    w.chain("Register message and attachments", "Expand intake ledger entries")
    w.loop("For each attachment", (1910, 420), "Expand intake ledger entries")
    w.connect("Mailbox is empty", "For each attachment")
    w.http("Download attachment from Mailpit", (2410, 900),
           EXPR(f"'{MAILPIT}message/' + encodeURIComponent($json.mailbox_id) + '/part/' + encodeURIComponent($json.part)"),
           api=False, binary=True, required=True)
    # File downloads use the error output so a 404 body cannot reach the upload API.
    w.nodes[-1]["onError"] = "continueErrorOutput"
    w.http("Queue document in InvoiceFlow", (2630, 900),
           EXPR(f"'{API}ingest/attachments/' + $('For each attachment').item.json.id"),
           method="POST", multipart=True)
    w.result("Use persisted or skipped outcome", (2390, 1140),
             EXPR("$json.outcome ?? ($json.existing && $json.document_id ? 'previously_processed' : $json.status)"))
    w.result("Record temporary attachment error", (2740, 1250), "temporary_error")
    w.result("Record permanent attachment error", (3020, 1140), "permanent_error")
    w.code("Start processing watch", (3060, 900), """return $input.all().map(({json}, index) => ({
  json: {...json, attempt: 0, delay: 1}, pairedItem: index
}));""")
    w.add("Wait before status check", "wait", 1.1, (3280, 900), {"amount": EXPR("$json.delay"), "unit": "seconds"})
    w.status_http("Read persisted processing result", (3500, 900),
                  EXPR(f"'{API}ingest/attachments/' + $json.id"))
    w.code("Plan next status check", (3720, 900), """return $input.all().map(({json}, index) => {
  const watch = $('Wait before status check').itemMatching(index).json;
  const attempt = watch.attempt + 1;
  const transient = !json.statusCode || json.statusCode === 429 || json.statusCode >= 500;
  return {json: {...watch, ...json.body, attempt, delay: Math.min(2 ** attempt, 16),
    again: (transient || json.body?.status === 'Pending') && attempt < 6,
    result: json.body?.status === 'Pending' ? 'processing_timeout' :
      json.body?.status ?? (transient ? 'temporary_error' : 'permanent_error')}, pairedItem: index};
});""")
    w.result("Record review queue outcome", (4530, 840), EXPR("$json.result"))
    w.result("Record approved invoice", (4530, 1000), "Approved")
    w.result("Record failed document", (4530, 1160), "Failed")
    w.result("Record polling or processing error", (4530, 1320), EXPR("$json.result"))
    w.switch("Can this attachment be submitted?", (2170, 900), "For each attachment", [
        ("$json.status === 'ready'", "Download and submit", "Download attachment from Mailpit"),
        ("$json.status === 'Pending'", "Resume processing watch", "Start processing watch"),
    ], "Use persisted or skipped outcome")
    # Loop Over Items emits done on output zero and loop items on output one.
    w.connections["For each attachment"]["main"].insert(0, [])
    w.chain("Download attachment from Mailpit", "Queue document in InvoiceFlow")
    w.connect("Download attachment from Mailpit", "Record temporary attachment error", 1)
    w.switch("Was the attachment queued?", (2840, 900), "Queue document in InvoiceFlow", [
        ("$json.status === 'Pending'", "Watch the worker", "Start processing watch"),
        ("Boolean($json.document_id)", "Already processed", "Use persisted or skipped outcome"),
        ("['attachment_size_mismatch', 'attachment_checksum_mismatch', 'request_conflict', 'unsupported_type', 'size_limit'].includes($json.detail)",
         "Permanent rejection", "Record permanent attachment error"),
    ], "Record temporary attachment error")
    w.chain("Start processing watch", "Wait before status check", "Read persisted processing result", "Plan next status check")
    w.branch("Keep waiting for the worker?", (3940, 900), "$json.again", "Plan next status check",
             "Wait before status check", "Route persisted invoice status")
    w.switch("Route persisted invoice status", (4230, 940), None, [
        ("['Review', 'Duplicate'].includes($json.result)", "Human review", "Record review queue outcome"),
        ("$json.result === 'Approved'", "Financial reporting", "Record approved invoice"),
        ("$json.result === 'Failed'", "Technical failure", "Record failed document"),
    ], "Record polling or processing error")
    w.add("Return outcome to the attachment batch", "noOp", 1, (4820, 1440))
    for result in ("Use persisted or skipped outcome", "Record temporary attachment error",
                   "Record permanent attachment error", "Record review queue outcome", "Record approved invoice",
                   "Record failed document", "Record polling or processing error"):
        w.connect(result, "Return outcome to the attachment batch")
    w.connect("Return outcome to the attachment batch", "For each attachment")
    w.summary("For each attachment", (3150, 360))
    w.save("email-invoice-processing.json")


def delivery_flow(w, source, claim_node, body):
    w.note("Delivery", "## 2 · Claim and deliver\nInvoiceFlow rechecks eligibility and claims a single delivery. Mailpit captures the HTML and any workbook locally.", (1190, 155), 1730, 600, 4)
    w.note("Recovery", "## 3 · Recover safely\nSearch by deterministic Message-ID when delivery is uncertain. Only a verified receipt can resolve the ambiguous send.", (1760, 790), 1160, 470, 6)
    w.note("Summary", "## 4 · Record the execution\nStore delivery outcomes and execution counts. Operational errors stay visible in n8n.", (2950, 155), 1180, 590, 5)
    w.loop("For each delivery candidate", (1030, 380), source)
    w.http(claim_node, (1250, 500), "review-claim" if w.scope == "review" else "report-claim",
           method="POST", body=body)
    w.branch("Candidate available?", (1110, 700), "!$json.empty", "For each delivery candidate",
             claim_node, "No delivery candidates")
    w.connections["For each delivery candidate"]["main"].insert(0, [])
    w.result("No delivery candidates", (1370, 715), "nothing_to_do")
    w.status_http("Deliver HTML email to Mailpit", (1850, 435), "send", api=False, method="POST", body="$json.mail")
    w.http("Find existing Mailpit receipt", (1840, 900), "search", api=False,
           query={"query": EXPR("'message-id:' + $json.message_id"), "limit": 5})
    w.code("Classify send result", (2100, 435), f"""return $input.all().map(({{json}}, index) => {{
  const claim = $({json.dumps(claim_node)}).itemMatching(index).json;
  const receipt = json.body?.ID;
  const state = json.statusCode === 200 && receipt ? 'sent' :
    [400, 401, 403, 413, 422].includes(json.statusCode) ? 'rejected' :
    json.statusCode === 429 ? 'retry' : 'uncertain';
  return {{json: {{id: claim.id, lease: claim.lease, state, receipt: state === 'sent' ? receipt : null}}, pairedItem: index}};
}});""")
    w.code("Verify delivery Message-ID", (2080, 900), f"""return $input.all().map(({{json}}, index) => {{
  const claim = $({json.dumps(claim_node)}).itemMatching(index).json;
  const match = json.messages?.find(message => message.MessageID === claim.message_id);
  return {{json: {{id: claim.id, lease: claim.lease, receipt: match?.ID || null,
    state: match ? 'sent' : 'uncertain'}}, pairedItem: index}};
}});""")
    w.http("Persist delivery outcome", (2540, 630), EXPR(f"'{API}{w.scope}/deliveries/' + $json.id"),
           method="POST", body="{lease: $json.lease, state: $json.state, receipt: $json.receipt}")
    w.result("Record delivery result", (2790, 630), EXPR("$json.state ?? 'temporary_error'"))
    w.result("Record skipped or rejected candidate", (1840, 670),
             EXPR("$json.state === 'sent' ? 'already_sent' : $json.state ?? "
                  "($json.detail ? 'permanent_error' : 'temporary_error')"))
    w.switch("Choose delivery action", (1530, 500), claim_node, [
        ("$json.action === 'send'", "Send claimed email", "Deliver HTML email to Mailpit"),
        ("$json.action === 'reconcile'", "Reconcile uncertain delivery", "Find existing Mailpit receipt"),
    ], "Record skipped or rejected candidate")
    w.chain("Deliver HTML email to Mailpit", "Classify send result", "Persist delivery outcome", "Record delivery result")
    w.chain("Find existing Mailpit receipt", "Verify delivery Message-ID", "Persist delivery outcome")
    for node in ("No delivery candidates", "Record delivery result", "Record skipped or rejected candidate"):
        w.connect(node, "For each delivery candidate")
    w.summary("For each delivery candidate", (3060, 380))


def build_review():
    w = Workflow("review", "Invoice Validation and Human Review Automation",
                 {"field": "minutes", "minutesInterval": 15})
    w.note("Review queue", "## 1 · Load unresolved invoices\nUse actual Review, Duplicate and Failed states. Failures take the technical alert branch. Failed or resolved invoices never receive review reminders.", (-35, 155), 1200, 545, 5)
    w.http("Read unresolved invoice candidates", (240, 420), "candidates", required=True,
           options=paginated("after", "$response.body?.next ?? 0", "$response.body.next == null", 20))
    for trigger in ("Run manually", "Run on schedule"):
        w.connect(trigger, "Read unresolved invoice candidates")
    w.code("Expand review candidates", (500, 420), """const rows = $input.all().flatMap(({json}) => json.items ?? []);
return rows.length ? rows.map(json => ({json})) : [{json: {empty: true}}];""")
    w.result("Categorize technical or human review", (750, 420), EXPR("$json.status === 'Failed' ? 'technical' : 'human_review'"))
    # Keep the original invoice and review episode for the claim recheck.
    w.nodes[-1]["parameters"]["includeOtherFields"] = True
    w.chain("Read unresolved invoice candidates", "Expand review candidates", "Categorize technical or human review")
    delivery_flow(w, "Categorize technical or human review", "Recheck eligibility and claim review email",
                  "{id: $json.id, episode: $json.episode, status: $json.status}")
    w.save("invoice-validation-and-review.json")


def build_report():
    w = Workflow("report", "Automated Financial Reporting and Excel Delivery",
                 {"field": "cronExpression", "expression": "0 8 * * *"})
    w.note("Reporting period", "## 1 · Select the reporting run\nScheduled runs report the previous local calendar day. For a manual range, set both dates on the manual node. A new regeneration label explicitly creates another report.", (-35, 155), 1200, 545, 5)
    w.add("Optional manual report dates", "set", 3.4, (230, 320), {"assignments": {"assignments": [
        {"id": str(uuid5(NAMESPACE_URL, key)), "name": key, "type": "string", "value": ""}
        for key in ("start", "end", "regeneration")
    ]}})
    w.http("Read configured report recipients", (470, 420), "config", required=True)
    w.chain("Run manually", "Optional manual report dates", "Read configured report recipients")
    w.connect("Run on schedule", "Read configured report recipients")
    w.code("Prepare recipients and reporting period", (740, 420), """const manual = $('Optional manual report dates').isExecuted ?
  $('Optional manual report dates').first().json : {};
return $input.first().json.recipients.map(recipient => ({
  json: {recipient, start: manual.start || null, end: manual.end || null,
    regeneration: manual.regeneration || null}
}));""")
    w.chain("Read configured report recipients", "Prepare recipients and reporting period")
    delivery_flow(w, "Prepare recipients and reporting period", "Claim report and retrieve Excel workbook", "$json")
    w.save("financial-reporting-and-excel.json")


if __name__ == "__main__":
    build_ingest()
    build_review()
    build_report()
