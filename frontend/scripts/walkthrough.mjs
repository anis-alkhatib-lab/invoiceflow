import { chromium, expect as baseExpect } from "@playwright/test";
import { mkdir, readdir, copyFile } from "node:fs/promises";
import path from "node:path";

const baseURL = process.env.INVOICEFLOW_WEB ?? "http://127.0.0.1:3000";
const fixtures = path.resolve(process.env.INVOICEFLOW_FIXTURES ?? "../qa-results/demo-files");
const output = path.resolve(process.env.INVOICEFLOW_WALKTHROUGH ?? "../docs/walkthrough.webm");
const temp = path.resolve("../qa-results/walkthrough");
const expect = baseExpect.configure({ timeout: 25_000 });
await mkdir(temp, { recursive: true });

const browser = await chromium.launch();
const context = await browser.newContext({
  baseURL,
  viewport: { width: 1440, height: 1000 },
  recordVideo: { dir: temp, size: { width: 1440, height: 1000 } },
});
const page = await context.newPage();
const began = performance.now();

async function at(second) {
  const wait = second * 1000 - (performance.now() - began);
  if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait));
}

async function caption(label) {
  await page.evaluate((text) => {
    let banner = document.querySelector("[data-caption]");
    if (!banner) {
      banner = document.createElement("div");
      banner.setAttribute("data-caption", "");
      banner.setAttribute("dir", "ltr");
      banner.style.cssText = "position:fixed;bottom:22px;left:228px;z-index:20;max-width:570px;padding:12px 17px;border-radius:9px;background:#28213f;color:white;box-shadow:0 6px 24px #15112a4d;font:600 16px/1.35 'DM Sans Variable',sans-serif;pointer-events:none";
      document.body.append(banner);
    }
    banner.textContent = text;
  }, label);
}

async function prepare(name, files) {
  await page.getByRole("button", { name: "Upload files", exact: true }).last().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Batch name").fill(name);
  await dialog.locator("input[type=file]").setInputFiles(files);
  return dialog.getByRole("button", { name: "Start processing" });
}

try {
  await page.goto("/en");
  await expect(page.getByText("Add invoices to get started")).toBeVisible();
  await caption("InvoiceFlow · Arabic and English invoice review on a local CPU");
  await at(5);
  const files = (await readdir(fixtures)).sort().map((name) => path.join(fixtures, name));
  const process = await prepare("November invoices", files);
  await caption("Upload 30 synthetic PDF, PNG and JPEG files in one batch.");
  await at(12);
  await process.click();
  await caption("InvoiceFlow reads PDF text first and runs local OCR on scans.");
  await expect(page.getByTestId("count-Approved")).toHaveText("20");
  await expect(page.getByTestId("count-Review")).toHaveText("7");

  await at(21);
  await page.getByRole("button", { name: /Duplicate/ }).first().click();
  await caption("Two copies match earlier records and are excluded from export.");
  await at(28);
  await page.getByRole("button", { name: /Needs review/ }).first().click();
  const queue = page.getByRole("region", { name: "Invoices", exact: true });
  await queue.getByRole("button", { name: /INV-0026/ }).click();
  await expect(page.getByRole("button", { name: "Approve invoice" })).toBeDisabled();
  await caption("A total that differs from subtotal plus VAT blocks approval.");

  await at(36);
  await queue.getByRole("button", { name: /INV-0022/ }).click();
  await expect(page.getByLabel("Supplier")).toHaveValue("شركة النور");
  await caption("Compare the Arabic scan with the extracted values. Three amounts need correction.");
  await at(43);
  await page.getByLabel("Subtotal").fill("474.25");
  await page.getByLabel("VAT amount").fill("23.71");
  await page.getByLabel("Total amount").fill("497.96");
  await page.getByRole("button", { name: "Save changes" }).click();
  await caption("Enter the printed amounts. The raw OCR readings remain visible.");
  await at(50);
  await page.getByRole("button", { name: "Approve invoice" }).click();
  await expect(page.getByTestId("count-Approved")).toHaveText("21");
  await caption("Confirm each scan explicitly. Five approvals bring the export to 25 records.");
  for (const [index, invoice] of [21, 23, 24, 25].entries()) {
    await at(53 + index * 2);
    await queue.getByRole("button", { name: new RegExp(`INV-00${invoice}`) }).click();
    await page.getByRole("button", { name: "Approve invoice" }).click();
  }
  await expect(page.getByTestId("count-Approved")).toHaveText("25");

  await at(62);
  const correction = await prepare("Correction example", [path.resolve("../fixtures/correction.pdf")]);
  await correction.click();
  await expect(page.getByLabel("Total amount")).toHaveValue("115.02");
  await caption("In a separate batch, the printed total of 115.02 is outside the 0.01 tolerance.");
  await at(69);
  await page.getByLabel("Total amount").fill("115.00");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("button", { name: "Approve invoice" })).toBeEnabled();
  await page.getByText("Correction history").click();
  await caption("Saving 115.00 clears the error and records the original value.");
  await at(76);
  await page.getByRole("button", { name: "Approve invoice" }).click();
  await expect(page.getByTestId("count-Approved")).toHaveText("1");
  await page.getByRole("button", { name: /November invoices/ }).click();
  await expect(page.getByTestId("count-Approved")).toHaveText("25");

  await at(82);
  await page.getByRole("button", { name: "Export XLSX", exact: true }).click();
  await caption("Download CSV or XLSX. The 25 approved rows reconcile to separate SAR and AED totals.");
  await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Export XLSX" }).click(),
  ]);
  await at(90);
  const video = page.video();
  await context.close();
  await copyFile(await video.path(), output);
  console.log(output);
} finally {
  await browser.close();
}
