# -*- coding: utf-8 -*-
"""T-638 DEBT PASS of the index toy (debts (a)-(d) of T-638 toy_result_1103 plus the percent-of-price ladder arm) - ZERO engine.

The machine, the path builder, the floor and the scale rule are scripts/t638_index_toy.py's, imported (nothing re-implemented):
run_side (with its two new modes: pct = the percent-of-price ladder, rate_arr / swap_points = a time-varying mode-5 rate and the
mode-1 FX swap), build_path, evaluate, floor_closed, scale_of. Every number carries DEBT T-645 (the engine cannot run an index CFD).

(d) THE OFFICIAL TOY-VS-TOY FX BASELINE. The 7 live FX legs (AUDCAD, EURCAD, EURUSD, GBPCAD, NZDCHF, NZDUSD, USDJPY) through the SAME
    toy: each leg its OWN champion ladder (both sides, as the live legs run; distances in its own pips, k = one pip), first lot 0.01
    lot, Robo FX swap mode 1 of today (docs/reports/T578_robo_symbols.json, points per lot per night, the Wednesday night x3 = the
    toy's 7/wk count), margin of the lab book (1:500, additive over the two sides, as the engine's history runs), stop-out 50.
    The path: H1 bars built from the T-631 minute mids of the Dukascopy ticks (logs/t631/cell_<LEG>_<era>.npz, built from
    D:/Nevod_tick_cache_duka_hist), exactly as the T-638 reader did: open / high / low / close of the minute mids of the hour, the
    hour's mean spread from the same cell, BID = mid - spread / 2. The 7 legs are joined on ONE account (union of the path points, a leg
    carries its last floating and margin), the joint floor by the closed form of the toy. CLEAN start on every window.
(pct) THE PERCENT-OF-PRICE LADDER: every distance of a basket (steps, takes) times |fill of its knee 1| / |the first fill of the
    window|, fixed at the basket's open (causal); for the indices AND for the FX baseline.
(a) HISTORICAL SWAP: the long index swap per night = -(policy rate in force that night + today's Robo markup), mode 5. Policy rates:
    docs/data/cb_policy_rates.csv, the index currency (US500 / US30 / USTEC: USD target-range midpoint; DE40: the ECB deposit facility
    rate EURDFR, the overnight benchmark of a euro long; JP225: the BoJ rate, JPY). Today's markup = -today's long - the rate in force on
    the day the spec was read (2026-10-09): stated in the report next to the symmetric reading (long, short) = (-(r + m), r - m).
(c) A CLEAN-START FX COMPARATOR ON EACH INDEX WINDOW: no engine documents of the 7-leg portfolio start on the early index windows
    (2013-05-01, 2013-06-01, 2013-10-01, 2013-11-01); logs/t485_hist has the era runs from 2010-05-20 and the T-531 rolling runs from
    2013-07-20 without EURUSD. So the real comparator stays a DEBT T-638 for the engine, and the toy baseline (d) is the comparator; the
    size of the carried-start bias is MEASURED inside the toy (the same toy FX run from 2010-05-20 cut at the index start, the floating
    carried in subtracted, against the clean start).
(b) THE H1 PATH AGAINST TICKS ON 2020-02..2020-05: run only when every month of the window is a finished file in
    D:/Nevod_tick_cache_duka_idx (parquet + quality report; the downloader is never touched); else the missing months are counted.
(b, --tick-window D0 D1) THE SAME COMPARISON ON A FIXED WINDOW (added 03.11, T-638 predict_b_1103 I5b / I5c): US500 only, buy-only,
    7 geometries x (points ladder, percent ladder), today's swap 7/wk, floors at 1:10 / 1:20 / 1:50; the H1 toy against the minute
    toy (T.build_path vs T.build_path_minutes on the same window, clean start at D0): income (price, swap), piggy floor and its date,
    trades, orders, the worst basket. Scale = the mid span's (T.scale_of(..., "mid"), the ladders the mid verdicts used): the points
    ladder at k of the mid span; the percent ladder at k x price(D0) / price(mid start), so that its distances at D0 are the ones the
    mid run had there (lots = the mid run's L1 in both). GUARD before any run: every month of [D0, D1) a finished file (parquet +
    quality report) and DENSE: no H1 traded hour of the window without minute bars from the ticks, and the median count of minutes
    with ticks per traded hour >= W_MIN_MINUTES in every month (named before any number). THE SPLICE: the whole mid span
    2015-01-20..2022-05-01 on H1 bars with the window replaced by the minute bars (gap rule 60 s inside the window, 1 h outside) against
    the plain H1 mid run, both ladders x both swaps - the mid verdicts' own numbers with the crash on minutes.

VERDICT: per index x span (early, mid), buy-only (points / percent ladder x today's / historical swap), 7 transplanted geometries each,
against the FX toy baseline of the SAME ladder rule on the SAME window: won / lost / tied per geometry (tie band 0.02 of the
comparator's |yearly|), the income split (price, swap) and the floor, trades; scripts/verdict_table.py tables; leg_or_law per
span x ladder x swap over the five indices. Main cells: floor at 1:20, swap 7/wk (the instrument's).

    python -X utf8 scripts/t638_index_toy2.py --self-test
    python -X utf8 scripts/t638_index_toy2.py --mini            # judged mini-run: US500 mid, 2 geometries, 2 FX legs
    python -X utf8 scripts/t638_index_toy2.py --report --write docs/reports/T638_index_toy_debts.txt
    python -X utf8 scripts/t638_index_toy2.py --tick-window 2020-01-02 2020-07-01 --write docs/reports/T638_crash_window_ticks.txt

table:ok - the run-result tables go through scripts/verdict_table.py (section 7); the compact tables are medians over the 7 geometries
  with trades and the income split, stated as such.
rank:ok - nothing is selected: all 7 geometries reported with their median; no candidate is ranked.
leg:ok - the unit is the index; the cross-index words come from leg_or_law.judge.
money:ok - the floor is t638_index_toy.floor_closed (the fixed point of t268_mutual_aid.withdrawal_machine, mode tp), checked there
  against t354_short_ladder.piggy_capital; the joint FX floor is checked here against the machine on one window.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import io
import json
import os
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t638_index_toy as T   # noqa: E402

RATES_CSV = os.path.join(ROOT, "docs", "data", "cb_policy_rates.csv")
T631_DIR = os.path.join(ROOT, "logs", "t631")
TOY_JSON = os.path.join(ROOT, "docs", "reports", "T638_index_toy.json")
READER_FX = os.path.join(ROOT, "logs", "t638_reader", "fx_toy.json")
CACHE = os.path.join(ROOT, "logs", "t638")
CCY = {"US500": "USD", "US30": "USD", "USTEC": "USD", "DE40": "EURDFR", "JP225": "JPY"}
SPEC_DAY = "2026-10-09"               # docs/reports/T578_robo_symbols.json read_at 2026-10-09T11:51:53
FX_LOT = 0.01
FX_LEV = 500.0
LADDERS = ("pts", "pct")
SWAPS = ("today", "hist")
LAD_NAME = {"pts": "points ladder", "pct": "percent ladder"}
SW_NAME = {"today": "today's swap", "hist": "historical swap"}
B_WINDOW = ("2020-02", "2020-05")     # (b): the window that sets the mid floors
MAIN_LEV, MAIN_BOUND, TIE, MATERIAL = T.MAIN_LEV, T.MAIN_BOUND, T.TIE, T.MATERIAL
W_MIN_MINUTES = 50                    # --tick-window density guard: median minutes with ticks per traded H1 hour, every month (named before any number)
DEBTS_JSON = os.path.join(ROOT, "docs", "reports", "T638_index_toy_debts.json")
PRED_B = [
    ("I5b", 0.60, "on the floor-setting window 2020-01-02..2020-07-01 the H1-bar toy differs from the same toy on US500 minute mids from the "
                  "ticks by more than 10 percent in the piggy floor (median over the 7 transplanted geometries, buy-only, points ladder, 1:20, "
                  "swap 7/wk)"),
    ("I5c", 0.55, "the bar toy's floor is the LARGER one (it fills knees at bar extremes in the adverse order)"),
]
PRED = [
    ("J1", 0.60, "with the FX legs run through the SAME toy (official toy-vs-toy baseline) and the percent-of-price ladder, buy-only indices "
                 "beat the FX toy on 2015-22 on at least 4 of 5 indices"),
    ("J2", 0.55, "the historical long swap (policy rates of the years plus today's markup) raises the 2015-22 yearly ratio of every US index "
                 "by more than 0.01 against today's swap"),
    ("J3", 0.50, "a clean-start FX comparator on each index window turns US500 early from won to lost against the real FX portfolio"),
    ("J4", 0.70, "the per-index word against the FX toy on 2015-22 is СВОЙСТВО ПАРЫ (5 indices cannot reach ЗАКОН), with USTEC the exception "
                 "that loses"),
]
CAVEATS = (
    ("DEBT T-645", "every number is a zero-engine toy on both sides of the comparison (index and FX); the toy reproduces the real FX legs "
     "within 25 percent on 2 of 21 leg-eras (T-640), so toy-vs-toy is the only lawful pairing here and the engine's answer is T-645's"),
    ("DEBT T-638", "(c) the real FX 7-leg portfolio has no clean-started engine run on the early index windows (2013-05-01 / 06-01 / 10-01 / "
     "11-01); the early comparator here is the toy baseline, whose own carried-start bias is printed; the engine run is owed by T-638"),
    ("DEBT T-638", "the FX baseline keeps TODAY's FX swaps (mode 1 points of 2026-10-09) on 2010-2022: a historical FX swap (rate differentials "
     "plus markup) is not modelled, while the index arm gets one under (a)"),
    ("DEBT T-639", "the index long gets no dividend adjustment (US500, US30, USTEC, JP225 are price indices); the bars end 2022-06-30, mid "
     "is cut at 2022-05-01"),
    ("ГРАНИЦА КОРПУСА", "Robo's historical index swap table is recorded nowhere: the historical swap is a MODEL (policy rate + today's "
     "markup), the markup of 2013-2022 is unknowable"),
    ("ГРАНИЦА КОРПУСА", "one path per index and per FX leg; the five indices share their worst events (2014-10, 2020-03, USTEC 2022); the "
     "early span is 1.1-1.6 years"),
)


def _ep(s) -> int:
    return T._ep(s)


def _day(t) -> str:
    return T._day(t)


# ============================================================================== (a) policy rates and the markup
def rate_table(path: str = RATES_CSV) -> dict:
    """{currency: (epochs ascending, rates)} - the rate in force from its effective_date on."""
    out = {}
    with io.open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.setdefault(r["currency"], []).append((_ep(r["effective_date"]), float(r["rate_pct"])))
    return {k: (np.array([e for e, _ in sorted(v)], dtype=np.int64), np.array([x for _, x in sorted(v)])) for k, v in out.items()}


def rate_at(tab: dict, ccy: str, epochs) -> np.ndarray:
    e, r = tab[ccy]
    epochs = np.asarray(epochs, dtype=np.int64)
    i = np.searchsorted(e, epochs, side="right") - 1
    if (i < 0).any():
        raise ValueError("%s: a date before the first rate row" % ccy)
    return r[i]


def markup(sym: str, terms: dict, tab: dict) -> dict:
    """Today's markup over the policy rate in force on the spec day; and the symmetric reading of the (long, short) pair."""
    L, S = float(terms["swap_long"]), float(terms["swap_short"])
    r = float(rate_at(tab, CCY[sym], [_ep(SPEC_DAY)])[0])
    return {"ccy": CCY[sym], "rate_today": r, "m_long": -L - r, "m_short": r - S, "r_sym": (S - L) / 2.0, "m_sym": -(L + S) / 2.0,
            "long": L, "short": S}


def hist_long_rate(path: dict, sym: str, mk: dict, tab: dict) -> np.ndarray:
    """The long's annual percent per path point: -(policy rate at that point + today's long markup)."""
    return -(rate_at(tab, CCY[sym], path["E"]) + mk["m_long"])


# ============================================================================== (d) the FX legs through the toy
def fx_terms(sym: str) -> dict:
    with io.open(T.SPEC, encoding="utf-8") as f:
        s = {x["name"]: x for x in json.load(f)["symbols"]}[sym]
    ts, tv = float(s["trade_tick_size"]), float(s["trade_tick_value"])
    if int(s["swap_mode"]) != 1:
        raise ValueError("%s: swap mode %s, the FX baseline models mode 1 only" % (sym, s["swap_mode"]))
    return {"swap_long": float(s["swap_long"]), "swap_short": float(s["swap_short"]), "point": ts, "upp": tv / ts,
            "mult": FX_LOT * tv / ts, "pip": 0.01 if sym.endswith("JPY") else 0.0001}


def fx_bars_from_minutes(m_epoch_min, m_mid, h_epoch_min, h_spread) -> dict:
    """H1 BID bars from minute mids (the T-638 reader's rule): o/h/l/c of the mids of the hour, the hour's spread (a missing or non-positive
    one takes the median), BID = mid - spread / 2."""
    em = np.asarray(m_epoch_min, dtype=np.int64)
    mm = np.asarray(m_mid, dtype=float)
    hr = em // 60
    st = np.concatenate(([0], np.flatnonzero(np.diff(hr)) + 1))
    en = np.append(st[1:] - 1, hr.size - 1)
    o, c = mm[st], mm[en]
    hi, lo = np.maximum.reduceat(mm, st), np.minimum.reduceat(mm, st)
    t = (hr[st] * 3600).astype(np.int64)
    he = (np.asarray(h_epoch_min, dtype=np.int64) * 60)
    hs = np.asarray(h_spread, dtype=float)
    j = np.searchsorted(he, t)
    s = np.full(t.size, np.nan)
    ok = (j < he.size)
    ok[ok] = he[j[ok]] == t[ok]
    s[ok] = hs[j[ok]]
    med = float(np.nanmedian(hs))
    s = np.where(np.isfinite(s) & (s > 0), s, med)
    return {"time": t, "open": o - s / 2, "high": hi - s / 2, "low": lo - s / 2, "close": c - s / 2, "spread": s}


def fx_bars(sym: str, era: str) -> dict:
    z = np.load(os.path.join(T631_DIR, "cell_%s_%s.npz" % (sym, era)))
    return fx_bars_from_minutes(z["m_epoch"], z["m_mid"], z["h_epoch"], z["h_spread"])


def fx_leg(bars: dict, a: int, b: int, geo: dict, ft: dict, pct: bool) -> dict:
    """One FX leg, both sides, on [a, b): money series per path point (floating incl. accrued swap 7/wk), margin, cycles, income split."""
    path = T.build_path(bars, a, b, "natural")
    runs = [T.run_side(path, geo[side], ft["pip"], side, 0.0, pct=pct, swap_points=ft["swap_long" if side == "buy" else "swap_short"],
                       point=ft["point"]) for side in ("buy", "sell")]
    ser = T.arm_series(path, runs, MAIN_BOUND)
    mult = ft["mult"]
    mg = (runs[0]["W"] + runs[1]["W"]) * path["PM"] * mult / FX_LEV
    t_price = sum(float(r["c_p"][-1]) for r in runs)
    t_swap = sum(float(r["c_s7"][-1]) for r in runs)
    return {"E": path["E"], "fl": ser["fl"] * mult, "mg": mg, "at": path["E"][ser["at"]], "profit": ser["profit"] * mult,
            "price": (float(ser["price"].sum()) + t_price) * mult, "swap": (float(ser["swap"].sum()) + t_swap) * mult,
            "terminal": (t_price + t_swap) * mult, "trades": int(ser["at"].size), "orders": int(sum(r["orders"] for r in runs)),
            "a": a, "b": b}


def cut_leg(lg: dict, a: int, b: int) -> dict:
    """The leg seen from a (t508._cut + _row_of semantics): points and cycles in [a, b), the floating carried in at a (fl0) subtracted
    from the income, the floor measured on the cut series (open baskets carried in stay in the floating)."""
    sel = (lg["E"] >= a) & (lg["E"] < b)
    before = np.flatnonzero(lg["E"] < a)
    fl0 = float(lg["fl"][before[-1]]) if before.size else 0.0
    cs = (lg["at"] >= a) & (lg["at"] < b)
    closed = float(lg["profit"][cs].sum())
    term = float(lg["fl"][sel][-1])
    return {"E": lg["E"][sel], "fl": lg["fl"][sel], "mg": lg["mg"][sel], "at": lg["at"][cs], "profit": lg["profit"][cs],
            "income_cut": closed + term - fl0, "fl0": fl0, "trades": int(cs.sum()), "terminal": term - fl0, "a": a, "b": b}


def joint(legs: list, a: int, b: int, incomes=None) -> dict:
    """The legs on ONE account: union of the points, each leg carries its last floating and margin; the toy's closed-form floor."""
    allE = np.unique(np.concatenate([l["E"] for l in legs]))
    FL = np.zeros(allE.size)
    MG = np.zeros(allE.size)
    for l in legs:
        idx = np.searchsorted(l["E"], allE, side="right") - 1
        ok = idx >= 0
        FL[ok] += l["fl"][idx[ok]]
        MG[ok] += l["mg"][idx[ok]]
    at = np.concatenate([np.searchsorted(allE, l["at"]) for l in legs])
    pr = np.concatenate([l["profit"] for l in legs])
    flr, k = T.floor_closed(FL, MG, at, pr)
    years = (b - a) / T.YEAR_S
    inc = float(sum(incomes)) if incomes is not None else float(sum(l["price"] + l["swap"] for l in legs))
    closed = float(pr.sum())
    return {"income": inc, "floor": flr, "yearly": (inc / years) / flr if flr > 0 else None, "trades": int(at.size), "closed": closed,
            "terminal": inc - closed, "floor_at": _day(allE[k]), "years": years, "_ser": (allE, FL, MG, at, pr),
            "sum_leg_floors": None}


def fx_window(geos: dict, cache: dict, era: str, a: int, b: int, pct: bool, ft_all: dict) -> dict:
    legs = []
    per = {}
    for sym in T.LEGS:
        if (sym, era) not in cache:
            cache[(sym, era)] = fx_bars(sym, era)
        lg = fx_leg(cache[(sym, era)], a, b, geos[sym], ft_all[sym], pct)
        own, _k = T.floor_closed(lg["fl"], lg["mg"], np.searchsorted(lg["E"], lg["at"]), lg["profit"])
        years = (b - a) / T.YEAR_S
        inc = lg["price"] + lg["swap"]
        per[sym] = {"income": inc, "price": lg["price"], "swap": lg["swap"], "floor": own, "trades": lg["trades"],
                    "yearly": (inc / years) / own if own > 0 else None}
        legs.append(lg)
    j = joint(legs, a, b)
    j["legs"] = per
    j["sum_leg_floors"] = float(sum(v["floor"] for v in per.values()))
    j["price"] = float(sum(v["price"] for v in per.values()))
    j["swap"] = float(sum(v["swap"] for v in per.values()))
    j["_legs"] = legs
    return j


def fx_carried(full: dict, a: int, b: int) -> dict:
    """The toy FX portfolio run from the era start, seen from a: the comparator's construction of the T-638 report, inside the toy."""
    cl = [cut_leg(l, a, b) for l in full["_legs"]]
    j = joint(cl, a, b, incomes=[c["income_cut"] for c in cl])
    j["fl0"] = float(sum(c["fl0"] for c in cl))
    return j


# ============================================================================== the index arms
def index_study(sym: str, geos: dict, tab: dict, legs=T.LEGS, log=print) -> dict:
    bars = T.load_bars(sym)
    cov = T.coverage(bars)
    terms = T.spec_terms(sym)
    mk = markup(sym, terms, tab)
    out = {"terms": {k: terms[k] for k in ("swap_long", "swap_short", "usd_per_point")}, "markup": mk, "real_start": T.real_start(cov),
           "spans": {}}
    for span in T.SPANS:
        a, b = T.span_window(cov, span)
        sc = T.scale_of(bars, cov, geos, span)
        path = T.build_path(bars, a, b, "natural")
        hr = hist_long_rate(path, sym, mk, tab)
        nights = path["n7"] > 0
        S = {"a": _day(a), "b": _day(b), "p0": sc["p0"], "p_end": float(bars["close"][(bars["time"] >= a) & (bars["time"] < b)][-1]),
             "hist_rate_mean": float(np.mean(hr[np.flatnonzero(nights) - 1])) if nights.any() else None, "cells": {}}
        for leg in legs:
            k = sc["k"][leg]
            L1 = T.USD_PER_PIP / (terms["usd_per_point"] * k)
            mult = L1 * terms["usd_per_point"]
            cell = {}
            for lad in LADDERS:
                for sw in SWAPS:
                    rb = T.run_side(path, geos[leg]["buy"], k, "buy", terms["swap_long"], pct=(lad == "pct"),
                                    rate_arr=hr if sw == "hist" else None)
                    ev = T.evaluate(path, [rb], mult)
                    cell["%s|%s" % (lad, sw)] = ev
            S["cells"][leg] = cell
        out["spans"][span] = S
        log("[t638b] %s %s %s..%s: buy pts/today med %.3f pts/hist %.3f pct/today %.3f pct/hist %.3f" % (
            sym, span, S["a"], S["b"], *[_med([S["cells"][l]["%s|%s" % (lad, sw)][MAIN_BOUND]["yearly"][MAIN_LEV] for l in legs]) or float("nan")
                                         for lad in LADDERS for sw in SWAPS]))
    return out


# ============================================================================== (b) ticks on the 2020 window
def b_status(d: str = T.TICKS) -> dict:
    """Finished US500 months (a parquet AND its quality report, the fetcher publishes by os.replace) and the B_WINDOW months missing."""
    have = {}
    for p in glob.glob(os.path.join(d, "%s_*.parquet" % T.TICK_FEED["US500"])):
        if os.path.exists(p + ".quality.json"):
            have[os.path.basename(p).split("_")[1][:7]] = p
    y0, m0 = int(B_WINDOW[0][:4]), int(B_WINDOW[0][5:])
    y1, m1 = int(B_WINDOW[1][:4]), int(B_WINDOW[1][5:])
    want = []
    y, m = y0, m0
    while (y, m) <= (y1, m1):
        want.append("%04d-%02d" % (y, m))
        y, m = (y + (m == 12), m % 12 + 1)
    return {"have_last": max(have) if have else None, "n_have": len(have), "want": want, "missing": [w for w in want if w not in have],
            "files": [have[w] for w in want if w in have]}


def b_check(geos: dict, st: dict, log=print) -> dict:
    """The H1 toy against the minute toy on B_WINDOW for US500, buy-only, both ladders, today's swap, mid scale (the mid ladders)."""
    bars = T.load_bars("US500")
    cov = T.coverage(bars)
    terms = T.spec_terms("US500")
    mb = T.minute_bars(st["files"], log=log)
    a = _ep(st["want"][0] + "-01")
    y, m = int(st["want"][-1][:4]), int(st["want"][-1][5:])
    b = _ep("%04d-%02d-01" % (y + (m == 12), m % 12 + 1))
    sc = T.scale_of(bars, cov, geos, "mid")
    ph = T.build_path(bars, a, b, "natural")
    pm = T.build_path_minutes(mb, a, b, "natural")
    out = {"window": [_day(a), _day(b)], "hour_check": T.hour_check(mb, bars), "rows": {}}
    for leg in T.LEGS:
        k = sc["k"][leg]
        mult = T.USD_PER_PIP / (terms["usd_per_point"] * k) * terms["usd_per_point"]
        row = {}
        for lad in LADDERS:
            for name, p in (("h1", ph), ("m1", pm)):
                rb = T.run_side(p, geos[leg]["buy"], k, "buy", terms["swap_long"], pct=(lad == "pct"))
                ev = T.evaluate(p, [rb], mult)
                row["%s|%s" % (lad, name)] = {"income": ev[MAIN_BOUND]["income"], "floor": ev[MAIN_BOUND]["floor"][MAIN_LEV],
                                              "floor_at": ev[MAIN_BOUND]["floor_at"][MAIN_LEV], "trades": ev["trades"]}
        out["rows"][leg] = row
    return out


# ============================================================================== (b) --tick-window: a fixed window, H1 against minutes
def _months(d0: str, d1: str) -> list:
    """YYYY-MM of every month touched by [d0, d1)."""
    e1 = _ep(d1) - 1
    y1, m1 = int(_day(e1)[:4]), int(_day(e1)[5:7])
    y, m = int(d0[:4]), int(d0[5:7])
    out = []
    while (y, m) <= (y1, m1):
        out.append("%04d-%02d" % (y, m))
        y, m = (y + (m == 12), m % 12 + 1)
    return out


def window_status(d0: str, d1: str, d: str = T.TICKS) -> dict:
    """Finished US500 month files (parquet AND its quality report) for [d0, d1), plus the next month's file when finished (a broker-time
    month ends 2-3 hours before the UTC month: its first hours belong to the UTC month before). The downloader is never touched."""
    have = {}
    for p in glob.glob(os.path.join(d, "%s_*.parquet" % T.TICK_FEED["US500"])):
        if os.path.exists(p + ".quality.json"):
            have[os.path.basename(p).split("_")[1][:7]] = p
    want = _months(d0, d1)
    y, m = int(want[-1][:4]), int(want[-1][5:])
    nxt = "%04d-%02d" % (y + (m == 12), m % 12 + 1)
    return {"want": want, "missing": [w for w in want if w not in have], "files": [have[w] for w in want if w in have],
            "tail": [have[nxt]] if nxt in have else [], "next": nxt}


def tick_counts(files: list) -> dict:
    """{UTC hour epoch: tick count} from the time column of the tick files (server time back to UTC, T.server_to_utc)."""
    import pandas as pd
    out = {}
    for p in files:
        u = T.server_to_utc(pd.read_parquet(p, columns=["time"])["time"].to_numpy("datetime64[ns]").astype(np.int64))
        h, n = np.unique(u // 3600 * 3600, return_counts=True)
        for x, c in zip(h.tolist(), n.tolist()):
            out[x] = out.get(x, 0) + c
    return out


def window_density(mb: dict, bars: dict, a: int, b: int, counts: dict | None = None) -> dict:
    """Per UTC month of [a, b): H1 traded hours, H1 hours without minute bars, minute hours without an H1 bar, the median count of minutes
    per H1 hour and of ticks per hour; dense = no H1 hour without minutes and the median minutes >= W_MIN_MINUTES in every month."""
    ht = bars["time"][(bars["time"] >= a) & (bars["time"] < b)]
    mt = mb["time"][(mb["time"] >= a) & (mb["time"] < b)]
    mh, mn = np.unique(mt // 3600 * 3600, return_counts=True)
    per_h = dict(zip(mh.tolist(), mn.tolist()))
    hs = set(ht.tolist())
    rows = {}
    for mon in sorted(set(T._mon(x) for x in ht.tolist())):
        H = [x for x in ht.tolist() if T._mon(x) == mon]
        M = [x for x in mh.tolist() if T._mon(x) == mon]
        r = {"h1": len(H), "h1_no_min": sum(1 for x in H if x not in per_h), "min_no_h1": sum(1 for x in M if x not in hs),
             "min_per_h": float(np.median([per_h.get(x, 0) for x in H])) if H else 0.0,
             "ticks_per_h": float(np.median([counts.get(x, 0) for x in H])) if (H and counts) else None}
        r["dense"] = r["h1_no_min"] == 0 and r["min_per_h"] >= W_MIN_MINUTES
        rows[mon] = r
    return {"months": rows, "dense": bool(rows) and all(r["dense"] for r in rows.values())}


def splice_bars(bars: dict, mb: dict, a: int, b: int) -> dict:
    """H1 bars outside [a, b) and minute bars inside it, time-sorted, with is_min per row."""
    keep = (bars["time"] < a) | (bars["time"] >= b)
    ins = (mb["time"] >= a) & (mb["time"] < b)
    out = {k: np.concatenate([np.asarray(bars[k])[keep], np.asarray(mb[k])[ins]])
           for k in ("time", "open", "high", "low", "close", "spread", "spread_valid", "mon")}
    im = np.r_[np.zeros(int(keep.sum()), dtype=bool), np.ones(int(ins.sum()), dtype=bool)]
    o = np.argsort(out["time"], kind="stable")
    out = {k: v[o] for k, v in out.items()}
    out["is_min"] = im[o]
    out["sym"] = bars.get("sym", "US500")
    return out


def build_path_splice(sp: dict, a: int, b: int, order: str = "natural") -> dict:
    """T.build_path on the spliced rows, then the minute rows get T.build_path_minutes' point times (+0/15/30/45 s) and its gap rule (a hole
    over 60 s between two minute rows); a pair with an H1 row keeps the H1 rule (over 1 h). Swap nights are T.build_path's (UTC midnights)."""
    p = T.build_path(sp, a, b, order)
    sel = (sp["time"] >= a) & (sp["time"] < b)
    t = sp["time"][sel]
    im = sp["is_min"][sel]
    off = np.where(im[:, None], np.array([0, 15, 30, 45])[None, :], np.array([0, 900, 1800, 2700])[None, :])
    p["E"] = (t[:, None] + off).ravel()
    G = np.zeros(4 * t.size, dtype=np.int8)
    G[0] = 1
    G[4::4] = (np.diff(t) > np.where(im[1:] & im[:-1], 60, 3600)).astype(np.int8)
    p["G"] = G
    return p


def _slim(ev: dict) -> dict:
    B = ev[MAIN_BOUND]
    return {"income": B["income"], "price": B["price"], "swap": B["swap"], "floor": dict(B["floor"]), "floor_at": dict(B["floor_at"]),
            "yearly": dict(B["yearly"]), "trades": ev["trades"], "orders": ev["orders"], "knees_max": ev["knees_max"],
            "loss_baskets": B["loss_baskets"], "worst": dict(ev["worst"])}


def window_check(geos: dict, st: dict, d0: str, d1: str, legs=T.LEGS, splice: bool = True, log=print) -> dict:
    """US500, buy-only: the H1 toy against the minute toy on [d0, d1) per geometry x ladder; then the mid span with the window spliced in."""
    bars = T.load_bars("US500")
    cov = T.coverage(bars)
    terms = T.spec_terms("US500")
    a, b = _ep(d0), _ep(d1)
    files = st["files"] + st["tail"]
    mb = T.minute_bars(files, log=log)
    dens = window_density(mb, bars, a, b, tick_counts(files))
    hc = T.hour_check({k: (v[(mb["time"] >= a) & (mb["time"] < b)] if isinstance(v, np.ndarray) else v) for k, v in mb.items()},
                      {k: (v[(bars["time"] >= a) & (bars["time"] < b)] if isinstance(v, np.ndarray) else v) for k, v in bars.items()})
    mi = (mb["time"] >= a) & (mb["time"] < b)
    mh_, inv = np.unique(mb["time"][mi] // 3600 * 3600, return_inverse=True)
    mlo = np.full(mh_.size, np.inf)
    np.minimum.at(mlo, inv, mb["low"][mi])
    blo = dict(zip(bars["time"].tolist(), bars["low"].tolist()))
    hc["low_common"] = int(sum(1 for x in mh_.tolist() if x in blo))
    hc["low_equal"] = int(sum(1 for x, v in zip(mh_.tolist(), mlo.tolist()) if x in blo and abs(blo[x] - v) < 1e-3 + 1e-9))
    out = {"window": [d0, d1], "files": [os.path.basename(f) for f in files], "density": dens, "hour_check": hc, "legs": list(legs)}
    if not dens["dense"]:
        out["refused"] = "the tick months are not dense: %s" % ", ".join(m for m, r in dens["months"].items() if not r["dense"])
        return out
    sc = T.scale_of(bars, cov, geos, "mid")
    pa = T.start_price(bars, a)
    out.update({"p0_mid": sc["p0"], "p_window": pa, "pct_k_factor": pa / sc["p0"], "sd_log": sc["sd_log"],
                "minutes": int(((mb["time"] >= a) & (mb["time"] < b)).sum())})
    ph = T.build_path(bars, a, b, "natural")
    pm = T.build_path_minutes(mb, a, b, "natural")
    out["points"] = {"h1": int(ph["P"].size), "m1": int(pm["P"].size)}
    rows = {}
    for leg in legs:
        k = sc["k"][leg]
        mult = T.USD_PER_PIP / (terms["usd_per_point"] * k) * terms["usd_per_point"]
        rows[leg] = {"k": k, "nmax": int(geos[leg]["buy"]["nmax"])}
        for lad in LADDERS:
            kk = k if lad == "pts" else k * out["pct_k_factor"]
            for name, p in (("h1", ph), ("m1", pm)):
                rb = T.run_side(p, geos[leg]["buy"], kk, "buy", terms["swap_long"], pct=(lad == "pct"))
                rows[leg]["%s|%s" % (lad, name)] = _slim(T.evaluate(p, [rb], mult))
        r, q = rows[leg]["pts|h1"], rows[leg]["pts|m1"]
        log("[t638w] %s pts: income H1 %.0f M1 %.0f floor 1:20 H1 %.0f M1 %.0f trades %d / %d" % (
            leg, r["income"], q["income"], r["floor"][MAIN_LEV], q["floor"][MAIN_LEV], r["trades"], q["trades"]))
    out["rows"] = rows
    if splice:
        A, B = T.span_window(cov, "mid")
        sp = splice_bars(bars, mb, a, b)
        pH = T.build_path(bars, A, B, "natural")
        pS = build_path_splice(sp, A, B, "natural")
        tab = rate_table()
        mk = markup("US500", terms, tab)
        hr = {"h1": hist_long_rate(pH, "US500", mk, tab), "sp": hist_long_rate(pS, "US500", mk, tab)}
        S = {"a": _day(A), "b": _day(B), "rows": {}}
        for leg in legs:
            k = sc["k"][leg]
            mult = T.USD_PER_PIP / (terms["usd_per_point"] * k) * terms["usd_per_point"]
            S["rows"][leg] = {}
            for lad in LADDERS:
                for sw in SWAPS:
                    for name, p in (("h1", pH), ("sp", pS)):
                        rb = T.run_side(p, geos[leg]["buy"], k, "buy", terms["swap_long"], pct=(lad == "pct"),
                                        rate_arr=hr[name] if sw == "hist" else None)
                        S["rows"][leg]["%s|%s|%s" % (lad, sw, name)] = _slim(T.evaluate(p, [rb], mult))
        if os.path.exists(DEBTS_JSON):
            with io.open(DEBTS_JSON, encoding="utf-8") as f:
                J = json.load(f)["study"]
            cells = J["idx"]["US500"]["spans"]["mid"]["cells"]
            S["repro"] = max(abs(S["rows"][l]["%s|%s|h1" % (lad, sw)]["yearly"][MAIN_LEV] - cells[l]["%s|%s" % (lad, sw)][MAIN_BOUND]["yearly"][str(MAIN_LEV)])
                             for l in legs for lad in LADDERS for sw in SWAPS)
            S["fx"] = {lad: J["fx"][lad]["mid|%s" % S["a"]]["yearly"] for lad in LADDERS}
            S["real_fx"] = J["real_fx"]["US500|mid"]["yearly"]
        out["splice"] = S
    return out


def score_b(W: dict) -> list:
    """I5b / I5c on the points ladder, 1:20, 7/wk: d = H1 floor / M1 floor - 1 per geometry."""
    if not W.get("rows"):
        return [("I5b", None, "not scorable: %s" % W.get("refused", "no rows")), ("I5c", None, "not scorable")]
    d = [W["rows"][l]["pts|h1"]["floor"][MAIN_LEV] / W["rows"][l]["pts|m1"]["floor"][MAIN_LEV] - 1.0 for l in W["legs"]]
    mh = _med([W["rows"][l]["pts|h1"]["floor"][MAIN_LEV] for l in W["legs"]])
    mm = _med([W["rows"][l]["pts|m1"]["floor"][MAIN_LEV] for l in W["legs"]])
    med_abs, med_sgn = float(np.median(np.abs(d))), float(np.median(d))
    up = sum(1 for x in d if x > 0)
    return [("I5b", med_abs > 0.10, "median |H1 / M1 - 1| of the floor %.2f percent (signed median %+.3f; medians H1 %.0f / M1 %.0f = %+.2f percent); "
             "per geometry %s" % (100 * med_abs, 100 * med_sgn, mh, mm, 100 * (mh / mm - 1), " ".join("%+.2f" % (100 * x) for x in d))),
            ("I5c", med_sgn > 0, "the H1 floor is larger on %d of %d geometries, signed median %+.3f percent (%.0f USD on the median geometry's "
             "floor): the sign holds, the size is %s the 10 percent of I5b" % (up, len(d), 100 * med_sgn, med_sgn * mm,
                                                                              "far below" if abs(med_sgn) < 0.01 else "below" if abs(med_sgn) <= 0.10 else "above"))]


def reading_window(W: dict) -> list:
    """What the H1-vs-minute difference implies for the mid verdicts of T-638 (US500), computed from the numbers above."""
    L = ["6. READING: WHAT IT MEANS FOR THE T-638 VERDICTS (US500 mid; numerator and denominator separately)"]
    if not W.get("rows"):
        return L + ["   nothing was run"]
    legs = W["legs"]
    for lad in LADDERS:
        fw = [abs(W["rows"][l]["%s|h1" % lad]["floor"][MAIN_LEV] / W["rows"][l]["%s|m1" % lad]["floor"][MAIN_LEV] - 1) for l in legs]
        full = sum(1 for l in legs for n in ("h1", "m1") if W["rows"][l]["%s|%s" % (lad, n)]["worst"]["knees"] == W["rows"][l]["nmax"])
        L.append("   * %s, window: floor differs by at most %.1f percent on any geometry (median %.2f); the worst basket of every run is the deepest "
                 "possible basket - the whole ladder filled and frozen, all knees (%d of %d runs), at its low dated %s; the H1 low is the minutes' low (section 1) and "
                 "the knees fill at their levels on both paths, so the floor sees the path inside the hour only through which knees were open "
                 "before the fall and the fills at gaps - the residual above" % (
                     LAD_NAME[lad], 100 * max(fw), 100 * float(np.median(fw)), full, 2 * len(legs),
                     ", ".join(sorted(set(W["rows"][l]["%s|%s" % (lad, n)]["worst"]["worst"] for l in legs for n in ("h1", "m1"))))))
    S = W.get("splice")
    if not S:
        return L
    flips, same = [], 0
    for arm, wd in S["words"].items():
        for ref, (i, j) in (("FX toy", (0, 2)), ("real FX", (4, 6))):
            if wd[i] != wd[j]:
                flips.append("%s against the %s: %s -> %s (per geometry %s -> %s)" % (arm, ref, wd[i], wd[j], "%d/%d/%d" % wd[i + 1], "%d/%d/%d" % wd[j + 1]))
            else:
                same += 1
    dfl = [S["rows"][l]["%s|%s|sp" % (lad, sw)]["floor"][MAIN_LEV] / S["rows"][l]["%s|%s|h1" % (lad, sw)]["floor"][MAIN_LEV] - 1
           for l in legs for lad in LADDERS for sw in SWAPS]
    dinc = [(S["rows"][l]["%s|%s|sp" % (lad, sw)]["income"] - S["rows"][l]["%s|%s|h1" % (lad, sw)]["income"]) / S["rows"][l]["%s|%s|h1" % (lad, sw)]["floor"][MAIN_LEV]
            for l in legs for lad in LADDERS for sw in SWAPS]
    big = sorted(((abs(x), l, lad, sw, x) for x, (l, lad, sw) in zip(dinc, [(l, lad, sw) for l in legs for lad in LADDERS for sw in SWAPS])), reverse=True)[:3]
    L.append("   * splice, mid span: the DENOMINATOR (floor) moves by at most %.1f percent over %d cells (median |d| %.2f); the NUMERATOR (income)"
             " moves by a median %.2f percent of the floor, the largest %s" % (
                 100 * max(abs(x) for x in dfl), len(dfl), 100 * float(np.median(np.abs(dfl))), 100 * float(np.median(np.abs(dinc))),
                 "; ".join("%s %s/%s %+.1f percent" % (l, lad, sw, 100 * x) for _a, l, lad, sw, x in big)))
    L.append("   * the median words (%d arm x comparator pairs): %d unchanged%s" % (
        len(S["words"]) * 2, same, (", changed: " + "; ".join(flips)) if flips else ", none changed"))
    return L


def render_window(W: dict, now: str, mini_txt: str = "") -> str:
    L = []
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t638_index_toy2.py --tick-window %s %s, %s (by date); zero engine; ticks D:/Nevod_tick_cache_duka_idx" % (
        W["window"][0], W["window"][1], now))
    L.append("  (finished month files only: %s); bars D:/Nevod_duka_bars/bars/US500_H1.parquet + US500_ASK_H1.parquet; geometry" % ", ".join(W["files"]))
    L.append("  docs/reports/T632_ladder_scale.json + t594 takes; terms docs/reports/T578_robo_symbols.json; the machine scripts/t638_index_toy.py")
    L.append("  (imported); the mid verdict numbers read from docs/reports/T638_index_toy_debts.json. Task T-638 debt (b), predictions predict_b_1103.")
    L.append("")
    L.append("T-638 DEBT (b): THE H1-BAR TOY AGAINST THE SAME TOY ON MINUTE BARS FROM THE US500 TICKS, ON THE WINDOW THAT SETS THE 2015-22 FLOORS")
    L.append("(US500 mid floor 2020-03-23). Buy-only, 7 transplanted live-leg ladders, points ladder and percent ladder, today's long swap -8.6")
    L.append("mode 5, 7/wk; floors are the piggy floor (money rule tp) at 1:10 / 1:20 / 1:50; clean start at the window's first bar.")
    L.append("Every number carries DEBT T-645 (the engine cannot run an index CFD).")
    L.append("")
    if mini_txt:
        L.append(mini_txt.rstrip())
        L.append("")
    L.append("1. THE TICK MONTHS (the guard: every month finished and dense - no H1 traded hour without minute bars, median minutes per traded")
    L.append("   hour >= %d in every month, named before any number)" % W_MIN_MINUTES)
    L.append("   month   | H1 hours | H1 hours without minutes | minute hours without H1 | median minutes / h | median ticks / h | dense")
    for m, r in W["density"]["months"].items():
        L.append("   %s |   %5d  |   %5d                  |   %5d                 |   %5.0f            |  %7s         | %s" % (
            m, r["h1"], r["h1_no_min"], r["min_no_h1"], r["min_per_h"], _f(r["ticks_per_h"], "%.0f"), "yes" if r["dense"] else "NO"))
    hc = W["hour_check"]
    L.append("   last-minute BID close = H1 BID close (0.001 pt) on %d of %d common hours of the window; the lowest minute BID low = the H1 BID" % (
        hc["equal"], hc["common"]))
    L.append("   low on %d of %d (the July file is read only for the UTC tail of June: a broker-time month ends 2-3 h before the UTC one)" % (
        hc.get("low_equal", -1), hc.get("low_common", -1)))
    if W.get("refused"):
        L.append("   REFUSED: %s. Nothing below was run." % W["refused"])
        return "\n".join(L) + "\n"
    L.append("   minute bars in the window %d; path points H1 %d / M1 %d; scale of the mid span: sd of daily log change %.5f (early), price at" % (
        W["minutes"], W["points"]["h1"], W["points"]["m1"], W["sd_log"]))
    L.append("   the mid start %.2f; price at the window start %.2f -> the percent ladder at k x %.4f (its distances at the window start = the mid run's)" % (
        W["p0_mid"], W["p_window"], W["pct_k_factor"]))
    L.append("")
    legs = W["legs"]
    for sec, lad in (("2", "pts"), ("3", "pct")):
        L.append("%s. %s, 1:%d, swap 7/wk: H1 toy against the minute toy, per geometry (floor d = H1 / M1 - 1; income d = (H1 - M1) / M1 floor," % (
            sec, LAD_NAME[lad].upper(), MAIN_LEV))
        L.append("   since the window income is near zero on some geometries and a ratio of incomes would mean nothing)")
        L.append("   leg     | income H1      M1   d/fl  | price H1     M1 | swap H1    M1 | floor H1      M1     d    | floor date H1 / M1    | trades H1   M1 | orders H1   M1 | worst basket H1 (knees, date) / M1")
        dI, dF = [], []
        for leg in legs:
            h, m = W["rows"][leg]["%s|h1" % lad], W["rows"][leg]["%s|m1" % lad]
            di = (h["income"] - m["income"]) / m["floor"][MAIN_LEV] if m["floor"][MAIN_LEV] else float("nan")
            df = h["floor"][MAIN_LEV] / m["floor"][MAIN_LEV] - 1 if m["floor"][MAIN_LEV] else float("nan")
            dI.append(di)
            dF.append(df)
            L.append("   %-7s | %8.0f %8.0f %+6.1f%% | %8.0f %6.0f | %6.0f %5.0f | %8.0f %8.0f %+6.1f%% | %s / %s | %6d %5d | %6d %5d | %7.0f (%d, %s) / %7.0f (%d, %s)" % (
                leg, h["income"], m["income"], 100 * di, h["price"], m["price"], h["swap"], m["swap"], h["floor"][MAIN_LEV], m["floor"][MAIN_LEV],
                100 * df, h["floor_at"][MAIN_LEV], m["floor_at"][MAIN_LEV], h["trades"], m["trades"], h["orders"], m["orders"],
                h["worst"]["money"], h["worst"]["knees"], h["worst"]["worst"], m["worst"]["money"], m["worst"]["knees"], m["worst"]["worst"]))
        g = lambda key, f: _med([W["rows"][l][key][f] if f in ("income", "trades") else W["rows"][l][key][f][MAIN_LEV] for l in legs])
        L.append("   median  | %8.0f %8.0f        |                 |               | %8.0f %8.0f          |                       | %6.0f %5.0f |" % (
            g("%s|h1" % lad, "income"), g("%s|m1" % lad, "income"), g("%s|h1" % lad, "floor"), g("%s|m1" % lad, "floor"),
            g("%s|h1" % lad, "trades"), g("%s|m1" % lad, "trades")))
        L.append("   per geometry: median |d income| %.1f percent of the M1 floor (signed %+.1f), median |d floor| %.1f percent (signed %+.1f); H1 floor larger on %d of %d,"
                 " H1 income larger on %d of %d" % (100 * float(np.median(np.abs(dI))), 100 * float(np.median(dI)), 100 * float(np.median(np.abs(dF))),
                                                    100 * float(np.median(dF)), sum(1 for x in dF if x > 0), len(dF), sum(1 for x in dI if x > 0), len(dI)))
        L.append("   other leverages, median signed d floor: " + "; ".join(
            "1:%d %+.1f percent (H1 larger on %d of %d)" % (lev, 100 * float(np.median([W["rows"][l]["%s|h1" % lad]["floor"][lev] / W["rows"][l]["%s|m1" % lad]["floor"][lev] - 1 for l in legs])),
                                                          sum(1 for l in legs if W["rows"][l]["%s|h1" % lad]["floor"][lev] > W["rows"][l]["%s|m1" % lad]["floor"][lev]), len(legs))
            for lev in T.LEVERAGES))
        L.append("")
    S = W.get("splice")
    if S:
        L.append("4. THE SPLICE: the mid span %s..%s on H1 bars against the same span with %s..%s on minute bars (the mid verdicts' own" % (
            S["a"], S["b"], W["window"][0], W["window"][1]))
        L.append("   numbers, carried baskets included); yearly = liquidation income per year / piggy floor at 1:%d, swap 7/wk" % MAIN_LEV)
        if "repro" in S:
            L.append("   reproduction: the plain H1 run equals docs/reports/T638_index_toy_debts.json to max |d yearly| %.1e over 28 cells" % S["repro"])
        L.append("   arm          | leg     | yearly H1  splice | floor H1   splice (date H1 / splice)    | income H1   splice | trades H1  splice")
        for lad in LADDERS:
            for sw in SWAPS:
                for leg in legs:
                    h, s = S["rows"][leg]["%s|%s|h1" % (lad, sw)], S["rows"][leg]["%s|%s|sp" % (lad, sw)]
                    L.append("   %-12s | %-7s | %7.3f  %7.3f | %8.0f %8.0f (%s / %s) | %8.0f %8.0f | %6d %6d" % (
                        "%s/%s" % (lad, sw), leg, h["yearly"][MAIN_LEV], s["yearly"][MAIN_LEV], h["floor"][MAIN_LEV], s["floor"][MAIN_LEV],
                        h["floor_at"][MAIN_LEV], s["floor_at"][MAIN_LEV], h["income"], s["income"], h["trades"], s["trades"]))
        L.append("")
        L.append("   medians over the 7 geometries and the words against the comparators (tie band %.2f of |comparator|):" % TIE)
        L.append("   arm          | yearly H1  splice  d     | floor H1  splice  d       | vs FX toy (same ladder) H1 w/l/t -> splice | vs real FX 0.050 H1 -> splice")
        S["words"] = {}
        for lad in LADDERS:
            for sw in SWAPS:
                yh = [S["rows"][l]["%s|%s|h1" % (lad, sw)]["yearly"][MAIN_LEV] for l in legs]
                ys = [S["rows"][l]["%s|%s|sp" % (lad, sw)]["yearly"][MAIN_LEV] for l in legs]
                fh = _med([S["rows"][l]["%s|%s|h1" % (lad, sw)]["floor"][MAIN_LEV] for l in legs])
                fs = _med([S["rows"][l]["%s|%s|sp" % (lad, sw)]["floor"][MAIN_LEV] for l in legs])
                fx = S.get("fx", {}).get(lad)
                rf = S.get("real_fx")
                mh, ms = _med(yh), _med(ys)
                wd = (word(mh, fx), T.count_vs(yh, fx), word(ms, fx), T.count_vs(ys, fx), word(mh, rf), T.count_vs(yh, rf), word(ms, rf), T.count_vs(ys, rf))
                S["words"]["%s|%s" % (lad, sw)] = wd
                L.append("   %-12s | %7.3f  %7.3f %+7.3f | %7.0f %7.0f %+6.1f%% | %s %s -> %s %s (FX toy %s) | %s %s -> %s %s" % (
                    "%s/%s" % (lad, sw), mh, ms, ms - mh, fh, fs, 100 * (fs / fh - 1), wd[0], "%d/%d/%d" % wd[1], wd[2], "%d/%d/%d" % wd[3], _f(fx),
                    wd[4], "%d/%d/%d" % wd[5], wd[6], "%d/%d/%d" % wd[7]))
        L.append("")
    L.append("5. PREDICTIONS (docs/tasks.yaml T-638 predict_b_1103, written 03.11.2026 16:39 before the number)")
    for (pid, p, text), (_pid, ok, why) in zip(PRED_B, score_b(W)):
        L.append("  %s p=%.2f %s: %s" % (pid, p, "HIT " if ok else ("MISS" if ok is not None else "N/A "), text))
        L.append("       -> %s" % why)
    L.append("")
    L.extend(reading_window(W))
    L.append("")
    L.append("7. CAVEATS - each names its kind")
    L.append("  * DEBT T-645: a zero-engine toy on both paths; the engine's fills, sessions and margin are T-645's.")
    L.append("  * ГРАНИЦА КОРПУСА: the minute bar is itself a path assumption (natural order inside a minute); Dukascopy's tape is not Robo's, and")
    L.append("    the 2020-03 halts (2020-03-09, -12, -13, -16, -18 in the quality reports) are holes in BOTH paths (section 1: no H1 hour without minutes,")
    L.append("    no minute hour without an H1 bar) - what Robo quoted then is unknown.")
    L.append("  * DEBT T-638: US500 is the only index with ticks of 2020 on disk at this run; the other four mid floors also sit in 2020-03 and")
    L.append("    are read from US500 by analogy only; the same --tick-window pass per index is owed once their ticks are finished files.")
    return "\n".join(L) + "\n"


# ============================================================================== summaries
def _med(v):
    return T._med(v)


def _f(x, spec="%.3f"):
    return T._f(x, spec)


def idx_vals(R, sym, span, arm, field=("yearly",)):
    """The 7 geometries' values of one index arm ('pts|today' ...): field = ('yearly',) / ('income',) / ('price',) / ('swap',) / ('floor',) / ('trades',)."""
    out = []
    for leg in T.LEGS:
        ev = R["idx"][sym]["spans"][span]["cells"][leg][arm]
        f = field[0]
        if f == "trades":
            out.append(ev["trades"])
        elif f in ("yearly", "floor"):
            out.append(ev[MAIN_BOUND][f][MAIN_LEV])
        else:
            out.append(ev[MAIN_BOUND][f])
    return out


def fx_key(R, sym, span) -> str:
    return "%s|%s" % (span, R["idx"][sym]["spans"][span]["a"])


def fx_of(R, sym, span, lad) -> dict:
    return R["fx"][lad][fx_key(R, sym, span)]


def word(x, ref):
    return T.word_vs(x, ref)


def count(vals, ref):
    return T.count_vs(vals, ref)


def judge(R, span, lad, sw) -> dict:
    import leg_or_law as LL
    eff = {}
    for s in T.INDICES:
        y = _med(idx_vals(R, s, span, "%s|%s" % (lad, sw)))
        fx = fx_of(R, s, span, lad)["yearly"]
        eff[s] = (y - fx) if (y is not None and fx is not None) else float("nan")
    return LL.judge(eff, material=MATERIAL, name="%s, %s, %s: buy-only index instead of the FX toy baseline (%s)" % (span, LAD_NAME[lad], SW_NAME[sw], LAD_NAME[lad]))


def score(R: dict) -> list:
    out = []
    # J1: pct ladder, today's swap, against the FX toy pct baseline, mid
    det, won = [], 0
    for s in T.INDICES:
        y = _med(idx_vals(R, s, "mid", "pct|today"))
        fx = fx_of(R, s, "mid", "pct")["yearly"]
        w = word(y, fx)
        won += w == "won"
        det.append("%s %s vs %s %s" % (s, _f(y), _f(fx), w))
    out.append(("J1", won >= 4, "mid, percent ladder, today's swap, median of 7 against the FX toy (percent ladder): %d of 5 won (%s)" % (won, "; ".join(det))))
    # J2: points ladder, hist - today > 0.01 on every US index, mid
    det, ok = [], True
    for s in ("US500", "US30", "USTEC"):
        a = _med(idx_vals(R, s, "mid", "pts|today"))
        b = _med(idx_vals(R, s, "mid", "pts|hist"))
        ap = _med(idx_vals(R, s, "mid", "pct|today"))
        bp = _med(idx_vals(R, s, "mid", "pct|hist"))
        ok = ok and (b - a) > 0.01
        det.append("%s %s -> %s (%+.3f; percent ladder %s -> %s, %+.3f)" % (s, _f(a), _f(b), b - a, _f(ap), _f(bp), bp - ap))
    out.append(("J2", ok, "mid median yearly, points ladder, today's -> historical swap: " + "; ".join(det)))
    # J3: no clean-start engine comparator
    s = "US500"
    y = _med(idx_vals(R, s, "early", "pts|today"))
    real = R["real_fx"].get("%s|early" % s)
    cl = fx_of(R, s, "early", "pts")
    ca = R["fx_carried"]["pts"].get(fx_key(R, s, "early"))
    out.append(("J3", None, "NOT SCORED: no clean-started engine run of the FX portfolio on 2013-05-01..2014-12-01 exists (DEBT T-638). Inside the "
                "toy the carried start reads %s against the clean start %s (floor %.0f vs %.0f); US500 early %s against the real FX %s (%s), "
                "against the FX toy clean %s (%s)" % (_f(ca["yearly"]) if ca else "-", _f(cl["yearly"]), ca["floor"] if ca else float("nan"),
                                                     cl["floor"], _f(y), _f(real["yearly"]) if real else "-",
                                                     word(y, real["yearly"]) if real else "-", _f(cl["yearly"]), word(y, cl["yearly"]))))
    # J4: points ladder, today's swap, against the FX toy, mid: leg_or_law word and USTEC the only loser
    j = judge(R, "mid", "pts", "today")
    words = {s: word(_med(idx_vals(R, s, "mid", "pts|today")), fx_of(R, s, "mid", "pts")["yearly"]) for s in T.INDICES}
    losers = [s for s, w in words.items() if w == "lost"]
    jp = judge(R, "mid", "pct", "today")
    wp = {s: word(_med(idx_vals(R, s, "mid", "pct|today")), fx_of(R, s, "mid", "pct")["yearly"]) for s in T.INDICES}
    out.append(("J4", j["verdict"] == "СВОЙСТВО ПАРЫ" and losers == ["USTEC"],
                "points ladder, today's swap, mid: leg_or_law %s (strongest %s %+.3f, material %.2f); words %s. Percent ladder: %s; words %s" % (
                    j["verdict"], j["top_leg"], j["top_effect"], MATERIAL, " ".join("%s %s" % kv for kv in words.items()),
                    jp["verdict"], " ".join("%s %s" % kv for kv in wp.items()))))
    return out


def verdict_tables(R: dict) -> list:
    import verdict_table as VT
    L = []
    for s in T.INDICES:
        for span in T.SPANS:
            S = R["idx"][s]["spans"][span]
            for lad in LADDERS:
                fx = fx_of(R, s, span, lad)
                rows = [("control", {"net_profit_liquidation": fx["income"], "equity_max_drawdown": fx["floor"], "trades": fx["trades"],
                                     "cycles": fx["trades"]},
                         [{"profit": fx["closed"], "closed": True, "close_time": S["b"]},
                          {"profit": fx["terminal"], "closed": False, "open_time": None}])]
                for sw in SWAPS:
                    for leg in T.LEGS:
                        ev = S["cells"][leg]["%s|%s" % (lad, sw)]
                        B = ev[MAIN_BOUND]
                        rows.append(("B%s %s" % ("t" if sw == "today" else "h", leg),
                                     {"net_profit_liquidation": B["income"], "equity_max_drawdown": B["floor"][MAIN_LEV], "trades": ev["trades"],
                                      "cycles": ev["trades"]},
                                     [{"profit": B["closed"], "closed": True, "close_time": S["b"]},
                                      {"profit": B["terminal"], "closed": False, "open_time": ev["term_open"]}]))
                L.append(VT.render(rows, date_to=S["b"], deposit=1e18, title=(
                    "%s %s %s..%s, %s: buy-only x geometry (Bt today's swap, Bh historical swap) against the FX TOY 7-leg portfolio of the same "
                    "ladder rule on the same window, clean start; index floor at 1:%d, swap %s; FX at 1:%d; money: index in USD at L1 of the lot "
                    "rule, FX at 0.01 lot per leg - read the ratio and the word, the d columns compare scales" % (
                        s, span, S["a"], S["b"], LAD_NAME[lad], MAIN_LEV, MAIN_BOUND, int(FX_LEV)))))
    return L


# ============================================================================== the study
def study(indices=T.INDICES, log=print) -> dict:
    geos = T.geometries()
    tab = rate_table()
    ft_all = {s: fx_terms(s) for s in T.LEGS}
    R = {"idx": {}, "fx": {"pts": {}, "pct": {}}, "fx_carried": {"pts": {}, "pct": {}}, "fx_terms": ft_all}
    for s in indices:
        t0 = time.time()
        R["idx"][s] = index_study(s, geos, tab, log=log)
        log("[t638b] %s done (%.0f s)" % (s, time.time() - t0))
    # the real FX numbers of the T-638 report (the engine comparator), read, not recomputed
    with io.open(TOY_JSON, encoding="utf-8") as f:
        J = json.load(f)["study"]
    R["real_fx"] = {k: J["fx"][v] for k, v in J["fx_of"].items()}
    R["real_fx"]["T629 early"], R["real_fx"]["T629 mid"] = J["fx"]["T629 early"], J["fx"]["T629 mid"]
    R["reproduce"] = repro(R, J)
    # the FX toy windows: every index window + the T-629 views, clean start; the carried view of each early index window
    wins = {}
    for s in indices:
        for span in T.SPANS:
            S = R["idx"][s]["spans"][span]
            wins["%s|%s" % (span, S["a"])] = (span, _ep(S["a"]), _ep(S["b"]))
    wins["early|2010-05-20"] = ("early", _ep("2010-05-20"), _ep("2014-12-01"))
    wins["mid|2015-01-20"] = ("mid", _ep("2015-01-20"), _ep("2022-05-01"))
    cache = {}
    for lad in LADDERS:
        for key, (era, a, b) in sorted(wins.items()):
            t0 = time.time()
            w = fx_window(geos, cache, era, a, b, lad == "pct", ft_all)
            R["fx"][lad][key] = w
            log("[t638b] FX toy %s %s %s..%s: income %.0f floor %.0f yearly %s trades %d (%.0f s)" % (
                lad, key, _day(a), _day(b), w["income"], w["floor"], _f(w["yearly"]), w["trades"], time.time() - t0))
        full = R["fx"][lad]["early|2010-05-20"]
        for key, (era, a, b) in wins.items():
            if era == "early" and key != "early|2010-05-20":
                R["fx_carried"][lad][key] = fx_carried(full, a, b)
    # the machine check of the joint FX floor (one window): t354.piggy_capital on t268 withdrawal_machine
    import t268_mutual_aid as M
    import t354_short_ladder as SL
    w = R["fx"]["pts"]["early|2013-11-01"] if "early|2013-11-01" in R["fx"]["pts"] else R["fx"]["pts"][sorted(R["fx"]["pts"])[0]]
    allE, FL, MG, at, pr = w["_ser"]
    leg = {"hours": [(int(allE[i]), float(FL[i]), float(MG[i])) for i in range(allE.size)],
           "cycles": sorted((int(allE[int(i)]), float(p)) for i, p in zip(at, pr))}
    R["machine"] = {"closed": w["floor"], "machine": SL.piggy_capital(leg, machine=lambda legs, c: M.withdrawal_machine(legs, capital=c, mode="tp", stop_out_pct=T.STOP_OUT))}
    return R


def repro(R: dict, J: dict) -> dict:
    """The points ladder with today's swap must BE the T-638 report's buy-only arm: largest relative difference over every cell."""
    mx, n = 0.0, 0
    for s, I in R["idx"].items():
        for span, S in I["spans"].items():
            for leg, c in S["cells"].items():
                old = J["indices"][s]["spans"][span]["cells"]["natural"][leg]["buy"]
                new = c["pts|today"]
                for bound in T.BOUNDS:
                    for f in ("income", "price", "swap"):
                        a, b = float(old[bound][f]), float(new[bound][f])
                        mx = max(mx, abs(a - b) / max(1.0, abs(a)))
                        n += 1
                    for lev in ("10", "20", "50", "inf"):
                        a = float(old[bound]["floor"][lev])
                        b = float(new[bound]["floor"][int(lev) if lev != "inf" else "inf"])
                        mx = max(mx, abs(a - b) / max(1.0, abs(a)))
                        n += 1
                if old["trades"] != new["trades"]:
                    mx = max(mx, 1.0)
    return {"max_rel": mx, "n": n}


# ============================================================================== render
def render(R: dict, B: dict, now: str, mini_txt: str = "") -> str:
    L = []
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t638_index_toy2.py --report --write docs/reports/T638_index_toy_debts.txt, %s (by date); zero engine;" % now)
    L.append("  index bars D:/Nevod_duka_bars/bars/<M>_H1.parquet + <M>_ASK_H1.parquet; FX H1 from logs/t631/cell_<LEG>_<era>.npz (minute mids of")
    L.append("  the Dukascopy ticks D:/Nevod_tick_cache_duka_hist); geometry docs/reports/T632_ladder_scale.json + t594 takes; terms")
    L.append("  docs/reports/T578_robo_symbols.json (read 2026-10-09); policy rates docs/data/cb_policy_rates.csv; the real FX comparator")
    L.append("  read from docs/reports/T638_index_toy.json; the machine scripts/t638_index_toy.py (imported). Task T-638, debts (a)-(d) + pct arm.")
    L.append("T-638 DEBT PASS: the index toy against the FX legs through the SAME toy (d), the percent-of-price ladder (pct), the historical")
    L.append("long swap (a), the clean-start comparator (c), the H1 path against ticks on 2020-02..05 (b). Every number: DEBT T-645.")
    L.append("")
    L.append("0. CHECKS")
    rp = R["reproduce"]
    L.append("   the points ladder with today's swap reproduces the T-638 report's buy-only arm: largest relative difference %.1e over %d numbers" % (rp["max_rel"], rp["n"]))
    L.append("   (trades identical) - the two new machine modes leave the old arm bit-for-bit where they are off")
    mc = R["machine"]
    L.append("   joint FX toy floor closed form %.2f vs t354.piggy_capital on the t268 machine %.2f (rel %.1e)" % (
        mc["closed"], mc["machine"], abs(mc["closed"] - mc["machine"]) / max(1.0, mc["machine"])))
    rd = None
    if os.path.exists(READER_FX):
        with io.open(READER_FX, encoding="utf-8") as f:
            rd = json.load(f)
        pairs = (("T629 early", "early|2010-05-20"), ("T629 mid", "mid|2015-01-20"), ("US500 early", "early|2013-05-01"))
        L.append("   the FX toy (points ladder) against the T-638 reader's own FX toy (logs/t638_reader/fx_toy.json, independent code): " + "; ".join(
            "%s mine %s / reader %s (income %.0f / %.0f, floor %.0f / %.0f, trades %d / %d)" % (
                n, _f(R["fx"]["pts"][k]["yearly"]), _f(rd[n]["yearly"]), R["fx"]["pts"][k]["income"], rd[n]["income"],
                R["fx"]["pts"][k]["floor"], rd[n]["floor"], R["fx"]["pts"][k]["trades"], rd[n]["trades"]) for n, k in pairs if n in rd and k in R["fx"]["pts"]))
    L.append("")
    if mini_txt:
        L.append(mini_txt.rstrip())
        L.append("")
    # ---------------- (d)
    L.append("1. (d) THE FX TOY BASELINE: the 7 live legs, own champion ladders, both sides, 0.01 lot, mode-1 swap of today, 1:%d, clean start" % int(FX_LEV))
    L.append("   window                 ladder | income   price    swap  | floor  (date)        sum of leg floors x | yearly  | trades | real FX (engine) yearly")
    for key in sorted(R["fx"]["pts"]):
        for lad in LADDERS:
            w = R["fx"][lad][key]
            real = None
            if key == "early|2010-05-20":
                real = R["real_fx"]["T629 early"]
            elif key.startswith("mid"):
                real = R["real_fx"]["T629 mid"]
            else:
                for k2, v in R["real_fx"].items():
                    if k2.endswith("|early") and v["a"] == key.split("|")[1]:
                        real = v
            L.append("   %-22s %-6s | %7.0f %7.0f %7.0f | %6.0f (%s)  %6.0f x%.2f | %7s | %6d | %s" % (
                key, lad, w["income"], w["price"], w["swap"], w["floor"], w["floor_at"], w["sum_leg_floors"], w["sum_leg_floors"] / w["floor"] if w["floor"] else 0,
                _f(w["yearly"]), w["trades"], ("%s (%s)" % (_f(real["yearly"]), "carried start" if real.get("carried") else "clean")) if real else "-"))
    L.append("   per leg, own floor: income / floor / trades (the leg alone on its account):")
    for key in ("early|2010-05-20", "mid|2015-01-20"):
        for lad in LADDERS:
            w = R["fx"][lad][key]
            L.append("     %-18s %-4s %s" % (key, lad, "  ".join("%s %.0f/%.0f/%d" % (s, v["income"], v["floor"], v["trades"]) for s, v in w["legs"].items())))
    L.append("")
    # ---------------- (a)
    L.append("2. (a) THE HISTORICAL LONG SWAP: long rate per night = -(policy rate in force + today's markup), mode 5")
    L.append("   index  ccy     today long/short  rate on %s  markup long (short)  symmetric reading r / m | mean long rate early / mid" % SPEC_DAY)
    for s in T.INDICES:
        mk = R["idx"][s]["markup"]
        L.append("   %-6s %-7s %+5.1f / %+5.1f      %6.3f           %5.3f (%5.3f)          %5.2f / %4.2f          | %+.2f / %+.2f" % (
            s, mk["ccy"], mk["long"], mk["short"], mk["rate_today"], mk["m_long"], mk["m_short"], mk["r_sym"], mk["m_sym"],
            R["idx"][s]["spans"]["early"]["hist_rate_mean"], R["idx"][s]["spans"]["mid"]["hist_rate_mean"]))
    L.append("   the markup is taken on the long side only (the arm is buy-only); the symmetric reading (long, short) = (-(r + m), r - m) would")
    L.append("   imply the rate r printed, against the real rate on the spec day; the two disagree, so Robo's index swap is not a symmetric")
    L.append("   benchmark +- markup and the 'today's markup' is a model choice (ГРАНИЦА КОРПУСА: the historical markup is unknowable)")
    L.append("   index  span  | yearly pts today -> hist (d) | swap pts today -> hist | yearly pct today -> hist (d) | swap pct today -> hist")
    for s in T.INDICES:
        for span in T.SPANS:
            g = lambda arm, f=("yearly",): _med(idx_vals(R, s, span, arm, f))   # noqa: E731
            L.append("   %-6s %-5s | %6s -> %6s (%+.3f)     | %7.0f -> %7.0f   | %6s -> %6s (%+.3f)      | %7.0f -> %7.0f" % (
                s, span, _f(g("pts|today")), _f(g("pts|hist")), g("pts|hist") - g("pts|today"), g("pts|today", ("swap",)), g("pts|hist", ("swap",)),
                _f(g("pct|today")), _f(g("pct|hist")), g("pct|hist") - g("pct|today"), g("pct|today", ("swap",)), g("pct|hist", ("swap",))))
    L.append("")
    # ---------------- (c)
    L.append("3. (c) THE CLEAN-START COMPARATOR")
    L.append("   No engine document of the FX 7-leg portfolio starts on an early index window: logs/t485_hist has the era runs 2010-05-20..2015-02-01")
    L.append("   (cut at the index start by the T-638 report, floating carried in subtracted), the mid common runs 2015-01-20 (clean, = the mid")
    L.append("   windows) and the T-531 rolling runs logs/t485_hist/roll/*_2013-07-20_2017-08-25 (no EURUSD, a start 2-8 months off). The real")
    L.append("   clean-start comparator stays a DEBT T-638 for the engine; the comparator below is the FX TOY (d), clean on every window, and the")
    L.append("   toy measures its own carried-start bias the way the report built the real comparator:")
    L.append("   window             ladder | toy carried from 2010-05-20: income  floor  yearly (fl0) | toy clean: income  floor  yearly | real FX (carried)")
    for key in sorted(R["fx_carried"]["pts"]):
        for lad in LADDERS:
            c = R["fx_carried"][lad][key]
            w = R["fx"][lad][key]
            real = [v for k2, v in R["real_fx"].items() if k2.endswith("|early") and v["a"] == key.split("|")[1]]
            L.append("   %-18s %-6s | %7.0f %7.0f %7s (%+.0f)                    | %7.0f %7.0f %7s        | %s" % (
                key, lad, c["income"], c["floor"], _f(c["yearly"]), c["fl0"], w["income"], w["floor"], _f(w["yearly"]),
                _f(real[0]["yearly"]) if real else "-"))
    L.append("")
    # ---------------- the verdict per index
    L.append("4. VERDICT PER INDEX x SPAN: buy-only, median of the 7 transplanted geometries (floor 1:%d, swap %s) against the FX TOY of the SAME" % (MAIN_LEV, MAIN_BOUND))
    L.append("   ladder rule on the SAME window (clean start); w/l/t per geometry, tie band %.2f of the comparator's |yearly|; income split; trades" % TIE)
    L.append("   index  span  arm         | yearly  w/l/t   FX toy | income    price     swap   floor  trades | vs real FX (engine) yearly w/l/t")
    for s in T.INDICES:
        for span in T.SPANS:
            for lad in LADDERS:
                fx = fx_of(R, s, span, lad)
                real = R["real_fx"]["%s|%s" % (s, span)]
                for sw in SWAPS:
                    arm = "%s|%s" % (lad, sw)
                    ys = idx_vals(R, s, span, arm)
                    y = _med(ys)
                    w, l_, t_ = count(ys, fx["yearly"])
                    wr, lr, tr = count(ys, real["yearly"])
                    L.append("   %-6s %-5s %-11s | %6s %d/%d/%d  %6s | %7.0f %8.0f %8.0f %7.0f %6.0f | %6s %d/%d/%d" % (
                        s, span, "%s/%s" % (lad, sw), _f(y), w, l_, t_, _f(fx["yearly"]), _med(idx_vals(R, s, span, arm, ("income",))),
                        _med(idx_vals(R, s, span, arm, ("price",))), _med(idx_vals(R, s, span, arm, ("swap",))),
                        _med(idx_vals(R, s, span, arm, ("floor",))), _med(idx_vals(R, s, span, arm, ("trades",))), _f(real["yearly"]), wr, lr, tr))
                L.append("   %-6s %-5s FX toy %-4s | income %.0f (price %.0f, swap %.0f), floor %.0f, trades %d, window %s..%s" % (
                    s, span, lad, fx["income"], fx["price"], fx["swap"], fx["floor"], fx["trades"], R["idx"][s]["spans"][span]["a"], R["idx"][s]["spans"][span]["b"]))
    L.append("   (money: index arms in USD at L1 of the lot rule, FX toy in USD at 0.01 lot per leg; the incomes are on different scales, the")
    L.append("   ratio and the words are the comparison)")
    L.append("")
    L.append("4b. THE COMPARATOR'S OWN LADDER RULE: each index arm (median of 7, mid) against the FX toy of BOTH ladder rules and the real FX")
    L.append("   index  arm         | yearly | vs FX toy pts  w/l/t | vs FX toy pct  w/l/t | vs real FX  w/l/t")
    for s in T.INDICES:
        for lad in LADDERS:
            for sw in SWAPS:
                ys = idx_vals(R, s, "mid", "%s|%s" % (lad, sw))
                y = _med(ys)
                cols = []
                for ref in (fx_of(R, s, "mid", "pts")["yearly"], fx_of(R, s, "mid", "pct")["yearly"], R["real_fx"]["%s|mid" % s]["yearly"]):
                    cols.append("%6s %-4s %d/%d/%d" % (_f(ref), word(y, ref), *count(ys, ref)))
                L.append("   %-6s %-11s | %6s | %s" % (s, "%s/%s" % (lad, sw), _f(y), " | ".join(cols)))
    L.append("")
    L.append("4c. THE PAIRED COUNT OF scripts/verdict_table.py (a win must hold at BOTH extremes of the cut: liquidation AND closed income per")
    L.append("   floor; the FX toy carries a large open-basket mark at every window end, so its closed-income ratio is far above its liquidation")
    L.append("   ratio) - won both / depends on the cut / lost, of 14 rows (7 today's swap + 7 historical swap) per table:")
    for (s, span, lad), m in vt_counts(R).items():
        fx = fx_of(R, s, span, lad)
        L.append("   %-6s %-5s %-4s %s; FX toy over the window: liquidation income %.3f / closed income %.3f of its floor" % (
            s, span, lad, ("%d / %d / %d of %d" % m) if m else "-", fx["income"] / fx["floor"], fx["closed"] / fx["floor"]))
    L.append("")
    L.append("5. PER GEOMETRY, mid, yearly (trades): " + " ".join(T.LEGS))
    for s in T.INDICES:
        for lad in LADDERS:
            for sw in SWAPS:
                arm = "%s|%s" % (lad, sw)
                cells = R["idx"][s]["spans"]["mid"]["cells"]
                L.append("   %-6s %-11s %s | FX toy %s" % (s, "%s/%s" % (lad, sw), " ".join(
                    "%6s (%4d)" % (_f(cells[l][arm][MAIN_BOUND]["yearly"][MAIN_LEV]), cells[l][arm]["trades"]) for l in T.LEGS), _f(fx_of(R, s, "mid", lad)["yearly"])))
    L.append("")
    L.append("6. LEG OR LAW over the five indices (scripts/leg_or_law.judge; effect = median yearly - FX toy yearly; material %.2f, the instrument's)" % MATERIAL)
    for span in T.SPANS:
        for lad in LADDERS:
            for sw in SWAPS:
                j = judge(R, span, lad, sw)
                L.append("   %s: %s; %d up of %d, sign p %s; strongest %s %+.3f (share %.2f); effects %s" % (
                    j["name"], j["verdict"], j["pos"], j["n_legs"], _f(j["p_sign"]), j["top_leg"], j["top_effect"], j["share_top"],
                    " ".join("%s %+.3f" % kv for kv in j["effects"].items())))
    L.append("")
    # ---------------- (b)
    L.append("6b. (b) THE H1 PATH AGAINST TICKS ON %s..%s (US500)" % B_WINDOW)
    st = B["status"]
    if B.get("rows"):
        hc = B["hour_check"]
        L.append("   window %s..%s; last-minute BID close = H1 BID close on %d of %d common hours; buy-only, mid scale, today's swap" % (
            B["window"][0], B["window"][1], hc["equal"], hc["common"]))
        L.append("   leg     | pts income H1    M1  floor H1    M1 (date H1 / M1)        trades H1  M1 | pct income H1    M1  floor H1    M1  trades H1  M1")
        di = {lad: [] for lad in LADDERS}
        dfl = {lad: [] for lad in LADDERS}
        for leg, r in B["rows"].items():
            for lad in LADDERS:
                h, m = r["%s|h1" % lad], r["%s|m1" % lad]
                di[lad].append(abs(h["income"] - m["income"]) / abs(m["income"]) if m["income"] else float("inf"))
                dfl[lad].append(abs(h["floor"] - m["floor"]) / m["floor"] if m["floor"] else float("inf"))
            a, b = r["pts|h1"], r["pts|m1"]
            c, d = r["pct|h1"], r["pct|m1"]
            L.append("   %-7s | %10.0f %6.0f %8.0f %6.0f (%s / %s) %8d %4d | %10.0f %6.0f %8.0f %6.0f %8d %4d" % (
                leg, a["income"], b["income"], a["floor"], b["floor"], a["floor_at"], b["floor_at"], a["trades"], b["trades"],
                c["income"], d["income"], c["floor"], d["floor"], c["trades"], d["trades"]))
        for lad in LADDERS:
            L.append("   %s: median |d income| %.1f percent, median |d floor| %.1f percent of the minute toy" % (
                LAD_NAME[lad], 100 * float(np.median(di[lad])), 100 * float(np.median(dfl[lad]))))
    else:
        L.append("   NOT RUN: %d of %d months of the window are not finished files in D:/Nevod_tick_cache_duka_idx (missing %s); the last finished" % (
            len(st["missing"]), len(st["want"]), ", ".join(st["missing"]), ))
        L.append("   US500 month is %s (%d months on disk). DEBT T-638 stands (the download is running, it was not touched)." % (st["have_last"], st["n_have"]))
    L.append("")
    L.extend(reading(R, B))
    L.append("")
    L.append("7. VERDICT TABLES (scripts/verdict_table.py): index x span x ladder, 14 rows (Bt / Bh x 7 geometries) against the FX toy")
    for t in verdict_tables(R):
        L.append(t.rstrip())
        L.append("")
    L.append("8. CAVEATS - each names its kind: a DEBT with the task that owns the re-run, or ГРАНИЦА КОРПУСА")
    for kind, text in CAVEATS:
        L.append("  * %s: %s" % (kind, text))
    L.append("")
    L.append("9. PREDICTIONS (docs/tasks.yaml T-638 predict_debts_1103, written 03.11.2026 14:12 before any number)")
    for (pid, p, text), (_pid, ok, why) in zip(PRED, score(R)):
        L.append("  %s p=%.2f %s: %s" % (pid, p, "HIT " if ok else ("MISS" if ok is not None else "N/A "), text))
        L.append("       -> %s" % why)
    return "\n".join(L) + "\n"


def vt_counts(R: dict) -> dict:
    """{(index, span, ladder): (won at both extremes, depends on the cut, lost, rows)} read off the verdict_table footers."""
    import re
    out = {}
    keys = [(s, span, lad) for s in T.INDICES for span in T.SPANS for lad in LADDERS]
    for key, t in zip(keys, verdict_tables(R)):
        m = re.search(r"выиграло в обеих крайностях (\d+), зависит от среза (\d+), проиграло (\d+) из (\d+)", t)
        out[key] = tuple(int(x) for x in m.groups()) if m else None
    return out


def reading(R: dict, B: dict) -> list:
    """The plain reading, every number taken from R (nothing typed by hand)."""
    L = ["6c. READING (per index first; the cross-index word is section 6)"]
    fp, fq = R["fx"]["pts"]["mid|2015-01-20"], R["fx"]["pct"]["mid|2015-01-20"]
    mv = sorted(((fq["legs"][s]["income"] - fp["legs"][s]["income"], s) for s in T.LEGS))
    L.append("  * (d) The FX toy earns %s (2010-14) and %s (2015-22) per floor against the engine's %s / %s: the toy is not the FX portfolio," % (
        _f(R["fx"]["pts"]["early|2010-05-20"]["yearly"]), _f(fp["yearly"]), _f(R["real_fx"]["T629 early"]["yearly"]), _f(R["real_fx"]["T629 mid"]["yearly"])))
    L.append("    and toy-vs-toy is the only like-for-like pairing. Its percent-ladder twin on 2015-22 reads %s (income %.0f against %.0f): the two" % (
        _f(fq["yearly"]), fq["income"], fp["income"]))
    L.append("    legs that move most are %s %+.0f and %s %+.0f - a 10-15 percent change of the distances re-routes a hanging basket, so the FX" % (
        mv[0][1], mv[0][0], mv[1][1], mv[1][0]))
    L.append("    toy itself is path-chaotic at the level of one leg; section 4b judges every index arm against both FX toys and the real FX.")
    for span in T.SPANS:
        rows = []
        for s in T.INDICES:
            y = _med(idx_vals(R, s, span, "pct|today"))
            rows.append("%s %s (toy pts %s, real %s)" % (s, _f(y), word(y, fx_of(R, s, span, "pts")["yearly"]), word(y, R["real_fx"]["%s|%s" % (s, span)]["yearly"])))
        L.append("  * %s, percent ladder, today's swap: %s." % (span, "; ".join(rows)))
    L.append("  * (a) The historical long swap is cheaper than today's on every index and span (section 2: the mean long rate of 2015-22 is")
    L.append("    %s for the US indices against %.1f today); it moves only the swap line, never the price line or the trades." % (
        "%.2f" % R["idx"]["US500"]["spans"]["mid"]["hist_rate_mean"], R["idx"]["US500"]["markup"]["long"]))
    ks = sorted(R["fx_carried"]["pts"])
    low = sum(1 for k in ks for lad in LADDERS if (R["fx_carried"][lad][k]["yearly"] or 0) < (R["fx"][lad][k]["yearly"] or 0))
    L.append("  * (c) Inside the toy the carried-start construction of the T-638 report gives a LOWER FX ratio than the clean start on %d of %d" % (low, 2 * len(ks)))
    L.append("    early window x ladder cells (points: %s); the floating carried in (fl0) is about %.0f against the engine's -16751..-20132" % (
        "; ".join("%s %s -> clean %s" % (k.split("|")[1], _f(R["fx_carried"]["pts"][k]["yearly"]), _f(R["fx"]["pts"][k]["yearly"])) for k in ks),
        float(np.median([R["fx_carried"]["pts"][k]["fl0"] for k in ks]))))
    L.append("    (T-638 reader, check 4a). The real comparator was built the same way, so its early 0.19-0.32 is probably an UNDER-statement")
    L.append("    of a clean FX start - the direction J3 named; the size cannot be carried from the toy (its open baskets are 2x the engine's).")
    vc = vt_counts(R)
    tot = [sum(v[i] for v in vc.values() if v) for i in range(4)]
    mid_pct = [sum(vc[(s, "mid", "pct")][i] for s in T.INDICES) for i in range(4)]
    L.append("  * 4c: by the verdict_table rule (a win at BOTH extremes of the cut) the index arms win %d, depend on the cut %d, lose %d of %d rows;" % tuple(tot))
    lo = co = cb = n = 0
    for s in T.INDICES:
        for span in T.SPANS:
            for lad in LADDERS:
                fx = fx_of(R, s, span, lad)
                for sw in SWAPS:
                    for leg in T.LEGS:
                        Bm = R["idx"][s]["spans"][span]["cells"][leg]["%s|%s" % (lad, sw)][MAIN_BOUND]
                        li = Bm["income"] / Bm["floor"][MAIN_LEV] > fx["income"] / fx["floor"]
                        cl = Bm["closed"] / Bm["floor"][MAIN_LEV] > fx["closed"] / fx["floor"]
                        n += 1
                        lo += li and not cl
                        co += cl and not li
                        cb += cl
    L.append("    mid percent ladder %d / %d / %d of %d. Of the %d rows, %d beat the FX toy on liquidation income only and %d on closed income only:" % (
        tuple(mid_pct) + (n, lo, co)))
    L.append("    the FX toy's liquidation ratio is pulled down by its open-basket mark at the window end (section 4c, closed vs liquidation), so the")
    L.append("    toy-vs-toy words of section 4 are words AT THE CUT DATE; on closed income per floor the index beats the FX toy in %d of %d rows." % (cb, n))
    return L


# ============================================================================== the judged mini-run
def mini(log=print) -> str:
    """US500 mid, 2 geometries x 4 arms; 2 FX legs x 2 ladders on mid. Judged: each new mode must move a number it alone can move."""
    geos = T.geometries()
    tab = rate_table()
    legs = ("AUDCAD", "USDJPY")
    I = index_study("US500", geos, tab, legs=legs, log=log)
    S = I["spans"]["mid"]
    L = ["0b. THE JUDGED MINI-RUN: US500 mid %s..%s, geometries %s; FX toy AUDCAD + USDJPY on mid" % (S["a"], S["b"], ", ".join(legs))]
    L.append("   arm          | income   price    swap   floor  yearly trades  (AUDCAD geometry)")
    c = S["cells"]["AUDCAD"]
    for arm in ("pts|today", "pts|hist", "pct|today", "pct|hist"):
        B = c[arm][MAIN_BOUND]
        L.append("   %-12s | %7.0f %7.0f %7.0f %7.0f %6s %6d" % (arm, B["income"], B["price"], B["swap"], B["floor"][MAIN_LEV], _f(B["yearly"][MAIN_LEV]), c[arm]["trades"]))
    ft = {s: fx_terms(s) for s in legs}
    a, b = _ep("2015-01-20"), _ep("2022-05-01")
    fxr = {}
    for lad in LADDERS:
        lg = [fx_leg(fx_bars(s, "mid"), a, b, geos[s], ft[s], lad == "pct") for s in legs]
        fxr[lad] = joint(lg, a, b)
        L.append("   FX toy %s AUDCAD+USDJPY: income %.0f (price %.0f swap %.0f) floor %.0f yearly %s trades %d" % (
            lad, fxr[lad]["income"], sum(x["price"] for x in lg), sum(x["swap"] for x in lg), fxr[lad]["floor"], _f(fxr[lad]["yearly"]), fxr[lad]["trades"]))
    sw_t, sw_h = c["pts|today"][MAIN_BOUND]["swap"], c["pts|hist"][MAIN_BOUND]["swap"]
    pr_same = abs(c["pts|today"][MAIN_BOUND]["price"] - c["pts|hist"][MAIN_BOUND]["price"]) < 1e-6
    L.append("   JUDGED: historical swap fired - the swap line moves %.0f -> %.0f (ratio %.2f, the mean historical long rate %.2f against %.1f) and the" % (
        sw_t, sw_h, sw_h / sw_t if sw_t else float("nan"), S["hist_rate_mean"], I["terms"]["swap_long"]))
    L.append("   price line does not move (%s); the percent ladder fired - trades %d -> %d and the price income %.0f -> %.0f; the FX toy pct differs from" % (
        "identical" if pr_same else "MOVED - a bug", c["pts|today"]["trades"], c["pct|today"]["trades"], c["pts|today"][MAIN_BOUND]["price"], c["pct|today"][MAIN_BOUND]["price"]))
    L.append("   pts (trades %d -> %d); the FX swap is mode 1 (USDJPY long +3.8 / short -21.0 points)." % (fxr["pts"]["trades"], fxr["pct"]["trades"]))
    return "\n".join(L) + "\n"


# ============================================================================== self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # 1. the rate table: a step function, the rate in force from its effective date
    tab = rate_table()
    r = rate_at(tab, "USD", [_ep("2015-12-16"), _ep("2015-12-17"), _ep("2020-03-15"), _ep("2020-03-16"), _ep(SPEC_DAY)])
    check(r.tolist() == [0.125, 0.375, 1.125, 0.125, 3.875], "USD policy rate: 0.125 before 2015-12-17, 0.375 from it; 1.125 -> 0.125 on 2020-03-16; 3.875 on the spec day")
    check(float(rate_at(tab, "EURDFR", [_ep("2019-09-18")])[0]) == -0.5 and float(rate_at(tab, "JPY", [_ep("2016-02-16")])[0]) == -0.1,
          "EUR deposit rate -0.50 from 2019-09-18, BoJ -0.10 from 2016-02-16")
    # 2. the markup: long -8.6 on a 3.875 rate is a 4.725 markup; the symmetric reading of (-8.6, -1.8) is r 3.4, m 5.2
    mk = markup("US500", {"swap_long": -8.6, "swap_short": -1.8}, tab)
    check(abs(mk["m_long"] - 4.725) < 1e-12 and abs(mk["r_sym"] - 3.4) < 1e-12 and abs(mk["m_sym"] - 5.2) < 1e-12 and abs(mk["m_short"] - 5.675) < 1e-12,
          "markup US500: long 8.6 - 3.875 = 4.725, short 3.875 + 1.8 = 5.675; symmetric r 3.4, m 5.2")
    # 3. the historical long rate on a path crossing the 2020-03-16 cut
    p = {"E": np.array([_ep("2020-03-13"), _ep("2020-03-16"), _ep("2020-03-17")])}
    hr = hist_long_rate(p, "US500", mk, tab)
    check(np.allclose(hr, [-(1.125 + 4.725), -(0.125 + 4.725), -(0.125 + 4.725)]), "historical long rate -(rate + markup): -5.85 then -4.85")
    # 4. FX H1 bars from minute mids: o/h/l/c of the hour, BID = mid - spread / 2, a missing hour spread takes the median
    em = np.array([600, 601, 602, 660, 661], dtype=np.int64)          # minutes: hour 10 (3 minutes), hour 11 (2 minutes)
    mm = np.array([1.0, 1.3, 1.1, 2.0, 1.9])
    bars = fx_bars_from_minutes(em, mm, np.array([600, 720]), np.array([0.2, 0.6]))
    check(bars["time"].tolist() == [36000, 39600] and np.allclose(bars["open"], [0.9, 2.0 - 0.2]) and np.allclose(bars["high"], [1.2, 1.8])
          and np.allclose(bars["low"], [0.9, 1.7]) and np.allclose(bars["close"], [1.0, 1.7]) and np.allclose(bars["spread"], [0.2, 0.4]),
          "FX H1 bars: hour 10 o/h/l/c 1.0/1.3/1.0/1.1 minus 0.1; hour 11 has no spread row and takes the median 0.4")
    # 5. the joint account: two legs on different point grids, the second carries its last floating; the floor = the closed form by hand
    l1 = {"E": np.array([0, 10, 20]), "fl": np.array([0.0, -5.0, -1.0]), "mg": np.zeros(3), "at": np.array([20]), "profit": np.array([-4.0]),
          "price": -4.0, "swap": 0.0}
    l2 = {"E": np.array([5, 15]), "fl": np.array([-2.0, -7.0]), "mg": np.zeros(2), "at": np.array([], dtype=np.int64), "profit": np.array([]),
          "price": -7.0, "swap": 0.0}
    j = joint([l1, l2], 0, 365 * 86400)
    # points 0,5,10,15,20: FL 0, -2, -7, -12, -8; margin 0 everywhere -> need = -inf (no margin) -> the floor is 0 by the closed form's rule
    l1["mg"] = np.full(3, 1e-12)
    l2["mg"] = np.full(2, 1e-12)
    j = joint([l1, l2], 0, 365 * 86400)
    check(abs(j["floor"] - 12.0) < 1e-6 and j["trades"] == 1 and abs(j["income"] + 11.0) < 1e-12,
          "joint account: union grid, carried floating, the worst point -12 at t=15; after the losing basket (-4) at t=20 the uncovered loss 4 + "
          "floating 8 = 12; income -11")
    # 6. the carried cut: fl0 subtracted from the income, cycles before a dropped
    lg = {"E": np.arange(6) * 10, "fl": np.array([0.0, -3.0, -6.0, -4.0, -2.0, -1.0]), "mg": np.full(6, 1e-12),
          "at": np.array([10, 40]), "profit": np.array([5.0, 2.0])}
    c = cut_leg(lg, 25, 100)
    check(abs(c["fl0"] + 6.0) < 1e-12 and c["trades"] == 1 and abs(c["income_cut"] - (2.0 + (-1.0) - (-6.0))) < 1e-12,
          "carried cut at 25: fl0 = -6 (the floating at 20), the cycle at 10 dropped, income = 2 + (-1) - (-6) = 7")
    # 7. b_status counts the missing months of the window from a fake folder
    import tempfile
    d = tempfile.mkdtemp()
    for mth, q in (("2020-02", True), ("2020-03", True), ("2020-04", False)):
        fn = os.path.join(d, "USA500IDXUSD_%s-01_x_ab.parquet" % mth)
        open(fn, "w").close()
        if q:
            open(fn + ".quality.json", "w").close()
    st = b_status(d)
    import shutil
    shutil.rmtree(d, ignore_errors=True)
    check(st["missing"] == ["2020-04", "2020-05"] and st["have_last"] == "2020-03", "b_status: a parquet without its quality report is not finished; 2020-04 and 2020-05 missing")
    # 8. FX terms: AUDCAD mode 1, 0.01 lot, pip 1e-4; USDJPY pip 0.01
    ft = fx_terms("AUDCAD")
    fj = fx_terms("USDJPY")
    check(ft["point"] == 1e-5 and ft["pip"] == 1e-4 and abs(ft["mult"] - 0.01 * ft["upp"]) < 1e-12 and fj["pip"] == 0.01 and fj["swap_short"] == -21.0,
          "FX terms from T578: AUDCAD point 1e-5, pip 1e-4, money per price unit x 0.01 lot; USDJPY pip 0.01, short -21.0")
    # 9. scoring on a stub world where every scored prediction holds
    def ev(y, inc=1.0):
        B = {"income": inc, "price": inc, "swap": 0.0, "floor": {MAIN_LEV: 1.0}, "yearly": {MAIN_LEV: y}}
        return {MAIN_BOUND: B, "trades": 1}
    Rs = {"idx": {}, "fx": {"pts": {}, "pct": {}}, "fx_carried": {"pts": {}, "pct": {}}, "real_fx": {"US500|early": {"yearly": 0.3}}}
    for s in T.INDICES:
        Rs["idx"][s] = {"spans": {}}
        for span in T.SPANS:
            a = "2013-05-01" if span == "early" else "2015-01-20"
            ypt = -0.2 if s == "USTEC" else 0.3                  # one big negative effect: СВОЙСТВО ПАРЫ (4 up of 5 is no sign law)
            cells = {l: {"pts|today": ev(ypt), "pts|hist": ev(ypt + 0.02), "pct|today": ev(0.3), "pct|hist": ev(0.32)} for l in T.LEGS}
            Rs["idx"][s]["spans"][span] = {"a": a, "cells": cells}
            for lad in LADDERS:
                Rs["fx"][lad]["%s|%s" % (span, a)] = {"yearly": 0.1, "floor": 1.0}
                Rs["fx_carried"][lad]["%s|%s" % (span, a)] = {"yearly": 0.12, "floor": 1.0}
    sc = {pid: ok for pid, ok, _ in score(Rs)}
    check(sc == {"J1": True, "J2": True, "J3": None, "J4": True}, "scoring on a stub where J1, J2, J4 hold and J3 is not scorable: %s" % sc)
    # 10. --tick-window: the months of a window, the finished-file guard with the UTC tail month
    check(_months("2020-01-02", "2020-07-01") == ["2020-%02d" % m for m in range(1, 7)] and _months("2020-01-02", "2020-01-03") == ["2020-01"],
          "window months: 2020-01-02..2020-07-01 touches 2020-01..2020-06, the end day excluded")
    d = tempfile.mkdtemp()
    for mth in ("2020-01", "2020-02", "2020-03", "2020-04", "2020-05", "2020-06", "2020-07"):
        fn = os.path.join(d, "USA500IDXUSD_%s-01_x_ab.parquet" % mth)
        open(fn, "w").close()
        if mth != "2020-04":
            open(fn + ".quality.json", "w").close()
    ws = window_status("2020-01-02", "2020-07-01", d)
    shutil.rmtree(d, ignore_errors=True)
    check(ws["missing"] == ["2020-04"] and len(ws["files"]) == 5 and len(ws["tail"]) == 1 and ws["next"] == "2020-07",
          "window_status: 2020-04 without its quality report is missing; the finished 2020-07 file is the UTC tail")
    # 11. the splice: no minute rows inside -> exactly T.build_path; only minute rows -> exactly T.build_path_minutes
    def bars_of(t, step):
        n = t.size
        base = 100.0 + np.cumsum(np.sin(np.arange(n)))
        return {"sym": "US500", "time": t, "open": base, "high": base + 0.7, "low": base - 0.9, "close": base + 0.2 * np.cos(np.arange(n)),
                "spread": np.full(n, 0.5), "spread_valid": np.ones(n, dtype=bool), "mon": np.array([T._mon(x) for x in t])}
    t0 = _ep("2020-03-13")
    hb = bars_of(np.r_[t0 + 3600 * np.arange(30), t0 + 3600 * np.arange(40, 90)], 3600)
    empty = bars_of(np.array([], dtype=np.int64), 60)
    p1, p2 = build_path_splice(splice_bars(hb, empty, t0 + 30 * 3600, t0 + 40 * 3600), t0, t0 + 90 * 3600), T.build_path(hb, t0, t0 + 90 * 3600)
    check(all(np.array_equal(p1[k], p2[k]) for k in ("E", "P", "S", "G", "n5", "n7", "PM")),
          "splice of a window with no rows of either kind (the 30..40 h hole) = T.build_path (points, times, gaps, swap nights)")
    mt = np.r_[t0 + 60 * np.arange(200), t0 + 60 * np.arange(230, 2000)]          # one 31-minute hole -> a minute gap
    mbx = bars_of(mt, 60)
    p3 = build_path_splice(splice_bars(empty, mbx, t0, t0 + 2000 * 60), t0, t0 + 2000 * 60)
    p4 = T.build_path_minutes(mbx, t0, t0 + 2000 * 60)
    check(all(np.array_equal(p3[k], p4[k]) for k in ("E", "P", "S", "G", "n5", "n7")) and int(p3["G"].sum()) == 2,
          "splice of minute rows only = T.build_path_minutes; the 31-minute hole is a gap (60 s rule), 2 gap flags with the first point")
    mix = splice_bars(hb, mbx, t0 + 40 * 3600, t0 + 50 * 3600)
    check(not mix["is_min"].any() and mix["time"].size == hb["time"].size - 10, "minute rows outside the replaced window are not inserted; the 10 H1 rows inside it are removed")
    mb2 = bars_of(t0 + 30 * 3600 + 60 * np.r_[np.arange(30), np.arange(90, 600)], 60)    # a 1-hour hole inside the window
    mix = splice_bars(hb, mb2, t0 + 30 * 3600, t0 + 40 * 3600)
    p5 = build_path_splice(mix, t0, t0 + 90 * 3600)
    nm = int(mix["is_min"].sum())
    check(nm == 540 and p5["E"].size == 4 * (80 + nm) and int(p5["G"].sum()) == 2 and p5["E"][4 * 30 + 1] - p5["E"][4 * 30] == 15,
          "splice H1 + minutes: 540 minute rows, the minute point times +15 s; gaps = the first point + the 61-minute hole between minute rows "
          "(the seams H1 -> minute and minute -> H1 are 1 h and 60 s apart: continuous under the H1 rule)")
    # 12. density: an H1 hour without minutes is not dense; full minutes are
    hd = bars_of(t0 + 3600 * np.arange(3), 3600)
    md = bars_of(t0 + 60 * np.arange(120), 60)
    dn = window_density(md, hd, t0, t0 + 3 * 3600)
    md3 = bars_of(t0 + 60 * np.arange(180), 60)
    dy = window_density(md3, hd, t0, t0 + 3 * 3600, {t0: 5, t0 + 3600: 7, t0 + 7200: 9})
    check(dn["months"]["2020-03"]["h1_no_min"] == 1 and not dn["dense"] and dy["dense"] and dy["months"]["2020-03"]["min_per_h"] == 60
          and dy["months"]["2020-03"]["ticks_per_h"] == 7, "density: one H1 hour without minutes refuses; 60 minutes per hour, median ticks 7, passes")
    # 13. I5b / I5c scoring: floors x1.2 -> both hit; x1.05 -> I5b miss, I5c hit
    def wstub(f):
        return {"legs": list(T.LEGS), "rows": {l: {"pts|h1": {"floor": {MAIN_LEV: f * 100.0}}, "pts|m1": {"floor": {MAIN_LEV: 100.0}}} for l in T.LEGS}}
    s1, s2 = [x[1] for x in score_b(wstub(1.2))], [x[1] for x in score_b(wstub(1.05))]
    check(s1 == [True, True] and s2 == [False, True] and score_b({"refused": "x"})[0][1] is None,
          "score_b: floor x1.2 hits I5b and I5c, x1.05 hits only I5c, a refused window is not scorable")
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--from-cache", action="store_true", help="re-render from logs/t638/debts.pkl of the last --report")
    ap.add_argument("--write")
    ap.add_argument("--tick-window", nargs=2, metavar=("D0", "D1"), help="debt (b) on a fixed window: US500 H1 toy against the minute toy")
    ap.add_argument("--legs", help="comma list of geometries for --tick-window (the mini-run); default all 7")
    ap.add_argument("--no-splice", action="store_true", help="--tick-window without the mid-span splice")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.tick_window:
        import shutil
        import subprocess
        t0 = time.time()
        d0, d1 = a.tick_window
        st = window_status(d0, d1)
        if st["missing"]:
            print("[t638w] REFUSED: months not finished in %s: %s (the downloader is not touched)" % (T.TICKS, ", ".join(st["missing"])))
            return 3
        legs = tuple(a.legs.split(",")) if a.legs else T.LEGS
        W = window_check(T.geometries(legs), st, d0, d1, legs=legs, splice=not a.no_splice)
        now = subprocess.run([shutil.which("date") or "date", "+%Y-%m-%d %H:%M:%S %z"], capture_output=True).stdout.decode("ascii", "replace").strip()
        txt = render_window(W, now)
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt)
            js = os.path.splitext(os.path.join(ROOT, a.write))[0] + ".json"
            with io.open(js, "w", encoding="utf-8") as f:
                json.dump({"window": W, "score": [list(x) for x in score_b(W)]}, f, ensure_ascii=False, indent=1,
                          default=lambda x: x.item() if isinstance(x, np.generic) else (x.tolist() if isinstance(x, np.ndarray) else str(x)))
            print("[t638w] wrote %s and %s (%.0f s)" % (a.write, os.path.relpath(js, ROOT), time.time() - t0))
        return 0 if not W.get("refused") else 3
    if a.mini:
        print(mini())
        return 0
    if not a.report:
        ap.print_help()
        return 2
    import pickle
    import shutil
    import subprocess
    t0 = time.time()
    os.makedirs(CACHE, exist_ok=True)
    pk = os.path.join(CACHE, "debts.pkl")
    if a.from_cache:
        with open(pk, "rb") as f:
            mtxt, R, B = pickle.load(f)
    else:
        mtxt = mini()
        print(mtxt)
        R = study()
        st = b_status()
        B = {"status": st}
        if not st["missing"]:
            B.update(b_check(T.geometries(), st))
        with open(pk, "wb") as f:
            pickle.dump((mtxt, R, B), f)
    now = subprocess.run([shutil.which("date") or "date", "+%Y-%m-%d %H:%M:%S %z"], capture_output=True).stdout.decode("ascii", "replace").strip()
    txt = render(R, B, now, mtxt)
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
            f.write(txt)
        js = os.path.splitext(os.path.join(ROOT, a.write))[0] + ".json"

        def clean(x):
            if isinstance(x, dict):
                return {str(k): clean(v) for k, v in x.items() if not str(k).startswith("_")}
            if isinstance(x, (list, tuple)):
                return [clean(v) for v in x]
            if isinstance(x, np.generic):
                return x.item()
            if isinstance(x, np.ndarray):
                return x.tolist()
            return x
        with io.open(js, "w", encoding="utf-8") as f:
            json.dump({"study": clean(R), "b": clean(B), "score": [list(x) for x in score(R)]}, f, ensure_ascii=False, indent=1, default=str)
        print("[t638b] wrote %s and %s (%.0f s)" % (a.write, os.path.relpath(js, ROOT), time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
