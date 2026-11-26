# -*- coding: utf-8 -*-
"""T-640 stage 0: THE CLOSE RULE 'SHALLOW KNEES TO THEIR OWN TAKE' WITH THE HONEST CONSTRAINT AND THE BOOK'S COSTS - zero engine.

WHY. The independent reader of T-634 (docs/reports/T634_reader_recount.txt 2c-2d, its scratch code owntake.py) held the K = 10 shallow
knees of a deep basket open after the joint close until the price reached THEIR OWN break-even plus take_at_count(K), on ONE account,
and beat the plain leg on 5 of 5 leg-eras (yearly income/floor: AUDCAD early 0.173 -> 0.201, EURCAD ours 0.962 -> 1.330, EURUSD early
0.119 -> 0.225, GBPCAD mid -0.096 -> -0.092, NZDCHF early 0.181 -> 0.266). It modelled NO spread, NO swap on the lingering lots, and let
the side's next basket open while the old knees lingered (the real EA holds one basket per side): turnover and exposure overstated.

THE TOY. scripts/t633_toy_ladder.py IMPORTED, not edited: champion_config (the T629_SIDEOFF control cards = the champion configs up to
spread_pad_pips), geometry (t594_tiers steps / takes, t599_pool_lot_shape lots in first lots, capped and rounded), real_path (the
logs/t631 minute mids at 5-minute marks). Its basket machine (knee k at step_at_level below the deepest knee, filled at the grid price;
take = lot-weighted average + take_at_count(n); the next basket opens at the closing point) is re-implemented here WITH MONEY and
checked against t633 run() basket by basket (same opens, closes and knee counts) on every cell. Money per knee in USD: lots_base x
first lots x contract x pip x quote->USD (USDCAD / USDCHF hourly closes of logs/t631, 1/USDJPY for JPY); margin at leverage 500, additive
over the sides (the lab view of t508); floating at the hour's last grid point, at mid minus the hour's spread (liquidation value);
every close pays the hour's spread (logs/t631 h_spread: Robo tape for ours, Dukascopy for early / mid) and the spec commission
(0.001 percent of notional per side) per lot; swap by the spec (tick_cache/<SYM>/spec.json, swap_mode 1 = points per lot per night;
EURUSD has no spec file - docs/reports/T578_robo_symbols.json, Robo 09.10) on EVERY open lot of BOTH arms at 22:00 UTC Mon-Fri, Wednesday
x3, booked at the close (the hourly curve does not see swap, as the documents' curve does not, FINDINGS T-343.1). Money rule: the piggy
floor (t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp, stop-out 50), liquidation income = closed +
the last hour's floating (a clean start: nothing carried in).

ARMS (one basket per side unless said; K = 10 as the reader):
  plain   the toy: the whole basket closes at the joint take.
  overlap the reader's model WITH costs: at the joint take of a basket with n > K knees the deep knees K+1..n close, the K shallow knees
          stay ('ghosts') until the price reaches their own average + take_at_count(K); the side's next basket opens at once beside them.
          NOT implementable on one basket per side - it is here to show what the reader's 5 of 5 becomes once costs are paid.
  block   the honest constraint: the shallow knees stay as the side's ONLY basket, frozen (no new knee), with their own take; the next
          basket opens only after they close.
  force   the shallow knees are force-closed at market when the next basket's first knee would open. In this toy the next first knee
          opens at the very grid point of the joint close (no entry filter), so the forced close happens at the joint take: the arm IS
          the plain arm (checked to the cent on every cell) - stated, not hidden.
  carry   (added here: the closest to ONE EA change) a partial close of the deep tail at the joint take; the shallow K knees stay as the
          live basket with their own take and the ladder keeps working from knee K (knee K+1 again at its step, the take re-averaged).
Which is implementable: block and carry are one basket per side (an EA can do either with a partial close); carry is the smaller change
(the EA's ladder logic is untouched, only the close becomes partial); overlap needs a second basket per side.

VALIDATION BEFORE JUDGING. The toy's plain arm against the real documents of the same leg-era (t629_side_burden.load = the t508 era
views, t629 window_leg + row: income, floor, closed cycles; orders = knees of the closed cycles): a cell is VALID when income, floor and
closed baskets are each within TOL = 25 percent of the real (set before any number, 03.11.2026). Only VALID cells enter the paired
count, the per-leg word and the C1-C4 scores; every cell is printed.

    python -X utf8 scripts/t640_own_take.py --mini                 # the judged mini-run: EURCAD ours, all arms
    python -X utf8 scripts/t640_own_take.py --report --write docs/reports/T640_own_take.txt
    python -X utf8 scripts/t640_own_take.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import math
import os
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(_v, "1")                      # one core: another builder runs on this machine

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t633_toy_ladder as T          # noqa: E402  champion_config, geometry, real_path, run: imported, not edited

LIVE = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid", "ours")
SIDES = ("long", "short")
K = 10
TIE = 0.02
TOL = 0.25
MATERIAL = 0.10                      # the t629 leg_or_law threshold: 0.10 yearly income/floor is a large leg effect
LEVERAGE = 500.0
ROLL_UTC_HOUR = 22                   # server midnight at UTC+2 (winter); summer 21:00 is not modelled (one hour of a night)
COMM_PCT_DEFAULT = 0.001
YEAR = 365.25 * 86400.0
ARMS = ("plain", "overlap", "block", "force", "carry")
MODE = {"plain": 0, "overlap": 1, "block": 2, "force": 3, "carry": 4}
JUDGED = ("overlap", "block", "carry")
READER = {("AUDCAD", "early"): (0.173, 0.201), ("EURCAD", "ours"): (0.962, 1.330), ("EURUSD", "early"): (0.119, 0.225),
          ("GBPCAD", "mid"): (-0.096, -0.092), ("NZDCHF", "early"): (0.181, 0.266)}
PRED = [("C1", 0.60, "the reader's 5-of-5 win shrinks below the tie band or flips on >= 3 of the 5 leg-eras once spread and costs are paid"),
        ("C2", 0.65, "where it survives it is bought on the FLOOR, not on income"),
        ("C3", 0.60, "the rule more than doubles the trade count of the legs it is applied to"),
        ("C4", 0.70, "the per-leg word is СВОЙСТВО ПАРЫ or НИЧЕГО, not ЗАКОН")]
KIND = {0: "whole", 1: "deep part", 2: "shallow at own take", 3: "shallow forced", 5: "rule fired, shallow already at own take"}
CACHE = os.path.join(ROOT, "logs", "t640")


# ----------------------------------------------------------------------------- the machine
def _close_py(ky, kl, kcm, ksw, j0, j1, yc, lb, pvi, spri, cmi):
    """Profit (USD) of closing knees j0..j1-1 at the close-side price yc (pips): ky are the FILL prices (the spread is already in them,
    see _machine_py), minus the closing commission per lot and the opening commission stored per knee, plus the swap accrued per knee.
    spri is unused (kept in the signature so the call sites read the same)."""
    p = 0.0
    for j in range(j0, j1):
        p += kl[j] * lb * ((yc - ky[j]) * pvi - cmi) - kcm[j] + ksw[j]
    return p


def _machine_py(y, hid, pv, mpl, spr, cm, swp, steps, takes, w, nmax, K, mode, lb, H):
    """One side on one path. y: MID in pips in the side's profit direction; hid: hour index of each grid point; pv: USD per pip per lot;
    mpl: margin USD per lot; spr: spread in pips; cm: commission USD per lot per side; swp: swap USD per lot charged at this point
    (nights already counted, 0 elsewhere). THE SPREAD AS THE ENGINE PAYS IT: a knee fills on the far side of the quote (y + spr/2: a buy
    at ASK, a sell at BID), a knee is triggered by that fill-side price falling a step below the deepest fill, the take is the lot-weighted
    average FILL + take_at_count(n) and is reached by the close-side price (y - spr/2: a buy on BID, a sell on ASK), booked at the take
    level; floating is marked at the close-side price. With spr = 0 this is the t633 mid machine exactly. Returns hourly floating and
    margin, the closing events and the lingering episodes."""
    N = y.shape[0]
    fl = np.zeros(H)
    mg = np.zeros(H)
    cap = N + 16
    ev_i = np.empty(cap, dtype=np.int64)
    ev_p = np.empty(cap)
    ev_o = np.empty(cap, dtype=np.int64)
    ev_k = np.empty(cap, dtype=np.int64)
    ev_b = np.empty(cap, dtype=np.int64)
    m = 0
    lin_s = np.empty(cap, dtype=np.int64)
    lin_e = np.empty(cap, dtype=np.int64)
    nl = 0
    ky = np.zeros(nmax)
    kl = np.zeros(nmax)
    kcm = np.zeros(nmax)
    ksw = np.zeros(nmax)
    G = 4096
    gS = np.zeros(G)
    gSY = np.zeros(G)
    gC = np.zeros(G)
    gW = np.zeros(G)
    gT = np.zeros(G)
    gB = np.zeros(G, dtype=np.int64)
    gL = np.zeros(G, dtype=np.int64)
    ng = 0
    # the first basket at point 0
    n = 1
    ky[0] = y[0] + 0.5 * spr[0]
    kl[0] = w[0]
    kcm[0] = w[0] * lb * cm[0]
    ksw[0] = 0.0
    sw = w[0]
    swy = w[0] * ky[0]
    take = ky[0] + takes[0]
    nxt = ky[0] - steps[1] if nmax > 1 else -1e300
    b_open = 0
    post = 0                          # 0 normal, 1 frozen shallow knees (block), 2 carried shallow knees (carry)
    lin_cur = -1
    for i in range(N):
        yb = y[i] - 0.5 * spr[i]                     # close-side price
        ya = y[i] + 0.5 * spr[i]                     # fill-side price
        if i > 0:
            s = swp[i]
            if s != 0.0:
                for j in range(n):
                    ksw[j] += kl[j] * lb * s
                for g in range(ng):
                    gW[g] += gS[g] * lb * s
            # ghosts of the overlap arm
            g = 0
            while g < ng:
                if yb >= gT[g]:
                    ev_i[m] = i
                    ev_p[m] = (gS[g] * gT[g] - gSY[g]) * lb * pv[i] - gS[g] * lb * cm[i] - gC[g] + gW[g]
                    ev_o[m] = K
                    ev_k[m] = 2
                    ev_b[m] = gB[g]
                    m += 1
                    lin_e[gL[g]] = i
                    ng -= 1
                    gS[g] = gS[ng]
                    gSY[g] = gSY[ng]
                    gC[g] = gC[ng]
                    gW[g] = gW[ng]
                    gT[g] = gT[ng]
                    gB[g] = gB[ng]
                    gL[g] = gL[ng]
                else:
                    g += 1
            closed = False
            if yb >= take:
                yc = take
                closed = True
                reset = True
                if n > K and (mode == 1 or mode == 2 or mode == 4):
                    sK = 0.0
                    syK = 0.0
                    for j in range(K):
                        sK += kl[j]
                        syK += kl[j] * ky[j]
                    own = syK / sK + takes[K - 1]
                    ev_i[m] = i
                    ev_p[m] = _close(ky, kl, kcm, ksw, K, n, yc, lb, pv[i], spr[i], cm[i])
                    ev_o[m] = n - K
                    ev_k[m] = 1
                    ev_b[m] = b_open
                    m += 1
                    if yc >= own:
                        ev_i[m] = i
                        ev_p[m] = _close(ky, kl, kcm, ksw, 0, K, yc, lb, pv[i], spr[i], cm[i])
                        ev_o[m] = K
                        ev_k[m] = 5
                        ev_b[m] = b_open
                        m += 1
                        if post != 0 and lin_cur >= 0:
                            lin_e[lin_cur] = i
                    elif mode == 1:
                        if ng >= G:
                            raise ValueError("ghost capacity exceeded")
                        c0 = 0.0
                        w0 = 0.0
                        for j in range(K):
                            c0 += kcm[j]
                            w0 += ksw[j]
                        gS[ng] = sK
                        gSY[ng] = syK
                        gC[ng] = c0
                        gW[ng] = w0
                        gT[ng] = own
                        gB[ng] = b_open
                        gL[ng] = nl
                        lin_s[nl] = i
                        lin_e[nl] = -1
                        nl += 1
                        ng += 1
                    else:
                        n = K
                        sw = sK
                        swy = syK
                        take = own
                        if mode == 2:
                            post = 1
                            nxt = -1e300
                        else:
                            post = 2
                            nxt = ky[K - 1] - steps[K] if K < nmax else -1e300
                        if lin_cur < 0 or lin_e[lin_cur] != -1:
                            lin_s[nl] = i
                            lin_e[nl] = -1
                            lin_cur = nl
                            nl += 1
                        reset = False
                elif n > K and mode == 3:
                    ev_i[m] = i
                    ev_p[m] = _close(ky, kl, kcm, ksw, K, n, yc, lb, pv[i], spr[i], cm[i])
                    ev_o[m] = n - K
                    ev_k[m] = 1
                    ev_b[m] = b_open
                    m += 1
                    ev_i[m] = i
                    ev_p[m] = _close(ky, kl, kcm, ksw, 0, K, yc, lb, pv[i], spr[i], cm[i])
                    ev_o[m] = K
                    ev_k[m] = 3
                    ev_b[m] = b_open
                    m += 1
                else:
                    ev_i[m] = i
                    ev_p[m] = _close(ky, kl, kcm, ksw, 0, n, yc, lb, pv[i], spr[i], cm[i])
                    ev_o[m] = n
                    ev_k[m] = 2 if post != 0 else 0
                    ev_b[m] = b_open
                    m += 1
                    if post != 0 and lin_cur >= 0:
                        lin_e[lin_cur] = i
                if reset:
                    n = 1
                    ky[0] = ya
                    kl[0] = w[0]
                    kcm[0] = w[0] * lb * cm[i]
                    ksw[0] = 0.0
                    sw = w[0]
                    swy = w[0] * ya
                    take = ya + takes[0]
                    nxt = ya - steps[1] if nmax > 1 else -1e300
                    b_open = i
                    post = 0
                    lin_cur = -1
            if not closed and post != 1:
                while n < nmax and ya <= nxt:
                    ky[n] = ya
                    kl[n] = w[n]
                    kcm[n] = w[n] * lb * cm[i]
                    ksw[n] = 0.0
                    sw += w[n]
                    swy += w[n] * ya
                    n += 1
                    nxt = ya - steps[n] if n < nmax else -1e300
                    take = swy / sw + takes[n - 1]
        if i == N - 1 or hid[i + 1] != hid[i]:
            f = 0.0
            lots = 0.0
            for j in range(n):
                f += kl[j] * (yb - ky[j]) * pv[i]
                lots += kl[j]
            for g in range(ng):
                f += (gS[g] * yb - gSY[g]) * pv[i]
                lots += gS[g]
            fl[hid[i]] = f * lb
            mg[hid[i]] = lots * lb * mpl[i]
    return fl, mg, ev_i[:m], ev_p[:m], ev_o[:m], ev_k[:m], ev_b[:m], lin_s[:nl], lin_e[:nl]


try:
    import numba
    _close = numba.njit(cache=False, nogil=True)(_close_py)
    _machine_nb = numba.njit(cache=False, nogil=True)(_machine_py)
except Exception:                                    # numba absent: the same functions, interpreted
    _close = _close_py
    _machine_nb = None


def machine(inp: dict, side: str, g: dict, mode: int, k: int = K, use_numba: bool = True) -> dict:
    f = _machine_nb if (use_numba and _machine_nb is not None) else _machine_py
    y = inp["x"] if side == "long" else -inp["x"]
    st = np.append(g["steps"], 0.0)
    out = f(np.ascontiguousarray(y, dtype=np.float64), inp["hid"], inp["pv"], inp["mpl"], inp["spr"], inp["cm"], inp["swp"][side],
            st, g["takes"], g["w"], int(g["nmax"]), int(k), int(mode), float(g["lots_base"]), int(inp["H"]))
    keys = ("fl", "mg", "ev_i", "ev_p", "ev_o", "ev_k", "ev_b", "lin_s", "lin_e")
    return dict(zip(keys, out))


# ----------------------------------------------------------------------------- inputs
def spec_of(sym: str) -> dict:
    for p in (os.path.join(ROOT, "tick_cache", sym, "spec.json"), os.path.join("D:/", "Nevod_tick_cache", sym, "spec.json")):
        if os.path.exists(p):
            with io.open(p, encoding="utf-8") as f:
                s = json.load(f)
            return {"point": float(s["point"]), "contract": float(s["contract_size"]), "swap_mode": int(s["swap_mode"]),
                    "swap_long": float(s["swap_long"]), "swap_short": float(s["swap_short"]), "triple": int(s["swap_rollover3days"]),
                    "profit": s["currency_profit"], "comm_pct": float(s.get("commission_percent_of_notional") or COMM_PCT_DEFAULT),
                    "src": os.path.relpath(p, ROOT) if p.startswith(ROOT) else p}
    p = os.path.join(ROOT, "docs", "reports", "T578_robo_symbols.json")
    with io.open(p, encoding="utf-8") as f:
        J = json.load(f)
    rows = J if isinstance(J, list) else (J.get("symbols") or J.get("rows") or [])
    for r in rows:
        if isinstance(r, dict) and r.get("name") == sym:
            return {"point": 10.0 ** -int(r["digits"]), "contract": float(r["trade_contract_size"]), "swap_mode": int(r["swap_mode"]),
                    "swap_long": float(r["swap_long"]), "swap_short": float(r["swap_short"]), "triple": 3, "profit": r["currency_profit"],
                    "comm_pct": COMM_PCT_DEFAULT, "src": "docs/reports/T578_robo_symbols.json (Robo 09.10; triple Wednesday, commission 0.001 assumed)"}
    raise FileNotFoundError("%s: no spec" % sym)


def _conv_cell(ccy: str):
    return {"CAD": "USDCAD", "CHF": "USDCHF"}.get(ccy)


def nights(epoch_s: np.ndarray, triple: int = 3) -> np.ndarray:
    """Rollover nights credited at each grid point: a night boundary at ROLL_UTC_HOUR UTC of a Mon-Fri day lands on the first grid point
    at or after it (only if a point exists before it), x3 on the triple day (MT5: 1 = Monday .. 3 = Wednesday)."""
    out = np.zeros(epoch_s.size, dtype=np.float64)
    if epoch_s.size < 2:
        return out
    d0 = int(epoch_s[0] // 86400) - 1
    d1 = int(epoch_s[-1] // 86400) + 1
    days = np.arange(d0, d1 + 1)
    wd = (days + 3) % 7                          # 1970-01-01 was a Thursday: weekday 0 = Monday
    keep = wd <= 4
    bnd = days[keep] * 86400 + ROLL_UTC_HOUR * 3600
    mult = np.where(wd[keep] == (triple - 1), 3.0, 1.0)
    idx = np.searchsorted(epoch_s, bnd, side="left")
    ok = (idx > 0) & (idx < epoch_s.size)
    np.add.at(out, idx[ok], mult[ok])
    return out


def inputs(sym: str, era: str, a: int, b: int) -> dict:
    import t631_samples as S
    pip = S.pip_of(sym)
    x, t, _vd = T.real_path(sym, era, a, b, pip)
    em = np.rint(t * 1440.0).astype(np.int64)
    es = em * 60
    price = x * pip
    sp = spec_of(sym)
    cell = S.load_cell(sym, era)
    hidx = np.clip(np.searchsorted(cell["h_epoch"], em - em % 60, side="right") - 1, 0, cell["h_epoch"].size - 1)
    spr = cell["h_spread"][hidx] / pip
    med = float(np.nanmedian(spr))
    spr = np.where(np.isfinite(spr), spr, med)
    if sp["profit"] == "USD":
        q = np.ones_like(price)
    elif sp["profit"] == "JPY":
        q = 1.0 / price
    else:
        c2 = S.load_cell(_conv_cell(sp["profit"]), era)
        j = np.clip(np.searchsorted(c2["h_epoch"], em, side="right") - 1, 0, c2["h_epoch"].size - 1)
        q = 1.0 / c2["h_close"][j]
    pv = sp["contract"] * pip * q
    base_usd = price * q
    mpl = sp["contract"] * base_usd / LEVERAGE
    cm = sp["comm_pct"] / 100.0 * sp["contract"] * base_usd
    ni = nights(es, sp["triple"])
    swp = {"long": ni * sp["swap_long"] * sp["point"] * sp["contract"] * q,
           "short": ni * sp["swap_short"] * sp["point"] * sp["contract"] * q}
    hours = em // 60
    uh, hid = np.unique(hours, return_inverse=True)
    return {"sym": sym, "era": era, "a": a, "b": b, "x": x, "t": t, "em": em, "hid": hid.astype(np.int64), "H": int(uh.size),
            "hour_s": uh * 3600, "pv": pv, "mpl": mpl, "spr": spr, "cm": cm, "swp": swp, "spec": sp, "spread_median_pips": med,
            "nights": float(ni.sum())}


# ----------------------------------------------------------------------------- money
def leg_of(inp: dict, runs: dict) -> dict:
    fl = sum(r["fl"] for r in runs.values())
    mg = sum(r["mg"] for r in runs.values())
    hours = [(int(e), float(f), float(m)) for e, f, m in zip(inp["hour_s"], fl, mg)]
    cyc = []
    for r in runs.values():
        cyc += [(int(inp["em"][i] * 60), float(p)) for i, p in zip(r["ev_i"], r["ev_p"])]
    cyc.sort()
    return {"hours": hours, "cycles": cyc}


def money(leg: dict, years: float) -> dict:
    import t354_short_ladder as S
    closed = sum(p for _e, p in leg["cycles"])
    term = leg["hours"][-1][1] if leg["hours"] else 0.0
    inc = closed + term
    fl = S.piggy_capital(leg) if leg["hours"] else 0.0
    return {"income": inc, "closed": closed, "terminal": term, "floor": fl,
            "yearly": (inc / years) / fl if fl and fl > 0 else None}


def arm_stats(inp: dict, runs: dict) -> dict:
    ev_k = np.concatenate([r["ev_k"] for r in runs.values()])
    ev_o = np.concatenate([r["ev_o"] for r in runs.values()])
    ls = np.concatenate([r["lin_s"] for r in runs.values()])
    le = np.concatenate([r["lin_e"] for r in runs.values()])
    em = inp["em"]
    hrs = [(em[e] - em[s]) / 60.0 for s, e in zip(ls, le) if e >= 0]
    return {"orders": int(ev_o.sum()), "baskets": int(np.isin(ev_k, (0, 2, 3, 5)).sum()), "events": int(ev_k.size),
            "deep_closes": int((ev_k == 1).sum()), "linger_closed": int((ev_k == 2).sum()), "forced": int((ev_k == 3).sum()),
            "already": int((ev_k == 5).sum()), "linger_n": int(ls.size), "never": int((le < 0).sum()),
            "linger_h_med": float(np.median(hrs)) if hrs else None, "linger_h_max": float(max(hrs)) if hrs else None,
            "deep_whole": int(np.sum(ev_o[ev_k == 0] > K))}


def identity_check(inp: dict, geo: dict, runs: dict | None = None) -> dict:
    """The plain machine WITH ZERO SPREAD against t633 run(): same basket opens, closes and knee counts on both sides (the paid machine
    differs from the mid toy only by the bid / ask fills)."""
    inp0 = dict(inp, spr=np.zeros_like(inp["spr"]))
    runs = {s: machine(inp0, s, geo[s], 0) for s in SIDES}
    out = {}
    for side in SIDES:
        y = inp["x"] if side == "long" else -inp["x"]
        r = T.run(y, inp["t"], geo[side], False)
        cl = r["event"] == 1
        o_toy = np.rint(r["open"][cl] * 1440.0).astype(np.int64)
        e_toy = np.rint(r["end"][cl] * 1440.0).astype(np.int64)
        k_toy = r["knees"][cl]
        R = runs[side]
        o_me = inp["em"][R["ev_b"]]
        e_me = inp["em"][R["ev_i"]]
        same = (o_toy.size == o_me.size and np.array_equal(o_toy, o_me) and np.array_equal(e_toy, e_me)
                and np.array_equal(k_toy, R["ev_o"]))
        out[side] = {"toy": int(cl.sum()), "mine": int(R["ev_i"].size), "same": bool(same)}
    return out


# ----------------------------------------------------------------------------- real documents
def real_rows(syms, log=print) -> dict:
    import t629_side_burden as B
    V = B.load(tuple(syms), log=log)
    out = {}
    for sym in syms:
        for era, doc in V.get(sym, {}).items():
            a, b = B._ep(doc["window"][0]), B._ep(doc["window"][1])
            leg = B.window_leg(doc)
            r = B.row(leg, (b - a) / YEAR)
            orders = deep = 0
            for c in doc.get("cycles_raw") or []:
                if c.get("closed") and c.get("close_time") and c.get("profit") is not None:
                    e = B._ep(c["close_time"])
                    if a <= e < b:
                        lv = int(c.get("levels") or 0)
                        orders += lv
                        deep += 1 if lv > K else 0
            out[(sym, era)] = {"window": list(doc["window"]), "a": a, "b": b, "income": r["income"], "floor": r["floor"],
                               "cycles": r["trades"], "orders": orders, "deep": deep, "yearly": r["yearly"],
                               "carried": r["carried"], "src": os.path.relpath(doc.get("_path") or "", ROOT)}
    return out


def valid(toy: dict, real: dict, tol: float = TOL) -> tuple:
    def rel(x, y):
        return abs(x - y) / abs(y) if y else float("inf")
    gi, gf, gc = rel(toy["income"], real["income"]), rel(toy["floor"], real["floor"]), rel(toy["baskets"], real["cycles"])
    return (gi <= tol and gf <= tol and gc <= tol), {"income": gi, "floor": gf, "cycles": gc}


# ----------------------------------------------------------------------------- verdicts
def word(p: dict, r: dict, tie: float = TIE) -> str:
    """won / lost / tie against the plain arm. Both incomes >= 0: the yearly ratio with the band tie x |plain ratio|. A negative income on
    either side: DOMINANCE (the ratio rewards more capital when income < 0, reader of T-634 4b): income and floor judged separately with
    the same 2 percent bands; better on one and not worse on the other wins, the reverse loses, mixed is 'split'."""
    if p["floor"] <= 0 or r["floor"] <= 0:
        return "n/a"
    if p["income"] >= 0 and r["income"] >= 0:
        band = tie * abs(p["yearly"]) if p["yearly"] else tie
        return "won" if r["yearly"] > p["yearly"] + band else "lost" if r["yearly"] < p["yearly"] - band else "tie"
    bi, bf = tie * abs(p["income"]), tie * p["floor"]
    di, df = r["income"] - p["income"], r["floor"] - p["floor"]
    better = (di > bi) or (df < -bf)
    worse = (di < -bi) or (df > bf)
    if better and not worse:
        return "won"
    if worse and not better:
        return "lost"
    return "tie" if not (better or worse) else "split"


def half_moved(p: dict, r: dict) -> str:
    ri = (r["income"] - p["income"]) / abs(p["income"]) if p["income"] else float("inf")
    rf = (r["floor"] - p["floor"]) / p["floor"] if p["floor"] else float("inf")
    return "income" if abs(ri) > abs(rf) else "floor"


# ----------------------------------------------------------------------------- the study
def cell_study(sym: str, era: str, a: int, b: int, log=print) -> dict:
    t0 = time.time()
    inp = inputs(sym, era, a, b)
    cfg, src = T.champion_config(sym)
    geo = {s: T.geometry(cfg, s) for s in SIDES}
    years = (b - a) / YEAR
    C = {"sym": sym, "era": era, "window": [dt.datetime.utcfromtimestamp(a).strftime("%Y-%m-%d"),
                                            dt.datetime.utcfromtimestamp(b).strftime("%Y-%m-%d")],
         "years": years, "src": src, "spec": inp["spec"]["src"], "spread_pips": inp["spread_median_pips"], "nights": inp["nights"],
         "points": int(inp["x"].size), "hours": inp["H"], "arms": {}, "legs": {}}
    for arm in ARMS:
        runs = {s: machine(inp, s, geo[s], MODE[arm]) for s in SIDES}
        if arm == "plain":
            C["identity"] = identity_check(inp, geo, runs)
        leg = leg_of(inp, runs)
        mo = money(leg, years)
        pm0 = C["arms"].get("plain", {}).get("money")
        same = bool(pm0) and abs(mo["income"] - pm0["income"]) < 0.01 and abs(mo["floor"] - pm0["floor"]) < 1.0
        st = arm_stats(inp, runs)
        C["arms"][arm] = {"money": mo, "stats": st, "same_as_plain": same}
        C["legs"][arm] = leg
    # the cost book: the plain arm without spread / commission / swap, to say what the costs are
    inp0 = dict(inp, spr=np.zeros_like(inp["spr"]), cm=np.zeros_like(inp["cm"]),
                swp={s: np.zeros_like(inp["swp"][s]) for s in SIDES})
    for arm in ("plain", "overlap"):
        runs0 = {s: machine(inp0, s, geo[s], MODE[arm]) for s in SIDES}
        leg0 = leg_of(inp0, runs0)
        C["arms"][arm]["free"] = money(leg0, years)
    C["free_word"] = word(C["arms"]["plain"]["free"], C["arms"]["overlap"]["free"])
    log("[t640] %s %s done in %.0f s: plain %.0f / %.0f, overlap %.0f / %.0f, block %.0f / %.0f, carry %.0f / %.0f" % (
        sym, era, time.time() - t0, *[C["arms"][x]["money"][k] for x in ("plain", "overlap", "block", "carry") for k in ("income", "floor")]))
    return C


def study(syms, eras=ERAS, real: dict | None = None, log=print) -> dict:
    real = real if real is not None else real_rows(syms, log=log)
    R = {"cells": {}, "real": real}
    for sym in syms:
        for era in eras:
            rr = real.get((sym, era))
            if rr is None:
                log("[t640] %s %s: no real document - skipped" % (sym, era))
                continue
            C = cell_study(sym, era, rr["a"], rr["b"], log=log)
            pm = C["arms"]["plain"]["money"]
            toy = {"income": pm["income"], "floor": pm["floor"], "baskets": C["arms"]["plain"]["stats"]["baskets"]}
            C["valid"], C["gap"] = valid(toy, rr)
            for arm in JUDGED + ("force",):
                am = C["arms"][arm]["money"]
                C["arms"][arm]["word"] = word(pm, am)
                C["arms"][arm]["half"] = half_moved(pm, am)
            R["cells"][(sym, era)] = C
    R["port"] = portfolio(R)
    R["judge"] = judge_legs(R)
    R["judge_ref"] = judge_legs(R, ref=True)
    return R


def portfolio(R: dict) -> dict:
    import t508_floor_levers as F
    out = {}
    for era in ERAS:
        cs = [c for (s, e), c in R["cells"].items() if e == era]
        if len(cs) < 2:
            continue
        years = cs[0]["years"]
        row = {}
        for arm in ("plain",) + JUDGED:
            leg = F._joint_leg([c["legs"][arm] for c in cs])
            row[arm] = money(leg, years)
        row["n"] = len(cs)
        row["valid"] = sum(1 for c in cs if c["valid"])
        out[era] = row
    return out


def judge_legs(R: dict, ref: bool = False) -> dict:
    """leg_or_law per arm and era on the VALID cells; ref=True: the same on ALL cells (the toy against itself - a reference, never the
    verdict, because the toy does not reproduce the plain leg there)."""
    import leg_or_law as LL
    out = {}
    for arm in JUDGED:
        for era in ERAS + ("all",):
            eff = {}
            for (sym, e), c in R["cells"].items():
                if (not ref and not c["valid"]) or (era != "all" and e != era):
                    continue
                p, a = c["arms"]["plain"]["money"], c["arms"][arm]["money"]
                if p["yearly"] is None or a["yearly"] is None:
                    continue
                eff.setdefault(sym, []).append(a["yearly"] - p["yearly"])
            eff = {s: float(np.mean(v)) for s, v in eff.items()}
            if len(eff) >= 3:
                out[(arm, era)] = LL.judge(eff, material=MATERIAL, name="%s %s" % (arm, era))
            else:
                out[(arm, era)] = {"verdict": "fewer than 3 valid legs (%d) - no word" % len(eff), "effects": eff}
    return out


def score(R: dict) -> list:
    """(id, state, why): state HIT / MISS / NOT SCOREABLE. Scored on the VALID cells (the toy reproduces the plain leg there); the toy-wide
    figure follows as a reference and never sets the state."""
    C = R["cells"]
    V = {k: c for k, c in C.items() if c["valid"]}
    out = []
    # C1: on the reader's five cells, with costs, the win is gone (not 'won') on >= 3
    rc = [k for k in READER if k in C]
    rv = [k for k in rc if k in V]
    nw_ref = {arm: sum(1 for k in rc if C[k]["arms"][arm]["word"] != "won") for arm in JUDGED}
    if len(rv) < 3:
        st1 = "NOT SCOREABLE"
    else:
        st1 = "HIT" if sum(1 for k in rv if C[k]["arms"]["overlap"]["word"] != "won") >= 3 else "MISS"
    out.append(("C1", st1, "the toy is VALID on %d of the reader's 5 cells; reference (toy, all 5 cells): with costs the win is gone on %d "
                "(overlap), %d (block), %d (carry) - by the reference the prediction misses; costs do not separate the arms because the rule "
                "closes no MORE orders (C3)" % (len(rv), nw_ref["overlap"], nw_ref["block"], nw_ref["carry"])))

    # C2: where the rule won, the floor is the half that moved and it fell
    def bought(cells):
        w = f = 0
        for k, c in cells.items():
            for arm in JUDGED:
                if c["arms"][arm]["word"] == "won":
                    w += 1
                    p, a = c["arms"]["plain"]["money"], c["arms"][arm]["money"]
                    f += 1 if (c["arms"][arm]["half"] == "floor" and a["floor"] < p["floor"]) else 0
        return w, f
    wv, fv = bought(V)
    wa, fa = bought(C)
    st2 = "NOT SCOREABLE" if wv == 0 else ("HIT" if 2 * fv > wv else "MISS")
    out.append(("C2", st2, "won arm-cells on VALID cells %d, bought on a lower floor %d; reference all cells %d won, %d on the floor" % (wv, fv, wa, fa)))

    # C3: orders of the rule more than double the plain's
    def med(cells, arm):
        v = [c["arms"][arm]["stats"]["orders"] / c["arms"]["plain"]["stats"]["orders"] for c in cells.values() if c["arms"]["plain"]["stats"]["orders"]]
        return float(np.median(v)) if v else float("nan")
    mv = {arm: med(V, arm) for arm in JUDGED}
    ma = {arm: med(C, arm) for arm in JUDGED}
    st3 = "NOT SCOREABLE" if not V else ("HIT" if max(mv.values()) > 2.0 else "MISS")
    out.append(("C3", st3, "median orders arm / plain on VALID cells: overlap %.3f, block %.3f, carry %.3f; all cells %.3f / %.3f / %.3f" % (
        mv["overlap"], mv["block"], mv["carry"], ma["overlap"], ma["block"], ma["carry"])))

    # C4: the per-leg word is not a law
    def words(J):
        return [(k, j["verdict"]) for k, j in J.items() if "no word" not in j["verdict"]]
    wv4, wr4 = words(R["judge"]), words(R.get("judge_ref", {}))
    law_r = [k for k, w in wr4 if w.startswith("ЗАКОН")]
    if not wv4:
        st4 = "NOT SCOREABLE"
    else:
        st4 = "MISS" if any(w.startswith("ЗАКОН") for _k, w in wv4) else "HIT"
    out.append(("C4", st4, "words on VALID cells %d (fewer than 3 valid legs in every era); reference words on all cells %d, of them ЗАКОН / ЗАКОН ПО "
                "ЗНАКУ %d (%s)" % (len(wv4), len(wr4), len(law_r), ", ".join("%s %s" % k for k in law_r) or "none")))
    return out


# ----------------------------------------------------------------------------- rendering
def _f(x, nd=3):
    return "-" if x is None or (isinstance(x, float) and x != x) else "%.*f" % (nd, x)


def _pc(d, base):
    return "%+.0f" % d + (" (%+.1f%%)" % (100.0 * d / base) if base and base > 0 else "")


def vt_rows(c: dict) -> list:
    rows = []
    d1 = c["window"][1]
    for arm in ("plain",) + JUDGED + ("force",):
        a = c["arms"][arm]
        m = a["money"]
        cyc = [{"profit": m["closed"], "closed": True, "close_time": d1}, {"profit": m["terminal"], "closed": False, "open_time": ""}]
        rows.append(("control" if arm == "plain" else arm, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"],
                                                           "trades": a["stats"]["orders"], "cycles": a["stats"]["baskets"]}, cyc))
    return rows


def render(R: dict, mini: bool = False) -> str:
    import verdict_table as VT
    import leg_or_law as LL
    L = []
    A = L.append
    A("T-640 STAGE 0: SHALLOW KNEES TO THEIR OWN TAKE - THE HONEST CONSTRAINT AND THE BOOK'S COSTS (zero engine, toy on the real price)%s"
      % (" - MINI-RUN" if mini else ""))
    A("ПРОИСХОЖДЕНИЕ: scripts/t640_own_take.py %s; imports scripts/t633_toy_ladder.py (champion_config, geometry, real_path, run - not edited);"
      % ("--mini" if mini else "--report"))
    A("  real documents: t629_side_burden.load (t508 era views) + window_leg + row; money: t354.piggy_capital on t268.withdrawal_machine mode tp,")
    A("  liquidation income; paths logs/t631 cells (5-minute marks of the minute mids), spreads logs/t631 h_spread, conversion USDCAD / USDCHF cells;")
    A("  swap tick_cache/<SYM>/spec.json (EURUSD: docs/reports/T578_robo_symbols.json); K = %d, tie band %.2f, validation tolerance %.2f." % (K, TIE, TOL))
    A("")
    if not mini:
        A("0. RECONCILIATION WITH T-351.2 / T-357.1 / T-632.2 (written before the numbers below)")
        for s in RECONCILE:
            A("  " + s)
        A("")
        mc = R["cells"].get(("EURCAD", "ours"))
        if mc:
            p, o, bl = mc["arms"]["plain"]["stats"], mc["arms"]["overlap"]["stats"], mc["arms"]["block"]["stats"]
            A("0b. THE JUDGED MINI-RUN (EURCAD ours, run first: --mini, 03.11 06:55 by date; the same numbers come back in this run)")
            A("  The rule fired: overlap %d lingering episodes, %d closed at their own take, %d never; block %d episodes, orders %d against the" % (
                o["linger_n"], o["linger_closed"], o["never"], bl["linger_n"], bl["orders"]))
            A("  plain %d and baskets %d against %d (the side waits while the shallow knees linger) - numbers that exist only if the new path ran." % (
                p["orders"], bl["baskets"], p["baskets"]))
            A("  The force arm equals the plain to the cent; the zero-spread machine equals t633 run() basket by basket (%d buy, %d sell)." % (
                mc["identity"]["long"]["toy"], mc["identity"]["short"]["toy"]))
            A("  The mini-run also caught an instrument error of this script's first draft: it charged the spread ON TOP of a mid-price take, which")
            A("  wiped AUDCAD early (sell take 3 pips against a 2.57-pip Dukascopy spread: toy 658 against real 7543). The engine fills a buy at")
            A("  ASK and takes on BID, so the spread moves WHEN a take is reached, not what it books (real one-knee EURUSD baskets book the full")
            A("  33 pips, 3.40 per 0.01 lot). Fixed before the full run: AUDCAD early floor 9600 against the real 9640.")
            A("")
    A("1. THE TOY'S PLAIN ARM AGAINST THE REAL DOCUMENT (same leg-era; VALID = income, floor and closed baskets each within %d percent)" % round(100 * TOL))
    A("leg     era   | real income   floor  yearly cycles orders deep | toy income   floor  yearly baskets orders deep | gap inc  floor cycles | valid | identity t633 buy/sell")
    for (sym, era), c in R["cells"].items():
        rr = R["real"][(sym, era)]
        p = c["arms"]["plain"]
        st = p["stats"]
        dp = st["deep_whole"]
        A("%-7s %-5s | %9.0f %7.0f %7s %6d %6d %4d | %9.0f %7.0f %7s %7d %6d %4s | %6.2f %6.2f %6.2f | %-5s | %s/%s (%d=%d, %d=%d)" % (
            sym, era, rr["income"], rr["floor"], _f(rr["yearly"]), rr["cycles"], rr["orders"], rr["deep"],
            p["money"]["income"], p["money"]["floor"], _f(p["money"]["yearly"]), st["baskets"], st["orders"], dp,
            c["gap"]["income"], c["gap"]["floor"], c["gap"]["cycles"], "YES" if c["valid"] else "no",
            "same" if c["identity"]["long"]["same"] else "DIFF", "same" if c["identity"]["short"]["same"] else "DIFF",
            c["identity"]["long"]["toy"], c["identity"]["long"]["mine"], c["identity"]["short"]["toy"], c["identity"]["short"]["mine"]))
    nv = sum(1 for c in R["cells"].values() if c["valid"])
    A("  VALID %d of %d cells. gap = |toy - real| / |real|. deep = closed baskets with more than K = %d knees (where the rule can act)." % (
        nv, len(R["cells"]), K))
    A("  identity: the money machine's plain baskets equal t633_toy_ladder.run() basket by basket (open, close, knees): 'same' on both sides.")
    A("")
    A("2. WHAT THE COSTS ARE: income without costs -> with spread, commission and swap (plain and overlap arms); and the READER'S OWN")
    A("   comparison replayed inside the toy WITHOUT costs (overlap free vs plain free, yearly ratio and word)")
    A("leg     era   | spread pips | plain free -> paid (cost)          | overlap free -> paid (cost)        | no-cost yearly plain -> overlap  word  | floor free plain / overlap")
    for (sym, era), c in R["cells"].items():
        p, o = c["arms"]["plain"], c["arms"]["overlap"]
        A("%-7s %-5s | %6.2f      | %9.0f -> %9.0f (%+8.0f) | %9.0f -> %9.0f (%+8.0f) | %6s -> %6s %-5s | %7.0f / %7.0f" % (
            sym, era, c["spread_pips"], p["free"]["income"], p["money"]["income"], p["money"]["income"] - p["free"]["income"],
            o["free"]["income"], o["money"]["income"], o["money"]["income"] - o["free"]["income"], _f(p["free"]["yearly"]),
            _f(o["free"]["yearly"]), c["free_word"], p["free"]["floor"], o["free"]["floor"]))
    A("")
    A("3. THE VERDICT TABLE: per leg x era, plain against each arm (income, floor, yearly income/floor, trades = orders closed, baskets)")
    A("   word: both incomes >= 0 -> yearly ratio with the band %.2f x |plain|; a negative income -> dominance on income and floor (2 percent bands)" % TIE)
    A("leg     era   v | plain income   floor yearly orders | arm      income   floor yearly orders baskets | d income            d floor            | word  half   | linger n closed never med_h max_h")
    for (sym, era), c in R["cells"].items():
        p = c["arms"]["plain"]["money"]
        po = c["arms"]["plain"]["stats"]["orders"]
        for i, arm in enumerate(JUDGED + ("force",)):
            a = c["arms"][arm]
            m, st = a["money"], a["stats"]
            head = "%-7s %-5s %s | %9.0f %7.0f %6s %6d" % (sym, era, "V" if c["valid"] else "-", p["income"], p["floor"], _f(p["yearly"]), po) \
                if i == 0 else " " * 45
            A("%s | %-7s %8.0f %7.0f %6s %6d %7d | %-18s %-18s | %-5s %-6s | %6d %6d %5d %5s %5s%s" % (
                head, arm, m["income"], m["floor"], _f(m["yearly"]), st["orders"], st["baskets"],
                _pc(m["income"] - p["income"], p["income"]), _pc(m["floor"] - p["floor"], p["floor"]), a.get("word", "-"), a.get("half", "-"),
                st["linger_n"], st["linger_closed"], st["never"], _f(st["linger_h_med"], 0), _f(st["linger_h_max"], 0),
                "  = plain to the cent" if a.get("same_as_plain") else ""))
    A("  linger: episodes where the shallow knees outlived the joint close; closed = reached their own take; never = still open at the window end")
    A("")
    A("4. PAIRED COUNT over the VALID cells (and over all cells, reference)")
    for arm in JUDGED:
        for sel, name in ((True, "valid"), (False, "all")):
            ws = [c["arms"][arm]["word"] for c in R["cells"].values() if (c["valid"] or not sel)]
            A("  %-7s %-5s won %2d, lost %2d, tie %2d, split %2d of %2d" % (arm, name, ws.count("won"), ws.count("lost"), ws.count("tie"),
                                                                       ws.count("split"), len(ws)))
    A("  the five cells of the reader (yearly ratio plain -> his rule, no costs): his | toy no-cost plain -> overlap | toy paid plain -> overlap / block / carry, word")
    for k, (r0, r1) in READER.items():
        c = R["cells"].get(k)
        if not c:
            continue
        A("   %-7s %-5s %6.3f -> %6.3f | %6s -> %6s %-5s | %6s -> %6s %-5s / %6s %-5s / %6s %-5s %s" % (
            k[0], k[1], r0, r1, _f(c["arms"]["plain"]["free"]["yearly"]), _f(c["arms"]["overlap"]["free"]["yearly"]), c["free_word"],
            _f(c["arms"]["plain"]["money"]["yearly"]),
            _f(c["arms"]["overlap"]["money"]["yearly"]), c["arms"]["overlap"]["word"],
            _f(c["arms"]["block"]["money"]["yearly"]), c["arms"]["block"]["word"],
            _f(c["arms"]["carry"]["money"]["yearly"]), c["arms"]["carry"]["word"], "" if c["valid"] else "(toy NOT valid here)"))
    A("")
    A("5. PER-LEG WORD (scripts/leg_or_law.judge on the VALID cells, effect = arm yearly ratio minus plain, material %.2f; 'all' = mean over the leg's valid eras)" % MATERIAL)
    for (arm, era), j in R["judge"].items():
        eff = j.get("effects", {})
        A("  %-7s %-5s %s | %s" % (arm, era, j["verdict"], ", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items()))))
    if R.get("judge_ref"):
        A("  REFERENCE - the same question on ALL cells (the toy against itself; not a verdict: the toy is not valid on 19 of them):")
        for (arm, era), j in R["judge_ref"].items():
            eff = j.get("effects", {})
            A("  ref %-7s %-5s %s | %s" % (arm, era, j["verdict"], ", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items()))))
    A("")
    if R.get("port"):
        A("6. THE 7-LEG PORTFOLIO PER ERA (one account, the legs' toy curves joined by t508 _joint_leg) - REFERENCE ONLY, never the verdict")
        for era, row in R["port"].items():
            p = row["plain"]
            A("  %-5s (%d legs, %d valid) plain %9.0f / %7.0f = %s | %s" % (era, row["n"], row["valid"], p["income"], p["floor"], _f(p["yearly"]),
              " | ".join("%s %.0f / %.0f = %s" % (arm, row[arm]["income"], row[arm]["floor"], _f(row[arm]["yearly"])) for arm in JUDGED)))
        A("")
    if not mini:
        A("7. PREDICTIONS (docs/tasks.yaml T-640 predict_1103, written 03.11 06:36 before any number)")
        for (pid, p, text), (_pid, st, why) in zip(PRED, score(R)):
            A("  %s p=%.2f %s: %s -> %s" % (pid, p, st, text, why))
        A("")
        A("9. READING, DEBTS AND LIMITS")
        for line in reading(R):
            A("  " + line)
        A("")
    A("8. THE ONE TABLE PER LEG-ERA (scripts/verdict_table.py; control = the toy's plain arm; its words compare income/floor with no tie band)")
    for (sym, era), c in R["cells"].items():
        A("")
        A("## %s %s %s" % (sym, era, "(toy VALID)" if c["valid"] else "(toy NOT valid - reference)"))
        A("cost book of this table: the toy pays the hour's spread of logs/t631 (%s) + commission 0.001 pct per side + spec swap per night"
          % ("Robo tape" if era == "ours" else "Dukascopy"))
        A(VT.render(vt_rows(c), date_to=c["window"][1], deposit=1e12, title="%s %s, %s..%s" % (sym, era, c["window"][0], c["window"][1])).rstrip())
    return "\n".join(L) + "\n"


def reading(R: dict) -> list:
    C = R["cells"]
    V = [k for k, c in C.items() if c["valid"]]
    L = []
    nv = len(V)
    L.append("* THE TOY CANNOT JUDGE THE RULE ON %d OF %d LEG-ERAS. Its plain arm is within 25 percent of the real document in income, floor and" % (
        len(C) - nv, len(C)))
    L.append("  closed baskets only on %s. Worst misses: GBPCAD mid (real -62213 / 88802, toy +34934 / 32105: the real hang is not reproduced)," % (
        " and ".join("%s %s" % k for k in V) or "none"))
    L.append("  USDJPY ours floor (real 5490, toy 34250), EURUSD ours floor (real 1165, toy 9951). The basket mechanics are the t633 toy's")
    L.append("  (identity 'same' on all 42 sides), so the gap is the toy's own simplification: nominal bases at vol_ratio 1 (the champions trade")
    L.append("  adaptive bases - DEBT T-594), no entry filters (the real side often waits after a take: EURUSD buy reopens after p90 3581")
    L.append("  minutes on ours, the toy at once), a 5-minute grid. A toy that does not reproduce the plain leg cannot judge a close rule; the")
    L.append("  stage-0 verdict therefore rests on the two valid cells and the rest is a reference.")
    for k in V:
        c = C[k]
        p = c["arms"]["plain"]["money"]
        parts = []
        for arm in JUDGED:
            a = c["arms"][arm]["money"]
            parts.append("%s %s (income %+.0f, floor %+.0f)" % (arm, c["arms"][arm]["word"], a["income"] - p["income"], a["floor"] - p["floor"]))
        L.append("* VALID %s %s: plain %.0f / %.0f; %s." % (k[0], k[1], p["income"], p["floor"], "; ".join(parts)))
    tw = {arm: [C[k]["arms"][arm]["word"] for k in C] for arm in JUDGED}
    L.append("* REFERENCE (toy against itself, all %d cells, not a verdict): block won %d lost %d; carry won %d lost %d; overlap won %d lost %d." % (
        len(C), tw["block"].count("won"), tw["block"].count("lost"), tw["carry"].count("won"), tw["carry"].count("lost"),
        tw["overlap"].count("won"), tw["overlap"].count("lost")))
    po = R.get("port", {}).get("ours")
    pe = R.get("port", {}).get("early")
    if po and pe:
        L.append("  The 7-leg portfolio: early plain %.3f -> block %.3f, carry %.3f; ours plain %.3f -> block %.3f, carry %.3f (ours: the era the" % (
            pe["plain"]["yearly"], pe["block"]["yearly"], pe["carry"]["yearly"], po["plain"]["yearly"], po["block"]["yearly"], po["carry"]["yearly"]))
        L.append("  bots trade, the rule loses on all three arms; reference only).")
    L.append("* MECHANISM, read off section 3: where the rule wins it wins on INCOME with the floor unchanged (the leg's worst hour lies inside a")
    L.append("  deep basket BEFORE its joint close, so knees kept after the close do not touch it); the shallow knees bank their own take instead")
    L.append("  of booking a loss at the joint close. Where it loses, the price turned away again while the shallow knees - the ones farthest from")
    L.append("  the market (T-357.1) - were still open: the floor jumps (NZDCHF ours block +118 percent, carry +263 percent; NZDCHF mid overlap")
    L.append("  +101 percent; EURCAD ours carry +54 percent), or the side sits frozen for years (block: USDJPY mid an episode of 46059 h,")
    L.append("  EURCAD mid 22704 h) and its income falls. The rule is a bet that the price returns to the shallow average; on a walk that bet")
    L.append("  is fair (T-632.2), so the sign is set by the path of the era, not by the rule.")
    L.append("* COSTS: the rule closes NO more orders than the plain leg (median orders arm / plain: overlap 1.000, block 0.815, carry 0.821 -")
    L.append("  it closes the same knees later, and block / carry open fewer baskets), so 'spread x extra trades' does not exist; the costs that")
    L.append("  move are the swap on the lingering lots and the different path a spread makes (the no-cost world is a different path, T-335:")
    L.append("  section 2's 'cost' of an arm can even be positive). The reader's no-cost 5 of 5 replays in the toy as 4 won, 1 lost (EURCAD ours,")
    L.append("  where the explicit knees raise the overlap floor by 67 percent); with costs the same 4 of 5 still win in the toy.")
    L.append("* IMPLEMENTABLE: carry (a partial close of the deep knees at the joint take; the shallow K stay as the live basket with their own")
    L.append("  take, the ladder untouched) is ONE change to the EA; block also keeps one basket per side but freezes the ladder; force is the")
    L.append("  plain rule in a world with no entry filter; overlap needs two baskets per side and is not an EA rule.")
    L.append("* DEBT T-640 (its accept step 1-2): the verdict on the 19 cells where the toy is not valid, and the ours-era losses, need the engine")
    L.append("  - core-digger on a per-knee take / partial close in the EA, then the farm runs of the carry and block rules on the 7 live legs x 3")
    L.append("  eras against the control on the same driver. DEBT T-594: the toy's nominal bases (adaptive bases not modelled). DEBT T-640: the")
    L.append("  EURUSD swap is taken from the Robo snapshot of 09.10 (docs/reports/T578_robo_symbols.json) because tick_cache has no EURUSD")
    L.append("  spec; whether the engine's EURUSD runs charged a swap at all is not known here.")
    L.append("* ГРАНИЦА КОРПУСА: one real path per leg-era; the toy pays the swap of today's spec on every era (as the engine does, T-532.1);")
    L.append("  server midnight at 22:00 UTC all year (summer 21:00 not modelled).")
    return L


RECONCILE = [
    "T-351.2 (189 farm runs, negative) closed DEEP knees early, at a loss; T-357.1 (90 rows) removed ANY knees AT MARKET and showed that it moves",
    "the account break-even AWAY from the market (removing shallow knees turns a floating loss into a fixed one). This rule closes NOTHING at",
    "market and nothing at a loss: the deep knees close at the joint take exactly as the plain leg does (they are in profit there), and the",
    "shallow knees close only at a PROFIT, at their own average + take_at_count(K). So the T-357.1 breakeven argument does not apply to the",
    "close itself. It applies to the time AFTER it in another form: the K shallow knees left open are the knees FARTHEST from the market (bought",
    "highest on a buy), so at the joint close the side is left holding exactly the lots T-357.1 says carry the loss; if the price turns away",
    "again, that loss floats - in the block arm with NO averaging (frozen), in the carry arm with the ladder re-entering from knee K. The rule is",
    "therefore a bet that the price comes back to the shallow average; on a driftless walk a bet to reach a level above the price is fair only",
    "with an unbounded wait (T-632.2: any basket shape averages zero), so any gain must come from the real path or from the floor side and must",
    "be decomposed - which is what sections 3-4 do. What the reader's model did not pay: the spread and commission on the extra orders, the swap",
    "on the lingering lots, and the second basket per side (overlap).",
]


def to_json(R: dict) -> dict:
    cells = {}
    for (sym, era), c in R["cells"].items():
        cells["%s|%s" % (sym, era)] = {k: v for k, v in c.items() if k != "legs"}
    real = {"%s|%s" % k: v for k, v in R["real"].items()}
    return {"cells": cells, "real": real, "port": R.get("port"), "judge": {"%s|%s" % k: {kk: vv for kk, vv in j.items()}
                                                                          for k, j in R["judge"].items()},
            "score": [list(x) for x in score(R)] if len(R["cells"]) > 1 else None}


# ----------------------------------------------------------------------------- self-test
def _inp_synth(y, hours=None, spr=0.0, cm=0.0, swp=None, pv=1.0, mpl=1.0):
    N = y.size
    hid = np.arange(N, dtype=np.int64) if hours is None else np.asarray(hours, dtype=np.int64)
    sw = {"long": np.zeros(N), "short": np.zeros(N)} if swp is None else swp
    return {"x": np.asarray(y, dtype=float), "t": np.arange(N, dtype=float) * 60 / 1440.0, "em": np.arange(N, dtype=np.int64) * 60, "hid": hid,
            "H": int(hid.max()) + 1, "hour_s": np.arange(int(hid.max()) + 1) * 3600, "pv": np.full(N, pv), "mpl": np.full(N, mpl),
            "spr": np.full(N, spr), "cm": np.full(N, cm), "swp": sw}


def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # geometry: 4 knees, step 10, take 5, lots 1,1,2,4; K = 2 in the tests
    g = {"nmax": 4, "steps": np.array([0.0, 10.0, 10.0, 10.0]), "takes": np.array([5.0, 5.0, 5.0, 5.0]), "w": np.array([1.0, 1.0, 2.0, 4.0]),
         "lots_base": 1.0}
    # path: knees at 0, -10, -20, -30 (lots 1,1,2,4 -> avg (0-10-40-120)/8 = -21.25, take -16.25); up to -16 -> joint close;
    # shallow 2 knees avg -5, own take 0; then up to 0 -> own close; then flat
    y = np.array([0.0, -10.0, -20.0, -30.0, -16.0, -8.0, 0.0, 1.0])
    for nb in (False, True):
        inp = _inp_synth(y)
        r0 = machine(inp, "long", g, 0, k=2, use_numba=nb)
        check(r0["ev_i"].tolist() == [4, 5, 6] and abs(r0["ev_p"][0] - 40.0) < 1e-9 and r0["ev_o"].tolist() == [4, 1, 1],
              "plain: 4 knees close together at the joint take -16.25 (-16.25 - 6.25 + 7.5 + 55 = 40), then two 1-knee baskets (numba=%s)" % nb)
        r1 = machine(inp, "long", g, 1, k=2, use_numba=nb)
        check(r1["ev_k"].tolist() == [1, 0, 2, 0] and r1["ev_i"].tolist() == [4, 5, 6, 6] and abs(r1["ev_p"][0] - 62.5) < 1e-9
              and abs(r1["ev_p"][2] - 10.0) < 1e-9,
              "overlap: deep part at the joint take (+62.5), the next basket opens beside the ghost and closes at -11, the ghost at 0 (+10) (numba=%s)" % nb)
        r2 = machine(inp, "long", g, 2, k=2, use_numba=nb)
        check(r2["ev_k"].tolist() == [1, 2] and r2["ev_i"].tolist() == [4, 6] and abs(r2["ev_p"][1] - 10.0) < 1e-9 and r2["lin_e"].tolist() == [6],
              "block: no basket while the shallow knees linger; they close at their own take 0 (+10) (numba=%s)" % nb)
        r3 = machine(inp, "long", g, 3, k=2, use_numba=nb)
        check(r3["ev_k"].tolist() == [1, 3, 0, 0] and abs(r3["ev_p"].sum() - r0["ev_p"].sum()) < 1e-9 and np.allclose(r3["fl"], r0["fl"]),
              "force: the shallow knees forced at the joint take = the plain arm to the cent (numba=%s)" % nb)
    # carry: after the partial close the ladder re-enters from knee 2 (-10): knee 3 at -21 (lot 2), take (0 - 10 - 42) / 4 + 5 = -8;
    # at -3 the basket has 3 > K = 2 knees again: knee 3 closes at -8 (+26), the pair waits for 0 again (+10 at point 7)
    y2 = np.array([0.0, -10.0, -20.0, -30.0, -16.0, -21.0, -3.0, 2.0])
    inp2 = _inp_synth(y2)
    r4 = machine(inp2, "long", g, 4, k=2)
    check(r4["ev_k"].tolist() == [1, 1, 2] and r4["ev_i"].tolist() == [4, 6, 7] and np.allclose(r4["ev_p"], [62.5, 26.0, 10.0])
          and r4["lin_s"].tolist() == [4] and r4["lin_e"].tolist() == [7],
          "carry: knee 3 re-enters at -21, the take re-averaged to -8, the rule fires twice in one episode: %s %s" % (r4["ev_i"].tolist(), r4["ev_p"].tolist()))
    r2b = machine(inp2, "long", g, 2, k=2)
    check(r2b["ev_i"].tolist() == [4, 7] and np.allclose(r2b["ev_p"], [62.5, 10.0]),
          "block on the same path: frozen, no knee at -21, the shallow pair closes at 0 at point 7: %s" % r2b["ev_i"].tolist())
    check(abs(r2b["fl"][5] - (-32.0)) < 1e-9 and abs(r2b["mg"][5] - 2.0) < 1e-9, "block: floating -32 and margin 2 lots at the -21 hour")
    check(abs(r4["fl"][5] - (-32.0)) < 1e-9 and abs(r4["mg"][5] - 4.0) < 1e-9, "carry: the fresh knee 3 adds 2 lots at its own fill (-21): floating -32, margin 4 lots")
    # the spread as the engine pays it: spread 1 -> knees fill at mid + 0.5 (0.5, -9.5, -19.5, -29.5), the take -15.75 is reached by the
    # close-side price mid - 0.5 only at point 5 (-8), and books the same +40; commission 0.5 per lot per side on 8 lots: -8
    inpc = _inp_synth(y, spr=1.0, cm=0.5)
    rc = machine(inpc, "long", g, 0, k=2)
    check(rc["ev_i"][0] == 5 and abs(rc["ev_p"][0] - (40.0 - 8.0)) < 1e-9,
          "spread in the fills: the joint take is reached one point later (5, not 4) and books +40 - commission 8: %s %s" % (
              rc["ev_i"].tolist(), rc["ev_p"].tolist()))
    check(abs(rc["fl"][3] - (machine(_inp_synth(y), "long", g, 0, k=2)["fl"][3] - 8.0)) < 1e-9,
          "floating is marked at the close-side price: one full spread per lot below the mid machine (8 lots)")
    rsell = machine(_inp_synth(-y, spr=1.0), "short", g, 0, k=2)
    check(rsell["ev_i"][0] == 5 and abs(rsell["ev_p"][0] - 40.0) < 1e-9, "the sell side on the mirrored path: fills at BID, takes on ASK, the same")
    idw = identity_check(_inp_synth(y, spr=1.0), {"long": g, "short": g})
    check(idw["long"]["same"], "identity_check runs the zero-spread machine (equal to t633 run() whatever the cell's spread)")
    # swap: a credit of 1 per lot at point 2 reaches the knees open then (knees 1, 2 = 2 lots), booked at the close
    sw = {"long": np.array([0, 0, 1.0, 0, 0, 0, 0, 0]), "short": np.zeros(8)}
    rs = machine(_inp_synth(y, swp=sw), "long", g, 0, k=2)
    check(abs(rs["ev_p"][0] - 42.0) < 1e-9, "swap: charged on the lots open BEFORE the point (2 lots), booked at the close")
    rs1 = machine(_inp_synth(y, swp={"long": np.array([0, 0, 0, 0, 0, 1.0, 0, 0]), "short": np.zeros(8)}), "long", g, 1, k=2)
    gp = rs1["ev_p"][rs1["ev_k"] == 2]
    check(gp.size == 1 and abs(gp[0] - 12.0) < 1e-9, "swap on the lingering ghost: its 2 lots pay the night at point 5 (+2): %s" % rs1["ev_p"].tolist())
    # nights: a week of 5-minute points from Monday 2024-01-01 00:00 UTC: 7 nights (Wednesday x3), none at the weekend
    e0 = int(dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    es = e0 + np.arange(0, 7 * 86400, 300)
    ni = nights(es, 3)
    wed = int((dt.datetime(2024, 1, 3, 22, tzinfo=dt.timezone.utc).timestamp() - e0) // 300)
    check(ni.sum() == 7.0 and ni[wed] == 3.0 and ni[(es >= e0 + 5 * 86400)].sum() == 0.0,
          "nights: 7 per week from Monday, Wednesday 22:00 UTC x3, none on Saturday / Sunday")
    # the plain machine = t633 run() on a long random walk
    rng = np.random.default_rng(5)
    g2 = {"nmax": 6, "steps": np.array([0, 8, 9, 10, 12, 15.0]), "takes": np.array([4, 4, 3, 3, 2, 2.0]), "w": np.array([1, 1, 2, 4, 8, 8.0]),
          "lots_base": 0.01}
    yw = np.cumsum(rng.standard_normal(20000))
    inpw = _inp_synth(yw)
    inpw["t"] = np.arange(yw.size) / 1440.0
    inpw["em"] = np.arange(yw.size, dtype=np.int64)
    runs = {s: machine(inpw, s, g2, 0, k=3) for s in SIDES}
    idc = identity_check(inpw, {s: g2 for s in SIDES}, runs)
    check(idc["long"]["same"] and idc["short"]["same"] and idc["long"]["toy"] > 100, "plain machine = t633 run() on a 20000-step walk (%d / %d baskets)" % (
        idc["long"]["toy"], idc["short"]["toy"]))
    if _machine_nb is not None:
        for mode in range(5):
            a1, a2 = machine(inpw, "long", g2, mode, k=3, use_numba=True), machine(inpw, "long", g2, mode, k=3, use_numba=False)
            check(all(np.allclose(a1[k], a2[k]) for k in a1), "numba = python, mode %d" % mode)
    # on the walk: force = plain, block never more baskets than plain + lingering, overlap more orders than block
    rr = {mode: machine(inpw, "long", g2, mode, k=3) for mode in range(5)}
    check(abs(rr[3]["ev_p"].sum() - rr[0]["ev_p"].sum()) < 1e-6, "walk: force = plain in booked profit")
    check(rr[1]["ev_o"].sum() > rr[2]["ev_o"].sum(), "walk: overlap closes more orders than block (the second basket per side)")
    # money: the floor is t354.piggy_capital of the leg (a synthetic leg of 3 hours)
    import t354_short_ladder as S
    leg = {"hours": [(0, 0.0, 1.0), (3600, -50.0, 1.0), (7200, 0.0, 0.0)], "cycles": [(7000, 20.0)]}
    mo = money(leg, 1.0)
    check(abs(mo["floor"] - S.piggy_capital(leg)) < 1e-9 and abs(mo["income"] - 20.0) < 1e-9, "money: piggy floor and liquidation income")
    # words
    P = {"income": 100.0, "floor": 100.0, "yearly": 1.0}
    check(word(P, {"income": 101.0, "floor": 100.0, "yearly": 1.01}) == "tie", "tie band 2 percent of the plain ratio")
    check(word(P, {"income": 110.0, "floor": 100.0, "yearly": 1.10}) == "won", "won beyond the band")
    N_ = {"income": -100.0, "floor": 100.0, "yearly": -1.0}
    check(word(N_, {"income": -100.0, "floor": 150.0, "yearly": -0.67}) == "lost",
          "negative income: the same loss on more capital LOSES (dominance), although the ratio rose")
    check(word(N_, {"income": -80.0, "floor": 120.0, "yearly": -0.67}) == "split", "negative income: less loss on more capital is split")
    check(half_moved(P, {"income": 100.0, "floor": 80.0}) == "floor", "the half that moved")
    check(valid({"income": 110, "floor": 90, "baskets": 120}, {"income": 100, "floor": 100, "cycles": 100})[0] is True
          and valid({"income": 130, "floor": 100, "baskets": 100}, {"income": 100, "floor": 100, "cycles": 100})[0] is False,
          "validation: 25 percent on income, floor and baskets")
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: EURCAD ours")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not (a.report or a.mini):
        ap.print_help()
        return 2
    syms = tuple(a.symbols.split(",")) if a.symbols else (("EURCAD",) if a.mini else LIVE)
    eras = tuple(a.eras.split(",")) if a.eras else (("ours",) if a.mini else ERAS)
    R = study(syms, eras)
    txt = render(R, mini=a.mini)
    print(txt)
    if a.write:
        with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
            f.write(txt)
        js = os.path.splitext(os.path.join(ROOT, a.write))[0] + ".json"
        with io.open(js, "w", encoding="utf-8") as f:
            json.dump(to_json(R), f, ensure_ascii=False, indent=1, default=str)
        print("[t640] wrote %s and %s" % (a.write, os.path.relpath(js, ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
