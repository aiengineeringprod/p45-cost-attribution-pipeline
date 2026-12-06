// Captures the running console with Playwright. Run with node directly (not npx):
//   P45_E2E_KEY=<producer key> P45_OUT_DIR=<abs path to docs/screenshots> node e2e/screenshots.mjs
// The producer key is read from the environment and never written to disk.
import { mkdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { chromium, expect } from "@playwright/test";

const BASE = process.env.P45_BASE_URL || "http://127.0.0.1:5245";
const KEY = process.env.P45_PRODUCER_KEY || process.env.P45_E2E_KEY;
const OUT = process.env.P45_SCREENSHOT_DIR || process.env.P45_OUT_DIR || resolve(process.cwd(), "../docs/screenshots");
if (!KEY || !OUT) {
  console.error("Set P45_E2E_KEY and P45_OUT_DIR");
  process.exit(2);
}
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce" });
const page = await context.newPage();
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));

const shot = async (name, options = {}) => {
  await expect(page.locator("main h1")).toBeVisible();
  await page.screenshot({ path: join(OUT, `${name}.png`), fullPage: options.fullPage ?? false });
  console.log("captured", name);
};
const go = async (label) => {
  await page.getByRole("button", { name: label, exact: true }).click();
  await expect(page.locator("main h1")).toBeVisible();
};

await page.goto(BASE + "/");
await page.getByLabel("API key").fill(KEY);
await page.getByRole("button", { name: "Connect" }).click();
await page.getByText("Connected workspace").waitFor();
await page.getByRole("button", { name: "Run scenario" }).nth(0).click();
await page.getByRole("img", { name: /Usage events are ingested/ }).waitFor();
await page.getByRole("button", { name: "Run scenario" }).nth(1).click();
await page.getByText(/already|duplicate/i).first().waitFor();
await shot("cost-flow");

await go("Attribution");
await page.getByRole("table", { name: "Cost breakdown" }).waitFor();
await expect(page.getByText("balanced", { exact: true })).toBeVisible();
await shot("attribution");

await go("Tenant Totals");
await expect(page.getByRole("table")).toBeVisible();
await shot("tenant-totals");

await go("Events");
await page.getByRole("table", { name: "Recent events" }).waitFor();
await shot("events");

await go("Price Table");
await page.locator(".notice").waitFor();
await shot("price-table");

await go("About this Project");
await page.getByRole("heading", { name: "About this Project" }).waitFor();
await shot("knowledge-about", { fullPage: true });

await go("Code Explained");
await page.getByText("Read the code that is actually running").waitFor();
await page.getByRole("button", { name: "ingest.py", exact: true }).click();
await expect(page.locator(".source-code")).toContainText("def ");
await shot("code-explained");

await go("Tools & Frameworks");
await shot("tools-frameworks");

await go("Term Glossary");
await shot("term-glossary");

await go("API Explorer");
await page.getByText("/api/v1/usage/batches").first().waitFor();
await shot("api-explorer");

await go("Check My Understanding");
await page.getByRole("heading", { name: "Check My Understanding" }).waitFor();
const questions = page.locator("article.question");
await expect(questions.nth(6)).toBeVisible();
const count = await questions.count();
expect(count).toBeGreaterThanOrEqual(7);
for (let index = 0; index < count; index += 1) await questions.nth(index).getByRole("button").first().click();
await page.getByRole("button", { name: `Check all ${count} answers` }).click();
await expect(page.locator(".quiz-score[role='status']")).toContainText(`/ ${count} correct`);
await shot("check-my-understanding");

await page.setViewportSize({ width: 390, height: 844 });
await go("Cost Flow");
await expect(page.getByRole("img", { name: /Usage events are ingested/ })).toBeVisible();
await shot("mobile-cost-flow");

const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
console.log("horizontal overflow px at 390 wide:", overflow);
expect(overflow).toBeLessThanOrEqual(1);
await browser.close();
if (errors.length) {
  console.error("page errors:", errors.length);
  process.exit(1);
}
console.log("done");
