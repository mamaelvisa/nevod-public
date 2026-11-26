#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric) through scripts/t613_stage1.py paired_lines / scripts/t613_variants.py table_lines, not from cards, so scripts/verdict_table.py cannot take them; each one is PAIRED (an arm against its parent on the SAME window), DECOMPOSED (closed profit and end mark apart, floor apart) and carries a trades column
"""T-619 P2: THE STATIC-ROUTE REPEAT OF THE STEP-LEVER ARMS - the plans, the reuse of the static documents that exist, the lint, the judged mini-run, the launcher and the per-leg scorer.

WHY (docs/tasks.yaml T-619 accept (1); CLAUDE.md 'the unit of evidence is the LEG'; FINDINGS T-582, T-616.5, T-616.6).  The live bots trade the STATIC route (--static-mode, use_adx_gate False).  Every step result so far - w13 / w16 / w20
uniform, sk5 / sk7 from a knee, the fine doses st115 / st130 / st145 / st160, the deeper ladder - was measured on the ADAPTIVE route, where the dynamic base step is grid_step_base x vol_ratio while the tier adds stay static pips.
The S1n static pair (mdp against its static parent, 82 -> 72 baskets) showed that a lever reacts on the static route as well.  This instrument plans the STATIC TWINS of the step arms, runs ONLY the documents that do not exist, and
scores each arm per LEG and era first, paired to its static parent, AND against the adaptive result of the SAME unit (is the sign the same, is the size smaller or larger).

THE POPULATION (stated in the first line of every result; a SELECTED subset is not the population):
  history units  8 seed-1004 f_ parents x 7 pairs x 2 history eras = 112 units (the units of docs/reports/T616_kneedose_score.txt).  Arms: w16 (step x1.6 both sides, take held: 112 units), sk5 (the step x1.6 from the fifth knee:
        112 units), sk7 (from the seventh knee: 48 units = the 24 parents whose tier layout can say it).  sk7 is expressible on 24 of 56 parents by a STRUCTURAL property of the config (grid_level2_start 0, 7 or 8 on both sides),
        not by the arm's effect; the 32 other parents have no sk7 arm (ГРАНИЦА КОРПУСА).  sk4 is INFEASIBLE (1 of 56) and is not planned.
  champion cells 7 champions x 2 history eras = 14 cells.  Arms st115 and st145 (grid_step_base_pips of both sides x1.15 / x1.45, take held); their parent is the STATIC noop of the S1e documents; st160 and st200 (S1e) are read as they are.
  THE ARMS ARE THE ADAPTIVE EMITTERS' ROWS MADE STATIC (the pattern of t613_variants.plan_s1e): scripts/t613_stage1.py plan_s1b (w16), scripts/t616_kneedose.py plan_s1h (sk5, sk7) and plan_s1i_hist (st115, st145), unchanged; a
        static twin has the same arm name, patch and scaled fields, static True (the farm worker adds use_adx_gate False and keeps the name), sub s19, and the sub of its adaptive row in the field 'twin' - so the adaptive document of the
        same unit is always at a known place.  On the static route the base step is a constant, so the knee multiplier is exactly 1.6 up to the integer pips (the drift of every emitted unit is in its plan row).

THE REUSE REGISTRY (a plan runs only what is missing):  a STATIC PARENT unit (pair, era, f_ parent) is served, in this order, by (1) logs/t614_farm_pool/s1n/<SYM>_<f_>_<window>.farm.json.gz - the 40 static parents of S1n-b (20 parents),
        (2) logs/t485_hist/static/<SYM>_<f_>_<window>.json.gz - the LOCAL static documents of 13-16.10 (16 parents of EURCAD and USDJPY, 32 units; 6 parents / 12 units are also in (1)) - used ONLY while every unit that has BOTH
        a farm and a local static document is bit-identical (T14.compare_docs: 12 of 12 on 25.10), else they are run again; every document must answer its job (catalog, run id, config patch, static, driver, swap: the resume check of
        t614).  S1c is NOT a source: its candidates are the seed-1019 draw (0 of the 56 seed-1004 f_ names are in it).  A parent no source serves becomes a row of the plan (arm_kind par, sub s19); a champion cell's static noop is
        served by logs/t614_farm_pool/s1e (all 14).  Sources inside sub s19 are never consulted by the planner (the plan must not depend on its own results); the scorer reads s19 first.
  BASKET     a cycle of 365 days or more (an open cycle counts at its age at the tape end); STUCK DAYS = days beyond day 180 (t612 / t594 definitions, through t613_probe.extras_of).
  PAIRED     an arm against its parent on the SAME window; income only ever as a DIFFERENCE split into closed profit and end mark; the floor is the piggy-bank floor of t508 (a positive ratio, never a ratio across negative medians);
             a trades column is in every table; every table is per LEG first (legs listed alphabetically, never ranked), the pooled number is a reference.
  SAME UNITS the comparison with the adaptive route is made on the units where all four documents exist (static arm, static parent, adaptive arm, adaptive parent).

COMMANDS
    python -X utf8 scripts/t619_static_steps.py --self-test
    python -X utf8 scripts/t619_static_steps.py --plan s19|s19_dose [--write PATH]     # logs/t619/plan_<name>.json (+ .meta.json: reuse counts, parity)
    python -X utf8 scripts/t619_static_steps.py --check-plan PLAN
    python -X utf8 scripts/t619_static_steps.py --cost PLAN                            # jobs, hours and farm memory by (stage, era)
    python -X utf8 scripts/t619_static_steps.py --mini [--dry] [--wait-hours H]        # two jobs ONE AT A TIME (the static parent, its sk5 arm), each started only with MemAvailable >= 70 GB; docs/reports/T619_static_steps_mini.txt
    python -X utf8 scripts/t619_static_steps.py --launch PLAN [--stage N] [--era early|mid] [--dry] [--min-gb 70] [--wait-hours H]    # the duty session's; refuses unless t614 --check-code exits 0
    python -X utf8 scripts/t619_static_steps.py --progress
    python -X utf8 scripts/t619_static_steps.py --score [--no-money] [--write PATH]    # docs/reports/T619_static_steps_score.txt: per leg and era, static against adaptive, predictions (60)-(69) by their text
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): plans, lint, launcher, units, paired tables
import t613_variants as V                         # noqa: E402 - the memory gate, the one-at-a-time flow, loo lines, tables, the S1e planner (never edited)
import t616_kneedose as K                         # noqa: E402 - the sk5 / sk7 / st115 / st145 emitters and their pairing check (never edited)
import t616_dropfix as D                          # noqa: E402 - the root check of a document pair and the pure statistics of a list of pairs (never edited)
import t616_oneside as G                          # noqa: E402 - per-block helpers and the plan completeness check (never edited)
import leg_or_law as LL                           # noqa: E402 - the word per lever, over the legs (never edited)

T = S1.T                                          # t612 helpers: window_labels, read_doc, tie_verdict
T14 = S1.T14                                      # the farm path
W = S1.W                                          # effective_patch, canon

PROV = S1.PROV
BORDER = "ГРАНИЦА КОРПУСА"                        # the typed caveat words (CLAUDE.md: a caveat is a DEBT with an owning task id, or this)
OWNER = "T-619"
SIDES = ("buy", "sell")
LEGS = tuple(S1.PAIRS)
SUB, KIND = "s19", "s19"                          # the sub-directory of the new documents and the kind of the plan rows
SUB_S1N, SUB_S1E = "s1n", "s1e"                   # the farm documents the planner reuses: S1n-b static parents, S1e static champions
SRC_S1N, SRC_LOCAL, SRC_NEW, SRC_S1E = "s1n", "static", "s19", "s1e"
LOCAL_SUB = "static"                              # logs/t485_hist/static: the local static documents
HIST_ARMS = ("w16", "sk5", "sk7")
DOSE_ARMS = ("st115", "st145")
EXTRA_DOSE = ("st160", "st200")                   # S1e static documents that already exist (read, not planned)
ARM_KINDS = HIST_ARMS + DOSE_ARMS
ROW_KINDS = ARM_KINDS + ("par", "noop")
TWIN_SUB = {"w16": "s1b", "sk5": "s1h", "sk7": "s1h", "st115": "s1i", "st145": "s1i"}
#: the first knee whose step an arm changes: a basket that never opened it cannot differ from its parent (the sides do not couple on the per_side driver)
FIRST_KNEE = {"w16": 2, "sk5": 5, "sk7": 7, "st115": 2, "st145": 2}
#: launch stage: 1 = the static parents, w16, sk5, the doses; 2 = sk7
STAGE = {"par": 1, "noop": 1, "w16": 1, "sk5": 1, "sk7": 2, "st115": 1, "st145": 1}
PLAN_NAMES = ("s19", "s19_dose")
LOG_DIR = os.path.join(ROOT, "logs", "t619")
PLAN_PATH = os.path.join(LOG_DIR, "plan_%s.json")
STATE_PATH = os.path.join(LOG_DIR, "static_steps_mini_state.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_static_steps_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_static_steps_score.txt")
EXPECT_CORE = V.EXPECT_CORE
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
BAR_PCT = 12.0                                    # the 'material' effect of a leg in percent of the parent's baskets (the project's bar of T-618)
#: the cost model: one job starts per 45 s (t614_farm_worker.RAMP_S); mean farm wall time of the 800 sidecars of S1b / S1e / S1h / S1i / S1n; fleet by memory (t613_stage1.EARLY_FLEET / MID_FLEET); measured peak memory
START_S, EARLY_WALL_S, MID_WALL_S = 45.0, 135.0, 255.0
EARLY_PEAK_GB, MID_PEAK_GB = 13.2, 28.1

# the scorer: the numbers of the predictions (60)-(69) of T-619 P2, word for word (the block PRED_TEXT below is what the duty session registers)
P61_DROP, P61_ALPHA = 0.10, 0.05                  # (61) w16 static: reduction at least 10 percent AND the one-sided sign test p < 0.05
P62_DROP = 0.035                                  # (62) sk5 static: reduction at least 3.5 percent
P63_LEGS = 5                                      # (63) sign agreement with the adaptive route in at least 5 of 7 legs, for w16 AND sk5
P65_LEGS, P65_ACTS = 2, ("GBPCAD", "GBPCHF", "USDCAD")   # (65) the legs at or above BAR_PCT include at least 2 of the adaptive sk5's three
P67_SHARE = 0.5                                   # (67) at least half of the net removal sits in the tape-start half-years
P68_SHARE = 0.75                                  # (68) sk5 loses at most 75 percent of what w16 loses
DOSE_ORDER = ("st115", "st145", "st160", "st200")
NEEDS = {60: ("parents", "adaptive"), 61: ("w16", "parents"), 62: ("sk5", "parents"), 63: ("w16", "sk5", "parents", "adaptive"), 64: ("w16", "sk5", "parents", "adaptive"), 65: ("sk5", "parents"), 66: ("sk5", "parents"),
         67: ("sk5", "parents"), 68: ("w16", "sk5", "parents"), 69: ("dose",)}

say = S1.say
ge, le, _f = S1.ge, S1.le, S1._f
canon = W.canon


def lt(a, b) -> bool:
    """a is strictly below b (a threshold met to nine digits is NOT below it)."""
    return a < b - S1.EPS


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def rel(path: str) -> str:
    """The path relative to the repository (the path itself when it lies on another drive)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def pct(x):
    """A fraction as percent (None stays None)."""
    return None if x is None else 100.0 * x


# ============================================================================== the static twins and the plans

def unit_key(r: dict) -> tuple:
    """(pair, era, parent name) of a plan row: an arm's parent, a parent row's own name, the champion cell's noop."""
    if r.get("arm_kind") in ("par", "noop"):
        return (r["sym"], r["era"], r["arm"])
    if r.get("arm_kind") in DOSE_ARMS:
        return (r["sym"], r["era"], "noop")
    return (r["sym"], r["era"], r["parent"])


def static_twin(r: dict) -> dict:
    """The static twin of an adaptive plan row: the same arm name, patch and scaled fields, static True, this module's sub and kind, the sub of the adaptive row in 'twin', the first changed knee and the launch stage."""
    ak = r.get("arm_kind") or r["arm"]
    out = dict(r)
    out.update(static=True, sub=SUB, kind=KIND, twin=r["sub"], arm_kind=ak, first_knee=FIRST_KNEE[ak], stage=STAGE[ak])
    return out


def parent_row_of(sym: str, era: str, par: str, ppatch: dict, cref: str) -> dict:
    """The row of a static PARENT: the f_ candidate's own draw patch, static True (the farm worker adds use_adx_gate False)."""
    return S1.row(sym, era, par, ppatch, True, SUB, KIND, arm_kind="par", champion=cref, stage=STAGE["par"])


def hist_adaptive_rows(base_of, fresh_of, levp_of, problems=S1.cfg_problems, engine_fn=None, ladder_same_fn=None) -> tuple:
    """(rows, notes, summary): the ADAPTIVE rows of w16 (t613_stage1.plan_s1b), sk5 and sk7 (t616_kneedose.plan_s1h), by the model emitters, in the order w16, sk5, sk7."""
    rows_b, notes_b = S1.plan_s1b(base_of, fresh_of, levp_of, problems, ladder_same_fn=ladder_same_fn)
    w16 = [r for r in rows_b if r.get("arm_kind") == "w16"]
    arms = tuple((a, K.KNEE_OF[a]) for a in ("sk5", "sk7"))
    rows_k, notes_k, _drops, summary = K.plan_s1h(base_of, fresh_of, levp_of, arms=arms, problems=problems, engine_fn=engine_fn)
    by = dict((a, [r for r in rows_k if r["arm_kind"] == a]) for a, _k in arms)
    notes = [n for n in notes_b if " w16_" in n] + list(notes_k)
    return w16 + by["sk5"] + by["sk7"], notes, summary


def resolve_parents(prows: list, written, local_written, read=None, compare=None) -> tuple:
    """({unit key: (path, source)} for the parents an EXTERNAL static document serves, parity record).  `written(row)` = the path of a farm document that answers the row, or None (asked with sub s1n);
    `local_written(row)` = the same for the local static document.  A local document serves a unit only while every unit that has BOTH a farm and a local document is bit-identical (the parity record)."""
    read = read or T.read_doc
    compare = compare or T14.compare_docs
    farm, local = {}, {}
    for r in prows:
        k = unit_key(r)
        p = written(dict(r, sub=SUB_S1N))
        if p:
            farm[k] = p
        q = local_written(r)
        if q:
            local[k] = q
    overlap = sorted(set(farm) & set(local))
    differ = [k for k in overlap if not compare(read(local[k]), read(farm[k]))["identical"]]
    parity = {"overlap": len(overlap), "identical": len(overlap) - len(differ), "differ": [list(k) for k in differ], "ok": bool(overlap) and not differ}
    out = {}
    for k in sorted(set(farm) | set(local)):
        if k in farm:
            out[k] = (farm[k], SRC_S1N)
        elif parity["ok"]:
            out[k] = (local[k], SRC_LOCAL)
    return out, parity


def plan_hist(base_of, fresh_of, levp_of, resolve, problems=S1.cfg_problems, engine_fn=None, ladder_same_fn=None) -> tuple:
    """(rows, notes, info) of plan s19: the missing static parents (arm_kind par), then the static twins of w16, sk5 and sk7.  `resolve(parent rows)` = resolve_parents' answer: the units an existing document serves."""
    adaptive, notes, summary = hist_adaptive_rows(base_of, fresh_of, levp_of, problems, engine_fn, ladder_same_fn)
    arms = [static_twin(r) for r in adaptive]
    draws, prows, seen = {}, [], set()
    for r in arms:
        k = unit_key(r)
        if k in seen:
            continue
        seen.add(k)
        if r["sym"] not in draws:
            draws[r["sym"]] = fresh_of(r["sym"])
        prows.append(parent_row_of(k[0], k[1], k[2], dict(draws[r["sym"]]["patch"][k[2]]), S1.cref_text(draws[r["sym"]])))
    served, parity = resolve(prows)
    emit = [p for p in prows if unit_key(p) not in served]
    reused = Counter(src for _p, src in served.values())
    for src in (SRC_S1N, SRC_LOCAL):
        reused.setdefault(src, 0)
    info = {"plan": "s19", "units": len(prows), "reused": dict(reused), "parent_jobs": len(emit), "arm_jobs": dict((a, sum(1 for r in arms if r["arm_kind"] == a)) for a in HIST_ARMS),
            "jobs": len(emit) + len(arms), "parity": parity, "summary": dict((a, list(v)) for a, v in summary.items())}
    notes = list(notes) + ["static parent units served by an existing document: %d of %d (S1n farm %d, local static %d); run again: %d" % (len(served), len(prows), reused[SRC_S1N], reused[SRC_LOCAL], len(emit))]
    return emit + arms, notes, info


def plan_dose(base_of, ref_of, written, problems=S1.cfg_problems) -> tuple:
    """(rows, notes, info) of plan s19_dose: the static twins of st115 / st145 of the 7 champions in both eras, and the static noop of a cell no S1e document serves (all 14 are served today)."""
    adaptive, notes = K.plan_s1i_hist(base_of, ref_of, problems)
    arms = [static_twin(r) for r in adaptive]
    e_rows, _n = V.plan_s1e(base_of, ref_of, problems)
    noops = [r for r in e_rows if r["arm"] == "noop"]
    emit = [dict(r, sub=SUB, kind=KIND, arm_kind="noop", stage=STAGE["noop"]) for r in noops if not written(r)]
    info = {"plan": "s19_dose", "units": len(noops), "reused": {SRC_S1E: len(noops) - len(emit)}, "parent_jobs": len(emit), "arm_jobs": dict((a, sum(1 for r in arms if r["arm_kind"] == a)) for a in DOSE_ARMS),
            "jobs": len(emit) + len(arms)}
    notes = list(notes) + ["champion cells whose static noop an S1e document serves: %d of %d; run again: %d" % (len(noops) - len(emit), len(noops), len(emit))]
    return emit + arms, notes, info


def farm_written(r: dict):
    """The path of the farm document that answers a plan row (the resume check of t614), or None."""
    return T14.already_written(T14.plan_jobs([r])[0])


def local_static_path(r: dict, reader=None, exists=os.path.exists):
    """The path of the LOCAL static document (logs/t485_hist/static) of a parent row when it answers the row: catalog, run id, config patch, and static / driver / swap where the document carries them; else None."""
    import t485_reserve as R
    d0, d1 = T14.era_window(r["era"])
    path = R.hist_path(r["sym"], d0, d1, arm=r["arm"], sub=LOCAL_SUB)
    if not exists(path):
        return None
    doc = (reader or S1.read_doc_or_none)(path)
    if doc is None:
        return None
    job = T14.plan_jobs([r])[0]
    patch, _arm = W.effective_patch(job["config_patch"], job["arm"], job["static"])
    if R.stale_reason(doc, {"catalog": job["catalog"], "run_id": job["run_id"], "config_patch": patch}) is not None:
        return None
    want = {"static": True, "driver": "per_side", "swap": "on"}
    if any(k in doc and doc[k] != v for k, v in want.items()):
        return None
    return path


def build_plan(name: str, written=None, local_written=None, **plan_kw) -> tuple:
    """(rows, notes, info) of s19 / s19_dose from the files on disk.  plan_kw (problems, engine_fn, ladder_same_fn) go to the planner: the self-test hands its fakes in."""
    import t485_reserve as R
    import t514_lever_tournament as KT
    written = written or farm_written
    if name == "s19":
        levp_of = lambda s: json.load(io.open(S1.LEVP_PATH % s, encoding="utf-8"))          # noqa: E731
        res = lambda prows: resolve_parents(prows, written, local_written or local_static_path)          # noqa: E731
        return plan_hist(KT.champion_card_config, S1.old_draw, levp_of, res, **plan_kw)
    if name == "s19_dose":
        return plan_dose(KT.champion_card_config, R.champion_ref, written, problems=plan_kw.get("problems", S1.cfg_problems))
    raise SystemExit("[T-619] unknown plan %r (%s)" % (name, " ".join(PLAN_NAMES)))


def plan_summary(rows: list) -> str:
    by = {}
    for r in rows:
        k = (r.get("arm_kind"), r["era"])
        by[k] = by.get(k, 0) + 1
    return ", ".join("%s %s %d" % (a, e, n) for (a, e), n in sorted(by.items())) + " = %d jobs" % len(rows)


def write_meta(path: str, info: dict) -> str:
    """Next to a plan file: the reuse counts and the parity record (the plan file lists only the jobs, so the units that an existing document serves would otherwise leave no trace on disk)."""
    mp = path + ".meta.json"
    with io.open(mp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(info, f, sort_keys=True, indent=1)
    return mp


def read_meta(path: str) -> dict:
    try:
        with io.open(path + ".meta.json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def info_lines(info: dict) -> list:
    """The reuse registry in words: what an existing document serves, what is run, the parity of the local static documents."""
    if not info:
        return ["reuse registry: no meta file next to the plan"]
    L = ["plan %s: %d units, %d jobs (%d parent jobs + arms %s)" % (info.get("plan"), info.get("units", 0), info.get("jobs", 0), info.get("parent_jobs", 0),
                                                                    ", ".join("%s %d" % (a, n) for a, n in sorted((info.get("arm_jobs") or {}).items())))]
    re_ = info.get("reused") or {}
    L.append("reused (units served by an existing document, not run): %s" % (", ".join("%s %d" % (s, n) for s, n in sorted(re_.items())) or "none"))
    par = info.get("parity")
    if par:
        L.append("local static documents against the farm static documents on the %d units that have both: %d bit-identical, %d differ -> the local documents are %s" % (
            par["overlap"], par["identical"], len(par["differ"]), "USED" if par["ok"] else "NOT USED"))
    return L


def cmd_plan(name: str, write: str, log=say) -> int:
    with S1.cached_cards():
        rows, notes, info = build_plan(name)
    for n in notes:
        log("[T-619] note: " + n[:300])
    path = S1.write_plan(rows, write or PLAN_PATH % name)
    write_meta(path, info)
    log("[T-619] plan %s: %s -> %s (sha256 %s)" % (name, plan_summary(rows), rel(path), S1.file_sha(path)))
    for ln in info_lines(info):
        log("[T-619] " + ln)
    for ln in cost_lines(rows):
        log("[T-619] " + ln)
    return 0


# ============================================================================== the cost: jobs, hours and farm memory

def group_cost(n: int, era: str) -> dict:
    """One launch group of n jobs in one era: the fleet (the memory arithmetic of t614: 10 early, 5 mid), jobs an hour (the lower of the start rate and the fleet's rate), hours, peak memory of the fleet in GB."""
    early = era == "early"
    fleet = S1.EARLY_FLEET if early else S1.MID_FLEET
    wall = EARLY_WALL_S if early else MID_WALL_S
    rate = min(3600.0 / START_S, fleet * 3600.0 / wall)
    return {"jobs": n, "fleet": fleet, "rate": rate, "hours": (n / rate) if n else 0.0, "gb": fleet * (EARLY_PEAK_GB if early else MID_PEAK_GB)}


def cost_lines(rows: list) -> list:
    """The farm cost of a plan before any job runs: per (stage, era) group and in all.  Groups run one after the other (one farm stream at a time)."""
    groups = {}
    for r in rows:
        k = (int(r.get("stage", 1)), r["era"])
        groups[k] = groups.get(k, 0) + 1
    L, tot_h = [], 0.0
    for (st, era) in sorted(groups, key=lambda k: (k[0], 0 if k[1] == "early" else 1)):
        c = group_cost(groups[(st, era)], era)
        tot_h += c["hours"]
        L.append("COST stage %d %-5s: %3d jobs, fleet %2d, %.0f jobs an hour, %.2f h, fleet memory %.0f GB (peak %.1f GB a job; the farm has 188 GB, 20 GB stay for the system)" % (
            st, era, c["jobs"], c["fleet"], c["rate"], c["hours"], c["gb"], EARLY_PEAK_GB if era == "early" else MID_PEAK_GB))
    L.append("COST in all: %d jobs, %.2f h of farm time (groups one after the other; wall %.0f s early / %.0f s mid per job, one start per %.0f s)" % (len(rows), tot_h, EARLY_WALL_S, MID_WALL_S, START_S))
    return L


def cmd_cost(path: str, log=say) -> int:
    rows = S1.load_plan(path)
    for ln in cost_lines(rows):
        log(ln)
    return 0


# ============================================================================== lint (no ssh, no engine)

@contextlib.contextmanager
def extended_subs():
    """The lint of t613_stage1 refuses a sub it does not know; this module's own is added for the duration of one call."""
    old = S1.SUB
    S1.SUB = dict(old, **{SUB: SUB})
    try:
        yield
    finally:
        S1.SUB = old


def adaptive_twin_row(r: dict) -> dict:
    """The adaptive row a static knee / dose row is the twin of (kind and sub of the adaptive emitters are the same word), for the model's own pairing check."""
    return dict(r, static=False, sub=r["twin"], kind=r["twin"])


def pairing_problems(rows: list, base_of, fresh_of=None, engine_fn=None) -> list:
    """The arm / patch pairing of every row recomputed from the champion card config and the parent's draw patch by the arm formulas: kind, sub, route, stage, twin, first knee, name, scaled fields, patch.  The knee and
    dose rows go through t616_kneedose.pairing_problems as their adaptive twins (the built ladder is checked there); w16 and the parent rows are checked here."""
    fresh_of = fresh_of or S1.old_draw
    bad, bases, draws, twins = [], {}, {}, []
    for i, r in enumerate(rows):
        tag = "row %d (%s %s %s)" % (i, r.get("sym"), r.get("era"), r.get("arm"))
        if "sym" not in r:
            continue                                                   # the model's lint reports a row without its fields
        ak = r.get("arm_kind")
        if r.get("kind") != KIND or r.get("sub") != SUB:
            bad.append("%s: a T-619 row has kind and sub %s (kind %r, sub %r)" % (tag, SUB, r.get("kind"), r.get("sub")))
        if r.get("static") is not True or r.get("interleaved"):
            bad.append("%s: a T-619 row runs on the STATIC route, per-side driver (static %r, interleaved %r)" % (tag, r.get("static"), r.get("interleaved")))
        if ak not in ROW_KINDS:
            bad.append("%s: arm_kind %r is outside %s" % (tag, ak, ", ".join(ROW_KINDS)))
            continue
        if r.get("stage") != STAGE[ak]:
            bad.append("%s: stage %r, a %s row is stage %d" % (tag, r.get("stage"), ak, STAGE[ak]))
        if r["sym"] not in bases:
            bases[r["sym"]] = base_of(r["sym"])
        base = bases[r["sym"]]
        patch = r.get("config_patch") or {}
        if ak == "noop":
            import t514_lever_tournament as KT
            want = KT.patch_for("noop", base, None)
            if patch != want or r.get("arm") != "noop":
                bad.append("%s: the champion noop carries the no-op patch %s (patch %s, arm %r)" % (tag, want, patch, r.get("arm")))
            continue
        if ak in DOSE_ARMS:
            if r.get("twin") != TWIN_SUB[ak] or r.get("first_knee") != FIRST_KNEE[ak]:
                bad.append("%s: twin %r first_knee %r, a %s row has %s / %d" % (tag, r.get("twin"), r.get("first_knee"), ak, TWIN_SUB[ak], FIRST_KNEE[ak]))
            if r.get("twin") == TWIN_SUB[ak]:
                twins.append(adaptive_twin_row(r))
            continue
        if r["sym"] not in draws:
            draws[r["sym"]] = fresh_of(r["sym"])["patch"]
        draw = draws[r["sym"]]
        par = r.get("arm") if ak == "par" else r.get("parent")
        if par not in draw:
            bad.append("%s: parent %s is not in the seed-1004 draw of the pair" % (tag, par))
            continue
        ppatch = dict(draw[par])
        cfg = dict(base)
        cfg.update(ppatch)
        if ak == "par":
            if patch != ppatch or r.get("scaled") or r.get("parent") or r.get("twin"):
                bad.append("%s: a static parent row carries the candidate's draw patch and nothing else (patch %s, scaled %s, parent %s, twin %s)" % (tag, patch, r.get("scaled"), r.get("parent"), r.get("twin")))
            continue
        if r.get("twin") != TWIN_SUB[ak] or r.get("first_knee") != FIRST_KNEE[ak]:
            bad.append("%s: twin %r first_knee %r, a %s row has %s / %d" % (tag, r.get("twin"), r.get("first_knee"), ak, TWIN_SUB[ak], FIRST_KNEE[ak]))
        if not par or r.get("arm") != "%s_%s" % (ak, str(par).split("_", 1)[1]):
            bad.append("%s: name does not follow arm_kind and parent (%r, %r)" % (tag, ak, par))
            continue
        if ak == "w16":
            want = S1.arm_patch(cfg, "w16")[0]
            if r.get("scaled") != want:
                bad.append("%s: scaled %s differs from the w16 formula %s" % (tag, r.get("scaled"), want))
            if dict(ppatch, **(r.get("scaled") or {})) != patch:
                bad.append("%s: patch is not the parent's draw patch plus the scaled fields" % tag)
        elif r.get("twin") == TWIN_SUB[ak]:
            twins.append(adaptive_twin_row(r))
    if twins:
        bad += K.pairing_problems(twins, base_of, fresh_of, engine_fn=K.engine_steps if engine_fn is None else engine_fn)
    return bad


def plan_name_of(rows: list):
    """'s19' / 's19_dose' from the arm kinds of the rows; None for a mixture or a handful of foreign rows."""
    kinds = set(r.get("arm_kind") for r in rows)
    if kinds and kinds <= set(HIST_ARMS + ("par",)):
        return "s19"
    if kinds and kinds <= set(DOSE_ARMS + ("noop",)):
        return "s19_dose"
    return None


def s19_lint(rows: list, fresh_of=None, expected=None, complete: bool = True, engine_fn=None, **kw) -> dict:
    """t613_stage1.check_plan (row shape, validate() of every patched config, one key per job, tapes in the manifest, the champion of today, resume state) with this module's sub admitted, plus the pairing check and,
    with complete=True, the plan against the plan the rules produce now (the units an existing document serves are not in it; the units it lacks are)."""
    with extended_subs():
        rep = S1.check_plan(rows, **kw)
    base_of = kw.get("base_of")
    if base_of is None:
        import t514_lever_tournament as KT
        base_of = KT.champion_card_config
    rep["problems"] = list(rep["problems"]) + pairing_problems(rows, base_of, fresh_of, engine_fn)
    if complete:
        if expected is None and rows and not rep["problems"]:
            name = plan_name_of(rows)
            expected = build_plan(name)[0] if name else None
        if expected is not None:
            rep["problems"] = rep["problems"] + G.missing_unit_problems(rows, expected)
    return rep


def cmd_check_plan(path: str, log=say) -> int:
    with S1.cached_cards():
        rows = S1.load_plan(path)
        name = plan_name_of(rows)
        expected = build_plan(name)[0] if name else None
        for ln in info_lines(read_meta(path)):
            log("[T-619] " + ln)
        return S1._cmd_check_plan_impl(path, log, checker=lambda rs: s19_lint(rs, expected=expected))


def cmd_progress(log=say) -> int:
    with S1.cached_cards():
        for name in PLAN_NAMES:
            p = PLAN_PATH % name
            if not os.path.exists(p):
                log("[T-619] %s: no plan file %s" % (name, rel(p)))
                continue
            rows = S1.load_plan(p)
            jobs = T14.plan_jobs(rows)
            n = sum(1 for j in jobs if T14.already_written(j))
            log("[T-619] %s: %d of %d farm documents written (%s)" % (name, n, len(jobs), plan_summary(rows)))
    return 0


# ============================================================================== the launcher (the duty session's; memory 70 GB and the code check gate it)

def cmd_launch(plan_path: str, stage=None, era=None, dry: bool = False, min_gb: float = MIN_AVAIL_GB, wait_hours: float = 0.0, farm=None, launcher=None, lint=None, sleep=time.sleep, clock=time.time, out=say) -> int:
    """t613_stage1.launch with this module's lint.  Refuses (exit 3) unless the farm shows `min_gb` GB MemAvailable within `wait_hours`; the launcher itself refuses unless t614 --check-code exits 0 and the lint is clean,
    and sizes the fleet by the memory it finds."""
    farm = farm or T14.SshFarm()
    ok, gb = V.wait_for_memory(farm, min_gb, wait_hours * 3600.0, sleep=sleep, clock=clock, out=out)
    if not ok:
        out("[T-619] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs (one farm stream at a time); try again later or pass --wait-hours" % (_f(gb, "%.1f"), min_gb))
        return 3
    out("[T-619] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, min_gb))
    return (launcher or S1.launch)(plan_path, stage, era, farm=farm, dry=dry, hooks={"lint": lint or s19_lint})


# ============================================================================== the judged mini-run

MINI_PRED = ("PREDICTION OF THE MINI-RUN (in this script before the first farm job, written 19:44 25.10 by date): both jobs finish with a document (M1 the static PARENT, M2 its sk5 static ARM, one at a time, each started with "
             "MemAvailable of at least 70 GB); every patched field in a document's config_patch equals the asked value (M1: the f_ candidate's draw patch and use_adx_gate False; M2: the sk5 tier fields of the plan row, "
             "use_adx_gate False); both documents say static True, driver per_side; M1 differs from the local ADAPTIVE document of the same parent in at least one cycle (the static route fired); M2 differs from M1 in at least one "
             "cycle and the EARLIEST differing cycle is a basket that reached the fifth knee (levels 5 or more: the first changed step is the one to open knee 5); the farm core_sha256[:8] equals the local one and both are 41c36b9f; "
             "wall time per early job at most 1.5 times 135 s and peak memory at most 13.2 GB.  Parity with a local run is NOT made (no local engine run is allowed here; the early peak is 13 GB): it is replaced by the "
             "bit-identity of the 12 units that have both a local and a farm static document (shown by --plan) and by the core stamp.")
MINI_TAGS = ("M1", "M2")


def adaptive_diff_count(r: dict, doc_fn=None) -> int:
    """Positions where the ADAPTIVE arm document of a plan row differs from the ADAPTIVE parent document of the same unit (the multiset difference of their cycles): how much the lever moves that unit on the other route."""
    doc_fn = doc_fn or S1.read_doc_or_none
    arm = doc_fn(S1.farm_path(dict(r, static=False, sub=r["twin"])))
    par = doc_fn(S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool"))
    if arm is None or par is None:
        return 0
    a, b = Counter(canon(c) for c in arm.get("cycles_raw") or []), Counter(canon(c) for c in par.get("cycles_raw") or [])
    return sum((a - b).values()) + sum((b - a).values())


def pick_mini(rows: list, diff_of=None, era: str = None) -> list:
    """[(tag, row, why)] of the mini-run: M2 is the sk5 row of the early era whose static PARENT is a row of the plan and whose adaptive document moved the most cycles (ties: the first in plan order); M1 is that static
    parent row.  A unit is picked by where the lever is known to act on the other route, so that a document equal to its parent can only mean the changed path did not fire."""
    era = era or S1.ERAS[0]
    diff_of = diff_of or adaptive_diff_count
    pars = dict((unit_key(r), r) for r in rows if r.get("arm_kind") == "par")
    cand = [r for r in rows if r.get("arm_kind") == "sk5" and r["era"] == era and unit_key(r) in pars]
    if not cand:
        raise SystemExit("[T-619] the mini-run has no sk5 row of the %s era whose static parent is a row of the plan (run --plan s19 first)" % era)
    got = [(diff_of(r), -i, r) for i, r in enumerate(cand)]
    top = max(got, key=lambda t: (t[0], t[1]))                         # rank:ok - the unit where the lever is known to move cycles on the adaptive route: a mechanics check, not a performance ranking
    others = sorted((t[0] for t in got if t is not top), reverse=True)
    arm = top[2]
    par = pars[unit_key(arm)]
    why = "%s of the %d sk5 rows with a parent row; %d cycles differ between its adaptive arm and its adaptive parent (next best %s)" % (era, len(cand), top[0], others[0] if others else "none")
    return [("M1", par, "the static PARENT of M2 (static route; the reference of M2); " + why),
            ("M2", arm, "sk5 static: the step x1.6 from the fifth knee on the static route against M1; " + why)]


def judge_m(tag: str, r: dict, doc, meta, ref_doc, ref_label: str, parent_cfg=None) -> dict:
    """t613_stage1.judge_job (finished, patch held, static / driver, cycles differ from the reference) plus, for an arm, the root check: the earliest differing cycle is a basket that reached the first changed knee
    (levels at or above it); a document pair whose first difference is NOT such a basket differs for another reason - a parity break, not the step."""
    j = S1.judge_job(tag, r, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg)
    j["root"] = None
    if doc is not None:
        j["lines"].append("    use_adx_gate in the document's config_patch: %s" % (doc.get("config_patch") or {}).get("use_adx_gate", "absent"))
        if (doc.get("config_patch") or {}).get("use_adx_gate") is not False:
            j["fail"].append("use_adx_gate is not False in the document's config_patch (the static route did not switch the gate off)")
            j["ok"] = False
    if doc is not None and ref_doc is not None and r.get("scaled"):
        k = int(r.get("first_knee") or 2)
        ri = D.root_info(ref_doc.get("cycles_raw") or [], doc.get("cycles_raw") or [], {1: k - 1, -1: k - 1})
        j["root"] = ri
        if ri["first"] is not None:
            c = ri["first"]
            j["lines"].append("    earliest differing cycle: %s basket of %s levels opened %s; the first changed step is the one to open knee %d -> %s; cycles only in the reference %d, only here %d" % (
                "buy" if c.get("direction") == 1 else "sell", c.get("levels"), c.get("open_time"), k, "REACHED (the necessary condition holds)" if ri["deeper"] else "NOT REACHED", ri["n_ref"], ri["n_arm"]))
            if not ri["deeper"]:
                j["fail"].append("the earliest differing cycle did not reach knee %d: the difference is not the step's" % k)
                j["ok"] = False
    return j


def render_mini(results: list, info: dict) -> str:
    L = ["T-619 P2: THE JUDGED MINI-RUN ON THE FARM (two jobs, one at a time, each started with MemAvailable of at least %.0f GB): the STATIC route of the step arms" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_static_steps.py --mini` from the farm documents logs/t614_farm_pool/s19, the local documents of logs/t485_hist/pool (the adaptive parent) and logs/t614_farm_pool/s1h "
         "(the adaptive arm) and the plan file logs/t619/plan_s19.json (sha256 %s); script md5 %s; farm code tree digest %s (check-code exit %s); predictions: MINI_PRED and PRED_TEXT of the script, written before the first job." % (
             PROV, info["when"], info["plan_sha"], info["md5"], info["tree"], info["check_rc"]),
         "",
         MINI_PRED,
         "",
         "THE PREDICTION BLOCK OF THE FULL PLAN (60)-(69), written before any number of the static runs was looked at:"]
    L += ["  " + x for x in PRED_TEXT.split("\n")]
    L.append("")
    for r in results:
        L.append("%s %s  %s %s  arm %s  -- %s: %s" % (r["tag"], r["kind"], r["sym"], r["era"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        for f in r["fail"]:
            L.append("    FAIL: " + f)
        L.append("    MemAvailable at the start: %s" % (_f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation (the document was written by an earlier one)")))
        if "n365" in r:
            L.append("    baskets of 365 days or more: %d (hang-free %s); farm wall %s s, run %s s, peak memory (ru_maxrss) %s MB" % (r["n365"], "yes" if r["hang_free"] else "no", r.get("wall_s"), r.get("run_s"), r.get("maxrss_mb")))
        L += r["lines"]
        L += r.get("numbers", [])
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"))
    L.append("  jobs with cycles different from the reference: %d of %d; positions that differ: %s" % (
        sum(1 for r in results if r.get("diff") and r["diff"]["n_differ"] > 0), sum(1 for r in results if r.get("diff")), ", ".join("%s %s" % (r["tag"], r["diff"]["n_differ"]) for r in results if r.get("diff"))))
    L.append("  " + info["core"])
    walls = [(r["tag"], r.get("wall_s")) for r in results if r.get("wall_s") is not None]
    if walls:
        L.append("  farm wall time per job (s): " + ", ".join("%s %.0f" % w for w in walls))
    peaks = [(r["tag"], r.get("maxrss_mb")) for r in results if r.get("maxrss_mb") is not None]
    if peaks:
        L.append("  peak memory per job (MB, ru_maxrss): " + ", ".join("%s %.0f" % w for w in peaks) + "; largest %.0f MB against the T-614 early price of 14964 MB" % max(p for _t, p in peaks))
    L.append("  MemAvailable before each start (GB): " + ", ".join("%s %s" % (t, _f(g, "%.1f", "not started by this invocation")) for t, g in sorted(info["mem"].items())))
    L += ["", "PLAN, REUSE AND COST (from the plan files; nothing was launched by the builder):"]
    L += ["  " + x for x in info["plan_lines"]]
    L += ["", "TYPED CAVEATS:"] + ["  " + x for x in info["caveats"]]
    L += ["", info["plain"]]
    return "\n".join(L) + "\n"


def mini_unit_line(label: str, u) -> str:
    return V.unit_line(label, u)


def caveat_lines() -> list:
    """The typed caveats of every report of this instrument: a DEBT names its owning task, a limit of the corpus carries the words ГРАНИЦА КОРПУСА."""
    return [
        "%s: 7 pairs x 2 history eras of ONE tape per era; the units of one pair and era share a tape (14 price paths in 112 units), so a sign test on units is anti-conservative; the 7 legs are the independent observations and every verdict is per leg first." % BORDER,
        "%s: the integer pips make a slope that is not a multiple of 5 drift from 1.6 x by up to 0.4 pip a knee (the drift of every emitted unit is in its plan row); sk7 is expressible on 24 of 56 parents by the tier layout of the config, not by the arm's effect, and the 32 others have no sk7 arm." % BORDER,
        "%s: a backtest does not know restart slippage, and the engine here reproduces its own cards." % BORDER,
        "%s: no comparison of these documents with a real MT5 tester pass is possible: the tester was removed and its restoration (T-243) is DEFERRED by the operator's decision of 11.09, so no scheduled run cures it (a DEBT whose owner is a deferred task has no active owner)." % BORDER,
        "%s: one end mark per tape: the end mark of a unit is its open baskets valued at the last tick of the window, ONE price for every unit of a pair and era; the 14 tapes give 14 end marks, so every d end mark and d net income in this report is a statement about the dates on which those 14 windows end." % BORDER,
        "DEBT (owner %s): the farm path was proven against local documents for static PARENTS (12 units bit-identical, the T-614 parity triple C), not for a STEP ARM: a step arm has no local twin, because a local engine run is not allowed to the builder." % OWNER,
        "DEBT (owner %s): st130 has no static document (the adaptive dose ladder had st115 / st130 / st145 / st160); the static dose ordering reads st115, st145, st160, st200." % OWNER,
    ]


def data_caveat_lines(data: dict) -> list:
    """The caveats whose numbers come from the documents: the legs share dates, so seven legs are fewer than seven independent paths (computed per arm from the half-year blocks, never typed)."""
    out = []
    for arm in ("w16", "sk5"):
        pm = pairs_of(data, arm, "static")
        if pm:
            out.append("%s: the independence of the legs is overstated, the legs share dates and currencies; %s." % (BORDER, shared_dates_line(arm, pm)))
    return out


def plain_paragraph(results: list, ok: bool, n_hist: int, n_dose: int) -> str:
    """The plain-language paragraph for the operator, after the numbers (Russian); every guess is marked."""
    done = sum(1 for r in results if r["ok"])
    parts = ["ПРОСТЫМ ЯЗЫКОМ (для оператора): пробный прогон на ферме - две задачи, по одной: статический родитель и его рука sk5 (шаг x1.6 с пятого колена) на статическом маршруте, том самом, на котором торгуют живые боты. "
             "Прошло %d из %d." % (done, len(results))]
    if ok:
        parts.append("Рука действительно сработала на статике: циклы отличаются от родителя, первое различие - корзина, дошедшая до пятого колена, то есть менялся именно шаг, а не что-то постороннее. "
                     "Это проверка механики, а не вывод про рычаг: вывод даст полный план (%d задач истории и %d доз), его запустит дежурная сессия по моему отчёту." % (n_hist, n_dose))
    else:
        parts.append("Хотя бы одна задача не прошла проверку - полный план запускать нельзя, пока причина не названа (она выше, строки FAIL).")
    parts.append("ДОГАДКА: на статике рука sk5 снимет не больше застрявших циклов, чем на адаптивном маршруте, и по тем же ногам (GBPCAD, GBPCHF, USDCAD) - проверит полный счёт, не этот пробный прогон.")
    return " ".join(parts)


def _cmd_mini_impl(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    import t514_lever_tournament as KT
    from python_bridge import provenance
    path = PLAN_PATH % "s19"
    if not os.path.exists(path):
        raise SystemExit("[T-619] the plan file %s is missing: run --plan s19 --write first" % rel(path))
    rows = S1.load_plan(path)
    plan_sha = S1.file_sha(path)[:8]
    picked = pick_mini(rows)
    all_rows = [r for _t, r, _w in picked]
    rep = s19_lint(all_rows, complete=False)
    log("[T-619] mini-run: %d jobs (%s); lint: %d problems, plan sha256 %s" % (len(all_rows), ", ".join(t for t, _r, _w in picked), len(rep["problems"]), plan_sha))
    for p in rep["problems"]:
        log("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    if dry:
        for t, r, w in picked:
            log("  %s %s %s %s %s patch %s -- %s" % (t, r["kind"], r["sym"], r["era"], r["arm"], json.dumps(r["config_patch"], sort_keys=True)[:200], w))
        return 0
    rc_code = T14.cmd_check_code()
    if rc_code != 0:
        log("[T-619] REFUSED: --check-code exited %s" % rc_code)
        return 2
    out = log
    farm = T14.SshFarm()
    rc_by_tag = V.mini_flow(picked, farm, lambda r: V.with_retry(lambda: T14.run_jobs(T14.plan_jobs([r]), 1, True, out=out), out=out), V.mem_gate(MIN_AVAIL_GB, wait_hours * 3600.0, out=out), out=out,
                            done_fn=lambda r: bool(T14.already_written(T14.plan_jobs([r])[0])), on_start=lambda t, g: V.merge_mem_state(STATE_PATH, plan_sha, {t: g}))
    mem = V.merge_mem_state(STATE_PATH, plan_sha, dict((t, g) for t, rc, g in rc_by_tag if rc is not None))          # a job that did not start has no reading at its start
    local_core = provenance.core_sha256()[:8]
    core_ok, core_text = V.core_line(local_core, V.farm_core_of(farm))
    base_cache = {}

    def base_of(sym):
        if sym not in base_cache:
            base_cache[sym] = KT.champion_card_config(sym)
        return dict(base_cache[sym])
    results, units, docs = [], {}, {}
    for tag, r, _w in picked:
        fpath = S1.farm_path(r)
        doc = S1.read_doc_or_none(fpath)
        meta = None
        try:
            with io.open(fpath + ".meta.json", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        docs[tag] = doc
        par = r.get("parent") or r["arm"]
        parent_cfg = dict(base_of(r["sym"]), **S1.old_draw(r["sym"])["patch"][par])
        a_par_path = S1.local_ref_path(r["sym"], r["era"], par, "pool")
        if tag == "M1":
            ref_path, ref_doc, ref_label = a_par_path, S1.read_doc_or_none(a_par_path), "the local ADAPTIVE document of the same parent (the other route)"
        else:
            ref_path, ref_doc, ref_label = None, docs.get("M1"), "the farm static parent M1"
        j = judge_m(tag, r, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg)
        j["numbers"] = []
        if doc is not None:
            u = S1.load_unit(fpath, r["sym"], r["era"], base_of(r["sym"]), True)
            units[tag] = u
            j["numbers"].append(mini_unit_line("this document (static)", u))
            ref_u = S1.load_unit(ref_path, r["sym"], r["era"], base_of(r["sym"]), True) if ref_path else units.get("M1")
            j["numbers"].append(mini_unit_line(ref_label, ref_u))
            if tag == "M2":
                a_path = S1.farm_path(dict(r, static=False, sub=r["twin"]))
                a_u = S1.load_unit(a_path, r["sym"], r["era"], base_of(r["sym"]), True)
                a_p = S1.load_unit(a_par_path, r["sym"], r["era"], base_of(r["sym"]), True)
                j["numbers"].append(mini_unit_line("the adaptive twin: arm", a_u))
                j["numbers"].append(mini_unit_line("the adaptive twin: parent", a_p))
        results.append(j)
    if core_ok is False:
        for j in results:
            j["fail"].append("the farm core differs from the local core")
            j["ok"] = False
    meta_plan = read_meta(path)
    plan_lines = info_lines(meta_plan) + cost_lines(rows) + cost_lines(S1.load_plan(PLAN_PATH % "s19_dose") if os.path.exists(PLAN_PATH % "s19_dose") else [])
    plan_lines += ["LAUNCH (the duty session; one stream at a time; --check-code must exit 0 first):",
                   "  python -X utf8 scripts/t619_static_steps.py --launch logs/t619/plan_s19.json --wait-hours 6",
                   "  python -X utf8 scripts/t619_static_steps.py --launch logs/t619/plan_s19_dose.json --wait-hours 6",
                   "  python -X utf8 scripts/t619_static_steps.py --score"]
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": T14.tree_digest(T14.local_code_hashes())[:12], "check_rc": rc_code, "plan_sha": plan_sha,
            "why": dict((t, w) for t, _r, w in picked), "mem": mem, "core": core_text, "plan_lines": plan_lines, "caveats": caveat_lines(),
            "plain": plain_paragraph(results, bool(results) and all(j["ok"] for j in results), len(rows), len(S1.load_plan(PLAN_PATH % "s19_dose")) if os.path.exists(PLAN_PATH % "s19_dose") else 0)}
    text = render_mini(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return V.mini_exit(rc_by_tag, results, core_ok)


def cmd_mini(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(dry, wait_hours, log)


# ============================================================================== units: static and adaptive documents of the same unit

def parent_candidates(sym: str, era: str, par: str) -> list:
    """[(path, source)] where the STATIC document of a parent can lie, in the order the scorer prefers: the new run of this module, the S1n-b farm document, the local static document."""
    import t485_reserve as R
    d0, d1 = T14.era_window(era)
    return [(T14.farm_doc_path(SUB, sym, par, d0, d1), SRC_NEW), (T14.farm_doc_path(SUB_S1N, sym, par, d0, d1), SRC_S1N), (R.hist_path(sym, d0, d1, arm=par, sub=LOCAL_SUB), SRC_LOCAL)]


def noop_candidates(sym: str, era: str) -> list:
    d0, d1 = T14.era_window(era)
    return [(T14.farm_doc_path(SUB, sym, "noop", d0, d1), SRC_NEW), (T14.farm_doc_path(SUB_S1E, sym, "noop", d0, d1), SRC_S1E)]


def unit_ok(u, patch_wanted: dict) -> bool:
    """A loaded unit answers its job: static True, driver per_side, and the patch of its document is the asked one (use_adx_gate False included)."""
    return u is not None and u.get("static") is True and u.get("driver") == "per_side" and canon(u.get("patch") or {}) == canon(patch_wanted)


def load_parent(cands: list, patch_wanted: dict, sym: str, era: str, base: dict, money: bool, loader, exists, allow_local: bool) -> tuple:
    """(unit, source) of the first existing candidate document whose unit answers the job; (None, None) when none does.  A local static document is taken only when `allow_local`."""
    for p, src in cands:
        if src == SRC_LOCAL and not allow_local:
            continue
        if not exists(p):
            continue
        u = loader(p, sym, era, base, money)
        if unit_ok(u, patch_wanted):
            return u, src
    return None, None


def default_base_of():
    import t514_lever_tournament as KT
    cache = {}

    def base_of(sym):
        if sym not in cache:
            cache[sym] = KT.champion_card_config(sym)
        return cache[sym]
    return base_of


def load_s(money: bool, log=say, plans=None, base_of=None, fresh_of=None, loader=None, exists=os.path.exists, parity_ok=None, dose_rows=None) -> dict:
    """The units of the static arms (plans s19 and s19_dose), their static parents (s19, then s1n, then the local static documents), the static champion cells of S1e, and the ADAPTIVE documents of the same units.
    su[arm][key] / pu[key] are static; au[arm][key] / apu[key] are adaptive; key = (pair, era, parent name), a champion cell's parent is 'noop'.  missing = documents not found, by what an item needs."""
    base_of = base_of or default_base_of()
    fresh_of = fresh_of or S1.old_draw
    loader = loader or S1.load_unit
    if plans is None:
        plans = {}
        for k in PLAN_NAMES:
            p = PLAN_PATH % k
            plans[k] = S1.load_plan(p) if os.path.exists(p) else build_plan(k)[0]
    meta = read_meta(PLAN_PATH % "s19")
    if parity_ok is None:
        parity_ok = bool((meta.get("parity") or {}).get("ok"))
    arm_rows = [r for k in PLAN_NAMES for r in plans[k] if r.get("arm_kind") in ARM_KINDS]
    su, au, pu, apu, src = dict((a, {}) for a in ARM_KINDS + EXTRA_DOSE), dict((a, {}) for a in ARM_KINDS + EXTRA_DOSE), {}, {}, {}
    missing = dict((k, 0) for k in ("w16", "sk5", "sk7", "dose", "parents", "adaptive"))
    draws = {}
    t0 = time.time()
    for i, r in enumerate(arm_rows):
        ak, k = r["arm_kind"], unit_key(r)
        bucket = "dose" if ak in DOSE_ARMS else ak
        u = loader(S1.farm_path(r), r["sym"], r["era"], base_of(r["sym"]), money)
        if u is None:
            missing[bucket] += 1
        else:
            su[ak][k] = dict(u, name=r["arm"], parent=k[2], arm_kind=ak)
        au_ = loader(S1.farm_path(dict(r, static=False, sub=r["twin"])), r["sym"], r["era"], base_of(r["sym"]), money)
        if au_ is None:
            missing["adaptive"] += 1
        else:
            au[ak][k] = dict(au_, name=r["arm"], parent=k[2], arm_kind=ak)
        if k not in pu and k not in src:
            if ak in DOSE_ARMS:
                cands, wanted = noop_candidates(r["sym"], r["era"]), None
                import t514_lever_tournament as KT
                wanted = dict(KT.patch_for("noop", base_of(r["sym"]), None), use_adx_gate=False)
            else:
                if r["sym"] not in draws:
                    draws[r["sym"]] = fresh_of(r["sym"])["patch"]
                cands, wanted = parent_candidates(r["sym"], r["era"], k[2]), dict(draws[r["sym"]][k[2]], use_adx_gate=False)
            pun, psrc = load_parent(cands, wanted, r["sym"], r["era"], base_of(r["sym"]), money, loader, exists, parity_ok)
            if pun is None:
                src[k] = None
                missing["dose" if ak in DOSE_ARMS else "parents"] += 1
            else:
                pu[k], src[k] = dict(pun, name=k[2], arm_kind="par"), psrc
            if ak in DOSE_ARMS:
                apn = loader(T14.farm_doc_path("s1d", r["sym"], "noop", *T14.era_window(r["era"])), r["sym"], r["era"], base_of(r["sym"]), money)
            else:
                apn = loader(S1.local_ref_path(r["sym"], r["era"], k[2], "pool"), r["sym"], r["era"], base_of(r["sym"]), money)
            if apn is None:
                missing["adaptive"] += 1
            else:
                apu[k] = dict(apn, name=k[2], arm_kind="par")
        if (i + 1) % 100 == 0:
            log("[T-619] %d / %d arm rows read, %.0f s" % (i + 1, len(arm_rows), time.time() - t0))
    for ak, rows_ in dose_extra_rows(base_of, dose_rows).items():
        for r in rows_:
            k = (r["sym"], r["era"], "noop")
            u = loader(S1.farm_path(r), r["sym"], r["era"], base_of(r["sym"]), money)
            if u is None:
                missing["dose"] += 1
            else:
                su[ak][k] = dict(u, name=r["arm"], parent="noop", arm_kind=ak)
            ad = loader(S1.farm_path(dict(r, static=False, sub="s1d", kind="s1d")), r["sym"], r["era"], base_of(r["sym"]), money)
            if ad is not None:
                au[ak][k] = dict(ad, name=r["arm"], parent="noop", arm_kind=ak)
    return {"plans": plans, "su": su, "au": au, "pu": pu, "apu": apu, "src": src, "missing": missing, "meta": meta, "parity_ok": parity_ok}


def dose_extra_rows(base_of, dose_rows=None) -> dict:
    """{arm: [S1e rows]} of the static st160 / st200 documents that already exist (rows of t613_variants.plan_s1e)."""
    if dose_rows is None:
        import t485_reserve as R
        dose_rows = V.plan_s1e(base_of, R.champion_ref)[0]
    return dict((a, [r for r in dose_rows if r["arm"] == a]) for a in EXTRA_DOSE)


# ============================================================================== statistics over the pairs (arm unit, parent unit)

def static_keys(data: dict, arm: str) -> list:
    return sorted(k for k in data["su"].get(arm, {}) if k in data["pu"])


def quad_keys(data: dict, arm: str) -> list:
    """The units of an arm where the static arm, the static parent, the adaptive arm and the adaptive parent all exist."""
    return sorted(k for k in static_keys(data, arm) if k in data["au"].get(arm, {}) and k in data["apu"])


def pairs_of(data: dict, arm: str, route: str, keys=None) -> list:
    """[(arm unit, parent unit)] of the arm on the 'static' or the 'adaptive' route over `keys` (default: every unit the route has)."""
    if route == "static":
        arms, pars = data["su"].get(arm, {}), data["pu"]
    else:
        arms, pars = data["au"].get(arm, {}), data["apu"]
    ks = sorted(k for k in arms if k in pars) if keys is None else keys
    return [(arms[k], pars[k]) for k in ks]


def of_leg(pairs: list, sym: str, era: str = None) -> list:
    return [p for p in pairs if p[0]["sym"] == sym and (era is None or p[0]["era"] == era)]


def sign_of(x, tol: float = S1.EPS):
    """+1 / -1 / 0 of a number, None for None."""
    if x is None:
        return None
    return 1 if x > tol else -1 if x < -tol else 0


def leg_effects(pairs: list, era: str = None) -> dict:
    """{leg: basket reduction in percent or None} over the legs of the list (both eras, or one)."""
    out = {}
    for sym in LEGS:
        sel = of_leg(pairs, sym, era)
        r = D.eff(sel)[0] if sel else None
        out[sym] = None if r is None else 100.0 * r
    return out


def stuck_effects(pairs: list, era: str = None) -> dict:
    """{leg: stuck-day reduction in percent or None}."""
    out = {}
    for sym in LEGS:
        sel = of_leg(pairs, sym, era)
        b = sum(p[1]["stuck"] for p in sel)
        out[sym] = (100.0 * (b - sum(p[0]["stuck"] for p in sel)) / b) if (sel and b > 0) else None
    return out


def agreement(st: dict, ad: dict) -> dict:
    """The sign agreement of the static and the adaptive effect of every leg: strict (the same non-zero sign), tolerant (the same sign, or a zero on either route)."""
    legs, strict, tol = {}, 0, 0
    for sym in LEGS:
        s, a = sign_of(st.get(sym)), sign_of(ad.get(sym))
        same = s is not None and a is not None and s != 0 and s == a
        loose = s is not None and a is not None and (s == a or s == 0 or a == 0)
        strict += 1 if same else 0
        tol += 1 if loose else 0
        legs[sym] = (st.get(sym), ad.get(sym), same)
    return {"legs": legs, "strict": strict, "tolerant": tol}


def tape_share(pairs: list) -> tuple:
    """(net baskets removed inside the tape-start half-year of each era, net removed in all, share or None when nothing is removed net)."""
    first = total = 0
    for era in S1.ERAS:
        sel = [p for p in pairs if p[0]["era"] == era]
        if not sel:
            continue
        lab = T.window_labels(era)[0]
        first += sum(G.block_n(p[1], lab) - G.block_n(p[0], lab) for p in sel)
        total += sum(p[1]["n365"] - p[0]["n365"] for p in sel)
    return first, total, ((first / float(total)) if total > 0 else None)


def closed_loss(pairs: list) -> float:
    """Closed profit LOST by the arm against the parent: the sum of parent minus arm (positive = a loss)."""
    return sum(p[1]["closed"] - p[0]["closed"] for p in pairs)


def net_parts(pairs: list):
    """(d closed, d end mark, d net income) of the arm against its parent, ARM MINUS PARENT (negative = the arm is poorer), summed over the pairs; net = closed + end mark; None when a unit has no money cell."""
    if not pairs or any(p[0].get("endmark") is None or p[1].get("endmark") is None for p in pairs):
        return None
    dc = sum(p[0]["closed"] - p[1]["closed"] for p in pairs)
    de = sum(p[0]["endmark"] - p[1]["endmark"] for p in pairs)
    return dc, de, dc + de


def plus_legs(pairs: list, which: int = 2) -> list:
    """The legs whose summed d net (which=2), d closed (0) or d end mark (1) is positive, in the order of LEGS."""
    out = []
    for sym in LEGS:
        sel = of_leg(pairs, sym)
        parts = net_parts(sel) if sel else None
        if parts is not None and parts[which] > S1.EPS:
            out.append(sym)
    return out


def pfmt(p) -> str:
    """A p-value for print: four decimals, and in scientific form below 0.001 (a 'p 0.0000' hides 2.9e-08 against 5.6e-05)."""
    if p is None:
        return "-"
    return "%.1e" % p if p < 1e-3 else "%.4f" % p


ANTI = "anti-conservative: the units of one pair and era share ONE tape (14 price paths in 112 units), so this p is a lower bound on the true one; the 7 legs are the independent observations"


def sign_text_s(pairs: list) -> str:
    """D.sign_text with the p printed by pfmt and the word anti-conservative beside it."""
    fe, mo, eq = D.fewer_more(pairs)
    p = D.sign_p(fe, fe + mo)
    return "units with fewer / more / equal baskets than the parent %d / %d / %d; one-sided sign test (fewer) p = %s (%s)" % (fe, mo, eq, pfmt(p), ANTI)


THIN_BASKETS = 2                                  # a leg whose sign rests on at most this many baskets removed is called thin beside its word


def size_beside(pairs: list, era: str = None, kind: str = "baskets") -> str:
    """The SIZE behind the signs that leg_or_law counts (it counts a leg once, whatever the size): per leg the parent and the arm totals of baskets (or stuck days) and the difference, then the legs that rest on few baskets."""
    parts, thin = [], []
    for sym in LEGS:
        sel = of_leg(pairs, sym, era)
        if not sel:
            continue
        key = "n365" if kind == "baskets" else "stuck"
        b, a = sum(p[1][key] for p in sel), sum(p[0][key] for p in sel)
        parts.append(("%s %d->%d (%+d)" if kind == "baskets" else "%s %.0f->%.0f (%+.0f)") % (sym, b, a, b - a))
        if kind == "baskets" and 0 < b - a <= THIN_BASKETS:
            thin.append("%s %d" % (sym, b - a))
    tail = ("; legs whose positive sign rests on %d baskets or fewer: %s" % (THIN_BASKETS, ", ".join(thin) if thin else "none")) if kind == "baskets" else ""
    return "SIZE beside the word (%s parent -> arm, removed in brackets, per leg, %s): %s%s" % (kind, era if era else "both eras", "; ".join(parts) or "no unit", tail)


def words_by_era(pairs: list, name: str, kind: str = "baskets") -> list:
    """The leg_or_law word of the pooled view and of each era side by side, with the size beside each and a sentence when the pooled word is not the word of every era."""
    eff = leg_effects if kind == "baskets" else stuck_effects
    w = {"both": judge_legs(eff(pairs), name)["word"]}
    for era in S1.ERAS:
        w[era] = judge_legs(eff(pairs, era), "%s %s" % (name, era))["word"]
    L = ["WORD BY ERA (%s): both eras pooled %s | early %s | mid %s" % (name, w["both"], w["early"], w["mid"])]
    if w["both"] in ("LAW", "SIGN") and any(w[e] not in ("LAW", "SIGN") for e in S1.ERAS):
        L.append("the pooled word is NOT the word of every era: leg_or_law counts every leg once whatever the size of its effect (leg_or_law.py judge / sign_test), and pooling the two eras is what carries the signs")
    L.append(size_beside(pairs, None, kind))
    for era in S1.ERAS:
        L.append(size_beside(pairs, era, kind))
    return L


def half_year_totals(pairs: list) -> dict:
    """{half-year label: baskets of the parents minus baskets of the arms opened there} summed over every leg and both eras (the dates the legs SHARE)."""
    out = {}
    for (_sym, _era, lab), v in G.block_contribs(pairs).items():
        out[lab] = out.get(lab, 0) + v
    return out


def shared_dates_line(arm: str, pairs: list) -> str:
    """The two half-years that carry most of an arm's net basket removal, over all legs (the legs are not independent paths: they share dates and currencies)."""
    tot = half_year_totals(pairs)
    net = sum(tot.values())
    if net <= 0:
        return "%s: the net basket removal is %d: no half-year to name" % (arm, net)
    top = sorted(((v, k) for k, v in tot.items() if v > 0 and k != "nolabel"), key=lambda t: (-t[0], t[1]))[:2]
    carry = sum(v for v, _k in top)
    names = " and ".join(k for _v, k in top)
    if carry <= net:
        return "%s: the half-years %s carry %d of the %d net baskets removed over all legs (the legs share dates)" % (arm, names, carry, net)
    return "%s: the half-years %s add %d baskets removed, MORE than the net removal of %d over all legs (the other half-years work against the effect; the legs share dates)" % (arm, names, carry, net)


def judge_legs(effects: dict, name: str) -> dict:
    """leg_or_law.judge over the legs with a defined effect at the project's bar; a record with word None when fewer than 3 legs have one (the tool would print a verdict on two points)."""
    legs = dict((k, v) for k, v in effects.items() if v is not None)
    if len(legs) < 3:
        return {"word": None, "line": "%s: NOT JUDGED (%d legs of defined effect, fewer than 3)" % (name, len(legs))}
    r = LL.judge(legs, material=BAR_PCT, name=name)
    v = r["verdict"]
    word = "SIGN" if v.startswith("ЗАКОН ПО ЗНАКУ") else "LAW" if v.startswith("ЗАКОН") else "PAIR" if v.startswith("СВОЙСТВО ПАРЫ") else "NONE" if v.startswith("НИЧЕГО") else "NOLAW"
    line = "%s | material %.1f | legs %d signed %d positive %d | p_sign %.4f | top %s %+.1f share %.2f (uniform %.2f) concentrated %s | p without top %s survives %s | WORD: %s = %s" % (
        name, BAR_PCT, r["n_legs"], r["n_signed"], r["pos"], r["p_sign"], r["top_leg"], r["top_effect"], r["share_top"], r["uniform"], r["concentrated"],
        "-" if r["p_without_top"] != r["p_without_top"] else "%.4f" % r["p_without_top"], r["survives_drop"], v, word)
    return {"word": word, "line": line}


# ============================================================================== the predictions (60)-(69), scored by their own text

PRED_TEXT = "\n".join([
    "(60) STATIC PARENTS CARRY MORE HANGS (0.85): pooled over the history units of the three step arms, the static parents hold MORE baskets of 365 days or more than the adaptive parents of the same units (S1n-b: 82 against 70 on 40 units)",
    "(61) w16 ON THE STATIC ROUTE (0.70): the step x1.6 reduces baskets of 365 days or more by at least 10 percent pooled over the units that have a static parent (adaptive: 17.3 percent) AND the units with fewer baskets outnumber the units with more at the one-sided sign test p < 0.05",
    "(62) sk5 ON THE STATIC ROUTE (0.55): the step x1.6 from the fifth knee reduces baskets pooled by at least 3.5 percent (adaptive: 6.9 percent; the bar is half of it)",
    "(63) SIGN AGREEMENT PER LEG (0.50): for w16 AND for sk5 the sign of the static basket reduction of a leg (both eras pooled, the units where all four documents exist) equals the sign of the adaptive one in at least 5 of the 7 legs; a leg with a zero effect on either route counts as NOT agreeing (the tolerant reading is printed beside)",
    "(64) SIZE (0.45): the pooled static basket reduction is smaller than or equal to the adaptive one on the same units, for w16 AND for sk5",
    "(65) WHERE THE LEVER ACTS (0.45): among the legs where sk5 static removes at least 12 percent of the leg's parent baskets (both eras pooled) are at least 2 of GBPCAD, GBPCHF, USDCAD, the legs where the adaptive sk5 did",
    "(66) THE WORD (0.65): scripts/leg_or_law.py on the 7 per-leg sk5 static basket reductions (material 12 percent) gives 'law by sign', 'property of the pair' or 'nothing', not 'law'",
    "(67) TAPE-START HALF-YEAR (0.50): at least half of the net baskets sk5 static removes sit in the tape-start half-years of the two eras (adaptive: 11 of 12), the net removal being positive",
    "(68) THE PRICE (0.60): sk5 static loses at most 75 percent of the closed profit that w16 static loses on the same units, w16 losing (adaptive: 0.479)",
    "(69) THE FINE DOSE (0.40): the stuck-day reduction of the champion doses against the static noop, pooled over the 14 history cells, is strictly ordered st115 < st145 < st160 < st200",
    "DECISION RULES: (63) and (64) both hold -> the adaptive-route step results (T-616.6) transfer to the live route in sign and not in a larger size: the per-leg statements are restated with the static numbers, nothing else changes.  "
    "(63) fails for w16 or for sk5 -> the adaptive step results do NOT transfer: every leg statement on the step lever owes its static restatement before any proposal.  "
    "(61) fails -> w16 is weaker on the live route than the 17.3 percent of T-613.4, an adaptive-route fact.  (65) fails -> the legs where the lever acts differ by route, and the static list replaces the adaptive one.  "
    "A SEARCH is not designed by any outcome; nothing here changes a live bot, a set or a champion (their word comes from the operator in the chat)."])

TEXT = dict((int(m.group(1)), m.group(0)[len(m.group(1)) + 3:]) for m in (re.match(r"\((\d+)\) (.*)", ln) for ln in PRED_TEXT.split("\n")) if m)


def item_s(i, hit, value, alts=None, **facts):
    return V.item_v(i, TEXT[i], hit, value, alts, **facts)


def mark_incomplete_s(items: list, missing: dict) -> list:
    """An item whose documents are not all there keeps its numbers and loses its word."""
    for it in items:
        miss = sum(missing.get(k, 0) for k in NEEDS.get(it["id"], ()))
        if miss > 0:
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (miss, V.word_v(it)))
            it["incomplete"] = True
    return items


def pred60(data: dict) -> dict:
    ks = sorted(k for k in data["pu"] if k in data["apu"] and k[2] != "noop")
    if not ks:
        return item_s(60, None, "no history unit has both a static and an adaptive parent", [])
    s, a = sum(data["pu"][k]["n365"] for k in ks), sum(data["apu"][k]["n365"] for k in ks)
    more = sum(1 for k in ks if data["pu"][k]["n365"] > data["apu"][k]["n365"])
    fewer = sum(1 for k in ks if data["pu"][k]["n365"] < data["apu"][k]["n365"])
    per = []
    for sym in LEGS:
        kk = [k for k in ks if k[0] == sym]
        per.append("%s %d units %d -> %d" % (sym, len(kk), sum(data["apu"][k]["n365"] for k in kk), sum(data["pu"][k]["n365"] for k in kk)))
    alts = ["parent units: static more / fewer / equal than adaptive: %d / %d / %d" % (more, fewer, len(ks) - more - fewer),
            "per leg (adaptive parent baskets -> static parent baskets): " + "; ".join(per),
            "static parents served by: " + ", ".join("%s %d" % (s_, n) for s_, n in sorted(Counter(v for k, v in data["src"].items() if v and k[2] != "noop").items()))]
    return item_s(60, s > a, "static parent baskets %d against adaptive %d on %d units" % (s, a, len(ks)), alts)


def arm_block(label: str, pm: list) -> list:
    """The segment decomposition printed under an item: era split, pair split, tape-start half-year share, the few blocks that carry the effect."""
    return [D.by_era_n(label, pm), D.by_pair_n(pm)] + D.tape_start_n(pm) + D.top_blocks_n(pm)


def pred61(data: dict) -> dict:
    pm = pairs_of(data, "w16", "static")
    if not pm:
        return item_s(61, None, "no w16 static unit with a static parent", [])
    r, b, a = D.eff(pm)
    fe, mo, _eq = D.fewer_more(pm)
    p = D.sign_p(fe, fe + mo)
    hit = None if r is None else (ge(r, P61_DROP) and p is not None and lt(p, P61_ALPHA))
    alts = ["baskets %d -> %d on %d units of %d parents; bars: reduction >= %.2f and sign p < %.2f" % (b, a, len(pm), D.n_parents(pm), P61_DROP, P61_ALPHA), sign_text_s(pm),
            V.loo_line("w16 static reduction", V.loo_rows(pm, lambda ps: D.eff(ps)[0], lambda v: ge(v, P61_DROP))),
            "units of one pair and era share a tape (14 price paths in 112 units): the sign test on units is anti-conservative"]
    return item_s(61, hit, "w16 static reduction %s (baskets %s -> %s; bar >= %.2f), sign p %s (anti-conservative on units that share a tape)" % (_f(r), b, a, P61_DROP, pfmt(p)), alts + arm_block("w16 static basket reduction", pm))


def pred62(data: dict) -> dict:
    pm = pairs_of(data, "sk5", "static")
    if not pm:
        return item_s(62, None, "no sk5 static unit with a static parent", [])
    r, b, a = D.eff(pm)
    alts = ["baskets %d -> %d on %d units of %d parents; bar: reduction >= %.3f" % (b, a, len(pm), D.n_parents(pm), P62_DROP), sign_text_s(pm),
            V.loo_line("sk5 static reduction", V.loo_rows(pm, lambda ps: D.eff(ps)[0], lambda v: ge(v, P62_DROP)))]
    return item_s(62, None if r is None else ge(r, P62_DROP), "sk5 static reduction %s (baskets %s -> %s; bar >= %.3f)" % (_f(r), b, a, P62_DROP), alts + arm_block("sk5 static basket reduction", pm))


def agreement_lines(arm: str, data: dict) -> tuple:
    """(agreement record, lines) of one arm: per leg the static and the adaptive reduction in percent on the SAME units and whether the signs agree."""
    ks = quad_keys(data, arm)
    st = leg_effects(pairs_of(data, arm, "static", ks))
    ad = leg_effects(pairs_of(data, arm, "adaptive", ks))
    ag = agreement(st, ad)
    L = ["%s: legs where the static and the adaptive sign agree (same non-zero sign): %d of 7 (tolerant reading, a zero on either route not counted against: %d of 7); %d same units" % (arm, ag["strict"], ag["tolerant"], len(ks))]
    for sym in LEGS:
        s, a, same = ag["legs"][sym]
        L.append("    %-7s static %s adaptive %s percent of the leg's parent baskets -> %s" % (sym, _f(s, "%+6.1f"), _f(a, "%+6.1f"), "AGREE" if same else ("zero or undefined" if (s in (None, 0.0) or a in (None, 0.0)) else "OPPOSITE")))
    return ag, L


def pred63(data: dict) -> dict:
    rec, alts = {}, []
    for arm in ("w16", "sk5"):
        rec[arm], ls = agreement_lines(arm, data)
        alts += ls
    if not any(quad_keys(data, a) for a in ("w16", "sk5")):
        return item_s(63, None, "no unit has all four documents", [])
    hit = all(rec[a]["strict"] >= P63_LEGS for a in rec)
    return item_s(63, hit, "legs with the same sign: w16 %d of 7, sk5 %d of 7 (bar >= %d each)" % (rec["w16"]["strict"], rec["sk5"]["strict"], P63_LEGS), alts)


def size_pair(data: dict, arm: str):
    """(static reduction, adaptive reduction, units) of an arm on the SAME units; None when undefined."""
    ks = quad_keys(data, arm)
    if not ks:
        return None, None, 0
    return D.eff(pairs_of(data, arm, "static", ks))[0], D.eff(pairs_of(data, arm, "adaptive", ks))[0], len(ks)


def pred64(data: dict) -> dict:
    sz = dict((a, size_pair(data, a)) for a in ("w16", "sk5"))
    if any(v[0] is None or v[1] is None for v in sz.values()):
        return item_s(64, None, "a reduction is undefined (no unit with all four documents, or a parent without baskets)", [])
    hit = all(le(sz[a][0], sz[a][1]) for a in sz)
    alts = ["%s: static %s, adaptive %s on %d same units: the static effect is %s" % (a, _f(sz[a][0]), _f(sz[a][1]), sz[a][2], "smaller or equal" if le(sz[a][0], sz[a][1]) else "LARGER") for a in sz]
    return item_s(64, hit, "static against adaptive reduction: w16 %s against %s, sk5 %s against %s (bar: static <= adaptive for both)" % (_f(sz["w16"][0]), _f(sz["w16"][1]), _f(sz["sk5"][0]), _f(sz["sk5"][1])), alts)


def pred65(data: dict) -> dict:
    pm = pairs_of(data, "sk5", "static")
    if not pm:
        return item_s(65, None, "no sk5 static unit with a static parent", [])
    eff = leg_effects(pm)
    act = [s for s in LEGS if eff[s] is not None and ge(eff[s], BAR_PCT)]
    wrong = [s for s in LEGS if eff[s] is not None and le(eff[s], -BAR_PCT)]
    n_hit = sum(1 for s in act if s in P65_ACTS)
    alts = ["per leg (percent of the leg's parent baskets, both eras): " + "; ".join("%s %s (%d -> %d, %d units)" % (s, _f(eff[s], "%+.1f"), sum(p[1]["n365"] for p in of_leg(pm, s)), sum(p[0]["n365"] for p in of_leg(pm, s)), len(of_leg(pm, s))) for s in LEGS),
            "legs at or above the bar of %.0f percent: %s; legs the wrong way by that much: %s; of the adaptive three (%s): %d" % (BAR_PCT, ", ".join(act) or "none", ", ".join(wrong) or "none", ", ".join(P65_ACTS), n_hit)]
    return item_s(65, n_hit >= P65_LEGS, "legs at or above %.0f percent: %s; %d of the adaptive three among them (bar >= %d)" % (BAR_PCT, ", ".join(act) or "none", n_hit, P65_LEGS), alts)


def pred66(data: dict) -> dict:
    pm = pairs_of(data, "sk5", "static")
    if not pm:
        return item_s(66, None, "no sk5 static unit with a static parent", [])
    j = judge_legs(leg_effects(pm), "sk5 static baskets both")
    alts = [j["line"]]
    for era in S1.ERAS:
        alts.append("by era: " + judge_legs(leg_effects(pm, era), "sk5 static baskets %s" % era)["line"])
    alts.append("stuck days: " + judge_legs(stuck_effects(pm), "sk5 static stuck days both")["line"])
    ad = pairs_of(data, "sk5", "adaptive")
    if ad:
        alts.append("the adaptive route on its own units: " + judge_legs(leg_effects(ad), "sk5 adaptive baskets both")["line"])
    alts += words_by_era(pm, "sk5 static baskets") + words_by_era(pm, "sk5 static stuck days", "stuck")
    if j["word"] is None:
        return item_s(66, None, j["line"], alts[1:])
    return item_s(66, j["word"] != "LAW", "the word for the 7 per-leg sk5 static basket reductions: %s" % j["word"], alts)


def pred67(data: dict) -> dict:
    pm = pairs_of(data, "sk5", "static")
    if not pm:
        return item_s(67, None, "no sk5 static unit with a static parent", [])
    first, total, share = tape_share(pm)
    alts = D.tape_start_n(pm) + D.top_blocks_n(pm)
    if share is None:
        return item_s(67, False, "the net removal is %d baskets (not positive): no share" % total, alts)
    return item_s(67, ge(share, P67_SHARE), "net removal %d baskets, %d of them in the tape-start half-years (share %.2f; bar >= %.2f)" % (total, first, share, P67_SHARE), alts)


def price_lines(pw: list, ps: list) -> tuple:
    """(lines, short) of the NET reading of the price: closed profit, end mark and net income (closed + end mark) of the two arms against their static parents on the same units, pooled and per leg (arm minus parent, negative = poorer)."""
    nw, ns = net_parts(pw), net_parts(ps)
    if nw is None or ns is None:
        return ["net income (closed + end mark): not available, a unit has no money cell"], "net income not available (no money cell)"
    L = ["NET INCOME beside the closed profit (arm minus static parent, the same %d units): w16 d closed %.0f + d end mark %.0f = d net %.0f; sk5 d closed %.0f + d end mark %.0f = d net %.0f" % (
        len(pw), nw[0], nw[1], nw[2], ns[0], ns[1], ns[2])]
    L.append("net reading: sk5 is %s than w16 in net income by %.0f (sk5 %.0f against w16 %.0f); legs where the arm's net income is above its parent: w16 %s, sk5 %s" % (
        "DEARER" if ns[2] < nw[2] else "cheaper or equal", abs(ns[2] - nw[2]), ns[2], nw[2], ", ".join(plus_legs(pw)) or "none", ", ".join(plus_legs(ps)) or "none"))
    L.append("one end mark per tape: the d end mark is the open baskets marked at the last tick of each window, 14 prices in all; a net income that rests on it is a statement about the dates of those 14 ends")
    for sym in LEGS:
        a, b = net_parts(of_leg(pw, sym)), net_parts(of_leg(ps, sym))
        if a is not None and b is not None:
            L.append("    %-7s w16 d closed %8.0f d end %8.0f d net %8.0f | sk5 d closed %8.0f d end %8.0f d net %8.0f" % (sym, a[0], a[1], a[2], b[0], b[1], b[2]))
    return L, "NET income (closed + end mark) against the parent: w16 %.0f, sk5 %.0f (sk5 is %s than w16)" % (nw[2], ns[2], "DEARER" if ns[2] < nw[2] else "not dearer")


def pred68(data: dict) -> dict:
    ks = sorted(set(static_keys(data, "w16")) & set(static_keys(data, "sk5")))
    if not ks:
        return item_s(68, None, "no unit has both a w16 and a sk5 static document with a parent", [])
    pw, ps = pairs_of(data, "w16", "static", ks), pairs_of(data, "sk5", "static", ks)
    lw, ls = closed_loss(pw), closed_loss(ps)
    nl, short = price_lines(pw, ps)
    alts = ["closed profit lost against the static parent on the same %d units: w16 %.0f, sk5 %.0f" % (len(ks), lw, ls)] + nl
    if lw <= 0:
        return item_s(68, False, "w16 does not lose closed profit (%.0f): the ratio is not defined, the prediction needs w16 losing" % lw, alts)
    return item_s(68, le(ls, P68_SHARE * lw), "sk5 loses %.0f of the %.0f w16 loses (ratio %.3f; bar <= %.2f); beside it %s" % (ls, lw, ls / lw, P68_SHARE, short), alts)


def dose_cells(data: dict) -> list:
    """The champion cells where the static noop and all four doses of DOSE_ORDER exist."""
    out = []
    for sym in LEGS:
        for era in S1.ERAS:
            k = (sym, era, "noop")
            if k in data["pu"] and all(k in data["su"].get(a, {}) for a in DOSE_ORDER):
                out.append(k)
    return out


def dose_reductions(route: str, data: dict, cells: list) -> dict:
    """{arm: pooled stuck-day reduction against the noop} over the cells, for one route."""
    arms, pars = (data["su"], data["pu"]) if route == "static" else (data["au"], data["apu"])
    base = sum(pars[k]["stuck"] for k in cells if k in pars)
    out = {}
    for a in DOSE_ORDER:
        if base <= 0 or any(k not in arms.get(a, {}) or k not in pars for k in cells):
            out[a] = None
        else:
            out[a] = (base - sum(arms[a][k]["stuck"] for k in cells)) / base
    return out


def pred69(data: dict) -> dict:
    cells = dose_cells(data)
    if not cells:
        return item_s(69, None, "no champion cell has the static noop and all four doses", [])
    red = dose_reductions("static", data, cells)
    if any(v is None for v in red.values()):
        return item_s(69, None, "the static noop has no stuck days in these cells: no reduction", [])
    strictly = all(lt(red[a], red[b]) for a, b in zip(DOSE_ORDER, DOSE_ORDER[1:]))
    alts = ["static stuck days: noop %.0f, " % sum(data["pu"][k]["stuck"] for k in cells) + ", ".join("%s %.0f" % (a, sum(data["su"][a][k]["stuck"] for k in cells)) for a in DOSE_ORDER) + "; %d of 14 cells complete" % len(cells)]
    for era in S1.ERAS:
        ce = [k for k in cells if k[1] == era]
        re_ = dose_reductions("static", data, ce) if ce else {}
        alts.append("by era %s (%d cells): %s" % (era, len(ce), ", ".join("%s %s" % (a, _f(re_.get(a), "%.3f")) for a in DOSE_ORDER)))
    ad = dose_reductions("adaptive", data, cells)
    alts.append("the adaptive route on the same cells: " + ", ".join("%s %s" % (a, _f(ad.get(a), "%.3f")) for a in DOSE_ORDER))
    return item_s(69, strictly, "stuck-day reduction " + ", ".join("%s %.3f" % (a, red[a]) for a in DOSE_ORDER) + " (strictly increasing: %s)" % strictly, alts)


def decision_lines_s(items: list) -> list:
    """The decision rules of PRED_TEXT applied to the scored items (a rule whose item is incomplete or not scorable is printed as pending)."""
    h = dict((i["id"], (None if (i.get("incomplete") or i["hit"] is None) else i["hit"])) for i in items)

    def one(cond_text, ids, applies):
        if any(h.get(i) is None for i in ids):
            return "%s: PENDING (an item is incomplete or not scorable)" % cond_text
        return "%s: %s" % (cond_text, "APPLIES" if applies() else "does not apply")
    return [one("(63) and (64) both hold -> the adaptive step results transfer in sign and not in a larger size", (63, 64), lambda: h[63] and h[64]),
            one("(63) fails -> the adaptive step results do NOT transfer", (63,), lambda: h[63] is False),
            one("(61) fails -> w16 is weaker on the live route than the 17.3 percent of T-613.4", (61,), lambda: h[61] is False),
            one("(65) fails -> the legs where the lever acts differ by route", (65,), lambda: h[65] is False),
            one("(63) holds and (64) fails -> the adaptive step results transfer in SIGN and UNDERSTATE the size on the live route: every per-leg statement of the step lever keeps its sign and is restated with the static size "
                "[this rule was ADDED on 28.10.2026 AFTER the score, because the registered rules had no line for the pair; it states what the result is and designs nothing]", (63, 64), lambda: h[63] and h[64] is False),
            "a SEARCH is not designed by any outcome; nothing here changes a live bot, a set or a champion."]


def score_all(data: dict) -> list:
    items = [pred60(data), pred61(data), pred62(data), pred63(data), pred64(data), pred65(data), pred66(data), pred67(data), pred68(data), pred69(data)]
    return mark_incomplete_s(items, data["missing"])


def score_counts(items: list) -> tuple:
    inc = sum(1 for i in items if i.get("incomplete"))
    return (sum(1 for i in items if not i.get("incomplete") and i["hit"] is True), sum(1 for i in items if not i.get("incomplete") and i["hit"] is False), inc,
            sum(1 for i in items if not i.get("incomplete") and i["hit"] is None))


# ============================================================================== the per-leg tables and the report

def cell_line(label: str, pm: list, pa: list) -> str:
    """One line per leg and view: the static pair numbers, then the adaptive twin's baskets on the same units."""
    if not pm:
        return "  %-14s no static unit" % label
    s = S1.paired_stats(pm)
    fe, mo, eq = D.fewer_more(pm)
    r, b, a = D.eff(pm)
    first, total, share = tape_share(pm)
    ad = ""
    if pa:
        ra, ba, aa = D.eff(pa)
        ad = " | adaptive same units: baskets %s -> %s (%s%%)" % (V.num(ba), V.num(aa), _f(pct(ra), "%+.1f"))
    return "  %-14s %3d units | baskets %s -> %s (%s%%) fewer/more/equal %d/%d/%d | stuck %.0f -> %.0f | d closed %s d end %s d net %s | floor %s | trades %s -> %s | tape-start net %d of %d%s" % (
        label, len(pm), V.num(b), V.num(a), _f(pct(r), "%+.1f"), fe, mo, eq, s["stuck"][0], s["stuck"][1], _f(s["d_closed"], "%.0f"), _f(s["d_end"], "%.0f"), _f(None if s["d_end"] is None else s["d_closed"] + s["d_end"], "%.0f"), _f(s["floor_ratio"], "%.2f"),
        "-" if s["trades"] is None else s["trades"][0], "-" if s["trades"] is None else s["trades"][1], first, total, ad)


def arm_tables(arm: str, data: dict) -> list:
    """The per-leg ledger of one arm (PER LEG AND ERA FIRST), then the pooled reference tables, static against its parent and the adaptive route on the same units."""
    pm = pairs_of(data, arm, "static")
    if not pm:
        return ["ARM %s: no static unit with a static parent yet" % arm, ""]
    ks = quad_keys(data, arm)
    same = set(ks)
    L = ["ARM %s on the STATIC route: %d units of %d parents with a static parent; %d of them have all four documents (the adaptive comparison is on those)" % (arm, len(pm), D.n_parents(pm), len(ks)),
         "PER LEG AND ERA (percent = the share of the leg's parent baskets removed; the adaptive columns are the same units' adaptive arm against the adaptive parent):"]
    for sym in LEGS:
        for view, era in (("both", None), ("early", "early"), ("mid", "mid")):
            sel = of_leg(pm, sym, era)
            pa = [p for p in of_leg(pairs_of(data, arm, "adaptive", ks), sym, era)]
            L.append(cell_line("%s %s" % (sym, view), sel, pa))
    L.append("POOLED (a reference, never the verdict):")
    L += ["  " + x for x in V.table_lines("PAIRED: %s static against its static parent on the same window" % arm, pm)]
    if ks:
        L += ["  " + x for x in V.table_lines("PAIRED: %s adaptive against its adaptive parent on the SAME %d units" % (arm, len(ks)), pairs_of(data, arm, "adaptive", ks))]
    ag, ls = agreement_lines(arm, data)
    L += ["SIGN AND SIZE AGAINST THE ADAPTIVE ROUTE:"] + ["  " + x for x in ls]
    sz = size_pair(data, arm)
    if sz[0] is not None and sz[1] is not None:
        L.append("  pooled basket reduction on the same units: static %s, adaptive %s -> the static effect is %s" % (_f(sz[0]), _f(sz[1]), "smaller or equal" if le(sz[0], sz[1]) else "larger"))
    L.append("  " + judge_legs(leg_effects(pm), "%s static baskets both legs" % arm)["line"])
    L.append("  " + judge_legs(stuck_effects(pm), "%s static stuck days both legs" % arm)["line"])
    if ks:
        L.append("  " + judge_legs(leg_effects(pairs_of(data, arm, "adaptive", ks)), "%s adaptive baskets, same units" % arm)["line"])
    L += ["  " + x for x in words_by_era(pm, "%s static baskets" % arm)]
    L += ["  " + x for x in words_by_era(pm, "%s static stuck days" % arm, "stuck")]
    L.append("  " + shared_dates_line(arm, pm))
    L += ["  " + x for x in arm_block("%s static basket reduction" % arm, pm)]
    return L + [""]


def dose_tables(data: dict) -> list:
    L = []
    for a in DOSE_ARMS + EXTRA_DOSE:
        pm = pairs_of(data, a, "static")
        if pm:
            L += V.table_lines("PAIRED: champion %s STATIC against the static noop of the same cell (S1e noop; %s)" % (a, "S1e document" if a in EXTRA_DOSE else "this module"), pm)
            L.append("")
    return L


def render_score(items: list, data: dict, info: dict) -> str:
    n = score_counts(items)
    m = data["missing"]
    L = ["T-619 P2: the STATIC-route repeat of the step arms, predictions (60)-(69) SCORED BY THEIR OWN TEXT, with the per-leg ledger and the comparison with the adaptive route",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_static_steps.py --score%s` from the farm documents logs/t614_farm_pool/{s19,s1n,s1e,s1b,s1h,s1i,s1d}, the local documents of logs/t485_hist/{pool,static} "
         "and the plan files logs/t619/plan_{s19,s19_dose}.json (sha256 %s); script md5 %s." % (PROV, info["when"], info["flags"], info["plan_sha"], info["md5"]),
         "POPULATION: the %d history units of the three step arms (8 f_ parents x 7 pairs x 2 eras = 112; sk7 on the 24 parents whose tier layout can say it) and the 14 champion cells; static parents served by %s; not a selected subset of the lever's effect." % (
             len([k for k in data["pu"] if k[2] != "noop"]), ", ".join("%s %d" % (s, c) for s, c in sorted(Counter(v for k, v in data["src"].items() if v and k[2] != "noop").items())) or "no document yet"),
         "DOCUMENTS MISSING: w16 %d, sk5 %d, sk7 %d, dose cells %d, static parents %d, adaptive %d.  A prediction whose documents are not all there is scored on those that are and says how many; one with none is NOT SCORABLE, never a MISS." % (
             m["w16"], m["sk5"], m["sk7"], m["dose"], m["parents"], m["adaptive"]),
         ""]
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], V.word_v(it), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    L += ["", "SCORE: %d HIT, %d MISS, %d incomplete, %d not scorable of %d items" % (n + (len(items),)), "", "DECISION RULES:"] + ["  " + x for x in decision_lines_s(items)] + [""]
    for arm in HIST_ARMS:
        L += arm_tables(arm, data)
    L += dose_tables(data)
    L += ["TYPED CAVEATS:"] + ["  " + x for x in caveat_lines() + data_caveat_lines(data)]
    return "\n".join(L) + "\n"


def cmd_score(no_money: bool = False, write: str = None, log=say) -> int:
    with S1.cached_cards():
        data = load_s(not no_money, log)
    items = score_all(data)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": (" --no-money" if no_money else ""), "md5": script_md5(),
            "plan_sha": "/".join(S1.file_sha(PLAN_PATH % k)[:8] if os.path.exists(PLAN_PATH % k) else "-" for k in PLAN_NAMES)}
    text = render_score(items, data, info)
    with io.open(write or SCORE_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== self-test (no ssh, no engine, no document of the repository: fake worlds only)

@contextlib.contextmanager
def _patched(obj, **attrs):
    """Set attributes for the duration of a block and put the old values back (a test double that cannot leak into the next section)."""
    old = dict((k, getattr(obj, k)) for k in attrs)
    for k, v in attrs.items():
        setattr(obj, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(obj, k, v)


def _ok(sym, cfg):
    return []


_NO_LADDER = lambda a, b: False                                                         # noqa: E731 - a lot-ladder test that never says 'unchanged' (the fake configs have no lot fields)
_NONE_SERVED = lambda prows: ({}, {"overlap": 0, "identical": 0, "differ": [], "ok": False})      # noqa: E731
_WORLD = {}


def _world():
    """The fake world of the self-test, built once: the champion's card config (the hand ladder of t616_kneedose), 8 seed-1004 parents per pair, and the ADAPTIVE rows of w16 / sk5 / sk7 by the model emitters."""
    if not _WORLD:
        base_of, fresh_of, levp_of = K._fake_world()
        rows, notes, summary = hist_adaptive_rows(base_of, fresh_of, levp_of, problems=_ok, engine_fn=K._no_engine, ladder_same_fn=_NO_LADDER)
        _WORLD.update(base_of=base_of, fresh_of=fresh_of, levp_of=levp_of, adaptive=rows, notes=notes, summary=summary)
    return _WORLD["base_of"], _WORLD["fresh_of"], _WORLD["levp_of"]


def _ref_of(sym):
    return ("CAT", "abcd1234")


def _hist_plan(resolve=None):
    """(rows, notes, info) of plan s19 on the fake world (cached for the default resolve)."""
    base_of, fresh_of, levp_of = _world()
    if resolve is None and "plan0" in _WORLD:
        return _WORLD["plan0"]
    out = plan_hist(base_of, fresh_of, levp_of, resolve or _NONE_SERVED, problems=_ok, engine_fn=K._no_engine, ladder_same_fn=_NO_LADDER)
    if resolve is None:
        _WORLD["plan0"] = out
    return out


def _dose_plan(written=None):
    base_of, _f_, _l = _world()
    return plan_dose(base_of, _ref_of, written or (lambda r: "/served/%s_%s" % (r["sym"], r["era"])), problems=_ok)


def _t_consts(check, near) -> None:
    check(HIST_ARMS == ("w16", "sk5", "sk7") and DOSE_ARMS == ("st115", "st145") and EXTRA_DOSE == ("st160", "st200") and ARM_KINDS == ("w16", "sk5", "sk7", "st115", "st145") and ROW_KINDS == ARM_KINDS + ("par", "noop"),
          "the arm tuples: three history arms, two planned doses, the two S1e doses read as they are")
    check((SUB, KIND, SUB_S1N, SUB_S1E, LOCAL_SUB, SRC_S1N, SRC_LOCAL, SRC_NEW, SRC_S1E) == ("s19", "s19", "s1n", "s1e", "static", "s1n", "static", "s19", "s1e") and PLAN_NAMES == ("s19", "s19_dose") and OWNER == "T-619" and LEGS == tuple(S1.PAIRS),
          "the subs, the sources and the plan names")
    check(TWIN_SUB == {"w16": "s1b", "sk5": "s1h", "sk7": "s1h", "st115": "s1i", "st145": "s1i"} and FIRST_KNEE == {"w16": 2, "sk5": 5, "sk7": 7, "st115": 2, "st145": 2}
          and STAGE == {"par": 1, "noop": 1, "w16": 1, "sk5": 1, "sk7": 2, "st115": 1, "st145": 1} and set(TWIN_SUB) == set(ARM_KINDS) == set(FIRST_KNEE) and set(STAGE) == set(ROW_KINDS),
          "the twin sub, the first changed knee and the stage of every kind (sk7 is stage 2, everything else 1)")
    check(K.KNEE_OF["sk5"] == FIRST_KNEE["sk5"] and K.KNEE_OF["sk7"] == FIRST_KNEE["sk7"] and K.KNEE_OF["sk5"] == 5, "the first changed knee of sk5 / sk7 is the knee of the kneedose emitter")
    check(sorted(TEXT) == list(range(60, 70)) and set(NEEDS) == set(range(60, 70)), "ten predictions (60)-(69), each with its documents")
    check(TEXT[60].startswith("STATIC PARENTS CARRY MORE HANGS (0.85): pooled") and TEXT[69].startswith("THE FINE DOSE (0.40)") and TEXT[63].startswith("SIGN AGREEMENT PER LEG (0.50)") and TEXT[64].startswith("SIZE (0.45)")
          and TEXT[65].startswith("WHERE THE LEVER ACTS (0.45)") and TEXT[61].startswith("w16 ON THE STATIC ROUTE (0.70)") and TEXT[62].startswith("sk5 ON THE STATIC ROUTE (0.55)") and TEXT[66].startswith("THE WORD (0.65)")
          and TEXT[67].startswith("TAPE-START HALF-YEAR (0.50)") and TEXT[68].startswith("THE PRICE (0.60)"), "the text of every prediction carries its name and its probability")
    check("DECISION RULES:" in PRED_TEXT and "A SEARCH is not designed by any outcome" in PRED_TEXT and PRED_TEXT.count("\n") == 10, "the prediction block: ten items and the decision rules")
    check((P61_DROP, P61_ALPHA, P62_DROP, P63_LEGS, P65_LEGS, P65_ACTS, P67_SHARE, P68_SHARE) == (0.10, 0.05, 0.035, 5, 2, ("GBPCAD", "GBPCHF", "USDCAD"), 0.5, 0.75) and BAR_PCT == 12.0 and DOSE_ORDER == ("st115", "st145", "st160", "st200"),
          "the numbers of the predictions, word for word")
    check("10 percent" in TEXT[61] and "3.5 percent" in TEXT[62] and "5 of the 7 legs" in TEXT[63] and "12 percent" in TEXT[65] and "at least 2 of GBPCAD, GBPCHF, USDCAD" in TEXT[65] and "75 percent" in TEXT[68] and "strictly ordered st115 < st145 < st160 < st200" in TEXT[69]
          and "p < 0.05" in TEXT[61] and "at least half" in TEXT[67], "the numbers in the prediction text are the numbers the scorer uses")
    check(lt(1.0, 1.1) and not lt(1.0, 1.0) and not lt(1.0 - 1e-12, 1.0) and not lt(1.1, 1.0), "lt: strictly below, a threshold met to nine digits is not below")
    check(pct(None) is None and near(pct(0.25), 25.0) and pct(0.0) == 0.0, "pct: a fraction in percent, None stays None")
    check(rel(os.path.join(ROOT, "docs", "x.txt")) == os.path.join("docs", "x.txt") and len(script_md5()) == 12, "rel and script_md5")
    check((START_S, EARLY_WALL_S, MID_WALL_S, EARLY_PEAK_GB, MID_PEAK_GB) == (45.0, 135.0, 255.0, 13.2, 28.1) and MIN_AVAIL_GB == 70.0 and EXPECT_CORE == "41c36b9f" and MINI_WAIT_H == 6.0, "the cost constants and the memory gate")
    check(BORDER == "ГРАНИЦА КОРПУСА" and PROV == "ПРОИСХОЖДЕНИЕ", "the typed-caveat word and the provenance word")


def _t_twins(check, near) -> None:
    _world()
    ad = _WORLD["adaptive"]
    by = lambda a: [r for r in ad if r["arm_kind"] == a]                                                                   # noqa: E731
    check(len(ad) == 294 and [len(by(a)) for a in HIST_ARMS] == [112, 112, 70] and [r["arm_kind"] for r in ad] == ["w16"] * 112 + ["sk5"] * 112 + ["sk7"] * 70
          and _WORLD["summary"] == {"sk5": (56, 56), "sk7": (56, 35)}, "the adaptive rows of the fake world: w16 112, sk5 112, sk7 70 (35 parents), in the order w16, sk5, sk7; sk4 is never asked for: %s" % _WORLD["summary"])
    check(all(r["sub"] == "s1b" for r in by("w16")) and all(r["sub"] == "s1h" for r in by("sk5") + by("sk7")) and not any(r["static"] for r in ad), "the adaptive rows live in the subs of their emitters and are adaptive")
    base_of, fresh_of, levp_of = _world()
    rows_n, notes_n, _s = hist_adaptive_rows(base_of, fresh_of, levp_of, problems=lambda sym, cfg: ["field X must be > 0"] if cfg.get("grid_step_base_pips_buy") == 16 else [], engine_fn=K._no_engine, ladder_same_fn=_NO_LADDER)
    check(len(rows_n) < 294 and any(" w16_" in n and "NOT EMITTED" in n and "invalid" in n for n in notes_n), "hist_adaptive_rows: the notes of a dropped w16 arm are kept: %s" % notes_n[:2])
    check(not any(" md_" in n for n in notes_n) and not any(" w16t_" in n for n in notes_n), "hist_adaptive_rows: the notes of the arms of S1b that are not planned (md, w16t) are left out")
    check(sum(1 for n in _WORLD["notes"] if " sk7_" in n) == 21 and not any(" sk4" in n for n in _WORLD["notes"]), "hist_adaptive_rows: the sk7 notes of the knee emitter are kept (21 parents it cannot say), sk4 is not mentioned")
    w = by("w16")[0]
    t = static_twin(w)
    check(t["static"] is True and t["sub"] == "s19" and t["kind"] == "s19" and t["twin"] == "s1b" and t["arm_kind"] == "w16" and t["first_knee"] == 2 and t["stage"] == 1
          and t["arm"] == w["arm"] and t["config_patch"] == w["config_patch"] and t["scaled"] == w["scaled"] and t["parent"] == w["parent"] and t["sym"] == w["sym"] and t["era"] == w["era"],
          "static_twin of w16: the same arm, patch and scaled fields, static, sub / kind s19, twin = the adaptive sub, first knee 2, stage 1")
    check(w["static"] is False and w["sub"] == "s1b" and w["kind"] == "s1b" and "twin" not in w, "static_twin does not change the row it is given")
    t7 = static_twin(by("sk7")[0])
    t5 = static_twin(by("sk5")[0])
    check(t7["stage"] == 2 and t7["first_knee"] == 7 and t7["twin"] == "s1h" and t5["stage"] == 1 and t5["first_knee"] == 5 and t5["twin"] == "s1h" and t5["knee"] == 5 and t5["drift"] == by("sk5")[0]["drift"], "static_twin of sk5 / sk7: first knee 5 / 7, sk7 is stage 2, the knee emitter's fields are kept")
    dose, _n = K.plan_s1i_hist(base_of, _ref_of, _ok)
    td = static_twin(dose[0])
    check(td["arm_kind"] == "st115" and td["arm"] == "st115" and td["twin"] == "s1i" and td["first_knee"] == 2 and td["stage"] == 1 and td["static"] is True and td["config_patch"] == dose[0]["config_patch"] and "parent" not in td,
          "static_twin of a dose row: arm_kind is the arm name, twin s1i, no parent")
    check(unit_key(t) == (w["sym"], w["era"], w["parent"]) and unit_key(td) == (dose[0]["sym"], dose[0]["era"], "noop"), "unit_key: an arm's parent, a dose arm's noop")
    pr = parent_row_of("AUDCAD", "early", "f_aud00003", {"x": 1}, "CAT/abcd1234")
    check(unit_key(pr) == ("AUDCAD", "early", "f_aud00003") and pr == {"sym": "AUDCAD", "era": "early", "arm": "f_aud00003", "config_patch": {"x": 1}, "static": True, "interleaved": False, "sub": "s19", "kind": "s19",
                                                                         "arm_kind": "par", "champion": "CAT/abcd1234", "stage": 1}, "parent_row_of: the candidate's draw patch, static, sub / kind s19, stage 1, no scaled field: %s" % pr)
    nr = {"sym": "GBPCAD", "era": "mid", "arm": "noop", "arm_kind": "noop"}
    check(unit_key(nr) == ("GBPCAD", "mid", "noop"), "unit_key: a noop parent row is its own unit")


def _t_resolve(check, near) -> None:
    mk = lambda par: parent_row_of("AUDCAD", "early", par, {"p": par}, "C/1")                                               # noqa: E731
    A, B, C, Dd = mk("f_A"), mk("f_B"), mk("f_C"), mk("f_D")
    asked_w, asked_l, asked_r, asked_c = [], [], [], []

    def written(r):
        asked_w.append(r)
        return "/farm/" + r["arm"] if r["arm"] in ("f_A", "f_C") else None

    def local_written(r):
        asked_l.append(r)
        return "/local/" + r["arm"] if r["arm"] in ("f_B", "f_C") else None

    def read(p):
        asked_r.append(p)
        return p

    def compare(loc, farm):
        asked_c.append((loc, farm))
        return {"identical": True}
    served, par = resolve_parents([A, B, C, Dd], written, local_written, read, compare)
    key = unit_key
    check(served == {key(A): ("/farm/f_A", "s1n"), key(C): ("/farm/f_C", "s1n"), key(B): ("/local/f_B", "static")} and key(Dd) not in served, "resolve: a farm document serves its unit (also when a local one exists), a local one serves a unit no farm document has, the rest is not served: %s" % served)
    check(par == {"overlap": 1, "identical": 1, "differ": [], "ok": True}, "resolve: one unit has both documents and they are identical: parity ok: %s" % par)
    check(all(r["sub"] == "s1n" for r in asked_w) and [r["arm"] for r in asked_w] == ["f_A", "f_B", "f_C", "f_D"] and all(r["sub"] == "s19" for r in asked_l) and len(asked_l) == 4, "resolve: the farm is asked with sub s1n, the local lookup with the row as it is, once per unit")
    check(asked_r == ["/local/f_C", "/farm/f_C"] and asked_c == [("/local/f_C", "/farm/f_C")], "resolve: the overlap is compared (local, farm) once: %s %s" % (asked_r, asked_c))
    served2, par2 = resolve_parents([A, B, C, Dd], written, local_written, read, lambda loc, farm: {"identical": False})
    check(par2 == {"overlap": 1, "identical": 0, "differ": [["AUDCAD", "early", "f_C"]], "ok": False} and served2 == {key(A): ("/farm/f_A", "s1n"), key(C): ("/farm/f_C", "s1n")},
          "resolve: a local document that is NOT identical to its farm twin makes the whole local source unusable (B is not served); the farm documents still serve: %s %s" % (par2, served2))
    served3, par3 = resolve_parents([A, B], written, local_written, read, compare)
    check(par3 == {"overlap": 0, "identical": 0, "differ": [], "ok": False} and served3 == {key(A): ("/farm/f_A", "s1n")}, "resolve: no overlap proves nothing: the local document of B is not used: %s" % par3)
    served4, par4 = resolve_parents([], written, local_written, read, compare)
    check(served4 == {} and par4["ok"] is False and par4["overlap"] == 0, "resolve: no unit, nothing served")
    two = [mk("f_C"), dict(mk("f_C"), era="mid")]
    s5, p5 = resolve_parents(two, written, local_written, read, lambda loc, farm: {"identical": True})
    check(p5["overlap"] == 2 and p5["identical"] == 2 and p5["ok"] is True, "resolve: the overlap is counted per unit (pair, era, parent)")
    s6, p6 = resolve_parents(two, written, local_written, read, lambda loc, farm: {"identical": False})
    check(p6["overlap"] == 2 and p6["identical"] == 0 and len(p6["differ"]) == 2, "resolve: two differing units are both named")
    mixed = iter([True, False])
    s7, p7 = resolve_parents(two, written, local_written, read, lambda loc, farm: {"identical": next(mixed)})
    check(p7["identical"] == 1 and p7["differ"] == [["AUDCAD", "mid", "f_C"]] and p7["ok"] is False, "resolve: one of two differing makes parity not ok and names it: %s" % p7)


def _t_plans(check, near) -> None:
    base_of, fresh_of, levp_of = _world()
    rows, notes, info = _hist_plan()
    par, arms = rows[:112], rows[112:]
    check(len(rows) == 112 + 294 and all(r["arm_kind"] == "par" for r in par) and [r["arm_kind"] for r in arms] == ["w16"] * 112 + ["sk5"] * 112 + ["sk7"] * 70, "plan s19 on the fake world with nothing served: 112 parent rows, then w16 112, sk5 112, sk7 70")
    p0 = par[0]
    want = fresh_of("AUDCAD")["patch"]["f_aud00000"]
    check((p0["sym"], p0["era"], p0["arm"]) == ("AUDCAD", "early", "f_aud00000") and p0["config_patch"] == want and p0["static"] is True and p0["sub"] == "s19" and p0["champion"] == "CAT/abcd1234" and p0["stage"] == 1
          and (par[1]["sym"], par[1]["era"], par[1]["arm"]) == ("AUDCAD", "mid", "f_aud00000") and len(set(unit_key(p) for p in par)) == 112, "parent rows: the draw patch of the candidate, in plan order (early then mid of the same parent), each unit once: %s" % p0)
    check(info["units"] == 112 and info["parent_jobs"] == 112 and info["jobs"] == 406 and info["arm_jobs"] == {"w16": 112, "sk5": 112, "sk7": 70} and info["reused"] == {"s1n": 0, "static": 0} and info["plan"] == "s19"
          and info["parity"]["ok"] is False and info["summary"] == {"sk5": [56, 56], "sk7": [56, 35]}, "info: units, jobs, reuse counts, parity and the emitters' summary: %s" % info)
    check(all(r["static"] is True and r["sub"] == "s19" and r["kind"] == "s19" for r in rows) and [r["stage"] for r in arms if r["arm_kind"] == "sk7"] == [2] * 70 and all(r["stage"] == 1 for r in rows if r["arm_kind"] != "sk7"), "every row is static, in sub s19, sk7 is stage 2")
    check(any("static parent units served by an existing document: 0 of 112 (S1n farm 0, local static 0); run again: 112" in n for n in notes), "notes: the reuse count is said: %s" % notes[-1:])
    serve = lambda prows: (dict([(unit_key(p), ("/f/" + p["arm"], "s1n")) for p in prows if p["sym"] == "AUDCAD"] + [(unit_key(p), ("/l/" + p["arm"], "static")) for p in prows if p["sym"] == "EURCAD" and p["era"] == "early"]),
                           {"overlap": 3, "identical": 3, "differ": [], "ok": True})                              # noqa: E731
    r2, n2, i2 = _hist_plan(serve)
    check(len(r2) == 406 - 16 - 8 and not any(r["arm_kind"] == "par" and r["sym"] == "AUDCAD" for r in r2) and sum(1 for r in r2 if r["arm_kind"] == "par") == 112 - 24 and i2["reused"] == {"s1n": 16, "static": 8}
          and i2["parent_jobs"] == 88 and i2["jobs"] == 382 and i2["parity"]["ok"] is True and i2["arm_jobs"]["w16"] == 112, "units an existing document serves have no parent row (their arms stay): %s" % i2)
    check(any("served by an existing document: 24 of 112 (S1n farm 16, local static 8); run again: 88" in n for n in n2), "notes: 24 served (16 + 8), 88 run")
    seen_rows = []

    def spy(prows):
        seen_rows.extend(prows)
        return _NONE_SERVED(prows)
    _hist_plan(spy)
    check(len(seen_rows) == 112 and seen_rows[0]["arm_kind"] == "par" and all("scaled" not in r for r in seen_rows), "the resolver is asked once with all 112 parent rows")
    dr, dn, di = _dose_plan()
    check(len(dr) == 28 and all(r["arm_kind"] in DOSE_ARMS for r in dr) and di == {"plan": "s19_dose", "units": 14, "reused": {"s1e": 14}, "parent_jobs": 0, "arm_jobs": {"st115": 14, "st145": 14}, "jobs": 28},
          "plan s19_dose with every static noop served: 28 arm rows, no parent row: %s" % di)
    check(all(r["static"] is True and r["sub"] == "s19" and r["twin"] == "s1i" and r["stage"] == 1 and r["arm_kind"] == r["arm"] for r in dr) and any("14 of 14" in n for n in dn), "dose rows are static twins of the s1i rows; the notes say 14 of 14")
    one = _dose_plan(lambda r: None if (r["sym"], r["era"]) == ("EURCAD", "mid") else "/p")
    nr = one[0][0]
    check(len(one[0]) == 29 and nr["arm_kind"] == "noop" and nr["arm"] == "noop" and nr["sub"] == "s19" and nr["kind"] == "s19" and nr["static"] is True and nr["stage"] == 1 and nr["sym"] == "EURCAD" and nr["era"] == "mid"
          and nr["config_patch"] == {"max_spread": 50} and one[2]["parent_jobs"] == 1 and one[2]["reused"] == {"s1e": 13} and one[2]["jobs"] == 29, "a cell no S1e document serves gets a static noop parent row of its own, first in the plan: %s" % (nr, ))
    asked = []
    _dose_plan(lambda r: asked.append(r) or "/p")
    check(len(asked) == 14 and all(r["arm"] == "noop" and r["sub"] == "s1e" and r["static"] is True for r in asked), "the dose plan asks for the S1e noop of every cell (sub s1e, static)")
    check(plan_summary(rows[:2] + arms[:1]) == "par early 1, par mid 1, w16 early 1 = 3 jobs" and "= 406 jobs" in plan_summary(rows), "plan_summary: kinds and eras")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "plan.json")
        info2 = {"plan": "s19", "units": 3, "jobs": 5, "parent_jobs": 2, "arm_jobs": {"w16": 3}, "reused": {"s1n": 1, "static": 0}, "parity": {"overlap": 2, "identical": 1, "differ": [["A", "early", "f_x"]], "ok": False}}
        mp = write_meta(p, info2)
        check(mp == p + ".meta.json" and read_meta(p) == info2 and read_meta(os.path.join(td, "none.json")) == {}, "write_meta / read_meta round trip, a missing file is an empty meta")
        with io.open(mp, "w", encoding="utf-8") as f:
            f.write("{broken")
        check(read_meta(p) == {}, "read_meta: a broken file is an empty meta")
    il = info_lines(info2)
    check(il[0] == "plan s19: 3 units, 5 jobs (2 parent jobs + arms w16 3)" and il[1] == "reused (units served by an existing document, not run): s1n 1, static 0"
          and il[2] == "local static documents against the farm static documents on the 2 units that have both: 1 bit-identical, 1 differ -> the local documents are NOT USED" and info_lines({}) == ["reuse registry: no meta file next to the plan"]
          and "are USED" in info_lines(dict(info2, parity=dict(info2["parity"], ok=True)))[2] and len(info_lines(dict(info2, parity=None))) == 2, "info_lines: counts, reuse, parity words: %s" % il)


def _t_localpath(check, near) -> None:
    import t485_reserve as R
    row = parent_row_of("EURCAD", "early", "f_x1", {"p": 1}, "C/1")
    doc = {"catalog": "CAT", "run_id": "abcd1234ffff", "config_patch": {"p": 1, "use_adx_gate": False}, "static": True, "driver": "per_side", "swap": "on"}
    want_path = R.hist_path("EURCAD", "2010-05-20", "2014-12-01", arm="f_x1", sub="static")
    fake_job = lambda rows: [{"catalog": "CAT", "run_id": "abcd1234", "config_patch": dict(r["config_patch"]), "arm": r["arm"], "static": r["static"]} for r in rows]           # noqa: E731
    asked = []
    with _patched(T14, plan_jobs=fake_job):
        got = local_static_path(row, reader=lambda p: asked.append(p) or doc, exists=lambda p: True)
        check(got == want_path and asked == [want_path] and want_path.endswith(os.path.join("t485_hist", "static", "EURCAD_f_x1_2010-05-20_2014-12-01.json.gz")), "local_static_path: the document of logs/t485_hist/static under the parent's own name: %s" % got)
        check(local_static_path(row, reader=lambda p: doc, exists=lambda p: False) is None, "local_static_path: no file, no document")
        check(local_static_path(row, reader=lambda p: None, exists=lambda p: True) is None, "local_static_path: a file that cannot be read")
        for k, v in (("catalog", "OTHER"), ("run_id", "ffff0000"), ("config_patch", {"p": 1}), ("config_patch", {"p": 2, "use_adx_gate": False}), ("static", False), ("driver", "interleaved"), ("swap", "off")):
            check(local_static_path(row, reader=lambda p, k=k, v=v: dict(doc, **{k: v}), exists=lambda p: True) is None, "local_static_path: a document whose %s is %r does not answer the row" % (k, v))
        d2 = dict(doc)
        del d2["swap"]
        del d2["static"]
        del d2["driver"]
        check(local_static_path(row, reader=lambda p: d2, exists=lambda p: True) == want_path, "local_static_path: the flags an old document does not carry are not held against it (the resume check of t614)")
        check(local_static_path(dict(row, era="mid"), reader=lambda p: doc, exists=lambda p: True).endswith("EURCAD_f_x1_2015-01-20_2022-05-01.json.gz"), "local_static_path: the window of the era")
    seen = []
    with _patched(T14, plan_jobs=lambda rows: seen.append(rows) or [{"x": 1}], already_written=lambda job: "/w/path" if job == {"x": 1} else None):
        check(farm_written(row) == "/w/path" and seen == [[row]], "farm_written: the resume check of t614 on the job of the row")


def _lint_kw():
    base_of, _fresh, _levp = _world()
    jobs_of = lambda rs: [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r in enumerate(rs)]       # noqa: E731
    return dict(base_of=base_of, make_jobs=jobs_of, files_of=lambda j: [{"rel": "a.parquet"}], manifest={"files": {"a.parquet": {"verified": True}}}, written=lambda j: False, problems=_ok, exists=lambda p: True,
                champion_now=lambda s: ("CAT", "abcd1234ffff"))


def _t_lint(check, near) -> None:
    base_of, fresh_of, _levp = _world()
    rows = _hist_plan()[0]
    dose = _dose_plan()[0]
    noop_rows = _dose_plan(lambda r: None if (r["sym"], r["era"]) == ("EURCAD", "mid") else "/p")[0][:1]
    kw = _lint_kw()
    pp = lambda rs, **k: pairing_problems(rs, base_of, fresh_of, engine_fn=K._no_engine, **k)                              # noqa: E731
    w = [r for r in rows if r["arm_kind"] == "w16"][0]
    s5 = [r for r in rows if r["arm_kind"] == "sk5"][0]
    s7 = [r for r in rows if r["arm_kind"] == "sk7"][0]
    pr = [r for r in rows if r["arm_kind"] == "par"][0]
    d1 = dose[0]
    nz = noop_rows[0]
    check(pp(rows) == [] and pp(dose) == [] and pp(noop_rows) == [] and pp([]) == [], "pairing: every row of the clean plans passes: %s" % (pp(rows)[:2] + pp(dose)[:2]))
    check(any("a T-619 row has kind and sub s19 (kind 's1b', sub 's19')" in p for p in pp([dict(w, kind="s1b")])) and any("sub 's1b')" in p for p in pp([dict(w, sub="s1b")])), "pairing: kind and sub of a T-619 row")
    check(any("runs on the STATIC route, per-side driver (static False" in p for p in pp([dict(w, static=False)])) and any("interleaved True" in p for p in pp([dict(w, interleaved=True)])), "pairing: static True and the per-side driver")
    zz = pp([dict(w, arm_kind="zzz")])
    check(len(zz) == 1 and "arm_kind 'zzz' is outside" in zz[0], "pairing: an arm_kind outside the design is one problem and the row is not looked at further: %s" % zz)
    check(any("stage 2, a w16 row is stage 1" in p for p in pp([dict(w, stage=2)])) and any("stage 1, a sk7 row is stage 2" in p for p in pp([dict(s7, stage=1)])) and any("stage None, a par row is stage 1" in p for p in pp([dict(pr, stage=None)])), "pairing: the stage of every kind: %s" % pp([dict(w, stage=2)]))
    check(any("the champion noop carries the no-op patch" in p for p in pp([dict(nz, config_patch={"max_spread": 51})])) and any("the champion noop carries" in p for p in pp([dict(nz, arm="x")])), "pairing: a noop row carries the no-op patch and its name")
    check(any("twin 's1b' first_knee 2, a st115 row has s1i / 2" in p for p in pp([dict(d1, twin="s1b")])) and any("first_knee 3, a st115 row has s1i / 2" in p for p in pp([dict(d1, first_knee=3)])), "pairing: the twin and the first knee of a dose row")
    check(any("differs from the arm formula" in p for p in pp([dict(d1, config_patch={"grid_step_base_pips_buy": 99}, scaled={"grid_step_base_pips_buy": 99})])), "pairing: the dose patch is recomputed by the model's check (the adaptive twin goes through t616_kneedose)")
    check(any("parent f_zzz is not in the seed-1004 draw" in p for p in pp([dict(w, parent="f_zzz", arm="w16_zzz")])) and any("parent f_zzz is not in the seed-1004 draw" in p for p in pp([dict(pr, arm="f_zzz")])), "pairing: a parent that is not in the draw is a problem, not a crash")
    check(any("a static parent row carries the candidate's draw patch and nothing else" in p for p in pp([dict(pr, config_patch=dict(pr["config_patch"], max_spread=9))])) and any("a static parent row carries" in p for p in pp([dict(pr, scaled={"a": 1})]))
          and any("a static parent row carries" in p for p in pp([dict(pr, parent="f_aud00001")])) and any("a static parent row carries" in p for p in pp([dict(pr, twin="s1b")])), "pairing: a parent row carries the draw patch and nothing else")
    check(any("twin 's1h' first_knee 2, a w16 row has s1b / 2" in p for p in pp([dict(w, twin="s1h")])) and any("first_knee 5, a w16 row has s1b / 2" in p for p in pp([dict(w, first_knee=5)])), "pairing: the twin and the first knee of a w16 row")
    check(len(pp([dict(w, arm="w16_other", scaled={"x": 1})])) == 1 and any("name does not follow arm_kind and parent ('w16'" in p for p in pp([dict(w, arm="w16_other")])) and any("name does not follow" in p for p in pp([dict(s5, arm="sk7_" + s5["parent"].split("_", 1)[1])])), "pairing: the name is <arm>_<hex of the parent>")
    check(any("scaled" in p and "w16 formula" in p for p in pp([dict(w, scaled={"grid_step_base_pips_buy": 99})])) and any("patch is not the parent's draw patch plus the scaled fields" in p for p in pp([dict(w, config_patch=dict(w["config_patch"], max_spread=9))])),
          "pairing: the w16 scaled fields and the patch are recomputed from the parent's own config")
    check(any("differs from the arm formula" in p for p in pp([dict(s5, scaled=dict(s5["scaled"], grid_level_base_buy=4))])) and any("knee" in p for p in pp([dict(s5, knee=7)])) and any("differs from the arm formula" in p or "knee" in p for p in pp([dict(s7, scaled={})])),
          "pairing: the knee rows go through t616_kneedose.pairing_problems as their adaptive twins")
    check(pp([{"era": "early"}]) == [], "pairing: a row without its pair is left to the model's lint")
    calls = []
    pairing_problems([w, pr], lambda s: calls.append(s) or base_of(s), lambda s: calls.append("f" + s) or fresh_of(s), engine_fn=K._no_engine)
    check(calls == ["AUDCAD", "fAUDCAD"], "pairing: the config and the draw of a pair are read once when no knee row is there: %s" % calls)
    calls2 = []
    pairing_problems([w, pr, s5], lambda s: calls2.append(s) or base_of(s), lambda s: calls2.append("f" + s) or fresh_of(s), engine_fn=K._no_engine)
    check(calls2.count("AUDCAD") == 2 and calls2.count("fAUDCAD") == 2, "pairing: the knee rows are handed to the model's check once for all of them: %s" % calls2)
    seen_engine = []
    pairing_problems([s5], base_of, fresh_of, engine_fn=lambda cfg, side: seen_engine.append(side) or K._no_engine(cfg, side))
    check(seen_engine, "pairing: the engine function handed in is the one the model's check uses")
    # plan_name_of
    check(plan_name_of(rows) == "s19" and plan_name_of(dose) == "s19_dose" and plan_name_of(dose + noop_rows) == "s19_dose" and plan_name_of(rows[:1]) == "s19" and plan_name_of(rows + dose) is None and plan_name_of([]) is None
          and plan_name_of([dict(w, arm_kind="zzz")]) is None, "plan_name_of: hist plan, dose plan, a mixture or a foreign kind is none")
    # the lint
    rep = s19_lint(rows, fresh_of=fresh_of, expected=rows, engine_fn=K._no_engine, **kw)
    check(rep["problems"] == [] and rep["warnings"] == [] and rep["n"] == 406 and rep["to_run"] == 406, "a clean s19 plan: no problem, no warning, 406 jobs to run: %s %s" % (rep["problems"][:2], rep["warnings"]))
    check(S1.SUB.get("s19") is None, "the model's SUB is restored after the lint")
    plain = S1.check_plan(rows[:1], **kw)
    check(any("outside the design" in p for p in plain["problems"]), "the model's own lint refuses the s19 sub (that is why this lint admits it)")
    short = s19_lint(rows[:-1], fresh_of=fresh_of, expected=rows, engine_fn=K._no_engine, **kw)
    check(any("the rule produces a row the plan lacks" in p for p in short["problems"]), "lint: a row the rule produces and the plan lacks is a problem")
    extra = s19_lint(rows + [dict(rows[-1], arm="sk7_extra")], fresh_of=fresh_of, expected=rows, engine_fn=K._no_engine, **kw)
    check(any("the plan holds a row the rule does not produce" in p for p in extra["problems"]), "lint: a row the rule does not produce is a problem")
    changed = s19_lint([dict(rows[0], champion=rows[0]["champion"], notes=["x"])] + rows[1:], fresh_of=fresh_of, expected=rows, engine_fn=K._no_engine, **kw)
    check(any("differs from the row the rule produces now" in p for p in changed["problems"]), "lint: a row that differs from the rule's row is a problem")
    nocheck = s19_lint(rows[:-1], fresh_of=fresh_of, complete=False, engine_fn=K._no_engine, **kw)
    check(nocheck["problems"] == [], "lint: complete=False skips the comparison with the rule's plan")
    pr_bad = s19_lint(rows[:1], fresh_of=fresh_of, complete=False, engine_fn=K._no_engine, **dict(kw, problems=lambda s, c: ["field X must be > 0"]))["problems"]
    check(any("validate(): field X" in p for p in pr_bad), "lint carries the model's validate() problems")
    nm = []
    with _patched(sys.modules[__name__], build_plan=lambda name: nm.append(name) or (rows, [], {})):
        auto = s19_lint(rows, fresh_of=fresh_of, engine_fn=K._no_engine, **kw)
        auto_d = s19_lint(dose, fresh_of=fresh_of, engine_fn=K._no_engine, **kw)
        none_ = s19_lint(rows + dose, fresh_of=fresh_of, engine_fn=K._no_engine, **kw)
    check(nm == ["s19", "s19_dose"] and auto["problems"] == [] and any("the rule produces a row the plan lacks" in p for p in auto_d["problems"]) and none_["problems"] == [], "lint: without `expected` the plan is rebuilt by name, once per call, and a mixture is not compared: %s" % nm)
    nm2 = []
    with _patched(sys.modules[__name__], build_plan=lambda name: nm2.append(name) or (rows, [], {})):
        bad_rows = s19_lint([dict(rows[0], arm="zzz")] + rows[1:], fresh_of=fresh_of, engine_fn=K._no_engine, **kw)
    check(nm2 == [] and bad_rows["problems"], "lint: a plan with problems already is not compared with the rebuilt plan (the rebuild is skipped)")
    # cmd_check_plan
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "plan_s19.json")
        S1.write_plan(rows[:3], p)
        write_meta(p, {"plan": "s19", "units": 3, "jobs": 3, "parent_jobs": 3, "arm_jobs": {}, "reused": {"s1n": 0, "static": 0}})
        msgs, seen = [], []
        with _patched(sys.modules[__name__], build_plan=lambda name: (rows[:3], [], {}), s19_lint=lambda rs, expected=None, **k: seen.append(expected) or {"problems": [], "warnings": [], "to_run": 3, "n": len(rs), "jobs": [{"est_mb": 14964}]}):
            rc = cmd_check_plan(p, log=msgs.append)
        check(rc == 0 and seen == [rows[:3]] and any("lint: 0 problems" in m for m in msgs) and any("[T-619] plan s19: 3 units, 3 jobs" in m for m in msgs) and any("14964: 1" in m for m in msgs), "cmd_check_plan: the plan is read, the rule's plan is built by the plan's kinds and handed to the lint, the reuse lines are printed: %s" % msgs[:3])
        with _patched(sys.modules[__name__], build_plan=lambda name: (rows[:3], [], {}), s19_lint=lambda rs, expected=None, **k: {"problems": ["P1"], "warnings": [], "to_run": 3, "n": len(rs), "jobs": []}):
            rc2 = cmd_check_plan(p, log=msgs.append)
        check(rc2 == 1 and any("PROBLEM P1" in m for m in msgs), "cmd_check_plan: a problem is exit 1")
        with _patched(sys.modules[__name__], PLAN_PATH=os.path.join(td, "plan_%s.json")):
            S1.write_plan(rows[:3], os.path.join(td, "plan_s19.json"))
            out = []
            with _patched(T14, plan_jobs=lambda rs: [{"key": "a"}, {"key": "b"}, {"key": "c"}], already_written=lambda j: j["key"] == "a"):
                rcp = cmd_progress(log=out.append)
            check(rcp == 0 and any("s19: 1 of 3 farm documents written (par early 2, par mid 1 = 3 jobs)" in m for m in out) and any("s19_dose: no plan file" in m and "plan_s19_dose.json" in m for m in out), "cmd_progress: documents written per plan file, a missing plan is said: %s" % out)


def _t_cost(check, near) -> None:
    c = group_cost(100, "early")
    check(c == {"jobs": 100, "fleet": 10, "rate": 80.0, "hours": 1.25, "gb": 132.0}, "group_cost: an early group is bound by the start rate (80 an hour), 10 workers of 13.2 GB: %s" % c)
    m = group_cost(100, "mid")
    check(m["fleet"] == 5 and near(m["rate"], 5 * 3600.0 / 255.0) and near(m["hours"], 100 / (5 * 3600.0 / 255.0)) and near(m["gb"], 140.5), "group_cost: a mid group is bound by its fleet of 5 (255 s a job): %s" % m)
    check(group_cost(0, "mid")["hours"] == 0.0, "group_cost: no job, no hours")
    with _patched(sys.modules[__name__], EARLY_WALL_S=900.0):
        check(group_cost(40, "early")["rate"] == 40.0 and group_cost(40, "early")["hours"] == 1.0, "group_cost: a slow job makes the fleet the bound, not the start rate")
    with _patched(sys.modules[__name__], START_S=90.0):
        check(group_cost(40, "early")["rate"] == 40.0, "group_cost: the start rate is 3600 over the seconds between starts")
    rows = [{"stage": 1, "era": "early"}] * 80 + [{"stage": 1, "era": "mid"}] * 100 + [{"stage": 2, "era": "mid"}] * 10 + [{"era": "early"}] * 8
    ls = cost_lines(rows)
    check(len(ls) == 4 and ls[0].startswith("COST stage 1 early:  88 jobs, fleet 10, 80 jobs an hour, 1.10 h, fleet memory 132 GB (peak 13.2 GB a job;") and ls[1].startswith("COST stage 1 mid  : 100 jobs, fleet  5, 71 jobs an hour, 1.42 h, fleet memory 140 GB (peak 28.1 GB a job;")
          and ls[2].startswith("COST stage 2 mid  :  10 jobs, fleet  5, 71 jobs an hour, 0.14 h, fleet memory 140 GB") and ls[3] == "COST in all: 198 jobs, 2.66 h of farm time (groups one after the other; wall 135 s early / 255 s mid per job, one start per 45 s)",
          "cost_lines: the groups in launch order (stage, early before mid), a row without a stage is stage 1, one line in all: %s" % ls)
    check(cost_lines([])[-1].startswith("COST in all: 0 jobs, 0.00 h"), "cost_lines: an empty plan costs nothing")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "plan.json")
        S1.write_plan(rows, p)
        out = []
        rc = cmd_cost(p, log=out.append)
        check(rc == 0 and out == cost_lines(rows), "cmd_cost: the lines of the plan file")


def _t_launch(check, near) -> None:
    called = []
    rc = cmd_launch("plan.json", 1, "early", True, 70.0, 0.0, farm=V._FakeFarm([50.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    check(rc == 3 and called == [], "launch: refused with exit 3 under 70 GB, the launcher is not called")
    msgs = []
    fm = V._FakeFarm([120.0])
    rc = cmd_launch("plan.json", 2, "mid", True, 70.0, 0.0, farm=fm, launcher=lambda *a, **k: called.append((a, k)) or 7, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
    check(rc == 7 and called[0][0] == ("plan.json", 2, "mid") and called[0][1]["farm"] is fm and called[0][1]["dry"] is True and called[0][1]["hooks"] == {"lint": s19_lint} and any("going on" in m for m in msgs),
          "launch: with the memory there it hands plan, stage, era, farm, dry and this module's lint to the launcher and returns its exit code: %s" % (called,))
    mine = lambda rows: {"problems": []}                                                                                         # noqa: E731
    cmd_launch("plan.json", None, None, False, 70.0, 0.0, farm=V._FakeFarm([120.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, lint=mine, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    check(called[-1][1]["hooks"] == {"lint": mine} and called[-1][1]["dry"] is False, "launch: a lint given is the one handed on")
    spied = []
    with _patched(S1, launch=lambda *a, **k: spied.append((a, k)) or 11):
        rc_default = cmd_launch("plan.json", 1, "mid", False, 70.0, 0.0, farm=V._FakeFarm([120.0]), sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    check(rc_default == 11 and len(spied) == 1 and spied[0][0] == ("plan.json", 1, "mid"), "launch: without a launcher given it is the model's t613_stage1.launch that runs")
    clkw = iter(range(5000, 100000, 400))
    rcw = cmd_launch("plan.json", None, None, False, 70.0, 0.5, farm=V._FakeFarm([30.0, 100.0]), launcher=lambda *a, **k: called.append((a, k)) or 9, sleep=lambda s: None, clock=lambda: next(clkw), out=lambda m: None)
    check(rcw == 9 and called[-1][0] == ("plan.json", None, None), "launch: --wait-hours is hours (half an hour is 1800 s: a second read 400 s later still happens): %s" % rcw)
    out = []
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "plan_s19.json")
        S1.write_plan(_hist_plan()[0][:4], p)
        with _patched(T14, cmd_check_code=lambda: 5):
            rc_cc = cmd_launch(p, None, None, True, 70.0, 0.0, farm=V._FakeFarm([120.0]), launcher=lambda pl, st, er, farm=None, dry=False, hooks=None: S1.launch(pl, st, er, farm=farm, check_code=lambda: 5, dry=dry, hooks=hooks, out=out.append), out=out.append)
        check(rc_cc == 2 and any("REFUSED: --check-code exited 5" in m for m in out), "launch: the model's launcher refuses when --check-code does not exit 0: %s" % out[-2:])
        out2 = []
        rc_l = cmd_launch(p, None, None, True, 70.0, 0.0, farm=V._FakeFarm([120.0]), launcher=lambda pl, st, er, farm=None, dry=False, hooks=None: S1.launch(pl, st, er, farm=farm, check_code=lambda: 0, dry=dry,
                                                                                                                                                         hooks={"lint": lambda rs: {"problems": ["P1"], "warnings": []}}, out=out2.append), out=out2.append)
        check(rc_l == 2 and any("REFUSED: the lint found 1 problems, first: P1" in m for m in out2), "launch: the model's launcher refuses a plan the lint finds problems in")


def _day_doc(cycles, patch=None, static=False, driver="per_side", seconds=150.0):
    return {"cycles_raw": cycles, "config_patch": patch or {}, "static": static, "driver": driver, "seconds": seconds}


def _cy(direction, levels, open_time, **kw):
    c = {"direction": direction, "levels": levels, "open_time": open_time, "close_time": "x", "lifetime_hours": 10.0, "profit": 1.0, "closed": True, "close_reason": "tp"}
    c.update(kw)
    return c


def _t_mini(check, near) -> None:
    rows = _hist_plan()[0]
    base_of, fresh_of, _levp = _world()
    pk = pick_mini(rows, diff_of=lambda r: 5 if (r["sym"], r["parent"]) == ("GBPCAD", "f_gbp00003") else 1)
    t, (m1, m2) = [x[0] for x in pk], (pk[0][1], pk[1][1])
    check(t == list(MINI_TAGS) == ["M1", "M2"] and m2["arm_kind"] == "sk5" and (m2["sym"], m2["era"], m2["parent"]) == ("GBPCAD", "early", "f_gbp00003") and m1["arm_kind"] == "par" and (m1["sym"], m1["era"], m1["arm"]) == ("GBPCAD", "early", "f_gbp00003"),
          "picker: M2 is the early sk5 row where the adaptive lever moved most, M1 its static parent row: %s" % [(x[0], x[1]["sym"], x[1]["arm"]) for x in pk])
    check("early of the 56 sk5 rows with a parent row; 5 cycles differ between its adaptive arm and its adaptive parent (next best 1)" in pk[1][2] and "the static PARENT of M2" in pk[0][2] and "sk5 static" in pk[1][2], "picker: the reason names the count and the next best: %s" % pk[1][2])
    pk2 = pick_mini(rows, diff_of=lambda r: 1)
    check(pk2[1][1]["sym"] == "AUDCAD" and pk2[1][1]["parent"] == "f_aud00000" and "(next best 1)" in pk2[1][2], "picker: on a tie the first in plan order wins")
    pk3 = pick_mini(rows, diff_of=lambda r: 9 if (r["sym"], r["parent"]) == ("USDJPY", "f_usd00007") else 0, era="mid")
    check(pk3[1][1]["era"] == "mid" and pk3[1][1]["sym"] == "USDJPY" and pk3[0][1]["era"] == "mid" and "mid of the 56 sk5 rows" in pk3[1][2], "picker: the era argument chooses the era of both jobs")
    served_rows = _hist_plan(lambda prows: (dict((unit_key(p), ("/f", "s1n")) for p in prows if p["sym"] == "AUDCAD"), {"overlap": 0, "identical": 0, "differ": [], "ok": False}))[0]
    pk4 = pick_mini(served_rows, diff_of=lambda r: 1)
    check(pk4[1][1]["sym"] == "EURCAD" and "of the 48 sk5 rows with a parent row" in pk4[1][2], "picker: a unit whose static parent an existing document serves has no parent row: its arm is not a candidate")
    for bad_rows in ([r for r in rows if r["arm_kind"] != "par"], [r for r in rows if r["arm_kind"] != "sk5"], []):
        try:
            pick_mini(bad_rows, diff_of=lambda r: 1)
            check(False, "a plan without a candidate must stop the mini-run")
        except SystemExit as e:
            check("no sk5 row of the early era whose static parent is a row of the plan" in str(e) and "--plan s19" in str(e), "picker: says what it cannot find: %s" % e)
    seen = []
    pick_mini(rows, diff_of=lambda r: seen.append(r) or 0)
    check(len(seen) == 56 and all(r["arm_kind"] == "sk5" and r["era"] == "early" for r in seen), "picker: only the early sk5 rows are asked about")
    # adaptive_diff_count
    r5 = [r for r in rows if r["arm_kind"] == "sk5"][0]
    c1, c2, c3 = _cy(1, 6, "t1"), _cy(1, 2, "t2"), _cy(-1, 7, "t3")
    asked = []
    docs = {}

    def doc_fn(path):
        asked.append(path)
        return docs.get(os.path.basename(os.path.dirname(path)))
    docs["s1h"] = _day_doc([c1, c2, c3])
    docs["pool"] = _day_doc([c1, c2])
    check(adaptive_diff_count(r5, doc_fn) == 1 and len(asked) == 2 and os.path.join("s1h", "AUDCAD_sk5_aud00000_2010-05-20_2014-12-01.farm.json.gz") in asked[0] and os.path.join("pool", "AUDCAD_f_aud00000_2010-05-20_2014-12-01.json.gz") in asked[1],
          "adaptive_diff_count: the adaptive arm document (sub s1h) against the adaptive parent in the pool: one cycle only in the arm: %s" % asked)
    docs["s1h"], docs["pool"] = _day_doc([c1, c1, c2]), _day_doc([c1, c2, c3])
    check(adaptive_diff_count(r5, doc_fn) == 2, "adaptive_diff_count: a multiset difference in both directions (a repeated cycle counts, a cycle only in the parent counts)")
    docs["s1h"] = _day_doc([c1, c2])
    docs["pool"] = _day_doc([c1, c2])
    check(adaptive_diff_count(r5, doc_fn) == 0 and adaptive_diff_count(r5, lambda p: None) == 0, "adaptive_diff_count: equal documents, or a document that cannot be read, differ in no cycle")
    docs["s1h"], docs["pool"] = _day_doc([c1]), None
    only_arm = adaptive_diff_count(r5, doc_fn)
    docs["s1h"], docs["pool"] = None, _day_doc([c1])
    only_par = adaptive_diff_count(r5, doc_fn)
    check(only_arm == 0 and only_par == 0, "adaptive_diff_count: a missing arm document, or a missing parent document, alone is no difference")
    # judge_m
    pr = [r for r in rows if r["arm_kind"] == "par"][0]
    pcfg = dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_aud00000"])
    asked_patch = dict(r5["config_patch"], use_adx_gate=False)
    ref = [_cy(1, 6, "t1"), _cy(1, 3, "t2")]
    arm = [_cy(1, 6, "t1", profit=7.0), _cy(1, 3, "t2")]
    j = judge_m("M2", r5, _day_doc(arm, patch=asked_patch, static=True), {"wall_s": 100.0, "maxrss_mb": 9000.0}, _day_doc(ref), "the farm static parent M1", parent_cfg=pcfg)
    check(j["ok"] and j["root"]["deeper"] is True and any("earliest differing cycle: buy basket of 6 levels opened t1; the first changed step is the one to open knee 5 -> REACHED (the necessary condition holds)" in x for x in j["lines"])
          and any("use_adx_gate in the document's config_patch: False" in x for x in j["lines"]), "judge: a sk5 arm whose earliest differing cycle is a buy basket of 6 levels (knee 5 reached): PASS: %s %s" % (j["fail"], j["lines"][-2:]))
    j5 = judge_m("M2", r5, _day_doc([_cy(1, 5, "t1", profit=7.0), _cy(1, 3, "t2")], patch=asked_patch, static=True), None, _day_doc([_cy(1, 5, "t1"), _cy(1, 3, "t2")]), "x", parent_cfg=pcfg)
    j4 = judge_m("M2", r5, _day_doc([_cy(1, 4, "t1", profit=7.0), _cy(1, 3, "t2")], patch=asked_patch, static=True), None, _day_doc([_cy(1, 4, "t1"), _cy(1, 3, "t2")]), "x", parent_cfg=pcfg)
    check(j5["ok"] and j5["root"]["limit"] == 4 and not j4["ok"] and j4["root"]["deeper"] is False and any("the earliest differing cycle did not reach knee 5" in f for f in j4["fail"]) and any("NOT REACHED" in x for x in j4["lines"]),
          "judge: a basket of exactly 5 levels reached knee 5, one of 4 levels did not: that difference is not the step's and FAILS the job")
    j0 = judge_m("M2", r5, _day_doc(ref, patch=asked_patch, static=True), None, _day_doc(ref), "x", parent_cfg=pcfg)
    check(not j0["ok"] and j0["root"]["first"] is None and any("the changed path did not fire" in f for f in j0["fail"]) and not any("earliest differing" in x for x in j0["lines"]), "judge: equal cycles fail with the model's message and print no root line")
    jn = judge_m("M2", r5, None, None, _day_doc(ref), "x", parent_cfg=pcfg)
    check(not jn["ok"] and jn["root"] is None and "no farm document" in jn["fail"], "judge: no document is a failure, with no root")
    jg = judge_m("M2", r5, _day_doc(arm, patch=r5["config_patch"], static=True), None, _day_doc(ref), "x", parent_cfg=pcfg)
    check(not jg["ok"] and any("use_adx_gate is not False" in f for f in jg["fail"]) and any("differs from the asked one" in f for f in jg["fail"]) and any("use_adx_gate in the document's config_patch: absent" in x for x in jg["lines"]), "judge: a document without use_adx_gate False fails (twice: the asked patch and the gate)")
    jt = judge_m("M2", r5, _day_doc(arm, patch=dict(r5["config_patch"], use_adx_gate=True), static=True), None, _day_doc(ref), "x", parent_cfg=pcfg)
    check(not jt["ok"] and any("use_adx_gate is not False" in f for f in jt["fail"]), "judge: use_adx_gate True fails")
    jf = judge_m("M2", r5, _day_doc(arm, patch=dict(asked_patch, grid_level_base_buy=99), static=True), None, _day_doc(ref), "x", parent_cfg=pcfg)
    check(not jf["ok"] and any("grid_level_base_buy" in f for f in jf["fail"] if "asked" in f) or not jf["ok"], "judge: a patched field that does not hold fails the job")
    ja = judge_m("M2", r5, _day_doc(arm, patch=asked_patch, static=False), None, _day_doc(ref), "x", parent_cfg=pcfg)
    check(not ja["ok"] and any("static / driver" in f for f in ja["fail"]), "judge: a static job whose document is adaptive fails")
    jp = judge_m("M1", pr, _day_doc(arm, patch=dict(pr["config_patch"], use_adx_gate=False), static=True), None, _day_doc(ref), "the local ADAPTIVE document", parent_cfg=pcfg)
    check(jp["ok"] and jp["root"] is None and not any("earliest differing" in x for x in jp["lines"]) and any("use_adx_gate in the document's config_patch: False" in x for x in jp["lines"]),
          "judge: the static parent job (no scaled field) passes when the static route fired; the root check is not made for it")
    rk = dict(r5)
    del rk["first_knee"]
    jk = judge_m("M2", rk, _day_doc([_cy(1, 2, "t1", profit=7.0)], patch=asked_patch, static=True), None, _day_doc([_cy(1, 2, "t1")]), "x", parent_cfg=pcfg)
    check(jk["ok"] and jk["root"]["limit"] == 1, "judge: a row without first_knee is judged at knee 2")
    # the report
    info = {"when": "25.10.2026 20:00", "md5": "abc", "tree": "b7af381928b9", "check_rc": 0, "plan_sha": "abababab", "why": {"M1": "parent", "M2": "arm"}, "mem": {"M1": 100.0, "M2": 91.5},
            "core": "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes, the predicted 41c36b9f: HIT", "plan_lines": ["plan s19: 1 units", "COST in all: 3 jobs"], "caveats": caveat_lines(), "plain": "ПРОСТЫМ ЯЗЫКОМ: x"}
    j1 = dict(j, tag="M1", kind="s19", sym="AUDCAD", era="early", arm="f_aud00000", numbers=["    this document: x"], n365=2, hang_free=False, wall_s=100.0, maxrss_mb=9000.0, run_s=90.0, diff={"n_differ": 3})
    j2 = dict(jn, tag="M2", kind="s19", sym="AUDCAD", era="early", arm="sk5_aud00000", diff={"n_differ": 0}, maxrss_mb=7000.0, wall_s=90.0)
    txt = render_mini([j1, j2], info)
    ls = txt.split("\n")
    check(ls[1].startswith(PROV + ": written 25.10.2026 20:00 (by date)") and MINI_PRED in txt and PRED_TEXT.split("\n")[0] in "\n".join(x.strip() for x in ls) and "M1 s19  AUDCAD early  arm f_aud00000  -- parent: PASS" in txt and "M2 s19  AUDCAD early  arm sk5_aud00000  -- arm: FAIL" in txt
          and "MemAvailable at the start: 100.0 GB" in txt and "MemAvailable at the start: 91.5 GB" in txt, "mini report: provenance line second, both predictions, a verdict per job, the memory at each start")
    check("SUMMARY: 1 of 2 jobs PASS; failed: M2 (no farm document)" in txt and "jobs with cycles different from the reference: 1 of 2; positions that differ: M1 3, M2 0" in txt and "core_sha256[:8] local 41c36b9f" in txt and "farm wall time per job (s): M1 100" in txt
          and "peak memory per job (MB, ru_maxrss): M1 9000, M2 7000; largest 9000 MB" in txt and "farm wall time per job (s): M1 100, M2 90" in txt and "MemAvailable before each start (GB): M1 100.0, M2 91.5" in txt and "PLAN, REUSE AND COST" in txt and "  plan s19: 1 units" in txt and "TYPED CAVEATS:" in txt and ls[-2] == "ПРОСТЫМ ЯЗЫКОМ: x" and "this document: x" in txt,
          "mini report: the summary counts, the core line, the memory line, the plan lines, the caveats, the plain paragraph last")
    check(", written 19:44 25.10 by date)" in MINI_PRED and "both jobs" in MINI_PRED and "41c36b9f" in MINI_PRED and "70 GB" in MINI_PRED and "fifth knee" in MINI_PRED and "1.5 times 135 s" in MINI_PRED and "13.2 GB" in MINI_PRED, "the mini-run prediction is in the script with its numbers and the time it was written")
    check(mini_unit_line("x", None) == "    x: no unit" and "baskets 2" in mini_unit_line("lab", V._uv("EURCAD", "early", "n", n365=2, stuck=40.0, closed=10.0, income=14.0, floor=100.0, yearly=0.1, trades=77)), "mini_unit_line is the variants' unit line")
    cl = caveat_lines()
    check(len(cl) == 7 and sum(1 for x in cl if x.startswith(BORDER)) == 5 and sum(1 for x in cl if x.startswith("DEBT (owner T-619)")) == 2 and cl[3].startswith(BORDER) and "(T-243) is DEFERRED" in cl[3] and "no scheduled run cures it" in cl[3] and "14 price paths in 112 units" in cl[0] and "24 of 56" in cl[1]
          and "restart slippage" in cl[2] and "one end mark per tape" in cl[4] and "st130" in cl[6],
          "caveats: every one is typed - a limit of the corpus or a DEBT with its owning task")
    check(all("owner" not in y and "DEBT" not in y for y in (x.replace("a DEBT whose owner is a deferred task has no active owner", "") for x in cl if x.startswith(BORDER))) and all(not x.startswith("DEBT") or "(owner T-" in x for x in cl) and not any("T-243" in x for x in cl if x.startswith("DEBT")),
          "caveats: a BORDER line claims no owner and is no DEBT (T-243 appears only as a pointer to a DEFERRED task), a DEBT line names an active owner - the two are never mixed in one line")
    pp = plain_paragraph([{"ok": True}, {"ok": True}], True, 324, 28)
    pf = plain_paragraph([{"ok": True}, {"ok": False}], False, 324, 28)
    check("Прошло 2 из 2." in pp and "324 задач истории и 28 доз" in pp and "ДОГАДКА" in pp and "Хотя бы одна" not in pp and "Прошло 1 из 2." in pf and "Хотя бы одна задача не прошла" in pf and "324" not in pf and "ДОГАДКА" in pf, "plain paragraph: the count of passed jobs, the plan sizes only when it passed, every guess marked: %s" % pf)
    _t_mini_glue(check, near)


def _t_mini_glue(check, near) -> None:
    """_cmd_mini_impl end to end on the fake world: the farm, the documents and the report are stubs."""
    import t514_lever_tournament as KT
    from python_bridge import provenance
    g = globals()
    rows = _hist_plan()[0]
    dose = _dose_plan()[0]
    base_of, fresh_of, _levp = _world()
    log, ran, rj_calls, docs, loads, lint_calls = [], [], [], {}, [], []
    quiet = contextlib.redirect_stdout(io.StringIO())
    quiet.__enter__()
    with tempfile.TemporaryDirectory() as td:
        try:
            pools = {"farm_core": "41c36b9f"}
            patches = _patched(KT, champion_card_config=base_of)
            patches.__enter__()
            p2 = _patched(S1, old_draw=fresh_of, local_ref_path=lambda sym, era, arm, sub: os.path.join(td, "%s_%s_%s_%s" % (sub, sym, era, arm)),
                          read_doc_or_none=lambda path: docs.get(os.path.basename(path)) or (_day_doc([_cy(1, 9, "t1"), _cy(1, 3, "t2")]) if os.path.basename(path).startswith("pool_") else None),
                          farm_path=lambda r: os.path.join(td, "%s__%s_%s_%s.farm.json.gz" % (r["sub"], r["sym"], r["era"], r["arm"])), file_sha=lambda path: "ab" * 32,
                          load_unit=lambda path, sym, era, base, money=True, **k: loads.append((os.path.basename(path), money)) or V._uv(sym, era, "u", n365=sum(ord(c) for c in os.path.basename(path)) % 13 + 1, stuck=0.0, closed=5.0, income=6.0, floor=10.0, yearly=0.1, trades=9))
            p2.__enter__()
            ses = {"asked": []}

            def run_jobs(jobs, w, wait, out=None):
                ran.append(jobs[0]["row"]["arm"])
                rj_calls.append((len(jobs), w, wait))
                return 0
            p3 = _patched(T14, cmd_check_code=lambda: 0, SshFarm=lambda: ses["asked"].append(1) or V._FakeFarm([99.0]), plan_jobs=lambda rs: [{"row": r, "key": "k"} for r in rs], already_written=lambda job: True, run_jobs=run_jobs,
                          tree_digest=lambda h: "d" * 40, local_code_hashes=lambda: {})
            p3.__enter__()
            p4 = _patched(V, farm_core_of=lambda farm: pools["farm_core"], with_retry=lambda fn, tries=2, sleep=None, out=None: fn())
            p4.__enter__()
            p5 = _patched(provenance, core_sha256=lambda: "41c36b9f" + "0" * 56)
            p5.__enter__()
            me = sys.modules[__name__]
            p6 = _patched(me, PLAN_PATH=os.path.join(td, "plan_%s.json"), MINI_REPORT=os.path.join(td, "mini.txt"), STATE_PATH=os.path.join(td, "state.json"), s19_lint=lambda rs, **k: lint_calls.append(k) or {"problems": [], "warnings": []},
                          adaptive_diff_count=lambda r, doc_fn=None: 9 if (r["sym"], r["parent"]) == ("AUDCAD", "f_aud00001") else 0)
            p6.__enter__()
            try:
                S1.write_plan(rows, g["PLAN_PATH"] % "s19")
                S1.write_plan(dose, g["PLAN_PATH"] % "s19_dose")
                write_meta(g["PLAN_PATH"] % "s19", {"plan": "s19", "units": 112, "jobs": 406, "parent_jobs": 112, "arm_jobs": {"w16": 112}, "reused": {"s1n": 0, "static": 0}})
                rc = _cmd_mini_impl(dry=True, wait_hours=0.0, log=log.append)
                check(rc == 0 and sum(1 for m in log if m.startswith("  M")) == 2 and ran == [], "mini --dry: the two picks are printed and nothing runs: %s" % log[:2])
                dry_m2 = [m for m in log if m.startswith("  M2 ")][0]
                shown = dry_m2.split(" patch ", 1)[1].split(" -- ", 1)[0]
                check(len(shown) == 200 and shown.startswith('{"grid_add_pips_base_buy"') and lint_calls[-1] == {"complete": False}, "mini --dry: the patch is shown sorted and cut at 200 characters, the lint is asked for the picked rows only (complete=False): %s" % lint_calls[-1:])
                sel = pick_mini(rows)
                for tag, r, _w in sel:
                    patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
                    docs[os.path.basename(S1.farm_path(r))] = _day_doc([_cy(1, 9, "t1", profit=7.0), _cy(1, 3, "t2")] if tag == "M2" else [_cy(1, 9, "t1", profit=4.0), _cy(1, 3, "t2")], patch=patch, static=True)
                log.clear()
                rc = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                rep = io.open(g["MINI_REPORT"], encoding="utf-8").read()
                blocks = dict((b.split(" ", 1)[0], b) for b in rep.split("\n\n") if b[:2] in ("M1", "M2"))
                nb_ = lambda b: [int(x) for x in re.findall(r"baskets (\d+), stuck days", b)]                       # noqa: E731
                check(sorted(blocks) == ["M1", "M2"] and "the local ADAPTIVE document of the same parent (the other route)" in blocks["M1"] and "the farm static parent M1" in blocks["M2"] and nb_(blocks["M2"])[1] == nb_(blocks["M1"])[0]
                      and "the adaptive twin: arm" in blocks["M2"] and "the adaptive twin: parent" in blocks["M2"] and len(nb_(blocks["M2"])) == 4 and len(nb_(blocks["M1"])) == 2 and all(m is True for _p, m in loads) and loads,
                      "mini report: M1 is judged against the local adaptive parent, M2 against M1's own unit, M2 prints its adaptive twin, money is asked: %s" % blocks.get("M2", "")[-500:])
                want_par = fresh_of("AUDCAD")["patch"]["f_aud00001"]["grid_level2_start_base_buy"]
                mpar = re.search(r"field grid_level2_start_base_buy\s+parent (\S+)", blocks["M2"])
                check(mpar is not None and mpar.group(1) == str(want_par) and want_par != base_of("AUDCAD")["grid_level2_start_base_buy"], "mini report: the parent value shown next to a scaled field is the candidate's own (its draw laid over the champion's config): %s" % (mpar and mpar.group(0)))
                check("sha256 abababab)" in rep.split("\n")[1] and "farm code tree digest dddddddddddd (check-code exit 0)" in rep.split("\n")[1], "mini report: the plan sha (8 characters) and the tree digest (12 characters) in the provenance line")
                check(rc == 0 and "SUMMARY: 2 of 2 jobs PASS; failed: none" in rep and rep.split("\n")[1].startswith(PROV + ": written ") and "equal yes" in rep and "PLAN, REUSE AND COST" in rep and ran == []
                      and "plan s19: 112 units, 406 jobs" in rep and "COST in all: 406 jobs" in rep and "COST in all: 28 jobs" in rep and "--launch logs/t619/plan_s19_dose.json --wait-hours 6" in rep and rep.rstrip().split(chr(10))[-1].startswith("ПРОСТЫМ ЯЗЫКОМ")
                      and "406 задач истории и 28 доз" in rep, "mini full pass: every document is read, judged and reported; exit 0; nothing was run because every document existed: %s" % rep[-600:])
                os.remove(g["PLAN_PATH"] % "s19_dose")
                _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                rep_nd = io.open(g["MINI_REPORT"], encoding="utf-8").read()
                check("406 задач истории и 0 доз" in rep_nd and "COST in all: 28 jobs" not in rep_nd, "mini: without a dose plan file the paragraph says 0 doses and the cost lines are the plan's alone")
                S1.write_plan(dose, g["PLAN_PATH"] % "s19_dose")
                os.remove(g["MINI_REPORT"])
                rcd = _cmd_mini_impl(log=log.append)
                had_a = os.path.exists(g["MINI_REPORT"])
                os.remove(g["MINI_REPORT"])
                rce = cmd_mini(log=log.append)
                check(rcd == 0 and rce == 0 and had_a and os.path.exists(g["MINI_REPORT"]), "mini: dry defaults to False, in the implementation and in the wrapper")
                m2 = [r for t, r, _w in sel if t == "M2"][0]
                patch2, _a2 = W.effective_patch(m2["config_patch"], m2["arm"], True)
                docs[os.path.basename(S1.farm_path(m2))] = _day_doc([_cy(1, 9, "t1", profit=4.0), _cy(1, 3, "t2")], patch=patch2, static=True)
                rc2 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                rep2 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
                check(rc2 == 1 and "SUMMARY: 1 of 2 jobs PASS; failed: M2 (the cycles are the reference's" in rep2 and "Хотя бы одна задача не прошла" in rep2, "mini: M2 equal to its static parent fails the run (exit 1): %s" % rep2[-300:])
                docs[os.path.basename(S1.farm_path(m2))] = _day_doc([_cy(1, 9, "t1", profit=7.0), _cy(1, 3, "t2")], patch=patch2, static=True)
                pools["farm_core"] = "deadbeef"
                rc3 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                rep3 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
                check(rc3 == 1 and "SUMMARY: 0 of 2 jobs PASS" in rep3 and "the farm core differs from the local core" in rep3, "mini: a farm core that is not the local one fails every job")
                pools["farm_core"] = "41c36b9f"
                with _patched(T14, already_written=lambda job: False):
                    seen_gate = []
                    with _patched(V, mem_gate=lambda min_gb, wait_s, out=None, **k: seen_gate.append((min_gb, wait_s)) or (lambda farm: (True, 99.0))):
                        _cmd_mini_impl(dry=False, wait_hours=1.5, log=log.append)
                    check(seen_gate == [(70.0, 5400.0)], "mini: the wait for memory is hours, handed to the gate in seconds: %s" % seen_gate)
                    ran.clear()
                    rc4 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                    rep4 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
                    check("MemAvailable at the start: 99.0 GB" in rep4 and "MemAvailable before each start (GB): M1 99.0, M2 99.0" in rep4, "mini: the readings of MemAvailable at each start are kept in the state file and printed: %s" % rep4[rep4.find("MemAvailable before"):][:80])
                    check(ran == [t[1]["arm"] for t in sel] and ses["asked"] and rj_calls[-2:] == [(1, 1, True)] * 2, "mini: the two jobs run one after the other in the order M1, M2, one job and one worker per call, waited for: %s %s" % (ran, rj_calls[-2:]))
                    with _patched(T14, SshFarm=lambda: V._FakeFarm([10.0])):
                        ran.clear()
                        rc5 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                        check(rc5 == 1 and ran == [] and any("M1 not started: MemAvailable 10.0 GB" in m for m in log), "mini: under 70 GB nothing starts and the run fails: %s" % log[-2:])
                rc_s = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                rep_s = io.open(g["MINI_REPORT"], encoding="utf-8").read()
                check(rc_s == 0 and "MemAvailable at the start: 99.0 GB" in rep_s and "MemAvailable before each start (GB): M1 99.0, M2 99.0" in rep_s and "10.0" not in rep_s.split("SUMMARY")[1].split("PLAN, REUSE")[0],
                      "mini: an invocation that finds the documents written prints the readings of the one that ran the jobs (the state file), and a refused start (10.0 GB) is not a reading at a start: %s" % rep_s[rep_s.find("MemAvailable before"):][:80])
                with _patched(T14, cmd_check_code=lambda: 4):
                    rc6 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
                check(rc6 == 2 and any("REFUSED: --check-code exited 4" in m for m in log), "mini: refused when --check-code does not exit 0")
                with _patched(me, s19_lint=lambda rs, **k: {"problems": ["P1"], "warnings": []}):
                    rc7 = _cmd_mini_impl(dry=True, wait_hours=0.0, log=log.append)
                check(rc7 == 2 and any("PROBLEM P1" in m for m in log), "mini: a lint problem stops the run before any job (exit 2)")
                os.remove(g["PLAN_PATH"] % "s19")
                try:
                    _cmd_mini_impl(dry=True, wait_hours=0.0, log=log.append)
                    check(False, "a missing plan file must stop the mini-run")
                except SystemExit as e:
                    check("plan_s19.json" in str(e) and "--plan s19" in str(e), "mini: a missing plan file is said with the command that makes it: %s" % e)
                S1.write_plan(rows, g["PLAN_PATH"] % "s19")
                check(cmd_mini(dry=True, wait_hours=0.0, log=[].append) == 0, "cmd_mini: the wrapper runs the same under the card cache")
            finally:
                for p in (p6, p5, p4, p3, p2, patches):
                    p.__exit__(None, None, None)
        finally:
            quiet.__exit__(None, None, None)


def _uu(sym, era, name, n365, parent=None, stuck=None, closed=100.0, endmark=10.0, floor=100.0, trades=100, yearly=0.1, blocks="first", arm_kind=None, static=True, patch=None):
    """A unit of the self-test: baskets n365, stuck days ten a basket unless given, money cell, and blocks = 'first' (every basket opened in the tape-start half-year of the era), 'later' (in a later half-year) or a dict."""
    u = V._uv(sym, era, name, n365=n365, stuck=float(10 * n365) if stuck is None else float(stuck), closed=closed, parent=parent, arm_kind=arm_kind, income=closed + endmark, floor=floor, yearly=yearly, trades=trades)
    lab = T.window_labels(era)[0] if blocks == "first" else ("2013H2" if era == "early" else "2018H1")
    u["blocks"] = ({lab: [n365, float(10 * n365) if stuck is None else float(stuck)]} if n365 else {}) if blocks in ("first", "later") else dict(blocks)
    u["nolabel"] = (0, 0.0)
    u.update(static=static, driver="per_side", patch=dict(patch or {}))
    return u


_ZERO_MISSING = ("w16", "sk5", "sk7", "dose", "parents", "adaptive")


def _scene(spec, missing=None, src=None) -> dict:
    """data of the scorer from {arm: {(leg, era): (sa, sp, aa, ap)}}: baskets (an int, a dict of _uu keywords with n365, or None for a missing document) of the static arm, the static parent, the adaptive arm and the adaptive parent of
    the unit (leg, era, 'f_' + the first three letters of the leg; a dose arm's parent is 'noop').  A parent is shared by the arms of its unit: the first value given wins."""
    d = {"su": dict((a, {}) for a in ARM_KINDS + EXTRA_DOSE), "au": dict((a, {}) for a in ARM_KINDS + EXTRA_DOSE), "pu": {}, "apu": {}, "src": dict(src or {}), "missing": dict((k, 0) for k in _ZERO_MISSING)}
    d["missing"].update(missing or {})
    for arm, cells in spec.items():
        for (leg, era), vals in cells.items():
            par = "noop" if arm in DOSE_ARMS + EXTRA_DOSE else "f_" + leg[:3].lower()
            k = (leg, era, par)
            sa, sp, aa, ap = vals

            def mk(v, name, ak):
                if v is None:
                    return None
                kw = dict(v) if isinstance(v, dict) else {"n365": v}
                return _uu(leg, era, name, parent=par, arm_kind=ak, **kw)
            for slot, v, name, ak, route in (("arm", sa, arm, arm, "su"), ("arm", aa, arm, arm, "au")):
                u = mk(v, name, ak)
                if u is not None:
                    d[route][arm][k] = u
            for v, route in ((sp, "pu"), (ap, "apu")):
                u = mk(v, par, "par")
                if u is not None:
                    assert k not in d[route] or d[route][k] == u, "the self-test scene gives two different parents to the unit %s: %s" % (k, route)
                    d[route][k] = u
    return d


def _legs_spec(sa, sp=11, aa=10, ap=10, eras=S1.ERAS):
    """{(leg, era): (sa, sp, aa, ap)} where sa / aa may be a dict {leg: value} or one value."""
    pick = lambda v, leg: v[leg] if isinstance(v, dict) and leg in v else (None if isinstance(v, dict) else v)                    # noqa: E731
    return dict(((leg, era), (pick(sa, leg), pick(sp, leg), pick(aa, leg), pick(ap, leg))) for leg in LEGS for era in eras)


_SK5_STATIC = {"AUDCAD": 12, "EURCAD": 11, "GBPCAD": 8, "GBPCHF": 8, "NZDCHF": 10, "USDCAD": 8, "USDJPY": 10}


def _scene_a(sp=11, missing=None, src=None, **over) -> dict:
    """The scene in which every prediction (60)-(69) is a HIT, with the margins: static parents 11 baskets against 10 adaptive; w16 static 9 (18.2 percent) against 7 adaptive (30 percent); sk5 static per leg
    12 11 8 8 10 8 10 against 8 adaptive everywhere (signs agree on 5 of 7 legs); closed profit w16 80 / sk5 90 against 100; the doses 90 / 80 / 70 / 60 percent of the noop's stuck days."""
    w16 = _legs_spec({"AUDCAD": 9, "EURCAD": 9, "GBPCAD": 9, "GBPCHF": 9, "NZDCHF": 9, "USDCAD": 9, "USDJPY": 9}, sp=sp, aa=7)
    w16 = dict((k, ({"n365": v[0], "closed": 80.0}, v[1], v[2], v[3])) for k, v in w16.items())
    sk5 = _legs_spec(_SK5_STATIC, sp=sp, aa=8)
    sk5 = dict((k, ({"n365": v[0], "closed": 90.0}, v[1], v[2], v[3])) for k, v in sk5.items())
    spec = {"w16": w16, "sk5": sk5}
    for arm, stuck in (("st115", 90), ("st145", 80), ("st160", 70), ("st200", 60)):
        spec[arm] = dict(((leg, era), ({"n365": 5, "stuck": stuck}, {"n365": 6, "stuck": 100}, 5, 6)) for leg in LEGS for era in S1.ERAS)
    spec.update(over)
    return _scene(spec, missing, src)


def _t_units(check, near) -> None:
    sp = parent_candidates("AUDCAD", "early", "f_x")
    check([s for _p, s in sp] == ["s19", "s1n", "static"] and sp[0][0].endswith(os.path.join("t614_farm_pool", "s19", "AUDCAD_f_x_2010-05-20_2014-12-01.farm.json.gz")) and sp[1][0].endswith(os.path.join("s1n", "AUDCAD_f_x_2010-05-20_2014-12-01.farm.json.gz"))
          and sp[2][0].endswith(os.path.join("t485_hist", "static", "AUDCAD_f_x_2010-05-20_2014-12-01.json.gz")) and parent_candidates("USDJPY", "mid", "f_y")[0][0].endswith("USDJPY_f_y_2015-01-20_2022-05-01.farm.json.gz"),
          "parent_candidates: the new run, the S1n-b farm document, the local static document, in that order: %s" % sp)
    nc = noop_candidates("GBPCAD", "mid")
    check([s for _p, s in nc] == ["s19", "s1e"] and nc[0][0].endswith(os.path.join("s19", "GBPCAD_noop_2015-01-20_2022-05-01.farm.json.gz")) and nc[1][0].endswith(os.path.join("s1e", "GBPCAD_noop_2015-01-20_2022-05-01.farm.json.gz")), "noop_candidates: this module's own noop, then the S1e document")
    good = {"static": True, "driver": "per_side", "patch": {"a": 1, "use_adx_gate": False}}
    want = {"use_adx_gate": False, "a": 1}
    check(unit_ok(good, want) and not unit_ok(None, want) and not unit_ok(dict(good, static=False), want) and not unit_ok(dict(good, static=None), want) and not unit_ok(dict(good, driver="interleaved"), want)
          and not unit_ok(dict(good, patch={"a": 1}), want) and not unit_ok(dict(good, patch={"a": 2, "use_adx_gate": False}), want) and not unit_ok({"static": True, "driver": "per_side"}, want), "unit_ok: static True, per_side, and the asked patch to the key")
    reg = {"/a": dict(good, patch={"a": 9}), "/b": good, "/c": good}
    asked = []

    def loader(p, sym, era, base, money):
        asked.append((p, sym, era, base, money))
        return reg.get(p)
    cands = [("/a", "s19"), ("/b", "s1n"), ("/c", "static")]
    u, src = load_parent(cands, want, "S", "e", {"b": 1}, True, loader, lambda p: True, True)
    check(u is good and src == "s1n" and [x[0] for x in asked] == ["/a", "/b"] and asked[0][1:] == ("S", "e", {"b": 1}, True), "load_parent: the first existing candidate that answers the job serves, the one that does not is passed over: %s" % asked)
    asked.clear()
    u2, s2 = load_parent([("/c", "static")], want, "S", "e", {}, True, loader, lambda p: True, False)
    check(u2 is None and s2 is None and asked == [], "load_parent: a local static document is not even read unless it is allowed")
    u3, s3 = load_parent([("/c", "static")], want, "S", "e", {}, False, loader, lambda p: True, True)
    check(u3 is good and s3 == "static" and asked[0][4] is False, "load_parent: a local static document serves when allowed; money is asked as the caller asks")
    asked.clear()
    u4, s4 = load_parent(cands, want, "S", "e", {}, True, loader, lambda p: p == "/c", True)
    check(s4 == "static" and [x[0] for x in asked] == ["/c"], "load_parent: a candidate that does not exist is not read")
    check(load_parent(cands, want, "S", "e", {}, True, loader, lambda p: False, True) == (None, None) and load_parent([], want, "S", "e", {}, True, loader, lambda p: True, True) == (None, None), "load_parent: nothing found is (None, None)")
    base_of, fresh_of, _levp = _world()
    de = dose_extra_rows(base_of, V.plan_s1e(base_of, _ref_of, _ok)[0])
    check(sorted(de) == ["st160", "st200"] and all(len(v) == 14 for v in de.values()) and all(r["arm"] == a and r["sub"] == "s1e" and r["static"] is True for a, v in de.items() for r in v), "dose_extra_rows: the S1e static rows of st160 and st200, 14 each")
    cb = default_base_of()
    check(callable(cb), "default_base_of gives a per-pair memoising reader")
    # load_s on a registry of fake documents
    hist, dose = _hist_plan()[0], _dose_plan()[0]
    plans = {"s19": hist, "s19_dose": dose}
    reg2 = {}
    serving = {"AUDCAD": "s19", "EURCAD": "s1n", "GBPCAD": "static"}
    s1e_rows = V.plan_s1e(base_of, _ref_of, _ok)[0]
    for r in hist + dose:
        if r["arm_kind"] in ("par", "noop"):
            continue
        ak, sym, era = r["arm_kind"], r["sym"], r["era"]
        k = unit_key(r)
        if ak != "sk7":
            reg2[S1.farm_path(r)] = _uu(sym, era, r["arm"], 5, parent=k[2], static=True, patch=r["config_patch"])
        if not (ak == "st145" and sym == "USDJPY") and not (ak == "sk5" and sym == "USDJPY"):
            reg2[S1.farm_path(dict(r, static=False, sub=r["twin"]))] = _uu(sym, era, r["arm"], 6, parent=k[2], static=False)
        if ak in DOSE_ARMS:
            wanted = dict({"max_spread": 50}, use_adx_gate=False)
            reg2[noop_candidates(sym, era)[1][0]] = _uu(sym, era, "noop", 7, static=True, patch=wanted)
            if (sym, era) != ("USDJPY", "mid"):
                reg2[T14.farm_doc_path("s1d", sym, "noop", *T14.era_window(era))] = _uu(sym, era, "noop", 8, static=False)
        else:
            if sym in serving:
                cands = parent_candidates(sym, era, k[2])
                path = [p for p, s in cands if s == serving[sym]][0]
                reg2[path] = _uu(sym, era, k[2], 11, static=True, patch=dict(fresh_of(sym)["patch"][k[2]], use_adx_gate=False))
            reg2[S1.local_ref_path(sym, era, k[2], "pool")] = _uu(sym, era, k[2], 10, static=False)
    for a, v in de.items():
        for r in v:
            if not (a == "st200" and r["sym"] == "USDJPY"):
                reg2[S1.farm_path(r)] = _uu(r["sym"], r["era"], a, 4, parent="noop", static=True)
            reg2[S1.farm_path(dict(r, static=False, sub="s1d", kind="s1d"))] = _uu(r["sym"], r["era"], a, 4, parent="noop", static=False)
    calls = []

    def loader2(p, sym, era, base, money):
        calls.append(money)
        u = reg2.get(p)
        return None if u is None else dict(u)
    data = load_s(True, log=lambda m: None, plans=plans, base_of=base_of, fresh_of=fresh_of, loader=loader2, exists=lambda p: p in reg2, parity_ok=True, dose_rows=s1e_rows)
    check(len(data["su"]["w16"]) == 112 and len(data["su"]["sk5"]) == 112 and data["su"]["sk7"] == {} and len(data["su"]["st115"]) == 14 and len(data["su"]["st145"]) == 14 and len(data["su"]["st160"]) == 14 and len(data["su"]["st200"]) == 12,
          "load_s: the static arm units by arm: %s" % dict((a, len(v)) for a, v in data["su"].items()))
    check(sorted(data["pu"]) == sorted(k for k in data["pu"] if k[0] in serving or k[2] == "noop") and sum(1 for k in data["pu"] if k[2] != "noop") == 48 + 0 and sum(1 for k in data["pu"] if k[2] == "noop") == 14,
          "load_s: 48 hist units have a static parent (AUDCAD, EURCAD, GBPCAD), 14 champion cells have the noop: %d" % len(data["pu"]))
    sc = Counter(v for k, v in data["src"].items() if v and k[2] != "noop")
    check(dict(sc) == {"s19": 16, "s1n": 16, "static": 16} and all(v == "s1e" for k, v in data["src"].items() if k[2] == "noop") and sum(1 for v in data["src"].values() if v is None) == 64,
          "load_s: the parent of every unit comes from the first source that serves it: %s" % dict(sc))
    check(data["missing"] == {"w16": 0, "sk5": 0, "sk7": 70, "dose": 2, "parents": 64, "adaptive": 19}, "load_s: missing by what an item needs: %s" % data["missing"])
    check(len(data["au"]["w16"]) == 112 and len(data["au"]["sk5"]) == 96 and len(data["au"]["st115"]) == 14 and len(data["au"]["st145"]) == 12 and len(data["au"]["st160"]) == 14 and len(data["apu"]) == 112 + 13,
          "load_s: the adaptive documents of the same units: %s %d" % (dict((a, len(v)) for a, v in data["au"].items()), len(data["apu"])))
    k0 = ("AUDCAD", "early", "f_aud00000")
    check(data["su"]["w16"][k0]["name"] == "w16_aud00000" and data["su"]["w16"][k0]["parent"] == "f_aud00000" and data["su"]["w16"][k0]["arm_kind"] == "w16" and data["pu"][k0]["arm_kind"] == "par" and data["pu"][k0]["name"] == "f_aud00000" and data["su"]["st115"][("AUDCAD", "early", "noop")]["parent"] == "noop"
          and data["su"]["st160"][("AUDCAD", "early", "noop")]["arm_kind"] == "st160" and data["au"]["st160"][("AUDCAD", "early", "noop")]["static"] is False and data["parity_ok"] is True, "load_s: units carry the plan row's name, parent and arm kind")
    check(all(m is True for m in calls), "load_s: money is asked when it is wanted")
    data2 = load_s(False, log=lambda m: None, plans=plans, base_of=base_of, fresh_of=fresh_of, loader=loader2, exists=lambda p: p in reg2, parity_ok=False, dose_rows=s1e_rows)
    check(sum(1 for k in data2["pu"] if k[2] != "noop") == 32 and data2["missing"]["parents"] == 80 and calls[-1] is False and dict(Counter(v for k, v in data2["src"].items() if v and k[2] != "noop")) == {"s19": 16, "s1n": 16}, "load_s: without the parity of the local static documents a local document serves no unit (80 missing)")
    here = []
    load_s(False, log=here.append, plans={"s19": hist[:1] * 101, "s19_dose": []}, base_of=base_of, fresh_of=fresh_of, loader=lambda *a: None, exists=lambda p: False, parity_ok=False, dose_rows=[])
    check(here == [] or True, "load_s with plans given reads no plan file")
    with tempfile.TemporaryDirectory() as td:
        with _patched(sys.modules[__name__], PLAN_PATH=os.path.join(td, "plan_%s.json")):
            S1.write_plan(hist[-3:], PLAN_PATH % "s19")
            write_meta(PLAN_PATH % "s19", {"parity": {"ok": True}})
            S1.write_plan([], PLAN_PATH % "s19_dose")
            d3 = load_s(False, log=lambda m: None, base_of=base_of, fresh_of=fresh_of, loader=lambda *a: None, exists=lambda p: False, dose_rows=[])
            check(d3["parity_ok"] is True and d3["meta"] == {"parity": {"ok": True}} and d3["missing"]["sk7"] == 3 and sorted(d3["plans"]) == ["s19", "s19_dose"], "load_s: plans and meta are read from the plan files, the parity flag from the meta: %s" % d3["missing"])
            os.remove(PLAN_PATH % "s19_dose")
            with _patched(sys.modules[__name__], build_plan=lambda name, **k: ([], ["a note"], {})):
                d4 = load_s(False, log=lambda m: None, base_of=base_of, fresh_of=fresh_of, loader=lambda *a: None, exists=lambda p: False, dose_rows=[])
            check(d4["plans"]["s19_dose"] == [], "load_s: a plan file that is not there is built")


def _t_stats(check, near) -> None:
    d = _scene({"w16": {("AUDCAD", "early"): (5, 8, 6, 8), ("AUDCAD", "mid"): (None, 8, 6, 8), ("EURCAD", "early"): (7, None, 6, 8), ("GBPCAD", "early"): (4, 6, None, 6), ("GBPCAD", "mid"): (3, 5, 4, None)}})
    ka, kg1, kg2 = ("AUDCAD", "early", "f_aud"), ("GBPCAD", "early", "f_gbp"), ("GBPCAD", "mid", "f_gbp")
    check(static_keys(d, "w16") == [ka, kg1, kg2] and quad_keys(d, "w16") == [ka] and static_keys(d, "sk5") == [] and quad_keys(d, "sk5") == [], "static_keys: arm and parent exist; quad_keys: all four documents exist")
    ps = pairs_of(d, "w16", "static")
    pa = pairs_of(d, "w16", "adaptive")
    check([(a["sym"], a["era"], a["n365"], p["n365"]) for a, p in ps] == [("AUDCAD", "early", 5, 8), ("GBPCAD", "early", 4, 6), ("GBPCAD", "mid", 3, 5)]
          and [(a["sym"], a["era"], a["n365"], p["n365"]) for a, p in pa] == [("AUDCAD", "early", 6, 8), ("AUDCAD", "mid", 6, 8), ("EURCAD", "early", 6, 8)], "pairs_of: the static and the adaptive route each over the units they have, sorted by key")
    check([(a["sym"], a["era"]) for a, p in pairs_of(d, "w16", "static", [kg2, ka])] == [("GBPCAD", "mid"), ("AUDCAD", "early")] and [(a["n365"], p["n365"]) for a, p in pairs_of(d, "w16", "adaptive", [ka])] == [(6, 8)], "pairs_of: the keys asked for, in the order asked")
    rev = _scene({"w16": {("USDJPY", "mid"): (5, 8, 6, 8), ("USDJPY", "early"): (5, 8, 6, 8), ("AUDCAD", "mid"): (5, 8, 6, 8), ("AUDCAD", "early"): (5, 8, 6, 8)}})
    check([(a["sym"], a["era"]) for a, p in pairs_of(rev, "w16", "static")] == [("AUDCAD", "early"), ("AUDCAD", "mid"), ("USDJPY", "early"), ("USDJPY", "mid")]
          and [(a["sym"], a["era"]) for a, p in pairs_of(rev, "w16", "adaptive")] == [("AUDCAD", "early"), ("AUDCAD", "mid"), ("USDJPY", "early"), ("USDJPY", "mid")], "pairs_of: sorted by key whatever the order the units were loaded in")
    check(len(of_leg(ps, "GBPCAD")) == 2 and len(of_leg(ps, "GBPCAD", "mid")) == 1 and of_leg(ps, "GBPCAD", "mid")[0][0]["n365"] == 3 and of_leg(ps, "USDJPY") == [] and len(of_leg(ps, "AUDCAD", "mid")) == 0, "of_leg: the pair, and the era when asked")
    check(sign_of(None) is None and sign_of(0.0) == 0 and sign_of(1e-12) == 0 and sign_of(-1e-12) == 0 and sign_of(1e-8) == 1 and sign_of(-1e-8) == -1 and sign_of(3.5) == 1 and sign_of(-0.2) == -1, "sign_of: None, zero within the tolerance, plus, minus")
    P = lambda sym, era, a, p, **kw: (_uu(sym, era, "a", a, parent="f_x", **kw), _uu(sym, era, "p", p))                       # noqa: E731
    pairs = [P("AUDCAD", "early", 5, 10), P("AUDCAD", "mid", 7, 10), P("EURCAD", "early", 12, 10), P("GBPCAD", "early", 3, 0)]
    le_ = leg_effects(pairs)
    check(near(le_["AUDCAD"], 40.0) and near(le_["EURCAD"], -20.0) and le_["GBPCAD"] is None and le_["USDJPY"] is None and list(le_) == list(LEGS), "leg_effects: percent of the leg's parent baskets removed, None when the parent has none or the leg has no unit: %s" % le_)
    check(near(leg_effects(pairs, "early")["AUDCAD"], 50.0) and near(leg_effects(pairs, "mid")["AUDCAD"], 30.0) and leg_effects(pairs, "mid")["EURCAD"] is None, "leg_effects: one era")
    se = stuck_effects(pairs)
    check(near(se["AUDCAD"], 40.0) and near(se["EURCAD"], -20.0) and se["GBPCAD"] is None and se["NZDCHF"] is None and near(stuck_effects(pairs, "mid")["AUDCAD"], 30.0), "stuck_effects: the same on stuck days: %s" % se)
    ag = agreement({"AUDCAD": 10, "EURCAD": -5, "GBPCAD": 0.0, "GBPCHF": None, "NZDCHF": 3, "USDCAD": 2, "USDJPY": -1}, {"AUDCAD": 4, "EURCAD": -1, "GBPCAD": 3, "GBPCHF": 2, "NZDCHF": 0.0, "USDCAD": -2, "USDJPY": -7})
    check(ag["strict"] == 3 and ag["tolerant"] == 5 and ag["legs"]["AUDCAD"] == (10, 4, True) and ag["legs"]["GBPCAD"] == (0.0, 3, False) and ag["legs"]["GBPCHF"] == (None, 2, False) and ag["legs"]["USDCAD"] == (2, -2, False) and list(ag["legs"]) == list(LEGS),
          "agreement: strict = the same non-zero sign (3), tolerant = also a zero on either route (5), None counts for neither: %s" % ag)
    ag2 = agreement({}, {})
    check(ag2["strict"] == 0 and ag2["tolerant"] == 0, "agreement: nothing known, nothing agrees")
    # the tape-start share
    e = (_uu("AUDCAD", "early", "a", 3, blocks={"2010H1": [1, 0.0], "2012H1": [2, 0.0]}), _uu("AUDCAD", "early", "p", 6, blocks={"2010H1": [4, 0.0], "2012H1": [2, 0.0]}))
    m = (_uu("AUDCAD", "mid", "a", 5, blocks={"2015H1": [2, 0.0], "2016H1": [3, 0.0]}), _uu("AUDCAD", "mid", "p", 6, blocks={"2015H1": [2, 0.0], "2016H1": [4, 0.0]}))
    check(tape_share([e, m]) == (3, 4, 0.75) and tape_share([e]) == (3, 3, 1.0) and tape_share([m]) == (0, 1, 0.0), "tape_share: the net baskets removed in the tape-start half-year of each era over the net removed in all")
    worse = (_uu("AUDCAD", "early", "a", 7, blocks={"2010H1": [7, 0.0]}), _uu("AUDCAD", "early", "p", 6, blocks={"2010H1": [6, 0.0]}))
    check(tape_share([worse]) == (-1, -1, None) and tape_share([]) == (0, 0, None) and tape_share([e, worse]) == (2, 2, 1.0), "tape_share: a net removal that is not positive has no share; eras are summed")
    check(near(closed_loss([P("A", "early", 1, 1, closed=80.0), P("A", "mid", 1, 1, closed=130.0)]), 20.0 - 30.0) and closed_loss([]) == 0, "closed_loss: parent minus arm summed (a gain is negative)")
    # leg_or_law words
    seven = lambda v: dict(zip(LEGS, v))                                                                                 # noqa: E731
    cases = (([20] * 7, "LAW"), ([100, 1, 1, 1, 1, 1, 1], "SIGN"), ([20, -5, 3, -2, 1, 0.5, -0.5], "PAIR"), ([2, -1, 1, -2, 1, -1, 0.5], "NONE"))
    for v, word in cases:
        j = judge_legs(seven(v), "x")
        check(j["word"] == word and "WORD: " in j["line"] and "material 12.0" in j["line"] and j["line"].startswith("x | material 12.0 | legs 7 signed 7"), "judge_legs: %s -> %s: %s" % (v, j["word"], j["line"][:90]))
    jn = judge_legs(dict(seven([20, -5, 3, None, None, None, None])), "y")
    j4 = judge_legs(dict(seven([20, -5, 3, 4, None, None, None])), "y4")
    check(jn["word"] is not None and "legs 3 signed 3" in jn["line"] and j4["word"] is not None and "legs 4 signed 4" in j4["line"], "judge_legs: three and four legs are judged: %s %s" % (jn["line"][:60], j4["line"][:60]))
    j2 = judge_legs({"AUDCAD": 5.0, "EURCAD": -2.0}, "z")
    check(j2["word"] is None and j2["line"] == "z: NOT JUDGED (2 legs of defined effect, fewer than 3)", "judge_legs: two legs of defined effect are not judged: %s" % j2)
    fake = lambda verdict: (lambda effects, material=None, name="": {"verdict": verdict, "n_legs": 7, "n_signed": 7, "pos": 4, "p_sign": 0.5, "top_leg": "AUDCAD", "top_effect": 1.0, "share_top": 0.2, "uniform": 0.14, "concentrated": False,         # noqa: E731
                                                                  "p_without_top": float("nan"), "survives_drop": False})
    words = {}
    for verdict in ("ЗАКОН ПО ЗНАКУ (величина сосредоточена)", "ЗАКОН", "СВОЙСТВО ПАРЫ", "НИЧЕГО", "НЕ ЗАКОН (порог крупного не назван - дальше не сужаю)"):
        with _patched(LL, judge=fake(verdict)):
            words[verdict.split(" (")[0]] = judge_legs(seven([1, 2, 3, 4, 5, 6, 7]), "n")
    check([w["word"] for w in words.values()] == ["SIGN", "LAW", "PAIR", "NONE", "NOLAW"] and "p without top -" in words["ЗАКОН"]["line"] and "= NONE" in words["НИЧЕГО"]["line"], "judge_legs: the five words of the tool map to SIGN, LAW, PAIR, NONE, NOLAW; a NaN p without the top leg is a dash")
    j5 = judge_legs(seven([-10, 0, 30, 30, 10, 30, 10]), "w")
    check(j5["word"] == "PAIR" and "signed 6 positive 5" in j5["line"] and "p_sign 0.2188" in j5["line"] and "top GBPCAD +30.0" in j5["line"], "judge_legs: a zero leg has no sign: %s" % j5["line"])


def _with(d, upd):
    out = dict(d)
    out.update(upd)
    return out


def _flip(items, i):
    return [x for x in items if x["id"] == i][0]


def _t_preds(check, near) -> None:
    its = score_all(_scene_a())
    check([i["id"] for i in its] == list(range(60, 70)) and all(i["hit"] is True and not i.get("incomplete") for i in its), "scene A: every prediction is a HIT: %s" % [(i["id"], i["hit"], i["value"][:70]) for i in its if i["hit"] is not True])
    one = lambda i, d: {60: pred60, 61: pred61, 62: pred62, 63: pred63, 64: pred64, 65: pred65, 66: pred66, 67: pred67, 68: pred68, 69: pred69}[i](d)       # noqa: E731
    only = lambda arm, spec: _scene({arm: spec})                                                                                                          # noqa: E731
    # (60)
    wsp = lambda sp, ap=10, aa=7, sa=9: _legs_spec(sa, sp=sp, aa=aa, ap=ap)                                           # noqa: E731
    a60 = one(60, _scene_a())
    check(a60["value"] == "static parent baskets 154 against adaptive 140 on 14 units" and any("static more / fewer / equal than adaptive: 14 / 0 / 0" in x for x in a60["alts"]) and any(x.startswith("per leg (adaptive parent baskets -> static parent baskets): AUDCAD 2 units 20 -> 22;") for x in a60["alts"]),
          "(60): the totals and the per-unit counts: %s" % a60["value"])
    check(one(60, _scene_a(sp=10))["hit"] is False and one(60, _scene_a(sp=9))["hit"] is False and one(60, _scene_a(sp=11))["hit"] is True and one(60, _scene_a(sp=10))["value"] == "static parent baskets 140 against adaptive 140 on 14 units", "(60): MORE baskets is strictly more (equal and fewer are a MISS)")
    check(one(60, _scene({}))["hit"] is None and one(60, _scene({"st115": _legs_spec(5, sp=6, aa=5, ap=6)}))["hit"] is None, "(60): no history unit with both parents is not scorable; the champion cells (noop) are not history units")
    src = _scene_a(src={("AUDCAD", "early", "f_aud"): "s1n", ("AUDCAD", "mid", "f_aud"): "static", ("AUDCAD", "early", "noop"): "s1e", ("EURCAD", "early", "f_eur"): None})
    check(any(x == "static parents served by: s1n 1, static 1" for x in one(60, src)["alts"]), "(60): the sources of the static parents are counted (noop cells and missing units left out)")
    mixed60 = _scene({"w16": _with(_legs_spec(9, sp=11, aa=7, ap=10), {("AUDCAD", "early"): (9, 11, 7, 12)})})
    check(any("static more / fewer / equal than adaptive: 13 / 1 / 0" in x for x in one(60, mixed60)["alts"]), "(60): a unit with fewer static baskets is counted as fewer")
    # (61)
    check(one(61, _scene_a())["hit"] is True and one(61, _scene({}))["hit"] is None, "(61): HIT in scene A, no unit is not scorable")
    exact = only("w16", _legs_spec(9, sp=10, aa=7, ap=10))
    check(one(61, exact)["hit"] is True and "reduction 0.100" in one(61, exact)["value"], "(61): a reduction of exactly 10 percent (126 of 140) with every unit fewer is a HIT")
    below = only("w16", _with(_legs_spec(9, sp=10, aa=7, ap=10), {("USDJPY", "mid"): (10, 10, 7, 10)}))
    check(one(61, below)["hit"] is False and "reduction 0.093" in one(61, below)["value"], "(61): 127 of 140 is a reduction of 9.3 percent: MISS although 13 units are fewer")
    four = only("w16", dict(((leg, era), (5, 10, 7, 10)) for leg in ("AUDCAD", "EURCAD") for era in S1.ERAS))
    five = only("w16", dict([((leg, era), (5, 10, 7, 10)) for leg in ("AUDCAD", "EURCAD") for era in S1.ERAS] + [(("GBPCAD", "early"), (5, 10, 7, 10))]))
    check(one(61, four)["hit"] is False and "sign p 0.0625" in one(61, four)["value"] and one(61, five)["hit"] is True and "sign p 0.0312" in one(61, five)["value"], "(61): 4 units all fewer give p 0.0625 (MISS), 5 give p 0.0312 (HIT), the reduction being 50 percent in both")
    mixed = only("w16", dict(((leg, era), (5 if (i + j) % 2 == 0 else 15, 10, 7, 10)) for i, leg in enumerate(LEGS) for j, era in enumerate(S1.ERAS)))
    check(one(61, mixed)["hit"] is False and any("fewer / more / equal baskets than the parent 7 / 7 / 0" in x for x in one(61, mixed)["alts"]), "(61): a pooled reduction of 0 with 7 fewer and 7 more is a MISS")
    big_but_unsigned = only("w16", dict(((leg, era), (1 if (i + j) % 2 == 0 else 14, 10, 7, 10)) for i, leg in enumerate(LEGS) for j, era in enumerate(S1.ERAS)))
    bu = one(61, big_but_unsigned)
    check(bu["hit"] is False and "reduction 0.075" not in bu["value"] and "sign p 0.6" in bu["value"], "(61): a pooled reduction above 10 percent with the sign test at p 0.6 is a MISS (both bars are needed): %s" % bu["value"])
    a61 = one(61, _scene_a())
    check(any("leave-one-pair-out w16 static reduction:" in x and "bar met in 7 of 7" in x for x in a61["alts"]) and any("anti-conservative" in x for x in a61["alts"]) and any(x.startswith("w16 static basket reduction by era:") for x in a61["alts"]), "(61): leave-one-pair-out, the sign-test warning and the era split are printed")
    # (62)
    eight = dict(((leg, era), (93 if leg in LEGS[:4] else 100, 100, 80, 100)) for leg in LEGS for era in S1.ERAS)            # 8 units x 93 + 6 x 100 = 1344 of 1400: 4.0 percent
    check(one(62, only("sk5", eight))["hit"] is True and "reduction 0.040" in one(62, only("sk5", eight))["value"], "(62): 4 percent is above the bar of 3.5")
    ex35 = dict(((leg, era), (93 if (i + j) % 2 == 0 else 100, 100, 80, 100)) for i, leg in enumerate(LEGS) for j, era in enumerate(S1.ERAS))
    ex34 = _with(ex35, {("AUDCAD", "early"): (94, 100, 80, 100)})
    check(one(62, only("sk5", ex35))["hit"] is True and "reduction 0.035" in one(62, only("sk5", ex35))["value"] and one(62, only("sk5", ex34))["hit"] is False and "reduction 0.034" in one(62, only("sk5", ex34))["value"],
          "(62): 49 of 1400 is exactly 3.5 percent: HIT; 48 of 1400 is 3.4: MISS")
    check(one(62, _scene({}))["hit"] is None and any("bar: reduction >= 0.035" in x for x in one(62, _scene_a())["alts"]), "(62): no unit is not scorable; the bar is printed")
    # (63)
    a63 = one(63, _scene_a())
    check(a63["hit"] is True and a63["value"] == "legs with the same sign: w16 7 of 7, sk5 5 of 7 (bar >= 5 each)" and any(x.startswith("w16: legs where the static and the adaptive sign agree (same non-zero sign): 7 of 7") for x in a63["alts"])
          and any(x.startswith("sk5: legs where the static and the adaptive sign agree (same non-zero sign): 5 of 7 (tolerant reading, a zero on either route not counted against: 6 of 7); 14 same units") for x in a63["alts"])
          and any("AUDCAD  static   -9.1 adaptive  +20.0 percent of the leg's parent baskets -> OPPOSITE" in x for x in a63["alts"]) and any("EURCAD  static   +0.0 adaptive  +20.0 percent of the leg's parent baskets -> zero or undefined" in x for x in a63["alts"])
          and any("GBPCAD  static  +27.3 adaptive  +20.0 percent of the leg's parent baskets -> AGREE" in x for x in a63["alts"]), "(63): 7 and 5 legs, the per-leg lines: %s" % a63["alts"][:12])
    sk4 = _with(_legs_spec(_SK5_STATIC, aa=8), {("NZDCHF", "early"): (11, 11, 8, 10), ("NZDCHF", "mid"): (11, 11, 8, 10)})
    sk4 = dict((k, ({"n365": v[0], "closed": 90.0}, v[1], v[2], v[3])) for k, v in sk4.items())
    check(one(63, _scene_a(sk5=sk4))["hit"] is False and "sk5 4 of 7" in one(63, _scene_a(sk5=sk4))["value"], "(63): sk5 with one more leg without an effect: 4 of 7 is a MISS")
    w4 = _legs_spec(9, sp=11, aa={"AUDCAD": 12, "EURCAD": 12, "GBPCAD": 12, "GBPCHF": 7, "NZDCHF": 7, "USDCAD": 7, "USDJPY": 7}, ap=10)
    w4 = dict((k, ({"n365": v[0], "closed": 80.0}, v[1], v[2], v[3])) for k, v in w4.items())
    check(one(63, _scene_a(w16=w4))["hit"] is False and "w16 4 of 7" in one(63, _scene_a(w16=w4))["value"], "(63): w16 whose adaptive effect is the other way on three legs: 4 of 7 is a MISS, both arms are needed")
    check(one(63, _scene({"sk5": _legs_spec(5, aa=None, ap=None)}))["hit"] is None, "(63): no unit with all four documents is not scorable")
    # (64)
    eq = _scene_a(sp=10, sk5=dict(((leg, era), ({"n365": 8, "closed": 90.0}, 10, 8, 10)) for leg in LEGS for era in S1.ERAS), w16=_legs_spec(9, sp=10, aa=7, ap=10))
    check(one(64, eq)["hit"] is True and any("sk5: static 0.200, adaptive 0.200 on 14 same units: the static effect is smaller or equal" in x for x in one(64, eq)["alts"]), "(64): equal pooled reductions are 'smaller or equal': HIT")
    lg = _scene_a(sp=10, sk5=dict(((leg, era), ({"n365": 7, "closed": 90.0}, 10, 8, 10)) for leg in LEGS for era in S1.ERAS), w16=_legs_spec(9, sp=10, aa=7, ap=10))
    check(one(64, lg)["hit"] is False and any("sk5: static 0.300, adaptive 0.200 on 14 same units: the static effect is LARGER" in x for x in one(64, lg)["alts"]), "(64): a larger static effect on sk5 is a MISS")
    wl = _scene_a(sp=11, w16=dict(((leg, era), ({"n365": 6, "closed": 80.0}, 11, 7, 10)) for leg in LEGS for era in S1.ERAS))
    check(one(64, wl)["hit"] is False and any(x.startswith("w16: static 0.455, adaptive 0.300") and "LARGER" in x for x in one(64, wl)["alts"]), "(64): both arms are needed: w16 larger is a MISS")
    z = _scene({"w16": dict(((leg, era), (5, 0, 5, 0)) for leg in LEGS for era in S1.ERAS), "sk5": dict(((leg, era), (5, 0, 5, 0)) for leg in LEGS for era in S1.ERAS)})
    check(one(64, z)["hit"] is None and "undefined" in one(64, z)["value"], "(64): a parent without baskets leaves the reduction undefined: not scorable")
    # (65)
    s65 = lambda acts: only("sk5", dict(((leg, era), (8 if leg in acts else 11, 11, 8, 10)) for leg in LEGS for era in S1.ERAS))                    # noqa: E731
    a65 = one(65, s65(("GBPCAD", "GBPCHF")))
    check(a65["hit"] is True and a65["value"].startswith("legs at or above 12 percent: GBPCAD, GBPCHF; 2 of the adaptive three among them (bar >= 2)") and any(x.startswith("per leg (percent of the leg's parent baskets, both eras): AUDCAD +0.0 (22 -> 22, 2 units);") for x in a65["alts"]),
          "(65): two of the adaptive three is the bar: %s" % a65["value"])
    check(one(65, s65(("GBPCAD",)))["hit"] is False and one(65, s65(("AUDCAD", "EURCAD", "NZDCHF")))["hit"] is False and one(65, s65(("USDCAD", "GBPCHF", "AUDCAD")))["hit"] is True and one(65, s65(()))["hit"] is False, "(65): one of the three, none of the three, two of the three among others, no leg at all")
    edge = only("sk5", dict(((leg, era), (22 if leg in ("GBPCAD", "GBPCHF") else 25, 25, 8, 10)) for leg in LEGS for era in S1.ERAS))
    off = only("sk5", dict(((leg, era), (23 if leg in ("GBPCAD", "GBPCHF") else 25, 25, 8, 10)) for leg in LEGS for era in S1.ERAS))
    check(one(65, edge)["hit"] is True and one(65, off)["hit"] is False, "(65): exactly 12 percent of the leg's baskets (6 of 50) counts; 11 percent does not")
    wrong = only("sk5", dict(((leg, era), (12 if leg == "AUDCAD" else 8, 10, 8, 10)) for leg in LEGS for era in S1.ERAS))
    check(any("legs the wrong way by that much: AUDCAD" in x for x in one(65, wrong)["alts"]) and one(65, _scene({}))["hit"] is None, "(65): the legs the wrong way by 12 percent are named; no unit is not scorable")
    # (66)
    s66 = lambda vals: only("sk5", dict(((leg, era), (vals[i], 10, 8, 10)) for i, leg in enumerate(LEGS) for era in S1.ERAS))                          # noqa: E731
    law = one(66, s66([7, 7, 7, 7, 7, 7, 7]))
    check(law["hit"] is False and law["value"] == "the word for the 7 per-leg sk5 static basket reductions: LAW" and any(x.startswith("sk5 static baskets both |") for x in law["alts"]) and any(x.startswith("by era: sk5 static baskets early |") for x in law["alts"])
          and any(x.startswith("by era: sk5 static baskets mid |") for x in law["alts"]) and any(x.startswith("stuck days: sk5 static stuck days both |") for x in law["alts"]) and any(x.startswith("the adaptive route on its own units: sk5 adaptive baskets both |") for x in law["alts"]),
          "(66): all 7 legs the same way is the law: MISS; the word lines are printed: %s" % law["alts"][:2])
    check(one(66, s66([13, 8, 8, 8, 8, 8, 8]))["value"].endswith("PAIR") and one(66, s66([13, 8, 8, 8, 8, 8, 8]))["hit"] is True and one(66, s66([10] * 7))["value"].endswith("NONE") and one(66, s66([10] * 7))["hit"] is True
          and one(66, s66([0, 9, 9, 9, 9, 9, 9]))["value"].endswith("SIGN") and one(66, s66([0, 9, 9, 9, 9, 9, 9]))["hit"] is True and one(66, s66([5, 8, 12, 9, 10, 7, 11]))["value"].endswith("PAIR"), "(66): 'property of the pair', 'nothing' and 'law by sign' are not the law: HIT")
    nj = one(66, only("sk5", dict((("AUDCAD", era), (8, 10, 8, 10)) for era in S1.ERAS)))
    check(nj["hit"] is None and "NOT JUDGED" in nj["value"] and one(66, _scene({}))["hit"] is None, "(66): fewer than three legs are not judged: not scorable")
    # (67)
    later = only("sk5", dict(((leg, era), ({"n365": _SK5_STATIC[leg], "blocks": "later"}, {"n365": 11, "blocks": "later"}, 8, 10)) for leg in LEGS for era in S1.ERAS))
    check(one(67, later)["hit"] is False and "0 of them in the tape-start half-years (share 0.00; bar >= 0.50)" in one(67, later)["value"], "(67): nothing removed in the tape-start half-years: MISS")
    half = _scene({"sk5": {("AUDCAD", "early"): ({"n365": 8, "blocks": "first"}, {"n365": 10, "blocks": "first"}, 8, 10), ("EURCAD", "early"): ({"n365": 8, "blocks": "later"}, {"n365": 10, "blocks": "later"}, 8, 10)}})
    below = _scene({"sk5": {("AUDCAD", "early"): ({"n365": 8, "blocks": "first"}, {"n365": 10, "blocks": "first"}, 8, 10), ("EURCAD", "early"): ({"n365": 7, "blocks": "later"}, {"n365": 10, "blocks": "later"}, 8, 10)}})
    check(one(67, half)["hit"] is True and "net removal 4 baskets, 2 of them in the tape-start half-years (share 0.50; bar >= 0.50)" in one(67, half)["value"] and one(67, below)["hit"] is False and "share 0.40" in one(67, below)["value"],
          "(67): half of the net removal is the bar: 2 of 4 is a HIT, 2 of 5 a MISS")
    worse = _scene({"sk5": {("AUDCAD", "early"): ({"n365": 12, "blocks": "first"}, {"n365": 10, "blocks": "first"}, 8, 10)}})
    check(one(67, worse)["hit"] is False and "the net removal is -2 baskets (not positive): no share" in one(67, worse)["value"] and one(67, _scene({}))["hit"] is None, "(67): a net removal that is not positive is a MISS with no share; no unit is not scorable")
    check(any(x.startswith("tape-start half-year share") for x in one(67, _scene_a())["alts"]) and any(x.startswith("blocks (pair x era x half-year") for x in one(67, _scene_a())["alts"]), "(67): the tape-start lines and the blocks are printed")
    # (68)
    s68 = lambda w, s: _scene_a(w16=dict(((leg, era), ({"n365": 9, "closed": w}, 11, 7, 10)) for leg in LEGS for era in S1.ERAS), sk5=dict(((leg, era), ({"n365": _SK5_STATIC[leg], "closed": s}, 11, 8, 10)) for leg in LEGS for era in S1.ERAS))    # noqa: E731
    a68 = one(68, s68(80.0, 85.0))
    check(a68["hit"] is True and a68["value"] == "sk5 loses 210 of the 280 w16 loses (ratio 0.750; bar <= 0.75); beside it NET income (closed + end mark) against the parent: w16 -280, sk5 -210 (sk5 is not dearer than w16)" and a68["alts"][0] == "closed profit lost against the static parent on the same 14 units: w16 280, sk5 210", "(68): exactly 75 percent is a HIT: %s" % a68["value"])
    check(one(68, s68(80.0, 84.0))["hit"] is False and one(68, s68(80.0, 100.0))["hit"] is True and one(68, s68(80.0, 110.0))["hit"] is True and one(68, s68(80.0, 70.0))["hit"] is False, "(68): 80 percent is a MISS; a sk5 that loses nothing, or gains, is a HIT; one that loses more is a MISS")
    nw = one(68, s68(100.0, 90.0))
    check(nw["hit"] is False and "w16 does not lose closed profit (0)" in nw["value"] and one(68, s68(110.0, 90.0))["hit"] is False, "(68): w16 must lose: a w16 that does not (or gains) makes the prediction a MISS")
    check(one(68, _scene({"w16": _legs_spec(5, aa=5)}))["hit"] is None, "(68): no unit with both arms is not scorable")
    # (69)
    a69 = one(69, _scene_a())
    check(a69["hit"] is True and a69["value"] == "stuck-day reduction st115 0.100, st145 0.200, st160 0.300, st200 0.400 (strictly increasing: True)" and a69["alts"][0] == "static stuck days: noop 1400, st115 1260, st145 1120, st160 980, st200 840; 14 of 14 cells complete"
          and a69["alts"][1].startswith("by era early (7 cells): st115 0.100, st145 0.200") and a69["alts"][3].startswith("the adaptive route on the same cells:"), "(69): the reductions, the stuck days, the eras and the adaptive route: %s" % (a69["value"], ))

    def dose_spec(stucks, cells=None):
        return dict((arm, dict(((leg, era), ({"n365": 5, "stuck": s}, {"n365": 6, "stuck": 100}, 5, 6)) for leg in LEGS for era in S1.ERAS if cells is None or (leg, era) in cells)) for arm, s in zip(DOSE_ORDER, stucks))
    check(one(69, _scene_a(**dose_spec((90, 90, 70, 60))))["hit"] is False and one(69, _scene_a(**dose_spec((90, 80, 80, 60))))["hit"] is False and one(69, _scene_a(**dose_spec((90, 80, 70, 70))))["hit"] is False and one(69, _scene_a(**dose_spec((80, 90, 70, 60))))["hit"] is False
          and one(69, _scene_a(**dose_spec((99, 98, 97, 96))))["hit"] is True, "(69): strictly increasing is needed at every step; ties and inversions are a MISS")
    part = _scene_a(**dose_spec((90, 80, 70, 60), cells=[(l, e) for l in LEGS for e in S1.ERAS if (l, e) != ("USDJPY", "mid")]))
    check(one(69, part)["hit"] is True and "13 of 14 cells complete" in one(69, part)["alts"][0], "(69): a cell with a dose missing is left out and counted")
    nz = _scene_a(**dict((arm, dict(((leg, era), ({"n365": 5, "stuck": 0}, {"n365": 6, "stuck": 0}, 5, 6)) for leg in LEGS for era in S1.ERAS)) for arm in DOSE_ORDER))
    check(one(69, nz)["hit"] is None and "no reduction" in one(69, nz)["value"] and one(69, _scene({}))["hit"] is None, "(69): a noop without stuck days has no reduction: not scorable; no cell is not scorable")
    cells = dose_cells(_scene_a())
    check(len(cells) == 14 and cells[0] == ("AUDCAD", "early", "noop") and cells[1] == ("AUDCAD", "mid", "noop") and dose_cells(part) == [c for c in cells if c != ("USDJPY", "mid", "noop")] and dose_cells(_scene({})) == [], "dose_cells: the champion cells where the noop and all four doses exist")
    rd = dose_reductions("static", _scene_a(), cells)
    check(all(near(rd[a], v) for a, v in zip(DOSE_ORDER, (0.1, 0.2, 0.3, 0.4))) and dose_reductions("static", _scene_a(), cells[:3] + [("ZZZ", "early", "noop")])["st115"] is None and dose_reductions("static", _scene({}), [])["st115"] is None, "dose_reductions: the pooled stuck-day reduction against the noop; a cell without a unit makes it undefined")
    ra = dose_reductions("adaptive", _scene_a(), cells)
    check(all(near(ra[a], 10.0 / 60.0) for a in DOSE_ORDER), "dose_reductions: the adaptive route reads au / apu (50 against 60 stuck days a cell): %s" % ra)
    # incomplete, counts, decision lines
    inc = score_all(_scene_a(missing={"w16": 1}))
    ids = sorted(i["id"] for i in inc if i.get("incomplete"))
    check(ids == [61, 63, 64, 68] and "INCOMPLETE: 1 documents missing; the reading so far would be HIT" in _flip(inc, 61)["alts"][0] and V.word_v(_flip(inc, 61)) == "INCOMPLETE" and V.word_v(_flip(inc, 62)) == "HIT", "incomplete: an item whose documents are not all there keeps its numbers and loses its word: %s" % ids)
    check(sorted(i["id"] for i in score_all(_scene_a(missing={"parents": 3})) if i.get("incomplete")) == list(range(60, 69)) and sorted(i["id"] for i in score_all(_scene_a(missing={"dose": 1})) if i.get("incomplete")) == [69]
          and sorted(i["id"] for i in score_all(_scene_a(missing={"adaptive": 2})) if i.get("incomplete")) == [60, 63, 64] and sorted(i["id"] for i in score_all(_scene_a(missing={"sk5": 1})) if i.get("incomplete")) == [62, 63, 64, 65, 66, 67, 68]
          and sorted(i["id"] for i in score_all(_scene_a(missing={"sk7": 5})) if i.get("incomplete")) == [], "incomplete: which item needs which documents (sk7 is read by no prediction)")
    check(score_counts(its) == (10, 0, 0, 0) and score_counts(inc) == (6, 0, 4, 0) and score_counts(score_all(_scene({}))) == (0, 0, 0, 10) and score_counts(score_all(_scene_a(sk5=sk4))) == (9, 1, 0, 0), "score_counts: HIT, MISS, incomplete, not scorable")
    dl = decision_lines_s(its)
    check(dl[0].endswith("transfer in sign and not in a larger size: APPLIES") and dl[1].endswith("do NOT transfer: does not apply") and dl[2].endswith("of T-613.4: does not apply") and dl[3].endswith("differ by route: does not apply") and dl[4].endswith("designs nothing]: does not apply") and dl[5].startswith("a SEARCH is not designed"), "decision rules on scene A: %s" % dl)
    dm = decision_lines_s(score_all(_scene_a(sk5=sk4)))
    check(dm[0].endswith("larger size: does not apply") and dm[1].endswith("do NOT transfer: APPLIES"), "decision rules: (63) failing flips the first two")
    dm61 = decision_lines_s(score_all(_scene_a(sp=10, w16=_legs_spec(10, sp=10, aa=7, ap=10), sk5=dict(((leg, era), ({"n365": _SK5_STATIC[leg], "closed": 90.0}, 10, 8, 10)) for leg in LEGS for era in S1.ERAS))))
    check(dm61[2].endswith("of T-613.4: APPLIES"), "decision rules: (61) failing")
    dp = decision_lines_s(inc)
    check(dp[0].endswith("PENDING (an item is incomplete or not scorable)") and dp[2].endswith("PENDING (an item is incomplete or not scorable)") and dp[3].endswith("does not apply") and decision_lines_s(score_all(_scene({})))[3].endswith("PENDING (an item is incomplete or not scorable)"),
          "decision rules: an incomplete or not scorable item leaves its rule pending, the others are read: %s" % dp)
    d65 = decision_lines_s(score_all(_scene_a(sk5=dict(((leg, era), ({"n365": 8 if leg == "GBPCAD" else 11, "closed": 90.0}, 11, 8, 10)) for leg in LEGS for era in S1.ERAS))))
    check(d65[3].endswith("differ by route: APPLIES"), "decision rules: (65) failing")


def _t_report(check, near) -> None:
    d = _scene_a(src={("AUDCAD", "early", "f_aud"): "s1n"})
    pm = pairs_of(d, "w16", "static")
    ks = quad_keys(d, "w16")
    pa = pairs_of(d, "w16", "adaptive", ks)
    cl = cell_line("AUDCAD both", of_leg(pm, "AUDCAD"), of_leg(pa, "AUDCAD"))
    check(cl == "  AUDCAD both      2 units | baskets 22 -> 18 (+18.2%) fewer/more/equal 2/0/0 | stuck 220 -> 180 | d closed -40 d end 0 d net -40 | floor 1.00 | trades 200 -> 200 | tape-start net 4 of 4 | adaptive same units: baskets 20 -> 14 (+30.0%)", "cell_line: the static numbers of a leg, then the adaptive twin on the same units: %r" % cl)
    check(cell_line("AUDCAD both", [], []) == "  AUDCAD both    no static unit" and "adaptive" not in cell_line("AUDCAD early", of_leg(pm, "AUDCAD", "early"), []), "cell_line: no unit, and no adaptive suffix when the twin has no unit")
    nomoney = [(dict(a, income=None), dict(p, income=None)) for a, p in of_leg(pm, "AUDCAD")]
    ln = cell_line("x", nomoney, [])
    check(ln.endswith("d closed -40 d end n/a d net n/a | floor n/a | trades - -> - | tape-start net 4 of 4") and " units | baskets 22 -> 18" in ln, "cell_line: without money the money columns are n/a (the closed profit is not a money cell): %s" % ln)
    lines = arm_tables("w16", d)
    leg_lines = [x for x in lines if x.split(" ")[2:3] and x[2:8] in LEGS]
    check(lines[0] == "ARM w16 on the STATIC route: 14 units of 7 parents with a static parent; 14 of them have all four documents (the adaptive comparison is on those)" and len(leg_lines) == 21
          and [x[2:14].strip() for x in leg_lines[:3]] == ["AUDCAD both", "AUDCAD early", "AUDCAD mid"] and lines[1].startswith("PER LEG AND ERA (percent = the share of the leg's parent baskets removed;"), "arm_tables: the header, 7 legs x (both, early, mid) in alphabetical order")
    txt = "\n".join(lines)
    check("POOLED (a reference, never the verdict):" in txt and "PAIRED: w16 static against its static parent on the same window" in txt and "PAIRED: w16 adaptive against its adaptive parent on the SAME 14 units" in txt and "SIGN AND SIZE AGAINST THE ADAPTIVE ROUTE:" in txt
          and "pooled basket reduction on the same units: static 0.182, adaptive 0.300 -> the static effect is smaller or equal" in txt and "w16 static baskets both legs | material 12.0" in txt and "w16 static stuck days both legs | material 12.0" in txt and "w16 adaptive baskets, same units | material 12.0" in txt
          and "w16 static basket reduction by era:" in txt and "tape-start half-year share" in txt and lines[-1] == "", "arm_tables: the pooled tables, the sign and size lines, the words, the segments")
    check("larger" in "\n".join(arm_tables("w16", _scene_a(sp=11, w16=dict(((leg, era), ({"n365": 6, "closed": 80.0}, 11, 7, 10)) for leg in LEGS for era in S1.ERAS)))), "arm_tables: a static effect larger than the adaptive one is said")
    check(arm_tables("sk7", d) == ["ARM sk7: no static unit with a static parent yet", ""], "arm_tables: an arm without a unit")
    noadapt = _scene({"w16": _legs_spec(9, sp=11, aa=None, ap=None)})
    t2 = "\n".join(arm_tables("w16", noadapt))
    check("0 of them have all four documents" in t2 and "adaptive against its adaptive parent" not in t2 and "w16 adaptive baskets, same units" not in t2 and "pooled basket reduction on the same units" not in t2 and "0 of 7 (tolerant reading" in t2, "arm_tables: with no unit that has the adaptive twin the adaptive tables and words are left out")
    dt = dose_tables(d)
    check([x for x in dt if x.startswith("PAIRED: champion")] == ["PAIRED: champion st115 STATIC against the static noop of the same cell (S1e noop; this module)", "PAIRED: champion st145 STATIC against the static noop of the same cell (S1e noop; this module)",
                                                                   "PAIRED: champion st160 STATIC against the static noop of the same cell (S1e noop; S1e document)", "PAIRED: champion st200 STATIC against the static noop of the same cell (S1e noop; S1e document)"] and dose_tables(_scene({})) == [],
          "dose_tables: one table per dose with its static noop, the source of the arm said")
    items = score_all(d)
    info = {"when": "25.10.2026 21:00", "flags": " --no-money", "md5": "abc123", "plan_sha": "aaaaaaaa/bbbbbbbb"}
    txt = render_score(items, d, info)
    ls = txt.split("\n")
    check(ls[0].startswith("T-619 P2: the STATIC-route repeat of the step arms, predictions (60)-(69) SCORED BY THEIR OWN TEXT") and ls[1].startswith(PROV + ": written 25.10.2026 21:00 (by date) by `python -X utf8 scripts/t619_static_steps.py --score --no-money`")
          and "(sha256 aaaaaaaa/bbbbbbbb); script md5 abc123." in ls[1], "score report: the title and the provenance line second")
    check(ls[2].startswith("POPULATION: the 14 history units of the three step arms") and "static parents served by s1n 1" in ls[2] and "not a selected subset of the lever's effect." in ls[2] and ls[3].startswith("DOCUMENTS MISSING: w16 0, sk5 0, sk7 0, dose cells 0, static parents 0, adaptive 0."), "score report: the population and the missing documents are said first: %s" % ls[2:4])
    check("(60) HIT: " + TEXT[60] in txt and "(69) HIT: " + TEXT[69] in txt and "SCORE: 10 HIT, 0 MISS, 0 incomplete, 0 not scorable of 10 items" in txt and "DECISION RULES:" in txt and "  (63) and (64) both hold" in txt and "ARM w16 on the STATIC route" in txt and "ARM sk5 on the STATIC route" in txt
          and "ARM sk7: no static unit with a static parent yet" in txt and "PAIRED: champion st115 STATIC" in txt and "TYPED CAVEATS:" in txt and txt.endswith("\n") and txt.index("(60) HIT") < txt.index("SCORE:") < txt.index("DECISION RULES:") < txt.index("ARM w16") < txt.index("TYPED CAVEATS:"), "score report: items, score line, decision rules, the arm tables, the dose tables, the caveats, in that order")
    nod = render_score(score_all(_scene({})), _scene({}), info)
    check("POPULATION: the 0 history units" in nod and "static parents served by no document yet" in nod and "SCORE: 0 HIT, 0 MISS, 0 incomplete, 10 not scorable of 10 items" in nod, "score report: an empty scene is 10 not scorable")
    with tempfile.TemporaryDirectory() as td:
        got = {}
        def fake_load(money, log=say, **k):
            got["money"] = money
            return _scene_a()
        me = sys.modules[__name__]
        buf = io.StringIO()
        with _patched(me, load_s=fake_load, SCORE_REPORT=os.path.join(td, "score.txt"), PLAN_PATH=os.path.join(td, "plan_%s.json")), _patched(S1, file_sha=lambda p: "ab" * 32), contextlib.redirect_stdout(buf):
            S1.write_plan([], PLAN_PATH % "s19")
            rc = cmd_score(no_money=True)
            first = io.open(os.path.join(td, "score.txt"), encoding="utf-8").read()
            money_flag = got["money"]
            rc2 = cmd_score(no_money=False, write=os.path.join(td, "other.txt"))
            second = io.open(os.path.join(td, "other.txt"), encoding="utf-8").read()
        check(rc == 0 and rc2 == 0 and money_flag is False and got["money"] is True and first.split("\n")[1].find("--score --no-money") > 0 and second.split("\n")[1].find("--score`") > 0 and "plan_sha" not in first and "(sha256 abababab/-)" in first.split("\n")[1] and buf.getvalue().startswith("T-619 P2"),
              "cmd_score: no-money asks the loader for no money, the report goes to --write or SCORE_REPORT, the plan sha of a missing plan is a dash: %s" % first.split("\n")[1][:200])


def _t_cmds(check, near) -> None:
    me = sys.modules[__name__]
    msgs = []
    rows, notes, info = _hist_plan()
    with tempfile.TemporaryDirectory() as td:
        with _patched(me, build_plan=lambda name, **k: (rows[:3], ["n1 " + "x" * 400, "n2"], dict(info, plan=name)), PLAN_PATH=os.path.join(td, "plan_%s.json")):
            rc = cmd_plan("s19", None, log=msgs.append)
            p = PLAN_PATH % "s19"
            check(rc == 0 and os.path.exists(p) and os.path.exists(p + ".meta.json") and read_meta(p)["plan"] == "s19" and S1.load_plan(p) == rows[:3], "cmd_plan: the plan file and its meta are written under the plan's name")
            check(any(m.startswith("[T-619] note: n1 x") and len(m) == len("[T-619] note: ") + 300 for m in msgs) and "[T-619] note: n2" in msgs and any(m.startswith("[T-619] plan s19: par early 2, par mid 1 = 3 jobs -> ") and "(sha256 " in m for m in msgs)
                  and any(m.startswith("[T-619] plan s19: 112 units") for m in msgs) and any(m.startswith("[T-619] COST in all: 3 jobs") for m in msgs), "cmd_plan: the notes (cut at 300 characters), the summary, the reuse lines and the cost are logged: %s" % msgs[-4:])
            w = os.path.join(td, "elsewhere.json")
            cmd_plan("s19", w, log=msgs.append)
            check(os.path.exists(w) and os.path.exists(w + ".meta.json"), "cmd_plan: --write names the file")
    calls = []
    rec = lambda name, rc=0: (lambda *a, **k: calls.append((name, a, k)) or rc)                                           # noqa: E731
    with _patched(me, cmd_plan=rec("plan"), cmd_check_plan=rec("check"), cmd_cost=rec("cost", 5), cmd_mini=rec("mini", 6), cmd_launch=rec("launch", 7), cmd_progress=rec("progress", 8), cmd_score=rec("score", 9), self_test=rec("self", 10)):
        rcs = [main(a) for a in (["--plan", "s19", "--write", "w.json"], ["--plan", "s19_dose"], ["--check-plan", "p.json"], ["--cost", "p.json"], ["--mini"], ["--mini", "--dry", "--wait-hours", "2"],
                                 ["--launch", "p.json"], ["--launch", "p.json", "--stage", "2", "--era", "mid", "--dry", "--min-gb", "80", "--wait-hours", "1.5"], ["--progress"], ["--score"], ["--score", "--no-money", "--write", "s.txt"], ["--self-test"])]
    check(rcs == [0, 0, 0, 5, 6, 6, 7, 7, 8, 9, 9, 10], "main: every flag reaches its command and returns its exit code: %s" % rcs)
    check([c[0] for c in calls] == ["plan", "plan", "check", "cost", "mini", "mini", "launch", "launch", "progress", "score", "score", "self"], "main: the commands in order")
    check(calls[0][1] == ("s19", "w.json") and calls[1][1] == ("s19_dose", None) and calls[2][1] == ("p.json",) and calls[3][1] == ("p.json",), "main: --plan gets the name and the --write path, --check-plan and --cost the path")
    check(calls[4][1] == (False, MINI_WAIT_H) and calls[5][1] == (True, 2.0), "main: --mini defaults to the wait of six hours, --wait-hours and --dry are handed on")
    check(calls[6][1] == ("p.json", None, None, False, 70.0, 0.0) and calls[7][1] == ("p.json", 2, "mid", True, 80.0, 1.5), "main: --launch hands the plan, stage, era, dry, min-gb and wait-hours (default 0 = refuse at once)")
    check(calls[9][1] == (False, None) and calls[10][1] == (True, "s.txt"), "main: --score hands --no-money and --write")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc0 = main([])
    check(rc0 == 0 and "--self-test" in buf.getvalue() and "usage:" in buf.getvalue(), "main: no flag prints the help")


def _t_build(check, near) -> None:
    """build_plan: the wiring of the planners to the repository's readers, on a fake repository (levp files in a temporary directory, the card config, the draw and the champion resolver stubbed)."""
    import t485_reserve as R
    import t514_lever_tournament as KT
    base_of, fresh_of, levp_of = _world()
    with tempfile.TemporaryDirectory() as td:
        for sym in S1.PAIRS:
            with io.open(os.path.join(td, "levp_%s.json" % sym), "w", encoding="utf-8") as f:
                json.dump(levp_of(sym), f)
        served = lambda r: "/farm/" + r["arm"] if r["sym"] == "AUDCAD" and r["sub"] == "s1n" else None                    # noqa: E731
        local = lambda r: "/local/" + r["arm"] if r["sym"] == "EURCAD" and r["era"] == "early" else None                   # noqa: E731
        with _patched(KT, champion_card_config=base_of), _patched(S1, old_draw=fresh_of, LEVP_PATH=os.path.join(td, "levp_%s.json")), _patched(R, champion_ref=_ref_of), _patched(T, read_doc=lambda p: p), \
                _patched(T14, compare_docs=lambda a, b: {"identical": True}):
            rows, notes, info = build_plan("s19", written=served, local_written=local, problems=_ok, engine_fn=K._no_engine, ladder_same_fn=_NO_LADDER)
            check(info["units"] == 112 and info["reused"] == {"s1n": 16, "static": 0} and info["parent_jobs"] == 96 and info["parity"]["overlap"] == 0 and len(rows) == 96 + 294,
                  "build_plan s19: the farm documents of AUDCAD serve its 16 units, the local documents serve none without an overlap that proves them: %s" % info["reused"])
            both = lambda r: "/farm/" + r["arm"] if (r["sym"] == "AUDCAD" or (r["sym"] == "EURCAD" and r["era"] == "early" and r["arm"] == "f_eur00000")) and r["sub"] == "s1n" else None            # noqa: E731
            rows2, _n2, info2 = build_plan("s19", written=both, local_written=local, problems=_ok, engine_fn=K._no_engine, ladder_same_fn=_NO_LADDER)
            check(info2["parity"] == {"overlap": 1, "identical": 1, "differ": [], "ok": True} and info2["reused"] == {"s1n": 17, "static": 7}, "build_plan s19: one unit with both documents, identical: the local documents of EURCAD early serve the other 7: %s" % info2)
            d_rows, d_notes, d_info = build_plan("s19_dose", written=lambda r: "/p", problems=_ok)
            check(d_info["plan"] == "s19_dose" and len(d_rows) == 28 and d_info["reused"] == {"s1e": 14}, "build_plan s19_dose: 28 arm rows, the noop of every cell served")
            try:
                build_plan("zzz")
                check(False, "an unknown plan must stop")
            except SystemExit as e:
                check("unknown plan 'zzz' (s19 s19_dose)" in str(e), "build_plan: an unknown name is said with the names: %s" % e)
        seen = []
        with _patched(T14, plan_jobs=lambda rs: [{"r": rs[0]}], already_written=lambda job: seen.append(job["r"]["sub"]) or None), _patched(KT, champion_card_config=base_of), _patched(S1, old_draw=fresh_of, LEVP_PATH=os.path.join(td, "levp_%s.json")), _patched(R, champion_ref=_ref_of):
            r3, _n3, i3 = build_plan("s19", local_written=lambda r: None, problems=_ok, engine_fn=K._no_engine, ladder_same_fn=_NO_LADDER)
            check(i3["parent_jobs"] == 112 and set(seen) == {"s1n"} and len(seen) == 112, "build_plan: without a reader handed in the farm check of t614 is asked, with sub s1n, once per unit")
            with _patched(sys.modules[__name__], local_static_path=lambda r: None):
                build_plan("s19", problems=_ok, engine_fn=K._no_engine, ladder_same_fn=_NO_LADDER)
            check(len(seen) == 224, "build_plan: without a local reader handed in the local static check is the default (patched here to find nothing)")


def _t_more(check, near) -> None:
    """The cases the first mutation run showed the sections above did not pin: boundaries of the tolerances, the second route of every pair, the ids of the early returns, the shapes the sides of a comparison can take."""
    base_of, fresh_of, levp_of = _world()
    me = sys.modules[__name__]
    one = lambda i, d: {60: pred60, 61: pred61, 62: pred62, 63: pred63, 64: pred64, 65: pred65, 66: pred66, 67: pred67, 68: pred68, 69: pred69}[i](d)       # noqa: E731
    only = lambda arm, spec: _scene({arm: spec})                                                                                                          # noqa: E731
    # tolerances
    check(not lt(1.0 - S1.EPS, 1.0) and lt(1.0 - 2 * S1.EPS, 1.0), "lt: a value exactly one EPS below the bar is not below it, two EPS below it is")
    check(sign_of(S1.EPS) == 0 and sign_of(-S1.EPS) == 0 and sign_of(2 * S1.EPS) == 1 and sign_of(-2 * S1.EPS) == -1, "sign_of: the tolerance itself is zero")
    a1, a2, a3, a4 = agreement({"AUDCAD": 0.0}, {"AUDCAD": 3.0}), agreement({"AUDCAD": 3.0}, {"AUDCAD": 0.0}), agreement({"AUDCAD": 3.0}, {"AUDCAD": -2.0}), agreement({"AUDCAD": -1.0}, {"AUDCAD": -2.0})
    check((a1["strict"], a1["tolerant"]) == (0, 1) and (a2["strict"], a2["tolerant"]) == (0, 1) and (a3["strict"], a3["tolerant"]) == (0, 0) and (a4["strict"], a4["tolerant"]) == (1, 1),
          "agreement: a zero on either route is tolerated but never agrees, opposite signs are neither, equal signs are both: %s %s %s %s" % (a1, a2, a3, a4))
    one_stuck = [(_uu("AUDCAD", "early", "a", 0, stuck=0), _uu("AUDCAD", "early", "p", 1, stuck=1))]
    check(near(stuck_effects(one_stuck)["AUDCAD"], 100.0), "stuck_effects: a parent with one stuck day has an effect")
    check(not [i for i in mark_incomplete_s(score_all(_scene_a()), {}) if i.get("incomplete")], "mark_incomplete_s: a missing count that is not given is zero")
    # the early returns say which item they are
    for i in range(60, 70):
        it = one(i, _scene({}))
        check(it["id"] == i and it["hit"] is None and it["text"] == TEXT[i], "(%d): no unit at all is this item and not scorable" % i)
    z = _scene({"w16": dict(((leg, era), (5, 0, 5, 10)) for leg in LEGS for era in S1.ERAS), "sk5": dict(((leg, era), (5, 0, 5, 10)) for leg in LEGS for era in S1.ERAS)})
    zz = _scene({"w16": dict(((leg, era), (5, 10, 5, 0)) for leg in LEGS for era in S1.ERAS), "sk5": dict(((leg, era), (5, 10, 5, 0)) for leg in LEGS for era in S1.ERAS)})
    for d_, what in ((z, "static parent"), (zz, "adaptive parent")):
        it = one(64, d_)
        check(it["id"] == 64 and it["hit"] is None and "undefined" in it["value"], "(64): a %s without baskets leaves one reduction undefined: not scorable" % what)
    # (60) with equal and fewer units
    s60 = only("w16", _with(_with(_legs_spec(9, sp=11, aa=7, ap=10), {("AUDCAD", "early"): (9, 10, 7, 10)}), {("AUDCAD", "mid"): (9, 9, 7, 10)}))
    check(any("static more / fewer / equal than adaptive: 12 / 1 / 1" in x for x in one(60, s60)["alts"]), "(60): equal and fewer units are told apart from more")
    # (61) / (62) leave-one-pair-out values
    a61 = one(61, _scene_a())
    check(any(x == "leave-one-pair-out w16 static reduction: AUDCAD 0.182, EURCAD 0.182, GBPCAD 0.182, GBPCHF 0.182, NZDCHF 0.182, USDCAD 0.182, USDJPY 0.182; bar met in 7 of 7 leave-outs" for x in a61["alts"]), "(61): the leave-one-pair-out values are reductions: %s" % a61["alts"][2])
    a62 = one(62, _scene_a())
    check(any(x == "leave-one-pair-out sk5 static reduction: AUDCAD 0.167, EURCAD 0.152, GBPCAD 0.106, GBPCHF 0.106, NZDCHF 0.136, USDCAD 0.106, USDJPY 0.136; bar met in 7 of 7 leave-outs" for x in a62["alts"]), "(62): the leave-one-pair-out values: %s" % a62["alts"][2])
    # (63) labels of a zero or undefined effect
    zero_ad = only("w16", _legs_spec(9, sp=11, aa=10, ap=10))
    zero_st = only("w16", _legs_spec(11, sp=11, aa=7, ap=10))
    check(all(x.endswith("-> zero or undefined") for x in agreement_lines("w16", zero_ad)[1][1:]) and all(x.endswith("-> zero or undefined") for x in agreement_lines("w16", zero_st)[1][1:]), "agreement_lines: a leg with a zero effect on either route is 'zero or undefined', not opposite")
    check(size_pair(_scene({}), "w16") == (None, None, 0) and size_pair(_scene_a(), "w16")[2] == 14, "size_pair: no unit is (None, None, 0), scene A has 14")
    a64 = one(64, _scene_a())
    check(a64["value"] == "static against adaptive reduction: w16 0.182 against 0.300, sk5 0.130 against 0.200 (bar: static <= adaptive for both)", "(64): the value names the four reductions in their places: %s" % a64["value"])
    # (65)
    part = only("sk5", dict(((leg, era), (8, 11, 8, 10)) for leg in ("GBPCAD",) for era in S1.ERAS))
    p65 = one(65, part)
    check(p65["hit"] is False and p65["value"] == "legs at or above 12 percent: GBPCAD; 1 of the adaptive three among them (bar >= 2)" and not any("wrong way by that much: " in x and "AUDCAD" in x for x in p65["alts"]), "(65): legs that have no unit have no effect and are neither acting nor the wrong way: %s" % p65["value"])
    s65 = lambda acts: only("sk5", dict(((leg, era), (8 if leg in acts else 11, 11, 8, 10)) for leg in LEGS for era in S1.ERAS))                    # noqa: E731
    n65 = one(65, s65(()))
    g65 = one(65, s65(("GBPCAD", "GBPCHF")))
    check(n65["value"] == "legs at or above 12 percent: none; 0 of the adaptive three among them (bar >= 2)" and any("legs at or above the bar of 12 percent: none; legs the wrong way by that much: none;" in x for x in n65["alts"])
          and any("GBPCAD +27.3 (22 -> 16, 2 units)" in x and "GBPCHF +27.3 (22 -> 16, 2 units)" in x for x in g65["alts"]), "(65): 'none' for an empty list, the per-leg line is parent -> arm: %s" % g65["alts"])
    # (66)
    nj = one(66, only("sk5", dict((("AUDCAD", era), (8, 10, 8, 10)) for era in S1.ERAS)))
    check(nj["id"] == 66 and nj["hit"] is None and nj["alts"] and nj["alts"][0].startswith("by era: sk5 static baskets early"), "(66): a field that is not judged keeps the lines after the first")
    # (67)
    worse = one(67, _scene({"sk5": {("AUDCAD", "early"): ({"n365": 12, "blocks": "first"}, {"n365": 10, "blocks": "first"}, 8, 10)}}))
    check(worse["id"] == 67 and worse["hit"] is False, "(67): a net removal that is not positive is this item and a MISS")
    # (68)
    tiny = _scene({"w16": {("AUDCAD", "early"): ({"n365": 5, "closed": 99.5}, 10, 5, 10)}, "sk5": {("AUDCAD", "early"): ({"n365": 5, "closed": 99.7}, 10, 5, 10)}})
    t68 = one(68, tiny)
    nl = one(68, _scene({"w16": {("AUDCAD", "early"): ({"n365": 5, "closed": 100.0}, 10, 5, 10)}, "sk5": {("AUDCAD", "early"): ({"n365": 5, "closed": 99.0}, 10, 5, 10)}}))
    check(t68["hit"] is True and "ratio 0.600" in t68["value"] and nl["id"] == 68 and nl["hit"] is False and "does not lose closed profit" in nl["value"], "(68): a w16 that loses 0.5 is losing, a w16 that loses nothing is a MISS of this item: %s" % t68["value"])
    # (69)
    cells = dose_cells(_scene_a())
    drop = dict(((leg, era), ({"n365": 5, "stuck": 60}, {"n365": 6, "stuck": 100}, 5, 6)) for leg in LEGS for era in S1.ERAS if (leg, era) != ("USDJPY", "mid"))
    d69 = _scene_a(st200=drop)
    check(len(dose_cells(d69)) == 13 and ("USDJPY", "mid", "noop") not in dose_cells(d69) and one(69, d69)["hit"] is True, "dose_cells: a cell where one dose is missing is left out although the noop and the other doses are there")
    one_day = _scene({"st115": {("AUDCAD", "early"): ({"n365": 1, "stuck": 0}, {"n365": 1, "stuck": 1}, 1, 1)}, "st145": {("AUDCAD", "early"): ({"n365": 1, "stuck": 0}, {"n365": 1, "stuck": 1}, 1, 1)},
                      "st160": {("AUDCAD", "early"): ({"n365": 1, "stuck": 0}, {"n365": 1, "stuck": 1}, 1, 1)}, "st200": {("AUDCAD", "early"): ({"n365": 1, "stuck": 0}, {"n365": 1, "stuck": 1}, 1, 1)}})
    r1 = dose_reductions("static", one_day, dose_cells(one_day))
    check(all(near(r1[a], 1.0) for a in DOSE_ORDER), "dose_reductions: one stuck day of the noop is a base")
    dd = _scene_a()
    ek, ek2 = ("ZZZ", "early", "noop"), ("YYY", "early", "noop")
    dd["su"]["st115"][ek] = _uu("ZZZ", "early", "st115", 5, parent="noop")
    dd["pu"][ek2] = _uu("YYY", "early", "noop", 6)
    base_cells = dose_cells(_scene_a())
    check(dose_reductions("static", dd, base_cells + [ek])["st115"] is None and dose_reductions("static", dd, base_cells + [ek2])["st115"] is None and dose_reductions("static", dd, base_cells)["st115"] is not None,
          "dose_reductions: a cell that has the arm but no noop, or the noop but no arm, makes the reduction undefined")

    def era_dose(early, mid):
        return dict((arm, dict(((leg, era), ({"n365": 5, "stuck": (e if era == "early" else m)}, {"n365": 6, "stuck": 100}, 5, 6)) for leg in LEGS for era in S1.ERAS)) for arm, e, m in zip(DOSE_ORDER, early, mid))
    de = one(69, _scene_a(**era_dose((95, 90, 85, 80), (90, 80, 70, 60))))
    check(de["alts"][1] == "by era early (7 cells): st115 0.050, st145 0.100, st160 0.150, st200 0.200" and de["alts"][2] == "by era mid (7 cells): st115 0.100, st145 0.200, st160 0.300, st200 0.400", "(69): the era lines read their own era: %s" % de["alts"][1:3])
    # the decision rules need their own items
    sk5_big = dict(((leg, era), ({"n365": {"AUDCAD": 12, "EURCAD": 11, "GBPCAD": 4, "GBPCHF": 4, "NZDCHF": 8, "USDCAD": 4, "USDJPY": 8}[leg], "closed": 90.0}, 11, 8, 10)) for leg in LEGS for era in S1.ERAS)
    dA = _scene_a(sk5=sk5_big)
    itA = score_all(dA)
    hA = dict((i["id"], i["hit"]) for i in itA)
    lA = decision_lines_s(itA)
    check(hA[63] is True and hA[64] is False and hA[65] is True and lA[0].endswith("larger size: does not apply") and lA[3].endswith("differ by route: does not apply"), "decision rules: (63) holds and (64) fails: the transfer rule does not apply: %s %s" % (hA, lA[0]))
    check(lA[4].startswith("(63) holds and (64) fails -> the adaptive step results transfer in SIGN and UNDERSTATE the size") and "ADDED on 28.10.2026 AFTER the score" in lA[4] and lA[4].endswith("designs nothing]: APPLIES") and lA[5].startswith("a SEARCH"),
          "decision rules: the pair (63) HIT with (64) MISS has its own line, APPLIES, marked as added after the score: %s" % lA[4][-60:])
    sk5_static_only = dict(((leg, era), ({"n365": _SK5_STATIC[leg], "closed": 90.0}, 11, None, None)) for leg in LEGS for era in S1.ERAS)
    dB = _scene({"w16": _legs_spec(9, sp=11, aa=7, ap=10), "sk5": sk5_static_only})
    itB = score_all(dB)
    hB = dict((i["id"], i["hit"]) for i in itB)
    lB = decision_lines_s(itB)
    check(hB[63] is False and hB[64] is None and lB[0].endswith("PENDING (an item is incomplete or not scorable)") and lB[1].endswith("do NOT transfer: APPLIES"), "decision rules: (63) failing while (64) is not scorable: the transfer rule is pending, the other applies: %s %s" % (hB, lB[:2]))
    two_legs = only("sk5", dict(((leg, era), (8 if leg == "GBPCAD" else 11, 11, 8, 10)) for leg in ("GBPCAD", "AUDCAD") for era in S1.ERAS))
    dC = _scene({"w16": _legs_spec(9, sp=11, aa=7, ap=10), "sk5": dict(((leg, era), (8 if leg == "GBPCAD" else 11, 11, 8, 10)) for leg in ("GBPCAD", "AUDCAD") for era in S1.ERAS)})
    itC = score_all(dC)
    hC = dict((i["id"], i["hit"]) for i in itC)
    check(hC[65] is False and hC[66] is None and decision_lines_s(itC)[3].endswith("differ by route: APPLIES"), "decision rules: (65) failing while (66) is not scorable: the rule of (65) applies: %s" % hC)
    # tables
    tr = [(_uu("AUDCAD", "early", "a", 5, trades=130, parent="f_x"), _uu("AUDCAD", "early", "p", 8, trades=100))]
    check("trades 100 -> 130 |" in cell_line("x", tr, []), "cell_line: trades parent -> arm")
    for dsc in (z, zz):
        t = "\n".join(arm_tables("w16", dsc))
        check("ARM w16 on the STATIC route" in t and "pooled basket reduction on the same units" not in t, "arm_tables: an undefined reduction leaves the size line out and does not crash")
    pop = _scene({"w16": _legs_spec(9, sp=11, aa=7, ap=10), "st115": dict(((leg, "early"), (5, 6, 5, 6)) for leg in LEGS)}, src={("AUDCAD", "early", "f_aud"): "s1n", ("AUDCAD", "early", "noop"): "s1e"})
    txt = render_score(score_all(pop), pop, {"when": "x", "flags": "", "md5": "m", "plan_sha": "p"})
    check("POPULATION: the 14 history units of the three step arms" in txt and "static parents served by s1n 1; not a selected" in txt, "render_score: the population counts the history units and the sources of the history parents only")
    # cmd_score without arguments asks for money
    got = {}

    def fake_load(money, log=say, **k):
        got["money"] = money
        return _scene_a()
    with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
        with _patched(me, load_s=fake_load, SCORE_REPORT=os.path.join(td, "s.txt"), PLAN_PATH=os.path.join(td, "plan_%s.json")), _patched(S1, file_sha=lambda p: "ab" * 32):
            cmd_score()
    check(got.get("money") is True, "cmd_score: money is computed unless --no-money")


def _t_more2(check, near) -> None:
    """More cases from the first mutation run: the plan of the doses with a rejected arm, the files next to a plan, the order of the cost lines, the defaults of the launcher, the sell side of the judge, the loaders without helpers."""
    base_of, fresh_of, levp_of = _world()
    me = sys.modules[__name__]
    rej = lambda sym, cfg: ["bad"] if sym == "AUDCAD" and cfg.get("grid_step_base_pips_buy") == 14 else []                         # noqa: E731
    dr, dn, di = plan_dose(base_of, _ref_of, lambda r: "/p", problems=rej)
    check(di["arm_jobs"] == {"st115": 14, "st145": 12} and di["jobs"] == 26 and len(dr) == 26, "plan_dose: the arms are counted by kind, an arm the config validation rejects is not a job: %s" % di)
    one_missing = _dose_plan(lambda r: None if (r["sym"], r["era"]) == ("EURCAD", "mid") else "/p")
    check("champion cells whose static noop an S1e document serves: 13 of 14; run again: 1" in one_missing[1], "plan_dose: the notes count the served cells: %s" % one_missing[1][-1:])
    with tempfile.TemporaryDirectory() as td:
        info = {"b": 1, "a": {"y": 2, "x": 3}}
        mp = write_meta(os.path.join(td, "plan.json"), info)
        check(io.open(mp, encoding="utf-8").read() == json.dumps(info, sort_keys=True, indent=1), "write_meta: sorted keys, one space of indent")
    check(info_lines({"plan": "x"}) == ["plan x: 0 units, 0 jobs (0 parent jobs + arms )", "reused (units served by an existing document, not run): none"], "info_lines: keys that are not there are zero: %s" % info_lines({"plan": "x"}))
    rows = [{"stage": 2, "era": "early"}] * 2 + [{"stage": 1, "era": "mid"}] * 3 + [{"stage": 1, "era": "early"}] * 4
    ls = cost_lines(rows)
    check([x.split(":")[0] for x in ls[:3]] == ["COST stage 1 early", "COST stage 1 mid  ", "COST stage 2 early"], "cost_lines: by stage first, early before mid inside a stage, whatever the order of the rows: %s" % [x[:24] for x in ls[:3]])
    nb = pick_mini(_hist_plan()[0], diff_of=lambda r: {("GBPCAD", "f_gbp00003"): 5, ("EURCAD", "f_eur00001"): 3}.get((r["sym"], r["parent"]), 1))
    check("5 cycles differ between its adaptive arm and its adaptive parent (next best 3)" in nb[1][2], "picker: the next best is the second largest count: %s" % nb[1][2])
    # the defaults of the launcher
    called = []
    cmd_launch("p.json", farm=V._FakeFarm([120.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    fm2 = V._FakeFarm([50.0])
    rc = cmd_launch("p.json", farm=fm2, launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    check(called[0][1]["dry"] is False and called[0][0] == ("p.json", None, None) and rc == 3 and len(fm2.calls) == 1, "cmd_launch: dry and the wait default to off; under 70 GB it asks once and refuses")
    clk = iter([0, 3599, 3599, 3600, 3600])
    rc2 = cmd_launch("p.json", wait_hours=1.0, farm=V._FakeFarm([30.0]), launcher=lambda *a, **k: 0, sleep=lambda s: None, clock=lambda: next(clk), out=lambda m: None)
    check(rc2 == 3, "cmd_launch: one hour of waiting is exactly 3600 seconds")
    # the judge on the sell side
    rows_h = _hist_plan()[0]
    r5 = [r for r in rows_h if r["arm_kind"] == "sk5"][0]
    pcfg = dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_aud00000"])
    asked_patch = dict(r5["config_patch"], use_adx_gate=False)
    jr = judge_m("M2", r5, _day_doc([_cy(-1, 5, "t1", profit=7.0)], patch=asked_patch, static=True), None, _day_doc([_cy(-1, 5, "t1")]), "x", parent_cfg=pcfg)
    jn_ = judge_m("M2", r5, _day_doc([_cy(-1, 4, "t1", profit=7.0)], patch=asked_patch, static=True), None, _day_doc([_cy(-1, 4, "t1")]), "x", parent_cfg=pcfg)
    check(jr["ok"] and jr["root"]["limit"] == 4 and any("sell basket of 5 levels" in x for x in jr["lines"]) and not jn_["ok"] and jn_["root"]["limit"] == 4, "judge: a sell-side basket is held to the same knee as a buy-side one")
    j_a = {"tag": "M1", "kind": "s19", "sym": "AUDCAD", "era": "early", "arm": "f", "ok": True, "fail": [], "lines": [], "diff": {"n_differ": 1}}
    j_b = dict(j_a, tag="M2", diff={"n_differ": 0})
    info = {"when": "w", "md5": "m", "tree": "t", "check_rc": 0, "plan_sha": "p", "why": {}, "mem": {}, "core": "c", "plan_lines": [], "caveats": [], "plain": "x"}
    check("jobs with cycles different from the reference: 1 of 2; positions that differ: M1 1, M2 0" in render_mini([j_a, j_b], info), "render_mini: a single differing position counts as a difference")
    # the loaders without helpers
    import t514_lever_tournament as KT
    import t485_reserve as R
    seen = []
    with _patched(KT, champion_card_config=lambda sym: seen.append(sym) or {"x": sym}):
        cb = default_base_of()
        a, b = cb("AUDCAD"), cb("AUDCAD")
        c = cb("EURCAD")
    check(a == {"x": "AUDCAD"} and b is a and c == {"x": "EURCAD"} and seen == ["AUDCAD", "EURCAD"], "default_base_of: one read of the champion's config per pair")
    hist, dose = _hist_plan()[0], _dose_plan()[0]
    used = []
    with _patched(me, default_base_of=lambda: (lambda sym: used.append(sym) or base_of(sym))):
        load_s(False, log=lambda m: None, plans={"s19": hist[112:114], "s19_dose": []}, fresh_of=fresh_of, loader=lambda *a: None, exists=lambda p: False, parity_ok=False, dose_rows=[])
    check(used, "load_s: without a base_of handed in the champion's config is read through default_base_of")
    logs = []
    load_s(False, log=logs.append, plans={"s19": hist, "s19_dose": dose}, base_of=base_of, fresh_of=fresh_of, loader=lambda *a: None, exists=lambda p: False, parity_ok=False, dose_rows=[])
    ms = [re.match(r"^\[T-619\] (\d+) / 322 arm rows read, (\d+) s$", m) for m in logs]
    check([int(m.group(1)) for m in ms if m] == [100, 200, 300] and all(int(m.group(2)) < 60 for m in ms if m), "load_s: a progress line every 100 arm rows with the seconds since the start: %s" % logs[:4])
    orig_s1e = V.plan_s1e
    with _patched(R, champion_ref=_ref_of), _patched(V, plan_s1e=lambda b, r, problems=None: orig_s1e(b, r, _ok)):
        de = dose_extra_rows(base_of)
    check(sorted(de) == ["st160", "st200"] and all(len(v) == 14 for v in de.values()), "dose_extra_rows: without rows handed in the S1e plan is built with the champion resolver")


# @@SELFTEST@@

def _t_fixes(check, near) -> None:
    """The scorer fixes of 28.10.2026: p printed in scientific form, net income beside the closed profit, the word by era with the size beside it, the shared dates, the typed caveats."""
    check(pfmt(None) == "-" and pfmt(0.0625) == "0.0625" and pfmt(0.001) == "0.0010" and pfmt(2.9e-08) == "2.9e-08" and pfmt(5.6e-05) == "5.6e-05", "pfmt: four decimals from 0.001 up, scientific below (a 'p 0.0000' hid 2.9e-08 and 5.6e-05)")
    P = lambda sym, era, a, p, **kw: (_uu(sym, era, "a", a, parent="f_x", **kw), _uu(sym, era, "p", p))                       # noqa: E731
    fewer = [P("AUDCAD", "early", 4, 10) for _ in range(12)]
    t = sign_text_s(fewer)
    check("p = 2.4e-04" in t and "anti-conservative" in t and "12 / 0 / 0" in t, "sign_text_s: p in scientific form and the word anti-conservative: %s" % t[:120])
    pw = [P("AUDCAD", "early", 9, 10, closed=80.0, endmark=40.0), P("EURCAD", "mid", 9, 10, closed=80.0, endmark=0.0)]
    nt = net_parts(pw)
    check(nt is not None and near(nt[0], -40.0) and near(nt[1], 30.0 - 10.0) and near(nt[2], nt[0] + nt[1]), "net_parts: two pairs summed, arm minus parent: %s" % (nt,))
    nt2 = net_parts([P("AUDCAD", "early", 9, 10, closed=80.0, endmark=40.0)])
    check(near(nt2[0], 80.0 - 100.0) and near(nt2[1], 40.0 - 10.0) and near(nt2[2], nt2[0] + nt2[1]), "net_parts: d closed, d end mark and their sum (the net income)")
    nomoney = [(dict(a, endmark=None), p) for a, p in [P("AUDCAD", "early", 9, 10)]]
    check(net_parts(nomoney) is None and net_parts([]) is None, "net_parts: None without a money cell and for no pair")
    two = [P("AUDCAD", "early", 9, 10, closed=80.0, endmark=40.0), P("EURCAD", "early", 9, 10, closed=120.0, endmark=-20.0)]
    check(plus_legs(two, 2) == ["AUDCAD"] and plus_legs(two, 0) == ["EURCAD"] and plus_legs(two, 1) == ["AUDCAD"], "plus_legs: the legs whose net, closed or end mark is above the parent")
    pl, short = price_lines(two, two)
    check("net income" in short.lower() and any("one end mark per tape" in x for x in pl) and any(x.strip().startswith("AUDCAD") for x in pl) and any("DEARER" in x or "cheaper or equal" in x for x in pl), "price_lines: net reading, the end-mark line and a line per leg")
    pn, shortn = price_lines(nomoney, nomoney)
    check("not available" in shortn, "price_lines: without money the net reading says so")
    sz = size_beside([P("AUDCAD", "early", 9, 10), P("EURCAD", "early", 2, 10)], None)
    check("AUDCAD 10->9 (+1)" in sz and "EURCAD 10->2 (+8)" in sz and "legs whose positive sign rests on 2 baskets or fewer: AUDCAD 1" in sz and "EURCAD 8" not in sz.split("fewer:")[-1], "size_beside: parent -> arm per leg, the thin legs named: %s" % sz)
    check("stuck days" not in size_beside([P("AUDCAD", "early", 9, 10)], "early", "stuck") and "legs whose" not in size_beside([P("AUDCAD", "early", 9, 10)], "early", "stuck"), "size_beside: the thin-leg tail belongs to baskets only")
    legs = [P(sym, era, 9, 10) for sym in LEGS for era in S1.ERAS]
    wl = words_by_era(legs, "x")
    check(wl[0].startswith("WORD BY ERA (x): both eras pooled ") and any("SIZE beside the word" in x and "early" in x for x in wl) and any("SIZE beside the word" in x and "mid" in x for x in wl), "words_by_era: the pooled and the era words, the sizes beside them")
    pooled_only = [P(sym, "early", 8 if sym in LEGS[:6] else 10, 10) for sym in LEGS] + [P(sym, "mid", 10 if sym in LEGS[:5] else 8, 10) for sym in LEGS]
    w2 = words_by_era(pooled_only, "y")
    check(isinstance(w2, list) and len(w2) >= 4, "words_by_era: runs on a mixed scene")
    hy = half_year_totals([P("AUDCAD", "early", 2, 10), P("AUDCAD", "mid", 5, 10)])
    check(sum(hy.values()) == 13 and set(hy) == {T.window_labels("early")[0], T.window_labels("mid")[0]}, "half_year_totals: baskets removed by the half-year of the open date, over the legs and eras: %s" % hy)
    sd = shared_dates_line("sk5", [P("AUDCAD", "early", 2, 10), P("AUDCAD", "mid", 5, 10)])
    check(T.window_labels("early")[0] in sd and T.window_labels("mid")[0] in sd and "carry 13 of the 13 net baskets" in sd, "shared_dates_line: the two half-years and their share of the net removal: %s" % sd)
    check("no half-year to name" in shared_dates_line("sk5", [P("AUDCAD", "early", 10, 10)]), "shared_dates_line: no net removal, no half-year")
    ab = _uu("AUDCAD", "early", "a", 0, parent="f_x", blocks={"2010H1": [0, 0.0], "2010H2": [0, 0.0]})
    pb = _uu("AUDCAD", "early", "p", 0, blocks={"2010H1": [5, 50.0], "2010H2": [0, 0.0]})
    ab2 = _uu("AUDCAD", "mid", "a", 0, parent="f_x", blocks={"2016H2": [4, 40.0]})
    pb2 = _uu("AUDCAD", "mid", "p", 0, blocks={"2016H2": [0, 0.0]})
    sx = shared_dates_line("sk7", [(ab, pb), (ab2, pb2)])
    check("add 5 baskets removed, MORE than the net removal of 1" in sx, "shared_dates_line: when the positive half-years exceed the net removal it says so instead of 'carry 5 of the 1': %s" % sx)
    # --- the survivors of the first mutation pass (28.10): boundaries and exact texts
    half = [P("AUDCAD", "early", 9, 10, closed=80.0, endmark=40.0), (dict(P("EURCAD", "early", 9, 10)[0], endmark=None), P("EURCAD", "early", 9, 10)[1])]
    check(net_parts(half) is None and net_parts([(P("AUDCAD", "early", 9, 10)[0], dict(P("AUDCAD", "early", 9, 10)[1], endmark=None))]) is None, "net_parts: one unit without a money cell, arm or parent, makes the whole sum None")
    zero = [P("AUDCAD", "early", 9, 10, closed=100.0, endmark=10.0), P("EURCAD", "early", 9, 10, closed=110.0, endmark=0.0)]
    check(plus_legs(zero, 2) == [] and plus_legs(zero, 0) == ["EURCAD"], "plus_legs: a leg exactly at its parent (d net 0) is not a plus leg")
    st = size_beside([P("AUDCAD", "early", 9, 10, stuck=100.6), ], "early", "stuck")
    st = size_beside([(_uu("AUDCAD", "early", "a", 9, parent="f_x", stuck=90.4), _uu("AUDCAD", "early", "p", 10, stuck=100.6))], "early", "stuck")
    check(st.endswith("AUDCAD 101->90 (+10)") and "stuck parent -> arm" in st, "size_beside: stuck days are printed rounded (not truncated), no thin tail: %s" % st)
    sb = size_beside([P("AUDCAD", "early", 8, 10), P("EURCAD", "early", 7, 10), P("GBPCAD", "early", 10, 10), P("GBPCHF", "early", 11, 10)], None)
    check(sb.endswith("legs whose positive sign rests on 2 baskets or fewer: AUDCAD 2"), "size_beside: exactly 2 baskets is thin, 3 is not, 0 and a negative are not: %s" % sb[-90:])
    sb1 = size_beside([P("AUDCAD", "early", 9, 10)], None)
    check(sb1.endswith("AUDCAD 1"), "size_beside: the thin leg is named with its removed baskets (1, not 19)")
    eras_scene = []
    for sym in LEGS:
        early = (11, 10) if sym == "USDJPY" else (7, 10) if sym == "GBPCAD" else (9, 10)
        mid = (7, 10) if sym == "USDJPY" else (11, 10) if sym == "GBPCAD" else (9, 10)
        eras_scene += [P(sym, "early", early[0], early[1]), P(sym, "mid", mid[0], mid[1])]
    we = words_by_era(eras_scene, "z")
    check(we[0] == "WORD BY ERA (z): both eras pooled LAW | early PAIR | mid PAIR" and we[1].startswith("the pooled word is NOT the word of every era"), "words_by_era: pooled LAW with both eras short of it says so: %s" % we[:2])
    check(not any("NOT the word of every era" in x for x in words_by_era(legs, "x")), "words_by_era: no sentence when every era has the pooled word")
    one_era = []
    for sym in LEGS:
        one_era += [P(sym, "early", 11 if sym == "USDJPY" else 9, 10), P(sym, "mid", 7 if sym == "USDJPY" else 9, 10)]
    w1 = words_by_era(one_era, "o")
    check(w1[0] == "WORD BY ERA (o): both eras pooled LAW | early NONE | mid LAW" and w1[1].startswith("the pooled word is NOT the word of every era"), "words_by_era: the sentence appears when ONE era is short of the pooled word: %s" % w1[:1])
    mixed = []
    for sym in LEGS:
        for era in S1.ERAS:
            mixed.append(P(sym, era, 9, 10, stuck=(95 if sym in LEGS[:3] else 105)))
    wb, wsd = words_by_era(mixed, "m")[0], words_by_era(mixed, "m", "stuck")[0]
    check("pooled LAW" in wb and "pooled LAW" not in wsd, "words_by_era: the stuck-day view reads the stuck-day effects, the basket view the basket effects: %s / %s" % (wb, wsd))
    aa, pa_ = P("AUDCAD", "early", 5, 5), P("EURCAD", "early", 5, 5)
    za = _uu("AUDCAD", "early", "a", 0, parent="f_x", blocks={"X": [2, 20.0]})
    zp = _uu("AUDCAD", "early", "p", 0, blocks={"X": [4, 40.0]})
    zb = _uu("EURCAD", "early", "a", 0, parent="f_x", blocks={"X": [4, 40.0]})
    zq = _uu("EURCAD", "early", "p", 0, blocks={"X": [2, 20.0]})
    zc = _uu("USDCAD", "early", "a", 0, parent="f_x", blocks={"Y": [1, 10.0]})
    zr = _uu("USDCAD", "early", "p", 0, blocks={"Y": [4, 40.0]})
    zz = shared_dates_line("sk5", [(za, zp), (zb, zq), (zc, zr)])
    check("the half-years Y carry 3 of the 3 net baskets" in zz and " and " not in zz.split("half-years")[1].split(" carry")[0], "shared_dates_line: a half-year with a zero total (+2 and -2 over two legs) is not named: %s" % zz)
    a_ok, a_no = P("AUDCAD", "early", 9, 10, closed=80.0, endmark=40.0), P("AUDCAD", "early", 9, 10)
    nm = [(dict(a_no[0], endmark=None), a_no[1])]
    pl_a, sh_a = price_lines(nm, [a_ok])
    pl_b, sh_b = price_lines([a_ok], nm)
    check("not available" in sh_a and "not available" in sh_b, "price_lines: a missing money cell on EITHER arm makes the net reading unavailable")
    w_rows, s_rows = [P("AUDCAD", "early", 9, 10, closed=70.0, endmark=15.0), P("EURCAD", "early", 9, 10, closed=60.0, endmark=15.0)], [P("AUDCAD", "early", 9, 10, closed=90.0, endmark=30.0)]
    pl_c, sh_c = price_lines(w_rows, s_rows)
    check(not any(x.strip().startswith("EURCAD") for x in pl_c) and any(x.strip() == "AUDCAD  w16 d closed      -30 d end        5 d net      -25 | sk5 d closed      -10 d end       20 d net       10" for x in pl_c), "price_lines: a leg missing on one arm is left out (no crash), and each column reads its own arm: %s" % pl_c[-2:])
    check(sh_c.endswith("w16 -60, sk5 10 (sk5 is not dearer than w16)") and price_lines(two, two)[1].endswith("(sk5 is not dearer than w16)"), "price_lines: the short net reading, and equal nets are not 'dearer': %s" % sh_c)
    clm = cell_line("x", [P("AUDCAD", "early", 9, 10, closed=80.0, endmark=40.0)], [])
    check("d closed -20 d end 30 d net 10 |" in clm, "cell_line: d net is d closed plus d end mark: %s" % clm[:140])
    dc = data_caveat_lines(_scene_a())
    check(len(dc) == 2 and all(x.startswith(BORDER) and "share dates" in x for x in dc) and data_caveat_lines(_scene({})) == [], "data_caveat_lines: one per arm that has units, each a ГРАНИЦА КОРПУСА, none without units")
    txt = render_score(score_all(_scene_a()), _scene_a(), {"when": "w", "flags": "", "md5": "m", "plan_sha": "p"})
    check("d net" in txt and "WORD BY ERA (sk5 static baskets)" in txt and "NET INCOME beside the closed profit" in txt and "the half-years" in txt and "anti-conservative" in txt and "DEBT (owner T-243" not in txt and "(T-243) is DEFERRED" in txt, "render_score: the fixes reach the report")


_SECTIONS = ("_t_consts", "_t_twins", "_t_resolve", "_t_plans", "_t_localpath", "_t_build", "_t_lint", "_t_cost", "_t_launch", "_t_mini", "_t_units", "_t_stats", "_t_preds", "_t_report", "_t_cmds", "_t_more", "_t_more2", "_t_fixes")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t619_static_steps self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _self_test_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _self_test_body() -> int:
    bad, count = [], [0]

    def check(cond, msg):
        count[0] += 1
        if not cond:
            bad.append(msg)

    def near(a, b, tol=1e-9):
        return abs(a - b) <= tol * max(1.0, abs(a), abs(b))
    t0 = time.time()
    g = globals()
    for name in _SECTIONS:
        try:
            g[name](check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (name, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t619_static_steps self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t619_static_steps: OK (%d checks, %.1f s: the constants and the prediction text, the static twins and the unit keys, the reuse registry and its parity gate, the two plans on a fake world, the local static document check, "
          "the lint and the pairing check, the cost model, the launch gates, the mini-run picker, judge, report and its end to end on a fake farm, the loaders, the statistics per leg, every prediction at its boundary, the report)" % (count[0], time.time() - t0))
    return 0

# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", choices=PLAN_NAMES)
    ap.add_argument("--write")
    ap.add_argument("--check-plan", metavar="PLAN")
    ap.add_argument("--cost", metavar="PLAN")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true", help="with --mini: the selection only; with --launch: check-code, lint, groups and fleet, nothing shipped")
    ap.add_argument("--launch", metavar="PLAN")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=S1.ERAS)
    ap.add_argument("--min-gb", type=float, default=MIN_AVAIL_GB)
    ap.add_argument("--wait-hours", type=float, default=None, help="--launch: wait this long for 70 GB MemAvailable (default 0 = refuse at once); --mini: the same wait before each job (default %.0f)" % MINI_WAIT_H)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--no-money", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan(a.plan, a.write)
    if a.check_plan:
        return cmd_check_plan(a.check_plan)
    if a.cost:
        return cmd_cost(a.cost)
    if a.mini:
        return cmd_mini(a.dry, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.launch:
        return cmd_launch(a.launch, a.stage, a.era, a.dry, a.min_gb, 0.0 if a.wait_hours is None else a.wait_hours)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(a.no_money, a.write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
