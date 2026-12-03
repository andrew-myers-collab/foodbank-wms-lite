import datetime
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from fbwms import core, db, web

T = datetime.date(2026, 6, 1)


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "t.db")
        conn = db.connect(cls.path)
        core.receive(conn, T, "012345678905", 6, expiry="2026-09-30", lot="L1",
                     location="A-01", name="Demo Beans")
        conn.close()
        cls.server = web.make_server(cls.path, 0, T)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as r:
            return r.status, r.headers["Content-Type"], r.read().decode()

    def post(self, path, body):
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_stock_json(self):
        status, ctype, body = self.get("/api/stock")
        self.assertEqual((status, ctype), (200, "application/json"))
        data = json.loads(body)
        lot = data["items"][0]["lots"][0]
        self.assertEqual((data["items"][0]["item_name"], lot["expiry_text"]),
                         ("Demo Beans", "Sep 30, 2026"))

    def test_receive_post(self):
        status, data = self.post("/api/receive", {"code": "012345678905", "qty": "4",
                                                  "expiry": "2026-10-31", "location": "A-02"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["lot"]["qty_on_hand"], 4)
        status, data = self.post("/api/receive", {"code": "012345678906", "qty": "4"})
        self.assertEqual(status, 400)
        self.assertEqual(data["message"],
                         "The barcode number is not valid. Scan again or type the number.")

    def test_binds_localhost_only(self):
        self.assertEqual(web.HOST, "127.0.0.1")
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_unknown_route_404_plain_text(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/api/nothing")
        with cm.exception as e:
            self.assertEqual(e.code, 404)
            self.assertTrue(e.headers["Content-Type"].startswith("text/plain"))
            self.assertEqual(e.read().decode(), "Page not found.")


if __name__ == "__main__":
    unittest.main()
