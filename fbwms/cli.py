"""Command line: python -m fbwms <command>. Exit 0 ok, 1 rule blocked, 2 bad input."""
import argparse
import datetime
import sqlite3
import sys

from . import core, db, demo
from .errors import FbError


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"Problem with the command: {message}", file=sys.stderr)
        sys.exit(2)


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=argparse.SUPPRESS, help="data file (default fbwms.db)")
    common.add_argument("--today", default=argparse.SUPPRESS, help="date to use, YYYY-MM-DD")

    p = Parser(prog="python -m fbwms", description="Food bank stock by lot and expiry.")
    p.add_argument("--db", default="fbwms.db", help="data file (default fbwms.db)")
    p.add_argument("--today", default=None, help="date to use, YYYY-MM-DD")
    sub = p.add_subparsers(dest="command", required=True, parser_class=Parser)

    r = sub.add_parser("receive", parents=[common], help="receive a donation")
    r.add_argument("--code", required=True, help="barcode scan or number")
    r.add_argument("--qty", required=True)
    r.add_argument("--expiry")
    r.add_argument("--lot")
    r.add_argument("--location")
    r.add_argument("--name")
    r.add_argument("--accept-expired", action="store_true")

    k = sub.add_parser("pick", parents=[common], help="build and save a pick list")
    k.add_argument("--order", required=True)
    k.add_argument("--line", action="append", required=True, metavar="CODE=QTY")
    k.add_argument("--min-days", type=int, default=0)
    k.add_argument("--allow-short", action="store_true")

    s = sub.add_parser("stock", parents=[common], help="show stock on the shelf")
    s.add_argument("--location")

    e = sub.add_parser("expiring", parents=[common], help="lots that expire soon")
    e.add_argument("--days", type=int, default=30)
    sub.add_parser("expired", parents=[common], help="lots past their expiry date")

    a = sub.add_parser("adjust", parents=[common], help="save a counted quantity")
    a.add_argument("--lot-id", required=True)
    a.add_argument("--qty", required=True)
    a.add_argument("--reason", default="")

    x = sub.add_parser("export", parents=[common], help="write CSV files")
    x.add_argument("--out", required=True)
    sub.add_parser("demo", parents=[common], help="run the demo with synthetic data")
    return p


def _lines(arg_lines):
    out = []
    for text in arg_lines:
        code, sep, qty = text.partition("=")
        if not sep or not code.strip():
            raise FbError("PICK002", f"Write each line as barcode=quantity, not '{text}'.")
        out.append((code.strip(), qty.strip()))
    return out


def run(args):
    if args.command == "demo":
        demo.run()
        return 0
    today = core.parse_iso(args.today, "date") if args.today else datetime.date.today()
    conn = db.connect(args.db)
    try:
        if args.command == "receive":
            res = core.receive(conn, today, args.code, args.qty, args.expiry, args.lot,
                               args.location, args.name, args.accept_expired)
            print(res["message"])
            print(f"Stock line id {res['lot']['lot_id']}: {res['lot']['qty_on_hand']} on hand.")
        elif args.command == "pick":
            res = core.pick(conn, today, args.order, _lines(args.line), args.min_days,
                            args.allow_short)
            for line in core.pick_list_lines(res):
                print(line)
            return 1 if res["short"] else 0
        elif args.command == "stock":
            items = core.stock(conn, args.location)
            if not items:
                print("No stock found.")
            for it in items:
                print(f"{it['item_name']}: {it['total']} on hand")
                for l in it["lots"]:
                    print(f"  id {l['lot_id']:<4} {l['location']:<6} lot {l['lot_code'] or '-':<6}"
                          f" {core.fmt_date(l['expiry_date']):<14} {l['qty_on_hand']}")
        elif args.command in ("expiring", "expired"):
            lots = (core.expiring(conn, today, args.days) if args.command == "expiring"
                    else core.expired(conn, today))
            title = (f"Expiring in the next {args.days} days" if args.command == "expiring"
                     else "Expired")
            print(f"{title}: {len(lots)} lot{'s' if len(lots) != 1 else ''}")
            for l in lots:
                print(f"  {l['expiry_text']}  {l['item_name']}  lot {l['lot_code'] or '-'}"
                      f"  shelf {l['location']}  qty {l['qty_on_hand']}  ({l['days_text']})")
        elif args.command == "adjust":
            print(core.adjust(conn, args.lot_id, args.qty, args.reason)["message"])
        elif args.command == "export":
            for path in core.export(conn, args.out):
                print(f"Wrote {path}")
        return 0
    finally:
        conn.close()


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except FbError as e:
        print(e.message, file=sys.stderr)
        return e.exit_code
    except sqlite3.Error:
        print("The data file could not be read or saved. It may be open in another program.",
              file=sys.stderr)
        return 2
    except OSError as e:
        print(f"A file could not be opened: {e.filename}", file=sys.stderr)
        return 2
