# -*- coding: utf-8 -*-
"""Imports a manually-exported MT5 tick .csv (Tools > History Center >
Export Ticks) into tick_cache/ - the permanent tool version of the
2026-07-13 tick-thinning incident's rescue path (see docs/ARCHITECTURE.md
§5.9). copy_ticks_range() cannot be trusted unverified for a wide
historical window; when a rebuilt/extended window looks suspect, export it
by hand with a date range OVERLAPPING already-good neighboring months (a
truncation then shows up as a detectable gap at the overlap boundary
instead of silently creating a new hole) and import the result here.

Usage:
    python scripts/import_tick_csv.py EURUSD path/to/export.csv \\
        2022-06-01 2026-07-13 --source-utc-offset-hours 2 \\
        [--expected-broker-utc-offset-hours 2] \\
        [--sync-to worker@192.0.2.40:/home/worker/setka/tick_cache]

--source-utc-offset-hours (TLAP T10, 2026-07-18) is REQUIRED, no default:
every tick this project fetches directly through the MetaTrader5 python
module is already broker-server time; a manually-exported CSV (Dukascopy,
another broker, etc.) may not be, and there is no way to detect that from
a plain HH:MM:SS column alone - see python_bridge/tick_cache.py's
import_csv_export() docstring.
"""
import argparse
import os
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import tick_cache  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbol")
    ap.add_argument("csv_path")
    ap.add_argument("date_from", help="YYYY-MM-DD - the TARGET cache window's start (not the csv's own span)")
    ap.add_argument("date_to", help="YYYY-MM-DD - the TARGET cache window's end")
    ap.add_argument("--source-utc-offset-hours", type=float, required=True,
                     help="UTC offset of the CSV's own timestamps (e.g. 2 for a broker-server-time "
                          "export in winter, 5 for Dukascopy GMT+5) - required, never assumed")
    ap.add_argument("--expected-broker-utc-offset-hours", type=float, default=None,
                     help="this project's broker offset for the target window, if known - a mismatch "
                          "against --source-utc-offset-hours is reported as a loud warning")
    ap.add_argument("--cache-dir", default=tick_cache._DEFAULT_CACHE_DIR)
    ap.add_argument("--sync-to", default=None,
                     help="user@host:remote_dir - scp the resulting parquet+quality.json there after a "
                          "successful import (e.g. worker@192.0.2.40:/home/worker/setka/tick_cache)")
    args = ap.parse_args()

    date_from = datetime.strptime(args.date_from, "%Y-%m-%d")
    date_to = datetime.strptime(args.date_to, "%Y-%m-%d")

    result = tick_cache.import_csv_export(
        args.symbol, args.csv_path, date_from, date_to,
        source_utc_offset_hours=args.source_utc_offset_hours,
        expected_broker_utc_offset_hours=args.expected_broker_utc_offset_hours,
        cache_dir=args.cache_dir)
    print(f"imported {result['csv_ticks']} csv ticks spanning {result['csv_span'][0]}..{result['csv_span'][1]}")
    print(f"merged cache now has {result['total_ticks']} ticks total, "
          f"{result['gaps']} unresolved gap(s), bad_data_percent={result['bad_data_percent']}")
    if result["gaps"] > 0:
        print("WARNING: unresolved gaps remain - review with scripts/patch_tick_gaps.py before trusting "
              "this window for a real run", file=sys.stderr)
    if result["utc_offset_warning"]:
        print(f"WARNING: {result['utc_offset_warning']}", file=sys.stderr)

    if args.sync_to:
        path = tick_cache._cache_path(args.symbol, date_from, date_to, args.cache_dir)
        print(f"\nsyncing to {args.sync_to} ...", flush=True)
        subprocess.run(["scp", path, path + ".quality.json", args.sync_to], check=True)
        print("done.")


if __name__ == "__main__":
    main()
