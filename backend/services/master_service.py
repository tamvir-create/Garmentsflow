"""Master data: buyers, styles, production lines, holidays (generic, spec-driven CRUD)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from backend.core import dates
from backend.core.db import Conn, IntegrityViolation
from backend.core.errors import Conflict, NotFound, ValidationError
from backend.services import plan_service
from backend.services.audit import log_action
from backend.services.settings import load_calendar


@dataclass
class F:
    name: str
    label: str
    kind: str = "str"           # str | email | int | bool | date | ref
    required: bool = True
    max_len: int | None = None
    min_value: int | None = None
    ref_table: str | None = None


@dataclass
class Master:
    table: str
    label: str
    fields: list[F]
    select: str
    unique: list[str] = field(default_factory=list)
    in_use_hint: str = ""


MASTERS: dict[str, Master] = {
    "buyers": Master(
        "gf_buyers", "Buyer",
        [F("name", "Buyer name", max_len=120), F("country", "Country", required=False, max_len=80),
         F("contact_email", "Contact email", "email", False, 150), F("is_active", "Active", "bool", False)],
        "SELECT b.id, b.name, b.country, b.contact_email, b.is_active, "
        "(SELECT COUNT(*) FROM gf_styles s WHERE s.buyer_id = b.id) AS style_count FROM gf_buyers b ORDER BY b.name",
        ["name"], "It is used by styles or orders. Deactivate it instead."),
    "styles": Master(
        "gf_styles", "Style",
        [F("style_no", "Style number", max_len=60), F("description", "Description", required=False, max_len=200),
         F("buyer_id", "Buyer", "ref", ref_table="gf_buyers"), F("is_active", "Active", "bool", False)],
        "SELECT s.id, s.style_no, s.description, s.buyer_id, b.name AS buyer_name, s.is_active, "
        "(SELECT COUNT(*) FROM gf_production_plans p WHERE p.style_id = s.id) AS plan_count "
        "FROM gf_styles s JOIN gf_buyers b ON b.id = s.buyer_id ORDER BY s.style_no",
        ["style_no"], "It is used by production orders. Deactivate it instead."),
    "lines": Master(
        "gf_production_lines", "Production line",
        [F("code", "Line code", max_len=20), F("name", "Line name", max_len=100),
         F("daily_capacity", "Daily capacity (pcs)", "int", min_value=1), F("is_active", "Active", "bool", False),
         F("sort_order", "Display order", "int", False, min_value=0)],
        "SELECT l.id, l.code, l.name, l.daily_capacity, l.is_active, l.sort_order, "
        "(SELECT COUNT(*) FROM gf_production_plans p WHERE p.line_id = l.id) AS plan_count "
        "FROM gf_production_lines l ORDER BY l.sort_order, l.code",
        ["code"], "It has orders or production records. Deactivate it instead."),
    "holidays": Master(
        "gf_holidays", "Holiday",
        [F("holiday_date", "Date", "date"), F("name", "Holiday name", max_len=100)],
        "SELECT id, holiday_date, name FROM gf_holidays ORDER BY holiday_date", ["holiday_date"]),
}


def spec(kind: str) -> Master:
    if kind not in MASTERS:
        raise NotFound("Unknown master data type.")
    return MASTERS[kind]


def list_rows(conn: Conn, kind: str) -> list[dict]:
    rows = conn.query(spec(kind).select)
    for r in rows:
        if "is_active" in r:
            r["is_active"] = bool(r["is_active"])
    return rows


def get_row(conn: Conn, kind: str, row_id: int) -> dict:
    for r in list_rows(conn, kind):
        if r["id"] == row_id:
            return r
    raise NotFound(f"{spec(kind).label} not found.")


def _clean(conn: Conn, m: Master, data: dict, row_id: int | None) -> dict:
    errors: dict[str, str] = {}
    out: dict[str, Any] = {}
    for f in m.fields:
        raw = data.get(f.name)
        empty = raw is None or (isinstance(raw, str) and not raw.strip())
        if f.kind == "bool":
            out[f.name] = bool(raw) if raw is not None else True
            continue
        if empty:
            if f.required:
                errors[f.name] = f"{f.label} is required."
            else:
                out[f.name] = 0 if f.kind == "int" else None
            continue
        try:
            if f.kind in ("str", "email"):
                text = str(raw).strip()
                if f.max_len and len(text) > f.max_len:
                    raise ValueError(f"{f.label} is too long (maximum {f.max_len} characters).")
                if f.kind == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text):
                    raise ValueError("Enter a valid email address.")
                out[f.name] = text
            elif f.kind == "int":
                num = int(float(str(raw).replace(",", "")))
                if f.min_value is not None and num < f.min_value:
                    raise ValueError(f"{f.label} must be at least {f.min_value}.")
                if num > 10_000_000:
                    raise ValueError(f"{f.label} is too large.")
                out[f.name] = num
            elif f.kind == "date":
                out[f.name] = dates.parse_date(raw)
            elif f.kind == "ref":
                ref_id = int(raw)
                if not conn.one(f"SELECT id FROM {f.ref_table} WHERE id = %s", [ref_id]):
                    raise ValueError(f"Select a valid {f.label.lower()}.")
                out[f.name] = ref_id
        except (ValueError, TypeError) as exc:
            errors[f.name] = str(exc) if str(exc) and "invalid literal" not in str(exc) else f"{f.label} is not valid."
    for col in m.unique:
        if col in out and out[col] not in (None, ""):
            if isinstance(out[col], str):
                sql, params = f"SELECT id FROM {m.table} WHERE LOWER({col}) = %s", [out[col].lower()]
            else:
                sql, params = f"SELECT id FROM {m.table} WHERE {col} = %s", [out[col]]
            if row_id:
                sql += " AND id <> %s"
                params.append(row_id)
            if conn.one(sql, params):
                label = next(f.label for f in m.fields if f.name == col)
                errors[col] = f"{label} '{out[col]}' already exists."
    if errors:
        raise ValidationError(errors)
    return out


def _check_capacity_not_below_load(conn: Conn, line_id: int, new_capacity: int) -> None:
    """A line's capacity cannot be reduced below the load already planned on it."""
    today = dates.today()
    last = conn.scalar("SELECT MAX(end_date) FROM gf_production_plans WHERE line_id = %s", [line_id])
    if last is None:
        return
    last = dates.parse_date(last)
    if last < today:
        return
    load_map = plan_service.line_load_map(conn, load_calendar(conn), today, last).get(line_id, {})
    if load_map:
        day, peak = max(load_map.items(), key=lambda kv: kv[1])
        if peak > new_capacity:
            raise ValidationError({"daily_capacity": f"Capacity {new_capacity:,} is below the load already planned on this line "
                                                      f"({peak:,} pcs on {day}). Re-schedule orders first."})


def create(conn: Conn, kind: str, data: dict, user: dict) -> dict:
    m = spec(kind)
    clean = _clean(conn, m, data, None)
    try:
        row_id = conn.insert(m.table, clean)
    except IntegrityViolation:
        raise Conflict(f"This {m.label.lower()} already exists.") from None
    log_action(conn, user, "create", kind, row_id, str(next(iter(clean.values()))))
    return get_row(conn, kind, row_id)


def update(conn: Conn, kind: str, row_id: int, data: dict, user: dict) -> dict:
    m = spec(kind)
    get_row(conn, kind, row_id)
    clean = _clean(conn, m, data, row_id)
    if kind == "lines":
        _check_capacity_not_below_load(conn, row_id, clean["daily_capacity"])
    try:
        conn.update(m.table, row_id, clean)
    except IntegrityViolation:
        raise Conflict(f"This {m.label.lower()} already exists.") from None
    log_action(conn, user, "update", kind, row_id, str(next(iter(clean.values()))))
    return get_row(conn, kind, row_id)


def delete(conn: Conn, kind: str, row_id: int, user: dict) -> None:
    m = spec(kind)
    get_row(conn, kind, row_id)
    try:
        conn.delete(m.table, row_id)
    except IntegrityViolation:
        raise Conflict(f"This {m.label.lower()} cannot be deleted. {m.in_use_hint}".strip()) from None
    log_action(conn, user, "delete", kind, row_id)


def set_line_styles(conn: Conn, line_id: int, style_ids: list, user: dict) -> list[int]:
    """Replace the list of styles that a line is assigned to run."""
    get_row(conn, "lines", line_id)
    try:
        ids = sorted({int(x) for x in (style_ids or [])})
    except (TypeError, ValueError):
        raise ValidationError({"style_ids": "Style ids must be numbers."}) from None
    for sid in ids:
        if not conn.one("SELECT id FROM gf_styles WHERE id = %s", [sid]):
            raise ValidationError({"style_ids": f"Style #{sid} does not exist."})
    conn.execute("DELETE FROM gf_line_styles WHERE line_id = %s", [line_id])
    for sid in ids:
        conn.execute("INSERT INTO gf_line_styles (line_id, style_id) VALUES (%s, %s)", [line_id, sid])
    log_action(conn, user, "assign_styles", "lines", line_id, f"{len(ids)} style(s)")
    return ids
