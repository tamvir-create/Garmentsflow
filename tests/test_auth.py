from tests.base import ApiTestCase, Client


class AuthTests(ApiTestCase):
    def test_login_logout_and_me(self):
        c = Client(self.db)
        self.assertEqual(c.get("/auth/me").status, 401)                      # not signed in
        r = c.post("/auth/login", {"username": "admin", "password": "Admin@12345"})
        self.assertEqual(r.status, 200)
        self.assertEqual(r.json["user"]["role"], "admin")
        self.assertNotIn("password_hash", r.json["user"])
        me = c.get("/auth/me")
        self.assertEqual(me.status, 200)
        self.assertEqual(me.json["user"]["username"], "admin")
        self.assertEqual(c.post("/auth/logout").status, 200)
        self.assertEqual(c.get("/auth/me").status, 401)                      # session is gone

    def test_wrong_credentials_rejected_with_same_message(self):
        c = Client(self.db)
        a = c.post("/auth/login", {"username": "admin", "password": "wrong"})
        b = c.post("/auth/login", {"username": "nobody", "password": "wrong"})
        self.assertEqual((a.status, b.status), (401, 401))
        self.assertEqual(a.error, b.error)                                   # does not reveal which usernames exist

    def test_session_token_is_stored_hashed(self):
        c = self.admin()
        token = c.cookies["gf_session"]
        for row in self.q("SELECT token_hash FROM gf_sessions"):
            self.assertNotEqual(row["token_hash"], token)
            self.assertEqual(len(row["token_hash"]), 64)

    def test_csrf_header_required_for_changes(self):
        c = self.admin()
        r = c.request("POST", "/plans", json_body={}, csrf=False)
        self.assertEqual(r.status, 403)

    def test_requests_need_a_session(self):
        c = Client(self.db)
        for path in ("/plans", "/planning/board", "/meta", "/admin/stats", "/reports/daily"):
            self.assertEqual(c.get(path).status, 401, path)
        self.assertEqual(c.get("/health").status, 200)                       # health is public

    def test_role_based_access(self):
        viewer, planner, admin = self.viewer(), self.planner(), self.admin()
        self.assertEqual(viewer.get("/planning/board", date_from=self.days(0), date_to=self.days(13)).status, 200)
        self.assertEqual(viewer.post("/plans", {}).status, 403)              # viewers are read-only
        self.assertEqual(viewer.post("/production/daily", {}).status, 403)
        self.assertEqual(planner.get("/admin/stats").status, 403)            # planners cannot use the admin panel
        self.assertEqual(planner.post("/masters/buyers", {"name": "X"}).status, 403)
        self.assertEqual(admin.get("/admin/stats").status, 200)

    def test_password_change(self):
        admin = self.admin()
        r = admin.post("/admin/users", {"username": "pwuser", "full_name": "Pw User", "email": "pw@example.com",
                                        "role": "planner", "password": "Start1234", "is_active": True})
        self.assertEqual(r.status, 201, r.error)
        c = Client(self.db)
        c.login("pwuser", "Start1234")
        self.assertTrue(c.get("/auth/me").json["user"]["must_change_password"])
        self.assertEqual(c.post("/auth/change-password", {"current_password": "bad", "new_password": "Newpass123"}).status, 422)
        self.assertEqual(c.post("/auth/change-password", {"current_password": "Start1234", "new_password": "short"}).status, 422)
        self.assertEqual(c.post("/auth/change-password", {"current_password": "Start1234", "new_password": "Newpass123"}).status, 200)
        self.assertFalse(c.get("/auth/me").json["user"]["must_change_password"])
        c2 = Client(self.db)
        self.assertEqual(c2.post("/auth/login", {"username": "pwuser", "password": "Start1234"}).status, 401)
        self.assertEqual(c2.post("/auth/login", {"username": "pwuser", "password": "Newpass123"}).status, 200)

    def test_account_locks_after_repeated_failures(self):
        admin = self.admin()
        admin.post("/admin/users", {"username": "locky", "full_name": "Lock Test", "role": "viewer", "password": "Lockme123", "is_active": True})
        c = Client(self.db)
        for _ in range(5):
            self.assertEqual(c.post("/auth/login", {"username": "locky", "password": "nope"}).status, 401)
        r = c.post("/auth/login", {"username": "locky", "password": "Lockme123"})   # correct password, but locked
        self.assertEqual(r.status, 401)
        self.assertIn("locked", r.error.lower())

    def test_disabled_user_cannot_login_and_session_ends(self):
        admin = self.admin()
        uid = admin.post("/admin/users", {"username": "gone", "full_name": "Gone", "role": "viewer", "password": "Gone12345", "is_active": True}).json["row"]["id"]
        c = Client(self.db)
        c.login("gone", "Gone12345")
        admin.put(f"/admin/users/{uid}", {"full_name": "Gone", "role": "viewer", "is_active": False})
        self.assertEqual(c.get("/auth/me").status, 401)
        self.assertEqual(Client(self.db).post("/auth/login", {"username": "gone", "password": "Gone12345"}).status, 401)


if __name__ == "__main__":
    import unittest
    unittest.main()
