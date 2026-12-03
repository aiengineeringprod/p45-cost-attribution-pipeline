"""Stage 1: ingest. Checks ownership, then records each event exactly once per (tenant, event_id).

Duplicate delivery is normal (retries, at-least-once queues). A repeated event with an identical payload
is a duplicate and is not counted again. The same event_id with a different payload is a conflict: it is
rejected and never overwrites the stored fact.
"""

import hashlib
import json
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from .attribute import dimensions
from .contracts import UsageEventIn

Outcome = Literal["new", "duplicate", "conflict"]

INSERT_EVENT = text(
    """
    INSERT INTO usage_events_v1 (
      tenant_id, event_id, payload_hash, caller_id, batch_id, agent_id, task_id, feature,
      meter, model, quantity, occurred_at, period, ingested_at)
    VALUES (:tenant_id, :event_id, :payload_hash, :caller_id, :batch_id, :agent_id, :task_id, :feature,
      :meter, :model, :quantity, :occurred_at, :period, now())
    ON CONFLICT (tenant_id, event_id) DO NOTHING
    RETURNING id
    """
)
SELECT_EXISTING = text("SELECT id, payload_hash FROM usage_events_v1 WHERE tenant_id = :tenant_id AND event_id = :event_id")


def payload_hash(event: UsageEventIn) -> str:
    """Hash of the metering facts. The tenant claim is excluded: it is not part of the fact."""
    body = event.model_dump(mode="json", exclude={"tenant_id"})
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def ownership_problem(event: UsageEventIn, tenant_id: str) -> str | None:
    if event.tenant_id is not None and event.tenant_id != tenant_id:
        return "cross_tenant"
    return None


def classify_existing(stored_hash: str, new_hash: str) -> Outcome:
    return "duplicate" if stored_hash == new_hash else "conflict"


async def record_event(
    connection: AsyncConnection, *, tenant_id: str, caller_id: str, batch_id: UUID, event: UsageEventIn, period: str
) -> tuple[Outcome, int | None]:
    """Insert the event or classify the existing row. Returns the new row ID only when the event was new."""
    new_hash = payload_hash(event)
    agent, task, feature = dimensions(event)
    inserted = (
        await connection.execute(
            INSERT_EVENT,
            {
                "tenant_id": tenant_id,
                "event_id": event.event_id,
                "payload_hash": new_hash,
                "caller_id": caller_id,
                "batch_id": batch_id,
                "agent_id": agent,
                "task_id": task,
                "feature": feature,
                "meter": event.meter,
                "model": event.model or "-",
                "quantity": event.quantity,
                "occurred_at": event.occurred_at,
                "period": period,
            },
        )
    ).first()
    if inserted is not None:
        return "new", int(inserted[0])
    stored = (await connection.execute(SELECT_EXISTING, {"tenant_id": tenant_id, "event_id": event.event_id})).first()
    if stored is None:  # Unreachable under READ COMMITTED after a conflict; fail closed.
        raise RuntimeError("event conflict without a stored row")
    return classify_existing(stored[1], new_hash), None
