"""Reports. Every report returns the same structure so the screen and the Excel export share it:

    {kind, title, period:{from,to,label}, columns:[{key,label,type}], rows:[...], totals:{...}}
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from backend.core import dates
from backend.core.db import Conn
from backend.core.errors import ValidationError
from backend.services import calculations as calc
from backend.services import plan_service
from backend.services.production_service import DAILY_SQL, decorate as decorate_daily

REPORT_KINDS = {
    "daily": "Daily Production Report",
    "weekly": "Weekly Production Report",
    "monthly": "Monthly Production Report",
    "line": "Line-wise Production Report",
    "style": "Style-wise Production Report",
    "planned_vs_actual": "Planned vs Actual Report",
}

C = lambda key, label, type_="text": {"key": key, "label": label, "type": type_}  # noqa: E731
QTY_COLS = [C("planned", "Planned Qty", "int"), C("actual", "Actual Qty", "int"),
            C("gap", "Gap", "int"), C("achievement_pct", "Achievement %", "pct")]


def _date_arg(value: Any, label: str, default: date) -> date:
    if value in (None, ""):
        return default
    try:
        return dates.parse_date(value)
    except ValueError as exc:
        raise ValidationError({label: str(exc)}) from None


def _period(kind: str, params: dict) -> tuple[date, date, str]:
    today = dates.today()
    if kind == "daily":
        d = _date_arg(params.get("date"), "date", today)
        return d, d, d.isoformat()
    if kind == "weekly":
        d = _date_arg(params.get("date"), "date", today)
        start = dates.monday_of(d)
        return start, start + timedelta(days=6), f"Week of {start} to {start + timedelta(days=6)}"
    if kind == "monthly":
        month = str(params.get("month") or "").strip()
        if month:
            try:
                y, m = (int(x) for x in month.split("-"))
                first = date(y, m, 1)
            except (ValueError, TypeError):
                raise ValidationError({"month": "Month must look like 2026-03."}) from None
        else:
            first = today.replace(day=1)
        last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
        return first, last, first.strftime("%B %Y")
    first = today.replace(day=1)
    start = _date_arg(params.get("date_from"), "date_from", first)
    end = _date_arg(params.get("date_to"), "date_to", today)
    if end < start:
        raise ValidationError({"date_to": "The end date cannot be before the start date."})
    return start, end, f"{start} to {end}"


def _finish(rows: list[dict]) -> dict:
    planned = sum(r.get("planned", 0) for r in rows)
    actual = sum(r.get("actual", 0) for r in rows)
    return {"label": "Total", "planned": planned, "actual": actual, "gap": calc.production_gap(planned, actual),
            "achievement_pct": calc.achievement_pct(actual, planned)}


def _grouped(conn: Conn, start: date, end: date, select: str, group: str, order: str) -> list[dict]:
    rows = conn.query(
        f"SELECT {select}, COUNT(*) AS days, SUM(d.planned_qty) AS planned, SUM(d.actual_qty) AS actual "
        "FROM gf_daily_production d JOIN gf_production_plans p ON p.id = d.plan_id "
        "JOIN gf_styles s ON s.id = p.style_id JOIN gf_buyers b ON b.id = p.buyer_id "
        "JOIN gf_production_lines l ON l.id = d.line_id "
        f"WHERE d.production_date >= %s AND d.production_date <= %s GROUP BY {group} ORDER BY {order}", [start, end])
    for r in rows:
        r["planned"], r["actual"] = int(r["planned"]), int(r["actual"])
        r["gap"] = calc.production_gap(r["planned"], r["actual"])
        r["achievement_pct"] = calc.achievement_pct(r["actual"], r["planned"])
    return rows


def run_report(conn: Conn, kind: str, params: dict) -> dict:
    if kind not in REPORT_KINDS:
        raise ValidationError({"kind": "Unknown report type."})
    start, end, label = _period(kind, params)
    period = {"from": start, "to": end, "label": label}
    if kind == "daily":
        rows = [{"line": r["line_code"], "buyer": r["buyer_name"], "style": r["style_no"], "po": r["po_number"],
                 "planned": r["planned_qty"], "actual": r["actual_qty"], "gap": r["gap_qty"],
                 "achievement_pct": r["achievement_pct"]}
                for r in (decorate_daily(x) for x in conn.query(
                    f"{DAILY_SQL} WHERE d.production_date = %s ORDER BY l.sort_order, p.po_number", [start]))]
        cols = [C("line", "Line"), C("buyer", "Buyer"), C("style", "Style"), C("po", "PO Number"), *QTY_COLS]
    elif kind in ("weekly", "monthly"):
        rows = _grouped(conn, start, end, "l.code AS line, b.name AS buyer, s.style_no AS style, p.po_number AS po",
                        "l.code, l.sort_order, b.name, s.style_no, p.po_number", "l.sort_order, l.code, p.po_number")
        cols = [C("line", "Line"), C("buyer", "Buyer"), C("style", "Style"), C("po", "PO Number"),
                C("days", "Days Recorded", "int"), *QTY_COLS]
    elif kind == "line":
        rows = _grouped(conn, start, end, "l.code AS line, l.name AS line_name, l.daily_capacity AS capacity",
                        "l.code, l.name, l.daily_capacity, l.sort_order", "l.sort_order, l.code")
        for r in rows:
            r["avg_daily"] = round(r["actual"] / r["days"]) if r["days"] else 0
        cols = [C("line", "Line"), C("line_name", "Line Name"), C("capacity", "Capacity/Day", "int"),
                C("days", "Days Recorded", "int"), C("avg_daily", "Avg Daily Output", "int"), *QTY_COLS]
    elif kind == "style":
        rows = _grouped(conn, start, end, "s.style_no AS style, s.description AS description, b.name AS buyer",
                        "s.style_no, s.description, b.name", "s.style_no")
        cols = [C("style", "Style"), C("description", "Description"), C("buyer", "Buyer"),
                C("days", "Days Recorded", "int"), *QTY_COLS]
    else:  # planned_vs_actual
        sums = {r["plan_id"]: r for r in conn.query(
            "SELECT plan_id, SUM(planned_qty) AS planned, SUM(actual_qty) AS actual FROM gf_daily_production "
            "WHERE production_date >= %s AND production_date <= %s GROUP BY plan_id", [start, end])}
        rows = []
        for p in plan_service.list_plans(conn, {"date_from": start, "date_to": end}):
            s = sums.get(p["id"], {"planned": 0, "actual": 0})
            planned, actual = int(s["planned"]), int(s["actual"])
            rows.append({"po": p["po_number"], "style": p["style_no"], "buyer": p["buyer_name"], "line": p["line_code"],
                         "order_qty": p["order_qty"], "planned": planned, "actual": actual,
                         "gap": calc.production_gap(planned, actual), "achievement_pct": calc.achievement_pct(actual, planned),
                         "produced_total": p["produced_qty"], "remaining": p["remaining_qty"], "status": p["status"]})
        cols = [C("po", "PO Number"), C("style", "Style"), C("buyer", "Buyer"), C("line", "Line"),
                C("order_qty", "Order Qty", "int"), *QTY_COLS, C("produced_total", "Total Produced", "int"),
                C("remaining", "Remaining", "int"), C("status", "Status")]
    return {"kind": kind, "title": REPORT_KINDS[kind], "period": period, "columns": cols, "rows": rows, "totals": _finish(rows)}
