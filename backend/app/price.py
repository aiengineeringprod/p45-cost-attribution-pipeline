"""Stage 2: price. Selects the price version in force at the event time and prices one metered quantity.

Prices come from a versioned fixture table. Windows are half-open: [effective_from, effective_to).
An event is priced with the version in force when it occurred, not when it was ingested, so a
late-arriving event never changes the price of an earlier period.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from pathlib import Path

from .contracts import NO_RATE_MODEL

COST_QUANTUM = Decimal("0.00000001")
METERS = frozenset({"input_tokens", "output_tokens", "tool_calls", "compute_seconds"})
NO_VERSION = "none"


@dataclass(frozen=True)
class Rate:
    meter: str
    model: str
    unit_size: int
    unit_price: Decimal


@dataclass(frozen=True)
class PriceVersion:
    version: str
    effective_from: datetime
    effective_to: datetime | None
    rates: dict[tuple[str, str], Rate]

    def in_force(self, at: datetime) -> bool:
        return self.effective_from <= at and (self.effective_to is None or at < self.effective_to)


@dataclass(frozen=True)
class PricedLine:
    status: str  # "priced" or "unpriced"
    reason: str  # "ok", "no_price_version" or "no_rate"
    price_version: str
    unit_price: Decimal
    cost_usd: Decimal


def parse_price_table(data: dict) -> tuple[str, list[PriceVersion]]:
    """Validate and parse the fixture. Any inconsistency raises ValueError at startup, never at pricing time."""
    raw_versions = data.get("versions")
    if not isinstance(raw_versions, list) or not raw_versions:
        raise ValueError("price table must contain at least one version")
    versions: list[PriceVersion] = []
    names: set[str] = set()
    for raw in raw_versions:
        name = str(raw["version"])
        if name in names:
            raise ValueError(f"duplicate price version {name}")
        names.add(name)
        start = datetime.fromisoformat(raw["effective_from"])
        end = datetime.fromisoformat(raw["effective_to"]) if raw.get("effective_to") else None
        if end is not None and end <= start:
            raise ValueError(f"price version {name} has an empty window")
        rates: dict[tuple[str, str], Rate] = {}
        for item in raw["rates"]:
            meter, model = item["meter"], item.get("model") or NO_RATE_MODEL
            if meter not in METERS:
                raise ValueError(f"unknown meter {meter}")
            try:
                price = Decimal(str(item["unit_price_usd"]))
            except InvalidOperation as exc:
                raise ValueError("unit price must be a decimal") from exc
            unit_size = int(item["unit_size"])
            if price < 0 or unit_size <= 0:
                raise ValueError(f"invalid rate for {meter}/{model}")
            if (meter, model) in rates:
                raise ValueError(f"duplicate rate {meter}/{model} in {name}")
            rates[(meter, model)] = Rate(meter, model, unit_size, price)
        versions.append(PriceVersion(name, start, end, rates))
    versions.sort(key=lambda version: version.effective_from)
    for earlier, later in zip(versions, versions[1:], strict=False):
        if earlier.effective_to is None or earlier.effective_to > later.effective_from:
            raise ValueError(f"price windows overlap: {earlier.version} and {later.version}")
    return str(data.get("source", "")), versions


def load_price_table(path: str | Path) -> tuple[str, list[PriceVersion]]:
    return parse_price_table(json.loads(Path(path).read_text(encoding="utf-8")))


def select_version(versions: list[PriceVersion], at: datetime) -> PriceVersion | None:
    """The single version whose half-open window contains the event time, or None when no window covers it."""
    for version in versions:
        if version.in_force(at):
            return version
    return None


def cost_of(quantity: Decimal, rate: Rate) -> Decimal:
    return (quantity * rate.unit_price / Decimal(rate.unit_size)).quantize(COST_QUANTUM, rounding=ROUND_HALF_EVEN)


def price_event(
    versions: list[PriceVersion], occurred_at: datetime, meter: str, model: str | None, quantity: Decimal
) -> PricedLine:
    version = select_version(versions, occurred_at)
    if version is None:
        return PricedLine("unpriced", "no_price_version", NO_VERSION, Decimal(0), Decimal(0))
    rate = version.rates.get((meter, model or NO_RATE_MODEL))
    if rate is None:
        return PricedLine("unpriced", "no_rate", version.version, Decimal(0), Decimal(0))
    return PricedLine("priced", "ok", version.version, rate.unit_price, cost_of(quantity, rate))
