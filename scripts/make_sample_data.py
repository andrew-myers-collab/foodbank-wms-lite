"""Write the synthetic Demo Pantry data (12 items, 30 lots, 3 orders) into a NEW data file.

Usage: python scripts/make_sample_data.py --db sample.db
ORD-1 and ORD-2 are saved. ORD-3 is short, so it is not saved (all or nothing).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from fbwms import demo  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="Write the synthetic Demo Pantry data.")
    p.add_argument("--db", default="sample.db")
    args = p.parse_args()
    if os.path.exists(args.db):
        print(f"{args.db} already exists. Choose a new file name.", file=sys.stderr)
        return 2
    demo.run(args.db)
    print(f"Wrote sample data to {args.db}. Use --today {demo.TODAY} with it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
