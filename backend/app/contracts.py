"""Versioned API and domain contracts. Extra fields are rejected everywhere.

Usage events carry metering facts only (counts, quantities, labels). They never carry prompts,
completions or personal data, so the ledger stores no content.
"""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CONTRACT_VERSION = "v1"
TENANT_PATTERN = r"^[A-Za-z0-9._-]+$"
ID_PATTERN = r"^[A-Za-z0-9._:-]+$"
LABEL_PATTERN = r"^[a-z][a-z0-9._-]{0,63}$"
PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
UNASSIGNED = "unassigned"
NO_RATE_MODEL = "-"

Meter = Literal["input_tokens", "output_tokens", "tool_calls", "compute_seconds"]
TOKEN_METERS = frozenset({"input_tokens", "output_tokens"})
Role = Literal["reader", "producer", "finops"]
WRITE_ROLES = frozenset({"producer"})
PLATFORM_ROLES = frozenset({"finops"})
SimulateMode = Literal["slow_store", "unknown_commit"]
BatchStatus = Literal["in_progress", "completed"]
BudgetState = Literal["ok", "warning", "over"]
AttributionBy = Literal["agent", "task", "feature", "meter", "price_version", "model"]
MAX_BATCH_EVENTS = 200
MAX_REJECTIONS_RETURNED = 50


class DomainError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    caller_id: str = Field(min_length=1, max_length=80, pattern=TENANT_PATTERN)
    role: Role


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str


class UsageEventIn(BaseModel):
    """One metered fact. tenant_id is an optional claim that is checked against the credential, never trusted."""

    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(
        min_length=1,
        max_length=128,
        pattern=ID_PATTERN,
        description="Producer-assigned ID. (tenant, event_id) is the idempotency key.",
    )
    tenant_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        pattern=TENANT_PATTERN,
        description="Optional tenant claim. A claim that differs from the credential is rejected.",
    )
    agent_id: str = Field(pattern=LABEL_PATTERN, description="Agent that incurred the usage.")
    task_id: str | None = Field(default=None, pattern=LABEL_PATTERN, description="Task the usage served.")
    feature: str | None = Field(default=None, pattern=LABEL_PATTERN, description="Product feature the usage served.")
    meter: Meter
    model: str | None = Field(default=None, pattern=LABEL_PATTERN, description="Model SKU for token meters.")
    quantity: Decimal = Field(ge=0, le=1_000_000_000, max_digits=18, decimal_places=3)
    occurred_at: datetime

    @field_validator("occurred_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("occurred_at must include a timezone")
        return value


class UsageBatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[UsageEventIn] = Field(min_length=1, max_length=MAX_BATCH_EVENTS)
    deadline_ms: int = Field(default=2000, ge=50, le=10000)
    simulate: SimulateMode | None = Field(default=None, description="Fault injection. Requires FAULT_INJECTION_ENABLED.")


class Rejection(BaseModel):
    event_id: str
    reason: str


class BatchView(BaseModel):
    id: str
    status: BatchStatus
    outcome: Literal["created", "replayed"]
    tenant_id: str
    caller_id: str
    idempotency_key: str | None
    received: int
    accepted: int
    duplicates: int
    conflicts: int
    rejected: int
    priced: int
    unpriced: int
    cost_usd: Decimal
    price_versions: list[str]
    rejections: list[Rejection]
    request_id: str
    created_at: datetime
    completed_at: datetime | None


class BreakdownRow(BaseModel):
    key: str
    event_count: int
    quantity: Decimal
    cost_usd: Decimal


class BudgetView(BaseModel):
    tenant_id: str
    period: str
    budget_usd: Decimal
    spent_usd: Decimal
    remaining_usd: Decimal
    ratio: float
    state: BudgetState
    budget_source: Literal["stored", "default"]


class BudgetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    budget_usd: Decimal = Field(ge=0, le=1_000_000, max_digits=18, decimal_places=2)


class TenantTotal(BaseModel):
    tenant_id: str
    period: str
    event_count: int
    cost_usd: Decimal
    budget_usd: Decimal
    ratio: float
    state: BudgetState


class ReconciliationView(BaseModel):
    tenant_id: str
    period: str
    raw_events: int
    attributed_events: int
    aggregate_events: int
    raw_quantity: Decimal
    aggregate_quantity: Decimal
    attributed_cost_usd: Decimal
    aggregate_cost_usd: Decimal
    balanced: bool


class EventView(BaseModel):
    event_id: str
    batch_id: str
    agent_id: str
    task_id: str
    feature: str
    meter: str
    model: str
    quantity: Decimal
    occurred_at: datetime
    status: str
    reason: str
    price_version: str
    unit_price: Decimal
    cost_usd: Decimal


class PriceRateView(BaseModel):
    meter: str
    model: str
    unit_size: int
    unit_price_usd: Decimal


class PriceVersionView(BaseModel):
    version: str
    effective_from: datetime
    effective_to: datetime | None
    in_force_now: bool
    rates: list[PriceRateView]


class PriceTableView(BaseModel):
    source: str
    currency: str
    versions: list[PriceVersionView]


class ScenarioSummary(BaseModel):
    name: str
    title: str
    description: str
    expected_events: int
    expected_rejected: int
    expected_duplicates: int
    expected_cost_usd: Decimal


class ScenarioRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deadline_ms: int = Field(default=2000, ge=50, le=10000)
