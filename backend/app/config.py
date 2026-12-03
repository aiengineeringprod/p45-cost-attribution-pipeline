"""Process configuration. Secrets come from the environment, never from source."""

import json
import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from .contracts import Principal


def _fixtures_dir() -> Path:
    """Repo layout: project/fixtures. Container layout: /app/fixtures. Both are checked."""
    here = Path(__file__).resolve()
    for candidate in (here.parents[1] / "fixtures", here.parents[2] / "fixtures"):
        if candidate.is_dir():
            return candidate
    return here.parents[2] / "fixtures"


FIXTURES_DIR = _fixtures_dir()
DEFAULT_PRICE_TABLE = FIXTURES_DIR / "price_table.json"


@dataclass(frozen=True)
class Settings:
    """Process configuration. Secrets come from the environment, never from source."""

    database_url: str
    auth_keys: dict[str, Principal]
    price_table_path: str = str(DEFAULT_PRICE_TABLE)
    default_monthly_budget_usd: Decimal = Decimal("0.25")
    tenant_budget_overrides: dict[str, Decimal] = field(default_factory=dict)
    max_concurrent_ingests: int = 8
    stale_claim_seconds: int = 5
    fault_injection_enabled: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            price_table_path=os.getenv("PRICE_TABLE_PATH", str(DEFAULT_PRICE_TABLE)),
            default_monthly_budget_usd=Decimal(os.getenv("DEFAULT_MONTHLY_BUDGET_USD", "0.25")),
            fault_injection_enabled=os.getenv("FAULT_INJECTION_ENABLED", "false").lower() == "true",
        )
