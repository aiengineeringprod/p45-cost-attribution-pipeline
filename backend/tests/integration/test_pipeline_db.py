"""Pipeline behaviour against PostgreSQL: idempotency, price versions, reconciliation, failure modes, budgets."""

import asyncio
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

D = Decimal


async def run_scenario(client, name):
    return await client.post(f"/api/v1/scenarios/{name}/run", headers=auth(PRODUCER_KEY))


@requires_db
async def test_duplicate_batch_does_not_double_count():
    async with running_app() as (_, client):
        first = await run_scenario(client, "normal-week")
        assert first.status_code == 201 and first.json()["accepted"] == 36
        second = await run_scenario(client, "normal-week")
        body = second.json()
        assert body["accepted"] == 0 and body["duplicates"] == 36 and D(body["cost_usd"]) == 0
        totals = (await client.get("/api/v1/attributions", headers=auth(PRODUCER_KEY))).json()
        assert sum(D(row["cost_usd"]) for row in totals) == D("0.09565")


@requires_db
async def test_redelivery_within_one_batch_counts_each_fact_once():
    async with running_app() as (_, client):
        body = (await run_scenario(client, "redelivery")).json()
        assert (body["received"], body["accepted"], body["duplicates"]) == (72, 36, 36)
        assert D(body["cost_usd"]) == D("0.09565")


@requires_db
async def test_same_event_id_with_different_payload_is_a_conflict_not_an_overwrite():
    async with running_app() as (_, client):
        await client.post("/api/v1/usage/batches", headers=auth(PRODUCER_KEY), json={"events": [event("e-1", quantity="2")]})
        resp = await client.post(
            "/api/v1/usage/batches", headers=auth(PRODUCER_KEY), json={"events": [event("e-1", quantity="50")]}
        )
        body = resp.json()
        assert body["conflicts"] == 1 and body["accepted"] == 0
        assert body["rejections"][0]["reason"] == "event_id_conflict"
        raw = (await client.get("/api/v1/reconciliation", headers=auth(PRODUCER_KEY))).json()
        assert D(raw["raw_quantity"]) == 2


@requires_db
async def test_price_version_is_selected_by_event_time_and_recorded():
    async with running_app() as (_, client):
        await run_scenario(client, "price-boundary")
        june = (
            await client.get(
                "/api/v1/attributions", headers=auth(PRODUCER_KEY), params={"period": "2026-06", "by": "price_version"}
            )
        ).json()
        july = (
            await client.get(
                "/api/v1/attributions", headers=auth(PRODUCER_KEY), params={"period": "2026-07", "by": "price_version"}
            )
        ).json()
        assert [(r["key"], D(r["cost_usd"])) for r in june] == [("fixture-2026-01", D("0.012"))]
        assert [(r["key"], D(r["cost_usd"])) for r in july] == [("fixture-2026-07", D("0.010"))]


@requires_db
async def test_attribution_totals_reconcile_with_raw_events():
    async with running_app() as (_, client):
        await run_scenario(client, "normal-week")
        await run_scenario(client, "unpriced")
        rec = (await client.get("/api/v1/reconciliation", headers=auth(PRODUCER_KEY))).json()
        assert rec["balanced"] is True
        assert rec["raw_events"] == rec["attributed_events"] == rec["aggregate_events"] == 40
        assert D(rec["attributed_cost_usd"]) == D(rec["aggregate_cost_usd"]) == D("0.09565") + D("0.0048")
        by_agent = (await client.get("/api/v1/attributions", headers=auth(PRODUCER_KEY), params={"by": "agent"})).json()
        assert sum(D(r["cost_usd"]) for r in by_agent) == D(rec["aggregate_cost_usd"])
        assert sum(r["event_count"] for r in by_agent) == 40


@requires_db
async def test_concurrent_identical_batches_are_counted_exactly_once():
    async with running_app() as (_, client):
        from app.scenarios import build_events

        from ..conftest import PRODUCER_KEY as key

        payload = {"events": [e.model_dump(mode="json") for e in build_events("normal-week")]}
        first, second = await asyncio.gather(
            client.post("/api/v1/usage/batches", headers=auth(key), json=payload),
            client.post("/api/v1/usage/batches", headers=auth(key), json=payload),
        )
        accepted = first.json()["accepted"] + second.json()["accepted"]
        duplicates = first.json()["duplicates"] + second.json()["duplicates"]
        assert (accepted, duplicates) == (36, 36)
        rec = (await client.get("/api/v1/reconciliation", headers=auth(key))).json()
        assert rec["balanced"] is True and rec["raw_events"] == 36


@requires_db
async def test_unknown_commit_is_reported_then_safe_retry_with_same_key():
    async with running_app(stale_claim_seconds=0) as (_, client):
        batch = {"events": [event("u-1"), event("u-2"), event("u-3")]}
        lost = await client.post(
            "/api/v1/usage/batches",
            headers={**auth(PRODUCER_KEY), "Idempotency-Key": "unk-1"},
            json={**batch, "simulate": "unknown_commit"},
        )
        assert lost.status_code == 502 and lost.json()["error"]["code"] == "UNKNOWN_REMOTE_OUTCOME"
        retry = await client.post("/api/v1/usage/batches", headers={**auth(PRODUCER_KEY), "Idempotency-Key": "unk-1"}, json=batch)
        assert retry.status_code == 201
        assert retry.json()["duplicates"] == 3 and retry.json()["accepted"] == 0
        rec = (await client.get("/api/v1/reconciliation", headers=auth(PRODUCER_KEY))).json()
        assert rec["raw_events"] == 3 and rec["balanced"] is True


@requires_db
async def test_deadline_miss_rolls_back_and_retry_succeeds():
    async with running_app() as (_, client):
        batch = {"events": [event("d-1"), event("d-2")], "deadline_ms": 50}
        missed = await client.post(
            "/api/v1/usage/batches",
            headers={**auth(PRODUCER_KEY), "Idempotency-Key": "dl-1"},
            json={**batch, "simulate": "slow_store"},
        )
        assert missed.status_code == 504 and missed.json()["error"]["code"] == "DEPENDENCY_TIMEOUT"
        rec = (await client.get("/api/v1/reconciliation", headers=auth(PRODUCER_KEY))).json()
        assert rec["raw_events"] == 0
        retry = await client.post("/api/v1/usage/batches", headers={**auth(PRODUCER_KEY), "Idempotency-Key": "dl-1"}, json=batch)
        assert retry.status_code == 201 and retry.json()["accepted"] == 2


@requires_db
async def test_idempotency_key_replay_returns_the_stored_result():
    async with running_app() as (_, client):
        body = {"events": [event("r-1")]}
        first = await client.post("/api/v1/usage/batches", headers={**auth(PRODUCER_KEY), "Idempotency-Key": "k-1"}, json=body)
        second = await client.post("/api/v1/usage/batches", headers={**auth(PRODUCER_KEY), "Idempotency-Key": "k-1"}, json=body)
        assert first.status_code == 201 and second.status_code == 200
        assert second.json()["id"] == first.json()["id"] and second.json()["outcome"] == "replayed"


@requires_db
async def test_budget_gauge_goes_over_and_tenant_totals_are_scoped():
    async with running_app() as (_, client):
        assert (
            await client.put(
                "/api/v1/budgets/learning-lab",
                headers=auth(FINOPS_KEY),
                params={"period": "2026-12"},
                json={"budget_usd": "0.05"},
            )
        ).status_code == 200
        await run_scenario(client, "normal-week")
        await client.post(
            "/api/v1/usage/batches",
            headers=auth(OTHER_PRODUCER_KEY),
            json={"events": [event("other-1", agent_id="scout", quantity="1")]},
        )
        gauge = (await client.get("/api/v1/budgets/learning-lab", headers=auth(READER_KEY), params={"period": "2026-12"})).json()
        assert gauge["state"] == "over" and gauge["budget_source"] == "stored"
        finops = (await client.get("/api/v1/tenants/totals", headers=auth(FINOPS_KEY), params={"period": "2026-12"})).json()
        assert sorted(row["tenant_id"] for row in finops) == ["learning-lab", "other-tenant"]
        reader = (await client.get("/api/v1/tenants/totals", headers=auth(READER_KEY), params={"period": "2026-12"})).json()
        assert [row["tenant_id"] for row in reader] == ["learning-lab"]
        other_view = (
            await client.get(
                "/api/v1/attributions", headers=auth(OTHER_PRODUCER_KEY), params={"period": "2026-12", "by": "agent"}
            )
        ).json()
        assert [row["key"] for row in other_view] == ["scout"]
