# -*- coding: utf-8 -*-
"""T-633: THE LAW OF HANG TIME AND THE SWAP SIDE - zero engine, existing documents only.

WHY (operator, 02.11.2026, idea 3 of 6). For a driftless random walk the time to come back has an infinite mean: P(T > t) falls like
t^-0.5. If the baskets' lifetimes follow that law, waiting a hang out costs an unbounded expected time and what decides is WHO PAYS for
the waiting - the swap. The structural sign that follows (the ranking rule allows it: it is a property of the leg, not a search output):
the side whose hang EARNS swap against the side whose hang is CHARGED.

WHAT IT READS. The same era views as scripts/t629_side_burden.py (load(): t508_floor_levers._era_views; 'ours' = the T215 robo champion
control card 2022-06..2026-07, 'early' 2010-05-20..2014-12-01, 'mid' 2015-01-20..2022-05-01 from logs/t485_hist). A BASKET is one cycle of
cycles_raw (direction 1 buy / -1 sell, open_time, close_time, closed, levels): one side never holds two baskets at once (counted, printed).
Lifetime = close - open for a basket closed inside the window; a basket still open at the window end (or closed after it) is RIGHT-CENSORED
at the window end and enters Kaplan-Meier as such, never dropped; a basket opened before the window start is excluded (counted).

THE TAIL. Kaplan-Meier on the baskets that lived longer than 7 days (the conditional survival S(t)/S(7d) has the slope of S), evaluated on 12
log-spaced points from 7 days to the last time with at least 5 baskets at risk; the slope is the OLS slope of log S on log t. Band: 5-95
percent of a bootstrap over the cell's baskets. Reference -0.5 (driftless walk).

THE CONTROL. First-passage times of a Brownian walk to the champion's take distance (take_proffit_base_pips_<side> of the champion card,
scripts/champions.effective), sampled from the exact law (Levy for zero drift, inverse Gaussian with a miss probability exp(-2|nu|a/s^2) for a
drift away from the take), each paired with a censoring time drawn from the cell's own observed (window end - open). Volatility s and drift nu
come from the T-627 daily samples of the same leg and era (logs/t627/bars_<SYM>_<era>.parquet, scripts/t627_tsmom.load_bars, the 22:00
stored-clock mid): nu = (last - first) / calendar days, s^2 = sum of squared daily changes minus the drift part / calendar days, both in pips.
A buy's take lies above, so its toward-the-take drift is +nu; a sell's is -nu.

THE SWAP (ours only). The Robo specification (scripts/t627_tsmom.spec_swap: tick_cache/<SYM>/spec.json, EURUSD from the T-578 census), swap
points per lot per night, Wednesday x3, weekend 0 (t627 night_weights). The lot held is read from the side's own margin curve, not from a lot
ladder: for a Forex margin (contract x price / leverage) the swap of one night is margin x leverage x swap points x point / price, whatever the
account currency (self-test). Leverage 500: the card flags of the T215 control cards (--account-leverage 500) and t508 LAB_LEVERAGE.
The history eras: no swap of that time exists in the repo (T-532: the engine charges today's specification over the whole history; T-577: no
history of rates) - ГРАНИЦА КОРПУСА; the history part of the swap rule uses today's sign and says so.

THE STRUCTURAL RULE. Per leg and era: each side's share of the portfolio's deepest joint hour (T-629 worst_share over the 7 live legs on one
account) and its hang days (basket-days beyond 30 days, censored included), split by the swap sign of the side (Robo today), per leg with
scripts/leg_or_law.judge and per era; the sign on ours against the sign on each history era (both directions of the ours / history split).

    python -X utf8 scripts/t633_hang_time.py --mini                                   # the judged mini-run: GBPCAD, all eras
    python -X utf8 scripts/t633_hang_time.py --report --write docs/reports/T633_hang_time.txt
    python -X utf8 scripts/t633_hang_time.py --self-test

table:ok - the tables are survival slopes and curve shares, not run results of arms; every per-cell row carries its basket (cycle) count.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t629_side_burden as B          # noqa: E402  (load, window_leg, joint, worst_share, _ep: reused, not copied)

LIVE = B.LIVE
ERAS = B.ERAS
SIDES = B.SIDES
NAME = B.NAME
DAY = 86400.0
T0 = 7.0                 # days: the tail starts here
T30 = 30.0               # days: a basket older than this is a hang for the swap and hang-day measures
MIN_RISK = 5             # the tail is read up to the last time with at least this many baskets at risk
MIN_TAIL = 8             # fewer baskets beyond T0 give no slope
NPTS = 12
REF = -0.5
BOOT = 200
NSIM = 20000
SEED = 633
LEV = 500.0
MATERIAL_SHARE = 0.10
MATERIAL_HANG = 0.20
P1_BAND = (-0.7, -0.3)
PRED = [
    ("P1", 0.60, "pooled history (early+mid, both sides) tail slope in [-0.7, -0.3] on >= 4 of 7 legs"),
    ("P2", 0.55, "ours slope steeper (more negative) than the pooled history on >= 5 of 7 legs"),
    ("P3", 0.65, "on ours the swap-earning side has a lower floor share than the charged side on <= 4 of 7 legs"),
    ("P4", 0.60, "on ours the swap over baskets older than 30 days is < 15 percent of their worst floating"),
    ("P5", 0.50, "the drift control reproduces the observed slope better than the driftless one on >= 4 of 7 legs"),
]


# ----------------------------------------------------------------------------- baskets and Kaplan-Meier
def baskets(doc: dict, side: str, a: int, b: int) -> dict:
    """The side's baskets opened inside [a, b): lifetime in days, event 1 = closed inside, 0 = right-censored at b. Also the count of baskets
    opened before a (excluded) and of overlapping baskets of the side (expected 0: one basket per side)."""
    want = 1 if side == "long" else -1
    rows, before = [], 0
    for c in doc.get("cycles_raw") or []:
        if c.get("direction") != want or not c.get("open_time"):
            continue
        o = B._ep(c["open_time"])
        if o < a:
            before += 1
            continue
        if o >= b:
            continue
        ce = B._ep(c["close_time"]) if c.get("close_time") else None
        if c.get("closed") and ce is not None and ce <= b:
            rows.append((o, ce, 1, int(c.get("levels") or 0), float(c.get("profit") or 0.0)))
        else:
            rows.append((o, b, 0, int(c.get("levels") or 0), float(c.get("profit") or 0.0)))
    rows.sort()
    overlaps = sum(1 for x, y in zip(rows, rows[1:]) if y[0] < x[1])
    o = np.array([r[0] for r in rows], dtype=np.int64)
    e = np.array([r[1] for r in rows], dtype=np.int64)
    return {"open": o, "end": e, "event": np.array([r[2] for r in rows], dtype=np.int64), "dur": (e - o) / DAY,
            "levels": np.array([r[3] for r in rows], dtype=np.int64), "before": before, "overlaps": overlaps, "b": b}


def km(dur, ev):
    """Kaplan-Meier: (event times, S after each, at-risk count at each)."""
    dur = np.asarray(dur, dtype=float)
    ev = np.asarray(ev, dtype=np.int64)
    if dur.size == 0 or ev.sum() == 0:
        return np.zeros(0), np.zeros(0), np.zeros(0, dtype=np.int64)
    ts, d = np.unique(dur[ev == 1], return_counts=True)
    srt = np.sort(dur)
    n = dur.size - np.searchsorted(srt, ts, side="left")
    S = np.cumprod(1.0 - d / n)
    return ts, S, n


def surv_at(grid, ts, S):
    i = np.searchsorted(ts, np.asarray(grid, dtype=float), side="right") - 1
    return np.where(i >= 0, S[np.clip(i, 0, None)] if S.size else 1.0, 1.0)


def tail_slope(dur, ev, t0: float = T0, min_risk: int = MIN_RISK, npts: int = NPTS):
    """OLS slope of log S on log t over the tail t > t0 (conditional KM on the baskets beyond t0), or None when the tail is too thin."""
    dur = np.asarray(dur, dtype=float)
    ev = np.asarray(ev, dtype=np.int64)
    m = dur > t0
    if m.sum() < MIN_TAIL:
        return None
    d, e = dur[m], ev[m]
    if e.sum() < 3:
        return None
    t_end = np.sort(d)[::-1][min_risk - 1]
    if t_end <= 1.5 * t0:
        return None
    ts, S, _n = km(d, e)
    grid = np.geomspace(t0, t_end, npts)
    Sg = surv_at(grid, ts, S)
    if Sg.min() <= 0:
        return None
    return float(np.polyfit(np.log(grid), np.log(Sg), 1)[0])


def boot_band(dur, ev, n: int, rng):
    dur = np.asarray(dur, dtype=float)
    ev = np.asarray(ev, dtype=np.int64)
    N = dur.size
    vals = []
    if N == 0 or n <= 0:
        return None
    for _ in range(n):
        i = rng.integers(0, N, N)
        s = tail_slope(dur[i], ev[i])
        if s is not None:
            vals.append(s)
    if len(vals) < max(10, n // 4):
        return None
    return (float(np.percentile(vals, 5)), float(np.percentile(vals, 95)), len(vals))


# ----------------------------------------------------------------------------- the walk control
def fpt(a: float, s: float, nu: float, n: int, rng):
    """First-passage times (days) of a Brownian walk with sd s per sqrt(day) and drift nu per day TOWARD a barrier at distance a; inf = never."""
    if s <= 0 or a <= 0:
        raise ValueError("fpt needs a > 0 and s > 0")
    if abs(nu) < 1e-12:
        z = rng.standard_normal(n)
        return (a / s) ** 2 / np.maximum(z * z, 1e-300)
    T = rng.wald(a / abs(nu), (a / s) ** 2, n)
    if nu < 0:
        p = math.exp(-2.0 * abs(nu) * a / (s * s))
        T = np.where(rng.random(n) < p, T, np.inf)
    return T


def null_band(a: float, s: float, cens_days, m: int, rng, reps: int = BOOT, obs=None):
    """The driftless law AT THE OBSERVED TAIL SIZE: m first-passage times drawn from the Levy law conditional on T > T0, each censored by a
    (window end - open) of the cell longer than T0; the 5-95 band of the slope over `reps` draws and the share of null slopes at or below the
    observed one (one-sided p of 'steeper than the walk'). None when the tail is too thin for a slope."""
    if m < MIN_TAIL:
        return None
    pool = np.zeros(0)
    while pool.size < 50 * m:
        T = fpt(a, s, 0.0, 200000, rng)
        pool = np.concatenate([pool, T[T > T0]])
    cens = np.asarray(cens_days, dtype=float)
    cens = cens[cens > T0]
    if cens.size == 0:
        return None
    vals = []
    for _ in range(reps):
        T = rng.choice(pool, m)
        C = rng.choice(cens, m)
        sl = tail_slope(np.minimum(T, C), (T <= C).astype(np.int64))
        if sl is not None:
            vals.append(sl)
    if len(vals) < max(10, reps // 4):
        return None
    v = np.array(vals)
    return {"lo": float(np.percentile(v, 5)), "hi": float(np.percentile(v, 95)), "median": float(np.median(v)),
            "p_steeper": (float(np.mean(v <= obs)) if obs is not None else None), "reps": len(vals)}


def control_slope(a: float, s: float, nu: float, cens_days, rng, nsim: int = NSIM):
    C = rng.choice(np.asarray(cens_days, dtype=float), nsim)
    T = fpt(a, s, nu, nsim, rng)
    ev = (T <= C).astype(np.int64)
    return tail_slope(np.minimum(T, C), ev), float(np.mean(T > T0))


def vol_drift(ep, mid, pip: float, a: int, b: int) -> dict:
    """Daily sd (pips per sqrt(calendar day)) and drift (pips per calendar day) of the leg's daily samples inside [a, b)."""
    m = (ep >= a) & (ep < b)
    ep, mid = ep[m], mid[m]
    days = (ep[-1] - ep[0]) / DAY
    nu = (mid[-1] - mid[0]) / pip / days
    dx = np.diff(mid) / pip
    dt = np.diff(ep) / DAY
    s = math.sqrt(float(np.sum((dx - nu * dt) ** 2)) / days)
    return {"s": s, "nu": nu, "days": days, "n": int(ep.size), "first": float(mid[0]), "last": float(mid[-1])}


# ----------------------------------------------------------------------------- swap
def swap_night(margin: float, swap_pts: float, point: float, price: float, lev: float = LEV) -> float:
    """Money of one swap night of a position whose Forex margin is `margin` (contract x lots x base->account / lev):
    lots x contract x swap_pts x point x quote->account = margin x lev x swap_pts x point / price."""
    return margin * lev * swap_pts * point / price


def basket_swap(o: int, e: int, hour_ep, margin, day_ep, day_mid, swap_pts: float, point: float, night_weight) -> float:
    total = 0.0
    for d in range(int(o // DAY), int(e // DAY)):
        w = night_weight(d, d + 1)
        if not w:
            continue
        r = (d + 1) * DAY
        i = int(np.searchsorted(hour_ep, r, side="left")) - 1
        j = int(np.searchsorted(day_ep, r, side="right")) - 1
        if i < 0 or j < 0:
            continue
        mg = margin[i]
        if mg is None or not (mg == mg):
            continue
        total += swap_night(float(mg), swap_pts, point, float(day_mid[j])) * w
    return total


def basket_worst(o: int, e: int, hour_ep, fmin) -> float:
    lo = int(np.searchsorted(hour_ep, o - 3600, side="left"))
    hi = int(np.searchsorted(hour_ep, e, side="right"))
    vals = [v for v in fmin[lo:hi] if v is not None and v == v]
    return min(vals) if vals else 0.0


def swap_side_class(spec: dict) -> dict:
    """The earning side by today's Robo sign: strict = a side with positive swap points (None if no side earns); relative = the side with the
    larger points (the less charged one when both pay)."""
    sl, ss = spec["swap_long"], spec["swap_short"]
    rel = "long" if sl > ss else "short"
    strict = rel if (sl if rel == "long" else ss) > 0 else None
    return {"relative": rel, "strict": strict, "charged": "short" if rel == "long" else "long"}


# ----------------------------------------------------------------------------- the study
def take_pips(sym: str) -> dict:
    import champions
    from python_bridge.catalog import cardfile
    e = champions.effective(sym)
    cfg = cardfile.read_json(e["source"]).get("config") or {}
    out = {"long": cfg.get("take_proffit_base_pips_buy"), "short": cfg.get("take_proffit_base_pips_sell"), "run_id": e["run_id"],
           "catalog": e["catalog"]}
    if out["long"] is None or out["short"] is None:
        raise KeyError("%s: the champion card carries no take_proffit_base_pips" % sym)
    return out


def study(views: dict, boot: int = BOOT, nsim: int = NSIM, burden: bool = True, log=print) -> dict:
    import t627_tsmom as T7
    import closed_hours as CH
    import leg_or_law as LL
    rng = np.random.default_rng(SEED)
    R = {"cells": {}, "pooled": {}, "swap": {}, "burden": {}, "judge": {}, "agree": {}, "takes": {}, "specs": {}}
    for sym, eras in views.items():
        tk = take_pips(sym)
        R["takes"][sym] = tk
        pip = T7.pip_of(sym)
        hist = {"dur": [], "ev": [], "a_s": [], "cens": []}
        ours = {"dur": [], "ev": [], "a_s": [], "cens": []}
        for era in ERAS:
            doc = eras.get(era)
            if doc is None:
                continue
            a, b = B._ep(doc["window"][0]), B._ep(doc["window"][1])
            ep, mid, _spr, _meta = T7.load_bars(sym, era)
            vd = vol_drift(ep, mid, pip, a, b)
            for side in SIDES:
                bk = baskets(doc, side, a, b)
                dur, ev = bk["dur"], bk["event"]
                sl = tail_slope(dur, ev)
                band = boot_band(dur, ev, boot, rng)
                cens = (bk["b"] - bk["open"]) / DAY
                nu_side = vd["nu"] if side == "long" else -vd["nu"]
                c0, p0 = control_slope(float(tk[side]), vd["s"], 0.0, cens, rng, nsim)
                cd, pd_ = control_slope(float(tk[side]), vd["s"], nu_side, cens, rng, nsim)
                R["cells"][(sym, era, side)] = {
                    "window": doc["window"], "n": int(dur.size), "closed": int(ev.sum()), "censored": int((ev == 0).sum()),
                    "before": bk["before"], "overlaps": bk["overlaps"], "tail_n": int((dur > T0).sum()), "tail_ev": int(((dur > T0) & (ev == 1)).sum()),
                    "over30": int((dur > T30).sum()), "max_days": float(dur.max()) if dur.size else 0.0,
                    "hang_days": float(np.sum(np.clip(dur - T30, 0, None))),
                    "censored_ages": [round(float(x), 1) for x in dur[ev == 0]],
                    "slope": sl, "band": band, "ctrl0": c0, "ctrl_drift": cd, "ctrl0_tail_frac": p0, "ctrl_drift_tail_frac": pd_,
                    "obs_tail_frac": float(np.mean(dur > T0)) if dur.size else None,
                    "s": vd["s"], "nu": vd["nu"], "nu_side": nu_side, "take": tk[side],
                    "null": null_band(float(tk[side]), vd["s"], cens, int((dur > T0).sum()), rng, boot, sl)}
                tgt = ours if era == "ours" else hist
                tgt["dur"].append(dur)
                tgt["ev"].append(ev)
                tgt["a_s"].append(float(tk[side]) / vd["s"])
                tgt["cens"].append(cens)
                log("[t633] %s %s %s: %d baskets, %d censored, %d beyond 7 d, slope %s, ctrl0 %s, ctrl drift %s" % (
                    sym, era, NAME[side], dur.size, int((ev == 0).sum()), int((dur > T0).sum()), _f(sl, 2), _f(c0, 2), _f(cd, 2)))
        for key, pool in (("hist", hist), ("ours", ours)):
            if pool["dur"]:
                d = np.concatenate(pool["dur"])
                e = np.concatenate(pool["ev"])
                sl = tail_slope(d, e)
                R["pooled"][(sym, key)] = {"n": int(d.size), "censored": int((e == 0).sum()), "tail_n": int((d > T0).sum()),
                                           "slope": sl, "band": boot_band(d, e, boot, rng),
                                           "null": null_band(float(np.median(pool["a_s"])), 1.0, np.concatenate(pool["cens"]), int((d > T0).sum()), rng, boot, sl)}
        # swap on ours
        doc = eras.get("ours")
        if doc is not None:
            spec = T7.spec_swap(sym)
            R["specs"][sym] = {k: spec[k] for k in ("swap_long", "swap_short", "point", "broker", "fetched_at")}
            R["specs"][sym]["path"] = os.path.relpath(spec["path"], ROOT)
            a, b = B._ep(doc["window"][0]), B._ep(doc["window"][1])
            dep, dmid, _s, _m = T7.load_bars(sym, "ours")
            out = {}
            for side in SIDES:
                sd = doc["sides"][side]
                hep = np.asarray(sd["hour_epoch"], dtype=np.int64)
                mg = CH.carried(sd["margin_close"])
                fmin = sd["floating_min"]
                bk = baskets(doc, side, a, b)
                pts = spec["swap_long"] if side == "long" else spec["swap_short"]
                rows = []
                for o, e, ev, lv, dd in zip(bk["open"], bk["end"], bk["event"], bk["levels"], bk["dur"]):
                    if dd <= T30:
                        continue
                    sw = basket_swap(int(o), int(e), hep, mg, dep, dmid, pts, spec["point"], T7.night_weights)
                    wf = basket_worst(int(o), int(e), hep, fmin)
                    rows.append({"open": B._day(int(o)), "days": round(float(dd), 1), "closed": bool(ev), "levels": int(lv), "swap": sw, "worst": wf})
                out[side] = {"pts": pts, "rows": rows, "swap": sum(r["swap"] for r in rows), "worst": sum(r["worst"] for r in rows)}
            R["swap"][sym] = out
    if not burden:
        return R
    # the structural rule: floor share at the joint worst hour and hang days, by today's swap sign
    for era in ERAS:
        syms = [s for s in views if era in views[s]]
        if len(syms) < 2:
            continue
        legs = {s: B.window_leg(views[s][era]) for s in syms}
        jb = B.joint(list(legs.values()))
        parts = {(s, sd): B.window_leg(views[s][era], (sd,)) for s in syms for sd in SIDES}
        w, share = B.worst_share(jb, parts)
        tot = sum(v for v in share.values() if v < 0)
        eff_share, eff_hang, rows = {}, {}, {}
        for s in syms:
            cls = swap_side_class(R["specs"][s]) if s in R["specs"] else None
            if cls is None:
                continue
            fr = {sd: (share[(s, sd)] / tot if tot < 0 else 0.0) for sd in SIDES}
            hd = {sd: R["cells"][(s, era, sd)]["hang_days"] for sd in SIDES}
            earn, chg = cls["relative"], cls["charged"]
            eff_share[s] = fr[chg] - fr[earn]
            hs = hd[chg] + hd[earn]
            eff_hang[s] = (hd[chg] - hd[earn]) / hs if hs > 0 else float("nan")
            rows[s] = {"earn": earn, "strict": cls["strict"] is not None, "share": fr, "hang_days": hd,
                       "eff_share": eff_share[s], "eff_hang": eff_hang[s],
                       "leg_floor_side": B.floor_side(legs[s], {sd: parts[(s, sd)] for sd in SIDES})}
        R["burden"][era] = {"worst_at": w, "tot": tot, "rows": rows}
        R["judge"][(era, "share")] = LL.judge(eff_share, material=MATERIAL_SHARE, name="charged minus earning floor share, %s" % era)
        R["judge"][(era, "hang")] = LL.judge(eff_hang, material=MATERIAL_HANG, name="charged minus earning hang days (normalised), %s" % era)
    for era in ("early", "mid"):
        if era in R["burden"] and "ours" in R["burden"]:
            for what in ("eff_share", "eff_hang"):
                agree = n = 0
                for s, r in R["burden"]["ours"]["rows"].items():
                    h = R["burden"][era]["rows"].get(s)
                    if h is None or not (r[what] == r[what]) or not (h[what] == h[what]) or r[what] == 0 or h[what] == 0:
                        continue
                    n += 1
                    agree += int((r[what] > 0) == (h[what] > 0))
                R["agree"][(era, what)] = (agree, n)
    return R


# ----------------------------------------------------------------------------- scoring
def score(R: dict) -> list:
    syms = sorted({k[0] for k in R["cells"]})
    out = []
    # P1
    inb = [s for s in syms if (s, "hist") in R["pooled"] and R["pooled"][(s, "hist")]["slope"] is not None
           and P1_BAND[0] <= R["pooled"][(s, "hist")]["slope"] <= P1_BAND[1]]
    out.append(("P1", len(inb) >= 4, "%d of %d legs in [-0.7, -0.3] (%s)" % (len(inb), len(syms), ", ".join(inb) or "none")))
    # P2
    st = []
    for s in syms:
        h, o = R["pooled"].get((s, "hist")), R["pooled"].get((s, "ours"))
        if h and o and h["slope"] is not None and o["slope"] is not None and o["slope"] < h["slope"]:
            st.append(s)
    out.append(("P2", len(st) >= 5, "ours steeper on %d of %d legs (%s)" % (len(st), len(syms), ", ".join(st) or "none")))
    # P3 (strict: only legs with a side that earns swap)
    B3 = R["burden"].get("ours")
    if B3:
        strict = [s for s, r in B3["rows"].items() if r["strict"]]
        lower = [s for s in strict if B3["rows"][s]["share"][B3["rows"][s]["earn"]] < B3["rows"][s]["share"]["short" if B3["rows"][s]["earn"] == "long" else "long"]]
        rel = [s for s, r in B3["rows"].items() if r["share"][r["earn"]] < r["share"]["short" if r["earn"] == "long" else "long"]]
        tied = [s for s in strict if abs(B3["rows"][s].get("eff_share", 1.0)) < 0.01]
        out.append(("P3", len(lower) <= 4, "earning side lower on %d of %d legs that have an earning side (%s); relative reading %d of %d; "
                    "with a 0.01 tie band %d lower, %d tied" % (len(lower), len(strict), ", ".join(lower) or "none", len(rel), len(B3["rows"]),
                                                              len([s for s in lower if s not in tied]), len(tied))))
    else:
        out.append(("P3", None, "no ours portfolio"))
    # P4
    sw = sum(abs(v[sd]["swap"]) for v in R["swap"].values() for sd in SIDES)
    wf = sum(abs(v[sd]["worst"]) for v in R["swap"].values() for sd in SIDES)
    ratio = sw / wf if wf > 0 else None
    per = [s for s, v in R["swap"].items() if sum(abs(v[sd]["worst"]) for sd in SIDES) > 0 and
           sum(abs(v[sd]["swap"]) for sd in SIDES) / sum(abs(v[sd]["worst"]) for sd in SIDES) < 0.15]
    out.append(("P4", (ratio is not None and ratio < 0.15), "pooled |swap| / |worst floating| %s; per leg below 0.15 on %d of %d" % (
        _f(ratio, 3), len(per), len(R["swap"]))))
    # P5
    better = []
    for s in syms:
        e0 = ed = 0.0
        n = 0
        for era in ERAS:
            for sd in SIDES:
                c = R["cells"].get((s, era, sd))
                if c and c["slope"] is not None and c["ctrl0"] is not None and c["ctrl_drift"] is not None:
                    e0 += abs(c["slope"] - c["ctrl0"])
                    ed += abs(c["slope"] - c["ctrl_drift"])
                    n += 1
        if n and ed < e0:
            better.append(s)
    out.append(("P5", len(better) >= 4, "drift control closer (sum of |obs - control| over the leg's cells) on %d of %d legs (%s)" % (
        len(better), len(syms), ", ".join(better) or "none")))
    return out


# ----------------------------------------------------------------------------- report
def _f(x, nd=0):
    return "-" if x is None or (isinstance(x, float) and x != x) else ("%+.*f" % (nd, x) if nd and isinstance(x, float) and x < 0 else "%.*f" % (nd, x))


def _band(b):
    return "-" if not b else "[%.2f, %.2f]" % (b[0], b[1])


def render(R: dict, views: dict, mini: bool = False) -> str:
    o = io.StringIO()
    p = lambda *a: print(*a, file=o)
    p("T-633 HANG TIME LAW AND SWAP SIDE OF THE LIVE LEGS ON THREE ERAS (zero engine; basket lifetimes, Kaplan-Meier, walk control)%s" % (" - MINI" if mini else ""))
    p("ПРОИСХОЖДЕНИЕ: scripts/t633_hang_time.py --report; views = t629_side_burden.load (t508_floor_levers._era_views: ours = T215 robo control cards")
    p("  2022-06..2026-07, early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01 from logs/t485_hist); baskets = cycles_raw, open at the window end")
    p("  = right-censored (Kaplan-Meier); tail = t > %d days, slope of log S on log t over %d log points up to the last time with >= %d at risk;" % (T0, NPTS, MIN_RISK))
    p("  band = 5-95 percent of %d bootstrap draws over baskets; control = first passage of a Brownian walk to the champion take" % R.get("_boot", BOOT))
    p("  (take_proffit_base_pips_<side>, scripts/champions.effective), s and drift from logs/t627/bars_<SYM>_<era>.parquet (daily 22:00 mid),")
    p("  %d draws, censored by the cell's own (window end - open); swap = Robo spec via t627_tsmom.spec_swap, lots from the side margin curve" % R.get("_nsim", NSIM))
    p("  at leverage %d; burden = side floating at the 7-leg joint worst hour (T-629 worst_share) and basket-days beyond %d days." % (LEV, T30))
    for sym in views:
        tk = R["takes"].get(sym)
        if tk:
            p("  source %s: champion %s %s, take buy %s / sell %s pips; eras %s" % (sym, tk["catalog"], tk["run_id"], tk["long"], tk["short"],
                                                                                 ", ".join("%s %s..%s" % (e, views[sym][e]["window"][0], views[sym][e]["window"][1]) for e in ERAS if e in views[sym])))
    p("")
    p("1. PER LEG, ERA AND SIDE: basket lifetime tail (cycles = baskets opened in the window; cens = open at the window end)")
    p("%-7s %-5s %-4s | %6s %5s %4s %4s | %5s %6s | %6s %-15s | %-15s %5s | %6s %6s | %6s %7s %5s" % (
        "leg", "era", "side", "cycles", "cens", "pre", "ovl", ">7d", "maxd", "slope", "band 5-95", "walk at n 5-95", "p<=", "ctrl0", "ctrlD", "s/day", "drift", "take"))
    for sym in views:
        for era in ERAS:
            for sd in SIDES:
                c = R["cells"].get((sym, era, sd))
                if not c:
                    continue
                nb = c.get("null")
                p("%-7s %-5s %-4s | %6d %5d %4d %4d | %5d %6.0f | %6s %-15s | %-15s %5s | %6s %6s | %6.1f %+7.2f %5s" % (
                    sym, era, NAME[sd], c["n"], c["censored"], c["before"], c["overlaps"], c["tail_n"], c["max_days"], _f(c["slope"], 2),
                    _band(c["band"]), _band((nb["lo"], nb["hi"]) if nb else None), _f(nb["p_steeper"], 3) if nb and nb["p_steeper"] is not None else "-",
                    _f(c["ctrl0"], 2), _f(c["ctrl_drift"], 2), c["s"], c["nu_side"], c["take"]))
    p("  pre = opened before the window (excluded); ovl = overlapping baskets of one side (0 = one basket per side holds); drift = pips/day toward the take")
    p("  walk at n = the driftless walk's slope at the cell's OWN tail size (Levy law beyond 7 days, the cell's censoring), p<= = share of those")
    p("  null slopes at or below the observed one (small = the observed tail is steeper than a walk's would be at that sample size)")
    cl = [c for c in R["cells"].values() if c["slope"] is not None and c.get("null")]
    below = sum(1 for c in cl if c["slope"] < c["null"]["lo"])
    above = sum(1 for c in cl if c["slope"] > c["null"]["hi"])
    p("  cells with a slope: %d; below the walk band %d, inside %d, above %d; median observed slope %.2f, median walk-at-n %.2f" % (
        len(cl), below, len(cl) - below - above, above, float(np.median([c["slope"] for c in cl])) if cl else float("nan"),
        float(np.median([c["null"]["median"] for c in cl])) if cl else float("nan")))
    e0 = [abs(c["slope"] - c["ctrl0"]) for c in R["cells"].values() if c["slope"] is not None and c["ctrl0"] is not None and c["ctrl_drift"] is not None]
    ed = [abs(c["slope"] - c["ctrl_drift"]) for c in R["cells"].values() if c["slope"] is not None and c["ctrl0"] is not None and c["ctrl_drift"] is not None]
    if e0:
        p("  median |observed - control| over the cells: driftless %.2f, drift %.2f (neither reproduces the level)" % (float(np.median(e0)), float(np.median(ed))))
    ncens = sum(c["censored"] for c in R["cells"].values())
    p("  censored baskets entered as censored: %d of %d; their ages at the window end (days, older than 7 shown):" % (ncens, sum(c["n"] for c in R["cells"].values())))
    p("   " + "; ".join("%s %s %s %s" % (k[0], k[1], NAME[k[2]], ",".join("%.0f" % x for x in c["censored_ages"] if x > T0))
                        for k, c in R["cells"].items() if any(x > T0 for x in c["censored_ages"])))
    p("")
    p("   share of baskets beyond 7 days: observed / driftless control / drift control")
    for sym in views:
        bits = []
        for era in ERAS:
            for sd in SIDES:
                c = R["cells"].get((sym, era, sd))
                if c:
                    bits.append("%s %s %.3f/%.3f/%.3f" % (era, NAME[sd], c["obs_tail_frac"] or 0.0, c["ctrl0_tail_frac"], c["ctrl_drift_tail_frac"]))
        p("   %-7s %s" % (sym, "; ".join(bits)))
    p("")
    p("2. PER LEG: pooled tail slope (history = early+mid, both sides; ours = both sides); reference %.1f" % REF)
    p("%-7s | %6s %5s %5s %6s %-15s %-15s | %6s %5s %5s %6s %-15s %-15s | %-7s" % (
        "leg", "cycles", "cens", ">7d", "hist", "band", "walk at n", "cycles", "cens", ">7d", "ours", "band", "walk at n", "steeper"))
    for sym in views:
        h, q = R["pooled"].get((sym, "hist")), R["pooled"].get((sym, "ours"))
        if not h or not q:
            continue
        stp = "-" if h["slope"] is None or q["slope"] is None else ("ours" if q["slope"] < h["slope"] else "hist")
        nh, nq = h.get("null"), q.get("null")
        p("%-7s | %6d %5d %5d %6s %-15s %-15s | %6d %5d %5d %6s %-15s %-15s | %-7s" % (
            sym, h["n"], h["censored"], h["tail_n"], _f(h["slope"], 2), _band(h["band"]), _band((nh["lo"], nh["hi"]) if nh else None),
            q["n"], q["censored"], q["tail_n"], _f(q["slope"], 2), _band(q["band"]), _band((nq["lo"], nq["hi"]) if nq else None), stp))
    p("")
    if R["swap"]:
        p("3. SWAP ON OURS (Robo today): baskets older than %d days, swap over their lives against their worst floating" % T30)
        p("%-7s %-4s | %7s | %6s %6s | %10s %11s %7s" % ("leg", "side", "pts", "hangs", "closed", "swap", "worst fl", "ratio"))
        for sym, v in R["swap"].items():
            for sd in SIDES:
                x = v[sd]
                p("%-7s %-4s | %7.1f | %6d %6d | %10.0f %11.0f %7s" % (sym, NAME[sd], x["pts"], len(x["rows"]), sum(1 for r in x["rows"] if r["closed"]),
                                                                      x["swap"], x["worst"], _f(abs(x["swap"]) / abs(x["worst"]), 3) if x["worst"] else "-"))
        p("   swap sources: " + "; ".join("%s %s (%s)" % (s, R["specs"][s]["path"], str(R["specs"][s]["fetched_at"])[:10]) for s in R["specs"]))
        p("")
    if R["burden"]:
        p("4. THE STRUCTURAL RULE: side burden by today's swap sign (earn = the side with the larger swap points; * = it really earns, > 0)")
        p("%-5s %-7s | %-5s | %9s %9s | %8s %8s | %7s %7s | %-5s" % ("era", "leg", "earn", "share ern", "share chg", "hangd e", "hangd c", "eff sh", "eff hd", "floor"))
        for era in ERAS:
            Bq = R["burden"].get(era)
            if not Bq:
                continue
            for sym, r in Bq["rows"].items():
                e = r["earn"]
                c = "short" if e == "long" else "long"
                p("%-5s %-7s | %-4s%s | %9.3f %9.3f | %8.0f %8.0f | %+7.3f %7s | %-5s" % (
                    era, sym, NAME[e], "*" if r["strict"] else " ", abs(r["share"][e]) if abs(r["share"][e]) < 5e-4 else r["share"][e],
                    abs(r["share"][c]) if abs(r["share"][c]) < 5e-4 else r["share"][c],
                    r["hang_days"][e], r["hang_days"][c], r["eff_share"], _f(r["eff_hang"], 3), NAME.get(r["leg_floor_side"], "-")))
            nchg = sum(1 for r in Bq["rows"].values() if r["leg_floor_side"] == ("short" if r["earn"] == "long" else "long"))
            p("   %s: joint worst hour %s, negative total %.0f; the leg's own floor side (T-629 floor_side) is the charged side on %d of %d legs" % (
                era, B._day(Bq["worst_at"]) if Bq["worst_at"] else "-", Bq["tot"], nchg, len(Bq["rows"])))
        p("   share = the side's floating at the joint worst hour over the negative total of all 14 leg-sides; floor = the side lower at the LEG's own")
        p("   worst combined hour; effect > 0 = the charged side carries more (the swap rule holds on that leg); eff hd = (c - e) / (c + e) of hang days")
        for (era, what), j in sorted(R["judge"].items()):
            ups = sum(1 for v in j["effects"].values() if v > 0)
            p("   leg_or_law %-5s %-5s: %s; %d legs, %d up; strongest %s %+.3f; sign test p %s" % (
                era, what, j["verdict"], j["n_legs"], ups, j["top_leg"], j["top_effect"], _f(j["p_sign"], 3)))
        for (era, what), (ag, n) in sorted(R["agree"].items()):
            p("   ours <-> %-5s %-9s: same sign on %d of %d legs" % (era, what, ag, n))
        p("")
    p("5. PREDICTIONS predict_1102 (written 02.11.2026 about 20:05 before any number; verbatim in docs/tasks.yaml T-633)")
    sc = dict((k, (v, t)) for k, v, t in score(R))
    for k, pr, txt in PRED:
        v, t = sc.get(k, (None, "-"))
        p("   (%s) p=%.2f %s: %s - %s" % (k, pr, txt, "HIT" if v else ("MISS" if v is not None else "n/a"), t))
    p("")
    p("CAVEATS (each with its kind)")
    p(" * ГРАНИЦА КОРПУСА: the swap of the history eras is not in the repo (T-532: the engine charges today's specification over the whole history;")
    p("   T-577: no history of rates); the history floating carries today's swap on old prices, and section 4 labels history sides by today's sign.")
    p(" * ГРАНИЦА КОРПУСА: one Robo swap snapshot (July 2026; EURUSD October 2026) is charged over all of 2022-2026 in the ours card and here.")
    p(" * DEBT T-594: the take distance is the champion's NOMINAL base take (vol_ratio 1); the champions trade the adaptive base.")
    p(" * DEBT T-633: the control walks to a FIXED take from the entry, a basket's target moves with its knees (break-even plus take); the driftless")
    p("   tail exponent -0.5 does not depend on the distance, the drift control's cutoff (a/|nu|) does.")
    p(" * ГРАНИЦА КОРПУСА: three eras are three observations per leg; the seven legs share currencies and dates (3.2 independent blocks, T-583.1).")
    return o.getvalue()


def to_json(R: dict) -> dict:
    return {"cells": {"%s|%s|%s" % k: v for k, v in R["cells"].items()},
            "pooled": {"%s|%s" % k: v for k, v in R["pooled"].items()},
            "swap": {s: {sd: {"pts": x["pts"], "swap": x["swap"], "worst": x["worst"], "rows": x["rows"]} for sd, x in v.items()} for s, v in R["swap"].items()},
            "specs": R["specs"], "takes": R["takes"],
            "burden": {e: {"worst_at": b["worst_at"], "tot": b["tot"], "rows": b["rows"]} for e, b in R["burden"].items()},
            "judge": {"%s|%s" % k: {kk: vv for kk, vv in j.items()} for k, j in R["judge"].items()},
            "agree": {"%s|%s" % k: v for k, v in R["agree"].items()},
            "score": [[k, v, t] for k, v, t in score(R)]}


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    bad, seen = [], []

    def ok(c, m):
        seen.append(m)
        if not c:
            bad.append(m)

    rng = np.random.default_rng(1)
    # KM by hand: durations 1,2,2,3,4 with events 1,1,0,1,0
    ts, S, n = km([1, 2, 2, 3, 4], [1, 1, 0, 1, 0])
    ok(list(ts) == [1.0, 2.0, 3.0] and np.allclose(S, [0.8, 0.6, 0.3]) and list(n) == [5, 4, 2], "KM by hand: %r %r %r" % (ts, S, n))
    ok(np.allclose(surv_at([0.5, 1.0, 2.5, 9.0], ts, S), [1.0, 0.8, 0.6, 0.3]), "S between event times is the last step")
    # censored exponential: KM recovers exp(-t/10); dropping the censored would not
    T = rng.exponential(10.0, 20000)
    C = rng.uniform(0, 30, 20000)
    dur, ev = np.minimum(T, C), (T <= C).astype(int)
    ts, S, _ = km(dur, ev)
    s10 = float(surv_at([10.0], ts, S)[0])
    ok(abs(s10 - math.exp(-1)) < 0.02, "censored exponential: KM S(10) %.3f vs %.3f" % (s10, math.exp(-1)))
    ts2, S2, _ = km(dur[ev == 1], np.ones(int(ev.sum()), dtype=int))
    ok(float(surv_at([10.0], ts2, S2)[0]) < s10 - 0.05, "dropping the censored biases S(10) down")
    # known power law: S(t) = (t/7)^-0.8 beyond 7 days, with short baskets mixed in and late censoring
    n = 6000
    tail = 7.0 * rng.random(n) ** (-1.0 / 0.8)
    short = rng.uniform(0, 7, 4 * n)
    d = np.concatenate([tail, short])
    C = rng.uniform(200, 4000, d.size)
    sl = tail_slope(np.minimum(d, C), (d <= C).astype(int))
    ok(sl is not None and abs(sl + 0.8) < 0.08, "power law -0.8 recovered: %s" % sl)
    ok(tail_slope(np.ones(50), np.ones(50, dtype=int)) is None, "no tail, no slope")
    band = boot_band(np.minimum(d, C)[:3000], (d <= C).astype(int)[:3000], 60, rng)
    ok(band is not None and band[0] < band[1], "bootstrap band is an interval: %r" % (band,))
    # driftless first passage: the sampler's tail slope near -0.5, and a brute-force discrete walk agrees
    T = fpt(1.0, 1.0, 0.0, 40000, rng)
    sl = tail_slope(np.minimum(T, 1e6), (T <= 1e6).astype(int), t0=7.0)
    ok(sl is not None and abs(sl + 0.5) < 0.06, "Levy sampler slope %s near -0.5" % sl)
    W, steps, a = 3000, 4000, 2.0
    pos = np.zeros(W)
    hit = np.full(W, np.inf)
    for k0 in range(0, steps, 500):
        path = pos[:, None] + np.cumsum(rng.standard_normal((W, 500)), axis=1)
        crossed = path >= a
        first = np.where(crossed.any(axis=1), crossed.argmax(axis=1) + 1 + k0, np.inf)
        hit = np.where(np.isinf(hit), first, hit)
        pos = path[:, -1]
    ev = np.isfinite(hit).astype(int)
    sl_walk = tail_slope(np.where(ev == 1, hit, steps), ev, t0=20.0)
    ok(sl_walk is not None and abs(sl_walk + 0.5) < 0.12, "discrete walk first-passage slope %s near -0.5" % sl_walk)
    med_s = float(np.median(fpt(a + 0.5826, 1.0, 0.0, 40000, rng)))          # Siegmund's lattice correction: barrier + 0.5826 sd of one step
    med_w = float(np.median(np.where(ev == 1, hit, np.inf)))
    ok(abs(math.log(med_s / med_w)) < 0.15, "sampler (lattice-corrected barrier) and discrete walk agree on the median: %.1f vs %.1f" % (med_s, med_w))
    # drift: toward -> mean a/nu; away -> hit fraction exp(-2|nu|a/s^2)
    T = fpt(10.0, 3.0, 0.5, 40000, rng)
    ok(abs(T.mean() / 20.0 - 1) < 0.03, "drift toward the take: mean %.2f vs a/nu 20" % T.mean())
    T = fpt(10.0, 10.0, -1.0, 40000, rng)
    ok(abs(np.isfinite(T).mean() - math.exp(-0.2)) < 0.01, "drift away: hit fraction %.3f vs %.3f" % (np.isfinite(T).mean(), math.exp(-0.2)))
    nb = null_band(10.0, 30.0, np.full(100, 3000.0), 40, rng, 100, obs=-1.5)
    ok(nb is not None and nb["lo"] < -0.5 < nb["hi"] and abs(nb["median"] + 0.5) < 0.15 and nb["p_steeper"] < 0.2,
       "the walk at a tail of 40 baskets: band holds -0.5, median near it, a slope of -1.5 is rare under it: %r" % (nb,))
    ok(null_band(10.0, 30.0, np.full(100, 3000.0), 5, rng, 50) is None, "no null band for a tail too thin to have a slope")
    c0, _ = control_slope(10.0, 30.0, 0.0, np.full(100, 3000.0), rng, 20000)
    cd, _ = control_slope(10.0, 30.0, -1.0, np.full(100, 3000.0), rng, 20000)
    ok(c0 is not None and cd is not None and cd > c0, "a drift away from the take flattens the tail: %s > %s" % (cd, c0))
    # vol and drift from daily samples: a straight line has drift and no sd
    ep = np.arange(0, 101) * 86400
    vd = vol_drift(ep, 1.0 + 0.0001 * np.arange(101), 0.0001, 0, 101 * 86400)
    ok(abs(vd["nu"] - 1.0) < 1e-9 and vd["s"] < 1e-6, "a straight line: drift 1 pip/day, sd 0: %r" % vd)
    # swap: margin route = lot route
    lots, contract, lev = 1.0, 100000.0, 500.0
    for price, base_acc, quote_acc, pts, point in ((1.1, 1.1, 1.0, -7.0, 1e-5), (1.74, 1.27, 1.27 / 1.74, 2.9, 1e-5), (150.0, 1.0, 1 / 150.0, 7.0, 1e-3)):
        margin = lots * contract * base_acc / lev
        direct = lots * contract * pts * point * quote_acc
        ok(abs(swap_night(margin, pts, point, price, lev) - direct) < 1e-9 * max(1, abs(direct)), "swap by margin = swap by lots at price %s" % price)
    import t627_tsmom as T7
    # a basket Mon 00:00 .. next Mon 00:00 holds 7 swap nights (Wed x3, weekend 0)
    mon = 4 * 86400 * 1 + 0          # 1970-01-05 is a Monday
    hep = np.arange(mon - 3600, mon + 8 * 86400, 3600)
    mg = [200.0] * hep.size
    dep = np.arange(mon - 86400, mon + 9 * 86400, 86400)
    sw = basket_swap(mon, mon + 7 * 86400, hep, mg, dep, np.full(dep.size, 1.0), -1.0, 1e-5, T7.night_weights)
    ok(abs(sw - 7 * swap_night(200.0, -1.0, 1e-5, 1.0)) < 1e-9, "a week of a basket holds 7 swap nights: %r" % sw)
    ok(basket_worst(mon, mon + 7200, hep, [None] + [-1.0, -5.0, -2.0] + [0.0] * (hep.size - 4)) == -5.0, "the worst floating inside the basket's life")
    cls = swap_side_class({"swap_long": 0.3, "swap_short": -7.1})
    ok(cls["relative"] == "long" and cls["strict"] == "long", "AUDCAD-like: buy earns")
    cls = swap_side_class({"swap_long": -6.2, "swap_short": -4.5})
    ok(cls["relative"] == "short" and cls["strict"] is None, "EURCAD-like: both pay, sell is the less charged, no strict earner")
    # baskets: censored at the window end, before-window excluded, overlaps counted
    a0 = B._ep("2020-01-01T00:00:00")
    b0 = B._ep("2020-12-31T00:00:00")
    doc = {"cycles_raw": [
        {"direction": 1, "open_time": "2020-01-02T00:00:00", "close_time": "2020-01-12T00:00:00", "closed": True, "levels": 3},
        {"direction": 1, "open_time": "2020-12-01T00:00:00", "close_time": "2021-02-01T00:00:00", "closed": True, "levels": 9},
        {"direction": 1, "open_time": "2020-06-01T00:00:00", "close_time": None, "closed": False, "levels": 12},
        {"direction": 1, "open_time": "2019-12-01T00:00:00", "close_time": "2020-01-01T12:00:00", "closed": True, "levels": 2},
        {"direction": -1, "open_time": "2020-03-01T00:00:00", "close_time": "2020-03-02T00:00:00", "closed": True, "levels": 1}]}
    bk = baskets(doc, "long", a0, b0)
    ok(bk["before"] == 1 and bk["dur"].size == 3, "one buy before the window excluded, three inside: %r" % bk)
    ok(list(bk["event"]) == [1, 0, 0] and abs(bk["dur"][1] - 213.0) < 1e-9 and abs(bk["dur"][0] - 10.0) < 1e-9,
       "closed-after-the-end and still-open baskets are censored at the window end: %r %r" % (bk["event"], bk["dur"]))
    ok(bk["overlaps"] == 1, "the June basket still open when December's opened is an overlap: %r" % bk["overlaps"])
    # scoring on a stub
    R = {"cells": {}, "pooled": {}, "swap": {}, "burden": {}}
    for i, s in enumerate(("A", "B", "C", "D", "E", "F", "G")):
        R["pooled"][(s, "hist")] = {"slope": -0.5 if i < 5 else -1.2}
        R["pooled"][(s, "ours")] = {"slope": -0.9 if i < 5 else -0.1}
        for era in ERAS:
            R["cells"][(s, era, "long")] = {"slope": -0.6, "ctrl0": -0.5, "ctrl_drift": -0.62 if i < 3 else -0.2}
        R["swap"][s] = {"long": {"swap": -1.0, "worst": -100.0}, "short": {"swap": 0.5, "worst": -10.0}}
    R["burden"]["ours"] = {"rows": {s: {"strict": i < 6, "earn": "long", "share": {"long": 0.1 if i < 5 else 0.3, "short": 0.2}}
                                    for i, s in enumerate(("A", "B", "C", "D", "E", "F", "G"))}}
    sc = {k: v for k, v, _t in score(R)}
    ok(sc["P1"] is True, "P1: 5 legs at -0.5 is a HIT")
    ok(sc["P2"] is True, "P2: ours steeper on 5 legs (A-E -0.9 < -0.5; F, G -0.1 > -1.2)")
    ok(sc["P3"] is False, "P3: the earning side lower on 5 of 6 strict legs is a MISS")
    ok(sc["P4"] is True, "P4: 1.5 / 110 is below 0.15")
    ok(sc["P5"] is False, "P5: drift closer on 3 legs is a MISS")

    for m in bad:
        print("FAIL:", m)
    print("[t633] self-test: %d checks, %d failed" % (len(seen), len(bad)))
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: GBPCAD, all eras, no portfolio")
    ap.add_argument("--write", help="write the report here (and the numbers next to it as .json)")
    ap.add_argument("--boot", type=int, default=BOOT)
    ap.add_argument("--nsim", type=int, default=NSIM)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not (a.report or a.mini):
        ap.print_help()
        return 2
    syms = ("GBPCAD",) if a.mini else LIVE
    views = B.load(syms)
    R = study(views, boot=a.boot, nsim=a.nsim, burden=not a.mini)
    R["_boot"], R["_nsim"] = a.boot, a.nsim
    txt = render(R, views, mini=a.mini)
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
            f.write(txt)
        js = os.path.splitext(os.path.join(ROOT, a.write))[0] + ".json"
        with io.open(js, "w", encoding="utf-8") as f:
            json.dump(to_json(R), f, ensure_ascii=False, indent=1, default=str)
        print("[t633] wrote %s and %s" % (a.write, os.path.relpath(js, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
