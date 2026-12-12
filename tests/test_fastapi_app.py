"""Tests the real FastAPI application (needs fastapi + httpx installed: pip install -r requirements-dev.txt)."""
import io
import unittest

import openpyxl

try:
    from fastapi.testclient import TestClient
    HAVE_FASTAPI = True
except ImportError:  # pragma: no cover
    HAVE_FASTAPI = False

from tests.base import ApiTestCase

H = {"X-Requested-With": "GarmentFlow"}


@unittest.skipUnless(HAVE_FASTAPI, "fastapi/httpx are not installed")
class FastApiAppTests(ApiTestCase):
    def setUp(self):
        from backend.main import create_app
        self.c = TestClient(create_app(self.db))

    def login(self):
        r = self.c.post("/api/auth/login", json={"username": "admin", "password": "Admin@12345"}, headers=H)
        self.assertEqual(r.status_code, 200, r.text)
        return r

    def test_frontend_and_static_files_are_served(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("GARMENT FLOW", r.text)
        self.assertEqual(self.c.get("/ui/js/main.js").status_code, 200)
        self.assertEqual(self.c.get("/ui/css/app.css").status_code, 200)
        self.assertEqual(self.c.get("/static/favicon.svg").status_code, 200)
        self.assertIn("default-src 'self'", r.headers["content-security-policy"])

    def test_health_login_cookie_and_board(self):
        self.assertEqual(self.c.get("/api/health").json()["status"], "ok")
        self.assertEqual(self.c.get("/api/plans").status_code, 401)
        r = self.login()
        cookie = r.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        from datetime import date, timedelta
        b = self.c.get("/api/planning/board", params={"date_from": date.today().isoformat(), "date_to": (date.today() + timedelta(days=13)).isoformat()})
        self.assertEqual(b.status_code, 200)
        self.assertTrue(b.json()["lines"])

    def test_csrf_header_and_validation(self):
        self.login()
        self.assertEqual(self.c.post("/api/plans", json={}).status_code, 403)             # no security header
        r = self.c.post("/api/plans", json={}, headers=H)
        self.assertEqual(r.status_code, 422)
        self.assertTrue(r.json()["error"]["details"])
        self.assertEqual(self.c.post("/api/plans", content=b"{bad", headers={**H, "Content-Type": "application/json"}).status_code, 400)

    def test_excel_upload_and_download(self):
        self.login()
        wb = openpyxl.Workbook()
        wb.active.append(["Buyer", "Style No", "PO Number", "Order Qty", "Delivery Date", "Production Line", "Daily Target", "Start Date", "End Date"])
        buf = io.BytesIO()
        wb.save(buf)
        r = self.c.post("/api/excel/import/preview", data={"kind": "plans"}, files={"file": ("x.xlsx", buf.getvalue())}, headers=H)
        self.assertEqual(r.status_code, 422)                                              # header only -> no data rows
        r = self.c.get("/api/excel/export/plans")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"PK"))
        self.assertIn("attachment", r.headers["content-disposition"])


if __name__ == "__main__":
    unittest.main()
