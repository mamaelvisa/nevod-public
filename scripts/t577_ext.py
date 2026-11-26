#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-577 / STAGE 1 AND 1b ON THE EXTENDED HISTORY (11.10.2026). ZERO engine runs: daily closes, the policy-rate table and the measured spreads only.

WHY. Stage 1 and 1b (scripts/t577_sieve.py, scripts/t577_carry_seas.py; FINDINGS T-577.2, T-577.3) said 'no' to all five families on SHORT non-currency series: gold from 2022-05, Brent from 2013-09, the DAX from 2016,
the S&P 500 from 2017. The operator allowed the hourly Dukascopy candles of oil, five indices and gold to be downloaded (11.10, FINDINGS T-577.4) and then their ASK side, which measures the spread (FINDINGS T-577.5),
and said: 'как закончится, запускай этап 1 на новой истории'. The two old instruments are NOT touched (their regression control and the proof 'the module is the committed one' stay valid): this file feeds them an extended
universe and extended cost books through their own analyse / analyse2 and prints the PAIRED comparison with the same code on the old inputs.

THE DEFINITIONS (docs/tasks.yaml T-577 note_1011e, written 11.10 11:25 before the first count; the prediction is predict_1011d of the same block). Nothing here is tuned.
  D1 SERIES   eight Dukascopy hourly series (BRENT, WTI, DE40, JP225, US30, US500, USTEC, XAUUSD; D:/Nevod_duka_bars/bars, the TRADED rows): the day is the day of the broker's server clock (UTC plus
              fetch_dukascopy_ticks.broker_offset_hours), it counts with at least 6 traded hours, its close is the close of its last traded hour.
  D2 SEAM     BRENT, DE40, US500 and gold have a Robo series in the old universe: the Dukascopy days BEFORE its first day are multiplied by (the Robo close of that first day / the Dukascopy close of the same day, or of the last
              Dukascopy day within 5 days before it) and the Robo series follows unchanged. WTI, JP225, US30 and USTEC are Dukascopy only and end 2022-06. A series is cut at holes longer than 10 days as before.
  D3 COSTS    half of the full spread on every change of weight, as before; the full spread of the eight markets = the median spread (ASK close minus BID close) in the LAST traded hour of the broker's day, by calendar
              year, over the years in which ASK equals BID in fewer than half of the common hours; a year without that information takes the nearest year with it (a tie: the EARLIER year - an implementation choice, not
              in the registration), before the first the first, after the last the last (the Robo years after 2022-06 are priced with the last measured year). Silver and bitcoin keep the assumed 12 and 8 basis points.
              The cost book multipliers 1, 2, 3 are as before. The swap of the new markets is today's specification of Robo (percent a year), the same for every year: a DEBT of T-577 (no history of rates).
  D4 THE REST everything as in stage 1 and 1b: nine variants of three trend families, CARRY-SIGN / CARRY-K3 / CARRY-K2, SEAS-3 / SEAS-5 / SEAS-8, the weights, the 22 windows of T-531 and our window, usable at 80% of
              the days (weekdays), the pot floor, the worst months and the events, the family rule (median share of positive windows at least 0.60 AND a positive median worst-month mean), the sets 'all' and 'legs9'.
  D5 PAIRED   the same windows and the same code are counted on the OLD inputs (the old universe, the accepted spreads) in the same run; the old family medians must come out as registered to two digits (otherwise a
              cache or a code has changed and the extended numbers are NOT published); the sets the extension cannot touch (the nine currency legs; CARRY, which uses only the currency pairs) must come out identical.
              A third arm - the extended history with the ACCEPTED spreads - separates the history from the costs.
  D6 'YES'    here a 'yes' is only a ticket to stage 2, which does not start without the operator's word; no best variant is picked or named.

    python -X utf8 scripts/t577_ext.py --inputs-only            # build and print the inputs (the judged mini-run of the series and the books), no analysis
    python -X utf8 scripts/t577_ext.py --report [--no-write]    # the full run; docs/reports/T577_stage1_ext.txt unless --no-write
    python -X utf8 scripts/t577_ext.py --self-test
"""
# table:ok - the rows compare the same variant on two input sets (the old arm is the baseline); income and floor are printed apart and the number of position changes a year stands in every variant row
# rank:ok - nothing in this file ranks results or picks a variant: the tables list all variants, the nearest-year rule fills the years of a spread, the classes are medians over fixed variants
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import os
import statistics
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import duka_candles_fetch as D  # noqa: E402
import t577_carry_seas as C  # noqa: E402
import t577_sieve as S  # noqa: E402

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T577_stage1_ext.txt")
MIN_HOURS = 6                                # a broker day counts with at least this many traded hours
SEAM_LOOKBACK = 5                            # the Dukascopy close of the seam may be this many days before the first Robo day
DUKA_MARKETS = tuple(D.MARKETS)              # BRENT, WTI, DE40, JP225, US30, US500, USTEC, XAUUSD
CENSUS_EXT = {"WTI": "WTI", "JP225": ".JP225Cash", "US30": ".US30Cash", "USTEC": ".USTECHCash"}        # the census names of the markets that stage 1 did not know (DE40 and US500: S.CENSUS_NAME)
#: The control arm 'the extended history with the ACCEPTED spreads'. The six accepted numbers are stage 1's; the four new markets have none in the registration (note_1011e D3 keeps only silver and bitcoin), so they get the
#: same assumption by kind - an IMPLEMENTATION CHOICE, not a registered number (oil 6, an index 1.5 basis points): the middle column of table 5, its two shifts and item (3) of the prediction depend on it (independent audit, 11.10).
ACCEPTED_EXT = dict(S.ASSUMED_FULL_SPREAD_BP, WTI=6.0, JP225=1.5, US30=1.5, USTEC=1.5)
#: The classes with the new markets (the old S.CLASSES stays for the comparison with stage 1); gold alone is a class here because the registered item (6) names gold, which stage 1 had only inside 'металлы'.
CLASSES_EXT = {"валюты": S.FX28, "металлы": ("XAGUSD", "XAUUSD"), "золото": ("XAUUSD",), "индексы": ("DE40", "US500", "US30", "USTEC", "JP225"), "крипто": ("BTCUSD",), "нефть": ("BRENT", "WTI")}
ACTIVE_WINDOW_DAYS = 120                     # a market counts as holdable in a window only with at least this many days inside it on which a sleeve can hold it (the 251st close of a piece onwards)
#: The medians of the share of positive windows at cost x1 on the set 'all' that the old instruments printed (FINDINGS T-577.2, T-577.3): the regression control.
REGISTERED = {"TSMOM": 0.02, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}
FAMILIES_ALL = tuple(S.FAMILIES) + tuple(C.FAMILIES2)
VARIANTS_ALL = tuple(S.VARIANTS) + tuple(C.VARIANTS2)
MODULES = (os.path.join("scripts", "t577_sieve.py"), os.path.join("scripts", "t577_carry_seas.py"))
PRED_SHIFT = 0.15                            # predict_1011d (2): a family median share moves by at most this much ...
PRED_LOW = 0.30                              # ... and every family stays below this
PRED_COST = 0.03                             # (3): measured instead of accepted spreads move a family median share by at most this much
PRED_CLASS = 0.5                             # (6): the median ratio of the class 'металлы' and 'нефть' stays within this of the old one
YEARS_SHOWN = (2005, 2008, 2010, 2012, 2014, 2016, 2018, 2020, 2022, 2024)


# ---------------------------------------------------------------------------------------------------------------- days and series
def year_of_days(day) -> np.ndarray:
    """The calendar year of day numbers (days since 1970-01-01)."""
    d = np.asarray(day, dtype="int64")
    return d.astype("datetime64[D]").astype("datetime64[Y]").astype("int64") + 1970


def broker_days(t, offset_fn) -> np.ndarray:
    """The number of the broker's server day of UTC epoch seconds `t`: (t + offset(t) hours) // 86400; `offset_fn` maps a UTC datetime to the offset in hours."""
    import pandas as pd
    t = np.asarray(t, dtype="int64")
    if not len(t):
        return t
    off = np.fromiter((offset_fn(x.to_pydatetime()) for x in pd.to_datetime(t, unit="s")), dtype="int64", count=len(t))
    return (t + off * 3600) // 86400


def duka_daily(bars, offset_fn, min_hours: int = MIN_HOURS) -> tuple:
    """(day numbers, closes) of a Dukascopy hourly frame (time, close, traded): only TRADED hours count, a broker day needs at least `min_hours` of them, its close is the close of its last traded hour."""
    b = bars[bars["traded"]]
    t = b["time"].to_numpy(dtype="int64")
    c = b["close"].to_numpy(dtype="float64")
    if not len(t):
        return np.zeros(0, dtype="int64"), np.zeros(0)
    order = np.argsort(t, kind="stable")
    t, c = t[order], c[order]
    day = broker_days(t, offset_fn)
    cut = np.flatnonzero(np.diff(day)) + 1
    s = np.concatenate(([0], cut))
    e = np.concatenate((cut, [len(t)]))
    keep = (e - s) >= min_hours
    return day[s][keep], c[e - 1][keep]


def stitch(duka, robo, lookback: int = SEAM_LOOKBACK) -> tuple:
    """(series, info): the Dukascopy days BEFORE the first Robo day, multiplied by the Robo close of that day over the Dukascopy close of the same day (or of the last Dukascopy day up to `lookback` days before
    it), then the Robo series unchanged. Without a Robo series the Dukascopy series is returned as it is, without a Dukascopy series the Robo one; no Dukascopy close near the seam is an error (no silent splice)."""
    if robo is None or not len(robo.day):
        return duka, {"seam_day": None, "common_day": None, "ratio": None, "duka_kept": 0 if duka is None else len(duka.day)}
    if duka is None or not len(duka.day):
        return robo, {"seam_day": None, "common_day": None, "ratio": None, "duka_kept": 0}
    d_r = int(robo.day[0])
    k = int(np.searchsorted(duka.day, d_r, side="right")) - 1
    if k < 0 or d_r - int(duka.day[k]) > lookback:
        raise ValueError("no Dukascopy close within %d days up to the first Robo day %d of %s" % (lookback, d_r, robo.name))
    ratio = float(robo.close[0]) / float(duka.close[k])
    before = duka.day < d_r
    day = np.concatenate((duka.day[before], robo.day))
    close = np.concatenate((duka.close[before] * ratio, robo.close))
    return S.Series(robo.name, day, close), {"seam_day": d_r, "common_day": int(duka.day[k]), "ratio": ratio, "duka_kept": int(before.sum())}


# ---------------------------------------------------------------------------------------------------------------- the measured spread
def close_spread_years(bid, ask, offset_fn, min_hours: int = MIN_HOURS, zero_year: float = D.ZERO_YEAR) -> dict:
    """{year: {'bp': median full spread, in basis points of the BID close, of the LAST traded hour of the broker days of that year with at least `min_hours` common traded hours (None without such a day), 'days':
    how many days, 'zero_share': the share of the year's common traded hours with ASK equal to BID, 'informative': zero_share below `zero_year` and a median exists}}. The hours are those traded on BOTH sides,
    the years of the hours are UTC years, the year of a day is the calendar year of the broker's day."""
    import pandas as pd
    b = bid[bid["traded"]][["time", "close"]].rename(columns={"close": "bid"})
    a = ask[ask["traded"]][["time", "close"]].rename(columns={"close": "ask"})
    j = b.merge(a, on="time", how="inner").sort_values("time")
    if not len(j):
        return {}
    t = j["time"].to_numpy(dtype="int64")
    spr = (j["ask"] - j["bid"]).to_numpy(dtype="float64")
    bp = 1e4 * spr / j["bid"].to_numpy(dtype="float64")
    hour_year = np.asarray(pd.to_datetime(t, unit="s").year)
    day = broker_days(t, offset_fn)
    cut = np.flatnonzero(np.diff(day)) + 1
    s = np.concatenate(([0], cut))
    e = np.concatenate((cut, [len(t)]))
    keep = (e - s) >= min_hours
    last_bp, last_year = bp[e - 1][keep], year_of_days(day[s][keep])
    out = {}
    for y in sorted(set(int(v) for v in hour_year)):
        zs = float(np.mean(spr[hour_year == y] == 0))
        m = last_bp[last_year == y]
        med = float(np.median(m)) if len(m) else None
        out[y] = {"bp": med, "days": int(len(m)), "zero_share": zs, "informative": bool(zs < zero_year and med is not None)}
    return out


def fill_years(values: dict, years) -> dict:
    """{year: value} for every year in `years`: a year with a value keeps it, any other takes the value of the NEAREST year that has one (a tie goes to the earlier year); before the first it is the first, after the last the
    last. No value at all is an error."""
    ys = sorted(values)
    if not ys:
        raise ValueError("no year carries a spread")
    return {y: (values[y] if y in values else values[min(ys, key=lambda v: (abs(v - y), v))]) for y in years}


def hs_of_days(day, bp_by_year: dict) -> np.ndarray:
    """The half-spread as a fraction of the price on each day: the full spread in basis points of the day's calendar year, over 1e4, over 2."""
    yrs = year_of_days(day)
    out = np.zeros(len(yrs))
    for y in np.unique(yrs):
        out[yrs == y] = bp_by_year[int(y)] / 1e4 / 2.0
    return out


# ---------------------------------------------------------------------------------------------------------------- the inputs
def duka_market(mk: str, bid, ask, robo, offset_fn) -> dict:
    """One extended market: {'series': the stitched daily series, 'seam': the seam facts, 'years': close_spread_years, 'bp': the full spread by calendar year of every year of the series, 'duka_days': the days of the
    Dukascopy series before the stitch}."""
    ser = S.Series(mk, *duka_daily(bid, offset_fn))
    stitched, seam = stitch(ser, robo)
    yrs = close_spread_years(bid, ask, offset_fn)
    vals = {y: v["bp"] for y, v in yrs.items() if v["informative"]}
    need = sorted({int(y) for y in year_of_days(stitched.day)})
    return {"series": stitched, "seam": seam, "years": yrs, "bp": fill_years(vals, need), "duka_days": len(ser.day)}


def ext_books_for(mk: str, dm: dict, spec: dict) -> tuple:
    """(measured book, accepted book) of an extended market: the same swap (today's specification), the half-spread by the measured year or the accepted constant."""
    series = dm["series"]
    cl, cs = S.spec_carry(series, spec)
    return ({"hs": hs_of_days(series.day, dm["bp"]), "cl": cl, "cs": cs},
            {"hs": np.full(len(series.day), ACCEPTED_EXT[mk] / 1e4 / 2.0), "cl": cl, "cs": cs})


def build_inputs(old_uni: dict, ctx: dict, frames: dict, offset_fn) -> dict:
    """The three input sets, before the split at holes: 'old' = (old universe, old books) exactly as stage 1 builds them; 'acc' = the extended universe with the ACCEPTED spreads; 'meas' = the extended universe with the
    MEASURED ones. The currency pairs, silver and bitcoin are the very same objects in all three; the extended markets (those of `frames`) replace or join the old ones (a Robo series the old universe has for such
    a market is the one the Dukascopy part is stitched to; a market of the old universe that is not in `frames` stays as it was). 'info' keeps duka_market() of each."""
    old_books = S.build_books(old_uni, ctx["spreads"], ctx["census"], ctx["rates"])
    uni = dict(old_uni)
    b_meas = dict(old_books)
    b_acc = dict(old_books)
    info = {}
    for mk in DUKA_MARKETS:
        if mk not in frames:
            continue
        bid, ask = frames[mk]
        dm = duka_market(mk, bid, ask, old_uni.get(mk), offset_fn)
        spec = ctx["census"][CENSUS_EXT.get(mk, S.CENSUS_NAME.get(mk, mk))]
        uni[mk] = dm["series"]
        b_meas[mk], b_acc[mk] = ext_books_for(mk, dm, spec)
        info[mk] = dm
    return {"old": (old_uni, old_books), "acc": (uni, b_acc), "meas": (uni, b_meas), "info": info}


def split_inputs(inp: dict) -> dict:
    """{'old'|'acc'|'meas': (universe, books)} cut at the holes longer than S.MAX_GAP_DAYS (stage 1's own rule)."""
    return {k: S.split_markets(*inp[k]) for k in ("old", "acc", "meas")}


def load_frames(cache: str = D.CACHE, markets=DUKA_MARKETS) -> dict:
    """{market: (BID frame, ASK frame)} from the built parquet files of the Dukascopy bars."""
    import pandas as pd
    return {mk: (pd.read_parquet(os.path.join(cache, "bars", "%s_H1.parquet" % mk)), pd.read_parquet(os.path.join(cache, "bars", "%s_ASK_H1.parquet" % mk))) for mk in markets}


def raw_digests(cache: str = D.CACHE, markets=DUKA_MARKETS) -> dict:
    """{market: (first 12 hex of the raw digest of the BID months, of the ASK months)} from the meta files of the built bars; 'нет' for a missing file."""
    def one(name):
        try:
            with io.open(os.path.join(cache, "bars", name), encoding="utf-8") as f:
                return json.load(f)["raw_sha256"][:12]
        except (OSError, KeyError, ValueError):
            return "нет"
    return {mk: (one("%s_H1.meta.json" % mk), one("%s_ASK_H1.meta.json" % mk)) for mk in markets}


def active_counts(universe: dict, years=YEARS_SHOWN) -> dict:
    """{year: number of markets (by base name) that have at least ACTIVE_MIN closes before the 1st of January of that year and a close in it or later}: the markets a sleeve could hold in that year."""
    out = {}
    for y in years:
        d0 = S.to_day("%d-01-01" % y)
        names = set()
        for n, s in universe.items():
            if int(np.searchsorted(s.day, d0, side="left")) >= S.ACTIVE_MIN and len(s.day) and int(s.day[-1]) >= d0:
                names.add(S.base_name(n))
        out[y] = len(names)
    return out


# ---------------------------------------------------------------------------------------------------------------- the analysis
def analyse_full(uni: dict, books: dict, rates: dict, windows: list, registered: dict = None) -> dict:
    """Every number of stage 1 and 1b on one input set: {'s': S.analyse, 'c': C.analyse2}."""
    return {"s": S.analyse(uni, books, windows), "c": C.analyse2(uni, books, rates, windows, registered=registered)}


def quick_families(uni: dict, books: dict, rates: dict, windows: list) -> dict:
    """The set 'all' at cost x1 only: {'sums': {variant: summary}, 'fam': {family: verdict}} with the old instruments' own functions (the control arm needs nothing else)."""
    sums = {}
    for v in S.VARIANTS:
        sums[v] = S.variant_summary(S.sleeve(uni, books, v[0], v[1], 1.0), windows)
    for v in C.VARIANTS2:
        sums[v] = C.variant_summary2(C.sleeve2(uni, books, rates, v[0], v[1], 1.0), windows, v[0])
    fam = {f: S.family_verdict([sums[v] for v in S.VARIANTS if v[0] == f]) for f in S.FAMILIES}
    for f in C.FAMILIES2:
        fam[f] = C.family_verdict2([sums[v] for v in C.VARIANTS2 if C.FAMILY_OF[v[0]] == f])
    return {"sums": sums, "fam": fam}


def _fam_row(v: dict, five_state: bool) -> dict:
    """One family verdict in the common shape: the median share, the median worst-month mean, the word, the variants that passed of n."""
    word = v["verdict"] if five_state else ("да" if v["passes"] else "нет")
    return {"share": v["median_share"], "worst": v["median_worst"], "verdict": word, "passes": bool(v["passes"]), "n_pass": v["n_pass"], "n": v["n"]}


def family_table(an: dict, uname: str = "all", mult: float = 1.0) -> dict:
    """{family: {'share', 'worst', 'verdict', 'n_pass', 'n'}} of the five families from a full analysis (analyse_full) or from quick_families (uname and mult are then ignored)."""
    if "fam" in an:
        return {f: _fam_row(an["fam"][f], f in C.FAMILIES2) for f in FAMILIES_ALL}
    out = {f: _fam_row(an["s"]["family"][uname][mult][f], False) for f in S.FAMILIES}
    out.update({f: _fam_row(an["c"]["family"][uname][mult][f], True) for f in C.FAMILIES2})
    return out


def variant_sums(an: dict, mult: float = 1.0) -> dict:
    """{variant: summary} of the 15 variants, set 'all', from a full analysis or quick_families."""
    if "sums" in an:
        return dict(an["sums"])
    out = {v: an["s"]["cells"]["all"][mult][v]["sum"] for v in S.VARIANTS}
    out.update({v: an["c"]["cells"]["all"][mult][v]["sum"] for v in C.VARIANTS2})
    return out


def label_of(v: tuple) -> str:
    return C.LABEL[v] if v in C.LABEL else "%s-%d" % (v[0], v[1])


def _cmp(old: float, new: float) -> int:
    """+1 when the new ratio is above the old one, -1 when below, 0 when equal (an infinity equals an infinity of its sign and is above any finite number)."""
    return (new > old) - (new < old)


def pair_counts(old_sum: dict, new_sum: dict) -> tuple:
    """(won, lost, tied, n): over the windows that are usable in BOTH summaries, in how many the new ratio is above, below or equal to the old one."""
    c = [_cmp(ro["stats"]["ratio"], rn["stats"]["ratio"]) for ro, rn in zip(old_sum["rows"], new_sum["rows"]) if ro["usable"] and rn["usable"]]
    return c.count(1), c.count(-1), c.count(0), len(c)


def medians_of(summary: dict) -> dict:
    """The decomposed numbers of one variant over its usable windows: the median income a year (K), the median floor (K), the median ratio, the median position changes a year; None without a usable window."""
    use = [r["stats"] for r in summary["rows"] if r["usable"]]
    if not use:
        return {"income_yr": None, "floor": None, "ratio": None, "flips_yr": None}
    return {"income_yr": statistics.median(u["income_yr"] for u in use), "floor": statistics.median(u["floor"] for u in use),
            "ratio": statistics.median(u["ratio"] for u in use), "flips_yr": statistics.median(u["flips_yr"] for u in use)}


def active_days(universe: dict, a: int, b: int) -> dict:
    """{market (base name): the number of days of the window [a, b] on which a sleeve can hold it}: the closes of every piece from the 251st (index ACTIVE_MIN, where the weights of t577_sieve.weights begin) onwards;
    a market with no such day is not in the result."""
    out = {}
    for n, s in universe.items():
        lo, hi = int(np.searchsorted(s.day, a, side="left")), int(np.searchsorted(s.day, b, side="right"))
        k = max(0, hi - max(lo, S.ACTIVE_MIN))
        if k:
            out[S.base_name(n)] = out.get(S.base_name(n), 0) + k
    return out


def common_share(so: dict, sn: dict) -> tuple:
    """(share old, share new, n): the share of windows with a positive ratio among the windows usable in BOTH summaries, computed for each of the two (None, None, 0 without such a window): the like-for-like version of
    the share of positive windows, whose plain version divides by a different number of usable windows in the two runs."""
    po = pn = n = 0
    for ro, rn in zip(so["rows"], sn["rows"]):
        if ro["usable"] and rn["usable"]:
            n += 1
            po += ro["stats"]["ratio"] > 0
            pn += rn["stats"]["ratio"] > 0
    return ((po / n) if n else None), ((pn / n) if n else None), n


def common_family(sums_old: dict, sums_new: dict) -> dict:
    """{family: (median over its variants of the old share on the common windows, the same for the new, [common windows of each variant])}; a variant with no common window is left out (None, None, [] without any)."""
    out = {}
    for f in FAMILIES_ALL:
        vs = [v for v in VARIANTS_ALL if (v[0] == f if f in S.FAMILIES else C.FAMILY_OF.get(v[0]) == f)]
        rows = [common_share(sums_old[v], sums_new[v]) for v in vs]
        rows = [r for r in rows if r[2]]
        out[f] = ((statistics.median(r[0] for r in rows), statistics.median(r[1] for r in rows), [r[2] for r in rows]) if rows else (None, None, []))
    return out


def window_rows(old_sums: dict, new_sums: dict, windows: list, old_uni: dict, new_uni: dict) -> list:
    """One row per window: the markets that could be held (old, new: at least ACTIVE_WINDOW_DAYS days of holdable closes inside the window), the variants usable in it (old, new, of 15), the median ratio over the
    usable variants (old, new) and the paired count of the variants (the new ratio above, below, equal to the old one, over the variants usable in both)."""
    rows = []
    for i, (label, a, b) in enumerate(windows):
        def act(uni):
            return sum(1 for k in active_days(uni, a, b).values() if k >= ACTIVE_WINDOW_DAYS)
        ro = [old_sums[v]["rows"][i] for v in VARIANTS_ALL]
        rn = [new_sums[v]["rows"][i] for v in VARIANTS_ALL]
        uo = [r["stats"]["ratio"] for r in ro if r["usable"]]
        un = [r["stats"]["ratio"] for r in rn if r["usable"]]
        c = [_cmp(x["stats"]["ratio"], y["stats"]["ratio"]) for x, y in zip(ro, rn) if x["usable"] and y["usable"]]
        won, lost, tied = c.count(1), c.count(-1), c.count(0)
        rows.append({"label": label, "mk_old": act(old_uni), "mk_new": act(new_uni), "use_old": len(uo), "use_new": len(un), "med_old": statistics.median(uo) if uo else None,
                     "med_new": statistics.median(un) if un else None, "won": won, "lost": lost, "tied": tied})
    return rows


def class_table(uni: dict, books: dict, classes: dict = None) -> dict:
    """{class: {'n', 'variants', 'median_ratio', 'median_income_yr'}}: TSMOM (four variants) over the class period at cost x1, the variants held on at least USABLE_SHARE of the days; the same as the class table of
    t577_sieve.analyse, with the classes given."""
    classes = classes if classes is not None else S.CLASSES
    a_c, b_c = S.to_day(S.CLASS_PERIOD[0]), S.to_day(S.CLASS_PERIOD[1])
    out = {}
    for cname, members in classes.items():
        sub = {n: v for n, v in uni.items() if S.base_name(n) in members}
        if not sub:
            continue
        rows = []
        for L in S.TSMOM_L:
            st = S.window_stats(S.sleeve(sub, books, "TSMOM", L, 1.0), a_c, b_c)
            if st is not None and st["held"] >= S.USABLE_SHARE:
                rows.append(st)
        out[cname] = {"n": len({S.base_name(n) for n in sub}), "variants": len(rows), "median_ratio": statistics.median(r["ratio"] for r in rows) if rows else None,
                      "median_income_yr": statistics.median(r["income_yr"] for r in rows) if rows else None}
    return out


def regression(fam_old: dict, registered: dict = None) -> tuple:
    """({family: (registered, now, agree)}, all agree): the old family medians of the share of positive windows recomputed on the old inputs against the registered ones, to the two printed digits."""
    reg = dict(REGISTERED if registered is None else registered)
    rows = {f: (reg[f], fam_old[f]["share"], fam_old[f]["share"] is not None and "%.2f" % fam_old[f]["share"] == "%.2f" % reg[f]) for f in FAMILIES_ALL}
    return rows, all(r[2] for r in rows.values())


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if a == b:
        return True                                                      # also two infinities of one sign (a family median with a variant that is not judged)
    if math.isinf(a) or math.isinf(b):
        return False
    return abs(a - b) <= 1e-12 * max(1.0, abs(a), abs(b))


def identity_diffs(an_old: dict, an_new: dict) -> list:
    """What the extension cannot touch must be identical: the nine currency legs (the five families, all three multipliers) and CARRY on the set 'all' (it uses only the currency pairs). The list of the differences
    [(what, old, new)]; empty = identical."""
    out = []
    for mult in S.COST_MULTS:
        for f in S.FAMILIES:
            o, n = an_old["s"]["family"]["legs9"][mult][f], an_new["s"]["family"]["legs9"][mult][f]
            for key in ("median_share", "median_worst"):
                if not _same(o[key], n[key]):
                    out.append(("legs9 x%g %s %s" % (mult, f, key), o[key], n[key]))
        for f in C.FAMILIES2:
            o, n = an_old["c"]["family"]["legs9"][mult][f], an_new["c"]["family"]["legs9"][mult][f]
            for key in ("median_share", "median_worst"):
                if not _same(o[key], n[key]):
                    out.append(("legs9 x%g %s %s" % (mult, f, key), o[key], n[key]))
        o, n = an_old["c"]["family"]["all"][mult]["CARRY"], an_new["c"]["family"]["all"][mult]["CARRY"]
        for key in ("median_share", "median_worst"):
            if not _same(o[key], n[key]):
                out.append(("all x%g CARRY %s" % (mult, key), o[key], n[key]))
    return out


def judge_ext(old: dict, acc: dict, meas: dict, sums_meas: dict, cls_old: dict, cls_new: dict) -> dict:
    """predict_1011d (11.10 11:25, before the first count) against the numbers at x1 on the set 'all'; each item (hit, detail). old / acc / meas are family tables; sums_meas the 15 variant summaries of the extended arm
    with the measured spreads; cls_old / cls_new the class tables of stage 1's classes on the old and on the extended inputs."""
    yes = [f for f in FAMILIES_ALL if meas[f]["passes"]]                 # the rule of D4: a share of at least 0.60 AND a positive worst-month median; the word 'граница' is a pass only when that rule holds
    d2 = {f: (None if meas[f]["share"] is None or old[f]["share"] is None else meas[f]["share"] - old[f]["share"]) for f in FAMILIES_ALL}
    ok2 = all(d is not None and round(abs(d), 9) <= PRED_SHIFT for d in d2.values()) and all(meas[f]["share"] is not None and meas[f]["share"] < PRED_LOW for f in FAMILIES_ALL)
    d3 = {f: (None if meas[f]["share"] is None or acc[f]["share"] is None else meas[f]["share"] - acc[f]["share"]) for f in FAMILIES_ALL}
    ok3 = all(d is not None and round(abs(d), 9) <= PRED_COST for d in d3.values()) and all(meas[f]["verdict"] == acc[f]["verdict"] for f in FAMILIES_ALL)
    worst = {f: meas[f]["worst"] for f in FAMILIES_ALL}
    ok4 = all(w is not None and w > 0 for w in worst.values())
    solo = [label_of(v) for v in VARIANTS_ALL if sums_meas[v]["passes"]]
    d6 = {}
    for c in ("металлы", "нефть"):
        o, n = cls_old.get(c), cls_new.get(c)
        d6[c] = (None if (o is None or n is None or o["median_ratio"] is None or n["median_ratio"] is None) else (o["median_ratio"], n["median_ratio"]))
    ok6 = all(v is not None and round(abs(v[1] - v[0]), 9) <= PRED_CLASS for v in d6.values())
    return {"1": (not yes, yes), "2": (ok2, d2), "3": (ok3, d3), "4": (ok4, worst), "5": (not solo, solo), "6": (ok6, d6)}


def compute(spl: dict, rates: dict, windows: list, registered: dict = None) -> dict:
    """The whole numeric result of the run from the split inputs: the full analysis of the old and of the extended (measured) arm, the quick families of the control arm (extended history, accepted spreads), the class
    tables, the paired window rows, the checks. Nothing is printed here. `registered` replaces the registered medians of the regression control: ONLY for the mini-run on a slice of the windows and for the
    tests (the result then says so: 'reg_override'); the word "self" switches the control off for a mini-run."""
    uo, bo = spl["old"]
    ua, ba = spl["acc"]
    um, bm = spl["meas"]
    an_old = analyse_full(uo, bo, rates, windows)
    fam_old = family_table(an_old)
    if registered == "self":
        registered = {f: (fam_old[f]["share"] if fam_old[f]["share"] is not None else 0.0) for f in FAMILIES_ALL}
        reg_rows, _ = regression(fam_old, registered)
        reg_ok = True                                                    # a mini-run has no registered numbers: the control is switched off, and the report says so
    else:
        reg_rows, reg_ok = regression(fam_old, registered)
    res = {"reg": reg_rows, "reg_ok": reg_ok, "reg_override": registered is not None, "an_old": an_old, "fam_old": fam_old}
    if not reg_ok:
        return res
    an_meas = analyse_full(um, bm, rates, windows, registered={f: fam_old[f]["share"] for f in FAMILIES_ALL})
    acc = quick_families(ua, ba, rates, windows)
    sums_old, sums_meas, sums_acc = variant_sums(an_old), variant_sums(an_meas), variant_sums(acc)
    cls_old, cls_new = an_old["s"]["classes"], an_meas["s"]["classes"]
    fam_meas, fam_acc = family_table(an_meas), family_table(acc)
    res.update({"an_meas": an_meas, "acc": acc, "fam_meas": fam_meas, "fam_acc": fam_acc, "ident": identity_diffs(an_old, an_meas), "sums_old": sums_old, "sums_meas": sums_meas, "sums_acc": sums_acc,
                "cls_old": cls_old, "cls_new": cls_new, "cls_ext": class_table(um, bm, CLASSES_EXT), "cls_ext_old": class_table(uo, bo, CLASSES_EXT), "windows": window_rows(sums_old, sums_meas, windows, uo, um),
                "counts_old": active_counts(uo), "counts_new": active_counts(um), "common": common_family(sums_old, sums_meas)})
    res["judge"] = judge_ext(fam_old, fam_acc, fam_meas, sums_meas, cls_old, cls_new)
    return res


# ---------------------------------------------------------------------------------------------------------------- proofs
def module_proof(rel: str, hash_fn=None) -> tuple:
    """(unchanged, hash): whether the file `rel` is byte-identical to the one in HEAD (git hash-object against HEAD:rel); None for 'unchanged' when git gives no answer. `hash_fn(rel)` -> (mine, head) is injectable."""
    def default(r):
        try:
            mine = subprocess.run(["git", "hash-object", r], cwd=ROOT, capture_output=True, encoding="utf-8").stdout.strip()
            head = subprocess.run(["git", "rev-parse", "HEAD:" + r.replace(os.sep, "/")], cwd=ROOT, capture_output=True, encoding="utf-8").stdout.strip()
        except OSError:
            return "", ""
        return mine, head
    mine, head = (hash_fn or default)(rel)
    if not mine or not head:
        return None, mine
    return mine == head, mine


# ---------------------------------------------------------------------------------------------------------------- render
def _d(v, spec="%+.2f"):
    return "-" if v is None else (spec % (v + 0.0))


def _worst(v, spec="%+.2f") -> str:
    """A worst-month mean in percent of K; 'не судим' for minus infinity (a SEAS variant that is not judged enters the family median so)."""
    if v is not None and isinstance(v, float) and math.isinf(v):
        return "inf" if v == math.inf else "не судим"
    return S._pct(v, spec)


def _day(x) -> str:
    return "-" if x is None else (dt.date(1970, 1, 1) + dt.timedelta(days=int(x))).isoformat()


def _inputs_section(inp: dict, spl: dict, digests: dict) -> list:
    """Table 0: the extended markets and their facts."""
    head = ["рынок", "источник", "с", "по", "дней", "дней Dukascopy (всего / в ряду)", "шов (день, масштаб)", "спред б.п. (первый..последний год)", "лет с данными из N", "куски после разреза: старт (дней) -> можно держать с .. по", "сырьё BID/ASK"]
    rows = []
    for mk in DUKA_MARKETS:
        dm = inp["info"].get(mk)
        if dm is None:
            continue
        s, seam = dm["series"], dm["seam"]
        yrs = dm["years"]
        inf = [y for y, v in yrs.items() if v["informative"]]
        bp = dm["bp"]
        first, last = min(bp), max(bp)
        pieces = sorted((int(sr.day[0]), len(sr.day), int(sr.day[S.ACTIVE_MIN]), int(sr.day[-1])) for n, sr in spl["meas"][0].items() if S.base_name(n) == mk)
        rows.append([mk, "Dukascopy + Robo" if seam["seam_day"] is not None else "Dukascopy", _day(s.day[0]), _day(s.day[-1]), len(s.day), "%d / %d" % (dm["duka_days"], seam["duka_kept"] if seam["seam_day"] is not None else dm["duka_days"]),
                     ("%s, x%.4f" % (_day(seam["seam_day"]), seam["ratio"])) if seam["seam_day"] is not None else "-",
                     "%.2f (%d)..%.2f (%d)" % (bp[first], first, bp[last], last), "%d из %d" % (len(inf), len(yrs)), "; ".join("%s (%d) -> %s..%s" % (_day(d0), n, _day(a1), _day(a2)) for d0, n, a1, a2 in pieces) or "-", "%s/%s" % digests.get(mk, ("нет", "нет"))])
    L = ["0. ВХОДЫ: ВОСЕМЬ РЯДОВ DUKASCOPY (сутки по серверному времени брокера, не менее 6 торговых часов; шов с рядом Robo умножением на отношение закрытий; спред - медиана последнего торгового часа суток по годам с данными)"]
    L += C._grid(head, rows)
    cnt_o, cnt_n = active_counts(spl["old"][0]), active_counts(spl["meas"][0])
    L += ["", "   рынков, которые можно держать с 1 января года (250 закрытий позади): " + "; ".join("%d: %d -> %d" % (y, cnt_o[y], cnt_n[y]) for y in YEARS_SHOWN) + "  (было -> стало)"]
    return L


def render_ext(res: dict, windows: list, inp: dict, spl: dict, now: str, proofs: dict, digests: dict, raw: dict) -> str:
    """The report. Without a passed regression control only the control is printed and the extended numbers are not (D5)."""
    from provenance import stamp
    L = ["T-577 / ЭТАП 1 И 1Б НА УДЛИНЁННОЙ ИСТОРИИ: ПОВТОР СИТА НА СВЕЧАХ DUKASCOPY (scripts/t577_ext.py --report, %s)" % now,
         stamp(profile="нет (дневные закрытия, таблица ставок и измеренные спреды, прогонов движка не было)",
               units={"рынков в расширенном наборе": len({S.base_name(n) for n in spl["meas"][0]}), "вариантов": len(VARIANTS_ALL), "окон T-531": len(windows), "множителей издержек": len(S.COST_MULTS)},
               window="%s..%s" % (_day(min(int(s.day[0]) for s in spl["meas"][0].values())), _day(max(int(s.day[-1]) for s in spl["meas"][0].values()))), source="часовые свечи Dukascopy BID и ASK D:/Nevod_duka_bars, ряды Робо прежних приборов, docs/data/cb_policy_rates.csv, docs/reports/T531_rolling_floor.txt"),
         "",
         "ВОПРОС: меняется ли ответ 'нет' для пяти семейств (знак доходности, пробой канала, поперечный импульс, перенос ставки, сезонность месяца), когда нефть, индексы и золото берутся с их полной доступной истории и с",
         "ИЗМЕРЕННЫМ спредом? Определения и числовое предсказание записаны до счёта (docs/tasks.yaml T-577 note_1011e и predict_1011d); сито, окна, мера и правило семейства - прежние, приборы t577_sieve.py и t577_carry_seas.py не тронуты.",
         "Единица - K = 1 счёт; проценты ниже - проценты K. 'Да' здесь - только допуск на этап 2, который без слова оператора не запускается; лучший вариант не называется.", ""]
    L += _inputs_section(inp, spl, raw)
    L += ["", "1. РЕГРЕССИЯ: ТЕ ЖЕ КОД И ОКНА НА ПРЕЖНИХ ВХОДАХ ДОЛЖНЫ ДАТЬ ПРЕЖНИЕ МЕДИАНЫ (набор 'все', издержки x1; до двух знаков)" + ("  [МИНИ-ПРОГОН: записанные числа заменены, это не контроль]" if res.get("reg_override") else ""),
          "   семейство   записано  сейчас  совпало"]
    for f in FAMILIES_ALL:
        r, n, ok = res["reg"][f]
        L.append("   %-10s  %8.2f  %6s  %s" % (f, r, S._f(n), "да" if ok else "НЕТ"))
    if not res["reg_ok"]:
        L += ["", "СЧЁТ НА УДЛИНЁННОЙ ИСТОРИИ НЕ ПУБЛИКУЕТСЯ: прежние медианы не воспроизвелись (кэш, ряды или код изменились с 09.10). Сначала найти, что изменилось, потом повторять."]
        return "\n".join(L) + "\n"
    ident = res["ident"]
    L += ["", "1б. ЧТО УДЛИНЕНИЕ НЕ МОЖЕТ ТРОНУТЬ: девять валютных ног (все пять семейств, множители 1, 2, 3) и перенос ставки на наборе 'все' (только валютные пары): " + ("ИДЕНТИЧНО, расхождений нет." if not ident else "РАСХОЖДЕНИЯ (%d): " % len(ident) + "; ".join("%s %s -> %s" % (w, S._f(o, "%.4f"), S._f(n, "%.4f")) for w, o, n in ident[:6]))]
    fo, fm, fa = res["fam_old"], res["fam_meas"], res["fam_acc"]
    L += ["", "2. СЕМЕЙСТВА НА НАБОРЕ 'ВСЕ' (медиана по вариантам): ПРЕЖНИЕ ВХОДЫ -> УДЛИНЁННАЯ ИСТОРИЯ С ИЗМЕРЕННЫМ СПРЕДОМ, МНОЖИТЕЛИ ИЗДЕРЖЕК 1, 2, 3"]
    rows = []
    for mult in S.COST_MULTS:
        t_old, t_new = family_table(res["an_old"], "all", mult), family_table(res["an_meas"], "all", mult)
        for f in FAMILIES_ALL:
            o, n = t_old[f], t_new[f]
            wspec = "%+.4f" if f in C.FAMILIES2 else "%+.2f"
            rows.append(["x%g" % mult, f, S._f(o["share"], "%.3f"), S._f(n["share"], "%.3f"), _d(None if o["share"] is None or n["share"] is None else n["share"] - o["share"], "%+.3f"), _worst(o["worst"], wspec), _worst(n["worst"], wspec),
                         "%d из %d" % (o["n_pass"], o["n"]), "%d из %d" % (n["n_pass"], n["n"]), o["verdict"], n["verdict"]])
    L += C._grid(["множитель", "семейство", "доля окон >0 было", "стало", "сдвиг", "худшие месяцы было", "стало", "вариантов прошло было", "стало", "вердикт было", "стало"], rows)
    L += ["", "2б. ТЕ ЖЕ СЕМЕЙСТВА НА ОБЩИХ ОКНАХ: доля окон с положительным отношением, посчитанная только по окнам, пригодным у варианта В ОБОИХ прогонах (в таблице 2 делитель разный: у поперечного импульса пригодных окон стало больше), x1"]
    rows = [[f, S._f(c[0], "%.3f"), S._f(c[1], "%.3f"), _d(None if c[0] is None else c[1] - c[0], "%+.3f"), ", ".join(str(k) for k in c[2]) or "-"] for f, c in ((f, res["common"][f]) for f in FAMILIES_ALL)]
    L += C._grid(["семейство", "было", "стало", "сдвиг", "общих окон по вариантам"], rows)
    L += ["", "2в. ТЕ ЖЕ СЕМЕЙСТВА НА ДЕВЯТИ ВАЛЮТНЫХ НОГАХ (контроль: должно совпасть с таблицей прежнего отчёта), издержки x1"]
    rows = []
    for f in S.FAMILIES:
        n = res["an_meas"]["s"]["family"]["legs9"][1.0][f]
        rows.append([f, S._f(n["median_share"], "%.3f"), _worst(n["median_worst"], "%+.2f"), "ДА" if n["passes"] else "нет"])
    for f in C.FAMILIES2:
        n = res["an_meas"]["c"]["family"]["legs9"][1.0][f]
        rows.append([f, S._f(n["median_share"], "%.3f"), _worst(n["median_worst"], "%+.4f"), n["verdict"]])
    L += C._grid(["семейство", "доля окон >0", "худшие месяцы", "вердикт"], rows)
    L += ["", "3. ВАРИАНТЫ НА НАБОРЕ 'ВСЕ', ИЗДЕРЖКИ x1: ДОХОД И ПОЛ ПО ОТДЕЛЬНОСТИ (медианы по окнам, пригодным у варианта), СМЕНЫ ПОЗИЦИИ, ПАРНЫЙ СЧЁТ ПО ОКНАМ (стало против было: выиграно / проиграно / равно)"]
    rows = []
    for v in VARIANTS_ALL:
        so, sn = res["sums_old"][v], res["sums_meas"][v]
        mo, mn = medians_of(so), medians_of(sn)
        won, lost, tied, n = pair_counts(so, sn)
        rows.append([label_of(v), "%d -> %d" % (so["usable"], sn["usable"]), "%s -> %s" % (S._f(so["share_pos"]), S._f(sn["share_pos"])), "%s -> %s" % (S._f(mo["ratio"]), S._f(mn["ratio"])),
                     "%s -> %s" % (S._pct(mo["income_yr"]), S._pct(mn["income_yr"])), "%s -> %s" % (S._pct(mo["floor"], "%.1f"), S._pct(mn["floor"], "%.1f")),
                     "%s -> %s" % (S._f(mo["flips_yr"], "%.0f"), S._f(mn["flips_yr"], "%.0f")), "%s -> %s" % (_worst(so["worst_mean"]), _worst(sn["worst_mean"])),
                     "%d / %d / %d" % (won, lost, tied), "%s -> %s" % ("да" if so["passes"] else "нет", "да" if sn["passes"] else "нет")])
    L += C._grid(["вариант", "пригодных окон", "доля окон >0", "медиана отношения", "доход в год", "пол", "смен в год", "худшие месяцы", "выиграно / проиграно / равно", "проходит"], rows)
    L += ["", "4. ПО ОКНАМ T-531: СКОЛЬКО РЫНКОВ МОГЛИ ДЕРЖАТЬ (не менее %d дней в окне, когда рынок можно держать), СКОЛЬКО ИЗ 15 ВАРИАНТОВ ПРИГОДНО И КАКОВА МЕДИАНА ОТНОШЕНИЯ (было -> стало; парный счёт по вариантам, пригодным в обоих)" % ACTIVE_WINDOW_DAYS]
    rows = [[w["label"], "%d -> %d" % (w["mk_old"], w["mk_new"]), "%d -> %d" % (w["use_old"], w["use_new"]), "%s -> %s" % (S._f(w["med_old"]), S._f(w["med_new"])), "%d / %d / %d" % (w["won"], w["lost"], w["tied"])] for w in res["windows"]]
    L += C._grid(["окно", "рынков", "вариантов пригодно", "медиана отношения", "выиграно / проиграно / равно"], rows)
    L += ["", "5. ЧТО СДВИНУЛО МЕДИАНУ ДОЛИ ОКОН: ИСТОРИЯ ИЛИ ИЗДЕРЖКИ (набор 'все', x1): ПРЕЖНИЕ ВХОДЫ -> УДЛИНЁННАЯ ИСТОРИЯ С ПРИНЯТЫМИ СПРЕДАМИ -> ТА ЖЕ ИСТОРИЯ С ИЗМЕРЕННЫМИ"]
    rows = [[f, S._f(fo[f]["share"], "%.3f"), S._f(fa[f]["share"], "%.3f"), S._f(fm[f]["share"], "%.3f"), _d(None if fo[f]["share"] is None or fa[f]["share"] is None else fa[f]["share"] - fo[f]["share"], "%+.3f"),
             _d(None if fa[f]["share"] is None or fm[f]["share"] is None else fm[f]["share"] - fa[f]["share"], "%+.3f"), "%s -> %s -> %s" % (fo[f]["verdict"], fa[f]["verdict"], fm[f]["verdict"])] for f in FAMILIES_ALL]
    L += C._grid(["семейство", "прежние входы", "история, принятые спреды", "история, измеренные спреды", "сдвиг от истории", "сдвиг от издержек", "вердикт"], rows)
    L += ["   (принятые спреды четырёх новых рынков - WTI, JP225, US30, USTEC - выбор при реализации, не число регистрации; сдвиг от истории здесь включает и разное число пригодных окон, см. таблицу 2б)"]
    L += ["", "6. ПО КЛАССАМ РЫНКОВ: TSMOM (4 варианта), отрезок %s..%s, x1: КЛАССЫ СТАРОГО ПРИБОРА НА ПРЕЖНИХ ВХОДАХ -> НА УДЛИНЁННЫХ; НОВЫЕ КЛАССЫ С НОВЫМИ РЫНКАМИ" % S.CLASS_PERIOD]
    rows = []
    for cname in S.CLASSES:
        o, n = res["cls_old"].get(cname), res["cls_new"].get(cname)
        rows.append([cname, "%s -> %s" % (o["n"] if o else "-", n["n"] if n else "-"), "%s -> %s" % (o["variants"] if o else "-", n["variants"] if n else "-"),
                     "%s -> %s" % (S._f(o["median_ratio"]) if o else "-", S._f(n["median_ratio"]) if n else "-"), "%s -> %s" % (S._pct(o["median_income_yr"]) if o else "-", S._pct(n["median_income_yr"]) if n else "-")])
    L += C._grid(["класс", "рынков", "вариантов пригодно", "медианное отношение", "медианный доход в год"], rows)
    L += ["", "   с новыми рынками и золотом отдельным классом (индексы: DE40, US500, US30, USTEC, JP225; нефть: BRENT, WTI; золото: XAUUSD), прежние входы -> удлинённые:"]
    rows = []
    for cname in CLASSES_EXT:
        o, n = res["cls_ext_old"].get(cname), res["cls_ext"].get(cname)
        rows.append([cname, "%s -> %s" % (o["n"] if o else "-", n["n"] if n else "-"), "%s -> %s" % (o["variants"] if o else "-", n["variants"] if n else "-"),
                     "%s -> %s" % (S._f(o["median_ratio"]) if o else "-", S._f(n["median_ratio"]) if n else "-"), "%s -> %s" % (S._pct(o["median_income_yr"]) if o else "-", S._pct(n["median_income_yr"]) if n else "-")])
    L += C._grid(["класс", "рынков", "вариантов пригодно", "медианное отношение", "медианный доход в год"], rows)
    J = res["judge"]
    yes = lambda t: "СБЫЛОСЬ" if t else "ПРОМАХ"                                         # noqa: E731
    L += ["", "7. ПРЕДСКАЗАНИЕ predict_1011d (записано 11.10 11:25 до счёта), ПУНКТЫ (набор 'все', измеренные спреды, x1)",
          "   (1) ни одно из пяти семейств не проходит (ждал 85%%): %s (проходят: %s%s)" % (yes(J["1"][0]), ", ".join(J["1"][1]) or "ни одно", ("; слово 'граница' у: %s" % ", ".join(f for f in FAMILIES_ALL if fm[f]["verdict"] == "граница")) if any(fm[f]["verdict"] == "граница" for f in FAMILIES_ALL) else ""),
          "   (2) медиана доли окон каждого семейства сдвигается не более чем на %.2f и все пять остаются ниже %.2f (ждал 75%%): %s (сдвиги: %s)" % (PRED_SHIFT, PRED_LOW, yes(J["2"][0]), "; ".join("%s %s" % (f, _d(d, "%+.3f")) for f, d in J["2"][1].items())),
          "   (3) замена принятых спредов измеренными на удлинённой истории меняет медиану доли каждого семейства не более чем на %.2f и вердикт не меняет (ждал 85%%; принятые спреды четырёх новых рынков - выбор при реализации): %s (сдвиги: %s)" % (PRED_COST, yes(J["3"][0]), "; ".join("%s %s" % (f, _d(d, "%+.3f")) for f, d in J["3"][1].items())),
          "   (4) медиана среднего P&L в худшие месяцы положительна у всех пяти семейств (ждал 80%%): %s (%s)" % (yes(J["4"][0]), "; ".join("%s %s" % (f, _worst(w, "%+.4f" if f in C.FAMILIES2 else "%+.2f")) for f, w in J["4"][1].items())),
          "   (5) ни один из 15 вариантов не проходит сам по себе (событие 'хотя бы один проходит' ждал с вероятностью 15%%, то есть это ждал на 85%%): %s (проходят: %s); это не вердикт семейства и не 'ответ да'" % (yes(J["5"][0]), ", ".join(J["5"][1]) or "ни один"),
          "   (6) медианное отношение золота и нефти (TSMOM, %s..%s) остаётся в пределах %.1f от прежнего: %s (по классам старого прибора: %s; золота отдельным классом на прежних входах нет - оно начиналось 2022-05 и держалось меньше 80%% дней отрезка, поэтому читается класс 'металлы' = серебро и золото;" % (S.CLASS_PERIOD + (PRED_CLASS, yes(J["6"][0]), "; ".join("%s %s -> %s" % (c, S._f(v[0]), S._f(v[1])) if v else "%s нет числа" % c for c, v in J["6"][1].items()))),
          "       условие 'меняются только издержки' неверно для металлов: на удлинённой истории золото добавилось и в 2018-2022)"]
    po = proofs
    L += ["", "ЧИТАТЬ ТАК. Отношение листа (доход в год / пол) сопоставимо с отношением сетки только по смыслу меры. Вердикт варианта - по двум условиям (60% окон с положительным отношением и положительный средний P&L в худшие месяцы",
          "сетки), семейства - по медиане его вариантов; в таблице 3 'выиграно / проиграно / равно' - это парный счёт по окнам, пригодным в обоих прогонах (стало против было); доход и пол стоят порознь, смены позиции - в каждой строке.",
          "Доказательство 'приборы не тронуты': " + "; ".join("%s %s" % (os.path.basename(m), "без изменений против HEAD" if po[m][0] else ("ИЗМЕНЁН против HEAD" if po[m][0] is False else "git не ответил")) for m in MODULES) + ".",
          "Входы: " + ", ".join("%s %s" % (k, v) for k, v in sorted(digests.items())) + ".",
          "ГРАНИЦА КОРПУСА: независимых кусков истории около четырёх-пяти (удлинение даёт золоту эпоху с 2004 года, а нефти и индексам рынки, пригодные к торговле, с 2012-2014: первые 250 закрытий куска ряда уходят на разгон, а Brent и индексы 2011-2013 фид отдаёт с дырами, и куски режутся), валюты общие;",
          "золото, нефть и три индекса склеены из двух источников (Dukascopy до шва, ряд Robo после; обе стороны шва считаны по серверным суткам), у Dukascopy свой спред, у Robo другой: у валют Robo был уже в 2.3-6 раз, поэтому измеренный спред - оценка сверху;",
          "нефть двух поставщиков склеена контрактами по-разному; WTI, JP225, US30 и USTEC кончаются 2022-06 (дневных баров Robo на диске нет); в 2011-2012 у пяти рядов ASK равен BID в половине часов и более, их спред взят у ближайшего года с данными",
          "(при равных расстояниях - у более раннего: выбор при реализации); час закрытия суток - последний торговый час серверных суток, не закрытие биржи. ВЫБОР ПРИ РЕАЛИЗАЦИИ, НЕ В РЕГИСТРАЦИИ: принятые спреды четырёх новых рынков в контрольном плече (WTI 6, JP225 1.5, US30 1.5, USTEC 1.5 б.п.),",
          "по ним считаются средний столбец таблицы 5, оба сдвига в ней и пункт (3); рынок считается пригодным в окне при не менее чем %d днях в нём, когда его можно держать." % ACTIVE_WINDOW_DAYS,
          "ДОЛГ T-577: своп не-валют сегодняшний на все годы (истории ставок нет); спред Robo по этим рынкам не измерен; пересчёт доходности кроссов в доллары счёта не делается; этап 2 (тики, настоящие спред и своп) - только по новому слову оператора."]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------------------------------------------------------- the run
def run(write: bool = True, inputs_only: bool = False, inp: dict = None, rates: dict = None, windows: list = None, out_path: str = None, hash_fn=None, digests_fn=None, raw: dict = None, now: str = None,
        registered: dict = None):
    """(text, written). Everything is injectable for the tests; the defaults read the caches and the reports (stage 1's own loaders, the built Dukascopy bars). `registered` is for the mini-run only (see compute)."""
    if inp is None:
        from fetch_dukascopy_ticks import broker_offset_hours
        ctx = S.load_context()
        inp = build_inputs(S.build_universe(), ctx, load_frames(), broker_offset_hours)
        rates = ctx["rates"]
    if rates is None:
        rates = S.load_context()["rates"]
    if windows is None:
        windows = S.load_windows(S.SRC["windows"])
    spl = split_inputs(inp)
    raw = raw if raw is not None else raw_digests()
    now = now or dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    if inputs_only:
        text = "\n".join(_inputs_section(inp, spl, raw)) + "\n"
        return text, False
    res = compute(spl, rates, windows, registered)
    text = render_ext(res, windows, inp, spl, now, {m: module_proof(m, hash_fn) for m in MODULES}, (digests_fn or C.input_digests)(), raw)
    if write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text, write


# ---------------------------------------------------------------------------------------------------------------- self-test
def _ts(y: int, m: int, d: int, h: int = 0) -> int:
    return int(dt.datetime(y, m, d, h, tzinfo=dt.timezone.utc).timestamp())


def _frame(rows):
    import pandas as pd
    return pd.DataFrame({"time": pd.Series([int(r[0]) for r in rows], dtype="int64"), "close": pd.Series([float(r[1]) for r in rows], dtype="float64"), "traded": pd.Series([bool(r[2]) for r in rows], dtype="bool")})


def _duka_pair(first_day: int, n: int, seed: int, bp, level: float = 50.0):
    """(BID frame, ASK frame) of n broker days (offset 0: the UTC days) from first_day, ten traded hours (08..17) a day, one close a day for all its hours (a trending walk), the ASK close = the BID close
    plus `bp` basis points; `bp` may be a function of the day number."""
    import pandas as pd
    px = level * S._trend_walk(n, seed) / 100.0
    days = first_day + np.arange(n)
    t = np.array([(first_day + k) * 86400 + h * 3600 for k in range(n) for h in range(8, 18)], dtype="int64")
    c = np.repeat(px, 10)
    b = np.array([bp(int(d)) if callable(bp) else bp for d in np.repeat(days, 10)], dtype="float64")
    return pd.DataFrame({"time": t, "close": c, "traded": True}), pd.DataFrame({"time": t, "close": c * (1.0 + b / 1e4), "traded": True})


def _fixture() -> dict:
    """A small synthetic world: the nine currency legs, a Robo Brent and a Robo DAX in the 'old' universe; the Dukascopy frames of Brent and DAX (the days before their Robo series; 10 and 3 bp), of WTI (alone; zero spread
    in 2016, 8 bp after) and of Nikkei (alone; 5 bp); the census, the spreads and the rates the books need; three windows."""
    d0 = 17000                                                                   # 2016-07-18
    old = {}
    for i, p in enumerate(S.LEGS9):
        old[p] = S.Series(p, d0 + np.arange(900), S._trend_walk(900, 10 + i, block=60 + 7 * i) if i % 2 == 0 else S._wave(900, 10 + i))
    old["BRENT"] = S.Series("BRENT", 17300 + np.arange(600), 80.0 * S._trend_walk(600, 77) / 100.0)
    old["DE40"] = S.Series("DE40", 17400 + np.arange(500), 120.0 * S._trend_walk(500, 78) / 100.0)
    fx = {"trade_tick_size": 0.00001, "swap_long": -3.0, "swap_short": 1.0, "swap_mode": 5}
    oil = {"swap_mode": 5, "swap_long": -6.0, "swap_short": -3.0, "trade_tick_size": 0.01}
    census = dict({p: fx for p in S.LEGS9}, BRENT=oil, WTI=oil)
    census[".DE40Cash"] = {"swap_mode": 5, "swap_long": -7.2, "swap_short": -1.8, "trade_tick_size": 0.1}
    census[".JP225Cash"] = {"swap_mode": 5, "swap_long": -9.0, "swap_short": -2.0, "trade_tick_size": 0.1}
    ctx = {"spreads": {p: {"median_pips": 0.3} for p in S.LEGS9}, "census": census, "rates": C._fx_rates()}
    frames = {"BRENT": _duka_pair(17150, 160, 5, 10.0), "WTI": _duka_pair(17150, 450, 6, lambda d: 0.0 if d < 17167 else 8.0, 60.0),
              "DE40": _duka_pair(17250, 170, 7, 3.0, 110.0), "JP225": _duka_pair(17200, 400, 8, 5.0, 90.0)}
    return {"old": old, "ctx": ctx, "frames": frames, "rates": C._fx_rates(), "windows": [("w1", 17300, 17664), ("w2", 17450, 17814), ("w3", 17535, 17899)]}


def _fam_stub(shares: dict, worst: dict, verdicts: dict = None, passes: dict = None) -> dict:
    return {f: {"share": shares[f], "worst": worst[f], "verdict": (verdicts or {}).get(f, "нет"), "passes": (passes or {}).get(f, False), "n_pass": 0, "n": 3} for f in FAMILIES_ALL}


def _sum_stub(ratios: list, usable: list = None, passes: bool = False) -> dict:
    """A variant summary with one window per ratio: usable by default, the stats the tables read."""
    usable = usable if usable is not None else [True] * len(ratios)
    rows = [{"label": "w%d" % i, "usable": u, "stats": {"ratio": r, "income_yr": 0.01 * (i + 1), "floor": 0.1 * (i + 2), "flips_yr": 10.0 * (i + 1)}} for i, (r, u) in enumerate(zip(ratios, usable))]
    return {"rows": rows, "usable": sum(usable), "share_pos": None, "median_ratio": None, "worst_mean": None, "passes": passes}


#: The stub analyses of the wiring and render tests: every arm has its own numbers, so that a swapped argument or a swapped column shows. The numbers the tests expect are written out next to the stubs.
ARM_OFF = {"old": 0.10, "acc": 0.25, "meas": 0.40}
RAT = {"old": [0.10, -0.10, 0.20], "acc": [0.15, 0.25, -0.35], "meas": [0.10, 0.20, -0.10]}


def _stub_share(arm: str, f: str, mi: int = 0) -> float:
    """The median share of a family at multiplier index mi: CARRY does not depend on the arm (it uses only the currency pairs), the others start at 0.10 (old), 0.25 (accepted), 0.40 (measured)."""
    return (0.05 if f == "CARRY" else ARM_OFF[arm]) + 0.01 * FAMILIES_ALL.index(f) + 0.001 * mi


def _stub_worst(arm: str, f: str) -> float:
    fi = FAMILIES_ALL.index(f)
    if arm == "meas" and f == "SEAS":
        return -0.0025
    return 0.0005 * (fi + 1) if f == "CARRY" else (0.001 if arm == "old" else (0.0015 if arm == "acc" else 0.002)) * (fi + 1)


def _stub_sum(arm: str, vi: int, mi: int = 0) -> dict:
    """A variant summary of three windows. The ratios depend on the arm (the measured arm rotates with the variant number, so that the paired counts differ from variant to variant); the third window of the measured
    arm is not usable for odd variants; income, floor and position changes depend on the arm and the variant."""
    base = RAT[arm]
    k = vi % 3
    ratios = base[k:] + base[:k] if arm == "meas" else list(base)
    usable = [True, True, not (arm == "meas" and vi % 2 == 1)]
    rows = [{"label": "w%d" % i, "usable": u, "stats": {"ratio": r, "income_yr": ARM_OFF[arm] / 10.0 * (i + 1) + 0.001 * vi, "floor": ARM_OFF[arm] / 5.0 + 0.01 * i + 0.001 * vi,
                                                         "flips_yr": 10.0 * (vi + 1) + (5.0 if arm == "meas" else 0.0)}} for i, (r, u) in enumerate(zip(ratios, usable))]
    return {"rows": rows, "usable": sum(usable), "share_pos": ARM_OFF[arm] + 0.01 * vi + 0.001 * mi, "median_ratio": 0.0, "worst_mean": (0.002 if arm == "meas" else 0.001) * (vi + 1), "passes": arm == "meas" and vi == 4}


def _stub_fam(arm: str, f: str, uname: str, mi: int) -> dict:
    fi = FAMILIES_ALL.index(f)
    d = {"median_share": (0.05 + 0.01 * fi + 0.001 * mi) if uname == "legs9" else _stub_share(arm, f, mi),
         "median_worst": 0.0005 * (fi + 1) if uname == "legs9" else _stub_worst(arm, f), "passes": False, "n_pass": fi % 2, "n": 3 + fi % 2}
    if f in C.FAMILIES2:
        d["verdict"] = "граница" if (arm == "meas" and f == "SEAS" and uname == "all") else "нет"
    return d


def _stub_an(arm: str) -> dict:
    """The shape of analyse_full for the arm 'old' or 'meas': the family tables of both sets at the three multipliers, the cells of the 15 variants, the class table of stage 1."""
    fam_s = {u: {m: {f: _stub_fam(arm, f, u, mi) for f in S.FAMILIES} for mi, m in enumerate(S.COST_MULTS)} for u in ("legs9", "all")}
    fam_c = {u: {m: {f: _stub_fam(arm, f, u, mi) for f in C.FAMILIES2} for mi, m in enumerate(S.COST_MULTS)} for u in ("legs9", "all")}
    cells_s = {"all": {m: {v: {"sum": _stub_sum(arm, vi, mi)} for vi, v in enumerate(S.VARIANTS)} for mi, m in enumerate(S.COST_MULTS)}}
    cells_c = {"all": {m: {v: {"sum": _stub_sum(arm, len(S.VARIANTS) + vi, mi)} for vi, v in enumerate(C.VARIANTS2)} for mi, m in enumerate(S.COST_MULTS)}}
    classes = {name: {"n": 2 + i, "variants": 4, "median_ratio": 0.1 * (i + 1) + ARM_OFF[arm], "median_income_yr": 0.01 * (i + 1) + ARM_OFF[arm] / 10.0} for i, name in enumerate(S.CLASSES)}
    return {"s": {"family": fam_s, "cells": cells_s, "classes": classes}, "c": {"family": fam_c, "cells": cells_c}}


def _stub_quick() -> dict:
    """The shape of quick_families for the accepted-spread arm."""
    sums = {v: _stub_sum("acc", vi) for vi, v in enumerate(VARIANTS_ALL)}
    fam = {}
    for f in FAMILIES_ALL:
        d = {"median_share": _stub_share("acc", f), "median_worst": _stub_worst("acc", f), "passes": False, "n_pass": 0, "n": 3}
        if f in C.FAMILIES2:
            d["verdict"] = "нет"
        fam[f] = d
    return {"sums": sums, "fam": fam}


def self_test() -> int:
    import re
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

    off0, off2 = (lambda d: 0), (lambda d: 2)
    # ---- the registered definitions are pinned
    check(MIN_HOURS == 6 and SEAM_LOOKBACK == 5 and D.ZERO_YEAR == 0.5 and S.MAX_GAP_DAYS == 10, "registered: a broker day needs 6 traded hours, the seam looks back 5 days, a year with half of the hours at zero spread carries nothing, holes over 10 days cut a series")
    check(DUKA_MARKETS == ("BRENT", "WTI", "DE40", "JP225", "US30", "US500", "USTEC", "XAUUSD"), "registered: the eight Dukascopy markets")
    check(CENSUS_EXT == {"WTI": "WTI", "JP225": ".JP225Cash", "US30": ".US30Cash", "USTEC": ".USTECHCash"}, "registered: the census names of the four new markets")
    check(ACCEPTED_EXT == {"DE40": 1.5, "US500": 1.5, "XAUUSD": 2.0, "BRENT": 6.0, "BTCUSD": 8.0, "XAGUSD": 12.0, "WTI": 6.0, "JP225": 1.5, "US30": 1.5, "USTEC": 1.5},
          "the accepted spreads of stage 1 (registered) and the same assumption by kind for the four new markets (an implementation choice, named so in the report)")
    check(REGISTERED == {"TSMOM": 0.02, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05} and FAMILIES_ALL == ("TSMOM", "DONCHIAN", "CSM", "CARRY", "SEAS") and len(VARIANTS_ALL) == 15,
          "registered: the old family medians of the share of positive windows, five families, fifteen variants")
    check((PRED_SHIFT, PRED_LOW, PRED_COST, PRED_CLASS) == (0.15, 0.30, 0.03, 0.5), "registered: the thresholds of predict_1011d")
    check(CLASSES_EXT["индексы"] == ("DE40", "US500", "US30", "USTEC", "JP225") and CLASSES_EXT["нефть"] == ("BRENT", "WTI") and CLASSES_EXT["металлы"] == S.CLASSES["металлы"] and CLASSES_EXT["золото"] == ("XAUUSD",),
          "the classes with the new markets and gold alone (the registered item (6) names gold)")
    check(YEARS_SHOWN[0] == 2005 and YEARS_SHOWN[-1] == 2024 and MODULES == (os.path.join("scripts", "t577_sieve.py"), os.path.join("scripts", "t577_carry_seas.py")) and ACTIVE_WINDOW_DAYS == 120,
          "the years of the market count, the two untouched modules, the days that make a market holdable in a window")
    # ---- days
    check(list(year_of_days([S.to_day("1999-12-31"), S.to_day("2000-01-01"), S.to_day("2024-02-29"), S.to_day("2024-12-31")])) == [1999, 2000, 2024, 2024], "year_of_days: the calendar year of day numbers")
    A = _ts(2021, 3, 1)
    dayA = A // 86400
    check(list(broker_days([A + 22 * 3600 - 1, A + 22 * 3600, A + 24 * 3600 - 1], off2)) == [dayA, dayA + 1, dayA + 1] and list(broker_days([A + 21 * 3600 - 1, A + 21 * 3600], lambda d: 3)) == [dayA, dayA + 1],
          "broker_days: the server day is (UTC + offset) // 86400: with +2 the day turns at 22:00 UTC, with +3 at 21:00")
    check(len(broker_days([], off0)) == 0 and list(broker_days([A, A + 5 * 86400], lambda d: 3 if d.day == 1 else 2)) == [dayA, dayA + 5], "broker_days: no hours is no days, the offset is asked per hour")
    rows = [(A + 3600 * h, 100.0 + h, True) for h in range(7)] + [(A + 3600 * h, 500.0 + h, False) for h in range(7, 9)]
    rows += [(A + 86400 + 3600 * h, 200.0 + h, True) for h in range(6)] + [(A + 2 * 86400 + 3600 * h, 300.0 + h, True) for h in range(5)]
    d1, c1 = duka_daily(_frame(rows[::-1]), off0)
    check(list(d1) == [dayA, dayA + 1] and list(c1) == [106.0, 205.0], "duka_daily: a day needs 6 traded hours (6 counts, 5 does not), its close is the close of its LAST TRADED hour (the fillers after it do not count), the rows may come in any order")
    d2, c2 = duka_daily(_frame(rows), off0, 5)
    d3, c3 = duka_daily(_frame(rows), off0, 7)
    check(list(d2) == [dayA, dayA + 1, dayA + 2] and list(c2) == [106.0, 205.0, 304.0] and list(d3) == [dayA] and list(c3) == [106.0], "duka_daily: min_hours moves the threshold")
    h22 = [(A + 20 * 3600, 10.0, True), (A + 21 * 3600, 11.0, True), (A + 22 * 3600, 12.0, True), (A + 23 * 3600, 13.0, True)]
    d4, c4 = duka_daily(_frame(h22), off2, 2)
    d5, c5 = duka_daily(_frame(h22), off0, 2)
    check(list(d4) == [dayA, dayA + 1] and list(c4) == [11.0, 13.0] and list(d5) == [dayA] and list(c5) == [13.0], "duka_daily: the broker's offset moves the late hours into the next day")
    de, ce = duka_daily(_frame([]), off0)
    check(len(de) == 0 and len(ce) == 0 and len(duka_daily(_frame([(A, 1.0, False)]), off0)[0]) == 0, "duka_daily: no traded hour is no day")
    # ---- the seam
    duka = S.Series("X", np.arange(100, 110), 10.0 + np.arange(10))
    robo = S.Series("X", np.arange(105, 115), 50.0 + np.arange(10))
    st, info = stitch(duka, robo)
    check(list(st.day) == list(range(100, 105)) + list(range(105, 115)) and st.name == "X" and close(info["ratio"], 50.0 / 15.0) and info["seam_day"] == 105 and info["common_day"] == 105 and info["duka_kept"] == 5,
          "stitch: the Dukascopy days before the first Robo day, the Robo series after; the ratio is the Robo close of its first day over the Dukascopy close of the same day")
    check(close(st.close[0], 10.0 * 50.0 / 15.0) and close(st.close[4], 14.0 * 50.0 / 15.0) and list(st.close[5:]) == list(robo.close), "stitch: the Dukascopy part is multiplied by the ratio, the Robo part is untouched")
    robo2 = S.Series("X", np.arange(112, 116), 70.0 + np.arange(4))
    st2, info2 = stitch(duka, robo2)
    check(info2["common_day"] == 109 and close(info2["ratio"], 70.0 / 19.0) and info2["duka_kept"] == 10 and len(st2.day) == 14, "stitch: with no Dukascopy close on the seam day the last one before it is used (up to the lookback)")
    st3, info3 = stitch(duka, S.Series("X", np.arange(114, 116), np.array([5.0, 6.0])))
    check(info3["common_day"] == 109 and info3["duka_kept"] == 10, "stitch: exactly the lookback (5 days) is still a seam")
    try:
        stitch(duka, S.Series("X", np.arange(115, 117), np.array([5.0, 6.0])))
        check(False, "stitch: a seam farther than the lookback is an error (no silent splice)")
    except ValueError:
        check(True, "stitch: a seam farther than the lookback is an error (no silent splice)")
    try:
        stitch(S.Series("X", np.arange(100, 110), 10.0 + np.arange(10)), S.Series("X", np.arange(90, 99), 5.0 + np.arange(9)))
        check(False, "stitch: a Robo series that starts before the Dukascopy one has no seam to join: an error")
    except ValueError:
        check(True, "stitch: a Robo series that starts before the Dukascopy one has no seam to join: an error")
    s_a, i_a = stitch(duka, None)
    s_b, i_b = stitch(None, robo)
    s_c, i_c = stitch(duka, S.Series("X", np.zeros(0, dtype="int64"), np.zeros(0)))
    s_d, i_d = stitch(S.Series("X", np.zeros(0, dtype="int64"), np.zeros(0)), robo)
    check(s_a is duka and i_a["seam_day"] is None and i_a["duka_kept"] == 10 and s_b is robo and i_b["duka_kept"] == 0 and s_c is duka and s_d is robo and i_c["duka_kept"] == 10, "stitch: one series alone is returned as it is")
    s_n, i_n = stitch(None, None)
    check(s_n is None and i_n["seam_day"] is None and i_n["duka_kept"] == 0, "stitch: nothing and nothing is nothing")
    st_k0, i_k0 = stitch(S.Series("X", np.arange(105, 108), np.array([1.0, 2.0, 3.0])), robo)
    check(list(st_k0.day) == list(robo.day) and i_k0["common_day"] == 105 and i_k0["duka_kept"] == 0 and close(i_k0["ratio"], 50.0), "stitch: a Dukascopy series that starts on the seam day itself has its seam (index 0) and keeps nothing of itself")
    # ---- the measured spread
    def hours(y, m, d, bps, h0=9, traded_ask=True):
        out = []
        for k, bp in enumerate(bps):
            t = _ts(y, m, d, h0 + k)
            out.append((t, 100.0, True, 100.0 + bp / 100.0, traded_ask))
        return out
    rows = hours(2019, 6, 3, [0, 0]) + hours(2020, 6, 1, [10, 20, 30]) + hours(2020, 6, 2, [5, 50]) + hours(2020, 6, 3, [70], 9) + hours(2020, 6, 4, [5, 90]) + hours(2021, 6, 1, [0, 0, 10, 10]) + hours(2022, 6, 1, [0, 0, 10, 10, 10]) + hours(2023, 6, 1, [10])
    rows += [(_ts(2020, 6, 1, 12), 100.0, True, 109.99, False)]                       # traded on BID only: not a common hour
    bid = pd.DataFrame({"time": [r[0] for r in rows], "close": [r[1] for r in rows], "traded": [r[2] for r in rows]})
    ask = pd.DataFrame({"time": [r[0] for r in rows], "close": [r[3] for r in rows], "traded": [r[4] for r in rows]})
    cs = close_spread_years(bid, ask, off0, min_hours=2)
    check(sorted(cs) == [2019, 2020, 2021, 2022, 2023], "close_spread_years: one entry per UTC year of the common traded hours")
    check(close(cs[2020]["bp"], 50.0) and cs[2020]["days"] == 3 and cs[2020]["zero_share"] == 0.0 and cs[2020]["informative"],
          "close_spread_years: the MEDIAN (not the mean) of the LAST traded hour of the days with at least min_hours common hours (30, 50, 90 -> 50; a one-hour day and an hour traded on one side only do not count), by year")
    check(cs[2019]["informative"] is False and cs[2019]["zero_share"] == 1.0 and close(cs[2019]["bp"], 0.0) and cs[2019]["days"] == 1, "close_spread_years: a year at zero spread is not informative")
    check(cs[2021]["zero_share"] == 0.5 and cs[2021]["informative"] is False and close(cs[2021]["bp"], 10.0), "close_spread_years: exactly half of the hours at zero spread is NOT informative (strictly fewer than half)")
    check(close(cs[2022]["zero_share"], 0.4) and cs[2022]["informative"] and close(cs[2022]["bp"], 10.0), "close_spread_years: 40 percent of the hours at zero spread is informative")
    check(cs[2023]["bp"] is None and cs[2023]["days"] == 0 and cs[2023]["informative"] is False, "close_spread_years: a year with no qualifying day has no value and is not informative")
    cs6 = close_spread_years(bid, ask, off0)
    check(all(v["days"] == 0 and v["bp"] is None for v in cs6.values()), "close_spread_years: the default min_hours is 6")
    check(close_spread_years(bid.iloc[:0], ask.iloc[:0], off0) == {} and close_spread_years(bid, ask.assign(time=ask["time"] + 1), off0, min_hours=2) == {}, "close_spread_years: no common hour is an empty result")
    cs_rev = close_spread_years(bid.iloc[::-1].reset_index(drop=True), ask.iloc[::-1].reset_index(drop=True), off0, min_hours=2)
    check(cs_rev == cs, "close_spread_years: the rows may come in any order, the last hour of a day is the latest by time")
    cs_off = close_spread_years(_frame([(_ts(2020, 12, 31, 22), 100.0, True), (_ts(2020, 12, 31, 23), 100.0, True), (_ts(2021, 6, 1, 9), 100.0, True)]),
                                _frame([(_ts(2020, 12, 31, 22), 100.1, True), (_ts(2020, 12, 31, 23), 100.3, True), (_ts(2021, 6, 1, 9), 101.0, True)]), off2, min_hours=2)
    check(cs_off[2020]["days"] == 0 and cs_off[2020]["bp"] is None and cs_off[2021]["days"] == 1 and close(cs_off[2021]["bp"], 30.0) and cs_off[2021]["informative"],
          "close_spread_years: the year of a day is the calendar year of the broker's day (+2 hours moves the evening of 31 December into 2021), not the year of its last hour")
    # ---- filling the years
    vals = {2013: 1.0, 2016: 4.0}
    check(fill_years(vals, range(2011, 2019)) == {2011: 1.0, 2012: 1.0, 2013: 1.0, 2014: 1.0, 2015: 4.0, 2016: 4.0, 2017: 4.0, 2018: 4.0}, "fill_years: a year with a value keeps it, any other takes the nearest year with one, before the first the first, after the last the last")
    check(fill_years({2013: 1.0, 2015: 3.0}, [2014]) == {2014: 1.0} and fill_years({2013: 1.0, 2017: 3.0}, [2015]) == {2015: 1.0}, "fill_years: a tie goes to the EARLIER year")
    try:
        fill_years({}, [2014])
        check(False, "fill_years: no year with a value is an error")
    except ValueError:
        check(True, "fill_years: no year with a value is an error")
    hs = hs_of_days([S.to_day("2019-12-31"), S.to_day("2020-01-01"), S.to_day("2020-06-01")], {2019: 10.0, 2020: 20.0})
    check(close(hs[0], 0.0005) and close(hs[1], 0.0010) and close(hs[2], 0.0010) and len(hs) == 3, "hs_of_days: half of the full spread in basis points of the day's calendar year, as a fraction of the price")
    # ---- one market and the inputs
    fx = _fixture()
    old, ctx, frames, rates, windows = fx["old"], fx["ctx"], fx["frames"], fx["rates"], fx["windows"]
    dm = duka_market("BRENT", frames["BRENT"][0], frames["BRENT"][1], old["BRENT"], off0)
    check(dm["duka_days"] == 160 and dm["seam"]["seam_day"] == 17300 and dm["seam"]["common_day"] == 17300 and dm["seam"]["duka_kept"] == 150 and len(dm["series"].day) == 750 and int(dm["series"].day[0]) == 17150
          and list(sorted(dm["bp"])) == [2016, 2017, 2018, 2019] and all(close(v, 10.0, 1e-6) for v in dm["bp"].values()), "duka_market: the stitched series, the seam facts, the full spread (10 bp) for every year of the series")
    dm_de = duka_market("DE40", frames["DE40"][0], frames["DE40"][1], old["DE40"], off0)
    check(dm_de["duka_days"] == 170 and dm_de["seam"]["seam_day"] == 17400 and dm_de["seam"]["duka_kept"] == 150 and len(dm_de["series"].day) == 650 and int(dm_de["series"].day[0]) == 17250 and list(sorted(dm_de["bp"])) == [2017, 2018, 2019],
          "duka_market: a second seam (the DAX), with the Dukascopy days after the seam dropped")
    inp = build_inputs(old, ctx, frames, off0)
    uo, bo = inp["old"]
    ua, ba = inp["acc"]
    um, bm = inp["meas"]
    check(uo is old and "WTI" not in uo and int(uo["BRENT"].day[0]) == 17300 and int(uo["DE40"].day[0]) == 17400, "build_inputs: the old arm is the old universe as it is")
    check(all(um[p] is old[p] and ua[p] is old[p] and bm[p] is bo[p] and ba[p] is bo[p] for p in S.LEGS9), "build_inputs: the currency legs, their books included, are the very same objects in all three arms")
    check(int(um["BRENT"].day[0]) == 17150 and len(um["BRENT"].day) == 750 and "WTI" in um and "WTI" in ua and um["BRENT"] is ua["BRENT"] and len(um["WTI"].day) == 450 and len(um["JP225"].day) == 400 and len(um["DE40"].day) == 650,
          "build_inputs: the extended arms carry the stitched Brent and DAX and the new WTI and Nikkei")
    check(close(bm["BRENT"]["hs"][0], 10.0 / 1e4 / 2.0, 1e-6) and np.allclose(ba["BRENT"]["hs"], 6.0 / 1e4 / 2.0) and np.allclose(ba["WTI"]["hs"], 6.0 / 1e4 / 2.0) and np.allclose(ba["DE40"]["hs"], 1.5 / 1e4 / 2.0) and np.allclose(ba["JP225"]["hs"], 1.5 / 1e4 / 2.0)
          and close(bm["DE40"]["hs"][0], 3.0 / 1e4 / 2.0, 1e-6) and close(bm["JP225"]["hs"][0], 5.0 / 1e4 / 2.0, 1e-6), "build_inputs: the measured arm prices the markets at their measured bp, the accepted arm at 6 (oil) and 1.5 (indices)")
    wy = year_of_days(um["WTI"].day)
    check(np.allclose(bm["WTI"]["hs"][wy == 2016], 8.0 / 1e4 / 2.0) and np.allclose(bm["WTI"]["hs"][wy >= 2017], 8.0 / 1e4 / 2.0), "build_inputs: WTI 2016 has no spread information (ASK = BID) and takes the nearest year with it (8 bp)")
    check(bm["BRENT"]["cl"] is ba["BRENT"]["cl"] and np.allclose(bm["BRENT"]["cl"], -6.0 / 100.0 / 365.0) and np.allclose(bm["BRENT"]["cs"], -3.0 / 100.0 / 365.0), "build_inputs: the swap is today's specification (percent a year over 365) and is the same in both arms")
    check(np.allclose(bm["DE40"]["cl"], -7.2 / 100.0 / 365.0) and np.allclose(bm["JP225"]["cl"], -9.0 / 100.0 / 365.0) and np.allclose(bm["JP225"]["cs"], -2.0 / 100.0 / 365.0), "build_inputs: the census row of a market is found by its census name (.DE40Cash, .JP225Cash)")
    check(set(inp["info"]) == {"BRENT", "WTI", "DE40", "JP225"} and inp["info"]["WTI"]["seam"]["seam_day"] is None and inp["info"]["DE40"]["seam"]["seam_day"] == 17400, "build_inputs: info keeps the facts of every extended market; a market with no Robo series has no seam")
    inp2 = build_inputs(old, ctx, {"WTI": frames["WTI"]}, off0)
    check(inp2["meas"][0]["BRENT"] is old["BRENT"] and inp2["meas"][1]["BRENT"] is inp2["old"][1]["BRENT"] and inp2["meas"][0]["DE40"] is old["DE40"] and "WTI" in inp2["meas"][0] and "JP225" not in inp2["meas"][0] and set(inp2["info"]) == {"WTI"},
          "build_inputs: a market of the old universe that is not among the frames stays as it was, with its old book")
    spl = split_inputs(inp)
    check(set(spl) == {"old", "acc", "meas"} and set(spl["meas"][0]) == set(spl["meas"][1]) and "WTI" in spl["meas"][0] and "WTI" not in spl["old"][0], "split_inputs: the three arms, universe and books cut alike")
    ac_o, ac_n = active_counts(uo, (2017, 2018, 2019)), active_counts(um, (2017, 2018, 2019))
    check(ac_o == {2017: 0, 2018: 9, 2019: 11} and ac_n == {2017: 0, 2018: 13, 2019: 11}, "active_counts: markets with at least 250 closes behind the 1st of January and a close after it")
    d0y = S.to_day("2018-01-01")
    ser_ok = S.Series("A", np.concatenate((d0y - 250 + np.arange(250), [d0y])), np.ones(251))                 # 250 closes before the 1st of January, the last close ON it
    ser_few = S.Series("B", np.concatenate((d0y - 249 + np.arange(249), [d0y])), np.ones(250))               # 249 closes before it
    ser_end = S.Series("C", d0y - 300 + np.arange(300), np.ones(300))                                          # 300 closes, the last one the day before it
    ser_two = S.Series("D", np.concatenate((d0y - 300 + np.arange(299), [d0y + 5])), np.ones(300))           # 299 closes before it, the last one after it
    check(active_counts({"A": ser_ok, "B": ser_few, "C": ser_end, "D": ser_two}, (2018,)) == {2018: 2} and active_counts({"A~1": ser_ok, "A": ser_end}, (2018,)) == {2018: 1},
          "active_counts: exactly 250 closes behind the date counts, 249 do not; a close on the date counts, the last close the day before does not; pieces of one market count once")
    with tempfile.TemporaryDirectory() as td_r:
        os.makedirs(os.path.join(td_r, "bars"))
        for nm, sha in (("BRENT_H1.meta.json", "ab" * 32), ("BRENT_ASK_H1.meta.json", "cd" * 32)):
            with io.open(os.path.join(td_r, "bars", nm), "w", encoding="utf-8") as f:
                json.dump({"raw_sha256": sha}, f)
        with io.open(os.path.join(td_r, "bars", "WTI_H1.meta.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        with io.open(os.path.join(td_r, "bars", "DE40_H1.meta.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        rd = raw_digests(td_r, ("BRENT", "WTI", "DE40", "US30"))
    check(rd == {"BRENT": ("ab" * 6, "cd" * 6), "WTI": ("нет", "нет"), "DE40": ("нет", "нет"), "US30": ("нет", "нет")}, "raw_digests: the first 12 hex digits of the raw digest of the BID and of the ASK months; a missing, broken or empty meta file is 'нет'")
    sm_w = {v: _stub_sum("old", vi) for vi, v in enumerate(VARIANTS_ALL)}
    wb = window_rows(sm_w, sm_w, [("w", 0, 369)], {"A": S.Series("A", np.arange(370), np.ones(370))}, {"A": S.Series("A", np.arange(369), np.ones(369))})
    check(wb[0]["mk_old"] == 1 and wb[0]["mk_new"] == 0 and (wb[0]["won"], wb[0]["lost"], wb[0]["tied"]) == (0, 0, 15), "window_rows: a market with exactly ACTIVE_WINDOW_DAYS days of holdable closes in the window counts, one day fewer does not; equal ratios tie")
    qk = quick_families(ua, ba, rates, windows)
    q_ok, q_msgs = True, []
    for v in S.VARIANTS:
        ref, got = S.variant_summary(S.sleeve(ua, ba, v[0], v[1], 1.0), windows), qk["sums"][v]
        same = got["usable"] == ref["usable"] and got["share_pos"] == ref["share_pos"] and got["passes"] == ref["passes"] and [r["stats"] and r["stats"]["ratio"] for r in got["rows"]] == [r["stats"] and r["stats"]["ratio"] for r in ref["rows"]]
        q_ok = q_ok and same
    for v in C.VARIANTS2:
        ref, got = C.variant_summary2(C.sleeve2(ua, ba, rates, v[0], v[1], 1.0), windows, v[0]), qk["sums"][v]
        same = got["usable"] == ref["usable"] and got["share_pos"] == ref["share_pos"] and got["judged"] == ref["judged"] and got["passes"] == ref["passes"] and [r["stats"] and r["stats"]["ratio"] for r in got["rows"]] == [r["stats"] and r["stats"]["ratio"] for r in ref["rows"]]
        q_ok = q_ok and same
    check(q_ok and set(qk["sums"]) == set(VARIANTS_ALL), "quick_families: the summary of every variant is the one the old instrument computes for the arm at cost multiplier 1")
    fam_ref = {f: S.family_verdict([qk["sums"][v] for v in S.VARIANTS if v[0] == f]) for f in S.FAMILIES}
    fam_ref.update({f: C.family_verdict2([qk["sums"][v] for v in C.VARIANTS2 if C.FAMILY_OF[v[0]] == f]) for f in C.FAMILIES2})
    check(all(qk["fam"][f]["median_share"] == fam_ref[f]["median_share"] and qk["fam"][f]["median_worst"] == fam_ref[f]["median_worst"] and qk["fam"][f]["passes"] == fam_ref[f]["passes"] for f in FAMILIES_ALL) and qk["fam"]["SEAS"]["verdict"] == fam_ref["SEAS"]["verdict"]
          and set(qk["fam"]["TSMOM"]) == set(fam_ref["TSMOM"]) and set(qk["fam"]["SEAS"]) == set(fam_ref["SEAS"]), "quick_families: the family of every variant group is the old instrument's family verdict of its summaries")
    # ---- the pieces of arithmetic on summaries
    so, sn = _sum_stub([0.5, 0.2, -0.1, math.inf, 1.0], [True, True, True, True, False]), _sum_stub([0.6, 0.2, -0.3, math.inf, 2.0], [True, True, True, True, True])
    check(pair_counts(so, sn) == (1, 1, 2, 4), "pair_counts: windows usable in both only; above, below, equal; an infinite ratio ties an infinite one")
    check(_cmp(1.0, 2.0) == 1 and _cmp(2.0, 1.0) == -1 and _cmp(1.0, 1.0) == 0 and _cmp(math.inf, math.inf) == 0 and _cmp(0.5, math.inf) == 1 and _cmp(-math.inf, 0.0) == 1 and _cmp(math.inf, 3.0) == -1 and _cmp(-math.inf, -math.inf) == 0,
          "_cmp: above, below, equal; infinities compare as numbers")
    check(pair_counts(_sum_stub([math.inf, 1.0]), _sum_stub([5.0, 1.0])) == (0, 1, 1, 2) and pair_counts(_sum_stub([1.0]), _sum_stub([1.0], [False])) == (0, 0, 0, 0), "pair_counts: an infinite ratio is above a finite one; a window usable in one only is not counted")
    md = medians_of(_sum_stub([0.5, 0.2, -0.1, 0.9], [True, True, True, False]))
    check(close(md["income_yr"], 0.02) and close(md["floor"], 0.3) and close(md["ratio"], 0.2) and close(md["flips_yr"], 20.0), "medians_of: income, floor, ratio and position changes over the usable windows only")
    check(medians_of(_sum_stub([0.5], [False])) == {"income_yr": None, "floor": None, "ratio": None, "flips_yr": None}, "medians_of: no usable window gives None")
    cso = common_share(_sum_stub([0.5, -0.1, 0.2, math.inf], [True, True, True, False]), _sum_stub([0.4, 0.3, 0.2, 1.0]))
    check(close(cso[0], 2.0 / 3.0) and close(cso[1], 1.0) and cso[2] == 3, "common_share: the share of positive ratios over the windows usable in both, for each of the two (the window usable in one only is left out)")
    check(common_share(_sum_stub([0.0, -1.0]), _sum_stub([0.0, 1.0])) == (0.0, 0.5, 2) and common_share(_sum_stub([1.0], [False]), _sum_stub([1.0])) == (None, None, 0), "common_share: a ratio of exactly zero is not positive; no common window gives None")
    sums_a = {v: _sum_stub([1.0, 1.0, -1.0, 1.0]) for v in VARIANTS_ALL}
    sums_b = {v: _sum_stub([-1.0, -1.0, 1.0, 1.0]) for v in VARIANTS_ALL}
    sums_b[("TSMOM", 20)] = _sum_stub([-1.0, -1.0, -1.0, 1.0], [True, True, True, False])
    sums_b[("CSM", 60)] = _sum_stub([1.0, 1.0, 1.0, 1.0], [False, False, False, False])
    cf = common_family(sums_a, sums_b)
    check(cf["DONCHIAN"] == (0.75, 0.5, [4, 4, 4]) and cf["CARRY"] == (0.75, 0.5, [4, 4, 4]) and cf["SEAS"] == (0.75, 0.5, [4, 4, 4]), "common_family: the median over the variants of a family, old first (a trend family by the first word of the variant, CARRY and SEAS by C.FAMILY_OF)")
    check(close(cf["TSMOM"][0], 0.75) and close(cf["TSMOM"][1], 0.5) and cf["TSMOM"][2] == [3, 4, 4, 4], "common_family: the common windows of each variant and the median of the shares (TSMOM-20 has three common windows and shares 2/3 and 0)")
    check(cf["CSM"] == (0.75, 0.5, [4]), "common_family: a variant with no common window is left out of the median")
    check(common_family({v: _sum_stub([1.0], [False]) for v in VARIANTS_ALL}, {v: _sum_stub([1.0]) for v in VARIANTS_ALL})["TSMOM"] == (None, None, []), "common_family: a family with no common window at all is None")
    ser_a = S.Series("A", 100 + np.arange(400), np.ones(400))
    ser_b = S.Series("A~1", 600 + np.arange(300), np.ones(300))
    uni_a = {"A": ser_a, "A~1": ser_b, "B": S.Series("B", 100 + np.arange(240), np.ones(240))}
    check(active_days(uni_a, 100, 499) == {"A": 150} and active_days(uni_a, 300, 499) == {"A": 150} and active_days(uni_a, 400, 450) == {"A": 51} and active_days(uni_a, 100, 340) == {} and active_days(uni_a, 600, 899) == {"A": 50},
          "active_days: the days of the window from the 251st close of a piece on; a piece of 300 closes gives 50; a market with none is not listed")
    ser_c = S.Series("A~1", 100 + np.arange(400), np.ones(400))
    check(active_days({"A": S.Series("A", 100 + np.arange(300), np.ones(300)), "A~1": ser_c}, 100, 499) == {"A": 50 + 150}, "active_days: the pieces of one market add up")
    check(label_of(("TSMOM", 20)) == "TSMOM-20" and label_of(("CARRYK", 3)) == "CARRY-K3" and label_of(("SEAS", 8)) == "SEAS-8" and label_of(("DONCHIAN", 55)) == "DONCHIAN-55", "label_of: the names of the variants")
    check(_same(None, None) and not _same(None, 1.0) and _same(math.inf, math.inf) and not _same(math.inf, -math.inf) and _same(1.0, 1.0 + 1e-14) and not _same(1.0, 1.0001), "_same: None, equal infinities and the rounding noise")
    check(not _same(math.inf, 1.0) and not _same(1.0, math.inf) and not _same(-math.inf, 0.0) and _same(0.0, 1e-12) and not _same(0.0, 1.5e-12) and _same(1e6, 1e6 + 1e-7) and not _same(1e6, 1e6 + 1e-5),
          "_same: an infinity is not a finite number; the tolerance is 1e-12 relative to the larger of 1 and the numbers, edge included")
    check(_d(-0.0, "%+.3f") == "+0.000" and _d(None) == "-" and _d(0.1234, "%+.3f") == "+0.123" and _worst(-math.inf) == "не судим" and _worst(math.inf) == "inf" and _worst(None) == "-" and _worst(0.01) == "+1.00%" and _worst(-0.0001, "%+.4f") == "-0.0100%" and _day(None) == "-" and _day(0) == "1970-01-01",
          "_d, _worst, _day: negative zero prints as zero, a missing number as a dash, minus infinity as 'не судим', plus infinity as 'inf'")
    u_d, h_d = module_proof(MODULES[0])
    check(u_d in (True, False, None) and isinstance(h_d, str) and (h_d == "" or len(h_d) == 40), "module_proof: the default asks git (text, captured); the answer is a flag and a 40-digit hash, or nothing when git has no answer")
    # ---- the regression control
    fam_ok = {f: {"share": v} for f, v in {"TSMOM": 0.0249, "DONCHIAN": 0.09, "CSM": 0.1151, "CARRY": 0.10, "SEAS": 0.05}.items()}
    rr, ok = regression(fam_ok)
    check(ok and all(r[2] for r in rr.values()) and rr["TSMOM"][0] == 0.02, "regression: agreement to the two printed digits (0.0249 prints 0.02, 0.1151 prints 0.12)")
    rr2, ok2 = regression(dict(fam_ok, TSMOM={"share": 0.026}))
    rr3, ok3 = regression(dict(fam_ok, CSM={"share": None}))
    check(not ok2 and rr2["TSMOM"][2] is False and not ok3 and rr3["CSM"][2] is False and regression(fam_ok, dict(REGISTERED, TSMOM=0.03))[1] is False, "regression: 0.026 prints 0.03, a missing number never agrees, the registered numbers can be replaced")

    def fam_an(share_of, worst_of=lambda f: 0.1):
        def one(f):
            return {"median_share": share_of(f), "median_worst": worst_of(f)}
        return {"s": {"family": {"legs9": {m: {f: one(f) for f in S.FAMILIES} for m in S.COST_MULTS}, "all": {m: {f: one(f) for f in S.FAMILIES} for m in S.COST_MULTS}}},
                "c": {"family": {"legs9": {m: {f: one(f) for f in C.FAMILIES2} for m in S.COST_MULTS}, "all": {m: {f: one(f) for f in C.FAMILIES2} for m in S.COST_MULTS}}}}
    a0 = fam_an(lambda f: 0.2)
    check(identity_diffs(a0, fam_an(lambda f: 0.2)) == [] and identity_diffs(fam_an(lambda f: 0.2, lambda f: -math.inf), fam_an(lambda f: 0.2, lambda f: -math.inf)) == [], "identity_diffs: identical analyses and equal infinite worst-month medians have no difference")
    a1 = fam_an(lambda f: 0.2)
    a1["s"]["family"]["legs9"][2.0]["CSM"]["median_share"] = 0.3
    a1["c"]["family"]["all"][3.0]["CARRY"]["median_worst"] = None
    a1["c"]["family"]["all"][1.0]["SEAS"]["median_share"] = 0.9                    # SEAS on 'all' is allowed to change: the extension touches it
    dif = identity_diffs(a0, a1)
    check([d[0] for d in dif] == ["legs9 x2 CSM median_share", "all x3 CARRY median_worst"] and dif[0][1:] == (0.2, 0.3) and dif[1][1:] == (0.1, None), "identity_diffs: a changed leg number and a changed CARRY number are named; a changed SEAS number on 'all' is not a difference")
    a2 = fam_an(lambda f: 0.2)
    a2["s"]["family"]["legs9"][1.0]["TSMOM"]["median_worst"] = 0.5
    a2["c"]["family"]["legs9"][3.0]["SEAS"]["median_share"] = 0.6
    a2["c"]["family"]["all"][2.0]["CARRY"]["median_share"] = 0.7
    check([d[0] for d in identity_diffs(a0, a2)] == ["legs9 x1 TSMOM median_worst", "all x2 CARRY median_share", "legs9 x3 SEAS median_share"],
          "identity_diffs: each of the two numbers (share, worst-month median) of the trend legs, the CARRY and SEAS legs and CARRY on 'all' is compared")
    # ---- the verdict tables and the prediction
    sh_old = {"TSMOM": 0.02, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}
    wr = {f: 0.01 for f in FAMILIES_ALL}
    f_old = _fam_stub(sh_old, wr)
    f_acc = _fam_stub({"TSMOM": 0.05, "DONCHIAN": 0.10, "CSM": 0.20, "CARRY": 0.10, "SEAS": 0.05}, wr)
    f_new = _fam_stub({"TSMOM": 0.05, "DONCHIAN": 0.12, "CSM": 0.22, "CARRY": 0.10, "SEAS": 0.05}, wr)
    sums = {v: _sum_stub([0.1]) for v in VARIANTS_ALL}
    cls_o, cls_n = {"металлы": {"median_ratio": 0.10}, "нефть": {"median_ratio": -0.01}}, {"металлы": {"median_ratio": 0.50}, "нефть": {"median_ratio": -0.30}}
    J = judge_ext(f_old, f_acc, f_new, sums, cls_o, cls_n)
    check(J["1"] == (True, []) and J["2"][0] is True and J["3"][0] is True and J["4"][0] is True and J["5"] == (True, []) and J["6"][0] is True and close(J["2"][1]["CSM"], 0.10) and close(J["3"][1]["DONCHIAN"], 0.02), "judge_ext: a world that hits every item of predict_1011d (no variant passes alone)")
    f_yes = dict(f_new, TSMOM=dict(f_new["TSMOM"], verdict="да", passes=True))
    f_border = dict(f_new, SEAS=dict(f_new["SEAS"], verdict="граница", passes=False))
    f_border_pass = dict(f_new, SEAS=dict(f_new["SEAS"], verdict="граница", passes=True))
    check(judge_ext(f_old, f_acc, f_yes, sums, cls_o, cls_n)["1"] == (False, ["TSMOM"]) and judge_ext(f_old, f_acc, f_border, sums, cls_o, cls_n)["1"][0] is True and judge_ext(f_old, f_acc, f_border_pass, sums, cls_o, cls_n)["1"] == (False, ["SEAS"]),
          "judge_ext (1): a family passes when the rule of D4 holds (the flag), whatever the word; the word 'граница' without the flag is not a pass")
    f_edge = _fam_stub({"TSMOM": 0.17, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}, wr)
    f_over = _fam_stub({"TSMOM": 0.1700001, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}, wr)
    f_low = _fam_stub({"TSMOM": 0.29, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}, wr)
    f_ceil = _fam_stub({"TSMOM": 0.30, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}, wr)
    check(judge_ext(f_old, f_acc, f_edge, sums, cls_o, cls_n)["2"][0] is True and judge_ext(f_old, f_acc, f_over, sums, cls_o, cls_n)["2"][0] is False and judge_ext(_fam_stub(dict(sh_old, TSMOM=0.15), wr), f_acc, f_low, sums, cls_o, cls_n)["2"][0] is True
          and judge_ext(_fam_stub(dict(sh_old, TSMOM=0.16), wr), f_acc, f_ceil, sums, cls_o, cls_n)["2"][0] is False and judge_ext(f_old, f_acc, _fam_stub(dict(sh_old, CSM=None), wr), sums, cls_o, cls_n)["2"][0] is False,
          "judge_ext (2): a shift of exactly 0.15 hits, a bit more misses; 0.29 stays below 0.30, 0.30 does not; a missing number misses")
    f_r9 = _fam_stub({"TSMOM": 0.1500000004, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}, wr)
    f_r8 = _fam_stub({"TSMOM": 0.15000001, "DONCHIAN": 0.09, "CSM": 0.12, "CARRY": 0.10, "SEAS": 0.05}, wr)
    check(judge_ext(_fam_stub(dict(sh_old, TSMOM=0.0), wr), f_acc, f_r9, sums, cls_o, cls_n)["2"][0] is True and judge_ext(_fam_stub(dict(sh_old, TSMOM=0.0), wr), f_acc, f_r8, sums, cls_o, cls_n)["2"][0] is False,
          "judge_ext (2): the shift is compared to the threshold rounded to nine digits (0.1500000004 hits, 0.15000001 misses)")
    f_c3r9 = _fam_stub({"TSMOM": 0.05, "DONCHIAN": 0.1300000004, "CSM": 0.20, "CARRY": 0.10, "SEAS": 0.05}, wr)
    f_c3r8 = _fam_stub({"TSMOM": 0.05, "DONCHIAN": 0.13000001, "CSM": 0.20, "CARRY": 0.10, "SEAS": 0.05}, wr)
    check(judge_ext(f_old, f_acc, f_c3r9, sums, cls_o, cls_n)["3"][0] is True and judge_ext(f_old, f_acc, f_c3r8, sums, cls_o, cls_n)["3"][0] is False, "judge_ext (3): the cost shift is compared to the threshold rounded to nine digits")
    check(judge_ext(f_old, f_acc, f_new, sums, cls_o, {"металлы": {"median_ratio": 0.6000000004}, "нефть": {"median_ratio": -0.51}})["6"][0] is True and judge_ext(f_old, f_acc, f_new, sums, cls_o, {"металлы": {"median_ratio": 0.60000001}, "нефть": {"median_ratio": -0.51}})["6"][0] is False,
          "judge_ext (6): the class shift is compared to the threshold rounded to nine digits")
    f_c3 = _fam_stub({"TSMOM": 0.05, "DONCHIAN": 0.13, "CSM": 0.20, "CARRY": 0.10, "SEAS": 0.05}, wr)
    check(judge_ext(f_old, f_acc, f_c3, sums, cls_o, cls_n)["3"][0] is True and judge_ext(f_old, f_acc, _fam_stub({"TSMOM": 0.05, "DONCHIAN": 0.1301, "CSM": 0.20, "CARRY": 0.10, "SEAS": 0.05}, wr), sums, cls_o, cls_n)["3"][0] is False
          and judge_ext(f_old, f_acc, dict(f_new, CSM=dict(f_acc["CSM"], verdict="граница")), sums, cls_o, cls_n)["3"][0] is False, "judge_ext (3): a shift of exactly 0.03 hits, more misses, a changed word misses")
    check(judge_ext(f_old, f_acc, _fam_stub(sh_old, dict(wr, SEAS=0.0)), sums, cls_o, cls_n)["4"][0] is False and judge_ext(f_old, f_acc, _fam_stub(sh_old, dict(wr, SEAS=None)), sums, cls_o, cls_n)["4"][0] is False
          and judge_ext(f_old, f_acc, _fam_stub(sh_old, dict(wr, SEAS=-math.inf)), sums, cls_o, cls_n)["4"][0] is False and judge_ext(f_old, f_acc, _fam_stub(sh_old, dict(wr, SEAS=1e-9)), sums, cls_o, cls_n)["4"][0] is True,
          "judge_ext (4): the worst-month median must be strictly positive in all five families")
    sums_p = {**sums, ("CSM", 60): _sum_stub([0.1], passes=True), ("SEAS", 5): _sum_stub([0.1], passes=True)}
    check(judge_ext(f_old, f_acc, f_new, sums_p, cls_o, cls_n)["5"] == (False, ["CSM-60", "SEAS-5"]), "judge_ext (5): a variant that passes alone is a miss of the 85-percent call, the variants are named")
    cls_edge = {"металлы": {"median_ratio": 0.60}, "нефть": {"median_ratio": -0.51}}
    cls_far = {"металлы": {"median_ratio": 0.61}, "нефть": {"median_ratio": -0.01}}
    check(judge_ext(f_old, f_acc, f_new, sums, cls_o, cls_edge)["6"][0] is True and judge_ext(f_old, f_acc, f_new, sums, cls_o, cls_far)["6"][0] is False and judge_ext(f_old, f_acc, f_new, sums, cls_o, {"металлы": {"median_ratio": 0.1}})["6"][0] is False
          and judge_ext(f_old, f_acc, f_new, sums, {"металлы": {"median_ratio": None}, "нефть": {"median_ratio": 0.0}}, cls_n)["6"][0] is False and J["6"][1]["металлы"] == (0.10, 0.50), "judge_ext (6): the class medians within 0.5 hit, 0.51 misses, a missing class or number misses; the pair is old, new")
    t_an = {"fam": {"TSMOM": {"median_share": 0.1, "median_worst": 0.2, "passes": True, "n_pass": 1, "n": 4}, "DONCHIAN": {"median_share": 0.3, "median_worst": -0.2, "passes": False, "n_pass": 0, "n": 3},
                    "CSM": {"median_share": 0.0, "median_worst": 0.0, "passes": False, "n_pass": 0, "n": 2}, "CARRY": {"median_share": 0.6, "median_worst": 0.1, "verdict": "граница", "passes": True, "n_pass": 0, "n": 3},
                    "SEAS": {"median_share": 0.7, "median_worst": 0.1, "verdict": "да", "passes": True, "n_pass": 2, "n": 3}}, "sums": {"v": 1}}
    ft = family_table(t_an)
    check(ft["TSMOM"]["verdict"] == "да" and ft["DONCHIAN"]["verdict"] == "нет" and ft["CARRY"]["verdict"] == "граница" and ft["SEAS"]["verdict"] == "да" and ft["TSMOM"]["share"] == 0.1 and ft["DONCHIAN"]["worst"] == -0.2 and ft["TSMOM"]["n_pass"] == 1 and ft["SEAS"]["n"] == 3
          and ft["TSMOM"]["passes"] is True and ft["DONCHIAN"]["passes"] is False and ft["CARRY"]["passes"] is True,
          "family_table: the word of a trend family is 'да' or 'нет' by its rule, of CARRY and SEAS their own three-state verdict; the flag is the rule of every family")
    check(variant_sums(t_an) == {"v": 1}, "variant_sums: a quick result gives its summaries")
    an_t = _stub_an("meas")
    check(variant_sums(an_t, 2.0)[("TSMOM", 20)]["share_pos"] == ARM_OFF["meas"] + 0.001 and variant_sums(an_t)[("CARRYK", 3)]["share_pos"] == ARM_OFF["meas"] + 0.01 * 10 and family_table(an_t, "legs9", 3.0)["CSM"]["share"] == 0.05 + 0.01 * 2 + 0.002
          and family_table(an_t, "all", 2.0)["TSMOM"]["share"] == ARM_OFF["meas"] + 0.001, "variant_sums and family_table: the multiplier and the set asked for are the ones read")
    # ---- a proof of the untouched modules
    check(module_proof("scripts/x.py", lambda r: ("abc", "abc")) == (True, "abc") and module_proof("scripts/x.py", lambda r: ("abc", "abd")) == (False, "abc") and module_proof("scripts/x.py", lambda r: ("", "abd")) == (None, "")
          and module_proof("scripts/x.py", lambda r: ("abc", "")) == (None, "abc"), "module_proof: byte-identical to HEAD, changed, no answer from git")
    # ---- the classes agree with the old instrument's own class table
    ctab = class_table(old, bo, {"валюты": S.LEGS9, "нефть": ("BRENT",)})
    check(set(ctab) == {"валюты", "нефть"} and ctab["нефть"]["n"] == 1 and ctab["валюты"]["n"] == 9, "class_table: the classes given are the classes made")
    saved_cp = S.CLASS_PERIOD
    a_cp = S.to_day("2018-01-20")
    cp_res = {}
    try:
        for n_cp in (1254, 1255):
            S.CLASS_PERIOD = ("2018-01-20", (dt.date(1970, 1, 1) + dt.timedelta(days=a_cp + n_cp - 1)).isoformat())
            ser_cp = S.Series("Q", a_cp + np.arange(n_cp), 100.0 * np.exp(np.cumsum(np.random.RandomState(5).randn(n_cp) * 0.01)))
            cp_res[n_cp] = class_table({"Q": ser_cp}, S._zero_books({"Q": ser_cp}), {"q": ("Q",)})["q"]["variants"]
    finally:
        S.CLASS_PERIOD = saved_cp
    check(cp_res == {1254: 0, 1255: 4}, "class_table: a variant held on exactly USABLE_SHARE of the days of the class period (1004 of 1255) is usable, one held on 1003 of 1254 days (0.7998) is not")
    check(class_table(um, bm)["индексы"]["n"] == 1 and class_table(um, bm, CLASSES_EXT)["индексы"]["n"] == 2 and "золото" not in class_table(um, bm, CLASSES_EXT), "class_table: the default classes are those of stage 1 (the DAX only), not the extended ones")
    # ---- the arms are wired right: compute() with the analyses replaced by stubs that differ arm by arm
    now = "11.10.2026 12:00"
    hash_ok = lambda r: ("h1", "h1")                                                             # noqa: E731
    digests = lambda: {"census": "c0ffee", "rates": "badbad"}                                    # noqa: E731
    raw = {"BRENT": ("aaa111", "bbb222"), "WTI": ("ccc333", "ddd444"), "DE40": ("eee555", "fff666"), "JP225": ("111aaa", "222bbb")}
    g = globals()
    real_af, real_qf = g["analyse_full"], g["quick_families"]
    seen = []

    def fake_af(uni, books, rates_, windows_, registered=None):
        arm = "old" if books is spl["old"][1] else ("meas" if books is spl["meas"][1] else "?")
        seen.append((arm, registered, uni is spl[arm][0] if arm != "?" else None, rates_ is rates, windows_ is windows))
        return _stub_an(arm if arm != "?" else "old")

    def fake_qf(uni, books, rates_, windows_):
        arm = "acc" if books is spl["acc"][1] else "?"
        seen.append((arm, None, uni is spl["acc"][0], rates_ is rates, windows_ is windows))
        return _stub_quick()
    g["analyse_full"], g["quick_families"] = fake_af, fake_qf
    try:
        res_s = compute(spl, rates, windows, registered="self")
        n_main = len(seen)
        res_stop = compute(spl, rates, windows)
    finally:
        g["analyse_full"], g["quick_families"] = real_af, real_qf
    exp_reg = {f: _stub_share("old", f) for f in FAMILIES_ALL}
    check(n_main == 3 and [s[0] for s in seen[:3]] == ["old", "meas", "acc"] and all(s[2] and s[3] and s[4] for s in seen[:3]) and seen[0][1] is None and seen[2][1] is None and set(seen[1][1]) == set(FAMILIES_ALL)
          and all(close(seen[1][1][f], exp_reg[f]) for f in FAMILIES_ALL), "compute: the old inputs go to the first analysis, the measured arm to the second (with the old shares as the registered ones), the accepted arm to the quick one; rates and windows are passed through")
    check(len(seen) == 4 and seen[3][0] == "old" and res_stop["reg_ok"] is False and res_stop["reg_override"] is False and "an_meas" not in res_stop and "judge" not in res_stop and set(res_stop["reg"]) == set(FAMILIES_ALL),
          "compute: when the old inputs do not reproduce the registered numbers nothing but the old analysis is computed")
    check(res_s["reg_ok"] is True and res_s["reg_override"] is True and all(res_s["reg"][f][1] == res_s["reg"][f][0] for f in FAMILIES_ALL), "compute: a mini-run replaces the registered numbers by the old arm's own, passes the control and says so")
    check(all(close(res_s["fam_old"][f]["share"], _stub_share("old", f)) and close(res_s["fam_meas"][f]["share"], _stub_share("meas", f)) and close(res_s["fam_acc"][f]["share"], _stub_share("acc", f)) for f in FAMILIES_ALL),
          "compute: fam_old, fam_meas and fam_acc are the family tables of the old, the measured and the accepted arm")
    check(all(close(res_s["sums_old"][v]["share_pos"], ARM_OFF["old"] + 0.01 * vi) and close(res_s["sums_meas"][v]["share_pos"], ARM_OFF["meas"] + 0.01 * vi) and close(res_s["sums_acc"][v]["share_pos"], ARM_OFF["acc"] + 0.01 * vi) for vi, v in enumerate(VARIANTS_ALL)),
          "compute: the variant summaries of the three arms")
    a_o, a_m, q_a = _stub_an("old"), _stub_an("meas"), _stub_quick()
    exp_j = judge_ext(family_table(a_o), family_table(q_a), family_table(a_m), variant_sums(a_m), a_o["s"]["classes"], a_m["s"]["classes"])
    swapped = judge_ext(family_table(a_m), family_table(q_a), family_table(a_o), variant_sums(a_m), a_m["s"]["classes"], a_o["s"]["classes"])
    check(res_s["judge"] == exp_j and exp_j != swapped and exp_j["2"][0] is False and close(exp_j["2"][1]["TSMOM"], 0.30) and exp_j["5"] == (False, ["DONCHIAN-20"]) and exp_j["1"] == (True, []),
          "compute: the judgement takes the old, accepted and measured tables in this order and the classes old then new; the variant that passes in the measured arm only is named")
    check(res_s["cls_old"] == a_o["s"]["classes"] and res_s["cls_new"] == a_m["s"]["classes"] and res_s["ident"] == [], "compute: the class tables are those of the old and the measured arm; the stub legs and CARRY are identical")
    check([(w["mk_old"], w["mk_new"]) for w in res_s["windows"]] == [(9, 13), (11, 13), (11, 11)] and [(w["use_old"], w["use_new"]) for w in res_s["windows"]] == [(15, 15), (15, 15), (15, 8)]
          and [w["med_old"] for w in res_s["windows"]] == [0.10, -0.10, 0.20] and [w["med_new"] for w in res_s["windows"]] == [0.10, 0.10, 0.10] and [(w["won"], w["lost"], w["tied"]) for w in res_s["windows"]] == [(5, 5, 5), (10, 0, 5), (0, 5, 3)],
          "compute: the window rows - markets (old, new), variants usable (old, new), the median ratios and the paired counts, with the old arm first (worked out by hand from the stubs)")
    check(res_s["counts_old"][2018] == 9 and res_s["counts_new"][2018] == 13 and res_s["counts_old"][2020] == 0 and res_s["cls_ext_old"]["индексы"]["n"] == 1 and res_s["cls_ext"]["индексы"]["n"] == 2 and res_s["cls_ext_old"]["нефть"]["n"] == 1 and res_s["cls_ext"]["нефть"]["n"] == 2
          and "золото" not in res_s["cls_ext"] and "золото" not in res_s["cls_ext_old"], "compute: the market counts and the extended class tables are those of the old and the extended universe")
    for f in FAMILIES_ALL:
        vs = [v for v in VARIANTS_ALL if (v[0] == f if f in S.FAMILIES else C.FAMILY_OF.get(v[0]) == f)]
        rows_c = []
        for v in vs:
            both = [(a, b) for a, b in zip(res_s["sums_old"][v]["rows"], res_s["sums_meas"][v]["rows"]) if a["usable"] and b["usable"]]
            rows_c.append((sum(a["stats"]["ratio"] > 0 for a, b in both) / len(both), sum(b["stats"]["ratio"] > 0 for a, b in both) / len(both), len(both)))
        check(close(res_s["common"][f][0], statistics.median(r[0] for r in rows_c)) and close(res_s["common"][f][1], statistics.median(r[1] for r in rows_c)) and res_s["common"][f][2] == [r[2] for r in rows_c],
              "compute: the common-window shares of %s are those of the old (first) and the extended (second) run" % f)
    # ---- the report of the stub world: every column is the number it should be
    text_s = render_ext(res_s, windows, inp, spl, now, {MODULES[0]: (True, "h"), MODULES[1]: (False, "h")}, digests(), raw)
    ls = text_s.split(chr(10))

    def sec(start, stop):
        i0 = next(i for i, x in enumerate(ls) if x.startswith(start))
        i1 = next(i for i, x in enumerate(ls) if i > i0 and x.startswith(stop))
        return ls[i0 + 1:i1]
    t2 = sec("2. СЕМЕЙСТВА", "2б.")
    for mi, mult in enumerate(S.COST_MULTS):
        for f in FAMILIES_ALL:
            row = [x for x in t2 if x.strip().startswith("x%g" % mult) and x.split()[1] == f][0].split()
            fmt = "%+.4f%%" if f in C.FAMILIES2 else "%+.2f%%"
            check(row[2] == "%.3f" % _stub_share("old", f, mi) and row[3] == "%.3f" % _stub_share("meas", f, mi) and row[4] == "%+.3f" % (_stub_share("meas", f, mi) - _stub_share("old", f, mi))
                  and row[5] == fmt % (100.0 * _stub_worst("old", f)) and row[6] == fmt % (100.0 * _stub_worst("meas", f)), "render_ext: table 2, x%g, %s: the shares before and after with three digits, the shift, the worst-month medians before and after" % (mult, f))
    t2b = sec("2б.", "2в.")
    for f in FAMILIES_ALL:
        cc = res_s["common"][f]
        row = [x for x in t2b if x.strip().startswith(f + " ")][0].split()
        check(row[1] == "%.3f" % cc[0] and row[2] == "%.3f" % cc[1] and row[3] == "%+.3f" % (cc[1] - cc[0]) and " ".join(row[4:]) == ", ".join(str(k) for k in cc[2]), "render_ext: table 2b, %s: the common-window shares before and after, the shift, the common windows of each variant" % f)
    t2v = sec("2в.", "3.")
    for f in FAMILIES_ALL:
        row = [x for x in t2v if x.strip().startswith(f + " ")][0].split()
        fmt = "%+.4f%%" if f in C.FAMILIES2 else "%+.2f%%"
        check(row[1] == "%.3f" % (0.05 + 0.01 * FAMILIES_ALL.index(f)) and row[2] == fmt % (100.0 * 0.0005 * (FAMILIES_ALL.index(f) + 1)), "render_ext: table 2c, %s: the share and the worst-month median of the nine legs" % f)
    t3 = sec("3. ВАРИАНТЫ", "4. ПО ОКНАМ")

    def smed(arm, vi, key):
        so_ = _stub_sum(arm, vi)
        return statistics.median(r["stats"][key] for r in so_["rows"] if r["usable"])
    for vi, v in enumerate(VARIANTS_ALL):
        cells3 = re.split(r"  +", [x for x in t3 if x.strip().startswith(label_of(v) + " ")][0].strip())
        s_o, s_m = _stub_sum("old", vi), _stub_sum("meas", vi)
        po = sum(1 for a, b in zip(s_o["rows"], s_m["rows"]) if a["usable"] and b["usable"] and b["stats"]["ratio"] > a["stats"]["ratio"])
        lo = sum(1 for a, b in zip(s_o["rows"], s_m["rows"]) if a["usable"] and b["usable"] and b["stats"]["ratio"] < a["stats"]["ratio"])
        to = sum(1 for a, b in zip(s_o["rows"], s_m["rows"]) if a["usable"] and b["usable"] and b["stats"]["ratio"] == a["stats"]["ratio"])
        exp_cells = ["%d -> %d" % (s_o["usable"], s_m["usable"]), "%.2f -> %.2f" % (ARM_OFF["old"] + 0.01 * vi, ARM_OFF["meas"] + 0.01 * vi), "%.2f -> %.2f" % (smed("old", vi, "ratio"), smed("meas", vi, "ratio")),
                     "%+.1f%% -> %+.1f%%" % (100 * smed("old", vi, "income_yr"), 100 * smed("meas", vi, "income_yr")), "%.1f%% -> %.1f%%" % (100 * smed("old", vi, "floor"), 100 * smed("meas", vi, "floor")),
                     "%.0f -> %.0f" % (smed("old", vi, "flips_yr"), smed("meas", vi, "flips_yr")), "%+.2f%% -> %+.2f%%" % (100 * 0.001 * (vi + 1), 100 * 0.002 * (vi + 1)), "%d / %d / %d" % (po, lo, to), "нет -> %s" % ("да" if vi == 4 else "нет")]
        check(cells3 == [label_of(v)] + exp_cells, "render_ext: table 3, %s: the cells before -> after in the order usable windows, share, ratio, income, floor, position changes, worst months, paired count, verdict" % label_of(v))
    t4 = sec("4. ПО ОКНАМ", "5. ЧТО СДВИНУЛО")
    exp4 = [("9 -> 13", "15 -> 15", "0.10 -> 0.10", "5 / 5 / 5"), ("11 -> 13", "15 -> 15", "-0.10 -> 0.10", "10 / 0 / 5"), ("11 -> 11", "15 -> 8", "0.20 -> 0.10", "0 / 5 / 3")]
    rows4 = [re.split(r"  +", x.strip()) for x in t4 if x.strip().split()[:1] in (["w1"], ["w2"], ["w3"])]
    check(rows4 == [[lab] + list(c) for lab, c in zip(("w1", "w2", "w3"), exp4)], "render_ext: table 4: the markets, the usable variants, the median ratios and the paired counts, before -> after, one row per window")
    t5 = sec("5. ЧТО СДВИНУЛО", "6. ПО КЛАССАМ")
    for f in FAMILIES_ALL:
        row = [x for x in t5 if x.strip().startswith(f + " ")][0].split()
        so_, sa_, sm_ = _stub_share("old", f), _stub_share("acc", f), _stub_share("meas", f)
        check(row[1] == "%.3f" % so_ and row[2] == "%.3f" % sa_ and row[3] == "%.3f" % sm_ and row[4] == "%+.3f" % (sa_ - so_) and row[5] == "%+.3f" % (sm_ - sa_) and row[6:] == ["нет", "->", "нет", "->", "граница" if f == "SEAS" else "нет"],
              "render_ext: table 5, %s: the old arm, the extended arm with the accepted spreads, the same with the measured ones, the shift from the history, the shift from the costs - in this order" % f)
    t6 = sec("6. ПО КЛАССАМ", "7. ПРЕДСКАЗАНИЕ")
    for i, name in enumerate(S.CLASSES):
        row = " ".join([x for x in t6 if x.strip().startswith(name + " ")][0].split())
        check("%d -> %d" % (2 + i, 2 + i) in row and "%.2f -> %.2f" % (0.1 * (i + 1) + ARM_OFF["old"], 0.1 * (i + 1) + ARM_OFF["meas"]) in row, "render_ext: table 6, class %s: the markets and the median ratio, stage 1's class table of the old arm then of the extended one" % name)
    check(len([x for x in ls if x.strip()[:3] in ("(1)", "(2)", "(3)", "(4)", "(5)", "(6)")]) == 6, "render_ext: the six items of the prediction are there")
    for k, key in (("(1)", "1"), ("(2)", "2"), ("(3)", "3"), ("(4)", "4"), ("(5)", "5"), ("(6)", "6")):
        ln = [x for x in ls if x.strip().startswith(k)]
        hit = res_s["judge"][key][0]
        check(len(ln) == 1 and (": СБЫЛОСЬ" in ln[0]) == hit and (": ПРОМАХ" in ln[0]) == (not hit), "render_ext: item %s says СБЫЛОСЬ exactly when the code judged it a hit" % k)
    l2 = [x for x in ls if x.strip().startswith("(2)")][0]
    check("TSMOM +0.300" in l2 and "CARRY +0.000" in l2 and "СЕМЕЙСТВ" not in l2, "render_ext: item (2) lists the shifts with three digits")
    check("окно %s..%s" % (_day(17000), _day(17899)) in text_s, "render_ext: the stamp names the first and the last day of the extended universe, not a fixed window")
    t0 = sec("0. ВХОДЫ", "1. РЕГРЕССИЯ")
    br = " ".join([x for x in t0 if x.strip().startswith("BRENT")][0].split())
    check("160 / 150" in br and "%s (750) -> %s..%s" % (_day(17150), _day(17400), _day(17899)) in br and "%s, x" % _day(17300) in br and "aaa111/bbb222" in br, "render_ext: table 0, Brent: the Dukascopy days in total and in the series, the piece with the day it can be held from, the seam, the digests")
    wr_ = " ".join([x for x in t0 if x.strip().startswith("WTI")][0].split())
    check("450 / 450" in wr_ and "%s (450) -> %s..%s" % (_day(17150), _day(17400), _day(17599)) in wr_ and "ccc333/ddd444" in wr_, "render_ext: table 0, WTI: no seam, all its days are Dukascopy's")
    # ---- the report of the stub world, the rest: both truth values of every item, the empty places, the long list of differences
    flip = dict(res_s, judge={k: (not v[0], v[1]) for k, v in res_s["judge"].items()})
    lf = render_ext(flip, windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw).split(chr(10))
    for k, key in (("(1)", "1"), ("(2)", "2"), ("(3)", "3"), ("(4)", "4"), ("(5)", "5"), ("(6)", "6")):
        ln = [x for x in lf if x.strip().startswith(k)]
        hit = flip["judge"][key][0]
        check(len(ln) == 1 and (": СБЫЛОСЬ" in ln[0]) == hit and (": ПРОМАХ" in ln[0]) == (not hit), "render_ext: item %s with the opposite judgement says the opposite word" % k)
    check([res_s["judge"][k][0] for k in "123456"] == [True, False, False, False, False, True], "the stub world has items of both truth values (1 and 6 hit, 2 to 5 miss)")
    l1 = [x for x in ls if x.strip().startswith("(1)")][0]
    l5 = [x for x in ls if x.strip().startswith("(5)")][0]
    l6 = [x for x in ls if x.strip().startswith("(6)")][0]
    check("проходят: ни одно; слово 'граница' у: SEAS)" in l1 and "проходят: DONCHIAN-20)" in l5 and "металлы 0.30 -> 0.60; нефть 0.60 -> 0.90" in l6, "render_ext: items (1), (5), (6) name the families, the variant and the class medians (old first)")
    res_y = dict(res_s, judge=dict(res_s["judge"], **{"1": (False, ["TSMOM", "CSM"]), "5": (True, [])}))
    ly = render_ext(res_y, windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw).split(chr(10))
    check("проходят: TSMOM, CSM;" in [x for x in ly if x.strip().startswith("(1)")][0] and "проходят: ни один)" in [x for x in ly if x.strip().startswith("(5)")][0], "render_ext: several families that pass are listed, no variant is 'ни один'")
    an_none = _stub_an("old")
    an_none["s"]["family"]["all"][2.0]["DONCHIAN"]["median_share"] = None
    lz = render_ext(dict(res_s, an_old=an_none), windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw).split(chr(10))
    row_none = [x for x in lz if x.strip().startswith("x2") and x.split()[1] == "DONCHIAN"][0].split()
    check(row_none[2] == "-" and row_none[4] == "-" and row_none[3] != "-", "render_ext: a family with no share in the old run has a dash and no shift")
    lz2 = render_ext(dict(res_s, fam_acc=dict(res_s["fam_acc"], TSMOM=dict(res_s["fam_acc"]["TSMOM"], share=None))), windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw).split(chr(10))
    i5z = next(i for i, x in enumerate(lz2) if x.startswith("5. ЧТО СДВИНУЛО"))
    row5z = [x for x in lz2[i5z:i5z + 12] if x.strip().startswith("TSMOM ")][0].split()
    check(row5z[2] == "-" and row5z[4] == "-" and row5z[5] == "-" and row5z[1] != "-" and row5z[3] != "-", "render_ext: table 5 with no share in the accepted arm has dashes for it and for both shifts")
    lz3 = render_ext(dict(res_s, fam_meas=dict(res_s["fam_meas"], TSMOM=dict(res_s["fam_meas"]["TSMOM"], share=None))), windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw).split(chr(10))
    i5y = next(i for i, x in enumerate(lz3) if x.startswith("5. ЧТО СДВИНУЛО"))
    row5y = [x for x in lz3[i5y:i5y + 12] if x.strip().startswith("TSMOM ")][0].split()
    check(row5y[3] == "-" and row5y[5] == "-" and row5y[4] != "-", "render_ext: table 5 with no share in the measured arm has dashes for it and for the cost shift only")
    no_border = render_ext(dict(res_s, fam_meas=dict(res_s["fam_meas"], SEAS=dict(res_s["fam_meas"]["SEAS"], verdict="нет"))), windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw)
    check("слово 'граница'" not in no_border and "слово 'граница' у: SEAS" in text_s, "render_ext: the note about the word 'граница' is there when a family has it and absent when none has")
    many = [("legs9 x%d TSMOM median_share" % k, 0.1, 0.2) for k in range(1, 8)]
    lm = render_ext(dict(res_s, ident=many), windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw)
    check("РАСХОЖДЕНИЯ (7):" in lm and "legs9 x6 TSMOM" in lm and "legs9 x7 TSMOM" not in lm, "render_ext: seven differences are counted and six are listed")
    br_row = " ".join([x for x in t0 if x.strip().startswith("BRENT")][0].split())
    wt_row = " ".join([x for x in t0 if x.strip().startswith("WTI")][0].split())
    check("BRENT Dukascopy + Robo %s %s 750 160 / 150" % (_day(17150), _day(17899)) in br_row and "WTI Dukascopy %s %s 450 450 / 450" % (_day(17150), _day(17599)) in wt_row and "Dukascopy + Robo" not in wt_row,
          "render_ext: table 0 names the source, the first and the last day, the days and the Dukascopy days in total / in the series")
    check("рынков в расширенном наборе 13" in text_s and "вариантов 15" in text_s and "окон T-531 3" in text_s, "render_ext: the stamp counts the markets of the extended set, the variants and the windows")

    def fake_af_none(uni, books, rates_, windows_, registered=None):
        a = _stub_an("old" if books is spl["old"][1] else "meas")
        if books is spl["old"][1]:
            a["s"]["family"]["all"][1.0]["CSM"]["median_share"] = None
        return a
    g["analyse_full"], g["quick_families"] = fake_af_none, (lambda uni, books, rates_, windows_: _stub_quick())
    try:
        res_none = compute(spl, rates, windows, registered="self")
    finally:
        g["analyse_full"], g["quick_families"] = real_af, real_qf
    check(res_none["reg_ok"] is True and res_none["reg"]["CSM"] == (0.0, None, False) and res_none["reg"]["TSMOM"][2] is True, "compute: a mini-run whose old arm has no share for a family registers 0.0 for it (and still passes the control)")
    # ---- the real analysis once (the plumbing against the old instruments), and the run around it
    res = compute(spl, rates, windows, registered="self")
    check(res["reg_ok"] and res["ident"] == [] and set(res["judge"]) == {"1", "2", "3", "4", "5", "6"} and len(res["windows"]) == 3 and [(w["mk_old"], w["mk_new"]) for w in res["windows"]] == [(9, 13), (11, 13), (11, 11)],
          "compute (the real analyses): the legs and CARRY are identical, the six items are judged, one row per window, the markets of the windows are those worked out by hand")
    check(class_table(spl["old"][0], spl["old"][1]) == res["an_old"]["s"]["classes"] and class_table(spl["meas"][0], spl["meas"][1]) == res["an_meas"]["s"]["classes"], "class_table: with the classes of stage 1 it is the class table of S.analyse")
    check(res["cls_ext"]["индексы"]["n"] == 2 and res["cls_ext"]["нефть"]["n"] == 2 and res["cls_old"]["нефть"]["n"] == 1 and res["cls_new"]["нефть"]["n"] == 1 and res["counts_new"][2018] == 13, "compute (the real analyses): the class tables and the market counts")
    real_sum = next(s for s in res["sums_old"].values() if any(r["stats"] for r in s["rows"]))
    stub_sum = _stub_sum("old", 0)
    real_row = next(r for r in real_sum["rows"] if r["stats"])
    check(set(stub_sum) <= set(real_sum) and set(stub_sum["rows"][0]) <= set(real_row) and set(stub_sum["rows"][0]["stats"]) <= set(real_row["stats"]) and set(_stub_an("old")["s"]) <= set(res["an_old"]["s"]) and set(_stub_an("old")["c"]) <= set(res["an_old"]["c"])
          and set(_stub_fam("old", "TSMOM", "all", 0)) <= set(res["an_old"]["s"]["family"]["all"][1.0]["TSMOM"]) and set(_stub_fam("old", "SEAS", "all", 0)) <= set(res["an_old"]["c"]["family"]["all"][1.0]["SEAS"]), "the stub analyses have the shape of the real ones (every key they carry is a key of the old instruments' results)")
    check(any(medians_of(res["sums_old"][v]) != medians_of(res["sums_meas"][v]) for v in VARIANTS_ALL) and any(medians_of(res["sums_old"][v]) == medians_of(res["sums_meas"][v]) for v in VARIANTS_ALL if v[0] in ("CARRYSIGN", "CARRYK")),
          "the synthetic world is not degenerate: the extension changes the numbers of the trend variants and leaves CARRY alone")
    text = render_ext(res, windows, inp, spl, now, {MODULES[0]: (True, "h"), MODULES[1]: (False, "h")}, digests(), raw)
    for head in ("0. ВХОДЫ", "1. РЕГРЕССИЯ", "1б. ЧТО УДЛИНЕНИЕ", "2. СЕМЕЙСТВА", "2б. ТЕ ЖЕ СЕМЕЙСТВА НА ОБЩИХ ОКНАХ", "2в. ТЕ ЖЕ СЕМЕЙСТВА НА ДЕВЯТИ", "3. ВАРИАНТЫ", "4. ПО ОКНАМ", "5. ЧТО СДВИНУЛО", "6. ПО КЛАССАМ", "7. ПРЕДСКАЗАНИЕ predict_1011d", "ЧИТАТЬ ТАК", "ГРАНИЦА КОРПУСА", "ДОЛГ T-577"):
        check(head in text, "render_ext: the section '%s' is there" % head)
    check(text.startswith("T-577 / ЭТАП 1 И 1Б НА УДЛИНЁННОЙ ИСТОРИИ") and now in text and "census c0ffee" in text and "rates badbad" in text, "render_ext: the title with the time and the digests of the inputs")
    check("t577_sieve.py без изменений против HEAD" in text and "t577_carry_seas.py ИЗМЕНЁН против HEAD" in text and "ИДЕНТИЧНО" in text, "render_ext: the proof of the untouched modules is printed per module, the identity of the legs and CARRY is stated")
    check(not any(ch in text for ch in "".join(chr(code) for code in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))) and not any(ch in text_s for ch in "".join(chr(code) for code in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))),
          "render_ext: no non-ASCII math glyph (minus, times, approx, le, ge, plus-minus)")
    check("ВЫБОР ПРИ РЕАЛИЗАЦИИ, НЕ В РЕГИСТРАЦИИ" in text and ("не менее чем %d днях" % ACTIVE_WINDOW_DAYS) in text and "ГРАНИЦА КОРПУСА" in text and "ДОЛГ T-577" in text, "render_ext: the choices of the implementation and the typed limits are in the text")
    ident_bad = [("legs9 x1 TSMOM median_share", 0.1, 0.2)]
    res_bad = dict(res_s, ident=ident_bad)
    check("РАСХОЖДЕНИЯ (1): legs9 x1 TSMOM median_share 0.1000 -> 0.2000" in render_ext(res_bad, windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw), "render_ext: a difference in what the extension cannot touch is named")
    border = dict(res_s, fam_meas=dict(res_s["fam_meas"], SEAS=dict(res_s["fam_meas"]["SEAS"], verdict="граница")))
    check("слово 'граница' у: SEAS" in render_ext(border, windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw), "render_ext: a family with the word 'граница' is named under item (1)")
    res_ctl = compute(spl, rates, windows)
    check(res_ctl["reg_ok"] is False and "an_meas" not in res_ctl and res_ctl["reg_override"] is False, "compute (the real analyses): the registered numbers do not come out of the synthetic world: the control fails and nothing else is computed")
    t_stop = render_ext(res_ctl, windows, inp, spl, now, {m: (True, "h") for m in MODULES}, digests(), raw)
    check("НЕ ПУБЛИКУЕТСЯ" in t_stop and "2. СЕМЕЙСТВА" not in t_stop and "3. ВАРИАНТЫ" not in t_stop and "7. ПРЕДСКАЗАНИЕ" not in t_stop and "1. РЕГРЕССИЯ" in t_stop and "0. ВХОДЫ" in t_stop and "МИНИ-ПРОГОН" not in t_stop,
          "render_ext: a failed control prints the inputs and the control and refuses the rest")
    t_in, w_in = run(write=False, inputs_only=True, inp=inp, rates=rates, windows=windows, raw=raw)
    check(w_in is False and t_in.startswith("0. ВХОДЫ") and "BRENT" in t_in and "aaa111/bbb222" in t_in and "ccc333/ddd444" in t_in and "2016-12-15" in t_in and "1. РЕГРЕССИЯ" not in t_in, "run: inputs_only prints table 0 only (the dates, the digests) and writes nothing")
    real_compute = g["compute"]
    seen_run = []

    def fake_compute(spl_, rates_, windows_, registered_=None):
        seen_run.append((spl_, rates_, windows_, registered_))
        return res

    g["compute"] = fake_compute
    try:
        with tempfile.TemporaryDirectory() as td:
            out_p = os.path.join(td, "ext.txt")
            text2, wrote2 = run(write=True, inp=inp, rates=rates, windows=windows, out_path=out_p, hash_fn=hash_ok, digests_fn=digests, raw=raw, now=now, registered="self")
            check(wrote2 and io.open(out_p, encoding="utf-8").read() == text2, "run: write=True writes the very text it returns")
            out_p2 = os.path.join(td, "ext2.txt")
            text4, wrote4 = run(inp=inp, rates=rates, windows=windows, out_path=out_p2, hash_fn=hash_ok, digests_fn=digests, raw=raw, now=now, registered="self")
            check(wrote4 is True and io.open(out_p2, encoding="utf-8").read() == text4, "run: without the write flag it writes (the default is True)")
            text3, wrote3 = run(write=False, inp=inp, rates=rates, windows=windows, out_path=out_p, hash_fn=hash_ok, digests_fn=digests, raw=raw, now=now)
            check(wrote3 is False and text3 == text2 and io.open(out_p, encoding="utf-8").read() == text2, "run: write=False writes nothing (the file stays as it was)")
    finally:
        g["compute"] = real_compute
    check(len(seen_run) == 3 and seen_run[0][1] is rates and seen_run[0][2] is windows and seen_run[0][3] == "self" and seen_run[1][3] == "self" and seen_run[2][3] is None and set(seen_run[0][0]) == {"old", "acc", "meas"}, "run: the split inputs, the rates, the windows and the registered numbers go to compute")
    check("МИНИ-ПРОГОН" in text2 and text2 == render_ext(res, windows, inp, spl, now, {m: (True, "h1") for m in MODULES}, digests(), raw), "run: the text is the render of the computed result with the proofs of the modules")
    # ---- the command line
    calls = []

    def fake(write=True, inputs_only=False, **kw):
        calls.append((write, inputs_only))
        return ("СЧЁТ НА УДЛИНЁННОЙ ИСТОРИИ НЕ ПУБЛИКУЕТСЯ" if kw.get("stop") else "report text"), write

    import contextlib
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc_help = main([], run_fn=fake)
        rc_in = main(["--inputs-only"], run_fn=fake)
        calls_in = calls[-1]
        rc_nw = main(["--report", "--no-write"], run_fn=fake)
        calls_nw = calls[-1]
        rc_w = main(["--report"], run_fn=fake)
        calls_w = calls[-1]
        rc_stop = main(["--report"], run_fn=lambda write=True, inputs_only=False, **kw: ("... НЕ ПУБЛИКУЕТСЯ ...", write))
    check(rc_help == 0 and calls_in == (False, True) and "usage" in quiet.getvalue() and "T-577 / STAGE 1 AND 1b ON THE EXTENDED HISTORY" in quiet.getvalue(), "main: no flag prints the help and runs nothing; --inputs-only runs the inputs and writes nothing")
    check(rc_in == 0 and rc_nw == 0 and calls_nw == (False, False) and rc_w == 0 and calls_w == (True, False) and "report text" in quiet.getvalue() and "(записано:" in quiet.getvalue(), "main: --report --no-write runs the whole thing and writes nothing, --report writes and says where")
    check(rc_stop == 3, "main: a report that refuses to publish exits with 3")
    print("t577_ext self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None, run_fn=None) -> int:
    run_fn = run_fn or run
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--inputs-only", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.self_test:
        return self_test()
    if a.inputs_only:
        text, _ = run_fn(write=False, inputs_only=True)
        print(text)
        return 0
    if a.report:
        text, written = run_fn(write=not a.no_write)
        print(text)
        if written:
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 0 if "НЕ ПУБЛИКУЕТСЯ" not in text else 3
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
