"""Pure calculation helpers (no database) - easy to unit-test.

    Production Gap   = Planned Quantity - Actual Quantity
    Achievement %    = Actual Quantity / Planned Quantity x 100
"""
from __future__ import annotations

import math
from typing import Any

MAX_QTY = 100_000_000


def parse_qty(value: Any, label: str = "Quantity", allow_zero: bool = True, maximum: int = MAX_QTY) -> int:
    """Convert user/Excel input to a whole number or raise ValueError with a readable message."""
    if value is None or isinstance(value, bool):
        raise ValueError(f"{label} is required")
    if isinstance(value, str):
        text = value.strip().replace(",", "").replace(" ", "")
        if not text:
            raise ValueError(f"{label} is required")
        try:
            number = float(text)
        except ValueError:
            raise ValueError(f"{label} must be a number (got '{value.strip()}')") from None
    else:
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{label} must be a number") from None
    if math.isnan(number) or math.isinf(number):
        raise ValueError(f"{label} is required")
    if number != int(number):
        raise ValueError(f"{label} must be a whole number (got {number:g})")
    number = int(number)
    if number < 0:
        raise ValueError(f"{label} cannot be negative")
    if number == 0 and not allow_zero:
        raise ValueError(f"{label} must be greater than zero")
    if number > maximum:
        raise ValueError(f"{label} is too large (maximum {maximum:,})")
    return number


def production_gap(planned: int | None, actual: int | None) -> int:
    """Planned - Actual. Positive = behind plan, negative = ahead of plan."""
    return int(planned or 0) - int(actual or 0)


def achievement_pct(actual: int | None, planned: int | None) -> float:
    """Actual / Planned x 100, rounded to 2 decimals. Returns 0 when planned is 0 (no division by zero)."""
    planned = int(planned or 0)
    if planned <= 0:
        return 0.0
    return round(int(actual or 0) / planned * 100, 2)


def remaining_qty(order_qty: int | None, produced: int | None) -> int:
    """What is still to be produced for an order (never negative)."""
    return max(int(order_qty or 0) - int(produced or 0), 0)


def load_pct(load: int | None, capacity: int | None) -> float:
    capacity = int(capacity or 0)
    if capacity <= 0:
        return 0.0
    return round(int(load or 0) / capacity * 100, 1)
