"""Regression: every fixture scenario reproduces its pinned counts and cost, through the real pipeline."""

import json
from decimal import Decimal

import pytest

from app.config import FIXTURES_DIR
from app.ingest import ownership_problem
from app.price import load_price_table, price_event
from app.scenarios import build_events

from ..conftest import PRODUCER_KEY, auth, requires_db, running_app

SCENARIOS = json.loads((FIXTURES_DIR / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
def test_pure_pricing_reproduces_pinned_expectations(scenario):
    _, versions = load_price_table(FIXTURES_DIR / "price_table.json")
    seen, cost, rejected, duplicates = set(), Decimal(0), 0, 0
    for item in build_events(scenario["name"]):
        if ownership_problem(item, "learning-lab"):
            rejected += 1
            continue
        if item.event_id in seen:
            duplicates += 1
            continue
        seen.add(item.event_id)
        line = price_event(versions, item.occurred_at, item.meter, item.model, item.quantity)
        cost += line.cost_usd
    assert len(build_events(scenario["name"])) == scenario["expected_events"]
    assert rejected == scenario["expected_rejected"]
    assert duplicates == scenario["expected_duplicates"]
    assert cost == Decimal(scenario["expected_cost_usd"])


@requires_db
@pytest.mark.parametrize("scenario", SCENARIOS, ids=[s["name"] for s in SCENARIOS])
async def test_pipeline_reproduces_pinned_expectations(scenario):
    async with running_app() as (_, client):
        resp = await client.post(f"/api/v1/scenarios/{scenario['name']}/run", headers=auth(PRODUCER_KEY))
        assert resp.status_code == 201
        body = resp.json()
        assert body["received"] == scenario["expected_events"]
        assert body["rejected"] == scenario["expected_rejected"]
        assert body["duplicates"] == scenario["expected_duplicates"]
        assert Decimal(body["cost_usd"]) == Decimal(scenario["expected_cost_usd"])
        rec = (await client.get("/api/v1/reconciliation", headers=auth(PRODUCER_KEY))).json()
        assert rec["balanced"] is True
