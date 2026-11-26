# -*- coding: utf-8 -*-
"""Thin CLI over python_bridge.adverse_runs - the "rule of 225" probe.

    python -X utf8 scripts/adverse_runs.py --symbol EURUSD --r-pips 25,50,100
    python -X utf8 scripts/adverse_runs.py --symbol XAUUSD --r-pips 100,200,400

Prints per-(year, direction) tail stats of no-pullback swing lengths and
the whole-window quantile at which the canon's 225 pips sits.
"""
import argparse
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import adverse_runs, tick_cache  # noqa: E402

WINDOWS = {
    "EURUSD": (datetime(2022, 6, 1), datetime(2026, 7, 28)),
    "XAUUSD": (datetime(2022, 6, 1), datetime(2026, 7, 28)),
    "USDCAD": (datetime(2022, 6, 1), datetime(2026, 7, 28)),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--r-pips", default="25,50,100",
                    help="comma list of retrace thresholds, in pips")
    ap.add_argument("--json", help="dump full tables to this path")
    args = ap.parse_args()

    date_from, date_to = WINDOWS[args.symbol]
    pip = tick_cache.load_pip_size(args.symbol)
    times, high, low = adverse_runs.load_minute_series(args.symbol, date_from, date_to)
    print(f"[runs] {args.symbol} {date_from.date()}..{date_to.date()}: "
          f"{len(times):,} minutes, pip={pip}", flush=True)

    dump = {}
    for r_str in args.r_pips.split(","):
        r_pips = float(r_str)
        swings = adverse_runs.zigzag(times, high, low, r_pips * pip)
        q225 = adverse_runs.quantile_of(swings, pip, 225.0)
        q400 = adverse_runs.quantile_of(swings, pip, 400.0)
        print(f"\n=== R = {r_pips:g} pips: {len(swings)} swings; "
              f"225p = q{q225}, 400p = q{q400} ===")
        table = adverse_runs.swing_table(swings, pip)
        hdr = f"{'year/direction':24} {'runs':>5} {'p50':>7} {'p90':>7} " \
              f"{'p95':>7} {'p99':>8} {'max':>8} {'>225':>5} {'>400':>5}"
        print(hdr)
        for k, v in table.items():
            print(f"{k:24} {v['runs']:5d} {v['p50']:7.1f} {v['p90']:7.1f} "
                  f"{v['p95']:7.1f} {v['p99']:8.1f} {v['max']:8.1f} "
                  f"{v['n_over_225']:5d} {v['n_over_400']:5d}")
        dump[f"R{r_pips:g}"] = {"q_of_225": q225, "q_of_400": q400, "table": table}

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(dump, f, ensure_ascii=False, indent=1)
        print(f"\n[runs] wrote {args.json}")


if __name__ == "__main__":
    main()
