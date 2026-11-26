# -*- coding: utf-8 -*-
"""Seasonal "calm market" study (user 2026-08-02): is there a stable
season when the market doesn't rip grids ("trade 3-4 months a year"), for
which pairs, and is a seasonal set regime warranted? The user deliberately
did NOT name the alleged period — the data speaks first.

Method (Layer 1, no backtests):
- per symbol, minute extremes from cached ticks; zigzag swings at a
  CYCLE scale (grid-TP-like threshold) — their rate per day is the grid's
  collection proxy; MONSTER swings (capacity-scale extent) are the
  grid-rippers; median daily range = turbulence.
- news exclusion ("мы их не торгуем"): swings STARTING inside the
  recommended pause windows (FOMC day..+2, NFP day — scripts/news_profile
  verdict) are dropped, and those days are removed from day counts.
  Study window ends 2026-01 (honest FOMC calendar coverage).
- REGIME-DRIFT CONTROL: absolute monthly stats are swamped by regime
  (gold's 2025-26 vol dwarfs any season), so months are RANKED WITHIN
  EACH YEAR (1 = calmest by monster rate) and ranks aggregated across
  years; a "calm season" must be consistently low-ranked in >= 3 of 4
  years, not merely low on average. Months with < 10 trading days in a
  year (window edges) are skipped.

  python -X utf8 scripts/seasonal_calm.py --symbol XAUUSD
  (FX pairs use pip thresholds, XAU percent — see THRESHOLDS)
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge import adverse_runs, news_windows, tick_cache  # noqa: E402

D_FROM = datetime(2022, 6, 1)
D_CUT = datetime(2026, 1, 31)

# (cycle_threshold, monster_threshold): FX in pips, XAU in percent
THRESHOLDS = {
    "XAUUSD": {"pct": (0.5, 2.0)},
    "_fx": {"pips": (25.0, 225.0)},
}


def month_key(t: np.datetime64) -> tuple[int, int]:
    s = str(t)
    return int(s[:4]), int(s[5:7])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", default="XAUUSD")
    args = ap.parse_args()
    sym = args.symbol

    times, high, low = adverse_runs.load_minute_series(sym, D_FROM, datetime(2026, 7, 28))
    keep = times <= np.datetime64(D_CUT)
    times, high, low = times[keep], high[keep], low[keep]

    spec = THRESHOLDS.get(sym, THRESHOLDS["_fx"])
    if "pct" in spec:
        cyc_thr = np.log1p(spec["pct"][0] / 100.0)
        mon_x = spec["pct"][1]
        swings = adverse_runs.zigzag(times, np.log(high), np.log(low), cyc_thr)
        extent_of = [ (np.exp(s.extent) - 1) * 100 for s in swings ]
        unit = "%"
    else:
        pip = tick_cache.load_pip_size(sym)
        swings = adverse_runs.zigzag(times, high, low, spec["pips"][0] * pip)
        extent_of = [ s.extent / pip for s in swings ]
        mon_x = spec["pips"][1]
        unit = "p"

    wins = news_windows.windows(D_FROM, datetime(2026, 2, 1))
    # news DAYS to exclude: FOMC day..+2 and NFP day (day-granular)
    news_days = set()
    for iso in news_windows.FOMC_DATES:
        d = np.datetime64(iso)
        for k in range(0, 3):
            news_days.add(str(d + np.timedelta64(k, "D")))
    for nd in news_windows.nfp_dates(2022, 2026):
        news_days.add(str(nd))

    # trading days per (year, month), news days excluded
    days = np.unique(times.astype("datetime64[D]"))
    dcount: dict[tuple[int, int], int] = {}
    for d in days:
        if str(d) in news_days:
            continue
        dcount[month_key(d)] = dcount.get(month_key(d), 0) + 1

    # per (year, month): swing extents (danger = their p95 — continuous,
    # unlike a monster threshold that degenerates to all-zero on FX) and
    # counts; news-started swings dropped
    cyc: dict[tuple[int, int], int] = {}
    mon: dict[tuple[int, int], int] = {}
    exts: dict[tuple[int, int], list] = {}
    for s, ext in zip(swings, extent_of):
        if str(s.start_time.astype("datetime64[D]")) in news_days:
            continue
        k = month_key(s.start_time)
        cyc[k] = cyc.get(k, 0) + 1
        exts.setdefault(k, []).append(ext)
        if ext > mon_x:
            mon[k] = mon.get(k, 0) + 1

    years = sorted({y for (y, m) in dcount})
    print(f"[calm] {sym}: cycle thr {spec.get('pct', spec.get('pips'))[0]}{unit}, "
          f"monster > {mon_x}{unit}; news days excluded: {len(news_days)}")

    # within-year ranks by p95 swing extent (1 = calmest year-month)
    year_rank: dict[tuple[int, int], int] = {}
    p95: dict[tuple[int, int], float] = {}
    ranks: dict[int, list[int]] = {m: [] for m in range(1, 13)}
    for y in years:
        vals = {}
        for m in range(1, 13):
            nd = dcount.get((y, m), 0)
            ee = exts.get((y, m), [])
            if nd >= 10 and len(ee) >= 20:
                vals[m] = float(np.percentile(ee, 95))
                p95[(y, m)] = vals[m]
        order = sorted(vals, key=lambda m: vals[m])
        for r, m in enumerate(order, 1):
            ranks[m].append(r)
            year_rank[(y, m)] = r
    hdr = " ".join(f"{y%100:02d}:p95 rk" for y in years)
    print(f"\n{'mon':>3} | {hdr} | {'meanRk':>6} {'calmIn':>6} "
          f"{'mon/d':>6} {'cyc/day':>8}")
    for m in range(1, 13):
        cells = []
        for y in years:
            if (y, m) in p95:
                cells.append(f"{p95[(y, m)]:6.1f} {year_rank[(y, m)]:2d}")
            else:
                cells.append(" " * 9)
        if not ranks[m]:
            continue
        mean_rank = float(np.mean(ranks[m]))
        low_in = sum(1 for r in ranks[m] if r <= 4)
        mm = [(y, m) for y in years if dcount.get((y, m), 0) >= 10]
        mon_rate = float(np.mean([mon.get(k, 0) / dcount[k] for k in mm])) if mm else 0.0
        cyc_rate = float(np.mean([cyc.get(k, 0) / dcount[k] for k in mm])) if mm else 0.0
        print(f"{m:>3} | {' '.join(cells)} | {mean_rank:6.1f} "
              f"{low_in}/{len(ranks[m]):>2} {mon_rate:6.2f} {cyc_rate:8.2f}")


if __name__ == "__main__":
    main()
