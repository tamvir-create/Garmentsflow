"""Daily production entry (planned vs actual per PO per day)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from backend.core import dates
from backend.core.db import Conn, IntegrityViolation
from backend.core.errors import Conflict, NotFound, ValidationError
from backend.services import calculations as calc
from backend.services import plan_service
from backend.services.audit import log_action
from backend.services.settings import load_calendar

DAILY_SQL = """
SELECT d.id, d.production_date, d.plan_id, d.line_id, l.code AS line_code, d.planned_qty, d.actual_qty, d.remarks,
       p.po_number, p.style_id, s.style_no, p.buyer_id, b.name AS buyer_name, p.order_qty,
       (SELECT COALESCE(SUM(x.actual_qty), 0) FROM gf_daily_production x
         WHERE x.plan_id = d.plan_id AND x.production_date <= d.production_date) AS cum_actual
FROM gf_daily_production d
JOIN gf_production_plans p ON p.id = d.plan_id
JOIN gf_styles s ON s.id = p.style_id
JOIN gf_buyers b ON b.id = p.buyer_id
JOIN gf_production_lines l ON l.id = d.line_id
"""


def decorate(row: dict) -> dict:
    row["production_date"] = dates.parse_date(row["production_date"])
    row["gap_qty"] = calc.production_gap(row["planned_qty"], row["actual_qty"])
    row["achievement_pct"] = calc.achievement_pct(row["actual_qty"], row["planned_qty"])
    row["cum_actual"] = int(row["cum_actual"])
    row["remaining_qty"] = calc.remaining_qty(row["order_qty"], row["cum_actual"])
    return row


def list_daily(conn: Conn, filters: dict) -> list[dict]:
    today = dates.today()
    try:
        end = dates.parse_date(filters.get("date_to")) if filters.get("date_to") else today
        start = dates.parse_date(filters.get("date_from")) if filters.get("date_from") else end - timedelta(days=6)
    except ValueError as exc:
        raise ValidationError({"date_from": str(exc)}) from None
    where, params = plan_service.plan_where(filters, line_col="d.line_id", with_window=False)
    pid = plan_service.opt_int(filters.get("plan_id"), "plan_id")
    extra = ""
    if pid:
        extra, params = " AND d.plan_id = %s", [*params, pid]
    rows = conn.query(f"{DAILY_SQL} WHERE d.production_date >= %s AND d.production_date <= %s AND {where}{extra} "
                      "ORDER BY d.production_date DESC, l.sort_order, p.po_number LIMIT 1000", [start, end, *params])
    return [decorate(r) for r in rows]


def get_daily(conn: Conn, record_id: int) -> dict:
    row = conn.one(f"{DAILY_SQL} WHERE d.id = %s", [record_id])
    if not row:
        raise NotFound("Production record not found.")
    return decorate(row)


def entry_plans(conn: Conn, day: Any) -> list[dict]:
    """Orders that can receive a production entry on this day (started and not completed)."""
    try:
        d = dates.parse_date(day) if day else dates.today()
    except ValueError as exc:
        raise ValidationError({"date": str(exc)}) from None
    entered = {r["plan_id"] for r in conn.query("SELECT plan_id FROM gf_daily_production WHERE production_date = %s", [d])}
    out = []
    for p in plan_service.list_plans(conn):
        if p["status"] == "Completed" or p["start_date"] > d:
            continue
        out.append({k: p[k] for k in ("id", "po_number", "style_no", "buyer_name", "line_id", "line_code", "order_qty",
                                      "daily_target", "produced_qty", "remaining_qty", "start_date", "end_date", "status")}
                   | {"entered": p["id"] in entered})
    return out


def _validate(conn: Conn, data: dict, existing: dict | None) -> tuple[dict, dict, list[str]]:
    errors: dict[str, str] = {}
    warnings: list[str] = []
    plan = None
    try:
        pid = plan_service.opt_int(data.get("plan_id") if not existing else existing["plan_id"], "plan_id")
        plan = plan_service.get_plan(conn, pid) if pid else None
    except (ValidationError, NotFound):
        plan = None
    if not plan:
        errors["plan_id"] = "Select a valid PO / style."
    day = None
    if existing:
        day = existing["production_date"]
    else:
        try:
            day = dates.parse_date(data.get("production_date"))
            if day > dates.today():
                errors["production_date"] = "Production cannot be recorded for a future date."
        except ValueError as exc:
            errors["production_date"] = f"Production date: {exc}"
    actual = planned = None
    try:
        actual = calc.parse_qty(data.get("actual_qty"), "Actual quantity")
    except ValueError as exc:
        errors["actual_qty"] = str(exc)
    raw_planned = data.get("planned_qty")
    if raw_planned in (None, "") and plan:
        planned = plan["daily_target"]
    else:
        try:
            planned = calc.parse_qty(raw_planned, "Planned quantity")
        except ValueError as exc:
            errors["planned_qty"] = str(exc)
    remarks = str(data.get("remarks") or "").strip()
    if len(remarks) > 300:
        errors["remarks"] = "Remarks are too long (maximum 300 characters)."
    if plan and day and "production_date" not in errors and not existing:
        if conn.one("SELECT id FROM gf_daily_production WHERE plan_id = %s AND production_date = %s", [plan["id"], day]):
            errors["production_date"] = f"A record for PO {plan['po_number']} on {day} already exists - edit that record instead."
    if errors:
        raise ValidationError(errors)
    cal = load_calendar(conn)
    if day < plan["start_date"] or day > plan["end_date"]:
        warnings.append(f"{day} is outside the planned schedule ({plan['start_date']} to {plan['end_date']}).")
    if cal.is_off(day):
        warnings.append(f"{day} is a day off ({cal.off_reason(day)}).")
    others = plan["produced_qty"] - (existing["actual_qty"] if existing else 0)
    if others + actual > plan["order_qty"]:
        warnings.append(f"Total production ({others + actual:,}) now exceeds the order quantity ({plan['order_qty']:,}).")
    return plan, {"production_date": day, "planned_qty": planned, "actual_qty": actual, "remarks": remarks or None}, warnings


def create_daily(conn: Conn, data: dict, user: dict | None) -> tuple[dict, list[str]]:
    plan, clean, warnings = _validate(conn, data, None)
    now = dates.utcnow()
    try:
        rid = conn.insert("gf_daily_production", {**clean, "plan_id": plan["id"], "line_id": plan["line_id"],
                                                  "created_by": user["id"] if user else None, "created_at": now, "updated_at": now})
    except IntegrityViolation:
        raise Conflict("A record for this PO and date already exists.") from None
    log_action(conn, user, "create", "daily", rid, f"PO {plan['po_number']} {clean['production_date']} actual {clean['actual_qty']}")
    return get_daily(conn, rid), warnings


def update_daily(conn: Conn, record_id: int, data: dict, user: dict | None) -> tuple[dict, list[str]]:
    existing = get_daily(conn, record_id)
    _plan, clean, warnings = _validate(conn, data, existing)
    clean.pop("production_date")
    conn.update("gf_daily_production", record_id, {**clean, "updated_at": dates.utcnow()})
    log_action(conn, user, "update", "daily", record_id, f"PO {existing['po_number']} {existing['production_date']}")
    return get_daily(conn, record_id), warnings


def delete_daily(conn: Conn, record_id: int, user: dict | None) -> None:
    existing = get_daily(conn, record_id)
    conn.delete("gf_daily_production", record_id)
    log_action(conn, user, "delete", "daily", record_id, f"PO {existing['po_number']} {existing['production_date']}")
