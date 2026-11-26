# -*- coding: utf-8 -*-
"""T40: grid geometry normalized to volatility, geometry_scale = ATR(window)
/ ATR(base).

WHY. Every pip-denominated axis of the grid - step, take-profit, the
ladder's add-pips - is a fixed number of pips, while the thing it is
supposed to fit moved by a factor of three IN BOTH DIRECTIONS over four
years: gold's one-sided quarterly move grew 10% -> 33%, the majors' fell
7% -> 3% (trend screening, 2026-08-08). A grid with one step in a calm
and in a trending regime is two different strategies under one name.

WHAT THIS IS NOT. It is NOT a wider search space. T26 measured that
search intensity alone HURTS out of sample (the same space at 150 trials
lost where 35 trials won), so this ships as a per-window TRANSFORM of the
existing bands - same width in scaled units, same trial budget, same
seed. The A/B differs in exactly one thing: whether the band is scaled.

WHAT TO MEASURE. Transfer IS -> OOS, not the sum: the expectation is that
a config found on a scaled window carries to the next window because the
next window's geometry is scaled too. Judge with scripts/wf_compare.py,
which decomposes IS and OOS instead of reporting the ratio (a wider IS
raises the denominator and fakes a fall).

    python -X utf8 scripts/geometry_scale.py EURCAD 2022-06-01 2023-12-01
    python -X utf8 scripts/geometry_scale.py EURCAD --report   # all folds
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

ATR_PERIOD = 14          # Wilder, on H1 bars - the lab's standard indicator

#: The ONLY axes that are denominated in pips. Everything else in the
#: search space is an index (which ladder knee), a coefficient (lot
#: multiplier) or a count - scaling those would not normalize geometry,
#: it would silently redesign the ladder.
PIP_AXES = ("grid_step_base_pips", "take_proffit_base_pips",
            "grid_add_pips_base", "grid_level2_add_pips_base")

#: Guard rails on the scale itself. A window three times more volatile
#: than the base is a real regime change; a scale of 5 is a data defect
#: (a hole, a spread seam, a bad H1 vintage) and must not silently
#: redesign the grid. Clamped, and the clamp is reported.
SCALE_MIN, SCALE_MAX = 0.4, 2.5


def h1_atr_pips(symbol: str, date_from: str, date_to: str,
                period: int = ATR_PERIOD) -> float:
    """Mean ATR over the window, in PIPS, from the local H1 cache only.

    Cache-only by construction (require_cache=True): computing a scale is
    a planning step that must never block on a broker fetch, and the H1
    vintages for every leg already span the whole walk-forward range.
    """
    from python_bridge import tick_cache
    from python_bridge.indicators import atr

    df = tick_cache.load_or_fetch_rates(
        symbol, "H1", datetime.fromisoformat(date_from),
        datetime.fromisoformat(date_to), require_cache=True)
    if df is None or len(df) < period * 4:
        raise ValueError(f"{symbol} {date_from}..{date_to}: слишком мало "
                         f"H1-баров ({0 if df is None else len(df)})")
    pip = tick_cache.load_pip_size(symbol)
    if not pip:
        raise ValueError(f"{symbol}: не определить размер пипса")
    return float(atr(df, period).dropna().mean()) / pip


def scale_for(symbol: str, is_from: str, is_to: str,
              base_from: str, base_to: str) -> tuple:
    """(scale, detail) for one fold window against the base window."""
    a_win = h1_atr_pips(symbol, is_from, is_to)
    a_base = h1_atr_pips(symbol, base_from, base_to)
    if a_base <= 0:
        raise ValueError(f"{symbol}: ATR базового окна = {a_base}")
    raw = a_win / a_base
    scale = min(SCALE_MAX, max(SCALE_MIN, raw))
    detail = (f"ATR окна {a_win:.2f} пипс / базы {a_base:.2f} = {raw:.3f}"
              + (f" -> зажато в {scale:.3f}" if scale != raw else ""))
    return scale, detail


def scaled_bounds(symbol: str, scale: float, base_bands: dict | None = None,
                  sides: tuple = ("buy", "sell")) -> dict:
    """The pip bands of `symbol`, multiplied by `scale`, per side.

    Shape is the driver's own {field: {"lo": .., "hi": ..}}. Values are
    rounded, not truncated: the sampler calls trial.suggest_int and
    int() truncates toward zero, which would bias every scaled band
    downward by up to a pip on both ends.

    A lower bound is never allowed to reach the upper one - a collapsed
    band is not a narrower search, it is a pinned constant, and that
    silently turns an axis off.
    """
    if base_bands is None:
        from python_bridge.config import search_band
        base_bands = dict(search_band(symbol))
    out = {}
    for axis in PIP_AXES:
        if axis not in base_bands:
            continue
        lo, hi = base_bands[axis]
        s_lo, s_hi = int(round(lo * scale)), int(round(hi * scale))
        if s_hi <= s_lo:
            s_hi = s_lo + 1
        for side in sides:
            out[f"{axis}_{side}"] = {"lo": s_lo, "hi": s_hi}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("symbol")
    ap.add_argument("is_from", nargs="?", default=None)
    ap.add_argument("is_to", nargs="?", default=None)
    ap.add_argument("--base-from", default="2022-06-01",
                    help="base window start (default = fold0 IS start)")
    ap.add_argument("--base-to", default="2023-12-01",
                    help="base window end (default = fold0 IS end)")
    ap.add_argument("--report", action="store_true",
                    help="scale of every 18m/3m fold of the standard grid")
    a = ap.parse_args()

    if a.report:
        from dateutil.relativedelta import relativedelta
        start = datetime.fromisoformat(a.base_from)
        print(f"{a.symbol}: база {a.base_from}..{a.base_to}")
        print(f"{'fold':6} {'IS окно':26} {'scale':>7}  детали")
        for i in range(10):
            f_from = start + relativedelta(months=3 * i)
            f_to = f_from + relativedelta(months=18)
            try:
                sc, detail = scale_for(a.symbol, f_from.strftime("%Y-%m-%d"),
                                       f_to.strftime("%Y-%m-%d"),
                                       a.base_from, a.base_to)
                print(f"fold{i:<2} {f_from:%Y-%m-%d}..{f_to:%Y-%m-%d} "
                      f"{sc:>7.3f}  {detail}")
            except Exception as e:                    # noqa: BLE001
                print(f"fold{i:<2} {f_from:%Y-%m-%d}..{f_to:%Y-%m-%d} "
                      f"{'-':>7}  {type(e).__name__}: {str(e)[:70]}")
        return 0

    if not (a.is_from and a.is_to):
        print("укажи окно (from to) или --report")
        return 2
    sc, detail = scale_for(a.symbol, a.is_from, a.is_to, a.base_from, a.base_to)
    print(f"{a.symbol} {a.is_from}..{a.is_to}: scale {sc:.3f}  ({detail})")
    for f, b in sorted(scaled_bounds(a.symbol, sc).items()):
        print(f"  {f:32} {b['lo']:>4} .. {b['hi']:>4}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
