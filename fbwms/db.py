"""Open the one local SQLite file and create the tables."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    item_id INTEGER PRIMARY KEY,
    gtin TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'each'
);
CREATE TABLE IF NOT EXISTS lots (
    lot_id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES items(item_id),
    lot_code TEXT NOT NULL,
    expiry_date TEXT NULL,
    received_date TEXT NOT NULL,
    qty_on_hand INTEGER NOT NULL DEFAULT 0 CHECK (qty_on_hand >= 0),
    location TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok'
);
CREATE TABLE IF NOT EXISTS moves (
    move_id INTEGER PRIMARY KEY,
    ts TEXT NOT NULL,
    lot_id INTEGER NOT NULL REFERENCES lots(lot_id),
    delta INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('receive', 'pick', 'adjust')),
    ref TEXT
);
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    created TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS order_lines (
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    item_id INTEGER NOT NULL REFERENCES items(item_id),
    qty_wanted INTEGER NOT NULL,
    qty_picked INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS picks (
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    lot_id INTEGER NOT NULL REFERENCES lots(lot_id),
    qty INTEGER NOT NULL
);
"""


def connect(path):
    """Open (and create if missing) the data file."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
