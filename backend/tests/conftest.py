"""Shared fixtures. Integration tests need TEST_DATABASE_URL (a disposable PostgreSQL database)."""

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import text

from app.config import Settings
from app.contracts import Principal

DB_URL = os.environ.get("TEST_DATABASE_URL", "")
PRODUCER_KEY = "producer-key-" + "p" * 32
READER_KEY = "reader-key-" + "r" * 32
FINOPS_KEY = "finops-key-" + "f" * 32
OTHER_PRODUCER_KEY = "other-producer-key-" + "o" * 26
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
TENANT = "learning-lab"


def keys_map() -> dict[str, Principal]:
    return {
        PRODUCER_KEY: Principal(tenant_id=TENANT, caller_id="meter-agent", role="producer"),
        READER_KEY: Principal(tenant_id=TENANT, caller_id="team-lead", role="reader"),
        FINOPS_KEY: Principal(tenant_id="platform-finops", caller_id="finops-1", role="finops"),
        OTHER_PRODUCER_KEY: Principal(tenant_id="other-tenant", caller_id="other-meter", role="producer"),
    }


def settings_for_tests(**overrides) -> Settings:
    values = {"database_url": DB_URL, "auth_keys": keys_map(), "fault_injection_enabled": True}
    values.update(overrides)
    return Settings(**values)


def auth(key: str) -> dict[str, str]:
    return {"X-API-Key": key}


def event(event_id: str, **overrides) -> dict:
    body = {
        "event_id": event_id,
        "agent_id": "planner",
        "task_id": "t-901",
        "feature": "chat",
        "meter": "tool_calls",
        "quantity": "2",
        "occurred_at": "2026-12-01T10:00:00Z",
    }
    body.update(overrides)
    return body


@asynccontextmanager
async def running_app(**overrides):
    from app.main import create_app

    app = create_app(settings_for_tests(**overrides))
    async with app.router.lifespan_context(app):
        async with app.state.engine.begin() as connection:
            await connection.execute(
                text(
                    "TRUNCATE usage_events_v1, attributions_v1, cost_aggregates_v1, tenant_budgets_v1, "
                    "ingest_batches_v1, audit_events_v1 RESTART IDENTITY CASCADE"
                )
            )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield app, client


requires_db = pytest.mark.skipif(not DB_URL, reason="set TEST_DATABASE_URL to run database tests")
