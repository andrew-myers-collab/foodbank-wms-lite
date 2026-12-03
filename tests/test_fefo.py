import datetime
import random
import unittest

from fbwms import fefo

T = datetime.date(2026, 6, 1)


def lot(lot_id, exp, rec="2026-01-01", code="A", qty=10):
    return {"lot_id": lot_id, "lot_code": code, "expiry_date": exp, "received_date": rec,
            "qty_on_hand": qty, "status": "ok"}


def order(lots):
    return [l["lot_id"] for l in sorted(lots, key=fefo.fefo_key)]


class FefoTest(unittest.TestCase):
    def test_order_by_expiry(self):
        self.assertEqual(order([lot(1, "2026-09-01"), lot(2, "2026-07-01"), lot(3, "2026-08-01")]),
                         [2, 3, 1])

    def test_no_expiry_last(self):
        self.assertEqual(order([lot(1, None), lot(2, "2099-12-31")]), [2, 1])

    def test_tie_by_received_date(self):
        self.assertEqual(order([lot(1, "2027-01-31", "2026-04-01", "A"),
                                lot(2, "2027-01-31", "2026-03-01", "Z")]), [2, 1])

    def test_tie_by_lot_code(self):
        self.assertEqual(order([lot(1, "2027-01-31", code="B"), lot(2, "2027-01-31", code="A")]),
                         [2, 1])

    def test_tie_by_lot_id(self):
        self.assertEqual(order([lot(9, "2027-01-31"), lot(4, "2027-01-31")]), [4, 9])

    def test_expired_skipped(self):
        takes, short = fefo.allocate([lot(1, "2026-05-31"), lot(2, "2026-06-30")], 5, T)
        self.assertEqual([(l["lot_id"], q) for l, q in takes], [(2, 5)])
        self.assertEqual(short, 0)
        self.assertFalse(fefo.is_eligible(lot(1, "2026-05-31"), T, min_days=0))

    def test_min_days_edge(self):
        l = lot(1, "2026-06-08")  # 7 days left
        self.assertTrue(fefo.is_eligible(l, T, min_days=7))
        self.assertFalse(fefo.is_eligible(l, T, min_days=8))
        self.assertTrue(fefo.is_eligible(lot(2, None), T, min_days=999))

    def test_expiry_today(self):
        l = lot(1, "2026-06-01")
        self.assertTrue(fefo.is_eligible(l, T, 0))
        self.assertFalse(fefo.is_eligible(l, T, 1))

    def test_allocation_never_skips_earlier_lot(self):
        rng = random.Random(2026)
        for _ in range(200):
            lots = []
            for i in range(rng.randint(1, 8)):
                exp = None if rng.random() < 0.15 else (
                    T + datetime.timedelta(days=rng.randint(-10, 60))).isoformat()
                rec = (T - datetime.timedelta(days=rng.randint(0, 5))).isoformat()
                lots.append(lot(i + 1, exp, rec, rng.choice("ABC"), rng.randint(0, 15)))
            want = rng.randint(1, 60)
            min_days = rng.choice([0, 0, 3, 10])
            takes, short = fefo.allocate(lots, want, T, min_days)
            eligible = sorted((l for l in lots if fefo.is_eligible(l, T, min_days)),
                              key=fefo.fefo_key)
            used = [l["lot_id"] for l, _ in takes]
            # takes are a prefix of the eligible FEFO list
            self.assertEqual(used, [l["lot_id"] for l in eligible[:len(used)]])
            # every lot before the last one used is emptied
            for l, q in takes[:-1]:
                self.assertEqual(q, l["qty_on_hand"])
            self.assertEqual(sum(q for _, q in takes) + short, want)
            if short:
                self.assertEqual(len(takes), len(eligible))


if __name__ == "__main__":
    unittest.main()
