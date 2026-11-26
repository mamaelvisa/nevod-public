# -*- coding: utf-8 -*-
"""T-631 crosses: the DEBT of the spread census - the 28 synthetic crosses of the 8 currencies of the 11 symbols and the Johansen
test of three-leg baskets. ZERO engine, no ticks (the cached daily samples of scripts/t631_samples.py).

WHY. The census (scripts/t631_spread_census.py) found no two-leg spread log X - beta log Y stationary out of sample on 2 eras of 3.
Its independent reader (docs/reports/T631_reader_recount.txt, section 3c) showed the universe missed three-leg combinations: AUDNZD
built from AUDCAD, NZDUSD and USDCAD is stationary in mid only (full -4.06, half-life 38). Before 'spreads in general' are called
closed: (a) every cross of the 8 currencies, (b) three-leg baskets with a free cointegrating vector, (c) the power of both tests.

(a) CROSSES. The 11 symbols are edges of a graph on the 8 currencies (AUD CAD CHF EUR GBP JPY NZD USD); every one of the 28 currency
    pairs is a path in it: log(B/Q) = sum of +-log(symbol) along the shortest path (1 leg = a traded symbol, 2 legs = an exact
    triangle, 3 legs = three symbols). A cross is a PRE-SPECIFIED series (weights +-1, nothing fitted), so it is tested as a single
    series: ADF with a constant, MacKinnon N = 1, the census lag rule (AIC over 0..ceil(12 (T/100)^0.25), re-fitted) on each half of
    each era, the BIC rule (0..10) as a sensitivity; AR(1) half-life per half. ERA PASS = both halves reject at 5 percent and both
    half-lives < 60 sample days; STATIONARY = era pass on >= 2 eras of 3 (the census rule). ADF is sign-invariant, so the
    orientation of a cross does not matter.
(b) BASKETS. Universe = every 3-subset of the 11 symbols whose currencies form a CONNECTED ACYCLIC graph (a chain or a star on 4
    currencies) - the natural extension of the 55 pairs (a pair sharing a currency is the 2-symbol case); a 3-subset whose currencies
    close a CYCLE is an exact triangle (cointegrated by arithmetic) and serves as the instrument's positive check. Per era: Johansen
    trace test (VAR in levels, one lagged difference, the constant RESTRICTED to the cointegrating relation - case 2, no trend in the
    data; implemented with numpy - statsmodels is not installed and nothing is installed into the shared Python) on each half,
    critical values Osterwald-Lenum 5 percent (r=0: 34.91, r<=1: 19.96); the vector of the largest eigenvalue fitted on one half
    is FIXED and judged on the other by ADF with a constant (N = 1), both directions. ERA PASS = out of sample both ways with both
    half-lives < 60; STATIONARY = era pass on >= 2 eras of 3. The census's beta-drift rule is NOT applied (it would only remove
    passes; a negative stands without it).
    THE UNIT IS THE SET OF 4 CURRENCIES (found on the first run, 03.11: trees on the same currencies printed the same numbers). Johansen
    is invariant to a non-singular linear change of the series, so the 61 trees are only 30 distinct tests ('spanned' sets); each set is
    run once, carried by the 3 crosses from its first currency, and the remaining 40 of the C(8,4) = 70 sets (which need 4+ symbols)
    are run the same way as an extension. Tree-vs-set agreement is checked on the data (section 3 of the report).
(c) CONTROLS. NEGATIVE (the multiplicity control): independent Gaussian walks of the 7 currency values per era (USD = 0; the 11
    symbols as their differences, so the triangle identities hold exactly as in the data and the 61 trees collapse to 30 sets as in
    the data), the era's length, pushed through the SAME procedures (the 28 crosses, the 70 sets) - the count per era and on 2 eras
    of 3 that chance alone gives. POWER: a planted OU with half-life 10 / 20 / 40 sample days - for (a) the cross itself
    is the OU (ADF is scale-free), for (b) X = 0.5 + 0.8 log Y1 + 0.6 log Y2 + OU (stationary sd 3 x X's daily sd) on two REAL
    legs of a random basket of the universe.

Reused from scripts/t631_spread_census.py by import: adf, adf_fixed, crit, half_life, _ols (the ADF / MacKinnon / half-life layer)
and era_daily (the common-day daily log mids, the census's day alignment and its n // 2 cut); the samples via its loader.

    python -X utf8 scripts/t631_crosses.py --self-test
    python -X utf8 scripts/t631_crosses.py --mini                      # AUDNZD only: must reproduce the reader's mid-only picture
    python -X utf8 scripts/t631_crosses.py --run [--neg 40 --power 100] [--write docs/reports/T631_crosses.txt]

table:ok - stationarity statistics per cross / basket and era, not run results of a lever; no income/floor, no trades.
rank:ok - nothing is ranked: the pass lists are rules (both halves reject, out of sample both ways), the order is alphabetical.
leg:ok - no lever verdict; every number is per cross / basket and era.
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
from collections import deque

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import t631_spread_census as C  # noqa: E402

ROOT = C.ROOT
SYMBOLS = C.SYMBOLS
ERA_ORDER = C.ERA_ORDER
HL_MAX = C.HL_MAX
SEED = 6311
# market-convention priority of the base currency (the 11 symbols all follow it)
PRIORITY = ("EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY")
# Osterwald-Lenum (1992) Table 1*, trace, constant restricted to the cointegrating space (Johansen case 2), 5 percent, by n - r
JOH_TRACE_5 = {1: 9.24, 2: 19.96, 3: 34.91}
JOH_LAG = 1
PLANT_HLS = (10.0, 20.0, 40.0)

PRED = [
    ("PX1", 0.75, "no cross passes both halves with half-life < 60 on 2 eras of 3 (0 of 28)"),
    ("PX2", 0.70, "AUDNZD's full-era ADF rejects in mid only, and it passes both halves in no era other than mid"),
    ("PX3", 0.60, "no three-leg basket passes out of sample both ways on 2 eras of 3, and per era the OOS-both count is <= 2 x the "
                  "independent-walk control mean + 2"),
    ("PX4", 0.65, "power: HL 10 passes both halves on >= 90 percent per era for crosses and baskets; HL 40 on < 40 percent in early and ours"),
]


# ============================================================================== the currency graph
def ccy(sym: str):
    return sym[:3], sym[3:]


def currencies(symbols=SYMBOLS):
    out = []
    for s in symbols:
        for c in ccy(s):
            if c not in out:
                out.append(c)
    return sorted(out, key=PRIORITY.index)


def cross_name(a: str, b: str) -> str:
    return a + b if PRIORITY.index(a) < PRIORITY.index(b) else b + a


def paths(base: str, quote: str, symbols=SYMBOLS):
    """All SHORTEST paths base -> quote as lists of (symbol, sign): log(base/quote) = sum sign * log(symbol); the USD route first."""
    adj = {}
    for s in symbols:
        a, b = ccy(s)
        adj.setdefault(a, []).append((b, s, +1))
        adj.setdefault(b, []).append((a, s, -1))
    dist = {base: 0}
    q = deque([base])
    while q:
        u = q.popleft()
        for v, _s, _g in adj.get(u, []):
            if v not in dist:
                dist[v] = dist[u] + 1
                q.append(v)
    if quote not in dist:
        return []
    out = []

    def walk(u, acc):
        if u == quote:
            out.append(list(acc))
            return
        for v, s, g in adj[u]:
            if dist.get(v) == dist[u] + 1 and dist[v] <= dist[quote]:
                acc.append((s, g))
                walk(v, acc)
                acc.pop()
    walk(base, [])
    # prefer the legs through USD (the liquid route), then symbol order; the alternatives agree to the triangle residual
    return sorted(out, key=lambda p: (sum("USD" not in s for s, _g in p), [s for s, _g in p]))


def all_crosses(symbols=SYMBOLS):
    """The 28 crosses with their chosen shortest path (the USD route first) and the number of alternative shortest paths."""
    out = []
    cs = currencies(symbols)
    for a, b in itertools.combinations(cs, 2):
        name = cross_name(a, b)
        ps = paths(name[:3], name[3:], symbols)
        out.append({"cross": name, "legs": len(ps[0]), "path": ps[0], "n_paths": len(ps), "alt": ps[1:]})
    return sorted(out, key=lambda r: (r["legs"], r["cross"]))


def kind_of(legs: int) -> str:
    return {1: "traded", 2: "triangle", 3: "three-leg"}.get(legs, "%d-leg" % legs)


def basket_universe(symbols=SYMBOLS):
    """3-subsets of the symbols: 'tree' = currencies connected and acyclic (4 currencies), 'cycle' = an exact triangle (3 currencies),
    'other' = disconnected."""
    trees, cycles, other = [], [], []
    for t in itertools.combinations(symbols, 3):
        nodes = set(c for s in t for c in ccy(s))
        # union-find connectivity
        par = {n: n for n in nodes}

        def f(x):
            while par[x] != x:
                x = par[x]
            return x
        for s in t:
            a, b = ccy(s)
            par[f(a)] = f(b)
        connected = len(set(f(n) for n in nodes)) == 1
        if connected and len(nodes) == 4:
            trees.append(t)
        elif connected and len(nodes) == 3:
            cycles.append(t)
        else:
            other.append(t)
    return trees, cycles, other


def quad_universe(symbols=SYMBOLS):
    """The basket UNIT is the set of 4 currencies, not the triple of symbols: Johansen (trace and the fitted combination) is invariant to a
    non-singular linear change of the three series, so every tree on the same 4 currencies is the same test up to the triangle
    residual. All C(8,4) = 70 sets; each is carried by the 3 crosses from its first currency to the other three (graph paths), and
    'spanned' = some tree of 3 traded symbols covers it (the universe the task named: triples sharing currencies)."""
    trees, _c, _o = basket_universe(symbols)
    by = {}
    for t in trees:
        by.setdefault(frozenset(c for s in t for c in ccy(s)), []).append(t)
    cr = {c["cross"]: c for c in all_crosses(symbols)}
    out = []
    for q in itertools.combinations(currencies(symbols), 4):
        legs = [cr[cross_name(q[0], x)] for x in q[1:]]
        ts = by.get(frozenset(q), [])
        out.append({"quad": "-".join(q), "legs": [l["cross"] for l in legs], "paths": [l["path"] for l in legs], "trees": ts,
                    "spanned": bool(ts)})
    return out


def currency_walk_legs(rng, sd_ccy: dict, n: int, symbols=SYMBOLS) -> dict:
    """The null world: independent Gaussian walks of the currency values (USD = 0), the symbols as their differences - so the triangle
    identities hold exactly, as in the data."""
    val = {c: (np.zeros(n) if c == "USD" else np.cumsum(rng.normal(0.0, sd_ccy[c], n))) for c in currencies(symbols)}
    return {s: val[s[:3]] - val[s[3:]] for s in symbols}


def series_of(path, logs: dict, sl=slice(None)):
    return sum(g * logs[s][sl] for s, g in path)


# ============================================================================== statistics
def adf_bic(y, maxlag: int = 10) -> dict:
    """ADF with a constant, lag by BIC over 0..maxlag on the common sample, re-fitted (the reader's sensitivity rule)."""
    y = np.asarray(y, dtype=float)
    dy = np.diff(y)
    T = dy.size
    maxlag = max(0, min(maxlag, T // 2 - 2))

    def design(p, start):
        cols = [y[start:T]] + [dy[start - j:T - j] for j in range(1, p + 1)] + [np.ones(T - start)]
        return np.column_stack(cols), dy[start:]
    best = None
    for p in range(maxlag + 1):
        X, Y = design(p, maxlag)
        _b, r = C._ols(Y, X)
        n = Y.size
        bic = n * math.log(max(float(r @ r) / n, 1e-300)) + X.shape[1] * math.log(n)
        if best is None or bic < best[0]:
            best = (bic, p)
    X, Y = design(best[1], best[1])
    b, r = C._ols(Y, X)
    n, k = X.shape
    cov = float(r @ r) / (n - k) * np.linalg.inv(X.T @ X)
    t = float(b[0] / math.sqrt(cov[0, 0]))
    cr = C.crit(1, C.LEVEL, n)
    return {"stat": t, "lag": best[1], "nobs": n, "crit": cr, "reject": t < cr}


def johansen(Y, k_ar_diff: int = JOH_LAG) -> dict:
    """Johansen trace test with a RESTRICTED constant (the constant inside the cointegrating relation, no trend in the data - Johansen's
    case 2; FX levels have no drift worth the name, and the case-3 tables with an unrestricted constant over-reject driftless walks:
    measured 02.11 in the self-test, 0.12 of 300 at nominal 0.05). Residuals of d Y_t and [Y_{t-1}, 1] on d Y_{t-1..t-k}, eigenvalues of
    S11^-1 S10 S00^-1 S01, trace(r) = -T sum_{i>r} ln(1 - lambda_i), Osterwald-Lenum 5 percent values. Returns the trace statistics,
    the rank and the vector of the largest eigenvalue over the n levels, normalised to v[0] = 1 (its constant is dropped: the
    out-of-sample ADF carries its own)."""
    Y = np.asarray(Y, dtype=float)
    dY = np.diff(Y, axis=0)
    k = k_ar_diff
    Z0 = dY[k:]
    T, n = Z0.shape
    Z1 = np.column_stack([Y[k:-1], np.ones(T)])
    if k > 0:
        Z2 = np.column_stack([dY[k - j:dY.shape[0] - j] for j in range(1, k + 1)])
        _b0, R0 = C._ols(Z0, Z2)
        _b1, R1 = C._ols(Z1, Z2)
    else:
        R0, R1 = Z0, Z1
    S00 = R0.T @ R0 / T
    S11 = R1.T @ R1 / T
    S01 = R0.T @ R1 / T
    M = np.linalg.solve(S11, S01.T @ np.linalg.solve(S00, S01))
    lam, vec = np.linalg.eig(M)
    lam = np.real(lam)
    vec = np.real(vec)
    order = np.argsort(lam)[::-1][:n]
    lam, vec = lam[order], vec[:, order]
    lam = np.clip(lam, 0.0, 1.0 - 1e-15)
    trace = [float(-T * np.sum(np.log(1.0 - lam[r:]))) for r in range(n)]
    cv = [JOH_TRACE_5[n - r] for r in range(n)]
    rank = 0
    while rank < n and trace[rank] > cv[rank]:
        rank += 1
    v = vec[:n, 0]
    v = v / v[0] if abs(v[0]) > 1e-12 else v
    return {"trace": trace, "crit": cv, "rank": rank, "reject0": trace[0] > cv[0], "lam": lam.tolist(), "vec": v.tolist(), "nobs": T}


# ============================================================================== per object
def cross_era(s, cut: int, with_bic: bool = True) -> dict:
    out = {}
    for h, sl in (("A", slice(0, cut)), ("B", slice(cut, None)), ("full", slice(None))):
        a = C.adf_fixed(s[sl])
        out[h] = {"stat": a["stat"], "crit": a["crit"], "reject": bool(a["reject"]), "lag": a["lag"], "hl": C.half_life(s[sl])}
        if with_bic and h != "full":
            b = adf_bic(s[sl])
            out[h]["bic_stat"] = b["stat"]
            out[h]["bic_reject"] = bool(b["reject"])
    out["both"] = bool(out["A"]["reject"] and out["B"]["reject"])
    out["both_bic"] = bool(out["A"].get("bic_reject") and out["B"].get("bic_reject")) if with_bic else None
    out["hl_ok"] = all(out[h]["hl"] is not None and out[h]["hl"] < HL_MAX for h in ("A", "B"))
    out["era_pass"] = bool(out["both"] and out["hl_ok"])
    return out


def basket_era(Y, cut: int) -> dict:
    """Y: T x 3 daily logs. Johansen on each half; the half's vector fixed and judged on the other half by ADF N=1."""
    halves = {"A": slice(0, cut), "B": slice(cut, None)}
    out = {}
    for h, sl in halves.items():
        out["joh_" + h] = johansen(Y[sl])
    for sel, jud in (("A", "B"), ("B", "A")):
        v = np.asarray(out["joh_" + sel]["vec"])
        s = Y[halves[jud]] @ v
        a = C.adf_fixed(s)
        out["oos_" + sel + jud] = {"stat": a["stat"], "crit": a["crit"], "reject": bool(a["reject"]), "hl": C.half_life(s)}
    out["joh_both"] = bool(out["joh_A"]["reject0"] and out["joh_B"]["reject0"])
    out["oos_both"] = bool(out["oos_AB"]["reject"] and out["oos_BA"]["reject"])
    out["hl_ok"] = all(out[k]["hl"] is not None and out[k]["hl"] < HL_MAX for k in ("oos_AB", "oos_BA"))
    out["era_pass"] = bool(out["oos_both"] and out["hl_ok"])
    return out


def run_world(logs_by_era: dict, cuts: dict, crosses, quads, with_bic: bool = True) -> dict:
    """One world (real or simulated): every cross and every 4-currency basket in every era."""
    W = {"crosses": {}, "baskets": {}}
    for cr in crosses:
        W["crosses"][cr["cross"]] = {e: cross_era(series_of(cr["path"], logs_by_era[e]), cuts[e], with_bic=with_bic) for e in logs_by_era}
    for q in quads:
        W["baskets"][q["quad"]] = {e: basket_era(np.column_stack([series_of(p, logs_by_era[e]) for p in q["paths"]]), cuts[e]) for e in logs_by_era}
    return W


def counts(W: dict, quads) -> dict:
    eras = list(next(iter(W["crosses"].values())).keys())
    out = {"crosses": {}, "baskets": {}, "spanned": {}}
    sp = [q["quad"] for q in quads if q["spanned"]]
    for e in eras:
        out["crosses"][e] = {"both": sum(v[e]["both"] for v in W["crosses"].values()),
                             "era_pass": sum(v[e]["era_pass"] for v in W["crosses"].values()),
                             "full": sum(v[e]["full"]["reject"] for v in W["crosses"].values())}
        out["baskets"][e] = {"joh_both": sum(v[e]["joh_both"] for v in W["baskets"].values()),
                             "joh_any": sum(v[e]["joh_A"]["reject0"] or v[e]["joh_B"]["reject0"] for v in W["baskets"].values()),
                             "oos_both": sum(v[e]["oos_both"] for v in W["baskets"].values()),
                             "era_pass": sum(v[e]["era_pass"] for v in W["baskets"].values())}
        out["spanned"][e] = {"joh_both": sum(W["baskets"][k][e]["joh_both"] for k in sp),
                             "joh_any": sum(W["baskets"][k][e]["joh_A"]["reject0"] or W["baskets"][k][e]["joh_B"]["reject0"] for k in sp),
                             "oos_both": sum(W["baskets"][k][e]["oos_both"] for k in sp),
                             "era_pass": sum(W["baskets"][k][e]["era_pass"] for k in sp)}
    out["crosses"]["stationary"] = sum(sum(v[e]["era_pass"] for e in eras) >= 2 for v in W["crosses"].values())
    out["baskets"]["stationary"] = sum(sum(v[e]["era_pass"] for e in eras) >= 2 for v in W["baskets"].values())
    out["spanned"]["stationary"] = sum(sum(W["baskets"][k][e]["era_pass"] for e in eras) >= 2 for k in sp)
    return out


# ============================================================================== data and controls
def load_eras(eras=ERA_ORDER):
    logs, cuts, info = {}, {}, {}
    for e in eras:
        D = C.era_daily(e)
        n = D["days"].size
        logs[e] = D["log"]
        cuts[e] = n // 2
        f = lambda d: time.strftime("%Y-%m-%d", time.gmtime(int(d) * 86400))  # noqa: E731
        info[e] = {"days": int(n), "cut": n // 2, "first": f(D["days"][0]), "split": f(D["days"][n // 2]), "last": f(D["days"][-1]),
                   "ret_sd": {s: float(np.std(np.diff(D["log"][s]))) for s in SYMBOLS}}
    return logs, cuts, info


def triangle_residuals(logs: dict, cycles) -> dict:
    """The exact triangles: the sd of the arithmetic identity's residual (log units) - the data's consistency."""
    out = {}
    for t in cycles:
        Y = np.column_stack([logs[s] for s in t])
        # find signs g with sum g * log = const: try all sign vectors with g0 = 1
        best = None
        for g1 in (1, -1):
            for g2 in (1, -1):
                r = Y @ np.array([1.0, g1, g2])
                sd = float(np.std(r))
                if best is None or sd < best[0]:
                    best = (sd, (1, g1, g2))
        out["-".join(t)] = {"sd": best[0], "signs": best[1]}
    return out


def ccy_sd(ret_sd: dict) -> dict:
    """A currency's walk sd = the median daily sd of the symbols carrying it (ADF and Johansen are scale-free; the mix barely matters)."""
    return {c: float(np.median([v for s, v in ret_sd.items() if c in ccy(s)])) for c in currencies() if c != "USD"}


def negative_control(info: dict, cuts: dict, crosses, quads, reps: int, seed: int = SEED, log=print) -> dict:
    rng = np.random.default_rng(seed)
    per = []
    t0 = time.time()
    for i in range(reps):
        logs = {e: currency_walk_legs(rng, ccy_sd(info[e]["ret_sd"]), info[e]["days"]) for e in info}
        per.append(counts(run_world(logs, cuts, crosses, quads, with_bic=False), quads))
        if (i + 1) % 10 == 0:
            log("[T-631x] negative control %d of %d, %.0f s" % (i + 1, reps, time.time() - t0))
    out = {"reps": reps, "crosses": {}, "baskets": {}}
    out["spanned"] = {}
    for kind, keys in (("crosses", ("both", "era_pass", "full")), ("baskets", ("joh_both", "joh_any", "oos_both", "era_pass")),
                       ("spanned", ("joh_both", "joh_any", "oos_both", "era_pass"))):
        for e in info:
            out[kind][e] = {}
            for k in keys:
                xs = np.array([p[kind][e][k] for p in per], dtype=float)
                out[kind][e][k] = {"mean": float(xs.mean()), "p_ge1": float(np.mean(xs >= 1)), "max": int(xs.max())}
        xs = np.array([p[kind]["stationary"] for p in per], dtype=float)
        out[kind]["stationary"] = {"mean": float(xs.mean()), "p_ge1": float(np.mean(xs >= 1)), "max": int(xs.max())}
    return out


def power(info: dict, cuts: dict, trees, logs_real: dict, draws: int, seed: int = SEED + 1, hls=PLANT_HLS, log=print) -> dict:
    from scipy.signal import lfilter
    rng = np.random.default_rng(seed)
    out = {"draws": draws, "crosses": {}, "baskets": {}}
    for e in info:
        n, cut = info[e]["days"], cuts[e]
        out["crosses"][e], out["baskets"][e] = {}, {}
        for hl in hls:
            phi = 0.5 ** (1.0 / hl)
            cp, bp, hl_read = 0, 0, []
            for _ in range(draws):
                ou = lfilter([1.0], [1.0, -phi], rng.normal(0.0, 1.0, n))
                r = cross_era(ou, cut, with_bic=False)
                cp += int(r["era_pass"])
                hl_read += [r[h]["hl"] for h in ("A", "B") if r[h]["hl"] is not None]
            bhl = []
            for _ in range(draws):
                t = trees[int(rng.integers(len(trees)))]
                x, y1, y2 = t
                S = 3.0 * info[e]["ret_sd"][x]
                ou = lfilter([1.0], [1.0, -phi], rng.normal(0.0, S * math.sqrt(1.0 - phi * phi), n))
                lx = 0.5 + 0.8 * logs_real[e][y1] + 0.6 * logs_real[e][y2] + ou
                r = basket_era(np.column_stack([lx, logs_real[e][y1], logs_real[e][y2]]), cut)
                bp += int(r["era_pass"])
                bhl += [r[k]["hl"] for k in ("oos_AB", "oos_BA") if r[k]["hl"] is not None]
            out["crosses"][e][str(int(hl))] = {"rate": cp / draws, "hl_med": float(np.median(hl_read)) if hl_read else None}
            out["baskets"][e][str(int(hl))] = {"rate": bp / draws, "hl_med": float(np.median(bhl)) if bhl else None}
            log("[T-631x] power %s HL %d: crosses %.2f (HL read %s), baskets %.2f (HL read %s)" % (
                e, hl, cp / draws, _f(out["crosses"][e][str(int(hl))]["hl_med"], 1), bp / draws, _f(out["baskets"][e][str(int(hl))]["hl_med"], 1)))
    # a plant present in all three eras: P(era pass on >= 2 of 3), eras independent
    for kind in ("crosses", "baskets"):
        out[kind]["p2of3"] = {}
        for hl in hls:
            p = [out[kind][e][str(int(hl))]["rate"] for e in info]
            if len(p) == 3:
                a, b, c = p
                out[kind]["p2of3"][str(int(hl))] = a * b + a * c + b * c - 2 * a * b * c
    return out


# ============================================================================== scoring and report
def _f(v, nd=2):
    if v is None:
        return "-"
    if isinstance(v, float) and (math.isinf(v) or math.isnan(v)):
        return "inf"
    return ("%%.%df" % nd) % v


def score(W: dict, CNT: dict, NEG: dict, POW: dict) -> list:
    out = []
    ok = CNT["crosses"]["stationary"] == 0
    out.append(("PX1", "HIT" if ok else "MISS", "crosses stationary on >= 2 eras: %d of 28" % CNT["crosses"]["stationary"]))
    a = W["crosses"]["AUDNZD"]
    full = [e for e in ERA_ORDER if a[e]["full"]["reject"]]
    both = [e for e in ERA_ORDER if a[e]["both"]]
    ok = full == ["mid"] and all(e == "mid" for e in both)
    out.append(("PX2", "HIT" if ok else "MISS", "AUDNZD full-era rejects in %s; both halves in %s" % (full or "none", both or "none")))
    # the prediction's universe = the triples of traded symbols = the 4-currency sets they span ('spanned')
    ok = CNT["spanned"]["stationary"] == 0
    lim = []
    for e in ERA_ORDER:
        m = NEG["spanned"][e]["oos_both"]["mean"]
        lim.append(CNT["spanned"][e]["oos_both"] <= 2 * m + 2)
    ok = ok and all(lim)
    out.append(("PX3", "HIT" if ok else "MISS", "spanned baskets stationary on >= 2 eras %d; OOS both %s against 2 x control + 2 = %s" % (
        CNT["spanned"]["stationary"], "/".join(str(CNT["spanned"][e]["oos_both"]) for e in ERA_ORDER),
        "/".join("%.1f" % (2 * NEG["spanned"][e]["oos_both"]["mean"] + 2) for e in ERA_ORDER))))
    c10 = all(POW[k][e]["10"]["rate"] >= 0.9 for k in ("crosses", "baskets") for e in ERA_ORDER)
    c40 = all(POW[k][e]["40"]["rate"] < 0.4 for k in ("crosses", "baskets") for e in ("early", "ours"))
    out.append(("PX4", "HIT" if (c10 and c40) else "MISS", "HL 10 >= 0.9 everywhere: %s; HL 40 < 0.4 in early and ours: %s" % (c10, c40)))
    return out


def _stat(d, key="stat", rej="reject"):
    return "%s%s" % (_f(d[key]), "*" if d[rej] else " ")


def render(W, CNT, NEG, POW, INFO, crosses, quads, trees, cycles, other, TRI, built) -> str:
    L = []
    P = L.append
    P("T-631 CROSSES AND BASKETS: 28 CROSSES OF 8 CURRENCIES (ADF ON BOTH HALVES) AND %d FOUR-CURRENCY BASKETS (JOHANSEN + OUT-OF-SAMPLE ADF) x 3 ERAS (zero engine)" % len(quads))
    P("ПРОИСХОЖДЕНИЕ: scripts/t631_crosses.py --run, %s; daily samples logs/t631/cell_<SYM>_<era>.npz of scripts/t631_samples.py (no ticks read; "
      "the sources per symbol and era are listed in docs/reports/T631_spread_census.txt), common days and the n // 2 cut = "
      "t631_spread_census.era_daily; ADF / MacKinnon N=1 / half-life = t631_spread_census.adf_fixed / crit / half_life (imported); "
      "BIC-lag ADF and the Johansen trace test implemented here with numpy (statsmodels absent); controls %d independent-walk worlds, "
      "power %d draws per era and half-life." % (built, NEG["reps"], POW["draws"]))
    P("")
    P("ERAS (common days, split day of halves A / B)")
    for e in ERA_ORDER:
        i = INFO[e]
        P("  %-5s %4d days %s..%s, split %s (A %d, B %d)" % (e, i["days"], i["first"], i["last"], i["split"], i["cut"], i["days"] - i["cut"]))
    P("")
    P("PREDICTIONS (written into docs/tasks.yaml T-631 predict_x_1103 before any number):")
    for pid, p, txt in PRED:
        P("  %s p=%.2f %s" % (pid, p, txt))
    P("")
    P("SCORES")
    for pid, word, why in score(W, CNT, NEG, POW):
        P("  %s %-4s %s" % (pid, word, why))
    P("")
    P("PROTOCOL NOTES (deviations from the written prediction)")
    P("  (1) Johansen: the prediction named the unrestricted constant; the self-test measured its size at 0.12 of 300 driftless walks"
      " (nominal 0.05) BEFORE any real number, so the restricted constant (Johansen case 2, Osterwald-Lenum values) is used: size"
      " 0.06-0.08 in the self-test.")
    P("  (2) The basket unit, changed AFTER the first full run (03.11 00:00) was read: trees on the same 4 currencies printed the same"
      " numbers (Johansen is basis-invariant), so the 61 trees are scored as their 30 sets and the null was changed from independent"
      " symbol walks to independent currency walks, which collapse the same way. PX3 is scored on the 30 sets. That first run (61 trees,"
      " symbol-walk null): era passes 0/0/1 against a null mean of 0.57/0.45/0.80 per world, stationary 0 of 61 - the same verdict.")
    P("")
    P("CAVEATS")
    P("  ГРАНИЦА КОРПУСА: a half is 534-931 sample days and a basket's vector must be fitted on one half and judged on the other; a"
      " 4-currency basket of HL 20 is caught on 2 of 3 eras with probability %.2f, HL 40 %.2f; a cross of HL 40 %.2f. The HL 30-60 band of"
      " the accept text stays unseen here as for the pairs." % (POW["baskets"]["p2of3"]["20"], POW["baskets"]["p2of3"]["40"],
                                                             POW["crosses"]["p2of3"]["40"]))
    P("  ГРАНИЦА КОРПУСА: three eras = three observations per object, and the objects share currencies (70 sets over 8 currencies, 28"
      " crosses over 11 symbols): fewer independent tests than objects; the null is built the same way, so its counts carry the same overlap.")
    P("  Not a caveat of inputs, a sensitivity: AUDNZD's mid pass of both halves depends on the lag rule (half B -2.88 under aic12, -2.80"
      " under BIC, crit -2.87); either way it is one era. The census's beta-drift rule is not applied to baskets: it can only remove passes.")
    P("")
    P("1. THE 28 CROSSES (8 currencies %s; edges = the 11 symbols)" % " ".join(currencies()))
    P("   kinds: traded %d, triangle (2 legs) %d, three-leg %d; a cross with several shortest paths uses the USD route, the alternatives are checked in"
      " section 3" % tuple(sum(c["legs"] == k for c in crosses) for k in (1, 2, 3)))
    P("   ADF with a constant, census lag rule (aic12), * = rejects at 5 percent (MacKinnon N=1, crit about -2.87); HL = AR(1) half-life,"
      " sample days; bic = the same with the BIC lag rule; PASS = both halves reject and both HL < 60")
    P("   %-7s %-9s %-26s | %-48s | %-48s | %-48s | eras" % ("cross", "kind", "path", "early: A / B / full, HL A/B, bic, PASS",
                                                          "mid", "ours"))
    for c in crosses:
        r = W["crosses"][c["cross"]]
        path = " ".join(("+" if g > 0 else "-") + s for s, g in c["path"])
        cells = []
        for e in ERA_ORDER:
            x = r[e]
            cells.append("%s %s %s HL %s/%s bic %s %s" % (
                _stat(x["A"]), _stat(x["B"]), _stat(x["full"]), _f(x["A"]["hl"], 0), _f(x["B"]["hl"], 0),
                "yy" if x["both_bic"] else ("y-" if x["A"]["bic_reject"] else ("-y" if x["B"]["bic_reject"] else "--")),
                "PASS" if x["era_pass"] else "no"))
        P("   %-7s %-9s %-26s | %-48s | %-48s | %-48s | %d" % (c["cross"], kind_of(c["legs"]), path, cells[0], cells[1], cells[2],
                                                               sum(r[e]["era_pass"] for e in ERA_ORDER)))
    P("")
    P("   COUNTS (observed | independent-walk control: mean per world, share of worlds with >= 1)")
    for e in ERA_ORDER:
        o, n = CNT["crosses"][e], NEG["crosses"][e]
        P("   %-5s both halves %2d | %.2f, %.2f   era pass %2d | %.2f, %.2f   full-era reject %2d | %.2f, %.2f" % (
            e, o["both"], n["both"]["mean"], n["both"]["p_ge1"], o["era_pass"], n["era_pass"]["mean"], n["era_pass"]["p_ge1"],
            o["full"], n["full"]["mean"], n["full"]["p_ge1"]))
    P("   stationary (era pass on >= 2 eras of 3): %d of 28 | control %.2f, %.2f" % (
        CNT["crosses"]["stationary"], NEG["crosses"]["stationary"]["mean"], NEG["crosses"]["stationary"]["p_ge1"]))
    P("")
    nsp = sum(q["spanned"] for q in quads)
    P("2. BASKETS - the unit is the SET OF 4 CURRENCIES: Johansen is invariant to a non-singular linear change of the three series, so every")
    P("   triple of symbols on the same 4 currencies is the same test (section 3 checks it). Universe: C(11,3) = %d triples of the 11 symbols ="
      " %d trees (currencies connected and acyclic) + %d exact triangles (cycles: the positive check) + %d disconnected (out); the %d trees"
      " span %d distinct 4-currency sets = 'spanned' (s), the universe the task named; the other %d of C(8,4) = %d sets need 4+ symbols and"
      " are tested as an extension (x) through the synthetic crosses." % (
          len(trees) + len(cycles) + len(other), len(trees), len(cycles), len(other), len(trees), nsp, len(quads) - nsp, len(quads)))
    P("   Each set is carried by the 3 crosses from its first currency. Johansen trace r=0 (crit %.2f; r<=1 crit %.2f), one lagged difference,"
      " constant restricted to the relation; OOS = the vector of one half fixed, ADF N=1 on the other half (* rejects); PASS = OOS both"
      " ways and both HL < 60; trees = number of symbol triples on the set" % (JOH_TRACE_5[3], JOH_TRACE_5[2]))
    P("   %-19s %-9s | %-44s | %-44s | %-44s | eras" % ("basket", "s/x trees", "early: trace A / B, OOS AB / BA, HL, PASS", "mid", "ours"))
    for q in sorted(quads, key=lambda q: (not q["spanned"], q["quad"])):
        k = q["quad"]
        r = W["baskets"][k]
        cells = []
        for e in ERA_ORDER:
            x = r[e]
            cells.append("%s%s %s%s %s %s HL %s/%s %s" % (
                _f(x["joh_A"]["trace"][0], 1), "*" if x["joh_A"]["reject0"] else " ", _f(x["joh_B"]["trace"][0], 1), "*" if x["joh_B"]["reject0"] else " ",
                _stat(x["oos_AB"]), _stat(x["oos_BA"]), _f(x["oos_AB"]["hl"], 0), _f(x["oos_BA"]["hl"], 0), "PASS" if x["era_pass"] else "no"))
        P("   %-19s %-9s | %-44s | %-44s | %-44s | %d" % (k, "%s %d" % ("s" if q["spanned"] else "x", len(q["trees"])), cells[0], cells[1], cells[2],
                                                         sum(r[e]["era_pass"] for e in ERA_ORDER)))
    P("")
    P("   COUNTS (observed | null of independent CURRENCY walks, USD = 0, symbols as their differences, the same procedure: mean per world,"
      " share of worlds with >= 1)")
    for kind, lab, n_obj in (("spanned", "spanned %d" % nsp, nsp), ("baskets", "all %d" % len(quads), len(quads))):
        for e in ERA_ORDER:
            o, n = CNT[kind][e], NEG[kind][e]
            P("   %-10s %-5s Johansen both halves %2d | %.2f, %.2f   one half %2d | %.2f   OOS both %2d | %.2f, %.2f   era pass %2d | %.2f, %.2f" % (
                lab, e, o["joh_both"], n["joh_both"]["mean"], n["joh_both"]["p_ge1"], o["joh_any"], n["joh_any"]["mean"],
                o["oos_both"], n["oos_both"]["mean"], n["oos_both"]["p_ge1"], o["era_pass"], n["era_pass"]["mean"], n["era_pass"]["p_ge1"]))
        P("   %-10s stationary (era pass on >= 2 eras of 3): %d of %d | control %.2f, %.2f" % (
            lab, CNT[kind]["stationary"], n_obj, NEG[kind]["stationary"]["mean"], NEG[kind]["stationary"]["p_ge1"]))
    P("   Johansen on the null: share of sets rejecting r=0 on at least one half: early %.3f, mid %.3f, ours %.3f "
      "(two halves at nominal 0.05 each: about 0.10)" % tuple(NEG["joh_size"][e] for e in ERA_ORDER))
    P("")
    P("3. INSTRUMENT CHECKS")
    tri = sorted(TRI.items(), key=lambda kv: -kv[1]["sd"])
    P("   exact triangles: %d cycles; the residual of the identity sum g log = const has sd %s .. %s log units over the eras (max %s);"
      " Johansen on them rejects r=0 on %d of %d half-cells" % (
          len(cycles), _f(min(v["sd"] for v in TRI.values()), 5), _f(max(v["sd"] for v in TRI.values()), 5), tri[0][0] if tri else "-",
          W["tri_joh"]["reject"], W["tri_joh"]["n"]))
    tq = W["tree_vs_quad"]
    P("   tree vs set: %d trees run on their own 3 symbols against their set's crosses: largest |trace difference| %s, largest |OOS ADF"
      " difference| %s, era-pass verdicts that differ %d of %d tree-eras" % (tq["n"], _f(tq["max_dtrace"], 3), _f(tq["max_doos"], 3),
                                                                           tq["pass_differs"], 3 * tq["n"]))
    a = W["alt_paths"]
    P("   alternative shortest paths: %d crosses have %d alternatives; the largest ADF difference against the chosen path %s, era-pass"
      " verdicts that differ %d (of %d path-eras)" % (a["crosses"], a["paths"], _f(a["max_dstat"], 3), a["pass_differs"], 3 * a["paths"]))
    P("")
    P("4. POWER (planted OU; crosses: the cross itself is an OU; baskets: X = 0.5 + 0.8 log Y1 + 0.6 log Y2 + OU, stationary sd 3 x X's daily sd,"
      " on two real legs of a random basket); rate of ERA PASS, median HL read")
    for kind in ("crosses", "baskets"):
        for e in ERA_ORDER:
            P("   %-7s %-5s %s" % (kind, e, "   ".join("HL %s: %.2f (read %s)" % (h, v["rate"], _f(v["hl_med"], 1)) for h, v in POW[kind][e].items())))
        P("   %-7s a plant present in all 3 eras passes on >= 2 of them: %s" % (kind, "   ".join(
            "HL %s %.2f" % (h, p) for h, p in POW[kind]["p2of3"].items())))
    P("")
    return "\n".join(L) + "\n"


# ============================================================================== self-test
def self_test() -> int:
    fails = []

    def check(ok, what):
        print(("  ok   " if ok else "  FAIL ") + what)
        if not ok:
            fails.append(what)
    cr = all_crosses()
    kinds = {k: sum(c["legs"] == k for c in cr) for k in (1, 2, 3, 4)}
    check(len(cr) == 28 and kinds[1] == 11 and kinds[4] == 0, "graph: 28 crosses of 8 currencies, 11 traded, none longer than 3 legs (%s)" % kinds)
    by = {c["cross"]: c for c in cr}
    check(by["AUDNZD"]["legs"] == 3 and sorted(s for s, _ in by["AUDNZD"]["path"])[0] == "AUDCAD"
          and by["EURCHF"]["legs"] == 2 and by["AUDJPY"]["legs"] == 3, "graph: AUDNZD and AUDJPY need three legs, EURCHF is a triangle")
    # the path arithmetic: a synthetic world with currency values recovers every cross exactly
    rng = np.random.default_rng(5)
    val = {c: np.cumsum(rng.normal(0, 0.01, 300)) for c in currencies()}
    logs = {s: val[s[:3]] - val[s[3:]] for s in SYMBOLS}
    err = max(float(np.max(np.abs(series_of(c["path"], logs) - (val[c["cross"][:3]] - val[c["cross"][3:]])))) for c in cr)
    alt = max([float(np.max(np.abs(series_of(p, logs) - series_of(c["path"], logs)))) for c in cr for p in c["alt"]] + [0.0])
    check(err < 1e-12 and alt < 1e-12, "paths: every cross equals value(base) - value(quote) to %.1e, alternative paths to %.1e" % (err, alt))
    trees, cycles, other = basket_universe()
    check(len(trees) + len(cycles) + len(other) == 165 and ("EURCAD", "EURUSD", "USDCAD") in cycles
          and ("AUDCAD", "NZDUSD", "USDCAD") in trees and ("AUDCAD", "EURUSD", "USDJPY") in other,
          "universe: 165 triples = %d trees + %d cycles + %d disconnected; AUDCAD-NZDUSD-USDCAD a tree, EURCAD-EURUSD-USDCAD a cycle" % (len(trees), len(cycles), len(other)))
    qs = quad_universe()
    sp = [q for q in qs if q["spanned"]]
    check(len(qs) == 70 and len(sp) == 30 and sum(len(q["trees"]) for q in qs) == len(trees)
          and any(q["quad"] == "AUD-NZD-USD-CAD" and ("AUDCAD", "NZDUSD", "USDCAD") in q["trees"] for q in qs),
          "sets: C(8,4) = %d four-currency sets, %d spanned by the %d trees; AUDCAD-NZDUSD-USDCAD carries AUD-NZD-USD-CAD" % (len(qs), len(sp), len(trees)))
    # invariance: a tree and its set's crosses give the same Johansen on a world with exact triangles
    wl = currency_walk_legs(rng, {c: 0.01 for c in currencies() if c != "USD"}, 800)
    q0 = [q for q in qs if q["quad"] == "GBP-NZD-USD-CHF"][0]
    xq = basket_era(np.column_stack([series_of(p, wl) for p in q0["paths"]]), 400)
    dd = max(abs(basket_era(np.column_stack([wl[s] for s in t]), 400)["joh_A"]["trace"][0] - xq["joh_A"]["trace"][0]) for t in q0["trees"])
    check(len(q0["trees"]) == 8 and dd < 1e-6, "invariance: the 8 trees on GBP-NZD-USD-CHF give the set's trace to %.1e" % dd)
    # Johansen size and power
    rej = [johansen(np.cumsum(rng.normal(0, 1, (600, 3)), axis=0))["reject0"] for _ in range(300)]
    check(0.02 <= np.mean(rej) <= 0.10, "Johansen size: three independent walks of 600 reject r=0 on %.3f of 300 (nominal 0.05)" % np.mean(rej))
    from scipy.signal import lfilter
    phi = 0.5 ** (1.0 / 10.0)
    pw, vecs = [], []
    for _ in range(100):
        y = np.cumsum(rng.normal(0, 0.01, (600, 2)), axis=0)
        x = 0.5 + 0.8 * y[:, 0] + 0.6 * y[:, 1] + lfilter([1.0], [1.0, -phi], rng.normal(0, 0.005, 600))
        j = johansen(np.column_stack([x, y]))
        pw.append(j["rank"])
        vecs.append(j["vec"])
    v = np.median(np.array(vecs), axis=0)
    pw = np.array(pw)
    # the trace test in 3 dimensions is weaker than the ADF on the true spread: on 600 days an HL-10 basket rejects r=0 on about 0.64
    # (measured 02.11, median trace 38 against 34.91); the out-of-sample ADF on the fitted vector is the binding criterion
    check(np.mean(pw >= 1) >= 0.5 and np.mean(pw >= 2) <= 0.1 and abs(v[1] + 0.8) < 0.05 and abs(v[2] + 0.6) < 0.05,
          "Johansen power: a planted HL-10 basket of 600 days rejects r=0 on %.2f of 100 (rank >= 2 on %.2f); median vector (1, %.3f, %.3f)"
          " against (1, -0.8, -0.6)" % (np.mean(pw >= 1), np.mean(pw >= 2), v[1], v[2]))
    # basket_era: a planted basket passes, walks do not
    y = np.cumsum(rng.normal(0, 0.01, (1200, 2)), axis=0)
    x = 0.5 + 0.8 * y[:, 0] + 0.6 * y[:, 1] + lfilter([1.0], [1.0, -phi], rng.normal(0, 0.005, 1200))
    r = basket_era(np.column_stack([x, y]), 600)
    nw = sum(basket_era(np.cumsum(rng.normal(0, 0.01, (1200, 3)), axis=0), 600)["era_pass"] for _ in range(40))
    check(r["era_pass"] and r["oos_both"] and nw <= 2, "basket census: a planted HL-10 basket passes out of sample both ways (HL %s / %s); "
          "independent walks pass on %d of 40" % (_f(r["oos_AB"]["hl"], 1), _f(r["oos_BA"]["hl"], 1), nw))
    # BIC ADF size and the cross census on an OU
    bs = [adf_bic(np.cumsum(rng.normal(0, 1, 500)))["reject"] for _ in range(200)]
    check(0.02 <= np.mean(bs) <= 0.10, "BIC ADF size: a walk rejects on %.3f of 200" % np.mean(bs))
    ce = cross_era(lfilter([1.0], [1.0, -phi], rng.normal(0, 1, 1200)), 600)
    cw = cross_era(np.cumsum(rng.normal(0, 1, 1200)), 600)
    check(ce["era_pass"] and not cw["era_pass"], "cross census: an OU HL 10 passes both halves (HL %s / %s), a walk does not" % (
        _f(ce["A"]["hl"], 1), _f(ce["B"]["hl"], 1)))
    # scoring on a fake world
    W = {"crosses": {"AUDNZD": {e: {"full": {"reject": e == "mid"}, "both": e == "mid"} for e in ERA_ORDER}}}
    CNT = {"crosses": {"stationary": 0}, "spanned": {"stationary": 1, **{e: {"oos_both": 1} for e in ERA_ORDER}}}
    NEG = {"spanned": {e: {"oos_both": {"mean": 0.5}} for e in ERA_ORDER}}
    POW = {k: {e: {"10": {"rate": 0.95}, "40": {"rate": 0.3}} for e in ERA_ORDER} for k in ("crosses", "baskets")}
    sc = dict((a, b) for a, b, _c in score(W, CNT, NEG, POW))
    check(sc == {"PX1": "HIT", "PX2": "HIT", "PX3": "MISS", "PX4": "HIT"}, "scoring: a fake world with one stationary basket scores PX3 MISS, the rest HIT (%s)" % sc)
    print("T-631 crosses self-test: %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 0 if not fails else 1


def _jd(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, tuple):
        return list(o)
    raise TypeError(type(o))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true", help="AUDNZD and its basket only, all eras, no controls")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--neg", type=int, default=40)
    ap.add_argument("--power", type=int, default=100)
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    log = lambda s: print(s, flush=True)  # noqa: E731
    if a.self_test:
        return self_test()
    if not (a.mini or a.run):
        ap.print_help()
        return 2
    t0 = time.time()
    crosses = all_crosses()
    trees, cycles, other = basket_universe()
    quads = quad_universe()
    logs, cuts, info = load_eras()
    if a.mini:
        c = [x for x in crosses if x["cross"] == "AUDNZD"]
        q = [x for x in quads if x["quad"] == "AUD-NZD-USD-CAD"]
        W = run_world(logs, cuts, c, q)
        for e in ERA_ORDER:
            x = W["crosses"]["AUDNZD"][e]
            b = W["baskets"]["AUD-NZD-USD-CAD"][e]
            log("AUDNZD %-5s path %s | A %s B %s full %s | HL A %s B %s full %s | bic A %s B %s | PASS %s" % (
                e, c[0]["path"], _stat(x["A"]), _stat(x["B"]), _stat(x["full"]), _f(x["A"]["hl"], 1), _f(x["B"]["hl"], 1), _f(x["full"]["hl"], 1),
                _f(x["A"]["bic_stat"]), _f(x["B"]["bic_stat"]), x["era_pass"]))
            log("  basket %-5s trace A %s B %s | vec A %s | OOS AB %s BA %s | HL %s / %s | PASS %s" % (
                e, _f(b["joh_A"]["trace"][0], 1), _f(b["joh_B"]["trace"][0], 1), [round(v, 3) for v in b["joh_A"]["vec"]],
                _stat(b["oos_AB"]), _stat(b["oos_BA"]), _f(b["oos_AB"]["hl"], 1), _f(b["oos_BA"]["hl"], 1), b["era_pass"]))
        log("[T-631x] mini done %.0f s" % (time.time() - t0))
        return 0
    log("[T-631x] %d crosses, %d trees, %d cycles, %d disconnected, %d 4-currency sets (%d spanned)" % (
        len(crosses), len(trees), len(cycles), len(other), len(quads), sum(q["spanned"] for q in quads)))
    W = run_world(logs, cuts, crosses, quads)
    CNT = counts(W, quads)
    tq = {"n": 0, "max_dtrace": 0.0, "max_doos": 0.0, "pass_differs": 0}
    for q in quads:
        for t in q["trees"]:
            tq["n"] += 1
            for e in ERA_ORDER:
                x = basket_era(np.column_stack([logs[e][s] for s in t]), cuts[e])
                y = W["baskets"][q["quad"]][e]
                tq["max_dtrace"] = max([tq["max_dtrace"]] + [abs(x["joh_" + h]["trace"][0] - y["joh_" + h]["trace"][0]) for h in ("A", "B")])
                tq["max_doos"] = max([tq["max_doos"]] + [abs(x[k]["stat"] - y[k]["stat"]) for k in ("oos_AB", "oos_BA")])
                tq["pass_differs"] += int(x["era_pass"] != y["era_pass"])
    W["tree_vs_quad"] = tq
    log("[T-631x] real world done %.0f s: %s" % (time.time() - t0, json.dumps(CNT)))
    TRI = {}
    tj = {"n": 0, "reject": 0}
    for e in ERA_ORDER:
        for k, v in triangle_residuals(logs[e], cycles).items():
            TRI.setdefault(k, {"sd": 0.0})
            TRI[k]["sd"] = max(TRI[k]["sd"], v["sd"])
        for t in cycles:
            Y = np.column_stack([logs[e][s] for s in t])
            for sl in (slice(0, cuts[e]), slice(cuts[e], None)):
                tj["n"] += 1
                tj["reject"] += int(johansen(Y[sl])["reject0"])
    W["tri_joh"] = tj
    alt = {"crosses": 0, "paths": 0, "max_dstat": 0.0, "pass_differs": 0}
    for c in crosses:
        if not c["alt"]:
            continue
        alt["crosses"] += 1
        for pth in c["alt"]:
            alt["paths"] += 1
            for e in ERA_ORDER:
                x = cross_era(series_of(pth, logs[e]), cuts[e], with_bic=False)
                y = W["crosses"][c["cross"]][e]
                alt["max_dstat"] = max([alt["max_dstat"]] + [abs(x[h]["stat"] - y[h]["stat"]) for h in ("A", "B", "full")])
                alt["pass_differs"] += int(x["era_pass"] != y["era_pass"])
    W["alt_paths"] = alt
    NEG = negative_control(info, cuts, crosses, quads, a.neg, log=log)
    NEG["joh_size"] = {e: NEG["baskets"][e]["joh_any"]["mean"] / len(quads) for e in ERA_ORDER}   # share of sets rejecting on >= 1 half
    POW = power(info, cuts, trees, logs, a.power, log=log)
    built = time.strftime("%Y-%m-%d %H:%M")
    txt = render(W, CNT, NEG, POW, info, crosses, quads, trees, cycles, other, TRI, built)
    print(txt)
    if a.write:
        out = a.write if os.path.isabs(a.write) else os.path.join(ROOT, a.write)
        io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
        with io.open(os.path.splitext(out)[0] + ".json", "w", encoding="utf-8", newline="\n") as f:
            json.dump({"crosses": [{k: c[k] for k in ("cross", "legs", "path", "n_paths")} for c in crosses], "trees": trees, "cycles": cycles,
                       "quads": [{k: q[k] for k in ("quad", "legs", "trees", "spanned")} for q in quads],
                       "world": W, "counts": CNT, "negative": NEG, "power": POW, "eras": info, "triangles": TRI,
                       "scores": [{"id": x, "word": y, "why": z} for x, y, z in score(W, CNT, NEG, POW)], "built": built},
                      f, indent=1, default=_jd, ensure_ascii=False)
        log("[T-631x] written %s and .json" % out)
    log("[T-631x] done %.0f s" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
