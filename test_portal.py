import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from run import create_app, connect, now


class PortalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.app = create_app(self.path, True)
        self.app.testing = True
        self.donor = self.client("donor")
        self.staff = self.client("staff")
        self.day = str(now().date() + timedelta(days=1))
        self.slot = self.day + " 09:00"

    def client(self, role):
        c = self.app.test_client()
        c.get("/")
        self.post(c, role, "/account", name=role, password="Practice_pass12")
        return c

    def post(self, c, action, url="/change", **data):
        with c.session_transaction() as s:
            csrf = s["csrf"]
        return c.post(
            url, data=dict(action=action, csrf=csrf, **data), follow_redirects=True
        )

    def sql(self, q):
        with closing(connect(self.path)) as db:
            return db.execute(q).fetchone()[0]

    def test_protection(self):
        self.assertEqual(self.donor.get("/?page=desk").status_code, 403)
        self.assertEqual(
            self.donor.post("/change", data={"action": "approve"}).status_code, 400
        )
        self.assertEqual(self.post(self.donor, "receive").status_code, 403)
        self.assertEqual(self.post(self.donor, "close", id=1).status_code, 403)
        self.assertEqual(self.post(self.donor, "approve", id=1).status_code, 403)

    def test_request_review_booking_close(self):
        self.post(
            self.donor,
            "request",
            token="once",
            blood="AB+",
            area="Hebbal",
            due=self.day,
            units=3,
        )
        self.assertEqual(self.sql("select status from appeals where id=7"), "Pending")
        self.post(self.donor, "book", id=7, slot=self.slot)
        self.assertEqual(self.sql("select count(*) from visits"), 0)
        self.post(self.staff, "approve", id=7)
        self.assertIn(b'data-blood="AB+"', self.donor.get("/").data)
        self.post(self.donor, "book", id=7, slot=self.slot)
        self.post(self.donor, "close", id=7)
        self.assertEqual(self.sql("select state from visits"), "Cancelled")
        self.assertNotIn(b'data-blood="AB+"', self.donor.get("/").data)

    def test_booking_race(self):
        def book(_):
            self.post(self.client("donor"), "book", id=1, slot=self.slot)

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(book, range(6)))
        self.assertEqual(self.sql("select count(*) from visits"), 1)
        self.post(self.donor, "cancel", id=1)
        self.assertEqual(self.sql("select state from visits"), "Cancelled")

    def test_capacity(self):
        for i in range(4):
            c = self.app.test_client()
            c.get("/")
            self.post(
                c, "register", "/account", name=f"user{i}", password="sample_only_12"
            )
            self.post(c, "book", id=1, slot=self.slot)
        self.assertEqual(self.sql("select count(*) from visits"), 3)
        self.assertNotIn(b"user0", self.donor.get("/").data)
        self.assertNotIn(b"user0", self.donor.get("/?page=activity").data)

    def test_time_and_completion(self):
        self.post(self.donor, "book", id=1, slot=self.day + " 22:00")
        self.assertEqual(self.sql("select count(*) from visits"), 0)
        self.post(self.donor, "book", id=1, slot=self.slot)
        self.post(self.staff, "complete", id=1)
        self.assertEqual(self.sql("select state from visits"), "Booked")
        with patch("run.now", return_value=now() + timedelta(days=3)):
            self.post(self.staff, "complete", id=1)
            self.assertEqual(self.sql("select state from visits"), "Attended")
            self.assertNotIn(b'data-blood="O-"', self.donor.get("/").data)
        self.assertEqual(self.sql("select count(*) from lots"), 0)

    def test_ledger(self):
        for _ in range(2):
            response = self.post(
                self.staff,
                "receive",
                blood="O+",
                units=4,
                expiry=self.day,
                token="test",
                desk=1,
            )
            self.assertEqual(response.status_code, 200)
        self.post(self.staff, "issue", blood="O+", units=5, token="other", desk=1)
        self.assertEqual(self.sql("select units from lots"), 4)

    def test_team(self):
        with patch.dict(
            os.environ, BRIDGE_SECRET="s" * 48, BRIDGE_STAFF_PASSWORD="local_test_pass"
        ):
            with self.assertRaises(RuntimeError):
                create_app(self.path, False)
            team = create_app(self.path.with_name("team.db"), False)
            c = team.test_client()
            c.get("/", base_url="https://localhost")
            self.post(c, "staff", "/account")
            self.assertEqual(c.get("/?page=desk").status_code, 403)
            self.post(
                c, "login", "/account", name="coordinator", password="local_test_pass"
            )
            self.assertEqual(c.get("/?page=desk").status_code, 200)
