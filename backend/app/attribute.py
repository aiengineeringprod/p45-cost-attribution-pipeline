"""Stage 3: attribute. Assigns each accepted event's priced cost to tenant, agent, task and feature.

Every accepted event gets exactly one attribution row, including unpriced ones (cost 0, with a reason).
Missing task or feature labels fall back to "unassigned" so no cost is ever dropped from the totals.
"""

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from .contracts import UNASSIGNED, UsageEventIn
from .price import PricedLine

INSERT_ATTRIBUTION = text(
    """
    INSERT INTO attributions_v1 (
      event_row_id, tenant_id, period, agent_id, task_id, feature, meter, model, quantity,
      status, reason, price_version, unit_price, cost_usd)
    VALUES (:event_row_id, :tenant_id, :period, :agent_id, :task_id, :feature, :meter, :model, :quantity,
      :status, :reason, :price_version, :unit_price, :cost_usd)
    """
)

GROUP_COLUMNS = {
    "agent": "agent_id",
    "task": "task_id",
    "feature": "feature",
    "meter": "meter",
    "price_version": "price_version",
    "model": "model",
}


def dimensions(event: UsageEventIn) -> tuple[str, str, str]:
    return event.agent_id, event.task_id or UNASSIGNED, event.feature or UNASSIGNED


def attribution_record(
    event: UsageEventIn, *, tenant_id: str, period: str, event_row_id: int, line: PricedLine
) -> dict[str, Any]:
    agent, task, feature = dimensions(event)
    return {
        "event_row_id": event_row_id,
        "tenant_id": tenant_id,
        "period": period,
        "agent_id": agent,
        "task_id": task,
        "feature": feature,
        "meter": event.meter,
        "model": event.model or "-",
        "quantity": event.quantity,
        "status": line.status,
        "reason": line.reason,
        "price_version": line.price_version,
        "unit_price": line.unit_price,
        "cost_usd": line.cost_usd,
    }


async def write_attribution(connection: AsyncConnection, record: dict[str, Any]) -> None:
    await connection.execute(INSERT_ATTRIBUTION, record)


def breakdown(records: Iterable[dict[str, Any]], by: str) -> dict[str, dict[str, Decimal | int]]:
    """Group attribution records by one dimension. Pure function; used by reconciliation tests."""
    column = GROUP_COLUMNS[by]
    totals: dict[str, dict[str, Decimal | int]] = {}
    for record in records:
        bucket = totals.setdefault(str(record[column]), {"event_count": 0, "quantity": Decimal(0), "cost_usd": Decimal(0)})
        bucket["event_count"] += 1
        bucket["quantity"] += Decimal(record["quantity"])
        bucket["cost_usd"] += Decimal(record["cost_usd"])
    return totals
