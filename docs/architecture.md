# Architecture: P45 cost attribution pipeline

## Components

```text
 producers ──X-API-Key──▶ FastAPI (backend/app/main.py)
                              │ tenant + role from the credential
                              ▼
                     CostPipeline (pipeline.py)  ── one deadline, one transaction per batch
                       │ claim Idempotency-Key (store.py)
                       ├─ 1 ingest.py     ownership check, insert ON CONFLICT (tenant, event_id)
                       ├─ 2 price.py      version in force at occurred_at, half-open windows
                       ├─ 3 attribute.py  one attribution row per accepted event
                       └─ 4 aggregate.py  additive upserts into cost_aggregates_v1
                              │
                              ▼
                        PostgreSQL 16 (usage_events_v1, attributions_v1, cost_aggregates_v1,
                                       tenant_budgets_v1, ingest_batches_v1, audit_events_v1)
 UI (React, nginx in compose) ──/api proxy──▶ FastAPI
```

The four stage files each hold one stage. Pure functions (price selection, cost arithmetic, attribution
records, folding, budget bands) are separate from the database calls, so they are unit-tested without a
database.

## Data flow for one batch

1. Authenticate the `X-API-Key`. Roles: `producer` writes, `reader` reads its own tenant, `finops` reads all
   tenants (aggregates only) and sets budgets.
2. Validate the body (strict fields, label patterns, quantity precision, batch size 1 to 200).
3. Claim the `Idempotency-Key` if present. A completed claim with the same fingerprint replays the stored result.
4. Inside one transaction, for each event: refuse a tenant mismatch, insert or classify the duplicate or conflict,
   price the new event, write its attribution row.
5. Upsert one aggregate delta per key, write an audit row, commit.
6. Store the result on the batch row and return it.

## Failure modes

| Situation | Outcome | Client action |
|---|---|---|
| Deadline passes before commit | Rolled back, 504 `DEPENDENCY_TIMEOUT` | Retry with the same key |
| Commit outcome unknown (connection lost at commit) | 502 `UNKNOWN_REMOTE_OUTCOME`, claim stays in progress | Retry with the same key after a short wait; duplicates add nothing |
| Store unavailable before commit | Rolled back, 503 `DATABASE_UNAVAILABLE` | Retry |
| Too many batches in flight | 429 `CAPACITY_EXHAUSTED` | Retry shortly |
| Same key, different events | 409 `IDEMPOTENCY_CONFLICT` | Use a new key |
| Same key, first attempt still running | 409 `IDEMPOTENCY_IN_PROGRESS` | Wait and retry |

## Data model

- `usage_events_v1`: one row per accepted fact, unique on `(tenant_id, event_id)`. Metadata only.
- `attributions_v1`: one row per accepted event, with status `priced` or `unpriced`, reason, price version, unit price and cost.
- `cost_aggregates_v1`: additive totals keyed by tenant, period (UTC month), agent, task, feature, meter, model and price version.
- `tenant_budgets_v1`: monthly budget per tenant. A missing row means the default budget applies.
- `ingest_batches_v1`: batch claims and stored results for `Idempotency-Key`.
- `audit_events_v1`: who did what, when, with which outcome.

## Trust boundaries

- The credential is the only source of tenant and role. Request bodies can carry a tenant claim, which is only checked.
- Event labels follow a strict pattern. Free text that looks like instructions is refused at the boundary.
- Validation errors never echo submitted values.
- Cross-tenant reads are aggregate-only, for the finops role.

## Observability

- OpenTelemetry spans: `ingest.record`, `price`, `attribute` inside the batch transaction. Export to OTLP when
  `OTEL_EXPORTER_OTLP_ENDPOINT` is set (Jaeger in compose).
- Prometheus at `/metrics` (finops only): `p45_batches`, `p45_events{disposition}`, `p45_priced_events{status,reason}`,
  `p45_cost_usd`, `p45_stage_seconds`.
- `GET /api/v1/reconciliation` is the operational check that counts, quantities and cost agree.

## Threat model (summary, STRIDE)

| Threat | Control | Test |
|---|---|---|
| Spoofing a tenant | Tenant from the credential; claim checked | `test_producer_cannot_write_into_another_tenant` |
| Tampering with a stored fact | Conflict on changed payload; no overwrite | `test_replayed_event_with_altered_quantity_cannot_inflate_cost` |
| Repudiation | Audit row per committed batch | Audit write in `_process`; not separately asserted |
| Information disclosure | Metadata only; no echo of values; aggregate-only cross-tenant reads | `test_validation_errors_never_echo_submitted_values` |
| Denial of service | Batch size cap, deadline, in-flight cap | `test_oversized_and_negative_payloads_are_refused`, deadline test |
| Elevation of privilege | Deny by default per role | `test_reader_cannot_ingest_and_error_shape_is_stable`, `test_only_finops_can_set_budgets_and_read_metrics` |

Residual risks: API keys are static bearer secrets (no rotation or workload identity); there is no rate limiter
per tenant; fixture prices can be mistaken for live prices if the UI label is ignored.

## Deferred production controls

Workload identity instead of API keys, per-tenant rate limits, Entra authentication to PostgreSQL, row-level
security, a governed price feed, retention and deletion jobs for usage rows, and an external trace backend
with alerting.
