"""Orchestrates the four stages for one ingest batch.

Ownership: the tenant comes from the credential. Idempotency: an Idempotency-Key claims the batch, and each
event is also deduplicated by (tenant, event_id), so a retry after any failure is safe.
Deadlines: the whole batch runs under one asyncio deadline. A missed deadline rolls the transaction back.
Unknown outcome: if the commit itself fails at the connection level, the outcome is unknown and the caller
must retry with the same Idempotency-Key. The event-level deduplication makes that retry safe.
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from . import telemetry
from .aggregate import fold, period_of, upsert_totals
from .attribute import attribution_record, write_attribution
from .config import Settings
from .contracts import (
    WRITE_ROLES,
    BatchView,
    DomainError,
    Principal,
    Rejection,
    UsageBatchIn,
    UsageEventIn,
)
from .ingest import ownership_problem, record_event
from .price import NO_VERSION, PriceVersion, price_event
from .store import CostStore

MAX_CAPACITY_WAIT_SECONDS = 0.05


class UnknownOutcome(Exception):
    """Raised after a commit whose result the server could not confirm."""


@dataclass
class _Counts:
    accepted: int = 0
    duplicates: int = 0
    conflicts: int = 0
    rejected: int = 0
    priced: int = 0
    unpriced: int = 0
    cost: Decimal = Decimal(0)
    versions: set[str] = field(default_factory=set)
    rejections: list[Rejection] = field(default_factory=list)


def batch_fingerprint(body: UsageBatchIn) -> str:
    """Retries may change the deadline or the simulation flag. Only the events define the batch."""
    events = [event.model_dump(mode="json") for event in body.events]
    return hashlib.sha256(json.dumps(events, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class CostPipeline:
    def __init__(self, settings: Settings, engine: AsyncEngine, store: CostStore, versions: list[PriceVersion]):
        self.settings = settings
        self.engine = engine
        self.store = store
        self.versions = versions
        self.semaphore = asyncio.Semaphore(settings.max_concurrent_ingests)

    async def ingest(
        self, principal: Principal, body: UsageBatchIn, *, idempotency_key: str | None, request_id: str
    ) -> tuple[BatchView, bool]:
        """Returns (view, created). created is False when a stored result is replayed."""
        if principal.role not in WRITE_ROLES:
            raise DomainError(403, "ROLE_REQUIRED", "This action requires the producer role")
        if body.simulate and not self.settings.fault_injection_enabled:
            raise DomainError(422, "FAULT_INJECTION_DISABLED", "Fault injection is disabled in this environment")
        fingerprint = batch_fingerprint(body)
        batch_id, replay = await self.store.claim_batch(
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            key=idempotency_key,
            fingerprint=fingerprint,
            stale_seconds=self.settings.stale_claim_seconds,
        )
        if replay is not None:
            telemetry.batches_total.labels(status="replayed").inc()
            return BatchView.model_validate({**replay, "outcome": "replayed"}), False
        try:
            await asyncio.wait_for(self.semaphore.acquire(), timeout=MAX_CAPACITY_WAIT_SECONDS)
        except TimeoutError:
            await self.store.release_claim(batch_id)
            raise DomainError(429, "CAPACITY_EXHAUSTED", "Too many batches in flight; retry shortly") from None
        try:
            counts = await asyncio.wait_for(self._process(principal, body, batch_id), timeout=body.deadline_ms / 1000)
        except TimeoutError:
            await self._release_if_keyed(idempotency_key, batch_id)
            telemetry.batches_total.labels(status="timeout").inc()
            raise DomainError(
                504, "DEPENDENCY_TIMEOUT", "Batch missed its deadline and was rolled back; retry with the same Idempotency-Key"
            ) from None
        except UnknownOutcome:
            telemetry.batches_total.labels(status="unknown_outcome").inc()
            raise DomainError(
                502, "UNKNOWN_REMOTE_OUTCOME", "Commit outcome unknown; retry with the same Idempotency-Key after a short wait"
            ) from None
        except (OperationalError, InterfaceError, SQLAlchemyError):
            await self._release_if_keyed(idempotency_key, batch_id)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Store unavailable; nothing was recorded") from None
        finally:
            self.semaphore.release()
        view = self._view(principal, body, batch_id, idempotency_key, request_id, counts)
        await self.store.complete_batch(batch_id, view.model_dump(mode="json"))
        telemetry.batches_total.labels(status="completed").inc()
        return view, True

    async def _release_if_keyed(self, key: str | None, batch_id: UUID) -> None:
        if key is not None:
            await self.store.release_claim(batch_id)

    async def _process(self, principal: Principal, body: UsageBatchIn, batch_id: UUID) -> _Counts:
        counts = _Counts()
        records: list[dict[str, Any]] = []
        async with self.engine.connect() as connection:
            transaction = await connection.begin()
            try:
                if body.simulate == "slow_store":
                    await asyncio.sleep(body.deadline_ms / 1000 + 0.5)  # Deadline expires; cancellation rolls back.
                for event in body.events:
                    await self._one_event(connection, principal, event, batch_id, counts, records)
                await upsert_totals(connection, fold(records))
                await self.store.audit(
                    connection,
                    tenant_id=principal.tenant_id,
                    caller_id=principal.caller_id,
                    action="usage.ingest",
                    resource="usage_batch",
                    outcome="committed",
                    request_id=str(batch_id),
                )
                try:
                    await transaction.commit()
                except (OperationalError, InterfaceError) as exc:
                    raise UnknownOutcome from exc
                if body.simulate == "unknown_commit":
                    raise UnknownOutcome  # Commit succeeded; the response is lost, as on a network failure.
            except BaseException:
                if transaction.is_active:
                    await transaction.rollback()
                raise
        return counts

    async def _one_event(
        self,
        connection: AsyncConnection,
        principal: Principal,
        event: UsageEventIn,
        batch_id: UUID,
        counts: _Counts,
        records: list[dict[str, Any]],
    ) -> None:
        problem = ownership_problem(event, principal.tenant_id)
        if problem is not None:
            counts.rejected += 1
            counts.rejections.append(Rejection(event_id=event.event_id, reason=problem))
            telemetry.events_total.labels(disposition="rejected").inc()
            return
        period = period_of(event.occurred_at)
        with telemetry.tracer.start_as_current_span("ingest.record"):
            outcome, row_id = await record_event(
                connection,
                tenant_id=principal.tenant_id,
                caller_id=principal.caller_id,
                batch_id=batch_id,
                event=event,
                period=period,
            )
        if outcome == "duplicate":
            counts.duplicates += 1
            telemetry.events_total.labels(disposition="duplicate").inc()
            return
        if outcome == "conflict":
            counts.conflicts += 1
            counts.rejections.append(Rejection(event_id=event.event_id, reason="event_id_conflict"))
            telemetry.events_total.labels(disposition="conflict").inc()
            return
        counts.accepted += 1
        telemetry.events_total.labels(disposition="accepted").inc()
        with telemetry.tracer.start_as_current_span("price"):
            line = price_event(self.versions, event.occurred_at, event.meter, event.model, event.quantity)
        telemetry.priced_total.labels(status=line.status, reason=line.reason).inc()
        if line.status == "priced":
            counts.priced += 1
            counts.cost += line.cost_usd
            telemetry.cost_usd_total.inc(float(line.cost_usd))
        else:
            counts.unpriced += 1
        if line.price_version != NO_VERSION:
            counts.versions.add(line.price_version)
        record = attribution_record(event, tenant_id=principal.tenant_id, period=period, event_row_id=row_id or 0, line=line)
        with telemetry.tracer.start_as_current_span("attribute"):
            await write_attribution(connection, record)
        records.append(record)

    def _view(
        self, principal: Principal, body: UsageBatchIn, batch_id: UUID, key: str | None, request_id: str, counts: _Counts
    ) -> BatchView:
        return BatchView(
            id=str(batch_id),
            status="completed",
            outcome="created",
            tenant_id=principal.tenant_id,
            caller_id=principal.caller_id,
            idempotency_key=key,
            received=len(body.events),
            accepted=counts.accepted,
            duplicates=counts.duplicates,
            conflicts=counts.conflicts,
            rejected=counts.rejected,
            priced=counts.priced,
            unpriced=counts.unpriced,
            cost_usd=counts.cost,
            price_versions=sorted(counts.versions),
            rejections=counts.rejections[:50],
            request_id=request_id,
            created_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
        )
