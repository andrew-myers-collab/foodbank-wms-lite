"""GS1 barcode parse: GTIN check digit and the AIs 01, 10, 15, 17.

Scan input forms:
  - plain digits: a GTIN-8, UPC-12 (GTIN-12), EAN-13 (GTIN-13) or GTIN-14
  - bracket form: (01)00012345678905(17)271130(10)L42
  - raw form: 01000123456789051727113010L42, with FNC1 (ASCII 29) or "|"
    after each variable-length field that is not last
"""
import calendar
import datetime

from .errors import InputError

FNC1 = "\x1d"
BAD_CODE = "The barcode number is not valid. Scan again or type the number."
GTIN_LENGTHS = (8, 12, 13, 14)
# AI -> fixed data length (None = variable, ends at FNC1 or end of data).
AIS = {"01": 14, "10": None, "15": 6, "17": 6}
MAX_VAR = {"10": 20}


def check_digit(body):
    """Return the GS1 mod-10 check digit for a string of digits."""
    total = 0
    for i, ch in enumerate(reversed(body)):
        total += int(ch) * (3 if i % 2 == 0 else 1)
    return (10 - total % 10) % 10


def validate_gtin(code):
    """Return the 14-digit form of a GTIN, or raise InputError."""
    code = code.strip()
    if not code.isdigit() or len(code) not in GTIN_LENGTHS:
        raise InputError("GTIN001", BAD_CODE)
    if check_digit(code[:-1]) != int(code[-1]):
        raise InputError("GTIN002", BAD_CODE)
    return code.zfill(14)


def normalize(code):
    """Pad a valid GTIN to 14 digits. Same 14-digit form = same item."""
    return validate_gtin(code)


def parse_date(yymmdd):
    """Turn a GS1 YYMMDD date into a date. Day 00 = last day of the month."""
    if len(yymmdd) != 6 or not yymmdd.isdigit():
        raise InputError("EXP001", "The date in the barcode is not valid.")
    year = 2000 + int(yymmdd[:2])
    month = int(yymmdd[2:4])
    day = int(yymmdd[4:])
    if not 1 <= month <= 12:
        raise InputError("EXP001", "The date in the barcode is not valid.")
    last = calendar.monthrange(year, month)[1]
    if day == 0:
        day = last
    if day > last:
        raise InputError("EXP001", "The date in the barcode is not valid.")
    return datetime.date(year, month, day)


def _parse_bracket(text):
    fields = {}
    rest = text
    while rest:
        if not rest.startswith("("):
            raise InputError("GTIN001", BAD_CODE)
        end = rest.find(")")
        if end < 0:
            raise InputError("GTIN001", BAD_CODE)
        ai = rest[1:end]
        nxt = rest.find("(", end)
        value = rest[end + 1:] if nxt < 0 else rest[end + 1:nxt]
        rest = "" if nxt < 0 else rest[nxt:]
        _store(fields, ai, value)
    return fields


def _parse_raw(text):
    fields = {}
    data = text.replace("|", FNC1)
    i = 0
    while i < len(data):
        if data[i] == FNC1:
            i += 1
            continue
        ai = data[i:i + 2]
        if ai not in AIS:
            raise InputError("GTIN001", BAD_CODE)
        i += 2
        size = AIS[ai]
        if size is None:
            end = data.find(FNC1, i)
            end = len(data) if end < 0 else end
        else:
            end = i + size
        _store(fields, ai, data[i:end])
        i = end
    return fields


def _store(fields, ai, value):
    if ai not in AIS or ai in fields:
        raise InputError("GTIN001", BAD_CODE)
    size = AIS[ai]
    if size is not None and len(value) != size:
        raise InputError("GTIN001", BAD_CODE)
    if size is None and not 1 <= len(value) <= MAX_VAR[ai]:
        raise InputError("GTIN001", BAD_CODE)
    fields[ai] = value


def parse_scan(text):
    """Parse one scan. Return dict with gtin (14 digits), lot, expiry, best_before."""
    text = (text or "").strip()
    for prefix in ("]C1", "]d2", "]e0", "]Q3"):  # symbology identifiers
        if text.startswith(prefix):
            text = text[3:]
    if text.startswith("("):
        fields = _parse_bracket(text)
    elif text.isdigit() and not (text.startswith("01") and len(text) >= 16):
        fields = {"01": text}
    else:
        fields = _parse_raw(text)
    if "01" not in fields:
        raise InputError("GTIN001", BAD_CODE)
    return {
        "gtin": validate_gtin(fields["01"]),
        "lot": fields.get("10"),
        "expiry": parse_date(fields["17"]) if "17" in fields else None,
        "best_before": parse_date(fields["15"]) if "15" in fields else None,
    }
