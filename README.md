# foodbank-wms-lite

[![ci](https://github.com/andrew-myers-collab/foodbank-wms-lite/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/foodbank-wms-lite/actions/workflows/ci.yml)

## Problem
A small food bank often tracks stock on paper or in a spreadsheet. Food that expires first sits at the back of the shelf, and donations arrive with no lot or expiry record. This tool keeps stock by lot and expiry date in one local file. It takes donations by barcode scan, and it prints pick lists that use the first-expired-first-out rule. It runs on one computer, with no accounts and no internet.

## Quick start
You need Python 3.12 or newer. Get it from python.org (on Windows, tick "Add Python to PATH" in the installer). No other install is needed.

```
python start.py            # opens http://127.0.0.1:8080 with an empty fbwms.db
python start.py --demo     # same page, with synthetic data in a temp file
python -m fbwms demo       # print the demo in the terminal
```

Options: `--port N`, `--no-browser`. The page has four tabs: Receive, Pick, Stock, Expiring.

Command line (`python -m fbwms [--db FILE] [--today YYYY-MM-DD] <command>`):

```
receive --code TEXT --qty N [--expiry YYYY-MM-DD] [--lot TEXT] [--location TEXT] [--name TEXT] [--accept-expired]
pick --order ID --line CODE=QTY [--line ...] [--min-days N] [--allow-short]
stock [--location TEXT]
expiring [--days N]        (default 30)
expired
adjust --lot-id N --qty N --reason TEXT
export --out DIR           (stock.csv, pick_lists.csv)
demo
```

Exit codes: 0 = done, 1 = a stock rule stopped the action (for example short stock), 2 = bad input.

## Demo output (real run)
```
Demo Pantry, today Jun 01, 2026
Received 30 lots. Stock: 12 items.
Scan 200000000081 refused: The barcode number is not valid. Scan again or type the number.
Pick list ORD-1 (walking order)
  A-01  Demo Canned Beans   lot L-77  expires Jun 01, 2026   take 12
  A-01  Demo Canned Beans   lot L-80  expires Sep 30, 2026   take 8
Pick list ORD-2 (walking order)
  B-02  Demo Rice           lot R-20  expires Jan 31, 2027   take 10
  B-02  Demo Rice           lot R-10  expires Jan 31, 2027   take 5
  C-02  Demo Water          lot W-2   expires Jan 01, 2028   take 10
  (Demo Rice: R-20 and R-10 expire the same day; R-20 came in first, so it goes first.)
Order ORD-3 is short: Demo Baby Formula, wanted 20, have 14.
Expiring in 30 days: 5 lots. Expired: 1 lot.
```

## How the first-expired-first-out rule picks stock
For one item, the tool puts the lots in this order:
1. Earliest expiry date first. A lot with no expiry date goes after every lot that has one.
2. If two lots expire on the same day, the lot that came in first goes first.
3. If they also came in on the same day, lot code in text order, then the internal lot number.

A lot can be picked on day T only if it has stock and its expiry date is not before T. With `--min-days D`, a lot also needs at least D days left. A lot that expires today can be picked when D is 0. An expired lot is never picked.

The tool takes from the first lot until it is empty, then from the next lot. It never takes from a later lot while an earlier lot still has stock. If the lots run out, the line is short. Then nothing is saved, unless you add `--allow-short`.

The printed list is sorted by shelf, then by the same order, so a volunteer walks the shelves once. The sort for printing does not change which lots were chosen.

**Worked example** (demo data, today Jun 01, 2026). Order ORD-1 wants 20 Demo Canned Beans. Shelf A-01 has three lots:

| Lot | Expires | On hand | Result |
|---|---|---|---|
| L-70 | May 15, 2026 | 6 | expired, never picked |
| L-77 | Jun 01, 2026 | 12 | expires today, picked first: take 12 |
| L-80 | Sep 30, 2026 | 30 | next: take 8 (20 - 12) |

Order ORD-2 wants 15 Demo Rice. Lots R-20 (in Mar 01) and R-10 (in Apr 01) both expire Jan 31, 2027. R-20 came in first, so the tool takes all 10 of R-20, then 5 of R-10. This is true even though "R-10" comes first in text order.

## Scanning
These inputs work in the barcode field:
- Plain numbers: GTIN-8, UPC-A (12 digits), EAN-13, GTIN-14. The tool pads every number to 14 digits, so a UPC-12 and its GTIN-14 form are the same item.
- GS1 bracket text: `(01)00012345678905(17)271130(10)L42`.
- Raw GS1-128 or GS1 DataMatrix data, with the FNC1 character (ASCII 29) or `|` after the lot field. A leading `]C1` or `]d2` is removed.

Read data: AI 01 (GTIN), AI 10 (lot), AI 15 (best before), AI 17 (expiry). Dates are YYMMDD, year 2000 + YY. Day `00` means the last day of the month. The check digit is the GS1 mod-10 digit. A wrong number gives: "The barcode number is not valid. Scan again or type the number." A date you type in `--expiry` replaces the date from the scan, because the volunteer checks the package.

## Reports
- Stock: on-hand quantity per item, lots in pick order, optional shelf filter.
- Expiring: lots with 0 to N days left (default 30), sorted by date, then item name. Each line says "N days left" or "expires today".
- Expired: lots with stock and an expiry date before today ("expired N days ago"). Take these off the shelf.
- Export: `stock.csv` and `pick_lists.csv` with columns `order_id,item_name,lot_code,expiry_date,location,qty`. CSV dates are ISO (2026-09-30); the page shows Sep 30, 2026.

## Data model
One SQLite file (`fbwms.db`):
- `items(item_id, gtin, name, unit)` with the 14-digit GTIN.
- `lots(lot_id, item_id, lot_code, expiry_date, received_date, qty_on_hand, location, status)`. `status` is `ok`, or `quarantine` for an expired donation that was stored with `--accept-expired`. Quarantine lots are never picked.
- `moves(move_id, ts, lot_id, delta, kind, ref)`, kind `receive`, `pick` or `adjust`.
- `orders(order_id, created, status)`, `order_lines(order_id, item_id, qty_wanted, qty_picked)`, `picks(order_id, lot_id, qty)`.

A donation with the same item, lot code and expiry date as an existing lot adds to that lot.

## Design notes
- One file, no server to install. Standard library only: `sqlite3`, `http.server`, `json`, `csv`.
- Moves are the truth. `qty_on_hand` changes in one function only, which also writes the move. A test checks that `qty_on_hand` equals the sum of moves for every lot.
- One transaction per action. A pick saves the order, its lines, its picks and its moves together, or saves nothing.
- The page and the command line call the same functions. The page uses JSON routes under `/api/` and binds to 127.0.0.1 only.
- Messages use plain words. Volunteers never see table names, error codes or stack traces.
- The demo always uses a new temp file. It never opens your `fbwms.db`.

## Tests
```
python -m unittest discover -s tests -v
```
47 tests: barcode and dates, pick order (with a 200-case seeded random check), receive, pick, reports, web routes, command line exit codes, and the demo.

## Limits
- One site, one computer. No user accounts, no network access, no label printing.
- No recall lookup, no cold-chain data, no accounting.
- Only the AIs 01, 10, 15 and 17 are read. Other AIs in a scan are refused.
- Years are 2000 to 2099.
- The web page has no login. Run it only on a computer you trust.

## References
- GS1 General Specifications: GTIN check digit, AI 01, 10, 15, 17 and the day-00 date rule. Check gs1.org for the current release.
- First-expired-first-out is a general stock rotation practice. No standard is claimed.

## Synthetic data
All data is synthetic. "Demo Pantry", the item names, lot codes and barcodes are made up. The barcodes use the GS1 restricted-circulation prefix 2, so they do not match a real product. The tool stores no donor names.

This tool helps rotate stock. It does not decide whether food is safe to give out.

## License
MIT. See `LICENSE`.
