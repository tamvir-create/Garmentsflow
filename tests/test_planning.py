from datetime import timedelta

from tests.base import ApiTestCase


class PlanningTests(ApiTestCase):
    def ids(self, c):
        m = self.meta(c)
        return ({l["code"]: l["id"] for l in m["lines"]}, {s["style_no"]: s for s in m["styles"]})

    def plan(self, c, po):
        return next(p for p in c.get("/plans").json["plans"] if p["po_number"] == po)

    def payload(self, c, **over):
        lines, styles = self.ids(c)
        s = styles["UQ-TR-2208"]
        data = {"buyer_id": s["buyer_id"], "style_id": s["id"], "po_number": "PO-T-001", "order_qty": 5000, "delivery_date": self.days(120),
                "line_id": lines["L-06"], "daily_target": 500, "start_date": self.days(60), "end_date": self.days(74)}
        data.update(over)
        return data

    # ---- board / KPI
    def test_board_contents(self):
        c = self.planner()
        r = c.get("/planning/board", date_from=self.days(-35), date_to=self.days(30))
        self.assertEqual(r.status, 200)
        b = r.json
        self.assertEqual(len(b["days"]), 66)
        self.assertGreaterEqual(len(b["lines"]), 8)
        self.assertEqual({p["status"] for p in b["plans"]}, {"Planned", "Running", "Completed", "Delayed"})
        line = next(l for l in b["lines"] if l["code"] == "L-08")
        self.assertEqual(line["daily_capacity"], 800)
        off = {d["date"] for d in b["days"] if d["is_off"]}
        self.assertTrue(off)                                            # weekly off days + holidays are marked
        self.assertTrue(set(line["loading"]).isdisjoint(off))           # no load is counted on days off
        self.assertTrue(all(0 <= v["pct"] <= 100 for l in b["lines"] for v in l["loading"].values()))

    def test_board_filters(self):
        c = self.planner()
        lines, _ = self.ids(c)
        r = c.get("/planning/board", date_from=self.days(-35), date_to=self.days(30), line_id=lines["L-01"])
        self.assertEqual({p["line_code"] for p in r.json["plans"]}, {"L-01"})
        self.assertEqual([l["code"] for l in r.json["lines"]], ["L-01"])
        r = c.get("/planning/board", date_from=self.days(-35), date_to=self.days(30), po="24133")
        self.assertEqual([p["po_number"] for p in r.json["plans"]], ["PO-24133"])
        r = c.get("/planning/board", date_from=self.days(5), date_to=self.days(1))
        self.assertEqual(r.status, 422)                                 # end before start

    def test_kpis_match_database(self):
        c = self.planner()
        start, end = self.days(-6), self.days(0)
        k = c.get("/planning/kpis", date_from=start, date_to=end).json
        row = self.q("SELECT COALESCE(SUM(planned_qty),0) AS p, COALESCE(SUM(actual_qty),0) AS a FROM gf_daily_production "
                     "WHERE production_date >= %s AND production_date <= %s", [self.today() - timedelta(days=6), self.today()])[0]
        self.assertEqual(k["planned_qty"], row["p"])
        self.assertEqual(k["actual_qty"], row["a"])
        self.assertEqual(k["gap"], row["p"] - row["a"])
        self.assertAlmostEqual(k["achievement_pct"], round(row["a"] / row["p"] * 100, 2), places=2)
        n = self.q("SELECT COUNT(*) AS n FROM gf_production_plans WHERE end_date >= %s AND start_date <= %s",
                   [self.today() - timedelta(days=6), self.today()])[0]["n"]
        self.assertEqual(k["total_orders"], n)
        self.assertGreater(k["daily_target"], 0)

    def test_overview_sections(self):
        o = self.planner().get("/planning/overview", date_from=self.days(-13), date_to=self.days(0)).json
        in_window = self.q("SELECT id FROM gf_production_plans WHERE end_date >= %s AND start_date <= %s",
                           [self.today() - timedelta(days=13), self.today()])
        self.assertEqual(sum(o["status_counts"].values()), len(in_window))
        self.assertTrue(o["series"])
        self.assertTrue(o["remaining"])
        self.assertEqual(o["remaining"], sorted(o["remaining"], key=lambda r: -r["remaining_qty"]))
        self.assertTrue(any(a["severity"] == "high" for a in o["alerts"]))   # seeded delayed orders raise alerts

    # ---- create / validate
    def test_create_update_delete_plan(self):
        c = self.planner()
        r = c.post("/plans", self.payload(c))
        self.assertEqual(r.status, 201, r.error)
        pid = r.json["plan"]["id"]
        self.assertEqual(r.json["plan"]["status"], "Planned")
        self.assertEqual(r.json["plan"]["remaining_qty"], 5000)
        r = c.put(f"/plans/{pid}", self.payload(c, order_qty=6000, notes="updated"))
        self.assertEqual(r.status, 200, r.error)
        self.assertEqual(r.json["plan"]["order_qty"], 6000)
        self.assertEqual(c.delete(f"/plans/{pid}").status, 200)
        self.assertEqual(c.get(f"/plans/{pid}").status, 404)

    def test_validation_errors(self):
        c = self.planner()
        lines, styles = self.ids(c)
        r = c.post("/plans", self.payload(c, po_number="", order_qty="abc", start_date=self.days(20), end_date=self.days(10)))
        self.assertEqual(r.status, 422)
        fields = {d["field"] for d in r.json["error"]["details"]}
        self.assertTrue({"po_number", "order_qty", "end_date"} <= fields)
        wrong_buyer = styles["HM-TS-2041"]["buyer_id"]                  # style belongs to another buyer
        r = c.post("/plans", self.payload(c, buyer_id=wrong_buyer, po_number="PO-T-002"))
        self.assertIn("style_id", {d["field"] for d in r.json["error"]["details"]})
        r = c.post("/plans", self.payload(c, daily_target=5000, po_number="PO-T-003"))     # more than line capacity
        self.assertIn("daily_target", {d["field"] for d in r.json["error"]["details"]})
        r = c.post("/plans", self.payload(c, line_id=lines["L-09"], po_number="PO-T-004"))  # inactive line
        self.assertIn("line_id", {d["field"] for d in r.json["error"]["details"]})
        r = c.post("/plans", self.payload(c, po_number="PO-24101", style_id=styles["HM-TS-2041"]["id"], buyer_id=styles["HM-TS-2041"]["buyer_id"]))
        self.assertIn("already exists", r.error)                          # duplicate PO + style

    def test_capacity_conflict_on_create(self):
        c = self.planner()
        lines, _ = self.ids(c)
        # L-08 (800/day) is already loaded with 800/day from today -> anything extra must be refused
        r = c.post("/plans", self.payload(c, line_id=lines["L-08"], daily_target=100, start_date=self.days(2), end_date=self.days(8), po_number="PO-T-005"))
        self.assertEqual(r.status, 409)
        self.assertIn("capacity", r.error)
        self.assertTrue(r.json["error"]["details"])
        self.assertIsNone(self.q("SELECT id FROM gf_production_plans WHERE po_number = %s", ["PO-T-005"]) or None)

    def test_warning_when_planned_after_delivery(self):
        c = self.planner()
        r = c.post("/plans", self.payload(c, po_number="PO-T-006", delivery_date=self.days(65)))
        self.assertEqual(r.status, 201)
        self.assertEqual(r.json["plan"]["status"], "Delayed")
        self.assertTrue(any("delivery" in w for w in r.json["warnings"]))

    # ---- drag-and-drop move
    def test_move_between_lines(self):
        c = self.planner()
        lines, _ = self.ids(c)
        p = self.plan(c, "PO-24160")                                    # L-05, starts in 9 days, 900/day
        r = c.post(f"/plans/{p['id']}/move", {"line_id": lines["L-06"], "start_date": p["start_date"]})
        self.assertEqual(r.status, 200, r.error)
        self.assertEqual(r.json["plan"]["line_code"], "L-06")
        self.assertEqual(self.plan(c, "PO-24160")["line_code"], "L-06")  # saved in the database

    def test_move_to_new_dates_keeps_duration(self):
        c = self.planner()
        p = self.plan(c, "PO-24150")                                    # L-04, +10 .. +24
        from datetime import date
        old_len = (date.fromisoformat(p["end_date"]) - date.fromisoformat(p["start_date"])).days
        r = c.post(f"/plans/{p['id']}/move", {"line_id": p["line_id"], "start_date": self.days(30)})
        self.assertEqual(r.status, 200, r.error)
        q = r.json["plan"]
        self.assertEqual((date.fromisoformat(q["end_date"]) - date.fromisoformat(q["start_date"])).days, old_len)
        self.assertEqual(q["start_date"], self.days(30))

    def test_move_rejected_for_capacity_conflict(self):
        c = self.planner()
        lines, _ = self.ids(c)
        p = self.plan(c, "PO-24140")                                    # L-03, 1000/day from +1
        r = c.post(f"/plans/{p['id']}/move", {"line_id": lines["L-04"], "start_date": p["start_date"]})
        self.assertEqual(r.status, 409)                                 # L-04 is full until +7
        self.assertEqual(self.plan(c, "PO-24140")["line_code"], "L-03")  # nothing was changed

    def test_move_rejected_when_target_exceeds_capacity(self):
        c = self.planner()
        lines, _ = self.ids(c)
        p = self.plan(c, "PO-24170")                                    # 1500/day
        r = c.post(f"/plans/{p['id']}/move", {"line_id": lines["L-08"], "start_date": p["start_date"]})
        self.assertEqual(r.status, 409)

    def test_move_rejected_for_inactive_line_completed_plan_and_recorded_production(self):
        c = self.planner()
        lines, _ = self.ids(c)
        p = self.plan(c, "PO-24160")
        self.assertEqual(c.post(f"/plans/{p['id']}/move", {"line_id": lines["L-09"], "start_date": p["start_date"]}).status, 409)
        done = self.plan(c, "PO-24101")
        self.assertEqual(done["status"], "Completed")
        self.assertEqual(c.post(f"/plans/{done['id']}/move", {"line_id": done["line_id"], "start_date": self.days(40)}).status, 409)
        running = self.plan(c, "PO-24118")                              # has production records since its start
        r = c.post(f"/plans/{running['id']}/move", {"line_id": running["line_id"], "start_date": self.days(3)})
        self.assertEqual(r.status, 409)
        self.assertIn("already recorded", r.error)

    def test_viewer_cannot_move(self):
        v, c = self.viewer(), self.planner()
        p = self.plan(c, "PO-24160")
        self.assertEqual(v.post(f"/plans/{p['id']}/move", {"line_id": p["line_id"], "start_date": self.days(40)}).status, 403)

    def test_cannot_delete_plan_with_production_records(self):
        c = self.planner()
        r = c.delete(f"/plans/{self.plan(c, 'PO-24118')['id']}")
        self.assertEqual(r.status, 409)

    def test_cannot_lower_quantity_below_produced(self):
        c = self.planner()
        p = self.plan(c, "PO-24118")
        data = {k: p[k] for k in ("buyer_id", "style_id", "po_number", "line_id", "daily_target", "start_date", "end_date", "delivery_date")}
        r = c.put(f"/plans/{p['id']}", {**data, "order_qty": 100})
        self.assertEqual(r.status, 422)

    def test_line_monitor(self):
        r = self.planner().get("/lines/monitor")
        self.assertEqual(r.status, 200)
        l8 = next(l for l in r.json["lines"] if l["code"] == "L-08")
        self.assertEqual(l8["daily_capacity"], 800)
        self.assertTrue(l8["plans"])


if __name__ == "__main__":
    import unittest
    unittest.main()
