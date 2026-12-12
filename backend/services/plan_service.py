"""Production plans (orders scheduled on lines): validation, capacity rules, status.

Business rules enforced here (and therefore also for Excel import and drag-and-drop):
  * style must belong to the buyer, line must be active, quantities must be > 0
  * end date >= start date, plan length <= 366 days, at least one working day
  * daily target may not exceed line capacity, and the SUM of daily targets of all
    plans on a line may not exceed its daily capacity on any working day
  * PO number + style must be unique
  * a plan cannot be moved/edited so that already-recorded production falls outside it
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

from backend.core import dates
from backend.core.db import Conn, IntegrityViolation
from backend.core.errors import Conflict, NotFound, ValidationError
from backend.services import calculations as calc
from backend.services.audit import log_action
from backend.services.settings import WorkCalendar, load_calendar

MAX_SPAN_DAYS = 366

PLAN_SQL = """
SELECT p.id, p.buyer_id, b.name AS buyer_name, p.style_id, s.style_no, s.description AS style_desc,
       p.po_number, p.order_qty, p.delivery_date, p.line_id, l.code AS line_code, l.name AS line_name,
       p.daily_target, p.start_date, p.end_date, p.notes, p.created_at, p.updated_at,
       COALESCE((SELECT SUM(d.actual_qty) FROM gf_daily_production d WHERE d.plan_id = p.id), 0) AS produced_qty
FROM gf_production_plans p
JOIN gf_buyers b ON b.id = p.buyer_id
JOIN gf_styles s ON s.id = p.style_id
JOIN gf_production_lines l ON l.id = p.line_id
"""


# ---------------------------------------------------------------- helpers
def opt_int(value: Any, label: str = "id") -> int | None:
    if value in (None, "", "null", "undefined"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationError({label: f"{label} must be a number"}) from None


def derive_status(plan: dict, today: date) -> str:
    """Completed > Delayed > Running > Planned (see README for the exact rules)."""
    if int(plan["produced_qty"]) >= int(plan["order_qty"]):
        return "Completed"
    if plan["end_date"] < today or plan["end_date"] > plan["delivery_date"]:
        return "Delayed"
    if plan["start_date"] <= today <= plan["end_date"]:
        return "Running"
    return "Planned"


def decorate(plan: dict, today: date | None = None) -> dict:
    today = today or dates.today()
    for key in ("delivery_date", "start_date", "end_date"):
        plan[key] = dates.parse_date(plan[key])
    plan["produced_qty"] = int(plan["produced_qty"])
    plan["status"] = derive_status(plan, today)
    plan["remaining_qty"] = calc.remaining_qty(plan["order_qty"], plan["produced_qty"])
    plan["progress_pct"] = calc.achievement_pct(plan["produced_qty"], plan["order_qty"])
    plan["planned_late"] = plan["end_date"] > plan["delivery_date"]
    return plan


def plan_where(filters: dict, line_col: str = "p.line_id", with_window: bool = True) -> tuple[str, list]:
    """Build the WHERE part shared by board, KPIs, overview and lists."""
    sql: list[str] = []
    params: list[Any] = []
    for key, col in (("buyer_id", "p.buyer_id"), ("style_id", "p.style_id"), ("line_id", line_col)):
        value = opt_int(filters.get(key), key)
        if value is not None:
            sql.append(f"{col} = %s")
            params.append(value)
    po = (filters.get("po") or "").strip()
    if po:
        sql.append("LOWER(p.po_number) LIKE %s")
        params.append(f"%{po.lower()}%")
    if with_window:
        if filters.get("date_from"):
            sql.append("p.end_date >= %s")
            params.append(dates.parse_date(filters["date_from"]))
        if filters.get("date_to"):
            sql.append("p.start_date <= %s")
            params.append(dates.parse_date(filters["date_to"]))
    return (" AND ".join(sql) or "1=1"), params


def list_plans(conn: Conn, filters: dict | None = None, status: str | None = None) -> list[dict]:
    where, params = plan_where(filters or {})
    rows = conn.query(f"{PLAN_SQL} WHERE {where} ORDER BY l.sort_order, l.code, p.start_date, p.id", params)
    today = dates.today()
    plans = [decorate(r, today) for r in rows]
    if status:
        plans = [p for p in plans if p["status"].lower() == status.lower()]
    return plans


def get_plan(conn: Conn, plan_id: int) -> dict:
    row = conn.one(f"{PLAN_SQL} WHERE p.id = %s", [plan_id])
    if not row:
        raise NotFound("Production plan not found.")
    return decorate(row)


# ---------------------------------------------------------------- capacity
def check_capacity(conn: Conn, cal: WorkCalendar, line_id: int, start: date, end: date, target: int,
                   exclude_id: int | None = None,
                   pending: Iterable[tuple[int, date, date, int]] = ()) -> list[dict]:
    """Return the working days on which adding this plan would exceed the line capacity."""
    line = conn.one("SELECT daily_capacity FROM gf_production_lines WHERE id = %s", [line_id])
    capacity = int(line["daily_capacity"])
    sql = "SELECT start_date, end_date, daily_target FROM gf_production_plans WHERE line_id = %s AND end_date >= %s AND start_date <= %s"
    params: list[Any] = [line_id, start, end]
    if exclude_id:
        sql += " AND id <> %s"
        params.append(exclude_id)
    others = [(dates.parse_date(r["start_date"]), dates.parse_date(r["end_date"]), int(r["daily_target"]))
              for r in conn.query(sql, params)]
    others += [(s, e, t) for (lid, s, e, t) in pending if lid == line_id]
    conflicts = []
    for day in cal.working_days(start, end):
        load = sum(t for s, e, t in others if s <= day <= e) + target
        if load > capacity:
            conflicts.append({"date": day.isoformat(), "load": load, "capacity": capacity})
    return conflicts


def conflict_error(line_code: str, conflicts: list[dict]) -> Conflict:
    first, last = conflicts[0], conflicts[-1]
    peak = max(c["load"] for c in conflicts)
    msg = (f"Line {line_code} would exceed its capacity of {first['capacity']:,} pcs/day on {len(conflicts)} working day(s) "
           f"between {first['date']} and {last['date']} (peak load {peak:,} pcs).")
    return Conflict(msg, conflicts[:15])


def _records_window_problem(conn: Conn, plan_id: int, start: date, end: date) -> str | None:
    row = conn.one("SELECT MIN(production_date) AS first_d, MAX(production_date) AS last_d "
                   "FROM gf_daily_production WHERE plan_id = %s", [plan_id])
    if not row or row["first_d"] is None:
        return None
    first, last = dates.parse_date(row["first_d"]), dates.parse_date(row["last_d"])
    if first < start or last > end:
        return (f"Production is already recorded from {first} to {last}; the schedule must still cover those dates "
                f"(it would be {start} to {end}).")
    return None


# ---------------------------------------------------------------- validation
def validate_plan_input(conn: Conn, data: dict, cal: WorkCalendar, existing: dict | None = None) -> tuple[dict, list[str]]:
    errors: dict[str, str] = {}
    warnings: list[str] = []
    clean: dict[str, Any] = {}

    po = str(data.get("po_number") or "").strip()
    if not po:
        errors["po_number"] = "PO number is required."
    elif len(po) > 60:
        errors["po_number"] = "PO number is too long (maximum 60 characters)."
    clean["po_number"] = po

    for key, label, parser in (("order_qty", "Order quantity", True), ("daily_target", "Daily production target", True)):
        try:
            clean[key] = calc.parse_qty(data.get(key), label, allow_zero=False)
        except ValueError as exc:
            errors[key] = str(exc)

    for key, label in (("delivery_date", "Delivery date"), ("start_date", "Planned start date"), ("end_date", "Planned end date")):
        try:
            clean[key] = dates.parse_date(data.get(key))
        except ValueError as exc:
            errors[key] = f"{label}: {exc}"

    buyer = style = line = None
    try:
        buyer_id = opt_int(data.get("buyer_id"), "buyer_id")
        buyer = conn.one("SELECT id, name, is_active FROM gf_buyers WHERE id = %s", [buyer_id]) if buyer_id else None
    except ValidationError:
        pass
    if not buyer:
        errors["buyer_id"] = "Select a valid buyer."
    elif not buyer["is_active"] and not (existing and existing["buyer_id"] == buyer["id"]):
        errors["buyer_id"] = f"Buyer '{buyer['name']}' is inactive."
    try:
        style_id = opt_int(data.get("style_id"), "style_id")
        style = conn.one("SELECT id, style_no, buyer_id, is_active FROM gf_styles WHERE id = %s", [style_id]) if style_id else None
    except ValidationError:
        pass
    if not style:
        errors["style_id"] = "Select a valid style."
    elif buyer and style["buyer_id"] != buyer["id"]:
        errors["style_id"] = f"Style {style['style_no']} does not belong to buyer {buyer['name']}."
    elif not style["is_active"] and not (existing and existing["style_id"] == style["id"]):
        errors["style_id"] = f"Style {style['style_no']} is inactive."
    try:
        line_id = opt_int(data.get("line_id"), "line_id")
        line = conn.one("SELECT id, code, daily_capacity, is_active FROM gf_production_lines WHERE id = %s", [line_id]) if line_id else None
    except ValidationError:
        pass
    if not line:
        errors["line_id"] = "Select a valid production line."
    elif not line["is_active"] and not (existing and existing["line_id"] == line["id"]):
        errors["line_id"] = f"Line {line['code']} is inactive and cannot receive orders."

    if "start_date" in clean and "end_date" in clean:
        if clean["end_date"] < clean["start_date"]:
            errors["end_date"] = "End date cannot be before the start date."
        elif (clean["end_date"] - clean["start_date"]).days + 1 > MAX_SPAN_DAYS:
            errors["end_date"] = f"A plan cannot be longer than {MAX_SPAN_DAYS} days."
        elif not cal.working_days(clean["start_date"], clean["end_date"]):
            errors["end_date"] = "The selected dates contain no working days (weekly off days / holidays only)."
    if line and "daily_target" in clean and clean["daily_target"] > line["daily_capacity"]:
        errors["daily_target"] = (f"Daily target ({clean['daily_target']:,}) is higher than the capacity of line "
                                  f"{line['code']} ({line['daily_capacity']:,} pcs/day).")

    # duplicate PO + style
    if po and style and "_" not in errors and "style_id" not in errors:
        sql, params = "SELECT id FROM gf_production_plans WHERE LOWER(po_number) = %s AND style_id = %s", [po.lower(), style["id"]]
        if existing:
            sql += " AND id <> %s"
            params.append(existing["id"])
        if conn.one(sql, params):
            errors["po_number"] = f"PO {po} already exists for style {style['style_no']}."

    if errors:
        raise ValidationError(errors)

    clean.update(buyer_id=buyer["id"], style_id=style["id"], line_id=line["id"])
    notes = str(data.get("notes") or "").strip()
    if len(notes) > 300:
        raise ValidationError({"notes": "Notes are too long (maximum 300 characters)."})
    clean["notes"] = notes or None

    # warnings (allowed, but shown to the planner)
    if clean["end_date"] > clean["delivery_date"]:
        warnings.append(f"Planned end ({clean['end_date']}) is after the delivery date ({clean['delivery_date']}); the order will show as Delayed.")
    wd = len(cal.working_days(clean["start_date"], clean["end_date"]))
    if clean["daily_target"] * wd < clean["order_qty"]:
        warnings.append(f"Daily target x working days = {clean['daily_target'] * wd:,} pcs, which is less than the order quantity ({clean['order_qty']:,}).")
    assigned = conn.scalar("SELECT COUNT(*) FROM gf_line_styles WHERE line_id = %s", [line["id"]], 0)
    if assigned and not conn.one("SELECT 1 AS x FROM gf_line_styles WHERE line_id = %s AND style_id = %s", [line["id"], style["id"]]):
        warnings.append(f"Style {style['style_no']} is not in the list of styles assigned to line {line['code']}.")
    return clean, warnings


# ---------------------------------------------------------------- commands
def create_plan(conn: Conn, data: dict, user: dict | None, cal: WorkCalendar | None = None,
                pending: Iterable[tuple[int, date, date, int]] = ()) -> tuple[dict, list[str]]:
    cal = cal or load_calendar(conn)
    clean, warnings = validate_plan_input(conn, data, cal)
    conflicts = check_capacity(conn, cal, clean["line_id"], clean["start_date"], clean["end_date"], clean["daily_target"], pending=pending)
    if conflicts:
        code = conn.scalar("SELECT code FROM gf_production_lines WHERE id = %s", [clean["line_id"]])
        raise conflict_error(code, conflicts)
    now = dates.utcnow()
    try:
        plan_id = conn.insert("gf_production_plans", {**clean, "created_by": user["id"] if user else None,
                                                      "created_at": now, "updated_at": now})
    except IntegrityViolation:
        raise Conflict("This PO / style combination already exists.") from None
    log_action(conn, user, "create", "plan", plan_id, f"PO {clean['po_number']}")
    return get_plan(conn, plan_id), warnings


def update_plan(conn: Conn, plan_id: int, data: dict, user: dict | None) -> tuple[dict, list[str]]:
    existing = get_plan(conn, plan_id)
    cal = load_calendar(conn)
    clean, warnings = validate_plan_input(conn, data, cal, existing)
    if clean["order_qty"] < existing["produced_qty"]:
        raise ValidationError({"order_qty": f"Order quantity cannot be lower than the quantity already produced ({existing['produced_qty']:,})."})
    problem = _records_window_problem(conn, plan_id, clean["start_date"], clean["end_date"])
    if problem:
        raise ValidationError({"start_date": problem})
    conflicts = check_capacity(conn, cal, clean["line_id"], clean["start_date"], clean["end_date"], clean["daily_target"], exclude_id=plan_id)
    if conflicts:
        code = conn.scalar("SELECT code FROM gf_production_lines WHERE id = %s", [clean["line_id"]])
        raise conflict_error(code, conflicts)
    conn.update("gf_production_plans", plan_id, {**clean, "updated_at": dates.utcnow()})
    log_action(conn, user, "update", "plan", plan_id, f"PO {clean['po_number']}")
    return get_plan(conn, plan_id), warnings


def move_plan(conn: Conn, plan_id: int, line_id: Any, start_date: Any, user: dict | None) -> tuple[dict, list[str]]:
    """Drag-and-drop: change line and/or start date; the duration stays the same."""
    plan = get_plan(conn, plan_id)
    if plan["status"] == "Completed":
        raise Conflict("Completed orders cannot be rescheduled.")
    try:
        new_start = dates.parse_date(start_date)
    except ValueError as exc:
        raise ValidationError({"start_date": str(exc)}) from None
    new_line_id = opt_int(line_id, "line_id")
    line = conn.one("SELECT id, code, daily_capacity, is_active FROM gf_production_lines WHERE id = %s", [new_line_id]) if new_line_id else None
    if not line:
        raise ValidationError({"line_id": "Select a valid production line."})
    if not line["is_active"]:
        raise Conflict(f"Line {line['code']} is inactive and cannot receive orders.")
    new_end = new_start + (plan["end_date"] - plan["start_date"])
    if line["id"] == plan["line_id"] and new_start == plan["start_date"]:
        return plan, []
    cal = load_calendar(conn)
    if not cal.working_days(new_start, new_end):
        raise Conflict("The new dates contain no working days.")
    if plan["daily_target"] > line["daily_capacity"]:
        raise Conflict(f"The daily target ({plan['daily_target']:,}) is higher than the capacity of line {line['code']} ({line['daily_capacity']:,} pcs/day).")
    problem = _records_window_problem(conn, plan_id, new_start, new_end)
    if problem:
        raise Conflict(problem)
    conflicts = check_capacity(conn, cal, line["id"], new_start, new_end, plan["daily_target"], exclude_id=plan_id)
    if conflicts:
        raise conflict_error(line["code"], conflicts)
    conn.update("gf_production_plans", plan_id, {"line_id": line["id"], "start_date": new_start, "end_date": new_end,
                                                 "updated_at": dates.utcnow()})
    log_action(conn, user, "move", "plan", plan_id, f"PO {plan['po_number']} -> {line['code']} {new_start}")
    warnings = []
    if new_end > plan["delivery_date"]:
        warnings.append(f"New end date {new_end} is after the delivery date {plan['delivery_date']}; the order is now Delayed.")
    assigned = conn.scalar("SELECT COUNT(*) FROM gf_line_styles WHERE line_id = %s", [line["id"]], 0)
    if assigned and not conn.one("SELECT 1 AS x FROM gf_line_styles WHERE line_id = %s AND style_id = %s", [line["id"], plan["style_id"]]):
        warnings.append(f"Style {plan['style_no']} is not in the list of styles assigned to line {line['code']}.")
    return get_plan(conn, plan_id), warnings


def delete_plan(conn: Conn, plan_id: int, user: dict | None) -> None:
    plan = get_plan(conn, plan_id)
    records = conn.scalar("SELECT COUNT(*) FROM gf_daily_production WHERE plan_id = %s", [plan_id], 0)
    if records:
        raise Conflict(f"PO {plan['po_number']} has {records} daily production record(s). Delete those records first.")
    conn.delete("gf_production_plans", plan_id)
    log_action(conn, user, "delete", "plan", plan_id, f"PO {plan['po_number']}")


# ---------------------------------------------------------------- line loading
def line_load_map(conn: Conn, cal: WorkCalendar, start: date, end: date) -> dict[int, dict[date, int]]:
    """{line_id: {date: total daily target}} for working days in the window (all plans, unfiltered)."""
    rows = conn.query("SELECT line_id, start_date, end_date, daily_target FROM gf_production_plans "
                      "WHERE end_date >= %s AND start_date <= %s", [start, end])
    working = cal.working_days(start, end)
    result: dict[int, dict[date, int]] = {}
    for r in rows:
        s, e, t = dates.parse_date(r["start_date"]), dates.parse_date(r["end_date"]), int(r["daily_target"])
        bucket = result.setdefault(r["line_id"], {})
        for day in working:
            if s <= day <= e:
                bucket[day] = bucket.get(day, 0) + t
    return result
