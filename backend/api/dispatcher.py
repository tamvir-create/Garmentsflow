"""Framework-independent request dispatcher.

``dispatch()`` receives plain Python values (method, path, query, headers, cookies, body, files)
and returns a ``Result``. The FastAPI adapter in backend/main.py converts requests/responses;
the unit tests call ``dispatch()`` directly.

Responsibilities: route lookup, CSRF protection, session authentication, role checks,
one database transaction per request (commit on success, rollback on error), and turning
exceptions into clean JSON errors.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from backend.api import registry
from backend.api.registry import Context, FileResponse
from backend.core.db import Database, IntegrityViolation
from backend.core.errors import ApiError, Forbidden, NotFound, Unauthorized
from backend.services import auth_service

log = logging.getLogger("garmentflow.api")
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "GarmentFlow"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_routes_loaded = False


@dataclass
class Result:
    status: int
    content: bytes
    content_type: str = "application/json"
    headers: dict = field(default_factory=dict)
    set_session: tuple[str, int] | None = None   # (token, max_age_seconds)
    clear_session: bool = False


def _json_default(obj: Any):
    if isinstance(obj, datetime):
        return obj.isoformat(sep=" ", timespec="seconds")
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    raise TypeError(f"Cannot serialise {type(obj).__name__}")


def dumps(data: Any) -> bytes:
    return json.dumps(data, default=_json_default, ensure_ascii=False).encode("utf-8")


def load_routes() -> None:
    """Import every module in backend/routes so their @route decorators run (once)."""
    global _routes_loaded
    if _routes_loaded:
        return
    from backend.routes import admin, auth, excel, planning, production, reports  # noqa: F401
    _routes_loaded = True


def _error(status: int, message: str, details: list | None = None) -> Result:
    return Result(status, dumps({"error": {"message": message, "details": details or []}}))


def dispatch(db: Database, method: str, path: str, query: dict | None = None, headers: dict | None = None,
             cookies: dict | None = None, body: dict | None = None, files: dict | None = None) -> Result:
    load_routes()
    method = method.upper()
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    cookies = cookies or {}
    try:
        route, params, path_known = registry.find(method, path)
        if route is None:
            raise ApiError("Method not allowed." if path_known else "Not found.", status=405 if path_known else 404)

        # --- CSRF: state-changing requests must come from our own page
        if method not in SAFE_METHODS:
            origin = headers.get("origin")
            if headers.get(CSRF_HEADER) != CSRF_VALUE or (origin and urlparse(origin).netloc != headers.get("host", urlparse(origin).netloc)):
                raise Forbidden("Request blocked (missing or invalid security header).")

        with db.connection() as conn:
            token = cookies.get(auth_service.COOKIE_NAME)
            user = None
            if not route.public:
                user = auth_service.user_from_token(conn, token)
                if user is None:
                    raise Unauthorized("Please sign in.")
                if route.roles and user["role"] not in route.roles:
                    raise Forbidden("You do not have permission to do this.")
            ctx = Context(conn=conn, db=db, user=user, method=method, path=path, params=params, query=query or {},
                          body=body or {}, files=files or {}, session_token=token)
            data = route.func(ctx)
            if isinstance(data, FileResponse):
                safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", data.filename)
                return Result(200, data.content, data.media_type,
                              {"Content-Disposition": f'attachment; filename="{safe_name}"', "Cache-Control": "no-store"},
                              ctx.new_session, ctx.clear_session)
            return Result(ctx.status, dumps(data if data is not None else {"ok": True}),
                          set_session=ctx.new_session, clear_session=ctx.clear_session,
                          headers={"Cache-Control": "no-store"})
    except ApiError as exc:
        return _error(exc.status, exc.message, exc.details)
    except IntegrityViolation as exc:
        log.warning("Integrity violation: %s", exc)
        return _error(409, "The change conflicts with existing data (duplicate or in use).")
    except Exception:  # noqa: BLE001 - never leak internals to the browser
        log.exception("Unhandled error in %s %s", method, path)
        return _error(500, "Unexpected server error. Details were written to logs/garment_flow.log.")
