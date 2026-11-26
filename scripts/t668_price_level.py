# -*- coding: utf-8 -*-
"""T-668: THE PRICE-LEVEL FILTER - expensive: no buy, cheap: no sell (or the reverse), the norm drifting with the price.

WHY (docs/tasks.yaml T-668, the operator's word 05.11.2026 about 12:40). Never run as a filter of the grid: T-587.1 is mean reversion as a
standalone strategy, T-658.1 one slice of the distance from the 200-day average. A lab question; nothing goes live.

THE SIGNAL (fixed before any number; bars already CLOSED, no look-ahead: a daily bar is used only from the next UTC day on, so at a basket's
birth the last closed day is the one BEFORE the birth day, never the landing day's own close).
  gap   = log(price) - EWMA(log price, half-life HL days, decay exp(-ln2 x dt / HL) per elapsed calendar day);
  z     = gap / rolling std of the gap over the last 2 x HL days; no signal before one HL of history (and the std needs 20 observations).
  composite: strength of each of 8 currencies (USD EUR GBP JPY CHF CAD AUD NZD) = the mean over its crosses (7) of the signed log price (+ as
          base, - as quote; a pair missing on a day is left out, at least 5 needed); z of each strength as above; the leg's composite
          z = (z(base) - z(quote)) / its own rolling std (same window rule). The norm adapts with HL: a price that stays at 1.2 drags the EWMA to it.
  side-signed z at a birth = z for a buy, -z for a sell: positive = entering an EXPENSIVE side.

STAGE 1 (zero engine): the control cells' baskets (extract(): T-660's mode-0 kernel run once per cell, checked against the cached T-660 basket
  count; open-at-the-end baskets are not in the table), side-signed z at birth for HL in (60, 250, 750), pair and composite, quintiles per
  leg-era (count, profit per basket, mean knees, 8+ knees share, claims = the sum of losing closed baskets, days held); scripts/rank_signal.py
  on the quintile metric between early and mid, BOTH directions, per leg and per HL; a PLANTED control (a synthetic outcome that depends on z:
  must be found) and a SHUFFLED one (z permuted across baskets: must not).
STAGE 2 (replica arms, FIXED, no search): the T-660 kernel carried (derived from its source text at run time, one inserted check; t660/t653 are
  not edited): per side hourly block rows, a blocked side opens no NEW basket in that hour (the gate state, timers and everything else run as
  before; the block is checked after every gate). Mode 0 with empty blocks is pinned on every cell (t653 bit for bit, the engine document within
  0.1 percent). Arms: HL 250, Z in (1, 2), filter A (z > +Z blocks buy, z < -Z blocks sell), filter B (the reverse), pair and composite = 8;
  placebos P1, P2 = the run-length structure of arm A pair Z=1 / Z=2 with the order of stretches and of gaps independently shuffled (seeded):
  the same blocked share per side, the same stretches, wrong places.

    python -X utf8 scripts/t668_price_level.py --extract [--symbols A,B --eras early,mid]   # stage 1 baskets -> logs/t668/bk_*.npz
    python -X utf8 scripts/t668_price_level.py --stage1 --write docs/reports/T668_stage1.txt
    python -X utf8 scripts/t668_price_level.py --mini                                     # judged mini-run: NZDCHF early, arm A pair Z=1
    python -X utf8 scripts/t668_price_level.py --run [--symbols .. --eras .. --skip-done]  # cells -> logs/t668/cell_*.json
    python -X utf8 scripts/t668_price_level.py --report --write docs/reports/T668_price_level.txt
    python -X utf8 scripts/t668_price_level.py --self-test

leg:ok - every lever verdict here is per leg-era first and the per-leg word comes from scripts/leg_or_law.py; the portfolio is reference.
rank:ok - the quintile ranking is measured BY scripts/rank_signal.py (both directions), nothing is selected by it; the arms are fixed.
table:ok - run-result tables go through scripts/verdict_table.py.
"""
from __future__ import annotations

import argparse
import gzip
import inspect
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

import t653_toy_fidelity as T        # noqa: E402
import t640_replica as R             # noqa: E402
import t660_healthy_side as H        # noqa: E402

LIVE = T.LIVE
ERAS = T.ERAS
SIDES = T.SIDES
KT = H.KT
CACHE = os.path.join(ROOT, "logs", "t668")
HLS = (60, 250, 750)
HL2 = 250
ZS = (1, 2)
ORDER = ("EUR", "GBP", "AUD", "NZD", "USD", "CAD", "CHF", "JPY")
CCY = ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD")
PAIRS = tuple(ORDER[i] + ORDER[j] for i in range(8) for j in range(i + 1, 8))
SIGS = ("pair", "comp")
ARMS2 = ("A_p1", "A_p2", "B_p1", "B_p2", "A_c1", "A_c2", "B_c1", "B_c2")
PLAC = {"P1": "A_p1", "P2": "A_p2"}
ALL_ARMS = ARMS2 + tuple(PLAC)
DAY = 86400
MIN_OBS = 20
MATERIAL = R.MATERIAL
TIE = R.TIE
SEED = 668
SAMPLE_Q = 5
PRED = [("V1", 0.70, "side-signed z at a basket's birth has no usable relation to its outcome: rank_signal forbids it on at least 5 of 7 legs"),
        ("V2", 0.60, "filter A does not beat a random block of the same share of time on at least 10 of 14 leg-eras (early, mid)"),
        ("V3", 0.55, "neither A nor B wins the 7-leg account on both early and mid"),
        ("V4", 0.65, "the composite is not better than the pair's own z (ties or loses on at least 9 of 14)"),
        ("V5", 0.60, "the order of the half-lives does not transfer between early and mid")]


# ----------------------------------------------------------------------------- the signal
def ewma_z(days: np.ndarray, x: np.ndarray, hl: float) -> np.ndarray:
    """z of a series on its own day axis (NaN until the signal exists). Pure past: element i uses only elements <= i."""
    days = np.asarray(days, dtype=np.float64)
    x = np.asarray(x, dtype=np.float64)
    n = x.size
    z = np.full(n, np.nan)
    ok = np.flatnonzero(np.isfinite(x))
    if ok.size < 2:
        return z
    i0 = int(ok[0])
    ew = np.full(n, np.nan)
    ew[i0] = x[i0]
    ln2 = np.log(2.0)
    for i in range(i0 + 1, n):
        if not np.isfinite(x[i]):
            ew[i] = ew[i - 1]
            continue
        w = np.exp(-ln2 * (days[i] - days[i - 1]) / hl)
        ew[i] = w * ew[i - 1] + (1.0 - w) * x[i]
    gap = np.where(np.isfinite(x), x - ew, np.nan)
    return _div_rstd(days, gap, hl, i0)


def _div_rstd(days: np.ndarray, v: np.ndarray, hl: float, i0: int) -> np.ndarray:
    """v / the rolling std of v over the last 2 x hl days (inclusive of the current element), once one hl of history and MIN_OBS points exist."""
    n = v.size
    out = np.full(n, np.nan)
    f = np.isfinite(v)
    c1 = np.concatenate(([0.0], np.cumsum(np.where(f, v, 0.0))))
    c2 = np.concatenate(([0.0], np.cumsum(np.where(f, v * v, 0.0))))
    cn = np.concatenate(([0], np.cumsum(f.astype(np.int64))))
    lo = np.searchsorted(days, days - 2.0 * hl, side="left")
    idx = np.arange(n)
    cnt = cn[idx + 1] - cn[lo]
    s1 = c1[idx + 1] - c1[lo]
    s2 = c2[idx + 1] - c2[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s1 / cnt
        var = s2 / cnt - mean * mean
        sd = np.sqrt(np.maximum(var, 0.0))
        ok = f & (cnt >= MIN_OBS) & (days - days[i0] >= hl) & (sd > 0)
        out[ok] = v[ok] / sd[ok]
    return out


def load_daily(log=print) -> dict:
    """{pair: (days, closes)} of the 28 crosses (cached in logs/t668/daily.npz); days = UTC day numbers of the close."""
    p = os.path.join(CACHE, "daily.npz")
    if os.path.exists(p):
        z = np.load(p)
        return {k[2:]: (z["d_" + k[2:]], z["c_" + k[2:]]) for k in z.files if k.startswith("d_")}
    import t577_sieve as S
    duka = S.scan_rates(S.DUKA)
    robo = S.scan_rates(S.ROBO)
    out, save = {}, {}
    for pr in PAIRS:
        s = S.fx_series(pr, duka, robo)
        if s is None:
            log("[t668] %s: no series" % pr)
            continue
        out[pr] = (s.day, s.close)
        save["d_" + pr], save["c_" + pr] = s.day, s.close
    os.makedirs(CACHE, exist_ok=True)
    np.savez_compressed(p, **save)
    return out


class Signals:
    """z of every needed leg and currency strength on one common daily grid, for the given half-lives."""

    def __init__(self, daily: dict, hls=HLS, legs=LIVE):
        self.grid = np.unique(np.concatenate([d for d, _c in daily.values()]))
        g = self.grid
        lp = {}
        for pr, (d, c) in daily.items():
            col = np.full(g.size, np.nan)
            j = np.searchsorted(g, d)
            col[j] = np.log(c)
            # carry the last value forward over days the pair has no bar (weekends, holidays), never before its first bar
            idx = np.where(np.isfinite(col), np.arange(g.size), 0)
            np.maximum.accumulate(idx, out=idx)
            fill = col[idx]
            fill[: int(j[0])] = np.nan
            lp[pr] = fill
        self.lp = lp
        # strength of a currency = the mean over its 7 crosses of the signed log price = 8/7 x (u_c - mean u), u_c = log value of the currency in USD,
        # EXACT when the 28 crosses are triangular-consistent. Only 10 of the 28 crosses have history before 2022-06 (the other 18 exist only in the
        # Robo cache), so u is built from the 7 deep series: EURUSD, NZDUSD, USDCAD, USDJPY, AUDCAD, GBPCAD, NZDCHF.
        need = ("EURUSD", "NZDUSD", "USDCAD", "USDJPY", "AUDCAD", "GBPCAD", "NZDCHF")
        if all(k in lp for k in need):
            u = {"USD": np.zeros(g.size), "EUR": lp["EURUSD"], "NZD": lp["NZDUSD"], "CAD": -lp["USDCAD"], "JPY": -lp["USDJPY"]}
            u["AUD"] = lp["AUDCAD"] + u["CAD"]
            u["GBP"] = lp["GBPCAD"] + u["CAD"]
            u["CHF"] = u["NZD"] - lp["NZDCHF"]
            mean_u = sum(u[c] for c in CCY) / 8.0
            self.strength = {c: (8.0 / 7.0) * (u[c] - mean_u) for c in CCY}
        else:
            self.strength = {c: np.full(g.size, np.nan) for c in CCY}
        self.z = {}                 # (kind, name, hl) -> z on the grid
        for hl in hls:
            for c in CCY:
                self.z[("ccy", c, hl)] = ewma_z(g, self.strength[c], hl)
            for sym in legs:
                if sym in lp:
                    self.z[("pair", sym, hl)] = ewma_z(g, lp[sym], hl)
                    raw = self.z[("ccy", sym[:3], hl)] - self.z[("ccy", sym[3:], hl)]
                    i0 = int(np.flatnonzero(np.isfinite(raw))[0]) if np.isfinite(raw).any() else 0
                    self.z[("comp", sym, hl)] = _div_rstd(g.astype(np.float64), raw, hl, i0)

    def at(self, sig: str, sym: str, hl: int, t_s: np.ndarray) -> np.ndarray:
        """z at epoch seconds t_s from the last CLOSED daily bar: the bar of a day strictly before t_s's UTC day."""
        zz = self.z[(sig, sym, hl)]
        j = np.searchsorted(self.grid, np.asarray(t_s, dtype=np.int64) // DAY, side="left") - 1
        out = np.full(j.shape, np.nan)
        ok = j >= 0
        out[ok] = zz[j[ok]]
        return out


# ----------------------------------------------------------------------------- stage 1: the baskets of the control cells
def _setup(sym, era, views, log):
    src, tp, real = H.load_inputs(sym, era, views, log)
    years = (T._s(src["b"]) - T._s(src["a"])) / T.YEAR
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rowsd, geod = {}, {}
    for side in SIDES:
        rowsd[side] = T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True)
        geod[side] = H.side_geo_x(tp, src["cfg"], side, rowsd[side])
    return src, tp, real, years, fl2, rowsd, geod


def extract(sym: str, era: str, views, log=print) -> None:
    src, tp, real, years, fl2, rowsd, geod = _setup(sym, era, views, log)
    runs, _info = H.hs_run(tp, geod, rowsd, fl2, 0, KT)
    with io.open(os.path.join(H.CACHE, "cell_%s_%s.json" % (sym, era)), encoding="utf-8") as f:
        c0 = json.load(f)
    nb = sum(int(r["close"].size) for r in runs.values())
    if nb != c0["arms"]["control"]["stats"]["baskets"]:
        raise RuntimeError("%s %s: %d baskets, T-660 cache says %d" % (sym, era, nb, c0["arms"]["control"]["stats"]["baskets"]))
    z = {}
    for k, s in enumerate(("short", "long")):
        r = runs[s]
        z["side%d" % k] = np.full(r["open"].size, k, dtype=np.int64)
        z["open_s%d" % k] = tp["tn"][r["open"]] // 10 ** 9
        z["close_s%d" % k] = tp["tn"][r["close"]] // 10 ** 9
        z["lv%d" % k] = r["levels"]
        z["pr%d" % k] = r["profit"]
    os.makedirs(CACHE, exist_ok=True)
    np.savez_compressed(os.path.join(CACHE, "bk_%s_%s.npz" % (sym, era)), **z)
    log("[t668] %s %s baskets %d (= T-660 cache), saved" % (sym, era, nb))


def load_bk(sym: str, era: str) -> dict | None:
    p = os.path.join(CACHE, "bk_%s_%s.npz" % (sym, era))
    if not os.path.exists(p):
        return None
    z = np.load(p)
    cat = lambda n: np.concatenate([z[n + "0"], z[n + "1"]])           # noqa: E731
    return {"side": cat("side"), "open_s": cat("open_s"), "close_s": cat("close_s"), "lv": cat("lv"), "pr": cat("pr")}


def quintiles(sz: np.ndarray, bk: dict, y: np.ndarray | None = None) -> dict | None:
    """Per quintile of the side-signed z: count, profit per basket, knees, 8+ share, claims, days. y overrides the profit (the controls)."""
    f = np.isfinite(sz)
    if f.sum() < 100:
        return None
    pr = bk["pr"] if y is None else y
    edges = np.quantile(sz[f], np.linspace(0, 1, SAMPLE_Q + 1)[1:-1])
    q = np.searchsorted(edges, sz, side="right")
    out = {"n_valid": int(f.sum()), "n_all": int(sz.size), "q": []}
    days = (bk["close_s"] - bk["open_s"]) / DAY
    for k in range(SAMPLE_Q):
        m = f & (q == k)
        n = int(m.sum())
        p = pr[m]
        out["q"].append({"n": n, "ppb": float(p.mean()) if n else float("nan"), "knees": float(bk["lv"][m].mean()) if n else float("nan"),
                         "deep": float((bk["lv"][m] >= KT).mean()) if n else float("nan"), "claims": float(p[p < 0].sum()),
                         "days": float(days[m].mean()) if n else float("nan")})
    return out


def sz_of(sig: Signals, sym: str, bk: dict, sg: str, hl: int) -> np.ndarray:
    z = sig.at(sg, sym, hl, bk["open_s"])
    return np.where(bk["side"] == 1, z, -z)


def rank_both(qa: dict | None, qb: dict | None, name: str, metric: str = "ppb") -> dict:
    import rank_signal as RS
    if qa is None or qb is None:
        return {"allowed": False, "why": "no signal on one era"}
    a = [x[metric] for x in qa["q"]]
    b = [x[metric] for x in qb["q"]]
    if not (np.all(np.isfinite(a)) and np.all(np.isfinite(b))):
        return {"allowed": False, "why": "an empty quintile"}
    r1 = RS.signal(a, b, name + " early->mid")
    r2 = RS.signal(b, a, name + " mid->early")
    return {"allowed": bool(r1["allowed"] and r2["allowed"]), "fwd": r1, "bwd": r2}


def controls_y(sz: np.ndarray, pr: np.ndarray, rng, scale: float | None = None) -> tuple:
    """(planted outcome, shuffled z). Planted: an outcome that depends on z by construction (units of the leg's own profit std)."""
    sd = float(scale if scale else np.std(pr)) or 1.0
    f = np.isfinite(sz)
    planted = np.where(f, -0.5 * sd * np.nan_to_num(sz), 0.0) + rng.normal(0.0, sd, size=sz.size)
    sh = sz.copy()
    idx = np.flatnonzero(f)
    sh[idx] = sz[rng.permutation(idx)]
    return planted, sh


def stage1(syms=LIVE, log=print) -> dict:
    sig = Signals(load_daily(log), HLS, syms)
    S1 = {}
    for sym in syms:
        scale = float(np.std(np.concatenate([load_bk(sym, e)["pr"] for e in ERAS if load_bk(sym, e) is not None])))    # one unit for all eras of the leg
        for era in ERAS:
            bk = load_bk(sym, era)
            if bk is None:
                continue
            rng = np.random.default_rng(SEED + 31 * LIVE.index(sym) + ERAS.index(era))
            for sg in SIGS:
                for hl in HLS:
                    sz = sz_of(sig, sym, bk, sg, hl)
                    planted, sh = controls_y(sz, bk["pr"], rng, scale)
                    rho = _spearman(sz, bk["pr"])
                    S1[(sym, era, sg, hl)] = {"real": quintiles(sz, bk), "planted": quintiles(sz, bk, planted), "shuf": quintiles(sh, bk), "rho_basket": rho,
                                              "n": int(bk["pr"].size)}
    return S1


def _spearman(a, b) -> float:
    f = np.isfinite(a)
    if f.sum() < 30:
        return float("nan")
    ra = np.argsort(np.argsort(a[f])).astype(float)
    rb = np.argsort(np.argsort(b[f])).astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


def s1_verdicts(S1: dict, syms=LIVE) -> dict:
    """Per (signal, HL, kind): the legs on which rank_signal allows the ranking in BOTH directions (early<->mid)."""
    out = {}
    for kind in ("real", "planted", "shuf"):
        for sg in SIGS:
            for hl in HLS:
                row = {}
                for sym in syms:
                    a, b = S1.get((sym, "early", sg, hl)), S1.get((sym, "mid", sg, hl))
                    if a is None or b is None:
                        continue
                    row[sym] = rank_both(a[kind], b[kind], "%s %s %d %s" % (sym, sg, hl, kind))
                out[(kind, sg, hl)] = row
    return out


def hl_order(S1: dict, syms=LIVE) -> dict:
    """Per signal and era: the mean over legs of (profit per basket in Q1 minus Q5) per HL - positive = entering the expensive side loses."""
    out = {}
    for sg in SIGS:
        for era in ("early", "mid"):
            out[(sg, era)] = {}
            for hl in HLS:
                v = []
                for sym in syms:
                    x = S1.get((sym, era, sg, hl))
                    if x and x["real"]:
                        v.append(x["real"]["q"][0]["ppb"] - x["real"]["q"][-1]["ppb"])
                out[(sg, era)][hl] = float(np.mean(v)) if v else float("nan")
    return out


def s1_lines(S1: dict, V: dict, stamp: str) -> list:
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t668_price_level.py --stage1 at %s (by date); baskets of the T-660 control cells (scripts/t660_healthy_side.py mode 0, "
      "count checked against logs/t660 cells), daily closes of the 28 crosses (D:/Nevod_tick_cache_duka_hist + D:/Nevod_tick_cache, "
      "scripts/t577_sieve.py); logs/t668/bk_*.npz" % stamp)
    A("T-668 STAGE 1 (zero engine): side-signed z at a basket's birth against its outcome. Positive z = entering an EXPENSIVE side (buy with z > 0, sell with z < 0).")
    A("Quintiles are cut on each leg-era's own baskets (descriptive; the transfer between eras is measured by rank_signal on the five quintile values).")
    A("Open-at-the-end baskets (at most one per side per cell) are not in the table: they have no outcome yet.")
    A("")
    A("1. PER LEG (the unit of evidence). Cells: profit per basket by quintile Q1 (cheapest side) .. Q5 (most expensive side); deep = share with 8+ knees (Q1/Q5);")
    A("   rho = Spearman(side-signed z, profit) over all baskets of the leg-era (reference). Filter A would help if Q5 < Q1.")
    for sym in LIVE:
        A("")
        A("== %s ==" % sym)
        for sg in SIGS:
            for hl in HLS:
                for era in ERAS:
                    x = S1.get((sym, era, sg, hl))
                    if not x or not x["real"]:
                        A("  %-5s HL %3d %-5s: no signal / no baskets" % (sg, hl, era))
                        continue
                    q = x["real"]["q"]
                    A("  %-5s HL %3d %-5s n=%5d/%5d  ppb %s  deep Q1 %.3f Q5 %.3f  rho %+.3f" % (
                        sg, hl, era, x["real"]["n_valid"], x["real"]["n_all"], " ".join("%+7.2f" % c["ppb"] for c in q), q[0]["deep"], q[-1]["deep"],
                        x["rho_basket"]))
                r = V[("real", sg, hl)].get(sym)
                if r:
                    A("      rank_signal (early<->mid, ppb): %s" % (
                        "; ".join("%s rho %s ratio %s" % (d, ("%+.2f" % r[k]["rho"]) if "rho" in r[k] else "-", r[k].get("ratio")) for d, k in
                                  (("fwd", "fwd"), ("bwd", "bwd")) if k in r) if "fwd" in r else r.get("why")) + " -> %s" % ("ALLOWED" if r["allowed"] else "FORBIDDEN"))
    A("")
    A("2. THE OTHER METRICS, Q1 against Q5 (mean knees, claims = sum of losing closed baskets, days held), early and mid, HL 250:")
    for sym in LIVE:
        for sg in SIGS:
            for era in ("early", "mid"):
                x = S1.get((sym, era, sg, HL2))
                if x and x["real"]:
                    q = x["real"]["q"]
                    A("  %-6s %-5s %-5s knees %.2f/%.2f  claims %.0f/%.0f  days %.1f/%.1f  n %d/%d" % (
                        sym, sg, era, q[0]["knees"], q[-1]["knees"], q[0]["claims"], q[-1]["claims"], q[0]["days"], q[-1]["days"], q[0]["n"], q[-1]["n"]))
    A("")
    A("3. rank_signal VERDICTS, legs where the ranking is ALLOWED in both directions (rho > %.1f and drift/spread < %.1f), out of 7:" % (0.4, 1.0))
    for sg in SIGS:
        for hl in HLS:
            def cnt(k):
                r = V[(k, sg, hl)]
                return sum(1 for v in r.values() if v["allowed"]), len(r)
            a, b, c = cnt("real"), cnt("planted"), cnt("shuf")
            A("   %-5s HL %3d: REAL %d of %d allowed (%s) | PLANTED control %d of %d (must be found) | SHUFFLED control %d of %d (must not)" % (
                sg, hl, a[0], a[1], ",".join(s for s, v in V[("real", sg, hl)].items() if v["allowed"]) or "-", b[0], b[1], c[0], c[1]))
    A("")
    A("4. THE ORDER OF THE HALF-LIVES (mean over legs of ppb Q1 - Q5, HL 60 / 250 / 750), early against mid:")
    O = hl_order(S1)
    for sg in SIGS:
        e, m = O[(sg, "early")], O[(sg, "mid")]
        A("   %-5s early %s | mid %s | best HL early %s mid %s" % (sg, " ".join("%+.2f" % e[h] for h in HLS), " ".join("%+.2f" % m[h] for h in HLS),
                                                                   max(HLS, key=lambda h: e[h]), max(HLS, key=lambda h: m[h])))
    return L


def v1_v5_stage1(S1: dict, V: dict) -> tuple:
    forb = {}
    for sg in SIGS:
        for hl in HLS:
            r = V[("real", sg, hl)]
            forb[(sg, hl)] = (sum(1 for v in r.values() if not v["allowed"]), len(r))
    v1 = all(n >= 5 for n, t in forb.values() if t >= 7) and all(t >= 7 for _n, t in forb.values())
    O = hl_order(S1)
    tr = {}
    for sg in SIGS:
        e, m = O[(sg, "early")], O[(sg, "mid")]
        ra = [sorted(HLS, key=lambda h: -e[h]).index(h) for h in HLS]
        rb = [sorted(HLS, key=lambda h: -m[h]).index(h) for h in HLS]
        rho = float(np.corrcoef(ra, rb)[0, 1]) if len(set(ra)) > 1 and len(set(rb)) > 1 else float("nan")
        top_same = max(HLS, key=lambda h: e[h]) == max(HLS, key=lambda h: m[h])
        tr[sg] = {"rho": rho, "top_same": top_same, "transfers": bool(top_same and rho >= 0.5)}
    v5 = not any(t["transfers"] for t in tr.values())
    return v1, forb, v5, tr


# ----------------------------------------------------------------------------- stage 2: the kernel with hourly block rows
_KERN = {}


def derive_source() -> str:
    src = inspect.getsource(H._hs_pair_py).replace("\r\n", "\n")
    a = "STEPX, TAKEX, LOTSX, lot0x, mode, Kt, xc, tt):"
    if src.count(a) != 1:
        raise RuntimeError("T-660 kernel signature changed")
    src = src.replace(a, "STEPX, TAKEX, LOTSX, lot0x, mode, Kt, xc, tt, blk, bc):")
    b = "                    if ok:\n                        px = a if buy else b\n"
    if src.count(b) != 1:
        raise RuntimeError("T-660 kernel open site changed")
    src = src.replace(b, "                    if ok and blk[s, hid[i]]:         # T-668: the side is blocked in this hour (after every gate, the gates' own state is untouched)\n"
                         "                        ok = False\n                        bc[s, 0] += 1\n                        if bc[s, 1] < 0:\n                            bc[s, 1] = i\n" + b)
    return src.replace("def _hs_pair_py(", "def _pl_pair_py(", 1)


def kernel():
    if "k" not in _KERN:
        import numba
        ns = dict(H._hs_pair_py.__globals__)
        exec(compile(derive_source(), "<t668 kernel>", "exec"), ns)
        _KERN["k"] = numba.njit(cache=False, nogil=True)(ns["_pl_pair_py"])
    return _KERN["k"]


def run_blocked(tp, geo, rows, flags, blk: np.ndarray) -> tuple:
    """(runs, info, bc): hs_run's marshalling with the kernel above. bc[s] = (blocked open attempts in ticks, first such tick or -1)."""
    k = kernel()
    bc = np.zeros((2, 2), dtype=np.int64)
    bc[:, 1] = -1
    b = np.ascontiguousarray(blk, dtype=np.bool_)
    old = H._hs_pair_nb
    H._hs_pair_nb = lambda *a: k(*a, b, bc)
    try:
        runs, info = H.hs_run(tp, geo, rows, flags, 0, KT)
    finally:
        H._hs_pair_nb = old
    return runs, info, bc


def blocks_for(z: np.ndarray, kind: str, Z: float) -> np.ndarray:
    """(2, H) block rows, row 0 = SELL (short), row 1 = BUY (long). A: z > +Z blocks buy, z < -Z blocks sell; B the reverse. NaN = no block."""
    hi, lo = z > Z, z < -Z
    b = np.zeros((2, z.size), dtype=np.bool_)
    if kind == "A":
        b[1], b[0] = hi, lo
    else:
        b[0], b[1] = hi, lo
    return b


def placebo_row(b: np.ndarray, rng) -> np.ndarray:
    """Same share, same stretch lengths, wrong places: the order of the stretches and of the gaps shuffled independently."""
    n = b.size
    d = np.diff(np.concatenate(([0], b.astype(np.int8), [0])))
    st, en = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    if st.size == 0:
        return np.zeros(n, dtype=np.bool_)
    bounds = [0]
    for s0, e0 in zip(st, en):
        bounds += [int(s0), int(e0)]
    bounds.append(n)
    gaps = [bounds[2 * k + 1] - bounds[2 * k] for k in range(st.size + 1)]
    runs = [bounds[2 * k + 2] - bounds[2 * k + 1] for k in range(st.size)]
    runs = [runs[i] for i in rng.permutation(len(runs))]
    inner = gaps[1:-1]                      # interior gaps are >= 1; the lead and the trail (maybe 0) stay where they are
    gaps = [gaps[0]] + [inner[i] for i in rng.permutation(len(inner))] + [gaps[-1]]
    out = np.zeros(n, dtype=np.bool_)
    pos = 0
    for k in range(len(runs)):
        pos += gaps[k]
        out[pos:pos + runs[k]] = True
        pos += runs[k]
    return out


def hour_z(sig: Signals, sym: str, kind: str, hl: int, tp: dict) -> np.ndarray:
    return sig.at(kind, sym, hl, np.asarray(tp["hour_s"], dtype=np.int64))


def arm_blocks(sig: Signals, sym: str, era: str, tp: dict, arms=ALL_ARMS) -> dict:
    out = {}
    for arm in arms:
        if arm in PLAC:
            continue
        kind, sg, zz = arm[0], arm[2], int(arm[3])
        out[arm] = blocks_for(hour_z(sig, sym, "pair" if sg == "p" else "comp", HL2, tp), kind, zz)
    for pl, base in PLAC.items():
        if pl in arms:
            seed = SEED * 1000 + LIVE.index(sym) * 10 + ERAS.index(era) + (0 if pl == "P1" else 500)
            rng = np.random.default_rng(seed)
            b = out[base] if base in out else blocks_for(hour_z(sig, sym, "pair", HL2, tp), "A", int(base[3]))
            out[pl] = np.stack([placebo_row(b[0], rng), placebo_row(b[1], rng)])
    return out


def cell(sym: str, era: str, views, sig: Signals, log=print, arms=ALL_ARMS) -> dict:
    t0 = time.time()
    src, tp, real, years, fl2, rowsd, geod = _setup(sym, era, views, log)
    C = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "years": years, "ticks": tp["N"], "arms": {}, "valid": False}
    ref = T.pair_run(tp, geod, rowsd, fl2)
    H_ = int(tp["H"])
    zero = np.zeros((2, H_), dtype=np.bool_)
    ctl, _i, _bc = run_blocked(tp, geod, rowsd, fl2, zero)
    ok, why = R.identical(ref, ctl)
    ex = T.exact_match(tp, ctl, real)
    mo0 = T.money(T.toy_leg(tp, ctl), years)
    toy = {"income": mo0["income"], "floor": mo0["floor"], "baskets": sum(int(r["close"].size) for r in ctl.values())}
    gap = T.gaps(toy, real)
    C["check"] = {"t653_identical": ok, "t653_why": why, "gap": gap, "toy": toy, "doc": {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"]}}
    C["valid"] = bool(ok and gap["income"] <= 0.001 and gap["floor"] <= 0.001 and gap["cycles"] <= 0.001)
    del ref
    legs = {}
    leg = T.toy_leg(tp, ctl)
    legs["control"] = leg
    C["arms"]["control"] = {"money": R.money_of(leg, years), "stats": H.run_stats(ctl)}
    blks = arm_blocks(sig, sym, era, tp, arms)
    for arm in arms:
        ts = time.time()
        b = blks[arm]
        runs, info, bc = run_blocked(tp, geod, rowsd, fl2, b)
        leg = T.toy_leg(tp, runs)
        mo = R.money_of(leg, years)
        st = H.run_stats(runs)
        dv = R.first_divergence(tp, ctl, runs)
        fb = int(bc[:, 1][bc[:, 1] >= 0].min()) if (bc[:, 1] >= 0).any() else None
        dvt = min(x[0] for x in (dv["control"], dv["arm"]) if x) if dv else None
        proof_ok = (dv is None) if fb is None else (dvt is None or dvt >= fb)
        share = [float(b[k].mean()) for k in range(2)]
        C["arms"][arm] = {"money": mo, "stats": st, "share_sell": share[0], "share_buy": share[1], "blocked_ticks": [int(bc[0, 0]), int(bc[1, 0])],
                          "opens_removed": C["arms"]["control"]["stats"]["opens"] - st["opens"], "first_blocked_tick": fb, "first_div_tick": dvt,
                          "first_blocked": R._ts(tp["tn"][fb]) if fb is not None else None, "proof_ok": bool(proof_ok),
                          "word": R.word(C["arms"]["control"]["money"], mo), "half": R.half_moved(C["arms"]["control"]["money"], mo)}
        legs[arm] = leg
        log("[t668] %s %s %-5s income %.0f floor %.0f yearly %s orders %d | blocked share sell %.3f buy %.3f opens removed %d first blocked %s proof %s (%.0f s)" % (
            sym, era, arm, mo["income"], mo["floor"], H._f(mo["yearly"]), st["orders"], share[0], share[1], C["arms"][arm]["opens_removed"],
            C["arms"][arm]["first_blocked"], proof_ok, time.time() - ts))
    for pl, base in PLAC.items():
        if pl in arms and base in arms:
            C["arms"][base]["word_vs_placebo"] = R.word(C["arms"][pl]["money"], C["arms"][base]["money"])
            C["arms"][base]["half_vs_placebo"] = R.half_moved(C["arms"][pl]["money"], C["arms"][base]["money"])
    for arm in arms:
        if arm in ("A_c1", "A_c2", "B_c1", "B_c2") and arm.replace("_c", "_p") in arms:
            pr = arm.replace("_c", "_p")
            C["arms"][arm]["word_vs_pair"] = R.word(C["arms"][pr]["money"], C["arms"][arm]["money"])
    C["seconds"] = time.time() - t0
    log("[t668] %s %s CONTROL CHECK: t653 %s; income %.0f/%.0f floor %.0f/%.0f cycles %d/%d -> %s (%.0f s)" % (
        sym, era, why, toy["income"], real["income"], toy["floor"], real["floor"], toy["baskets"], real["cycles"], "judged" if C["valid"] else "NOT JUDGED", C["seconds"]))
    if tuple(arms) == ALL_ARMS:
        os.makedirs(CACHE, exist_ok=True)
        with io.open(os.path.join(CACHE, "cell_%s_%s.json" % (sym, era)), "w", encoding="utf-8") as f:
            json.dump(C, f, ensure_ascii=False, indent=1, default=str)
        with gzip.open(os.path.join(CACHE, "legs_%s_%s.json.gz" % (sym, era)), "wt", encoding="utf-8") as f:
            json.dump(legs, f)
    return C


CACHE70 = os.path.join(ROOT, "logs", "t670")


def placebo_seed_of(sym: str, era: str, seed: int, pl: str) -> int:
    """Seed 0 is T-668's own draw (arm_blocks); seeds 1.. are the T-670 yardstick draws (offset by a prime, never colliding with it)."""
    return SEED * 1000 + LIVE.index(sym) * 10 + ERAS.index(era) + (0 if pl == "P1" else 500) + 7919 * seed


def placebo_cell(sym: str, era: str, views, sig: Signals, seeds, log=print) -> None:
    """T-670: P1 and P2 (the run-length shuffles of arm A pair Z=1 / Z=2) for each seed in `seeds`, legs cached per cell in logs/t670/pl_*.json.gz
    (resumable by seed). Seed 0 is re-run first as the PIN: it must reproduce the cached T-668 P1 income and floor to the unit."""
    t0 = time.time()
    path = os.path.join(CACHE70, "pl_%s_%s.json.gz" % (sym, era))
    have = {}
    if os.path.exists(path):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            have = json.load(f)
    todo = [s for s in seeds if str(s) not in have]
    if not todo:
        log("[t670] %s %s all %d seeds cached" % (sym, era, len(seeds)))
        return
    src, tp, real, years, fl2, rowsd, geod = _setup(sym, era, views, log)
    base = {pl: blocks_for(hour_z(sig, sym, "pair", HL2, tp), "A", int(PLAC[pl][3])) for pl in PLAC}
    os.makedirs(CACHE70, exist_ok=True)
    pin = os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))
    if os.path.exists(pin) and "pin" not in have:
        rng = np.random.default_rng(placebo_seed_of(sym, era, 0, "P1"))
        b = np.stack([placebo_row(base["P1"][0], rng), placebo_row(base["P1"][1], rng)])
        runs, _i, _bc = run_blocked(tp, geod, rowsd, fl2, b)
        mo = R.money_of(T.toy_leg(tp, runs), years)
        with io.open(pin, encoding="utf-8") as f:
            ref = json.load(f)["arms"]["P1"]["money"]
        if abs(mo["income"] - ref["income"]) > 0.5 or abs(mo["floor"] - ref["floor"]) > 0.5:
            raise RuntimeError("PIN FAILED %s %s: seed 0 P1 income %.1f floor %.1f vs cached T-668 %.1f / %.1f" % (
                sym, era, mo["income"], mo["floor"], ref["income"], ref["floor"]))
        have["pin"] = {"income": mo["income"], "floor": mo["floor"]}
        log("[t670] %s %s PIN ok: seed 0 P1 income %.0f floor %.0f equals the cached T-668 cell" % (sym, era, mo["income"], mo["floor"]))
    for sd in todo:
        ts = time.time()
        rec = {}
        for pl in PLAC:
            rng = np.random.default_rng(placebo_seed_of(sym, era, sd, pl))
            b = np.stack([placebo_row(base[pl][0], rng), placebo_row(base[pl][1], rng)])
            runs, _i, _bc = run_blocked(tp, geod, rowsd, fl2, b)
            rec[pl] = T.toy_leg(tp, runs)
            del runs
        have[str(sd)] = rec
        tmp = path + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(have, f)
        os.replace(tmp, path)
        log("[t670] %s %s seed %d done (%.0f s)" % (sym, era, sd, time.time() - ts))
    log("[t670] %s %s %d seeds in %.0f s" % (sym, era, len(todo), time.time() - t0))


def run_placebo_seeds(syms, eras, seeds, log=print) -> None:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    sig = Signals(load_daily(log), (HL2,), syms)
    for era in eras:
        for sym in syms:
            placebo_cell(sym, era, views, sig, seeds, log=lambda *x: print(*x, flush=True))


def run_cells(syms, eras, skip_done: bool, log=print) -> None:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    sig = Signals(load_daily(log), (HL2,), syms)
    for era in eras:
        for sym in syms:
            if skip_done and os.path.exists(os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))):
                continue
            cell(sym, era, views, sig, log=log)


def load_cells(syms=LIVE, eras=ERAS) -> dict:
    out = {}
    for sym in syms:
        for era in eras:
            p = os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))
            if os.path.exists(p):
                with io.open(p, encoding="utf-8") as f:
                    out[(sym, era)] = json.load(f)
    return out


def load_legs(sym, era) -> dict:
    with gzip.open(os.path.join(CACHE, "legs_%s_%s.json.gz" % (sym, era)), "rt", encoding="utf-8") as f:
        d = json.load(f)
    for leg in d.values():
        leg["hours"] = [tuple(h) for h in leg["hours"]]
        leg["cycles"] = [tuple(c) for c in leg["cycles"]]
    return d


# ----------------------------------------------------------------------------- stage 2: verdicts and the report
def portfolio(C: dict) -> dict:
    import t508_floor_levers as F
    out = {}
    for era in ERAS:
        ks = [k for k in C if k[1] == era and C[k]["valid"]]
        if len(ks) < 2:
            continue
        legs = {k: load_legs(*k) for k in ks}
        years = C[ks[0]]["years"]
        row = {}
        for arm in ("control",) + ALL_ARMS:
            row[arm] = R.money_of(F._joint_leg([legs[k][arm] for k in ks]), years)
            row[arm]["orders"] = sum(C[k]["arms"][arm]["stats"]["orders"] for k in ks)
        for arm in ALL_ARMS:
            row[arm]["word"] = R.word(row["control"], row[arm])
            row[arm]["half"] = R.half_moved(row["control"], row[arm])
        for pl, base in PLAC.items():
            row[base]["word_vs_placebo"] = R.word(row[pl], row[base])
        row["n"] = len(ks)
        out[era] = row
    return out


def judge(C: dict) -> dict:
    import leg_or_law as LL
    out = {}
    for arm in ALL_ARMS:
        for era in ERAS:
            eff = {}
            for (sym, e), c in C.items():
                if e != era or not c["valid"]:
                    continue
                p, a = c["arms"]["control"]["money"], c["arms"][arm]["money"]
                if p["yearly"] is None or a["yearly"] is None:
                    continue
                eff[sym] = a["yearly"] - p["yearly"]
            out[(arm, era)] = LL.judge(eff, material=MATERIAL, name="%s %s" % (arm, era)) if len(eff) >= 3 else {"verdict": "fewer than 3 legs", "effects": eff}
    return out


def score(C: dict, P: dict, S1v: tuple) -> list:
    v1, forb, v5, tr = S1v
    out = []
    V = {k: c for k, c in C.items() if c["valid"] and k[1] in ("early", "mid")}
    out.append(("V1", "СБЫЛОСЬ" if v1 else "ПРОМАХ", "rank_signal FORBIDS the ranking (both directions, early<->mid) on this many legs of 7: " + "; ".join(
        "%s HL%d %d" % (sg, hl, n) for (sg, hl), (n, _t) in forb.items()) + "; needed >= 5 on every one of the 6 combinations"))
    full = len(V) == 14
    txt, hit = [], True
    for z in ZS:
        w = [c["arms"]["A_p%d" % z].get("word_vs_placebo") for c in V.values()]
        won = w.count("won")
        txt.append("Z=%d: A pair beat its placebo on %d of %d (lost %d, tie %d, split %d)" % (z, won, len(w), w.count("lost"), w.count("tie"), w.count("split")))
        hit = hit and (len(w) - won) >= 10
    out.append(("V2", "NOT SCOREABLE" if not full else ("СБЫЛОСЬ" if hit else "ПРОМАХ"), "; ".join(txt) + "; needed 'not won' on >= 10 of 14 for both Z"))
    win = {}
    for fam in ("A", "B"):
        for sg in ("p", "c"):
            for z in ZS:
                arm = "%s_%s%d" % (fam, sg, z)
                if all(e in P for e in ("early", "mid")):
                    win[arm] = all(P[e][arm]["word"] == "won" for e in ("early", "mid"))
    anyw = [a for a, v in win.items() if v]
    out.append(("V3", "NOT SCOREABLE" if len(win) < 8 else ("ПРОМАХ" if anyw else "СБЫЛОСЬ"),
                "7-leg account words vs control (early / mid): " + "; ".join("%s %s/%s" % (a, P["early"][a]["word"], P["mid"][a]["word"]) for a in win) +
                "; an arm 'wins' when won on BOTH; winners: %s" % (", ".join(anyw) or "none")))
    txt, hit = [], True
    for fam in ("A", "B"):
        for z in ZS:
            w = [c["arms"]["%s_c%d" % (fam, z)].get("word_vs_pair") for c in V.values()]
            nw = len(w) - w.count("won")
            txt.append("%s Z=%d: comp not better on %d of %d (comp won %d, lost %d)" % (fam, z, nw, len(w), w.count("won"), w.count("lost")))
            hit = hit and nw >= 9
    out.append(("V4", "NOT SCOREABLE" if not full else ("СБЫЛОСЬ" if hit else "ПРОМАХ"), "; ".join(txt) + "; needed >= 9 of 14 on all four"))
    out.append(("V5", "СБЫЛОСЬ" if v5 else "ПРОМАХ", "HL order early vs mid (stage 1, ppb Q1-Q5 per HL): " + "; ".join(
        "%s rho %s, same best HL %s, transfers %s" % (sg, ("%+.2f" % t["rho"]) if t["rho"] == t["rho"] else "n/a", t["top_same"], t["transfers"]) for sg, t in tr.items())))
    return out


def _f(x):
    return "%.4f" % x if x is not None else "None"


def vt_rows(c: dict) -> list:
    rows = []
    d1 = c["window"][1]
    for arm in ("control",) + ALL_ARMS:
        a = c["arms"][arm]
        m = a["money"]
        cyc = [{"profit": m["closed"], "closed": True, "close_time": d1}, {"profit": m["terminal"], "closed": False, "open_time": ""}]
        rows.append((arm, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": a["stats"]["orders"], "cycles": a["stats"]["baskets"]}, cyc))
    return rows


def render(C: dict, stamp: str, S1: dict, V: dict) -> str:
    import verdict_table as VT
    L = []
    A = L.append
    P = portfolio(C)
    J = judge(C)
    S1v = v1_v5_stage1(S1, V)
    A("ПРОИСХОЖДЕНИЕ: scripts/t668_price_level.py --report at %s (by date); cells logs/t668/cell_*.json (replica kernel = T-660's, block rows added; mode 0 "
      "pinned on every cell), stage 1 baskets logs/t668/bk_*.npz, daily closes of the 28 crosses; HL 250 for the arms" % stamp)
    A("T-668 PRICE-LEVEL FILTER. %d of 21 cells judged (mode 0 = t653 bit for bit and the engine document within 0.1 percent). Lead with early and mid;" % sum(1 for c in C.values() if c["valid"]))
    A("ours is in-sample for the champions. Per leg first; the account is reference. Tie band %.2f x |control yearly|, material %.2f." % (TIE, MATERIAL))
    A("")
    A("0. PREDICTIONS (written 05.11.2026 12:52 before any number) and their scoring:")
    for (k, p, t), (k2, st, ev) in zip(PRED, score(C, P, S1v)):
        A("   %s p=%.2f %s" % (k, p, t))
        A("      -> %s: %s" % (st, ev))
    A("")
    A("1. THE ARMS. A: z > +Z blocks buy, z < -Z blocks sell. B: the reverse. p = own pair's z, c = composite of the 8 strengths. Z = 1 or 2. P1, P2 = placebos")
    A("   with the run-length structure of A pair Z=1 / Z=2 shuffled (same blocked share and stretch lengths per side). Word = paired against the control on the same window.")
    A("")
    A("2. PER LEG-ERA, word against the control (and, for A pair, against its placebo), blocked share sell/buy, opens removed, trades")
    for sym in LIVE:
        A("")
        A("== %s ==" % sym)
        for era in ERAS:
            c = C.get((sym, era))
            if not c:
                continue
            ctl = c["arms"]["control"]
            A("  %-5s control: income %.0f floor %.0f yearly %s trades %d %s" % (era, ctl["money"]["income"], ctl["money"]["floor"], _f(ctl["money"]["yearly"]),
                                                                              ctl["stats"]["orders"], "" if c["valid"] else "NOT JUDGED"))
            for arm in ALL_ARMS:
                a = c["arms"][arm]
                m = a["money"]
                A("    %-5s income %7.0f floor %7.0f yearly %s trades %6d | %s (%s)%s | blocked sell %.2f buy %.2f removed %d proof %s" % (
                    arm, m["income"], m["floor"], _f(m["yearly"]), a["stats"]["orders"], a["word"], a["half"],
                    (" | vs placebo %s (%s)" % (a["word_vs_placebo"], a["half_vs_placebo"])) if "word_vs_placebo" in a else
                    ((" | comp vs pair %s" % a["word_vs_pair"]) if "word_vs_pair" in a else ""), a["share_sell"], a["share_buy"], a["opens_removed"], a["proof_ok"]))
    A("")
    A("3. scripts/leg_or_law.py WORD per arm and era (effect = arm yearly - control yearly per leg; material %.2f)" % MATERIAL)
    for arm in ALL_ARMS:
        A("   %-5s " % arm + " | ".join("%s: %s (positive legs %s of %s, top %s %+.3f)" % (e, J[(arm, e)]["verdict"], J[(arm, e)].get("pos", "-"), J[(arm, e)].get("n_signed", "-"),
                                                                                    J[(arm, e)].get("top_leg", "-"), J[(arm, e)].get("top_effect", 0.0)) for e in ERAS))
    A("")
    A("4. THE 7-LEG ONE ACCOUNT (t508 _joint_leg, piggy money rule), income delta beside floor delta, vs control; A pair also vs its placebo")
    for era in ERAS:
        if era not in P:
            continue
        r = P[era]
        c0 = r["control"]
        A("  %s (%d legs): control income %.0f floor %.0f yearly %s trades %d" % (era, r["n"], c0["income"], c0["floor"], _f(c0["yearly"]), c0["orders"]))
        for arm in ALL_ARMS:
            x = r[arm]
            A("    %-5s income %8.0f (d %+8.0f) floor %8.0f (d %+8.0f) yearly %s trades %6d (d %+6d) | %s (%s)%s" % (
                arm, x["income"], x["income"] - c0["income"], x["floor"], x["floor"] - c0["floor"], _f(x["yearly"]), x["orders"], x["orders"] - c0["orders"],
                x["word"], x["half"], (" | vs placebo %s (%s)" % (x["word_vs_placebo"], x.get("half", ""))) if "word_vs_placebo" in x else ""))
    A("")
    A("5. STAGE 1 IN BRIEF (full text: docs/reports/T668_stage1.txt)")
    for ln in s1_lines(S1, V, stamp)[-14:]:
        A("   " + ln)
    A("")
    A("6. CAVEATS BY KIND")
    A("   DEBT (T-653): the replica is a toy of the engine; judged cells match the engine document within 0.1 percent on income, floor and cycles, not bit for bit.")
    A("   DEBT (T-668): the planned reader pass before any FINDINGS entry; HL 60 / 750 and Z other than 1, 2 were not run as arms (stage 1 only).")
    A("   ГРАНИЦА КОРПУСА: three eras, seven legs sharing currencies (USD in four, CAD in three): fewer independent paths than leg-eras; 'ours' is in-sample for the champions.")
    A("")
    A("7. ONE TABLE PER LEG-ERA (scripts/verdict_table.py; control = the replica)")
    for k in sorted(C, key=lambda kv: (ERAS.index(kv[1]), LIVE.index(kv[0]))):
        c = C[k]
        A("")
        A(VT.render(vt_rows(c), date_to=c["window"][1], deposit=1e12, title="%s %s, %s..%s" % (k[0], k[1], c["window"][0], c["window"][1])).rstrip())
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    bad = []

    def chk(name, ok):
        if not ok:
            bad.append(name)

    rng = np.random.default_rng(1)
    days = np.arange(0, 3000, dtype=np.float64)
    x = np.cumsum(rng.normal(0, 0.01, days.size))
    z = ewma_z(days, x, 60)
    chk("no signal before one HL", np.isnan(z[:59]).all() and np.isfinite(z[200:]).all())
    x2 = x.copy()
    x2[1500:] += 5.0
    z2 = ewma_z(days, x2, 60)
    chk("pure past: changing the future leaves the past z", np.allclose(z[:1500], z2[:1500], equal_nan=True))
    xs = x.copy()
    xs[1500:] += 1.0
    zs = ewma_z(days, xs, 250)
    chk("a step lifts z, then the norm drifts to it", zs[1501] > 3 and zs[1501] > zs[2900])
    # lookup: the landing day's own bar is never used
    sg = Signals.__new__(Signals)
    sg.grid = np.array([10, 11, 12], dtype=np.int64)
    sg.z = {("pair", "X", 1): np.array([1.0, 2.0, 3.0])}
    t = np.array([12 * DAY + 5, 12 * DAY, 11 * DAY + 86399, 10 * DAY], dtype=np.int64)
    got = sg.at("pair", "X", 1, t)
    chk("last CLOSED bar only", got[0] == 2.0 and got[1] == 2.0 and got[2] == 1.0 and np.isnan(got[3]))
    # block rows and the placebo
    zz = np.array([0, 3, 3, 0, 0, -3, 0, 3, 0, 0], dtype=float)
    a = blocks_for(zz, "A", 2)
    b = blocks_for(zz, "B", 2)
    chk("A blocks buy on expensive, sell on cheap", a[1].tolist() == (zz > 2).tolist() and a[0].tolist() == (zz < -2).tolist() and b[0].tolist() == a[1].tolist())
    big = rng.random(5000) < 0.3
    big = np.convolve(big, np.ones(7), mode="same") > 0
    pl = placebo_row(big, np.random.default_rng(3))
    rl = lambda v: sorted(np.diff(np.flatnonzero(np.diff(np.concatenate(([0], v.astype(np.int8), [0]))) != 0))[::2].tolist())   # noqa: E731
    chk("placebo keeps share and stretch lengths", pl.sum() == big.sum() and rl(pl) == rl(big) and not np.array_equal(pl, big))
    # the derived kernel compiles as python and carries the check
    s = derive_source()
    compile(s, "<t668>", "exec")
    chk("kernel patch present", "blk[s, hid[i]]" in s and "def _pl_pair_py(" in s and "blk, bc):" in s)
    # stage 1 instrument: planted found, shuffled not
    n = 6000
    for era_seed in (0,):
        szs = rng.normal(0, 1, n)
        bk = {"side": np.zeros(n, dtype=int), "open_s": np.arange(n), "close_s": np.arange(n) + DAY, "lv": rng.integers(1, 12, n), "pr": rng.normal(0, 1, n)}
        qs = []
        for _ in range(2):
            pr = rng.normal(0, 1, n)
            planted, sh = controls_y(szs, pr, rng)
            qs.append((quintiles(szs, bk, planted), quintiles(sh, bk), quintiles(szs, bk, rng.normal(0, 1, n))))
        chk("planted control is found", rank_both(qs[0][0], qs[1][0], "planted")["allowed"])
        chk("shuffled control is not", not rank_both(qs[0][1], qs[1][1], "shuf")["allowed"])
        chk("pure noise outcome is not", not rank_both(qs[0][2], qs[1][2], "noise")["allowed"])
    print("[t668 self-test] %s" % ("OK" if not bad else "FAILED: " + ", ".join(bad)))
    return 0 if not bad else 1


def mini_lines(c: dict) -> list:
    a = c["arms"]["A_p1"]
    return ["MINI-RUN %s %s, arm A pair Z=1: blocked share sell %.3f buy %.3f; blocked open attempts (ticks) %s; opens removed %d; first blocked open %s; "
            "first divergence tick %s (first blocked tick %s): proof %s; control check: mode 0 = t653 %s, valid %s; word %s (%s)" % (
                c["sym"], c["era"], a["share_sell"], a["share_buy"], a["blocked_ticks"], a["opens_removed"], a["first_blocked"], a["first_div_tick"],
                a["first_blocked_tick"], a["proof_ok"], c["check"]["t653_why"], c["valid"], a["word"], a["half"])]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--extract", action="store_true")
    ap.add_argument("--stage1", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--skip-done", action="store_true")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--eras", default="")
    ap.add_argument("--write", default="")
    ap.add_argument("--placebo-seeds", type=int, default=0, help="T-670: run P1/P2 for seeds 1..N into logs/t670 (cached per cell and seed)")
    a = ap.parse_args(argv)
    syms = tuple(a.symbols.split(",")) if a.symbols else LIVE
    eras = tuple(a.eras.split(",")) if a.eras else ERAS
    if a.self_test:
        return self_test()
    if a.placebo_seeds:
        run_placebo_seeds(syms, eras, list(range(1, a.placebo_seeds + 1)))
        return 0
    import t647_month_end_continuation as t647
    stamp = t647.now_stamp()
    if a.extract:
        import t629_side_burden as B
        views = B.load(tuple(syms), log=lambda *x: None) if "ours" in eras else None
        for era in eras:
            for sym in syms:
                if a.skip_done and os.path.exists(os.path.join(CACHE, "bk_%s_%s.npz" % (sym, era))):
                    continue
                extract(sym, era, views)
        return 0
    if a.stage1 or a.report:
        S1 = stage1(LIVE)
        V = s1_verdicts(S1)
    if a.stage1:
        text = "\n".join(s1_lines(S1, V, stamp)) + "\n"
    if a.mini:
        sig = Signals(load_daily(), (HL2,), ("NZDCHF",))
        c = cell("NZDCHF", "early", None, sig, arms=("A_p1",))
        text = "\n".join(mini_lines(c)) + "\n"
    if a.run:
        run_cells(syms, eras, a.skip_done)
        return 0
    if a.report:
        text = render(load_cells(), stamp, S1, V)
    if not (a.stage1 or a.mini or a.report):
        ap.print_help()
        return 2
    if a.write:
        with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    sys.stdout.write(text[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
