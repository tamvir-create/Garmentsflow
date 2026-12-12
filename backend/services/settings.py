"""System settings stored in gf_settings (key/value) + the work calendar built from them."""
from __future__ import annotations

from datetime import date

from backend.core.db import Conn
from backend.core.errors import ValidationError
from backend.core.dates import daterange

DEFAULTS = {
    "company_name": "Garment Flow",
    "weekly_off_days": "4",       # 0=Mon ... 4=Fri ... 6=Sun
    "alert_delivery_days": "7",
    "session_hours": "8",
}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def get_all(conn: Conn) -> dict[str, str]:
    values = dict(DEFAULTS)
    for row in conn.query("SELECT key, value FROM gf_settings"):
        values[row["key"]] = row["value"]
    return values


def get_setting(conn: Conn, key: str) -> str:
    return get_all(conn).get(key, DEFAULTS.get(key, ""))


def validate_and_save(conn: Conn, data: dict) -> dict[str, str]:
    errors: dict[str, str] = {}
    clean: dict[str, str] = {}
    for key, raw in (data or {}).items():
        if key not in DEFAULTS:
            continue
        text = str(raw).strip()
        if key == "company_name":
            if not text or len(text) > 80:
                errors[key] = "Company name is required (maximum 80 characters)."
        elif key == "weekly_off_days":
            parts = [p for p in text.replace(" ", "").split(",") if p != ""]
            if not all(p.isdigit() and 0 <= int(p) <= 6 for p in parts) or len(set(parts)) > 3:
                errors[key] = "Weekly off days must be weekday numbers 0-6 (at most 3 days)."
            text = ",".join(sorted(set(parts)))
        elif key in ("alert_delivery_days", "session_hours"):
            limit = 60 if key == "alert_delivery_days" else 72
            if not text.isdigit() or not (1 <= int(text) <= limit):
                errors[key] = f"{key.replace('_', ' ').capitalize()} must be a whole number from 1 to {limit}."
        clean[key] = text
    if errors:
        raise ValidationError(errors)
    for key, value in clean.items():
        updated = conn.execute("UPDATE gf_settings SET value = %s WHERE key = %s", [value, key])
        if not updated:
            conn.execute("INSERT INTO gf_settings (key, value) VALUES (%s, %s)", [key, value])
    return get_all(conn)


class WorkCalendar:
    """Knows which days are off (weekly off day or listed holiday)."""

    def __init__(self, off_weekdays: set[int], holidays: dict[date, str]):
        self.off_weekdays = off_weekdays
        self.holidays = holidays

    def off_reason(self, d: date) -> str | None:
        if d in self.holidays:
            return self.holidays[d]
        if d.weekday() in self.off_weekdays:
            return "Weekly off day"
        return None

    def is_off(self, d: date) -> bool:
        return self.off_reason(d) is not None

    def working_days(self, start: date, end: date) -> list[date]:
        return [d for d in daterange(start, end) if not self.is_off(d)]


def load_calendar(conn: Conn) -> WorkCalendar:
    raw = get_setting(conn, "weekly_off_days")
    off = {int(p) for p in raw.split(",") if p.strip().isdigit()}
    holidays: dict[date, str] = {}
    from backend.core.dates import parse_date
    for row in conn.query("SELECT holiday_date, name FROM gf_holidays"):
        holidays[parse_date(row["holiday_date"])] = row["name"]
    return WorkCalendar(off, holidays)
