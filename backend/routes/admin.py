"""Admin panel: dashboard numbers, users, settings, database management. Admin role only."""
from __future__ import annotations

from backend.api.registry import ADMIN, Context, FileResponse, route
from backend.core import dates
from backend.routes._helpers import body
from backend.services import admin_service, auth_service, settings as settings_service


@route("GET", "/admin/stats", roles=ADMIN)
def stats(ctx: Context):
    return admin_service.stats(ctx.conn)


@route("GET", "/admin/users", roles=ADMIN)
def users(ctx: Context):
    return {"rows": auth_service.list_users(ctx.conn)}


@route("POST", "/admin/users", roles=ADMIN)
def create_user(ctx: Context):
    ctx.status = 201
    return {"row": auth_service.create_user(ctx.conn, body(ctx), ctx.user)}


@route("PUT", "/admin/users/{user_id:int}", roles=ADMIN)
def update_user(ctx: Context):
    return {"row": auth_service.update_user(ctx.conn, ctx.params["user_id"], body(ctx), ctx.user)}


@route("DELETE", "/admin/users/{user_id:int}", roles=ADMIN)
def delete_user(ctx: Context):
    auth_service.delete_user(ctx.conn, ctx.params["user_id"], ctx.user)
    return {"ok": True}


@route("POST", "/admin/users/{user_id:int}/reset-password", roles=ADMIN)
def reset_password(ctx: Context):
    auth_service.reset_password(ctx.conn, ctx.params["user_id"], str(body(ctx).get("password", "")), ctx.user)
    return {"ok": True, "message": "Password reset. The user must change it at the next login."}


@route("GET", "/admin/settings", roles=ADMIN)
def get_settings(ctx: Context):
    return {"settings": settings_service.get_all(ctx.conn)}


@route("PUT", "/admin/settings", roles=ADMIN)
def put_settings(ctx: Context):
    return {"settings": settings_service.validate_and_save(ctx.conn, body(ctx))}


@route("GET", "/admin/db", roles=ADMIN)
def db_info(ctx: Context):
    return admin_service.db_info(ctx.conn, ctx.db)


@route("GET", "/admin/db/backup", roles=ADMIN)
def db_backup(ctx: Context):
    return FileResponse(admin_service.backup_workbook(ctx.conn, ctx.user), f"garment_flow_backup_{dates.today()}.xlsx")


@route("POST", "/admin/db/seed", roles=ADMIN)
def db_seed(ctx: Context):
    return {"result": admin_service.load_demo_data(ctx.conn, ctx.user)}
