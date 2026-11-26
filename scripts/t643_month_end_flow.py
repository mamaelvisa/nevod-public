# -*- coding: utf-8 -*-
"""T-643 MONTH-END FX FLOW: does the USD move into the London 4pm fix of the last trading day against the month's US-minus-foreign
equity return (Melvin and Prins 2015), and does it pay one Robo spread? ZERO engine, no grid, no selection.

THE HYPOTHESIS (literature). Foreign holders of US equities hedge the USD value of their holding; when US equities beat foreign
equities over a month, the hedge is too small at the month end and the hedgers SELL USD forward at the month-end WM/R 4pm London fix,
so the USD tends to weaken into that fix and to recover after it (the mirror when US equities lag). The sign tested here: US
outperformance -> USD DOWN before the fix (a NEGATIVE slope of the USD move on the equity signal).

DATA AND CLOCKS (each stated and checked in section 1 of the report):
  FX: hourly MID points built from TICKS by scripts/t584_step_scale_audit.build_grid (the same minute grid as T-584 / T-587), cached in
    logs/t643_hours/<PAIR>_<era>.npz: the mid at every full-hour start of the stored clock (last mid of minute hh:00) and the mean
    spread of the following 60 minutes. Eras of T-584: early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01 = Dukascopy monthly
    tick files D:/Nevod_tick_cache_duka_hist (converted at download to the broker SERVER clock, scripts/fetch_dukascopy_ticks.py), ours
    2022-06-01..2026-07-15 = the Robo tape D:/Nevod_tick_cache (SERVER clock). Server clock = EET/EEST by the European rule (UTC+2
    winter, UTC+3 summer); London = GMT/BST by the same European rule, so a weekday London hour h is ALWAYS server hour h+2 (asserted in
    the self-test over 2010-2026, and the NFP check in section 1 measures it on the tape). The H1 BID rates files are NOT used: their
    bid bars carry the rollover spread as a fake move (T-587, memory nevod-bid-bars-rollover-artifact).
    Pairs: EURUSD USDJPY USDCAD USDCHF NZDUSD on all eras; GBPUSD only on ours (no Dukascopy history on disk); AUDUSD is out (its Robo
    tape ends 2022-08-13).
  EQUITY: Dukascopy H1 BID bars D:/Nevod_duka_bars/bars/{US500,DE40,JP225}_H1.parquet (UTC epoch of the hour start, traded rows only;
    US500 and JP225 from 2011-09-18, DE40 from 2013-10-01, all to 2022-06-30) for month-ends before 2022-06-01; Robo D1 bars
    D:/Nevod_robo_bars/.US500Cash_D1.parquet and .DE40Cash_D1.parquet (bar open in SERVER time, server-day bars) for month-ends from
    2022-06. No JP225 on Robo: on ours the foreign index of EVERY pair is DE40 (DEBT T-643: a Dukascopy JP225 H1 fetch 2022-07..2026-07).

THE SIGNAL (no look-ahead). For the month-end day T (the last weekday of the month): x = r(US500) - r(FOREIGN), percent, local-currency
  index returns from the close of T_prev (the last weekday of the previous month) to the close of T-1 (the weekday before T). Close of a
  day d: Dukascopy = the close of the last traded H1 bar that ENDS at or before 21:00 UTC of d (within 4 days); Robo = the close of the
  last D1 bar whose server date is <= d (within 5 days; the server day ends 21:00/22:00 UTC). Both are before the first FX point used on
  T (00:00 London = 23:00/00:00 UTC). FOREIGN: EURUSD -> DE40; USDJPY -> JP225; USDCAD USDCHF NZDUSD GBPUSD -> the mean of DE40 and
  JP225 returns where both exist, else the one that exists (2011-10..2013-09: JP225 only; ours: DE40 only). EURUSD has no signal before
  DE40 starts (months dropped and counted).
THE FX MOVES, USD direction (positive = USD up: -1 x the pair's move for EURUSD GBPUSD NZDUSD, +1 for USDJPY USDCAD USDCHF), mid to mid,
  in pips and in basis points of the start price, on the day T in LONDON time:
    pre   08:00 -> 16:00   (London open to the fix)          tofix 00:00 -> 16:00 (the whole day up to the fix: P1's wording)
    post  16:00 -> 20:00   (after the fix)                    day   00:00 -> 20:00 (the whole London day the tape has: 24:00 on a
                                                                     Friday is after the weekly close)
  The fix is 15:57:30-16:02:30; the 16:00 point is the last mid of minute 16:00, so 'pre' ends inside the fix window.
STATISTICS. Per pair: OLS slope beta of the USD move (pips) on x (pips per 1 percent of signal); sign agreement = share of months with
  sign(move) = -sign(x) (the literature sign); the RULE's gross = -sign(x) x move (sell USD when x > 0, buy when x < 0), its mean in
  pips and in SPREADS OF THE BOOK (Robo median spread per pair, docs/reports/T215_tape_spreads.json; USDCHF is absent there and takes
  the median hourly mean spread of its own Robo tape, printed next to the T215 values of the others); net = gross / spread - 1 (one
  spread per round trip), and net after spread + commission 0.001 percent of notional per side (the engine's default,
  symbol_spec.py:131, an assumption). t of beta, of the gross mean and of the agreement share: CLUSTER (month block) bootstrap, B=2000,
  the whole month resampled with all its pairs. Pooled: all pair-months, the move in bp (beta in bp per 1 percent), the gross in
  spreads, clusters = months. Halves (by T): H1 2011-2016 (Dukascopy; 2011-10..2016-12 minus 2014-12), H2 2017-01..2022-04
  (Dukascopy), H3 2022-06..2026-06 (Robo tape). 'hist' = H1+H2.
CONTROLS.
  (a) RANDOM-DAY control: every weekday that is neither among the first 3 nor the last 3 weekdays of its month, with ITS OWN signal built
      the same way (index closes from the weekday at or before d minus one calendar month to d-1): the same windows, the same statistics,
      clusters = months. (a2) placebo rank: 500 draws of ONE random such day per month (the same day for all pairs); p = the share of
      draws whose pooled beta is at or below the month-end beta (literature direction), and the same for the rule's gross in spreads.
  (b) PLANTED positive control: on the placebo draws (real moves, real signals, no month end), a gross of s BASIS POINTS is planted
      in the literature direction (move - s x sign(x)); 200 draws per level s = 0, 1, 2, 4, 8, 16 bp pooled (0, 4, 8, 16, 32 bp per
      pair, 100 draws); detection = the instrument's own bootstrap t of the gross >= 2 (and, separately, the pooled beta t <= -2); the
      level is also printed in spreads of the book (1 bp is 2-11 Robo spreads). A 'no' reads 'no above the s detected 80 percent of the
      time'. (The first run planted 0.25-2 SPREADS and detected nothing above the false-alarm rate: a spread is 0.1-0.5 pip against an
      8-hour move sd of 25-55 pips, so the levels were re-set in bp before the counted run.)
CLOCK CHECKS (section 1): the last full hour before every weekend must be 20 UTC in US summer and 21 UTC in US winter (the 17:00 New
  York close), counted apart on the weeks when the US and European clocks disagree (a 'New York + 7' tape fails exactly those); the
  Dukascopy index files' emptiest hour Tue-Thu must be the CFD daily break 21 / 22 UTC; Robo D1 against Dukascopy H1 day by day.
THE RULE TABLE (section 7): one trade per month-end, entry at 08:00 London on T in the signal's direction, exit at 16:00 (the pre
  window); also the 00:00 entry (the tofix window). Trades = months.

    python -X utf8 scripts/t643_month_end_flow.py --self-test
    python -X utf8 scripts/t643_month_end_flow.py --mini        # judged mini-run: builds ONE new cell (USDCHF ours) and reads it
    python -X utf8 scripts/t643_month_end_flow.py --prepare     # all 16 cells from the ticks (one process, resumable)
    python -X utf8 scripts/t643_month_end_flow.py --report [--no-write]

table:ok - no lever and no baseline arm: the rows are regressions of a market move on a signal, every row carries n months (= trades
  of the one-trade rule), the gross is decomposed into pips and spreads and the cost is printed separately.
rank:ok - nothing is selected or ranked: every pair, half and window is printed; the signal, windows and rule were fixed before the run.
leg:ok - the unit is the pair: every verdict is per pair and half first; the pooled number is a reference, as the leg rule says.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE = os.path.join(ROOT, "logs", "t643_hours")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T643_month_end_flow.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T643_month_end_flow.json")
IDX_DIR = r"<DATA>\duka_bars\bars"
ROBO_BARS = r"<DATA>\robo_bars"
SPREADS_JSON = os.path.join(ROOT, "docs", "reports", "T215_tape_spreads.json")

PAIRS_HIST = ("EURUSD", "USDJPY", "USDCAD", "USDCHF", "NZDUSD")
PAIRS_ALL = PAIRS_HIST + ("GBPUSD",)
ERAS = ("early", "mid", "ours")
USD_SIGN = {"EURUSD": -1, "GBPUSD": -1, "NZDUSD": -1, "USDJPY": 1, "USDCAD": 1, "USDCHF": 1}
FOREIGN = {"EURUSD": ("DE40",), "USDJPY": ("JP225",), "USDCAD": ("DE40", "JP225"), "USDCHF": ("DE40", "JP225"),
           "NZDUSD": ("DE40", "JP225"), "GBPUSD": ("DE40", "JP225")}
WINDOWS = {"pre": (8, 16), "tofix": (0, 16), "post": (16, 20), "day": (0, 20)}
HALVES = (("H1", "2011-01-01", "2017-01-01"), ("H2", "2017-01-01", "2022-06-01"), ("H3", "2022-06-01", "2026-08-01"))
ROBO_FROM = dt.date(2022, 6, 1)               # month-ends from here: Robo FX tape and Robo D1 equity
COMM_PCT = 0.001                              # percent of notional per side (engine default, an assumption)
BOOT = 2000
PLACEBO_DRAWS = 500
PLANT_DRAWS = 200
PLANT_BOOT = 400
PLANT_LEVELS = (0.0, 1.0, 2.0, 4.0, 8.0, 16.0)          # basis points of price (the equivalent in spreads is printed)
PAIR_PLANT_LEVELS = (0.0, 4.0, 8.0, 16.0, 32.0)
SEED = 6430


def pip_of(sym: str) -> float:
    return 0.01 if sym.endswith("JPY") else 0.0001


# --- clocks ----------------------------------------------------------------------------------------------------

def last_sunday(y: int, m: int) -> dt.date:
    d = dt.date(y, m, calendar.monthrange(y, m)[1])
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)


def eu_summer_utc(utc: int) -> bool:
    """True when the European summer time is in force at this UTC epoch (01:00 UTC last Sunday of March .. 01:00 UTC last Sunday of
    October): BST in London, EEST (UTC+3) on the server clock."""
    y = time.gmtime(int(utc)).tm_year
    a = calendar.timegm((y, 3, last_sunday(y, 3).day, 1, 0, 0))
    b = calendar.timegm((y, 10, last_sunday(y, 10).day, 1, 0, 0))
    return a <= utc < b


def london_to_utc(d: dt.date, hour: int) -> int:
    """UTC epoch of London wall-clock hour `hour` (0..24) of the date d (a weekday: the clock never changes on a weekday)."""
    noon = calendar.timegm((d.year, d.month, d.day, 12, 0, 0))
    return calendar.timegm((d.year, d.month, d.day, 0, 0, 0)) + hour * 3600 - (3600 if eu_summer_utc(noon) else 0)


def utc_to_server(utc: int) -> int:
    return int(utc) + (3 if eu_summer_utc(utc) else 2) * 3600


def london_to_server(d: dt.date, hour: int) -> int:
    return utc_to_server(london_to_utc(d, hour))


def us_dst(d: dt.date) -> bool:
    """US daylight time on date d (2007 rule: second Sunday of March .. first Sunday of November)."""
    mar = dt.date(d.year, 3, 8)
    mar += dt.timedelta(days=(6 - mar.weekday()) % 7)
    nov = dt.date(d.year, 11, 1)
    nov += dt.timedelta(days=(6 - nov.weekday()) % 7)
    return mar <= d < nov


# --- calendar --------------------------------------------------------------------------------------------------

def last_weekday(y: int, m: int) -> dt.date:
    d = dt.date(y, m, calendar.monthrange(y, m)[1])
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def prev_weekday(d: dt.date) -> dt.date:
    d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def weekday_at_or_before(d: dt.date) -> dt.date:
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


def month_back(d: dt.date) -> dt.date:
    """The weekday at or before d minus one calendar month (day clipped to the month's length)."""
    y, m = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    return weekday_at_or_before(dt.date(y, m, min(d.day, calendar.monthrange(y, m)[1])))


def month_weekdays(y: int, m: int) -> list:
    out = []
    for k in range(1, calendar.monthrange(y, m)[1] + 1):
        d = dt.date(y, m, k)
        if d.weekday() < 5:
            out.append(d)
    return out


def month_ends(lo: dt.date, hi: dt.date) -> list:
    out = []
    y, m = lo.year, lo.month
    while (y, m) <= (hi.year, hi.month):
        T = last_weekday(y, m)
        if lo <= T < hi:
            out.append(T)
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def placebo_days(lo: dt.date, hi: dt.date) -> list:
    """Weekdays that are neither among the first 3 nor the last 3 weekdays of their month."""
    out = []
    y, m = lo.year, lo.month
    while (y, m) <= (hi.year, hi.month):
        w = month_weekdays(y, m)
        out += [d for d in w[3:-3] if lo <= d < hi]
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def half_of(d: dt.date) -> str | None:
    s = d.isoformat()
    for name, a, b in HALVES:
        if a <= s < b:
            return name
    return None


def month_id(d: dt.date) -> int:
    return d.year * 12 + d.month - 1


# --- FX hourly cells -------------------------------------------------------------------------------------------

def cell_path(sym: str, era: str) -> str:
    return os.path.join(CACHE, "%s_%s.npz" % (sym, era))


def cells_wanted() -> list:
    return [(s, e) for e in ERAS for s in (PAIRS_ALL if e == "ours" else PAIRS_HIST)]


def hour_points(grid: dict):
    """(server epoch seconds of every full-hour start inside a session, the mid there, the mean spread of the next <= 60 minutes)."""
    mid, spr, ep, bounds = grid["mid"], grid["spr"], grid["epoch"], grid["bounds"]
    ts, ms, ss = [], [], []
    for s0, s1 in bounds:
        e = ep[s0:s1]
        first = np.flatnonzero(e % 60 == 0)
        if first.size == 0:
            continue
        csum = np.concatenate(([0.0], np.cumsum(spr[s0:s1])))
        end = np.minimum(first + 60, s1 - s0)
        ts.append(e[first] * 60)
        ms.append(mid[s0 + first])
        ss.append((csum[end] - csum[first]) / np.maximum(end - first, 1))
    if not ts:
        return np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0)
    return np.concatenate(ts).astype(np.int64), np.concatenate(ms), np.concatenate(ss)


def builder_sha() -> str:
    try:
        import t587_hour_drift as H
        return H.grid_builder_sha1()
    except Exception as exc:                                                     # pragma: no cover
        return "unknown (%s)" % exc


def prepare_cell(sym: str, era: str, force: bool = False) -> str:
    path = cell_path(sym, era)
    if os.path.exists(path) and not force:
        return "cached"
    import t584_step_scale_audit as T
    t0 = time.time()
    g = T.build_grid(sym, era)
    t, m, s = hour_points(g)
    os.makedirs(CACHE, exist_ok=True)
    tmp = path[:-4] + ".tmp.npz"
    np.savez(tmp, t=t, m=m, s=s, v=np.array([builder_sha()]), bad=np.array([g.get("bad_quotes", 0)]))
    os.replace(tmp, path)
    return "built %d hours in %.0f s" % (t.size, time.time() - t0)


def load_series(sym: str, eras=ERAS) -> dict:
    """{'t','m','s'} of the pair over the eras on disk, concatenated in time order (the eras do not overlap)."""
    ts, ms, ss, have = [], [], [], []
    for e in eras:
        p = cell_path(sym, e)
        if not os.path.exists(p):
            continue
        with np.load(p) as z:
            ts.append(z["t"]); ms.append(z["m"]); ss.append(z["s"])
        have.append(e)
    if not ts:
        return dict(t=np.zeros(0, dtype=np.int64), m=np.zeros(0), s=np.zeros(0), eras=[])
    t = np.concatenate(ts); o = np.argsort(t, kind="stable")
    return dict(t=t[o], m=np.concatenate(ms)[o], s=np.concatenate(ss)[o], eras=have)


def mid_at(series: dict, server_epochs: np.ndarray) -> np.ndarray:
    t, m = series["t"], series["m"]
    q = np.asarray(server_epochs, dtype=np.int64)
    out = np.full(q.shape, np.nan)
    if t.size == 0:
        return out
    i = np.clip(np.searchsorted(t, q), 0, t.size - 1)
    ok = t[i] == q
    out[ok] = m[i[ok]]
    return out


def window_moves(series: dict, sym: str, days: list, h0: int, h1: int):
    """USD-direction move (pips, bp) and the start mid of the London window [h0, h1] on each day; NaN where a point is missing."""
    a = np.array([london_to_server(d, h0) for d in days], dtype=np.int64)
    b = np.array([london_to_server(d, h1) for d in days], dtype=np.int64)
    m0, m1 = mid_at(series, a), mid_at(series, b)
    sg = USD_SIGN[sym]
    pips = sg * (m1 - m0) / pip_of(sym)
    bp = sg * (m1 - m0) / m0 * 1e4
    return pips, bp, m0


# --- equity signal ---------------------------------------------------------------------------------------------

def load_duka_index(name: str, idx_dir: str = IDX_DIR) -> dict:
    import pandas as pd
    d = pd.read_parquet(os.path.join(idx_dir, "%s_H1.parquet" % name))
    d = d[d["traded"]]
    return dict(end=d["time"].to_numpy(np.int64) + 3600, close=d["close"].to_numpy(float))


def load_robo_index(name: str, bars_dir: str = ROBO_BARS) -> dict:
    import pandas as pd
    d = pd.read_parquet(os.path.join(bars_dir, "%s_D1.parquet" % name))
    return dict(day=(d["time"].to_numpy(np.int64) // 86400), close=d["close"].to_numpy(float))


def cut_duka(ix: dict, d: dt.date) -> float:
    """Close of the last traded H1 bar ending at or before 21:00 UTC of d (NaN if that bar ended more than 4 days earlier)."""
    target = calendar.timegm((d.year, d.month, d.day, 21, 0, 0))
    i = int(np.searchsorted(ix["end"], target, side="right")) - 1
    if i < 0 or target - ix["end"][i] > 4 * 86400:
        return float("nan")
    return float(ix["close"][i])


def cut_robo(ix: dict, d: dt.date) -> float:
    """Close of the last D1 bar whose SERVER date is <= d (NaN if more than 5 days earlier)."""
    day = (d - dt.date(1970, 1, 1)).days
    i = int(np.searchsorted(ix["day"], day, side="right")) - 1
    if i < 0 or day - ix["day"][i] > 5:
        return float("nan")
    return float(ix["close"][i])


class Equity:
    """Index closes by source; ret(name, a, b) in percent, the source chosen by the date the signal is used for."""

    def __init__(self, duka: dict, robo: dict):
        self.duka, self.robo = duka, robo

    def ret(self, name: str, a: dt.date, b: dt.date, robo: bool) -> float:
        if robo:
            ix = self.robo.get(name)
            if ix is None:
                return float("nan")
            pa, pb = cut_robo(ix, a), cut_robo(ix, b)
        else:
            ix = self.duka.get(name)
            if ix is None:
                return float("nan")
            pa, pb = cut_duka(ix, a), cut_duka(ix, b)
        return (pb / pa - 1.0) * 100.0

    def signal(self, sym: str, a: dt.date, b: dt.date, robo: bool) -> float:
        us = self.ret("US500", a, b, robo)
        fr = [self.ret(f, a, b, robo) for f in FOREIGN[sym]]
        fr = [v for v in fr if np.isfinite(v)]
        if robo and not fr:
            fr = [v for v in (self.ret("DE40", a, b, robo),) if np.isfinite(v)]      # no JP225 on Robo: DE40 stands in (DEBT T-643)
        if not np.isfinite(us) or not fr:
            return float("nan")
        return us - float(np.mean(fr))


def load_equity() -> Equity:
    duka = {n: load_duka_index(n) for n in ("US500", "DE40", "JP225")}
    robo = {"US500": load_robo_index(".US500Cash"), "DE40": load_robo_index(".DE40Cash")}
    return Equity(duka, robo)


# --- observations ----------------------------------------------------------------------------------------------

def build_obs(series: dict, eq: Equity, spreads: dict, kind: str, lo: dt.date, hi: dt.date) -> dict:
    """Observation arrays over pairs: kind 'me' (month-ends, signal T_prev..T-1) or 'pl' (placebo days, signal month_back(d)..d-1)."""
    cols = {k: [] for k in ("pair", "ord", "mon", "half", "x")}
    for w in WINDOWS:
        for k in ("pips", "bp", "m0"):
            cols["%s_%s" % (w, k)] = []
    drops = {}
    days = month_ends(lo, hi) if kind == "me" else placebo_days(lo, hi)
    for pi, sym in enumerate(PAIRS_ALL):
        ser = series.get(sym)
        if ser is None or ser["t"].size == 0:
            continue
        xs = []
        for d in days:
            a = last_weekday(*((d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12))) if kind == "me" else month_back(d)
            xs.append(eq.signal(sym, a, prev_weekday(d), d >= ROBO_FROM))
        xs = np.array(xs)
        mv = {w: window_moves(ser, sym, days, *WINDOWS[w]) for w in WINDOWS}
        for j, d in enumerate(days):
            h = half_of(d)
            if h is None or (d < ROBO_FROM and sym not in PAIRS_HIST):
                continue                                                         # GBPUSD has no Dukascopy history on disk
            if not np.isfinite(xs[j]):
                drops[(sym, h, "no signal")] = drops.get((sym, h, "no signal"), 0) + 1
                continue
            if not (np.isfinite(mv["pre"][0][j]) and np.isfinite(mv["tofix"][0][j])):
                drops[(sym, h, "no FX")] = drops.get((sym, h, "no FX"), 0) + 1
                continue
            cols["pair"].append(pi); cols["ord"].append(d.toordinal()); cols["mon"].append(month_id(d))
            cols["half"].append(h); cols["x"].append(xs[j])
            for w in WINDOWS:
                cols["%s_pips" % w].append(mv[w][0][j]); cols["%s_bp" % w].append(mv[w][1][j]); cols["%s_m0" % w].append(mv[w][2][j])
    out = {k: np.array(v) for k, v in cols.items()}
    out["half"] = np.array(cols["half"], dtype=object)
    out["spread"] = np.array([spreads[PAIRS_ALL[p]] for p in cols["pair"]]) if cols["pair"] else np.zeros(0)
    out["drops"] = drops
    return out


# --- statistics ------------------------------------------------------------------------------------------------

def ols_beta(x: np.ndarray, y: np.ndarray) -> float:
    xm = x - x.mean()
    den = float((xm * xm).sum())
    return float((xm * (y - y.mean())).sum() / den) if den > 0 else float("nan")


def cluster_counts(n_cl: int, B: int, rng) -> np.ndarray:
    return rng.multinomial(n_cl, np.full(n_cl, 1.0 / n_cl), size=B).astype(float)


def cluster_stats(x, y, g, cl, B: int = BOOT, seed: int = SEED, W=None) -> dict:
    """OLS slope of y on x, mean of g, sign agreement (sign(y) = -sign(x)); standard errors by the cluster bootstrap over `cl`
    (counts matrix W of shape (B, clusters) may be passed to share draws). t = estimate / bootstrap sd."""
    x, y, g, cl = (np.asarray(v) for v in (x, y, g, cl))
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(g)
    x, y, g, cl = x[ok], y[ok], g[ok], cl[ok]
    n = x.size
    if n < 3:
        return dict(n=n, n_cl=0, beta=float("nan"), t_beta=float("nan"), g=float("nan"), t_g=float("nan"), agree=float("nan"),
                    t_agree=float("nan"), se_beta=float("nan"), se_g=float("nan"))
    u, inv = np.unique(cl, return_inverse=True)
    C = u.size
    a = ((np.sign(y) == -np.sign(x)) & (x != 0) & (y != 0)).astype(float)
    S = np.zeros((C, 7))
    for k, v in enumerate((np.ones(n), x, y, x * x, x * y, g, a)):
        S[:, k] = np.bincount(inv, weights=v, minlength=C)
    if W is None:
        W = cluster_counts(C, B, np.random.default_rng(seed))
    Tt = W @ S
    N = Tt[:, 0]
    with np.errstate(invalid="ignore", divide="ignore"):
        bb = (Tt[:, 4] - Tt[:, 1] * Tt[:, 2] / N) / (Tt[:, 3] - Tt[:, 1] ** 2 / N)
        gb = Tt[:, 5] / N
        ab = Tt[:, 6] / N
    beta, gm, ag = ols_beta(x, y), float(g.mean()), float(a.mean())
    sb, sg, sa = float(np.nanstd(bb)), float(np.nanstd(gb)), float(np.nanstd(ab))
    return dict(n=int(n), n_cl=int(C), beta=beta, se_beta=sb, t_beta=beta / sb if sb > 0 else float("nan"), g=gm, se_g=sg,
                t_g=gm / sg if sg > 0 else float("nan"), agree=ag, t_agree=(ag - 0.5) / sa if sa > 0 else float("nan"))


def comm_pips(sym: str, price: float) -> float:
    """Round-trip commission in pips: COMM_PCT percent of notional on each of two sides, in quote currency per unit = price x pct."""
    return 2.0 * COMM_PCT / 100.0 * price / pip_of(sym)


def select(obs: dict, pair=None, halves=None) -> np.ndarray:
    m = np.ones(obs["x"].size, dtype=bool)
    if pair is not None:
        m &= obs["pair"] == PAIRS_ALL.index(pair)
    if halves is not None:
        m &= np.isin(obs["half"], list(halves))
    return m


def pair_stats(obs: dict, sym: str, halves, w: str, seed: int = SEED) -> dict:
    m = select(obs, sym, halves)
    x, y = obs["x"][m], obs["%s_pips" % w][m]
    g = -np.sign(x) * y
    st = cluster_stats(x, y, g, obs["mon"][m], seed=seed)
    spr = float(obs["spread"][m][0]) if m.any() else float("nan")
    price = float(np.nanmedian(obs["%s_m0" % w][m])) if m.any() else float("nan")
    st.update(spread=spr, g_spr=st["g"] / spr, net_spr=st["g"] / spr - 1.0, comm=comm_pips(sym, price) if m.any() else float("nan"))
    st["net_comm_spr"] = (st["g"] - spr - st["comm"]) / spr
    st["sd_move"] = float(np.nanstd(y)) if m.any() else float("nan")
    st["mean_abs"] = float(np.nanmean(np.abs(y))) if m.any() else float("nan")
    return st


def pooled_stats(obs: dict, halves, w: str, seed: int = SEED, mask=None) -> dict:
    m = select(obs, None, halves) if mask is None else mask
    x, ybp, ypp = obs["x"][m], obs["%s_bp" % w][m], obs["%s_pips" % w][m]
    spr = obs["spread"][m]
    gs = -np.sign(x) * ypp / spr
    st = cluster_stats(x, ybp, gs, obs["mon"][m], seed=seed)
    st["g_spr"] = st["g"]
    st["net_spr"] = st["g"] - 1.0
    sb = cluster_stats(x, ybp, -np.sign(x) * ybp, obs["mon"][m], seed=seed)
    st["g_bp"], st["t_g_bp"] = sb["g"], sb["t_g"]
    if x.size >= 10:                                                             # robustness: the signal clipped at its 5/95 percentiles
        lo_, hi_ = np.percentile(x, [5, 95])
        sw = cluster_stats(np.clip(x, lo_, hi_), ybp, gs, obs["mon"][m], seed=seed)
        st["beta_w"], st["t_beta_w"] = sw["beta"], sw["t_beta"]
    return st


# --- controls --------------------------------------------------------------------------------------------------

def placebo_draw_masks(pl: dict, halves, draws: int, seed: int) -> list:
    """Masks of `draws` placebo samples: one random placebo DATE per month (the same date for all pairs)."""
    rng = np.random.default_rng(seed)
    m = select(pl, None, halves)
    idx = np.flatnonzero(m)
    mons = pl["mon"][idx]
    ords = pl["ord"][idx]
    um, k_obs = np.unique(mons, return_inverse=True)
    pos_obs = np.zeros(mons.size, dtype=np.int64)
    n_days = np.zeros(um.size, dtype=np.int64)
    for k in range(um.size):
        sel = np.flatnonzero(k_obs == k)
        ud, inv = np.unique(ords[sel], return_inverse=True)
        pos_obs[sel] = inv
        n_days[k] = ud.size
    out = []
    for _ in range(draws):
        pick = (rng.random(um.size) * n_days).astype(np.int64)
        chosen = pick[k_obs] == pos_obs
        mk = np.zeros(m.size, dtype=bool)
        mk[idx[chosen]] = True
        out.append(mk)
    return out


def placebo_rank(me: dict, pl: dict, halves, w: str, masks: list) -> dict:
    """Share of placebo draws whose pooled beta is <= the month-end beta, and whose pooled rule gross (spreads) >= the month-end's."""
    obs_st = pooled_stats(me, halves, w)
    bs, gs = [], []
    for mk in masks:
        ok = np.isfinite(pl["%s_bp" % w]) & mk
        x, y = pl["x"][ok], pl["%s_bp" % w][ok]
        bs.append(ols_beta(x, y))
        gs.append(float(np.mean(-np.sign(x) * pl["%s_pips" % w][ok] / pl["spread"][ok])))
    bs, gs = np.array(bs), np.array(gs)
    return dict(beta=obs_st["beta"], g=obs_st["g"], p_beta=float(np.mean(bs <= obs_st["beta"])), p_g=float(np.mean(gs >= obs_st["g"])),
                draws=len(masks), beta_q=[float(np.percentile(bs, q)) for q in (5, 50, 95)],
                g_q=[float(np.percentile(gs, q)) for q in (5, 50, 95)])


def plant(x, ypp, ybp, pip, m0, s: float):
    """The move with a gross of s BASIS POINTS planted in the literature direction (USD falls when x > 0); pips follow from the price."""
    sh = s * np.sign(x)
    return ypp - sh * 1e-4 * m0 / pip, ybp - sh


def bp_in_spreads(pl: dict, s_bp: float, pair=None) -> float:
    """A gross of s_bp basis points in spreads of the book: the median over the pair's (or all) observations."""
    m = np.ones(pl["x"].size, dtype=bool) if pair is None else pl["pair"] == PAIRS_ALL.index(pair)
    pips = np.array([pip_of(PAIRS_ALL[p]) for p in pl["pair"][m]])
    return float(np.nanmedian(s_bp * 1e-4 * pl["pre_m0"][m] / pips / pl["spread"][m]))


def plant_power(pl: dict, halves, w: str, masks: list, levels=PLANT_LEVELS, pair=None, B: int = PLANT_BOOT, seed: int = SEED) -> dict:
    """Detection rates on placebo draws with a planted gross of s bp: pooled (bp) or one pair's (pips) gross t >= 2, beta t <= -2."""
    pips = np.array([pip_of(PAIRS_ALL[p]) for p in pl["pair"]]) if pl["pair"].size else np.zeros(0)
    out = {}
    for s in levels:
        det_g, det_b = 0, 0
        for k, mk in enumerate(masks):
            if pair is not None:
                mk = mk & (pl["pair"] == PAIRS_ALL.index(pair))
            x = pl["x"][mk]
            ypp, ybp = plant(x, pl["%s_pips" % w][mk], pl["%s_bp" % w][mk], pips[mk], pl["%s_m0" % w][mk], s)
            y = ybp if pair is None else ypp
            st = cluster_stats(x, y, -np.sign(x) * y, pl["mon"][mk], B=B, seed=seed + k)
            det_g += st["t_g"] >= 2.0
            det_b += st["t_beta"] <= -2.0
        out[s] = dict(g=det_g / max(len(masks), 1), beta=det_b / max(len(masks), 1))
    return out


def detect_level(power: dict, key: str = "g", need: float = 0.8):
    for s in sorted(power):
        if s > 0 and power[s][key] >= need:
            return s
    return None


# --- clock checks ----------------------------------------------------------------------------------------------

def weekly_close_check(series: dict) -> dict:
    """The clock of an FX cell, measured on the weekly close (17:00 New York on Friday): the last full-hour start before every weekend
    gap, converted server -> UTC by the European rule, must be 20 UTC when New York is on summer time and 21 UTC in winter. The weeks
    when the US and the European clocks DISAGREE (March and late October / early November) separate an EU-rule server clock from a
    'New York + 7' clock: under the wrong rule exactly those weeks miss by one hour. Returns counts {kind: (hits, weeks)}."""
    t = series["t"]
    gaps = np.flatnonzero(np.diff(t) > 24 * 3600)
    out = {"agree": [0, 0], "mismatch": [0, 0]}
    for i in gaps:
        u = server_to_utc_one(int(t[i]))
        d = dt.date(1970, 1, 1) + dt.timedelta(days=int(u // 86400))
        if d.weekday() != 4:
            continue                                                             # a holiday gap mid-week, not the weekly close
        kind = "agree" if us_dst(d) == eu_summer_utc(u) else "mismatch"
        out[kind][1] += 1
        out[kind][0] += int((u // 3600) % 24 == (20 if us_dst(d) else 21))
    return {k: tuple(v) for k, v in out.items()}


def server_to_utc_one(s: int) -> int:
    """Inverse of utc_to_server (the server clock repeats 03:00-03:59 in October: read as winter, as t587 does)."""
    u = s - 3 * 3600
    return u if eu_summer_utc(u) else s - 2 * 3600


def index_break_check(ix_path: str) -> dict:
    """The clock of a Dukascopy index H1 file, measured: on Tuesday-Thursday, the UTC hour with the fewest traded bars is the daily
    break of the CFD (US index futures halt 16:00-17:00 Chicago = 21 UTC in US summer, 22 UTC in winter) if the file is in UTC.
    Returns {season: (the emptiest hour, its traded share, the median hour's share)}."""
    import pandas as pd
    d = pd.read_parquet(ix_path)
    t = d["time"].to_numpy(np.int64)
    tr = d["traded"].to_numpy(bool)
    hrs = (t // 3600) % 24
    wd = ((t // 86400) + 3) % 7
    summer = np.array([us_dst(dt.date(1970, 1, 1) + dt.timedelta(days=int(v))) for v in (t // 86400)])
    out = {}
    for name, mk in (("summer", summer), ("winter", ~summer)):
        mk = mk & (wd >= 1) & (wd <= 3)
        share = np.array([tr[mk & (hrs == h)].mean() if (mk & (hrs == h)).any() else np.nan for h in range(24)])
        out[name] = (int(np.nanargmin(share)), float(np.nanmin(share)), float(np.nanmedian(share)))
    return out


def robo_vs_duka(eq: Equity, lo: dt.date, hi: dt.date) -> dict:
    """US500 daily returns: Robo D1 (server day) vs Dukascopy H1 cut at 21:00 UTC, lags -1, 0, +1; and the month-end signal
    (US500 - DE40) of both sources on the overlap."""
    days = [d for d in (lo + dt.timedelta(days=k) for k in range((hi - lo).days)) if d.weekday() < 5]
    rr = np.array([cut_robo(eq.robo["US500"], d) for d in days])
    dd = np.array([cut_duka(eq.duka["US500"], d) for d in days])
    a, b = np.diff(np.log(rr)), np.diff(np.log(dd))
    out = {}
    for lag in (-1, 0, 1):
        if lag < 0:
            x, y = a[:lag], b[-lag:]
        elif lag > 0:
            x, y = a[lag:], b[:-lag]
        else:
            x, y = a, b
        ok = np.isfinite(x) & np.isfinite(y)
        out["lag%+d" % lag] = float(np.corrcoef(x[ok], y[ok])[0, 1])
    sr, sd_ = [], []
    for T in month_ends(lo, hi):
        a_ = last_weekday(*((T.year, T.month - 1) if T.month > 1 else (T.year - 1, 12)))
        sr.append(eq.ret("US500", a_, prev_weekday(T), True) - eq.ret("DE40", a_, prev_weekday(T), True))
        sd_.append(eq.ret("US500", a_, prev_weekday(T), False) - eq.ret("DE40", a_, prev_weekday(T), False))
    sr, sd_ = np.array(sr), np.array(sd_)
    ok = np.isfinite(sr) & np.isfinite(sd_)
    out["signal_corr"] = float(np.corrcoef(sr[ok], sd_[ok])[0, 1])
    out["signal_mad"] = float(np.median(np.abs(sr[ok] - sd_[ok])))
    out["signal_n"] = int(ok.sum())
    out["signal_sd"] = float(np.std(sd_[ok]))
    return out


# --- predictions -----------------------------------------------------------------------------------------------

def score(res: dict) -> dict:
    """P1-P3 against the registered wording (predict_1103 of T-643)."""
    out = {}
    p = res["pooled"]["hist"]["tofix"]
    out["P1"] = dict(hit=bool(p["beta"] < 0 and p["t_beta"] <= -2.0),
                     text="pooled 2011-2022, window 00-16 London: beta %+.3f bp per 1 pct, t %+.2f (hit needs beta < 0 and t <= -2); "
                          "08-16: beta %+.3f t %+.2f" % (p["beta"], p["t_beta"], res["pooled"]["hist"]["pre"]["beta"],
                                                         res["pooled"]["hist"]["pre"]["t_beta"]))
    rows = [(s, res["pairs"][s]["H3"]["tofix"]["g_spr"], res["pairs"][s]["H3"]["pre"]["g_spr"], res["pairs"][s]["H3"]["tofix"].get("t_g", 0.0))
            for s in PAIRS_ALL if "H3" in res["pairs"].get(s, {}) and res["pairs"][s]["H3"]["tofix"]["n"] >= 3]
    hit2 = bool(rows) and all(v < 1.0 for _s, v, _p, _t in rows)
    refuted = [s for s, v, _p, t in rows if v >= 1.0 and t >= 2.0]
    out["P2"] = dict(hit=hit2, word="HIT" if hit2 else ("MISS" if refuted else "MISS ON THE POINT ESTIMATE, NOT DISTINGUISHABLE"),
                     text="2022-26 the rule's mean gross per month-end, window 00-16, in Robo spreads (t): " +
                          ", ".join("%s %+.2f (%+.2f)" % (s, v, t) for s, v, _p, t in rows) +
                          " (hit needs every pair < 1; a pair at >= 1 with t >= 2 refutes; %s); 08-16: " %
                          ("refuted by " + ", ".join(refuted) if refuted else "no pair at t >= 2") +
                          ", ".join("%s %+.2f" % (s, v) for s, _v, v, _t in rows))
    pre, post = res["pooled"]["hist"]["pre"], res["pooled"]["hist"]["post"]
    out["P3"] = dict(hit=bool(abs(post["beta"]) < abs(pre["beta"])),
                     text="pooled 2011-2022: |beta post 16-20| %.3f vs |beta pre 08-16| %.3f bp per 1 pct (post sign %s; a reversal "
                          "would be beta post > 0); pre t %+.2f, post t %+.2f" %
                          (abs(post["beta"]), abs(pre["beta"]), "+" if post["beta"] > 0 else "-", pre["t_beta"], post["t_beta"]))
    return out


# --- the run ---------------------------------------------------------------------------------------------------

def book_spreads(series: dict) -> tuple[dict, dict]:
    with open(SPREADS_JSON, encoding="utf-8") as f:
        js = json.load(f)
    tape = {}
    for sym in PAIRS_ALL:
        p = cell_path(sym, "ours")
        if os.path.exists(p):
            with np.load(p) as z:
                tape[sym] = float(np.median(z["s"])) / pip_of(sym)
    book = {}
    for sym in PAIRS_ALL:
        if sym in js and isinstance(js[sym], dict) and js[sym].get("median_pips"):
            book[sym] = float(js[sym]["median_pips"])
        elif sym in tape:
            book[sym] = round(tape[sym], 2)
    return book, tape


def analyse(seed: int = SEED) -> dict:
    series = {s: load_series(s) for s in PAIRS_ALL}
    eq = load_equity()
    book, tape = book_spreads(series)
    lo, hi = dt.date(2011, 1, 1), dt.date(2026, 8, 1)
    me = build_obs(series, eq, book, "me", lo, hi)
    pl = build_obs(series, eq, book, "pl", lo, hi)
    groups = {"H1": ("H1",), "H2": ("H2",), "H3": ("H3",), "hist": ("H1", "H2")}
    res = dict(book=book, tape=tape, pairs={}, pooled={}, placebo={}, placebo_pairs={}, rank={}, plant={}, plant_pairs={},
               drops={"%s|%s|%s" % k: v for k, v in me["drops"].items()})
    for sym in PAIRS_ALL:
        res["pairs"][sym] = {}
        res["placebo_pairs"][sym] = {}
        for gname, hv in groups.items():
            if not select(me, sym, hv).any():
                continue
            res["pairs"][sym][gname] = {w: pair_stats(me, sym, hv, w, seed) for w in WINDOWS}
            res["placebo_pairs"][sym][gname] = {w: pair_stats(pl, sym, hv, w, seed) for w in ("pre", "tofix")}
    for gname, hv in groups.items():
        res["pooled"][gname] = {w: pooled_stats(me, hv, w, seed) for w in WINDOWS}
        res["placebo"][gname] = {w: pooled_stats(pl, hv, w, seed) for w in WINDOWS}
        masks = placebo_draw_masks(pl, hv, PLACEBO_DRAWS, seed + 1)
        res["rank"][gname] = {w: placebo_rank(me, pl, hv, w, masks) for w in WINDOWS}
        pm = masks[:PLANT_DRAWS]
        res["plant"][gname] = {w: plant_power(pl, hv, w, pm, seed=seed + 7) for w in ("pre", "tofix")}
        res["plant_pairs"][gname] = {s: plant_power(pl, hv, "pre", pm[:100], levels=PAIR_PLANT_LEVELS, pair=s, B=200,
                                                    seed=seed + 9) for s in PAIRS_ALL if select(pl, s, hv).any()}
    res["bp_spreads"] = {s: bp_in_spreads(pl, 1.0, s) for s in PAIRS_ALL}
    res["bp_spreads_all"] = bp_in_spreads(pl, 1.0)
    res["n_obs"] = dict(me=int(me["x"].size), pl=int(pl["x"].size))
    res["series_eras"] = {s: series[s]["eras"] for s in PAIRS_ALL}
    res["clock"] = {}
    for sym in PAIRS_ALL:
        for e in ERAS:
            if e in series[sym]["eras"]:
                res["clock"]["%s_%s" % (sym, e)] = weekly_close_check(load_series(sym, (e,)))
    res["index_break"] = {n: index_break_check(os.path.join(IDX_DIR, "%s_H1.parquet" % n)) for n in ("US500", "DE40", "JP225")}
    res["robo_vs_duka"] = robo_vs_duka(eq, dt.date(2018, 1, 1), dt.date(2022, 6, 1))
    sig = me["x"][me["pair"] == PAIRS_ALL.index("USDCAD")]
    res["signal_sd"] = {h: float(np.std(me["x"][(me["pair"] == PAIRS_ALL.index("EURUSD")) & (me["half"] == h)]))
                        for h in ("H1", "H2", "H3")}
    res["signal_sd_avg"] = float(np.std(sig))
    res["versions"] = sorted({str(np.load(cell_path(s, e))["v"][0]) for s in PAIRS_ALL for e in ERAS if os.path.exists(cell_path(s, e))})
    res["builder_now"] = builder_sha()
    res["scores"] = score(res)
    return res


def fmt(v, f="%+.2f"):
    return "nan" if v is None or not np.isfinite(v) else f % v


def render(res: dict, stamp: str) -> str:
    L = []
    A = L.append
    A("T-643 MONTH-END FX FLOW (Melvin and Prins 2015): the USD move into the London 4pm fix of the last trading day against the")
    A("month's US-minus-foreign equity return, zero engine")
    A("ПРОИСХОЖДЕНИЕ: scripts/t643_month_end_flow.py --report, %s (time by date); FX = hourly mids from ticks (t584 build_grid, builder %s;" %
      (stamp, res["builder_now"]))
    A("  cached cells logs/t643_hours made by %s); equity = Dukascopy H1 BID bars D:/Nevod_duka_bars/bars (UTC) to 2022-05, Robo D1 bars" %
      ", ".join(res["versions"]))
    A("  D:/Nevod_robo_bars (server day) from 2022-06; book spreads docs/reports/T215_tape_spreads.json. The definitions are in the script's")
    A("  docstring; the essentials: signal x = r(US500) - r(foreign), percent, close of T_prev -> close of T-1 (no look-ahead); USD move")
    A("  positive = USD up; windows on T in LONDON time pre 08-16, tofix 00-16, post 16-20, day 00-20; the literature sign is beta < 0")
    A("  (US outperformance -> USD down into the fix); rule = -sign(x) x move (sell USD into the fix when x > 0); t = estimate / sd of a")
    A("  month-cluster bootstrap (B=%d); halves H1 2011-2016, H2 2017-2022/04 (Dukascopy), H3 2022/06-2026/06 (Robo tape), hist = H1+H2." % BOOT)
    A("")
    A("1. CLOCKS (each file's clock, measured)")
    A("  FX cells: stored clock = broker server time (EET/EEST, European rule); London hour h on a weekday = server hour h+2 (asserted in")
    A("  the self-test for every weekday 2010-2026). Measured per cell: the last full-hour start before each weekend (the 17:00 New York")
    A("  close), converted server -> UTC by the European rule, must be 20 UTC in US summer and 21 UTC in US winter; the weeks when the US")
    A("  and European clocks disagree are counted apart - a 'New York + 7' tape would miss exactly those. hits/weeks agree | mismatch:")
    A("    " + "; ".join("%s %d/%d | %d/%d" % (k, v["agree"][0], v["agree"][1], v["mismatch"][0], v["mismatch"][1])
                         for k, v in sorted(res["clock"].items())))
    tot = [sum(v[k][i] for v in res["clock"].values()) for k in ("agree", "mismatch") for i in (0, 1)]
    A("    all cells: agree weeks %d/%d, mismatch weeks %d/%d" % tuple(tot))
    A("  Dukascopy index H1 (stated UTC): the emptiest UTC hour Tue-Thu (the CFD's daily break; US futures halt 21 UTC in US summer,")
    A("  22 in winter) with its traded share and the median hour's share:")
    A("    " + "; ".join("%s summer %d (%.2f vs %.2f), winter %d (%.2f vs %.2f)" % (n, v["summer"][0], v["summer"][1], v["summer"][2],
                         v["winter"][0], v["winter"][1], v["winter"][2]) for n, v in res["index_break"].items()))
    rv = res["robo_vs_duka"]
    A("  Robo D1 (server day) vs Dukascopy H1 cut at 21:00 UTC, US500 daily log returns 2018-01..2022-05: corr lag -1 %.3f, lag 0 %.3f," %
      (rv["lag-1"], rv["lag+0"]))
    A("    lag +1 %.3f; month-end signal US500-DE40 by the two sources over %d month-ends: corr %.3f, median |difference| %.3f pct (sd of" %
      (rv["lag+1"], rv["signal_n"], rv["signal_corr"], rv["signal_mad"]))
    A("    the signal %.2f pct)." % rv["signal_sd"])
    A("")
    A("2. COVERAGE: month-ends kept per pair and half; dropped months and why")
    for sym in PAIRS_ALL:
        row = []
        for h in ("H1", "H2", "H3"):
            st = res["pairs"][sym].get(h, {}).get("pre")
            row.append("%s %s" % (h, st["n"] if st else 0))
        A("  %-7s %s" % (sym, ", ".join(row)))
    A("  dropped: " + ("; ".join("%s %d" % (k.replace("|", " "), v) for k, v in sorted(res["drops"].items())) or "none"))
    A("  observations: %d pair-month-ends, %d pair-placebo-days" % (res["n_obs"]["me"], res["n_obs"]["pl"]))
    A("  book spread (pips; T215 median of the Robo tape) vs this script's median hourly mean spread of the Robo tape:")
    A("    " + "; ".join("%s %.2f / %s" % (s, res["book"][s], fmt(res["tape"].get(s), "%.2f")) for s in PAIRS_ALL) +
      ("  (USDCHF is absent from T215: its book spread = the tape value)" if "USDCHF" not in json.load(open(SPREADS_JSON, encoding="utf-8")) else ""))
    A("  signal sd (EURUSD: US500-DE40), pct: " + ", ".join("%s %.2f" % (h, v) for h, v in res["signal_sd"].items()))
    A("")
    A("3. THE KEY TABLE: pair x half, USD move against the signal (beta = pips per 1 pct; literature sign NEGATIVE), and the rule")
    A("   gross = mean of -sign(x) x move. n = months = trades of the one-trade rule; net = gross / spread - 1; netC adds commission")
    A("   0.001 pct per side (engine default, assumed).")
    for w in ("pre", "tofix", "post", "day"):
        A("  window %s (%02d:00-%02d:00 London)" % (w, WINDOWS[w][0], WINDOWS[w][1]))
        A("    %-7s %-4s %4s %9s %7s %6s %6s %9s %6s %8s %8s %8s %8s" %
          ("pair", "half", "n", "beta", "t", "agree", "t_ag", "gross_pip", "t_g", "gross_sp", "net_sp", "netC_sp", "sd_move"))
        for sym in PAIRS_ALL:
            for h in ("H1", "H2", "H3", "hist"):
                st = res["pairs"][sym].get(h, {}).get(w)
                if not st:
                    continue
                A("    %-7s %-4s %4d %9s %7s %6s %6s %9s %6s %8s %8s %8s %8.1f" %
                  (sym, h, st["n"], fmt(st["beta"]), fmt(st["t_beta"]), fmt(st["agree"], "%.3f"), fmt(st["t_agree"]), fmt(st["g"]),
                   fmt(st["t_g"]), fmt(st["g_spr"]), fmt(st["net_spr"]), fmt(st["net_comm_spr"]), st["sd_move"]))
    A("")
    A("4. POOLED over pairs (move in bp, beta = bp per 1 pct; gross in spreads of each pair's book; clusters = months) - REFERENCE, the")
    A("   per-pair rows above are the evidence")
    A("   beta_w / t_w = the same slope with the signal clipped at its 5 and 95 percentiles (do a few big months carry it?)")
    A("    %-6s %-5s %5s %4s %8s %7s %8s %7s %6s %6s %8s %8s %6s %8s" % ("window", "half", "n", "mon", "beta", "t", "beta_w", "t_w", "agree",
      "t_ag", "gross_bp", "gross_sp", "t_g", "net_sp"))
    for w in WINDOWS:
        for h in ("H1", "H2", "H3", "hist"):
            st = res["pooled"][h][w]
            A("    %-6s %-5s %5d %4d %8s %7s %8s %7s %6s %6s %8s %8s %6s %8s" % (w, h, st["n"], st["n_cl"], fmt(st["beta"], "%+.3f"),
              fmt(st["t_beta"]), fmt(st.get("beta_w"), "%+.3f"), fmt(st.get("t_beta_w")), fmt(st["agree"], "%.3f"), fmt(st["t_agree"]),
              fmt(st["g_bp"]), fmt(st["g_spr"]), fmt(st["t_g"]), fmt(st["net_spr"])))
    A("")
    A("5. CONTROL (a) RANDOM DAYS: the same windows and statistics on weekdays away from the turn of the month, each with its own signal")
    A("    %-6s %-5s %6s %4s %8s %7s %6s %8s %6s" % ("window", "half", "n", "mon", "beta", "t", "agree", "gross_sp", "t_g"))
    for w in WINDOWS:
        for h in ("H1", "H2", "H3", "hist"):
            st = res["placebo"][h][w]
            A("    %-6s %-5s %6d %4d %8s %7s %6s %8s %6s" % (w, h, st["n"], st["n_cl"], fmt(st["beta"], "%+.3f"), fmt(st["t_beta"]),
              fmt(st["agree"], "%.3f"), fmt(st["g_spr"]), fmt(st["t_g"])))
    A("  per pair, random days, window pre: beta (t) / gross in spreads (t)")
    for sym in PAIRS_ALL:
        A("    %-7s " % sym + "; ".join("%s %s (%s) / %s (%s)" % (h, fmt(st["pre"]["beta"]), fmt(st["pre"]["t_beta"]), fmt(st["pre"]["g_spr"]),
                                                               fmt(st["pre"]["t_g"])) for h, st in res["placebo_pairs"][sym].items()))
    A("  (a2) PLACEBO RANK: %d draws of one random placebo day per month; p_beta = share of draws with pooled beta <= the month-end's," %
      PLACEBO_DRAWS)
    A("       p_g = share with pooled rule gross >= the month-end's (small p = the month end is special in the literature direction)")
    A("    %-6s %-5s %8s %7s %-26s %8s %6s %-24s" % ("window", "half", "beta_me", "p_beta", "placebo beta q5/q50/q95", "g_me", "p_g", "placebo g q5/q50/q95"))
    for w in WINDOWS:
        for h in ("H1", "H2", "H3", "hist"):
            r = res["rank"][h][w]
            A("    %-6s %-5s %8s %7.3f %-26s %8s %6.3f %-24s" % (w, h, fmt(r["beta"], "%+.3f"), r["p_beta"],
              "/".join("%+.3f" % v for v in r["beta_q"]), fmt(r["g"]), r["p_g"], "/".join("%+.2f" % v for v in r["g_q"])))
    A("")
    A("6. CONTROL (b) PLANTED: a gross of s BASIS POINTS planted in the literature direction on %d placebo draws (real moves, real" %
      PLANT_DRAWS)
    A("   signals, no month end); detection rate of the pooled gross (bp) t >= 2 and of the pooled beta t <= -2 (s = 0 = false alarm).")
    A("   1 bp in spreads of the book: " + ", ".join("%s %.1f" % (s, v) for s, v in res["bp_spreads"].items() if np.isfinite(v)) +
      " (median over all pair-days %.1f)" % res["bp_spreads_all"])
    for w in ("pre", "tofix"):
        for h in ("H1", "H2", "H3", "hist"):
            pw = res["plant"][h][w]
            lv = detect_level(pw)
            A("    %-6s %-5s " % (w, h) + "  ".join("s=%g g %.2f b %.2f" % (s, v["g"], v["beta"]) for s, v in sorted(pw.items())) +
              "  -> 80 pct at %s bp%s" % (lv, "" if lv is None else " = about %.0f spreads" % (lv * res["bp_spreads_all"])))
    A("  per pair, window pre, 100 draws, detection of the pair's gross (pips) t >= 2, s in bp -> rate:")
    for h in ("H1", "H2", "H3", "hist"):
        A("    %-5s " % h + "; ".join("%s " % s + " ".join("%g:%.2f" % (lv, v["g"]) for lv, v in sorted(pw.items())) +
                                     " (80pct at %s bp)" % detect_level(pw) for s, pw in res["plant_pairs"][h].items()))
    A("")
    A("7. TRADABILITY: one trade per month-end in the signal's direction, net of one Robo spread (and of spread + commission)")
    A("    %-7s %-4s %4s | %-30s | %-30s" % ("pair", "half", "n", "entry 08:00 exit 16:00 (pre)", "entry 00:00 exit 16:00 (tofix)"))
    A("    %-7s %-4s %4s | %8s %7s %6s %7s | %8s %7s %6s %7s" % ("", "", "", "gross_pip", "net_sp", "t_g", "netC_sp", "gross_pip", "net_sp", "t_g", "netC_sp"))
    for sym in PAIRS_ALL:
        for h in ("H1", "H2", "H3", "hist"):
            d_ = res["pairs"][sym].get(h)
            if not d_:
                continue
            a_, b_ = d_["pre"], d_["tofix"]
            A("    %-7s %-4s %4d | %8s %7s %6s %7s | %8s %7s %6s %7s" % (sym, h, a_["n"], fmt(a_["g"]), fmt(a_["net_spr"]), fmt(a_["t_g"]),
              fmt(a_["net_comm_spr"]), fmt(b_["g"]), fmt(b_["net_spr"]), fmt(b_["t_g"]), fmt(b_["net_comm_spr"])))
    for h in ("H1", "H2", "H3", "hist"):
        a_, b_ = res["pooled"][h]["pre"], res["pooled"][h]["tofix"]
        A("    %-7s %-4s %4d | gross %s sp, net %s sp, t_g %s | gross %s sp, net %s sp, t_g %s" % ("POOLED", h, a_["n"], fmt(a_["g_spr"]),
          fmt(a_["net_spr"]), fmt(a_["t_g"]), fmt(b_["g_spr"]), fmt(b_["net_spr"]), fmt(b_["t_g"])))
    A("")
    A("8. PREDICTIONS (T-643 predict_1103, written before any number)")
    for k in ("P1", "P2", "P3"):
        s = res["scores"][k]
        A("  %s %s: %s" % (k, s.get("word") or ("HIT" if s["hit"] else "MISS"), s["text"]))
    A("  P4: see the verdict below (the grid lever is not run here).")
    return "\n".join(L) + "\n"


def sig_pairs(res: dict, h: str, w: str, cut: float = 2.0) -> tuple[list, list, list]:
    """Pairs with the literature sign at |t| >= cut (beta < 0), the opposite sign at |t| >= cut, and a rule net > 0 with t_g >= cut."""
    lit, opp, pay = [], [], []
    for sym in PAIRS_ALL:
        st = res["pairs"][sym].get(h, {}).get(w)
        if not st:
            continue
        if st["beta"] < 0 and st["t_beta"] <= -cut:
            lit.append(sym)
        if st["beta"] > 0 and st["t_beta"] >= cut:
            opp.append(sym)
        if st["net_spr"] > 0 and st["t_g"] >= cut:
            pay.append(sym)
    return lit, opp, pay


def verdict(res: dict) -> str:
    L = []
    A = L.append
    A("")
    A("9. THE WORD PER PAIR (|t| >= 2 by the month-cluster bootstrap; literature sign = beta < 0)")
    for w in ("pre", "tofix", "post"):
        for h in ("H1", "H2", "H3"):
            lit, opp, pay = sig_pairs(res, h, w)
            A("  %-5s %s: literature sign %s; opposite sign %s; rule net > 0 at t_g >= 2: %s" %
              (w, h, ", ".join(lit) or "none", ", ".join(opp) or "none", ", ".join(pay) or "none"))
    rep = [s for s in PAIRS_ALL
           if sum((s in sig_pairs(res, h, "pre")[0]) or (s in sig_pairs(res, h, "tofix")[0]) for h in ("H1", "H2", "H3")) >= 2]
    A("  pairs with the literature sign at |t| >= 2 (pre or tofix) in at least 2 of the 3 halves: %s" % (", ".join(rep) or "none"))
    pay_any = sorted({"%s %s %s" % (s, h, w) for h in ("H1", "H2", "H3") for w in ("pre", "tofix") for s in sig_pairs(res, h, w)[2]})
    A("  pair-half cells where the one-trade rule pays one spread at t_g >= 2 (pre or tofix): %s" % (", ".join(pay_any) or "none"))
    for w in ("pre", "tofix"):
        A("  pooled (reference), window %s: " % w + "; ".join("%s beta %+.2f bp/pct t %+.2f placebo p_beta %.3f gross %+.1f bp t %+.2f" % (
            h, res["pooled"][h][w]["beta"], res["pooled"][h][w]["t_beta"], res["rank"][h][w]["p_beta"], res["pooled"][h][w]["g_bp"],
            res["pooled"][h][w]["t_g_bp"]) for h in ("H1", "H2", "H3")))
    lv = {h: detect_level(res["plant"][h]["pre"]) for h in ("H1", "H2", "H3", "hist")}
    A("  pooled detection (80 percent) of a planted gross, window pre, in bp: " + ", ".join("%s %s" % (h, v) for h, v in lv.items()))
    A("")
    A("10. P4 (the grid lever: pause the side the flow pushes against on the last trading day)")
    warranted = bool(rep) or bool(pay_any)
    A("  %s: %s" % ("WARRANTED" if warranted else "NOT WARRANTED",
                    ("a pair repeats the literature sign or the rule pays on some pair-half; a lever test on those legs only would be the "
                     "next step" if warranted else
                     "no pair repeats the literature sign across halves and the one-trade rule does not pay a spread anywhere at t >= 2, "
                     "so a grid lever built on this flow has nothing to stand on; P4 (NOTHING) is supported by default, not measured on "
                     "the grid")))
    A("")
    A("11. CAVEATS, each with its kind")
    A("  * DEBT T-643: no JP225 bars after 2022-06 on disk, so on H3 USDJPY (and the averaged pairs) use DE40 as the foreign index;")
    A("    cure = a Dukascopy JP225 H1 fetch 2022-07..2026-07 (market data; the assistant clause of 11.10 allows it on a request naming size")
    A("    and folder).")
    A("  * DEBT T-643: no DE40 bars before 2013-10: EURUSD has no months before 2013-10 and the averaged pairs use JP225 alone then; the")
    A("    same fetch for DE40 2011-2013 cures it.")
    A("  * DEBT T-643: the independent reader (accept 3) has not run; nothing here goes to FINDINGS before it.")
    A("  * ГРАНИЦА КОРПУСА: one observation per month, about 60 month-ends per half; the planted control above says what size that sees.")
    A("  * ГРАНИЦА КОРПУСА: hourly mids - the fix itself (15:57:30-16:02:30) is not resolved inside the hour; the 16:00 point is the")
    A("    last mid of minute 16:00, so the pre window ends inside the fix window and the post window starts there.")
    A("  * ГРАНИЦА КОРПУСА: the cost is one median Robo spread (plus an assumed 0.001 pct commission per side); the spread at 08:00 /")
    A("    16:00 London on a month-end may differ from the median; no slippage.")
    A("  * ГРАНИЦА КОРПУСА: the signal is the literature's construction with CFD index proxies (US500, DE40, JP225 cash CFDs, price")
    A("    returns, no dividends, no foreign MSCI basket); the hedgers' real holdings and hedge ratios are not observed.")
    return "\n".join(L) + "\n"


def run_report(write: bool) -> int:
    res = analyse()
    try:
        import subprocess
        stamp = subprocess.run(["date", "+%Y-%m-%d %H:%M"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        stamp = ""
    stamp = stamp or time.strftime("%Y-%m-%d %H:%M (python clock)")
    txt = render(res, stamp) + verdict(res)
    print(txt)
    if write:
        with open(OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)

        def clean(o):
            if isinstance(o, dict):
                return {str(k): clean(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [clean(v) for v in o]
            if isinstance(o, (np.floating, float)):
                return None if not np.isfinite(o) else float(o)
            if isinstance(o, (np.integer,)):
                return int(o)
            if isinstance(o, np.bool_):
                return bool(o)
            return o
        with open(OUT_JSON, "w", encoding="utf-8") as f:
            json.dump(clean(res), f, indent=1)
        print("written", OUT_TXT, OUT_JSON)
    return 0


def run_prepare(only=None) -> int:
    for sym, era in cells_wanted():
        if only and (sym, era) not in only:
            continue
        t0 = time.time()
        try:
            msg = prepare_cell(sym, era)
        except Exception as exc:
            msg = "FAILED %r" % exc
        print("%s %s: %s (%.0f s)" % (sym, era, msg, time.time() - t0), flush=True)
    return 0


def run_mini() -> int:
    """Judged mini-run: builds the USDCHF ours cell from the Robo tape and reads it - the hour count, the NFP clock check and the
    month-end windows of 2022-26 (a number that exists only if the new path ran: the cell file, its clock profile, 49 month-ends)."""
    print(prepare_cell("USDCHF", "ours"), flush=True)
    ser = load_series("USDCHF", ("ours",))
    print("hours:", ser["t"].size, "first", time.strftime("%Y-%m-%d %H:%M", time.gmtime(ser["t"][0])), "last",
          time.strftime("%Y-%m-%d %H:%M", time.gmtime(ser["t"][-1])), "(server clock)")
    print("median hourly mean spread (pips): %.3f" % (np.median(ser["s"]) / pip_of("USDCHF")))
    print("weekly close clock check (hits, weeks) agree / mismatch weeks:", weekly_close_check(ser))
    eq = load_equity()
    days = month_ends(dt.date(2022, 6, 1), dt.date(2026, 7, 15))
    xs = np.array([eq.signal("USDCHF", last_weekday(*((d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12))), prev_weekday(d), True)
                   for d in days])
    pips, bp, _m0 = window_moves(ser, "USDCHF", days, 8, 16)
    ok = np.isfinite(xs) & np.isfinite(pips)
    print("month-ends %d, with signal and FX %d; signal sd %.2f pct; pre-window move sd %.1f pips" % (len(days), ok.sum(), np.nanstd(xs), np.nanstd(pips)))
    st = cluster_stats(xs[ok], pips[ok], -np.sign(xs[ok]) * pips[ok], np.arange(ok.sum()))
    print("USDCHF H3 pre: beta %+.2f pips/pct t %+.2f, rule gross %+.2f pips t %+.2f, agree %.3f" % (st["beta"], st["t_beta"], st["g"], st["t_g"], st["agree"]))
    for d, x, p in list(zip(days, xs, pips))[:4]:
        print("  ", d, "signal %+.2f" % x, "pre move %+.1f pips" % p)
    return 0


# --- self-test -------------------------------------------------------------------------------------------------

def self_test() -> int:
    fails = []

    def check(cond, msg):
        if not cond:
            fails.append(msg)

    # clocks: London -> UTC in winter and summer, server = London + 2 on every weekday 2010-2026, round trip with t587
    check(london_to_utc(dt.date(2020, 1, 15), 16) == calendar.timegm((2020, 1, 15, 16, 0, 0)), "winter: 16:00 London = 16:00 UTC")
    check(london_to_utc(dt.date(2020, 7, 15), 16) == calendar.timegm((2020, 7, 15, 15, 0, 0)), "summer: 16:00 London = 15:00 UTC")
    check(london_to_utc(dt.date(2021, 3, 26), 16) == calendar.timegm((2021, 3, 26, 16, 0, 0)), "Friday before the March change is winter")
    check(london_to_utc(dt.date(2021, 3, 29), 16) == calendar.timegm((2021, 3, 29, 15, 0, 0)), "Monday after the March change is summer")
    check(london_to_utc(dt.date(2021, 10, 29), 16) == calendar.timegm((2021, 10, 29, 15, 0, 0)), "Friday before the October change is summer")
    check(london_to_utc(dt.date(2021, 11, 1), 16) == calendar.timegm((2021, 11, 1, 16, 0, 0)), "Monday after the October change is winter")
    bad = 0
    import t587_hour_drift as H
    d = dt.date(2010, 1, 1)
    while d < dt.date(2027, 1, 1):
        if d.weekday() < 5:
            for h in (0, 8, 16, 20):
                s = london_to_server(d, h)
                if s != calendar.timegm((d.year, d.month, d.day, 0, 0, 0)) + (h + 2) * 3600:
                    bad += 1
                if int(H.server_to_utc(np.array([s]))[0]) != london_to_utc(d, h):
                    bad += 1
        d += dt.timedelta(days=1)
    check(bad == 0, "server = London + 2 h and t587.server_to_utc inverts it on every weekday 2010-2026 (bad %d)" % bad)
    check(us_dst(dt.date(2021, 3, 15)) and not us_dst(dt.date(2021, 3, 13)) and us_dst(dt.date(2021, 11, 6)) and not us_dst(dt.date(2021, 11, 8)),
          "US DST 2021: 14 March .. 7 November")

    # calendar
    check(last_weekday(2020, 5) == dt.date(2020, 5, 29) and last_weekday(2021, 3) == dt.date(2021, 3, 31), "last weekday of the month")
    check(prev_weekday(dt.date(2020, 6, 1)) == dt.date(2020, 5, 29), "previous weekday of a Monday is the Friday")
    check(month_back(dt.date(2021, 3, 31)) == dt.date(2021, 2, 26), "one month back from 31 March 2021 = 28 Feb (Sunday) -> Friday 26 Feb")
    me = month_ends(dt.date(2020, 1, 1), dt.date(2021, 1, 1))
    check(len(me) == 12 and me[0] == dt.date(2020, 1, 31), "12 month-ends in 2020")
    pl = placebo_days(dt.date(2020, 1, 1), dt.date(2020, 2, 1))
    check(pl[0] == dt.date(2020, 1, 6) and pl[-1] == dt.date(2020, 1, 28) and dt.date(2020, 1, 31) not in pl, "placebo days skip 3 + 3 weekdays")
    check(half_of(dt.date(2016, 12, 30)) == "H1" and half_of(dt.date(2017, 1, 31)) == "H2" and half_of(dt.date(2022, 6, 30)) == "H3"
          and half_of(dt.date(2010, 6, 30)) is None, "halves")

    # equity cuts: no look-ahead (a bar ending after 21:00 UTC is not used), Robo server-day bars
    base = calendar.timegm((2020, 3, 10, 0, 0, 0))
    ix = dict(end=np.array([base + 20 * 3600, base + 21 * 3600, base + 22 * 3600]), close=np.array([100.0, 101.0, 999.0]))
    check(cut_duka(ix, dt.date(2020, 3, 10)) == 101.0, "the cut takes the bar ending at 21:00 UTC, not the later one")
    check(np.isnan(cut_duka(ix, dt.date(2020, 3, 20))), "a cut more than 4 days after the last bar is NaN")
    rx = dict(day=np.array([(dt.date(2020, 3, 9) - dt.date(1970, 1, 1)).days, (dt.date(2020, 3, 11) - dt.date(1970, 1, 1)).days]),
              close=np.array([50.0, 60.0]))
    check(cut_robo(rx, dt.date(2020, 3, 10)) == 50.0 and cut_robo(rx, dt.date(2020, 3, 11)) == 60.0, "Robo cut by server date <= d")
    # signal with known index returns
    def mk_duka(vals):
        ends = np.array([calendar.timegm((2020, 3, k, 21, 0, 0)) for k in (2, 31)])
        return dict(end=ends, close=np.array(vals, dtype=float))
    eq = Equity({"US500": mk_duka([100, 110]), "DE40": mk_duka([100, 104]), "JP225": mk_duka([100, 98])}, {})
    a_, b_ = dt.date(2020, 3, 2), dt.date(2020, 3, 31)
    check(abs(eq.signal("EURUSD", a_, b_, False) - 6.0) < 1e-9, "EURUSD signal = 10 - 4")
    check(abs(eq.signal("USDJPY", a_, b_, False) - 12.0) < 1e-9, "USDJPY signal = 10 - (-2)")
    check(abs(eq.signal("USDCAD", a_, b_, False) - 9.0) < 1e-9, "average foreign = (4 - 2) / 2 -> 10 - 1")
    eq2 = Equity({"US500": mk_duka([100, 110]), "JP225": mk_duka([100, 98])}, {})
    check(np.isnan(eq2.signal("EURUSD", a_, b_, False)) and abs(eq2.signal("USDCAD", a_, b_, False) - 12.0) < 1e-9,
          "EURUSD has no signal without DE40; an average pair falls back to the index that exists")
    check(np.isnan(eq.signal("EURUSD", a_, b_, True)), "the Robo source is a different book: empty here -> NaN")

    # window moves: a synthetic cell, USD sign by pair
    T = dt.date(2020, 7, 31)
    pts = [london_to_server(T, h) for h in (0, 8, 16, 20)]
    ser = dict(t=np.array(pts, dtype=np.int64), m=np.array([1.1000, 1.1010, 1.1050, 1.1040]), s=np.zeros(4))
    p, b, m0 = window_moves(ser, "EURUSD", [T], 8, 16)
    check(abs(p[0] + 40.0) < 1e-6 and abs(b[0] + 0.0040 / 1.1010 * 1e4) < 1e-6 and m0[0] == 1.1010, "EURUSD up 40 pips = USD down 40")
    p2, _b2, _ = window_moves(dict(t=ser["t"], m=np.array([150.0, 150.10, 150.50, 150.40]), s=np.zeros(4)), "USDJPY", [T], 8, 16)
    check(abs(p2[0] - 40.0) < 1e-6, "USDJPY up 40 pips = USD up 40")
    p3, _b3, _ = window_moves(ser, "EURUSD", [dt.date(2020, 8, 3)], 8, 16)
    check(np.isnan(p3[0]), "a day without points is NaN")
    # hour points of a grid
    g = dict(mid=np.arange(130, dtype=float), spr=np.ones(130), epoch=np.arange(59, 189, dtype=np.int64), bounds=np.array([[0, 130]]))
    ht, hm, hs = hour_points(g)
    check(list(ht) == [60 * 60, 120 * 60, 180 * 60] and list(hm) == [1.0, 61.0, 121.0] and abs(hs[2] - 1.0) < 1e-12,
          "hour points: minutes 60, 120, 180 with their mids and the mean spread of the next minutes")

    # statistics: cluster bootstrap equals a naive loop with the same counts; beta = polyfit
    rng = np.random.default_rng(1)
    x = rng.normal(size=60); y = -2.0 * x + rng.normal(size=60); cl = np.repeat(np.arange(20), 3)
    g_ = -np.sign(x) * y
    W = cluster_counts(20, 50, np.random.default_rng(2))
    st = cluster_stats(x, y, g_, cl, W=W)
    check(abs(st["beta"] - np.polyfit(x, y, 1)[0]) < 1e-9, "beta = OLS slope")
    naive = []
    for row in W:
        idx = np.concatenate([np.tile(np.flatnonzero(cl == c), int(k)) for c, k in enumerate(row)])
        naive.append(np.polyfit(x[idx], y[idx], 1)[0])
    check(abs(np.std(naive) - st["se_beta"]) < 1e-9, "vectorized cluster bootstrap = the naive resample (%.6f vs %.6f)" % (np.std(naive), st["se_beta"]))
    check(st["t_beta"] < -5 and st["agree"] > 0.7 and st["t_g"] > 3, "a planted -2 slope is found with the literature sign")
    null = [cluster_stats(rng.normal(size=60), rng.normal(size=60), rng.normal(size=60), cl, B=300, seed=k)["t_beta"] for k in range(200)]
    fa = float(np.mean(np.array(null) <= -2.0))
    check(fa < 0.08, "false alarm of t <= -2 on noise is about 2.5 percent (%.3f)" % fa)
    check(abs(comm_pips("EURUSD", 1.1) - 0.22) < 1e-9 and abs(comm_pips("USDJPY", 150.0) - 0.30) < 1e-9, "commission round trip in pips")

    # observations end to end on a synthetic world: plant a known flow, the instrument finds it; random days show nothing
    rng = np.random.default_rng(5)
    lo, hi = dt.date(2017, 1, 1), dt.date(2019, 1, 1)
    days = [lo + dt.timedelta(days=k) for k in range((hi - lo).days)]
    days = [d for d in days if d.weekday() < 5]
    mends = set(month_ends(lo, hi))
    ts, ms = [], []
    flow = {}
    # synthetic index: US500 random daily, DE40 random daily, both on the Duka clock; monthly signal computed back from it
    ends = np.array([calendar.timegm((d.year, d.month, d.day, 21, 0, 0)) for d in days])
    us = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))
    de = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))
    eqs = Equity({"US500": dict(end=ends, close=us), "DE40": dict(end=ends, close=de), "JP225": dict(end=ends, close=de)}, {})
    for T in mends:
        a = last_weekday(*((T.year, T.month - 1) if T.month > 1 else (T.year - 1, 12)))
        flow[T] = eqs.signal("EURUSD", a, prev_weekday(T), False)
    price = 1.10
    for d in days:
        p0 = price
        p8 = p0 + rng.normal(0, 0.0010)
        drift = 0.0
        if d in flow and np.isfinite(flow[d]):
            drift = 0.0030 * np.sign(flow[d])                                   # USD falls 30 pips into the fix when the US beat
        p16 = p8 + rng.normal(0, 0.0010) + drift
        p20 = p16 + rng.normal(0, 0.0005)
        for h, v in ((0, p0), (8, p8), (16, p16), (20, p20)):
            ts.append(london_to_server(d, h)); ms.append(v)
        price = p20
    sers = {"EURUSD": dict(t=np.array(ts, dtype=np.int64), m=np.array(ms), s=np.zeros(len(ts)))}
    book = {s: 0.3 for s in PAIRS_ALL}
    me_ = build_obs(sers, eqs, book, "me", lo, hi)
    pl_ = build_obs(sers, eqs, book, "pl", lo, hi)
    s_me = pair_stats(me_, "EURUSD", ("H2",), "pre")
    s_pl = pair_stats(pl_, "EURUSD", ("H2",), "pre")
    check(s_me["n"] >= 22 and s_me["t_beta"] < -2 and s_me["agree"] > 0.9 and abs(s_me["g"] - 30.0) < 8.0,
          "the planted 30-pip flow is found at the month-end: n %d beta t %.2f agree %.2f gross %.1f" % (s_me["n"], s_me["t_beta"], s_me["agree"], s_me["g"]))
    check(abs(s_pl["t_g"]) < 3 and abs(s_pl["g"]) < 5.0, "random days show no flow: gross %.2f t %.2f" % (s_pl["g"], s_pl["t_g"]))
    check(abs(s_me["g_spr"] - s_me["g"] / 0.3) < 1e-9 and abs(s_me["net_spr"] - (s_me["g"] / 0.3 - 1)) < 1e-9, "gross and net in spreads")
    post = pair_stats(me_, "EURUSD", ("H2",), "post")
    check(abs(post["t_g"]) < 3.5, "no planted post-fix move -> none found (t %.2f)" % post["t_g"])
    masks = placebo_draw_masks(pl_, ("H2",), 50, 3)
    check(all(len(set(pl_["mon"][mk])) == mk.sum() for mk in masks), "a placebo draw holds one day per month (one pair)")
    rk = placebo_rank(me_, pl_, ("H2",), "pre", masks)
    check(rk["p_beta"] < 0.05 and rk["p_g"] < 0.05, "the planted month-end is extreme against the placebo draws: %.3f %.3f" % (rk["p_beta"], rk["p_g"]))
    pw = plant_power(pl_, ("H2",), "pre", masks[:40], levels=(0.0, 20.0), B=200)
    check(pw[0.0]["g"] <= 0.15 and pw[20.0]["g"] >= 0.9, "planted control: 0 bp rarely detected (%.2f), 20 bp always (%.2f)" %
          (pw[0.0]["g"], pw[20.0]["g"]))
    check(detect_level({0.0: dict(g=0.02), 0.5: dict(g=0.4), 1.0: dict(g=0.85)}) == 1.0 and detect_level({0.0: dict(g=0.0), 1.0: dict(g=0.1)}) is None,
          "detection level")
    # weekly close: a tape on the EU-rule server clock that trades Sunday 17:00 NY .. Friday 17:00 NY passes in all weeks; the same
    # market stored on a 'New York + 7' clock (server = NY + 7 h all year) misses exactly the weeks when the US and EU clocks disagree
    def tape(stamp_of):
        tt = []
        u = calendar.timegm((2021, 1, 3, 0, 0, 0))
        while u < calendar.timegm((2022, 1, 1, 0, 0, 0)):
            d = dt.date(1970, 1, 1) + dt.timedelta(days=u // 86400)
            hh = (u // 3600) % 24
            close = 21 if us_dst(d) else 22                                      # 17:00 NY in UTC
            open_ = (d.weekday() < 4) or (d.weekday() == 4 and hh < close) or (d.weekday() == 6 and hh >= close)
            if open_:
                tt.append(stamp_of(u))
            u += 3600
        return dict(t=np.array(tt, dtype=np.int64), m=np.ones(len(tt)))
    good = weekly_close_check(tape(utc_to_server))
    nyk = weekly_close_check(tape(lambda u: u + (3 if us_dst(dt.date(1970, 1, 1) + dt.timedelta(days=u // 86400)) else 2) * 3600))
    check(good["agree"][0] == good["agree"][1] > 40 and good["mismatch"][0] == good["mismatch"][1] > 0,
          "weekly close on the EU-rule clock: every week hits %r" % (good,))
    check(nyk["agree"][0] == nyk["agree"][1] and nyk["mismatch"][0] == 0 < nyk["mismatch"][1],
          "a 'New York + 7' tape misses exactly the mismatch weeks %r" % (nyk,))
    check(all(server_to_utc_one(utc_to_server(u)) == u for u in range(calendar.timegm((2021, 1, 1, 0, 0, 0)), calendar.timegm((2022, 1, 1, 0, 0, 0)), 3600)
              if not (time.gmtime(u).tm_mon == 10 and 0 <= time.gmtime(u).tm_hour <= 1 and time.gmtime(u).tm_mday >= 25)),
          "server_to_utc_one inverts utc_to_server over 2021 (the repeated October hour aside)")
    # scoring on a stub
    stub = dict(pooled={"hist": {"tofix": dict(beta=-0.5, t_beta=-2.5), "pre": dict(beta=-0.4, t_beta=-2.1), "post": dict(beta=0.1, t_beta=0.5)}},
                pairs={s: {"H3": {"tofix": dict(g_spr=0.4, n=40), "pre": dict(g_spr=0.2, n=40)}} for s in PAIRS_ALL})
    sc = score(stub)
    check(sc["P1"]["hit"] and sc["P2"]["hit"] and sc["P3"]["hit"], "stub scores P1-P3 hit")
    stub["pooled"]["hist"]["tofix"] = dict(beta=-0.5, t_beta=-1.5)
    stub["pairs"]["EURUSD"]["H3"]["tofix"]["g_spr"] = 1.5
    stub["pooled"]["hist"]["post"] = dict(beta=0.9, t_beta=2.0)
    sc = score(stub)
    check(not sc["P1"]["hit"] and not sc["P2"]["hit"] and not sc["P3"]["hit"], "stub scores P1-P3 miss")

    if fails:
        for f in fails:
            print("FAIL:", f)
        print("self-test: %d failures" % len(fails))
        return 1
    print("self-test OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.mini:
        return run_mini()
    if a.prepare:
        return run_prepare()
    if a.report:
        return run_report(not a.no_write)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
