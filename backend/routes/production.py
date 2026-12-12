"""Daily production entry."""
from __future__ import annotations

from backend.api.registry import WRITE, Context, route
from backend.routes._helpers import body, filters
from backend.services import production_service


@route("GET", "/production/daily")
def list_daily(ctx: Context):
    return {"records": production_service.list_daily(ctx.conn, filters(ctx))}


@route("GET", "/production/entry-plans")
def entry_plans(ctx: Context):
    return {"plans": production_service.entry_plans(ctx.conn, ctx.query.get("date"))}


@route("POST", "/production/daily", roles=WRITE)
def create_daily(ctx: Context):
    record, warnings = production_service.create_daily(ctx.conn, body(ctx), ctx.user)
    ctx.status = 201
    return {"record": record, "warnings": warnings}


@route("PUT", "/production/daily/{record_id:int}", roles=WRITE)
def update_daily(ctx: Context):
    record, warnings = production_service.update_daily(ctx.conn, ctx.params["record_id"], body(ctx), ctx.user)
    return {"record": record, "warnings": warnings}


@route("DELETE", "/production/daily/{record_id:int}", roles=WRITE)
def delete_daily(ctx: Context):
    production_service.delete_daily(ctx.conn, ctx.params["record_id"], ctx.user)
    return {"ok": True}
