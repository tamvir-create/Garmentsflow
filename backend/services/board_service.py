"""Planning Board data: Gantt window, KPI cards, bottom-section overview and alerts."""
from __future__ import annotations

from datetime import date, timedelta

from backend.core import dates
from backend.core.db import Conn
from backend.core.errors import ValidationError
from backend.services import calculations as calc
from backend.services import plan_service
from backend.services.settings import WorkCalendar, get_setting, load_calendar, WEEKDAYS

MAX_WINDOW_DAYS = 100


def _window(filters: dict) -> tuple[date, date]:
    try:
        start = dates.parse_date(filters.get("date_from"))
        end = dates.parse_date(filters.get("date_to"))
    except ValueError as exc:
        raise ValidationError({"date_from": str(exc)}) from None
    if end < start:
        raise ValidationError({"date_to": "The end of the date range cannot be before its start."})
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise ValidationError({"date_to": f"The date range cannot be longer than {MAX_WINDOW_DAYS} days."})
    return start, end


# ------------------------------------------------------------------ Gantt
def board(conn: Conn, filters: dict) -> dict:
    start, end = _window(filters)
    cal = load_calendar(conn)
    plans = plan_service.list_plans(conn, filters)
    loads = plan_service.line_load_map(conn, cal, start, end)
    working = cal.working_days(start, end)
    line_filter = plan_service.opt_int(filters.get("line_id"), "line_id")
    lines_out = []
    plan_lines = {p["line_id"] for p in plans}
    for line in conn.query("SELECT id, code, name, daily_capacity, is_active FROM gf_production_lines ORDER BY sort_order, code"):
        if line_filter and line["id"] != line_filter:
            continue
        if not line["is_active"] and line["id"] not in plan_lines:
            continue
        cap = int(line["daily_capacity"])
        by_day = loads.get(line["id"], {})
        loading = {d.isoformat(): {"load": by_day.get(d, 0), "pct": calc.load_pct(by_day.get(d, 0), cap)} for d in working}
        total_load = sum(by_day.get(d, 0) for d in working)
        avg = calc.load_pct(total_load, cap * len(working)) if working else 0.0
        lines_out.append({"id": line["id"], "code": line["code"], "name": line["name"], "daily_capacity": cap,
                          "is_active": bool(line["is_active"]), "avg_load_pct": avg, "loading": loading})
    days = [{"date": d, "weekday": WEEKDAYS[d.weekday()][:3], "is_off": cal.is_off(d), "reason": cal.off_reason(d)}
            for d in dates.daterange(start, end)]
    return {"window": {"from": start, "to": end}, "today": dates.today(), "days": days, "lines": lines_out, "plans": plans}


# ------------------------------------------------------------------ KPI cards
def kpis(conn: Conn, filters: dict) -> dict:
    start, end = _window(filters)
    today = dates.today()
    ref = min(max(today, start), end)
    plans = plan_service.list_plans(conn, filters)
    where, params = plan_service.plan_where(filters, line_col="d.line_id", with_window=False)
    row = conn.one(
        "SELECT COALESCE(SUM(d.planned_qty), 0) AS planned, COALESCE(SUM(d.actual_qty), 0) AS actual "
        "FROM gf_daily_production d JOIN gf_production_plans p ON p.id = d.plan_id "
        f"WHERE d.production_date >= %s AND d.production_date <= %s AND {where}", [start, end, *params])
    planned, actual = int(row["planned"]), int(row["actual"])
    return {
        "window": {"from": start, "to": end},
        "reference_date": ref,
        "total_orders": len(plans),
        "daily_target": sum(p["daily_target"] for p in plans if p["start_date"] <= ref <= p["end_date"]),
        "planned_qty": planned,
        "actual_qty": actual,
        "gap": calc.production_gap(planned, actual),
        "achievement_pct": calc.achievement_pct(actual, planned),
    }


# ------------------------------------------------------------------ Bottom sections
def overview(conn: Conn, filters: dict) -> dict:
    start, end = _window(filters)
    today = dates.today()
    cal = load_calendar(conn)
    plans = plan_service.list_plans(conn, filters)

    status_counts = {s: 0 for s in ("Planned", "Running", "Completed", "Delayed")}
    for p in plans:
        status_counts[p["status"]] += 1
    order_total = sum(p["order_qty"] for p in plans)
    produced_total = sum(min(p["produced_qty"], p["order_qty"]) for p in plans)

    # Achievement chart: last 14 days of the window (never beyond today)
    series_end = min(today, end)
    series_start = max(start, series_end - timedelta(days=13))
    where, params = plan_service.plan_where(filters, line_col="d.line_id", with_window=False)
    rows = conn.query(
        "SELECT d.production_date AS day, SUM(d.planned_qty) AS planned, SUM(d.actual_qty) AS actual "
        "FROM gf_daily_production d JOIN gf_production_plans p ON p.id = d.plan_id "
        f"WHERE d.production_date >= %s AND d.production_date <= %s AND {where} "
        "GROUP BY d.production_date ORDER BY d.production_date", [series_start, series_end, *params])
    by_day = {dates.parse_date(r["day"]): (int(r["planned"]), int(r["actual"])) for r in rows}
    series = []
    if series_start <= series_end:
        for d in dates.daterange(series_start, series_end):
            planned, actual = by_day.get(d, (0, 0))
            series.append({"date": d, "planned": planned, "actual": actual,
                           "achievement_pct": calc.achievement_pct(actual, planned), "is_off": cal.is_off(d)})

    remaining = sorted((p for p in plans if p["status"] != "Completed"), key=lambda p: -p["remaining_qty"])[:8]
    remaining_out = [{"id": p["id"], "po_number": p["po_number"], "style_no": p["style_no"], "line_code": p["line_code"],
                      "order_qty": p["order_qty"], "produced_qty": p["produced_qty"], "remaining_qty": p["remaining_qty"],
                      "progress_pct": p["progress_pct"], "status": p["status"]} for p in remaining]
    return {"status_counts": status_counts, "order_total": order_total, "produced_total": produced_total,
            "remaining_total": sum(p["remaining_qty"] for p in plans), "series": series,
            "remaining": remaining_out, "alerts": build_alerts(conn, cal, today)}


SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


def build_alerts(conn: Conn, cal: WorkCalendar, today: date) -> list[dict]:
    """Operational alerts for the whole factory (not filtered)."""
    alerts: list[dict] = []
    horizon = int(get_setting(conn, "alert_delivery_days") or 7)
    plans = [p for p in plan_service.list_plans(conn) if p["status"] != "Completed"]
    yesterday = today - timedelta(days=1)
    entered_yesterday = {r["plan_id"] for r in conn.query(
        "SELECT plan_id FROM gf_daily_production WHERE production_date = %s", [yesterday])}
    for p in plans:
        label = f"{p['po_number']} ({p['style_no']}, {p['line_code']})"
        if p["end_date"] < today:
            alerts.append({"severity": "high", "type": "overdue", "plan_id": p["id"],
                           "message": f"Overdue: {label} should have finished on {p['end_date']} - {p['remaining_qty']:,} pcs still remaining."})
        elif p["planned_late"]:
            alerts.append({"severity": "high", "type": "late_plan", "plan_id": p["id"],
                           "message": f"Schedule risk: {label} ends on {p['end_date']}, after its delivery date {p['delivery_date']}."})
        days_left = (p["delivery_date"] - today).days
        if 0 <= days_left <= horizon:
            alerts.append({"severity": "medium", "type": "delivery", "plan_id": p["id"],
                           "message": f"Delivery in {days_left} day(s): {label} - {p['remaining_qty']:,} pcs remaining."})
        if (p["start_date"] <= yesterday <= p["end_date"] and not cal.is_off(yesterday) and p["id"] not in entered_yesterday):
            alerts.append({"severity": "low", "type": "missing_entry", "plan_id": p["id"],
                           "message": f"No production entry for yesterday ({yesterday}): {label}."})
    # line overload (e.g. after a capacity reduction)
    loads = plan_service.line_load_map(conn, cal, today, today + timedelta(days=13))
    for line in conn.query("SELECT id, code, daily_capacity FROM gf_production_lines WHERE is_active = %s", [True]):
        over = [d for d, load in loads.get(line["id"], {}).items() if load > line["daily_capacity"]]
        if over:
            alerts.append({"severity": "high", "type": "overload",
                           "message": f"Line {line['code']} is over capacity on {len(over)} day(s) in the next two weeks."})
    for d in dates.daterange(today, today + timedelta(days=7)):
        if d in cal.holidays:
            alerts.append({"severity": "info", "type": "holiday", "message": f"Holiday on {d}: {cal.holidays[d]}."})
    alerts.sort(key=lambda a: SEVERITY_ORDER[a["severity"]])
    return alerts[:15]


# ------------------------------------------------------------------ Line monitor
def lines_monitor(conn: Conn) -> list[dict]:
    """Per-line loading for the next 14 days + the orders assigned to each line."""
    today = dates.today()
    end = today + timedelta(days=13)
    cal = load_calendar(conn)
    loads = plan_service.line_load_map(conn, cal, today, end)
    working = cal.working_days(today, end)
    plans = [p for p in plan_service.list_plans(conn) if p["end_date"] >= today and p["status"] != "Completed"]
    assigned: dict[int, list[int]] = {}
    for r in conn.query("SELECT line_id, style_id FROM gf_line_styles"):
        assigned.setdefault(r["line_id"], []).append(r["style_id"])
    out = []
    for line in conn.query("SELECT id, code, name, daily_capacity, is_active, sort_order FROM gf_production_lines ORDER BY sort_order, code"):
        cap = int(line["daily_capacity"])
        by_day = loads.get(line["id"], {})
        mine = [p for p in plans if p["line_id"] == line["id"]]
        total = sum(by_day.get(d, 0) for d in working)
        out.append({**line, "is_active": bool(line["is_active"]), "today_load": by_day.get(today, 0),
                    "today_pct": calc.load_pct(by_day.get(today, 0), cap) if not cal.is_off(today) else 0.0,
                    "avg_pct_14d": calc.load_pct(total, cap * len(working)) if working else 0.0,
                    "style_ids": assigned.get(line["id"], []),
                    "plans": [{k: p[k] for k in ("id", "po_number", "style_no", "buyer_name", "order_qty", "daily_target",
                                                 "start_date", "end_date", "status", "remaining_qty")} for p in mine]})
    return out
