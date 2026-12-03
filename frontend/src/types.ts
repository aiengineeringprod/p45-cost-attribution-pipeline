export type Role = "reader" | "producer" | "finops";
export type Meter = "input_tokens" | "output_tokens" | "tool_calls" | "compute_seconds";
export type BudgetState = "ok" | "warning" | "over";
export type AttributionBy = "agent" | "task" | "feature" | "meter" | "price_version" | "model";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: Role;
  price_version: string;
  contract: string;
}

export interface Rejection {
  event_id: string;
  reason: string;
}

export interface BatchView {
  id: string;
  status: "in_progress" | "completed";
  outcome: "created" | "replayed";
  tenant_id: string;
  caller_id: string;
  idempotency_key: string | null;
  received: number;
  accepted: number;
  duplicates: number;
  conflicts: number;
  rejected: number;
  priced: number;
  unpriced: number;
  cost_usd: string;
  price_versions: string[];
  rejections: Rejection[];
  request_id: string;
  created_at: string;
  completed_at: string | null;
}

export interface BreakdownRow {
  key: string;
  event_count: number;
  quantity: string;
  cost_usd: string;
}

export interface BudgetView {
  tenant_id: string;
  period: string;
  budget_usd: string;
  spent_usd: string;
  remaining_usd: string;
  ratio: number;
  state: BudgetState;
  budget_source: "stored" | "default";
}

export interface TenantTotal {
  tenant_id: string;
  period: string;
  event_count: number;
  cost_usd: string;
  budget_usd: string;
  ratio: number;
  state: BudgetState;
}

export interface Reconciliation {
  tenant_id: string;
  period: string;
  raw_events: number;
  attributed_events: number;
  aggregate_events: number;
  raw_quantity: string;
  aggregate_quantity: string;
  attributed_cost_usd: string;
  aggregate_cost_usd: string;
  balanced: boolean;
}

export interface EventView {
  event_id: string;
  batch_id: string;
  agent_id: string;
  task_id: string;
  feature: string;
  meter: Meter;
  model: string;
  quantity: string;
  occurred_at: string;
  status: "priced" | "unpriced";
  reason: string;
  price_version: string;
  unit_price: string;
  cost_usd: string;
}

export interface PriceRate {
  meter: Meter;
  model: string;
  unit_size: number;
  unit_price_usd: string;
}

export interface PriceVersion {
  version: string;
  effective_from: string;
  effective_to: string | null;
  in_force_now: boolean;
  rates: PriceRate[];
}

export interface PriceTable {
  source: string;
  currency: string;
  versions: PriceVersion[];
}

export interface ScenarioSummary {
  name: string;
  title: string;
  description: string;
  expected_events: number;
  expected_rejected: number;
  expected_duplicates: number;
  expected_cost_usd: string;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}
