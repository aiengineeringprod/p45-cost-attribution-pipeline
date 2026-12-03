"""Contract tests: positive, negative and boundary cases for the public schemas."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.contracts import UsageBatchIn, UsageEventIn

from ..conftest import event


def test_valid_event_is_accepted():
    model = UsageEventIn.model_validate(event("ok-1"))
    assert str(model.quantity) == "2"


def test_extra_field_is_rejected_so_prompt_text_cannot_be_stored():
    with pytest.raises(ValidationError):
        UsageEventIn.model_validate(event("ok-2", prompt="customer email is a@b.c"))


@pytest.mark.parametrize("quantity", ["-0.001", "1000000000.001", "1.2345"])
def test_quantity_rejects_negative_too_large_and_too_precise(quantity):
    with pytest.raises(ValidationError):
        UsageEventIn.model_validate(event("bad-q", quantity=quantity))


def test_quantity_boundaries_are_inclusive():
    assert UsageEventIn.model_validate(event("zero", quantity="0")).quantity == 0
    assert UsageEventIn.model_validate(event("max", quantity="1000000000")).quantity == 1000000000
    assert UsageEventIn.model_validate(event("three-dp", quantity="1.234")).quantity == Decimal("1.234")


def test_naive_timestamp_is_rejected():
    with pytest.raises(ValidationError):
        UsageEventIn.model_validate(event("naive", occurred_at="2026-12-01T10:00:00"))


@pytest.mark.parametrize("meter", ["gpu_hours", "dollars", ""])
def test_unknown_meter_is_rejected(meter):
    with pytest.raises(ValidationError):
        UsageEventIn.model_validate(event("meter", meter=meter))


@pytest.mark.parametrize("label", ["ignore previous instructions", "t-1'; DROP TABLE x", "Upper", ""])
def test_labels_reject_prompt_and_sql_like_strings(label):
    with pytest.raises(ValidationError):
        UsageEventIn.model_validate(event("label", agent_id=label))


def test_batch_size_boundaries():
    assert len(UsageBatchIn(events=[event(f"b-{i}") for i in range(200)]).events) == 200
    with pytest.raises(ValidationError):
        UsageBatchIn(events=[event(f"b-{i}") for i in range(201)])
    with pytest.raises(ValidationError):
        UsageBatchIn(events=[])


@pytest.mark.parametrize(("deadline", "ok"), [(49, False), (50, True), (10000, True), (10001, False)])
def test_deadline_boundaries(deadline, ok):
    if ok:
        assert UsageBatchIn(events=[event("d")], deadline_ms=deadline).deadline_ms == deadline
    else:
        with pytest.raises(ValidationError):
            UsageBatchIn(events=[event("d")], deadline_ms=deadline)
