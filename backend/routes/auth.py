"""Login, logout, current user, password change, health check and dropdown data."""
from __future__ import annotations

from backend.api.registry import Context, route
from backend.core import dates
from backend.routes._helpers import body
from backend.services import auth_service, master_service
from backend.services.settings import get_all


@route("GET", "/health", public=True)
def health(ctx: Context):
    ctx.conn.scalar("SELECT 1")
    return {"status": "ok", "database": ctx.conn.dialect, "app": "GARMENT FLOW"}


@route("POST", "/auth/login", public=True)
def login(ctx: Context):
    b = body(ctx)
    token, user, max_age = auth_service.login(ctx.conn, str(b.get("username", "")), str(b.get("password", "")))
    ctx.new_session = (token, max_age)
    return {"user": user}


@route("POST", "/auth/logout", public=True)
def logout(ctx: Context):
    auth_service.logout(ctx.conn, ctx.session_token)
    ctx.clear_session = True
    return {"ok": True}


@route("GET", "/auth/me")
def me(ctx: Context):
    return {"user": auth_service.public_user(ctx.user), "company_name": get_all(ctx.conn)["company_name"]}


@route("POST", "/auth/change-password")
def change_password(ctx: Context):
    b = body(ctx)
    auth_service.change_password(ctx.conn, ctx.user, str(b.get("current_password", "")), str(b.get("new_password", "")))
    return {"ok": True, "message": "Password changed."}


@route("GET", "/meta")
def meta(ctx: Context):
    """Everything the dropdowns need, in one call."""
    settings = get_all(ctx.conn)
    return {
        "buyers": [b for b in master_service.list_rows(ctx.conn, "buyers") if b["is_active"]],
        "styles": [s for s in master_service.list_rows(ctx.conn, "styles") if s["is_active"]],
        "lines": master_service.list_rows(ctx.conn, "lines"),
        "statuses": ["Planned", "Running", "Completed", "Delayed"],
        "company_name": settings["company_name"],
        "weekly_off_days": [int(x) for x in settings["weekly_off_days"].split(",") if x.strip().isdigit()],
        "today": dates.today(),
    }
