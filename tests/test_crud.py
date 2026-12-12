from tests.base import ApiTestCase, Client


class MasterDataTests(ApiTestCase):
    def test_buyer_crud(self):
        a = self.admin()
        r = a.post("/masters/buyers", {"name": "Test Buyer", "country": "France", "contact_email": "buy@example.com", "is_active": True})
        self.assertEqual(r.status, 201, r.error)
        bid = r.json["row"]["id"]
        self.assertEqual(a.post("/masters/buyers", {"name": "test buyer"}).status, 422)        # duplicate (case-insensitive)
        self.assertEqual(a.post("/masters/buyers", {"name": ""}).status, 422)                 # required
        self.assertEqual(a.post("/masters/buyers", {"name": "Bad Mail", "contact_email": "nope"}).status, 422)
        r = a.put(f"/masters/buyers/{bid}", {"name": "Test Buyer 2", "country": "Italy", "is_active": False})
        self.assertEqual(r.json["row"]["name"], "Test Buyer 2")
        self.assertFalse(r.json["row"]["is_active"])
        self.assertIn("Test Buyer 2", [b["name"] for b in a.get("/masters/buyers").json["rows"]])
        self.assertEqual(a.delete(f"/masters/buyers/{bid}").status, 200)
        self.assertEqual(a.delete(f"/masters/buyers/{bid}").status, 404)

    def test_cannot_delete_buyer_in_use(self):
        a = self.admin()
        buyer = next(b for b in a.get("/masters/buyers").json["rows"] if b["name"] == "H&M")
        r = a.delete(f"/masters/buyers/{buyer['id']}")
        self.assertEqual(r.status, 409)
        self.assertIn("Deactivate", r.error)

    def test_style_crud(self):
        a = self.admin()
        buyer = a.get("/masters/buyers").json["rows"][0]
        r = a.post("/masters/styles", {"style_no": "TST-001", "description": "Test", "buyer_id": buyer["id"], "is_active": True})
        self.assertEqual(r.status, 201, r.error)
        sid = r.json["row"]["id"]
        self.assertEqual(r.json["row"]["buyer_name"], buyer["name"])
        self.assertEqual(a.post("/masters/styles", {"style_no": "TST-001", "buyer_id": buyer["id"]}).status, 422)
        self.assertEqual(a.post("/masters/styles", {"style_no": "TST-002", "buyer_id": 99999}).status, 422)
        self.assertEqual(a.delete(f"/masters/styles/{sid}").status, 200)

    def test_line_crud_and_capacity_protection(self):
        p = self.planner()                                     # planners may manage lines
        r = p.post("/masters/lines", {"code": "L-T1", "name": "Test Line", "daily_capacity": 700, "is_active": True, "sort_order": 50})
        self.assertEqual(r.status, 201, r.error)
        lid = r.json["row"]["id"]
        self.assertEqual(p.post("/masters/lines", {"code": "L-T2", "name": "Bad", "daily_capacity": 0}).status, 422)
        self.assertEqual(p.post("/masters/lines", {"code": "L-T3", "name": "Bad", "daily_capacity": "abc"}).status, 422)
        self.assertEqual(p.put(f"/masters/lines/{lid}", {"code": "L-T1", "name": "Renamed", "daily_capacity": 900, "is_active": True}).json["row"]["daily_capacity"], 900)
        l8 = next(l for l in p.get("/masters/lines").json["rows"] if l["code"] == "L-08")
        r = p.put(f"/masters/lines/{l8['id']}", {"code": "L-08", "name": l8["name"], "daily_capacity": 500, "is_active": True})
        self.assertEqual(r.status, 422)                        # 800 pcs/day already planned on L-08
        self.assertIn("below the load", r.error)
        self.assertEqual(p.delete(f"/masters/lines/{lid}").status, 200)

    def test_line_style_assignment(self):
        p = self.planner()
        line = next(l for l in p.get("/masters/lines").json["rows"] if l["code"] == "L-05")
        styles = [s["id"] for s in p.get("/masters/styles").json["rows"]][:3]
        r = p.put(f"/lines/{line['id']}/styles", {"style_ids": styles})
        self.assertEqual(sorted(r.json["style_ids"]), sorted(styles))
        mon = next(l for l in p.get("/lines/monitor").json["lines"] if l["id"] == line["id"])
        self.assertEqual(sorted(mon["style_ids"]), sorted(styles))
        self.assertEqual(p.put(f"/lines/{line['id']}/styles", {"style_ids": [99999]}).status, 422)

    def test_holiday_crud_affects_calendar(self):
        a = self.admin()
        day = self.days(3)
        r = a.post("/masters/holidays", {"holiday_date": day, "name": "Test holiday"})
        self.assertEqual(r.status, 201, r.error)
        board = a.get("/planning/board", date_from=day, date_to=day).json
        self.assertEqual(board["days"][0]["reason"], "Test holiday")
        self.assertTrue(board["days"][0]["is_off"])
        self.assertEqual(a.post("/masters/holidays", {"holiday_date": day, "name": "dup"}).status, 422)
        self.assertEqual(a.delete(f"/masters/holidays/{r.json['row']['id']}").status, 200)

    def test_unknown_master_type(self):
        self.assertEqual(self.admin().get("/masters/nothing").status, 404)


class UserAndSettingsTests(ApiTestCase):
    def test_user_crud_and_protections(self):
        a = self.admin()
        r = a.post("/admin/users", {"username": "newbie", "full_name": "New Bie", "email": "n@example.com", "role": "viewer", "password": "Newbie123", "is_active": True})
        self.assertEqual(r.status, 201, r.error)
        uid = r.json["row"]["id"]
        self.assertNotIn("password_hash", r.json["row"])
        self.assertEqual(a.post("/admin/users", {"username": "NEWBIE", "full_name": "x", "role": "viewer", "password": "Newbie123"}).status, 422)
        self.assertEqual(a.post("/admin/users", {"username": "weak1", "full_name": "x", "role": "viewer", "password": "weak"}).status, 422)
        self.assertEqual(a.post("/admin/users", {"username": "badrole", "full_name": "x", "role": "root", "password": "Newbie123"}).status, 422)
        r = a.put(f"/admin/users/{uid}", {"full_name": "New Bie", "email": "n@example.com", "role": "planner", "is_active": True})
        self.assertEqual(r.json["row"]["role"], "planner")
        # admin password reset -> user can sign in with the new password
        self.assertEqual(a.post(f"/admin/users/{uid}/reset-password", {"password": "Reset12345"}).status, 200)
        self.assertEqual(Client(self.db).post("/auth/login", {"username": "newbie", "password": "Reset12345"}).status, 200)
        self.assertEqual(a.delete(f"/admin/users/{uid}").status, 200)
        me = a.get("/auth/me").json["user"]["id"]
        self.assertEqual(a.delete(f"/admin/users/{me}").status, 409)                      # cannot delete yourself
        self.assertEqual(a.put(f"/admin/users/{me}", {"full_name": "A", "role": "viewer", "is_active": True}).status, 409)

    def test_settings(self):
        a = self.admin()
        s = a.get("/admin/settings").json["settings"]
        self.assertEqual(s["weekly_off_days"], "4")
        self.assertEqual(a.put("/admin/settings", {"weekly_off_days": "9"}).status, 422)
        self.assertEqual(a.put("/admin/settings", {"alert_delivery_days": "abc"}).status, 422)
        r = a.put("/admin/settings", {"weekly_off_days": "5,6", "company_name": "ACME Garments"})
        self.assertEqual(r.json["settings"]["weekly_off_days"], "5,6")
        self.assertEqual(a.get("/auth/me").json["company_name"], "ACME Garments")
        board = a.get("/planning/board", date_from=self.days(0), date_to=self.days(6)).json
        from datetime import date
        for d in board["days"]:
            weekday, holiday = date.fromisoformat(d["date"]).weekday(), d["reason"] not in (None, "Weekly off day")
            if holiday:
                continue
            self.assertEqual(d["is_off"], weekday in (5, 6), d["date"])      # Sat/Sun are now the days off
        a.put("/admin/settings", {"weekly_off_days": "4", "company_name": "Garment Flow Demo Factory"})

    def test_admin_stats_and_database_tools(self):
        a = self.admin()
        st = a.get("/admin/stats").json
        self.assertEqual(st["total_users"], self.q("SELECT COUNT(*) AS n FROM gf_users")[0]["n"])
        self.assertEqual(st["total_lines"], self.q("SELECT COUNT(*) AS n FROM gf_production_lines")[0]["n"])
        self.assertEqual(st["total_buyers"], 6)
        self.assertEqual(st["active_styles"], 10)
        info = a.get("/admin/db").json
        self.assertTrue(any(t["table"] == "gf_production_plans" and t["rows"] == 17 for t in info["tables"]))
        self.assertEqual([m["version"] for m in info["migrations"]], [1, 2])
        backup = a.get("/admin/db/backup")
        self.assertEqual(backup.status, 200)
        self.assertTrue(backup.content.startswith(b"PK"))                                  # a real .xlsx (zip) file
        import io, openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(backup.content))
        self.assertIn("production_plans", wb.sheetnames)
        self.assertNotIn("password_hash", [c.value for c in wb["users"][1]])               # hashes are never exported
        self.assertEqual(a.post("/admin/db/seed").status, 200)


if __name__ == "__main__":
    import unittest
    unittest.main()
