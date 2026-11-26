# -*- coding: utf-8 -*-
"""Independent M5-tick_volume sanity check for an already-cached tick
window - see tick_cache.cross_check_tick_density()'s docstring and
docs/ARCHITECTURE.md §5.9 for why this exists (the 2026-07-13
tick-thinning incident: copy_ticks_range() can return a stable-but-wrong
count that our own retry logic cannot catch, since "stable" turned out
not to mean "correct"). Run this after any wide-window rebuild before
trusting it for real work.

Usage:
    python scripts/cross_check_ticks.py EURUSD 2022-06-01 2026-07-13
"""
import argparse
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import mt5_feed, tick_cache  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbol")
    ap.add_argument("date_from", help="YYYY-MM-DD")
    ap.add_argument("date_to", help="YYYY-MM-DD")
    ap.add_argument("--cache-dir", default=tick_cache._DEFAULT_CACHE_DIR)
    ap.add_argument("--min-ratio", type=float, default=tick_cache._CROSS_CHECK_MIN_RATIO)
    args = ap.parse_args()

    date_from = datetime.strptime(args.date_from, "%Y-%m-%d")
    date_to = datetime.strptime(args.date_to, "%Y-%m-%d")

    mt5_feed.connect()
    try:
        report = tick_cache.cross_check_tick_density(args.symbol, date_from, date_to,
                                                       cache_dir=args.cache_dir, min_ratio=args.min_ratio)
    finally:
        mt5_feed.shutdown()

    suspects = [r for r in report if r["suspect"]]
    for r in report:
        flag = "  <-- SUSPECT" if r["suspect"] else ""
        ratio_s = f"{r['ratio']:.1%}" if r["ratio"] is not None else "n/a (no M5 data)"
        print(f"{r['month']}  ticks={r['tick_count']:>10}  m5_tick_volume={r['m5_tick_volume']:>10}  "
              f"ratio={ratio_s}{flag}")

    print()
    if suspects:
        months = ", ".join(r["month"] for r in suspects)
        print(f"{len(suspects)} suspect month(s): {months}")
        print("consider a manual re-export (Tools > History Center > Export Ticks, with an OVERLAPPING "
              "date range) and scripts/import_tick_csv.py to fix them - see docs/ARCHITECTURE.md §5.9")
        sys.exit(1)
    else:
        print("all months look healthy")


if __name__ == "__main__":
    main()
