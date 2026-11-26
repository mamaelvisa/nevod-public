"""T-599 Z9: THE SHAPE OF THE LOT LADDER IN THE HISTORY POOL - a zero-run observational read: do lot-shape covariates move the incidence of year-long baskets at a FIXED dose?

Why. T-594.2 (scripts/t594_geometry_hangs.py, FINDINGS T-594.2) fitted a Poisson model of hang incidence on the base step, the base take and the lot FACTOR only (RR 0.85 per +1 of the factor for
baskets of 365+ days). The fresh candidates f_ of the history pool (logs/t485_hist/pool) are UNSELECTED uniform draws over 16 geometry fields per pair (logs/t509/fresh_<SYM>.json), among them
mult_start, mult_stop, multi_lots_factor, multi_lots_level2_start and multi_lots_level2_corr on each side; everything else (max_lot_base, lots_base, the ceiling of 15 knees, tiers 3 and 4 off) is the
champion's. So the SHAPE of the lot ladder varies by lottery and nobody read it. W1 of the white-spot list (docs/reports/T599_white_spots.txt) asks whether the SHAPE of the deep lots matters at an EQUAL
DOSE; this read sizes that question before W1 spends ~32 worker-hours. It is a regression on a designed-random pool: no candidate is ranked or selected.

What. Every side of every document: the config of its side = the champion card config + the document's own config_patch (as T-594.2); the uncapped multipliers M(1..N) by
python_bridge/lot_tiers.cumulative_lot_multiplier; the capped ladder m(n) = min(M(n), max_lot_base) from knee 2 (0 = uncapped; the engine's lot rule as docs/reports/T599_lens_engine.txt 'lot(n>=2)'
states it); then the DOSE (the capped lot at knee N and the total capped volume over knees 1..N, in first lots), the CAP KNEE c (the first knee >= 2 where M(n) exceeds the cap; N+1 if never), the RAMP
(the knees on which the lot grows before c), the TIER-2 state (off / dead by mult_stop / dead behind the cap knee / live; 'live' is checked by an EFFECT test: the capped ladder against the same ladder
with the tier switched off), its slope, mult_start, the first step-up, mult_stop (flat / freezes the live tier / inert, by the same effect test) and the volume's centre of mass over the knees. The
outcomes are T-594.2's: per side-year (one side of one document over the nominal window) the baskets of >= 365 days and of >= 180 days and the days beyond day 180, the open baskets counted with their
life to the last tape hour (t594_geometry_hangs.rows_of_doc). The models are Poisson with the offset log(side-years) and a dummy per pair x side (t594_geometry_hangs.poisson_fit, cluster-robust over
documents); the intervals that count come from the BLOCK bootstrap of T-594 (blocks = pair x window x half-year of the open date, t594_ceiling_paired.halfyear / interval95): each side's exposure and events
are split by half-year, a resample draws blocks with replacement and the model is re-fitted (the point estimate is the side-level fit, which the split does not change).

Self-test: hand ladders (cap knee, dose, ramp, liveness on the raw and on the rounded ladder, K', the frame's mult_start classes), fabricated DOCUMENTS whose year-long baskets follow exact rate ratios
(a placebo state must read 1, a dead feature must be reported dead), the block bootstrap collapsing to the point on exact data, the resumable stores, the rule-based wording. Strict mutation check
(scripts/mutation_check.py, 17.10.2026): 35 of 36 mutants killed; the survivor (a resample that keeps a pair x side with no event) is equivalent in result - the 1e-9 ridge of poisson_fit keeps that
dummy finite, only the convergence is slower.

    python -X utf8 scripts/t599_pool_lot_shape.py --self-test
    python -X utf8 scripts/t599_pool_lot_shape.py --extract --cache <scratch>/z9_cache.jsonl [--max-seconds 540]   # resumable, ~0.4 s a document, ~17 minutes for pool + static twin
    python -X utf8 scripts/t599_pool_lot_shape.py --report --cache <scratch>/z9_cache.jsonl [--write] [--boot 1000]  # with no cache: extracts first (one process, no workers)
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import io
import json
import math
import os
import sys
import time

for _v in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_v, "1")                      # one process on one core: the engine runs beside this reader

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t594_geometry_hangs as G                          # rows_of_doc, poisson_fit, rate_ratios, select_files, real_base_of: imported read-only (the t594 instruments are frozen)
import t594_ceiling_paired as P                          # halfyear, interval95: the block of T-594's episode bootstrap
from python_bridge.lot_tiers import LotTierSettings, cumulative_lot_multiplier

POOL = G.POOL
STATIC = os.path.join(ROOT, "logs", "t485_hist", "static")
FRESH = os.path.join(ROOT, "logs", "t509", "fresh_%s.json")
OUT = os.path.join(ROOT, "docs", "reports", "T599_pool_lot_shape.txt")
WIN = {"2010": (dt.date(2010, 5, 20), dt.date(2014, 12, 1)), "2015": (dt.date(2015, 1, 20), dt.date(2022, 5, 1))}
ERA_NAME = {"2010": "early 2010-2014", "2015": "mid 2015-2022"}
HALF = 180.0                                             # 'days beyond day 180' = sum of (life - 180) over the baskets of 180 days or more (t594_lever_paired.stuck_days)
SLOTS = {"n180": 0, "n365": 1, "d180": 2}
OUTCOME_TEXT = {"n365": "baskets of >= 365 days", "n180": "baskets of >= 180 days", "d180": "days beyond day 180"}
LOT_FIELDS = ("mult_start_base", "multi_lots_factor_base", "multi_lots_level2_start_base", "multi_lots_level2_corr_base", "multi_lots_level3_base", "multi_lots_level3_corr_base",
              "mult4_base", "mult4_add_base", "mult_stop_base", "max_lot_base", "max_open_orders_base", "lots_base")
EPS = 1e-9
BOOT_N = 1000
BOOT_SEED = 5999                                         # T-599 Z9
FIT_TAG = "v3"                                           # bump when a covariate or a model changes: the saved fits of an older tag are not reused
FRAME_PAIRS = ("GBPCHF", "GBPCAD", "GBPNZD", "EURCAD", "USDJPY", "AUDCAD", "EURUSD", "NZDCHF", "NZDUSD", "USDCAD")
FRAME_N = 8                                              # the T-594 frame: the first 8 non-champion candidates of logs/t509/fresh_<SYM>.json
T5942 = {"n90": "step RR 0.90 [0.89, 0.91]; take RR 1.18 [1.16, 1.21]; lot factor RR 0.83 [0.80, 0.86]",
         "n365": "step RR 0.80 [0.79, 0.82]; take RR 1.15 [1.12, 1.19]; lot factor RR 0.85 [0.80, 0.91]"}     # docs/reports/T594_geometry_hangs.txt section (9), 4272 sides


# ---------------------------------------------------------------- the lot ladder of one side
def lot_fields(cfg: dict, side: str) -> dict:
    """The lot-ladder fields of one side (names without the side suffix); a missing field is an error, not a default (every champion card carries them all)."""
    out = {f: cfg.get("%s_%s" % (f, side)) for f in LOT_FIELDS}
    miss = [f for f, v in out.items() if v is None]
    if miss:
        raise KeyError("lot fields missing on the %s side: %s" % (side, ", ".join(miss)))
    out["mult_type"] = cfg.get("mult_type_base_%s" % side) or "last_order"
    out["gap_control"] = cfg.get("gap_control")
    out["currency_for_min_lot"] = cfg.get("currency_for_min_lot_base_%s" % side) or 0
    return out


def tier_settings(lf: dict, **override) -> LotTierSettings:
    v = dict(lf, **override)
    return LotTierSettings(multi_lots_level1=int(v["mult_start_base"] or 0), multi_lots_factor=float(v["multi_lots_factor_base"]),
                           multi_lots_level2=int(v["multi_lots_level2_start_base"] or 0), multi_lots_level2_corr=float(v["multi_lots_level2_corr_base"] or 0.0),
                           multi_lots_level3=int(v["multi_lots_level3_base"] or 0), multi_lots_level3_corr=float(v["multi_lots_level3_corr_base"] or 0.0),
                           mult4=int(v["mult4_base"] or 0), mult4_add=float(v["mult4_add_base"] or 0.0), mult_stop=int(v["mult_stop_base"] or 0))


def multipliers(lf: dict, n: int, **override) -> list:
    """The UNCAPPED lot multipliers M(1..n) of a side (lot(k) / first lot), python_bridge.lot_tiers.cumulative_lot_multiplier, raw (unrounded)."""
    s = tier_settings(lf, **override)
    mt = lf.get("mult_type") or "last_order"
    return [cumulative_lot_multiplier(s, k, mt) for k in range(1, n + 1)]


def capped(M: list, cap: float) -> list:
    """The capped ladder: knee 1 as it is, knees >= 2 at min(M, cap); cap <= 0 = uncapped (the engine caps knees >= 2 only)."""
    return [M[0]] + [min(x, cap) if cap and cap > 0 else x for x in M[1:]]


def rounded_first_lots(m: list, base: float) -> list:
    """The ladder as the engine sends it, in first lots: knee n >= 2 = floor(base x m(n) x 100 + 0.5) / 100 (lot_exp 2, rounded once at the end) over the first lot."""
    return [m[0]] + [math.floor(base * x * 100.0 + 0.5) / 100.0 / base for x in m[1:]]


def cap_knee(M: list, cap: float):
    """The first knee >= 2 whose UNCAPPED multiplier exceeds the cap; None when the cap is 0 or never binds within len(M) knees."""
    if not cap or cap <= 0:
        return None
    for k in range(2, len(M) + 1):
        if M[k - 1] > cap:
            return k
    return None


def matched_k(M: list, cap: float) -> int:
    """The largest K whose UNCAPPED K-knee volume (first lots) is at most the CAPPED len(M)-knee volume (W2's matched short ladder); len(M) when the cap never binds."""
    vcap = sum(capped(M, cap))
    acc, K = 0.0, 0
    for k, x in enumerate(M, 1):
        acc += x
        if acc <= vcap * (1.0 + 1e-12):
            K = k
        else:
            break
    return K


def _differs(a: list, b: list, tol: float = EPS) -> bool:
    return any(abs(x - y) > tol * max(1.0, abs(y)) for x, y in zip(a, b))


_SHAPES = {}


def shape_of(lf: dict) -> dict:
    """The shape covariates of one side (memoized by the fields): dose, cap knee, ramp, tier-2 state, mult_stop state, centre of the volume, liveness on the raw and on the rounded ladder."""
    key = json.dumps(lf, sort_keys=True)
    if key in _SHAPES:
        return _SHAPES[key]
    N, cap, base = int(lf["max_open_orders_base"]), float(lf["max_lot_base"] or 0.0), float(lf["lots_base"])
    L1, F = int(lf["mult_start_base"] or 0), float(lf["multi_lots_factor_base"])
    L2, c2, stop = int(lf["multi_lots_level2_start_base"] or 0), float(lf["multi_lots_level2_corr_base"] or 0.0), int(lf["mult_stop_base"] or 0)
    M = multipliers(lf, N)
    m = capped(M, cap)
    r = rounded_first_lots(m, base)
    c = cap_knee(M, cap)
    c_eff = c if c else N + 1
    flat = not _differs(m, [1.0] * N)
    grow = [k for k in range(2, N + 1) if M[k - 1] > M[k - 2] * (1.0 + EPS)]
    M_off = multipliers(lf, N, multi_lots_level2_start_base=0)
    m_off = capped(M_off, cap)
    c_off = cap_knee(M_off, cap) or N + 1                # the cap knee WITHOUT the tier: a tier that starts at or after it only lifts lots that are capped anyway
    m_free = capped(multipliers(lf, N, mult_stop_base=0), cap)
    t2_eff, t2_eff_r = _differs(m, m_off), _differs(r, rounded_first_lots(m_off, base))
    stop_eff, stop_eff_r = _differs(m, m_free), _differs(r, rounded_first_lots(m_free, base))
    if flat:
        t2 = "flat"
    elif L2 == 0:
        t2 = "off"
    elif L2 <= L1:
        t2 = "before start"                              # the engine's validate() refuses it; the fresh draws hold none
    elif L2 > N:
        t2 = "dead N"
    elif stop and stop < L2:
        t2 = "dead stop"
    elif L2 >= c_off:
        t2 = "dead cap"
    elif c2 == 0.0:
        t2 = "zero slope"
    elif not t2_eff_r:
        t2 = "rounded away"                              # live on the raw multipliers, but no lot the engine sends (0.01-lot rounding) changes: dead in the trading
    else:
        t2 = "live"
    vol = sum(m)
    out = {"N": N, "cap": cap, "base": base, "L1": L1, "F": F, "L2": L2, "c2": c2, "stop": stop, "flat": flat, "grow_ladder": not flat,
           "c": c, "c_eff": c_eff, "binds": c is not None, "vol": vol, "lotN": m[-1], "vol_r": sum(r), "lotN_r": r[-1],
           "ramp": sum(1 for k in grow if k < c_eff), "first_up": (M[L1 - 1] / M[L1 - 2]) if 2 <= L1 <= N else 1.0,
           "centre": sum(k * x for k, x in enumerate(m, 1)) / vol, "t2": t2, "t2_effect": t2_eff, "t2_effect_r": t2_eff_r, "stop_effect": stop_eff, "stop_effect_r": stop_eff_r,
           "frozen": t2 == "live" and stop_eff_r, "stop_state": "flat" if flat and stop and stop < L1 else ("freezes" if stop_eff_r else "inert"),
           "armed": (not flat) and L1 < L2 <= N and (stop == 0 or stop >= L2) and c2 > 0.0,       # INTENT TO TREAT: decided by drawn fields only (start, level2 start, stop), independent of F and of the cap

           "t34_armed": bool(int(lf["multi_lots_level3_base"] or 0) or int(lf["mult4_base"] or 0)), "kprime": matched_k(M, cap),
           "mult_type": lf.get("mult_type") or "last_order", "inc_lot": lf.get("gap_control") == "inc_lot", "mm": bool(lf.get("currency_for_min_lot"))}
    _SHAPES[key] = out
    return out


# ---------------------------------------------------------------- documents -> side records
def halfyears(era: str) -> list:
    """[(key 'YYYY-h', side-years)] of the nominal window of an era (h = 1 January-June, 2 July-December); the pieces sum to ERA_DAYS / 365.25."""
    w0, w1 = WIN[era]
    out = []
    for y in range(w0.year, w1.year + 1):
        for h, (a, b) in ((1, (dt.date(y, 1, 1), dt.date(y, 7, 1))), (2, (dt.date(y, 7, 1), dt.date(y + 1, 1, 1)))):
            lo, hi = max(a, w0), min(b, w1)
            if hi > lo:
                out.append(("%d-%d" % (y, h), (hi - lo).days / 365.25))
    return out


HALFYEARS = {e: halfyears(e) for e in WIN}


def doc_record(doc: dict, cfg: dict, sym: str, src: str, era: str, name: str, fname: str, dirtag: str = "pool") -> dict:
    """The compact record of one run document: per side the lot fields, the base step and take, the counts of baskets >= 90 / 180 / 365 days, the days beyond day 180, the same split by the half-year of the
    open date ({'YYYY-h': [n180, n365, d180]}), the long baskets with no open time, and T-594.2's two exposures (rows_of_doc) for the replica. Lives are rows_of_doc's (open baskets to the tape end)."""
    rows, expo = G.rows_of_doc(doc, cfg, sym, src, era)
    sides = {s: {"n90": 0, "n180": 0, "n365": 0, "n730": 0, "d180": 0.0, "hy": {}, "undated": [0, 0, 0.0], "baskets": 0, "lot": lot_fields(cfg, s),
                 "step": cfg.get("grid_step_base_pips_" + s), "take": cfg.get("take_proffit_base_pips_" + s)} for s in ("buy", "sell")}
    for r, c in zip(rows, doc["cycles_raw"]):
        sd = sides[r[G.SIDE]]
        sd["baskets"] += 1
        life = r[G.LIFE]
        sd["n90"] += int(life >= G.LONG)
        if life < HALF:
            continue
        y365 = int(life >= G.YEAR)
        sd["n180"] += 1
        sd["n365"] += y365
        sd["n730"] += int(life >= G.TWO_YEARS)
        sd["d180"] += life - HALF
        h = sd["hy"].setdefault("%d-%d" % P.halfyear(c["open_time"]), [0, 0, 0.0]) if c.get("open_time") else sd["undated"]
        h[0] += 1
        h[1] += y365
        h[2] += life - HALF
    for e, s in zip(expo, ("buy", "sell")):
        if e[G.SIDE] != s or e[G.KNEES] != sides[s]["n90"] or e[G.WATCH] != sides[s]["n365"]:
            raise AssertionError("the side counts disagree with rows_of_doc's exposures: %s %s" % (fname, s))
    route = {"static": doc.get("static"), "arm": doc.get("arm"), "use_adx_gate": cfg.get("use_adx_gate"), "vol_ratio": [cfg.get("vol_ratio_min"), cfg.get("vol_ratio_max")]}
    return {"dir": dirtag, "file": fname, "sym": sym, "src": src, "era": era, "name": name, "expo": [list(e) for e in expo], "sides": sides, "route": route}


def extract(cache: str, sources: list, base_of, max_seconds: float = 1e9, reader=None, log=print) -> dict:
    """Append the records of the documents not yet in `cache` (JSON lines) and stop cleanly after `max_seconds`; `sources` = [(dir tag, directory, file names)]. Returns {'new', 'have', 'left'}."""
    reader = reader or (lambda p: json.load(gzip.open(p, "rt", encoding="utf-8")))
    have = set()
    if os.path.exists(cache):
        with io.open(cache, encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    rec = json.loads(ln)
                    have.add((rec["dir"], rec["file"]))
    todo = [(tag, d, f) for tag, d, files in sources for f in files if (tag, f) not in have]
    t0, new = time.time(), 0
    with io.open(cache, "a", encoding="utf-8", newline="\n") as out:
        for tag, d, f in todo:
            if time.time() - t0 > max_seconds:
                break
            sym, name, win = G.FILE_RX.match(f).groups()
            doc = reader(os.path.join(d, f))
            cfg = dict(base_of(sym), **(doc.get("config_patch") or {}))
            out.write(json.dumps(doc_record(doc, cfg, sym, name[0], win[:4], name, f, tag), separators=(",", ":")) + "\n")
            out.flush()
            new += 1
            if log and new % 200 == 0:
                log("[T-599 Z9] %d documents read this call (%.0f s), %d left" % (new, time.time() - t0, len(todo) - new))
    return {"new": new, "have": len(have), "left": len(todo) - new}


def load_cache(path: str) -> list:
    out, seen = [], set()
    with io.open(path, encoding="utf-8") as f:
        for ln in f:
            if ln.strip():
                rec = json.loads(ln)
                k = (rec["dir"], rec["file"])
                if k not in seen:
                    seen.add(k)
                    out.append(rec)
    return out


def side_rows(records: list, srcs=("f",), dirtag: str = "pool", keep=None) -> list:
    """One row per side: the record's counts and pieces, the shape of its ladder, the document id; `keep(record)` filters documents."""
    out = []
    for rec in records:
        if rec["dir"] != dirtag or rec["src"] not in srcs or (keep and not keep(rec)):
            continue
        for s in ("buy", "sell"):
            sd = rec["sides"][s]
            row = dict(shape_of(sd["lot"]))
            row.update(sym=rec["sym"], src=rec["src"], era=rec["era"], name=rec["name"], side=s, doc="%s/%s" % (rec["dir"], rec["file"]), years=G.ERA_DAYS[rec["era"]] / 365.25,
                       n90=sd["n90"], n180=sd["n180"], n365=sd["n365"], d180=sd["d180"], hy=sd["hy"], undated=sd["undated"], step=sd["step"], take=sd["take"], baskets=sd["baskets"])
            out.append(row)
    return out


# ---------------------------------------------------------------- covariates and models
COV =collections.OrderedDict([
    ("step", ("per doubling of the base step", lambda r: math.log2(r["step"]))),
    ("take", ("per doubling of the base take", lambda r: math.log2(r["take"]))),
    ("factor", ("per +1 of the drawn factor F (dead on flat ladders)", lambda r: r["F"])),
    ("factor|grow", ("per +1 of F on growing ladders (F - 1.75)", lambda r: (r["F"] - 1.75) * r["grow_ladder"])),
    ("flat", ("flat ladder (mult_stop below mult_start) vs growing", lambda r: float(r["flat"]))),
    ("start|grow", ("per knee of mult_start, growing ladders (- 5)", lambda r: (r["L1"] - 5) * r["grow_ladder"])),
    ("t2 live", ("tier 2 live vs off or dead, growing ladders", lambda r: float(r["t2"] == "live"))),
    ("slope|live", ("per +0.01 of the tier-2 slope where live (- 0.025)", lambda r: (r["c2"] - 0.025) / 0.01 * (r["t2"] == "live"))),
    ("t2 frozen", ("live tier 2 frozen by mult_stop", lambda r: float(r["frozen"]))),
    ("t2 armed (ITT)", ("tier 2 armed, not stopped (drawn fields only)", lambda r: float(r["armed"]))),
    ("slope|armed", ("per +0.01 of the tier-2 slope where armed (- 0.025)", lambda r: (r["c2"] - 0.025) / 0.01 * r["armed"])),
    ("PLACEBO dead stop", ("tier 2 dead by mult_stop (ladder = off ladder)", lambda r: float(r["t2"] == "dead stop"))),
    ("t2 dead cap", ("tier 2 dead behind the cap knee (nominal), vs off", lambda r: float(r["t2"] == "dead cap"))),
    ("t2 rounded away", ("tier 2 live on raw multipliers only, vs off", lambda r: float(r["t2"] == "rounded away"))),
    ("PLACEBO slope|dead", ("per +0.01 of the slope of a dead tier 2 (- 0.025)", lambda r: (r["c2"] - 0.025) / 0.01 * (r["t2"] in ("dead stop", "dead cap")))),
    ("dose vol", ("per doubling of the capped volume, knees 1..N", lambda r: math.log2(r["vol"]))),
    ("dose end", ("per doubling of the capped lot at knee N", lambda r: math.log2(r["lotN"]))),
    ("ramp|grow", ("per knee of the growth ramp, growing ladders (- 4)", lambda r: (r["ramp"] - 4) * r["grow_ladder"])),
    ("cap knee|grow", ("per knee of the cap knee (N+1 if never; - 8)", lambda r: (r["c_eff"] - 8) * r["grow_ladder"])),
    ("centre|grow", ("per knee of the volume's centre of mass (- 11)", lambda r: (r["centre"] - 11) * r["grow_ladder"])),
    ("ceiling", ("per doubling of the knee ceiling N", lambda r: math.log2(r["N"]))),
    ("t3/t4 armed", ("tier 3 or tier 4 armed", lambda r: float(r["t34_armed"]))),
])
SHAPE_E = ["flat", "start|grow", "t2 live", "slope|live", "t2 frozen", "PLACEBO dead stop"]
SPECS = collections.OrderedDict([
    ("B", ("T-594.2's covariates on the unselected f_ sides", ["step", "take", "factor"])),
    ("C", ("the design fields: T-594.2's model + the lot-shape states of the drawn fields", ["step", "take", "flat", "factor|grow", "start|grow", "t2 live", "slope|live", "t2 frozen",
                                                                                           "PLACEBO dead stop", "PLACEBO slope|dead", "t3/t4 armed"])),
    ("C2", ("the design fields, INTENT TO TREAT: tier 2 as drawn (armed and not stopped), whatever the cap does to it", ["step", "take", "flat", "factor|grow", "start|grow", "t2 armed (ITT)", "slope|armed"])),
    ("C3", ("the PURE PLACEBO: every tier-2 state against 'off' alone (no tier on any route)", ["step", "take", "flat", "factor|grow", "start|grow", "t2 live", "PLACEBO dead stop", "t2 dead cap",
                                                                                                  "t2 rounded away"])),
    ("D", ("the DOSE alone (the factor replaced by the capped volume and the end lot)", ["step", "take", "dose vol", "dose end", "flat"])),
    ("E", ("the dose + the SHAPE AT A FIXED DOSE (mult_start, tier 2, slope)", ["step", "take", "dose vol", "dose end"] + SHAPE_E)),
    ("E2", ("the dose + the RAMP LENGTH at a fixed dose", ["step", "take", "dose vol", "dose end", "flat", "ramp|grow", "t2 live", "slope|live", "t2 frozen"])),
    ("E3", ("the dose + the CAP KNEE at a fixed dose", ["step", "take", "dose vol", "dose end", "flat", "cap knee|grow", "t2 live", "slope|live", "t2 frozen"])),
    ("E4", ("the dose + the volume's CENTRE OF MASS at a fixed dose", ["step", "take", "dose vol", "dose end", "flat", "centre|grow", "t2 live", "slope|live", "t2 frozen"])),
])
SPEC_K = ["step", "take", "ceiling", "flat", "factor|grow", "start|grow", "t2 live", "slope|live", "t2 frozen"]
SPEC_S = ["step", "take", "dose vol", "flat", "start|grow", "t2 live"]


def within_var(x, groups) -> float:
    """The variance of x left after removing the mean of every group (pair x side): ~0 means the covariate does not vary inside any pair x side, so the dummies absorb it (DEAD for the model)."""
    acc = collections.defaultdict(list)
    for v, g in zip(x, groups):
        acc[g].append(v)
    n = sum(len(v) for v in acc.values())
    return sum(float(np.sum((np.asarray(v) - np.mean(v)) ** 2)) for v in acc.values()) / n if n else 0.0


def design(rows: list, covs: list) -> tuple:
    """(X, names, dead, collinear): constant, the covariates that vary inside a pair x side, a mid-era dummy when both eras are present, a dummy for every pair x side but the first."""
    groups = [(r["sym"], r["side"]) for r in rows]
    cols, names, dead, coll = [np.ones(len(rows))], ["const"], [], []
    for c in covs:
        x = np.array([COV[c][1](r) for r in rows], dtype=float)
        if within_var(x, groups) <= 1e-12:
            dead.append(c)
            continue
        trial = np.column_stack(cols + [x])
        if np.linalg.matrix_rank(trial) < trial.shape[1]:
            coll.append(c)
            continue
        cols.append(x)
        names.append(c)
    eras = sorted({r["era"] for r in rows})
    tail, tnames = [], []
    if len(eras) > 1:
        tail.append(np.array([1.0 if r["era"] == eras[-1] else 0.0 for r in rows]))
        tnames.append("mid era")
    for pr in sorted(set(groups))[1:]:
        tail.append(np.array([1.0 if g == pr else 0.0 for g in groups]))
        tnames.append("pair %s %s" % pr)
    while True:                                          # with the era and pair x side dummies in: drop the LAST covariate until the matrix has full rank (named 'collinear')
        X = np.column_stack(cols + tail)
        if np.linalg.matrix_rank(X) == X.shape[1] or len(cols) == 1:
            break
        coll.append(names.pop())
        cols.pop()
    return X, names + tnames, dead, coll


def build_pieces(rows: list, slot: int) -> tuple:
    """(side index, block index, events, side-years, number of blocks, outside) per (side, half-year) piece: each side's nominal window split by half-year, its long baskets put in the half-year of their open
    date; a block = pair x window x half-year (T-594's episode). A long basket with no open time, or opened outside the window's half-years, goes to the nearest piece and is counted in `outside`."""
    blocks = {}
    ps, pb, py, pe = [], [], [], []
    outside = 0
    for i, r in enumerate(rows):
        hys = HALFYEARS[r["era"]]
        keys = [k for k, _y in hys]
        ev = {k: 0.0 for k in keys}
        for k, v in r["hy"].items():
            if k in ev:
                ev[k] += v[slot]
            else:
                outside += 1
                ev[keys[0] if k < keys[0] else keys[-1]] += v[slot]
        if r["undated"][0]:
            outside += r["undated"][0]
            ev[keys[0]] += r["undated"][slot]
        for k, yrs in hys:
            ps.append(i)
            pb.append(blocks.setdefault((r["sym"], r["era"], k), len(blocks)))
            py.append(ev[k])
            pe.append(yrs)
    return np.array(ps), np.array(pb), np.array(py, dtype=float), np.array(pe, dtype=float), len(blocks), outside


def irls(X, y, off, beta, iters: int = 60, tol: float = 1e-9) -> tuple:
    """The IRLS step of t594_geometry_hangs.poisson_fit (same ridge), warm-started at `beta`: (beta, converged)."""
    p = X.shape[1]
    ridge = 1e-9 * np.eye(p)
    for _ in range(iters):
        eta = X @ beta + off
        mu = np.exp(np.clip(eta, -30, 30))
        z = eta - off + (y - mu) / mu
        xw = X.T * mu
        new = np.linalg.solve(xw @ X + ridge, xw @ z)
        if np.max(np.abs(new - beta)) < tol:
            return new, True
        beta = new
    return beta, False


def boot_draws(X, pieces: tuple, beta, n_boot: int, seed: int, watch=None) -> tuple:
    """(draws, not converged, worst): the block bootstrap - draw as many blocks as there are, with replacement; a side's events and side-years are the block-weighted sums of its pieces; refit.
    `worst` = over the resamples that did not settle to 1e-9 in 60 IRLS steps, the largest size of one more step on the `watch` columns (the covariates): how unsettled the kept estimates are."""
    ps, pb, py, pe, nb = pieces[:5]
    grp = pieces[6] if len(pieces) > 6 else np.zeros(X.shape[0], dtype=int)
    n = X.shape[0]
    rng = np.random.default_rng(seed)
    out, bad, worst = [], 0, 0.0
    for _ in range(n_boot):
        w = np.bincount(rng.integers(0, nb, nb), minlength=nb).astype(float)[pb]
        yb = np.bincount(ps, weights=w * py, minlength=n)
        eb = np.bincount(ps, weights=w * pe, minlength=n)
        gev = np.bincount(grp, weights=yb)
        keep = (eb > 0) & (gev[grp] > 0)                  # a pair x side with no event in the resample carries no information on the covariates (its dummy would run to minus infinity): left out
        b, ok = irls(X[keep], yb[keep], np.log(eb[keep]), beta)
        if not ok:
            nxt, _ok = irls(X[keep], yb[keep], np.log(eb[keep]), b, iters=1)
            d = np.abs(nxt - b)
            worst = max(worst, float(d[watch].max()) if watch is not None and len(watch) else float(d.max()))
        out.append(b)
        bad += int(not ok)
    return np.array(out), bad, worst


def _fit(rows: list, covs: list, outcome: str, n_boot: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    """The model of one outcome: {'cov': {name: (RR, doc low, doc high, block low, block high)}, 'dead', 'collinear', 'n', 'events', 'blocks', 'nonconv', 'outside', 'no_events'}. RR per the unit
    of COV. A pair x side with no event in the sample is left out of the fit (its maximum-likelihood dummy is minus infinity; it says nothing about the covariates) and named in 'no_events'."""
    if len(rows) < 10:
        return {}
    tot = collections.defaultdict(float)
    for r in rows:
        tot[(r["sym"], r["side"])] += r[outcome]
    no_events = sorted("%s %s" % g for g, v in tot.items() if v <= 0)
    rows = [r for r in rows if tot[(r["sym"], r["side"])] > 0]
    if len(rows) < 10:
        return {}
    X, names, dead, coll = design(rows, covs)
    y = np.array([r[outcome] for r in rows], dtype=float)
    E = np.array([r["years"] for r in rows], dtype=float)
    docs = {}
    cl = [docs.setdefault(r["doc"], len(docs)) for r in rows]
    beta, se = G.poisson_fit(X, y, np.log(E), cl)
    pieces = build_pieces(rows, SLOTS[outcome])
    if abs(float(np.bincount(pieces[0], weights=pieces[2], minlength=len(rows)).sum()) - float(y.sum())) > 1e-6 * max(1.0, float(y.sum())):
        raise AssertionError("the pieces do not add up to the side counts")
    gid = {}
    grp = np.array([gid.setdefault((r["sym"], r["side"]), len(gid)) for r in rows])
    watch = [k for k, nm in enumerate(names) if nm in COV]
    draws, bad, worst = boot_draws(X, pieces + (grp,), beta, n_boot, seed, watch) if n_boot else (np.zeros((0, len(names))), 0, 0.0)
    out = {"cov": collections.OrderedDict(), "dead": dead, "collinear": coll, "n": len(rows), "events": float(y.sum()), "blocks": pieces[4], "nonconv": bad, "outside": pieces[5], "boot": n_boot,
           "no_events": no_events, "worst_step": worst}
    for k, nm in enumerate(names):
        if nm in COV:
            bl = P.interval95(sorted(np.exp(draws[:, k]).tolist())) if n_boot else (float("nan"), float("nan"))
            out["cov"][nm] = (float(np.exp(beta[k])), float(np.exp(beta[k] - 1.96 * se[k])), float(np.exp(beta[k] + 1.96 * se[k])), bl[0], bl[1])
    return out


def block_rate_ratio(rows: list, sel_a, sel_b, slot: int, n_boot: int = BOOT_N, seed: int = BOOT_SEED) -> tuple:
    """(rate of the sides in sel_a over the rate of those in sel_b, low, high, blocks): events and side-years summed per block (pair x window x half-year), the interval from the block bootstrap."""
    ps, pb, py, pe, nb, _o = build_pieces(rows, slot)
    A, B = np.zeros((nb, 2)), np.zeros((nb, 2))
    for i, b, yv, ev in zip(ps, pb, py, pe):
        if sel_a(rows[i]):
            A[b] += (yv, ev)
        elif sel_b(rows[i]):
            B[b] += (yv, ev)
    use = (A[:, 1] + B[:, 1]) > 0
    A, B = A[use], B[use]
    nb = len(A)

    def ratio(w):
        ea, eb = w @ A[:, 1], w @ B[:, 1]
        if ea <= 0 or eb <= 0 or w @ B[:, 0] <= 0:
            return float("nan")
        return (w @ A[:, 0] / ea) / (w @ B[:, 0] / eb)
    point = ratio(np.ones(nb)) if nb else float("nan")
    rng = np.random.default_rng(seed)
    rs = []
    for _ in range(n_boot if nb else 0):
        v = ratio(np.bincount(rng.integers(0, nb, nb), minlength=nb).astype(float))
        if v == v:
            rs.append(v)
    rs.sort()
    lo, hi = P.interval95(rs) if rs else (float("nan"), float("nan"))
    return point, lo, hi, nb


def dose_classes(rows: list) -> dict:
    """{id(row): 'flat' | 'T1' | 'T2' | 'T3'}: growing ladders cut in terciles of the capped volume WITHIN their pair x side (cut points from the distinct candidates of the pair x side)."""
    cand = collections.defaultdict(dict)
    for r in rows:
        if not r["flat"]:
            cand[(r["sym"], r["side"])][r["name"]] = r["vol"]
    cuts = {g: tuple(np.quantile(sorted(v.values()), [1 / 3.0, 2 / 3.0])) for g, v in cand.items()}
    out = {}
    for r in rows:
        if r["flat"]:
            out[id(r)] = "flat"
        else:
            q1, q2 = cuts[(r["sym"], r["side"])]
            out[id(r)] = "T1" if r["vol"] <= q1 else ("T2" if r["vol"] <= q2 else "T3")
    return out


# ---------------------------------------------------------------- the W2 / W4 unit counts (the T-594 frame)
def lst7_shift(lf: dict, side: str, shift_fn) -> dict:
    """The lot fields of a side after t514_lever_tournament.lot_shift_chain by max(0, 7 - mult_start) (lst7 = lt7 without the cap x4)."""
    cfg = {"%s_%s" % (k, side): v for k, v in lf.items() if k in LOT_FIELDS}
    d = max(0, 7 - int(lf["mult_start_base"] or 0))
    patch = shift_fn(cfg, side, d) if d > 0 else {}
    return dict(lf, **{k[: -len("_" + side)]: v for k, v in patch.items()})


def ms_class(starts: tuple) -> str:
    """The coordinator's mult_start rule for lst7 on one candidate (both sides): 'twin' when every side has mult_start >= 7 or < 2 (no shift), 'ls2' when every side has mult_start == 5 (shift 2), else 'new'."""
    if all(s >= 7 or s < 2 for s in starts):
        return "twin"
    if all(s == 5 for s in starts):
        return "ls2"
    return "new"


def frame_counts(pairs, base_of, fresh=FRESH, n: int = FRAME_N, shift_fn=None, loader=None) -> dict:
    """The T-594 frame: per side of the first `n` non-champion candidates of each pair, the cap knee c (None = cap 0 or never binds within N) and the matched K'; per candidate the lst7 classes by the
    mult_start rule and by the ladder (lst7's capped ladder against the twin's and against ls2's, both sides)."""
    loader = loader or (lambda p: json.load(io.open(p, encoding="utf-8")))
    sides, cands = [], []
    for sym in pairs:
        d = loader(fresh % sym)
        base = base_of(sym)
        for nm in [x for x in d["chosen"] if x != "champion"][:n]:
            cfg = dict(base, **d["patch"][nm])
            per = []
            for s in ("buy", "sell"):
                lf = lot_fields(cfg, s)
                N, cap = int(lf["max_open_orders_base"]), float(lf["max_lot_base"] or 0.0)
                M = multipliers(lf, N)
                c = cap_knee(M, cap)
                rec = {"sym": sym, "name": nm, "side": s, "c": c, "kprime": matched_k(M, cap), "start": int(lf["mult_start_base"] or 0), "N": N}
                if shift_fn:
                    twin = capped(M, cap)
                    l7 = lst7_shift(lf, s, shift_fn)
                    l2 = dict(lf, **{k[: -len("_" + s)]: v for k, v in shift_fn({"%s_%s" % (k, s): v for k, v in lf.items() if k in LOT_FIELDS}, s, 2).items()})
                    m7 = capped(multipliers(l7, N), cap)
                    rec["lst7_same_twin"] = not _differs(m7, twin)
                    rec["lst7_same_ls2"] = not _differs(m7, capped(multipliers(l2, N), cap))
                sides.append(rec)
                per.append(rec)
            cl = {"sym": sym, "name": nm, "rule": ms_class(tuple(p["start"] for p in per)), "new_w2": any(p["c"] is not None and p["c"] < p["kprime"] for p in per)}
            if shift_fn:
                cl["ladder"] = "twin" if all(p["lst7_same_twin"] for p in per) else ("ls2" if all(p["lst7_same_ls2"] for p in per) else "new")
            cands.append(cl)
    return {"sides": sides, "cands": cands}


def frame_lines(fc: dict, coordinator: str = None) -> list:
    S, C = fc["sides"], fc["cands"]
    never = [s for s in S if s["c"] is None]
    binds = [s for s in S if s["c"] is not None]
    lt, eq, gt = [s for s in binds if s["c"] < s["kprime"]], [s for s in binds if s["c"] == s["kprime"]], [s for s in binds if s["c"] > s["kprime"]]
    hist = lambda vals: " ".join("%s:%d" % (k, v) for k, v in sorted(collections.Counter(vals).items(), key=lambda kv: (kv[0] is None, kv[0] if kv[0] is not None else 0)))
    med = lambda vals: ("%g" % float(np.median(vals))) if vals else "-"
    L = ["", "7. UNIT COUNTS FOR W2 AND W4 (the T-594 frame: the first %d non-champion candidates of logs/t509/fresh_<SYM>.json on %d pairs = %d candidates, %d candidate sides; config = the champion card config + 'patch'[name];"
         % (FRAME_N, len({s["sym"] for s in S}), len(C), len(S)),
         "   lot_tiers multipliers, RAW (unrounded); c = the first knee >= 2 whose uncapped multiplier exceeds max_lot_base, None when the cap is 0 or never binds within N = max_open_orders_base;",
         "   K' = the largest K whose UNCAPPED K-knee volume in first lots is <= the CAPPED N-knee volume)",
         "  W2 (uncapped short ladder at matched volume): the cap never binds within N on %d sides (there K' = N, the arm is the twin itself); it binds on %d: c < K' on %d (an uncapped K'-knee ladder is NEW), c >= K' on %d"
         % (len(never), len(binds), len(lt), len(eq) + len(gt)),
         "     (of which c == K' on %d - strictly the uncapped K'-ladder then still differs at knee K' itself, the cap acts AT c - and c > K' on %d, where it IS the existing capped K'-knee ladder)" % (len(eq), len(gt)),
         "     candidates with at least one NEW side (c < K'): %d of %d" % (sum(1 for c in C if c["new_w2"]), len(C)),
         "     c on the binding sides: median %s; histogram %s" % (med([s["c"] for s in binds]), hist([s["c"] for s in binds])),
         "     K' on the binding sides: median %s; on all sides: median %s; histogram (all) %s" % (med([s["kprime"] for s in binds]), med([s["kprime"] for s in S]), hist([s["kprime"] for s in S])),
         "     K' in {6, 8, 10, 12} (a ceiling of the T-594 corpus) among the binding sides with c >= K': %d" % sum(1 for s in eq + gt if s["kprime"] in (6, 8, 10, 12)),
         "  W4 (lst7 = the lot chain shifted so that the multiplier starts at knee 7, cap unchanged): mult_start of the %d sides: %s" % (len(S), hist([s["start"] for s in S])),
         "     by the mult_start rule (every side >= 7 or < 2: lst7 == twin; every side == 5: lst7 == ls2): twin %d, ls2 %d, new %d of %d candidates"
         % tuple([sum(1 for c in C if c["rule"] == k) for k in ("twin", "ls2", "new")] + [len(C)])]
    if C and "ladder" in C[0]:
        L.append("     by the LADDER (t514 lot_shift_chain applied, capped ladders of both sides compared; a flat side stays flat): twin %d, ls2 %d, new %d; sides on which lst7 leaves the ladder as it is: %d of %d"
                 % (sum(1 for c in C if c["ladder"] == "twin"), sum(1 for c in C if c["ladder"] == "ls2"), sum(1 for c in C if c["ladder"] == "new"), sum(1 for s in S if s["lst7_same_twin"]), len(S)))
    if coordinator:
        L.append("     cross-check against the coordinator's own scratch count (%s): %s" % (coordinator, "AGREES" if coordinator_match(fc, coordinator) else "DIFFERS - see the counts above"))
    return L


def coordinator_match(fc: dict, text: str) -> bool:
    S = fc["sides"]
    binds = [s for s in S if s["c"] is not None]
    got = "never %d binds %d lt %d ge %d" % (sum(1 for s in S if s["c"] is None), len(binds), sum(1 for s in binds if s["c"] < s["kprime"]), sum(1 for s in binds if s["c"] >= s["kprime"]))
    return got in text


# ---------------------------------------------------------------- rendering
def _num(x: float) -> str:
    return "nan" if x != x else (">99" if x >= 99.995 else "%.2f" % x)


def _cell(v: tuple, block: bool = True) -> str:
    rr, dlo, dhi, blo, bhi = v
    lo, hi = (blo, bhi) if block else (dlo, dhi)
    star = "*" if (lo == lo and hi == hi and (lo > 1.0 or hi < 1.0)) else " "
    return ("%s [%s, %s]%s" % (_num(rr), _num(lo), _num(hi), star)).ljust(21)


def spec_table(title: str, fits: list, covs: list) -> list:
    """One table: a row per covariate, a column per (label, fit)."""
    L = [title, "  %-20s | %-50s | " % ("covariate", "unit") + " | ".join("%-21s" % lab for lab, _f in fits)]
    for c in covs:
        cells = []
        for _lab, f in fits:
            if not f:
                cells.append("%-21s" % "-")
            elif c in f["cov"]:
                cells.append(_cell(f["cov"][c]))
            elif c in f["dead"]:
                cells.append("%-21s" % "DEAD (no variation)")
            elif c in f["collinear"]:
                cells.append("%-21s" % "collinear, dropped")
            else:
                cells.append("%-21s" % "-")
        L.append("  %-20s | %-50s | " % (c, COV[c][0]) + " | ".join(cells))
    L.append("  %-20s | %-50s | " % ("sides/events/blocks", "events = the outcome summed (days for d180)") + " | ".join(
        "%-21s" % (("%d/%.0f/%d" % (f["n"], f["events"], f["blocks"])) if f else "-") for _lab, f in fits))
    bad = [(lab, f["nonconv"], f["boot"], f.get("worst_step", float("nan"))) for lab, f in fits if f and f["nonconv"]]
    if bad:
        L.append("  resamples whose IRLS did not settle to 1e-9 in 60 steps (kept; one more step moves a covariate's log rate ratio by at most the number in brackets): "
                 + "; ".join("%s %d of %d [%.0e]" % b for b in bad))
    gone = [(lab, ", ".join(f.get("no_events") or [])) for lab, f in fits if f and f.get("no_events")]
    if gone:
        L.append("  pair x sides left out of the fit (no event of the outcome in the sample): " + "; ".join("%s: %s" % g for g in gone))
    return L


def ascii_ok(text: str) -> bool:
    """Every character is ASCII or Cyrillic (the provenance mark): no typographic minus, multiplication, approx, le/ge or plus-minus sign can be in the report."""
    return all(ord(ch) < 128 or 0x400 <= ord(ch) <= 0x4FF for ch in text)


def _pct(a, b) -> str:
    return "%d of %d (%.1f%%)" % (a, b, 100.0 * a / b) if b else "%d of 0" % a


def shares_lines(rows: list) -> list:
    """(d): the shares of the DISTINCT f_ candidate sides on which each shape feature is live, and the correlations of the covariates."""
    uniq = collections.OrderedDict()
    for r in rows:
        uniq.setdefault((r["sym"], r["name"], r["side"]), r)
    U = list(uniq.values())
    gr = [r for r in U if not r["flat"]]
    t2 = collections.Counter(r["t2"] for r in U)
    live = [r for r in U if r["t2"] == "live"]
    q = lambda vals: "median %g, quartiles %g-%g" % tuple(float(x) for x in np.quantile(vals, [0.5, 0.25, 0.75])) if vals else "-"
    L = ["", "1. THE DESIGN: WHAT VARIES IN THE f_ SIDES, AND HOW OFTEN EACH SHAPE FEATURE IS LIVE (distinct candidate sides; 'live' = it changes the capped ladder over knees 1..N; (d) of the brief)",
         "  distinct f_ candidate sides: %d (pairs %d); ceiling N: %s; lot cap: the champion's per pair x side (%s); first lot %s; mult_type %s; gap lot (inc_lot) on %d; balance-sized first lot on %d"
         % (len(U), len({r["sym"] for r in U}), dict(collections.Counter(r["N"] for r in U)), "%.2f..%.2f" % (min(r["cap"] for r in U), max(r["cap"] for r in U)),
            dict(collections.Counter(r["base"] for r in U)), dict(collections.Counter(r["mult_type"] for r in U)), sum(r["inc_lot"] for r in U), sum(r["mm"] for r in U)),
         "  FLAT ladders (mult_stop below mult_start: every knee at the first lot, the factor DEAD): %s" % _pct(sum(r["flat"] for r in U), len(U)),
         "  growing ladders: %d; of them the cap binds within N on %s; cap knee c %s; never binds (c = N+1): %d" % (len(gr), _pct(sum(r["binds"] for r in gr), len(gr)), q([r["c"] for r in gr if r["binds"]]), sum(1 for r in gr if not r["binds"])),
         "  growth ramp (knees on which the lot grows before the cap knee), growing ladders: %s; mult_start %s; first step-up = the drawn factor on %s" % (q([r["ramp"] for r in gr]), q([r["L1"] for r in gr]), _pct(sum(1 for r in gr if abs(r["first_up"] - r["F"]) < 1e-9), len(gr))),
         "  TIER 2 (level2 start + slope, both drawn): " + ", ".join("%s %d" % (k, t2.get(k, 0)) for k in ("live", "rounded away", "off", "dead stop", "dead cap", "dead N", "zero slope", "before start", "flat"))
         + " (of %d sides)" % len(U),
         "     live (it changes a lot the engine SENDS, after the 0.01-lot rounding) = %s of all sides, %s of the growing ones; 'rounded away' = live on the raw multipliers only (counted NOT live);"
         % (_pct(len(live), len(U)), _pct(len(live), len(gr))),
         "     the raw effect test agrees with the structural state (live or rounded away) on %s" % _pct(sum(1 for r in U if r["t2_effect"] == (r["t2"] in ("live", "rounded away", "before start"))), len(U)),
         "     the slope where live: %s; where rounded away: %s; live tier 2 frozen by mult_stop before the cap knee: %d"
         % (q([r["c2"] for r in live]), q([r["c2"] for r in U if r["t2"] == "rounded away"]), sum(r["frozen"] for r in live)),
         "     ARMED (intent to treat: growing, level2 start after mult_start and within N, not stopped before it): %s; of the armed, live %s, dead behind the cap %d, rounded away %d"
         % (_pct(sum(r["armed"] for r in U), len(U)), _pct(sum(1 for r in U if r["armed"] and r["t2"] == "live"), sum(r["armed"] for r in U)),
            sum(1 for r in U if r["armed"] and r["t2"] == "dead cap"), sum(1 for r in U if r["armed"] and r["t2"] == "rounded away")),
         "  mult_stop (rounded ladder): makes the ladder flat %d, freezes a live tier 2 %d, inert %d; its effect on the raw multipliers only: %d"
         % (tuple(sum(1 for r in U if r["stop_state"] == k) for k in ("flat", "freezes", "inert")) + (sum(1 for r in U if r["stop_effect"] and not r["stop_effect_r"] and not r["flat"]),)),
         "  tiers 3 and 4 armed: %d of %d sides (the champion's 0, not drawn): DEAD everywhere, not estimable" % (sum(r["t34_armed"] for r in U), len(U)),
         "  DOSE (raw, first lots): capped volume over knees 1..N %s (flat ladders %g); capped lot at knee N %s; the lot at knee N equals the cap on %s of the growing sides"
         % (q([r["vol"] for r in gr]), float(G.POOL_CEIL), q([r["lotN"] for r in gr]), _pct(sum(1 for r in gr if r["binds"]), len(gr))),
         "     raw against the engine's 0.01-lot rounding: volume differs by more than 5%% on %s sides; median |difference| %.1f%%"
         % (_pct(sum(1 for r in U if abs(r["vol_r"] - r["vol"]) > 0.05 * r["vol"]), len(U)), 100 * float(np.median([abs(r["vol_r"] - r["vol"]) / r["vol"] for r in U])))]
    keys = [("F", lambda r: r["F"]), ("start", lambda r: r["L1"]), ("slope", lambda r: r["c2"]), ("log2 vol", lambda r: math.log2(r["vol"])), ("log2 end", lambda r: math.log2(r["lotN"])),
            ("cap knee", lambda r: r["c_eff"]), ("ramp", lambda r: r["ramp"]), ("centre", lambda r: r["centre"]), ("t2 live", lambda r: float(r["t2"] == "live")), ("log2 step", lambda r: math.log2(r["step"]))]
    if len(gr) > 5:
        A = np.array([[f(r) for _k, f in keys] for r in gr])
        with np.errstate(invalid="ignore", divide="ignore"):
            C = np.corrcoef(A, rowvar=False)
        L.append("  CORRELATIONS (Pearson, %d growing distinct sides; drawn fields F, start, slope, step are independent by design, the DERIVED dose, cap knee, ramp and centre are functions of them):" % len(gr))
        L.append("    %-9s " % "" + " ".join("%8s" % k for k, _f in keys))
        for i, (k, _f) in enumerate(keys):
            L.append("    %-9s " % k + " ".join("%8.2f" % C[i, j] for j in range(len(keys))))
    return L


def tercile_lines(rows: list, n_boot: int, out: dict = None) -> list:
    """(c): baskets of >= 365 days per 100 side-years by dose class (flat; terciles of the capped volume within pair x side) x tier 2, with the live / not-live rate ratio inside each class."""
    cls = dose_classes(rows)
    L = ["", "5. THE PLAIN TABLE ((c) of the brief): baskets of >= 365 days per 100 SIDE-YEARS (and sides) by DOSE CLASS x TIER 2 (f_ sides, both windows; terciles of the capped volume over knees 1..N",
         "   are cut WITHIN each pair x side, so every pair x side sits in every tercile; T1 = the lowest third of the dose); the last column is the live / not-live rate ratio inside the class with the block interval;",
         "   it is CRUDE (pooled over pairs x sides, whose live share differs with their cap): the adjusted reading of the same question is spec E",
         "  dose class      | tier 2 not live          | tier 2 live              | all                      | live / not live [block 95%]"]
    for k in ("flat", "T1", "T2", "T3"):
        R = [r for r in rows if cls[id(r)] == k]
        if not R:
            L.append("  %-15s | no sides" % k)
            continue
        cells = []
        for sel in (lambda r: r["t2"] != "live", lambda r: r["t2"] == "live", lambda r: True):
            S = [r for r in R if sel(r)]
            ev, sy = sum(r["n365"] for r in S), sum(r["years"] for r in S)
            cells.append("%6s (%4d sides, %4d)" % (("%.1f" % (100.0 * ev / sy)) if sy else "-", len(S), ev))
        if k == "flat":
            rr = "- (tier 2 cannot live on a flat ladder)"
        else:
            p, lo, hi, nb = block_rate_ratio(R, lambda r: r["t2"] == "live", lambda r: r["t2"] != "live", SLOTS["n365"], n_boot)
            rr = "%.2f [%.2f, %.2f] over %d blocks" % (p, lo, hi, nb)
            if out is not None:
                out[k] = (p, lo, hi)
        L.append("  %-15s | %s | %s" % (k, " | ".join(cells), rr))
    for era in sorted(WIN):
        L.append("  by window, %s: " % ERA_NAME[era] + "; ".join("%s %s" % (k, ("%.1f" % (100.0 * sum(r["n365"] for r in rows if cls[id(r)] == k and r["era"] == era) / sum(r["years"] for r in rows if cls[id(r)] == k and r["era"] == era)))
                                                                     if any(cls[id(r)] == k and r["era"] == era for r in rows) else "-") for k in ("flat", "T1", "T2", "T3")))
    for k in ("T1", "T2", "T3"):
        R = [r for r in rows if cls[id(r)] == k]
        if R:
            L.append("  %s: capped volume %.1f-%.1f first lots (min-max over pairs x sides), tier 2 live on %s" % (k, min(r["vol"] for r in R), max(r["vol"] for r in R), _pct(sum(1 for r in R if r["t2"] == "live"), len(R))))
    return L


IDENT_R2 = {}
WEAK_R2 = 0.85                                           # a shape coordinate the dose block explains beyond this share is WEAK at a fixed dose


def identification_lines(rows: list) -> list:
    """How much of each shape coordinate is LEFT once the dose block (log2 capped volume, log2 end lot), the step, the take and the pair x side are fixed (distinct growing candidate sides): R2 and residual SD.
    A coordinate the dose explains almost fully is weakly identified at a fixed dose: its rate ratio rests on a sliver of variation and moves the dose coefficients with it."""
    U = [r for r in collections.OrderedDict(((r["sym"], r["name"], r["side"]), r) for r in rows).values() if not r["flat"]]
    if len(U) < 10:
        return []
    grp = sorted({(r["sym"], r["side"]) for r in U})
    D = np.column_stack([np.ones(len(U))] + [np.array([COV[c][1](r) for r in U]) for c in ("dose vol", "dose end", "step", "take")]
                        + [np.array([1.0 if (r["sym"], r["side"]) == g else 0.0 for r in U]) for g in grp[1:]])
    L = ["  IDENTIFICATION AT A FIXED DOSE (%d distinct growing sides): share of each coordinate explained by the dose block + step + take + pair x side, and what is left (residual SD in the coordinate's unit)" % len(U)]
    cells = []
    IDENT_R2.clear()
    for c in ("start|grow", "ramp|grow", "cap knee|grow", "centre|grow", "t2 live", "slope|live"):
        x = np.array([COV[c][1](r) for r in U])
        res = x - D @ np.linalg.lstsq(D, x, rcond=None)[0]
        r2 = 1.0 - res.var() / x.var() if x.var() > 0 else float("nan")
        IDENT_R2[c] = r2
        cells.append("%s R2 %.2f, left SD %.2f%s" % (c, r2, res.std(), " (WEAK)" if r2 > WEAK_R2 else ""))
    L.append("    " + "; ".join(cells))
    return L


def lopo(rows: list, key: str, outcome: str, keys: tuple) -> dict:
    """Leave one PAIR out (spec `key`, pooled, point estimates, no bootstrap): {covariate: (full RR, [(RR without the pair, pair), ...])}."""
    covs = SPECS[key][1]
    full = _fit(rows, covs, outcome, 0)
    if not full:
        return {}
    per = {k: [] for k in keys}
    for s in sorted({r["sym"] for r in rows}):
        f = _fit([r for r in rows if r["sym"] != s], covs, outcome, 0)
        for k in keys:
            if f and k in f["cov"]:
                per[k].append((f["cov"][k][0], s))
    return {"key": key, "outcome": outcome, "pairs": len({r["sym"] for r in rows}), "cov": {k: (full["cov"][k][0], per[k]) for k in keys if k in full["cov"] and per[k]}}


def lopo_lines(lp: dict) -> list:
    if not lp:
        return []
    L = ["", "  6c. LEAVE ONE PAIR OUT (spec %s, %s, pooled, point estimates): the rate ratio with each of the %d pairs removed in turn" % (lp["key"], OUTCOME_TEXT[lp["outcome"]], lp["pairs"])]
    for k, (fullv, per) in lp["cov"].items():
        v = sorted(per)
        far = max(per, key=lambda t: abs(math.log(t[0] / fullv)))
        L.append("    %-18s full %.3f; without one pair %.3f (without %s) .. %.3f (without %s); the largest move: without %s" % (k, fullv, v[0][0], v[0][1], v[-1][0], v[-1][1], far[1]))
    return L


def answer_lines(res: dict) -> list:
    """0. THE ANSWER in a few lines, by fixed rules from the fits (a covariate MOVES when its block interval excludes 1); the wording follows the numbers, no number is typed by hand."""
    F = res["fits"]

    def g(key, outc, era, cov):
        f = (F.get((key, outc)) or {}).get(era)
        return f["cov"].get(cov) if f else None

    def s(v):
        return ("%s [%s, %s]" % (_num(v[0]), _num(v[3]), _num(v[4]))) if v else "-"

    def moves(v):
        return bool(v) and (v[3] > 1.0 or v[4] < 1.0)
    st = [g("E", o, "pooled", "start|grow") for o in ("n365", "n180", "d180")]
    st_e, st_m = g("E", "n365", "2010", "start|grow"), g("E", "n365", "2015", "start|grow")
    t2 = [g("E", o, "pooled", "t2 live") for o in ("n365", "n180", "d180")]
    sl = g("E", "n365", "pooled", "slope|live")
    itt = g("C2", "n365", "pooled", "t2 armed (ITT)")
    pl = [g("E", o, "pooled", "PLACEBO dead stop") for o in ("n365", "n180", "d180")]
    pl0 = g("C3", "n365", "pooled", "PLACEBO dead stop")
    ramp = g("E2", "n365", "pooled", "ramp|grow")
    end, vol = g("D", "n365", "pooled", "dose end"), g("D", "n365", "pooled", "dose vol")
    flat, fb, fg = g("C", "n365", "pooled", "flat"), g("B", "n365", "pooled", "factor"), g("C", "n365", "pooled", "factor|grow")
    L = ["", "0. THE ANSWER (by fixed rules from the tables below; MOVES = the block interval excludes 1)"]
    if st[0]:
        L.append("  (1) WHERE THE LOT STARTS TO GROW, at a fixed dose: mult_start %s per knee later for year-long baskets, %s for baskets of 180+ days, %s for days beyond day 180 -> %s; early %s, mid %s%s."
                 % (s(st[0]), s(st[1]), s(st[2]), "MOVES in all three" if all(moves(v) for v in st) else "not resolved in all three", s(st_e), s(st_m),
                    "" if (st_m and moves(st_m)) else " (the mid window alone does not resolve it)"))
        if ramp:
            weak = [c.split("|")[0] for c, v in sorted((res.get("ident_r2") or {}).items()) if v == v and v > WEAK_R2]
            L.append("      The same coordinate read as the ramp length (spec E2): %s per knee of ramp (a longer, gentler climb to the cap -> more year-long baskets)%s." % (
                s(ramp), ("; WEAK at a fixed dose, not read (section 4, R2 above %.2f): %s" % (WEAK_R2, ", ".join(weak))) if weak else ""))
    if t2[0]:
        L.append("  (2) THE GROWTH LAW the pool draws (tier 2 = a positive slope on the factor from a drawn knee): at a fixed dose tier 2 live %s (year-long), %s (180+), %s (days), its slope %s per +0.01 -> %s;"
                 % (s(t2[0]), s(t2[1]), s(t2[2]), s(sl), "no effect of its own resolved" if not any(moves(v) for v in t2[:1] + [sl]) else "MOVES"))
        if itt:
            L.append("      as DRAWN (intent to treat, spec C2, at a fixed factor and start, so through the lots it adds): %s -> %s." % (s(itt), (
                "it lowers the year-long baskets through the DOSE it adds (at a fixed dose it does not move)" if not moves(t2[0]) else "it lowers the year-long baskets") if moves(itt) and itt[0] < 1.0
                else ("it RAISES them" if moves(itt) else "not resolved")))
            tr = res.get("tercile_rr") or {}
            if tr:
                L.append("      The plain table (section 5) reads live against not live inside the dose terciles: %s (CRUDE: pooled over pairs x sides, and a live tier sits on low-factor ladders, correlation %s);"
                         " the adjusted reading is the fixed-dose one above." % ("; ".join("%s %s" % (k, ("%.2f [%.2f, %.2f]" % v) if v[0] == v[0] else "-") for k, v in sorted(tr.items())),
                                                                            ("%.2f" % res["corr_f_live"]) if res.get("corr_f_live") is not None else "-"))
    if end:
        deep = moves(end) and end[0] < 1.0 and not (moves(vol) and vol[0] < 1.0)
        dc = res.get("design_counts") or {}
        L.append("  (3) THE DOSE (spec D): the capped lot at knee N %s per doubling, the capped volume %s per doubling at the same end lot%s" % (
            s(end), s(vol), ": it is the DEEP lot, not the total volume, that goes with fewer year-long baskets." if deep else "."))
        if dc:
            L.append("      Inside a pair x side the end lot moves only on the %d of %d growing sides whose ladder never reaches the champion's cap (and on the %d flat ones, which have their own term): a narrow basis."
                     % (dc["never"], dc["grow"], dc["flat"]))
    if flat and fb:
        L.append("  (4) FLAT LADDERS (mult_stop below mult_start; the drawn factor is DEAD on them): %s against a growing ladder at the same step and take; T-594.2's factor ratio on the f_ sides %s becomes %s on the growing ladders alone."
                 % (s(flat), s(fb), s(fg)))
    if pl[0]:
        moved = any(moves(v) for v in pl)
        L.append("  (5) THE PLACEBO (tier 2 dead by mult_stop: its ladder IS the off ladder on any route): %s, %s, %s for the three outcomes; against 'off' alone (spec C3) %s -> %s"
                 % (s(pl[0]), s(pl[1]), s(pl[2]), s(pl0), ("it MOVED by about %+.0f%%: a mechanically null binary contrast reads that much here, so a binary shape contrast of that size is NOT readable in this pool"
                                                            % (100.0 * (pl[0][0] - 1.0))) if moved else "it holds 1"))
        lp = (res.get("lopo") or {}).get("cov", {}).get("start|grow")
        graded = st[0] and st_e and st_m and st_e[0] < 1.0 and st_m[0] < 1.0 and lp and all(v < 1.0 for v, _p in lp[1])
        if moved:
            L.append("      (no mechanism is known: the engine's other uses of mult_stop are a question for core-digger, DEBT T-599 in section 8). " + (
                "The mult_start gradient is not a binary contrast: it is graded over 7 values, below 1 in both windows and with every single pair left out (6c); read it at its size, a few percent per knee."
                if graded else "The mult_start gradient does NOT hold below 1 in both windows and with every pair left out (6c): it is not readable beyond the placebo either."))
    return L


def verdict_lines(fits: dict) -> list:
    """0. The automatic reading of spec E (shape at a fixed dose) and of the placebo, by fixed rules: a covariate MOVES when its block interval excludes 1; the sign must agree in both windows."""
    L = []
    E = fits.get(("E", "n365"))
    if not E:
        return L
    pooled, early, mid = E.get("pooled"), E.get("2010"), E.get("2015")
    for c in ("dose vol", "dose end", "flat", "start|grow", "t2 live", "slope|live", "t2 frozen", "PLACEBO dead stop"):
        if not pooled or c not in pooled["cov"]:
            L.append("  %-18s : not estimable (%s)" % (c, "dead" if pooled and c in pooled["dead"] else "absent"))
            continue
        v = pooled["cov"][c]
        moves = v[3] > 1.0 or v[4] < 1.0
        signs = [f["cov"][c][0] > 1.0 for f in (early, mid) if f and c in f["cov"]]
        same = len(set(signs)) == 1 and len(signs) == 2
        L.append("  %-18s : pooled RR %.2f [%.2f, %.2f] -> %s; early %s, mid %s; sign %s in the two windows" % (
            c, v[0], v[3], v[4], "MOVES the year-long baskets" if moves else "no effect resolved (the interval holds 1)",
            ("%.2f" % early["cov"][c][0]) if early and c in early["cov"] else "-", ("%.2f" % mid["cov"][c][0]) if mid and c in mid["cov"] else "-", "the same" if same else "NOT the same"))
    return L


def reading_lines(res: dict) -> list:
    """0b. The numbers that carry the answer, pulled from the fits (no number is typed by hand): the factor as T-594.2 reads it, the dose, the shape at the same dose, the placebo, the static twin."""
    F = res["fits"]

    def g(key, outc, era, cov):
        f = (F.get((key, outc)) or {}).get(era)
        return f["cov"].get(cov) if f else None

    def s(v):
        return ("%s [%s, %s]" % (_num(v[0]), _num(v[3]), _num(v[4]))) if v else "-"

    def eras(key, outc, cov):
        return "early %s, mid %s" % (s(g(key, outc, "2010", cov)), s(g(key, outc, "2015", cov)))
    fs, fa = res.get("fit_s") or {}, res.get("fit_a") or {}
    return ["", "0b. THE NUMBERS THAT CARRY THE ANSWER (pooled over both windows unless named; RR [block 95%])",
            "  the factor as T-594.2 reads it (spec B, f_ only, year-long): %s per +1 (%s); on GROWING ladders only (spec C, flat ladders apart): %s; flat against growing (spec C): %s"
            % (s(g("B", "n365", "pooled", "factor")), eras("B", "n365", "factor"), s(g("C", "n365", "pooled", "factor|grow")), s(g("C", "n365", "pooled", "flat"))),
            "  the design fields (spec C, year-long): mult_start %s per knee; tier 2 LIVE (as treated) %s, its slope %s; INTENT TO TREAT (spec C2: armed and not stopped, drawn fields only) %s (%s), its slope %s"
            % (s(g("C", "n365", "pooled", "start|grow")), s(g("C", "n365", "pooled", "t2 live")), s(g("C", "n365", "pooled", "slope|live")), s(g("C2", "n365", "pooled", "t2 armed (ITT)")),
               eras("C2", "n365", "t2 armed (ITT)"), s(g("C2", "n365", "pooled", "slope|armed"))),
            "  the DOSE alone (spec D, year-long): capped volume %s per doubling (%s); end lot %s per doubling" % (s(g("D", "n365", "pooled", "dose vol")), eras("D", "n365", "dose vol"), s(g("D", "n365", "pooled", "dose end"))),
            "  at the SAME DOSE (spec E, year-long): mult_start %s per knee (%s); tier 2 live %s (%s); its slope %s per +0.01; frozen %s; PLACEBO dead stop %s"
            % (s(g("E", "n365", "pooled", "start|grow")), eras("E", "n365", "start|grow"), s(g("E", "n365", "pooled", "t2 live")), eras("E", "n365", "t2 live"), s(g("E", "n365", "pooled", "slope|live")),
               s(g("E", "n365", "pooled", "t2 frozen")), s(g("E", "n365", "pooled", "PLACEBO dead stop"))),
            "  the other coordinates of 'where the volume sits', each at the same dose (year-long): ramp (E2) %s per knee; cap knee (E3) %s per knee; centre of the volume (E4) %s per knee"
            % (s(g("E2", "n365", "pooled", "ramp|grow")), s(g("E3", "n365", "pooled", "cap knee|grow")), s(g("E4", "n365", "pooled", "centre|grow"))),
            "  the same at the same dose for baskets of >= 180 days: dose %s, mult_start %s, tier 2 live %s; for days beyond day 180: dose %s, mult_start %s, tier 2 live %s"
            % (s(g("E", "n180", "pooled", "dose vol")), s(g("E", "n180", "pooled", "start|grow")), s(g("E", "n180", "pooled", "t2 live")),
               s(g("E", "d180", "pooled", "dose vol")), s(g("E", "d180", "pooled", "start|grow")), s(g("E", "d180", "pooled", "t2 live"))),
            "  the STATIC twin (6b, %s sides) against the same candidates adaptive (%s sides): mult_start %s against %s; tier 2 live %s against %s; capped volume %s against %s; flat %s against %s"
            % (fs.get("n", 0), fa.get("n", 0), s((fs.get("cov") or {}).get("start|grow")), s((fa.get("cov") or {}).get("start|grow")), s((fs.get("cov") or {}).get("t2 live")),
               s((fa.get("cov") or {}).get("t2 live")), s((fs.get("cov") or {}).get("dose vol")), s((fa.get("cov") or {}).get("dose vol")), s((fs.get("cov") or {}).get("flat")),
               s((fa.get("cov") or {}).get("flat")))]


def render(res: dict, now: str = None) -> str:
    now = now or dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    fits = res["fits"]
    L = ["T-599 Z9: THE SHAPE OF THE LOT LADDER IN THE HISTORY POOL - year-long baskets against lot-shape covariates at a fixed dose (scripts/t599_pool_lot_shape.py, %s)" % now,
         "ПРОИСХОЖДЕНИЕ: written by scripts/t599_pool_lot_shape.py (T-599 Z9, zero new runs, one reading process) from the run documents of %s (gitignored; every number used is written out here): %s;"
         " configs = t514_lever_tournament.champion_card_config(sym) + each document's own config_patch; lot ladders by python_bridge/lot_tiers.cumulative_lot_multiplier; windows 2010-05-20..2014-12-01 and"
         " 2015-01-20..2022-05-01 (Dukascopy); no money is used; the W2/W4 counts read logs/t509/fresh_<SYM>.json." % (res["source"], res["counts"]),
         "READ WITH CARE: an OBSERVATIONAL association on RANDOM geometries (uniform draws, not deployable sets), on the ADAPTIVE route (the factor is rescaled every hour, the shape below is the NOMINAL one at",
         "vol ratio 1). It says where an experiment should look, it does not measure an arm. Rate ratios (RR) are per the unit named in each row; '*' = the BLOCK interval (pair x window x half-year of the open",
         "date, %d resamples, seed %d) excludes 1; the document-cluster interval of T-594.2 is narrower because it ignores that the candidates of a pair share the price episodes." % (res["boot"], BOOT_SEED),
         ]
    L += res.get("answer", [])
    L += ["", "0a. SPEC E COVARIATE BY COVARIATE (the dose + the shape at a fixed dose, year-long baskets; a covariate MOVES when its block interval excludes 1)"]
    L += verdict_lines(fits)
    L += res.get("reading", [])
    L += res["shares"]
    L += ["", "2. THE T-594.2 REPLICA (the same function on the same documents must give T-594.2's section (9): f_ + c_ documents of ceiling 15, document-cluster intervals)"]
    for slot, rr in res["replica"]:
        L.append("  %s: %s" % (slot, rr))
        L.append("     T-594.2 printed: %s" % T5942[slot])
    eras = ["2010", "2015", "pooled"]
    labs = [ERA_NAME.get(e, "pooled") for e in eras]
    L += ["", "3. RATE RATIOS PER COVARIATE ((a) of the brief), the unselected f_ sides, per window and pooled; the reference of a dummy is named in its row; PLACEBO rows must hold 1 (the dead tier's ladder IS the off ladder)"]
    for key in ("B", "C", "C2", "C3"):
        for outc in ("n365", "n180", "d180"):
            if (key, outc) in fits:
                L += [""] + spec_table("  SPEC %s - %s; outcome: %s per side-year" % (key, SPECS[key][0], OUTCOME_TEXT[outc]), [(lab, fits[(key, outc)].get(e)) for lab, e in zip(labs, eras)], SPECS[key][1])
    L += ["", "4. DOSE AGAINST SHAPE ((b) of the brief): the dose (log2 of the capped volume over knees 1..N and of the capped lot at knee N) in the model, F dropped (the dose carries it); each shape coordinate",
          "   is then the partial effect AT THE SAME DOSE. mult_start, ramp, cap knee and centre are four coordinates of one thing (where the volume sits), so each enters in its own spec, never together"]
    L += res.get("ident", [])
    for key in ("D", "E", "E2", "E3", "E4"):
        for outc in ("n365", "n180", "d180"):
            if (key, outc) in fits:
                L += [""] + spec_table("  SPEC %s - %s; outcome: %s per side-year" % (key, SPECS[key][0], OUTCOME_TEXT[outc]), [(lab, fits[(key, outc)].get(e)) for lab, e in zip(labs, eras)], SPECS[key][1])
    if ("E", "n365") in fits and fits[("E", "n365")].get("pooled"):
        f = fits[("E", "n365")]["pooled"]
        L.append("  spec E pooled, year-long baskets, the DOCUMENT-cluster intervals of T-594.2 for comparison: " + "; ".join("%s %s" % (c, _cell(v, block=False).strip()) for c, v in f["cov"].items()))
    L += res["terciles"]
    L += ["", "6. TWO ROBUSTNESS LINES"]
    L += [""] + spec_table("  6a. THE CEILING IN THE MODEL - f_ (ceiling 15) + k_ (the ceiling corpus: new random draws at ceilings 6, 8, 10, 12, %s), pooled; outcome: baskets of >= 365 days" % res["k_note"],
                           [("pooled", res["fit_k"])], SPEC_K)
    L += [""] + spec_table("  6b. STATIC TWIN (T-596: the same f_ candidates run on the STATIC route, the nominal shape is then the traded one) against the SAME candidates in the adaptive pool; pooled; year-long baskets",
                           [("static twin", res["fit_s"]), ("adaptive, same cands", res["fit_a"])], SPEC_S)
    L.append("  the static documents' route flags (document 'static', config use_adx_gate): %s" % ", ".join("%s: %d" % (k, v) for k, v in sorted((res.get("static_route") or {}).items(), key=str)))
    L += lopo_lines(res.get("lopo"))
    L += res["frame"]
    L += res["limits"]
    L += res["w1"]
    return "\n".join(L) + "\n"


LIMITS = [
    "", "8. LIMITS, EACH TYPED ((e) of the brief)",
    "  GRANICA KORPUSA  the candidates of one pair share ONE tape: their year-long baskets come from a few price episodes, so the effective sample is the half-year blocks (printed per table), not the",
    "                   sides; the block bootstrap carries this into the intervals, and no run can add episodes to 2010-2022.",
    "  GRANICA KORPUSA  one covariate set per side: a side keeps one geometry for the whole window, so a shape effect is read BETWEEN sides only, never as a change inside one side's history.",
    "  GRANICA KORPUSA  the rates are of RANDOM geometries, not of deployable sets: the f_ draws include steps of 2 pips and flat ladders no campaign would keep; a rate ratio here is a dependence, not a level.",
    "  GRANICA KORPUSA  the cap, the first lot and the ceiling are the champion's on every f_ side: the dose varies only through the drawn factor / start / tier 2 / mult_stop, the end lot equals the cap",
    "                   wherever the cap binds, and the shape can be read only inside that champion-cap family.",
    "  DEBT T-596       the documents are ADAPTIVE-route (factor = clamp(F / sqrt(vol ratio), 1, 3) every hour, the lot product recomputed with the current factor): the dose, the cap knee and 'dead behind the",
    "                   cap' are NOMINAL (vol ratio 1), a measurement error that pulls rate ratios toward 1; 'flat' and 'dead by mult_stop' do not depend on the factor and are exact on both routes. The",
    "                   static twin (6b) covers 2 pairs only; a static re-run of the f_ pool (owner T-596, the static twin of the pool) cures it.",
    "  DEBT T-434       the lots of the pool are 0.01-0.02 at knee 1, so the rounded ladder is a staircase (section 1 gives the raw-against-rounded gap); the W1 design (lots x10) cures it for an arm; owner T-434.",
    "  DEBT T-599       observational, not experimental: a shape coordinate at a fixed dose is an association across random draws; the decisive measurement is the W1 arm design (OFF-equality, equal-dose",
    "                   arms against their twin, paired by unit), owner T-599 (or the T-434 sub-task W1 names).",
    "  DEBT T-599       THE PLACEBO MOVED (section 0 (5)): sides whose tier 2 is dead by mult_stop - a ladder identical to the off ladder on any route - carry about 10 percent more long baskets. No mechanism",
    "                   is known to this lab session; the question goes to core-digger (below). Until it is answered a binary shape contrast of about 10 percent is not read as an effect of the shape.",
    "  DEBT T-594       the mid window has f_ documents on 7 pairs only (EURUSD, GBPNZD and NZDUSD were run on the early window only), so every mid column and the pooled fit lean on the early window for",
    "                   those three; running their 300 mid documents cures it (owner T-594, the hang program that reads this pool).",
    "  GRANICA KORPUSA  the end lot equals the champion's cap on most growing sides, so 'the deep lot' of the dose is identified inside a pair x side only by the ladders that never reach the cap (counted",
    "                   in section 0 (3)); no read of this pool can widen that - an arm that moves the end lot at a fixed volume (W1's solver) can.",
    "", "QUESTIONS FOR core-digger (owner T-599; the lab session may not read the engine)",
    "  Q1. Does mult_stop_base_<side> act anywhere in the engine besides the lot-factor clamp j = min(i, mult_stop) of python_bridge/lot_tiers.py (lt:77-78): the adaptive rows (policy / schedule: the row",
    "      rewrites mult_stop with the base and the bridge rejects values above 20), the margin pre-flight, the take-profit line, the depth gate, the per-side history driver? Needed for the failed placebo.",
    "  Q2. On the adaptive route, is the lot of a NEW knee of an open basket the product of f(i) over all its knees with the CURRENT hour's factor (so a tier that is 'dead behind the cap' at vol ratio 1",
    "      can come alive in a high-volatility hour, when the factor is divided by sqrt(vol ratio)), or the previous lot times the current f(n)? Needed to type the nominal shape's measurement error.",
]


def w1_lines(res: dict) -> list:
    """The data-driven half of section 9: what the numbers say W1 and W4 should do, by fixed rules (MOVES = the block interval excludes 1)."""
    F = res["fits"]

    def g(key, outc, cov):
        f = (F.get((key, outc)) or {}).get("pooled")
        return f["cov"].get(cov) if f else None

    def s(v):
        return ("%s [%s, %s]" % (_num(v[0]), _num(v[3]), _num(v[4]))) if v else "-"

    def moves(v):
        return bool(v) and (v[3] > 1.0 or v[4] < 1.0)
    st, ramp, t2, sl, end = g("E", "n365", "start|grow"), g("E2", "n365", "ramp|grow"), g("E", "n365", "t2 live"), g("E", "n365", "slope|live"), g("D", "n365", "dose end")
    L = ["  FOR W1 AND W4, FROM THE NUMBERS ABOVE (year-long baskets, pooled):"]
    if t2 and sl:
        if not moves(t2) and not moves(sl):
            L.append("    (a) the only growth law the pool draws beyond a constant factor - a positive tier-2 slope of 0-0.05 under the champion's cap - has NO effect of its own resolved at a fixed dose (live %s,"
                     " slope %s per +0.01). W1's arithmetic, concave and convex laws lie outside the drawn family: this neither confirms nor refutes them, but it gives no observational reason to expect a"
                     " large equal-dose effect from a mild change of the growth law." % (s(t2), s(sl)))
        else:
            L.append("    (a) the drawn tier-2 growth law MOVES at a fixed dose (live %s, slope %s per +0.01): W1's growth-law arms have an observational lead." % (s(t2), s(sl)))
    if st:
        if moves(st) and st[0] < 1.0:
            L.append("    (b) the coordinate that DOES carry an association at a fixed dose is where the climb starts: %s per knee later (the ramp %s per knee); over the drawn mult_start 2..8 it compounds to %.2f"
                     " at the same dose. The pool points at W4 (lst7: the start at knee 7 with the cap unchanged) before W1's laws." % (s(st), s(ramp), st[0] ** 6))
        else:
            L.append("    (b) where the climb starts carries no resolved association at a fixed dose (%s per knee): the pool gives W4 no lead." % s(st))
    if end and moves(end):
        L.append("    (c) the deep lot is a dose of its own (%s per doubling of the end lot at the same volume): an equal-dose arm must hold the END lot and the volume fixed together, as W1's solver does (both within"
                 " 3 percent); an arm matched on the volume alone would carry a dose effect into its shape verdict." % s(end))
    fc = res.get("frame_counts")
    if fc:
        C = fc["cands"]
        L.append("    (d) the frame of section 7: lst7 is a NEW ladder on %d of %d candidates by the ladder rule (%d by the mult_start rule); W2's uncapped short ladder is new on %d of %d."
                 % (sum(1 for c in C if c.get("ladder") == "new"), len(C), sum(1 for c in C if c["rule"] == "new"), sum(1 for c in C if c["new_w2"]), len(C)))
    L.append("    None of this touches W1's money prediction (income over floor within +-6 percent at equal dose): no money is read here.")
    return L
W1_TEXT = [
    "", "9. WHAT THIS CAN AND CANNOT SAY ABOUT W1",
    "  CAN: whether, across ~1.5 thousand unselected candidate sides, the ladders that differ in SHAPE at the same dose (where the lot starts to grow, whether tier 2 adds a slope, how long the ramp is,",
    "       where the volume's centre sits) carry a different incidence of year-long baskets and of days beyond day 180 - an association that points W1 at the coordinate worth an arm, and sizes it.",
    "  CANNOT: (1) measure an arm - W1's arms are laws the pool never drew (min_order arithmetic, a negative slope, tiers 3-4, an uncapped tail solved to an equal dose); the pool only draws a positive",
    "       tier-2 slope of 0-0.05 on top of a constant factor, under the champion's cap; (2) speak of the floor or of income - no money is read here; (3) separate shape from dose beyond the dose the",
    "       model holds fixed (two numbers: the capped volume and the end lot); (4) undo the adaptive route (DEBT T-596 above).",
]


# ---------------------------------------------------------------- the report run
class Budget(Exception):
    """The time budget of one call ran out: the fits done so far are in the store, call again."""


def analyse(records: list, n_boot: int, frame: dict = None, log=print, store: dict = None, save=None, budget: float = None) -> dict:
    """All tables of the report. Every bootstrapped fit goes through `store` (key 'spec|outcome|era|resamples'), saved by `save(store)` after each one, so that a run cut by `budget` seconds resumes."""
    store = {} if store is None else store
    t_start = time.time()

    def fit(rows, covs, outcome, n_boot_, key):
        k = "%s|%s|%d" % (FIT_TAG, key, n_boot_)
        if k not in store:
            if budget is not None and time.time() - t_start > budget:
                raise Budget(k)
            store[k] = _fit(rows, covs, outcome, n_boot_)
            if save:
                save(store)
        return store[k]
    f_rows = side_rows(records, ("f",))
    res = {"boot": n_boot, "fits": {}, "frame": frame_lines(frame, "never 44 binds 116 lt 105 ge 11") if frame else [], "frame_counts": frame}
    by_src = collections.Counter((r["dir"], r["src"], r["era"]) for r in records)
    res["counts"] = ", ".join("%s %s_ %s: %d" % (d, s, e, n) for (d, s, e), n in sorted(by_src.items()))
    res["source"] = "logs/t485_hist/pool and logs/t485_hist/static"
    res["shares"] = shares_lines(f_rows)
    # the replica of T-594.2: f_ + c_ documents of ceiling 15, G.rate_ratios on rows_of_doc's own exposures
    expo = [tuple(e) for rec in records if rec["dir"] == "pool" and rec["src"] in ("f", "c") and all(x[G.CEIL] == G.POOL_CEIL for x in rec["expo"]) for e in rec["expo"]]
    res["replica"] = []
    for slot, nm in ((G.KNEES, "n90"), (G.WATCH, "n365")):
        rr = G.rate_ratios(expo, slot)
        res["replica"].append((nm, ("%d sides, %d baskets: " % (rr["n"], rr["events"])) + "; ".join("%s RR %.2f [%.2f, %.2f]" % ((k,) + rr[k]) for k in ("step", "take", "lot factor")) if rr else "not enough sides"))
    t0 = time.time()
    for key, (title, covs) in SPECS.items():
        for outc in (("n365", "n180", "d180") if key in ("B", "C", "C2", "D", "E") else ("n365",)):
            res["fits"][(key, outc)] = {e: fit([r for r in f_rows if r["era"] == e], covs, outc, n_boot, "%s|%s|%s" % (key, outc, e)) for e in sorted(WIN)}
            res["fits"][(key, outc)]["pooled"] = fit(f_rows, covs, outc, n_boot, "%s|%s|pooled" % (key, outc))
            if log:
                log("[T-599 Z9] spec %s %s fitted (%.0f s)" % (key, outc, time.time() - t0))
    k_rows = side_rows(records, ("f", "k"))
    res["k_note"] = "%d k_ documents on %s" % (sum(1 for rec in records if rec["dir"] == "pool" and rec["src"] == "k"), ", ".join(sorted({rec["sym"] for rec in records if rec["src"] == "k"})))
    res["fit_k"] = fit(k_rows, SPEC_K, "n365", n_boot, "K|n365|pooled")
    st_rows = side_rows(records, ("f",), dirtag="static")
    names = {(r["sym"], r["name"], r["era"]) for r in st_rows}
    res["fit_s"] = fit(st_rows, SPEC_S, "n365", n_boot, "S|n365|static")
    res["fit_a"] = fit([r for r in f_rows if (r["sym"], r["name"], r["era"]) in names], SPEC_S, "n365", n_boot, "S|n365|adaptive")
    res["static_route"] = collections.Counter((rec["route"].get("static"), rec["route"].get("use_adx_gate")) for rec in records if rec["dir"] == "static")
    res["tercile_rr"] = {}
    res["terciles"] = tercile_lines(f_rows, n_boot, res["tercile_rr"])
    res["limits"] = LIMITS
    res["w1"] = W1_TEXT
    res["reading"] = reading_lines(res)
    res["ident"] = identification_lines(f_rows)
    res["ident_r2"] = dict(IDENT_R2)
    Ug = [r for r in collections.OrderedDict(((r["sym"], r["name"], r["side"]), r) for r in f_rows).values() if not r["flat"]]
    res["corr_f_live"] = float(np.corrcoef([r["F"] for r in Ug], [float(r["t2"] == "live") for r in Ug])[0, 1]) if len(Ug) > 5 else None
    res["lopo"] = lopo(f_rows, "E", "n365", ("start|grow", "t2 live", "PLACEBO dead stop", "dose end"))
    U = list(collections.OrderedDict(((r["sym"], r["name"], r["side"]), r) for r in f_rows).values())
    res["design_counts"] = {"grow": sum(1 for r in U if not r["flat"]), "never": sum(1 for r in U if not r["flat"] and not r["binds"]), "flat": sum(1 for r in U if r["flat"])}
    res["answer"] = answer_lines(res)
    res["w1"] = W1_TEXT + w1_lines(res)
    return res


def sources_of(pool: str = POOL, static: str = STATIC) -> list:
    """[(dir tag, directory, files)]: the pool's f_ first, then c_ and k_, then the static twin's f_ documents."""
    pf = G.select_files(os.listdir(pool))
    order = {"f": 0, "c": 1, "k": 2}
    pf = sorted(pf, key=lambda f: (order[G.FILE_RX.match(f).group(2)[0]], f))
    sf = [f for f in G.select_files(os.listdir(static)) if G.FILE_RX.match(f).group(2).startswith("f_")] if os.path.isdir(static) else []
    return [("pool", pool, pf), ("static", static, sf)]


# ---------------------------------------------------------------- self-test
def self_test() -> int:
    def check(cond, msg):
        if not cond:
            raise AssertionError(msg)

    def lf(**kw):
        d = {"mult_start_base": 3, "multi_lots_factor_base": 2.0, "multi_lots_level2_start_base": 0, "multi_lots_level2_corr_base": 0.0, "multi_lots_level3_base": 0, "multi_lots_level3_corr_base": 0.0,
             "mult4_base": 0, "mult4_add_base": 0.0, "mult_stop_base": 0, "max_lot_base": 10.0, "max_open_orders_base": 8, "lots_base": 0.02, "mult_type": "last_order", "gap_control": "op_stop", "currency_for_min_lot": 0}
        d.update(kw)
        return d
    close = lambda a, b, t=1e-9: all(abs(x - y) <= t for x, y in zip(a, b)) and len(a) == len(b)
    # (1) hand ladders. A: start 3, factor 2, cap 10, 8 knees: M = 1 1 2 4 8 16 32 64, capped 1 1 2 4 8 10 10 10
    A = lf()
    check(close(multipliers(A, 8), [1, 1, 2, 4, 8, 16, 32, 64]) and close(capped(multipliers(A, 8), 10.0), [1, 1, 2, 4, 8, 10, 10, 10]), "ladder A")
    sa = shape_of(A)
    check(sa["c"] == 6 and sa["c_eff"] == 6 and abs(sa["vol"] - 46.0) < 1e-12 and sa["lotN"] == 10.0 and sa["ramp"] == 3 and sa["first_up"] == 2.0 and sa["t2"] == "off" and not sa["flat"], sa)
    check(abs(sa["centre"] - 275.0 / 46.0) < 1e-12 and sa["kprime"] == 6 and sa["stop_state"] == "inert" and not sa["frozen"] and sa["vol_r"] == 46.0 and sa["lotN_r"] == 10.0, sa)   # 1+2+6+16+40+60+70+80 = 275; uncapped 32 <= 46 < 64
    # B: start 3, factor 1.5, tier 2 from knee 5 with slope 0.1, cap 20: f = 1, 1.5, 1.5, 1.6, 1.7, 1.8, 1.9 -> M = 1 1 1.5 2.25 3.6 6.12 11.016 20.9304: the cap binds at knee 8
    B = lf(multi_lots_factor_base=1.5, multi_lots_level2_start_base=5, multi_lots_level2_corr_base=0.1, max_lot_base=20.0)
    check(close(multipliers(B, 8), [1, 1, 1.5, 2.25, 3.6, 6.12, 11.016, 20.9304]), multipliers(B, 8))
    sb = shape_of(B)
    check(sb["c"] == 8 and sb["t2"] == "live" and sb["t2_effect"] and sb["ramp"] == 5 and abs(sb["vol"] - 46.486) < 1e-9 and sb["lotN"] == 20.0 and sb["first_up"] == 1.5 and not sb["frozen"], sb)
    # mult_stop 6 freezes the live tier: f = f(6) = 1.7 beyond knee 6 -> 10.404, 17.6868: the cap never binds within 8 knees
    sb6 = shape_of(dict(B, mult_stop_base=6))
    check(sb6["c"] is None and sb6["c_eff"] == 9 and sb6["t2"] == "live" and sb6["frozen"] and sb6["stop_state"] == "freezes" and sb6["ramp"] == 6 and abs(sb6["lotN"] - 17.6868) < 1e-9 and sb6["kprime"] == 8, sb6)
    # mult_stop 4 (below the tier start 5, at or above the start 3): tier 2 DEAD by the stop, the ladder IS the off ladder
    sb4 = shape_of(dict(B, mult_stop_base=4))
    check(sb4["t2"] == "dead stop" and not sb4["t2_effect"] and close(capped(multipliers(dict(B, mult_stop_base=4), 8), 20.0), capped(multipliers(dict(B, multi_lots_level2_start_base=0), 8), 20.0)), sb4)
    # mult_stop 2 (below the start): FLAT
    sb2 = shape_of(dict(B, mult_stop_base=2))
    check(sb2["flat"] and sb2["t2"] == "flat" and sb2["stop_state"] == "flat" and sb2["vol"] == 8.0 and sb2["lotN"] == 1.0 and sb2["ramp"] == 0 and sb2["c"] is None and sb2["first_up"] == 1.0, sb2)
    # C: dead behind the cap knee: start 2, factor 2.5, cap 10 -> M = 1 2.5 6.25 15.625: c = 4; the tier starts at knee 6
    Cc = lf(mult_start_base=2, multi_lots_factor_base=2.5, multi_lots_level2_start_base=6, multi_lots_level2_corr_base=0.05, max_open_orders_base=10, lots_base=0.01)
    sc = shape_of(Cc)
    check(sc["c"] == 4 and sc["t2"] == "dead cap" and not sc["t2_effect"] and abs(sc["vol"] - 79.75) < 1e-12 and sc["ramp"] == 2, sc)
    check([x["armed"] for x in (sa, sb, sb6, sb4, sb2, sc)] == [False, True, True, False, False, True], "intent to treat: armed by the drawn fields, whatever the cap does (C is armed and dead behind the cap)")
    # boundaries: a stop AT the tier start keeps one increment (live, frozen); a tier that lifts its own first knee over the cap is live (the off ladder reaches the cap one knee later)
    sb5 = shape_of(dict(B, mult_stop_base=5))
    check(sb5["t2"] == "live" and sb5["frozen"] and sb5["c"] is None and abs(sb5["lotN"] - 14.7456) < 1e-9, sb5)          # f = 1.6 from knee 5 on: 3.6, 5.76, 9.216, 14.7456
    sx = shape_of(lf(multi_lots_level2_start_base=5, multi_lots_level2_corr_base=0.6))                                   # off: 1 1 2 4 8 16 (cap knee 6); on: f(5) = 2.6 -> M(5) = 10.4 > 10 (cap knee 5 = the tier start)
    check(sx["c"] == 5 and sx["t2"] == "live" and sx["t2_effect_r"], sx)
    # a live tier whose mult_stop freeze is invisible after the rounding: frozen is judged on the lots the engine sends
    sz = shape_of(lf(mult_start_base=2, multi_lots_factor_base=1.6, multi_lots_level2_start_base=3, multi_lots_level2_corr_base=0.02, mult_stop_base=5, max_lot_base=0.0, max_open_orders_base=6, lots_base=0.01))
    check(sz["t2"] == "live" and sz["stop_effect"] and not sz["stop_effect_r"] and not sz["frozen"] and sz["stop_state"] == "inert", sz)   # knee 6: 11.714 (frozen) and 11.855 (free) both send 0.12
    check(not shape_of(lf(mult_start_base=5))["flat"] and shape_of(lf(mult_start_base=5))["c"] == 8, "a ladder flat for four knees that grows later is not flat")
    check(shape_of(lf(multi_lots_factor_base=1.5, multi_lots_level2_start_base=4, multi_lots_level2_corr_base=0.1, max_lot_base=20.0))["first_up"] == 1.5, "the first step-up is the one AT mult_start (the next is 1.6)")
    WIN["zz"] = (dt.date(2010, 1, 1), dt.date(2010, 7, 1))
    try:
        check(halfyears("zz") == [("2010-1", 181 / 365.25)], halfyears("zz"))                                             # a window that ends ON a half-year boundary has no empty piece
    finally:
        WIN.pop("zz")
    # live on the raw ladder, invisible after the 0.01-lot rounding: a slope of 0.001 at a first lot of 0.01
    sr = shape_of(lf(mult_start_base=2, multi_lots_factor_base=1.0, multi_lots_level2_start_base=3, multi_lots_level2_corr_base=0.001, max_lot_base=0.0, max_open_orders_base=4, lots_base=0.01))
    check(sr["t2"] == "rounded away" and sr["t2_effect"] and not sr["t2_effect_r"] and sr["c"] is None and sr["kprime"] == 4, sr)
    check(rounded_first_lots([1.0, 1.4, 2.6], 0.01) == [1.0, 1.0, 3.0] and rounded_first_lots([1.0, 1.6], 0.02) == [1.0, 1.5], "rounding to 0.01 lot")    # 0.014 -> 0.01; 0.026 -> 0.03; 0.032 -> 0.03
    check(cap_knee([1, 2, 4], 0) is None and cap_knee([1, 2, 4], 4) is None and cap_knee([1, 2, 4.1], 4) == 3 and cap_knee([1, 5], 4) == 2 and matched_k([1, 2, 4, 8], 0) == 4 and matched_k([1, 2, 4, 8], 3) == 3, "cap knee, K'")
    check(shape_of(lf(multi_lots_level3_base=6, multi_lots_level3_corr_base=0.01))["t34_armed"] and not sa["t34_armed"], "tiers 3/4")
    check(ms_class((7, 8)) == "twin" and ms_class((1, 9)) == "twin" and ms_class((5, 5)) == "ls2" and ms_class((5, 7)) == "new" and ms_class((3, 8)) == "new", "mult_start classes")
    # (2) half-years and the document record
    for e in WIN:
        check(abs(sum(y for _k, y in HALFYEARS[e]) - G.ERA_DAYS[e] / 365.25) < 1e-12, "half-years of %s" % e)
    check(HALFYEARS["2010"][0] == ("2010-1", 42 / 365.25) and HALFYEARS["2010"][-1][0] == "2014-2" and HALFYEARS["2015"][0] == ("2015-1", 162 / 365.25) and HALFYEARS["2015"][-1] == ("2022-1", 120 / 365.25), HALFYEARS["2010"][:1])
    base = {"grid_step_base_pips_buy": 8, "grid_step_base_pips_sell": 8, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 10, "gap_control": "op_stop"}
    for s in ("buy", "sell"):
        base.update({"%s_%s" % (k, s): v for k, v in lf().items() if k in LOT_FIELDS})
    cyc = [{"direction": 1, "levels": 8, "lifetime_hours": 400 * 24.0, "closed": False, "open_time": "2011-03-01T00:00:00"},
           {"direction": 1, "levels": 3, "lifetime_hours": 200 * 24.0, "closed": True, "open_time": "2011-08-01T00:00:00"},
           {"direction": 1, "levels": 2, "lifetime_hours": 100 * 24.0, "closed": True, "open_time": "2012-08-01T00:00:00"},
           {"direction": -1, "levels": 9, "lifetime_hours": 365 * 24.0, "closed": True, "open_time": "2013-02-01T00:00:00"},
           {"direction": -1, "levels": 9, "lifetime_hours": 179.9 * 24.0, "closed": True, "open_time": "2013-09-01T00:00:00"},
           {"direction": -1, "levels": 9, "lifetime_hours": 190 * 24.0, "closed": True}]
    rec = doc_record({"cycles_raw": cyc, "config_patch": {"mult_stop_base_sell": 2}}, dict(base, mult_stop_base_sell=2), "AAAAAA", "f", "2010", "f_00000001", "AAAAAA_f_00000001_2010-05-20_2014-12-01.json.gz")
    b_, s_ = rec["sides"]["buy"], rec["sides"]["sell"]
    check((b_["n90"], b_["n180"], b_["n365"], b_["d180"]) == (3, 2, 1, 240.0) and b_["hy"] == {"2011-1": [1, 1, 220.0], "2011-2": [1, 0, 20.0]} and b_["baskets"] == 3, b_)
    check((s_["n90"], s_["n180"], s_["n365"]) == (3, 2, 1) and abs(s_["d180"] - 195.0) < 1e-9 and s_["hy"] == {"2013-1": [1, 1, 185.0]} and s_["undated"] == [1, 0, 10.0] and s_["lot"]["mult_stop_base"] == 2, s_)
    import t594_lever_paired as LP
    rws, _e = G.rows_of_doc({"cycles_raw": cyc}, base, "AAAAAA", "f", "2010")
    check(abs(LP.stuck_days(rws, G) - (b_["d180"] + s_["d180"])) < 1e-9, "days beyond day 180 = t594_lever_paired.stuck_days")
    rr = side_rows([rec])
    check(len(rr) == 2 and rr[1]["flat"] and not rr[0]["flat"] and rr[0]["c"] == 6 and rr[0]["years"] == 1656 / 365.25, rr)
    ps, pb, py, pe, nb, outside = build_pieces(rr, SLOTS["d180"])
    check(nb == len(HALFYEARS["2010"]) and len(ps) == 2 * nb and abs(py.sum() - 435.0) < 1e-9 and outside == 1 and abs(pe.sum() - 2 * 1656 / 365.25) < 1e-9, (nb, py.sum(), outside))   # one undated basket of the sell side
    check(py[list(zip(ps, pb)).index((1, 0))] == 10.0, "an undated basket goes to the first half-year")
    ro = [dict(rr[0], hy={"2009-2": [1, 1, 5.0], "2023-1": [1, 1, 7.0], "2012-1": [1, 1, 3.0]}, undated=[0, 0, 0.0])]
    ps2, pb2, py2, _pe2, nb2, out2 = build_pieces(ro, SLOTS["d180"])
    check(out2 == 2 and py2[0] == 5.0 and py2[-1] == 7.0 and py2[[k for k, _y in HALFYEARS["2010"]].index("2012-1")] == 3.0, (py2, out2))   # before the window -> first piece, after it -> last
    # the block weights reach the exposure too: sides with DIFFERENT half-year profiles, exact rates -> every resample is exact (exposure left unweighted would break it)
    Xb = np.array([[1.0, x] for x in (0.0, 1.0, 2.0, 0.5, 1.5, 3.0)])
    lamb = np.exp(0.2 + 0.5 * Xb[:, 1])
    pcs = [(i, b, lamb[i] * (1 + (i + b) % 3), 1.0 + (i + b) % 3) for i in range(6) for b in range(4)]
    pk = (np.array([p[0] for p in pcs]), np.array([p[1] for p in pcs]), np.array([p[2] for p in pcs]), np.array([p[3] for p in pcs]), 4)
    drw, badb, _w = boot_draws(Xb, pk, np.array([0.2, 0.5]), 30, 7)
    check(badb == 0 and np.max(np.abs(drw - np.array([0.2, 0.5]))) < 1e-7, "block-weighted exposure")
    # extraction: resumable, records keyed by directory and file, the budget stops cleanly
    import tempfile
    tmp = os.path.join(tempfile.mkdtemp(), "z9.jsonl")
    files = ["AAAAAA_f_0000000%d_2010-05-20_2014-12-01.json.gz" % i for i in range(3)]
    docs = {os.path.join("P", f): {"cycles_raw": cyc, "config_patch": {"multi_lots_factor_base_buy": 1.5 + 0.1 * i}} for i, f in enumerate(files)}
    st = extract(tmp, [("pool", "P", files[:2])], lambda s: base, reader=lambda p: docs[p], log=None)
    st2 = extract(tmp, [("pool", "P", files), ("static", "P", files[:1])], lambda s: base, reader=lambda p: docs[p], log=None)
    st3 = extract(tmp, [("pool", "P", files)], lambda s: base, max_seconds=-1, reader=lambda p: docs[p], log=None)
    lc = load_cache(tmp)
    check(st == {"new": 2, "have": 0, "left": 0} and st2 == {"new": 2, "have": 2, "left": 0} and st3 == {"new": 0, "have": 4, "left": 0} and len(lc) == 4
          and abs(lc[2]["sides"]["buy"]["lot"]["multi_lots_factor_base"] - 1.7) < 1e-12, (st, st2, st3))
    check([x["dir"] for x in lc] == ["pool", "pool", "pool", "static"] and len(side_rows(lc)) == 6 and len(side_rows(lc, dirtag="static")) == 2, "directories apart")
    # (3) the fit: exact multiplicative data -> exact rate ratios, and a block bootstrap of exact pieces collapses to the point
    rng = np.random.default_rng(1)
    rows = []
    for i in range(240):
        r = {"sym": "S%d" % (i % 3), "side": "buy" if i % 2 else "sell", "era": "2010", "doc": "d%d" % (i // 2), "step": float(2 ** (1 + i % 4)), "take": 10.0, "F": 1.0 + (i % 5) * 0.3, "grow_ladder": True,
             "flat": False, "L1": 2 + i % 7, "t2": "live" if (i // 6) % 2 == 0 else "off", "c2": 0.01 * (i % 6), "frozen": False, "years": 1656 / 365.25, "hy": {}, "undated": [0, 0, 0.0]}
        lam = 2.0 * 0.5 ** math.log2(r["step"] / 2.0) * 1.3 ** (r["L1"] - 5) * (2.5 if r["t2"] == "live" else 1.0) * (1.4 if r["side"] == "sell" else 1.0)
        for k, yrs in HALFYEARS["2010"]:
            r["hy"][k] = [lam * yrs, lam * yrs, lam * yrs]                  # every piece exactly rate x side-years
        r["n180"] = r["n365"] = r["d180"] = lam * r["years"]
        rows.append(r)
    fx = _fit(rows, ["step", "start|grow", "t2 live", "t2 frozen"], "n365", n_boot=40)
    check(abs(fx["cov"]["step"][0] - 0.5) < 1e-6 and abs(fx["cov"]["start|grow"][0] - 1.3) < 1e-6 and abs(fx["cov"]["t2 live"][0] - 2.5) < 1e-6 and fx["dead"] == ["t2 frozen"], fx)
    check(all(abs(fx["cov"][c][3] - fx["cov"][c][0]) < 1e-5 and abs(fx["cov"][c][4] - fx["cov"][c][0]) < 1e-5 for c in fx["cov"]) and fx["nonconv"] == 0 and fx["blocks"] == 3 * len(HALFYEARS["2010"]),
          "exact pieces: every resample is fitted exactly, the block interval is the point")
    Xd, nmd, _d, _c = design(rows, ["step", "t2 live"])
    yd = np.array([r["n365"] for r in rows])
    b0, _s = G.poisson_fit(Xd, yd, np.log([r["years"] for r in rows]), list(range(len(rows))))
    b1, ok = irls(Xd, yd, np.log([r["years"] for r in rows]), np.zeros(Xd.shape[1]))
    check(ok and np.max(np.abs(b0 - b1)) < 1e-8 and nmd[:3] == ["const", "step", "t2 live"] and "pair S0 buy" not in nmd and "pair S0 sell" in nmd and len(nmd) == 3 + 5, (nmd, b0 - b1))
    check(within_var([1, 1, 2, 2], ["a", "a", "b", "b"]) == 0.0 and within_var([1, 2, 1, 2], ["a", "a", "b", "b"]) == 0.25, "within-group variance")
    # a pair x side with NO event is left out (its dummy has no finite maximum) and named; the other ratios stay exact, and the resamples converge
    zero = [dict(r, sym="S9", doc="z%d" % i, hy={k: [0.0, 0.0, 0.0] for k in r["hy"]}, n180=0.0, n365=0.0, d180=0.0) for i, r in enumerate(rows[:12])]
    fz = _fit(rows + zero, ["step", "start|grow", "t2 live"], "n365", n_boot=20)
    check(fz["no_events"] == ["S9 buy", "S9 sell"] and fz["n"] == len(rows) and abs(fz["cov"]["t2 live"][0] - 2.5) < 1e-6 and fz["nonconv"] == 0, fz)
    one = [dict(r, sym="S8", doc="o%d" % i, hy={k: ([3.0, 3.0, 3.0] if k == "2011-1" else [0.0, 0.0, 0.0]) for k in r["hy"]}, n180=3.0, n365=3.0, d180=3.0) for i, r in enumerate(rows[:12])]
    fo = _fit(rows + one, ["step", "start|grow", "t2 live"], "n365", n_boot=20)
    check(fo["nonconv"] == 0 and fo["no_events"] == [], fo)          # S8's baskets sit in ONE block: a resample without it leaves S8 empty, and S8 is then left out of THAT resample
    SPECS["TT"] = ("test", ["step", "start|grow", "t2 live"])
    try:
        lp = lopo(rows, "TT", "n365", ("step", "t2 live", "flat"))
    finally:
        SPECS.pop("TT")
    check(lp["pairs"] == 3 and set(lp["cov"]) == {"step", "t2 live"} and all(abs(v - 2.5) < 1e-6 for v, _p in lp["cov"]["t2 live"][1]) and len(lp["cov"]["step"][1]) == 3, lp)
    check(lopo_lines(lp)[1].startswith("  6c. LEAVE ONE PAIR OUT (spec TT") and "full 0.500" in lopo_lines(lp)[2], lopo_lines(lp))
    col = _fit(rows, ["step", "t2 live", "t2 live"], "n365", n_boot=0)
    check(col["collinear"] == ["t2 live"] and "t2 live" in col["cov"], "a covariate that adds no column is reported collinear")
    # noisy data: the block interval is a real interval around the point
    noisy = []
    for i, r in enumerate(rows):
        q = dict(r, hy={k: [v[0] * (1.6 if (j + i) % 3 == 0 else 0.5)] * 3 for j, (k, v) in enumerate(sorted(r["hy"].items()))})
        q["n180"] = q["n365"] = q["d180"] = sum(v[1] for v in q["hy"].values())
        noisy.append(q)
    SPECS["TT"] = ("test", ["step", "t2 live"])
    try:
        lpn = lopo(noisy, "TT", "n365", ("t2 live",))
    finally:
        SPECS.pop("TT")
    full_n = lpn["cov"]["t2 live"][0]
    check(sorted(p for _v, p in lpn["cov"]["t2 live"][1]) == ["S0", "S1", "S2"] and all(abs(v - full_n) > 1e-6 for v, _p in lpn["cov"]["t2 live"][1]), lpn)   # noisy data: each pair removed moves the ratio
    fn = _fit(noisy, ["step", "t2 live"], "n365", n_boot=200)
    check(fn["cov"]["t2 live"][3] <= fn["cov"]["t2 live"][0] <= fn["cov"]["t2 live"][4] and fn["cov"]["step"][3] < fn["cov"]["step"][4], fn)
    check(fn["cov"]["step"][1] < fn["cov"]["step"][0] < fn["cov"]["step"][2], "the document-cluster interval sits around the point")
    dq = [{"sym": "Q", "side": "buy", "name": "q%d" % i, "flat": False, "vol": v} for i, v in enumerate((10.0, 20.0, 30.0, 40.0))]
    check([dose_classes(dq)[id(r)] for r in dq] == ["T1", "T1", "T2", "T3"], "terciles: a volume ON the cut point belongs to the lower class")       # np.quantile of 4 values at 1/3 and 2/3 = 20 and 30
    # (4) END TO END on fabricated DOCUMENTS with integer year-long baskets: step 16 halves the rate, a live tier 2 doubles it, a flat ladder triples it, a tier dead by mult_stop leaves it (placebo 1)
    shapes = {"off": {}, "live": {"multi_lots_factor_base": 1.5, "multi_lots_level2_start_base": 5, "multi_lots_level2_corr_base": 0.1}, "flat": {"mult_stop_base": 2},
              "dstop": {"multi_lots_level2_start_base": 5, "multi_lots_level2_corr_base": 0.05, "mult_stop_base": 4}}
    mult = {"off": 1, "live": 2, "flat": 3, "dstop": 1}
    hk = [k for k, _y in HALFYEARS["2010"]]
    recs = []
    for step in (8, 16):
        for shp, patch in shapes.items():
            for rep in range(2):
                cp = {"grid_step_base_pips_buy": step, "grid_step_base_pips_sell": step}
                for s in ("buy", "sell"):
                    cp.update({"%s_%s" % (k, s): v for k, v in patch.items()})
                n = 4 * mult[shp] // (step // 8)
                cy = [{"direction": d, "levels": 8, "lifetime_hours": 400 * 24.0, "closed": True, "open_time": "%s-%02d-15T00:00:00" % (hk[(j + rep) % len(hk)][:4], 3 if hk[(j + rep) % len(hk)].endswith("1") else 9)}
                      for d in (1, -1) for j in range(n)] + [{"direction": 1, "levels": 1, "lifetime_hours": 5.0, "closed": True, "open_time": "2012-01-02T00:00:00"}]
                recs.append(doc_record({"cycles_raw": cy, "config_patch": cp}, dict(base, **cp), "AAAAAA", "f", "2010", "f_%s%d%d" % (shp, step, rep), "x"))
                recs[-1]["file"] = "AAAAAA_f_%08d_2010-05-20_2014-12-01.json.gz" % len(recs)
    er = side_rows(recs)
    check(collections.Counter(r["t2"] for r in er) == {"off": 8, "live": 8, "flat": 8, "dead stop": 8}, collections.Counter(r["t2"] for r in er))
    fe = _fit(er, ["step", "t2 live", "flat", "PLACEBO dead stop", "t2 frozen", "ceiling", "t3/t4 armed"], "n365", n_boot=50)
    check(abs(fe["cov"]["step"][0] - 0.5) < 1e-6 and abs(fe["cov"]["t2 live"][0] - 2.0) < 1e-6 and abs(fe["cov"]["flat"][0] - 3.0) < 1e-6 and abs(fe["cov"]["PLACEBO dead stop"][0] - 1.0) < 1e-6, fe)
    check(fe["dead"] == ["t2 frozen", "ceiling", "t3/t4 armed"] and fe["events"] == sum(r["n365"] for r in er) and fe["n"] == 32, fe)
    tx = spec_table("T", [("pooled", fe)], ["step", "t2 frozen", "t3/t4 armed"])
    check(tx[2].startswith("  step") and " 0.50 [" in tx[2] and "DEAD (no variation)" in tx[3] and "DEAD (no variation)" in tx[4], tx)
    cls = dose_classes(er)
    check(collections.Counter(cls.values())["flat"] == 8 and set(cls.values()) <= {"flat", "T1", "T2", "T3"}, cls)
    p, lo, hi, nbk = block_rate_ratio(er, lambda r: r["t2"] == "live", lambda r: r["t2"] == "off", SLOTS["n365"], 100)
    check(abs(p - 2.0) < 1e-9 and lo == lo and nbk == len(HALFYEARS["2010"]), (p, lo, hi, nbk))
    p2 = block_rate_ratio(er, lambda r: r["t2"] == "live", lambda r: r["t2"] in ("off", "dead stop"), SLOTS["n365"], 20)[0]
    check(abs(p2 - 2.0) < 1e-9, p2)                                                                        # 48 baskets over 8 sides against 48 over 16 sides: the exposures differ, the ratio is 2
    # (5) the W2 / W4 frame on a fabricated fresh file; t514's own lot_shift_chain moves the chain
    import t514_lever_tournament as K
    fresh = {"chosen": ["champion", "f_a", "f_b", "f_c", "f_d", "f_e"], "patch": {"f_a": {"mult_start_base_buy": 5, "mult_start_base_sell": 5}, "f_b": {"mult_start_base_buy": 7, "mult_start_base_sell": 8},
                                                                                    "f_c": {"mult_start_base_buy": 3, "mult_stop_base_sell": 2, "max_lot_base_buy": 0.0}, "f_d": {}, "f_e": {}}}
    fc = frame_counts(("AAAAAA",), lambda s: base, n=4, shift_fn=K.lot_shift_chain, loader=lambda p: fresh)
    sd = {(s["name"], s["side"]): s for s in fc["sides"]}
    check(len(fc["cands"]) == 4 and sd[("f_c", "buy")]["c"] is None and sd[("f_c", "buy")]["kprime"] == 8 and sd[("f_a", "buy")]["c"] == 8 and sd[("f_b", "sell")]["c"] is None, sd)   # start 5, F 2, cap 10: M(8) = 16 > 10
    check([c["rule"] for c in fc["cands"]] == ["ls2", "twin", "new", "new"] and [c["ladder"] for c in fc["cands"]] == ["ls2", "twin", "new", "new"] and sd[("f_c", "sell")]["lst7_same_twin"], fc["cands"])
    check(sd[("f_a", "buy")]["kprime"] == 7 and not sd[("f_c", "buy")]["lst7_same_twin"] and (sd[("f_d", "buy")]["c"], sd[("f_d", "buy")]["kprime"]) == (6, 6), sd)      # f_a: capped 28, uncapped 18 <= 28 < 34; f_d = ladder A
    check([c["new_w2"] for c in fc["cands"]] == [False, False, False, False], "c == K' is not a NEW uncapped ladder by the coordinator's rule (c < K')")
    fl = frame_lines(fc, "never 4 binds 4 lt 0 ge 4")
    check(any("never binds within N on 4 sides" in x and "binds on 4: c < K' on 0" in x for x in fl) and any("twin 1, ls2 1, new 2 of 4 candidates" in x for x in fl) and any("AGREES" in x for x in fl)
          and any("c == K' on 2" in x and "c > K' on 2" in x for x in fl), fl)
    check(any("DIFFERS" in x for x in frame_lines(fc, "never 44 binds 116 lt 105 ge 11")), "a different count is called a difference")
    # (5b) the resumable analysis: a budget that runs out raises Budget with the fits done so far in the store; a second call reuses them and finishes; the result is the same
    store, saves = {}, []
    st_recs = [dict(x, dir="static") for x in recs[:6]]
    try:
        analyse(recs + st_recs, 5, None, log=None, store=store, save=lambda s: saves.append(len(s)), budget=-1)
        check(False, "a spent budget must stop the analysis")
    except Budget:
        pass
    check(store == {} and saves == [], "nothing is fitted after the budget is spent")
    full = analyse(recs + st_recs, 5, None, log=None, store=store, save=lambda s: saves.append(len(s)))
    n_fits = len(store)
    again = analyse(recs + st_recs, 5, None, log=None, store=store, save=lambda s: saves.append(len(s)))
    check(n_fits == len(saves) == 5 * 3 * 3 + 4 * 3 + 3 and len(store) == n_fits and again["fits"] == full["fits"], (n_fits, len(saves)))      # B C C2 D E x 3 outcomes x 3 + C3 E2 E3 E4 x 3 + K S A
    check(abs(full["fits"][("B", "n365")]["pooled"]["cov"]["step"][0] - 0.5) < 1e-6 and full["fit_s"]["n"] == 12 and full["fit_a"]["n"] == 12 and full["fit_k"]["n"] == 32
          and "t2 live" in full["fits"][("E", "n365")]["pooled"]["collinear"], (full["fits"][("B", "n365")]["pooled"], full["fits"][("E", "n365")]["pooled"]["collinear"]))   # 4 ladders cannot carry spec E's ten columns: named collinear, not fitted
    # (5c) the answer block follows the numbers: a placebo that moves is called so with its size; the start gradient is called graded only when it is below 1 in both windows and in every leave-one-out
    def fa(rr, lo, hi):
        return {"cov": {k: (rr, lo, hi, lo, hi) for k in ("start|grow", "t2 live", "slope|live", "PLACEBO dead stop", "t2 armed (ITT)", "ramp|grow", "dose end", "dose vol", "flat", "factor", "factor|grow")}, "dead": [], "collinear": []}
    fits_a = {(k, o): {"2010": fa(0.9, 0.8, 0.95), "2015": fa(0.95, 0.9, 1.01), "pooled": fa(0.94, 0.9, 0.97)} for k in ("E", "C2", "C3", "D", "C", "B", "E2") for o in ("n365", "n180", "d180")}
    lp_ok = {"cov": {"start|grow": (0.94, [(0.93, "A"), (0.96, "B")])}}
    a1 = answer_lines({"fits": fits_a, "lopo": lp_ok})
    check(any(x.startswith("  (1) WHERE THE LOT STARTS TO GROW") and "MOVES in all three" in x and "the mid window alone does not resolve it" in x for x in a1), a1)
    check(any("it MOVED by about -6%" in x for x in a1) and any("graded over 7 values, below 1 in both windows" in x for x in a1) and any("it is the DEEP lot" not in x and x.startswith("  (3)") for x in a1), a1)
    a4 = answer_lines({"fits": fits_a, "lopo": lp_ok, "ident_r2": {"cap knee|grow": 0.93, "centre|grow": 0.89, "start|grow": 0.45}, "tercile_rr": {"T2": (0.72, 0.48, 0.97)}, "corr_f_live": -0.43})
    check(any("WEAK at a fixed dose, not read (section 4, R2 above 0.85): cap knee, centre" in x for x in a4) and any("inside the dose terciles: T2 0.72 [0.48, 0.97] (CRUDE" in x and "correlation -0.43" in x for x in a4)
          and any("it lowers the year-long baskets" in x and "(at a fixed dose it does not move)" not in x for x in a4), a4)          # fits_a: tier 2 MOVES at a fixed dose, so the ITT is not 'through the dose'
    a2 = answer_lines({"fits": fits_a, "lopo": {"cov": {"start|grow": (0.94, [(0.93, "A"), (1.02, "B")])}}})
    check(any("does NOT hold below 1 in both windows and with every pair left out" in x for x in a2), a2)
    fits_b = dict(fits_a)
    fits_b[("E", "n365")] = dict(fits_a[("E", "n365")], pooled={"cov": dict(fits_a[("E", "n365")]["pooled"]["cov"], **{"PLACEBO dead stop": (1.0, 0.9, 1.1, 0.9, 1.1)}), "dead": [], "collinear": []})
    fits_b[("E", "n180")] = fits_b[("E", "d180")] = fits_b[("E", "n365")]
    fits_b[("D", "n365")] = dict(fits_a[("D", "n365")], pooled={"cov": dict(fits_a[("D", "n365")]["pooled"]["cov"], **{"dose vol": (1.1, 0.95, 1.3, 0.95, 1.3)}), "dead": [], "collinear": []})
    a3 = answer_lines({"fits": fits_b, "lopo": lp_ok})
    check(any("it holds 1" in x for x in a3) and not any("no mechanism is known" in x for x in a3) and any(x.startswith("  (3)") and "it is the DEEP lot" in x for x in a3), a3)
    w1a = w1_lines({"fits": fits_a, "frame_counts": {"cands": [{"rule": "new", "ladder": "new", "new_w2": True}, {"rule": "twin", "ladder": "twin", "new_w2": False}]}})
    check(any(x.startswith("    (a) the drawn tier-2 growth law MOVES") for x in w1a) and any(x.startswith("    (b) the coordinate that DOES carry") and "compounds to 0.69" in x for x in w1a)
          and any("NEW ladder on 1 of 2 candidates by the ladder rule (1 by the mult_start rule); W2's uncapped short ladder is new on 1 of 2" in x for x in w1a), w1a)
    fits_c = dict(fits_b)
    fits_c[("E", "n365")] = {"pooled": {"cov": dict(fits_b[("E", "n365")]["pooled"]["cov"], **{"t2 live": (1.0, 0.9, 1.1, 0.9, 1.1), "slope|live": (1.0, 0.9, 1.1, 0.9, 1.1), "start|grow": (0.99, 0.9, 1.1, 0.9, 1.1)}),
                                        "dead": [], "collinear": []}}
    w1c = w1_lines({"fits": fits_c})
    check(any(x.startswith("    (a) the only growth law the pool draws") and "NO effect of its own" in x for x in w1c) and any(x.startswith("    (b) where the climb starts carries no resolved") for x in w1c), w1c)
    check("worst_step" in fz and fz["worst_step"] >= 0.0, fz)
    il = identification_lines(er)
    check(il and il[0].startswith("  IDENTIFICATION AT A FIXED DOSE") and "start|grow R2" in il[1], il)
    # (6) the report: title, provenance, ASCII only around the numbers
    res = {"boot": 50, "fits": {("E", "n365"): {"2010": fe, "pooled": fe}}, "counts": "pool f_ 2010: 32", "source": "fabricated", "shares": shares_lines(er), "replica": [("n90", "x"), ("n365", "y")],
           "terciles": tercile_lines(er, 50), "k_note": "none", "fit_k": {}, "fit_s": {}, "fit_a": {}, "frame": fl, "limits": LIMITS, "w1": W1_TEXT}
    txt = render(res, now="2026-10-17 00:00")
    lines = txt.splitlines()
    check(lines[0].startswith("T-599 Z9: THE SHAPE OF THE LOT LADDER") and lines[1].startswith("ПРОИСХОЖДЕНИЕ:") and ascii_ok(txt), lines[:2])
    check(not ascii_ok("RR " + chr(0x2212) + "1") and not ascii_ok("2" + chr(0xD7) + "3") and not ascii_ok(chr(0xB1) + "5") and ascii_ok("ПРОИСХОЖДЕНИЕ: 1 x 2"), "the ASCII guard")
    check(any("GRANICA KORPUSA" in x for x in lines) and any(x.startswith("  DEBT T-596") for x in lines) and any(x.startswith("7. UNIT COUNTS FOR W2 AND W4") for x in lines), "sections")
    # the fixed-rule reading: an interval that excludes 1 MOVES, one that holds 1 does not; a sign that differs between the windows is named
    fk = lambda rr, lo, hi: {"cov": {"t2 live": (rr, lo, hi, lo, hi), "start|grow": (1.05, 0.9, 1.2, 0.9, 1.2)}, "dead": ["t2 frozen"], "collinear": []}
    vl = verdict_lines({("E", "n365"): {"2010": fk(1.8, 1.2, 2.5), "2015": fk(0.9, 0.5, 1.4), "pooled": fk(1.5, 1.1, 2.0)}})
    check([x for x in vl if x.startswith("  t2 live")][0].endswith("MOVES the year-long baskets; early 1.80, mid 0.90; sign NOT the same in the two windows")
          and "no effect resolved" in [x for x in vl if x.startswith("  start|grow")][0] and "the same in the two" in [x for x in vl if x.startswith("  start|grow")][0]
          and "not estimable (dead)" in [x for x in vl if x.startswith("  t2 frozen")][0], vl)
    print("t599_pool_lot_shape self-test: OK")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--extract", action="store_true", help="read the documents into the cache (resumable)")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="write docs/reports/T599_pool_lot_shape.txt (or --out)")
    ap.add_argument("--cache", default=None, help="the JSON-lines cache of the document records (put it in a scratch directory)")
    ap.add_argument("--max-seconds", type=float, default=1e9, help="stop the extraction cleanly after this many seconds")
    ap.add_argument("--boot", type=int, default=BOOT_N, help="block-bootstrap resamples per model")
    ap.add_argument("--out", default=None)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.extract or a.report:
        try:
            import psutil
            psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)           # the engine runs beside this reader: do not take the disk from it
        except Exception:
            pass
        cache = os.path.abspath(a.cache) if a.cache else None
        if not cache:
            raise SystemExit("--cache is required (a scratch file)")
        base_of = G.real_base_of()
        if a.extract or not os.path.exists(cache):
            st = extract(cache, sources_of(), base_of, a.max_seconds)
            print("[T-599 Z9] extraction: %d new, %d already in the cache, %d left" % (st["new"], st["have"], st["left"]))
            if st["left"] or not a.report:
                return 0
        records = load_cache(cache)
        import t514_lever_tournament as K
        frame = frame_counts(FRAME_PAIRS, base_of, shift_fn=K.lot_shift_chain)
        fits_path = cache + ".fits.json"
        store = json.load(io.open(fits_path, encoding="utf-8")) if os.path.exists(fits_path) else {}

        def save(st):
            with io.open(fits_path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(st, f)
            os.replace(fits_path + ".tmp", fits_path)
        try:
            res = analyse(records, a.boot, frame, store=store, save=save, budget=a.max_seconds if a.max_seconds < 1e8 else None)
        except Budget as b:
            print("[T-599 Z9] the time budget ran out before the fit %s: %d fits are saved in %s - call --report again" % (b, len(store), fits_path))
            return 0
        txt = render(res)
        if not ascii_ok(txt):
            raise SystemExit("the report carries a non-ASCII glyph outside the provenance mark")
        print(txt)
        if a.write:
            out = os.path.abspath(a.out) if a.out else OUT
            with io.open(out, "w", encoding="utf-8", newline="") as f:
                f.write(txt)
            print("written:", os.path.relpath(out, ROOT))
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
