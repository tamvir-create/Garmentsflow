"""Small date helpers shared by services (kept in one place so tests can patch today())."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterator

_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%Y/%m/%d")


def today() -> date:
    return date.today()


def utcnow() -> datetime:
    """Naive UTC timestamp (stored in TIMESTAMP columns)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_date(value: Any) -> date:
    """Convert user/Excel input to a date or raise ValueError with a clear message."""
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError("date is required")
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 20000 <= float(value) <= 80000:  # Excel serial date number
            return (datetime(1899, 12, 30) + timedelta(days=float(value))).date()
        raise ValueError(f"'{value}' is not a valid date")
    text = str(value).strip()
    for fmt in _FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:  # e.g. '2026-03-01 00:00:00'
        return datetime.fromisoformat(text).date()
    except ValueError:
        raise ValueError(f"'{text}' is not a valid date (use YYYY-MM-DD)") from None


def daterange(start: date, end: date) -> Iterator[date]:
    """Every calendar day from start to end, inclusive."""
    for i in range((end - start).days + 1):
        yield start + timedelta(days=i)


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None
