"""First-expired-first-out (FEFO) sort, eligibility and allocation.

A lot here is any mapping with the keys lot_id, lot_code, expiry_date,
received_date and qty_on_hand. Dates are ISO text (YYYY-MM-DD) or None.
"""
import datetime


def fefo_key(lot):
    """Sort key: expiry (no expiry last), received date, lot code, lot id."""
    exp = lot["expiry_date"]
    return (exp is None, exp or "", lot["received_date"], lot["lot_code"], lot["lot_id"])


def days_left(expiry_iso, today):
    """Days from today to the expiry date (negative = expired)."""
    return (datetime.date.fromisoformat(expiry_iso) - today).days


def is_eligible(lot, today, min_days=0):
    """A lot can be picked when it has stock and is not too close to expiry."""
    if lot["qty_on_hand"] <= 0 or lot.get("status", "ok") != "ok":
        return False
    if lot["expiry_date"] is None:
        return True
    left = days_left(lot["expiry_date"], today)
    return left >= 0 and left >= min_days


def allocate(lots, qty, today, min_days=0):
    """Walk eligible lots in FEFO order. Return (takes, short).

    takes is a list of (lot, qty_taken). short is the quantity not found.
    """
    takes = []
    remaining = qty
    for lot in sorted((l for l in lots if is_eligible(l, today, min_days)), key=fefo_key):
        if remaining <= 0:
            break
        take = min(remaining, lot["qty_on_hand"])
        takes.append((lot, take))
        remaining -= take
    return takes, remaining
