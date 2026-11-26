# -*- coding: utf-8 -*-
"""T-669: PREMISE AFTER DEPTH - does a deep basket announce a price that keeps going? (zero engine tuning; the T-667 control kernel, mode 0)

WHY (docs/tasks.yaml T-669, FINDINGS T-667.1). T-667 step 1 found a near-zero excess over its placebo but printed no dispersion, matched the
placebo on leg and hour of week only (not on volatility), pooled nested K=8 / K=12 rows and stored no episode list. This script fixes all four.

EPISODE = a basket of the control (T-667 kernel, mode 0, the replica pinned to the cached T-667 cell) that FIRST holds K filled knees, K=8 and
K=12 reported APART (K=12 is a subset of K=8, never pooled). Measure = mid-price move over 1 / 5 / 20 days in the sick side's ADVERSE direction
(sell basket sick = price up) in units of the leg's daily ATR (14 trading days before the moment). Independent unit = LEADER: episodes of one
side whose reach lies within 20 days of the cluster's first one are one cluster (the sick basket overlaps itself).
PLACEBO = per leader 50 seeded draws of a tape hour with the SAME hour of the week AND the same ATR decile (deciles of the leg-era tape's
hourly ATR) at which NEITHER side holds K+ knees, same direction and measure. excess_i = move_i - mean(placebo_i); interval = 90 percent
bootstrap of the leaders' mean excess (2000 resamples) per leg-era, K and horizon; word = scripts/leg_or_law.py over the 7 legs
(effect = mean excess in ATR, material 0.10 ATR). Pooled rows are REFERENCE only (the unit of evidence is the leg).
CONTROLS: a PLANTED continuation (a ramp of known size added to the mid after every episode, then the whole chain re-run) that the test must
find, and a SHUFFLED negative (episodes moved to random non-basket hours) that it must not.

    python -X utf8 scripts/t669_premise.py --extract [--symbols A,B --eras early,mid --skip-done]   # tape pass, caches logs/t669/ep_*.npz
    python -X utf8 scripts/t669_premise.py --report --write docs/reports/T669_premise.txt
    python -X utf8 scripts/t669_premise.py --self-test

leg:ok - every verdict is per leg-era first; the word comes from scripts/leg_or_law.py; pooled numbers are reference.
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

DAY = 86400 * 10 ** 9
HOR = (1, 5, 20)
KS = (8, 12)
NPLAC = 50
NBOOT = 2000
MATERIAL = 0.10
CACHE = os.path.join(ROOT, "logs", "t669")
LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
SIDES = ("short", "long")
SG = {0: 1.0, 1: -1.0}      # kernel side 0 = SELL (price up is adverse), 1 = BUY
MINLEAD = 4                 # fewer leaders than this: no interval is claimed


# ----------------------------------------------------------------------------- extraction (the only part that touches ticks)
def extract(sym: str, era: str, views, log=print) -> str:
    import t667_greedy_side as M
    import t660_healthy_side as H
    import t653_toy_fidelity as T
    import json
    t0 = time.time()
    src, tp, real = H.load_inputs(sym, era, views, log)
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rowsd, geod = {}, {}
    for side in T.SIDES:
        rowsd[side] = T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True)
        geod[side] = H.side_geo_x(tp, src["cfg"], side, rowsd[side])
    runs, _info = M.gs_run(tp, geod, rowsd, fl2, 0, 8)
    ud, atr = M.day_atr(tp)
    tn, hid = tp["tn"], tp["hid"]
    Hn = int(tp["H"])
    first = np.searchsorted(hid, np.arange(Hn))
    mid = (tp["bid"] + tp["ask"]) / 2.0
    out = {"g_ns": tn[first], "g_mid": mid[first], "g_atr": atr[np.searchsorted(ud, tn[first] // DAY)],
           "g_how": (tp["hour_s"] // 3600) % 168}
    pin = {}
    cp = os.path.join(ROOT, "logs", "t667", "cell_%s_%s.json" % (sym, era))
    cached = json.load(io.open(cp, encoding="utf-8")) if os.path.exists(cp) else None
    for K in KS:
        eps = M.episode_list(runs, K)
        lead = M.leaders(eps, tn)
        out["k%d_side"%K] = np.array([0 if e[0] == "short" else 1 for e in eps], dtype=np.int64)
        out["k%d_ns"%K] = np.array([tn[e[1]] for e in eps], dtype=np.int64)
        out["k%d_h"%K] = np.array([hid[e[1]] for e in eps], dtype=np.int64)
        out["k%d_close_h"%K] = np.array([hid[e[2]] if e[2] >= 0 else Hn - 1 for e in eps], dtype=np.int64)
        out["k%d_open"%K] = np.array([tn[e[4]] for e in eps], dtype=np.int64)
        out["k%d_mid"%K] = np.array([mid[e[1]] for e in eps])
        out["k%d_atr"%K] = np.array([atr[np.searchsorted(ud, tn[e[1]] // DAY)] for e in eps])
        pin[K] = (len(eps), len(lead))
        if cached:
            s1 = cached["ctl"][str(K)]["s1"]
            if (len(eps), len(lead)) != (s1["baskets"], s1["leaders"]):
                raise RuntimeError("PIN FAILED %s %s K=%d: episodes %s vs cached T-667 (%d, %d)" % (sym, era, K, pin[K], s1["baskets"], s1["leaders"]))
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, "ep_%s_%s.npz" % (sym, era))
    np.savez_compressed(p, **out)
    log("[t669] %s %s ticks %d hours %d episodes %s (baskets, leaders) pinned to T-667 cell: %s (%.0f s)" % (
        sym, era, tp["N"], Hn, pin, bool(cached), time.time() - t0))
    return p


def load_ep(sym: str, era: str) -> dict:
    z = np.load(os.path.join(CACHE, "ep_%s_%s.npz" % (sym, era)))
    return {k: z[k] for k in z.files}


# ----------------------------------------------------------------------------- the measure (grid arrays only)
def fwd_end(G: dict, ns0, mid0, atr0, sgn, ret_start_idx=None) -> np.ndarray:
    """[n, len(HOR)]: sgn x (grid mid at the first hour start >= ns0 + h days - mid0) / atr0; NaN past the end or without an ATR."""
    g_ns, g_mid = G["g_ns"], G["g_mid"]
    N = g_ns.size
    ns0 = np.asarray(ns0, dtype=np.int64)
    out = np.full((ns0.size, len(HOR)), np.nan)
    ok0 = np.asarray(atr0) > 0
    for j, h in enumerate(HOR):
        idx = np.searchsorted(g_ns, ns0 + h * DAY)
        ok = (idx < N) & ok0
        mv = np.asarray(sgn) * (g_mid[np.minimum(idx, N - 1)] - np.asarray(mid0))
        out[ok, j] = mv[ok] / np.asarray(atr0)[ok]
    return out


def leader_idx(side: np.ndarray, ns: np.ndarray) -> np.ndarray:
    """Per side, clusters of reaches within 20 days of the cluster's first; the first leads. Returns sorted indices into the episode arrays."""
    keep = []
    for s in (0, 1):
        start = None
        for i in np.nonzero(side == s)[0][np.argsort(ns[side == s])]:
            if start is None or ns[i] - start >= 20 * DAY:
                keep.append(int(i))
                start = ns[i]
    return np.array(sorted(keep, key=lambda i: ns[i]), dtype=np.int64)


def deciles(atr: np.ndarray) -> tuple:
    v = atr[atr > 0]
    edges = np.quantile(v, np.linspace(0.1, 0.9, 9))
    dec = np.where(atr > 0, np.searchsorted(edges, atr, side="right"), -1)
    return dec, edges


def episode_excess(G: dict, E: dict, K: int, seed: int, nplac: int = NPLAC) -> dict:
    """One leg-era, one K. E needs k{K}_side/_ns/_h/_close_h/_mid/_atr. Returns the leaders' move, placebo mean and excess per horizon."""
    side, ns, h0, h1 = E["k%d_side" % K], E["k%d_ns" % K], E["k%d_h" % K], E["k%d_close_h" % K]
    Hn = G["g_ns"].size
    dec, _ = deciles(G["g_atr"])
    bad = np.zeros(Hn, dtype=bool)
    for a, b in zip(h0, h1):
        bad[a:b + 1] = True
    lead = leader_idx(side, ns)
    # candidate pools by (hour of week, ATR decile), not in a K+ basket on either side
    cell = G["g_how"] * 10 + np.maximum(dec, 0)
    okh = (~bad) & (dec >= 0)
    order = np.argsort(cell[okh], kind="stable")
    hours = np.nonzero(okh)[0][order]
    cs = cell[hours]
    rng = np.random.default_rng(seed)
    mv = fwd_end(G, ns[lead], E["k%d_mid" % K][lead], E["k%d_atr" % K][lead], [SG[int(s)] for s in side[lead]]) if lead.size else np.zeros((0, 3))
    pm = np.full((lead.size, len(HOR)), np.nan)
    miss = widened = 0
    tiers = [0, 0, 0, 0]        # T-671: exact decile / +-1 / +-2 within the hour of week / hour of the day (the 'widened' tier)
    for n, i in enumerate(lead):
        hh = h0[i]
        d = dec[hh]
        if d < 0:
            miss += 1
            continue
        pool = np.zeros(0, dtype=np.int64)
        for w in (0, 1, 2):     # same decile first, then the neighbours
            parts = []
            for dd in range(max(d - w, 0), min(d + w, 9) + 1):
                lo, hi = np.searchsorted(cs, G["g_how"][hh] * 10 + dd), np.searchsorted(cs, G["g_how"][hh] * 10 + dd, side="right")
                parts.append(hours[lo:hi])
            pool = np.concatenate(parts)
            if pool.size >= 8:
                tiers[w] += 1
                break
        if pool.size < 8:       # tier 2: the same hour of the day on any weekday, decile +-1 (counted as widened)
            hod = G["g_how"] % 24
            m2 = okh & (hod == hod[hh]) & (np.abs(dec - d) <= 1)
            pool = np.nonzero(m2)[0]
            if pool.size:
                widened += 1
                tiers[3] += 1
        if pool.size == 0:
            miss += 1
            continue
        pick = rng.choice(pool, nplac, replace=True)
        pv = fwd_end(G, G["g_ns"][pick], G["g_mid"][pick], G["g_atr"][pick], np.full(nplac, SG[int(side[i])]))
        pm[n] = np.nanmean(pv, axis=0) if np.isfinite(pv).any(axis=0).all() else [np.nanmean(pv[:, j]) if np.isfinite(pv[:, j]).any() else np.nan for j in range(len(HOR))]
    return {"baskets": int(side.size), "leaders": int(lead.size), "miss": miss, "widened": widened, "tiers": tiers, "mv": mv, "pm": pm, "excess": mv - pm,
            "sides": side[lead], "ns": ns[lead]}


def boot(x: np.ndarray, seed: int, nb: int = NBOOT) -> tuple:
    """Mean and 90 percent bootstrap interval of x (NaN dropped)."""
    x = x[np.isfinite(x)]
    if x.size < MINLEAD:
        return (float(x.mean()) if x.size else float("nan")), float("nan"), float("nan"), int(x.size)
    rng = np.random.default_rng(seed)
    bm = x[rng.integers(0, x.size, (nb, x.size))].mean(axis=1)
    return float(x.mean()), float(np.quantile(bm, 0.05)), float(np.quantile(bm, 0.95)), int(x.size)


def leg_table(G: dict, E: dict, K: int, seed: int) -> dict:
    r = episode_excess(G, E, K, seed)
    res = {"baskets": r["baskets"], "leaders": r["leaders"], "miss": r["miss"], "widened": r["widened"], "h": {}, "_ex": r["excess"]}
    for j, h in enumerate(HOR):
        m, lo, hi, n = boot(r["excess"][:, j], seed + 17 * (j + 1))
        okp = np.isfinite(r["excess"][:, j])      # the paired set: move and placebo over the SAME leaders as the excess
        pl = float(r["pm"][okp, j].mean()) if okp.any() else float("nan")
        mv = float(r["mv"][okp, j].mean()) if okp.any() else float("nan")
        res["h"][h] = {"n": n, "move": mv, "plac": pl, "ex": m, "lo": lo, "hi": hi,
                       "tag": ("n<%d" % MINLEAD) if n < MINLEAD else ("UP" if lo > 0 else ("DOWN" if hi < 0 else "0"))}
    return res


# ----------------------------------------------------------------------------- controls
def plant(G: dict, E: dict, K: int, size: float, ramp_days: float = 5.0) -> dict:
    """(G2, E2): a copy of G whose mid continues after every K-episode by size x ATR in the adverse direction (ramp over ramp_days, then held)."""
    G2 = dict(G)
    mid = G["g_mid"].copy()
    ns, side, a0 = E["k%d_ns" % K], E["k%d_side" % K], E["k%d_atr" % K]
    g_ns = G["g_ns"]
    for t, s, a in zip(ns, side, a0):
        i = np.searchsorted(g_ns, t)
        if not a > 0:
            continue
        frac = np.clip((g_ns[i:] - t) / (ramp_days * DAY), 0.0, 1.0)
        mid[i:] += SG[int(s)] * size * a * frac
    G2["g_mid"] = mid
    # earlier ramps persist, so the episodes' own start prices move with them
    idx = np.minimum(np.searchsorted(g_ns, ns), g_ns.size - 1)
    E2 = dict(E)
    E2["k%d_mid" % K] = E["k%d_mid" % K] + (mid[idx] - G["g_mid"][idx])
    return G2, E2


def shuffle(G: dict, E: dict, K: int, seed: int) -> dict:
    """E2: the same episodes (side, ATR) moved to random hours outside every K+ basket; mid0 is the grid mid at that hour."""
    rng = np.random.default_rng(seed)
    Hn = G["g_ns"].size
    bad = np.zeros(Hn, dtype=bool)
    for a, b in zip(E["k%d_h" % K], E["k%d_close_h" % K]):
        bad[a:b + 1] = True
    pool = np.nonzero((~bad) & (G["g_atr"] > 0))[0]
    n = E["k%d_side" % K].size
    pick = rng.choice(pool, n, replace=True)
    E2 = dict(E)
    E2["k%d_ns" % K] = G["g_ns"][pick]
    E2["k%d_h" % K] = pick
    E2["k%d_close_h" % K] = pick
    E2["k%d_mid" % K] = G["g_mid"][pick]
    E2["k%d_atr" % K] = G["g_atr"][pick]
    return E2


def seed_of(sym: str, era: str, K: int) -> int:
    import zlib
    return 669000 + K + zlib.crc32(("%s%s" % (sym, era)).encode()) % 100000


def judge_word(rows: dict, K: int, h: int, only_clear: bool = False) -> dict:
    """leg_or_law over the legs; only_clear=True feeds 0 for a leg whose 90 percent interval includes zero (a noise mean is not an effect)."""
    import leg_or_law as L
    eff = {sym: (rows[sym]["h"][h]["ex"] if (not only_clear or rows[sym]["h"][h]["tag"] in ("UP", "DOWN")) else 0.0)
           for sym in rows if rows[sym]["h"][h]["n"] >= MINLEAD}
    if len(eff) < 3:
        return {"verdict": "(fewer than 3 legs with %d+ leaders)" % MINLEAD, "n_legs": len(eff), "pos": 0, "p_sign": float("nan"), "top_leg": "", "top_effect": 0.0}
    return L.judge(eff, material=MATERIAL, name="K%d %dd" % (K, h))


def pooled(rows: dict, h: int, seed: int) -> tuple:
    """REFERENCE: all legs' leader excess in one bootstrap (leaders resampled within their leg)."""
    parts = [r["_ex"][:, HOR.index(h)] for r in rows.values()]
    parts = [p[np.isfinite(p)] for p in parts]
    parts = [p for p in parts if p.size >= 1]
    if not parts:
        return (float("nan"),) * 3 + (0,)
    rng = np.random.default_rng(seed)
    allv = np.concatenate(parts)
    bm = np.mean([np.concatenate([p[rng.integers(0, p.size, p.size)] for p in parts]) for _ in range(NBOOT)], axis=1)
    return float(allv.mean()), float(np.quantile(bm, 0.05)), float(np.quantile(bm, 0.95)), int(allv.size)


# ----------------------------------------------------------------------------- report
def _f(v, nd=2):
    return "   n/a" if v != v else ("%+.*f" % (nd, v))


def analyse(syms=LIVE, eras=ERAS) -> dict:
    out = {}
    for era in eras:
        for K in KS:
            rows = {}
            for sym in syms:
                p = os.path.join(CACHE, "ep_%s_%s.npz" % (sym, era))
                if not os.path.exists(p):
                    continue
                E = load_ep(sym, era)
                G = {k: E[k] for k in ("g_ns", "g_mid", "g_atr", "g_how")}
                sd = seed_of(sym, era, K)
                rows[sym] = leg_table(G, E, K, sd)
                rows[sym]["_pl"] = {}
                for size in (0.50, 1.00):
                    G2, E2 = plant(G, E, K, size)
                    rows[sym]["_pl"][size] = leg_table(G2, E2, K, sd)["h"]
                rows[sym]["_sh"] = leg_table(G, shuffle(G, E, K, sd + 5), K, sd)["h"]
            out[(era, K)] = rows
    return out


def tiers_report(syms=LIVE, eras=ERAS) -> str:
    """T-671 (DEBT of the T-669 reader): for every leg-era and K, how many leaders got their placebo pool at which tier - exact decile,
    +-1, +-2 within the same hour of week, the hour of the day on any weekday ('widened'), or none ('miss'). Zero engine: the cached
    episodes only, the same seeds as the report, so the counts belong to the published T-669 numbers."""
    L = ["%-5s %2s %-7s | %7s | %5s %5s %5s %5s %5s" % ("era", "K", "leg", "leaders", "exact", "+-1", "+-2", "hod", "miss")]
    for era in eras:
        for K in KS:
            for sym in syms:
                p = os.path.join(CACHE, "ep_%s_%s.npz" % (sym, era))
                if not os.path.exists(p):
                    continue
                E = load_ep(sym, era)
                G = {k: E[k] for k in ("g_ns", "g_mid", "g_atr", "g_how")}
                r = episode_excess(G, E, K, seed_of(sym, era, K))
                ti = r["tiers"]
                L.append("%-5s %2d %-7s | %7d | %5d %5d %5d %5d %5d" % (era, K, sym, r["leaders"], ti[0], ti[1], ti[2], ti[3], r["miss"]))
    return "\n".join(L)


def render(A: dict, stamp: str) -> str:
    L = []
    P = L.append
    P("ПРОИСХОЖДЕНИЕ: scripts/t669_premise.py (T-669 builder), %s (by date); episodes from the T-667 control kernel (mode 0, K=8 run holds r8 and r12) re-run per cell, pinned to the cached logs/t667 cells (episode and leader counts equal), cached in logs/t669/ep_*.npz; no engine file read." % stamp)
    P("")
    P("T-669 THE PREMISE AFTER DEPTH: does a deep basket announce a price that keeps going?")
    P("Episode = a basket of the control first holding K filled knees (K=8 and K=12 APART: K=12 is a subset of K=8). Move = mid over 1 / 5 / 20 days in the sick side's ADVERSE direction, units of the leg's daily ATR(14d).")
    P("Unit = leader (episodes of one side within 20 days of a cluster's first are one). Placebo = %d seeded draws per leader: same leg, same hour of the week, same ATR decile, no K+ basket on either side." % NPLAC)
    P("excess = move - placebo mean per leader; interval = 90 percent bootstrap of the leaders' mean (%d resamples). Word = scripts/leg_or_law.py over the legs (material %.2f ATR); an interval is claimed only with >= %d leaders." % (NBOOT, MATERIAL, MINLEAD))
    P("Tag: UP = interval above 0 (continuation), DOWN = below 0 (bounce), 0 = includes zero. Early and mid lead; ours is in-sample.")
    P("")
    P("SUMMARY (early + mid, the lead eras; leg-era tests = 7 legs x 3 horizons x 2 eras per K, tests with >= %d leaders)" % MINLEAD)
    for K in KS:
        tg = [r["h"][h]["tag"] for era in ("early", "mid") for r in A.get((era, K), {}).values() for h in HOR if r["h"][h]["n"] >= MINLEAD]
        pz = [pooled(A[(era, K)], h, 669) for era in ("early", "mid") if (era, K) in A for h in HOR]
        P("  K=%d: %d tests, UP %d, DOWN %d, interval includes zero %d (chance alone: about %.1f UP and %.1f DOWN); pooled REFERENCE intervals that exclude zero: %d of %d" % (
            K, len(tg), tg.count("UP"), tg.count("DOWN"), tg.count("0"), 0.05 * len(tg), 0.05 * len(tg),
            sum(1 for m, lo, hi, n in pz if lo == lo and (lo > 0 or hi < 0)), len(pz)))
    for era in ERAS:
        for K in KS:
            rows = A.get((era, K))
            if not rows:
                continue
            P("")
            P("=" * 118)
            P("ERA %s  K=%d   (leaders / baskets; per horizon: mean move, placebo, excess, 90%% interval, tag)" % (era, K))
            P("(lead = leaders; miss = leaders left out for want of ANY matched placebo hour; wide = leaders whose placebo pool was widened to the same hour of the day, decile +-1. move and placebo are means over the paired leaders.)")
            P("%-7s %5s %5s | %s" % ("leg", "lead", "bask", " | ".join("%2dd %s" % (h, "move  plac   excess   [90% interval]   tag") for h in HOR)))
            for sym in LIVE:
                if sym not in rows:
                    continue
                r = rows[sym]
                cells = []
                for h in HOR:
                    c = r["h"][h]
                    cells.append("%s %s %s [%s,%s] %-4s" % (_f(c["move"]), _f(c["plac"]), _f(c["ex"]), _f(c["lo"]), _f(c["hi"]), c["tag"]))
                P("%-7s %5d %5d | %s | miss %d wide %d" % (sym, r["leaders"], r["baskets"], " | ".join(cells), r["miss"], r["widened"]))
            pc = []
            for h in HOR:
                m, lo, hi, n = pooled(rows, h, 669)
                pc.append("%dd pooled REFERENCE %s [%s,%s] n=%d" % (h, _f(m), _f(lo), _f(hi), n))
            P("   " + " ; ".join(pc))
            for h in HOR:
                w = judge_word(rows, K, h)
                P("   WORD %2dd: %s  (legs %s, positive %s, sign p %s, top leg %s %s)" % (
                    h, w["verdict"], w.get("n_legs"), w.get("pos"), _f(w.get("p_sign"), 3), w.get("top_leg"), _f(w.get("top_effect"))))
                tg = [rows[x]["h"][h]["tag"] for x in rows if rows[x]["h"][h]["n"] >= MINLEAD]
                w2 = judge_word(rows, K, h, only_clear=True)
                P("   TAGS  %2dd: UP %d, DOWN %d of %d tests (chance alone: about 5 percent each side); word on legs with a clear interval only: %s" % (
                    h, tg.count("UP"), tg.count("DOWN"), len(tg), w2["verdict"]))
    P("")
    P("=" * 118)
    P("CONTROLS (same chain re-run on a modified mid / moved episodes). Planted = a ramp of SIZE ATR in the adverse direction over 5 days after every episode, then held; the test must find it where it has power.")
    P("Detected = interval above 0 at 5d, among leg-eras with >= %d leaders. Shuffled = episodes moved to random non-basket hours; tag UP or DOWN there is a false alarm (90 percent interval: ~10 percent expected by chance)." % MINLEAD)
    P("%-5s %-4s %7s | %-24s | %-24s | %-24s" % ("era", "K", "tests", "planted 0.50 ATR (5d)", "planted 1.00 ATR (5d)", "shuffled null (5d)"))
    for era in ERAS:
        for K in KS:
            rows = A.get((era, K))
            if not rows:
                continue
            ok = [r for r in rows.values() if r["h"][5]["n"] >= MINLEAD]
            if not ok:
                continue
            d25 = sum(1 for r in ok if r["_pl"][0.50][5]["tag"] == "UP")
            d50 = sum(1 for r in ok if r["_pl"][1.00][5]["tag"] == "UP")
            fa = sum(1 for r in ok if r["_sh"][5]["tag"] in ("UP", "DOWN"))
            hw = np.mean([(r["h"][5]["hi"] - r["h"][5]["lo"]) / 2.0 for r in ok])
            P("%-5s K=%-2d %7d | detected %2d of %2d          | detected %2d of %2d          | false alarms %2d of %2d | mean half-width %.2f ATR" % (
                era, K, len(ok), d25, len(ok), d50, len(ok), fa, len(ok), hw))
    P("")
    P("CAVEATS")
    P("1. ГРАНИЦА КОРПУСА: seven legs share dates and currencies (three CAD legs, JPY) and the two sides of a leg share events; the leader clustering makes the 20-day windows of one side independent, not the sides, not the legs. Fewer independent paths than rows.")
    P("2. ГРАНИЦА КОРПУСА: K=12 leaders are 4 to 7 per leg on a calm era; the interval is wide there and a wide interval that includes zero is not evidence of zero. The half-width in the controls table is the effect size this corpus can see.")
    P("3. DEBT T-653: the episodes come from the T-653 replica (pinned to the cached T-667 cell by equal basket and leader counts, and T-667 pinned it to the engine documents within 0.1 percent); any remaining replica gap is owned by T-653.")
    P("4. ГРАНИЦА КОРПУСА: the placebo hour sits outside every K+ basket but is drawn from the same tape, so a tape-wide drift in the adverse direction cancels; a premise 'the move continues only inside the basket's own regime' cannot be separated from it by this tape.")
    P("5. Episodes start at the exact reach tick, placebo hours at the hour start (grid); the difference is noise in either direction, not a bias (the shuffled null above is the check).")
    P("6. ГРАНИЦА КОРПУСА: on the long-hang legs (EURCAD, GBPCAD mid) a K+ basket covers a large part of the tape, so the matched pool (same hour of week, same ATR decile, outside every K+ basket) is thin or empty for the episodes born in the most volatile stretches; the 'miss' (leader dropped) and 'wide' (pool widened to the same hour of the day, decile +-1) columns count them. Dropped leaders are not random: they are the most volatile ones.")
    return "\n".join(L)


# ----------------------------------------------------------------------------- self-test
def _synth(seed: int, n_days: int = 8000, n_ep: int = 150):
    """A random-walk hourly grid with episodes at random hours (sides alternate); returns G, E for K=8."""
    rng = np.random.default_rng(seed)
    Hn = n_days * 24
    g_ns = (np.arange(Hn, dtype=np.int64) * 3600) * 10 ** 9
    vol = 0.0004 * (1.0 + 0.8 * np.sin(np.arange(Hn) / 5000.0))
    mid = 1.0 + np.cumsum(rng.standard_normal(Hn) * vol)
    day = np.arange(Hn) // 24
    dr = np.array([np.ptp(mid[d * 24:(d + 1) * 24]) for d in range(n_days)])
    atr_d = np.full(n_days, np.nan)
    for d in range(14, n_days):
        atr_d[d] = dr[d - 14:d].mean()
    G = {"g_ns": g_ns, "g_mid": mid, "g_atr": atr_d[day], "g_how": (np.arange(Hn) % 168)}
    cand = np.nonzero(np.isfinite(G["g_atr"]) & (np.arange(Hn) < Hn - 21 * 24))[0]
    pick = np.sort(rng.choice(cand[cand > 400], n_ep, replace=False))
    E = {"k8_side": np.arange(n_ep) % 2, "k8_ns": g_ns[pick], "k8_h": pick, "k8_close_h": np.minimum(pick + 30, Hn - 1),
         "k8_mid": mid[pick], "k8_atr": G["g_atr"][pick]}
    return G, E


def self_test() -> int:
    bad = []
    # 1. a null world: the interval of the excess must cover zero most of the time (shuffle is the identity here: episodes are random already)
    cover = 0
    runs = 12
    for s in range(runs):
        G, E = _synth(100 + s)
        t = leg_table(G, E, 8, 900 + s)["h"][5]
        cover += int(t["lo"] <= 0 <= t["hi"])
    if cover < runs - 3:
        bad.append("null world: the 90 percent interval covered zero only %d of %d" % (cover, runs))
    # 2. a planted continuation of known size must be found, with the right size
    found, sizes = 0, []
    for s in range(runs):
        G, E = _synth(100 + s)
        Gp, Ep = plant(G, E, 8, 1.5)
        t = leg_table(Gp, Ep, 8, 900 + s)["h"][5]
        found += int(t["tag"] == "UP")
        sizes.append(t["ex"])
    if found < runs - 2:
        bad.append("planted 1.5 ATR found only %d of %d" % (found, runs))
    if not (1.1 < float(np.mean(sizes)) < 1.9):
        bad.append("planted 1.5 ATR recovered as %.2f on average" % np.mean(sizes))
    # 3. a planted BOUNCE must read DOWN
    G, E = _synth(7)
    Gp, Ep = plant(G, E, 8, -1.5)
    t = leg_table(Gp, Ep, 8, 5)["h"][5]
    if t["tag"] != "DOWN":
        bad.append("planted bounce read %s" % t["tag"])
    # 4. shuffled episodes of a planted world are a null again
    fa = 0
    for s in range(runs):
        G, E = _synth(100 + s)
        Gp, Ep = plant(G, E, 8, 1.5)
        fa += int(leg_table(Gp, shuffle(Gp, Ep, 8, s), 8, 900 + s)["h"][5]["tag"] in ("UP", "DOWN"))
    if fa > 4:
        bad.append("shuffled negative raised %d false alarms of %d" % (fa, runs))
    # 5. volatility matching: episodes placed in the high-ATR decile in a volatility-clustered null world must not read as an effect
    G, E = _synth(11)
    hi = np.nonzero(G["g_atr"] > np.nanquantile(G["g_atr"], 0.9))[0]
    hi = hi[(hi > 400) & (hi < G["g_ns"].size - 21 * 24)]
    pick = np.sort(np.random.default_rng(3).choice(hi, 60, replace=False))
    E2 = dict(E, k8_side=np.arange(60) % 2, k8_ns=G["g_ns"][pick], k8_h=pick, k8_close_h=pick + 1, k8_mid=G["g_mid"][pick], k8_atr=G["g_atr"][pick])
    t = leg_table(G, E2, 8, 4)["h"][5]
    if t["tag"] != "0":
        bad.append("high-volatility episodes in a null world read %s (placebo not volatility matched)" % t["tag"])
    # 6. leaders: two episodes of a side 5 days apart are one, 25 days apart are two
    side = np.array([0, 0, 0, 1])
    ns = np.array([0, 5 * DAY, 25 * DAY, 1 * DAY])
    li = leader_idx(side, ns)
    if sorted(li.tolist()) != [0, 2, 3]:
        bad.append("leader clustering gave %s" % li.tolist())
    # 7. small n is not claimed
    if boot(np.array([1.0, 2.0]), 1)[1] == boot(np.array([1.0, 2.0]), 1)[1]:
        bad.append("an interval was claimed on 2 leaders")
    print("t669 self-test: %s" % ("FAILED: " + "; ".join(bad) if bad else "ok (null covers %d of %d, planted found %d of %d, mean recovered %.2f, shuffled false alarms %d)" % (cover, runs, found, runs, np.mean(sizes), fa)))
    return 1 if bad else 0


def _stamp() -> str:
    import t640_replica as R
    return R._stamp()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--extract", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--tiers", action="store_true", help="T-671: placebo pool tier counts per leg-era and K (zero engine)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.tiers:
        txt = "ПРОИСХОЖДЕНИЕ: scripts/t669_premise.py --tiers, %s (by date); cached episodes logs/t669/ep_*.npz, the report's own seeds; zero engine.\n" % _stamp() + tiers_report(LIVE, tuple(a.eras.split(",")) if a.eras else ERAS)
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt + "\n")
        return 0
    syms = tuple(a.symbols.split(",")) if a.symbols else LIVE
    eras = tuple(a.eras.split(",")) if a.eras else ERAS
    if a.extract:
        views = None
        if "ours" in eras:
            import t629_side_burden as B
            views = B.load(tuple(syms), log=lambda *x: None)
        for era in eras:
            for sym in syms:
                if a.skip_done and os.path.exists(os.path.join(CACHE, "ep_%s_%s.npz" % (sym, era))):
                    print("[t669] %s %s cached - skipped" % (sym, era), flush=True)
                    continue
                extract(sym, era, views, log=lambda *x: print(*x, flush=True))
        return 0
    if a.report:
        txt = render(analyse(syms, eras), _stamp())
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt + "\n")
            print("[t669] wrote %s" % a.write)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
