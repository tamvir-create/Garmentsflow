import unittest

from backend.core import dates
from backend.core.security import hash_password, password_problem, verify_password
from backend.services import calculations as c


class CalculationTests(unittest.TestCase):
    def test_gap_and_achievement(self):
        self.assertEqual(c.production_gap(1000, 850), 150)
        self.assertEqual(c.production_gap(1000, 1100), -100)          # ahead of plan
        self.assertEqual(c.achievement_pct(850, 1000), 85.0)
        self.assertEqual(c.achievement_pct(1, 3), 33.33)

    def test_zero_and_missing_values_are_safe(self):
        self.assertEqual(c.achievement_pct(500, 0), 0.0)              # no division by zero
        self.assertEqual(c.achievement_pct(None, None), 0.0)
        self.assertEqual(c.production_gap(None, 5), -5)
        self.assertEqual(c.remaining_qty(100, 150), 0)                # never negative
        self.assertEqual(c.load_pct(500, 0), 0.0)

    def test_parse_qty_accepts_valid_input(self):
        self.assertEqual(c.parse_qty("1,200"), 1200)
        self.assertEqual(c.parse_qty(500.0), 500)
        self.assertEqual(c.parse_qty(" 42 "), 42)
        self.assertEqual(c.parse_qty(0), 0)

    def test_parse_qty_rejects_invalid_input(self):
        for bad in (None, "", "abc", -5, 12.5, float("nan"), True, "1e99"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                c.parse_qty(bad, "Qty")
        with self.assertRaises(ValueError):
            c.parse_qty(0, "Qty", allow_zero=False)

    def test_parse_date(self):
        self.assertEqual(dates.parse_date("2026-03-05").isoformat(), "2026-03-05")
        self.assertEqual(dates.parse_date("05/03/2026").isoformat(), "2026-03-05")
        with self.assertRaises(ValueError):
            dates.parse_date("not a date")
        with self.assertRaises(ValueError):
            dates.parse_date("")

    def test_password_hashing(self):
        h = hash_password("Secret123")
        self.assertNotIn("Secret123", h)
        self.assertTrue(verify_password("Secret123", h))
        self.assertFalse(verify_password("secret123", h))
        self.assertNotEqual(h, hash_password("Secret123"))            # random salt
        self.assertIsNotNone(password_problem("short"))
        self.assertIsNotNone(password_problem("onlyletters"))
        self.assertIsNone(password_problem("Abcdef12"))


if __name__ == "__main__":
    unittest.main()
