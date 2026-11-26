# -*- coding: utf-8 -*-
"""T-657: COST OF CARRY - the SAME grids under fair financing. The US500 buy-only replica (7 transplanted configs, T-654) and the 7 FX legs
(3 eras) re-booked night by night under a stated financing model instead of the broker's swap; the price path is the replica's own.

THE QUESTION (T-657 why): T-654.2 - the US500 buy grid loses to FX at the Robo long swap -8.6 percent a year and beats the median FX leg at
swap 0; the Robo markup over the policy rate is about 4.7 percent a year. What would the same grids earn without a broker markup?

THE MACHINES (imported, never edited): scripts/t653_toy_fidelity.py (the engine replica, FINDINGS T-653.1, = the engine to the cent on the
7 live legs); scripts/t654_index_replica.py (the US500 tape, the transplant k / M, machine_tape, side_series / arm_leg, the post-hoc swap);
scripts/t655_index_leg.py (run_long, the broker-step lot rule, rescale_tape, money, joint, cut_leg); scripts/t537_era_swap.py (load_rates,
rate_array, diff_array: the step function of docs/data/cb_policy_rates.csv; EUR = the ECB deposit facility rate 'EURDFR', T-537's proxy).

THE FINANCING MODELS (fixed here BEFORE any number; percent a year of the price; a negative number is paid by the position):
  INDEX (US500, mode-5 shape: rate / 100 / 360 x price(R) x lots x contract per night, price = last bid (long) / ask (short) before R):
    (c) ROBO AS MEASURED  long -8.6, short -1.8 (docs/reports/T645_index_probe.txt, read 2026-11-04 from the terminal: swap_mode 5,
                          swap_rollover3days 5 = Friday).
    (b) FAIR CFD          long -USD(R), short +USD(R): the USD policy rate of that night (Fed target range midpoint, the csv), no markup.
    (a) FUTURES-LIKE      long -(USD(R) - DY), short +(USD(R) - DY): what a future embeds (the basis = financing minus dividends); the same
                          as a fair CFD that credits the dividend adjustment to a long. DY = 1.8 percent a year CONSTANT: no S&P 500
                          dividend-yield series is on disk (DEBT T-662: a dividend series needs a download the operator has not named);
                          bounds DY 1.3 / 2.3 are printed beside it. When USD(R) < DY the long EARNS (2015-2021 mostly) - a real feature
                          of futures, not an error. The short side is the long with the sign flipped (stated; the runs are buy-only).
    NIGHTS  the 00:00 server rollovers that END a trading day Mon..Fri (00:00 Tue..Sat), the one ending Friday (00:00 Saturday) x3: 7 per
            week, Robo's Friday triple read in the MT5 meaning (the day whose rollover is tripled). The USD rate of a night = the rate in
            force one second before R (the day that ends). T-654's convention (00:00 Mon..Fri, Thursday x3, the engine's FX hard-code) is
            kept ONLY for the pin row below.
    MARGIN  1:100 (T-645: implied margin rate 1 percent of notional), stop-out 50 (Robo); the T-654 runs used 1:20 (the pin row).
    BOOKING the machine runs with swap 0 and the financing is added after the run per basket and ACCRUED into the hourly floating (the
            T-654 main convention, t654.swap_post with the night set, weights and per-night rates replaced through the tape dict); the
            '_noacc' rows book it at the close only (the FX documents' convention) for reference.
  FX LEGS (the t653 machine books the swap itself, per order over the rollovers R with open < R <= close, cents per order, at close):
    (c) THE ENGINE'S SWAP AS THE DOCUMENTS HAVE IT  spec points (tick_cache/<SYM>/spec.json; EURUSD the engine fallback -10 / +2.85),
                          Mon-Wed, Fri x1, Thu x3 (the engine's nights), at 100000 / the conversion price of the night.
    (b) PLAIN POLICY DIFFERENTIAL  per lot per night = (r_base(R) - r_quote(R)) / 100 / 365 x mid(R) x 100000 units, in USD at the
                          machine's conversion of the night; a short pays / earns the negative; no markup; the SAME nights and Thursday x3
                          as the engine; ACT/365 as T-537's carry_points. The machine receives it as swpts = 1 / point and swC = the
                          cumulative per-lot USD of the nights - nothing else changes.
  NOT A PATH CHANGE: the engine's no-loss take line does not contain swap (docs/reports/T653_engine_spec.txt line 34: 'Swap NOT in the
  line', take_profit.py:75-185); the take is checked on the bid / ask only, floating and margin carry no swap. So financing is BOOKED, it
  never moves an open, an add or a take: the mini-run shows it (the paths of swap 0, (c) and (b) identical), and every FX cell re-checks
  it. Whether the real EA's take reads the position swap is not verified here: ГРАНИЦА КОРПУСА of the engine replica (T-653.1).

THE RUNS: index - the 7 configs of T-654 (k, M of logs/t654/win_2015-01-20_2022-05-01/study.json), long side only, one run per config on
2015-01-20..2022-05-01 (the H1 warm-up as T-654), CUT at 2020-07-01 for the short window (the T-654 reader proved the path to 2020-07-01
identical to a run on the cut tape, 7 of 7); plus the broker-step run of T-655 (index lots, the first lot = 1/7 of the card's first knee
rounded to the 0.01 volume step, the ladder rounded by the machine) for the 8th leg. FX - the 7 live legs on early / mid / ours with the
t653 S5 flags (ours = the interleaved walk), the (c) arm PINNED against the engine document (t653.gaps <= 0.001 on income, floor and
closed baskets, as t656 pins it; a cell that misses is not judged).

MONEY: t508_floor_levers._row_of through t655.money (liquidation income = closed + terminal floating, the piggy floor of
t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine mode tp, stop-out 50; the binding hour = the same machine just
under the floor). One account = t508._joint_leg. Words = t640_own_take.word (tie band 0.02 x |control yearly|; dominance when an income
is negative) and half_moved; per-leg word = scripts/leg_or_law.py (material 0.10).

    python -X utf8 scripts/t657_fair_carry.py --self-test
    python -X utf8 scripts/t657_fair_carry.py --mini                  # judged mini-run: index EURUSD config 2015-01-20..2016-01-20, FX EURUSD early year 1
    python -X utf8 scripts/t657_fair_carry.py --run-index             # the 7 index configs -> logs/t657/idx_<SYM>.npz
    python -X utf8 scripts/t657_fair_carry.py --run-fx [--symbols ..] [--eras ..]   # FX cells -> logs/t657/fx_<SYM>_<era>.json + legs
    python -X utf8 scripts/t657_fair_carry.py --report --now "<date>" --write docs/reports/T657_fair_carry.txt

table:ok - every run-result table goes through scripts/verdict_table.py (index: control = the Robo-terms run of the same config; FX: control =
  the engine's swap of the same leg-era; portfolios: control = the Robo-terms account); the compact rows carry yearly with both halves
  (income, floor) and trades beside it, stated as a summary of those tables.
rank:ok - nothing is selected: all 7 configs and all 7 legs are reported; the financing models are fixed above, not searched; the DY bounds
  are printed, never chosen.
leg:ok - FX verdicts are per leg-era first with the word of scripts/leg_or_law.py per era; the 7 index configs share one US500 path, so their
  leg_or_law word is reference only; portfolios are one account each.
money:ok - every floor is t354_short_ladder.piggy_capital on t268_mutual_aid.withdrawal_machine (mode tp) via t508._row_of (t655.money); the
  financing accrual adds a cost / credit to the floating before the machine sees it, it is not a second money rule.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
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

import t653_toy_fidelity as T          # noqa: E402  the replica (imported, never edited)
import t654_index_replica as X         # noqa: E402  the US500 inputs and the post-hoc swap
import t655_index_leg as L5            # noqa: E402  run_long, broker-step lots, money, joint, cut
import t537_era_swap as E              # noqa: E402  the policy-rate step function

LEGS = T.LIVE
ERAS = T.ERAS
SIDES = T.SIDES
CACHE = os.path.join(ROOT, "logs", "t657")
T654_WIN = os.path.join(ROOT, "logs", "t654", "win_2015-01-20_2022-05-01")
T654_SHORT = os.path.join(ROOT, "logs", "t654")
MID = ("2015-01-20", "2022-05-01")
WINDOWS = (("mid", "2015-01-20", "2022-05-01"), ("short", "2015-01-20", "2020-07-01"))
NS = 10 ** 9
DAY_NS = 86400 * NS
YEAR = 365.25 * 86400.0
ROBO_IDX = {"long": -8.6, "short": -1.8}
DY = 1.8
DY_BOUNDS = (1.3, 2.3)
IDX_DAYS = 360.0
FX_DAYS = 365.0
IDX_LEV = 100
PIN_LEV = 20
STOP_OUT = 50.0
TIE = 0.02
MATERIAL = 0.10
FLOOR_BARELY = 0.10                      # K4: 'the floor barely moves' = median |d floor| / floor of the 7 configs at most 10 percent
IDX_FIN = ("c", "b", "a")
FX_FIN = ("c", "b")
FIN_NAME = {"c": "(c) Robo as measured", "b": "(b) fair: policy rate, no markup", "a": "(a) futures-like: policy rate - DY 1.8",
            "a13": "(a) DY 1.3 (bound)", "a23": "(a) DY 2.3 (bound)", "zero": "no financing (price only)"}
FX_NAME = {"c": "(c) engine swap (documents)", "b": "(b) policy differential, no markup", "zero": "no swap (price only)"}
COMBOS = (("FXc+IXc", "c", "c"), ("FXc+IXa", "c", "a"), ("FXb+IXb", "b", "b"), ("FXb+IXa", "b", "a"))
MINI_IDX = ("EURUSD", "2015-01-20", "2016-01-20")
MINI_FX = ("EURUSD", "early", "2011-05-20")
PRED = [("K1", 0.60, "with futures-like financing (policy rate minus a dividend yield of about 1.8 percent) the US500 buy-only replica median "
                     "beats the median single FX leg on 2015-01..2022-05 (it beat it at swap 0)"),
        ("K2", 0.50, "the 7-config US500 portfolio on one account still loses to the FX 7-leg portfolio even at futures-like financing (the "
                     "floor problem of T-654.2 stays: all floors bind on 2020-03-23)"),
        ("K3", 0.55, "for the FX legs, removing the swap markup (plain policy differential) raises the 7-leg portfolio yearly by more than "
                     "0.02 on mid"),
        ("K4", 0.70, "on the index the gain from fair financing is mostly income (the floor barely moves), as the swap sensitivity of "
                     "T-654.2 showed")]
SCORING = ("K1: mid window, index (a) at 1:100 accrued, median yearly of the 7 configs against the median yearly of the 7 replica FX legs "
           "under (c) (the documents' swap = the prediction's reference 0.087); 'beats' = above the reference by the tie band 0.02 x |ref|; "
           "the same against FX (b) printed beside it. K2: mid, the index 7-config account under (a) against the FX 7-leg account under (c): "
           "HIT when it is below by the tie band; the mechanism clause (the index account's floor binds in 2020-03) printed, not scored. "
           "K3: mid, FX 7-leg account yearly (b) - (c) > +0.02. K4: mid, (a) against (c) per config: the income half moved more "
           "(t640 half_moved) on at least 5 of 7 configs AND the median |d floor| / floor <= 0.10. Written into the script before any number.")
_RATES = None


def _ns(day: str) -> int:
    return X._ns(day)


def _ep(day: str) -> int:
    return L5._ep(day)


def _day(e) -> str:
    return dt.datetime.fromtimestamp(int(e), dt.timezone.utc).strftime("%Y-%m-%d")


def _f(x, nd=3):
    return "-" if x is None or (isinstance(x, float) and x != x) else "%.*f" % (nd, x)


def _med(v):
    v = [x for x in v if x is not None and x == x]
    return float(np.median(v)) if v else None


def rates() -> dict:
    global _RATES
    if _RATES is None:
        _RATES = E.load_rates()
    return _RATES


# ----------------------------------------------------------------------------- financing models
def usd_rate(R_ns) -> np.ndarray:
    """The USD policy rate (pct) of the night that ENDS at R: in force one second before R."""
    return E.rate_array(rates(), "USD", np.asarray(R_ns, dtype=np.int64) // NS - 1)


def idx_nights(a_ns: int, b_ns: int) -> tuple:
    """00:00 server rollovers ending a trading day Mon..Fri (00:00 Tue..Sat) strictly inside (a, b); the Friday night (00:00 Sat) x3."""
    days = np.arange(a_ns // DAY_NS, b_ns // DAY_NS + 2)
    wd = (days + 3) % 7                                   # 0 = Monday (epoch day 0 was a Thursday)
    sel = (wd >= 1) & (wd <= 5)
    R = days[sel] * DAY_NS
    w = np.where(wd[sel] == 5, 3.0, 1.0)
    keep = (R > a_ns) & (R < b_ns)
    return R[keep].astype(np.int64), w[keep]


def idx_pct(model: str, side: str, R_ns, dy: float = DY) -> np.ndarray:
    """Percent a year per night of the price for a model; negative = paid by the position."""
    R_ns = np.asarray(R_ns, dtype=np.int64)
    if model == "c":
        return np.full(R_ns.size, ROBO_IDX[side])
    if model == "zero":
        return np.zeros(R_ns.size)
    usd = usd_rate(R_ns)
    base = usd if model == "b" else usd - dy
    return -base if side == "long" else base


def model_of(fin: str) -> tuple:
    """fin key -> (model, dy)."""
    return {"c": ("c", DY), "b": ("b", DY), "a": ("a", DY), "a13": ("a", DY_BOUNDS[0]), "a23": ("a", DY_BOUNDS[1]),
            "zero": ("zero", DY)}[fin]


def idx_overlay_tp(tp: dict, a_ns: int, b_ns: int, side: str, model: str, dy: float = DY) -> dict:
    """The t654 machine tape with the night set, the weights x per-night rates and the per-night price x C replaced, so that
    t654.swap_post(tp2, run, side, 'fin', pct=1.0) books rate(R) / 100 / 360 x w(R) x lots(R) x price(R) x M x contract."""
    R, w = idx_nights(a_ns, b_ns)
    tn = tp["tn"]
    j = np.searchsorted(tn, R, side="left") - 1
    jj = np.clip(j, 0, tn.size - 1)
    px = tp["bid"][jj] if side == "long" else tp["ask"][jj]
    C = tp["conv"][side]["C"]
    conv = dict(tp["conv"])
    conv[side] = {"C": C, "rate": px * C}
    return dict(tp, R=R, j_R=j, W={"fin": w * idx_pct(model, side, R, dy)}, conv=conv)


def idx_machine_swc(tp: dict, a_ns: int, b_ns: int, side: str, model: str, dy: float = DY) -> tuple:
    """The same financing handed to the t653 machine itself (swR, swC, swpts): per FX lot per night pct / 100 / 360 x price(R) x C."""
    tp2 = idx_overlay_tp(tp, a_ns, b_ns, side, model, dy)
    per = tp2["W"]["fin"] / 100.0 / IDX_DAYS * tp2["conv"][side]["rate"]
    return tp2["R"], np.concatenate([[0.0], np.cumsum(per)]), 1.0 / tp["point"]


def fx_fair_swc(tp: dict, sym: str, side: str) -> tuple:
    """(swC, diff per night): the plain policy differential per lot per night in USD on the engine's nights (tp R, w with Thursday x3)."""
    R, w = tp["R"], tp["w"]
    tn = tp["tn"]
    j = np.clip(np.searchsorted(tn, R, side="right") - 1, 0, tn.size - 1)
    mid = 0.5 * (tp["bid"][j] + tp["ask"][j])
    diff = E.diff_array(rates(), sym, np.asarray(R, dtype=np.int64) // NS - 1)
    usd = mid * diff / 100.0 / FX_DAYS * tp["conv"][side]["rate"]
    sg = 1.0 if side == "long" else -1.0
    return np.concatenate([[0.0], np.cumsum(w * sg * usd)]), diff


# ----------------------------------------------------------------------------- index cells
def _study():
    with io.open(os.path.join(T654_WIN, "study.json"), encoding="utf-8") as f:
        return json.load(f)


def idx_legs_of(tp: dict, run: dict, a_ns: int, b_ns: int, fins, noacc: bool) -> tuple:
    legs, sw = {}, {}
    for fin in fins:
        model, dy = model_of(fin)
        tp2 = idx_overlay_tp(tp, a_ns, b_ns, "long", model, dy)
        ser = {"long": X.side_series(tp2, run, "long", "fin", pct=1.0)}
        legs[fin] = X.arm_leg(tp2, ser, "buy", IDX_LEV)
        if noacc and fin in IDX_FIN:
            legs[fin + "_noacc"] = X.arm_leg(tp2, ser, "buy", IDX_LEV, accrue=False)
        sw[fin] = {"closed": ser["long"]["swap_closed"], "terminal": ser["long"]["swap_terminal"], "total": ser["long"]["swap_total"],
                   "price": ser["long"]["price"]}
    return legs, sw


def idx_run(syms=LEGS, log=print, a_day: str = MID[0], b_day: str = MID[1], path_of=None) -> dict:
    ST = _study()
    a_ns, b_ns = _ns(a_day), _ns(b_day)
    tape = X.read_tape(a_ns - X.WARM_S * NS, b_ns, log=log)
    bars = X.h1_bars(tape["tn"], tape["bid"])
    out = {}
    for sym in syms:
        t0 = time.time()
        c = ST["cells"][sym]
        k, M = float(c["k"]), float(c["M"])
        cfg = T.sources(sym, "mid")["cfg"]
        tp = X.machine_tape(tape, a_ns, b_ns, k, M)
        r_full, rows = L5.run_long(tp, bars, cfg)
        bb = L5.broker_base(float(cfg["lots_base_buy"]), M)
        cfg_b = dict(cfg, lots_base_buy=bb, lots_base_sell=L5.broker_base(float(cfg["lots_base_sell"]), M))
        tp1 = L5.rescale_tape(tp, 1.0)
        r_b, _ = L5.run_long(tp1, bars, cfg_b, rows)
        lf, swf = idx_legs_of(tp, r_full, a_ns, b_ns, IDX_FIN + ("a13", "a23", "zero"), noacc=True)
        lb, swb = idx_legs_of(tp1, r_b, a_ns, b_ns, IDX_FIN, noacc=False)
        serp = {"long": X.side_series(tp, r_full, "long", "7/wk")}            # the T-654 convention: Thursday x3, -8.6, 1:20
        lf["pin"] = X.arm_leg(tp, serp, "buy", PIN_LEV)
        facts = {"sym": sym, "k": k, "M": M, "window": [a_day, b_day], "ticks": int(tp["N"]),
                 "baskets": {"full": int(r_full["close"].size), "broker": int(r_b["close"].size)},
                 "orders": {"full": int(r_full["levels"].sum()), "broker": int(r_b["levels"].sum())},
                 "kmax": {"full": int(r_full["levels"].max()) if r_full["levels"].size else 0},
                 "close_s": {"full": [int(x) for x in (tp["tn"][r_full["close"]] // NS)], "broker": [int(x) for x in (tp["tn"][r_b["close"]] // NS)]},
                 "levels": {"full": [int(x) for x in r_full["levels"]], "broker": [int(x) for x in r_b["levels"]]},
                 "lots_base_fx": float(cfg["lots_base_buy"]), "broker_first_idx": bb, "swap": {"full": swf, "broker": swb},
                 "pin_swap": float(serp["long"]["swap_total"]), "run_s": time.time() - t0}
        p = path_of(sym) if path_of else os.path.join(CACHE, "idx_%s.npz" % sym)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        L5._save_cell(sym, {"full": lf, "broker": lb}, facts, path=p)
        out[sym] = ({"full": lf, "broker": lb}, facts)
        log("[t657] index %s: k %.3f M %.2f, baskets full %d broker %d, swap total (c) %.0f (b) %.0f (a) %.0f, %.0f s" % (
            sym, k, M, facts["baskets"]["full"], facts["baskets"]["broker"], swf["c"]["total"], swf["b"]["total"], swf["a"]["total"],
            facts["run_s"]))
        del tp, tp1
    return out


def idx_load(sym: str, path=None) -> tuple:
    return L5.load_cell(sym, path=path or os.path.join(CACHE, "idx_%s.npz" % sym))


# ----------------------------------------------------------------------------- FX cells
def fx_cell(sym: str, era: str, views, log=print, b_override: str | None = None, save: bool = True) -> dict:
    t0 = time.time()
    src = T.sources(sym, era)
    if b_override:
        src = dict(src, b=b_override)
    tp = T.tape_inputs(src, log=log)
    years = (T._s(src["b"]) - T._s(src["a"])) / T.YEAR
    flags = dict(T.STAGES[-1][2])
    fl2 = dict(flags, shared=(era == "ours" and flags["vol"]), fallback=(era == "ours"))
    rows = {s: T.build_rows(tp["bars"], tp["tn"], src["cfg"], s, True, True) for s in SIDES}
    gc = {s: T.side_geo(tp, src["cfg"], s, rows[s]) for s in SIDES}
    geo = {"c": gc, "zero": {s: dict(g, swpts=0.0) for s, g in gc.items()}, "b": {}}
    diffs = {}
    for s in SIDES:
        swc, diff = fx_fair_swc(tp, sym, s)
        geo["b"][s] = dict(gc[s], swC=swc, swpts=1.0 / tp["point"])
        diffs[s] = diff
    runs = {arm: T.pair_run(tp, geo[arm], rows, fl2) for arm in ("zero", "c", "b")}
    same = all(np.array_equal(runs[a][s][key], runs["zero"][s][key]) for a in ("c", "b") for s in SIDES
               for key in ("open", "close", "levels", "fl", "mg"))
    C = {"sym": sym, "era": era, "window": [src["a"], src["b"]], "years": years, "ticks": int(tp["N"]), "cinfo": tp["cinfo"],
         "spec": tp["spec"]["src"], "swap_pts": {"long": float(tp["spec"]["swap_long"]), "short": float(tp["spec"]["swap_short"])},
         "same_path": bool(same), "nights": int(tp["R"].size), "nights_w": float(tp["w"].sum()),
         "diff": {"mean": float(np.mean(diffs["long"])) if diffs["long"].size else None,
                  "min": float(np.min(diffs["long"])) if diffs["long"].size else None,
                  "max": float(np.max(diffs["long"])) if diffs["long"].size else None},
         "baskets": {s: int(runs["c"][s]["close"].size) for s in SIDES}, "orders": {s: int(runs["c"][s]["levels"].sum()) for s in SIDES},
         "swap": {a: {s: float((runs[a][s]["profit"] - runs["zero"][s]["profit"]).sum()) for s in SIDES} for a in ("c", "b")},
         "close_lv": sorted((int(e), int(l)) for s in SIDES for e, l in zip(tp["tn"][runs["c"][s]["close"]] // NS, runs["c"][s]["levels"])),
         "money": {}}
    # per lot per night, the mean financing of each model in USD (long side; short = the mirror for (b), its own points for (c))
    for s in SIDES:
        cv = tp["conv"][s]["rate"]
        C.setdefault("per_lot_night", {})[s] = {
            "c": float(np.mean(tp["spec"]["swap_long" if s == "long" else "swap_short"] * tp["point"] * cv)) if cv.size else None,
            "b": float(np.mean(np.diff(geo["b"][s]["swC"]) / tp["w"])) if tp["w"].size else None}
    legs = {a: T.toy_leg(tp, runs[a]) for a in ("zero", "c", "b")}
    for a in ("zero", "c", "b"):
        C["money"][a] = L5.money(legs[a], years)
    if not b_override:
        real = T.real_row(T.real_doc(sym, era, views))
        toy = {"income": C["money"]["c"]["income"], "floor": C["money"]["c"]["floor"], "baskets": sum(C["baskets"].values())}
        g = T.gaps(toy, real)
        ex = T.exact_match(tp, runs["c"], real)
        C["check"] = {"gap": g, "exact": ex, "doc": {"income": real["income"], "floor": real["floor"], "cycles": real["cycles"]}}
        C["valid"] = bool(g["income"] <= 0.001 and g["floor"] <= 0.001 and g["cycles"] <= 0.001 and same)
    else:
        C["valid"] = bool(same)
    C["seconds"] = time.time() - t0
    log("[t657] FX %s %s: same path %s; swap (c) long %.0f short %.0f | (b) long %.0f short %.0f; yearly zero %s c %s b %s; %s (%.0f s)" % (
        sym, era, same, C["swap"]["c"]["long"], C["swap"]["c"]["short"], C["swap"]["b"]["long"], C["swap"]["b"]["short"],
        _f(C["money"]["zero"]["yearly"]), _f(C["money"]["c"]["yearly"]), _f(C["money"]["b"]["yearly"]),
        ("pin gaps %.4f/%.4f/%.4f exact %s" % (C["check"]["gap"]["income"], C["check"]["gap"]["floor"], C["check"]["gap"]["cycles"],
                                               _f(C["check"]["exact"]["share"], 4))) if "check" in C else "no pin (mini window)", C["seconds"]))
    if save:
        os.makedirs(CACHE, exist_ok=True)
        with io.open(os.path.join(CACHE, "fx_%s_%s.json" % (sym, era)), "w", encoding="utf-8") as f:
            json.dump(C, f, ensure_ascii=False, indent=1, default=str)
        with gzip.open(os.path.join(CACHE, "fxlegs_%s_%s.json.gz" % (sym, era)), "wt", encoding="utf-8") as f:
            json.dump(legs, f)
    del tp, runs
    return C


def fx_run(syms, eras, log=print) -> None:
    import t629_side_burden as B
    views = B.load(tuple(syms), log=lambda *a: None) if "ours" in eras else None
    for sym in syms:
        for era in eras:
            fx_cell(sym, era, views, log=log)


def fx_load(sym: str, era: str) -> tuple:
    p = os.path.join(CACHE, "fx_%s_%s.json" % (sym, era))
    if not os.path.exists(p):
        return None, None
    with io.open(p, encoding="utf-8") as f:
        C = json.load(f)
    with gzip.open(os.path.join(CACHE, "fxlegs_%s_%s.json.gz" % (sym, era)), "rt", encoding="utf-8") as f:
        legs = json.load(f)
    for lg in legs.values():
        lg["hours"] = [tuple(h) for h in lg["hours"]]
        lg["cycles"] = [tuple(c) for c in lg["cycles"]]
    return C, legs


# ----------------------------------------------------------------------------- the judged mini-run
def mini(log=print) -> dict:
    """INDEX: the EURUSD config on 2015-01-20..2016-01-20 - (1) the machine with swap 0 and the machine with the (b) and (a) financing
    INSIDE it (per-night swC on the Friday-night nights): the same opens, closes, knees, floating and margin; per basket the machine's
    financing = the post-hoc overlay within the cents of rounding; (2) the overlay's swap line per model with the trades unchanged; the
    number that can only appear when (a) fired: in 2015 USD 0.125 < DY 1.8, so the long EARNS (a positive total).
    FX: EURUSD early, first year (2010-05-20..2011-05-20) - swap 0 / (c) / (b) inside the machine: the same path, the swap lines differ;
    the sign that can only appear when (b) fired: EUR deposit 0.25..0.50 minus USD 0.125 > 0, so the long side EARNS under (b) while it
    pays the engine's -10 points under (c)."""
    out = {"index": {}, "fx": {}}
    sym, a_day, b_day = MINI_IDX
    ST = _study()
    a_ns, b_ns = _ns(a_day), _ns(b_day)
    tape = X.read_tape(a_ns - X.WARM_S * NS, b_ns, log=log)
    bars = X.h1_bars(tape["tn"], tape["bid"])
    c = ST["cells"][sym]
    k, M = float(c["k"]), float(c["M"])
    cfg = T.sources(sym, "mid")["cfg"]
    tp = X.machine_tape(tape, a_ns, b_ns, k, M)
    r0, rows = L5.run_long(tp, bars, cfg)
    years = (b_ns - a_ns) / NS / YEAR
    I = out["index"]
    I.update({"sym": sym, "window": [a_day, b_day], "baskets": int(r0["close"].size), "orders": int(r0["levels"].sum())})
    for model in ("b", "a"):
        R, swc, swpts = idx_machine_swc(tp, a_ns, b_ns, "long", model)
        geo = T.side_geo(tp, cfg, "long", rows)
        geo.update({"swR": R, "swC": swc, "swpts": swpts})
        r1 = T.pair_run(tp, {"long": geo}, {"long": rows}, X.flags_final())["long"]
        same = all(np.array_equal(r0[key], r1[key]) for key in ("open", "close", "levels", "fl", "mg"))
        tp2 = idx_overlay_tp(tp, a_ns, b_ns, "long", model)
        sw = X.swap_post(tp2, r0, "long", "fin", pct=1.0)
        d = (r1["profit"] - r0["profit"]) - sw["basket"]
        tol = 0.005 * r0["levels"] + 0.011
        I["machine_%s" % model] = {"same_path": bool(same), "machine": float((r1["profit"] - r0["profit"]).sum()), "post": float(sw["basket"].sum()),
                                   "max_abs_diff": float(np.abs(d).max()) if d.size else 0.0, "within": int((np.abs(d) <= tol).sum()),
                                   "n": int(d.size)}
    legs, sw = idx_legs_of(tp, r0, a_ns, b_ns, IDX_FIN + ("zero",), noacc=False)
    I["money"] = {fin: L5.money(legs[fin], years) for fin in IDX_FIN + ("zero",)}
    I["swap"] = sw
    I["usd_mean"] = float(np.mean(usd_rate(idx_nights(a_ns, b_ns)[0])))
    log("[t657 mini] index %s %s..%s: baskets %d orders %d" % (sym, a_day, b_day, I["baskets"], I["orders"]))
    for model in ("b", "a"):
        m = I["machine_%s" % model]
        log("[t657 mini]   machine with %s inside: same path %s; financing machine %.2f vs post-hoc %.2f, max |diff| %.3f, within rounding %d of %d" % (
            FIN_NAME[model], m["same_path"], m["machine"], m["post"], m["max_abs_diff"], m["within"], m["n"]))
    for fin in IDX_FIN + ("zero",):
        mm = I["money"][fin]
        log("[t657 mini]   %-40s swap %9.2f  income %9.0f floor %8.0f yearly %s trades %d" % (
            FIN_NAME[fin], sw[fin]["total"], mm["income"], mm["floor"], _f(mm["yearly"]), mm["trades"]))
    del tape, bars, tp
    sym, era, b2 = MINI_FX
    C = fx_cell(sym, era, None, log=log, b_override=b2, save=False)
    out["fx"] = C
    return out


def judge_mini(m: dict) -> list:
    I, F = m["index"], m["fx"]
    L = []
    ok = True
    for model in ("b", "a"):
        x = I["machine_%s" % model]
        good = x["same_path"] and x["within"] == x["n"]
        ok &= good
        L.append("  index, the machine with %s inside vs swap 0: same opens / closes / knees / floating / margin %s; financing per basket "
                 "machine %.2f vs post-hoc overlay %.2f (max |diff| %.3f, within cents rounding %d of %d) -> %s" % (
                     FIN_NAME[model], x["same_path"], x["machine"], x["post"], x["max_abs_diff"], x["within"], x["n"],
                     "BOOKED, NOT A PATH CHANGE" if good else "FAILED"))
    tr = {I["money"][f]["trades"] for f in IDX_FIN + ("zero",)}
    pa = I["swap"]["a"]["total"] > 0
    L.append("  index swap line per model (USD mean %.3f over the nights): %s; trades %s -> %s" % (
        I["usd_mean"], "; ".join("%s %.2f" % (FIN_NAME[f], I["swap"][f]["total"]) for f in IDX_FIN + ("zero",)),
        "/".join(str(t) for t in sorted(tr)), "the swap line moves, the trades do not" if len(tr) == 1 else "TRADES MOVED"))
    L.append("  index (a) total %.2f: %s" % (I["swap"]["a"]["total"], "POSITIVE - the long earns DY - USD, only possible when (a) fired"
                                              if pa else "NOT POSITIVE - check the model"))
    ok &= len(tr) == 1 and pa
    sl, sb = F["swap"]["c"]["long"], F["swap"]["b"]["long"]
    fxok = F["same_path"] and sl < 0 < sb
    ok &= fxok
    L.append("  FX %s %s..%s: same path under swap 0 / (c) / (b) %s; long swap (c) %.2f, (b) %.2f; short (c) %.2f, (b) %.2f; diff base-quote "
             "mean %.3f -> %s" % (F["sym"], F["window"][0], F["window"][1], F["same_path"], sl, sb, F["swap"]["c"]["short"],
                                  F["swap"]["b"]["short"], F["diff"]["mean"] or 0.0,
                                  "the (b) long EARNS while (c) pays: (b) fired" if fxok else "FAILED"))
    L.append("  MINI-RUN VERDICT: %s" % ("PASSED - financing is booked, the path is the replica's own" if ok else "FAILED - do not run"))
    return L


# ----------------------------------------------------------------------------- the money of everything
def word(p: dict, r: dict) -> str:
    import t640_own_take as S0
    return S0.word(p, r, TIE)


def half(p: dict, r: dict) -> str:
    import t640_own_take as S0
    return S0.half_moved(p, r)


def _orders_before(facts: dict, lot: str, b: int) -> int:
    return int(sum(l for e, l in zip(facts["close_s"][lot], facts["levels"][lot]) if e < b))


def compute() -> dict:
    import leg_or_law as LL
    R = {"idx": {}, "fx": {}, "win": {}}
    IDX = {s: idx_load(s) for s in LEGS if os.path.exists(os.path.join(CACHE, "idx_%s.npz" % s))}
    FX = {}
    for s in LEGS:
        for e in ERAS:
            C, legs = fx_load(s, e)
            if C is not None:
                FX[(s, e)] = (C, legs)
    R["n_idx"], R["n_fx"] = len(IDX), len(FX)
    # FX per era (whole era windows)
    for era in ERAS:
        ks = [s for s in LEGS if (s, era) in FX and FX[(s, era)][0]["valid"]]
        rows = {}
        for s in ks:
            C, legs = FX[(s, era)]
            m = C["money"]
            rows[s] = {"m": m, "word": word(m["c"], m["b"]), "half": half(m["c"], m["b"]), "orders": sum(C["orders"].values()),
                       "baskets": sum(C["baskets"].values()), "swap": C["swap"], "diff": C["diff"], "pl": C.get("per_lot_night"),
                       "check": C.get("check"), "same": C["same_path"]}
        eff = {s: rows[s]["m"]["b"]["yearly"] - rows[s]["m"]["c"]["yearly"] for s in ks
               if rows[s]["m"]["b"]["yearly"] is not None and rows[s]["m"]["c"]["yearly"] is not None}
        lw = LL.judge(eff, material=MATERIAL, name="FX (b) vs (c) %s" % era) if len(eff) >= 3 else {"verdict": "fewer than 3 legs"}
        port = None
        if len(ks) >= 2:
            years = FX[(ks[0], era)][0]["years"]
            port = {fin: L5.money(L5.joint([FX[(s, era)][1][fin] for s in ks]), years) for fin in ("c", "b", "zero")}
            port["word"] = word(port["c"], port["b"])
            port["half"] = half(port["c"], port["b"])
            port["orders"] = sum(rows[s]["orders"] for s in ks)
            port["baskets"] = sum(rows[s]["baskets"] for s in ks)
        R["fx"][era] = {"legs": rows, "law": lw, "port": port, "n": len(ks), "invalid": [s for s in LEGS if (s, era) in FX and s not in ks]}
    # index and the joint accounts per window
    for wn, wa, wb in WINDOWS:
        a, b = _ep(wa), _ep(wb)
        years = (b - a) / YEAR
        W = {"years": years, "cfg": {}}
        for s, (legs, facts) in IDX.items():
            lf = legs["full"]
            m = {fin: L5.money(L5.cut_leg(lf[fin], b), years) for fin in lf}
            row = {"m": m, "orders": _orders_before(facts, "full", b), "k": facts["k"], "M": facts["M"]}
            for fin in ("b", "a", "a13", "a23"):
                row["word_" + fin] = word(m["c"], m[fin])
                row["half_" + fin] = half(m["c"], m[fin])
            # the T-654 pin (Thursday x3, -8.6, 1:20, accrued)
            pp = os.path.join(T654_WIN if wn == "mid" else T654_SHORT, "cfg_%s.json" % s)
            if os.path.exists(pp):
                with io.open(pp, encoding="utf-8") as f:
                    t = json.load(f)["arms"]["buy"]["7/wk"]["lev"]["20"]
                row["pin"] = {"t654_income": t["income"], "t654_floor": t["floor"], "income": m["pin"]["income"], "floor": m["pin"]["floor"],
                              "ok": abs(t["income"] - m["pin"]["income"]) <= 1.0 and abs(t["floor"] - m["pin"]["floor"]) <= 1.0}
            W["cfg"][s] = row
        ks = sorted(W["cfg"])
        if ks:
            W["med"] = {fin: _med([W["cfg"][s]["m"][fin]["yearly"] for s in ks]) for fin in IDX["EURUSD" if "EURUSD" in IDX else ks[0]][0]["full"]}
            eff = {fin: {s: W["cfg"][s]["m"][fin]["yearly"] - W["cfg"][s]["m"]["c"]["yearly"] for s in ks} for fin in ("b", "a")}
            W["law"] = {fin: LL.judge(eff[fin], material=MATERIAL, name="index %s vs (c) %s" % (fin, wn)) for fin in ("b", "a")}
            W["ix7"] = {fin: L5.money(L5.joint([L5.cut_leg(IDX[s][0]["full"][fin], b) for s in ks]), years) for fin in IDX_FIN}
            W["ix7"]["orders"] = sum(W["cfg"][s]["orders"] for s in ks)
            W["ix_leg"] = {fin: L5.money(L5.joint([L5.cut_leg(IDX[s][0]["broker"][fin], b) for s in ks]), years) for fin in IDX_FIN}
            W["ix_leg"]["orders"] = sum(_orders_before(IDX[s][1], "broker", b) for s in ks)
            W["ix_leg"]["floor_sum"] = {fin: sum(L5.money(L5.cut_leg(IDX[s][0]["broker"][fin], b), years)["floor"] for s in ks) for fin in IDX_FIN}
            W["ix7"]["floor_sum"] = {fin: sum(W["cfg"][s]["m"][fin]["floor"] for s in ks) for fin in IDX_FIN}
        fk = [s for s in LEGS if (s, "mid") in FX and FX[(s, "mid")][0]["valid"]]
        if fk:
            fxl = {fin: {s: L5.cut_leg(FX[(s, "mid")][1][fin], b) for s in fk} for fin in FX_FIN}
            W["fx_leg"] = {s: {fin: L5.money(fxl[fin][s], years) for fin in FX_FIN} for s in fk}
            W["fx_med"] = {fin: _med([W["fx_leg"][s][fin]["yearly"] for s in fk]) for fin in FX_FIN}
            W["fx7"] = {fin: L5.money(L5.joint(list(fxl[fin].values())), years) for fin in FX_FIN}
            W["fx7"]["orders"] = sum(l for s in fk for e, l in FX[(s, "mid")][0]["close_lv"] if e < b)
            W["fx7"]["floor_sum"] = {fin: sum(W["fx_leg"][s][fin]["floor"] for s in fk) for fin in FX_FIN}
            if ks:
                W["p8"] = {}
                for name, ff, fi in COMBOS:
                    IL = L5.joint([L5.cut_leg(IDX[s][0]["broker"][fi], b) for s in ks])
                    W["p8"][name] = L5.money(L5.joint(list(fxl[ff].values()) + [IL]), years)
                    W["p8"][name]["orders"] = W["fx7"]["orders"] + W["ix_leg"]["orders"]
                    W["p8"][name]["fx"] = ff
                    W["p8"][name]["ix"] = fi
        W["n_fx"] = len(fk)
        R["win"][wn] = W
    return R


# ----------------------------------------------------------------------------- scoring
def score(R: dict) -> list:
    out = []
    W = R["win"].get("mid") or {}
    if not W.get("cfg") or "fx_med" not in W:
        return [(k, "NOT SCOREABLE", "the mid window is incomplete") for k, _p, _t in PRED]
    ma, ref_c, ref_b = W["med"]["a"], W["fx_med"]["c"], W["fx_med"]["b"]
    k1 = ma is not None and ref_c is not None and ma > ref_c + TIE * abs(ref_c)
    out.append(("K1", "HIT" if k1 else "MISS", "index (a) median yearly %s vs the median replica FX leg (c) %s (tie band +-%s): %s; against FX (b) "
                "median %s: %s; (c) index median %s, (b) %s, zero %s" % (
                    _f(ma), _f(ref_c), _f(TIE * abs(ref_c or 0), 4), "beats" if k1 else "does not beat", _f(ref_b),
                    "beats" if (ma is not None and ref_b is not None and ma > ref_b + TIE * abs(ref_b)) else "does not beat",
                    _f(W["med"]["c"]), _f(W["med"]["b"]), _f(W["med"].get("zero")))))
    ia, fc, fb = W["ix7"]["a"], W["fx7"]["c"], W["fx7"]["b"]
    k2 = ia["yearly"] is not None and fc["yearly"] is not None and ia["yearly"] < fc["yearly"] - TIE * abs(fc["yearly"])
    bind = L5._hour(ia["bind"]) if ia.get("bind") else None
    out.append(("K2", "HIT" if k2 else "MISS", "index 7-config account (a) %s (income %.0f, floor %.0f, binds %s) vs FX 7-leg (c) %s (income %.0f, "
                "floor %.0f): %s; vs FX (b) %s: %s; mechanism clause (binds in 2020-03): %s" % (
                    _f(ia["yearly"], 4), ia["income"], ia["floor"], bind, _f(fc["yearly"], 4), fc["income"], fc["floor"],
                    "loses" if k2 else "does not lose", _f(fb["yearly"], 4),
                    "loses" if ia["yearly"] < fb["yearly"] - TIE * abs(fb["yearly"]) else "does not lose",
                    "yes" if (bind or "")[:7] == "2020-03" else "no")))
    P = (R["fx"].get("mid") or {}).get("port")
    if P is None:
        out.append(("K3", "NOT SCOREABLE", "no FX mid portfolio"))
    else:
        d = P["b"]["yearly"] - P["c"]["yearly"]
        out.append(("K3", "HIT" if d > 0.02 else "MISS", "FX 7-leg mid account yearly (c) %s -> (b) %s: %+.4f (needs > +0.02); income %.0f -> %.0f, "
                    "floor %.0f -> %.0f (%s moved)" % (_f(P["c"]["yearly"], 4), _f(P["b"]["yearly"], 4), d, P["c"]["income"], P["b"]["income"],
                                                       P["c"]["floor"], P["b"]["floor"], P["half"])))
    hm = [s for s, r in W["cfg"].items() if r["half_a"] == "income"]
    fch = [abs(r["m"]["a"]["floor"] - r["m"]["c"]["floor"]) / r["m"]["c"]["floor"] for r in W["cfg"].values() if r["m"]["c"]["floor"] > 0]
    mf = _med(fch)
    k4 = len(hm) >= 5 and mf is not None and mf <= FLOOR_BARELY
    pa, pc = W["ix7"]["a"], W["ix7"]["c"]
    out.append(("K4", "HIT" if k4 else "MISS", "(a) vs (c) on mid: income half moved more on %d of %d configs (%s); median |d floor| / floor %s "
                "(barely = <= %.2f); index account income %.0f -> %.0f, floor %.0f -> %.0f" % (
                    len(hm), len(W["cfg"]), ", ".join(sorted(hm)) or "none", _f(mf, 4), FLOOR_BARELY, pc["income"], pa["income"],
                    pc["floor"], pa["floor"])))
    return out


# ----------------------------------------------------------------------------- tables
def _mrow(name: str, m: dict, wb: str, orders=None):
    return (name, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "trades": orders if orders is not None else m["trades"],
                   "cycles": m["trades"]},
            [{"profit": m["closed"], "closed": True, "close_time": wb}, {"profit": m["terminal"], "closed": False, "open_time": None}])


def verdict_tables(R: dict) -> list:
    import verdict_table as VT
    L = []
    for wn, wa, wb in WINDOWS:
        W = R["win"].get(wn) or {}
        for s in sorted(W.get("cfg", {})):
            r = W["cfg"][s]
            rows = [_mrow("control", r["m"]["c"], wb, r["orders"])] + [_mrow(FIN_NAME[f][:16], r["m"][f], wb, r["orders"]) for f in ("b", "a", "a13", "a23")]
            L.append(VT.render(rows, date_to=wb, deposit=1e18, title=(
                "T-657 US500 %s config, buy-only, %s..%s, 1:100, financing accrued: control = (c) Robo -8.6 Friday-night x3; arms (b) fair CFD "
                "= USD policy, (a) futures-like = USD - DY (1.8; 1.3 / 2.3 bounds). Costs: the replica's (re-quantized Dukascopy spread, the "
                "engine's FX commission default); the financing per the model (DEBT T-645 sessions / commission)." % (s, wa, wb))))
        if W.get("ix7"):
            rows = [_mrow("control", W["ix7"]["c"], wb, W["ix7"]["orders"])] + [_mrow(FIN_NAME[f][:16], W["ix7"][f], wb, W["ix7"]["orders"]) for f in ("b", "a")]
            L.append(VT.render(rows, date_to=wb, deposit=1e18, title="T-657 the 7 US500 configs on ONE account, %s..%s, 1:100: control (c), arms (b), (a)." % (wa, wb)))
        if W.get("fx7") and W.get("ix7"):
            rows = [_mrow("control", W["fx7"]["c"], wb, W["fx7"]["orders"]), _mrow("FX7 (b)", W["fx7"]["b"], wb, W["fx7"]["orders"])] + \
                   [_mrow("IX7 %s" % f, W["ix7"][f], wb, W["ix7"]["orders"]) for f in IDX_FIN]
            L.append(VT.render(rows, date_to=wb, deposit=1e18, title=(
                "T-657 K2 cross-check %s..%s: control = the FX 7-leg replica account under the engine's swap (c); rows: the same under (b), the "
                "US500 7-config account under (c) / (b) / (a). Different markets: a reference comparison, not a lever." % (wa, wb))))
        if W.get("p8"):
            rows = [_mrow("control", W["fx7"]["c"], wb, W["fx7"]["orders"]), _mrow("FX7 (b)", W["fx7"]["b"], wb, W["fx7"]["orders"])] + \
                   [_mrow("8L " + n, W["p8"][n], wb, W["p8"][n]["orders"]) for n, _a, _b in COMBOS]
            L.append(VT.render(rows, date_to=wb, deposit=1e18, title=(
                "T-657 %s..%s: the FX 7-leg replica account (control, engine swap (c)) against 8 legs = the 7 + ONE US500 index leg (the 7 "
                "configs at the T-655 broker-step lots: the first lot = 1/7 of the card's first knee rounded to the 0.01 volume step), "
                "FXx+IXy = FX financing x, index financing y; index margin 1:100." % (wa, wb))))
    for era in ERAS:
        F = R["fx"].get(era) or {}
        for s in LEGS:
            if s not in F.get("legs", {}):
                continue
            r = F["legs"][s]
            rows = [_mrow("control", r["m"]["c"], T.WINDOWS[era][1], r["orders"]), _mrow("(b) policy diff", r["m"]["b"], T.WINDOWS[era][1], r["orders"]),
                    _mrow("no swap", r["m"]["zero"], T.WINDOWS[era][1], r["orders"])]
            L.append(VT.render(rows, date_to=T.WINDOWS[era][1], deposit=1e18, title=(
                "T-657 FX %s %s %s..%s on the T-653 replica: control = the engine's swap (c, = the engine document to 0.1 percent); arms: (b) "
                "the plain policy differential, no markup; 'no swap' = the price income alone (decomposition, not a lever)." % (
                    s, era, T.WINDOWS[era][0], T.WINDOWS[era][1]))))
        P = F.get("port")
        if P:
            rows = [_mrow("control", P["c"], T.WINDOWS[era][1], P["orders"]), _mrow("(b) policy diff", P["b"], T.WINDOWS[era][1], P["orders"]),
                    _mrow("no swap", P["zero"], T.WINDOWS[era][1], P["orders"])]
            L.append(VT.render(rows, date_to=T.WINDOWS[era][1], deposit=1e18, title="T-657 FX 7-leg account %s on one account: (c) control, (b), no swap." % era))
    return L


# ----------------------------------------------------------------------------- rendering
def reading(R: dict) -> list:
    L = []
    for wn, wa, wb in WINDOWS:
        W = R["win"].get(wn) or {}
        if not W.get("cfg") or not W.get("fx7"):
            continue
        md = W["med"]
        ic, ib, ia = W["ix7"]["c"], W["ix7"]["b"], W["ix7"]["a"]
        L.append("  %s..%s INDEX: the median config earns %s under Robo (c), %s under a fair CFD (b), %s futures-like (a), %s with no financing; "
                 "the FX median leg %s (c) / %s (b). One account of 7 configs: %s / %s / %s against FX 7 legs %s (c) / %s (b). From (c) to (a) "
                 "the account's income goes %.0f -> %.0f (%+.0f) and its floor %.0f -> %.0f (%+.1f percent); it binds %s / %s." % (
                     wa, wb, _f(md["c"]), _f(md["b"]), _f(md["a"]), _f(md["zero"]), _f(W["fx_med"]["c"]), _f(W["fx_med"]["b"]),
                     _f(ic["yearly"]), _f(ib["yearly"]), _f(ia["yearly"]), _f(W["fx7"]["c"]["yearly"]), _f(W["fx7"]["b"]["yearly"]),
                     ic["income"], ia["income"], ia["income"] - ic["income"], ic["floor"], ia["floor"],
                     100.0 * (ia["floor"] - ic["floor"]) / ic["floor"] if ic["floor"] else float("nan"), L5._hour(ic["bind"]), L5._hour(ia["bind"])))
        if W.get("p8"):
            best = [(n, W["p8"][n]) for n, _a, _b in COMBOS]
            L.append("  %s..%s 8 LEGS: %s; FX 7 alone %s (c) / %s (b)." % (
                wa, wb, "; ".join("%s %s (binds %s)" % (n, _f(m["yearly"], 4), L5._hour(m["bind"])) for n, m in best),
                _f(W["fx7"]["c"]["yearly"], 4), _f(W["fx7"]["b"]["yearly"], 4)))
    for era in ERAS:
        F = R["fx"].get(era) or {}
        P = F.get("port")
        if not P:
            continue
        ws = [F["legs"][s]["word"] for s in F["legs"]]
        sw_c = sum(F["legs"][s]["swap"]["c"]["long"] + F["legs"][s]["swap"]["c"]["short"] for s in F["legs"])
        sw_b = sum(F["legs"][s]["swap"]["b"]["long"] + F["legs"][s]["swap"]["b"]["short"] for s in F["legs"])
        L.append("  FX %s: the 7 legs' net swap (closed baskets, both sides; + = earned) is %+.0f under the engine's table (c) and %+.0f at the plain differential (b); "
                 "the account %s -> %s (%+.4f), %s moved; per leg (b) won %d lost %d tie %d split %d; word %s." % (
                     era, sw_c, sw_b, _f(P["c"]["yearly"], 4), _f(P["b"]["yearly"], 4),
                     (P["b"]["yearly"] or 0) - (P["c"]["yearly"] or 0), P["half"], ws.count("won"), ws.count("lost"), ws.count("tie"),
                     ws.count("split"), F["law"]["verdict"]))
    return L


def _ym(m: dict) -> str:
    return "%s (%.0f / %.0f)" % (_f(m["yearly"]), m["income"], m["floor"])


def render(R: dict, now: str = "", mini_txt: list | None = None) -> str:
    L = []
    A = L.append
    A("ПРОИСХОЖДЕНИЕ: scripts/t657_fair_carry.py --report, %s (time by date); the T-653 replica (FINDINGS T-653.1) imported, never edited; the "
      "US500 runs of T-654 / T-655 rebuilt in logs/t657 (idx_<SYM>.npz), the FX cells on the replica (fx_<SYM>_<era>.json); zero engine." % now)
    A("")
    A("T-657: COST OF CARRY - THE SAME GRIDS UNDER FAIR FINANCING")
    A("")
    A("1. THE FINANCING MODELS (fixed in the script before any number; percent a year of the price, negative = paid)")
    A("  INDEX US500 (mode-5 shape: rate / 100 / 360 x price x lots x contract per night; nights = the 00:00 rollovers ending Mon..Fri, the")
    A("  Friday night (00:00 Saturday) x3 = Robo swap_rollover3days 5; margin 1:100 = Robo's 1 percent of notional; stop-out 50):")
    A("    (c) Robo as measured: long -8.6, short -1.8 (docs/reports/T645_index_probe.txt).")
    A("    (b) fair CFD: long -USD(night), short +USD(night); USD = Fed target-range midpoint of docs/data/cb_policy_rates.csv, no markup.")
    A("    (a) futures-like: long -(USD - DY), short +(USD - DY), DY = 1.8 constant (no dividend series on disk: DEBT T-657); DY 1.3 / 2.3 as")
    A("        bounds. Equivalent to a fair CFD that credits the dividend adjustment to a long. Short = the long with the sign flipped (stated;")
    A("        all runs are buy-only).")
    A("    Booking: the replica runs with swap 0, the financing is added per basket and accrued into the hourly floating (T-654's convention);")
    A("    '_noacc' = booked at the close only (the FX documents' convention). PIN: T-654's own convention (Thursday x3, -8.6, 1:20) reproduced.")
    A("  FX LEGS (the replica's machine books it per order at close, the engine's nights Mon-Wed, Fri x1, Thu x3):")
    A("    (c) the engine's swap points as the documents have them (tick_cache/<SYM>/spec.json; EURUSD -10 / +2.85 fallback), every era.")
    A("    (b) the plain policy differential: (r_base - r_quote) / 100 / 365 x mid x 100000 per lot per night in USD at the night's conversion")
    A("        (EUR = ECB deposit facility rate, T-537's proxy), the short the negative, no markup.")
    A("  NOT A PATH CHANGE: the engine's take line has no swap (T653_engine_spec.txt line 34), so financing is booked and never moves an")
    A("  open, add or take - shown in the mini-run and re-checked on every FX cell (same path under swap 0 / (c) / (b)).")
    A("")
    A("2. THE JUDGED MINI-RUN (before the long runs)")
    L.extend(mini_txt or ["  (not in this report run)"])
    A("")
    A("3. PINS")
    for wn, wa, wb in WINDOWS:
        W = R["win"].get(wn) or {}
        pins = [(s, r["pin"]) for s, r in sorted(W.get("cfg", {}).items()) if "pin" in r]
        if pins:
            A("  index %s..%s, T-654 convention (Thursday x3, -8.6, 1:20, accrued) against the T-654 cache: %d of %d reproduced to 1 USD (%s)" % (
                wa, wb, sum(1 for _s, p in pins if p["ok"]), len(pins),
                "; ".join("%s %.0f/%.0f vs %.0f/%.0f" % (s, p["income"], p["floor"], p["t654_income"], p["t654_floor"]) for s, p in pins)))
    for era in ERAS:
        F = R["fx"].get(era) or {}
        rows = F.get("legs", {})
        if rows:
            A("  FX %s: the (c) arm against the engine document - judged %d of 7 (gaps <= 0.001 on income, floor, baskets and the same path under "
              "swap 0 / (c) / (b)); not judged: %s; exact baskets %s" % (
                  era, F["n"], ", ".join(F["invalid"]) or "none",
                  " ".join("%s %s" % (s, _f((r["check"] or {}).get("exact", {}).get("share"), 4)) for s, r in rows.items())))
    A("")
    A("4. US500 BUY-ONLY PER CONFIG (yearly = liquidation income / years / piggy floor; (income / floor); trades = closed baskets, orders)")
    for wn, wa, wb in WINDOWS:
        W = R["win"].get(wn) or {}
        if not W.get("cfg"):
            continue
        A("  %s..%s (%.2f years), 1:100, accrued:" % (wa, wb, W["years"]))
        A("    %-7s %-24s %-24s %-24s %-24s %7s %7s  %-14s %-14s" % ("config", "(c) Robo", "(b) fair CFD", "(a) futures DY 1.8", "price only", "baskets",
                                                                "orders", "(b) vs (c)", "(a) vs (c)"))
        for s in sorted(W["cfg"]):
            r = W["cfg"][s]
            m = r["m"]
            A("    %-7s %-24s %-24s %-24s %-24s %7d %7d  %-14s %-14s" % (s, _ym(m["c"]), _ym(m["b"]), _ym(m["a"]), _ym(m["zero"]), m["c"]["trades"],
                                                                r["orders"], "%s/%s" % (r["word_b"], r["half_b"]), "%s/%s" % (r["word_a"], r["half_a"])))
        A("    median yearly: (c) %s  (b) %s  (a) %s  [DY 1.3 %s, 2.3 %s]  price only %s;  booked at close only (_noacc): (c) %s (b) %s (a) %s" % (
            _f(W["med"]["c"]), _f(W["med"]["b"]), _f(W["med"]["a"]), _f(W["med"]["a13"]), _f(W["med"]["a23"]), _f(W["med"]["zero"]),
            _f(W["med"].get("c_noacc")), _f(W["med"].get("b_noacc")), _f(W["med"].get("a_noacc"))))
        A("    floor date per config (a): %s" % "; ".join("%s %s" % (s, L5._hour(W["cfg"][s]["m"]["a"]["bind"])) for s in sorted(W["cfg"])))
        for f in ("b", "a"):
            A("    per-config word %s vs (c) (one US500 path, reference): %s" % (f, W["law"][f]["verdict"]))
    A("")
    A("5. US500 7 CONFIGS ON ONE ACCOUNT (1:100, accrued)")
    for wn, wa, wb in WINDOWS:
        W = R["win"].get(wn) or {}
        if not W.get("ix7"):
            continue
        A("  %s..%s:" % (wa, wb))
        for f in IDX_FIN:
            m = W["ix7"][f]
            A("    %-40s yearly %s income %9.0f floor %9.0f (sum of floors %9.0f, joint/sum %.2f) binds %s trades %d" % (
                FIN_NAME[f], _f(m["yearly"], 4), m["income"], m["floor"], W["ix7"]["floor_sum"][f],
                m["floor"] / W["ix7"]["floor_sum"][f] if W["ix7"]["floor_sum"][f] else float("nan"), L5._hour(m["bind"]), m["trades"]))
    A("")
    A("6. FX LEGS PER ERA ON THE REPLICA: (c) engine swap vs (b) plain policy differential")
    for era in ERAS:
        F = R["fx"].get(era) or {}
        if not F.get("legs"):
            continue
        A("  %s %s..%s:" % (era, T.WINDOWS[era][0], T.WINDOWS[era][1]))
        A("    %-7s %-26s %-26s %-26s %7s %7s %11s %11s %11s %11s %7s %-12s" % ("leg", "(c) engine swap", "(b) policy diff", "no swap", "baskets",
                                                                             "orders", "swap c long", "swap c shrt", "swap b long", "swap b shrt",
                                                                             "diff%", "(b) vs (c)"))
        for s in LEGS:
            if s not in F["legs"]:
                continue
            r = F["legs"][s]
            m = r["m"]
            A("    %-7s %-26s %-26s %-26s %7d %7d %11.0f %11.0f %11.0f %11.0f %7s %-12s" % (
                s, _ym(m["c"]), _ym(m["b"]), _ym(m["zero"]), r["baskets"], r["orders"], r["swap"]["c"]["long"], r["swap"]["c"]["short"],
                r["swap"]["b"]["long"], r["swap"]["b"]["short"], _f(r["diff"]["mean"], 2), "%s/%s" % (r["word"], r["half"])))
        ws = [F["legs"][s]["word"] for s in F["legs"]]
        A("    paired (b) vs (c): won %d lost %d tie %d split %d of %d; per-leg word: %s" % (
            ws.count("won"), ws.count("lost"), ws.count("tie"), ws.count("split"), len(ws), F["law"]["verdict"]))
        P = F.get("port")
        if P:
            A("    7-leg account: (c) %s  (b) %s  no swap %s; binds (c) %s (b) %s; %s, %s moved; trades %d, orders %d" % (
                _ym(P["c"]), _ym(P["b"]), _ym(P["zero"]), L5._hour(P["c"]["bind"]), L5._hour(P["b"]["bind"]), P["word"], P["half"],
                P["c"]["trades"], P["orders"]))
    A("")
    A("7. ONE ACCOUNT: FX 7 LEGS + ONE US500 LEG (T-655 broker-step lots), index margin 1:100")
    for wn, wa, wb in WINDOWS:
        W = R["win"].get(wn) or {}
        if not W.get("p8"):
            continue
        A("  %s..%s (FX legs = the replica mid run cut at the window end):" % (wa, wb))
        for f in FX_FIN:
            A("    FX7 %-38s %s binds %s trades %d" % (FX_NAME[f], _ym(W["fx7"][f]), L5._hour(W["fx7"][f]["bind"]), W["fx7"][f]["trades"]))
        for f in IDX_FIN:
            A("    IX leg %-38s %s binds %s trades %d" % (FIN_NAME[f], _ym(W["ix_leg"][f]), L5._hour(W["ix_leg"][f]["bind"]), W["ix_leg"][f]["trades"]))
        for n, ff, fi in COMBOS:
            m = W["p8"][n]
            ctl = W["fx7"][ff]
            A("    8 legs %-8s %s binds %s trades %d; against FX7 under the same FX financing (%s): %s (added income %+.0f, added floor %+.0f); "
              "against FX7 (c): %s" % (n, _ym(m), L5._hour(m["bind"]), m["trades"], ff, word(ctl, m), m["income"] - ctl["income"],
                                       m["floor"] - ctl["floor"], word(W["fx7"]["c"], m)))
    A("")
    A("8. PREDICTIONS (written 04.11.2026 20:52 before any number, docs/tasks.yaml T-657 predict_1104)")
    A("  scoring rules: " + SCORING)
    sc = {k: (st, txt) for k, st, txt in score(R)}
    for k, p, t in PRED:
        st, txt = sc.get(k, ("NOT SCOREABLE", ""))
        A("  %s p=%.2f %s -> %s: %s" % (k, p, t, st, txt))
    A("")
    A("9. READING (numbers from the sections above)")
    L.extend(reading(R))
    A("")
    A("10. IF FAIR TERMS WIN: WHERE SUCH TERMS EXIST (a question for the operator - nothing goes live, no venue was contacted or read)")
    A("  * Exchange index futures (CME E-mini / Micro E-mini S&P 500): the financing is inside the futures price (the basis = rate minus")
    A("    dividends, model (a)); the costs are exchange and broker fees per contract and a roll every quarter; the contract steps are coarse")
    A("    (a Micro is 5 USD per index point) - whether the grid's first knee fits the step is a sizing question to measure, not assume.")
    A("  * CFD brokers that publish index financing as a benchmark rate plus a stated markup and credit the dividend adjustment to a long")
    A("    (between (b) and (a) plus the markup): the markup and the dividend practice must be READ from the broker, as T-645 read Robo.")
    A("  * FX: brokers whose swap table follows the tom-next / policy differential with a small markup (ECN-style); the markup per pair is")
    A("    the quantity that matters, read from the broker's own table.")
    A("")
    A("11. CAVEATS (each says its kind)")
    A("  * DEBT T-662: the dividend yield of model (a) is a CONSTANT 1.8 percent a year (no S&P 500 dividend series on disk); the bounds")
    A("    1.3 / 2.3 are printed in section 4. A series needs a download the operator has not named.")
    A("  * READER: docs/reports/T657_reader_recount.txt (verdict NARROWED, 04.11 22:30); its corrections are in FINDINGS T-657.1.")
    A("  * DEBT T-645: the Robo index sessions and commission are not readable through the API; the replica pays the engine's FX commission")
    A("    default on the index and trades Dukascopy's sessions; whether Robo credits a dividend adjustment to a long is not recorded.")
    A("  * ГРАНИЦА КОРПУСА: one US500 path (2015-2022) with one crash; the 7 configs share it, so they are not 7 observations; the replica")
    A("    repeats the engine, not MT5 (whether the real EA's take reads the swap is not verified; the engine's does not).")
    A("  * ГРАНИЦА КОРПУСА (of the question as posed): the FX control (c) is TODAY's broker swap applied to every era, as the engine")
    A("    documents carry it (T-532 / T-537), so (b) - (c) on early and mid mixes TWO changes - the markup removed AND the rate world of those")
    A("    years (a pair whose carry today is large, e.g. USDJPY long, loses a subsidy it never had then). Only on ours (2022-06..2026-07) is")
    A("    the rate world close to the swap table's, and there (b) - (c) is mostly the markup. Section 6 prints both swap lines per side.")
    A("  * ГРАНИЦА КОРПУСА: the policy rate is not the rate a retail account is financed at: (b) and (a) are the floor of what any venue can")
    A("    charge, not a quote; the FX (b) uses the central-bank step function (EUR = deposit rate), not the tom-next market rate.")
    A("")
    A("12. THE TABLES (scripts/verdict_table.py)")
    for t in verdict_tables(R):
        A("")
        A(t)
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- self-test
def self_test() -> int:
    fails = []

    def check(cond, msg):
        print(("ok   " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # nights: Monday 2015-03-02 .. Monday 2015-03-09 -> 00:00 Tue, Wed, Thu, Fri, Sat; Saturday x3
    R, w = idx_nights(_ns("2015-03-02"), _ns("2015-03-09"))
    wd = ((R // DAY_NS) + 3) % 7
    check(wd.tolist() == [1, 2, 3, 4, 5] and w.tolist() == [1, 1, 1, 1, 3] and w.sum() == 7,
          "index nights: the rollovers ending Mon..Fri, the Friday night (00:00 Sat) x3, 7 a week (%s %s)" % (wd.tolist(), w.tolist()))
    # the night's USD rate = the rate one second before R (the Fed cut to 1.125 took effect 2020-03-04, to 0.125 on 2020-03-16)
    r = usd_rate(np.array([_ns("2020-03-04"), _ns("2020-03-05"), _ns("2020-03-17"), _ns("2019-12-01")]))
    check(np.allclose(r, [1.625, 1.125, 0.125, 1.625]), "USD of the night that ends at R (%s)" % r.tolist())
    Rq = np.array([_ns("2020-03-17")])
    check(idx_pct("c", "long", Rq)[0] == -8.6 and idx_pct("c", "short", Rq)[0] == -1.8 and abs(idx_pct("b", "long", Rq)[0] + 0.125) < 1e-12
          and abs(idx_pct("b", "short", Rq)[0] - 0.125) < 1e-12 and abs(idx_pct("a", "long", Rq)[0] - (1.8 - 0.125)) < 1e-12
          and abs(idx_pct("a", "short", Rq)[0] + (1.8 - 0.125)) < 1e-12 and abs(idx_pct("a", "long", Rq, dy=2.3)[0] - 2.175) < 1e-12,
          "models: (c) -8.6 / -1.8, (b) -USD / +USD, (a) -(USD - DY) / +(USD - DY): the long EARNS when USD < DY")
    # the index overlay on a synthetic tape through the REAL machine (t654's self-test card): Friday open, weekend, Monday close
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
    a = _ns("2015-03-06")                                        # Friday 00:00
    ts, px = [], []
    for d in (0, 3):                                             # Friday and Monday only (the weekend has no tick)
        for mnt in range(9 * 60, 23 * 60, 10):
            p = 2000.0 if (d == 0 and mnt < 12 * 60) else 1997.9
            if d == 3 and mnt >= 15 * 60:
                p = 2002.1
            ts.append(a + (d * 1440 + mnt) * 60 * NS)
            px.append(p)
    tape = {"tn": np.array(ts, dtype=np.int64), "bid": X.requant(np.array(px)), "ask": X.requant(np.array(px) + 0.3)}
    b_ns = a + 4 * DAY_NS
    tp0 = X.machine_tape(tape, a, b_ns, k, M)
    empty = T.build_rows(None, None, cfg, "long", False, False)
    nf = dict(adaptive=0, adx=0, vol=0, closed=1, ladder=1, shared=False, fallback=False)
    g0 = T.side_geo(tp0, cfg, "long", empty)
    r0 = T.pair_run(tp0, {"long": g0}, {"long": empty}, nf)["long"]
    check(r0["levels"].tolist() == [2], "synthetic: one basket of 2 knees from Friday to Monday (%s)" % r0["levels"].tolist())
    usd = 0.125                                                  # March 2015
    for model, pct in (("c", -8.6), ("b", -usd), ("a", DY - usd)):
        tp2 = idx_overlay_tp(tp0, a, b_ns, "long", model)
        sw = X.swap_post(tp2, r0, "long", "fin", pct=1.0)
        hand = pct / 100 / 360 * M * 3 * 0.03 * 1997.9           # one night: 00:00 Saturday x3, 0.03 FX lot open at bid 1997.9
        Rm, swc, swpts = idx_machine_swc(tp0, a, b_ns, "long", model)
        g1 = dict(g0, swR=Rm, swC=swc, swpts=swpts)
        r1 = T.pair_run(tp0, {"long": g1}, {"long": empty}, nf)["long"]
        same = all(np.array_equal(r0[key], r1[key]) for key in ("open", "close", "levels", "fl", "mg"))
        d = (r1["profit"] - r0["profit"]) - sw["basket"]
        check(same and abs(sw["basket"][0] - round(hand, 2)) <= 0.011 and np.abs(d).max() <= 0.021,
              "index %s: the Friday-night x3 by hand %.2f = post-hoc %.2f = the machine's own %.2f, the path unchanged" % (
                  model, hand, sw["basket"][0], (r1["profit"] - r0["profit"])[0]))
    # T-654's convention on the same basket charges the Monday 00:00 x1 instead (the pin row is its own convention)
    swp = X.swap_post(tp0, r0, "long", "7/wk")
    check(abs(swp["basket"][0] - round(-8.6 / 100 / 360 * M * 0.03 * 1997.9, 2)) <= 0.011,
          "pin convention: Mon 00:00 x1 under T-654's nights (%.2f)" % swp["basket"][0])
    # accrual: Monday 10:00 floating carries the Saturday x3
    tp2 = idx_overlay_tp(tp0, a, b_ns, "long", "a")
    sw = X.swap_post(tp2, r0, "long", "fin", pct=1.0)
    e = X._hour_last(tp0)
    hm = int(np.searchsorted(tp0["tn"][e], a + (3 * 1440 + 10 * 60) * 60 * NS))
    check(abs(sw["accrued"][hm] - (DY - usd) / 100 / 360 * M * 3 * 0.03 * 1997.9) < 1e-6 and sw["accrued"][0] == 0.0,
          "accrual: Monday's floating carries the weekend credit of (a) (%.4f); Friday's has none" % sw["accrued"][hm])
    ser = {"long": X.side_series(tp2, r0, "long", "fin", pct=1.0)}
    lg100, lg20 = X.arm_leg(tp2, ser, "buy", IDX_LEV), X.arm_leg(tp2, ser, "buy", 20)
    check(abs(max(h[2] for h in lg20["hours"]) - 5 * max(h[2] for h in lg100["hours"])) < 1e-9, "margin: 1:20 is five times 1:100")
    # FX (b) per lot per night by hand: EURUSD on 2012-07-12 00:00 (Thursday x3): EUR deposit 0.00 (cut 2012-07-11), USD 0.125
    Rf = np.array([_ns("2012-07-12")], dtype=np.int64)
    t_open = Rf[0] - 3600 * NS
    point = 1e-5
    bid = np.array([1.2, 1.2030])
    tn = np.array([t_open, Rf[0] + 3600 * NS], dtype=np.int64)
    tpf = {"tn": tn, "bid": bid, "ask": bid + 10 * point, "R": Rf, "w": np.array([3.0]),
           "conv": {"long": {"C": 1e5, "rate": np.array([1e5])}, "short": {"C": 1e5, "rate": np.array([1e5])}}}
    swc, diff = fx_fair_swc(tpf, "EURUSD", "long")
    hand = 3 * (1.2 + 1.2 + 10 * point) / 2 * (0.0 - 0.125) / 100 / 365 * 1e5
    check(abs(diff[0] + 0.125) < 1e-12 and abs(swc[1] - hand) < 1e-9 and abs(fx_fair_swc(tpf, "EURUSD", "short")[0][1] + hand) < 1e-9,
          "FX (b): EURUSD 2012-07-12 x3 = mid x (0.00 - 0.125) / 365 x 1e5 = %.4f per lot; the short the mirror" % hand)
    # ... booked by the REAL machine at the close, the path unchanged
    hours = tn // (3600 * NS)
    uh, hid = np.unique(hours, return_inverse=True)
    tpm = {"tn": tn, "bid": bid, "ask": bid + 10 * point, "rng": T._m1_range(tn, bid, point), "spr": np.full(2, 10, dtype=np.int64),
           "mod": ((tn // 60000000000) % 1440).astype(np.int64), "hid": hid.astype(np.int64), "H": int(uh.size), "N": 2, "point": point,
           "digits": 5, "t_end": int(tn[-1]) + 1, "hour_s": uh * 3600}
    gf = T.geometry(cfg, "long", {10}, {10}, {2001}, 2.0)
    gf.update({"buy": True, "C": 1e5, "lot0": 0.01, "b_step": 10, "b_take": 10, "b_mi": 2001, "swR": Rf, "swC": np.zeros(2), "swpts": 0.0})
    nf0 = dict(adaptive=0, adx=0, vol=0, closed=0)
    rz = T.side_run(tpm, gf, empty, nf0)
    rb = T.side_run(tpm, dict(gf, swC=swc, swpts=1.0 / point), empty, nf0)
    check(np.array_equal(rz["close"], rb["close"]) and abs((rb["profit"] - rz["profit"])[0] - round(0.01 * hand, 2)) < 1e-9,
          "FX (b) in the machine: one Thursday x3 booked at the close %.2f = round(0.01 lot x %.4f), the take on the same tick" % (
              (rb["profit"] - rz["profit"])[0], hand))
    # words and scoring on constructed results, both ways
    m = lambda y, i=100.0, f=1000.0: {"yearly": y, "income": i, "floor": f, "closed": i, "terminal": 0.0, "trades": 1, "bind": _ep("2020-03-23")}
    cfgs = {s: {"m": {"c": m(0.05, 100, 1000), "a": m(0.12, 240, 1020)}, "half_a": "income"} for s in LEGS}
    Rk = {"win": {"mid": {"cfg": cfgs, "med": {"a": 0.12, "c": 0.05, "b": 0.08, "zero": 0.13}, "fx_med": {"c": 0.087, "b": 0.10},
                          "ix7": {"a": m(0.04, 300, 7000), "c": m(0.02, 150, 7000)}, "fx7": {"c": m(0.05, 400, 8000), "b": m(0.08, 640, 8000)}}},
          "fx": {"mid": {"port": {"c": m(0.05, 400, 8000), "b": m(0.08, 640, 8000), "half": "income"}}}}
    sc = {k: st for k, st, _t in score(Rk)}
    check(sc == {"K1": "HIT", "K2": "HIT", "K3": "HIT", "K4": "HIT"}, "scoring: a constructed all-hit result (%s)" % sc)
    Rk["win"]["mid"]["med"]["a"] = 0.087
    Rk["win"]["mid"]["ix7"]["a"] = m(0.06, 300, 5000)
    Rk["fx"]["mid"]["port"]["b"] = m(0.065, 520, 8000)
    for s in LEGS:
        cfgs[s]["m"]["a"] = m(0.12, 240, 1500)
    sc = {k: st for k, st, _t in score(Rk)}
    check(sc == {"K1": "MISS", "K2": "MISS", "K3": "MISS", "K4": "MISS"}, "scoring: the tie band, a winning index account, +0.015 and a 50 "
          "percent floor move all miss (%s)" % sc)
    check(word(m(0.05), m(0.0505)) == "tie" and word(m(0.05), m(0.06)) == "won" and half(m(0.05, 100, 1000), m(0.06, 120, 1000)) == "income",
          "words: the t640 tie band and the half that moved")
    print("self-test: %d failure(s)" % len(fails))
    return 1 if fails else 0


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run-index", action="store_true")
    ap.add_argument("--run-fx", action="store_true")
    ap.add_argument("--symbols", default=",".join(LEGS))
    ap.add_argument("--eras", default=",".join(ERAS))
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--now", default="")
    ap.add_argument("--write", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    syms = tuple(s for s in a.symbols.split(",") if s)
    eras = tuple(e for e in a.eras.split(",") if e)
    if a.mini:
        m = mini()
        lines = judge_mini(m)
        print("\n".join(lines))
        os.makedirs(CACHE, exist_ok=True)
        with io.open(os.path.join(CACHE, "mini.json"), "w", encoding="utf-8") as f:
            json.dump({"lines": lines, "index": m["index"], "fx": {k: v for k, v in m["fx"].items()}}, f, ensure_ascii=False, indent=1, default=str)
        return 0 if lines[-1].endswith("own") else 1
    if a.run_index:
        idx_run(syms)
        return 0
    if a.run_fx:
        fx_run(syms, eras)
        return 0
    if a.report:
        mt = None
        p = os.path.join(CACHE, "mini.json")
        if os.path.exists(p):
            with io.open(p, encoding="utf-8") as f:
                mt = json.load(f)["lines"]
        R = compute()
        txt = render(R, now=a.now, mini_txt=mt)
        if a.write:
            with io.open(os.path.join(ROOT, a.write), "w", encoding="utf-8") as f:
                f.write(txt)
            print("[t657] wrote %s" % a.write)
        else:
            print(txt)
        with io.open(os.path.join(CACHE, "report.json"), "w", encoding="utf-8") as f:
            json.dump(R, f, ensure_ascii=False, indent=1, default=str)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
