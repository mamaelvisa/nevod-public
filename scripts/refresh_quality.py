# -*- coding: utf-8 -*-
"""Recompute a window's .quality.json from the ticks already on disk
(2026-08-04). METADATA ONLY - the parquet is opened read-only and never
rewritten, so this cannot lose data.

Why it is needed: quality files written before the holiday-tagging fix
(2026-07-27) carry Christmas/New-Year closures as UNTAGGED gaps. The data
gate then treats an 82h holiday closure as a 48h+ non-holiday DEFECT and
refuses the window - the whole JPY block sat blocked on this while the
ticks were perfectly fine. Re-running detect_gaps + _tag_known_holiday_gaps
through the current code fixes the label without touching a single tick.

  python -X utf8 scripts/refresh_quality.py AUDJPY CADJPY ...   # dry-run
  python -X utf8 scripts/refresh_quality.py --apply AUDJPY ...
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CACHE = os.path.join(ROOT, "tick_cache")

from python_bridge import tick_cache  # noqa: E402


def blocking(gaps) -> list:
    return [g for g in gaps
            if (g.get("duration_hours") or 0) >
            (120.0 if g.get("holiday") else 48.0)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("symbols", nargs="+")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    for sym in args.symbols:
        for full in sorted(glob.glob(os.path.join(CACHE, f"{sym}_2022-*.parquet"))):
            qp = full + ".quality.json"
            old = json.load(open(qp, encoding="utf-8")) if os.path.exists(qp) else {}
            old_block = len(blocking(old.get("gaps") or []))
            times = pd.read_parquet(full, columns=["time"])["time"].values
            base = os.path.basename(full).split("_")
            # T-241: the window bounds make a short head/tail a gap too - the
            # old boundless call is why 370 sidecars said "gaps: []" about a
            # tape that ended 51 days early.
            gaps = tick_cache.detect_gaps(times, date_from=pd.Timestamp(base[1]), date_to=pd.Timestamp(base[2]))
            q = tick_cache._quality_from_gaps(
                sym, gaps, pd.Timestamp(base[1]), pd.Timestamp(base[2]))
            new_block = len(blocking(q.get("gaps") or []))
            keep_stamp = {k: v for k, v in old.items()
                          if k.startswith("verified")}
            q.update(keep_stamp)
            print(f"{sym}: блокирующих дыр {old_block} -> {new_block} "
                  f"(всего {len(q.get('gaps') or [])})")
            if args.apply:
                tick_cache._write_quality(full, q)
                print("   записано")


if __name__ == "__main__":
    main()
