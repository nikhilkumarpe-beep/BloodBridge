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

    def test_pause_rechecks_stale_form_and_keeps_existing_visits(self):
        data = dict(area="Jayanagar", day=self.day, hour="09:00")
        self.assertEqual(self.post(self.donor, "pause", **data).status_code, 403)
        self.post(self.donor, "book", id=1, slot=self.slot)
        self.post(self.staff, "pause", desk=1, **data)
        self.assertIn(self.slot.encode(), self.donor.get("/").data)
        self.assertEqual(self.sql("select state from visits"), "Booked")
        self.post(self.donor, "cancel", id=1)
        self.post(self.donor, "book", id=1, slot=self.slot)
        self.assertEqual(self.sql("select count(*) from visits"), 1)
        self.post(self.staff, "resume", id=1)
        self.post(self.donor, "book", id=1, slot=self.slot)
        self.assertEqual(self.sql("select count(*) from visits"), 2)

    def test_logout_revokes_copied_cookie(self):
        old = self.staff.get_cookie("session").value
        self.post(self.staff, "logout", "/account")
        self.staff.set_cookie("session", old)
        self.assertEqual(self.staff.get("/?page=desk").status_code, 403)

    def test_restore_snapshot(self):
        from backup import snapshot

        backup = self.path.with_name("snapshot.db")
        self.post(self.donor, "book", id=1, slot=self.slot)
        snapshot(self.path, backup)
        with self.assertRaises(FileExistsError):
            snapshot(self.path, backup)
        with closing(connect(backup)) as db:
            self.assertEqual(
                db.execute("SELECT state FROM visits").fetchone()[0], "Booked"
            )
            self.assertEqual(db.execute("SELECT count(*) FROM logins").fetchone()[0], 0)
        self.assertEqual(
            create_app(backup, True).test_client().get("/readyz").status_code, 200
        )

    def test_backup_publication_failure_leaves_no_partial_file(self):
        from backup import snapshot

        target = self.path.with_name("failed.db")

        def fail_publish(staged, destination):
            self.assertFalse(destination.exists())
            with closing(connect(staged)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM logins").fetchone()[0], 0)
            raise OSError("destination unavailable")

        with patch("backup.os.link", side_effect=fail_publish):
            with self.assertRaisesRegex(OSError, "destination unavailable"):
                snapshot(self.path, target)
        self.assertFalse(target.exists())
        self.assertFalse(list(target.parent.glob(".snapshot-*")))

    def test_backup_concurrent_writers_never_replace_winner(self):
        from backup import snapshot

        target = self.path.with_name("shared.db")
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(snapshot, self.path, target) for _ in range(2)]
        errors = [job.exception() for job in jobs]
        self.assertEqual(errors.count(None), 1)
        self.assertEqual(sum(isinstance(e, FileExistsError) for e in errors), 1)
        with closing(connect(target)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_health_no_session(self):
        for endpoint in ("/healthz", "/readyz"):
            r = self.app.test_client().get(endpoint)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("Set-Cookie", r.headers)

    def test_competing_users_last_seat(self):
        clients = []
        for i in range(8):
            c = self.app.test_client()
            c.get("/")
            self.post(
                c,
                "register",
                "/account",
                name=f"volunteer{i}",
                password="example_pass_12",
            )
            clients.append(c)
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(
                pool.map(lambda c: self.post(c, "book", id=1, slot=self.slot), clients)
            )
        self.assertTrue(all(r.status_code == 200 for r in responses))
        self.assertEqual(
            self.sql("SELECT COUNT(*) FROM visits WHERE state='Booked'"), 3
        )

    def test_custom_directory_is_locked_to_database(self):
        config = self.path.with_name("centres.json")
        config.write_text('{"South":"Example Centre"}')
        with patch.dict(
            os.environ,
            BRIDGE_SECRET="x" * 48,
            BRIDGE_STAFF_PASSWORD="practice_user_45",
            PULSE_CENTRES=str(config),
        ):
            path = self.path.with_name("custom.db")
            c = create_app(path, False).test_client()
            self.assertIn(b"South", c.get("/").data)
            config.write_text('{"South":"Different Centre"}')
            with self.assertRaises(RuntimeError):
                create_app(path, False)

    def test_reverse_proxy_rejects_missing_client_header(self):
        with patch.dict(
            os.environ,
            BRIDGE_SECRET="x" * 48,
            BRIDGE_STAFF_PASSWORD="practice_user_45",
            PULSE_CADDY="1",
        ):
            c = create_app(self.path.with_name("proxy.db"), False).test_client()
            c.get("/")
            with c.session_transaction() as session:
                form = dict(csrf=session["csrf"], action="login")
            self.assertEqual(c.post("/account", data=form).status_code, 400)
            self.assertEqual(
                c.post(
                    "/account", data=form, headers={"X-Pulse-Client": "192.0.2.5"}
                ).status_code,
                302,
            )
