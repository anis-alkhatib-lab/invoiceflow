import { chromium, selectors } from "../../frontend/node_modules/playwright/index.mjs";
import { mkdir, readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";

const [scope, concurrency = "1"] = process.argv.slice(2);
const workflows = { ingest: "InvoiceFlow-Email-v1", review: "InvoiceFlow-Review-v1", report: "InvoiceFlow-Reports-v1" };
if (!workflows[scope] || !["1", "2"].includes(concurrency)) {
  throw new Error("Usage: node n8n/scripts/trigger.mjs ingest|review|report [1|2]");
}
const origin = process.env.INVOICEFLOW_N8N_URL ?? "http://127.0.0.1:5679";
const state = process.env.INVOICEFLOW_N8N_BROWSER_STATE;
const owner = process.env.INVOICEFLOW_N8N_OWNER_FILE;
selectors.setTestIdAttribute("data-test-id");
const browser = await chromium.launch();
try {
  const hasState = state && await readFile(state).then(() => true, () => false);
  const context = await browser.newContext(hasState ? { storageState: state } : {});
  if (!hasState) {
    if (!owner) throw new Error("Set INVOICEFLOW_N8N_OWNER_FILE or INVOICEFLOW_N8N_BROWSER_STATE.");
    const account = JSON.parse(await readFile(owner, "utf8"));
    const login = await context.newPage();
    await login.goto(origin + "/signin");
    await login.locator("input[type=email]").fill(account.email);
    await login.locator("input[type=password]").fill(account.password);
    await login.getByRole("button", { name: "Sign in", exact: true }).click();
    await login.waitForURL(/\/(home|workflows|projects)/);
    if (state) {
      await mkdir(dirname(resolve(state)), { recursive: true });
      await context.storageState({ path: state });
    }
  }
  const pages = await Promise.all(Array.from({ length: Number(concurrency) }, () => context.newPage()));
  const triggers = await Promise.all(pages.map(async (page) => {
    await page.goto(`${origin}/workflow/${workflows[scope]}`);
    await page.getByTestId("zoom-to-fit").click();
    const trigger = page.getByTestId("execute-workflow-button-Run manually");
    await trigger.waitFor({ state: "attached" });
    return page;
  }));
  const executions = await Promise.all(triggers.map(async (page) => {
    const response = page.waitForResponse((response) =>
      response.request().method() === "POST" && /\/workflows(?:\/[^/]+)?\/run$/.test(new URL(response.url()).pathname));
    await page.getByTestId("execute-workflow-button-Run manually").dispatchEvent("click");
    const result = await response;
    if (!result.ok()) throw new Error(`The n8n editor rejected the run with status ${result.status()}`);
    await page.getByText("Workflow executed successfully", { exact: true }).waitFor({ timeout: 150_000 });
    return (await result.json()).data;
  }));
  console.log(JSON.stringify(executions));
} finally {
  await browser.close();
}
