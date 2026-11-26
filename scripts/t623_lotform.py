# -*- coding: utf-8 -*-
# table:ok - every run-result table of this script goes through scripts/verdict_table.py (render_cell_tables); the per-leg paired count and the leg_or_law word are computed beside it
# leg:ok - the per-leg question is asked in score(): leg_or_law.judge per arm and route over the summed era effects, the pooled numbers are printed as reference only
"""T-623: THE FORM OF THE LOT LADDER on the history eras - flat, decreasing, and the champion ladder as baseline (the farm path of T-619 P9, copied, not reinvented).

WHY (docs/tasks.yaml T-623, the operator's word of 01.11.2026): 27 of 28 year-long baskets of 2010-2022 sit at knees 14-15 (T-594.1); the lot multiplier is what makes
the ladder ceiling lethal, and the FORM of the lot ladder is the one axis of the edge-search map (T-434, row 6) that was never measured.  The predictions live in the
registry field predict_1101 and the engine answer in digger_1101; neither is edited here.

THE ARMS, and why they are spelled the way they are (every clause measured before the first job, 01.11.2026 12:40-13:30 by date):
  * flat   - factor 1.0 on both sides, the level-2 correction 0 on both sides, and multi_lots_factor_max 1.0.  The digger's first spelling (mult_start_base_<side>=0) is
             REFUSED by the engine's own validate() (python_bridge/config.py:2142: 'the real EA rejects 0 or 1 outright at OnInit'; t514.config_problems: run_one_trial refuses
             the config after the tape is loaded), so the campaign uses its second spelling.  multi_lots_factor_max is in the patch because the ADAPTIVE route serves
             factor = clamp(base / sqrt(vol_ratio), min 1.0, max 3.0) (python_bridge/policy.py:80-84) and vol_ratio floors at 0.5 (config.py:1132): without the cap a
             calm market would lift a 1.0 base to 1.41.  On the static route the field is inert (static_engine_settings serves the base, config.py:1893).  The ladder of
             every leg is checked by t363_geometry (the engine's formula): every knee equals knee 1.
  * dec8   - factor 0.8 on both sides, correction 0, STATIC route only (the adaptive clamp floors the factor at 1.0, policy.py:80-84), AND the base lot x SCALE on both
             sides.  At the champion's base of 0.01 a factor 0.8 is not a decreasing ladder: 0.008 rounds to 0.01 (= flat) and from knee 7 to 0.00, an order the engine
             refuses (T-180, tests/test_t180_zero_volume_engine.py) - measured on AUDCAD 01.11: buy [0.01 x6, 0.0, 0.0].  At x20 the worst knee (AUDCAD sell, 14
             compounding steps) is 0.011 -> 0.01 and no knee is zero.  income/floor, the trades and the year-long basket count are scale-free; the USD columns are x20.
  * ch20   - the champion ladder with the base lot x SCALE, STATIC route only: the SCALE CONTROL of dec8.  The champion's own ladder is rounded on the 0.01 grid
             (2.26 x 0.01 -> 0.02) and at x20 it is rounded differently, so dec8 is judged against ch20 (the same scale), and ch20 against the champion tells the grain.
  * the baseline is the champion's noop document of the same cell (max_spread set to its own value: the patch path with no change of behaviour, t514.patch_for), which
    EXISTS for every cell: logs/t614_farm_pool/s1d (adaptive) and s1e (static) of the T-614 pairs, t619i / t619is for EURUSD and NZDUSD (T-421); all 28 carry today's
    champion (checked 01.11, lint_plan checks it again).  No baseline is re-run on the farm; the mini-run re-runs one locally to prove the path reproduces it.
LEGS: the 7 live legs.  ERAS: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01 (t614_farm_hist.ERAS).  ROUTES: adaptive (stage 1) and static (stage 2).
JOBS: flat on both routes (28) + dec8 and ch20 on the static route (28) = 56 farm jobs, 14 in stage 1 and 42 in stage 2.

THE MINI-RUN (--mini, local, 2 workers): AUDCAD early, the baseline re-run and the flat arm, through t485_reserve.run_history = the same run_fixed_pass call the farm worker
makes (t614_farm_worker.run_job).  JUDGED by number: the baseline reproduces the stored s1d document (ticks, cycle count, cycle positions, income to the cent); the flat
document holds the five fields; its knee-5 lot equals its knee-1 lot (0.01, the champion's knee 5 is 0.05 buy / 0.13 sell); its floor and its cycles differ from the
baseline's.  The launcher refuses a stage until docs/reports/T623_lotform_mini.txt holds the PASS line.

    python -X utf8 scripts/t623_lotform.py --plan [--write]            # rows, manifests (experiment_manifest, refuse mode), lint, cost
    python -X utf8 scripts/t623_lotform.py --chain [--write] [--after JOB]
    python -X utf8 scripts/t623_lotform.py --mini [--dry] [--report-only] [--stamp "date output"]
    python -X utf8 scripts/t623_lotform.py --launch --stage 1|2 [--era early|mid] [--dry] [--wait-hours H]
    python -X utf8 scripts/t623_lotform.py --score [--write]
    python -X utf8 scripts/t623_lotform.py --self-test
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import t613_stage1 as S1                          # noqa: E402 - row, launch (the farm launcher with its fleet by memory), ladder_lots (never edited)
import t613_variants as V                         # noqa: E402 - the memory gate (never edited)
import t614_farm_hist as T14                      # noqa: E402 - the farm path: jobs, documents, tapes manifest
import t614_farm_worker as W                      # noqa: E402 - effective_patch, canon
import t514_lever_tournament as K                 # noqa: E402 - champion_card_config, patch_for, config_problems, cell_metric, verdict (tie band)
import t612_hangfree_rules as T12                 # noqa: E402 - window_epochs
import t613_probe as P0                           # noqa: E402 - extras_of: year-long baskets of a document
import leg_or_law as LL                           # noqa: E402 - the per-leg word
import verdict_table as VT                        # noqa: E402 - the one honest table
import experiment_manifest as EM                  # noqa: E402 - the full diff of two arms before dispatch

TASK = "T-623"
PROV = T14.PROV
BORDER = "ГРАНИЦА КОРПУСА"
LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
ERAS = ("early", "mid")
ROUTES = ("adaptive", "static")
SUBS = {"adaptive": "t623", "static": "t623s"}
MINI_SUB = "t623mini"
STAGE_OF = {"adaptive": 1, "static": 2}
SCALE = 20
TIE = K.TIE                                       # 0.02 of the larger ratio, at least 0.005 (t514.verdict)
MATERIAL = 0.05                                   # leg_or_law: a leg effect from 0.05 points of the yearly ratio, summed over the two eras, is material (as T-619)
MIN_DIFF = 0.01                                   # the flat arm must change at least this share of the cycle positions of its baseline
FLEET = {"early": S1.EARLY_FLEET, "mid": S1.MID_FLEET}
#: the empirical stage cost of the same farm path: logs/T619_padnoise_n8.log, 24 jobs (12 early at fleet 10, 12 mid at fleet 5) in 32.8 min (stage 1) and 23 jobs in 28.0 min (stage 2)
T619_LOG = {"stage1": (24, 32.8), "stage2": (23, 28.0)}
MINI_CELL = ("AUDCAD", "early", "adaptive")

LOG_DIR = os.path.join(ROOT, "logs", "t623")
PLAN_PATH = os.path.join(LOG_DIR, "plan.json")
MANIFEST_DIR = os.path.join(LOG_DIR, "manifests")
MINI_STATE = os.path.join(LOG_DIR, "mini_state.json")
SCORE_JSON = os.path.join(LOG_DIR, "score.json")
CHAIN_PATH = os.path.join(ROOT, "logs", "chains", "T623_lotform_plan.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T623_lotform_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T623_lotform_score.txt")
MINI_PASS = "SUMMARY: MINI PASS"

FLAT_FIELDS = ("multi_lots_factor_base_buy", "multi_lots_factor_base_sell", "multi_lots_level2_corr_base_buy", "multi_lots_level2_corr_base_sell", "multi_lots_factor_max")
SCALE_FIELDS = ("lots_base_buy", "lots_base_sell")
DEC_FIELDS = SCALE_FIELDS + ("multi_lots_factor_base_buy", "multi_lots_factor_base_sell", "multi_lots_level2_corr_base_buy", "multi_lots_level2_corr_base_sell")
ARMS = {
    "flat": {"label": "flat lot: factor 1.0, level-2 correction 0, factor cap 1.0 (every knee = knee 1)", "routes": ("adaptive", "static"), "fields": FLAT_FIELDS, "control": "noop"},
    "ch20": {"label": "the champion ladder at base x%d (the scale control of dec8, static only)" % SCALE, "routes": ("static",), "fields": SCALE_FIELDS, "control": "noop"},
    "dec8": {"label": "decreasing lot: factor 0.8, correction 0, base x%d (static only: the adaptive clamp floors the factor at 1.0)" % SCALE, "routes": ("static",), "fields": DEC_FIELDS, "control": "ch20"},
}
ARM_ORDER = ("flat", "ch20", "dec8")
REQUIRED = ("sym", "era", "arm", "config_patch", "static", "sub", "kind", "lever", "route", "stage", "champion")

#: the mini-run expectation, WRITTEN BEFORE THE RUN (01.11.2026 13:30 by date; the stored s1d document of AUDCAD early: 6075 cycles, 79829856 ticks, 154.2 farm seconds)
MINI_PRED = (
    "M1 (the baseline re-run, AUDCAD early adaptive, noop): the local document holds 79829856 ticks and 6075 cycles, 0 cycle positions differ from logs/t614_farm_pool/s1d, the income agrees to the cent (p=0.85; the local "
    "path reproduced the farm's documents bit for bit in T-614).",
    "M2 (the flat arm, the same cell): the document holds the five flat fields; the knee-5 lot equals the knee-1 lot = 0.01 on both sides (the champion's knee 5: 0.05 buy, 0.13 sell); more than 1 percent of the cycle "
    "positions differ from the baseline's (p=0.95); the floor is LOWER than the baseline's (p=0.70) and the income is lower (p=0.65); the year-long basket count does not rise (p=0.70).",
)


def say(msg):
    print(msg, flush=True)


def rel(path: str) -> str:
    return os.path.relpath(path, ROOT).replace("\\", "/") if path.startswith(ROOT) else path


def write_json(obj, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True, default=str)
    os.replace(tmp, path)
    return path


def write_text(text: str, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


def load_json(path: str):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def _f(v, spec="%.3f", none="n/a"):
    return none if v is None or (isinstance(v, float) and v != v) else spec % v


# ============================================================================== arms

def noop_patch(cfg: dict) -> dict:
    return K.patch_for("noop", cfg, None)


def arm_patch(cfg: dict, arm: str) -> dict:
    """The config patch of an arm over the champion's card config (the farm applies it to a copy of the card)."""
    if arm == "noop":
        return noop_patch(cfg)
    if arm == "flat":
        return {"multi_lots_factor_base_buy": 1.0, "multi_lots_factor_base_sell": 1.0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level2_corr_base_sell": 0.0, "multi_lots_factor_max": 1.0}
    scale = {"lots_base_buy": round(float(cfg["lots_base_buy"]) * SCALE, 2), "lots_base_sell": round(float(cfg["lots_base_sell"]) * SCALE, 2)}
    if arm == "ch20":
        return scale
    if arm == "dec8":
        return dict(scale, multi_lots_factor_base_buy=0.8, multi_lots_factor_base_sell=0.8, multi_lots_level2_corr_base_buy=0.0, multi_lots_level2_corr_base_sell=0.0)
    raise ValueError("unknown arm %r" % arm)


def ladders(cfg: dict, patch: dict) -> dict:
    full = dict(cfg, **patch)
    return {side: list(S1.ladder_lots(full, side)) for side in ("buy", "sell")}


def ladder_problems(cfg: dict, arm: str, patch: dict) -> list:
    """What the engine's own ladder formula says about the arm: flat = every knee equals knee 1 (and knee 1 is the champion's); dec8 = non-increasing, no zero knee, below knee 1 somewhere,
    knee 1 = SCALE x the champion's; ch20 = knee 1 = SCALE x the champion's and no zero knee."""
    bad = []
    base = ladders(cfg, {})
    got = ladders(cfg, patch)
    for side in ("buy", "sell"):
        L, B = got[side], base[side]
        if not L:
            bad.append("%s: no ladder" % side)
            continue
        if arm == "flat":
            if any(abs(x - L[0]) > 1e-9 for x in L):
                bad.append("%s: not flat: %s" % (side, L))
            if abs(L[0] - B[0]) > 1e-9:
                bad.append("%s: knee 1 %s is not the champion's %s" % (side, L[0], B[0]))
        else:
            if abs(L[0] - round(B[0] * SCALE, 2)) > 1e-9:
                bad.append("%s: knee 1 %s is not %d x the champion's %s" % (side, L[0], SCALE, B[0]))
            if any(x <= 0 for x in L):
                bad.append("%s: a zero knee (the engine refuses the order, T-180): %s" % (side, L))
            if arm == "dec8":
                if any(L[i + 1] > L[i] + 1e-9 for i in range(len(L) - 1)):
                    bad.append("%s: not non-increasing: %s" % (side, L))
                if not L[-1] < L[0] - 1e-9:
                    bad.append("%s: never falls below knee 1: %s" % (side, L))
    return bad


# ============================================================================== documents

def ref_sub(sym: str, static: bool) -> str:
    """The farm sub-folder of the champion's noop document: s1d / s1e of the T-614 pairs, t619i / t619is (T-421) for the rest."""
    if sym in T14.PAIRS:
        return "s1e" if static else "s1d"
    return "t619is" if static else "t619i"


def ref_path(sym: str, era: str, route: str) -> str:
    d0, d1 = T14.era_window(era)
    return T14.farm_doc_path(ref_sub(sym, route == "static"), sym, "noop", d0, d1)


def arm_doc_path(sym: str, era: str, route: str, arm: str) -> str:
    d0, d1 = T14.era_window(era)
    return T14.farm_doc_path(SUBS[route], sym, arm, d0, d1)


def mini_doc_path(sym: str, era: str, arm: str) -> str:
    import t485_reserve as R
    d0, d1 = T14.era_window(era)
    return R.hist_path(sym, d0, d1, arm=arm, sub=MINI_SUB)


def read_doc(path: str):
    try:
        return T14.read_document(path)
    except (OSError, ValueError, EOFError):
        return None


def cycle_stats(a: list, b: list) -> dict:
    """How two cycle lists differ: counts, positions that differ (direction, open time, levels, profit to the cent), the first such position."""
    n = min(len(a), len(b))
    diff, first = 0, None
    for i in range(n):
        x, y = a[i], b[i]
        same = (x.get("direction") == y.get("direction") and x.get("open_time") == y.get("open_time") and x.get("levels") == y.get("levels")
                and abs(float(x.get("profit") or 0.0) - float(y.get("profit") or 0.0)) < 0.005)
        if not same:
            diff += 1
            if first is None:
                first = str(x.get("open_time") or "")[:19]
    diff += abs(len(a) - len(b))
    tot = max(len(a), len(b), 1)
    return {"n_a": len(a), "n_b": len(b), "n_differ": diff, "share": diff / tot, "first": first}


def real_metric(doc: dict, era: str, base: dict) -> dict:
    """{income, floor, yearly, trades, n365, closed, n_cyc} of a document over the era window: t514.cell_metric (the money of every lever study) and t613_probe.extras_of (the baskets)."""
    a, b = T12.window_epochs(era)
    m = K.cell_metric(doc, a, b)
    x = P0.extras_of(doc, base, (a, b), fields=())
    return {"income": m["income"], "floor": m["floor"], "yearly": m["yearly"], "trades": m["trades"], "n365": x["n365"], "closed": x["closed"], "n_cyc": x["n_cyc"]}


# ============================================================================== the plan

def champion_name(sym: str) -> str:
    import t485_reserve as R
    cat, rid = R.champion_ref(sym)
    return "%s/%s" % (cat, str(rid)[:8])


def build_plan(base_of=K.champion_card_config, champ_of=champion_name, legs=LEGS) -> list:
    rows = []
    for sym in legs:
        cfg = base_of(sym)
        champ = champ_of(sym)
        for route in ROUTES:
            static = route == "static"
            for era in ERAS:
                for arm in ARM_ORDER:
                    if route not in ARMS[arm]["routes"]:
                        continue
                    rows.append(S1.row(sym, era, arm, arm_patch(cfg, arm), static, SUBS[route], "lotform", lever=arm, route=route, stage=STAGE_OF[route], champion=champ, fields=list(ARMS[arm]["fields"])))
    return rows


def expected_rows(legs=LEGS) -> int:
    return len(legs) * len(ERAS) * sum(len(ARMS[a]["routes"]) for a in ARMS)


def counts_text(rows: list) -> str:
    c = {}
    for r in rows:
        k = (int(r["stage"]), r["route"], r["era"], r["arm"])
        c[k] = c.get(k, 0) + 1
    return "; ".join("stage %d %s %s %s %d" % (k + (n,)) for k, n in sorted(c.items())) + " = %d jobs" % len(rows)


def manifest_of(sym: str, cfg: dict, arm: str, route: str, patch: dict) -> dict:
    """The experiment manifest of one (leg, arm, route): base = champion + noop (+ the static twin's use_adx_gate False), arm = base + the arm's patch; ONLY the declared fields may differ."""
    static = route == "static"
    base_patch, _ = W.effective_patch(noop_patch(cfg), "noop", static)
    arm_eff, _ = W.effective_patch(patch, arm, static)
    base = dict(cfg, symbol=sym)
    base.update(base_patch)
    armcfg = dict(base)
    armcfg.update(arm_eff)
    man = EM.build(base, armcfg, list(ARMS[arm]["fields"]), task=TASK, legs=list(LEGS), legs_measure="the 7 live legs of the T215 registry (the operator's live set) - a list fixed before the campaign, not chosen by any metric",
                   recipe={"route": route, "stage": STAGE_OF[route], "sub": SUBS[route], "driver": "run_fixed_pass via t485_reserve.run_history / t614_farm_worker.run_job", "deposit": T14.HIST_DEPOSIT, "windows": dict(T14.ERAS),
                           "baseline": rel(ref_path(sym, "early", route)) + " (and the mid-era twin)", "scale": SCALE if arm in ("ch20", "dec8") else 1})
    return man


def lint_plan(rows: list, base_of=K.champion_card_config, champ_of=champion_name, problems=K.config_problems, make_jobs=T14.plan_jobs, files_of=T14.job_files, manifest=None, written=T14.already_written,
              exists=os.path.exists, manifests=None) -> dict:
    """The lint of the plan with nothing sent anywhere: row shape, the arm's patch is the patch of today's champion, validate(), the ladder of the arm by the engine's formula, the experiment manifest (only the declared
    fields differ), today's champion against the one the rows were built around, the baseline document of every cell exists and carries today's champion, one key per job, the tapes verified on the farm, the size."""
    bad, warn = [], []
    bases, champs = {}, {}
    for i, r in enumerate(rows):
        miss = [k for k in REQUIRED if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        if r["sym"] not in LEGS or r["era"] not in ERAS or r["route"] not in ROUTES or r["arm"] not in ARMS or r["sub"] != SUBS[r["route"]] or bool(r["static"]) != (r["route"] == "static"):
            bad.append("row %d (%s %s %s %s): outside the design" % (i, r["sym"], r["era"], r["route"], r["arm"]))
            continue
        if r["route"] not in ARMS[r["arm"]]["routes"]:
            bad.append("%s %s: arm %s is not run on the %s route" % (r["sym"], r["era"], r["arm"], r["route"]))
        cfg = bases.setdefault(r["sym"], base_of(r["sym"]))
        champ = champs.setdefault(r["sym"], champ_of(r["sym"]))
        if r["champion"] != champ:
            bad.append("%s: the champion of today is %s, the plan was built around %s (rebuild the plan)" % (r["sym"], champ, r["champion"]))
        if W.canon(r["config_patch"]) != W.canon(arm_patch(cfg, r["arm"])):
            bad.append("%s %s %s: the patch is not the patch of arm %s over today's champion" % (r["sym"], r["era"], r["route"], r["arm"]))
        if sorted(r["config_patch"]) != sorted(ARMS[r["arm"]]["fields"]):
            bad.append("%s %s %s: the patch fields are not the declared fields of %s" % (r["sym"], r["era"], r["route"], r["arm"]))
        try:
            patch, _arm = W.effective_patch(r["config_patch"], r["arm"], r["static"])
        except ValueError as e:
            bad.append("%s %s %s: %s" % (r["sym"], r["era"], r["arm"], e))
            continue
        for p in problems(r["sym"], dict(cfg, **patch)):
            bad.append("%s %s %s: validate(): %s" % (r["sym"], r["era"], r["arm"], str(p)[:160]))
        for p in ladder_problems(cfg, r["arm"], r["config_patch"]):
            bad.append("%s %s %s: ladder: %s" % (r["sym"], r["era"], r["arm"], p))
        ref = ref_path(r["sym"], r["era"], r["route"])
        if not exists(ref):
            bad.append("%s %s %s: the baseline document is missing: %s" % (r["sym"], r["era"], r["route"], rel(ref)))
    if manifests is not None:
        for key, man in sorted(manifests.items()):
            if man.get("verdict") != "ПРИНЯТ":
                bad.append("manifest %s: %s" % (key, "; ".join(man.get("blocking") or man.get("reasons") or ["refused"])[:200]))
    jobs = make_jobs(rows) if not bad else []
    keys = [j["key"] for j in jobs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        bad.append("%d duplicate job keys, first: %s" % (len(dup), dup[0]))
    if jobs:
        man = manifest if manifest is not None else T14.load_manifest()
        cells = {}
        for j in jobs:
            cells.setdefault((j["sym"], j["d0"], j["d1"]), j)
        for cell, j in sorted(cells.items()):
            try:
                miss = T14.check_tapes_on_farm([files_of(j)], man)
            except Exception as e:                                   # noqa: BLE001 - a lint reports, it does not die
                bad.append("%s %s..%s: the tape files cannot be resolved: %s" % (cell[0], cell[1], cell[2], str(e)[:120]))
                continue
            if miss:
                bad.append("%s %s..%s: tape files not verified on the farm: %s" % (cell[0], cell[1], cell[2], ", ".join(miss[:3])))
    if not bad and len(rows) != expected_rows():
        warn.append("%d rows, a complete plan has %d" % (len(rows), expected_rows()))
    to_run = sum(1 for j in jobs if not written(j)) if jobs else 0
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": to_run, "keys": keys, "jobs": jobs}


def baseline_check(rows: list, reader=read_doc, champ_of=champion_name) -> list:
    """The baseline document of every cell carries today's champion and the noop patch (a lint of the documents, not of the rows)."""
    bad, seen = [], set()
    for r in rows:
        key = (r["sym"], r["era"], r["route"])
        if key in seen:
            continue
        seen.add(key)
        doc = reader(ref_path(*key))
        if doc is None:
            bad.append("%s %s %s: the baseline document cannot be read" % key)
            continue
        got = "%s/%s" % (doc.get("catalog"), str(doc.get("run_id"))[:8])
        if got != champ_of(r["sym"]):
            bad.append("%s %s %s: the baseline ran on %s, today's champion is %s" % (key + (got, champ_of(r["sym"]))))
        if (doc.get("config_patch") or {}).get("max_spread") is None or bool(doc.get("static")) != (r["route"] == "static"):
            bad.append("%s %s %s: the baseline is not the noop document of the route" % key)
    return bad


# ============================================================================== cost

def stage_cost(rows: list, seconds_of) -> list:
    """Per (stage, era): jobs, fleet, the baseline seconds of the cells, the model wall (rounds x median seconds) and the EMPIRICAL wall (the T619 n8 log: minutes per job of the same farm path)."""
    out = []
    emp = {1: T619_LOG["stage1"][1] / T619_LOG["stage1"][0], 2: T619_LOG["stage2"][1] / T619_LOG["stage2"][0]}
    for st in (1, 2):
        for era in ERAS:
            grp = [r for r in rows if int(r["stage"]) == st and r["era"] == era]
            if not grp:
                continue
            secs = [s for s in (seconds_of(r) for r in grp) if s]
            med = sorted(secs)[len(secs) // 2] if secs else None
            fleet = FLEET[era]
            rounds = math.ceil(len(grp) / fleet)
            model_min = (rounds * (med + S1.START_S if hasattr(S1, "START_S") else med + 45.0) / 60.0) if med else None
            out.append({"stage": st, "era": era, "jobs": len(grp), "fleet": fleet, "rounds": rounds, "median_s": med, "model_min": model_min, "empirical_min": emp[st] * len(grp)})
    return out


def cost_lines(tab: list) -> list:
    L = ["COST (the baseline document's run seconds per cell; fleet early %d / mid %d; the empirical column scales logs/T619_padnoise_n8.log: stage 1 24 jobs 32.8 min, stage 2 23 jobs 28.0 min, the same farm path):" % (FLEET["early"], FLEET["mid"])]
    tot_m, tot_e = 0.0, 0.0
    for c in tab:
        L.append("  stage %d %-5s jobs %2d fleet %2d rounds %d median %s s  model %s min  empirical %.0f min" % (c["stage"], c["era"], c["jobs"], c["fleet"], c["rounds"], _f(c["median_s"], "%.0f"), _f(c["model_min"], "%.0f"), c["empirical_min"]))
        tot_m += c["model_min"] or 0.0
        tot_e += c["empirical_min"]
    L.append("  TOTAL: model %.0f min, empirical %.0f min (~%.1f h); a flat ladder closes other cycles than the champion's, so the seconds are a guess until the mini-run names the ratio" % (tot_m, tot_e, tot_e / 60.0))
    return L


def seconds_of_row(r: dict) -> float:
    doc = read_doc(ref_path(r["sym"], r["era"], r["route"]))
    return float(doc.get("seconds") or 0.0) if doc else 0.0


# ============================================================================== commands: plan, chain, launch

def cmd_plan(write: bool, out=say) -> int:
    rows = build_plan()
    out("[T-623] plan: %s" % counts_text(rows))
    manifests = {}
    bases = {}
    for r in rows:
        key = "%s_%s_%s" % (r["sym"], r["arm"], r["route"])
        if key in manifests:
            continue
        cfg = bases.setdefault(r["sym"], K.champion_card_config(r["sym"]))
        manifests[key] = manifest_of(r["sym"], cfg, r["arm"], r["route"], r["config_patch"])
    first = sorted(manifests)[0]
    out(EM.render(manifests[first]).rstrip())
    for key in sorted(manifests):
        m = manifests[key]
        out("  manifest %-22s %s diff %s%s" % (key, m["verdict"], sorted(m["diff"]), ("  blocking: " + "; ".join(m["blocking"])[:160]) if m["blocking"] else ""))
    rep = lint_plan(rows, manifests=manifests)
    base_bad = baseline_check(rows)
    for p in rep["problems"] + base_bad:
        out("  PROBLEM: " + p)
    for w in rep["warnings"]:
        out("  warning: " + w)
    for sym in LEGS:
        cfg = bases.get(sym) or K.champion_card_config(sym)
        for arm in ARM_ORDER:
            ld = ladders(cfg, arm_patch(cfg, arm))
            out("  ladder %s %-4s buy %s sell %s" % (sym, arm, ld["buy"][:6], ld["sell"][:6]))
    for line in cost_lines(stage_cost(rows, seconds_of_row)):
        out(line)
    out("[T-623] lint: %d problems, %d warnings, %d of %d jobs to run" % (len(rep["problems"]) + len(base_bad), len(rep["warnings"]), rep["to_run"], rep["n"]))
    if write and not rep["problems"] and not base_bad:
        write_json(rows, PLAN_PATH)
        for key, m in manifests.items():
            write_json(m, os.path.join(MANIFEST_DIR, key + ".json"))
        out("[T-623] written %s and %d manifests under %s" % (rel(PLAN_PATH), len(manifests), rel(MANIFEST_DIR)))
    return 0 if not rep["problems"] and not base_bad else 2


def chain_plan(after: str) -> dict:
    needs = [rel(MINI_REPORT) + ":" + MINI_PASS]
    py = ["python", "-u", "-X", "utf8", "scripts/t623_lotform.py"]
    return {"job": after, "max_wait_h": 20, "then": [
        {"cmd": py + ["--launch", "--stage", "1", "--wait-hours", "4"], "heavy": False, "name": "T623 lotform stage 1 (adaptive: flat, 14 jobs)", "needs": needs},
        {"cmd": py + ["--launch", "--stage", "2", "--wait-hours", "4"], "heavy": False, "name": "T623 lotform stage 2 (static: flat, ch20, dec8, 42 jobs)", "needs": needs},
        {"cmd": py + ["--score", "--write"], "heavy": False, "name": "T623 lotform score (local)", "needs": needs},
    ]}


def cmd_chain(write: bool, after: str, out=say) -> int:
    plan = chain_plan(after)
    out("[T-623] chain %s (job %s, %d steps; every step needs '%s' in %s):" % (rel(CHAIN_PATH), plan["job"], len(plan["then"]), MINI_PASS, rel(MINI_REPORT)))
    for s in plan["then"]:
        out("  " + s["name"] + ": " + " ".join(s["cmd"]))
    if write:
        write_json(plan, CHAIN_PATH)
        out("[T-623] written %s" % rel(CHAIN_PATH))
    return 0


def mini_guard(read_text=None) -> tuple:
    read_text = read_text or (lambda p: io.open(p, encoding="utf-8").read() if os.path.exists(p) else None)
    text = read_text(MINI_REPORT)
    if text is None:
        return False, "the mini-run report %s does not exist: run --mini first" % rel(MINI_REPORT)
    if MINI_PASS not in text:
        return False, "the mini-run report %s does not hold the line '%s'" % (rel(MINI_REPORT), MINI_PASS)
    return True, "the mini-run report holds '%s'" % MINI_PASS


def cmd_launch(stage, era=None, dry: bool = False, wait_hours: float = 0.0, launcher=None, farm_factory=None, guard=mini_guard, wait_mem=None, out=say) -> int:
    if not os.path.exists(PLAN_PATH):
        out("[T-623] REFUSED: no plan file %s (run --plan --write)" % rel(PLAN_PATH))
        return 2
    if not dry:
        ok, why = guard()
        if not ok:
            out("[T-623] REFUSED: " + why)
            return 2
    farm = (farm_factory or T14.SshFarm)()
    ok, gb = (wait_mem or V.wait_for_memory)(farm, V.MIN_AVAIL_GB, wait_hours * 3600.0, out=out)
    if not ok:
        out("[T-623] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs; pass --wait-hours" % (_f(gb, "%.1f"), V.MIN_AVAIL_GB))
        return 3
    out("[T-623] MemAvailable %.1f GB: going on to the launcher (t613_stage1.launch: --check-code, lint, fleet by memory)" % gb)
    return (launcher or S1.launch)(PLAN_PATH, stage, era, farm=farm, dry=dry, hooks={"lint": lambda rows: lint_plan(rows), "make_jobs": T14.plan_jobs})


# ============================================================================== the mini-run (local, 2 workers, the farm's run_fixed_pass call through t485_reserve.run_history)

def mini_rows(base_of=K.champion_card_config, champ_of=champion_name) -> list:
    sym, era, route = MINI_CELL
    cfg = base_of(sym)
    champ = champ_of(sym)
    static = route == "static"
    return [S1.row(sym, era, "noop", noop_patch(cfg), static, MINI_SUB, "mini", lever="noop", route=route, stage=0, champion=champ, tag="M1"),
            S1.row(sym, era, "flat", arm_patch(cfg, "flat"), static, MINI_SUB, "mini", lever="flat", route=route, stage=0, champion=champ, tag="M2")]


def run_one_local(sym: str, era: str, arm: str, route: str, log=print) -> str:
    """ONE run on this machine: t485_reserve.run_history with the arm's patch - the same run_fixed_pass call (date window, save=False, require_cache=True, config_patch, swap on, force_static, per-side driver) the farm worker makes."""
    import t485_reserve as R
    cfg = K.champion_card_config(sym)
    patch = arm_patch(cfg, arm)
    d0, d1 = T14.era_window(era)
    return R.run_history(sym, d0, d1, log=log, config_patch=patch, arm=arm, sub=MINI_SUB, static=(route == "static"))


def start_local(row: dict, log_dir: str = LOG_DIR):
    os.makedirs(log_dir, exist_ok=True)
    cmd = [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one-local", row["sym"], row["era"], row["arm"], row["route"]]
    log = open(os.path.join(log_dir, "mini_%s_%s_%s.log" % (row["sym"], row["era"], row["arm"])), "a", encoding="utf-8")
    return subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)


def judge_mini(rows: list, docs: dict, ref_doc, cfg: dict, metric=None) -> dict:
    """The verdict BY NUMBER of the two mini documents against the stored baseline document of the cell.  M1: the same tape (ticks, window), the same cycle count, 0 cycle positions differ, income to the cent.
    M2: the five flat fields held; knee 5 = knee 1 on both sides (number named); more than MIN_DIFF of the cycle positions differ; the floor differs; the money and the baskets of both are printed."""
    metric = metric or (lambda d: real_metric(d, MINI_CELL[1], cfg))
    j = {"items": [], "ok": True, "numbers": {}}

    def item(tag, text, ok, fail_text=""):
        j["items"].append({"tag": tag, "text": text, "ok": bool(ok)})
        if not ok:
            j["ok"] = False
            if fail_text:
                j["items"][-1]["text"] += " - FAIL: " + fail_text
    if ref_doc is None:
        item("REF", "the stored baseline document cannot be read", False)
        return j
    ref_m = metric(ref_doc)
    j["numbers"]["ref"] = ref_m
    for r in rows:
        tag, doc = r["tag"], docs.get(r["tag"])
        if doc is None:
            item(tag, "%s %s %s: no document" % (r["sym"], r["era"], r["arm"]), False)
            continue
        patch, _arm = W.effective_patch(r["config_patch"], r["arm"], r["static"])
        held = W.canon(doc.get("config_patch") or {}) == W.canon(patch)
        item(tag, "%s: the document's config_patch is the asked one (%d fields)" % (tag, len(patch)), held, "holds %s" % (doc.get("config_patch"),))
        got = "%s/%s" % (doc.get("catalog"), str(doc.get("run_id"))[:8])
        item(tag, "%s: ran on the champion card %s" % (tag, got), got == r["champion"], "the row names %s" % r["champion"])
        same_tape = doc.get("ticks") == ref_doc.get("ticks") and list(doc.get("window") or []) == list(ref_doc.get("window") or [])
        item(tag, "%s: the same tape as the stored baseline (%s ticks, window %s)" % (tag, doc.get("ticks"), doc.get("window")), same_tape, "the baseline has %s ticks, window %s" % (ref_doc.get("ticks"), ref_doc.get("window")))
        d = cycle_stats(doc.get("cycles_raw") or [], ref_doc.get("cycles_raw") or [])
        m = metric(doc)
        j["numbers"][tag] = dict(m, cycle_diff=d, seconds=doc.get("seconds"), peak_memory_mb=doc.get("peak_memory_mb"))
        if r["arm"] == "noop":
            item(tag, "%s: cycle count %d = the stored baseline's %d" % (tag, d["n_a"], d["n_b"]), d["n_a"] == d["n_b"])
            item(tag, "%s: 0 cycle positions differ (%d of %d differ, first at %s)" % (tag, d["n_differ"], max(d["n_a"], d["n_b"]), d["first"]), d["n_differ"] == 0)
            item(tag, "%s: income %.2f against the stored %.2f, floor %.2f against %.2f (to the cent)" % (tag, m["income"], ref_m["income"], m["floor"], ref_m["floor"]),
                 abs(m["income"] - ref_m["income"]) < 0.005 and abs(m["floor"] - ref_m["floor"]) < 0.005)
        else:
            ld = ladders(cfg, r["config_patch"])
            ld0 = ladders(cfg, {})
            k = {s: (ld[s][0], ld[s][4]) for s in ("buy", "sell")}
            item(tag, "%s: knee-5 lot = knee-1 lot: buy %s = %s, sell %s = %s (the champion's knee 5: buy %s, sell %s)" % (tag, k["buy"][1], k["buy"][0], k["sell"][1], k["sell"][0], ld0["buy"][4], ld0["sell"][4]),
                 all(abs(a - b) < 1e-9 for a, b in k.values()) and all(ld0[s][4] > ld[s][4] for s in ("buy", "sell")))
            item(tag, "%s: cycle positions differ from the baseline's in %.2f percent (%d of %d; %d cycles here, %d there; first at %s)" % (tag, 100.0 * d["share"], d["n_differ"], max(d["n_a"], d["n_b"]), d["n_a"], d["n_b"], d["first"]),
                 d["share"] >= MIN_DIFF, "under %.0f percent: the flat ladder did not bite" % (100.0 * MIN_DIFF))
            item(tag, "%s: floor %.2f against the baseline's %.2f (d %+.2f), income %.2f against %.2f (d %+.2f), income/floor per year %s against %s" % (
                tag, m["floor"], ref_m["floor"], m["floor"] - ref_m["floor"], m["income"], ref_m["income"], m["income"] - ref_m["income"], _f(m["yearly"]), _f(ref_m["yearly"])), abs(m["floor"] - ref_m["floor"]) > 0.005, "the floor did not move")
            item(tag, "%s: trades %d against %d, year-long baskets %d against %d, closed income %.2f against %.2f" % (tag, m["trades"], ref_m["trades"], m["n365"], ref_m["n365"], m["closed"], ref_m["closed"]), True)
        item(tag, "%s: run %s s, peak memory %s MB" % (tag, doc.get("seconds"), doc.get("peak_memory_mb")), True)
    return j


def render_mini(j: dict, rows: list, stamp: str, caveats: list) -> str:
    sym, era, route = MINI_CELL
    L = ["T-623: THE JUDGED MINI-RUN OF THE LOT-FORM CAMPAIGN (local, 2 workers, %s %s %s: the baseline re-run and the flat arm)" % (sym, era, route),
         "%s: written %s by `python -X utf8 scripts/t623_lotform.py --mini` from logs/t485_hist/%s/ (t485_reserve.run_history = the farm worker's run_fixed_pass call) against the stored baseline %s; the engine core %s" % (
             PROV, stamp, MINI_SUB, rel(ref_path(sym, era, route)), EM.core_hash()[:8]),
         "", "EXPECTATION, written before the run (this script, MINI_PRED):"]
    L += ["  " + p for p in MINI_PRED]
    L += ["", "JOBS: " + "; ".join("%s = %s %s %s %s patch %s" % (r["tag"], r["sym"], r["era"], r["route"], r["arm"], json.dumps(r["config_patch"], sort_keys=True)) for r in rows), ""]
    L.append("VERDICT BY NUMBER:")
    for it in j["items"]:
        L.append("  [%s] %s" % ("ok" if it["ok"] else "FAIL", it["text"]))
    L.append("")
    n_ok = sum(1 for it in j["items"] if it["ok"])
    L.append("%s %d of %d checks" % (MINI_PASS if j["ok"] else "SUMMARY: MINI FAIL", n_ok, len(j["items"])))
    L.append("")
    L.append("CAVEATS (each one typed):")
    L += ["  " + c for c in caveats]
    return "\n".join(L) + "\n"


def mini_caveats() -> list:
    return ["%s: one cell on one route proves the path and the lever bite, not the campaign's verdict; the campaign is the 56 farm jobs of the plan." % BORDER,
            "%s: the knee lots are read from the engine's ladder formula (t363_geometry) - the run documents do not carry per-knee lots; the document's evidence of the flat form is the changed floor and cycles." % BORDER,
            "DEBT T-623: the local run seconds are not the farm's; the farm ratio flat/baseline is read from the stage logs after the campaign."]


def cmd_mini(dry: bool = False, report_only: bool = False, stamp: str = "", out=say, start=start_local, poll: float = 20.0, sleep=time.sleep, gate=None) -> int:
    rows = mini_rows()
    sym, era, route = MINI_CELL
    cfg = K.champion_card_config(sym)
    paths = {r["tag"]: mini_doc_path(sym, era, r["arm"]) for r in rows}
    out("[T-623] mini: " + "; ".join("%s -> %s" % (t, rel(p)) for t, p in paths.items()))
    if dry:
        out("[T-623] DRY: nothing started")
        return 0
    todo = [r for r in rows if not os.path.exists(paths[r["tag"]])]
    if todo and not report_only:
        gate = gate or (lambda label: __import__("heavy_gate").wait_until_free(label, log=out))
        if not gate("T-623 mini"):
            out("[T-623] REFUSED: the heavy gate did not free the machine")
            return 3
        live = [(start(r), r) for r in todo]
        out("[T-623] started %d local jobs (2 workers): %s" % (len(live), ", ".join(r["tag"] for _p, r in live)))
        t0 = time.time()
        while live:
            for p, r in list(live):
                rc = p.poll()
                if rc is not None:
                    live.remove((p, r))
                    out("[T-623] %s finished with code %s after %.0f s" % (r["tag"], rc, time.time() - t0))
            if live:
                sleep(poll)
    docs = {t: read_doc(p) for t, p in paths.items()}
    ref_doc = read_doc(ref_path(sym, era, route))
    j = judge_mini(rows, docs, ref_doc, cfg)
    stamp = stamp or (time.strftime("%d.%m.%Y %H:%M") + " (local clock, no `date` stamp passed)")
    text = render_mini(j, rows, stamp, mini_caveats())
    write_text(text, MINI_REPORT)
    write_json({"rows": rows, "numbers": j["numbers"], "ok": j["ok"], "stamp": stamp}, MINI_STATE)
    out(text)
    out("[T-623] written %s" % rel(MINI_REPORT))
    return 0 if j["ok"] else 1


# ============================================================================== the score

def collect_cells(reader=read_doc, base_of=K.champion_card_config, metric=real_metric, exists=os.path.exists) -> tuple:
    """{(sym, era, route, arm): metric} for the baseline (arm 'noop') and every arm document that exists; the list of missing cells."""
    cells, missing = {}, []
    for sym in LEGS:
        cfg = base_of(sym)
        for route in ROUTES:
            for era in ERAS:
                p = ref_path(sym, era, route)
                doc = reader(p) if exists(p) else None
                if doc is None:
                    missing.append((sym, era, route, "noop"))
                else:
                    cells[(sym, era, route, "noop")] = dict(metric(doc, era, cfg), stop_out=doc.get("stop_out"), cycles_raw=doc.get("cycles_raw") or [])
                for arm in ARM_ORDER:
                    if route not in ARMS[arm]["routes"]:
                        continue
                    p = arm_doc_path(sym, era, route, arm)
                    doc = reader(p) if exists(p) else None
                    if doc is None:
                        missing.append((sym, era, route, arm))
                    else:
                        cells[(sym, era, route, arm)] = dict(metric(doc, era, cfg), stop_out=doc.get("stop_out"), cycles_raw=doc.get("cycles_raw") or [])
    return cells, missing


def paired(cells: dict) -> list:
    """One record per (arm, route, era, leg) with its control: the verdict on the yearly ratio (t514.verdict, tie band TIE), the decomposition (income half, floor half), trades, year-long baskets."""
    recs = []
    for (sym, era, route, arm), m in sorted(cells.items()):
        if arm == "noop":
            continue
        ctrl = ARMS[arm]["control"]
        c = cells.get((sym, era, route, ctrl))
        if c is None:
            continue
        recs.append({"sym": sym, "era": era, "route": route, "arm": arm, "control": ctrl, "word": K.verdict(c["yearly"], m["yearly"], TIE), "d_yearly": (m["yearly"] - c["yearly"]) if (m["yearly"] is not None and c["yearly"] is not None) else None,
                     "income": m["income"], "c_income": c["income"], "floor": m["floor"], "c_floor": c["floor"], "yearly": m["yearly"], "c_yearly": c["yearly"], "trades": m["trades"], "c_trades": c["trades"],
                     "n365": m["n365"], "c_n365": c["n365"], "closed": m["closed"], "c_closed": c["closed"]})
    return recs


def counts(recs: list, arm: str, route: str, era=None) -> dict:
    g = [r for r in recs if r["arm"] == arm and r["route"] == route and (era is None or r["era"] == era)]
    return {"won": sum(1 for r in g if r["word"] == "win"), "lost": sum(1 for r in g if r["word"] == "loss"), "tied": sum(1 for r in g if r["word"] == "tie"), "unmeasured": sum(1 for r in g if r["word"] is None), "n": len(g)}


def leg_effects(recs: list, arm: str, route: str, key: str = "d_yearly") -> dict:
    """Per leg: the effect summed over the eras that are scored (arm minus control)."""
    eff = {}
    for r in recs:
        if r["arm"] == arm and r["route"] == route and r[key] is not None:
            eff[r["sym"]] = eff.get(r["sym"], 0.0) + r[key]
    return eff


def pct(a, b):
    return (100.0 * (a - b) / abs(b)) if b else None


def predictions_scored(recs: list) -> list:
    """The campaign predictions of predict_1101 the paired records can answer, each with its number (hit / miss / not scorable); the field itself is never edited."""
    out = []

    def legs_meeting(arm, route, era, cond):
        g = [r for r in recs if r["arm"] == arm and r["route"] == route and r["era"] == era]
        return sum(1 for r in g if cond(r)), len(g)
    for route in ROUTES:
        k, n = legs_meeting("flat", route, "mid", lambda r: r["c_floor"] > 0 and r["floor"] < 0.5 * r["c_floor"])
        out.append({"id": 1, "route": route, "text": "flat lowers the floor by more than 50 percent on at least 5 of 7 legs, mid era", "value": "%d of %d" % (k, n), "hit": (k >= 5) if n else None})
        g = [pct(r["income"], r["c_income"]) for r in recs if r["arm"] == "flat" and r["route"] == route and r["era"] == "mid" and r["c_income"] > 0]
        med = sorted(g)[len(g) // 2] if g else None
        out.append({"id": 2, "route": route, "text": "flat lowers income by 30-70 percent (median over legs), mid era", "value": _f(med, "%+.1f percent"), "hit": (-70.0 <= med <= -30.0) if med is not None else None})
        both = all(counts(recs, "flat", route, era)["won"] >= 4 for era in ERAS) if all(counts(recs, "flat", route, era)["n"] for era in ERAS) else None
        out.append({"id": 3, "route": route, "text": "flat beats the champion on income/floor on at least 4 of 7 legs in EACH era (paired, tie band 0.02)", "value": ", ".join("%s %d won / %d lost / %d tied" % ((era,) + tuple(counts(recs, "flat", route, era)[k] for k in ("won", "lost", "tied"))) for era in ERAS), "hit": both})
    for arm in ARM_ORDER:
        for route in ARMS[arm]["routes"]:
            g = [r for r in recs if r["arm"] == arm and r["route"] == route]
            if not g:
                continue
            a, c = sum(r["n365"] for r in g), sum(r["c_n365"] for r in g)
            out.append({"id": 4, "route": route, "text": "%s: the year-long basket count does not fall by more than 20 percent (sum over legs and eras, arm %d against control %d)" % (arm, a, c), "value": _f(pct(a, c), "%+.1f percent"),
                        "hit": (a >= 0.8 * c) if c else None})
    g = [r for r in recs if r["arm"] == "dec8" and r["route"] == "static"]
    if g:
        by = {}
        for r in g:
            by.setdefault(r["sym"], []).append(r)
        flat = {(r["sym"], r["era"]): r for r in recs if r["arm"] == "flat" and r["route"] == "static"}
        between = 0
        for sym, rs in by.items():
            ok = True
            for r in rs:
                f = flat.get((sym, r["era"]))
                if f is None:
                    ok = False
                    break
                # dec8 sits between flat and the champion (ch20 is the champion at the dec8 scale) on the yearly ratio AND on the relative floor (floor over control floor)
                lo_r, hi_r = sorted((f["yearly"] or 0.0, r["c_yearly"] or 0.0))
                lo_f, hi_f = sorted((f["floor"] / f["c_floor"] if f["c_floor"] else 0.0, 1.0))
                rf = r["floor"] / r["c_floor"] if r["c_floor"] else 0.0
                ok = ok and (lo_r - 1e-9 <= (r["yearly"] or 0.0) <= hi_r + 1e-9) and (lo_f - 1e-9 <= rf <= hi_f + 1e-9)
            between += 1 if ok else 0
        out.append({"id": 5, "route": "static", "text": "decreasing sits between flat and the champion (its scale control) on income/floor and on the relative floor, both eras, on at least 5 of 7 legs", "value": "%d of %d" % (between, len(by)), "hit": between >= 5})
    for route in ROUTES:
        eff = leg_effects([r for r in recs if r["era"] == "mid"], "flat", route)
        if len(eff) >= 3:
            w = LL.judge(eff, material=MATERIAL, name="flat %s mid" % route)["verdict"]
            out.append({"id": 8, "route": route, "text": "the leg_or_law word for 'flat raises income/floor' on the mid era is LAW BY SIGN", "value": w, "hit": w.startswith("ЗАКОН ПО ЗНАКУ")})
    return out


def render_cell_tables(cells: dict) -> list:
    """Every cell's verdict table through scripts/verdict_table.py: control = the arm's control document; the rows carry trades, the decomposition and the paired word."""
    L = []
    for sym in LEGS:
        for route in ROUTES:
            for era in ERAS:
                d0, d1 = T14.era_window(era)
                for ctrl in ("noop", "ch20"):
                    arms = [a for a in ARM_ORDER if route in ARMS[a]["routes"] and ARMS[a]["control"] == ctrl and (sym, era, route, a) in cells]
                    c = cells.get((sym, era, route, ctrl))
                    if c is None or not arms:
                        continue
                    rows = [("control", {"net_profit_liquidation": c["income"], "equity_max_drawdown": c["floor"], "cycles": c["n_cyc"], "trades": c["trades"], "stop_out": c.get("stop_out")}, c["cycles_raw"])]
                    for a in arms:
                        m = cells[(sym, era, route, a)]
                        rows.append((a, {"net_profit_liquidation": m["income"], "equity_max_drawdown": m["floor"], "cycles": m["n_cyc"], "trades": m["trades"], "stop_out": m.get("stop_out")}, m["cycles_raw"]))
                    title = "%s %s %s, control = %s%s (USD at base x%d: the ratio, the trades and the baskets are scale-free)" % (sym, era, route, ctrl, " (the champion ladder at the dec8 scale)" if ctrl == "ch20" else "", SCALE if ctrl == "ch20" else 1)
                    L.append(VT.render(rows, date_to=d1, deposit=T14.HIST_DEPOSIT, title=title))
    return L


def render_score(cells: dict, missing: list, recs: list, stamp: str) -> str:
    L = ["T-623: THE FORM OF THE LOT LADDER - the paired score per leg and per era against the champion ladder (history eras, the farm path)",
         "%s: written %s by `python -X utf8 scripts/t623_lotform.py --score --write` from the farm documents of logs/t614_farm_pool/{t623,t623s} (arms) and s1d/s1e/t619i/t619is (baselines); money = t514.cell_metric over the era window (piggy-bank floor), baskets = t613_probe.extras_of; tie band %.2f of the larger ratio" % (PROV, stamp, TIE),
         "The predictions are in docs/tasks.yaml T-623 predict_1101 (written 01.11.2026 12:40 before any run); the engine answer in digger_1101; the arms as spelled in this script's docstring (flat = factor 1.0; dec8 and ch20 at base x%d)." % SCALE, ""]
    if missing:
        L.append("MISSING CELLS (%d): %s" % (len(missing), ", ".join("%s %s %s %s" % m for m in missing[:12])))
        L.append("")
    L.append("1. PAIRED COUNT per arm, route and era (the verdict is this count; won = income/floor per year higher than the control's by more than the band):")
    for arm in ARM_ORDER:
        for route in ARMS[arm]["routes"]:
            for era in ERAS + (None,):
                c = counts(recs, arm, route, era)
                if c["n"]:
                    L.append("  %-4s %-8s %-6s won %d lost %d tied %d%s of %d legs%s" % (arm, route, era or "BOTH", c["won"], c["lost"], c["tied"], (" unmeasured %d" % c["unmeasured"]) if c["unmeasured"] else "", c["n"], "" if era else " (both eras pooled = reference only)"))
    L.append("")
    L.append("2. PER LEG AND ERA (the unit of evidence is the leg): income and floor DECOMPOSED, trades, year-long baskets (n365), the word; control = %s" % ", ".join("%s for %s" % (ARMS[a]["control"], a) for a in ARM_ORDER))
    L.append("  %-4s %-8s %-5s %-6s %5s %10s %10s %9s %9s %7s %7s %6s %6s %5s %5s  %s" % ("arm", "route", "era", "leg", "word", "income", "c_income", "floor", "c_floor", "trades", "c_trad", "n365", "c_365", "yr", "c_yr", "d ratio"))
    for r in recs:
        L.append("  %-4s %-8s %-5s %-6s %5s %10.0f %10.0f %9.0f %9.0f %7d %7d %6d %6d %5s %5s  %s" % (r["arm"], r["route"], r["era"], r["sym"], r["word"] or "n/a", r["income"], r["c_income"], r["floor"], r["c_floor"], r["trades"], r["c_trades"],
                                                                                                       r["n365"], r["c_n365"], _f(r["yearly"], "%.2f"), _f(r["c_yearly"], "%.2f"), _f(r["d_yearly"], "%+.3f")))
    L.append("")
    L.append("3. LEG OR LAW (scripts/leg_or_law.py; the effect of a leg = d(income/floor per year) summed over the scored eras; material %.2f):" % MATERIAL)
    rows_ll = []
    for arm in ARM_ORDER:
        for route in ARMS[arm]["routes"]:
            eff = leg_effects(recs, arm, route)
            if len(eff) >= 3:
                L.append("  %-4s %-8s effects: %s" % (arm, route, ", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items()))))
                rows_ll.append(LL.judge(eff, material=MATERIAL, name="%s %s vs %s" % (arm, route, ARMS[arm]["control"])))
            for era in ERAS:
                eff_e = leg_effects([r for r in recs if r["era"] == era], arm, route)
                if len(eff_e) >= 3:
                    rows_ll.append(LL.judge(eff_e, material=MATERIAL / 2.0, name="%s %s %s era" % (arm, route, era)))
    L.append(LL.render(rows_ll) if rows_ll else "  no arm has 3 scored legs")
    L.append("4. YEAR-LONG BASKETS per arm (sum over the scored cells; the per-cell numbers are in section 2):")
    for arm in ("noop",) + ARM_ORDER:
        for route in ROUTES:
            g = [m for (s, e, rt, a), m in cells.items() if a == arm and rt == route]
            if g:
                L.append("  %-4s %-8s n365 %d over %d cells, trades %d, income %.0f, floor sum %.0f (pooled = reference only)" % (arm, route, sum(m["n365"] for m in g), len(g), sum(m["trades"] for m in g), sum(m["income"] for m in g), sum(m["floor"] for m in g)))
    L.append("")
    L.append("5. PREDICTIONS of predict_1101 that the records answer (the field is not edited; the numbers are the ones above):")
    for p in predictions_scored(recs):
        L.append("  (%d) %-8s %-5s %s: %s" % (p["id"], p["route"], "hit" if p["hit"] else ("miss" if p["hit"] is not None else "n/a"), p["text"], p["value"]))
    L.append("  (6) anti-martingale and (7) lot-from-account: NOT RUN - DEBTS of T-623 (code in _base_lot; the portfolio driver and T-443), as digger_1101 says.")
    L.append("")
    L.append("6. BOTH DIRECTIONS OF THE SPLIT: the two eras are the two halves and each is scored on its own in sections 1-3; nothing here is RANKED or selected, so no random-half control is owed (CLAUDE.md: rank only what the selection did not produce).")
    L.append("CAVEATS: %s - two eras of one history are two observations per leg, and the farm tape pays no spread beyond the book of the champion's card; DEBT T-623 - anti-martingale and lot-from-account unrun." % BORDER)
    L.append("")
    L.append("7. THE VERDICT TABLES per cell (scripts/verdict_table.py):")
    L.append("")
    L += render_cell_tables(cells)
    return "\n".join(L) + "\n"


def cmd_score(write: bool, stamp: str = "", out=say) -> int:
    cells, missing = collect_cells()
    recs = paired(cells)
    stamp = stamp or (time.strftime("%d.%m.%Y %H:%M") + " (local clock)")
    text = render_score(cells, missing, recs, stamp)
    out(text)
    if write:
        write_text(text, SCORE_REPORT)
        write_json({"recs": recs, "missing": missing, "stamp": stamp, "cells": {"|".join(k): dict((kk, vv) for kk, vv in m.items() if kk not in ("cycles_raw", "stop_out")) for k, m in cells.items()}}, SCORE_JSON)
        out("[T-623] written %s and %s" % (rel(SCORE_REPORT), rel(SCORE_JSON)))
    return 0 if not missing else 1


# ============================================================================== self-test (no engine, no ssh, no process)

def _syn_cfg(lots=0.01, start=4, factor=2.26, corr=0.017, lvl2=9, stop=0, cap=8.72) -> dict:
    cfg = {}
    for side in ("buy", "sell"):
        cfg.update({"lots_base_%s" % side: lots, "mult_start_base_%s" % side: start, "multi_lots_factor_base_%s" % side: factor, "multi_lots_level2_start_base_%s" % side: lvl2, "multi_lots_level2_corr_base_%s" % side: corr,
                    "multi_lots_level3_base_%s" % side: 0, "multi_lots_level3_corr_base_%s" % side: 0.0, "mult4_base_%s" % side: 0, "mult4_add_base_%s" % side: 0.0, "mult_stop_base_%s" % side: stop, "max_lot_base_%s" % side: cap,
                    "max_open_orders_base_%s" % side: 15, "grid_step_base_pips_%s" % side: 25, "take_proffit_base_pips_%s" % side: 18, "grid_level_base_%s" % side: 0, "grid_level2_add_pips_base_%s" % side: 0,
                    "grid_add_pips_base_%s" % side: 0, "grid_level2_start_base_%s" % side: 0, "grid_level3_base_%s" % side: 0, "grid_level3_add_pips_base_%s" % side: 0, "grid_stop_base_%s" % side: 0,
                    "take_proffit_level1_base_%s" % side: 0, "take_proffit_level1_corr_base_%s" % side: 0, "take_proffit_level2_base_%s" % side: 0, "take_proffit_level2_corr_base_%s" % side: 0,
                    "take_proffit_level3_base_%s" % side: 0, "take_proffit_level3_fix_pips_base_%s" % side: 0})
    cfg.update({"max_spread": 50, "use_adx_gate": True})
    return cfg


def _syn_doc(n_cyc: int, profit: float, ticks: int = 1000, static: bool = False, champ=("CAT", "deadbeef"), patch=None, shift: int = 0) -> dict:
    cyc = [{"direction": 1 if (i + shift) % 2 else -1, "levels": 3, "open_time": "2011-01-%02dT00:00:00" % (1 + (i + shift) % 28), "close_time": "2011-02-01T00:00:00", "lifetime_hours": 24.0, "profit": profit + i * 0.01, "closed": True, "close_reason": "tp"} for i in range(n_cyc)]
    return {"symbol": "AUDCAD", "window": ["2010-05-20", "2014-12-01"], "catalog": champ[0], "run_id": champ[1], "config_patch": patch if patch is not None else {"max_spread": 50}, "static": static, "ticks": ticks, "seconds": 100.0, "peak_memory_mb": 9000.0,
            "cycles_n": n_cyc, "cycles_raw": cyc, "stop_out": {"outcome": {"stopped_out": False}}}


def self_test() -> int:
    import tempfile
    n = [0]

    def check(cond, what):
        n[0] += 1
        if not cond:
            raise AssertionError("self-test %d: %s" % (n[0], what))
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*a, **k):
        raise AssertionError("the self-test must start no process")
    subprocess.run = subprocess.Popen = _no_process
    try:
        cfg = _syn_cfg()
        # arms and ladders
        check(arm_patch(cfg, "noop") == {"max_spread": 50}, "noop patch")
        check(sorted(arm_patch(cfg, "flat")) == sorted(FLAT_FIELDS) and arm_patch(cfg, "flat")["multi_lots_factor_max"] == 1.0, "flat fields")
        check(arm_patch(cfg, "ch20") == {"lots_base_buy": 0.2, "lots_base_sell": 0.2}, "ch20 scale %s" % arm_patch(cfg, "ch20"))
        check(sorted(arm_patch(cfg, "dec8")) == sorted(DEC_FIELDS) and arm_patch(cfg, "dec8")["multi_lots_factor_base_sell"] == 0.8, "dec8 fields")
        try:
            arm_patch(cfg, "zzz")
            check(False, "unknown arm accepted")
        except ValueError:
            pass
        ld = ladders(cfg, {})
        check(ld["buy"][0] == 0.01 and ld["buy"][4] > ld["buy"][0] and len(ld["buy"]) == 15, "champion ladder %s" % ld["buy"])
        check(ladder_problems(cfg, "flat", arm_patch(cfg, "flat")) == [], "flat ladder clean: %s" % ladder_problems(cfg, "flat", arm_patch(cfg, "flat")))
        check(ladders(cfg, arm_patch(cfg, "flat"))["sell"] == [0.01] * 15, "flat ladder all 0.01")
        check(ladder_problems(cfg, "dec8", arm_patch(cfg, "dec8")) == [], "dec8 ladder clean: %s" % ladder_problems(cfg, "dec8", arm_patch(cfg, "dec8")))
        dl = ladders(cfg, arm_patch(cfg, "dec8"))["buy"]
        check(dl[0] == 0.2 and dl[-1] < dl[0] and 0.0 not in dl and all(dl[i + 1] <= dl[i] for i in range(14)), "dec8 ladder %s" % dl)
        check(ladder_problems(cfg, "ch20", arm_patch(cfg, "ch20")) == [], "ch20 ladder clean")
        # the base-0.01 decreasing ladder is NOT a decreasing ladder (the reason for SCALE): rounds to 0.01 then to 0.00
        bad = ladder_problems(cfg, "dec8", {"multi_lots_factor_base_buy": 0.8, "multi_lots_factor_base_sell": 0.8, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level2_corr_base_sell": 0.0, "lots_base_buy": 0.01, "lots_base_sell": 0.01})
        check(any("zero knee" in b for b in bad) and any("knee 1" in b for b in bad), "base-0.01 decreasing refused: %s" % bad)
        check(any("not flat" in b for b in ladder_problems(cfg, "flat", {"multi_lots_factor_base_buy": 1.1, "multi_lots_factor_base_sell": 1.0, "multi_lots_level2_corr_base_buy": 0.0, "multi_lots_level2_corr_base_sell": 0.0, "multi_lots_factor_max": 1.1})), "a 1.1 factor is not flat")
        # the plan
        rows = build_plan(base_of=lambda s: cfg, champ_of=lambda s: "CAT/deadbeef")
        check(len(rows) == expected_rows() == 56, "56 rows, got %d" % len(rows))
        check(sum(1 for r in rows if r["stage"] == 1) == 14 and sum(1 for r in rows if r["stage"] == 2) == 42, "stage sizes")
        check(all(r["sub"] == SUBS[r["route"]] and r["static"] == (r["route"] == "static") for r in rows), "sub and static per route")
        check(not any(r["arm"] == "dec8" and r["route"] == "adaptive" for r in rows), "dec8 never adaptive")
        check("stage 1 adaptive early flat 7" in counts_text(rows) and "= 56 jobs" in counts_text(rows), counts_text(rows))
        # the manifest: only the declared fields differ; an undeclared one is refused
        man = manifest_of("AUDCAD", cfg, "flat", "adaptive", arm_patch(cfg, "flat"))
        check(man["verdict"] == "ПРИНЯТ" and sorted(man["diff"]) == sorted(FLAT_FIELDS), "flat manifest %s %s" % (man["verdict"], man["reasons"]))
        man_s = manifest_of("AUDCAD", cfg, "dec8", "static", arm_patch(cfg, "dec8"))
        check(man_s["verdict"] == "ПРИНЯТ" and "use_adx_gate" not in man_s["diff"] and sorted(man_s["diff"]) == sorted(DEC_FIELDS), "static dec8 manifest: the twin's use_adx_gate is on both sides: %s" % sorted(man_s["diff"]))
        man_b = manifest_of("AUDCAD", cfg, "flat", "adaptive", dict(arm_patch(cfg, "flat"), grid_step_base_pips_buy=30))
        check(man_b["verdict"] == "ОТКАЗ" and any("grid_step_base_pips_buy" in x for x in man_b["blocking"]), "an undeclared field is refused: %s" % man_b["blocking"])
        # the lint
        fake_jobs = lambda rs: [{"key": "%s_%s_%s_%s" % (r["sym"], r["era"], r["arm"], r["route"]), "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01"} for r in rs]
        kw = dict(base_of=lambda s: cfg, champ_of=lambda s: "CAT/deadbeef", problems=lambda s, c: [], make_jobs=fake_jobs, files_of=lambda j: [], manifest={}, written=lambda j: False, exists=lambda p: True)
        with _patched(T14, check_tapes_on_farm=lambda files, man: []):
            rep = lint_plan(rows, **kw)
            check(rep["problems"] == [] and rep["to_run"] == 56 and rep["n"] == 56, "clean lint: %s" % rep["problems"][:3])
            rep = lint_plan(rows, **dict(kw, champ_of=lambda s: "CAT/other000"))
            check(any("champion of today" in p for p in rep["problems"]), "a changed champion is caught")
            rep = lint_plan(rows, **dict(kw, problems=lambda s, c: ["bad"] if c.get("multi_lots_factor_base_buy") == 0.8 else []))
            check(sum(1 for p in rep["problems"] if "validate" in p) == 14, "validate problems of the 14 dec8 rows: %d" % sum(1 for p in rep["problems"] if "validate" in p))
            rows_b = [dict(r, config_patch=dict(r["config_patch"], max_spread=50)) if r["arm"] == "flat" else r for r in rows]
            rep = lint_plan(rows_b, **kw)
            check(any("not the patch of arm flat" in p for p in rep["problems"]), "a patch outside the arm's is caught")
            rep = lint_plan(rows, **dict(kw, exists=lambda p: "s1d" not in p))
            check(sum(1 for p in rep["problems"] if "baseline document is missing" in p) > 0, "a missing baseline is caught")
            rep = lint_plan(rows, manifests={"x": {"verdict": "ОТКАЗ", "blocking": ["ОТЛИЧИЯ ВНЕ РЫЧАГА (1): q"]}}, **kw)
            check(any("manifest x" in p for p in rep["problems"]), "a refused manifest blocks the plan")
            rep = lint_plan(rows, **dict(kw, make_jobs=lambda rs: [dict(j, key="same") for j in fake_jobs(rs)]))
            check(any("duplicate job keys" in p for p in rep["problems"]), "duplicate keys are caught")
            check(any("tape files not verified" in p for p in lint_plan(rows, **dict(kw, make_jobs=fake_jobs))["problems"]) is False, "tapes verified when the farm check returns nothing")
        with _patched(T14, check_tapes_on_farm=lambda files, man: ["AUDCAD_x.parquet"]):
            check(any("tape files not verified" in p for p in lint_plan(rows, **kw)["problems"]), "an unverified tape is caught")
        check(baseline_check(rows, reader=lambda p: _syn_doc(5, 1.0, static=("s1e" in p or "t619is" in p)), champ_of=lambda s: "CAT/deadbeef") == [], "baseline check clean")
        check(len(baseline_check(rows, reader=lambda p: _syn_doc(5, 1.0, champ=("CAT", "other000")), champ_of=lambda s: "CAT/deadbeef")) > 0, "a stale baseline is caught")
        check(ref_sub("AUDCAD", False) == "s1d" and ref_sub("AUDCAD", True) == "s1e" and ref_sub("EURUSD", False) == "t619i" and ref_sub("NZDUSD", True) == "t619is", "ref subs")
        check(ref_path("EURUSD", "mid", "static").endswith(os.path.join("t619is", "EURUSD_noop_2015-01-20_2022-05-01.farm.json.gz")), ref_path("EURUSD", "mid", "static"))
        check(arm_doc_path("USDJPY", "early", "static", "dec8").endswith(os.path.join("t623s", "USDJPY_dec8_2010-05-20_2014-12-01.farm.json.gz")), "arm doc path")
        # cost
        tab = stage_cost(rows, lambda r: 150.0 if r["era"] == "early" else 330.0)
        check(len(tab) == 4 and tab[0]["jobs"] == 7 and tab[0]["rounds"] == 1 and tab[3]["jobs"] == 21 and tab[3]["rounds"] == 5, "cost groups %s" % [(c["jobs"], c["rounds"]) for c in tab])
        check(abs(sum(c["empirical_min"] for c in tab) - (14 * 32.8 / 24 + 42 * 28.0 / 23)) < 1e-6, "empirical minutes")
        check(any("TOTAL" in l for l in cost_lines(tab)), "cost lines")
        # the chain
        plan = chain_plan("J")
        check(plan["job"] == "J" and len(plan["then"]) == 3 and all(s["needs"] == [rel(MINI_REPORT) + ":" + MINI_PASS] for s in plan["then"]) and not any(s["heavy"] for s in plan["then"]), "chain shape")
        check(plan["then"][0]["cmd"][-4:] == ["--stage", "1", "--wait-hours", "4"] and plan["then"][2]["cmd"][-2:] == ["--score", "--write"], "chain commands")
        # the mini guard and the launcher's refusals
        check(mini_guard(lambda p: None)[0] is False and mini_guard(lambda p: "x")[0] is False and mini_guard(lambda p: MINI_PASS + " 9 of 9")[0] is True, "mini guard")
        outl = []
        with _patched(sys.modules[__name__], PLAN_PATH=os.path.join(tempfile.gettempdir(), "no_such_t623_plan.json")):
            check(cmd_launch(1, out=outl.append) == 2 and "no plan file" in outl[-1], "launch without a plan")
        with tempfile.TemporaryDirectory() as td:
            pp = write_json(rows, os.path.join(td, "plan.json"))
            with _patched(sys.modules[__name__], PLAN_PATH=pp):
                outl = []
                check(cmd_launch(1, guard=lambda: (False, "no mini"), out=outl.append) == 2 and "no mini" in outl[-1], "launch refused without the mini PASS")
                check(cmd_launch(1, guard=lambda: (True, ""), farm_factory=lambda: None, wait_mem=lambda f, g, s, out: (False, 50.0), out=outl.append) == 3, "launch refused under the memory gate")
                got = {}
                rc = cmd_launch(2, era="mid", guard=lambda: (True, ""), farm_factory=lambda: None, wait_mem=lambda f, g, s, out: (True, 150.0), launcher=lambda p, st, er, **k: got.update(p=p, st=st, er=er, hooks=k["hooks"]) or 0, out=outl.append)
                check(rc == 0 and got["st"] == 2 and got["er"] == "mid" and "lint" in got["hooks"] and got["hooks"]["make_jobs"] is T14.plan_jobs, "launcher called with the lint hook")
        # the mini judge
        mrows = mini_rows(base_of=lambda s: cfg, champ_of=lambda s: "CAT/deadbeef")
        check([r["tag"] for r in mrows] == ["M1", "M2"] and mrows[0]["arm"] == "noop" and mrows[1]["config_patch"] == arm_patch(cfg, "flat") and mrows[0]["sub"] == MINI_SUB, "mini rows")
        ref = _syn_doc(100, 1.0)
        met = lambda d: {"income": sum(c["profit"] for c in d["cycles_raw"]), "floor": 10.0 * len(d["cycles_raw"]), "yearly": 0.1, "trades": len(d["cycles_raw"]), "n365": 1, "closed": 1.0, "n_cyc": len(d["cycles_raw"])}
        good = {"M1": _syn_doc(100, 1.0), "M2": _syn_doc(90, 0.5, patch=arm_patch(cfg, "flat"), shift=1)}
        j = judge_mini(mrows, good, ref, cfg, metric=met)
        check(j["ok"], "a good mini passes: %s" % [it["text"] for it in j["items"] if not it["ok"]])
        check(any("knee-5 lot = knee-1 lot: buy 0.01 = 0.01" in it["text"] for it in j["items"]), "the knee number is named")
        j = judge_mini(mrows, dict(good, M1=_syn_doc(99, 1.0)), ref, cfg, metric=met)
        check(not j["ok"] and any("cycle count 99" in it["text"] and not it["ok"] for it in j["items"]), "a baseline that does not reproduce fails")
        j = judge_mini(mrows, dict(good, M2=_syn_doc(100, 1.0, patch=arm_patch(cfg, "flat"))), ref, cfg, metric=met)
        check(not j["ok"] and any("did not bite" in it["text"] for it in j["items"]), "a flat arm that does not bite fails")
        j = judge_mini(mrows, dict(good, M2=_syn_doc(90, 0.5, patch={"multi_lots_factor_base_buy": 1.0}, shift=1)), ref, cfg, metric=met)
        check(not j["ok"] and any("config_patch is the asked one" in it["text"] and not it["ok"] for it in j["items"]), "a document with another patch fails")
        j = judge_mini(mrows, dict(good, M2=_syn_doc(90, 0.5, patch=arm_patch(cfg, "flat"), ticks=999, shift=1)), ref, cfg, metric=met)
        check(not j["ok"] and any("same tape" in it["text"] and not it["ok"] for it in j["items"]), "another tape fails")
        check(judge_mini(mrows, good, None, cfg, metric=met)["ok"] is False, "no reference fails")
        txt = render_mini(judge_mini(mrows, good, ref, cfg, metric=met), mrows, "01.11.2026 00:00", mini_caveats())
        check(MINI_PASS in txt and PROV in txt and "EXPECTATION" in txt and BORDER in txt and "DEBT T-623" in txt, "mini report shape")
        txt = render_mini(judge_mini(mrows, dict(good, M1=_syn_doc(99, 1.0)), ref, cfg, metric=met), mrows, "x", [])
        check("SUMMARY: MINI FAIL" in txt and MINI_PASS not in txt, "a failing mini says FAIL")
        with tempfile.TemporaryDirectory() as td:
            # HERMETIC (02.11: the real mini documents in logs/t485_hist/t623mini turned this check red once the mini had run): every path cmd_mini resolves points into td
            with _patched(sys.modules[__name__], MINI_REPORT=os.path.join(td, "m.txt"), MINI_STATE=os.path.join(td, "s.json"), LOG_DIR=td,
                          mini_doc_path=lambda s, e, a: os.path.join(td, "docs", "%s_%s_%s.json.gz" % (s, a, e)), ref_path=lambda s, e, r: os.path.join(td, "ref", "%s_%s_%s.json.gz" % (s, e, r)),
                          champion_name=lambda s: "CAT/deadbeef"):
                outl = []
                with _patched(K, champion_card_config=lambda s: cfg):
                    check(cmd_mini(dry=True, out=outl.append) == 0 and "DRY" in outl[-1], "mini dry starts nothing")
                    check(cmd_mini(report_only=True, out=outl.append, gate=lambda l: True) == 1 and os.path.exists(os.path.join(td, "m.txt")), "report-only with no documents writes a FAIL report")
                    check(not os.path.exists(MINI_REPORT) or os.path.abspath(MINI_REPORT).startswith(os.path.abspath(td)), "the report went into the temp dir")
                    check("SUMMARY: MINI FAIL" in io.open(os.path.join(td, "m.txt"), encoding="utf-8").read(), "the hermetic report says FAIL")
        # the score on synthetic cells
        cells = {}
        for sym in LEGS:
            for route in ROUTES:
                for era in ERAS:
                    base = {"income": 1000.0, "floor": 500.0, "yearly": 1.0, "trades": 100, "n365": 2, "closed": 900.0, "n_cyc": 100, "stop_out": None, "cycles_raw": _syn_doc(3, 1.0)["cycles_raw"]}
                    cells[(sym, era, route, "noop")] = base
                    cells[(sym, era, route, "flat")] = dict(base, income=600.0, floor=200.0, yearly=1.5 if sym != "USDJPY" else 1.0, trades=120, n365=1)
                    if route == "static":
                        cells[(sym, era, route, "ch20")] = dict(base, income=20000.0, floor=10000.0, yearly=1.0)
                        cells[(sym, era, route, "dec8")] = dict(base, income=15000.0, floor=6000.0, yearly=1.25, trades=110)
        recs = paired(cells)
        check(len(recs) == 56, "56 paired records, got %d" % len(recs))
        c = counts(recs, "flat", "adaptive", "mid")
        check(c == {"won": 6, "lost": 0, "tied": 1, "unmeasured": 0, "n": 7}, "paired count %s" % c)
        check(all(r["control"] == "ch20" for r in recs if r["arm"] == "dec8") and counts(recs, "dec8", "static")["won"] == 14, "dec8 is judged against ch20")
        eff = leg_effects(recs, "flat", "static")
        check(len(eff) == 7 and abs(eff["AUDCAD"] - 1.0) < 1e-9 and eff["USDJPY"] == 0.0, "leg effects summed over eras %s" % eff)
        ps = predictions_scored(recs)
        p3 = [p for p in ps if p["id"] == 3 and p["route"] == "adaptive"][0]
        check(p3["hit"] is True and "early 6 won" in p3["value"], "prediction 3 scored: %s" % p3)
        p1 = [p for p in ps if p["id"] == 1 and p["route"] == "static"][0]
        check(p1["hit"] is True and p1["value"] == "7 of 7", "prediction 1: %s" % p1)
        p4 = [p for p in ps if p["id"] == 4 and "flat" in p["text"] and p["route"] == "adaptive"][0]
        check(p4["hit"] is False, "prediction 4 miss on a halved basket count: %s" % p4)
        p5 = [p for p in ps if p["id"] == 5][0]
        check(p5["hit"] is True and p5["value"] == "6 of 7", "prediction 5 (USDJPY: flat = control on the ratio, so dec8 is outside): %s" % p5)
        p8 = [p for p in ps if p["id"] == 8 and p["route"] == "adaptive"][0]
        check(p8["hit"] is False and p8["value"].startswith("ЗАКОН"), "prediction 8 (a law, not a law by sign) %s" % p8)
        # the tie band: a ratio within 2 percent is a tie, outside it a win / loss
        check(K.verdict(1.0, 1.015, TIE) == "tie" and K.verdict(1.0, 1.03, TIE) == "win" and K.verdict(1.0, 0.97, TIE) == "loss", "tie band")
        txt = render_score(cells, [("X", "early", "static", "flat")], recs, "stamp")
        check("PAIRED COUNT" in txt and "MISSING CELLS (1)" in txt and "LEG OR LAW" in txt and "YEAR-LONG BASKETS" in txt and "PREDICTIONS" in txt and PROV in txt and BORDER in txt and "DEBT T-623" in txt, "score report sections")
        check("ПАРНЫЙ СЧЁТ" in txt and "сделок" in txt and txt.count(", control = ch20 (the champion") == 14 and txt.count(", control = noop (USD") == 28, "verdict tables per cell: %d / %d" % (txt.count(", control = ch20 (the champion"), txt.count(", control = noop (USD")))
        check("flat adaptive mid    won 6 lost 0 tied 1 of 7" in txt.replace("  ", " ").replace("  ", " ") or "won 6 lost 0 tied 1" in txt, "the count line")
        # collect_cells with injected readers
        docs = {}
        for sym in LEGS:
            for route in ROUTES:
                for era in ERAS:
                    docs[ref_path(sym, era, route)] = _syn_doc(10, 1.0)
                    docs[arm_doc_path(sym, era, route, "flat")] = _syn_doc(9, 0.5)
        got, miss = collect_cells(reader=lambda p: docs.get(p), base_of=lambda s: cfg, metric=lambda d, e, b: met(d), exists=lambda p: p in docs)
        check(len(got) == 56 and len(miss) == 28 and all(m[3] in ("ch20", "dec8") for m in miss), "collect: %d cells, %d missing" % (len(got), len(miss)))
        # cycle_stats
        d = cycle_stats(_syn_doc(5, 1.0)["cycles_raw"], _syn_doc(5, 1.0)["cycles_raw"])
        check(d["n_differ"] == 0 and d["share"] == 0.0, "identical cycles")
        d = cycle_stats(_syn_doc(5, 1.0)["cycles_raw"], _syn_doc(6, 1.0, shift=1)["cycles_raw"])
        check(d["n_differ"] == 6 and d["first"] == "2011-01-01T00:00:00", "differing cycles %s" % d)
        check(_f(None) == "n/a" and _f(1.23456) == "1.235" and _f(float("nan")) == "n/a", "_f")
    finally:
        subprocess.run, subprocess.Popen = real
    print("[T-623] self-test: %d checks OK" % n[0])
    return 0


class _patched:
    def __init__(self, obj, **kw):
        self.obj, self.kw, self.old = obj, kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = getattr(self.obj, k)
            setattr(self.obj, k, v)
        return self

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(self.obj, k, v)
        return False


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="T-623: the form of the lot ladder on the history eras - plan, manifests, chain, the judged local mini-run, the farm launcher, the paired score")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--chain", action="store_true")
    ap.add_argument("--after", default="T623_lotform_prev", help="--chain: the detached job the queue waits for (a name without a marker = start at once)")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--one-local", nargs=4, metavar=("SYM", "ERA", "ARM", "ROUTE"), help="(the mini's worker) one local run through t485_reserve.run_history")
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=ERAS)
    ap.add_argument("--wait-hours", type=float, default=0.0)
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--stamp", default="", help="the output of `date` for the report's %s line" % PROV)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.one_local:
        sym, era, arm, route = a.one_local
        out = run_one_local(sym, era, arm, route)
        say("[T-623] written %s" % rel(out))
        return 0
    if a.plan:
        return cmd_plan(a.write)
    if a.chain:
        return cmd_chain(a.write, a.after)
    if a.mini:
        return cmd_mini(dry=a.dry, report_only=a.report_only, stamp=a.stamp)
    if a.launch:
        if a.stage is None:
            ap.error("--launch needs --stage 1|2")
        return cmd_launch(a.stage, a.era, dry=a.dry, wait_hours=a.wait_hours)
    if a.score:
        return cmd_score(a.write, stamp=a.stamp)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
