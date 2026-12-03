"""PostgreSQL access: batch claims for Idempotency-Key, budgets, read models and reconciliation.

Every read takes the tenant from the caller's credential. Only the finops role may read across tenants,
and then only aggregate rows (no raw events).
"""

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from .attribute import GROUP_COLUMNS
from .contracts import DomainError

CLAIM_INSERT = text(
    """
    INSERT INTO ingest_batches_v1 (id, tenant_id, caller_id, idempotency_key, fingerprint, status, claimed_at, created_at)
    VALUES (:id, :tenant_id, :caller_id, :key, :fingerprint, 'in_progress', now(), now())
    ON CONFLICT (tenant_id, idempotency_key) DO NOTHING
    RETURNING id
    """
)
CLAIM_SELECT = text(
    "SELECT id, fingerprint, status, claimed_at, result FROM ingest_batches_v1 "
    "WHERE tenant_id = :tenant_id AND idempotency_key = :key"
)
CLAIM_STEAL = text(
    """
    UPDATE ingest_batches_v1 SET claimed_at = now()
    WHERE id = :id AND status = 'in_progress' AND claimed_at < now() - make_interval(secs => :stale)
    RETURNING id
    """
)


class CostStore:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine

    async def claim_batch(
        self, *, tenant_id: str, caller_id: str, key: str | None, fingerprint: str, stale_seconds: int
    ) -> tuple[UUID, dict[str, Any] | None]:
        """Returns (batch_id, None) when this request owns the work, or (stored_id, stored_result) for a replay."""
        batch_id = uuid4()
        if key is None:
            async with self.engine.begin() as connection:
                await connection.execute(
                    text(
                        "INSERT INTO ingest_batches_v1 (id, tenant_id, caller_id, idempotency_key, fingerprint, "
                        "status, claimed_at, created_at) VALUES (:id, :tenant_id, :caller_id, NULL, :fp, "
                        "'in_progress', now(), now())"
                    ),
                    {"id": batch_id, "tenant_id": tenant_id, "caller_id": caller_id, "fp": fingerprint},
                )
            return batch_id, None
        async with self.engine.begin() as connection:
            inserted = (
                await connection.execute(
                    CLAIM_INSERT,
                    {
                        "id": batch_id,
                        "tenant_id": tenant_id,
                        "caller_id": caller_id,
                        "key": key,
                        "fingerprint": fingerprint,
                    },
                )
            ).first()
            if inserted is not None:
                return batch_id, None
            row = (await connection.execute(CLAIM_SELECT, {"tenant_id": tenant_id, "key": key})).mappings().one()
            if row["fingerprint"] != fingerprint:
                raise DomainError(409, "IDEMPOTENCY_CONFLICT", "Idempotency-Key was used for a different batch")
            if row["status"] == "completed":
                return row["id"], dict(row["result"])
            stolen = (await connection.execute(CLAIM_STEAL, {"id": row["id"], "stale": stale_seconds})).first()
            if stolen is not None:
                return row["id"], None
        raise DomainError(409, "IDEMPOTENCY_IN_PROGRESS", "A batch with this Idempotency-Key is still in progress")

    async def complete_batch(self, batch_id: UUID, result: dict[str, Any]) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    "UPDATE ingest_batches_v1 SET status = 'completed', result = CAST(:result AS jsonb), "
                    "completed_at = now() WHERE id = :id"
                ),
                {"id": batch_id, "result": json.dumps(result, default=str)},
            )

    async def release_claim(self, batch_id: UUID) -> None:
        """Called only when the transaction is known to have rolled back, so a retry can start cleanly."""
        async with self.engine.begin() as connection:
            await connection.execute(
                text("DELETE FROM ingest_batches_v1 WHERE id = :id AND status = 'in_progress'"), {"id": batch_id}
            )

    async def list_batches(self, tenant_id: str, limit: int) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            rows = (
                await connection.execute(
                    text(
                        "SELECT result FROM ingest_batches_v1 WHERE tenant_id = :t AND status = 'completed' "
                        "ORDER BY created_at DESC LIMIT :n"
                    ),
                    {"t": tenant_id, "n": limit},
                )
            ).all()
        return [dict(row[0]) for row in rows]

    async def budget(self, tenant_id: str, period: str) -> tuple[Decimal, str] | None:
        async with self.engine.connect() as connection:
            row = (
                await connection.execute(
                    text("SELECT budget_usd FROM tenant_budgets_v1 WHERE tenant_id = :t AND period = :p"),
                    {"t": tenant_id, "p": period},
                )
            ).first()
        return None if row is None else (Decimal(row[0]), "stored")

    async def set_budget(self, tenant_id: str, period: str, amount: Decimal, actor: str) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO tenant_budgets_v1 (tenant_id, period, budget_usd, updated_by, updated_at) "
                    "VALUES (:t, :p, :amount, :actor, now()) "
                    "ON CONFLICT (tenant_id, period) DO UPDATE SET budget_usd = EXCLUDED.budget_usd, "
                    "updated_by = EXCLUDED.updated_by, updated_at = now()"
                ),
                {"t": tenant_id, "p": period, "amount": amount, "actor": actor},
            )

    async def spent(self, tenant_id: str, period: str) -> Decimal:
        async with self.engine.connect() as connection:
            value = await connection.scalar(
                text("SELECT COALESCE(SUM(cost_usd), 0) FROM cost_aggregates_v1 WHERE tenant_id = :t AND period = :p"),
                {"t": tenant_id, "p": period},
            )
        return Decimal(value or 0)

    async def breakdown(self, tenant_id: str, period: str, by: str) -> list[dict[str, Any]]:
        column = GROUP_COLUMNS[by]
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            f"SELECT {column} AS key, SUM(event_count) AS event_count, SUM(quantity) AS quantity, "
                            "SUM(cost_usd) AS cost_usd FROM cost_aggregates_v1 WHERE tenant_id = :t AND period = :p "
                            f"GROUP BY {column} ORDER BY SUM(cost_usd) DESC, {column}"
                        ),
                        {"t": tenant_id, "p": period},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    async def tenant_totals(self, period: str, tenant_id: str | None) -> list[dict[str, Any]]:
        clause = "AND tenant_id = :t" if tenant_id else ""
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            f"SELECT tenant_id, SUM(event_count) AS event_count, SUM(cost_usd) AS cost_usd "
                            f"FROM cost_aggregates_v1 WHERE period = :p {clause} GROUP BY tenant_id ORDER BY tenant_id"
                        ),
                        {"p": period, "t": tenant_id},
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    async def reconciliation(self, tenant_id: str, period: str) -> dict[str, Any]:
        """Raw events, attribution rows and aggregates must agree on counts, quantities and cost."""
        params = {"t": tenant_id, "p": period}
        async with self.engine.connect() as connection:
            raw = (
                await connection.execute(
                    text("SELECT COUNT(*), COALESCE(SUM(quantity), 0) FROM usage_events_v1 WHERE tenant_id = :t AND period = :p"),
                    params,
                )
            ).one()
            attributed = (
                await connection.execute(
                    text(
                        "SELECT COUNT(*), COALESCE(SUM(quantity), 0), COALESCE(SUM(cost_usd), 0) FROM attributions_v1 "
                        "WHERE tenant_id = :t AND period = :p"
                    ),
                    params,
                )
            ).one()
            aggregate = (
                await connection.execute(
                    text(
                        "SELECT COALESCE(SUM(event_count), 0), COALESCE(SUM(quantity), 0), COALESCE(SUM(cost_usd), 0) "
                        "FROM cost_aggregates_v1 WHERE tenant_id = :t AND period = :p"
                    ),
                    params,
                )
            ).one()
        raw_count, raw_qty = int(raw[0]), Decimal(raw[1])
        attr_count, attr_qty, attr_cost = int(attributed[0]), Decimal(attributed[1]), Decimal(attributed[2])
        agg_count, agg_qty, agg_cost = int(aggregate[0]), Decimal(aggregate[1]), Decimal(aggregate[2])
        balanced = (raw_count == attr_count == agg_count) and (raw_qty == attr_qty == agg_qty) and attr_cost == agg_cost
        return {
            "tenant_id": tenant_id,
            "period": period,
            "raw_events": raw_count,
            "attributed_events": attr_count,
            "aggregate_events": agg_count,
            "raw_quantity": raw_qty,
            "aggregate_quantity": agg_qty,
            "attributed_cost_usd": attr_cost,
            "aggregate_cost_usd": agg_cost,
            "balanced": balanced,
        }

    async def recent_events(self, tenant_id: str, limit: int) -> list[dict[str, Any]]:
        async with self.engine.connect() as connection:
            rows = (
                (
                    await connection.execute(
                        text(
                            "SELECT e.event_id, e.batch_id, e.agent_id, e.task_id, e.feature, e.meter, e.model, e.quantity, "
                            "e.occurred_at, a.status, a.reason, a.price_version, a.unit_price, a.cost_usd "
                            "FROM usage_events_v1 e JOIN attributions_v1 a ON a.event_row_id = e.id "
                            "WHERE e.tenant_id = :t ORDER BY e.id DESC LIMIT :n"
                        ),
                        {"t": tenant_id, "n": limit},
                    )
                )
                .mappings()
                .all()
            )
        return [{**dict(row), "batch_id": str(row["batch_id"])} for row in rows]

    async def audit(
        self,
        connection: AsyncConnection,
        *,
        tenant_id: str,
        caller_id: str,
        action: str,
        resource: str,
        outcome: str,
        request_id: str,
    ) -> None:
        await connection.execute(
            text(
                "INSERT INTO audit_events_v1 (tenant_id, caller_id, action, resource, outcome, request_id, at) "
                "VALUES (:t, :c, :a, :r, :o, :q, :at)"
            ),
            {"t": tenant_id, "c": caller_id, "a": action, "r": resource, "o": outcome, "q": request_id, "at": datetime.now(UTC)},
        )
