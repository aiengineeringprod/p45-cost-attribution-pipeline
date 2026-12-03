/** @vitest-environment jsdom */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import BudgetGauge from "./BudgetGauge";
import CostFlow from "./CostFlow";
import type { BatchView, BudgetView } from "./types";

afterEach(cleanup);

const budget = (overrides: Partial<BudgetView> = {}): BudgetView => ({
  tenant_id: "learning-lab", period: "2026-12", budget_usd: "0.25", spent_usd: "0.09565000", remaining_usd: "0.15435000",
  ratio: 0.3826, state: "ok", budget_source: "default", ...overrides,
});

const sentBatch: BatchView = {
  id: "b-2", status: "completed", outcome: "created", tenant_id: "learning-lab", caller_id: "meter-agent",
  idempotency_key: null, received: 72, accepted: 36, duplicates: 36, conflicts: 0, rejected: 0, priced: 36,
  unpriced: 0, cost_usd: "0.09565000", price_versions: ["fixture-2026-07"], rejections: [], request_id: "r",
  created_at: "2026-12-03T00:00:00Z", completed_at: null,
};

test("the gauge shows the true percentage and the band, even above 100 percent", () => {
  render(<BudgetGauge budget={budget({ ratio: 1.913, state: "over", spent_usd: "0.47825" })} />);
  expect(screen.getByText("191%")).toBeTruthy();
  expect(screen.getByText("Over budget")).toBeTruthy();
  expect(screen.getByText(/of \$0\.25 for 2026-12/)).toBeTruthy();
});

test("the gauge names a default budget when none is stored", () => {
  render(<BudgetGauge budget={budget()} />);
  expect(screen.getByText(/default budget/)).toBeTruthy();
  expect(screen.getByText("Within budget")).toBeTruthy();
});

test("the flow renders the five stages with the batch figures", () => {
  render(<CostFlow batch={sentBatch} busy={false} />);
  expect(screen.getByRole("img", { name: /Usage events are ingested/ })).toBeTruthy();
  expect(screen.getByText("36 new")).toBeTruthy();
  expect(screen.getByText("36 duplicate")).toBeTruthy();
  expect(screen.getByText("$0.0957 added")).toBeTruthy();
});

test("the flow shows placeholders before any batch", () => {
  render(<CostFlow batch={null} busy={false} />);
  expect(screen.getAllByText("waiting for a batch").length).toBeGreaterThan(0);
});
