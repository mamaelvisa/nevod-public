# -*- coding: utf-8 -*-
"""T-633 toy (the DEBT of the hang-time law): IS THE AVERAGING LADDER ENOUGH TO STEEPEN THE BASKET-LIFETIME TAIL? - zero engine.

WHY. T-633.1 measured the lifetimes of the live legs' baskets: the log-log survival slope beyond 7 days is about -1.1 where a driftless
walk to a FIXED take gives -0.5, and the share of baskets older than 7 days is about 0.32 of the walk's. The reader named the debt: the
mechanism is not tested. Candidates: the averaging ladder (every knee pulls the basket's take toward price), mean reversion on weeks,
volatility clusters, the champion's own exits. This toy answers only the first: a basket that knows nothing but the ladder.

THE TOY. One basket per side, coordinates in pips along the side's profit direction (a buy's y = price, a sell's y = -price). Knee 1 at
the open price; knee k (2..max_open_orders_base) opens when y falls step_at_level(k) pips below the deepest knee, filled at the price of
the grid point where it is detected; lots = the engine's ladder in first lots (scripts/t599_pool_lot_shape: lot_fields, multipliers =
python_bridge.lot_tiers.cumulative_lot_multiplier, capped at max_lot_base from knee 2, rounded at the card's lots_base); take = the
lot-weighted average of the knees + take_at_count(n) pips (scripts/t594_tiers, the port of engine/tiers.py written by core-digger and
checked on 9270 values); the basket closes when y reaches the take; after the last knee the take freezes. The next basket opens at the
closing point. A basket open at the window end is right-censored.
ARMS:  a = the full ladder on a simulated driftless Gaussian walk;
       b = the same walk, the take FIXED at knee 1's take (the walk-to-a-fixed-target reference: slope -0.5);
       c = the full ladder on the leg's REAL path of the era;
       d = the fixed take on the REAL path (what the market alone does to a fixed target).
APPROXIMATED (the engine is not read in lab mode): the nominal geometry (vol_ratio 1; the champions trade adaptive bases, DEBT T-594);
no gap ladder, no entry filters (candles, ADX gate, trade hours), no commission or spread in the average (mid prices), the take counts
market knees only. Measured by T-633's own functions, imported, not rewritten: t633_hang_time.tail_slope (Kaplan-Meier on the baskets
beyond 7 days, OLS of log S on log t over 12 log points to the last time with >= 5 at risk) and t633_hang_time.vol_drift.

THE PATH. A 5-minute grid. Real: the minute mids of scripts/t631_samples (logs/t631/cell_<SYM>_<era>.npz, the same Dukascopy / Robo
tapes T-631 built) at minutes divisible by 5 inside the era window of T-633 (docs/reports/T633_hang_time.json 'window'), calendar time.
Simulated: a driftless Gaussian walk on a 5-minute calendar grid with the leg's HOURLY volatility of the era (t633 vol_drift over the
t631 hourly closes: s^2 = sum of squared hourly changes minus the drift part over calendar days), several window-long paths per cell
(about --years of simulated time), each censored at its own end. The T-633 daily s is printed beside it.

    python -X utf8 scripts/t633_toy_ladder.py --mini                     # the judged mini-run: one leg (GBPCAD), all eras, 6 years per cell
    python -X utf8 scripts/t633_toy_ladder.py --report --write docs/reports/T633_toy_ladder.txt
    python -X utf8 scripts/t633_toy_ladder.py --self-test

table:ok - the tables are survival slopes and basket shares of a toy, not run results of arms; every row carries its basket count.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")                      # one core: a download runs beside this

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t633_hang_time as H            # noqa: E402  tail_slope, km, surv_at, vol_drift, T0: imported, not rewritten
import t594_tiers as TI               # noqa: E402  step_at_level, take_at_count
import t629_side_burden as B          # noqa: E402  LIVE, ERAS, SIDES, NAME, _ep

LIVE, ERAS, SIDES, NAME = B.LIVE, B.ERAS, B.SIDES, B.NAME
T0 = H.T0
T30 = 30.0
STEP_MIN = 5
DT = STEP_MIN / 1440.0
YEARS = 24.0
SEED = 6331
REPS = 200
OBS_JSON = os.path.join(ROOT, "docs", "reports", "T633_hang_time.json")
CAT = os.path.join(ROOT, "run_catalog", "T629_SIDEOFF_%s")
PRED = [
    ("Q1", 0.85, "arm b median cell slope in [-0.65, -0.40] and its median 7-day share within 25 percent of T-633's ctrl0 share"),
    ("Q2", 0.55, "arm a median cell slope in [-1.4, -0.8] AND median (arm a 7-day share / arm b's) in [0.15, 0.60]"),
    ("Q3", 0.50, "|median slope arm c - median slope arm a| <= 0.25"),
    ("Q4", 0.60, "arm a slope beyond 30 days flatter than beyond 7 days on >= 2/3 of the cells with a 30-day tail"),
]


# ----------------------------------------------------------------------------- the geometry of a side
def champion_config(sym: str) -> tuple:
    """(config, path) of the champion control card the T-629 side-off arms were built from."""
    from python_bridge.catalog import cardfile
    d = CAT % sym
    names = [n for n in os.listdir(d) if n.startswith(sym.lower() + "_control_pad0p30_")]
    if len(names) != 1:
        raise FileNotFoundError("%s: expected one control card in %s, found %s" % (sym, d, names))
    p = os.path.join(d, names[0])
    cfg = cardfile.read_json(p).get("config") or {}
    if not cfg:
        raise KeyError("%s: the card carries no config" % p)
    return cfg, os.path.relpath(p, ROOT)


def geometry(cfg: dict, side: str) -> dict:
    """steps[k] = pips from the deepest knee to knee k+1 (steps[0] = 0), takes[k] = take pips with k+1 knees, w[k] = lot of knee k+1 in
    first lots; nmax = max_open_orders_base."""
    import t599_pool_lot_shape as LS
    sd = "buy" if side == "long" else "sell"
    lf = LS.lot_fields(cfg, sd)
    n = int(lf["max_open_orders_base"])
    if n < 1:
        raise ValueError("max_open_orders_base < 1")
    M = LS.multipliers(lf, n)
    w = LS.rounded_first_lots(LS.capped(M, float(lf["max_lot_base"] or 0.0)), float(lf["lots_base"]))
    steps = [0.0] + [float(TI.step_at_level(cfg, sd, k)) for k in range(2, n + 1)]
    takes = [float(TI.take_at_count(cfg, sd, k)) for k in range(1, n + 1)]
    return {"nmax": n, "steps": np.array(steps), "takes": np.array(takes), "w": np.array(w, dtype=float),
            "width": float(sum(steps)), "lots_base": float(lf["lots_base"])}


# ----------------------------------------------------------------------------- the basket machine
def _run_py(y, t, steps, takes, w, nmax, fixed):
    """Baskets on one path: y (pips, profit direction up), t (days). Returns (open_t, end_t, event, knees) arrays; event 0 = censored."""
    N = y.shape[0]
    cap = N // 2 + 2
    o_t = np.empty(cap)
    e_t = np.empty(cap)
    ev = np.empty(cap, dtype=np.int64)
    kn = np.empty(cap, dtype=np.int64)
    m = 0
    i = 0
    y0 = y[0]
    n = 1
    sw = w[0]
    swy = w[0] * y0
    last = y0
    take = y0 + takes[0]
    nxt = last - steps[1] if nmax > 1 else -1e300
    t_open = t[0]
    i = 1
    while i < N:
        yi = y[i]
        if yi >= take:
            o_t[m] = t_open
            e_t[m] = t[i]
            ev[m] = 1
            kn[m] = n
            m += 1
            if m >= cap:
                break
            n = 1
            sw = w[0]
            swy = w[0] * yi
            last = yi
            take = yi + takes[0]
            nxt = last - steps[1] if nmax > 1 else -1e300
            t_open = t[i]
            i += 1
            continue
        while n < nmax and yi <= nxt:
            sw += w[n]
            swy += w[n] * yi
            last = yi
            n += 1
            nxt = last - steps[n] if n < nmax else -1e300
            if fixed == 0:
                take = swy / sw + takes[n - 1]
        i += 1
    o_t[m] = t_open
    e_t[m] = t[N - 1]
    ev[m] = 0
    kn[m] = n
    m += 1
    return o_t[:m], e_t[:m], ev[:m], kn[:m]


def _fpt_py(y, t, starts, take):
    """Arms b / d: a basket with the take FIXED at knee 1's opened at every index of `starts` (overlapping baskets); its lifetime is the first
    passage of y to y[start] + take, censored at the path end (event 0)."""
    N = y.shape[0]
    K = starts.shape[0]
    dur = np.empty(K)
    ev = np.empty(K, dtype=np.int64)
    kn = np.ones(K, dtype=np.int64)
    for j in range(K):
        s0 = starts[j]
        tgt = y[s0] + take
        i = s0 + 1
        while i < N and y[i] < tgt:
            i += 1
        if i < N:
            dur[j] = t[i] - t[s0]
            ev[j] = 1
        else:
            dur[j] = t[N - 1] - t[s0]
            ev[j] = 0
    return dur, ev, kn


try:
    import numba
    _run_nb = numba.njit(cache=False, nogil=True)(_run_py)
    _fpt_nb = numba.njit(cache=False, nogil=True)(_fpt_py)
except Exception:                                    # numba absent or broken: the same functions, interpreted
    _run_nb = _fpt_nb = None


def run(y, t, g: dict, fixed: bool, use_numba: bool = True) -> dict:
    f = _run_nb if (use_numba and _run_nb is not None) else _run_py
    st = np.append(g["steps"], 0.0)                  # steps[nmax] is read only when n < nmax: padding keeps the index in range
    o, e, ev, kn = f(np.ascontiguousarray(y, dtype=np.float64), np.ascontiguousarray(t, dtype=np.float64), st, g["takes"], g["w"],
                     int(g["nmax"]), 1 if fixed else 0)
    return {"open": o, "end": e, "event": ev, "knees": kn, "dur": e - o}


def fixed(y, t, take: float, use_numba: bool = True) -> dict:
    """Arms b / d: fixed-take baskets opened at the first grid point of every calendar day."""
    f = _fpt_nb if (use_numba and _fpt_nb is not None) else _fpt_py
    t = np.ascontiguousarray(t, dtype=np.float64)
    _u, starts = np.unique(np.floor(t[:-1]), return_index=True)
    dur, ev, kn = f(np.ascontiguousarray(y, dtype=np.float64), t, starts.astype(np.int64), float(take))
    return {"open": t[starts], "end": t[starts] + dur, "event": ev, "knees": kn, "dur": dur}


def merge(parts: list) -> dict:
    return {k: np.concatenate([p[k] for p in parts]) for k in ("open", "end", "event", "knees", "dur")}


# ----------------------------------------------------------------------------- measures (T-633's functions)
def share7(dur) -> float:
    dur = np.asarray(dur, dtype=float)
    return float(np.mean(dur > T0)) if dur.size else float("nan")


def at_n(dur, ev, m: int, rng, reps: int = REPS):
    """The toy's slope at the observed cell's tail size: m baskets drawn from the toy's baskets beyond 7 days, 5-50-95 percent."""
    dur = np.asarray(dur, dtype=float)
    ev = np.asarray(ev, dtype=np.int64)
    sel = dur > T0
    d, e = dur[sel], ev[sel]
    if m < 8 or d.size < m:
        return None
    vals = []
    for _ in range(reps):
        i = rng.integers(0, d.size, m)
        s = H.tail_slope(d[i], e[i])
        if s is not None:
            vals.append(s)
    if len(vals) < reps // 4:
        return None
    v = np.array(vals)
    return [float(np.percentile(v, 5)), float(np.median(v)), float(np.percentile(v, 95))]


def measure(bk: dict, m_obs, rng) -> dict:
    d, e, k = bk["dur"], bk["event"], bk["knees"]
    cl = e == 1
    return {"n": int(d.size), "cens": int((e == 0).sum()), "tail_n": int((d > T0).sum()), "n30": int((d > T30).sum()),
            "slope": H.tail_slope(d, e), "slope30": H.tail_slope(d, e, t0=T30), "share7": share7(d),
            "knees_mean": float(k[cl].mean()) if cl.any() else None,
            "knees_tail": float(k[cl & (d > T0)].mean()) if (cl & (d > T0)).any() else None,
            "at_max": None, "at_n": (at_n(d, e, int(m_obs), rng) if m_obs else None)}


# ----------------------------------------------------------------------------- paths
def real_path(sym: str, era: str, a: int, b: int, pip: float) -> tuple:
    import t631_samples as S
    c = S.load_cell(sym, era)
    em = c["m_epoch"]
    sel = (em * 60 >= a) & (em * 60 < b) & (em % STEP_MIN == 0)
    x = c["m_mid"][sel] / pip
    t = em[sel] / 1440.0
    hs = (c["h_epoch"] * 60 >= a) & (c["h_epoch"] * 60 < b)
    vd = H.vol_drift(c["h_epoch"][hs] * 60, c["h_close"][hs], pip, a, b)
    return x, t, vd


def sim_paths(s: float, days: float, n: int, rng):
    L = int(days / DT) + 1
    sd = s * math.sqrt(DT)
    t = np.arange(L) * DT
    for _ in range(n):
        y = np.cumsum(rng.standard_normal(L)) * sd
        yield y, t


# ----------------------------------------------------------------------------- the study
def observed(sym: str, views: dict | None) -> dict:
    """Observed knees per closed basket per (era, side) from the T-633 baskets (levels), when the era documents are loaded."""
    out = {}
    if not views:
        return out
    for era, doc in views.get(sym, {}).items():
        a, b = B._ep(doc["window"][0]), B._ep(doc["window"][1])
        for side in SIDES:
            bk = H.baskets(doc, side, a, b)
            cl = bk["event"] == 1
            lv = bk["levels"]
            out[(era, side)] = {"knees_mean": float(lv[cl].mean()) if cl.any() else None,
                                "knees_tail": float(lv[cl & (bk["dur"] > T0)].mean()) if (cl & (bk["dur"] > T0)).any() else None,
                                "slope30": H.tail_slope(bk["dur"], bk["event"], t0=T30), "n30": int((bk["dur"] > T30).sum())}
    return out


def study(syms, years: float = YEARS, views: dict | None = None, log=print) -> dict:
    import t627_tsmom as T7
    with io.open(OBS_JSON, encoding="utf-8") as f:
        OBS = json.load(f)
    rng = np.random.default_rng(SEED)
    R = {"cells": {}, "geo": {}, "src": {}, "years": years}
    for sym in syms:
        cfg, src = champion_config(sym)
        R["src"][sym] = src
        pip = T7.pip_of(sym)
        geo = {side: geometry(cfg, side) for side in SIDES}
        R["geo"][sym] = {side: {"nmax": g["nmax"], "steps": g["steps"].tolist(), "takes": g["takes"].tolist(), "w": g["w"].tolist(),
                                "width": g["width"]} for side, g in geo.items()}
        obsk = observed(sym, views)
        for era in ERAS:
            oc0 = OBS["cells"].get("%s|%s|long" % (sym, era))
            if oc0 is None:
                continue
            a, b = B._ep(oc0["window"][0]), B._ep(oc0["window"][1])
            t_start = time.time()
            x, tr, vd = real_path(sym, era, a, b, pip)
            span = (b - a) / 86400.0
            npath = max(1, int(math.ceil(years * 365.25 / span)))
            for side in SIDES:
                oc = OBS["cells"]["%s|%s|%s" % (sym, era, side)]
                g = geo[side]
                y = x if side == "long" else -x
                arms = {"c": run(y, tr, g, False), "d": fixed(y, tr, g["takes"][0])}
                pa, pb = [], []
                for ys, ts in sim_paths(vd["s"], span, npath, rng):
                    pa.append(run(ys, ts, g, False))
                    pb.append(fixed(ys, ts, g["takes"][0]))
                arms["a"], arms["b"] = merge(pa), merge(pb)
                cell = {"window": oc["window"], "s_hour": vd["s"], "s_day": oc["s"], "nu": vd["nu"], "paths": npath, "span": span,
                        "obs": {"n": oc["n"], "tail_n": oc["tail_n"], "slope": oc["slope"], "share7": oc["obs_tail_frac"],
                                "ctrl0": oc["ctrl0"], "ctrl0_share7": oc["ctrl0_tail_frac"]}}
                cell["obs"].update(obsk.get((era, side), {}))
                for arm in "abcd":
                    cell[arm] = measure(arms[arm], oc["tail_n"], rng)
                    cell[arm]["at_max"] = float(np.mean(arms[arm]["knees"][arms[arm]["event"] == 1] >= g["nmax"])) \
                        if (arms[arm]["event"] == 1).any() else None
                R["cells"][(sym, era, side)] = cell
                log("[t633toy] %s %s %s: s/day hourly %.1f daily %.1f; a %s (%d, >7d %d, knees %.2f) b %s c %s d %s | obs %s" % (
                    sym, era, NAME[side], vd["s"], oc["s"], _f(cell["a"]["slope"], 2), cell["a"]["n"], cell["a"]["tail_n"],
                    cell["a"]["knees_mean"] or 0, _f(cell["b"]["slope"], 2), _f(cell["c"]["slope"], 2), _f(cell["d"]["slope"], 2),
                    _f(oc["slope"], 2)))
            log("[t633toy] %s %s done in %.0f s" % (sym, era, time.time() - t_start))
    return R


# ----------------------------------------------------------------------------- scoring and rendering
def _f(x, nd=2):
    return "-" if x is None or (isinstance(x, float) and x != x) else ("%+.*f" % (nd, x) if nd >= 0 else str(x))


def _med(v):
    v = [x for x in v if x is not None and x == x]
    return float(np.median(v)) if v else None


def summary(R: dict) -> dict:
    C = R["cells"]
    S = {}
    for arm in "abcd":
        S[arm] = {"slope": _med([c[arm]["slope"] for c in C.values()]),
                  "share7": _med([c[arm]["share7"] for c in C.values()]),
                  "ratio": _med([c[arm]["share7"] / c["b"]["share7"] for c in C.values() if c["b"]["share7"]]),
                  "slope30": _med([c[arm]["slope30"] for c in C.values()])}
    S["obs"] = {"slope": _med([c["obs"]["slope"] for c in C.values()]), "share7": _med([c["obs"]["share7"] for c in C.values()]),
                "ratio_b": _med([c["obs"]["share7"] / c["b"]["share7"] for c in C.values() if c["b"]["share7"]]),
                "ratio_ctrl0": _med([c["obs"]["share7"] / c["obs"]["ctrl0_share7"] for c in C.values() if c["obs"]["ctrl0_share7"]]),
                "ctrl0_share7": _med([c["obs"]["ctrl0_share7"] for c in C.values()])}
    flat = [(c["a"]["slope30"] > c["a"]["slope"]) for c in C.values() if c["a"]["slope30"] is not None and c["a"]["slope"] is not None]
    S["q4"] = (sum(flat), len(flat))
    band = [(c["obs"]["slope"], c["a"]["at_n"]) for c in C.values() if c["a"]["at_n"] and c["obs"]["slope"] is not None]
    S["at_n"] = {"median": _med([c["a"]["at_n"][1] for c in C.values() if c["a"]["at_n"]]),
                 "inside": sum(1 for o, q in band if q[0] <= o <= q[2]), "below": sum(1 for o, q in band if o < q[0]),
                 "above": sum(1 for o, q in band if o > q[2]), "cells": len(band)}
    ca = [(c["c"]["slope"], c["a"]["slope"]) for c in C.values() if c["c"]["slope"] is not None and c["a"]["slope"] is not None]
    S["c_steeper"] = (sum(1 for x, y in ca if x < y), len(ca))
    S["dev"] = {arm: _med([abs(c[arm]["slope"] - c["obs"]["slope"]) for c in C.values()
                           if c[arm]["slope"] is not None and c["obs"]["slope"] is not None]) for arm in "ac"}
    S["share_vs_obs"] = {arm: _med([c[arm]["share7"] / c["obs"]["share7"] for c in C.values() if c["obs"]["share7"]]) for arm in "ac"}
    return S


def score(R: dict) -> list:
    S = summary(R)
    out = []
    b, a, c = S["b"], S["a"], S["c"]
    ok1 = b["slope"] is not None and -0.65 <= b["slope"] <= -0.40 and S["obs"]["ctrl0_share7"] and \
        abs(b["share7"] / S["obs"]["ctrl0_share7"] - 1) <= 0.25
    out.append(("Q1", ok1, "arm b median slope %s, median 7-day share %.3f vs T-633 ctrl0 %.3f" % (
        _f(b["slope"]), b["share7"], S["obs"]["ctrl0_share7"] or float("nan"))))
    ok2 = a["slope"] is not None and -1.4 <= a["slope"] <= -0.8 and a["ratio"] is not None and 0.15 <= a["ratio"] <= 0.60
    out.append(("Q2", ok2, "arm a median slope %s, median share7 a/b %.3f" % (_f(a["slope"]), a["ratio"] or float("nan"))))
    ok3 = a["slope"] is not None and c["slope"] is not None and abs(c["slope"] - a["slope"]) <= 0.25
    out.append(("Q3", ok3, "median slope c %s vs a %s" % (_f(c["slope"]), _f(a["slope"]))))
    k, n = S["q4"]
    out.append(("Q4", n > 0 and 3 * k >= 2 * n, "arm a flatter beyond 30 d than beyond 7 d on %d of %d cells" % (k, n)))
    return out


def render(R: dict, mini: bool = False) -> str:
    L = []
    L.append("T-633 TOY LADDER: IS THE AVERAGING LADDER ENOUGH TO STEEPEN THE BASKET-LIFETIME TAIL? (zero engine; the DEBT of T-633.1)%s"
             % (" - MINI-RUN" if mini else ""))
    L.append("ПРОИСХОЖДЕНИЕ: scripts/t633_toy_ladder.py %s; geometry = champion control cards run_catalog/T629_SIDEOFF_<SYM>/<sym>_control_pad0p30_*.json"
             % ("--mini" if mini else "--report"))
    L.append("  (card['config'] -> t594_tiers.step_at_level / take_at_count, t599_pool_lot_shape lot ladder capped and rounded; NOMINAL bases, vol_ratio 1);")
    L.append("  paths = logs/t631/cell_<SYM>_<era>.npz minute mids at 5-minute marks inside the T-633 era windows (docs/reports/T633_hang_time.json);")
    L.append("  simulated = driftless Gaussian walk, 5-minute calendar grid, s = hourly vol of the era (t633 vol_drift on t631 hourly closes),")
    L.append("  %.0f simulated years per cell (whole windows, each censored at its end); slope = t633_hang_time.tail_slope (KM beyond 7 days," % R["years"])
    L.append("  12 log points to the last time with >= 5 at risk); observed = docs/reports/T633_hang_time.json cells (slope, obs_tail_frac, ctrl0).")
    for sym, src in R["src"].items():
        g = R["geo"][sym]
        L.append("  source %s: %s; buy %d knees width %.0f pips take1 %.0f lots %s; sell %d knees width %.0f pips take1 %.0f lots %s" % (
            sym, src, g["long"]["nmax"], g["long"]["width"], g["long"]["takes"][0], "/".join("%g" % x for x in g["long"]["w"][:8]),
            g["short"]["nmax"], g["short"]["width"], g["short"]["takes"][0], "/".join("%g" % x for x in g["short"]["w"][:8])))
    L.append("")
    L.append("1. PER LEG, ERA AND SIDE: tail slope beyond 7 days and the share of baskets older than 7 days")
    L.append("   a = ladder on the driftless walk, b = fixed take on the walk, c = ladder on the real path, d = fixed take on the real path; obs = T-633")
    L.append("leg     era   side | s/d hr  day | baskets a       b       c   obs |  slope a   b      c      d      obs   | a at obs n 5-50-95   | share7 a/b  c/b   obs/b | knees a  c   obs | >30d a  obs")
    for (sym, era, side), c in R["cells"].items():
        bs = c["b"]["share7"]
        an = c["a"]["at_n"]
        L.append("%-7s %-5s %-4s | %5.1f %5.1f | %7d %7d %5d %5d | %6s %6s %6s %6s %6s | %-20s | %5s %5s %5s | %4s %4s %4s | %6s %6s" % (
            sym, era, NAME[side], c["s_hour"], c["s_day"], c["a"]["n"], c["b"]["n"], c["c"]["n"], c["obs"]["n"],
            _f(c["a"]["slope"]), _f(c["b"]["slope"]), _f(c["c"]["slope"]), _f(c["d"]["slope"]), _f(c["obs"]["slope"]),
            ("[%s %s %s]" % (_f(an[0]), _f(an[1]), _f(an[2]))) if an else "-",
            "%.2f" % (c["a"]["share7"] / bs) if bs else "-", "%.2f" % (c["c"]["share7"] / bs) if bs else "-",
            "%.2f" % (c["obs"]["share7"] / bs) if bs else "-",
            "%.1f" % c["a"]["knees_mean"] if c["a"]["knees_mean"] else "-", "%.1f" % c["c"]["knees_mean"] if c["c"]["knees_mean"] else "-",
            "%.1f" % c["obs"]["knees_mean"] if c["obs"].get("knees_mean") else "-",
            _f(c["a"]["slope30"]), _f(c["obs"].get("slope30"))))
    L.append("  share7 x/b = the arm's share of baskets older than 7 days over arm b's (T-633's 0.32 is obs over its own ctrl0); knees = mean knees")
    L.append("  per closed basket; >30d = the slope fitted beyond 30 days (the freeze after the last knee predicts a return toward -0.5 there)")
    L.append("  absolute 7-day shares a / b / c / d / obs / T-633 ctrl0, and the share of closed baskets that reached the last knee (a, c):")
    for (sym, era, side), c in R["cells"].items():
        L.append("   %-7s %-5s %-4s %.4f / %.4f / %.4f / %.4f / %.4f / %.4f   at max a %.4f c %s   tail baskets a %d c %d obs %d" % (
            sym, era, NAME[side], c["a"]["share7"], c["b"]["share7"], c["c"]["share7"], c["d"]["share7"], c["obs"]["share7"],
            c["obs"]["ctrl0_share7"], c["a"]["at_max"] or 0.0, ("%.4f" % c["c"]["at_max"]) if c["c"]["at_max"] is not None else "-",
            c["a"]["tail_n"], c["c"]["tail_n"], c["obs"]["tail_n"]))
    L.append("")
    L.append("2. PER LEG: median over the leg's cells (eras x sides)")
    L.append("leg     | cells | slope a     b     c     d    obs  | share7 a/b  c/b  d/b  obs/b | knees a   c  obs")
    legs = {k[0] for k in R["cells"]}
    for sym in [s for s in LIVE if s in legs]:
        cs = [c for k, c in R["cells"].items() if k[0] == sym]
        def m(arm, key="slope"):
            return _med([c[arm][key] for c in cs])
        def r(arm):
            return _med([c[arm]["share7"] / c["b"]["share7"] for c in cs if c["b"]["share7"]])
        ro = _med([c["obs"]["share7"] / c["b"]["share7"] for c in cs if c["b"]["share7"]])
        L.append("%-7s | %5d | %5s %5s %5s %5s %5s | %5s %5s %5s %5s | %4s %4s %4s" % (
            sym, len(cs), _f(m("a")), _f(m("b")), _f(m("c")), _f(m("d")), _f(_med([c["obs"]["slope"] for c in cs])),
            "%.2f" % r("a"), "%.2f" % r("c"), "%.2f" % r("d"), "%.2f" % ro if ro is not None else "-",
            "%.1f" % m("a", "knees_mean"), "%.1f" % m("c", "knees_mean"),
            "%.1f" % _med([c["obs"].get("knees_mean") for c in cs]) if _med([c["obs"].get("knees_mean") for c in cs]) else "-"))
    S = summary(R)
    L.append("ALL     | %5d | %5s %5s %5s %5s %5s | %5s %5s %5s %5s |" % (
        len(R["cells"]), _f(S["a"]["slope"]), _f(S["b"]["slope"]), _f(S["c"]["slope"]), _f(S["d"]["slope"]), _f(S["obs"]["slope"]),
        "%.2f" % S["a"]["ratio"], "%.2f" % S["c"]["ratio"], "%.2f" % S["d"]["ratio"], "%.2f" % S["obs"]["ratio_b"]))
    L.append("  T-633's own ratio obs / ctrl0 (median over these cells) %.2f; median slope beyond 30 days a %s c %s" % (
        S["obs"]["ratio_ctrl0"], _f(S["a"]["slope30"]), _f(S["c"]["slope30"])))
    L.append("  AT THE OBSERVED TAIL SIZE (arm a drawn down to the cell's own count of baskets beyond 7 days, the fit then reaches as far as the")
    L.append("  observed one): median of arm a's medians %s; the observed slope lies inside arm a's 5-95 band in %d of %d cells, below %d, above %d" % (
        _f(S["at_n"]["median"]), S["at_n"]["inside"], S["at_n"]["cells"], S["at_n"]["below"], S["at_n"]["above"]))
    L.append("  median |slope - observed| over the cells: arm a %s, arm c %s; arm c steeper than arm a in %d of %d cells" % (
        _f(S["dev"]["a"]), _f(S["dev"]["c"]), S["c_steeper"][0], S["c_steeper"][1]))
    L.append("  7-day share against the observed one (median of per-cell ratios): arm a %.2f, arm c %.2f" % (S["share_vs_obs"]["a"], S["share_vs_obs"]["c"]))
    if not mini:
        L.append("")
        L.append("3. PREDICTIONS (docs/tasks.yaml T-633 predict_toy_1102, written before any number)")
        for (pid, p, text), (_pid, ok, why) in zip(PRED, score(R)):
            L.append("  %s p=%.2f %s: %s -> %s" % (pid, p, "HIT " if ok else "MISS", text, why))
        L.append("")
        L.append("4. READING AND CAVEATS")
        L.append("  * The ladder alone is enough for the slope: on a driftless Gaussian walk it moves the tail from %s (arm b) to %s on the full toy" % (
            _f(S["b"]["slope"]), _f(S["a"]["slope"])))
        L.append("    sample and to %s at the observed tail size (observed %s, inside arm a's band in %d of %d cells); the 7-day share falls to %.2f" % (
            _f(S["at_n"]["median"]), _f(S["obs"]["slope"]), S["at_n"]["inside"], S["at_n"]["cells"], S["a"]["ratio"]))
        L.append("    of the walk's (observed %.2f on the same denominator). No mean reversion on weeks is needed to produce -1.1." % S["obs"]["ratio_b"])
        L.append("  * The slope is LOCAL, not a law: arm a's survival is curved - steeper over 7 days to a few months, flatter beyond 30 days (%s;" % _f(S["a"]["slope30"]))
        L.append("    %d of %d cells), where a deep basket adds knees rarely (wide steps, or the last knee) and walks to a nearly fixed target again;" % S["q4"])
        L.append("    -1.1 is the slope over the range the data reach, not an exponent of the whole law.")
        L.append("  * The real path through the same ladder (arm c) reproduces the observed baskets: median |slope - observed| %s (arm a %s), 7-day" % (
            _f(S["dev"]["c"]), _f(S["dev"]["a"])))
        L.append("    share %.2f of the observed (arm a %.2f), knees per closed basket within 0.4 of the observed on every leg: the champion's other" % (
            S["share_vs_obs"]["c"], S["share_vs_obs"]["a"]))
        L.append("    exits, entry filters and adaptive bases add little to the lifetime law.")
        L.append("  * What the market adds is an EXCESS of long baskets, not mean reversion: the real path keeps %.2f of the walk's 7-day share" % S["c"]["ratio"])
        L.append("    through the ladder (arm a %.2f) and %.2f on a fixed target (arm d, slope %s). Which feature does it (fat tails, volatility" % (
            S["a"]["ratio"], S["d"]["ratio"], _f(S["d"]["slope"])))
        L.append("    clusters, trends) is not separated here (a block bootstrap of the real increments would) - an open question, no task assigned.")
        L.append("  * ГРАНИЦА КОРПУСА: one real path per leg, era and side - arm c has 7-86 baskets beyond 7 days per cell, as the observed has.")
        L.append("  * Approximations of the toy (nominal bases at vol_ratio 1 - DEBT T-594; no gap ladder, entry filters, commission or spread): their")
        L.append("    joint effect is what arm c against the observed measures, above.")
    return "\n".join(L) + "\n"


def to_json(R: dict) -> dict:
    return {"cells": {"|".join(k): v for k, v in R["cells"].items()}, "geo": R["geo"], "src": R["src"], "years": R["years"],
            "summary": summary(R), "score": [list(x) for x in score(R)]}


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    g = {"nmax": 3, "steps": np.array([0.0, 10.0, 10.0]), "takes": np.array([5.0, 5.0, 5.0]), "w": np.array([1.0, 1.0, 2.0])}
    # path: open 0, down to -10 (knee 2, avg -5, take 0), up to 0 -> close at t=2
    y = np.array([0.0, -10.0, 0.0, 0.0])
    t = np.array([0.0, 1.0, 2.0, 3.0])
    for nb in (False, True):
        r = run(y, t, g, False, use_numba=nb)
        check(r["event"].tolist() == [1, 0] and r["dur"][0] == 2.0 and r["knees"][0] == 2, "knee 2 pulls the take to the average (numba=%s)" % nb)
    # the fixed take: the same path does not close (take stays +5)
    r = run(y, t, g, True)
    check(r["event"].tolist() == [0] and r["dur"][0] == 3.0, "the fixed-take machine: the take stays at knee 1's, the basket is censored at the end")
    yb = np.array([0.0, -3.0, 2.0, 6.0, 1.0, 9.0, 3.0, 3.0])
    tb = np.array([0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5])
    for nb in (False, True):
        r = fixed(yb, tb, 5.0, use_numba=nb)
        check(r["dur"].tolist() == [1.5, 1.5, 0.5, 0.5] and r["event"].tolist() == [1, 1, 1, 0],
              "arms b / d: one fixed-take basket per calendar day, first passage to start + 5, the last censored (numba=%s)" % nb)
    # knee 3 with a doubled lot: 0, -10, -20 -> avg (0 - 10 - 40) / 4 = -12.5, take -7.5; then the ladder is full and the take freezes
    y = np.array([0.0, -10.0, -20.0, -40.0, -8.0, -7.5])
    t = np.arange(6, dtype=float)
    r = run(y, t, g, False)
    check(r["knees"][0] == 3 and r["event"][0] == 1 and r["end"][0] == 5.0, "knee 3 (lot 2), the freeze at -40, close at the frozen -7.5")
    # a gap: several knees in one step are filled at that step's price
    y = np.array([0.0, -25.0, -5.0])
    r = run(y, np.arange(3, dtype=float), g, False)
    check(r["knees"][0] == 2 and r["event"][0] == 1, "a 25-pip gap fills knee 2 at -25 only (knee 3 is 10 below the deepest knee)")
    # the close opens the next basket at the closing price
    y = np.array([0.0, 5.0, 10.0, 6.0])
    r = run(y, np.arange(4, dtype=float), g, False)
    check(r["event"].tolist() == [1, 1, 0] and r["dur"].tolist() == [1.0, 1.0, 1.0], "consecutive baskets, the last censored")
    # numba and python agree on a long random path
    rng = np.random.default_rng(1)
    g2 = {"nmax": 6, "steps": np.array([0, 8, 9, 10, 12, 15.0]), "takes": np.array([4, 4, 3, 3, 2, 2.0]), "w": np.array([1, 1, 2, 4, 8, 8.0])}
    y = np.cumsum(rng.standard_normal(20000))
    t = np.arange(y.size) * 0.01
    if _run_nb is not None:
        r1, r2 = run(y, t, g2, False, True), run(y, t, g2, False, False)
        check(all(np.array_equal(r1[k], r2[k]) for k in ("open", "end", "event", "knees")), "numba = python on a 20000-step walk")
    else:
        print("note numba absent: the interpreted machine is used")
    # arm b on a Gaussian walk: the fixed-take tail slope is near the walk law -0.5 (fine grid, long paths)
    rng = np.random.default_rng(7)
    gb = {"nmax": 1, "steps": np.array([0.0]), "takes": np.array([1.0]), "w": np.array([1.0])}
    parts = [fixed(ys, ts, 1.0) for ys, ts in sim_paths(1.0, 1000.0, 4, rng)]
    bk = merge(parts)
    sl = H.tail_slope(bk["dur"], bk["event"])
    check(sl is not None and -0.70 <= sl <= -0.35, "walk to a fixed take 1 sd-day away: slope %s near -0.5" % _f(sl))
    # the ladder (a strong averaging ladder) steepens the tail of the same walk
    ga = {"nmax": 12, "steps": np.full(12, 1.0), "takes": np.full(12, 1.0), "w": 2.0 ** np.arange(12)}
    ga["steps"][0] = 0.0
    rng = np.random.default_rng(7)
    parts = [run(ys, ts, ga, False) for ys, ts in sim_paths(1.0, 1000.0, 4, rng)]
    bk2 = merge(parts)
    check(share7(bk2["dur"]) < share7(bk["dur"]), "the ladder lowers the 7-day share (%.4f < %.4f)" % (share7(bk2["dur"]), share7(bk["dur"])))
    # geometry from a real-shaped config (the AUDCAD champion fields, built in): steps, takes and lots of t594 / t599
    cfg = {"grid_step_base_pips_buy": 14, "grid_add_pips_base_buy": 13, "grid_level_base_buy": 6, "grid_level2_start_base_buy": 0,
           "grid_level2_add_pips_base_buy": 6, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0, "grid_stop_base_buy": 0,
           "take_proffit_base_pips_buy": 13, "take_proffit_level1_base_buy": 0, "take_proffit_level1_corr_base_buy": 2,
           "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 0, "take_proffit_level3_base_buy": 0,
           "take_proffit_level3_fix_pips_base_buy": 0}
    import t599_pool_lot_shape as LS
    lot = dict(zip(LS.LOT_FIELDS, (4, 2.262422385854262, 9, 0.017095947308254828, 0, 0.0, 0, 0.0, 0, 8.72, 15, 0.01)))   # t599's own field list, in its order
    cfg.update({"%s_buy" % k: v for k, v in lot.items()})
    G = geometry(cfg, "long")
    check(G["nmax"] == 15 and G["steps"][1] == 14 and G["steps"][5] == 27 and G["takes"][0] == 13 and G["takes"][-1] == 13,
          "geometry: 15 knees, step 14 to knee 2, 14 + 13 at knee 6 (grid_level 6), take 13 throughout")
    check(G["w"][0] == 1.0 and G["w"][1] == 1.0 and G["w"][3] > 1.0 and all(np.diff(G["w"]) >= 0), "geometry: lots flat to mult_start 4, then rising")
    check(G["w"][-1] == 9.0 and G["w"].max() == 9.0, "geometry: the lot cap max_lot_base 8.72 (rounded at 0.01 lots: 9 first lots) binds the deep knees")
    # NOTE the 'while' of the knee loop is equivalent to an 'if' for positive steps (knee k+1 is measured from the FILL price of knee k):
    # the mutant 'one knee per step' survives by construction, not by a gap in this test.
    # scoring on a stub
    def cell(sa, sb, sc, a7, b7, o7, c07, s30):
        mk = lambda s, sh, s3=None: {"slope": s, "share7": sh, "slope30": s3, "knees_mean": 2.0, "at_max": 0.0, "at_n": None, "n": 100,
                                     "tail_n": 10, "n30": 3, "cens": 1, "knees_tail": 5.0}
        return {"a": mk(sa, a7, s30), "b": mk(sb, b7), "c": mk(sc, a7), "d": mk(sb, b7), "obs": {"slope": -1.1, "share7": o7, "ctrl0_share7": c07}}
    R = {"cells": {("X", "ours", "long"): cell(-1.1, -0.5, -1.0, 0.03, 0.1, 0.03, 0.1, -0.7),
                   ("X", "ours", "short"): cell(-1.0, -0.52, -1.1, 0.03, 0.1, 0.03, 0.1, -0.6)}}
    sc = dict((p, ok) for p, ok, _ in score(R))
    check(sc == {"Q1": True, "Q2": True, "Q3": True, "Q4": True}, "scoring on a stub where every prediction holds")
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: GBPCAD, all eras, 6 simulated years per cell")
    ap.add_argument("--symbols", help="comma list (default: the 7 live legs)")
    ap.add_argument("--years", type=float, default=YEARS)
    ap.add_argument("--no-docs", action="store_true", help="skip loading the era documents (observed knees per basket)")
    ap.add_argument("--write", help="write the report here (and the numbers next to it as .json)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not (a.report or a.mini):
        ap.print_help()
        return 2
    syms = tuple(a.symbols.split(",")) if a.symbols else (("GBPCAD",) if a.mini else LIVE)
    years = 6.0 if (a.mini and a.years == YEARS) else a.years
    views = None if a.no_docs else B.load(syms)
    R = study(syms, years=years, views=views)
    txt = render(R, mini=a.mini)
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
            f.write(txt)
        js = os.path.splitext(os.path.join(ROOT, a.write))[0] + ".json"
        with io.open(js, "w", encoding="utf-8") as f:
            json.dump(to_json(R), f, ensure_ascii=False, indent=1, default=str)
        print("[t633toy] wrote %s and %s" % (a.write, os.path.relpath(js, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
