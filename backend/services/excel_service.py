"""Excel templates, import (preview -> commit) and export.

Import is two steps so nothing invalid is ever saved silently:
  1. preview: the file is read and EVERY row is validated; the user sees valid / error / duplicate rows
  2. commit : the same file is validated again against the current database, and only valid rows are saved
"""
from __future__ import annotations

import io
import secrets
import threading
import time
from datetime import date, timedelta
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from backend.core import dates
from backend.core.db import Conn
from backend.core.errors import Conflict, NotFound, ValidationError
from backend.services import calculations as calc
from backend.services import plan_service, production_service
from backend.services.audit import log_action
from backend.services.settings import get_setting, load_calendar

MAX_ROWS = 5000
MAX_BYTES = 10 * 1024 * 1024
PREVIEW_TTL = 30 * 60

NAVY, LIGHT = "0F2A4A", "EEF2F8"
PLAN_COLUMNS = ["Buyer", "Style No", "PO Number", "Order Qty", "Delivery Date", "Production Line", "Daily Target",
                "Start Date", "End Date", "Notes"]
DAILY_COLUMNS = ["Production Date", "Production Line", "Style No", "PO Number", "Planned Qty", "Actual Qty", "Remarks"]
REQUIRED = {
    "plans": ["Buyer", "Style No", "PO Number", "Order Qty", "Delivery Date", "Production Line", "Daily Target", "Start Date", "End Date"],
    "daily": ["Production Date", "Style No", "PO Number", "Actual Qty"],
}
ALIASES = {"style": "Style No", "style number": "Style No", "style_no": "Style No", "po": "PO Number", "po no": "PO Number",
           "po_number": "PO Number", "line": "Production Line", "production_line": "Production Line",
           "order quantity": "Order Qty", "order_qty": "Order Qty", "target": "Daily Target", "daily_target": "Daily Target",
           "date": "Production Date", "production_date": "Production Date", "planned quantity": "Planned Qty",
           "actual quantity": "Actual Qty", "planned_qty": "Planned Qty", "actual_qty": "Actual Qty",
           "delivery_date": "Delivery Date", "start_date": "Start Date", "end_date": "End Date",
           "planned start date": "Start Date", "planned end date": "End Date"}

# ---- in-memory store of uploaded files waiting for the user to confirm the import
_pending: dict[str, dict] = {}
_lock = threading.Lock()


# =========================================================== styling helpers
def _style_sheet(ws, header_row: int, widths: dict[int, int] | None = None, number_cols: dict[int, str] | None = None,
                 last_row: int | None = None, totals_row: int | None = None) -> None:
    thin = Side(style="thin", color="D5DCE8")
    for cell in ws[header_row]:
        if cell.value is None:
            continue
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(top=thin, bottom=thin, left=thin, right=thin)
    ws.row_dimensions[header_row].height = 26
    last_row = last_row or ws.max_row
    for row in ws.iter_rows(min_row=header_row + 1, max_row=last_row):
        for cell in row:
            cell.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            fmt = (number_cols or {}).get(cell.column)
            if fmt:
                cell.number_format = fmt
                cell.alignment = Alignment(horizontal="right")
    if totals_row:
        for cell in ws[totals_row]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor=LIGHT)
    for idx in range(1, ws.max_column + 1):
        letter = get_column_letter(idx)
        if widths and idx in widths:
            ws.column_dimensions[letter].width = widths[idx]
        else:
            longest = max((len(str(c.value)) for c in ws[letter][header_row - 1:] if c.value is not None), default=10)
            ws.column_dimensions[letter].width = min(max(longest + 3, 12), 42)
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    ws.auto_filter.ref = f"A{header_row}:{get_column_letter(ws.max_column)}{last_row}"


def _to_bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# =========================================================== templates
def template(kind: str, sample: dict | None = None) -> bytes:
    """Blank import template with one example row and an instruction sheet."""
    if kind not in ("plans", "daily"):
        raise NotFound("Unknown template.")
    sample = sample or {}
    wb = Workbook()
    ws = wb.active
    ws.title = "Production Plans" if kind == "plans" else "Daily Production"
    if kind == "plans":
        ws.append(PLAN_COLUMNS)
        t = dates.today()
        ws.append([sample.get("buyer", "H&M"), sample.get("style", "HM-TS-2041"), "PO-SAMPLE-001", 12000,
                   t + timedelta(days=45), sample.get("line", "L-01"), 1000, t + timedelta(days=7), t + timedelta(days=24),
                   "Example row - replace me"])
        notes = [
            "Production plan import - instructions",
            "1. Keep the header row exactly as it is. Delete the example row before you import real data.",
            "2. Buyer, Style No and Production Line must already exist (create them in the Admin Panel).",
            "3. The style must belong to the buyer. Dates can be YYYY-MM-DD or DD/MM/YYYY.",
            "4. Order Qty and Daily Target must be whole numbers greater than zero.",
            "5. The sum of daily targets on a line may not exceed the line's daily capacity.",
            "6. PO Number + Style No must be unique. Existing combinations are reported as duplicates and skipped.",
        ]
        fmt = {5: "yyyy-mm-dd", 8: "yyyy-mm-dd", 9: "yyyy-mm-dd", 4: "#,##0", 7: "#,##0"}
    else:
        ws.append(DAILY_COLUMNS)
        ws.append([dates.today() - timedelta(days=1), sample.get("line", "L-01"), sample.get("style", "HM-TS-2041"),
                   "PO-SAMPLE-001", 1000, 950, "Example row - replace me"])
        notes = [
            "Daily production import - instructions",
            "1. Keep the header row exactly as it is. Delete the example row before you import real data.",
            "2. Style No + PO Number must match an existing production plan.",
            "3. Production Line is optional; if given it must be the line of that plan.",
            "4. Planned Qty is optional (defaults to the plan's daily target). Actual Qty may be 0.",
            "5. A date cannot be in the future. One record per PO per date - existing records are reported as duplicates.",
        ]
        fmt = {1: "yyyy-mm-dd", 5: "#,##0", 6: "#,##0"}
    _style_sheet(ws, 1, number_cols=fmt)
    info = wb.create_sheet("Instructions")
    for line in notes:
        info.append([line])
    info["A1"].font = Font(bold=True, size=13, color=NAVY)
    info.column_dimensions["A"].width = 110
    return _to_bytes(wb)


# =========================================================== reading + normalising
def _read(filename: str, content: bytes) -> pd.DataFrame:
    if not filename.lower().endswith(".xlsx"):
        raise ValidationError({"file": "Please upload an Excel .xlsx file (use File > Save As > Excel Workbook if you have .xls or .csv)."})
    if len(content) > MAX_BYTES:
        raise ValidationError({"file": "The file is larger than 10 MB."})
    try:
        df = pd.read_excel(io.BytesIO(content), sheet_name=0, dtype=object, engine="openpyxl")
    except Exception:  # noqa: BLE001 - corrupt or non-Excel file
        raise ValidationError({"file": "The file could not be read. Make sure it is a valid .xlsx workbook."}) from None
    renamed = {}
    for col in df.columns:
        key = str(col).strip()
        renamed[col] = ALIASES.get(key.lower(), next((c for c in PLAN_COLUMNS + DAILY_COLUMNS if c.lower() == key.lower()), key))
    df = df.rename(columns=renamed)
    df = df.dropna(how="all")
    if len(df) > MAX_ROWS:
        raise ValidationError({"file": f"Too many rows ({len(df):,}). The maximum is {MAX_ROWS:,} per import."})
    return df


def _cell(row: pd.Series, col: str) -> Any:
    if col not in row.index:
        return None
    value = row[col]
    if value is None or (not isinstance(value, (str, bytes)) and pd.isna(value)):
        return None
    if isinstance(value, str):
        return value.strip() or None
    return value


def _text(row: pd.Series, col: str) -> str:
    v = _cell(row, col)
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


# =========================================================== validation
def _validate_plan_rows(conn: Conn, df: pd.DataFrame, user: dict | None, save: bool) -> list[dict]:
    cal = load_calendar(conn)
    buyers = {r["name"].lower(): r["id"] for r in conn.query("SELECT id, name FROM gf_buyers")}
    styles = {r["style_no"].lower(): r for r in conn.query("SELECT id, style_no, buyer_id FROM gf_styles")}
    lines = {r["code"].lower(): r["id"] for r in conn.query("SELECT id, code FROM gf_production_lines")}
    results: list[dict] = []
    seen: set[tuple[str, str]] = set()
    pending: list[tuple[int, date, date, int]] = []
    for idx, row in df.iterrows():
        excel_row = int(idx) + 2
        msgs: list[str] = []
        buyer, style_no, po, line = _text(row, "Buyer"), _text(row, "Style No"), _text(row, "PO Number"), _text(row, "Production Line")
        shown = {"buyer": buyer, "style": style_no, "po": po, "line": line, "order_qty": _text(row, "Order Qty"),
                 "daily_target": _text(row, "Daily Target"), "start_date": _text(row, "Start Date")[:10],
                 "end_date": _text(row, "End Date")[:10], "delivery_date": _text(row, "Delivery Date")[:10]}
        res = {"row": excel_row, "data": shown, "status": "valid", "messages": msgs}
        for label, value in (("Buyer", buyer), ("Style No", style_no), ("PO Number", po), ("Production Line", line)):
            if not value:
                msgs.append(f"{label} is missing")
        if buyer and buyer.lower() not in buyers:
            msgs.append(f"Buyer '{buyer}' does not exist")
        if style_no and style_no.lower() not in styles:
            msgs.append(f"Style '{style_no}' does not exist")
        elif style_no and buyer and buyer.lower() in buyers and styles[style_no.lower()]["buyer_id"] != buyers[buyer.lower()]:
            msgs.append(f"Style '{style_no}' does not belong to buyer '{buyer}'")
        if line and line.lower() not in lines:
            msgs.append(f"Production line '{line}' does not exist")
        key = (po.lower(), style_no.lower())
        if po and style_no and key in seen:
            res["status"] = "duplicate"
            msgs.append("Duplicate of an earlier row in this file")
        data = {"buyer_id": buyers.get(buyer.lower()), "style_id": styles.get(style_no.lower(), {}).get("id"), "po_number": po,
                "line_id": lines.get(line.lower()), "order_qty": _cell(row, "Order Qty"), "daily_target": _cell(row, "Daily Target"),
                "delivery_date": _cell(row, "Delivery Date"), "start_date": _cell(row, "Start Date"),
                "end_date": _cell(row, "End Date"), "notes": _text(row, "Notes")}
        if not msgs or res["status"] == "duplicate":
            try:
                if res["status"] != "duplicate":
                    clean, warnings = plan_service.validate_plan_input(conn, data, cal)
                    conflicts = plan_service.check_capacity(conn, cal, clean["line_id"], clean["start_date"], clean["end_date"],
                                                            clean["daily_target"], pending=pending)
                    if conflicts:
                        raise plan_service.conflict_error(line, conflicts)
                    msgs.extend(f"Warning: {w}" for w in warnings)
            except ValidationError as exc:
                for d in exc.details:
                    text = d["message"]
                    if "already exists" in text and "PO" in text:
                        res["status"] = "duplicate"
                    msgs.append(text)
            except Conflict as exc:
                msgs.append(exc.message)
        if res["status"] != "duplicate" and any(not m.startswith("Warning") for m in msgs):
            res["status"] = "error"
        if res["status"] == "valid":
            seen.add(key)
            if save:  # rows saved earlier in this file are already in the database
                plan_service.create_plan(conn, data, user, cal=cal)
            else:     # preview: earlier valid rows are not saved, so count them as pending load
                pending.append((clean["line_id"], clean["start_date"], clean["end_date"], clean["daily_target"]))
        elif res["status"] == "duplicate":
            seen.add(key)
        results.append(res)
    return results


def _validate_daily_rows(conn: Conn, df: pd.DataFrame, user: dict | None, save: bool) -> list[dict]:
    plans = {(p["po_number"].lower(), p["style_no"].lower()): p for p in plan_service.list_plans(conn)}
    results: list[dict] = []
    seen: set[tuple[int, date]] = set()
    for idx, row in df.iterrows():
        excel_row = int(idx) + 2
        msgs: list[str] = []
        shown = {"date": _text(row, "Production Date")[:10], "line": _text(row, "Production Line"), "style": _text(row, "Style No"),
                 "po": _text(row, "PO Number"), "planned_qty": _text(row, "Planned Qty"), "actual_qty": _text(row, "Actual Qty")}
        res = {"row": excel_row, "data": shown, "status": "valid", "messages": msgs}
        for label, value in (("Production Date", shown["date"]), ("Style No", shown["style"]), ("PO Number", shown["po"]),
                             ("Actual Qty", shown["actual_qty"])):
            if not value:
                msgs.append(f"{label} is missing")
        plan = plans.get((shown["po"].lower(), shown["style"].lower())) if shown["po"] and shown["style"] else None
        if shown["po"] and shown["style"] and not plan:
            msgs.append(f"No production plan found for PO '{shown['po']}' with style '{shown['style']}'")
        if plan and shown["line"] and shown["line"].lower() != plan["line_code"].lower():
            msgs.append(f"PO {plan['po_number']} runs on line {plan['line_code']}, not '{shown['line']}'")
        data = {"plan_id": plan["id"] if plan else None, "production_date": _cell(row, "Production Date"),
                "planned_qty": _cell(row, "Planned Qty"), "actual_qty": _cell(row, "Actual Qty"), "remarks": _text(row, "Remarks")}
        day = None
        if plan and not msgs:
            try:
                day = dates.parse_date(data["production_date"])
                _, clean, warnings = production_service._validate(conn, data, None)   # raises ValidationError if invalid
                if (plan["id"], day) in seen:
                    res["status"] = "duplicate"
                    msgs.append("Duplicate of an earlier row in this file")
                else:
                    msgs.extend(f"Warning: {w}" for w in warnings)
            except ValueError as exc:
                msgs.append(f"Production date: {exc}")
            except ValidationError as exc:
                for d in exc.details:
                    if "already exists" in d["message"]:
                        res["status"] = "duplicate"
                    msgs.append(d["message"])
        if res["status"] != "duplicate" and any(not m.startswith("Warning") for m in msgs):
            res["status"] = "error"
        if res["status"] in ("valid", "duplicate") and plan and day:
            seen.add((plan["id"], day))
        if res["status"] == "valid" and save:
            production_service.create_daily(conn, data, user)
        results.append(res)
    return results


def _summary(results: list[dict]) -> dict:
    count = lambda s: sum(1 for r in results if r["status"] == s)  # noqa: E731
    return {"total": len(results), "valid": count("valid"), "errors": count("error"), "duplicates": count("duplicate")}


def _check_columns(df: pd.DataFrame, kind: str) -> None:
    missing = [c for c in REQUIRED[kind] if c not in df.columns]
    if missing:
        raise ValidationError({"file": "Missing column(s): " + ", ".join(missing) + ". Download the template and keep its header row."})
    if df.empty:
        raise ValidationError({"file": "The file contains no data rows."})


# =========================================================== public API
def preview_import(conn: Conn, kind: str, filename: str, content: bytes, user: dict) -> dict:
    if kind not in ("plans", "daily"):
        raise ValidationError({"kind": "Import type must be 'plans' or 'daily'."})
    df = _read(filename, content)
    _check_columns(df, kind)
    results = (_validate_plan_rows if kind == "plans" else _validate_daily_rows)(conn, df, user, False)
    token = secrets.token_urlsafe(16)
    now = time.time()
    with _lock:
        for k in [k for k, v in _pending.items() if now - v["t"] > PREVIEW_TTL]:
            del _pending[k]
        _pending[token] = {"kind": kind, "filename": filename, "content": content, "user_id": user["id"], "t": now}
    return {"token": token, "kind": kind, "filename": filename, "summary": _summary(results), "rows": results}


def commit_import(conn: Conn, token: str, user: dict) -> dict:
    with _lock:
        entry = _pending.get(token)
    if not entry or entry["user_id"] != user["id"]:
        raise NotFound("The import preview has expired. Please upload the file again.")
    kind = entry["kind"]
    df = _read(entry["filename"], entry["content"])
    _check_columns(df, kind)
    results = (_validate_plan_rows if kind == "plans" else _validate_daily_rows)(conn, df, user, True)
    summary = _summary(results)
    with _lock:
        _pending.pop(token, None)
    log_action(conn, user, "import", kind, None, f"{entry['filename']}: {summary['valid']} imported, {summary['errors']} errors, {summary['duplicates']} duplicates")
    return {"kind": kind, "imported": summary["valid"], "skipped_errors": summary["errors"],
            "skipped_duplicates": summary["duplicates"], "rows": [r for r in results if r["status"] != "valid"]}


# =========================================================== export
def _table_workbook(title: str, subtitle: str, columns: list[dict], rows: list[dict], totals: dict | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    ws["A2"] = subtitle
    ws["A2"].font = Font(italic=True, color="64748B")
    header = 4
    ws.append([])
    ws.append([])
    ws.cell(row=header, column=1)
    for i, col in enumerate(columns, 1):
        ws.cell(row=header, column=i, value=col["label"])
    fmt: dict[int, str] = {}
    for i, col in enumerate(columns, 1):
        fmt[i] = {"int": "#,##0", "pct": '0.0"%"', "date": "yyyy-mm-dd"}.get(col["type"], "")
    fmt = {k: v for k, v in fmt.items() if v}
    for r_idx, row in enumerate(rows, header + 1):
        for c_idx, col in enumerate(columns, 1):
            ws.cell(row=r_idx, column=c_idx, value=row.get(col["key"]))
    last = header + len(rows)
    totals_row = None
    if totals is not None and rows:
        totals_row = last + 1
        for c_idx, col in enumerate(columns, 1):
            value = totals.get(col["key"], "")
            if c_idx == 1:
                value = "Total"
            ws.cell(row=totals_row, column=c_idx, value=value if value != "" else None)
        last = totals_row
    _style_sheet(ws, header, number_cols=fmt, last_row=last, totals_row=totals_row)
    ws.auto_filter.ref = f"A{header}:{get_column_letter(len(columns))}{header + len(rows)}"
    return _to_bytes(wb)


def export_plans(conn: Conn, filters: dict) -> bytes:
    rows = [{"buyer": p["buyer_name"], "style": p["style_no"], "po": p["po_number"], "order_qty": p["order_qty"],
             "delivery": p["delivery_date"], "line": p["line_code"], "target": p["daily_target"], "start": p["start_date"],
             "end": p["end_date"], "produced": p["produced_qty"], "remaining": p["remaining_qty"],
             "status": p["status"], "notes": p["notes"]} for p in plan_service.list_plans(conn, filters)]
    cols = [{"key": "buyer", "label": "Buyer", "type": "text"}, {"key": "style", "label": "Style No", "type": "text"},
            {"key": "po", "label": "PO Number", "type": "text"}, {"key": "order_qty", "label": "Order Qty", "type": "int"},
            {"key": "delivery", "label": "Delivery Date", "type": "date"}, {"key": "line", "label": "Production Line", "type": "text"},
            {"key": "target", "label": "Daily Target", "type": "int"}, {"key": "start", "label": "Start Date", "type": "date"},
            {"key": "end", "label": "End Date", "type": "date"}, {"key": "produced", "label": "Produced", "type": "int"},
            {"key": "remaining", "label": "Remaining", "type": "int"}, {"key": "status", "label": "Status", "type": "text"},
            {"key": "notes", "label": "Notes", "type": "text"}]
    return _table_workbook("Production Plans", f"Exported {dates.today()} - {len(rows)} plan(s)", cols, rows)


def export_daily(conn: Conn, filters: dict) -> bytes:
    rows = [{"date": r["production_date"], "line": r["line_code"], "buyer": r["buyer_name"], "style": r["style_no"],
             "po": r["po_number"], "planned": r["planned_qty"], "actual": r["actual_qty"], "gap": r["gap_qty"],
             "remaining": r["remaining_qty"], "pct": r["achievement_pct"], "remarks": r["remarks"]}
            for r in production_service.list_daily(conn, filters)]
    cols = [{"key": "date", "label": "Production Date", "type": "date"}, {"key": "line", "label": "Production Line", "type": "text"},
            {"key": "buyer", "label": "Buyer", "type": "text"}, {"key": "style", "label": "Style No", "type": "text"},
            {"key": "po", "label": "PO Number", "type": "text"}, {"key": "planned", "label": "Planned Qty", "type": "int"},
            {"key": "actual", "label": "Actual Qty", "type": "int"}, {"key": "gap", "label": "Gap", "type": "int"},
            {"key": "remaining", "label": "Remaining Qty", "type": "int"}, {"key": "pct", "label": "Achievement %", "type": "pct"},
            {"key": "remarks", "label": "Remarks", "type": "text"}]
    return _table_workbook("Daily Production", f"Exported {dates.today()} - {len(rows)} record(s)", cols, rows)


def export_report(report: dict) -> bytes:
    return _table_workbook(report["title"], f"Period: {report['period']['label']}", report["columns"], report["rows"], report["totals"])
