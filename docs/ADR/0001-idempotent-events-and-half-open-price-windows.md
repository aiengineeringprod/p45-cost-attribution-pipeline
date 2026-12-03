# ADR 0001: Idempotent usage events, half-open price windows, and reconciled aggregates

Status: accepted (learning project).

## Context

Usage metering is delivered at least once. Retries and redelivery are normal, so a naive counter double counts.
Prices change over time, so a cost must be computed with the price in force when the usage happened, not
when it was ingested. Finance needs totals that can be checked against the raw facts.

## Decision

1. **Idempotency key for usage is `(tenant_id, event_id)`.** A unique constraint enforces it inside the
   transaction (`INSERT ... ON CONFLICT DO NOTHING`). An identical payload is a duplicate. A different payload
   under the same key is a conflict, and the stored fact is never overwritten.
2. **The tenant is not in the payload hash.** It is a claim checked against the credential. A mismatched claim
   is rejected per event (`cross_tenant`).
3. **Batch retries use `Idempotency-Key`.** The batch is claimed in its own row. A completed key replays the
   stored result. A stale in-progress claim is taken over; event-level deduplication keeps that safe.
4. **Price windows are half-open and must not overlap.** The version in force at `occurred_at` prices the event.
   The table is validated at startup.
5. **Every accepted event produces one attribution row,** including unpriced ones (cost zero, with a reason).
6. **Aggregates are additive deltas in the same transaction** as the event and attribution rows.
7. **Money is `Decimal` and `numeric(18,8)`.** Floats are not used.
8. **Budgets are advisory.** Usage is always recorded; the gauge reports warning (80%) and over (100%).

## Consequences

- Duplicate delivery cannot change totals, and the tests pin that behaviour.
- Reconciliation is an equality check across three views (raw, attribution, aggregate).
- A commit whose outcome is unknown returns 502, and the client must retry with the same key. The client cannot
  know whether it was recorded, so the design relies on deduplication, not on the response.
- Prices are fixtures. Any cost shown is illustrative until a governed price source replaces the table.
- Budget enforcement is a deliberate non-goal: blocking ingestion would drop real usage and break reconciliation.

## Alternatives considered

- Client-side totals: rejected, because a client report can be stale or duplicated.
- Pricing at ingest time: rejected, because late events would be priced with the wrong version.
- Hard budget blocking: rejected for the reason above; a separate throttling control is the right place for it.
