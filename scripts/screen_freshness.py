# -*- coding: utf-8 -*-
"""How long is a T41 trendiness verdict good for? Measure it, do not guess.

T-027 needs a freshness ceiling for the screening verdict, and "a month"
was a number nobody had checked. This computes the only thing that
matters: if a verdict recorded H days ago were used TODAY, how often would
it disagree with the screen recomputed today?

METHOD. The screen (scripts/leg_pipeline.py::stage_screen) is the median
one-way run over rolling 3-month windows phased like the walk-forward
folds (anchor 2023-12-01), judged against BASELINE_RUN x TREND_CEILING.
For every as-of day D we reconstruct exactly what stage_screen would have
answered on D: each window contributes the worst one-way run seen in it
UP TO D (>= 200 H1 bars required, same as measure()), and the verdict is
the median once at least 8 windows qualify. The run-so-far is a running
max over the window's bars, so the whole daily grid costs one pass per
symbol instead of one measure() call per day.

That "up to D" matters and is not a technicality: the newest window is
always PARTIAL, and its run keeps growing as bars arrive - so the median
moves between quarterly closes too, not only at them.

RESULT (2026-08-15, 30 symbols with cached H1, 730 daily as-of points
each): disagreement grows 0.76% at 7 days -> 3.15% at 30 -> 6.12% at 91
(the quarterly window step) and saturates near 5-7%. All of it sits in
six symbols whose median is within 0.39 of the threshold 6.63 (NZDUSD
6.62, CADJPY 6.46, GBPJPY 6.33, AUDUSD 6.37, CHFJPY 6.24, AUDCHF); the
p90 drift over 30 days is 0.35, i.e. the same size as their entire
margin. The per-symbol medians reproduce stage_screen exactly (AUDNZD
3.48, GBPJPY 6.33, XAUUSD 12.75), which is what makes the reconstruction
trustworthy.

    python -X utf8 scripts/screen_freshness.py
    python -X utf8 scripts/screen_freshness.py --symbols GBPJPY XAUUSD --days 365
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CACHE = os.path.join(ROOT, "tick_cache")
DAY = 86400
MIN_BARS = 200            # same floor as stress_windows.measure()
MIN_WINDOWS = 8           # same floor as leg_pipeline.stage_screen()
HORIZONS = (7, 14, 21, 30, 45, 60, 91, 120, 182)


def _stress_windows():
    import importlib.util
    sp = importlib.util.spec_from_file_location(
        "sw", os.path.join(ROOT, "scripts", "stress_windows.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def cached_symbols() -> list[str]:
    out = set()
    for p in glob.glob(os.path.join(CACHE, "*_H1_*_rates.parquet")):
        m = re.match(r"^([A-Z]{6})_H1_", os.path.basename(p))
        if m:
            out.add(m.group(1))
    return sorted(out)


def run_curves(sw, symbol: str, anchor: str = "2023-12-01"):
    """Per window: (bar times as epoch seconds, run-so-far in percent).

    run-so-far is monotone by construction - the worst one-way excursion
    cannot un-happen - which is what makes the daily grid cheap.
    """
    import numpy as np
    import pandas as pd
    df = sw._load_h1(symbol)
    if df is None:
        return None
    out = []
    for a, b in sw.rolling_windows(df, anchor=anchor):
        g = df[(df["dt"] >= pd.Timestamp(a, tz="UTC"))
               & (df["dt"] < pd.Timestamp(b, tz="UTC"))]
        if len(g) < MIN_BARS:
            continue
        c = g["close"].to_numpy()
        dn = (1 - c / np.maximum.accumulate(c)) * 100
        up = (c / np.minimum.accumulate(c) - 1) * 100
        run = np.maximum(np.maximum.accumulate(dn), np.maximum.accumulate(up))
        out.append(((g["dt"].astype("int64") // 10 ** 9).to_numpy(), run))
    return out or None


def verdict_at(curves, when: int) -> float | None:
    """What stage_screen would have answered on day `when`, or None."""
    import numpy as np
    vals = []
    for ts, run in curves:
        k = int(np.searchsorted(ts, when, side="right"))
        if k >= MIN_BARS:
            vals.append(float(run[k - 1]))
    return statistics.median(vals) if len(vals) >= MIN_WINDOWS else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", nargs="*", default=None)
    ap.add_argument("--days", type=int, default=730,
                    help="длина сетки as-of дней назад от конца данных")
    a = ap.parse_args(argv)

    from scripts.leg_pipeline import BASELINE_RUN, TREND_CEILING
    thr = round(BASELINE_RUN * TREND_CEILING, 2)
    sw = _stress_windows()
    symbols = [s.upper() for s in (a.symbols or cached_symbols())]

    curves = {}
    for s in symbols:
        c = run_curves(sw, s)
        if c:
            curves[s] = c
    if not curves:
        print("нет символов с кэшем H1")
        return 1

    # СЕТКА У КАЖДОГО СИМВОЛА СВОЯ, до его собственного последнего бара.
    # Общий конец (min по символам) обрезал бы всех по самому тонкому кэшу:
    # золото показывало 10.79 вместо своих 12.75 - то есть таблица врала бы
    # про единственный символ, ради которого ворота и заводились.
    series = {}
    for s, c in curves.items():
        end = max(ts[-1] for ts, _ in c)
        grid = list(range(end - a.days * DAY, end + 1, DAY))
        series[s] = (grid, [verdict_at(c, d) for d in grid])

    print(f"порог {thr} (BASELINE_RUN {BASELINE_RUN} x {TREND_CEILING}), "
          f"символов {len(curves)}, сетка {a.days} дн. на символ")
    print(f"\n{'символ':8} {'медиана':>8} {'запас':>7}")
    for s, (_, ser) in sorted(series.items()):
        last = next((v for v in reversed(ser) if v is not None), None)
        if last is None:
            continue
        print(f"{s:8} {last:8.2f} {thr - last:7.2f}")

    print(f"\n{'H, дн.':>7} {'расх.max':>9} {'p90':>6} {'медиана':>8} "
          f"{'смен вердикта':>14} {'доля':>7}  символы")
    for h in HORIZONS:
        drift, flips, total, who = [], 0, 0, set()
        for s, (grid, ser) in series.items():
            for i in range(len(grid) - h):
                lo, hi = ser[i], ser[i + h]
                if lo is None or hi is None:
                    continue
                total += 1
                drift.append(abs(hi - lo))
                if (lo < thr) != (hi < thr):
                    flips += 1
                    who.add(s)
        if not drift:
            continue
        drift.sort()
        print(f"{h:7} {max(drift):9.2f} {drift[int(0.9 * len(drift))]:6.2f} "
              f"{drift[len(drift) // 2]:8.2f} {flips:14} "
              f"{100 * flips / max(total, 1):6.2f}%  {' '.join(sorted(who))}")
    print("\nЧитается так: вердикт, пролежавший H дней, расходится с сегодняшним "
          "пересчётом в указанной доле случаев.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
