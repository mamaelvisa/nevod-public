# -*- coding: utf-8 -*-
"""T-587a: the sixth family of the second-class sieve - MEAN REVERSION WITH A STOP on daily closes (11.10.2026).

WHY. The sieve of T-577 judged five textbook families (trend by sign, channel breakout, cross-sectional momentum, carry,
month seasonality). The nearest relative of the GRID - a single entry against a stretched price that is closed at the mean
or stopped - was not among them (T-583, the map beyond the grid). The grid averages down without a stop and carries the
hang; this rule is bounded. If a bounded reversion rule earns nothing on 32 markets while the grid earns income and pays
in the tails, that says what the grid's income is paid for. Zero engine runs: daily closes, the books and the windows of
stage 1 (scripts/t577_sieve.py), UNCHANGED functions of it are used for everything but the signal.

THE RULE (registered in docs/tasks.yaml T-587 before any count; nothing is tuned). z = (log C_i - mean of the last N log
closes) / their standard deviation, the window includes day i. Flat and ARMED: z <= -1.5 goes long, z >= +1.5 goes short.
A long is closed when z >= 0, a short when z <= 0; a long is STOPPED when z <= -3, a short when z >= +3 (the stop is
checked before the exit and no position is opened on the day of an exit or a stop). After a stop the rule is DISARMED
until |z| < 1.5 again (it does not walk back into the same move). The position of the close of day i is held over day
i+1 (the sieve's convention). N = 5, 20, 60 (variants REV5, REV20, REV60). Weight, books, costs, swap, windows, the
worst months and the verdicts are those of stage 1: a variant passes when the share of positive windows is at least 0.60
and its mean in the worst months of the grid is positive; the family passes on the medians of its three variants.

FOUND BY THE INDEPENDENT READER (docs/reports/T587_reader_recount.txt, 11.10 night; the report prints them): (1) the standard deviation of the window is the POPULATION one (divided by N); the registration did not name it.
With it the largest |z| a window of N closes can reach is sqrt(N - 1), so for N = 5 it is 2.0 and the stop at 3 can NEVER fire: REV5 has no live stop (REV20 and REV60 do). With the sample sd (N - 1) the largest |z| is (N - 1) / sqrt(N), 1.79 for
N = 5; the report shows that variant beside the registered one and re-scores predict_1011q (a). (2) The 'no pass' at cost multiplier one rests on the swap book and on the same-close fill: the report prints the ladder of costs (gross, spread
only, spread and swap, gross with the fill one day later). (3) The nested seeds 1-8 of the control were calibrated on the lucky side: the control now runs 40 independent seeds per row.

THE CONTROL (accept 2). A synthetic world of independent markets whose log price is a random walk PLUS a mean-reverting
component (AR(1), half-life 10 days) of a chosen size; the achieved gross Sharpe of REV20 with every cost switched off
is the reading. With no component the family must not pass; with a component of gross Sharpe 1.0 or more it must pass
in at least 5 of 8 seeds.

    python -X utf8 scripts/t587_reversion_family.py --report [--no-write]
    python -X utf8 scripts/t587_reversion_family.py --control
    python -X utf8 scripts/t587_reversion_family.py --self-test
"""
# table:ok - the rows are the standalone statistics of a sleeve (there is no baseline arm to pair with); income, floor and the number of position changes a year stand in every row
# rank:ok - nothing in this file ranks results or picks a variant: all three variants are listed and the family rule uses medians
from __future__ import annotations

import argparse
import datetime as dt
import io
import math
import os
import statistics
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t577_sieve as S                                                                      # noqa: E402

OUT_TXT = os.path.join(ROOT, "docs", "reports", "T587_reversion_family.txt")
ENTRY_Z = 1.5
STOP_Z = 3.0
VARIANTS_REV = (("REV", 5), ("REV", 20), ("REV", 60))
GROSS_PROBE_REV = ("REV", 20)
CONTROL_EDGES = (0.0, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0)
CONTROL_SEEDS = tuple(range(1, 9))                   # the registered eight, nested across the rows (kept for the record)
CONTROL_FRESH = 40                                 # independent seeds per row of the control since the reader (11.10 night)
CONTROL_HS_PROBE = 0.01                            # a half-spread (1% a side, absurd on purpose) at which the planted world passes at multiplier 1 and fails at 3: the test of the multiplier of the control
HALF_LIFE_X = 10.0                 # days, the half-life of the planted mean-reverting component
SIGMA_D = 0.006                    # daily volatility of the synthetic markets


# --- the signal -----------------------------------------------------------------------------------------------

def max_abs_z(N: int, ddof: int = 0) -> float:
    """The largest |z| a window of N closes can reach: one close away from N - 1 equal ones, sqrt(N - 1) with the population sd, (N - 1) / sqrt(N) with the sample sd."""
    return math.sqrt(N - 1.0) if ddof == 0 else (N - 1.0) / math.sqrt(N)


def zscores(c, N: int, ddof: int = 0) -> np.ndarray:
    """z of the log close against the mean and the (population, ddof = 0) standard deviation of the last N log closes including today; NaN until N closes exist and where the window is flat."""
    from numpy.lib.stride_tricks import sliding_window_view
    lc = np.log(np.asarray(c, dtype="float64"))
    n = len(lc)
    z = np.full(n, np.nan)
    if n < N:
        return z
    win = sliding_window_view(lc, N)
    mu = win.mean(axis=1)
    sd = win.std(axis=1, ddof=ddof)
    ok = sd > 0
    zz = np.full(len(mu), np.nan)
    zz[ok] = (lc[N - 1:][ok] - mu[ok]) / sd[ok]
    z[N - 1:] = zz
    return z


def sig_reversion(c, N: int, entry: float = ENTRY_Z, stop: float = STOP_Z, ddof: int = 0, counts: dict | None = None) -> np.ndarray:
    """The position (-1, 0, +1) held after each close. See the module docstring for the rule. `counts` (a dict with 'entries' and 'stops') is incremented on every entry and every stop."""
    z = zscores(c, N, ddof)
    n = len(z)
    s = np.zeros(n, dtype="int8")
    pos = 0
    armed = True
    for i in range(n):
        zi = z[i]
        if not np.isfinite(zi):
            s[i] = pos
            continue
        if abs(zi) < entry:
            armed = True
        if pos == 1:
            if zi <= -stop:
                pos = 0
                armed = False
                if counts is not None:
                    counts["stops"] += 1
            elif zi >= 0.0:
                pos = 0
        elif pos == -1:
            if zi >= stop:
                pos = 0
                armed = False
                if counts is not None:
                    counts["stops"] += 1
            elif zi <= 0.0:
                pos = 0
        elif armed:
            if zi <= -entry:
                pos = 1
                if counts is not None:
                    counts["entries"] += 1
            elif zi >= entry:
                pos = -1
                if counts is not None:
                    counts["entries"] += 1
        s[i] = pos
    return s


# --- the sleeve (the loop of the sieve's own, with the signal as an argument) --------------------------------------

def sleeve_with(universe: dict, books: dict, signal_fn, mult: float, nominal: float = S.NOMINAL) -> dict:
    """One variant over a set of markets, exactly as scripts/t577_sieve.sleeve does it for the non-cross-sectional families."""
    names = sorted(universe)
    if not names:
        return {"day": np.zeros(0, dtype="int64"), "pnl": np.zeros(0), "expo": np.zeros(0), "flip": np.zeros(0), "nmk": np.zeros(0)}
    G = np.unique(np.concatenate([universe[n].day for n in names]))
    pnl, expo, flip, nmk = np.zeros(len(G)), np.zeros(len(G)), np.zeros(len(G)), np.zeros(len(G))
    for n in names:
        s = universe[n]
        sg = signal_fn(s)
        b = books[n]
        net, ex, fl = S.market_book(s, sg, b["hs"], b["cl"], b["cs"], mult, nominal)
        gi = np.searchsorted(G, s.day)
        np.add.at(pnl, gi, net)
        np.add.at(expo, gi, ex)
        np.add.at(flip, gi, fl)
        np.add.at(nmk, gi, (ex > 0).astype("float64"))
    return {"day": G, "pnl": pnl, "expo": expo, "flip": flip, "nmk": nmk}


def sleeve_rev(universe: dict, books: dict, N: int, mult: float, ddof: int = 0) -> dict:
    return sleeve_with(universe, books, lambda s: sig_reversion(s.close, N, ddof=ddof), mult)


# --- the analysis (stage 1's own summaries and verdicts) -------------------------------------------------------------

def analyse_rev(universe: dict, books: dict, windows: list, ddof: int = 0) -> dict:
    """{cells: {universe: {mult: {variant: {sum, ours, mid}}}}, family: {universe: {mult: verdict}}, family_noswap: {universe: verdict}}."""
    a_o, b_o = S.to_day(S.OURS_WINDOW[0]), S.to_day(S.OURS_WINDOW[1])
    a_m, b_m = S.to_day(S.MID_WINDOW[0]), S.to_day(S.MID_WINDOW[1])
    sets = {"all": universe, "legs9": {n: v for n, v in universe.items() if S.base_name(n) in S.LEGS9}}
    books_off = {n: dict(b, cl=np.zeros(len(b["cl"])), cs=np.zeros(len(b["cs"]))) for n, b in books.items()}
    out = {"cells": {}, "family": {}, "family_noswap": {}, "n_markets": {k: len({S.base_name(n) for n in v}) for k, v in sets.items()}}
    for uname, uni in sets.items():
        off = [S.variant_summary(sleeve_rev(uni, books_off, v[1], 1.0, ddof), windows) for v in VARIANTS_REV]
        out["family_noswap"][uname] = S.family_verdict(off)
        out["cells"][uname] = {}
        out["family"][uname] = {}
        for mult in S.COST_MULTS:
            cells = {}
            for v in VARIANTS_REV:
                res = sleeve_rev(uni, books, v[1], mult, ddof)
                cells[v] = {"sum": S.variant_summary(res, windows), "ours": S.window_stats(res, a_o, b_o), "mid": S.window_stats(res, a_m, b_m)}
            out["cells"][uname][mult] = cells
            out["family"][uname][mult] = S.family_verdict([cells[v]["sum"] for v in VARIANTS_REV])
    return out


def judge(an: dict) -> dict:
    """predict_1011q (a) against the numbers at cost multiplier 1 on all markets: no variant passes (0.9); the share of positive windows of every variant at most 0.15 (0.8); the yearly ratio on our window negative for at least two of three variants (0.7)."""
    cells = an["cells"]["all"][1.0]
    passes = [bool(cells[v]["sum"]["passes"]) for v in VARIANTS_REV]
    shares = [cells[v]["sum"]["share_pos"] for v in VARIANTS_REV]
    ours = [cells[v]["ours"]["ratio"] if cells[v]["ours"] is not None else None for v in VARIANTS_REV]
    neg = sum(1 for r in ours if r is not None and r < 0)
    return dict(none_passes=not any(passes), shares=shares, shares_ok=all(x is not None and x <= 0.15 for x in shares), ours=ours, ours_negative=neg, ours_ok=neg >= 2)


# --- the control ------------------------------------------------------------------------------------------------------

def synth_returns_rev(n: int, seed: int, edge: float, sigma: float = SIGMA_D, half_life: float = HALF_LIFE_X) -> np.ndarray:
    """Daily returns of a log price = random walk + AR(1) component X of stationary sd 3 x edge x sigma; r = sigma e + dX."""
    from scipy.signal import lfilter
    rng = np.random.default_rng(seed)
    eps = rng.normal(0.0, 1.0, n)
    if edge <= 0:
        return sigma * eps
    phi = 0.5 ** (1.0 / half_life)
    sx = 3.0 * edge * sigma
    eta = rng.normal(0.0, sx * math.sqrt(1.0 - phi * phi), n)
    x = lfilter([1.0], [1.0, -phi], eta)
    r = sigma * eps
    r[1:] += np.diff(x)
    return r


def synth_universe_rev(n_markets: int, days: np.ndarray, seed: int, edge: float) -> dict:
    out = {}
    for i in range(n_markets):
        r = synth_returns_rev(len(days), seed * 1000 + i, edge)
        out["SYN%02d" % i] = S.Series("SYN%02d" % i, days, 100.0 * np.exp(np.cumsum(r)))
    return out


def books_for(universe: dict, half_spread: float = 1.0e-4) -> dict:
    return {n: {"hs": np.full(len(s.day), half_spread), "cl": np.zeros(len(s.day)), "cs": np.zeros(len(s.day))} for n, s in universe.items()}


def sharpe_held(res: dict) -> float | None:
    """Annualised Sharpe of a sleeve on the days a position is held (None under 50 such days or with no variation)."""
    m = res["expo"] > 0
    p = res["pnl"][m]
    if len(p) < 50 or float(np.std(p)) <= 0:
        return None
    return float(np.mean(p) / np.std(p) * math.sqrt(252.0))


def gross_sharpe_rev(universe: dict) -> float | None:
    """Annualised Sharpe of REV20 with every cost off (spread multiplier 0) on the days a position is held."""
    return sharpe_held(sleeve_rev(universe, books_for(universe), GROSS_PROBE_REV[1], 0.0))


def events_rev(universe: dict, ddof: int = 0) -> dict:
    """{N: {entries, stops}} summed over the series of the universe, from the same state machine as the signal."""
    out = {}
    for _name, N in VARIANTS_REV:
        cnt = {"entries": 0, "stops": 0}
        for s in universe.values():
            sig_reversion(s.close, N, ddof=ddof, counts=cnt)
        out[N] = cnt
    return out


def shift_one_day(sg):
    """The signal of day j taken one day later: s'[i] = s[i - 1], so the position decided at the close of day j is entered at the close of day j + 1 and earns day j + 2 instead of day j + 1."""
    return np.concatenate((np.zeros(1, dtype=sg.dtype), sg[:-1]))


def cost_ladder(universe: dict, books: dict) -> dict:
    """{N: {gross, spread, net, delay}}: the annualised Sharpe on the held days with every cost off (gross), with the spread only (swap off, multiplier one), with spread and swap (multiplier one, the book of the sieve),
    and the gross one with the fill one day later (shift_one_day: the position decided at the close of day i is taken at the close of day i + 1 instead of i)."""
    off = {n: dict(b, cl=np.zeros(len(b["cl"])), cs=np.zeros(len(b["cs"]))) for n, b in books.items()}
    out = {}
    for _name, N in VARIANTS_REV:
        out[N] = dict(gross=sharpe_held(sleeve_rev(universe, off, N, 0.0)), spread=sharpe_held(sleeve_rev(universe, off, N, 1.0)), net=sharpe_held(sleeve_rev(universe, books, N, 1.0)),
                      delay=sharpe_held(sleeve_with(universe, off, lambda s, N=N: shift_one_day(sig_reversion(s.close, N)), 0.0)))
    return out


def control_reading(control: list) -> tuple:
    """(gross Sharpe of the first row, by rising EDGE, where the sieve passes the family in at least half of the seeds; the same for nine tenths); None where no row gets there."""
    def first(frac):
        for r in sorted(control, key=lambda r: r["edge"]):
            if r["seeds"] and r["passes"] >= frac * r["seeds"] - 1e-9:
                return r["gross_sharpe"]
        return None
    return first(0.5), first(0.9)


def control_seeds(row: int, n: int = CONTROL_FRESH) -> tuple:
    """Independent seeds of one row of the control: row k takes 1000 * (k + 1) + 1 .. + n, so no seed is shared between two rows."""
    return tuple(range(1000 * (row + 1) + 1, 1000 * (row + 1) + n + 1))


def control_row(edge: float, seeds, windows: list, days: np.ndarray, n_markets: int = 20, half_spread: float = 1.0e-4, mult: float = 1.0) -> dict:
    """One row of the control: the family judged by the sieve on `len(seeds)` synthetic worlds with the planted size `edge`; the control book carries ONLY the spread (`half_spread`, times `mult`), no swap."""
    seeds = list(seeds)
    sh, passes, shares = [], 0, []
    for seed in seeds:
        uni = synth_universe_rev(n_markets, days, seed, edge)
        g = gross_sharpe_rev(uni)
        if g is not None:
            sh.append(g)
        books = books_for(uni, half_spread)
        fv = S.family_verdict([S.variant_summary(sleeve_rev(uni, books, v[1], mult), windows) for v in VARIANTS_REV])
        passes += 1 if fv["passes"] else 0
        if fv["median_share"] is not None:
            shares.append(fv["median_share"])
    return dict(edge=edge, seeds=len(seeds), seed_first=min(seeds) if seeds else None, seed_last=max(seeds) if seeds else None, gross_sharpe=statistics.median(sh) if sh else None, passes=passes,
                median_share=statistics.median(shares) if shares else None)


def control_days() -> np.ndarray:
    """The weekdays 2008-01-02 .. 2026-07-31 of the control worlds."""
    days = np.arange(S.to_day("2008-01-02"), S.to_day("2026-07-31") + 1, dtype="int64")
    return days[((days + 3) % 7) < 5]


def control_table(windows: list, days: np.ndarray, n: int = CONTROL_FRESH, runner=None) -> list:
    """The rows of the control: row k = the k-th EDGE of CONTROL_EDGES on its OWN seeds (control_seeds(k, n)); `runner` is control_row unless a test hands in a recording stub."""
    runner = runner or control_row
    return [runner(e, control_seeds(k, n), windows, days) for k, e in enumerate(CONTROL_EDGES)]


def seeds_independent(control: list) -> bool | None:
    """True when the recorded seed ranges of the rows do not overlap, False when two rows share seeds, None when the rows do not record their ranges (an old file)."""
    if not control or any(r.get("seed_first") is None or r.get("seed_last") is None for r in control):
        return None
    rg = sorted((r["seed_first"], r["seed_last"]) for r in control)
    return all(rg[i][1] < rg[i + 1][0] for i in range(len(rg) - 1))


def wilson(k: int, n: int, z: float = 1.96) -> tuple:
    """The Wilson interval of a proportion k / n (fractions); (0, 1) for n = 0."""
    if n <= 0:
        return 0.0, 1.0
    p = k / float(n)
    den = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / den
    h = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / den
    return max(0.0, c - h), min(1.0, c + h)


def control_below(control: list, frac: float = 0.9):
    """The last row, by rising EDGE, below `frac` of the seeds that precedes the first row reaching it: (gross Sharpe, passes, seeds) or None."""
    rows = sorted(control, key=lambda r: r["edge"])
    last = None
    for r in rows:
        if r["seeds"] and r["passes"] >= frac * r["seeds"] - 1e-9:
            return last
        if r["seeds"]:
            last = (r["gross_sharpe"], r["passes"], r["seeds"])
    return None


# --- the report -------------------------------------------------------------------------------------------------------

def _f(v, spec="%.2f", none="-"):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return none
    if isinstance(v, float) and math.isinf(v):
        return "inf"
    return spec % (round(v, 9) + 0.0)


def render(an: dict, windows: list, control: list | None, now: str, extra: dict | None = None) -> str:
    L = ["T-587a: ВОЗВРАТ К СРЕДНЕМУ СО СТОПОМ В СИТЕ ВТОРОГО КЛАССА (scripts/t587_reversion_family.py, %s)" % now,
         "ПРОИСХОЖДЕНИЕ: профиль нет (дневные закрытия, прогонов движка не было); рынков в наборе 'все': %d, 'девять ног сетки': %d; вариантов 3 (REV5, REV20, REV60: вход при |z| >= 1.5, выход на z = 0, стоп при |z| >= 3); множителей издержек 3; окон T-531 %d; функции этапа 1 (scripts/t577_sieve.py) без изменений" % (
             an["n_markets"]["all"], an["n_markets"]["legs9"], len(windows)),
         "",
         "ПРАВИЛО, записанное до счёта (docs/tasks.yaml T-587): z логарифма закрытия против среднего и стандартного отклонения последних N закрытий (окно включает сегодня); из плоской и вооружённой позиции лонг при z <= -1.5, шорт при z >= +1.5; лонг закрывается при z >= 0, шорт при z <= 0; стоп лонга при z <= -3, шорта при z >= +3 (стоп проверяется раньше выхода, в день выхода или стопа новой позиции нет); после стопа правило разоружено до |z| < 1.5. Позиция закрытия дня i держится день i+1. Вес, издержки, своп, окна, худшие месяцы - как на этапе 1.",
         ""]
    for uname, title in (("all", "ВСЕ РЫНКИ"), ("legs9", "ДЕВЯТЬ НОГ СЕТКИ (только валюты)")):
        cells = an["cells"][uname][1.0]
        L.append("1. %s: ВАРИАНТЫ, ИЗДЕРЖКИ x1 (окно пригодно при позиции не менее чем в 80%% дней)" % title)
        L.append("   вариант  окон пригодных  доля окон с отношением > 0  медиана отношения  средний P&L в худшие месяцы (месяцев)  смен позиции в год (медиана)  проходит")
        for v in VARIANTS_REV:
            c = cells[v]["sum"]
            fl = [r["stats"]["flips_yr"] for r in c["rows"] if r["usable"]]
            L.append("   REV%-4d %9d из %d  %26s  %17s  %36s  %28s  %s" % (v[1], c["usable"], c["n_windows"], _f(c["share_pos"]), _f(c["median_ratio"]),
                                                                         ("%s (%d)" % (_f(100.0 * c["worst_mean"], "%+.2f") + "%", c["worst_n"])) if c["worst_mean"] is not None else "- (0)",
                                                                         _f(statistics.median(fl) if fl else None, "%.0f"), "да" if c["passes"] else "нет"))
        L.append("")
        L.append("2. %s: СЕМЕЙСТВО (медиана по трём вариантам) ПРИ МНОЖИТЕЛЯХ КНИГИ ИЗДЕРЖЕК 1, 2, 3 И БЕЗ СВОПА" % title)
        L.append("   множитель  медиана доли окон > 0  медиана среднего в худшие месяцы  вариантов прошло  семейство проходит")
        for mult in S.COST_MULTS:
            fv = an["family"][uname][mult]
            L.append("   x%-8g %21s  %32s  %16s  %s" % (mult, _f(fv["median_share"]), _f(100.0 * fv["median_worst"], "%+.2f") + "%" if fv["median_worst"] is not None else "-", "%d из %d" % (fv["n_pass"], fv["n"]), "ДА" if fv["passes"] else "нет"))
        fv = an["family_noswap"][uname]
        L.append("   без свопа %21s  %32s  %16s  %s" % (_f(fv["median_share"]), _f(100.0 * fv["median_worst"], "%+.2f") + "%" if fv["median_worst"] is not None else "-", "%d из %d" % (fv["n_pass"], fv["n"]), "ДА" if fv["passes"] else "нет"))
        L.append("")
    L.append("3. НАША ЛЕНТА 2022-06..2026-07 И СРЕДНЯЯ ЭПОХА 2015-01..2022-05 (все рынки, издержки x1; K = 1 счёт; пол - наибольшая просадка накопленного P&L)")
    L.append("   вариант  окно  доход в год   пол     отношение  смен в год")
    for v in VARIANTS_REV:
        for key, lab in (("ours", "наша"), ("mid", "средн")):
            st = an["cells"]["all"][1.0][v][key]
            if st is None:
                L.append("   REV%-4d %-6s -" % (v[1], lab))
            else:
                L.append("   REV%-4d %-6s %+9.2f%% %6.2f%% %9s  %9.0f" % (v[1], lab, 100.0 * st["income_yr"], 100.0 * st["floor"], _f(st["ratio"]), st["flips_yr"]))
    L.append("")
    j = judge(an)
    L.append("4. ПРОВЕРКА ПРЕДСКАЗАНИЯ predict_1011q (а) (записано ДО счёта): ни один из трёх вариантов не проходит - %s; доля положительных окон каждого варианта не выше 0.15 (%s) - %s; годовое отношение на нашем окне отрицательно у двух и более вариантов (%s, отрицательных %d) - %s" % (
        "СБЫЛОСЬ" if j["none_passes"] else "МИМО", ", ".join(_f(x) for x in j["shares"]), "СБЫЛОСЬ" if j["shares_ok"] else "МИМО", ", ".join(_f(x) for x in j["ours"]), j["ours_negative"], "СБЫЛОСЬ" if j["ours_ok"] else "МИМО"))
    L.append("")
    L.append("5. КОНТРОЛЬ ЧУВСТВИТЕЛЬНОСТИ (синтетические независимые рынки: случайное блуждание + возвращающаяся компонента, период полураспада 10 дней; читать по валовому Шарпу REV20, а не по EDGE)")
    if control:
        L.append("   EDGE   валовой Шарп REV20   доля положительных окон (медиана семейства)   сито ПРОПУСКАЕТ семейство в сидах из %d" % control[0]["seeds"])
        for r in control:
            L.append("   %-5s  %18s   %43s   %d" % (_f(r["edge"]), _f(r["gross_sharpe"]), _f(r["median_share"]), r["passes"]))
        z0 = [r for r in control if r["edge"] == 0.0]
        half, nine = control_reading(control)
        ind = seeds_independent(control)
        below = control_below(control)
        if nine is None:
            nine_txt = "не достигнуто"
        elif below is None:
            nine_txt = "уже в первой строке таблицы"
        else:
            lo_, hi_ = wilson(below[1], below[2])
            nine_txt = "где-то между %s (%d из %d = %.0f%%, интервал 95%% %.0f-%.0f%%) и %s" % (_f(below[0]), below[1], below[2], 100.0 * below[1] / below[2], 100.0 * lo_, 100.0 * hi_, _f(nine))
        z0txt = "строки EDGE 0 нет"
        if z0:
            lo0, hi0 = wilson(z0[0]["passes"], z0[0]["seeds"])
            z0txt = "%d из %d (%.0f%%, интервал 95%% %.0f-%.0f%%)" % (z0[0]["passes"], z0[0]["seeds"], 100.0 * z0[0]["passes"] / max(1, z0[0]["seeds"]), 100.0 * lo0, 100.0 * hi0)
        L.append("   семена: %d на строку (%s); ложных проходов при EDGE 0: %s; сито пропускает семейство в половине сидов начиная с валового Шарпа %s, в девяти из десяти - %s" % (
            control[0]["seeds"], "диапазоны семян строк не пересекаются" if ind is True else ("ДИАПАЗОНЫ СЕМЯН СТРОК ПЕРЕСЕКАЮТСЯ: вложенные семена откалиброваны на удачной стороне" if ind is False else "диапазоны семян в файле не записаны (старый файл, записанные восемь семян вложены между строками)"),
            z0txt, _f(half) if half is not None else "не достигнуто", nine_txt))
        reg_rows = [r for r in control if r["gross_sharpe"] is not None and r["gross_sharpe"] >= 1.0 and r["seeds"]]
        L.append("   ЗАПИСАННЫЕ УСЛОВИЯ (accept 2): 'без компонента семейство не проходит' - %s; 'при валовом Шарпе 1.0 и выше проходит не менее чем в 5 сидах из 8 (в долях 62.5%%)' - %s" % (
            ("НЕ выполнено: %s" % ("%d из %d" % (z0[0]["passes"], z0[0]["seeds"]))) if z0 and z0[0]["passes"] > 0 else ("выполнено" if z0 else "строки EDGE 0 нет"),
            ("выполнено: %s" % ", ".join("%d из %d" % (r["passes"], r["seeds"]) for r in reg_rows)) if reg_rows and all(r["passes"] >= 0.625 * r["seeds"] for r in reg_rows) else ("НЕ выполнено" if reg_rows else "строк с Шарпом 1.0 и выше нет")))
        if extra:
            drag = [extra["ladder"][u][v[1]]["spread"] - extra["ladder"][u][v[1]]["net"] for u in ("all", "legs9") for v in VARIANTS_REV
                    if extra["ladder"][u][v[1]]["spread"] is not None and extra["ladder"][u][v[1]]["net"] is not None]
            if drag:
                L.append("   КНИГА КОНТРОЛЯ - только спред (1 пункт базы, без свопа); настоящая книга ещё несёт своп, который отнимает от %s до %s Шарпа в каждом из шести рукавов (раздел 8): то же долю проходов на настоящей книге даёт примерно на %s большего валового Шарпа (арифметика по разделу 8, контроль со свопом не прогонялся)" % (
                    _f(min(drag)), _f(max(drag)), _f(sum(drag) / len(drag))))
    else:
        L.append("   контроль не прогонялся (--control)")
    if extra:
        L.append("")
        L.append("6. ВХОДЫ И СТОПЫ (по %s рядам из всех рынков - шесть рынков разрезаны дырами данных на два ряда; стандартное отклонение по генеральной совокупности, как в коде); граница |z| окна из N закрытий равна корню из N - 1" % (
            extra.get("n_series", "?")))
        L.append("   вариант  входов  стопов  граница |z| окна  стоп %.0f достижим" % STOP_Z)
        for v in VARIANTS_REV:
            e_ = extra["events"][v[1]]
            L.append("   REV%-4d %7d %7d %17.2f  %s" % (v[1], e_["entries"], e_["stops"], max_abs_z(v[1]), "да" if max_abs_z(v[1]) >= STOP_Z else "НЕТ: стоп не может сработать, у этого варианта стопа нет"))
        L.append("")
        L.append("7. СТАНДАРТНОЕ ОТКЛОНЕНИЕ: запись его не называла; с ВЫБОРОЧНЫМ (N - 1) наибольший |z| окна из 5 закрытий равен %.2f, а не %.2f. Все рынки, издержки x1, для сравнения с разделами 1 и 3" % (max_abs_z(5, 1), max_abs_z(5)))
        L.append("   вариант  доля окон > 0  медиана отношения  средний P&L в худшие месяцы  отношение на нашем окне   проходит")
        alt = extra["alt"]["cells"]["all"][1.0]
        for v in VARIANTS_REV:
            c = alt[v]["sum"]
            o = alt[v]["ours"]
            L.append("   REV%-4d %13s  %17s  %27s  %22s   %s" % (v[1], _f(c["share_pos"]), _f(c["median_ratio"]), (_f(100.0 * c["worst_mean"], "%+.2f") + "%") if c["worst_mean"] is not None else "-", _f(o["ratio"]) if o is not None else "-", "да" if c["passes"] else "нет"))
        ja = judge(extra["alt"])
        L.append("   предсказание (а) при выборочном: ни один вариант не проходит - %s; доля положительных окон каждого не выше 0.15 (%s) - %s; отношение на нашем окне отрицательно у двух и более (%s, отрицательных %d) - %s. Вердикт 'ни один не проходит' от соглашения не зависит; два пункта предсказания зависят" % (
            "СБЫЛОСЬ" if ja["none_passes"] else "МИМО", ", ".join(_f(x) for x in ja["shares"]), "СБЫЛОСЬ" if ja["shares_ok"] else "МИМО", ", ".join(_f(x) for x in ja["ours"]), ja["ours_negative"], "СБЫЛОСЬ" if ja["ours_ok"] else "МИМО"))
        L.append("")
        L.append("8. ЛЕСТНИЦА ИЗДЕРЖЕК: годовой Шарп на днях с позицией (на всех рынках в такие дни попадают и выходные, когда торгует только BTCUSD: 8.6% строк, на девяти ногах нет); издержки выключены (валовой) / только спред x1 / спред и своп x1 (книга сита) / валовой, заполнение на день позже")
        L.append("   набор        вариант  валовой  только спред  спред и своп  валовой, заполнение позже")
        for uname, title in (("all", "все рынки"), ("legs9", "девять ног")):
            for v in VARIANTS_REV:
                ld = extra["ladder"][uname][v[1]]
                L.append("   %-12s REV%-4d %7s  %12s  %12s  %25s" % (title, v[1], _f(ld["gross"]), _f(ld["spread"]), _f(ld["net"]), _f(ld["delay"])))

        def _d(u, key_a, key_b):
            return [(extra["ladder"][u][v[1]][key_a] - extra["ladder"][u][v[1]][key_b]) if extra["ladder"][u][v[1]][key_a] is not None and extra["ladder"][u][v[1]][key_b] is not None else None for v in VARIANTS_REV]
        L.append("   вычет книги свопа (только спред минус спред и своп), REV5 / REV20 / REV60: все рынки %s; девять ног %s. Провал на x1 держится на книге свопа." % (
            " / ".join(_f(x) for x in _d("all", "spread", "net")), " / ".join(_f(x) for x in _d("legs9", "spread", "net"))))
        L.append("   вычет заполнения на день позже (валовой минус валовой позже): все рынки %s; девять ног %s. Валовой запас REV5 держится на заполнении по закрытию того же дня, REV20 и REV60 почти не зависят от него." % (
            " / ".join(_f(x) for x in _d("all", "gross", "delay")), " / ".join(_f(x) for x in _d("legs9", "gross", "delay"))))
        L.append("   ГРАНИЦА КОРПУСА: книга свопа сита несёт наценку Робо на всю историю с 2008 (решение этапа 1, не этого скрипта; прошлые наценки брокера прогоном не восстановить). Вклад причины провала не установлен: интервал 95% "
                 "валового Шарпа (блочный бутстреп 20-дневными блоками, расчёт читателя, docs/reports/T587_reader_round3.txt, не этого прибора) исключает ноль только у REV5 на девяти ногах при заполнении того же закрытия, [0.15, 0.97]; "
                 "у остальных рукавов (девять ног REV20 [-0.11, 0.69], REV60 [-0.09, 0.83]; все рынки REV5 [-0.17, 0.66], REV20 [-0.24, 0.47], REV60 [-0.32, 0.45]) ноль внутри, поэтому 'съедено наценкой' и 'возврата нет' различить нельзя.")
    return "\n".join(L) + "\n"


def build_inputs():
    ctx = S.load_context()
    universe = S.build_universe()
    books = S.build_books(universe, ctx["spreads"], ctx["census"], ctx["rates"])
    universe, books = S.split_markets(universe, books)
    windows = S.load_windows(S.SRC["windows"])
    return universe, books, windows


def run(write: bool = True, universe: dict | None = None, books: dict | None = None, windows: list | None = None, control: list | None = None, out_path: str | None = None):
    if universe is None:
        universe, books, windows = build_inputs()
    an = analyse_rev(universe, books, windows)
    legs9 = {n: v for n, v in universe.items() if S.base_name(n) in S.LEGS9}
    extra = dict(n_series=len(universe), alt=analyse_rev(universe, books, windows, ddof=1), events=events_rev(universe), ladder={"all": cost_ladder(universe, books), "legs9": cost_ladder(legs9, {n: books[n] for n in legs9}) if legs9 else {v[1]: dict(gross=None, spread=None, net=None, delay=None) for v in VARIANTS_REV}})
    text = render(an, windows, control, dt.datetime.now().strftime("%d.%m.%Y %H:%M"), extra=extra)
    if write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text, an


# --- the self-test -------------------------------------------------------------------------------------------------------

def _walk(n: int, seed: int, vol: float = 0.01) -> np.ndarray:
    rs = np.random.RandomState(seed)
    return 100.0 * np.exp(np.cumsum(rs.randn(n) * vol))


def dflt587(fn) -> dict:
    import inspect
    return {k: v.default for k, v in inspect.signature(fn).parameters.items() if v.default is not inspect.Parameter.empty}


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # z-scores by hand: closes 1, 1, 1, 2 over a window of 4: mean 1.25, population sd sqrt(0.1875) in logs
    lc = np.log(np.array([1.0, 1.0, 1.0, 2.0]))
    z = zscores(np.exp(lc), 4)
    exp_z = (lc[3] - lc.mean()) / lc.std()
    check(np.all(np.isnan(z[:3])) and abs(z[3] - exp_z) < 1e-12, "z by hand %r" % (z,))
    check(np.all(np.isnan(zscores([5.0, 5.0, 5.0, 5.0, 5.0], 3))), "a flat window has no z")
    check(np.all(np.isnan(zscores([1.0, 2.0], 3))), "fewer closes than the window")
    zz = zscores(np.exp(np.array([0.0, 1.0, 0.0, 1.0, 0.0])), 2)
    check(np.isnan(zz[0]) and np.allclose(zz[1:], [1.0, -1.0, 1.0, -1.0]), "a window of two: the last close is one sd above or below the pair mean %r" % (zz,))
    # the state machine on a path whose z-scores are set directly: monkey the zscores function through a closure
    real_z = zscores
    def run_with_z(zs, entry=1.5, stop=3.0):
        globals()["zscores"] = lambda c, N, ddof=0: np.array(zs, dtype=float)
        try:
            return sig_reversion(np.ones(len(zs)), 5, entry, stop).tolist()
        finally:
            globals()["zscores"] = real_z
    nan = float("nan")
    check(run_with_z([nan, 0.0, -1.4, -1.5, -1.0, 0.1, 0.0]) == [0, 0, 0, 1, 1, 0, 0], "long enters at -1.5 (inclusive), holds, exits at z >= 0")
    check(run_with_z([0.0, 1.4, 1.5, 1.0, -0.1, 0.0]) == [0, 0, -1, -1, 0, 0], "short enters at +1.5, exits at z <= 0")
    check(run_with_z([0.0, -1.6, -2.9, -3.0, -3.5, -2.0, -1.0, -1.0]) == [0, 1, 1, 0, 0, 0, 0, 0], "a stop at -3 (inclusive), disarmed until |z| < 1.5, then flat")
    check(run_with_z([0.0, -1.6, -3.1, -1.0, -1.6, 1.0]) == [0, 1, 0, 0, 1, 0], "after a stop, |z| < 1.5 re-arms and a new long can open (and closes at z >= 0)")
    check(run_with_z([0.0, 1.6, 3.0, 0.0, 1.0]) == [0, -1, 0, 0, 0], "a short is stopped at +3 and does not re-enter at once")
    check(run_with_z([-1.6, 0.0, -1.6]) == [1, 0, 1], "the day of an exit has no new position, the next day can")
    check(run_with_z([nan, nan, -2.0, nan, nan, 0.0]) == [0, 0, 1, 1, 1, 0], "a missing z holds the position")
    check(run_with_z([2.0, 0.5, 2.0]) == [-1, -1, -1] and run_with_z([-0.5, 2.0]) == [0, -1], "armed from the start, a short opens at +2 and is held while z stays above zero")
    check(run_with_z([-2.0, -1.8], entry=2.0, stop=3.0) == [1, 1] and run_with_z([-1.9], entry=2.0, stop=3.0) == [0], "the entry threshold is a parameter")
    check(run_with_z([-1.6, -2.5, -2.0], entry=1.5, stop=2.4) == [1, 0, 0], "the stop threshold is a parameter")
    # on a real price path the signal is a position series that changes sign only through zero
    c = _walk(400, 3)
    sg = sig_reversion(c, 20)
    check(set(np.unique(sg).tolist()) <= {-1, 0, 1} and np.all(sg[:19] == 0) and len(np.unique(sg)) == 3, "positions of a random walk %r" % (np.unique(sg),))
    check(np.all(np.abs(np.diff(sg)) <= 1), "a position never flips from long to short in one day")
    # the sleeve: with the sieve's own signal the loop gives exactly the sieve's own result
    days = np.arange(18000, 18000 + 700, dtype="int64")
    uni = {"A": S.Series("A", days, _walk(700, 1)), "B": S.Series("B", days[100:], _walk(600, 2)), "C": S.Series("C", days, _walk(700, 3))}
    books = books_for(uni)
    ref = S.sleeve(uni, books, "TSMOM", 60, 1.0)
    mine = sleeve_with(uni, books, lambda s: S.sig_tsmom(s.close, 60), 1.0)
    check(all(np.array_equal(ref[k], mine[k]) for k in ("day", "pnl", "expo", "flip", "nmk")), "sleeve_with equals the sieve's sleeve for TSMOM")
    ref2 = S.sleeve(uni, books, "DONCHIAN", 20, 2.0)
    mine2 = sleeve_with(uni, books, lambda s: S.sig_donchian(s.close, 20), 2.0)
    check(all(np.array_equal(ref2[k], mine2[k]) for k in ("day", "pnl", "expo", "flip", "nmk")), "sleeve_with equals the sieve's sleeve for DONCHIAN at x2")
    check(len(sleeve_with({}, {}, lambda s: s, 1.0)["day"]) == 0, "an empty universe")
    rv = sleeve_rev(uni, books, 20, 1.0)
    check(len(rv["day"]) == 700 and float(rv["expo"].sum()) > 0 and float(np.abs(rv["pnl"]).sum()) > 0, "the reversion sleeve holds positions")
    zero = sleeve_rev(uni, books, 20, 0.0)
    check(float(zero["pnl"].sum()) != float(rv["pnl"].sum()), "the spread multiplier changes the result")
    # the control: a world with a strong planted reversion is passed, a random walk is not, and the gross Sharpe grows with the planted size
    cdays = np.arange(S.to_day("2008-01-01"), S.to_day("2012-12-31") + 1, dtype="int64")
    cdays = cdays[((cdays + 3) % 7) < 5]
    wins = [("w%d" % i, int(cdays[0] + i * 250), int(cdays[0] + i * 250 + 700)) for i in range(0, 5)]
    r0 = control_row(0.0, (1, 2), wins, cdays, n_markets=6)
    r4 = control_row(4.0, (1, 2), wins, cdays, n_markets=6)
    check(r0["passes"] == 0 and r4["passes"] == 2, "control passes: null %r planted %r" % (r0, r4))
    check(r4["gross_sharpe"] is not None and r4["gross_sharpe"] > 1.0 and (r0["gross_sharpe"] is None or r0["gross_sharpe"] < 0.6), "gross Sharpe of planted %r vs null %r" % (r4["gross_sharpe"], r0["gross_sharpe"]))
    r1 = control_row(1.0, (1, 2), wins, cdays, n_markets=6)
    check(r0["gross_sharpe"] < r1["gross_sharpe"] < r4["gross_sharpe"], "gross Sharpe grows with the planted size %r %r %r" % (r0["gross_sharpe"], r1["gross_sharpe"], r4["gross_sharpe"]))
    check(np.array_equal(synth_returns_rev(50, 7, 1.0), synth_returns_rev(50, 7, 1.0)) and not np.array_equal(synth_returns_rev(50, 7, 1.0), synth_returns_rev(50, 8, 1.0)) and np.array_equal(synth_returns_rev(50, 7, 0.0), SIGMA_D * np.random.default_rng(7).normal(0.0, 1.0, 50)), "synthetic returns: seeded, and the null world is plain noise")
    # the analysis on the small synthetic world and its judgement
    an = analyse_rev({"USDJPY": S.Series("USDJPY", cdays, 100 * np.exp(np.cumsum(synth_returns_rev(len(cdays), 5, 4.0)))), "BRENT": S.Series("BRENT", cdays, 100 * np.exp(np.cumsum(synth_returns_rev(len(cdays), 6, 0.0))))},
                     {"USDJPY": {"hs": np.full(len(cdays), 1e-4), "cl": np.zeros(len(cdays)), "cs": np.zeros(len(cdays))}, "BRENT": {"hs": np.full(len(cdays), 1e-4), "cl": np.zeros(len(cdays)), "cs": np.zeros(len(cdays))}}, wins)
    check(an["n_markets"] == {"all": 2, "legs9": 1} and sorted(an["cells"]) == ["all", "legs9"] and sorted(an["cells"]["all"]) == [1.0, 2.0, 3.0], "analysis shape %r" % (an["n_markets"],))
    check(set(an["cells"]["all"][1.0]) == set(VARIANTS_REV) and "ours" in an["cells"]["all"][1.0][VARIANTS_REV[0]] and "median_share" in an["family"]["all"][1.0], "analysis cells")
    jg = judge(an)
    check(set(jg) == {"none_passes", "shares", "shares_ok", "ours", "ours_negative", "ours_ok"} and len(jg["shares"]) == 3, "judge keys")
    stub = {"cells": {"all": {1.0: {v: {"sum": {"passes": False, "share_pos": 0.1}, "ours": {"ratio": -0.5}} for v in VARIANTS_REV}}}}
    check(judge(stub) == dict(none_passes=True, shares=[0.1, 0.1, 0.1], shares_ok=True, ours=[-0.5, -0.5, -0.5], ours_negative=3, ours_ok=True), "judge on a clean case")
    stub["cells"]["all"][1.0][VARIANTS_REV[0]]["sum"] = {"passes": True, "share_pos": 0.15}
    stub["cells"]["all"][1.0][VARIANTS_REV[1]]["sum"] = {"passes": False, "share_pos": 0.16}
    stub["cells"]["all"][1.0][VARIANTS_REV[1]]["ours"] = {"ratio": 0.2}
    stub["cells"]["all"][1.0][VARIANTS_REV[2]]["ours"] = None
    j2 = judge(stub)
    check(j2["none_passes"] is False and j2["shares_ok"] is False and j2["ours_negative"] == 1 and j2["ours_ok"] is False and j2["ours"] == [-0.5, 0.2, None], "judge on a broken case %r" % (j2,))
    txt = render(an, wins, [dict(edge=0.0, seeds=8, gross_sharpe=0.1, passes=0, median_share=0.4)], "now")
    check("ПРОИСХОЖДЕНИЕ:" in txt.split("\n")[1] and "рынков в наборе 'все': 2, 'девять ног сетки': 1" in txt and "REV5 " in txt and "REV60" in txt, "render header")
    check("4. ПРОВЕРКА ПРЕДСКАЗАНИЯ predict_1011q" in txt and "5. КОНТРОЛЬ" in txt and "сито ПРОПУСКАЕТ семейство в сидах из 8" in txt, "render sections")
    check("контроль не прогонялся" in render(an, wins, None, "now"), "render without a control")
    check(_f(None) == "-" and _f(float("nan")) == "-" and _f(float("inf")) == "inf" and _f(0.123, "%.1f") == "0.1" and _f(-0.0) == "0.00", "_f formats")
    # ---- strengthened after the strict mutants of 11.10 (hand-computed expectations for what the first self-test left open) ----
    # the state machine at its exact thresholds: re-arming needs |z| strictly below the entry, a short is closed at exactly zero
    check(run_with_z([0.0, -1.6, -3.1, -1.5, -1.0, -1.6]) == [0, 1, 0, 0, 0, 1], "after a stop |z| = 1.5 exactly does not re-arm, -1.0 does")
    check(run_with_z([0.0, 1.6, 0.0, 0.0]) == [0, -1, 0, 0], "a short is closed at z = 0 exactly")
    check(run_with_z([0.0, -1.6, 0.0, 0.0]) == [0, 1, 0, 0], "a long is closed at z = 0 exactly")
    # the empty sleeve has five empty arrays
    emp = sleeve_with({}, {}, lambda s: s, 1.0)
    check(all(len(emp[k]) == 0 for k in ("day", "pnl", "expo", "flip", "nmk")) and emp["day"].dtype == np.int64, "an empty universe gives five empty arrays")
    # the registered numbers of the generator: the AR component has the stationary sd 3 x edge x sigma and the half-life of ten days
    n_s, edge_s = 40000, 1.0
    r_s = synth_returns_rev(n_s, 11, edge_s)
    dx = r_s[1:] - SIGMA_D * np.random.default_rng(11).normal(0.0, 1.0, n_s)[1:]
    phi_s = 0.5 ** (1.0 / HALF_LIFE_X)
    sx_s = 3.0 * edge_s * SIGMA_D
    check(abs(float(np.std(dx)) / math.sqrt(2.0 * sx_s * sx_s * (1.0 - phi_s)) - 1.0) < 0.05, "sd of the increments of the planted component: %.5f" % float(np.std(dx)))
    check(abs(float(np.corrcoef(dx[:-1], dx[1:])[0, 1]) + (1.0 - phi_s) / 2.0) < 0.02, "lag-one autocorrelation of the increments of an AR(1): -(1 - phi) / 2")
    check(abs(float(np.var(np.cumsum(dx))) / (sx_s * sx_s) - 1.0) < 0.3, "the planted level is stationary with sd 3 x edge x sigma")
    uni_s = synth_universe_rev(3, np.arange(1000, 1400, dtype="int64"), 5, 1.0)
    check(sorted(uni_s) == ["SYN00", "SYN01", "SYN02"] and np.allclose(uni_s["SYN01"].close, 100.0 * np.exp(np.cumsum(synth_returns_rev(400, 5001, 1.0)))) and np.array_equal(uni_s["SYN02"].day, np.arange(1000, 1400)), "market i of the control world is seeded seed * 1000 + i")
    check(abs(float(books_for(uni_s)["SYN00"]["hs"][0]) - 1.0e-4) < 1e-18 and not books_for(uni_s)["SYN00"]["cl"].any(), "the default half-spread of the control is 1 pip of price, no carry")
    check(dflt587(control_row) == dict(n_markets=20, half_spread=1.0e-4, mult=1.0) and CONTROL_SEEDS == tuple(range(1, 9)) and CONTROL_EDGES == (0.0, 0.1, 0.2, 0.3, 0.5, 1.0, 2.0), "the registered control settings")
    # the gross Sharpe by hand: the days a position is held, spread multiplier zero, 252 days a year
    gs = gross_sharpe_rev(synth_universe_rev(1, np.arange(1000, 1060, dtype="int64"), 5, 1.0))
    check(gs is None, "fewer than 50 days with a position give no Sharpe")
    uni_g = synth_universe_rev(6, np.arange(S.to_day("2008-01-01"), S.to_day("2012-12-31") + 1, dtype="int64"), 3, 4.0)
    res_g = sleeve_rev(uni_g, books_for(uni_g), 20, 0.0)
    pg = res_g["pnl"][res_g["expo"] > 0]
    check(abs(gross_sharpe_rev(uni_g) - float(np.mean(pg) / np.std(pg) * math.sqrt(252.0))) < 1e-12 and (res_g["expo"] <= 0).any(), "gross Sharpe: mean / sd of the held days x sqrt(252)")
    # the control row follows its documented route: gross Sharpe from the universe of the seed, the family verdict at multiplier one
    cd_ = np.arange(S.to_day("2008-01-01"), S.to_day("2012-12-31") + 1, dtype="int64")
    cd_ = cd_[((cd_ + 3) % 7) < 5]
    w_ = [("w%d" % i, int(cd_[0] + i * 250), int(cd_[0] + i * 250 + 700)) for i in range(0, 5)]
    row_ = control_row(4.0, (1, 2), w_, cd_, n_markets=6)
    shares_, sh_, passes_ = [], [], 0
    for sd_ in (1, 2):
        u_ = synth_universe_rev(6, cd_, sd_, 4.0)
        sh_.append(gross_sharpe_rev(u_))
        fv_ = S.family_verdict([S.variant_summary(sleeve_rev(u_, books_for(u_), v[1], 1.0), w_) for v in VARIANTS_REV])
        passes_ += 1 if fv_["passes"] else 0
        shares_.append(fv_["median_share"])
    check(row_["passes"] == passes_ and abs(row_["median_share"] - statistics.median(shares_)) < 1e-12 and abs(row_["gross_sharpe"] - statistics.median(sh_)) < 1e-12 and row_["seeds"] == 2 and row_["edge"] == 4.0, "control_row by hand: %r" % (row_,))
    # the analysis on a world that covers the middle epoch and our window: the windows are the sieve's own, the no-swap family uses multiplier one
    days_l = np.arange(S.to_day("2014-06-02"), S.to_day("2026-07-31") + 1, dtype="int64")
    days_l = days_l[((days_l + 3) % 7) < 5]
    uni_l = {"USDJPY": S.Series("USDJPY", days_l, 100.0 * np.exp(np.cumsum(synth_returns_rev(len(days_l), 21, 3.0)))), "BRENT": S.Series("BRENT", days_l, 100.0 * np.exp(np.cumsum(synth_returns_rev(len(days_l), 22, 0.0))))}
    books_l = books_for(uni_l, half_spread=2.0e-3)
    an_l = analyse_rev(uni_l, books_l, w_)
    check(an_l["cells"]["all"][1.0][VARIANTS_REV[0]]["sum"] != an_l["cells"]["all"][2.0][VARIANTS_REV[0]]["sum"], "the spread multipliers of the test world give different cells (otherwise the row checks below prove nothing)")
    c1 = an_l["cells"]["all"][1.0][VARIANTS_REV[0]]
    check(c1["ours"] is not None and c1["mid"] is not None, "our window and the middle epoch are measured on a world that covers them")
    res_l = sleeve_rev(uni_l, books_l, VARIANTS_REV[0][1], 1.0)
    check(c1["ours"] == S.window_stats(res_l, S.to_day(S.OURS_WINDOW[0]), S.to_day(S.OURS_WINDOW[1])) and c1["mid"] == S.window_stats(res_l, S.to_day(S.MID_WINDOW[0]), S.to_day(S.MID_WINDOW[1])), "ours / mid are the sieve's window statistics of the sleeve at multiplier one")
    off_l = {n: dict(b, cl=np.zeros(len(b["cl"])), cs=np.zeros(len(b["cs"]))) for n, b in books_l.items()}
    check(an_l["family_noswap"]["all"] == S.family_verdict([S.variant_summary(sleeve_rev(uni_l, off_l, v[1], 1.0), w_) for v in VARIANTS_REV]), "the no-swap family: carry off, spread multiplier one")
    # judge at its boundaries: zero is not negative, the share 0.15 is allowed, two negative variants are enough, one is not
    def stub_j(shares, ratios, passes=(False, False, False)):
        return {"cells": {"all": {1.0: {v: {"sum": {"passes": passes[i], "share_pos": shares[i]}, "ours": ({"ratio": ratios[i]} if ratios[i] is not None else None)} for i, v in enumerate(VARIANTS_REV)}}}}
    check(judge(stub_j([0.15, 0.15, 0.15], [-1.0, -1.0, 0.0]))["shares_ok"] is True and judge(stub_j([0.15, 0.15, 0.15], [-1.0, -1.0, 0.0]))["ours_negative"] == 2 and judge(stub_j([0.15, 0.15, 0.15], [-1.0, -1.0, 0.0]))["ours_ok"] is True, "two negative ratios and a zero")
    check(judge(stub_j([0.1, 0.1, 0.1], [-1.0, 0.0, 0.0]))["ours_negative"] == 1 and judge(stub_j([0.1, 0.1, 0.1], [-1.0, 0.0, 0.0]))["ours_ok"] is False and judge(stub_j([0.1, 0.1, None], [-1.0, -1.0, -1.0]))["shares_ok"] is False, "zero is not negative, one negative variant is not enough, a missing share is not ok")
    # the report: the table rows are the cells at multiplier one, the family rows follow the multipliers, section 3 shows our and middle windows
    txt_l = render(an_l, w_, None, "now")
    for v in VARIANTS_REV:
        cs_ = an_l["cells"]["all"][1.0][v]
        wm_ = ("%s (%d)" % (_f(100.0 * cs_["sum"]["worst_mean"], "%+.2f") + "%", cs_["sum"]["worst_n"])) if cs_["sum"]["worst_mean"] is not None else "- (0)"
        check(("   REV%-4d %9d из %d  %26s  %17s  %36s" % (v[1], cs_["sum"]["usable"], cs_["sum"]["n_windows"], _f(cs_["sum"]["share_pos"]), _f(cs_["sum"]["median_ratio"]), wm_)) in txt_l, "section 1 row of REV%d with its worst-month column" % v[1])
        for key_, lab_ in (("ours", "наша"), ("mid", "средн")):
            st_ = cs_[key_]
            if st_ is not None:
                check(("   REV%-4d %-6s %+9.2f%% %6.2f%% %9s  %9.0f" % (v[1], lab_, 100.0 * st_["income_yr"], 100.0 * st_["floor"], _f(st_["ratio"]), st_["flips_yr"])) in txt_l, "section 3 row of REV%d %s" % (v[1], lab_))
    for mult_ in S.COST_MULTS:
        fv_ = an_l["family"]["all"][mult_]
        check(("   x%-8g %21s  %32s  %16s  %s" % (mult_, _f(fv_["median_share"]), _f(100.0 * fv_["median_worst"], "%+.2f") + "%" if fv_["median_worst"] is not None else "-", "%d из %d" % (fv_["n_pass"], fv_["n"]), "ДА" if fv_["passes"] else "нет")) in txt_l, "section 2 row x%g" % mult_)
    fn_ = an_l["family_noswap"]["all"]
    check(("   без свопа %21s  %32s  %16s  %s" % (_f(fn_["median_share"]), _f(100.0 * fn_["median_worst"], "%+.2f") + "%" if fn_["median_worst"] is not None else "-", "%d из %d" % (fn_["n_pass"], fn_["n"]), "ДА" if fn_["passes"] else "нет")) in txt_l, "section 2 no-swap row")
    # run(): writes the text to the given path, or nothing
    import tempfile
    with tempfile.TemporaryDirectory() as tmp_r:
        pth = os.path.join(tmp_r, "r.txt")
        txt_run, an_run = run(write=True, universe=uni_l, books=books_l, windows=w_, control=None, out_path=pth)
        check(os.path.exists(pth) and io.open(pth, encoding="utf-8", newline="").read() == txt_run and "\r" not in txt_run, "run writes the report with LF line ends")
        pth2 = os.path.join(tmp_r, "r2.txt")
        run(write=False, universe=uni_l, books=books_l, windows=w_, control=None, out_path=pth2)
        check(not os.path.exists(pth2), "run(write=False) writes nothing")
        check(an_run["n_markets"] == {"all": 2, "legs9": 1}, "run returns the analysis")
    # ---- the independent reader (11.10 night): the sd convention, the stop that cannot fire, the counts, the ladder of costs, independent seeds ----
    z5 = zscores(np.exp(np.array([0.0, 0.0, 0.0, 0.0, 1.0])), 5)
    z5s = zscores(np.exp(np.array([0.0, 0.0, 0.0, 0.0, 1.0])), 5, 1)
    check(abs(z5[-1] - 2.0) < 1e-12 and abs(z5s[-1] - 4.0 / math.sqrt(5.0)) < 1e-12 and abs(max_abs_z(5) - 2.0) < 1e-12 and abs(max_abs_z(5, 1) - 4.0 / math.sqrt(5.0)) < 1e-12 and abs(max_abs_z(20) - math.sqrt(19.0)) < 1e-12, "the largest |z| of a window of N closes is sqrt(N - 1) with the population sd, (N - 1) / sqrt(N) with the sample sd: %r %r" % (z5[-1], z5s[-1]))
    rng_z = np.random.RandomState(3)
    zmax = max(float(np.nanmax(np.abs(zscores(np.exp(rng_z.randn(300) * 5.0), 5)))) for _ in range(20))
    check(zmax <= 2.0 + 1e-9 and zmax > 1.8, "no window of five closes ever reaches |z| = 3: the largest of 6000 is %.4f" % zmax)

    def run_counts(zs, entry=1.5, stop=3.0):
        cnt_ = {"entries": 0, "stops": 0}
        globals()["zscores"] = lambda c, N, ddof=0: np.array(zs, dtype=float)
        try:
            sig_reversion(np.ones(len(zs)), 5, entry, stop, counts=cnt_)
        finally:
            globals()["zscores"] = real_z
        return cnt_
    check(run_counts([0.0, -1.6, -3.1, -1.0, -1.6, 1.0]) == {"entries": 2, "stops": 1} and run_counts([0.0, 1.6, 3.0, 0.0]) == {"entries": 1, "stops": 1} and run_counts([0.0, 0.5, -0.5]) == {"entries": 0, "stops": 0} and run_counts([nan, -1.6, 0.0, 1.6, 0.0]) == {"entries": 2, "stops": 0}, "entries and stops of the state machine by hand")
    check(run_counts([0.0, -1.6, -1.7, 0.0, -1.6, -3.0, -1.0]) == {"entries": 2, "stops": 1} and run_counts([0.0, -1.6, -2.9], stop=2.9) == {"entries": 1, "stops": 1}, "a held position is not a new entry; the stop threshold is inclusive")
    ev_u = events_rev(uni)
    hand = {}
    for N_ in (5, 20, 60):
        c_ = {"entries": 0, "stops": 0}
        for s_ in uni.values():
            sig_reversion(s_.close, N_, counts=c_)
        hand[N_] = c_
    check(ev_u == hand and ev_u[5]["stops"] == 0 and ev_u[5]["entries"] > 0 and ev_u[20]["entries"] > 0 and events_rev(uni, 1)[5]["stops"] == 0 and sorted(ev_u) == [5, 20, 60], "events_rev follows the signal: REV5 enters and never stops: %r" % (ev_u,))
    check(np.array_equal(sig_reversion(uni["A"].close, 20, counts={"entries": 0, "stops": 0}), sig_reversion(uni["A"].close, 20)), "counting does not change the positions")
    # the sample sd: another signal, the same machine; the deviation of 1 sample at ddof = 1 is larger
    check(not np.array_equal(sig_reversion(uni["A"].close, 5), sig_reversion(uni["A"].close, 5, ddof=1)) and np.array_equal(sig_reversion(uni["A"].close, 5), sig_reversion(uni["A"].close, 5, ddof=0)), "the sample sd changes the signal of REV5")
    check(sleeve_rev(uni, books, 5, 1.0, 1)["pnl"].tolist() != sleeve_rev(uni, books, 5, 1.0)["pnl"].tolist() and sleeve_rev(uni, books, 20, 1.0, 0)["pnl"].tolist() == sleeve_rev(uni, books, 20, 1.0)["pnl"].tolist(), "ddof reaches the sleeve")
    # the Sharpe on the held days, by hand
    res_h = {"expo": np.concatenate([np.ones(60), np.zeros(10)]), "pnl": np.concatenate([np.arange(60.0), np.full(10, 99.0)])}
    check(abs(sharpe_held(res_h) - float(np.mean(np.arange(60.0)) / np.std(np.arange(60.0)) * math.sqrt(252.0))) < 1e-12 and sharpe_held({"expo": np.ones(49), "pnl": np.arange(49.0)}) is None and sharpe_held({"expo": np.ones(60), "pnl": np.ones(60)}) is None, "the Sharpe of the held days: mean over sd times sqrt(252); under 50 days or flat: None")
    # the ladder: a planted world with a real half-spread and no swap: gross above the spread-only Sharpe, which equals the net one (no swap); the late fill moves the gross
    uni_ld = synth_universe_rev(6, np.arange(S.to_day("2008-01-01"), S.to_day("2012-12-31") + 1, dtype="int64"), 3, 4.0)
    books_ld = books_for(uni_ld, half_spread=2.0e-3)
    ld = cost_ladder(uni_ld, books_ld)
    check(sorted(ld) == [5, 20, 60] and all(ld[N_]["gross"] > ld[N_]["spread"] for N_ in ld) and all(abs(ld[N_]["spread"] - ld[N_]["net"]) < 1e-12 for N_ in ld) and abs(ld[20]["gross"] - gross_sharpe_rev(uni_ld)) < 1e-12, "the ladder: gross above spread-only, spread-only equal to net when the book carries no swap, gross equal to the old gross probe: %r" % (ld,))
    check(abs(ld[20]["gross"] - sharpe_held(sleeve_rev(uni_ld, {n: dict(b, hs=b["hs"]) for n, b in books_ld.items()}, 20, 0.0))) < 1e-12 and abs(ld[20]["spread"] - sharpe_held(sleeve_rev(uni_ld, books_ld, 20, 1.0))) < 1e-12 and ld[20]["delay"] != ld[20]["gross"] and ld[20]["delay"] < ld[20]["gross"], "ladder entries follow the sleeves; a fill one day later costs the planted reversion Sharpe: %r" % (ld[20],))
    books_sw = {n: dict(b, cl=np.full(len(b["cl"]), -2.0e-4), cs=np.full(len(b["cs"]), -2.0e-4)) for n, b in books_ld.items()}    # credit-positive: a NEGATIVE rate is charged
    ld_sw = cost_ladder(uni_ld, books_sw)
    check(all(ld_sw[N_]["net"] < ld_sw[N_]["spread"] for N_ in ld_sw) and all(abs(ld_sw[N_]["gross"] - ld[N_]["gross"]) < 1e-12 and abs(ld_sw[N_]["spread"] - ld[N_]["spread"]) < 1e-12 for N_ in ld_sw), "swap lowers only the net Sharpe; gross and spread-only are swap-free")
    # independent seeds per row
    cs0, cs1, cs2 = control_seeds(0), control_seeds(1), control_seeds(6)
    check(cs0 == tuple(range(1001, 1041)) and cs1 == tuple(range(2001, 2041)) and cs2 == tuple(range(7001, 7041)) and not (set(cs0) & set(cs1)) and len(cs0) == CONTROL_FRESH == 40 and control_seeds(2, 5) == (3001, 3002, 3003, 3004, 3005), "the seeds of the rows never overlap")
    # the report: sections 6-8 follow the extra data, the control line says how many seeds and how many false passes
    an_x = analyse_rev(uni_l, books_l, w_)
    legs_x = {n: v for n, v in uni_l.items() if S.base_name(n) in S.LEGS9}
    extra_x = dict(alt=analyse_rev(uni_l, books_l, w_, ddof=1), events=events_rev(uni_l), ladder={"all": cost_ladder(uni_l, books_l), "legs9": cost_ladder(legs_x, {n: books_l[n] for n in legs_x})})
    ctl_x = [dict(edge=0.0, seeds=40, gross_sharpe=0.0, passes=3, median_share=0.4), dict(edge=0.5, seeds=40, gross_sharpe=1.3, passes=37, median_share=0.9)]
    txt_x = render(an_x, w_, ctl_x, "now", extra=extra_x)
    ev_x = extra_x["events"]
    check(("   REV%-4d %7d %7d %17.2f  %s" % (5, ev_x[5]["entries"], ev_x[5]["stops"], 2.0, "НЕТ: стоп не может сработать, у этого варианта стопа нет")) in txt_x and ("   REV%-4d %7d %7d %17.2f  %s" % (60, ev_x[60]["entries"], ev_x[60]["stops"], math.sqrt(59.0), "да")) in txt_x, "section 6 rows")
    check("6. ВХОДЫ И СТОПЫ" in txt_x and "7. СТАНДАРТНОЕ ОТКЛОНЕНИЕ: запись его не называла; с ВЫБОРОЧНЫМ (N - 1) наибольший |z| окна из 5 закрытий равен 1.79, а не 2.00" in txt_x and "8. ЛЕСТНИЦА ИЗДЕРЖЕК" in txt_x and "предсказание (а) при выборочном" in txt_x, "sections 6, 7, 8")
    ja_x = judge(extra_x["alt"])
    check(("отрицательных %d" % ja_x["ours_negative"]) in txt_x and ("ни один вариант не проходит - %s" % ("СБЫЛОСЬ" if ja_x["none_passes"] else "МИМО")) in txt_x, "the prediction is re-scored on the sample-sd analysis")
    ld_all = extra_x["ladder"]["all"][20]
    check(("   %-12s REV%-4d %7s  %12s  %12s  %25s" % ("все рынки", 20, _f(ld_all["gross"]), _f(ld_all["spread"]), _f(ld_all["net"]), _f(ld_all["delay"]))) in txt_x and "ГРАНИЦА КОРПУСА: книга свопа сита несёт наценку Робо" in txt_x, "ladder rows")
    rows_c = [dict(edge=0.0, seeds=40, gross_sharpe=0.0, passes=3, median_share=0.4), dict(edge=0.5, seeds=40, gross_sharpe=0.9, passes=20, median_share=0.6), dict(edge=1.0, seeds=40, gross_sharpe=1.8, passes=36, median_share=0.9), dict(edge=0.2, seeds=40, gross_sharpe=0.4, passes=19, median_share=0.5)]
    check(control_reading(rows_c) == (0.9, 1.8) and control_reading(rows_c[:1]) == (None, None) and control_reading([dict(edge=0.0, seeds=40, gross_sharpe=0.1, passes=20, median_share=0.5)]) == (0.1, None) and control_reading([dict(edge=0.3, seeds=40, gross_sharpe=0.7, passes=36, median_share=0.9)]) == (0.7, 0.7) and control_reading([dict(edge=0.3, seeds=0, gross_sharpe=0.7, passes=0, median_share=0.9)]) == (None, None), "the control reading: first row by rising EDGE at half and at nine tenths; a row with no seeds counts for nothing: %r" % (control_reading(rows_c),))
    txt_c = render(an_x, w_, rows_c, "now")
    check("ложных проходов при EDGE 0: 3 из 40 (8%, интервал 95% 3-20%); сито пропускает семейство в половине сидов начиная с валового Шарпа 0.90, в девяти из десяти - где-то между 0.90 (20 из 40 = 50%, интервал 95% 35-65%) и 1.80" in txt_c and "не достигнуто" in render(an_x, w_, rows_c[:1], "now"), "the numbers of the control line come from the rows; a row set that never gets there says so")
    check("0.5 в половине сидов и от 1.3" not in txt_c, "no typed reading is left in the report")
    check("семена: 40 на строку (диапазоны семян в файле не записаны (старый файл, записанные восемь семян вложены между строками)); ложных проходов при EDGE 0: 3 из 40" in txt_x and "вложены между строками" in render(an_x, w_, [dict(edge=0.0, seeds=8, gross_sharpe=0.0, passes=1, median_share=0.4)], "now") and "строки EDGE 0 нет" in render(an_x, w_, [dict(edge=0.5, seeds=8, gross_sharpe=1.0, passes=7, median_share=0.9)], "now"), "the control line")
    check("6. ВХОДЫ И СТОПЫ" not in render(an_x, w_, None, "now"), "without extra the old report is unchanged")
    # ---- survivors of the strict mutants (mut587a4): the delayed-fill row carries no cost at all; section 7 prints the rows of the multiplier x1; run() passes the sample-sd analysis on ----
    ld_big = cost_ladder(uni_ld, books_for(uni_ld, half_spread=0.1))
    check(all(ld_big[N_]["spread"] < 0.0 and ld_big[N_]["net"] < 0.0 for N_ in ld_big) and all(ld_big[N_]["delay"] > ld_big[N_]["spread"] for N_ in ld_big) and ld_big[20]["delay"] > 0.0, "with a 10%% half-spread every row with a cost is negative; the delayed GROSS row stays cost-free: %r" % (ld_big,))
    cell_fake = lambda sp, med, wm, ps, rt: {"sum": dict(share_pos=sp, median_ratio=med, worst_mean=wm, passes=ps), "ours": dict(ratio=rt)}
    alt_fake = {"cells": {"all": {1.0: {VARIANTS_REV[0]: cell_fake(0.11, -0.22, -0.0033, False, 0.44), VARIANTS_REV[1]: cell_fake(0.12, -0.23, -0.0044, False, -0.45), VARIANTS_REV[2]: cell_fake(0.13, -0.24, -0.0055, True, 0.46)},
                                   2.0: {VARIANTS_REV[0]: cell_fake(0.91, 0.92, -0.0991, True, 0.99), VARIANTS_REV[1]: cell_fake(0.92, 0.93, -0.0992, True, 0.98), VARIANTS_REV[2]: cell_fake(0.93, 0.94, -0.0993, True, 0.97)}}}}
    ev_fake = {5: dict(entries=100, stops=0), 20: dict(entries=40, stops=3), 60: dict(entries=20, stops=4)}
    ld_fake = {u_: {5: dict(gross=0.5, spread=0.4, net=0.1, delay=0.3), 20: dict(gross=0.2, spread=0.1, net=-0.1, delay=0.15), 60: dict(gross=None, spread=0.05, net=-0.2, delay=0.1)} for u_ in ("all", "legs9")}
    txt_f = render(an_x, w_, None, "now", extra=dict(alt=alt_fake, events=ev_fake, ladder=ld_fake))
    rows_f = [ln.split() for ln in txt_f.split("\n")]
    i7 = next(i_ for i_, r_ in enumerate(rows_f) if r_[:2] == ["7.", "СТАНДАРТНОЕ"])
    r7 = {r_[0]: r_ for r_ in rows_f[i7 + 2:i7 + 5]}
    check(r7["REV5"] == ["REV5", "0.11", "-0.22", "-0.33%", "0.44", "нет"] and r7["REV20"] == ["REV20", "0.12", "-0.23", "-0.44%", "-0.45", "нет"] and r7["REV60"] == ["REV60", "0.13", "-0.24", "-0.55%", "0.46", "да"], "section 7 rows are those of x1, one per variant: %r" % (r7,))
    i6 = next(i_ for i_, r_ in enumerate(rows_f) if r_[:2] == ["6.", "ВХОДЫ"])
    r6 = {r_[0]: r_ for r_ in rows_f[i6 + 2:i6 + 5]}
    check(r6["REV5"][:4] == ["REV5", "100", "0", "2.00"] and r6["REV5"][4] == "НЕТ:" and r6["REV20"][:4] == ["REV20", "40", "3", "4.36"] and r6["REV20"][-1] == "да" and r6["REV60"][:4] == ["REV60", "20", "4", "7.68"], "section 6 rows: entries, stops, largest |z|, reachable: %r" % (r6,))
    i8 = next(i_ for i_, r_ in enumerate(rows_f) if r_[:2] == ["8.", "ЛЕСТНИЦА"])
    r8 = [r_ for r_ in rows_f[i8 + 2:i8 + 9] if r_ and r_[0] in ("все", "девять")]
    check(len(r8) == 6 and r8[0][:2] == ["все", "рынки"] and r8[0][2:] == ["REV5", "0.50", "0.40", "0.10", "0.30"] and r8[2][2:] == ["REV60", "-", "0.05", "-0.20", "0.10"] and r8[3][:2] == ["девять", "ног"], "section 8 rows: a missing Sharpe prints a dash: %r" % (r8,))
    txt_run, _an_run = run(write=False, universe=uni_l, books=books_l, windows=w_, control=None)
    alt_run = analyse_rev(uni_l, books_l, w_, ddof=1)
    rows_run = [ln.split() for ln in txt_run.split("\n")]
    j7 = next(i_ for i_, r_ in enumerate(rows_run) if r_[:2] == ["7.", "СТАНДАРТНОЕ"])
    got7 = {r_[0]: r_ for r_ in rows_run[j7 + 2:j7 + 5]}
    for v_ in VARIANTS_REV:
        c_ = alt_run["cells"]["all"][1.0][v_]["sum"]
        o_ = alt_run["cells"]["all"][1.0][v_]["ours"]
        exp_ = [_f(c_["share_pos"]), _f(c_["median_ratio"]), (_f(100.0 * c_["worst_mean"], "%+.2f") + "%") if c_["worst_mean"] is not None else "-", _f(o_["ratio"]) if o_ is not None else "-"]
        check(got7["REV%d" % v_[1]][1:5] == exp_, "run() prints the sample-sd analysis (ddof = 1) in section 7: %r vs %r" % (got7["REV%d" % v_[1]], exp_))
    check("6. ВХОДЫ И СТОПЫ" in txt_run and "8. ЛЕСТНИЦА ИЗДЕРЖЕК" in txt_run, "run() carries sections 6-8")
    # ---- round 3 of the reader (12.10): the holes of the tests, pinned ----
    check(shift_one_day(np.array([0, 1, 1, 0, -1])).tolist() == [0, 0, 1, 1, 0] and shift_one_day(np.array([1])).tolist() == [0], "the one-day shift: s'[i] = s[i - 1], the first day flat")
    sg_s = sig_reversion(uni_ld["SYN00"].close, 20)
    bk_s = {"SYN00": books_for(uni_ld, 0.0)["SYN00"]}
    one_d = sharpe_held(sleeve_with({"SYN00": uni_ld["SYN00"]}, bk_s, lambda s: shift_one_day(sig_reversion(s.close, 20)), 0.0))
    two_d = sharpe_held(sleeve_with({"SYN00": uni_ld["SYN00"]}, bk_s, lambda s: np.concatenate((np.zeros(2, dtype=sg_s.dtype), sg_s[:-2])), 0.0))
    check(one_d is not None and two_d is not None and one_d != two_d, "a delay of one day and a delay of two days are different numbers")
    # the control table: row k on its own seeds, a recording stub sees them; the days of the control are the weekdays
    seen_c = []
    rows_s = control_table(["w"], np.array([1, 2, 3]), n=3, runner=lambda e, s, wi, da: seen_c.append((e, tuple(s))) or dict(edge=e, seeds=len(s), seed_first=min(s), seed_last=max(s), gross_sharpe=0.0, passes=0, median_share=0.0))
    check(seen_c == [(0.0, (1001, 1002, 1003)), (0.1, (2001, 2002, 2003)), (0.2, (3001, 3002, 3003)), (0.3, (4001, 4002, 4003)), (0.5, (5001, 5002, 5003)), (1.0, (6001, 6002, 6003)), (2.0, (7001, 7002, 7003))] and len(rows_s) == 7, "each row of the control takes its own seeds: %r" % (seen_c,))
    check(seeds_independent(rows_s) is True and seeds_independent([dict(seed_first=1, seed_last=40), dict(seed_first=40, seed_last=79)]) is False and seeds_independent([dict(seed_first=1, seed_last=8), dict(seed_first=1, seed_last=8)]) is False
          and seeds_independent([dict(edge=0.0, seeds=8)]) is None and seeds_independent([]) is None, "independent seed ranges are told from nested ones; an old file says nothing")
    cd_s = control_days()
    set_s = set(cd_s.tolist())
    check(int(cd_s[0]) == S.to_day("2008-01-02") and int(cd_s[-1]) == S.to_day("2026-07-31") and S.to_day("2008-01-05") not in set_s and S.to_day("2008-01-06") not in set_s and S.to_day("2008-01-07") in set_s, "the control calendar is Monday to Friday")
    check(len(cd_s) == int(np.busday_count("2008-01-02", "2026-08-01")), "the control calendar has exactly the weekdays numpy counts (an independent oracle)")
    check(abs(wilson(4, 40)[0] - 0.0396) < 5e-4 and abs(wilson(4, 40)[1] - 0.2305) < 5e-4 and abs(wilson(35, 40)[0] - 0.7388) < 5e-4 and abs(wilson(35, 40)[1] - 0.9453) < 5e-4 and wilson(0, 0) == (0.0, 1.0) and wilson(40, 40)[1] == 1.0, "Wilson interval by hand: 4/40 -> 4-23%, 35/40 -> 74-95%")
    ctl_t = [dict(edge=0.0, seeds=40, gross_sharpe=-0.05, passes=4, median_share=0.3), dict(edge=0.3, seeds=40, gross_sharpe=0.55, passes=27, median_share=0.7), dict(edge=0.5, seeds=40, gross_sharpe=1.28, passes=35, median_share=1.0), dict(edge=1.0, seeds=40, gross_sharpe=3.32, passes=40, median_share=1.0)]
    check(control_below(ctl_t) == (1.28, 35, 40) and control_below(ctl_t[:1]) is None and control_below(ctl_t[2:]) == (1.28, 35, 40) and control_below([dict(edge=0.5, seeds=40, gross_sharpe=1.0, passes=40, median_share=1.0)]) is None, "the last row below nine tenths before the first row reaching them")
    txt_t = render(an_x, w_, ctl_t, "now", extra=extra_x)
    check("где-то между 1.28 (35 из 40 = 88%, интервал 95% 74-95%) и 3.32" in txt_t and "ложных проходов при EDGE 0: 4 из 40 (10%, интервал 95% 4-23%)" in txt_t and "диапазоны семян в файле не записаны" in txt_t
          and "ЗАПИСАННЫЕ УСЛОВИЯ (accept 2): 'без компонента семейство не проходит' - НЕ выполнено: 4 из 40; 'при валовом Шарпе 1.0 и выше проходит не менее чем в 5 сидах из 8 (в долях 62.5%)' - выполнено: 35 из 40, 40 из 40" in txt_t
          and "КНИГА КОНТРОЛЯ - только спред" in txt_t and "первая строка" not in txt_t, "section 5 text: the interval of nine tenths, the false passes with their interval, the registered clauses scored")
    rows_rec = [dict(r_, seed_first=1000 * (k + 1) + 1, seed_last=1000 * (k + 1) + 40) for k, r_ in enumerate(ctl_t)]
    check("диапазоны семян строк не пересекаются" in render(an_x, w_, rows_rec, "now") and "ДИАПАЗОНЫ СЕМЯН СТРОК ПЕРЕСЕКАЮТСЯ" in render(an_x, w_, [dict(r_, seed_first=1, seed_last=40) for r_ in ctl_t], "now"), "the report says whether the seeds of the rows are disjoint")
    rows_c5 = [ln.split() for ln in txt_t.split("\n")]
    j5 = next(i_ for i_, r_ in enumerate(rows_c5) if r_[:2] == ["5.", "КОНТРОЛЬ"])
    check(rows_c5[j5 + 2] == ["0.00", "-0.05", "0.30", "4"] and rows_c5[j5 + 3] == ["0.30", "0.55", "0.70", "27"] and rows_c5[j5 + 4] == ["0.50", "1.28", "1.00", "35"] and rows_c5[j5 + 5] == ["1.00", "3.32", "1.00", "40"], "the rows of the control table: EDGE, gross Sharpe, share, passes: %r" % (rows_c5[j5 + 2:j5 + 6],))
    # the registered clauses scored both ways, and the arithmetic of the swap drag from a ladder known by hand (spread minus net: 0.30 / 0.20 / 0.25 on both sets -> min 0.20, max 0.30, mean 0.25)
    ctl_ok = [dict(edge=0.0, seeds=40, gross_sharpe=0.0, passes=0, median_share=0.2), dict(edge=0.5, seeds=40, gross_sharpe=1.3, passes=25, median_share=0.9), dict(edge=1.0, seeds=40, gross_sharpe=3.0, passes=30, median_share=1.0)]
    txt_ok = render(an_x, w_, ctl_ok, "now", extra=extra_x)
    check("'без компонента семейство не проходит' - выполнено; " in txt_ok and "(в долях 62.5%)' - выполнено: 25 из 40, 30 из 40" in txt_ok, "both registered clauses met: 0 false passes, 25 and 30 of 40 at a gross Sharpe of 1.0 or more (25 of 40 is exactly 5 of 8)")
    ctl_bad = [dict(edge=0.0, seeds=40, gross_sharpe=0.0, passes=1, median_share=0.2), dict(edge=0.5, seeds=40, gross_sharpe=1.3, passes=24, median_share=0.9), dict(edge=1.0, seeds=40, gross_sharpe=3.0, passes=40, median_share=1.0)]
    txt_bad = render(an_x, w_, ctl_bad, "now", extra=extra_x)
    check("'без компонента семейство не проходит' - НЕ выполнено: 1 из 40; " in txt_bad and "(в долях 62.5%)' - НЕ выполнено" in txt_bad, "both registered clauses missed: one false pass, 24 of 40 is below 5 of 8")
    txt_drag = render(an_x, w_, ctl_t, "now", extra=dict(extra_x, ladder={u_: {5: dict(gross=0.5, spread=0.40, net=0.10, delay=0.3), 20: dict(gross=0.2, spread=0.10, net=-0.10, delay=0.15), 60: dict(gross=0.1, spread=0.05, net=-0.20, delay=0.1)} for u_ in ("all", "legs9")}))
    check("отнимает от 0.20 до 0.30 Шарпа" in txt_drag and "примерно на 0.25 большего валового Шарпа" in txt_drag and "вычет книги свопа (только спред минус спред и своп), REV5 / REV20 / REV60: все рынки 0.30 / 0.20 / 0.25; девять ног 0.30 / 0.20 / 0.25." in txt_drag
          and "вычет заполнения на день позже (валовой минус валовой позже): все рынки 0.20 / 0.05 / 0.00; девять ног 0.20 / 0.05 / 0.00." in txt_drag, "the swap drag and the fill drag printed from the ladder by hand")
    # the multiplier and the spread of the control book: a half-spread of 1% a side kills the planted world at multiplier 3 but not at 1
    cdays_m = np.arange(S.to_day("2008-01-01"), S.to_day("2012-12-31") + 1, dtype="int64")
    cdays_m = cdays_m[((cdays_m + 3) % 7) < 5]
    wins_m = [("w%d" % i, int(cdays_m[0] + i * 250), int(cdays_m[0] + i * 250 + 700)) for i in range(0, 5)]
    m1 = control_row(4.0, (1, 2), wins_m, cdays_m, n_markets=6, half_spread=CONTROL_HS_PROBE, mult=1.0)
    m3 = control_row(4.0, (1, 2), wins_m, cdays_m, n_markets=6, half_spread=CONTROL_HS_PROBE, mult=3.0)
    check(m1["passes"] == 2 and m3["passes"] == 0 and m1["seed_first"] == 1 and m1["seed_last"] == 2 and m1["seeds"] == 2, "the spread multiplier of the control reaches the verdict: %r vs %r" % (m1, m3))
    check(control_row(4.0, iter((1, 2)), wins_m, cdays_m, n_markets=6)["seeds"] == 2, "a generator of seeds is counted too")
    # run(): the rows of sections 6 and 8 are those of events_rev(universe) and cost_ladder(universe / nine legs)
    i6r = next(i_ for i_, r_ in enumerate(rows_run) if r_[:2] == ["6.", "ВХОДЫ"])
    i8r = next(i_ for i_, r_ in enumerate(rows_run) if r_[:2] == ["8.", "ЛЕСТНИЦА"])
    ev_run = events_rev(uni_l)
    for v_ in VARIANTS_REV:
        got6 = next(r_ for r_ in rows_run[i6r + 2:i6r + 5] if r_[0] == "REV%d" % v_[1])
        check(got6[1:4] == [str(ev_run[v_[1]]["entries"]), str(ev_run[v_[1]]["stops"]), "%.2f" % max_abs_z(v_[1])], "run() section 6 carries the events of the population-sd machine: %r vs %r" % (got6, ev_run[v_[1]]))
    cl_all, cl_leg = cost_ladder(uni_l, books_l), cost_ladder(legs_x, {n: books_l[n] for n in legs_x})
    r8_all = [r_ for r_ in rows_run[i8r + 2:i8r + 9] if r_[:2] == ["все", "рынки"]]
    r8_leg = [r_ for r_ in rows_run[i8r + 2:i8r + 9] if r_[:2] == ["девять", "ног"]]
    for rows8, ladder8 in ((r8_all, cl_all), (r8_leg, cl_leg)):
        check(len(rows8) == 3 and all(r_[2:] == ["REV%d" % v_[1]] + [_f(ladder8[v_[1]][k_]) for k_ in ("gross", "spread", "net", "delay")] for r_, v_ in zip(rows8, VARIANTS_REV)), "run() section 8 rows of the right set: %r" % (rows8,))
    check(r8_all != r8_leg, "the nine-leg rows differ from the all-market rows")
    # the exact boundary of fifty held days
    check(sharpe_held({"expo": np.ones(50), "pnl": np.arange(50.0)}) is not None and sharpe_held({"expo": np.ones(49), "pnl": np.arange(49.0)}) is None and sharpe_held({"expo": np.ones(50), "pnl": np.full(50, 2.0)}) is None, "fifty held days are enough, forty-nine are not; a flat P&L has no Sharpe")

    if bad:
        for x in bad:
            print("СБОЙ САМОПРОВЕРКИ:", x)
        return 1
    print("самопроверка t587_reversion_family: ok")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-587a: mean reversion with a stop in the second-class sieve")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--control", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.control:
        windows = S.load_windows(S.SRC["windows"])
        rows = control_table(windows, control_days())
        import json
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        with io.open(os.path.join(ROOT, "logs", "t587_control.json"), "w", encoding="utf-8") as f:
            json.dump(rows, f)
        for r in rows:
            print(r)
        return 0
    if a.report:
        control = None
        cp = os.path.join(ROOT, "logs", "t587_control.json")
        if os.path.exists(cp):
            import json
            with io.open(cp, encoding="utf-8") as f:
                control = json.load(f)
        text, _an = run(write=not a.no_write, control=control)
        sys.stdout.write(text)
        if not a.no_write:
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
