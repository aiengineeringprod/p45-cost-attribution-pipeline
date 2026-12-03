"""Deterministic fixture scenarios. Event IDs are fixed, so replaying a scenario must add no cost.

Expected numbers live in fixtures/scenarios.json and are pinned by the regression tests.
"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from .config import FIXTURES_DIR
from .contracts import UsageEventIn

AGENTS = ("planner", "researcher", "writer")
TASKS = ("t-101", "t-102", "t-103")
FEATURES = ("chat", "report")
BASE = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def normal_week(prefix: str, count: int = 36) -> list[UsageEventIn]:
    events: list[UsageEventIn] = []
    for i in range(count):
        kind = i % 4
        common = {
            "event_id": f"{prefix}-{i:03d}",
            "agent_id": AGENTS[i % 3],
            "task_id": TASKS[(i // 3) % 3],
            "feature": FEATURES[i % 2],
            "occurred_at": BASE + timedelta(minutes=17 * i),
        }
        if kind == 0:
            events.append(
                UsageEventIn(**common, meter="input_tokens", model="fixture-large", quantity=Decimal(800 + (i * 53) % 1200))
            )
        elif kind == 1:
            events.append(
                UsageEventIn(**common, meter="output_tokens", model="fixture-large", quantity=Decimal(200 + (i * 31) % 400))
            )
        elif kind == 2:
            events.append(UsageEventIn(**common, meter="tool_calls", quantity=Decimal((i % 5) + 1)))
        else:
            events.append(UsageEventIn(**common, meter="compute_seconds", quantity=Decimal(f"{(15 + (i % 7) * 25) / 10:.3f}")))
    return events


def _boundary() -> list[UsageEventIn]:
    before = datetime(2026, 6, 30, 23, 30, tzinfo=UTC)
    after = datetime(2026, 7, 1, 0, 30, tzinfo=UTC)
    events = []
    for index, at in enumerate((before, before, after, after)):
        events.append(
            UsageEventIn(
                event_id=f"boundary-{index}",
                agent_id="planner",
                task_id="t-201",
                feature="chat",
                meter="input_tokens",
                model="fixture-large",
                quantity=Decimal(2000),
                occurred_at=at,
            )
        )
    return events


def _cross_tenant() -> list[UsageEventIn]:
    events = normal_week("xtenant", 4)
    for index in range(2):
        events.append(
            UsageEventIn(
                event_id=f"xtenant-foreign-{index}",
                tenant_id="other-tenant",
                agent_id="writer",
                meter="tool_calls",
                quantity=Decimal(3),
                occurred_at=BASE + timedelta(hours=index),
            )
        )
    return events


def _unpriced() -> list[UsageEventIn]:
    events = []
    for index in range(2):
        events.append(
            UsageEventIn(
                event_id=f"unpriced-model-{index}",
                agent_id="researcher",
                task_id="t-301",
                feature="report",
                meter="input_tokens",
                model="fixture-unknown",
                quantity=Decimal(1500),
                occurred_at=BASE + timedelta(minutes=index),
            )
        )
        events.append(
            UsageEventIn(
                event_id=f"unpriced-tool-{index}",
                agent_id="researcher",
                task_id="t-301",
                feature="report",
                meter="tool_calls",
                quantity=Decimal(2),
                occurred_at=BASE + timedelta(minutes=index + 5),
            )
        )
    return events


def build_events(name: str) -> list[UsageEventIn]:
    if name == "normal-week":
        return normal_week("normal-week")
    if name == "redelivery":
        base = normal_week("redelivery")
        return base + base[:36]  # At-least-once delivery: the same 36 facts arrive twice in one batch.
    if name == "price-boundary":
        return _boundary()
    if name == "cross-tenant":
        return _cross_tenant()
    if name == "unpriced":
        return _unpriced()
    raise KeyError(name)


def load_scenario_metadata() -> dict[str, dict]:
    data = json.loads((FIXTURES_DIR / "scenarios.json").read_text(encoding="utf-8"))
    return {item["name"]: item for item in data["scenarios"]}
