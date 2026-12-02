# -*- coding: utf-8 -*-
"""T-678 LONG-BAR WORLD: the AR(1) no-drift world for the first rung (the 2-year early
sub-window 2010-05-20..2012-05-20), the t678_null_campaign's arm-A builder parameterized by
the era constants. Written under the real EURUSD symbol in the EMPTY cache window (the real
coverage starts 2022-06 - no collision).

    python -X utf8 scripts/t678_longbar_world.py --generate
    python -X utf8 scripts/t678_longbar_world.py --self-test
"""
# table:ok - the world generator, not a verdict table
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import numpy as np                  # noqa: E402
import pandas as pd                 # noqa: E402
import t678_null_campaign as NC     # noqa: E402

# the first rung (note_1126longbar): the 2-year sub-window, the lead-in per the t678 shape
ANCHOR = dt.datetime(2010, 5, 7, 0, 0)           # Friday, 13 days before the window
WINDOW_FROM = dt.datetime(2010, 5, 20, 0, 0)
WINDOW_TO = dt.datetime(2012, 5, 20, 0, 0)
GRACE_DAYS = 21
FETCH_TO = WINDOW_TO + dt.timedelta(days=GRACE_DAYS)
PIP = 1e-4
POINT = PIP / 10.0
SPREAD_POINTS = 2
MID0 = 1.08          # the t678's arm-A anchor price


def ar1_stream(seed: int):
    """The arm-A stream parameterized by the era: one minute tick, no drift, the era's
    realized daily vol from the terminal."""
    sigma_day = NC.realized_daily_vol(NC.BASE_SYMBOL, WINDOW_FROM, WINDOW_TO)
    sigma_min = sigma_day / np.sqrt(1440.0)
    rng = np.random.default_rng(seed)
    minutes = NC.weekday_minutes(ANCHOR, FETCH_TO)
    r = rng.normal(0.0, sigma_min, len(minutes))
    mid = MID0 * np.exp(np.cumsum(r))
    bid = np.floor((mid - SPREAD_POINTS * POINT) / POINT) * POINT
    ask = np.ceil((mid + SPREAD_POINTS * POINT) / POINT) * POINT
    minutes = minutes + rng.integers(0, 60_000, len(minutes)) * 10**6
    return minutes, bid, ask, sigma_day


def generate(seed: int = 20281128) -> int:
    t, b, a, sd = ar1_stream(seed)
    # the t678's write_world reads ITS module constants (the 2020 window) - point them at the
    # first-rung window for the duration of the call (named, not hidden)
    NC.WINDOW_FROM, NC.FETCH_TO = WINDOW_FROM, FETCH_TO
    res = NC.write_world(NC.BASE_SYMBOL, t, b, a, {"sigma_day": round(sd, 6)})
    print(f"[world] {WINDOW_FROM.date()}..{WINDOW_TO.date()}: ticks {len(t)}, "
          f"sigma_day {sd:.6f}, cache entry {res}")
    return 0


def self_test() -> int:
    t, b, a, sd = ar1_stream(1)
    assert len(t) == len(b) == len(a) > 500_000, len(t)      # ~2 years of weekday minutes
    assert sd > 0, sd
    assert t[0] >= int(pd.Timestamp(ANCHOR).value), t[0]
    print("самопроверка t678_longbar_world: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-678 long-bar world")
    ap.add_argument("--generate", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.generate:
        return generate()
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
