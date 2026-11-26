# -*- coding: utf-8 -*-
"""Diff the Tester's OWN closed M1 bars against the ones this project builds
from its cached ticks.

§3.0.1 established for GBPJPY that the two are identical (30,859/30,859 bars,
zero candle-type flips), and that result is why "tick-composition noise" was
retired as an explanation. Core #108 UPDATE 14 reopened the question on a
different symbol: AUDNZD_s4's entire year hangs on ONE bar endpoint on
2024-07-01, where python's merged candle size reads 39 points against a
40-point MinPips threshold - one point short of the value that would have let
the first order open, 13 hours earlier than it did.

Input is flea_probe.mq5's bar dump (scripts/dispatch_flea_probe.py --symbol).
Comparison is in POINTS, because that is the unit every gate decides in.

Usage:
    python scripts/bar_probe_diff.py AUDNZD
    python scripts/bar_probe_diff.py AUDNZD --from "2024-07-01 17:10" --to "2024-07-01 17:20" --rows 20
"""
import argparse
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge import symbol_spec  # noqa: E402

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
FIELDS = ("open", "high", "low", "close")


def tick_bars(symbol: str, lo: pd.Timestamp, hi: pd.Timestamp) -> pd.DataFrame:
    """M1 bars rebuilt from the cached tick stream, bid-based - the same
    construction the engine's own first_order_bars uses."""
    hits = sorted(glob.glob(os.path.join(ROOT, "tick_cache", f"{symbol}_*.parquet")))
    if not hits:
        sys.exit(f"no cached ticks for {symbol}")
    frames = []
    for path in hits:
        # tick_cache holds RATES caches under the same naming scheme (M1 OHLC,
        # no bid column) - those are MT5's own bars, not our tick-built ones,
        # and mixing them in would compare the Tester against itself
        import pyarrow.parquet as pq
        if "bid" not in pq.ParquetFile(path).schema.names:
            continue
        t = pd.read_parquet(path, columns=["time", "bid"])
        t["time"] = pd.to_datetime(t["time"])
        t = t[(t["time"] >= lo) & (t["time"] < hi)]
        if len(t):
            frames.append(t)
    if not frames:
        sys.exit(f"cached ticks for {symbol} do not cover {lo}..{hi}")
    t = pd.concat(frames).drop_duplicates(subset="time").sort_values("time")
    t["bar"] = t["time"].dt.floor("1min")
    g = t.groupby("bar")["bid"]
    return pd.DataFrame({"open": g.first(), "high": g.max(),
                         "low": g.min(), "close": g.last(), "ticks": g.count()})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol")
    ap.add_argument("--bars", default=None, help="probe CSV (default: by symbol tag)")
    ap.add_argument("--from", dest="t_from", default=None)
    ap.add_argument("--to", dest="t_to", default=None)
    ap.add_argument("--rows", type=int, default=25)
    args = ap.parse_args()

    path = args.bars or os.path.join(SCRIPTS, f"_flea_probe_bars_{args.symbol}.csv")
    if not os.path.exists(path):
        sys.exit(f"no probe dump at {path} - run scripts/dispatch_flea_probe.py --symbol {args.symbol}")
    probe = pd.read_csv(path)
    probe["bar"] = pd.to_datetime(probe["bar_time"], unit="s")
    probe = probe.drop_duplicates(subset="bar").set_index("bar").sort_index()

    lo = pd.Timestamp(args.t_from) if args.t_from else probe.index.min()
    hi = (pd.Timestamp(args.t_to) if args.t_to else probe.index.max()) + pd.Timedelta(minutes=1)
    probe = probe[(probe.index >= lo) & (probe.index < hi)]
    ours = tick_bars(args.symbol, lo, hi)

    point = symbol_spec.load(args.symbol).point
    both = probe.join(ours, how="inner", lsuffix="_mt5", rsuffix="_py")
    print(f"{args.symbol}  {lo} .. {hi}   point={point}")
    print(f"  probe bars {len(probe)} | tick-built {len(ours)} | matched on time {len(both)}"
          f" | probe-only {len(probe) - len(both)} | ours-only {len(ours) - len(both)}")

    bad = None
    for f in FIELDS:
        d = np.rint((both[f"{f}_mt5"] - both[f"{f}_py"]) / point).astype(int)
        both[f"d_{f}"] = d
        n = int((d != 0).sum())
        print(f"  {f:<6} exact {len(d) - n:>6} / {len(d):<6} differing {n:>4}"
              + (f"   deltas(points) {sorted(pd.Series(d[d != 0]).value_counts().items())}" if n else ""))
        bad = (bad | (d != 0)) if bad is not None else (d != 0)

    rows = both[bad] if bad is not None and bad.any() else both.head(0)
    if len(rows):
        print(f"\n  bars differing in any field (first {args.rows}):")
        print("  bar_time             MT5 o/h/l/c                          py o/h/l/c                           d(points)")
        for t, r in rows.head(args.rows).iterrows():
            mt5 = " ".join(f"{r[f'{f}_mt5']:.5f}" for f in FIELDS)
            py = " ".join(f"{r[f'{f}_py']:.5f}" for f in FIELDS)
            dd = " ".join(f"{int(r[f'd_{f}']):+d}" for f in FIELDS)
            print(f"  {t}  {mt5}   {py}   {dd}   ticks={int(r['ticks'])}")
    # the probe-only / ours-only sets matter as much as the deltas: a bar
    # missing on one side shifts every shift-N lookup after it
    for name, idx in (("probe-only", probe.index.difference(ours.index)),
                      ("ours-only", ours.index.difference(probe.index))):
        if len(idx):
            print(f"\n  {name} bars ({len(idx)}), first {args.rows}: "
                  + ", ".join(str(x) for x in idx[:args.rows]))


if __name__ == "__main__":
    main()
