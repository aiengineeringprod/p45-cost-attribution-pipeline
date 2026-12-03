"""Price-version selection, half-open windows, rate lookup and table validation."""

import copy
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.config import FIXTURES_DIR
from app.price import cost_of, load_price_table, parse_price_table, price_event, select_version

SOURCE, VERSIONS = load_price_table(FIXTURES_DIR / "price_table.json")
JAN = datetime(2026, 1, 1, tzinfo=UTC)
JUL_START = datetime(2026, 7, 1, tzinfo=UTC)


def test_fixture_table_is_labelled_as_fixture_not_live_azure():
    assert "FIXTURE" in SOURCE and "not live Azure" in SOURCE
    assert [v.version for v in VERSIONS] == ["fixture-2026-01", "fixture-2026-07"]


def test_window_start_is_inclusive_and_window_end_is_exclusive():
    assert select_version(VERSIONS, JUL_START).version == "fixture-2026-07"
    just_before = datetime(2026, 6, 30, 23, 59, 59, 999999, tzinfo=UTC)
    assert select_version(VERSIONS, just_before).version == "fixture-2026-01"


def test_time_before_first_version_has_no_price():
    assert select_version(VERSIONS, datetime(2025, 12, 31, tzinfo=UTC)) is None
    line = price_event(VERSIONS, datetime(2025, 12, 31, tzinfo=UTC), "tool_calls", None, Decimal(1))
    assert (line.status, line.reason, line.price_version, line.cost_usd) == ("unpriced", "no_price_version", "none", 0)


def test_open_ended_latest_version_covers_future_dates():
    assert select_version(VERSIONS, datetime(2031, 1, 1, tzinfo=UTC)).version == "fixture-2026-07"


def test_token_cost_uses_per_thousand_unit_size():
    line = price_event(VERSIONS, JAN, "input_tokens", "fixture-large", Decimal(1200))
    assert line.status == "priced" and line.price_version == "fixture-2026-01"
    assert line.cost_usd == Decimal("0.00360000")


def test_same_usage_costs_less_after_the_price_change():
    before = price_event(VERSIONS, JAN, "input_tokens", "fixture-large", Decimal(1000)).cost_usd
    after = price_event(VERSIONS, JUL_START, "input_tokens", "fixture-large", Decimal(1000)).cost_usd
    assert before == Decimal("0.00300000") and after == Decimal("0.00250000") and after < before


def test_token_meter_without_model_is_unpriced_not_free():
    line = price_event(VERSIONS, JAN, "output_tokens", None, Decimal(10))
    assert (line.status, line.reason, line.cost_usd) == ("unpriced", "no_rate", Decimal(0))
    assert line.price_version == "fixture-2026-01"


def test_unknown_model_is_unpriced():
    assert price_event(VERSIONS, JAN, "input_tokens", "fixture-unknown", Decimal(5)).reason == "no_rate"


def test_zero_quantity_costs_zero_and_is_still_priced():
    line = price_event(VERSIONS, JUL_START, "compute_seconds", None, Decimal("0"))
    assert line.status == "priced"
    assert line.cost_usd == 0


def test_cost_rounds_half_even_to_eight_places():
    rate = VERSIONS[0].rates[("compute_seconds", "-")]
    assert cost_of(Decimal("1.000000005"), rate) == (Decimal("1.000000005") * rate.unit_price).quantize(Decimal("0.00000001"))


def _table(**edits) -> dict:
    data = copy.deepcopy(
        {
            "versions": [
                {
                    "version": "a",
                    "effective_from": "2026-01-01T00:00:00Z",
                    "effective_to": "2026-07-01T00:00:00Z",
                    "rates": [{"meter": "tool_calls", "model": "-", "unit_size": 1, "unit_price_usd": "0.001"}],
                },
                {
                    "version": "b",
                    "effective_from": "2026-07-01T00:00:00Z",
                    "effective_to": None,
                    "rates": [{"meter": "tool_calls", "model": "-", "unit_size": 1, "unit_price_usd": "0.002"}],
                },
            ]
        }
    )
    data.update(edits)
    return data


def test_parse_accepts_a_valid_table():
    assert [v.version for v in parse_price_table(_table())[1]] == ["a", "b"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["versions"][1].update(effective_from="2026-06-30T00:00:00Z"),  # overlap
        lambda d: d["versions"][0]["rates"][0].update(unit_price_usd="-0.1"),  # negative price
        lambda d: d["versions"][0]["rates"][0].update(meter="gpu_hours"),  # unknown meter
        lambda d: d["versions"][0].update(version="b"),  # duplicate version name
        lambda d: d["versions"][0].update(effective_to="2026-01-01T00:00:00Z"),  # empty window
        lambda d: d["versions"][0]["rates"][0].update(unit_price_usd="free"),  # not a decimal
        lambda d: d.update(versions=[]),  # no versions
    ],
)
def test_parse_rejects_tampered_tables(mutate):
    data = _table()
    mutate(data)
    with pytest.raises(ValueError):
        parse_price_table(data)
