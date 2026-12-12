"""Admin dashboard numbers and database management helpers."""
from __future__ import annotations

import io

from openpyxl import Workbook

from backend.core import dates
from backend.core.db import Conn, Database
from backend.core.errors import ValidationError
from backend.services import excel_service
from backend.services.audit import log_action
from database import schema

# Tables included in the backup workbook (sessions and password hashes are never exported).
BACKUP_TABLES = {
    "gf_users": "id, username, full_name, email, role, is_active, last_login, created_at",
    "gf_buyers": "*", "gf_styles": "*", "gf_production_lines": "*", "gf_line_styles": "*", "gf_holidays": "*",
    "gf_production_plans": "*", "gf_daily_production": "*", "gf_settings": "*", "gf_audit_log": "*",
}


def stats(conn: Conn) -> dict:
    n = lambda sql, p=(): int(conn.scalar(sql, p, 0))  # noqa: E731
    return {
        "total_users": n("SELECT COUNT(*) FROM gf_users"),
        "active_users": n("SELECT COUNT(*) FROM gf_users WHERE is_active = %s", [True]),
        "total_lines": n("SELECT COUNT(*) FROM gf_production_lines"),
        "active_lines": n("SELECT COUNT(*) FROM gf_production_lines WHERE is_active = %s", [True]),
        "total_buyers": n("SELECT COUNT(*) FROM gf_buyers"),
        "active_styles": n("SELECT COUNT(*) FROM gf_styles WHERE is_active = %s", [True]),
        "total_plans": n("SELECT COUNT(*) FROM gf_production_plans"),
        "daily_records": n("SELECT COUNT(*) FROM gf_daily_production"),
    }


def db_info(conn: Conn, db: Database) -> dict:
    if conn.dialect == "postgres":
        version = conn.scalar("SELECT version()", default="")
        name = f"{db.settings.db_name} @ {db.settings.db_host}:{db.settings.db_port}"
    else:
        version = "SQLite " + str(conn.scalar("SELECT sqlite_version()"))
        name = "SQLite test database"
    tables = [{"table": t, "rows": int(conn.scalar(f"SELECT COUNT(*) FROM {t}", default=0))} for t in schema.TABLE_NAMES]
    migrations = conn.query("SELECT version, description, applied_at FROM gf_schema_migrations ORDER BY version")
    audit = conn.query("SELECT username, action, entity, detail, created_at FROM gf_audit_log ORDER BY id DESC LIMIT 25")
    return {"engine": conn.dialect, "version": version, "database": name, "schema": db.settings.db_schema or "default",
            "tables": tables, "migrations": migrations, "audit": audit}


def backup_workbook(conn: Conn, user: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for table, columns in BACKUP_TABLES.items():
        rows = conn.query(f"SELECT {columns} FROM {table}")
        ws = wb.create_sheet(table[3:][:31])
        if rows:
            headers = list(rows[0].keys())
            ws.append(headers)
            for r in rows:
                ws.append([r[h] if not isinstance(r[h], bool) else int(r[h]) for h in headers])
            excel_service._style_sheet(ws, 1)
        else:
            ws.append(["(no rows)"])
    log_action(conn, user, "backup_export", "database", None, f"{dates.utcnow():%Y-%m-%d %H:%M}")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def load_demo_data(conn: Conn, user: dict) -> dict:
    """Adds missing demo rows (never deletes or overwrites anything)."""
    from database.seed import seed_demo
    result = seed_demo(conn, force=True)
    log_action(conn, user, "seed_demo", "database", None, str(result))
    return result
