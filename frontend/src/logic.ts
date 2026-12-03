import type { BatchView, BudgetState, Meter } from "./types";

export const METERS: Meter[] = ["input_tokens", "output_tokens", "tool_calls", "compute_seconds"];
export const TOKEN_METERS: Meter[] = ["input_tokens", "output_tokens"];
export const METER_LABEL: Record<Meter, string> = {
  input_tokens: "Input tokens",
  output_tokens: "Output tokens",
  tool_calls: "Tool calls",
  compute_seconds: "Compute seconds",
};
export const WARNING_RATIO = 0.8;

const REASON_LABELS: Record<string, string> = {
  ok: "Priced",
  no_rate: "No rate for this meter and model",
  no_price_version: "No price version covers this time",
  cross_tenant: "Claimed another tenant (rejected)",
  event_id_conflict: "Same event ID with a different payload (rejected)",
};

export const reasonLabel = (reason: string): string => REASON_LABELS[reason] ?? reason.replaceAll("_", " ");

/** Money from the API arrives as a decimal string. Display rounds; storage keeps eight places. */
export function formatUsd(value: string | number, digits = 4): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return "$" + (0).toFixed(digits);
  // Half-up on the decimal, with a small epsilon so binary floats such as 0.09565 round as people expect.
  const scale = 10 ** digits;
  const rounded = Math.round(amount * scale + 1e-9) / scale;
  return "$" + rounded.toFixed(digits);
}

export function formatCount(value: number): string {
  return Math.round(value).toLocaleString("en-US");
}

/** Share of the budget spent, clamped to 0..1 for drawing. The raw ratio can exceed 1 when over budget. */
export function gaugeFraction(ratio: number): number {
  if (!Number.isFinite(ratio) || ratio < 0) return 0;
  return Math.min(1, ratio);
}

/** Dash geometry for a half-circle arc of the given radius. */
export function arcDash(fraction: number, radius: number): { length: number; filled: number } {
  const length = Math.PI * radius;
  return { length, filled: length * gaugeFraction(fraction) };
}

export function budgetTone(state: BudgetState): BudgetState {
  return state;
}

export function percentOf(value: number, max: number): number {
  if (max <= 0) return 0;
  return Math.min(100, Math.max(0, (value / max) * 100));
}

export function currentPeriod(date: Date = new Date()): string {
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}`;
}

export function isValidPeriod(value: string): boolean {
  return /^\d{4}-(0[1-9]|1[0-2])$/.test(value);
}

const LABEL = /^[a-z][a-z0-9._-]{0,63}$/;

export interface EventDraft {
  agent: string;
  task: string;
  feature: string;
  quantity: number;
  meter: Meter;
  model: string;
}

/** Mirrors the server contract so the form explains the problem before a round trip. */
export function validateEventDraft(draft: EventDraft): string | null {
  if (!LABEL.test(draft.agent)) return "Agent must be a lowercase label such as planner.";
  if (draft.task && !LABEL.test(draft.task)) return "Task must be a lowercase label such as t-101.";
  if (draft.feature && !LABEL.test(draft.feature)) return "Feature must be a lowercase label such as chat.";
  if (!Number.isFinite(draft.quantity) || draft.quantity < 0 || draft.quantity > 1_000_000_000) {
    return "Quantity must be between 0 and 1,000,000,000.";
  }
  if (Math.round(draft.quantity * 1000) !== draft.quantity * 1000) return "Quantity allows at most three decimal places.";
  if (TOKEN_METERS.includes(draft.meter) && !draft.model) return "Token meters need a model so they can be priced.";
  return null;
}

export interface FlowStage {
  id: "raw" | "ingest" | "price" | "attribute" | "aggregate";
  title: string;
  figures: string[];
}

/** The five stages of the animated flow, with the figures from the last batch (or placeholders). */
export function flowStages(batch: BatchView | null): FlowStage[] {
  if (!batch) {
    return [
      { id: "raw", title: "Raw usage events", figures: ["tokens", "tool calls", "compute seconds"] },
      { id: "ingest", title: "Ingest and dedupe", figures: ["waiting for a batch"] },
      { id: "price", title: "Price by version", figures: ["waiting for a batch"] },
      { id: "attribute", title: "Attribute", figures: ["tenant, agent", "task, feature"] },
      { id: "aggregate", title: "Aggregate in Postgres", figures: ["additive totals"] },
    ];
  }
  return [
    { id: "raw", title: "Raw usage events", figures: [batch.received + " received"] },
    {
      id: "ingest",
      title: "Ingest and dedupe",
      figures: [batch.accepted + " new", batch.duplicates + " duplicate", batch.conflicts + batch.rejected + " refused"],
    },
    {
      id: "price",
      title: "Price by version",
      figures: [batch.priced + " priced", batch.unpriced + " unpriced", batch.price_versions.join(", ") || "no version"],
    },
    { id: "attribute", title: "Attribute", figures: [batch.accepted + " attributed", "tenant, agent", "task, feature"] },
    { id: "aggregate", title: "Aggregate", figures: [formatUsd(batch.cost_usd) + " added", "idempotent upsert"] },
  ];
}

export function outcomeHeadline(batch: BatchView): string {
  if (batch.outcome === "replayed") return "Replayed: the stored result was returned and nothing was added.";
  if (batch.accepted === 0 && batch.duplicates > 0) return "All events were already recorded. No cost was added twice.";
  return batch.accepted + " new events attributed for " + formatUsd(batch.cost_usd) + ".";
}
