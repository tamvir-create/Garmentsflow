"""Versioned, additive migrations.

How it works: the table ``gf_schema_migrations`` remembers which versions were
applied. On every start-up the missing ones run, in order, each in its own
transaction. To change the schema in the future, append a new function and a
new entry to MIGRATIONS (never edit an old one). Nothing is ever dropped.
"""
from __future__ import annotations

import logging

from backend.core.db import Conn, Database
from backend.core.dates import utcnow
from database import schema

log = logging.getLogger("garmentflow.migrations")


def _m001_core_tables(conn: Conn) -> None:
    for _name, ddl in schema.TABLES:
        conn.execute(schema.render(ddl, conn.dialect))


def _m002_indexes(conn: Conn) -> None:
    for ddl in schema.INDEXES:
        conn.execute(ddl)


MIGRATIONS = [
    (1, "Create core tables", _m001_core_tables),
    (2, "Add lookup indexes", _m002_indexes),
]


def migrate(db: Database) -> list[int]:
    """Apply pending migrations. Returns the versions that were applied now."""
    with db.connection() as conn:
        conn.execute(schema.render(schema.MIGRATIONS_TABLE, conn.dialect))
    applied_now: list[int] = []
    for version, description, func in MIGRATIONS:
        with db.connection() as conn:
            done = conn.scalar("SELECT version FROM gf_schema_migrations WHERE version = %s", [version])
            if done is not None:
                continue
            func(conn)
            conn.execute(
                "INSERT INTO gf_schema_migrations (version, description, applied_at) VALUES (%s, %s, %s)",
                [version, description, utcnow()],
            )
            applied_now.append(version)
            log.info("Applied migration %s: %s", version, description)
    return applied_now
