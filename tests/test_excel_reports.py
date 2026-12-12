import io
from datetime import timedelta

import openpyxl

from backend.api.registry import UploadedFile
from backend.services import excel_service as xs
from tests.base import ApiTestCase


def workbook(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class ExcelTests(ApiTestCase):
    def upload(self, c, kind, content, name="data.xlsx", path="/excel/import/preview"):
        return c.request("POST", path, form={"kind": kind}, files={"file": UploadedFile(name, content)})

    def d(self, n):
        return self.today() + timedelta(days=n)

    # ---- templates / export
    def test_templates_download(self):
        c = self.planner()
        for kind, cols in (("plans", xs.PLAN_COLUMNS), ("daily", xs.DAILY_COLUMNS)):
            r = c.get(f"/excel/template/{kind}")
            self.assertEqual(r.status, 200)
            ws = openpyxl.load_workbook(io.BytesIO(r.content)).worksheets[0]
            self.assertEqual([x.value for x in ws[1]], cols)
        self.assertEqual(c.get("/excel/template/other").status, 404)

    def test_export_plans_and_daily(self):
        c = self.viewer()
        r = c.get("/excel/export/plans")
        self.assertEqual(r.status, 200)
        self.assertIn("attachment", r.headers["Content-Disposition"])
        ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
        header = [x.value for x in ws[4]]
        self.assertEqual(header[:3], ["Buyer", "Style No", "PO Number"])
        self.assertEqual(ws.max_row - 4, 17)                              # one row per plan in the database
        self.assertEqual(ws.freeze_panes, "A5")
        r = c.get("/excel/export/daily", date_from=self.days(-30), date_to=self.days(0))
        ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
        self.assertEqual(ws.max_row - 4, len(c.get("/production/daily", date_from=self.days(-30), date_to=self.days(0)).json["records"]))

    def test_export_reports(self):
        c = self.viewer()
        for kind in ("daily", "weekly", "monthly", "line", "style", "planned_vs_actual"):
            r = c.get(f"/excel/export/report/{kind}")
            self.assertEqual(r.status, 200, kind)
            ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
            self.assertTrue(ws["A1"].value.endswith("Report"))
        self.assertEqual(c.get("/excel/export/report/bogus").status, 422)

    # ---- import: plans
    def test_plan_import_preview_and_commit(self):
        c = self.planner()
        h = xs.PLAN_COLUMNS[:9]
        rows = [
            ["Uniqlo", "UQ-TR-2208", "PO-X-001", 5000, self.d(90), "L-06", 500, self.d(40), self.d(54)],      # valid
            ["Uniqlo", "UQ-TR-2208", "PO-X-002", 5000, self.d(90), "L-06", 500, self.d(45), self.d(52)],      # overlaps row 1 -> 1000 > 900
            ["H&M", "HM-TS-2041", "PO-24101", 5000, self.d(90), "L-06", 500, self.d(60), self.d(70)],         # already in database
            ["", "UQ-TR-2208", "PO-X-004", 5000, self.d(90), "L-06", 500, self.d(60), self.d(70)],            # missing buyer
            ["Uniqlo", "UQ-TR-2208", "PO-X-005", 5000, self.d(90), "L-99", 500, self.d(60), self.d(70)],      # unknown line
            ["Uniqlo", "UQ-TR-2208", "PO-X-006", "abc", self.d(90), "L-06", 500, self.d(60), self.d(70)],     # bad quantity
            ["H&M", "UQ-TR-2208", "PO-X-007", 5000, self.d(90), "L-06", 500, self.d(60), self.d(70)],         # style of another buyer
            ["Uniqlo", "UQ-TR-2208", "PO-X-001", 5000, self.d(90), "L-06", 500, self.d(40), self.d(54)],      # repeated in file
            ["Uniqlo", "UQ-TR-2208", "PO-X-009", 5000, self.d(90), "L-06", 500, "31/02/2030", self.d(70)],    # impossible date
        ]
        pv = self.upload(c, "plans", workbook(h, rows))
        self.assertEqual(pv.status, 200, pv.error)
        s = pv.json["summary"]
        self.assertEqual((s["total"], s["valid"], s["duplicates"], s["errors"]), (9, 1, 2, 6))
        status = {r["data"]["po"] + str(r["row"]): r["status"] for r in pv.json["rows"]}
        self.assertEqual(status["PO-X-0012"], "valid")
        self.assertEqual(status["PO-X-0023"], "error")
        self.assertEqual(status["PO-244101" if False else "PO-241014"], "duplicate")
        self.assertTrue(all(r["messages"] for r in pv.json["rows"] if r["status"] != "valid"))
        self.assertEqual(self.q("SELECT COUNT(*) AS n FROM gf_production_plans WHERE po_number LIKE 'PO-X-%'")[0]["n"], 0)  # preview saves nothing
        cm = c.post("/excel/import/commit", {"token": pv.json["token"]})
        self.assertEqual(cm.status, 200, cm.error)
        self.assertEqual((cm.json["imported"], cm.json["skipped_errors"], cm.json["skipped_duplicates"]), (1, 6, 2))
        self.assertEqual([r["po_number"] for r in self.q("SELECT po_number FROM gf_production_plans WHERE po_number LIKE 'PO-X-%'")], ["PO-X-001"])
        self.assertEqual(c.post("/excel/import/commit", {"token": pv.json["token"]}).status, 404)       # token is single-use

    def test_import_file_problems(self):
        c = self.planner()
        self.assertEqual(self.upload(c, "plans", b"not excel", "x.xlsx").status, 422)
        self.assertEqual(self.upload(c, "plans", workbook(["A"], [[1]]), "x.csv").status, 422)
        self.assertIn("Missing column", self.upload(c, "plans", workbook(["Buyer", "PO Number"], [["a", "b"]])).error)
        self.assertIn("no data rows", self.upload(c, "plans", workbook(xs.PLAN_COLUMNS[:9], [])).error)
        self.assertEqual(c.request("POST", "/excel/import/preview", form={"kind": "plans"}).status, 422)   # no file
        self.assertEqual(self.upload(self.viewer(), "plans", workbook(xs.PLAN_COLUMNS[:9], [["a"] * 9])).status, 403)

    # ---- import: daily records
    def test_daily_import(self):
        c = self.planner()
        existing = self.q("SELECT d.production_date, p.po_number, s.style_no, d.actual_qty FROM gf_daily_production d "
                          "JOIN gf_production_plans p ON p.id = d.plan_id JOIN gf_styles s ON s.id = p.style_id LIMIT 1")[0]
        h = xs.DAILY_COLUMNS
        today = self.today()
        rows = [
            [today, "L-02", "ZR-DN-4470", "PO-24120", 900, 850, "ok"],                    # valid
            [today, "L-02", "ZR-DN-4470", "PO-24120", 900, 850, "again"],                 # repeated in file
            [existing["production_date"], None, existing["style_no"], existing["po_number"], None, 100, None],  # exists in database
            [today + timedelta(days=5), "L-02", "ZR-DN-4470", "PO-24120", 900, 850, None],  # future date
            [today, "L-02", "ZR-DN-4470", "PO-NOPE", 900, 850, None],                     # unknown PO
            [today, "L-02", "ZR-DN-4470", "PO-24120", 900, -4, None],                     # negative quantity
            [today, "L-05", "ZR-DN-4470", "PO-24120", 900, 850, None],                    # wrong line
            [today, None, "UQ-TR-2208", "PO-24110", None, 1000, None],                    # valid, planned defaults to target
        ]
        pv = self.upload(c, "daily", workbook(h, rows))
        self.assertEqual(pv.status, 200, pv.error)
        s = pv.json["summary"]
        self.assertEqual((s["total"], s["valid"], s["duplicates"], s["errors"]), (8, 2, 2, 4))
        cm = c.post("/excel/import/commit", {"token": pv.json["token"]})
        self.assertEqual(cm.json["imported"], 2)
        rec = self.q("SELECT planned_qty, actual_qty FROM gf_daily_production d JOIN gf_production_plans p ON p.id = d.plan_id "
                     "WHERE p.po_number = 'PO-24110' AND d.production_date = %s", [today])[0]
        self.assertEqual((rec["planned_qty"], rec["actual_qty"]), (1000, 1000))


class ReportTests(ApiTestCase):
    def test_every_report_returns_consistent_totals(self):
        c = self.viewer()
        for kind in ("weekly", "monthly", "line", "style", "planned_vs_actual"):
            r = c.get(f"/reports/{kind}", date_from=self.days(-60), date_to=self.days(0), date=self.days(-3), month=self.today().strftime("%Y-%m"))
            self.assertEqual(r.status, 200, f"{kind}: {r.error}")
            rep = r.json
            self.assertTrue(rep["columns"] and rep["rows"], kind)
            self.assertEqual(rep["totals"]["planned"], sum(x["planned"] for x in rep["rows"]), kind)
            self.assertEqual(rep["totals"]["actual"], sum(x["actual"] for x in rep["rows"]), kind)
            self.assertEqual(rep["totals"]["gap"], rep["totals"]["planned"] - rep["totals"]["actual"], kind)
            for row in rep["rows"]:
                self.assertEqual(row["gap"], row["planned"] - row["actual"])

    def test_daily_report_matches_database(self):
        c = self.viewer()
        day = self.q("SELECT MAX(production_date) AS d FROM gf_daily_production")[0]["d"]
        rep = c.get("/reports/daily", date=str(day)).json
        row = self.q("SELECT SUM(planned_qty) AS p, SUM(actual_qty) AS a, COUNT(*) AS n FROM gf_daily_production WHERE production_date = %s", [day])[0]
        self.assertEqual(len(rep["rows"]), row["n"])
        self.assertEqual((rep["totals"]["planned"], rep["totals"]["actual"]), (row["p"], row["a"]))

    def test_line_report_matches_database(self):
        c = self.viewer()
        rep = c.get("/reports/line", date_from=self.days(-60), date_to=self.days(0)).json
        total = self.q("SELECT SUM(actual_qty) AS a FROM gf_daily_production WHERE production_date >= %s AND production_date <= %s",
                       [self.today() - timedelta(days=60), self.today()])[0]["a"]
        self.assertEqual(rep["totals"]["actual"], total)

    def test_weekly_period_is_monday_to_sunday(self):
        rep = self.viewer().get("/reports/weekly", date=self.days(0)).json
        from datetime import date
        a, b = date.fromisoformat(rep["period"]["from"]), date.fromisoformat(rep["period"]["to"])
        self.assertEqual((a.weekday(), (b - a).days), (0, 6))

    def test_bad_input(self):
        c = self.viewer()
        self.assertEqual(c.get("/reports/nonsense").status, 422)
        self.assertEqual(c.get("/reports/monthly", month="2026-99").status, 422)
        self.assertEqual(c.get("/reports/daily", date="xx").status, 422)
        self.assertEqual(c.get("/reports/line", date_from=self.days(0), date_to=self.days(-5)).status, 422)


if __name__ == "__main__":
    import unittest
    unittest.main()
