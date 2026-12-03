"""Synthetic "Demo Pantry" data and the demo run. All names and codes are fake."""
import datetime
import os
import shutil
import tempfile

from . import core, db, gs1
from .errors import FbError

TODAY = datetime.date(2026, 6, 1)

NAMES = ["Demo Canned Beans", "Demo Rice", "Demo Pasta", "Demo Tomato Sauce",
         "Demo Shelf-Stable Milk", "Demo Peanut Butter", "Demo Cereal", "Demo Soup",
         "Demo Water", "Demo Oats", "Demo Tuna", "Demo Baby Formula"]


def upc(n):
    """Fake UPC-12 in the restricted '2' range, with a real check digit."""
    body = f"2000000{n:04d}"
    return body + str(gs1.check_digit(body))


def code(name):
    return upc(NAMES.index(name) + 1)


# (item, lot, expiry or None, received, qty, shelf)
LOTS = [
    ("Demo Canned Beans", "L-70", "2026-05-15", "2026-02-01", 6, "A-01"),   # expired
    ("Demo Canned Beans", "L-77", "2026-06-01", "2026-02-15", 12, "A-01"),  # expires today
    ("Demo Canned Beans", "L-80", "2026-09-30", "2026-04-10", 30, "A-01"),
    ("Demo Rice", "R-20", "2027-01-31", "2026-03-01", 10, "B-02"),  # equal expiry, older
    ("Demo Rice", "R-10", "2027-01-31", "2026-04-01", 25, "B-02"),  # equal expiry, newer
    ("Demo Pasta", "P-12", "2027-02-28", "2026-04-20", 15, "B-01"),
    ("Demo Tomato Sauce", "T-1", "2026-06-20", "2026-03-05", 18, "A-02"),
    ("Demo Tomato Sauce", "T-2", "2026-12-31", "2026-05-02", 24, "A-02"),
    ("Demo Shelf-Stable Milk", "M-1", "2026-06-15", "2026-03-10", 12, "C-01"),
    ("Demo Shelf-Stable Milk", "M-2", "2026-08-10", "2026-04-11", 12, "C-01"),
    ("Demo Shelf-Stable Milk", "M-3", "2026-10-01", "2026-05-12", 24, "C-01"),
    ("Demo Peanut Butter", "PB-1", "2026-07-15", "2026-03-20", 10, "B-01"),
    ("Demo Peanut Butter", "PB-2", "2027-03-01", "2026-04-21", 10, "B-01"),
    ("Demo Peanut Butter", "PB-3", "2027-06-01", "2026-05-22", 6, "B-01"),
    ("Demo Cereal", "C-1", "2026-06-25", "2026-03-15", 8, "C-02"),
    ("Demo Cereal", "C-2", "2026-09-15", "2026-04-16", 16, "C-02"),
    ("Demo Cereal", "C-3", "2026-12-01", "2026-05-17", 16, "C-02"),
    ("Demo Soup", "S-1", "2026-06-28", "2026-03-18", 20, "A-02"),
    ("Demo Soup", "S-2", "2027-01-15", "2026-04-19", 20, "A-02"),
    ("Demo Soup", "S-3", "2027-05-01", "2026-05-20", 20, "A-02"),
    ("Demo Water", "W-1", None, "2026-03-25", 48, "C-02"),  # no expiry
    ("Demo Water", "W-2", "2028-01-01", "2026-04-25", 24, "C-02"),
    ("Demo Oats", "O-1", "2026-08-01", "2026-03-12", 10, "C-01"),
    ("Demo Oats", "O-2", "2026-11-15", "2026-04-13", 10, "C-01"),
    ("Demo Oats", "O-3", "2027-04-01", "2026-05-14", 10, "C-01"),
    ("Demo Baby Formula", "F-1", "2026-07-01", "2026-04-05", 6, "C-01"),
    ("Demo Baby Formula", "F-2", "2026-09-01", "2026-05-06", 8, "C-01"),
]

# Scanned lots: (scan text, received, qty, shelf)
SCANS = [
    # Day 00 in AI 17 = last day of the month (Nov 30, 2026).
    (f"(01){code('Demo Pasta').zfill(14)}(17)261100(10)P-11", "2026-03-30", 20, "B-01"),
    # Same tuna as UPC-12 and as GTIN-14 (raw form with "|" after the lot).
    (code("Demo Tuna"), "2026-04-02", 24, "B-02"),
    (f"01{code('Demo Tuna').zfill(14)}10TU-2|17270930", "2026-05-03", 24, "B-02"),
]
TUNA_LOT_1 = ("TU-1", "2027-06-30")

ORDERS = [
    ("ORD-1", [(code("Demo Canned Beans"), 20)]),
    ("ORD-2", [(code("Demo Rice"), 15), (code("Demo Water"), 10)]),
    ("ORD-3", [(code("Demo Baby Formula"), 20), (code("Demo Cereal"), 4)]),  # short line
]
BAD_SCAN = code("Demo Soup")[:-1] + str((int(code("Demo Soup")[-1]) + 1) % 10)


def load(conn):
    """Receive all 30 synthetic lots. Each lot uses its own received date."""
    names = set()
    for name, lot, exp, rec, qty, shelf in LOTS:
        core.receive(conn, datetime.date.fromisoformat(rec), code(name), qty, expiry=exp,
                     lot=lot, location=shelf, name=None if name in names else name)
        names.add(name)
    for i, (scan, rec, qty, shelf) in enumerate(SCANS):
        extra = {}
        if i == 1:
            extra = {"lot": TUNA_LOT_1[0], "expiry": TUNA_LOT_1[1], "name": "Demo Tuna"}
        core.receive(conn, datetime.date.fromisoformat(rec), scan, qty, location=shelf, **extra)


def run(db_path=None, out=print):
    """Load the sample into a new temp file (never the user's file) and print the demo."""
    tmp = None
    if db_path is None:
        tmp = tempfile.mkdtemp(prefix="fbwms-demo-")
        db_path = os.path.join(tmp, "demo.db")
    conn = db.connect(db_path)
    try:
        load(conn)
        lots = conn.execute("SELECT COUNT(*) FROM lots").fetchone()[0]
        items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        out(f"Demo Pantry, today {core.fmt_date(TODAY.isoformat())}")
        out(f"Received {lots} lots. Stock: {items} items.")
        try:
            core.receive(conn, TODAY, BAD_SCAN, 1)
        except FbError as e:
            out(f"Scan {BAD_SCAN} refused: {e.message}")
        results = [core.pick(conn, TODAY, oid, lines) for oid, lines in ORDERS]
        for r in results[:2]:
            for line in core.pick_list_lines(r):
                out(line)
        out("  (Demo Rice: R-20 and R-10 expire the same day; R-20 came in first, so it goes first.)")
        for s in results[2]["short"]:
            out(core.short_text("ORD-3", s))
        n_exp = len(core.expiring(conn, TODAY, 30))
        n_old = len(core.expired(conn, TODAY))
        out(f"Expiring in 30 days: {n_exp} lots. Expired: {n_old} lot{'s' if n_old != 1 else ''}.")
        return results
    finally:
        conn.close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
