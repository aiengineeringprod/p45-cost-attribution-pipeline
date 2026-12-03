"""API contract, auth, role and tenant-isolation tests. Most need PostgreSQL."""

from decimal import Decimal

from ..conftest import (
    FINOPS_KEY,
    OTHER_PRODUCER_KEY,
    PRODUCER_KEY,
    READER_KEY,
    auth,
    event,
    requires_db,
    running_app,
)


@requires_db
async def test_missing_or_wrong_key_is_401_and_health_is_public():
    async with running_app() as (_, client):
        assert (await client.get("/api/v1/session")).json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
        assert (await client.get("/api/v1/session", headers=auth("x" * 40))).status_code == 401
        assert (await client.get("/health/live")).status_code == 200


@requires_db
async def test_reader_cannot_ingest_and_error_shape_is_stable():
    async with running_app() as (_, client):
        resp = await client.post("/api/v1/usage/batches", headers=auth(READER_KEY), json={"events": [event("x")]})
        assert resp.status_code == 403
        body = resp.json()
        assert body["error"]["code"] == "ROLE_REQUIRED" and body["request_id"]


@requires_db
async def test_only_finops_can_set_budgets_and_read_metrics():
    async with running_app() as (_, client):
        resp = await client.put("/api/v1/budgets/learning-lab", headers=auth(PRODUCER_KEY), json={"budget_usd": "1"})
        assert resp.status_code == 403
        assert (await client.get("/metrics", headers=auth(PRODUCER_KEY))).status_code == 403
        assert (await client.get("/metrics", headers=auth(FINOPS_KEY))).status_code == 200


@requires_db
async def test_other_tenant_cannot_read_this_tenant_budget():
    async with running_app() as (_, client):
        resp = await client.get("/api/v1/budgets/learning-lab", headers=auth(OTHER_PRODUCER_KEY))
        assert resp.status_code == 403 and resp.json()["error"]["code"] == "TENANT_SCOPE_DENIED"


@requires_db
async def test_validation_errors_never_echo_submitted_values():
    async with running_app() as (_, client):
        resp = await client.post(
            "/api/v1/usage/batches",
            headers=auth(PRODUCER_KEY),
            json={"events": [event("pii-1", prompt="SECRET-PROMPT-VALUE-123")]},
        )
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "VALIDATION_FAILED"
        assert "SECRET-PROMPT-VALUE-123" not in resp.text


@requires_db
async def test_same_key_with_a_different_batch_is_a_conflict():
    async with running_app() as (_, client):
        headers = {**auth(PRODUCER_KEY), "Idempotency-Key": "conflict-1"}
        assert (await client.post("/api/v1/usage/batches", headers=headers, json={"events": [event("c-1")]})).status_code == 201
        resp = await client.post("/api/v1/usage/batches", headers=headers, json={"events": [event("c-2")]})
        assert resp.status_code == 409 and resp.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


@requires_db
async def test_fault_injection_disabled_rejects_simulation():
    async with running_app(fault_injection_enabled=False) as (_, client):
        resp = await client.post(
            "/api/v1/usage/batches", headers=auth(PRODUCER_KEY), json={"events": [event("f-1")], "simulate": "slow_store"}
        )
        assert resp.status_code == 422 and resp.json()["error"]["code"] == "FAULT_INJECTION_DISABLED"


@requires_db
async def test_scenarios_prices_and_unknown_scenario():
    async with running_app() as (_, client):
        scenarios = (await client.get("/api/v1/scenarios", headers=auth(READER_KEY))).json()
        assert len(scenarios) == 5
        prices = (await client.get("/api/v1/prices", headers=auth(READER_KEY))).json()
        assert [v["version"] for v in prices["versions"]] == ["fixture-2026-01", "fixture-2026-07"]
        assert "FIXTURE" in prices["source"]
        assert (await client.post("/api/v1/scenarios/no-such-run/run", headers=auth(PRODUCER_KEY))).status_code == 404
        assert Decimal(scenarios[0]["expected_cost_usd"]) == Decimal("0.09565")


@requires_db
async def test_openapi_documents_every_operation_with_summary_and_tags():
    async with running_app() as (app, client):
        schema = (await client.get("/openapi.json")).json()
        operations = [
            (path, method, op)
            for path, methods in schema["paths"].items()
            for method, op in methods.items()
            if method in {"get", "post", "put", "delete"}
        ]
        assert len(operations) == 17
        for path, method, op in operations:
            assert op.get("summary"), f"{method} {path} has no summary"
            assert op.get("tags"), f"{method} {path} has no tags"
