from tests.base import ApiTestCase


class DailyProductionTests(ApiTestCase):
    def plan(self, c, po="PO-24135"):
        return next(p for p in c.get("/plans").json["plans"] if p["po_number"] == po)

    def test_create_with_automatic_calculations(self):
        c = self.planner()
        p = self.plan(c)                                           # L-08, starts today, 800/day, qty 6400
        r = c.post("/production/daily", {"production_date": self.days(0), "plan_id": p["id"], "actual_qty": 700})
        self.assertEqual(r.status, 201, r.error)
        rec = r.json["record"]
        self.assertEqual(rec["planned_qty"], 800)                  # defaults to the plan's daily target
        self.assertEqual(rec["gap_qty"], 100)                      # planned - actual
        self.assertEqual(rec["achievement_pct"], 87.5)             # actual / planned x 100
        self.assertEqual(rec["remaining_qty"], 6400 - 700)
        self.assertEqual(rec["line_code"], "L-08")

    def test_zero_planned_quantity_is_safe(self):
        c = self.planner()
        p = self.plan(c)
        r = c.post("/production/daily", {"production_date": self.days(-1), "plan_id": p["id"], "planned_qty": 0, "actual_qty": 50})
        self.assertEqual(r.status, 201, r.error)
        self.assertEqual(r.json["record"]["achievement_pct"], 0.0)
        self.assertEqual(r.json["record"]["gap_qty"], -50)
        self.assertTrue(any("outside" in w or "day off" in w for w in r.json["warnings"]))

    def test_invalid_input_rejected(self):
        c = self.planner()
        p = self.plan(c, "PO-24121")
        base = {"production_date": self.days(0), "plan_id": p["id"], "actual_qty": 100}
        cases = [({"actual_qty": "abc"}, "actual_qty"), ({"actual_qty": -5}, "actual_qty"), ({"actual_qty": ""}, "actual_qty"),
                 ({"actual_qty": 12.5}, "actual_qty"), ({"planned_qty": "x"}, "planned_qty"),
                 ({"production_date": self.days(3)}, "production_date"), ({"production_date": "garbage"}, "production_date"),
                 ({"plan_id": 99999}, "plan_id"), ({"plan_id": None}, "plan_id")]
        for override, field in cases:
            r = c.post("/production/daily", {**base, **override})
            self.assertEqual(r.status, 422, override)
            self.assertIn(field, {d["field"] for d in r.json["error"]["details"]}, override)

    def test_duplicate_record_rejected(self):
        c = self.planner()
        p = self.plan(c, "PO-24110")
        data = {"production_date": self.days(0), "plan_id": p["id"], "actual_qty": 900}
        self.assertEqual(c.post("/production/daily", data).status, 201)
        r = c.post("/production/daily", data)
        self.assertEqual(r.status, 422)
        self.assertIn("already exists", r.error)

    def test_update_and_delete(self):
        c = self.planner()
        p = self.plan(c, "PO-24145")
        rid = c.post("/production/daily", {"production_date": self.days(0), "plan_id": p["id"], "actual_qty": 1000}).json["record"]["id"]
        r = c.put(f"/production/daily/{rid}", {"actual_qty": 1500, "planned_qty": 1500, "remarks": "overtime"})
        self.assertEqual(r.status, 200, r.error)
        self.assertEqual(r.json["record"]["achievement_pct"], 100.0)
        self.assertEqual(r.json["record"]["remarks"], "overtime")
        self.assertEqual(c.put(f"/production/daily/{rid}", {"actual_qty": "bad"}).status, 422)
        self.assertEqual(c.delete(f"/production/daily/{rid}").status, 200)
        self.assertEqual(c.delete(f"/production/daily/{rid}").status, 404)

    def test_list_filters(self):
        c = self.planner()
        p = self.plan(c, "PO-24120")
        r = c.get("/production/daily", plan_id=p["id"], date_from=self.days(-30), date_to=self.days(0))
        self.assertTrue(r.json["records"])
        self.assertTrue(all(x["po_number"] == "PO-24120" for x in r.json["records"]))
        recs = r.json["records"]
        self.assertEqual(recs, sorted(recs, key=lambda x: x["production_date"], reverse=True))
        for x in recs:                                              # every row carries consistent calculations
            self.assertEqual(x["gap_qty"], x["planned_qty"] - x["actual_qty"])
        self.assertEqual(c.get("/production/daily", date_from="bad").status, 422)

    def test_entry_options(self):
        c = self.planner()
        r = c.get("/production/entry-plans", date=self.days(0))
        pos = {p["po_number"] for p in r.json["plans"]}
        self.assertIn("PO-24135", pos)
        self.assertNotIn("PO-24101", pos)                           # completed orders are not offered

    def test_totals_reach_completed_status(self):
        c = self.planner()
        p = self.plan(c, "PO-24121")                                # qty 3000
        rid = c.post("/production/daily", {"production_date": self.days(0), "plan_id": p["id"], "actual_qty": 99999}).json
        self.assertTrue(any("exceeds" in w for w in rid["warnings"]))
        self.assertEqual(self.plan(c, "PO-24121")["status"], "Completed")


if __name__ == "__main__":
    import unittest
    unittest.main()
