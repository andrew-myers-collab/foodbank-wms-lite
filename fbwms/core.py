"""Stock actions shared by the command line and the web page.

Rule: lots.qty_on_hand changes only in _move(), which also writes the
moves row. Each action is one transaction.
"""
import csv
import datetime
import os

from . import fefo, gs1
from .errors import InputError, RuleError

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DEFAULT_LOCATION = "DOCK"


# ---------- small helpers ----------

def fmt_date(iso):
    """ISO date -> 'Sep 30, 2026'. None -> 'no expiry date'."""
    if not iso:
        return "no expiry date"
    d = datetime.date.fromisoformat(iso)
    return f"{MONTHS[d.month - 1]} {d.day:02d}, {d.year}"


def days_text(left):
    """Plain words for days to expiry."""
    if left < 0:
        n = -left
        return f"expired {n} day{'s' if n != 1 else ''} ago"
    if left == 0:
        return "expires today"
    return f"{left} day{'s' if left != 1 else ''} left"


def parse_qty(value, code, allow_zero=False):
    """Return a whole number > 0 (or >= 0), or raise InputError."""
    text = str(value).strip()
    ok = text.isdigit() and (int(text) > 0 or (allow_zero and int(text) == 0))
    if not ok:
        need = "0 or more" if allow_zero else "greater than 0"
        raise InputError(code, f"The quantity must be a whole number {need}.")
    return int(text)


def parse_iso(text, what="date"):
    try:
        return datetime.date.fromisoformat(str(text).strip())
    except ValueError:
        raise InputError("EXP001", f"The {what} is not valid. Type it as YYYY-MM-DD.") from None


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _move(conn, lot_id, delta, kind, ref):
    """Write one move and apply it to the lot. The only place stock changes."""
    conn.execute("INSERT INTO moves (ts, lot_id, delta, kind, ref) VALUES (?, ?, ?, ?, ?)",
                 (_now(), lot_id, delta, kind, ref))
    conn.execute("UPDATE lots SET qty_on_hand = qty_on_hand + ? WHERE lot_id = ?", (delta, lot_id))


def _item_by_code(conn, code):
    gtin = gs1.parse_scan(code)["gtin"]
    row = conn.execute("SELECT * FROM items WHERE gtin = ?", (gtin,)).fetchone()
    if row is None:
        raise InputError("ITEM001", f"No item has the barcode {code}. Receive it first.")
    return row


def _lot_rows(conn, where="1=1", args=()):
    sql = ("SELECT l.*, i.name AS item_name, i.gtin FROM lots l "
           "JOIN items i ON i.item_id = l.item_id WHERE " + where)
    return [dict(r) for r in conn.execute(sql, args)]


# ---------- receive ----------

def receive(conn, today, code, qty, expiry=None, lot=None, location=None, name=None,
            accept_expired=False):
    """Receive a donation. Return a dict with the lot and a plain message."""
    scan = gs1.parse_scan(code)
    qty = parse_qty(qty, "RCV001")
    if expiry:
        exp = parse_iso(expiry, "expiry date")
    else:
        exp = scan["expiry"] or scan["best_before"]
    lot_code = (lot or scan["lot"] or "").strip()
    location = (location or DEFAULT_LOCATION).strip().upper()
    status = "ok"
    if exp is not None and exp < today:
        if not accept_expired:
            raise RuleError("RCV002", f"This food expired on {fmt_date(exp.isoformat())}. "
                                      "It was not stored. Check with a lead.")
        status = "quarantine"
    exp_iso = exp.isoformat() if exp else None

    with conn:
        item = conn.execute("SELECT * FROM items WHERE gtin = ?", (scan["gtin"],)).fetchone()
        if item is None:
            if not (name or "").strip():
                raise InputError("RCV003", "This is a new item. Type a name for it (--name).")
            cur = conn.execute("INSERT INTO items (gtin, name) VALUES (?, ?)",
                               (scan["gtin"], name.strip()))
            item_id, item_name = cur.lastrowid, name.strip()
        else:
            item_id, item_name = item["item_id"], item["name"]
        found = conn.execute(
            "SELECT lot_id FROM lots WHERE item_id = ? AND lot_code = ? AND expiry_date IS ? "
            "AND status = ?", (item_id, lot_code, exp_iso, status)).fetchone()
        if found:
            lot_id, merged = found["lot_id"], True
        else:
            cur = conn.execute(
                "INSERT INTO lots (item_id, lot_code, expiry_date, received_date, qty_on_hand, "
                "location, status) VALUES (?, ?, ?, ?, 0, ?, ?)",
                (item_id, lot_code, exp_iso, today.isoformat(), location, status))
            lot_id, merged = cur.lastrowid, False
        _move(conn, lot_id, qty, "receive", "donation")
    row = _lot_rows(conn, "l.lot_id = ?", (lot_id,))[0]
    verb = "Added" if merged else "Received"
    where = row["location"]
    msg = f"{verb} {qty} {item_name}, {fmt_date(exp_iso)}, shelf {where}."
    if status == "quarantine":
        msg += " This food is expired and is held apart. It will not be picked."
    return {"lot": row, "merged": merged, "message": msg}


# ---------- pick ----------

def pick(conn, today, order_id, lines, min_days=0, allow_short=False):
    """Allocate an order by FEFO and save it. lines = [(code, qty), ...].

    Returns dict: order_id, rows (walking order), short, saved.
    Nothing is saved when a line is short, unless allow_short is True.
    """
    order_id = str(order_id or "").strip()
    if not order_id:
        raise InputError("PICK002", "Type an order number.")
    if not lines:
        raise InputError("PICK002", "Add at least one line: barcode and quantity.")
    if not isinstance(min_days, int) or min_days < 0:
        raise InputError("PICK002", "Minimum days must be a whole number, 0 or more.")
    if conn.execute("SELECT 1 FROM orders WHERE order_id = ?", (order_id,)).fetchone():
        raise RuleError("PICK003", f"Order {order_id} already has a pick list.")

    wanted = {}  # item_id -> [item row, qty]
    for code, qty in lines:
        item = _item_by_code(conn, code)
        q = parse_qty(qty, "PICK002")
        wanted.setdefault(item["item_id"], [item, 0])[1] += q

    rows, short, plan = [], [], []
    for item_id, (item, qty) in wanted.items():
        lots = _lot_rows(conn, "l.item_id = ?", (item_id,))
        takes, missing = fefo.allocate(lots, qty, today, min_days)
        plan.append((item_id, qty, qty - missing))
        for lot, take in takes:
            rows.append({**lot, "qty": take})
        if missing:
            short.append({"item_name": item["name"], "wanted": qty, "have": qty - missing})
    rows.sort(key=lambda r: (r["location"],) + fefo.fefo_key(r))

    saved = False
    if not short or allow_short:
        with conn:
            status = "short" if short else "picked"
            conn.execute("INSERT INTO orders (order_id, created, status) VALUES (?, ?, ?)",
                         (order_id, today.isoformat(), status))
            for item_id, qty, got in plan:
                conn.execute("INSERT INTO order_lines (order_id, item_id, qty_wanted, qty_picked)"
                             " VALUES (?, ?, ?, ?)", (order_id, item_id, qty, got))
            for r in rows:
                conn.execute("INSERT INTO picks (order_id, lot_id, qty) VALUES (?, ?, ?)",
                             (order_id, r["lot_id"], r["qty"]))
                _move(conn, r["lot_id"], -r["qty"], "pick", order_id)
        saved = True
    return {"order_id": order_id, "rows": rows, "short": short, "saved": saved}


def short_text(order_id, s):
    return f"Order {order_id} is short: {s['item_name']}, wanted {s['wanted']}, have {s['have']}."


def pick_list_lines(result):
    """Printable pick list in walking order."""
    rows = result["rows"]
    out = [f"Pick list {result['order_id']} (walking order)"]
    nw = max([18] + [len(r["item_name"]) for r in rows])
    lw = max([4] + [len(r["lot_code"] or "-") for r in rows])
    for r in rows:
        exp = f"expires {fmt_date(r['expiry_date'])}" if r["expiry_date"] else "no expiry date"
        out.append(f"  {r['location']:<4}  {r['item_name']:<{nw}}  lot {r['lot_code'] or '-':<{lw}}"
                   f"  {exp:<20}   take {r['qty']}")
    if not rows:
        out.append("  Nothing can be picked.")
    for s in result["short"]:
        out.append(short_text(result["order_id"], s))
    if result["short"]:
        out.append("The short quantity was saved." if result["saved"] else
                   "Nothing was saved. Use --allow-short to save what is on the shelf.")
    return out


# ---------- reports ----------

def stock(conn, location=None):
    """Stock by item (name order); lots in FEFO order."""
    where, args = "l.qty_on_hand > 0", ()
    if location:
        where += " AND l.location = ?"
        args = (location.strip().upper(),)
    items = {}
    for lot in _lot_rows(conn, where, args):
        items.setdefault(lot["item_name"], []).append(lot)
    out = []
    for name in sorted(items):
        lots = sorted(items[name], key=fefo.fefo_key)
        out.append({"item_name": name, "gtin": lots[0]["gtin"],
                    "total": sum(l["qty_on_hand"] for l in lots), "lots": lots})
    return out


def _with_days(lots, today):
    for lot in lots:
        left = fefo.days_left(lot["expiry_date"], today)
        lot["days_left"] = left
        lot["days_text"] = days_text(left)
        lot["expiry_text"] = fmt_date(lot["expiry_date"])
    return lots


def expiring(conn, today, days=30):
    """Lots that expire from today up to today + days."""
    if not isinstance(days, int) or days < 0:
        raise InputError("RPT001", "Days must be a whole number, 0 or more.")
    end = today + datetime.timedelta(days=days)
    lots = _lot_rows(conn, "l.qty_on_hand > 0 AND l.expiry_date >= ? AND l.expiry_date <= ?",
                     (today.isoformat(), end.isoformat()))
    lots.sort(key=lambda l: (l["expiry_date"], l["item_name"]))
    return _with_days(lots, today)


def expired(conn, today):
    """Lots with stock whose expiry date is before today."""
    lots = _lot_rows(conn, "l.qty_on_hand > 0 AND l.expiry_date < ?", (today.isoformat(),))
    lots.sort(key=lambda l: (l["expiry_date"], l["item_name"]))
    return _with_days(lots, today)


# ---------- adjust ----------

def adjust(conn, lot_id, qty, reason):
    """Set the counted quantity of a lot. Writes the difference as a move."""
    if not str(reason or "").strip():
        raise InputError("ADJ001", "Type a reason for the count change.")
    lot_id = parse_qty(lot_id, "ADJ002")
    qty = parse_qty(qty, "ADJ003", allow_zero=True)
    with conn:
        lot = conn.execute("SELECT qty_on_hand FROM lots WHERE lot_id = ?", (lot_id,)).fetchone()
        if lot is None:
            raise InputError("ADJ002", f"No stock line has the id {lot_id}.")
        delta = qty - lot["qty_on_hand"]
        _move(conn, lot_id, delta, "adjust", str(reason).strip())
    return {"lot_id": lot_id, "delta": delta,
            "message": f"Count saved for id {lot_id}: now {qty} ({delta:+d})."}


# ---------- export ----------

PICK_COLUMNS = ["order_id", "item_name", "lot_code", "expiry_date", "location", "qty"]
STOCK_COLUMNS = ["item_name", "gtin", "lot_code", "expiry_date", "received_date", "location", "qty"]


def export(conn, out_dir):
    """Write stock.csv and pick_lists.csv. Return the file paths."""
    os.makedirs(out_dir, exist_ok=True)
    stock_path = os.path.join(out_dir, "stock.csv")
    with open(stock_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(STOCK_COLUMNS)
        for item in stock(conn):
            for l in item["lots"]:
                w.writerow([l["item_name"], l["gtin"], l["lot_code"], l["expiry_date"] or "",
                            l["received_date"], l["location"], l["qty_on_hand"]])
    pick_path = os.path.join(out_dir, "pick_lists.csv")
    rows = [dict(r) for r in conn.execute(
        "SELECT p.order_id, i.name AS item_name, l.lot_code, l.expiry_date, l.received_date, "
        "l.location, l.lot_id, p.qty FROM picks p JOIN lots l ON l.lot_id = p.lot_id "
        "JOIN items i ON i.item_id = l.item_id")]
    rows.sort(key=lambda r: (r["order_id"], r["location"]) + fefo.fefo_key(r))
    with open(pick_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(PICK_COLUMNS)
        for r in rows:
            w.writerow([r["order_id"], r["item_name"], r["lot_code"], r["expiry_date"] or "",
                        r["location"], r["qty"]])
    return [stock_path, pick_path]
