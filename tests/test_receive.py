import datetime
import unittest

from fbwms import core, db
from fbwms.errors import InputError, RuleError

T = datetime.date(2026, 6, 1)
BEANS = "012345678905"


def sums_match(conn):
    bad = conn.execute(
        "SELECT l.lot_id FROM lots l LEFT JOIN moves m ON m.lot_id = l.lot_id "
        "GROUP BY l.lot_id HAVING l.qty_on_hand != COALESCE(SUM(m.delta), 0)").fetchall()
    return not bad


class ReceiveTest(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")

    def tearDown(self):
        self.conn.close()

    def test_rcv001_bad_quantity(self):
        for bad in ("0", "-3", "2.5", "ten", ""):
            with self.assertRaises(InputError) as cm:
                core.receive(self.conn, T, BEANS, bad, name="Beans")
            self.assertEqual(cm.exception.code, "RCV001")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM lots").fetchone()[0], 0)

    def test_rcv002_expired_needs_accept(self):
        with self.assertRaises(RuleError) as cm:
            core.receive(self.conn, T, BEANS, 5, expiry="2026-05-01", name="Beans")
        self.assertEqual(cm.exception.code, "RCV002")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM lots").fetchone()[0], 0)
        res = core.receive(self.conn, T, BEANS, 5, expiry="2026-05-01", name="Beans",
                           accept_expired=True)
        self.assertEqual(res["lot"]["status"], "quarantine")

    def test_rcv003_new_item_needs_name(self):
        with self.assertRaises(InputError) as cm:
            core.receive(self.conn, T, BEANS, 5)
        self.assertEqual(cm.exception.code, "RCV003")

    def test_merge_same_lot(self):
        a = core.receive(self.conn, T, BEANS, 5, expiry="2026-09-30", lot="L1", name="Beans")
        b = core.receive(self.conn, T, "(01)00012345678905(17)260930(10)L1", 7)
        self.assertTrue(b["merged"])
        self.assertEqual(a["lot"]["lot_id"], b["lot"]["lot_id"])
        self.assertEqual(b["lot"]["qty_on_hand"], 12)
        c = core.receive(self.conn, T, BEANS, 1, expiry="2026-10-31", lot="L1")
        self.assertNotEqual(c["lot"]["lot_id"], a["lot"]["lot_id"])

    def test_move_row_written(self):
        res = core.receive(self.conn, T, BEANS, 9, name="Beans", location="a-01")
        moves = self.conn.execute("SELECT lot_id, delta, kind FROM moves").fetchall()
        self.assertEqual([tuple(m) for m in moves], [(res["lot"]["lot_id"], 9, "receive")])
        self.assertEqual(res["lot"]["location"], "A-01")

    def test_quantity_equals_sum_of_moves(self):
        core.receive(self.conn, T, BEANS, 4, expiry="2026-07-01", lot="X", name="Beans")
        core.receive(self.conn, T, BEANS, 6, expiry="2026-07-01", lot="X")
        lot = core.receive(self.conn, T, BEANS, 3, expiry="2026-08-01", lot="Y")["lot"]
        core.adjust(self.conn, lot["lot_id"], 1, "count")
        self.assertTrue(sums_match(self.conn))


if __name__ == "__main__":
    unittest.main()
