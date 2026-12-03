import datetime
import unittest

from fbwms import gs1
from fbwms.errors import InputError


class DatesTest(unittest.TestCase):
    def test_yymmdd(self):
        self.assertEqual(gs1.parse_date("260930"), datetime.date(2026, 9, 30))

    def test_day_00_is_last_day(self):
        self.assertEqual(gs1.parse_date("261100"), datetime.date(2026, 11, 30))
        self.assertEqual(gs1.parse_date("280200"), datetime.date(2028, 2, 29))  # leap year
        self.assertEqual(gs1.parse_date("270200"), datetime.date(2027, 2, 28))

    def test_bad_month_or_day(self):
        for bad in ("261301", "260001", "260231", "26093"):
            with self.assertRaises(InputError) as cm:
                gs1.parse_date(bad)
            self.assertEqual(cm.exception.code, "EXP001")

    def test_year_range(self):
        self.assertEqual(gs1.parse_date("000101").year, 2000)
        self.assertEqual(gs1.parse_date("991231").year, 2099)


if __name__ == "__main__":
    unittest.main()
