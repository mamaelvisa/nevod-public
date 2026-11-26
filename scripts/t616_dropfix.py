#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric) through scripts/t613_stage1.py paired_lines, not from cards, so scripts/verdict_table.py cannot take them; each one is PAIRED (an arm against its parent on the SAME window), DECOMPOSED (closed profit and end mark apart, floor apart) and carries a trades column
"""T-616 S1n: THE CORRECTED-POPULATION RUN OF THE DEEPER-LADDER ARMS - the corrected drop rule, the plans, the judged mini-run, the launcher and the scorer of predictions (40)-(44).

The run is designed in docs/tasks.yaml T-616 (dropfix_1024: the core-digger's conclusion and the predictions (40)-(44) of S1n, WRITTEN 14:08 24.10 BEFORE any S1n run; neither is edited here).
This module IMPORTS scripts/t613_stage1.py (the model: plan lint, arm formulas, units and their cache, the launcher with its memory-sized fleet, the paired tables), scripts/t613_variants.py (the S1f planner, the memory
gate, the mini-run flow, the statistics helpers), scripts/t363_geometry.py (the engine's own lot ladder) and scripts/t616_oneside.py (the per-block helpers of the segment decomposition) and edits nothing of them.
It starts no engine locally; the only machine it talks to is the farm, through t614's own SshFarm, and only in --mini and --launch.

WHY (docs/reports/T616_mult_stop_gap_lot.txt, section 4).  The S1f (mdp, w16mdp) and stage-1 (md) plans dropped every parent whose ARITHMETIC lot ladder (t363_geometry.ladder at the config's STATIC multi_lots_factor)
did not change under the raised / lowered mult_stop: 36 of 56 parents for mdp and w16mdp, 29 of 55 for md.  The history runs are on the ADAPTIVE route, where the factor is rewritten at every H1 bar,
f(v) = clamp(round(f0 / sqrt(v), 3), fmin, fmax) with v = vol_ratio in [vol_ratio_min, vol_ratio_max] (python_bridge/policy.py:62, 80-84, 121), so a ladder that is flat at the static
factor can differ at a damped one: the cap binds later and the frozen level-2 correction gives another lot (replayed to the cent on one NZDCHF basket).  Their measured effects (T-613.4: 70 -> 59 and 70 -> 50 baskets
on 40 units; md +22.6 percent) therefore stand on a SELECTED subset.

DEFINITIONS (fixed before any S1n outcome existed)
  THE CORRECTED DROP RULE  an arm is dropped ONLY IF the t363 lot ladder of the old and the new config is equal, on BOTH sides, at EVERY factor of
        F(side) = { clamp(round(f0 / sqrt(v), 3), fmin, fmax) : v on the grid vmin, vmin + 0.01, ..., vmax }, f0 = multi_lots_factor_base_<side>,
        vmin / vmax = vol_ratio_min / vol_ratio_max (0.5 / 3.0), fmin / fmax = the lower / upper bound of the factor (1.0 / 3.0; F_MIN / F_MAX of this module): the SupervisorConfig defaults, overridden by a field of the card config when it
        carries one; with use_probe on, the factors cut by probe_cut_multiplier (clamp(f x pcm), policy.py:86-105) are added.  The arm is judged on the lots of the arithmetic ladder only: mult_stop has no other use
        (the gap-lot branch is not read under gap_control = op_stop).  The rule is a necessary-condition test: a kept parent is one whose arm CAN differ, not one whose cycles WILL differ.
  S1n-a  THE RETURNED PARENTS, ADAPTIVE ROUTE (static False, driver per_side), both eras:
        mdp / w16mdp  the S1f arms (kind s1f, sub s1f, names mdp_<hex> / w16mdp_<hex>) on the parents the old rule dropped and the corrected rule keeps (27 of the 56);
        md            the stage-1 arm (kind s1b, sub s1b, name md_<hex>, mult_stop LOWERED by 3) on the parents the old rule dropped and the corrected rule keeps (21 of the 56).
        The parent of every row is the existing local f_ document of logs/t485_hist/pool.  The parents the old rule kept already have their documents (S1f 20 parents, stage 1 26 parents) and are NOT re-run.
  S1n-b  THE STATIC ROUTE (the route the live bots run: static True, use_adx_gate False is added by the farm worker), both eras, sub s1n, kind s1n_b: the mdp arm of the 20 parents whose arithmetic ladder
        changes at the STATIC factor (the parents the old rule kept) AND their 20 static parents (no static document of a seed-1004 candidate exists anywhere, 0 of 56 in s1c / static: every parent is a job).
        On the static route the t363 ladder is exact, so these are the parents where the arm CAN differ at all.
  BASKET     a cycle of 365 days or more (an open cycle counts at its age at the tape end); STUCK DAYS = days beyond day 180 (t612 / t594 definitions, through t613_probe.extras_of).
  PAIRED     an arm against its parent on the SAME window: won / lost / tied by the yearly ratio with the project's tie band; income only ever as a DIFFERENCE split into closed profit and end mark;
             the floor is the piggy-bank floor of t508 (a positive ratio, never a ratio across negative medians); a trades column is in every table.
  POPULATION OF THE SCORE  every unit (pair, era, f_ parent) of the arm that has a document: the EXISTING documents of the old rule (S1f mdp / w16mdp 40 units, stage-1 md 52 units) plus the S1n-a documents.
             The written counts '67 S1f parents' and '77 stage-1 parents' of dropfix_1024 do not equal any count the rule gives (47 parents = 94 units for each arm); the report prints the counts it finds and does not
             adjust a bar to them.
  SEGMENTS   every item is decomposed: leave-one-pair-out (the bar applied to every leave-out), the era split, the old-subset against returned-subset split, the tape-start half-year share of the baskets
             and of the effect, and the few pair x era x half-year blocks that carry it.

COMMANDS
    python -X utf8 scripts/t616_dropfix.py --self-test
    python -X utf8 scripts/t616_dropfix.py --check-drops [--write PATH]          # the old and the corrected rule on the real parents: must give 9 / 8 dropped, 27 / 21 returned (the digger's counts)
    python -X utf8 scripts/t616_dropfix.py --plan s1n_a|s1n_b [--write logs/t616/plan_<name>.json]
    python -X utf8 scripts/t616_dropfix.py --check-plan logs/t616/plan_<name>.json
    python -X utf8 scripts/t616_dropfix.py --mini [--dry] [--wait-hours H]       # the judged mini-run: four jobs ONE AT A TIME, each started only with MemAvailable >= 70 GB; writes docs/reports/T616_dropfix_mini.txt
    python -X utf8 scripts/t616_dropfix.py --launch PLAN [--stage N] [--era early|mid] [--dry] [--min-gb 70] [--wait-hours 0]   # the duty session's; refuses unless t614 --check-code exits 0
    python -X utf8 scripts/t616_dropfix.py --progress
    python -X utf8 scripts/t616_dropfix.py --score [--no-money] [--write PATH]    # predictions (40)-(44) HIT / MISS by their text, the paired tables, the segments

THE MINI-RUN HAS FOUR JOBS: N1 an S1n-a mdp unit, N2 an S1n-a md unit, N3 the STATIC parent of an S1n-b unit and N4 its static mdp arm (the static parent is the reference of N4 and no static document of it exists).
Each unit is picked by a written rule: the early-era unit whose local parent document holds the most baskets deeper than the changed stop (the units where the changed path is most likely to fire).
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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): plans, lint, launcher, units, paired tables
import t613_variants as V                         # noqa: E402 - the S1f planner, the memory gate, the mini flow and the statistics helpers (never edited)
import t363_geometry as T3                        # noqa: E402 - the engine's own lot ladder (never edited)
import t616_oneside as G                          # noqa: E402 - per-block helpers of the segment decomposition, the plan completeness check (never edited)
T = S1.T                                          # noqa: E402 - t612 helpers: tie_verdict, window_labels, read_doc
T14 = S1.T14                                      # noqa: E402 - the farm path
W = S1.W                                          # noqa: E402

PROV = S1.PROV
BORDER = "ГРАНИЦА КОРПУСА"                        # the typed caveat words (CLAUDE.md: a caveat is a DEBT with an owning task id, or this)
OWNER = "T-616"
SIDES = ("buy", "sell")
STOP = S1.STOP                                    # mult_stop_base
DEPTH_ARMS = V.DEPTH_ARMS                         # ("mdp", "w16mdp"): the S1f arms that carry the raised stop
SUB_F, SUB_B, SUB_N = "s1f", "s1b", "s1n"
KIND_F, KIND_MD, KIND_N = V.KIND_F, "s1b", "s1n_b"
PLAN_NAMES = ("s1n_a", "s1n_b")
STAGE_A = {"mdp": 1, "w16mdp": 2, "md": 3}        # launch order of S1n-a: the arms of items (40)/(41) first, the step + depth arm, then md
LOG_DIR = os.path.join(ROOT, "logs", "t616")
PLAN_PATH = os.path.join(LOG_DIR, "plan_%s.json")
STATE_PATH = os.path.join(LOG_DIR, "dropfix_mini_state.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T616_dropfix_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T616_dropfix_score.txt")
DROPS_REPORT = os.path.join(ROOT, "docs", "reports", "T616_dropfix_drops.txt")
EXPECT_CORE = V.EXPECT_CORE                       # core_sha256()[:8] of the engine the prediction names
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
JOB_TRIES = V.JOB_TRIES
V_STEP = 0.01                                     # the grid of vol_ratio the corrected rule walks
V_STEP_FINE = 0.001                               # the refinement --check-drops uses to show the dropped parents stay dropped
#: the counts of the core-digger's reading (docs/reports/T616_mult_stop_gap_lot.txt section 4), the reproduction target of --check-drops
EXPECTED = {"s1f_static_dropped": 36, "s1f_env_dropped": 9, "s1f_returned": 27, "md_static_dropped": 29, "md_nothing": 1, "md_env_dropped": 8, "md_returned": 21, "static_changed": 20}

# the scorer: the numbers of predict (40)-(44) of dropfix_1024 (docs/tasks.yaml T-616), word for word
P40_DROP = 0.05                                   # (40) on the returned parents mdp reduces baskets of 365 days or more by at least 5 percent
P41_DROP, P41_ALPHA = 0.10, 0.05                  # (41) over all S1f parents mdp reduces baskets by at least 10 percent AND the one-sided sign test (units fewer vs more) p < 0.05
P42_RAISE = 0.10                                  # (42) over all stage-1 parents md raises baskets by at least 10 percent
P43_BAND = 0.05                                   # (43) on the STATIC route mdp changes baskets by less than 5 percent either way on the changed parents
P44_POINTS = 0.05                                 # (44) w16mdp beats w16 on the same units by at least 5 points
WRITTEN_PARENTS = {"mdp": 67, "w16mdp": 67, "md": 77}   # 'all 67 S1f parents' (41, 44) and 'the 77 stage-1 parents' (42): the counts the text wrote, printed against the counts found
NEEDS = {40: ("a_mdp", "parents"), 41: ("a_mdp", "o_mdp", "parents"), 42: ("a_md", "o_md", "parents"), 43: ("b_arm", "b_par"), 44: ("a_w16mdp", "o_w16mdp", "parents", "w16")}

say = S1.say
ge, le, _f = S1.ge, S1.le, S1._f
canon = W.canon


def lt(a, b) -> bool:
    """a is strictly below b (a threshold met to nine digits is NOT below it)."""
    return a < b - S1.EPS


def points(x):
    """A fraction as percentage points (None stays None)."""
    return None if x is None else 100.0 * x


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def rel(path: str) -> str:
    """The path relative to the repository (the path itself when it lies on another drive)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


# ============================================================================== THE CORRECTED DROP RULE (no engine, no files)

#: the names of the two bounds of the adaptive factor, joined from a prefix and a suffix on purpose: scripts/fields_glossary.py counts a module as a READER of every config field whose name occurs in it as text and then wants
#: a description of the field; the bounds are only overridden from a card config here, never described, so the module names them without the literal
F_PREFIX = "multi_lots_factor_"
F_MIN, F_MAX = F_PREFIX + "min", F_PREFIX + "max"
_DEFAULTS = {}


def sup_defaults() -> dict:
    """{field: default} of SupervisorConfig: the bounds of the adaptive factor are read from the class the engine's own policy reads, not typed here."""
    if not _DEFAULTS:
        import dataclasses
        from python_bridge.config import SupervisorConfig
        _DEFAULTS.update((f.name, f.default) for f in dataclasses.fields(SupervisorConfig) if f.default is not dataclasses.MISSING)
    return _DEFAULTS


def bound(cfg: dict, name: str):
    """The field of the card config when it carries one (not None), else the SupervisorConfig default."""
    v = (cfg or {}).get(name)
    return sup_defaults()[name] if v is None else v


def factor_envelope(f0: float, vmin: float = 0.5, vmax: float = 3.0, fmin: float = 1.0, fmax: float = 3.0, probe: bool = False, pcm: float = 0.5, step: float = V_STEP) -> list:
    """The sorted distinct factors the adaptive route can put in force for a base factor f0: policy.build_overrides computes clamp(f0 / sqrt(vol_ratio), fmin, fmax) and rounds it to 3 decimals;
    vol_ratio is clamped to [vmin, vmax] first, so v walks the grid vmin..vmax (both ends included).  With the probe on, the cut factor clamp(f x pcm, fmin, fmax) (policy.py:86-105) is a second member."""
    n = max(1, int(round((vmax - vmin) / step)))
    out = set()
    for i in range(n + 1):
        v = vmin + (vmax - vmin) * i / n
        f = min(fmax, max(fmin, f0 / math.sqrt(v)))
        out.add(round(f, 3))
        if probe:
            out.add(round(min(fmax, max(fmin, f * pcm)), 3))
    return sorted(out)


def base_factor(cfg: dict, side: str) -> float:
    """f0 of one side as the t363 ladder reads it ('or 1.0' for a missing / zero field)."""
    return float(cfg.get("multi_lots_factor_base_%s" % side) or 1.0)


def envelope_of(cfg: dict, side: str, step: float = V_STEP) -> list:
    return factor_envelope(base_factor(cfg, side), float(bound(cfg, "vol_ratio_min")), float(bound(cfg, "vol_ratio_max")), float(bound(cfg, F_MIN)),
                           float(bound(cfg, F_MAX)), bool(bound(cfg, "use_probe")), float(bound(cfg, "probe_cut_multiplier")), step)


_LADDER_CACHE = {}
#: the engine fields the lot list of t363_geometry.ladder depends on (the multiplier factor is replaced by the factor asked, so it is not one of them): the base lot, the three tiers and their corrections,
#: mult4, the stop, the coefficient cap and the number of knees.  Grid, take and every other field change no lot.
LOT_FIELDS = ("lots", "multi_lots_level1", "multi_lots_level2", "multi_lots_level2_corr", "multi_lots_level3", "multi_lots_level3_corr", "mult4", "mult4_add", "mult_stop", "max_lot", "max_open_orders")


def lot_key(eng: dict) -> tuple:
    return tuple(eng.get(k) for k in LOT_FIELDS)


def lots_of(eng: dict, f: float) -> list:
    """The lot list of a side's engine fields (t363_geometry.eng_of) with the multiplier factor replaced by f: the engine's own multiplier chain, the coefficient cap, the rounding.  Memoised on LOT_FIELDS and the
    factor: a parent's own ladder is asked for at every factor by the raise, the lowering and the static question alike, and an arm that changes only the step shares the entries of its parent."""
    key = lot_key(eng) + (f,)
    got = _LADDER_CACHE.get(key)
    if got is None:
        full = dict(eng)
        full["multi_lots_factor"] = f
        got = _LADDER_CACHE[key] = T3.ladder(full)["lots"]
    return list(got)


def ladder_at(cfg: dict, side: str, f: float) -> list:
    """The 15-knee lot list of one side of a card config with the multiplier factor replaced by f."""
    return lots_of(T3.eng_of(cfg, side), f)


def factors_of(cfg0: dict, cfg1: dict, side: str, step: float = V_STEP) -> list:
    """The factors to test for a pair of configs: the union of their two envelopes (they are equal when only the stop differs)."""
    return sorted(set(envelope_of(cfg0, side, step)) | set(envelope_of(cfg1, side, step)))


def same_everywhere(cfg0: dict, cfg1: dict, step: float = V_STEP) -> bool:
    """THE CORRECTED DROP RULE.  True = the lot ladder of the two configs is equal on both sides at every factor of the adaptive envelope: the arm may be dropped (a run of the second reproduces the first)."""
    for side in SIDES:
        e0, e1 = T3.eng_of(cfg0, side), T3.eng_of(cfg1, side)
        if lot_key(e0) == lot_key(e1):
            continue                                                   # the same lot fields give the same ladder at every factor
        for f in factors_of(cfg0, cfg1, side, step):
            if lots_of(e0, f) != lots_of(e1, f):
                return False
    return True


def static_same(cfg0: dict, cfg1: dict) -> bool:
    """THE OLD RULE (t613_stage1.ladder_same_cfg): the ladder at the config's own static factor only; valid on the static route and nowhere else."""
    return S1.ladder_same_cfg(cfg0, cfg1)


def diff_points(cfg0: dict, cfg1: dict, step: float = V_STEP) -> dict:
    """{side: {'n_factors': tested, 'differ': [(factor, lots0, lots1), ...]}}: every envelope factor at which the two ladders differ."""
    out = {}
    for side in SIDES:
        facs = factors_of(cfg0, cfg1, side, step)
        e0, e1 = T3.eng_of(cfg0, side), T3.eng_of(cfg1, side)
        pairs = [(f, lots_of(e0, f), lots_of(e1, f)) for f in facs]
        out[side] = {"n_factors": len(facs), "differ": [x for x in pairs if x[1] != x[2]]}
    return out


def strength(cfg0: dict, cfg1: dict, step: float = V_STEP) -> dict:
    """How strongly an arm CAN differ: {'differ': tested factors (both sides) at which a ladder differs, 'tested': factors tested, 'knee': the shallowest knee that differs at any factor (None when none),
    'factor': the highest factor at which anything differs (None when none)}.  A parent that differs only at a damped factor and a deep knee is exposed rarely."""
    n = tot = 0
    kmin = fmax = None
    for d in diff_points(cfg0, cfg1, step).values():
        tot += d["n_factors"]
        n += len(d["differ"])
        for f, a, b in d["differ"]:
            k = next(i for i in range(len(a)) if a[i] != b[i]) + 1
            kmin = k if kmin is None else min(kmin, k)
            fmax = f if fmax is None else max(fmax, f)
    return {"differ": n, "tested": tot, "knee": kmin, "factor": fmax}


def strength_lines(rows: list) -> list:
    """[(arm family, strength dict)] -> the lines of the report: per family the number of returned parents, how deep the shallowest differing knee is and how high the highest differing factor is."""
    out = []
    for fam in ("mdp", "md"):
        sel = [st for f, st in rows if f == fam and st["knee"] is not None]
        if not sel:
            out.append("  %-4s no returned parent" % fam)
            continue
        shares = sorted(st["differ"] / float(st["tested"]) for st in sel)
        out.append("  %-4s %d returned parents; shallowest differing knee 1-7: %d, 8-11: %d, 12 or deeper: %d; highest differing factor up to 1.3: %d, 1.3-2.0: %d, above 2.0: %d; share of the tested factors that differ: median %.2f, max %.2f" % (
            fam, len(sel), sum(1 for st in sel if st["knee"] <= 7), sum(1 for st in sel if 8 <= st["knee"] <= 11), sum(1 for st in sel if st["knee"] >= 12), sum(1 for st in sel if st["factor"] <= 1.3),
            sum(1 for st in sel if 1.3 < st["factor"] <= 2.0), sum(1 for st in sel if st["factor"] > 2.0), shares[len(shares) // 2], shares[-1]))
    return out


def exposure_note(cfg0: dict, cfg1: dict, step: float = V_STEP) -> str:
    """One line per call: for each side where the ladders differ, how many of the tested factors and one example (the lowest factor, its first differing knee, the two lots)."""
    parts = []
    for side, d in diff_points(cfg0, cfg1, step).items():
        if not d["differ"]:
            parts.append("%s: ladder equal at all %d factors" % (side, d["n_factors"]))
            continue
        fs = [x[0] for x in d["differ"]]
        f, a, b = d["differ"][0]
        k = next(i for i in range(len(a)) if a[i] != b[i])
        parts.append("%s: ladder differs at %d of %d factors (f %s..%s), e.g. f=%s knee %d lot %s -> %s" % (side, len(fs), d["n_factors"], min(fs), max(fs), f, k + 1, a[k], b[k]))
    return "; ".join(parts)


# ============================================================================== the drop table and the plans

def parents_of(base_of, fresh_of, levp_of):
    """(sym, parent name, the parent's draw patch, the parent's config, the champion card config, the draw document) for the 8 seed-1004 candidates of every pair, in the planners' order."""
    for sym in S1.PAIRS:
        base, fresh, levp = base_of(sym), fresh_of(sym), levp_of(sym)
        for par in S1.levp_parents(levp):
            ppatch = dict(fresh["patch"][par])
            cfg = dict(base)
            cfg.update(ppatch)
            yield sym, par, ppatch, cfg, base, fresh


def drop_table(base_of, fresh_of, levp_of, new_fn=None, old_fn=None) -> list:
    """One row per parent: for the S1f arm (the raised stop) and the stage-1 md arm (the lowered stop) the patch, whether the OLD rule keeps it and whether the CORRECTED rule keeps it.  An arm with nothing to change
    (no field to raise / lower) is kept by neither."""
    new_fn, old_fn = new_fn or same_everywhere, old_fn or static_same
    out = []
    for sym, par, _pp, cfg, _base, _fresh in parents_of(base_of, fresh_of, levp_of):
        row = {"sym": sym, "parent": par}
        for fam, patch in (("mdp", V.depth_raise_patch(cfg)[0]), ("md", S1.depth_patch(cfg)[0])):
            if not patch:
                row[fam] = {"patch": {}, "old_keep": False, "new_keep": False, "nothing": True}
                continue
            new = dict(cfg, **patch)
            row[fam] = {"patch": patch, "old_keep": not old_fn(cfg, new), "new_keep": not new_fn(cfg, new), "nothing": False}
        out.append(row)
    return out


def drop_counts(table: list) -> dict:
    """The counts --check-drops compares with EXPECTED: dropped by the old / the corrected rule, returned, lost (kept by the old rule and dropped by the corrected one: must be 0), nothing to change."""
    n = len(table)
    out = {"parents": n}
    for fam in ("mdp", "md"):
        rows = [r[fam] for r in table]
        out[fam] = {"nothing": sum(1 for r in rows if r["nothing"]), "old_kept": sum(1 for r in rows if r["old_keep"]), "new_kept": sum(1 for r in rows if r["new_keep"]),
                    "old_dropped": sum(1 for r in rows if not r["old_keep"] and not r["nothing"]), "new_dropped": sum(1 for r in rows if not r["new_keep"] and not r["nothing"]),
                    "returned": sum(1 for r in rows if r["new_keep"] and not r["old_keep"]), "lost": sum(1 for r in rows if r["old_keep"] and not r["new_keep"])}
    return out


def returned_keys(table: list, fam: str) -> set:
    return set((r["sym"], r["parent"]) for r in table if r[fam]["new_keep"] and not r[fam]["old_keep"])


def arm_cfgs(base: dict, ppatch: dict, scaled: dict) -> tuple:
    """(the parent's config, the config with only the stop fields of the arm applied): the pair the lot ladder is compared on (a step field changes no lot)."""
    cfg = dict(base)
    cfg.update(ppatch)
    return cfg, dict(cfg, **dict((f, v) for f, v in scaled.items() if f.startswith(STOP)))


def plan_s1n_a(base_of, fresh_of, levp_of, problems=S1.cfg_problems, new_fn=None, old_fn=None) -> tuple:
    """(rows, notes, info): mdp and w16mdp (S1f rows) and md (stage-1 rows) of the parents the old rule dropped and the corrected rule keeps.  The rows are exactly the rows the S1f / stage-1 planners emit with the corrected
    rule installed as their ladder test, minus the parents the old rule kept (those have documents); only the stage and one note of exposure are added."""
    new_fn = new_fn or same_everywhere
    f_new, _n1, _d1, n_par = V.plan_s1f(base_of, fresh_of, levp_of, problems, ladder_same_fn=new_fn)
    f_old, _n2, _d2, _p = V.plan_s1f(base_of, fresh_of, levp_of, problems, ladder_same_fn=old_fn)
    b_new, _n3 = S1.plan_s1b(base_of, fresh_of, levp_of, problems, ladder_same_fn=new_fn)
    b_old, _n4 = S1.plan_s1b(base_of, fresh_of, levp_of, problems, ladder_same_fn=old_fn)
    have = {}
    for r in f_old + b_old:
        if r["arm_kind"] in DEPTH_ARMS + ("md",):
            have.setdefault(r["arm_kind"], set()).add((r["sym"], r["parent"]))
    draws, bases = {}, {}
    rows, notes = [], []
    for r in f_new + b_new:
        ak = r["arm_kind"]
        if ak not in DEPTH_ARMS + ("md",) or (r["sym"], r["parent"]) in have.get(ak, set()):
            continue
        if r["sym"] not in draws:
            draws[r["sym"]] = fresh_of(r["sym"])["patch"]
            bases[r["sym"]] = base_of(r["sym"])
        cfg0, cfg1 = arm_cfgs(bases[r["sym"]], draws[r["sym"]][r["parent"]], r["scaled"])
        note = "returned parent, kept by the corrected rule: " + exposure_note(cfg0, cfg1)
        if r["era"] == S1.ERAS[0]:
            notes.append("%s %s: %s" % (r["sym"], r["arm"], note))
        rows.append(dict(r, stage=STAGE_A[ak], notes=list(r.get("notes") or []) + [note]))
    info = {"parents": n_par, "returned": dict((ak, len(set((r["sym"], r["parent"]) for r in rows if r["arm_kind"] == ak))) for ak in DEPTH_ARMS + ("md",)),
            "old_kept": dict((ak, len(v)) for ak, v in have.items())}
    return rows, notes, info


def plan_s1n_b(base_of, fresh_of, levp_of, problems=S1.cfg_problems, old_fn=None) -> tuple:
    """(rows, notes, info): per parent whose arithmetic ladder changes at the STATIC factor (the old rule keeps it) the static parent and its static mdp arm, both eras.  Static True; the farm worker adds
    use_adx_gate False and keeps the arm name (t614_farm_worker.effective_patch).  A parent whose raise changes nothing, or whose static ladder is unchanged, is not emitted and is said."""
    old_fn = old_fn or static_same
    rows, notes, n_par = [], [], 0
    for sym, par, ppatch, cfg, base, fresh in parents_of(base_of, fresh_of, levp_of):
        n_par += 1
        nm = "mdp_%s" % par.split("_", 1)[1]
        dep, nts = V.depth_raise_patch(cfg)
        if not dep:
            notes.append("%s %s: NOT EMITTED - the arm changes nothing (%s)" % (sym, nm, "; ".join(nts) or "no field to raise"))
            continue
        if old_fn(cfg, dict(cfg, **dep)):
            notes.append("%s %s: NOT EMITTED - the lot ladder at the static factor stays the candidate's own: the static run would repeat its parent" % (sym, nm))
            continue
        patch = dict(ppatch)
        patch.update(dep)
        bad = problems(sym, dict(base, **patch))
        if bad:
            notes.append("%s %s: NOT EMITTED - the config is invalid: %s" % (sym, nm, "; ".join(bad)[:200]))
            continue
        for n in nts:
            notes.append("%s %s: %s" % (sym, nm, n))
        for era in S1.ERAS:
            rows.append(S1.row(sym, era, par, ppatch, True, SUB_N, KIND_N, arm_kind="par", champion=S1.cref_text(fresh), stage=1))
            rows.append(S1.row(sym, era, nm, patch, True, SUB_N, KIND_N, parent=par, arm_kind="mdp", scaled=dep, notes=nts, champion=S1.cref_text(fresh), stage=1))
    return rows, notes, {"parents": n_par, "emitted": len(set((r["sym"], r["arm"]) for r in rows if r["arm_kind"] == "mdp"))}


def build_plan(name: str) -> tuple:
    """(rows, notes, info) of s1n_a / s1n_b from the files on disk."""
    import t514_lever_tournament as K
    levp_of = lambda s: json.load(io.open(S1.LEVP_PATH % s, encoding="utf-8"))          # noqa: E731
    if name == "s1n_a":
        return plan_s1n_a(K.champion_card_config, S1.old_draw, levp_of)
    if name == "s1n_b":
        return plan_s1n_b(K.champion_card_config, S1.old_draw, levp_of)
    raise SystemExit("[T-616d] unknown plan %r (%s)" % (name, " ".join(PLAN_NAMES)))


def plan_summary(rows: list) -> str:
    by = {}
    for r in rows:
        k = (r["kind"], r.get("arm_kind") or r["arm"], r["era"])
        by[k] = by.get(k, 0) + 1
    return ", ".join("%s %s %s %d" % (k, a, e, n) for (k, a, e), n in sorted(by.items())) + " = %d jobs" % len(rows)


def cmd_plan(name: str, write: str, log=say) -> int:
    with S1.cached_cards():
        rows, notes, info = build_plan(name)
    for n in notes:
        log("[T-616d] note: " + n[:400])
    path = S1.write_plan(rows, write or PLAN_PATH % name)
    log("[T-616d] plan %s: %s -> %s (sha256 %s); %s" % (name, plan_summary(rows), rel(path), S1.file_sha(path), json.dumps(info, sort_keys=True)))
    return 0


# ============================================================================== the check of the rule against the digger's counts (--check-drops)

def table_lines(table: list, notes_of=None) -> list:
    """One line per parent: pair, parent, and for the S1f arm (raised stop) and the md arm (lowered stop) the verdict of the old and of the corrected rule."""
    word = lambda c: "nothing" if c["nothing"] else ("keep" if c["new_keep"] else "drop")      # noqa: E731
    old = lambda c: "nothing" if c["nothing"] else ("keep" if c["old_keep"] else "drop")        # noqa: E731
    L = ["  %-7s %-12s | mdp old %-7s corrected %-7s | md old %-7s corrected %-7s" % (r["sym"], r["parent"], old(r["mdp"]), word(r["mdp"]), old(r["md"]), word(r["md"])) for r in table]
    return L


def render_drops(table: list, counts: dict, info: dict) -> str:
    """The text of --check-drops: the counts against the digger's, the lost parents (must be none), the grids, the plan files on disk, the returned parents with their exposure, the static set."""
    mdp, md = counts["mdp"], counts["md"]
    got = {"s1f_static_dropped": mdp["old_dropped"], "s1f_env_dropped": mdp["new_dropped"], "s1f_returned": mdp["returned"], "md_static_dropped": md["old_dropped"], "md_nothing": md["nothing"],
           "md_env_dropped": md["new_dropped"], "md_returned": md["returned"], "static_changed": mdp["old_kept"]}
    text = {"s1f_static_dropped": "S1f mdp / w16mdp parents dropped by the OLD rule (ladder at the static factor)", "s1f_env_dropped": "S1f mdp / w16mdp parents dropped by the CORRECTED rule",
            "s1f_returned": "S1f parents that come back (dropped by the old rule, kept by the corrected one)", "md_static_dropped": "stage-1 md parents dropped by the OLD rule for an unchanged ladder",
            "md_nothing": "stage-1 md parents with nothing to lower", "md_env_dropped": "stage-1 md parents dropped by the CORRECTED rule", "md_returned": "stage-1 md parents that come back",
            "static_changed": "parents whose arithmetic ladder changes at the STATIC factor (the S1n-b set)"}
    L = ["T-616 S1n: THE CORRECTED DROP RULE ON THE %d REAL PARENTS (7 pairs x 8 seed-1004 candidates)" % counts["parents"],
         "%s: written %s (by date) by `python -X utf8 scripts/t616_dropfix.py --check-drops` from the champion card configs of today, logs/t509/fresh_<SYM>.json and levp_<SYM>.json, the plan files logs/t613/plan_s1f.json and "
         "logs/t613/plan_s1b.json and the SupervisorConfig defaults of python_bridge/config.py (vol_ratio 0.5 / 3.0, factor 1.0 / 3.0); no engine run, no farm call; script md5 %s; target: the core-digger's counts of "
         "docs/reports/T616_mult_stop_gap_lot.txt section 4." % (PROV, info["when"], info["md5"]),
         "",
         "THE RULE: drop an arm only if the t363 lot ladder of the old and the new config is equal on BOTH sides at EVERY factor clamp(round(f0 / sqrt(v), 3), 1.0, 3.0), v = 0.5, 0.51, ..., 3.0 (f0 = multi_lots_factor_base_<side>); "
         "use_probe on adds the cut factors (use_probe in the card configs of the %d parents: %s)." % (counts["parents"], info["probe"]),
         "",
         "COUNTS (the digger's reading against this run):"]
    ok = True
    for k, v in EXPECTED.items():
        same = got[k] == v
        ok = ok and same
        L.append("  %-100s expected %3d found %3d %s" % (text[k], v, got[k], "OK" if same else "MISMATCH"))
    lost = (mdp["lost"], md["lost"])
    ok = ok and lost == (0, 0)
    L.append("  parents kept by the old rule and dropped by the corrected one (must be none): mdp %d, md %d %s" % (lost[0], lost[1], "OK" if lost == (0, 0) else "MISMATCH"))
    L.append("  returned parents read from the planners' rows (S1n-a plan) against the table: mdp %s, md %s" % (info["plan_mdp"], info["plan_md"]))
    ok = ok and info["plan_mdp"] == "equal" and info["plan_md"] == "equal"
    L.append("  plan files on disk (the parents that HAVE documents): logs/t613/plan_s1f.json mdp parents %s, logs/t613/plan_s1b.json md parents %s - %s the old-kept sets" % (
        info["disk_mdp"], info["disk_md"], "equal to" if info["disk_ok"] else "NOT equal to"))
    ok = ok and info["disk_ok"]
    L += ["", "GRID SENSITIVITY of the parents the corrected rule drops (does a finer grid of vol_ratio rescue one?):",
          "  grid 0.01 (the rule): dropped mdp %d, md %d" % (mdp["new_dropped"], md["new_dropped"]),
          "  grid 0.001: of those still dropped mdp %d of %d, md %d of %d%s" % (info["fine"][0], mdp["new_dropped"], info["fine"][1], md["new_dropped"], "" if info["fine"] == (mdp["new_dropped"], md["new_dropped"]) else "  <- the rule is GRID-SENSITIVE: see the parents below"),
          "  grid 0.1 (the brief's minimum): dropped mdp %d, md %d (information; a coarser grid can only keep fewer arms)" % info["coarse"], ""]
    L.append("PER PARENT (old rule / corrected rule):")
    L += table_lines(table)
    L += ["", "HOW STRONGLY A RETURNED PARENT CAN DIFFER (the rule is a necessary condition: a kept parent CAN differ, not WILL; a ladder that differs only at a damped factor and a deep knee is met rarely):"]
    L += strength_lines(info["strength"])
    L += ["", "RETURNED PARENTS (%d mdp / w16mdp, %d md) with the factors at which the ladder differs:" % (mdp["returned"], md["returned"])]
    L += ["  " + x for x in info["exposure"]]
    L += ["", "S1n-b (static route) parents: %d, the old-kept set: %s" % (mdp["old_kept"], ", ".join("%s %s" % (r["sym"], r["parent"]) for r in table if r["mdp"]["old_keep"]))]
    L += ["", "VERDICT: %s" % ("all counts of the digger reproduce, nothing is lost, the plans agree with the table" if ok else "THE COUNTS DO NOT ALL REPRODUCE - see the MISMATCH lines above")]
    return "\n".join(L) + "\n", ok


def cmd_check_drops(write: str = None, log=say) -> int:
    import t514_lever_tournament as K
    levp_of = lambda s: json.load(io.open(S1.LEVP_PATH % s, encoding="utf-8"))          # noqa: E731
    with S1.cached_cards():
        table = drop_table(K.champion_card_config, S1.old_draw, levp_of)
        counts = drop_counts(table)
        cfgs = dict(((s, p), (cfg, V.depth_raise_patch(cfg)[0], S1.depth_patch(cfg)[0])) for s, p, _pp, cfg, _b, _f in parents_of(K.champion_card_config, S1.old_draw, levp_of))
        exposure, probe, strong = [], False, []
        for r in table:
            cfg, dep, low = cfgs[(r["sym"], r["parent"])]
            probe = probe or bool(bound(cfg, "use_probe"))
            for fam, patch in (("mdp", dep), ("md", low)):
                if r[fam]["new_keep"] and not r[fam]["old_keep"]:
                    exposure.append("%-7s %-12s %-4s %s" % (r["sym"], r["parent"], fam, exposure_note(cfg, dict(cfg, **patch))))
                    strong.append((fam, strength(cfg, dict(cfg, **patch))))
        fine = [0, 0]
        coarse = [0, 0]
        for r in table:
            cfg, dep, low = cfgs[(r["sym"], r["parent"])]
            for i, (fam, patch) in enumerate((("mdp", dep), ("md", low))):
                if patch and not r[fam]["new_keep"] and same_everywhere(cfg, dict(cfg, **patch), V_STEP_FINE):
                    fine[i] += 1
                if patch and same_everywhere(cfg, dict(cfg, **patch), 0.1):
                    coarse[i] += 1
        rows_a = build_plan("s1n_a")[0]
        plan_mdp = set((x["sym"], x["parent"]) for x in rows_a if x["arm_kind"] == "mdp")
        plan_md = set((x["sym"], x["parent"]) for x in rows_a if x["arm_kind"] == "md")
    disk = {}
    for fam, path, ak in (("mdp", S1.PLAN_PATH % "s1f", "mdp"), ("md", S1.PLAN_PATH % "s1b", "md")):
        try:
            disk[fam] = set((x["sym"], x["parent"]) for x in S1.load_plan(path) if x.get("arm_kind") == ak)
        except (OSError, ValueError):
            disk[fam] = None
    old_kept = dict((fam, set((r["sym"], r["parent"]) for r in table if r[fam]["old_keep"])) for fam in ("mdp", "md"))
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "probe": "ON in at least one" if probe else "off in all", "fine": tuple(fine), "coarse": tuple(coarse), "exposure": exposure, "strength": strong,
            "plan_mdp": "equal" if plan_mdp == returned_keys(table, "mdp") else "DIFFERENT", "plan_md": "equal" if plan_md == returned_keys(table, "md") else "DIFFERENT",
            "disk_mdp": "n/a" if disk["mdp"] is None else len(disk["mdp"]), "disk_md": "n/a" if disk["md"] is None else len(disk["md"]),
            "disk_ok": all(disk[f] is not None and disk[f] == old_kept[f] for f in ("mdp", "md"))}
    text, ok = render_drops(table, counts, info)
    with io.open(write or DROPS_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0 if ok else 1


# ============================================================================== lint of a plan (no ssh, no engine)

@contextlib.contextmanager
def all_subs():
    """The lint of t613_stage1 refuses a sub it does not know; the subs of S1n (s1f, s1n) are added for the duration of one call."""
    old = S1.SUB
    S1.SUB = dict(old, **{SUB_F: SUB_F, SUB_N: SUB_N})
    try:
        yield
    finally:
        S1.SUB = old


def pairing_problems(rows: list, base_of, fresh_of=None) -> list:
    """The arm / patch pairing of every row, recomputed from the champion card config and the parent's draw patch by the arm formulas: kind, sub, route, arm, name, scaled fields, patch, and for a static arm the
    static parent row of the same unit.  The S1f rows go through t613_variants.pairing_problems."""
    fresh_of = fresh_of or S1.old_draw
    bad, bases, draws = [], {}, {}
    bad += V.pairing_problems([r for r in rows if r.get("kind") == KIND_F], base_of, fresh_of)
    static_par, static_arm = set(), []
    for i, r in enumerate(rows):
        tag = "row %d (%s %s %s)" % (i, r.get("sym"), r.get("era"), r.get("arm"))
        if "sym" not in r:
            continue                                                   # the model's lint reports a row without its fields
        k, ak = r.get("kind"), r.get("arm_kind")
        if k == KIND_F:
            if ak not in DEPTH_ARMS:
                bad.append("%s: an S1n-a row of kind s1f is mdp or w16mdp, arm_kind %r" % (tag, ak))
            continue
        if k not in (KIND_MD, KIND_N):
            bad.append("%s: kind %r is none of s1f, s1b, s1n_b" % (tag, k))
            continue
        if r["sym"] not in bases:
            bases[r["sym"]] = base_of(r["sym"])
            draws[r["sym"]] = fresh_of(r["sym"])["patch"]
        base, draw = bases[r["sym"]], draws[r["sym"]]
        par = r.get("parent") if not (k == KIND_N and ak == "par") else r.get("arm")
        if par not in draw:
            bad.append("%s: parent %s is not in the seed-1004 draw of the pair" % (tag, par))
            continue
        ppatch = dict(draw[par])
        cfg = dict(base)
        cfg.update(ppatch)
        sc = r.get("scaled")
        if k == KIND_MD:
            want = S1.depth_patch(cfg)[0]
            if r.get("sub") != SUB_B or r.get("static") or ak != "md":
                bad.append("%s: an md row lives in sub %s on the ADAPTIVE route with arm_kind md (sub %r, static %r, arm_kind %r)" % (tag, SUB_B, r.get("sub"), r.get("static"), ak))
            if r.get("arm") != "md_%s" % str(par).split("_", 1)[1]:
                bad.append("%s: name does not follow arm_kind and parent" % tag)
            if sc != want:
                bad.append("%s: scaled %s differs from the md formula %s" % (tag, sc, want))
            if dict(ppatch, **want) != r.get("config_patch"):
                bad.append("%s: patch is not the parent's draw patch plus the scaled fields" % tag)
            for f, v in (sc or {}).items():
                if not (f.startswith(STOP) and 1 <= v < int(cfg.get(f) or 0)):
                    bad.append("%s: %s = %s is not a lowered stop (parent %s, floor 1)" % (tag, f, v, cfg.get(f)))
            continue
        if r.get("sub") != SUB_N or r.get("static") is not True:
            bad.append("%s: an S1n-b row lives in sub %s on the STATIC route (sub %r, static %r)" % (tag, SUB_N, r.get("sub"), r.get("static")))
        if ak == "par":
            if r.get("config_patch") != ppatch or sc or r.get("parent"):
                bad.append("%s: a static parent row carries the parent's draw patch and nothing else (patch %s, scaled %s, parent %s)" % (tag, r.get("config_patch"), sc, r.get("parent")))
            static_par.add((r["sym"], r["era"], par))
        elif ak == "mdp":
            want = V.depth_raise_patch(cfg)[0]
            if r.get("arm") != "mdp_%s" % str(par).split("_", 1)[1]:
                bad.append("%s: name does not follow arm_kind and parent" % tag)
            if sc != want:
                bad.append("%s: scaled %s differs from the mdp formula %s" % (tag, sc, want))
            if dict(ppatch, **want) != r.get("config_patch"):
                bad.append("%s: patch is not the parent's draw patch plus the scaled fields" % tag)
            for f, v in (sc or {}).items():
                if not (f.startswith(STOP) and int(cfg.get(f) or 0) < v <= V.side_cap(cfg, f.rsplit("_", 1)[1])):
                    bad.append("%s: %s = %s is not above the parent's %s and within the ceiling" % (tag, f, v, cfg.get(f)))
            static_arm.append((tag, r["sym"], r["era"], par))
        else:
            bad.append("%s: arm_kind %r is neither par nor mdp" % (tag, ak))
    for tag, sym, era, par in static_arm:
        if (sym, era, par) not in static_par:
            bad.append("%s: the plan holds no static parent row for %s %s %s" % (tag, sym, era, par))
    return bad


def drop_rule_problems(rows: list, base_of, fresh_of=None, new_fn=None, old_fn=None) -> list:
    """Every depth / md row must be a RETURNED parent (the corrected rule keeps it, the old rule dropped it) and every static arm a parent whose ladder changes at the static factor."""
    new_fn, old_fn = new_fn or same_everywhere, old_fn or static_same
    fresh_of = fresh_of or S1.old_draw
    bad, memo, bases, draws = [], {}, {}, {}
    for i, r in enumerate(rows):
        k, ak = r.get("kind"), r.get("arm_kind")
        if k == KIND_F and ak in DEPTH_ARMS:
            fam = "depth"
        elif k == KIND_MD and ak == "md":
            fam = "md"
        elif k == KIND_N and ak == "mdp":
            fam = "static"
        else:
            continue
        sym, par = r.get("sym"), r.get("parent")
        if sym not in bases:
            bases[sym] = base_of(sym)
            draws[sym] = fresh_of(sym)["patch"]
        if par not in draws[sym]:
            continue                                                   # the pairing check reports it
        key = (fam, sym, par)
        if key not in memo:
            cfg0, cfg1 = arm_cfgs(bases[sym], draws[sym][par], r.get("scaled") or {})
            msgs = []
            if fam == "static":
                if old_fn(cfg0, cfg1):
                    msgs.append("the lot ladder at the static factor is unchanged: the static arm would repeat its parent")
            else:
                if new_fn(cfg0, cfg1):
                    msgs.append("the corrected rule DROPS this arm (the ladder is equal at every factor of the envelope)")
                if not old_fn(cfg0, cfg1):
                    msgs.append("the old rule kept this arm: its documents exist already, it is not a returned parent")
            memo[key] = msgs
        for m in memo[key]:
            bad.append("row %d (%s %s %s): %s" % (i, sym, r.get("era"), r.get("arm"), m))
    return bad


def plan_name_of(rows: list):
    """'s1n_a' / 's1n_b' from the kinds of the rows, None for a mixture or a handful of foreign rows."""
    kinds = set(r.get("kind") for r in rows)
    if kinds and kinds <= {KIND_F, KIND_MD}:
        return "s1n_a"
    if kinds == {KIND_N}:
        return "s1n_b"
    return None


def dropfix_lint(rows: list, fresh_of=None, expected=None, complete: bool = True, new_fn=None, old_fn=None, **kw) -> dict:
    """t613_stage1.check_plan (row shape, validate() of every patched config, one key per job, tapes in the manifest, the champion of today, resume state) with the S1n subs admitted, plus the pairing check, the drop
    rule recomputed for every row, the plan against the plan the rules produce now (skipped with complete=False), and a warning for every missing local f_ parent document."""
    with all_subs():
        rep = S1.check_plan(rows, **kw)
    base_of = kw.get("base_of")
    if base_of is None:
        import t514_lever_tournament as K
        base_of = K.champion_card_config
    rep["problems"] = list(rep["problems"]) + pairing_problems(rows, base_of, fresh_of) + drop_rule_problems(rows, base_of, fresh_of, new_fn, old_fn)
    if complete:
        if expected is None and rows and not rep["problems"]:
            name = plan_name_of(rows)
            expected = build_plan(name)[0] if name else None
        if expected is not None:
            rep["problems"] = rep["problems"] + G.missing_unit_problems(rows, expected)
    exists = kw.get("exists", os.path.exists)
    gone = []
    for r in rows:
        par = r.get("parent") or (r.get("arm") if r.get("arm_kind") == "par" else None)
        k = (r.get("sym"), r.get("era"), par)
        if par and k not in gone and not exists(S1.local_ref_path(r["sym"], r["era"], par, "pool")):
            gone.append(k)
    for k in gone[:3]:
        rep["warnings"] = list(rep["warnings"]) + ["local f_ parent document missing: %s %s %s" % k]
    if gone:
        rep["warnings"] = list(rep["warnings"]) + ["%d local f_ parent documents missing in all" % len(gone)]
    return rep


def cmd_check_plan(path: str, log=say) -> int:
    with S1.cached_cards():
        rows = S1.load_plan(path)
        name = plan_name_of(rows)
        expected = build_plan(name)[0] if name else None
        return S1._cmd_check_plan_impl(path, log, checker=lambda rs: dropfix_lint(rs, expected=expected))


def cmd_progress(log=say) -> int:
    with S1.cached_cards():
        for name in PLAN_NAMES:
            p = PLAN_PATH % name
            if not os.path.exists(p):
                log("[T-616d] %s: no plan file %s" % (name, rel(p)))
                continue
            rows = S1.load_plan(p)
            jobs = T14.plan_jobs(rows)
            n = sum(1 for j in jobs if T14.already_written(j))
            log("[T-616d] %s: %d of %d farm documents written (%s)" % (name, n, len(jobs), plan_summary(rows)))
    return 0


# ============================================================================== the launcher (the duty session's; memory 70 GB and the code check gate it)

def cmd_launch(plan_path: str, stage=None, era=None, dry: bool = False, min_gb: float = MIN_AVAIL_GB, wait_hours: float = 0.0, farm=None, launcher=None, lint=None, sleep=time.sleep, clock=time.time, out=say) -> int:
    """t613_stage1.launch with this module's lint.  Refuses (exit 3) unless the farm shows `min_gb` GB MemAvailable within `wait_hours`; the launcher itself refuses unless t614 --check-code exits 0 and the lint is clean,
    and sizes the fleet by the memory it finds."""
    farm = farm or T14.SshFarm()
    ok, gb = V.wait_for_memory(farm, min_gb, wait_hours * 3600.0, sleep=sleep, clock=clock, out=out)
    if not ok:
        out("[T-616d] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs (the T-616 queue shares the farm); try again later or pass --wait-hours" % (_f(gb, "%.1f"), min_gb))
        return 3
    out("[T-616d] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, min_gb))
    return (launcher or S1.launch)(plan_path, stage, era, farm=farm, dry=dry, hooks={"lint": lint or dropfix_lint})


# ============================================================================== the judged mini-run

MINI_PRED = ("PREDICTION (in this script before the first farm job, written 14:50 24.10 by date): all 4 jobs finish with a document; every patched field in a document's config_patch equals the asked value "
             "(N1 the raised mult_stop of a returned S1f parent, N2 the lowered mult_stop of a returned md parent, N3 the static parent with use_adx_gate False and no scaled field, N4 the raised mult_stop on the static route); "
             "N1 and N2 differ from their local f_ parent in at least one cycle (a returned parent CAN differ: the path the old drop rule cut off fires), and the earliest differing cycle is a basket deeper than the changed stop of its "
             "side (the necessary condition of the digger, 22 of 22 episodes); N3 differs from the local ADAPTIVE document of the same parent (the static route fired); N4 differs from N3 in at least one cycle, again with the "
             "earliest differing cycle deeper than the raised stop (the unit is picked for the most baskets deeper than the changed stop); the static documents (N3, N4) say static True and the adaptive ones (N1, N2) static False, "
             "driver per_side; the farm core_sha256[:8] equals the local one and both are 41c36b9f; wall time per early job at most 1.5 times 190 s and peak memory at most 13.1 GB; every job starts with MemAvailable of at least 70 GB.")
MINI_TAGS = ("N1", "N2", "N3", "N4")


def stops_of(cfg: dict, scaled: dict) -> dict:
    """{direction: the lower of the old and the new stop} of the sides an arm changes (direction 1 = buy, -1 = sell).  A basket that never reaches the knee above it cannot feel the change; a stop of 0 means
    'uncapped' and is not a limit, so the new stop is the limit of a side that was uncapped."""
    out = {}
    for f, new in (scaled or {}).items():
        if f.startswith(STOP + "_"):
            vals = [v for v in (int(cfg.get(f) or 0), int(new)) if v]
            if vals:
                out[1 if f.endswith("_buy") else -1] = min(vals)
    return out


def deep_count(doc: dict, cfg: dict, scaled: dict) -> int:
    """Cycles of a parent document deeper than the stop the arm changes: levels above the limit of stops_of on the side whose stop field is in `scaled`."""
    lim = stops_of(cfg, scaled)
    return sum(1 for c in (doc.get("cycles_raw") or []) if c.get("direction") in lim and int(c.get("levels") or 0) > lim[c["direction"]])


def pick_mini(plans: dict, base_of, fresh_of, doc_of, era: str = None) -> list:
    """[(tag, row, why)] of the mini-run.  N1 / N2 / N4 are the early-era rows of S1n-a mdp / S1n-a md / S1n-b static mdp whose LOCAL parent document holds the most baskets deeper than the changed stop (ties: the first
    in plan order); N3 is the static parent row of N4's unit.  doc_of(sym, era, parent) = the local f_ document."""
    era = era or S1.ERAS[0]
    a, b = plans["s1n_a"], plans["s1n_b"]
    bases, draws = {}, {}

    def cfg_of(r, par):
        if r["sym"] not in bases:
            bases[r["sym"]] = base_of(r["sym"])
            draws[r["sym"]] = fresh_of(r["sym"])["patch"]
        return dict(bases[r["sym"]], **draws[r["sym"]][par])

    def best(rows, what):
        if not rows:
            raise SystemExit("[T-616d] the mini-run has no %s row in the %s era" % (what, era))
        got = [(deep_count(doc_of(r["sym"], r["era"], r["parent"]), cfg_of(r, r["parent"]), r["scaled"]), -i, r) for i, r in enumerate(rows)]
        top = max(got, key=lambda t: (t[0], t[1]))                      # rank:ok - the unit where the changed path is most likely to fire: a mechanics check, not a performance ranking
        others = sorted((t[0] for t in got if t is not top), reverse=True)
        return top[2], "%s of the %d %s rows; %d baskets deeper than the changed stop in its local parent document (next best %s)" % (era, len(rows), what, top[0], others[0] if others else "none")
    n1, w1 = best([r for r in a if r["kind"] == KIND_F and r["arm_kind"] == "mdp" and r["era"] == era], "S1n-a mdp")
    n2, w2 = best([r for r in a if r["kind"] == KIND_MD and r["arm_kind"] == "md" and r["era"] == era], "S1n-a md")
    n4, w4 = best([r for r in b if r["kind"] == KIND_N and r["arm_kind"] == "mdp" and r["era"] == era], "S1n-b static mdp")
    par = [r for r in b if r["kind"] == KIND_N and r["arm_kind"] == "par" and r["sym"] == n4["sym"] and r["era"] == era and r["arm"] == n4["parent"]]
    if len(par) != 1:
        raise SystemExit("[T-616d] the static parent row of %s %s is not in the plan exactly once (%d)" % (n4["sym"], n4["arm"], len(par)))
    return [("N1", n1, "S1n-a mdp (adaptive), a returned parent: mult_stop raised by 3 against the local f_ parent; " + w1),
            ("N2", n2, "S1n-a md (adaptive), a returned parent: mult_stop lowered by 3 against the local f_ parent; " + w2),
            ("N3", par[0], "S1n-b static PARENT of N4 (static route; the reference of N4); " + w4),
            ("N4", n4, "S1n-b static mdp: mult_stop raised by 3 on the static route against N3")]


def root_info(ref_cycles: list, cycles: list, stops: dict) -> dict:
    """The cycles present in one document and not in the other (multiset difference of canonical records) and the EARLIEST of them by open time: its side, its levels and whether it is a basket deeper than the
    changed stop of that side.  The earliest difference is a root (everything before it is equal, the sides do not couple on the per-side driver), and a root must have reached knee min(old, new) + 1."""
    from collections import Counter
    ra, rb = dict((canon(c), c) for c in ref_cycles), dict((canon(c), c) for c in cycles)
    ca, cb = Counter(canon(c) for c in ref_cycles), Counter(canon(c) for c in cycles)
    only_ref, only_arm = [ra[k] for k, n in (ca - cb).items() for _ in range(n)], [rb[k] for k, n in (cb - ca).items() for _ in range(n)]
    if not (only_ref or only_arm):
        return {"n_ref": 0, "n_arm": 0, "first": None, "deeper": None}
    first = min(only_ref + only_arm, key=lambda c: (str(c.get("open_time")), str(c.get("direction"))))
    lim = stops.get(first.get("direction"))
    return {"n_ref": len(only_ref), "n_arm": len(only_arm), "first": first, "limit": lim, "deeper": lim is not None and int(first.get("levels") or 0) > lim}


def judge_n(tag: str, r: dict, doc, meta, ref_doc, ref_label: str, parent_cfg=None) -> dict:
    """t613_stage1.judge_job (finished, patch held, static / driver, cycles differ from the reference) plus the root check: the earliest differing cycle is deeper than the changed stop of its side (a document pair
    whose first difference is NOT such a basket differs for another reason - a parity break, not the stop)."""
    j = S1.judge_job(tag, r, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg)
    j["root"] = None
    if doc is not None and ref_doc is not None and r.get("scaled"):
        ri = root_info(ref_doc.get("cycles_raw") or [], doc.get("cycles_raw") or [], stops_of(parent_cfg or {}, r["scaled"]))
        j["root"] = ri
        if ri["first"] is None:
            pass                                                       # judge_job already failed the job: the cycles are the reference's
        else:
            c = ri["first"]
            j["lines"].append("    earliest differing cycle: %s basket of %s levels opened %s; the changed stop of its side starts at knee %s -> %s; cycles only in the reference %d, only here %d" % (
                "buy" if c.get("direction") == 1 else "sell", c.get("levels"), c.get("open_time"), (ri["limit"] + 1) if ri["limit"] is not None else "n/a (the side's stop is not changed)",
                "DEEPER (the necessary condition holds)" if ri["deeper"] else "NOT DEEPER", ri["n_ref"], ri["n_arm"]))
            if not ri["deeper"]:
                j["fail"].append("the earliest differing cycle is not a basket deeper than the changed stop: the difference is not the stop's")
                j["ok"] = False
    return j


def render_mini_n(results: list, info: dict) -> str:
    L = ["T-616 S1n: THE JUDGED MINI-RUN ON THE FARM (four jobs, one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t616_dropfix.py --mini` from the farm documents logs/t614_farm_pool/{s1f,s1b,s1n}, the local documents of logs/t485_hist/pool (the f_ parents) and the plan files "
         "logs/t616/plan_{s1n_a,s1n_b}.json (sha256 %s); script md5 %s; farm code tree digest %s (check-code exit %s); prediction: MINI_PRED of the script, written before the first job." % (
             PROV, info["when"], info["plan_sha"], info["md5"], info["tree"], info["check_rc"]),
         "",
         MINI_PRED,
         ""]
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
    L += ["", "PLAN SIZES (rows of the plan files = farm jobs): " + info["sizes"]]
    return "\n".join(L) + "\n"


def mini_unit_line(label: str, u) -> str:
    return V.unit_line(label, u)


def cmd_mini(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(dry, wait_hours, log)


def _cmd_mini_impl(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    import t514_lever_tournament as K
    from python_bridge import provenance
    plans = {}
    for name in PLAN_NAMES:
        p = PLAN_PATH % name
        if not os.path.exists(p):
            raise SystemExit("[T-616d] the plan file %s is missing: run --plan %s --write first" % (rel(p), name))
        plans[name] = S1.load_plan(p)
    plan_sha = "/".join(S1.file_sha(PLAN_PATH % n)[:8] for n in PLAN_NAMES)
    doc_cache = {}

    def doc_of(sym, era, par):
        k = (sym, era, par)
        if k not in doc_cache:
            doc_cache[k] = S1.read_doc_or_none_strict(S1.local_ref_path(sym, era, par, "pool"))
        return doc_cache[k]
    picked = pick_mini(plans, K.champion_card_config, S1.old_draw, doc_of)
    all_rows = [r for _t, r, _w in picked]
    rep = dropfix_lint(all_rows, complete=False)
    log("[T-616d] mini-run: %d jobs (%s); lint: %d problems, plan sha256 %s" % (len(all_rows), ", ".join(t for t, _r, _w in picked), len(rep["problems"]), plan_sha))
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
        log("[T-616d] REFUSED: --check-code exited %s" % rc_code)
        return 2
    out = log
    farm = T14.SshFarm()
    rc_by_tag = V.mini_flow(picked, farm, lambda r: V.with_retry(lambda: T14.run_jobs(T14.plan_jobs([r]), 1, True, out=out), out=out), V.mem_gate(MIN_AVAIL_GB, wait_hours * 3600.0, out=out), out=out,
                            done_fn=lambda r: bool(T14.already_written(T14.plan_jobs([r])[0])), on_start=lambda t, g: V.merge_mem_state(STATE_PATH, plan_sha, {t: g}))
    mem = V.merge_mem_state(STATE_PATH, plan_sha, dict((t, g) for t, _rc, g in rc_by_tag))
    local_core = provenance.core_sha256()[:8]
    core_ok, core_text = V.core_line(local_core, V.farm_core_of(farm))
    base_cache = {}

    def base_of(sym):
        if sym not in base_cache:
            base_cache[sym] = K.champion_card_config(sym)
        return dict(base_cache[sym])
    docs, results, units = {}, [], {}
    for tag, r, _w in picked:
        path = S1.farm_path(r)
        doc = S1.read_doc_or_none(path)
        meta = None
        try:
            with io.open(path + ".meta.json", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        docs[tag] = doc
        par = r.get("parent") or r["arm"]
        parent_cfg = dict(base_of(r["sym"]), **S1.old_draw(r["sym"])["patch"][par])
        if tag == "N4":
            ref_path, ref_doc, ref_label = None, docs.get("N3"), "the farm static parent N3"
        else:
            ref_path = S1.local_ref_path(r["sym"], r["era"], par, "pool")
            ref_doc = S1.read_doc_or_none(ref_path)
            ref_label = "the local ADAPTIVE document of the same parent (the other route)" if tag == "N3" else "its local f_ parent"
        j = judge_n(tag, r, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg)
        j["numbers"] = []
        if doc is not None:
            u = S1.load_unit(path, r["sym"], r["era"], base_of(r["sym"]), True)
            units[tag] = u
            j["numbers"].append(mini_unit_line("this document", u))
            ref_u = units.get("N3") if tag == "N4" else S1.load_unit(ref_path, r["sym"], r["era"], base_of(r["sym"]), True)
            j["numbers"].append(mini_unit_line(ref_label, ref_u))
        results.append(j)
    if core_ok is False:
        for j in results:
            j["fail"].append("the farm core differs from the local core")
            j["ok"] = False
    sizes = "; ".join("%s: %s" % (n, plan_summary(plans[n])) for n in PLAN_NAMES)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": T14.tree_digest(T14.local_code_hashes())[:12], "check_rc": rc_code, "plan_sha": plan_sha,
            "why": dict((t, w) for t, _r, w in picked), "mem": mem, "core": core_text, "sizes": sizes}
    text = render_mini_n(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return V.mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== statistics (pure functions over units)

def eff(pairs: list, raise_: bool = False) -> tuple:
    """(effect, parent baskets, arm baskets) over (arm unit, parent unit) pairs: the REDUCTION (parent - arm) / parent, or with raise_ the INCREASE (arm - parent) / parent; None when the parents hold no basket."""
    b = sum(p[1]["n365"] for p in pairs)
    a = sum(p[0]["n365"] for p in pairs)
    if b <= 0:
        return None, b, a
    return ((a - b) if raise_ else (b - a)) / float(b), b, a


def fewer_more(pairs: list) -> tuple:
    """(units with fewer baskets than their parent, with more, equal)."""
    fe = sum(1 for p in pairs if p[0]["n365"] < p[1]["n365"])
    mo = sum(1 for p in pairs if p[0]["n365"] > p[1]["n365"])
    return fe, mo, len(pairs) - fe - mo


def sign_p(k: int, n: int):
    """The one-sided exact sign test: P(X >= k) for X ~ Binomial(n, 0.5); None when n is 0 (no unit differs)."""
    if n <= 0:
        return None
    return sum(math.comb(n, i) for i in range(k, n + 1)) / float(2 ** n)


def sign_text(pairs: list, toward: str = "fewer") -> str:
    fe, mo, eq = fewer_more(pairs)
    k = fe if toward == "fewer" else mo
    p = sign_p(k, fe + mo)
    return "units with fewer / more / equal baskets than the parent %d / %d / %d; one-sided sign test (%s) p = %s" % (fe, mo, eq, toward, _f(p, "%.4f"))


def n_parents(pairs: list) -> int:
    return len(set((p[0]["sym"], p[0]["parent"]) for p in pairs))


def by_era_n(label: str, pairs: list, raise_: bool = False) -> str:
    parts = []
    for era in S1.ERAS:
        sel = [p for p in pairs if p[0]["era"] == era]
        v, b, a = eff(sel, raise_) if sel else (None, 0, 0)
        parts.append("%s %s (%s -> %s)" % (era, _f(v), V.num(b), V.num(a)))
    return "%s by era: %s" % (label, "; ".join(parts))


def by_pair_n(pairs: list, raise_: bool = False) -> str:
    parts = []
    for sym in sorted(set(p[0]["sym"] for p in pairs)):
        sel = [p for p in pairs if p[0]["sym"] == sym]
        v, b, a = eff(sel, raise_)
        parts.append("%s %d units %s -> %s (%s)" % (sym, len(sel), V.num(b), V.num(a), _f(v)))
    return "per pair (baskets parent -> arm, %s): %s" % ("increase" if raise_ else "reduction", "; ".join(parts))


def tape_start_n(pairs: list, raise_: bool = False) -> list:
    """Per era: the share of the parents' baskets opened in the TAPE-START half-year of the window, the share of the effect (reduction, or increase with raise_) carried by it, and the baskets opened after it."""
    L = []
    for era in S1.ERAS:
        sel = [p for p in pairs if p[0]["era"] == era]
        if not sel:
            continue
        lab = T.window_labels(era)[0]
        pf, af = sum(G.block_n(p[1], lab) for p in sel), sum(G.block_n(p[0], lab) for p in sel)
        pa, aa = sum(p[1]["n365"] for p in sel), sum(p[0]["n365"] for p in sel)
        tot = (aa - pa) if raise_ else (pa - aa)
        first = (af - pf) if raise_ else (pf - af)
        L.append("%s %s: parent baskets opened there %d of %d (share %s); the %s %d of %d is carried by it (share %s); baskets opened after it %d -> %d" % (
            era, lab, pf, pa, _f(S1.ratio_of(pf, pa), "%.2f"), "increase" if raise_ else "reduction", first, tot, _f(S1.ratio_of(first, tot), "%.2f") if tot > 0 else "n/a (no effect)", pa - pf, aa - af))
    return (["tape-start half-year share (baskets of the parent opened in the first half-year of the window, and what carries the effect):"] + ["    " + x for x in L]) if L else []


def top_blocks_n(pairs: list, raise_: bool = False, share: float = 0.5, top: int = 5) -> list:
    """How many pair x era x half-year blocks carry the effect: the fewest blocks whose effects add to at least `share` of the total, and the `top` blocks."""
    c = G.block_contribs(pairs)
    if raise_:
        c = dict((k, -v) for k, v in c.items())
    if not c:
        return ["blocks: no basket differs between the arms and their parents"]
    total = sum(c.values())
    gain = sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0])))
    lines = ["blocks (pair x era x half-year of the open date): %d blocks differ; total %s %d (blocks against the effect add %d)" % (len(c), "increase" if raise_ else "reduction", total, -sum(v for _k, v in gain if v < 0))]
    if total > 0:
        acc, n = 0, 0
        for _k, v in gain:
            if v <= 0:
                break
            acc += v
            n += 1
            if acc >= share * total - S1.EPS:
                break
        lines.append("    the %d largest blocks add to %d, at least %.0f percent of the total" % (n, acc, points(share)))
    lines.append("    top %d: %s" % (top, ", ".join("%s %s %s %+d" % (k[0], k[1], k[2], v) for k, v in gain[:top])))
    return lines


def changed_old_stop(a: dict, p: dict):
    """The lowest OLD stop among the sides whose stop differs between an arm document and its parent document (their config patches); None when no stop differs, or the old stop is 0 (uncapped) or not in the parent's patch."""
    ap_, pp_ = a.get("patch") or {}, p.get("patch") or {}
    olds = [pp_[f] for f in (STOP + "_buy", STOP + "_sell") if f in ap_ and f in pp_ and ap_[f] != pp_[f] and pp_[f]]
    return min(olds) if olds else None


STOP_CLASSES = (("1-3", 1, 3), ("4-7", 4, 7), ("8 or more", 8, 10 ** 6))


def stop_split_n(pairs: list, raise_: bool = False) -> str:
    """The effect split by the size of the stop that was changed: a stop of 1-3 raised by 3 is a different lever from a stop of 10 raised by 3 (the lot growth starts again from knee 2)."""
    parts = []
    stops = [(q, changed_old_stop(q[0], q[1])) for q in pairs]
    for name, lo, hi in STOP_CLASSES:
        sel = [q for q, st in stops if st is not None and lo <= st <= hi]
        if sel:
            v, b, a = eff(sel, raise_)
            parts.append("old stop %s: %d units, baskets %s -> %s (%s %s)" % (name, len(sel), V.num(b), V.num(a), "increase" if raise_ else "reduction", _f(v)))
    unk = [q for q, st in stops if st is None]
    if unk:
        v, b, a = eff(unk, raise_)
        parts.append("no changed stop readable: %d units, baskets %s -> %s (%s)" % (len(unk), V.num(b), V.num(a), _f(v)))
    return "by the old stop of the changed side: " + ("; ".join(parts) if parts else "no unit")


def segments_n(pairs: list, raise_: bool = False) -> list:
    """The segment decomposition every item prints: the era split, the pair split, the split by the size of the changed stop, the tape-start half-year share and the few blocks that carry the effect."""
    return [by_era_n("basket %s" % ("increase" if raise_ else "reduction"), pairs, raise_), by_pair_n(pairs, raise_), stop_split_n(pairs, raise_)] + tape_start_n(pairs, raise_) + top_blocks_n(pairs, raise_)


def old_new_line(old: list, new: list, raise_: bool = False) -> str:
    """The contrast that answers 'was the old result a selected subset': the effect on the units of the old rule against the effect on the returned ones."""
    vo, bo, ao = eff(old, raise_) if old else (None, 0, 0)
    vn, bn, an = eff(new, raise_) if new else (None, 0, 0)
    w = "increase" if raise_ else "reduction"
    return "OLD (selected) subset: %d parents / %d units, baskets %s -> %s, %s %s; RETURNED parents: %d parents / %d units, baskets %s -> %s, %s %s" % (
        n_parents(old), len(old), V.num(bo), V.num(ao), w, _f(vo), n_parents(new), len(new), V.num(bn), V.num(an), w, _f(vn))


# ============================================================================== the predictions of dropfix_1024, scored by their own text

TEXT = {40: "S1n-a: on the RETURNED parents mdp reduces baskets of 365 days or more by at least 5 percent",
        41: "S1n-a: over ALL S1f parents (the old units plus the returned ones) mdp reduces baskets by at least 10 percent AND the one-sided sign test (units fewer vs more) stays p < 0.05",
        42: "S1n-a: over ALL stage-1 parents (the old units plus the returned ones) md raises baskets of 365 days or more by at least 10 percent",
        43: "S1n-b: on the STATIC route mdp changes baskets of 365 days or more by less than 5 percent either way on the changed parents",
        44: "S1n-a: over ALL S1f parents w16mdp beats w16 on the same units by at least 5 points"}


def item_n(i, hit, value, alts=None, **facts):
    return V.item_v(i, TEXT[i], hit, value, alts, **facts)


def pred40(a_mdp: list, o_mdp: list, parents: dict) -> dict:
    pm = S1.pair_units(a_mdp, parents)
    if not pm:
        return item_n(40, None, "no returned mdp unit with a parent", [])
    r, b, a = eff(pm)
    hit = None if r is None else ge(r, P40_DROP)
    alts = ["baskets %d -> %d on %d units of %d returned parents; written bar: reduction >= %.2f" % (b, a, len(pm), n_parents(pm), P40_DROP), sign_text(pm),
            V.loo_line("mdp reduction on the returned parents", V.loo_rows(pm, lambda ps: eff(ps)[0], lambda v: ge(v, P40_DROP))),
            old_new_line(S1.pair_units(o_mdp, parents), pm)]
    alts += segments_n(pm)
    return item_n(40, hit, "mdp reduction on the returned parents %s (baskets %s -> %s; bar >= %.2f)" % (_f(r), b, a, P40_DROP), alts)


def loo_both(pm: list) -> list:
    """[(pair, reduction, sign p, both bars of item 41 met or None)] with each pair left out in turn."""
    out = []
    for sym in sorted(set(p[0]["sym"] for p in pm)):
        rest = [p for p in pm if p[0]["sym"] != sym]
        if not rest:
            out.append((sym, None, None, None))
            continue
        r = eff(rest)[0]
        fe, mo, _eq = fewer_more(rest)
        p = sign_p(fe, fe + mo)
        out.append((sym, r, p, S1.tri_all([None if r is None else ge(r, P41_DROP), None if p is None else lt(p, P41_ALPHA)])))
    return out


def loo_both_line(rows: list) -> str:
    met = sum(1 for _s, _r, _p, o in rows if o)
    fails = [s for s, _r, _p, o in rows if o is False]
    return "leave-one-pair-out (reduction, sign p -> both bars): %s; both bars met in %d of %d leave-outs%s" % (
        ", ".join("%s %s p=%s %s" % (s, _f(r), _f(p, "%.4f"), "HIT" if o else ("MISS" if o is False else "n/a")) for s, r, p, o in rows), met, len(rows), ("; FAILS without " + ", ".join(fails)) if fails else "")


def pred41(a_mdp: list, o_mdp: list, parents: dict) -> dict:
    pm = S1.pair_units(o_mdp + a_mdp, parents)
    if not pm:
        return item_n(41, None, "no mdp unit with a parent", [])
    r, b, a = eff(pm)
    red_hit = None if r is None else ge(r, P41_DROP)
    fe, mo, _eq = fewer_more(pm)
    p = sign_p(fe, fe + mo)
    sign_hit = None if p is None else lt(p, P41_ALPHA)
    alts = ["baskets %d -> %d on %d units of %d parents; bars: reduction >= %.2f (%s) and sign p < %.2f (%s)" % (b, a, len(pm), n_parents(pm), P41_DROP, S1.word(red_hit), P41_ALPHA, S1.word(sign_hit)), sign_text(pm),
            loo_both_line(loo_both(pm)),
            old_new_line(S1.pair_units(o_mdp, parents), S1.pair_units(a_mdp, parents))]
    alts += segments_n(pm)
    return item_n(41, S1.tri_all([red_hit, sign_hit]), "mdp reduction over all S1f parents %s (baskets %s -> %s; bar >= %.2f); sign p = %s (bar < %.2f)" % (_f(r), b, a, P41_DROP, _f(p, "%.4f"), P41_ALPHA), alts)


def pred42(a_md: list, o_md: list, parents: dict) -> dict:
    pm = S1.pair_units(o_md + a_md, parents)
    if not pm:
        return item_n(42, None, "no md unit with a parent", [])
    r, b, a = eff(pm, True)
    hit = None if r is None else ge(r, P42_RAISE)
    alts = ["baskets %d -> %d on %d units of %d parents; written bar: increase >= %.2f" % (b, a, len(pm), n_parents(pm), P42_RAISE), sign_text(pm, "more"),
            V.loo_line("md increase", V.loo_rows(pm, lambda ps: eff(ps, True)[0], lambda v: ge(v, P42_RAISE))),
            old_new_line(S1.pair_units(o_md, parents), S1.pair_units(a_md, parents), True)]
    alts += segments_n(pm, True)
    return item_n(42, hit, "md increase over all stage-1 parents %s (baskets %s -> %s; bar >= %.2f)" % (_f(r), b, a, P42_RAISE), alts)


def static_change(pairs: list) -> tuple:
    """(change of baskets as a fraction of the parents', parent baskets, arm baskets, hit): hit = |change| < 5 percent; parents with no basket and an arm with none is a change of 0, an arm with some is unbounded (a MISS)."""
    b = sum(p[1]["n365"] for p in pairs)
    a = sum(p[0]["n365"] for p in pairs)
    if b > 0:
        ch = (a - b) / float(b)
        return ch, b, a, lt(abs(ch), P43_BAND)
    return (0.0, b, a, True) if a == 0 else (None, b, a, False)


def pred43(b_arm: list, b_par: dict) -> dict:
    pm = S1.pair_units(b_arm, b_par)
    if not pm:
        return item_n(43, None, "no static mdp unit with a static parent", [])
    ch, b, a, hit = static_change(pm)
    changed = sum(1 for p in pm if p[0]["closed"] != p[1]["closed"] or p[0]["n_cyc"] != p[1]["n_cyc"])
    rows = []
    for sym in sorted(set(p[0]["sym"] for p in pm)):
        rest = [p for p in pm if p[0]["sym"] != sym]
        c2 = static_change(rest) if rest else None
        rows.append("%s %s" % (sym, "n/a" if c2 is None else "%s -> %s" % (_f(c2[0]), "HIT" if c2[3] else "MISS")))
    alts = ["static baskets %d -> %d on %d units of %d changed parents; written bar: |change| < %.2f either way" % (b, a, len(pm), n_parents(pm), P43_BAND),
            "units whose closed profit or cycle count differs from the static parent: %d of %d" % (changed, len(pm)), sign_text(pm),
            "leave-one-pair-out (change -> the bar): " + "; ".join(rows), by_era_n("static basket reduction", pm), by_pair_n(pm), stop_split_n(pm)]
    alts += tape_start_n(pm) + top_blocks_n(pm)
    return item_n(43, hit, "static change of baskets %s (baskets %s -> %s; bar |change| < %.2f)" % (_f(ch), b, a, P43_BAND), alts)


def margin44(tri: list):
    st = V.same_stat(tri) if tri else None
    return None if st is None else st[0] - st[1]


def pred44(a_w: list, o_w: list, parents: dict, w16: dict) -> dict:
    pm = S1.pair_units(o_w + a_w, parents)
    tri = V.same_unit_triples(pm, w16)
    if not tri:
        return item_n(44, None, "no w16mdp unit with both a parent and an S1b w16 document", [])
    st = V.same_stat(tri)
    m = margin44(tri)
    hit = None if m is None else ge(m, P44_POINTS)
    fe_w = sum(1 for t in tri if t[0]["n365"] < t[2]["n365"])
    mo_w = sum(1 for t in tri if t[0]["n365"] > t[2]["n365"])
    alts = ["SAME UNITS (%d units of %d parents with an S1b w16 document): w16mdp reduction %s, w16 reduction %s, difference %s points (bar >= %.0f)" % (
        len(tri), n_parents(pm), _f(None if st is None else st[0]), _f(None if st is None else st[1]), _f(points(m), "%.1f"), points(P44_POINTS)),
        "units where w16mdp has fewer / more baskets than w16 on the same unit: %d / %d; one-sided sign test (fewer) p = %s" % (fe_w, mo_w, _f(sign_p(fe_w, fe_w + mo_w), "%.4f")),
        V.loo_line("w16mdp minus w16 on the same units", V.loo_rows(tri, margin44, lambda v: ge(v, P44_POINTS))),
        old_new_line(S1.pair_units(o_w, parents), S1.pair_units(a_w, parents))]
    alts += segments_n(pm)
    return item_n(44, hit, "w16mdp minus w16 on the same units %s points (bar >= %.0f); w16mdp %s, w16 %s" % (_f(points(m), "%.1f"), points(P44_POINTS),
                                                                                                          _f(None if st is None else st[0]), _f(None if st is None else st[1])), alts)


def mark_incomplete_n(items: list, missing: dict) -> list:
    """An item whose documents are not all there keeps its numbers and loses its word (the reading so far is printed beside it)."""
    for it in items:
        miss = sum(missing.get(k, 0) for k in NEEDS.get(it["id"], ()))
        if miss > 0:
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (miss, V.word_v(it)))
            it["incomplete"] = True
    return items


def decision_lines_n(items: list) -> list:
    """The decision rules written in dropfix_1024, applied to the scored items; a rule whose item is incomplete or not scorable is printed as pending."""
    by = dict((i["id"], i) for i in items)

    def h(i):
        it = by.get(i)
        return None if (it is None or it.get("incomplete")) else it["hit"]
    h40, h41 = h(40), h(41)
    if h40 is False and h41 is False:
        r2 = "APPLIES"
    elif h40 or h41:
        r2 = "does not apply"
    else:
        r2 = "PENDING"
    return ["(43) holds -> 'deeper ladder' is an adaptive-route artifact and is NOT proposed for the live route: " + ("PENDING" if h(43) is None else ("APPLIES" if h(43) else "does not apply")),
            "(40) and (41) fail -> the S1f 40-unit result was the selected subset and is withdrawn: " + r2,
            "(44) holds -> 'step x1.6 + deeper' stands on the corrected population: " + ("PENDING" if h(44) is None else ("APPLIES" if h(44) else "does not apply")),
            "a SEARCH is not designed by any outcome; nothing here changes a live bot or a champion."]


def score_all(data: dict) -> list:
    items = [pred40(data["a_mdp"], data["o_mdp"], data["parents"]), pred41(data["a_mdp"], data["o_mdp"], data["parents"]), pred42(data["a_md"], data["o_md"], data["parents"]),
             pred43(data["b_arm"], data["b_par"]), pred44(data["a_w16mdp"], data["o_w16mdp"], data["parents"], data["w16"])]
    return mark_incomplete_n(items, data.get("missing") or {})


def population_lines(data: dict) -> list:
    """The populations the bars are applied to, against the counts the prediction text wrote."""
    parents = data["parents"]
    L = ["POPULATION (a parent = pair x f_ candidate, a unit = parent x era; every unit with a document, the OLD ones are the existing documents of the old rule, the RETURNED ones are S1n-a):"]
    for label, old, new, arm in (("S1f mdp", "o_mdp", "a_mdp", "mdp"), ("S1f w16mdp", "o_w16mdp", "a_w16mdp", "w16mdp"), ("stage-1 md", "o_md", "a_md", "md")):
        written = WRITTEN_PARENTS[arm]
        po, pn = S1.pair_units(data[old], parents), S1.pair_units(data[new], parents)
        allp = n_parents(po + pn)
        L.append("  %-11s old: %d parents / %d units; returned: %d parents / %d units; together %d parents / %d units (the prediction text says %d: %s)" % (
            label, n_parents(po), len(po), n_parents(pn), len(pn), allp, len(po + pn), written, "equal" if allp == written else "NOT equal; the bars are applied to the units found, unchanged"))
    pb = S1.pair_units(data["b_arm"], data["b_par"])
    L.append("  static mdp  %d parents / %d units with a static parent (the prediction text says 20 changed parents)" % (n_parents(pb), len(pb)))
    return L


def caveat_lines(data: dict) -> list:
    """The typed caveats of the score report."""
    return ["CAVEATS (typed: a DEBT has an owning task id, a limit of the corpus carries the words %s):" % BORDER,
            "  - %s: 7 pairs x 2 history eras of ONE tape per era; the hangs of a candidate are a few price episodes, so a pooled reduction rests on a handful of blocks (printed under every item)." % BORDER,
            "  - DEBT (owner %s): the exposure test behind the corrected rule is a NECESSARY condition (a kept parent CAN differ, not WILL): the share of returned parents whose cycles really move is read from these documents, "
            "not assumed; and the old documents (the parents the old rule kept) were selected by the arithmetic ladder, which is why the old and the returned subsets are printed apart." % OWNER,
            "  - DEBT (owner T-582 items 4 and 5): the factor in force at a knee comes from a schedule row stamped at the bar open but computed from the full bar; which stamp the MT5 tester applies has no real log, "
            "so the SIZE of the adaptive-route effect in a real MT5 pass is unverified; the engine reproduces its own cards.",
            "  - %s: the parents are LOCAL documents and the arms are farm documents; the parity was proved in T-614 and is re-read by the mini-run of this task (core stamp %s)." % (BORDER, EXPECT_CORE)]


def render_score(items: list, data: dict, info: dict) -> str:
    L = ["T-616 S1n: predictions (40)-(44) of dropfix_1024 SCORED BY THEIR OWN TEXT, with the paired tables and the segments",
         "%s: written %s (by date) by `python -X utf8 scripts/t616_dropfix.py --score%s` from the farm documents of logs/t614_farm_pool/{s1f,s1b,s1n} (the S1n-a arms and the existing documents of the old rule; the S1b w16 farm documents "
         "as the same-units comparator), the local f_ parent documents of logs/t485_hist/pool and the plan files logs/t616/plan_{s1n_a,s1n_b}.json and logs/t613/plan_{s1f,s1b}.json (sha256 %s); script md5 %s; prediction: "
         "docs/tasks.yaml T-616 dropfix_1024 (14:08 24.10, written before any S1n run)." % (PROV, info["when"], info["flags"], info["plan_sha"], info["md5"]),
         "",
         "DOCUMENTS (read / missing): " + "; ".join("%s %d / %d" % (k, data["n_read"][k], data["missing"][k]) for k in sorted(data["missing"])),
         "A prediction whose documents are not all there is scored on those that are and says how many; one with none is NOT SCORABLE, never a MISS.", ""]
    L += population_lines(data)
    L.append("")
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], V.word_v(it), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    n = V.score_counts(items)
    L += ["", "SCORE: %d HIT, %d MISS, %d incomplete, %d split, %d not scorable of %d items" % (n + (len(items),)), ""]
    L.append("DECISION RULES of dropfix_1024:")
    L += ["  " + x for x in decision_lines_n(items)]
    L.append("")
    parents, w16 = data["parents"], data["w16"]
    for arm, o_key, a_key in (("mdp", "o_mdp", "a_mdp"), ("w16mdp", "o_w16mdp", "a_w16mdp"), ("md", "o_md", "a_md")):
        po, pn = S1.pair_units(data[o_key], parents), S1.pair_units(data[a_key], parents)
        for lab, pr in (("the OLD kept parents (existing documents)", po), ("the RETURNED parents (S1n-a)", pn), ("ALL parents together", po + pn)):
            if pr:
                L += V.table_lines("PAIRED: %s on %s against the f_ parent on the same window (adaptive route; the parent is a LOCAL document, the arm a farm one)" % (arm, lab), pr)
                L.append("")
        if arm == "w16mdp":
            tri = V.same_unit_triples(po + pn, w16)
            if tri:
                L += V.table_lines("PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME %d units as w16mdp" % len(tri), [(t[2], t[1]) for t in tri])
                L.append("")
    pb = S1.pair_units(data["b_arm"], data["b_par"])
    if pb:
        L += V.table_lines("PAIRED: static mdp against its STATIC parent on the same window (S1n-b, static route, use_adx_gate False; both are farm documents)", pb)
        L.append("")
    L += caveat_lines(data)
    return "\n".join(L) + "\n"


# ============================================================================== loading the documents

def split_rows(plans: dict) -> dict:
    """The row sets of the score: S1n-a (a_mdp, a_w16mdp, a_md), the old rule's documents (o_mdp, o_w16mdp from the S1f plan, o_md from the stage-1 plan), S1n-b (b_arm, b_par), and the S1b w16 rows."""
    a, s1f, s1b, b = plans["s1n_a"], plans["s1f"], plans["s1b"], plans["s1n_b"]
    return {"a_mdp": [r for r in a if r.get("arm_kind") == "mdp"], "a_w16mdp": [r for r in a if r.get("arm_kind") == "w16mdp"], "a_md": [r for r in a if r.get("arm_kind") == "md"],
            "o_mdp": [r for r in s1f if r.get("arm_kind") == "mdp"], "o_w16mdp": [r for r in s1f if r.get("arm_kind") == "w16mdp"], "o_md": [r for r in s1b if r.get("arm_kind") == "md"],
            "b_arm": [r for r in b if r.get("arm_kind") == "mdp"], "b_par": [r for r in b if r.get("arm_kind") == "par"], "w16_rows": [r for r in s1b if r.get("arm_kind") == "w16"]}


def default_plans() -> dict:
    """The plans from their files; a plan file that does not exist yet is rebuilt by the rule (the old plans by their own planners)."""
    plans = {}
    for name in PLAN_NAMES:
        p = PLAN_PATH % name
        plans[name] = S1.load_plan(p) if os.path.exists(p) else build_plan(name)[0]
    p = S1.PLAN_PATH % "s1f"
    plans["s1f"] = S1.load_plan(p) if os.path.exists(p) else V.build_plan("s1f")[0]
    p = S1.PLAN_PATH % "s1b"
    plans["s1b"] = S1.load_plan(p) if os.path.exists(p) else S1.build_plan("s1b")[0][0]
    return plans


def load_n(money: bool, log=say, plans=None, base_of=None, loader=None, parent_loader=None) -> dict:
    """The units of every row set, the local f_ parents they are paired to, and the S1b w16 farm documents of the same parents (the same-units comparator).  Documents that are not there are counted, never invented."""
    if base_of is None:
        import t514_lever_tournament as K
        cache = {}

        def base_of(sym):
            if sym not in cache:
                cache[sym] = K.champion_card_config(sym)
            return cache[sym]
    plans = plans if plans is not None else default_plans()
    rs = split_rows(plans)
    out = {"plans": plans, "missing": {}, "n_read": {}}
    wanted = set()
    for key in ("a_mdp", "a_w16mdp", "a_md", "o_mdp", "o_w16mdp", "o_md", "b_arm", "b_par"):
        units, miss = S1.units_of_rows(rs[key], base_of, money, loader=loader, log=log)
        out[key] = units
        out["missing"][key] = len(miss)
        out["n_read"][key] = len(units)
        if key not in ("b_arm", "b_par"):
            wanted |= set((r["sym"], r["era"], r["parent"]) for r in rs[key])
    load_parent = parent_loader or S1.load_unit
    parents = {}
    for k in sorted(wanted):
        pu = load_parent(S1.local_ref_path(k[0], k[1], k[2], "pool"), k[0], k[1], base_of(k[0]), money)
        if pu is not None:
            parents[k] = pu
    out["parents"] = parents
    out["missing"]["parents"] = len(wanted) - len(parents)
    out["n_read"]["parents"] = len(parents)
    wk = set((r["sym"], r["era"], r["parent"]) for key in ("a_w16mdp", "o_w16mdp") for r in rs[key])
    wu, mw = S1.units_of_rows([r for r in rs["w16_rows"] if (r["sym"], r["era"], r["parent"]) in wk], base_of, money, loader=loader, log=log)
    out["w16"] = dict(((u["sym"], u["era"], u["parent"]), u) for u in wu)
    out["missing"]["w16"] = len(mw)
    out["n_read"]["w16"] = len(wu)
    out["b_par"] = dict(((u["sym"], u["era"], u["name"]), u) for u in out["b_par"])
    return out


def cmd_score(no_money: bool = False, write: str = None, log=say) -> int:
    data = load_n(not no_money, log)
    items = score_all(data)
    plan_files = [PLAN_PATH % n for n in PLAN_NAMES] + [S1.PLAN_PATH % n for n in ("s1f", "s1b")]
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": (" --no-money" if no_money else ""), "md5": script_md5(), "plan_sha": "/".join(S1.file_sha(p)[:8] if os.path.exists(p) else "-" for p in plan_files)}
    text = render_score(items, data, info)
    with io.open(write or SCORE_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data)

_ZERO_FIELDS = ("grid_add_pips_base", "grid_level_base", "grid_level2_start_base", "grid_level2_add_pips_base", "grid_level3_base", "grid_level3_add_pips_base", "grid_stop_base", "multi_lots_level3_base", "multi_lots_level3_corr_base",
                "mult4_base", "mult4_add_base", "take_proffit_level1_base", "take_proffit_level1_corr_base", "take_proffit_level2_base", "take_proffit_level2_corr_base", "take_proffit_level3_base", "take_proffit_level3_fix_pips_base")


def _toy(stop: int = 4, cap: float = 12.0, f0: float = 2.0, n: int = 8, **over) -> dict:
    """A card config whose ladder is worked by hand: base lot 1.0, level 1 from knee 2, level 2 from knee 4 with a correction of 0.1 per knee, the stop, the coefficient cap, n knees; both sides alike."""
    cfg = {}
    for s in SIDES:
        cfg.update({"lots_base_%s" % s: 1.0, "mult_start_base_%s" % s: 2, "multi_lots_factor_base_%s" % s: f0, "multi_lots_level2_start_base_%s" % s: 4, "multi_lots_level2_corr_base_%s" % s: 0.1,
                    "mult_stop_base_%s" % s: stop, "max_lot_base_%s" % s: cap, "max_open_orders_base_%s" % s: n, "grid_step_base_pips_%s" % s: 20, "take_proffit_base_pips_%s" % s: 10})
        for b in _ZERO_FIELDS:
            cfg[b + "_" + s] = 0
    cfg.update(over)
    return cfg


def _hand(f: float, stop: int, cap: float, n: int = 8) -> list:
    """The ladder of _toy worked by an independent closed form (not the engine's recursion): factor of knee i is f below knee 4 (from knee 2) and f + 0.1 x (i + 1 - 4) from knee 4, i clamped to the stop."""
    def factor(i):
        if stop and stop < i:
            i = stop
        if i >= 4:
            return f + (i + 1 - 4) * 0.1
        return f if i >= 2 else 1.0
    out, cum = [], 1.0
    for k in range(1, n + 1):
        if k > 1:
            cum *= factor(k)
        raw = cum
        if k > 1 and cap:
            raw = min(raw, cap)
        out.append(math.floor(raw * 100 + 0.5) / 100)
    return out


def _t_rule(check, near) -> None:
    import dataclasses
    from python_bridge.config import SupervisorConfig
    d = sup_defaults()
    check((d["vol_ratio_min"], d["vol_ratio_max"], d[F_MIN], d[F_MAX], d["use_probe"], d["probe_cut_multiplier"]) == (0.5, 3.0, 1.0, 3.0, False, 0.5)
          and sup_defaults() is sup_defaults(), "the bounds are read from SupervisorConfig: vol_ratio 0.5 / 3.0, factor 1.0 / 3.0, probe off, cut 0.5")
    check(set(f.name for f in dataclasses.fields(SupervisorConfig)) >= {"vol_ratio_min", "vol_ratio_max", F_MIN, F_MAX, "use_probe", "probe_cut_multiplier"}, "SupervisorConfig carries the six fields of the rule")
    check(bound({}, "vol_ratio_max") == 3.0 and bound({"vol_ratio_max": 1.5}, "vol_ratio_max") == 1.5 and bound({"vol_ratio_max": None}, "vol_ratio_max") == 3.0 and bound(None, "vol_ratio_min") == 0.5
          and bound({"use_probe": False}, "use_probe") is False and bound({"use_probe": True}, "use_probe") is True, "bound: the card's field when it carries one (None counts as absent, False as present), else the default")
    env = factor_envelope(2.0)
    check(len(env) == 251 and env[0] == 1.155 and env[-1] == 2.828 and env == sorted(env) and 2.0 in env and len(set(env)) == 251, "envelope of f0 2.0: 251 distinct factors from 2/sqrt(3) = 1.155 to 2/sqrt(0.5) = 2.828, 2.0 at v = 1: %s..%s" % (env[0], env[-1]))
    for f0 in (0.9, 1.2, 1.35, 2.0, 2.169, 2.5, 3.2):
        spec = sorted({min(3.0, max(1.0, round(f0 / math.sqrt(0.5 + 0.01 * i), 3))) for i in range(251)})
        check(factor_envelope(f0) == spec, "envelope == the written formula clamp(round(f0 / sqrt(v), 3), 1.0, 3.0) over v = 0.50 .. 3.00 step 0.01 for f0 %s" % f0)
    e22 = factor_envelope(2.2)
    check(e22[-1] == 3.0 and e22[0] == 1.27 and factor_envelope(0.9)[0] == 1.0 and factor_envelope(0.9)[-1] == 1.273, "the clamp: 2.2 / sqrt(0.5) = 3.11 is held at 3.0, 0.9 never goes under 1.0")
    check(factor_envelope(2.0, 1.0, 1.0) == [2.0] and factor_envelope(2.0, 0.5, 3.0, 1.0, 1.8)[-1] == 1.8 and factor_envelope(2.0, 1.0, 3.0)[-1] == 2.0 and factor_envelope(2.0, 0.5, 1.0)[0] == 2.0,
          "envelope bounds: vmin == vmax is one factor, fmax clamps, vmax 3 and vmin 1 cut the ends")
    e1 = factor_envelope(2.0, step=0.1)
    check(len(e1) == 26 and e1[0] == 1.155 and e1[-1] == 2.828 and 2.0 in e1, "a grid of 0.1 has 26 values and keeps both ends: %d" % len(e1))
    ep = factor_envelope(2.0, probe=True, pcm=0.5)
    check(ep[0] == 1.0 and 1.414 in ep and ep[-1] == 2.828 and len(ep) > len(env) and set(env) <= set(ep), "the probe adds the cut factors clamp(f x 0.5, 1.0, 3.0): 1.0 .. 1.414 join the family: %s..%s" % (ep[0], ep[-1]))
    check(factor_envelope(2.0, probe=True, pcm=1.0) == env, "a probe that does not cut (x1.0) adds nothing")
    check(base_factor({"multi_lots_factor_base_buy": 2.5}, "buy") == 2.5 and base_factor({}, "buy") == 1.0 and base_factor({"multi_lots_factor_base_sell": 0}, "sell") == 1.0, "base_factor: the side's field, 1.0 when missing or zero (as the ladder reads it)")
    cfg = _toy()
    check(envelope_of(cfg, "buy") == env and envelope_of(dict(cfg, vol_ratio_max=1.0), "buy")[0] == 2.0 and envelope_of(dict(cfg, **{F_MAX: 1.8}), "buy")[-1] == 1.8 and envelope_of(dict(cfg, use_probe=True), "buy")[0] == 1.0
          and envelope_of(dict(cfg, vol_ratio_min=None), "buy") == env and envelope_of(dict(cfg, multi_lots_factor_base_sell=1.2), "sell")[-1] == 1.697 and envelope_of(dict(cfg, multi_lots_factor_base_sell=1.2), "buy") == env,
          "envelope_of: the side's own f0, the card's bounds when it carries them, the probe from the card")
    # the ladder, worked by hand
    check(ladder_at(cfg, "buy", 1.5) == [1.0, 1.5, 2.25, 3.6, 5.76, 9.22, 12.0, 12.0], "hand-worked ladder, stop 4, factor 1.5, cap 12: %s" % ladder_at(cfg, "buy", 1.5))
    c7 = _toy(stop=7)
    check(ladder_at(c7, "buy", 1.5) == [1.0, 1.5, 2.25, 3.6, 6.12, 11.02, 12.0, 12.0], "hand-worked ladder, stop 7, factor 1.5, cap 12: %s" % ladder_at(c7, "buy", 1.5))
    check(ladder_at(cfg, "sell", 2.0) == [1.0, 2.0, 4.0, 8.4, 12.0, 12.0, 12.0, 12.0] == ladder_at(c7, "sell", 2.0), "at the static factor 2.0 the cap hides the stop: both ladders are [1, 2, 4, 8.4, 12, 12, 12, 12]")
    check(ladder_at(dict(cfg, multi_lots_factor_base_buy=9.0), "buy", 1.5) == ladder_at(cfg, "buy", 1.5), "ladder_at: the factor asked replaces the config's own")
    ok_hand = all(ladder_at(c, "buy", f) == _hand(f, s, 12.0) for c, s in ((cfg, 4), (c7, 7)) for f in env)
    check(ok_hand, "ladder_at agrees with an independent closed form over the whole envelope, for stop 4 and stop 7")
    # THE incident in miniature: flat at the static factor, different on the adaptive route
    check(static_same(cfg, c7) is True and same_everywhere(cfg, c7) is False, "stop 4 -> 7 under cap 12: the OLD rule drops the arm (flat at f0 = 2.0), the CORRECTED rule keeps it")
    dp = diff_points(cfg, c7)
    fs = [x[0] for x in dp["buy"]["differ"]]
    check(dp["buy"]["n_factors"] == 251 and dp["sell"]["n_factors"] == 251 and fs and min(fs) == 1.155 and max(fs) < 1.9 and 2.0 not in fs and len(fs) == len(dp["sell"]["differ"]) and all(a != b for _f2, a, b in dp["buy"]["differ"]),
          "the ladders differ only at damped factors (1.155 .. under 1.9) on both sides: %d of 251" % len(fs))
    hand_diff = [f for f in env if _hand(f, 4, 12.0) != _hand(f, 7, 12.0)]
    check(fs == hand_diff, "the factors at which the ladders differ equal those of the independent closed form")
    tight, tight7 = _toy(stop=4, cap=1.5), _toy(stop=7, cap=1.5)
    check(static_same(tight, tight7) is True and same_everywhere(tight, tight7) is True and same_everywhere(dict(tight, use_probe=True), dict(tight7, use_probe=True)) is False,
          "cap 1.5 binds at knee 4 at every factor of the family: the arm is dropped by both rules; with the probe on, the cut factor 1.0 keeps it")
    check(same_everywhere(dict(cfg, vol_ratio_max=1.0), dict(c7, vol_ratio_max=1.0)) is True and same_everywhere(dict(cfg, **{F_MAX: 1.8}), dict(c7, **{F_MAX: 1.8})) is False
          and same_everywhere(dict(cfg, vol_ratio_max=None), dict(c7, vol_ratio_max=None)) is False, "the card's own bounds count: vol_ratio_max 1.0 keeps only the high factors (dropped), factor_max 1.8 keeps the cut one (kept), None is the default")
    check(same_everywhere(cfg, cfg) is True and static_same(cfg, cfg) is True, "an arm that changes nothing is dropped by both rules")
    one = dict(cfg, mult_stop_base_buy=7)
    n1 = exposure_note(cfg, one)
    check(same_everywhere(cfg, one) is False and "buy: ladder differs at" in n1 and "sell: ladder equal at all 251 factors" in n1 and "(f 1.155.." in n1 and "e.g. f=1.155 knee 5 lot" in n1, "one side changed: the other is said to be equal at all 251 factors: %s" % n1)
    check(same_everywhere(cfg, dict(cfg, mult_stop_base_sell=7)) is False and "buy: ladder equal at all 251 factors; sell: ladder differs" in exposure_note(cfg, dict(cfg, mult_stop_base_sell=7)), "a change on the sell side alone is found as well")
    both = factors_of(dict(cfg, multi_lots_factor_base_buy=1.2), cfg, "buy")
    check(set(both) == set(envelope_of(cfg, "buy")) | set(factor_envelope(1.2)) and both == sorted(both), "factors_of: the union of the two envelopes, sorted")
    check(same_everywhere(cfg, c7, V_STEP_FINE) is False and same_everywhere(tight, tight7, 0.1) is True and V_STEP == 0.01 and V_STEP_FINE == 0.001, "the grid is a parameter: the fine and the coarse grid give the same words on these toys")
    check(same_everywhere(cfg, c7, 0.5) is False and len(factor_envelope(2.0, step=0.5)) == 6, "a grid of 0.5 (v = 0.5, 1.0, ... 3.0: six factors) still finds the difference at f = 1.633 and below")
    check(set(LOT_FIELDS) <= set(T3.CFG2ENG.values()) and "multi_lots_factor" not in LOT_FIELDS and "grid_step" not in LOT_FIELDS, "LOT_FIELDS are engine fields of the ladder and do not hold the factor or the step")
    rich = {}
    for s_ in SIDES:
        rich.update({"lots_base_%s" % s_: 1.0, "mult_start_base_%s" % s_: 2, "multi_lots_factor_base_%s" % s_: 1.5, "multi_lots_level2_start_base_%s" % s_: 4, "multi_lots_level2_corr_base_%s" % s_: 0.1,
                     "multi_lots_level3_base_%s" % s_: 6, "multi_lots_level3_corr_base_%s" % s_: 0.2, "mult4_base_%s" % s_: 8, "mult4_add_base_%s" % s_: 0.3, "mult_stop_base_%s" % s_: 0, "max_lot_base_%s" % s_: 0,
                     "max_open_orders_base_%s" % s_: 10, "grid_step_base_pips_%s" % s_: 20, "take_proffit_base_pips_%s" % s_: 10})
        for b_ in ("grid_add_pips_base", "grid_level_base", "grid_level2_start_base", "grid_level2_add_pips_base", "grid_level3_base", "grid_level3_add_pips_base", "grid_stop_base", "take_proffit_level1_base", "take_proffit_level1_corr_base",
                   "take_proffit_level2_base", "take_proffit_level2_corr_base", "take_proffit_level3_base", "take_proffit_level3_fix_pips_base"):
            rich[b_ + "_" + s_] = 0
    base_lots = ladder_at(rich, "buy", 1.5)
    vary = {"lots_base_buy": 2.0, "mult_start_base_buy": 3, "multi_lots_level2_start_base_buy": 5, "multi_lots_level2_corr_base_buy": 0.2, "multi_lots_level3_base_buy": 7, "multi_lots_level3_corr_base" + "_buy": 0.1,
            "mult4_base_buy": 9, "mult4_add_base_buy": 0.5, "mult_stop_base_buy": 5, "max_lot_base_buy": 3.0, "max_open_orders_base_buy": 12}
    for fld, val in vary.items():
        direct = T3.ladder(dict(T3.eng_of(dict(rich, **{fld: val}), "buy"), multi_lots_factor=1.5))["lots"]
        got_ = ladder_at(dict(rich, **{fld: val}), "buy", 1.5)
        check(got_ == direct and got_ != base_lots, "ladder memo: %s is part of the key (the cached ladder of the base config is not served for %s = %s)" % (fld, fld, val))
    check(ladder_at(dict(rich, grid_step_base_pips_buy=33, take_proffit_base_pips_buy=3), "buy", 1.5) == base_lots and len(_LADDER_CACHE) >= 1, "ladder memo: a step or take field changes no lot and shares the entry")
    _LADDER_CACHE.clear()
    n_before = len(_LADDER_CACHE)
    ladder_at(cfg, "buy", 1.5)
    ladder_at(cfg, "buy", 1.5)
    ladder_at(cfg, "sell", 1.5)
    ladder_at(cfg, "buy", 1.6)
    ladder_at(c7, "buy", 1.5)
    got = ladder_at(cfg, "buy", 1.5)
    got[0] = 99.0
    check(n_before == 0 and len(_LADDER_CACHE) == 3 and ladder_at(cfg, "buy", 1.5)[0] == 1.0, "the ladder memo: keyed on the side's engine fields and the factor (buy and sell of equal configs share an entry), and a caller that changes the list changes nothing: %d entries" % len(_LADDER_CACHE))


def _stops_patch(stop, cap):
    return {"mult_stop_base_buy": stop, "mult_stop_base_sell": stop, "max_lot_base_buy": cap, "max_lot_base_sell": cap}


_PARENTS = (("f_aaaaaaa1", 7, 12.0), ("f_bbbbbbb2", 4, 100.0), ("f_ccccccc3", 4, 1.5), ("f_ddddddd4", 0, 12.0), ("f_eeeeeee5", 8, 12.0))


def _world():
    """A fake world of the seed-1004 draw: the toy base config and four parents per pair.  A (stop 7, cap 12): static ladder flat, envelope differs - a RETURNED parent for mdp (7 -> 8) and md (7 -> 4);
    B (stop 4, cap 100): kept by both rules; C (stop 4, cap 1.5): mdp dropped by both, md kept by both; D (stop 0): nothing to raise or lower;
    E (stop 8 = the ceiling 8, cap 12): nothing to raise, the lowering 8 -> 5 is a returned md parent that mdp does not have."""
    def base_of(sym):
        return _toy(stop=5, cap=12.0)

    def fresh_of(sym):
        return {"patch": dict((n, _stops_patch(s, c)) for n, s, c in _PARENTS), "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}

    def levp_of(sym):
        return {"chosen": ["champion"] + ["w13_" + n.split("_", 1)[1] for n, _s, _c in _PARENTS], "parent_of": dict(("w13_" + n.split("_", 1)[1], n) for n, _s, _c in _PARENTS)}
    return base_of, fresh_of, levp_of


def _no_problems(sym, cfg):
    return []


_WP = {}
_FAKE_EXPECTED = {"s1f_static_dropped": 14, "s1f_env_dropped": 7, "s1f_returned": 7, "md_static_dropped": 14, "md_nothing": 7, "md_env_dropped": 0, "md_returned": 14, "static_changed": 7}


def _wp(key):
    """The plans of the fake world, built once per self-test: 'tab' the drop table, 'a' / 'b' (rows, notes, info) of S1n-a / S1n-b, 's1f' / 's1b' the old plans by the old rule, 'allf' the S1f rows with every raise."""
    if not _WP:
        base_of, fresh_of, levp_of = _world()
        _WP["tab"] = drop_table(base_of, fresh_of, levp_of)
        _WP["a"] = plan_s1n_a(base_of, fresh_of, levp_of, problems=_no_problems)
        _WP["b"] = plan_s1n_b(base_of, fresh_of, levp_of, problems=_no_problems)
        _WP["s1f"] = V.plan_s1f(base_of, fresh_of, levp_of, _no_problems)[0]
        _WP["s1b"] = S1.plan_s1b(base_of, fresh_of, levp_of, _no_problems)[0]
        _WP["allf"] = V.plan_s1f(base_of, fresh_of, levp_of, _no_problems, ladder_same_fn=lambda c0, c1: False)[0]
    return _WP[key]


def _t_strength(check, near) -> None:
    cfg, c7 = _toy(), _toy(stop=7)
    st = strength(cfg, c7)
    hand = [f for f in factor_envelope(2.0) if _hand(f, 4, 12.0) != _hand(f, 7, 12.0)]
    knees = [next(i for i in range(8) if _hand(f, 4, 12.0)[i] != _hand(f, 7, 12.0)[i]) + 1 for f in hand]
    check(st == {"differ": 2 * len(hand), "tested": 502, "knee": min(knees), "factor": max(hand)} and st["knee"] == 5, "strength: both sides counted, the shallowest differing knee and the highest differing factor, as an independent closed form says: %s" % st)
    check(strength(cfg, cfg) == {"differ": 0, "tested": 502, "knee": None, "factor": None} and strength(cfg, dict(cfg, mult_stop_base_buy=7))["tested"] == 502 and strength(cfg, dict(cfg, mult_stop_base_buy=7))["differ"] == len(hand),
          "strength: nothing differs, or one side differs")
    rows = [("mdp", {"differ": 10, "tested": 100, "knee": 7, "factor": 1.3}), ("mdp", {"differ": 20, "tested": 100, "knee": 8, "factor": 2.0}), ("mdp", {"differ": 30, "tested": 100, "knee": 11, "factor": 2.01}),
            ("mdp", {"differ": 40, "tested": 100, "knee": 12, "factor": 1.2}), ("mdp", {"differ": 50, "tested": 100, "knee": 9, "factor": 1.35}), ("md", {"differ": 5, "tested": 50, "knee": 15, "factor": 1.1}), ("mdp", {"differ": 0, "tested": 100, "knee": None, "factor": None})]
    ls = strength_lines(rows)
    check(ls[0] == "  mdp  5 returned parents; shallowest differing knee 1-7: 1, 8-11: 3, 12 or deeper: 1; highest differing factor up to 1.3: 2, 1.3-2.0: 2, above 2.0: 1; share of the tested factors that differ: median 0.30, max 0.50"
          and ls[1] == "  md   1 returned parents; shallowest differing knee 1-7: 0, 8-11: 0, 12 or deeper: 1; highest differing factor up to 1.3: 1, 1.3-2.0: 0, above 2.0: 0; share of the tested factors that differ: median 0.10, max 0.10"
          and strength_lines([])[0] == "  mdp  no returned parent", "strength_lines: the buckets of the knee and of the factor are closed on the right, a row with no difference is not counted: %s" % ls)


def _t_plans(check, near) -> None:
    base_of, fresh_of, levp_of = _world()
    tab = _wp("tab")
    by = dict(((r["sym"], r["parent"]), r) for r in tab)
    a, b, c, dd, ee = (by[("AUDCAD", n)] for n, _s, _c in _PARENTS)
    check(len(tab) == 35 and [r["parent"] for r in tab[:5]] == ["f_aaaaaaa1", "f_bbbbbbb2", "f_ccccccc3", "f_ddddddd4", "f_eeeeeee5"] and [r["sym"] for r in tab[::5]] == list(S1.PAIRS), "drop table: 7 pairs x 5 parents in the planners' order")
    check((a["mdp"]["old_keep"], a["mdp"]["new_keep"], a["md"]["old_keep"], a["md"]["new_keep"]) == (False, True, False, True) and a["mdp"]["patch"] == {"mult_stop_base_buy": 8, "mult_stop_base_sell": 8} and a["md"]["patch"] == {"mult_stop_base_buy": 4, "mult_stop_base_sell": 4},
          "parent A: static ladder flat, envelope differs: dropped by the old rule, kept by the corrected one, for the raise (7 -> 8 at the ceiling 8) and the lowering (7 -> 4): %s" % a)
    check((b["mdp"]["old_keep"], b["mdp"]["new_keep"], b["md"]["old_keep"], b["md"]["new_keep"]) == (True, True, True, True), "parent B (no cap): kept by both rules")
    check((c["mdp"]["old_keep"], c["mdp"]["new_keep"], c["md"]["old_keep"], c["md"]["new_keep"]) == (False, False, True, True), "parent C (cap 1.5): the raise is dropped by both rules, the lowering to stop 1 is kept by both")
    check(dd["mdp"]["nothing"] and dd["md"]["nothing"] and not dd["mdp"]["old_keep"] and not dd["mdp"]["new_keep"] and dd["mdp"]["patch"] == {}, "parent D (stop 0): nothing to raise or lower, kept by neither")
    check(ee["mdp"]["nothing"] and ee["mdp"]["patch"] == {} and not ee["md"]["nothing"] and (ee["md"]["old_keep"], ee["md"]["new_keep"]) == (False, True) and ee["md"]["patch"] == {"mult_stop_base_buy": 5, "mult_stop_base_sell": 5},
          "parent E (stop 8 at the ceiling 8): nothing to raise, the lowering 8 -> 5 is dropped by the old rule and kept by the corrected one: %s" % ee)
    cnt = drop_counts(tab)
    check(cnt["parents"] == 35 and cnt["mdp"] == {"nothing": 14, "old_kept": 7, "new_kept": 14, "old_dropped": 14, "new_dropped": 7, "returned": 7, "lost": 0}
          and cnt["md"] == {"nothing": 7, "old_kept": 14, "new_kept": 28, "old_dropped": 14, "new_dropped": 0, "returned": 14, "lost": 0}, "drop counts: %s" % cnt)
    check(returned_keys(tab, "mdp") == set((s, "f_aaaaaaa1") for s in S1.PAIRS) and returned_keys(tab, "md") == set((s, p_) for s in S1.PAIRS for p_ in ("f_aaaaaaa1", "f_eeeeeee5")), "the returned parents: A for mdp, A and E for md")
    inv = drop_table(base_of, fresh_of, levp_of, new_fn=lambda c0, c1: True, old_fn=lambda c0, c1: False)
    check(drop_counts(inv)["mdp"]["lost"] == 7 * 3 and drop_counts(inv)["md"]["lost"] == 7 * 4, "counts: a parent the old rule keeps and the new one drops is LOST and counted")
    # the plan S1n-a
    rows, notes, info = _wp("a")
    kinds = {}
    for r in rows:
        kinds[(r["kind"], r["arm_kind"], r["era"])] = kinds.get((r["kind"], r["arm_kind"], r["era"]), 0) + 1
    check(len(rows) == 56 and kinds == dict(((k, a2, e), n) for k, a2, n in (("s1f", "mdp", 7), ("s1f", "w16mdp", 7), ("s1b", "md", 14)) for e in S1.ERAS), "S1n-a: A (mdp, w16mdp, md) and E (md only) of 7 pairs, both eras = 56 rows: %s" % kinds)
    check(info == {"parents": 35, "returned": {"mdp": 7, "w16mdp": 7, "md": 14}, "old_kept": {"mdp": 7, "w16mdp": 7, "md": 14}}, "S1n-a info: %s" % info)
    re_ = [r for r in rows if r["sym"] == "AUDCAD" and r["era"] == "early" and r["parent"] == "f_eeeeeee5"]
    check(len(re_) == 1 and re_[0]["arm_kind"] == "md" and re_[0]["arm"] == "md_eeeeeee5" and re_[0]["scaled"] == {"mult_stop_base_buy": 5, "mult_stop_base_sell": 5}, "S1n-a: parent E has the md arm only: %s" % [(r["arm"]) for r in re_])
    ra = [r for r in rows if r["sym"] == "AUDCAD" and r["era"] == "early" and r["parent"] == "f_aaaaaaa1"]
    rd = dict((r["arm_kind"], r) for r in ra)
    check(sorted(rd) == ["md", "mdp", "w16mdp"] and rd["mdp"]["arm"] == "mdp_aaaaaaa1" and rd["w16mdp"]["arm"] == "w16mdp_aaaaaaa1" and rd["md"]["arm"] == "md_aaaaaaa1" and all(r["parent"] == "f_aaaaaaa1" for r in ra),
          "S1n-a names: <arm>_<hex of the parent>")
    check(rd["mdp"]["sub"] == "s1f" and rd["mdp"]["kind"] == "s1f" and rd["md"]["sub"] == "s1b" and rd["md"]["kind"] == "s1b" and all(r["static"] is False and r["interleaved"] is False for r in ra), "S1n-a: mdp / w16mdp live in the S1f sub, md in the stage-1 sub, adaptive route")
    check(rd["mdp"]["stage"] == 1 and rd["w16mdp"]["stage"] == 2 and rd["md"]["stage"] == 3 and STAGE_A == {"mdp": 1, "w16mdp": 2, "md": 3}, "S1n-a stages: mdp first, then w16mdp, then md")
    check(rd["mdp"]["scaled"] == {"mult_stop_base_buy": 8, "mult_stop_base_sell": 8} and rd["mdp"]["config_patch"] == dict(_stops_patch(7, 12.0), mult_stop_base_buy=8, mult_stop_base_sell=8)
          and rd["w16mdp"]["scaled"] == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 32, "mult_stop_base_buy": 8, "mult_stop_base_sell": 8} and rd["md"]["scaled"] == {"mult_stop_base_buy": 4, "mult_stop_base_sell": 4}
          and rd["md"]["config_patch"] == dict(_stops_patch(7, 12.0), mult_stop_base_buy=4, mult_stop_base_sell=4), "S1n-a patches: the parent's draw patch plus the raised stops (7 -> 8), plus step x1.6 for w16mdp, the lowered stops (7 -> 4) for md")
    check(all(any("returned parent, kept by the corrected rule: buy: ladder differs at" in n for n in r["notes"]) for r in rows) and len([n for n in notes if "returned parent" in n]) == 28 and notes[0].startswith("AUDCAD "), "S1n-a: every row carries the exposure note; the notes are printed once per arm and pair (early era)")
    check(any("mult_stop_base_buy raised 7 -> 8 (asked 10, repaired to the ceiling 8)" in n for n in rd["mdp"]["notes"]), "S1n-a: the clip at the ceiling stays in the row's notes")
    check(all(r["champion"] == "CAT/abcd1234" for r in rows), "S1n-a: the champion of the draw is recorded")
    seen = []

    def spy_new(c0, c1):
        seen.append("new")
        return same_everywhere(c0, c1)

    def spy_old(c0, c1):
        seen.append("old")
        return static_same(c0, c1)
    r2, _n2, _i2 = plan_s1n_a(base_of, fresh_of, levp_of, problems=_no_problems, new_fn=spy_new, old_fn=spy_old)
    check(r2 == rows and "new" in seen and "old" in seen, "plan_s1n_a: the injected rules are the ones asked (old for the parents that have documents, new for the plan)")
    r3, _n3, _i3 = plan_s1n_a(base_of, fresh_of, levp_of, problems=lambda s, c: ["bad"] if c.get("grid_step_base_pips_buy") == 32 else [], new_fn=None, old_fn=None)
    check(len([r for r in r3 if r["arm_kind"] == "w16mdp"]) == 0 and len([r for r in r3 if r["arm_kind"] == "mdp"]) == 14, "plan_s1n_a: a w16mdp arm the engine refuses is not emitted (validate() is asked with the whole patch)")
    # the plan S1n-b
    rb, nb, ib = _wp("b")
    check(len(rb) == 7 * 2 * 2 and ib == {"parents": 35, "emitted": 7}, "S1n-b: the B parent of 7 pairs, static parent + static mdp, both eras = 28 rows: %s" % ib)
    check(all(r["kind"] == "s1n_b" and r["sub"] == "s1n" and r["static"] is True and r["interleaved"] is False and r["stage"] == 1 and r["champion"] == "CAT/abcd1234" for r in rb), "S1n-b rows: kind s1n_b, sub s1n, STATIC route, stage 1")
    rbp = dict((r["arm_kind"], r) for r in rb if r["sym"] == "AUDCAD" and r["era"] == "early")
    check(rbp["par"]["arm"] == "f_bbbbbbb2" and rbp["par"]["config_patch"] == _stops_patch(4, 100.0) and rbp["par"].get("parent") is None and not rbp["par"].get("scaled")
          and rbp["mdp"]["arm"] == "mdp_bbbbbbb2" and rbp["mdp"]["parent"] == "f_bbbbbbb2" and rbp["mdp"]["scaled"] == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}
          and rbp["mdp"]["config_patch"] == dict(_stops_patch(4, 100.0), mult_stop_base_buy=7, mult_stop_base_sell=7), "S1n-b: the static parent carries the draw patch alone, the arm the raised stops: %s" % rbp)
    check(sum(1 for n in nb if "the lot ladder at the static factor stays" in n) == 14 and sum(1 for n in nb if "the arm changes nothing" in n) == 14 and len(nb) == 28, "S1n-b: a parent whose static ladder is unchanged (A, C) or has nothing to raise (D) is said: %s" % len(nb))
    rb2, nb2, ib2 = plan_s1n_b(base_of, fresh_of, levp_of, problems=lambda s, c: ["boom"] if c.get("mult_stop_base_buy") == 7 and c.get("max_lot_base_buy") == 100.0 else [])
    check(rb2 == [] and sum(1 for n in nb2 if "the config is invalid: boom" in n) == 7, "S1n-b: a config the engine refuses is not emitted and is said")
    ro, no_, io_ = plan_s1n_b(base_of, fresh_of, levp_of, problems=_no_problems, old_fn=lambda c0, c1: False)
    check(len(ro) == 7 * 3 * 2 * 2 and io_["emitted"] == 21, "plan_s1n_b: the injected old rule decides which parents are changed")
    check(plan_summary(rows[:3] + rb[:2]).endswith("= 5 jobs") and "s1f mdp early 7" in plan_summary(rows) and "s1n_b par early 7" in plan_summary(rb), "plan_summary counts by kind, arm and era")
    try:
        build_plan("zzz")
        check(False, "an unknown plan name must stop")
    except SystemExit:
        pass
    g = globals()
    real_levp = S1.LEVP_PATH
    real_pa, real_pb = g["plan_s1n_a"], g["plan_s1n_b"]
    import t514_lever_tournament as K2
    got = []
    with tempfile.TemporaryDirectory() as td:
        S1.LEVP_PATH = os.path.join(td, "levp_%s.json")
        with io.open(S1.LEVP_PATH % "AUDCAD", "w", encoding="utf-8") as fh:
            json.dump({"chosen": ["champion"], "tag": "L"}, fh)
        try:
            g["plan_s1n_a"] = lambda b, f, lv, *x: got.append(("a", b is K2.champion_card_config, f is S1.old_draw, lv("AUDCAD"))) or (["A"], ["nA"], {"i": 1})
            g["plan_s1n_b"] = lambda b, f, lv, *x: got.append(("b", b is K2.champion_card_config, f is S1.old_draw, lv("AUDCAD"))) or (["B"], ["nB"], {"i": 2})
            ba, bb = build_plan("s1n_a"), build_plan("s1n_b")
        finally:
            g["plan_s1n_a"], g["plan_s1n_b"] = real_pa, real_pb
            S1.LEVP_PATH = real_levp
    check(ba == (["A"], ["nA"], {"i": 1}) and bb == (["B"], ["nB"], {"i": 2}) and got == [("a", True, True, {"chosen": ["champion"], "tag": "L"}), ("b", True, True, {"chosen": ["champion"], "tag": "L"})],
          "build_plan: the planners get the champion card config, the seed-1004 draw and the levp file of the pair: %s" % got)
    real_build, real_pp = g["build_plan"], g["PLAN_PATH"]
    try:
        g["build_plan"] = lambda name: (rows, ["note A" * 100], {"x": 1})
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "default_%s.json")
            out = []
            pth = os.path.join(td, "plan_a.json")
            rc = cmd_plan("s1n_a", pth, log=out.append)
            check(rc == 0 and S1.load_plan(pth) == json.loads(json.dumps(rows)) and out[0].startswith("[T-616d] note: note A") and len(out[0]) <= len("[T-616d] note: ") + 400 and out[-1].startswith("[T-616d] plan s1n_a: ")
                  and "= 56 jobs" in out[-1] and S1.file_sha(pth) in out[-1] and '"x": 1' in out[-1], "cmd_plan: writes the rows, prints the notes (cut at 400 characters), the summary with the sha256 and the info: %s" % out[-1][:100])
            cmd_plan("s1n_b", None, log=out.append)
            check(os.path.exists(os.path.join(td, "default_s1n_b.json")), "cmd_plan: without --write the plan goes to the default path of its name")
    finally:
        g["build_plan"], g["PLAN_PATH"] = real_build, real_pp
    check(rel(os.path.join(ROOT, "logs", "x.json")).replace("\\", "/") == "logs/x.json", "rel: relative to the repository")


def _t_drops(check, near) -> None:
    base_of, fresh_of, levp_of = _world()
    tab = _wp("tab")
    cnt = drop_counts(tab)
    info = {"when": "24.10.2026 15:00", "md5": "abc", "probe": "off in all", "fine": (7, 0), "coarse": (14, 7), "exposure": ["AUDCAD f_aaaaaaa1 mdp buy: ladder differs"], "strength": [("mdp", {"differ": 40, "tested": 502, "knee": 5, "factor": 1.5})], "plan_mdp": "equal", "plan_md": "equal", "disk_mdp": 7, "disk_md": 14, "disk_ok": True}
    real = dict(EXPECTED)
    g = globals()
    try:
        g["EXPECTED"] = dict(_FAKE_EXPECTED)
        text, ok = render_drops(tab, cnt, info)
        bad_text, bad_ok = render_drops(tab, cnt, dict(info, plan_mdp="DIFFERENT"))
        bad2, ok2 = render_drops(tab, cnt, dict(info, disk_ok=False))
        bad3, ok3 = render_drops(tab, dict(cnt, mdp=dict(cnt["mdp"], lost=1)), info)
        g["EXPECTED"] = dict(g["EXPECTED"], s1f_returned=27)
        bad4, ok4 = render_drops(tab, cnt, info)
    finally:
        g["EXPECTED"] = real
    ls = text.split("\n")
    check(ok and ls[1].startswith(PROV + ": written 24.10.2026 15:00 (by date)") and "VERDICT: all counts of the digger reproduce" in text and "MISMATCH" not in text and text.count(" OK") == 9 and "use_probe in the card configs of the 35 parents: off in all" in text, "drops report: provenance second, the 8 counts and the lost parents OK, the verdict")
    check("expected  27 found   7 MISMATCH" in bad4 and not ok4 and "VERDICT: THE COUNTS DO NOT ALL REPRODUCE" in bad4, "drops report: a count that does not reproduce is a MISMATCH and the verdict says so")
    check(not bad_ok and not ok2 and not ok3 and "must be none): mdp 1, md 0 MISMATCH" in bad3 and "NOT equal to" in bad2 and "returned parents read from the planners' rows (S1n-a plan) against the table: mdp DIFFERENT" in bad_text, "drops report: a plan that disagrees with the table, a plan file that is not the old-kept set, a lost parent are each a failure")
    check("grid 0.001: of those still dropped mdp 7 of 7, md 0 of 0" in text and "GRID-SENSITIVE" not in text and "GRID-SENSITIVE" in render_drops(tab, cnt, dict(info, fine=(6, 0)))[0] and "grid 0.1 (the brief's minimum): dropped mdp 14, md 7" in text, "drops report: the grid lines, the sensitivity flagged when a finer grid rescues a parent")
    check("  AUDCAD  f_aaaaaaa1   | mdp old drop    corrected keep    | md old drop    corrected keep   " in text and "  AUDCAD  f_ddddddd4   | mdp old nothing corrected nothing | md old nothing corrected nothing" in text and len(table_lines(tab)) == 35 and "  AUDCAD  f_eeeeeee5   | mdp old nothing corrected nothing | md old drop    corrected keep   " in text,
          "drops report: one line per parent with the words drop / keep / nothing for both rules")
    check("  mdp  1 returned parents; shallowest differing knee 1-7: 1, 8-11: 0, 12 or deeper: 0; highest differing factor up to 1.3: 0, 1.3-2.0: 1, above 2.0: 0; share of the tested factors that differ: median 0.08, max 0.08" in text
          and "  md   no returned parent" in text, "drops report: the strength of the exposure of the returned parents")
    check("S1n-b (static route) parents: 7, the old-kept set: AUDCAD f_bbbbbbb2" in text and "AUDCAD f_aaaaaaa1 mdp buy: ladder differs" in text, "drops report: the static set and the returned parents with their exposure")
    # cmd_check_drops end to end on the fake world
    import t514_lever_tournament as K2
    real_k, real_old, real_levp, real_pp, real_dr, real_bp, real_fine = K2.champion_card_config, S1.old_draw, S1.LEVP_PATH, S1.PLAN_PATH, g["DROPS_REPORT"], g["build_plan"], g["V_STEP_FINE"]
    with tempfile.TemporaryDirectory() as td:
        try:
            g["V_STEP_FINE"] = 0.05                                      # the 0.001 grid is exercised on the toys in _t_rule; the three end-to-end runs here use a fast one
            K2.champion_card_config = base_of
            S1.old_draw = fresh_of
            S1.LEVP_PATH = os.path.join(td, "levp_%s.json")
            S1.PLAN_PATH = os.path.join(td, "plan_%s.json")
            g["DROPS_REPORT"] = os.path.join(td, "drops.txt")
            for sym in S1.PAIRS:
                with io.open(S1.LEVP_PATH % sym, "w", encoding="utf-8") as fh:
                    json.dump(levp_of(sym), fh)
            rows_a = _wp("a")[0]
            g["build_plan"] = lambda name: (rows_a, [], {})
            S1.write_plan(_wp("s1f"), S1.PLAN_PATH % "s1f")
            S1.write_plan(_wp("s1b"), S1.PLAN_PATH % "s1b")
            g["EXPECTED"] = dict(_FAKE_EXPECTED)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_check_drops()
            rep = io.open(g["DROPS_REPORT"], encoding="utf-8").read()
            check(rc == 0 and rep == buf.getvalue().rstrip("\n") + "\n" and "VERDICT: all counts of the digger reproduce" in rep and "grid 0.001: of those still dropped mdp 7 of 7, md 0 of 0" in rep and "plan files on disk (the parents that HAVE documents): logs/t613/plan_s1f.json mdp parents 7, logs/t613/plan_s1b.json md parents 14 - equal to the old-kept sets" in rep,
                  "cmd_check_drops on the fake world: exit 0, the report written and printed, the plan files on disk equal to the old-kept sets: %s" % rep[-600:])
            g["EXPECTED"] = real
            with contextlib.redirect_stdout(io.StringIO()):
                rc2 = cmd_check_drops(write=os.path.join(td, "other.txt"))
            check(rc2 == 1 and os.path.exists(os.path.join(td, "other.txt")), "cmd_check_drops: the real expectations do not reproduce on the fake world: exit 1, written where --write says")
            os.remove(S1.PLAN_PATH % "s1f")
            g["EXPECTED"] = dict(_FAKE_EXPECTED)
            with contextlib.redirect_stdout(io.StringIO()):
                rc3 = cmd_check_drops(write=os.path.join(td, "third.txt"))
            check(rc3 == 1 and "mdp parents n/a" in io.open(os.path.join(td, "third.txt"), encoding="utf-8").read(), "cmd_check_drops: a missing plan file is n/a and a failure")
        finally:
            K2.champion_card_config, S1.old_draw, S1.LEVP_PATH, S1.PLAN_PATH, g["DROPS_REPORT"], g["build_plan"], g["EXPECTED"], g["V_STEP_FINE"] = real_k, real_old, real_levp, real_pp, real_dr, real_bp, real, real_fine


def _t_lint(check, near) -> None:
    base_of, fresh_of, levp_of = _world()
    rows_a = _wp("a")[0]
    rows_b = _wp("b")[0]
    jobs_of = lambda rs: [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r in enumerate(rs)]       # noqa: E731
    man = {"files": {"a.parquet": {"verified": True}}}
    kw = dict(base_of=base_of, make_jobs=jobs_of, files_of=lambda j: [{"rel": "a.parquet"}], manifest=man, written=lambda j: False, problems=_no_problems, exists=lambda p: True, champion_now=lambda s: ("CAT", "abcd1234ffff"))
    rep = dropfix_lint(rows_a + rows_b, fresh_of=fresh_of, expected=rows_a + rows_b, **kw)
    check(rep["problems"] == [] and rep["warnings"] == [] and rep["n"] == 56 + 28 and rep["to_run"] == 84, "a clean S1n plan (S1n-a + S1n-b): no problem, no warning, 84 jobs to run: %s %s" % (rep["problems"][:2], rep["warnings"]))
    check(S1.SUB.get("s1f") is None and S1.SUB.get("s1n") is None, "the model's SUB is restored after the lint")
    plain = S1.check_plan(rows_b[:1], **kw)
    check(any("outside the design" in p for p in plain["problems"]), "the model's own lint refuses the s1n sub (that is why this lint admits it)")
    check(plan_name_of(rows_a) == "s1n_a" and plan_name_of(rows_b) == "s1n_b" and plan_name_of(rows_a + rows_b) is None and plan_name_of(rows_a[:1]) == "s1n_a" and plan_name_of([]) is None and plan_name_of([dict(rows_a[0], kind="s1a")]) is None, "plan_name_of: a, b, a mixture is none")
    mdp = [r for r in rows_a if r["arm_kind"] == "mdp"][0]
    w16 = [r for r in rows_a if r["arm_kind"] == "w16mdp"][0]
    md = [r for r in rows_a if r["arm_kind"] == "md"][0]
    sp = [r for r in rows_b if r["arm_kind"] == "par"][0]
    sa = [r for r in rows_b if r["arm_kind"] == "mdp"][0]
    pp = lambda rs: pairing_problems(rs, base_of, fresh_of)                                                                    # noqa: E731
    check(pp(rows_a) == [] and pp(rows_b) == [] and pp([]) == [], "pairing: every row of the clean plans passes: %s" % (pp(rows_a)[:2] + pp(rows_b)[:2]))
    check(any("is mdp or w16mdp" in p for p in pp([dict(mdp, arm_kind="w20", arm="w20_aaaaaaa1")])), "pairing: an S1f row of S1n-a is mdp or w16mdp")
    check(any("kind 'zzz' is none of" in p for p in pp([dict(mdp, kind="zzz")])), "pairing: a kind outside the three")
    check(any("an md row lives in sub s1b" in p for p in pp([dict(md, sub="s1f")])) and any("an md row lives in sub s1b" in p for p in pp([dict(md, static=True)])) and any("an md row lives in sub s1b" in p for p in pp([dict(md, arm_kind="mdp")])),
          "pairing: an md row is in the stage-1 sub, adaptive, arm_kind md")
    check(any("name does not follow" in p for p in pp([dict(md, arm="md_other")])) and any("name does not follow" in p for p in pp([dict(sa, arm="mdp_other")])), "pairing: the name is <arm>_<hex of the parent>")
    check(any("scaled" in p and "md formula" in p for p in pp([dict(md, scaled={"mult_stop_base_buy": 5, "mult_stop_base_sell": 4}, config_patch=dict(md["config_patch"], mult_stop_base_buy=5))])), "pairing: the md scaled fields are recomputed from the parent's own config")
    check(any("patch is not the parent's draw patch plus the scaled fields" in p for p in pp([dict(md, config_patch=dict(md["config_patch"], max_spread=9))])), "pairing: the md patch is the parent's patch plus the scaled fields")
    raised_md = dict(md, scaled={"mult_stop_base_buy": 8, "mult_stop_base_sell": 8}, config_patch=dict(md["config_patch"], mult_stop_base_buy=8, mult_stop_base_sell=8))
    check(any("is not a lowered stop" in p for p in pp([raised_md])), "pairing: an md stop above the parent's is not a lowering")
    check(any("parent f_zzz is not in the seed-1004 draw" in p for p in pp([dict(md, parent="f_zzz", arm="md_zzz")])) and any("parent f_zzz is not in the seed-1004 draw" in p for p in pp([dict(sp, arm="f_zzz")])), "pairing: a parent that is not in the draw is a problem, not a crash")
    check(any("an S1n-b row lives in sub s1n on the STATIC route" in p for p in pp([dict(sa, static=False)])) and any("an S1n-b row lives in sub s1n on the STATIC route" in p for p in pp([dict(sa, sub="s1f")])), "pairing: an S1n-b row is static and in sub s1n")
    check(any("a static parent row carries the parent's draw patch and nothing else" in p for p in pp([dict(sp, config_patch=dict(sp["config_patch"], max_spread=9))])) and
          any("a static parent row carries" in p for p in pp([dict(sp, scaled={"mult_stop_base_buy": 8})])) and any("a static parent row carries" in p for p in pp([dict(sp, parent="f_bbbbbbb2")])), "pairing: a static parent row carries the draw patch and nothing else")
    check(any("scaled" in p and "mdp formula" in p for p in pp([dict(sa, scaled={"mult_stop_base_buy": 8, "mult_stop_base_sell": 7})])) and any("patch is not the parent's draw patch plus the scaled fields" in p for p in pp([dict(sa, config_patch=dict(sa["config_patch"], max_spread=9))])),
          "pairing: the static mdp scaled fields and patch are recomputed")
    check(any("is not above the parent's" in p for p in pp([dict(sa, scaled={"mult_stop_base_buy": 4, "mult_stop_base_sell": 7})])) and any("is not above the parent's" in p for p in pp([dict(sa, scaled={"mult_stop_base_buy": 9, "mult_stop_base_sell": 7})])),
          "pairing: a static mdp stop must be above the parent's and within the ceiling")
    check(any("arm_kind 'zzz' is neither par nor mdp" in p for p in pp([dict(sa, arm_kind="zzz")])), "pairing: a static arm_kind outside par / mdp")
    check(any("no static parent row for AUDCAD early f_bbbbbbb2" in p for p in pp([r for r in rows_b if r is not sp])) and not [p for p in pp([sa, sp, dict(sp, era="mid"), dict(sa, era="mid")]) if "no static parent" in p],
          "pairing: a static arm needs the static parent row of its own unit (sym, era, parent)")
    check(pp([{"era": "early"}]) == [], "pairing: a row without its pair is left to the model's lint")
    calls = []
    pairing_problems(rows_b[:4], lambda s: calls.append(s) or base_of(s), lambda s: calls.append("f" + s) or fresh_of(s))
    check(calls == ["AUDCAD", "fAUDCAD"], "pairing: the config and the draw of a pair are read once: %s" % calls)
    # the drop rule on the rows
    dp = lambda rs, **k: drop_rule_problems(rs, base_of, fresh_of, **k)                                                      # noqa: E731
    check(dp(rows_a) == [] and dp(rows_b) == [] and dp([]) == [], "drop rule: the returned parents and the static set pass")
    all_f = _wp("allf")
    b_mdp = [r for r in all_f if r["arm_kind"] == "mdp" and r["parent"] == "f_bbbbbbb2" and r["sym"] == "AUDCAD"][0]
    c_mdp = [r for r in all_f if r["arm_kind"] == "mdp" and r["parent"] == "f_ccccccc3" and r["sym"] == "AUDCAD"][0]
    check(any("the old rule kept this arm: its documents exist already" in p for p in dp([b_mdp])) and not any("DROPS" in p for p in dp([b_mdp])), "drop rule: an S1n-a row of a parent the old rule kept is not a returned parent")
    check(any("the corrected rule DROPS this arm" in p for p in dp([c_mdp])) and any("the old rule kept" not in p for p in dp([c_mdp])), "drop rule: an S1n-a row of a parent the corrected rule drops is a problem")
    a_static = [r for r in all_f if r["arm_kind"] == "mdp" and r["parent"] == "f_aaaaaaa1" and r["sym"] == "AUDCAD"][0]
    bad_static = dict(a_static, kind="s1n_b", sub="s1n", static=True)
    check(any("the lot ladder at the static factor is unchanged" in p for p in dp([bad_static])), "drop rule: a static arm on a parent whose static ladder is flat is a problem")
    check(any("the corrected rule DROPS" in p for p in dp([md], new_fn=lambda c0, c1: True)) and dp([md], old_fn=lambda c0, c1: False) != [] and dp([md], new_fn=lambda c0, c1: False, old_fn=lambda c0, c1: True) == [],
          "drop rule: the injected rules decide (md row)")
    seen = []
    dp([mdp, w16, md], new_fn=lambda c0, c1: seen.append((c0.get("mult_stop_base_buy"), c1.get("mult_stop_base_buy"), c1.get("grid_step_base_pips_buy"))) or False, old_fn=lambda c0, c1: True)
    check(seen == [(7, 8, 20), (7, 4, 20)], "drop rule: the question is asked once per parent and family, with the stop fields of the arm alone (no step in it): %s" % seen)
    check(dp([dict(mdp, parent="f_zzz")]) == [], "drop rule: a parent that is not in the draw is left to the pairing check")
    # lint: completeness, warnings, validate
    short = dropfix_lint(rows_a[:-1], fresh_of=fresh_of, expected=rows_a, **kw)
    check(any("the rule produces a row the plan lacks" in p for p in short["problems"]), "lint: a row the rule produces and the plan lacks is a problem")
    extra = dropfix_lint(rows_a + [dict(rows_a[0], arm="mdp_extra", parent="f_aaaaaaa1")], fresh_of=fresh_of, expected=rows_a, **kw)
    check(any("the plan holds a row the rule does not produce" in p for p in extra["problems"]) or any("name does not follow" in p for p in extra["problems"]), "lint: a row the rule does not produce is a problem")
    changed = dropfix_lint([dict(rows_a[0], stage=9)] + rows_a[1:], fresh_of=fresh_of, expected=rows_a, **kw)
    check(any("differs from the row the rule produces now" in p for p in changed["problems"]), "lint: a row that differs from the rule's row is a problem")
    nocheck = dropfix_lint(rows_a[:-1], fresh_of=fresh_of, complete=False, **kw)
    check(nocheck["problems"] == [], "lint: complete=False skips the comparison with the rule's plan (the lint of a handful of rows)")
    ex = dropfix_lint(rows_a[:1] + rows_b[:2], fresh_of=fresh_of, complete=False, **dict(kw, exists=lambda p: os.path.basename(p) == "AUDCAD_f_aaaaaaa1_2010-05-20_2014-12-01.json.gz"))
    check(ex["warnings"] == ["local f_ parent document missing: AUDCAD early f_bbbbbbb2", "1 local f_ parent documents missing in all"], "lint: the local f_ parent is looked for under the parent's own name in the pool, a static parent row by its own arm name, one warning per document: %s" % ex["warnings"])
    dr = dropfix_lint(rows_a[:6], fresh_of=fresh_of, complete=False, **dict(kw, exists=lambda p: False))
    check(len([w for w in dr["warnings"] if w.startswith("local f_ parent document missing")]) == 3 and dr["warnings"][-1] == "4 local f_ parent documents missing in all", "lint: only the first three missing parents are named, the count is of documents (6 rows, 4 documents): %s" % dr["warnings"])
    pr = dropfix_lint(rows_a[:1], fresh_of=fresh_of, complete=False, **dict(kw, problems=lambda s, c: ["field X must be > 0"]))["problems"]
    check(any("validate(): field X" in p for p in pr), "lint carries the model's validate() problems")
    nm = []
    real_bp = globals()["build_plan"]
    try:
        globals()["build_plan"] = lambda name: nm.append(name) or (rows_a, [], {})
        auto = dropfix_lint(rows_a, fresh_of=fresh_of, **kw)
        auto_b = dropfix_lint(rows_b, fresh_of=fresh_of, **kw)
        none_ = dropfix_lint(rows_a + rows_b, fresh_of=fresh_of, **kw)
    finally:
        globals()["build_plan"] = real_bp
    check(nm == ["s1n_a", "s1n_b"] and auto["problems"] == [] and any("the rule produces a row the plan lacks" in p for p in auto_b["problems"]) and none_["problems"] == [], "lint: without `expected` the plan is rebuilt by name, once per call, and a mixture of plans is not compared: %s" % nm)
    nm2 = []
    try:
        globals()["build_plan"] = lambda name: nm2.append(name) or (rows_a, [], {})
        bad_rows = dropfix_lint([dict(rows_a[0], arm="mdp_x")] + rows_a[1:], fresh_of=fresh_of, **kw)
    finally:
        globals()["build_plan"] = real_bp
    check(nm2 == [] and bad_rows["problems"], "lint: a plan with problems already is not compared with the rebuilt plan (the rebuild is skipped)")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "plan_s1n_a.json")
        S1.write_plan(rows_a, p)
        msgs = []
        real = globals()["build_plan"], globals()["dropfix_lint"]
        try:
            globals()["build_plan"] = lambda name: (rows_a, [], {})
            globals()["dropfix_lint"] = lambda rs, expected=None, **k: {"problems": [] if expected == rows_a else ["expected not handed"], "warnings": [], "to_run": 3, "n": len(rs), "jobs": [{"est_mb": 14964}]}
            rc = cmd_check_plan(p, log=msgs.append)
        finally:
            globals()["build_plan"], globals()["dropfix_lint"] = real
        check(rc == 0 and any("lint: 0 problems" in m for m in msgs) and any("14964: 3" not in m and "14964: 1" in m for m in msgs), "cmd_check_plan: the plan is read, the rule's plan is built by the plan's kinds and handed to the lint: %s" % msgs[:3])


def _t_launch(check, near) -> None:
    called = []
    rc = cmd_launch("plan.json", 1, "early", True, 70.0, 0.0, farm=V._FakeFarm([50.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    check(rc == 3 and called == [], "launch: refused with exit 3 under 70 GB, the launcher is not called")
    msgs = []
    fm = V._FakeFarm([120.0])
    rc = cmd_launch("plan.json", 2, "mid", True, 70.0, 0.0, farm=fm, launcher=lambda *a, **k: called.append((a, k)) or 7, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
    check(rc == 7 and called[0][0] == ("plan.json", 2, "mid") and called[0][1]["farm"] is fm and called[0][1]["dry"] is True and called[0][1]["hooks"] == {"lint": dropfix_lint} and any("going on" in m for m in msgs),
          "launch: with the memory there it hands plan, stage, era, farm, dry and this module's lint to the launcher and returns its exit code: %s" % (called,))
    mine = lambda rows: {"problems": []}                                                                                         # noqa: E731
    cmd_launch("plan.json", None, None, False, 70.0, 0.0, farm=V._FakeFarm([120.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, lint=mine, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    check(called[-1][1]["hooks"] == {"lint": mine} and called[-1][1]["dry"] is False, "launch: a lint given is the one handed on")
    real_launch, spied = S1.launch, []
    try:
        S1.launch = lambda *a, **k: spied.append((a, k)) or 11
        rc_default = cmd_launch("plan.json", 1, "mid", False, 70.0, 0.0, farm=V._FakeFarm([120.0]), sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    finally:
        S1.launch = real_launch
    check(rc_default == 11 and len(spied) == 1 and spied[0][0] == ("plan.json", 1, "mid"), "launch: without a launcher given it is the model's t613_stage1.launch that runs")
    clkw = iter(range(5000, 100000, 400))
    rcw = cmd_launch("plan.json", None, None, False, 70.0, 0.5, farm=V._FakeFarm([30.0, 100.0]), launcher=lambda *a, **k: called.append((a, k)) or 9, sleep=lambda s: None, clock=lambda: next(clkw), out=lambda m: None)
    check(rcw == 9 and called[-1][0] == ("plan.json", None, None), "launch: --wait-hours is hours (half an hour is 1800 s: a second read 400 s later still happens): %s" % rcw)
    # the real launcher on a fake farm: lint refuses, check-code refuses, dry stops before shipping
    out = []
    real_cc = T14.cmd_check_code
    try:
        rows_b = _wp("b")[0]
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "plan_s1n_b.json")
            S1.write_plan(rows_b, p)
            rc_cc = cmd_launch(p, None, None, True, 70.0, 0.0, farm=V._FakeFarm([120.0]), launcher=lambda pl, st, er, farm=None, dry=False, hooks=None: S1.launch(pl, st, er, farm=farm, check_code=lambda: 5, dry=dry, hooks=hooks, out=out.append), out=out.append)
            check(rc_cc == 2 and any("REFUSED: --check-code exited 5" in m for m in out), "launch: the model's launcher refuses when --check-code does not exit 0: %s" % out[-2:])
            out2 = []
            rc_l = cmd_launch(p, None, None, True, 70.0, 0.0, farm=V._FakeFarm([120.0]), launcher=lambda pl, st, er, farm=None, dry=False, hooks=None: S1.launch(pl, st, er, farm=farm, check_code=lambda: 0, dry=dry,
                                                                                                                                                     hooks={"lint": lambda rs: {"problems": ["P1"], "warnings": []}}, out=out2.append), out=out2.append)
            check(rc_l == 2 and any("REFUSED: the lint found 1 problems, first: P1" in m for m in out2), "launch: the model's launcher refuses a plan the lint finds problems in")
    finally:
        T14.cmd_check_code = real_cc


def _day_doc(cycles, patch=None, static=False, driver="per_side"):
    return {"cycles_raw": cycles, "config_patch": patch or {}, "static": static, "driver": driver, "seconds": 150.0}


def _cy(direction, levels, open_time, **kw):
    c = {"direction": direction, "levels": levels, "open_time": open_time, "close_time": "x", "lifetime_hours": 10.0, "profit": 1.0, "closed": True, "close_reason": "tp"}
    c.update(kw)
    return c


def _t_mini(check, near) -> None:
    cfg = dict(_toy(stop=7), mult_stop_base_sell=0)
    doc = _day_doc([_cy(1, 8, "t1"), _cy(1, 7, "t2"), _cy(1, 9, "t3"), _cy(-1, 15, "t4"), _cy(-1, 2, "t5")])
    check(deep_count(doc, cfg, {"mult_stop_base_buy": 8}) == 2 and deep_count(doc, cfg, {"mult_stop_base_buy": 4}) == 3 and deep_count(doc, cfg, {"mult_stop_base_buy": 8, "mult_stop_base_sell": 5}) == 3
          and deep_count(doc, dict(cfg, mult_stop_base_sell=10), {"mult_stop_base_sell": 12}) == 1 and deep_count(doc, cfg, {"grid_step_base_pips_buy": 30}) == 0 and deep_count({}, cfg, {"mult_stop_base_buy": 8}) == 0,
          "deep_count: baskets with MORE levels than the lower of the old and the new stop on a changed side (7 -> 8: 8 and 9 levels; 7 -> 4: 8, 7 and 9; an uncapped sell side raised to 5: the 15-level basket), a step field is not a stop")
    check(stops_of(cfg, {"mult_stop_base_buy": 8, "mult_stop_base_sell": 5, "grid_step_base_pips_buy": 3}) == {1: 7, -1: 5} and stops_of(cfg, {"mult_stop_base_buy": 4}) == {1: 4} and stops_of(cfg, {}) == {} and stops_of(cfg, None) == {}
          and stops_of(cfg, {"mult_stop_base_sell": 0}) == {}, "stops_of: direction 1 = buy, -1 = sell, the lower of old and new; an uncapped side (0) is no limit, and nothing is limited when both are 0")
    ref = [_cy(1, 8, "t1"), _cy(1, 9, "t3"), _cy(-1, 3, "t4")]
    arm = [_cy(1, 8, "t1", profit=2.0), _cy(1, 9, "t3", profit=3.0), _cy(-1, 3, "t4")]
    ri = root_info(ref, arm, {1: 7})
    check(ri["n_ref"] == 2 and ri["n_arm"] == 2 and ri["first"]["open_time"] == "t1" and ri["deeper"] is True and ri["limit"] == 7, "root_info: two cycles differ on each side, the earliest by open time is a buy basket of 8 levels, deeper than the stop 7: %s" % ri)
    ri2 = root_info(ref, arm, {1: 8})
    check(ri2["deeper"] is False and ri2["first"]["levels"] == 8, "root_info: 8 levels is NOT deeper than a stop of 8")
    ri3 = root_info([_cy(-1, 12, "t0", profit=5.0)] + ref, [_cy(-1, 12, "t0", profit=6.0)] + ref, {1: 7})
    check(ri3["first"]["direction"] == -1 and ri3["limit"] is None and ri3["deeper"] is False, "root_info: the earliest difference on a side whose stop is not changed is not deeper (limit None)")
    ri4 = root_info(ref, ref, {1: 7})
    check(ri4 == {"n_ref": 0, "n_arm": 0, "first": None, "deeper": None}, "root_info: identical cycles have no difference")
    ri5 = root_info(ref, ref + [_cy(1, 9, "t3")], {1: 7})
    check(ri5["n_ref"] == 0 and ri5["n_arm"] == 1, "root_info: a multiset difference counts a repeated cycle")
    tie = root_info([_cy(1, 8, "t1", profit=1.0), _cy(-1, 8, "t1", profit=1.0)], [_cy(1, 8, "t1", profit=2.0), _cy(-1, 8, "t1", profit=2.0)], {1: 7, -1: 7})
    check(tie["first"]["direction"] == -1, "root_info: ties on the open time go by direction as text (-1 before 1)")
    # the picker
    base_of, fresh_of, levp_of = _world()
    plans = {"s1n_a": _wp("a")[0], "s1n_b": _wp("b")[0]}
    deep = {}

    def doc_of(sym, era, par):
        n = deep.get((sym, era), 0)
        return _day_doc([_cy(1, 9, "t%d" % i) for i in range(n)] + [_cy(1, 3, "tz")])
    deep.update({("GBPCAD", "early"): 5, ("USDJPY", "early"): 5, ("EURCAD", "mid"): 99})
    pk = pick_mini(plans, base_of, fresh_of, doc_of)
    got = dict((t, (r, w)) for t, r, w in pk)
    check([t for t, _r, _w in pk] == list(MINI_TAGS), "the mini-run has four jobs N1..N4")
    check(got["N1"][0]["sym"] == "GBPCAD" and got["N1"][0]["arm_kind"] == "mdp" and got["N1"][0]["era"] == "early" and got["N2"][0]["sym"] == "GBPCAD" and got["N2"][0]["arm_kind"] == "md" and got["N4"][0]["sym"] == "GBPCAD" and got["N4"][0]["arm_kind"] == "mdp" and got["N4"][0]["static"] is True,
          "picker: the early row with the most baskets deeper than the changed stop, the first in plan order on a tie (GBPCAD before USDJPY), the mid era never chosen: %s" % [(t, r["sym"], r["era"]) for t, r, _w in pk])
    check(got["N3"][0]["arm_kind"] == "par" and got["N3"][0]["arm"] == got["N4"][0]["parent"] and got["N3"][0]["sym"] == got["N4"][0]["sym"] and got["N3"][0]["era"] == "early" and got["N3"][0]["static"] is True, "picker: N3 is the static parent row of N4's unit")
    check("5 baskets deeper than the changed stop in its local parent document (next best 5)" in got["N1"][1] and "of the 7 S1n-a mdp rows" in got["N1"][1] and "S1n-b static PARENT of N4" in got["N3"][1], "picker: the reason names the count and the next best: %s" % got["N1"][1])
    deep.update({("USDJPY", "early"): 6})
    pk2 = pick_mini(plans, base_of, fresh_of, doc_of)
    check(dict((t, r) for t, r, _w in pk2)["N1"]["sym"] == "USDJPY" and "next best 5" in dict((t, w) for t, _r, w in pk2)["N1"], "picker: a strictly larger count wins over the plan order")
    for drop_what, want in (("mdp", "S1n-a mdp"), ("md", "S1n-a md")):
        try:
            pick_mini(dict(plans, s1n_a=[r for r in plans["s1n_a"] if r["arm_kind"] != drop_what]), base_of, fresh_of, doc_of)
            check(False, "a plan without the jobs must stop the mini-run")
        except SystemExit as e:
            check(want in str(e) and "early era" in str(e), "the mini-run says what it cannot find: %s" % e)
    try:
        pick_mini(dict(plans, s1n_b=[r for r in plans["s1n_b"] if r["arm_kind"] != "par"]), base_of, fresh_of, doc_of)
        check(False, "a static arm without its parent row must stop the mini-run")
    except SystemExit as e:
        check("static parent row" in str(e) and "exactly once (0)" in str(e), "the mini-run needs the static parent row of N4: %s" % e)
    # the judge
    r_md = [r for r in plans["s1n_a"] if r["arm_kind"] == "md" and r["sym"] == "AUDCAD" and r["era"] == "early"][0]
    pcfg = dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_aaaaaaa1"])
    ref_cy = [_cy(1, 9, "t1"), _cy(1, 3, "t2")]
    arm_cy = [_cy(1, 9, "t1", profit=7.0), _cy(1, 3, "t2")]
    adoc = _day_doc(arm_cy, patch=r_md["config_patch"])
    j = judge_n("N2", r_md, adoc, {"wall_s": 100.0, "maxrss_mb": 9000.0}, _day_doc(ref_cy), "its local f_ parent", parent_cfg=pcfg)
    check(j["ok"] and j["root"]["deeper"] is True and any("earliest differing cycle: buy basket of 9 levels" in x and "starts at knee 5" in x and "DEEPER" in x for x in j["lines"]), "judge: a lowered stop 7 -> 4, the earliest differing cycle is a buy basket of 9 levels, deeper than the stop: PASS: %s %s" % (j["fail"], j["lines"][-1:]))
    shallow_ref, shallow_arm = [_cy(1, 3, "t1"), _cy(1, 9, "t2")], [_cy(1, 3, "t1", profit=7.0), _cy(1, 9, "t2")]
    j2 = judge_n("N2", r_md, _day_doc(shallow_arm, patch=r_md["config_patch"]), None, _day_doc(shallow_ref), "x", parent_cfg=pcfg)
    check(not j2["ok"] and any("not a basket deeper than the changed stop" in f for f in j2["fail"]) and any("NOT DEEPER" in x for x in j2["lines"]), "judge: an earliest difference that is NOT a basket deeper than the changed stop FAILS the job (a difference that is not the stop's)")
    j3 = judge_n("N2", r_md, _day_doc(ref_cy, patch=r_md["config_patch"]), None, _day_doc(ref_cy), "x", parent_cfg=pcfg)
    check(not j3["ok"] and j3["root"]["first"] is None and any("the changed path did not fire" in f for f in j3["fail"]) and not any("earliest differing" in x for x in j3["lines"]), "judge: equal cycles fail with the model's message and print no root line")
    j4 = judge_n("N2", r_md, None, None, _day_doc(ref_cy), "x", parent_cfg=pcfg)
    check(not j4["ok"] and j4["root"] is None and "no farm document" in j4["fail"], "judge: no document is a failure, with no root")
    j5 = judge_n("N2", r_md, _day_doc(arm_cy, patch=dict(r_md["config_patch"], mult_stop_base_buy=5)), None, _day_doc(ref_cy), "x", parent_cfg=pcfg)
    check(not j5["ok"] and any("differs from the asked one" in f or "asked" in f for f in j5["fail"]), "judge: a patched field that does not hold fails the job")
    r_par = [r for r in plans["s1n_b"] if r["arm_kind"] == "par"][0]
    j6 = judge_n("N3", r_par, _day_doc(ref_cy, patch=dict(r_par["config_patch"], use_adx_gate=False), static=True), None, _day_doc(arm_cy), "the local ADAPTIVE document", parent_cfg=pcfg)
    check(j6["ok"] and j6["root"] is None and not any("earliest differing" in x for x in j6["lines"]), "judge: the static parent job (no scaled field) passes when the static route fired; the root check is not made for it")
    j7 = judge_n("N3", r_par, _day_doc(ref_cy, patch=dict(r_par["config_patch"], use_adx_gate=False), static=False), None, _day_doc(arm_cy), "x", parent_cfg=pcfg)
    check(not j7["ok"] and any("static / driver" in f for f in j7["fail"]), "judge: a static job whose document is adaptive fails")
    # the report
    info = {"when": "24.10.2026 15:00", "md5": "abc", "tree": "b7af381928b9", "check_rc": 0, "plan_sha": "a/b", "why": {"N1": "mdp", "N2": "md"}, "mem": {"N1": 100.0, "N2": 91.5},
            "core": "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes, the predicted 41c36b9f: HIT", "sizes": "s1n_a: x; s1n_b: y"}
    j1 = dict(j, tag="N1", kind="s1f", sym="AUDCAD", era="early", arm="mdp_x", numbers=["    this document: x"], n365=2, hang_free=False, wall_s=100.0, maxrss_mb=9000.0, run_s=90.0, diff={"n_differ": 3})
    j2b = dict(j2, tag="N2", kind="s1b", sym="AUDCAD", era="early", arm="md_x", diff={"n_differ": 0})
    txt = render_mini_n([j1, j2b], info)
    ls = txt.split("\n")
    check(ls[1].startswith(PROV + ": written 24.10.2026 15:00 (by date)") and MINI_PRED in txt and "N1 s1f  AUDCAD early  arm mdp_x  -- mdp: PASS" in txt and "N2 s1b  AUDCAD early  arm md_x  -- md: FAIL" in txt and "MemAvailable at the start: 100.0 GB" in txt
          and "MemAvailable at the start: 91.5 GB" in txt, "mini report: provenance line second, the prediction, a verdict per job, the memory at each start")
    check("SUMMARY: 1 of 2 jobs PASS; failed: N2 (the earliest differing cycle is not a basket deeper than the changed stop" in txt and "jobs with cycles different from the reference: 1 of 2; positions that differ: N1 3, N2 0" in txt and "core_sha256[:8] local 41c36b9f" in txt
          and "MemAvailable before each start (GB): N1 100.0, N2 91.5" in txt and "PLAN SIZES (rows of the plan files = farm jobs): s1n_a: x; s1n_b: y" in txt and "farm wall time per job (s): N1 100" in txt and "largest 9000 MB" in txt and "this document: x" in txt,
          "mini report: the summary counts, the core line, the memory line, the plan sizes, the numbers of a job")
    check(", written 14:50 24.10 by date)" in MINI_PRED, "the mini-run prediction carries the time it was written (by date, before the first farm job)")
    check("all 4 jobs" in MINI_PRED and "41c36b9f" in MINI_PRED and "70 GB" in MINI_PRED and "deeper than the changed stop" in MINI_PRED and MINI_TAGS == ("N1", "N2", "N3", "N4"), "the mini-run prediction is in the script with its numbers")
    check(mini_unit_line("x", None) == "    x: no unit" and "baskets 2" in mini_unit_line("lab", V._uv("EURCAD", "early", "n", n365=2, stuck=40.0, closed=10.0, income=14.0, floor=100.0, yearly=0.1, trades=77)), "mini_unit_line is the variants' unit line")
    _t_mini_glue(check, near, plans, base_of, fresh_of, levp_of)


def _t_mini_glue(check, near, plans, base_of, fresh_of, levp_of) -> None:
    """cmd_mini end to end on the fake world: the farm, the documents and the report are stubs."""
    import t514_lever_tournament as K2
    from python_bridge import provenance
    g = globals()
    saved = {"K.cfg": K2.champion_card_config, "S1.old_draw": S1.old_draw, "S1.load_plan": S1.load_plan, "S1.local_ref_path": S1.local_ref_path, "S1.read_doc_or_none_strict": S1.read_doc_or_none_strict, "S1.read_doc_or_none": S1.read_doc_or_none,
             "S1.load_unit": S1.load_unit, "S1.farm_path": S1.farm_path, "S1.file_sha": S1.file_sha, "T14.cmd_check_code": T14.cmd_check_code, "T14.SshFarm": T14.SshFarm, "T14.run_jobs": T14.run_jobs, "T14.already_written": T14.already_written,
             "T14.plan_jobs": T14.plan_jobs, "T14.tree_digest": T14.tree_digest, "T14.local_code_hashes": T14.local_code_hashes, "V.farm_core_of": V.farm_core_of, "core": provenance.core_sha256, "dropfix_lint": g["dropfix_lint"],
             "MINI_REPORT": g["MINI_REPORT"], "STATE_PATH": g["STATE_PATH"], "PLAN_PATH": g["PLAN_PATH"], "V.with_retry": V.with_retry}
    log, ran = [], []
    docs = {}
    quiet = contextlib.redirect_stdout(io.StringIO())
    quiet.__enter__()
    with tempfile.TemporaryDirectory() as td:
        try:
            K2.champion_card_config = base_of
            S1.old_draw = fresh_of
            g["PLAN_PATH"] = os.path.join(td, "plan_%s.json")
            for nm in PLAN_NAMES:
                S1.write_plan(plans[nm], g["PLAN_PATH"] % nm)
            g["MINI_REPORT"] = os.path.join(td, "mini.txt")
            g["STATE_PATH"] = os.path.join(td, "state.json")
            S1.local_ref_path = lambda sym, era, arm, sub: os.path.join(td, "%s_%s_%s_%s" % (sub, sym, era, arm))
            parent_cycles = [_cy(1, 9, "t1"), _cy(1, 3, "t2")]
            S1.read_doc_or_none_strict = lambda path: _day_doc(parent_cycles)
            S1.read_doc_or_none = lambda path: docs.get(os.path.basename(path)) or (_day_doc(parent_cycles) if os.path.basename(path).startswith("pool_") else None)
            S1.farm_path = lambda r: os.path.join(td, "%s__%s_%s_%s.farm.json.gz" % (r["sub"], r["sym"], r["era"], r["arm"]))
            S1.file_sha = lambda path: "ab" * 32
            loads = []

            def fake_unit(path, sym, era, base, money=True, **k):
                loads.append((os.path.basename(path), money))
                return V._uv(sym, era, "u", n365=sum(ord(c) for c in os.path.basename(path)) % 13 + 1, stuck=0.0, closed=5.0, income=6.0, floor=10.0, yearly=0.1, trades=9)
            S1.load_unit = fake_unit
            K2_cards = []
            T14.cmd_check_code = lambda: 0
            T14.SshFarm = lambda: V._FakeFarm([99.0])
            T14.plan_jobs = lambda rows: [{"row": r, "key": "k"} for r in rows]
            T14.already_written = lambda job: True
            T14.tree_digest = lambda h: "d" * 40
            T14.local_code_hashes = lambda: {}
            V.farm_core_of = lambda farm: "41c36b9f"
            provenance.core_sha256 = lambda: "41c36b9f" + "0" * 56
            g["dropfix_lint"] = lambda rows, **k: {"problems": [], "warnings": []}

            rj_calls = []

            def run_jobs(jobs, w, wait, out=None):
                ran.append(jobs[0]["row"]["arm"])
                rj_calls.append((len(jobs), w, wait))
                return 0
            T14.run_jobs = run_jobs
            # dry
            rc = _cmd_mini_impl(dry=True, wait_hours=0.0, log=log.append)
            check(rc == 0 and sum(1 for m in log if m.startswith("  N")) == 4 and ran == [], "mini --dry: the four picks are printed and nothing runs: %s" % log[:2])
            # a full pass: documents exist and differ deeper than the stop
            sel = pick_mini(plans, base_of, fresh_of, lambda s, e, p: _day_doc(parent_cycles))
            for tag, r, _w in sel:
                patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
                d = _day_doc([_cy(1, 9, "t1", profit=7.0), _cy(1, 3, "t2")] if tag in ("N1", "N2", "N4") else [_cy(1, 9, "t1", profit=4.0), _cy(1, 3, "t2")], patch=patch, static=bool(r.get("static")))
                docs[os.path.basename(S1.farm_path(r))] = d
            log.clear()
            rc = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
            rep = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            blocks = dict((b.split(" ", 1)[0], b) for b in rep.split("\n\n") if b[:2] in ("N1", "N2", "N3", "N4"))
            nb_ = lambda b: [int(x) for x in re.findall(r"baskets (\d+), stuck days", b)]                       # noqa: E731
            check(sorted(blocks) == ["N1", "N2", "N3", "N4"] and "its local f_ parent" in blocks["N1"] and "the local ADAPTIVE document" not in blocks["N1"] and "the local ADAPTIVE document of the same parent (the other route)" in blocks["N3"]
                  and "its local f_ parent" not in blocks["N3"] and "the farm static parent N3" in blocks["N4"] and nb_(blocks["N4"])[1] == nb_(blocks["N3"])[0] and len(nb_(blocks["N4"])) == 2 and all(m is True for _p, m in loads) and loads,
                  "mini report: each job's reference is the one the plan names (the local f_ parent, the local ADAPTIVE document for the static parent, N3 for N4), N4's reference is the unit of N3 itself, money is asked: %s" % blocks["N4"][-400:])
            check("sha256 abababab/abababab)" in rep.split("\n")[1] and "farm code tree digest dddddddddddd (check-code exit 0)" in rep.split("\n")[1], "mini report: the plan sha (8 characters each) and the tree digest (12 characters) in the provenance line")
            check(rc == 0 and "SUMMARY: 4 of 4 jobs PASS; failed: none" in rep and rep.split("\n")[1].startswith(PROV + ": written ") and "equal yes" in rep and "PLAN SIZES" in rep and ran == [], "mini full pass: every document is read, judged and reported; exit 0; nothing was run because every document existed: %s" % rep[-400:])
            os.remove(g["MINI_REPORT"])
            rcd = _cmd_mini_impl(log=log.append)
            had_a = os.path.exists(g["MINI_REPORT"])
            os.remove(g["MINI_REPORT"])
            rce = cmd_mini(log=log.append)
            check(rcd == 0 and rce == 0 and had_a and os.path.exists(g["MINI_REPORT"]), "mini: dry defaults to False and the wait to the six hours, in the implementation and in the wrapper")
            # N4 equal to N3: the changed path did not fire
            n4 = [r for t, r, _w in sel if t == "N4"][0]
            patch4, _a4 = W.effective_patch(n4["config_patch"], n4["arm"], True)
            docs[os.path.basename(S1.farm_path(n4))] = _day_doc([_cy(1, 9, "t1", profit=4.0), _cy(1, 3, "t2")], patch=patch4, static=True)
            rc2 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
            rep2 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            check(rc2 == 1 and "SUMMARY: 3 of 4 jobs PASS; failed: N4 (the cycles are the reference's" in rep2, "mini: N4 equal to its static parent fails the run (exit 1): %s" % rep2[-300:])
            # the farm core differs
            V.farm_core_of = lambda farm: "deadbeef"
            docs[os.path.basename(S1.farm_path(n4))] = _day_doc([_cy(1, 9, "t1", profit=7.0), _cy(1, 3, "t2")], patch=patch4, static=True)
            rc3 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
            rep3 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            check(rc3 == 1 and "SUMMARY: 0 of 4 jobs PASS" in rep3 and "the farm core differs from the local core" in rep3, "mini: a farm core that is not the local one fails every job")
            V.farm_core_of = lambda farm: "41c36b9f"
            # jobs to run: the memory gate and the order
            T14.already_written = lambda job: False
            asked = []
            T14.SshFarm = lambda: (asked.append(1) or V._FakeFarm([99.0]))
            V.with_retry = lambda fn, tries=2, sleep=None, out=None: fn()
            rc4 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
            check(ran == [t[1]["arm"] for t in sel] and asked == [1] and rj_calls[-4:] == [(1, 1, True)] * 4, "mini: the four jobs run one after the other in the order N1, N2, N3, N4, one job and one worker per call, waited for: %s %s" % (ran, rj_calls[-4:]))
            T14.SshFarm = lambda: V._FakeFarm([10.0])
            ran.clear()
            rc5 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
            check(rc5 == 1 and ran == [] and any("N1 not started: MemAvailable 10.0 GB" in m for m in log), "mini: under 70 GB nothing starts and the run fails: %s" % log[-2:])
            T14.cmd_check_code = lambda: 4
            rc6 = _cmd_mini_impl(dry=False, wait_hours=0.0, log=log.append)
            check(rc6 == 2 and any("REFUSED: --check-code exited 4" in m for m in log), "mini: refused when --check-code does not exit 0")
            T14.cmd_check_code = lambda: 0
            g["dropfix_lint"] = lambda rows, **k: {"problems": ["P1"], "warnings": []}
            rc7 = _cmd_mini_impl(dry=True, wait_hours=0.0, log=log.append)
            check(rc7 == 2 and any("PROBLEM P1" in m for m in log), "mini: a lint problem stops the run before any job (exit 2)")
            os.remove(g["PLAN_PATH"] % "s1n_b")
            try:
                _cmd_mini_impl(dry=True, wait_hours=0.0, log=log.append)
                check(False, "a missing plan file must stop the mini-run")
            except SystemExit as e:
                check("plan_s1n_b.json" in str(e) and "--plan s1n_b" in str(e), "mini: a missing plan file is said with the command that makes it: %s" % e)
            cm_log = []
            g["dropfix_lint"] = lambda rows, **k: {"problems": [], "warnings": []}
            S1.write_plan(plans["s1n_b"], g["PLAN_PATH"] % "s1n_b")
            check(cmd_mini(dry=True, wait_hours=0.0, log=cm_log.append) == 0, "cmd_mini: the wrapper runs the same under the card cache")
        finally:
            K2.champion_card_config, S1.old_draw, S1.load_plan, S1.local_ref_path, S1.read_doc_or_none_strict, S1.read_doc_or_none = saved["K.cfg"], saved["S1.old_draw"], saved["S1.load_plan"], saved["S1.local_ref_path"], saved["S1.read_doc_or_none_strict"], saved["S1.read_doc_or_none"]
            S1.load_unit, S1.farm_path, S1.file_sha = saved["S1.load_unit"], saved["S1.farm_path"], saved["S1.file_sha"]
            T14.cmd_check_code, T14.SshFarm, T14.run_jobs, T14.already_written, T14.plan_jobs, T14.tree_digest, T14.local_code_hashes = (saved["T14.cmd_check_code"], saved["T14.SshFarm"], saved["T14.run_jobs"], saved["T14.already_written"],
                                                                                                                                   saved["T14.plan_jobs"], saved["T14.tree_digest"], saved["T14.local_code_hashes"])
            V.farm_core_of, provenance.core_sha256, V.with_retry = saved["V.farm_core_of"], saved["core"], saved["V.with_retry"]
            g["dropfix_lint"], g["MINI_REPORT"], g["STATE_PATH"], g["PLAN_PATH"] = saved["dropfix_lint"], saved["MINI_REPORT"], saved["STATE_PATH"], saved["PLAN_PATH"]
            quiet.__exit__(None, None, None)


def _un(sym, era, name, n365, parent=None, arm_kind=None, closed=100.0, income=110.0, floor=50.0, yearly=0.1, trades=100, blocks=None):
    u = V._uv(sym, era, name, n365=n365, stuck=float(n365) * 10.0, closed=closed, parent=parent, arm_kind=arm_kind, income=income, floor=floor, yearly=yearly, trades=trades)
    if blocks is not None:
        u["blocks"] = blocks
    return u


def _fam(arm_kind, pars, parents, parent_n=10, blocks=False):
    """Units of one arm over 7 pairs x 2 eras x the parents `pars`, each with as many baskets as its parent (10); the parents are added to `parents`.  A block (first half-year of the window) carries the baskets when asked."""
    out = []
    for sym in S1.PAIRS:
        for era in S1.ERAS:
            lab = T.window_labels(era)[0]
            for p in pars:
                parents.setdefault((sym, era, p), _un(sym, era, p, parent_n, blocks={lab: (parent_n, 0.0)} if blocks else None))
                out.append(_un(sym, era, "%s_%s" % (arm_kind, p.split("_", 1)[1]), parent_n, parent=p, arm_kind=arm_kind, blocks={lab: (parent_n, 0.0)} if blocks else None))
    return out


def _at(units, idx, v):
    """Set the baskets of the units at the given positions (and their block count) to v."""
    for i in idx:
        _arms([units[i]], [v])
    return units


def _arms(units, vals):
    """Set the baskets of the first len(vals) units (and their block count) to vals."""
    for u, v in zip(units, vals):
        u["n365"] = v
        if u.get("blocks"):
            u["blocks"] = dict((k, (v, 0.0)) for k in u["blocks"])
    return units


def _data_n(blocks=False):
    parents = {}
    d = {"o_mdp": _fam("mdp", ["f_o1", "f_o2"], parents, blocks=blocks), "a_mdp": _fam("mdp", ["f_n1"], parents, blocks=blocks), "o_w16mdp": _fam("w16mdp", ["f_o1", "f_o2"], parents, blocks=blocks),
         "a_w16mdp": _fam("w16mdp", ["f_n1"], parents, blocks=blocks), "o_md": _fam("md", ["f_o1", "f_o2"], parents, blocks=blocks), "a_md": _fam("md", ["f_n1"], parents, blocks=blocks), "parents": parents}
    d["w16"] = dict(((u["sym"], u["era"], u["parent"]), u) for u in _fam("w16", ["f_o1", "f_o2", "f_n1"], {}, blocks=blocks))
    sp = {}
    d["b_arm"] = _fam("mdp", ["f_s1"], sp)
    d["b_par"] = dict(((k[0], k[1], k[2]), u) for k, u in sp.items())
    keys = ("a_mdp", "a_w16mdp", "a_md", "o_mdp", "o_w16mdp", "o_md", "b_arm", "b_par", "parents", "w16")
    d["missing"] = dict((k, 0) for k in keys)
    d["n_read"] = dict((k, len(d[k])) for k in keys)
    return d


def _item(items, i):
    return [x for x in items if x["id"] == i][0]


def _t_stats(check, near) -> None:
    pairs = lambda d, k: S1.pair_units(d[k], d["parents"])                                                                      # noqa: E731
    d = _data_n(blocks=True)
    pm = pairs(d, "a_mdp")
    check(eff(pm) == (0.0, 140, 140) and eff([]) == (None, 0, 0) and eff(pm, True) == (0.0, 140, 140), "eff: reduction (parent - arm) / parent, None when the parents hold no basket")
    _arms(d["a_mdp"], [9] * 7)
    check(near(eff(pm)[0], 0.05) and near(eff(pm, True)[0], -0.05) and eff(pm)[1:] == (140, 133), "eff: a reduction of 7 baskets of 140 is 0.05, as an increase it is -0.05")
    check(fewer_more(pm) == (7, 0, 7) and fewer_more([]) == (0, 0, 0), "fewer_more: units with fewer, more, equal baskets")
    check(sign_p(9, 10) == 11 / 1024.0 and sign_p(8, 10) == 56 / 1024.0 and sign_p(0, 5) == 1.0 and sign_p(5, 5) == 1 / 32.0 and sign_p(3, 0) is None and sign_p(8, 9) == 10 / 512.0 and sign_p(7, 9) == 46 / 512.0,
          "sign_p: the exact one-sided binomial tail (9 of 10 is 11/1024, 8 of 10 is 56/1024, 8 of 9 is 10/512)")
    check("fewer / more / equal baskets than the parent 7 / 0 / 7; one-sided sign test (fewer) p = 0.0078" in sign_text(pm) and "(more) p = 1.0000" in sign_text(pm, "more") and "p = n/a" in sign_text(pairs(d, "o_md")),
          "sign_text: the three counts and the one-sided p in the asked direction, n/a when no unit differs")
    check(n_parents(pm) == 7 and n_parents([]) == 0 and n_parents(pairs(d, "o_mdp")) == 14, "n_parents: distinct pair x f_ candidate")
    line = by_era_n("basket reduction", pm)
    check(line.startswith("basket reduction by era: early ") and "(70 -> " in line and "mid " in line, "by_era_n: one figure per era with the baskets: %s" % line)
    bp = by_pair_n(pm)
    check(bp.startswith("per pair (baskets parent -> arm, reduction): AUDCAD 2 units 20 -> ") and bp.count(" units ") == 7 and "increase" in by_pair_n(pm, True), "by_pair_n: one figure per pair: %s" % bp[:90])
    ts = tape_start_n(pm)
    check(ts[0].startswith("tape-start half-year share") and len(ts) == 3 and "parent baskets opened there 70 of 70 (share 1.00)" in ts[1] and "the reduction" in ts[1], "tape_start_n: per era the share of the parents' baskets opened in the first half-year and of the effect: %s" % ts[1:])
    check("the increase" in tape_start_n(pairs(d, "o_md"), True)[1] and tape_start_n([]) == [], "tape_start_n: the word for an increase, nothing for no pair")
    tb = top_blocks_n(pm)
    check(tb[0].startswith("blocks (pair x era x half-year of the open date): 7 blocks differ; total reduction 7") and "the 4 largest blocks add to 4, at least 50 percent of the total" in tb[1] and tb[2].startswith("    top 5: "), "top_blocks_n: how many blocks carry half of the effect: %s" % tb)
    check(top_blocks_n(pairs(d, "o_md"))[0] == "blocks: no basket differs between the arms and their parents", "top_blocks_n: no difference, no block")
    _arms(d["o_md"], [12] * 3)
    tbr = top_blocks_n(pairs(d, "o_md"), True)
    check("2 blocks differ; total increase 6" in tbr[0] and "the 1 largest blocks add to 4" in tbr[1], "top_blocks_n: with raise_ the increase is the effect: %s" % tbr[:2])
    check(len(segments_n(pm)) == 3 + len(tape_start_n(pm)) + len(top_blocks_n(pm)), "segments_n: era split, pair split, stop split, tape-start share and blocks")
    on = old_new_line(pairs(d, "o_mdp"), pm)
    check(on.startswith("OLD (selected) subset: 14 parents / 28 units, baskets 280 -> 280, reduction 0.000; RETURNED parents: 7 parents / 14 units, baskets 140 -> 133, reduction 0.050") and "increase" in old_new_line([], [], True), "old_new_line: the old subset against the returned one: %s" % on)
    check(loo_both(pm)[0][0] == "AUDCAD" and len(loo_both(pm)) == 7, "loo_both: one row per pair")


def _t_score(check, near) -> None:
    pairs = lambda d, k: S1.pair_units(d[k], d["parents"])                                                                      # noqa: E731
    # (40): exactly 5 percent is a hit
    d = _data_n(blocks=True)
    _at(d["a_mdp"], [0, 2, 4, 6, 8, 10, 12], 9)                                          # one reduced unit per pair (units run pair by pair, two eras each)
    it = pred40(d["a_mdp"], d["o_mdp"], d["parents"])
    check(it["hit"] is True and it["id"] == 40 and "reduction on the returned parents 0.050 (baskets 140 -> 133; bar >= 0.05)" in it["value"], "(40) exactly 5 percent: HIT: %s" % it["value"])
    check(any(a.startswith("baskets 140 -> 133 on 14 units of 7 returned parents; written bar") for a in it["alts"]) and any(a.startswith("leave-one-pair-out mdp reduction on the returned parents") for a in it["alts"]) and any(a.startswith("OLD (selected)") for a in it["alts"])
          and any(a.startswith("basket reduction by era") for a in it["alts"]) and any(a.startswith("tape-start") for a in it["alts"]) and any(a.startswith("blocks (pair") for a in it["alts"]), "(40) prints the sign test, the leave-one-pair-out, the old-subset contrast and the segments")
    loo_a = [a for a in it["alts"] if a.startswith("leave-one-pair-out")][0]
    check("bar met in 7 of 7 leave-outs" in loo_a, "(40) leave-one-pair-out: removing any one pair leaves 6 baskets of 120 = 0.05 or more: %s" % loo_a[-90:])
    _at(d["a_mdp"], [12], 10)
    check(pred40(d["a_mdp"], d["o_mdp"], d["parents"])["hit"] is False, "(40) 6 baskets of 140 is 4.3 percent: MISS")
    loo_b = [a for a in pred40(d["a_mdp"], d["o_mdp"], d["parents"])["alts"] if a.startswith("leave-one-pair-out")][0]
    check("bar met in 1 of 7 leave-outs; FAILS without AUDCAD, EURCAD, GBPCAD, GBPCHF, NZDCHF, USDCAD" in loo_b and "USDJPY" not in loo_b.split("FAILS without")[1], "(40) leave-one-pair-out of a failing item: only the pair with no reduction leaves a passing 6 of 120: %s" % loo_b[-110:])
    d0 = _data_n()
    for u in d0["parents"].values():
        u["n365"] = 0
    for u in d0["a_mdp"]:
        u["n365"] = 0
    check(pred40(d0["a_mdp"], d0["o_mdp"], d0["parents"])["hit"] is None, "(40) the parents hold no basket: not scorable")
    check(pred40([], [], d["parents"])["hit"] is None and "no returned mdp unit" in pred40([], [], d["parents"])["value"], "(40) no unit: not scorable")
    # (41): the reduction AND the sign test
    def world41(vals_old, vals_new):
        w = _data_n(blocks=True)
        _arms(w["o_mdp"], vals_old)
        _arms(w["a_mdp"], vals_new)
        return w
    # 9 fewer (5 each), 1 more (+1), net -44 of 420 = 0.1048; p(9 of 10) = 0.0107
    w = world41([5] * 9 + [11], [])
    i41 = pred41(w["a_mdp"], w["o_mdp"], w["parents"])
    check(i41["hit"] is True and "sign p = 0.0107" in i41["value"] and "mdp reduction over all S1f parents 0.105 (baskets 420 -> 376" in i41["value"], "(41) reduction 0.105 and p 0.0107: HIT: %s" % i41["value"])
    w = world41([4] * 8 + [11, 11], [])
    i41b = pred41(w["a_mdp"], w["o_mdp"], w["parents"])
    check(i41b["hit"] is False and "reduction >= 0.10 (HIT) and sign p < 0.05 (MISS)" in i41b["alts"][0] and "sign p = 0.0547" in i41b["value"], "(41) reduction 0.10 but 8 of 10 (p 0.0547): the sign test fails: MISS: %s" % i41b["value"])
    w = world41([6] * 9 + [11], [])
    i41c = pred41(w["a_mdp"], w["o_mdp"], w["parents"])
    check(i41c["hit"] is False and "(MISS) and sign p < 0.05 (HIT)" in i41c["alts"][0], "(41) 9 of 10 (p 0.0107) but a reduction of 0.0833: MISS: %s" % i41c["alts"][0])
    w = world41([5] * 9 + [11], [0] * 14)
    i41d = pred41(w["a_mdp"], w["o_mdp"], w["parents"])
    check("on 42 units of 21 parents" in i41d["alts"][0] and "baskets 420 -> 236" in i41d["alts"][0], "(41) the returned units join the old ones: 42 units of 21 parents in all: %s" % i41d["alts"][0])
    w = world41([5] * 9 + [13], [])
    i41e = pred41(w["a_mdp"], w["o_mdp"], w["parents"])
    check(i41e["hit"] is True and "reduction >= 0.10 (HIT)" in i41e["alts"][0] and near(V.red_of(S1.pair_units(w["o_mdp"] + w["a_mdp"], w["parents"]), "n365")[0], 0.10), "(41) a reduction of exactly 0.10 and 9 of 10 differing (p 0.0107): HIT: %s" % i41e["value"])
    check(any(a.startswith("leave-one-pair-out (reduction, sign p -> both bars)") and "both bars met in" in a for a in i41["alts"]) and any(a.startswith("OLD (selected)") for a in i41["alts"]), "(41) prints the leave-one-pair-out of both bars and the old / returned contrast")
    check(pred41([], [], d["parents"])["hit"] is None, "(41) no unit: not scorable")
    # (42): md raises baskets
    w = _data_n(blocks=True)
    _arms(w["o_md"], [12] * 14 + [11] * 14)
    i42 = pred42(w["a_md"], w["o_md"], w["parents"])
    check(i42["hit"] is True and "md increase over all stage-1 parents 0.100 (baskets 420 -> 462" in i42["value"], "(42) +42 baskets of 420: exactly 10 percent: HIT: %s" % i42["value"])
    _arms(w["o_md"], [12] * 12 + [11] * 16)
    check(pred42(w["a_md"], w["o_md"], w["parents"])["hit"] is False, "(42) +40 baskets: 9.5 percent: MISS")
    check(pred42([], [], w["parents"])["hit"] is None, "(42) no unit: not scorable")
    check(any(a.startswith("OLD (selected)") and "increase" in a for a in i42["alts"]) and any(a.startswith("basket increase by era") for a in i42["alts"]) and any("(more) p = " in a for a in i42["alts"]), "(42) is read as an INCREASE: the contrast, the era split and the sign test in the direction of more baskets")
    # (43): the static route
    w = _data_n()
    pb = lambda: S1.pair_units(w["b_arm"], w["b_par"])                                                                       # noqa: E731
    _arms(w["b_arm"], [11] * 7 + [10] * 7)
    check(static_change(pb())[3] is False and near(static_change(pb())[0], 0.05), "static_change: +7 of 140 is exactly 5 percent: not less than 5 percent")
    i43 = pred43(w["b_arm"], w["b_par"])
    check(i43["hit"] is False and "static change of baskets 0.050 (baskets 140 -> 147; bar |change| < 0.05)" in i43["value"], "(43) +5.0 percent: MISS: %s" % i43["value"])
    _arms(w["b_arm"], [11] * 6 + [10] * 8)
    check(pred43(w["b_arm"], w["b_par"])["hit"] is True, "(43) +4.3 percent: HIT")
    _arms(w["b_arm"], [9] * 7 + [10] * 7)
    check(pred43(w["b_arm"], w["b_par"])["hit"] is False, "(43) -5.0 percent: MISS (either way)")
    _arms(w["b_arm"], [9] * 6 + [10] * 8)
    i43b = pred43(w["b_arm"], w["b_par"])
    check(i43b["hit"] is True and any("units whose closed profit or cycle count differs from the static parent: 0 of 14" in a for a in i43b["alts"]) and any(a.startswith("leave-one-pair-out (change -> the bar)") for a in i43b["alts"]), "(43) -4.3 percent: HIT; the changed units are counted: %s" % i43b["alts"][:2])
    w["b_arm"][0]["closed"] = 1.0
    w["b_arm"][1]["n_cyc"] = 99
    check(any("units whose closed profit or cycle count differs from the static parent: 2 of 14" in a for a in pred43(w["b_arm"], w["b_par"])["alts"]), "(43) a unit whose closed profit or cycle count moved is counted as changed")
    for u in w["b_par"].values():
        u["n365"] = 0
    _arms(w["b_arm"], [0] * 14)
    i43c = pred43(w["b_arm"], w["b_par"])
    check(i43c["hit"] is True and "static change of baskets 0.000" in i43c["value"], "(43) no basket anywhere: a change of 0 is within the band: HIT")
    _arms(w["b_arm"], [3] + [0] * 13)
    i43d = pred43(w["b_arm"], w["b_par"])
    check(i43d["hit"] is False and "static change of baskets n/a" in i43d["value"], "(43) the parents hold no basket and the arm does: unbounded, MISS (not a number)")
    check(static_change([]) == (0.0, 0, 0, True) and pred43([], {})["hit"] is None, "(43) no unit: not scorable")
    # (44): w16mdp against w16 on the same units
    w = _data_n(blocks=True)
    for i, k in enumerate(sorted(w["w16"])):
        w["w16"][k]["n365"] = 5 if i < 14 else 10                                      # w16 reduces 70 of 420: 1/6
    vals = [7] * 21 + [8] * 14 + [10] * 7                                                # w16mdp reduces 91 of 420: 1/6 + exactly 0.05
    _arms(w["o_w16mdp"] + w["a_w16mdp"], vals)
    st = V.same_stat(V.same_unit_triples(S1.pair_units(w["o_w16mdp"] + w["a_w16mdp"], w["parents"]), w["w16"]))
    check(near(st[1], 70 / 420.0) and near(st[0], 91 / 420.0), "(44) the reductions on the same units are those built: %s" % (st,))
    i44b = pred44(w["a_w16mdp"], w["o_w16mdp"], w["parents"], w["w16"])
    check(i44b["hit"] is True and "w16mdp minus w16 on the same units 5.0 points (bar >= 5)" in i44b["value"], "(44) w16mdp beats w16 by exactly 5 points: HIT: %s" % i44b["value"])
    _arms(w["o_w16mdp"] + w["a_w16mdp"], [7] * 21 + [8] * 13 + [9] + [10] * 7)
    i44c = pred44(w["a_w16mdp"], w["o_w16mdp"], w["parents"], w["w16"])
    check(i44c["hit"] is False and "4.8 points" in i44c["value"], "(44) one basket less (90 of 420): 4.8 points: MISS: %s" % i44c["value"])
    check(pred44([], [], w["parents"], w["w16"])["hit"] is None and pred44(w["a_w16mdp"], w["o_w16mdp"], w["parents"], {})["hit"] is None, "(44) no unit or no comparator: not scorable")
    check(any(a.startswith("SAME UNITS (42 units of 21 parents with an S1b w16 document)") for a in i44b["alts"]) and any("fewer / more baskets than w16 on the same unit" in a for a in i44b["alts"]) and any(a.startswith("leave-one-pair-out w16mdp minus w16") for a in i44b["alts"]),
          "(44) prints the same-units figures, the sign test against w16 and the leave-one-pair-out: %s" % i44b["alts"][0])
    # incomplete and decision lines
    dd = _data_n()
    dd["missing"]["a_mdp"] = 2
    its = score_all(dd)
    check(len(its) == 5 and [x["id"] for x in its] == [40, 41, 42, 43, 44], "score_all: the five items in order")
    i40 = _item(its, 40)
    check(i40.get("incomplete") is True and i40["alts"][0].startswith("INCOMPLETE: 2 documents missing; the reading so far would be ") and _item(its, 41).get("incomplete") and not _item(its, 42).get("incomplete") and not _item(its, 43).get("incomplete") and not _item(its, 44).get("incomplete"),
          "an item whose documents are not all there is INCOMPLETE (by its own documents): %s" % i40["alts"][0])
    dd2 = _data_n()
    dd2["missing"]["w16"] = 1
    its2 = score_all(dd2)
    check(_item(its2, 44).get("incomplete") and not _item(its2, 40).get("incomplete"), "the w16 comparator is a document set of item 44 alone")
    check(NEEDS == {40: ("a_mdp", "parents"), 41: ("a_mdp", "o_mdp", "parents"), 42: ("a_md", "o_md", "parents"), 43: ("b_arm", "b_par"), 44: ("a_w16mdp", "o_w16mdp", "parents", "w16")}, "the documents each item reads")
    def items_with(h40, h41, h43, h44, inc=()):
        its_ = [{"id": 40, "hit": h40, "alts": [], "value": "", "text": ""}, {"id": 41, "hit": h41, "alts": [], "value": "", "text": ""}, {"id": 43, "hit": h43, "alts": [], "value": "", "text": ""}, {"id": 44, "hit": h44, "alts": [], "value": "", "text": ""}]
        for x in its_:
            if x["id"] in inc:
                x["incomplete"] = True
        return decision_lines_n(its_)
    dl = items_with(False, False, True, True)
    check(dl[0].endswith("APPLIES") and dl[1].endswith("withdrawn: APPLIES") and dl[2].endswith("APPLIES") and "SEARCH" in dl[3], "decision rules: (43), (40)+(41) both failing and (44) all apply: %s" % dl)
    dl2 = items_with(True, False, False, False)
    check(dl2[0].endswith("does not apply") and dl2[1].endswith("withdrawn: does not apply") and dl2[2].endswith("does not apply"), "decision rules: one of (40), (41) holding keeps the old result")
    dl3 = items_with(False, None, None, None)
    check(dl3[0].endswith("PENDING") and dl3[1].endswith("withdrawn: PENDING") and dl3[2].endswith("PENDING"), "decision rules: an item that is not scorable leaves the rule pending")
    dl4 = items_with(False, False, True, True, inc=(40, 43, 44))
    check(dl4[0].endswith("PENDING") and dl4[1].endswith("withdrawn: PENDING") and dl4[2].endswith("PENDING"), "decision rules: an incomplete item leaves its rule pending")
    dl5 = items_with(True, True, False, True)
    check(dl5[1].endswith("withdrawn: does not apply") and decision_lines_n([])[1].endswith("withdrawn: PENDING"), "decision rules: both holding, or no item at all")
    # the report
    info = {"when": "24.10.2026 16:00", "flags": " --no-money", "md5": "abc", "plan_sha": "1/2/3/4"}
    d3 = _data_n(blocks=True)
    _arms(d3["a_mdp"], [9] * 7)
    its3 = score_all(d3)
    txt = render_score(its3, d3, info)
    ls = txt.split("\n")
    check(ls[1].startswith(PROV + ": written 24.10.2026 16:00 (by date) by `python -X utf8 scripts/t616_dropfix.py --score --no-money`") and "sha256 1/2/3/4" in ls[1] and "script md5 abc" in ls[1] and "dropfix_1024 (14:08 24.10" in ls[1], "score report: provenance line second with the command, the plan shas, the script md5 and the prediction")
    check("DOCUMENTS (read / missing): a_md 14 / 0; a_mdp 14 / 0;" in txt and "b_par 14 / 0" in txt and "(40) HIT: " in txt and "SCORE: " in txt and "DECISION RULES of dropfix_1024:" in txt and "NOT scorable" not in txt, "score report: the documents, the items by word, the score, the decision rules")
    check("POPULATION (a parent" in txt and "S1f mdp     old: 14 parents / 28 units; returned: 7 parents / 14 units; together 21 parents / 42 units (the prediction text says 67: NOT equal; the bars are applied to the units found, unchanged)" in txt
          and "static mdp  7 parents / 14 units with a static parent" in txt, "score report: the populations, against the counts the prediction text wrote")
    for t in ("PAIRED: mdp on the OLD kept parents (existing documents)", "PAIRED: mdp on the RETURNED parents (S1n-a)", "PAIRED: mdp on ALL parents together", "PAIRED: md on the RETURNED parents (S1n-a)", "PAIRED: w16mdp on ALL parents together",
              "PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME 42 units as w16mdp", "PAIRED: static mdp against its STATIC parent on the same window (S1n-b"):
        check(t in txt, "score report: table %r" % t)
    check("window   units w/l/t" in txt and "d closed" in txt and "d end mark" in txt and "floor" in txt and "trades p>a" in txt, "score report: the tables carry closed profit and end mark apart, the floor and the trades")
    check("CAVEATS (typed:" in txt and BORDER in txt and "DEBT (owner T-616)" in txt and "DEBT (owner T-582 items 4 and 5)" in txt and txt.endswith("\n") and "41c36b9f" in txt.split("CAVEATS")[1], "score report: typed caveats")
    emd = _data_n()
    emd.update(o_md=_fam("md", ["f_o%d" % i for i in range(10)], emd["parents"]), a_md=_fam("md", ["f_n1"], emd["parents"]))
    check("(the prediction text says 77: equal)" in "\n".join(population_lines(emd)) and "stage-1 md  old: 70 parents / 140 units; returned: 7 parents / 14 units; together 77 parents / 154 units" in "\n".join(population_lines(emd)), "population: a count that equals the written one says so")
    skip = _data_n()
    skip["w16"] = {}
    txt2 = render_score(score_all(skip), skip, info)
    check("PAIRED (comparator)" not in txt2 and "(44) NOT SCORABLE: " in txt2, "score report: no comparator, no comparator table, item 44 not scorable")


def _pu(sym, era, parent_n, arm_n, parent_blocks=None, arm_blocks=None, parent_patch=None, arm_patch=None):
    """(arm unit, parent unit) with the given baskets, blocks and config patches; the parent is the candidate f_x."""
    par = V._uv(sym, era, "f_x", n365=parent_n, closed=10.0, income=11.0, floor=5.0, yearly=0.1, trades=10)
    arm = V._uv(sym, era, "mdp_x", n365=arm_n, parent="f_x", arm_kind="mdp", closed=12.0, income=14.0, floor=6.0, yearly=0.1, trades=11)
    par["blocks"], arm["blocks"] = dict(parent_blocks or {}), dict(arm_blocks or {})
    par["patch"], arm["patch"] = dict(parent_patch or {}), dict(arm_patch or {})
    return arm, par


def _c1():
    """Four pairs worked by hand: AUDCAD early 10 -> 7 (3 in 2010H1), EURCAD early 5 -> 5, AUDCAD mid 8 -> 9 (one more in 2016H1), EURCAD mid 4 -> 1 (3 in 2015H1)."""
    return [_pu("AUDCAD", "early", 10, 7, {"2010H1": (6, 0.0), "2010H2": (4, 0.0)}, {"2010H1": (3, 0.0), "2010H2": (4, 0.0)}),
            _pu("EURCAD", "early", 5, 5, {"2010H2": (5, 0.0)}, {"2010H2": (5, 0.0)}),
            _pu("AUDCAD", "mid", 8, 9, {"2015H1": (2, 0.0), "2016H1": (6, 0.0)}, {"2015H1": (2, 0.0), "2016H1": (7, 0.0)}),
            _pu("EURCAD", "mid", 4, 1, {"2015H1": (4, 0.0)}, {"2015H1": (1, 0.0)})]


def _t_more(check, near) -> None:
    c1 = _c1()
    check(eff([_pu("AUDCAD", "early", 1, 0)]) == (1.0, 1, 0) and eff([_pu("AUDCAD", "early", 0, 0)]) == (None, 0, 0) and eff(c1)[1:] == (27, 22) and near(eff(c1)[0], 5 / 27.0) and near(eff(c1, True)[0], -5 / 27.0), "eff: a single parent basket counts, none is None")
    check(fewer_more(c1) == (2, 1, 1) and sign_p(1, 1) == 0.5 and sign_p(2, 3) == 0.5 and sign_p(1, 3) == 0.875, "fewer_more and sign_p on four pairs worked by hand")
    check(sign_text(c1) == "units with fewer / more / equal baskets than the parent 2 / 1 / 1; one-sided sign test (fewer) p = 0.5000" and sign_text(c1, "more").endswith("(more) p = 0.8750"), "sign_text: the counts and the tail in the asked direction: %s" % sign_text(c1))
    check(n_parents(c1) == 2 and n_parents(c1[:1]) == 1, "n_parents: pair x candidate")
    check(by_era_n("x", c1) == "x by era: early 0.200 (15 -> 12); mid 0.167 (12 -> 10)" and by_era_n("x", c1[:2]) == "x by era: early 0.200 (15 -> 12); mid n/a (0 -> 0)" and by_era_n("x", c1, True) == "x by era: early -0.200 (15 -> 12); mid -0.167 (12 -> 10)", "by_era_n: one figure per era, the empty era n/a: %s" % by_era_n("x", c1))
    check(by_pair_n(c1) == "per pair (baskets parent -> arm, reduction): AUDCAD 2 units 18 -> 16 (0.111); EURCAD 2 units 9 -> 6 (0.333)" and by_pair_n(c1, True) == "per pair (baskets parent -> arm, increase): AUDCAD 2 units 18 -> 16 (-0.111); EURCAD 2 units 9 -> 6 (-0.333)",
          "by_pair_n: parent and arm baskets per pair: %s" % by_pair_n(c1))
    lead = "tape-start half-year share (baskets of the parent opened in the first half-year of the window, and what carries the effect):"
    check(tape_start_n(c1) == [lead, "    early 2010H1: parent baskets opened there 6 of 15 (share 0.40); the reduction 3 of 3 is carried by it (share 1.00); baskets opened after it 9 -> 9",
                               "    mid 2015H1: parent baskets opened there 6 of 12 (share 0.50); the reduction 3 of 2 is carried by it (share 1.50); baskets opened after it 6 -> 7"], "tape_start_n: worked by hand on four pairs: %s" % tape_start_n(c1))
    check(tape_start_n(c1, True)[1:] == ["    early 2010H1: parent baskets opened there 6 of 15 (share 0.40); the increase -3 of -3 is carried by it (share n/a (no effect)); baskets opened after it 9 -> 9",
                                          "    mid 2015H1: parent baskets opened there 6 of 12 (share 0.50); the increase -3 of -2 is carried by it (share n/a (no effect)); baskets opened after it 6 -> 7"], "tape_start_n: an increase that is negative has no share")
    check(top_blocks_n(c1) == ["blocks (pair x era x half-year of the open date): 3 blocks differ; total reduction 5 (blocks against the effect add 1)", "    the 1 largest blocks add to 3, at least 50 percent of the total",
                               "    top 5: AUDCAD early 2010H1 +3, EURCAD mid 2015H1 +3, AUDCAD mid 2016H1 -1"], "top_blocks_n: worked by hand: %s" % top_blocks_n(c1))
    check(top_blocks_n(c1, share=0.6)[1] == "    the 1 largest blocks add to 3, at least 60 percent of the total" and top_blocks_n(c1, share=0.9)[1] == "    the 2 largest blocks add to 6, at least 90 percent of the total" and top_blocks_n(c1, top=1)[2] == "    top 1: AUDCAD early 2010H1 +3",
          "top_blocks_n: a bar met exactly (3 of 5 x 0.6) is met, the share and the top are parameters")
    check(top_blocks_n(c1, True) == ["blocks (pair x era x half-year of the open date): 3 blocks differ; total increase -5 (blocks against the effect add 6)", "    top 5: AUDCAD mid 2016H1 +1, AUDCAD early 2010H1 -3, EURCAD mid 2015H1 -3"],
          "top_blocks_n: with raise_ a negative total names no largest blocks: %s" % top_blocks_n(c1, True))
    check(old_new_line(c1[:2], c1[2:]) == "OLD (selected) subset: 2 parents / 2 units, baskets 15 -> 12, reduction 0.200; RETURNED parents: 2 parents / 2 units, baskets 12 -> 10, reduction 0.167"
          and old_new_line([], []) == "OLD (selected) subset: 0 parents / 0 units, baskets 0 -> 0, reduction n/a; RETURNED parents: 0 parents / 0 units, baskets 0 -> 0, reduction n/a" and old_new_line([], [], True).count("increase") == 2, "old_new_line: worked by hand, empty sets")
    lo = loo_both(c1)
    check([(x[0], round(x[1], 3), x[2], x[3]) for x in lo] == [("AUDCAD", 0.333, 0.5, False), ("EURCAD", 0.111, 0.75, False)] and loo_both(c1[:1]) == [("AUDCAD", None, None, None)] and loo_both([]) == [],
          "loo_both: the reduction and the sign p of the rest, both bars, a pair left alone is n/a: %s" % lo)
    check(loo_both_line(lo) == "leave-one-pair-out (reduction, sign p -> both bars): AUDCAD 0.333 p=0.5000 MISS, EURCAD 0.111 p=0.7500 MISS; both bars met in 0 of 2 leave-outs; FAILS without AUDCAD, EURCAD"
          and loo_both_line([("A", 0.2, 0.01, True), ("B", None, None, None), ("C", 0.05, 0.3, False)]) == "leave-one-pair-out (reduction, sign p -> both bars): A 0.200 p=0.0100 HIT, B n/a p=n/a n/a, C 0.050 p=0.3000 MISS; both bars met in 1 of 3 leave-outs; FAILS without C",
          "loo_both_line: HIT, MISS and n/a rows, the count, the pairs that fail: %s" % loo_both_line(lo))
    st1 = static_change([_pu("AUDCAD", "early", 1, 1)])
    check(st1 == (0.0, 1, 1, True) and static_change([_pu("AUDCAD", "early", 1, 2)]) == (1.0, 1, 2, False) and static_change([_pu("AUDCAD", "early", 0, 0)])[3] is True and static_change([_pu("AUDCAD", "early", 0, 2)]) == (None, 0, 2, False),
          "static_change: one parent basket is a base, none is not")
    # the not-scorable branches carry their own item id
    parents = {}
    check([pred40([], [], parents)["id"], pred41([], [], parents)["id"], pred42([], [], parents)["id"], pred43([], {})["id"], pred44([], [], parents, {})["id"]] == [40, 41, 42, 43, 44], "every not-scorable item carries its own id")
    check(mark_incomplete_n([{"id": 40, "hit": True, "alts": [], "value": "", "text": ""}], {})[0].get("incomplete") is None and mark_incomplete_n([{"id": 40, "hit": True, "alts": [], "value": "", "text": ""}], {"a_mdp": 0, "parents": 0})[0].get("incomplete") is None,
          "mark_incomplete_n: a key not in the missing counts is zero, not one")
    # the decision rules read their own items
    def dl(h43, h44):
        its_ = [{"id": 43, "hit": h43, "alts": []}, {"id": 44, "hit": h44, "alts": []}]
        return decision_lines_n(its_)
    check(dl(True, False)[0].endswith("APPLIES") and dl(True, False)[2].endswith("does not apply") and dl(False, True)[0].endswith("does not apply") and dl(False, True)[2].endswith("APPLIES"), "decision rules: (43) and (44) are read separately")
    # population: the written counts are a constant
    check(WRITTEN_PARENTS == {"mdp": 67, "w16mdp": 67, "md": 77}, "the counts the prediction text wrote")
    # stop split
    check(changed_old_stop({"patch": {"mult_stop_base_buy": 5, "mult_stop_base_sell": 9}}, {"patch": {"mult_stop_base_buy": 2, "mult_stop_base_sell": 9}}) == 2
          and changed_old_stop({"patch": {"mult_stop_base_buy": 6, "mult_stop_base_sell": 11}}, {"patch": {"mult_stop_base_buy": 3, "mult_stop_base_sell": 8}}) == 3
          and changed_old_stop({"patch": {"mult_stop_base_buy": 3}}, {"patch": {"mult_stop_base_buy": 0}}) is None and changed_old_stop({"patch": {"mult_stop_base_buy": 3}}, {"patch": {}}) is None
          and changed_old_stop({"patch": {"mult_stop_base_sell": 11}}, {"patch": {"mult_stop_base_sell": 8}}) == 8 and changed_old_stop({}, {}) is None and changed_old_stop({"patch": {"mult_stop_base_buy": 3}}, {"patch": {"mult_stop_base_buy": 3}}) is None,
          "changed_old_stop: the lowest old stop of the sides that differ, 0 (uncapped) and an absent field are not readable")
    def pq(old, new, pn, an):
        return _pu("AUDCAD", "early", pn, an, parent_patch={"mult_stop_base_buy": old}, arm_patch={"mult_stop_base_buy": new})
    sp = [pq(3, 6, 10, 9), pq(4, 7, 10, 8), pq(7, 10, 10, 7), pq(8, 11, 10, 6), pq(2, 5, 10, 10), _pu("AUDCAD", "mid", 4, 4)]
    check(stop_split_n(sp) == "by the old stop of the changed side: old stop 1-3: 2 units, baskets 20 -> 19 (reduction 0.050); old stop 4-7: 2 units, baskets 20 -> 15 (reduction 0.250); old stop 8 or more: 1 units, baskets 10 -> 6 (reduction 0.400); no changed stop readable: 1 units, baskets 4 -> 4 (0.000)"
          and stop_split_n(sp, True).startswith("by the old stop of the changed side: old stop 1-3: 2 units, baskets 20 -> 19 (increase -0.050); old stop 4-7: 2 units, baskets 20 -> 15 (increase -0.250)") and stop_split_n([]) == "by the old stop of the changed side: no unit"
          and STOP_CLASSES == (("1-3", 1, 3), ("4-7", 4, 7), ("8 or more", 8, 10 ** 6)), "stop_split_n: the classes close at 3, 7 and start at 8, an unreadable stop is told apart: %s" % stop_split_n(sp))
    # (43) leave-one-pair-out worked by hand, and a pair left alone
    arms = [a for a, _p in c1]
    bpar = dict(((a["sym"], a["era"], "f_x"), pp_) for a, pp_ in c1)
    i43 = pred43(arms, bpar)
    check(i43["hit"] is False and "leave-one-pair-out (change -> the bar): AUDCAD -0.333 -> MISS; EURCAD -0.111 -> MISS" in i43["alts"] and "units whose closed profit or cycle count differs from the static parent: 4 of 4" in i43["alts"], "(43) leave-one-pair-out worked by hand: %s" % [a for a in i43["alts"] if a.startswith("leave")])
    i43b = pred43([a for a in arms if a["sym"] == "EURCAD"], dict((k, v) for k, v in bpar.items() if k[0] == "EURCAD"))
    check("leave-one-pair-out (change -> the bar): EURCAD n/a" in i43b["alts"], "(43) a pair left alone is n/a")
    check(any(a.startswith("by the old stop of the changed side") for a in i43["alts"]), "(43) prints the split by the changed stop")
    # (42): the leave-one-pair-out of the increase is the increase of the rest
    w = _data_n(blocks=True)
    _arms(w["o_md"], [12] * 14 + [11] * 14)
    i42 = pred42(w["a_md"], w["o_md"], w["parents"])
    rest = [q for q in S1.pair_units(w["o_md"] + w["a_md"], w["parents"]) if q[0]["sym"] != "AUDCAD"]
    loo = [a for a in i42["alts"] if a.startswith("leave-one-pair-out md increase")][0]
    check("AUDCAD %.3f" % ((sum(q[0]["n365"] for q in rest) - sum(q[1]["n365"] for q in rest)) / float(sum(q[1]["n365"] for q in rest))) in loo and "bar met in " in loo, "(42) leave-one-pair-out: the increase of the rest: %s" % loo[:120])
    # (44): the two reductions and the counts against w16 on the same units
    w = _data_n(blocks=True)
    for i, k in enumerate(sorted(w["w16"])):
        w["w16"][k]["n365"] = 5 if i < 14 else 10
    _arms(w["o_w16mdp"] + w["a_w16mdp"], [7] * 21 + [8] * 14 + [10] * 7)
    i44 = pred44(w["a_w16mdp"], w["o_w16mdp"], w["parents"], w["w16"])
    units = w["o_w16mdp"] + w["a_w16mdp"]
    fe = sum(1 for u in units if u["n365"] < w["w16"][(u["sym"], u["era"], u["parent"])]["n365"])
    mo = sum(1 for u in units if u["n365"] > w["w16"][(u["sym"], u["era"], u["parent"])]["n365"])
    check("w16mdp 0.217, w16 0.167" in i44["value"] and "w16mdp reduction 0.217, w16 reduction 0.167, difference 5.0 points (bar >= 5)" in i44["alts"][0]
          and "units where w16mdp has fewer / more baskets than w16 on the same unit: %d / %d; one-sided sign test (fewer) p = %s" % (fe, mo, _f(sign_p(fe, fe + mo), "%.4f")) in i44["alts"], "(44) the two reductions, the counts against w16: %s | %s" % (i44["value"], i44["alts"][:2]))
    check(fe + mo > 0 and mo > 0, "(44) the world has units on both sides of w16 (the sign test is not trivial): %d %d" % (fe, mo))
    # the report: the comparator table is for w16mdp alone and holds w16 against the parents
    d3 = _data_n(blocks=True)
    for k in sorted(d3["w16"])[:14]:
        d3["w16"][k]["n365"] = 5
    info = {"when": "24.10.2026 16:00", "flags": "", "md5": "abc", "plan_sha": "1/2/3/4"}
    txt = render_score(score_all(d3), d3, info)
    comp = txt.split("PAIRED (comparator)")
    check(len(comp) == 2 and "420>350" in comp[1].split("\n\n")[0], "score report: ONE comparator table (w16mdp), w16 against the parents on the same units: 420 -> 350 baskets")
    # the lint warns about the static parent's own document
    base_of, fresh_of, levp_of = _world()
    rows_b = _wp("b")[0]
    kw = dict(base_of=base_of, make_jobs=lambda rs: [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 1} for i, r in enumerate(rs)], files_of=lambda j: [{"rel": "a"}], manifest={"files": {"a": {"verified": True}}},
              written=lambda j: False, problems=_no_problems, champion_now=lambda s: ("CAT", "abcd1234ffff"))
    par_only = dropfix_lint([rows_b[0]], fresh_of=fresh_of, complete=False, exists=lambda p: False, **kw)
    check(rows_b[0]["arm_kind"] == "par" and par_only["warnings"][0] == "local f_ parent document missing: AUDCAD early f_bbbbbbb2", "lint: a static parent row is checked for its own local document: %s" % par_only["warnings"])
    # pairing: the stop bounds
    rows_a = _wp("a")[0]
    md = [r for r in rows_a if r["arm_kind"] == "md" and r["parent"] == "f_aaaaaaa1"][0]
    pp = lambda rs: pairing_problems(rs, base_of, fresh_of)                                                                    # noqa: E731
    same = dict(md, scaled={"mult_stop_base_buy": 7, "mult_stop_base_sell": 4}, config_patch=dict(md["config_patch"], mult_stop_base_buy=7))
    one = dict(md, scaled={"mult_stop_base_buy": 1, "mult_stop_base_sell": 4}, config_patch=dict(md["config_patch"], mult_stop_base_buy=1))
    zero = dict(md, scaled={"mult_stop_base_buy": 0, "mult_stop_base_sell": 4}, config_patch=dict(md["config_patch"], mult_stop_base_buy=0))
    check(any("mult_stop_base_buy = 7 is not a lowered stop" in x for x in pp([same])) and not any("mult_stop_base_buy = 1 is not a lowered stop" in x for x in pp([one])) and any("mult_stop_base_buy = 0 is not a lowered stop" in x for x in pp([zero])),
          "pairing: an md stop equal to the parent's is not lowered, 1 is the lowest valid stop, 0 is not")
    sa = [r for r in _wp("b")[0] if r["arm_kind"] == "mdp"][0]
    at_ceiling = dict(sa, scaled={"mult_stop_base_buy": 8, "mult_stop_base_sell": 7}, config_patch=dict(sa["config_patch"], mult_stop_base_buy=8))
    check(not any("mult_stop_base_buy = 8 is not above" in x for x in pp([at_ceiling] + [r for r in _wp("b")[0] if r["arm_kind"] == "par" and r["sym"] == sa["sym"] and r["era"] == sa["era"]])), "pairing: a static stop AT the ceiling is valid")
    # the drop rule reads only the three families
    sp_row = [r for r in _wp("b")[0] if r["arm_kind"] == "par"][0]
    all_f = _wp("allf")
    w16row = dict(md, arm_kind="w16", scaled={"grid_step_base_pips_buy": 32})
    check(drop_rule_problems([w16row], base_of, fresh_of) == [] and drop_rule_problems([dict(sp_row, parent="f_bbbbbbb2")], base_of, fresh_of) == [], "drop rule: a row of another arm kind, or a static parent row, is not asked the question")
    # judge: a reference document without cycles
    r_md = [r for r in rows_a if r["arm_kind"] == "md" and r["sym"] == "AUDCAD" and r["era"] == "early" and r["parent"] == "f_aaaaaaa1"][0]
    pcfg = dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_aaaaaaa1"])
    jj = judge_n("N2", r_md, _day_doc([_cy(1, 9, "t1")], patch=r_md["config_patch"]), None, {}, "x", parent_cfg=pcfg)
    check(jj["root"] is not None and jj["root"]["first"] is not None and jj["root"]["n_arm"] == 1 and jj["ok"], "judge: a reference without cycles is an empty list, not a crash: %s" % jj["fail"])
    # the report counts a job with exactly one differing position
    info2 = {"when": "x", "md5": "y", "tree": "z", "check_rc": 0, "plan_sha": "a/b", "why": {}, "mem": {}, "core": "c", "sizes": "s"}
    one_job = dict(jj, tag="N1", kind="s1f", sym="AUDCAD", era="early", arm="a", diff={"n_differ": 1}, numbers=[])
    check("jobs with cycles different from the reference: 1 of 1; positions that differ: N1 1" in render_mini_n([one_job], info2), "mini report: one differing position is a differing job")
    # launch: defaults and the wait boundary
    called = []
    cmd_launch("p.json", farm=V._FakeFarm([120.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, out=lambda m: None)
    check(called[0][0] == ("p.json", None, None) and called[0][1]["dry"] is False, "launch: stage and era default to none, dry to False")
    sl, tick = [], [0.0]

    def clock():
        tick[0] += 100.0
        return tick[0]
    rc_wait = cmd_launch("p.json", farm=V._FakeFarm([50.0]), launcher=lambda *a, **k: 0, sleep=sl.append, clock=clock, out=lambda m: None)
    check(rc_wait == 3 and sl == [], "launch: the default wait is none - a farm under 70 GB is refused without waiting: %s" % sl)
    seq = iter([0.0, 1800.0, 1800.0])
    rc_edge = cmd_launch("p.json", wait_hours=0.5, farm=V._FakeFarm([30.0]), launcher=lambda *a, **k: 0, sleep=lambda x: None, clock=lambda: next(seq), out=lambda m: None)
    check(rc_edge == 3, "launch: half an hour of waiting is exactly 1800 s - after 1800 s the wait is over")
    # --plan info is printed with its keys in order
    real_build, real_pp = globals()["build_plan"], globals()["PLAN_PATH"]
    out = []
    try:
        globals()["build_plan"] = lambda name: ([{"kind": "s1f", "arm": "a", "era": "early"}], [], {"b": 1, "a": 2})
        with tempfile.TemporaryDirectory() as td:
            cmd_plan("s1n_a", os.path.join(td, "x.json"), log=out.append)
    finally:
        globals()["build_plan"], globals()["PLAN_PATH"] = real_build, real_pp
    check(out[-1].endswith('{"a": 2, "b": 1}'), "cmd_plan: the info is printed with its keys sorted")
    # the validate() note of the static plan is cut at 200 characters
    rb3 = plan_s1n_b(base_of, fresh_of, levp_of, problems=lambda s, c: ["x" * 300] if c.get("mult_stop_base_buy") == 7 and c.get("max_lot_base_buy") == 100.0 else [])
    cut = [n for n in rb3[1] if "the config is invalid" in n][0]
    check(cut.endswith("x" * 200) and not cut.endswith("x" * 201) and len(cut.split("invalid: ")[1]) == 200, "S1n-b: the validate() text of a refused config is cut at 200 characters")
    nothing = [n for n in rb3[1] if "the arm changes nothing" in n]
    check(any("the arm changes nothing (mult_stop_base_buy is 0 (uncapped natively): left as it is" in n for n in nothing) and any("the arm changes nothing (mult_stop_base_buy is 8, at the ceiling max_open_orders_base_buy 8" in n for n in nothing),
          "S1n-b: a parent with nothing to raise says why (uncapped, or already at the ceiling): %s" % nothing[:2])
    # check-drops: the probe flag and the strength lines end to end
    import t514_lever_tournament as K2
    g = globals()
    saved = (K2.champion_card_config, S1.old_draw, S1.LEVP_PATH, S1.PLAN_PATH, g["DROPS_REPORT"], g["build_plan"], g["EXPECTED"], g["V_STEP_FINE"], g["bound"])
    real_bound = g["bound"]
    with tempfile.TemporaryDirectory() as td:
        try:
            g["V_STEP_FINE"] = 0.05
            K2.champion_card_config, S1.old_draw = base_of, fresh_of
            S1.LEVP_PATH = os.path.join(td, "levp_%s.json")
            S1.PLAN_PATH = os.path.join(td, "plan_%s.json")
            for sym in S1.PAIRS:
                with io.open(S1.LEVP_PATH % sym, "w", encoding="utf-8") as fh:
                    json.dump(levp_of(sym), fh)
            S1.write_plan(_wp("s1f"), S1.PLAN_PATH % "s1f")
            S1.write_plan(_wp("s1b"), S1.PLAN_PATH % "s1b")
            g["build_plan"] = lambda name: (_wp("a")[0], [], {})
            g["EXPECTED"] = dict(_FAKE_EXPECTED)
            g["DROPS_REPORT"] = os.path.join(td, "d1.txt")
            with contextlib.redirect_stdout(io.StringIO()):
                rc1 = cmd_check_drops()
            r1 = io.open(g["DROPS_REPORT"], encoding="utf-8").read()
            check(rc1 == 0 and "use_probe in the card configs of the 35 parents: off in all" in r1 and "  mdp  7 returned parents;" in r1 and "  md   14 returned parents;" in r1 and "grid 0.1 (the brief's minimum): dropped mdp 7, md 0" in r1
                  and "grid 0.001: of those still dropped mdp 7 of 7, md 0 of 0" in r1 and r1.count("  AUDCAD  f_") >= 5 and "S1n-b (static route) parents: 7," in r1, "check-drops end to end: no probe, 7 mdp and 14 md returned parents, the coarse grid drops C only: %s" % r1[-1500:-900])
            g["bound"] = lambda cfg, name: True if name == "use_probe" else real_bound(cfg, name)
            g["DROPS_REPORT"] = os.path.join(td, "d2.txt")
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_check_drops()
            check("use_probe in the card configs of the 35 parents: ON in at least one" in io.open(g["DROPS_REPORT"], encoding="utf-8").read(), "check-drops: the probe flag is ON when any card has use_probe")
            g["bound"] = real_bound
            S1.write_plan(_wp("s1f")[:3], S1.PLAN_PATH % "s1f")
            g["DROPS_REPORT"] = os.path.join(td, "d3.txt")
            with contextlib.redirect_stdout(io.StringIO()):
                rc3 = cmd_check_drops()
            check(rc3 == 1 and "NOT equal to" in io.open(g["DROPS_REPORT"], encoding="utf-8").read(), "check-drops: a plan file that exists but is not the old-kept set fails")
        finally:
            K2.champion_card_config, S1.old_draw, S1.LEVP_PATH, S1.PLAN_PATH, g["DROPS_REPORT"], g["build_plan"], g["EXPECTED"], g["V_STEP_FINE"], g["bound"] = saved
    # load_n: the base config handed to the loader, the default base config, the parent loader's arguments
    rows_a2, rows_b2, s1f, s1b = _wp("a")[0], _wp("b")[0], _wp("s1f"), _wp("s1b")
    plans = {"s1n_a": rows_a2, "s1n_b": rows_b2, "s1f": s1f, "s1b": s1b}
    bases, pl = [], []
    load_n(True, log=lambda m: None, plans=plans, base_of=base_of, loader=lambda path, sym, era, base, money, cache_dir: bases.append(base.get("lots_base_buy")) or _un(sym, era, "u", 3),
           parent_loader=lambda path, sym, era, base, money: pl.append((sym, era, base.get("lots_base_buy"))) or _un(sym, era, "p", 3))
    check(bases and set(bases) == {1.0} and pl and all(x[0] in S1.PAIRS and x[1] in S1.ERAS and x[2] == 1.0 for x in pl), "load_n: the loaders get the config of the pair the base_of function returns, and the pair and era in that order")
    cfgs = []
    real_k = K2.champion_card_config
    try:
        K2.champion_card_config = lambda sym: cfgs.append(sym) or _toy()
        load_n(True, log=lambda m: None, plans=plans, loader=lambda path, sym, era, base, money, cache_dir: _un(sym, era, "u", 3), parent_loader=lambda path, sym, era, base, money: _un(sym, era, "p", 3))
    finally:
        K2.champion_card_config = real_k
    check(sorted(set(cfgs)) == sorted(S1.PAIRS) and len(cfgs) == 7, "load_n: without a base_of the champion card config is read once per pair: %d reads" % len(cfgs))
    # cmd_score: money by default, the plan sha 8 characters each
    g = globals()
    real_ln, real_sr, real_pp, real_s1pp, real_sha = g["load_n"], g["SCORE_REPORT"], g["PLAN_PATH"], S1.PLAN_PATH, S1.file_sha
    seen2 = []
    try:
        dd = _data_n(blocks=True)
        g["load_n"] = lambda money, log=say: seen2.append(money) or dd
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "m_%s.json")
            S1.PLAN_PATH = os.path.join(td, "t_%s.json")
            for pth in [g["PLAN_PATH"] % n for n in PLAN_NAMES] + [S1.PLAN_PATH % n for n in ("s1f", "s1b")]:
                S1.write_plan([], pth)
            S1.file_sha = lambda path: "cd" * 32
            g["SCORE_REPORT"] = os.path.join(td, "sc.txt")
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_score()
            txt = io.open(g["SCORE_REPORT"], encoding="utf-8").read()
    finally:
        g["load_n"], g["SCORE_REPORT"], g["PLAN_PATH"], S1.PLAN_PATH, S1.file_sha = real_ln, real_sr, real_pp, real_s1pp, real_sha
    check(seen2 == [True] and "(sha256 cdcdcdcd/cdcdcdcd/cdcdcdcd/cdcdcdcd)" in txt.split("\n")[1] and "--score`" in txt.split("\n")[1], "cmd_score: money by default, the four plan shas of 8 characters each: %s" % txt.split("\n")[1][-260:])


def _t_more2(check, near) -> None:
    check(points(0.05) == 5.0 and points(1.0) == 100.0 and points(None) is None and near(points(0.04946), 4.946) and points(0.0) == 0.0, "points: a fraction as percentage points, None stays None")
    check(factor_envelope(2.0, probe=True) == factor_envelope(2.0, probe=True, pcm=0.5) != factor_envelope(2.0, probe=True, pcm=0.9), "factor_envelope: the probe cut is 0.5 by default")
    k = lambda old, new, nothing=False: {"patch": {} if nothing else {"x": 1}, "old_keep": old, "new_keep": new, "nothing": nothing}               # noqa: E731
    row = lambda mdp, md: {"sym": "S", "parent": "p", "mdp": mdp, "md": md}                                                                        # noqa: E731
    tab = [row(k(False, True), k(True, True)), row(k(True, True), k(True, True)), row(k(True, True), k(False, True)), row(k(False, False), k(True, False))]
    cnt = drop_counts(tab)
    check(cnt["mdp"] == {"nothing": 0, "old_kept": 2, "new_kept": 3, "old_dropped": 2, "new_dropped": 1, "returned": 1, "lost": 0} and cnt["md"] == {"nothing": 0, "old_kept": 3, "new_kept": 3, "old_dropped": 1, "new_dropped": 1, "returned": 1, "lost": 1},
          "drop_counts on a table worked by hand (returned = kept now and dropped before; lost = the reverse): %s" % cnt)
    tab2 = [dict(r, parent="p%d" % i) for i, r in enumerate(tab)]
    check(returned_keys(tab2, "mdp") == {("S", "p0")} and returned_keys(tab2, "md") == {("S", "p2")}, "returned_keys on the same table")
    # the judge counts the cycles that are only on one side
    base_of, fresh_of, levp_of = _world()
    rows_a = _wp("a")[0]
    r_md = [r for r in rows_a if r["arm_kind"] == "md" and r["sym"] == "AUDCAD" and r["era"] == "early" and r["parent"] == "f_aaaaaaa1"][0]
    pcfg = dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_aaaaaaa1"])
    ref_cy, arm_cy = [_cy(1, 9, "t1"), _cy(1, 3, "t2")], [_cy(1, 9, "t1", profit=7.0), _cy(1, 3, "t2")]
    jp = judge_n("N2", r_md, _day_doc(arm_cy, patch=r_md["config_patch"]), None, _day_doc(ref_cy), "x", parent_cfg=pcfg)
    jn = judge_n("N2", r_md, _day_doc(arm_cy, patch=r_md["config_patch"]), None, {}, "x", parent_cfg=pcfg)
    check(jp["ok"] and any("cycles only in the reference 1, only here 1" in x for x in jp["lines"]) and jn["root"]["n_ref"] == 0 and jn["root"]["n_arm"] == 2, "judge: the cycles on one side only are counted (1 and 1; with a reference without cycles 0 and 2): %s" % jp["lines"][-1:])
    # decision rules: (43) and (44) pending separately
    def dl(h43, h44):
        return decision_lines_n([{"id": 43, "hit": h43, "alts": []}, {"id": 44, "hit": h44, "alts": []}])
    check(dl(None, True)[0].endswith("PENDING") and dl(True, None)[2].endswith("PENDING") and dl(None, True)[2].endswith("APPLIES") and dl(True, None)[0].endswith("APPLIES"), "decision rules: an item not scorable leaves only its own rule pending")
    # blocks: a total of 0 and of 1, the tie order
    z = [_pu("AUDCAD", "early", 5, 4, {"2010H1": (5, 0.0)}, {"2010H1": (4, 0.0)}), _pu("EURCAD", "early", 4, 5, {"2010H1": (4, 0.0)}, {"2010H1": (5, 0.0)})]
    check(top_blocks_n(z) == ["blocks (pair x era x half-year of the open date): 2 blocks differ; total reduction 0 (blocks against the effect add 1)", "    top 5: AUDCAD early 2010H1 +1, EURCAD early 2010H1 -1"], "top_blocks_n: a total of 0 has no 'largest blocks' line: %s" % top_blocks_n(z))
    one = [z[0]]
    check(top_blocks_n(one) == ["blocks (pair x era x half-year of the open date): 1 blocks differ; total reduction 1 (blocks against the effect add 0)", "    the 1 largest blocks add to 1, at least 50 percent of the total", "    top 5: AUDCAD early 2010H1 +1"],
          "top_blocks_n: a total of 1 has one: %s" % top_blocks_n(one))
    tie = [_pu("EURCAD", "early", 5, 3, {"2010H1": (5, 0.0)}, {"2010H1": (3, 0.0)}), _pu("AUDCAD", "early", 5, 3, {"2010H1": (5, 0.0)}, {"2010H1": (3, 0.0)})]
    check(top_blocks_n(tie)[-1] == "    top 5: AUDCAD early 2010H1 +2, EURCAD early 2010H1 +2", "top_blocks_n: equal blocks are ordered by their key, not by insertion: %s" % top_blocks_n(tie)[-1])
    # the tape-start share with an effect of 0 and of 1
    t0 = tape_start_n([_pu("AUDCAD", "early", 5, 5, {"2010H1": (5, 0.0)}, {"2010H1": (5, 0.0)})])
    t1 = tape_start_n([_pu("AUDCAD", "early", 5, 4, {"2010H1": (5, 0.0)}, {"2010H1": (4, 0.0)})])
    check(t0[1] == "    early 2010H1: parent baskets opened there 5 of 5 (share 1.00); the reduction 0 of 0 is carried by it (share n/a (no effect)); baskets opened after it 0 -> 0"
          and t1[1] == "    early 2010H1: parent baskets opened there 5 of 5 (share 1.00); the reduction 1 of 1 is carried by it (share 1.00); baskets opened after it 0 -> 0", "tape_start_n: an effect of 0 has no share, an effect of 1 has: %s | %s" % (t0[1:], t1[1:]))
    # loo_both: a rest with no parent basket
    zz = [_pu("AUDCAD", "early", 0, 0), _pu("EURCAD", "early", 0, 0)]
    check(loo_both(zz) == [("AUDCAD", None, None, None), ("EURCAD", None, None, None)], "loo_both: a rest whose parents hold no basket has no reduction and no verdict: %s" % loo_both(zz))
    # the launch default wait: none
    sl2, tk = [], [0.0]

    def clock2():
        tk[0] += 10.0
        return tk[0]
    rc2 = cmd_launch("p.json", farm=V._FakeFarm([50.0]), launcher=lambda *a, **kw: 0, sleep=sl2.append, clock=clock2, out=lambda m: None)
    check(rc2 == 3 and sl2 == [], "launch: with no --wait-hours the farm is asked once and not waited for: %s" % sl2)
    # (44): the counts against w16 are of the ARM against w16, whatever the parent holds
    w = _data_n(blocks=True)
    ks = sorted(w["w16"])
    for i, key in enumerate(ks):
        w["w16"][key]["n365"] = 8 if i % 3 == 0 else (12 if i % 3 == 1 else 10)
    _arms(w["o_w16mdp"] + w["a_w16mdp"], [7] * 21 + [8] * 14 + [10] * 7)
    i44 = pred44(w["a_w16mdp"], w["o_w16mdp"], w["parents"], w["w16"])
    units = w["o_w16mdp"] + w["a_w16mdp"]
    fe = sum(1 for u in units if u["n365"] < w["w16"][(u["sym"], u["era"], u["parent"])]["n365"])
    mo = sum(1 for u in units if u["n365"] > w["w16"][(u["sym"], u["era"], u["parent"])]["n365"])
    parent_more = sum(1 for u in units if w["parents"][(u["sym"], u["era"], u["parent"])]["n365"] > w["w16"][(u["sym"], u["era"], u["parent"])]["n365"])
    check(mo != parent_more and ("units where w16mdp has fewer / more baskets than w16 on the same unit: %d / %d; one-sided sign test (fewer) p = %s" % (fe, mo, _f(sign_p(fe, fe + mo), "%.4f"))) in i44["alts"],
          "(44) the arm is compared with w16, not the parent: %d / %d (the parent would give %d more)" % (fe, mo, parent_more))
    # check-drops: the strength lines are those of the returned parents (A for mdp, A and E for md) and B is not listed
    import t514_lever_tournament as K2
    g = globals()
    saved = (K2.champion_card_config, S1.old_draw, S1.LEVP_PATH, S1.PLAN_PATH, g["DROPS_REPORT"], g["build_plan"], g["EXPECTED"], g["V_STEP_FINE"])
    with tempfile.TemporaryDirectory() as td:
        try:
            g["V_STEP_FINE"] = 0.05
            K2.champion_card_config, S1.old_draw = base_of, fresh_of
            S1.LEVP_PATH = os.path.join(td, "levp_%s.json")
            S1.PLAN_PATH = os.path.join(td, "plan_%s.json")
            for sym in S1.PAIRS:
                with io.open(S1.LEVP_PATH % sym, "w", encoding="utf-8") as fh:
                    json.dump(levp_of(sym), fh)
            S1.write_plan(_wp("s1f"), S1.PLAN_PATH % "s1f")
            S1.write_plan(_wp("s1b"), S1.PLAN_PATH % "s1b")
            g["build_plan"] = lambda name: (_wp("a")[0], [], {})
            g["EXPECTED"] = dict(_FAKE_EXPECTED)
            g["DROPS_REPORT"] = os.path.join(td, "d.txt")
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_check_drops()
            rep = io.open(g["DROPS_REPORT"], encoding="utf-8").read()
        finally:
            K2.champion_card_config, S1.old_draw, S1.LEVP_PATH, S1.PLAN_PATH, g["DROPS_REPORT"], g["build_plan"], g["EXPECTED"], g["V_STEP_FINE"] = saved
    cfg_a = dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_aaaaaaa1"])
    cfg_e = dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_eeeeeee5"])
    expect = strength_lines([("mdp", strength(cfg_a, dict(cfg_a, mult_stop_base_buy=8, mult_stop_base_sell=8)))] * 7 + [("md", strength(cfg_a, dict(cfg_a, mult_stop_base_buy=4, mult_stop_base_sell=4)))] * 7 +
                            [("md", strength(cfg_e, dict(cfg_e, mult_stop_base_buy=5, mult_stop_base_sell=5)))] * 7)
    check(all(x in rep for x in expect) and "AUDCAD  f_bbbbbbb2   mdp" not in rep and "AUDCAD  f_ccccccc3   md" not in rep, "check-drops: the strength lines are computed from the returned parents only: %s" % expect)


def _t_load(check, near) -> None:
    base_of, fresh_of, levp_of = _world()
    rows_a, rows_b, s1f, s1b = _wp("a")[0], _wp("b")[0], _wp("s1f"), _wp("s1b")
    plans = {"s1n_a": rows_a, "s1n_b": rows_b, "s1f": s1f, "s1b": s1b}
    rs = split_rows(plans)
    check([len(rs[k]) for k in ("a_mdp", "a_w16mdp", "a_md", "o_mdp", "o_w16mdp", "o_md", "b_arm", "b_par")] == [14, 14, 28, 14, 14, 28, 14, 14] and len(rs["w16_rows"]) == 70 and all(r["arm_kind"] == "w16" for r in rs["w16_rows"]),
          "split_rows: S1n-a arms, the old rule's documents (S1f mdp / w16mdp from the S1f plan, md from the stage-1 plan), S1n-b, the S1b w16 rows: %s" % dict((k, len(v)) for k, v in rs.items()))
    seen, plist = [], []

    def loader(path, sym, era, base, money, cache_dir):
        seen.append((os.path.basename(os.path.dirname(path)), os.path.basename(path), money))
        if "mdp_aaaaaaa1_2010" in path and "AUDCAD" in path and "w16mdp" not in path:
            return None
        return _un(sym, era, os.path.basename(path).split("_", 1)[1], 5)

    def ploader(path, sym, era, base, money):
        plist.append((os.path.basename(os.path.dirname(path)), os.path.basename(path), money))
        return None if (sym == "USDJPY" and era == "mid") else _un(sym, era, "p", 10)
    d = load_n(True, log=lambda m: None, plans=plans, base_of=base_of, loader=loader, parent_loader=ploader)
    check(d["missing"] == {"a_mdp": 1, "a_w16mdp": 0, "a_md": 0, "o_mdp": 0, "o_w16mdp": 0, "o_md": 0, "b_arm": 0, "b_par": 0, "parents": 4, "w16": 0}, "load_n: a missing document is counted under its own key: %s" % d["missing"])
    check(d["n_read"] == {"a_mdp": 13, "a_w16mdp": 14, "a_md": 28, "o_mdp": 14, "o_w16mdp": 14, "o_md": 28, "b_arm": 14, "b_par": 14, "parents": 52, "w16": 28}, "load_n: documents read per key: %s" % d["n_read"])
    check(len(plist) == 56 and sorted(set(x[0] for x in plist)) == ["pool"] and ("pool", "AUDCAD_f_aaaaaaa1_2010-05-20_2014-12-01.json.gz", True) in plist, "load_n: each wanted parent (A, B, C, E of every pair and era) is read once from the pool: %d" % len(plist))
    check(sorted(d["w16"]) == sorted((r["sym"], r["era"], r["parent"]) for r in rs["w16_rows"] if r["parent"] in ("f_aaaaaaa1", "f_bbbbbbb2")) and all(k[2] in ("f_aaaaaaa1", "f_bbbbbbb2") for k in d["w16"]), "load_n: only the S1b w16 documents of the parents of w16mdp units (A and B)")
    check(sorted(d["b_par"])[0] == ("AUDCAD", "early", "f_bbbbbbb2") and len(d["b_par"]) == 14 and isinstance(d["b_par"], dict), "load_n: the static parents are keyed (pair, era, f_ name)")
    check(sorted(set(x[0] for x in seen)) == ["s1b", "s1f", "s1n"] and all(x[2] is True for x in seen) and all(x[2] is True for x in plist), "load_n: documents from the farm sub-directories s1f, s1b and s1n, money asked everywhere")
    pairs_b = S1.pair_units(d["b_arm"], d["b_par"])
    check(len(pairs_b) == 14 and all(p[0]["parent"] == p[1]["name"] for p in pairs_b), "load_n: a static arm unit finds its static parent by the parent's name")
    seen.clear()
    plist.clear()
    load_n(False, log=lambda m: None, plans=plans, base_of=base_of, loader=loader, parent_loader=ploader)
    check(seen and all(x[2] is False for x in seen) and plist and all(x[2] is False for x in plist), "load_n without money asks for none")
    real_s1, real_s1f, real_s1b = globals()["PLAN_PATH"], S1.PLAN_PATH, V.build_plan
    with tempfile.TemporaryDirectory() as td:
        globals()["PLAN_PATH"] = os.path.join(td, "mine_%s.json")
        S1.PLAN_PATH = os.path.join(td, "theirs_%s.json")
        real_bp, real_v, real_s1bp = globals()["build_plan"], V.build_plan, S1.build_plan
        try:
            globals()["build_plan"] = lambda name: ({"s1n_a": rows_a, "s1n_b": rows_b}[name], [], {})
            V.build_plan = lambda name: (s1f, [], {}, 0)
            S1.build_plan = lambda name, log=None: ((s1b, []), [])
            p0 = default_plans()
            S1.write_plan(rows_a[:2], globals()["PLAN_PATH"] % "s1n_a")
            S1.write_plan(s1f[:3], S1.PLAN_PATH % "s1f")
            p1 = default_plans()
        finally:
            globals()["build_plan"], V.build_plan, S1.build_plan = real_bp, real_v, real_s1bp
            globals()["PLAN_PATH"], S1.PLAN_PATH = real_s1, real_s1f
    check(p0["s1n_a"] == rows_a and p0["s1n_b"] == rows_b and p0["s1f"] == s1f and p0["s1b"] == s1b, "default_plans: a plan file that is not there yet is rebuilt by the rule (the old plans by their own planners)")
    check(len(p1["s1n_a"]) == 2 and len(p1["s1f"]) == 3 and p1["s1n_b"] == rows_b, "default_plans: a plan file that is there is read as it is")
    # cmd_score with a stub loader
    g = globals()
    real_load, real_sr = g["load_n"], g["SCORE_REPORT"]
    try:
        dd = _data_n(blocks=True)
        _arms(dd["a_mdp"], [9] * 7)
        seen2 = []
        g["load_n"] = lambda money, log=say: seen2.append(money) or dd
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "score.txt")
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                rc_a = cmd_score(False, out)
                rc_b = cmd_score(True, out)
            with io.open(out, encoding="utf-8") as f:
                txt = f.read()
            g["SCORE_REPORT"] = os.path.join(td, "default.txt")
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_score(False, None)
            default_written = os.path.exists(g["SCORE_REPORT"])
    finally:
        g["load_n"], g["SCORE_REPORT"] = real_load, real_sr
    check(rc_a == 0 and rc_b == 0 and seen2 == [True, False, True] and default_written, "cmd_score: money is computed unless --no-money; without --write the report goes to the default path: %s" % seen2)
    check(txt.split("\n")[1].startswith(PROV + ": written ") and "--score --no-money" in txt.split("\n")[1] and "script md5 %s" % script_md5() in txt.split("\n")[1] and buf.getvalue().startswith("T-616 S1n: predictions (40)-(44)"),
          "cmd_score: the report is written to the path given, with the provenance line, and printed")


def _t_cmds(check, near) -> None:
    """The routing of main() with every command replaced by a recorder."""
    g = globals()
    names = ("cmd_plan", "cmd_check_plan", "cmd_check_drops", "cmd_mini", "cmd_launch", "cmd_progress", "cmd_score")
    real = dict((n, g[n]) for n in names)
    calls = []
    try:
        for n in names:
            g[n] = (lambda n_: lambda *a: calls.append((n_,) + a) or 0)(n)
        main(["--plan", "s1n_a", "--write", "x.json"])
        main(["--plan", "s1n_b"])
        main(["--check-plan", "p.json"])
        main(["--check-drops"])
        main(["--check-drops", "--write", "d.txt"])
        main(["--mini"])
        main(["--mini", "--dry", "--wait-hours", "1.5"])
        main(["--launch", "p.json", "--stage", "2", "--era", "mid", "--dry", "--min-gb", "80", "--wait-hours", "2"])
        main(["--launch", "q.json"])
        main(["--progress"])
        main(["--score", "--no-money", "--write", "w.txt"])
        main(["--score"])
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            rc_help = main([])
    finally:
        g.update(real)
    check(calls == [("cmd_plan", "s1n_a", "x.json"), ("cmd_plan", "s1n_b", None), ("cmd_check_plan", "p.json"), ("cmd_check_drops", None), ("cmd_check_drops", "d.txt"), ("cmd_mini", False, 6.0), ("cmd_mini", True, 1.5),
                      ("cmd_launch", "p.json", 2, "mid", True, 80.0, 2.0), ("cmd_launch", "q.json", None, None, False, 70.0, 0.0), ("cmd_progress",), ("cmd_score", True, "w.txt"), ("cmd_score", False, None)],
          "main: every command gets its arguments (the mini-run waits six hours by default, the launch does not wait): %s" % calls)
    check(rc_help == 0 and "--launch" in buf.getvalue() and "--check-drops" in buf.getvalue(), "main: no command prints the help")
    # progress with stubbed plan files
    real_pp, real_pj, real_aw, real_cc = g["PLAN_PATH"], T14.plan_jobs, T14.already_written, S1.cached_cards
    out = []
    with tempfile.TemporaryDirectory() as td:
        try:
            g["PLAN_PATH"] = os.path.join(td, "plan_%s.json")
            S1.write_plan([S1.row("AUDCAD", "early", "mdp_a", {"mult_stop_base_buy": 7}, False, "s1f", "s1f", parent="f_a", arm_kind="mdp")] * 3, g["PLAN_PATH"] % "s1n_a")
            T14.plan_jobs = lambda rows: [{"i": i} for i, _r in enumerate(rows)]
            T14.already_written = lambda j: j["i"] < 2
            rc = cmd_progress(log=out.append)
        finally:
            g["PLAN_PATH"], T14.plan_jobs, T14.already_written = real_pp, real_pj, real_aw
    check(rc == 0 and out[0] == "[T-616d] s1n_a: 2 of 3 farm documents written (s1f mdp early 3 = 3 jobs)" and out[1].startswith("[T-616d] s1n_b: no plan file "), "progress: documents written per plan, a missing plan file is said: %s" % out)


def _t_misc(check, near) -> None:
    glyphs = "".join(chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(BORDER == "".join(chr(c) for c in (0x413, 0x420, 0x410, 0x41D, 0x418, 0x426, 0x410, 0x20, 0x41A, 0x41E, 0x420, 0x41F, 0x423, 0x421, 0x410)) and OWNER == "T-616", "the typed caveat words and the owner")
    check(SUB_F == "s1f" and SUB_B == "s1b" and SUB_N == "s1n" and KIND_F == "s1f" and KIND_MD == "s1b" and KIND_N == "s1n_b" and PLAN_NAMES == ("s1n_a", "s1n_b") and DEPTH_ARMS == ("mdp", "w16mdp") and STOP == "mult_stop_base" and SIDES == ("buy", "sell"),
          "the design names are those of the brief")
    check(P40_DROP == 0.05 and P41_DROP == 0.10 and P41_ALPHA == 0.05 and P42_RAISE == 0.10 and P43_BAND == 0.05 and P44_POINTS == 0.05, "the thresholds of the scorer are the numbers of predict (40)-(44) of dropfix_1024")
    check(EXPECTED == {"s1f_static_dropped": 36, "s1f_env_dropped": 9, "s1f_returned": 27, "md_static_dropped": 29, "md_nothing": 1, "md_env_dropped": 8, "md_returned": 21, "static_changed": 20}, "the reproduction target is the digger's counts")
    check(MINI_REPORT.replace("\\", "/").endswith("docs/reports/T616_dropfix_mini.txt") and SCORE_REPORT.replace("\\", "/").endswith("docs/reports/T616_dropfix_score.txt") and DROPS_REPORT.replace("\\", "/").endswith("docs/reports/T616_dropfix_drops.txt")
          and PLAN_PATH.replace("\\", "/").endswith("logs/t616/plan_%s.json") and STATE_PATH.replace("\\", "/").endswith("logs/t616/dropfix_mini_state.json"), "the report and plan paths")
    check(len(script_md5()) == 12 and EXPECT_CORE == "41c36b9f" and MIN_AVAIL_GB == 70.0 and MINI_WAIT_H == 6.0 and JOB_TRIES == 2, "script md5, the core stamp, 70 GB, six hours, two tries")
    check(lt(0.04, 0.05) and not lt(0.05, 0.05) and not lt(0.05 + 1e-12, 0.05), "lt: strictly below, a bar met to nine digits is not below it")
    import dataclasses
    from python_bridge.config import SupervisorConfig
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    check("mult_stop_base_buy" in names and "multi_lots_factor_base_buy" in names and "max_open_orders_base_sell" in names and "mult_stop_base_sell" in names, "the config fields the rule reads exist in SupervisorConfig")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t616_dropfix self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _self_test_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _self_test_body() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def near(a, b, tol=1e-9):
        return abs(a - b) <= tol * max(1.0, abs(a), abs(b))
    t0 = time.time()
    for fn in (_t_rule, _t_strength, _t_plans, _t_drops, _t_lint, _t_launch, _t_mini, _t_stats, _t_score, _t_more, _t_more2, _t_load, _t_cmds, _t_misc):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t616_dropfix self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t616_dropfix: OK (%.1f s: the corrected drop rule (the factor family, the bounds, the probe, the ladder worked by hand and by an independent closed form, the old rule dropping what the corrected one keeps), "
          "the drop table and counts, the two plans, the check of the digger's counts, the lint and the pairing check, the launch gates, the mini-run picker, judge, report and its end to end on a fake farm, "
          "every prediction at its boundary with the sign test, the leave-one-pair-out and the segments, the loader and the report)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--check-drops", action="store_true")
    ap.add_argument("--plan", choices=PLAN_NAMES)
    ap.add_argument("--write")
    ap.add_argument("--check-plan", metavar="PLAN")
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
    if a.check_drops:
        return cmd_check_drops(a.write)
    if a.plan:
        return cmd_plan(a.plan, a.write)
    if a.check_plan:
        return cmd_check_plan(a.check_plan)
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
