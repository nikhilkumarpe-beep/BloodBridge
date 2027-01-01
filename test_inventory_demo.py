import re
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from pathlib import Path

from inventory_demo import create_demo, move


class StockTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.client = create_demo(self.path).test_client()

    def record(self, key, units, expiry="", day="2026-02-01"):
        with closing(sqlite3.connect(self.path)) as db:
            return move(
                db,
                key,
                "receive" if expiry else "issue",
                "O+",
                units,
                expiry,
                date.fromisoformat(day),
            )

    def balances(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [r[0] for r in db.execute("SELECT units FROM lots ORDER BY id")]

    def test_expiry_order_and_exclusion(self):
        self.record("a", 4, "2026-02-10")
        self.record("b", 2, "2026-02-01")
        self.record("c", 3, "2026-02-05")
        self.record("d", 4, day="2026-02-02")
        self.assertEqual(self.balances(), [3, 2, 0])

    def test_shortage_rolls_back(self):
        self.record("a", 2, "2026-02-01")
        with self.assertRaises(ValueError):
            self.record("b", 3)
        self.assertEqual(self.balances(), [2])

    def test_concurrent_issue(self):
        self.record("a", 5, "2026-02-01")
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(self.record, key, 4) for key in ("b", "c")]
        self.assertEqual(sum(isinstance(j.exception(), ValueError) for j in jobs), 1)
        self.assertEqual(self.balances(), [1])

    def test_form_and_replay(self):
        self.assertEqual(self.client.post("/").status_code, 400)
        html = self.client.get("/").get_data(as_text=True)
        data = dict(re.findall(r'name="(csrf|operation)" value="([^"]+)"', html))
        data.update(action="receive", blood="O+", units="2", expiry="2099-10-10")
        for message in [b"Recorded 2 units", b"Already recorded"]:
            response = self.client.post("/", data=data, follow_redirects=True)
            self.assertIn(message, response.data)
        self.assertEqual(self.balances(), [2])

    def test_invalid_receipts(self):
        for units, expiry in [
            (0, "2026-02-10"),
            (501, "2026-02-10"),
            (1, "2026-01-31"),
        ]:
            with self.assertRaises(ValueError):
                self.record("a", units, expiry)
        self.assertEqual(self.balances(), [])

    def test_replay_must_match_original_transaction(self):
        self.record("receipt", 4, "2026-02-10")
        self.assertIn("Already recorded", self.record("receipt", 4, "2026-02-10", day="2026-02-11"))
        for units, expiry in ((3, "2026-02-10"), (4, "2026-02-12"), (4, "")):
            with self.assertRaisesRegex(ValueError, "Transaction ID already used"):
                self.record("receipt", units, expiry)
        self.record("second", 2, "2026-02-09")
        self.record("issue", 3)
        self.assertIn("Already recorded", self.record("issue", 3))
        with self.assertRaisesRegex(ValueError, "Transaction ID already used"):
            self.record("issue", 2)
        with closing(sqlite3.connect(self.path)) as db:
            with self.assertRaisesRegex(ValueError, "Transaction ID already used"):
                move(db, "receipt", "receive", "A+", 4, "2026-02-10", date(2026, 2, 1))
        self.assertEqual(self.balances(), [3, 0])

    def test_non_integer_stock_quantities_are_rejected(self):
        for units in (1.5, 2.0, True):
            with self.subTest(units=units), self.assertRaises(ValueError):
                self.record("fractional", units, "2026-02-10")
        self.assertEqual(self.balances(), [])
