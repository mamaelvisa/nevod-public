# -*- coding: utf-8 -*-
"""T-555: THE LIVE PERIOD AGAINST THE PAIR'S RECENT HISTORY.

Operator 05.10.2026 ~20:10: the live bots have been trading for weeks - is the freshly traded period statistically
like equal-length periods of the pair's recent history (2022-2026)?

Two readings, both against ALL equal-length windows of the history (step one day, same hour of day; the weekend
structure is held equal by the bar count, not by the weekday):

  MARKET  the live tape of each bot (C:/MT5Live/bot_state*/ticks.bin, bid) -> hourly bars -> six statistics written
          down BEFORE the count (T-555 accept 1): mean daily range, its spread, volatility of hourly changes, net
          drift, maximal excursion from the window start, share of quiet days.  Compared with the same six numbers
          of every history window of the pair (tick_cache H1 rates).  Primary unit: pips (as registered); secondary:
          basis points of the window-start price, because the price level of a cross moved by tens of percent over
          2022-2026 and a pip range depends on the level.
  BOT     the live fills (data/live_fills/<broker>/fills.jsonl) -> baskets per side -> positions opened per day and
          the share of baskets with three or more positions, against windows of the SAME set's run on our tape (the
          card of the bot's config: cycles with `levels`).  One exploratory statistic is added AFTER the liveness
          alarm of 05.10 (a flat stretch: no position on either side) and is marked as such, outside the registered
          count.

THE POOL VERDICT IS NOT "10% OF THE CELLS BY CHANCE": the cells are correlated (pairs share events, statistics share
volatility).  The null is built on the history itself - every historical window plays the part of the live period
(the same END date for all pairs, reference windows that do not overlap it) and the number of out-of-band cells it
produces is the null distribution the live count is placed in.

    python -X utf8 scripts/t555_live_regime.py --run          # computes, writes docs/reports/T555_live_regime.{txt,json}
    python -X utf8 scripts/t555_live_regime.py --self-test
"""
# table:ok - a descriptive comparison of one live period against windows of history: no arms, no lever, no verdict between configs
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import re
import sys
from dataclasses import dataclass

import numpy as np

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))          # T-570: tape_files is a sibling module; the script may be imported as scripts.t555_live_regime with only the repository root on the path
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_ROOT = "C:/MT5Live"
TICK_CACHE = os.path.join(ROOT, "tick_cache")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T555_live_regime.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T555_live_regime.json")

#: (int64 ms, float64 bid, float64 ask) - the LiveDriver._record_ticks contract (python_bridge/live/tape.py); the time is
#: the SERVER time labelled as UTC (read it with utcfromtimestamp, never fromtimestamp)
TICK = np.dtype([("msc", "<i8"), ("bid", "<f8"), ("ask", "<f8")])

STATS = ("range_mean", "range_sd", "hour_vol", "drift", "excursion", "quiet_share")
STAT_RU = {
    "range_mean": "средний суточный размах",
    "range_sd": "разброс суточного размаха",
    "hour_vol": "волатильность часовых изменений",
    "drift": "чистый снос за период",
    "excursion": "максимальный ход от начала окна",
    "quiet_share": "доля тихих дней",
}
STAT_SHORT = {"range_mean": "размах", "range_sd": "разброс", "hour_vol": "вол.час", "drift": "снос",
              "excursion": "ход", "quiet_share": "тихие"}
UNITS = ("pips", "bp")
MIN_DAY_BARS = 12        # a day enters the daily-range statistics with at least this many hourly bars
FULL_DAY_BARS = 20       # a day enters the history's "median daily range" with at least this many
TOL_BARS = 0.03          # a history window is used when its bar count is within this fraction of the live one
BAND = (5.0, 95.0)       # the band the live value is judged against, percent
SEED = 5                 # nothing here is random; kept for the self-test fixtures

#: pairs whose pip is 0.01; everything else in this project is 0.0001
JPY_PAIRS = ("USDJPY", "EURJPY", "GBPJPY", "AUDJPY", "NZDJPY", "CADJPY", "CHFJPY")


def pip_of(sym: str) -> float:
    return 0.01 if sym in JPY_PAIRS else 0.0001


# ----------------------------------------------------------------------------------------------------------------
# time
# ----------------------------------------------------------------------------------------------------------------

def _last_sunday(year: int, month: int) -> dt.date:
    d = dt.date(year, month, 31 if month in (3, 10) else 30)
    while d.weekday() != 6:
        d -= dt.timedelta(days=1)
    return d


def server_offset_hours(utc: dt.datetime) -> int:
    """The MT5 server clock of both brokers is EET/EEST: UTC+3 from 01:00 UTC on the last Sunday of March to 01:00 UTC on
    the last Sunday of October, UTC+2 otherwise (the tape time_msc is server time labelled as UTC)."""
    start = dt.datetime.combine(_last_sunday(utc.year, 3), dt.time(1, 0))
    end = dt.datetime.combine(_last_sunday(utc.year, 10), dt.time(1, 0))
    return 3 if start <= utc < end else 2


def utc_epoch_to_server_hours(ts: float) -> float:
    """Real UTC epoch seconds (fills result_ts) -> hours since epoch on the server-labelled clock of the tapes."""
    utc = dt.datetime.utcfromtimestamp(ts)
    return (ts + 3600 * server_offset_hours(utc)) / 3600.0


# ----------------------------------------------------------------------------------------------------------------
# bars
# ----------------------------------------------------------------------------------------------------------------

@dataclass
class Bars:
    h: np.ndarray     # hour index since epoch, server-labelled
    o: np.ndarray
    hi: np.ndarray
    lo: np.ndarray
    c: np.ndarray

    def __len__(self) -> int:
        return len(self.h)

    def cut(self, a: int, b: int) -> "Bars":
        """The bars with hour index in [a, b)."""
        i0 = int(np.searchsorted(self.h, a, side="left"))
        i1 = int(np.searchsorted(self.h, b, side="left"))
        return Bars(self.h[i0:i1], self.o[i0:i1], self.hi[i0:i1], self.lo[i0:i1], self.c[i0:i1])


MAX_TAPE_GAP_H = 72      # a hole in a live tape longer than this (a weekend is 49 h) means the recorder was not running


def trim_after_last_gap(b: Bars, max_gap_h: int = MAX_TAPE_GAP_H) -> tuple:
    """-> (Bars of the stretch after the LAST hole longer than `max_gap_h` hours, first hour of the tape before the cut or None)."""
    if len(b) < 2:
        return b, None
    holes = np.flatnonzero(np.diff(b.h) > max_gap_h)
    if len(holes) == 0:
        return b, None
    k = int(holes[-1]) + 1
    return Bars(b.h[k:], b.o[k:], b.hi[k:], b.lo[k:], b.c[k:]), int(b.h[0])


def read_tape(path: str) -> tuple:
    """-> (msc, bid, n_zero_rows).  Zero rows are the NTFS tail of a killed writer (python_bridge/live/tape.py: a SEAM, not
    data); for hourly bars a seam is a few lost minutes and is only counted here."""
    import tape_files                                 # T-570: the active ticks.bin of a bot is one file of a LIST (finished days under tape/)
    sd = tape_files.state_dir_of(path)
    if sd is not None:
        rec = tape_files.records(sd)
    else:
        n = os.path.getsize(path) // TICK.itemsize
        rec = np.fromfile(path, dtype=TICK, count=n)
    bad = (rec["msc"] <= 0) | (rec["bid"] <= 0) | (rec["ask"] <= 0)
    nbad = int(bad.sum())
    if nbad:
        rec = rec[~bad]
    msc = rec["msc"].copy()
    bid = rec["bid"].copy()
    if len(msc) > 1 and bool(np.any(np.diff(msc) < 0)):
        order = np.argsort(msc, kind="stable")
        msc, bid = msc[order], bid[order]
    return msc, bid, nbad


def bars_from_ticks(msc: np.ndarray, bid: np.ndarray) -> Bars:
    """Hourly bid bars (server-labelled) from time-ordered ticks."""
    if len(msc) == 0:
        e = np.zeros(0)
        return Bars(np.zeros(0, dtype=np.int64), e, e, e, e)
    hh = msc // 3_600_000
    cut = np.flatnonzero(np.diff(hh)) + 1
    s = np.concatenate(([0], cut))
    e = np.concatenate((cut, [len(hh)]))
    return Bars(hh[s].astype(np.int64), bid[s], np.maximum.reduceat(bid, s), np.minimum.reduceat(bid, s), bid[e - 1])


H1_NAME = re.compile(r"^(?P<sym>[A-Z]+)_H1_(?P<d0>\d{4}-\d{2}-\d{2})_(?P<d1>\d{4}-\d{2}-\d{2})_[0-9a-f]+_rates\.parquet$")


def history_file(sym: str, root: str = TICK_CACHE):
    """The widest-span H1 rates file of the symbol (ties: later end date, then the bigger file)."""
    best = None
    with os.scandir(root) as it:
        for e in it:
            m = H1_NAME.match(e.name)
            if not m or m.group("sym") != sym:
                continue
            d0 = dt.date.fromisoformat(m.group("d0"))
            d1 = dt.date.fromisoformat(m.group("d1"))
            key = ((d1 - d0).days, d1, e.stat().st_size)
            if best is None or key > best[0]:
                best = (key, e.path)
    return best[1] if best else None


def read_history(sym: str) -> tuple:
    """-> (Bars, file name).  MT5 rates: time is the server-labelled epoch of the bar open, prices are bid."""
    import pandas as pd
    p = history_file(sym)
    if p is None:
        raise FileNotFoundError("no H1 rates file for %s in %s" % (sym, TICK_CACHE))
    df = pd.read_parquet(p, columns=["time", "open", "high", "low", "close"])
    t = df["time"].to_numpy(dtype="int64")
    order = np.argsort(t, kind="stable")
    t = t[order]
    keep = np.concatenate(([True], np.diff(t) > 0))
    cols = [df[k].to_numpy(dtype="float64")[order][keep] for k in ("open", "high", "low", "close")]
    return Bars(t[keep] // 3600, *cols), os.path.basename(p)


# ----------------------------------------------------------------------------------------------------------------
# the six statistics of a window
# ----------------------------------------------------------------------------------------------------------------

def day_ranges(b: Bars, min_bars: int) -> tuple:
    """(daily range, day-open) of the days of the bars that carry at least `min_bars` hourly bars."""
    if len(b) == 0:
        return np.zeros(0), np.zeros(0)
    day = b.h // 24
    cut = np.flatnonzero(np.diff(day)) + 1
    s = np.concatenate(([0], cut))
    e = np.concatenate((cut, [len(b)]))
    keep = (e - s) >= min_bars
    dr = (np.maximum.reduceat(b.hi, s) - np.minimum.reduceat(b.lo, s))[keep]
    return dr, b.o[s][keep]


def quiet_thresholds(hist: Bars) -> tuple:
    """Half of the pair's median daily range over its whole history: (price units, relative to the day's open)."""
    dr, d0 = day_ranges(hist, FULL_DAY_BARS)
    return 0.5 * float(np.median(dr)), 0.5 * float(np.median(dr / d0))


def window_stats(b: Bars, pip: float, q_price: float, q_rel: float) -> np.ndarray:
    """-> float array (2, 6): rows = UNITS (pips, bp of the window-start price), columns = STATS; NaN where undefined.
    The four statistics of a level are in price units divided by the unit; the quiet share is a share of days whose range is
    below the history threshold of the same unit."""
    out = np.full((2, 6), np.nan)
    n = len(b)
    if n < 3:
        return out
    dr, d0 = day_ranges(b, MIN_DAY_BARS)
    step = np.diff(b.h) == 1
    dc = np.diff(b.c)[step]                       # only changes between CONSECUTIVE hours: a weekend or a hole is not a move
    o0 = float(b.o[0])
    price = np.full(5, np.nan)
    if len(dr) >= 1:
        price[0] = float(dr.mean())
    if len(dr) >= 2:
        price[1] = float(dr.std(ddof=1))
    if len(dc) >= 2:
        price[2] = float(dc.std(ddof=1))
    price[3] = float(b.c[-1]) - o0
    price[4] = max(float(b.hi.max()) - o0, o0 - float(b.lo.min()))
    out[0, :5] = price / pip
    out[1, :5] = price / o0 * 1e4
    if len(dr) >= 1:
        out[0, 5] = float(np.mean(dr < q_price))
        out[1, 5] = float(np.mean(dr / d0 < q_rel))
    return out


def window_starts(hist: Bars, span_h: int, start_hod: int, live_nbars: int, tol: float = TOL_BARS) -> tuple:
    """All history windows [a, a+span_h) starting at hour-of-day `start_hod` (step one day) whose bar count is within `tol`
    of the live one - the weekend structure and holes are held equal by the COUNT, not by a weekday rule.
    -> (starts int64[n], i0[n], i1[n] slice bounds into the bars, n_candidates)."""
    h = hist.h
    a_first = int(h[0]) + ((start_hod - int(h[0])) % 24)
    a_last = int(h[-1]) + 1 - span_h
    cand = np.arange(a_first, a_last + 1, 24, dtype=np.int64)
    if len(cand) == 0:
        z = np.zeros(0, dtype=np.int64)
        return z, z, z, 0
    i0 = np.searchsorted(h, cand, side="left")
    i1 = np.searchsorted(h, cand + span_h, side="left")
    ok = np.abs((i1 - i0) - live_nbars) <= tol * live_nbars
    return cand[ok], i0[ok], i1[ok], len(cand)


def enumerate_windows(hist: Bars, span_h: int, start_hod: int, live_nbars: int, pip: float, q_price: float, q_rel: float,
                      tol: float = TOL_BARS) -> tuple:
    """The six statistics of every valid history window (see window_starts).
    -> (starts int64[n], stats float[n, 2, 6], n_candidates)."""
    starts, i0, i1, n_cand = window_starts(hist, span_h, start_hod, live_nbars, tol)
    h = hist.h
    stats = np.full((len(starts), 2, 6), np.nan)
    for k, (p0, p1) in enumerate(zip(i0, i1)):
        sub = Bars(h[p0:p1], hist.o[p0:p1], hist.hi[p0:p1], hist.lo[p0:p1], hist.c[p0:p1])
        stats[k] = window_stats(sub, pip, q_price, q_rel)
    return starts, stats, n_cand


def non_overlapping(starts: np.ndarray, span_h: int) -> np.ndarray:
    """Indexes of a greedy chain of windows that do not overlap (the independence control)."""
    keep, last = [], None
    for i, a in enumerate(starts):
        if last is None or a >= last + span_h:
            keep.append(i)
            last = a
    return np.asarray(keep, dtype=np.int64)


# ----------------------------------------------------------------------------------------------------------------
# percentile and the null
# ----------------------------------------------------------------------------------------------------------------

def pct_rank(v: float, ref: np.ndarray) -> float:
    """Mid-rank percentile of v among the finite values of ref, 0..1 (a tie counts half); NaN if nothing to compare."""
    ref = ref[np.isfinite(ref)]
    if len(ref) == 0 or not np.isfinite(v):
        return float("nan")
    return (float(np.sum(ref < v)) + 0.5 * float(np.sum(ref == v))) / len(ref)


def flag_of(p: float) -> int:
    """-1 below the band, +1 above, 0 inside (band = 5..95 percent), 0 for an undefined percentile."""
    if not np.isfinite(p):
        return 0
    lo, hi = BAND[0] / 100.0, BAND[1] / 100.0
    return -1 if p < lo else (1 if p > hi else 0)


def band_of(ref: np.ndarray) -> tuple:
    ref = ref[np.isfinite(ref)]
    if len(ref) == 0:
        return float("nan"), float("nan")
    lo, hi = np.percentile(ref, BAND)
    return float(lo), float(hi)


def live_cells(live: dict, windows: dict, unit: int = 0) -> dict:
    """{sym: {"p": float[6], "flag": int[6], "lo": float[6], "hi": float[6]}} - the live value placed among ALL windows."""
    out = {}
    for sym, v in live.items():
        st = windows[sym]["stats"]
        p = np.array([pct_rank(v[unit, s], st[:, unit, s]) for s in range(6)])
        bands = [band_of(st[:, unit, s]) for s in range(6)]
        out[sym] = {"p": p, "flag": np.array([flag_of(x) for x in p]), "lo": np.array([b[0] for b in bands]),
                    "hi": np.array([b[1] for b in bands])}
    return out


def placebo(windows: dict, unit: int = 0) -> dict:
    """The null of the pool: every historical END date plays the live period for ALL pairs at once (their own spans, the
    same last hour), the reference windows of a pair are the ones that do not overlap it.  -> {"ends": ends, "K": count
    of out-of-band cells, "X": mean |2p-1|, "per_stat": out-of-band count per statistic (n_ends, 6), "P": percentile
    cells (n_ends, n_pairs, 6)}."""
    syms = list(windows)
    ends = {s: windows[s]["starts"] + windows[s]["span_h"] - 1 for s in syms}
    common = ends[syms[0]]
    for s in syms[1:]:
        common = np.intersect1d(common, ends[s])
    n = len(common)
    P = np.full((n, len(syms), 6), np.nan)
    for j, s in enumerate(syms):
        e_s = ends[s]
        row = {int(e): i for i, e in enumerate(e_s)}
        st = windows[s]["stats"][:, unit, :]
        span = windows[s]["span_h"]
        for i, e in enumerate(common):
            r = row[int(e)]
            mask = np.abs(e_s - e) >= span
            for k in range(6):
                P[i, j, k] = pct_rank(st[r, k], st[mask, k])
    lo, hi = BAND[0] / 100.0, BAND[1] / 100.0
    out_cell = (P < lo) | (P > hi)
    out_cell &= np.isfinite(P)
    K = out_cell.sum(axis=(1, 2))
    X = np.nanmean(np.abs(2 * P - 1), axis=(1, 2))
    return {"ends": common, "K": K, "X": X, "per_stat": out_cell.sum(axis=1), "P": P}


def directional(P_live: np.ndarray, P_null: np.ndarray, cols: tuple = (0, 2)) -> dict:
    """The volatility TILT of the pool: D = mean percentile of the statistics `cols` (daily range, hourly volatility) over the
    pairs - 0.5 is typical, below 0.5 quieter, above livelier.  P_live (pairs, 6); P_null (n, pairs, 6).  The null is the same D of
    every historical pseudo-live period, so pairs that move together are counted as the one observation they are."""
    d_live = float(np.nanmean(P_live[:, list(cols)]))
    d_null = np.nanmean(P_null[:, :, list(cols)], axis=(1, 2))
    p_two = (1.0 + float(np.sum(np.abs(d_null - 0.5) >= abs(d_live - 0.5) - 1e-12))) / (1.0 + len(d_null))
    return {"D_live": d_live, "D_null": d_null, "p_two": p_two, "p_quiet": (1.0 + float(np.sum(d_null <= d_live + 1e-12))) / (1.0 + len(d_null))}


def recent_mask(starts: np.ndarray, hist_last_h: int, days: int = 365) -> np.ndarray:
    """Windows that START within the last `days` days of the history."""
    return starts >= hist_last_h - 24 * days


def null_p(value: float, null: np.ndarray) -> float:
    """One-sided empirical p: how often a historical window played the live period and was at least as extreme."""
    return (1.0 + float(np.sum(null >= value))) / (1.0 + len(null))


# ----------------------------------------------------------------------------------------------------------------
# the bot: fills -> baskets
# ----------------------------------------------------------------------------------------------------------------

def journal_injections(state_dir: str) -> list:
    """Closures the bot did NOT send itself (`inject_position_closed`, reason "manual": the operator closed positions by hand
    and the bot was told) - fills.jsonl never shows them.  The journal carries no clock, only its ORDER, so each injection
    is placed by the number of order fills (opens + closes) that precede it: [{ticket, is_buy, reason, after}]."""
    out, k = [], 0
    try:
        with io.open(os.path.join(state_dir, "journal.jsonl"), encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                m = d.get("method")
                if m in ("market_open", "close_position"):
                    k += 1
                elif m == "inject_position_closed":
                    a = d.get("args") or {}
                    out.append({"ticket": a.get("ticket"), "is_buy": a.get("is_buy"), "reason": a.get("reason"), "after": k})
    except OSError:
        pass
    return out


def baskets_from_fills(rows: list, injections: list | None = None) -> dict:
    """The fills of ONE bot in time order -> baskets per side.  A basket of a side starts when the side is flat and a
    position opens and ends when the last position of the side closes; its depth is the largest number of positions the
    side held in it.  A close names its position by `ticket` == the `order` of the opening fill.  `injections` (see
    journal_injections) close positions the bot did not close itself, at the time of the fill they follow; a basket ended by
    one is marked `manual`."""
    inj = sorted(injections or [], key=lambda x: x["after"])
    events = [(float(i), "fill", r) for i, r in enumerate(rows)]
    for x in inj:
        events.append((x["after"] - 0.5, "inject", x))
    events.sort(key=lambda e: e[0])
    pos, count = {}, {"L": 0, "S": 0}
    cur = {"L": None, "S": None}
    baskets, opens, closes, injected, orphans = [], 0, 0, 0, 0
    open_ts = []
    ev_ts = []                                             # (t, +1|-1): every position opening or closing, for the flat stretches
    for _, kind, r in events:
        if kind == "fill":
            t = float(r["result_ts"])
            manual = False
            if r["op"] == "market_open":
                side = "L" if r["is_buy"] else "S"
                pos[r["order"]] = side
                count[side] += 1
                opens += 1
                open_ts.append(t)
                ev_ts.append((t, +1))
                if cur[side] is None:
                    cur[side] = {"side": side, "t_open": t, "t_close": None, "depth": 0, "n_opens": 0, "manual": False}
                    baskets.append(cur[side])
                b = cur[side]
                b["n_opens"] += 1
                b["depth"] = max(b["depth"], count[side])
                continue
            if r["op"] != "close_position":
                continue
            ticket = r.get("ticket")
        else:                                              # an injection: the closure the bot was only told about
            ticket = r.get("ticket")
            idx = min(max(int(r["after"]) - 1, 0), len(rows) - 1)
            t = float(rows[idx]["result_ts"]) if rows else 0.0
            manual = True
        side = pos.pop(ticket, None)
        if side is None:
            orphans += 1
            continue
        if manual:
            injected += 1
        else:
            closes += 1
        count[side] -= 1
        ev_ts.append((t, -1))
        if count[side] == 0:
            cur[side]["t_close"] = t
            cur[side]["manual"] = manual
            cur[side] = None
    return {"baskets": baskets, "opens": opens, "closes": closes, "injected": injected, "orphans": orphans,
            "open_now": sum(count.values()), "open_ts": open_ts, "events": ev_ts}


def flat_stretches(events: list, t_end: float) -> list:
    """events = [(t, +1|-1)] of positions opening/closing (both sides); -> [(t0, t1)] stretches with NO position, the last one
    running to t_end when the bot is flat at the end (right-censored)."""
    n, out, since = 0, [], None
    for t, d in sorted(events, key=lambda e: (e[0], -e[1])):        # at one instant an opening comes before a closing: that is not a flat
        if n == 0 and d > 0 and since is not None:
            if t > since:
                out.append((since, t))
            since = None
        n += d
        if n == 0:
            since = t
    if n == 0 and since is not None and t_end > since:
        out.append((since, t_end))
    return out


def card_cycles(card_path: str) -> dict:
    """The cycles of a run on our tape: open/close in hours of the server-labelled clock, levels, direction.  Two layouts
    exist in run_catalog: a CARD (`test_runs[*].cycles`, the run with the longest list is taken; some cards keep the list
    only for a short run and a bare count for the long ones) and a STUDY card (`payload.cycles`, window in `window`)."""
    p = card_path if os.path.isabs(card_path) else os.path.join(ROOT, card_path)
    opener = gzip.open if p.endswith(".gz") else io.open
    with opener(p, "rt", encoding="utf-8") as f:
        d = json.load(f)
    pay = d.get("payload")
    if isinstance(pay, dict) and isinstance(pay.get("cycles"), list):
        cy, period = pay["cycles"], d.get("window")
    else:
        runs = [r for r in d.get("test_runs", []) if isinstance(r.get("cycles"), list) and r["cycles"]]
        if not runs:
            raise ValueError("no cycle list in %s" % card_path)
        run = max(runs, key=lambda r: len(r["cycles"]))
        cy, period = run["cycles"], run.get("period")

    def to_h(ss):
        a = np.array([s[:26] if s else "NaT" for s in ss], dtype="datetime64[us]")
        out = a.astype("int64") / 3.6e9
        out[np.isnat(a)] = np.nan                                  # a cycle that never closed has no close time
        return out

    return {"open_h": to_h([c["open_time"] for c in cy]), "close_h": to_h([c.get("close_time") for c in cy]),
            "levels": np.array([c["levels"] for c in cy], dtype=float), "closed": np.array([bool(c.get("closed")) for c in cy]),
            "period": period, "n": len(cy)}


#: pair -> the file with the FULL-window cycles of the live set on our tape, where the live card keeps only a short list
#: (V9_EURCAD_CONS holds cycles for 2025-01..06 only; the study card of T-215 holds the whole window of the same config)
CYCLE_FALLBACK = {"EURCAD": "run_catalog/T215_ROBO_EURCAD__p402c713f/control.json"}
MIN_HISTORY_DAYS = 1000   # a cycle list shorter than this is not a reference for windows of weeks


def card_reference(card_key: str, pair: str) -> dict:
    """The cycles of a live set's CARD as a reference (`source` names the file): the card's own list, or - where the card keeps only a short one -
    the full-window cycles of the same config from CYCLE_FALLBACK."""
    cy = card_cycles(card_key)
    if (np.nanmax(cy["open_h"]) - np.nanmin(cy["open_h"])) / 24.0 < MIN_HISTORY_DAYS and pair in CYCLE_FALLBACK:
        cy = card_cycles(CYCLE_FALLBACK[pair])
        cy["source"] = CYCLE_FALLBACK[pair]
    else:
        cy["source"] = card_key
    return cy


def history_flats(cy: dict) -> np.ndarray:
    """(n, 2) hours: stretches of the history run in which NO cycle was open on either side."""
    ok = cy["closed"] & np.isfinite(cy["close_h"])
    iv = sorted(zip(cy["open_h"][ok].tolist(), cy["close_h"][ok].tolist()))
    gaps, end = [], None
    for o, c in iv:
        if end is not None and o > end:
            gaps.append((end, o))
        end = c if end is None else max(end, c)
    return np.array(gaps, dtype=float).reshape(-1, 2)


def longest_flat_days(gaps: np.ndarray, a: float, b: float) -> float:
    """Longest history flat stretch clipped to the window [a, b), in days."""
    if len(gaps) == 0:
        return 0.0
    lo = np.maximum(gaps[:, 0], a)
    hi = np.minimum(gaps[:, 1], b)
    w = hi - lo
    return float(w.max() / 24.0) if np.any(w > 0) else 0.0


def windows_inside(starts: np.ndarray, span_h: int, cy: dict) -> np.ndarray:
    """The history windows that lie INSIDE the reference's span (first opening .. last opening): a window that starts before the reference's first
    cycle counts zero positions for the hours the reference never ran, and drags the low end of the band (the twin of T-556 starts 2022-06-01, the
    history 2022-05-15)."""
    lo, hi = float(np.nanmin(cy["open_h"])), float(np.nanmax(cy["open_h"]))
    return starts[(starts >= lo) & (starts + span_h <= hi)]


def require_windows(starts: np.ndarray, span_h: int, cy: dict) -> np.ndarray:
    """The window starts of a reading, or ValueError when there is none: a bot with no history window of its length inside the reference (a twin run over a short stretch, a bot
    older than the reference) has NO reading, which the report says in words - it must not crash the report (found 2026-10-06 by a smoke run on a one-month twin)."""
    if len(starts) == 0:
        raise ValueError("no history window of %.1f days inside the reference (%d cycles)" % (span_h / 24.0, cy["n"]))
    return starts


def bot_window_stats(cy: dict, a: int, span_h: int) -> tuple:
    """(positions opened per day, share of cycles with >= 3 positions, cycles opened) for cycles OPENED in [a, a+span_h)."""
    m = (cy["open_h"] >= a) & (cy["open_h"] < a + span_h)
    n = int(m.sum())
    days = span_h / 24.0
    return float(cy["levels"][m].sum() / days), (float(np.mean(cy["levels"][m] >= 3)) if n else float("nan")), n


# ----------------------------------------------------------------------------------------------------------------
# the live layer: configs, tapes, fills
# ----------------------------------------------------------------------------------------------------------------

CONFIG_NAME = re.compile(r"^live_family_(alfa|robo)_([a-z]+)\.json$")
DEPLOY_LOG = os.path.join(LIVE_ROOT, "mother_demo_deploy_log.jsonl")
MIN_BOT_DAYS = 14        # a bot enters the behaviour reading with at least this many days of regular (non-landing) work


def local_to_server_hours(naive: dt.datetime) -> float:
    """The operator's machine clock is Moscow (UTC+3 all year); -> hours on the server-labelled clock of the tapes."""
    ts = (naive - dt.datetime(1970, 1, 1)).total_seconds() - 3 * 3600
    return utc_epoch_to_server_hours(ts)


def landing_times(path: str = DEPLOY_LOG) -> dict:
    """{config file name: local datetime of the 'drained' event} - the moment a bot was put on landing (open_first_order
    false on both sides: no new cycles, open ones keep adding; T-474)."""
    out = {}
    try:
        with io.open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if d.get("event") == "drained" and d.get("config"):
                    out[d["config"]] = dt.datetime.fromisoformat(d["at"])
    except OSError:
        pass
    return out


def load_configs(root: str = LIVE_ROOT) -> list:
    """The live family bots: [{broker, pair, name, state_dir, magic, card, landing, landing_at}] from live_family_<broker>_<pair>.json
    (the cent twins are not run).  `landing` = open_first_order false on both sides."""
    land = landing_times()
    out = []
    for fn in sorted(os.listdir(root)):
        m = CONFIG_NAME.match(fn)
        if not m or m.group(2) == "cent":
            continue
        with io.open(os.path.join(root, fn), encoding="utf-8") as f:
            d = json.load(f)
        sb, ss = d.get("settings_buy") or {}, d.get("settings_sell") or {}
        landing = (sb.get("open_first_order") is False) and (ss.get("open_first_order") is False)
        card = (d.get("card") or {}).get("path")
        at, src = land.get(fn), "deploy log"
        if landing and at is None:
            at, src = dt.datetime.fromtimestamp(os.path.getmtime(os.path.join(root, fn))), "mtime of the config file"
        out.append({"broker": m.group(1), "pair": m.group(2).upper(), "name": fn, "state_dir": d.get("state_dir"),
                    "magic": d.get("magic"), "card": card, "landing": landing, "landing_at": at, "landing_src": src})
    return out


def read_fills(broker: str, root: str = ROOT) -> list:
    rows = []
    with io.open(os.path.join(root, "data", "live_fills", broker, "fills.jsonl"), encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            try:
                rows.append(json.loads(ln))
            except ValueError:
                continue
    rows.sort(key=lambda r: float(r["result_ts"]))
    return rows


def wal_rows(state_dir: str) -> list:
    """The bot's own write-ahead log as fills rows (it is current, the exported fills.jsonl lags by hours): one row per FILLED order,
    the intent joined to its result by cid."""
    intents, results = {}, {}
    try:
        with io.open(os.path.join(state_dir, "wal.jsonl"), encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if d.get("t") == "intent":
                    intents[d["cid"]] = d
                elif d.get("t") == "result" and d.get("status") == "filled":
                    results[d["cid"]] = d
    except OSError:
        return []
    out = []
    for cid, it in intents.items():
        r = results.get(cid)
        if r is None:
            continue
        out.append({"cid": cid, "op": it.get("op"), "is_buy": it.get("is_buy"), "order": r.get("order"), "ticket": it.get("ticket"),
                    "result_ts": r.get("ts"), "lot": r.get("lot"), "magic": it.get("magic"), "src": "wal"})
    return out


def merge_rows(primary: list, extra: list) -> list:
    """Rows by cid: `primary` wins, the rows of `extra` that primary lacks are added; sorted by result time."""
    seen = {r.get("cid") for r in primary if r.get("cid")}
    rows = list(primary) + [r for r in extra if r.get("cid") not in seen]
    rows.sort(key=lambda r: float(r["result_ts"]))
    return rows


def load_tape_info(state_dir: str) -> dict | None:
    """Hourly bars of a live tape (complete hours only: the last, partial hour is dropped) and what describes the tape."""
    import tape_files                                 # T-570: the tape is a LIST of files (finished days under tape/ + ticks.bin)
    path = os.path.join(state_dir, "ticks.bin")
    if tape_files.tick_count(state_dir) < 1000:
        return None
    msc, bid, nbad = read_tape(path)
    if len(msc) < 1000:
        return None
    bars = bars_from_ticks(msc, bid)
    last_h = int(bars.h[-1])
    full = bars.cut(int(bars.h[0]), last_h)               # [first, last_h): complete bars only
    full, cut_from = trim_after_last_gap(full)             # a recorder that was down for days: the tape is the stretch after the hole
    day = msc // 86_400_000
    mondays = [int(d) for d in np.unique(day) if (int(d) + 3) % 7 == 0]
    mo = None
    if mondays:
        t = int(msc[day == mondays[-1]].min())
        mo = dt.datetime.utcfromtimestamp(t / 1000.0)
    return {"path": path, "bars": full, "n_ticks": int(len(msc)), "n_zero": nbad, "first_h": int(full.h[0]), "end_h": last_h,
            "nbars": len(full), "first_t": dt.datetime.utcfromtimestamp(int(full.h[0]) * 3600), "gap_cut_from": cut_from,
            "last_t": dt.datetime.utcfromtimestamp(int(msc[-1]) / 1000.0), "monday_open": mo}


def harmonize_ends(tapes: dict) -> dict:
    """The pool null needs every pair's live period to end at the SAME hour (a history window plays the live period for all pairs at once).  A thin
    pair whose last tick came before the hourly break (AUDNZD at 23:54 against the others at 00:20: found 06.10 at 00:50, the null came out empty and
    the report fell over) ends one hour earlier than the rest.  Every tape is cut to the end hour of the earliest-ending one; at an ordinary moment
    nothing is cut.  -> {tape path: hours cut} for the tapes that lost hours (empty when none)."""
    infos = [t for per in tapes.values() for t in per.values()]
    if not infos:
        return {}
    end = min(t["end_h"] for t in infos)
    cuts = {}
    for t in infos:
        if t["end_h"] > end:
            cuts[t["path"]] = int(t["end_h"] - end)
            t["bars"] = t["bars"].cut(int(t["first_h"]), int(end))
            t["end_h"] = int(end)
            t["nbars"] = len(t["bars"])
    return cuts


def pick_primary(tapes: dict) -> str:
    """The broker whose tape starts earliest (the longer period); a tie goes to robo."""
    return sorted(tapes, key=lambda b: (tapes[b]["first_h"], 0 if b == "robo" else 1))[0]


HB_OPEN = re.compile(r"heartbeat: .*?long=(\d+)o/(\d+)p/(\d+)c short=(\d+)o/(\d+)p/(\d+)c")


def heartbeat_open(state_dir: str, nbytes: int = 60000):
    """(long open, short open) of the LAST heartbeat of the bot's alerts.log, or None."""
    try:
        with io.open(os.path.join(state_dir, "alerts.log"), "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - nbytes))
            text = f.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    last = None
    for ln in text.splitlines():
        m = HB_OPEN.search(ln)
        if m:
            last = m
    return (int(last.group(1)), int(last.group(4))) if last else None


# ----------------------------------------------------------------------------------------------------------------
# the whole computation
# ----------------------------------------------------------------------------------------------------------------

def rel_change(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(a - b) / |b| elementwise, NaN where b is 0."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(b != 0, (a - b) / np.abs(b), np.nan)


def compute(log=print) -> dict:
    """Everything the report prints, as numbers.  Reads only: live tapes, fills, journals, cards, tick_cache rates."""
    cfgs = load_configs()
    tapes: dict = {}
    for c in cfgs:
        info = load_tape_info(c["state_dir"]) if c["state_dir"] else None
        if info is None or (info["end_h"] - info["first_h"]) < 7 * 24:
            continue
        c["tape"] = info
        tapes.setdefault(c["pair"], {})[c["broker"]] = info
    tape_cuts = harmonize_ends(tapes)
    pairs = sorted(tapes)
    log("pairs with a live tape of 7 days or more: %s" % ", ".join(pairs))

    hist_of, windows, live, meta = {}, {}, {}, {}
    for sym in pairs:
        hist, fname = read_history(sym)
        hist_of[sym] = hist
        pip = pip_of(sym)
        qp, qr = quiet_thresholds(hist)
        prim = pick_primary(tapes[sym])
        t = tapes[sym][prim]
        span_h = t["end_h"] - t["first_h"]
        starts, stats, n_cand = enumerate_windows(hist, span_h, t["first_h"] % 24, t["nbars"], pip, qp, qr)
        windows[sym] = {"starts": starts, "stats": stats, "span_h": span_h}
        live[sym] = window_stats(t["bars"], pip, qp, qr)
        idx = non_overlapping(starts, span_h)
        meta[sym] = {"primary": prim, "tape": t, "hist_file": fname, "hist_first_h": int(hist.h[0]), "hist_last_h": int(hist.h[-1]),
                     "n_cand": n_cand, "n_win": len(starts), "indep_idx": idx, "pip": pip, "qp": qp, "qr": qr,
                     "median_range_pips": 2 * qp / pip}
        log("%s: %d windows of %d candidates (%d independent), live %d bars" % (sym, len(starts), n_cand, len(idx), t["nbars"]))
    usable = [s for s in pairs if len(windows[s]["starts"]) >= 50]
    skipped = [s for s in pairs if s not in usable]

    R: dict = {"pairs": usable, "skipped": skipped, "meta": meta, "tapes": tapes, "cfgs": cfgs, "tape_cuts": tape_cuts}
    wsel = {s: windows[s] for s in usable}
    lsel = {s: live[s] for s in usable}
    R["live"] = lsel
    R["windows"] = wsel
    R["cells"] = {u: live_cells(lsel, wsel, k) for k, u in enumerate(UNITS)}
    R["indep"] = {}
    for sym in usable:
        idx = meta[sym]["indep_idx"]
        st = wsel[sym]["stats"][idx]
        R["indep"][sym] = np.array([pct_rank(lsel[sym][0, s], st[:, 0, s]) for s in range(6)])
    R["recent"] = {}
    for sym in usable:
        msk = recent_mask(wsel[sym]["starts"], meta[sym]["hist_last_h"])
        R["recent"][sym] = {"n": int(msk.sum()), "cells": live_cells({sym: lsel[sym]}, {sym: {"stats": wsel[sym]["stats"][msk]}}, 0)[sym]}
    R["pool"] = {}
    for k, u in enumerate(UNITS):
        pl = placebo(wsel, k)
        cells = R["cells"][u]
        flags = np.array([cells[s]["flag"] for s in usable])               # (pairs, 6)
        P = np.array([cells[s]["p"] for s in usable])
        K_live = int(np.sum(flags != 0))
        X_live = float(np.nanmean(np.abs(2 * P - 1)))
        per_stat = np.sum(flags != 0, axis=0)
        R["pool"][u] = {"K_live": K_live, "X_live": X_live, "per_stat_live": per_stat, "null": pl, "tilt": directional(P, pl["P"]),
                        "p_K": null_p(K_live, pl["K"]), "p_X": null_p(X_live, pl["X"]),
                        "p_stat": [null_p(per_stat[s], pl["per_stat"][:, s]) for s in range(6)]}
    # the instrument: two broker feeds of the same market, and the tape thinned
    R["cross"], R["thin"] = {}, {}
    for sym in usable:
        pip, qp, qr = meta[sym]["pip"], meta[sym]["qp"], meta[sym]["qr"]
        tp = tapes[sym]
        if len(tp) >= 2:
            a = max(t["first_h"] for t in tp.values())
            b = min(t["end_h"] for t in tp.values())
            R["cross"][sym] = {"range": (a, b), "stats": {br: window_stats(t["bars"].cut(a, b), pip, qp, qr)[0] for br, t in tp.items()}}
        t = meta[sym]["tape"]
        msc, bid, _ = read_tape(t["path"])
        full = window_stats(t["bars"], pip, qp, qr)[0]
        th = {}
        for k in (2, 4):
            bb = bars_from_ticks(msc[::k], bid[::k]).cut(t["first_h"], t["end_h"])
            th[k] = rel_change(window_stats(bb, pip, qp, qr)[0], full)
        R["thin"][sym] = th
        del msc, bid
    R["bots"] = bot_readings(cfgs, hist_of, meta, log)
    R["stamp"] = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    return R


def bot_readings(cfgs: list, hist_of: dict, meta: dict, log=print, ref_of=None) -> list:
    """One row per live bot with a tape: the live facts from fills + journal, and - when the bot worked regularly for 14 days
    or more and its card has a cycle list - the position of the live numbers among equal-length windows of the card's run.
    `ref_of(config) -> cycle dict (as card_cycles returns, plus "source") or None` replaces the card as the reference (T-556: the static twin);
    without it the readings are exactly the card readings."""
    fills = {b: read_fills(b) for b in ("alfa", "robo")}
    cyc_cache, out = {}, []
    for c in cfgs:
        t = c.get("tape")
        if t is None:
            continue
        rows = [r for r in fills[c["broker"]] if r.get("magic") == c["magic"]]
        n_file = len(rows)
        rows = merge_rows(rows, wal_rows(c["state_dir"]))
        res = baskets_from_fills(rows, journal_injections(c["state_dir"]))
        hb = heartbeat_open(c["state_dir"])
        a, b = t["first_h"], t["end_h"]
        land_h = local_to_server_hours(c["landing_at"]) if (c["landing"] and c["landing_at"]) else None
        if land_h is not None:
            b = min(b, int(land_h))
        span_h = b - a
        days = span_h / 24.0
        hrs = lambda ts: utc_epoch_to_server_hours(ts)
        bk = [x for x in res["baskets"] if a <= hrs(x["t_open"]) < b]
        closed = [x for x in bk if x["t_close"] is not None]
        opn = [x for x in bk if x["t_close"] is None]
        deep_c = sum(x["depth"] >= 3 for x in closed)
        deep_o = sum(x["depth"] >= 3 for x in opn)
        unk_o = len(opn) - deep_o
        n_all = len(bk)
        row = {"name": c["name"], "broker": c["broker"], "pair": c["pair"], "landing": c["landing"], "land_h": land_h,
               "landing_src": c.get("landing_src"),
               "a": a, "b": b, "days": days, "n_fills": len(rows), "n_wal_extra": len(rows) - n_file, "opens": res["opens"], "closes": res["closes"],
               "injected": res["injected"], "orphans": res["orphans"], "open_now": res["open_now"],
               "hb_open": (hb[0] + hb[1]) if hb else None, "baskets": n_all, "closed": len(closed), "open": len(opn),
               "manual": sum(1 for x in closed if x.get("manual")), "deep_c": deep_c, "deep_o": deep_o, "unk_o": unk_o,
               "opens_in": sum(1 for ts in res["open_ts"] if a <= hrs(ts) < b), "ref": None}
        row["opens_per_day"] = row["opens_in"] / days if days > 0 else float("nan")
        row["deep_lo"] = (deep_c + deep_o) / n_all if n_all else float("nan")
        row["deep_hi"] = (deep_c + deep_o + unk_o) / n_all if n_all else float("nan")
        flats = flat_stretches([(hrs(ts), d) for ts, d in res["events"]], float(b))
        flats = [(max(x0, a), min(x1, b)) for x0, x1 in flats if x1 > a and x0 < b]
        row["flat_days"] = max([(x1 - x0) / 24.0 for x0, x1 in flats], default=0.0)
        row["flat_censored"] = bool(flats) and abs(flats[-1][1] - b) < 1e-9
        if days >= MIN_BOT_DAYS and (c["card"] or ref_of is not None):
            try:
                key = ("reference", c["pair"]) if ref_of is not None else c["card"]
                if key not in cyc_cache:
                    if ref_of is not None:
                        cy = ref_of(c)
                        if cy is None:
                            raise KeyError("no reference cycles for %s" % c["pair"])
                    else:
                        cy = card_reference(key, c["pair"])
                    cyc_cache[key] = (cy, history_flats(cy))
                cy, gaps = cyc_cache[key]
                nb = int(np.sum((t["bars"].h >= a) & (t["bars"].h < b)))
                pip, qp, qr = meta[c["pair"]]["pip"], meta[c["pair"]]["qp"], meta[c["pair"]]["qr"]
                starts, _, _, n_cand = window_starts(hist_of[c["pair"]], span_h, a % 24, nb)
                if cy.get("inside_only"):
                    starts = windows_inside(starts, span_h, cy)
                starts = require_windows(starts, span_h, cy)
                vals = np.array([list(bot_window_stats(cy, int(s), span_h)) + [longest_flat_days(gaps, float(s), float(s + span_h))]
                                 for s in starts])
                ref = {"source": cy["source"], "n_cycles": cy["n"], "n_win": len(starts), "n_cand": n_cand, "opens": vals[:, 0],
                       "deep": vals[:, 1], "flat": vals[:, 3], "n_cyc_win": vals[:, 2]}
                ref["p_opens"] = pct_rank(row["opens_per_day"], vals[:, 0])
                ref["band_opens"] = band_of(vals[:, 0])
                ref["p_deep_lo"] = pct_rank(row["deep_lo"], vals[:, 1])
                ref["p_deep_hi"] = pct_rank(row["deep_hi"], vals[:, 1])
                ref["band_deep"] = band_of(vals[:, 1])
                ref["p_flat"] = pct_rank(row["flat_days"], vals[:, 3])
                ref["band_flat"] = band_of(vals[:, 3])
                row["ref"] = ref
            except (OSError, ValueError, KeyError) as e:
                row["ref_error"] = repr(e)[:120]
        out.append(row)
        log("bot %s: %.1f d, opens/day %.2f, baskets %d, recon fills %d vs heartbeat %s" % (
            c["name"], days, row["opens_per_day"], n_all, row["open_now"], row["hb_open"]))
    return out


# ----------------------------------------------------------------------------------------------------------------
# the verdict and the report
# ----------------------------------------------------------------------------------------------------------------

STATIC_RERUN_TASK = "T-556"      # the owner of the debt named in the report (a static twin of each live set on our tape)


def pair_counts(R: dict, unit: str = "pips") -> dict:
    """What the cells say, as numbers: per-statistic out-of-band pairs, pairs with two or more such statistics, quiet and loud pairs
    (the live mean daily range in the lower or upper third of the pair's windows)."""
    pairs = R["pairs"]
    cells = R["cells"][unit]
    flags = np.array([cells[s]["flag"] for s in pairs])
    P = np.array([cells[s]["p"] for s in pairs])
    return {"n_pairs": len(pairs), "per_stat": (flags != 0).sum(axis=0), "ge2": [s for s, f in zip(pairs, flags) if (f != 0).sum() >= 2],
            "quiet": [s for s, p in zip(pairs, P) if p[0] < 1.0 / 3.0], "loud": [s for s, p in zip(pairs, P) if p[0] > 2.0 / 3.0],
            "below": (flags == -1).sum(axis=0), "above": (flags == 1).sum(axis=0)}


def judge(R: dict) -> list:
    """predict_1005c of T-555, item by item, by number.  -> [(item, verdict, text)]."""
    pc = pair_counts(R)
    n = pc["n_pairs"]
    out = []
    worst = int(np.max(pc["per_stat"]))
    parts = ", ".join("%s %d" % (STAT_SHORT[s], int(v)) for s, v in zip(STATS, pc["per_stat"]))
    out.append(("(а) по рынку не больше 2 пар вне полосы на каждую статистику", "ПОПАЛ" if worst <= 2 else "МИМО",
                "пар вне полосы по статистикам: %s (из %d пар%s)" % (parts, n, "" if n == 7 else "; в предсказании стояло 'из 7'")))
    q = len(pc["quiet"])
    out.append(("(б) сдвиг, если есть, в сторону ТИШЕ: 4 и более пар с размахом в нижней трети", "ПОПАЛ" if q >= 4 else "МИМО",
                "размах в нижней трети у %d пар из %d (%s); в верхней трети у %d (%s)" % (
                    q, n, ", ".join(pc["quiet"]) or "-", len(pc["loud"]), ", ".join(pc["loud"]) or "-")))
    bots = [b for b in R["bots"] if b["pair"] in ("EURCAD", "AUDCAD") and b["ref"]]
    inside = [b for b in bots if flag_of(b["ref"]["p_opens"]) == 0]
    txt = "; ".join("%s %s: %.2f в сутки, процентиль %.0f, полоса %.2f..%.2f" % (
        b["pair"], b["broker"], b["opens_per_day"], 100 * b["ref"]["p_opens"], b["ref"]["band_opens"][0], b["ref"]["band_opens"][1])
        for b in bots)
    ok = bool(bots) and len(inside) == len(bots)
    out.append(("(в) число открытий в сутки у EURCAD и AUDCAD в полосе окон истории того же набора",
                ("ПОПАЛ ПО ЧИСЛАМ" if ok else "МИМО ПО ЧИСЛАМ") + ", ВЫВОД О РЕЖИМЕ ЗАПРЕЩЁН (эталон неравноценен, долг %s)" % STATIC_RERUN_TASK,
                "%d из %d ботов в полосе: %s" % (len(inside), len(bots), txt)))
    ge2 = pc["ge2"]
    verdict = "ПОПАЛ" if len(ge2) <= 2 else ("МИМО (сдвиг на большинстве пар)" if len(ge2) * 2 > n else "МИМО (отклонения шире, чем у 1-2 пар)")
    out.append(("(г) в целом похож, отклонения у 1-2 пар; сдвиг режима на большинстве пар - 20%", verdict,
                "пар с двумя и более статистиками вне полосы: %d из %d (%s)" % (len(ge2), n, ", ".join(ge2) or "-")))
    return out


def _fmt_pct(p: float, flag: int) -> str:
    return "  n/a " if not np.isfinite(p) else "%4.0f%s " % (100 * p, "*" if flag else " ")


def _matrix(R: dict, unit: str, key: str = "p") -> list:
    cells = R["cells"][unit]
    head = "пара     лента  суток  окон  |" + "".join("%9s" % STAT_SHORT[s] for s in STATS)
    lines = [head]
    for sym in R["pairs"]:
        m = R["meta"][sym]
        p = cells[sym]["p"] if key == "p" else R["indep"][sym]
        fl = cells[sym]["flag"] if key == "p" else np.array([flag_of(x) for x in p])
        lines.append("%-8s %-5s %6.1f %5d  |" % (sym, m["primary"], R["windows"][sym]["span_h"] / 24.0, m["n_win"] if key == "p" else len(m["indep_idx"]))
                     + "".join("%9s" % _fmt_pct(p[i], fl[i]).strip() for i in range(6)))
    return lines


def _matrix_recent(R: dict) -> list:
    head = "пара     лента  суток  окон  |" + "".join("%9s" % STAT_SHORT[s] for s in STATS)
    lines = [head]
    for sym in R["pairs"]:
        rc = R["recent"][sym]
        c = rc["cells"]
        lines.append("%-8s %-5s %6.1f %5d  |" % (sym, R["meta"][sym]["primary"], R["windows"][sym]["span_h"] / 24.0, rc["n"])
                     + "".join("%9s" % _fmt_pct(c["p"][i], c["flag"][i]).strip() for i in range(6)))
    return lines


def _hours_label(h: float) -> str:
    return dt.datetime.utcfromtimestamp(h * 3600).strftime("%d.%m %H:%M")


def header_lines(R: dict) -> list:
    """The first lines of the report.  The provenance line (profile, units read, window) has to stay inside provenance.HEAD_LINES:
    the preflight check of T-279 reddens a fresh finding whose report lacks it."""
    if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from provenance import stamp
    n_tapes = sum(len(v) for v in R["tapes"].values())
    n_win = sum(len(R["windows"][s]["starts"]) for s in R["pairs"])
    firsts = [m["tape"]["first_t"] for m in R["meta"].values()]
    lasts = [m["tape"]["last_t"] for m in R["meta"].values()]
    live = "%s..%s" % (min(firsts).strftime("%d.%m"), max(lasts).strftime("%d.%m.%Y")) if firsts else "нет"
    prov = stamp(profile="нет (рыночные ряды: бары bid, издержки и спред не участвуют; сделки ботов - факт брокера)",
                 units={"пар": len(R["pairs"]), "лент ботов": n_tapes, "окон истории": n_win, "ботов": len(R["bots"])},
                 window="живое %s (у разных ботов %.1f-%.1f суток), история 2022-05..2026-07" % (
                     live, min(R["windows"][s]["span_h"] for s in R["pairs"]) / 24.0, max(R["windows"][s]["span_h"] for s in R["pairs"]) / 24.0),
                 source="C:/MT5Live/bot_state*/ticks.bin, tick_cache/*_H1_*_rates.parquet, data/live_fills, wal.jsonl и journal.jsonl ботов, карточки run_catalog")
    return ["T-555: ЖИВОЙ ПЕРИОД ПРОТИВ НЕДАВНЕЙ ИСТОРИИ ПАРЫ", prov,
            "сформирован %s скриптом scripts/t555_live_regime.py (только чтение: живые ленты, сделки, журналы ботов, карточки, часовые ряды tick_cache)" % R["stamp"], ""]


def bot_lines(b: dict) -> list:
    """The report lines of ONE live bot: the facts from fills and journal, and its position among the reference windows (a blank line first)."""
    L: list = []
    add = L.append
    tag = "ПОСАДКА с %s" % _hours_label(b["land_h"]) if b["landing"] and b["land_h"] else ("посадка (время не найдено)" if b["landing"] else "обычная работа")
    add("")
    add("%-18s %-5s период %s .. %s (%.1f сут), %s" % (b["name"].replace(".json", ""), b["pair"], _hours_label(b["a"]), _hours_label(b["b"]), b["days"], tag))
    add("   живое: позиций открыто %d (%.2f в сутки); циклов %d (закрыто %d, из них вручную %d; открыто %d); глубоких (3+ позиций) %d закрытых + %d открытых, неясных открытых %d -> доля %.2f..%.2f" % (
        b["opens_in"], b["opens_per_day"], b["baskets"], b["closed"], b["manual"], b["open"], b["deep_c"], b["deep_o"], b["unk_o"], b["deep_lo"], b["deep_hi"]))
    ok = "СОШЛОСЬ" if b["hb_open"] is not None and b["open_now"] == b["hb_open"] else "НЕ СОШЛОСЬ"
    add("   сверка с сердцебиением: открыто по сделкам и журналу %d (открытий %d, закрытий %d, вручную %d, без пары %d), сердцебиение %s -> %s" % (
        b["open_now"], b["opens"], b["closes"], b["injected"], b["orphans"], b["hb_open"], ok))
    add("   самый длинный отрезок без позиций на обеих сторонах: %.2f сут%s" % (b["flat_days"], " (идёт до конца периода)" if b["flat_censored"] else ""))
    r = b["ref"]
    if r:
        add("   эталон %s (циклов %d), окон %d из %d:" % (r["source"], r["n_cycles"], r["n_win"], r["n_cand"]))
        add("      позиций в сутки: живое %.2f, процентиль %.0f%s, полоса %.2f..%.2f, медиана %.2f" % (
            b["opens_per_day"], 100 * r["p_opens"], "*" if flag_of(r["p_opens"]) else "", r["band_opens"][0], r["band_opens"][1], float(np.nanmedian(r["opens"]))))
        add("      доля глубоких: живое %.2f..%.2f, процентиль %.0f..%.0f%s, полоса %.2f..%.2f, медиана %.2f" % (
            b["deep_lo"], b["deep_hi"], 100 * r["p_deep_lo"], 100 * r["p_deep_hi"],
            "*" if (flag_of(r["p_deep_lo"]) != 0 and flag_of(r["p_deep_lo"]) == flag_of(r["p_deep_hi"])) else "",
            r["band_deep"][0], r["band_deep"][1], float(np.nanmedian(r["deep"]))))
        add("      самый длинный отрезок без позиций (дополнительно, вне записанного счёта): живое %.2f сут, процентиль %.0f, полоса %.2f..%.2f" % (
            b["flat_days"], 100 * r["p_flat"], r["band_flat"][0], r["band_flat"][1]))
    elif b["days"] < MIN_BOT_DAYS:
        add("   сравнения с историей нет: меньше %d суток обычной работы" % MIN_BOT_DAYS)
    elif not b["pair"] in ("EURCAD", "AUDCAD", "EURUSD"):
        add("   сравнения с историей нет: у набора нет карточки со списком циклов")
    else:
        add("   сравнения с историей нет: %s" % b.get("ref_error", "нет эталона"))
    return L


def render(R: dict) -> str:
    L: list = []
    add = L.append
    pairs = R["pairs"]
    L.extend(header_lines(R))
    if R.get("tape_cuts"):
        add("ЗАМЕЧАНИЕ: ленты обрезаны до общего часа окончания (у части пар последний тик пришёл раньше): %s" % ", ".join(
            "%s на %d ч" % (os.path.basename(os.path.dirname(p)), h) for p, h in sorted(R["tape_cuts"].items())))
        add("")
    add("ВОПРОС ОПЕРАТОРА (05.10 около 20:10): боты работают несколько недель - статистически ли свежий проторгованный период идентичен таким периодам в недавней истории пары?")
    add("")
    add("ЧТО СРАВНИВАЕТСЯ И КАК (правила записаны в реестре T-555 до счёта, accept 1-2 и predict_1005c)")
    add("* РЫНОК: живая лента тиков бота (bid) -> часовые бары -> шесть статистик: средний суточный размах, разброс суточного размаха, волатильность часовых изменений,")
    add("  чистый снос за период, максимальный ход от начала окна, доля тихих дней (размах ниже половины медианного размаха этой пары за всю историю).")
    add("  Те же шесть чисел считаются у КАЖДОГО окна той же длины в часовых рядах пары 2022-05..2026-07 (шаг сутки, тот же час начала; недели с дырами и окна,")
    add("  начатые в выходной, отсеиваются по числу баров: допуск %.0f%%). Живое значение получает ПРОЦЕНТИЛЬ среди окон; вне полосы %.0f-%.0f%% помечено звёздочкой." % (
        100 * TOL_BARS, BAND[0], BAND[1]))
    add("  Основная единица - пипсы (как записано); вторая - базисные пункты от цены начала окна (уровень цены кроссов за эти годы уходил на десятки процентов).")
    add("* ПУЛ: ячейки (пара x статистика) зависимы - пары делят события, статистики делят волатильность. Поэтому 'около 10% случайно' не используется: нуль строится на самой")
    add("  истории - каждое окно истории играет роль живого периода для ВСЕХ пар сразу (общий последний час), справочные окна не пересекают его, считается число ячеек вне полосы.")
    add("* БОТЫ: открытия и циклы живых ботов из сделок и журнала (ручные закрытия видны только в журнале), против окон прогона ТОГО ЖЕ набора на нашей ленте (карточка, циклы).")
    add("")
    add("1. РЫНОК")
    add("")
    add("1.1 Данные")
    for sym in pairs:
        m = R["meta"][sym]
        t = m["tape"]
        add("%-7s лента %-5s %s -> %s (сервер), %d тиков, %d нулевых записей, %d часовых баров; история %s (%s .. %s), окон годных %d из %d, независимых %d" % (
            sym, m["primary"], t["first_t"].strftime("%d.%m %H:%M"), t["last_t"].strftime("%d.%m %H:%M"), t["n_ticks"], t["n_zero"], t["nbars"],
            m["hist_file"].split("_rates")[0], _hours_label(m["hist_first_h"])[:5], _hours_label(m["hist_last_h"])[:5], m["n_win"], m["n_cand"], len(m["indep_idx"])))
        if t.get("gap_cut_from"):
            add("        (лента %s начиналась %s, дальше дыра больше %d часов: взят отрезок после последней дыры)" % (sym, _hours_label(t["gap_cut_from"]), MAX_TAPE_GAP_H))
    if R["skipped"]:
        add("не вошли в счёт (меньше 50 годных окон): %s" % ", ".join(R["skipped"]))
    add("начало недели на лентах (первый тик последнего понедельника, сервер): " + ", ".join(
        "%s/%s %s" % (sym, br, t["monday_open"].strftime("%H:%M:%S") if t["monday_open"] else "-") for sym in pairs for br, t in sorted(R["tapes"][sym].items())))
    add("")
    add("1.2 ПРОЦЕНТИЛЬ живого значения среди окон истории, пипсы (звёздочка - вне полосы %.0f-%.0f%%)" % BAND)
    L.extend(_matrix(R, "pips"))
    add("")
    add("1.2б ТО ЖЕ среди окон, начатых в ПОСЛЕДНИЕ 12 МЕСЯЦЕВ истории (вторичное чтение: 'недавняя история' в вопросе оператора)")
    L.extend(_matrix_recent(R))
    add("")
    add("1.3 Живые значения, медианы окон и полоса, пипсы")
    add("%-17s%s" % ("", "".join("%17s" % STAT_SHORT[s] for s in STATS)))
    for sym in pairs:
        c = R["cells"]["pips"][sym]
        st = R["windows"][sym]["stats"][:, 0, :]
        lv = R["live"][sym][0]
        add("%-7s живое    %s" % (sym, "".join("%17.2f" % v for v in lv)))
        add("        медиана   %s" % "".join("%17.2f" % np.nanmedian(st[:, i]) for i in range(6)))
        add("        полоса    %s" % "".join("%17s" % ("%.1f..%.1f" % (c["lo"][i], c["hi"][i]) if i < 5 else "%.2f..%.2f" % (c["lo"][i], c["hi"][i])) for i in range(6)))
    add("")
    add("1.4 ТО ЖЕ в базисных пунктах от цены начала окна (вторичное чтение; расхождение с 1.2 само по себе показание)")
    L.extend(_matrix(R, "bp"))
    add("")
    add("1.5 Контроль независимости: тот же процентиль среди НЕПЕРЕСЕКАЮЩИХСЯ окон")
    L.extend(_matrix(R, "pips", key="indep"))
    add("")
    add("1.6 Контроль прибора")
    add("две ленты одного рынка у двух брокеров за общий отрезок, (альфа минус робо) / робо в процентах; доля тихих дней - разность в процентных пунктах:")
    for sym, cr in sorted(R["cross"].items()):
        s = cr["stats"]
        d = rel_change(s["alfa"], s["robo"])
        parts = ["%s %s" % (STAT_SHORT[STATS[i]], ("%+.1f%%" % (100 * d[i])) if np.isfinite(d[i]) else "n/a") for i in range(5)]
        parts.append("тихие %+.1f п.п." % (100 * (s["alfa"][5] - s["robo"][5])))
        add("%-7s %s .. %s: %s" % (sym, _hours_label(cr["range"][0]), _hours_label(cr["range"][1]), ", ".join(parts)))
    for sym, th in sorted(R["thin"].items()):
        add("%-7s лента прорежена вдвое / вчетверо: размах %+.1f%% / %+.1f%%, вол.час %+.1f%% / %+.1f%%, ход %+.1f%% / %+.1f%% (оценка недобора экстремумов опросом бота)" % (
            sym, 100 * th[2][0], 100 * th[4][0], 100 * th[2][2], 100 * th[4][2], 100 * th[2][4], 100 * th[4][4]))
    add("")
    add("1.7 ПУЛ: число ячеек вне полосы у живого периода против нуля истории")
    for u, name in (("pips", "пипсы (основное)"), ("bp", "базисные пункты (вторичное)")):
        pl = R["pool"][u]
        nl = pl["null"]
        cells_n = len(pairs) * 6
        add("%s: у живого вне полосы %d из %d ячеек; мера удалённости X = %.2f (0 - всё посередине, 1 - всё на краю)" % (u, pl["K_live"], cells_n, pl["X_live"]))
        add("   нуль истории (%d пробных периодов, каждый играет живого сразу для всех пар): число ячеек вне полосы - медиана %.0f, 90-й процентиль %.0f, максимум %d; X - медиана %.2f, 90-й процентиль %.2f" % (
            len(nl["ends"]), np.median(nl["K"]), np.percentile(nl["K"], 90), int(np.max(nl["K"])), np.nanmedian(nl["X"]), np.nanpercentile(nl["X"], 90)))
        add("   место живого: по числу ячеек p = %.3f, по мере X p = %.3f (доля пробных периодов не менее крайних; %s)" % (pl["p_K"], pl["p_X"], name))
        tl = pl["tilt"]
        add("   НАКЛОН волатильности D (среднее по парам процентилей размаха и вол.час; 0.50 типично, ниже - тише): живое %.2f; нуль истории: медиана %.2f, полоса 5-95%% %.2f..%.2f; p по обе стороны %.3f, p в сторону 'тише' %.3f" % (
            tl["D_live"], np.median(tl["D_null"]), np.percentile(tl["D_null"], 5), np.percentile(tl["D_null"], 95), tl["p_two"], tl["p_quiet"]))
        add("   по статистикам (пар вне полосы у живого / медиана нуля / p): " + "; ".join(
            "%s %d / %.0f / %.2f" % (STAT_SHORT[s], int(pl["per_stat_live"][i]), np.median(nl["per_stat"][:, i]), pl["p_stat"][i]) for i, s in enumerate(STATS)))
    add("   пробные периоды сдвинуты на сутки и перекрываются, независимых среди них около %d (по самой длинной группе) - точность p грубая" % (
        max(1, int(len(R["pool"]["pips"]["null"]["ends"]) / max(1.0, max(R["windows"][s]["span_h"] for s in pairs) / 24.0)))))
    add("")
    add("2. БОТЫ (поведение по сделкам и журналам)")
    add("правила: цикл стороны = от открытия первой позиции плоской стороны до закрытия последней; глубина = наибольшее число позиций стороны в цикле; открытия = рыночные")
    add("открытия в сделках; закрытия вручную берутся из журнала бота (inject_position_closed, время только по порядку записей). Период бота на посадке (T-474: новые циклы")
    add("выключены) обрезан моментом посадки. Эталон - циклы карточки (позиции в сутки = сумма уровней циклов, открытых в окне, на число суток).")
    lands = [b for b in R["bots"] if b["landing"]]
    if lands:
        add("")
        add("Боты на ПОСАДКЕ (T-474: open_first_order=false на обеих сторонах, новые циклы выключены; их молчание НАМЕРЕННОЕ, не остановка): " + "; ".join(
            "%s с %s (%s)" % (b["name"].replace(".json", ""), _hours_label(b["land_h"]) if b["land_h"] else "?", b.get("landing_src") or "?") for b in lands))
    if any(b["n_wal_extra"] for b in R["bots"]):
        add("Сделки дополнены журналом самого бота (wal.jsonl): выгрузка data/live_fills отстаёт от бота на часы; добавлено строк: " + ", ".join(
            "%s %d" % (b["name"].replace("live_family_", "").replace(".json", ""), b["n_wal_extra"]) for b in R["bots"] if b["n_wal_extra"]))
    for b in R["bots"]:
        L.extend(bot_lines(b))
    add("")
    add("ДОЛГ (%s): эталон поведения - прогон карточки по расписанию надзирателя (engine supervisor-campaign-fast: ADX-ворота use_adx_gate=true выключают первые ордера в тренде И шаг, тейк и лот пересчитываются по волатильности), а живой бот статичен" % STATIC_RERUN_TASK)
    add("по замыслу (scripts/live_family_from_card.py: ни ворот, ни пересчёта шага и лота). Сравнение поведения ниже поэтому читается как 'живое против расписания надзирателя', а не как 'живое против того же набора'.")
    add("Лечится перезапуском статичного двойника каждого живого набора на нашей ленте (тяжёлый прогон, ждёт слот после этапа 2 кампании); пока он не посчитан, выводов о режиме по поведению не делается.")
    add("")
    add("3. СУД ПРЕДСКАЗАНИЯ predict_1005c (по числам)")
    for item, verdict, text in judge(R):
        add("%s -> %s" % (item, verdict))
        add("      %s" % text)
    add("")
    add("4. ГРАНИЦА КОРПУСА (предела, который не лечится прогоном)")
    add("* Живой период - ОДНО наблюдение режима на пару (1-5 недель); окна истории зависимы (перекрываются, шаг сутки), пары зависимы (общие события: доллар, нефть, ставки).")
    add("* История - четыре года одного рынка; сезонность (сентябрь-октябрь против лета) контролем не закрыта: сезонных точек всего четыре.")
    add("* Лента бота опрашивается, а не пишется сплошным потоком: экстремумы внутри секунды теряются (оценка в 1.6), история - бары брокера из всех тиков.")
    add("")
    add("5. ВЫВОД (простым языком)")
    L.extend(verdict_lines(R))
    add("")
    return "\n".join(L) + "\n"


def verdict_lines(R: dict) -> list:
    """The answer in plain words, assembled from the numbers above (nothing here is typed by hand except the wording)."""
    pairs = R["pairs"]
    n = len(pairs)
    pl = R["pool"]["pips"]
    tl = pl["tilt"]
    cells = R["cells"]["pips"]
    nl = pl["null"]
    cells_n = n * 6
    flagged = ["%s %s (%.0f%%)" % (sym, STAT_SHORT[st], 100 * cells[sym]["p"][i]) for sym in pairs for i, st in enumerate(STATS) if cells[sym]["flag"][i] != 0]
    below = [sym for sym in pairs if cells[sym]["p"][0] < 0.5]
    prng = ", ".join("%s %.0f" % (sym, 100 * cells[sym]["p"][0]) for sym in pairs)
    L = []
    quiet = tl["D_live"] < 0.5
    same = pl["p_K"] >= 0.05 and tl["p_two"] >= 0.05
    L.append("РЫНОК: по рынку живой период %s равных по длине окон истории пары. Вне полосы 5-95%% всего %d из %d ячеек (пара x статистика); случайное окно истории даёт их в среднем %.0f (место живого p = %.2f)." % (
        "НЕ ОТЛИЧИМ от" if same else "ОТЛИЧАЕТСЯ от", pl["K_live"], cells_n, float(np.median(nl["K"])), pl["p_K"]))
    if flagged:
        L.append("   Выходы за полосу: %s." % "; ".join(flagged))
    L.append("   Наклон: размах дня ниже медианы окон у %d пар из %d (процентили: %s); общий наклон волатильности D = %.2f при типичных 0.50 (%s; p = %.2f, с учётом того, что пары ходят вместе)." % (
        len(below), n, prng, tl["D_live"], "спокойнее обычного" if quiet else "живее обычного", tl["p_two"]))
    L.append("   Итог по рынку: %s." % (
        ("отличия от истории по рынку нет; есть слабый уклон в сторону %s, он %s" % ("тихого рынка" if quiet else "живого рынка", "незначим" if tl["p_two"] >= 0.05 else "значим"))
        if same else "живой период заметно отличается от истории, см. выходы за полосу и наклон"))
    eur = [b for b in R["bots"] if b["pair"] == "EURCAD" and b["ref"]]
    if eur:
        L.append("БОТЫ: EURCAD (обычная работа, %s): " % " и ".join("%s %.1f сут" % (b["broker"], b["days"]) for b in eur) + "; ".join(
            "%s - позиций в сутки %.1f (процентиль %.0f при медиане окон %.1f), доля циклов с тремя и более позициями %.2f (процентиль %.0f при медиане %.2f), закрыто вручную %d позиций" % (
                b["broker"], b["opens_per_day"], 100 * b["ref"]["p_opens"], float(np.nanmedian(b["ref"]["opens"])), b["deep_hi"], 100 * b["ref"]["p_deep_hi"],
                float(np.nanmedian(b["ref"]["deep"])), b["injected"]) for b in eur) + ".")
    lands = sorted({b["pair"] for b in R["bots"] if b["landing"]})
    if lands:
        L.append("   На посадке (T-474) с 27.09 стоят %s: их молчание намеренное, это не остановка и не рынок." % ", ".join(lands))
    L.append("   Но эталон поведения - прогон карточки по расписанию надзирателя (ADX-ворота и пересчёт шага, тейка и лота), живой бот статичен: сравнение читается как 'живое против расписания'. Выводов о режиме по поведению не делаю, пока не посчитан статичный двойник (%s)." % STATIC_RERUN_TASK)
    return L


def jsonable(o):
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(x) for x in o]
    if isinstance(o, np.ndarray):
        return [jsonable(x) for x in o.tolist()]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (dt.datetime, dt.date)):
        return o.isoformat()
    if isinstance(o, (str, int, bool)) or o is None:
        return o
    return str(o)


def machine_summary(R: dict) -> dict:
    """The numbers of the report that a later task reads (no arrays of windows)."""
    out = {"stamp": R["stamp"], "pairs": R["pairs"], "stats": list(STATS), "pips_pct": {}, "bp_pct": {}, "pool": {}, "judge": judge(R), "bots": []}
    for sym in R["pairs"]:
        out["pips_pct"][sym] = R["cells"]["pips"][sym]["p"]
        out["bp_pct"][sym] = R["cells"]["bp"][sym]["p"]
    for u in UNITS:
        pl = R["pool"][u]
        out["pool"][u] = {"K_live": pl["K_live"], "X_live": pl["X_live"], "p_K": pl["p_K"], "p_X": pl["p_X"], "per_stat_live": pl["per_stat_live"],
                          "tilt_D_live": pl["tilt"]["D_live"], "tilt_p_two": pl["tilt"]["p_two"], "tilt_p_quiet": pl["tilt"]["p_quiet"],
                          "p_stat": pl["p_stat"], "null_K_median": float(np.median(pl["null"]["K"])), "n_null": len(pl["null"]["ends"])}
    for b in R["bots"]:
        out["bots"].append({k: v for k, v in b.items() if k != "ref"} | ({"ref": {k: v for k, v in b["ref"].items() if not isinstance(v, np.ndarray)}} if b["ref"] else {}))
    return jsonable(out)


def write_outputs(R: dict, txt: str = OUT_TXT, js: str = OUT_JSON) -> None:
    with io.open(txt, "w", encoding="utf-8", newline="\n") as f:
        f.write(render(R))
    with io.open(js, "w", encoding="utf-8", newline="\n") as f:
        json.dump(machine_summary(R), f, ensure_ascii=False, indent=1)
        f.write("\n")


# ----------------------------------------------------------------------------------------------------------------
# self-test
# ----------------------------------------------------------------------------------------------------------------

def _synthetic_history(n_days: int = 420, vol: float = 0.0002, seed: int = SEED) -> Bars:
    """Hourly bars Monday-Friday only (no weekend bars), a random walk; epoch day 144 is a Monday ((day + 3) % 7 == 0)."""
    rng = np.random.RandomState(seed)
    hs = [d * 24 + k for d in range(144, 144 + n_days) if (d + 3) % 7 < 5 for k in range(24)]
    h = np.array(hs, dtype=np.int64)
    r = rng.normal(0.0, vol, len(h))
    c = 1.0 + np.cumsum(r)
    o = np.concatenate(([1.0], c[:-1]))
    hi = np.maximum(o, c) + np.abs(rng.normal(0.0, vol * 0.5, len(h)))
    lo = np.minimum(o, c) - np.abs(rng.normal(0.0, vol * 0.5, len(h)))
    return Bars(h, o, hi, lo, c)


def _scaled(b: Bars, k: float) -> Bars:
    o0 = float(b.o[0])
    f = lambda x: o0 + k * (x - o0)
    return Bars(b.h.copy(), f(b.o), f(b.hi), f(b.lo), f(b.c))


def self_test() -> int:
    import tempfile
    n_checks = 0

    def check(cond, msg):
        nonlocal n_checks
        n_checks += 1
        assert cond, msg

    # --- time ------------------------------------------------------------------------------------------------------
    check(server_offset_hours(dt.datetime(2026, 10, 5, 12)) == 3, "summer is UTC+3")
    check(server_offset_hours(dt.datetime(2026, 12, 1, 12)) == 2, "winter is UTC+2")
    check(server_offset_hours(dt.datetime(2026, 3, 29, 0, 59)) == 2 and server_offset_hours(dt.datetime(2026, 3, 29, 1, 0)) == 3, "DST starts 01:00 UTC on the last Sunday of March")
    check(server_offset_hours(dt.datetime(2026, 10, 25, 0, 59)) == 3 and server_offset_hours(dt.datetime(2026, 10, 25, 1, 0)) == 2, "DST ends 01:00 UTC on the last Sunday of October")
    naive = dt.datetime(2026, 9, 27, 15, 30)
    base_h = (naive - dt.datetime(1970, 1, 1)).total_seconds() / 3600.0
    check(abs(local_to_server_hours(naive) - base_h) < 1e-9, "Moscow clock equals the server clock in summer")
    check(abs(local_to_server_hours(dt.datetime(2026, 12, 1, 12)) - ((dt.datetime(2026, 12, 1, 12) - dt.datetime(1970, 1, 1)).total_seconds() / 3600.0 - 1)) < 1e-9, "one hour apart in winter")

    # --- bars from ticks ---------------------------------------------------------------------------------------------
    msc = np.array([0, 10, 20, 30, 3_600_005, 3_600_009, 3 * 3_600_001], dtype=np.int64)
    bid = np.array([1.0, 1.2, 0.9, 1.1, 1.1, 1.05, 2.0])
    b = bars_from_ticks(msc, bid)
    check(list(b.h) == [0, 1, 3] and list(b.o) == [1.0, 1.1, 2.0] and list(b.hi) == [1.2, 1.1, 2.0] and list(b.lo) == [0.9, 1.05, 2.0] and list(b.c) == [1.1, 1.05, 2.0], (b.h, b.o, b.hi, b.lo, b.c))
    check(len(bars_from_ticks(np.zeros(0, dtype=np.int64), np.zeros(0))) == 0, "empty ticks")
    with tempfile.TemporaryDirectory() as td:
        rec = np.zeros(6, dtype=TICK)
        rec["msc"] = [50, 20, 0, 40, 30, 0]
        rec["bid"] = [1.5, 1.2, 0.0, 1.4, 1.3, 1.1]
        rec["ask"] = [1.6, 1.3, 0.0, 1.5, 1.4, 1.2]                   # row 3 is all zero, row 6 has prices and no time: both are seams
        p = os.path.join(td, "ticks.bin")
        rec.tofile(p)
        with open(p, "ab") as f:
            f.write(b"\x00" * 7)                                       # a torn tail is not a record
        m2, b2, nbad = read_tape(p)
        check(nbad == 2 and list(m2) == [20, 30, 40, 50] and list(b2) == [1.2, 1.3, 1.4, 1.5], (m2, b2, nbad))

    # --- the six statistics ------------------------------------------------------------------------------------------
    def two_days(scale=1.0):
        h = np.array(list(range(2400, 2412)) + list(range(2424, 2436)), dtype=np.int64)
        o = np.full(24, 1.0 * scale)
        hi, lo, c = o.copy(), o.copy(), o.copy()
        hi[3] = 1.0010 * scale
        hi[15] = 1.0030 * scale
        return Bars(h, o, hi, lo, c)
    st = window_stats(two_days(), 0.0001, 0.0015, 0.0015)
    check(abs(st[0, 0] - 20.0) < 1e-6 and abs(st[0, 1] - 14.142135) < 1e-4, st[0])             # mean 20 pips, sd of 10 and 30 = 14.14
    check(st[0, 2] == 0.0 and st[0, 3] == 0.0 and abs(st[0, 4] - 30.0) < 1e-6, st[0])          # no consecutive-hour change, no drift, excursion 30 pips
    check(abs(st[0, 5] - 0.5) < 1e-12, st[0, 5])                                              # one of two days below the threshold
    s2 = window_stats(two_days(2.0), 0.0001, 0.0030, 0.0015)
    check(abs(s2[0, 0] - 40.0) < 1e-6, "pips double with the price")
    check(np.allclose(s2[1, :5], st[1, :5]), "basis points do not depend on the price level")
    check(np.isnan(window_stats(Bars(np.arange(2), np.ones(2), np.ones(2), np.ones(2), np.ones(2)), 0.0001, 1, 1)).all(), "two bars are no window")
    d_, o_ = day_ranges(Bars(np.array(list(range(0, 12)) + list(range(24, 35)), dtype=np.int64), np.ones(23), np.ones(23), np.ones(23), np.ones(23)), MIN_DAY_BARS)
    check(len(d_) == 1, "a day of 11 bars is dropped, a day of 12 stays")
    walk = Bars(np.arange(5, dtype=np.int64), np.array([1, 1.0001, 1.0003, 1.0002, 1.0006]), np.array([1.0002, 1.0004, 1.0003, 1.0007, 1.0007]),
                np.array([0.9999, 1.0001, 1.0001, 1.0001, 1.0005]), np.array([1.0001, 1.0003, 1.0002, 1.0006, 1.0006]))
    sw = window_stats(walk, 0.0001, 1, 1)
    check(abs(sw[0, 3] - 6.0) < 1e-6 and abs(sw[0, 4] - 7.0) < 1e-6, sw[0])                    # drift +6 pips, excursion = high 1.0007 - open 1.0
    check(abs(sw[0, 2] - float(np.std([2, -1, 4, 0], ddof=1))) < 1e-6, sw[0, 2])               # changes of the closes in pips: +2 +(-1) +4 +0
    hole = Bars(np.array([0, 1, 2, 10, 11], dtype=np.int64), np.ones(5), np.ones(5), np.ones(5), np.array([1.0, 1.0001, 1.0002, 1.01, 1.0101]))
    sh = window_stats(hole, 0.0001, 1, 1)
    check(abs(sh[0, 2]) < 1e-9, sh[0, 2])                                                       # the jump across the hole is no hourly move: three steps of 1 pip, sd 0
    ex = Bars(np.array(list(range(2400, 2412)) + list(range(2424, 2436)), dtype=np.int64), np.full(24, 1.0),
              np.concatenate((np.full(3, 1.0), [1.5], np.full(8, 1.0), np.full(3, 1.0), [2.5], np.full(8, 1.0))), np.full(24, 1.0), np.full(24, 1.0))
    check(window_stats(ex, 1.0, 0.5, 0.5)[0, 5] == 0.0, window_stats(ex, 1.0, 0.5, 0.5)[0, 5])  # ranges 0.5 and 1.5 against the threshold 0.5: a day AT the threshold is not quiet
    day3 = Bars(np.arange(72, dtype=np.int64), np.full(72, 2.0), np.full(72, 2.002), np.full(72, 2.0), np.full(72, 2.0))
    qa, qb = quiet_thresholds(day3)
    check(abs(qa - 0.001) < 1e-12 and abs(qb - 0.0005) < 1e-12, (qa, qb))                       # half of the median daily range 0.002; relative to the day's open 2.0

    # --- percentile and band -----------------------------------------------------------------------------------------
    ref = np.array([1.0, 2.0, 2.0, 3.0])
    check(pct_rank(2.0, ref) == 0.5 and pct_rank(0.0, ref) == 0.0 and pct_rank(4.0, ref) == 1.0, "mid-rank percentile")
    check(pct_rank(2.0, np.array([np.nan, 1.0, 2.0, 2.0, 3.0])) == 0.5, "NaN windows are ignored")
    check(np.isnan(pct_rank(1.0, np.array([np.nan]))) and np.isnan(pct_rank(np.nan, ref)), "nothing to compare")
    check(flag_of(0.04) == -1 and flag_of(0.96) == 1 and flag_of(0.5) == 0 and flag_of(0.05) == 0 and flag_of(0.95) == 0 and flag_of(float("nan")) == 0, "band edges")
    lo, hi = band_of(np.arange(101.0))
    check(abs(lo - 5.0) < 1e-9 and abs(hi - 95.0) < 1e-9, (lo, hi))

    # --- windows: the weekend is held equal by the bar COUNT -----------------------------------------------------------
    hist = _synthetic_history()
    span, hod, nb = 188, 0, 140                                           # a Monday window: Mon-Fri 120 bars + the next Monday 00:00-19:00
    starts, i0, i1, n_cand = window_starts(hist, span, hod, nb)
    cand = [a for a in range(int(hist.h[0]), int(hist.h[-1]) + 2 - span) if a % 24 == 0]
    want = [a for a in cand if (a // 24 + 3) % 7 < 5]
    check(list(starts) == want and n_cand == len(cand), (len(starts), len(want), n_cand, len(cand)))
    check(all(int(i1[k] - i0[k]) == 140 for k in range(len(starts))), "every kept window carries the live bar count")
    weekend_starts, _, _, _ = window_starts(hist, span, hod, 120)                                       # 120 bars = the windows that START on Saturday or Sunday
    check(list(weekend_starts) == [a for a in cand if (a // 24 + 3) % 7 >= 5], "weekend-start windows carry 120 bars")
    check(len(window_starts(hist, span, hod, nb, tol=0.30)[0]) > len(starts), "a loose tolerance lets the weekend-start windows in")
    s2h, _, _, _ = window_starts(hist, span, 2, nb, tol=0.30)
    check(len(s2h) > 0 and all(int(a) % 24 == 2 for a in s2h), "windows start at the requested hour of the day")
    qp, qr = quiet_thresholds(hist)
    st_all = enumerate_windows(hist, span, hod, nb, 0.0001, qp, qr)[1]
    check(st_all.shape == (len(starts), 2, 6) and np.isfinite(st_all[:, 0, :]).all(), st_all.shape)
    h100 = Bars(hist.h, hist.o * 100.0, hist.hi * 100.0, hist.lo * 100.0, hist.c * 100.0)
    qp1, qr1 = quiet_thresholds(h100)
    check(qp1 > 10 * qr1, (qp1, qr1))                                                           # at a price level of 100 the two thresholds differ by two orders
    en = enumerate_windows(h100, span, hod, nb, 0.0001, qp1, qr1)
    dd = np.array([window_stats(h100.cut(int(a), int(a) + span), 0.0001, qp1, qr1) for a in en[0]])
    check(len(en[0]) == len(starts) and np.allclose(en[1], dd, equal_nan=True) and bool((en[1][:, 0, 5] > 0).any()), "enumerate_windows is window_stats of each window")
    idx = non_overlapping(np.arange(0, 24 * 20, 24, dtype=np.int64), 72)
    check(list(idx) == [0, 3, 6, 9, 12, 15, 18], list(idx))

    # --- a live period against the windows: the position and the flag ---------------------------------------------------
    order = np.argsort(st_all[:, 0, 0])
    mid = int(order[len(order) // 2])
    sub = hist.cut(int(starts[mid]), int(starts[mid]) + span)
    lv_mid = window_stats(sub, 0.0001, qp, qr)
    wins = {"X": {"stats": st_all}}
    c_mid = live_cells({"X": lv_mid}, wins, 0)["X"]
    check(0.35 < c_mid["p"][0] < 0.65 and c_mid["flag"][0] == 0, c_mid["p"])                         # a typical window is typical
    c_loud = live_cells({"X": window_stats(_scaled(sub, 3.0), 0.0001, qp, qr)}, wins, 0)["X"]
    c_calm = live_cells({"X": window_stats(_scaled(sub, 0.2), 0.0001, qp, qr)}, wins, 0)["X"]
    check(c_loud["flag"][0] == 1 and c_loud["flag"][4] == 1 and c_calm["flag"][0] == -1 and c_calm["flag"][4] == -1, (c_loud["flag"], c_calm["flag"]))
    check(c_calm["lo"][0] < c_calm["hi"][0], "band is ordered")
    a_ = np.arange(1.0, 101.0)[:, None] * np.ones((1, 6))
    fake = {"X": {"stats": np.stack([a_, -a_], axis=1)}}                                         # unit 0 ascending, unit 1 mirrored
    v_ = np.array([[10.5] * 6, [-10.5] * 6])
    f0, f1 = live_cells({"X": v_}, fake, 0)["X"], live_cells({"X": v_}, fake, 1)["X"]
    check(abs(f0["p"][0] - 0.10) < 1e-12 and abs(f1["p"][0] - 0.90) < 1e-12, (f0["p"][0], f1["p"][0]))
    check(abs(f0["lo"][0] - 5.95) < 1e-9 and abs(f1["lo"][0] + 95.05) < 1e-9 and abs(f1["hi"][0] + 5.95) < 1e-9, (f0["lo"][0], f1["lo"][0], f1["hi"][0]))

    # --- the null of the pool --------------------------------------------------------------------------------------------
    rng = np.random.RandomState(SEED)
    n = 300
    st_ = np.arange(0, n * 24, 24, dtype=np.int64)
    win = {s: {"starts": st_, "stats": rng.normal(size=(n, 2, 6)), "span_h": 188} for s in ("A", "B", "C")}
    pl = placebo(win, 0)
    check(len(pl["ends"]) == n and pl["P"].shape == (n, 3, 6) and pl["K"].shape == (n,), pl["P"].shape)
    check(1.2 < float(np.mean(pl["K"])) < 2.6, float(np.mean(pl["K"])))                             # ~10% of 18 independent cells
    check(abs(null_p(18, pl["K"]) - 1.0 / (1 + n)) < 1e-12 and null_p(0, pl["K"]) == 1.0, "null_p ends")
    win2 = {s: {"starts": st_, "stats": win["A"]["stats"], "span_h": 188} for s in ("A", "B", "C")}      # identical pairs: cells come in threes
    pl2 = placebo(win2, 0)
    check(bool(np.all(pl2["K"] % 3 == 0)), "perfectly dependent pairs move together")
    # the reference windows of a pseudo-live period must not overlap it: span 192 h = 8 days, rows at distance 7 overlap, rows at 8 are references
    n3 = 40
    st3 = np.arange(0, n3 * 24, 24, dtype=np.int64)
    s3 = rng.normal(size=(n3, 2, 6))
    s3[:, 0, 0] = -1.0
    s3[13:28, 0, 0] = 100.0                                                                              # rows 13..27: distance <= 7 days from row 20
    s3[12, 0, 0] = 100.0
    s3[28, 0, 0] = 100.0                                                                                 # rows 12 and 28: distance exactly 8 days - these ARE references
    s3[20, 0, 0] = 0.0
    pl3 = placebo({"A": {"starts": st3, "stats": s3, "span_h": 192}}, 0)
    i20 = int(np.flatnonzero(pl3["ends"] == st3[20] + 191)[0])
    check(abs(pl3["P"][i20, 0, 0] - 23 / 25.0) < 1e-12, pl3["P"][i20, 0, 0])                           # 25 references, two of them at 100: 23 lie below 0.0
    # the band edge: 20 references, one below: the percentile is exactly 0.05 and that is INSIDE the band
    n4 = 28
    st4 = np.arange(0, n4 * 24, 24, dtype=np.int64)
    s4 = rng.normal(size=(n4, 2, 6))
    s4[:, 0, 0] = 1.0
    s4[8, 0, 0] = -1.0
    s4[0, 0, 0] = 0.5
    pl4 = placebo({"A": {"starts": st4, "stats": s4, "span_h": 192}}, 0)
    i0_ = int(np.flatnonzero(pl4["ends"] == st4[0] + 191)[0])
    check(abs(pl4["P"][i0_, 0, 0] - 0.05) < 1e-12 and pl4["per_stat"][i0_, 0] == 0, (pl4["P"][i0_, 0, 0], pl4["per_stat"][i0_, 0]))

    # --- the tilt, the recent year, a tape with a hole, the bot's own log -------------------------------------------------------
    Pn = np.full((200, 3, 6), 0.5)
    Pn[:60, :, 0] = 0.9
    Pn[60:, :, 0] = 0.1                                                                               # D of the null: 60 periods at (0.9 + 0.5) / 2 = 0.7, 140 at 0.3
    Pl = np.full((3, 6), 0.5)
    Pl[:, 0], Pl[:, 1], Pl[:, 2] = 0.0, 0.0, 0.4                                                       # columns 0 and 2 give D = 0.2; column 1 must not be read
    di = directional(Pl, Pn)
    check(abs(di["D_live"] - 0.2) < 1e-12 and di["D_null"].shape == (200,), di["D_live"])
    check(abs(di["p_two"] - 1 / 201.0) < 1e-12 and abs(di["p_quiet"] - 1 / 201.0) < 1e-12, (di["p_two"], di["p_quiet"]))   # no null period is as far from 0.5, none as quiet
    Pl2 = np.full((3, 6), 0.5)
    Pl2[:, 0] = 0.1                                                                                    # D = 0.3: as quiet as 140 of the 200 null periods
    d2 = directional(Pl2, Pn)
    check(abs(d2["D_live"] - 0.3) < 1e-12 and abs(d2["p_quiet"] - 141 / 201.0) < 1e-12 and abs(d2["p_two"] - 1.0) < 1e-12, (d2["D_live"], d2["p_quiet"], d2["p_two"]))
    check(directional(np.full((3, 6), 0.5), Pn)["p_two"] == 1.0, "a typical live period is never extreme")
    rm = recent_mask(np.array([100, 4700, 5000, 9000]), 9500, days=200)                                # 9500 - 4800 = 4700 is the first start inside
    check(list(rm) == [False, True, True, True], list(rm))
    hh = np.concatenate((np.arange(0, 10), np.arange(200, 205), np.arange(300, 306))).astype(np.int64)
    bt, cut = trim_after_last_gap(Bars(hh, hh * 1.0, hh * 1.0, hh * 1.0, hh * 1.0), 72)
    check(cut == 0 and int(bt.h[0]) == 300 and len(bt) == 6, (cut, bt.h))
    h72 = np.array([0, 1, 2, 74, 75], dtype=np.int64)                                                   # a hole of EXACTLY 72 h is not longer than 72
    b72, c72 = trim_after_last_gap(Bars(h72, h72 * 1.0, h72 * 1.0, h72 * 1.0, h72 * 1.0), 72)
    check(c72 is None and len(b72) == 5, (c72, b72.h))
    bt2, cut2 = trim_after_last_gap(Bars(hh[:10], hh[:10] * 1.0, hh[:10] * 1.0, hh[:10] * 1.0, hh[:10] * 1.0), 72)
    check(cut2 is None and len(bt2) == 10, "no hole, no cut")
    bt3, cut3 = trim_after_last_gap(Bars(hh, hh * 1.0, hh * 1.0, hh * 1.0, hh * 1.0), 120)
    check(int(bt3.h[0]) == 200 and len(bt3) == 11 and cut3 == 0, (bt3.h, cut3))                          # a 96 h hole is no hole at threshold 120, the 191 h one is
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "wal.jsonl"), "w", encoding="utf-8") as f:
            for d in ({"t": "intent", "cid": "a-1", "ts": 10.0, "op": "market_open", "magic": 5, "is_buy": True, "lot": 0.01},
                      {"t": "result", "cid": "a-1", "ts": 11.0, "status": "filled", "order": 101, "lot": 0.01},
                      {"t": "intent", "cid": "a-2", "ts": 20.0, "op": "close_position", "magic": 5, "ticket": 101, "lot": 0.01},
                      {"t": "result", "cid": "a-2", "ts": 21.0, "status": "filled", "order": 102, "lot": 0.01},
                      {"t": "intent", "cid": "a-3", "ts": 30.0, "op": "market_open", "magic": 5, "is_buy": False, "lot": 0.01},
                      {"t": "result", "cid": "a-3", "ts": 31.0, "status": "rejected", "order": 0}):
                f.write(json.dumps(d) + "\n")
            f.write("garbage\n")
        wr = wal_rows(td)
        check([(r["cid"], r["op"], r["order"], r["ticket"], r["result_ts"]) for r in sorted(wr, key=lambda r: r["cid"])] == [("a-1", "market_open", 101, None, 11.0), ("a-2", "close_position", 102, 101, 21.0)], wr)
        check(wal_rows(os.path.join(td, "none")) == [], "no wal, no rows")
    fr = [{"cid": "a-1", "op": "market_open", "result_ts": 11.0, "src": "file"}]
    mg = merge_rows(fr, [{"cid": "a-1", "op": "market_open", "result_ts": 11.5, "src": "wal"}, {"cid": "a-9", "op": "market_open", "result_ts": 5.0, "src": "wal"}])
    check([(r["cid"], r["src"]) for r in mg] == [("a-9", "wal"), ("a-1", "file")], mg)                  # the file row wins, the missing row is added, time order

    # --- baskets from fills and injections ------------------------------------------------------------------------------
    def fl(op, order, ticket, t, buy=None):
        return {"op": op, "order": order, "ticket": ticket, "result_ts": t, "is_buy": buy}
    rows = [fl("market_open", 11, None, 1000.0, True), fl("market_open", 12, None, 1010.0, True), fl("market_open", 13, None, 1020.0, True),
            fl("close_position", 21, 11, 1030.0), fl("close_position", 22, 12, 1031.0), fl("close_position", 23, 13, 1032.0),
            fl("market_open", 14, None, 1040.0, True), fl("market_open", 15, None, 1050.0, False), fl("market_open", 16, None, 1055.0, True),
            fl("close_position", 24, 99, 1060.0)]
    res = baskets_from_fills(rows, [{"ticket": 14, "is_buy": True, "reason": "manual", "after": 8}])
    bk = res["baskets"]
    check(res["opens"] == 6 and res["closes"] == 3 and res["injected"] == 1 and res["orphans"] == 1 and res["open_now"] == 2, res)
    check([(x["side"], x["depth"], x["t_close"], x["manual"]) for x in bk] == [("L", 3, 1032.0, False), ("L", 1, 1050.0, True), ("S", 1, None, False), ("L", 1, None, False)], bk)
    check(flat_stretches(res["events"], 2000.0) == [(1032.0, 1040.0)], flat_stretches(res["events"], 2000.0))
    check(flat_stretches([(1, 1), (5, -1)], 20.0) == [(5, 20.0)], "a flat bot at the end gives a censored stretch")
    res0 = baskets_from_fills(rows)
    check(res0["injected"] == 0 and res0["open_now"] == 3, "without the injection the manual closure is missing and a position hangs")
    rows2 = [fl("market_open", 31, None, 10.0, True), fl("market_open", 32, None, 11.0, True), fl("market_open", 33, None, 12.0, True),
             fl("close_position", 41, 31, 13.0), fl("close_position", 42, 32, 14.0), fl("market_open", 34, None, 15.0, True),
             fl("close_position", 43, 33, 16.0), fl("close_position", 44, 34, 17.0)]
    b2 = baskets_from_fills(rows2)["baskets"]
    check(len(b2) == 1 and b2[0]["depth"] == 3 and b2[0]["n_opens"] == 4 and b2[0]["t_close"] == 17.0, b2)       # depth is the maximum, not the last count
    with tempfile.TemporaryDirectory() as td:
        with open(os.path.join(td, "journal.jsonl"), "w", encoding="utf-8") as f:
            for ln in ('{"method": "market_open", "args": {}}', '{"method": "close_position", "args": {}}',
                       '{"method": "inject_position_closed", "args": {"is_buy": true, "ticket": 7, "reason": "manual"}}',
                       'not json', '{"method": "market_open", "args": {}}', '{"method": "inject_position_closed", "args": {"is_buy": false, "ticket": 9, "reason": "manual"}}'):
                f.write(ln + "\n")
        inj = journal_injections(td)
        check([(x["ticket"], x["after"]) for x in inj] == [(7, 2), (9, 3)], inj)
        with open(os.path.join(td, "alerts.log"), "w", encoding="utf-8") as f:
            f.write("2026-10-05 20:00:00 [INFO] heartbeat: ticks=1 cursor=1 long=3o/0p/1c short=2o/0p/4c realized=1.0 balance=1.0\n")
            f.write("2026-10-05 20:05:00 [INFO] heartbeat: ticks=2 cursor=2 long=5o/0p/1c short=1o/0p/4c realized=1.0 balance=1.0\n")
        check(heartbeat_open(td) == (5, 1), heartbeat_open(td))
        check(heartbeat_open(os.path.join(td, "nowhere")) is None, "no log, no answer")
    # --- cycles of a run: flats, windows, card layouts ---------------------------------------------------------------------------
    cy = {"open_h": np.array([0.0, 5.0, 30.0, 100.0]), "close_h": np.array([10.0, 20.0, 40.0, 110.0]), "levels": np.array([1.0, 3.0, 5.0, 2.0]),
          "closed": np.array([True, True, True, True])}
    gaps = history_flats(cy)
    check(gaps.tolist() == [[20.0, 30.0], [40.0, 100.0]], gaps)
    check(abs(longest_flat_days(gaps, 0.0, 200.0) - 60 / 24.0) < 1e-12 and abs(longest_flat_days(gaps, 50.0, 90.0) - 40 / 24.0) < 1e-12 and longest_flat_days(gaps, 0.0, 15.0) == 0.0, "flat clipped to the window")
    check(longest_flat_days(np.zeros((0, 2)), 0.0, 10.0) == 0.0, "no flats")
    cy_t = {"open_h": np.array([0.0, 10.0, 25.0]), "close_h": np.array([10.0, 20.0, 30.0]), "levels": np.ones(3), "closed": np.array([True, True, True])}
    check(history_flats(cy_t).tolist() == [[20.0, 25.0]], history_flats(cy_t))                   # a cycle that opens on the closing tick of the previous one leaves no flat
    opd, deep, ncy = bot_window_stats({"open_h": np.array([10.0, 20.0, 30.0, 200.0]), "levels": np.array([1.0, 3.0, 5.0, 2.0])}, 0, 48)
    check(abs(opd - 4.5) < 1e-12 and abs(deep - 2 / 3.0) < 1e-12 and ncy == 3, (opd, deep, ncy))
    check(bool(np.isnan(bot_window_stats({"open_h": np.array([200.0]), "levels": np.array([2.0])}, 0, 48)[1])), "an empty window has an undefined share")
    cyc = [{"open_time": "2022-06-01T00:05:02.166000000", "close_time": "2022-06-01T10:36:27.665000000", "levels": 2, "closed": True},
           {"open_time": "2022-06-02T00:00:00", "close_time": None, "levels": 4, "closed": False}]
    with tempfile.TemporaryDirectory() as td:
        pg = os.path.join(td, "card.json.gz")
        with gzip.open(pg, "wt", encoding="utf-8") as f:
            json.dump({"test_runs": [{"cycles": 5721, "period": ["a", "b"]}, {"cycles": cyc, "period": ["2022-06-01", "2022-06-03"]},
                                     {"cycles": cyc[:1], "period": ["x", "y"]}]}, f)
        c1 = card_cycles(pg)
        want_h = (dt.datetime(2022, 6, 1, 0, 5, 2, 166000) - dt.datetime(1970, 1, 1)).total_seconds() / 3600.0
        check(c1["n"] == 2 and abs(c1["open_h"][0] - want_h) < 1e-6 and np.isnan(c1["close_h"][1]) and list(c1["levels"]) == [2.0, 4.0], c1)
        check(history_flats(c1).shape == (0, 2), "an unclosed cycle never closes a flat")
        ps = os.path.join(td, "study.json")
        with open(ps, "w", encoding="utf-8") as f:
            json.dump({"window": ["2022-06-01", "2026-07-15"], "payload": {"cycles": cyc}}, f)
        c2 = card_cycles(ps)
        check(c2["n"] == 2 and c2["period"] == ["2022-06-01", "2026-07-15"], c2["period"])
        pn = os.path.join(td, "nocycles.json")
        with open(pn, "w", encoding="utf-8") as f:
            json.dump({"test_runs": [{"cycles": 12}]}, f)
        try:
            card_cycles(pn)
            check(False, "a card without a cycle list must refuse")
        except ValueError:
            check(True, "refused")
    # --- the rest ----------------------------------------------------------------------------------------------------------
    check(pick_primary({"alfa": {"first_h": 5}, "robo": {"first_h": 5}}) == "robo" and pick_primary({"alfa": {"first_h": 4}, "robo": {"first_h": 5}}) == "alfa", "primary tape")
    check(pip_of("USDJPY") == 0.01 and pip_of("EURCAD") == 0.0001, "pips")
    check(np.isnan(rel_change(np.array([1.0]), np.array([0.0]))[0]) and abs(rel_change(np.array([3.0]), np.array([2.0]))[0] - 0.5) < 1e-12, "rel_change")
    check(abs(rel_change(np.array([-1.5]), np.array([-2.0]))[0] - 0.25) < 1e-12, "relative to the magnitude of the base")
    check(utc_epoch_to_server_hours(0.0) == 2.0, "winter server clock")
    fake_t = {"first_t": dt.datetime(2026, 9, 7), "last_t": dt.datetime(2026, 10, 5, 20)}
    R_ = {"stamp": "05.10.2026 21:00", "pairs": ["A", "B"], "tapes": {"A": {"robo": 1, "alfa": 2}, "B": {"robo": 3}},
          "windows": {"A": {"starts": np.arange(5), "span_h": 188}, "B": {"starts": np.arange(7), "span_h": 692}},
          "meta": {"A": {"tape": fake_t}, "B": {"tape": fake_t}}, "bots": [1, 2, 3]}
    hl = header_lines(R_)
    check(any(ln.startswith("ПРОИСХОЖДЕНИЕ:") for ln in hl[:8]), hl)                                 # inside provenance.HEAD_LINES
    pl_ = [ln for ln in hl if ln.startswith("ПРОИСХОЖДЕНИЕ:")][0]
    check("пар 2" in pl_ and "лент ботов 3" in pl_ and "окон истории 12" in pl_ and "ботов 3" in pl_ and "07.09..05.10.2026" in pl_ and "7.8-28.8 суток" in pl_, pl_)
    check(jsonable({"a": np.array([1.0, float("nan")]), "b": np.int64(3), "c": (1, 2)}) == {"a": [1.0, None], "b": 3, "c": [1, 2]}, "json helper")
    # harmonize_ends: tapes of different last hours are cut to the earliest end, an ordinary moment cuts nothing
    def _tape(path, first, end):
        h = np.arange(first, end, dtype=np.int64)
        return {"path": path, "first_h": first, "end_h": end, "nbars": len(h), "bars": Bars(h, h * 1.0, h * 1.0 + 1, h * 1.0 - 1, h * 1.0)}
    ta, tb, tc = _tape("/x/bot_a/ticks.bin", 10, 100), _tape("/x/bot_b/ticks.bin", 10, 99), _tape("/x/bot_c/ticks.bin", 12, 100)
    cuts = harmonize_ends({"P1": {"alfa": ta, "robo": tc}, "P2": {"robo": tb}})
    check(cuts == {"/x/bot_a/ticks.bin": 1, "/x/bot_c/ticks.bin": 1}, "harmonize_ends: the two tapes that ran one hour longer are named: %r" % cuts)
    check(ta["end_h"] == 99 and tc["end_h"] == 99 and tb["end_h"] == 99 and ta["nbars"] == 89 and int(ta["bars"].h[-1]) == 98 and tc["nbars"] == 87, "harmonize_ends: end hour, bar count and last bar follow the cut")
    check(harmonize_ends({"P1": {"alfa": ta, "robo": tc}, "P2": {"robo": tb}}) == {} and harmonize_ends({}) == {}, "harmonize_ends: equal ends cut nothing, no tapes is fine")
    tdd = _tape("/x/bot_d/ticks.bin", 10, 102)
    cuts2 = harmonize_ends({"P1": {"alfa": tdd, "robo": _tape("/x/bot_e/ticks.bin", 10, 99)}})
    check(cuts2 == {"/x/bot_d/ticks.bin": 3} and tdd["end_h"] == 99, "harmonize_ends: the number of hours cut is the difference, not a flag: %r" % cuts2)
    # windows_inside: only windows that lie within the reference's own span
    cyw = {"open_h": np.array([100.0, 150.0, 400.0, 1000.0])}
    inside = windows_inside(np.array([50, 100, 101, 500, 900, 901, 2000], dtype=np.int64), 100, cyw)
    check(list(inside) == [100, 101, 500, 900], "windows_inside: from the first opening to the last, a window that would run past the last opening is out: %r" % list(inside))
    check(len(windows_inside(np.array([], dtype=np.int64), 100, cyw)) == 0, "windows_inside: no windows, no windows")
    cyw_nan = {"open_h": np.array([100.0, float("nan"), 400.0, 1000.0])}
    check(list(windows_inside(np.array([50, 100, 101, 500, 900, 901, 2000], dtype=np.int64), 100, cyw_nan)) == [100, 101, 500, 900], "windows_inside: a cycle without an opening hour does not blank the span")
    rw = require_windows(np.array([5, 9], dtype=np.int64), 100, {"n": 7})
    check(list(rw) == [5, 9] and list(require_windows(np.array([7], dtype=np.int64), 100, {"n": 7})) == [7], "require_windows: windows pass through unchanged, one window is a reading")
    try:
        require_windows(np.array([], dtype=np.int64), 120, {"n": 7})
        msg_rw = None
    except ValueError as e_rw:
        msg_rw = str(e_rw)
    check(msg_rw == "no history window of 5.0 days inside the reference (7 cycles)", "require_windows: no window is a ValueError that says how long and how many cycles: %r" % msg_rw)
    with io.open(os.path.abspath(__file__), encoding="utf-8") as f:
        src = f.read()
    bad = [hex(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1) if chr(c) in src]          # math look-alikes next to numbers (CLAUDE.md)
    check(not bad, "non-ASCII math glyphs in the source: %r" % bad)
    print("t555_live_regime self-test: OK (%d checks)" % n_checks)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true", help="compute and write docs/reports/T555_live_regime.{txt,json}")
    ap.add_argument("--no-write", action="store_true", help="with --run: print the report, write nothing")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.run:
        ap.print_help()
        return 2
    R = compute()
    if a.no_write:
        print(render(R))
    else:
        write_outputs(R)
        print("written: %s, %s" % (os.path.relpath(OUT_TXT, ROOT), os.path.relpath(OUT_JSON, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
