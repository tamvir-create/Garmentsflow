"""Excel templates, import (preview + commit) and export."""
from __future__ import annotations

from backend.api.registry import WRITE, Context, FileResponse, route
from backend.core import dates
from backend.core.errors import ValidationError
from backend.routes._helpers import body, filters
from backend.services import excel_service, report_service


@route("GET", "/excel/template/{kind}")
def download_template(ctx: Context):
    kind = ctx.params["kind"]
    sample = {}
    line = ctx.conn.one("SELECT code FROM gf_production_lines WHERE is_active = %s ORDER BY sort_order, code", [True])
    style = ctx.conn.one("SELECT s.style_no, b.name AS buyer FROM gf_styles s JOIN gf_buyers b ON b.id = s.buyer_id "
                         "WHERE s.is_active = %s ORDER BY s.id", [True])
    if line:
        sample["line"] = line["code"]
    if style:
        sample.update(style=style["style_no"], buyer=style["buyer"])
    name = "production_plan_template.xlsx" if kind == "plans" else "daily_production_template.xlsx"
    return FileResponse(excel_service.template(kind, sample), name)


@route("POST", "/excel/import/preview", roles=WRITE)
def import_preview(ctx: Context):
    upload = ctx.files.get("file")
    if upload is None:
        raise ValidationError({"file": "Choose an Excel file first."})
    return excel_service.preview_import(ctx.conn, str(ctx.body.get("kind", "")), upload.filename, upload.content, ctx.user)


@route("POST", "/excel/import/commit", roles=WRITE)
def import_commit(ctx: Context):
    return excel_service.commit_import(ctx.conn, str(body(ctx).get("token", "")), ctx.user)


@route("GET", "/excel/export/plans")
def export_plans(ctx: Context):
    return FileResponse(excel_service.export_plans(ctx.conn, filters(ctx)), f"production_plans_{dates.today()}.xlsx")


@route("GET", "/excel/export/daily")
def export_daily(ctx: Context):
    return FileResponse(excel_service.export_daily(ctx.conn, filters(ctx)), f"daily_production_{dates.today()}.xlsx")


@route("GET", "/excel/export/report/{kind}")
def export_report(ctx: Context):
    report = report_service.run_report(ctx.conn, ctx.params["kind"], filters(ctx))
    return FileResponse(excel_service.export_report(report), f"{ctx.params['kind']}_report_{dates.today()}.xlsx")
