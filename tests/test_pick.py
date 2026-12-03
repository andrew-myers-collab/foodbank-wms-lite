import datetime
import unittest
from unittest import mock

from fbwms import core, db

T = datetime.date(2026, 6, 1)
BEANS = "012345678905"
RICE = "96385074"


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class PickTest(unittest.TestCase):
    def setUp(self):
        self.conn = c = db.connect(":memory:")
        rec = datetime.date(2026, 5, 1)
        core.receive(c, rec, BEANS, 10, expiry="2026-07-01", lot="B1", location="B-01", name="Beans")
        core.receive(c, rec, BEANS, 10, expiry="2026-08-01", lot="B2", location="A-01")
        core.receive(c, rec, RICE, 5, expiry="2026-12-01", lot="R1", location="C-01", name="Rice")

    def tearDown(self):
        self.conn.close()

    def test_single_lot(self):
        r = core.pick(self.conn, T, "O1", [(BEANS, 4)])
        self.assertEqual([(x["lot_code"], x["qty"]) for x in r["rows"]], [("B1", 4)])
        self.assertTrue(r["saved"])

    def test_split_over_lots(self):
        r = core.pick(self.conn, T, "O1", [(BEANS, 15)])
        self.assertEqual(sorted((x["lot_code"], x["qty"]) for x in r["rows"]),
                         [("B1", 10), ("B2", 5)])

    def test_short_line_nothing_saved(self):
        r = core.pick(self.conn, T, "O1", [(BEANS, 5), (RICE, 9)])
        self.assertEqual(r["short"], [{"item_name": "Rice", "wanted": 9, "have": 5}])
        self.assertFalse(r["saved"])
        self.assertEqual((count(self.conn, "orders"), count(self.conn, "picks")), (0, 0))
        self.assertEqual(count(self.conn, "moves"), 3)  # receipts only
        self.assertIn("is short: Rice, wanted 9, have 5.", "\n".join(core.pick_list_lines(r)))

    def test_allow_short(self):
        r = core.pick(self.conn, T, "O1", [(RICE, 9)], allow_short=True)
        self.assertTrue(r["saved"])
        line = self.conn.execute("SELECT qty_wanted, qty_picked FROM order_lines").fetchone()
        self.assertEqual(tuple(line), (9, 5))
        self.assertEqual(self.conn.execute("SELECT status FROM orders").fetchone()[0], "short")

    def test_walking_order(self):
        r = core.pick(self.conn, T, "O1", [(BEANS, 15), (RICE, 1)])
        self.assertEqual([(x["location"], x["lot_code"]) for x in r["rows"]],
                         [("A-01", "B2"), ("B-01", "B1"), ("C-01", "R1")])
        # allocation is still FEFO: B1 (earlier expiry) was emptied first
        self.assertEqual({x["lot_code"]: x["qty"] for x in r["rows"]}["B1"], 10)

    def test_rollback_on_error(self):
        real = core._move
        calls = []

        def failing(conn, lot_id, delta, kind, ref):
            calls.append(lot_id)
            if len(calls) == 2:
                raise RuntimeError("disk full")
            real(conn, lot_id, delta, kind, ref)

        with mock.patch.object(core, "_move", failing):
            with self.assertRaises(RuntimeError):
                core.pick(self.conn, T, "O1", [(BEANS, 15)])
        self.assertEqual(count(self.conn, "orders"), 0)
        self.assertEqual(count(self.conn, "moves"), 3)
        qty = self.conn.execute("SELECT SUM(qty_on_hand) FROM lots").fetchone()[0]
        self.assertEqual(qty, 25)

    def test_order_saved(self):
        core.pick(self.conn, T, "O1", [(BEANS, 12)])
        self.assertEqual(self.conn.execute("SELECT status FROM orders WHERE order_id='O1'")
                         .fetchone()[0], "picked")
        self.assertEqual(count(self.conn, "picks"), 2)
        deltas = [r[0] for r in self.conn.execute("SELECT delta FROM moves WHERE kind='pick'")]
        self.assertEqual(sorted(deltas), [-10, -2])


if __name__ == "__main__":
    unittest.main()
