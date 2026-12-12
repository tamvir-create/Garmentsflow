"""Database access layer.

Plain SQL through the Python DB-API keeps every query visible and easy to
explain. PostgreSQL (psycopg2) is the real backend; SQLite is supported ONLY so
the automated tests can run on machines without a PostgreSQL server.

Queries are written with ``%s`` placeholders; the SQLite adapter converts them.
"""
from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Iterator, Sequence

from backend.core.config import Settings, get_settings

log = logging.getLogger("garmentflow.db")


class DatabaseError(Exception):
    """Connection/initialisation problem with a message that is safe to show to the user."""


class IntegrityViolation(Exception):
    """Unique / foreign-key / check constraint violation."""


# --- SQLite type adapters (tests only) ---------------------------------------
sqlite3.register_adapter(date, lambda d: d.isoformat())
sqlite3.register_adapter(datetime, lambda d: d.isoformat(sep=" "))
sqlite3.register_converter("DATE", lambda b: date.fromisoformat(b.decode()))
sqlite3.register_converter("TIMESTAMP", lambda b: datetime.fromisoformat(b.decode()))


class Conn:
    """One database connection (one transaction) with small helper methods."""

    def __init__(self, raw: Any, dialect: str):
        self.raw = raw
        self.dialect = dialect
        if dialect == "postgres":
            import psycopg2
            self._integrity = (psycopg2.IntegrityError,)
        else:
            self._integrity = (sqlite3.IntegrityError,)

    # -- internals --------------------------------------------------------
    def _cursor(self):
        if self.dialect == "postgres":
            from psycopg2.extras import RealDictCursor
            return self.raw.cursor(cursor_factory=RealDictCursor)
        return self.raw.cursor()

    def _run(self, sql: str, params: Sequence[Any] = ()):
        if self.dialect == "sqlite":
            sql = sql.replace("%s", "?")
        cur = self._cursor()
        try:
            cur.execute(sql, tuple(params))
        except self._integrity as exc:
            raise IntegrityViolation(str(exc)) from exc
        return cur

    # -- public API -------------------------------------------------------
    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict]:
        cur = self._run(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def one(self, sql: str, params: Sequence[Any] = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = None) -> Any:
        cur = self._run(sql, params)
        row = cur.fetchone()
        if row is None:
            return default
        value = list(dict(row).values())[0]
        return default if value is None else value

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        return self._run(sql, params).rowcount

    def insert(self, table: str, data: dict) -> int:
        cols = list(data)
        sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) RETURNING id"
        return int(dict(self._run(sql, [data[c] for c in cols]).fetchone())["id"])

    def update(self, table: str, row_id: int, data: dict) -> int:
        sets = ", ".join(f"{c} = %s" for c in data)
        return self.execute(f"UPDATE {table} SET {sets} WHERE id = %s", [*data.values(), row_id])

    def delete(self, table: str, row_id: int) -> int:
        return self.execute(f"DELETE FROM {table} WHERE id = %s", [row_id])

    def commit(self) -> None:
        self.raw.commit()


class Database:
    """Creates connections. Use ``with db.connection() as conn:`` for one transaction."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.dialect = "sqlite" if self.settings.db_backend == "sqlite" else "postgres"
        self._pool = None

    # -- connecting -------------------------------------------------------
    def connect(self) -> None:
        """Open the connection pool and verify the server answers. Raises DatabaseError."""
        s = self.settings
        if self.dialect == "sqlite":
            if not s.sqlite_path:
                raise DatabaseError("GF_SQLITE_PATH is not set.")
            with self.connection() as conn:
                conn.execute("PRAGMA journal_mode=WAL")
            return
        try:
            import psycopg2
            from psycopg2 import pool
        except ImportError as exc:
            raise DatabaseError("The 'psycopg2-binary' package is not installed. Run: pip install -r requirements.txt") from exc
        if not s.db_password:
            log.warning("DB_PASSWORD is empty - set it in the .env file.")
        base = dict(host=s.db_host, port=s.db_port, dbname=s.db_name, user=s.db_user,
                    password=s.db_password, connect_timeout=5)
        try:
            if s.db_schema:
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", s.db_schema):
                    raise DatabaseError("DB_SCHEMA may only contain letters, digits and underscores.")
                boot = psycopg2.connect(**base)
                try:
                    with boot.cursor() as cur:
                        cur.execute(f'CREATE SCHEMA IF NOT EXISTS "{s.db_schema}"')
                    boot.commit()
                finally:
                    boot.close()
                base["options"] = f"-c search_path={s.db_schema}"
            self._pool = pool.ThreadedConnectionPool(1, 8, **base)
            with self.connection() as conn:
                conn.scalar("SELECT 1")
        except DatabaseError:
            raise
        except psycopg2.OperationalError as exc:
            raise DatabaseError(self._friendly(str(exc))) from exc
        except UnicodeDecodeError as exc:
            # Happens on Windows when the server answers an error in a non-UTF-8 language (usually: wrong password)
            raise DatabaseError("PostgreSQL refused the connection and its error message could not be decoded. "
                                "This almost always means the DB_USER / DB_PASSWORD in the .env file is wrong.") from exc
        except Exception as exc:  # noqa: BLE001
            raise DatabaseError(f"Could not connect to PostgreSQL: {exc}") from exc

    def _friendly(self, raw: str) -> str:
        s, low = self.settings, raw.lower()
        if "password authentication failed" in low or "no password supplied" in low:
            hint = f"The username or password for user '{s.db_user}' is wrong. Check DB_USER and DB_PASSWORD in the .env file."
        elif "does not exist" in low and "database" in low:
            hint = f"The database '{s.db_name}' does not exist. Check DB_NAME in the .env file."
        elif "refused" in low or "could not connect" in low or "timeout" in low:
            hint = f"PostgreSQL is not reachable at {s.db_host}:{s.db_port}. Make sure the PostgreSQL service is running and DB_HOST / DB_PORT are correct."
        else:
            hint = "Could not connect to PostgreSQL."
        return f"{hint}\n\nTechnical detail: {raw.strip()}"

    @contextmanager
    def connection(self) -> Iterator[Conn]:
        if self.dialect == "sqlite":
            raw = sqlite3.connect(self.settings.sqlite_path, detect_types=sqlite3.PARSE_DECLTYPES,
                                  timeout=30, check_same_thread=False)
            raw.row_factory = sqlite3.Row
            raw.execute("PRAGMA foreign_keys = ON")
            release = raw.close
        else:
            if self._pool is None:
                raise DatabaseError("Database is not connected.")
            raw = self._pool.getconn()
            release = lambda: self._pool.putconn(raw)  # noqa: E731
        try:
            yield Conn(raw, self.dialect)
            raw.commit()
        except BaseException:
            raw.rollback()
            raise
        finally:
            release()

    def close(self) -> None:
        if self._pool is not None:
            self._pool.closeall()
            self._pool = None
