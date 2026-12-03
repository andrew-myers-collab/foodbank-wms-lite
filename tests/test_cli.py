import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(*args):
    p = subprocess.run([sys.executable, "-m", "fbwms", *args], cwd=ROOT, capture_output=True,
                       text=True, timeout=60)
    return p.returncode, p.stdout, p.stderr


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "c.db")
        self.g = ["--db", self.db, "--today", "2026-06-01"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_exit_0_ok(self):
        code, out, _ = run(*self.g, "receive", "--code", "012345678905", "--qty", "5",
                           "--expiry", "2026-09-30", "--lot", "L-1", "--location", "A-01",
                           "--name", "Demo Beans")
        self.assertEqual(code, 0)
        self.assertIn("Received 5 Demo Beans, Sep 30, 2026, shelf A-01.", out)
        code, out, _ = run(*self.g, "pick", "--order", "O1", "--line", "012345678905=2")
        self.assertEqual(code, 0)
        self.assertIn("take 2", out)
        for cmd in (["stock"], ["expiring", "--days", "200"], ["expired"],
                    ["export", "--out", self.tmp.name]):
            self.assertEqual(run(*self.g, *cmd)[0], 0, cmd)

    def test_exit_1_rule_and_2_bad_input(self):
        run(*self.g, "receive", "--code", "012345678905", "--qty", "5", "--name", "Demo Beans")
        code, out, err = run(*self.g, "pick", "--order", "O1", "--line", "012345678905=9")
        self.assertEqual(code, 1)
        self.assertIn("wanted 9, have 5", out)
        cases = [
            ["receive", "--code", "012345678906", "--qty", "1"],  # wrong check digit
            ["receive", "--code", "012345678905", "--qty", "1.5"],  # RCV001
            ["adjust", "--lot-id", "1", "--qty", "3"],  # ADJ001 no reason
            ["pick", "--order", "O2"],  # missing --line
            ["nosuchcommand"],
        ]
        messages = [err]
        for args in cases:
            code, out, err = run(*self.g, *args)
            self.assertEqual(code, 2, args)
            messages.append(out + err)
        # plain language: no table names, stack traces or SQL
        text = "\n".join(messages)
        for word in ("Traceback", "SQL", "sqlite", "order_lines", "qty_on_hand", "lot_id",
                     "GTIN00", "RCV00", "ADJ00"):
            self.assertNotIn(word, text)
        self.assertIn("The barcode number is not valid. Scan again or type the number.", text)

    def test_demo_runs(self):
        code, out, _ = run("demo")
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "Demo Pantry, today Jun 01, 2026")
        self.assertEqual(lines[1], "Received 30 lots. Stock: 12 items.")
        self.assertIn("  A-01  Demo Canned Beans   lot L-77  expires Jun 01, 2026   take 12", lines)
        self.assertIn("  A-01  Demo Canned Beans   lot L-80  expires Sep 30, 2026   take 8", lines)
        self.assertIn("Order ORD-3 is short: Demo Baby Formula, wanted 20, have 14.", lines)
        self.assertRegex(out, r"Expiring in 30 days: \d+ lots\. Expired: 1 lot\.")
        # equal-expiry tie broken by received date: R-20 (older) before R-10
        self.assertLess(out.index("lot R-20"), out.index("lot R-10"))


if __name__ == "__main__":
    unittest.main()
