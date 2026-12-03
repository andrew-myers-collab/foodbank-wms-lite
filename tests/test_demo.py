import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.request

from fbwms import db, demo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DemoDataTest(unittest.TestCase):
    def test_moves_sum_equals_qty_after_demo(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "demo.db")
            demo.run(path, out=lambda *_: None)
            conn = db.connect(path)
            rows = conn.execute(
                "SELECT l.lot_id, l.qty_on_hand, COALESCE(SUM(m.delta), 0) FROM lots l "
                "LEFT JOIN moves m ON m.lot_id = l.lot_id GROUP BY l.lot_id").fetchall()
            shelves = conn.execute("SELECT COUNT(DISTINCT location) FROM lots").fetchone()[0]
            conn.close()
        self.assertEqual(len(rows), 30)
        self.assertEqual(shelves, 6)
        for lot_id, qty, total in rows:
            self.assertEqual(qty, total, lot_id)

    def test_demo_does_not_touch_user_file(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, "-m", "fbwms", "--db", "fbwms.db", "demo"], cwd=d,
                           env={**os.environ, "PYTHONPATH": ROOT}, capture_output=True,
                           timeout=60, check=True)
            self.assertFalse(os.path.exists(os.path.join(d, "fbwms.db")))

    def test_start_demo_serves_stock_on_localhost(self):
        p = subprocess.Popen([sys.executable, "start.py", "--demo", "--no-browser", "--port", "0"],
                             cwd=ROOT, stdout=subprocess.PIPE, text=True)
        try:
            url = None
            for line in p.stdout:
                if line.startswith("Open http://"):
                    url = line.split()[1]
                    break
            self.assertTrue(url and url.startswith("http://127.0.0.1:"), url)
            with urllib.request.urlopen(url + "/api/stock", timeout=5) as r:
                data = json.loads(r.read())
            self.assertEqual(len(data["items"]), 12)
        finally:
            p.terminate()
            p.wait(timeout=10)
            p.stdout.close()


if __name__ == "__main__":
    unittest.main()
