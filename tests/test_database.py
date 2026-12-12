import unittest

from database import schema
from database.init_db import init_database
from database.seed import seed_demo
from tests.base import ApiTestCase


class DatabaseTests(ApiTestCase):
    def test_connection_works(self):
        with self.db.connection() as conn:
            self.assertEqual(conn.scalar("SELECT 1"), 1)

    def test_all_tables_created_and_migrations_recorded(self):
        with self.db.connection() as conn:
            for table in schema.TABLE_NAMES:
                self.assertIsNotNone(conn.scalar(f"SELECT COUNT(*) FROM {table}", default=None), table)
            self.assertEqual([m["version"] for m in conn.query("SELECT version FROM gf_schema_migrations ORDER BY version")], [1, 2])

    def test_seed_data_inserted(self):
        with self.db.connection() as conn:
            counts = {t: conn.scalar(f"SELECT COUNT(*) FROM {t}") for t in
                      ("gf_users", "gf_buyers", "gf_styles", "gf_production_lines", "gf_production_plans", "gf_daily_production", "gf_holidays")}
        self.assertEqual(counts["gf_users"], 3)
        self.assertGreaterEqual(counts["gf_production_plans"], 15)
        self.assertGreater(counts["gf_daily_production"], 50)
        self.assertGreaterEqual(counts["gf_production_lines"], 8)

    def test_init_is_idempotent(self):
        before = self.q("SELECT COUNT(*) AS n FROM gf_production_plans")[0]["n"]
        report = init_database(self.db)
        self.assertEqual(report["migrations_applied"], [])
        self.assertTrue(report["seed"].get("skipped"))
        again = init_database(self.db, force_seed=True)               # adds nothing that already exists
        self.assertEqual(again["seed"].get("plans", 0), 0)
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM gf_production_plans")[0]["n"], before)

    def test_passwords_are_not_stored_in_plain_text(self):
        for row in self.q("SELECT username, password_hash FROM gf_users"):
            self.assertTrue(row["password_hash"].startswith("pbkdf2_sha256$"))
            self.assertNotIn("Admin@12345", row["password_hash"])

    def test_seed_plans_never_exceed_line_capacity(self):
        from backend.core import dates
        from backend.services import plan_service
        from backend.services.settings import load_calendar
        from datetime import timedelta
        with self.db.connection() as conn:
            cal = load_calendar(conn)
            start = dates.today() - timedelta(days=40)
            loads = plan_service.line_load_map(conn, cal, start, start + timedelta(days=99))
            caps = {l["id"]: l["daily_capacity"] for l in conn.query("SELECT id, daily_capacity FROM gf_production_lines")}
        for line_id, per_day in loads.items():
            self.assertLessEqual(max(per_day.values()), caps[line_id])

    def test_foreign_keys_are_enforced(self):
        from backend.core.db import IntegrityViolation
        with self.assertRaises(IntegrityViolation):
            with self.db.connection() as conn:
                conn.execute("DELETE FROM gf_buyers WHERE id = (SELECT buyer_id FROM gf_styles LIMIT 1)")

    def test_seed_works_for_any_weekday(self):
        """Seeding with different 'today' values must never hit a capacity conflict."""
        import os, tempfile
        from datetime import date, timedelta
        from backend.core.db import Database
        from database.migrations import migrate
        base = date(2026, 12, 7)
        for offset in range(7):
            path = tempfile.mktemp(suffix=".db")
            os.environ["GF_SQLITE_PATH"] = path
            db = Database(); db.connect(); migrate(db)
            with db.connection() as conn:
                result = seed_demo(conn, today=base + timedelta(days=offset))
                self.assertEqual(result["plans"], 17)
            os.remove(path)
        os.environ["GF_SQLITE_PATH"] = self.db.settings.sqlite_path


if __name__ == "__main__":
    unittest.main()
