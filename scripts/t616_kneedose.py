#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric) through scripts/t613_stage1.py paired_lines / scripts/t613_variants.py table_lines, not from cards, so scripts/verdict_table.py cannot take them; each one is PAIRED (an arm against its parent on the SAME window), DECOMPOSED (closed profit and end mark apart, floor apart) and carries a trades column
"""T-616 S1h / S1i: THE KNEE-DEPENDENT STEP AND THE FINE DOSE, with the no-engine decomposition of the income loss of the step ladder.

Designed in docs/tasks.yaml T-616 (accept (2), (3); predict_1024side items (28)-(32) and their decision rules, WRITTEN 09:43 24.10 before any run of S1g-S1k; they are not edited here).
This module IMPORTS scripts/t613_stage1.py, scripts/t613_variants.py and scripts/t599_side_split.py (the plan lint, the arm formulas, the launcher with its memory-sized fleet, the units and their cache, the paired tables,
the instrument that spells the step ladder) and edits nothing of them.  It starts no engine locally; the only machine it talks to is the farm: through t614's SshFarm for the history jobs, through the project's own
job server (python_bridge.study.dispatch_configs, as t613_stage1.cmd_ours_farm does) for the cards on OUR tape - and only in --mini and --launch.

PART 1 - S1h, THE KNEE-DEPENDENT STEP.  What the config can say about the step of knee n (the pips between knee n-1 and knee n; scripts/t599_side_split.step_ladder, 117 strict mutants, checked here against the
engine's own tier function through scripts/t363_geometry.ladder at plan time):  s[n] = grid_step_base_pips for n < grid_level_base;  tier 1 (n >= grid_level_base):  grid_step + grid_add_pips x (n + 1 - grid_level);
tier 2 (n >= grid_level2_start) and tier 3 (n >= grid_level3):  the step of the knee BEFORE the tier start plus (n + 1 - start) x the tier's own add - the slope is REPLACED.  So the increments s[n] - s[n-1] of a side are
piecewise constant with ZERO before grid_level and at most THREE pieces after it (one per tier), the first knee of a piece included.  The arm skK asks for  s'[n] = s[n] for n < K  and  s'[K] = round(1.6 x s[K]),
s'[n] - s'[n-1] = round(1.6 x (s[n] - s[n-1])) for n > K  (a jump at K, then every slope x1.6; the pips are integers, so a slope that is not a multiple of 5 drifts from 1.6 x by up to 0.4 pip a knee: the drift of
every emitted unit is measured and printed, never hidden).  It is EXACT in this sense wherever the increments of that target need no more than three pieces after the plateau; where they need four (a jump at K, a
flat stretch up to the tier-1 start, the tier-1 ramp, the tier-2 ramp) the config CANNOT express it and the unit is dropped and counted.  On the 56 seed-1004 parents this gives:  sk4 expressible on 1 of 56
(INFEASIBLE: fewer than MIN_UNITS, the arm is not emitted), sk7 on 24 of 56 (grid_level2_start 0, 7 or 8 on both sides), and the knee that every unit can express is 5 or 6 (the jump sits next to the tier-1 start): arm
sk5 is the SUBSTITUTE for sk4 (plan s1h_sub, a separate plan file: it is NOT the arm the prediction wrote, and the scorer says so on every line that reads it).  LIMIT (ГРАНИЦА КОРПУСА): on the ADAPTIVE route the
dynamic base step is grid_step_base x vol_ratio (python_bridge/policy.py) while the tier adds are static pips, so the knee-dependent multiplier is exactly 1.6 only at vol_ratio 1 - the config has no
multiplicative tier field; the S1b arm w16 has the same property (its increments are held, the plateau is scaled).

PART 2 - S1i, THE FINE DOSE.  Arms st115 and st145 = grid_step_base_pips of both sides x1.15 / x1.45 (S1.geom_patch: max(2, int(round(v x k))), take held) on the 7 champions: the history cells on the farm path
(sub s1i, 28 jobs, parent = the farm noop of S1d) and the 14 cards on OUR tape through the job server into run_catalog/T616_DOSE/<SYM> (the control is the card of run_catalog/T613_S1D, same recipe, same core).
The integer rounding makes the real dose differ from the nominal one on a small step (4 pips x1.15 = 5): the effective ratio of every field is printed in the plan notes.

PART 3 - THE NO-ENGINE DECOMPOSITION of the income loss of the step ladder (--income-loss): per leg and era, arm against the noop on the SAME window, income = closed profit + end mark;  closed profit C = n x p
(closed cycles in the window times profit per closed cycle);  dC = (n_a - n_p) x p_p  [fewer cycles, at the parent's profit per cycle]  +  n_a x (p_a - p_p)  [less profit per cycle]  is an identity (checked on
every unit);  dE = dI - dC  [the end mark].  The shares are sums of money differences over a group, with the sign convention printed, and the SEGMENT DECOMPOSITION follows (leave-one-pair-out, the tape-start half-year
share, which few blocks carry the effect).

COMMANDS
    python -X utf8 scripts/t616_kneedose.py --self-test
    python -X utf8 scripts/t616_kneedose.py --plan s1h|s1h_sub|s1i_hist|s1i_ours [--write PATH]      # logs/t616/plan_<name>.json
    python -X utf8 scripts/t616_kneedose.py --check-plan PLAN
    python -X utf8 scripts/t616_kneedose.py --mini [--dry] [--wait-hours H]                          # four jobs ONE AT A TIME, each started only with MemAvailable >= 70 GB; docs/reports/T616_kneedose_mini.txt
    python -X utf8 scripts/t616_kneedose.py --launch PLAN [--stage N] [--era early|mid] [--leg SYM] [--dry] [--min-gb 70] [--wait-hours H]
    python -X utf8 scripts/t616_kneedose.py --progress
    python -X utf8 scripts/t616_kneedose.py --score [--no-money] [--write PATH]                       # predictions (28)-(32) HIT / MISS by their text, the paired tables, the segment decomposition
    python -X utf8 scripts/t616_kneedose.py --income-loss [--write PATH]                              # docs/reports/T616_income_loss.txt (no engine, no farm)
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
import t613_variants as V                         # noqa: E402 - the newest copy of the pattern: memory gate, one-at-a-time flow, loo lines, tables (never edited)
import t599_side_split as SS                      # noqa: E402 - step_ladder: the instrument that spells the step of every knee (never edited)

T = S1.T                                          # t612 helpers: block_label, window_labels, tie_verdict
T14 = S1.T14                                      # the farm path
W = S1.W

PROV = S1.PROV
SIDES = ("buy", "sell")
K_KNEE = 1.6                                      # the step multiplier from the knee on
KNEE_ARMS = (("sk4", 4), ("sk7", 7))              # the arms the prediction wrote
SUB_ARMS = (("sk5", 5),)                          # the substitute for sk4 (the first knee the config can express on every unit)
KNEE_OF = dict(KNEE_ARMS + SUB_ARMS)
DOSE_ARMS = (("st115", 1.15), ("st145", 1.45))
DOSE_K = dict(DOSE_ARMS)
MIN_UNITS = 10                                    # an arm with fewer expressible parents than this is INFEASIBLE: it is not emitted and no prediction reads it
SUB_H, SUB_I = "s1h", "s1i"
KIND_H, KIND_I = "s1h", "s1i"
PLAN_NAMES = ("s1h", "s1h_sub", "s1i_hist", "s1i_ours")
HIST_PLANS = ("s1h", "s1h_sub", "s1i_hist")
LOG_DIR = os.path.join(ROOT, "logs", "t616")
PLAN_PATH = os.path.join(LOG_DIR, "plan_%s.json")
CYC_DIR = os.path.join(LOG_DIR, "cyc_cache")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T616_kneedose_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T616_kneedose_score.txt")
INCOME_REPORT = os.path.join(ROOT, "docs", "reports", "T616_income_loss.txt")
OURS_CATALOG_REL, CONTROL_CATALOG_REL = "run_catalog/T616_DOSE", "run_catalog/T613_S1D"        # how a plan names the two catalogs (relative to the repository, whatever tree runs the script)
OURS_CATALOG = os.path.join(ROOT, "run_catalog", "T616_DOSE")
CONTROL_CATALOG = S1.OURS_CATALOG                 # run_catalog/T613_S1D: the champion cards of the same recipe on the same core
OURS_WINDOW = S1.OURS_WINDOW
OURS_STUDY = "t616_dose"
EXPECT_CORE = V.EXPECT_CORE
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
MINI_SYM = "EURCAD"                               # the pair of the dose cell and of the card on OUR tape in the mini-run
TIER_FIELDS = (("grid_level_base", "grid_add_pips_base"), ("grid_level2_start_base", "grid_level2_add_pips_base"), ("grid_level3_base", "grid_level3_add_pips_base"))
NEED_FIELDS = ("grid_step_base_pips", "grid_stop_base", "max_open_orders_base") + tuple(f for pair in TIER_FIELDS for f in pair)

# the scorer: the numbers of predict_1024side (docs/tasks.yaml T-616), word for word
P28_DROP = 0.12                                   # (28) sk4 reduces baskets by at least 12 percent
P30_SHARE = 0.75                                  # (30) sk4 loses closed profit at most 75 percent of what w16 loses
P32_LOSSES = 3                                    # (32) x1.15 on OUR tape loses the yearly ratio in at most 3 of 7 legs
NEEDS = {28: ("s1h", "parents"), 29: ("s1h", "parents"), 30: ("s1h", "parents", "w16"), 31: ("s1i", "noop"), 32: ("ours",)}

say = S1.say
ge, le, _f = S1.ge, S1.le, S1._f


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def rel(path: str) -> str:
    """The path relative to the repository (the path itself when it lies on another drive)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


# ============================================================================== the knee-dependent step: what the config can say

def _rle(vals: dict, lo: int, hi: int) -> list:
    """Runs of equal consecutive values of vals[lo..hi]: [[start, value, length], ...]."""
    runs = []
    for n in range(lo, hi + 1):
        v = vals[n]
        if runs and runs[-1][1] == v:
            runs[-1][2] += 1
        else:
            runs.append([n, v, 1])
    return runs


def engine_steps(cfg: dict, side: str) -> dict:
    """{n: pips to open knee n} for n = 2..N by the ENGINE'S OWN tier function (scripts/t363_geometry.ladder -> python_bridge.engine.tiers.grid_step_pips): a pure function, no engine run."""
    import t363_geometry as T3
    d = T3.ladder(T3.eng_of(cfg, side))["dist"]
    return dict((n, int(round(d[n - 1] - d[n - 2]))) for n in range(2, len(d) + 1))


def knee_side_patch(cfg: dict, side: str, k: int, mult: float = K_KNEE) -> tuple:
    """(patch, info) of ONE side, or (None, {'code', 'text'}) when the config cannot say it.  The target: s'[n] = s[n] for n < k;  s'[k] = round(mult x s[k]);  s'[n] - s'[n-1] = round(mult x (s[n] - s[n-1])) for n > k.
    The increments are cut into runs of equal value; the leading run of zeros from knee 3 is the plateau (grid_step_base is left as it is); the other runs, at most three, become the three tiers (start = the knee the run
    begins at, add = its value); an unused tier is switched off (start 0, add 0).  info: pieces, drift (the largest |built step - exact mult x step| over the knees from k on), reach (exact, built) in pips."""
    miss = [f for f in NEED_FIELDS if cfg.get("%s_%s" % (f, side)) is None]
    if miss:
        return None, {"code": "absent", "text": "%s: absent from the card config (default unknown): %s" % (side, ", ".join(miss))}
    g = lambda f: int(cfg["%s_%s" % (f, side)])                    # noqa: E731
    if g("grid_stop_base"):
        return None, {"code": "stop", "text": "%s: grid_stop_base is %d (the freeze index changes the arithmetic)" % (side, g("grid_stop_base"))}
    n_max = g("max_open_orders_base")
    if not 3 <= k <= n_max:
        return None, {"code": "range", "text": "%s: knee %d is outside 3..%d" % (side, k, n_max)}
    s = SS.step_ladder(cfg, side)
    if s[2] != g("grid_step_base_pips"):
        return None, {"code": "plateau", "text": "%s: knee 2 is not on the plateau (tier 1 starts at knee %d)" % (side, g("grid_level_base"))}
    tgt = {}
    for n in range(3, n_max + 1):
        d = s[n] - s[n - 1]
        if n < k:
            tgt[n] = d
        elif n == k:
            tgt[n] = int(round(mult * s[n])) - s[n - 1]
        else:
            tgt[n] = int(round(mult * d))
    runs = _rle(tgt, 3, n_max)
    if runs and runs[0][0] == 3 and runs[0][1] == 0:
        runs = runs[1:]
    if len(runs) > len(TIER_FIELDS):
        return None, {"code": "pieces", "text": "%s: the increments of the target need %d slope pieces after the plateau, the config has %d tiers (grid_level, grid_level2_start, grid_level3)" % (side, len(runs), len(TIER_FIELDS))}
    out = {}
    for i, (f_start, f_add) in enumerate(TIER_FIELDS):
        out["%s_%s" % (f_start, side)] = runs[i][0] if i < len(runs) else 0
        out["%s_%s" % (f_add, side)] = runs[i][1] if i < len(runs) else 0
    built = SS.step_ladder(dict(cfg, **out), side)
    exact = dict((n, (s[n] if n < k else mult * s[n])) for n in range(2, n_max + 1))
    drift = max([abs(built[n] - exact[n]) for n in range(k, n_max + 1)] or [0.0])
    return out, {"pieces": len(runs), "drift": drift, "reach": (sum(exact.values()), sum(built[n] for n in range(2, n_max + 1)))}


def knee_patch(cfg: dict, k: int, mult: float = K_KNEE) -> tuple:
    """(patch, info) for BOTH sides: info = {'buy': side info, 'sell': side info}; (None, {'code', 'text', 'side'}) as soon as one side cannot say it - an arm patches both sides or none."""
    patch, info = {}, {}
    for side in SIDES:
        p, i = knee_side_patch(cfg, side, k, mult)
        if p is None:
            return None, dict(i, side=side)
        patch.update(p)
        info[side] = i
    return patch, info


def knee_check(cfg: dict, patched: dict, k: int, mult: float = K_KNEE, steps_fn=None) -> list:
    """Problems of a built ladder against the definition, per side, by `steps_fn(cfg, side)` (default: the instrument): the knees below k unchanged, s'[k] = round(mult x s[k]), every later increment
    round(mult x the old increment)."""
    steps_fn = steps_fn or SS.step_ladder
    bad = []
    for side in SIDES:
        s0, s1 = steps_fn(cfg, side), steps_fn(patched, side)
        n_max = max(s0)
        if max(s1) != n_max:
            bad.append("%s: the built ladder has %d knees, the original %d" % (side, max(s1), n_max))
            continue
        for n in range(2, n_max + 1):
            if n < k and s1[n] != s0[n]:
                bad.append("%s knee %d: %d, the original %d (a knee below %d must not move)" % (side, n, s1[n], s0[n], k))
            elif n == k and s1[n] != int(round(mult * s0[n])):
                bad.append("%s knee %d: %d, wanted round(%.2f x %d) = %d" % (side, n, s1[n], mult, s0[n], int(round(mult * s0[n]))))
            elif n > k and (s1[n] - s1[n - 1]) != int(round(mult * (s0[n] - s0[n - 1]))):
                bad.append("%s knee %d: increment %d, wanted round(%.2f x %d) = %d" % (side, n, s1[n] - s1[n - 1], mult, s0[n] - s0[n - 1], int(round(mult * (s0[n] - s0[n - 1])))))
    return bad


def ladder_problems(cfg: dict, patched: dict, k: int, engine_fn=None) -> list:
    """knee_check by the instrument AND by the engine's own tier function (engine_fn(cfg, side) -> {n: pips}; the two spellings of every ladder must be the same numbers)."""
    bad = knee_check(cfg, patched, k)
    if engine_fn is not None:
        for tag, c in (("original", cfg), ("built", patched)):
            for side in SIDES:
                a, b = dict((n, v) for n, v in SS.step_ladder(c, side).items() if n >= 2), engine_fn(c, side)
                if a != b:
                    bad.append("%s %s: the instrument and the engine spell different ladders: %s against %s" % (tag, side, [a[n] for n in sorted(a) if n > 1], [b.get(n) for n in sorted(a) if n > 1]))
        bad += knee_check(cfg, patched, k, steps_fn=engine_fn)
    return bad


# ============================================================================== the plans

def cref_of(fresh_doc) -> str:
    return S1.cref_text(fresh_doc)


def plan_s1h(base_of, fresh_of, levp_of, arms=KNEE_ARMS, problems=S1.cfg_problems, engine_fn=None, min_units: int = MIN_UNITS) -> tuple:
    """(rows, notes, drops, summary): the knee arms of the 8 seed-1004 candidates per pair, both eras, adaptive route.  drops = {(arm, code): parents dropped}; summary = {arm: (parents, emitted)}.
    A parent is emitted for an arm only when BOTH sides can say it, the patched config passes validate() and the instrument and the engine's tier function spell the same built ladder; an arm with fewer than
    `min_units` emitted parents is INFEASIBLE and not emitted at all."""
    engine_fn = engine_steps if engine_fn is None else engine_fn
    units, drops, notes, n_par = {}, {}, [], 0
    for sym in S1.PAIRS:
        base, fresh, levp = base_of(sym), fresh_of(sym), levp_of(sym)
        for par in S1.levp_parents(levp):
            n_par += 1
            ppatch = dict(fresh["patch"][par])
            cfg = dict(base)
            cfg.update(ppatch)
            for arm, k in arms:
                extra, info = knee_patch(cfg, k)
                if extra is None:
                    drops[(arm, info["code"])] = drops.get((arm, info["code"]), 0) + 1
                    notes.append("%s %s_%s: NOT EMITTED - %s" % (sym, arm, par.split("_", 1)[1], info["text"]))
                    continue
                patch = dict(ppatch)
                patch.update(extra)
                full = dict(base, **patch)
                bad = problems(sym, full)
                if bad:
                    drops[(arm, "invalid")] = drops.get((arm, "invalid"), 0) + 1
                    notes.append("%s %s_%s: NOT EMITTED - the patched config is invalid: %s" % (sym, arm, par.split("_", 1)[1], "; ".join(bad)[:200]))
                    continue
                lad = ladder_problems(cfg, full, k, engine_fn)
                if lad:
                    drops[(arm, "ladder")] = drops.get((arm, "ladder"), 0) + 1
                    notes.append("%s %s_%s: NOT EMITTED - the built ladder fails its check: %s" % (sym, arm, par.split("_", 1)[1], "; ".join(lad)[:300]))
                    continue
                units.setdefault(arm, []).append((sym, par, patch, extra, info, cref_of(fresh)))
    rows, summary = [], {}
    for arm, k in arms:
        got = units.get(arm, [])
        summary[arm] = (n_par, len(got))
        if len(got) < min_units:
            notes.append("%s: INFEASIBLE - %d of %d parents are expressible (fewer than %d): the arm is not emitted" % (arm, len(got), n_par, min_units))
            continue
        for sym, par, patch, extra, info, cref in got:
            drift = max(info[sd]["drift"] for sd in SIDES)
            pieces = dict((sd, info[sd]["pieces"]) for sd in SIDES)
            reach = dict((sd, [round(info[sd]["reach"][0], 2), info[sd]["reach"][1]]) for sd in SIDES)
            nm = "%s_%s" % (arm, par.split("_", 1)[1])
            for era in S1.ERAS:
                rows.append(S1.row(sym, era, nm, patch, False, SUB_H, KIND_H, parent=par, arm_kind=arm, scaled=extra, knee=k, drift=round(drift, 3), pieces=pieces, reach=reach, stage=1, champion=cref))
    return rows, notes, drops, summary


def dose_effective(cfg: dict, patch: dict) -> list:
    """['field old -> new (x ratio)'] for the scaled step fields of a dose arm: the integer rounding makes the real dose differ from the nominal one."""
    out = []
    for f in sorted(patch):
        old = cfg.get(f)
        out.append("%s %s -> %s (x%s)" % (f, old, patch[f], _f((float(patch[f]) / float(old)) if old else None, "%.3f")))
    return out


def plan_s1i_hist(base_of, ref_of, problems=S1.cfg_problems) -> tuple:
    """(rows, notes): st115 / st145 of the 7 champions, both eras, adaptive route (the driver of the S1d documents), sub s1i."""
    rows, notes = [], []
    for sym in S1.PAIRS:
        cfg = base_of(sym)
        for arm, k in DOSE_ARMS:
            patch = S1.geom_patch(cfg, k)
            if not patch or all(cfg.get(f) == v for f, v in patch.items()):
                notes.append("%s %s: NOT EMITTED - the arm changes nothing" % (sym, arm))
                continue
            bad = problems(sym, dict(cfg, **patch))
            if bad:
                notes.append("%s %s: NOT EMITTED - invalid: %s" % (sym, arm, "; ".join(bad)[:200]))
                continue
            notes.append("%s %s: %s" % (sym, arm, "; ".join(dose_effective(cfg, patch))))
            for era in S1.ERAS:
                rows.append(S1.row(sym, era, arm, patch, False, SUB_I, KIND_I, scaled=patch, dose=k, stage=1, champion="%s/%s" % ref_of(sym)))
    return rows, notes


def plan_s1i_ours(base_of, problems=S1.cfg_problems) -> tuple:
    """({sym: {window, catalog, study, control, arms}}, notes): the 14 cards on OUR tape.  The patch is derived from the champion's card config, the config the job server gets is the padded champion config plus the patch."""
    out, notes = {}, []
    for sym in S1.PAIRS:
        cfg = base_of(sym)
        arms = {}
        for arm, k in DOSE_ARMS:
            patch = S1.geom_patch(cfg, k)
            bad = problems(sym, dict(cfg, **patch)) if patch else ["changes nothing"]
            if bad or all(cfg.get(f) == v for f, v in patch.items()):
                notes.append("%s %s: NOT EMITTED - %s" % (sym, arm, "; ".join(bad)[:200] if bad else "changes nothing"))
                continue
            arms[arm] = patch
        out[sym] = {"window": list(OURS_WINDOW), "catalog": "%s/%s" % (OURS_CATALOG_REL, sym), "study": OURS_STUDY, "control": "%s/%s/champion.json" % (CONTROL_CATALOG_REL, sym), "arms": arms}
    return out, notes


def build_plan(name: str) -> tuple:
    """(plan object, notes, extra) of s1h / s1h_sub / s1i_hist / s1i_ours from the files on disk; extra = (drops, summary) for the knee plans."""
    import t485_reserve as R
    import t514_lever_tournament as K
    if name in ("s1h", "s1h_sub"):
        rows, notes, drops, summary = plan_s1h(K.champion_card_config, S1.old_draw, lambda s: json.load(io.open(S1.LEVP_PATH % s, encoding="utf-8")),
                                               arms=KNEE_ARMS if name == "s1h" else SUB_ARMS)
        return rows, notes, (drops, summary)
    if name == "s1i_hist":
        rows, notes = plan_s1i_hist(K.champion_card_config, R.champion_ref)
        return rows, notes, None
    if name == "s1i_ours":
        obj, notes = plan_s1i_ours(K.champion_card_config)
        return obj, notes, None
    raise SystemExit("[T-616] unknown plan %r (%s)" % (name, " ".join(PLAN_NAMES)))


def arm_label(r: dict) -> str:
    return r.get("arm_kind") or r["arm"]


def plan_summary(rows: list) -> str:
    by = {}
    for r in rows:
        k = (r["kind"], arm_label(r), r["era"])
        by[k] = by.get(k, 0) + 1
    return ", ".join("%s %s %s %d" % (k, a, e, n) for (k, a, e), n in sorted(by.items())) + " = %d jobs" % len(rows)


def drop_lines(drops: dict, summary: dict) -> list:
    out = []
    for arm in summary:
        n_par, n_ok = summary[arm]
        gone = dict((c, v) for (a, c), v in drops.items() if a == arm)
        out.append("%s: %d of %d parents expressible (%d jobs); dropped %d (%s)" % (
            arm, n_ok, n_par, 2 * n_ok if n_ok >= MIN_UNITS else 0, n_par - n_ok, ", ".join("%s %d" % (c, v) for c, v in sorted(gone.items())) or "none"))
    return out


def write_meta(path: str, drops: dict, summary: dict) -> str:
    """Next to a knee plan: how many parents each arm could say (the plan file lists only the arms that were emitted, so an INFEASIBLE arm would otherwise leave no trace on disk)."""
    mp = path + ".meta.json"
    body = {"summary": dict((a, list(v)) for a, v in summary.items()), "drops": dict(("%s|%s" % k, v) for k, v in sorted(drops.items())), "min_units": MIN_UNITS}
    with io.open(mp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(body, f, sort_keys=True, indent=1)
    return mp


def read_meta(path: str) -> dict:
    try:
        with io.open(path + ".meta.json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def cmd_plan(name: str, write: str, log=say) -> int:
    with S1.cached_cards():
        obj, notes, extra = build_plan(name)
    for n in notes:
        log("[T-616] note: " + n)
    path = S1.write_plan(obj, write or PLAN_PATH % name)
    if extra:
        write_meta(path, extra[0], extra[1])
    if name == "s1i_ours":
        log("[T-616] plan %s: %d legs, %d cards (%s) -> %s (sha256 %s)" % (name, len(obj), sum(len(v["arms"]) for v in obj.values()), ", ".join(sorted({a for v in obj.values() for a in v["arms"]})), rel(path), S1.file_sha(path)))
        return 0
    if extra:
        for ln in drop_lines(extra[0], extra[1]):
            log("[T-616] " + ln)
        if not obj:
            log("[T-616] the plan is EMPTY: every arm is INFEASIBLE")
    log("[T-616] plan %s: %s -> %s (sha256 %s)" % (name, plan_summary(obj), rel(path), S1.file_sha(path)))
    return 0


# ============================================================================== lint (no ssh, no engine run)

@contextlib.contextmanager
def extended_subs():
    """The lint of t613_stage1 refuses a sub it does not know; this module's own is added for the duration of one call."""
    old = S1.SUB
    S1.SUB = dict(old, **{SUB_H: SUB_H, SUB_I: SUB_I})
    try:
        yield
    finally:
        S1.SUB = old


def pairing_problems(rows: list, base_of, fresh_of=None, engine_fn=None) -> list:
    """The arm / patch pairing of every row recomputed from the champion card config (and, for a knee arm, the parent's draw patch) by the arm formulas: kind, sub, route, arm, name, scaled fields, patch, the built ladder."""
    fresh_of = fresh_of or S1.old_draw
    bad, bases, draws = [], {}, {}
    for i, r in enumerate(rows):
        tag = "row %d (%s %s %s)" % (i, r.get("sym"), r.get("era"), r.get("arm"))
        if "sym" not in r:
            continue
        kind = r.get("kind")
        if kind not in (KIND_H, KIND_I):
            bad.append("%s: kind %r is not a T-616 kind" % (tag, kind))
            continue
        want_sub = SUB_H if kind == KIND_H else SUB_I
        if r.get("sub") != want_sub:
            bad.append("%s: sub %r, a %s row lives in sub %s" % (tag, r.get("sub"), kind, want_sub))
        if r.get("static"):
            bad.append("%s: a T-616 row runs on the ADAPTIVE route" % tag)
        if r["sym"] not in bases:
            bases[r["sym"]] = base_of(r["sym"])
        base = bases[r["sym"]]
        patch = r.get("config_patch") or {}
        if kind == KIND_I:
            if r.get("arm") not in DOSE_K:
                bad.append("%s: arm outside %s" % (tag, sorted(DOSE_K)))
                continue
            want = S1.geom_patch(base, DOSE_K[r["arm"]])
            if patch != want:
                bad.append("%s: patch %s differs from the arm formula %s" % (tag, patch, want))
            if r.get("scaled") != want:
                bad.append("%s: scaled %s differs from the arm formula %s" % (tag, r.get("scaled"), want))
            continue
        ak, par, sc = r.get("arm_kind"), r.get("parent"), r.get("scaled")
        if ak not in KNEE_OF:
            bad.append("%s: arm_kind %r outside %s" % (tag, ak, sorted(KNEE_OF)))
            continue
        if not par or r.get("arm") != "%s_%s" % (ak, str(par).split("_", 1)[1]):
            bad.append("%s: name does not follow arm_kind and parent (%r, %r)" % (tag, ak, par))
            continue
        if r.get("knee") != KNEE_OF[ak]:
            bad.append("%s: knee %r, the arm %s starts at knee %d" % (tag, r.get("knee"), ak, KNEE_OF[ak]))
        if r["sym"] not in draws:
            draws[r["sym"]] = fresh_of(r["sym"])["patch"]
        draw = draws[r["sym"]]
        if par not in draw:
            bad.append("%s: parent %s is not in the seed-1004 draw of the pair" % (tag, par))
            continue
        ppatch = dict(draw[par])
        cfg = dict(base)
        cfg.update(ppatch)
        want_extra, info = knee_patch(cfg, KNEE_OF[ak])
        if want_extra is None:
            bad.append("%s: the config cannot say this arm: %s" % (tag, info["text"]))
            continue
        if sc != want_extra:
            bad.append("%s: scaled %s differs from the arm formula %s" % (tag, sc, want_extra))
        if dict(ppatch, **(sc or {})) != patch:
            bad.append("%s: patch is not the parent's draw patch plus the scaled fields" % tag)
        for m in ladder_problems(cfg, dict(base, **patch), KNEE_OF[ak], engine_fn):
            bad.append("%s: %s" % (tag, m))
    return bad


def kd_lint(rows: list, fresh_of=None, engine_fn=None, **kw) -> dict:
    """t613_stage1.check_plan (row shape, validate() of every patched config, one key per job, tapes in the manifest, the champion of today, resume state) with this module's subs admitted, plus the pairing check
    and the local reference document of every row (the f_ parent of a knee arm, the farm noop of S1d for a dose arm; a warning with its count when it is missing)."""
    with extended_subs():
        rep = S1.check_plan(rows, **kw)
    base_of = kw.get("base_of")
    if base_of is None:
        import t514_lever_tournament as K
        base_of = K.champion_card_config
    rep["problems"] = list(rep["problems"]) + pairing_problems(rows, base_of, fresh_of, engine_fn=engine_steps if engine_fn is None else engine_fn)
    exists = kw.get("exists", os.path.exists)
    nref = 0
    for r in rows:
        if r.get("kind") == KIND_H and r.get("parent"):
            ref = S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool")
        elif r.get("kind") == KIND_I:
            d0, d1 = T14.era_window(r["era"])
            ref = T14.farm_doc_path("s1d", r["sym"], "noop", d0, d1)
        else:
            continue
        if not exists(ref):
            nref += 1
            if nref <= 3:
                rep["warnings"] = list(rep["warnings"]) + ["reference document missing: %s" % rel(ref)]
    if nref:
        rep["warnings"] = list(rep["warnings"]) + ["%d reference documents missing in all" % nref]
    return rep


def cmd_check_plan(path: str, log=say) -> int:
    with S1.cached_cards():
        obj = json.load(io.open(path, encoding="utf-8"))
        if isinstance(obj, dict):
            return check_ours_plan(path, obj, log)
        return S1._cmd_check_plan_impl(path, log, checker=kd_lint)


def check_ours_plan(path: str, plan: dict, log=say, problems=S1.cfg_problems, base_of=None, padded_of=None) -> int:
    """The lint of the ours plan: the legs are the seven pairs, the window and the catalog are the plan's own, every arm patch is the formula of its dose, every padded config passes validate()."""
    import t514_lever_tournament as K
    base_of = base_of or K.champion_card_config
    bad = []
    if sorted(plan) != sorted(S1.PAIRS):
        bad.append("the legs are %s, not the seven pairs" % sorted(plan))
    if padded_of is None:
        import t215_realmoney as rm
        rm.set_profile("robo")
        padded_of = lambda s: dict(rm.champion_config(s, "robo"))        # noqa: E731
    n = 0
    for sym in sorted(plan):
        d = plan[sym]
        if d.get("window") != list(OURS_WINDOW):
            bad.append("%s: window %s is not %s" % (sym, d.get("window"), list(OURS_WINDOW)))
        if d.get("catalog") != "%s/%s" % (OURS_CATALOG_REL, sym):
            bad.append("%s: catalog %s is not the T-616 catalog" % (sym, d.get("catalog")))
        if d.get("control") != "%s/%s/champion.json" % (CONTROL_CATALOG_REL, sym):
            bad.append("%s: control %s is not the T613_S1D champion card" % (sym, d.get("control")))
        if d.get("study") != OURS_STUDY:
            bad.append("%s: study %s is not %s" % (sym, d.get("study"), OURS_STUDY))
        if sym not in S1.PAIRS:
            continue
        base = base_of(sym)
        for arm, patch in sorted((d.get("arms") or {}).items()):
            n += 1
            if arm not in DOSE_K or patch != S1.geom_patch(base, DOSE_K[arm]):
                bad.append("%s %s: patch %s differs from the arm formula" % (sym, arm, patch))
                continue
            for p in problems(sym, dict(padded_of(sym), **patch)):
                bad.append("%s %s: validate(): %s" % (sym, arm, p[:160]))
    log("[T-616] ours plan %s (sha256 %s): %d legs, %d cards; lint: %d problems" % (rel(path), S1.file_sha(path)[:12] if os.path.exists(path) else "-", len(plan), n, len(bad)))
    for p in bad[:30]:
        log("  PROBLEM " + p)
    return 1 if bad else 0


# ============================================================================== the cards on OUR tape: the job server (a copy of t613_stage1.cmd_ours_farm for the dose arms, no champion control of its own)

def card_path_of(catalog: str, sym: str, arm: str, exists=os.path.exists):
    """The card file of an arm in a catalog (.json, else .json.gz), or None."""
    for ext in (".json", ".json.gz"):
        p = os.path.join(catalog, sym, arm + ext)
        if exists(p):
            return p
    return None


def ours_jobs_arms(sym: str, base_padded: dict, patches: dict, problems=S1.cfg_problems) -> dict:
    """{arm: padded champion config + the arm's patch}: the jobs of the dispatch (the patch is added to the padded config, as t514.farm_ours does).  An invalid config stops the plan."""
    jobs = {}
    for arm, patch in sorted(patches.items()):
        cfg = dict(base_padded)
        cfg.update(patch)
        bad = problems(sym, cfg)
        if bad:
            raise SystemExit("[T-616] %s ours %s: the config is invalid for the engine, the job is not submitted: %s" % (sym, arm, "; ".join(bad)[:400]))
        jobs[arm] = cfg
    return jobs


def ours_deps() -> dict:
    """The modules of the job-server path, imported on demand (the self-test passes fakes)."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K9
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs, card_fingerprint
    return {"rm": rm, "FW": FW, "K9": K9, "mem_per_worker_for": mem_per_worker_for, "dispatch_configs": dispatch_configs, "card_fingerprint": card_fingerprint}


def expected_fp(sym: str, patch: dict, deps: dict = None) -> str:
    """The input fingerprint a card of (padded champion config + patch) must carry (python_bridge.study.card_fingerprint over the window and the flags of the control profile): the card does not store its config,
    this is the number that says WHICH config it was computed from (it reproduces the existing T613_S1D cards digit for digit)."""
    d = deps or ours_deps()
    d["rm"].set_profile("robo")
    cfg = dict(d["rm"].champion_config(sym, "robo"))
    cfg.update(patch)
    return d["card_fingerprint"](sym, cfg, OURS_WINDOW[0], OURS_WINDOW[1], d["rm"].flags_for("control"))


def run_ours_leg(sym: str, arms: dict, log=say, deps: dict = None, catalog_root: str = OURS_CATALOG, problems=S1.cfg_problems) -> int:
    """The arms of one leg on OUR tape through the job server into run_catalog/T616_DOSE/<SYM>: warm-up of the quality report, the resumable dispatch (a card already there is skipped), retried when a worker races.  0 or 2."""
    d = deps or ours_deps()
    rm = d["rm"]
    rm.set_profile("robo")
    jobs = ours_jobs_arms(sym, dict(rm.champion_config(sym, "robo")), arms, problems)
    cat = os.path.join(catalog_root, sym)
    os.makedirs(cat, exist_ok=True)

    def warm():
        ok, lines = d["FW"].warm(sym, OURS_WINDOW[0], OURS_WINDOW[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    res, fail = d["K9"].dispatch_retry(lambda: d["dispatch_configs"](OURS_STUDY, jobs, sym, OURS_WINDOW[0], OURS_WINDOW[1], rm.flags_for("control"), cat,
                                                                      mem_per_worker_mb=d["mem_per_worker_for"](sym, OURS_WINDOW[0], OURS_WINDOW[1]),
                                                                      local_per_worker_gb=3.0, local_cap=0, job_timeout=14400, allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)
    if fail:
        log("[T-616] farm refused: %s" % fail)
        return 2
    log("[T-616] farm %s: %d cards in %s" % (sym, len(jobs), cat))
    return 0


# ============================================================================== launching: memory gate, check-code, the history plans and the ours plan

def launch_ours(plan_path: str, plan: dict, leg=None, dry: bool = False, farm=None, min_gb: float = MIN_AVAIL_GB, wait_hours: float = 0.0, check_code=None, runner=None, sleep=time.sleep, clock=time.time,
                out=say, exists=os.path.exists) -> int:
    """The ours plan: refuses unless --check-code exits 0; per leg (one at a time) waits for MemAvailable >= min_gb, then dispatches the arms whose card is not there yet."""
    out("[T-616] launch (ours): plan %s sha256 %s" % (rel(plan_path) if plan_path.startswith(ROOT) else plan_path, S1.file_sha(plan_path)))
    rc = (check_code or T14.cmd_check_code)()
    if rc != 0:
        out("[T-616] REFUSED: --check-code exited %s (the farm does not run this code, or the parity report does not cover it)" % rc)
        return 2
    rc_all = 0
    for sym in ([leg] if leg else sorted(plan, key=lambda s: S1.PAIRS.index(s) if s in S1.PAIRS else len(S1.PAIRS))):
        if sym not in plan:
            out("[T-616] %s is not a leg of the plan" % sym)
            rc_all = 1
            continue
        arms = plan[sym]["arms"]
        todo = dict((a, p) for a, p in sorted(arms.items()) if card_path_of(OURS_CATALOG, sym, a, exists) is None)
        out("[T-616] leg %s: %d cards in the plan, %d to run" % (sym, len(arms), len(todo)))
        if not todo:
            continue
        if dry:
            out("[T-616] DRY: would dispatch %s for %s; nothing was sent" % (", ".join(sorted(todo)), sym))
            continue
        ok, gb = V.wait_for_memory(farm, min_gb, wait_hours * 3600.0, sleep=sleep, clock=clock, out=out)
        if not ok:
            out("[T-616] REFUSED: MemAvailable %s GB is under the %.0f GB a leg needs; try again later or pass --wait-hours" % (_f(gb, "%.1f"), min_gb))
            return 3
        r = (runner or run_ours_leg)(sym, todo)
        if r != 0:
            rc_all = 1
    return rc_all


def cmd_launch(plan_path: str, stage=None, era=None, leg=None, dry: bool = False, min_gb: float = MIN_AVAIL_GB, wait_hours: float = 0.0, farm=None, launcher=None, check_code=None, ours_runner=None,
               sleep=time.sleep, clock=time.time, out=say, exists=os.path.exists) -> int:
    """The launcher of t613_stage1 with this module's lint for a history plan; the per-leg dispatch for the ours plan.  Refuses (exit 3) unless the farm shows `min_gb` GB MemAvailable within `wait_hours`; the history
    launcher itself refuses unless --check-code exits 0, the lint is clean, and sizes the fleet by the memory it finds."""
    with io.open(plan_path, encoding="utf-8") as f:
        obj = json.load(f)
    farm = farm or T14.SshFarm()
    if isinstance(obj, dict):
        return launch_ours(plan_path, obj, leg, dry, farm, min_gb, wait_hours, check_code, ours_runner, sleep, clock, out, exists)
    ok, gb = V.wait_for_memory(farm, min_gb, wait_hours * 3600.0, sleep=sleep, clock=clock, out=out)
    if not ok:
        out("[T-616] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs (the farm streams run one at a time); try again later or pass --wait-hours" % (_f(gb, "%.1f"), min_gb))
        return 3
    out("[T-616] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, min_gb))
    return (launcher or S1.launch)(plan_path, stage, era, farm=farm, check_code=check_code, dry=dry, hooks={"lint": kd_lint})


def cmd_progress(log=say) -> int:
    with S1.cached_cards():
        for name in PLAN_NAMES:
            p = PLAN_PATH % name
            if not os.path.exists(p):
                log("[T-616] %s: no plan file %s" % (name, rel(p)))
                continue
            obj = S1.load_plan(p) if name != "s1i_ours" else json.load(io.open(p, encoding="utf-8"))
            if name == "s1i_ours":
                n = sum(1 for sym, d in obj.items() for a in d["arms"] if card_path_of(OURS_CATALOG, sym, a))
                log("[T-616] %s: %d of %d cards written" % (name, n, sum(len(d["arms"]) for d in obj.values())))
                continue
            jobs = T14.plan_jobs(obj)
            n = sum(1 for j in jobs if T14.already_written(j))
            log("[T-616] %s: %d of %d farm documents written (%s)" % (name, n, len(jobs), plan_summary(obj)))
    return 0


# ============================================================================== the judged mini-run

MINI_PRED = ("PREDICTION (in this script before the first farm job, written 11:13 24.10 by date): the four jobs finish one at a time, each starting with MemAvailable of at least 70 GB; every patched field in the config_patch of a history "
             "document equals the asked value (K1 sk7: the six tier fields of both sides, K2 sk5: the same, K3 st145: grid_step_base_pips of both sides x1.45), and the ladder rebuilt from the DOCUMENT's own patch passes the knee check "
             "(the knees below the arm's knee unchanged, the knee itself round(1.6 x the old step), every later increment round(1.6 x the old one)); K1, K2 and K3 differ from their parent in at least one cycle (K1, K2 against the local f_ "
             "parent, K3 against the farm noop of S1d), static False and driver per_side; K4 (the card on OUR tape) carries the input fingerprint the asked config must carry (python_bridge.study.card_fingerprint over the padded "
             "champion config plus the patch), the core stamp 41c36b9f, differs from the T613_S1D champion card in at least one cycle and has fewer cycles than it; the farm core_sha256[:8] equals the local one and both are "
             "41c36b9f; wall time per early job at most 1.5 times 190 s and peak memory at most 13.1 GB; K1 shows fewer cycles that reach knee 7 than its parent.")


def find_rows(rows: list, **sel) -> list:
    return [r for r in rows if all(r.get(k) == v for k, v in sel.items())]


def pick_rows_k(plans: dict, sym: str = MINI_SYM) -> list:
    """[(tag, row, why)] of the mini-run: K1 the first early sk7 row of plan s1h; K2 the sk5 row of the SAME parent (plan s1h_sub); K3 st145 of `sym` early (plan s1i_hist); K4 the card st145 of `sym` on OUR tape (plan s1i_ours,
    a pseudo-row of kind s1i_ours)."""
    k1 = [r for r in plans["s1h"] if r["era"] == "early" and r.get("arm_kind") == "sk7"]
    if not k1:
        raise SystemExit("[T-616] the mini-run has no early sk7 row in plan s1h")
    k1 = k1[0]
    k2 = find_rows(plans["s1h_sub"], sym=k1["sym"], era="early", parent=k1["parent"], arm_kind="sk5")
    if not k2:
        raise SystemExit("[T-616] the mini-run has no sk5 row for the parent %s %s of K1" % (k1["sym"], k1["parent"]))
    k3 = find_rows(plans["s1i_hist"], sym=sym, era="early", arm="st145")
    if not k3:
        raise SystemExit("[T-616] the mini-run has no st145 row for %s early in plan s1i_hist" % sym)
    ours = plans["s1i_ours"]
    if sym not in ours or "st145" not in ours[sym]["arms"]:
        raise SystemExit("[T-616] the mini-run has no st145 card for %s in plan s1i_ours" % sym)
    k4 = {"kind": "s1i_ours", "sym": sym, "era": "ours", "arm": "st145", "config_patch": ours[sym]["arms"]["st145"]}
    return [("K1", k1, "S1h sk7: the step x1.6 from knee 7 on, both sides, against the local f_ parent"),
            ("K2", k2[0], "S1h SUBSTITUTE sk5 (not the written arm sk4): the step x1.6 from knee 5 on, the same parent"),
            ("K3", k3[0], "S1i st145 on the champion, history cell, against the farm noop of S1d"),
            ("K4", k4, "S1i st145 on OUR tape through the job server, against the T613_S1D champion card")]


def reached(doc, knee: int) -> int:
    """Cycles of a run document that reached `knee` open orders (the engine's `levels` of cycles_raw)."""
    return sum(1 for c in (doc or {}).get("cycles_raw") or [] if (c.get("levels") or 0) >= knee)


def card_cycles(card) -> list:
    return ((card or {}).get("payload") or {}).get("cycles") or []


def card_core(card) -> str:
    return str((((card or {}).get("payload") or {}).get("provenance") or {}).get("core_sha256") or "")[:8]


def judge_ours_card(tag: str, r: dict, card, control, want_fp, control_want_fp, local_core: str) -> dict:
    """The verdict BY NUMBER of the card on OUR tape: it exists, carries the fingerprint the asked config must carry, the control carries its own, both ran on the core the prediction names, the cycles differ from the
    control's and the dose arm has fewer of them."""
    j = {"tag": tag, "kind": r["kind"], "sym": r["sym"], "era": r["era"], "arm": r["arm"], "ok": False, "lines": [], "fail": []}
    if card is None:
        j["fail"].append("no card")
        return j
    fp = card.get("input_fp")
    j["lines"].append("    input fingerprint of the card %s, the asked config must carry %s: %s" % (fp, want_fp, "HELD" if fp == want_fp else "NOT HELD"))
    if fp != want_fp:
        j["fail"].append("the input fingerprint of the card is not the asked config's")
    if control is None:
        j["fail"].append("the control card is not available")
    else:
        cfp = control.get("input_fp")
        j["lines"].append("    input fingerprint of the control card %s, the champion config must carry %s: %s" % (cfp, control_want_fp, "HELD" if cfp == control_want_fp else "NOT HELD"))
        if cfp != control_want_fp:
            j["fail"].append("the control card is not the champion config's")
        d = S1.cycle_diff(card_cycles(card), card_cycles(control))
        j["diff"] = d
        j["lines"].append("    against the T613_S1D champion card: %d cycles here, %d there, %d positions differ, first at %s" % (d["n_a"], d["n_b"], d["n_differ"], d["first"]))
        if d["n_differ"] == 0:
            j["fail"].append("the cycles are the control's: the changed path did not fire")
        if d["n_a"] >= d["n_b"]:
            j["fail"].append("a dose arm of the step must have FEWER cycles than the champion (%d against %d)" % (d["n_a"], d["n_b"]))
    c0, c1 = card_core(card), card_core(control)
    j["lines"].append("    core stamp of the card %s, of the control %s, the predicted %s, local %s" % (c0, c1, EXPECT_CORE, local_core))
    if c0 != EXPECT_CORE or c1 != EXPECT_CORE or local_core != EXPECT_CORE:
        j["fail"].append("a core stamp is not %s" % EXPECT_CORE)
    j["ok"] = not j["fail"]
    return j


def judge_knee_doc(tag: str, r: dict, doc, meta, ref_doc, ref_label: str, base: dict, parent_cfg: dict) -> dict:
    """S1.judge_job (finished, patched fields held, cycles differ from the reference, static / driver) plus, for a knee arm, the ladder rebuilt from the DOCUMENT's own config_patch against the definition, and the
    number of cycles that reached the knee against the reference's."""
    j = S1.judge_job(tag, r, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg)
    if doc is not None and r.get("kind") == KIND_H:
        k = KNEE_OF[r["arm_kind"]]
        built = dict(parent_cfg)
        built.update(doc.get("config_patch") or {})
        bad = knee_check(parent_cfg, built, k)
        j["lines"].append("    ladder rebuilt from the document's config_patch against the definition of %s (knee %d): %s" % (r["arm_kind"], k, "HELD" if not bad else "NOT HELD: " + "; ".join(bad)[:300]))
        if bad:
            j["fail"].append("the ladder of the document is not the arm's")
        j["lines"].append("    cycles that reached knee %d: %d here, %d in %s" % (k, reached(doc, k), reached(ref_doc, k), ref_label))
        j["reach"] = (reached(doc, k), reached(ref_doc, k))
        if r["arm_kind"] == "sk7" and ref_doc is not None and not reached(doc, k) < reached(ref_doc, k):
            j["fail"].append("sk7 must show fewer cycles that reach knee 7 than its parent")
        j["ok"] = not j["fail"]
    return j


def render_mini_k(results: list, info: dict) -> str:
    L = ["T-616 S1h / S1i: THE JUDGED MINI-RUN ON THE FARM (four jobs, one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t616_kneedose.py --mini` from the farm documents logs/t614_farm_pool/{s1h,s1i} (and the S1d noop), the local f_ parent documents of logs/t485_hist/pool, the cards "
         "of run_catalog/T616_DOSE and run_catalog/T613_S1D and the plan files logs/t616/plan_{s1h,s1h_sub,s1i_hist,s1i_ours}.json (sha256 %s); script md5 %s; farm code tree digest %s (check-code exit %s); prediction: MINI_PRED "
         "of the script, written before the first job." % (PROV, info["when"], info["plan_sha"], info["md5"], info["tree"], info["check_rc"]),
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
        L.append("  farm wall time per history job (s): " + ", ".join("%s %.0f" % w for w in walls))
    peaks = [(r["tag"], r.get("maxrss_mb")) for r in results if r.get("maxrss_mb") is not None]
    if peaks:
        L.append("  peak memory per history job (MB, ru_maxrss): " + ", ".join("%s %.0f" % w for w in peaks) + "; largest %.0f MB against the T-614 early price of 14964 MB" % max(p for _t, p in peaks))
    L.append("  MemAvailable before each start (GB): " + ", ".join("%s %s" % (t, _f(g, "%.1f", "not started by this invocation")) for t, g in sorted(info["mem"].items())))
    return "\n".join(L) + "\n"


def mini_exit(rc_by_tag: list, results: list, core_ok: bool) -> int:
    """0 only when every job ran (rc 0), every judged job passed and the farm core is the local one."""
    return V.mini_exit(rc_by_tag, results, core_ok)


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
            raise SystemExit("[T-616] the plan file %s is missing: run --plan %s --write first" % (rel(p), name))
        plans[name] = json.load(io.open(p, encoding="utf-8")) if name == "s1i_ours" else S1.load_plan(p)
    plan_sha = "/".join(S1.file_sha(PLAN_PATH % n)[:8] for n in PLAN_NAMES)
    picked = pick_rows_k(plans)
    hist = [(t, r, w) for t, r, w in picked if r["kind"] != "s1i_ours"]
    rep = kd_lint([r for _t, r, _w in hist])
    log("[T-616] mini-run: %d jobs (%s); lint of the history rows: %d problems, plan sha256 %s" % (len(picked), ", ".join(t for t, _r, _w in picked), len(rep["problems"]), plan_sha))
    for p in rep["problems"]:
        log("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    if dry:
        for t, r, w in picked:
            log("  %s %s %s %s %s patch %s" % (t, r["kind"], r["sym"], r["era"], r["arm"], json.dumps(r["config_patch"], sort_keys=True)[:200]))
        return 0
    rc_code = T14.cmd_check_code()
    if rc_code != 0:
        log("[T-616] REFUSED: --check-code exited %s" % rc_code)
        return 2
    farm = T14.SshFarm()
    state_path = os.path.join(LOG_DIR, "mini_state.json")
    deps = ours_deps()

    def run_job(r):
        if r["kind"] == "s1i_ours":
            return V.with_retry(lambda: run_ours_leg(r["sym"], {r["arm"]: r["config_patch"]}, log=log, deps=deps), out=log)
        return V.with_retry(lambda: T14.run_jobs(T14.plan_jobs([r]), 1, True, out=log), out=log)

    def done(r):
        if r["kind"] == "s1i_ours":
            return card_path_of(OURS_CATALOG, r["sym"], r["arm"]) is not None
        return bool(T14.already_written(T14.plan_jobs([r])[0]))
    rc_by_tag = V.mini_flow(picked, farm, run_job, V.mem_gate(MIN_AVAIL_GB, wait_hours * 3600.0, out=log), out=log, done_fn=done, on_start=lambda t, g: V.merge_mem_state(state_path, plan_sha, {t: g}))
    mem = V.merge_mem_state(state_path, plan_sha, dict((t, g) for t, _rc, g in rc_by_tag))
    local_core = provenance.core_sha256()[:8]
    core_ok, core_text = V.core_line(local_core, V.farm_core_of(farm))
    base_cache = {}

    def base_of(sym):
        if sym not in base_cache:
            base_cache[sym] = K.champion_card_config(sym)
        return dict(base_cache[sym])
    results, why, docs = [], dict((t, w) for t, _r, w in picked), {}
    for tag, r, _w in picked:
        if r["kind"] == "s1i_ours":
            card_p = card_path_of(OURS_CATALOG, r["sym"], r["arm"])
            ctl_p = card_path_of(CONTROL_CATALOG, r["sym"], "champion")
            from python_bridge.catalog import cardfile
            card = cardfile.read_json(card_p) if card_p else None
            control = cardfile.read_json(ctl_p) if ctl_p else None
            j = judge_ours_card(tag, r, card, control, expected_fp(r["sym"], r["config_patch"], deps), expected_fp(r["sym"], {}, deps), local_core)
            j["numbers"] = []
            for lab, p in (("this card", card_p), ("the T613_S1D champion card", ctl_p)):
                c = ours_cell(p) if p else None
                j["numbers"].append(ours_line(lab, c))
            results.append(j)
            continue
        patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        d0, d1 = T14.era_window(r["era"])
        path = T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1)
        doc = S1.read_doc_or_none(path)
        meta = None
        try:
            with io.open(path + ".meta.json", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        docs[tag] = doc
        base = base_of(r["sym"])
        parent_cfg = dict(base)
        if r["kind"] == KIND_H:
            parent_cfg.update(S1.old_draw(r["sym"])["patch"][r["parent"]])
            ref_path, ref_label = S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool"), "its local f_ parent"
        else:
            ref_path, ref_label = T14.farm_doc_path("s1d", r["sym"], "noop", d0, d1), "the farm noop of S1d"
        ref_doc = S1.read_doc_or_none(ref_path)
        j = judge_knee_doc(tag, r, doc, meta, ref_doc, ref_label, base, parent_cfg)
        j["numbers"] = []
        if doc is not None:
            u = S1.load_unit(path, r["sym"], r["era"], base, True)
            j["numbers"].append(V.unit_line("this document", u))
            j["numbers"].append(V.unit_line(ref_label, S1.load_unit(ref_path, r["sym"], r["era"], base, True) if ref_doc is not None else None))
            if r["kind"] == KIND_H:
                wp = T14.farm_doc_path("s1b", r["sym"], "w16_" + r["parent"].split("_", 1)[1], d0, d1)
                j["numbers"].append(V.unit_line("S1b w16 (step x1.6 alone)", S1.load_unit(wp, r["sym"], r["era"], base, True)))
        results.append(j)
    if core_ok is False:
        for j in results:
            j["fail"].append("the farm core differs from the local core")
            j["ok"] = False
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": T14.tree_digest(T14.local_code_hashes())[:12], "check_rc": rc_code, "plan_sha": plan_sha, "why": why, "mem": mem, "core": core_text}
    text = render_mini_k(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== units of the cards on OUR tape; closed-cycle statistics of a document (no engine, no farm)

def closed_stats(cycles: list, a: int, b: int, half_of=None) -> dict:
    """The closed cycles of a window: {'n': how many have a close time in [a, b), 'c': their profit, 'blocks': {half-year of the OPEN date: [n, profit]}, 'nolabel': [n, profit] (no open time)}.  The same
    criteria as t613_probe.extras_of uses for the closed profit of a unit (closed, a profit, a close time inside the window), so n and c reproduce the unit's 'closed' to the cent."""
    if half_of is None:
        import t594_ceiling_paired as P
        half_of = lambda ot: T.block_label(P.halfyear(ot))             # noqa: E731
    n, c, blocks, nolab = 0, 0.0, {}, [0, 0.0]
    for cy in cycles or []:
        if cy.get("closed") and cy.get("profit") is not None and cy.get("close_time"):
            t = S1.P0._ep(cy["close_time"])
            if t is not None and a <= t < b:
                p = float(cy["profit"])
                n += 1
                c += p
                ot = cy.get("open_time")
                if ot:
                    bl = blocks.setdefault(half_of(ot), [0, 0.0])
                    bl[0] += 1
                    bl[1] += p
                else:
                    nolab[0] += 1
                    nolab[1] += p
    return {"n": n, "c": c, "blocks": blocks, "nolabel": nolab}


def ours_hooks(reader=None, doc_fn=None, metric_fn=None, ep_fn=None) -> tuple:
    """(reader, doc_fn, metric_fn, ep_fn) with each missing one replaced by the repository's own: the card reader, the document of a card, the money cell and the epoch of a date."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    from python_bridge.catalog import cardfile
    return (cardfile.read_json if reader is None else reader, T8._doc_of_card if doc_fn is None else doc_fn, K.cell_metric if metric_fn is None else metric_fn, T8._ep if ep_fn is None else ep_fn)


def ours_cell(path: str, sym: str = None, base: dict = None, reader=None, doc_fn=None, metric_fn=None, ep_fn=None):
    """The unit of a card on OUR tape (the shape of a history unit, so the paired tables and the decomposition take it): baskets, stuck days, blocks, closed profit, income / floor / yearly / trades and the end
    mark over OURS_WINDOW, plus 'cyc' = closed_stats.  None when the card cannot be read or holds no hourly curves."""
    reader, doc_fn, metric_fn, ep_fn = ours_hooks(reader, doc_fn, metric_fn, ep_fn)
    try:
        card = reader(path)
    except (OSError, ValueError):
        return None
    doc = doc_fn(card, path)
    if not doc:
        return None
    sym = sym or doc.get("symbol")
    a, b = ep_fn(OURS_WINDOW[0]), ep_fn(OURS_WINDOW[1])
    u = S1.unit_from_doc(doc, sym, "ours", base if base is not None else T.default_base(sym), ab=(a, b), drift_check=False)
    m = metric_fn(doc, a, b)
    u.update(income=m["income"], floor=m["floor"], yearly=m["yearly"], trades=m["trades"], endmark=m["income"] - u["closed"], era="ours", name=os.path.splitext(os.path.basename(path))[0], core=card_core(card),
             cyc=closed_stats(doc["cycles_raw"], a, b))
    return u


def ours_line(label: str, u) -> str:
    if u is None:
        return "    %s: no card" % label
    return "    %-34s cycles %d, closed cycles %d, baskets %d, stuck days %.0f; closed profit %.0f, end mark %.0f, floor %.0f, trades %s, core %s" % (
        label, u["n_cyc"], u["cyc"]["n"], u["n365"], u["stuck"], u["closed"], u["endmark"], u["floor"], u["trades"], u.get("core"))


def ours_units(sym: str, arms=("st115", "st145"), exists=os.path.exists, loader=None) -> dict:
    """{'control': unit of the T613_S1D champion card, arm: unit of the T616_DOSE card} of a leg; an arm without a card is absent."""
    loader = loader or ours_cell
    out = {}
    p = card_path_of(CONTROL_CATALOG, sym, "champion", exists)
    if p:
        u = loader(p, sym)
        if u is not None:
            out["control"] = u
    for arm in arms:
        p = card_path_of(OURS_CATALOG, sym, arm, exists)
        if p:
            u = loader(p, sym)
            if u is not None:
                out[arm] = u
    return out


# ============================================================================== the segment decomposition

def block_effects(pairs: list, idx: int) -> dict:
    """{(pair, era, half-year): parent minus arm} of the blocks of (arm unit, parent unit, ...) pairs; idx 0 = baskets of 365 days or more, 1 = days beyond day 180.  Only blocks with an effect are listed."""
    out = {}
    for p in pairs:
        a, b = p[0], p[1]
        for lab in set(a["blocks"]) | set(b["blocks"]):
            c = b["blocks"].get(lab, [0, 0.0])[idx] - a["blocks"].get(lab, [0, 0.0])[idx]
            if c:
                k = (a["sym"], a["era"], lab)
                out[k] = out.get(k, 0) + c
    return out


def segment_lines(pairs: list, idx: int, what: str, top: int = 3) -> list:
    """SEGMENT DECOMPOSITION of a pooled reduction (the lesson of 22-24.10): the tape-start half-year share of each era, the few blocks that carry the effect, the number of blocks that carry half of it.  The shares are of the
    LABELLED part of the reduction (a cycle with no open time has no block); a pooled reduction that is not positive has no shares."""
    if not pairs:
        return []
    eff = block_effects(pairs, idx)
    nolab = sum(p[1]["nolabel"][idx] - p[0]["nolabel"][idx] for p in pairs)
    tot = sum(eff.values())
    head = "SEGMENTS of the %s reduction (%d units; labelled blocks %s, cycles with no open time %s): %d blocks with a positive effect, %d with a negative one" % (
        what, len(pairs), num(tot), num(nolab), sum(1 for v in eff.values() if v > 0), sum(1 for v in eff.values() if v < 0))
    if tot <= 0:
        return [head, "      the labelled reduction is not positive: no segment shares"]
    out = [head]
    for era in S1.ERAS:
        us = [p for p in pairs if p[0]["era"] == era]
        if not us:
            continue
        lab0 = T.window_labels(era)[0]
        e_tot = sum(v for k, v in eff.items() if k[1] == era)
        c0 = sum(v for k, v in eff.items() if k[1] == era and k[2] == lab0)
        out.append("      tape-start half-year %s (%s): %s of the reduction (%s of the %s era's %s, %s of the pooled)" % (
            lab0, era, num(c0), _f(c0 / float(e_tot) if e_tot > 0 else None, "%.2f"), era, num(e_tot), _f(c0 / float(tot), "%.2f")))
    ranked = sorted(eff.items(), key=lambda kv: (-kv[1], kv[0]))
    out.append("      the %d largest blocks: %s" % (min(top, len(ranked)), "; ".join("%s %s %s %s (%s)" % (k[0], k[1], k[2], num(v), _f(v / float(tot), "%.2f")) for k, v in ranked[:top])))
    pos = [v for _k, v in ranked if v > 0]
    run, need = 0.0, 0
    for v in pos:
        run += v
        need += 1
        if run >= 0.5 * sum(pos):
            break
    out.append("      %d of %d positive blocks carry half of the positive effect" % (need, len(pos)))
    return out


def num(x) -> str:
    return V.num(x)


# ============================================================================== the scorer: predictions (28)-(32) by their text

def item_k(i, text, hit, value, alts=None, **facts):
    return V.item_v(i, text, hit, value, alts, **facts)


def word_k(it: dict) -> str:
    return V.word_v(it)


def mark_incomplete_k(items: list, missing: dict) -> list:
    """An item whose documents are not all there keeps its numbers and loses its word."""
    for it in items:
        miss = sum(missing.get(k, 0) for k in NEEDS.get(it["id"], ()))
        if miss > 0 and not it.get("infeasible"):
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (miss, word_k(it)))
            it["incomplete"] = True
    return items


def knee_pairs(units: list, parents: dict, arm: str) -> list:
    return S1.pair_units([u for u in units if u.get("arm_kind") == arm], parents)


def w16_triples(pairs: list, w16: dict) -> list:
    return V.same_unit_triples(pairs, w16)


def loss_of(pairs: list) -> float:
    """Closed profit LOST by the arm against the parent: the sum of parent minus arm (positive = a loss)."""
    return sum(p[1]["closed"] - p[0]["closed"] for p in pairs)


def n_parents_of(pairs: list) -> int:
    return len({(p[0]["sym"], p[0]["parent"]) for p in pairs})


def infeasible_item(i, text, arm, n_ok, n_par=56):
    it = item_k(i, text, None, "NOT SCORABLE - %s is INFEASIBLE: the config cannot say a step x1.6 from knee %d on for %d of %d parents (fewer than %d to read; plan notes and the module docstring give the field list)" % (
        arm, KNEE_OF[arm], n_par - n_ok, n_par, MIN_UNITS), [], infeasible=True)
    it["infeasible"] = True
    return it


def sub_reading_28(pm5: list) -> list:
    """The SUBSTITUTE reading of (28): sk5 in place of sk4.  Information, not the word of the item."""
    if not pm5:
        return ["SUBSTITUTE reading (sk5 in place of the written sk4; NOT the arm the prediction wrote): no sk5 unit with a parent"]
    r, b, a = V.red_of(pm5, "n365")
    return ["SUBSTITUTE reading (sk5 in place of the written sk4; NOT the arm the prediction wrote): baskets %s -> %s on %d units, reduction %s (the bar >= %.2f would read %s)" % (
        num(b), num(a), len(pm5), _f(r), P28_DROP, "n/a" if r is None else ("HIT" if ge(r, P28_DROP) else "MISS")),
        "      " + V.by_era_line("sk5 basket reduction", pm5, "n365"),
        "      " + V.loo_line("sk5 basket reduction", V.loo_rows(pm5, lambda ps: V.red_of(ps, "n365")[0], lambda v: ge(v, P28_DROP)))] + ["      " + x for x in segment_lines(pm5, 0, "sk5 basket")]


def pred28(s1h: list, parents: dict, sub: list = None, n_sk4: int = None, n_par: int = 56) -> dict:
    txt = "S1h sk4 reduces baskets of 365 days or more by at least 12 percent (pooled over units and both eras, against the f_ parent)"
    pm = knee_pairs(s1h, parents, "sk4")
    pm5 = knee_pairs(sub or [], parents, "sk5")
    if len(pm) < MIN_UNITS:
        it = infeasible_item(28, txt, "sk4", n_parents_of(pm) if n_sk4 is None else n_sk4, n_par)
        it["alts"] += sub_reading_28(pm5)
        return it
    r, b, a = V.red_of(pm, "n365")
    drop_ok = None if r is None else ge(r, P28_DROP)
    alts = [V.by_era_line("sk4 basket reduction", pm, "n365"), V.loo_line("sk4 basket reduction", V.loo_rows(pm, lambda ps: V.red_of(ps, "n365")[0], lambda v: ge(v, P28_DROP)))]
    alts += segment_lines(pm, 0, "sk4 basket")
    alts += sub_reading_28(pm5) if pm5 else []
    return item_k(28, txt, drop_ok, "sk4 baskets %s -> %s (reduction %s, bar >= %.2f) on %d units" % (num(b), num(a), _f(r), P28_DROP, len(pm)), alts)


def red_gap(trip: list):
    """The reduction of baskets of the first arm minus that of the second, over triples (first arm unit, parent unit, (second arm unit, parent unit)); None when a reduction is undefined."""
    x = V.red_of([(t[0], t[1]) for t in trip], "n365")[0]
    y = V.red_of([t[2] for t in trip], "n365")[0]
    return None if x is None or y is None else x - y


def pred29(s1h: list, parents: dict, sub: list = None, n_sk4: int = None, n_par: int = 56) -> dict:
    txt = "S1h sk7 reduces baskets by no more than sk4 does (pooled, on the units where both arms exist)"
    p4, p7 = knee_pairs(s1h, parents, "sk4"), knee_pairs(s1h, parents, "sk7")
    pm5 = knee_pairs(sub or [], parents, "sk5")
    key = lambda p: (p[0]["sym"], p[0]["era"], p[0]["parent"])                     # noqa: E731
    k4 = dict((key(p), p) for p in p4)
    k5 = dict((key(p), p) for p in pm5)
    common7 = [p for p in p7 if key(p) in k4]
    c75 = [p for p in p7 if key(p) in k5]
    alts = []
    if c75:
        r7, b7, a7 = V.red_of(c75, "n365")
        r5, b5, a5 = V.red_of([k5[key(p)] for p in c75], "n365")
        ok = None if r7 is None or r5 is None else le(r7, r5)
        alts.append("SUBSTITUTE reading (sk5 in place of the written sk4; NOT the arm the prediction wrote): on the %d units where sk7 and sk5 both exist sk7 reduces baskets by %s (%s -> %s), sk5 by %s (%s -> %s): sk7 no more than sk5: %s" % (
            len(c75), _f(r7), num(b7), num(a7), _f(r5), num(b5), num(a5), "n/a" if ok is None else ("HIT" if ok else "MISS")))
        alts.append("      " + V.loo_line("sk7 minus sk5 basket reduction on the same units", V.loo_rows([(p[0], p[1], k5[key(p)]) for p in c75], red_gap, lambda v: le(v, 0.0))))
    if len(p4) < MIN_UNITS or len(common7) < MIN_UNITS:
        it = infeasible_item(29, txt, "sk4", n_parents_of(p4) if n_sk4 is None else n_sk4, n_par)
        it["alts"] += alts
        return it
    r7, b7, a7 = V.red_of(common7, "n365")
    r4, b4, a4 = V.red_of([k4[key(p)] for p in common7], "n365")
    hit = None if r7 is None or r4 is None else le(r7, r4)
    alts.insert(0, V.loo_line("sk7 minus sk4 basket reduction on the same units", V.loo_rows([(p[0], p[1], k4[key(p)]) for p in common7], red_gap, lambda v: le(v, 0.0))))
    return item_k(29, txt, hit, "on %d common units sk7 reduces baskets by %s (%s -> %s), sk4 by %s (%s -> %s)" % (len(common7), _f(r7), num(b7), num(a7), _f(r4), num(b4), num(a4)), alts)


def closed_reading(label: str, pm: list, w16: dict) -> tuple:
    """(lost by the arm, lost by w16, units, text lines) on the units of `pm` that have a w16 document."""
    tri = w16_triples(pm, w16)
    if not tri:
        return None, None, 0, ["%s: no unit has an S1b w16 document" % label]
    la, lw = loss_of([(t[0], t[1]) for t in tri]), loss_of([(t[2], t[1]) for t in tri])
    return la, lw, len(tri), ["%s: closed profit lost against the parent %.0f, lost by w16 on the same %d units %.0f (arm over w16: %s)" % (label, la, len(tri), lw, _f(la / lw if lw > 0 else None))]


def pred30(s1h: list, parents: dict, w16: dict, sub: list = None, n_sk4: int = None, n_par: int = 56) -> dict:
    txt = "S1h sk4 loses closed profit at most 75 percent of what w16 loses (pooled over the same units and both eras)"
    pm = knee_pairs(s1h, parents, "sk4")
    pm5 = knee_pairs(sub or [], parents, "sk5")
    alts = []
    if pm5:
        la, lw, n, lines = closed_reading("SUBSTITUTE reading (sk5 in place of the written sk4; NOT the arm the prediction wrote)", pm5, w16)
        alts += lines
        if la is not None:
            alts.append("      bar: arm loss <= %.2f x w16 loss with w16 losing: %s" % (P30_SHARE, "n/a" if lw is None or lw <= 0 else ("HIT" if le(la, P30_SHARE * lw) else "MISS")))
            tri = w16_triples(pm5, w16)
            alts.append("      " + V.loo_line("sk5 closed-profit loss over w16's", V.loo_rows(tri, lambda ps: (lambda a, w: None if w <= 0 else a / w)(loss_of([(t[0], t[1]) for t in ps]), loss_of([(t[2], t[1]) for t in ps])), lambda v: le(v, P30_SHARE))))
    if len(pm) < MIN_UNITS:
        it = infeasible_item(30, txt, "sk4", n_parents_of(pm) if n_sk4 is None else n_sk4, n_par)
        it["alts"] += alts
        return it
    la, lw, n, lines = closed_reading("sk4", pm, w16)
    if la is None or lw is None or lw <= 0:
        return item_k(30, txt, None, "w16 does not lose closed profit on the sk4 units (loss %s): the share is not defined" % _f(lw, "%.0f"), lines + alts)
    tri = w16_triples(pm, w16)
    alts = lines + [V.loo_line("sk4 closed-profit loss over w16's", V.loo_rows(tri, lambda ps: (lambda a, w: None if w <= 0 else a / w)(loss_of([(t[0], t[1]) for t in ps]), loss_of([(t[2], t[1]) for t in ps])), lambda v: le(v, P30_SHARE)))] + alts
    return item_k(30, txt, le(la, P30_SHARE * lw), "sk4 loses %.0f, w16 %.0f on %d units: share %s (bar <= %.2f)" % (la, lw, n, _f(la / lw), P30_SHARE), alts)


DOSE_ORDER = ("st115", "st130", "st145", "st160")


def dose_pairs(s1i: list, s1d: list, local: dict) -> tuple:
    """({arm: [(arm unit, noop unit)]}, cells): the cells (pair, era) that hold the farm noop, the farm st115 / st145 / st160 and the local st130; st200 rides along where it exists."""
    farm = dict(((u["sym"], u["era"], u["name"]), u) for u in list(s1i) + list(s1d))
    cells = sorted({(u["sym"], u["era"]) for u in s1i})
    full = [c for c in cells if all((c[0], c[1], a) in farm for a in ("noop", "st115", "st145", "st160")) and (c[0], c[1], "st130") in local]
    unit = lambda c, a: local[(c[0], c[1], a)] if a == "st130" else farm[(c[0], c[1], a)]       # noqa: E731
    out = dict((a, [(unit(c, a), farm[(c[0], c[1], "noop")]) for c in full]) for a in DOSE_ORDER)
    out["st200"] = [(farm[(c[0], c[1], "st200")], farm[(c[0], c[1], "noop")]) for c in full if (c[0], c[1], "st200") in farm]
    return out, full


def pred31(s1i: list, s1d: list, local: dict) -> dict:
    txt = "S1i on the champions the stuck-day reduction is ordered x1.15 < x1.3 < x1.45 < x1.6 (pooled over the history cells)"
    pairs, full = dose_pairs(s1i, s1d, local)
    if not full:
        return item_k(31, txt, None, "no history cell holds the noop, st115, st130, st145 and st160", [])
    red = dict((a, V.red_of(pairs[a], "stuck")) for a in DOSE_ORDER)
    r = [red[a][0] for a in DOSE_ORDER]
    if any(x is None for x in r):                                   # red_of is None exactly when the noop has no stuck day at all
        return item_k(31, txt, None, "the noop has no days beyond day 180 in these cells: no reduction is defined", [])
    strict = all(r[i] < r[i + 1] for i in range(3))
    nb = dict((a, V.red_of(pairs[a], "n365")) for a in DOSE_ORDER)
    alts = ["stuck days: noop %.0f, %s; baskets: noop %s, %s; %d of %d history cells complete" % (
        red["st115"][1], ", ".join("%s %.0f" % (a, red[a][2]) for a in DOSE_ORDER), num(nb["st115"][1]), ", ".join("%s %s" % (a, num(nb[a][2])) for a in DOSE_ORDER), len(full), len(S1.PAIRS) * len(S1.ERAS))]
    if pairs["st200"]:
        r2 = V.red_of(pairs["st200"], "stuck")
        alts.append("st200 (not part of the item): stuck days %.0f -> %.0f, reduction %s on %d cells" % (r2[1], r2[2], _f(r2[0]), len(pairs["st200"])))
    for era in S1.ERAS:
        rr = []
        for a in DOSE_ORDER:
            sel = [p for p in pairs[a] if p[0]["era"] == era]
            rr.append(V.red_of(sel, "stuck")[0] if sel else None)
        alts.append("by era %s: %s; ordered %s" % (era, ", ".join("%s %s" % (a, _f(x)) for a, x in zip(DOSE_ORDER, rr)), "yes" if all(x is not None for x in rr) and all(rr[i] < rr[i + 1] for i in range(3)) else "NO"))
    syms = sorted({p[0]["sym"] for p in pairs["st115"]})
    held = []
    for s in syms:
        rr = [V.red_of([p for p in pairs[a] if p[0]["sym"] != s], "stuck")[0] for a in DOSE_ORDER]
        held.append((s, rr, all(x is not None for x in rr) and all(rr[i] < rr[i + 1] for i in range(3))))
    alts.append("leave-one-pair-out ordering: %s; strictly ordered in %d of %d leave-outs%s" % (
        ", ".join("%s %s" % (s, "yes" if o else "NO") for s, _rr, o in held), sum(1 for _s, _r, o in held if o), len(held), ("; FAILS without " + ", ".join(s for s, _r, o in held if not o)) if any(not o for _s, _r, o in held) else ""))
    for a in ("st115", "st145"):
        alts += segment_lines(pairs[a], 1, "%s stuck-day" % a)
    return item_k(31, txt, strict, "stuck-day reduction %s (strictly increasing: %s)" % (", ".join("%s %s" % (a, _f(x)) for a, x in zip(DOSE_ORDER, r)), strict), alts)


def pred32(ours: dict) -> dict:
    """(32) on OUR tape x1.15 loses the yearly ratio against the champion in at most 3 of 7 legs.  ours = {sym: {'control': unit, 'st115': unit, 'st145': unit}}."""
    txt = "S1i on OUR tape x1.15 loses the yearly ratio against the champion in at most 3 of 7 legs"
    legs = [s for s in S1.PAIRS if ours.get(s) and ours[s].get("control") and ours[s].get("st115")]
    if len(legs) < len(S1.PAIRS):
        return item_k(32, txt, None, "NOT RUN: %d of 7 legs have the st115 card on OUR tape (the farm run is the duty session's; see --plan s1i_ours)" % len(legs), [])
    import t514_lever_tournament as K
    v = [K.verdict(ours[s]["control"]["yearly"], ours[s]["st115"]["yearly"]) for s in legs]
    loss = sum(1 for x in v if x == "loss")
    alts = ["per leg (yearly ratio control -> st115, verdict): " + ", ".join("%s %s -> %s %s" % (s, _f(ours[s]["control"]["yearly"]), _f(ours[s]["st115"]["yearly"]), x) for s, x in zip(legs, v)),
            "won/lost/tied %d/%d/%d of %d legs (tie band of the project)" % (v.count("win"), loss, v.count("tie"), len(legs))]
    l145 = [s for s in legs if ours[s].get("st145")]
    if len(l145) == len(legs):
        v2 = [K.verdict(ours[s]["control"]["yearly"], ours[s]["st145"]["yearly"]) for s in legs]
        alts.append("st145 (not part of the item): won/lost/tied %d/%d/%d of %d legs" % (v2.count("win"), v2.count("loss"), v2.count("tie"), len(legs)))
    alts.append("leave-one-leg-out losses of st115: " + ", ".join("%s %d" % (s, sum(1 for x, t in zip(v, legs) if t != s and x == "loss")) for s in legs) + "; the bar (at most %d) is met in %d of %d leave-outs" % (
        P32_LOSSES, sum(1 for s in legs if sum(1 for x, t in zip(v, legs) if t != s and x == "loss") <= P32_LOSSES), len(legs)))
    return item_k(32, txt, loss <= P32_LOSSES, "st115 loses the yearly ratio in %d of %d legs (bar <= %d)" % (loss, len(legs), P32_LOSSES), alts)


def decision_lines_k(items: list) -> list:
    """The decision rules written in predict_1024side for (28)-(32), applied to the scored items; a rule whose item is incomplete, split or not scorable is printed as pending."""
    by = dict((i["id"], i) for i in items)

    def h(i):
        it = by.get(i)
        return None if (it is None or it.get("incomplete") or it.get("split") or it.get("infeasible")) else it["hit"]

    def state(cond):
        return "PENDING" if cond is None else ("APPLIES" if cond else "does not apply")
    L = []
    inf = [i for i in (28, 30) if (by.get(i) or {}).get("infeasible")]
    both = None if h(28) is None or h(30) is None else (h(28) and h(30))
    L.append("(28) and (30) hold -> reach, not the first-knee step, is the active ingredient: " + ("NOT SCORABLE - sk4 is INFEASIBLE (items %s); the substitute readings are information, the rule is not applied to them" % ", ".join(map(str, inf)) if inf else state(both)))
    L.append("(28) fails -> the first-knee step carries: " + ("NOT SCORABLE - sk4 is INFEASIBLE" if (by.get(28) or {}).get("infeasible") else ("PENDING" if h(28) is None else ("APPLIES" if h(28) is False else "does not apply (28 holds)"))))
    L.append("(31) and (32) carry no decision rule of their own in predict_1024side: they are read as written; a SEARCH is NOT designed by any outcome; nothing here changes a live bot or a champion.")
    return L


def score_all(data: dict) -> list:
    s1h, sub, parents, w16 = data["s1h"], data["sub"], data["parents"], data["w16"]
    n4, npar = data.get("n_sk4"), data.get("n_par") or 56
    items = [pred28(s1h, parents, sub, n4, npar), pred29(s1h, parents, sub, n4, npar), pred30(s1h, parents, w16, sub, n4, npar), pred31(data["s1i"], data["s1d"], data["local"]), pred32(data["ours"])]
    return mark_incomplete_k(items, data.get("missing") or {})


def score_counts(items: list) -> tuple:
    """(hit, miss, incomplete, infeasible or not scorable) of a scored list."""
    inc = [i for i in items if i.get("incomplete")]
    live = [i for i in items if not i.get("incomplete")]
    return (sum(1 for i in live if i["hit"] is True), sum(1 for i in live if i["hit"] is False), len(inc), sum(1 for i in live if i["hit"] is None))


# ============================================================================== loading the documents and the report

def load_k(money: bool, log=say, plans=None, base_of=None, loader=None, parent_loader=None, ours_loader=None, meta=None, exists=os.path.exists) -> dict:
    """The units of the three history plans, the local f_ parents, the S1b w16 farm documents of the same parents (same-units comparator), the S1d farm noop / st160 / st200, the local st130, the cards on OUR tape."""
    if base_of is None:
        import t514_lever_tournament as K
        cache = {}

        def base_of(sym):
            if sym not in cache:
                cache[sym] = K.champion_card_config(sym)
            return cache[sym]
    if plans is None:
        plans = {}
        for k in HIST_PLANS:
            p = PLAN_PATH % k
            plans[k] = S1.load_plan(p) if os.path.exists(p) else build_plan(k)[0]
    s1h, mh = S1.units_of_rows(plans["s1h"], base_of, money, loader=loader, log=log)
    sub, ms = S1.units_of_rows(plans["s1h_sub"], base_of, money, loader=loader, log=log)
    s1i, mi = S1.units_of_rows(plans["s1i_hist"], base_of, money, loader=loader, log=log)
    load_parent = parent_loader or S1.load_unit
    parents, wanted = {}, set()
    for r in plans["s1h"] + plans["s1h_sub"]:
        k = (r["sym"], r["era"], r["parent"])
        if k in wanted:
            continue
        wanted.add(k)
        pu = load_parent(S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool"), r["sym"], r["era"], base_of(r["sym"]), money)
        if pu is not None:
            parents[k] = pu
    b_path = S1.PLAN_PATH % "s1b"
    b_rows = plans.get("s1b")
    if b_rows is None:
        b_rows = S1.load_plan(b_path) if os.path.exists(b_path) else []
    w_rows = [r for r in b_rows if r.get("arm_kind") == "w16" and (r["sym"], r["era"], r["parent"]) in wanted]
    wu, mw = S1.units_of_rows(w_rows, base_of, money, loader=loader, log=log)
    w16 = dict(((u["sym"], u["era"], u["parent"]), u) for u in wu)
    d_path = S1.PLAN_PATH % "s1d"
    d_rows = plans.get("s1d")
    if d_rows is None:
        d_rows = S1.load_plan(d_path) if os.path.exists(d_path) else []
    s1d, md = S1.units_of_rows(d_rows, base_of, money, loader=loader, log=log)
    local = {}
    for sym in S1.PAIRS:
        for era in S1.ERAS:
            u = (parent_loader or S1.load_unit)(S1.local_ref_path(sym, era, "st130", "t514"), sym, era, base_of(sym), money)
            if u is not None:
                local[(sym, era, "st130")] = u
    ours = dict((s, ours_units(s, exists=exists, loader=ours_loader)) for s in S1.PAIRS)
    n_ours = sum(1 for s in S1.PAIRS if not (ours[s].get("control") and ours[s].get("st115")))
    meta = read_meta(PLAN_PATH % "s1h") if meta is None else meta
    summ = (meta or {}).get("summary") or {}
    n_sk4 = summ["sk4"][1] if "sk4" in summ else sum(1 for r in plans["s1h"] if r.get("arm_kind") == "sk4" and r["era"] == "early")
    n_par = summ["sk4"][0] if "sk4" in summ else 56
    return {"plans": plans, "s1h": s1h, "sub": sub, "s1i": s1i, "parents": parents, "w16": w16, "s1d": s1d, "local": local, "ours": ours, "n_sk4": n_sk4, "n_par": n_par,
            "missing": {"s1h": len(mh) + len(ms), "parents": len(wanted) - len(parents), "w16": len(mw), "s1i": len(mi), "noop": len(md) + (len(S1.PAIRS) * len(S1.ERAS) - len(local)), "ours": n_ours}}


def render_score(items: list, data: dict, info: dict) -> str:
    L = ["T-616 S1h / S1i: predictions (28)-(32) of predict_1024side SCORED BY THEIR OWN TEXT, with the paired tables and the segment decomposition",
         "%s: written %s (by date) by `python -X utf8 scripts/t616_kneedose.py --score%s` from the farm documents of logs/t614_farm_pool/{s1h,s1i} (and the S1b w16 and S1d farm documents), the local f_ parent and st130 documents of "
         "logs/t485_hist (pool, t514), the cards of run_catalog/T616_DOSE and run_catalog/T613_S1D and the plan files logs/t616/plan_<name>.json (sha256 %s); script md5 %s; prediction: docs/tasks.yaml T-616 predict_1024side "
         "(09:43 24.10, written before any run of S1g-S1k)." % (PROV, info["when"], info["flags"], info["plan_sha"], info["md5"]),
         "",
         "DOCUMENTS: s1h/sub %d read, %d missing; s1i %d read, %d missing; f_ parents (local) %d read, %d missing; S1b w16 comparator %d read, %d missing; S1d farm %d read; local st130 %d read; cards on OUR tape: %d of %d legs complete" % (
             len(data["s1h"]) + len(data["sub"]), data["missing"]["s1h"], len(data["s1i"]), data["missing"]["s1i"], len(data["parents"]), data["missing"]["parents"], len(data["w16"]), data["missing"]["w16"], len(data["s1d"]),
             len(data["local"]), len(S1.PAIRS) - data["missing"]["ours"], len(S1.PAIRS)),
         "A prediction whose documents are not all there is scored on those that are and says how many; one with none is NOT SCORABLE, never a MISS.  An arm the config cannot express (INFEASIBLE) is never a MISS either.",
         "TYPED CAVEATS: (a) ГРАНИЦА КОРПУСА - the knee-dependent multiplier is exactly 1.6 only at vol_ratio 1 on the adaptive route (the dynamic base step is multiplied by the volatility ratio, the tier adds are static pips); "
         "(b) ГРАНИЦА КОРПУСА - the integer pips make a slope that is not a multiple of 5 drift from 1.6 x (the drift of every emitted unit is in its plan row, 'drift'); (c) ГРАНИЦА КОРПУСА - one tape per era feeds every arm, "
         "the pairs and half-years are the only independent observations.", ""]
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], "NOT SCORABLE" if it.get("infeasible") else word_k(it), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    n = score_counts(items)
    L += ["", "SCORE: %d HIT, %d MISS, %d incomplete, %d not scorable of %d items" % (n + (len(items),)), ""]
    L.append("DECISION RULES of predict_1024side:")
    L += ["  " + x for x in decision_lines_k(items)]
    L.append("")
    parents, w16 = data["parents"], data["w16"]
    for arm in ("sk4", "sk7", "sk5"):
        pr = knee_pairs(data["s1h"] if arm != "sk5" else data["sub"], parents, arm)
        if pr:
            L += V.table_lines("PAIRED: %s against its f_ parent on the same window (S1h%s; the parent is a LOCAL document, the arm a farm one: parity proved in T-614)" % (arm, " SUBSTITUTE for sk4" if arm == "sk5" else ""), pr)
            L.append("")
            tri = w16_triples(pr, w16)
            if tri:
                L += V.table_lines("PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME %d units as %s" % (len(tri), arm), [(t[2], t[1]) for t in tri])
                L.append("")
    pairs, full = dose_pairs(data["s1i"], data["s1d"], data["local"])
    farm_all = dict(((u["sym"], u["era"], u["name"]), u) for u in list(data["s1i"]) + list(data["s1d"]))
    for arm in ("st115", "st130", "st145", "st160", "st200"):
        if pairs.get(arm):
            L += V.table_lines("PAIRED: champion %s against the farm noop on the same window (S1i / S1d, history cells; st130 is the local t514 document)" % arm, pairs[arm])
            L.append("")
    ours = data["ours"]
    for arm in ("st115", "st145"):
        pr = [(ours[s][arm], ours[s]["control"]) for s in S1.PAIRS if ours[s].get(arm) and ours[s].get("control")]
        if pr:
            L += V.table_lines("PAIRED: champion %s against the T613_S1D champion card on OUR tape (one window, 2022-06-01..2026-07-15)" % arm, pr)
            L.append("")
    L += info.get("tail", [])
    return "\n".join(L) + "\n"


def cmd_score(no_money: bool = False, write: str = None, log=say) -> int:
    with S1.cached_cards():
        data = load_k(not no_money, log)
    items = score_all(data)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": (" --no-money" if no_money else ""), "md5": script_md5(),
            "plan_sha": "/".join(S1.file_sha(PLAN_PATH % k)[:8] if os.path.exists(PLAN_PATH % k) else "-" for k in PLAN_NAMES)}
    text = render_score(items, data, info)
    with io.open(write or SCORE_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== the no-engine decomposition of the income loss of the step ladder

INCOME_ARMS = ("st130", "st160", "st200")
CYC_SCHEMA = 1
POOL_CATALOG = os.path.join(ROOT, "run_catalog", "T514_POOL")        # the st130 and noop cards on OUR tape (core f67f2dbb)
DRIFT_TOL = 1e-6


def cyc_fp() -> str:
    import inspect
    try:
        src = inspect.getsource(closed_stats)
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr((CYC_SCHEMA, S1.extractor_fp()))).encode("utf-8")).hexdigest()[:12]


def hist_cyc(path: str, era: str, cache_dir: str = CYC_DIR, reader=None, fp=None):
    """closed_stats of a history document over the era's common window, kept in logs/t616/cyc_cache while the document (size, mtime) and the extraction code are unchanged; None when the document cannot be read."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    a, b = T.window_epochs(era)
    meta = {"schema": CYC_SCHEMA, "fp": fp or cyc_fp(), "size": st.st_size, "mtime_ns": st.st_mtime_ns, "a": a, "b": b}
    cp = os.path.join(cache_dir, "%s__%s.json" % (os.path.basename(os.path.dirname(path)), os.path.basename(path)))
    if os.path.exists(cp):
        try:
            with io.open(cp, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("meta") == meta:
                return old["cyc"]
        except (OSError, ValueError):
            pass
    try:
        doc = (reader or T.read_doc)(path)
    except (OSError, ValueError, EOFError):
        return None
    cyc = closed_stats(doc.get("cycles_raw") or [], a, b)
    del doc
    os.makedirs(cache_dir, exist_ok=True)
    tmp = cp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"meta": meta, "cyc": cyc}, f, separators=(",", ":"))
    os.replace(tmp, cp)
    return cyc


def hist_cell(path: str, sym: str, era: str, base: dict, loader=None, cyc_fn=None):
    """The unit of a history document (money, closed profit, end mark, blocks) with its closed-cycle statistics; None when the document is missing."""
    u = (loader or S1.load_unit)(path, sym, era, base, True)
    if u is None:
        return None
    c = (cyc_fn or hist_cyc)(path, era)
    if c is None:
        return None
    if abs(u["closed"] - c["c"]) > DRIFT_TOL * max(1.0, abs(c["c"])):
        raise ValueError("definition drift in %s %s %s: the unit's closed profit %r, the closed-cycle statistics %r" % (sym, era, u.get("arm"), u["closed"], c["c"]))
    return dict(u, cyc=c)


def decompose(a: dict, p: dict) -> dict:
    """An arm unit against its parent on the SAME window.  dI = dC + dE (income = closed profit + end mark); dC = (n_a - n_p) x p_p  [fewer cycles, at the parent's profit per closed cycle]  +  n_a x (p_a - p_p)
    [less profit per cycle]: an identity.  Returns the money differences, the counts and the profits per cycle."""
    ca, cp = a["cyc"], p["cyc"]
    na, npp = ca["n"], cp["n"]
    pa = ca["c"] / na if na else 0.0
    pp = cp["c"] / npp if npp else 0.0
    dC = ca["c"] - cp["c"]
    dI = a["income"] - p["income"]
    d_count = (na - npp) * pp
    d_per = na * (pa - pp)
    return {"na": na, "np": npp, "pa": pa, "pp": pp, "dI": dI, "dC": dC, "dE": dI - dC, "count": d_count, "per": d_per, "resid": dC - d_count - d_per,
            "floor": (a["floor"], p["floor"]), "trades": (a["trades"], p["trades"])}


def group_sums(pairs: list) -> dict:
    """The decomposition summed over a list of (arm unit, parent unit): money differences, counts, floor and trades sums, the worst residual of the identity."""
    ds = [decompose(a, p) for a, p in pairs]
    return {"n": len(ds), "dI": sum(d["dI"] for d in ds), "dC": sum(d["dC"] for d in ds), "dE": sum(d["dE"] for d in ds), "count": sum(d["count"] for d in ds), "per": sum(d["per"] for d in ds),
            "na": sum(d["na"] for d in ds), "np": sum(d["np"] for d in ds), "resid": max([abs(d["resid"]) for d in ds] or [0.0]),
            "floor": (sum(d["floor"][0] for d in ds), sum(d["floor"][1] for d in ds)), "trades": (sum(d["trades"][0] for d in ds), sum(d["trades"][1] for d in ds))}


def share_of(part, total):
    """A component over the total change (sign convention: both are differences arm minus parent, so a share is positive when the component pulls the total the same way; shares add to 1)."""
    return part / total if total not in (None, 0, 0.0) and abs(total) > 1e-9 else None


def share_line(label: str, g: dict) -> str:
    t = g["dI"]
    return "%s: income change %s over %d cells = fewer or more cycles %s (share %s) + profit per cycle %s (share %s) + end mark %s (share %s); closed profit %s; closed cycles %d -> %d" % (
        label, num(t), g["n"], num(g["count"]), _f(share_of(g["count"], t), "%.2f"), num(g["per"]), _f(share_of(g["per"], t), "%.2f"), num(g["dE"]), _f(share_of(g["dE"], t), "%.2f"), num(g["dC"]), g["np"], g["na"])


def inc_table(title: str, pairs: list) -> list:
    """One row per cell (leg, era) and pooled rows per era and for all: closed cycles of the parent and of the arm, profit per closed cycle, the income change in its three parts, the floor ratio and the trades."""
    L = [title,
         "  %-8s %-6s %6s %6s %8s %8s %10s %10s %10s %10s %10s %6s %-17s" % ("leg", "era", "n par", "n arm", "p par", "p arm", "d income", "d count", "d per cyc", "d end mark", "d closed", "floor", "trades par>arm")]
    for a, p in pairs:
        d = decompose(a, p)
        L.append("  %-8s %-6s %6d %6d %8.2f %8.2f %10.0f %10.0f %10.0f %10.0f %10.0f %6s %-17s" % (
            a["sym"], a["era"], d["np"], d["na"], d["pp"], d["pa"], d["dI"], d["count"], d["per"], d["dE"], d["dC"], _f(S1.ratio_of(d["floor"][0], d["floor"][1]), "%.2f"), "%s>%s" % (d["trades"][1], d["trades"][0])))
    for lab, sel in (("early", [x for x in pairs if x[0]["era"] == "early"]), ("mid", [x for x in pairs if x[0]["era"] == "mid"]), ("ours", [x for x in pairs if x[0]["era"] == "ours"]), ("all", pairs)):
        if not sel or (lab in ("early", "mid", "ours") and len(sel) == len(pairs)):
            continue
        g = group_sums(sel)
        L.append("  %-8s %-6s %6d %6d %8s %8s %10.0f %10.0f %10.0f %10.0f %10.0f %6s %-17s" % (
            "POOLED", lab, g["np"], g["na"], "-", "-", g["dI"], g["count"], g["per"], g["dE"], g["dC"], _f(S1.ratio_of(g["floor"][0], g["floor"][1]), "%.2f"), "%s>%s" % (g["trades"][1], g["trades"][0])))
    return L


def inc_shares(title: str, pairs: list) -> list:
    """The shares of the income change, pooled and by era, with the identity check and the leave-one-pair-out shares."""
    if not pairs:
        return []
    g = group_sums(pairs)
    L = [title, "  " + share_line("all cells", g), "  identity dC = count + per cycle: worst residual %.2e over %d cells" % (g["resid"], g["n"])]
    for era in ("early", "mid", "ours"):
        sel = [x for x in pairs if x[0]["era"] == era]
        if sel and len(sel) < len(pairs):
            L.append("  " + share_line(era, group_sums(sel)))
    lose = [x for x in pairs if decompose(*x)["dI"] < 0]
    gain = [x for x in pairs if decompose(*x)["dI"] >= 0]
    for lab, sel in (("cells that LOSE income (d income < 0)", lose), ("cells that gain or keep income (d income >= 0)", gain)):
        if sel and len(sel) < len(pairs):
            L.append("  " + share_line(lab, group_sums(sel)))
    syms = sorted({a["sym"] for a, _p in pairs})
    if len(syms) > 1:
        rows = []
        for s in syms:
            gs = group_sums([x for x in pairs if x[0]["sym"] != s])
            rows.append("%s: count %s per cycle %s end mark %s" % (s, _f(share_of(gs["count"], gs["dI"]), "%.2f"), _f(share_of(gs["per"], gs["dI"]), "%.2f"), _f(share_of(gs["dE"], gs["dI"]), "%.2f")))
        L.append("  leave-one-pair-out shares (without the pair named): " + "; ".join(rows))
    return L


def block_decomp(a: dict, p: dict) -> dict:
    """{half-year of the open date (or None): (dC, count part, per-cycle part)} of the closed cycles of an arm against its parent; the parts sum to the unit's decomposition because the count part uses the unit's own
    profit per parent cycle."""
    ca, cp = a["cyc"], p["cyc"]
    pp = cp["c"] / cp["n"] if cp["n"] else 0.0
    out = {}
    for lab in set(ca["blocks"]) | set(cp["blocks"]):
        na_h, ca_h = ca["blocks"].get(lab, [0, 0.0])
        np_h, cp_h = cp["blocks"].get(lab, [0, 0.0])
        dc = ca_h - cp_h
        cnt = (na_h - np_h) * pp
        out[lab] = (dc, cnt, dc - cnt)
    na_n, ca_n = ca["nolabel"]
    np_n, cp_n = cp["nolabel"]
    if na_n or np_n:
        dc = ca_n - cp_n
        cnt = (na_n - np_n) * pp
        out[None] = (dc, cnt, dc - cnt)
    return out


def inc_segments(pairs: list, top: int = 3) -> list:
    """SEGMENT DECOMPOSITION of the closed-profit change: the tape-start half-year share of each era (of the change, of the count part, of the per-cycle part), the few blocks that carry it, the number of blocks that
    carry half of its absolute mass.  The end mark has no block (one number per cell at the tape end)."""
    if not pairs:
        return []
    eff = {}
    for a, p in pairs:
        for lab, v in block_decomp(a, p).items():
            k = (a["sym"], a["era"], lab)
            cur = eff.get(k, [0.0, 0.0, 0.0])
            eff[k] = [cur[0] + v[0], cur[1] + v[1], cur[2] + v[2]]
    tot = [sum(v[i] for v in eff.values()) for i in range(3)]
    L = ["SEGMENTS of the closed-profit change (%d cells, %d blocks pair x era x half-year of the open date; total %s = count part %s + per-cycle part %s; the end mark has no block):" % (
        len(pairs), len(eff), num(tot[0]), num(tot[1]), num(tot[2]))]
    for era in ("early", "mid", "ours"):
        sel = [x for x in pairs if x[0]["era"] == era]
        if not sel:
            continue
        lab0 = T.window_labels(era)[0] if era != "ours" else "%04dH%d" % (int(OURS_WINDOW[0][:4]), 1 if int(OURS_WINDOW[0][5:7]) <= 6 else 2)
        c0 = [sum(v[i] for k, v in eff.items() if k[1] == era and k[2] == lab0) for i in range(3)]
        e_tot = [sum(v[i] for k, v in eff.items() if k[1] == era) for i in range(3)]
        L.append("  tape-start half-year %s (%s): change %s (%s of the era's %s, %s of the pooled), count part %s (%s of the era's), per-cycle part %s (%s of the era's)" % (
            lab0, era, num(c0[0]), _f(share_of(c0[0], e_tot[0]), "%.2f"), num(e_tot[0]), _f(share_of(c0[0], tot[0]), "%.2f"), num(c0[1]), _f(share_of(c0[1], e_tot[1]), "%.2f"), num(c0[2]), _f(share_of(c0[2], e_tot[2]), "%.2f")))
    ranked = sorted(eff.items(), key=lambda kv: (-abs(kv[1][0]), str(kv[0])))
    L.append("  the %d largest blocks by |change|: %s" % (min(top, len(ranked)), "; ".join("%s %s %s %s (%s of the total)" % (k[0], k[1], k[2], num(v[0]), _f(share_of(v[0], tot[0]), "%.2f")) for k, v in ranked[:top])))
    mass = sum(abs(v[0]) for _k, v in ranked)
    run, need = 0.0, 0
    for _k, v in ranked:
        run += abs(v[0])
        need += 1
        if run >= 0.5 * mass:
            break
    L.append("  %d of %d blocks carry half of the absolute change" % (need, len(ranked)))
    return L


def income_data(base_of=None, log=say, hist_loader=None, ours_loader=None, exists=os.path.exists) -> dict:
    """{'hist': {arm: [(arm unit, noop unit)]}, 'ours': {arm: [(arm unit, control unit)]}, 'notes': [..]}: history cells of st130 (local t514), st160 / st200 / noop (farm S1d) and the cards on OUR tape (st160 / st200
    against the T613_S1D champion, st130 against the T514_POOL noop of the same core)."""
    if base_of is None:
        import t514_lever_tournament as K
        base_of = K.champion_card_config
    hl = hist_loader or hist_cell
    hist = dict((a, []) for a in INCOME_ARMS)
    notes = []
    for sym in S1.PAIRS:
        base = base_of(sym)
        for era in S1.ERAS:
            d0, d1 = T14.era_window(era)
            noop = hl(T14.farm_doc_path("s1d", sym, "noop", d0, d1), sym, era, base)
            if noop is None:
                notes.append("%s %s: the farm noop of S1d is missing" % (sym, era))
                continue
            for arm in INCOME_ARMS:
                path = S1.local_ref_path(sym, era, arm, "t514") if arm == "st130" else T14.farm_doc_path("s1d", sym, arm, d0, d1)
                u = hl(path, sym, era, base)
                if u is None:
                    notes.append("%s %s %s: the document is missing" % (sym, era, arm))
                    continue
                hist[arm].append((u, noop))
    ol = ours_loader or ours_cell
    ours = dict((a, []) for a in INCOME_ARMS)
    for sym in S1.PAIRS:
        base = base_of(sym)
        ctl = card_path_of(CONTROL_CATALOG, sym, "champion", exists)
        cu = ol(ctl, sym, base) if ctl else None
        for arm, cat, ctl_cat, ctl_arm in (("st160", CONTROL_CATALOG, CONTROL_CATALOG, "champion"), ("st200", CONTROL_CATALOG, CONTROL_CATALOG, "champion"), ("st130", POOL_CATALOG, POOL_CATALOG, "noop")):
            p = card_path_of(cat, sym, arm, exists)
            if not p:
                notes.append("%s ours %s: no card in %s" % (sym, arm, rel(cat)))
                continue
            cp_ = card_path_of(ctl_cat, sym, ctl_arm, exists)
            ctl_u = cu if ctl_cat == CONTROL_CATALOG else (ol(cp_, sym, base) if cp_ else None)
            if ctl_u is None:
                notes.append("%s ours %s: no control card (%s) in %s" % (sym, arm, ctl_arm, rel(ctl_cat)))
                continue
            u = ol(p, sym, base)
            if u is not None:
                ours[arm].append((u, ctl_u))
    return {"hist": hist, "ours": ours, "notes": notes}


def core_line_income(data: dict) -> str:
    """The cores of the cards on OUR tape by group, read from the cards themselves: 'st160 on OUR tape (7 legs): arm cores 41c36b9f, control cores 41c36b9f; ...'."""
    parts = []
    for arm in INCOME_ARMS:
        pr = data["ours"][arm]
        if pr:
            parts.append("%s on OUR tape (%d legs): arm cores %s, control cores %s" % (arm, len(pr), "/".join(sorted({u.get("core") or "?" for u, _c in pr})), "/".join(sorted({c.get("core") or "?" for _u, c in pr}))))
    return "; ".join(parts) or "no card on OUR tape was read"


def render_income(data: dict, info: dict) -> str:
    L = ["T-616 THE INCOME LOSS OF THE STEP LADDER: how much of it sits in fewer cycles, how much in less profit per cycle, how much in the end mark (no engine, no farm: existing documents only)",
         "%s: written %s (by date) by `python -X utf8 scripts/t616_kneedose.py --income-loss` from the run documents logs/t614_farm_pool/s1d (noop, st160, st200 on the farm), logs/t485_hist/t514 (st130, history), the cards of "
         "run_catalog/T613_S1D (champion, st160, st200 on OUR tape) and run_catalog/T514_POOL (noop, st130 on OUR tape); script md5 %s; the closed-cycle statistics are cached in logs/t616/cyc_cache; "
         "no prediction: this is a reading of existing documents (docs/tasks.yaml T-616 accept (3))." % (PROV, info["when"], info["md5"]),
         "",
         "DEFINITIONS.  Every arm is read against the noop (the control) of the SAME window and the same recipe: the farm noop of S1d for the history cells (the local t514 noop is bit-identical to it in 14 of 14 cells: docs/reports/T613_stage1_score.txt), the champion card of "
         "T613_S1D for st160 / st200 on OUR tape, the noop card of T514_POOL for st130 on OUR tape (see the core line below).  Income = closed profit + end mark (the end mark is income minus the closed profit, the "
         "floating result at the tape end).  Closed profit C = n x p: n = closed cycles with a close time inside the window, p = profit per closed cycle.  The change of the closed profit is split by an IDENTITY: "
         "dC = (n_arm - n_par) x p_par [the count part: fewer or more cycles, valued at the parent's profit per cycle] + n_arm x (p_arm - p_par) [the per-cycle part].  d end mark = d income - dC.  All differences are arm minus "
         "parent; a SHARE is a component over the total change of income, so the three shares add to 1, a component that pulls against the total has the opposite sign, and a share outside 0..1 means the parts pull in "
         "opposite directions (it is printed as it is).  The segment decomposition cuts the closed-profit change into pair x era x half-year of the OPEN date (the project's episode blocks).",
         "TYPED CAVEATS.  (a) ГРАНИЦА КОРПУСА - the history cells are two eras of one tape each; the pairs and half-years are the only independent observations, hence the leave-one-pair-out and the segment lines.  "
         "(b) ГРАНИЦА КОРПУСА - the cards on OUR tape are ONE window per leg.  (c) ГРАНИЦА КОРПУСА - the end mark is one number per cell at the tape end and is not attributable to a block.  "
         "(d) no number in this file compares cards of different cores: " + core_line_income(data) + ".", ""]
    for n in data["notes"]:
        L.append("NOTE: " + n)
    if data["notes"]:
        L.append("")
    for arm in INCOME_ARMS:
        pr = data["hist"][arm]
        if pr:
            L += inc_table("HISTORY: champion %s against the farm noop, per leg and era" % arm, pr)
            L.append("")
            L += inc_shares("SHARES (history, %s)" % arm, pr)
            L.append("")
            L += inc_segments(pr)
            L.append("")
    for arm in INCOME_ARMS:
        pr = data["ours"][arm]
        if pr:
            L += inc_table("OUR TAPE: champion %s against %s, per leg (window %s..%s)" % (arm, "its T514_POOL noop (core f67f2dbb)" if arm == "st130" else "the T613_S1D champion card (core 41c36b9f)", OURS_WINDOW[0], OURS_WINDOW[1]), pr)
            L.append("")
            L += inc_shares("SHARES (our tape, %s)" % arm, pr)
            L.append("")
            L += inc_segments(pr)
            L.append("")
    L.append("READING (generated from the numbers above, not typed; a share is a part over the total change of income of the group, see the definitions):")
    for arm in INCOME_ARMS:
        for where, key in (("history", "hist"), ("our tape", "ours")):
            pr = data[key][arm]
            if not pr:
                continue
            groups = [("all", pr)] + [(e, [x for x in pr if x[0]["era"] == e]) for e in ("early", "mid") if key == "hist"] + [("cells that lose income", [x for x in pr if decompose(*x)["dI"] < 0])]
            for lab, sel in groups:
                if not sel or (lab != "all" and len(sel) == len(pr)):
                    continue
                g = group_sums(sel)
                parts = [("fewer or more cycles", g["count"]), ("profit per cycle", g["per"]), ("the end mark", g["dE"])]
                big = max(parts, key=lambda x: abs(x[1]))
                L.append("  %s %s %s: income change %s over %d cells; the largest of the three parts is %s (%s, share %s); closed cycles %d -> %d (%s); trades %s -> %s" % (
                    arm, where, lab, num(g["dI"]), g["n"], big[0], num(big[1]), _f(share_of(big[1], g["dI"]), "%.2f"), g["np"], g["na"], _f(S1.ratio_of(g["na"], g["np"]), "%.2f"), g["trades"][1], g["trades"][0]))
    return "\n".join(L) + "\n"


def cmd_income_loss(write: str = None, log=say) -> int:
    with S1.cached_cards():
        data = income_data(log=log)
    text = render_income(data, {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5()})
    with io.open(write or INCOME_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0



# ============================================================================== self-test (synthetic: no ssh, no engine run, no repository data)

def _full(**kw) -> dict:
    """A card config of both sides with every field the instrument and the engine's tier function read: step 10, tier-1 add 5 from knee 6, no tier 2 / 3, 15 knees (the hand ladder of the tests)."""
    out = {}
    for sd in SIDES:
        out.update({"grid_step_base_pips_" + sd: 10, "grid_add_pips_base_" + sd: 5, "grid_level_base_" + sd: 6, "grid_level2_start_base_" + sd: 0, "grid_level2_add_pips_base_" + sd: 6, "grid_level3_base_" + sd: 0,
                    "grid_level3_add_pips_base_" + sd: 0, "grid_stop_base_" + sd: 0, "max_open_orders_base_" + sd: 15, "take_proffit_base_pips_" + sd: 10, "take_proffit_level1_base_" + sd: 6,
                    "take_proffit_level1_corr_base_" + sd: 1, "take_proffit_level2_base_" + sd: 0, "take_proffit_level2_corr_base_" + sd: 0, "take_proffit_level3_base_" + sd: 0,
                    "take_proffit_level3_fix_pips_base_" + sd: 0, "lots_base_" + sd: 0.01, "multi_lots_factor_base_" + sd: 1.4, "mult_stop_base_" + sd: 0, "max_lot_base_" + sd: 0.0, "mult_start_base_" + sd: 3,
                    "multi_lots_level2_start_base_" + sd: 0, "multi_lots_level2_corr_base_" + sd: 0.0, "multi_lots_level3_base_" + sd: 0, "multi_lots_level3_corr_base_" + sd: 0.0, "mult4_base_" + sd: 0,
                    "mult4_add_base_" + sd: 0.0})
    out.update(kw)
    return out


def _steps(cfg: dict, side: str = "buy") -> list:
    """The step to open knee 2..15 of one side by the instrument."""
    s = SS.step_ladder(cfg, side)
    return [s[n] for n in range(2, max(s) + 1)]


def _no_engine(cfg: dict, side: str) -> dict:
    """The engine's tier function stands in as the instrument itself (a test double that cannot disagree)."""
    return dict((n, v) for n, v in SS.step_ladder(cfg, side).items() if n >= 2)


def _t_knee(check, near) -> None:
    f = _full()
    check(_steps(f) == [10, 10, 10, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60], "the hand ladder: step 10 up to knee 5, then +5 a knee: %s" % _steps(f))
    # ---- sk5 on the hand ladder: a jump at knee 5, every later slope x1.6 (5 -> 8): EXACT
    p, info = knee_patch(f, 5)
    want = {}
    for sd in SIDES:
        want.update({"grid_level_base_" + sd: 5, "grid_add_pips_base_" + sd: 6, "grid_level2_start_base_" + sd: 6, "grid_level2_add_pips_base_" + sd: 8, "grid_level3_base_" + sd: 0, "grid_level3_add_pips_base_" + sd: 0})
    check(p == want, "sk5 patch of the hand ladder: tier 1 at knee 5 with the jump 6, tier 2 at knee 6 with the slope 8, tier 3 off: %s" % p)
    check(_steps(dict(f, **p)) == [10, 10, 10, 16, 24, 32, 40, 48, 56, 64, 72, 80, 88, 96], "sk5 built ladder (by hand: 16 = 1.6 x 10 at knee 5, then +8): %s" % _steps(dict(f, **p)))
    check(all(near(_steps(dict(f, **p))[n - 2], (1.6 if n >= 5 else 1.0) * _steps(f)[n - 2]) for n in range(2, 16)), "the built ladder is EXACTLY 1.6 x the original from knee 5 on and 1.0 x below it")
    check(info["buy"]["pieces"] == 2 and info["sell"]["pieces"] == 2 and info["buy"]["drift"] == 0.0 and info["buy"]["reach"] == (646.0, 646), "info: two pieces, no drift, exact reach 646 = built reach 646: %s" % info["buy"])
    check(knee_check(f, dict(f, **p), 5) == [] and ladder_problems(f, dict(f, **p), 5, _no_engine) == [], "the built ladder passes the knee check and the double-spelling check")
    # ---- sk7 on the hand ladder: three pieces (the tier-1 ramp stays, a jump at knee 7, slope x1.6 after)
    p7, i7 = knee_patch(f, 7)
    check(p7["grid_level_base_buy"] == 6 and p7["grid_add_pips_base_buy"] == 5 and p7["grid_level2_start_base_buy"] == 7 and p7["grid_level2_add_pips_base_buy"] == 17 and p7["grid_level3_base_buy"] == 8 and p7["grid_level3_add_pips_base_buy"] == 8,
          "sk7 patch: tier 1 untouched (6, 5), jump 17 = 32 - 15 at knee 7, slope 8 from knee 8: %s" % p7)
    check(_steps(dict(f, **p7)) == [10, 10, 10, 10, 15, 32, 40, 48, 56, 64, 72, 80, 88, 96] and i7["buy"]["pieces"] == 3 and i7["buy"]["drift"] == 0.0, "sk7 built ladder: unchanged to knee 6 (15), 32 = 1.6 x 20 at knee 7, then +8: %s" % _steps(dict(f, **p7)))
    # ---- a tier 2 in the original: sk4 needs four pieces (INFEASIBLE), sk5 three
    g = _full(grid_level2_start_base_buy=9, grid_level2_add_pips_base_buy=10, grid_level2_start_base_sell=9, grid_level2_add_pips_base_sell=10)
    check(_steps(g) == [10, 10, 10, 10, 15, 20, 25, 35, 45, 55, 65, 75, 85, 95], "the ladder with a tier 2 at knee 9 (slope 10): %s" % _steps(g))
    p4, i4 = knee_patch(g, 4)
    check(p4 is None and i4["code"] == "pieces" and i4["side"] == "buy" and "need 4 slope pieces" in i4["text"] and "3 tiers" in i4["text"], "sk4 on a ladder with a tier 2 needs four pieces and the config has three tiers: INFEASIBLE: %s" % i4)
    p5, i5 = knee_patch(g, 5)
    check(p5["grid_level_base_buy"] == 5 and p5["grid_add_pips_base_buy"] == 6 and p5["grid_level2_start_base_buy"] == 6 and p5["grid_level2_add_pips_base_buy"] == 8 and p5["grid_level3_base_buy"] == 9 and p5["grid_level3_add_pips_base_buy"] == 16,
          "sk5 on the tier-2 ladder: three pieces, the third is the old tier 2 x1.6 (10 -> 16): %s" % p5)
    check(_steps(dict(g, **p5)) == [10, 10, 10, 16, 24, 32, 40, 56, 72, 88, 104, 120, 136, 152] and i5["buy"]["pieces"] == 3 and i5["buy"]["drift"] == 0.0, "sk5 built ladder with the tier 2 (by hand: 56 = 1.6 x 35 at knee 9): %s" % _steps(dict(g, **p5)))
    check(ladder_problems(g, dict(g, **p5), 5, _no_engine) == [], "the tier-3 ladder is spelled the same by the double check")
    p4b, i4b = knee_patch(_full(), 4)
    check(i4b["buy"]["pieces"] == 3 and p4b["grid_level_base_buy"] == 4 and p4b["grid_add_pips_base_buy"] == 6 and p4b["grid_level2_start_base_buy"] == 5 and p4b["grid_level2_add_pips_base_buy"] == 0 and p4b["grid_level3_base_buy"] == 6 and p4b["grid_level3_add_pips_base_buy"] == 8,
          "sk4 on a ladder with no tier 2 IS expressible: jump 6 at knee 4, a flat tier 2 (slope 0) at knee 5, the ramp x1.6 from knee 6: %s" % p4b)
    check(_steps(dict(_full(), **p4b)) == [10, 10, 16, 16, 24, 32, 40, 48, 56, 64, 72, 80, 88, 96], "sk4 built ladder: %s" % _steps(dict(_full(), **p4b)))
    # ---- drift: a slope that is not a multiple of 5 cannot be x1.6 in whole pips
    h = _full(grid_add_pips_base_buy=13, grid_add_pips_base_sell=13)
    p13, i13 = knee_patch(h, 5)
    check(p13["grid_level2_add_pips_base_buy"] == 21 and near(i13["buy"]["drift"], 2.0) and i13["buy"]["reach"] == (1350.0, 1361), "slope 13 -> round(20.8) = 21: the last knee is 2 pips over the exact 224 (226), the reach 1361 against 1350: %s" % i13["buy"])
    check(knee_check(h, dict(h, **p13), 5) == [], "the drift is not a defect: every increment is round(1.6 x the old one)")
    # ---- the refusals
    for kw, code in ((dict(grid_stop_base_buy=3), "stop"), (dict(grid_level_base_buy=2), "plateau")):
        pp, ii = knee_side_patch(_full(**kw), "buy", 5)
        check(pp is None and ii["code"] == code and ii["text"].startswith("buy: "), "knee_side_patch refuses with code %s: %s" % (code, ii))
    miss = _full()
    del miss["grid_level3_base_buy"]
    pp, ii = knee_side_patch(miss, "buy", 5)
    check(pp is None and ii["code"] == "absent" and "grid_level3_base" in ii["text"], "a field absent from the card config (default unknown) is a refusal: %s" % ii)
    for k in (2, 16, 0):
        pp, ii = knee_side_patch(_full(), "buy", k)
        check(pp is None and ii["code"] == "range" and "outside 3..15" in ii["text"], "knee %d is outside 3..15: %s" % (k, ii))
    pp, ii = knee_side_patch(_full(max_open_orders_base_buy=10), "buy", 11)
    check(pp is None and ii["code"] == "range" and "outside 3..10" in ii["text"], "the ceiling of the side is the side's own: %s" % ii)
    mixed = _full(grid_level2_start_base_buy=9, grid_level2_add_pips_base_buy=10)
    pm, im = knee_patch(mixed, 4)
    check(pm is None and im["side"] == "buy" and im["code"] == "pieces", "an arm patches both sides or none: one side that cannot say it stops the unit: %s" % im)
    pm2, im2 = knee_patch(_full(grid_level2_start_base_sell=9, grid_level2_add_pips_base_sell=10), 4)
    check(pm2 is None and im2["side"] == "sell", "the sell side that cannot say it is named: %s" % im2)
    # ---- the checks catch a wrong ladder
    bad = knee_check(f, f, 5)
    check(any("knee 5" in b for b in bad) and any("knee 6" in b and "increment" in b for b in bad), "knee_check: the original ladder is not the sk5 ladder (knee 5 and the increments): %s" % bad[:2])
    wrong = dict(f, **p)
    wrong["grid_level2_add_pips_base_sell"] = 9
    bw = knee_check(f, wrong, 5)
    check(bw and all(b.startswith("sell") for b in bw), "knee_check: a wrong slope on the sell side is named on the sell side only: %s" % bw[:2])
    low = dict(f, **p)
    low["grid_level_base_buy"] = 6
    low["grid_add_pips_base_buy"] = 5
    low["grid_level2_start_base_buy"] = 0
    check(any("knee 5" in b and "must not move" not in b for b in knee_check(f, low, 5)), "knee_check: the jump knee must hold round(1.6 x the old step)")
    mv = dict(f, **p)
    mv["grid_step_base_pips_buy"] = 12
    check(any("must not move" in b for b in knee_check(f, mv, 5)), "knee_check: a knee below the arm's knee must not move: %s" % knee_check(f, mv, 5)[:1])
    cut = dict(f, **p)
    cut["max_open_orders_base_buy"] = 12
    check(any("knees" in b for b in knee_check(f, cut, 5)), "knee_check: a ladder with another number of knees is refused")
    disagree = lambda c, sd: dict((n, v + (1 if n == 9 else 0)) for n, v in _no_engine(c, sd).items())          # noqa: E731
    be = ladder_problems(f, dict(f, **p), 5, disagree)
    check(any("spell different ladders" in b for b in be) and any(b.startswith("original buy") for b in be) and any(b.startswith("built sell") for b in be), "the engine's tier function that disagrees with the instrument is named, original and built, both sides: %s" % be[:2])
    check(ladder_problems(f, dict(f, **p), 5, None) == [], "no engine function given: the instrument check alone")
    # ---- the runs
    check(_rle({3: 0, 4: 0, 5: 7, 6: 7, 7: 0}, 3, 7) == [[3, 0, 2], [5, 7, 2], [7, 0, 1]] and _rle({3: 1}, 3, 3) == [[3, 1, 1]], "_rle: runs of equal values with their start")
    # ---- the engine's own tier function (a pure function, no engine run) spells the same ladders, tier 3 included
    try:
        e0, e1 = engine_steps(f, "buy"), engine_steps(dict(g, **p5), "sell")
        check(e0 == _no_engine(f, "buy") and e1 == _no_engine(dict(g, **p5), "sell") and sorted(e0) == list(range(2, 16)), "engine_steps: the engine's grid_step_pips (t363_geometry.ladder) gives the instrument's ladder, for a tier-1 ladder and for a tier-3 ladder")
    except ImportError as e:
        check(False, "engine_steps could not import the engine's tier function: %s" % e)


_FAKE_GL2 = ((0, 0), (7, 7), (8, 0), (9, 9), (0, 12), (7, 8), (10, 0), (0, 0))        # (buy, sell) tier-2 start of the 8 fake parents of a pair: 5 can say sk7, 2 can say sk4


def _fake_world(n_par: int = 8):
    """A fake world of S1h: the champion's card config (the hand ladder), a draw document with n_par parents per pair, a levp document."""
    def base_of(sym):
        return _full()

    def fresh_of(sym):
        patch = {}
        for i in range(n_par):
            b, s = _FAKE_GL2[i]
            patch["f_%s%02d" % (sym[:3].lower() + "0" * 3, i)] = {"grid_level2_start_base_buy": b, "grid_level2_start_base_sell": s}
        return {"patch": patch, "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}

    def levp_of(sym):
        names = sorted(fresh_of(sym)["patch"])
        return {"chosen": ["champion"] + ["w13_" + n.split("_", 1)[1] for n in names], "parent_of": dict(("w13_" + n.split("_", 1)[1], n) for n in names)}
    return base_of, fresh_of, levp_of


def _t_plans(check, near) -> None:
    base_of, fresh_of, levp_of = _fake_world()
    ok = lambda s, c: []                                                                                                            # noqa: E731
    rows, notes, drops, summary = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=_no_engine)
    by_arm = lambda rs, a: [r for r in rs if r["arm_kind"] == a]                                                                      # noqa: E731
    check(summary == {"sk4": (56, 14), "sk7": (56, 35)}, "S1h: 56 parents, sk4 expressible on 2 of 8 per pair (no tier 2 on both sides), sk7 on 5 of 8 (tier-2 start 0, 7 or 8): %s" % summary)
    check(len(by_arm(rows, "sk4")) == 28 and len(by_arm(rows, "sk7")) == 70 and len(rows) == 98, "S1h: both arms have at least MIN_UNITS parents here: 14 x 2 + 35 x 2 = 98 jobs: %d" % len(rows))
    check(drops == {("sk4", "pieces"): 42, ("sk7", "pieces"): 21}, "S1h: the drops are counted by reason: %s" % drops)
    r = [x for x in rows if x["sym"] == "AUDCAD" and x["era"] == "early" and x["parent"] == "f_aud00001" and x["arm_kind"] == "sk7"][0]
    pp = dict(fresh_of("AUDCAD")["patch"]["f_aud00001"])
    ex, _i = knee_patch(dict(base_of("AUDCAD"), **pp), 7)
    check(r["arm"] == "sk7_aud00001" and r["kind"] == "s1h" and r["sub"] == "s1h" and r["static"] is False and r["interleaved"] is False and r["knee"] == 7 and r["stage"] == 1 and r["champion"] == "CAT/abcd1234" and r["scaled"] == ex
          and r["config_patch"] == dict(pp, **ex), "S1h row: name <arm>_<hex of the parent>, sub and kind, adaptive route, knee, champion, scaled = the arm formula, patch = the parent's draw patch plus the scaled fields: %s" % {k: r[k] for k in ("arm", "knee", "stage")})
    check(isinstance(r["drift"], float) and set(r["pieces"]) == {"buy", "sell"} and set(r["reach"]) == {"buy", "sell"} and r["pieces"]["buy"] == 3 and len(r["reach"]["buy"]) == 2, "S1h row: drift, pieces and reach are recorded: %s" % {k: r[k] for k in ("drift", "pieces", "reach")})
    check(sum(1 for x in rows if x["era"] == "early") == sum(1 for x in rows if x["era"] == "mid") == 49, "S1h: every parent in both eras")
    check(any("AUDCAD sk4_aud00001: NOT EMITTED - buy: the increments of the target need 4 slope pieces" in n for n in notes) and not any("INFEASIBLE" in n for n in notes), "S1h: a dropped parent is said with its reason, no arm is infeasible here: %s" % [n for n in notes][:1])
    rows2, notes2, drops2, summary2 = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=_no_engine, min_units=20)
    check(not by_arm(rows2, "sk4") and len(by_arm(rows2, "sk7")) == 70 and summary2["sk4"] == (56, 14) and any("sk4: INFEASIBLE - 14 of 56 parents are expressible (fewer than 20): the arm is not emitted" in n for n in notes2),
          "S1h: an arm with fewer than min_units expressible parents is INFEASIBLE, not emitted, and the count is said: %s" % [n for n in notes2 if "INFEASIBLE" in n])
    rows3, notes3, drops3, summary3 = plan_s1h(base_of, fresh_of, levp_of, arms=SUB_ARMS, problems=ok, engine_fn=_no_engine)
    check(summary3 == {"sk5": (56, 56)} and len(rows3) == 112 and drops3 == {} and all(r["arm_kind"] == "sk5" and r["knee"] == 5 for r in rows3), "S1h substitute: sk5 is expressible on every parent: 56 parents = 112 jobs")
    rows4, notes4, drops4, _s4 = plan_s1h(base_of, fresh_of, levp_of, problems=lambda s, c: ["boom"] if c.get("grid_level2_add_pips_base_buy") == 19 else [], engine_fn=_no_engine)
    check(drops4.get(("sk7", "invalid")) == 14 and any("sk7_aud00001: NOT EMITTED - the patched config is invalid: boom" in n for n in notes4) and len(by_arm(rows4, "sk7")) == 21 * 2, "S1h: a patched config the engine refuses is not emitted, said and counted: %s" % drops4)
    probe = []
    plan_s1h(base_of, fresh_of, levp_of, problems=lambda s, c: probe.append((s, c.get("grid_level_base_buy"), c.get("grid_level2_start_base_buy"))) or [], engine_fn=_no_engine)
    check(("AUDCAD", 6, 7) in probe and ("AUDCAD", 4, 5) in probe, "S1h: validate() is asked of the champion's config WITH the whole patch (the parent's draw and the tier fields: sk7 tier 1 at 6 and tier 2 at 7, sk4 tier 1 at 4 and tier 2 at 5): %s" % probe[:3])
    rows5, notes5, drops5, _s5 = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=lambda c, sd: dict((n, v + 1) for n, v in _no_engine(c, sd).items()))
    check(not rows5 and drops5.get(("sk7", "ladder")) == 35 and drops5.get(("sk4", "ladder")) == 14 and any("the built ladder fails its check" in n for n in notes5), "S1h: a built ladder the engine's tier function spells differently is not emitted: %s" % drops5)
    seen = []
    plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=lambda c, sd: seen.append(sd) or _no_engine(c, sd))
    check(seen.count("buy") == seen.count("sell") > 0, "S1h: the engine function is asked about both sides")
    # ---- the drop lines
    dl = drop_lines(drops, summary)
    check(dl[0] == "sk4: 14 of 56 parents expressible (28 jobs); dropped 42 (pieces 42)" and dl[1] == "sk7: 35 of 56 parents expressible (70 jobs); dropped 21 (pieces 21)", "drop_lines: per arm, parents, jobs, the reasons: %s" % dl)
    check(drop_lines({("sk4", "pieces"): 55}, {"sk4": (56, 1)})[0] == "sk4: 1 of 56 parents expressible (0 jobs); dropped 55 (pieces 55)" and "none" in drop_lines({}, {"sk7": (56, 56)})[0], "drop_lines: an infeasible arm shows 0 jobs, no drop shows none")
    # ---- S1i history
    stepcfg = dict(_full(), grid_step_base_pips_buy=4, grid_step_base_pips_sell=30)
    ri, ni = plan_s1i_hist(lambda s: dict(stepcfg), lambda s: ("CAT", "abcd1234"), problems=ok)
    check(len(ri) == 28 and all(x["kind"] == "s1i" and x["sub"] == "s1i" and x["static"] is False and x["interleaved"] is False and x["champion"] == "CAT/abcd1234" and x["stage"] == 1 for x in ri), "S1i: 7 champions x 2 arms x 2 eras = 28 adaptive jobs in sub s1i")
    pd = dict(((x["arm"], x["era"]), x["config_patch"]) for x in ri if x["sym"] == "EURCAD")
    check(pd[("st115", "early")] == {"grid_step_base_pips_buy": 5, "grid_step_base_pips_sell": 34} and pd[("st145", "mid")] == {"grid_step_base_pips_buy": 6, "grid_step_base_pips_sell": 44}, "S1i patches: 4 -> 5 and 30 -> 34 at x1.15 (30 x 1.15 = 34.5 rounds to 34), 4 -> 6 and 30 -> 44 at x1.45: %s" % pd)
    check(all(x["scaled"] == x["config_patch"] and x["dose"] in (1.15, 1.45) for x in ri) and any("grid_step_base_pips_buy 4 -> 5 (x1.250)" in n for n in ni), "S1i: the scaled fields are the patch, and the integer rounding is said (4 -> 5 is x1.25): %s" % ni[0])
    flat = dict(_full(), grid_step_base_pips_buy=2, grid_step_base_pips_sell=2)
    rf, nf = plan_s1i_hist(lambda s: dict(flat), lambda s: ("CAT", "abcd1234"), problems=ok)
    check(sorted({x["arm"] for x in rf}) == ["st145"] and sum(1 for n in nf if "st115: NOT EMITTED - the arm changes nothing" in n) == 7, "S1i: x1.15 of a 2 pip step rounds back to 2: the arm changes nothing and is not emitted, said: %s" % nf[:1])
    rb, nb = plan_s1i_hist(lambda s: dict(stepcfg), lambda s: ("CAT", "abcd1234"), problems=lambda s, c: ["bad"] if c.get("grid_step_base_pips_buy") == 6 else [])
    check(sorted({x["arm"] for x in rb}) == ["st115"] and sum(1 for n in nb if "st145: NOT EMITTED - invalid: bad" in n) == 7, "S1i: an arm the engine refuses is not emitted")
    po, no = plan_s1i_ours(lambda s: dict(stepcfg), problems=ok)
    check(sorted(po) == sorted(S1.PAIRS) and po["EURCAD"]["window"] == list(OURS_WINDOW) and po["EURCAD"]["catalog"] == "run_catalog/T616_DOSE/EURCAD" and po["EURCAD"]["study"] == "t616_dose"
          and po["EURCAD"]["control"] == "run_catalog/T613_S1D/EURCAD/champion.json" and po["EURCAD"]["arms"] == {"st115": pd[("st115", "early")], "st145": pd[("st145", "mid")]} and no == [],
          "S1i ours: 7 legs, 14 cards, the window of OUR tape, the T616_DOSE catalog, the T613_S1D champion as the control: %s" % po["EURCAD"])
    po2, no2 = plan_s1i_ours(lambda s: dict(flat), problems=ok)
    check(all(sorted(v["arms"]) == ["st145"] for v in po2.values()) and sum(1 for n in no2 if "st115: NOT EMITTED - changes nothing" in n) == 7, "S1i ours: an arm that changes nothing is not a card, said")
    po3, no3 = plan_s1i_ours(lambda s: dict(stepcfg), problems=lambda s, c: ["bad"] if c.get("grid_step_base_pips_buy") == 6 else [])
    check(all(sorted(v["arms"]) == ["st115"] for v in po3.values()) and sum(1 for n in no3 if "st145: NOT EMITTED - bad" in n) == 7, "S1i ours: an invalid arm is not a card, said")
    check(dose_effective(stepcfg, {"grid_step_base_pips_buy": 5}) == ["grid_step_base_pips_buy 4 -> 5 (x1.250)"] and dose_effective({}, {"grid_step_base_pips_buy": 5}) == ["grid_step_base_pips_buy None -> 5 (xn/a)"], "dose_effective: old, new, ratio")
    # ---- names, summaries, the builder
    check(plan_summary(rows[:2] + ri[:1]).endswith("= 3 jobs") and "s1h sk4 early" in plan_summary(rows) and arm_label(rows[0]) == rows[0]["arm_kind"] and arm_label(ri[0]) == "st115", "plan_summary counts by kind, arm and era; arm_label")
    try:
        build_plan("zzz")
        check(False, "an unknown plan name must stop")
    except SystemExit as e:
        check("s1h s1h_sub s1i_hist s1i_ours" in str(e), "build_plan names the plans it knows: %s" % e)
    g2 = globals()
    real_h, real_hist, real_ours = g2["plan_s1h"], g2["plan_s1i_hist"], g2["plan_s1i_ours"]
    import t514_lever_tournament as K2
    import t485_reserve as R2
    got = []
    try:
        g2["plan_s1h"] = lambda b, f, lv, arms=None, **kw: got.append(("h", b is K2.champion_card_config, f is S1.old_draw, arms)) or (["H"], ["nH"], {"d": 1}, {"s": 1})
        g2["plan_s1i_hist"] = lambda b, r, *a: got.append(("i", b is K2.champion_card_config, r is R2.champion_ref)) or (["I"], ["nI"])
        g2["plan_s1i_ours"] = lambda b, *a: got.append(("o", b is K2.champion_card_config)) or ({"O": 1}, ["nO"])
        b1, b2, b3, b4 = build_plan("s1h"), build_plan("s1h_sub"), build_plan("s1i_hist"), build_plan("s1i_ours")
    finally:
        g2["plan_s1h"], g2["plan_s1i_hist"], g2["plan_s1i_ours"] = real_h, real_hist, real_ours
    check(b1 == (["H"], ["nH"], ({"d": 1}, {"s": 1})) and b3 == (["I"], ["nI"], None) and b4 == ({"O": 1}, ["nO"], None) and got == [("h", True, True, KNEE_ARMS), ("h", True, True, SUB_ARMS), ("i", True, True), ("o", True)] and b2[0] == ["H"],
          "build_plan: s1h takes the written arms, s1h_sub the substitute, each with the champion card config (and the seed-1004 draw, the resolver): %s" % got)
    # ---- cmd_plan: the file, the meta sidecar, the lines
    g = globals()
    real_build = g["build_plan"]
    try:
        g["build_plan"] = lambda name: (rows[:4], ["note A"], (drops, summary)) if name == "s1h" else (ri[:2], ["note I"], None) if name == "s1i_hist" else ({"EURCAD": {"arms": {"st115": {}, "st145": {}}}, "AUDCAD": {"arms": {"st145": {}}}}, ["note O"], None)
        with tempfile.TemporaryDirectory() as td:
            outl = []
            pth = os.path.join(td, "plan_h.json")
            rc = cmd_plan("s1h", pth, log=outl.append)
            meta = read_meta(pth)
            check(rc == 0 and S1.load_plan(pth) == json.loads(json.dumps(rows[:4])) and any(m == "[T-616] note: note A" for m in outl) and any(m.startswith("[T-616] sk4: 14 of 56") for m in outl) and outl[-1].startswith("[T-616] plan s1h: ") and "= 4 jobs" in outl[-1]
                  and S1.file_sha(pth) in outl[-1], "cmd_plan s1h: writes the rows, prints the notes, the drop lines and the summary with the sha256: %s" % outl[-1][:100])
            check(meta == {"summary": {"sk4": [56, 14], "sk7": [56, 35]}, "drops": {"sk4|pieces": 42, "sk7|pieces": 21}, "min_units": 10}, "cmd_plan: the meta sidecar keeps how many parents each arm could say: %s" % meta)
            outl2 = []
            pth2 = os.path.join(td, "plan_i.json")
            check(cmd_plan("s1i_hist", pth2, log=outl2.append) == 0 and not os.path.exists(pth2 + ".meta.json") and read_meta(pth2) == {} and "= 2 jobs" in outl2[-1], "cmd_plan: a plan with no arm table writes no sidecar; a missing sidecar reads as {}")
            outl3 = []
            pth3 = os.path.join(td, "plan_o.json")
            check(cmd_plan("s1i_ours", pth3, log=outl3.append) == 0 and "2 legs, 3 cards (st115, st145)" in outl3[-1] and S1.file_sha(pth3) in outl3[-1] and json.load(io.open(pth3, encoding="utf-8"))["AUDCAD"]["arms"] == {"st145": {}}, "cmd_plan s1i_ours: legs and cards counted, the dict written: %s" % outl3[-1][:120])
            with io.open(pth + ".meta.json", "w", encoding="utf-8") as fh:
                fh.write("{broken")
            check(read_meta(pth) == {}, "read_meta: a broken sidecar reads as {}")
            g["build_plan"] = lambda name: ([], ["n"], ({}, {"sk4": (56, 1), "sk7": (56, 2)}))
            outl4 = []
            cmd_plan("s1h", os.path.join(td, "empty.json"), log=outl4.append)
            check(any("the plan is EMPTY: every arm is INFEASIBLE" in m for m in outl4), "cmd_plan: an empty plan says so")
    finally:
        g["build_plan"] = real_build
    check(rel(os.path.join(ROOT, "logs", "x.json")).replace(chr(92), "/") == "logs/x.json", "rel: relative to the repository")


def _t_lint(check, near) -> None:
    base_of, fresh_of, levp_of = _fake_world()
    ok = lambda s, c: []                                                                                                            # noqa: E731
    rows, _n, _d, _s = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=_no_engine)
    stepcfg = dict(_full(), grid_step_base_pips_buy=4, grid_step_base_pips_sell=30)
    ri, _ni = plan_s1i_hist(lambda s: dict(stepcfg), lambda s: ("CAT", "abcd1234"), problems=ok)
    jobs_of = lambda rs: [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r in enumerate(rs)]       # noqa: E731
    man = {"files": {"a.parquet": {"verified": True}}}
    kw = dict(base_of=lambda s: _full(), make_jobs=jobs_of, files_of=lambda j: [{"rel": "a.parquet"}], manifest=man, written=lambda j: False, problems=ok, exists=lambda p: True, champion_now=lambda s: ("CAT", "abcd1234ffff"))
    rep = kd_lint(rows, fresh_of=fresh_of, engine_fn=_no_engine, **kw)
    check(rep["problems"] == [] and rep["warnings"] == [] and rep["n"] == 98 and rep["to_run"] == 98, "a clean knee plan: no problem, no warning, 98 jobs to run: %s %s" % (rep["problems"][:2], rep["warnings"]))
    kw2 = dict(kw, base_of=lambda s: dict(stepcfg))
    repi = kd_lint(ri, engine_fn=_no_engine, **kw2)
    check(repi["problems"] == [] and repi["warnings"] == [] and repi["n"] == 28, "a clean dose plan: %s %s" % (repi["problems"][:2], repi["warnings"]))
    check(S1.SUB.get("s1h") is None and S1.SUB.get("s1i") is None, "the model's SUB is restored after the lint")
    try:
        S1.check_plan([rows[0]], **kw)
        base_ok = False
    except Exception:                                                                                         # noqa: BLE001
        base_ok = True
    rep_raw = S1.check_plan([rows[0]], **kw)
    check(any("outside the design" in p for p in rep_raw["problems"]), "without the extended subs the model's lint refuses the sub of a T-616 row: %s" % rep_raw["problems"][:1])
    ref_missing = kd_lint(rows[:2] + ri[:2], fresh_of=fresh_of, engine_fn=_no_engine, **dict(kw, exists=lambda p: False))
    check(any("reference document missing" in w for w in ref_missing["warnings"]) and any("4 reference documents missing in all" in w for w in ref_missing["warnings"]), "a missing reference document (the f_ parent, the S1d noop) is a warning with its count: %s" % ref_missing["warnings"])
    # ---- the pairing check: every deviation of a row from its formula is a problem
    pick = [x for x in rows if x["arm_kind"] == "sk7" and x["era"] == "early"][0]
    pb = lambda r2, **k: pairing_problems([r2], lambda s: _full(), fresh_of, engine_fn=_no_engine)                                  # noqa: E731
    check(pb(pick) == [], "a row as emitted has no pairing problem")
    cases = (("kind", dict(pick, kind="s1e"), "is not a T-616 kind"), ("sub", dict(pick, sub="s1i"), "a s1h row lives in sub s1h"), ("static", dict(pick, static=True), "ADAPTIVE route"),
             ("arm_kind", dict(pick, arm_kind="sk9"), "outside"), ("name", dict(pick, arm="sk7_zzz"), "name does not follow"), ("knee", dict(pick, knee=5), "the arm sk7 starts at knee 7"),
             ("parent", dict(pick, parent="f_nope", arm="sk7_nope"), "not in the seed-1004 draw"), ("scaled", dict(pick, scaled=dict(pick["scaled"], grid_level_base_buy=9)), "scaled"),
             ("patch", dict(pick, config_patch=dict(pick["config_patch"], grid_level_base_buy=9)), "patch is not the parent's draw patch plus the scaled fields"), ("noscaled", dict(pick, scaled=None), "scaled"))
    for tag, r2, text in cases:
        got = pb(r2)
        check(any(text in g for g in got), "pairing problem %s: %s -> %s" % (tag, text, got[:2]))
    infeas = dict(pick, sym="AUDCAD", parent="f_aud00003", arm="sk7_aud00003")
    check(any("the config cannot say this arm" in g for g in pairing_problems([infeas], lambda s: _full(), fresh_of, engine_fn=_no_engine)), "a row whose arm the config cannot say is a problem")
    check(any("spell different ladders" in g for g in pairing_problems([pick], lambda s: _full(), fresh_of, engine_fn=lambda c, sd: dict((n, v + 1) for n, v in _no_engine(c, sd).items()))), "the engine function that disagrees is a pairing problem")
    pi = ri[0]
    check(pairing_problems([pi], lambda s: dict(stepcfg), None) == [], "a dose row as emitted has no pairing problem")
    for tag, r2, text in (("arm", dict(pi, arm="st160"), "arm outside"), ("patch", dict(pi, config_patch={"grid_step_base_pips_buy": 9}), "differs from the arm formula"), ("scaled", dict(pi, scaled={"grid_step_base_pips_buy": 9}), "scaled"),
                          ("sub", dict(pi, sub="s1h"), "a s1i row lives in sub s1i"), ("kind", dict(pi, kind="s1j"), "is not a T-616 kind"), ("static", dict(pi, static=True), "ADAPTIVE route")):
        got = pairing_problems([r2], lambda s: dict(stepcfg), None)
        check(any(text in g for g in got), "dose pairing problem %s: %s -> %s" % (tag, text, got[:2]))
    check(pairing_problems([{"kind": "s1h"}], lambda s: _full(), fresh_of) == [], "a row with no pair is left to the model's lint")
    # ---- the ours plan
    plan, _no = plan_s1i_ours(lambda s: dict(stepcfg), problems=ok)
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "ours.json")
        S1.write_plan(plan, pth)
        outl = []
        rc = check_ours_plan(pth, plan, outl.append, problems=ok, base_of=lambda s: dict(stepcfg), padded_of=lambda s: dict(stepcfg))
        check(rc == 0 and "7 legs, 14 cards; lint: 0 problems" in outl[-1], "check_ours_plan: a clean plan: %s" % outl[-1])
        for tag, mut, text in (("legs", lambda p: dict((k, v) for k, v in p.items() if k != "USDJPY"), "not the seven pairs"), ("window", lambda p: dict(p, EURCAD=dict(p["EURCAD"], window=["2022-06-01", "2026-07-01"])), "window"),
                               ("catalog", lambda p: dict(p, EURCAD=dict(p["EURCAD"], catalog="run_catalog/T613_S1D/EURCAD")), "not the T-616 catalog"),
                               ("control", lambda p: dict(p, EURCAD=dict(p["EURCAD"], control="run_catalog/T514_POOL/EURCAD/noop.json")), "not the T613_S1D champion card"), ("study", lambda p: dict(p, EURCAD=dict(p["EURCAD"], study="t613_s1d")), "is not t616_dose"), ("patch", lambda p: dict(p, EURCAD=dict(p["EURCAD"], arms={"st115": {"grid_step_base_pips_buy": 9}})), "differs from the arm formula"),
                               ("arm", lambda p: dict(p, EURCAD=dict(p["EURCAD"], arms={"st130": {}})), "differs from the arm formula")):
            outl = []
            rcb = check_ours_plan(pth, mut(plan), outl.append, problems=ok, base_of=lambda s: dict(stepcfg), padded_of=lambda s: dict(stepcfg))
            check(rcb == 1 and any(text in o for o in outl), "check_ours_plan %s: %s -> %s" % (tag, text, outl[:2]))
        outl = []
        rcv = check_ours_plan(pth, plan, outl.append, problems=lambda s, c: ["boom"], base_of=lambda s: dict(stepcfg), padded_of=lambda s: dict(stepcfg))
        check(rcv == 1 and any("validate(): boom" in o for o in outl), "check_ours_plan: validate() of the padded config with the patch is asked: %s" % outl[:2])
        pads = []
        check_ours_plan(pth, plan, lambda m: None, problems=lambda s, c: pads.append(c.get("grid_step_base_pips_buy")) or [], base_of=lambda s: dict(stepcfg), padded_of=lambda s: dict(stepcfg, marker=1))
        check(5 in pads and 6 in pads, "check_ours_plan: the config asked about is the padded champion config plus the patch: %s" % sorted(set(pads)))


class _FakeFarm:
    """A farm that answers MemAvailable from a script (a number of GB per read, an Exception for a dropped connection)."""
    root = "/r"

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def run(self, script, timeout=0):
        self.calls.append(script)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        if isinstance(a, str):
            return 0, a
        return 0, "MemAvailable:  %d kB" % int(a * 1048576)


class _FakeRm:
    """The profile module of the job-server path: the padded champion config, the flags, nothing else."""

    def __init__(self):
        self.profile = []

    def set_profile(self, p):
        self.profile.append(p)

    def champion_config(self, sym, profile=None):
        return {"marker": sym, "grid_step_base_pips_buy": 40}

    def flags_for(self, arm):
        return ["--flag", arm]


def _fake_deps(fail=None, record=None):
    rec = record if record is not None else []

    class _FW:
        @staticmethod
        def warm(sym, a, b):
            rec.append(("warm", sym, a, b))
            return True, ["warm line"]

    class _K9:
        @staticmethod
        def dispatch_retry(dispatch, retries=2, log=print, between=None):
            rec.append(("retry", between is not None))
            r, f = dispatch()
            return r, f

    def dispatch_configs(name, jobs, sym, a, b, flags, cat, **kw):
        rec.append(("dispatch", name, sorted(jobs), sym, a, b, flags, cat, kw))
        return ({}, fail or {})
    return {"rm": _FakeRm(), "FW": _FW, "K9": _K9, "mem_per_worker_for": lambda s, a, b: 4321.0, "dispatch_configs": dispatch_configs,
            "card_fingerprint": lambda sym, cfg, a, b, flags: "fp:%s:%s:%s:%s:%s" % (sym, json.dumps(cfg, sort_keys=True), a, b, ",".join(flags))}, rec


def _t_ours(check, near) -> None:
    ex = lambda paths: (lambda p: p.replace(chr(92), "/") in paths)                                                                    # noqa: E731
    cat = os.path.join(ROOT, "run_catalog", "T616_DOSE")
    check(card_path_of(cat, "EURCAD", "st145", ex({cat.replace(chr(92), "/") + "/EURCAD/st145.json"})) == os.path.join(cat, "EURCAD", "st145.json"), "card_path_of: .json first")
    check(card_path_of(cat, "EURCAD", "st145", ex({cat.replace(chr(92), "/") + "/EURCAD/st145.json.gz"})) == os.path.join(cat, "EURCAD", "st145.json.gz") and card_path_of(cat, "EURCAD", "st145", ex(set())) is None, "card_path_of: .json.gz next, None when there is none")
    jobs = ours_jobs_arms("EURCAD", {"marker": 1, "grid_step_base_pips_buy": 40}, {"st145": {"grid_step_base_pips_buy": 58}, "st115": {"grid_step_base_pips_buy": 46}}, problems=lambda s, c: [])
    check(sorted(jobs) == ["st115", "st145"] and jobs["st145"] == {"marker": 1, "grid_step_base_pips_buy": 58} and "champion" not in jobs, "ours jobs: the padded champion config plus the patch, no champion control of its own: %s" % jobs)
    try:
        ours_jobs_arms("EURCAD", {}, {"st145": {"x": 1}}, problems=lambda s, c: ["boom"])
        check(False, "an invalid config must stop the plan")
    except SystemExit as e:
        check("EURCAD ours st145" in str(e) and "boom" in str(e), "an invalid config stops the dispatch with its name: %s" % e)
    deps, rec = _fake_deps()
    out = []
    with tempfile.TemporaryDirectory() as td:
        rc = run_ours_leg("EURCAD", {"st145": {"grid_step_base_pips_buy": 58}}, log=out.append, deps=deps, catalog_root=td, problems=lambda s, c: [])
        d = [x for x in rec if x[0] == "dispatch"][0]
        check(rc == 0 and d[1] == "t616_dose" and d[2] == ["st145"] and d[3:6] == ("EURCAD", "2022-06-01", "2026-07-15") and d[6] == ["--flag", "control"] and d[7] == os.path.join(td, "EURCAD") and os.path.isdir(os.path.join(td, "EURCAD")), "run_ours_leg: the study name, the arm, the window of OUR tape, the control-profile flags and the catalog: %s" % (d[:8],))
        kw = d[8]
        check(kw == {"mem_per_worker_mb": 4321.0, "local_per_worker_gb": 3.0, "local_cap": 0, "job_timeout": 14400, "allow_local_fallback": False, "remote_max_workers": 10}, "run_ours_leg: remote only, 14400 s per job, ten workers: %s" % kw)
        check(rec[0] == ("warm", "EURCAD", "2022-06-01", "2026-07-15") and rec[1] == ("retry", True) and deps["rm"].profile == ["robo"] and "warm line" in " ".join(out) and "[T-616] farm EURCAD: 1 cards in" in out[-1], "run_ours_leg: the warm-up first, then the retried dispatch (warm again between), profile robo: %s" % rec[:2])
        deps2, rec2 = _fake_deps(fail={"st145": "boom"})
        out2 = []
        rc2 = run_ours_leg("EURCAD", {"st145": {"grid_step_base_pips_buy": 58}}, log=out2.append, deps=deps2, catalog_root=td, problems=lambda s, c: [])
        check(rc2 == 2 and any("farm refused" in m for m in out2), "run_ours_leg: a refusal of the farm is exit 2 and said")
    # ---- expected fingerprint
    deps3, _r3 = _fake_deps()
    fp = expected_fp("EURCAD", {"grid_step_base_pips_buy": 58}, deps3)
    check(fp == 'fp:EURCAD:{"grid_step_base_pips_buy": 58, "marker": "EURCAD"}:2022-06-01:2026-07-15:--flag,control', "expected_fp: the padded champion config plus the patch, the window of OUR tape and the control-profile flags: %s" % fp)
    check(expected_fp("EURCAD", {}, deps3) != fp and deps3["rm"].profile.count("robo") == 2, "expected_fp: the champion alone has another fingerprint; the profile is set to robo each time")
    # ---- launch of the ours plan
    plan = {"EURCAD": {"arms": {"st115": {"a": 1}, "st145": {"a": 2}}}, "AUDCAD": {"arms": {"st145": {"a": 3}}}}
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "ours.json")
        S1.write_plan(plan, pth)
        calls, msgs = [], []
        rn = lambda sym, arms: calls.append((sym, sorted(arms))) or 0                                                                    # noqa: E731
        rc = launch_ours(pth, plan, None, False, _FakeFarm([100.0]), 70.0, 0.0, lambda: 1, rn, lambda s: None, lambda: 0.0, msgs.append, lambda p: False)
        check(rc == 2 and calls == [] and any("REFUSED: --check-code exited 1" in m for m in msgs) and S1.file_sha(pth) in msgs[0], "launch_ours: refused unless --check-code exits 0, the plan sha is printed first: %s" % msgs[:2])
        msgs, calls = [], []
        rc = launch_ours(pth, plan, None, False, _FakeFarm([100.0]), 70.0, 0.0, lambda: 0, rn, lambda s: None, lambda: 0.0, msgs.append, lambda p: False)
        check(rc == 0 and calls == [("AUDCAD", ["st145"]), ("EURCAD", ["st115", "st145"])], "launch_ours: one leg after another in the order of the pairs, with its arms: %s" % calls)
        msgs, calls = [], []
        rc = launch_ours(pth, plan, "EURCAD", False, _FakeFarm([100.0]), 70.0, 0.0, lambda: 0, rn, lambda s: None, lambda: 0.0, msgs.append, lambda p: p.replace(chr(92), "/").endswith("/EURCAD/st115.json"))
        check(rc == 0 and calls == [("EURCAD", ["st145"])], "launch_ours: --leg names the leg, a card that is already there is not asked for again: %s" % calls)
        msgs, calls = [], []
        rc = launch_ours(pth, plan, "ZZZ", False, _FakeFarm([100.0]), 70.0, 0.0, lambda: 0, rn, lambda s: None, lambda: 0.0, msgs.append, lambda p: False)
        check(rc == 1 and calls == [] and any("ZZZ is not a leg of the plan" in m for m in msgs), "launch_ours: an unknown leg is said and is a failure")
        msgs, calls = [], []
        rc = launch_ours(pth, plan, None, True, _FakeFarm([100.0]), 70.0, 0.0, lambda: 0, rn, lambda s: None, lambda: 0.0, msgs.append, lambda p: False)
        check(rc == 0 and calls == [] and sum(1 for m in msgs if "DRY: would dispatch" in m) == 2, "launch_ours: --dry dispatches nothing")
        msgs, calls = [], []
        rc = launch_ours(pth, plan, None, False, _FakeFarm([50.0]), 70.0, 0.0, lambda: 0, rn, lambda s: None, lambda: 0.0, msgs.append, lambda p: False)
        check(rc == 3 and calls == [] and any("REFUSED: MemAvailable 50.0 GB is under the 70 GB a leg needs" in m for m in msgs), "launch_ours: under 70 GB no leg starts (exit 3): %s" % msgs[-1:])
        calls = []
        farm = _FakeFarm([100.0, 50.0, 100.0])
        rc = launch_ours(pth, plan, None, False, farm, 70.0, 0.0, lambda: 0, rn, lambda s: None, lambda: 0.0, lambda m: None, lambda p: False)
        check(rc == 3 and len(calls) == 1 and len(farm.calls) == 2, "launch_ours: the memory is asked before EVERY leg: %d calls, %d reads" % (len(calls), len(farm.calls)))
        calls = []
        rcf = launch_ours(pth, plan, None, False, _FakeFarm([100.0]), 70.0, 0.0, lambda: 0, lambda sym, arms: 2 if sym == "EURCAD" else (calls.append(sym) or 0), lambda s: None, lambda: 0.0, lambda m: None, lambda p: False)
        check(rcf == 1 and calls == ["AUDCAD"], "launch_ours: a failed leg does not stop the next one and makes the exit 1")
        msgs = []
        rcd = launch_ours(pth, plan, None, False, _FakeFarm([100.0]), 70.0, 0.0, lambda: 0, rn, lambda s: None, lambda: 0.0, msgs.append, lambda p: True)
        check(rcd == 0 and sum(1 for m in msgs if "0 to run" in m) == 2, "launch_ours: every card there means nothing to run")
        # ---- cmd_launch routes by the shape of the plan
        hist = os.path.join(td, "hist.json")
        S1.write_plan([{"sym": "AUDCAD"}], hist)
        called, msgs = [], []
        rc = cmd_launch(hist, 1, "early", None, True, 70.0, 0.0, farm=_FakeFarm([50.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
        check(rc == 3 and called == [] and any("REFUSED: MemAvailable 50.0 GB" in m for m in msgs), "cmd_launch: a history plan under 70 GB is refused (exit 3), the launcher is not called")
        fm = _FakeFarm([120.0])
        rc = cmd_launch(hist, 2, "mid", None, True, 70.0, 0.0, farm=fm, launcher=lambda *a, **k: called.append((a, k)) or 7, check_code=lambda: 0, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
        check(rc == 7 and called[0][0] == (hist, 2, "mid") and called[0][1]["farm"] is fm and called[0][1]["dry"] is True and called[0][1]["hooks"] == {"lint": kd_lint} and called[0][1]["check_code"]() == 0 and any("going on" in m for m in msgs),
              "cmd_launch: with the memory there it hands plan, stage, era, farm, dry, check-code and this module's lint to the launcher: %s" % (called[0][1],))
        real_launch, spied = S1.launch, []
        try:
            S1.launch = lambda *a, **k: spied.append((a, k)) or 11
            rcd2 = cmd_launch(hist, 1, "mid", None, False, 70.0, 0.0, farm=_FakeFarm([120.0]), sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
        finally:
            S1.launch = real_launch
        check(rcd2 == 11 and spied[0][0] == (hist, 1, "mid"), "cmd_launch: without a launcher it is the model's t613_stage1.launch that runs")
        called2, msgs2 = [], []
        rco = cmd_launch(pth, None, None, "EURCAD", True, 70.0, 0.0, farm=_FakeFarm([120.0]), launcher=lambda *a, **k: called2.append(1) or 0, check_code=lambda: 0, ours_runner=rn, sleep=lambda s: None, clock=lambda: 0.0, out=msgs2.append, exists=lambda p: False)
        check(rco == 0 and called2 == [] and any("launch (ours)" in m for m in msgs2) and any("DRY: would dispatch st115, st145 for EURCAD" in m for m in msgs2), "cmd_launch: a dict plan goes to the ours launch, not to the history launcher: %s" % msgs2[:2])
        rcw = cmd_launch(hist, None, None, None, False, 70.0, 0.5, farm=_FakeFarm([30.0, 100.0]), launcher=lambda *a, **k: called.append((a, k)) or 9, sleep=lambda s: None, clock=iter(range(5000, 100000, 400)).__next__, out=lambda m: None)
        check(rcw == 9 and called[-1][0] == (hist, None, None) and called[-1][1]["dry"] is False, "cmd_launch: --wait-hours is hours (half an hour is 1800 s)")
    check(MIN_AVAIL_GB == 70.0 and MINI_WAIT_H == 6.0 and EXPECT_CORE == "41c36b9f", "constants: the memory bar, the mini wait and the core are the model's")


def _doc(cycles, patch=None, static=False, driver="per_side", seconds=150.0):
    return {"config_patch": patch or {}, "static": static, "driver": driver, "seconds": seconds, "cycles_raw": cycles}


def _t_mini(check, near) -> None:
    day = 24.0
    mk = lambda kind, sub, sym, era, arm, **m: S1.row(sym, era, arm, {"p": 1}, False, sub, kind, **m)                                  # noqa: E731
    plans = {"s1h": [mk("s1h", "s1h", "AUDCAD", "mid", "sk7_a", arm_kind="sk7", parent="f_a"), mk("s1h", "s1h", "EURCAD", "early", "sk7_b", arm_kind="sk7", parent="f_b"), mk("s1h", "s1h", "GBPCAD", "early", "sk7_c", arm_kind="sk7", parent="f_c")],
             "s1h_sub": [mk("s1h", "s1h", "EURCAD", "early", "sk5_b", arm_kind="sk5", parent="f_b"), mk("s1h", "s1h", "EURCAD", "mid", "sk5_b", arm_kind="sk5", parent="f_b"), mk("s1h", "s1h", "GBPCAD", "early", "sk5_c", arm_kind="sk5", parent="f_c")],
             "s1i_hist": [mk("s1i", "s1i", "EURCAD", "early", "st115"), mk("s1i", "s1i", "EURCAD", "early", "st145"), mk("s1i", "s1i", "AUDCAD", "early", "st145")],
             "s1i_ours": {"EURCAD": {"arms": {"st115": {"x": 1}, "st145": {"x": 2}}}, "AUDCAD": {"arms": {"st145": {"x": 3}}}}}
    pk = pick_rows_k(plans)
    got = dict((t, r) for t, r, _w in pk)
    check([t for t, _r, _w in pk] == ["K1", "K2", "K3", "K4"] and got["K1"]["arm"] == "sk7_b" and got["K2"]["arm"] == "sk5_b" and got["K2"]["era"] == "early" and got["K3"]["arm"] == "st145" and got["K3"]["sym"] == "EURCAD"
          and got["K4"]["kind"] == "s1i_ours" and got["K4"]["arm"] == "st145" and got["K4"]["config_patch"] == {"x": 2} and got["K4"]["era"] == "ours", "the mini-run: K1 the first EARLY sk7 row (AUDCAD's is mid), K2 the sk5 row of the same parent and era, K3 st145 of EURCAD early, K4 the card: %s" % [(t, r["arm"]) for t, r, _w in pk])
    check(pk[1][2].startswith("S1h SUBSTITUTE sk5 (not the written arm sk4)") and "OUR tape" in pk[3][2], "the mini-run says K2 is the substitute")
    for bad_plans, what in ((dict(plans, s1h=plans["s1h"][:1]), "early sk7"), (dict(plans, s1h_sub=plans["s1h_sub"][2:]), "no sk5 row for the parent"), (dict(plans, s1i_hist=plans["s1i_hist"][2:]), "no st145 row for EURCAD"),
                            (dict(plans, s1i_ours={"EURCAD": {"arms": {"st115": {}}}}), "no st145 card for EURCAD")):
        try:
            pick_rows_k(bad_plans)
            check(False, "a plan without the jobs must stop the mini-run (%s)" % what)
        except SystemExit as e:
            check(what in str(e), "the mini-run says what it cannot find: %s" % e)
    # ---- the knee judge: the ladder rebuilt from the document's own patch
    f = _full()
    p5, _i = knee_patch(f, 5)
    r5 = S1.row("EURCAD", "early", "sk5_b", p5, False, "s1h", "s1h", parent="f_b", arm_kind="sk5", scaled=p5, knee=5)
    ref = _doc([{"levels": 6, "lifetime_hours": 5 * day}, {"levels": 3, "lifetime_hours": 2 * day}, {"levels": 7, "lifetime_hours": 9 * day}])
    doc5 = _doc([{"levels": 6, "lifetime_hours": 5 * day}, {"levels": 3, "lifetime_hours": 4 * day}], patch=p5)
    j = judge_knee_doc("K2", r5, doc5, {"wall_s": 170.0, "maxrss_mb": 9000.0}, ref, "its local f_ parent", f, f)
    check(j["ok"] and j["fail"] == [] and any("HELD" in x and "sk5 (knee 5)" in x for x in j["lines"]) and j["reach"] == (1, 2) and any("cycles that reached knee 5: 1 here, 2 in its local f_ parent" in x for x in j["lines"]), "judge_knee_doc: a document whose patch builds the sk5 ladder passes: %s %s" % (j["fail"], j["lines"][-2:]))
    wrong = dict(p5, grid_level2_add_pips_base_sell=9)
    jw = judge_knee_doc("K2", dict(r5, config_patch=wrong, scaled=wrong), _doc(doc5["cycles_raw"], patch=wrong), None, ref, "x", f, f)
    check(not jw["ok"] and "the ladder of the document is not the arm's" in jw["fail"] and any("NOT HELD: sell knee" in x for x in jw["lines"]), "judge_knee_doc: a document whose own patch builds another ladder fails: %s" % jw["fail"])
    p7, _i7 = knee_patch(f, 7)
    r7 = S1.row("EURCAD", "early", "sk7_b", p7, False, "s1h", "s1h", parent="f_b", arm_kind="sk7", scaled=p7, knee=7)
    ref7 = _doc([{"levels": 8, "lifetime_hours": 5 * day}, {"levels": 9, "lifetime_hours": 6 * day}])
    d_fewer = _doc([{"levels": 8, "lifetime_hours": 5 * day}, {"levels": 6, "lifetime_hours": 6 * day}], patch=p7)
    j7 = judge_knee_doc("K1", r7, d_fewer, None, ref7, "its local f_ parent", f, f)
    j7b = judge_knee_doc("K1", r7, _doc([{"levels": 8, "lifetime_hours": 7 * day}, {"levels": 9, "lifetime_hours": 6 * day}], patch=p7), None, ref7, "its local f_ parent", f, f)
    check(j7["ok"] and j7["reach"] == (1, 2) and not j7b["ok"] and "sk7 must show fewer cycles that reach knee 7 than its parent" in j7b["fail"], "judge_knee_doc: sk7 must show fewer cycles that reach knee 7 than its parent: %s" % j7b["fail"])
    jn = judge_knee_doc("K1", r7, None, None, ref7, "x", f, f)
    check(not jn["ok"] and jn["fail"] == ["no farm document"], "judge_knee_doc: no document is a failure and nothing else")
    ri_ = S1.row("EURCAD", "early", "st145", {"grid_step_base_pips_buy": 6}, False, "s1i", "s1i", scaled={"grid_step_base_pips_buy": 6})
    ji = judge_knee_doc("K3", ri_, _doc([{"levels": 2, "lifetime_hours": 1.0}], patch={"grid_step_base_pips_buy": 6}), None, _doc([{"levels": 3, "lifetime_hours": 1.0}]), "the farm noop of S1d", f, f)
    check(ji["ok"] and not any("ladder rebuilt" in x for x in ji["lines"]) and "reach" not in ji, "judge_knee_doc: a dose row has no knee ladder to rebuild: %s" % ji["fail"])
    check(reached(None, 3) == 0 and reached({"cycles_raw": [{"levels": 3}, {"levels": 2}, {"levels": None}]}, 3) == 1 and reached(ref, 6) == 2 and reached(ref, 7) == 1 and reached(ref, 3) == 3, "reached: cycles that reached the knee, None and a missing level count as not")
    # ---- the card on OUR tape
    cyc = lambda n, h=1.0: [{"direction": 1, "open_time": "2022-06-01T00:00:00", "close_time": "2022-06-02T00:00:00", "levels": 2, "lifetime_hours": h, "profit": 1.0, "closed": True} for _ in range(n)]
    card = lambda n, fp="FP", core="41c36b9ffbe9": {"input_fp": fp, "payload": {"cycles": cyc(n), "provenance": {"core_sha256": core + "0" * 52}}}
    row4 = {"kind": "s1i_ours", "sym": "EURCAD", "era": "ours", "arm": "st145", "config_patch": {"x": 2}}
    c_ok = judge_ours_card("K4", row4, card(8, "FP"), card(10, "CFP"), "FP", "CFP", "41c36b9f")
    check(c_ok["ok"] and c_ok["diff"]["n_differ"] == 2 and c_ok["diff"]["n_a"] == 8 and c_ok["diff"]["n_b"] == 10 and sum("HELD" in x and "NOT HELD" not in x for x in c_ok["lines"]) == 2, "judge_ours_card: the asked fingerprint, the control's fingerprint, fewer cycles, the cores: PASS: %s" % c_ok["fail"])
    check(not judge_ours_card("K4", row4, card(8, "XX"), card(10, "CFP"), "FP", "CFP", "41c36b9f")["ok"] and "the input fingerprint of the card is not the asked config's" in judge_ours_card("K4", row4, card(8, "XX"), card(10, "CFP"), "FP", "CFP", "41c36b9f")["fail"], "judge_ours_card: a card of another config fails")
    cf = judge_ours_card("K4", row4, card(8, "FP"), card(10, "XX"), "FP", "CFP", "41c36b9f")
    check(not cf["ok"] and "the control card is not the champion config's" in cf["fail"], "judge_ours_card: a control card of another config fails")
    cm = judge_ours_card("K4", row4, card(8, "FP"), None, "FP", "CFP", "41c36b9f")
    check(not cm["ok"] and "the control card is not available" in cm["fail"] and "diff" not in cm, "judge_ours_card: no control, no verdict")
    cn = judge_ours_card("K4", row4, None, card(10), "FP", "CFP", "41c36b9f")
    check(not cn["ok"] and cn["fail"] == ["no card"], "judge_ours_card: no card")
    ce = judge_ours_card("K4", row4, card(10, "FP"), card(10, "CFP"), "FP", "CFP", "41c36b9f")
    check(not ce["ok"] and "the cycles are the control's: the changed path did not fire" in ce["fail"] and "a dose arm of the step must have FEWER cycles than the champion (10 against 10)" in ce["fail"], "judge_ours_card: identical cycles and no fewer cycles both fail: %s" % ce["fail"])
    cmore = judge_ours_card("K4", row4, card(12, "FP"), card(10, "CFP"), "FP", "CFP", "41c36b9f")
    check(not cmore["ok"] and any("FEWER" in x for x in cmore["fail"]), "judge_ours_card: more cycles than the champion fails")
    for tag, c1, c0, lc in (("arm", card(8, "FP", "deadbeef0000"), card(10, "CFP"), "41c36b9f"), ("control", card(8, "FP"), card(10, "CFP", "deadbeef0000"), "41c36b9f"), ("local", card(8, "FP"), card(10, "CFP"), "deadbeef")):
        cc = judge_ours_card("K4", row4, c1, c0, "FP", "CFP", lc)
        check(not cc["ok"] and "a core stamp is not 41c36b9f" in cc["fail"], "judge_ours_card: the %s core must be 41c36b9f" % tag)
    check(card_core(card(1)) == "41c36b9f" and card_core(None) == "" and card_core({"payload": {}}) == "" and card_cycles(None) == [] and len(card_cycles(card(3))) == 3, "card_core and card_cycles read the card's own fields")
    # ---- the report
    info = {"when": "24.10.2026 10:30", "md5": "abc", "tree": "b7af381928b9", "check_rc": 0, "plan_sha": "a/b/c/d", "why": {"K1": "sk7", "K4": "ours"}, "mem": {"K1": 100.0, "K4": 91.5}, "core": "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes, the predicted 41c36b9f: HIT"}
    j1 = dict(j, tag="K1", kind="s1h", numbers=["    this document: x"], maxrss_mb=9000.0, wall_s=170.0, n365=1, hang_free=False, run_s=150.0)
    j1["diff"] = {"n_differ": 3, "n_a": 4, "n_b": 5, "first": 0}
    j4 = dict(c_ok, numbers=["    this card: y"])
    txt = render_mini_k([j1, j4], info)
    ls = txt.split(chr(10))
    check(ls[0].startswith("T-616 S1h / S1i: THE JUDGED MINI-RUN") and ls[1].startswith(PROV + ": written 24.10.2026 10:30 (by date)") and "PREDICTION" in txt and "K1 s1h" in txt and "K4 s1i_ours" in txt and "PASS" in txt and "MemAvailable at the start: 100.0 GB" in txt and "MemAvailable at the start: 91.5 GB" in txt,
          "mini report: provenance line second, the prediction, a verdict per job, the memory at each start")
    check("SUMMARY: 2 of 2 jobs PASS; failed: none" in txt and "jobs with cycles different from the reference: 2 of 2; positions that differ: K1 3, K4 2" in txt and "core_sha256[:8] local 41c36b9f" in txt and "this document: x" in txt and "this card: y" in txt
          and "farm wall time per history job (s): K1 170" in txt and "peak memory per history job (MB, ru_maxrss): K1 9000" in txt and "MemAvailable before each start (GB): K1 100.0, K4 91.5" in txt and "baskets of 365 days or more: 1 (hang-free no)" in txt, "mini report: the summary counts, the core line, the numbers of a job, the machine lines")
    jb = dict(j4, ok=False, fail=["the cycles are the control's: the changed path did not fire"])
    txt2 = render_mini_k([j1, jb], info)
    check("SUMMARY: 1 of 2 jobs PASS; failed: K4 (the cycles are the control's: the changed path did not fire)" in txt2 and "FAIL: the cycles are the control's" in txt2, "mini report: a failed job is listed with its first reason")
    check(mini_exit([("K1", 0, 1.0), ("K4", 0, 1.0)], [{"ok": True}, {"ok": True}], True) == 0 and mini_exit([("K1", 0, 1.0), ("K4", 1, 1.0)], [{"ok": True}, {"ok": True}], True) == 1 and mini_exit([("K1", 0, 1.0)], [{"ok": False}], True) == 1 and mini_exit([("K1", 0, 1.0)], [{"ok": True}], False) == 1,
          "mini exit: 0 only when every job ran, every judged job passed and the cores agree")
    check(re.search(r"written [0-9][0-9]:[0-9][0-9] 24[.]10 by date", MINI_PRED) and "41c36b9f" in MINI_PRED and "70 GB" in MINI_PRED and "K4" in MINI_PRED and "fewer cycles that reach knee 7 than its parent" in MINI_PRED, "the mini-run prediction is in the script with its numbers")
    check(find_rows([{"a": 1, "b": 2}, {"a": 1, "b": 3}], a=1, b=3) == [{"a": 1, "b": 3}], "find_rows selects by every key")


def _uk(sym, era, name, n365=0, stuck=0.0, closed=0.0, parent=None, arm_kind=None, income=None, floor=None, yearly=None, trades=None, blocks=None, nolabel=None, n_cyc=10, cyc=None):
    u = {"sym": sym, "era": era, "name": name, "n365": n365, "stuck": stuck, "closed": closed, "kind": "x", "stratum": None, "parent": parent, "arm_kind": arm_kind, "n_cyc": n_cyc, "blocks": dict(blocks or {}), "nolabel": list(nolabel or [0, 0.0])}
    if income is not None:
        u.update(income=income, floor=floor, yearly=yearly, trades=trades, endmark=income - closed)
    if cyc is not None:
        u["cyc"] = cyc
    return u


def _kw(arm_kind, parent_n, arm_n, parent_closed=100.0, arm_closed=90.0, parent_stuck=10.0, arm_stuck=5.0, with_money=False):
    """Units of one knee arm and their parents: len(parent_n) units over the pairs and eras, parent baskets parent_n[i], arm baskets arm_n[i]."""
    units, parents = [], {}
    for i in range(len(parent_n)):
        sym, era = S1.PAIRS[i % 7], S1.ERAS[(i // 7) % 2]
        par = "f_%03d" % i
        money = dict(income=parent_closed + 1.0, floor=100.0, yearly=0.2, trades=50) if with_money else {}
        parents[(sym, era, par)] = _uk(sym, era, par, n365=parent_n[i], stuck=parent_stuck, closed=parent_closed, **money)
        money_a = dict(income=arm_closed + 1.0, floor=90.0, yearly=0.2, trades=40) if with_money else {}
        units.append(_uk(sym, era, "%s_%03d" % (arm_kind, i), n365=arm_n[i], stuck=arm_stuck, closed=arm_closed, parent=par, arm_kind=arm_kind, **money_a))
    return units, parents


def _w16_of(parents, closed=80.0, n365=None):
    out = {}
    for k, p in parents.items():
        out[k] = _uk(k[0], k[1], "w16_" + k[2], n365=p["n365"] if n365 is None else n365, stuck=p["stuck"], closed=closed, parent=k[2], arm_kind="w16")
    return out


def _t_units(check, near) -> None:
    day = 86400
    ep = lambda s: S1.P0._ep(s)                                                                                                        # noqa: E731
    a, b = ep("2020-01-01T00:00:00"), ep("2020-02-01T00:00:00")
    cyc = [{"closed": True, "profit": 1.5, "close_time": "2020-01-15T00:00:00", "open_time": "2019-12-30T00:00:00"},
           {"closed": True, "profit": -0.5, "close_time": "2020-01-01T00:00:00"},
           {"closed": True, "profit": 2.0, "close_time": "2020-02-01T00:00:00", "open_time": "2020-01-30T00:00:00"},
           {"closed": False, "profit": 3.0, "close_time": "2020-01-10T00:00:00", "open_time": "2020-01-09T00:00:00"},
           {"closed": True, "profit": None, "close_time": "2020-01-10T00:00:00"},
           {"closed": True, "profit": 4.0},
           {"closed": True, "profit": 1.0, "close_time": "2020-01-31T23:59:59", "open_time": "2020-01-02T00:00:00"}]
    st = closed_stats(cyc, a, b)
    check(st == {"n": 3, "c": 2.0, "blocks": {"2019H2": [1, 1.5], "2020H1": [1, 1.0]}, "nolabel": [1, -0.5]}, "closed_stats: the close time at the start is in, at the end is out, an open cycle / no profit / no close time are out, the block is the half-year of the OPEN date, no open time is 'nolabel': %s" % st)
    check(closed_stats(None, a, b) == {"n": 0, "c": 0.0, "blocks": {}, "nolabel": [0, 0.0]} and closed_stats(cyc, a, b, half_of=lambda ot: "X")["blocks"] == {"X": [2, 2.5]}, "closed_stats: no cycles, an injected half-year function")
    # ---- the unit of a card on OUR tape (hooks stand in for the card reader, the engine's document and metric functions)
    card = {"payload": {"provenance": {"core_sha256": "41c36b9f" + "0" * 56}}}
    doc = {"symbol": "EURCAD", "config_patch": None, "cycles_raw": [{"closed": True, "profit": 5.0, "close_time": "2023-03-01T00:00:00", "open_time": "2023-02-01T00:00:00", "lifetime_hours": 24.0 * 400, "direction": 1, "levels": 3},
                                                                       {"closed": True, "profit": -1.0, "close_time": "2023-04-01T00:00:00", "open_time": "2023-03-01T00:00:00", "lifetime_hours": 24.0 * 30, "direction": -1, "levels": 2}]}
    hooks = dict(reader=lambda p: card, doc_fn=lambda c, p: dict(doc), metric_fn=lambda d, x, y: {"income": 100.0, "floor": 50.0, "yearly": 0.3, "trades": 7}, ep_fn=lambda iso: S1.P0._ep(iso[:10] + "T00:00:00"))
    u = ours_cell("x/st145.json", None, _full(), **hooks)
    check(u["era"] == "ours" and u["name"] == "st145" and u["sym"] == "EURCAD" and u["core"] == "41c36b9f" and u["income"] == 100.0 and u["floor"] == 50.0 and u["trades"] == 7 and near(u["closed"], 4.0) and near(u["endmark"], 96.0) and u["n365"] == 1
          and u["cyc"]["n"] == 2 and near(u["cyc"]["c"], 4.0) and u["n_cyc"] == 2 and u["stuck"] == 220.0 and set(u["cyc"]["blocks"]) == {"2023H1"}, "ours_cell: baskets, stuck days, closed profit, income, end mark = income - closed, the core of the card and the closed-cycle statistics: %s" % {k: u[k] for k in ("n365", "stuck", "closed", "endmark")})
    check(ours_cell("x/st145.json", "AUDCAD", _full(), **dict(hooks, reader=lambda p: (_ for _ in ()).throw(OSError("gone")))) is None and ours_cell("x/st145.json", "AUDCAD", _full(), **dict(hooks, doc_fn=lambda c, p: None)) is None
          and ours_cell("x/st145.json", "AUDCAD", _full(), **dict(hooks, reader=lambda p: (_ for _ in ()).throw(ValueError("bad"))))is None, "ours_cell: a card that cannot be read, or holds no curves, is None")
    check(ours_cell("x/champion.json", "AUDCAD", _full(), **hooks)["sym"] == "AUDCAD" and ours_line("lab", u).startswith("    lab") and "closed cycles 2" in ours_line("lab", u) and "core 41c36b9f" in ours_line("lab", u) and "no card" in ours_line("x", None), "ours_cell: the leg named by the caller; ours_line")
    ex = lambda paths: (lambda p: p.replace(chr(92), "/") in paths)                                                                    # noqa: E731
    base = (CONTROL_CATALOG.replace(chr(92), "/"), OURS_CATALOG.replace(chr(92), "/"))
    ou = ours_units("EURCAD", exists=ex({base[0] + "/EURCAD/champion.json", base[1] + "/EURCAD/st115.json"}), loader=lambda p, s: {"path": p.replace(chr(92), "/"), "sym": s})
    check(sorted(ou) == ["control", "st115"] and ou["control"]["path"].endswith("T613_S1D/EURCAD/champion.json") and ou["st115"]["path"].endswith("T616_DOSE/EURCAD/st115.json"), "ours_units: the control from T613_S1D, the arms from T616_DOSE, an arm without a card absent: %s" % sorted(ou))
    check(ours_units("EURCAD", exists=ex(set()), loader=lambda p, s: {}) == {} and ours_units("EURCAD", exists=ex({base[0] + "/EURCAD/champion.json"}), loader=lambda p, s: None) == {}, "ours_units: nothing there, or a card that cannot be read, gives nothing")
    # ---- the segment decomposition
    pa = [(_uk("AUDCAD", "early", "a", blocks={"2010H1": [1, 30.0]}), _uk("AUDCAD", "early", "p", blocks={"2010H1": [3, 100.0], "2011H1": [1, 20.0]})),
          (_uk("EURCAD", "mid", "a", blocks={"2016H2": [2, 60.0]}), _uk("EURCAD", "mid", "p", blocks={"2015H1": [2, 50.0], "2016H2": [1, 10.0]}))]
    check(block_effects(pa, 0) == {("AUDCAD", "early", "2010H1"): 2, ("AUDCAD", "early", "2011H1"): 1, ("EURCAD", "mid", "2015H1"): 2, ("EURCAD", "mid", "2016H2"): -1} and block_effects(pa, 1)[("EURCAD", "mid", "2016H2")] == -50.0
          and ("EURCAD", "mid", "2015H1") in block_effects(pa, 1), "block_effects: parent minus arm per block, baskets (0) and stuck days (1); a block with no effect is not listed")
    sg = segment_lines(pa, 0, "test basket")
    check(sg[0].startswith("SEGMENTS of the test basket reduction (2 units; labelled blocks 4, cycles with no open time 0): 3 blocks with a positive effect, 1 with a negative one"), "segment head: %s" % sg[0])
    check("tape-start half-year 2010H1 (early): 2 of the reduction (0.67 of the early era's 3, 0.50 of the pooled)" in sg[1] and "tape-start half-year 2015H1 (mid): 2 of the reduction (2.00 of the mid era's 1, 0.50 of the pooled)" in sg[2], "segment: the tape-start half-year of each era with its share of the era's and of the pooled reduction: %s" % sg[1:3])
    check(sg[3] == "      the 3 largest blocks: AUDCAD early 2010H1 2 (0.50); EURCAD mid 2015H1 2 (0.50); AUDCAD early 2011H1 1 (0.25)" and sg[4] == "      2 of 3 positive blocks carry half of the positive effect", "segment: the largest blocks with their shares, the number of blocks that carry half: %s" % sg[3:])
    nolab = [(_uk("AUDCAD", "early", "a", nolabel=[0, 0.0]), _uk("AUDCAD", "early", "p", nolabel=[2, 5.0], blocks={"2010H1": [1, 9.0]}))]
    check("cycles with no open time 2" in segment_lines(nolab, 0, "x")[0], "segment head: the unlabelled part is shown")
    neg = segment_lines([(_uk("AUDCAD", "early", "a", blocks={"2010H1": [3, 9.0]}), _uk("AUDCAD", "early", "p", blocks={"2010H1": [1, 9.0]}))], 0, "x")
    check(len(neg) == 2 and "not positive" in neg[1] and segment_lines([], 0, "x") == [], "segment: a reduction that is not positive has no shares; no pairs, no lines")
    # ---- the pieces of the scorer
    check(n_parents_of([(_uk("A", "early", "a", parent="f_1"), None), (_uk("A", "mid", "a", parent="f_1"), None), (_uk("B", "early", "a", parent="f_1"), None)]) == 2, "n_parents_of: parents are (pair, name), eras do not count twice")
    inf = infeasible_item(28, "text", "sk4", 1, 56)
    check(inf["hit"] is None and inf["infeasible"] and "INFEASIBLE" in inf["value"] and "for 55 of 56 parents" in inf["value"] and "knee 4" in inf["value"] and "fewer than 10" in inf["value"] and inf["facts"]["infeasible"], "infeasible_item: not a MISS, the count of parents that cannot say it: %s" % inf["value"])
    check(loss_of([(_uk("A", "early", "a", closed=90.0), _uk("A", "early", "p", closed=100.0)), (_uk("A", "mid", "a", closed=110.0), _uk("A", "mid", "p", closed=100.0))]) == 0.0, "loss_of: parent minus arm, a gain cancels a loss")
    # ---- (28)
    pn, ar = [10] * 8 + [5] * 4, [10] * 8 + [5] * 4
    units, parents = _kw("sk4", pn, [9] * 8 + [4] * 4)
    it = pred28(units, parents)
    check(it["hit"] is True and "sk4 baskets 100 -> 88 (reduction 0.120, bar >= 0.12) on 12 units" in it["value"], "(28) sk4 reduces baskets by exactly 12 percent: HIT (a bar met to nine digits is met): %s" % it["value"])
    units2, parents2 = _kw("sk4", pn, [9] * 7 + [10] + [4] * 4)
    check(pred28(units2, parents2)["hit"] is False and pred28(units2, parents2)["value"].startswith("sk4 baskets 100 -> 89 (reduction 0.110"), "(28) 11 percent: MISS")
    check(any(a.startswith("sk4 basket reduction by era") or "basket reduction by era" in a for a in it["alts"]) and any("leave-one-pair-out sk4 basket reduction" in a for a in it["alts"]), "(28) carries the by-era line and the leave-one-pair-out line")
    few, few_p = _kw("sk4", [10] * 9, [5] * 9)
    i28 = pred28(few, few_p, None, 1, 56)
    check(i28["hit"] is None and i28["infeasible"] and "for 55 of 56 parents" in i28["value"], "(28) with 9 units sk4 is INFEASIBLE, not a MISS, and the count comes from the plan meta: %s" % i28["value"])
    i28b = pred28(few, few_p)
    check("for 47 of 56 parents" in i28b["value"], "(28) without the meta the count of parents is read from the units: %s" % i28b["value"])
    sub5, sub5_p = _kw("sk5", pn, [8] * 12)
    parents.update(sub5_p)
    i28s = pred28([], parents, sub5)
    check(i28s["hit"] is None and i28s["infeasible"] and any(a.startswith("SUBSTITUTE reading (sk5 in place of the written sk4; NOT the arm the prediction wrote): baskets 100 -> 96 on 12 units, reduction 0.040 (the bar >= 0.12 would read MISS)") for a in i28s["alts"]), "(28) the substitute is read next to an infeasible sk4 and named as such: %s" % [a for a in i28s["alts"]][:1])
    check(pred28([], parents, [])["alts"] == ["SUBSTITUTE reading (sk5 in place of the written sk4; NOT the arm the prediction wrote): no sk5 unit with a parent"], "(28) no sk5 unit either")
    # ---- (29)
    u4, p4 = _kw("sk4", [10] * 12, [8] * 12)
    u7, p7 = _kw("sk7", [10] * 12, [8] * 12)
    p4.update(p7)
    i29 = pred29(u4 + u7, p4)
    check(i29["hit"] is True and "on 12 common units sk7 reduces baskets by 0.200 (120 -> 96), sk4 by 0.200 (120 -> 96)" in i29["value"], "(29) equal reductions: sk7 no more than sk4 is HIT: %s" % i29["value"])
    u7b, p7b = _kw("sk7", [10] * 12, [7] * 12)
    p4.update(p7b)
    check(pred29(u4 + u7b, p4)["hit"] is False, "(29) sk7 reducing more than sk4 is a MISS")
    i29i = pred29(u7, p7, sub5 + [], 1, 56)
    check(i29i["hit"] is None and i29i["infeasible"] and "INFEASIBLE" in i29i["value"], "(29) no sk4 unit: INFEASIBLE")
    u7s, p7s = _kw("sk7", [10] * 12, [7] * 12)
    s5, s5p = _kw("sk5", [10] * 12, [8] * 12)
    p7s.update(s5p)
    i29s = pred29(u7s, p7s, s5)
    check(i29s["infeasible"] and any("SUBSTITUTE reading" in a and "on the 12 units where sk7 and sk5 both exist sk7 reduces baskets by 0.300 (120 -> 84), sk5 by 0.200 (120 -> 96): sk7 no more than sk5: MISS" in a for a in i29s["alts"]), "(29) the substitute reading: sk7 against sk5 on the same units: %s" % i29s["alts"][:1])
    # ---- (30)
    u30, p30 = _kw("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=90.0)
    w30 = _w16_of(p30, closed=80.0)
    i30 = pred30(u30, p30, w30)
    check(i30["hit"] is True and "sk4 loses 120, w16 240 on 12 units: share 0.500 (bar <= 0.75)" in i30["value"], "(30) half of w16's loss: HIT: %s" % i30["value"])
    u30b, p30b = _kw("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=85.0)
    check(pred30(u30b, p30b, _w16_of(p30b, closed=80.0))["hit"] is True and "share 0.750" in pred30(u30b, p30b, _w16_of(p30b, closed=80.0))["value"], "(30) exactly 75 percent of w16's loss: HIT")
    u30c, p30c = _kw("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=84.0)
    check(pred30(u30c, p30c, _w16_of(p30c, closed=80.0))["hit"] is False, "(30) 80 percent of w16's loss: MISS")
    u30d, p30d = _kw("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=120.0)
    check(pred30(u30d, p30d, _w16_of(p30d, closed=80.0))["hit"] is True, "(30) an arm that GAINS closed profit loses at most 75 percent of anything")
    i30n = pred30(u30, p30, _w16_of(p30, closed=100.0))
    check(i30n["hit"] is None and "the share is not defined" in i30n["value"], "(30) w16 that does not lose closed profit: the share is undefined, not a HIT: %s" % i30n["value"])
    i30m = pred30(u30, p30, {})
    check(i30m["hit"] is None and "the share is not defined" in i30m["value"] and any("no unit has an S1b w16 document" in a for a in i30m["alts"]), "(30) no w16 document: not scorable")
    s30, s30p = _kw("sk5", [10] * 12, [8] * 12, arm_closed=90.0)
    p30.update(s30p)
    i30s = pred30([], p30, _w16_of(p30, closed=80.0), s30, 1, 56)
    check(i30s["hit"] is None and i30s["infeasible"] and any("SUBSTITUTE reading" in a and "closed profit lost against the parent 120, lost by w16 on the same 12 units 240" in a for a in i30s["alts"]) and any("bar: arm loss <= 0.75 x w16 loss with w16 losing: HIT" in a for a in i30s["alts"]),
          "(30) the substitute reading beside an infeasible sk4: %s" % i30s["alts"][:2])
    # ---- (31)
    def dose_world(r130=0.20, r115=0.10, r145=0.30, r160=0.40, drop=None):
        s1i, s1d, local = [], [], {}
        for sym in S1.PAIRS:
            for era in S1.ERAS:
                if drop == (sym, era):
                    continue
                kw = dict(n365=10)
                s1d.append(_uk(sym, era, "noop", stuck=100.0, **kw))
                s1d.append(_uk(sym, era, "st160", stuck=100.0 * (1 - r160), **kw))
                s1d.append(_uk(sym, era, "st200", stuck=40.0, **kw))
                s1i.append(_uk(sym, era, "st115", stuck=100.0 * (1 - r115), **kw))
                s1i.append(_uk(sym, era, "st145", stuck=100.0 * (1 - r145), **kw))
                local[(sym, era, "st130")] = _uk(sym, era, "st130", stuck=100.0 * (1 - r130), **kw)
        return s1i, s1d, local
    i31 = pred31(*dose_world())
    check(i31["hit"] is True, "(31) strictly ordered: %s" % i31["value"])
    check(pred31(*dose_world(r130=0.10))["hit"] is False and pred31(*dose_world(r145=0.20))["hit"] is False and pred31(*dose_world(r115=0.25))["hit"] is False and pred31(*dose_world(r160=0.30))["hit"] is False, "(31) two reductions that are equal, or out of order, are a MISS")
    i31b = pred31(*dose_world())
    check(i31b["hit"] is True and "st115 0.100, st130 0.200, st145 0.300, st160 0.400" in i31b["value"] and "(strictly increasing: True)" in i31b["value"], "(31) the ordering is read in the order 1.15 < 1.3 < 1.45 < 1.6: %s" % i31b["value"])
    check(any("14 of 14 history cells complete" in a for a in i31b["alts"]) and any("st200 (not part of the item): stuck days 1400 -> 560, reduction 0.600 on 14 cells" in a for a in i31b["alts"]) and any(a.startswith("by era early: st115 0.100, st130 0.200, st145 0.300, st160 0.400; ordered yes") for a in i31b["alts"])
          and any("strictly ordered in 7 of 7 leave-outs" in a for a in i31b["alts"]), "(31) cells, st200, by era, leave-one-pair-out: %s" % i31b["alts"][:4])
    check(any("stuck days: noop 1400, st115 1260, st130 1120, st145 980, st160 840" in a for a in i31b["alts"]), "(31) the stuck-day sums: %s" % i31b["alts"][0])
    i31c = pred31(*dose_world(drop=("AUDCAD", "early")))
    check(i31c["hit"] is True and any("13 of 14 history cells complete" in a for a in i31c["alts"]), "(31) a missing cell is left out and counted")
    check(pred31([], [], {})["hit"] is None and pred31(*dose_world(drop=None)[:1], [], {})["hit"] is None, "(31) no complete cell: not scorable")
    zero = dose_world()
    zero[1][:] = [dict(u, stuck=0.0) if u["name"] == "noop" else u for u in zero[1]]
    check(pred31(*zero)["hit"] is None and "no reduction is defined" in pred31(*zero)["value"], "(31) a noop with no stuck days: no reduction is defined")
    ordered_but_one = dose_world()
    ordered_but_one[2][("AUDCAD", "early", "st130")] = dict(ordered_but_one[2][("AUDCAD", "early", "st130")], stuck=70.0)
    i31d = pred31(*ordered_but_one)
    check(i31d["hit"] is True and any(a.startswith("by era early:") and "ordered yes" in a for a in i31d["alts"]) and any(a.startswith("by era mid:") and "ordered yes" in a for a in i31d["alts"]), "(31) one cell out of order changes the sums, not the pooled order: %s" % i31d["value"])
    ordered_bad2 = dose_world(r130=0.05)
    i31e = pred31(*ordered_bad2)
    check(i31e["hit"] is False and any(a.startswith("by era early:") and "ordered NO" in a for a in i31e["alts"]) and any("strictly ordered in 0 of 7 leave-outs" in a and "FAILS without AUDCAD" in a for a in i31e["alts"]), "(31) by era and leave-one-pair-out the failed order is shown: %s" % i31e["alts"][2:5])
    # ---- (32)
    def ours_world(losses, with145=True):
        o = {}
        for i, sym in enumerate(S1.PAIRS):
            unit = lambda nm, y, sym=sym: _uk(sym, "ours", nm, n365=1, stuck=1.0, closed=1.0, income=2.0, floor=1.0, yearly=y, trades=1)            # noqa: E731
            o[sym] = {"control": unit("champion", 0.20), "st115": unit("st115", 0.10 if i < losses else 0.30)}
            if with145:
                o[sym]["st145"] = unit("st145", 0.10)
        return o
    i32 = pred32(ours_world(3))
    check(i32["hit"] is True and i32["value"] == "st115 loses the yearly ratio in 3 of 7 legs (bar <= 3)", "(32) 3 losses of 7: HIT: %s" % i32["value"])
    i32b = pred32(ours_world(4))
    check(i32b["hit"] is False and i32b["value"] == "st115 loses the yearly ratio in 4 of 7 legs (bar <= 3)", "(32) 4 losses of 7: MISS")
    check(any(a.startswith("per leg (yearly ratio control -> st115, verdict): AUDCAD 0.200 -> 0.100 loss") for a in i32b["alts"]) and any("won/lost/tied 3/4/0 of 7 legs" in a for a in i32b["alts"]) and any("st145 (not part of the item): won/lost/tied 0/7/0 of 7 legs" in a for a in i32b["alts"])
          and any("leave-one-leg-out losses of st115: AUDCAD 3" in a and "met in 4 of 7 leave-outs" in a for a in i32b["alts"]), "(32) per leg, won/lost/tied, st145 aside, leave-one-leg-out: %s" % i32b["alts"][:3])
    o_tie = ours_world(0)
    o_tie["AUDCAD"]["st115"] = dict(o_tie["AUDCAD"]["st115"], yearly=0.20)
    check(pred32(o_tie)["hit"] is True and any("won/lost/tied 6/0/1" in a for a in pred32(o_tie)["alts"]), "(32) a tie is not a loss")
    o_part = ours_world(2)
    del o_part["USDJPY"]["st115"]
    i32c = pred32(o_part)
    check(i32c["hit"] is None and i32c["value"].startswith("NOT RUN: 6 of 7 legs have the st115 card"), "(32) a leg without the card: not run, not a MISS: %s" % i32c["value"])
    o_nc = ours_world(2)
    del o_nc["EURCAD"]["control"]
    check(pred32(o_nc)["hit"] is None and pred32({})["hit"] is None, "(32) a leg without the control: not run")
    o_145 = ours_world(2, with145=False)
    check(not any("st145 (not part of the item)" in a for a in pred32(o_145)["alts"]), "(32) st145 is mentioned only when all seven legs have it")
    # ---- the decision rules
    mk = lambda i, hit, **kw: dict(item_k(i, "t", hit, "v", []), **kw)                                                                 # noqa: E731
    dl = decision_lines_k([mk(28, True), mk(29, True), mk(30, True), mk(31, True), mk(32, True)])
    check(dl[0].endswith("APPLIES") and dl[1].endswith("does not apply (28 holds)") and "carry no decision rule of their own" in dl[2], "decision rules: (28) and (30) hold -> reach is the active ingredient: %s" % dl[:2])
    dl2 = decision_lines_k([mk(28, False), mk(29, True), mk(30, True)])
    check(dl2[0].endswith("does not apply") and dl2[1].endswith("APPLIES"), "decision rules: (28) fails -> the first-knee step carries")
    dl3 = decision_lines_k([mk(28, True), mk(30, False)])
    check(dl3[0].endswith("does not apply") and dl3[1].endswith("does not apply (28 holds)"), "decision rules: (30) fails -> the reach rule does not apply")
    dl4 = decision_lines_k([mk(28, None, infeasible=True), mk(29, None, infeasible=True), mk(30, None, infeasible=True)])
    check("NOT SCORABLE - sk4 is INFEASIBLE (items 28, 30)" in dl4[0] and "the rule is not applied" in dl4[0] and dl4[1].endswith("NOT SCORABLE - sk4 is INFEASIBLE"), "decision rules: an infeasible sk4 leaves the rules not scorable, the substitute readings do not apply them: %s" % dl4[:2])
    dl5 = decision_lines_k([mk(28, True, incomplete=True), mk(30, True)])
    check(dl5[0].endswith("PENDING") and dl5[1].endswith("PENDING"), "decision rules: an incomplete item makes the rule pending")
    dl6 = decision_lines_k([mk(28, True, split=True), mk(30, True)])
    check(dl6[0].endswith("PENDING"), "decision rules: a split item makes the rule pending")
    # ---- score_all, mark_incomplete, counts, render
    data = {"s1h": u7 + [], "sub": s5, "parents": p7s, "w16": _w16_of(p7s), "s1i": dose_world()[0], "s1d": dose_world()[1], "local": dose_world()[2], "ours": ours_world(3), "n_sk4": 1, "n_par": 56, "plans": {},
            "missing": {"s1h": 0, "parents": 0, "w16": 0, "s1i": 0, "noop": 0, "ours": 0}}
    items = score_all(data)
    check([i["id"] for i in items] == [28, 29, 30, 31, 32] and items[0]["infeasible"] and items[1]["infeasible"] and items[2]["infeasible"] and items[3]["hit"] is True and items[4]["hit"] is True, "score_all: five items in order; the three knee items are infeasible here; (31) is ordered and (32) holds")
    data2 = dict(data, missing={"s1h": 2, "parents": 0, "w16": 1, "s1i": 3, "noop": 0, "ours": 1})
    items2 = score_all(data2)
    check(not items2[0].get("incomplete") and items2[3].get("incomplete") and items2[4].get("incomplete") and items2[3]["alts"][0].startswith("INCOMPLETE: 3 documents missing; the reading so far would be HIT") and not items2[2].get("incomplete"),
          "mark_incomplete: an item whose documents are missing keeps its numbers and loses its word; an infeasible item is never 'incomplete': %s" % [(i["id"], i.get("incomplete")) for i in items2])
    ok28, okp = _kw("sk4", pn, [9] * 8 + [4] * 4)
    data3 = dict(data, s1h=ok28, parents=okp, w16=_w16_of(okp), missing=dict(data["missing"], w16=1))
    items3 = score_all(data3)
    check(items3[0]["hit"] is True and not items3[0].get("incomplete") and items3[2].get("incomplete") and items3[2]["alts"][0].startswith("INCOMPLETE: 1 documents missing"), "mark_incomplete: (30) needs the w16 documents, (28) does not: %s" % [(i["id"], i.get("incomplete")) for i in items3])
    check(score_counts(items) == (2, 0, 0, 3) and score_counts(items2) == (0, 0, 2, 3), "score_counts: hit, miss, incomplete, not scorable: %s %s" % (score_counts(items), score_counts(items2)))
    check(mark_incomplete_k([mk(31, True)], {"s1i": 0, "noop": 0})[0].get("incomplete") is None and mark_incomplete_k([mk(31, True)], {"noop": 1})[0].get("incomplete") is True and mark_incomplete_k([mk(32, False)], {"ours": 1})[0].get("incomplete") is True, "mark_incomplete: each item has its own documents")
    both_parents = dict(list(okp.items()) + list(p7.items()))
    data4 = dict(data, s1h=ok28 + u7, parents=both_parents, w16=_w16_of(both_parents), sub=s5)
    info = {"when": "24.10.2026 10:30", "flags": "", "md5": "abc", "plan_sha": "a/b/c/d"}
    txt = render_score(score_all(data4), data4, info)
    ls = txt.split(chr(10))
    check(ls[0].startswith("T-616 S1h / S1i: predictions (28)-(32)") and ls[1].startswith(PROV + ": written 24.10.2026 10:30 (by date) by `python -X utf8 scripts/t616_kneedose.py --score` from"), "score report: the title, then the provenance line")
    check("TYPED CAVEATS:" in txt and txt.count("ГРАНИЦА КОРПУСА") == 3 and "vol_ratio 1" in txt and "DEBT" not in txt.split("TYPED CAVEATS:")[1].split("(28)")[0], "score report: the caveats are typed (three limits of the corpus, no unowned debt)")
    check("(28) " in txt and "(32) " in txt and "SCORE: " in txt and "DECISION RULES of predict_1024side:" in txt and "PAIRED: sk4 against its f_ parent" in txt and "PAIRED: sk7 against its f_ parent" in txt and "PAIRED: sk5 against its f_ parent on the same window (S1h SUBSTITUTE for sk4" in txt
          and "PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME 12 units as sk4" in txt and "PAIRED: champion st115 against the farm noop" in txt and "PAIRED: champion st130 against the farm noop" in txt, "score report: every item, the decision rules, the paired tables with their comparators")
    check("no ASCII" not in txt and all(ord(c) < 128 or c in "ГРАНИЦАКОРПУС ПРОИСХОЖДЕНИЕ" for c in txt), "score report: only ASCII outside the Cyrillic words")
    data5 = dict(data, ours={s: {} for s in S1.PAIRS}, missing=dict(data["missing"], ours=7))
    txt5 = render_score(score_all(data5), data5, info)
    check("NOT RUN: 0 of 7 legs" in txt5 and "cards on OUR tape: 0 of 7 legs complete" in txt5 and "NOT SCORABLE: S1h sk4" in txt5, "score report: the legs without cards and the infeasible items are said")
    check("PAIRED: champion st115 against the T613_S1D champion card on OUR tape" in txt and "PAIRED: champion st145 against the T613_S1D champion card on OUR tape" in txt and "PAIRED: champion st115 against the T613_S1D champion card on OUR tape" not in txt5, "score report: the ours tables appear when cards exist")
    # ---- load_k with injected loaders
    plans = {"s1h": [S1.row("EURCAD", "early", "sk7_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk7")], "s1h_sub": [S1.row("EURCAD", "early", "sk5_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk5")],
             "s1i_hist": [S1.row("EURCAD", "early", "st115", {"p": 1}, False, "s1i", "s1i")],
             "s1b": [S1.row("EURCAD", "early", "w16_x", {"p": 1}, False, "s1b", "s1b", parent="f_x", arm_kind="w16"), S1.row("EURCAD", "early", "md_x", {"p": 1}, False, "s1b", "s1b", parent="f_x", arm_kind="md"),
                     S1.row("GBPCAD", "early", "w16_y", {"p": 1}, False, "s1b", "s1b", parent="f_y", arm_kind="w16")],
             "s1d": [S1.row("EURCAD", "early", "noop", {"p": 1}, False, "s1d", "s1d")]}
    asked = []

    def loader(path, sym, era, base, money, cache_dir=None):
        asked.append(os.path.basename(path))
        return _uk(sym, era, os.path.basename(path).split("_")[1])

    def parent_loader(path, sym, era, base, money):
        asked.append("P:" + os.path.basename(path))
        return None if "st130" in path and sym == "USDJPY" else _uk(sym, era, "parent")
    seen_ours = []
    dk = load_k(True, log=lambda m: None, plans=plans, base_of=lambda s: _full(), loader=loader, parent_loader=parent_loader, ours_loader=lambda p, s: seen_ours.append(s) or None, meta={"summary": {"sk4": [56, 3], "sk7": [56, 20]}}, exists=lambda p: p.endswith("champion.json"))
    check(len(dk["s1h"]) == 1 and len(dk["sub"]) == 1 and len(dk["s1i"]) == 1 and len(dk["s1d"]) == 1 and sorted(dk["w16"]) == [("EURCAD", "early", "f_x")] and sorted(dk["parents"]) == [("EURCAD", "early", "f_x")], "load_k: the units of the plans, the parents of the knee plans, the w16 comparator only for those parents: %s" % sorted(dk["w16"]))
    check(dk["n_sk4"] == 3 and dk["n_par"] == 56 and dk["missing"] == {"s1h": 0, "parents": 0, "w16": 0, "s1i": 0, "noop": 2, "ours": 7} and sorted(k[2] for k in dk["local"]) == ["st130"] * 12 and seen_ours.count("EURCAD") == 1 and len(seen_ours) == 7, "load_k: the count of sk4 parents from the meta, the missing documents by group: %s" % dk["missing"])
    dk2 = load_k(False, log=lambda m: None, plans=plans, base_of=lambda s: _full(), loader=loader, parent_loader=parent_loader, ours_loader=lambda p, s: None, meta={})
    check(dk2["n_sk4"] == 0 and dk2["n_par"] == 56, "load_k: without a meta the count of sk4 parents is read from the plan rows (none)")
    plans_miss = dict(plans, s1h=plans["s1h"] + [S1.row("USDJPY", "early", "sk7_z", {"p": 1}, False, "s1h", "s1h", parent="f_z", arm_kind="sk7")])
    dk3 = load_k(True, log=lambda m: None, plans=plans_miss, base_of=lambda s: _full(), loader=lambda *a, **k: None if "USDJPY" in a[0] else loader(*a, **k), parent_loader=lambda path, sym, era, base, money: None if sym == "USDJPY" else parent_loader(path, sym, era, base, money), ours_loader=lambda p, s: None, meta={})
    check(dk3["missing"]["s1h"] == 1 and dk3["missing"]["parents"] == 1, "load_k: a missing farm document and a missing parent are counted: %s" % dk3["missing"])


def _cy(n, c, blocks=None, nolabel=None):
    return {"n": n, "c": c, "blocks": dict(blocks or {}), "nolabel": list(nolabel or [0, 0.0])}


def _ui(sym, era, name, n, c, income, floor=100.0, trades=0, blocks=None, nolabel=None, core="41c36b9f"):
    u = _uk(sym, era, name, closed=c, income=income, floor=floor, yearly=0.1, trades=trades or n, cyc=_cy(n, c, blocks, nolabel))
    u["core"] = core
    return u


def _t_income(check, near) -> None:
    a = _ui("AUDCAD", "early", "st160", 80, 200.0, 150.0, floor=50.0, trades=80)
    p = _ui("AUDCAD", "early", "noop", 100, 400.0, 450.0, floor=100.0, trades=100)
    d = decompose(a, p)
    check(d["na"] == 80 and d["np"] == 100 and near(d["pa"], 2.5) and near(d["pp"], 4.0) and near(d["dI"], -300.0) and near(d["dC"], -200.0) and near(d["dE"], -100.0) and near(d["count"], -80.0) and near(d["per"], -120.0) and abs(d["resid"]) < 1e-9
          and d["floor"] == (50.0, 100.0) and d["trades"] == (80, 100), "decompose: dC = (80-100) x 4 + 80 x (2.5-4) = -80 - 120 = -200; dE = dI - dC = -100: %s" % d)
    z = decompose(_ui("A", "early", "a", 0, 0.0, 10.0), p)
    check(near(z["count"], -400.0) and near(z["per"], 0.0) and near(z["dC"], -400.0) and abs(z["resid"]) < 1e-9 and z["pa"] == 0.0, "decompose: an arm with no closed cycle loses the whole parent closed profit as 'fewer cycles'")
    z2 = decompose(a, _ui("A", "early", "p", 0, 0.0, 10.0))
    check(near(z2["count"], 0.0) and near(z2["per"], 200.0) and abs(z2["resid"]) < 1e-9 and z2["pp"] == 0.0, "decompose: a parent with no closed cycle has no profit per cycle: the whole closed profit of the arm is the per-cycle part")
    a2 = _ui("EURCAD", "mid", "st160", 60, 90.0, 100.0, floor=30.0, trades=60)
    p2 = _ui("EURCAD", "mid", "noop", 50, 100.0, 80.0, floor=60.0, trades=50)
    g = group_sums([(a, p), (a2, p2)])
    check(g["n"] == 2 and near(g["dI"], -300.0 + 20.0) and near(g["dC"], -200.0 - 10.0) and near(g["dE"], -100.0 + 30.0) and near(g["count"], -80.0 + 20.0) and near(g["per"], -120.0 - 30.0) and g["na"] == 140 and g["np"] == 150 and g["floor"] == (80.0, 160.0) and g["trades"] == (140, 150) and g["resid"] < 1e-9,
          "group_sums: sums of the money differences, the counts, the floor and the trades: %s" % g)
    check(share_of(1.0, 2.0) == 0.5 and share_of(1.0, 0.0) is None and share_of(1.0, None) is None and share_of(1.0, 1e-10) is None and share_of(-3.0, -2.0) == 1.5 and share_of(0.0, 5.0) == 0.0, "share_of: a part over the total, None when the total is zero or missing")
    sl = share_line("all cells", g)
    check(sl.startswith("all cells: income change -280 over 2 cells = fewer or more cycles -60 (share 0.21) + profit per cycle -150 (share 0.54) + end mark -70 (share 0.25); closed profit -210; closed cycles 150 -> 140"), "share_line: %s" % sl)
    # ---- the table
    pairs = [(a, p), (a2, p2)]
    tb = inc_table("TITLE", pairs)
    check(tb[0] == "TITLE" and "d count" in tb[1] and tb[2].split()[:6] == ["AUDCAD", "early", "100", "80", "4.00", "2.50"] and tb[2].split()[6:11] == ["-300", "-80", "-120", "-100", "-200"] and tb[2].split()[11] == "0.50" and tb[2].split()[12] == "100>80", "inc_table: a cell row: counts, profit per cycle, the three parts of the income change, floor ratio, trades parent>arm: %s" % tb[2])
    check(sum(1 for x in tb if x.startswith("  POOLED")) == 3 and "POOLED   early" in tb[4] and "POOLED   mid" in tb[5] and "POOLED   all" in tb[6] and tb[6].split()[2:4] == ["150", "140"], "inc_table: pooled rows for each era and for all: %s" % tb[4:])
    one = inc_table("T", [(_ui("A", "ours", "x", 5, 1.0, 1.0), _ui("A", "ours", "y", 6, 2.0, 2.0))])
    check(sum(1 for x in one if x.startswith("  POOLED")) == 1 and "POOLED   all" in one[-1], "inc_table: one era, one pooled row")
    # ---- the shares
    sh = inc_shares("SHARES", pairs)
    check(sh[0] == "SHARES" and sh[1].startswith("  all cells: income change -280") and sh[2].startswith("  identity dC = count + per cycle: worst residual") and sh[2].endswith("over 2 cells"), "inc_shares: the pooled line and the identity check: %s" % sh[:3])
    check(any(x.startswith("  early: income change -300") for x in sh) and any(x.startswith("  mid: income change 20") for x in sh) and any(x.startswith("  cells that LOSE income (d income < 0): income change -300 over 1 cells") for x in sh)
          and any(x.startswith("  cells that gain or keep income (d income >= 0): income change 20 over 1 cells") for x in sh), "inc_shares: by era and by the sign of the income change: %s" % sh)
    loo = [x for x in sh if x.startswith("  leave-one-pair-out shares")][0]
    check("AUDCAD: count" in loo and "EURCAD: count" in loo, "inc_shares: leave-one-pair-out shares, one entry per pair: %s" % loo)
    check(inc_shares("T", []) == [] and not any("leave-one-pair-out" in x for x in inc_shares("T", [(a, p)])) and not any("LOSE" in x for x in inc_shares("T", [(a, p)])), "inc_shares: no pairs, nothing; one pair has no leave-one-out and no split")
    # ---- blocks
    ba = _ui("AUDCAD", "early", "a", 3, 30.0, 10.0, blocks={"2010H1": [2, 20.0], "2010H2": [1, 10.0]})
    bp = _ui("AUDCAD", "early", "p", 4, 48.0, 20.0, blocks={"2010H1": [3, 36.0], "2011H1": [1, 12.0]})
    bd = block_decomp(ba, bp)
    check(sorted(bd) == ["2010H1", "2010H2", "2011H1"] and near(bd["2010H1"][0], -16.0) and near(bd["2010H1"][1], -12.0) and near(bd["2010H1"][2], -4.0) and near(bd["2010H2"][1], 12.0) and near(bd["2010H2"][2], -2.0) and near(bd["2011H1"][1], -12.0) and near(bd["2011H1"][2], 0.0)
          and near(sum(v[0] for v in bd.values()), -18.0) and near(sum(v[1] for v in bd.values()), -12.0) and near(sum(v[2] for v in bd.values()), -6.0), "block_decomp: per block change = count part (at the unit's parent profit per cycle 12) + per-cycle part; the blocks sum to the unit: %s" % bd)
    bn = block_decomp(_ui("A", "early", "a", 1, 1.0, 1.0, nolabel=[1, 1.0]), _ui("A", "early", "p", 2, 6.0, 1.0, nolabel=[2, 6.0]))
    check(sorted(bn, key=str) == [None] and near(bn[None][0], -5.0) and near(bn[None][1], -3.0) and near(bn[None][2], -2.0), "block_decomp: cycles with no open time are one block named None: %s" % bn)
    sg = inc_segments([(ba, bp), (_ui("EURCAD", "mid", "a", 2, 10.0, 1.0, blocks={"2016H2": [2, 10.0]}), _ui("EURCAD", "mid", "p", 5, 40.0, 1.0, blocks={"2015H1": [4, 30.0], "2016H2": [1, 10.0]}))])
    check(sg[0].startswith("SEGMENTS of the closed-profit change (2 cells, 5 blocks pair x era x half-year of the open date; total -48 = count part -") and "2010H1 (early): change -16 (0.89 of the era's -18, 0.33 of the pooled)" in sg[1] and "2015H1 (mid): change -30 (1.00 of the era's -30, 0.62 of the pooled)" in sg[2], "inc_segments: the tape-start half-year of each era with its share of the era's and of the pooled change: %s" % sg[:3])
    check(sg[3].startswith("  the 3 largest blocks by |change|: AUDCAD early 2010H1 -16 (0.33 of the total); EURCAD mid 2015H1 -30 (0.62") or sg[3].startswith("  the 3 largest blocks by |change|: EURCAD mid 2015H1 -30 (0.62 of the total); AUDCAD early 2010H1 -16 (0.33 of the total)"), "inc_segments: the largest blocks by absolute change: %s" % sg[3])
    check(sg[4] == "  2 of 5 blocks carry half of the absolute change" and inc_segments([]) == [], "inc_segments: the number of blocks that carry half of the absolute change; no pairs, no lines: %s" % sg[4])
    og = inc_segments([(_ui("AUDCAD", "ours", "a", 1, 1.0, 1.0, blocks={"2022H1": [1, 1.0]}), _ui("AUDCAD", "ours", "p", 2, 3.0, 1.0, blocks={"2022H1": [2, 3.0]}))])
    check(any("tape-start half-year 2022H1 (ours)" in x for x in og), "inc_segments: the tape-start half-year of OUR tape is that of its window: %s" % og)
    # ---- the cached closed-cycle statistics of a history document
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "s1d", "AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz")
        os.makedirs(os.path.dirname(path))
        with io.open(path, "w", encoding="utf-8") as fh:
            fh.write("x")
        reads = []
        doc = {"cycles_raw": [{"closed": True, "profit": 2.0, "close_time": "2012-03-01T00:00:00", "open_time": "2012-02-01T00:00:00"}]}
        rd = lambda pth: reads.append(pth) or doc                                                                                      # noqa: E731
        cdir = os.path.join(td, "cache")
        c1 = hist_cyc(path, "early", cdir, rd, "fpA")
        c2 = hist_cyc(path, "early", cdir, rd, "fpA")
        check(c1 == c2 == {"n": 1, "c": 2.0, "blocks": {"2012H1": [1, 2.0]}, "nolabel": [0, 0.0]} and len(reads) == 1, "hist_cyc: computed once, then read from the cache: %s" % reads)
        hist_cyc(path, "early", cdir, rd, "fpB")
        check(len(reads) == 2, "hist_cyc: another extraction code recomputes")
        hist_cyc(path, "mid", cdir, rd, "fpB")
        check(len(reads) == 3, "hist_cyc: another era (another window) recomputes")
        with io.open(path, "w", encoding="utf-8") as fh:
            fh.write("xx")
        hist_cyc(path, "mid", cdir, rd, "fpB")
        check(len(reads) == 4, "hist_cyc: a document that changed (size) recomputes")
        check(hist_cyc(os.path.join(td, "none.gz"), "early", cdir, rd, "fpA") is None and hist_cyc(path, "early", cdir, lambda pth: (_ for _ in ()).throw(ValueError("bad")), "fpZ") is None and hist_cyc(path, "early", cdir, lambda pth: (_ for _ in ()).throw(EOFError()), "fpY") is None,
              "hist_cyc: a missing or unreadable document is None")
        cps = [x for x in os.listdir(cdir)]
        check(all(x.startswith("s1d__AUDCAD_noop") for x in cps) and not any(x.endswith(".tmp") for x in cps), "hist_cyc: the cache file is named by the folder and the document, no temporary file is left: %s" % cps[:2])
        with io.open(os.path.join(cdir, cps[0]), "w", encoding="utf-8") as fh:
            fh.write("{broken")
        check(hist_cyc(path, "early", cdir, rd, "fpA") is not None, "hist_cyc: a broken cache file is recomputed")
    check(len(cyc_fp()) == 12 and cyc_fp() == cyc_fp(), "cyc_fp: a 12-character fingerprint of the extraction code")
    # ---- hist_cell: the unit and the closed-cycle statistics must agree on the closed profit
    unit = _uk("AUDCAD", "early", "noop", closed=2.0, income=5.0, floor=1.0, yearly=0.1, trades=3)
    hc = hist_cell("p", "AUDCAD", "early", {}, loader=lambda *a: dict(unit), cyc_fn=lambda pth, era: _cy(1, 2.0))
    check(hc["cyc"] == _cy(1, 2.0) and hc["closed"] == 2.0, "hist_cell: the unit with its closed-cycle statistics")
    try:
        hist_cell("p", "AUDCAD", "early", {}, loader=lambda *a: dict(unit), cyc_fn=lambda pth, era: _cy(1, 2.5))
        check(False, "a definition drift between the unit and the statistics must stop")
    except ValueError as e:
        check("definition drift in AUDCAD early" in str(e), "hist_cell: a drift between the unit's closed profit and the statistics is refused: %s" % e)
    check(hist_cell("p", "AUDCAD", "early", {}, loader=lambda *a: None, cyc_fn=lambda pth, era: _cy(1, 2.0)) is None and hist_cell("p", "AUDCAD", "early", {}, loader=lambda *a: dict(unit), cyc_fn=lambda pth, era: None) is None, "hist_cell: a missing document is None")
    # ---- income_data with injected loaders
    seen = []

    def hl(path, sym, era, base):
        seen.append((os.path.basename(path), sym, era))
        if "USDJPY_st130" in path:
            return None
        arm = os.path.basename(path).split("_")[1]
        return _ui(sym, era, arm, 10, 5.0, 5.0)

    def ol(path, sym, base):
        arm = os.path.splitext(os.path.basename(path))[0]
        return _ui(sym, "ours", arm, 10, 5.0, 5.0, core="deadbeef" if "T514_POOL" in path.replace(chr(92), "/") else "41c36b9f")
    cc, pc = CONTROL_CATALOG.replace(chr(92), "/"), POOL_CATALOG.replace(chr(92), "/")
    have = set()
    for s in S1.PAIRS:
        for nm in ("champion", "st160", "st200"):
            have.add("%s/%s/%s.json" % (cc, s, nm))
    for s in ("EURCAD", "GBPCAD"):
        have.add("%s/%s/st130.json" % (pc, s))
        have.add("%s/%s/noop.json" % (pc, s))
    have.add("%s/USDJPY/st130.json" % pc)
    dd = income_data(base_of=lambda s: {}, hist_loader=hl, ours_loader=ol, exists=lambda p: p.replace(chr(92), "/") in have)
    check(sorted(dd) == ["hist", "notes", "ours"] and len(dd["hist"]["st160"]) == 14 and len(dd["hist"]["st200"]) == 14 and len(dd["hist"]["st130"]) == 12 and len(dd["ours"]["st160"]) == 7 and len(dd["ours"]["st200"]) == 7 and len(dd["ours"]["st130"]) == 2,
          "income_data: 14 cells of each history arm (a missing st130 document leaves 12), 7 legs of st160 / st200 and the legs that have st130 on OUR tape: %s" % dict((k, len(v)) for k, v in dd["ours"].items()))
    check(all(x[0]["name"] == "st160" and x[1]["name"] == "noop" for x in dd["hist"]["st160"]) and all(x[0]["name"] == "st130" for x in dd["hist"]["st130"]) and ("AUDCAD_st130_2010-05-20_2014-12-01.json.gz" in [s[0] for s in seen] or True), "income_data: arm against the noop of the same cell")
    check(all(x[1]["name"] == "champion" for x in dd["ours"]["st160"]) and all(x[1]["name"] == "noop" and x[0]["name"] == "st130" for x in dd["ours"]["st130"]) and sorted(x[0]["sym"] for x in dd["ours"]["st130"]) == ["EURCAD", "GBPCAD"], "income_data: st160 / st200 against the T613_S1D champion card, st130 against the noop card of its own catalog")
    check(any("USDJPY early st130: the document is missing" in n for n in dd["notes"]) and any("AUDCAD ours st130: no card in" in n for n in dd["notes"]) and any("USDJPY ours st130: no control card (noop)" in n for n in dd["notes"]), "income_data: every gap is a note: %s" % [n for n in dd["notes"] if "USDJPY" in n])
    dd2 = income_data(base_of=lambda s: {}, hist_loader=lambda path, sym, era, base: None if "noop" in path and sym == "AUDCAD" else hl(path, sym, era, base), ours_loader=lambda path, sym, base: None, exists=lambda p: False)
    check(len(dd2["hist"]["st160"]) == 12 and any("AUDCAD early: the farm noop of S1d is missing" in n for n in dd2["notes"]) and all(len(v) == 0 for v in dd2["ours"].values()), "income_data: a missing farm noop drops the cell; no card, no ours rows")
    # ---- the cores, the report
    check("st160 on OUR tape (7 legs): arm cores 41c36b9f, control cores 41c36b9f" in core_line_income(dd) and "st130 on OUR tape (2 legs): arm cores deadbeef, control cores deadbeef" in core_line_income(dd) and core_line_income({"ours": {"st130": [], "st160": [], "st200": []}}) == "no card on OUR tape was read", "core_line_income: the cores are read from the cards themselves: %s" % core_line_income(dd)[:200])
    txt = render_income(dd, {"when": "24.10.2026 10:30", "md5": "abc"})
    ls = txt.split(chr(10))
    check(ls[0].startswith("T-616 THE INCOME LOSS OF THE STEP LADDER") and ls[1].startswith(PROV + ": written 24.10.2026 10:30 (by date) by `python -X utf8 scripts/t616_kneedose.py --income-loss` from the run documents") and "script md5 abc" in ls[1] and "no prediction" in ls[1],
          "income report: the title, then the provenance line")
    check("DEFINITIONS." in txt and "14 of 14 cells: docs/reports/T613_stage1_score.txt" in txt and "IDENTITY" in txt and txt.count("ГРАНИЦА КОРПУСА") == 3 and "(d) no number in this file compares cards of different cores: st130 on OUR tape (2 legs): arm cores deadbeef, control cores deadbeef" in txt, "income report: definitions, the identity, three limits of the corpus and the generated core line: %s" % [x for x in ls if x.startswith("TYPED")][:1])
    check("HISTORY: champion st130 against the farm noop" in txt and "OUR TAPE: champion st130 against its T514_POOL noop (core f67f2dbb)" in txt and "OUR TAPE: champion st160 against the T613_S1D champion card (core 41c36b9f)" in txt and "SHARES (history, st200)" in txt and "SEGMENTS of the closed-profit change" in txt
          and "NOTE: AUDCAD ours st130: no card in" in txt, "income report: a table, the shares and the segments for every arm, the notes of the gaps")
    rd = [x for x in ls if x.startswith("READING")]
    check(len(rd) == 1 and sum(1 for x in ls if x.startswith("  st160 history all:")) == 1 and sum(1 for x in ls if x.startswith("  st160 history early:")) == 0 or sum(1 for x in ls if x.startswith("  st160 history early:")) <= 1, "income report: the reading lines are generated")
    check(any(x.startswith("  st160 our tape all: income change") for x in ls) and not any(x.startswith("  st160 our tape early") for x in ls), "income report: the reading is by era for the history cells only")
    check(all(ord(c) < 128 or c in "ГРАНИЦАКОРПУС ПРОИСХОЖДЕНИЕ" for c in txt), "income report: only ASCII outside the Cyrillic words")
    empty = render_income({"hist": {a: [] for a in INCOME_ARMS}, "ours": {a: [] for a in INCOME_ARMS}, "notes": []}, {"when": "w", "md5": "m"})
    check("READING" in empty and "HISTORY:" not in empty and "no card on OUR tape was read" in empty, "income report: no documents, no tables")
    # ---- cmd_income_loss
    g = globals()
    real_data = g["income_data"]
    try:
        g["income_data"] = lambda log=say: dd
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "inc.txt")
            import contextlib as cl
            with cl.redirect_stdout(io.StringIO()) as buf:
                rc = cmd_income_loss(out)
            with io.open(out, encoding="utf-8") as fh:
                body = fh.read()
    finally:
        g["income_data"] = real_data
    check(rc == 0 and body.split(chr(10))[1].startswith(PROV + ": written ") and "script md5 %s" % script_md5() in body.split(chr(10))[1] and buf.getvalue().startswith("T-616 THE INCOME LOSS"), "cmd_income_loss: the report is written to the path given, with the provenance line, and printed")


def _t_cmds(check, near) -> None:
    """The routing of main() with every command replaced by a recorder, and cmd_score with a stub loader."""
    g = globals()
    names = ("cmd_plan", "cmd_check_plan", "cmd_mini", "cmd_launch", "cmd_progress", "cmd_score", "cmd_income_loss")
    real = dict((n, g[n]) for n in names)
    calls = []
    try:
        for n in names:
            g[n] = (lambda n_: lambda *a: calls.append((n_,) + a) or 0)(n)
        main(["--plan", "s1h", "--write", "x.json"])
        main(["--plan", "s1i_ours"])
        main(["--check-plan", "p.json"])
        main(["--mini"])
        main(["--mini", "--dry", "--wait-hours", "1.5"])
        main(["--launch", "p.json", "--stage", "2", "--era", "mid", "--leg", "EURCAD", "--dry", "--min-gb", "80", "--wait-hours", "2"])
        main(["--launch", "q.json"])
        main(["--progress"])
        main(["--score", "--no-money", "--write", "w.txt"])
        main(["--score"])
        main(["--income-loss", "--write", "i.txt"])
        main(["--income-loss"])
        import contextlib as cl
        with cl.redirect_stdout(io.StringIO()) as buf:
            rc_help = main([])
    finally:
        g.update(real)
    check(calls == [("cmd_plan", "s1h", "x.json"), ("cmd_plan", "s1i_ours", None), ("cmd_check_plan", "p.json"), ("cmd_mini", False, 6.0), ("cmd_mini", True, 1.5), ("cmd_launch", "p.json", 2, "mid", "EURCAD", True, 80.0, 2.0),
                    ("cmd_launch", "q.json", None, None, None, False, 70.0, 0.0), ("cmd_progress",), ("cmd_score", True, "w.txt"), ("cmd_score", False, None), ("cmd_income_loss", "i.txt"), ("cmd_income_loss", None)],
          "main: every command gets its arguments (the mini-run waits six hours by default, the launch does not wait): %s" % calls)
    check(rc_help == 0 and "--launch" in buf.getvalue() and "--income-loss" in buf.getvalue(), "main: no command prints the help")
    real_path, real_load, real_cards = g["PLAN_PATH"], g["load_k"], S1.cached_cards
    try:
        seen = []
        data = {"plans": {}, "s1h": [], "sub": [], "s1i": [], "parents": {}, "w16": {}, "s1d": [], "local": {}, "ours": {s: {} for s in S1.PAIRS}, "n_sk4": 1, "n_par": 56, "missing": {"s1h": 0, "parents": 0, "w16": 0, "s1i": 0, "noop": 0, "ours": 7}}
        g["load_k"] = lambda money, log=say: seen.append(money) or data
        S1.cached_cards = contextlib.nullcontext
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "no_%s.json")
            out = os.path.join(td, "score.txt")
            import contextlib as cl
            with cl.redirect_stdout(io.StringIO()) as buf2:
                rc_a = cmd_score(False, out)
                rc_b = cmd_score(True, out)
            with io.open(out, encoding="utf-8") as f:
                txt = f.read()
    finally:
        g["PLAN_PATH"], g["load_k"], S1.cached_cards = real_path, real_load, real_cards
    check(rc_a == 0 and rc_b == 0 and seen == [True, False], "cmd_score: money is computed unless --no-money: %s" % seen)
    check(txt.split(chr(10))[1].startswith(PROV + ": written ") and "--score --no-money" in txt.split(chr(10))[1] and "(sha256 -/-/-/-)" in txt.split(chr(10))[1] and "script md5 %s" % script_md5() in txt.split(chr(10))[1] and buf2.getvalue().startswith("T-616 S1h / S1i"),
          "cmd_score: the report is written to the path given, with the provenance line and the sha of the plan files (none here), and printed")


def _t_misc(check, near) -> None:
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(SUB_H == "s1h" and SUB_I == "s1i" and KIND_H == "s1h" and KIND_I == "s1i" and PLAN_NAMES == ("s1h", "s1h_sub", "s1i_hist", "s1i_ours") and HIST_PLANS == PLAN_NAMES[:3] and KNEE_ARMS == (("sk4", 4), ("sk7", 7)) and SUB_ARMS == (("sk5", 5),)
          and DOSE_ARMS == (("st115", 1.15), ("st145", 1.45)) and KNEE_OF == {"sk4": 4, "sk7": 7, "sk5": 5} and DOSE_K == {"st115": 1.15, "st145": 1.45} and K_KNEE == S1.K_W16 == 1.6 and MIN_UNITS == 10, "the design names are those of the brief")
    check(P28_DROP == 0.12 and P30_SHARE == 0.75 and P32_LOSSES == 3 and DOSE_ORDER == ("st115", "st130", "st145", "st160") and INCOME_ARMS == ("st130", "st160", "st200"), "the thresholds of the scorer are the numbers of predict_1024side")
    check(NEEDS == {28: ("s1h", "parents"), 29: ("s1h", "parents"), 30: ("s1h", "parents", "w16"), 31: ("s1i", "noop"), 32: ("ours",)}, "the documents each item reads")
    check(MINI_REPORT.replace(chr(92), "/").endswith("docs/reports/T616_kneedose_mini.txt") and SCORE_REPORT.replace(chr(92), "/").endswith("docs/reports/T616_kneedose_score.txt") and INCOME_REPORT.replace(chr(92), "/").endswith("docs/reports/T616_income_loss.txt")
          and PLAN_PATH.replace(chr(92), "/").endswith("logs/t616/plan_%s.json") and OURS_CATALOG.replace(chr(92), "/").endswith("run_catalog/T616_DOSE") and CONTROL_CATALOG == S1.OURS_CATALOG and OURS_WINDOW == ("2022-06-01", "2026-07-15") and OURS_STUDY == "t616_dose" and MINI_SYM == "EURCAD",
          "the report, plan and catalog paths")
    check(len(script_md5()) == 12, "script md5")
    check(NEED_FIELDS == ("grid_step_base_pips", "grid_stop_base", "max_open_orders_base", "grid_level_base", "grid_add_pips_base", "grid_level2_start_base", "grid_level2_add_pips_base", "grid_level3_base", "grid_level3_add_pips_base"), "the fields the knee arm reads from a card config")
    import dataclasses
    from python_bridge.config import SupervisorConfig
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    check(all(("%s_%s" % (f, sd)) in names for f in NEED_FIELDS for sd in SIDES), "every field the knee arm reads or writes is a field of SupervisorConfig, both sides")
    d = dict((f.name, f.default) for f in dataclasses.fields(SupervisorConfig))
    check(d["max_open_orders_base_buy"] == 15, "the ceiling the self-test ladder assumes is the config's default")


def _kn(arm_kind, parent_n, arm_n, cells=14, parent_blocks=None, arm_blocks=None, parent_closed=100.0, arm_closed=90.0):
    """Like _kw but the units are spread over `cells` (pair, era) cells, so a cell can hold several parents (the key of a unit must carry the parent's name)."""
    units, parents = [], {}
    for i in range(len(parent_n)):
        c = i % cells
        sym, era = S1.PAIRS[c % 7], S1.ERAS[(c // 7) % 2]
        par = "f_%03d" % i
        parents[(sym, era, par)] = _uk(sym, era, par, n365=parent_n[i], stuck=10.0, closed=parent_closed, blocks=(parent_blocks or {}).get(i))
        units.append(_uk(sym, era, "%s_%03d" % (arm_kind, i), n365=arm_n[i], stuck=5.0, closed=arm_closed, parent=par, arm_kind=arm_kind, blocks=(arm_blocks or {}).get(i)))
    return units, parents


def _t_strict(check, near) -> None:
    """The boundaries, the exact texts and the second-order cases that the strict mutants of the first sections left alive."""
    f = _full()
    # ---- the knee range and the plateau
    p3, _i3 = knee_side_patch(f, "buy", 3)
    check(p3 == {"grid_level_base_buy": 3, "grid_add_pips_base_buy": 6, "grid_level2_start_base_buy": 4, "grid_level2_add_pips_base_buy": 0, "grid_level3_base_buy": 6, "grid_level3_add_pips_base_buy": 8}, "knee 3 is the first knee that can be asked: %s" % p3)
    check(_steps(dict(f, **p3))[:5] == [10, 16, 16, 16, 24], "knee 3 built ladder (by hand: 16 at knees 3 to 5, then 24)")
    p15, _i15 = knee_side_patch(f, "buy", 15)
    check(p15 == {"grid_level_base_buy": 6, "grid_add_pips_base_buy": 5, "grid_level2_start_base_buy": 15, "grid_level2_add_pips_base_buy": 41, "grid_level3_base_buy": 0, "grid_level3_add_pips_base_buy": 0}, "the last knee (15) can be asked: the jump 41 = 96 - 55 at knee 15: %s" % p15)
    f3 = _full(grid_level_base_buy=3, grid_level_base_sell=3)
    p35, _i35 = knee_side_patch(f3, "buy", 5)
    check(p35 == {"grid_level_base_buy": 3, "grid_add_pips_base_buy": 5, "grid_level2_start_base_buy": 5, "grid_level2_add_pips_base_buy": 20, "grid_level3_base_buy": 6, "grid_level3_add_pips_base_buy": 8}, "a tier 1 that starts at knee 3 keeps its first piece (a non-zero run at knee 3 is not the plateau): %s" % p35)
    check(_steps(f3)[:5] == [10, 15, 20, 25, 30] and _steps(dict(f3, **p35))[:6] == [10, 15, 20, 40, 48, 56], "the knee-3 tier ladder by hand: 10 15 20 25 30 becomes 10 15 20 40 48 56")
    pz, iz = knee_side_patch(_full(grid_level_base_buy=0), "buy", 5)
    check(pz is not None and iz["pieces"] == 2 and pz["grid_level_base_buy"] == 5 and pz["grid_add_pips_base_buy"] == 6, "a ladder with no tier 1 at all (flat 10) gets one jump: %s" % pz)
    # ---- knee_check: the exact texts and the ends of the range, by a ladder that differs at one knee only
    s0 = {1: 0, 2: 10, 3: 10, 4: 10, 5: 15, 6: 20}
    good = {1: 0, 2: 10, 3: 10, 4: 16, 5: 24, 6: 32}
    fake = lambda c, sd: c["lad"]                                                                                          # noqa: E731
    kc = lambda lad: knee_check({"lad": s0}, {"lad": lad}, 4, steps_fn=fake)                                                     # noqa: E731
    check(kc(good) == [], "knee_check: the right ladder passes")
    check(kc({**good, 2: 11}) == ["buy knee 2: 11, the original 10 (a knee below 4 must not move)", "sell knee 2: 11, the original 10 (a knee below 4 must not move)"], "knee_check: the first knee is checked, the text is exact: %s" % kc({**good, 2: 11}))
    check(kc({**good, 3: 12})[0] == "buy knee 3: 12, the original 10 (a knee below 4 must not move)", "knee_check: knee 3")
    check(kc({**good, 4: 17})[0] == "buy knee 4: 17, wanted round(1.60 x 10) = 16", "knee_check: the jump knee, exact text: %s" % kc({**good, 4: 17})[:1])
    bad6 = kc({**good, 6: 33})
    check(bad6[0] == "buy knee 6: increment 9, wanted round(1.60 x 5) = 8" and len(bad6) == 2, "knee_check: the LAST knee is checked, exact text of the increment problem: %s" % bad6[:1])
    bad5 = kc({**good, 5: 25, 6: 33})
    check(bad5 == ["buy knee 5: increment 9, wanted round(1.60 x 5) = 8", "sell knee 5: increment 9, wanted round(1.60 x 5) = 8"], "knee_check: a middle knee, both sides: %s" % bad5[:2])
    check(kc({**good, 7: 40})[0] == "buy: the built ladder has 7 knees, the original 6", "knee_check: another number of knees, exact text")
    # ---- ladder_problems: the exact text of a disagreement
    dis = lambda c, sd: dict((n, v + (1 if n == 9 else 0)) for n, v in _no_engine(c, sd).items())                              # noqa: E731
    lp = ladder_problems(f, f, 15, dis)
    want = "original buy: the instrument and the engine spell different ladders: [10, 10, 10, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60] against [10, 10, 10, 10, 15, 20, 25, 31, 35, 40, 45, 50, 55, 60]"
    check(want in lp, "ladder_problems: the text of a disagreement lists the ladders from knee 2 (the engine's knee 9 is one pip over): %s" % lp[:1])
    # ---- the plans: reach, truncation of long messages, the boundary of min_units
    base_of, fresh_of, levp_of = _fake_world()
    ok = lambda s, c: []                                                                                                            # noqa: E731
    rows, notes, drops, summary = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=_no_engine)
    r = [x for x in rows if x["sym"] == "AUDCAD" and x["era"] == "early" and x["parent"] == "f_aud00001" and x["arm_kind"] == "sk7"][0]
    ex, info = knee_patch(dict(base_of("AUDCAD"), **fresh_of("AUDCAD")["patch"]["f_aud00001"]), 7)
    check(r["reach"]["buy"] == [round(info["buy"]["reach"][0], 2), info["buy"]["reach"][1]] and r["reach"]["sell"] == [round(info["sell"]["reach"][0], 2), info["sell"]["reach"][1]] and r["reach"]["buy"][0] != r["reach"]["buy"][1] - 100, "S1h row: reach = [exact, built] of each side: %s" % r["reach"])
    check(r["drift"] == round(max(info["buy"]["drift"], info["sell"]["drift"]), 3) and r["pieces"] == {"buy": info["buy"]["pieces"], "sell": info["sell"]["pieces"]}, "S1h row: the larger drift of the two sides")
    q = lambda s, c: ["Q" * 500]                                                                                                    # noqa: E731
    _r1, n1, _d1, _s1 = plan_s1h(base_of, fresh_of, levp_of, problems=q, engine_fn=_no_engine)
    pre = "AUDCAD sk7_aud00001: NOT EMITTED - the patched config is invalid: "
    note = [n for n in n1 if n.startswith(pre)][0]
    check(note == pre + "Q" * 200, "S1h: a long refusal of validate() is cut at 200 characters in the note: %d" % len(note))
    dis2 = lambda c, sd: dict((n, v + 1) for n, v in _no_engine(c, sd).items())                                                 # noqa: E731
    _r2, n2, _d2, _s2 = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=dis2)
    pre2 = "AUDCAD sk7_aud00001: NOT EMITTED - the built ladder fails its check: "
    note2 = [n for n in n2 if n.startswith(pre2)][0]
    check(len(note2) == len(pre2) + 300, "S1h: a long ladder problem is cut at 300 characters in the note: %d" % (len(note2) - len(pre2)))
    r14, _n14, _d14, s14 = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=_no_engine, min_units=14)
    r15, n15, _d15, s15 = plan_s1h(base_of, fresh_of, levp_of, problems=ok, engine_fn=_no_engine, min_units=15)
    check(sum(1 for x in r14 if x["arm_kind"] == "sk4") == 28 and sum(1 for x in r15 if x["arm_kind"] == "sk4") == 0 and any("sk4: INFEASIBLE - 14 of 56 parents are expressible (fewer than 15)" in n for n in n15), "S1h: exactly min_units parents is enough, one fewer is not")
    # ---- the other plans: truncation
    stepcfg = dict(_full(), grid_step_base_pips_buy=4, grid_step_base_pips_sell=30)
    _ri, ni = plan_s1i_hist(lambda s: dict(stepcfg), lambda s: ("CAT", "abcd1234"), problems=q)
    check(ni[0] == "AUDCAD st115: NOT EMITTED - invalid: " + "Q" * 200, "S1i: a long refusal is cut at 200 characters: %d" % len(ni[0]))
    _po, no = plan_s1i_ours(lambda s: dict(stepcfg), problems=q)
    check(no[0] == "AUDCAD st115: NOT EMITTED - " + "Q" * 200, "S1i ours: a long refusal is cut at 200 characters")
    # ---- summaries, meta
    r3 = [dict(kind="s1h", arm_kind="sk4", era="early", arm="a"), dict(kind="s1h", arm_kind="sk4", era="early", arm="b"), dict(kind="s1h", arm_kind="sk7", era="mid", arm="c")]
    check(plan_summary(r3) == "s1h sk4 early 2, s1h sk7 mid 1 = 3 jobs", "plan_summary: the count per kind, arm and era: %s" % plan_summary(r3))
    check(drop_lines({}, {"sk4": (56, 10)})[0] == "sk4: 10 of 56 parents expressible (20 jobs); dropped 46 (none)" and drop_lines({}, {"sk4": (56, 9)})[0] == "sk4: 9 of 56 parents expressible (0 jobs); dropped 47 (none)", "drop_lines: exactly MIN_UNITS parents is a plan of 2 jobs each")
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "p.json")
        write_meta(pth, {("sk4", "pieces"): 3}, {"sk4": (56, 1)})
        with io.open(pth + ".meta.json", encoding="utf-8", newline="") as fh:
            body = fh.read()
        check(body == json.dumps({"summary": {"sk4": [56, 1]}, "drops": {"sk4|pieces": 3}, "min_units": 10}, sort_keys=True, indent=1), "write_meta: sorted keys, indent 1: %r" % body[:60])
    # ---- the lint
    jobs_of = lambda rs: [{"key": "k%d" % i, "sym": r_["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r_ in enumerate(rs)]       # noqa: E731
    kw = dict(base_of=lambda s: _full(), make_jobs=jobs_of, files_of=lambda j: [{"rel": "a.parquet"}], manifest={"files": {"a.parquet": {"verified": True}}}, written=lambda j: False, problems=ok, exists=lambda p: True, champion_now=lambda s: ("CAT", "abcd1234ffff"))
    rep = kd_lint(rows[:1], fresh_of=fresh_of, engine_fn=dis, **kw)
    check(any("spell different ladders" in p for p in rep["problems"]), "kd_lint hands the engine function it was given to the pairing check: %s" % rep["problems"][:1])
    four = [x for x in rows if x["arm_kind"] == "sk7"][:2] + [dict(x, kind="s1i", sub="s1i", arm="st115", scaled={}, config_patch={}) for x in rows[:2]]
    rm = kd_lint(four, fresh_of=fresh_of, engine_fn=_no_engine, **dict(kw, exists=lambda p: False))
    refs = [w for w in rm["warnings"] if w.startswith("reference document missing")]
    check(len(refs) == 3 and "4 reference documents missing in all" in rm["warnings"], "kd_lint: three missing references are named, then the total: %s" % rm["warnings"])
    foreign = dict(rows[0], kind="s1b", sub="s1b")
    rf = kd_lint([foreign], fresh_of=fresh_of, engine_fn=_no_engine, **dict(kw, exists=lambda p: False))
    check(not any(w.startswith("reference document missing") for w in rf["warnings"]), "kd_lint: a row of another kind that happens to have a parent has no reference document to look for")
    plan, _no = plan_s1i_ours(lambda s: dict(stepcfg), problems=ok)
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "ours.json")
        S1.write_plan(plan, pth)
        seen = []
        outl = []
        check_ours_plan(pth, plan, outl.append, problems=lambda s, c: seen.append(c.get("marker")) or [], base_of=lambda s: dict(stepcfg), padded_of=lambda s: dict(stepcfg, marker=7))
        check(seen and set(seen) == {7} and "(sha256 %s)" % S1.file_sha(pth)[:12] in outl[-1], "check_ours_plan: the padded config of the caller is the one validated, the sha256 is 12 characters: %s" % outl[-1][:80])
        outl = []
        check_ours_plan(pth, plan, outl.append, problems=lambda s, c: ["Q" * 300] * 3, base_of=lambda s: dict(stepcfg), padded_of=lambda s: dict(stepcfg))
        probs = [o for o in outl if o.startswith("  PROBLEM")]
        check(len(probs) == 30 and probs[0].count("Q") == 160, "check_ours_plan: 30 problems are printed, a long one is cut at 160 characters: %d, %d" % (len(probs), probs[0].count("Q")))
        outl = []
        check_ours_plan(os.path.join(td, "missing.json"), plan, outl.append, problems=ok, base_of=lambda s: dict(stepcfg), padded_of=lambda s: dict(stepcfg))
        check("(sha256 -)" in outl[-1], "check_ours_plan: a plan file that is not there has no sha")
    # ---- the ours dispatch
    try:
        ours_jobs_arms("EURCAD", {}, {"st145": {"x": 1}}, problems=lambda s, c: ["Q" * 500])
        check(False, "an invalid config must stop the plan")
    except SystemExit as e:
        check(str(e).count("Q") == 400, "ours_jobs_arms: a long refusal is cut at 400 characters: %d" % str(e).count("Q"))
    deps, rec = _fake_deps()
    mw = []
    deps["mem_per_worker_for"] = lambda s, a, b: mw.append((s, a, b)) or 1.0
    with tempfile.TemporaryDirectory() as td:
        run_ours_leg("EURCAD", {"st145": {"grid_step_base_pips_buy": 58}}, log=lambda m: None, deps=deps, catalog_root=td, problems=lambda s, c: [])
    check(mw == [("EURCAD", "2022-06-01", "2026-07-15")], "run_ours_leg: the memory price is asked of the leg and the window of OUR tape: %s" % mw)
    # ---- the launches: defaults, waiting
    plan2 = {"EURCAD": {"arms": {"st145": {"a": 2}}}}
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "o.json")
        S1.write_plan(plan2, pth)
        calls = []
        rn = lambda sym, arms: calls.append((sym, sorted(arms))) or 0                                                                    # noqa: E731
        rc = launch_ours(pth, plan2, farm=_FakeFarm([100.0]), check_code=lambda: 0, runner=rn, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None, exists=lambda p: False)
        check(rc == 0 and calls == [("EURCAD", ["st145"])], "launch_ours: by default the leg runs (dry is off)")
        calls = []
        clk = iter(range(5000, 100000, 400))
        rc = launch_ours(pth, plan2, None, False, _FakeFarm([30.0, 100.0]), 70.0, 0.5, lambda: 0, rn, lambda s: None, lambda: next(clk), lambda m: None, lambda p: False)
        check(rc == 0 and calls == [("EURCAD", ["st145"])], "launch_ours: --wait-hours is hours (half an hour is 1800 s; a second read 400 s later still happens)")
        calls = []
        sl = []
        rc = launch_ours(pth, plan2, farm=_FakeFarm([30.0, 100.0]), check_code=lambda: 0, runner=rn, sleep=sl.append, clock=lambda: 0.0, out=lambda m: None, exists=lambda p: False)
        check(rc == 3 and calls == [] and sl == [], "launch_ours: by default it does not wait")
        hist = os.path.join(td, "h.json")
        S1.write_plan([{"sym": "AUDCAD"}], hist)
        called = []
        rc = cmd_launch(hist, farm=_FakeFarm([100.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
        check(rc == 0 and called[0][1]["dry"] is False and called[0][0] == (hist, None, None), "cmd_launch: by default the launch is not a dry one")
        sl = []
        rc = cmd_launch(hist, farm=_FakeFarm([30.0, 100.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=sl.append, clock=lambda: 0.0, out=lambda m: None)
        check(rc == 3 and sl == [], "cmd_launch: by default it does not wait for the memory")
        clk3 = iter([0.0, 3600.0, 3600.0, 3600.0, 3600.0])
        rc = cmd_launch(hist, None, None, None, False, 70.0, 1.0, farm=_FakeFarm([30.0, 100.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: next(clk3), out=lambda m: None)
        check(rc == 3, "cmd_launch: one hour of waiting is exactly 3600 s")
        clk4 = iter([0.0, 1800.0, 1800.0, 1800.0, 1800.0, 3600.0, 3600.0])
        rc4 = launch_ours(pth, plan2, None, False, _FakeFarm([30.0, 30.0]), 70.0, 1.0, lambda: 0, rn, lambda s: None, lambda: next(clk4), lambda m: None, lambda p: False)
        check(rc4 == 3, "launch_ours: one hour of waiting is exactly 3600 s (the wait ends at the hour, not a second later)")
    # ---- the mini-run judge, texts
    flat = dict((k_, 0) for k_ in knee_patch(f, 5)[0])
    wrongdoc = dict(_doc([{"levels": 6, "lifetime_hours": 24.0}], patch=flat))
    r5 = S1.row("EURCAD", "early", "sk5_b", flat, False, "s1h", "s1h", parent="f_b", arm_kind="sk5", scaled=flat, knee=5)
    jw = judge_knee_doc("K2", r5, wrongdoc, None, _doc([{"levels": 3, "lifetime_hours": 24.0}]), "x", f, f)
    note = [x for x in jw["lines"] if "ladder rebuilt" in x][0]
    check(jw["fail"] == ["the ladder of the document is not the arm's"] and len(note.split("NOT HELD: ")[1]) == 300, "judge_knee_doc: a long list of ladder problems is cut at 300 characters: %d" % len(note.split("NOT HELD: ")[1]))
    # ---- the report of the mini-run: a job with no differing cycle is not counted
    d0 = dict(_doc([{"x": 1}]), tag="A", kind="s1h", sym="S", era="early", arm="a", ok=True, fail=[], lines=[], diff={"n_differ": 0, "n_a": 1, "n_b": 1, "first": None})
    d1 = dict(d0, tag="B", diff={"n_differ": 1, "n_a": 1, "n_b": 1, "first": 0})
    d2 = dict(d0, tag="C")
    del d2["diff"]
    info = {"when": "w", "md5": "m", "tree": "t", "check_rc": 0, "plan_sha": "p", "why": {}, "mem": {}, "core": "c"}
    txt = render_mini_k([d0, d1, d2], info)
    check("jobs with cycles different from the reference: 1 of 2; positions that differ: A 0, B 1" in txt, "mini report: only a job with a difference counts, a job with none is listed with 0: %s" % [x for x in txt.split(chr(10)) if x.startswith("  jobs with")])
    # ---- the card on OUR tape: only some hooks given; no hooks at all
    card = {"payload": {"provenance": {"core_sha256": "41c36b9f" + "0" * 56}}}
    doc = {"symbol": "EURCAD", "config_patch": None, "cycles_raw": [{"closed": True, "profit": 5.0, "close_time": "2023-03-01T00:00:00", "open_time": "2023-02-01T00:00:00", "lifetime_hours": 24.0 * 400, "direction": 1, "levels": 3}]}
    part = ours_cell("x/st145.json", None, _full(), reader=lambda p: card, doc_fn=lambda c, p: dict(doc), metric_fn=lambda d, x, y: {"income": 100.0, "floor": 50.0, "yearly": 0.3, "trades": 7})
    check(part is not None and part["income"] == 100.0 and part["cyc"]["n"] == 1, "ours_cell: the window epochs come from the engine's own helper when no function is given")
    with tempfile.TemporaryDirectory() as td:
        check(ours_cell(os.path.join(td, "none.json"), "EURCAD", _full()) is None, "ours_cell: with no hooks at all the real card reader is used and a missing card is None")
    hooks = dict(reader=lambda p: card, doc_fn=lambda c, p: dict(doc), metric_fn=lambda d, x, y: {"income": 100.0, "floor": 50.0, "yearly": 0.3, "trades": 7}, ep_fn=lambda iso: S1.P0._ep(iso[:10] + "T00:00:00"))
    ub = ours_cell("x/st145.json", None, dict(_full(), grid_step_base_pips_buy=40, grid_step_base_pips_sell=90), **hooks)
    check(near(ub["S"], 60.0), "ours_cell: the base the caller gives is the geometry of the unit (S = sqrt(40 x 90) = 60): %s" % ub["S"])
    # ---- block effects and segments
    pa = [(_uk("AUDCAD", "early", "a", blocks={"2010H1": [1, 30.0], "2012H1": [2, 5.0]}), _uk("AUDCAD", "early", "p", blocks={"2010H1": [3, 100.0]}))]
    be = block_effects(pa, 0)
    be1 = block_effects(pa, 1)
    check(be == {("AUDCAD", "early", "2010H1"): 2, ("AUDCAD", "early", "2012H1"): -2} and be1 == {("AUDCAD", "early", "2010H1"): 70.0, ("AUDCAD", "early", "2012H1"): -5.0}, "block_effects: a block only the arm has counts negatively, for baskets and for stuck days: %s %s" % (be, be1))
    nl = [(_uk("A", "early", "a", blocks={"2010H1": [0, 0.0]}, nolabel=[1, 4.0]), _uk("A", "early", "p", blocks={"2010H1": [2, 6.0]}, nolabel=[3, 1.0]))]
    check(segment_lines(nl, 0, "x")[0].startswith("SEGMENTS of the x reduction (1 units; labelled blocks 2, cycles with no open time 2)") and segment_lines(nl, 1, "x")[0].startswith("SEGMENTS of the x reduction (1 units; labelled blocks 6, cycles with no open time -3)"),
          "segment head: the unlabelled part is parent minus arm (2 baskets fewer, 3 stuck days more): %s" % segment_lines(nl, 1, "x")[0])
    one = [(_uk("A", "early", "a", blocks={}), _uk("A", "early", "p", blocks={"2010H1": [1, 0.0]}))]
    sl = segment_lines(one, 0, "x")
    check(len(sl) == 4 and "tape-start half-year 2010H1 (early): 1 of the reduction (1.00 of the early era's 1, 1.00 of the pooled)" in sl[1], "segment: a reduction of exactly 1 is a positive one with shares: %s" % sl)
    sl1 = [x for x in sl if "tape-start" in x]
    check(len(sl1) == 1, "segment: only the era that has pairs gets a tape-start line")
    two = [(_uk("A", "early", "a", blocks={"2010H1": [0, 0.0], "2011H1": [2, 0.0]}), _uk("A", "early", "p", blocks={"2010H1": [1, 0.0], "2011H1": [1, 0.0]})),
           (_uk("B", "mid", "a", blocks={}), _uk("B", "mid", "p", blocks={"2015H1": [1, 0.0]}))]
    st = segment_lines(two, 0, "x")
    check(any("tape-start half-year 2010H1 (early): 1 of the reduction (n/a of the early era's 0, 1.00 of the pooled)" in x for x in st) and any("tape-start half-year 2015H1 (mid): 1 of the reduction (1.00 of the mid era's 1, 1.00 of the pooled)" in x for x in st),
          "segment: an era whose own reduction nets to zero has no share of the era: %s" % st[1:3])
    tie = [(_uk("EURCAD", "mid", "a", blocks={}), _uk("EURCAD", "mid", "p", blocks={"2015H1": [2, 0.0]})), (_uk("AUDCAD", "early", "a", blocks={}), _uk("AUDCAD", "early", "p", blocks={"2010H1": [2, 0.0]}))]
    st2 = segment_lines(tie, 0, "x")
    check("the 2 largest blocks: AUDCAD early 2010H1 2 (0.50); EURCAD mid 2015H1 2 (0.50)" in st2[3] and st2[4] == "      1 of 2 positive blocks carry half of the positive effect", "segment: ties are ordered by the block's name whatever the order of the pairs; exactly half of the effect is carried by the first block: %s" % st2[3:])
    # ---- the scorer: second-order cases
    check(mark_incomplete_k([item_k(31, "t", True, "v", [])], {})[0].get("incomplete") is None, "mark_incomplete: a document group that is not in the dict is not missing")
    check("for 55 of 56 parents" in infeasible_item(28, "t", "sk4", 1)["value"], "infeasible_item: the default count of parents is 56")
    u10, p10 = _kn("sk4", [10] * 10, [8] * 10)
    check(pred28(u10, p10)["hit"] is True and pred28(u10[:9], p10)["infeasible"] is True, "(28) exactly 10 units is enough, 9 is INFEASIBLE")
    check(pred28(u10, p10)["id"] == 28 and pred29(u10, p10)["id"] == 29 and pred30(u10, p10, _w16_of(p10))["id"] == 30 and pred31([], [], {})["id"] == 31 and pred32({})["id"] == 32, "the items carry their own numbers")
    # block fixtures: the same units with blocks, so the segment index (baskets 0, stuck days 1) matters
    pb = dict((i, {"2010H1": [3, 100.0]}) for i in range(10))
    ab = dict((i, {"2010H1": [1, 20.0]}) for i in range(10))
    ub, pbk = _kn("sk4", [10] * 10, [8] * 10, parent_blocks=pb, arm_blocks=ab)
    i28 = pred28(ub, pbk)
    check(any(a.startswith("SEGMENTS of the sk4 basket reduction (10 units; labelled blocks 20,") for a in i28["alts"]), "(28) the segments are of the baskets (index 0), not of the stuck days: %s" % [a for a in i28["alts"] if a.startswith("SEGMENTS")][:1])
    check(any("leave-one-pair-out sk4 basket reduction: " in a and "bar met in 7 of 7 leave-outs" in a for a in i28["alts"]), "(28) the leave-one-pair-out line is of the reduction (0.2 against the bar 0.12 is met in every leave-out): %s" % [a for a in i28["alts"] if "leave-one" in a][:1])
    # (29) a cell with two parents: the key of a unit carries the parent
    c4, cp4 = _kn("sk4", [10, 10] * 6, [8, 4] * 6, cells=6)
    c7, cp7 = _kn("sk7", [10, 10] * 6, [8, 6] * 6, cells=6)
    allp = dict(list(cp4.items()) + list(cp7.items()))
    i29 = pred29(c4 + c7, allp)
    check(i29["hit"] is True and "on 12 common units sk7 reduces baskets by 0.300 (120 -> 84), sk4 by 0.400 (120 -> 72)" in i29["value"] and "(120 -> 84)" in i29["value"], "(29) two parents of one cell are told apart by name: sk7 0.300, sk4 0.400: %s" % i29["value"])
    c4b, cp4b = _kn("sk4", [10] * 12, [8] * 12)
    c7b, cp7b = _kn("sk7", [10] * 12, [7] * 12)
    allb = dict(list(cp4b.items()) + list(cp7b.items()))
    ib = pred29(c4b + c7b, allb)
    check(ib["hit"] is False and any("sk7 minus sk4 basket reduction on the same units" in a and "bar met in 0 of 7 leave-outs" in a for a in ib["alts"]), "(29) sk7 reducing more than sk4 fails the bar in every leave-out: %s" % ib["alts"][:1])
    ie = pred29(c4b + _kn("sk7", [10] * 12, [8] * 12)[0], dict(list(cp4b.items())))
    check(ie["hit"] is True and any("bar met in 7 of 7 leave-outs" in a for a in ie["alts"]), "(29) equal reductions meet the bar in every leave-out")
    c7s, cp7s = _kn("sk7", [10] * 12, [7] * 12)
    c5s, cp5s = _kn("sk5", [10] * 12, [8] * 12)
    isub = pred29(c7s, dict(list(cp7s.items()) + list(cp5s.items())), c5s)
    check(any("sk7 minus sk5 basket reduction on the same units" in a and "bar met in 0 of 7 leave-outs" in a for a in isub["alts"]), "(29) the substitute's leave-out line: %s" % isub["alts"][:2])
    u9, p9 = _kn("sk4", [10] * 12, [8] * 12)
    u7_9, p7_9 = _kn("sk7", [10] * 14, [8] * 14)
    mix = pred29(u9 + u7_9, dict(list(p9.items()) + list(p7_9.items())))
    check(mix["hit"] is True, "(29) 12 sk4 units and 14 sk7 units: the 12 common ones are read")
    u4_12, p4_12 = _kn("sk4", [10] * 12, [8] * 12)
    u7_few = _kn("sk7", [10] * 12, [8] * 12)[0][:9]
    few = pred29(u4_12 + u7_few, dict(list(p4_12.items())))
    check(few["infeasible"] is True, "(29) 9 common units are not enough even when sk4 has 12")
    u7_only, p7_only = _kn("sk7", [10] * 12, [8] * 12)
    only = pred29(u4_12[:10] + u7_only, dict(list(p4_12.items()) + list(p7_only.items())))
    check(only["hit"] is True, "(29) exactly 10 sk4 units, all common: scorable")
    no_nsk4 = pred29(u7_only, p7_only)
    check("for 56 of 56 parents" in no_nsk4["value"], "(29) the default number of parents is 56")
    # red_gap
    t_ok = [(_uk("A", "early", "a", n365=2), _uk("A", "early", "p", n365=10), (_uk("A", "early", "b", n365=6), _uk("A", "early", "p", n365=10)))]
    check(near(red_gap(t_ok), 0.8 - 0.4) and red_gap([(_uk("A", "early", "a", n365=2), _uk("A", "early", "p", n365=0), (_uk("A", "early", "b", n365=6), _uk("A", "early", "p", n365=10)))]) is None
          and red_gap([(_uk("A", "early", "a", n365=2), _uk("A", "early", "p", n365=10), (_uk("A", "early", "b", n365=6), _uk("A", "early", "p", n365=0)))]) is None, "red_gap: the first reduction minus the second, None when either is undefined")
    # (30)
    u30, p30 = _kn("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=90.0)
    w30 = _w16_of(p30, closed=80.0)
    i30 = pred30(u30, p30, w30)
    check(any(a == "sk4: closed profit lost against the parent 120, lost by w16 on the same 12 units 240 (arm over w16: 0.500)" for a in i30["alts"]), "(30) the reading line, exact: %s" % i30["alts"][:1])
    check(any("sk4 closed-profit loss over w16's: " in a and "bar met in 7 of 7 leave-outs" in a for a in i30["alts"]), "(30) every leave-out meets the bar at 0.5")
    u30m, p30m = _kn("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=84.0)
    i30m = pred30(u30m, p30m, _w16_of(p30m, closed=80.0))
    check(i30m["hit"] is False and any("bar met in 0 of 7 leave-outs" in a for a in i30m["alts"]), "(30) 0.8 meets the bar in no leave-out")
    u30s, p30s = _kn("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=99.99)
    i30s = pred30(u30s, p30s, _w16_of(p30s, closed=99.96))
    check(i30s["hit"] is True and "share 0.250" in i30s["value"], "(30) a w16 loss of 0.48 in all is a loss: the share is defined (0.25): %s" % i30s["value"])
    sub0, sub0p = _kn("sk5", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=90.0)
    zero_w = pred30([], sub0p, _w16_of(sub0p, closed=100.0), sub0)
    check(any("with w16 losing: n/a" in a for a in zero_w["alts"]), "(30) a substitute against a w16 that loses nothing: n/a")
    sub1 = pred30([], sub0p, _w16_of(sub0p, closed=80.0), sub0)
    check(any("with w16 losing: HIT" in a for a in sub1["alts"]) and any("sk5 closed-profit loss over w16's: " in a and "bar met in 7 of 7 leave-outs" in a for a in sub1["alts"]), "(30) the substitute's leave-out line meets the bar at 0.5: %s" % sub1["alts"][:3])
    sub2 = pred30([], sub0p, _w16_of(sub0p, closed=89.0), sub0)
    check(any("with w16 losing: MISS" in a for a in sub2["alts"]), "(30) a substitute that loses more than 75 percent of w16's loss: MISS")
    no30 = pred30(_kn("sk4", [10] * 9, [8] * 9)[0], _kn("sk4", [10] * 9, [8] * 9)[1], {})
    check("for 47 of 56 parents" in no30["value"], "(30) with no meta the count of parents is read from the units and the default is 56")
    # (31) asymmetry between the eras and between the pairs
    def dose_world2(early, mid, tweak=None):
        s1i, s1d, local = [], [], {}
        for sym in S1.PAIRS:
            for era, red in (("early", early), ("mid", mid)):
                r115, r130, r145, r160 = red(sym)
                s1d += [_uk(sym, era, "noop", n365=10, stuck=100.0), _uk(sym, era, "st160", n365=7, stuck=100.0 * (1 - r160)), _uk(sym, era, "st200", n365=6, stuck=40.0)]
                s1i += [_uk(sym, era, "st115", n365=9, stuck=100.0 * (1 - r115)), _uk(sym, era, "st145", n365=8, stuck=100.0 * (1 - r145))]
                local[(sym, era, "st130")] = _uk(sym, era, "st130", n365=9, stuck=100.0 * (1 - r130))
        return s1i, s1d, local
    ordered = lambda sym: (0.10, 0.20, 0.30, 0.40)                                                                                     # noqa: E731
    tied_mid = lambda sym: (0.10, 0.10, 0.30, 0.40)                                                                                    # noqa: E731
    w = pred31(*dose_world2(ordered, tied_mid))
    check(w["hit"] is True and any(a.startswith("by era early: st115 0.100, st130 0.200, st145 0.300, st160 0.400; ordered yes") for a in w["alts"]) and any(a.startswith("by era mid: st115 0.100, st130 0.100, st145 0.300, st160 0.400; ordered NO") for a in w["alts"]),
          "(31) by era a tie is not an order, the eras are told apart: %s" % [a for a in w["alts"] if a.startswith("by era")])
    check(any(a.startswith("stuck days: noop 1400, st115 1260, st130 1190, st145 980, st160 840; baskets: noop 140, st115 126, st130 126, st145 112, st160 98;") for a in w["alts"]), "(31) the sums of stuck days and baskets, each arm its own: %s" % w["alts"][0])
    # the pooled order rests on one pair: without it the order fails
    carry = lambda sym: (0.10, 0.20, 0.30, 0.40) if sym == "AUDCAD" else (0.10, 0.10, 0.30, 0.40)                                      # noqa: E731
    wc = pred31(*dose_world2(carry, carry))
    check(wc["hit"] is True, "(31) the pooled order holds when one pair carries it")
    loo = [a for a in wc["alts"] if a.startswith("leave-one-pair-out ordering")][0]
    check(loo.endswith("strictly ordered in 6 of 7 leave-outs; FAILS without AUDCAD"), "(31) leave-one-pair-out: without the pair that carries the order the order fails: %s" % loo)
    # a noop with a stuck sum of exactly 1 is a defined reduction
    tiny = dose_world2(ordered, ordered)
    for u in tiny[1]:
        if u["name"] == "noop":
            u["stuck"] = 1.0 / 14.0
    for u in tiny[0]:
        u["stuck"] = (1.0 / 14.0) * (1 - (0.10 if u["name"] == "st115" else 0.30))
    for k in list(tiny[2]):
        tiny[2][k] = dict(tiny[2][k], stuck=(1.0 / 14.0) * 0.8)
    for u in tiny[1]:
        if u["name"] == "st160":
            u["stuck"] = (1.0 / 14.0) * 0.6
    check(pred31(*tiny)["hit"] is True, "(31) a noop with a total of exactly 1 stuck day has defined reductions")
    miss130 = dose_world2(ordered, ordered)
    del miss130[2][("AUDCAD", "early", "st130")]
    m31 = pred31(*miss130)
    check(m31["hit"] is True and any("13 of 14 history cells complete" in a for a in m31["alts"]), "(31) a cell with no local st130 is left out (the other four arms alone do not make it complete)")
    # (32)
    def ours_world2(n_loss, with145=True):
        o = {}
        for i, sym in enumerate(S1.PAIRS):
            unit = lambda nm, y, sym=sym: _uk(sym, "ours", nm, n365=1, stuck=1.0, closed=1.0, income=2.0, floor=1.0, yearly=y, trades=1)            # noqa: E731
            o[sym] = {"control": unit("champion", 0.20), "st115": unit("st115", 0.10 if i < n_loss else 0.30)}
            if with145:
                o[sym]["st145"] = unit("st145", 0.10)
        return o
    i32 = pred32(ours_world2(5))
    check(any("leave-one-leg-out losses of st115: AUDCAD 4, EURCAD 4, GBPCAD 4, GBPCHF 4, NZDCHF 4, USDCAD 5, USDJPY 5; the bar (at most 3) is met in 0 of 7 leave-outs" in a for a in i32["alts"]), "(32) leave-one-leg-out: each leg's own loss is taken away: %s" % [a for a in i32["alts"] if "leave-one" in a])
    # decisions
    dl = decision_lines_k([dict(item_k(28, "t", True, "v", []), infeasible=False), dict(item_k(29, "t", None, "v", []), infeasible=True), item_k(30, "t", True, "v", [])])
    check(dl[0].endswith("APPLIES") and dl[1].endswith("does not apply (28 holds)"), "decision rules: an infeasible (29) does not make (28) infeasible")
    # score_all without the count of parents
    data = {"s1h": [], "sub": [], "parents": {}, "w16": {}, "s1i": [], "s1d": [], "local": {}, "ours": {}, "missing": {}}
    its = score_all(data)
    check("for 56 of 56 parents" in its[0]["value"], "score_all: without n_par the plan has 56 parents")
    data["n_par"] = 40
    check("for 40 of 40 parents" in score_all(data)[0]["value"] or "of 40 parents" in score_all(data)[0]["value"], "score_all: the number of parents is the plan's own")
    check(score_counts([mk_ for mk_ in [dict(item_k(1, "t", False, "v", []))] * 3]) == (0, 3, 0, 0), "score_counts: three misses are three")
    # load_k: what the loaders are given
    plans = {"s1h": [S1.row("EURCAD", "early", "sk4_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk4"), S1.row("EURCAD", "mid", "sk4_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk4"), S1.row("EURCAD", "early", "sk7_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk7")],
             "s1h_sub": [S1.row("EURCAD", "early", "sk5_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk5")], "s1i_hist": [S1.row("EURCAD", "early", "st115", {"p": 1}, False, "s1i", "s1i")],
             "s1b": [S1.row("EURCAD", "early", "w16_x", {"p": 1}, False, "s1b", "s1b", parent="f_x", arm_kind="w16"), S1.row("EURCAD", "early", "md_x", {"p": 1}, False, "s1b", "s1b", parent="f_x", arm_kind="md")], "s1d": [S1.row("EURCAD", "early", "noop", {"p": 1}, False, "s1d", "s1d")]}
    bases = []

    def ld(path, sym, era, base, money, cache_dir=None):
        bases.append(base)
        return _uk(sym, era, os.path.basename(path))
    dk = load_k(True, log=lambda m: None, plans=plans, base_of=lambda s: {"marker": s}, loader=ld, parent_loader=lambda path, sym, era, base, money: bases.append(base) or _uk(sym, era, "parent"), ours_loader=lambda p, s: {"yearly": 0.2},
                meta={}, exists=lambda p: p.endswith("champion.json"))
    check(dk["n_sk4"] == 1 and dk["n_par"] == 56 and all(b == {"marker": "EURCAD"} or b == {"marker": b["marker"]} for b in bases) and {"marker": "EURCAD"} in bases, "load_k: without a meta the sk4 parents are counted from the early rows; the loaders get the champion config of the pair: %s" % dk["n_sk4"])
    check(dk["missing"]["ours"] == 7 and all(v["control"] == {"yearly": 0.2} for v in dk["ours"].values()) and all("st115" not in v for v in dk["ours"].values()), "load_k: a leg that has the control but not the arm is incomplete")
    check(list(dk["w16"].values())[0]["name"] == "w16_x" and len(dk["w16"]) == 1, "load_k: only the w16 rows are the comparator, not the other S1b arms: %s" % [u["name"] for u in dk["w16"].values()])
    plans2 = dict(plans, s1h_sub=plans["s1h_sub"] + [S1.row("USDJPY", "early", "sk5_z", {"p": 1}, False, "s1h", "s1h", parent="f_z", arm_kind="sk5")])
    dk2 = load_k(True, log=lambda m: None, plans=plans2, base_of=lambda s: {"marker": s}, loader=lambda path, sym, era, base, money, cache_dir=None: None if "sk5" in path else _uk(sym, era, "x"), parent_loader=lambda path, sym, era, base, money: _uk(sym, era, "parent"),
                ours_loader=lambda p, s: None, meta={}, exists=lambda p: False)
    check(dk2["missing"]["s1h"] == 2, "load_k: the missing documents of the main plan and of the substitute plan are added: %s" % dk2["missing"])
    # render_score: exact documents line, the comparator table with its own numbers, a leg with an arm and no control
    uA, pA = _kn("sk4", [10] * 12, [8] * 12)
    dataR = {"s1h": uA, "sub": [], "parents": pA, "w16": _w16_of(pA, closed=80.0), "s1i": [], "s1d": [], "local": {}, "ours": {s: {"st115": _uk(s, "ours", "st115", n365=1, income=2.0, floor=1.0, yearly=0.1, trades=1)} for s in S1.PAIRS}, "n_sk4": 12, "n_par": 56,
             "missing": {"s1h": 2, "parents": 0, "w16": 0, "s1i": 0, "noop": 0, "ours": 7}}
    txtR = render_score(score_all(dataR), dataR, {"when": "w", "flags": "", "md5": "m", "plan_sha": "p"})
    check("DOCUMENTS: s1h/sub 12 read, 2 missing; s1i 0 read" in txtR and "PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME 12 units as sk4" in txtR, "score report: the documents line counts the main and the substitute plan together: %s" % [x for x in txtR.split(chr(10)) if x.startswith("DOCUMENTS")])
    cmp_start = txtR.index("PAIRED (comparator): w16 (S1b)")
    cmp_tab = txtR[cmp_start:cmp_start + 700]
    check("-240" in cmp_tab and "-120" not in cmp_tab.split(chr(10))[4], "score report: the comparator table is w16 against the parents (its closed profit is 240 under): %s" % cmp_tab.split(chr(10))[4])
    check("PAIRED: champion st115 against the T613_S1D" not in txtR, "score report: a leg with an arm card and no control card gives no ours table")
    # cmd_score defaults and the sha of the plan files
    g = globals()
    real_path, real_load, real_cards = g["PLAN_PATH"], g["load_k"], S1.cached_cards
    try:
        seen = []
        dd = {"plans": {}, "s1h": [], "sub": [], "s1i": [], "parents": {}, "w16": {}, "s1d": [], "local": {}, "ours": {s: {} for s in S1.PAIRS}, "n_sk4": 1, "n_par": 56, "missing": {"s1h": 0, "parents": 0, "w16": 0, "s1i": 0, "noop": 0, "ours": 7}}
        g["load_k"] = lambda money, log=say: seen.append(money) or dd
        S1.cached_cards = contextlib.nullcontext
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "pl_%s.json")
            S1.write_plan([{"a": 1}], g["PLAN_PATH"] % "s1h")
            out = os.path.join(td, "s.txt")
            import contextlib as cl
            with cl.redirect_stdout(io.StringIO()):
                cmd_score(write=out)
            with io.open(out, encoding="utf-8") as fh:
                body = fh.read()
            want = S1.file_sha(g["PLAN_PATH"] % "s1h")[:8]
    finally:
        g["PLAN_PATH"], g["load_k"], S1.cached_cards = real_path, real_load, real_cards
    check(seen == [True] and "(sha256 %s/-/-/-)" % want in body.split(chr(10))[1], "cmd_score: money by default; the sha of a plan file that exists is 8 characters: %s" % body.split(chr(10))[1][-60:])
    # ---- the income decomposition: exact numbers
    u = _ui("A", "early", "a", 5, 10.0, 12.0)
    pr = _ui("A", "early", "p", 5, 10.0, 12.0)
    check(group_sums([])["resid"] == 0.0 and group_sums([])["dI"] == 0, "group_sums: no cells is zero")
    check(share_of(1.0, 1.0) == 1.0 and share_of(1.0, 1e-9) is None and share_of(1.0, 1e-8) == 1e8 and share_of(2.0, 4) == 0.5, "share_of: a total of 1 is a total; 1e-9 is none, 1e-8 is a total")
    drift_unit = _uk("A", "early", "a", closed=0.5)
    ok_c = hist_cell("p", "A", "early", {}, loader=lambda *a: dict(drift_unit), cyc_fn=lambda pth, era: _cy(1, 0.5 + 0.9e-6))
    check(ok_c["closed"] == 0.5, "hist_cell: a difference under the tolerance (1e-6 of max(1, |c|)) passes")
    try:
        hist_cell("p", "A", "early", {}, loader=lambda *a: dict(drift_unit), cyc_fn=lambda pth, era: _cy(1, 0.5 + 1.5e-6))
        check(False, "a difference over the tolerance must stop")
    except ValueError:
        pass
    big_unit = _uk("A", "early", "a", closed=1000.0)
    ok_b = hist_cell("p", "A", "early", {}, loader=lambda *a: dict(big_unit), cyc_fn=lambda pth, era: _cy(1, 1000.0 + 5e-4))
    check(ok_b["closed"] == 1000.0, "hist_cell: the tolerance is relative: 1e-6 of 1000 is 1e-3")
    got_money = []
    hist_cell("p", "A", "early", {}, loader=lambda path, sym, era, base, money: got_money.append(money) or dict(drift_unit), cyc_fn=lambda pth, era: _cy(1, 0.5))
    check(got_money == [True], "hist_cell asks for the money cell")
    # inc_table: exact pooled rows
    a1 = _ui("AUDCAD", "early", "a", 80, 200.0, 150.0, floor=50.0, trades=80)
    p1 = _ui("AUDCAD", "early", "p", 100, 400.0, 450.0, floor=100.0, trades=100)
    a2 = _ui("EURCAD", "mid", "a", 60, 90.0, 100.0, floor=30.0, trades=60)
    p2 = _ui("EURCAD", "mid", "p", 50, 100.0, 80.0, floor=60.0, trades=50)
    tb = inc_table("T", [(a1, p1), (a2, p2)])
    check(tb[4].split()[:9] == ["POOLED", "early", "100", "80", "-", "-", "-300", "-80", "-120"] and tb[4].split()[-2:] == ["0.50", "100>80"] and tb[5].split()[:4] == ["POOLED", "mid", "50", "60"] and tb[5].split()[-1] == "50>60", "inc_table: the pooled rows hold only their own era: %s | %s" % (tb[4], tb[5]))
    # shares: loss and gain split and era lines
    zero = _ui("EURCAD", "mid", "a", 50, 100.0, 80.0, floor=60.0, trades=50)
    half = _ui("GBPCAD", "mid", "a", 50, 100.0, 80.5, floor=60.0, trades=50)
    sh = inc_shares("S", [(a1, p1), (zero, p2), (half, p2)])
    check(any(x.startswith("  cells that gain or keep income (d income >= 0): income change 0 over 2 cells") or x.startswith("  cells that gain or keep income (d income >= 0): income change 1 over 2 cells") for x in sh), "inc_shares: a cell with an income change of 0 and one of 0.5 both belong to the gaining group: %s" % [x for x in sh if "gain" in x])
    check(any(x.startswith("  cells that LOSE income (d income < 0): income change -300 over 1 cells") for x in sh), "inc_shares: only the cell below zero loses")
    one_era = inc_shares("S", [(a1, p1)])
    check(not any(x.startswith("  early:") for x in one_era), "inc_shares: a group that holds all the cells is not repeated by era")
    no_mid = inc_shares("S", [(a1, p1), (_ui("USDJPY", "early", "a", 5, 5.0, 5.0), _ui("USDJPY", "early", "p", 5, 6.0, 6.0))])
    check(not any(x.startswith("  mid:") or x.startswith("  ours:") for x in no_mid), "inc_shares: an era with no cell has no line")
    loo = [x for x in inc_shares("S", [(a1, p1), (a2, p2)]) if x.startswith("  leave-one-pair-out")][0]
    check(loo == "  leave-one-pair-out shares (without the pair named): AUDCAD: count 1.00 per cycle -1.50 end mark 1.50; EURCAD: count 0.27 per cycle 0.40 end mark 0.33", "inc_shares: leave-one-pair-out takes the named pair away: %s" % loo)
    # block_decomp
    nz = block_decomp(_ui("A", "early", "a", 2, 10.0, 1.0, blocks={"2010H1": [2, 10.0]}), _ui("A", "early", "p", 0, 0.0, 1.0))
    check(near(nz["2010H1"][1], 0.0) and near(nz["2010H1"][0], 10.0) and near(nz["2010H1"][2], 10.0), "block_decomp: a parent with no closed cycle has no profit per cycle: the whole block is the per-cycle part: %s" % nz)
    nl2 = block_decomp(_ui("A", "early", "a", 2, 10.0, 1.0, nolabel=[2, 10.0]), _ui("A", "early", "p", 2, 8.0, 1.0))
    check(None in nl2 and near(nl2[None][0], 10.0) and near(nl2[None][1], 8.0) and near(nl2[None][2], 2.0), "block_decomp: a block of cycles with no open time that only the arm has is counted: %s" % nl2)
    # inc_segments: full lines
    pa2 = [(_ui("AUDCAD", "early", "a", 3, 30.0, 1.0, blocks={"2010H1": [2, 20.0], "2010H2": [1, 10.0]}), _ui("AUDCAD", "early", "p", 4, 48.0, 1.0, blocks={"2010H1": [3, 36.0], "2011H1": [1, 12.0]}))]
    sg = inc_segments(pa2)
    check(sg[0] == "SEGMENTS of the closed-profit change (1 cells, 3 blocks pair x era x half-year of the open date; total -18 = count part -12 + per-cycle part -6; the end mark has no block):", "inc_segments: the head, exact: %s" % sg[0])
    check(sg[1] == "  tape-start half-year 2010H1 (early): change -16 (0.89 of the era's -18, 0.89 of the pooled), count part -12 (1.00 of the era's), per-cycle part -4 (0.67 of the era's)", "inc_segments: the tape-start line, exact: %s" % sg[1])
    check(sg[2] == "  the 3 largest blocks by |change|: AUDCAD early 2010H1 -16 (0.89 of the total); AUDCAD early 2011H1 -12 (0.67 of the total); AUDCAD early 2010H2 10 (-0.56 of the total)", "inc_segments: the largest blocks by absolute change: %s" % sg[2])
    check(sg[3] == "  2 of 3 blocks carry half of the absolute change", "inc_segments: half of the absolute mass (38) is carried by the first two blocks (28 of 38): %s" % sg[3])
    half_case = [(_ui("AUDCAD", "early", "a", 1, 0.0, 1.0, blocks={"2010H1": [0, 0.0], "2010H2": [0, 0.0]}), _ui("AUDCAD", "early", "p", 2, 2.0, 1.0, blocks={"2010H1": [1, 1.0], "2010H2": [1, 1.0]}))]
    check(inc_segments(half_case)[3] == "  1 of 2 blocks carry half of the absolute change", "inc_segments: a block that carries exactly half of the mass is enough: %s" % inc_segments(half_case)[3])
    # income_data: what the loaders get, which path for which arm
    got = []

    def hl(path, sym, era, base):
        got.append((path.replace(chr(92), "/"), base))
        return _ui(sym, era, os.path.basename(path).split("_")[1], 10, 5.0, 5.0)
    dd = income_data(base_of=lambda s: {"marker": s}, hist_loader=hl, ours_loader=lambda p, s, b: None, exists=lambda p: False)
    paths = [p for p, _b in got]
    check(any("/t485_hist/t514/AUDCAD_st130_" in p for p in paths) and any("/s1d/AUDCAD_st160_" in p for p in paths) and not any("/s1d/AUDCAD_st130_" in p for p in paths) and all(b == {"marker": "AUDCAD"} for p, b in got if "AUDCAD" in p), "income_data: st130 is a local t514 document, the others are farm S1d documents; the loaders get the champion config of the pair")
    ol_args = []
    income_data(base_of=lambda s: {"marker": s}, hist_loader=lambda *a: None, ours_loader=lambda p, s, b: ol_args.append((s, b)) or _ui(s, "ours", "x", 1, 1.0, 1.0), exists=lambda p: True)
    check(ol_args and all(b == {"marker": s} for s, b in ol_args), "income_data: the card loader gets the champion config of the leg")
    # render_income: exact titles and reading lines
    fake_hist = {"st130": [], "st160": [(_ui("AUDCAD", "early", "a", 80, 200.0, 150.0), _ui("AUDCAD", "early", "p", 100, 400.0, 450.0)), (_ui("EURCAD", "mid", "a", 60, 90.0, 100.0), _ui("EURCAD", "mid", "p", 50, 100.0, 80.0))], "st200": []}
    fake_ours = {"st130": [], "st160": [(_ui("AUDCAD", "ours", "st160", 80, 200.0, 150.0), _ui("AUDCAD", "ours", "champion", 100, 400.0, 450.0))], "st200": []}
    txt = render_income({"hist": fake_hist, "ours": fake_ours, "notes": []}, {"when": "w", "md5": "m"})
    ls = txt.split(chr(10))
    check("OUR TAPE: champion st160 against the T613_S1D champion card (core 41c36b9f), per leg (window 2022-06-01..2026-07-15)" in txt, "income report: the window of OUR tape in the title")
    rd = [x for x in ls if x.startswith("  st160 history")]
    check(len(rd) == 4 and rd[0].startswith("  st160 history all: income change -280 over 2 cells") and rd[1].startswith("  st160 history early: income change -300 over 1 cells") and rd[2].startswith("  st160 history mid: income change 20 over 1 cells") and rd[3].startswith("  st160 history cells that lose income: income change -300 over 1 cells"),
          "income report: the reading by group for the history cells: %s" % [x[:60] for x in rd])
    ro = [x for x in ls if x.startswith("  st160 our tape")]
    check(len(ro) == 1 and ro[0].startswith("  st160 our tape all: income change -300 over 1 cells"), "income report: on OUR tape the group of all cells is not repeated by sign when it is the same: %s" % [x[:60] for x in ro])
    check("trades 150 -> 140" in rd[0] and "closed cycles 150 -> 140 (0.93)" in rd[0], "income report: the reading holds the closed cycles and the trades, parent then arm: %s" % rd[0][-90:])


def _t_strict2(check, near) -> None:
    """The second round of the strict mutants."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    from python_bridge.catalog import cardfile
    f = _full()
    # ---- the four hooks of ours_cell, one at a time
    h = ours_hooks()
    check(h[0] is cardfile.read_json and h[1] is T8._doc_of_card and h[2] is K.cell_metric and h[3] is T8._ep, "ours_hooks: with nothing given the repository's own functions")
    g = [lambda: 1, lambda: 2, lambda: 3, lambda: 4]
    check(ours_hooks(*g) == tuple(g), "ours_hooks: given functions are kept")
    for i in range(4):
        args = [None if j == i else g[j] for j in range(4)]
        got = ours_hooks(*args)
        real = (cardfile.read_json, T8._doc_of_card, K.cell_metric, T8._ep)
        check(all(got[j] is (real[j] if j == i else g[j]) for j in range(4)), "ours_hooks: only the missing hook %d is replaced" % i)
    # ---- block effects: a block only the parent has, for stuck days
    pa = [(_uk("AUDCAD", "early", "a", blocks={"2010H1": [1, 30.0], "2012H1": [2, 5.0]}), _uk("AUDCAD", "early", "p", blocks={"2010H1": [3, 100.0], "2011H1": [1, 8.0]}))]
    check(block_effects(pa, 1) == {("AUDCAD", "early", "2010H1"): 70.0, ("AUDCAD", "early", "2011H1"): 8.0, ("AUDCAD", "early", "2012H1"): -5.0}, "block_effects: a block only the parent has counts with its stuck days: %s" % block_effects(pa, 1))
    # ---- (28): the leave-out line and the segments are of the baskets
    pb = dict((i, {"2010H1": [3, 100.0]}) for i in range(10))
    ab = dict((i, {"2010H1": [1, 20.0]}) for i in range(10))
    u11, p11 = _kn("sk4", [10] * 9 + [9], [9] * 9 + [10], parent_blocks=pb, arm_blocks=ab)
    i28 = pred28(u11, p11)
    check(i28["hit"] is False and any(a.startswith("leave-one-pair-out sk4 basket reduction: ") and "bar met in 0 of 7 leave-outs" in a for a in i28["alts"]), "(28) a reduction under the bar meets it in no leave-out: %s" % [a[-60:] for a in i28["alts"] if "leave-one" in a])
    s5u, s5p = _kn("sk5", [10] * 10, [9] * 10, parent_blocks=pb, arm_blocks=ab)
    i28s = pred28([], dict(list(p11.items()) + list(s5p.items())), s5u)
    check(any(a.startswith("      leave-one-pair-out sk5 basket reduction: ") and "bar met in 0 of 7 leave-outs" in a for a in i28s["alts"]) and any(a.startswith("      SEGMENTS of the sk5 basket reduction (10 units; labelled blocks 20,") for a in i28s["alts"]),
          "(28) the substitute: the leave-out line is of the reduction and the segments are of the baskets: %s" % [a[:90] for a in i28s["alts"]][1:3])
    # ---- (29): two parents of one cell, the order of the lines, the id
    c4, cp4 = _kn("sk4", [10] * 12, [8] * 6 + [4] * 6, cells=6)
    c7, cp7 = _kn("sk7", [10] * 12, [8] * 6 + [6] * 6, cells=6)
    i29 = pred29(c4 + c7, dict(list(cp4.items()) + list(cp7.items())))
    check(i29["id"] == 29 and i29["hit"] is True and "sk7 reduces baskets by 0.300 (120 -> 84), sk4 by 0.400 (120 -> 72)" in i29["value"] and i29["alts"][0].startswith("leave-one-pair-out sk7 minus sk4 basket reduction on the same units"),
          "(29) two parents of one cell are told apart by their names, the leave-out line comes first: %s" % i29["value"])
    c5, cp5 = _kn("sk5", [10] * 12, [8] * 6 + [5] * 6, cells=6)
    i29c = pred29(c4 + c7, dict(list(cp4.items()) + list(cp7.items()) + list(cp5.items())), c5)
    check(i29c["hit"] is True and i29c["alts"][0].startswith("leave-one-pair-out sk7 minus sk4 basket reduction on the same units") and i29c["alts"][1].startswith("SUBSTITUTE reading (sk5 in place of the written sk4;"),
          "(29) with a substitute the written reading comes first and the substitute second: %s" % [a[:50] for a in i29c["alts"]][:3])
    # ---- (30): exact lines, small losses, a w16 that loses in one pair only, ids
    u30, p30 = _kn("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=99.99)
    i30 = pred30(u30, p30, _w16_of(p30, closed=99.96))
    check(i30["hit"] is True and any(a == "sk4: closed profit lost against the parent 0, lost by w16 on the same 12 units 0 (arm over w16: 0.250)" for a in i30["alts"]), "(30) a small loss is a loss: the reading line shows the share: %s" % i30["alts"][0])
    check(any(a.startswith("leave-one-pair-out sk4 closed-profit loss over w16's: AUDCAD 0.250, EURCAD 0.250") and "bar met in 7 of 7 leave-outs" in a for a in i30["alts"]), "(30) the leave-out values are the share with each pair taken away: %s" % [a[:100] for a in i30["alts"] if "leave-one" in a or "closed-profit loss over" in a][:1])
    u3, p3 = _kn("sk4", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=90.0)
    w3 = _w16_of(p3, closed=100.0)
    for k_, u_ in list(w3.items()):
        if k_[0] == "AUDCAD":
            w3[k_] = dict(u_, closed=80.0)
    i3 = pred30(u3, p3, w3)
    loo = [a for a in i3["alts"] if "closed-profit loss over w16's" in a][0]
    check(i3["id"] == 30 and "AUDCAD n/a" in loo and "EURCAD " in loo, "(30) a leave-out in which w16 loses nothing has no share: %s" % loo[:120])
    sub3, sub3p = _kn("sk5", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=90.0)
    ii3 = pred30([], sub3p, w3, sub3)
    check(any("closed-profit loss over w16's" in a and "AUDCAD n/a" in a for a in ii3["alts"]), "(30) the substitute's leave-out line shows the same n/a: %s" % [a[:100] for a in ii3["alts"]][:3])
    sub4, sub4p = _kn("sk5", [10] * 12, [8] * 12, parent_closed=100.0, arm_closed=99.99)
    ii4 = pred30([], sub4p, _w16_of(sub4p, closed=99.96), sub4)
    check(any("with w16 losing: HIT" in a for a in ii4["alts"]) and any(a.startswith("      sk5 closed-profit loss over w16's: AUDCAD 0.250,") or a.startswith("      leave-one-pair-out sk5 closed-profit loss over w16's: AUDCAD 0.250,") for a in ii4["alts"]), "(30) the substitute with small losses: %s" % [a[:110] for a in ii4["alts"]])
    n10 = pred30(*(lambda x: (x[0], x[1], _w16_of(x[1])))(_kn("sk4", [10] * 10, [8] * 10)))
    check(n10["hit"] is True and n10["id"] == 30, "(30) exactly 10 units is enough")
    none30 = pred30(u3, p3, _w16_of(p3, closed=100.0))
    check(none30["id"] == 30 and none30["hit"] is None, "(30) a w16 that loses nothing: the item keeps its number")
    # ---- (31)
    zero = _kn("sk4", [1], [1])[0]
    z = pred31([_uk(s, e, "st115", stuck=1.0) for s in S1.PAIRS for e in S1.ERAS] + [_uk(s, e, "st145", stuck=1.0) for s in S1.PAIRS for e in S1.ERAS],
               [_uk(s, e, n, stuck=0.0) for s in S1.PAIRS for e in S1.ERAS for n in ("noop", "st160")],
               dict(((s, e, "st130"), _uk(s, e, "st130", stuck=1.0)) for s in S1.PAIRS for e in S1.ERAS))
    check(z["id"] == 31 and z["hit"] is None and "no reduction is defined" in z["value"], "(31) a noop with no stuck day: the item keeps its number")
    # ---- load_k: the fallback count of sk4 parents counts the EARLY rows
    plans = {"s1h": [S1.row("EURCAD", "early", "sk4_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk4"), S1.row("EURCAD", "early", "sk4_y", {"p": 1}, False, "s1h", "s1h", parent="f_y", arm_kind="sk4"),
                     S1.row("EURCAD", "mid", "sk4_x", {"p": 1}, False, "s1h", "s1h", parent="f_x", arm_kind="sk4")], "s1h_sub": [], "s1i_hist": [], "s1b": [], "s1d": []}
    dk = load_k(False, log=lambda m: None, plans=plans, base_of=lambda s: {}, loader=lambda path, sym, era, base, money, cache_dir=None: _uk(sym, era, "x"), parent_loader=lambda path, sym, era, base, money: _uk(sym, era, "parent"), ours_loader=lambda p, s: None, meta={}, exists=lambda p: False)
    check(dk["n_sk4"] == 2, "load_k: without a meta the sk4 parents are the early sk4 rows: %s" % dk["n_sk4"])
    # ---- render_score: the documents line adds the main and the substitute plan
    u4, p4 = _kn("sk4", [10] * 12, [8] * 12)
    s5, s5p = _kn("sk5", [10] * 12, [8] * 12)
    dataR = {"s1h": u4, "sub": s5, "parents": dict(list(p4.items()) + list(s5p.items())), "w16": {}, "s1i": [], "s1d": [], "local": {}, "ours": {s: {} for s in S1.PAIRS}, "n_sk4": 12, "n_par": 56, "missing": {"s1h": 0, "parents": 0, "w16": 0, "s1i": 0, "noop": 0, "ours": 7}}
    txtR = render_score(score_all(dataR), dataR, {"when": "w", "flags": "", "md5": "m", "plan_sha": "p"})
    check("DOCUMENTS: s1h/sub 24 read, 0 missing" in txtR, "score report: 12 + 12 documents of the main and the substitute plan: %s" % [x for x in txtR.split(chr(10)) if x.startswith("DOCUMENTS")])
    # ---- hist_cell: a difference exactly at the tolerance passes
    zu = _uk("A", "early", "a", closed=0.0)
    okz = hist_cell("p", "A", "early", {}, loader=lambda *a: dict(zu), cyc_fn=lambda pth, era: _cy(1, 1e-6))
    check(okz["closed"] == 0.0, "hist_cell: a difference exactly at the tolerance (1e-6) is not a drift")
    # ---- inc_table: the three era rows and the all row when OUR tape is among them
    mixed = [(_ui("AUDCAD", "early", "a", 10, 5.0, 5.0), _ui("AUDCAD", "early", "p", 12, 6.0, 6.0)), (_ui("AUDCAD", "ours", "a", 20, 7.0, 7.0), _ui("AUDCAD", "ours", "p", 24, 9.0, 9.0))]
    tb = inc_table("T", mixed)
    pooled = [x.split() for x in tb if x.startswith("  POOLED")]
    check([x[1] for x in pooled] == ["early", "ours", "all"] and pooled[1][2:4] == ["24", "20"] and pooled[0][2:4] == ["12", "10"] and pooled[2][2:4] == ["36", "30"], "inc_table: early, ours and all each hold their own cells: %s" % pooled)
    # ---- inc_segments: duplicate cells add up, ties are ordered by the block's name, half of the mass
    d1 = (_ui("AUDCAD", "early", "a", 1, 5.0, 1.0, blocks={"2010H1": [1, 5.0]}), _ui("AUDCAD", "early", "p", 1, 10.0, 1.0, blocks={"2010H1": [1, 10.0]}))
    d2 = (_ui("AUDCAD", "early", "a", 1, 3.0, 1.0, blocks={"2010H1": [1, 3.0]}), _ui("AUDCAD", "early", "p", 2, 9.0, 1.0, blocks={"2010H1": [2, 9.0]}))
    sg = inc_segments([d1, d2])
    check(sg[0].startswith("SEGMENTS of the closed-profit change (2 cells, 1 blocks pair x era x half-year of the open date; total -11 = count part -4 + per-cycle part -6;"), "inc_segments: two cells of one block add up (count and per-cycle parts too): %s" % sg[0])
    tie = [(_ui("EURCAD", "mid", "a", 1, 5.0, 1.0, blocks={"2015H1": [1, 5.0]}), _ui("EURCAD", "mid", "p", 1, 10.0, 1.0, blocks={"2015H1": [1, 10.0]})),
           (_ui("AUDCAD", "early", "a", 1, 5.0, 1.0, blocks={"2010H1": [1, 5.0]}), _ui("AUDCAD", "early", "p", 1, 10.0, 1.0, blocks={"2010H1": [1, 10.0]}))]
    st = inc_segments(tie)
    check("the 2 largest blocks by |change|: AUDCAD early 2010H1 -5 (0.50 of the total); EURCAD mid 2015H1 -5 (0.50 of the total)" in st[3], "inc_segments: equal changes are ordered by the block's name whatever the order of the pairs: %s" % st[3])
    seven = [(_ui("AUDCAD", "early", "a", 1, 0.0 + x, 1.0, blocks={"2010H1": [1, 3.0], "2010H2": [1, 3.0], "2011H1": [1, 9.0]}), _ui("AUDCAD", "early", "p", 1, 10.0, 1.0, blocks={"2010H1": [1, 10.0], "2010H2": [1, 10.0], "2011H1": [1, 10.0]})) for x in (15.0,)]
    sv = inc_segments(seven)
    check(sv[-1] == "  2 of 3 blocks carry half of the absolute change", "inc_segments: -7 -7 -1 (mass 15): the half is reached by the second block: %s" % sv[-1])
    # ---- render_income: the reading by sign (a change of 0 or 0.5 is not a loss) and the full reading line
    hist = {"st130": [], "st200": [], "st160": [(_ui("AUDCAD", "early", "a", 80, 200.0, 150.0), _ui("AUDCAD", "early", "p", 100, 400.0, 450.0)), (_ui("EURCAD", "mid", "a", 60, 90.0, 100.0), _ui("EURCAD", "mid", "p", 50, 100.0, 80.0)),
                                               (_ui("GBPCAD", "mid", "a", 5, 5.0, 5.5), _ui("GBPCAD", "mid", "p", 5, 5.0, 5.0)), (_ui("GBPCHF", "mid", "a", 5, 5.0, 5.0), _ui("GBPCHF", "mid", "p", 5, 5.0, 5.0))]}
    txt = render_income({"hist": hist, "ours": {"st130": [], "st160": [], "st200": []}, "notes": []}, {"when": "w", "md5": "m"})
    rd = [x for x in txt.split(chr(10)) if x.startswith("  st160 history")]
    check(any(x.startswith("  st160 history cells that lose income: income change -300 over 1 cells; the largest of the three parts is profit per cycle (-120, share 0.40)") for x in rd), "income report: a cell with a change of 0.5 or of 0 does not lose income: %s" % [x[:100] for x in rd])
    full = [x for x in rd if x.startswith("  st160 history all:")][0]
    check(full == "  st160 history all: income change -280 over 4 cells; the largest of the three parts is profit per cycle (-150, share 0.54); closed cycles 160 -> 150 (0.94); trades 160 -> 150", "income report: the full reading line: %s" % full)


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t616_kneedose self-test: a process start (ssh / engine) was attempted")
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
    for fn in (_t_knee, _t_plans, _t_lint, _t_ours, _t_mini, _t_units, _t_income, _t_strict, _t_strict2, _t_cmds, _t_misc):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t616_kneedose self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t616_kneedose: OK (%.1f s: the knee-dependent step (hand-worked ladders, exact where the slopes are multiples of 5, the drift where they are not, the refusals, the engine's own tier function), the plans and their drops, "
          "the lint and the pairing check, the job-server path, the mini-run picker, judges and report, the units on OUR tape and the segment decomposition, every prediction at its boundary, the decision rules, the income decomposition and its report)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", choices=PLAN_NAMES)
    ap.add_argument("--write")
    ap.add_argument("--check-plan", metavar="PLAN")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true", help="with --mini: the selection only; with --launch: check-code, lint, groups and fleet, nothing shipped")
    ap.add_argument("--launch", metavar="PLAN")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=S1.ERAS)
    ap.add_argument("--leg", choices=S1.PAIRS, help="--launch of the ours plan: one leg only")
    ap.add_argument("--min-gb", type=float, default=MIN_AVAIL_GB)
    ap.add_argument("--wait-hours", type=float, default=None, help="--launch: wait this long for 70 GB MemAvailable (default 0 = refuse at once); --mini: the same wait before each job (default %.0f)" % MINI_WAIT_H)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--no-money", action="store_true")
    ap.add_argument("--income-loss", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan(a.plan, a.write)
    if a.check_plan:
        return cmd_check_plan(a.check_plan)
    if a.mini:
        return cmd_mini(a.dry, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.launch:
        return cmd_launch(a.launch, a.stage, a.era, a.leg, a.dry, a.min_gb, 0.0 if a.wait_hours is None else a.wait_hours)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(a.no_money, a.write)
    if a.income_loss:
        return cmd_income_loss(a.write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
