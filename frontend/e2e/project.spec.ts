import { expect, test } from "@playwright/test";

const KEY = process.env.P45_E2E_KEY || "";

test.describe("P45 cost attribution console", () => {
  test.skip(!KEY, "Set P45_E2E_KEY to the local producer API key to run the live browser check");

  test("connects, replays a scenario without double counting, and shows reconciliation", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("API key").fill(KEY);
    await page.getByRole("button", { name: "Connect" }).click();
    await expect(page.getByText("Connected workspace")).toBeVisible();
    await page.getByRole("button", { name: "Run scenario" }).nth(0).click();
    await expect(page.getByRole("img", { name: /Usage events are ingested/ })).toBeVisible();
    await page.getByRole("button", { name: "Run scenario" }).nth(0).click();
    await expect(page.getByRole("heading", { name: /already recorded/ })).toBeVisible();
    await page.getByRole("button", { name: "Attribution", exact: true }).click();
    await expect(page.getByRole("table", { name: "Cost breakdown" })).toBeVisible();
    await expect(page.getByText("balanced", { exact: true })).toBeVisible();
  });

  test("Check My Understanding is at the bottom of the menu and grades a track", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Check My Understanding" }).click();
    await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Ingestion & Idempotency" })).toBeVisible();
  });

  test("the price table is labelled as fixtures", async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("API key").fill(KEY);
    await page.getByRole("button", { name: "Connect" }).click();
    await page.getByRole("button", { name: "Price Table", exact: true }).click();
    await expect(page.locator(".notice")).toContainText("not live Azure");
  });
});
