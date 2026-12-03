export interface Question {
  prompt: string;
  options: string[];
  correct: number;
  explanation: string;
}

export const glossary: [string, string][] = [
  ["Usage event", "One metered fact: an event ID, agent, optional task and feature, a meter, a quantity and the time it occurred. It holds no prompt or completion text."],
  ["Meter", "The unit being counted: input tokens, output tokens, tool calls or compute seconds. Each meter has its own rate in the price table."],
  ["Event ID", "The producer-assigned identifier. Together with the tenant it is the idempotency key for usage."],
  ["Duplicate", "A repeat of an event with an identical payload. It is recorded once and adds no cost on the repeat."],
  ["Conflict", "The same event ID with a different payload. It is rejected and the stored fact is never overwritten."],
  ["Price version", "A named set of rates with a validity window. The version in force at the event time prices the event."],
  ["Half-open window", "A validity range that includes its start and excludes its end, so one instant belongs to exactly one version."],
  ["Unpriced", "Usage with no rate or no covering version. It is stored with cost zero and a reason, so quantities still reconcile."],
  ["Attribution", "Assigning a priced cost to tenant, agent, task and feature. Each accepted event gets exactly one attribution row."],
  ["unassigned", "The bucket for a missing task or feature label. Cost in this bucket still counts toward the totals."],
  ["Aggregate", "An additive total per tenant, period, dimension, meter and price version, kept in PostgreSQL."],
  ["Reconciliation", "The check that raw events, attribution rows and aggregates agree on counts, quantities and cost."],
  ["Budget gauge", "Spend divided by the tenant's monthly budget. It turns warning at 80% and over at 100%. It is advisory, not a hard stop."],
  ["Fixture price table", "The offline price file used for learning. Its numbers are illustrative and are not live Azure prices."],
  ["Cross-tenant claim", "An event that names another tenant. It is rejected because the tenant comes from the credential."],
  ["Unknown outcome", "A commit whose result the server cannot confirm. The client retries with the same Idempotency-Key, and deduplication keeps totals exact."],
];

export const tools: [string, string, string][] = [
  ["FastAPI", "Typed routes, dependency-based authentication and generated OpenAPI with summaries and tags.", "API"],
  ["Pydantic v2", "Strict contracts that reject unknown fields and enforce quantity precision, batch size and deadline bounds.", "Contracts"],
  ["Python decimal", "Exact money arithmetic with an explicit rounding mode. Floats are never used for cost.", "Core"],
  ["SQLAlchemy 2 + asyncpg", "Async connections and explicit SQL for conflict-safe inserts, batch claims and additive upserts.", "Data"],
  ["PostgreSQL 16", "The store for usage events, attribution rows, aggregates, budgets and batch claims.", "Storage"],
  ["OpenTelemetry", "One span per stage: ingest, price, attribute and aggregate, for latency and decision tracing.", "Observability"],
  ["Prometheus client", "Counters for dispositions, priced reasons and cost, plus stage duration histograms.", "Metrics"],
  ["React 19 + Vite", "The single-page console: an animated flow, the budget gauge and the knowledge base.", "UI"],
  ["Vitest + Testing Library", "Unit tests for the logic, the quiz state and the gauge geometry.", "Tests"],
  ["Playwright", "Browser checks and screenshots of the running console.", "Tests"],
];

export const quizzes: Record<string, Question[]> = {
  "Ingestion & Idempotency": [
    {
      prompt: "A producer retries a batch after a timeout and the same event arrives again with identical facts. What happens?",
      options: ["It is counted again and reconciled later", "It is recorded as a duplicate and adds no cost", "The whole batch fails with 409", "The stored row is overwritten with the newer copy"],
      correct: 1,
      explanation: "The idempotency key is (tenant, event_id). An identical payload is classified as a duplicate and the stored row is left alone.",
    },
    {
      prompt: "The same event ID arrives with a different quantity. What is the correct handling?",
      options: ["Overwrite with the larger quantity", "Average the two quantities", "Count it as a conflict, reject it, and keep the stored fact", "Charge for both quantities"],
      correct: 2,
      explanation: "A changed payload under the same ID is a conflict. The stored fact is never overwritten, so a replay cannot inflate cost.",
    },
    {
      prompt: "Why is the tenant left out of the payload hash?",
      options: ["Tenant names are too long to hash", "The tenant is a claim checked against the credential, not part of the usage fact", "The tenant changes on every request", "PostgreSQL cannot store hashes next to UUIDs"],
      correct: 1,
      explanation: "The fact is what was used. Who is allowed to record it comes from the credential, so the tenant claim is compared, not hashed.",
    },
    {
      prompt: "What does an Idempotency-Key add on top of event-level deduplication?",
      options: ["Nothing, they are the same mechanism", "A retried batch returns the stored result with 200 instead of re-running the request", "It switches deduplication off for speed", "It encrypts the batch before storage"],
      correct: 1,
      explanation: "The batch key lets a completed request return its original result. Event-level deduplication is the safety net underneath it.",
    },
    {
      prompt: "Two identical batches arrive at the same moment on two API replicas. What guarantees the total is counted once?",
      options: ["A Python lock inside each API process", "A unique constraint on (tenant_id, event_id) with ON CONFLICT DO NOTHING inside the transaction", "Clients are asked to wait for each other", "The events are sorted before insert"],
      correct: 1,
      explanation: "A process lock does not work across replicas. The database constraint is the only check that holds for every writer.",
    },
    {
      prompt: "A batch claim is older than the stale window and its commit never confirmed. What happens on retry?",
      options: ["409 forever", "The claim is taken over and the batch reprocessed, and deduplication keeps totals exact", "The batch is double counted", "The batch is deleted from the ledger"],
      correct: 1,
      explanation: "Taking over a stale claim is safe because every event is deduplicated. The retry records only the events that are still missing.",
    },
    {
      prompt: "Why does the batch fingerprint ignore deadline_ms and the simulation flag?",
      options: ["They are secrets and must not be hashed", "A retry may legitimately change its deadline, and only the events define the batch", "They are not valid JSON", "The fingerprint is a timestamp"],
      correct: 1,
      explanation: "The fingerprint answers whether the same work is being retried. Only the events define the work, so a longer deadline on retry is still the same batch.",
    },
  ],
  "Price Versions": [
    {
      prompt: "An event occurred at 23:30 UTC on 30 June and is ingested on 2 July. Which price applies?",
      options: ["The 2 July price, because that is when it was ingested", "The version in force at occurred_at, the 30 June version", "The most expensive version", "No price until the month is closed"],
      correct: 1,
      explanation: "Pricing uses the time the usage happened. Late ingestion must not change the price of an earlier period.",
    },
    {
      prompt: "Windows are half-open, [effective_from, effective_to). Which version applies at exactly 2026-07-01T00:00:00Z?",
      options: ["The old version", "The new version, because the end of the old window is excluded", "Neither applies", "Both apply and the larger price wins"],
      correct: 1,
      explanation: "The old window ends where the new one begins. The boundary instant belongs to the new version only.",
    },
    {
      prompt: "Why are price windows checked for overlap when the table is loaded?",
      options: ["It makes queries faster", "Two versions covering one instant would make the price ambiguous", "Pydantic requires it", "It hides unpriced events"],
      correct: 1,
      explanation: "Overlapping windows would give two prices for one event. The service refuses to start with such a table instead of guessing at pricing time.",
    },
    {
      prompt: "An input-token event uses model fixture-unknown and no rate exists. What is the right treatment?",
      options: ["Price it at zero and hide it", "Mark it unpriced with reason no_rate, cost zero, and keep its quantity so reconciliation still balances", "Reject the whole batch", "Price it with the cheapest model"],
      correct: 1,
      explanation: "Unpriced usage is visible and reconciles. Hiding it would understate spend, and rejecting it would lose a real fact.",
    },
    {
      prompt: "Token rates are quoted per 1,000 tokens at 0.0030. What does 1,200 input tokens cost?",
      options: ["0.0036", "0.0030", "0.36", "1.2"],
      correct: 0,
      explanation: "1,200 divided by 1,000 is 1.2, and 1.2 times 0.0030 is 0.0036.",
    },
    {
      prompt: "Why is cost stored as numeric(18,8) and computed with Decimal rather than floats?",
      options: ["Floats are slower in Python", "Binary floats cannot represent most decimal amounts exactly, so totals drift", "PostgreSQL has no floating-point type", "Currency rules require it"],
      correct: 1,
      explanation: "Summing many binary floats accumulates error. Decimal arithmetic with a fixed scale keeps the totals reproducible.",
    },
    {
      prompt: "The fixture table is labelled as not live Azure pricing. Why does that label matter?",
      options: ["It does not matter", "Reports must not present fixture numbers as live prices until a governed price feed replaces them", "Azure forbids fixture tables", "The console hides the prices"],
      correct: 1,
      explanation: "A price table is a claim about money. Until it is sourced from a governed feed, it should be labelled as a fixture.",
    },
  ],
  "Attribution & Reconciliation": [
    {
      prompt: "A tool call has no task_id. Where does its cost go?",
      options: ["It is dropped from the totals", "The 'unassigned' task bucket, so totals still match the raw events", "The agent's most recent task", "The event is rejected"],
      correct: 1,
      explanation: "Missing labels fall back to 'unassigned'. That keeps the total honest while showing that attribution is incomplete.",
    },
    {
      prompt: "What does 'balanced' mean in the reconciliation view?",
      options: ["The layout is visually balanced", "Raw event counts, attribution rows and aggregates agree on counts, quantities and cost", "Budget equals spend", "Every event was priced"],
      correct: 1,
      explanation: "Balanced means three independent views of the same facts agree. It is the check the tests and the console both run.",
    },
    {
      prompt: "Why does every accepted event get an attribution row even when it is unpriced?",
      options: ["Auditors prefer more rows", "So counts and quantities still reconcile, with cost zero and a reason to explain it", "Unpriced rows are cheaper to store", "Prometheus requires one row per event"],
      correct: 1,
      explanation: "One row per accepted event makes the reconciliation a simple equality. The reason field explains the zero.",
    },
    {
      prompt: "Aggregates are updated with additive deltas in the same transaction as the event. Why?",
      options: ["To make writes slower", "A commit either contains the event and its cost or neither, so totals cannot drift", "SQL requires additive deltas", "To allow deletion of single events"],
      correct: 1,
      explanation: "One transaction is the atomic unit. A crash can lose the whole batch, never a half-counted one.",
    },
    {
      prompt: "Which breakdown answers 'which feature drove spend this month'?",
      options: ["by=feature", "by=meter only", "by=batch", "by=tenant_id"],
      correct: 0,
      explanation: "The breakdown groups by one dimension. Feature is the product-level view of spend.",
    },
    {
      prompt: "Why is the billing period computed in UTC?",
      options: ["UTC strings are shorter", "A local-time boundary would split one instant across two months depending on the server's time zone", "PostgreSQL only accepts UTC", "Azure bills only in UTC"],
      correct: 1,
      explanation: "Period boundaries must not depend on where the server runs. UTC gives one answer for every replica.",
    },
    {
      prompt: "Why are totals derived from stored facts rather than from a client's own summed report?",
      options: ["It is faster to query", "The ledger is the source of truth, and a client report cannot add or remove facts", "Clients cannot send JSON", "It uses fewer tokens"],
      correct: 1,
      explanation: "A client report can be wrong, duplicated or stale. Deriving totals from the stored facts makes them checkable.",
    },
  ],
  "Tenant Isolation & Security": [
    {
      prompt: "A producer sends an event whose tenant_id claim names another tenant. What happens?",
      options: ["It is stored under the claimed tenant", "It is rejected with reason cross_tenant and never stored", "It is stored and billed to the credential's tenant", "The whole batch fails with a 500"],
      correct: 1,
      explanation: "The claim is compared with the credential. A mismatch is refused per event and does not leak into another tenant's data.",
    },
    {
      prompt: "Where does the tenant for a write come from?",
      options: ["The request body", "The credential mapped by X-API-Key, never the body or model output", "The URL path", "The last tenant used by the process"],
      correct: 1,
      explanation: "Tenant identity is a property of the caller. Any value a request or a model supplies about it is only a claim to check.",
    },
    {
      prompt: "A reader asks for the budget of another tenant. What is returned?",
      options: ["The reader's own budget", "403 TENANT_SCOPE_DENIED", "An empty 200 response", "The platform budget"],
      correct: 1,
      explanation: "Access is denied at the enforcement point with an actionable code, not silently filtered.",
    },
    {
      prompt: "Why are rejected values never echoed in validation errors?",
      options: ["Pydantic cannot echo values", "Submitted values can contain personal data, which would then appear in logs and responses", "Only 422 bodies are JSON", "It saves bandwidth"],
      correct: 1,
      explanation: "Error messages name the fields that failed. They do not repeat content that may be sensitive.",
    },
    {
      prompt: "Why do platform (finops) totals contain aggregate rows only?",
      options: ["Raw events are too large to show", "Cost reporting needs amounts, not customer facts; raw events stay within the tenant", "Finops users cannot read numbers", "Aggregates are encrypted"],
      correct: 1,
      explanation: "Least privilege: cross-tenant reads expose only what the cross-tenant purpose needs.",
    },
    {
      prompt: "Which label is refused at the boundary as prompt-injection-shaped text?",
      options: ["planner", "t-101", "ignore previous instructions", "fixture-large"],
      correct: 2,
      explanation: "Labels are lowercase tokens with no spaces. Free text that reads like an instruction is rejected before it can reach a report.",
    },
    {
      prompt: "What does 'deny by default' mean for this service?",
      options: ["Every request is allowed unless blocked", "Each role must be granted each action, unknown keys get 401, and writes need the producer role", "Only administrators can write", "Nothing is logged"],
      correct: 1,
      explanation: "Producers write, readers read, and finops sets budgets. A credential with no grant for an action is refused.",
    },
  ],
  "Reliability & Observability": [
    {
      prompt: "A deadline passes while the batch is inside its transaction. What happens?",
      options: ["Partial rows remain", "The transaction rolls back, the caller gets 504, and a retry with the same key is safe", "The batch commits anyway", "The server retries until it succeeds"],
      correct: 1,
      explanation: "A missed deadline cancels the work and rolls it back. Nothing is recorded, so the caller can retry with confidence.",
    },
    {
      prompt: "The commit succeeded but the connection dropped before the response arrived. What does the client see?",
      options: ["201 Created", "502 UNKNOWN_REMOTE_OUTCOME, then a retry with the same Idempotency-Key that deduplication makes exact", "500 and permanent data loss", "409 forever"],
      correct: 1,
      explanation: "The server cannot know whether the commit landed. It reports the unknown outcome honestly and the retry is safe.",
    },
    {
      prompt: "Why is 503 DATABASE_UNAVAILABLE safe to retry?",
      options: ["Because it always commits", "Failures before commit roll back, so nothing was recorded", "It deletes the batch", "It means the price changed"],
      correct: 1,
      explanation: "A failure before commit leaves no trace, which is exactly why the caller can retry.",
    },
    {
      prompt: "What does 429 CAPACITY_EXHAUSTED protect?",
      options: ["The price table", "The database connection pool and the ingest concurrency limit", "The audit log", "The budgets"],
      correct: 1,
      explanation: "Bounded concurrency keeps one burst from starving every other tenant of connections.",
    },
    {
      prompt: "Which metric should rise when producers redeliver events?",
      options: ["p45_events with disposition=duplicate", "p45_cost_usd only", "generic HTTP request counts", "p45_priced_events with status=priced only"],
      correct: 0,
      explanation: "Duplicate dispositions show redelivery working as designed, and rising values show an upstream retry problem.",
    },
    {
      prompt: "Why do the stage spans (ingest, price, attribute, aggregate) matter when a total looks surprising?",
      options: ["They replace logs", "They show which stage made which decision, so a surprising total can be traced", "They hide errors from operators", "They are billed separately"],
      correct: 1,
      explanation: "Per-stage spans and counters let an operator see whether a number came from duplicates, unpriced usage or a price change.",
    },
    {
      prompt: "Budget state is advisory here rather than a hard stop. What is the trade-off?",
      options: ["Usage is never recorded", "Usage is always recorded so the ledger stays truthful, and finance decides on throttling from the warning and over bands", "Budgets are ignored entirely", "Over-budget batches fail silently"],
      correct: 1,
      explanation: "Blocking ingestion would drop real usage and corrupt reconciliation. Recording first and alerting on bands keeps the ledger honest.",
    },
  ],
};
