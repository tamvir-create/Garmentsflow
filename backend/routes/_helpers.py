"""Small helpers shared by route modules."""
from __future__ import annotations

from backend.api.registry import Context


def filters(ctx: Context) -> dict:
    """Query-string filters as a plain dict (empty values removed)."""
    return {k: v for k, v in ctx.query.items() if v not in (None, "")}


def body(ctx: Context) -> dict:
    return ctx.body if isinstance(ctx.body, dict) else {}
