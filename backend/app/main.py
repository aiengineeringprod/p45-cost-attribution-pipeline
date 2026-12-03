"""FastAPI entry point: authentication, roles, tenant scope, routes and OpenAPI metadata."""

import hmac
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError

from .aggregate import budget_state
from .config import Settings
from .contracts import (
    CONTRACT_VERSION,
    MAX_BATCH_EVENTS,
    PERIOD_PATTERN,
    PLATFORM_ROLES,
    TENANT_PATTERN,
    AttributionBy,
    BatchView,
    BreakdownRow,
    BudgetIn,
    BudgetView,
    DomainError,
    ErrorResponse,
    EventView,
    PriceTableView,
    PriceVersionView,
    Principal,
    ReconciliationView,
    ScenarioRunRequest,
    ScenarioSummary,
    TenantTotal,
    UsageBatchIn,
)
from .db import create_engine_for, database_ready, initialize_schema
from .pipeline import CostPipeline
from .price import load_price_table
from .scenarios import build_events, load_scenario_metadata
from .store import CostStore
from .telemetry import configure_tracing

logger = logging.getLogger("p45")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)
APP_ROOT = Path(__file__).resolve().parent
# Allowlist for Code Explained. Nothing outside this map is readable through the API.
CODE_MODULES: dict[str, str] = {
    "pipeline": "pipeline.py",
    "ingest": "ingest.py",
    "price": "price.py",
    "attribute": "attribute.py",
    "aggregate": "aggregate.py",
    "store": "store.py",
    "contracts": "contracts.py",
    "api": "main.py",
}
OptionalIdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$"),
]
PeriodQuery = Annotated[str | None, Query(pattern=PERIOD_PATTERN, description="Period YYYY-MM (UTC). Default: current month.")]


def current_period() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


async def authenticate(request: Request, key: Annotated[str | None, Depends(api_key)]) -> Principal:
    if key:
        for configured, principal in request.app.state.settings.auth_keys.items():
            if hmac.compare_digest(key, configured):
                return principal
    raise DomainError(401, "AUTHENTICATION_REQUIRED", "Provide a valid X-API-Key")


Identity = Annotated[Principal, Depends(authenticate)]


def require_platform(principal: Principal) -> None:
    if principal.role not in PLATFORM_ROLES:
        raise DomainError(403, "ROLE_REQUIRED", "This action requires the finops role")


def require_tenant_scope(tenant_id: str, principal: Principal) -> None:
    if tenant_id != principal.tenant_id and principal.role not in PLATFORM_ROLES:
        raise DomainError(403, "TENANT_SCOPE_DENIED", "This credential cannot read another tenant")


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings or Settings.from_env()
        engine = create_engine_for(configured.database_url)
        source, versions = load_price_table(configured.price_table_path)
        app.state.settings = configured
        app.state.engine = engine
        app.state.store = CostStore(engine)
        app.state.price_source = source
        app.state.versions = versions
        app.state.pipeline = CostPipeline(configured, engine, app.state.store, versions)
        tracing = configure_tracing()
        try:
            await initialize_schema(engine)
            yield
        finally:
            await engine.dispose()
            if tracing:
                tracing.shutdown()

    app = FastAPI(
        title="P45 | Cost Attribution Pipeline",
        version="1.0.0",
        description=(
            "Ingest metered usage events (tokens, tool calls, compute seconds) idempotently, price each event "
            "against a versioned fixture price table, attribute the cost to tenant, agent, task and feature, and "
            "keep additive aggregates in PostgreSQL. Duplicate deliveries never add cost. Every request requires "
            "X-API-Key; the tenant comes from the credential, never from the request body. Prices are fixtures, "
            "not live Azure prices."
        ),
        lifespan=lifespan,
        responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 502, 503, 504)},
        openapi_tags=[
            {"name": "Ingest", "description": "Idempotent batches of usage events."},
            {"name": "Attribution", "description": "Cost breakdowns, events and reconciliation for one tenant."},
            {"name": "Budgets", "description": "Monthly tenant budgets and the spend gauge."},
            {"name": "Prices", "description": "The versioned fixture price table in force."},
            {"name": "Scenarios", "description": "Deterministic fixture scenarios for replay and regression."},
            {"name": "Operations", "description": "Health, readiness and metrics."},
            {"name": "Learning", "description": "Allowlisted source for Code Explained."},
            {"name": "Session", "description": "Identity and configuration of the caller."},
        ],
        swagger_ui_parameters={"persistAuthorization": False},
    )

    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = str(uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    def error_response(request: Request, status: int, code: str, message: str):
        return JSONResponse(
            status_code=status,
            content={
                "error": {"code": code, "message": message},
                "request_id": getattr(request.state, "request_id", str(uuid4())),
            },
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        logger.warning("request_rejected code=%s request_id=%s", exc.code, request.state.request_id)
        return error_response(request, exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo request values: they can contain personal data.
        fields = ", ".join(".".join(map(str, error["loc"])) for error in exc.errors())
        logger.warning("validation_rejected request_id=%s", request.state.request_id)
        return error_response(request, 422, "VALIDATION_FAILED", f"Invalid fields: {fields}")

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        logger.error("request_failed type=%s request_id=%s", type(exc).__name__, request.state.request_id)
        return error_response(request, 500, "INTERNAL_FAILURE", "See server logs using request_id")

    @app.get("/health/live", tags=["Operations"], summary="Process liveness")
    async def live() -> dict[str, str]:
        return {"status": "alive", "version": "1.0.0", "contract": CONTRACT_VERSION}

    @app.get("/health/ready", tags=["Operations"], summary="Database readiness")
    async def ready(request: Request) -> dict[str, str]:
        try:
            if not await database_ready(request.app.state.engine):
                raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready")
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.error("readiness_failed type=%s", type(exc).__name__)
            raise DomainError(503, "DATABASE_UNAVAILABLE", "Database is not ready") from exc
        return {"status": "ready"}

    @app.get("/api/v1/session", tags=["Session"], summary="Authenticated identity and role")
    async def session(request: Request, principal: Identity) -> dict:
        return {
            **principal.model_dump(),
            "price_version": request.app.state.versions[-1].version,
            "contract": CONTRACT_VERSION,
        }

    @app.get("/api/v1/config", tags=["Session"], summary="Limits and versions in force (no secrets)")
    async def config(request: Request, principal: Identity) -> dict:
        s = request.app.state.settings
        return {
            "contract": CONTRACT_VERSION,
            "price_versions": [v.version for v in request.app.state.versions],
            "price_source": "fixture",
            "currency": "USD",
            "batch": {"max_events": MAX_BATCH_EVENTS, "deadline_ms": {"default": 2000, "max": 10000}},
            "default_monthly_budget_usd": str(s.default_monthly_budget_usd),
            "budget_warning_ratio": 0.8,
            "stale_claim_seconds": s.stale_claim_seconds,
            "fault_injection_enabled": s.fault_injection_enabled,
        }

    @app.get(
        "/api/v1/prices",
        response_model=PriceTableView,
        tags=["Prices"],
        summary="The versioned fixture price table",
        description="Fixture prices for offline learning. These are not live Azure prices.",
    )
    async def prices(request: Request, principal: Identity):
        now = datetime.now(UTC)
        return PriceTableView(
            source=request.app.state.price_source,
            currency="USD",
            versions=[
                PriceVersionView(
                    version=v.version,
                    effective_from=v.effective_from,
                    effective_to=v.effective_to,
                    in_force_now=v.in_force(now),
                    rates=[
                        {"meter": r.meter, "model": r.model, "unit_size": r.unit_size, "unit_price_usd": r.unit_price}
                        for r in v.rates.values()
                    ],
                )
                for v in request.app.state.versions
            ],
        )

    @app.get("/metrics", tags=["Operations"], summary="Finops-only Prometheus metrics")
    async def metrics(principal: Identity) -> Response:
        require_platform(principal)
        return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    @app.get("/api/v1/code/{module}", tags=["Learning"], summary="Allowlisted source for Code Explained")
    async def code(module: str, principal: Identity) -> dict[str, str]:
        relative = CODE_MODULES.get(module)
        if relative is None:
            raise DomainError(404, "MODULE_NOT_ALLOWED", "Module is not on the learning allowlist")
        return {"module": module, "path": f"backend/app/{relative}", "source": (APP_ROOT / relative).read_text(encoding="utf-8")}

    @app.post(
        "/api/v1/usage/batches",
        response_model=BatchView,
        status_code=201,
        tags=["Ingest"],
        summary="Ingest a batch of usage events (idempotent per event and per batch key)",
        response_description="Counts for every event. 200 on replay of a completed Idempotency-Key.",
        responses={
            200: {"model": BatchView, "description": "Replayed result for a completed Idempotency-Key"},
            403: {"model": ErrorResponse, "description": "Producer role required"},
            409: {"model": ErrorResponse, "description": "Key reused for a different batch, or still in progress"},
            422: {"model": ErrorResponse, "description": "Validation failed"},
            429: {"model": ErrorResponse, "description": "Capacity exhausted"},
            502: {"model": ErrorResponse, "description": "Commit outcome unknown; retry with the same key"},
            503: {"model": ErrorResponse, "description": "Store unavailable; nothing recorded"},
            504: {"model": ErrorResponse, "description": "Deadline missed; rolled back; retry with the same key"},
        },
    )
    async def ingest_batch(
        body: UsageBatchIn,
        request: Request,
        response: Response,
        principal: Identity,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        view, created = await request.app.state.pipeline.ingest(
            principal, body, idempotency_key=idempotency_key, request_id=request.state.request_id
        )
        if not created:
            response.status_code = 200
        response.headers["Location"] = f"/api/v1/usage/batches/{view.id}"
        return view

    @app.get(
        "/api/v1/usage/batches",
        response_model=list[BatchView],
        tags=["Ingest"],
        summary="Recent completed batches for the caller's tenant",
    )
    async def list_batches(request: Request, principal: Identity, limit: Annotated[int, Query(ge=1, le=50)] = 20):
        rows = await request.app.state.store.list_batches(principal.tenant_id, limit)
        return [BatchView.model_validate({**row, "outcome": "created"}) for row in rows]

    @app.get(
        "/api/v1/events",
        response_model=list[EventView],
        tags=["Attribution"],
        summary="Recent raw events with their price version and attributed cost",
    )
    async def recent_events(request: Request, principal: Identity, limit: Annotated[int, Query(ge=1, le=100)] = 25):
        rows = await request.app.state.store.recent_events(principal.tenant_id, limit)
        return [EventView.model_validate({**row, "model": row["model"]}) for row in rows]

    @app.get(
        "/api/v1/attributions",
        response_model=list[BreakdownRow],
        tags=["Attribution"],
        summary="Cost for the caller's tenant grouped by agent, task, feature, meter, model or price version",
    )
    async def attributions(request: Request, principal: Identity, period: PeriodQuery = None, by: AttributionBy = "agent"):
        rows = await request.app.state.store.breakdown(principal.tenant_id, period or current_period(), by)
        return [BreakdownRow(**row) for row in rows]

    @app.get(
        "/api/v1/reconciliation",
        response_model=ReconciliationView,
        tags=["Attribution"],
        summary="Check that raw events, attribution rows and aggregates agree",
    )
    async def reconciliation(request: Request, principal: Identity, period: PeriodQuery = None):
        data = await request.app.state.store.reconciliation(principal.tenant_id, period or current_period())
        return ReconciliationView(**data)

    @app.get(
        "/api/v1/budgets/{tenant_id}",
        response_model=BudgetView,
        tags=["Budgets"],
        summary="Spend against the monthly budget for one tenant (the budget gauge)",
    )
    async def get_budget(
        tenant_id: Annotated[str, PathParam(pattern=TENANT_PATTERN, max_length=80)],
        request: Request,
        principal: Identity,
        period: PeriodQuery = None,
    ):
        require_tenant_scope(tenant_id, principal)
        return await _budget_view(request, tenant_id, period or current_period())

    @app.put(
        "/api/v1/budgets/{tenant_id}",
        response_model=BudgetView,
        tags=["Budgets"],
        summary="Set a tenant's monthly budget (finops role)",
    )
    async def put_budget(
        tenant_id: Annotated[str, PathParam(pattern=TENANT_PATTERN, max_length=80)],
        body: BudgetIn,
        request: Request,
        principal: Identity,
        period: PeriodQuery = None,
    ):
        require_platform(principal)
        chosen = period or current_period()
        await request.app.state.store.set_budget(tenant_id, chosen, body.budget_usd, principal.caller_id)
        return await _budget_view(request, tenant_id, chosen)

    @app.get(
        "/api/v1/tenants/totals",
        response_model=list[TenantTotal],
        tags=["Budgets"],
        summary="Per-tenant totals and budget state (finops sees all tenants; others see their own)",
    )
    async def tenant_totals(request: Request, principal: Identity, period: PeriodQuery = None):
        chosen = period or current_period()
        scope = None if principal.role in PLATFORM_ROLES else principal.tenant_id
        rows = await request.app.state.store.tenant_totals(chosen, scope)
        result = []
        for row in rows:
            view = await _budget_view(request, row["tenant_id"], chosen)
            result.append(
                TenantTotal(
                    tenant_id=row["tenant_id"],
                    period=chosen,
                    event_count=int(row["event_count"]),
                    cost_usd=Decimal(row["cost_usd"]),
                    budget_usd=view.budget_usd,
                    ratio=view.ratio,
                    state=view.state,
                )
            )
        return result

    @app.get(
        "/api/v1/scenarios",
        response_model=list[ScenarioSummary],
        tags=["Scenarios"],
        summary="Fixture scenarios with their expected outcomes",
    )
    async def list_scenarios(principal: Identity):
        return [ScenarioSummary.model_validate(item) for item in load_scenario_metadata().values()]

    @app.post(
        "/api/v1/scenarios/{name}/run",
        response_model=BatchView,
        status_code=201,
        tags=["Scenarios"],
        summary="Ingest one fixture scenario through the real pipeline",
    )
    async def run_scenario(
        name: Annotated[str, PathParam(pattern=r"^[a-z0-9-]{3,64}$")],
        request: Request,
        response: Response,
        principal: Identity,
        body: ScenarioRunRequest | None = None,
        idempotency_key: OptionalIdempotencyKey = None,
    ):
        if name not in load_scenario_metadata():
            raise DomainError(404, "SCENARIO_NOT_FOUND", "No scenario with that name")
        options = body or ScenarioRunRequest()
        batch = UsageBatchIn(events=build_events(name), deadline_ms=options.deadline_ms)
        view, created = await request.app.state.pipeline.ingest(
            principal, batch, idempotency_key=idempotency_key, request_id=request.state.request_id
        )
        if not created:
            response.status_code = 200
        return view

    async def _budget_view(request: Request, tenant_id: str, period: str) -> BudgetView:
        store: CostStore = request.app.state.store
        stored = await store.budget(tenant_id, period)
        budget, source = stored if stored else (request.app.state.settings.default_monthly_budget_usd, "default")
        spent = await store.spent(tenant_id, period)
        ratio, state = budget_state(spent, budget)
        return BudgetView(
            tenant_id=tenant_id,
            period=period,
            budget_usd=budget,
            spent_usd=spent,
            remaining_usd=max(Decimal(0), budget - spent),
            ratio=ratio,
            state=state,
            budget_source=source,
        )

    return app


app = create_app()
