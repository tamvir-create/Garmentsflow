"""Production reports (JSON for the screen; Excel export is in routes/excel.py)."""
from __future__ import annotations

from backend.api.registry import Context, route
from backend.routes._helpers import filters
from backend.services import report_service


@route("GET", "/reports/{kind}")
def report(ctx: Context):
    return report_service.run_report(ctx.conn, ctx.params["kind"], filters(ctx))
