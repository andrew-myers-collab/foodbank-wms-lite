import unittest

from fbwms import gs1
from fbwms.errors import InputError


class GtinTest(unittest.TestCase):
    def test_check_digit(self):
        self.assertEqual(gs1.check_digit("0001234567890"), 5)  # 00012345678905
        self.assertEqual(gs1.check_digit("629104150021"), 3)  # 6291041500213
        self.assertEqual(gs1.check_digit("9638507"), 4)  # GTIN-8 96385074

    def test_length_errors(self):
        for bad in ("1234567", "12345678901", "123456789012345", "12a45670"):
            with self.assertRaises(InputError) as cm:
                gs1.validate_gtin(bad)
            self.assertEqual(cm.exception.code, "GTIN001")
            self.assertEqual(cm.exception.message, gs1.BAD_CODE)

    def test_wrong_digit(self):
        with self.assertRaises(InputError) as cm:
            gs1.parse_scan("00012345678906")
        self.assertEqual(cm.exception.code, "GTIN002")
        self.assertIn("not valid", cm.exception.message)

    def test_pad_to_14(self):
        self.assertEqual(gs1.normalize("96385074"), "00000096385074")
        self.assertEqual(gs1.normalize("6291041500213"), "06291041500213")

    def test_upc12_equals_gtin14(self):
        self.assertEqual(gs1.normalize("012345678905"), gs1.normalize("00012345678905"))
        self.assertEqual(gs1.parse_scan("012345678905")["gtin"],
                         gs1.parse_scan("(01)00012345678905")["gtin"])

    def test_bracket_parse(self):
        r = gs1.parse_scan("(01)00012345678905(17)271130(10)L42")
        self.assertEqual(r["gtin"], "00012345678905")
        self.assertEqual(r["lot"], "L42")
        self.assertEqual(str(r["expiry"]), "2027-11-30")

    def test_fnc1_raw_parse(self):
        raw = "]C1" + "0100012345678905" + "10L42" + gs1.FNC1 + "15270100"
        r = gs1.parse_scan(raw)
        self.assertEqual((r["gtin"], r["lot"], str(r["best_before"])),
                         ("00012345678905", "L42", "2027-01-31"))
        pipe = gs1.parse_scan("010001234567890510AB|17260615")
        self.assertEqual((pipe["lot"], str(pipe["expiry"])), ("AB", "2026-06-15"))


if __name__ == "__main__":
    unittest.main()
