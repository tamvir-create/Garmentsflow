"""Planning board, production plans, production lines and master data."""
from __future__ import annotations

from backend.api.registry import ADMIN, WRITE, Context, route
from backend.core.errors import Forbidden
from backend.routes._helpers import body, filters
from backend.services import board_service, master_service, plan_service


# ---------------------------------------------------------------- board
@route("GET", "/planning/board")
def board(ctx: Context):
    return board_service.board(ctx.conn, filters(ctx))


@route("GET", "/planning/kpis")
def kpis(ctx: Context):
    return board_service.kpis(ctx.conn, filters(ctx))


@route("GET", "/planning/overview")
def overview(ctx: Context):
    return board_service.overview(ctx.conn, filters(ctx))


# ---------------------------------------------------------------- plans
@route("GET", "/plans")
def list_plans(ctx: Context):
    f = filters(ctx)
    return {"plans": plan_service.list_plans(ctx.conn, f, f.get("status"))}


@route("POST", "/plans", roles=WRITE)
def create_plan(ctx: Context):
    plan, warnings = plan_service.create_plan(ctx.conn, body(ctx), ctx.user)
    ctx.status = 201
    return {"plan": plan, "warnings": warnings}


@route("GET", "/plans/{plan_id:int}")
def get_plan(ctx: Context):
    return {"plan": plan_service.get_plan(ctx.conn, ctx.params["plan_id"])}


@route("PUT", "/plans/{plan_id:int}", roles=WRITE)
def update_plan(ctx: Context):
    plan, warnings = plan_service.update_plan(ctx.conn, ctx.params["plan_id"], body(ctx), ctx.user)
    return {"plan": plan, "warnings": warnings}


@route("DELETE", "/plans/{plan_id:int}", roles=WRITE)
def delete_plan(ctx: Context):
    plan_service.delete_plan(ctx.conn, ctx.params["plan_id"], ctx.user)
    return {"ok": True}


@route("POST", "/plans/{plan_id:int}/move", roles=WRITE)
def move_plan(ctx: Context):
    b = body(ctx)
    plan, warnings = plan_service.move_plan(ctx.conn, ctx.params["plan_id"], b.get("line_id"), b.get("start_date"), ctx.user)
    return {"plan": plan, "warnings": warnings}


# ---------------------------------------------------------------- lines (monitor + style assignment)
@route("GET", "/lines/monitor")
def lines_monitor(ctx: Context):
    return {"lines": board_service.lines_monitor(ctx.conn)}


@route("PUT", "/lines/{line_id:int}/styles", roles=WRITE)
def set_line_styles(ctx: Context):
    ids = master_service.set_line_styles(ctx.conn, ctx.params["line_id"], body(ctx).get("style_ids", []), ctx.user)
    return {"style_ids": ids}


# ---------------------------------------------------------------- master data
def _check_write(ctx: Context, kind: str) -> None:
    allowed = WRITE if kind == "lines" else ADMIN
    if ctx.user["role"] not in allowed:
        raise Forbidden("You do not have permission to change this data.")


@route("GET", "/masters/{kind}")
def master_list(ctx: Context):
    return {"rows": master_service.list_rows(ctx.conn, ctx.params["kind"])}


@route("POST", "/masters/{kind}")
def master_create(ctx: Context):
    _check_write(ctx, ctx.params["kind"])
    ctx.status = 201
    return {"row": master_service.create(ctx.conn, ctx.params["kind"], body(ctx), ctx.user)}


@route("PUT", "/masters/{kind}/{row_id:int}")
def master_update(ctx: Context):
    _check_write(ctx, ctx.params["kind"])
    return {"row": master_service.update(ctx.conn, ctx.params["kind"], ctx.params["row_id"], body(ctx), ctx.user)}


@route("DELETE", "/masters/{kind}/{row_id:int}")
def master_delete(ctx: Context):
    _check_write(ctx, ctx.params["kind"])
    master_service.delete(ctx.conn, ctx.params["kind"], ctx.params["row_id"], ctx.user)
    return {"ok": True}
