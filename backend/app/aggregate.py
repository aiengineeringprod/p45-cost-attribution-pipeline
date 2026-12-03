"""Stage 4: aggregate. Folds this batch's attribution records into Postgres totals.

Totals are upserted with additive deltas inside the same transaction as the event and attribution rows.
Because the event insert is idempotent, a duplicate never reaches this stage, so totals cannot double count.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from .contracts import BudgetState

WARNING_RATIO = 0.8
UPSERT_AGGREGATE = text(
    """
    INSERT INTO cost_aggregates_v1 (
      tenant_id, period, agent_id, task_id, feature, meter, model, price_version,
      event_count, quantity, cost_usd, updated_at)
    VALUES (:tenant_id, :period, :agent_id, :task_id, :feature, :meter, :model, :price_version,
      :event_count, :quantity, :cost_usd, now())
    ON CONFLICT (tenant_id, period, agent_id, task_id, feature, meter, model, price_version)
    DO UPDATE SET
      event_count = cost_aggregates_v1.event_count + EXCLUDED.event_count,
      quantity = cost_aggregates_v1.quantity + EXCLUDED.quantity,
      cost_usd = cost_aggregates_v1.cost_usd + EXCLUDED.cost_usd,
      updated_at = now()
    """
)


@dataclass
class Totals:
    event_count: int = 0
    quantity: Decimal = Decimal(0)
    cost_usd: Decimal = Decimal(0)


def period_of(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m")


def fold(records: Iterable[dict[str, Any]]) -> dict[tuple, Totals]:
    folded: dict[tuple, Totals] = {}
    for record in records:
        key = (
            record["tenant_id"],
            record["period"],
            record["agent_id"],
            record["task_id"],
            record["feature"],
            record["meter"],
            record["model"],
            record["price_version"],
        )
        totals = folded.setdefault(key, Totals())
        totals.event_count += 1
        totals.quantity += Decimal(record["quantity"])
        totals.cost_usd += Decimal(record["cost_usd"])
    return folded


async def upsert_totals(connection: AsyncConnection, folded: dict[tuple, Totals]) -> None:
    for key, totals in folded.items():
        tenant_id, period, agent, task, feature, meter, model, price_version = key
        await connection.execute(
            UPSERT_AGGREGATE,
            {
                "tenant_id": tenant_id,
                "period": period,
                "agent_id": agent,
                "task_id": task,
                "feature": feature,
                "meter": meter,
                "model": model,
                "price_version": price_version,
                "event_count": totals.event_count,
                "quantity": totals.quantity,
                "cost_usd": totals.cost_usd,
            },
        )


def budget_state(spent: Decimal, budget: Decimal) -> tuple[float, BudgetState]:
    """Ratio of spend to budget and its band. A zero budget is over as soon as anything is spent."""
    if budget <= 0:
        return (0.0 if spent == 0 else 1.0), ("ok" if spent == 0 else "over")
    ratio = float(spent / budget)
    if ratio > 1:
        return ratio, "over"
    if ratio >= WARNING_RATIO:
        return ratio, "warning"
    return ratio, "ok"
