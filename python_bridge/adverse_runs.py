# -*- coding: utf-8 -*-
"""Adverse-run (no-pullback move) length distributions - the Starik
"rule of 225 pips" quantified (knowledge/starik/drawdown_control.md
#правило-225, HYPOTHESES.md item; user picked this thread 2026-08-02).

The claim: outside of 1-2 medium/long-term reversals a year, directional
moves retrace before hurting a grid - "225 pips" being the canon-era
(2013, majors) practical bound. Already by May-2013 the canon itself
records "400 points without pullback became the norm" - so the rule's N
is an ERA/INSTRUMENT parameter, not a constant. This module measures the
actual distribution: zigzag-decompose a price series into alternating
swings with a retrace threshold R, then look at the swing-length tail
per year and direction, against the pip capacity of real grid sets.

Definitions (documented so the numbers are reproducible):
- Series: per-minute {high, low} built from raw cached ticks (bid) -
  bar-source-independent, works for any symbol with a tick window.
- Zigzag: a DOWN-swing tracks the lowest low L since the last pivot
  high H; the first minute whose high >= L + R ends it (swing length
  H - L, the pullback minute starts an UP-swing from L). Symmetric for
  up-swings. Within one minute the swing-side extreme is applied BEFORE
  the retrace check, which biases toward LONGER runs - conservative for
  capacity planning, and at R >= 25 pips the intraminute ambiguity is
  noise.
- Direction semantics for grids: DOWN-swings stretch BUY grids, UP-swings
  stretch SELL grids (per-side asymmetry is real - see HYPOTHESES h205).
- R (the "saving pullback") should be anchored to the geometry a basket
  actually trades: a pullback of ~TP pips lets a shallow basket close at
  its wavg+TP line; deeper baskets need more - report across an R sweep.

Library-first (GUI-era rule): pure functions here, thin CLI in
scripts/adverse_runs.py.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime

import numpy as np

from . import tick_cache


@dataclasses.dataclass
class Swing:
    direction: int          # +1 up-swing (hurts sell), -1 down-swing (hurts buy)
    start_time: np.datetime64
    end_time: np.datetime64  # time of the pivot EXTREME (not the retrace minute)
    extent: float            # price units, > 0
    minutes: int             # pivot-to-pivot duration


def minute_extremes(times: np.ndarray, prices: np.ndarray):
    """Per-minute (time, high, low) from raw ticks via reduceat - one pass,
    mmap-friendly, no pandas materialization."""
    mins = times.astype("datetime64[m]")
    keys = mins.view("i8")
    starts = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1]])
    high = np.maximum.reduceat(prices, starts)
    low = np.minimum.reduceat(prices, starts)
    return mins[starts], high, low


def zigzag(minute_times, high, low, threshold: float) -> list[Swing]:
    """Alternating-swing decomposition with retrace threshold (price units).

    Seed state is direction-unknown: track running max/min from the first
    minute; the first excursion of `threshold` away from the opposite
    extreme fixes the first swing's direction."""
    n = len(high)
    if n == 0:
        return []
    swings: list[Swing] = []
    # unknown-direction seed
    hi_v, hi_i = high[0], 0
    lo_v, lo_i = low[0], 0
    direction = 0
    i = 1
    while i < n and direction == 0:
        if high[i] > hi_v:
            hi_v, hi_i = high[i], i
        if low[i] < lo_v:
            lo_v, lo_i = low[i], i
        if hi_v - lo_v >= threshold:
            # whichever extreme came LAST determines the current swing
            direction = 1 if hi_i > lo_i else -1
        i += 1

    if direction == 0:
        return []  # the whole series never moved a full threshold

    # current swing: from the opposite extreme to the running extreme
    if direction == 1:
        start_i, ext_v, ext_i = lo_i, hi_v, hi_i
    else:
        start_i, ext_v, ext_i = hi_i, lo_v, lo_i

    while i < n:
        if direction == 1:
            if high[i] > ext_v:
                ext_v, ext_i = high[i], i
            if ext_v - low[i] >= threshold:
                swings.append(Swing(1, minute_times[start_i], minute_times[ext_i],
                                    float(ext_v - low[start_i]),
                                    int(ext_i - start_i)))
                direction, start_i = -1, ext_i
                ext_v, ext_i = low[i], i
        else:
            if low[i] < ext_v:
                ext_v, ext_i = low[i], i
            if high[i] - ext_v >= threshold:
                swings.append(Swing(-1, minute_times[start_i], minute_times[ext_i],
                                    float(high[start_i] - ext_v),
                                    int(ext_i - start_i)))
                direction, start_i = 1, ext_i
                ext_v, ext_i = high[i], i
        i += 1
    # the unfinished final swing is included too (an ongoing adverse run is
    # exactly what capacity planning cares about)
    if direction == 1:
        swings.append(Swing(1, minute_times[start_i], minute_times[ext_i],
                            float(ext_v - low[start_i]), int(ext_i - start_i)))
    else:
        swings.append(Swing(-1, minute_times[start_i], minute_times[ext_i],
                            float(high[start_i] - ext_v), int(ext_i - start_i)))
    return swings


def swing_table(swings: list[Swing], pip_size: float) -> dict:
    """Per (year, direction) tail stats of swing extents, in pips."""
    out: dict = {}
    for s in swings:
        year = int(str(s.end_time)[:4])
        key = (year, "up_hurts_sell" if s.direction == 1 else "down_hurts_buy")
        out.setdefault(key, []).append(s.extent / pip_size)
    table = {}
    for (year, d), vals in sorted(out.items()):
        a = np.array(vals)
        table[f"{year}/{d}"] = {
            "runs": int(a.size),
            "p50": round(float(np.percentile(a, 50)), 1),
            "p90": round(float(np.percentile(a, 90)), 1),
            "p95": round(float(np.percentile(a, 95)), 1),
            "p99": round(float(np.percentile(a, 99)), 1),
            "max": round(float(a.max()), 1),
            "n_over_225": int((a > 225).sum()),
            "n_over_400": int((a > 400).sum()),
        }
    return table


def quantile_of(swings: list[Swing], pip_size: float, level_pips: float) -> float:
    """Which quantile of the whole-window swing distribution `level_pips`
    sits at (the "where does 225 actually lie" number)."""
    a = np.array([s.extent / pip_size for s in swings])
    if a.size == 0:
        return float("nan")
    return round(float((a <= level_pips).mean() * 100.0), 2)


def load_minute_series(symbol: str, date_from: datetime, date_to: datetime):
    """Minute extremes from the cached tick window (bid side - grids fill
    and mark against bid/ask a spread apart; at R >= 25 pips the side is
    immaterial)."""
    ticks = tick_cache.load_or_fetch_mmap(symbol, date_from, date_to, require_cache=True)
    return minute_extremes(ticks["time"].values, ticks["bid"].values)
