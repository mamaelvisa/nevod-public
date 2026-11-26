# -*- coding: utf-8 -*-
"""T-659: THE ACCOUNT GOAL WITH BOUGHT, CAPPED RISK - a per-basket money stop and an account-level guard on the T-653 replica, zero engine.

WHY. docs/tasks.yaml T-659 (the operator's word 04.11.2026 20:51): T-632.2 says a finite stop does not change the mean of a basket on a
driftless walk, it only reshapes the distribution. So the account's goal can be chosen: not 'maximize income / floor' but 'a stated yearly
income with a loss that can never exceed a sum bought in advance'. A lab question; nothing goes live.

THE MACHINE. scripts/t653_toy_fidelity.py is IMPORTED and not edited (FINDINGS T-653.1: the engine to the cent on 21 leg-eras).
  control  t653's own kernel (t653.pair_run) exactly as scripts/t656_adx_off.py runs its control: S5 adaptive rows + ADX 30/25 + vol /
           spread gates + market-closed windows + the op_stop gap ladder; ours = the interleaved walk. PINNED on every cell against the
           engine document (t653.exact_match, t653.gaps); a cell whose control misses by more than 0.1 percent is not judged.
  S<k>     THE PER-BASKET MONEY STOP, k in (20, 50, 100), FIXED before any number, no search beyond it. The kernel is t653._pair_py's own
           SOURCE with ONE inserted branch (read by inspect, patched by exact string replacement, each anchor asserted unique, compiled with
           numba in a namespace copied from t653): on every tick, after the pending-rung fills and before the take, a side whose floating
           C x (bid x L - W) (sell C x (W - ask x L)) - the engine's own floating, no swap, no commission - is at or below -thr closes the
           whole basket at that tick's bid (buy) / ask (sell), booked exactly as a take (commission per deal, swap per rollover), pending
           rungs deleted. thr = k x the leg's AVERAGE TAKE INCOME PER BASKET = the mean booked profit of the control's closed baskets with
           profit > 0 (both sides pooled), measured on the PREVIOUS era's control (mid <- early, ours <- mid); early has no previous era,
           so early is calibrated on its own FIRST YEAR (2010-05-20..2011-05-20) and JUDGED ONLY on 2011-05-20..2014-12-01 - never on the
           judged window. Choices stated: the stop is refused inside the market-closed windows (the market is closed - the take is refused
           there too); the side may reopen on the same tick after a stop, as after a take (no cooldown); the invalid-stops forced close
           keeps precedence. With thr = inf the patched kernel is t653's bit for bit (self-test and the mini-run).
  A<f>     THE ACCOUNT-LEVEL GUARD on the 7-leg ONE-ACCOUNT portfolio, f in (0.5, 0.7), FIXED: on the control legs, close everything when the
           drawdown from the deposit reaches f x D (equity <= (1 - f) x D on the piggy machine's own hourly equity path,
           t268_mutual_aid.withdrawal_machine track) - the T-366.5 shape; then the T-635 restart model: a fresh account of D one hour later
           on the run with every basket opened before the restart removed (scripts/t635_kelly_restart.fresh_leg). The loss of a guard close
           = D - equity at that hour; a stop-out (the machine's lab stop-out) loses the WHOLE D (T-635's main model) in every arm.

THE DEPOSIT D (no look-ahead): a leg's D = the control's piggy floor of that leg on the calibration window (previous era / early's first
year); the portfolio's D = the control's 7-leg joint piggy floor on the same window. All arms of a unit use the SAME D (the same capital).

MONEY AND VERDICT (scripts/t640_replica.py's code, imported): liquidation income = closed + terminal floating - floating carried in;
piggy floor = t508 measure (t354 piggy_capital on the withdrawal machine, mode tp); yearly = income / years / floor; trades = orders closed
(sum of levels), bk = closed baskets, stops = closed by the money stop; worst year = the lowest liquidation income over the full
consecutive years of the judged window. Words t640_own_take.word (tie band 0.02) and half_moved; scripts/leg_or_law.py per arm per era
(effect = arm yearly - control yearly, material 0.10); scripts/verdict_table.py per cell.

THE GOAL METRIC (stated before any number). TARGET = 10 percent of D per year (5 and 20 shown as reference). Yearly windows: a fresh account
of D at the judged start and then every half year while a full year remains (early 6, mid 13, ours 7 starts), traded one year under the
piggy rule with the T-635 restarts inside the year; net = withdrawn cash - D x stop-outs - guard losses + (end equity - D). SUCCESS =
net >= TARGET x D AND no stop-out in the year (the account never lost more than its deposit). P = successes / starts; paired against the
control start by start (won / lost / tied). The T-635 view beside it: starts every half year while 2 years remain, a path to the judged
end with restarts, g = net / (years x D).

THE RANKING RULE. No 'best k' is named without scripts/rank_signal.py: candidates (leg, k), metric = arm yearly - control yearly, raw and
centred within the leg (the k-choice alone), computed on one era and judged on another, every era pair in BOTH directions.

    python -X utf8 scripts/t659_capped_risk.py --self-test
    python -X utf8 scripts/t659_capped_risk.py --mini                          # judged mini-run: EURUSD early, control check, S_inf = control, S20 stops fired
    python -X utf8 scripts/t659_capped_risk.py --run [--symbols AUDCAD,...]    # cells into logs/t659/ (legs in order, eras early -> mid -> ours)
    python -X utf8 scripts/t659_capped_risk.py --goal                          # the restart-model goal metrics into logs/t659/goal.json
    python -X utf8 scripts/t659_capped_risk.py --report --write docs/reports/T659_capped_risk.txt

leg:ok - every lever verdict is per leg-era first and the per-leg word comes from scripts/leg_or_law.py; the portfolio is the account the
goal is about and is reported beside the legs, never instead of them.
"""
from __future__ import annotations

import argparse
import bisect
import gzip
import inspect
import io
import json
import math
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

import t653_toy_fidelity as T        # noqa: E402  the replica: imported, not edited
import t640_replica as R             # noqa: E402  control check, money and verdict code reused

LIVE = T.LIVE
ERAS = T.ERAS
SIDES = T.SIDES
YEAR = T.YEAR
HOUR = 3600
HALF = 182.625 * 86400
KS = (20, 50, 100)
FS = (0.5, 0.7)
TARGET = 0.10
TARGETS = (0.05, 0.10, 0.20)
S_ARMS = tuple("S%d" % k for k in KS)
A_ARMS = tuple("A%d" % int(round(100 * f)) for f in FS)
F_OF = dict(zip(A_ARMS, FS))
LEG_ARMS = ("control",) + S_ARMS
PORT_ARMS = LEG_ARMS + A_ARMS
TIE = R.TIE
MATERIAL = R.MATERIAL
MINI = ("EURUSD", "early")
CACHE = os.path.join(ROOT, "logs", "t659")
JUDGE = {"early": ("2011-05-20", "2014-12-01"), "mid": T.WINDOWS["mid"], "ours": T.WINDOWS["ours"]}
CALIB = {"early": ("early", "2010-05-20", "2011-05-20"), "mid": ("early",) + T.WINDOWS["early"], "ours": ("mid",) + T.WINDOWS["mid"]}
PRED = [("G1", 0.65, "a per-basket money stop at k x the basket's average take income (k = 20, 50, 100) lowers the 7-leg portfolio floor by more "
                     "than 30 percent on every era and lowers income by less than the floor on at least one era (the ratio rises there)"),
        ("G2", 0.55, "there is a stop level where the PROBABILITY of reaching a fixed yearly income target with a hard capital limit (the account "
                     "never loses more than its deposit, restart model of T-635) is higher than without stops on at least 2 of 3 eras"),
        ("G3", 0.70, "the per-leg word is СВОЙСТВО ПАРЫ - the right stop differs by leg"),
        ("G4", 0.60, "an account-level guard (close all at a drawdown of x of the deposit, T-366.5 style) is better than per-basket stops on the "
                     "same capital")]
_f = R._f
_d = R._d


def _s(day: str) -> int:
    return T._s(day)


# ----------------------------------------------------------------------------- the patched kernel (t653's source + the money stop)
_PATCHES = (
    ("def _pair_py(", "def _pair_stop_py("),
    ("t_end, out_c, mcount, ctr, fl, mg):", "t_end, out_c, mcount, ctr, fl, mg, thr, sflag):"),
    ("                hit = False\n"
     "                if force:\n"
     "                    hit = True\n"
     "                    noreopen = True\n"
     "                elif not pend:\n",
     "                hit = False\n"
     "                stopped = False\n"
     "                if force:\n"
     "                    hit = True\n"
     "                    noreopen = True\n"
     "                elif thr[s] < 1e300 and not closed_win and ((C * (b * L[s] - W[s])) if buy else (C * (W[s] - a * L[s]))) <= -thr[s]:\n"
     "                    hit = True\n"
     "                    stopped = True\n"
     "                elif not pend:\n"),
    ("                    mcount[s] = m + 1\n",
     "                    mcount[s] = m + 1\n"
     "                    if stopped:\n"
     "                        sflag[s, m] = 1\n"),
)


def _build_kernel():
    src = inspect.getsource(T._pair_py)
    for old, new in _PATCHES:
        if src.count(old) != 1:
            raise RuntimeError("t659: the t653 kernel anchor %r occurs %d times (t653 changed?)" % (old[:60], src.count(old)))
        src = src.replace(old, new)
    ns = dict(vars(T))
    exec(compile(src, "<t659: t653._pair_py + the money stop>", "exec"), ns)
    f_py = ns["_pair_stop_py"]
    try:
        import numba
        f_nb = numba.njit(cache=False, nogil=True)(f_py)
    except Exception:                                    # numba absent: interpreted (slow, the self-test only)
        f_nb = None
    return f_py, f_nb, src


_stop_py, _stop_nb, STOP_SRC = _build_kernel()


def stop_run(tp: dict, geo: dict, rows: dict, flags: dict, thr: float, use_numba: bool = True) -> dict:
    """t653.pair_run's marshalling with the patched kernel; thr = the money stop in USD for both sides (inf = off). Adds 'stop' per side."""
    f = _stop_nb if (use_numba and _stop_nb is not None) else _stop_py
    order = ("short", "long")
    gs = [geo.get(s) for s in order]
    act = np.array([g is not None for g in gs], dtype=np.bool_)
    ref = next(g for g in gs if g is not None)
    gs = [g if g is not None else ref for g in gs]
    rs = [rows.get(s) or rows.get("long") or rows.get("short") for s in order]
    r_at, r_ofo = rs[0]["at"], rs[0]["ofo"]
    for r in rs:
        if not np.array_equal(r["at"], r_at) or not np.array_equal(r["ofo"], r_ofo):
            raise ValueError("the two sides' rows must share stamps")
    S = max(g["STEP"].shape[0] for g in gs)
    K = max(g["TAKE"].shape[0] for g in gs)
    STEP = T._pad([g["STEP"] for g in gs], (2, S, T.NMAX + 2), np.int64)
    TAKE = T._pad([g["TAKE"] for g in gs], (2, K, T.NMAX + 1), np.int64)
    LOTS = np.stack([g["LOTS"] for g in gs])
    swC = np.stack([g["swC"] for g in gs])
    cap = tp["N"] // 2 + 16
    out_c = np.zeros((2, cap, 5))
    mcount = np.zeros(2, dtype=np.int64)
    ctr = np.zeros((2, len(T.CTR)), dtype=np.int64)
    fl = np.zeros((2, int(tp["H"])))
    mg = np.zeros((2, int(tp["H"])))
    sflag = np.zeros((2, cap), dtype=np.int8)
    thr2 = np.array([thr, thr], dtype=np.float64)
    f(tp["tn"], tp["bid"], tp["ask"], tp["rng"], tp["spr"], tp["mod"], tp["hid"], int(tp["H"]), tp["point"], int(tp["digits"]),
      np.array([g["C"] for g in gs]), np.array([g["lot0"] for g in gs]), act, r_at, r_ofo,
      np.stack([r["step"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["take"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.stack([r["mi"] for r in rs]) if r_at.size else np.zeros((2, 0), dtype=np.int64),
      np.array([g["b_step"] for g in gs], dtype=np.int64), np.array([g["b_take"] for g in gs], dtype=np.int64),
      np.array([g["b_mi"] for g in gs], dtype=np.int64), STEP, TAKE, LOTS, bool(flags["vol"]), bool(flags["closed"]), bool(flags["vol"]),
      bool(flags.get("shared", False)), bool(flags.get("fallback", False)), bool(flags.get("ladder", False)),
      bool(flags.get("align_b", True)), int(flags.get("vol_pts", T.VOL_PTS)), float(flags.get("comm", T.COMM)), ref["swR"], swC,
      np.array([g["swpts"] for g in gs]), tp["t_end"], out_c, mcount, ctr, fl, mg, thr2, sflag)
    out = {}
    for k, s in enumerate(order):
        if not act[k]:
            continue
        c = out_c[k, :mcount[k]]
        out[s] = {"open": c[:, 0].astype(np.int64), "close": c[:, 1].astype(np.int64), "levels": c[:, 2].astype(np.int64), "profit": c[:, 3].copy(),
                  "gaps": c[:, 4].astype(np.int64), "fl": fl[k], "mg": mg[k], "ctr": dict(zip(T.CTR, (int(x) for x in ctr[k]))),
                  "stop": sflag[k, :mcount[k]].astype(bool)}
    del out_c, sflag
    return out


# ----------------------------------------------------------------------------- legs, windows, calibration
def cut_leg(leg: dict, a_s: int, b_s: int) -> dict:
    """The leg on [a_s, b_s) with the floating carried in at a_s (t629 window_leg's rule)."""
    import t508_floor_levers as F
    before = [h for h in leg["hours"] if h[0] < a_s]
    out = F._cut(leg, a_s, b_s)
    out["fl0"] = before[-1][1] if before else 0.0
    out["carried"] = bool(before) and abs(out["fl0"]) > 1e-9
    return out


def year_incomes(leg: dict, a_s: int, b_s: int) -> list:
    """Liquidation income of each FULL consecutive year from a_s: closed cycles in the year + floating at its end - floating at its start."""
    hs = leg["hours"]
    ep = [h[0] for h in hs]
    out = []
    y0 = a_s
    while y0 + YEAR <= b_s + 1:
        y1 = y0 + YEAR
        i0, i1 = bisect.bisect_left(ep, y0), bisect.bisect_left(ep, y1)
        f0 = hs[i0 - 1][1] if i0 > 0 else leg.get("fl0", 0.0)
        f1 = hs[i1 - 1][1] if i1 > 0 else 0.0
        out.append(sum(p for e, p in leg["cycles"] if y0 <= e < y1) + f1 - f0)
        y0 = y1
    return out


def take_mean(tp: dict, runs: dict, a_s: int, b_s: int) -> tuple:
    """The average take income per basket: mean booked profit of the closed baskets with profit > 0 that closed in [a_s, b_s), sides pooled."""
    ps = []
    for s in SIDES:
        r = runs[s]
        ce = tp["tn"][r["close"]] // 10 ** 9
        sel = (ce >= a_s) & (ce < b_s) & (r["profit"] > 0)
        ps += r["profit"][sel].tolist()
    return (float(np.mean(ps)) if ps else None), len(ps)


def money_window(leg: dict, a_s: int, b_s: int) -> dict:
    jl = cut_leg(leg, a_s, b_s)
    m = R.money_of(jl, (b_s - a_s) / YEAR)
    yi = year_incomes(jl, a_s, b_s)
    m["years_inc"] = yi
    m["worst_year"] = min(yi) if yi else None
    return m


def arm_stats(tp: dict, runs: dict, a_s: int, b_s: int) -> dict:
    out = {"orders": 0, "baskets": 0, "stops": 0, "stop_sum": 0.0, "stop_min": None, "stop_max": None, "takes": 0, "take_sum": 0.0, "deep": 0,
           "worst_basket": None, "opens": 0}
    for s in SIDES:
        r = runs[s]
        ce = tp["tn"][r["close"]] // 10 ** 9
        sel = (ce >= a_s) & (ce < b_s)
        lv, pr = r["levels"][sel], r["profit"][sel]
        st = r.get("stop", np.zeros(r["close"].size, dtype=bool))[sel]
        out["orders"] += int(lv.sum())
        out["baskets"] += int(sel.sum())
        out["stops"] += int(st.sum())
        out["stop_sum"] += float(pr[st].sum())
        if st.any():
            lo, hi = float(pr[st].min()), float(pr[st].max())
            out["stop_min"] = lo if out["stop_min"] is None else min(out["stop_min"], lo)
            out["stop_max"] = hi if out["stop_max"] is None else max(out["stop_max"], hi)
        tk = (~st) & (pr > 0)
        out["takes"] += int(tk.sum())
        out["take_sum"] += float(pr[tk].sum())
        out["deep"] += int((lv >= 10).sum())
        if pr.size:
            w = float(pr.min())
            out["worst_basket"] = w if out["worst_basket"] is None else min(out["worst_basket"], w)
        out["opens"] += int(r["ctr"]["opens"])
    return out


def arrays_of(tp: dict, runs: dict) -> dict:
    """What the report and the restart model need of a run: per side the rounded hourly floating, margin, the closed baskets (open second,
    close HOUR - the toy_leg stamp -, profit, levels, stop) and the trailing open basket's open epoch (-1 when the side ended flat)."""
    out = {}
    hs = tp["hour_s"]
    for s in SIDES:
        r = runs[s]
        fl = np.round(r["fl"], 2)
        cs = tp["tn"][r["close"]] // 10 ** 9
        out[s + "|fl"] = fl
        out[s + "|mg"] = np.asarray(r["mg"], dtype=float)
        out[s + "|open"] = (tp["tn"][r["open"]] // 10 ** 9).astype(np.int64)
        out[s + "|close"] = (cs - cs % 3600).astype(np.int64)
        out[s + "|profit"] = np.asarray(r["profit"], dtype=float)
        out[s + "|levels"] = np.asarray(r["levels"], dtype=np.int64)
        out[s + "|stop"] = np.asarray(r.get("stop", np.zeros(r["close"].size, dtype=bool)), dtype=np.int8)
        trail = -1
        if int(r["ctr"]["opens"]) > int(r["close"].size):
            h0 = int(np.searchsorted(hs, (cs[-1] - cs[-1] % 3600) if cs.size else hs[0], side="left"))
            nz = np.nonzero(fl[h0:] != 0.0)[0]
            trail = int(hs[h0 + nz[0]]) if nz.size else int(hs[min(h0, hs.size - 1)])
        out[s + "|trail"] = np.array([trail], dtype=np.int64)
    return out


def leg_from_arrays(arr: dict, arm: str) -> dict:
    """t653.toy_leg rebuilt from the saved arrays (the same numbers: fl rounded per side then summed, cycles at the close hour)."""
    hs = arr["hour_s"]
    fl = sum(arr["%s|%s|fl" % (arm, s)] for s in ("short", "long"))
    mg = sum(arr["%s|%s|mg" % (arm, s)] for s in ("short", "long"))
    hours = [(int(e), float(f), float(m)) for e, f, m in zip(hs, fl, mg)]
    cyc = []
    for s in ("short", "long"):
        cyc += [(int(e), float(p)) for e, p in zip(arr["%s|%s|close" % (arm, s)], arr["%s|%s|profit" % (arm, s)])]
    cyc.sort()
    return {"hours": hours, "cycles": cyc, "fl0": 0.0, "carried": False}


def restart_arrays(arr: dict, arm: str, a_s: int, b_s: int) -> dict:
    """The T-635 restart-model input (scripts/t635_kelly_restart.masked_leg) of one leg-arm."""
    out = {"ep": [int(e) for e in arr["hour_s"]], "car": {}, "mc": {}, "bask": {}, "a": a_s, "b": b_s}
    for s in SIDES:
        out["car"][s] = arr["%s|%s|fl" % (arm, s)].tolist()
        out["mc"][s] = arr["%s|%s|mg" % (arm, s)].tolist()
        bk = [(int(o), int(c), float(p), int(lv)) for o, c, p, lv in zip(arr["%s|%s|open" % (arm, s)], arr["%s|%s|close" % (arm, s)],
                                                                      arr["%s|%s|profit" % (arm, s)], arr["%s|%s|levels" % (arm, s)])]
        tr = int(arr["%s|%s|trail" % (arm, s)][0])
        if tr >= 0:
            bk.append((tr, None, 0.0, 0))
        out["bask"][s] = sorted(bk, key=lambda x: x[0])
    return out


# ----------------------------------------------------------------------------- one cell
def cell_path(sym, era):
    return os.path.join(CACHE, "cell_%s_%s.json" % (sym, era))


def arr_path(sym, era):
    return os.path.join(CACHE, "arr_%s_%s.npz" % (sym, era))


def load_cell(sym, era):
    p = cell_path(sym, era)
    if not os.path.exists(p):
        return None
    with io.open(p, encoding="utf-8") as f:
        return json.load(f)


def load_arrays(sym, era) -> dict:
    with np.load(arr_path(sym, era)) as z:
        return {k: z[k] for k in z.files}


def calibration(sym: str, era: str, own: dict) -> dict:
    """thr base (average take income per basket) and the leg's deposit D for the judged era: from the previous era's cell, or (early) from
    this cell's own first year."""
    if era == "early":
        return {"from": "early first year %s..%s (own control)" % CALIB["early"][1:], "take": own["take_y1"], "n_take": own["n_take_y1"],
                "D": own["floor_y1"]}
    pe = CALIB[era][0]
    pc = load_cell(sym, pe)
    if pc is None:
        raise RuntimeError("t659: %s %s needs the %s cell first (calibration)" % (sym, era, pe))
    return {"from": "%s control %s..%s" % (pe, CALIB[era][1], CALIB[era][2]), "take": pc["own"]["take_full"], "n_take": pc["own"]["n_take_full"],
            "D": pc["own"]["floor_full"]}


def cell(sym: str, era: str, views, log=print, mini: bool = False) -> dict:
    t0 = time.time()
    src = T.sources(sym, era)
    tp = T.tape_inputs(src, log=log)
    real = T.real_row(T.real_doc(sym, era, views))
    a_s, b_s = _s(src["a"]), _s(src["b"])
    years = (b_s - a_s) / YEAR
    ja, jb = _s(JUDGE[era][0]), _s(JUDGE[era][1])
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rows = {side: T.build_rows(tp["bars"], tp["tn"], src["cfg"], side, True, True) for side in SIDES}
    geod = {side: T.side_geo(tp, src["cfg"], side, rows[side]) for side in SIDES}
    C = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "judged": list(JUDGE[era]), "years": years, "jyears": (jb - ja) / YEAR,
         "ticks": tp["N"], "cinfo": tp["cinfo"], "arms": {}}
    runs = {}
    ts = time.time()
    runs["control"] = T.pair_run(tp, geod, rows, fl2)
    ex = T.exact_match(tp, runs["control"], real)
    mo0 = T.money(T.toy_leg(tp, runs["control"]), years)
    toy = {"income": mo0["income"], "floor": mo0["floor"], "baskets": sum(int(r["close"].size) for r in runs["control"].values())}
    C["check"] = {"exact": ex, "gap": T.gaps(toy, real), "toy": toy,
                  "doc": {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"], "orders": real["orders"]}}
    C["valid"] = bool(C["check"]["gap"]["income"] <= 0.001 and C["check"]["gap"]["floor"] <= 0.001 and C["check"]["gap"]["cycles"] <= 0.001)
    log("[t659] %s %s CONTROL CHECK: engine document income %.0f / %.0f floor %.0f / %.0f cycles %d / %d; exact baskets %d of %d (%.4f), "
        "max profit diff %.2f -> %s (%.0f s)" % (sym, era, toy["income"], real["income"], toy["floor"], real["floor"], toy["baskets"],
                                                 real["cycles"], ex["hit"], ex["n"], ex["share"] or 0.0, ex["dmax"],
                                                 "judged" if C["valid"] else "NOT JUDGED", time.time() - ts))
    # what the NEXT era calibrates on, and (early) this era's own first year
    y1 = a_s + int(YEAR)
    tf, ntf = take_mean(tp, runs["control"], a_s, b_s)
    ty, nty = take_mean(tp, runs["control"], a_s, y1)
    leg_c = T.toy_leg(tp, runs["control"])
    C["own"] = {"take_full": tf, "n_take_full": ntf, "take_y1": ty, "n_take_y1": nty, "floor_full": R.money_of(leg_c, years)["floor"],
                "floor_y1": R.money_of(cut_leg(leg_c, a_s, y1), YEAR / YEAR)["floor"]}
    cal = calibration(sym, era, C["own"])
    C["calib"] = dict(cal, thr={("S%d" % k): k * cal["take"] for k in KS})
    log("[t659] %s %s calibration (%s): average take income per basket %.4f over %d baskets -> thr %s; deposit D %.0f" % (
        sym, era, cal["from"], cal["take"], cal["n_take"], ", ".join("S%d %.2f" % (k, k * cal["take"]) for k in KS), cal["D"]))
    for k in KS:
        ts = time.time()
        runs["S%d" % k] = stop_run(tp, geod, rows, fl2, k * cal["take"])
        log("[t659] %s %s S%d done (%.0f s)" % (sym, era, k, time.time() - ts))
    if mini:
        ts = time.time()
        r_inf = stop_run(tp, geod, rows, fl2, float("inf"))
        ok, why = R.identical(runs["control"], r_inf)
        C["identity"] = {"ok": ok, "why": why, "stops": int(sum(int(r_inf[s]["stop"].sum()) for s in SIDES))}
        log("[t659] %s %s S_inf against t653's kernel: %s (%s), stops %d (%.0f s)" % (sym, era, "IDENTICAL" if ok else "DIFFERENT", why,
                                                                                   C["identity"]["stops"], time.time() - ts))
        del r_inf
    arr = {"hour_s": np.asarray(tp["hour_s"], dtype=np.int64)}
    for arm in LEG_ARMS:
        leg = T.toy_leg(tp, runs[arm])
        full = R.money_of(leg, years)
        jm = money_window(leg, ja, jb)
        st = arm_stats(tp, runs[arm], ja, jb)
        C["arms"][arm] = {"money_full": full, "money": jm, "stats": st}
        if arm != "control":
            dv = R.first_divergence(tp, runs["control"], runs[arm])
            C["arms"][arm]["divergence"] = dv
            C["arms"][arm]["word"] = R.word(C["arms"]["control"]["money"], jm)
            C["arms"][arm]["half"] = R.half_moved(C["arms"]["control"]["money"], jm)
        for k_, v in arrays_of(tp, runs[arm]).items():
            arr["%s|%s" % (arm, k_)] = v
        log("[t659] %s %s %-7s judged %s..%s income %.0f floor %.0f yearly %s worst year %s orders %d baskets %d stops %d (sum %.0f, min %s) "
            "worst basket %s" % (sym, era, arm, JUDGE[era][0], JUDGE[era][1], jm["income"], jm["floor"], _f(jm["yearly"]), _f(jm["worst_year"], 0),
                                 st["orders"], st["baskets"], st["stops"], st["stop_sum"], _f(st["stop_min"], 2), _f(st["worst_basket"], 0)))
    C["seconds"] = time.time() - t0
    os.makedirs(CACHE, exist_ok=True)
    np.savez_compressed(arr_path(sym, era), **arr)
    with io.open(cell_path(sym, era), "w", encoding="utf-8") as f:
        json.dump(C, f, ensure_ascii=False, indent=1, default=str)
    log("[t659] %s %s done in %.0f s" % (sym, era, C["seconds"]))
    del tp, runs
    return C


def run_cells(syms, eras, log=print, mini=False) -> None:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    for sym in syms:
        for era in [e for e in ERAS if e in eras]:
            cell(sym, era, views, log=log, mini=mini)


def load_cells(syms=LIVE, eras=ERAS) -> dict:
    out = {}
    for sym in syms:
        for era in eras:
            c = load_cell(sym, era)
            if c is not None:
                out[(sym, era)] = c
    return out


# ----------------------------------------------------------------------------- the goal: accounts of D, restarts (T-635), the guard
def life(leg: dict, D: float, f: float | None = None) -> dict:
    """One account of D on the leg: the piggy machine (mode tp, lab stop-out) as T-635's one_life; with f, the guard closes everything at the
    first hour whose equity (the machine's own track) is <= (1 - f) x D, the account keeps that equity (the loss is D - equity)."""
    import t268_mutual_aid as M
    tr = []
    r = M.withdrawal_machine({"X": leg}, capital=D, mode="tp", track=tr)
    if f is not None:
        lim = (1.0 - f) * D
        for e, eq, _bal, cash in tr:
            if eq <= lim:
                return {"cash": cash, "dead": None, "guard": e, "eq": eq, "trades": sum(1 for c in leg["cycles"] if c[0] <= e)}
    dead = r["dead_at"]
    return {"cash": r["cash"], "dead": dead, "guard": None, "eq": tr[-1][1] if tr else D,
            "trades": sum(1 for c in leg["cycles"] if dead is None or c[0] <= dead)}


def account_path(As: list, s: int, b: int, D: float, f: float | None = None, first: dict | None = None) -> dict:
    """Accounts in sequence from s to b (T-635 path): a stop-out or a guard close at hour d restarts a fresh D at d + 1 hour on the run with
    every basket opened before the restart removed."""
    import t635_kelly_restart as K
    R0, lives, cut = s, [], False
    while True:
        leg = first if (first is not None and R0 == s) else K.fresh_leg(As, R0, b)
        if not leg["hours"]:
            break
        L = life(leg, D, f)
        lives.append(L)
        end = L["dead"] if L["dead"] is not None else L["guard"]
        if end is None:
            break
        if len(lives) >= K.MAX_DEATHS:
            cut = True
            break
        R0 = end + HOUR
    deaths = sum(1 for L in lives if L["dead"] is not None)
    guards = sum(1 for L in lives if L["guard"] is not None)
    gloss = sum(D - L["eq"] for L in lives if L["guard"] is not None)
    cash = sum(L["cash"] for L in lives)
    last_alive = bool(lives) and lives[-1]["dead"] is None and lives[-1]["guard"] is None
    end_liq = (lives[-1]["eq"] - D) if last_alive else 0.0
    net = cash - D * deaths - gloss + end_liq
    return {"deaths": deaths, "guards": guards, "guard_loss": gloss, "cash": cash, "end": end_liq, "net": net, "years": (b - s) / YEAR,
            "trades": sum(L["trades"] for L in lives), "cut": cut, "lives": len(lives)}


def yearly_starts(a_s: int, b_s: int) -> list:
    out, s = [], float(a_s)
    while s + YEAR <= b_s + 1:
        out.append(int(s))
        s += HALF
    return out


def success(p: dict, D: float, target: float = TARGET) -> bool:
    return p["deaths"] == 0 and p["net"] >= target * D


def goal_unit(units: dict, D: float, a_s: int, b_s: int, log=print, name: str = "") -> dict:
    """units = {arm: (As, f)}; per arm the yearly-window paths and the T-635 multi-year paths, all on the same D."""
    import t635_kelly_restart as K
    ys = yearly_starts(a_s, b_s)
    ms = K.starts(a_s, b_s)
    out = {"D": D, "ystarts": ys, "mstarts": ms, "arms": {}}
    firsts = {}
    for arm, (As, f) in units.items():
        key = id(As)
        yp, mp = [], []
        for s in ys:
            fk = (key, s, s + int(YEAR))
            if fk not in firsts:
                firsts[fk] = K.fresh_leg(As, s, s + int(YEAR))
            yp.append(account_path(As, s, s + int(YEAR), D, f, first=firsts[fk]))
        for s in ms:
            fk = (key, s, b_s)
            if fk not in firsts:
                firsts[fk] = K.fresh_leg(As, s, b_s)
            mp.append(account_path(As, s, b_s, D, f, first=firsts[fk]))
        out["arms"][arm] = {"yearly": [{k: v for k, v in p.items()} for p in yp], "multi": mp}
        if D > 0 and yp:
            log("[t659] goal %s %-7s D %.0f: P(goal 10%%) %.2f over %d yearly starts, stop-out years %d, guard closes %d; T-635 g %s over %d starts" % (
                name, arm, D, sum(success(p, D) for p in yp) / len(yp), len(yp), sum(1 for p in yp if p["deaths"]), sum(p["guards"] for p in yp),
                _f(float(np.mean([p["net"] / (p["years"] * D) for p in mp])) if mp else None), len(mp)))
    for fk in list(firsts):
        del firsts[fk]
    return out


def goal_summary(G: dict) -> dict:
    """Per arm: P at each target, stop-out share, guard closes, median and worst net / D, paired against the control start by start, T-635 g."""
    D = G["D"]
    out = {}
    cy = G["arms"]["control"]["yearly"] if "control" in G["arms"] else None
    for arm, d in G["arms"].items():
        yp, mp = d["yearly"], d["multi"]
        n = len(yp)
        row = {"n": n, "D": D}
        for t in TARGETS:
            row["p%02d" % int(round(100 * t))] = (sum(success(p, D, t) for p in yp) / n) if n and D > 0 else None
        row["p_death"] = (sum(1 for p in yp if p["deaths"]) / n) if n else None
        row["guards"] = sum(p["guards"] for p in yp)
        nets = [p["net"] / D for p in yp] if D > 0 else []
        row["net_med"] = float(np.median(nets)) if nets else None
        row["net_min"] = min(nets) if nets else None
        row["trades"] = float(np.mean([p["trades"] for p in yp])) if yp else None
        if cy is not None and arm != "control" and D > 0:
            w = l_ = t_ = 0
            for pa, pc in zip(yp, cy):
                sa, sc = success(pa, D), success(pc, D)
                if sa and not sc:
                    w += 1
                elif sc and not sa:
                    l_ += 1
                else:
                    t_ += 1
            row["paired"] = (w, l_, t_)
            row["net_better"] = sum(1 for pa, pc in zip(yp, cy) if pa["net"] > pc["net"] + 1e-9)
        g = [p["net"] / (p["years"] * D) for p in mp] if D > 0 else []
        row["g"] = float(np.mean(g)) if g else None
        row["deaths_yr"] = float(np.mean([p["deaths"] / p["years"] for p in mp])) if mp else None
        row["guards_yr"] = float(np.mean([p["guards"] / p["years"] for p in mp])) if mp else None
        row["m_trades"] = float(np.mean([p["trades"] for p in mp])) if mp else None
        out[arm] = row
    return out


def compute_goal(C: dict, log=print) -> dict:
    """Legs (control and S arms, the leg's D) and the 7-leg portfolio (control, S arms, A arms on the control legs, the portfolio's D)."""
    import t508_floor_levers as F
    out = {"legs": {}, "port": {}}
    for era in ERAS:
        ja, jb = _s(JUDGE[era][0]), _s(JUDGE[era][1])
        keys = [k for k in C if k[1] == era and C[k]["valid"]]
        As = {}
        for k in keys:
            arr = load_arrays(*k)
            As[k] = {arm: restart_arrays(arr, arm, ja, jb) for arm in LEG_ARMS}
            del arr
            D = C[k]["calib"]["D"]
            G = goal_unit({arm: ([As[k][arm]], None) for arm in LEG_ARMS}, D, ja, jb, log=log, name="%s %s" % k)
            out["legs"]["%s|%s" % k] = goal_summary(G)
        if len(keys) < 2:
            continue
        # the portfolio's D: the control's joint piggy floor on the calibration window (previous era / early's first year)
        pe, ca, cb = CALIB[era]
        legs_c = []
        for sym in [k[0] for k in keys]:
            arr = load_arrays(sym, pe)
            lg = leg_from_arrays(arr, "control")
            legs_c.append(cut_leg(lg, _s(ca), _s(cb)) if era == "early" else lg)
            del arr
        Dp = R.money_of(F._joint_leg(legs_c), (_s(cb) - _s(ca)) / YEAR)["floor"]
        units = {arm: ([As[k][arm] for k in keys], None) for arm in LEG_ARMS}
        for arm in A_ARMS:
            units[arm] = (units["control"][0], F_OF[arm])
        G = goal_unit(units, Dp, ja, jb, log=log, name="PORT7 %s" % era)
        out["port"][era] = {"D": Dp, "n_legs": len(keys), "summary": goal_summary(G), "D_from": "control 7-leg joint floor on %s %s..%s" % (pe, ca, cb)}
        del As
    return out


# ----------------------------------------------------------------------------- verdicts
def judge(C: dict) -> dict:
    import leg_or_law as LL
    out = {}
    for arm in S_ARMS:
        for era in ERAS:
            eff = {}
            for (sym, e), c in C.items():
                if e != era or not c["valid"]:
                    continue
                p, a = c["arms"]["control"]["money"], c["arms"][arm]["money"]
                if p["yearly"] is None or a["yearly"] is None:
                    continue
                eff[sym] = a["yearly"] - p["yearly"]
            out[(arm, era)] = LL.judge(eff, material=MATERIAL, name="%s %s yearly" % (arm, era)) if len(eff) >= 3 else \
                {"verdict": "fewer than 3 legs (%d) - no word" % len(eff), "effects": eff}
            out[(arm, era)]["effects"] = eff
    return out


def judge_goal(Gl: dict) -> dict:
    import leg_or_law as LL
    out = {}
    for arm in S_ARMS:
        for era in ERAS:
            eff = {}
            for key, g in Gl.items():
                sym, e = key.split("|")
                if e != era or g["control"]["p10"] is None or g[arm]["p10"] is None:
                    continue
                eff[sym] = g[arm]["p10"] - g["control"]["p10"]
            out[(arm, era)] = LL.judge(eff, material=MATERIAL, name="%s %s P(goal)" % (arm, era)) if len(eff) >= 3 else \
                {"verdict": "fewer than 3 legs (%d) - no word" % len(eff), "effects": eff}
            out[(arm, era)]["effects"] = eff
    return out


def portfolio_money(C: dict) -> dict:
    import t508_floor_levers as F
    out = {}
    for era in ERAS:
        ks = [k for k in C if k[1] == era and C[k]["valid"]]
        if len(ks) < 2:
            continue
        ja, jb = _s(JUDGE[era][0]), _s(JUDGE[era][1])
        legs = {arm: [] for arm in LEG_ARMS}
        for k in ks:
            arr = load_arrays(*k)
            for arm in LEG_ARMS:
                legs[arm].append(cut_leg(leg_from_arrays(arr, arm), ja, jb))
            del arr
        row = {}
        for arm in LEG_ARMS:
            jl = F._joint_leg(legs[arm])
            m = R.money_of(jl, (jb - ja) / YEAR)
            yi = year_incomes(jl, ja, jb)
            m["worst_year"] = min(yi) if yi else None
            m["years_inc"] = yi
            m["orders"] = sum(C[k]["arms"][arm]["stats"]["orders"] for k in ks)
            m["baskets"] = sum(C[k]["arms"][arm]["stats"]["baskets"] for k in ks)
            m["stops"] = sum(C[k]["arms"][arm]["stats"]["stops"] for k in ks)
            row[arm] = m
        for arm in S_ARMS:
            row[arm]["word"] = R.word(row["control"], row[arm])
            row[arm]["half"] = R.half_moved(row["control"], row[arm])
        row["n"] = len(ks)
        out[era] = row
    return out


def rank_rows(C: dict) -> list:
    """rank_signal on the (leg, k) candidates: metric = arm yearly - control yearly; raw and centred within the leg (the k choice alone);
    selection era -> judging era for every pair, both directions."""
    import rank_signal as RS
    eff = {}
    for (sym, era), c in C.items():
        if not c["valid"]:
            continue
        p = c["arms"]["control"]["money"]["yearly"]
        for arm in S_ARMS:
            a = c["arms"][arm]["money"]["yearly"]
            if p is not None and a is not None:
                eff[(sym, era, arm)] = a - p
    rows = []
    for e1 in ERAS:
        for e2 in ERAS:
            if e1 == e2:
                continue
            legs = [s for s in LIVE if all((s, e, arm) in eff for e in (e1, e2) for arm in S_ARMS)]
            a = [eff[(s, e1, arm)] for s in legs for arm in S_ARMS]
            b = [eff[(s, e2, arm)] for s in legs for arm in S_ARMS]
            r = RS.check(a, b, name="raw %s->%s" % (e1, e2))
            r.update({"kind": "raw", "sel": e1, "jud": e2})
            rows.append(r)
            ac, bc = [], []
            for s in legs:
                ma = float(np.mean([eff[(s, e1, arm)] for arm in S_ARMS]))
                mb = float(np.mean([eff[(s, e2, arm)] for arm in S_ARMS]))
                ac += [eff[(s, e1, arm)] - ma for arm in S_ARMS]
                bc += [eff[(s, e2, arm)] - mb for arm in S_ARMS]
            r = RS.check(ac, bc, name="k-in-leg %s->%s" % (e1, e2))
            r.update({"kind": "centred", "sel": e1, "jud": e2})
            rows.append(r)
    return rows


def best_k_per_leg(C: dict) -> dict:
    """Shown ONLY where rank_signal allows the within-leg ranking in both directions of some era pair (the caller checks). rank:ok - the
    order is printed beside the pre-check and no k is named best unless the pre-check allows it."""
    out = {}
    for sym in LIVE:
        sc = {}
        for arm in S_ARMS:
            v = [C[(sym, e)]["arms"][arm]["money"]["yearly"] - C[(sym, e)]["arms"]["control"]["money"]["yearly"]
                 for e in ERAS if (sym, e) in C and C[(sym, e)]["valid"] and C[(sym, e)]["arms"][arm]["money"]["yearly"] is not None
                 and C[(sym, e)]["arms"]["control"]["money"]["yearly"] is not None]
            if v:
                sc[arm] = float(np.mean(v))
        if sc:
            out[sym] = max(sc, key=lambda a: sc[a])        # rank:ok - named only where the rank_signal pre-check above allows it
    return out


def score(PM: dict, PG: dict, J: dict, RSr: list, BK: dict) -> list:
    out = []
    # G1 per k
    parts, hits = [], []
    for arm in S_ARMS:
        if len(PM) < 3:
            parts.append("%s not scoreable (%d eras)" % (arm, len(PM)))
            continue
        c1 = all(PM[e][arm]["floor"] < 0.7 * PM[e]["control"]["floor"] for e in ERAS)
        won = [e for e in ERAS if PM[e][arm]["word"] == "won"]
        ok = c1 and bool(won)
        hits.append(ok)
        parts.append("%s %s (floor change %s percent early/mid/ours, below -30 on %s; ratio rose (word won) on %s)" % (
            arm, "HIT" if ok else "MISS", "/".join("%+.0f" % (100.0 * (PM[e][arm]["floor"] / PM[e]["control"]["floor"] - 1.0)) for e in ERAS),
            "every era" if c1 else "NOT every era", ", ".join(won) or "none"))
    st = "NOT SCOREABLE" if not hits else ("HIT" if all(hits) else ("MISS" if not any(hits) else "PARTIAL"))
    out.append(("G1", st, "; ".join(parts) + "; needed: floor below 0.7 x the control's on all 3 eras AND the ratio up on >= 1"))
    # G2
    parts, hits = [], []
    for arm in S_ARMS:
        if len(PG) < 3:
            continue
        up = [e for e in ERAS if (PG[e]["summary"][arm]["p10"] or 0) > (PG[e]["summary"]["control"]["p10"] or 0)]
        hits.append(len(up) >= 2)
        parts.append("%s higher on %s" % (arm, ", ".join(up) or "no era"))
    st = "NOT SCOREABLE" if not hits else ("HIT" if any(hits) else "MISS")
    out.append(("G2", st, "P(goal 10%%) of the portfolio vs control: %s; needed one k higher on >= 2 of 3 eras (an 'exists' over 3 k is a "
                "selection; 3 candidates cannot be pre-checked by rank_signal, so no k is named best from it)" % "; ".join(parts)))
    # G3
    ws = {(a, e): J[(a, e)]["verdict"] for a in S_ARMS for e in ERAS if (a, e) in J}
    npair = sum(1 for w in ws.values() if w.startswith("СВОЙСТВО ПАРЫ"))
    c1 = npair >= 5
    pairs_ok = []
    cen = {(r["sel"], r["jud"]): r for r in RSr if r["kind"] == "centred"}
    for e1 in ERAS:
        for e2 in ERAS:
            if e1 < e2 and cen.get((e1, e2), {}).get("allowed") and cen.get((e2, e1), {}).get("allowed"):
                pairs_ok.append("%s<->%s" % (e1, e2))
    differ = len(set(BK.values())) >= 2
    if len(ws) < 9:
        st = "NOT SCOREABLE"
    elif not c1:
        st = "MISS"
    elif not pairs_ok:
        st = "PARTIAL"
    else:
        st = "HIT" if differ else "MISS"
    out.append(("G3", st, "СВОЙСТВО ПАРЫ on %d of %d (k, era) yearly words (needed >= 5); the within-leg k ranking allowed in both directions on: %s; "
                "%s" % (npair, len(ws), ", ".join(pairs_ok) or "no era pair (the ranking rule forbids naming a per-leg stop)",
                        ("per-leg best k: " + ", ".join("%s %s" % kv for kv in sorted(BK.items()))) if pairs_ok else "no per-leg k is named")))
    # G4
    parts, hits = [], []
    for arm in A_ARMS:
        if len(PG) < 3:
            continue
        wins = []
        for e in ERAS:
            sm = PG[e]["summary"]
            vals = [sm[a]["p10"] for a in S_ARMS + (arm,)]
            key = "p10" if len(set(vals)) > 1 else "g"
            av = sm[arm][key] if sm[arm][key] is not None else -1e9
            if all(av > (sm[s][key] if sm[s][key] is not None else -1e9) for s in S_ARMS):
                wins.append("%s (%s)" % (e, key))
        hits.append(len(wins) >= 2)
        vs = ", ".join("%s P %s vs control %s, g %s vs %s" % (e, _p(PG[e]["summary"][arm]["p10"]), _p(PG[e]["summary"]["control"]["p10"]),
                                                            _f(PG[e]["summary"][arm]["g"]), _f(PG[e]["summary"]["control"]["g"])) for e in ERAS)
        parts.append("%s beats every S arm on %s (against NO guard: %s)" % (arm, ", ".join(wins) or "no era", vs))
    st = "NOT SCOREABLE" if not hits else ("HIT" if all(hits) else ("MISS" if not any(hits) else "PARTIAL"))
    out.append(("G4", st, "; ".join(parts) + "; the comparison is P(goal 10%) on the same D, g (T-635) where all those arms tie on P; needed >= 2 of 3 eras"))
    return out


# ----------------------------------------------------------------------------- rendering
def _key(kv):
    return (LIVE.index(kv[0][0]), ERAS.index(kv[0][1]))


def _p(x):
    return "-" if x is None else "%.2f" % x


def vt_rows(c: dict) -> list:
    rows = []
    d1 = c["judged"][1]
    for arm in LEG_ARMS:
        a = c["arms"][arm]
        m = a["money"]
        cyc = [{"profit": m["closed"], "closed": True, "close_time": d1}, {"profit": m["terminal"], "closed": False, "open_time": ""}]
        rows.append((arm, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": a["stats"]["orders"],
                           "cycles": a["stats"]["baskets"]}, cyc))
    return rows


def mini_lines(c) -> list:
    if c is None:
        return ["(the mini-run cell is not in the cache)"]
    out = []
    ck = c["check"]
    out.append("control check: engine document income %.0f / floor %.0f / cycles %d, control %.0f / %.0f / %d; exact baskets %d of %d, "
               "max profit difference %.2f -> %s" % (ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["toy"]["income"],
                                                     ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"], ck["exact"]["dmax"],
                                                     "judged" if c["valid"] else "NOT JUDGED"))
    idt = c.get("identity")
    if idt:
        out.append("S_inf (the patched kernel with the stop off) against t653's own kernel on the whole tape: %s (%s), stops %d" % (
            "BIT-IDENTICAL" if idt["ok"] else "DIFFERENT", idt["why"], idt["stops"]))
    cal = c["calib"]
    out.append("calibration (%s): average take income per basket %.4f over %d baskets; thr %s; deposit D %.0f" % (
        cal["from"], cal["take"], cal["n_take"], ", ".join("%s %.2f" % kv for kv in cal["thr"].items()), cal["D"]))
    for arm in S_ARMS:
        st = c["arms"][arm]["stats"]
        dv = c["arms"][arm].get("divergence")
        thr = cal["thr"][arm]
        out.append("%s: stops fired %d in the judged window (booked %.0f, per stop %s..%s against thr -%.2f), orders %d vs control %d, first "
                   "divergence %s (control %s, arm %s)" % (arm, st["stops"], st["stop_sum"], _f(st["stop_min"], 2), _f(st["stop_max"], 2), thr,
                                                           st["orders"], c["arms"]["control"]["stats"]["orders"], dv["at"] if dv else "NONE",
                                                           tuple(dv["control"]) if dv and dv["control"] else "-", tuple(dv["arm"]) if dv and dv["arm"] else "-"))
    s20 = c["arms"]["S20"]["stats"]
    fired = bool(idt and idt["ok"] and s20["stops"] > 0 and s20["stop_max"] is not None and s20["stop_max"] <= -0.9 * cal["thr"]["S20"])
    out.append("JUDGED: control reproduces the document, the stop-off kernel is t653's bit for bit, S20 fires and every stopped basket booked a "
               "loss of at least 0.9 x thr: %s" % ("yes" if fired and c["valid"] else "NO"))
    return out


ARMS_TEXT = [
    "control: t653 S5 as built (t653.pair_run, not edited) - adaptive H1 rows, ADX 30/25, vol / spread gates, market-closed windows,",
    "  the op_stop gap ladder; ours = the interleaved walk. Pinned against the engine document on every cell.",
    "S20 / S50 / S100: t653's kernel SOURCE + one branch: a side whose engine floating (no swap, no commission) is <= -thr closes at",
    "  that tick's bid / ask, booked as a take (commission per deal, swap per rollover), pendings deleted; refused in the market-closed",
    "  windows; same-tick reopen allowed; the invalid-stops forced close keeps precedence. thr = k x the leg's average take income per",
    "  basket (mean booked profit of the control's closed baskets with profit > 0, both sides), measured on the PREVIOUS era (mid <- early,",
    "  ours <- mid) or, for early, on its own first year 2010-05-20..2011-05-20 - early is judged on 2011-05-20..2014-12-01 only.",
    "A50 / A70: the account guard on the 7-leg one-account portfolio (control legs): close everything at the first hour whose piggy-machine",
    "  equity is <= (1 - f) x D, then the T-635 restart (a fresh D one hour later; the run with the baskets opened before it removed).",
    "D (the same for every arm of a unit): the control's piggy floor of the leg / of the 7-leg joint account on the calibration window.",
    "GOAL: success of a yearly window = net >= 10 percent of D and no stop-out in the year (net = withdrawn - D x stop-outs - guard losses",
    "  + end equity - D; restarts inside the year as T-635); starts at the judged start and every half year while a full year remains.",
]

CAVEATS = [
    "DEBT T-663: the account guard reads the HOURLY equity (the hour's last tick, the piggy machine's own path); a tick-level guard over",
    "  7 legs on one account needs a joint 7-tape kernel, which does not exist - the guard's loss per close can be larger, and its fires",
    "  fewer, than a tick guard's.",
    "DEBT T-663: after a stop-out or a guard close the restart is T-635's ESTIMATE (a side rejoins at its next natural opening, up to one",
    "  basket lifetime late), not a kernel re-run from the close tick.",
    "ГРАНИЦА КОРПУСА: the yearly windows overlap by half (6 / 13 / 7 starts) - about 3.5 / 7 / 4 independent years per era; one tape",
    "  per leg-era; the same 7 legs share dates and currencies, so the portfolio is ONE path per era.",
    "MODEL RULE (not a limit of the corpus, reader C3): a stop-out loses the whole D in every arm (T-635's main model) while a guard close loses D - equity; the residual",
    "  equity at a stop-out is not returned - this is the operator's model, not a run that could change.",
]


def render(C: dict, GL: dict | None, stamp: str = "") -> str:
    import verdict_table as VT
    import leg_or_law as LL
    J = judge(C)
    PM = portfolio_money(C)
    PG = (GL or {}).get("port", {})
    Gl = (GL or {}).get("legs", {})
    JG = judge_goal(Gl) if Gl else {}
    RSr = rank_rows(C)
    BK = best_k_per_leg(C)
    S = score(PM, PG, J, RSr, BK)
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t659_capped_risk.py --report, %s (by date); imports scripts/t653_toy_fidelity.py (not edited): sources," % stamp)
    A("  tape_inputs, build_rows, side_geo, pair_run (the control), toy_leg, real_row, exact_match, gaps; the stop arms run t653._pair_py's")
    A("  own source with one inserted branch (inspect + exact replacement, compiled by numba); reuses scripts/t640_replica.py (money_of:")
    A("  t508 measure, piggy floor t354 piggy_capital on t268 withdrawal_machine mode tp; word / half_moved; first_divergence; identical);")
    A("  scripts/t635_kelly_restart.py (fresh_leg, starts, MAX_DEATHS) for the restart model; scripts/leg_or_law.py, scripts/rank_signal.py,")
    A("  scripts/verdict_table.py; cells logs/t659/cell_*.json + arr_*.npz, goal logs/t659/goal.json. Run LOCALLY in one process: the farm")
    A("  python3 (and the setka / transcriber / voice-bench venvs) has no numba, and the ours tapes of EURCAD / EURUSD are not on the farm.")
    A("T-659: THE ACCOUNT GOAL WITH BOUGHT, CAPPED RISK - per-basket money stop (S) and account-level guard (A) on the faithful replica,")
    A("  7 legs x 3 eras and the 7-leg one-account portfolio. A lab question: nothing goes live. Tie band %.2f x |control yearly|, material %.2f." % (TIE, MATERIAL))
    A("  eras: early judged 2011-05-20..2014-12-01 (its first year calibrates), mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15.")
    A("")
    A("1. THE ARMS AS RUN (fixed before any number; choices stated)")
    for line in ARMS_TEXT:
        A("  " + line)
    A("")
    A("2. CONTROL REPRODUCTION (control = t653's kernel against the engine document over the FULL era window: exact = same side, open")
    A("   second, close second, levels; gaps = |control - document| / |document|)")
    A("leg     era   | doc income   floor cycles orders | control income   floor cycles | exact baskets          dmax | gaps i/f/c        | judged")
    for (sym, era), c in sorted(C.items(), key=_key):
        ck = c["check"]
        A("%-7s %-5s | %10.0f %7.0f %6d %6d | %14.0f %7.0f %6d | %5d of %5d (%.4f) %5.2f | %.3f %.3f %.3f | %s" % (
            sym, era, ck["doc"]["income"], ck["doc"]["floor"], ck["doc"]["cycles"], ck["doc"]["orders"], ck["toy"]["income"],
            ck["toy"]["floor"], ck["toy"]["baskets"], ck["exact"]["hit"], ck["exact"]["n"], ck["exact"]["share"] or 0.0, ck["exact"]["dmax"],
            ck["gap"]["income"], ck["gap"]["floor"], ck["gap"]["cycles"], "yes" if c["valid"] else "NO"))
    nv = sum(1 for c in C.values() if c["valid"])
    A("  judged = income, floor and cycles within 0.1 percent of the document: %d of %d cells." % (nv, len(C)))
    A("")
    mc = load_cell(*MINI)
    mpath = os.path.join(CACHE, "mini_cell.json")
    if os.path.exists(mpath):
        with io.open(mpath, encoding="utf-8") as f:
            mc = json.load(f)
    A("3. THE JUDGED MINI-RUN (%s %s, run first, BEFORE the full run; its own cell file logs/t659/mini_cell.json)" % MINI)
    for line in mini_lines(mc):
        A("  " + line)
    A("")
    A("4. CALIBRATION PER LEG-ERA (the average take income per basket and the deposit come from the window named; never the judged one)")
    A("leg     era   | from                                 | take/bk  n_take |   thr S20   thr S50  thr S100 |   D leg")
    for (sym, era), c in sorted(C.items(), key=_key):
        cal = c["calib"]
        A("%-7s %-5s | %-36s | %7.3f %7d | %9.2f %9.2f %9.2f | %7.0f" % (sym, era, cal["from"][:36], cal["take"], cal["n_take"], cal["thr"]["S20"],
                                                                     cal["thr"]["S50"], cal["thr"]["S100"], cal["D"]))
    A("")
    A("5. THE VERDICT TABLE PER LEG-ERA (paired: arm vs control on the SAME replica, tape and JUDGED window; income = liquidation, floor =")
    A("   piggy, yearly = income / years / floor; orders = orders closed (trades), bk = closed baskets, stops = closed by the money stop; wy =")
    A("   worst full year's liquidation income; d = arm minus control (percent of a positive base); word = t640_own_take.word; half = the")
    A("   half that moved more, relative)")
    A("leg     era   | control income   floor yearly     wy orders    bk | arm   yearly d income      d floor         wy orders  stops word  half")
    for (sym, era), c in sorted(C.items(), key=_key):
        p = c["arms"]["control"]
        pm = p["money"]
        first = True
        for arm in S_ARMS:
            a = c["arms"][arm]
            m = a["money"]
            head = ("%-7s %-5s | %14.0f %7.0f %6s %6s %6d %5d" % (sym, era, pm["income"], pm["floor"], _f(pm["yearly"]), _f(pm["worst_year"], 0),
                                                                p["stats"]["orders"], p["stats"]["baskets"])) if first else " " * 63
            A("%s | %-4s %7s %-12s %-14s %6s %6d %6d %-5s %-6s%s" % (head, arm, _f(m["yearly"]), _d(m["income"] - pm["income"], pm["income"]),
                                                               _d(m["floor"] - pm["floor"], pm["floor"]), _f(m["worst_year"], 0), a["stats"]["orders"],
                                                               a["stats"]["stops"], a["word"], a["half"], "" if c["valid"] else "  (NOT JUDGED)"))
            first = False
    A("")
    A("   paired count (judged cells): won / lost / tie / split")
    for arm in S_ARMS:
        parts = []
        for era in ERAS + ("all",):
            ws = [c["arms"][arm]["word"] for (s, e), c in C.items() if c["valid"] and (era == "all" or e == era)]
            parts.append("%s %d/%d/%d/%d" % (era, ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split")))
        A("   %-5s %s" % (arm, "; ".join(parts)))
    A("   which half moved (judged cells, all eras): " + "; ".join(
        "%s floor %d income %d" % (arm, sum(1 for c in C.values() if c["valid"] and c["arms"][arm]["half"] == "floor"),
                                   sum(1 for c in C.values() if c["valid"] and c["arms"][arm]["half"] == "income")) for arm in S_ARMS))
    A("")
    A("6. PER-LEG WORD (scripts/leg_or_law.judge on the judged cells; effect = arm yearly minus control yearly)")
    rows = [j for j in J.values() if "n_legs" in j]
    if rows:
        A(LL.render(rows))
    for k, j in J.items():
        if "n_legs" not in j:
            A("  %s %s: %s" % (k[0], k[1], j["verdict"]))
    A("  effects per leg (arm yearly - control yearly):")
    for (arm, era), j in J.items():
        A("  %-5s %-5s %s" % (arm, era, "  ".join("%s %+.3f" % (s, v) for s, v in sorted(j["effects"].items()))))
    if JG:
        A("  the same question on the goal (effect = P(goal 10%) arm - control per leg; reference):")
        rows = [j for j in JG.values() if "n_legs" in j]
        if rows:
            A(LL.render(rows))
    A("")
    A("7. THE GOAL PER LEG (yearly windows of a fresh account of D = the leg's calibration floor; P = share of windows with net >= 10 percent")
    A("   of D and no stop-out; die = share of windows with a stop-out; med / min = median and worst net / D; paired = won/lost/tied windows")
    A("   against the control's same window; g = T-635 growth per year from the half-year starts)")
    A("leg     era        D  n | arm      P10  P05  P20  die   med    min  paired   g      | trades/yr-window")
    for key in sorted(Gl, key=lambda k: (LIVE.index(k.split("|")[0]), ERAS.index(k.split("|")[1]))):
        sym, era = key.split("|")
        g = Gl[key]
        first = True
        for arm in LEG_ARMS:
            r = g[arm]
            head = ("%-7s %-5s %7.0f %2d" % (sym, era, r["D"], r["n"])) if first else " " * 26
            A("%s | %-7s %4s %4s %4s %4s %6s %6s %-8s %6s | %s" % (head, arm, _p(r["p10"]), _p(r["p05"]), _p(r["p20"]), _p(r["p_death"]),
                                                                _f(r["net_med"], 2), _f(r["net_min"], 2), "%d/%d/%d" % r["paired"] if "paired" in r else "-",
                                                                _f(r["g"], 3), _f(r["trades"], 0)))
            first = False
    A("")
    A("8. THE 7-LEG PORTFOLIO ON ONE ACCOUNT, LIQUIDATION VIEW (t508 _joint_leg of the judged legs; S arms against the control)")
    A("era   | arm     | income   floor yearly  worst year | orders baskets  stops | d income   d floor  word  half")
    for era, row in PM.items():
        for arm in LEG_ARMS:
            m = row[arm]
            ex = "" if arm == "control" else "| %+9.0f %+9.0f %-5s %s" % (m["income"] - row["control"]["income"], m["floor"] - row["control"]["floor"],
                                                                         m["word"], m["half"])
            A("%-5s | %-7s | %7.0f %7.0f %6s %11s | %6d %7d %6d %s" % (era, arm, m["income"], m["floor"], _f(m["yearly"]), _f(m["worst_year"], 0),
                                                                     m["orders"], m["baskets"], m["stops"], ex))
        A("      yearly incomes (control): %s" % ", ".join("%.0f" % x for x in row["control"]["years_inc"]))
    A("")
    A("9. THE 7-LEG PORTFOLIO, THE GOAL (the same D for every arm; yearly windows and T-635 starts as in section 7; A arms = the guard on")
    A("   the control legs; guards = guard closes summed over the yearly windows; g / deaths / guards per year = T-635 starts)")
    A("era   D        n | arm      P10  P05  P20  die  guards   med    min  paired  net>ctl | g       dth/yr grd/yr | trades/yr-window")
    for era, pg in PG.items():
        first = True
        for arm in PORT_ARMS:
            r = pg["summary"][arm]
            head = ("%-5s %8.0f %2d" % (era, pg["D"], r["n"])) if first else " " * 17
            A("%s | %-7s %4s %4s %4s %4s %6d %6s %6s %-7s %7s | %7s %6s %6s | %s" % (
                head, arm, _p(r["p10"]), _p(r["p05"]), _p(r["p20"]), _p(r["p_death"]), r["guards"], _f(r["net_med"], 2), _f(r["net_min"], 2),
                "%d/%d/%d" % r["paired"] if "paired" in r else "-", str(r.get("net_better", "-")), _f(r["g"], 3), _f(r["deaths_yr"], 2),
                _f(r["guards_yr"], 2), _f(r["trades"], 0)))
            first = False
        A("      D from: %s" % pg["D_from"])
    A("")
    A("10. RANK_SIGNAL BEFORE ANY 'BEST k' (candidates (leg, k); raw = arm yearly - control yearly; k-in-leg = the same centred within the")
    A("    leg, i.e. the choice of k alone; selection era -> judging era; allowed = rho > 0.4 AND drift/spread < 1.0)")
    A("set                    n    rho   spread    drift  ratio  verdict")
    for r in RSr:
        A("%-20s %4d %+6.3f %8.4f %8.4f %6s  %s" % (r["name"], r.get("n", 0), r.get("rho", 0.0), r.get("spread", 0.0), r.get("drift", 0.0),
                                                 _f(r.get("ratio"), 2), r["verdict"]))
    A("   the portfolio has 3 candidates of k and 2 of f: rank_signal needs at least 4 - no best k or f of the portfolio is named.")
    A("")
    A("11. PREDICTIONS (docs/tasks.yaml T-659 predict_1104, written 04.11.2026 20:52 before any number; scoring rules fixed in the script")
    A("    before the run)")
    pd_ = {p[0]: p for p in PRED}
    for cid, st, why in S:
        A("  %s p=%.2f %s: %s -> %s" % (cid, pd_[cid][1], st, pd_[cid][2], why))
    A("")
    A("12. CAVEATS (each named by kind)")
    for line in CAVEATS:
        A("  " + line)
    A("")
    A("13. READING")
    rp = os.path.join(CACHE, "reading.txt")
    if os.path.exists(rp):
        with io.open(rp, encoding="utf-8") as f:
            for x in f:
                if x.strip():
                    A("  " + x.rstrip("\n"))
    else:
        A("  (not written yet)")
    A("")
    A("14. THE ONE TABLE PER LEG-ERA (scripts/verdict_table.py on the judged window; control = the replica; its words need a win under BOTH")
    A("   extremes of the cut). Cost book: the replica pays what the engine document paid - fills at bid / ask of the tape, commission")
    A("   0.001 percent per deal, spec swap per order per rollover (Thursday x3); the header line below is the helper's own")
    for (sym, era), c in sorted(C.items(), key=_key):
        A("")
        A("## %s %s%s" % (sym, era, "" if c["valid"] else " (NOT JUDGED: the control check failed)"))
        A(VT.render(vt_rows(c), date_to=c["judged"][1], deposit=1e12, title="%s %s, judged %s..%s" % (sym, era, c["judged"][0], c["judged"][1])).rstrip())
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    import t508_floor_levers as F
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    point = 1e-5
    cfg = {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 0, "grid_level_base_buy": 6, "grid_level2_start_base_buy": 0,
           "grid_level2_add_pips_base_buy": 0, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0, "grid_stop_base_buy": 0,
           "take_proffit_base_pips_buy": 10, "take_proffit_level1_base_buy": 0, "take_proffit_level1_corr_base_buy": 0,
           "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 0, "take_proffit_level3_base_buy": 0,
           "take_proffit_level3_fix_pips_base_buy": 0, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0,
           "multi_lots_level2_start_base_buy": 0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level3_base_buy": 0,
           "multi_lots_level3_corr_base_buy": 0.0, "mult4_base_buy": 0, "mult4_add_base_buy": 0.0, "mult_stop_base_buy": 0,
           "max_lot_base_buy": 3.0, "max_open_orders_base_buy": 15, "lots_base_buy": 0.01}
    cfg.update({k.replace("_buy", "_sell"): v for k, v in list(cfg.items())})

    def mk(bid, ask, t0=10 ** 18, dt_ns=3600 * 10 ** 9):
        bid = np.array(bid, dtype=float)
        ask = np.array(ask, dtype=float)
        tn = t0 + np.arange(bid.size, dtype=np.int64) * dt_ns
        hours = tn // (3600 * 10 ** 9)
        uh, hid_ = np.unique(hours, return_inverse=True)
        return {"tn": tn, "bid": bid, "ask": ask, "rng": T._m1_range(tn, bid, point), "spr": np.rint((ask - bid) / point).astype(np.int64),
                "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid_.astype(np.int64), "H": int(uh.size), "N": int(bid.size),
                "point": point, "digits": 5, "t_end": int(tn[-1]) + 1, "hour_s": uh * 3600}

    def geo_for(side, rows):
        steps = {10} | set(int(x) for x in rows["step"][rows["ofo"] == 1])
        takes = {10} | set(int(x) for x in rows["take"][rows["ofo"] == 1])
        mis = {2001} | set(int(x) for x in rows["mi"][rows["ofo"] == 1])
        g = T.geometry(cfg, side, steps, takes, mis, 2.0)
        g.update({"buy": side == "long", "C": 100000.0, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001,
                  "swR": np.zeros(0, dtype=np.int64), "swC": np.zeros(1), "swpts": 0.0})
        return g

    def one(tp, side, rows, flags, thr, nb=True):
        return stop_run(tp, {side: geo_for(side, rows)}, {side: rows}, flags, thr, use_numba=nb)[side]

    # 1. the patch: four anchors, each once; with the stop off the kernel is t653's bit for bit (python and numba, both walks, the ladder)
    src = inspect.getsource(T._pair_py)
    check(all(src.count(o) == 1 for o, _n in _PATCHES) and "stopped = True" in STOP_SRC and "sflag[s, m] = 1" in STOP_SRC,
          "patch: every anchor occurs once in t653._pair_py and the stop branch is in the compiled source")
    r_nt = {"at": np.array([2, 6]), "ofo": np.array([1, 1]), "step": np.array([12, 10]), "take": np.array([8, 10]), "mi": np.array([500, 2001]),
            "n_rows": 2, "trend_rows": 0, "vr_med": 1.0}
    xs = np.arange(400)
    wb = 1.0 + 0.004 * np.sin(xs / 7.0) + 0.0007 * np.cos(xs / 1.3) - 0.00002 * xs
    walk = mk(wb, wb + 10 * point, dt_ns=600 * 10 ** 9)
    for nb in (True, False):
        for fl_ in (dict(adaptive=1, adx=1, vol=0, closed=1, ladder=1), dict(adaptive=1, adx=1, vol=1, closed=1, ladder=1, shared=True, fallback=True)):
            geo2 = {s: geo_for(s, r_nt) for s in SIDES}
            ref = T.pair_run(walk, geo2, {s: r_nt for s in SIDES}, fl_, use_numba=nb)
            got = stop_run(walk, geo2, {s: r_nt for s in SIDES}, fl_, float("inf"), use_numba=nb)
            ok, why = R.identical(ref, got)
            check(ok and sum(int(got[s]["stop"].sum()) for s in SIDES) == 0 and sum(int(ref[s]["close"].size) for s in SIDES) > 5,
                  "stop off = t653.pair_run bit for bit (numba=%s, %s; %d closed baskets): %s" % (
                      nb, "interleaved" if fl_.get("shared") else "per-side", sum(int(ref[s]["close"].size) for s in SIDES), why))

    # 2. a hand-computed buy stop: knees at 1.0001 (0.01), 0.9986 (0.02), 0.9971 (0.03 = the cap); floating at bid 0.9965 -9.6, at 0.9960 -12.6
    rows0 = {"at": np.zeros(0, dtype=np.int64), "ofo": np.zeros(0, dtype=np.int64), "step": np.zeros(0, dtype=np.int64),
             "take": np.zeros(0, dtype=np.int64), "mi": np.zeros(0, dtype=np.int64), "n_rows": 0, "trend_rows": 0, "vr_med": None}
    bb = [1.0000, 0.9985, 0.9970, 0.9965, 0.9960, 1.0000, 1.0000]
    tpb = mk(bb, [x + 10 * point for x in bb])
    nf = dict(adaptive=0, adx=0, vol=0, closed=0)
    for nb in (True, False):
        c0 = one(tpb, "long", rows0, nf, float("inf"), nb)
        s10 = one(tpb, "long", rows0, nf, 10.0, nb)
        s13 = one(tpb, "long", rows0, nf, 13.0, nb)
        check(c0["close"].tolist() == [5] and c0["levels"].tolist() == [4] and not c0["stop"].any(),
              "control: no stop, knee 4 at tick 4 (the arm's stop comes BEFORE the add on the same tick), the take at tick 5 (numba=%s; "
              "closes %s levels %s)" % (nb, c0["close"].tolist(), c0["levels"].tolist()))
        exp = 1e5 * (0.9960 * 0.06 - (0.01 * 1.0001 + 0.02 * 0.9986 + 0.03 * 0.9971)) - 0.06 - 0.06
        check(s10["close"].tolist() == [4, 5] and s10["open"].tolist() == [0, 4] and s10["stop"].tolist() == [True, False]
              and s10["levels"].tolist() == [3, 1] and abs(s10["profit"][0] - exp) < 1e-6,
              "thr 10: the stop at tick 4 (floating -12.6; -9.6 at tick 3 does not fire), booked %.4f = %.4f by hand (commission 0.06 in + "
              "0.06 out), the same-tick reopen at tick 4 and its take at tick 5 (numba=%s)" % (s10["profit"][0], exp, nb))
        check(s13["close"].tolist() == [5] and not s13["stop"].any(), "thr 13: -12.6 never reaches it, the run is the control (numba=%s)" % nb)
    # market-closed window: the trigger tick at 23:55 is refused, the floating recovers at 23:56, the take after the window
    t0c = (10 ** 18 // (86400 * 10 ** 9)) * 86400 * 10 ** 9 + (23 * 60 + 51) * 60 * 10 ** 9
    bc = [1.0000, 0.9985, 0.9970, 0.9965, 0.9960] + [0.9990] * 10 + [1.0000]      # one tick a minute: 23:51 .. 00:06
    tpc = mk(bc, [x + 10 * point for x in bc], t0=t0c, dt_ns=60 * 10 ** 9)
    sc_ = one(tpc, "long", rows0, dict(nf, closed=1), 10.0)
    so_ = one(tpc, "long", rows0, nf, 10.0)
    check(tpc["mod"][4] == 1435 and tpc["mod"][15] == 6 and not sc_["stop"].any() and sc_["close"].tolist() == [15]
          and so_["stop"].tolist()[:1] == [True] and so_["close"].tolist()[:1] == [4],
          "the stop is refused in the market-closed window (23:55; the floating recovers, the take at 00:06); with closed=0 the same "
          "tape stops at tick 4 (closes %s / %s)" % (sc_["close"].tolist(), so_["close"].tolist()))
    # the sell mirror
    tps = mk([2.0 - (x + 10 * point) for x in bb], [2.0 - x for x in bb])
    ss = one(tps, "short", rows0, nf, 10.0)
    check(ss["close"].tolist()[:1] == [4] and ss["stop"].tolist()[:1] == [True] and abs(ss["profit"][0] - exp) < 0.02,
          "sell mirror: the stop at tick 4, booked %.4f (commission at the mirrored prices)" % ss["profit"][0])

    # 3. money windows and calibration
    leg = {"hours": [(0, 0.0, 1.0), (3600, -5.0, 1.0), (int(YEAR), -2.0, 1.0), (int(YEAR) + 3600, 0.0, 1.0)],
           "cycles": [(3600, 4.0), (int(YEAR) + 3600, 7.0)], "fl0": 0.0}
    cl = cut_leg(leg, int(YEAR), int(2 * YEAR))
    check(cl["fl0"] == -5.0 and cl["carried"] and len(cl["hours"]) == 2 and cl["cycles"] == [(int(YEAR) + 3600, 7.0)],
          "cut leg: the floating carried in at the cut, hours and cycles inside")
    check(year_incomes(leg, 0, int(2 * YEAR)) == [4.0 - 5.0, 7.0 + 0.0 + 5.0], "year incomes: closed + end floating - start floating per full year")
    rr = {"long": {"close": np.array([0, 2, 3]), "profit": np.array([2.0, -50.0, 4.0])}, "short": {"close": np.array([1]), "profit": np.array([6.0])}}
    tpm = {"tn": np.array([0, 10, 20, 30], dtype=np.int64) * 10 ** 9}
    check(take_mean(tpm, rr, 0, 25) == (4.0, 2) and take_mean(tpm, rr, 0, 40) == (4.0, 3),
          "average take income: the mean of the positive closed baskets in the window, sides pooled")

    # 4. the guard and the restart (T-635 masked leg)
    H = 3600
    A0 = {"ep": [0, H, 2 * H, 3 * H, 4 * H, 5 * H], "car": {"long": [-0.0, -20.0, -55.0, -10.0, 0.0, 0.0], "short": [0.0] * 6},
          "mc": {"long": [1.0] * 6, "short": [0.0] * 6}, "bask": {"long": [(0, 4 * H, 5.0, 3)], "short": []}, "a": 0, "b": 6 * H}
    pc = account_path([A0], 0, 6 * H, 100.0, None)
    pg = account_path([A0], 0, 6 * H, 100.0, 0.5)
    pg7 = account_path([A0], 0, 6 * H, 100.0, 0.7)
    check(pc["deaths"] == 0 and pc["guards"] == 0 and abs(pc["net"] - 5.0) < 1e-9 and pc["lives"] == 1,
          "no guard: the basket closes +5, net +5 (net %.2f)" % pc["net"])
    check(pg["guards"] == 1 and pg["deaths"] == 0 and abs(pg["guard_loss"] - 55.0) < 1e-9 and abs(pg["net"] + 55.0) < 1e-9 and pg["lives"] == 2,
          "guard f=0.5: equity 45 at hour 2 closes everything (loss 55), the restart at hour 3 has no basket opened after it: net -55 (%.2f)" % pg["net"])
    check(pg7["guards"] == 0 and abs(pg7["net"] - 5.0) < 1e-9, "guard f=0.7: equity never reaches 30, the control's net")
    pd_ = account_path([A0], 0, 6 * H, 30.0, None)
    check(pd_["deaths"] == 1 and abs(pd_["net"] - (-30.0)) < 1e-9, "a stop-out loses the whole D (T-635 main model): D 30, net -30 (%.2f)" % pd_["net"])
    check(yearly_starts(0, int(2 * YEAR)) == [0, int(HALF), int(2 * HALF)] and success({"deaths": 0, "net": 10.0}, 100.0)
          and not success({"deaths": 1, "net": 50.0}, 100.0) and not success({"deaths": 0, "net": 9.99}, 100.0),
          "yearly starts every half year while a full year remains; success = net >= 10 percent of D and no stop-out")
    sm = goal_summary({"D": 100.0, "arms": {"control": {"yearly": [{"deaths": 0, "net": 5.0, "guards": 0, "trades": 3, "years": 1.0}] * 2,
                                                        "multi": [{"deaths": 0, "net": 20.0, "guards": 0, "trades": 9, "years": 2.0}]},
                                            "S20": {"yearly": [{"deaths": 0, "net": 15.0, "guards": 0, "trades": 3, "years": 1.0},
                                                               {"deaths": 0, "net": 1.0, "guards": 0, "trades": 3, "years": 1.0}],
                                                    "multi": [{"deaths": 0, "net": 30.0, "guards": 0, "trades": 9, "years": 2.0}]}}})
    check(sm["control"]["p10"] == 0.0 and sm["S20"]["p10"] == 0.5 and sm["S20"]["paired"] == (1, 0, 1) and abs(sm["S20"]["g"] - 0.15) < 1e-12,
          "goal summary: P, the paired windows, the T-635 g")

    # 5. arrays -> toy leg and restart arrays
    tpa = mk([1.0, 1.0, 1.0, 1.0], [1.0001] * 4)
    runs = {"short": {"fl": np.array([0.004, -1.006, 0.0, 0.0]), "mg": np.zeros(4), "open": np.array([0]), "close": np.array([2]),
                      "levels": np.array([2]), "profit": np.array([3.5]), "ctr": {"opens": 2}, "stop": np.array([True])},
            "long": {"fl": np.zeros(4), "mg": np.zeros(4), "open": np.zeros(0, dtype=np.int64), "close": np.zeros(0, dtype=np.int64),
                     "levels": np.zeros(0, dtype=np.int64), "profit": np.zeros(0), "ctr": {"opens": 0}}}
    runs["short"]["fl"][3] = -0.5
    arr = {"hour_s": tpa["hour_s"]}
    for k_, v in arrays_of(tpa, runs).items():
        arr["x|" + k_] = v
    lg = leg_from_arrays(arr, "x")
    tl = T.toy_leg(tpa, runs)
    check(lg["hours"] == tl["hours"] and lg["cycles"] == tl["cycles"], "the saved arrays rebuild t653.toy_leg exactly")
    ra = restart_arrays(arr, "x", 0, 10 ** 10)
    check(ra["bask"]["short"][0][1] == int(tpa["hour_s"][2]) and ra["bask"]["short"][-1] == (int(tpa["hour_s"][3]), None, 0.0, 0),
          "restart arrays: closes at the close hour, the trailing open basket from the first non-zero floating after the last close")

    # 6. the scoring, both ways, on constructed results
    def pm(fl_c, fl_s, word):
        r = {"control": {"floor": fl_c, "yearly": 0.2}}
        for a in S_ARMS:
            r[a] = {"floor": fl_s, "word": word, "yearly": 0.3}
        return r

    def pgs(pc_, ps, pa, g=0.0):
        sm_ = {"control": {"p10": pc_, "g": g}}
        for a in S_ARMS:
            sm_[a] = {"p10": ps, "g": g}
        for a in A_ARMS:
            sm_[a] = {"p10": pa, "g": g}
        return {"summary": sm_}
    Jh = {(a, e): {"verdict": "СВОЙСТВО ПАРЫ"} for a in S_ARMS for e in ERAS}
    RSh = [{"kind": "centred", "sel": e1, "jud": e2, "allowed": True} for e1 in ERAS for e2 in ERAS if e1 != e2]
    sc1 = dict((a, s) for a, s, _ in score({e: pm(100.0, 50.0, "won") for e in ERAS}, {e: pgs(0.2, 0.5, 0.8) for e in ERAS}, Jh, RSh,
                                           {"AUDCAD": "S20", "EURCAD": "S100"}))
    check(sc1 == {"G1": "HIT", "G2": "HIT", "G3": "HIT", "G4": "HIT"}, "score: all four hit on a constructed result (%s)" % sc1)
    Jm = {(a, e): {"verdict": "НИЧЕГО"} for a in S_ARMS for e in ERAS}
    sc2 = dict((a, s) for a, s, _ in score({e: pm(100.0, 90.0, "lost") for e in ERAS}, {e: pgs(0.5, 0.2, 0.1) for e in ERAS}, Jm, RSh, {}))
    check(sc2 == {"G1": "MISS", "G2": "MISS", "G3": "MISS", "G4": "MISS"}, "score: all four miss on the reverse (%s)" % sc2)
    sc3 = dict((a, s) for a, s, _ in score({e: pm(100.0, 50.0, "won") for e in ERAS}, {e: pgs(0.0, 0.0, 0.0, g=0.1) for e in ERAS}, Jh,
                                           [dict(r, allowed=False) for r in RSh], {"AUDCAD": "S20"}))
    check(sc3["G3"] == "PARTIAL" and sc3["G2"] == "MISS" and sc3["G4"] == "MISS",
          "score: the ranking rule forbids a per-leg k -> G3 PARTIAL; all P equal -> G4 judged on g (equal -> not better) (%s)" % sc3)
    del F
    print("self-test: %d failures" % len(fails))
    return 1 if fails else 0


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mini", action="store_true", help="the judged mini-run: %s %s" % MINI)
    ap.add_argument("--run", action="store_true", help="run the cells (--symbols, --eras) into logs/t659/")
    ap.add_argument("--goal", action="store_true", help="the restart-model goal metrics into logs/t659/goal.json")
    ap.add_argument("--report", action="store_true", help="render the cached cells and goal")
    ap.add_argument("--symbols")
    ap.add_argument("--eras")
    ap.add_argument("--write")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        os.makedirs(CACHE, exist_ok=True)
        c = cell(MINI[0], MINI[1], None, mini=True)
        with io.open(os.path.join(CACHE, "mini_cell.json"), "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=1, default=str)
        print("\n".join(mini_lines(c)))
        return 0
    syms = tuple(a.symbols.split(",")) if a.symbols else LIVE
    eras = tuple(a.eras.split(",")) if a.eras else ERAS
    if a.run:
        run_cells(syms, eras)
        return 0
    if a.goal:
        C = load_cells(syms, eras)
        GL = compute_goal(C)
        with io.open(os.path.join(CACHE, "goal.json"), "w", encoding="utf-8") as f:
            json.dump(GL, f, ensure_ascii=False, indent=1, default=str)
        print("[t659] wrote logs/t659/goal.json")
        return 0
    if a.report:
        C = load_cells(syms, eras)
        gp = os.path.join(CACHE, "goal.json")
        GL = None
        if os.path.exists(gp):
            with io.open(gp, encoding="utf-8") as f:
                GL = json.load(f)
            for era, pg in GL.get("port", {}).items():
                for r in pg["summary"].values():
                    if "paired" in r:
                        r["paired"] = tuple(r["paired"])
            for g in GL.get("legs", {}).values():
                for r in g.values():
                    if "paired" in r:
                        r["paired"] = tuple(r["paired"])
        txt = render(C, GL, stamp=R._stamp())
        print(txt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt)
            print("[t659] wrote %s" % a.write)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
