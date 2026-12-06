# Verification: P45 cost attribution pipeline

## Current fixture container release (2026-12-06)

The isolated Compose runner passed configuration, image builds, service readiness,
HTTP/OpenAPI/Swagger smoke checks, **85 backend, 22 frontend and 3 browser tests**,
with no skips and successful owned-stack cleanup. Twelve working README-linked
captures were refreshed. Browser scenarios check duplicate-scenario receipts,
balanced reconciliation and fixture-price labelling. The mandatory screenshot
hook also checks live ingestion source/API content, quiz grading and at most one
pixel of mobile overflow.

The Knowledge Base now maps labels to icons rather than indexing a five-icon array
with six labels; a component regression covers the disconnected workspace. The
runner exports a producer credential within the learning tenant.

Evidence: [`results.json`](../../../quality/ci-checks/p45-browser-release/results.json).
Repeat from the project root:

```bash
python3 .github/scripts/compose_ci.py --project-id p45 --browser
```

This is source-fingerprinted fixture worktree evidence using temporary process
credentials/databases. Neither browser helper reads `.env`. It does not establish
hosted Actions, clean-checkout reproduction, live Azure price ingestion, actual
cloud-bill reconciliation, collector delivery or independent acceptance. Existing
databases were preserved.

## Historical native verification

## Environment and what was actually run

| Item | Result |
|---|---|
| Docker Compose | **Not run.** `timeout 15 docker info` got no usable response (exit 1). Docker was not restarted. Compose config and `docker compose up --build -d` were not executed. |
| Native API | Run: uvicorn 1 worker on `127.0.0.1:8245`, Python 3.14 (the Dockerfile targets 3.11; not built). |
| Native database | Run: PostgreSQL 17 on `127.0.0.1:55469` (the compose file uses `postgres:16`; PostgreSQL 16 was not available natively). |
| UI | Run: `vite preview` of the production build on `127.0.0.1:5245`, proxying `/api` to 8245. nginx from the Dockerfile was not run. |
| Vitest | Run from a colon-free mirror in scratch space, because the workspace path contains a colon, which breaks Vitest's jsdom suites and some Vite tooling. |
| Azure | Not reachable. Fixture mode only: no Azure OpenAI or Azure price calls. Prices are the fixture table. |
| Bicep | Not built or validated (`az bicep build` not run). |

## Commands and results

| Check | Command | Result |
|---|---|---|
| Backend, full | `pytest -q` with `TEST_DATABASE_URL` set | **85 passed**, 0 failed |
| Backend, without DB | `pytest tests/unit tests/regression` with no DB variable | 50 passed, 5 skipped (database-gated regression) |
| Backend lint | `ruff check app tests`, `ruff format --check` | clean |
| Frontend typecheck | `node node_modules/typescript/bin/tsc --noEmit` | clean |
| Frontend unit | `node node_modules/vitest/vitest.mjs run` (in mirror) | **21 passed**, 0 failed, in 3 files |
| Frontend build | `tsc` then `vite build` | succeeded |
| Browser e2e | `node node_modules/@playwright/test/cli.js test` (in mirror, live console) | **3 passed** |
| Screenshots | `node e2e/screenshots.mjs` | **12** captured, 0 page errors, 0 px horizontal overflow at 390 px wide |
| OpenAPI export | `curl /openapi.json` to `api/openapi.json` | 17 operations, each with summary and tags |
| Schema | `psql -f deploy/init.sql` applied twice to a database | clean both times (idempotent) |
| Latency probe | `eval/load_probe.py`: 200 batches x 10 events, concurrency 8 | 200 x 201; p50 41.1 ms, p95 60.0 ms, p99 78.8 ms, 176.8 batches/s (1,768 events/s); results in `eval/results.json` |

The load probe is a single local run under the declared workload, on one uvicorn worker, native PostgreSQL 17,
and a laptop. It is not a capacity claim.

## Acceptance criteria (PRD section 12) mapped to tests

| Criterion | Status | Evidence |
|---|---|---|
| Setup and execution from a clean checkout using documented commands | **Partly verified** | Native steps in the README were run. Compose was not run. |
| API contracts and configuration are versioned | Verified | `/api/v1` routes and `contract` in `/api/v1/config`; `test_openapi_documents_every_operation_with_summary_and_tags`; `test_scenarios_prices_and_unknown_scenario` |
| At least 10 positive, negative and boundary tests | Verified | `test_contracts_unit.py` (quantity, timestamp, meter, label, batch-size and deadline boundaries), `test_price_unit.py` (window edges, rounding, tampered tables), `test_stages_unit.py` (budget bands, UTC period, unassigned fallbacks) |
| Authorization and tenant isolation tests pass | Verified | `test_api_contracts.py` (401, 403 role, 403 tenant scope, finops-only budget and metrics); `test_adversarial.py` (cross-tenant claims, model-supplied tenant); `test_pipeline_db.py::test_budget_gauge_goes_over_and_tenant_totals_are_scoped` |
| Timeout, retry and unknown-outcome behaviour demonstrated | Verified | `test_deadline_miss_rolls_back_and_retry_succeeds` (504, rollback, retry); `test_unknown_commit_is_reported_then_safe_retry_with_same_key` (502, commit kept, retry adds no cost) |
| Traces and operational metrics are queryable | **Partly verified** | `/metrics` is finops-only and tested; spans are emitted in code. Traces were not viewed in Jaeger because compose did not run. |
| README includes architecture, local run, tests, security and troubleshooting | Verified (document review) | `README.md`, `docs/architecture.md` |
| Known limitations and deferred production controls are documented | Verified (document review) | `README.md` and `docs/architecture.md` |

## Functional requirements (PRD section 5)

| Requirement | Evidence |
|---|---|
| 1. Validated request with tenant, caller and correlation metadata | Tenant and caller come from the credential; `X-Request-ID` is set per request. The batch contract has **no `purpose` or `correlation_id` field** (deferred; see README). |
| 2. Versioned explicit contracts | `/api/v1`, strict Pydantic models, OpenAPI export |
| 3. Validate external proposals before use | Contract and adversarial tests; labels, quantity precision, batch bounds |
| 4. Deadlines, budgets, retry limits, cancellation | Deadline test (504 rollback); budget gauge test; capacity limit (429) |
| 5. Persist state for idempotency, recovery and audit | `ingest_batches_v1` claims, `usage_events_v1` unique key, `audit_events_v1` |
| 6. Structured result with status and actionable errors | `BatchView`; error envelope `{error:{code,message},request_id}` |
| 7. Health, readiness and metrics | `test_ready_reports_database_state`, `test_only_finops_can_set_budgets_and_read_metrics` |
| 8. Deterministic fixtures and replayable scenarios | `fixtures/scenarios.json`; `test_pipeline_reproduces_pinned_expectations` (5 scenarios) |

## Cost-attribution requirements

| Requirement | Evidence |
|---|---|
| Duplicate events do not double count | `test_duplicate_batch_does_not_double_count`, `test_redelivery_within_one_batch_counts_each_fact_once`, `test_concurrent_identical_batches_are_counted_exactly_once` |
| Price-version selection | `test_price_unit.py` window tests; `test_price_version_is_selected_by_event_time_and_recorded` |
| Attribution totals reconcile with raw events | `test_attribution_totals_reconcile_with_raw_events`; `test_breakdown_totals_reconcile_with_the_raw_events`; `reconciliation` endpoint; regression tests assert `balanced` |
| Prices are a versioned fixture table, not live Azure | `fixtures/price_table.json` source text; `test_fixture_table_is_labelled_as_fixture_not_live_azure` |

## Frontend requirements

| Requirement | Evidence |
|---|---|
| Animated flow from raw usage to attributed cost, per-tenant totals, budget gauge | `CostFlow.tsx`, `BudgetGauge.tsx`, Tenant Totals page; `components.test.tsx`; screenshots |
| Knowledge Base: About, Code Explained, Tools and Frameworks, Glossary, API Explorer; Check My Understanding at the bottom | `App.tsx`; `project.spec.ts`; `screenshots/` |
| At least 4 tracks with at least 7 questions each | 5 tracks x 7 questions; `Quiz.test.tsx` checks the count and the well-formedness of every question |
| Reduced motion respected | `usePrefersReducedMotion` removes SMIL packets; CSS animation disabled under the media query |

## Not verified

1. Docker Compose: build, `up`, `/health/ready` through compose, the `test` profile, and the nginx-served UI.
2. Live Azure: Azure OpenAI, Azure prices, Container Apps, PostgreSQL Flexible Server. Bicep was not built.
3. Traces in Jaeger or any OTLP backend.
4. Postgres 16 specifically (PostgreSQL 17 was used natively), and the Python 3.11 runtime (3.14 was used).
5. Playwright tests inside the Docker `ui-tests` stage.
6. Load behaviour beyond one local run; no soak, failure-injection load, or multi-replica test.
7. Cross-browser behaviour; Chromium only.
