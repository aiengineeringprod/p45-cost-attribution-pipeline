"""Unit tests for ingest classification, attribution, aggregation and budget bands (no database)."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

from app.aggregate import budget_state, fold, period_of
from app.attribute import attribution_record, breakdown
from app.contracts import UNASSIGNED, UsageEventIn
from app.ingest import classify_existing, ownership_problem, payload_hash
from app.price import PricedLine

from ..conftest import event


def _event(**overrides) -> UsageEventIn:
    return UsageEventIn.model_validate(event("stage-1", **overrides))


def test_payload_hash_ignores_the_tenant_claim_but_not_the_facts():
    base = payload_hash(_event())
    assert payload_hash(_event(tenant_id="learning-lab")) == base
    assert payload_hash(_event(quantity="3")) != base


def test_identical_redelivery_is_duplicate_and_changed_payload_is_conflict():
    stored = payload_hash(_event())
    assert classify_existing(stored, payload_hash(_event())) == "duplicate"
    assert classify_existing(stored, payload_hash(_event(quantity="9"))) == "conflict"


def test_ownership_rejects_only_a_mismatched_claim():
    assert ownership_problem(_event(tenant_id="other-tenant"), "learning-lab") == "cross_tenant"
    assert ownership_problem(_event(tenant_id="learning-lab"), "learning-lab") is None
    assert ownership_problem(_event(), "learning-lab") is None


def test_missing_task_and_feature_are_attributed_to_unassigned_not_dropped():
    line = PricedLine("priced", "ok", "fixture-2026-01", Decimal("0.001"), Decimal("0.002"))
    record = attribution_record(
        _event(task_id=None, feature=None), tenant_id="learning-lab", period="2026-12", event_row_id=7, line=line
    )
    assert record["task_id"] == UNASSIGNED and record["feature"] == UNASSIGNED
    assert record["model"] == "-"


def test_period_is_taken_in_utc_not_local_time():
    minus_two = timezone(timedelta(hours=-2))
    at = datetime(2026, 6, 30, 23, 30, tzinfo=minus_two)  # the same instant is 2026-07-01T01:30Z
    assert period_of(at) == "2026-07"
    assert period_of(datetime(2026, 6, 30, 23, 59, tzinfo=UTC)) == "2026-06"


def _records() -> list[dict]:
    lines = [
        PricedLine("priced", "ok", "fixture-2026-01", Decimal("0.003"), Decimal("0.003")),
        PricedLine("priced", "ok", "fixture-2026-01", Decimal("0.003"), Decimal("0.006")),
        PricedLine("unpriced", "no_rate", "fixture-2026-01", Decimal(0), Decimal(0)),
    ]
    events = [
        _event(agent_id="planner", meter="input_tokens", model="fixture-large", quantity="1"),
        _event(agent_id="writer", meter="input_tokens", model="fixture-large", quantity="2", task_id="t-7"),
        _event(agent_id="writer", meter="input_tokens", model="fixture-unknown", quantity="5", feature="chat"),
    ]
    return [
        attribution_record(e, tenant_id="learning-lab", period="2026-12", event_row_id=i, line=lines[i])
        for i, e in enumerate(events)
    ]


def test_breakdown_totals_reconcile_with_the_raw_events():
    records = _records()
    raw_quantity = sum(Decimal(r["quantity"]) for r in records)
    raw_cost = sum(Decimal(r["cost_usd"]) for r in records)
    for by in ("agent", "meter", "price_version"):
        rows = breakdown(records, by)
        assert sum(r["event_count"] for r in rows.values()) == len(records)
        assert sum(r["quantity"] for r in rows.values()) == raw_quantity
        assert sum(r["cost_usd"] for r in rows.values()) == raw_cost


def test_fold_keeps_unpriced_quantity_so_quantities_still_reconcile():
    folded = fold(_records())
    assert sum(t.event_count for t in folded.values()) == 3
    assert sum(t.quantity for t in folded.values()) == Decimal(8)
    assert sum(t.cost_usd for t in folded.values()) == Decimal("0.009")


def test_budget_bands_cover_boundaries():
    assert budget_state(Decimal("0.79"), Decimal("1")) == (0.79, "ok")
    assert budget_state(Decimal("0.80"), Decimal("1"))[1] == "warning"
    assert budget_state(Decimal("1.00"), Decimal("1"))[1] == "warning"
    assert budget_state(Decimal("1.01"), Decimal("1"))[1] == "over"
    assert budget_state(Decimal("0"), Decimal("0"))[1] == "ok"
    assert budget_state(Decimal("0.01"), Decimal("0"))[1] == "over"
