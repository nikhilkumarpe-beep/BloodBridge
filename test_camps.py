import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from run import create_app, IST


class CampTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.clock = datetime(2026, 12, 19, 8, tzinfo=IST)
        self.time = patch("run.now", side_effect=lambda: self.clock)
        self.time.start()
        self.addCleanup(self.time.stop)
        self.app = create_app(Path(folder.name) / "campaign.db", True)
        self.app.testing = True
        self.staff = self.client("staff")
        self.donor = self.client("donor")
        self.other = self.client("register")
        self.data = dict(
            name="Campus day", area="Jayanagar", day="2026-12-19", capacity="1"
        )
        self.id = ""
        self.id = self.edit(self.staff, "create", **self.data).json["id"]

    def client(self, role):
        c = self.app.test_client()
        token = c.get("/api/camps").json["csrf"]
        c.post(
            "/account",
            data=dict(csrf=token, action=role, name="other", password="Example123456"),
        )
        return c

    def edit(self, c, action, **values):
        csrf = c.get("/api/camps").json["csrf"]
        return c.post(
            "/api/camps", data=dict(action=action, csrf=csrf, id=self.id, **values)
        )

    def record(self, c):
        return c.get("/api/camps").json["camps"][0]

    def test_move_preserves_ticket_and_rejects_stale_or_wrong_owner(self):
        self.edit(self.donor, "book", slot="09:00")
        ticket = self.record(self.donor)["ticket"]
        args = dict(original="09:00", slot="10:00", code=ticket["code"])
        self.assertEqual(self.edit(self.other, "move", **args).status_code, 409)
        self.assertEqual(self.edit(self.donor, "move", **args).status_code, 200)
        args["slot"] = "11:00"
        self.assertEqual(self.edit(self.donor, "move", **args).status_code, 409)
        self.assertEqual(self.record(self.donor)["ticket"], dict(ticket, slot="10:00"))
        self.assertEqual(self.edit(self.other, "book", slot="09:00").status_code, 200)
        self.clock += timedelta(hours=2)
        args["original"] = "10:00"
        self.assertEqual(self.edit(self.donor, "move", **args).status_code, 409)

    def test_race_to_move_keeps_losing_reservation(self):
        clients = [self.donor, self.other]
        for client, slot in zip(clients, ["09:00", "10:00"]):
            self.edit(client, "book", slot=slot)
        before = [self.record(client)["ticket"] for client in clients]

        def move(i):
            t = before[i]
            return self.edit(clients[i], "move", original=t["slot"],
                             slot="11:00", code=t["code"]).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(move, range(2)))
        self.assertEqual(sorted(results), [200, 409])
        for i, client in enumerate(clients):
            slot = "11:00" if results[i] == 200 else before[i]["slot"]
            self.assertEqual(self.record(client)["ticket"], dict(before[i], slot=slot))

    def test_authorisation_and_validation(self):
        self.assertEqual(self.edit(self.donor, "create", **self.data).status_code, 403)
        self.assertEqual(self.edit(self.donor, "close").status_code, 403)
        self.assertEqual(
            self.edit(self.app.test_client(), "book", slot="09:00").status_code, 403
        )
        self.assertEqual(self.edit(self.staff, "create", **self.data).status_code, 409)
        self.assertEqual(
            self.edit(self.staff, "create", **dict(self.data, capacity=0)).status_code,
            400,
        )
        self.assertEqual(
            self.donor.post("/api/camps", data={"action": "book"}).status_code, 400
        )

    def test_race_and_replay(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(
                pool.map(
                    lambda c: self.edit(c, "book", slot="09:00").status_code,
                    [self.donor, self.other],
                )
            )
        self.assertEqual(sorted(codes), [200, 409])
        self.assertEqual(self.record(self.staff)["counts"]["09:00"], [1, 0])

    def test_ticket_isolation(self):
        self.edit(self.donor, "book", slot="10:00")
        code = self.record(self.donor)["ticket"]["code"]
        self.assertIsNone(self.record(self.other)["ticket"])
        self.assertNotIn(code, self.staff.get("/api/camps").get_data(as_text=True))
        self.assertEqual(self.edit(self.other, "cancel", code=code).status_code, 409)
        self.assertEqual(self.edit(self.donor, "book", slot="11:00").status_code, 409)
        self.assertEqual(self.edit(self.donor, "arrive", code=code).status_code, 403)
        self.assertEqual(self.edit(self.staff, "arrive", code=code).status_code, 200)
        self.assertEqual(self.edit(self.staff, "arrive", code=code).status_code, 409)
        self.assertEqual(self.record(self.staff)["counts"]["10:00"], [1, 1])
        self.assertEqual(self.record(self.other)["counts"]["10:00"], [1, 0])

    def test_cancel_release_and_close(self):
        self.edit(self.donor, "book", slot="10:00")
        code = self.record(self.donor)["ticket"]["code"]
        self.assertEqual(self.edit(self.donor, "cancel", code=code).status_code, 200)
        self.assertEqual(self.edit(self.other, "book", slot="10:00").status_code, 200)
        self.edit(self.staff, "close")
        self.assertEqual(self.edit(self.donor, "book", slot="11:00").status_code, 409)

    def test_expired(self):
        self.clock += timedelta(hours=2)
        self.assertEqual(self.edit(self.donor, "book", slot="09:00").status_code, 409)
        self.assertEqual(self.edit(self.donor, "book", slot="09:30").status_code, 400)

    def test_invite_redirect(self):
        visitor = self.app.test_client()
        csrf = visitor.get("/api/camps").json["csrf"]
        redirect = visitor.post(
            "/account", data=dict(csrf=csrf, action="donor", next="camp-" + self.id)
        )
        self.assertEqual(redirect.location, "/camps.html#" + self.id)

    def test_overview_query_count_and_isolation(self):
        from run import connect

        def read():
            queries = []

            def traced(path):
                connection = connect(path)
                connection.set_trace_callback(queries.append)
                return connection

            with patch("run.connect", side_effect=traced):
                camps = self.donor.get("/api/camps").json["camps"]
            return camps, sum(q.startswith("SELECT") for q in queries)

        self.edit(self.donor, "book", slot="09:00")
        original, before = read()
        for i in range(12):
            data = self.data | {"name": f"Extra camp {i}"}
            self.assertEqual(self.edit(self.staff, "create", **data).status_code, 200)
        records, after = read()
        self.assertEqual(len(records), 13)
        self.assertEqual(before, after)
        self.assertIn(original[0], records)
        self.assertEqual(sum(bool(c["ticket"]) for c in records), 1)
        self.assertEqual(sum(c["counts"]["09:00"][0] for c in records), 1)
