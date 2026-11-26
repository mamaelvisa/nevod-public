#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-577 / STAGE 1: THE SIEVE ON BARS - does a SECOND CLASS of strategy earn on its own (09.10.2026). ZERO engine runs: daily closes only.

WHY. The grid earns on reversion and pays in trends; the project has searched its settings for a month without lifting the ratio (T-530, T-531: no window of 168 reached 0.8), and the 1.56 of our era is
the weather of the era (T-576). A several-fold return can only come from a source that earns for ANOTHER reason. This is the cheap first look at three families of trend rules, 9 fixed variants, on
every market whose daily history we hold, judged by the same instruments as the grid (rolling clean-start windows, a floor of the piggy-bank kind, the worst months of the grid). The definitions below are
the ones REGISTERED in docs/tasks.yaml T-577 (note_1009b, 09.10 13:05) before the first count; nothing here is tuned.

THE DEFINITIONS (all lookbacks in trading days of the market's own series):
  data      the daily close = the last close of a day with at least 12 hourly bars (FX, gold); the daily bar of the terminal (silver, Brent, bitcoin, DAX, S&P 500). A market is ACTIVE on its day i
            when it has at least 250 earlier closes (the same for every variant).
  signals   at the close of day i, held over day i+1: TSMOM(L) = sign of log(C_i / C_{i-L}), L = 20, 60, 120, 250; DONCHIAN(N): long above the highest close of the N earlier days, short below the
            lowest, else the old position (flat at the start), N = 20, 55, 100; CSM(W): at the last close of a month the active markets are ranked by log(C_i / C_{i-W}), long the best 3, short the
            worst 3 (no position with fewer than 6 active), held to the next month end, W = 60, 250.
  weight    sign x (0.10 / sigma_60) / nominal, nominal = 10 (CSM: 6), |weight| <= 0.5; sigma_60 = annual volatility of the last 60 daily returns; the unit of the account is K = 1.
  costs     half the spread on every change of weight (FX: the median spread of the Robo tape, docs/reports/T215_tape_spreads.json; the other markets ASSUMED, see ASSUMED_FULL_SPREAD_BP); the cost
            book multipliers 1, 2, 3 are all counted. Swap: FX by the policy rates of the years (docs/data/cb_policy_rates.csv, the way of T-537) minus the Robo markup of today's specification; the
            other markets by today's specification (percent a year; ticks for metals).
  windows   the 22 calendar windows of T-531 (docs/reports/T531_rolling_floor.txt) and our window 2022-06-01..2026-07-15; clean start (the cumulative P&L of the window from zero); a window is USABLE
            when the sleeve held a position on at least 80% of its days.
  measure   daily P&L in K after costs and swap; income a year = P&L of the window / years; FLOOR = the largest fall of the cumulative P&L from its running maximum (piggy bank: the profit leaves, the
            loss stays on the account); ratio = income a year / floor.
  worst     the 14 worst months of the grid (T-535) and the four events: the mean monthly P&L of the sleeve in them.
  verdict   a VARIANT passes stage 1 when its ratio is positive in at least 60% of its usable windows AND its mean P&L in the worst months is positive. A FAMILY passes when the MEDIAN over its variants
            of the share of positive windows is at least 0.60 AND the median of the worst-month means is positive. The best variant is never picked or named. 'Yes' here is only the ticket to stage 2.

    python -X utf8 scripts/t577_sieve.py --report [--no-write]        # print; docs/reports/T577_stage1.txt unless --no-write
    python -X utf8 scripts/t577_sieve.py --self-test
"""
# table:ok - the rows are the standalone statistics of a sleeve (there is no baseline arm to pair with); the number of signal changes a year stands in every row, income and floor are printed apart
# rank:ok - the cross-sectional momentum rule ranks MARKETS by their own past return; nothing in this file ranks results or picks a variant
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import math
import os
import re
import statistics
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T577_stage1.txt")
SRC = {"spreads": os.path.join(ROOT, "docs", "reports", "T215_tape_spreads.json"), "census": os.path.join(ROOT, "docs", "reports", "T578_robo_symbols.json"),
       "rates": os.path.join(ROOT, "docs", "data", "cb_policy_rates.csv"), "windows": os.path.join(ROOT, "docs", "reports", "T531_rolling_floor.txt"),
       "bars": r"<DATA>\robo_bars"}
DUKA = r"<DATA>\tick_cache_duka_hist"
ROBO = r"<DATA>\tick_cache"

TARGET_VOL = 0.10
VOL_DAYS = 60
ACTIVE_MIN = 250
NOMINAL = 10.0
NOMINAL_CSM = 6.0
CAP_W = 0.5
MIN_DAY_BARS = 12
TSMOM_L = (20, 60, 120, 250)
DONCHIAN_N = (20, 55, 100)
CSM_W = (60, 250)
CSM_K = 3
CSM_MIN_ACTIVE = 6
CSM_STALE_DAYS = 7
VARIANTS = tuple([("TSMOM", L) for L in TSMOM_L] + [("DONCHIAN", N) for N in DONCHIAN_N] + [("CSM", W) for W in CSM_W])
FAMILIES = ("TSMOM", "DONCHIAN", "CSM")
COST_MULTS = (1.0, 2.0, 3.0)
PASS_SHARE = 0.60
USABLE_SHARE = 0.80
THIN_MARKETS = 6                    # a WEEKDAY with fewer markets held than this is 'thin' (weekends are left out: only bitcoin trades on them); information, not a rule
YEAR_D = 365.25
WORST_MONTHS = ((2010, 12), (2011, 6), (2011, 7), (2015, 5), (2015, 6), (2015, 7), (2016, 6), (2016, 10), (2018, 8), (2019, 5), (2019, 6), (2019, 7), (2020, 5), (2022, 3))
EVENT_MONTHS = ((2008, 10), (2011, 8), (2015, 1), (2020, 3))
OURS_WINDOW = ("2022-06-01", "2026-07-15")
MID_WINDOW = ("2015-01-20", "2022-05-01")
CLASS_PERIOD = ("2018-01-20", "2026-07-15")
SPEC_DATE = "2026-07-15"            # the date of today's swap specification (T-537: fetched 2026-07)
MAX_GAP_DAYS = 10                    # a hole longer than this (calendar days) cuts a series in two: a market is active again only after 250 closes of the new piece
FX_OLD = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDJPY")
LEGS9 = ("USDJPY", "NZDCHF", "GBPCAD", "EURCAD", "USDCAD", "NZDUSD", "GBPCHF", "AUDCAD", "GBPNZD")
FX28 = ("AUDCAD", "AUDCHF", "AUDJPY", "AUDNZD", "AUDUSD", "CADCHF", "CADJPY", "CHFJPY", "EURAUD", "EURCAD", "EURCHF", "EURGBP", "EURJPY", "EURNZD", "EURUSD", "GBPAUD", "GBPCAD", "GBPCHF", "GBPJPY",
        "GBPNZD", "GBPUSD", "NZDCAD", "NZDCHF", "NZDJPY", "NZDUSD", "USDCAD", "USDCHF", "USDJPY")
D1_FILES = {"XAGUSD": "XAGUSD_D1.parquet", "BRENT": "BRENT_D1.parquet", "BTCUSD": "BTCUSD_D1.parquet", "DE40": ".DE40Cash_D1.parquet", "US500": ".US500Cash_D1.parquet"}
D1_FROM = {"BRENT": "2013-09-09", "BTCUSD": "2017-04-18"}          # the first usable day: before it the server's daily history has holes
H1_OURS = ("XAUUSD",)
CENSUS_NAME = {"DE40": ".DE40Cash", "US500": ".US500Cash"}
CLASSES = {"валюты": FX28, "металлы": ("XAGUSD", "XAUUSD"), "индексы": ("DE40", "US500"), "крипто": ("BTCUSD",), "нефть": ("BRENT",)}
# The full (both-way) spread of the markets with no measured spread, in basis points of the price: ASSUMED, not measured (the census has no quotes of unselected symbols). DEBT T-577: measure at stage 2.
ASSUMED_FULL_SPREAD_BP = {"DE40": 1.5, "US500": 1.5, "XAUUSD": 2.0, "BRENT": 6.0, "BTCUSD": 8.0, "XAGUSD": 12.0}
JPY_PIP, PIP = 0.01, 0.0001


# ---------------------------------------------------------------------------------------------------------------- small helpers
def to_day(date: str) -> int:
    """Days since 1970-01-01 of an ISO date."""
    return (dt.date.fromisoformat(date) - dt.date(1970, 1, 1)).days


def month_index(days) -> np.ndarray:
    """Months since 1970-01 of day numbers."""
    return np.asarray(days, dtype="int64").astype("datetime64[D]").astype("datetime64[M]").astype("int64")


def mi(year: int, month: int) -> int:
    return (year - 1970) * 12 + (month - 1)


def daily_closes(h, c, min_bars: int = MIN_DAY_BARS):
    """(day numbers, closes) from sorted hourly bars (h = epoch hours): days with at least min_bars bars, the last close of the day."""
    h = np.asarray(h, dtype="int64")
    c = np.asarray(c, dtype="float64")
    if len(h) == 0:
        return np.zeros(0, dtype="int64"), np.zeros(0)
    day = h // 24
    cut = np.flatnonzero(np.diff(day)) + 1
    s = np.concatenate(([0], cut))
    e = np.concatenate((cut, [len(h)]))
    keep = (e - s) >= min_bars
    return day[s][keep], c[e - 1][keep]


class Series:
    """The daily closes of one market: day numbers (ascending, unique) and closes."""

    def __init__(self, name: str, day, close):
        self.name = name
        self.day = np.asarray(day, dtype="int64")
        self.close = np.asarray(close, dtype="float64")


# ---------------------------------------------------------------------------------------------------------------- signals
def sig_tsmom(c, L: int) -> np.ndarray:
    """Sign of log(C_i / C_{i-L}); zero until L closes exist."""
    c = np.asarray(c, dtype="float64")
    s = np.zeros(len(c), dtype="int8")
    if len(c) > L:
        s[L:] = np.sign(np.log(c[L:] / c[:-L])).astype("int8")
    return s


def sig_donchian(c, N: int) -> np.ndarray:
    """Long above the highest close of the N earlier days, short below the lowest, else the old position (flat at the start)."""
    from numpy.lib.stride_tricks import sliding_window_view
    c = np.asarray(c, dtype="float64")
    n = len(c)
    s = np.zeros(n, dtype="int8")
    if n <= N:
        return s
    win = sliding_window_view(c, N)                 # win[j] = c[j:j+N]; the N closes before day i = win[i-N]
    hi, lo = win.max(axis=1), win.min(axis=1)
    pos = 0
    for i in range(N, n):
        if c[i] > hi[i - N]:
            pos = 1
        elif c[i] < lo[i - N]:
            pos = -1
        s[i] = pos
    return s


def month_end_days(days) -> np.ndarray:
    """The last day number of every calendar month in the (sorted) day numbers."""
    days = np.asarray(days, dtype="int64")
    if len(days) == 0:
        return days
    m = month_index(days)
    last = np.flatnonzero(np.diff(m))
    return np.concatenate((days[last], [days[-1]]))


def csm_tables(series: dict, W: int, k: int = CSM_K, min_active: int = CSM_MIN_ACTIVE, active_min: int = ACTIVE_MIN):
    """(month-end days, {market: int8 array of the signal after each month end}): the best k of the active markets long, the worst k short, by log(C / C_{-W}) at the month end."""
    names = sorted(series)
    G = np.unique(np.concatenate([series[n].day for n in names])) if names else np.zeros(0, dtype="int64")
    ends = month_end_days(G)
    table = {n: np.zeros(len(ends), dtype="int8") for n in names}
    for j, D in enumerate(ends):
        scores = []
        for n in names:
            s = series[n]
            idx = int(np.searchsorted(s.day, D, side="right")) - 1
            if idx < max(active_min, W) or D - int(s.day[idx]) > CSM_STALE_DAYS:
                continue
            scores.append((math.log(s.close[idx] / s.close[idx - W]), n))
        if len(scores) < min_active:
            continue
        scores.sort()                                                   # rank:ok - the rule ranks markets by their past return
        for _v, n in scores[:k]:
            table[n][j] = -1
        for _v, n in scores[-k:]:
            table[n][j] = 1
    return ends, table


def csm_signal(series: Series, ends: np.ndarray, tab: np.ndarray) -> np.ndarray:
    """The monthly table spread over one market's own days: from a month end on the position of that month end (zero before the first)."""
    j = np.searchsorted(ends, series.day, side="right") - 1
    out = np.zeros(len(series.day), dtype="int8")
    ok = j >= 0
    out[ok] = tab[j[ok]]
    return out


# ---------------------------------------------------------------------------------------------------------------- weights and one market's books
def weights(c, s, nominal: float = NOMINAL, target: float = TARGET_VOL, vol_days: int = VOL_DAYS, cap: float = CAP_W, active_min: int = ACTIVE_MIN) -> np.ndarray:
    """The weight (notional in K) after the close of each day: sign x (target / annual sigma of the last vol_days returns) / nominal, capped, zero while the market is not active."""
    import pandas as pd
    c = np.asarray(c, dtype="float64")
    n = len(c)
    w = np.zeros(n)
    if n < 2:
        return w
    r = np.full(n, np.nan)
    r[1:] = c[1:] / c[:-1] - 1.0
    sig = pd.Series(r).rolling(vol_days, min_periods=vol_days).std().to_numpy() * math.sqrt(252.0)
    ok = np.isfinite(sig) & (sig > 0)
    ok[:active_min] = False
    raw = np.zeros(n)
    raw[ok] = target / sig[ok] / nominal
    w = np.asarray(s, dtype="float64") * np.minimum(raw, cap)
    return w


def market_book(series: Series, s, hs, carry_long, carry_short, mult: float, nominal: float):
    """One market's books for a signal: (net P&L per day in K, |weight| held over the day, number of changes of sign per day). Position of day i-1 earns day i; the trade of day i pays the half-spread of day i.
    hs, carry_long, carry_short are arrays on the market's own days (fractions of notional; carry per CALENDAR day). The two carry rates are CREDIT-POSITIVE, as the specification states them: a positive
    number is paid TO the holder of that side, a negative one is charged; the carry booked for a position is |weight| x calendar days x the rate of ITS side (corrected 09.10 after the independent audit: the
    first version multiplied by the signed weight, which turned the swap of every short position upside down)."""
    c = series.close
    n = len(c)
    w = weights(c, s, nominal)
    net = np.zeros(n)
    expo = np.zeros(n)
    flip = np.zeros(n)
    if n < 2:
        return net, expo, flip
    r = c[1:] / c[:-1] - 1.0
    wp = w[:-1]
    span = np.diff(series.day).astype("float64")
    cr = np.where(wp > 0, carry_long[1:], np.where(wp < 0, carry_short[1:], 0.0))
    net[1:] = wp * r + np.abs(wp) * span * cr - np.abs(w[1:] - wp) * hs[1:] * mult
    net[0] = -abs(w[0]) * hs[0] * mult
    expo[1:] = np.abs(wp)
    sg = np.sign(w)
    flip[1:] = (sg[1:] != sg[:-1]).astype("float64")
    return net, expo, flip


# ---------------------------------------------------------------------------------------------------------------- the sleeve and its windows
def sleeve(universe: dict, books: dict, kind: str, param: int, mult: float) -> dict:
    """One variant over a set of markets: {'day', 'pnl', 'expo', 'flip', 'nmk' (number of markets held)} on the union calendar."""
    names = sorted(universe)
    if not names:
        return {"day": np.zeros(0, dtype="int64"), "pnl": np.zeros(0), "expo": np.zeros(0), "flip": np.zeros(0), "nmk": np.zeros(0)}
    G = np.unique(np.concatenate([universe[n].day for n in names]))
    pnl, expo, flip, nmk = np.zeros(len(G)), np.zeros(len(G)), np.zeros(len(G)), np.zeros(len(G))
    if kind == "CSM":
        ends, tabs = csm_tables(universe, param)
    for n in names:
        s = universe[n]
        if kind == "TSMOM":
            sg = sig_tsmom(s.close, param)
        elif kind == "DONCHIAN":
            sg = sig_donchian(s.close, param)
        elif kind == "CSM":
            sg = csm_signal(s, ends, tabs[n])
        else:
            raise ValueError("unknown family %r" % kind)
        b = books[n]
        net, ex, fl = market_book(s, sg, b["hs"], b["cl"], b["cs"], mult, NOMINAL_CSM if kind == "CSM" else NOMINAL)
        gi = np.searchsorted(G, s.day)
        np.add.at(pnl, gi, net)
        np.add.at(expo, gi, ex)
        np.add.at(flip, gi, fl)
        np.add.at(nmk, gi, (ex > 0).astype("float64"))
    return {"day": G, "pnl": pnl, "expo": expo, "flip": flip, "nmk": nmk}


def window_stats(res: dict, a: int, b: int):
    """The statistics of one window [a, b] (day numbers, inclusive) from zero: None when the window holds no day. income/floor in K, years of the calendar span, held = share of the window's days with a position."""
    day = res["day"]
    lo, hi = int(np.searchsorted(day, a, side="left")), int(np.searchsorted(day, b, side="right"))
    if hi - lo < 2:
        return None
    p = res["pnl"][lo:hi]
    cum = np.cumsum(p)
    run = np.maximum.accumulate(np.maximum(cum, 0.0))
    floor = float((run - cum).max())
    years = (b - a + 1) / YEAR_D
    income = float(cum[-1])
    if floor <= 1e-12:
        ratio = math.inf if income > 0 else 0.0
    else:
        ratio = (income / years) / floor
    held = float(np.mean(res["expo"][lo:hi] > 0))
    nmk = res.get("nmk")
    wd = ((np.asarray(day[lo:hi], dtype="int64") + 3) % 7) < 5                          # 1970-01-01 was a Thursday: (day + 3) % 7 = 0 for Monday .. 6 for Sunday
    thin = float(np.mean(nmk[lo:hi][wd] < THIN_MARKETS)) if (nmk is not None and wd.any()) else None
    return {"income": income, "years": years, "income_yr": income / years, "floor": floor, "ratio": ratio, "held": held, "thin": thin, "flips_yr": float(res["flip"][lo:hi].sum()) / years, "days": hi - lo}


def monthly(res: dict) -> dict:
    """{month index: P&L of the month in K}."""
    if len(res["day"]) == 0:
        return {}
    m = month_index(res["day"])
    out = {}
    for k in np.unique(m):
        out[int(k)] = float(res["pnl"][m == k].sum())
    return out


def worst_months_mean(mon: dict):
    """(mean P&L over the worst months present in the data, how many were present)."""
    vals = [mon[mi(y, m)] for y, m in WORST_MONTHS if mi(y, m) in mon]
    return (statistics.fmean(vals) if vals else None), len(vals)


def event_months(mon: dict) -> dict:
    return {"%d-%02d" % (y, m): mon.get(mi(y, m)) for y, m in EVENT_MONTHS}


def variant_summary(res: dict, windows: list) -> dict:
    """The stage-1 numbers of one variant over the windows [(label, a_day, b_day)]: usable windows, the share with a positive ratio, the median ratio, the worst-month mean, the events."""
    rows = []
    for label, a, b in windows:
        st = window_stats(res, a, b)
        if st is None:
            rows.append({"label": label, "usable": False, "stats": None})
            continue
        rows.append({"label": label, "usable": st["held"] >= USABLE_SHARE, "stats": st})
    use = [r for r in rows if r["usable"]]
    pos = [r for r in use if r["stats"]["ratio"] > 0]
    mon = monthly(res)
    wm, nwm = worst_months_mean(mon)
    share = (len(pos) / len(use)) if use else None
    ratios = [r["stats"]["ratio"] for r in use]
    thins = [r["stats"]["thin"] for r in use if r["stats"]["thin"] is not None]
    thin = sum(1 for x in thins if x > 0.5)
    return {"rows": rows, "usable": len(use), "thin_windows": thin, "thin_max": max(thins) if thins else None, "n_windows": len(windows), "share_pos": share, "median_ratio": statistics.median(ratios) if ratios else None, "worst_mean": wm, "worst_n": nwm,
            "events": event_months(mon), "passes": bool(share is not None and share >= PASS_SHARE and wm is not None and wm > 0)}


def family_verdict(summaries: list) -> dict:
    """A family passes when the MEDIAN over its variants of the share of positive windows is at least PASS_SHARE and the median of the worst-month means is positive."""
    shares = [s["share_pos"] for s in summaries if s["share_pos"] is not None]
    worst = [s["worst_mean"] for s in summaries if s["worst_mean"] is not None]
    med_share = statistics.median(shares) if shares else None
    med_worst = statistics.median(worst) if worst else None
    return {"median_share": med_share, "median_worst": med_worst, "n_pass": sum(1 for s in summaries if s["passes"]), "n": len(summaries),
            "passes": bool(med_share is not None and med_share >= PASS_SHARE and med_worst is not None and med_worst > 0)}


# ---------------------------------------------------------------------------------------------------------------- data
_RE_RATES = re.compile(r"^(?P<sym>[A-Z0-9]+)_H1_(?P<d0>\d{4}-\d{2}-\d{2})_(?P<d1>\d{4}-\d{2}-\d{2})_[0-9a-f]+_rates\.parquet$")


def scan_rates(root: str) -> dict:
    """{symbol: [(d0, d1, path)]} of the hourly rate files of a cache directory (names only, one scan for all symbols: the caches hold thousands of files)."""
    out = {}
    with os.scandir(root) as it:
        for e in it:
            m = _RE_RATES.match(e.name)
            if m:
                out.setdefault(m.group("sym"), []).append((m.group("d0"), m.group("d1"), e.path))
    return {k: sorted(v) for k, v in out.items()}


def fx_series(sym: str, duka_idx: dict, robo_idx: dict, reader=None):
    """The daily series of a pair: every day of the Dukascopy hourly bars, then the widest Robo file for the days AFTER the last old day (the old files end 2022-05-20, the Robo file holds the rest); None when
    neither exists. `reader(path)` -> Bars is injectable."""
    import t576_regime_profile as ET
    read = reader or ET.read_rates
    days, closes = [], []
    last_old = None
    old = [read(p) for _d0, d1, p in duka_idx.get(sym, []) if d1 <= "2022-06-30"]
    if old:
        b = ET.merge_bars(old) if len(old) > 1 else old[0]
        d, c = daily_closes(b.h, b.c)
        if len(d):
            days.append(d)
            closes.append(c)
            last_old = int(d[-1])
    robo = sorted(robo_idx.get(sym, []), key=lambda f: (dt.date.fromisoformat(f[1]) - dt.date.fromisoformat(f[0])).days)
    if robo:
        b = read(robo[-1][2])
        d, c = daily_closes(b.h, b.c)
        k = d > last_old if last_old is not None else np.ones(len(d), dtype=bool)
        days.append(d[k])
        closes.append(c[k])
    if not days:
        return None
    d, c = np.concatenate(days), np.concatenate(closes)
    return Series(sym, d, c) if len(d) else None


def d1_series(name: str, path: str):
    """The daily series from a terminal D1 export (time = the server day, close); the days before D1_FROM[name] (holes of the server's early history) are dropped."""
    import pandas as pd
    df = pd.read_parquet(path, columns=["time", "close"])
    day = df["time"].to_numpy(dtype="int64") // 86400
    close = df["close"].to_numpy(dtype="float64")
    order = np.argsort(day, kind="stable")
    day, close = day[order], close[order]
    keep = np.concatenate(([True], np.diff(day) > 0))
    day, close = day[keep], close[keep]
    if name in D1_FROM:
        k = day >= to_day(D1_FROM[name])
        day, close = day[k], close[k]
    return Series(name, day, close)


def build_universe(src: dict = None, duka_idx=None, robo_idx=None, reader=None) -> dict:
    """{market: Series} of every market the caches hold: 28 FX pairs, gold from the Robo hourly bars, silver, Brent, bitcoin, DAX, S&P 500 from the D1 exports."""
    src = dict(SRC, **(src or {}))
    duka_idx = duka_idx if duka_idx is not None else scan_rates(DUKA)
    robo_idx = robo_idx if robo_idx is not None else scan_rates(ROBO)
    uni = {}
    for sym in FX28 + H1_OURS:
        s = fx_series(sym, duka_idx, robo_idx, reader)
        if s is not None and len(s.day) > ACTIVE_MIN:
            uni[sym] = s
    for name, fn in D1_FILES.items():
        p = os.path.join(src["bars"], fn)
        if os.path.exists(p):
            s = d1_series(name, p)
            if len(s.day) > ACTIVE_MIN:
                uni[name] = s
    return uni


def base_name(name: str) -> str:
    """The market behind a piece name ('EURCAD~1' -> 'EURCAD')."""
    return name.split("~")[0]


def split_markets(universe: dict, books: dict, max_gap: int = MAX_GAP_DAYS) -> tuple:
    """(universe, books) with every series cut at its holes longer than max_gap days: the first piece keeps the name, later pieces are 'NAME~1', 'NAME~2'; a piece of ACTIVE_MIN closes or fewer can never trade and is dropped.
    The books are cut at the same places, so a piece carries the spread and the swap of its own days."""
    uni, bk = {}, {}
    for name in sorted(universe):
        s = universe[name]
        cut = np.flatnonzero(np.diff(s.day) > max_gap) + 1
        starts = np.concatenate(([0], cut))
        ends = np.concatenate((cut, [len(s.day)]))
        for k, (a, b) in enumerate(zip(starts, ends)):
            if b - a <= ACTIVE_MIN:
                continue
            nm = name if k == 0 else "%s~%d" % (name, k)
            uni[nm] = Series(nm, s.day[a:b], s.close[a:b])
            bk[nm] = {key: books[name][key][a:b] for key in ("hs", "cl", "cs")}
    return uni, bk


# ---------------------------------------------------------------------------------------------------------------- costs
def load_rates(path: str) -> dict:
    """{currency: (change days, rate percent)} from cb_policy_rates.csv; a step function valid from its date."""
    raw = {}
    with io.open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            raw.setdefault(row["currency"].strip(), []).append((to_day(row["effective_date"].strip()), float(row["rate_pct"])))
    out = {}
    for cur, rows in raw.items():
        rows.sort()
        out[cur] = (np.asarray([d for d, _ in rows], dtype="int64"), np.asarray([r for _, r in rows], dtype="float64"))
    return out


def rate_at(rates: dict, cur: str, days) -> np.ndarray:
    """The policy rate (percent) of a currency on each day; before its first change the first rate; the euro takes the deposit-facility series when the table has it."""
    key = "EURDFR" if cur == "EUR" and "EURDFR" in rates else cur
    ds, rs = rates[key]
    idx = np.searchsorted(ds, np.asarray(days, dtype="int64"), side="right") - 1
    return rs[np.clip(idx, 0, len(rs) - 1)]


def fx_carry(sym: str, series: Series, rates: dict, spec: dict) -> tuple:
    """(long, short): the swap per calendar day as a fraction of notional on each day of the series. A = (r_base - r_quote) / 365; the Robo markups are what today's specification leaves of A (T-537)."""
    price_now = float(series.close[-1])
    tick = float(spec["trade_tick_size"])
    sl, ss = float(spec["swap_long"]) * tick / price_now, float(spec["swap_short"]) * tick / price_now
    a_now = float(rate_at(rates, sym[:3], [to_day(SPEC_DATE)])[0] - rate_at(rates, sym[3:], [to_day(SPEC_DATE)])[0]) / 100.0 / 365.0
    m_long, m_short = max(0.0, a_now - sl), max(0.0, -a_now - ss)
    a = (rate_at(rates, sym[:3], series.day) - rate_at(rates, sym[3:], series.day)) / 100.0 / 365.0
    return a - m_long, -a - m_short


def spec_carry(series: Series, spec: dict) -> tuple:
    """(long, short) for a non-currency market by today's specification: percent a year (mode 5) or ticks per lot a day (mode 1), constant over the history."""
    n = len(series.day)
    if int(spec["swap_mode"]) == 5:
        sl, ss = float(spec["swap_long"]) / 100.0 / 365.0, float(spec["swap_short"]) / 100.0 / 365.0
    else:
        price_now = float(series.close[-1])
        tick = float(spec["trade_tick_size"])
        sl, ss = float(spec["swap_long"]) * tick / price_now, float(spec["swap_short"]) * tick / price_now
    return np.full(n, sl), np.full(n, ss)


def build_books(universe: dict, spreads: dict, census: dict, rates: dict) -> dict:
    """{market: {'hs': half-spread as a fraction of the price per day, 'cl': swap long, 'cs': swap short}} for every market of the universe."""
    med = statistics.median(v["median_pips"] for v in spreads.values()) if spreads else 1.0
    books = {}
    for name, s in universe.items():
        spec = census[CENSUS_NAME.get(name, name)]
        if name in FX28:
            pips = float(spreads.get(name, {}).get("median_pips", med))
            pip = JPY_PIP if name[3:] == "JPY" else PIP
            hs = pips * pip / s.close / 2.0
            cl, cs = fx_carry(name, s, rates, spec)
        else:
            hs = np.full(len(s.day), ASSUMED_FULL_SPREAD_BP[name] / 1e4 / 2.0)
            cl, cs = spec_carry(s, spec)
        books[name] = {"hs": hs, "cl": cl, "cs": cs}
    return books


def load_context(src: dict = None) -> dict:
    """The files of the cost books: tape spreads, the census rows by name, the policy rates."""
    src = dict(SRC, **(src or {}))
    with io.open(src["spreads"], encoding="utf-8") as f:
        spreads = json.load(f)
    with io.open(src["census"], encoding="utf-8") as f:
        census = {r["name"]: r for r in json.load(f)["symbols"]}
    return {"spreads": spreads, "census": census, "rates": load_rates(src["rates"])}


def load_windows(path: str) -> list:
    """[(label, first day, last day)] of the distinct calendar windows of the T-531 report, oldest first."""
    import era_decomposition as ED
    with io.open(path, encoding="utf-8") as f:
        rows = ED.parse_windows(f.read())
    uniq = sorted({(r["start"], r["end"]) for r in rows})
    return [("%s..%s" % (a, b), to_day(a), to_day(b)) for a, b in uniq]


# ---------------------------------------------------------------------------------------------------------------- the analysis
def analyse(universe: dict, books: dict, windows: list) -> dict:
    """Every number of stage 1: {universe: {mult: {(family, param): {'sum': summary, 'ours': stats, 'mid': stats}}}}, the family verdicts, the class table. Universes: 'all' (every market) and 'legs9' (the nine grid pairs)."""
    a_o, b_o = to_day(OURS_WINDOW[0]), to_day(OURS_WINDOW[1])
    a_m, b_m = to_day(MID_WINDOW[0]), to_day(MID_WINDOW[1])
    sets = {"all": universe, "legs9": {n: v for n, v in universe.items() if base_name(n) in LEGS9}}
    out = {"cells": {}, "family": {}, "family_noswap": {}, "classes": {}, "n_markets": {k: len({base_name(n) for n in v}) for k, v in sets.items()}}
    books_off = {n: dict(b, cl=np.zeros(len(b["cl"])), cs=np.zeros(len(b["cs"]))) for n, b in books.items()}          # the same spread, no swap at all
    for uname, uni in sets.items():
        out["cells"][uname] = {}
        out["family"][uname] = {}
        cells_off = {}
        for kind, param in VARIANTS:
            cells_off[(kind, param)] = variant_summary(sleeve(uni, books_off, kind, param, 1.0), windows)
        out["family_noswap"][uname] = {f: family_verdict([cells_off[v] for v in VARIANTS if v[0] == f]) for f in FAMILIES}
        for mult in COST_MULTS:
            cells = {}
            for kind, param in VARIANTS:
                res = sleeve(uni, books, kind, param, mult)
                cells[(kind, param)] = {"sum": variant_summary(res, windows), "ours": window_stats(res, a_o, b_o), "mid": window_stats(res, a_m, b_m)}
            out["cells"][uname][mult] = cells
            out["family"][uname][mult] = {f: family_verdict([cells[v]["sum"] for v in VARIANTS if v[0] == f]) for f in FAMILIES}
    a_c, b_c = to_day(CLASS_PERIOD[0]), to_day(CLASS_PERIOD[1])
    for cname, members in CLASSES.items():
        uni = {n: v for n, v in universe.items() if base_name(n) in members}
        if not uni:
            continue
        rows = []
        for L in TSMOM_L:
            st = window_stats(sleeve(uni, books, "TSMOM", L, 1.0), a_c, b_c)
            if st is not None and st["held"] >= USABLE_SHARE:
                rows.append(st)
        out["classes"][cname] = {"n": len({base_name(n) for n in uni}), "variants": len(rows), "median_ratio": statistics.median(r["ratio"] for r in rows) if rows else None,
                                 "median_income_yr": statistics.median(r["income_yr"] for r in rows) if rows else None}
    return out


def judge(an: dict) -> dict:
    """predict_1009p items (а), (г), (д) against the numbers at cost multiplier 1; each (hit, detail)."""
    fam = an["family"]["all"][1.0]
    a_pass = [f for f in FAMILIES if fam[f]["passes"]]
    mid = {u: an["cells"][u][1.0][("TSMOM", 250)]["mid"] for u in ("legs9", "all")}
    g = {u: (mid[u] is not None and mid[u]["income"] < 0) for u in mid}
    cls = {k: v["median_ratio"] for k, v in an["classes"].items() if k != "валюты" and v["median_ratio"] is not None}
    top = max(cls, key=cls.get) if cls else None                     # rank:ok - names the class of a registered prediction item, no setting is picked by it
    return {"a": (bool(a_pass), a_pass), "g_legs9": (g["legs9"], mid["legs9"]), "g_all": (g["all"], mid["all"]), "d": (top, cls)}


# ---------------------------------------------------------------------------------------------------------------- render
def _f(v, spec="%.2f", none="-"):
    if v is None or (isinstance(v, float) and (math.isnan(v))):
        return none
    if isinstance(v, float) and math.isinf(v):
        return "inf"
    return spec % (round(v, 9) + 0.0)


def _pct(v, spec="%+.1f"):
    return "-" if v is None else (spec % (100.0 * v + 0.0)) + "%"


def render(an: dict, windows: list, universe: dict, now: str) -> str:
    from provenance import stamp
    n_all = an["n_markets"]["all"]
    L = ["T-577 / ЭТАП 1: СИТО НА БАРАХ - ЗАРАБАТЫВАЕТ ЛИ ВТОРОЙ КЛАСС СТРАТЕГИЙ САМ ПО СЕБЕ (scripts/t577_sieve.py --report, %s)" % now,
         stamp(profile="нет (дневные закрытия, прогонов движка не было)", units={"рынков": n_all, "вариантов": len(VARIANTS), "окон T-531": len(windows), "множителей издержек": len(COST_MULTS)},
               window="2008-01..2026-07", source="часовые файлы rates Dukascopy и Робо, дневные бары терминала D:/Nevod_robo_bars, docs/reports/T215_tape_spreads.json, docs/reports/T578_robo_symbols.json, docs/data/cb_policy_rates.csv, docs/reports/T531_rolling_floor.txt"),
         "",
         "ВОПРОС: даёт ли трендовое правило из трёх семейств (знак доходности, пробой канала, поперечный импульс; 9 вариантов, параметры записаны до счёта и не подбирались) положительный доход на пол САМО ПО СЕБЕ, и зарабатывает ли оно в худшие",
         "месяцы сетки. Мера та же, что у сетки: скользящие окна с чистого счёта, пол копилки (наибольшая просадка накопленного P&L от максимума), отношение = доход в год / пол. 'Да' здесь - только допуск на этап 2 (тики, спред, своп).",
         "Единица - K = 1 счёт; вес рынка = знак x (0.10 / годовая волатильность) / 10; проценты ниже - проценты K. Рынков в наборе 'все': %d, в наборе 'девять ног сетки': %d." % (n_all, an["n_markets"]["legs9"]),
         ""]
    for uname, title in (("all", "ВСЕ РЫНКИ"), ("legs9", "ДЕВЯТЬ НОГ СЕТКИ (только валюты, как в T-535)")):
        cells = an["cells"][uname][1.0]
        L.append("1. %s: ВАРИАНТЫ НА 22 СТАРЫХ ОКНАХ T-531, ИЗДЕРЖКИ x1 (окно пригодно, если позиция держалась не менее чем в 80%% его дней)" % title)
        L.append("   семейство   параметр  окон пригодных (наибольшая доля тонких дней)  доля окон с отношением > 0  медиана отношения  средний P&L в худшие месяцы (месяцев)  смен позиции в год (медиана)  проходит этап 1")
        for kind, param in VARIANTS:
            c = cells[(kind, param)]["sum"]
            fl = [r["stats"]["flips_yr"] for r in c["rows"] if r["usable"]]
            L.append("   %-10s  %8d  %43s  %26s  %17s  %36s  %28s  %s" % (kind, param, "%d из %d (%s)" % (c["usable"], c["n_windows"], _f(c["thin_max"])), _f(c["share_pos"]), _f(c["median_ratio"]),
                                                                         ("%s (%d)" % (_pct(c["worst_mean"], "%+.2f"), c["worst_n"])) if c["worst_mean"] is not None else "- (0)",
                                                                         _f(statistics.median(fl) if fl else None, "%.0f"), "да" if c["passes"] else "нет"))
        L.append("")
        L.append("2. %s: СЕМЕЙСТВА (медиана по вариантам семейства) ПРИ МНОЖИТЕЛЯХ КНИГИ ИЗДЕРЖЕК 1, 2, 3" % title)
        L.append("   множитель  семейство   медиана доли окон > 0  медиана среднего в худшие месяцы  вариантов прошло  семейство проходит")
        for mult in COST_MULTS:
            for f in FAMILIES:
                v = an["family"][uname][mult][f]
                L.append("   %-9s  %-10s  %21s  %32s  %16s  %s" % ("x%g" % mult, f, _f(v["median_share"]), _pct(v["median_worst"], "%+.2f"), "%d из %d" % (v["n_pass"], v["n"]), "ДА" if v["passes"] else "нет"))
        L.append("")
        L.append("2б. %s: ТЕ ЖЕ СЕМЕЙСТВА БЕЗ СВОПА (только спред, издержки x1; проверка, сколько вердикта делает своп; множитель таблицы 2 масштабирует только спред)" % title)
        L.append("   семейство   медиана доли окон > 0  медиана среднего в худшие месяцы  вариантов прошло  семейство проходит")
        for f in FAMILIES:
            v = an["family_noswap"][uname][f]
            L.append("   %-10s  %21s  %32s  %16s  %s" % (f, _f(v["median_share"]), _pct(v["median_worst"], "%+.2f"), "%d из %d" % (v["n_pass"], v["n"]), "ДА" if v["passes"] else "нет"))
        L.append("")
    cells = an["cells"]["all"][1.0]
    L.append("3. ОКНА СОБЫТИЙ СЕТКИ: P&L листа в месяце события, проценты K (набор 'все', издержки x1; '-' - месяца нет в данных)")
    L.append("   семейство   параметр  " + "  ".join("%-8s" % ("%d-%02d" % ym) for ym in EVENT_MONTHS))
    for kind, param in VARIANTS:
        ev = cells[(kind, param)]["sum"]["events"]
        L.append("   %-10s  %8d  " % (kind, param) + "  ".join("%-8s" % _pct(ev["%d-%02d" % ym], "%+.2f") for ym in EVENT_MONTHS))
    L += ["", "4. НАШЕ ОКНО %s..%s (одно окно, для справки; набор 'все', издержки x1)" % OURS_WINDOW,
          "   семейство   параметр  доход в год  пол        отношение  держал позицию  смен позиции в год"]
    for kind, param in VARIANTS:
        o = cells[(kind, param)]["ours"]
        L.append("   %-10s  %8d  %11s  %9s  %9s  %14s  %s" % ((kind, param) + ((_pct(o["income_yr"]), _pct(o["floor"], "%.1f"), _f(o["ratio"]), _f(o["held"]), _f(o["flips_yr"], "%.0f")) if o else ("-",) * 5)))
    L += ["", "5. ЭПОХА mid %s..%s: ТРЕНД-ЛИСТ TSMOM(250) САМ ПО СЕБЕ (предсказание (г); издержки x1)" % MID_WINDOW,
          "   набор             доход эпохи  доход в год  пол        отношение  держал позицию"]
    for uname, title in (("legs9", "девять ног сетки"), ("all", "все рынки")):
        m = an["cells"][uname][1.0][("TSMOM", 250)]["mid"]
        L.append("   %-16s  %11s  %11s  %9s  %9s  %s" % ((title,) + ((_pct(m["income"]), _pct(m["income_yr"]), _pct(m["floor"], "%.1f"), _f(m["ratio"]), _f(m["held"])) if m else ("-",) * 5)))
    L += ["", "6. ПО КЛАССАМ РЫНКОВ: TSMOM (4 варианта), общий отрезок %s..%s, издержки x1 (предсказание (д); медиана по вариантам)" % CLASS_PERIOD,
          "   класс      рынков  вариантов пригодно  медианное отношение  медианный доход в год"]
    for cname in CLASSES:
        c = an["classes"].get(cname)
        if c:
            L.append("   %-9s  %6d  %18d  %19s  %s" % (cname, c["n"], c["variants"], _f(c["median_ratio"]), _pct(c["median_income_yr"])))
    J = judge(an)
    yes = lambda t: "СБЫЛОСЬ" if t else "ПРОМАХ"                                         # noqa: E731
    L += ["", "7. ПРЕДСКАЗАНИЕ predict_1009p (записано 09.10 11:55 до счёта), ПУНКТЫ ЭТАПА 1",
          "   (а) хотя бы одно семейство проходит этап 1 (набор 'все', издержки x1), ждал 45%%: %s (проходят: %s)" % (yes(J["a"][0]), ", ".join(J["a"][1]) or "ни одно"),
          "   (г) простой трендовый лист TSMOM(250) в минусе как сам по себе на mid: по девяти ногам ждал 70%%: %s (доход эпохи %s); по всем рынкам ждал 50%%: %s (доход эпохи %s)" % (
              yes(J["g_legs9"][0]), _pct(J["g_legs9"][1]["income"]) if J["g_legs9"][1] else "-", yes(J["g_all"][0]), _pct(J["g_all"][1]["income"]) if J["g_all"][1] else "-"),
          "   (д) из не-валют больше всего даёт: ждал индексы 40%%, металлы 25%%, крипто 20%%, нефть 15%%: лучший по медианному отношению - %s (%s)" % (
              J["d"][0] or "-", "; ".join("%s %s" % (k, _f(v)) for k, v in sorted(J["d"][1].items())))]
    L += ["", "ЧИТАТЬ ТАК. Отношение листа (доход в год / пол) сопоставимо с отношением сетки только по смыслу меры: пол листа - наибольшая просадка накопленного P&L, пол сетки считает машина копилки на её долларовом счёте с маржой и стоп-аутом.",
          "Таблица 1 судит ВАРИАНТ по двум условиям (60% окон с положительным отношением и положительный средний P&L в худшие месяцы сетки); семейство - по медиане своих вариантов, лучший вариант не называется. Таблица 2 показывает, держится ли",
          "вердикт при спреде вдвое и втрое большем (множитель масштабирует ТОЛЬКО спред), таблица 2б - без свопа. 'Тонкий' день - будний день, когда в позиции меньше шести рынков; в скобках наибольшая доля таких дней среди пригодных окон варианта (в самых старых окнах около половины: там торгуют серебро и несколько пар). 'Да' - допуск на этап 2",
          "(тики, настоящие спред и своп), не вывод: на барах золото давало +304 долларов на лот, на тиках стало -54. ИСПРАВЛЕНО 09.10 (FINDINGS T-577.2): первая версия переворачивала своп у коротких позиций (независимая сверка), числа пересчитаны, вердикт 'нет' остался.",
          "ГРАНИЦА КОРПУСА: независимых кусков истории около четырёх (early, две половины mid, ours), валюты общие, девять ног - не девять наблюдений; до 2013 года из не-валют есть только серебро, до 2016 из индексов нет ничего:",
          "для старых окон набор 'все' почти равен набору валют. ДОЛГ T-577: спреды не-валют приняты, не измерены (DE40 и US500 1.5, XAUUSD 2, BRENT 6, BTCUSD 8, XAGUSD 12 базисных пунктов на полную сделку; измерить на лентах в этапе 2);",
          "ставки не-валют сегодняшние; пересчёт доходности кроссов в доллары счёта не делается; ставки центробанков заданы с 2009-12 (окна с началом до 2010 используют первую известную ставку); спреды валют старых лет НЕ измерены (взят медианный",
          "спред ленты Робо 2022-2026, для 2008-2013 это льстит); наценка свопа Робо сегодняшняя, перенесена на все годы; часовые файлы Dukascopy есть только у десяти пар, остальные восемнадцать пар, золото (с 2022-05-16) и индексы входят только с их дат;",
          "в таблице 6 класс 'валюты' - все пары, что есть в отрезке (26), не десять; запрет на устаревшую пару (запас 7 суток) в поперечном импульсе и вес 0 при нулевой волатильности - решения прибора, в записи до счёта не названные;",
          "скачивание недостающих рынков - ТОЛЬКО по слову оператора."]
    return "\n".join(L) + "\n"


def run(write: bool = True, universe: dict = None, books: dict = None, windows: list = None, out_path: str = None):
    """(text, written). Everything is injectable for the tests; the defaults read the caches and the reports."""
    ctx = None
    if universe is None:
        universe = build_universe()
    if books is None:
        ctx = load_context()
        books = build_books(universe, ctx["spreads"], ctx["census"], ctx["rates"])
        universe, books = split_markets(universe, books)
    if windows is None:
        windows = load_windows(SRC["windows"])
    an = analyse(universe, books, windows)
    text = render(an, windows, universe, dt.datetime.now().strftime("%d.%m.%Y %H:%M"))
    if write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text, write


# ---------------------------------------------------------------------------------------------------------------- self-test
def _trend_walk(n: int, seed: int, vol: float = 0.004, drift: float = 0.003, block: int = 60) -> np.ndarray:
    """A synthetic price with regimes: the drift flips sign every `block` days, noise `vol`: a trend follower earns on it."""
    rs = np.random.RandomState(seed)
    d = np.where((np.arange(n) // block) % 2 == 0, drift, -drift)
    r = d + rs.randn(n) * vol
    r[0] = 0.0
    return 100.0 * np.exp(np.cumsum(r))


def _wave(n: int, seed: int, vol: float = 0.003, period: int = 30, amp: float = 0.05) -> np.ndarray:
    """A synthetic price that oscillates around a level: a trend follower loses on it."""
    rs = np.random.RandomState(seed)
    return 100.0 * np.exp(amp * np.sin(2 * math.pi * np.arange(n) / period) + np.cumsum(rs.randn(n) * vol * 0.2))


def _uni(prices: dict, d0: int = 18000) -> dict:
    return {k: Series(k, d0 + np.arange(len(v)), v) for k, v in prices.items()}


def _zero_books(universe: dict, hs: float = 0.0, cl: float = 0.0, cs: float = 0.0) -> dict:
    return {k: {"hs": np.full(len(s.day), hs), "cl": np.full(len(s.day), cl), "cs": np.full(len(s.day), cs)} for k, s in universe.items()}


def self_test() -> int:
    import tempfile
    import pandas as pd
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    def close(a, b, tol=1e-9):
        return a is not None and b is not None and abs(a - b) <= tol * max(1.0, abs(a), abs(b))

    # ---- the registered definitions are pinned
    check(VARIANTS == (("TSMOM", 20), ("TSMOM", 60), ("TSMOM", 120), ("TSMOM", 250), ("DONCHIAN", 20), ("DONCHIAN", 55), ("DONCHIAN", 100), ("CSM", 60), ("CSM", 250)), "registered: nine fixed variants in the registered order")
    check(TARGET_VOL == 0.10 and VOL_DAYS == 60 and ACTIVE_MIN == 250 and NOMINAL == 10.0 and NOMINAL_CSM == 6.0 and CAP_W == 0.5 and MIN_DAY_BARS == 12, "registered: sizing constants (0.10, 60, 250, 10, 6, 0.5, 12 bars)")
    check(COST_MULTS == (1.0, 2.0, 3.0) and PASS_SHARE == 0.60 and USABLE_SHARE == 0.80 and CSM_K == 3 and CSM_MIN_ACTIVE == 6, "registered: cost multipliers, pass share 0.60, usable share 0.80, 3+3 markets, at least 6 active")
    check(len(WORST_MONTHS) == 14 and WORST_MONTHS[0] == (2010, 12) and WORST_MONTHS[-1] == (2022, 3) and EVENT_MONTHS == ((2008, 10), (2011, 8), (2015, 1), (2020, 3)), "registered: the 14 worst months of the grid and the four events")
    check(OURS_WINDOW == ("2022-06-01", "2026-07-15") and MID_WINDOW == ("2015-01-20", "2022-05-01") and CLASS_PERIOD == ("2018-01-20", "2026-07-15"), "registered: our window, the mid era and the class period")
    check(len(FX_OLD) == 10 and len(LEGS9) == 9 and len(FX28) == 28 and set(LEGS9) <= set(FX_OLD), "registered: ten old pairs, nine legs, 28 pairs")
    check(set(ASSUMED_FULL_SPREAD_BP) == {"DE40", "US500", "XAUUSD", "BRENT", "BTCUSD", "XAGUSD"} and ASSUMED_FULL_SPREAD_BP["BRENT"] == 6.0 and ASSUMED_FULL_SPREAD_BP["XAGUSD"] == 12.0, "registered: the assumed full spreads of the six non-currency markets")
    # ---- small helpers
    check(to_day("1970-01-02") == 1 and to_day("2000-03-01") == 11017, "to_day: days since 1970-01-01")
    check(mi(1970, 1) == 0 and mi(2000, 3) == 362 and int(month_index([to_day("2000-03-15")])[0]) == 362, "mi / month_index: months since 1970-01")
    h = np.concatenate([np.arange(0, 24), np.arange(24, 29), np.arange(48, 60), np.arange(72, 100)])
    c = np.arange(len(h), dtype=float) + 100.0
    d, cl_ = daily_closes(h, c)
    check(list(d) == [0, 2, 3] and cl_[0] == 123.0 and cl_[1] == 100.0 + 29 + 11 and cl_[2] == c[-1] - 4.0, "daily_closes: a day of 5 bars is dropped, 12 bars is kept, the close is the LAST of the day, the next day starts after")
    d0, c0 = daily_closes([], [])
    check(len(d0) == 0 and len(c0) == 0, "daily_closes: no bars, no days")
    # ---- signals
    up = 100.0 * 1.01 ** np.arange(30)
    st = sig_tsmom(up, 5)
    check(list(st[:5]) == [0] * 5 and all(st[5:] == 1), "sig_tsmom: zero until L closes exist, then +1 on a rising series")
    check(all(sig_tsmom(up[::-1].copy(), 5)[5:] == -1) and all(sig_tsmom(np.full(20, 7.0), 5) == 0), "sig_tsmom: -1 on a falling series, 0 on a flat one")
    check(len(sig_tsmom(up[:5], 5)) == 5 and not sig_tsmom(up[:5], 5).any(), "sig_tsmom: a series of exactly L closes has no signal")
    check(int(sig_tsmom(up[:6], 5)[5]) == 1 and not sig_tsmom(up[:6], 5)[:5].any(), "sig_tsmom: the first signal comes with the L+1-th close")
    dn = sig_donchian(np.array([1.0, 2, 3, 4, 5, 3, 2, 1, 0.5]), 3)
    check(list(dn) == [0, 0, 0, 1, 1, 1, -1, -1, -1], "sig_donchian: long on a new high, the old position is held inside the channel (an equal close does not flip), short on a new low")
    check(not sig_donchian(np.array([1.0, 2.0, 3.0]), 3).any(), "sig_donchian: a series of N closes has no signal")
    flat = sig_donchian(np.array([5.0, 5, 5, 5, 5, 5]), 3)
    check(not flat.any(), "sig_donchian: a flat series never breaks out")
    days = np.array([to_day(x) for x in ("2020-01-30", "2020-01-31", "2020-02-03", "2020-02-28", "2020-03-02")])
    check(list(month_end_days(days)) == [days[1], days[3], days[4]], "month_end_days: the last day of every month in the data, and the last day of the data")
    check(len(month_end_days([])) == 0, "month_end_days: no days, no ends")
    # ---- cross-sectional momentum
    nd = 700
    rates_ = [0.0020, 0.0015, 0.0010, 0.0004, -0.0004, -0.0010, -0.0015, -0.0020]
    ser = {"M%d" % i: Series("M%d" % i, 18000 + np.arange(nd), 100.0 * np.exp(r * np.arange(nd))) for i, r in enumerate(rates_)}
    ends, tab = csm_tables(ser, 60)
    j = len(ends) - 2
    check([int(tab["M%d" % i][j]) for i in range(8)] == [1, 1, 1, 0, 0, -1, -1, -1], "csm_tables: the three best are long, the three worst short, the middle flat")
    check(all(int(tab["M%d" % i][0]) == 0 for i in range(8)), "csm_tables: before the markets are active (the first month end) there is no position")
    few = {k: v for k, v in list(ser.items())[:5]}
    check(not any(t.any() for t in csm_tables(few, 60)[1].values()), "csm_tables: fewer than 6 active markets give no position")
    six = dict(list(ser.items())[:6])
    _e6, tab6 = csm_tables(six, 60)
    last6 = [int(tab6[k][len(ends) - 2]) for k in sorted(six)]
    check(sorted(last6) == [-1, -1, -1, 1, 1, 1], "csm_tables: exactly 6 active markets are enough: three long, three short")
    early = int(np.searchsorted(ends, 18000 + 150, side="left"))
    check(early > 0 and ends[early] < 18000 + 250 and not any(int(tab[k][early]) for k in tab), "csm_tables: a month end before the markets are ACTIVE (150 days in, 250 needed) gives no position even though the 60-day lookback exists")
    ends_u = np.array([10, 20, 30])
    sg_u = csm_signal(Series("U", [5, 10, 15, 20, 25, 30, 35], [1.0] * 7), ends_u, np.array([1, -1, 1], dtype="int8"))
    check(list(sg_u) == [0, 1, 1, -1, -1, 1, 1], "csm_signal: the table of a month end applies FROM that day (inclusive), nothing before the first month end")
    stale = dict(ser)
    stale["M0"] = Series("M0", ser["M0"].day[:400], ser["M0"].close[:400])
    _e2, tab2 = csm_tables(stale, 60)
    check(int(tab2["M0"][len(ends) - 2]) == 0 and int(tab2["M7"][len(ends) - 2]) == -1 and int(tab2["M1"][len(ends) - 2]) == 1, "csm_tables: a market whose last close is older than a week is left out; the rest are ranked without it")
    sg = csm_signal(ser["M0"], ends, tab["M0"])
    check(len(sg) == nd and sg[-1] == 1 and sg[0] == 0, "csm_signal: the signal of a month end is held from that day on, zero before the first")
    k = int(np.searchsorted(ends, ser["M0"].day[500], side="right")) - 1
    check(int(sg[500]) == int(tab["M0"][k]), "csm_signal: day 500 carries the table value of the latest month end at or before it")
    # ---- weights
    r = np.where(np.arange(400) % 2 == 0, 0.01, -0.01)
    c = 100.0 * np.cumprod(1 + r)
    s_up = np.ones(400, dtype="int8")
    w = weights(c, s_up, NOMINAL)
    rr = c[1:] / c[:-1] - 1.0
    sig300 = float(np.std(rr[300 - 60:300], ddof=1)) * math.sqrt(252.0)        # returns r[300-59 .. 300] sit at rr[240..299]
    check(not w[:250].any() and (w[250:] > 0).all(), "weights: zero while the market is not active (first 250 days), positive after")
    check(close(w[300], 0.10 / sig300 / 10.0, 1e-9), "weights: sign x (0.10 / annual sigma of the last 60 returns) / 10")
    check(close(weights(c, -s_up, NOMINAL)[300], -w[300]) and close(weights(c, s_up, 6.0)[300], w[300] * 10.0 / 6.0), "weights: the sign follows the signal, the nominal divides")
    tiny = 100.0 * np.cumprod(1 + np.where(np.arange(400) % 2 == 0, 1e-6, -1e-6))
    check(close(weights(tiny, s_up)[300], CAP_W), "weights: a market with almost no volatility is capped at 0.5")
    w10 = weights(c, s_up, NOMINAL, active_min=10)
    check(not w10[:60].any() and w10[60] > 0, "weights: no weight before 60 returns exist, even if the market counts as active earlier (the volatility window must be full)")
    check(not weights(np.full(400, 5.0), s_up).any() and not weights(c[:1], s_up[:1]).any(),"weights: zero volatility and a one-day series give no weight")
    # ---- one market's books: the accounting
    ser1 = Series("X", 18000 + np.arange(400), c)
    hsv, clv, csv_ = np.full(400, 2e-4), np.full(400, 1e-4), np.full(400, -3e-4)
    net, ex, fl = market_book(ser1, s_up, hsv, clv, csv_, 1.0, NOMINAL)
    exp = np.zeros(400)
    exp[1:] = w[:-1] * rr + w[:-1] * 1.0 * 1e-4 - np.abs(w[1:] - w[:-1]) * 2e-4
    check(np.allclose(net, exp, atol=1e-15), "market_book: the position of day i-1 earns day i, carry per calendar day on the long side, the half-spread on every change of weight")
    check(close(net[250], w[249] * rr[249] + 0.0 - abs(w[250]) * 2e-4, 1e-12) and net[249] == 0.0, "market_book: the first trade (0 -> w) pays its half-spread, nothing before")
    net2, _e, _f = market_book(ser1, s_up, hsv, clv, csv_, 2.0, NOMINAL)
    cost1 = exp - np.concatenate(([0.0], w[:-1] * rr + w[:-1] * 1e-4))
    check(np.allclose(net2 - net, cost1, atol=1e-15), "market_book: the cost multiplier scales the spread cost and nothing else")
    nets, _e, _f = market_book(ser1, -s_up, hsv, clv, csv_, 1.0, NOMINAL)
    ws = weights(c, -s_up, NOMINAL)
    exps = np.zeros(400)
    exps[1:] = ws[:-1] * rr + np.abs(ws[:-1]) * 1.0 * (-3e-4) - np.abs(ws[1:] - ws[:-1]) * 2e-4
    check(np.allclose(nets, exps, atol=1e-15), "market_book: a short position takes the SHORT swap rate on its ABSOLUTE weight (a negative rate is a charge)")
    # the four cases of sign, each against the meaning of the rate and not against a copy of the formula: a rate PAID to the holder is income, a rate CHARGED is a cost, on either side
    for sgn_, rate_, word in ((1, 1e-4, "long credit"), (1, -1e-4, "long debit"), (-1, 1e-4, "short credit"), (-1, -1e-4, "short debit")):
        cl_t = np.full(400, rate_) if sgn_ > 0 else np.full(400, 7e-4)             # the OTHER side carries a decoy rate
        cs_t = np.full(400, rate_) if sgn_ < 0 else np.full(400, -7e-4)
        sig_t = np.full(400, sgn_, dtype="int8")
        net_t, _e, _f = market_book(ser1, sig_t, np.zeros(400), cl_t, cs_t, 1.0, NOMINAL)
        w_t = weights(c, sig_t, NOMINAL)
        carry_t = net_t[1:] - w_t[:-1] * rr
        check(np.allclose(carry_t, np.abs(w_t[:-1]) * rate_, atol=1e-15) and (carry_t.sum() > 0) == (rate_ > 0) and carry_t.sum() != 0.0,
              "market_book: %s - a rate paid to the holder is income and a rate charged is a cost, on either side (decoy rate on the other side)" % word)
    check(close(ex[300], abs(w[299])) and ex[249] == 0.0, "market_book: exposure = the absolute weight held over the day")
    check(ex[250] == 0.0 and close(ex[251], abs(w[250])), "market_book: a position opened at the close of day 250 is held over day 251, not over day 250")
    gaps_d = np.cumsum(np.where(np.arange(400) % 5 == 4, 3, 1)) + 18000
    ser_g = Series("G", gaps_d, c)
    net_g, _eg, _fg = market_book(ser_g, s_up, hsv, clv, csv_, 1.0, NOMINAL)
    span_g = np.diff(gaps_d).astype(float)
    exp_g = np.zeros(400)
    exp_g[1:] = w[:-1] * rr + w[:-1] * span_g * 1e-4 - np.abs(w[1:] - w[:-1]) * 2e-4
    check(np.allclose(net_g, exp_g, atol=1e-15) and span_g.max() == 3.0, "market_book: the swap is charged for every CALENDAR day between two closes (a weekend counts three)")
    check(fl[250] == 1.0 and fl[251] == 0.0 and fl.sum() == 1.0, "market_book: one change of sign (flat -> long), none after")
    flipper = np.where(np.arange(400) % 100 < 50, 1, -1).astype("int8")
    _n3, _e3, fl3 = market_book(ser1, flipper, hsv, clv, csv_, 1.0, NOMINAL)
    check(fl3.sum() == 3.0 and fl3[250] == 1.0 and fl3[300] == 1.0 and fl3[350] == 1.0, "market_book: the entry at 250 and the changes of sign at 300 and 350 are the three flips")
    one = market_book(Series("Y", [5], [1.0]), np.zeros(1, dtype="int8"), np.zeros(1), np.zeros(1), np.zeros(1), 1.0, NOMINAL)
    check(len(one[0]) == 1 and one[0][0] == 0.0, "market_book: a one-day series has nothing to book")
    # ---- the sleeve on the union calendar
    uA = Series("A", 18000 + np.arange(400), c)
    uB = Series("B", 18100 + np.arange(400), 100.0 * np.cumprod(1 + np.where(np.arange(400) % 3 == 0, 0.012, -0.006)))
    uni = {"A": uA, "B": uB}
    bk = _zero_books(uni, 1e-4, 0.0, 0.0)
    res = sleeve(uni, bk, "TSMOM", 20, 1.0)
    check(len(res["day"]) == 500 and res["day"][0] == 18000 and res["day"][-1] == 18499, "sleeve: the union calendar of two markets with different days")
    na, ea, fa = market_book(uA, sig_tsmom(uA.close, 20), bk["A"]["hs"], bk["A"]["cl"], bk["A"]["cs"], 1.0, NOMINAL)
    nb, eb, fb = market_book(uB, sig_tsmom(uB.close, 20), bk["B"]["hs"], bk["B"]["cl"], bk["B"]["cs"], 1.0, NOMINAL)
    tot = np.zeros(500)
    tot[:400] += na
    tot[100:500] += nb
    check(np.allclose(res["pnl"], tot, atol=1e-15), "sleeve: the P&L is the sum of the markets' books on their own days")
    ex_t = np.zeros(500)
    ex_t[:400] += ea
    ex_t[100:500] += eb
    check(np.allclose(res["expo"], ex_t) and close(res["flip"].sum(), fa.sum() + fb.sum()), "sleeve: exposure and sign changes add up over the markets")
    nm_t = np.zeros(500)
    nm_t[:400] += (ea > 0)
    nm_t[100:500] += (eb > 0)
    check(np.array_equal(res["nmk"], nm_t) and res["nmk"].max() == 2.0 and res["nmk"][0] == 0.0 and res["nmk"][200] == 0.0 and res["nmk"][300] == 1.0 and res["nmk"][380] == 2.0, "sleeve: nmk counts the markets that HOLD a position on each day (not the markets that have data)")
    rd = sleeve(uni, bk, "DONCHIAN", 20, 1.0)
    rc = sleeve(uni, bk, "TSMOM", 20, 1.0)
    check(len(rd["day"]) == 500 and not np.allclose(rd["pnl"], rc["pnl"]), "sleeve: the family decides the signal (Donchian is not TSMOM)")
    big = {"M%d" % i: Series("M%d" % i, 18000 + np.arange(nd), 100.0 * np.exp(r_ * np.arange(nd) + 0.002 * np.sin(np.arange(nd) / 7.0))) for i, r_ in enumerate(rates_)}
    rcs = sleeve(big, _zero_books(big), "CSM", 60, 1.0)
    check(len(rcs["day"]) == nd and (rcs["expo"] > 0).any() and rcs["expo"][:250].sum() == 0.0, "sleeve: cross-sectional momentum trades once 6 markets are active")
    bad_kind = False
    try:
        sleeve(uni, bk, "NOPE", 1, 1.0)
    except ValueError:
        bad_kind = True
    check(bad_kind, "sleeve: an unknown family is an error, not a silent zero")
    check(len(sleeve({}, {}, "TSMOM", 20, 1.0)["day"]) == 0, "sleeve: no markets, an empty sleeve")
    # ---- windows
    day = np.arange(18000, 18004)
    rr_ = {"day": day, "pnl": np.array([0.01, -0.02, 0.03, -0.01]), "expo": np.array([1.0, 1.0, 1.0, 0.0]), "flip": np.array([1.0, 0.0, 1.0, 0.0])}
    ws_ = window_stats(rr_, 18000, 18003)
    yrs = 4 / YEAR_D
    check(close(ws_["income"], 0.01) and close(ws_["floor"], 0.02) and close(ws_["years"], yrs) and close(ws_["ratio"], (0.01 / yrs) / 0.02), "window_stats: income = the last cumulative P&L, floor = the largest fall from the running maximum, ratio = income a year / floor")
    check(close(ws_["held"], 0.75) and close(ws_["flips_yr"], 2.0 / yrs) and ws_["days"] == 4, "window_stats: held = share of days with exposure, flips a year, days")
    wt_ = window_stats(dict(rr_, nmk=np.array([7.0, 6.0, 5.0, 3.0])), 18000, 18003)           # 18000 is a Sunday: the weekdays are the last three days
    check(close(wt_["thin"], 2.0 / 3.0) and ws_["thin"] is None, "window_stats: thin = share of WEEKDAYS with fewer than 6 markets held (6 itself is not thin); no count of markets, no figure")
    wt2 = window_stats(dict(rr_, nmk=np.array([1.0, 7.0, 7.0, 7.0])), 18000, 18003)
    check(wt2["thin"] == 0.0, "window_stats: a Sunday with one market held (only bitcoin trades) is not a thin day")
    wk = window_stats({"day": np.array([18006, 18007]), "pnl": np.array([0.01, 0.01]), "expo": np.ones(2), "flip": np.zeros(2), "nmk": np.array([1.0, 1.0])}, 18006, 18007)
    check(wk is not None and wk["thin"] is None, "window_stats: a window of a weekend only has no weekday and no thin share")
    neg = window_stats({"day": day, "pnl": np.array([-0.01, 0.005, 0.0, 0.0]), "expo": np.ones(4), "flip": np.zeros(4)}, 18000, 18003)
    check(close(neg["floor"], 0.01) and neg["ratio"] < 0, "window_stats: a loss at the very start counts as a fall from the zero start (clean start)")
    win_only = window_stats(rr_, 18002, 18003)
    check(close(win_only["income"], 0.02) and close(win_only["floor"], 0.01), "window_stats: only the days inside the window count, the cumulative P&L starts from zero there")
    up_only = window_stats({"day": day, "pnl": np.full(4, 0.01), "expo": np.ones(4), "flip": np.zeros(4)}, 18000, 18003)
    check(up_only["ratio"] == math.inf and up_only["floor"] == 0.0, "window_stats: a window without any fall has an infinite ratio")
    zero = window_stats({"day": day, "pnl": np.zeros(4), "expo": np.ones(4), "flip": np.zeros(4)}, 18000, 18003)
    check(zero["ratio"] == 0.0, "window_stats: no income and no fall is a ratio of zero, not infinity")
    check(window_stats(rr_, 18003, 18003) is None and window_stats(rr_, 19000, 19010) is None, "window_stats: a window with fewer than two days of data is None")
    # ---- months
    d_m = np.array([to_day(x) for x in ("2011-06-10", "2011-06-20", "2011-07-05", "2011-08-01", "2015-05-04")])
    rm = {"day": d_m, "pnl": np.array([0.01, 0.02, -0.04, 0.03, 0.05]), "expo": np.ones(5), "flip": np.zeros(5)}
    mon = monthly(rm)
    check(close(mon[mi(2011, 6)], 0.03) and close(mon[mi(2011, 7)], -0.04) and close(mon[mi(2015, 5)], 0.05) and len(mon) == 4, "monthly: the P&L of every calendar month")
    wm, nw = worst_months_mean(mon)
    check(nw == 3 and close(wm, (0.03 - 0.04 + 0.05) / 3), "worst_months_mean: the mean over the worst months that are in the data, and how many were")
    check(worst_months_mean({}) == (None, 0), "worst_months_mean: no data, no mean")
    ev = event_months(mon)
    check(close(ev["2011-08"], 0.03) and ev["2008-10"] is None and ev["2015-01"] is None, "event_months: the month of an event, None when it is not in the data")
    check(monthly({"day": np.zeros(0, dtype="int64"), "pnl": np.zeros(0), "expo": np.zeros(0), "flip": np.zeros(0)}) == {}, "monthly: an empty sleeve has no months")
    # ---- a variant's summary
    D0 = to_day("2023-01-02")                                                # 2023-01 .. 2024-05: no worst month and no event in it
    wins = [("w%d" % i, D0 + 100 * i, D0 + 100 * i + 99) for i in range(5)]
    dd = D0 + np.arange(500)
    pn = np.zeros(500)
    for i, sgn in enumerate((1, 1, 1, -1, -1)):
        pn[100 * i:100 * i + 100] = sgn * 1e-4
    res_s = {"day": dd, "pnl": pn, "expo": np.ones(500), "flip": np.zeros(500)}
    sm = variant_summary(res_s, wins)
    check(sm["usable"] == 5 and close(sm["share_pos"], 0.6) and sm["n_windows"] == 5, "variant_summary: 3 positive windows of 5 usable is a share of 0.60")
    check(sm["worst_mean"] is None and not sm["passes"], "variant_summary: no worst months in the data, no pass even with 60% of windows")
    res_s2 = {"day": dd, "pnl": pn.copy(), "expo": np.ones(500), "flip": np.zeros(500)}
    res_s2["expo"][300:400] = 0.0
    sm2 = variant_summary(res_s2, wins)
    check(sm2["usable"] == 4 and not sm2["rows"][3]["usable"] and close(sm2["share_pos"], 0.75), "variant_summary: a window where the sleeve held a position on less than 80% of the days is not usable")
    ex80 = np.ones(500)
    ex80[[i for i in range(100) if i % 5 == 0]] = 0.0                                # 80 of the 100 days of window 0 held: exactly the usable share
    sm80 = variant_summary({"day": dd, "pnl": pn.copy(), "expo": ex80, "flip": np.zeros(500)}, wins)
    check(sm80["rows"][0]["usable"] and sm80["usable"] == 5, "variant_summary: a window held on exactly 80% of its days IS usable")
    nm8 = np.full(500, 8.0)
    nm8[0:50] = 3.0                                                                  # window 0: thin on exactly half of its days
    nm8[100:151] = 3.0                                                               # window 1: thin on 51 of 100 days
    smn = variant_summary({"day": dd, "pnl": pn.copy(), "expo": np.ones(500), "flip": np.zeros(500), "nmk": nm8}, wins)
    check(smn["thin_windows"] == 1 and sm["thin_windows"] == 0 and sm["thin_max"] is None, "variant_summary: a usable window is counted thin when fewer than 6 markets were held on MORE than half of its weekdays (exactly half is not), none without a count")
    check(close(smn["thin_max"], 37.0 / 72.0), "variant_summary: thin_max is the largest weekday share over the usable windows (window 1: 37 of 72 weekdays)")
    nm_u = np.full(500, 8.0)
    nm_u[300:400] = 3.0
    ex_u = np.ones(500)
    ex_u[300:400] = 0.0
    smu = variant_summary({"day": dd, "pnl": pn.copy(), "expo": ex_u, "flip": np.zeros(500), "nmk": nm_u}, wins)
    check(smu["usable"] == 4 and smu["thin_windows"] == 0 and smu["thin_max"] == 0.0, "variant_summary: an UNUSABLE window that is thin is neither counted nor reflected in thin_max")
    pz = pn.copy()
    pz[400:500] = 0.0
    smz = variant_summary({"day": dd, "pnl": pz, "expo": np.ones(500), "flip": np.zeros(500)}, wins)
    check(smz["rows"][4]["stats"]["ratio"] == 0.0 and close(smz["share_pos"], 0.6), "variant_summary: a window with no income and no fall (ratio 0) is NOT a positive window")
    b0 = to_day("2011-06-01")
    wins5 = [("p%d" % i, b0 + 100 * i, b0 + 100 * i + 99) for i in range(5)]
    pn5 = np.zeros(500)
    for i, sgn in enumerate((1, 1, 1, -1, -1)):
        pn5[100 * i:100 * i + 100] = sgn * 1e-4
    sm5 = variant_summary({"day": b0 + np.arange(500), "pnl": pn5, "expo": np.ones(500), "flip": np.zeros(500)}, wins5)
    check(close(sm5["share_pos"], 0.6) and sm5["worst_mean"] > 0 and sm5["passes"], "variant_summary: exactly 60% of the windows positive plus positive worst months PASSES (the limit is inclusive)")
    pn4 = np.zeros(120)
    pn4[9], pn4[39], pn4[100] = 0.02, -0.02, 0.05                                     # June +0.02, July -0.02 (the two worst months), September +0.05
    sm4 = variant_summary({"day": np.arange(b0, b0 + 120), "pnl": pn4, "expo": np.ones(120), "flip": np.zeros(120)}, [("a", b0, b0 + 119)])
    check(sm4["worst_mean"] == 0.0 and sm4["share_pos"] == 1.0 and not sm4["passes"], "variant_summary: a worst-month mean of exactly zero does NOT pass (strictly positive)")
    res_w = {"day": np.arange(b0, b0 + 120), "pnl": np.full(120, 1e-4), "expo": np.ones(120), "flip": np.zeros(120)}
    sw = variant_summary(res_w, [("a", b0, b0 + 119)])
    check(sw["worst_n"] == 2 and sw["worst_mean"] > 0 and sw["share_pos"] == 1.0 and sw["passes"], "variant_summary: positive in the only window and positive in the two worst months present (June and July 2011) passes")
    res_w2 = {"day": np.arange(b0, b0 + 120), "pnl": np.concatenate((np.full(61, -2e-4), np.full(59, 3e-4))), "expo": np.ones(120), "flip": np.zeros(120)}
    sw2 = variant_summary(res_w2, [("a", b0, b0 + 119)])
    check(sw2["share_pos"] == 1.0 and sw2["worst_mean"] < 0 and not sw2["passes"], "variant_summary: a positive window is not enough, the worst months must be positive too")
    res_w3 = {"day": np.arange(b0, b0 + 120), "pnl": np.concatenate((np.full(10, 1e-3), np.full(110, -1e-4))), "expo": np.ones(120), "flip": np.zeros(120)}
    sw3 = variant_summary(res_w3, [("a", b0, b0 + 119)])
    check(sw3["share_pos"] == 0.0 and sw3["worst_mean"] > 0 and not sw3["passes"], "variant_summary: positive worst months are not enough, the window must be positive too")
    e0 = variant_summary({"day": np.zeros(0, dtype="int64"), "pnl": np.zeros(0), "expo": np.zeros(0), "flip": np.zeros(0)}, wins)
    check(e0["usable"] == 0 and e0["share_pos"] is None and e0["median_ratio"] is None and not e0["passes"], "variant_summary: no data, no share and no pass")
    # ---- a family
    mk = lambda share, worst: {"share_pos": share, "worst_mean": worst, "passes": False}                      # noqa: E731
    fv = family_verdict([mk(0.7, 0.01), mk(0.6, 0.01), mk(0.6, 0.02)])
    check(fv["passes"] and close(fv["median_share"], 0.6), "family_verdict: the MEDIAN share exactly 0.60 passes")
    check(not family_verdict([mk(0.7, 0.01), mk(0.5, 0.01), mk(0.6, 0.02), mk(0.2, 0.0)])["passes"], "family_verdict: a median share of 0.55 fails")
    check(not family_verdict([mk(0.9, -0.01), mk(0.9, -0.02), mk(0.9, 0.03)])["passes"], "family_verdict: a negative median worst-month mean fails")
    check(not family_verdict([mk(0.9, 0.0), mk(0.9, 0.0)])["passes"], "family_verdict: a worst-month median of exactly zero fails (strictly positive)")
    check(not family_verdict([mk(None, None)])["passes"] and family_verdict([])["n"] == 0, "family_verdict: nothing measured is no pass")
    one_pass = family_verdict([{"share_pos": 0.9, "worst_mean": 0.1, "passes": True}, {"share_pos": 0.1, "worst_mean": -0.1, "passes": False}, {"share_pos": 0.1, "worst_mean": -0.1, "passes": False}])
    check(one_pass["n_pass"] == 1 and one_pass["n"] == 3 and not one_pass["passes"], "family_verdict: one good variant of three does not carry the family (the best is not picked)")
    # ---- costs: rates, carry, books
    with tempfile.TemporaryDirectory() as td:
        pr = os.path.join(td, "rates.csv")
        with io.open(pr, "w", encoding="utf-8", newline="") as f:
            f.write("currency,effective_date,rate_pct,source_id,note\nUSD,2010-01-01,0.25,X,a\nUSD,2020-01-01,4.00,X,b\nEUR,2010-01-01,1.00,X,c\nEURDFR,2010-01-01,0.50,X,d\nEURDFR,2020-01-01,2.00,X,e\nJPY,2010-01-01,0.10,X,f\n")
        rates = load_rates(pr)
        check(set(rates) == {"USD", "EUR", "EURDFR", "JPY"} and list(rates["USD"][1]) == [0.25, 4.0], "load_rates: a step function per currency")
        dd_ = np.array([to_day("2009-06-01"), to_day("2010-01-01"), to_day("2019-12-31"), to_day("2020-01-01")])
        check(list(rate_at(rates, "USD", dd_)) == [0.25, 0.25, 0.25, 4.0], "rate_at: the rate valid on the day, the first rate before the first change")
        check(list(rate_at(rates, "EUR", dd_)) == [0.5, 0.5, 0.5, 2.0], "rate_at: the euro takes the deposit-facility series when the table has it")
        spec = {"trade_tick_size": 1e-5, "swap_long": -9.8, "swap_short": 1.9, "swap_mode": 1}
        sx = Series("EURUSD", [to_day("2019-12-31"), to_day("2026-07-15")], [1.1, 1.1])
        cl_f, cs_f = fx_carry("EURUSD", sx, rates, spec)
        a_now = (2.0 - 4.0) / 100.0 / 365.0
        sl, ss = -9.8e-5 / 1.1, 1.9e-5 / 1.1
        ml, ms = max(0.0, a_now - sl), max(0.0, -a_now - ss)
        a_then = (0.5 - 0.25) / 100.0 / 365.0
        check(close(cl_f[1], sl) and close(cs_f[1], ss), "fx_carry: at the date of the specification the model reproduces today's swap exactly (the markups absorb the difference)")
        check(close(cl_f[0], a_then - ml) and close(cs_f[0], -a_then - ms), "fx_carry: on an earlier day the carry is the rate differential of that day less the Robo markup")
        spec_neg = {"trade_tick_size": 1e-5, "swap_long": 9.0, "swap_short": 9.0, "swap_mode": 1}
        cl_n, cs_n = fx_carry("EURUSD", sx, rates, spec_neg)
        check(close(cl_n[1], a_now) and close(cs_n[1], -a_now), "fx_carry: a markup that would come out negative is clipped at zero, so the model gives the pure rate carry and never more than the rate world does")
        s5 = Series("DE40", [1, 2, 3], [1.0, 1.0, 1.0])
        l5, c5 = spec_carry(s5, {"swap_mode": 5, "swap_long": -7.2, "swap_short": -1.8, "trade_tick_size": 0.1})
        check(close(l5[0], -7.2 / 100 / 365) and close(c5[2], -1.8 / 100 / 365) and len(l5) == 3, "spec_carry: percent a year divided by 365, both sides, constant over the history")
        s1 = Series("XAGUSD", [1, 2], [20.0, 25.0])
        l1, c1 = spec_carry(s1, {"swap_mode": 1, "swap_long": -13.0, "swap_short": 1.6, "trade_tick_size": 0.001})
        check(close(l1[0], -13.0 * 0.001 / 25.0) and close(c1[1], 1.6 * 0.001 / 25.0), "spec_carry: ticks a day x tick size / today's price for metals")
        spreads = {"EURUSD": {"median_pips": 0.2}, "USDJPY": {"median_pips": 0.4}, "AUDCAD": {"median_pips": 1.0}}
        census = {"EURUSD": dict(spec), "USDJPY": {"trade_tick_size": 1e-3, "swap_long": 3.8, "swap_short": -21.0, "swap_mode": 1}, "GBPCAD": dict(spec),
                  ".DE40Cash": {"swap_mode": 5, "swap_long": -7.2, "swap_short": -1.8, "trade_tick_size": 0.1}}
        uni_b = {"EURUSD": Series("EURUSD", [to_day("2020-01-01"), to_day("2020-01-02")], [1.25, 1.25]), "USDJPY": Series("USDJPY", [to_day("2020-01-01"), to_day("2020-01-02")], [100.0, 100.0]),
                 "GBPCAD": Series("GBPCAD", [to_day("2020-01-01"), to_day("2020-01-02")], [1.7, 1.7]), "DE40": Series("DE40", [1, 2], [10000.0, 10000.0])}
        rates2 = dict(rates, GBP=(np.array([0]), np.array([1.0])), CAD=(np.array([0]), np.array([1.0])))
        bks = build_books(uni_b, spreads, census, rates2)
        check(close(bks["EURUSD"]["hs"][0], 0.2 * 1e-4 / 1.25 / 2.0), "build_books: FX half-spread = median pips x pip / price / 2")
        check(close(bks["USDJPY"]["hs"][0], 0.4 * 0.01 / 100.0 / 2.0), "build_books: a JPY pair has a pip of 0.01")
        med_exp = statistics.median([0.2, 0.4, 1.0])
        check(close(bks["GBPCAD"]["hs"][0], med_exp * 1e-4 / 1.7 / 2.0), "build_books: a pair with no measured spread takes the median of the measured ones")
        check(close(bks["DE40"]["hs"][0], 1.5e-4 / 2.0) and close(bks["DE40"]["cl"][0], -7.2 / 100 / 365), "build_books: an assumed full spread in basis points is halved; the swap of an index is the specification's")
        # ---- holes
        check(base_name("EURCAD~2") == "EURCAD" and base_name("EURCAD") == "EURCAD", "base_name: the market behind a piece")
        dd1 = np.concatenate((np.arange(0, 300), np.arange(321, 421), np.arange(451, 800)))
        sh = Series("HOLE", dd1, 100.0 + np.arange(len(dd1), dtype=float))
        bkh = {"HOLE": {"hs": np.arange(len(dd1), dtype=float), "cl": np.zeros(len(dd1)), "cs": np.ones(len(dd1))}}
        u_s, b_s = split_markets({"HOLE": sh}, bkh)
        check(sorted(u_s) == ["HOLE", "HOLE~2"] and len(u_s["HOLE"].day) == 300 and len(u_s["HOLE~2"].day) == 349, "split_markets: holes of 21 and 30 days cut the series, the middle piece of 100 closes (250 or fewer can never trade) is dropped, later pieces keep their index")
        check(b_s["HOLE~2"]["hs"][0] == 400.0 and len(b_s["HOLE~2"]["cs"]) == 349 and u_s["HOLE~2"].close[0] == 500.0, "split_markets: the books are cut at the same places as the series")
        edge = Series("EDGE", np.concatenate((np.arange(0, 300), np.arange(309, 700))), 100.0 + np.arange(691, dtype=float))
        u_e, _b = split_markets({"EDGE": edge}, {"EDGE": {"hs": np.zeros(691), "cl": np.zeros(691), "cs": np.zeros(691)}})
        check(list(u_e) == ["EDGE"] and len(u_e["EDGE"].day) == 691, "split_markets: a hole of exactly the limit (10 days) does not cut")
        mid_h = Series("MIDH", np.concatenate((np.arange(0, 300), np.arange(315, 700))), 100.0 + np.arange(685, dtype=float))
        u_m, _b = split_markets({"MIDH": mid_h}, {"MIDH": {"hs": np.zeros(685), "cl": np.zeros(685), "cs": np.zeros(685)}})
        check(sorted(u_m) == ["MIDH", "MIDH~1"] and len(u_m["MIDH"].day) == 300 and len(u_m["MIDH~1"].day) == 385, "split_markets: a hole of 15 days (a missing fortnight) cuts the series")
        exact = Series("EXACT", np.concatenate((np.arange(0, 250), np.arange(270, 700))), 100.0 + np.arange(680, dtype=float))
        u_x, _b = split_markets({"EXACT": exact}, {"EXACT": {"hs": np.zeros(680), "cl": np.zeros(680), "cs": np.zeros(680)}})
        check(list(u_x) == ["EXACT~1"] and len(u_x["EXACT~1"].day) == 430, "split_markets: a piece of exactly 250 closes can never trade (it needs MORE than 250) and is dropped, the next piece keeps its index")
        # ---- the files
        for nm in ("AUDCAD_H1_2008-01-15_2022-05-23_aaa_rates.parquet", "AUDCAD_H1_2022-05-15_2026-07-15_bbb_rates.parquet", "AUDCAD_H1_2022-06-01_2022-08-13_ccc_rates.parquet", "junk.txt", "EURUSD_H1_2022-01-03_2026-07-28_ddd_rates.parquet"):
            io.open(os.path.join(td, nm), "w").close()
        idx = scan_rates(td)
        check(set(idx) == {"AUDCAD", "EURUSD"} and len(idx["AUDCAD"]) == 3 and idx["AUDCAD"][0][0] == "2008-01-15", "scan_rates: the rate files grouped by symbol and sorted, other files ignored")

        class FB:
            def __init__(self, h, c):
                self.h, self.c = np.asarray(h), np.asarray(c)

        sd = to_day("2022-06-01")                                              # an arbitrary join day for the synthetic bar files
        seam_h = sd * 24
        old_h = np.arange(seam_h - 24 * 6, seam_h + 24 * 2)                    # eight days, two of them after the seam
        new_h = np.arange(seam_h - 24 * 2, seam_h + 24 * 6)                    # eight days, two of them before the seam
        pool = {"o": FB(old_h, old_h.astype(float) + 1000.0), "n": FB(new_h, new_h.astype(float) + 2000.0)}
        duka = {"XXXYYY": [("2008-01-01", "2022-05-23", "o")]}
        robo = {"XXXYYY": [("2022-05-15", "2026-07-15", "n"), ("2022-06-01", "2022-06-10", "o")]}
        sx2 = fx_series("XXXYYY", duka, robo, reader=lambda p: pool[p])
        check(sx2 is not None and sx2.day[0] == sd - 6 and sx2.day[-1] == sd + 5 and len(sx2.day) == 12 and not (np.diff(sx2.day) != 1).any(), "fx_series: every old day, then the Robo days AFTER the last old day (no day twice, no hole at the join)")
        check(sx2.close[7] == float((sd + 1) * 24 + 23) + 1000.0 and sx2.close[8] == float((sd + 2) * 24 + 23) + 2000.0, "fx_series: the last close of the day, old values up to the last old day, Robo values after it")
        only_new = fx_series("XXXYYY", {}, robo, reader=lambda p: pool[p])
        check(only_new is not None and only_new.day[0] == sd - 2 and len(only_new.day) == 8, "fx_series: a pair with no old file takes the whole Robo file")
        check(fx_series("QQQQQQ", {}, {}, reader=lambda p: pool[p]) is None, "fx_series: a pair with no files is None")
        dfp = os.path.join(td, "BRENT_D1.parquet")
        base = to_day("2013-09-01")
        tms = np.array([base, base + 8, base + 9, base + 9, base + 10], dtype="int64") * 86400            # 2013-09-01, 2013-09-09 (= D1_FROM), 09-10 twice, 09-11
        pd.DataFrame({"time": tms, "close": [50.0, 51.0, 52.0, 99.0, 53.0]}).to_parquet(dfp, index=False)
        sb = d1_series("BRENT", dfp)
        check(list(sb.day) == [base + 8, base + 9, base + 10] and list(sb.close) == [51.0, 52.0, 53.0], "d1_series: days before D1_FROM dropped, the day D1_FROM itself kept, a repeated day kept once (the first copy)")
        sd2 = d1_series("XAGUSD", dfp)
        check(len(sd2.day) == 4, "d1_series: a market with no start date keeps every day")
        win_txt = "GBPCAD: окон 2 из 2 спланированных\n   старт      конец           доход        пол      год  сделок  события в окне\n   2015-01-20 2019-02-25      -1000      30000    -0.05      90  -\n   2016-01-20 2020-02-25       5000       9000     0.25      95  2020-03 ковид\n\nAAABBB: окон 1 из 1 спланированных\n   старт      конец           доход        пол      год  сделок  события в окне\n   2015-01-20 2019-02-25        400        500     0.20     100  -\n"
        pw = os.path.join(td, "w.txt")
        io.open(pw, "w", encoding="utf-8", newline="\n").write(win_txt)
        lw = load_windows(pw)
        check(len(lw) == 2 and lw[0][0] == "2015-01-20..2019-02-25" and lw[0][1] == to_day("2015-01-20") and lw[1][2] == to_day("2020-02-25"), "load_windows: the distinct calendar windows of the T-531 report, oldest first")
        # ---- end to end on synthetic markets
        ntr = 1000
        trend = _uni({"T%d" % i: _trend_walk(ntr, 10 + i) for i in range(6)})
        wave = _uni({"W%d" % i: _wave(ntr, 40 + i) for i in range(6)})
        wl = [("v%d" % i, 18000 + 300 + 120 * i, 18000 + 300 + 120 * i + 280) for i in range(6)]
        bt = _zero_books(trend)
        bw = _zero_books(wave)
        an_t = analyse(trend, bt, wl)
        an_w = analyse(wave, bw, wl)
        ct = an_t["cells"]["all"][1.0][("TSMOM", 20)]["sum"]
        cw = an_w["cells"]["all"][1.0][("TSMOM", 20)]["sum"]
        check(ct["usable"] >= 5 and ct["share_pos"] is not None and ct["share_pos"] >= 0.8, "end to end: a trend follower earns in most windows of a trending universe (share %s)" % ct["share_pos"])
        check(cw["usable"] >= 5 and cw["share_pos"] is not None and cw["share_pos"] <= 0.2, "end to end: a trend follower loses in most windows of an oscillating universe (share %s)" % cw["share_pos"])
        check(set(an_t["cells"]) == {"all", "legs9"} and set(an_t["cells"]["all"]) == set(COST_MULTS) and len(an_t["cells"]["all"][1.0]) == 9, "analyse: both universes, three cost multipliers, nine variants")
        check(an_t["n_markets"] == {"all": 6, "legs9": 0}, "analyse: the nine-legs universe holds only the markets named LEGS9")
        bt_cost = _zero_books(trend, hs=2e-3)
        an_c = analyse(trend, bt_cost, wl)
        r1 = an_c["cells"]["all"][1.0][("TSMOM", 20)]["sum"]["median_ratio"]
        r3 = an_c["cells"]["all"][3.0][("TSMOM", 20)]["sum"]["median_ratio"]
        check(r1 is not None and r3 is not None and r3 < r1 and r1 < ct["median_ratio"], "analyse: a higher cost multiplier lowers the ratio, and any cost lowers it against the free book")
        bt_carry = _zero_books(trend, 5e-4, 1e-3, -1e-3)
        an_k = analyse(trend, bt_carry, wl)
        an_0 = analyse(trend, _zero_books(trend, 5e-4), wl)
        an_00 = analyse(trend, _zero_books(trend), wl)
        check(an_k["family_noswap"]["all"]["TSMOM"]["median_worst"] != an_00["family"]["all"][1.0]["TSMOM"]["median_worst"], "analyse: the swap-off arm keeps the spread (it differs from a book with no spread either)")
        same = all(an_k["family_noswap"]["all"][f]["median_share"] == an_0["family"]["all"][1.0][f]["median_share"] and an_k["family_noswap"]["all"][f]["median_worst"] == an_0["family"]["all"][1.0][f]["median_worst"] for f in FAMILIES)
        check(same, "analyse: the swap-off arm is the same sleeve with both swap rates at zero and the same spread")
        check(an_k["family"]["all"][1.0]["TSMOM"]["median_worst"] != an_k["family_noswap"]["all"]["TSMOM"]["median_worst"] and set(an_k["family_noswap"]) == {"all", "legs9"}, "analyse: the swap changes the books of the main arm, and the arm exists for both universes")
        fam_t = an_t["family"]["all"][1.0]
        check(fam_t["TSMOM"]["n"] == 4 and fam_t["DONCHIAN"]["n"] == 3 and fam_t["CSM"]["n"] == 2, "analyse: the families hold 4, 3 and 2 variants")
        # the class table: a universe with named markets
        named = _uni({"BTCUSD": _trend_walk(ntr, 90), "DE40": _trend_walk(ntr, 91), "US500": _trend_walk(ntr, 92), "BRENT": _wave(ntr, 93), "XAGUSD": _trend_walk(ntr, 94)})
        pieces = _uni({"USDJPY": _trend_walk(ntr, 5), "USDJPY~1": _trend_walk(ntr, 6)})
        an_p = analyse(pieces, _zero_books(pieces), wl)
        check(an_p["n_markets"] == {"all": 1, "legs9": 1}, "analyse: the pieces of one market count as ONE market, and a piece of a grid pair belongs to the nine-legs universe")
        check(an_p["classes"]["валюты"]["n"] == 1, "analyse: the class table counts the markets, not the pieces")
        an_n = analyse(named, _zero_books(named), wl)
        check(set(an_n["classes"]) == {"металлы", "индексы", "крипто", "нефть"} and an_n["classes"]["индексы"]["n"] == 2, "analyse: the class table names the classes that have markets (here no currencies) and counts the markets")
        # ---- the prediction items
        an_j = {"family": {"all": {1.0: {"TSMOM": {"passes": False}, "DONCHIAN": {"passes": True}, "CSM": {"passes": False}}}},
                "cells": {"legs9": {1.0: {("TSMOM", 250): {"mid": {"income": -0.1}}}}, "all": {1.0: {("TSMOM", 250): {"mid": {"income": 0.2}}}}},
                "classes": {"индексы": {"median_ratio": 0.3}, "металлы": {"median_ratio": 0.5}, "валюты": {"median_ratio": 9.0}, "нефть": {"median_ratio": None}}}
        jj = judge(an_j)
        check(jj["a"] == (True, ["DONCHIAN"]) and jj["g_legs9"][0] is True and jj["g_all"][0] is False, "judge: item (a) names the passing family, item (g) is a loss in the mid era (income below zero)")
        check(jj["d"][0] == "металлы" and "валюты" not in jj["d"][1], "judge: item (d) takes the best NON-currency class and skips a class with no measurement")
        an_z = {"family": an_j["family"], "cells": {"legs9": {1.0: {("TSMOM", 250): {"mid": {"income": 0.0}}}}, "all": {1.0: {("TSMOM", 250): {"mid": None}}}}, "classes": {}}
        jz = judge(an_z)
        check(jz["g_legs9"][0] is False and jz["g_all"][0] is False and jz["d"][0] is None, "judge: an income of exactly zero is not a loss, a missing mid window is not a loss, no class gives no best class")
        # ---- the report
        text, written = run(write=False, universe=trend, books=bt, windows=wl)
        check(not written and "ПРОИСХОЖДЕНИЕ:" in text.split("\n")[1] and "1. ВСЕ РЫНКИ" in text and "7. ПРЕДСКАЗАНИЕ predict_1009p" in text and "ГРАНИЦА КОРПУСА" in text and "ДОЛГ T-577" in text, "run/render: provenance line, tables 1 and 7, the limit and the debt are in the text")
        check(all(f in text for f in FAMILIES) and "семейство проходит" in text and "5. ЭПОХА mid" in text and "6. ПО КЛАССАМ" in text, "render: every family and tables 5 and 6 are in the report")
        check("профиль нет" in text.split(chr(10))[1] and "рынков 6" in text.split(chr(10))[1], "render: the provenance line names the profile and the number of markets")
        check("2б. ВСЕ РЫНКИ" in text and "БЕЗ СВОПА" in text and "(наибольшая доля тонких дней)" in text and "ИСПРАВЛЕНО 09.10" in text, "render: the swap-off table, the thin-window column and the note of the correction are in the report")
        sec2 = text.split("2. ВСЕ РЫНКИ")[1].split("1. ДЕВЯТЬ НОГ")[0]
        text_w, _w = run(write=False, universe=wave, books=bw, windows=wl)
        sec2w = text_w.split("2. ВСЕ РЫНКИ")[1].split("1. ДЕВЯТЬ НОГ")[0]
        sec2b = text.split("2б. ВСЕ РЫНКИ")[1].split("1. ДЕВЯТЬ НОГ")[0]
        sec2bw = text_w.split("2б. ВСЕ РЫНКИ")[1].split("1. ДЕВЯТЬ НОГ")[0]
        for f in FAMILIES:
            b_t = [ln for ln in sec2b.split(chr(10)) if ln.strip().startswith(f)][0]
            b_w = [ln for ln in sec2bw.split(chr(10)) if ln.strip().startswith(f)][0]
            check(b_t.rstrip().endswith("ДА") == an_t["family_noswap"]["all"][f]["passes"] and b_w.rstrip().endswith("ДА") == an_w["family_noswap"]["all"][f]["passes"],
                  "render: the swap-off line ends in ДА exactly when the family passes without swap (%s)" % f)
        for f in FAMILIES:
            line_t = [ln for ln in sec2.split(chr(10)) if ln.strip().startswith("x1") and f in ln][0]
            line_w = [ln for ln in sec2w.split(chr(10)) if ln.strip().startswith("x1") and f in ln][0]
            check(line_t.rstrip().endswith("ДА") == an_t["family"]["all"][1.0][f]["passes"] and line_w.rstrip().endswith("ДА") == an_w["family"]["all"][1.0][f]["passes"],
                  "render: the family line ends in ДА exactly when the family passes (%s, trending and oscillating universe)" % f)
        check(not any(ch in text for ch in "".join(chr(code) for code in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))), "render: no non-ASCII math glyph (minus, times, approx, le, ge, plus-minus) in the report")
        out_p = os.path.join(td, "out.txt")
        t2, w2 = run(write=True, universe=trend, books=bt, windows=wl, out_path=out_p)
        check(w2 and io.open(out_p, encoding="utf-8").read() == t2, "run: write=True writes the very text it returns")
    print("t577_sieve self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        text, written = run(write=not a.no_write)
        print(text)
        if written:
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
