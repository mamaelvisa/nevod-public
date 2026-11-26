# -*- coding: utf-8 -*-
"""T-631: SPREAD STATIONARITY CENSUS - is any spread of two legs (log X - beta log Y) stationary where the legs are not, and does its
excursion tail get thinner? Stage 1 of idea 1 of 6 (02.11.2026). ZERO engine.

WHY (operator 02.11). A martingale dies on a random walk because the walk's excursions have a heavy tail; on a STATIONARY series the
excursions have a thin tail and the waiting time is finite. A spread of two legs can be stationary where each leg is not. Never measured
here (no Hurst, no cointegration, no stationarity test in FINDINGS or the archive, grep 02.11). This census decides whether stage 2
(a grid on a spread, which needs code: the EA cannot trade two symbols at once) is worth building.

THE DATA. scripts/t631_samples.py (the t584 minute grids of the ticks; Dukascopy D:/Nevod_tick_cache_duka_hist for early 2010-05-20..
2014-12-01 and mid 2015-01-20..2022-05-01, the Robo tape D:/Nevod_tick_cache for ours 2022-06-01..2026-07-15): DAILY samples (the t627
sampler, the last minute at or before 22:00 of the stored clock; equal to logs/t627 where that cache holds the cell) for the tests, the
MINUTE mids for the excursion tail. 11 symbols = what the history tick cache holds; 55 pairs; X = the first of the two in alphabetical
order (the dependent side of the OLS), Y the second.

PER ERA (days common to all 11 symbols, split at the middle day into halves A and B):
  * beta by OLS of log X on log Y (with a constant) on the SELECTION half; its standard error by a moving-block bootstrap (200 draws;
    the block = 3 x the residual's AR(1) half-life, 20..n/5 days - the OLS formula is meaningless on levels);
  * Engle-Granger on each half with its own beta: ADF without a constant on the OLS residuals, MacKinnon (2010) critical values for
    N = 2 (constant in the cointegrating regression); lag by AIC up to ceil(12 (T/100)^(1/4)), re-fit on the full sample (the
    statsmodels recipe, implemented here with numpy: statsmodels is not installed and nothing is installed into the shared Python);
  * JUDGED on the other half: the spread log X - beta_sel log Y with the selection beta FIXED, ADF with a constant, MacKinnon N = 1
    critical values (a pre-specified vector is a single series); both directions A -> B and B -> A;
  * ERA PASS = the out-of-sample ADF rejects at 5 percent in BOTH directions AND |beta_A - beta_B| is below the bootstrap SE of each
    half's beta; STATIONARY = an era pass in at least 2 eras of 3 with the out-of-sample AR(1) half-life under 60 sample days in both
    directions of each passing era (accept (5)). A sample day is a day with a 22:00 sample - about 5 per calendar week.
  * AR(1) half-life (d s = a + b s(-1): HL = ln 0.5 / ln(1 + b), sample days), Hurst by variance ratio over lags 1..64 sample days
    (slope of log Var(s(t+k) - s(t)) on log k, halved; a WEAK sign: an OU with a 20-day half-life still reads about 0.42), the one-way excursion tail index of the spread on the MINUTE path with the
    scripts/t632_tail_passport.py walk (hourly anchors, reach_requirement rule, Hill at top 1/2/5 percent) on the judging half.
Single legs the same way (ADF with a constant on the full era, Hurst, HL, tail index per half) as the random-walk reference.

CONTROLS (accept (4)): NEGATIVE = 11 independent Gaussian random walks per era with each leg's daily log-return standard deviation
and the era's length, the same 55 pairs, NEG_REPS replications - the false-positive rate of every criterion; POSITIVE = for each of the
11 legs as Y, X = 0.5 + 0.8 log Y + an OU spread with a 20-sample-day half-life (stationary sd 3 x the leg's daily return sd) planted
on the leg's own minute path and sampled exactly as the real data - the instrument must pass it and recover the half-life; plus a POWER
CURVE over half-lives 5 / 10 / 20 / 40 (daily pipeline) that says which reversion the census can see at all on half an era.

RANKING (accept (5), CLAUDE.md ranking rule): scripts/rank_signal.check on the stationarity statistic between halves (selection: the
in-sample EG statistic on the selection half; judging: the out-of-sample ADF statistic on the other half) per era in both directions,
with a random-subset control (the median judging statistic of the top half by selection against 2000 random halves). A 'best
spreads' list is printed ONLY where rank_signal allows ranking; otherwise only the rule-based passes are listed.

    python -X utf8 scripts/t631_spread_census.py --self-test
    python -X utf8 scripts/t631_spread_census.py --compute [--eras early]      # into logs/t631/census_<era>.json (needs the samples)
    python -X utf8 scripts/t631_spread_census.py --report [--write docs/reports/T631_spread_census.txt]

table:ok - the tables are stationarity statistics per pair and era, not run results of a lever; no income/floor is printed.
rank:ok - the only ranking is gated by rank_signal.check in both directions with the random-subset control; the pass list is a rule.
leg:ok - no lever verdict; every number is per pair (or leg) and era, the counts per era are what the predictions ask for.
"""
from __future__ import annotations

import argparse
import io
import itertools
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CACHE = os.path.join(ROOT, "logs", "t631")
SYMBOLS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "GBPCHF", "GBPNZD", "NZDCHF", "NZDUSD", "USDCAD", "USDCHF", "USDJPY")
LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERA_ORDER = ("early", "mid", "ours")
BLOC = ("AUD", "NZD", "CAD")
LEVEL = "5%"
HL_MAX = 60.0
HURST_LAGS = (1, 2, 4, 8, 16, 32, 64)
BOOT_BLOCK = 20
BOOT_REPS = 200
NEG_REPS = 40
RAND_DRAWS = 2000
PLANT_HL = 20.0
PLANT_BETA = 0.8
PLANT_CURVE = (5.0, 10.0, 20.0, 40.0)        # half-lives (sample days) of the power curve; 20 is the specified plant
SEED = 631

# MacKinnon (2010) response surfaces, case "c" (constant), N = 1 (ADF) and N = 2 (Engle-Granger with one regressor):
# crit(T) = b0 + b1 / T + b2 / T^2 + b3 / T^3 (the statsmodels tau_2010s["c"] table)
MACKINNON_C = {
    1: {"1%": (-3.43035, -6.5393, -16.786, -79.433), "5%": (-2.86154, -2.8903, -4.234, -40.040), "10%": (-2.56677, -1.5384, -2.809, 0.0)},
    2: {"1%": (-3.89644, -10.9519, -33.527, 0.0), "5%": (-3.33613, -6.1101, -6.823, 0.0), "10%": (-3.04445, -4.2412, -2.720, 0.0)},
}

PRED = [
    ("P1", 0.70, "single legs: Hurst between 0.42 and 0.58 on all 7 live legs x 3 eras (daily), and ADF rejects a unit root on at most 2 "
                 "of the 33 single-leg cells (11 symbols x 3 eras) - chance level"),
    ("P2", 0.60, "Engle-Granger on 55 pairs: the number passing on BOTH halves of an era is at most 6 per era, within twice the negative "
                 "control's rate"),
    ("P3", 0.65, "no pair is stationary on 2 eras of 3 with a half-life under 60 days and a stable beta"),
    ("P4", 0.55, "rank_signal forbids ranking spreads by the stationarity statistic (rho <= 0.4 between halves) on at least 2 eras of 3"),
    ("P5", 0.60, "where a spread is stationary within one era, its excursion tail index exceeds the median single leg's by at least 1.0"),
    ("P6", 0.50, "if anything passes, it is a commodity-bloc pair (AUD, NZD, CAD)"),
]


# ============================================================================== statistics
def crit(n_vars: int, level: str, nobs: int) -> float:
    b = MACKINNON_C[n_vars][level]
    return b[0] + b[1] / nobs + b[2] / nobs ** 2 + b[3] / nobs ** 3


def _ols(Y, X):
    beta, *_ = np.linalg.lstsq(X, Y, rcond=None)
    resid = Y - X @ beta
    return beta, resid


def adf(y, const: bool = True, maxlag: int | None = None) -> dict:
    """Augmented Dickey-Fuller t statistic of the lagged level: d y = [a] + g y(-1) + sum c_j d y(-j) + e. Lag by AIC over 0..maxlag on the
    common sample, then the chosen lag re-fitted on the full sample (the statsmodels adfuller recipe)."""
    y = np.asarray(y, dtype=float)
    dy = np.diff(y)
    T = dy.size
    if maxlag is None:
        maxlag = int(math.ceil(12.0 * (T / 100.0) ** 0.25))
    maxlag = max(0, min(maxlag, T // 2 - 2))

    def design(p, start):
        cols = [y[start:T]]                                   # y(-1) aligned with the targets dy[start:]
        for j in range(1, p + 1):
            cols.append(dy[start - j:T - j])
        if const:
            cols.append(np.ones(T - start))
        return np.column_stack(cols), dy[start:]

    best = None
    for p in range(maxlag + 1):
        X, Y = design(p, maxlag)
        _b, r = _ols(Y, X)
        n = Y.size
        aic = n * math.log(max(float(r @ r) / n, 1e-300)) + 2 * X.shape[1]
        if best is None or aic < best[0]:
            best = (aic, p)
    p = best[1]
    X, Y = design(p, p)
    b, r = _ols(Y, X)
    n, k = X.shape
    s2 = float(r @ r) / (n - k)
    cov = s2 * np.linalg.inv(X.T @ X)
    t = float(b[0] / math.sqrt(cov[0, 0]))
    return {"stat": t, "lag": p, "nobs": n}


def eg(x, y, maxlag: int | None = None) -> dict:
    """Engle-Granger: OLS of x on y with a constant, ADF without a constant on the residuals, MacKinnon N = 2."""
    X = np.column_stack([np.asarray(y, dtype=float), np.ones(len(y))])
    b, r = _ols(np.asarray(x, dtype=float), X)
    a = adf(r, const=False, maxlag=maxlag)
    a["beta"] = float(b[0])
    a["const"] = float(b[1])
    a["crit"] = crit(2, LEVEL, a["nobs"])
    a["reject"] = a["stat"] < a["crit"]
    return a


def adf_fixed(s, maxlag: int | None = None) -> dict:
    """ADF with a constant on a pre-specified spread (MacKinnon N = 1)."""
    a = adf(s, const=True, maxlag=maxlag)
    a["crit"] = crit(1, LEVEL, a["nobs"])
    a["reject"] = a["stat"] < a["crit"]
    return a


def half_life(s) -> float | None:
    """AR(1) half-life in samples: d s = a + b s(-1); HL = ln 0.5 / ln(1 + b); None when b >= 0 (no reversion) or 1 + b <= 0."""
    s = np.asarray(s, dtype=float)
    X = np.column_stack([s[:-1], np.ones(s.size - 1)])
    b, _r = _ols(np.diff(s), X)
    rho = 1.0 + float(b[0])
    if not (0.0 < rho < 1.0):
        return None
    return math.log(0.5) / math.log(rho)


def hurst_vr(s, lags=HURST_LAGS) -> float | None:
    s = np.asarray(s, dtype=float)
    lk, lv = [], []
    for k in lags:
        if s.size > 3 * k:
            v = float(np.var(s[k:] - s[:-k]))
            if v > 0:
                lk.append(math.log(k))
                lv.append(math.log(v))
    if len(lk) < 3:
        return None
    return float(np.polyfit(lk, lv, 1)[0]) / 2.0


def beta_se_block(x, y, block: int = BOOT_BLOCK, reps: int = BOOT_REPS, seed: int = SEED) -> float:
    """Moving-block bootstrap SE of the OLS slope of x on y (with a constant)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = x.size
    nb = max(1, int(math.ceil(n / block)))
    rng = np.random.default_rng(seed)
    starts_all = np.arange(0, n - block + 1)
    out = []
    for _ in range(reps):
        st = rng.choice(starts_all, nb)
        idx = (st[:, None] + np.arange(block)[None, :]).ravel()[:n]
        xx, yy = x[idx], y[idx]
        yc = yy - yy.mean()
        den = float(yc @ yc)
        if den > 0:
            out.append(float(yc @ (xx - xx.mean())) / den)
    return float(np.std(out, ddof=1)) if len(out) > 2 else math.inf


def se_block_len(resid) -> int:
    """The bootstrap block follows the residual's memory: 3 x its AR(1) half-life, at least BOOT_BLOCK, at most a fifth of the half
    (a fixed 20-day block under-states the SE of a pair whose spread remembers for 20 days: measured 02.11 on planted pairs, the
    drift of beta between halves 0.09-0.12 against a 20-day-block SE of 0.05)."""
    h = half_life(resid)
    n = len(resid)
    return int(min(max(BOOT_BLOCK, n // 5), max(BOOT_BLOCK, math.ceil(3.0 * h)))) if h is not None else int(max(BOOT_BLOCK, n // 5))


def pair_era(lx, ly, cut: int, with_se: bool = True, maxlag: int | None = None, seed: int = SEED) -> dict:
    """The census of one pair in one era on daily log mids lx, ly split at index `cut` (A = [:cut], B = [cut:])."""
    halves = {"A": slice(0, cut), "B": slice(cut, None)}
    out = {}
    for h, sl in halves.items():
        out["eg_" + h] = eg(lx[sl], ly[sl], maxlag=maxlag)
    for sel, jud in (("A", "B"), ("B", "A")):
        bsel = out["eg_" + sel]["beta"]
        s = lx[halves[jud]] - bsel * ly[halves[jud]]
        o = adf_fixed(s, maxlag=maxlag)
        o["hl"] = half_life(s)
        o["hurst"] = hurst_vr(s)
        out["oos_%s%s" % (sel, jud)] = o
    out["eg_both"] = bool(out["eg_A"]["reject"] and out["eg_B"]["reject"])
    out["oos_both"] = bool(out["oos_AB"]["reject"] and out["oos_BA"]["reject"])
    out["beta_drift"] = abs(out["eg_A"]["beta"] - out["eg_B"]["beta"])
    out["se_A"] = out["se_B"] = None
    out["beta_stable"] = None
    if with_se and out["oos_both"]:
        for j, h in enumerate(("A", "B")):
            xx, yy = lx[halves[h]], ly[halves[h]]
            out["block_" + h] = se_block_len(xx - out["eg_" + h]["beta"] * yy)
            out["se_" + h] = beta_se_block(xx, yy, block=out["block_" + h], seed=seed + j)
        out["beta_stable"] = bool(out["beta_drift"] < out["se_A"] and out["beta_drift"] < out["se_B"])
    out["era_pass"] = bool(out["oos_both"] and out["beta_stable"])
    hls = [out["oos_AB"]["hl"], out["oos_BA"]["hl"]]
    out["hl_ok"] = all(v is not None and v < HL_MAX for v in hls)
    return out


def bloc_pair(a: str, b: str) -> bool:
    return any(c in a for c in BLOC) and any(c in b for c in BLOC)


# ============================================================================== data
def era_daily(era: str, symbols=SYMBOLS) -> dict:
    """Daily log mids of all symbols on the days common to all (day = sample epoch // 86400), plus the sample minute per symbol."""
    import t631_samples as DS
    per = {}
    for s in symbols:
        c = DS.load_cell(s, era)
        day = c["d_epoch"] // 86400
        per[s] = (day, np.log(c["d_mid"]), c["d_epoch"] // 60, c["meta"])
    common = None
    for s in symbols:
        common = per[s][0] if common is None else np.intersect1d(common, per[s][0])
    out = {"days": common, "log": {}, "minute": {}, "meta": {}}
    for s in symbols:
        day, lg, mn, meta = per[s]
        idx = np.searchsorted(day, common)
        out["log"][s] = lg[idx]
        out["minute"][s] = mn[idx]
        out["meta"][s] = {k: meta[k] for k in ("n_files", "first_file", "last_file", "daily_equals_t627", "span")}
    return out


def minute_log(sym: str, era: str):
    import t631_samples as DS
    c = DS.load_cell(sym, era)
    return c["m_epoch"].astype(np.int64), np.log(c["m_mid"].astype(float))


def spread_minutes(ex, lx, ey, ly, beta: float, lo_min: int, hi_min: int):
    """The minute spread log X - beta log Y on minutes both carry, inside [lo_min, hi_min)."""
    common, ix, iy = np.intersect1d(ex, ey, assume_unique=True, return_indices=True)
    sel = (common >= lo_min) & (common < hi_min)
    return common[sel], lx[ix[sel]] - beta * ly[iy[sel]]


def tail_of(epoch_min, path) -> dict:
    import t632_tail_passport as TP
    if path.size < 1000:
        return {"trips": 0, "hill": {}, "alpha_med": None}
    tr = TP.anchor_trips(path, TP.hourly_anchors(epoch_min))
    h = TP.hill(tr["peak"])
    return {"trips": int(tr["peak"].size), "hill": h, "alpha_med": TP.alpha_med(h), "_trips": tr}


def tail_band(t: dict, epoch_min) -> list | None:
    import t632_tail_passport as TP
    if not t.get("_trips") or t["_trips"]["peak"].size == 0:
        return None
    b = TP.block_boot(t["_trips"]["peak"], np.asarray(epoch_min)[t["_trips"]["anchor"]], reps=100)
    return list(b["alpha_med"]) if "alpha_med" in b else None


def _strip(t: dict) -> dict:
    return {k: v for k, v in t.items() if not k.startswith("_")}


# ============================================================================== one era
def compute_era(era: str, log=print, with_tails: bool = True) -> dict:
    t0 = time.time()
    D = era_daily(era)
    n = D["days"].size
    cut = n // 2
    split_day = int(D["days"][cut])
    split_min = split_day * 1440
    R = {"era": era, "days": int(n), "cut": cut, "split_day": time.strftime("%Y-%m-%d", time.gmtime(split_day * 86400)),
         "first_day": time.strftime("%Y-%m-%d", time.gmtime(int(D["days"][0]) * 86400)),
         "last_day": time.strftime("%Y-%m-%d", time.gmtime(int(D["days"][-1]) * 86400)), "meta": D["meta"], "single": {}, "pairs": {}}
    mins = {s: minute_log(s, era) for s in SYMBOLS} if with_tails else {}
    for s in SYMBOLS:
        lg = D["log"][s]
        a = adf_fixed(lg)
        row = {"adf": a["stat"], "crit": a["crit"], "reject": a["reject"], "hurst": hurst_vr(lg), "hl": half_life(lg),
               "ret_sd": float(np.std(np.diff(lg)))}
        if with_tails:
            em, lm = mins[s]
            for h, (lo, hi) in (("A", (0, split_min)), ("B", (split_min, 1 << 62))):
                sel = (em >= lo) & (em < hi)
                row["tail_" + h] = _strip(tail_of(em[sel], lm[sel]))
        R["single"][s] = row
    log("[T-631] %s: %d common days (%s..%s, split %s), singles done %.0f s" % (era, n, R["first_day"], R["last_day"], R["split_day"], time.time() - t0))
    for i, (a, b) in enumerate(itertools.combinations(SYMBOLS, 2)):
        r = pair_era(D["log"][a], D["log"][b], cut, seed=SEED + i)
        if with_tails:
            for sel, jud, (lo, hi) in (("A", "B", (split_min, 1 << 62)), ("B", "A", (0, split_min))):
                beta = r["eg_" + sel]["beta"]
                em, path = spread_minutes(mins[a][0], mins[a][1], mins[b][0], mins[b][1], beta, lo, hi)
                t = tail_of(em, path)
                if r["era_pass"]:
                    t["band"] = tail_band(t, em)
                r["tail_%s%s" % (sel, jud)] = _strip(t)
        R["pairs"]["%s-%s" % (a, b)] = r
    R["rank"] = rank_checks(R)
    R["seconds"] = round(time.time() - t0, 1)
    log("[T-631] %s: 55 pairs, EG both halves %d, OOS both %d, era pass %d, %.0f s" % (
        era, sum(v["eg_both"] for v in R["pairs"].values()), sum(v["oos_both"] for v in R["pairs"].values()),
        sum(v["era_pass"] for v in R["pairs"].values()), R["seconds"]))
    return R


def rank_checks(R: dict, draws: int = RAND_DRAWS, seed: int = SEED) -> dict:
    """rank_signal on the stationarity statistic between halves, both directions, with the random-subset control."""
    import rank_signal as RS
    out = {}
    keys = sorted(R["pairs"])
    rng = np.random.default_rng(seed)
    for sel, jud in (("A", "B"), ("B", "A")):
        a = [-R["pairs"][k]["eg_" + sel]["stat"] for k in keys]          # higher = more stationary on the selection half
        b = [-R["pairs"][k]["oos_%s%s" % (sel, jud)]["stat"] for k in keys]
        sig = RS.check(a, b, name="T-631 %s %s->%s" % (R["era"], sel, jud), mode="warn")
        order = np.argsort(a)[::-1]
        top = order[: len(keys) // 2]
        b = np.asarray(b)
        top_med = float(np.median(b[top]))
        rnd = np.array([float(np.median(b[rng.choice(len(keys), len(keys) // 2, replace=False)])) for _ in range(draws)])
        out["%s%s" % (sel, jud)] = {"rho": sig.get("rho"), "ratio": sig.get("ratio"), "allowed": sig.get("allowed"), "verdict": sig.get("verdict"),
                                     "top_half_median": top_med, "random_half_median_p50": float(np.median(rnd)),
                                     "top_half_percentile": float((rnd < top_med).mean())}
    return out


# ============================================================================== controls
def negative_control(R_eras: dict, reps: int = NEG_REPS, seed: int = SEED) -> dict:
    """Independent Gaussian walks with each leg's daily return sd and the era's length: the rate of every criterion over 55 x reps pairs."""
    rng = np.random.default_rng(seed)
    out = {}
    for era, R in R_eras.items():
        n, cut = R["days"], R["cut"]
        cnt = {"eg_both": 0, "oos_both": 0, "era_pass": 0, "eg_A": 0, "pairs": 0, "single_reject": 0, "singles": 0}
        for _ in range(reps):
            walks = {s: np.cumsum(rng.normal(0.0, R["single"][s]["ret_sd"], n)) for s in SYMBOLS}
            for s in SYMBOLS:
                cnt["singles"] += 1
                cnt["single_reject"] += int(adf_fixed(walks[s])["reject"])
            for a, b in itertools.combinations(SYMBOLS, 2):
                r = pair_era(walks[a], walks[b], cut, seed=int(rng.integers(1 << 30)))
                cnt["pairs"] += 1
                cnt["eg_A"] += int(r["eg_A"]["reject"])
                cnt["eg_both"] += int(r["eg_both"])
                cnt["oos_both"] += int(r["oos_both"])
                cnt["era_pass"] += int(r["era_pass"])
        out[era] = {k: (v if k in ("pairs", "singles") else v / cnt["pairs"]) for k, v in cnt.items() if k not in ("single_reject",)}
        out[era]["single_reject"] = cnt["single_reject"] / cnt["singles"]
    return out


def positive_control(era: str, R: dict, log=print, seed: int = SEED, curve=PLANT_CURVE) -> dict:
    """An OU spread planted on each leg's own minute path: X = 0.5 + 0.8 log Y + OU (stationary sd 3 x the leg's daily return sd),
    sampled as the real data. The specified half-life 20 sample days carries the minute tail too; the CURVE of half-lives (daily
    pipeline only) says which reversion the census can see at all on half an era."""
    from scipy.signal import lfilter
    D = era_daily(era)
    rng = np.random.default_rng(seed + ERA_ORDER.index(era))
    cut = R["cut"]
    split_min = int(D["days"][cut]) * 1440
    rows, cur = {}, {str(h): [] for h in curve}
    for s in SYMBOLS:
        em, lm = minute_log(s, era)
        mpd = em.size / max(1, D["days"].size)                  # grid minutes per sample day
        S = 3.0 * R["single"][s]["ret_sd"]
        idx = np.clip(np.searchsorted(em, D["minute"][s]), 0, em.size - 1)
        for hl in curve:
            phi = 0.5 ** (1.0 / (hl * mpd))
            ou = lfilter([1.0], [1.0, -phi], rng.normal(0.0, S * math.sqrt(1.0 - phi * phi), em.size))
            lx = 0.5 + PLANT_BETA * lm + ou
            r = pair_era(lx[idx], lm[idx], cut, seed=seed)
            row = {"eg_both": r["eg_both"], "oos_both": r["oos_both"], "era_pass": r["era_pass"], "beta_A": r["eg_A"]["beta"], "beta_B": r["eg_B"]["beta"],
                   "hl_AB": r["oos_AB"]["hl"], "hl_BA": r["oos_BA"]["hl"], "stat_AB": r["oos_AB"]["stat"], "stat_BA": r["oos_BA"]["stat"]}
            cur[str(hl)].append(row)
            if hl == PLANT_HL:
                sel = em >= split_min
                t = tail_of(em[sel], lx[sel] - r["eg_A"]["beta"] * lm[sel])
                row["tail_alpha_med"] = t["alpha_med"]
                row["tail_hill"] = t["hill"]
                rows[s] = row
    out = {"rows": rows, "curve": {}}
    for h, rr in cur.items():
        hls = [v for r in rr for v in (r["hl_AB"], r["hl_BA"]) if v is not None]
        out["curve"][h] = {"n": len(rr), "eg_both": sum(r["eg_both"] for r in rr), "oos_both": sum(r["oos_both"] for r in rr),
                           "era_pass": sum(r["era_pass"] for r in rr), "hl_median": float(np.median(hls)) if hls else None,
                           "beta_drift_median": float(np.median([abs(r["beta_A"] - r["beta_B"]) for r in rr]))}
    log("[T-631] positive control %s: %s" % (era, "; ".join("HL %s: era pass %d, OOS both %d of %d, HL read %s" % (
        h, v["era_pass"], v["oos_both"], v["n"], _f(v["hl_median"], 1)) for h, v in out["curve"].items())))
    return out


# ============================================================================== scoring and report
def _f(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, float) and (math.isinf(v) or math.isnan(v)):
        return "inf" if (isinstance(v, float) and math.isinf(v)) else "nan"
    return ("%." + str(nd) + "f") % v


def stationary_pairs(E: dict) -> list:
    out = []
    for k in sorted(next(iter(E.values()))["pairs"]):
        good = [e for e in ERA_ORDER if e in E and E[e]["pairs"][k]["era_pass"] and E[e]["pairs"][k]["hl_ok"]]
        if len(good) >= 2:
            out.append((k, good))
    return out


def score(E: dict, NEG: dict) -> list:
    res = []
    hs = [(s, e, E[e]["single"][s]["hurst"]) for s in LIVE for e in ERA_ORDER if e in E]
    h_in = sum(1 for _s, _e, h in hs if h is not None and 0.42 <= h <= 0.58)
    rej = sum(1 for s in SYMBOLS for e in ERA_ORDER if e in E and E[e]["single"][s]["reject"])
    res.append(("P1", "HIT" if (h_in == len(hs) and rej <= 2) else "MISS",
                "Hurst in [0.42, 0.58] on %d of %d live cells (needs all; outside: %s); ADF rejects on %d of %d single-leg cells (needs <= 2)"
                % (h_in, len(hs), ", ".join("%s %s %.2f" % (s, e, h) for s, e, h in hs if h is None or not 0.42 <= h <= 0.58) or "none",
                   rej, 11 * len(E))))
    per = {e: sum(v["eg_both"] for v in E[e]["pairs"].values()) for e in ERA_ORDER if e in E}
    ok = all(per[e] <= 6 and per[e] <= 2.0 * NEG[e]["eg_both"] * 55 for e in per)
    res.append(("P2", "HIT" if ok else "MISS", "EG passing on both halves: %s (needs <= 6 per era AND <= twice the negative control's count: %s)"
                % (", ".join("%s %d" % (e, per[e]) for e in per), ", ".join("%s %.2f" % (e, 2.0 * NEG[e]["eg_both"] * 55) for e in per))))
    st = stationary_pairs(E)
    res.append(("P3", "HIT" if not st else "MISS", "pairs stationary on >= 2 eras with HL < 60 and a stable beta: %d (%s)"
                % (len(st), ", ".join("%s [%s]" % (k, "+".join(g)) for k, g in st) or "none")))
    forb = [e for e in ERA_ORDER if e in E and all((E[e]["rank"][d]["rho"] is None or E[e]["rank"][d]["rho"] <= 0.4) for d in ("AB", "BA"))]
    res.append(("P4", "HIT" if len(forb) >= 2 else "MISS", "rho <= 0.4 in both directions on %d of %d eras (%s); rho A->B / B->A: %s"
                % (len(forb), len(E), " ".join(forb) or "none",
                   ", ".join("%s %s/%s" % (e, _f(E[e]["rank"]["AB"]["rho"]), _f(E[e]["rank"]["BA"]["rho"])) for e in ERA_ORDER if e in E))))
    diffs = []
    for e in ERA_ORDER:
        if e not in E:
            continue
        for k, v in E[e]["pairs"].items():
            if not v["era_pass"]:
                continue
            for sel, jud in (("A", "B"), ("B", "A")):
                t = v.get("tail_%s%s" % (sel, jud)) or {}
                singles = [E[e]["single"][s].get("tail_" + jud, {}).get("alpha_med") for s in SYMBOLS]
                singles = [x for x in singles if x is not None]
                if t.get("alpha_med") is not None and singles:
                    diffs.append(t["alpha_med"] - float(np.median(singles)))
    if diffs:
        res.append(("P5", "HIT" if float(np.median(diffs)) >= 1.0 else "MISS", "era-pass spreads: alpha_med minus the median single leg's on the same half, median %s over %d (spread, direction) cells"
                    % (_f(float(np.median(diffs))), len(diffs))))
    else:
        res.append(("P5", "N/A", "no spread passed within an era, nothing to compare"))
    if st:
        names = [k for k, _g in st]
    else:
        names = sorted({k for e in E for k, v in E[e]["pairs"].items() if v["era_pass"]})
    if names:
        bl = [k for k in names if bloc_pair(*k.split("-"))]
        res.append(("P6", "HIT" if len(bl) == len(names) else "MISS", "%s: %d of %d are bloc pairs (both symbols carry AUD, NZD or CAD): %s"
                    % ("stationary pairs" if st else "era-pass pairs (none stationary)", len(bl), len(names), ", ".join(names))))
    else:
        res.append(("P6", "N/A", "nothing passed"))
    return res


def render(E: dict, NEG: dict, POS: dict) -> str:
    L = ["T-631 SPREAD STATIONARITY CENSUS: 55 PAIRS OF 11 LEGS x 3 ERAS, OUT-OF-SAMPLE BETA, ENGLE-GRANGER / ADF, HALF-LIFE, HURST, TAIL (zero engine)",
         "ПРОИСХОЖДЕНИЕ: scripts/t631_spread_census.py --report, %s; daily samples and minute mids of scripts/t631_samples.py (t584 grids: "
         "Dukascopy ticks D:/Nevod_tick_cache_duka_hist for early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01, the Robo tape "
         "D:/Nevod_tick_cache for ours 2022-06-01..2026-07-15; the daily sampler = scripts/t627_tsmom.daily_from_grid); ADF / Engle-Granger "
         "implemented with numpy, MacKinnon (2010) critical values at %s; beta SE = moving-block bootstrap (block 3 x residual half-life, >= %d days) x %d; tail = "
         "scripts/t632_tail_passport.py walk (hourly anchors, reach_requirement rule); ranking pre-check = scripts/rank_signal.py."
         % (time.strftime("%Y-%m-%d %H:%M"), LEVEL, BOOT_BLOCK, BOOT_REPS), ""]
    L.append("SOURCES per symbol and era (tick files: count, first .. last; daily samples equal to logs/t627 bars: yes / no / n-a)")
    for s in SYMBOLS:
        parts = []
        for e in ERA_ORDER:
            if e in E:
                m = E[e]["meta"][s]
                parts.append("%s %d %s..%s t627=%s" % (e, m["n_files"], m["first_file"][:28], m["last_file"][:28],
                                                       {True: "yes", False: "NO", None: "n-a"}[m["daily_equals_t627"]]))
        L.append("  %-7s %s" % (s, "; ".join(parts)))
    L.append("")
    L.append("1. SINGLE LEGS (the random-walk reference): ADF with a constant on the full era (crit %s), Hurst (variance ratio 1..64 sample days)," % LEVEL)
    L.append("   AR(1) half-life (sample days), excursion tail index alpha_med on the minute path per half (A / B)")
    for e in ERA_ORDER:
        if e not in E:
            continue
        R = E[e]
        L.append("  era %s: %d common sample days %s..%s, halves split at %s" % (e, R["days"], R["first_day"], R["last_day"], R["split_day"]))
        for s in SYMBOLS:
            v = R["single"][s]
            L.append("    %-7s ADF %6.2f (crit %5.2f)%s  Hurst %s  HL %s  tail A %s B %s" % (
                s, v["adf"], v["crit"], " REJECTS" if v["reject"] else "        ", _f(v["hurst"]), _f(v["hl"], 0),
                _f((v.get("tail_A") or {}).get("alpha_med")), _f((v.get("tail_B") or {}).get("alpha_med"))))
    L.append("")
    L.append("2. PAIRS PER ERA: EG = in-sample Engle-Granger statistic per half (own beta, crit N=2); OOS = ADF of the judging half with the")
    L.append("   selection beta fixed (crit N=1), A->B and B->A; * = rejects at %s; beta A / B and the drift; HL = out-of-sample half-life;" % LEVEL)
    L.append("   tail = the spread's excursion alpha_med on the judging half; PASS = OOS rejects both ways and the drift is under both bootstrap SEs")
    for e in ERA_ORDER:
        if e not in E:
            continue
        R = E[e]
        p = R["pairs"]
        L.append("  era %s: EG both halves %d, OOS both ways %d, era pass %d (crit EG %.2f, ADF %.2f at T ~ %d)" % (
            e, sum(v["eg_both"] for v in p.values()), sum(v["oos_both"] for v in p.values()), sum(v["era_pass"] for v in p.values()),
            crit(2, LEVEL, R["cut"]), crit(1, LEVEL, R["cut"]), R["cut"]))
        L.append("    %-14s %7s %7s %7s %7s %7s %7s %6s %6s %6s %6s %6s %6s  %s" % (
            "pair", "EG_A", "EG_B", "OOS_AB", "OOS_BA", "beta_A", "beta_B", "drift", "HL_AB", "HL_BA", "H_AB", "tl_AB", "tl_BA", "verdict"))
        for k in sorted(p):
            v = p[k]

            def st(d):
                return "%6.2f%s" % (d["stat"], "*" if d["reject"] else " ")
            verdict = "PASS" if v["era_pass"] else ("oos both, beta drifts" if v["oos_both"] else ("EG both" if v["eg_both"] else ""))
            L.append("    %-14s %7s %7s %7s %7s %7.3f %7.3f %6.3f %6s %6s %6s %6s %6s  %s" % (
                k, st(v["eg_A"]), st(v["eg_B"]), st(v["oos_AB"]), st(v["oos_BA"]), v["eg_A"]["beta"], v["eg_B"]["beta"], v["beta_drift"],
                _f(v["oos_AB"]["hl"], 0), _f(v["oos_BA"]["hl"], 0), _f(v["oos_AB"]["hurst"]),
                _f((v.get("tail_AB") or {}).get("alpha_med")), _f((v.get("tail_BA") or {}).get("alpha_med")), verdict))
    L.append("")
    L.append("3. CONTROLS")
    L.append("  NEGATIVE (independent Gaussian walks with each leg's daily sd, %d x 55 pairs per era): rate per pair of EG on half A / EG on both" % NEG_REPS)
    L.append("  halves / OOS both ways / era pass, and the expected count over 55 pairs")
    for e in ERA_ORDER:
        if e in NEG:
            v = NEG[e]
            L.append("    %-5s EG_A %.3f  EG both %.4f (%.2f of 55)  OOS both %.4f (%.2f)  era pass %.4f (%.2f)" % (
                e, v["eg_A"], v["eg_both"], 55 * v["eg_both"], v["oos_both"], 55 * v["oos_both"], v["era_pass"], 55 * v["era_pass"]))
    sr = [NEG[e]["single_reject"] for e in ERA_ORDER if e in NEG]
    n_rej = sum(1 for e in ERA_ORDER if e in E for s in SYMBOLS if E[e]["single"][s]["reject"])
    L.append("  single legs on the same walks: ADF rejects at %s on %s of the walks -> expected %.1f of %d real single-leg cells; observed %d"
             % (LEVEL, "/".join("%.3f" % v for v in sr), sum(sr) * 11, 11 * len(sr), n_rej))
    L.append("  POSITIVE (an OU spread planted on each leg's own minute path: X = 0.5 + %.1f log Y + OU, stationary sd 3 x the leg's daily" % PLANT_BETA)
    L.append("  return sd, sampled as the real data; 11 plants per era). The power curve over half-lives (daily pipeline), and for the specified")
    L.append("  half-life %.0f the minute tail of the planted spread on the judging half against the median single leg:" % PLANT_HL)
    for e in ERA_ORDER:
        if e not in POS or not POS[e]:
            continue
        cv = POS[e].get("curve", {})
        L.append("    %-5s " % e + "; ".join("HL %s: pass %d / OOS both %d / EG both %d of %d, HL read %s, beta drift %s" % (
            h.rstrip("0").rstrip("."), v["era_pass"], v["oos_both"], v["eg_both"], v["n"], _f(v["hl_median"], 1), _f(v["beta_drift_median"], 3))
            for h, v in cv.items()))
        rows = POS[e].get("rows", {})
        ta = [v["tail_alpha_med"] for v in rows.values() if v.get("tail_alpha_med") is not None]
        sing = [x for x in (E[e]["single"][s].get("tail_B", {}).get("alpha_med") for s in SYMBOLS) if x is not None] if e in E else []
        L.append("          planted HL %.0f spread tail alpha_med median %s [%s, %s] against the median single leg (half B) %s" % (
            PLANT_HL, _f(float(np.median(ta)) if ta else None), _f(min(ta) if ta else None), _f(max(ta) if ta else None),
            _f(float(np.median(sing)) if sing else None)))
    L.append("")
    L.append("4. RANKING PRE-CHECK (rank_signal on -EG of the selection half against -ADF of the judging half, 55 pairs) and the random-subset")
    L.append("   control: the top half's median judging statistic against 2000 random halves (percentile; 0.5 = no better than chance)")
    any_allowed = False
    for e in ERA_ORDER:
        if e not in E:
            continue
        for d in ("AB", "BA"):
            v = E[e]["rank"][d]
            any_allowed |= bool(v["allowed"])
            L.append("    %-5s %s->%s rho %s ratio %s -> %s; top half median %.2f, random median %.2f, percentile %.2f" % (
                e, d[0], d[1], _f(v["rho"], 3), _f(v["ratio"]), "ALLOWED" if v["allowed"] else "forbidden", v["top_half_median"],
                v["random_half_median_p50"], v["top_half_percentile"]))
    if not any_allowed:
        L.append("  -> no 'best spreads' list: ranking is forbidden everywhere; only the rule-based passes below.")
    L.append("")
    L.append("5. THE RULE: stationary = era pass (OOS both ways + beta drift under both SEs) with HL < %d in both directions, in >= 2 eras of 3" % HL_MAX)
    st = stationary_pairs(E)
    L.append("  stationary pairs: %s" % (", ".join("%s [%s]" % (k, "+".join(g)) for k, g in st) or "NONE"))
    ep = [(e, k) for e in ERA_ORDER if e in E for k, v in sorted(E[e]["pairs"].items()) if v["era_pass"]]
    L.append("  era passes (any era): %s" % (", ".join("%s %s" % (e, k) for e, k in ep) or "none"))
    for e, k in ep:
        v = E[e]["pairs"][k]
        sing = {jud: float(np.median([x for x in (E[e]["single"][s].get("tail_" + jud, {}).get("alpha_med") for s in SYMBOLS) if x is not None]))
                for jud in ("A", "B")}
        for sel, jud in (("A", "B"), ("B", "A")):
            t = v.get("tail_%s%s" % (sel, jud)) or {}
            L.append("    %s %s %s->%s: spread tail alpha_med %s band %s vs median single leg %s (difference %s); HL %s" % (
                e, k, sel, jud, _f(t.get("alpha_med")), t.get("band"), _f(sing[jud]),
                _f((t.get("alpha_med") - sing[jud]) if t.get("alpha_med") is not None else None), _f(v["oos_%s%s" % (sel, jud)]["hl"], 0)))
    L.append("")
    L.append("WHAT THE NEGATIVE MEANS (the answer to accept (6), read against the controls):")
    oos = {e: sum(v["oos_both"] for v in E[e]["pairs"].values()) for e in ERA_ORDER if e in E}
    L.append("  * out-of-sample stationarity both ways (the test WITHOUT the beta-drift rule): %s of 55 pairs; the negative control expects %s;"
             % (", ".join("%s %d" % (e, v) for e, v in oos.items()), ", ".join("%s %.2f" % (e, 55 * NEG[e]["oos_both"]) for e in oos if e in NEG)))
    curve_oos = {h: [POS[e]["curve"][h]["oos_both"] for e in ERA_ORDER if e in POS and POS[e].get("curve")] for h in (str(x) for x in PLANT_CURVE)}
    L.append("    the same test finds planted spreads of half-life %s on %s of 11 (early/mid/ours) - so a spread reverting with a half-life of about"
             % ("/".join(h.rstrip("0").rstrip(".") for h in curve_oos), " | ".join("/".join(str(v) for v in vs) for vs in curve_oos.values())))
    L.append("    20 sample days or less would have been seen; one of 40 days mostly would not (ГРАНИЦА КОРПУСА: an era half is 530-930 sample days).")
    L.append("  * the beta-drift rule as specified (drift between halves under each half's own SE) passes even half-life-5 plants on only")
    L.append("    %s of 11 (early/mid/ours): two honest estimates differ by more than one SE about half the time by construction. It did not decide"
             % "/".join(str(POS[e]["curve"][str(PLANT_CURVE[0])]["era_pass"]) for e in ERA_ORDER if e in POS and POS[e].get("curve")))
    L.append("    anything here (no pair reached it), but a future positive census must not lean on it.")
    L.append("  * the tail mechanism of P5: a PLANTED half-life-20 spread reads an excursion alpha_med only 0.1-0.2 above the single legs on the")
    L.append("    hourly-anchor scale (section 3), far from the +1.0 the prediction expected: at that reversion the trips that matter for a ladder")
    L.append("    are still random-walk trips. P5 is not scorable on the real data (nothing passed), and the planted control says it would have missed.")
    L.append("")
    L.append("6. PREDICTIONS (registered 02.11.2026 before any number; docs/tasks.yaml T-631 predict_1102)")
    for (pid, p, text), (_pid, word, why) in zip(PRED, score(E, NEG)):
        L.append("  (%s) p=%.2f %s" % (pid, p, text))
        L.append("       -> %s: %s" % (word, why))
    L.append("")
    L.append("7. LIMITS")
    L.append("  ГРАНИЦА КОРПУСА: the 11 symbols are what the history tick cache holds (downloading more needs the operator's word); 55 pairs of")
    L.append("    11 legs share currencies, so they are far fewer than 55 independent tries; three eras are three observations per pair.")
    L.append("  ГРАНИЦА КОРПУСА: X is the alphabetically first symbol of a pair (the dependent side of the OLS); Engle-Granger is not symmetric")
    L.append("    in the choice, the other orientation is not run.")
    L.append("  ГРАНИЦА КОРПУСА: the minute grid keeps the minute's last mid; the spread's minute path is built only on minutes both legs carry.")
    return "\n".join(L) + "\n"


def census_path(era: str) -> str:
    return os.path.join(CACHE, "census_%s.json" % era)


def _jd(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


# ============================================================================== self-test
def self_test() -> int:
    fails = []

    def check(ok, what):
        print(("  ok   " if ok else "  FAIL ") + what)
        if not ok:
            fails.append(what)

    rng = np.random.default_rng(31)
    check(abs(crit(1, "5%", 10 ** 9) - (-2.86154)) < 1e-6 and abs(crit(2, "5%", 10 ** 9) - (-3.33613)) < 1e-6
          and crit(1, "5%", 100) < crit(1, "5%", 1000), "MacKinnon: asymptotic 5 percent values -2.862 (ADF) / -3.336 (EG, N=2); small samples stricter")
    # ADF on random walks: the size at 5 percent; on an OU: the power
    rw = [adf_fixed(np.cumsum(rng.normal(0, 1, 400)), maxlag=4)["reject"] for _ in range(300)]
    check(0.02 <= np.mean(rw) <= 0.09, "ADF size: a random walk rejects at the 5 percent value %.3f of 300 draws (expected near 0.05)" % np.mean(rw))
    from scipy.signal import lfilter
    phi = 0.5 ** (1.0 / 20.0)
    ou = [adf_fixed(lfilter([1.0], [1.0, -phi], rng.normal(0, 1, 1000)), maxlag=4)["reject"] for _ in range(100)]
    check(np.mean(ou) >= 0.9, "ADF power: an OU with half-life 20 rejects on %.2f of 100 draws of 1000 samples" % np.mean(ou))
    egr = [eg(np.cumsum(rng.normal(0, 1, 400)), np.cumsum(rng.normal(0, 1, 400)), maxlag=4)["reject"] for _ in range(300)]
    check(0.02 <= np.mean(egr) <= 0.09, "EG size: two independent walks reject at the N=2 5 percent value %.3f of 300 draws" % np.mean(egr))
    nc = [adf(np.cumsum(rng.normal(0, 1, 400)), const=False, maxlag=4)["stat"] < -1.94 for _ in range(300)]
    check(0.02 <= np.mean(nc) <= 0.09, "ADF without a constant: a random walk falls below the no-constant 5 percent value -1.94 on %.3f of 300 draws" % np.mean(nc))
    # half-life recovery and Hurst
    s = lfilter([1.0], [1.0, -phi], rng.normal(0, 1, 20000))
    hl = half_life(s)
    check(hl is not None and 17.0 < hl < 23.5, "half-life: an OU planted at 20 is recovered as %.1f" % (hl or -1))
    check(half_life(np.cumsum(rng.normal(0, 1, 5000)) + 0.0) is None or half_life(np.cumsum(rng.normal(0, 1, 5000))) > 200,
          "half-life: a random walk has none (or a very long one)")
    h_rw = hurst_vr(np.cumsum(rng.normal(0, 1, 20000)))
    h_ou = hurst_vr(s)
    h_ou5 = hurst_vr(lfilter([1.0], [1.0, -0.5 ** (1.0 / 5.0)], rng.normal(0, 1, 20000)))
    # the variance ratio over 1..64 is a WEAK sign of a 20-sample half-life: such an OU still walks at lags 1..8 (0.42 on seed 31)
    check(0.45 < h_rw < 0.55 and h_ou < h_rw - 0.05 and h_ou5 < 0.3,
          "Hurst: random walk %.3f near 0.5; OU half-life 20 %.3f only a little below (a weak sign); OU half-life 5 %.3f far below" % (h_rw, h_ou, h_ou5))
    # beta SE by blocks, and a planted pair passes the whole pair census while two walks do not
    y = np.cumsum(rng.normal(0, 0.01, 3000))
    x = 0.5 + 0.8 * y + lfilter([1.0], [1.0, -phi], rng.normal(0, 0.005, 3000))
    r = pair_era(x, y, 1500, maxlag=6)
    check(r["oos_both"] and abs(r["eg_A"]["beta"] - 0.8) < 0.15 and r["hl_ok"] and r["se_A"] is not None
          and r["era_pass"] == (r["beta_drift"] < r["se_A"] and r["beta_drift"] < r["se_B"]),
          "pair census: a planted OU pair rejects out of sample both ways (beta %.3f / %.3f; drift %.3f against SE %.3f / %.3f -> pass %s; the power of"
          " the drift rule is measured by the positive control, not asserted)" % (r["eg_A"]["beta"], r["eg_B"]["beta"], r["beta_drift"], r["se_A"] or -1, r["se_B"] or -1, r["era_pass"]))
    check(se_block_len(s[:600]) >= 3 * 17 and se_block_len(np.cumsum(rng.normal(0, 1, 600))) >= 100, "bootstrap block: 3 x the residual half-life, a fifth of the half for a walk")
    nr = sum(pair_era(np.cumsum(rng.normal(0, 0.01, 1200)), np.cumsum(rng.normal(0, 0.01, 1200)), 600, maxlag=6)["era_pass"] for _ in range(40))
    check(nr <= 2, "pair census: two independent walks pass on %d of 40 draws" % nr)
    check(bloc_pair("AUDCAD", "NZDUSD") and not bloc_pair("EURUSD", "AUDCAD") and not bloc_pair("GBPCHF", "USDJPY"), "bloc: both symbols carry AUD, NZD or CAD")
    # scoring on a fake census
    E = {}
    for e in ERA_ORDER:
        single = {s: {"hurst": 0.5, "reject": False, "tail_A": {"alpha_med": 1.1}, "tail_B": {"alpha_med": 1.1}} for s in SYMBOLS}
        pairs = {}
        for a, b in itertools.combinations(SYMBOLS, 2):
            ok = (a, b) == ("AUDCAD", "NZDCHF")
            pairs["%s-%s" % (a, b)] = {"eg_both": ok, "era_pass": ok, "hl_ok": ok, "tail_AB": {"alpha_med": 2.5}, "tail_BA": {"alpha_med": 2.4}}
        E[e] = {"single": single, "pairs": pairs, "rank": {"AB": {"rho": 0.1}, "BA": {"rho": 0.2}}}
    NEG = {e: {"eg_both": 0.01} for e in ERA_ORDER}
    sc = dict((a, b) for a, b, _c in score(E, NEG))
    check(sc == {"P1": "HIT", "P2": "HIT", "P3": "MISS", "P4": "HIT", "P5": "HIT", "P6": "HIT"},
          "scoring: a fake census with one bloc pair passing everywhere scores P3 MISS and the rest HIT (%s)" % sc)
    print("T-631 self-test: %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 0 if not fails else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--compute", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--eras", default=",".join(ERA_ORDER))
    ap.add_argument("--no-tails", action="store_true")
    ap.add_argument("--positive", action="store_true", help="recompute only the positive control of the cached census eras")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    eras = [e for e in a.eras.split(",") if e]
    log = lambda s: print(s, flush=True)                      # noqa: E731
    if a.compute:
        os.makedirs(CACHE, exist_ok=True)
        for e in eras:
            R = compute_era(e, log=log, with_tails=not a.no_tails)
            R["positive"] = positive_control(e, R, log=log)
            with io.open(census_path(e), "w", encoding="utf-8") as f:
                json.dump(R, f, indent=1, default=_jd)
            log("[T-631] written %s" % census_path(e))
    if a.positive:
        for e in eras:
            with io.open(census_path(e), encoding="utf-8") as f:
                R = json.load(f)
            R["positive"] = positive_control(e, R, log=log)
            with io.open(census_path(e), "w", encoding="utf-8") as f:
                json.dump(R, f, indent=1, default=_jd)
            log("[T-631] positive control rewritten in %s" % census_path(e))
    if a.report:
        E = {}
        for e in ERA_ORDER:
            if os.path.exists(census_path(e)):
                with io.open(census_path(e), encoding="utf-8") as f:
                    E[e] = json.load(f)
        NEG = negative_control(E)
        POS = {e: E[e].get("positive", {}) for e in E}
        txt = render(E, NEG, POS)
        print(txt)
        if a.write:
            out = a.write if os.path.isabs(a.write) else os.path.join(ROOT, a.write)
            io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
            with io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8", newline="\n") as f:
                json.dump({"eras": E, "negative": NEG, "scores": [{"id": x, "word": y, "why": z} for x, y, z in score(E, NEG)],
                           "built": time.strftime("%Y-%m-%d %H:%M")}, f, indent=1, default=_jd, ensure_ascii=False)
            print("[T-631] written %s and .json" % out)
    if not (a.compute or a.report or a.positive):
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
