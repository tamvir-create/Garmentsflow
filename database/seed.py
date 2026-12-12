"""Demo/seed data (JSON files in database/seed_data/).

Dates are relative to *today* (e.g. "start 4 days from now"), so the Planning Board
always shows a realistic picture whenever you run the app. Seeding only INSERTS rows
that do not exist yet; it never updates or deletes anything.
"""
from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from backend.core import dates, security
from backend.core.config import resource_dir
from backend.core.db import Conn
from backend.services import plan_service
from backend.services.settings import load_calendar

SEED_DIR = resource_dir() / "database" / "seed_data"


def _load(name: str):
    with open(SEED_DIR / f"{name}.json", encoding="utf-8") as fh:
        return json.load(fh)


def seed_demo(conn: Conn, today: date | None = None, force: bool = False) -> dict:
    today = today or dates.today()
    if not force and conn.one("SELECT 1 AS x FROM gf_settings WHERE key = %s", ["seed_applied"]):
        return {"skipped": True, "reason": "Demo data was already loaded earlier."}
    added: dict[str, int] = defaultdict(int)
    now = dates.utcnow()

    for key, value in _load("settings").items():
        if not conn.one("SELECT 1 AS x FROM gf_settings WHERE key = %s", [key]):
            conn.execute("INSERT INTO gf_settings (key, value) VALUES (%s, %s)", [key, str(value)])
            added["settings"] += 1

    for u in _load("users"):
        if not conn.one("SELECT 1 AS x FROM gf_users WHERE LOWER(username) = %s", [u["username"].lower()]):
            conn.insert("gf_users", {"username": u["username"], "full_name": u["full_name"], "email": u["email"],
                                     "password_hash": security.hash_password(u["password"]), "role": u["role"],
                                     "is_active": True, "must_change_password": True, "failed_attempts": 0, "created_at": now})
            added["users"] += 1

    buyer_ids: dict[str, int] = {}
    for b in _load("buyers"):
        row = conn.one("SELECT id FROM gf_buyers WHERE LOWER(name) = %s", [b["name"].lower()])
        if row:
            buyer_ids[b["name"]] = row["id"]
        else:
            buyer_ids[b["name"]] = conn.insert("gf_buyers", {**b, "is_active": True})
            added["buyers"] += 1

    style_ids: dict[str, int] = {}
    style_buyer: dict[str, int] = {}
    for s in _load("styles"):
        row = conn.one("SELECT id, buyer_id FROM gf_styles WHERE LOWER(style_no) = %s", [s["style_no"].lower()])
        if row:
            style_ids[s["style_no"]], style_buyer[s["style_no"]] = row["id"], row["buyer_id"]
        else:
            bid = buyer_ids[s["buyer"]]
            style_ids[s["style_no"]] = conn.insert("gf_styles", {"style_no": s["style_no"], "description": s["description"],
                                                                 "buyer_id": bid, "is_active": True})
            style_buyer[s["style_no"]] = bid
            added["styles"] += 1

    line_ids: dict[str, int] = {}
    for ln in _load("lines"):
        row = conn.one("SELECT id FROM gf_production_lines WHERE LOWER(code) = %s", [ln["code"].lower()])
        if row:
            line_ids[ln["code"]] = row["id"]
        else:
            line_ids[ln["code"]] = conn.insert("gf_production_lines", ln)
            added["lines"] += 1

    plans_cfg = _load("plans")
    style_list = list(style_ids)
    for i, code in enumerate(line_ids):
        wanted = {p["style"] for p in plans_cfg if p["line"] == code}
        if code in {p["line"] for p in plans_cfg}:
            wanted |= {style_list[(i * 2 + k) % len(style_list)] for k in range(4)}
        for sno in wanted:
            if not conn.one("SELECT 1 AS x FROM gf_line_styles WHERE line_id = %s AND style_id = %s", [line_ids[code], style_ids[sno]]):
                conn.execute("INSERT INTO gf_line_styles (line_id, style_id) VALUES (%s, %s)", [line_ids[code], style_ids[sno]])
                added["line_styles"] += 1

    for h in _load("holidays"):
        d = today + timedelta(days=h["offset_days"])
        if not conn.one("SELECT 1 AS x FROM gf_holidays WHERE holiday_date = %s", [d]):
            conn.insert("gf_holidays", {"holiday_date": d, "name": h["name"]})
            added["holidays"] += 1

    cal = load_calendar(conn)
    for p in plans_cfg:
        sid = style_ids[p["style"]]
        if conn.one("SELECT 1 AS x FROM gf_production_plans WHERE LOWER(po_number) = %s AND style_id = %s", [p["po"].lower(), sid]):
            continue
        start = today + timedelta(days=p["start"])
        end = start + timedelta(days=p["days"] - 1)
        plan, _warn = plan_service.create_plan(conn, {
            "buyer_id": style_buyer[p["style"]], "style_id": sid, "po_number": p["po"], "order_qty": p["qty"],
            "delivery_date": end + timedelta(days=p["delivery_after_end"]), "line_id": line_ids[p["line"]],
            "daily_target": p["target"], "start_date": start, "end_date": end, "notes": None}, None, cal=cal)
        added["plans"] += 1
        added["daily_records"] += _make_daily(conn, cal, plan, p["profile"], today)

    conn.execute("DELETE FROM gf_settings WHERE key = %s", ["seed_applied"])
    conn.execute("INSERT INTO gf_settings (key, value) VALUES (%s, %s)", ["seed_applied", today.isoformat()])
    return dict(added)


def _make_daily(conn: Conn, cal, plan: dict, profile: str, today: date) -> int:
    """Create believable past production records for a seeded plan."""
    rng = random.Random(plan["po_number"])
    start, end, target, qty = plan["start_date"], plan["end_date"], plan["daily_target"], plan["order_qty"]
    last = min(end, today - timedelta(days=1))
    days = cal.working_days(start, last) if last >= start else []
    now = dates.utcnow()
    remaining, count = qty, 0
    for i, d in enumerate(days):
        if remaining <= 0:
            break
        if profile == "completed":
            actual = min(remaining, math.ceil(remaining / (len(days) - i)))
        else:
            lo, hi = (0.55, 0.75) if profile == "delayed" else (0.82, 1.06)
            actual = min(remaining, round(target * rng.uniform(lo, hi)))
        remaining -= actual
        conn.insert("gf_daily_production", {
            "production_date": d, "plan_id": plan["id"], "line_id": plan["line_id"], "planned_qty": target,
            "actual_qty": actual, "remarks": None, "created_by": None, "created_at": now, "updated_at": now})
        count += 1
    return count
