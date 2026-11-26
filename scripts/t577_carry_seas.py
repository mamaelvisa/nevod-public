#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-577 / STAGE 1b: TWO MORE FAMILIES OF THE SECOND CLASS - CARRY and SEASONALITY (09.10.2026). ZERO engine runs: daily closes and the policy-rate table only.

WHY. Stage 1 (scripts/t577_sieve.py, FINDINGS T-577.2) said 'no' to the three trend families. The operator asked, through assistant (request 20261009T151437_bfb4d7fb), for the other families to be REGISTERED
BEFORE counting: carry (the rate differential) and seasonality (the calendar). The definitions are the ones of docs/tasks.yaml T-577 note_1009c and predict_1009x, written 09.10 16:43, before the first
count of this file; nothing here is tuned. scripts/t577_sieve.py is NOT touched (its three families keep their numbers by construction; the report prints the proof: the hash of the file and, in table 5b, the three old medians recomputed by stage 1's own code on today's inputs).

THE DEFINITIONS (what differs from stage 1; data, windows, costs, the measure and the pass rule are those of t577_sieve.py):
  CARRY    only the 28 currency pairs. d = policy rate of the base currency minus that of the quote currency on the day (percent a year, docs/data/cb_policy_rates.csv; the rate in force on the day).
           CARRY-SIGN   the sign of d when |d| >= 0.25 points, else flat; weight = sign x (0.10 / sigma_60) / 10, |weight| <= 0.5 (as TSMOM).
           CARRY-K3     at the last close of a month, among the ACTIVE pairs (at least 6), long the 3 with the largest d and short the 3 with the smallest, held to the next month end,
                        weight = sign x (0.10 / sigma_60) / 3 / 2 (as CSM).
           CARRY-K2     the same with 2 and 2: weight = sign x (0.10 / sigma_60) / 2 / 2.
           A tie of d at the edge of the rank is broken by the pair name: an implementation choice, NOT in the registration; the report prints three other tie rules (tables 2c and 2c2).
           The income includes the swap of the held side (T-537: the rate differential minus the Robo markup of today's specification): carry earns by it, so the report prints the DECOMPOSITION of the
           income into price, swap and costs, and the arm WITHOUT swap.
  SEAS     all markets. At the last close of month M-1 the signal for month M = the sign of the mean log return of the SAME calendar month over the previous Y years (the return of a month = log(last close
           of the month / last close of the previous month)); every one of the Y observations must exist (consecutive month ends, the market already active at the start of that month: the index of the previous month end in its own series at least 250, as in stage 1), else no position;
           Y = 3, 5, 8; weight as TSMOM, held over month M. A variant is JUDGED only with at least 8 usable windows of the 22; else 'not judged' and it counts as NOT passed (its share 0, its worst-month
           mean minus infinity inside the family medians): about 18 years of data give at most 18 observations per calendar month and market (silver, with daily bars since 2002-09, has more).
  USABLE   a window is usable when the sleeve held a position on at least 80% of its WEEKDAYS: the weekend days of bitcoin alone are not counted (CORRECTED 09.10 after the independent audit; the
           registration said 'days of the window'). The all-days count of the registration is printed beside it (table 1) and the family verdicts are printed under both counts (tables 2 and 2d).
  verdict  as stage 1: a variant passes with a positive ratio in at least 60% of its usable windows AND a positive mean in the worst months of the grid; a FAMILY passes by the MEDIAN over its three
           variants of the share and of the worst-month mean (the best variant is never picked); tie margin for the share 0.05: from 0.55 to 0.65 the word is 'граница', not 'да'. Costs x1, x2, x3 are
           printed (they scale the SPREAD only; the swap is tested by the swap-off arm and the decomposition of the income), x1 decides. FIVE families are now tested (trend, breakout, momentum, carry, seasonality): one 'yes' among five is not a confirmation before stage 2 and 3.

    python -X utf8 scripts/t577_carry_seas.py --report [--no-write]       # print; docs/reports/T577_stage1b.txt unless --no-write
    python -X utf8 scripts/t577_carry_seas.py --self-test
"""
# table:ok - the rows are the standalone statistics of a sleeve (there is no baseline arm to pair with); the number of signal changes a year stands in every row, income and floor are printed apart
# rank:ok - the carry rule ranks MARKETS by their rate differential; nothing in this file ranks results or picks a variant
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import math
import os
import random
import statistics
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t577_sieve as S  # noqa: E402

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T577_stage1b.txt")
CARRY_MIN_DIFF = 0.25            # percentage points: CARRY-SIGN is flat below it
CARRY_K = (3, 2)
SEAS_Y = (3, 5, 8)
SEAS_MIN_USABLE = 8              # a SEAS variant with fewer usable windows is not judged
BORDER = (0.55, 0.65)            # the tie margin of the share of positive windows around the 0.60 threshold
#: The rules that break a TIE of the rate differential at the edge of the rank (the one the code uses first; it is not in the registration): the verdict must not hang on them (independent audit of 09.10: several currencies often share a rate).
TIE_ARMS = (("asc", "по имени (выбор при реализации)"), ("desc", "обратно имени"), (("rand", 1), "случайно, зерно 1"), (("rand", 2), "случайно, зерно 2"))
RATES_KNOWN_FROM = "2010-01-01"  # the policy-rate table starts 2009-12: the days of a window that starts before this date are priced with the first known row of the table
VARIANTS2 = tuple([("CARRYSIGN", 0)] + [("CARRYK", k) for k in CARRY_K] + [("SEAS", y) for y in SEAS_Y])
FAMILIES2 = ("CARRY", "SEAS")
FAMILY_OF = {"CARRYSIGN": "CARRY", "CARRYK": "CARRY", "SEAS": "SEAS"}
LABEL = {("CARRYSIGN", 0): "CARRY-SIGN", ("CARRYK", 3): "CARRY-K3", ("CARRYK", 2): "CARRY-K2", ("SEAS", 3): "SEAS-3", ("SEAS", 5): "SEAS-5", ("SEAS", 8): "SEAS-8"}
OLD_MODULE = os.path.join("scripts", "t577_sieve.py")
#: The medians of the share of positive windows of the three old families at cost x1 on the set 'all' that the registered prediction (i) names (FINDINGS T-577.2): the regression control recomputes them.
STAGE1_SHARES = {"TSMOM": 0.02, "DONCHIAN": 0.09, "CSM": 0.12}


# ---------------------------------------------------------------------------------------------------------------- signals
def carry_diff(name: str, series: S.Series, rates: dict) -> np.ndarray:
    """d: the policy rate of the base currency minus that of the quote currency on each day of the series, percent a year (the pair is the market's own name, 'EURCAD~1' is EURCAD)."""
    sym = S.base_name(name)
    return S.rate_at(rates, sym[:3], series.day) - S.rate_at(rates, sym[3:], series.day)


def sig_carry_sign(d, threshold: float = CARRY_MIN_DIFF) -> np.ndarray:
    """+1 where d >= threshold, -1 where d <= -threshold, 0 between."""
    d = np.asarray(d, dtype="float64")
    s = np.zeros(len(d), dtype="int8")
    s[d >= threshold] = 1
    s[d <= -threshold] = -1
    return s


def _tie_order(names: list, tie, j: int) -> dict:
    """{name: sort key} that breaks the ties of the rank at the month end number j. 'asc': by name (the rule of the code); 'desc': by name backwards; ('rand', seed): a fixed random order that differs from one
    month end to the next (a sensitivity arm)."""
    if tie == "asc":
        return {n: n for n in names}
    if tie == "desc":
        return {n: tuple(-ord(ch) for ch in n) for n in names}
    if isinstance(tie, tuple) and len(tie) == 2 and tie[0] == "rand":
        rnd = random.Random(int(tie[1]) * 100003 + j)
        return {n: rnd.random() for n in names}
    raise ValueError("unknown tie rule %r" % (tie,))


def carry_tables(series: dict, rates: dict, k: int, min_active: int = S.CSM_MIN_ACTIVE, active_min: int = S.ACTIVE_MIN, tie="asc"):
    """(month-end days, {pair: int8 array of the signal after each month end}): among the ACTIVE currency pairs the k with the largest d are long, the k with the smallest short (d on the month-end day).
    A pair whose last close is older than a week is left out; with fewer than min_active pairs there is no position. Ties of d are broken by `tie` (the code's choice: by the name), so the table is deterministic."""
    names = sorted(n for n in series if S.base_name(n) in S.FX28)
    if not names:
        return np.zeros(0, dtype="int64"), {}
    G = np.unique(np.concatenate([series[n].day for n in names]))
    ends = S.month_end_days(G)
    table = {n: np.zeros(len(ends), dtype="int8") for n in names}
    for j, D in enumerate(ends):
        key = _tie_order(names, tie, j)
        scores = []
        for n in names:
            s = series[n]
            idx = int(np.searchsorted(s.day, D, side="right")) - 1
            if idx < active_min or D - int(s.day[idx]) > S.CSM_STALE_DAYS:
                continue
            sym = S.base_name(n)
            d = float(S.rate_at(rates, sym[:3], [int(D)])[0] - S.rate_at(rates, sym[3:], [int(D)])[0])
            scores.append((d, key[n], n))
        if len(scores) < min_active:
            continue
        scores.sort()                                                   # rank:ok - the rule ranks markets by their rate differential
        for _v, _t, n in scores[:k]:
            table[n][j] = -1
        for _v, _t, n in scores[-k:]:
            table[n][j] = 1
    return ends, table


def seas_table(series: S.Series, Y: int, active_min: int = S.ACTIVE_MIN):
    """(month-end days of the market, int8 signal after each month end): the sign of the mean log return of the NEXT calendar month over the previous Y years. Every one of the Y observations must exist
    (the month and the month before it both present in the data, the market already active at the start of that month: the index of the previous month end is at least active_min, as in stage 1), else 0. Only completed months of the past are used: nothing after the month end."""
    ends = S.month_end_days(series.day)
    tab = np.zeros(len(ends), dtype="int8")
    if len(ends) < 2:
        return ends, tab
    m = S.month_index(ends)
    pos = np.searchsorted(series.day, ends)
    close = series.close[pos]
    rmap = {}
    for j in range(1, len(ends)):
        if m[j] == m[j - 1] + 1 and pos[j - 1] >= active_min:
            rmap[int(m[j])] = math.log(close[j] / close[j - 1])
    for j in range(len(ends)):
        target = int(m[j]) + 1
        obs = [rmap.get(target - 12 * u) for u in range(1, Y + 1)]
        if any(o is None for o in obs):
            continue
        mean = sum(obs) / Y
        tab[j] = 1 if mean > 0 else (-1 if mean < 0 else 0)
    return ends, tab


# ---------------------------------------------------------------------------------------------------------------- the sleeve
def sleeve_by(universe: dict, books: dict, signal_of, nominal: float, mult: float) -> dict:
    """The sleeve of t577_sieve.sleeve with the signal of each market given by signal_of(name, series) and one nominal: {'day', 'pnl', 'expo', 'flip', 'nmk'} on the union calendar."""
    names = sorted(universe)
    if not names:
        return {"day": np.zeros(0, dtype="int64"), "pnl": np.zeros(0), "expo": np.zeros(0), "flip": np.zeros(0), "nmk": np.zeros(0)}
    G = np.unique(np.concatenate([universe[n].day for n in names]))
    pnl, expo, flip, nmk = np.zeros(len(G)), np.zeros(len(G)), np.zeros(len(G)), np.zeros(len(G))
    for n in names:
        s = universe[n]
        b = books[n]
        net, ex, fl = S.market_book(s, signal_of(n, s), b["hs"], b["cl"], b["cs"], mult, nominal)
        gi = np.searchsorted(G, s.day)
        np.add.at(pnl, gi, net)
        np.add.at(expo, gi, ex)
        np.add.at(flip, gi, fl)
        np.add.at(nmk, gi, (ex > 0).astype("float64"))
    return {"day": G, "pnl": pnl, "expo": expo, "flip": flip, "nmk": nmk}


def sleeve2(universe: dict, books: dict, rates: dict, kind: str, param: int, mult: float, tie="asc") -> dict:
    """One variant of the two new families over a set of markets (CARRY keeps only the currency pairs; `tie` is the rule for the ties of the rank, the code's choice: by the name)."""
    if kind in ("CARRYSIGN", "CARRYK"):
        uni = {n: s for n, s in universe.items() if S.base_name(n) in S.FX28}
        if kind == "CARRYSIGN":
            return sleeve_by(uni, books, lambda n, s: sig_carry_sign(carry_diff(n, s, rates)), S.NOMINAL, mult)
        ends, tabs = carry_tables(uni, rates, param, tie=tie)
        return sleeve_by(uni, books, lambda n, s: S.csm_signal(s, ends, tabs[n]), 2.0 * param, mult)
    if kind == "SEAS":
        def sig(n, s):
            e, t = seas_table(s, param)
            return S.csm_signal(s, e, t)
        return sleeve_by(universe, books, sig, S.NOMINAL, mult)
    raise ValueError("unknown family %r" % kind)


# ---------------------------------------------------------------------------------------------------------------- verdicts
def held_weekdays(res: dict, a: int, b: int):
    """The share of the WEEKDAYS of the window [a, b] on which the sleeve held a position (None without a weekday in the window). The union calendar carries the weekend days of bitcoin alone: counted among the
    days of the window they make a sleeve that cannot hold bitcoin look flat on two days of seven (independent audit of 09.10: SEAS lost five usable windows to them)."""
    day = res["day"]
    lo, hi = int(np.searchsorted(day, a, side="left")), int(np.searchsorted(day, b, side="right"))
    if hi <= lo:
        return None
    wd = ((np.asarray(day[lo:hi], dtype="int64") + 3) % 7) < 5                           # 1970-01-01 was a Thursday: (day + 3) % 7 = 0 for Monday .. 6 for Sunday
    if not wd.any():
        return None
    return float(np.mean(res["expo"][lo:hi][wd] > 0))


def window_stats2(res: dict, a: int, b: int, weekdays: bool = True):
    """t577_sieve.window_stats with 'held' counted on weekdays ('held_all' keeps the share over every day of the union calendar; weekdays=False makes 'held' the registered all-days share too)."""
    st = S.window_stats(res, a, b)
    if st is None:
        return None
    hw = held_weekdays(res, a, b) if weekdays else None
    return dict(st, held=st["held"] if hw is None else hw, held_all=st["held"])


def held_months(res: dict) -> set:
    """The month indexes in which the sleeve held a position on at least one day."""
    day = res["day"]
    if len(day) == 0:
        return set()
    m = S.month_index(day)
    return {int(x) for x in np.unique(m[np.asarray(res["expo"]) > 0])}


def longest_flat(res: dict):
    """The longest stretch of calendar days without a position BETWEEN two days with a position (None when the sleeve held a position on fewer than two days)."""
    idx = np.flatnonzero(np.asarray(res["expo"]) > 0)
    if len(idx) < 2:
        return None
    return int((np.diff(np.asarray(res["day"])[idx]) - 1).max())


def first_held_day(res: dict):
    """The ISO date of the first day with a position (None when the sleeve never held one)."""
    idx = np.flatnonzero(np.asarray(res["expo"]) > 0)
    if len(idx) == 0:
        return None
    return (dt.date(1970, 1, 1) + dt.timedelta(days=int(res["day"][idx[0]]))).isoformat()


def share_from(rows: list, start: str):
    """(share, count): the share of positive-ratio windows among the usable windows that START on or after `start` (an ISO date; the window label begins with its start) and how many such windows there are;
    (None, 0) without such a window."""
    use = [r for r in rows if r["usable"] and r["label"][:10] >= start]
    if not use:
        return None, 0
    return sum(1 for r in use if r["stats"]["ratio"] > 0) / len(use), len(use)


def passes_rule(share, worst) -> bool:
    """The stage-1 rule of a variant (and, on the medians, of a family): the share of positive windows at least PASS_SHARE AND the worst-month mean strictly positive; missing numbers never pass."""
    return bool(share is not None and share >= S.PASS_SHARE and worst is not None and worst > 0)


def variant_summary2(res: dict, windows: list, kind: str, weekdays: bool = True) -> dict:
    """t577_sieve.variant_summary with the usable windows judged on WEEKDAYS (held on at least 80% of them; weekdays=False gives the registered all-days count), plus: 'usable_all' (the registered count, always),
    'judged' (a SEAS variant with fewer than SEAS_MIN_USABLE usable windows is not judged and does not pass), 'worst_held' (in how many of the worst months the sleeve held a position), the events printed only
    for months with a position, 'flat_days' (the longest stretch without a position after the first one), 'first_held' (the date of the first position) and 'share_known_rates' (the share of positive windows
    among those that start when the rate table is complete)."""
    rows = []
    for label, a, b in windows:
        st = window_stats2(res, a, b, weekdays)
        if st is None:
            rows.append({"label": label, "usable": False, "usable_all": False, "stats": None})
            continue
        rows.append({"label": label, "usable": st["held"] >= S.USABLE_SHARE, "usable_all": st["held_all"] >= S.USABLE_SHARE, "stats": st})
    use = [r for r in rows if r["usable"]]
    pos = [r for r in use if r["stats"]["ratio"] > 0]
    mon = S.monthly(res)
    held_m = held_months(res)
    wm, nwm = S.worst_months_mean(mon)
    share = (len(pos) / len(use)) if use else None
    ratios = [r["stats"]["ratio"] for r in use]
    thins = [r["stats"]["thin"] for r in use if r["stats"]["thin"] is not None]
    ev = {k: (v if S.mi(int(k[:4]), int(k[5:])) in held_m else None) for k, v in S.event_months(mon).items()}
    share_k, n_k = share_from(rows, RATES_KNOWN_FROM)
    sm = {"rows": rows, "usable": len(use), "usable_all": sum(1 for r in rows if r["usable_all"]), "thin_max": max(thins) if thins else None,
          "n_windows": len(windows), "n_pos": len(pos), "share_pos": share, "median_ratio": statistics.median(ratios) if ratios else None, "worst_mean": wm, "worst_n": nwm,
          "worst_held": sum(1 for y, m in S.WORST_MONTHS if S.mi(y, m) in mon and S.mi(y, m) in held_m), "events": ev, "flat_days": longest_flat(res), "first_held": first_held_day(res),
          "share_known_rates": share_k, "n_known_rates": n_k, "passes": passes_rule(share, wm)}
    sm["judged"] = not (kind == "SEAS" and sm["usable"] < SEAS_MIN_USABLE)
    if not sm["judged"]:
        sm["passes"] = False
    return sm


def family_verdict2(summaries: list) -> dict:
    """The family by the MEDIAN over its variants: a variant that is NOT JUDGED enters with the share 0 and the worst-month mean minus infinity; a judged variant with no usable window has no share and is left out
    (as in stage 1). 'verdict': 'да' when the rule holds and the share is above the tie margin, 'граница' when the share lies inside it and the worst-month median is positive, else 'нет'."""
    shares = [0.0 if not s["judged"] else s["share_pos"] for s in summaries]
    shares = [x for x in shares if x is not None]
    worst = [-math.inf if not s["judged"] else s["worst_mean"] for s in summaries]
    worst = [x for x in worst if x is not None]
    med_share = statistics.median(shares) if shares else None
    med_worst = statistics.median(worst) if worst else None
    passes = passes_rule(med_share, med_worst)
    in_border = bool(med_share is not None and BORDER[0] <= med_share <= BORDER[1] and med_worst is not None and med_worst > 0)
    verdict = "граница" if in_border else ("да" if passes else "нет")
    return {"median_share": med_share, "median_worst": med_worst, "n_pass": sum(1 for s in summaries if s["passes"]), "n": len(summaries), "n_judged": sum(1 for s in summaries if s["judged"]),
            "passes": passes, "border": in_border, "verdict": verdict}


# ---------------------------------------------------------------------------------------------------------------- the analysis
def book_variants(books: dict) -> tuple:
    """(books_off, books_free): the same books with the swap switched off (the spread stays), and with the spread and the swap both switched off (the price alone)."""
    zero = lambda b: np.zeros(len(b["cl"]))                                                              # noqa: E731
    off = {n: dict(b, cl=zero(b), cs=zero(b)) for n, b in books.items()}
    free = {n: dict(b, hs=zero(b), cl=zero(b), cs=zero(b)) for n, b in books.items()}
    return off, free


def decompose(uni: dict, books: dict, rates: dict, v: tuple, spans: dict, books_off: dict = None, books_free: dict = None) -> dict:
    """The income of one variant at cost multiplier 1 split into PRICE (the books without spread and swap), SWAP (the books with the swap minus the same books without it) and COSTS (the books without the swap minus
    the books without both: the spread paid, negative), for each named span {tag: (first day, last day) or None for the whole sample of the sleeve}. Returns {tag: row or None}; a row also carries the total and the
    share of the swap in it (None when the total is not positive)."""
    off, free = (books_off, books_free) if books_off is not None and books_free is not None else book_variants(books)
    full = sleeve2(uni, books, rates, v[0], v[1], 1.0)
    nosw = sleeve2(uni, off, rates, v[0], v[1], 1.0)
    prce = sleeve2(uni, free, rates, v[0], v[1], 1.0)
    row = {}
    for tag, span in spans.items():
        a, b = span if span is not None else ((int(full["day"][0]), int(full["day"][-1])) if len(full["day"]) else (0, 0))
        sf, sn, sr = S.window_stats(full, a, b), S.window_stats(nosw, a, b), S.window_stats(prce, a, b)
        if sf is None or sn is None or sr is None:
            row[tag] = None
            continue
        total = sf["income"]
        swap = sf["income"] - sn["income"]
        row[tag] = {"price": sr["income"], "swap": swap, "costs": sn["income"] - sr["income"], "total": total, "swap_share": (swap / total) if total > 1e-12 else None, "a": a, "b": b}
    return row


def fx_old_count(universe: dict, cutoff: str = "2022-01-01") -> int:
    """The number of currency pairs (by base name) whose series starts before the cutoff date."""
    c = S.to_day(cutoff)
    return len({S.base_name(n) for n, sr in universe.items() if S.base_name(n) in S.FX28 and len(sr.day) and int(sr.day[0]) < c})


def stage1_control(universe: dict, books: dict, windows: list, registered: dict = None) -> dict:
    """The regression control of the three old families at cost x1 on the set 'all', computed with stage 1's OWN code (S.sleeve, S.variant_summary, S.family_verdict) on today's inputs: the family medians of the share of
    positive windows against the registered ones (they must agree to the two printed digits: a changed cache or input shows up here, a hash of the code cannot show it) and the usable windows of every old variant counted on
    weekdays and on all days."""
    reg = dict(STAGE1_SHARES if registered is None else registered)
    res = {v: S.sleeve(universe, books, v[0], v[1], 1.0) for v in S.VARIANTS}
    fam = {f: S.family_verdict([S.variant_summary(res[v], windows) for v in S.VARIANTS if v[0] == f]) for f in S.FAMILIES}
    use = {}
    for v in S.VARIANTS:
        sm = variant_summary2(res[v], windows, v[0])
        use[v] = (sm["usable"], sm["usable_all"])
    match = all(fam[f]["median_share"] is not None and "%.2f" % fam[f]["median_share"] == "%.2f" % reg[f] for f in S.FAMILIES)
    return {"family": fam, "usable": use, "registered": reg, "match": match}


def seas_rule_effect(universe: dict) -> dict:
    """{Y: (n, n_mild)}: the number of non-zero monthly signals of SEAS-Y over all markets with the activity rule of the code (the index of the previous month end at least 250, as in stage 1) and with the rule one close milder
    (the literal 'already active': 249); the difference is what the choice of the rule changes."""
    out = {}
    for y in SEAS_Y:
        n = m = 0
        for sr in universe.values():
            n += int(np.count_nonzero(seas_table(sr, y)[1]))
            m += int(np.count_nonzero(seas_table(sr, y, active_min=S.ACTIVE_MIN - 1)[1]))
        out[y] = (n, m)
    return out


def analyse2(universe: dict, books: dict, rates: dict, windows: list, registered: dict = None) -> dict:
    """Every number of stage 1b: cells[set][mult][variant] = {'sum', 'ours', 'mid'}, family[set][mult][family], family_noswap[set][family] (the swap off, the spread stays), family_price[set][family] (neither swap nor spread: the price alone), decomp[set][variant] (price, swap, costs on our window and on the whole
    sample), tie[(K, rule)] (CARRY-K under the other rules for the ties of the rank), family_alldays[set][family] (the family verdicts at x1 under the registered all-days count of usable windows), fx_missing,
    n_fx_old (currency pairs with a history before 2022), stage1 (the regression control of the three old families, see stage1_control). Sets: 'all' (every market) and 'legs9' (the nine grid pairs). The 'held' of every window is counted on weekdays."""
    a_o, b_o = S.to_day(S.OURS_WINDOW[0]), S.to_day(S.OURS_WINDOW[1])
    a_m, b_m = S.to_day(S.MID_WINDOW[0]), S.to_day(S.MID_WINDOW[1])
    sets = {"all": universe, "legs9": {n: v for n, v in universe.items() if S.base_name(n) in S.LEGS9}}
    present = {S.base_name(n) for n in universe}
    out = {"cells": {}, "family": {}, "family_noswap": {}, "family_price": {}, "family_alldays": {}, "tie_family": {}, "decomp": {}, "tie": {}, "n_markets": {k: len({S.base_name(n) for n in v}) for k, v in sets.items()},
           "n_fx": {k: len({S.base_name(n) for n in v if S.base_name(n) in S.FX28}) for k, v in sets.items()}, "fx_missing": [p for p in S.FX28 if p not in present],
           "n_fx_old": fx_old_count(universe)}
    books_off, books_free = book_variants(books)                                                         # books_off: the same spread, no swap; books_free: no spread, no swap (the price alone)
    for uname, uni in sets.items():
        cells_off = {v: variant_summary2(sleeve2(uni, books_off, rates, v[0], v[1], 1.0), windows, v[0]) for v in VARIANTS2}
        out["family_noswap"][uname] = {f: family_verdict2([cells_off[v] for v in VARIANTS2 if FAMILY_OF[v[0]] == f]) for f in FAMILIES2}
        cells_free = {v: variant_summary2(sleeve2(uni, books_free, rates, v[0], v[1], 1.0), windows, v[0]) for v in VARIANTS2}
        out["family_price"][uname] = {f: family_verdict2([cells_free[v] for v in VARIANTS2 if FAMILY_OF[v[0]] == f]) for f in FAMILIES2}
        out["cells"][uname], out["family"][uname] = {}, {}
        for mult in S.COST_MULTS:
            cells = {}
            for v in VARIANTS2:
                res = sleeve2(uni, books, rates, v[0], v[1], mult)
                cells[v] = {"sum": variant_summary2(res, windows, v[0]), "ours": window_stats2(res, a_o, b_o), "mid": window_stats2(res, a_m, b_m)}
                if mult == 1.0:
                    cells[v]["sum_alldays"] = variant_summary2(res, windows, v[0], weekdays=False)
            out["cells"][uname][mult] = cells
            if mult == 1.0:
                out["family_alldays"][uname] = {f: family_verdict2([cells[v]["sum_alldays"] for v in VARIANTS2 if FAMILY_OF[v[0]] == f]) for f in FAMILIES2}
            out["family"][uname][mult] = {f: family_verdict2([cells[v]["sum"] for v in VARIANTS2 if FAMILY_OF[v[0]] == f]) for f in FAMILIES2}
        out["decomp"][uname] = {v: decompose(uni, books, rates, v, {"ours": (a_o, b_o), "all": None}, books_off, books_free) for v in VARIANTS2}
    sign_sum = out["cells"]["all"][1.0][("CARRYSIGN", 0)]["sum"]
    for tie, label in TIE_ARMS:
        k_sums = []
        for k in CARRY_K:
            sm = variant_summary2(sleeve2(universe, books, rates, "CARRYK", k, 1.0, tie=tie), windows, "CARRYK")
            k_sums.append(sm)
            out["tie"][(k, label)] = {"share": sm["share_pos"], "worst": sm["worst_mean"], "usable": sm["usable"]}
        out["tie_family"][label] = family_verdict2([sign_sum] + k_sums)
    out["stage1"] = stage1_control(universe, books, windows, registered)
    out["seas_rule"] = seas_rule_effect(universe)
    return out


def judge2(an: dict, proof: tuple = (None, "")) -> dict:
    """The items of predict_1009x against the numbers at cost multiplier 1 (set 'all'); each (hit, detail). Item (g1) is read LITERALLY ('only the price': neither swap nor spread) and (g1s) with the spread kept. A family 'hits' only with the word 'да' (the share inside the tie margin is 'граница', not a hit); items (e) and (f)
    are read by the REGISTERED count of usable windows (all days of the union calendar), the weekday count stands beside it in the detail; item (i) hits when the recomputed medians of the three old families agree
    with the registered ones AND the stage-1 file is not known to be changed (proof[0] is not False; no git is no proof against)."""
    fam = an["family"]["all"][1.0]
    nos = an["family_noswap"]["all"]
    pri = an["family_price"]["all"]
    cells = an["cells"]["all"][1.0]
    sign = cells[("CARRYSIGN", 0)]["sum"]["share_pos"]
    rows = []
    for v in VARIANTS2:
        if FAMILY_OF[v[0]] != "CARRY":
            continue
        d = an["decomp"]["all"][v].get("ours")
        if d is not None:
            rows.append((LABEL[v], d["swap"], d["total"]))
    shares = [sw / tot for _l, sw, tot in rows if tot > 1e-12]
    med_sw = statistics.median(shares) if shares else None
    seas_cells = [cells[v]["sum"] for v in VARIANTS2 if v[0] == "SEAS"]
    judged_sh = [c["share_pos"] for c in seas_cells if c["judged"] and c["share_pos"] is not None]
    judged_sh_all = [cells[v]["sum_alldays"]["share_pos"] for v in VARIANTS2 if v[0] == "SEAS" and cells[v]["sum_alldays"]["judged"] and cells[v]["sum_alldays"]["share_pos"] is not None]
    yes_fams = [f for f in FAMILIES2 if fam[f]["verdict"] == "да"]
    return {"a": (fam["CARRY"]["verdict"] == "да", fam["CARRY"]), "b": (bool(sign is not None and sign >= S.PASS_SHARE), sign),
            "c": (bool(fam["CARRY"]["median_worst"] is not None and fam["CARRY"]["median_worst"] < 0), fam["CARRY"]["median_worst"]),
            "g1": (bool(pri["CARRY"]["median_share"] is not None and fam["CARRY"]["median_share"] is not None and pri["CARRY"]["median_share"] < fam["CARRY"]["median_share"]), (pri["CARRY"]["median_share"], fam["CARRY"]["median_share"])),
            "g1s": (bool(nos["CARRY"]["median_share"] is not None and fam["CARRY"]["median_share"] is not None and nos["CARRY"]["median_share"] < fam["CARRY"]["median_share"]), (nos["CARRY"]["median_share"], fam["CARRY"]["median_share"])),
            "g2": (bool(med_sw is not None and med_sw > 0.60), med_sw), "g2_rows": rows,
            "d": (fam["SEAS"]["verdict"] == "да", fam["SEAS"]),
            "e": (any(c["usable_all"] < SEAS_MIN_USABLE for c in seas_cells), ([c["usable_all"] for c in seas_cells], [c["usable"] for c in seas_cells])),
            "f": (bool(judged_sh_all and statistics.median(judged_sh_all) < 0.50), (statistics.median(judged_sh_all) if judged_sh_all else None, statistics.median(judged_sh) if judged_sh else None)),
            "z": (bool(yes_fams), yes_fams),
            "i": (bool(an["stage1"]["match"] and proof[0] is not False), (an["stage1"]["match"], proof[0]))}


def old_module_proof(hash_fn=None) -> tuple:
    """(unchanged, hash): whether scripts/t577_sieve.py is byte-identical to the committed one (git hash-object against HEAD) - the three old families keep their numbers because their code is not touched.
    unchanged is None when git gives no answer (no git, or the file is not in HEAD): then there is no proof and the report says so."""
    def default_hash():
        try:
            mine = subprocess.run(["git", "hash-object", OLD_MODULE], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout.strip()
            head = subprocess.run(["git", "rev-parse", "HEAD:" + OLD_MODULE.replace(os.sep, "/")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout.strip()
        except OSError:                                    # no git on the path
            return "", ""
        return mine, head
    mine, head = (hash_fn or default_hash)()
    if not mine or not head:
        return None, mine
    return mine == head, mine


def bar_listing_digest(roots: tuple = None) -> str:
    """The first 12 hex digits of the sha256 of the sorted (folder, name, size) list of the bar files the two stages read: the hourly rate files of the two tick caches and the daily parquet files of the Robo bar folder
    (the listing, not the content: what changes while a download runs shows here); 'нет файлов' when none is found."""
    roots = roots if roots is not None else (S.DUKA, S.ROBO, S.SRC["bars"])
    items = []
    for root in roots:
        try:
            with os.scandir(root) as it:
                for e in it:
                    if e.is_file() and (S._RE_RATES.match(e.name) or e.name.endswith("_D1.parquet")):
                        items.append((os.path.basename(os.path.normpath(root)), e.name, e.stat().st_size))
        except OSError:
            continue
    if not items:
        return "нет файлов"
    h = hashlib.sha256()
    for it_ in sorted(items):
        h.update(("%s|%s|%d" % it_ + chr(10)).encode("utf-8"))
    return h.hexdigest()[:12]


def input_digests(paths: dict = None, bar_roots: tuple = None) -> dict:
    """{name: the first 12 hex digits of the sha256} of the files that the two stages read as inputs, so that a reader can tell whether two reports saw the same inputs; by default also the listing of the bar files."""
    default = paths is None
    paths = paths if paths is not None else {k: S.SRC[k] for k in ("spreads", "census", "rates", "windows")}
    out = {}
    for k, path in paths.items():
        try:
            with open(path, "rb") as fh:
                out[k] = hashlib.sha256(fh.read()).hexdigest()[:12]
        except OSError:
            out[k] = "нет файла"
    if default:
        out["bar_files"] = bar_listing_digest(bar_roots)
    return out


# ---------------------------------------------------------------------------------------------------------------- render
def _grid(head: list, rows: list, indent: str = "   ") -> list:
    """An aligned text table: the first column to the left, the others to the right, two spaces between the columns (a row with another number of cells than the head is refused)."""
    allr = [[str(c) for c in head]] + [[str(c) for c in r] for r in rows]
    if any(len(r) != len(head) for r in allr):
        raise ValueError("a table row has %s cells, the head has %d" % (sorted({len(r) for r in allr}), len(head)))
    w = [max(len(r[i]) for r in allr) for i in range(len(head))]
    return [indent + "  ".join(c.ljust(w[i]) if i == 0 else c.rjust(w[i]) for i, c in enumerate(r)) for r in allr]


def render(an: dict, windows: list, now: str, proof: tuple, inputs: dict) -> str:
    from provenance import stamp
    f_, p_ = S._f, S._pct
    pw = lambda v: p_(v, "%+.4f")                                                           # noqa: E731 - the worst-month means in four decimals (an item of the prediction can hang on the fifth)
    iso = lambda x: (dt.date(1970, 1, 1) + dt.timedelta(days=int(x))).isoformat()          # noqa: E731
    word = lambda v: v["verdict"].upper() if v["verdict"] != "нет" else "нет"               # noqa: E731
    if proof[0] is True:
        proof_txt = "Код этапа 1 не тронут: файл scripts/t577_sieve.py совпадает с закоммиченным (хэш %s)" % (proof[1] or "-")[:12]
    elif proof[0] is False:
        proof_txt = "Код этапа 1 ИЗМЕНЁН: файл scripts/t577_sieve.py ОТЛИЧАЕТСЯ ОТ ЗАКОММИЧЕННОГО (хэш %s) - контроль регрессии НЕ пройден" % (proof[1] or "-")[:12]
    else:
        proof_txt = "Код этапа 1: хэш не проверен (нет git или файла в HEAD) для файла scripts/t577_sieve.py"
    miss = an["fx_missing"]
    L = ["T-577 / ЭТАП 1б: ПЕРЕНОС СТАВКИ И СЕЗОННОСТЬ - ЗАРАБАТЫВАЮТ ЛИ ЕЩЁ ДВА СЕМЕЙСТВА ВТОРОГО КЛАССА САМИ ПО СЕБЕ (scripts/t577_carry_seas.py --report, %s)" % now,
         stamp(profile="нет (дневные закрытия и таблица ставок, прогонов движка не было)", units={"рынков": an["n_markets"]["all"], "валютных пар": an["n_fx"]["all"], "вариантов": len(VARIANTS2), "окон T-531": len(windows),
                                                                                              "множителей издержек": len(S.COST_MULTS)},
               window="2002-09..2026-10 (валюты с 2008-01)", source="те же данные, что у этапа 1 (scripts/t577_sieve.py) и docs/data/cb_policy_rates.csv"),
         "",
         "ВОПРОС: даёт ли ПЕРЕНОС СТАВКИ (покупаем валюту, за которую платят больше, продаём ту, за которую платят меньше) или СЕЗОННОСТЬ МЕСЯЦА (месяц года, который в прошлые годы шёл вверх, покупаем, который шёл вниз - продаём)",
         "положительный доход на пол САМИ ПО СЕБЕ и зарабатывают ли они в худшие месяцы сетки. Определения и предсказание записаны ДО счёта (docs/tasks.yaml T-577 note_1009c и predict_1009x, 09.10 16:43); мера, окна, издержки",
         "и правило прохождения те же, что у этапа 1. Проверяемых семейств теперь ПЯТЬ (тренд, пробой, импульс, перенос, сезонность): одно 'да' среди пяти до этапов 2 и 3 не подтверждение.",
         proof_txt + "; таблица 5б пересчитывает три прежних семейства кодом этапа 1 на сегодняшних входах.",
         "Входы (sha256, 12 знаков): " + ", ".join("%s %s" % (k, v) for k, v in sorted(inputs.items())) + ".",
         "Валютных пар в данных %d из 28%s; с историей до 2022 года из них %d." % (an["n_fx"]["all"], (" (нет %s)" % ", ".join(miss)) if miss else "", an["n_fx_old"]),
         "Окно ПРИГОДНО, если позиция держалась не менее чем в 80% его БУДНИХ дней (выходные дни, в которых торгует один биткоин, не считаются). ИСПРАВЛЕНО 09.10 по независимой сверке: записан был счёт по ВСЕМ дням набора;",
         "он напечатан рядом (колонка 'то же по всем дням' таблицы 1), а таблица 2г даёт вердикты семейств и при нём.",
         ""]
    for uname, title in (("all", "ВСЕ РЫНКИ (перенос - только валютные пары; сезонность - все)"), ("legs9", "ДЕВЯТЬ НОГ СЕТКИ (только валюты)")):
        cells = an["cells"][uname][1.0]
        L.append("1. %s: ВАРИАНТЫ НА %d СТАРЫХ ОКНАХ T-531, ИЗДЕРЖКИ x1 (сезонность судится при 8 и более пригодных окнах)" % (title, len(windows)))
        rows = []
        for v in VARIANTS2:
            c = cells[v]["sum"]
            fl = [r["stats"]["flips_yr"] for r in c["rows"] if r["usable"]]
            rows.append([LABEL[v], "%d из %d" % (c["usable"], c["n_windows"]), c["usable_all"], f_(c["thin_max"]), "да" if c["judged"] else "НЕТ", ("%s (%d из %d)" % (f_(c["share_pos"]), c["n_pos"], c["usable"])) if c["share_pos"] is not None else "-", ("%s из %d" % (f_(c["share_known_rates"]), c["n_known_rates"])) if c["share_known_rates"] is not None else "-", f_(c["median_ratio"]),
                         pw(c["worst_mean"]), "%d / %d" % (c["worst_n"], c["worst_held"]), f_(statistics.median(fl) if fl else None, "%.0f"), "-" if c["flat_days"] is None else c["flat_days"],
                         c["first_held"] or "-", "да" if c["passes"] else "нет"])
        L += _grid(["вариант", "пригодных окон", "то же по всем дням", "тонких дней, наибольшая доля", "судится", "доля окон > 0", "то же, окна с 2010", "медиана отношения", "средний P&L в худшие месяцы",
                    "худших месяцев в данных / с позицией", "смен в год", "простой, сут", "первая позиция", "проходит"], rows)
        L.append("")
        L.append("2. %s: СЕМЕЙСТВА (медиана по трём вариантам; не судимый вариант входит с долей 0) ПРИ МНОЖИТЕЛЯХ СПРЕДА 1, 2, 3 (множитель масштабирует ТОЛЬКО спред; своп проверяется таблицами 2б и 5)" % title)
        rows = []
        for mult in S.COST_MULTS:
            for f in FAMILIES2:
                v = an["family"][uname][mult][f]
                rows.append(["x%g" % mult, f, f_(v["median_share"]), pw(v["median_worst"]), "%d из %d" % (v["n_pass"], v["n"]), v["n_judged"], word(v)])
        L += _grid(["множитель спреда", "семейство", "медиана доли окон > 0", "медиана среднего в худшие месяцы", "вариантов прошло", "судимых", "слово"], rows)
        L.append("")
        L.append("2б. %s: ТЕ ЖЕ СЕМЕЙСТВА БЕЗ СВОПА (издержки x1; 'цена и спред' - спред платится, 'только цена' - ни спреда, ни свопа; сколько вердикта делает своп)" % title)
        rows = []
        for arm, key_ in (("цена и спред", "family_noswap"), ("только цена", "family_price")):
            for f in FAMILIES2:
                v = an[key_][uname][f]
                rows.append([arm, f, f_(v["median_share"]), pw(v["median_worst"]), "%d из %d" % (v["n_pass"], v["n"]), word(v)])
        L += _grid(["рука без свопа", "семейство", "медиана доли окон > 0", "медиана среднего в худшие месяцы", "вариантов прошло", "слово"], rows)
        L.append("")
        L.append("2г. %s: ТЕ ЖЕ СЕМЕЙСТВА ПРИ ЗАПИСАННОМ СЧЁТЕ ПРИГОДНЫХ ОКОН (по ВСЕМ дням набора, с выходными биткоина; издержки x1): вердикт не должен зависеть от исправления счёта" % title)
        rows = [[f, f_(an["family_alldays"][uname][f]["median_share"]), pw(an["family_alldays"][uname][f]["median_worst"]), "%d из %d" % (an["family_alldays"][uname][f]["n_pass"], an["family_alldays"][uname][f]["n"]),
                 an["family_alldays"][uname][f]["n_judged"], word(an["family_alldays"][uname][f])] for f in FAMILIES2]
        L += _grid(["семейство", "медиана доли окон > 0", "медиана среднего в худшие месяцы", "вариантов прошло", "судимых", "слово"], rows)
        L.append("")
    L.append("2в. ПЕРЕНОС ПО РАНГУ (набор 'все', издержки x1): ЧУВСТВИТЕЛЬНОСТЬ К ПРАВИЛУ РАВЕНСТВА (ставки нескольких валют часто равны, и на границе ранга порядок решает правило; в коде выбрано 'по имени', в записи до счёта правила не было)")
    rows = []
    for k in CARRY_K:
        for tie, label in TIE_ARMS:
            t = an["tie"][(k, label)]
            rows.append(["CARRY-K%d" % k, label, t["usable"], f_(t["share"]), pw(t["worst"])])
    L += _grid(["вариант", "правило равенства", "пригодных окон", "доля окон > 0", "средний P&L в худшие месяцы"], rows)
    L.append("")
    L.append("2в2. ПЕРЕНОС ПО РАНГУ: СЕМЕЙСТВО CARRY ПО ПРАВИЛАМ РАВЕНСТВА (медиана трёх вариантов: CARRY-SIGN, который от равенства не зависит, и два K)")
    rows = [[label, f_(an["tie_family"][label]["median_share"]), pw(an["tie_family"][label]["median_worst"]), word(an["tie_family"][label])] for _t, label in TIE_ARMS]
    L += _grid(["правило равенства", "медиана доли окон > 0", "медиана среднего в худшие месяцы", "слово"], rows)
    L.append("")
    cells = an["cells"]["all"][1.0]
    L.append("3. ОКНА СОБЫТИЙ СЕТКИ: P&L листа в месяце события, проценты K (набор 'все', издержки x1; '-' - месяца нет в данных или лист не держал позиций)")
    rows = [[LABEL[v]] + [p_(cells[v]["sum"]["events"]["%d-%02d" % ym], "%+.2f") for ym in S.EVENT_MONTHS] for v in VARIANTS2]
    L += _grid(["вариант"] + ["%d-%02d" % ym for ym in S.EVENT_MONTHS], rows)
    L += ["", "4. НАШЕ ОКНО %s..%s (одно окно, для справки; набор 'все', издержки x1)" % S.OURS_WINDOW]
    rows = []
    for v in VARIANTS2:
        o = cells[v]["ours"]
        rows.append([LABEL[v]] + ([p_(o["income_yr"]), p_(o["floor"], "%.1f"), f_(o["ratio"]), f_(o["held"]), f_(o["flips_yr"], "%.0f")] if o else ["-"] * 5))
    L += _grid(["вариант", "доход в год", "пол", "отношение", "держал позицию (будни)", "смен позиции в год"], rows)
    L += ["", "5. РАЗЛОЖЕНИЕ ДОХОДА НА ЦЕНУ, СВОП И ИЗДЕРЖКИ (набор 'все', проценты K за окно; цена = счёт без спреда и свопа, своп = разность счёта с ним и без, издержки = спред)"]
    rows = []
    for v in VARIANTS2:
        for tag, nm in (("ours", "наше"), ("all", "всё")):
            d = an["decomp"]["all"][v].get(tag)
            span = "%s %s..%s" % (nm, iso(d["a"]), iso(d["b"])) if d else nm
            rows.append([LABEL[v], span] + ([p_(d["price"]), p_(d["swap"]), p_(d["costs"]), p_(d["total"]), f_(d["swap_share"])] if d else ["-"] * 5))
    L += _grid(["вариант", "окно", "цена", "своп", "издержки", "итог", "своп / итог"], rows)
    st1 = an["stage1"]
    L += ["", "5б. КОНТРОЛЬ РЕГРЕССИИ: ТРИ ПРЕЖНИХ СЕМЕЙСТВА, ПЕРЕСЧИТАННЫЕ КОДОМ ЭТАПА 1 НА СЕГОДНЯШНИХ ВХОДАХ (набор 'все', издержки x1): медиана доли окон > 0 против записанной и пригодные окна каждого варианта по будням / по всем дням"]
    rows = [[f, "%.2f" % st1["registered"][f], f_(st1["family"][f]["median_share"]), "; ".join("%s(%d) %d/%d" % (v[0], v[1], st1["usable"][v][0], st1["usable"][v][1]) for v in S.VARIANTS if v[0] == f)] for f in S.FAMILIES]
    L += _grid(["семейство", "записано", "пересчитано", "пригодных окон: будни / все дни"], rows)
    J = judge2(an, proof)
    yes = lambda t: "СБЫЛОСЬ" if t else "ПРОМАХ"                                         # noqa: E731
    sw_rows = "; ".join("%s: своп %s, итог %s" % (lab, p_(sw), p_(tot)) for lab, sw, tot in J["g2_rows"]) or "нет данных"
    L += ["", "6. ПРЕДСКАЗАНИЕ predict_1009x (записано 09.10 16:43 до счёта), ПУНКТЫ (набор 'все', издержки x1; для семейства 'сбылось' = слово 'да', 'граница' не считается)",
          "   (а) CARRY проходит этап 1, ждал 20%%: %s (слово: %s; доля %s, медиана худших месяцев %s)" % (yes(J["a"][0]), J["a"][1]["verdict"], f_(J["a"][1]["median_share"]), pw(J["a"][1]["median_worst"])),
          "   (б) у CARRY-SIGN доля окон > 0 не ниже 0.60, ждал 50%%: %s (доля %s)" % (yes(J["b"][0]), f_(J["b"][1])),
          "   (в) медиана среднего в худшие месяцы у CARRY отрицательна, ждал 65%%: %s (%s)" % (yes(J["c"][0]), pw(J["c"][1])),
          "   (г) без свопа (только цена) доля окон у CARRY ниже, чем со свопом, ждал 85%%: %s (только цена %s, со свопом %s; по прочтению 'цена и спред': %s, %s); своп больше 60%% итога у вариантов с положительным итогом на нашем окне, ждал 70%%: %s (медиана %s: доля больше 1 значит, что цена в минусе и своп её перекрывает; %s)" % (
              yes(J["g1"][0]), f_(J["g1"][1][0]), f_(J["g1"][1][1]), yes(J["g1s"][0]), f_(J["g1s"][1][0]), yes(J["g2"][0]), f_(J["g2"][1]), sw_rows),
          "   (д) SEAS проходит этап 1, ждал 3%%: %s (слово: %s)" % (yes(J["d"][0]), J["d"][1]["verdict"]),
          "   (е) хотя бы у одного варианта SEAS меньше 8 пригодных окон по записанному счёту (все дни), ждал 85%%: %s (пригодных окон по всем дням %s; по будням %s)" % (
              yes(J["e"][0]), "/".join(str(x) for x in J["e"][1][0]), "/".join(str(x) for x in J["e"][1][1])),
          "   (ж) медиана доли окон > 0 по судимым вариантам SEAS ниже 0.50, ждал 60%%: %s (по записанному счёту всех дней %s; по будням %s)" % (yes(J["f"][0]), f_(J["f"][1][0]), f_(J["f"][1][1])),
          "   (з) хотя бы одно из двух новых семейств проходит этап 1 (слово 'да'), ждал 22%%: %s (проходят: %s)" % (yes(J["z"][0]), ", ".join(J["z"][1]) or "ни одно"),
          "   (и) контроль регрессии: три прежних семейства дают прежние числа (доли окон 0.02, 0.09, 0.12 при x1) и файл этапа 1 не тронут, ждал 99%%: %s (числа %s; файл этапа 1: %s)" % (
              yes(J["i"][0]), "совпали" if st1["match"] else "НЕ совпали", {True: "не тронут", False: "ИЗМЕНЁН", None: "хэш не проверен"}[proof[0]])]
    L += ["", "ЧИТАТЬ ТАК. Мера, окна и правило те же, что у этапа 1 (scripts/t577_sieve.py); отношение листа сопоставимо с отношением сетки только по смыслу меры. Множитель x2, x3 в таблице 2 масштабирует ТОЛЬКО спред: главная издержка переноса ставки -",
          "своп, он проверяется включением и выключением (таблица 2б; рука без свопа в двух прочтениях: 'цена и спред' и 'только цена') и разложением дохода (таблица 5). Слово 'граница' - доля внутри 0.55-0.65 при положительной медиане худших месяцев: не 'да'. Сезонность судится только при 8 и более пригодных окнах.",
          "'Тонкий' день - будний день, когда в позиции меньше шести рынков (у CARRY-K2 позиций не больше четырёх, поэтому там это всегда и показателем не служит). Худшие месяцы: 'в данных / с позицией листа' (месяц без позиции входит в среднее нулём, так записано).",
          "'Первая позиция' - дата первого дня с позицией; дни окна до неё считаются днями без позиции, поэтому окно, начатое намного раньше неё, непригодно (нужно не меньше 80% будних дней с позицией). 'Простой, сут' - наибольший разрыв в календарных сутках между двумя днями с позицией (обычные выходные дают 2, праздники 3-4; значим разрыв от 10).",
          "Равенство разностей ставок на границе ранга (оно точное, не шум) решается по имени пары: это выбор при реализации, в записи до счёта правила не было; таблицы 2в и 2в2 показывают, насколько от него зависит перенос по рангу и семейство.",
          "Правило активности SEAS: наблюдение месяца берётся, если индекс конца предыдущего месяца в ряду рынка не меньше 250 (как у этапа 1, где вес нулевой на первых 250 закрытиях); это на одно закрытие строже буквального 'активен весь месяц'. Ненулевых месячных сигналов: "
          + "; ".join("SEAS-%d %d (при правиле на одно закрытие мягче %d)" % (y, an["seas_rule"][y][0], an["seas_rule"][y][1]) for y in SEAS_Y) + ".",
          "ГРАНИЦА КОРПУСА: независимых кусков истории около четырёх, ставки центробанков дают 8 валют, а перенос ставки и сезонность на этих окнах видят одни и те же кризисы; у календарного месяца не больше одного наблюдения в год на рынок,",
          "то есть около 18 за всю историю у валют (у серебра с 2002-09 больше), а в окнах начала ряда заметно меньше (дата первой позиции каждого варианта напечатана в таблице 1).",
          "ДОЛГ T-577: (1) перенос ставки в окнах до 2022 года торгует только валютными парами с историей до 2022 (%d из %d), дыры в часовых файлах Dukascopy (разрыв больше 10 суток режет ряд и заново включает разогрев в 250 закрытий) временами оставляют" % (an["n_fx_old"], an["n_fx"]["all"]),
          "меньше шести активных пар, и перенос по рангу тогда не торгует (колонка 'простой, сут'); (2) таблица ставок центробанков начинается 2009-12-31, до этого дня берётся первая известная строка: перенос в окнах, начатых раньше 2010-01-01, оценён по ставкам конца 2009 года",
          "(колонка 'то же, окна с 2010' - доля без таких окон); (3) спреды не-валют приняты, не измерены; наценка свопа Робо сегодняшняя, перенесена на все годы; издержки старых лет валют льстят (медианный спред ленты Робо 2022-2026).",
          "Скачивание недостающих рынков (нефть, индексы, золото за старые годы) - ТОЛЬКО по слову оператора в чате."]
    return "\n".join(L) + "\n"


def run(write: bool = True, universe: dict = None, books: dict = None, rates: dict = None, windows: list = None, out_path: str = None, hash_fn=None, inputs_fn=None):
    """(text, written). Everything is injectable for the tests; the defaults read the caches and the reports (the same loaders as stage 1)."""
    if universe is None:
        universe = S.build_universe()
    if books is None:
        ctx = S.load_context()
        books = S.build_books(universe, ctx["spreads"], ctx["census"], ctx["rates"])
        rates = ctx["rates"]
        universe, books = S.split_markets(universe, books)
    if rates is None:
        rates = S.load_context()["rates"]
    if windows is None:
        windows = S.load_windows(S.SRC["windows"])
    an = analyse2(universe, books, rates, windows)
    text = render(an, windows, dt.datetime.now().strftime("%d.%m.%Y %H:%M"), old_module_proof(hash_fn), (inputs_fn or input_digests)())
    if write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text, write


# ---------------------------------------------------------------------------------------------------------------- self-test
def _fx_uni(n: int = 700, prices=None, d0: int = 18000) -> dict:
    """Eight synthetic currency pairs with DISTINCT constant rate differentials under _fx_rates (the largest first: AUDJPY ... the smallest: EURUSD), prices that oscillate a little (volatility above zero)."""
    pairs = ("AUDJPY", "NZDJPY", "AUDCAD", "GBPJPY", "USDJPY", "USDCHF", "EURJPY", "EURUSD")
    out = {}
    for i, p in enumerate(pairs):
        if prices and p in prices:
            c = prices[p]
        else:
            rs = np.random.RandomState(100 + i)
            c = 100.0 * np.exp(np.cumsum(rs.randn(n) * 0.004))
        out[p] = S.Series(p, d0 + np.arange(len(c)), c)
    return out


def _fx_rates() -> dict:
    """Constant policy rates (percent): the differentials are AUDJPY 5.0, NZDJPY 4.0, AUDCAD 3.5, GBPJPY 3.0, USDJPY 2.0, USDCHF 1.5, EURJPY 1.0, EURUSD -1.0."""
    r = {"AUD": 4.0, "NZD": 3.0, "GBP": 2.0, "USD": 1.0, "CAD": 0.5, "EUR": 0.0, "CHF": -0.5, "JPY": -1.0}
    return {k: (np.array([0], dtype="int64"), np.array([v])) for k, v in r.items()}


def _seasonal_prices(years: int = 12, d0: int = 14610, drift: float = 0.004, noise: float = 0.002, seed: int = 7, months=((3, 1.0), (9, -1.0))) -> tuple:
    """(days, closes) for every calendar day from day d0 (2010-01-01): daily returns noise + a drift of `drift` x sign in the given calendar months."""
    n = int(years * 365.25)
    days = d0 + np.arange(n)
    mo = ((days.astype("datetime64[D]").astype("datetime64[M]").astype("int64")) % 12) + 1
    rs = np.random.RandomState(seed)
    r = rs.randn(n) * noise
    for m, sgn in months:
        r[mo == m] += sgn * drift
    r[0] = 0.0
    return days, 100.0 * np.exp(np.cumsum(r))


def self_test() -> int:
    import tempfile
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    def close(a, b, tol=1e-9):
        return a is not None and b is not None and abs(a - b) <= tol * max(1.0, abs(a), abs(b))

    # ---- the registered definitions are pinned
    check(VARIANTS2 == (("CARRYSIGN", 0), ("CARRYK", 3), ("CARRYK", 2), ("SEAS", 3), ("SEAS", 5), ("SEAS", 8)) and FAMILIES2 == ("CARRY", "SEAS"), "registered: six fixed variants in the registered order, two families")
    check(CARRY_MIN_DIFF == 0.25 and CARRY_K == (3, 2) and SEAS_Y == (3, 5, 8) and SEAS_MIN_USABLE == 8 and BORDER == (0.55, 0.65), "registered: the 0.25 point threshold, K = 3 and 2, Y = 3, 5, 8, at least 8 usable windows, the tie margin 0.55-0.65")
    check(S.PASS_SHARE == 0.60 and S.USABLE_SHARE == 0.80 and S.COST_MULTS == (1.0, 2.0, 3.0) and S.CSM_MIN_ACTIVE == 6 and S.ACTIVE_MIN == 250, "registered (stage 1, reused): pass share 0.60, usable share 0.80, cost multipliers, at least 6 active, 250 closes")
    check(all(FAMILY_OF[k] in FAMILIES2 for k, _p in VARIANTS2) and set(LABEL) == set(VARIANTS2), "every variant has a family and a label")
    check([t for t, _l in TIE_ARMS] == ["asc", "desc", ("rand", 1), ("rand", 2)] and TIE_ARMS[0][1] == "по имени (выбор при реализации)" and RATES_KNOWN_FROM == "2010-01-01",
          "fixed: the tie rule 'by the name' (the code's choice, not a registered one) first, then three other rules; the rate table is complete from 2010-01-01")
    # ---- the carry signals
    d = np.array([1.0, 0.25, 0.2499, 0.0, -0.2499, -0.25, -3.0])
    check(list(sig_carry_sign(d)) == [1, 1, 0, 0, 0, -1, -1], "sig_carry_sign: long from +0.25 points, short from -0.25, flat strictly inside, the threshold itself trades")
    check(list(sig_carry_sign(d, 2.0)) == [0, 0, 0, 0, 0, 0, -1], "sig_carry_sign: the threshold is a parameter")
    uni = _fx_uni()
    rates = _fx_rates()
    dd = carry_diff("AUDJPY", uni["AUDJPY"], rates)
    check(len(dd) == 700 and close(dd[0], 5.0) and close(carry_diff("EURUSD~1", uni["EURUSD"], rates)[10], -1.0), "carry_diff: base rate minus quote rate, a piece 'NAME~1' is the pair of NAME")
    stepped = dict(rates, AUD=(np.array([0, 18100], dtype="int64"), np.array([4.0, 6.0])))
    ds = carry_diff("AUDJPY", uni["AUDJPY"], stepped)
    check(close(ds[99], 5.0) and close(ds[100], 7.0), "carry_diff: a rate change applies from its day (the day itself included)")
    # ---- the carry tables
    ends, tab = carry_tables(uni, rates, 3)
    j = len(ends) - 2
    last = {p: int(tab[p][j]) for p in uni}
    check(last == {"AUDJPY": 1, "NZDJPY": 1, "AUDCAD": 1, "GBPJPY": 0, "USDJPY": 0, "USDCHF": -1, "EURJPY": -1, "EURUSD": -1}, "carry_tables K=3: the three pairs with the largest differential are long, the three with the smallest short, the middle flat")
    ends2, tab2 = carry_tables(uni, rates, 2)
    last2 = {p: int(tab2[p][j]) for p in uni}
    check(last2 == {"AUDJPY": 1, "NZDJPY": 1, "AUDCAD": 0, "GBPJPY": 0, "USDJPY": 0, "USDCHF": 0, "EURJPY": -1, "EURUSD": -1}, "carry_tables K=2: two long, two short")
    check(all(int(tab[p][0]) == 0 for p in uni), "carry_tables: before the pairs are active (the first month end) there is no position")
    early = int(np.searchsorted(ends, 18000 + 150, side="left"))
    check(early > 0 and ends[early] < 18000 + 250 and not any(int(tab[p][early]) for p in uni), "carry_tables: a month end before the pairs are ACTIVE (150 days in, 250 needed) gives no position")
    few = {p: uni[p] for p in list(uni)[:5]}
    check(not any(t.any() for t in carry_tables(few, rates, 3)[1].values()), "carry_tables: fewer than 6 active pairs give no position")
    six = {p: uni[p] for p in ("AUDJPY", "NZDJPY", "AUDCAD", "USDCHF", "EURJPY", "EURUSD")}
    last6 = [int(carry_tables(six, rates, 3)[1][p][j]) for p in sorted(six)]
    check(sorted(last6) == [-1, -1, -1, 1, 1, 1], "carry_tables: exactly 6 active pairs are enough: three long, three short")
    stale = dict(uni)
    stale["AUDJPY"] = S.Series("AUDJPY", uni["AUDJPY"].day[:400], uni["AUDJPY"].close[:400])
    last_s = {p: int(carry_tables(stale, rates, 3)[1][p][j]) for p in stale}
    check(last_s["AUDJPY"] == 0 and last_s["NZDJPY"] == 1 and last_s["AUDCAD"] == 1 and last_s["GBPJPY"] == 1 and last_s["EURJPY"] == -1, "carry_tables: a pair whose last close is older than a week is left out; the rest are ranked without it")
    noncur = dict(uni)
    noncur["BTCUSD"] = S.Series("BTCUSD", uni["EURUSD"].day, uni["EURUSD"].close * 7.0)
    check("BTCUSD" not in carry_tables(noncur, rates, 3)[1] and carry_tables(noncur, rates, 3)[1]["AUDJPY"][j] == 1, "carry_tables: only currency pairs take part (a non-currency market is not ranked)")
    tie = dict(rates, EUR=(np.array([0], dtype="int64"), np.array([2.5])))                 # EURJPY 3.5 = AUDCAD 3.5 (a tie for the third place from the top), EURUSD 1.5 = USDCHF 1.5 (for the third from the bottom)
    _e, tab_t = carry_tables(uni, tie, 3)
    top = sorted(p for p in uni if int(tab_t[p][j]) == 1)
    bottom = sorted(p for p in uni if int(tab_t[p][j]) == -1)
    check(top == ["AUDJPY", "EURJPY", "NZDJPY"] and bottom == ["EURUSD", "USDCHF", "USDJPY"], "carry_tables: a tie is broken by the name (the later name wins the top place), still exactly three long and three short")
    check(carry_tables({}, rates, 3)[1] == {} and len(carry_tables({}, rates, 3)[0]) == 0, "carry_tables: no pairs, no table")
    tie2 = dict(rates, EUR=(np.array([0], dtype="int64"), np.array([2.5])), GBP=(np.array([0], dtype="int64"), np.array([1.0])))     # ties at BOTH edges: AUDCAD = EURJPY = 3.5, GBPJPY = USDJPY = 2.0

    def sides(rule):
        _e5, tb = carry_tables(uni, tie2, 3, tie=rule)
        return sorted(q for q in uni if int(tb[q][j]) == 1), sorted(q for q in uni if int(tb[q][j]) == -1)
    top_a, bot_a = sides("asc")
    top_d, bot_d = sides("desc")
    check(top_a == ["AUDJPY", "EURJPY", "NZDJPY"] and bot_a == ["EURUSD", "GBPJPY", "USDCHF"], "carry_tables tie 'asc': at the edge of the rank the later name takes the top place and the earlier name the bottom place")
    check(top_d == ["AUDCAD", "AUDJPY", "NZDJPY"] and bot_d == ["EURUSD", "USDCHF", "USDJPY"], "carry_tables tie 'desc': the opposite choice at both edges")
    for rule in ("asc", "desc", ("rand", 1), ("rand", 2)):
        tp, bt = sides(rule)
        check(len(tp) == 3 and len(bt) == 3 and not set(tp) & set(bt) and {"AUDJPY", "NZDJPY"} <= set(tp) and {"EURUSD", "USDCHF"} <= set(bt),
              "carry_tables tie %r: exactly three long and three short, the untied pairs keep their places" % (rule,))
    check(sides(("rand", 1)) == sides(("rand", 1)) and sides("asc") == sides("asc"), "carry_tables: the same tie rule gives the same table twice")
    tb_r1 = carry_tables(uni, tie2, 3, tie=("rand", 1))[1]
    tb_r2 = carry_tables(uni, tie2, 3, tie=("rand", 2))[1]
    tb_as = carry_tables(uni, tie2, 3, tie="asc")[1]
    pats = lambda tb: {tuple(int(tb[q][jj]) for q in sorted(uni)) for jj in range(len(ends))} - {(0,) * len(uni)}           # noqa: E731
    check(any(not np.array_equal(tb_r1[q], tb_r2[q]) for q in uni) and len(pats(tb_r1)) >= 2 and len(pats(tb_as)) == 1,
          "carry_tables: the two random seeds differ, a random rule changes its choice from one month end to the next, the rule 'by the name' never does")
    raised_u = False
    try:
        carry_tables(uni, rates, 3, tie=("nope", 1))
    except ValueError:
        raised_u = True
    check(raised_u, "carry_tables: an unknown tuple rule is refused as well")
    raised_t = False
    try:
        carry_tables(uni, rates, 3, tie="nope")
    except ValueError:
        raised_t = True
    check(raised_t, "carry_tables: an unknown tie rule is refused")
    # the activity boundary: a pair is active from the month end whose index in its own series is 250 (the 251st close), as in stage 1; the week boundary of a stale close
    D0 = int(ends[int(np.searchsorted(ends, 18000 + 260, side="left"))])                 # a month end at least 260 days into the data

    def shifted(late):
        out_ = {}
        for q in uni:
            s0 = D0 - 249 if q in late else D0 - 250                                      # the index of D0 in the series: 249 (not active yet) or 250 (active)
            out_[q] = S.Series(q, s0 + np.arange(400), uni[q].close[:400])
        return out_

    def table_at(universe_x):
        e_x, t_x = carry_tables(universe_x, rates, 3)
        jj = int(np.searchsorted(e_x, D0))
        return {q: int(t_x[q][jj]) for q in universe_x}, int(e_x[jj])
    at_250, d_at = table_at(shifted(()))
    at_249, _d = table_at(shifted(tuple(uni)))
    mixed6, _d = table_at(shifted(("AUDJPY", "EURUSD")))
    mixed5, _d = table_at(shifted(("AUDJPY", "EURUSD", "USDCHF")))
    check(d_at == D0 and at_250 == last and not any(at_249.values()), "carry_tables: at index 250 all pairs are active (the full ranking), at index 249 none is")
    check(mixed6 == {"AUDJPY": 0, "EURUSD": 0, "NZDJPY": 1, "AUDCAD": 1, "GBPJPY": 1, "USDJPY": -1, "USDCHF": -1, "EURJPY": -1} and not any(mixed5.values()),
          "carry_tables: six pairs at index 250 are ranked among themselves (the two late ones stay flat), five are too few: no position")

    def cut_at(last_day):
        out_ = dict(uni)
        s_ = uni["AUDJPY"]
        keep_ = s_.day <= last_day
        out_["AUDJPY"] = S.Series("AUDJPY", s_.day[keep_], s_.close[keep_])
        return out_
    fresh7, _d = table_at(cut_at(D0 - 7))
    stale8, _d = table_at(cut_at(D0 - 8))
    check(fresh7["AUDJPY"] == 1 and stale8["AUDJPY"] == 0 and stale8["NZDJPY"] == 1 and stale8["GBPJPY"] == 1 and stale8["USDJPY"] == 0 and stale8["EURUSD"] == -1,
          "carry_tables: a last close seven days old is still fresh, eight days old is stale and the pair is left out of the ranking")
    stepped2 = dict(rates, AUD=(np.array([0, 18400], dtype="int64"), np.array([4.0, -2.0])), JPY=(np.array([0, 18500], dtype="int64"), np.array([-1.0, 4.5])))
    _e3, tab_s = carry_tables(uni, stepped2, 3)
    m1 = int(np.searchsorted(ends, 18399, side="right")) - 1                       # the last month end before both steps
    m2 = int(np.searchsorted(ends, 18400, side="left"))                            # the first month end from the AUD step on, before the JPY step
    check(ends[m1] > 18250 and 18400 <= ends[m2] < 18500, "test setup: a month end after the market is active and before both steps, and one between the steps")
    before = {p_: int(tab_s[p_][m1]) for p_ in uni}
    between = {p_: int(tab_s[p_][m2]) for p_ in uni}
    check(before == {"AUDJPY": 1, "NZDJPY": 1, "AUDCAD": 1, "GBPJPY": 0, "USDJPY": 0, "USDCHF": -1, "EURJPY": -1, "EURUSD": -1}
          and between == {"AUDJPY": -1, "NZDJPY": 1, "AUDCAD": -1, "GBPJPY": 1, "USDJPY": 1, "USDCHF": 0, "EURJPY": 0, "EURUSD": -1},
          "carry_tables: the rates of the month-end DAY are used for BOTH currencies: after AUD falls from 4 to -2 on day 18400 (and before JPY rises from -1 to 4.5 on day 18500) the AUD pairs go to the short side and the ranking follows")
    pieces = {("AUDJPY~1" if p_ == "AUDJPY" else p_): S.Series("AUDJPY~1" if p_ == "AUDJPY" else p_, uni[p_].day, uni[p_].close) for p_ in uni}
    _e4, tab_p = carry_tables(pieces, rates, 3)
    check(int(tab_p["AUDJPY~1"][j]) == 1 and {p_: int(tab_p[p_][j]) for p_ in pieces if p_ != "AUDJPY~1"} == {p_: v_ for p_, v_ in last.items() if p_ != "AUDJPY"},
          "carry_tables: a piece 'NAME~1' of a pair is ranked as the pair NAME")
    # ---- the seasonal table
    days, c = _seasonal_prices(12)
    sa = S.Series("SEA", days, c)
    se, st = seas_table(sa, 3)
    mons = ((se.astype("datetime64[D]").astype("datetime64[M]").astype("int64")) % 12) + 1             # the month of each month end
    # the signal at the end of FEBRUARY (the next month is March) is long, at the end of AUGUST (September next) short, once three years exist
    feb = [i for i in range(len(se)) if mons[i] == 2]
    aug = [i for i in range(len(se)) if mons[i] == 8]
    check(all(int(st[i]) == 1 for i in feb[4:]) and all(int(st[i]) == -1 for i in aug[4:]) and len(feb) > 8, "seas_table Y=3: the signal for March is long and for September short once three ACTIVE years of the month exist (the fifth February of the data)")
    check(int(st[feb[3]]) == 0 and int(st[aug[3]]) == 0, "seas_table Y=3: the observation of a month before the market was active (250 closes) does not count: the fourth February is still flat")
    check(all(int(st[i]) == 0 for i in range(len(st)) if int(se[i]) < days[0] + 3 * 365), "seas_table Y=3: no position until three years of the same month exist")
    cut = 80
    se_c, st_c = seas_table(S.Series("SEA", days[:int(se[cut] - days[0]) + 1], c[:int(se[cut] - days[0]) + 1]), 3)
    check(len(st_c) == cut + 1 and list(st_c) == list(st[:cut + 1]), "seas_table: nothing after a month end enters its signal (the table of a series cut at a month end equals the head of the full one)")
    se5, st5 = seas_table(sa, 5)
    check(not any(int(st5[i]) for i in range(len(st5)) if int(se5[i]) < days[0] + 5 * 365) and any(int(st5[i]) for i in range(len(st5))), "seas_table Y=5: no position before five years, positions after")
    check(not seas_table(sa, 8)[1][: 8 * 12 - 1].any(), "seas_table Y=8: nothing in the first eight years")
    gap_days = np.concatenate([days[:1000], days[1000 + 40:]])
    gap_c = np.concatenate([c[:1000], c[1000 + 40:]])
    se_g, st_g = seas_table(S.Series("G", gap_days, gap_c), 3)
    m_g = S.month_index(se_g)
    check(len(se_g) > 2 and bool(np.all(np.diff(m_g) >= 1)), "seas_table: a hole in the data does not break the table (month ends stay in order)")
    mon_all = (days.astype("datetime64[D]").astype("datetime64[M]").astype("int64"))
    march12 = int(mon_all[np.flatnonzero((mon_all % 12 == 2) & (days > 14610 + 700))[0]])          # the month index of the first March after the second year (March 2012)
    keep = mon_all != march12
    se_m, st_m = seas_table(S.Series("M", days[keep], c[keep]), 3)
    m_m = S.month_index(se_m)
    j_apr = int(np.flatnonzero(m_m == march12 + 12 * 3)[0])                                  # the month end of the same March three years later: the signal there is for April
    se_f, st_f = seas_table(sa, 3)
    m_f = S.month_index(se_f)
    j_apr_f = int(np.flatnonzero(m_f == march12 + 12 * 3)[0])
    check(int(st_f[j_apr_f]) != 0 and int(st_m[j_apr]) == 0, "seas_table Y=3: the April after a month missing from the data has no valid observation (its return would span two months): the April signal three years later is flat, with the month present it is not")
    short = S.Series("S", days[:100], c[:100])
    check(not seas_table(short, 3)[1].any(), "seas_table: a short series has no signal")
    check(len(seas_table(S.Series("E", [], []), 3)[0]) == 0, "seas_table: an empty series gives an empty table")
    flat = S.Series("F", days, np.full(len(days), 5.0))
    check(not seas_table(flat, 3)[1].any(), "seas_table: a flat market has a mean of zero in every month: no position")
    nothing = S.Series("N", days, c)
    act = seas_table(nothing, 3, active_min=10 ** 6)[1]
    check(not act.any(), "seas_table: a market that never becomes active has no signal")
    jd = np.arange(14610, 14610 + 6 * 366)
    cj = np.full(len(jd), 100.0)
    mo_j = jd.astype("datetime64[D]").astype("datetime64[M]").astype("int64")
    last_of_month = np.concatenate((np.flatnonzero(np.diff(mo_j)), [len(jd) - 1]))
    for i_ in last_of_month:
        if mo_j[i_] % 12 == 2:
            cj[i_] = 101.0                                                    # a one-day jump on the LAST day of every March
    se_j, st_j = seas_table(S.Series("J", jd, cj), 3)
    cm_j = (se_j.astype("datetime64[D]").astype("datetime64[M]").astype("int64") % 12) + 1
    feb_j = [i_ for i_ in range(len(se_j)) if cm_j[i_] == 2]
    mar_j = [i_ for i_ in range(len(se_j)) if cm_j[i_] == 3]
    check(int(st_j[feb_j[-1]]) == 1 and int(st_j[mar_j[-1]]) == -1,
          "seas_table: a month's return runs from the LAST close of the previous month to the last close of the month (a one-day jump on the last day of March is a plus for March and a minus for the April that follows)")
    def one_march(offset):
        """Y = 1: the signal for March 2012 from the March 2011 return when the index of the February 2011 month end is 250 (offset 0) or 249 (offset 1)."""
        e_feb = S.to_day("2011-02-28")
        dd = e_feb - 250 + offset + np.arange(900)
        cc = np.where(dd > e_feb, 110.0, 100.0)
        e_, t_ = seas_table(S.Series("B", dd, cc), 1)
        return int(t_[int(np.flatnonzero(e_ == S.to_day("2012-02-29"))[0])])
    check(one_march(0) == 1 and one_march(1) == 0, "seas_table: an observation counts when the previous month end has index 250 or more in the market's own series (the 251st close, as in stage 1), not at 249")
    check(int(seas_table(S.Series("A", [], []), 3, active_min=0)[1].size) == 0, "seas_table: an empty series gives no signal at all")

    def march_signal(rets):
        dd = S.to_day("2008-01-01") + np.arange(365 * 6)
        mo_d = S.month_index(dd)
        lvl = np.full(len(dd), 100.0)
        for yr_, r_ in zip((2010, 2011, 2012), rets):
            lvl[mo_d >= S.mi(yr_, 3)] *= (1.0 + r_)                                # the level steps on the 1st of March and stays: the March return is r, every other month is flat
        e_, t_ = seas_table(S.Series("L", dd, lvl), 3)
        return int(t_[int(np.flatnonzero(e_ == S.to_day("2013-02-28"))[0])])
    check(march_signal((0.5, -0.1, -0.1)) == 1 and march_signal((-0.5, 0.1, 0.1)) == -1, "seas_table: the sign is the sign of the MEAN of the logs, not the majority, the median or the latest year (+50%, -10%, -10%: mean of logs +0.065, majority, median and latest negative)")
    check(march_signal((1.0, -0.4, -0.4)) == -1 and march_signal((0.2, 0.1, 0.3)) == 1 and march_signal((-0.2, -0.1, -0.3)) == -1,
          "seas_table: a month's return is a LOG return: March returns of +100%, -40%, -40% have a positive simple mean (+0.07) but a negative log mean (-0.33): the signal is short")
    # ---- the sleeve: the aggregation equals stage 1's, the accounting of the swap is credit-positive
    trend = S._uni({"A": S._trend_walk(900, 1), "B": S._trend_walk(900, 2, drift=0.0025), "C": S._trend_walk(850, 3), "D": S._wave(900, 4), "E": S._trend_walk(900, 5), "F": S._trend_walk(900, 6), "G": S._trend_walk(900, 7)})
    bk = S._zero_books(trend, 2e-4, 1e-4, -1e-4)
    ref = S.sleeve(trend, bk, "TSMOM", 60, 1.0)
    mine = sleeve_by(trend, bk, lambda nm, s: S.sig_tsmom(s.close, 60), S.NOMINAL, 1.0)
    check(all(np.array_equal(ref[k], mine[k]) for k in ("day", "pnl", "expo", "flip", "nmk")), "sleeve_by: with the TSMOM signal it equals stage 1's sleeve to the last digit (the aggregation is the same)")
    ends_c, tabs_c = S.csm_tables(trend, 60)
    ref2 = S.sleeve(trend, bk, "CSM", 60, 2.0)
    mine2 = sleeve_by(trend, bk, lambda nm, s: S.csm_signal(s, ends_c, tabs_c[nm]), S.NOMINAL_CSM, 2.0)
    check(all(np.array_equal(ref2[k], mine2[k]) for k in ("day", "pnl", "expo", "flip", "nmk")), "sleeve_by: with the CSM signal and a cost multiplier of 2 it equals stage 1's sleeve to the last digit")
    check(len(sleeve_by({}, {}, lambda nm, s: None, 10.0, 1.0)["day"]) == 0, "sleeve_by: an empty set of markets gives an empty sleeve")
    books_cr = S._zero_books(uni, 0.0, 1e-4, -2e-4)
    books_nocr = S._zero_books(uni, 0.0, 0.0, 0.0)
    r_with = sleeve2(uni, books_cr, rates, "CARRYSIGN", 0, 1.0)
    r_without = sleeve2(uni, books_nocr, rates, "CARRYSIGN", 0, 1.0)
    exp_swap = 0.0
    for p in uni:
        s = uni[p]
        sg = sig_carry_sign(carry_diff(p, s, rates))
        w = S.weights(s.close, sg, S.NOMINAL)
        span = np.diff(s.day).astype("float64")
        wp = w[:-1]
        exp_swap += float(np.sum(np.abs(wp) * span * np.where(wp > 0, 1e-4, np.where(wp < 0, -2e-4, 0.0))))
    got_swap = float(r_with["pnl"].sum() - r_without["pnl"].sum())
    check(close(got_swap, exp_swap, 1e-9) and exp_swap != 0.0, "sleeve2 CARRYSIGN: the swap booked is |weight| x calendar days x the rate of the held side (long +1e-4, short -2e-4 per day), summed over the pairs")
    long_only = {p: uni[p] for p in ("AUDJPY", "NZDJPY")}                         # both carry long under rates
    bl = S._zero_books(long_only, 0.0, 3e-4, -9e-4)
    flatp = {p: S.Series(p, long_only[p].day, long_only[p].close) for p in long_only}
    swp = sleeve2(flatp, bl, rates, "CARRYSIGN", 0, 1.0)["pnl"].sum() - sleeve2(flatp, S._zero_books(flatp), rates, "CARRYSIGN", 0, 1.0)["pnl"].sum()
    check(swp > 0, "sleeve2 CARRYSIGN: a long carry position earns the long rate when it is credited (positive)")
    only_k = sleeve2(uni, books_nocr, rates, "CARRYK", 3, 1.0)
    check(float(only_k["expo"].max()) > 0 and float(only_k["nmk"].max()) <= 6.0 + 1e-9, "sleeve2 CARRYK 3: at most 3 + 3 pairs are held on any day")
    only_k2 = sleeve2(uni, books_nocr, rates, "CARRYK", 2, 1.0)
    check(float(only_k2["nmk"].max()) <= 4.0 + 1e-9 and float(only_k2["nmk"].max()) > 0, "sleeve2 CARRYK 2: at most 2 + 2 pairs are held on any day")

    def expo_oracle(universe, signals, nominal):
        """The exposure per day of a set of markets from the stage-1 weights with the given nominal (an independent build of what sleeve_by must book)."""
        G = np.unique(np.concatenate([universe[nm].day for nm in universe]))
        tot = np.zeros(len(G))
        for nm in universe:
            sr_ = universe[nm]
            w = S.weights(sr_.close, signals[nm], nominal)
            e = np.zeros(len(w))
            e[1:] = np.abs(w[:-1])
            np.add.at(tot, np.searchsorted(G, sr_.day), e)
        return tot
    sig_sign = {p_: sig_carry_sign(carry_diff(p_, uni[p_], rates)) for p_ in uni}
    check(np.allclose(sleeve2(uni, books_nocr, rates, "CARRYSIGN", 0, 1.0)["expo"], expo_oracle(uni, sig_sign, 10.0), rtol=0, atol=1e-12), "sleeve2 CARRYSIGN: every held pair carries the stage-1 weight with the nominal 10")
    for kk in (3, 2):
        e_k, t_k = carry_tables(uni, rates, kk)
        sig_k = {p_: S.csm_signal(uni[p_], e_k, t_k[p_]) for p_ in uni}
        check(np.allclose(sleeve2(uni, books_nocr, rates, "CARRYK", kk, 1.0)["expo"], expo_oracle(uni, sig_k, 2.0 * kk), rtol=0, atol=1e-12), "sleeve2 CARRYK %d: every held pair carries the stage-1 weight with the nominal %d (k long plus k short)" % (kk, 2 * kk))
    sdays, sclose = _seasonal_prices(12)
    su1 = {"SEA": S.Series("SEA", sdays, sclose)}
    e_s, t_s = seas_table(su1["SEA"], 3)
    check(np.allclose(sleeve2(su1, S._zero_books(su1, 0.0), rates, "SEAS", 3, 1.0)["expo"], expo_oracle(su1, {"SEA": S.csm_signal(su1["SEA"], e_s, t_s)}, 10.0), rtol=0, atol=1e-12) and float(sleeve2(su1, S._zero_books(su1, 0.0), rates, "SEAS", 3, 1.0)["expo"].max()) > 0,
          "sleeve2 SEAS: the position is held from a month end over the next month with the stage-1 weight and the nominal 10")
    mixed = dict(uni)
    mixed["BTCUSD"] = S.Series("BTCUSD", uni["EURUSD"].day, uni["EURUSD"].close * 7.0)
    bm = S._zero_books(mixed, 0.0, 1e-4, -2e-4)
    check(np.array_equal(sleeve2(mixed, bm, rates, "CARRYSIGN", 0, 1.0)["pnl"], sleeve2(uni, S._zero_books(uni, 0.0, 1e-4, -2e-4), rates, "CARRYSIGN", 0, 1.0)["pnl"]),
          "sleeve2: a non-currency market does not enter the carry families")
    sea_days, sea_c = _seasonal_prices(12)
    su = {"SEA": S.Series("SEA", sea_days, sea_c)}
    bs = S._zero_books(su, 0.0)
    res_s = sleeve2(su, bs, rates, "SEAS", 3, 1.0)
    cum_s = float(res_s["pnl"].sum())
    rnd_days, rnd_c = _seasonal_prices(12, drift=0.0, seed=11)
    ru = {"RND": S.Series("RND", rnd_days, rnd_c)}
    res_r = sleeve2(ru, S._zero_books(ru, 0.0), rates, "SEAS", 3, 1.0)
    check(cum_s > 0.2 and cum_s > 5 * abs(float(res_r["pnl"].sum())), "sleeve2 SEAS: a market with a real March/September pattern earns clearly more than a market without one")
    first_pos = {}
    for yy in (3, 5, 8):
        ex_ = sleeve2(su, bs, rates, "SEAS", yy, 1.0)["expo"]
        first_pos[yy] = int(np.flatnonzero(ex_ > 0)[0]) if (ex_ > 0).any() else None
    check(first_pos[3] is not None and first_pos[5] is not None and first_pos[8] is not None and first_pos[3] < first_pos[5] < first_pos[8],
          "sleeve2 SEAS: the parameter is the number of years: Y = 5 starts later than Y = 3 and Y = 8 later than Y = 5")
    try:
        sleeve2(su, bs, rates, "NOPE", 1, 1.0)
        raised = False
    except ValueError:
        raised = True
    check(raised, "sleeve2: an unknown family is refused")
    # ---- the summaries and the family rule
    base = {"rows": [], "usable": 10, "thin_windows": 0, "thin_max": None, "n_windows": 22, "share_pos": 0.7, "median_ratio": 0.3, "worst_mean": 0.002, "worst_n": 14, "events": {}, "passes": True}
    wl_ = [("w%d" % i, 18000 + i * 100, 18000 + i * 100 + 400) for i in range(4)]
    res_u = {"day": np.arange(18000, 19000), "pnl": np.full(1000, 1e-4), "expo": np.ones(1000), "flip": np.zeros(1000), "nmk": np.ones(1000)}
    sm_c = variant_summary2(res_u, wl_, "CARRYK")
    check(sm_c["judged"] is True and sm_c["usable"] == 4 and variant_summary2(res_u, wl_, "CARRYSIGN")["judged"] is True, "variant_summary2: a CARRY variant is always judged")
    sm_s = variant_summary2(res_u, wl_, "SEAS")
    check(sm_s["judged"] is False and sm_s["passes"] is False and sm_s["usable"] == 4, "variant_summary2: a SEAS variant with fewer than 8 usable windows is not judged and does not pass (even with a positive share)")
    wl_big = [("w%d" % i, 18000 + i * 10, 18000 + i * 10 + 400) for i in range(9)]
    sm_s9 = variant_summary2(res_u, wl_big, "SEAS")
    check(sm_s9["judged"] is True and sm_s9["usable"] == 9, "variant_summary2: eight or more usable windows are judged (nine here)")
    wl8 = wl_big[:8]
    check(variant_summary2(res_u, wl8, "SEAS")["judged"] is True and variant_summary2(res_u, wl_big[:7], "SEAS")["judged"] is False, "variant_summary2: exactly eight usable windows are judged, seven are not")
    # the weekday count of held days: the weekend days of bitcoin alone must not make a sleeve look flat
    wd_days = S.to_day("2012-01-02") + np.arange(70)                                      # Monday 2012-01-02 ... ten full weeks
    is_wd = np.array([(dt.date(1970, 1, 1) + dt.timedelta(days=int(x_))).weekday() < 5 for x_ in wd_days])         # the datetime module as the oracle of the weekdays
    res_wd = {"day": wd_days, "pnl": np.where(is_wd, 1e-4, 0.0), "expo": np.where(is_wd, 1.0, 0.0), "flip": np.zeros(70), "nmk": np.where(is_wd, 6.0, 0.0)}
    a_w, b_w = int(wd_days[0]), int(wd_days[-1])
    check(close(held_weekdays(res_wd, a_w, b_w), 1.0) and close(S.window_stats(res_wd, a_w, b_w)["held"], 50 / 70.0), "held_weekdays: a sleeve that holds on every weekday and on no weekend day held 100% of the weekdays (the share over all days is 5/7)")
    st_w = window_stats2(res_wd, a_w, b_w)
    check(close(st_w["held"], 1.0) and close(st_w["held_all"], 50 / 70.0) and close(window_stats2(res_wd, a_w, b_w, weekdays=False)["held"], 50 / 70.0),
          "window_stats2: 'held' is the weekday share, 'held_all' the registered all-days share, weekdays=False puts the registered share into 'held'")
    expo_fl = np.where(is_wd, 1.0, 0.0)
    expo_fl[int(np.flatnonzero(is_wd)[0])] = 0.0
    expo_fl[int(np.flatnonzero(is_wd)[-1])] = 0.0
    check(close(held_weekdays(dict(res_wd, expo=expo_fl), a_w, b_w), 48 / 50.0) and close(held_weekdays(dict(res_wd, expo=expo_fl), a_w, int(wd_days[np.flatnonzero(is_wd)[-1]])), 48 / 50.0)
          and close(held_weekdays(res_wd, a_w + 7, a_w + 13), 1.0), "held_weekdays: both ends of the window count (48 of 50 weekdays held when the first and the last were flat)")
    check(close(window_stats2(res_wd, a_w + 5, a_w + 6)["held"], 0.0) and close(window_stats2(dict(res_wd, expo=np.ones(70)), a_w + 5, a_w + 6)["held"], 1.0),
          "window_stats2: a weekend-only window falls back to the all-days share in 'held' too (0 for a sleeve flat on weekends, 1 for one that holds on them)")
    smw = variant_summary2(res_wd, [("w", a_w, b_w)], "SEAS")
    sma = variant_summary2(res_wd, [("w", a_w, b_w)], "SEAS", weekdays=False)
    check(smw["usable"] == 1 and smw["usable_all"] == 0 and sma["usable"] == 0 and sma["usable_all"] == 0, "variant_summary2: the window is usable by weekdays and not by the registered count; 'usable_all' is the registered count in both modes")
    res_wk = {k_: v_[is_wd] for k_, v_ in res_wd.items()}
    ref_s = S.variant_summary(res_wk, [("w", a_w, b_w)])
    mine_s = variant_summary2(res_wk, [("w", a_w, b_w)], "CARRYK")
    check(all(ref_s[k_] == mine_s[k_] for k_ in ("usable", "share_pos", "median_ratio", "worst_mean", "worst_n")) and mine_s["usable"] == 1, "variant_summary2: on a calendar of weekdays only it equals stage 1's summary")
    check(held_weekdays(res_wd, a_w + 5, a_w + 6) is None and held_weekdays(res_wd, b_w + 10, b_w + 20) is None and close(window_stats2(res_wd, a_w + 5, a_w + 6)["held_all"], 0.0),
          "held_weekdays: a window of a weekend only (or with no day at all) has no weekday share; window_stats2 then keeps the all-days share")
    mdays = S.to_day("2010-11-01") + np.arange(S.to_day("2011-09-01") - S.to_day("2010-11-01"))
    mo_m = S.month_index(mdays)
    flag_m = (mo_m == S.mi(2010, 12)) | (mo_m == S.mi(2011, 7))
    res_m = {"day": mdays, "pnl": np.where(flag_m, 1e-4, 0.0), "expo": np.where(flag_m, 1.0, 0.0), "flip": np.zeros(len(mdays)), "nmk": np.where(flag_m, 6.0, 0.0)}
    check(held_months(res_m) == {S.mi(2010, 12), S.mi(2011, 7)} and held_months({"day": np.zeros(0, dtype="int64"), "expo": np.zeros(0)}) == set(), "held_months: the months with at least one day with a position")
    sm_m = variant_summary2(res_m, [("w", int(mdays[0]), int(mdays[-1]))], "CARRYK")
    check(sm_m["worst_n"] == 3 and sm_m["worst_held"] == 2 and sm_m["events"]["2011-08"] is None and sm_m["events"]["2008-10"] is None,
          "variant_summary2: of the worst months in the data (2010-12, 2011-06, 2011-07) the sleeve held in two; an event month without a position stays missing")
    check(sm_m["flat_days"] == 181 and sm_m["first_held"] == "2010-12-01", "variant_summary2: 181 days between the last day of December 2010 and the first of July 2011 without a position")
    base_d = S.to_day("2012-01-02")
    d10 = np.array([base_d + k_ for k_ in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11)])                  # two full working weeks
    res_b8 = {"day": d10, "pnl": np.zeros(10), "expo": np.array([1.0] * 8 + [0.0] * 2), "flip": np.zeros(10), "nmk": np.full(10, 6.0)}
    res_b7 = dict(res_b8, expo=np.array([1.0] * 7 + [0.0] * 3))
    check(variant_summary2(res_b8, [("w", int(d10[0]), int(d10[-1]))], "CARRYK")["usable"] == 1 and variant_summary2(res_b7, [("w", int(d10[0]), int(d10[-1]))], "CARRYK")["usable"] == 0,
          "variant_summary2: a window held on exactly 80% of its weekdays is usable, on 70% it is not")
    sm_zero = variant_summary2(res_b8, [("w", int(d10[0]), int(d10[-1]))], "CARRYK")
    check(sm_zero["share_pos"] == 0.0 and sm_zero["n_pos"] == 0 and sm_zero["median_ratio"] == 0.0 and sm_zero["passes"] is False, "variant_summary2: a window with a ratio of exactly 0 (no income, no floor) is not a positive window")
    check(passes_rule(0.60, 1e-9) is True and passes_rule(0.60 - 1e-9, 1.0) is False and passes_rule(0.9, 0.0) is False and passes_rule(0.9, -1e-9) is False and passes_rule(None, 1.0) is False and passes_rule(0.9, None) is False
          and passes_rule(1.0, 1e-9) is True, "passes_rule: a share of at least 0.60 AND a strictly positive worst-month mean; missing numbers never pass")
    sm_none = variant_summary2(res_b8, [("none", 1, 5)], "CARRYK")
    check(sm_none["usable"] == 0 and sm_none["usable_all"] == 0 and sm_none["rows"][0]["stats"] is None and sm_none["share_pos"] is None and sm_none["median_ratio"] is None and sm_none["share_known_rates"] is None and sm_none["n_known_rates"] == 0 and sm_none["n_pos"] == 0,
          "variant_summary2: a window with no data is not usable and leaves the shares empty")
    yd0 = S.to_day("2009-01-01")
    ydays = yd0 + np.arange(S.to_day("2011-12-31") - yd0 + 1)
    yr_ = ydays.astype("datetime64[D]").astype("datetime64[Y]").astype("int64") + 1970
    alt = np.where(np.arange(len(ydays)) % 2 == 0, 1.5e-4, -0.5e-4)
    res_y = {"day": ydays, "pnl": np.where(yr_ == 2009, -1e-4, alt), "expo": np.ones(len(ydays)), "flip": np.zeros(len(ydays)), "nmk": np.where(yr_ == 2009, 1.0, 6.0)}
    wl_y = [("2009-01-01..2009-12-31", S.to_day("2009-01-01"), S.to_day("2009-12-31")), ("2010-01-01..2010-12-31", S.to_day("2010-01-01"), S.to_day("2010-12-31")),
            ("2011-01-01..2011-12-31", S.to_day("2011-01-01"), S.to_day("2011-12-31")), ("2011-07-01..2011-12-31", S.to_day("2011-07-01"), S.to_day("2011-12-31"))]
    sm_y = variant_summary2(res_y, wl_y, "CARRYK")
    ymd = [dt.date(1970, 1, 1) + dt.timedelta(days=int(x_)) for x_ in ydays]
    wm_or = statistics.fmean([sum(pn_ for d_, pn_ in zip(ymd, res_y["pnl"]) if (d_.year, d_.month) == ym_) for ym_ in ((2010, 12), (2011, 6), (2011, 7))])
    ratios_y = [S.window_stats(res_y, a_, b_)["ratio"] for _l, a_, b_ in wl_y]
    check(sm_y["usable"] == 4 and close(sm_y["share_pos"], 0.75) and sm_y["n_pos"] == 3 and sm_y["usable"] == 4 and close(sm_y["share_known_rates"], 1.0) and sm_y["n_known_rates"] == 3 and close(sm_y["median_ratio"], statistics.median(ratios_y)) and ratios_y[0] < 0 < min(ratios_y[1:])
          and close(sm_y["thin_max"], 1.0) and sm_y["worst_n"] == 3 and close(sm_y["worst_mean"], wm_or),
          "variant_summary2: four dated windows: the share among all (0.75) and among those that start from 2010 (1.0), the median of the four ratios, the thinnest window, the mean of the three worst months present")
    res_pp = dict(res_y, pnl=np.where(np.arange(len(ydays)) % 2 == 0, 1.5e-4, -0.5e-4))
    sm_pp = variant_summary2(res_pp, wl_y, "CARRYK")
    check(sm_pp["share_pos"] == 1.0 and sm_pp["n_pos"] == 4 and sm_pp["worst_mean"] is not None and sm_pp["worst_mean"] > 0 and sm_pp["passes"] is True and variant_summary2(res_pp, wl_y, "SEAS")["passes"] is False,
          "variant_summary2: all windows positive and a positive worst-month mean pass the variant rule; a SEAS variant with fewer than 8 usable windows still does not")
    neg_months = (S.month_index(ydays) == S.mi(2010, 12)) | (S.month_index(ydays) == S.mi(2011, 6)) | (S.month_index(ydays) == S.mi(2011, 7))
    res_pn = dict(res_y, pnl=np.where(neg_months, -1e-4, np.where(np.arange(len(ydays)) % 2 == 0, 1.5e-4, -0.5e-4)))
    sm_pn = variant_summary2(res_pn, wl_y, "CARRYK")
    check(sm_pn["share_pos"] == 1.0 and sm_pn["worst_mean"] is not None and sm_pn["worst_mean"] < 0 and sm_pn["passes"] is False,
          "variant_summary2: every window positive but a negative worst-month mean does not pass the variant rule")
    flag_m2 = flag_m | (mo_m == S.mi(2011, 8))
    res_m2 = dict(res_m, pnl=np.where(flag_m2, 1e-4, 0.0), expo=np.where(flag_m2, 1.0, 0.0))
    sm_m2 = variant_summary2(res_m2, [("w", int(mdays[0]), int(mdays[-1]))], "CARRYK")
    check(sm_m2["worst_held"] == 2 and close(sm_m2["events"]["2011-08"], 31 * 1e-4) and sm_m2["first_held"] == "2010-12-01", "variant_summary2: an event month with a position prints its P&L; the first position is the first day with exposure")
    check(longest_flat({"day": np.array([0, 1, 2, 3, 4, 5]), "expo": np.array([1.0, 0, 0, 1.0, 0, 1.0])}) == 2 and longest_flat({"day": np.array([0, 1, 2, 10, 11]), "expo": np.array([1.0, 0, 0, 1.0, 0])}) == 9
          and longest_flat({"day": np.array([0, 1]), "expo": np.array([1.0, 0])}) is None and longest_flat({"day": np.array([0, 1]), "expo": np.array([0.0, 0])}) is None,
          "longest_flat: the longest stretch of calendar days without a position between two days with one (a hole in the calendar counts), None with fewer than two such days")
    check(first_held_day({"day": np.array([5, 6]), "expo": np.array([0.0, 1.0])}) == "1970-01-07" and first_held_day({"day": np.array([5, 6]), "expo": np.array([0.0, 0.0])}) is None, "first_held_day: the date of the first day with exposure, None without one")
    rws = [{"label": "2009-01-01..2010-01-01", "usable": True, "stats": {"ratio": 1.0}}, {"label": "2010-01-01..2011-01-01", "usable": True, "stats": {"ratio": -1.0}},
           {"label": "2010-06-01..2011-06-01", "usable": True, "stats": {"ratio": 2.0}}, {"label": "2011-01-01..2012-01-01", "usable": False, "stats": {"ratio": 5.0}},
           {"label": "2010-09-01..2011-09-01", "usable": True, "stats": {"ratio": 0.0}}]
    check(close(share_from(rws, "2010-01-01")[0], 1 / 3) and share_from(rws, "2010-01-01")[1] == 3 and close(share_from(rws, "2009-01-01")[0], 0.5) and share_from(rws, "2009-01-01")[1] == 4
          and share_from(rws, "2012-01-01") == (None, 0) and share_from([], "2010-01-01") == (None, 0),
          "share_from: the share of positive windows among the usable ones that start on or after the date (the start day itself counts, a ratio of exactly 0 is not positive, an unusable window does not count)")

    def sm(share, worst, judged=True, passes=None):
        d_ = dict(base, share_pos=share, worst_mean=worst, judged=judged)
        d_["passes"] = (share is not None and share >= 0.60 and worst is not None and worst > 0) if passes is None else passes
        return d_
    fv = family_verdict2([sm(0.8, 0.01), sm(0.7, 0.02), sm(0.9, 0.03)])
    check(fv["passes"] is True and fv["verdict"] == "да" and fv["n_pass"] == 3 and fv["n_judged"] == 3 and close(fv["median_share"], 0.8), "family_verdict2: three good variants pass, the word is 'да'")
    fv2 = family_verdict2([sm(0.8, 0.01), sm(0.9, -0.02), sm(0.2, -0.01)])
    check(fv2["passes"] is False and fv2["verdict"] == "нет" and fv2["n_pass"] == 1, "family_verdict2: the MEDIAN decides, a single good variant does not make the family pass")
    fv3 = family_verdict2([sm(0.62, 0.01), sm(0.62, 0.01), sm(0.1, 0.01)])
    check(fv3["passes"] is True and fv3["border"] is True and fv3["verdict"] == "граница", "family_verdict2: a share inside 0.55-0.65 that passes the rule is 'граница', not 'да'")
    fv4 = family_verdict2([sm(0.57, 0.01), sm(0.57, 0.01), sm(0.1, 0.01)])
    check(fv4["passes"] is False and fv4["border"] is True and fv4["verdict"] == "граница", "family_verdict2: a share just below the threshold with a positive worst-month median is also 'граница'")
    fv5 = family_verdict2([sm(0.57, -0.01), sm(0.57, -0.01), sm(0.1, -0.01)])
    check(fv5["border"] is False and fv5["verdict"] == "нет", "family_verdict2: inside the tie margin but with a negative worst-month median is plainly 'нет'")
    fv6 = family_verdict2([sm(0.651, 0.01), sm(0.651, 0.01), sm(0.1, 0.01)])
    check(fv6["verdict"] == "да" and fv6["border"] is False, "family_verdict2: 0.651 is above the margin: 'да'")
    fv7 = family_verdict2([sm(0.549, 0.01), sm(0.549, 0.01), sm(0.1, 0.01)])
    check(fv7["verdict"] == "нет" and fv7["border"] is False, "family_verdict2: 0.549 is below the margin: 'нет'")
    fv8 = family_verdict2([sm(0.55, 0.01), sm(0.55, 0.01), sm(0.1, 0.01)])
    fv9 = family_verdict2([sm(0.65, 0.01), sm(0.65, 0.01), sm(0.1, 0.01)])
    check(fv8["verdict"] == "граница" and fv9["verdict"] == "граница" and fv8["passes"] is False and fv9["passes"] is True, "family_verdict2: the edges 0.55 and 0.65 of the margin belong to it; 0.60 is the threshold itself")
    fv10 = family_verdict2([sm(0.60, 0.01), sm(0.60, 0.01), sm(0.1, 0.01)])
    check(fv10["passes"] is True and fv10["verdict"] == "граница", "family_verdict2: exactly 0.60 passes the rule (the word is 'граница')")
    fv11 = family_verdict2([sm(0.9, 0.0), sm(0.9, 0.0), sm(0.9, 0.0)])
    check(fv11["passes"] is False and fv11["verdict"] == "нет", "family_verdict2: a worst-month median of exactly zero does not pass (it must be positive)")
    nj = family_verdict2([sm(0.9, 0.02), sm(0.9, 0.02), sm(0.9, 0.02, judged=False, passes=False)])
    check(nj["n_judged"] == 2 and close(nj["median_share"], 0.9) and nj["passes"] is True, "family_verdict2: one variant not judged still lets two good ones carry the median (0, 0.9, 0.9)")
    nj2 = family_verdict2([sm(0.9, 0.02), sm(0.9, 0.02, judged=False, passes=False), sm(0.9, 0.02, judged=False, passes=False)])
    check(nj2["passes"] is False and close(nj2["median_share"], 0.0) and nj2["n_judged"] == 1, "family_verdict2: two variants not judged make the median share 0: the family does not pass")
    nj3 = family_verdict2([sm(0.9, 0.02), sm(0.9, 0.02), sm(0.9, 0.02, judged=False, passes=False)])
    check(nj3["median_worst"] == 0.02, "family_verdict2: a variant not judged enters the worst-month median as minus infinity (the median of two good ones and one such is the good value)")
    check(family_verdict2([])["median_share"] is None and family_verdict2([])["verdict"] == "нет", "family_verdict2: no variants, no verdict")
    nm_ = family_verdict2([sm(0.8, 0.01), sm(0.8, None)])
    check(nm_["passes"] is True and close(nm_["median_worst"], 0.01) and close(nm_["median_share"], 0.8), "family_verdict2: a judged variant with a share but no worst-month mean is left out of the worst-month median only")
    nw = family_verdict2([sm(0.9, 0.01), sm(0.7, -0.01), sm(0.9, 0.02, judged=False, passes=False)])
    check(close(nw["median_share"], 0.7) and close(nw["median_worst"], -0.01) and nw["passes"] is False and nw["verdict"] == "нет",
          "family_verdict2: a variant not judged weighs against the family in BOTH medians (share 0, worst-month mean minus infinity): the median worst month turns negative")
    nn = family_verdict2([sm(None, None), sm(None, None), sm(None, None)])
    check(nn["median_share"] is None and nn["median_worst"] is None and nn["passes"] is False and nn["verdict"] == "нет", "family_verdict2: judged variants with no usable window have no share and are left out, as in stage 1: no median, no pass")
    nn2 = family_verdict2([sm(None, None), sm(0.8, 0.01), sm(0.8, 0.01)])
    check(close(nn2["median_share"], 0.8) and nn2["passes"] is True and nn2["verdict"] == "да", "family_verdict2: a judged variant with no usable window is left out of the median, the two others decide")
    # ---- the analysis end to end
    wl = [("w%d" % i, 18000 + i * 40, 18000 + i * 40 + 500) for i in range(10)]
    uni_c = _fx_uni(900)
    bk_c = S._zero_books(uni_c, 2e-4, 1e-4, 1e-4)
    an = analyse2(uni_c, bk_c, rates, wl)
    check(set(an["cells"]) == {"all", "legs9"} and set(an["cells"]["all"]) == set(S.COST_MULTS) and set(an["cells"]["all"][1.0]) == set(VARIANTS2), "analyse2: both sets, every cost multiplier, every variant")
    check(set(an["family"]["all"][1.0]) == set(FAMILIES2) and an["family"]["all"][1.0]["CARRY"]["n"] == 3 and an["family"]["all"][1.0]["SEAS"]["n"] == 3, "analyse2: the families hold three variants each")
    check(an["n_markets"]["all"] == 8 and an["n_fx"]["all"] == 8 and an["n_markets"]["legs9"] == 2 and an["n_fx"]["legs9"] == 2, "analyse2: the market counts follow the sets (eight pairs, two of them legs of the grid: USDJPY and AUDCAD)")
    uni_o = _fx_uni(1900, d0=S.to_day("2022-01-01"))
    an_o = analyse2(uni_o, S._zero_books(uni_o, 2e-4, 1e-4, 1e-4), rates, [("w", S.to_day("2022-01-01"), S.to_day("2023-12-31"))])
    ours_o = an_o["cells"]["all"][1.0][("CARRYSIGN", 0)]["ours"]
    mid_o = an_o["cells"]["all"][1.0][("CARRYSIGN", 0)]["mid"]
    ao_, bo_ = S.to_day(S.OURS_WINDOW[0]), S.to_day(S.OURS_WINDOW[1])
    am_, bm_ = S.to_day(S.MID_WINDOW[0]), S.to_day(S.MID_WINDOW[1])
    check(ours_o is not None and mid_o is not None and close(ours_o["years"], (bo_ - ao_ + 1) / S.YEAR_D) and close(mid_o["years"], (bm_ - am_ + 1) / S.YEAR_D),
          "analyse2: 'ours' is our window 2022-06-01..2026-07-15 and 'mid' the era 2015-01-20..2022-05-01 (the lengths of the two windows in years)")
    r1 = an["cells"]["all"][1.0][("CARRYK", 3)]["sum"]["median_ratio"]
    r3 = an["cells"]["all"][3.0][("CARRYK", 3)]["sum"]["median_ratio"]
    check(r1 is not None and r3 is not None and r3 < r1, "analyse2: a higher cost multiplier lowers the ratio")
    an0 = analyse2(uni_c, S._zero_books(uni_c, 2e-4), rates, wl)
    check(an["family_noswap"]["all"]["CARRY"]["median_share"] == an0["family"]["all"][1.0]["CARRY"]["median_share"] and an["family_noswap"]["all"]["CARRY"]["median_worst"] == an0["family"]["all"][1.0]["CARRY"]["median_worst"],
          "analyse2: the swap-off arm is the same sleeve with both swap rates at zero and the same spread")
    dec = an["decomp"]["all"][("CARRYK", 3)]["ours"]
    anf = analyse2(uni_c, S._zero_books(uni_c), rates, wl)
    check(set(an["family_price"]) == {"all", "legs9"} and set(an["family_price"]["all"]) == set(FAMILIES2)
          and an["family_price"]["all"]["CARRY"]["median_share"] == anf["family"]["all"][1.0]["CARRY"]["median_share"] and an["family_price"]["all"]["CARRY"]["median_worst"] == anf["family"]["all"][1.0]["CARRY"]["median_worst"],
          "analyse2: the arm 'only the price' is the same sleeve with the spread and both swap rates at zero")
    check(dec is None or close(dec["price"] + dec["swap"] + dec["costs"], dec["total"], 1e-9), "analyse2: price + swap + costs equal the total income of the window")
    full_row = an["decomp"]["all"][("CARRYK", 3)]["all"]
    check(full_row is not None and close(full_row["price"] + full_row["swap"] + full_row["costs"], full_row["total"], 1e-9) and full_row["swap"] > 0 and full_row["costs"] < 0,
          "analyse2: over the whole sample the decomposition adds up, the swap of a carry sleeve is positive and the costs negative")
    check(close(full_row["swap_share"], full_row["swap"] / full_row["total"]) and 0.0 < full_row["swap_share"] < 1.0, "analyse2: the swap share is the swap over the total income")
    check(anf["decomp"]["all"][("CARRYK", 3)]["all"]["swap"] == 0.0 and anf["decomp"]["all"][("CARRYK", 3)]["all"]["costs"] == 0.0, "analyse2: with free books the swap and the costs of the decomposition are zero")
    check(an["n_fx_old"] == 8 and an_o["n_fx_old"] == 0 and len(an["fx_missing"]) == 20 and "EURUSD" not in an["fx_missing"] and "AUDNZD" in an["fx_missing"], "analyse2: eight pairs with a history before 2022 (none in the 2022 universe), 20 of the 28 pairs missing")
    check(fx_old_count(_fx_uni(500, d0=S.to_day("2021-12-31"))) == 8 and fx_old_count(_fx_uni(500, d0=S.to_day("2022-01-01"))) == 0 and fx_old_count({}) == 0, "fx_old_count: a series that starts on 2021-12-31 is old, on 2022-01-01 it is not")
    t3 = [an["tie"][(3, lab)] for _t, lab in TIE_ARMS]
    t2 = [an["tie"][(2, lab)] for _t, lab in TIE_ARMS]
    check(len(an["tie"]) == 8 and all(t == t3[0] for t in t3) and all(t == t2[0] for t in t2) and t3[0]["share"] == an["cells"]["all"][1.0][("CARRYK", 3)]["sum"]["share_pos"]
          and t2[0]["share"] == an["cells"]["all"][1.0][("CARRYK", 2)]["sum"]["share_pos"] and t3[0]["usable"] == an["cells"]["all"][1.0][("CARRYK", 3)]["sum"]["usable"],
          "analyse2: without tied rates the four tie rules give the very same CARRY-K numbers and the arm of the code equals the main cell")
    an_t = analyse2(uni_c, bk_c, tie2, wl)
    ta, td_ = an_t["tie"][(3, TIE_ARMS[0][1])], an_t["tie"][(3, TIE_ARMS[1][1])]
    check(ta != td_ and an_t["tie"][(3, TIE_ARMS[0][1])]["share"] == an_t["cells"]["all"][1.0][("CARRYK", 3)]["sum"]["share_pos"], "analyse2: with tied rates the opposite tie rules give different CARRY-K numbers, the arm of the code is still the main cell")
    check(set(an["tie_family"]) == {lab for _t, lab in TIE_ARMS} and an["tie_family"][TIE_ARMS[0][1]] == an["family"]["all"][1.0]["CARRY"] and all(an["tie_family"][lab]["n"] == 3 for _t, lab in TIE_ARMS),
          "analyse2: the CARRY family under the tie rule of the code is the main family; every tie rule has its own family verdict over CARRY-SIGN and the two K variants")
    check(set(an["family_alldays"]) == {"all", "legs9"} and set(an["family_alldays"]["all"]) == set(FAMILIES2) and all("sum_alldays" in an["cells"]["all"][1.0][v] for v in VARIANTS2)
          and "sum_alldays" not in an["cells"]["all"][2.0][("CARRYK", 3)], "analyse2: the family verdicts under the registered all-days count are kept at x1 only")
    # the integration of the weekday count: a seasonal market on weekdays only next to a bitcoin-like market that trades every day and never holds
    sd, sc = _seasonal_prices(16)
    wdm = np.array([(dt.date(1970, 1, 1) + dt.timedelta(days=int(x_))).weekday() < 5 for x_ in sd])
    uni_w = {"EURUSD": S.Series("EURUSD", sd[wdm], sc[wdm]), "BTCUSD": S.Series("BTCUSD", sd, np.full(len(sd), 100.0))}
    wl_w = [("w%d" % i, S.to_day("2021-01-01") + i * 120, S.to_day("2021-01-01") + i * 120 + 700) for i in range(10)]
    an_w = analyse2(uni_w, S._zero_books(uni_w, 0.0), rates, wl_w)
    cw = an_w["cells"]["all"][1.0][("SEAS", 3)]["sum"]
    ow, mw = an_w["cells"]["all"][1.0][("SEAS", 3)]["ours"], an_w["cells"]["all"][1.0][("SEAS", 3)]["mid"]
    check(ow["held"] > 0.99 and ow["held_all"] < 0.75 and mw["held"] > 0.99 and mw["held_all"] < 0.75, "analyse2: 'ours' and 'mid' are counted on weekdays too ('held' near 1, 'held_all' near 5/7 beside a bitcoin-like market)")
    check(an_w["family_noswap"]["all"]["SEAS"]["n_judged"] == 3 and an_w["family_price"]["all"]["SEAS"]["n_judged"] == 3 and an_w["family_alldays"]["all"]["SEAS"]["n_judged"] == 0,
          "analyse2: the two arms without the swap are counted on weekdays like the main numbers")
    check(an_w["n_fx"]["all"] == 1 and an_w["n_markets"]["all"] == 2 and an_w["n_fx_old"] == 1 and an_w["n_markets"]["legs9"] == 0, "analyse2: one currency pair and one bitcoin-like market: the counts separate them")
    check(an_w["seas_rule"] == seas_rule_effect(uni_w) and any(v_[0] > 0 for v_ in an_w["seas_rule"].values()) and seas_rule_effect({}) != an_w["seas_rule"],
          "analyse2: the effect of the SEAS activity rule is counted over the whole universe of the analysis")
    check(cw["usable"] == 10 and cw["usable_all"] == 0 and cw["judged"] is True and an_w["family"]["all"][1.0]["SEAS"]["n_judged"] == 3 and an_w["family_alldays"]["all"]["SEAS"]["n_judged"] == 0,
          "analyse2: a weekday seasonal market beside a bitcoin-like market that never holds: all 10 windows are usable by weekdays (judged), none by the registered all-days count (not judged)")
    check(an_w["family_alldays"]["all"]["SEAS"]["median_share"] == 0.0 and an_w["family"]["all"][1.0]["SEAS"]["median_share"] is not None and an_w["family"]["all"][1.0]["SEAS"]["median_share"] > 0.0,
          "analyse2: under the registered count the SEAS family has share 0 (nothing judged), under the weekday count it has a real share")
    # the decomposition means what it says
    uni_d = _fx_uni(600)
    exp_sw = 0.0
    exp_c = 0.0
    for q in uni_d:
        s_ = uni_d[q]
        w_ = S.weights(s_.close, sig_carry_sign(carry_diff(q, s_, rates)), S.NOMINAL)
        wp_ = w_[:-1]
        exp_sw += float(np.sum(np.abs(wp_) * np.diff(s_.day).astype("float64") * np.where(wp_ > 0, 1e-4, np.where(wp_ < 0, -2e-4, 0.0))))
        exp_c -= 2e-4 * (float(np.sum(np.abs(np.diff(w_)))) + abs(float(w_[0])))
    d_sw = decompose(uni_d, S._zero_books(uni_d, 0.0, 1e-4, -2e-4), rates, ("CARRYSIGN", 0), {"all": None})["all"]
    d_hs = decompose(uni_d, S._zero_books(uni_d, 2e-4), rates, ("CARRYSIGN", 0), {"all": None})["all"]
    d_big = decompose(uni_d, S._zero_books(uni_d, 5e-2), rates, ("CARRYSIGN", 0), {"all": None})["all"]
    check(d_big["total"] < 0.0 and d_big["swap_share"] is None and d_big["swap"] == 0.0, "decompose: a variant whose total income is negative has no swap share (not a negative or infinite one)")
    check(close(d_sw["swap"], exp_sw, 1e-9) and exp_sw != 0.0 and d_sw["costs"] == 0.0 and close(d_sw["price"] + d_sw["swap"], d_sw["total"], 1e-9),
          "decompose: with a swap and no spread the 'swap' piece is exactly the accrual of the held sides and the costs piece is zero")
    check(close(d_hs["costs"], exp_c, 1e-9) and exp_c < 0.0 and d_hs["swap"] == 0.0 and close(d_hs["price"] + d_hs["costs"], d_hs["total"], 1e-9),
          "decompose: with a spread and no swap the 'costs' piece is minus the half-spread paid on every change of the weight and the swap piece is zero")
    check(decompose({}, {}, rates, ("CARRYSIGN", 0), {"all": None, "ours": (18000, 18100)}) == {"all": None, "ours": None}, "decompose: an empty sleeve has no rows")
    check(d_sw["a"] == 18000 and d_sw["b"] == 18599, "decompose: the whole-sample span runs from the first to the last day of the sleeve")
    check(fx_old_count(dict(_fx_uni(500, d0=S.to_day("2021-12-31")), BTCUSD=S.Series("BTCUSD", S.to_day("2015-01-01") + np.arange(500), np.ones(500)))) == 8, "fx_old_count: a non-currency market does not count")
    d_two = decompose(uni_d, S._zero_books(uni_d, 0.0, 1e-4, 1e-4), rates, ("CARRYSIGN", 0), {"first": (18000, 18300), "second": (18301, 18599)})
    d_whole = decompose(uni_d, S._zero_books(uni_d, 0.0, 1e-4, 1e-4), rates, ("CARRYSIGN", 0), {"w": (18000, 18599)})["w"]
    check(close(d_two["first"]["swap"] + d_two["second"]["swap"], d_whole["swap"], 1e-9) and d_two["first"]["a"] == 18000 and d_two["second"]["b"] == 18599, "decompose: the swap of two consecutive spans adds up to the swap of the whole")
    sc = stage1_control(uni_c, bk_c, wl)
    ref_res = {v_: S.sleeve(uni_c, bk_c, v_[0], v_[1], 1.0) for v_ in S.VARIANTS}
    ref_fam = {f_: S.family_verdict([S.variant_summary(ref_res[v_], wl) for v_ in S.VARIANTS if v_[0] == f_]) for f_ in S.FAMILIES}
    check(all(sc["family"][f_] == ref_fam[f_] for f_ in S.FAMILIES) and all(ref_fam[f_]["median_share"] is not None for f_ in S.FAMILIES) and set(sc["usable"]) == set(S.VARIANTS)
          and all(sc["usable"][v_] == (variant_summary2(ref_res[v_], wl, v_[0])["usable"], variant_summary2(ref_res[v_], wl, v_[0])["usable_all"]) for v_ in S.VARIANTS)
          and sc["registered"] == STAGE1_SHARES and sc["match"] is False and set(an["stage1"]) == {"family", "usable", "registered", "match"},
          "stage1_control: the family medians are those of stage 1's own functions, the usable windows come in two counts, the registered numbers are the 0.02, 0.09, 0.12 of the prediction; synthetic data does not match them")
    comp = {f_: float("%.2f" % ref_fam[f_]["median_share"]) for f_ in S.FAMILIES}
    off_one = dict(comp, CSM=comp["CSM"] + 0.01)
    check(stage1_control(uni_c, bk_c, wl, comp)["match"] is True and stage1_control(uni_c, bk_c, wl, off_one)["match"] is False and stage1_control(uni_c, bk_c, wl, comp)["registered"] == comp,
          "stage1_control: the medians match when they agree to the two printed digits and not when one family is off by 0.01")
    check(STAGE1_SHARES == {"TSMOM": 0.02, "DONCHIAN": 0.09, "CSM": 0.12} and analyse2(uni_c, bk_c, rates, wl, comp)["stage1"]["match"] is True, "registered: the three old medians of the prediction; analyse2 passes the registered numbers to the control")
    sc_w = stage1_control(uni_w, S._zero_books(uni_w, 0.0), wl_w)
    check(sc_w["usable"][("TSMOM", 20)] == (10, 0) and sc_w["usable"][("TSMOM", 250)] == (10, 0),
          "stage1_control: for an old family beside a bitcoin-like market that never holds, the usable windows differ by the two counts (10 on weekdays, 0 on all days) and are reported in this order")
    e_feb2 = S.to_day("2010-09-30")
    sd2, sc2 = _seasonal_prices(12)
    un_b = {"B": S.Series("B", e_feb2 - 249 + np.arange(4300), np.interp(np.arange(4300), np.arange(len(sc2)), sc2))}
    un_c = {"B": S.Series("B", e_feb2 - 248 + np.arange(4300), np.interp(np.arange(4300), np.arange(len(sc2)), sc2))}
    ru_b, ru_c = seas_rule_effect(un_b), seas_rule_effect(un_c)
    check(set(ru_b) == set(SEAS_Y) and all(ru_b[y][0] <= ru_b[y][1] for y in SEAS_Y) and ru_b[3][0] < ru_b[3][1] and all(ru_c[y][0] == ru_c[y][1] for y in SEAS_Y) and seas_rule_effect({}) == {y: (0, 0) for y in SEAS_Y},
          "seas_rule_effect: when a month end falls on index 249 the milder rule has more non-zero signals, when it does not the two rules agree; no market, no signals")
    with tempfile.TemporaryDirectory() as td_b:
        d_one, d_two = os.path.join(td_b, "one"), os.path.join(td_b, "two")
        os.makedirs(d_one)
        os.makedirs(d_two)
        names_ok = ["XAUUSD_H1_2020-01-01_2020-12-31_abcdef12_rates.parquet", "BRENT_D1.parquet"]
        for nm_f, sz_f in ((names_ok[0], 10), (names_ok[1], 20), ("other.txt", 5)):
            with io.open(os.path.join(d_one if nm_f != names_ok[1] else d_two, nm_f), "wb") as fh:
                fh.write(b"x" * sz_f)
        dg0 = bar_listing_digest((d_one, d_two))
        with io.open(os.path.join(d_one, "decoy.csv"), "wb") as fh:
            fh.write(b"zz")
        dg_decoy = bar_listing_digest((d_one, d_two))
        with io.open(os.path.join(d_two, names_ok[1]), "wb") as fh:
            fh.write(b"x" * 21)
        dg_size = bar_listing_digest((d_one, d_two))
        with io.open(os.path.join(d_two, "NEW_D1.parquet"), "wb") as fh:
            fh.write(b"x")
        dg_new = bar_listing_digest((d_one, d_two))
        check(len(dg0) == 12 and dg0 == dg_decoy and dg_size != dg0 and dg_new != dg_size and bar_listing_digest((os.path.join(td_b, "none"),)) == "нет файлов" and bar_listing_digest((d_one, d_two)) == dg_new,
              "bar_listing_digest: the listing of rate files and daily parquet files by folder, name and size; other files do not count; a changed size or a new file changes it; no files, no digest")
        d_three = os.path.join(td_b, "three")
        os.makedirs(d_three)
        with io.open(os.path.join(d_three, names_ok[0]), "wb") as fh:
            fh.write(b"x" * 10)
        check(bar_listing_digest((d_one,)) != bar_listing_digest((d_three,)), "bar_listing_digest: the same file in another folder gives another digest (the folder name is part of the listing)")
        check(input_digests(bar_roots=(d_one, d_two))["bar_files"] == bar_listing_digest((d_one, d_two)) and input_digests(bar_roots=(d_one,))["bar_files"] != input_digests(bar_roots=(d_two,))["bar_files"],
              "input_digests: the listing digest of the bar files is the digest of the folders given")
    check(input_digests({}) == {} and bar_listing_digest(()) == "нет файлов" and set(input_digests()) == {"spreads", "census", "rates", "windows", "bar_files"} and set(input_digests({"a": __file__})) == {"a"}, "input_digests: by default the four inputs and the listing of the bar files, with explicit paths only those")
    g_ = _grid(["a", "bb"], [["x", "1"], ["yyy", "22"]])
    raised_g = False
    try:
        _grid(["a", "b"], [["x"]])
    except ValueError:
        raised_g = True
    check(g_ == ["   a    bb", "   x     1", "   yyy  22"] and raised_g, "_grid: the first column to the left, the others to the right, two spaces between, a ragged row is refused")
    # ---- the prediction items
    ok_cell = lambda sh, judged=True, usable=10, usable_all=None, sh_all=None: {"sum": {"share_pos": sh, "judged": judged, "usable": usable, "usable_all": usable if usable_all is None else usable_all},
                                                                                "sum_alldays": {"share_pos": sh if sh_all is None else sh_all, "judged": judged, "usable": usable if usable_all is None else usable_all}}          # noqa: E731
    dc = lambda sw, tot: {"ours": {"swap": sw, "total": tot}}                                                                                                                               # noqa: E731
    an_j = {"stage1": {"match": True}, "family_price": {"all": {"CARRY": {"median_share": 0.3}}}, "family": {"all": {1.0: {"CARRY": {"passes": True, "verdict": "да", "median_share": 0.7, "median_worst": -0.01}, "SEAS": {"passes": False, "verdict": "нет", "median_share": 0.1, "median_worst": None}}}},
            "family_noswap": {"all": {"CARRY": {"median_share": 0.4}}},
            "cells": {"all": {1.0: {("CARRYSIGN", 0): ok_cell(0.65), ("SEAS", 3): ok_cell(0.3, True, 12), ("SEAS", 5): ok_cell(0.2, True, 9), ("SEAS", 8): ok_cell(0.9, False, 3)}}},
            "decomp": {"all": {("CARRYSIGN", 0): dc(0.9, 1.0), ("CARRYK", 3): dc(0.7, 1.0), ("CARRYK", 2): {"ours": None}}}}
    jj = judge2(an_j)
    check(jj["a"][0] is True and jj["b"][0] is True and jj["c"][0] is True and jj["g1"][0] is True and jj["g2"][0] is True, "judge2: items (a), (b), (c), (g) read from the numbers")
    check(jj["g1"][0] is True and jj["g1"][1] == (0.3, 0.7) and jj["g1s"][0] is True and jj["g1s"][1] == (0.4, 0.7), "judge2: item (g1) is read LITERALLY (the price alone: 0.3 against 0.7 with the swap), (g1s) with the spread kept (0.4)")
    an_g = dict(an_j, family_price={"all": {"CARRY": {"median_share": 0.8}}})
    check(judge2(an_g)["g1"][0] is False and judge2(an_g)["g1s"][0] is True, "judge2: the two readings of 'without the swap' can disagree and are judged apart")
    check(jj["d"][0] is False and jj["e"][0] is True and jj["e"][1] == ([12, 9, 3], [12, 9, 3]) and jj["f"][0] is True and close(jj["f"][1][0], 0.25) and close(jj["f"][1][1], 0.25), "judge2: items (d), (e), (f): SEAS fails, one variant has fewer than 8 usable windows, the median of the judged shares is 0.25")
    check(jj["z"] == (True, ["CARRY"]) and close(jj["g2"][1], 0.8) and [r[0] for r in jj["g2_rows"]] == ["CARRY-SIGN", "CARRY-K3"], "judge2: item (z) names the family that passes; the median swap share skips a missing row")
    an_j2 = {"stage1": {"match": True}, "family_price": {"all": {"CARRY": {"median_share": 0.6}}}, "family": {"all": {1.0: {"CARRY": {"passes": False, "verdict": "нет", "median_share": 0.3, "median_worst": 0.01}, "SEAS": {"passes": False, "verdict": "нет", "median_share": 0.0, "median_worst": None}}}},
             "family_noswap": {"all": {"CARRY": {"median_share": 0.5}}},
             "cells": {"all": {1.0: {("CARRYSIGN", 0): ok_cell(0.3), ("SEAS", 3): ok_cell(None, False, 1), ("SEAS", 5): ok_cell(None, False, 0), ("SEAS", 8): ok_cell(None, False, 0)}}},
             "decomp": {"all": {("CARRYSIGN", 0): {"ours": None}, ("CARRYK", 3): dc(0.3, 1.0), ("CARRYK", 2): dc(0.4, 1.0)}}}
    an_e = {"stage1": {"match": True}, "family_price": {"all": {"CARRY": {"median_share": 0.5}}}, "family": {"all": {1.0: {"CARRY": {"passes": False, "verdict": "нет", "median_share": 0.5, "median_worst": 0.0}, "SEAS": {"passes": False, "verdict": "нет", "median_share": 0.0, "median_worst": None}}}},
            "family_noswap": {"all": {"CARRY": {"median_share": 0.5}}},
            "cells": {"all": {1.0: {("CARRYSIGN", 0): ok_cell(0.60), ("SEAS", 3): ok_cell(0.5, True, 10), ("SEAS", 5): ok_cell(0.5, True, 10), ("SEAS", 8): ok_cell(0.5, True, 10)}}},
            "decomp": {"all": {("CARRYSIGN", 0): dc(0.6, 1.0), ("CARRYK", 3): dc(0.6, 1.0), ("CARRYK", 2): dc(0.6, 1.0)}}}
    je = judge2(an_e)
    check(je["b"][0] is True and je["c"][0] is False and je["g1"][0] is False and je["g1s"][0] is False and je["g2"][0] is False and je["f"][0] is False and je["e"][0] is False,
          "judge2: the edges: a share of exactly 0.60 hits (b), a worst-month median of exactly 0 is not negative (c), equal shares are not 'lower' (g), a swap share of exactly 0.6, a SEAS median of exactly 0.5 and exactly 10 usable windows do not hit")
    j2 = judge2(an_j2)
    check(j2["a"][0] is False and j2["b"][0] is False and j2["c"][0] is False and j2["g1"][0] is False and j2["g2"][0] is False and j2["f"][0] is False and j2["f"][1] == (None, None) and j2["z"] == (False, []) and j2["e"][0] is True,
          "judge2: the opposite case: no item but (e) hits, no judged SEAS variant gives no median, a missing 'ours' row is skipped")
    an_b = dict(an_e, family={"all": {1.0: {"CARRY": {"passes": True, "verdict": "граница", "median_share": 0.62, "median_worst": 0.01}, "SEAS": {"passes": False, "verdict": "нет", "median_share": 0.1, "median_worst": None}}}})
    jb = judge2(an_b)
    check(jb["a"][0] is False and jb["z"] == (False, []) and jb["d"][0] is False, "judge2: the word 'граница' is not a hit of (a) or (z) even when the rule passes")
    an_n = dict(an_e, decomp={"all": {("CARRYSIGN", 0): dc(0.9, -1.0), ("CARRYK", 3): dc(0.9, 0.0), ("CARRYK", 2): dc(0.9, -0.5)}})
    jn = judge2(an_n)
    check(jn["g2"][0] is False and jn["g2"][1] is None and len(jn["g2_rows"]) == 3, "judge2: variants whose total income is not positive have no swap share: no median, (g2) does not hit, the rows are still printed")
    an_m = dict(an_e, decomp={"all": {("CARRYSIGN", 0): dc(0.9, 1.0), ("CARRYK", 3): dc(0.1, 1.0), ("CARRYK", 2): dc(5.0, -1.0)}})
    jm = judge2(an_m)
    check(close(jm["g2"][1], 0.5) and jm["g2"][0] is False and len(jm["g2_rows"]) == 3, "judge2: the median swap share is taken over the variants with a positive total only (0.9 and 0.1 give 0.5)")
    an_8 = dict(an_e, cells={"all": {1.0: {("CARRYSIGN", 0): ok_cell(0.60), ("SEAS", 3): ok_cell(0.5, True, 8), ("SEAS", 5): ok_cell(0.5, True, 8), ("SEAS", 8): ok_cell(0.5, True, 8)}}})
    check(judge2(an_8)["e"][0] is False, "judge2: exactly 8 usable windows is not fewer than 8")
    an_b2 = dict(an_e, family={"all": {1.0: {"CARRY": {"passes": False, "verdict": "нет", "median_share": 0.3, "median_worst": 0.01}, "SEAS": {"passes": True, "verdict": "граница", "median_share": 0.6, "median_worst": 0.01}}}})
    check(judge2(an_b2)["d"][0] is False and judge2(an_b2)["z"] == (False, []), "judge2: the word 'граница' of SEAS is not a hit of (d) either")
    an_f = dict(an_e, cells={"all": {1.0: {("CARRYSIGN", 0): ok_cell(0.60), ("SEAS", 3): ok_cell(0.3, True, 10, 10, 0.6), ("SEAS", 5): ok_cell(0.3, True, 10, 10, 0.6), ("SEAS", 8): ok_cell(0.3, True, 10, 10, 0.6)}}})
    jf = judge2(an_f)
    check(jf["f"][0] is False and close(jf["f"][1][0], 0.6) and close(jf["f"][1][1], 0.3), "judge2: item (f) is read by the registered all-days count (0.6, not below 0.5) with the weekday median (0.3) beside it")
    an_u = dict(an_e, cells={"all": {1.0: {("CARRYSIGN", 0): ok_cell(0.60), ("SEAS", 3): ok_cell(0.5, True, 10, 7), ("SEAS", 5): ok_cell(0.5, True, 10), ("SEAS", 8): ok_cell(0.5, True, 10)}}})
    ju = judge2(an_u)
    check(ju["e"][0] is True and ju["e"][1] == ([7, 10, 10], [10, 10, 10]), "judge2: item (e) is read by the registered all-days count (7 < 8 hits), the weekday count stands beside it")
    an_nm = dict(an_e, stage1={"match": False})
    check(judge2(an_e, (True, "h"))["i"][0] is True and judge2(an_e, (None, ""))["i"][0] is True and judge2(an_e, (False, "h"))["i"][0] is False and judge2(an_e)["i"][0] is True
          and judge2(an_nm, (True, "h"))["i"][0] is False and judge2(an_nm, (None, ""))["i"][0] is False and judge2(an_nm, (False, "h"))["i"][0] is False,
          "judge2: item (i) needs matching recomputed medians AND a stage-1 file that is not known to be changed (no git is no proof against, the default is 'no proof')")
    # ---- the proof that the old module is untouched
    check(old_module_proof(lambda: ("abc123", "abc123")) == (True, "abc123") and old_module_proof(lambda: ("abc123", "def456")) == (False, "abc123") and old_module_proof(lambda: ("", ""))[0] is None and old_module_proof(lambda: ("abc", ""))[0] is None,
          "old_module_proof: equal hashes are a proof, different ones a refusal, an empty answer (no git, the file not in HEAD) no proof at all (None)")
    real = old_module_proof()
    check(real[0] in (True, False, None) and isinstance(real[1], str), "old_module_proof: the default asks git and answers (True/False/None, hash)")
    import types
    git_calls = []

    def fake_git(answer_mine, answer_head):
        def run_(args, **kw):
            git_calls.append(list(args))
            return types.SimpleNamespace(stdout=(answer_mine if args[1] == "hash-object" else answer_head) + chr(10))
        return run_

    def boom(*a, **k):
        raise FileNotFoundError("git")
    real_run = subprocess.run
    try:
        subprocess.run = fake_git("abc123", "abc123")
        same_ = old_module_proof()
        subprocess.run = fake_git("abc123", "def456")
        diff_ = old_module_proof()
        subprocess.run = boom
        nogit_ = old_module_proof()
    finally:
        subprocess.run = real_run
    check(same_ == (True, "abc123") and diff_ == (False, "abc123") and nogit_ == (None, "") and git_calls[0][:2] == ["git", "hash-object"] and git_calls[0][2] == OLD_MODULE
          and git_calls[1] == ["git", "rev-parse", "HEAD:scripts/t577_sieve.py"], "old_module_proof: the default asks git for the hash of the file and of the copy in HEAD (forward slashes), no git is no proof")
    # ---- the report
    inp = lambda: {"spreads": "0123456789ab", "rates": "ba9876543210"}                    # noqa: E731
    with tempfile.TemporaryDirectory() as td:
        text, written = run(write=False, universe=uni_c, books=bk_c, rates=rates, windows=wl, hash_fn=lambda: ("aaa111", "aaa111"), inputs_fn=inp)
        lines = text.split(chr(10))
        check(not written and "ПРОИСХОЖДЕНИЕ:" in lines[1] and "1. ВСЕ РЫНКИ" in text and "6. ПРЕДСКАЗАНИЕ predict_1009x" in text and "ГРАНИЦА КОРПУСА" in text and "ДОЛГ T-577" in text, "run/render: provenance line, tables 1 and 6, the limit and the debt are in the text")
        check("совпадает с закоммиченным" in text and "aaa111" in text and "ОТЛИЧАЕТСЯ" not in text, "render: the proof of the untouched stage-1 file is in the header")
        check("Входы (sha256, 12 знаков): rates ba9876543210, spreads 0123456789ab." in text, "render: the input digests are in the header, sorted by name")
        text_bad, _w = run(write=False, universe=uni_c, books=bk_c, rates=rates, windows=wl, hash_fn=lambda: ("aaa111", "bbb222"), inputs_fn=inp)
        check("ОТЛИЧАЕТСЯ ОТ ЗАКОММИЧЕННОГО" in text_bad and "контроль регрессии НЕ пройден" in text_bad and "(и) контроль регрессии: три прежних семейства дают прежние числа (доли окон 0.02, 0.09, 0.12 при x1) и файл этапа 1 не тронут, ждал 99%: ПРОМАХ (числа НЕ совпали; файл этапа 1: ИЗМЕНЁН)" in text_bad, "render: a changed stage-1 file is shouted in the header and missed in item (i)")
        text_nog, _w = run(write=False, universe=uni_c, books=bk_c, rates=rates, windows=wl, hash_fn=lambda: ("", ""), inputs_fn=inp)
        check("хэш не проверен" in text_nog and "файл этапа 1: хэш не проверен" in text_nog and "ОТЛИЧАЕТСЯ" not in text_nog and "совпадает" not in text_nog and "Код этапа 1: хэш не проверен" in text_nog and "Код этапа 1 не тронут" not in text_nog,
              "render: without git the header and item (i) say that the hash was not checked")
        check(all(LABEL[v] in text for v in VARIANTS2) and "2б. ВСЕ РЫНКИ" in text and "2г. ВСЕ РЫНКИ" in text and "2в. ПЕРЕНОС ПО РАНГУ" in text and "5. РАЗЛОЖЕНИЕ ДОХОДА" in text and "3. ОКНА СОБЫТИЙ" in text and "4. НАШЕ ОКНО" in text,
              "render: every variant and tables 2b, 2d, 2c, 3, 4 and 5 are in the report")
        check(all(lab in text for _t, lab in TIE_ARMS) and "то же по всем дням" in text and "первая позиция" in text and "худших месяцев в данных / с позицией" in text and "простой, сут" in text, "render: the tie rules and the new columns are printed")
        check("ПЯТЬ (тренд, пробой, импульс, перенос, сезонность)" in text and "одно 'да' среди пяти" in text, "render: the multiplicity of five families is named")
        check("торговать не могло" not in text and "пригодность окна от неё не зависит" not in text and "дни окна до неё считаются днями без позиции" in text and "обычные выходные дают 2, праздники 3-4" in text and "дают 3;" not in text
              and "как записано" not in text and "в записи до счёта правила не было" in text and "вес нулевой на первых 250 закрытиях" in text and "перенос ставки в окнах до 2022 года торгует только" in text
              and "у серебра с 2002-09 больше" in text and "Правило активности SEAS" in text and "2в2. ПЕРЕНОС ПО РАНГУ: СЕМЕЙСТВО CARRY" in text, "render: the legend says that usability does not depend on the first position, defines the idle days, calls the tie rule a choice of the code, names the SEAS activity rule")
        check("БУДНИХ дней" in text and "ИСПРАВЛЕНО 09.10" in text and "ТОЛЬКО спред" in text and "%%" not in text and "ВАРИАНТЫ НА 10 СТАРЫХ ОКНАХ T-531" in text, "render: the weekday correction and the spread-only multiplier are named, no unformatted percent pair is left")
        J_r = judge2(analyse2(uni_c, bk_c, rates, wl), (True, "aaa111"))
        item_line = {k_: [ln for ln in lines if ln.strip().startswith("(%s)" % k_)][0] for k_ in "абвгдежзи"}
        hit = lambda ln: ln.count("СБЫЛОСЬ")                                                              # noqa: E731
        check(hit(item_line["а"]) == int(J_r["a"][0]) and hit(item_line["б"]) == int(J_r["b"][0]) and hit(item_line["в"]) == int(J_r["c"][0])
              and hit(item_line["г"]) == int(J_r["g1"][0]) + int(J_r["g1s"][0]) + int(J_r["g2"][0]) and hit(item_line["д"]) == int(J_r["d"][0]) and hit(item_line["е"]) == int(J_r["e"][0])
              and hit(item_line["ж"]) == int(J_r["f"][0]) and hit(item_line["з"]) == int(J_r["z"][0]) and hit(item_line["и"]) == int(J_r["i"][0]),
              "render: every item of the prediction says СБЫЛОСЬ exactly where judge2 says it hit")
        check("профиль нет" in lines[1] and "рынков 8" in lines[1] and "валютных пар 8" in lines[1], "render: the provenance line names the profile and the counts")
        fam_lines = [ln for ln in text.split("2. ВСЕ РЫНКИ")[1].split("2б.")[0].split(chr(10)) if ln.strip().startswith("x1")]
        check(len(fam_lines) == 2 and all(any(w in ln for w in ("ДА", "ГРАНИЦА", "нет")) for ln in fam_lines), "render: the x1 family lines carry the word")
        check(not any(ch in text for ch in "".join(chr(code) for code in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))), "render: no non-ASCII math glyph (minus, times, approx, le, ge, plus-minus) in the report")
        an_ok = analyse2(uni_c, bk_c, rates, wl, comp)
        i_line = lambda t_: [ln for ln in t_.split(chr(10)) if ln.strip().startswith("(и)")][0]               # noqa: E731
        i_ok = i_line(render(an_ok, wl, "now", (True, "aaa111"), inp()))
        i_nog = i_line(render(an_ok, wl, "now", (None, ""), inp()))
        i_bad = i_line(render(an_ok, wl, "now", (False, "bbb222"), inp()))
        check("СБЫЛОСЬ" in i_ok and "числа совпали; файл этапа 1: не тронут" in i_ok and "СБЫЛОСЬ" in i_nog and "числа совпали; файл этапа 1: хэш не проверен" in i_nog
              and "ПРОМАХ" in i_bad and "числа совпали; файл этапа 1: ИЗМЕНЁН" in i_bad, "render: item (i) hits with matching numbers and an untouched or unchecked file, misses with a changed file")
        import copy
        an_s = copy.deepcopy(an)
        fmt2 = lambda x: "%.2f" % x                                                              # noqa: E731
        pc4 = lambda x: "%+.4f%%" % (100.0 * x)                                                  # noqa: E731
        verd = ["нет", "граница", "да"]
        word_ = lambda x: x.upper() if x != "нет" else x                                         # noqa: E731
        for i_, v_ in enumerate(VARIANTS2):
            c_ = an_s["cells"]["all"][1.0][v_]["sum"]
            for k3_, r_ in enumerate(c_["rows"]):
                r_["usable"] = True
                r_["stats"] = {"flips_yr": 10.0 + i_ + 3.0 * k3_}
            c_.update(usable=11 + i_, usable_all=3 + i_, n_windows=22, thin_max=0.11 + 0.01 * i_, judged=(i_ != 5), n_pos=2 + i_, share_pos=(None if i_ == 5 else 0.21 + 0.01 * i_), share_known_rates=(None if i_ == 4 else 0.71 + 0.01 * i_), n_known_rates=9 + i_, median_ratio=1.31 + 0.01 * i_,
                      worst_mean=0.0041 + 0.0001 * i_, worst_n=12, worst_held=7 + i_, flat_days=40 + i_, first_held="2012-03-0%d" % (i_ + 1), passes=(i_ % 2 == 0))
            c_["events"] = {"%d-%02d" % ym: (None if m_ == 3 else 0.0010 * (i_ + 1) + 0.0001 * m_) for m_, ym in enumerate(S.EVENT_MONTHS)}
            an_s["cells"]["all"][1.0][v_]["ours"] = {"income_yr": 0.012 + 0.001 * i_, "floor": 0.05 + 0.01 * i_, "ratio": 0.8 + 0.1 * i_, "held": 0.9 + 0.01 * i_, "flips_yr": 30.0 + i_}
            an_s["decomp"]["all"][v_] = {"ours": {"price": 0.010 * (i_ + 1), "swap": 0.020 * (i_ + 1), "costs": -0.003 * (i_ + 1), "total": 0.027 * (i_ + 1), "swap_share": 0.60 + 0.01 * i_, "a": 19000, "b": 19100},
                                         "all": {"price": 0.110 * (i_ + 1), "swap": 0.120 * (i_ + 1), "costs": -0.013 * (i_ + 1), "total": 0.217 * (i_ + 1), "swap_share": None, "a": 14610, "b": 20000}}
        k_ = 0
        for mult_ in S.COST_MULTS:
            for f_ in FAMILIES2:
                an_s["family"]["all"][mult_][f_] = {"median_share": 0.31 + 0.01 * k_, "median_worst": 0.0051 + 0.0001 * k_, "n_pass": k_ % 4, "n": 3, "n_judged": 1 + k_ % 3, "verdict": verd[k_ % 3], "passes": False, "border": False}
                k_ += 1
        for key_, base_s, base_w in (("family_noswap", 0.41, 0.0061), ("family_alldays", 0.51, 0.0081), ("family_price", 0.91, 0.0091)):
            for fi_, f_ in enumerate(FAMILIES2):
                an_s[key_]["all"][f_] = {"median_share": base_s + 0.01 * fi_, "median_worst": base_w + 0.0001 * fi_, "n_pass": 2 + fi_, "n": 3, "n_judged": 3 - fi_, "verdict": verd[(fi_ + 1) % 3], "passes": False, "border": False}
        tie_keys = [(k2_, lab_) for k2_ in CARRY_K for _t, lab_ in TIE_ARMS]
        for idx_, key2_ in enumerate(tie_keys):
            an_s["tie"][key2_] = {"usable": 5 + idx_, "share": 0.61 + 0.01 * idx_, "worst": 0.0071 + 0.0001 * idx_}
        an_s["stage1"] = {"family": {f_: {"median_share": 0.05 * (fi_ + 1)} for fi_, f_ in enumerate(S.FAMILIES)}, "registered": {f_: 0.11 * (fi_ + 1) for fi_, f_ in enumerate(S.FAMILIES)},
                          "usable": {v_: (5 + vi_, 15 + vi_) for vi_, v_ in enumerate(S.VARIANTS)}, "match": False}
        for i_, v_ in enumerate(VARIANTS2):
            an_s["cells"]["all"][1.0][v_]["sum_alldays"] = {"share_pos": 0.31 + 0.01 * i_, "judged": (i_ != 5), "usable": 5 + i_}
        an_s["n_fx"] = dict(an_s["n_fx"], all=26)
        an_s["n_fx_old"] = 10
        an_s["fx_missing"] = ["EURAUD", "EURJPY"]
        an_s["seas_rule"] = {3: (100, 120), 5: (90, 95), 8: (50, 50)}
        for idx_, (_t, lab_) in enumerate(TIE_ARMS):
            an_s["tie_family"][lab_] = {"median_share": 0.71 + 0.02 * idx_, "median_worst": 0.0151 + 0.0001 * idx_, "verdict": verd[idx_ % 3], "n": 3, "n_pass": 0, "n_judged": 3}
        ts = render(an_s, wl, "01.01.2000 00:00", (True, "aaa111"), inp())
        tl = ts.split(chr(10))
        line_e = [ln for ln in tl if ln.strip().startswith("(е)")][0]
        line_f = [ln for ln in tl if ln.strip().startswith("(ж)")][0]
        line_g = [ln for ln in tl if ln.strip().startswith("(г)")][0]
        sw_exp = "; ".join("%s: своп %+.1f%%, итог %+.1f%%" % (LABEL[VARIANTS2[i3_]], 100.0 * 0.020 * (i3_ + 1), 100.0 * 0.027 * (i3_ + 1)) for i3_ in range(3))
        check("пригодных окон по всем дням 6/7/8; по будням 14/15/16" in line_e
              and ("по записанному счёту всех дней %s; по будням %s" % (fmt2(statistics.median([0.31 + 0.01 * 3, 0.31 + 0.01 * 4])), fmt2(statistics.median([0.21 + 0.01 * 3, 0.21 + 0.01 * 4])))) in line_f and sw_exp in line_g,
              "render items (e), (f), (g): the two usable counts in their order, the registered and the weekday median of the shares, the swap and total of every CARRY row (sentinel values)")
        check("Валютных пар в данных 26 из 28 (нет EURAUD, EURJPY); с историей до 2022 года из них 10." in ts and "(1) перенос ставки в окнах до 2022 года торгует только валютными парами с историей до 2022 (10 из 26)" in ts
              and "SEAS-3 100 (при правиле на одно закрытие мягче 120); SEAS-5 90 (при правиле на одно закрытие мягче 95); SEAS-8 50 (при правиле на одно закрытие мягче 50)" in ts,
              "render: the count of pairs, the old-history count in the debt and the effect of the SEAS activity rule come from their own numbers (sentinel values)")

        def grid_rows(text_, start):
            ls_ = text_.split(chr(10))
            i0_ = next(i for i, ln in enumerate(ls_) if ln.startswith(start))
            blk = []
            for ln in ls_[i0_ + 1:]:
                if not ln.strip():
                    break
                blk.append([c.strip() for c in ln.strip().split("  ") if c.strip()])
            return [dict(zip(blk[0], r)) for r in blk[1:]]
        t1 = grid_rows(ts, "1. ВСЕ РЫНКИ")
        ok1 = len(t1) == 6
        for i_, row_ in enumerate(t1):
            ok1 = ok1 and row_ == {"вариант": LABEL[VARIANTS2[i_]], "пригодных окон": "%d из 22" % (11 + i_), "то же по всем дням": str(3 + i_), "тонких дней, наибольшая доля": fmt2(0.11 + 0.01 * i_),
                                   "судится": "да" if i_ != 5 else "НЕТ", "доля окон > 0": "-" if i_ == 5 else "%s (%d из %d)" % (fmt2(0.21 + 0.01 * i_), 2 + i_, 11 + i_), "то же, окна с 2010": "-" if i_ == 4 else "%s из %d" % (fmt2(0.71 + 0.01 * i_), 9 + i_), "медиана отношения": fmt2(1.31 + 0.01 * i_),
                                   "средний P&L в худшие месяцы": pc4(0.0041 + 0.0001 * i_), "худших месяцев в данных / с позицией": "12 / %d" % (7 + i_), "смен в год": "%.0f" % statistics.median([10.0 + i_ + 3.0 * k3_ for k3_ in range(len(wl))]), "простой, сут": str(40 + i_),
                                   "первая позиция": "2012-03-0%d" % (i_ + 1), "проходит": "да" if i_ % 2 == 0 else "нет"}
        check(ok1, "render table 1: every cell stands under the header of its own number (sentinel values)")
        t2 = grid_rows(ts, "2. ВСЕ РЫНКИ")
        ok2 = len(t2) == 6
        for k_, row_ in enumerate(t2):
            ok2 = ok2 and row_ == {"множитель спреда": "x%g" % S.COST_MULTS[k_ // 2], "семейство": FAMILIES2[k_ % 2], "медиана доли окон > 0": fmt2(0.31 + 0.01 * k_), "медиана среднего в худшие месяцы": pc4(0.0051 + 0.0001 * k_),
                                   "вариантов прошло": "%d из 3" % (k_ % 4), "судимых": str(1 + k_ % 3), "слово": word_(verd[k_ % 3])}
        check(ok2, "render table 2: the multiplier, the family, the medians, the passes, the judged and the word of every row (sentinel values)")
        t2b = grid_rows(ts, "2б. ВСЕ РЫНКИ")
        t2g = grid_rows(ts, "2г. ВСЕ РЫНКИ")
        ok2b = len(t2b) == 4 and len(t2g) == 2
        for fi_ in range(2):
            ok2b = ok2b and t2b[fi_]["рука без свопа"] == "цена и спред" and t2b[fi_] == {"рука без свопа": "цена и спред", "семейство": FAMILIES2[fi_], "медиана доли окон > 0": fmt2(0.41 + 0.01 * fi_), "медиана среднего в худшие месяцы": pc4(0.0061 + 0.0001 * fi_), "вариантов прошло": "%d из 3" % (2 + fi_),
                                         "слово": word_(verd[(fi_ + 1) % 3])}
            ok2b = ok2b and t2b[2 + fi_] == {"рука без свопа": "только цена", "семейство": FAMILIES2[fi_], "медиана доли окон > 0": fmt2(0.91 + 0.01 * fi_), "медиана среднего в худшие месяцы": pc4(0.0091 + 0.0001 * fi_),
                                             "вариантов прошло": "%d из 3" % (2 + fi_), "слово": word_(verd[(fi_ + 1) % 3])}
            ok2b = ok2b and t2g[fi_] == {"семейство": FAMILIES2[fi_], "медиана доли окон > 0": fmt2(0.51 + 0.01 * fi_), "медиана среднего в худшие месяцы": pc4(0.0081 + 0.0001 * fi_), "вариантов прошло": "%d из 3" % (2 + fi_),
                                         "судимых": str(3 - fi_), "слово": word_(verd[(fi_ + 1) % 3])}
        check(ok2b, "render tables 2b and 2d: the swap-off and the all-days family rows come from their own entries (sentinel values)")
        t2c = grid_rows(ts, "2в. ПЕРЕНОС ПО РАНГУ")
        ok2c = len(t2c) == 8
        for idx_, row_ in enumerate(t2c):
            ok2c = ok2c and row_ == {"вариант": "CARRY-K%d" % tie_keys[idx_][0], "правило равенства": tie_keys[idx_][1], "пригодных окон": str(5 + idx_), "доля окон > 0": fmt2(0.61 + 0.01 * idx_), "средний P&L в худшие месяцы": pc4(0.0071 + 0.0001 * idx_)}
        check(ok2c, "render table 2c: the tie rule, the usable windows, the share and the worst-month mean of every arm (sentinel values)")
        t3 = grid_rows(ts, "3. ОКНА СОБЫТИЙ")
        ok3 = len(t3) == 6
        for i_, row_ in enumerate(t3):
            exp_ = {"вариант": LABEL[VARIANTS2[i_]]}
            for m_, ym in enumerate(S.EVENT_MONTHS):
                exp_["%d-%02d" % ym] = "-" if m_ == 3 else "%+.2f%%" % (100.0 * (0.0010 * (i_ + 1) + 0.0001 * m_))
            ok3 = ok3 and row_ == exp_
        check(ok3, "render table 3: the event months stand under their own headers, a month without a position is a dash (sentinel values)")
        t4 = grid_rows(ts, "4. НАШЕ ОКНО")
        ok4 = len(t4) == 6
        for i_, row_ in enumerate(t4):
            ok4 = ok4 and row_ == {"вариант": LABEL[VARIANTS2[i_]], "доход в год": "%+.1f%%" % (100.0 * (0.012 + 0.001 * i_)), "пол": "%.1f%%" % (100.0 * (0.05 + 0.01 * i_)), "отношение": fmt2(0.8 + 0.1 * i_),
                                   "держал позицию (будни)": fmt2(0.9 + 0.01 * i_), "смен позиции в год": "%.0f" % (30.0 + i_)}
        check(ok4, "render table 4: income, floor, ratio, held share and flips of our window stand under their headers (sentinel values)")
        t5 = grid_rows(ts, "5. РАЗЛОЖЕНИЕ ДОХОДА")
        ok5 = len(t5) == 12
        iso_ = lambda x: (dt.date(1970, 1, 1) + dt.timedelta(days=int(x))).isoformat()               # noqa: E731
        for idx_, row_ in enumerate(t5):
            i_, tag_ = idx_ // 2, ("ours", "all")[idx_ % 2]
            sc_ = (i_ + 1)
            vals_ = {"ours": (0.010, 0.020, -0.003, 0.027, 19000, 19100, "наше", fmt2(0.60 + 0.01 * i_)), "all": (0.110, 0.120, -0.013, 0.217, 14610, 20000, "всё", "-")}[tag_]
            ok5 = ok5 and row_ == {"вариант": LABEL[VARIANTS2[i_]], "окно": "%s %s..%s" % (vals_[6], iso_(vals_[4]), iso_(vals_[5])), "цена": "%+.1f%%" % (100.0 * vals_[0] * sc_), "своп": "%+.1f%%" % (100.0 * vals_[1] * sc_),
                                   "издержки": "%+.1f%%" % (100.0 * vals_[2] * sc_), "итог": "%+.1f%%" % (100.0 * vals_[3] * sc_), "своп / итог": vals_[7]}
        check(ok5, "render table 5: price, swap, costs, total and the swap share stand under their headers, the window carries its dates (sentinel values)")
        check("окно 2002-09..2026-10 (валюты с 2008-01)" in lines[1], "render: the provenance line names the real span of the data (the seasonal markets start in 2002)")
        t5b = grid_rows(ts, "5б. КОНТРОЛЬ РЕГРЕССИИ")
        ok5b = len(t5b) == 3
        for fi_, row_ in enumerate(t5b):
            f_ = S.FAMILIES[fi_]
            ok5b = ok5b and row_ == {"семейство": f_, "записано": "%.2f" % (0.11 * (fi_ + 1)), "пересчитано": fmt2(0.05 * (fi_ + 1)),
                                     "пригодных окон: будни / все дни": "; ".join("%s(%d) %d/%d" % (v_[0], v_[1], 5 + vi_, 15 + vi_) for vi_, v_ in enumerate(S.VARIANTS) if v_[0] == f_)}
        check(ok5b, "render table 5b: the registered and the recomputed median and the two usable counts of every old variant stand under their headers (sentinel values)")
        t2c2 = grid_rows(ts, "2в2. ПЕРЕНОС ПО РАНГУ")
        ok2c2 = len(t2c2) == 4
        for idx_, row_ in enumerate(t2c2):
            ok2c2 = ok2c2 and row_ == {"правило равенства": TIE_ARMS[idx_][1], "медиана доли окон > 0": fmt2(0.71 + 0.02 * idx_), "медиана среднего в худшие месяцы": pc4(0.0151 + 0.0001 * idx_), "слово": word_(verd[idx_ % 3])}
        check(ok2c2, "render table 2c2: the family median and word under every tie rule (sentinel values)")
        out_p = os.path.join(td, "out.txt")
        t2, w2 = run(write=True, universe=uni_c, books=bk_c, rates=rates, windows=wl, out_path=out_p, hash_fn=lambda: ("aaa111", "aaa111"), inputs_fn=inp)
        check(w2 and io.open(out_p, encoding="utf-8").read() == t2, "run: write=True writes the very text it returns")
        fa = os.path.join(td, "a.txt")
        with io.open(fa, "wb") as fh:
            fh.write(b"abc")
        check(input_digests({"a": fa, "missing": os.path.join(td, "nope.txt")}) == {"a": hashlib.sha256(b"abc").hexdigest()[:12], "missing": "нет файла"}, "input_digests: the first 12 digits of the sha256 of a file, 'нет файла' for a missing one")
        check(isinstance(input_digests()["bar_files"], str), "input_digests: the listing digest is a string")
    print("t577_carry_seas self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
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
