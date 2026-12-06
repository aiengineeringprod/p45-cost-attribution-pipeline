# P45: Cost attribution pipeline

Ingest metered usage (tokens, tool calls, compute seconds) idempotently, price each event against a versioned
**fixture** price table, attribute the cost to tenant, agent, task and feature, and keep reconciled aggregates
in PostgreSQL. Duplicate deliveries never add cost.

## Run with Docker Compose (primary path)

```bash
cp .env.example .env            # then set the three keys and the password (openssl rand -hex 32)
docker compose up --build -d
open http://127.0.0.1:5245      # connect with P45_PRODUCER_KEY from .env
curl -s http://127.0.0.1:5245/health/ready   # {"status":"ready"} once the API is healthy
```

Compose has not been run for this project in the build environment because the Docker engine did not respond.
The native run below was verified instead. See [docs/verification.md](docs/verification.md).

| Service | Address | Notes |
|---|---|---|
| UI | http://127.0.0.1:5245 | nginx; proxies `/api`, `/docs`, `/openapi.json`, `/health` |
| API docs | http://127.0.0.1:5245/docs | Swagger UI through the proxy |
| Traces | http://127.0.0.1:16745 | Jaeger UI (OTLP receiver inside compose) |
| API, Postgres | internal only | not published to the host |

Test profile: `docker compose --profile test run --rm tests` (backend) and `ui-tests` (frontend unit tests).

## Screenshots

| | |
|---|---|
| [Cost flow](docs/screenshots/cost-flow.png): usage to attributed cost, budget gauge, scenarios | [Attribution](docs/screenshots/attribution.png): cost by agent, reconciliation balanced |
| [Tenant totals](docs/screenshots/tenant-totals.png): spend against budget | [Events](docs/screenshots/events.png): each event with its price version |
| [Price table](docs/screenshots/price-table.png): fixture versions, labelled as not live | [About this project](docs/screenshots/knowledge-about.png) |
| [Code explained](docs/screenshots/code-explained.png) | [Tools and frameworks](docs/screenshots/tools-frameworks.png) |
| [Term glossary](docs/screenshots/term-glossary.png) | [API explorer](docs/screenshots/api-explorer.png) |
| [Check my understanding](docs/screenshots/check-my-understanding.png) | [Mobile cost flow](docs/screenshots/mobile-cost-flow.png) |

## Architecture

```text
events ─▶ 1 ingest (dedupe by tenant+event_id) ─▶ 2 price (version in force at occurred_at)
       ─▶ 3 attribute (tenant, agent, task, feature) ─▶ 4 aggregate (additive upserts)
                                  all in one transaction, one deadline, one batch key
```

Stages live in `backend/app/ingest.py`, `price.py`, `attribute.py` and `aggregate.py`. Orchestration is in
`pipeline.py`. Details, the failure-mode table and the threat model are in [docs/architecture.md](docs/architecture.md).
The key decisions are in [docs/ADR/0001](docs/ADR/0001-idempotent-events-and-half-open-price-windows.md).

## Local run without Docker

Requires Python 3.11+, Node 20+, and PostgreSQL 16 or 17 on any port.

```bash
# database
createdb p45
# backend
cd backend && python3 -m venv .venv && . .venv/bin/activate && pip install -e '.[test]'
export DATABASE_URL='postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/p45'
export AUTH_KEYS="{\"$P45_PRODUCER_KEY\":{\"tenant_id\":\"learning-lab\",\"caller_id\":\"meter-agent\",\"role\":\"producer\"}}"
uvicorn app.main:app --host 127.0.0.1 --port 8245
# frontend (separate terminal)
cd frontend && npm ci && P45_API_URL=http://127.0.0.1:8245 npm run dev -- --port 5245
```

Load `.env` values into the shell first (`set -a; . ./.env; set +a`). Use the same keys in `AUTH_KEYS`.

### Example request

```bash
curl -s -X POST http://127.0.0.1:8245/api/v1/usage/batches \
  -H "X-API-Key: $P45_PRODUCER_KEY" -H "Idempotency-Key: batch-0001" -H "Content-Type: application/json" \
  -d '{"events":[{"event_id":"e-0001","agent_id":"planner","task_id":"t-101","feature":"chat",
       "meter":"input_tokens","model":"fixture-large","quantity":"1200","occurred_at":"2026-12-01T10:00:00Z"}]}'
```

Send the same request again: the response is 200 with the same batch ID and `outcome: "replayed"`.
Send the same event under a new key: it is a `duplicate` and adds no cost.

## Tests

```bash
cd backend && TEST_DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@127.0.0.1:5432/p45_test pytest -q
cd frontend && npm test && npm run build
```

Without `TEST_DATABASE_URL`, the database tests are skipped and the unit tests still run.

Backend tests live in `backend/tests/{unit,integration,adversarial,regression}`. Frontend tests are in `frontend/src/*.test.*`.
End-to-end and screenshots, run with `node` directly: `P45_E2E_KEY=... node node_modules/@playwright/test/cli.js test`,
and `P45_E2E_KEY=... P45_OUT_DIR=$PWD/docs/screenshots node e2e/screenshots.mjs`.

Every acceptance criterion is mapped to a test in [docs/verification.md](docs/verification.md).

## Security

- Every request needs `X-API-Key`. The key maps to a tenant, a caller and a role in `AUTH_KEYS`. Keys are at least 32 characters.
- Tenant and caller come only from the credential. A body tenant claim that differs is rejected (`cross_tenant`).
- Deny by default: producers write, readers read their own tenant, finops reads across tenants (aggregates only) and sets budgets.
- Usage records hold metering facts only. The schema has no prompt or completion field, and extra fields are refused.
- Validation errors do not echo submitted values.
- Secrets are never committed. `.env` is gitignored; `.env.example` has placeholders only.
- Prices are fixtures. Costs in the UI are labelled as illustrative.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `docker compose up` fails with "POSTGRES_PASSWORD must be set" | Create `.env` from `.env.example` and set every key. |
| UI shows "Connect with your API key" and fails | The key is not in `AUTH_KEYS`, or it is shorter than 32 characters. |
| 502 `UNKNOWN_REMOTE_OUTCOME` | The commit may have landed. Wait a few seconds and retry with the same `Idempotency-Key`. Totals stay exact. |
| 504 `DEPENDENCY_TIMEOUT` | Nothing was recorded. Retry with the same key, or raise `deadline_ms` (max 10000). |
| 409 `IDEMPOTENCY_CONFLICT` | The key was used for a different batch. Use a new key. |
| 409 `IDEMPOTENCY_IN_PROGRESS` | A first attempt is still running. Wait and retry. |
| 422 `FAULT_INJECTION_DISABLED` | The `simulate` field needs `FAULT_INJECTION_ENABLED=true`. |
| Budget shows "default budget" | No stored budget for the period. A finops key can set one with `PUT /api/v1/budgets/{tenant}`. |
| Cost is unexpectedly zero for a token event | Check the `reason`: `no_rate` (model not in the table) or `no_price_version` (date outside every window). |
| Health stays unhealthy | Check the database URL and that `deploy/init.sql` or startup schema creation has run. |

## Known limitations and deferred controls

- **Prices are fixtures**, not live Azure prices. There is no price feed, versioning workflow or approval.
- Current fixture Compose evidence is in [docs/verification.md](docs/verification.md). The earlier native run remains historical evidence; clean-checkout and hosted CI remain unverified.
- **Batch metadata:** the contract has no `purpose` or `correlation_id`. `X-Request-ID` and the credential identify the request.
- **Budgets are advisory.** Usage is always recorded; there is no hard stop, throttling or alerting.
- **Authentication** uses static API keys. Workload identity, rotation and per-tenant rate limits are deferred.
- **Retention:** usage rows are kept indefinitely. Deletion and retention jobs are deferred.
- **Azure:** `deploy/azure/main.bicep` is a skeleton, not built or deployed. See [deploy/azure/README.md](deploy/azure/README.md).
- **Load:** one local probe (see `eval/results.json`) under a declared workload. Not a capacity claim.
- **Tracing:** spans are emitted; viewing them in Jaeger was not verified.

## Layout

```text
backend/app/      main.py (routes), pipeline.py (orchestration), ingest.py, price.py, attribute.py, aggregate.py,
                  store.py, contracts.py, config.py, db.py, telemetry.py, scenarios.py
backend/tests/    unit/, integration/, adversarial/, regression/
fixtures/         price_table.json (fixture prices), scenarios.json (pinned expectations)
frontend/         React + Vite console; e2e/ (Playwright); src/ (logic, components, knowledge base, quiz)
deploy/           init.sql (generated from db.py), azure/ (skeleton)
docs/             architecture.md, verification.md, ADR/, screenshots/
eval/             load_probe.py, results.json
api/openapi.json  exported from the running API
```

## Status

Learning project. No production certification. Fixture prices. No live Azure calls. What was and was not run is
recorded in [docs/verification.md](docs/verification.md).

<!-- COMPOSE_CI:START -->
## Portable Compose CI

The [Compose CI workflow](.github/workflows/compose-ci.yml) runs on pull requests,
pushes to `main`/`master`, and manual dispatch. It builds images, executes backend
and frontend tests, starts a fresh fixture stack, and checks readiness, OpenAPI
and Swagger through the UI proxy.
This project also runs Playwright scenarios; install frontend dependencies and Chromium before running locally.

Run the same checks from this project directory:

```bash
python3 .github/scripts/compose_ci.py --project-id p45 --browser
```

CI generates temporary credentials from `.env.example`; it does not read or
overwrite your `.env`. It removes only its own temporary Compose stack and volumes.
Safe summaries, redacted logs and available browser screenshots are written to
`ci-artifacts/` (git-ignored). No Azure credentials or paid model calls are required.

Workflow presence/configuration validation is not a hosted CI success claim,
live Azure verification or production certification.
<!-- COMPOSE_CI:END -->
