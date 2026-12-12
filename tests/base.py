"""Shared test helpers.

By default the tests run on a temporary SQLite file (no PostgreSQL needed).
To run the SAME tests against your real PostgreSQL server, in a throw-away schema
(your existing tables are never touched):

    set GF_TEST_DB=postgres        (Windows cmd)       then:  python -m pytest
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
import uuid
from datetime import timedelta

os.environ.setdefault("PBKDF2_ITERATIONS", "1000")   # fast password hashing in tests

from backend.api.dispatcher import dispatch  # noqa: E402
from backend.core import dates  # noqa: E402
from backend.core.config import load_env  # noqa: E402
from backend.core.db import Database  # noqa: E402
from backend.services.auth_service import COOKIE_NAME  # noqa: E402
from database.init_db import init_database  # noqa: E402

USE_POSTGRES = os.environ.get("GF_TEST_DB", "sqlite").lower() == "postgres"


class Response:
    def __init__(self, result):
        self.status = result.status
        self.content = result.content
        self.headers = result.headers
        self.content_type = result.content_type
        self.json = json.loads(result.content) if result.content_type == "application/json" and result.content else None

    @property
    def error(self) -> str:
        return (self.json or {}).get("error", {}).get("message", "")


class Client:
    """A pretend browser: keeps the session cookie between calls."""

    def __init__(self, db: Database):
        self.db, self.cookies = db, {}

    def request(self, method, path, json_body=None, query=None, files=None, form=None, csrf=True):
        headers = {"Host": "127.0.0.1"}
        if csrf and method.upper() not in ("GET", "HEAD"):
            headers["X-Requested-With"] = "GarmentFlow"
        result = dispatch(self.db, method, "/" + path.lstrip("/"), query, headers, dict(self.cookies), json_body or form or {}, files)
        if result.set_session:
            self.cookies[COOKIE_NAME] = result.set_session[0]
        if result.clear_session:
            self.cookies.pop(COOKIE_NAME, None)
        return Response(result)

    def get(self, path, **query):
        return self.request("GET", path, query=query)

    def post(self, path, data=None, **kw):
        return self.request("POST", path, json_body=data or {}, **kw)

    def put(self, path, data=None):
        return self.request("PUT", path, json_body=data or {})

    def delete(self, path):
        return self.request("DELETE", path)

    def login(self, username="admin", password="Admin@12345"):
        r = self.post("/auth/login", {"username": username, "password": password})
        assert r.status == 200, r.error
        return r


class ApiTestCase(unittest.TestCase):
    """Creates a fresh, seeded database for each test class."""
    db: Database
    _cleanup = None

    @classmethod
    def setUpClass(cls):
        if USE_POSTGRES:
            load_env()
            os.environ["GF_DB_BACKEND"] = "postgres"
            os.environ["DB_SCHEMA"] = "gf_test_" + uuid.uuid4().hex[:10]
            schema = os.environ["DB_SCHEMA"]
            cls.db = Database()
            cls.db.connect()

            def cleanup():
                cls.db.close()
                import psycopg2
                s = cls.db.settings
                conn = psycopg2.connect(host=s.db_host, port=s.db_port, dbname=s.db_name, user=s.db_user, password=s.db_password)
                with conn.cursor() as cur:
                    cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
                conn.commit()
                conn.close()
                os.environ.pop("DB_SCHEMA", None)
            cls._cleanup = staticmethod(cleanup)
        else:
            path = tempfile.mktemp(suffix=".db", prefix="gf_test_")
            os.environ["GF_DB_BACKEND"] = "sqlite"
            os.environ["GF_SQLITE_PATH"] = path
            cls.db = Database()
            cls.db.connect()
            cls._cleanup = staticmethod(lambda: [os.remove(p) for p in (path, path + "-wal", path + "-shm") if os.path.exists(p)])
        init_database(cls.db)

    @classmethod
    def tearDownClass(cls):
        if cls._cleanup:
            cls._cleanup()

    # --- conveniences
    def admin(self) -> Client:
        c = Client(self.db)
        c.login("admin", "Admin@12345")
        return c

    def planner(self) -> Client:
        c = Client(self.db)
        c.login("planner", "Planner@12345")
        return c

    def viewer(self) -> Client:
        c = Client(self.db)
        c.login("viewer", "Viewer@12345")
        return c

    def q(self, sql, params=()):
        with self.db.connection() as conn:
            return conn.query(sql, params)

    def meta(self, client):
        return client.get("/meta").json

    def free_line(self, client, capacity_min=1000):
        """An active line with no orders (L-06 has just one) - used to build conflict scenarios."""
        return next(l for l in self.meta(client)["lines"] if l["code"] == "L-08")

    @staticmethod
    def today():
        return dates.today()

    @staticmethod
    def days(n):
        return (dates.today() + timedelta(days=n)).isoformat()
