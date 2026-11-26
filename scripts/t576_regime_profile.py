#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-576 / E3: THE REGIME OF THE MARKET by era and by window, and what of the floor gap it can predict (09.10.2026). ZERO engine runs: hourly rate files (MT5-style bars, bid) are read.

QUESTION. E1: the floor of unselected settings is lower on our tape for 10 pairs of 10. E2: named shocks do not explain it. Is it the MOVEMENT of the price itself - smaller adverse excursions,
a market that returns, fewer trends - and how much of the gap between the old windows and ours do such features predict OUT OF SAMPLE?

FEATURES (dimensionless: price units divided by the pair's pooled median daily range over its whole history, so that eras and pairs are comparable):
 range_mean (mean daily range), range_cv (dispersion of the daily range), quiet_share (days under half of the pooled median range), vol_h (std of consecutive-hour changes), drift_abs_yr
 (net move over the window per year), exc_start (largest excursion from the first bar), span (high minus low of the window), vr24 and vr120 (variance ratio of 24 and 120 consecutive-hour
 changes: below 1 the market returns, above 1 it trends), er120 (mean efficiency ratio of 120 changes), jump_yr (hourly changes beyond 4 pooled sigmas per year), exc120_q99, exc480_q99,
 exc480_q999 (quantiles of the ADVERSE EXCURSION over the next 120 / 480 bars from every bar, up and down pooled). The lab champions re-count their step by the volatility, so the same
 three excursions are also taken in units of the TRAILING mean daily range (20 days before the bar): nexc120_q99, nexc480_q99, nexc480_q999 (added after the first mini-run, not registered).

PART A (eras): features of early / mid / ours per pair against the floor outcomes of E1/E2 (unselected median floor, champion floor): the Spearman rho of each feature's change with the log floor gap,
and a PERMUTATION null of the strongest |rho| over all features (the family-wise p: with fifteen features one strong rho is expected by chance).
PART B (windows): the 168 rolling windows of T-531 (champions, out of sample): the log floor of a window on its features with a leg effect; models fixed BEFORE the count (M1 exc480_q99; M2 exc480_q99
and vr120; M3 all registered features, ridge lambda 10; M1n is the volatility-scaled M1, added later); leave-one-leg-out R2 within legs; the model trained on the OLD windows predicts OUR era: the
share of the gap it predicts (sum of predicted changes over the sum of actual changes of the log floor).
PART C: ours against the 5-95% band of the old windows of the same pair, for the six statistics of T-555.

Rules written into docs/ERA_STUDY_PLAN.md and docs/tasks.yaml T-576 (predict_1009e, 09.10 00:5x) BEFORE this file and before any number.

    python -X utf8 scripts/t576_regime_profile.py --report [--no-write] [--pair AUDCAD]   # docs/reports/T576_regime_profile.txt unless --no-write or --pair
    python -X utf8 scripts/t576_regime_profile.py --self-test
"""
from __future__ import annotations

import argparse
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

import era_decomposition as ED                                                               # noqa: E402
import t576_selection_share as E1                                                            # noqa: E402

DUKA = r"<DATA>\tick_cache_duka_hist"
ROBO = r"<DATA>\tick_cache"
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T576_regime_profile.txt")
H1_NAME = re.compile(r"^(?P<sym>[A-Z]+)_H1_(?P<d0>\d{4}-\d{2}-\d{2})_(?P<d1>\d{4}-\d{2}-\d{2})_[0-9a-f]+_rates\.parquet$")
WIN = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01"), "ours": ("2022-06-01", "2026-07-15")}
ERAS = ("early", "mid", "ours")
OLD = ("early", "mid")
MIN_DAY_BARS = 12                # a day with fewer hourly bars is a holiday stub, not a day
ATR_DAYS = 20                    # the trailing mean daily range that scales the volatility-scaled excursions
JUMP_SIGMAS = 4.0
QUIET_HALF = 0.5
T555 = ("range_mean", "range_cv", "vol_h", "drift_abs_yr", "exc_start", "quiet_share")   # the six statistics of T-555 in these names
BASE = ("range_mean", "range_cv", "quiet_share", "vol_h", "drift_abs_yr", "exc_start", "span", "vr24", "vr120", "er120", "jump_yr", "exc120_q99", "exc480_q99", "exc480_q999")
SCALED = ("nexc120_q99", "nexc480_q99", "nexc480_q999")
FEATURES = BASE + SCALED
LOG_FEATURES = ("range_mean", "range_cv", "vol_h", "exc_start", "span", "jump_yr", "exc120_q99", "exc480_q99", "exc480_q999") + SCALED   # positive scales: the change is a log ratio; the rest: a difference
MODELS = {"M1": ("exc480_q99",), "M2": ("exc480_q99", "vr120"), "M3": BASE, "M1n": ("nexc480_q99",)}
REGISTERED = ("M1", "M2", "M3")
RIDGE = 10.0
NULL_DRAWS = 5000
NULL_SEED = 1009
BAND = (5.0, 95.0)
MIN_OLD_WINDOWS = 5
# the thresholds of predict_1009e (registered before the count)
P_A_PAIRS, P_A_FEATURES = 4, 2
P_B_PAIRS = 6
P_C_R2 = 0.25
P_C_LO, P_C_HI = 0.15, 0.6


# ---------------------------------------------------------------------------------------------------------------- bars
class Bars:
    """Hourly bars: h (hours since the epoch), o, hi, lo, c as numpy arrays, sorted and unique."""

    def __init__(self, h, o, hi, lo, c):
        self.h, self.o, self.hi, self.lo, self.c = (np.asarray(x) for x in (h, o, hi, lo, c))

    def __len__(self):
        return len(self.h)

    def cut(self, a_h: int, b_h: int) -> "Bars":
        i0, i1 = int(np.searchsorted(self.h, a_h, side="left")), int(np.searchsorted(self.h, b_h, side="left"))
        return Bars(self.h[i0:i1], self.o[i0:i1], self.hi[i0:i1], self.lo[i0:i1], self.c[i0:i1])


def _hours(date: str) -> int:
    return int(dt.datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp() // 3600)


def merge_bars(parts: list) -> Bars:
    """One sorted bar set from several overlapping rate files (the first copy of a duplicate hour wins)."""
    h = np.concatenate([p.h for p in parts])
    order = np.argsort(h, kind="stable")
    h = h[order]
    keep = np.concatenate(([True], np.diff(h) > 0))
    cols = [np.concatenate([getattr(p, k) for p in parts])[order][keep] for k in ("o", "hi", "lo", "c")]
    return Bars(h[keep], *cols)


def read_rates(path: str) -> Bars:
    import pandas as pd
    df = pd.read_parquet(path, columns=["time", "open", "high", "low", "close"])
    t = df["time"].to_numpy(dtype="int64") // 3600
    return Bars(t, df["open"].to_numpy("float64"), df["high"].to_numpy("float64"), df["low"].to_numpy("float64"), df["close"].to_numpy("float64"))


def rate_files(root: str, sym: str) -> list:
    """[(d0, d1, path)] of the hourly rate files of the pair (names only, no stat: the caches hold thousands of files)."""
    out = []
    with os.scandir(root) as it:
        for e in it:
            m = H1_NAME.match(e.name)
            if m and m.group("sym") == sym:
                out.append((m.group("d0"), m.group("d1"), e.path))
    return sorted(out)


def load_pair(sym: str, duka_root: str = DUKA, robo_root: str = ROBO) -> dict:
    """{'old': Bars of the Dukascopy files that end before 2022-07, 'ours': Bars of the widest Robo file} for a pair."""
    old_parts = [read_rates(p) for d0, d1, p in rate_files(duka_root, sym) if d1 <= "2022-06-30"]
    robo = sorted(rate_files(robo_root, sym), key=lambda f: (dt.date.fromisoformat(f[1]) - dt.date.fromisoformat(f[0])).days)
    return {"old": merge_bars(old_parts) if old_parts else None, "ours": read_rates(robo[-1][2]) if robo else None}


def era_bars(series: dict, era: str):
    a, b = WIN[era]
    src = series["ours"] if era == "ours" else series["old"]
    return src.cut(_hours(a), _hours(b)) if src is not None else None


# ---------------------------------------------------------------------------------------------------------------- features
def daily(b: Bars):
    """(range, open) per day with at least MIN_DAY_BARS bars."""
    if len(b) == 0:
        return np.zeros(0), np.zeros(0)
    day = b.h // 24
    cut = np.flatnonzero(np.diff(day)) + 1
    s = np.concatenate(([0], cut))
    e = np.concatenate((cut, [len(b)]))
    keep = (e - s) >= MIN_DAY_BARS
    return (np.maximum.reduceat(b.hi, s) - np.minimum.reduceat(b.lo, s))[keep], b.o[s][keep]


def changes(b: Bars) -> np.ndarray:
    """Close-to-close changes between CONSECUTIVE hourly bars (a weekend or a hole is not a move)."""
    if len(b) < 2:
        return np.zeros(0)
    return np.diff(b.c)[np.diff(b.h) == 1]


def fwd_extreme(x: np.ndarray, n: int, kind: str) -> np.ndarray:
    """out[i] = max (kind 'max') or min (kind 'min') of x[i:i+n], for i = 0 .. len(x) - n."""
    import pandas as pd
    s = pd.Series(x[::-1]).rolling(n, min_periods=n)
    r = (s.max() if kind == "max" else s.min()).to_numpy()[::-1]
    return r[: len(x) - n + 1]


def excursions(b: Bars, n: int) -> np.ndarray:
    """Adverse excursion over the next n bars from every bar's open, up and down pooled (price units)."""
    if len(b) < n:
        return np.zeros(0)
    m = len(b) - n + 1
    up = fwd_extreme(b.hi, n, "max") - b.o[:m]
    dn = b.o[:m] - fwd_extreme(b.lo, n, "min")
    return np.concatenate((up, dn))


def trailing_range(b: Bars, days: int = ATR_DAYS) -> np.ndarray:
    """Per bar: the mean daily range of the `days` full days BEFORE the bar's day (nan before enough days exist)."""
    if len(b) == 0:
        return np.zeros(0)
    import pandas as pd
    day = b.h // 24
    cut = np.flatnonzero(np.diff(day)) + 1
    s = np.concatenate(([0], cut))
    e = np.concatenate((cut, [len(b)]))
    rng = np.maximum.reduceat(b.hi, s) - np.minimum.reduceat(b.lo, s)
    rng = np.where((e - s) >= MIN_DAY_BARS, rng, np.nan)
    tr = pd.Series(rng).rolling(days, min_periods=max(5, days // 2)).mean().shift(1).to_numpy()
    return np.repeat(tr, e - s)


def scaled_excursions(b: Bars, n: int) -> np.ndarray:
    """The adverse excursions of excursions(b, n) divided by the trailing mean daily range at the bar (bars without one are dropped)."""
    if len(b) < n:
        return np.zeros(0)
    m = len(b) - n + 1
    tr = trailing_range(b)[:m]
    up = (fwd_extreme(b.hi, n, "max") - b.o[:m]) / tr
    dn = (b.o[:m] - fwd_extreme(b.lo, n, "min")) / tr
    v = np.concatenate((up, dn))
    return v[np.isfinite(v)]


def variance_ratio(d: np.ndarray, k: int) -> float:
    """Var of the k-sums of consecutive changes (overlapping) / (k x Var of one change); nan when undefined."""
    if len(d) < 3 * k:
        return float("nan")
    v1 = float(np.var(d, ddof=1))
    if v1 <= 0:
        return float("nan")
    cs = np.concatenate(([0.0], np.cumsum(d)))
    sk = cs[k:] - cs[:-k]
    return float(np.var(sk, ddof=1)) / (k * v1)


def efficiency_ratio(d: np.ndarray, k: int) -> float:
    """Mean over rolling windows of k changes of |sum| / sum of |change|; nan when there is no full window or no movement."""
    if len(d) < k:
        return float("nan")
    cs = np.concatenate(([0.0], np.cumsum(d)))
    ca = np.concatenate(([0.0], np.cumsum(np.abs(d))))
    num = np.abs(cs[k:] - cs[:-k])
    den = ca[k:] - ca[:-k]
    ok = den > 0
    return float(np.mean(num[ok] / den[ok])) if ok.any() else float("nan")


def pooled_refs(parts: list) -> dict:
    """The units of a pair: the median daily range and the std of hourly changes over ALL its bars."""
    dr = np.concatenate([daily(p)[0] for p in parts if p is not None and len(p)])
    ch = np.concatenate([changes(p) for p in parts if p is not None and len(p)])
    return {"range": float(np.median(dr)), "sigma": float(np.std(ch, ddof=1))}


def features(b: Bars, refs: dict) -> dict:
    """The feature dict of one window (nan where undefined)."""
    nan = float("nan")
    out = {k: nan for k in FEATURES}
    if len(b) < 24 * 5:
        return out
    ref = refs["range"]
    dr, _d0 = daily(b)
    d = changes(b)
    years = (b.h[-1] - b.h[0] + 1) / (24.0 * 365.25)
    if len(dr) >= 2:
        out["range_mean"] = float(dr.mean()) / ref
        out["range_cv"] = float(dr.std(ddof=1) / dr.mean()) if dr.mean() > 0 else nan
        out["quiet_share"] = float(np.mean(dr < QUIET_HALF * ref))
    if len(d) >= 2:
        out["vol_h"] = float(d.std(ddof=1)) / ref
        out["jump_yr"] = float(np.sum(np.abs(d) > JUMP_SIGMAS * refs["sigma"])) / years
    out["drift_abs_yr"] = abs(float(b.c[-1]) - float(b.o[0])) / ref / years
    out["exc_start"] = max(float(b.hi.max()) - float(b.o[0]), float(b.o[0]) - float(b.lo.min())) / ref
    out["span"] = (float(b.hi.max()) - float(b.lo.min())) / ref
    out["vr24"], out["vr120"] = variance_ratio(d, 24), variance_ratio(d, 120)
    out["er120"] = efficiency_ratio(d, 120)
    for name, n, q in (("exc120_q99", 120, 0.99), ("exc480_q99", 480, 0.99), ("exc480_q999", 480, 0.999)):
        ex = excursions(b, n)
        out[name] = float(np.quantile(ex, q)) / ref if len(ex) else nan
    for name, n, q in (("nexc120_q99", 120, 0.99), ("nexc480_q99", 480, 0.99), ("nexc480_q999", 480, 0.999)):
        ex = scaled_excursions(b, n)
        out[name] = float(np.quantile(ex, q)) if len(ex) else nan
    return out


# ---------------------------------------------------------------------------------------------------------------- statistics
def ranks(x) -> np.ndarray:
    """Average ranks (ties share the mean rank), 1-based."""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="stable")
    r = np.empty(len(x))
    i = 0
    while i < len(x):
        j = i
        while j + 1 < len(x) and x[order[j + 1]] == x[order[i]]:
            j += 1
        r[order[i:j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    return r


def spearman(x, y) -> float:
    """Spearman rank correlation; nan when a side is constant or there are fewer than 3 points."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return float("nan")
    return float(np.corrcoef(ranks(x), ranks(y))[0, 1])


def delta(feature: str, v_era: float, v_ours: float) -> float:
    """The change of a feature from OUR era to an old one: a log ratio for positive scales, a difference otherwise."""
    if feature in LOG_FEATURES:
        if not (v_era > 0 and v_ours > 0):
            return float("nan")
        return math.log(v_era / v_ours)
    return v_era - v_ours


def permutation_p(table: dict, y, draws: int = NULL_DRAWS, seed: int = NULL_SEED) -> dict:
    """table: {feature: changes over the points}; y: the outcome changes. -> {rho, max_abs, max_feature, p_family, n}. The null shuffles y over the points; the statistic is the strongest |rho|."""
    names = sorted(table)
    y = np.asarray(y, dtype=float)
    rho = {k: spearman(table[k], y) for k in names}
    valid = [k for k in names if not math.isnan(rho[k])]
    if not valid:
        return {"rho": rho, "max_abs": float("nan"), "max_feature": None, "p_family": float("nan"), "n": len(y)}
    mx = max(valid, key=lambda k: abs(rho[k]))                                         # rank:ok - the strongest feature is reported, the null is built for exactly this maximum
    rng = np.random.RandomState(seed)
    rx = {k: ranks(table[k]) for k in valid}
    ge = 0
    for _ in range(draws):
        ry = ranks(rng.permutation(y))
        best = max(abs(float(np.corrcoef(rx[k], ry)[0, 1])) for k in valid)
        ge += 1 if best >= abs(rho[mx]) - 1e-12 else 0
    return {"rho": rho, "max_abs": abs(rho[mx]), "max_feature": mx, "p_family": (ge + 1) / (draws + 1), "n": len(y)}


def percentile_among(value: float, ref) -> float:
    ref = np.asarray([x for x in ref if not math.isnan(x)], dtype=float)
    if len(ref) == 0 or math.isnan(value):
        return float("nan")
    return 100.0 * (np.sum(ref < value) + 0.5 * np.sum(ref == value)) / len(ref)


def within_leg(rows: list, feats: tuple):
    """Rows of one fit: (leg, y, x). The leg-demeaned y and X (plain numpy)."""
    legs = sorted({r["leg"] for r in rows})
    X, y = [], []
    for leg in legs:
        sel = [r for r in rows if r["leg"] == leg]
        Y = np.array([r["y"] for r in sel], dtype=float)
        F = np.array([[r["x"][k] for k in feats] for r in sel], dtype=float)
        X.append(F - F.mean(axis=0))
        y.append(Y - Y.mean())
    return np.vstack(X), np.concatenate(y)


def ridge_fit(X: np.ndarray, y: np.ndarray, lam: float) -> np.ndarray:
    """Ridge on standardised columns; the coefficients are returned on the original scale (lam = 0: least squares)."""
    sd = X.std(axis=0, ddof=0)
    sd[sd == 0] = 1.0
    Z = X / sd
    beta = np.linalg.lstsq(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ y, rcond=None)[0]       # the minimum-norm solution: a constant column gets the coefficient 0, no crash
    return beta / sd


def lolo_r2(rows: list, feats: tuple, lam: float) -> dict:
    """Leave-one-leg-out R2 WITHIN legs: fit on the other legs, predict the deviations of the held-out leg from its own mean."""
    sse = sst = 0.0
    used = 0
    for leg in sorted({r["leg"] for r in rows}):
        train = [r for r in rows if r["leg"] != leg]
        test = [r for r in rows if r["leg"] == leg]
        if len({r["leg"] for r in train}) < 2 or len(test) < 3:
            continue
        Xt, yt = within_leg(train, feats)
        beta = ridge_fit(Xt, yt, lam)
        Xs, ys = within_leg(test, feats)
        sse += float(np.sum((ys - Xs @ beta) ** 2))
        sst += float(np.sum(ys ** 2))
        used += 1
    return {"r2": (1.0 - sse / sst) if sst > 0 else float("nan"), "legs": used}


def predict_ours(rows_old: list, ours: dict, feats: tuple, lam: float) -> dict:
    """Train on the old windows (leg effect removed), predict for each leg the change of the log floor of OUR era against the leg's mean over its old windows.
    ours: {leg: {'y': ln floor, 'x': features}}. -> {legs: {leg: (predicted, actual)}, share: sum predicted / sum actual}."""
    Xt, yt = within_leg(rows_old, feats)
    beta = ridge_fit(Xt, yt, lam)
    out = {}
    for leg, o in sorted(ours.items()):
        sel = [r for r in rows_old if r["leg"] == leg]
        if not sel:
            continue
        mx = np.array([np.mean([r["x"][k] for r in sel]) for k in feats])
        my = float(np.mean([r["y"] for r in sel]))
        out[leg] = (float(beta @ (np.array([o["x"][k] for k in feats]) - mx)), float(o["y"] - my))
    pred = sum(p for p, _a in out.values())
    act = sum(a for _p, a in out.values())
    return {"legs": out, "share": (pred / act) if act != 0 else float("nan")}


# ---------------------------------------------------------------------------------------------------------------- the analysis of the pairs
def era_features(series: dict):
    """({era: features}, refs) of a pair on the three common windows."""
    refs = pooled_refs([series["old"], series["ours"]])
    out = {}
    for era in ERAS:
        b = era_bars(series, era)
        out[era] = features(b, refs) if b is not None and len(b) else None
    return out, refs


def window_rows(sym: str, windows: list, series: dict, refs: dict) -> list:
    """Rolling-window rows of one leg: [{leg, y (ln floor), x (features), start, end}] for the T-531 windows that the old bars cover."""
    rows = []
    for w in windows:
        if w["leg"] != sym or w["floor"] <= 0 or series.get("old") is None:
            continue
        b = series["old"].cut(_hours(w["start"]), _hours(w["end"]))
        if len(b) < 24 * 100:
            continue
        rows.append({"leg": sym, "y": math.log(w["floor"]), "x": features(b, refs), "start": w["start"], "end": w["end"]})
    return rows


def part_a(per: dict, eras_t: dict, fresh_med: dict, draws: int = NULL_DRAWS) -> dict:
    """Changes of the features and of the log floors, old era against ours, for every pair and old era with data; the permutation null for each outcome."""
    pts = []
    for sym in sorted(per):
        fe = per[sym]["features"]
        if fe.get("ours") is None:
            continue
        co = eras_t["ours"]["legs"].get(sym) if "ours" in eras_t else None
        for era in OLD:
            ch = eras_t[era]["legs"].get(sym) if era in eras_t else None
            if fe.get(era) is None or not ch or not co or ch["floor"] <= 0 or co["floor"] <= 0:
                continue
            fm = fresh_med.get(sym, {})
            dfresh = math.log(fm[era] / fm["ours"]) if era in fm and "ours" in fm and fm[era] > 0 and fm["ours"] > 0 else float("nan")
            pts.append({"sym": sym, "era": era, "dchamp": math.log(ch["floor"] / co["floor"]), "dfresh": dfresh, "d": {k: delta(k, fe[era][k], fe["ours"][k]) for k in FEATURES}})
    out = {"points": pts}
    for name in ("dchamp", "dfresh"):
        idx = [i for i, p in enumerate(pts) if not math.isnan(p[name])]
        y = [pts[i][name] for i in idx]
        tab = {k: [pts[i]["d"][k] for i in idx] for k in FEATURES}
        good = [k for k in FEATURES if idx and not any(math.isnan(v) for v in tab[k])]
        out[name] = permutation_p({k: tab[k] for k in good}, y, draws=draws) if len(y) >= 6 and good else None
    return out


def fit_models(rows_all: list, per: dict, eras_t: dict) -> dict:
    """Every model: leave-one-leg-out R2 within legs on the old windows and the share of the gap to OUR era (champion floors of T-508) that it predicts."""
    rows = [r for r in rows_all if all(not math.isnan(v) for v in r["x"].values())]
    ours = {}
    for sym, d in per.items():
        fe = d["features"].get("ours")
        leg = eras_t["ours"]["legs"].get(sym) if "ours" in eras_t else None
        if fe is None or leg is None or leg["floor"] <= 0 or any(math.isnan(v) for v in fe.values()):
            continue
        ours[sym] = {"x": fe, "y": math.log(leg["floor"])}
    out = {}
    for name, feats in MODELS.items():
        lam = RIDGE if name == "M3" else 0.0
        if len({r["leg"] for r in rows}) < 3:
            out[name] = {"r2": float("nan"), "share": float("nan"), "legs": {}, "feats": feats, "lam": lam}
            continue
        fit = lolo_r2(rows, feats, lam)
        pr = predict_ours(rows, ours, feats, lam)
        out[name] = {"r2": fit["r2"], "share": pr["share"], "legs": pr["legs"], "feats": feats, "lam": lam}
    return out


def judge(per: dict, rows_all: list, models: dict) -> dict:
    """predict_1009e against the numbers."""
    outs, b_pairs, b_n = {}, [], 0
    for sym in sorted(per):
        fe = per[sym]["features"].get("ours")
        old = [r["x"] for r in rows_all if r["leg"] == sym]
        if fe is None or len(old) < MIN_OLD_WINDOWS:
            continue
        n = 0
        for k in T555:
            p = percentile_among(fe[k], [o[k] for o in old])
            if not math.isnan(p) and (p < BAND[0] or p > BAND[1]):
                n += 1
        outs[sym] = n
        vr = [o["vr24"] for o in old if not math.isnan(o["vr24"])]
        if vr and not math.isnan(fe["vr24"]):
            b_n += 1
            if fe["vr24"] < statistics.median(vr):
                b_pairs.append(sym)
    a_pairs = [s for s, n in outs.items() if n >= P_A_FEATURES]
    m1 = models.get("M1") or {}
    r2, share = m1.get("r2", float("nan")), m1.get("share", float("nan"))
    return {"a": (len(a_pairs) >= P_A_PAIRS, len(a_pairs), len(outs), outs), "b": (len(b_pairs) >= P_B_PAIRS, len(b_pairs), b_n),
            "c": (not math.isnan(r2) and r2 >= P_C_R2 and not math.isnan(share) and P_C_LO <= share <= P_C_HI, r2, share)}


# ---------------------------------------------------------------------------------------------------------------- the report
def _f(v, spec="%.2f", none="-"):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return none
    return spec % (round(v, 9) + 0.0)


def feature_summary(per: dict) -> list:
    """Per feature: the median change (old era against ours) and the number of pairs where OUR era is lower, for early and mid."""
    rows = []
    for k in FEATURES:
        cells = {}
        for era in OLD:
            ds = [delta(k, per[s]["features"][era][k], per[s]["features"]["ours"][k]) for s in sorted(per)
                  if per[s]["features"].get(era) is not None and per[s]["features"].get("ours") is not None]
            ds = [d for d in ds if not math.isnan(d)]
            cells[era] = (statistics.median(ds) if ds else float("nan"), sum(1 for d in ds if d > 0), len(ds))
        rows.append((k, cells))
    return rows


def render(per: dict, rows_all: list, eras_t: dict, fresh_med: dict, now: str, draws: int = NULL_DRAWS) -> str:
    from provenance import stamp
    syms = sorted(per)
    a = part_a(per, eras_t, fresh_med, draws=draws)
    models = fit_models(rows_all, per, eras_t)
    J = judge(per, rows_all, models)
    L = ["T-576 / E3: РЕЖИМ РЫНКА ПО ЭПОХАМ И ОКНАМ И ТО, ЧТО ОН ПРЕДСКАЗЫВАЕТ В РАЗРЫВЕ ПОЛА (scripts/t576_regime_profile.py --report, %s)" % now,
         stamp(profile="нет (часовые ряды bid, прогонов движка не было)", units={"ног": len(syms), "окон T-531": len(rows_all), "признаков": len(FEATURES), "эпох": 3},
               window="2010-05-20..2026-07-15", source="часовые файлы rates Dukascopy и Робо, docs/reports/T531_rolling_floor.txt, docs/reports/T508_portfolio_duka9.txt, logs/t509"),
         "",
         "ВОПРОС: проявляется ли разрыв пола (E1: пол неотобранных настроек ниже на ours у 10 пар из 10; E2: названные потрясения его не объясняют) в самом ДВИЖЕНИИ цены - меньшие неблагоприятные ходы,",
         "возвратность, меньше трендов - и какую долю разрыва такие признаки предсказывают ВНЕ ВЫБОРКИ. Единица: суточный размах пары за всю её историю (медиана); три признака 'nexc' - в единицах",
         "скользящего среднего суточного размаха за %d дней до бара (чемпионы пересчитывают шаг по волатильности; признаки nexc добавлены после первого мини-прогона, в предсказание не входили)." % ATR_DAYS,
         "",
         "1. ПРИЗНАКИ ПО ЭПОХАМ, СВОДКА: медиана по парам изменения от ours к старой эпохе (log отношения для масштабов, разность для остальных) и число пар, где в ours признак НИЖЕ",
         "   признак            early: медиана  ours ниже  из     mid: медиана  ours ниже  из"]
    for k, cells in feature_summary(per):
        e, m = cells["early"], cells["mid"]
        L.append("   %-16s  %13s  %9d  %2d  %12s  %9d  %2d" % (k, _f(e[0], "%+.3f"), e[1], e[2], _f(m[0], "%+.3f"), m[1], m[2]))
    L += ["", "2. ПРИЗНАКИ ПО ПАРАМ (значения early / mid / ours)",
          "   пара     " + "".join("%-22s" % k for k in ("range_mean", "quiet_share", "exc_start", "span", "vr24", "jump_yr", "exc480_q99", "nexc480_q99"))]
    for s in syms:
        fe = per[s]["features"]
        cells = []
        for k in ("range_mean", "quiet_share", "exc_start", "span", "vr24", "jump_yr", "exc480_q99", "nexc480_q99"):
            cells.append("%-22s" % "/".join(_f(fe[e][k]) if fe.get(e) else "-" for e in ERAS))
        L.append("   %-7s  %s" % (s, "".join(cells)))
    pts = a["points"]
    L += ["", "3. ЧАСТЬ A - ЭПОХИ: изменение признака (старая эпоха против ours) и изменение логарифма пола; Spearman по %d точкам (пара x старая эпоха); нуль перестановок: самый сильный |rho| по всем %d признакам" % (len(pts), len(FEATURES))]
    for name, label in (("dchamp", "пол ЧЕМПИОНА (T-508)"), ("dfresh", "медианный пол НЕОТОБРАННЫХ (E1)")):
        r = a[name]
        if not r:
            L.append("   %s: точек мало, не считалось" % label)
            continue
        top = sorted((k for k in r["rho"] if not math.isnan(r["rho"][k])), key=lambda k: -abs(r["rho"][k]))[:6]       # rank:ok - the table is ordered for the reader, nothing is selected by it
        L.append("   %s: n = %d, самый сильный %s rho %s, семейный p нуля перестановок %.4f (%d перестановок)" % (label, r["n"], r["max_feature"], _f(r["rho"].get(r["max_feature"]), "%+.2f"), r["p_family"], NULL_DRAWS))
        L.append("      первые по |rho|: " + ", ".join("%s %+.2f" % (k, r["rho"][k]) for k in top))
    L += ["", "4. ЧАСТЬ B - ОКНА: модели логарифма пола чемпиона на признаки окна (эффект ноги вычтен); R2 с выбрасыванием одной ноги; доля разрыва до ours, которую предсказывает модель, обученная на СТАРЫХ окнах",
          "   (сумма предсказанных изменений логарифма пола ours против средней по старым окнам ноги / сумма фактических; фактический разрыв включает подгонку чемпиона на ours, E1: примерно 40%)",
          "   модель  признаки                          R2 (LOLO)  доля разрыва ours  регистрация"]
    for name in ("M1", "M2", "M3", "M1n"):
        m = models[name]
        L.append("   %-6s  %-32s  %9s  %17s  %s" % (name, ",".join(m["feats"])[:32] if name != "M3" else "все 14 базовых, ridge %.0f" % RIDGE, _f(m["r2"]), _f(m["share"]), "до счёта" if name in REGISTERED else "после мини-прогона"))
    m1 = models["M1"]
    L.append("   M1 по ногам (предсказано / факт изменения ln пола ours): " + "; ".join("%s %s/%s" % (s, _f(p, "%+.2f"), _f(f, "%+.2f")) for s, (p, f) in sorted(m1["legs"].items())))
    L += ["", "5. ЧАСТЬ C - ours против полосы %d-%d%% старых окон той же пары по шести признакам T-555 (число признаков вне полосы)" % BAND]
    L.append("   " + ", ".join("%s %d" % (s, n) for s, n in sorted(J["a"][3].items())))
    mark = {True: "СБЫЛОСЬ", False: "ПРОМАХ"}
    L += ["", "6. ПРЕДСКАЗАНИЕ predict_1009e (записано 09.10 до счёта) ПРОТИВ ЧИСЕЛ",
          "   (а) ours вне полосы старых окон не менее чем по %d из 6 признаков T-555 у %d пар из 9 и более: %s (у %d из %d)" % (P_A_FEATURES, P_A_PAIRS, mark[J["a"][0]], J["a"][1], J["a"][2]),
          "   (б) VR(24) ours ниже медианы старых окон у %d пар из 9 и более: %s (у %d из %d)" % (P_B_PAIRS, mark[J["b"][0]], J["b"][1], J["b"][2]),
          "   (в) модель M1: R2 не ниже %.2f и доля разрыва в пределах %.2f-%.2f: %s (R2 %s, доля %s)" % (P_C_R2, P_C_LO, P_C_HI, mark[J["c"][0]], _f(J["c"][1]), _f(J["c"][2])),
          "",
          "ЧИТАТЬ ТАК. Признак - не причина: он показывает, чем движение цены в нашей эпохе отличается, а связь с полом проверяется на других ногах и окнах (R2 с выбрасыванием ноги) и против перестановок.",
          "Окон T-531 около 168, но они перекрываются (старт раз в полгода при длине 4.1 года), независимых кусков истории около четырёх; точек в части A %d, пары связаны общими валютами." % len(pts),
          "ГРАНИЦА КОРПУСА: связь признаков с полом измерена на чемпионах, подобранных на ours (на старых окнах они вне выборки, на ours - внутри); ленты Dukascopy и Робо смешаны с эпохой.",
          "ДОЛГ T-576: признаки nexc и модель M1n добавлены после первого мини-прогона и не входят в предсказание; контроль ленты E4 и сведение долей E5 не сделаны."]
    return "\n".join(L) + "\n"


def run(write: bool = True, only: str | None = None, loader=None, portfolio_path: str | None = None, windows_path: str | None = None, cache_dir: str | None = None,
        out_path: str | None = None, draws: int = NULL_DRAWS):
    """(text, written). The loader of the hourly series is injected for the tests."""
    loader = loader or load_pair
    with io.open(portfolio_path or ED.SRC_PORTFOLIO, encoding="utf-8") as f:
        eras_t = ED.parse_portfolio(f.read())
    with io.open(windows_path or ED.SRC_WINDOWS, encoding="utf-8") as f:
        windows = ED.parse_windows(f.read())
    per, rows_all, skipped = {}, [], []
    for sym in sorted(eras_t["ours"]["legs"]) if "ours" in eras_t else []:
        if only and sym != only:
            continue
        try:
            series = loader(sym)
            fe, refs = era_features(series)
            per[sym] = {"features": fe, "refs": refs}
            rows_all += window_rows(sym, windows, series, refs)
        except Exception as ex:                                       # a pair that fails is named, the rest still count
            skipped.append("%s (%s: %s)" % (sym, type(ex).__name__, str(ex)[:80]))
    if not per:
        return "НЕТ ДАННЫХ: ни одной ноги не загружено (%s)\n" % ", ".join(skipped), False
    cd = cache_dir or E1.CACHE_DIR
    fresh_med = {}
    for sym in per:
        try:
            with io.open(os.path.join(cd, "metrics_fresh_%s.json" % sym), encoding="utf-8") as f:
                cells, years = E1.load_cells(json.load(f))
            fresh_med[sym] = {e: E1.era_stats({k: v for k, v in cells[e].items() if not k.startswith(E1.CHAMP)}, years[e])["floor_med"] for e in cells}
        except (OSError, KeyError, ValueError):
            fresh_med[sym] = {}
    text = render(per, rows_all, eras_t, fresh_med, dt.datetime.now().strftime("%d.%m.%Y %H:%M"), draws=draws)
    if skipped:
        text += "ПРОПУЩЕНЫ: %s\n" % "; ".join(skipped)
    do_write = write and not only
    if do_write:
        with io.open(out_path or OUT_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text, do_write


def _mk(o, hi, lo, c, h0=0):
    """Bars from lists, hourly and consecutive."""
    n = len(c)
    return Bars(np.arange(h0, h0 + n), np.array(o, dtype=float), np.array(hi, dtype=float), np.array(lo, dtype=float), np.array(c, dtype=float))


def _walk(closes, h0=0, spread=0.0):
    """Bars from closes: open = previous close, high and low widened by `spread` around the body."""
    c = np.asarray(closes, dtype=float)
    o = np.concatenate(([c[0]], c[:-1]))
    return Bars(np.arange(h0, h0 + len(c)), o, np.maximum(o, c) + spread, np.minimum(o, c) - spread, c)


def _ar1(phi, n, seed):
    rng = np.random.RandomState(seed)
    e = rng.normal(0.0, 1.0, n)
    d = np.zeros(n)
    for i in range(1, n):
        d[i] = phi * d[i - 1] + e[i]
    return d


def _fe(**kw):
    """A feature dict with every feature set (default 1.0) and the given overrides."""
    d = {k: 1.0 for k in FEATURES}
    d.update(kw)
    return d


def self_test() -> int:
    import contextlib
    import tempfile
    import warnings
    n = [0]
    bad = []

    def check(cond, msg):
        n[0] += 1
        if not cond:
            bad.append(msg)

    # ranks, Spearman, delta, percentile
    check(list(ranks([10, 20, 20, 30])) == [1.0, 2.5, 2.5, 4.0] and list(ranks([3, 1, 2])) == [3.0, 1.0, 2.0], "ranks: average ranks for ties, 1-based, for an unsorted list")
    check(abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-12 and abs(spearman([1, 2, 3, 4], [4, 3, 2, 1]) + 1.0) < 1e-12, "spearman: +1 for the same order, -1 for the reverse")
    check(math.isnan(spearman([1, 1, 1, 1], [1, 2, 3, 4])) and math.isnan(spearman([1, 2], [1, 2])), "spearman: a constant side or fewer than 3 points is nan")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            quiet = math.isnan(spearman([1, 1, 1, 1], [1, 2, 3, 4])) and math.isnan(spearman([1, 2, 3, 4], [2, 2, 2, 2]))
        except RuntimeWarning:
            quiet = False
    check(quiet, "spearman: a constant side on either axis is nan before any correlation is taken (no numpy warning)")
    check(abs(spearman([1, 2, 3, 4, 5], [1, 3, 2, 5, 4]) - 0.8) < 1e-12, "spearman: 0.8 for a known pair of orders")
    check(abs(delta("span", math.e, 1.0) - 1.0) < 1e-12 and delta("span", 0.0, 1.0) != delta("span", 0.0, 1.0) and delta("vr24", 0.9, 1.1) == 0.9 - 1.1, "delta: a log ratio for positive scales (nan for a non-positive side), a difference for the rest")
    check(percentile_among(3.0, [1.0, 2.0, 3.0, 4.0]) == 62.5 and math.isnan(percentile_among(1.0, [])) and math.isnan(percentile_among(float("nan"), [1.0])) and percentile_among(5.0, [1.0, float("nan")]) == 100.0, "percentile_among: half of the equal ones, nan values skipped, nan for an empty reference")
    check(_f(None) == "-" and _f(float("nan")) == "-" and _f(0.5) == "0.50" and _f(-1e-17, "%+.3f") == "+0.000", "_f: a dash for None and nan, no '-0.000'")
    # hours, merging, cutting
    check(_hours("1970-01-02") == 24 and _hours("2024-08-05") == 1722816000 // 3600, "_hours: UTC hours of a date")
    m = merge_bars([_mk([1, 2, 3], [1, 2, 3], [1, 2, 3], [1, 2, 3], 0), _mk([9, 3, 4], [9, 3, 4], [9, 3, 4], [9, 3, 4], 1)])
    check(list(m.h) == [0, 1, 2, 3] and list(m.c) == [1.0, 2.0, 3.0, 4.0], "merge_bars: sorted, one bar per hour, the first copy of a duplicate hour wins")
    cb = _mk(range(10), range(10), range(10), range(10), 100).cut(103, 107)
    check(list(cb.h) == [103, 104, 105, 106], "Bars.cut: hours in [a, b)")
    # daily, changes
    d3 = Bars(np.concatenate((np.arange(0, 24), np.arange(24, 34), np.arange(48, 72))), np.zeros(58), np.concatenate((np.full(24, 5.0), np.full(10, 9.0), np.full(24, 7.0))),
              np.concatenate((np.full(24, 1.0), np.full(10, 0.0), np.full(24, 2.0))), np.zeros(58))
    dr, d0 = daily(d3)
    check(list(dr) == [4.0, 5.0] and len(d0) == 2, "daily: the day with 10 bars is a stub and is dropped, the others give their range (4 and 5)")
    edge = Bars(np.concatenate((np.arange(0, 12), np.arange(24, 35))), np.zeros(23), np.concatenate((np.full(12, 3.0), np.full(11, 8.0))), np.zeros(23), np.zeros(23))
    check(list(daily(edge)[0]) == [3.0], "daily: a day with exactly 12 bars is a day, one with 11 is a stub")
    gap = Bars(np.array([0, 1, 2, 5, 6]), np.zeros(5), np.zeros(5), np.zeros(5), np.array([1.0, 2.0, 4.0, 8.0, 9.0]))
    check(list(changes(gap)) == [1.0, 2.0, 1.0] and len(changes(_mk([1], [1], [1], [1]))) == 0, "changes: only between consecutive hours (the jump from hour 2 to hour 5 is not a move)")
    check(np.allclose(daily(_mk([], [], [], []))[0], []), "daily: no bars, no days")
    # fwd_extreme and excursions against brute force
    rng = np.random.RandomState(7)
    x = rng.normal(size=40)
    for nn in (1, 3, 5, 40):
        bm = np.array([x[i:i + nn].max() for i in range(len(x) - nn + 1)])
        bn = np.array([x[i:i + nn].min() for i in range(len(x) - nn + 1)])
        check(np.allclose(fwd_extreme(x, nn, "max"), bm) and np.allclose(fwd_extreme(x, nn, "min"), bn), "fwd_extreme: the maximum and the minimum of the next %d values (brute force)" % nn)
    o = rng.normal(size=40)
    hi, lo = o + np.abs(rng.normal(size=40)), o - np.abs(rng.normal(size=40))
    cl = o + 0.5 * (hi - o) - 0.5 * (o - lo)
    eb = _mk(o, hi, lo, cl)
    ex = excursions(eb, 5)
    brute = [hi[i:i + 5].max() - o[i] for i in range(36)] + [o[i] - lo[i:i + 5].min() for i in range(36)]
    check(len(ex) == 72 and np.allclose(ex, brute), "excursions: up from the open to the highest high, down to the lowest low of the next 5 bars, pooled (brute force)")
    check(len(excursions(eb, 41)) == 0 and len(excursions(eb, 40)) == 2, "excursions: fewer bars than the horizon gives nothing; exactly the horizon gives one start")
    # variance ratio and efficiency ratio
    check(0.9 < variance_ratio(_ar1(0.0, 30000, 1), 24) < 1.1, "variance_ratio: independent changes give about 1")
    check(0.27 < variance_ratio(_ar1(-0.5, 30000, 2), 24) < 0.42, "variance_ratio: changes that return (phi -0.5) give about 1/3")
    check(2.5 < variance_ratio(_ar1(0.5, 30000, 3), 24) < 3.6, "variance_ratio: changes that continue (phi +0.5) give about 3")
    check(math.isnan(variance_ratio(np.arange(10.0), 24)) and math.isnan(variance_ratio(np.zeros(500), 24)), "variance_ratio: too short a series or no variance is nan")
    check(math.isnan(variance_ratio(_ar1(0.0, 50, 1), 24)) and not math.isnan(variance_ratio(_ar1(0.0, 72, 1), 24)), "variance_ratio: fewer than 3 x k changes is nan (50 for k = 24), exactly 3 x k is a number")
    check(efficiency_ratio(np.ones(50), 10) == 1.0 and efficiency_ratio(np.array([1.0, -1.0] * 20), 10) == 0.0, "efficiency_ratio: 1 for a straight line, 0 for an exact zigzag")
    check(math.isnan(efficiency_ratio(np.ones(5), 10)) and math.isnan(efficiency_ratio(np.zeros(50), 10)), "efficiency_ratio: no full window or no movement is nan")
    check(abs(efficiency_ratio(np.array([0.0] * 20 + [1.0] * 20), 10) - 1.0) < 1e-12, "efficiency_ratio: windows without any movement are left out of the mean (the others are 1)")
    check(abs(efficiency_ratio(np.array([1.0, 1.0, -1.0, 1.0]), 4) - 0.5) < 1e-12, "efficiency_ratio: |sum 2| / sum of |changes| 4 = 0.5")
    # the trailing range and the scaled excursions
    days = 40
    flat = Bars(np.arange(days * 24), np.full(days * 24, 100.0), np.full(days * 24, 101.0), np.full(days * 24, 99.0), np.full(days * 24, 100.0))
    tr = trailing_range(flat)
    check(len(tr) == days * 24 and np.isnan(tr[: 24 * 10]).all() and np.allclose(tr[24 * 10:], 2.0), "trailing_range: nan until 10 earlier days exist, then the mean daily range (2.0)")
    spike = Bars(flat.h, flat.o.copy(), flat.hi.copy(), flat.lo.copy(), flat.c.copy())
    spike.hi[24 * 20 + 3] = 121.0                                                      # day 20 gets a range of 22
    tr2 = trailing_range(spike)
    check(abs(tr2[24 * 20 + 5] - 2.0) < 1e-12 and abs(tr2[24 * 21 + 5] - (19 * 2.0 + 22.0) / 20.0) < 1e-9, "trailing_range: the range of a day enters the mean from the NEXT day only (shifted by one)")
    se = scaled_excursions(flat, 24)
    check(len(se) > 0 and np.allclose(se, 0.5), "scaled_excursions: constant bars of range 2 give an excursion of 1 price unit = 0.5 in units of the trailing range")
    check(len(scaled_excursions(flat, days * 24 + 1)) == 0, "scaled_excursions: fewer bars than the horizon gives nothing")
    # refs and features on a series whose numbers are known by hand: flat price 100, one bar of day 3 reaches 103
    fb = Bars(np.arange(10 * 24), np.full(240, 100.0), np.full(240, 100.0), np.full(240, 100.0), np.full(240, 100.0))
    fb.hi[3 * 24 + 5] = 103.0
    fb.hi[5 * 24 + 5] = 100.5
    fb.hi[7 * 24 + 5] = 100.45
    refs = {"range": 1.0, "sigma": 1.0}
    fe = features(fb, refs)
    check(abs(fe["range_mean"] - 0.395) < 1e-12 and abs(fe["quiet_share"] - 0.8) < 1e-12 and fe["exc_start"] == 3.0 and fe["span"] == 3.0,
          "features: mean daily range 0.395 (3 + 0.5 + 0.45 over 10 days), quiet share 0.8 (the day of exactly half the reference is not quiet, 0.45 is), excursion from the start 3, span 3")
    check(fe["drift_abs_yr"] == 0.0 and fe["vol_h"] == 0.0 and fe["jump_yr"] == 0.0, "features: no net move, no hourly change, no jumps on the flat series")
    check(abs(fe["range_cv"] - float(np.std([0, 0, 0, 3, 0, 0.5, 0, 0.45, 0, 0], ddof=1) / 0.395)) < 1e-12, "features: the dispersion of the daily range is std / mean (ddof 1)")
    check(math.isnan(fe["vr24"]) and math.isnan(fe["er120"]), "features: no variance in the changes, so no variance ratio and no efficiency ratio")
    steps = np.random.RandomState(21).normal(0.0, 0.1, 24 * 60)
    steps[100] += 1.0
    steps[500] -= 0.9
    steps[900] += 0.5
    rw = _walk(100.0 + np.cumsum(steps), spread=0.05)
    rrefs = {"range": 0.7, "sigma": 0.1}
    frw = features(rw, rrefs)
    dd = changes(rw)
    yrs = (rw.h[-1] - rw.h[0] + 1) / (24.0 * 365.25)
    check(abs(frw["range_mean"] - float(daily(rw)[0].mean()) / 0.7) < 1e-12, "features: range_mean is the mean daily range over the reference range")
    check(abs(frw["vol_h"] - float(np.std(dd, ddof=1)) / 0.7) < 1e-12, "features: vol_h is the std (ddof 1) of consecutive-hour changes over the reference range")
    check(abs(frw["jump_yr"] - float(np.sum(np.abs(dd) > 4.0 * 0.1)) / yrs) < 1e-9 and frw["jump_yr"] > 0, "features: jump_yr counts hourly changes beyond 4 reference sigmas per year")
    check(abs(frw["vr24"] - variance_ratio(dd, 24)) < 1e-12 and abs(frw["vr120"] - variance_ratio(dd, 120)) < 1e-12 and abs(frw["er120"] - efficiency_ratio(dd, 120)) < 1e-12, "features: vr24, vr120 and er120 are the variance ratios and the efficiency ratio of the consecutive-hour changes")
    check(abs(frw["exc120_q99"] - float(np.quantile(excursions(rw, 120), 0.99)) / 0.7) < 1e-12 and abs(frw["exc480_q99"] - float(np.quantile(excursions(rw, 480), 0.99)) / 0.7) < 1e-12
          and abs(frw["exc480_q999"] - float(np.quantile(excursions(rw, 480), 0.999)) / 0.7) < 1e-12, "features: the raw excursion quantiles over 120 and 480 bars, in reference ranges")
    check(abs(frw["nexc120_q99"] - float(np.quantile(scaled_excursions(rw, 120), 0.99))) < 1e-12 and abs(frw["nexc480_q99"] - float(np.quantile(scaled_excursions(rw, 480), 0.99))) < 1e-12
          and abs(frw["nexc480_q999"] - float(np.quantile(scaled_excursions(rw, 480), 0.999))) < 1e-12, "features: the volatility-scaled excursion quantiles")
    check(frw["exc480_q999"] >= frw["exc480_q99"] and frw["nexc480_q999"] >= frw["nexc480_q99"], "features: the 99.9% excursion is not below the 99%")
    down = _walk(100.0 - np.arange(24 * 40) * 0.1, spread=0.05)
    fdn = features(down, {"range": 2.4, "sigma": 0.1})
    check(fdn["drift_abs_yr"] > 0 and abs(fdn["drift_abs_yr"] - abs(down.c[-1] - down.o[0]) / 2.4 / ((24 * 40) / (24.0 * 365.25))) < 1e-9 and abs(fdn["exc_start"] - (down.o[0] - down.lo.min()) / 2.4) < 1e-9,
          "features: a falling price has a positive absolute drift and its excursion from the start is the fall")
    cb = np.full(240, 100.0)
    cb[50], cb[51] = 101.0, 100.0
    blip = _walk(cb)
    yb = (blip.h[-1] - blip.h[0] + 1) / (24.0 * 365.25)
    check(features(blip, {"range": 1.0, "sigma": 0.25})["jump_yr"] == 0.0 and abs(features(blip, {"range": 1.0, "sigma": 0.2})["jump_yr"] - 2.0 / yb) < 1e-9,
          "features: a change of exactly four sigmas is not a jump, one beyond it is (2 jumps per window years)")
    fe_short = features(_mk([1] * 110, [1] * 110, [1] * 110, [1] * 110), refs)
    check(all(math.isnan(v) for v in fe_short.values()) and not all(math.isnan(v) for v in features(_mk([1.0] * 120, [1.0] * 120, [1.0] * 120, [1.0] * 120), refs).values()),
          "features: a window shorter than 5 days (110 bars) is all nan, exactly 5 days (120 bars) is computed")
    trend = _walk(100.0 + np.arange(24 * 40) * 0.1, spread=0.05)
    ft = features(trend, {"range": 2.4, "sigma": 0.1})
    check(abs(ft["er120"] - 1.0) < 1e-9 and abs(ft["drift_abs_yr"] - abs(trend.c[-1] - trend.o[0]) / 2.4 / ((24 * 40) / (24.0 * 365.25))) < 1e-9, "features: efficiency ratio 1 on a straight trend; drift = |close - open| / range / years")
    check(set(fe) == set(FEATURES) and len(FEATURES) == len(set(FEATURES)) and set(T555) <= set(FEATURES), "FEATURES: unique names, and the six statistics of T-555 are among them")
    # pooled refs
    pr = pooled_refs([fb, None])
    check(pr["range"] == 0.0 and pr["sigma"] == 0.0, "pooled_refs: the flat series has a median daily range 0 and no hourly change (None is skipped)")
    pr2 = pooled_refs([_walk([100.0, 101.0, 100.0, 103.0] * 120, spread=0.0)])
    check(abs(pr2["sigma"] - float(np.std(changes(_walk([100.0, 101.0, 100.0, 103.0] * 120, spread=0.0)), ddof=1))) < 1e-12, "pooled_refs: the std of hourly changes has ddof 1")
    check(pr2["range"] == 3.0 and pr2["sigma"] > 0, "pooled_refs: a day that runs 100, 101, 100, 103 has a range of 3; the std of hourly changes is positive")
    # the permutation null
    r_al = permutation_p({"a": list(range(12)), "b": [3, 1, 2, 3, 1, 2, 3, 1, 2, 3, 1, 2]}, list(range(12)), draws=500)
    check(r_al["max_feature"] == "a" and abs(r_al["max_abs"] - 1.0) < 1e-12 and r_al["p_family"] < 0.01 and r_al["n"] == 12, "permutation_p: a feature in the same order as the outcome is rho 1 with a tiny family-wise p")
    rng2 = np.random.RandomState(3)
    noise = {("f%d" % i): list(rng2.normal(size=12)) for i in range(15)}
    r_no = permutation_p(noise, list(rng2.normal(size=12)), draws=500)
    check(r_no["p_family"] > 0.15 and r_no["max_abs"] < 0.9, "permutation_p: fifteen noise features and a noise outcome: the strongest rho is no surprise (large family-wise p)")
    check(permutation_p(noise, list(range(12)), draws=200, seed=5) == permutation_p(noise, list(range(12)), draws=200, seed=5), "permutation_p: the same seed gives the same answer")
    check(abs(r_al["p_family"] - 1.0 / 501.0) < 1e-12, "permutation_p: (0 + 1) / (500 + 1) when no shuffle reaches the observed rho")
    r_tie = permutation_p({"a": [1, 2, 3, 4]}, [1, 2, 3, 4], draws=2000, seed=1)
    check(0.06 < r_tie["p_family"] < 0.11, "permutation_p: with 4 points two shuffles in 24 (the same order and the reverse) are as strong as rho 1; a tie counts (p about 0.083)")
    r_nan = permutation_p({"a": [1.0] * 8}, list(range(8)), draws=50)
    check(r_nan["max_feature"] is None and math.isnan(r_nan["p_family"]), "permutation_p: only constant features: no statistic, nan p")
    # within-leg fits on a noise-free world: y = leg effect + 2 x1 - x2
    rows = []
    for li, leg in enumerate(("A", "B", "C", "D")):
        for j in range(8):
            x1, x2 = 0.5 * j + li * 0.3, ((j * 3 + li) % 5) * 0.7
            rows.append({"leg": leg, "y": 10.0 * li + 2.0 * x1 - 1.0 * x2, "x": {"x1": x1, "x2": x2, "x3": 0.0}})
    X, y = within_leg(rows, ("x1", "x2"))
    check(X.shape == (32, 2) and abs(float(y.sum())) < 1e-9 and abs(float(X[:8, 0].sum())) < 1e-9, "within_leg: every leg's y and X are centred on the leg's own mean")
    beta = ridge_fit(X, y, 0.0)
    check(abs(beta[0] - 2.0) < 1e-8 and abs(beta[1] + 1.0) < 1e-8, "ridge_fit (lambda 0): the least squares recovers 2 and -1 on the original scale")
    check(abs(ridge_fit(X, y, 1e6)[0]) < abs(beta[0]) * 0.01, "ridge_fit: a huge lambda shrinks the coefficients to nearly zero")
    Xc = np.hstack((X, np.zeros((len(X), 1))))
    bc = ridge_fit(Xc, y, 0.0)
    check(abs(bc[0] - 2.0) < 1e-8 and abs(bc[1] + 1.0) < 1e-8 and bc[2] == 0.0, "ridge_fit: a constant column gets the coefficient 0 and does not break the other two (no singular-matrix crash)")
    Xn = np.array([[1.0, 5.0], [2.0, 5.0], [3.0, 5.0], [4.0, 5.0]])
    yn = np.array([1.0, 3.0, 2.0, 5.0])
    check(np.allclose(ridge_fit(Xn, yn, 0.0), np.linalg.lstsq(Xn, yn, rcond=None)[0], atol=1e-8), "ridge_fit: a constant NON-zero column keeps its unit scale and the fit equals the plain least squares")
    check(lolo_r2(rows, ("x1", "x2"), 0.0)["r2"] > 0.999999 and lolo_r2(rows, ("x1",), 0.0)["r2"] < 0.99, "lolo_r2: the exact model gives R2 1, the model without x2 does not")
    check(math.isnan(lolo_r2(rows[:2], ("x1",), 0.0)["r2"]) and lolo_r2(rows, ("x1", "x2"), 0.0)["legs"] == 4, "lolo_r2: too little data is nan; four legs are held out in turn")
    check(math.isnan(lolo_r2([r for r in rows if r["leg"] in ("A", "B")], ("x1", "x2"), 0.0)["r2"]), "lolo_r2: with two legs the training side would be one leg: not enough, nan")
    short_leg = rows + [{"leg": "E", "y": 1.0, "x": {"x1": 0.0, "x2": 0.0, "x3": 0.0}}, {"leg": "E", "y": 2.0, "x": {"x1": 1.0, "x2": 0.0, "x3": 0.0}}]
    check(lolo_r2(short_leg, ("x1", "x2"), 0.0)["legs"] == 4, "lolo_r2: a leg with only two windows is never held out (it still trains)")
    ours = {"A": {"y": 10.0 * 0 + 2.0 * 5.0 - 1.0 * 1.4, "x": {"x1": 5.0, "x2": 1.4, "x3": 0.0}}, "B": {"y": 10.0 + 2.0 * 2.0 - 1.0 * 0.7, "x": {"x1": 2.0, "x2": 0.7, "x3": 0.0}}}
    po = predict_ours(rows, ours, ("x1", "x2"), 0.0)
    mean_y_a = float(np.mean([r["y"] for r in rows if r["leg"] == "A"]))
    check(abs(po["legs"]["A"][1] - (ours["A"]["y"] - mean_y_a)) < 1e-9 and abs(po["legs"]["A"][0] - po["legs"]["A"][1]) < 1e-6 and abs(po["share"] - 1.0) < 1e-6, "predict_ours: a noise-free world is predicted exactly (predicted = actual change, share 1)")
    po1 = predict_ours(rows, ours, ("x1",), 0.0)
    sp_, sa_ = sum(p_ for p_, _a in po1["legs"].values()), sum(a_ for _p, a_ in po1["legs"].values())
    check(abs(sp_ - sa_) > 0.1 and abs(po1["share"] - sp_ / sa_) < 1e-12, "predict_ours: a model without x2 predicts a different change; the share is the sum predicted over the sum actual")
    po0 = predict_ours(rows, {"A": ours["A"], "Z": ours["B"]}, ("x1", "x2"), 0.0)
    check(set(po0["legs"]) == {"A"}, "predict_ours: a leg with no old windows is skipped")
    zero_gap = {"A": {"y": mean_y_a, "x": {"x1": 1.0, "x2": 1.0, "x3": 0.0}}}
    check(math.isnan(predict_ours(rows, zero_gap, ("x1",), 0.0)["share"]), "predict_ours: a zero actual change gives no share (nan)")
    # the pairs: part A, models, judge on synthetic structures
    def mkper(ours_fe, old_fe):
        return {"features": {"early": old_fe, "mid": old_fe, "ours": ours_fe}, "refs": {"range": 1.0, "sigma": 1.0}}
    per = {}
    eras_t = {"early": {"legs": {}}, "mid": {"legs": {}}, "ours": {"legs": {}}}
    fresh = {}
    for i in range(6):
        s = "P%d" % i
        per[s] = mkper(_fe(span=1.0, vr24=1.0), _fe(span=math.exp(0.5 * (i + 1)), vr24=1.0 + 0.1 * i))
        for e in ("early", "mid"):
            eras_t[e]["legs"][s] = {"floor": 1000.0 * math.exp(0.5 * (i + 1)), "income": 1.0, "ratio": 0.1, "cycles": 1}
        eras_t["ours"]["legs"][s] = {"floor": 1000.0, "income": 1.0, "ratio": 1.0, "cycles": 1}
        fresh[s] = {"early": 2000.0, "mid": 3000.0, "ours": 1000.0}
    pa = part_a(per, eras_t, fresh, draws=300)
    check(len(pa["points"]) == 12 and abs(pa["points"][0]["dchamp"] - 0.5) < 1e-12 and abs(pa["points"][0]["dfresh"] - math.log(2.0)) < 1e-12, "part_a: 6 pairs x 2 old eras = 12 points; dchamp = ln(floor era / floor ours) = 0.5, dfresh = ln(2000 / 1000)")
    check(abs(pa["points"][0]["d"]["span"] - 0.5) < 1e-12 and abs(pa["points"][0]["d"]["vr24"] - 0.0) < 1e-12, "part_a: the change of a log feature is a log ratio (0.5), of vr24 a difference (0)")
    check(pa["dchamp"]["max_feature"] == "span" and abs(pa["dchamp"]["max_abs"] - 1.0) < 1e-12, "part_a: span tracks the champion floor gap perfectly, rho 1")
    check(pa["dfresh"] is not None and pa["dfresh"]["n"] == 12, "part_a: the outcome of the unselected is judged on the same points")
    per_nofresh = {k: v for k, v in per.items()}
    check(part_a(per_nofresh, eras_t, {})["dfresh"] is None, "part_a: without fresh floors the second outcome is not computed")
    check(part_a({k: v for k, v in list(per.items())[:2]}, eras_t, fresh)["dchamp"] is None, "part_a: fewer than 6 points are not enough for a null")
    check(part_a({k: v for k, v in list(per.items())[:3]}, eras_t, fresh, draws=50)["dchamp"] is not None, "part_a: exactly 6 points (3 pairs x 2 old eras) are enough for a null")
    # judge: eight windows per leg for each of three legs; the registered thresholds are moved to the boundary to pin each comparison
    def old_rows(leg, x_fun):
        return [{"leg": leg, "y": 5.0 + 0.1 * j, "x": _fe(**x_fun(j))} for j in range(8)]
    perj, rowsj = {}, []
    for i in range(3):
        s = "J%d" % i
        perj[s] = {"features": {"ours": _fe(range_mean=100.0, range_cv=100.0, vol_h=1.0, drift_abs_yr=1.0, exc_start=1.0, quiet_share=1.0, vr24=0.5), "early": None, "mid": None}, "refs": {}}
        rowsj += old_rows(s, lambda j: dict(range_mean=1.0 + 0.01 * j, range_cv=1.0 + 0.01 * j, vol_h=1.0 + 0.01 * j, drift_abs_yr=1.0 + 0.01 * j, exc_start=1.0 + 0.01 * j, quiet_share=1.0 + 0.01 * j, vr24=1.0 + 0.01 * j))
    saved = {k: globals()[k] for k in ("P_A_PAIRS", "P_A_FEATURES", "P_B_PAIRS", "P_C_R2", "P_C_LO", "P_C_HI")}
    models_ok = {"M1": {"r2": 0.25, "share": 0.15}}
    try:
        globals().update({"P_A_PAIRS": 3, "P_A_FEATURES": 2, "P_B_PAIRS": 3})
        J = judge(perj, rowsj, models_ok)
        check(J["a"][0] is True and J["a"][1] == 3 and J["a"][3]["J0"] == 2 and J["b"][0] is True and J["b"][1:] == (3, 3), "judge (а, б): two of six features outside the band at 3 pairs of 3; VR(24) 0.5 below the median of the old windows at 3 of 3 (boundaries inclusive)")
        check(J["c"][0] is True, "judge (в): R2 exactly 0.25 and a share exactly 0.15 are inside (inclusive boundaries)")
        globals().update({"P_C_R2": 0.2501})
        check(judge(perj, rowsj, models_ok)["c"][0] is False, "judge (в): R2 just below the threshold fails")
        globals().update({"P_C_R2": 0.25, "P_C_LO": 0.1501})
        check(judge(perj, rowsj, models_ok)["c"][0] is False, "judge (в): a share just below the lower bound fails")
        globals().update({"P_C_LO": 0.15, "P_C_HI": 0.1499})
        check(judge(perj, rowsj, models_ok)["c"][0] is False, "judge (в): a share just above the upper bound fails")
        globals().update({"P_C_LO": 0.1, "P_C_HI": 0.15})
        check(judge(perj, rowsj, models_ok)["c"][0] is True, "judge (в): a share exactly at the upper bound is inside")
        globals().update({"P_C_LO": 0.15, "P_C_HI": 0.6, "P_A_PAIRS": 4})
        check(judge(perj, rowsj, models_ok)["a"][0] is False, "judge (а): 3 pairs are not 4")
        perj3 = {k: {"features": {"ours": _fe(range_mean=100.0, range_cv=100.0, vol_h=100.0, drift_abs_yr=100.0, exc_start=100.0, quiet_share=100.0, vr24=0.5)}, "refs": {}} for k in perj}
        globals().update({"P_A_PAIRS": 3, "P_A_FEATURES": 6})
        check(judge(perj3, rowsj, models_ok)["a"][0] is True and judge(perj3, rowsj, models_ok)["a"][3]["J0"] == 6, "judge (а): all six features outside the band count 6 and pass a threshold of 6 (inclusive)")
        globals().update({"P_A_FEATURES": 7})
        check(judge(perj3, rowsj, models_ok)["a"][0] is False, "judge (а): 6 features are not 7")
        globals().update({"P_A_FEATURES": 2, "P_B_PAIRS": 4})
        check(judge(perj, rowsj, models_ok)["b"][0] is False, "judge (б): 3 pairs are not 4")
    finally:
        globals().update(saved)
    five = [r for r in rowsj if r["leg"] != "J0"] + [r for r in rowsj if r["leg"] == "J0"][:5]
    check("J0" in judge(perj, five, models_ok)["a"][3], "judge: exactly 5 old windows are enough to judge a pair")
    four = [r for r in rowsj if r["leg"] != "J0"] + [r for r in rowsj if r["leg"] == "J0"][:4]
    check("J0" not in judge(perj, four, models_ok)["a"][3], "judge: 4 old windows are not")
    w20 = [{"leg": "J0", "y": 5.0, "x": _fe(range_mean=float(i + 1))} for i in range(20)]
    check(judge({"J0": {"features": {"ours": _fe(range_mean=1.5)}, "refs": {}}}, w20, models_ok)["a"][3]["J0"] == 0, "judge: a value above exactly 1 of 20 old windows is the 5th percentile: on the edge of the band, inside")
    check(judge({"J0": {"features": {"ours": _fe(range_mean=19.5)}, "refs": {}}}, w20, models_ok)["a"][3]["J0"] == 0, "judge: a value above 19 of 20 old windows is the 95th percentile: on the edge of the band, inside")
    check(judge({"J0": {"features": {"ours": _fe(range_mean=0.5)}, "refs": {}}}, w20, models_ok)["a"][3]["J0"] == 1 and judge({"J0": {"features": {"ours": _fe(range_mean=20.5)}, "refs": {}}}, w20, models_ok)["a"][3]["J0"] == 1,
          "judge: below all or above all old windows is outside the band")
    short_rows = [r for r in rowsj if r["leg"] != "J0"] + [r for r in rowsj if r["leg"] == "J0"][:3]
    check("J0" not in judge(perj, short_rows, models_ok)["a"][3], "judge: a pair with fewer than 5 old windows is not judged")
    inband = _fe(range_mean=1.04, range_cv=1.04, vol_h=1.04, drift_abs_yr=1.04, exc_start=1.04, quiet_share=1.04, vr24=1.2)
    perj2 = {"J0": {"features": {"ours": inband}, "refs": {}}}
    Jin = judge(perj2, [r for r in rowsj if r["leg"] == "J0"], models_ok)
    check(Jin["a"][3]["J0"] == 0 and Jin["b"][1] == 0, "judge: a window inside the band and a VR above the median count nothing")
    check(judge({}, [], {})["c"][0] is False and judge({}, [], {})["a"][1:3] == (0, 0), "judge: nothing to judge gives False, not a crash")
    # fit_models on a synthetic world where the log floor follows exc480_q99
    legs = ["L%d" % i for i in range(5)]
    rows_m, per_m, eras_m = [], {}, {"ours": {"legs": {}}}
    for li, leg in enumerate(legs):
        for j in range(10):
            xv = 5.0 + 0.4 * j + 0.1 * li
            rows_m.append({"leg": leg, "y": 7.0 + li + 0.8 * xv, "x": _fe(exc480_q99=xv, vr120=1.0 + 0.01 * ((j * 7) % 5), nexc480_q99=1.0 + 0.1 * ((j * 3) % 4))})
        per_m[leg] = {"features": {"ours": _fe(exc480_q99=3.0, vr120=1.0, nexc480_q99=1.0)}, "refs": {}}
        eras_m["ours"]["legs"][leg] = {"floor": math.exp(7.0 + li + 0.8 * 3.0), "income": 1.0, "ratio": 1.0, "cycles": 1}
    fm = fit_models(rows_m, per_m, eras_m)
    check(fm["M1"]["r2"] > 0.999 and abs(fm["M1"]["share"] - 1.0) < 1e-6 and set(fm["M1"]["legs"]) == set(legs), "fit_models: floors that follow exc480_q99 exactly are predicted by M1 (R2 1, share 1)")
    check(fm["M1n"]["r2"] != fm["M1"]["r2"] and set(fm) == {"M1", "M2", "M3", "M1n"} and fm["M3"]["lam"] == RIDGE and fm["M1"]["lam"] == 0.0, "fit_models: the four models, ridge lambda only for M3")
    nan_rows = rows_m + [{"leg": "L0", "y": 9.0, "x": _fe(exc480_q99=float("nan"))}]
    check(abs(fit_models(nan_rows, per_m, eras_m)["M1"]["share"] - 1.0) < 1e-6, "fit_models: a window with a nan feature is left out of every fit")
    few = fit_models([r for r in rows_m if r["leg"] in ("L0", "L1")], per_m, eras_m)
    check(math.isnan(few["M1"]["r2"]) and math.isnan(few["M1"]["share"]), "fit_models: fewer than 3 legs: nan, no fit")
    # window rows: the T-531 windows of one leg on the old bars
    wsrc = ED.parse_windows(ED._SAMPLE_WIN)
    old_b = _walk(100.0 + np.cumsum(np.random.RandomState(5).normal(0.0, 0.05, 24 * 365 * 7)), h0=_hours("2014-01-01"), spread=0.05)
    series_w = {"old": old_b, "ours": None}
    refs_w = pooled_refs([old_b])
    rw_rows = window_rows("AAABBB", wsrc, series_w, refs_w)
    check(len(rw_rows) == 4 and rw_rows[0]["start"] == "2015-01-20" and rw_rows[0]["end"] == "2019-02-25" and all(r["leg"] == "AAABBB" for r in rw_rows), "window_rows: the four windows of the leg, with their dates, no window of another leg")
    check(abs(rw_rows[0]["y"] - math.log(500.0)) < 1e-12 and abs(rw_rows[3]["y"] - math.log(9999.0)) < 1e-12, "window_rows: y is the natural log of the floor of the window")
    check(set(rw_rows[0]["x"]) == set(FEATURES) and all(not math.isnan(rw_rows[0]["x"][k]) for k in ("exc480_q99", "vr120", "span")), "window_rows: the features of the window are computed from the old bars cut to its dates")
    check(abs(rw_rows[0]["x"]["span"] - features(old_b.cut(_hours("2015-01-20"), _hours("2019-02-25")), refs_w)["span"]) < 1e-12, "window_rows: the bars are cut at [start, end)")
    check(window_rows("AAABBB", [dict(wsrc[2], floor=0)], series_w, refs_w) == [], "window_rows: a window with a zero floor has no log and is skipped")
    check(len(window_rows("GBPCAD", wsrc, series_w, refs_w)) == 2, "window_rows: the other leg has its own two windows")
    check(window_rows("AAABBB", wsrc, {"old": old_b.cut(_hours("2015-01-20"), _hours("2015-01-20") + 24 * 50), "ours": None}, refs_w) == [], "window_rows: bars covering fewer than 100 days of a window are not enough")
    check(window_rows("AAABBB", wsrc, {"old": None, "ours": None}, refs_w) == [], "window_rows: without old bars there are no rows")
    # the summary of the features
    fs = dict((k, c) for k, c in feature_summary(per))
    check(fs["span"]["early"][2] == 6 and fs["span"]["early"][1] == 6 and abs(fs["span"]["early"][0] - statistics.median([0.5 * (i + 1) for i in range(6)])) < 1e-12, "feature_summary: the median log change over the pairs and the count of pairs where OURS is lower (the old span is higher in all 6)")
    skew = {"S%d" % i: mkper(_fe(span=1.0), _fe(span=math.exp(v))) for i, v in enumerate((0.1, 0.2, 3.0))}
    check(abs(dict(feature_summary(skew))["span"]["early"][0] - 0.2) < 1e-12, "feature_summary: the median (0.2), not the mean (1.1), of the changes over the pairs")
    check(fs["vr24"]["mid"][1] == 5 and fs["vr24"]["mid"][2] == 6, "feature_summary: vr24 (a difference) is higher in the old era than in ours in 5 of 6 pairs (the first is equal)")
    # the report
    text = render(per, rowsj, eras_t, fresh, "01.01.2026 00:00", draws=100)
    check(any("ПРОИСХОЖДЕНИЕ:" in h for h in text.split("\n")[:8]), "the provenance stamp is in the first 8 lines (T-279)")
    check("ЧАСТЬ A" in text and "ЧАСТЬ B" in text and "ЧАСТЬ C" in text and "predict_1009e" in text, "the report has its parts and the prediction")
    check("   span " in text and "R2 (LOLO)" in text and "после мини-прогона" in text and "до счёта" in text, "the table of features and the table of models (registered before the count / added later)")
    check("ГРАНИЦА КОРПУСА" in text and "ДОЛГ T-576" in text, "the caveat is a border of the corpus or a debt with a task id (caveat rule)")
    check("доход/пол" not in text, "the words of the table lint are not printed outside the helper")
    # run(): temp files, an injected loader, a pair that fails, only, no data
    with tempfile.TemporaryDirectory() as d:
        pp, wp, op, cd = os.path.join(d, "p.txt"), os.path.join(d, "w.txt"), os.path.join(d, "o.txt"), os.path.join(d, "t509")
        os.makedirs(cd)
        with io.open(pp, "w", encoding="utf-8") as f:
            f.write(ED._SAMPLE_PORT)
        with io.open(wp, "w", encoding="utf-8") as f:
            f.write(ED._SAMPLE_WIN)
        n_days = 24 * 400
        base = 100.0 + np.cumsum(np.random.RandomState(11).normal(0, 0.05, 3 * n_days))
        calls = []

        def loader(sym):
            calls.append(sym)
            if sym == "GBPCAD":
                raise RuntimeError("no hourly file")
            return {"old": _walk(base[:2 * n_days], h0=_hours("2010-01-01"), spread=0.1), "ours": _walk(base[2 * n_days:], h0=_hours("2022-06-01"), spread=0.1)}

        t1, w1 = run(write=True, loader=loader, portfolio_path=pp, windows_path=wp, cache_dir=cd, out_path=op, draws=50)
        with io.open(op, encoding="utf-8") as f:
            wrote = f.read()
        check(w1 is True and wrote == t1 and "ПРОПУЩЕНЫ: GBPCAD (RuntimeError: no hourly file)" in t1 and calls == ["AAABBB", "GBPCAD"], "run(): writes the report, names the pair that could not be loaded, loads the pairs in name order")
        os.remove(op)
        t2, w2 = run(write=True, only="AAABBB", loader=loader, portfolio_path=pp, windows_path=wp, cache_dir=cd, out_path=op, draws=50)
        check(w2 is False and not os.path.exists(op), "run(only=...) never writes the report file")
        t2b, w2b = run(write=False, loader=loader, portfolio_path=pp, windows_path=wp, cache_dir=cd, out_path=op, draws=50)
        check(w2b is False and not os.path.exists(op), "run(write=False) writes nothing")
        t3, w3 = run(write=True, only="NOPE", loader=loader, portfolio_path=pp, windows_path=wp, cache_dir=cd, out_path=op, draws=50)
        check(w3 is False and t3.startswith("НЕТ ДАННЫХ") and not os.path.exists(op), "run(): no pair at all - no table and no file")
    # main()
    saved_run = globals()["run"]
    try:
        buf = io.StringIO()
        seen = []
        with contextlib.redirect_stdout(buf):
            globals()["run"] = lambda write=True, only=None, **kw: (seen.append((write, only)) or "REPORT\n", write and not only)
            rc_a = main(["--report", "--no-write"])
            rc_b = main(["--report"])
            rc_c = main(["--report", "--pair", "AUDCAD"])
        out = buf.getvalue()
        check(rc_a == 0 and rc_b == 0 and rc_c == 0 and seen == [(False, None), (True, None), (True, "AUDCAD")], "main(): --no-write and --pair reach run() as the write flag and the pair")
        check(out.count("(записано:") == 1, "main(): the 'written' line only when a file was written")
    finally:
        globals()["run"] = saved_run
    print("t576_regime_profile self-test: %s (%d checks)" % ("OK" if not bad else "FAILED", n[0]))
    for b in bad:
        print("  - %s" % b)
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--pair")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.report:
        text, written = run(write=not a.no_write, only=a.pair)
        print(text)
        if written:
            print("(записано: %s)" % os.path.relpath(OUT_TXT, ROOT))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
