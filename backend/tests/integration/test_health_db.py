"""Readiness reflects the database, not just the process."""

from ..conftest import requires_db, running_app


@requires_db
async def test_ready_reports_database_state():
    async with running_app() as (_, client):
        assert (await client.get("/health/ready")).json() == {"status": "ready"}
