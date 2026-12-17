import { expect, test, type Page } from "@playwright/test";
import { mkdir, readdir, readFile } from "node:fs/promises";
import path from "node:path";

const fixtures = path.resolve(process.env.INVOICEFLOW_FIXTURES ?? "../qa-results/demo-files");
const screens = path.resolve(process.env.INVOICEFLOW_SCREENSHOTS ?? "../qa-results/screenshots");

async function upload(page: Page, name: string, files: string[]) {
  await page.getByRole("button", { name: "Upload files", exact: true }).last().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Batch name").fill(name);
  await dialog.locator("input[type=file]").setInputFiles(files);
  await dialog.getByRole("button", { name: "Start processing" }).click();
}

async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
}

async function settled(page: Page) {
  await expect(page.getByText(/^\d+ files? processing$/)).toHaveCount(0, { timeout: 45_000 });
}

test("upload 30 documents, review OCR, preserve originals and export 25", async ({ page }) => {
  const consoleErrors: string[] = [];
  const failedRequests: string[] = [];
  page.on("pageerror", (error) => consoleErrors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") consoleErrors.push(message.text()); });
  page.on("response", (response) => {
    if (response.status() >= 400 && response.url().includes("/api/")) failedRequests.push(response.url());
  });
  page.on("requestfailed", (request) => {
    if (request.failure()?.errorText !== "net::ERR_ABORTED") failedRequests.push(request.url());
  });

  await mkdir(screens, { recursive: true });
  await page.goto("/en");
  await expect(page.getByText("Add invoices to get started")).toBeVisible();
  await page.screenshot({ path: path.join(screens, "empty-en.png") });
  const fixturesFiles = (await readdir(fixtures)).sort().map((name) => path.join(fixtures, name));
  expect(fixturesFiles).toHaveLength(30);
  await upload(page, "Acceptance batch", fixturesFiles);
  await expect(page.getByTestId("count-All")).toHaveText("30");
  await settled(page);
  await expect(page.getByTestId("count-Approved")).toHaveText("20");
  await expect(page.getByTestId("count-Review")).toHaveText("7");
  await expect(page.getByTestId("count-Duplicate")).toHaveText("2");
  await expect(page.getByTestId("count-Failed")).toHaveText("1");
  await page.reload();
  await expect(page.getByTestId("count-Review")).toHaveText("7");
  const batchList = await (await page.request.get("/api/batches")).json();
  const demo = batchList.find((item: { name: string }) => item.name === "Acceptance batch");
  const before = await (await page.request.get(`/api/batches/${demo.id}`)).json();

  await page.getByRole("button", { name: /Failed/ }).first().click();
  await expect(page.getByText("This file could not be opened or read.")).toBeVisible();
  await page.getByRole("button", { name: /Duplicate/ }).first().click();
  await expect(page.getByText(/Duplicate records are excluded/)).toBeVisible();
  await page.getByRole("button", { name: /Needs review/ }).first().click();

  const queue = page.getByRole("region", { name: "Invoices", exact: true });
  await queue.getByRole("button", { name: /INV-0026/ }).click();
  await expect(page.getByText("Total differs from subtotal plus VAT by more than 0.01.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve invoice" })).toBeDisabled();
  await expect(page.getByRole("img", { name: /26-en-text.pdf/ })).toBeVisible();
  await page.screenshot({ path: path.join(screens, "review-en.png") });
  await page.getByRole("button", { name: "Next invoice" }).click();
  await expect(page.getByRole("heading", { name: "INV-0027" })).toBeVisible();
  await page.getByRole("button", { name: "Previous invoice" }).click();
  await expect(page.getByRole("heading", { name: "INV-0026" })).toBeVisible();
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(page.getByText("125%", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Zoom out" }).click();
  await page.getByRole("button", { name: "Fit" }).click();
  await expect(page.getByText("100%", { exact: true })).toBeVisible();
  await page.getByLabel("Total amount").fill("569.36");
  await page.getByRole("button", { name: "Next invoice" }).click();
  await expect(page.getByRole("alertdialog").or(page.getByRole("dialog"))).toContainText("Discard unsaved edits?");
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByLabel("Total amount")).toHaveValue("569.36");
  await expect(page.getByRole("heading", { name: "INV-0026" })).toBeVisible();
  await page.getByRole("button", { name: "Next invoice" }).click();
  await page.getByRole("button", { name: "Discard changes" }).click();
  await expect(page.getByRole("heading", { name: "INV-0027" })).toBeVisible();

  await queue.getByRole("button", { name: /INV-0022/ }).click();
  await expect(page.getByRole("img", { name: /22-ar-scan.png/ })).toBeVisible();
  const scan = before.documents.find((item: { name: string }) => item.name === "22-ar-scan.png");
  const old = await (await page.request.get(`/api/documents/${scan.id}`)).json();
  await page.getByRole("link", { name: "العربية" }).click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(page.getByRole("heading", { name: "INV-0022" })).toBeVisible();
  await expect(page.getByLabel("المورّد")).toHaveValue("شركة النور");
  await expect(page.getByLabel("رقم الفاتورة")).toHaveAttribute("dir", "ltr");
  await noOverflow(page);
  await page.screenshot({ path: path.join(screens, "review-ar.png") });

  await page.setViewportSize({ width: 375, height: 850 });
  await noOverflow(page);
  await page.getByRole("button", { name: "المستند الأصلي", exact: true }).click();
  await expect(page.getByRole("img", { name: /22-ar-scan.png/ })).toBeVisible();
  await page.getByRole("button", { name: "بيانات الفاتورة", exact: true }).click();
  await page.getByLabel("المجموع الفرعي").fill("474.25");
  await page.getByLabel("مبلغ الضريبة").fill("23.71");
  await page.getByLabel("المبلغ الإجمالي").fill("497.96");
  await page.getByRole("button", { name: "المستند الأصلي", exact: true }).click();
  await page.getByRole("button", { name: "بيانات الفاتورة", exact: true }).click();
  await expect(page.getByLabel("المبلغ الإجمالي")).toHaveValue("497.96");
  await page.getByRole("button", { name: "حفظ التغييرات" }).click();
  await expect(page.getByRole("button", { name: "اعتماد الفاتورة" })).toBeEnabled();
  await page.getByText("سجل التصحيحات").click();
  await expect(page.getByText("497.96", { exact: true })).toBeVisible();
  await page.getByLabel("المبلغ الإجمالي").scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(screens, "mobile-ar.png") });
  const approved = page.getByRole("button", { name: "اعتماد الفاتورة" });
  await approved.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("count-Approved")).toHaveText("21");
  const corrected = await (await page.request.get(`/api/documents/${scan.id}`)).json();
  expect(corrected.original).toEqual(old.original);
  expect(corrected.raw_values).toEqual(old.raw_values);
  expect(corrected.history).toHaveLength(1);
  await page.getByRole("link", { name: "English" }).click();
  await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  await noOverflow(page);
  await page.screenshot({ path: path.join(screens, "mobile-en.png") });

  await page.setViewportSize({ width: 1440, height: 1000 });
  for (const number of [21, 23, 24, 25]) {
    const row = queue.getByRole("button", { name: new RegExp(`INV-00${number}`) });
    await row.click();
    await expect(page.getByRole("heading", { name: `INV-00${number}` })).toBeVisible();
    await page.getByRole("button", { name: "Approve invoice" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Invoice approved." })).toBeVisible();
  }
  await expect(page.getByTestId("count-Approved")).toHaveText("25");
  await expect(page.getByTestId("count-Review")).toHaveText("2");
  await expect(page.getByTestId("total-SAR")).toHaveText("4,802.72");
  await expect(page.getByTestId("total-AED")).toHaveText("4,047.72");

  const after = await (await page.request.get(`/api/batches/${demo.id}`)).json();
  expect(before.documents.map((row: { id: number }) => row.id)).toEqual(after.documents.map((row: { id: number }) => row.id));
  const starter = page.getByRole("button", { name: "Export XLSX", exact: true });
  for (const format of ["CSV", "XLSX"]) {
    await starter.click();
    const [download] = await Promise.all([
      page.waitForEvent("download"), page.getByRole("link", { name: `Export ${format}` }).click(),
    ]);
    const output = await download.path();
    expect(output).toBeTruthy();
    if (format === "CSV") {
      const content = await readFile(output!, "utf8");
      expect(content.trimEnd().split(/\r?\n/)).toHaveLength(26);
      expect(content).toContain("شركة النور,0007");
    } else {
      expect((await readFile(output!)).subarray(0, 2).toString()).toBe("PK");
    }
  }
  await page.getByRole("searchbox", { name: "Search invoices" }).or(page.getByRole("textbox", { name: "Search invoices" }))
    .fill("nothing matches");
  await expect(page.getByText("No invoices match your filters.")).toBeVisible();
  expect(consoleErrors).toEqual([]);
  expect(failedRequests).toEqual([]);
});

test("interrupted upload retries the committed batch and corrected totals persist", async ({ page }) => {
  await page.goto("/en");
  let committed = "";
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Fetch.enable", { patterns: [{ urlPattern: "*/api/batches", requestStage: "Response" }] });
  cdp.on("Fetch.requestPaused", async ({ request, requestId, responseStatusCode }) => {
    if (request.method !== "POST" || committed || responseStatusCode !== 201) {
      await cdp.send("Fetch.continueResponse", { requestId });
      return;
    }
    const body = await cdp.send("Fetch.getResponseBody", { requestId });
    committed = JSON.parse(body.base64Encoded ? Buffer.from(body.body, "base64").toString() : body.body).id;
    await cdp.send("Fetch.failRequest", { requestId, errorReason: "ConnectionReset" });
  });
  const correction = path.resolve("../fixtures/correction.pdf");
  await upload(page, "Correction batch", [correction]);
  await expect(page.getByText(/The upload was interrupted/)).toBeVisible();
  await cdp.detach();
  await page.getByRole("button", { name: "Retry upload" }).click();
  await expect(page.getByTestId("count-All")).toHaveText("1");
  await settled(page);
  const items = await (await page.request.get("/api/batches")).json();
  expect(items.filter((item: { name: string }) => item.name === "Correction batch")).toHaveLength(1);
  expect(items.find((item: { id: string }) => item.id === committed)).toBeTruthy();
  await expect(page.getByRole("button", { name: "Approve invoice" })).toBeDisabled();
  await page.getByLabel("Total amount").fill("115.00");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("button", { name: "Approve invoice" })).toBeEnabled();
  await page.reload();
  await expect(page.getByLabel("Total amount")).toHaveValue("115.00");
  await page.getByText("Correction history").click();
  await expect(page.getByText("115.02", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Approve invoice" }).click();
  await expect(page.getByTestId("count-Approved")).toHaveText("1");
});

test("Arabic upload dialog restores focus to its keyboard trigger", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 850 });
  await page.goto("/ar");
  const trigger = page.getByRole("button", { name: "رفع الملفات", exact: true }).last();
  await trigger.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toHaveAttribute("dir", "rtl");
  await expect(dialog.getByRole("button", { name: "إغلاق", exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(trigger).toBeFocused();
});
