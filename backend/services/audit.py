"""Tiny audit trail: who changed what (shown in Admin > Database Management)."""
from __future__ import annotations

from backend.core.db import Conn
from backend.core.dates import utcnow


def log_action(conn: Conn, user: dict | None, action: str, entity: str = "", entity_id: int | None = None, detail: str = "") -> None:
    conn.insert("gf_audit_log", {
        "user_id": user["id"] if user else None,
        "username": user["username"] if user else "system",
        "action": action[:40],
        "entity": entity[:40],
        "entity_id": entity_id,
        "detail": detail[:400],
        "created_at": utcnow(),
    })
