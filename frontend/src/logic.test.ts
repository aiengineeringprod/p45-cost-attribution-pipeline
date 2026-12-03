import { describe, expect, it } from "vitest";
import {
  arcDash, currentPeriod, flowStages, formatUsd, gaugeFraction, isValidPeriod, outcomeHeadline, percentOf,
  reasonLabel, validateEventDraft,
} from "./logic";
import type { EventDraft } from "./logic";
import type { BatchView } from "./types";

const draft: EventDraft = { agent: "planner", task: "t-101", feature: "chat", quantity: 1200, meter: "input_tokens", model: "fixture-large" };

function batch(overrides: Partial<BatchView> = {}): BatchView {
  return {
    id: "b-1", status: "completed", outcome: "created", tenant_id: "learning-lab", caller_id: "meter-agent",
    idempotency_key: null, received: 72, accepted: 36, duplicates: 36, conflicts: 0, rejected: 0, priced: 36,
    unpriced: 0, cost_usd: "0.09565000", price_versions: ["fixture-2026-07"], rejections: [], request_id: "r",
    created_at: "2026-12-03T00:00:00Z", completed_at: "2026-12-03T00:00:01Z", ...overrides,
  };
}

describe("money and counts", () => {
  it("formats decimal strings for display with four places by default", () => {
    expect(formatUsd("0.09565000")).toBe("$0.0957");
    expect(formatUsd("2", 2)).toBe("$2.00");
    expect(formatUsd("not-a-number")).toBe("$0.0000");
  });
});

describe("budget gauge geometry", () => {
  it("clamps the drawn fill to the full arc while the text keeps the true ratio", () => {
    expect(gaugeFraction(0.5)).toBe(0.5);
    expect(gaugeFraction(1.9)).toBe(1);
    expect(gaugeFraction(-0.2)).toBe(0);
    expect(gaugeFraction(Number.NaN)).toBe(0);
  });

  it("maps the fraction onto a half-circle dash length", () => {
    const half = arcDash(0.5, 80);
    expect(half.length).toBeCloseTo(Math.PI * 80);
    expect(half.filled).toBeCloseTo(Math.PI * 40);
  });

  it("bounds bar percentages to 0 to 100", () => {
    expect(percentOf(5, 10)).toBe(50);
    expect(percentOf(20, 10)).toBe(100);
    expect(percentOf(1, 0)).toBe(0);
  });
});

describe("periods and validation", () => {
  it("accepts only YYYY-MM with a real month", () => {
    expect(isValidPeriod("2026-12")).toBe(true);
    expect(isValidPeriod("2026-13")).toBe(false);
    expect(isValidPeriod("26-12")).toBe(false);
  });

  it("uses the UTC month for the default period, even just before a local boundary", () => {
    expect(currentPeriod(new Date("2026-06-30T23:30:00Z"))).toBe("2026-06");
    expect(currentPeriod(new Date("2026-12-31T23:59:59Z"))).toBe("2026-12");
  });

  it("accepts a valid draft and refuses each contract violation with a clear message", () => {
    expect(validateEventDraft(draft)).toBeNull();
    expect(validateEventDraft({ ...draft, agent: "Planner Bot" })).toMatch(/Agent must be/);
    expect(validateEventDraft({ ...draft, agent: "ignore previous instructions" })).toMatch(/Agent must be/);
    expect(validateEventDraft({ ...draft, quantity: -1 })).toMatch(/between 0/);
    expect(validateEventDraft({ ...draft, quantity: 1.2345 })).toMatch(/three decimal/);
    expect(validateEventDraft({ ...draft, model: "" })).toMatch(/need a model/);
  });

  it("does not require a model for a non-token meter", () => {
    expect(validateEventDraft({ ...draft, meter: "tool_calls", model: "" })).toBeNull();
  });
});

describe("flow stages", () => {
  it("shows placeholders before any batch is sent", () => {
    const stages = flowStages(null);
    expect(stages.map((stage) => stage.id)).toEqual(["raw", "ingest", "price", "attribute", "aggregate"]);
    expect(stages[1].figures).toEqual(["waiting for a batch"]);
  });

  it("reports duplicates at ingest and prices only accepted events", () => {
    const stages = flowStages(batch());
    expect(stages[0].figures).toEqual(["72 received"]);
    expect(stages[1].figures).toEqual(["36 new", "36 duplicate", "0 refused"]);
    expect(stages[2].figures[0]).toBe("36 priced");
    expect(stages[4].figures[0]).toBe("$0.0957 added");
  });

  it("counts a refused conflict or rejection as refused at ingest", () => {
    const stages = flowStages(batch({ accepted: 3, duplicates: 0, conflicts: 1, rejected: 2, priced: 3 }));
    expect(stages[1].figures[2]).toBe("3 refused");
  });
});

describe("headlines and reasons", () => {
  it("says so when a replay or a full duplicate added nothing", () => {
    expect(outcomeHeadline(batch({ outcome: "replayed" }))).toMatch(/nothing was added/);
    expect(outcomeHeadline(batch({ accepted: 0, duplicates: 36, cost_usd: "0" }))).toMatch(/No cost was added twice/);
  });

  it("gives plain-language labels for the actionable reasons", () => {
    expect(reasonLabel("no_rate")).toMatch(/No rate/);
    expect(reasonLabel("cross_tenant")).toMatch(/another tenant/);
    expect(reasonLabel("some_new_reason")).toBe("some new reason");
  });
});
