import { chromium, selectors } from "../../frontend/node_modules/playwright/index.mjs";
import { mkdir, readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { resolve } from "node:path";

selectors.setTestIdAttribute("data-test-id");
const output = fileURLToPath(new URL("../screenshots/", import.meta.url));
const n8n = process.env.INVOICEFLOW_N8N_URL ?? "http://127.0.0.1:5679";
const mailpit = process.env.INVOICEFLOW_MAILPIT_URL ?? "http://127.0.0.1:8026";
const web = process.env.INVOICEFLOW_WEB ?? "http://127.0.0.1:3000";
const api = process.env.INVOICEFLOW_API_URL ?? "http://127.0.0.1:8000";
const browserState = process.env.INVOICEFLOW_N8N_BROWSER_STATE;
const ids = {
  "01-email-invoice-processing": "InvoiceFlow-Email-v1",
  "02-human-review": "InvoiceFlow-Review-v1",
  "03-financial-reporting": "InvoiceFlow-Reports-v1",
};

async function json(origin, path) {
  const response = await fetch(origin + path);
  if (!response.ok) throw new Error(`${path} returned ${response.status}`);
  return await response.json();
}

async function mailSearch(query) {
  const { messages } = await json(mailpit, "/api/v1/search?" + new URLSearchParams({ query, limit: "100" }));
  return messages ?? [];
}

await mkdir(output, { recursive: true });
const browser = await chromium.launch();
const context = await browser.newContext({
  storageState: browserState,
  viewport: { width: 2800, height: 975 },
  deviceScaleFactor: 1,
});
const page = await context.newPage();

async function shot(name, fullPage = false) {
  await page.screenshot({ path: resolve(output, name + ".png"), fullPage, animations: "disabled" });
}

async function fit() {
  const button = page.getByRole("button", { name: "Zoom to Fit", exact: true });
  await button.click();
  await page.mouse.move(8, 8);
  await page.waitForTimeout(300);
  await page.evaluate(() => document.fonts.ready);
}

async function emailMessage(message, name, fullPage = false) {
  if (!message) return;
  await page.goto(`${mailpit}/view/${message.ID}.html`);
  await page.locator("main").waitFor();
  await shot(name, fullPage);
}

try {
  for (const [filename, id] of Object.entries(ids)) {
    await page.goto(`${n8n}/workflow/${id}`);
    await page.getByText("Run manually", { exact: true }).first().waitFor();
    await fit();
    await shot(filename);
  }
  for (const [value, filename] of [
    [process.env.INVOICEFLOW_SUCCESS_EXECUTION, "04-successful-execution"],
    [process.env.INVOICEFLOW_ERROR_EXECUTION, "09-error-execution"],
  ]) {
    if (!value) continue;
    const [workflow, execution] = value.split(":");
    await page.goto(`${n8n}/workflow/${workflow}/executions/${execution}`);
    await page.getByRole("button", { name: "Zoom to Fit", exact: true }).waitFor();
    await fit();
    await shot(filename);
  }
  await page.setViewportSize({ width: 1440, height: 1050 });
  const supplierMail = (await mailSearch("subject:\"English and Arabic tax invoices\""))[0];
  if (supplierMail) {
    await page.goto(`${mailpit}/view/${supplierMail.ID}`);
    await page.getByText("Synthetic Supplier", { exact: false }).first().waitFor();
    await shot("05-incoming-invoice-mail");
  }
  const batches = await json(api, "/api/batches");
  let scan;
  for (const batch of batches) {
    const data = await json(api, `/api/batches/${batch.id}`);
    scan = data.documents.find((document) => document.name === "21-ar-scan.png");
    if (scan) break;
  }
  if (scan) {
    await page.goto(`${web}/en?batch=${scan.batch_id}&invoice=${scan.id}`);
    await page.getByText("INV-0021", { exact: true }).first().waitFor();
    await shot("06-invoiceflow-processing");
    await page.goto(`${web}/ar?batch=${scan.batch_id}&invoice=${scan.id}`);
    await page.getByText("INV-0021", { exact: true }).first().waitFor();
    await shot("10-arabic-review");
  }
  await page.goto(web + "/en/automations");
  await page.getByRole("heading", { name: "Automations", exact: true }).waitFor();
  await shot("11-automation-activity");
  await page.setViewportSize({ width: 375, height: 900 });
  await page.goto(web + "/ar/automations");
  await page.getByRole("heading", { name: "الأتمتة", exact: true }).waitFor();
  if (await page.evaluate(() => document.documentElement.scrollWidth) > 375) {
    throw new Error("Arabic automation activity overflows its mobile viewport.");
  }
  await shot("12-arabic-automation-mobile", true);
  await page.setViewportSize({ width: 1250, height: 950 });
  const from = await mailSearch("from:automation@example.test");
  await emailMessage(from.find((message) => message.Subject.startsWith("Invoice ready for review")),
    "07-human-review-notification");
  await emailMessage(from.find((message) => message.Subject.startsWith("فاتورة تحتاج إلى مراجعة") ||
    message.Subject.startsWith("تذكير بمراجعة فاتورة")), "13-arabic-notification");
  const report = from.find((message) => message.Attachments && message.Subject.startsWith("Invoice financial report"));
  await emailMessage(report, "08-financial-management-email", true);
  await emailMessage(from.find((message) => message.Attachments && message.Subject.startsWith("التقرير المالي")),
    "14-arabic-management-email", true);
  if (report) {
    await page.goto(`${mailpit}/view/${report.ID}`);
    const file = page.getByText(/invoiceflow-\d{4}-\d{2}-\d{2}\.xlsx/).first();
    await file.waitFor({ state: "attached" });
    const toggle = page.getByRole("button", { name: "Show attachment details", exact: true });
    if (await toggle.isVisible()) await toggle.click();
    await file.waitFor({ timeout: 5000 }).catch(() => {});
    await shot("15-mailpit-excel-attachment");
  }
  const workflow = await readFile(resolve(output, "01-email-invoice-processing.png"), "base64");
  const app = await readFile(resolve(output, "11-automation-activity.png"), "base64");
  await page.setViewportSize({ width: 1280, height: 640 });
  await page.setContent(`<!doctype html><html lang="en"><meta charset="utf-8"><style>
    *{box-sizing:border-box} body{margin:0;background:#211d50;font:18px Arial,sans-serif;color:#f5f3ff}
    main{width:1280px;height:640px;position:relative;overflow:hidden;padding:70px 66px;background:
    radial-gradient(ellipse at 87% 20%,#5645a4 0%,transparent 62%),linear-gradient(115deg,#201944,#292359)}
    h1{font-size:64px;letter-spacing:-.05em;line-height:1;margin:0 0 42px}
    h1 span{color:#c6b7ff} h2{font-size:42px;line-height:1.13;letter-spacing:-.03em;margin:0;max-width:390px}
    p{font-size:19px;color:#ddd6ff;line-height:1.6;max-width:365px;margin:20px 0}
    img{position:absolute;border:1px solid #c7b9ff;border-radius:12px;box-shadow:0 22px 56px #14103366}
    .workflow{width:670px;top:82px;left:535px}.workspace{width:480px;top:302px;left:632px}
    </style><main><h1>Invoice<span>Flow</span></h1>
    <h2>From invoice email to approved Excel</h2>
    <p>Self-hosted n8n automation with Arabic and English OCR, human review and currency-separated reporting.</p>
    <img class="workflow" alt="Published n8n intake workflow" src="data:image/png;base64,${workflow}">
    <img class="workspace" alt="InvoiceFlow automation activity" src="data:image/png;base64,${app}">
    </main></html>`);
  await shot("social-preview");
} finally {
  await browser.close();
}
