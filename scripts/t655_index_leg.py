# -*- coding: utf-8 -*-
"""T-655: US500 AS AN 8TH LEG OF THE FX PORTFOLIO - the 7 FX legs (real engine documents) plus ONE index leg (the 7 transplanted US500
configs of T-654 at 1/7 of their lots each, a fixed rule, nothing selected) on ONE account, against the 7 FX legs alone.

THE QUESTION (T-655 why): the FX 7-leg portfolio diversifies its floors (joint 0.56 of their sum), the index portfolio does not (0.97,
every index floor binds on 2020-03-23). Does ONE index leg raise the portfolio's yearly income / joint piggy floor - i.e. is the index
crash hour a different hour from the FX portfolio's worst hour?

INPUTS (zero engine beyond the existing documents):
  FX LEGS   logs/t614_farm_pool/t629/<SYM>_noop_2015-01-20_2022-05-01.farm.json.gz (the T-629 mid controls, both sides as they run), read by
            the t508 view rules: scripts/t629_side_burden.window_leg (t508_floor_levers._leg: carried floating and margin of a closed hour,
            the cycle booked at the START of its close hour, T-651) on the window, the margin as the documents carry it (the two sides
            added, the lab view BOOK=None). The shorter window 2015-01-20..2020-07-01 is the same document CUT (the run started on the window
            start, so the cut carries nothing in; the terminal floating is the 2020-06-30 23:00 mark).
  INDEX     the T-654 replica (scripts/t654_index_replica.py on the imported t653 machine, never edited): tape, H1 bars, k and M of each
            config from the T-654 window cache logs/t654/win_2015-01-20_2022-05-01/study.json, the long side only (buy-only, the side that
            T-654 judged; the sides are independent: shared=False). Swap mode 5 added after the run (t654.side_series, verified there
            against the machine's own swap to the cent) and ACCRUED into the floating (the T-654 main convention), long rate -8.6 or -6.0,
            7/wk (Thursday x3) and 5/wk as the bound. Margin lots x contract x price(open) / 20 (t654.arm_leg at 1:20). The shorter window
            cuts the mid run at 2020-07-01: the T-654 reader proved the path to 2020-07-01 identical to a run on the cut tape (7 of 7).
  LOT RULE  1/7 of each config's lots. In the machine one FX lot = M index lots and the card's ladder is rounded at 0.01 FX lot, so the
            machine at M/7 is linear BY CONSTRUCTION up to the cent rounding of commissions (checked: --mini runs one config at M/7). The
            broker is not: Robo .US500Cash volume step 0.01 index lot (docs/reports/T578_robo_symbols.json), and at 1/7 the first knee is
            0.047..0.15 index lots. THE BROKER-STEP RUN: the machine in INDEX lots (M = 1, contract 1), the card's first lot =
            round_half_away(lots_base x M / 7, 2) - a volume the broker accepts -, the ladder rounded by the machine at 0.01 = the volume
            step. If it departs from 1/7 of the full run by more than LIN_TOL on any config, the broker-step runs are the index leg.
  MONEY     the piggy rule: t508_floor_levers._row_of (liquidation income, t354_short_ladder.piggy_capital on t268_mutual_aid.
            withdrawal_machine mode tp, stop-out 50), one account = t508._joint_leg (union of hours, a leg carries its last floating and
            margin over an hour it has no row for, margins add). The binding hour = the hour the same machine dies at capital
            floor - max(0.6, 2.1e-5 x floor) (dead_at, as t654.floor_date but to the hour).

    python -X utf8 scripts/t655_index_leg.py --self-test
    python -X utf8 scripts/t655_index_leg.py --mini      # judged mini-run: EURUSD full (must reproduce T-654 to the unit), M/7, broker step
    python -X utf8 scripts/t655_index_leg.py --run       # the 7 configs x (full, broker step) -> logs/t655/cfg_<SYM>.npz
    python -X utf8 scripts/t655_index_leg.py --report --now "<date>" --write docs/reports/T655_index_leg.txt

table:ok - the run-result tables go through scripts/verdict_table.py (control = the FX 7-leg portfolio on the same window); the compact
  summary carries yearly income / floor with both halves (income, floor) and trades beside it, stated as a summary of those tables.
rank:ok - nothing is selected: all 7 transplanted configs enter the index leg at the same fixed weight; the 7 FX legs are the live legs.
leg:ok - the object of the lever is ONE account (the portfolio); there is no per-leg arm to judge. The 7 FX legs and the 7 index configs are
  printed per leg as reference, with the floor date of each.
money:ok - every floor is t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine (mode tp) via t508._row_of; the binding hour
  re-runs the same machine just under the floor; the swap accrual adds a cost to the floating before the machine sees it.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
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

import t654_index_replica as X          # noqa: E402
import t653_toy_fidelity as T           # noqa: E402

LEGS = X.LEGS
CACHE = os.path.join(ROOT, "logs", "t655")
T654_CACHE = os.path.join(ROOT, "logs", "t654", "win_2015-01-20_2022-05-01")
FX_DOC = os.path.join(ROOT, "logs", "t614_farm_pool", "t629", "%s_noop_2015-01-20_2022-05-01.farm.json.gz")
MID = ("2015-01-20", "2022-05-01")
WINDOWS = (("mid", MID[0], MID[1]), ("short", "2015-01-20", "2020-07-01"))
VARIANTS = (("7wk-8.6", "7/wk", -8.6), ("7wk-6.0", "7/wk", -6.0), ("5wk-8.6", "5/wk", -8.6), ("5wk-6.0", "5/wk", -6.0))
MAIN_V = "7wk-8.6"
WEIGHT = 1.0 / 7.0
LOT_RULES = ("broker", "m7", "ideal")    # broker-step index lots / the machine at M/7 / 1/7 of the full run
LOT_NAME = {"broker": "broker-step lots (index lots, first lot rounded to 0.01)", "m7": "the machine at M/7 (ladder in FX lots)",
            "ideal": "1/7 of the full-lot run (linear by assumption)"}
LEV = 20
STOP_OUT = 50.0
VOLUME_STEP = 0.01                       # Robo .US500Cash volume_step / volume_min (T578_robo_symbols.json)
LIN_TOL = 0.01                           # 1 percent of income, floor or the hourly curve's scale = "linear within rounding"
TIE = 0.02                               # the t508 / t638 / t654 tie band (2 percent of |7-leg yearly|)
CRASH_MONTHS = ("2020-02", "2020-03", "2020-04")
YEAR = 365.25 * 86400.0
MINI_SYM = "EURUSD"
T654_EURUSD = {"income": 7111.0, "floor": 9819.0, "yearly": 0.0995}   # T-654 / its reader, EURUSD buy 1:20 7/wk acc (T654_mid_reader_recount.txt s.2)
PRED = [("E1", 0.50, "8-leg yearly income / joint floor on 2015-01-20..2022-05-01 beats the FX 7-leg 0.050 by more than the tie band"),
        ("E2", 0.65, "the FX 7-leg joint floor's binding hour is NOT in 2020-02..2020-04, so the index leg adds less than its own floor"),
        ("E3", 0.60, "the same holds at a long swap of -6.0, more strongly (income up, floor flat)"),
        ("E4", 0.55, "on the shorter window 2015-01-20..2020-07-01 the 8th leg loses")]


def _ep(day: str) -> int:
    return int(dt.datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=dt.timezone.utc).timestamp())


def _hour(e) -> str | None:
    return None if e is None else dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d %H:00")


def _f(x, nd=3):
    return "-" if x is None or (isinstance(x, float) and x != x) else "%.*f" % (nd, x)


def rha(x: float, d: int = 2) -> float:
    """Round half away from zero (the lot rounding of the engine / t653._rha)."""
    m = 10 ** d
    return math.copysign(math.floor(abs(x) * m + 0.5) / m, x)


def broker_base(lots_base_fx: float, M: float, w: float = WEIGHT) -> float:
    """The first lot in INDEX lots at weight w as a volume the broker accepts (a multiple of the volume step, at least one step)."""
    return max(VOLUME_STEP, rha(lots_base_fx * M * w / VOLUME_STEP, 0) * VOLUME_STEP)


def rescale_tape(tp: dict, M_new: float) -> dict:
    """The t654 machine tape with the lot multiplier M replaced (M enters only the contract C, the swap rate and C_static; the tick arrays
    are shared, not copied)."""
    f = M_new / tp["M"]
    conv = {s: {"C": tp["conv"][s]["C"] * f, "rate": tp["conv"][s]["rate"] * f} for s in tp["conv"]}
    return dict(tp, conv=conv, spec=dict(tp["spec"], C_static=tp["spec"]["C_static"] * f), M=M_new)


def run_long(tp: dict, bars, cfg: dict, rows=None):
    """The long side alone on the t653 machine with the T-654 stage flags; rows (H1) reused when given."""
    if rows is None:
        rows = T.build_rows(bars, tp["tn"], cfg, "long", True, True)
    geo = T.side_geo(tp, cfg, "long", rows)
    return T.pair_run(tp, {"long": geo}, {"long": rows}, X.flags_final())["long"], rows


def legs_of_run(tp: dict, run: dict) -> dict:
    """{variant: buy leg at 1:20 with the mode-5 swap of the variant accrued} plus the run's own facts."""
    out = {}
    for name, bound, pct in VARIANTS:
        ser = {"long": X.side_series(tp, run, "long", bound, pct=pct)}
        lg = X.arm_leg(tp, ser, "buy", LEV)
        out[name] = lg
    return out


def leg_arrays(lg: dict) -> tuple:
    return np.asarray(lg["hours"], dtype=np.float64).reshape(-1, 3), np.asarray(lg["cycles"], dtype=np.float64).reshape(-1, 2)


def leg_from_arrays(h: np.ndarray, c: np.ndarray, w: float = 1.0) -> dict:
    return {"hours": [(int(a), float(b) * w, float(m) * w) for a, b, m in h], "cycles": [(int(a), float(p) * w) for a, p in c],
            "fl0": 0.0, "carried": False}


def cut_leg(lg: dict, b: int) -> dict:
    return {"hours": [x for x in lg["hours"] if x[0] < b], "cycles": [x for x in lg["cycles"] if x[0] < b], "fl0": lg.get("fl0", 0.0),
            "carried": lg.get("carried", False)}


def joint(legs: list) -> dict:
    import t508_floor_levers as F
    return F._joint_leg(legs)


def money(lg: dict, years: float) -> dict:
    """liquidation income, piggy floor, yearly, trades, closed, terminal and the binding hour (t508._row_of on the t268 machine)."""
    import t508_floor_levers as F
    import t268_mutual_aid as MA
    r = F._row_of(lg, years)
    closed = sum(p for _t, p in lg["cycles"])
    term = lg["hours"][-1][1] if lg["hours"] else 0.0
    fl = r["floor"]
    at = None
    if fl and fl != float("inf"):
        d = MA.withdrawal_machine({"X": lg}, capital=max(0.0, fl - max(0.6, 2.1e-5 * fl)), mode="tp", stop_out_pct=STOP_OUT)
        at = d.get("dead_at")
    return {"income": r["income"], "floor": fl, "yearly": r["yearly"], "trades": r["trades"], "closed": closed, "terminal": term,
            "bind": int(at) if at is not None else None}


def linearity(full: dict, part: dict, w: float = WEIGHT) -> dict:
    """part against w x full on the same window: income and floor ratios, the largest hourly floating gap over w x max|floating|,
    baskets of both. 'linear' when all three gaps are within LIN_TOL and the basket count is the same."""
    hf, cf = leg_arrays(full)
    hp, cp = leg_arrays(part)
    years = 1.0
    mf, mp = money(full, years), money(part, years)
    n = min(len(hf), len(hp))
    same_grid = len(hf) == len(hp) and bool(np.array_equal(hf[:n, 0], hp[:n, 0]))
    scale = w * float(np.max(np.abs(hf[:, 1]))) if len(hf) else 0.0
    gap = float(np.max(np.abs(hp[:n, 1] - w * hf[:n, 1]))) / scale if (scale > 0 and same_grid) else float("nan")
    mgap = float(np.max(np.abs(hp[:n, 2] - w * hf[:n, 2]))) / (w * float(np.max(hf[:, 2]))) if (same_grid and np.max(hf[:, 2]) > 0) else float("nan")
    ri = mp["income"] / (w * mf["income"]) if mf["income"] else float("nan")
    rf = mp["floor"] / (w * mf["floor"]) if mf["floor"] else float("nan")
    ok = (abs(ri - 1) <= LIN_TOL and abs(rf - 1) <= LIN_TOL and gap == gap and gap <= LIN_TOL and len(cf) == len(cp))
    return {"income_ratio": ri, "floor_ratio": rf, "curve_gap": gap, "margin_gap": mgap, "baskets": [len(cf), len(cp)], "same_grid": same_grid,
            "linear": bool(ok), "full": mf, "part": mp}


# ----------------------------------------------------------------------------- the runs
def _study():
    with io.open(os.path.join(T654_CACHE, "study.json"), encoding="utf-8") as f:
        return json.load(f)


def _save_cell(sym: str, legs: dict, facts: dict, path=None):
    os.makedirs(CACHE, exist_ok=True)
    arr = {}
    for lot, lv in legs.items():
        for v, lg in lv.items():
            h, c = leg_arrays(lg)
            arr["%s|%s|h" % (lot, v)] = h
            arr["%s|%s|c" % (lot, v)] = c
    p = path or os.path.join(CACHE, "cfg_%s.npz" % sym)
    np.savez_compressed(p, **arr)
    with io.open(p[:-4] + ".json", "w", encoding="utf-8") as f:
        json.dump(facts, f, ensure_ascii=False, indent=1, default=str)


def load_cell(sym: str, path=None) -> tuple:
    p = path or os.path.join(CACHE, "cfg_%s.npz" % sym)
    z = np.load(p)
    legs = {}
    for key in z.files:
        lot, v, kind = key.split("|")
        legs.setdefault(lot, {}).setdefault(v, {})[kind] = z[key]
    with io.open(p[:-4] + ".json", encoding="utf-8") as f:
        facts = json.load(f)
    return {lot: {v: leg_from_arrays(d["h"], d["c"]) for v, d in lv.items()} for lot, lv in legs.items()}, facts


def run_cells(syms=LEGS, m7: tuple = (), log=print, path_of=None) -> dict:
    """For each config: the full-lot run (must equal T-654), the broker-step run at 1/7 (index lots, rounded first lot), and for the
    configs in m7 the literal machine run at M/7. One process, one tape in memory."""
    ST = _study()
    a_ns, b_ns = X._ns(MID[0]), X._ns(MID[1])
    tape = X.read_tape(a_ns - X.WARM_S * 10 ** 9, b_ns, log=log)
    bars = X.h1_bars(tape["tn"], tape["bid"])
    out = {}
    for sym in syms:
        t0 = time.time()
        cell = ST["cells"][sym]
        k, M = float(cell["k"]), float(cell["M"])
        cfg = T.sources(sym, "mid")["cfg"]
        tp = X.machine_tape(tape, a_ns, b_ns, k, M)
        r_full, rows = run_long(tp, bars, cfg)
        legs = {"full": legs_of_run(tp, r_full)}
        base_fx = float(cfg["lots_base_buy"])
        bb = broker_base(base_fx, M)
        cfg_b = dict(cfg, lots_base_buy=bb, lots_base_sell=broker_base(float(cfg["lots_base_sell"]), M))
        tp1 = rescale_tape(tp, 1.0)
        r_b, _ = run_long(tp1, bars, cfg_b, rows)
        legs["broker"] = legs_of_run(tp1, r_b)
        facts = {"sym": sym, "k": k, "M": M, "lots_base_fx": base_fx, "ideal_first_idx": base_fx * M * WEIGHT, "broker_first_idx": bb,
                 "broker_weight": bb / (base_fx * M), "ticks": int(tp["N"]),
                 "baskets": {"full": int(r_full["close"].size), "broker": int(r_b["close"].size)},
                 "kmax": {"full": int(r_full["levels"].max()) if r_full["levels"].size else 0, "broker": int(r_b["levels"].max()) if r_b["levels"].size else 0}}
        if sym in m7:
            tp7 = rescale_tape(tp, M * WEIGHT)
            r7, _ = run_long(tp7, bars, cfg, rows)
            legs["m7"] = legs_of_run(tp7, r7)
            facts["baskets"]["m7"] = int(r7["close"].size)
            facts["m7_same_path"] = bool(np.array_equal(r7["close"], r_full["close"]) and np.array_equal(r7["levels"], r_full["levels"]))
            del tp7
        facts["run_s"] = time.time() - t0
        _save_cell(sym, legs, facts, path=(path_of(sym) if path_of else None))
        out[sym] = (legs, facts)
        log("[t655] %s: k %.3f M %.2f, first lot ideal %.4f broker %.2f index lots (weight 1/%.2f), baskets full %d broker %d%s, %.0f s" % (
            sym, k, M, base_fx * M * WEIGHT, bb, 1.0 / facts["broker_weight"], facts["baskets"]["full"], facts["baskets"]["broker"],
            (", M/7 %d same path %s" % (facts["baskets"]["m7"], facts["m7_same_path"])) if "m7" in legs else "", facts["run_s"]))
        del tp, tp1
    return out


def mini(log=print) -> int:
    """Judged mini-run: EURUSD on the whole mid window - full lots (must reproduce T-654 EURUSD buy 1:20 7/wk: income 7111, floor 9819),
    the literal M/7 run (must be 1/7 of the full one within LIN_TOL) and the broker-step run (the number that can only appear when the
    rounded first lot is in the machine: its first-knee ratio)."""
    p = os.path.join(CACHE, "mini_%s.npz" % MINI_SYM)
    run_cells((MINI_SYM,), m7=(MINI_SYM,), log=log, path_of=lambda s: p)
    legs, facts = load_cell(MINI_SYM, path=p)
    years = (_ep(MID[1]) - _ep(MID[0])) / YEAR
    mf = money(legs["full"][MAIN_V], years)
    rep = abs(mf["income"] - T654_EURUSD["income"]) <= 1.0 and abs(mf["floor"] - T654_EURUSD["floor"]) <= 1.0
    l7 = linearity(legs["full"][MAIN_V], legs["m7"][MAIN_V])
    lb = linearity(legs["full"][MAIN_V], legs["broker"][MAIN_V])
    log("[t655 mini] full: income %.0f floor %.0f yearly %.4f (T-654: 7111 / 9819 / 0.0995) -> %s" % (
        mf["income"], mf["floor"], mf["yearly"], "REPRODUCED" if rep else "NOT REPRODUCED"))
    log("[t655 mini] M/7: income x%.4f floor x%.4f curve gap %.5f baskets %s same path %s -> %s" % (
        l7["income_ratio"], l7["floor_ratio"], l7["curve_gap"], l7["baskets"], facts.get("m7_same_path"), "linear" if l7["linear"] else "NOT linear"))
    log("[t655 mini] broker step (first lot %.2f vs ideal %.4f): income x%.4f floor x%.4f curve gap %.5f baskets %s -> %s" % (
        facts["broker_first_idx"], facts["ideal_first_idx"], lb["income_ratio"], lb["floor_ratio"], lb["curve_gap"], lb["baskets"],
        "linear" if lb["linear"] else "NOT linear"))
    return 0 if rep else 1


# ----------------------------------------------------------------------------- the money of the portfolio
def fx_legs(a: int, b: int) -> dict:
    import t629_side_burden as B
    out = {}
    for s in LEGS:
        with gzip.open(FX_DOC % s, "rt", encoding="utf-8") as f:
            doc = json.load(f)
        win = [dt.datetime.fromtimestamp(a, dt.timezone.utc).strftime("%Y-%m-%d"), dt.datetime.fromtimestamp(b, dt.timezone.utc).strftime("%Y-%m-%d")]
        out[s] = B.window_leg(dict(doc, window=win))
    return out


def index_leg(cells: dict, lot: str, v: str, b: int) -> tuple:
    """(the index leg = the 7 configs on one account at the lot rule `lot`, the per-config legs) cut to b. 'ideal' = 1/7 of the full
    run, 'broker' = the broker-step run as it is, 'full' = the 7 full configs (the T-654 index portfolio)."""
    per = {}
    for s, (legs, _facts) in cells.items():
        if lot == "ideal":
            lg = legs["full"][v]
            lg = {"hours": [(e, f * WEIGHT, m * WEIGHT) for e, f, m in lg["hours"]], "cycles": [(e, p * WEIGHT) for e, p in lg["cycles"]],
                  "fl0": 0.0, "carried": False}
        else:
            lg = legs[lot][v]
        per[s] = cut_leg(lg, b)
    return joint([per[s] for s in LEGS]), per


def word(x: float, ref: float) -> str:
    if x is None or ref is None:
        return "-"
    band = TIE * abs(ref)
    return "won" if x > ref + band else ("lost" if x < ref - band else "tie")


def in_crash(e) -> bool:
    return e is not None and _hour(e)[:7] in CRASH_MONTHS


def compute(cells: dict, main_lot: str) -> dict:
    R = {"main_lot": main_lot, "win": {}}
    for wn, wa, wb in WINDOWS:
        a, b = _ep(wa), _ep(wb)
        years = (b - a) / YEAR
        fx = fx_legs(a, b)
        fx_rows = {s: money(fx[s], years) for s in LEGS}
        J7 = joint([fx[s] for s in LEGS])
        m7 = money(J7, years)
        W = {"years": years, "fx": fx_rows, "fx7": m7, "fx_floor_sum": sum(r["floor"] for r in fx_rows.values()), "v": {}}
        for v, _bd, _pc in VARIANTS:
            V = {}
            for lot in LOT_RULES:
                IL, per = index_leg(cells, lot, v, b)
                mi = money(IL, years)
                m8 = money(joint([fx[s] for s in LEGS] + [IL]), years)
                d = {"index": mi, "p8": m8, "word": word(m8["yearly"], m7["yearly"]),
                     "added_floor": m8["floor"] - m7["floor"], "added_income": m8["income"] - m7["income"]}
                if v == MAIN_V:
                    d["per"] = {s: money(per[s], years) for s in LEGS}
                V[lot] = d
            # the 7 full configs on one account (the T-654 index portfolio, the reader's 0.032 at mid 7/wk -8.6)
            IF, _ = index_leg(cells, "full", v, b)
            V["full_port"] = money(IF, years)
            W["v"][v] = V
        R["win"][wn] = W
    return R


def score(R: dict) -> list:
    L = R["main_lot"]
    mid, sh = R["win"]["mid"], R["win"]["short"]
    out = []
    a = mid["v"][MAIN_V][L]
    y7, y8 = mid["fx7"]["yearly"], a["p8"]["yearly"]
    out.append(("E1", y8 > y7 * (1 + TIE), "8-leg %.4f vs 7-leg %.4f (tie band +-%.4f): %s" % (y8, y7, TIE * abs(y7), a["word"])))
    bind7 = mid["fx7"]["bind"]
    e2a = not in_crash(bind7)
    e2b = a["added_floor"] < a["index"]["floor"]
    out.append(("E2", e2a, "FX 7-leg binding hour %s (%s 2020-02..04); the index leg adds %.0f to the joint floor against its own floor %.0f (%s)" % (
        _hour(bind7), "NOT in" if e2a else "IN", a["added_floor"], a["index"]["floor"], "less" if e2b else "NOT less")))
    b6 = mid["v"]["7wk-6.0"][L]
    m86 = y8 - y7
    m60 = b6["p8"]["yearly"] - y7
    e3 = (b6["p8"]["yearly"] > y7 * (1 + TIE)) and m60 > m86
    out.append(("E3", e3, "at -6.0: 8-leg %.4f vs 7-leg %.4f (%s), margin %+.4f vs %+.4f at -8.6; 8-leg income %.0f -> %.0f, floor %.0f -> %.0f" % (
        b6["p8"]["yearly"], y7, b6["word"], m60, m86, a["p8"]["income"], b6["p8"]["income"], a["p8"]["floor"], b6["p8"]["floor"])))
    c = sh["v"][MAIN_V][L]
    e4 = c["p8"]["yearly"] < sh["fx7"]["yearly"] * (1 - TIE) if sh["fx7"]["yearly"] > 0 else c["word"] == "lost"
    out.append(("E4", e4, "2015-01-20..2020-07-01: 8-leg %.4f vs 7-leg %.4f: %s" % (c["p8"]["yearly"], sh["fx7"]["yearly"], c["word"])))
    return out


def verdict_tables(R: dict) -> list:
    import verdict_table as VT
    L = []

    def mrow(name, m, wb):
        return (name, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": m["trades"], "cycles": m["trades"]},
                [{"profit": m["closed"], "closed": True, "close_time": wb}, {"profit": m["terminal"], "closed": False, "open_time": None}])
    for wn, wa, wb in WINDOWS:
        W = R["win"][wn]
        rows = [mrow("control", W["fx7"], wb)]
        for v, _b, _p in VARIANTS:
            for lot in LOT_RULES:
                rows.append(mrow("8L %s %s" % ({"broker": "B", "m7": "M7", "ideal": "I"}[lot], v), W["v"][v][lot]["p8"], wb))
        L.append(VT.render(rows, date_to=wb, deposit=1e18, title=(
            "T-655 %s..%s: the FX 7-leg portfolio (control, one account) against 8 legs = the same 7 + ONE US500 index leg (the 7 configs at "
            "1/7; B = broker-step lots, M7 = the machine at M/7, I = ideal 1/7 of the full run), swap long rate / triple-day bound per arm, margin of the index 1:20. "
            "Costs: the FX legs as the T-629 engine documents carry them; the index leg on the replica (DEBT T-645: the broker terms of an "
            "index are assumed)." % (wa, wb))))
    return L


def render(R: dict, cells: dict, now: str = "", lin: dict | None = None, mini_txt: str = "") -> str:
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t655_index_leg.py --report (T-655), %s by date; caches logs/t655/cfg_<SYM>.npz (the replica runs of this "
      "task) and the FX engine documents logs/t614_farm_pool/t629/<SYM>_noop_2015-01-20_2022-05-01.farm.json.gz; profile: lab, Robo-like "
      "replica of US500 (DEBT T-645), FX legs Robo lab view; units USD; one process, numba 1 thread" % (now or "-"))
    A("")
    A("T-655: US500 AS AN 8TH LEG OF THE FX PORTFOLIO (one account, the 7 FX legs + the 7 US500 configs at 1/7 of their lots)")
    A("")
    A("0. RULES (the script's header carries them in full)")
    A("  FX legs: the T-629 mid documents by the t508 view (t629_side_burden.window_leg), margin as the documents carry it; the shorter")
    A("  window is the same document cut at 2020-07-01. Index: the T-654 replica (imported unedited), long side only, swap mode 5 accrued in")
    A("  the floating, margin lots x contract x price(open) / 20. Money: t508._row_of (piggy floor, t268 machine mode tp, stop-out 50), one")
    A("  account = t508._joint_leg. Binding hour = the hour the machine dies just under the floor. Tie band 2 percent of |7-leg yearly|.")
    A("")
    A("1. THE LOT RULE AND ITS LINEARITY (mid window, swap -8.6 7/wk)")
    if mini_txt:
        A(mini_txt)
    A("  config  M idx/FX lot  first lot idx: ideal broker weight | rule   income x  floor x  curve gap  baskets full/rule  word")
    for s in LEGS:
        f = cells[s][1]
        for j, lot in enumerate(("m7", "broker")):
            li = lin[s][lot]
            A("  %-7s %12s %21s %6s %6s | %-6s %8.4f %8.4f %10.4f  %6d / %-6d  %s" % (
                s if j == 0 else "", "%.2f" % f["M"] if j == 0 else "", "%.4f" % f["ideal_first_idx"] if j == 0 else "",
                "%.2f" % f["broker_first_idx"] if j == 0 else "", "1/%.2f" % (1.0 / f["broker_weight"]) if j == 0 else "", lot,
                li["income_ratio"], li["floor_ratio"], li["curve_gap"], li["baskets"][0], li["baskets"][1], "linear" if li["linear"] else "BROKEN"))
    A("  (x = the run over 1/7 of the full run; curve gap = the largest hourly floating gap over 1/7 of the largest |floating|; linear =")
    A("  income, floor and curve within %.0f percent and the same basket count.)" % (100 * LIN_TOL))
    A("  -> the index leg used for the verdict: %s" % ({"broker": "the BROKER-STEP runs (rounding breaks linearity, so all 7 configs were run at the scaled lot)",
                                                        "ideal": "1/7 of the full runs (linear within %.0f percent on 7 of 7)" % (100 * LIN_TOL)}[R["main_lot"]]))
    A("")
    A("2. THE TABLE: window x swap, 7-leg FX against 8 legs (main lot rule: %s); yearly = income / years / joint piggy floor" % R["main_lot"])
    A("  window      swap      | 7-leg: income   floor  yearly  trades  binding hour     | 8-leg: income   floor  yearly  trades  binding hour     | word  | index leg alone: income  floor  yearly  binding hour     | 8L floor - 7L floor")
    for wn, wa, wb in WINDOWS:
        W = R["win"][wn]
        m7 = W["fx7"]
        for v, _b, _p in VARIANTS:
            d = W["v"][v][R["main_lot"]]
            m8, mi = d["p8"], d["index"]
            A("  %-11s %-9s | %13.0f %7.0f %7.4f %6d  %-16s | %13.0f %7.0f %7.4f %6d  %-16s | %-5s | %22.0f %6.0f %7.4f  %-16s | %+.0f" % (
                wa[:7] + ".." + wb[:7], v, m7["income"], m7["floor"], m7["yearly"], m7["trades"], _hour(m7["bind"]), m8["income"], m8["floor"],
                m8["yearly"], m8["trades"], _hour(m8["bind"]), d["word"], mi["income"], mi["floor"], mi["yearly"], _hour(mi["bind"]), d["added_floor"]))
    A("  the other lot rules (reference):")
    for wn, wa, wb in WINDOWS:
        W = R["win"][wn]
        for v, _b, _p in VARIANTS:
            for other in [x for x in LOT_RULES if x != R["main_lot"]]:
                d = W["v"][v][other]
                A("  %-11s %-9s | %-6s 8-leg income %.0f floor %.0f yearly %.4f (%s), index leg %.0f / %.0f / %.4f, binding %s" % (
                    wa[:7] + ".." + wb[:7], v, other, d["p8"]["income"], d["p8"]["floor"], d["p8"]["yearly"], d["word"], d["index"]["income"],
                    d["index"]["floor"], d["index"]["yearly"], _hour(d["p8"]["bind"])))
    A("  the 7 FULL configs on one account (the T-654 index portfolio, reference; the reader had 0.032 at mid -8.6 7/wk):")
    for wn, wa, wb in WINDOWS:
        A("  %-11s %s" % (wa[:7] + ".." + wb[:7], "; ".join("%s %.4f (income %.0f floor %.0f)" % (v, R["win"][wn]["v"][v]["full_port"]["yearly"],
                                                         R["win"][wn]["v"][v]["full_port"]["income"], R["win"][wn]["v"][v]["full_port"]["floor"])
                                                         for v, _b, _p in VARIANTS)))
    A("")
    A("3. DECOMPOSED (main lot rule, swap -8.6 7/wk): which half moved when the index leg is added")
    for wn, wa, wb in WINDOWS:
        W = R["win"][wn]
        d = W["v"][MAIN_V][R["main_lot"]]
        A("  %s..%s: income %+.0f (%.0f -> %.0f), floor %+.0f (%.0f -> %.0f); the index leg alone: income %.0f, own floor %.0f; "
          "joint 8-leg floor = %.2f of (7-leg floor + index floor); the 7-leg joint floor = %.2f of the sum of its own floors (%.0f)" % (
              wa, wb, d["added_income"], W["fx7"]["income"], d["p8"]["income"], d["added_floor"], W["fx7"]["floor"], d["p8"]["floor"],
              d["index"]["income"], d["index"]["floor"], d["p8"]["floor"] / (W["fx7"]["floor"] + d["index"]["floor"]),
              W["fx7"]["floor"] / W["fx_floor_sum"], W["fx_floor_sum"]))
    A("")
    A("4. PER LEG (reference, mid window and 2015-01..2020-07; FX legs own; index configs at the main lot rule, -8.6 7/wk)")
    A("  leg      | mid: income   floor  yearly  trades  binding hour     | short: income   floor  yearly  trades  binding hour")
    for s in LEGS:
        r1, r2 = R["win"]["mid"]["fx"][s], R["win"]["short"]["fx"][s]
        A("  FX %-6s| %11.0f %7.0f %7.4f %6d  %-16s | %13.0f %7.0f %7.4f %6d  %-16s" % (
            s, r1["income"], r1["floor"], r1["yearly"], r1["trades"], _hour(r1["bind"]), r2["income"], r2["floor"], r2["yearly"], r2["trades"], _hour(r2["bind"])))
    for s in LEGS:
        r1, r2 = R["win"]["mid"]["v"][MAIN_V][R["main_lot"]]["per"][s], R["win"]["short"]["v"][MAIN_V][R["main_lot"]]["per"][s]
        A("  IX %-6s| %11.0f %7.0f %7.4f %6d  %-16s | %13.0f %7.0f %7.4f %6d  %-16s" % (
            s, r1["income"], r1["floor"], r1["yearly"] or 0.0, r1["trades"], _hour(r1["bind"]), r2["income"], r2["floor"], r2["yearly"] or 0.0,
            r2["trades"], _hour(r2["bind"])))
    A("")
    A("5. PREDICTIONS (docs/tasks.yaml T-655 predict_1103, written before any number)")
    for (pid, p, txt), (_pid, hit, why) in zip(PRED, score(R)):
        A("  %s p=%.2f %s" % (pid, p, txt))
        A("      -> %s: %s" % ("HIT" if hit else "MISS", why))
    A("")
    A("6. VERDICT TABLES (scripts/verdict_table.py), control = the FX 7-leg portfolio on the same window")
    L += verdict_tables(R)
    A("  Paired reading of the tables: the 'won' of section 2 is the LIQUIDATION extreme only. On the closed-income extreme the 8 legs")
    A("  lose everywhere (mid: control closed / floor 1.27 against 1.11..1.22 for the arms), so no arm wins in BOTH extremes: the index")
    A("  leg's gain at -6.0 or 5/wk rests on the end mark of the open baskets, and the verdict is 'depends on the cut', not a win.")
    A("")
    A("7. LIMITS")
    A("  DEBT T-645: the broker terms of an index (margin 1:20, commission, swap mode 5 and its triple day) are assumed, not read from a")
    A("  terminal; the replica is zero-engine. DEBT T-638: the k scale of the transplant on the mid era (in-window vol x1.75 the calibration).")
    A("  The cost book of the verdict tables ('КНИГА ИЗДЕРЖЕК НЕ НАЗВАНА' is the helper's own line, it is handed no cards): the FX legs are")
    A("  engine runs on the Dukascopy ticks with their own spread, swap 'on' and the engine commission (the documents' own fields); the")
    A("  index leg pays the requantized Dukascopy spread, the replica commission and swap mode 5 - DEBT T-645 for the index terms.")
    A("  ГРАНИЦА КОРПУСА: the lot-rule noise. Three lot rules that differ only by cent rounding move the index leg's income by up to")
    A("  +-40 percent (mid -8.6 7/wk: broker 21798, M/7 15346, ideal 15904) while its floor moves 3 percent; the replica's income on")
    A("  one path is chaotic at that level, so a word that depends on 0.005 of yearly is inside this noise.")
    A("  ГРАНИЦА КОРПУСА: one path of US500, one crash in the window (2020-03-23); all 7 index configs share it by construction; the FX")
    A("  legs and the index meet on one account in ONE history - the date coincidence of floors is a fact of this window, not a law.")
    return "\n".join(L) + "\n"


def report(now: str = "", write: str | None = None, cached: bool = False) -> int:
    cells = {s: load_cell(s) for s in LEGS}
    years = (_ep(MID[1]) - _ep(MID[0])) / YEAR
    rj = os.path.join(CACHE, "report.json")
    if cached and os.path.exists(rj):              # re-render only (the money of section 2 costs about 10 minutes of piggy bisections)
        with io.open(rj, encoding="utf-8") as f:
            J = json.load(f)
        R, lin = J["R"], J["lin"]
    else:
        lin = {s: {lot: linearity(cells[s][0]["full"][MAIN_V], cells[s][0][lot][MAIN_V]) for lot in ("m7", "broker")} for s in LEGS}
        main_lot = "ideal" if all(lin[s][lot]["linear"] for s in LEGS for lot in ("m7", "broker")) else "broker"
        R = compute(cells, main_lot)
    mt = ""
    mp = os.path.join(CACHE, "mini_%s.npz" % MINI_SYM)
    if os.path.exists(mp):
        ml, mf = load_cell(MINI_SYM, path=mp)
        full = money(ml["full"][MAIN_V], years)
        l7 = linearity(ml["full"][MAIN_V], ml["m7"][MAIN_V])
        mt = ("  mini-run (logs/t655/mini_EURUSD.npz): %s full lots income %.0f floor %.0f yearly %.4f (T-654: 7111 / 9819 / 0.0995); the LITERAL\n"
              "  machine at M/7: income x%.4f floor x%.4f curve gap %.5f, baskets %s, same path %s -> %s. WHY: the machine rounds the ladder in FX\n"
              "  lots, but every deal's commission is rounded to cents (t653_toy_fidelity.py:339) and the entry commissions enter the take\n"
              "  (t653 _tp_nb, :295); at 1/7 most commissions round to 0.00, the take moves by a tick at the boundaries and the grid path\n"
              "  forks. So neither M/7 nor the broker-step lot is linear; both are measured, the broker-step lot is the one an account can hold:" % (
                  MINI_SYM, full["income"], full["floor"], full["yearly"], l7["income_ratio"], l7["floor_ratio"], l7["curve_gap"], l7["baskets"],
                  mf.get("m7_same_path"), "linear" if l7["linear"] else "NOT linear"))
    txt = render(R, cells, now=now, lin=lin, mini_txt=mt)
    with io.open(os.path.join(CACHE, "report.json"), "w", encoding="utf-8") as f:
        json.dump({"R": R, "lin": lin}, f, ensure_ascii=False, indent=1, default=str)
    if write:
        with io.open(os.path.join(ROOT, write) if not os.path.isabs(write) else write, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        print("[t655] written %s" % write)
    else:
        sys.stdout.write(txt)
    return 0


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # the broker first lot
    check(broker_base(0.01, 32.79488) == 0.05 and broker_base(0.02, 52.229) == 0.15 and broker_base(0.01, 58.7045) == 0.08
          and broker_base(0.01, 0.5) == 0.01, "broker lot: 1/7 of the first knee rounded to the 0.01 volume step, at least one step")
    check(rha(0.125, 2) == 0.13 and rha(-0.125, 2) == -0.13 and rha(0.124999, 2) == 0.12, "rounding half away from zero")
    # the machine on a synthetic tape (the t654 self-test tape): M/7 scales money, the broker-step lot does not
    cfg = {"grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 0, "grid_level_base_buy": 6, "grid_level2_start_base_buy": 0,
           "grid_level2_add_pips_base_buy": 0, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0, "grid_stop_base_buy": 0,
           "take_proffit_base_pips_buy": 10, "take_proffit_level1_base_buy": 0, "take_proffit_level1_corr_base_buy": 0,
           "take_proffit_level2_base_buy": 0, "take_proffit_level2_corr_base_buy": 0, "take_proffit_level3_base_buy": 0,
           "take_proffit_level3_fix_pips_base_buy": 0, "mult_start_base_buy": 2, "multi_lots_factor_base_buy": 2.0,
           "multi_lots_level2_start_base_buy": 0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level3_base_buy": 0,
           "multi_lots_level3_corr_base_buy": 0.0, "mult4_base_buy": 0, "mult4_add_base_buy": 0.0, "mult_stop_base_buy": 0,
           "max_lot_base_buy": 3.0, "max_open_orders_base_buy": 15, "lots_base_buy": 0.01}
    cfg.update({k.replace("_buy", "_sell"): v for k, v in list(cfg.items())})
    k, M = 0.2, 50.0
    a = X._ns("2015-03-02")
    ts, px = [], []
    for d in range(4):
        for m in range(9 * 60, 23 * 60, 10):
            p = 2000.0
            if d >= 1 and m >= 12 * 60:
                p = 1997.9
            if d == 3 and m >= 15 * 60:
                p = 2002.1
            ts.append(a + (d * 1440 + m) * 60 * 10 ** 9)
            px.append(p)
    tape = {"tn": np.array(ts, dtype=np.int64), "bid": X.requant(np.array(px)), "ask": X.requant(np.array(px) + 0.3)}
    b_ns = a + 4 * 86400 * 10 ** 9
    tp = X.machine_tape(tape, a, b_ns, k, M)
    tq = X.machine_tape(tape, a, b_ns, k, M / 7.0)
    tr = rescale_tape(tp, M / 7.0)
    check(all(abs(tr["conv"][s]["C"] - tq["conv"][s]["C"]) < 1e-12 and np.allclose(tr["conv"][s]["rate"], tq["conv"][s]["rate"]) for s in tq["conv"])
          and abs(tr["spec"]["C_static"] - tq["spec"]["C_static"]) < 1e-12 and tr["tn"] is tp["tn"],
          "rescale_tape = machine_tape at the new M (contract, swap rate, C_static), the tick arrays shared")
    empty = T.build_rows(None, None, cfg, "long", False, False)
    nf = dict(adaptive=0, adx=0, vol=0, closed=1, ladder=1, shared=False, fallback=False)

    def one(tpx, c):
        g = {"long": T.side_geo(tpx, c, "long", empty)}
        return T.pair_run(tpx, g, {"long": empty}, nf)["long"]
    r_full, r_7 = one(tp, cfg), one(tr, cfg)
    bb = broker_base(0.01, M)                                     # 0.01 x 50 / 7 = 0.0714 -> 0.07 index lots
    r_b = one(rescale_tape(tp, 1.0), dict(cfg, lots_base_buy=bb, lots_base_sell=bb))
    lf, l7, lb = legs_of_run(tp, r_full)[MAIN_V], legs_of_run(tr, r_7)[MAIN_V], legs_of_run(rescale_tape(tp, 1.0), r_b)[MAIN_V]
    g7 = max(abs(h7[1] - WEIGHT * hf[1]) for h7, hf in zip(l7["hours"], lf["hours"]))
    p7 = abs(sum(p for _e, p in l7["cycles"]) - WEIGHT * sum(p for _e, p in lf["cycles"]))
    check(bb == 0.07 and np.array_equal(r_7["close"], r_full["close"]) and g7 <= 0.011 and p7 <= 0.03,
          "the machine at M/7: the same path, floating within a cent of 1/7 (%.4f), closed money within cents (%.4f)" % (g7, p7))
    # by hand: knee 1 = 0.07, knee 2 = round(0.07 x 2, 2) = 0.14 index lots vs 1/7 of (0.01, 0.02) x 50 = 0.0714, 0.1429: x0.98 on the
    # floating (price and accrued swap scale with the lots; the closed money is a small residual where the cent rounding of commissions shows)
    wf = min(h[1] for h in lf["hours"])
    wb_ = min(h[1] for h in lb["hours"])
    check(r_b["levels"].tolist() == [2] and abs(wb_ / (WEIGHT * wf) - 0.98) < 0.01,
          "the broker-step lot: knees 0.07 / 0.14 index lots, the worst floating x%.4f of 1/7 (by hand 0.98, cents rounding of a 0.2 USD floating)" % (wb_ / (WEIGHT * wf)))
    # the linearity judge on built legs: exact 1/7 is linear, 2 percent off is broken, a different basket count is broken
    hh = [(_ep("2020-01-06") + 3600 * i, -1.0e6 * math.sin(i / 3.0) ** 2, 5.0e5) for i in range(48)]
    cc = [(_ep("2020-01-06") + 3600 * 10, 7.0e5), (_ep("2020-01-06") + 3600 * 30, 7.0e5)]
    Lf = {"hours": hh, "cycles": cc, "fl0": 0.0, "carried": False}
    sc_ = lambda f, cyc=cc: {"hours": [(e, x * WEIGHT * f, m_ * WEIGHT * f) for e, x, m_ in hh], "cycles": [(e, p * WEIGHT * f) for e, p in cyc],  # noqa: E731
                             "fl0": 0.0, "carried": False}
    check(linearity(Lf, sc_(1.0))["linear"] and not linearity(Lf, sc_(0.98))["linear"] and not linearity(Lf, sc_(1.0, cc[:1] + [(cc[1][0], 3.5e5), (cc[1][0], 3.5e5)]))["linear"],
          "linearity judge: exact 1/7 linear; 2 percent off BROKEN; another basket count BROKEN (tolerance %.0f percent)" % (100 * LIN_TOL))
    # one account: union of hours with carry, weights, cuts
    h0 = _ep("2020-01-06")
    fxa = {"hours": [(h0, 0.0, 10.0), (h0 + 3600, -50.0, 10.0), (h0 + 7200, -10.0, 10.0), (h0 + 10800, 0.0, 10.0)], "cycles": [(h0 + 10800, 5.0)],
           "fl0": 0.0, "carried": False}
    ix = {"hours": [(h0 + 3600, 0.0, 100.0), (h0 + 7200, -700.0, 100.0)], "cycles": [(h0 + 10800, 70.0)], "fl0": 0.0, "carried": False}
    J = joint([fxa, ix])
    check([h[1] for h in J["hours"]] == [0.0, -50.0, -710.0, -700.0] and [h[2] for h in J["hours"]] == [10.0, 110.0, 110.0, 110.0]
          and len(J["cycles"]) == 2, "one account: the index carries its last floating and margin over an hour it has no row for")
    m = money(J, 1.0)
    mfx = money(fxa, 1.0)
    check(m["bind"] in (h0 + 7200, h0 + 10800) and m["floor"] > mfx["floor"] and mfx["bind"] == h0 + 3600,
          "binding hour: the joint floor binds on the index dip (%s), the FX leg alone on its own (%s)" % (_hour(m["bind"]), _hour(mfx["bind"])))
    c = cut_leg(J, h0 + 7200)
    check(len(c["hours"]) == 2 and c["cycles"] == [], "cut: hours and cycles from the cut on are dropped")
    # the words and the crash months
    check(word(0.0512, 0.050) == "won" and word(0.0509, 0.050) == "tie" and word(0.0489, 0.050) == "lost" and in_crash(_ep("2020-03-23"))
          and not in_crash(_ep("2020-05-01")) and in_crash(_ep("2020-02-01")), "words: tie band 2 percent of |7-leg|; crash months 2020-02..04")
    # scoring on a constructed result
    def mk(y, fl, inc, bind=None):
        return {"yearly": y, "floor": fl, "income": inc, "bind": bind, "trades": 1, "closed": inc, "terminal": 0.0}
    v8 = lambda y, fl, inc, ifl: {"p8": mk(y, fl, inc), "index": mk(0.0, ifl, 0.0), "word": word(y, 0.05), "added_floor": fl - 100.0, "added_income": 0.0}  # noqa: E731
    Rt = {"main_lot": "broker", "win": {
        "mid": {"fx7": mk(0.05, 100.0, 5.0, _ep("2022-04-29")), "v": {MAIN_V: {"broker": v8(0.06, 120.0, 7.2, 50.0)}, "7wk-6.0": {"broker": v8(0.07, 121.0, 8.5, 50.0)}}},
        "short": {"fx7": mk(0.08, 90.0, 7.2), "v": {MAIN_V: {"broker": v8(0.06, 110.0, 6.6, 50.0)}}}}}
    Rt["win"]["short"]["v"][MAIN_V]["broker"]["word"] = word(0.06, 0.08)
    sc = {pid: hit for pid, hit, _w in score(Rt)}
    check(sc == {"E1": True, "E2": True, "E3": True, "E4": True}, "scoring: E1-E4 hit on a constructed result (%s)" % sc)
    Rt["win"]["mid"]["fx7"]["bind"] = _ep("2020-03-23")
    Rt["win"]["mid"]["v"]["7wk-6.0"]["broker"]["p8"]["yearly"] = 0.055
    sc = {pid: hit for pid, hit, _w in score(Rt)}
    check(not sc["E2"] and not sc["E3"], "scoring: a crash-month binding hour misses E2, a smaller margin at -6.0 misses E3 (%s)" % sc)
    print("self-test: %d failure(s)" % len(fails))
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--syms", default=None)
    ap.add_argument("--write", default=None)
    ap.add_argument("--now", default="")
    ap.add_argument("--cached", action="store_true", help="--report from logs/t655/report.json (re-render, no money recomputed)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.mini:
        return mini()
    if a.run:
        syms = tuple(x.strip().upper() for x in a.syms.split(",")) if a.syms else LEGS
        run_cells(syms, m7=syms)
    if a.report:
        return report(now=a.now, write=a.write, cached=a.cached)
    return 0


if __name__ == "__main__":
    sys.exit(main())
