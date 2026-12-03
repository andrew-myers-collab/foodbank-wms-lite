import csv
import datetime
import os
import tempfile
import unittest

from fbwms import core, db

T = datetime.date(2026, 6, 1)


class ReportsTest(unittest.TestCase):
    def setUp(self):
        self.conn = c = db.connect(":memory:")
        rec = datetime.date(2026, 1, 1)
        for lot, exp in [("E1", "2026-05-31"), ("D0", "2026-06-01"), ("D30", "2026-07-01"),
                         ("D31", "2026-07-02"), ("NX", None)]:
            core.receive(c, rec, "012345678905", 3, expiry=exp, lot=lot, name="Beans")

    def tearDown(self):
        self.conn.close()

    def test_expiring_window_edges(self):
        self.assertEqual([l["lot_code"] for l in core.expiring(self.conn, T, 30)], ["D0", "D30"])
        self.assertEqual([l["lot_code"] for l in core.expiring(self.conn, T, 0)], ["D0"])

    def test_expired(self):
        self.assertEqual([l["lot_code"] for l in core.expired(self.conn, T)], ["E1"])

    def test_days_left_text(self):
        self.assertEqual(core.days_text(5), "5 days left")
        self.assertEqual(core.days_text(1), "1 day left")
        self.assertEqual(core.days_text(0), "expires today")
        self.assertEqual(core.days_text(-3), "expired 3 days ago")
        self.assertEqual(core.expired(self.conn, T)[0]["days_text"], "expired 1 day ago")

    def test_export_csv_columns(self):
        core.pick(self.conn, T, "ORD-1", [("012345678905", 4)])
        with tempfile.TemporaryDirectory() as d:
            core.export(self.conn, d)
            with open(os.path.join(d, "pick_lists.csv"), newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))
        self.assertEqual(rows[0], ["order_id", "item_name", "lot_code", "expiry_date",
                                   "location", "qty"])
        self.assertEqual(rows[1], ["ORD-1", "Beans", "D0", "2026-06-01", "DOCK", "3"])
        self.assertEqual(rows[2], ["ORD-1", "Beans", "D30", "2026-07-01", "DOCK", "1"])


if __name__ == "__main__":
    unittest.main()
