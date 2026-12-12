"""A tiny route registry.

Route handlers are plain functions ``handler(ctx) -> data``. They are registered with
``@route(method, path, roles=...)`` and run by ``dispatcher.dispatch``. The FastAPI app
(backend/main.py) forwards every ``/api/*`` request to the dispatcher, so all
authentication, CSRF protection, permission checks and error handling live in ONE place
and can be tested without starting a web server.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from backend.core.db import Conn, Database

WRITE = ("admin", "planner")   # may change plans, production data, lines, Excel imports
ADMIN = ("admin",)


@dataclass
class UploadedFile:
    filename: str
    content: bytes


@dataclass
class FileResponse:
    content: bytes
    filename: str
    media_type: str = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass
class Context:
    conn: Conn
    db: Database
    user: dict | None
    method: str
    path: str
    params: dict = field(default_factory=dict)   # values from the URL path, e.g. {plan_id: 5}
    query: dict = field(default_factory=dict)    # ?a=1&b=2
    body: dict = field(default_factory=dict)     # JSON body (or form fields)
    files: dict = field(default_factory=dict)    # uploaded files
    session_token: str | None = None
    new_session: tuple[str, int] | None = None   # (token, max_age) -> set cookie
    clear_session: bool = False
    status: int = 200


@dataclass
class Route:
    method: str
    regex: re.Pattern
    path: str
    func: Callable[[Context], Any]
    roles: tuple[str, ...] | None
    public: bool


ROUTES: list[Route] = []


def route(method: str, path: str, roles: tuple[str, ...] | None = None, public: bool = False):
    """Register a handler. ``{name}`` matches text, ``{name:int}`` matches a number."""
    def to_regex(match: re.Match) -> str:
        name, _, kind = match.group(1).partition(":")
        return f"(?P<{name}>\\d+)" if kind == "int" else f"(?P<{name}>[^/]+)"

    pattern = re.compile("^" + re.sub(r"\{([^}]+)\}", to_regex, path) + "$")

    def decorator(func: Callable[[Context], Any]):
        ROUTES.append(Route(method.upper(), pattern, path, func, roles, public))
        return func
    return decorator


def find(method: str, path: str) -> tuple[Route | None, dict, bool]:
    """Return (route, params, path_exists_for_other_method)."""
    path_known = False
    for r in ROUTES:
        m = r.regex.match(path)
        if m:
            path_known = True
            if r.method == method.upper():
                params = {k: int(v) if v.isdigit() else v for k, v in m.groupdict().items()}
                return r, params, True
    return None, {}, path_known
