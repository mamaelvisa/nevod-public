#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric) through scripts/t613_stage1.py paired_lines, not from cards, so scripts/verdict_table.py cannot take them; each one is PAIRED (an arm against its parent / the static noop on the SAME window), DECOMPOSED (closed profit and end mark apart, floor apart) and carries a trades column
"""T-613 VARIANTS S1e / S1f: the plan emitter, the judged mini-run, the launcher and the scorer of predictions (17)-(23) of predict_1024v.

The variants are designed in docs/tasks.yaml T-613 (predict_1024v, written 00:25 24.10 BEFORE any run of S1e / S1f; its predictions and decision rules are not edited here).
This module IMPORTS scripts/t613_stage1.py (the model: plan lint, arm formulas, draw documents, the launcher with its memory-sized fleet, units and their cache, the paired tables) and edits nothing of it.
It starts no engine locally; the only machine it talks to is the farm, through t614's own SshFarm, and only in --mini and --launch.

DEFINITIONS (fixed before any S1e / S1f outcome existed)
  S1e  THE 7 CHAMPIONS ON THE STATIC ROUTE (the route of the live bots): the plan of S1d (t613_stage1.plan_s1d: the same noop / st160 / st200 patches over the champion card config, the noop is t514's no-op patch) with
        static True; the farm worker adds use_adx_gate False and keeps the arm name exactly as run_history(static=True) does (t614_farm_worker.effective_patch).  7 pairs x 3 arms x 2 eras = 42 jobs, sub s1e,
        documents logs/t614_farm_pool/s1e/<SYM>_<noop|st160|st200>_<window>.farm.json.gz.  The PARENT of an arm is the STATIC noop of the same cell, run on the farm in the same plan (no local static noop of a champion exists).
  S1f  THE 8 SEED-1004 CANDIDATES PER CELL (logs/t509/levp_<SYM>.json parents, f_<hex> documents in logs/t485_hist/pool, both eras, adaptive route), three arms against their f_ parent:
        mdp     mult_stop_base of both sides RAISED by 3, never above the side's own max_open_orders (the one rule of SupervisorConfig.validate() that touches mult_stop: mult_stop <= max_open_orders, so the cap IS the
                repair; the ceiling itself is not touched, hence nothing of t601_b1.repair_side applies); a side at 0 ('uncapped natively') or already at the ceiling is left as it is; an arm that changes NO lot of the
                15-knee ladder on either side (t363_geometry.ladder, as stage 1 judged md) is DROPPED and counted;
        w16mdp  step x1.6 on both sides (take held) AND the mdp patch; dropped together with mdp (without the depth part it is the S1b arm w16, whose document exists);
        w20     step x2.0 on both sides, take held.
        Names mdp_<hex>, w16mdp_<hex>, w20_<hex> (the hex of the f_ parent), sub s1f, adaptive route (static False, driver per_side).  Every patched config goes through validate() (t514.config_problems).
  BASKET     a cycle of 365 days or more (an open cycle counts at its age at the tape end); STUCK DAYS = days beyond day 180 (t613_probe.extras_of, the definitions of t612 / t594).
  PAIRED     an arm against its parent on the SAME window: won / lost / tied by the yearly ratio with the project's tie band; income only ever as a DIFFERENCE split into closed profit and end mark; the floor is the
             piggy-bank floor of t508 (a positive ratio, never a ratio across negative medians); a trades column is in every table.
  LEAVE-ONE-PAIR-OUT  the headline reduction of an item recomputed with each pair left out in turn; the item's bar is applied to every leave-out and the pairs whose removal flips the bar are named.
  TWO READINGS  (21) and (22) name 'w16 (17.3 percent)': the written bar uses that number, and the same arm is also read against w16 on the SAME units (the S1b w16 farm documents of the same parents).  When the two
             readings give different words the item is SPLIT and both are printed; the builder does not pick one.

COMMANDS
    python -X utf8 scripts/t613_variants.py --self-test
    python -X utf8 scripts/t613_variants.py --plan s1e|s1f --write logs/t613/plan_<name>.json
    python -X utf8 scripts/t613_variants.py --check-plan logs/t613/plan_s1f.json
    python -X utf8 scripts/t613_variants.py --mini [--dry]               # the judged mini-run on the farm, five jobs ONE AT A TIME, each started only with MemAvailable >= 70 GB; writes docs/reports/T613_variants_mini.txt
    python -X utf8 scripts/t613_variants.py --launch PLAN [--stage N] [--era early|mid] [--dry] [--min-gb 70] [--wait-hours 0]
    python -X utf8 scripts/t613_variants.py --progress
    python -X utf8 scripts/t613_variants.py --score [--no-money] [--write PATH]    # predictions (17)-(23) HIT / MISS by their text, the paired tables, leave-one-pair-out

THE MINI-RUN HAS FIVE JOBS, NOT FOUR.  S1e st160 is judged against its parent, the static noop of the same cell, and no document of it exists anywhere: the static noop of that cell is the fifth job (it is one of the
42 jobs of the plan, so the launch skips it by key afterwards).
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
T = S1.T                                          # noqa: E402 - t612 helpers: tie_verdict
T14 = S1.T14                                      # noqa: E402 - the farm path
W = S1.W                                          # noqa: E402

PROV = S1.PROV
SUB_E, SUB_F = "s1e", "s1f"
KIND_E, KIND_F = "s1e", "s1f"
VARIANT_KINDS = (KIND_E, KIND_F)
PLAN_NAMES = ("s1e", "s1f")
PLAN_PATH = S1.PLAN_PATH
E_ARMS = ("noop", "st160", "st200")               # = S1.S1D_ARMS: the arms of S1d on the static route
F_ARMS = ("mdp", "w16mdp", "w20")
DEPTH_ARMS = ("mdp", "w16mdp")                    # the arms that carry the raised mult_stop
K_W20 = 2.0
DEPTH_RAISE = 3
DEFAULT_MAX_OPEN = 15                             # SupervisorConfig.max_open_orders_base_<side> default; a card config without the field runs on it
WHY_NOTHING, WHY_LADDER, WHY_INVALID = "nothing", "ladder", "invalid"
WHY_TEXT = {WHY_NOTHING: "the arm changes nothing (no field to raise or scale)",
            WHY_LADDER: "the lot ladder stays the candidate's own (the lot cap binds below the raised stop): the run would repeat its parent cycle for cycle",
            WHY_INVALID: "the patched config is invalid: "}
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T613_variants_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T613_variants_score.txt")
EXPECT_CORE = "41c36b9f"                          # core_sha256()[:8] of the engine the prediction names
MIN_AVAIL_GB = 70.0                               # a farm job of the mini-run starts only with at least this much MemAvailable
MEM_POLL_S = 300.0
MINI_WAIT_H = 6.0                                 # the mini-run waits this long for MemAvailable of 70 GB before each job
MEM_TRIES = 3                                     # reads of MemAvailable before a connection error is believed
JOB_TRIES = 2                                     # a farm job whose ssh call dropped is asked again once (the resume by key makes it safe)
MINI_E_SYM = "EURCAD"
N_CELLS = len(S1.PAIRS) * len(S1.ERAS)            # 14 history cells of S1e

# the scorer: the numbers of predict_1024v (docs/tasks.yaml T-613), word for word
W16_REDUCTION = 0.173                             # 'w16 (17.3 percent)': the S1b reduction of baskets the text names
P17_DROP = 0.15                                   # (17) days beyond day 180 of st160 at least 15 percent lower than the static noop
P18_WON = 8                                       # (18) the yearly ratio of st160 won in at least 8 of the 14 cells
P19_LOWER = 10                                    # (19) the piggy floor of st160 lower in at least 10 of 14 cells
P20_DROP, P20_FLOOR = 0.10, 1.10                  # (20) baskets down by at least 10 percent AND the median floor ratio at least 1.10
P21_POINTS = 0.05                                 # (21) w16mdp exceeds the w16 reduction by at least 5 points
P22_POINTS = 0.05                                 # (22) w20 within 5 points of the w16 reduction
NEEDS = {17: ("s1e",), 18: ("s1e",), 19: ("s1e",), 20: ("s1f", "parents"), 21: ("s1f", "parents", "w16"), 22: ("s1f", "parents", "w16"), 23: ("s1f", "parents")}

say = S1.say
ge, le, _f = S1.ge, S1.le, S1._f


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


# ============================================================================== arms

def side_cap(cfg: dict, side: str) -> int:
    """The side's own max_open_orders (the field of the config, else the default the engine runs on)."""
    return int(cfg.get("max_open_orders_base_%s" % side) or DEFAULT_MAX_OPEN)


def depth_raise_patch(cfg: dict, up: int = DEPTH_RAISE) -> tuple:
    """(patch, notes): mult_stop_base of both sides raised by `up`, never above the side's max_open_orders (validate(): mult_stop <= max_open_orders).  A side at 0 ('uncapped natively') or already at its
    ceiling is left as it is and said - raising 'uncapped' would turn it into 'frozen at knee 3'."""
    out, notes = {}, []
    for side in ("buy", "sell"):
        f = "%s_%s" % (S1.STOP, side)
        v = int(cfg.get(f) or 0)
        cap = side_cap(cfg, side)
        if v == 0:
            notes.append("%s is 0 (uncapped natively): left as it is" % f)
        elif v >= cap:
            notes.append("%s is %d, at the ceiling max_open_orders_base_%s %d: nothing above it, left as it is" % (f, v, side, cap))
        else:
            nv = min(v + up, cap)
            out[f] = nv
            if v + up > cap:
                notes.append("%s raised %d -> %d (asked %d, repaired to the ceiling %d)" % (f, v, nv, v + up, cap))
    return out, notes


def f_arm_patch(cfg: dict, arm: str) -> tuple:
    """(extra patch over `cfg`, notes) of an S1f arm.  An empty patch means the arm changes nothing for this config.  The step fields and the stop fields never overlap, so w16mdp is the union."""
    if arm == "mdp":
        return depth_raise_patch(cfg)
    if arm == "w20":
        return S1.geom_patch(cfg, K_W20), []
    if arm == "w16mdp":
        dep, notes = depth_raise_patch(cfg)
        extra = S1.geom_patch(cfg, S1.K_W16)
        extra.update(dep)
        return extra, notes
    raise ValueError("unknown S1f arm %r" % (arm,))


# ============================================================================== plans

def plan_s1e(base_of, ref_of, problems=S1.cfg_problems) -> tuple:
    """(rows, notes): the S1d plan (noop / st160 / st200 of the champions, both eras) with the STATIC route switched on and the sub / kind of this module."""
    rows, notes = S1.plan_s1d(base_of, ref_of, problems)
    return [dict(r, static=True, sub=SUB_E, kind=KIND_E) for r in rows], notes


def plan_s1f(base_of, fresh_of, levp_of, problems=S1.cfg_problems, ladder_same_fn=None) -> tuple:
    """(rows, notes, drops, n_parents): mdp / w16mdp / w20 of the 8 seed-1004 candidates per pair, both eras.  base_of(sym) = the champion's card config, fresh_of(sym) = the seed-1004 draw document,
    levp_of(sym) = the levp document.  drops = {(arm, why): count}.  An mdp or w16mdp arm whose raised stop leaves the lot ladder as it is (or has nothing to raise) is not emitted and is said."""
    ladder_same_fn = ladder_same_fn or S1.ladder_same_cfg
    rows, notes, drops, n_par = [], [], {}, 0
    for sym in S1.PAIRS:
        base, fresh, levp = base_of(sym), fresh_of(sym), levp_of(sym)
        for par in S1.levp_parents(levp):
            n_par += 1
            ppatch = dict(fresh["patch"][par])
            cfg = dict(base)
            cfg.update(ppatch)
            dep, _n = depth_raise_patch(cfg)
            if not dep:
                why_dep = WHY_NOTHING
            elif ladder_same_fn(cfg, dict(cfg, **dep)):
                why_dep = WHY_LADDER
            else:
                why_dep = None
            for arm in F_ARMS:
                nm = "%s_%s" % (arm, par.split("_", 1)[1])
                extra, nts = f_arm_patch(cfg, arm)
                why = why_dep if arm in DEPTH_ARMS else (None if extra else WHY_NOTHING)
                detail = ""
                patch = dict(ppatch)
                patch.update(extra)
                if why is None:
                    bad = problems(sym, dict(base, **patch))
                    if bad:
                        why, detail = WHY_INVALID, "; ".join(bad)[:200]
                if why is not None:
                    drops[(arm, why)] = drops.get((arm, why), 0) + 1
                    notes.append("%s %s: NOT EMITTED - %s%s" % (sym, nm, WHY_TEXT[why], detail))
                    continue
                for n in nts:
                    notes.append("%s %s: %s" % (sym, nm, n))
                for era in S1.ERAS:
                    rows.append(S1.row(sym, era, nm, patch, False, SUB_F, KIND_F, parent=par, arm_kind=arm, scaled=extra, notes=nts, champion=S1.cref_text(fresh)))
    return rows, notes, drops, n_par


def drop_summary(drops: dict, n_par: int) -> list:
    """One line per S1f arm: parents emitted (and the jobs they make), and why the others were dropped."""
    out = []
    for arm in F_ARMS:
        gone = dict((w, v) for (a, w), v in drops.items() if a == arm)
        emitted = n_par - sum(gone.values())
        out.append("S1f %-6s: %d of %d parents emitted = %d jobs; dropped %d (nothing to change %d, lot ladder unchanged %d, invalid config %d)" % (
            arm, emitted, n_par, emitted * len(S1.ERAS), sum(gone.values()), gone.get(WHY_NOTHING, 0), gone.get(WHY_LADDER, 0), gone.get(WHY_INVALID, 0)))
    return out


def build_plan(name: str) -> tuple:
    """(rows, notes, drops, n_parents) of s1e / s1f from the files on disk."""
    import t485_reserve as R
    import t514_lever_tournament as K
    if name == "s1e":
        rows, notes = plan_s1e(K.champion_card_config, R.champion_ref)
        return rows, notes, {}, 0
    if name == "s1f":
        return plan_s1f(K.champion_card_config, S1.old_draw, lambda s: json.load(io.open(S1.LEVP_PATH % s, encoding="utf-8")))
    raise SystemExit("[T-613v] unknown plan %r (s1e s1f)" % (name,))


def arm_label(r: dict) -> str:
    return r.get("arm_kind") or r["arm"]


def plan_summary(rows: list) -> str:
    by = {}
    for r in rows:
        k = (r["kind"], arm_label(r), r["era"])
        by[k] = by.get(k, 0) + 1
    return ", ".join("%s %s %s %d" % (k, a, e, n) for (k, a, e), n in sorted(by.items())) + " = %d jobs" % len(rows)


def rel(path: str) -> str:
    """The path relative to the repository (the path itself when it lies on another drive)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def cmd_plan(name: str, write: str, log=say) -> int:
    with S1.cached_cards():
        rows, notes, drops, n_par = build_plan(name)
    for n in notes:
        log("[T-613v] note: " + n)
    if name == "s1f":
        log("[T-613v] stage 1 dropped 29 of 55 md arms for an unchanged ladder (and 1 with nothing to lower) in the same 56 parents")
        for ln in drop_summary(drops, n_par):
            log("[T-613v] " + ln)
    path = S1.write_plan(rows, write or PLAN_PATH % name)
    log("[T-613v] plan %s: %s -> %s (sha256 %s)" % (name, plan_summary(rows), rel(path), S1.file_sha(path)))
    return 0


# ============================================================================== lint (no ssh, no engine)

@contextlib.contextmanager
def extended_subs():
    """The lint of t613_stage1 refuses a sub it does not know; the variants' two are added for the duration of one call."""
    old = S1.SUB
    S1.SUB = dict(old, **{SUB_E: SUB_E, SUB_F: SUB_F})
    try:
        yield
    finally:
        S1.SUB = old


def pairing_problems(rows: list, base_of, fresh_of=None) -> list:
    """The arm / patch pairing of every row, recomputed from the champion card config (and, for S1f, the parent's draw patch) by the arm formulas: kind, sub, route, arm, name, scaled fields, patch."""
    fresh_of = fresh_of or S1.old_draw
    bad, bases, draws = [], {}, {}
    for i, r in enumerate(rows):
        tag = "row %d (%s %s %s)" % (i, r.get("sym"), r.get("era"), r.get("arm"))
        if "sym" not in r:
            continue                                                   # the model's lint reports a row without its fields
        k = r.get("kind")
        if k not in VARIANT_KINDS:
            bad.append("%s: kind %r is not a variant kind" % (tag, k))
            continue
        want_sub = SUB_E if k == KIND_E else SUB_F
        if r.get("sub") != want_sub:
            bad.append("%s: sub %r, a %s row lives in sub %s" % (tag, r.get("sub"), k, want_sub))
        if r["sym"] not in bases:
            bases[r["sym"]] = base_of(r["sym"])
        base = bases[r["sym"]]
        patch = r.get("config_patch") or {}
        if k == KIND_E:
            if r.get("static") is not True:
                bad.append("%s: an S1e row runs on the STATIC route" % tag)
            if r.get("arm") not in E_ARMS:
                bad.append("%s: arm outside %s" % (tag, E_ARMS))
                continue
            want = {"max_spread": base.get("max_spread", 50)} if r["arm"] == "noop" else S1.arm_patch(base, r["arm"])[0]
            if patch != want:
                bad.append("%s: patch %s differs from the arm formula %s" % (tag, patch, want))
            continue
        if r.get("static"):
            bad.append("%s: an S1f row runs on the ADAPTIVE route" % tag)
        ak, par, sc = r.get("arm_kind"), r.get("parent"), r.get("scaled")
        if ak not in F_ARMS:
            bad.append("%s: arm_kind %r outside %s" % (tag, ak, F_ARMS))
            continue
        if not par or r.get("arm") != "%s_%s" % (ak, str(par).split("_", 1)[1]):
            bad.append("%s: name does not follow arm_kind and parent (%r, %r)" % (tag, ak, par))
            continue
        if not sc:
            bad.append("%s: no scaled fields recorded" % tag)
            continue
        if r["sym"] not in draws:
            draws[r["sym"]] = fresh_of(r["sym"])["patch"]
        draw = draws[r["sym"]]
        if par not in draw:
            bad.append("%s: parent %s is not in the seed-1004 draw of the pair" % (tag, par))
            continue
        ppatch = dict(draw[par])
        cfg = dict(base)
        cfg.update(ppatch)
        want_extra = f_arm_patch(cfg, ak)[0]
        if sc != want_extra:
            bad.append("%s: scaled %s differs from the arm formula %s" % (tag, sc, want_extra))
        if dict(ppatch, **sc) != patch:
            bad.append("%s: patch is not the parent's draw patch plus the scaled fields" % tag)
        for f, v in sc.items():
            if f.startswith(S1.STOP) and not (cfg.get(f) < v <= side_cap(cfg, f.rsplit("_", 1)[1])):
                bad.append("%s: %s = %s is not above the parent's %s and within the ceiling %d" % (tag, f, v, cfg.get(f), side_cap(cfg, f.rsplit("_", 1)[1])))
    return bad


def variant_lint(rows: list, fresh_of=None, **kw) -> dict:
    """t613_stage1.check_plan (row shape, validate() of every patched config, one key per job, tapes in the manifest, the champion of today, resume state) with the variants' subs admitted, plus the pairing check
    and the local f_ parent document of every S1f row (a warning with its count when it is missing)."""
    with extended_subs():
        rep = S1.check_plan(rows, **kw)
    base_of = kw.get("base_of")
    if base_of is None:
        import t514_lever_tournament as K
        base_of = K.champion_card_config
    rep["problems"] = list(rep["problems"]) + pairing_problems(rows, base_of, fresh_of)
    exists = kw.get("exists", os.path.exists)
    nref = 0
    for r in rows:
        if r.get("kind") == KIND_F and r.get("parent") and not exists(S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool")):
            nref += 1
            if nref <= 3:
                rep["warnings"] = list(rep["warnings"]) + ["local f_ parent document missing: %s %s %s" % (r["sym"], r["era"], r["parent"])]
    if nref:
        rep["warnings"] = list(rep["warnings"]) + ["%d local f_ parent documents missing in all" % nref]
    return rep


def cmd_check_plan(path: str, log=say) -> int:
    with S1.cached_cards():
        return S1._cmd_check_plan_impl(path, log, checker=variant_lint)


def cmd_progress(log=say) -> int:
    with S1.cached_cards():
        for name in PLAN_NAMES:
            p = PLAN_PATH % name
            if not os.path.exists(p):
                log("[T-613v] %s: no plan file %s" % (name, rel(p)))
                continue
            rows = S1.load_plan(p)
            jobs = T14.plan_jobs(rows)
            n = sum(1 for j in jobs if T14.already_written(j))
            log("[T-613v] %s: %d of %d farm documents written (%s)" % (name, n, len(jobs), plan_summary(rows)))
    return 0


# ============================================================================== the farm: memory gate, launch

def parse_avail_gb(text: str):
    """GB from a `grep MemAvailable /proc/meminfo` answer ('MemAvailable:  187821056 kB'), None when it cannot be read."""
    try:
        return float(text.split()[1]) / 1048576.0
    except (IndexError, ValueError):
        return None


def read_avail_gb(farm, tries: int = MEM_TRIES, sleep=time.sleep, out=say):
    """MemAvailable of the farm in GB; a dropped connection is asked again (`tries` reads), None when it never answers."""
    for i in range(tries):
        try:
            rc, o = farm.run("grep MemAvailable /proc/meminfo\n", 120)
        except Exception as e:                                   # noqa: BLE001 - a connection error is retried, not believed
            out("[T-613v] MemAvailable read %d of %d failed (%s: %s)" % (i + 1, tries, type(e).__name__, str(e)[:100]))
            sleep(5)
            continue
        gb = parse_avail_gb(o)
        if gb is not None:
            return gb
        sleep(5)
    return None


def wait_for_memory(farm, min_gb: float = MIN_AVAIL_GB, max_wait_s: float = 0.0, poll_s: float = MEM_POLL_S, sleep=time.sleep, clock=time.time, out=say) -> tuple:
    """(ok, gb): True as soon as the farm shows at least `min_gb` GB MemAvailable; otherwise the read is repeated every `poll_s` seconds until `max_wait_s` has passed."""
    t0 = clock()
    while True:
        gb = read_avail_gb(farm, sleep=sleep, out=out)
        if gb is not None and ge(gb, min_gb):
            return True, gb
        out("[T-613v] MemAvailable %s GB, at least %.0f GB is needed to start%s" % (_f(gb, "%.1f"), min_gb, ("; waiting" if clock() - t0 < max_wait_s else "; not waiting any more")))
        if clock() - t0 >= max_wait_s:
            return False, gb
        sleep(poll_s)


def mem_gate(min_gb: float = MIN_AVAIL_GB, wait_s: float = 0.0, out=say, **kw):
    """The memory question of the mini-run as a function of the farm: wait_for_memory with these limits."""
    return lambda farm: wait_for_memory(farm, min_gb, wait_s, out=out, **kw)


def cmd_launch(plan_path: str, stage=None, era=None, dry: bool = False, min_gb: float = MIN_AVAIL_GB, wait_hours: float = 0.0, farm=None, launcher=None, sleep=time.sleep, clock=time.time, out=say) -> int:
    """t613_stage1.launch with the variants' lint.  Refuses (exit 3) unless the farm shows `min_gb` GB MemAvailable within `wait_hours`; the launcher itself refuses unless --check-code exits 0, the lint is clean, and sizes
    the fleet by the memory it finds."""
    farm = farm or T14.SshFarm()
    ok, gb = wait_for_memory(farm, min_gb, wait_hours * 3600.0, sleep=sleep, clock=clock, out=out)
    if not ok:
        out("[T-613v] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs (stage 2 of T-613 shares the farm); try again later or pass --wait-hours" % (_f(gb, "%.1f"), min_gb))
        return 3
    out("[T-613v] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, min_gb))
    return (launcher or S1.launch)(plan_path, stage, era, farm=farm, dry=dry, hooks={"lint": variant_lint})


# ============================================================================== the judged mini-run

MINI_PRED = ("PREDICTION (in this script before the first farm job, written 00:44 24.10 by date): all 5 jobs finish with a document; every patched field in a document's config_patch equals the asked value "
             "(V1 holds max_spread and use_adx_gate False, V2 the step fields x1.6 and use_adx_gate False, V3 the raised mult_stop, V4 step x1.6 plus the raised mult_stop, V5 step x2.0); V1 differs from the champion's "
             "local ADAPTIVE noop in at least one cycle (the static route fired); V2 differs from V1 in at least one cycle; V3, V4 and V5 differ from their local f_ parent in at least one cycle (V3 in a smaller number: "
             "the raised stop acts only on deep baskets); the static documents (V1, V2) say static True and the adaptive ones (V3-V5) static False, driver per_side; the farm core_sha256[:8] equals the local one "
             "and both are 41c36b9f; wall time per early job at most 1.5 times 190 s and peak memory at most 13.1 GB; every job starts with MemAvailable of at least 70 GB.")


def find_rows(rows: list, **sel) -> list:
    return [r for r in rows if all(r.get(k) == v for k, v in sel.items())]


def pick_rows_v(plans: dict) -> list:
    """[(tag, row, why)] of the mini-run: V1/V2 the static noop and st160 of MINI_E_SYM early; V3/V4/V5 mdp / w16mdp / w20 of ONE parent, the first early mdp row (plan order) whose parent also has the other two arms."""
    e, f = plans[KIND_E], plans[KIND_F]
    noop, st = find_rows(e, sym=MINI_E_SYM, era="early", arm="noop"), find_rows(e, sym=MINI_E_SYM, era="early", arm="st160")
    if not noop or not st:
        raise SystemExit("[T-613v] the mini-run has no S1e noop / st160 row for %s early" % MINI_E_SYM)
    pick = None
    for r in f:
        if r["era"] == "early" and r.get("arm_kind") == "mdp":
            trio = [find_rows(f, sym=r["sym"], era="early", parent=r["parent"], arm_kind=k) for k in ("w16mdp", "w20")]
            if all(trio):
                pick = (r, trio[0][0], trio[1][0])
                break
    if pick is None:
        raise SystemExit("[T-613v] the mini-run has no early parent with all three S1f arms")
    return [("V1", noop[0], "S1e static noop (the parent of V2; the static route fired against the adaptive noop)"),
            ("V2", st[0], "S1e st160 on the static route (step x1.6, take held) against the static noop V1"),
            ("V3", pick[0], "S1f mdp: mult_stop raised by 3 against the f_ parent"),
            ("V4", pick[1], "S1f w16mdp: step x1.6 and the raised mult_stop, same parent"),
            ("V5", pick[2], "S1f w20: step x2.0, take held, same parent")]


def mini_flow(picked: list, farm, run_job, wait_mem, out=say, done_fn=None, on_start=None) -> list:
    """The jobs ONE AT A TIME: before each one wait_mem(farm) -> (ok, GB) must say go; a refusal stops the flow.  [(tag, rc, GB at the start)]; run_job(row) -> rc.
    A job whose document is already written (done_fn(row), an earlier invocation of the mini-run) is not started again and needs no memory: (tag, 0, None).
    on_start(tag, GB) is called when a job is about to start, BEFORE it runs, so the reading survives an invocation that is cut short."""
    res = []
    for tag, r, _why in picked:
        if done_fn is not None and done_fn(r):
            out("[T-613v] %s (%s %s %s %s): the farm document is already written, not started again" % (tag, r["kind"], r["sym"], r["era"], r["arm"]))
            res.append((tag, 0, None))
            continue
        ok, gb = wait_mem(farm)
        if not ok:
            out("[T-613v] %s not started: MemAvailable %s GB" % (tag, _f(gb, "%.1f")))
            res.append((tag, None, gb))
            break
        out("[T-613v] %s starts (%s %s %s %s) with MemAvailable %.1f GB" % (tag, r["kind"], r["sym"], r["era"], r["arm"], gb))
        if on_start is not None:
            on_start(tag, gb)
        res.append((tag, run_job(r), gb))
    return res


def with_retry(fn, tries: int = JOB_TRIES, sleep=time.sleep, out=say):
    """fn() again after a dropped ssh call (OSError, RuntimeError, SystemExit are NOT retried: those are refusals of the farm path); the last error is raised."""
    import subprocess
    last = None
    for i in range(tries):
        try:
            return fn()
        except (OSError, subprocess.SubprocessError) as e:
            last = e
            out("[T-613v] the farm call failed (%s: %s), attempt %d of %d" % (type(e).__name__, str(e)[:100], i + 1, tries))
            sleep(20)
    raise last


def merge_mem_state(path: str, plan_sha: str, new: dict) -> dict:
    """{tag: GB} of every start of the mini-run so far: the readings of earlier invocations (kept in `path` while the plan files are the same) plus the new ones (not None)."""
    prev = {}
    try:
        with io.open(path, encoding="utf-8") as f:
            st = json.load(f)
        if st.get("plan") == plan_sha:
            prev = dict(st.get("mem") or {})
    except (OSError, ValueError, AttributeError):
        prev = {}
    prev.update(dict((t, g) for t, g in new.items() if g is not None))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"plan": plan_sha, "mem": prev}, f, sort_keys=True)
    return prev


def core_line(local_core: str, farm_core) -> tuple:
    """(ok, text): the born-on core of the farm tree against the local one and against the core the prediction names."""
    same = farm_core is not None and farm_core == local_core
    named = local_core == EXPECT_CORE and farm_core == EXPECT_CORE
    return same, "core_sha256[:8] local %s, farm %s, equal %s, the predicted %s: %s" % (local_core, farm_core, "yes" if same else "NO", EXPECT_CORE, "HIT" if named else "MISS")


def farm_core_of(farm) -> str:
    """core_sha256()[:8] of the python_bridge the farm worker imports (/home/worker/t614), asked of the farm's own interpreter; None when the answer is not eight hex characters."""
    rc, o = farm.run("cd %s && %s -c 'from python_bridge import provenance; print(provenance.core_sha256()[:8])'\n" % (T14.FARM_ROOT, T14.FARM_PY), 300)
    m = re.findall(r"\b[0-9a-f]{8}\b", o)
    return m[-1] if m else None


def unit_line(label: str, u) -> str:
    if u is None:
        return "    %s: no unit" % label
    mon = ("closed profit %.0f, end mark %.0f, floor %.0f, trades %s" % (u["closed"], u["endmark"], u["floor"], u["trades"])) if u.get("income") is not None else "money not computed"
    return "    %-34s baskets %d, stuck days %.0f, cycles %d; %s" % (label, u["n365"], u["stuck"], u["n_cyc"], mon)


def render_mini_v(results: list, info: dict) -> str:
    L = ["T-613 VARIANTS S1e / S1f: THE JUDGED MINI-RUN ON THE FARM (five jobs, one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t613_variants.py --mini` from the farm documents logs/t614_farm_pool/{s1e,s1f}, the local documents of logs/t485_hist (pool: the f_ parent; t514: the champion's adaptive noop) "
         "and the plan files logs/t613/plan_{s1e,s1f}.json (sha256 %s); script md5 %s; farm code tree digest %s (check-code exit %s); prediction: MINI_PRED of the script, written before the first job." % (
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
    return "\n".join(L) + "\n"


def mini_exit(rc_by_tag: list, results: list, core_ok: bool) -> int:
    """0 only when every job ran (rc 0), every judged job passed and the farm core is the local one."""
    return 0 if (rc_by_tag and all(rc == 0 for _t, rc, _g in rc_by_tag) and len(rc_by_tag) == len(results) and all(r["ok"] for r in results) and core_ok) else 1


def cmd_mini(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(dry, wait_hours, log)


def _cmd_mini_impl(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    import t485_reserve as R
    import t514_lever_tournament as K
    from python_bridge import provenance
    plans = {}
    for name in PLAN_NAMES:
        p = PLAN_PATH % name
        if not os.path.exists(p):
            raise SystemExit("[T-613v] the plan file %s is missing: run --plan %s --write first" % (rel(p), name))
        plans[name] = S1.load_plan(p)
    plan_sha = "/".join(S1.file_sha(PLAN_PATH % n)[:8] for n in PLAN_NAMES)
    picked = pick_rows_v(plans)
    all_rows = [r for _t, r, _w in picked]
    rep = variant_lint(all_rows)
    log("[T-613v] mini-run: %d jobs (%s); lint: %d problems, plan sha256 %s" % (len(all_rows), ", ".join(t for t, _r, _w in picked), len(rep["problems"]), plan_sha))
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
        log("[T-613v] REFUSED: --check-code exited %s" % rc_code)
        return 2
    out = log
    farm = T14.SshFarm()
    state_path = os.path.join(S1.LOG_DIR, "variants_mini_state.json")
    rc_by_tag = mini_flow(picked, farm, lambda r: with_retry(lambda: T14.run_jobs(T14.plan_jobs([r]), 1, True, out=out), out=out), mem_gate(MIN_AVAIL_GB, wait_hours * 3600.0, out=out), out=out, done_fn=lambda r: bool(T14.already_written(T14.plan_jobs([r])[0])),
                        on_start=lambda t, g: merge_mem_state(state_path, plan_sha, {t: g}))
    mem = merge_mem_state(state_path, plan_sha, dict((t, g) for t, _rc, g in rc_by_tag))
    local_core = provenance.core_sha256()[:8]
    core_ok, core_text = core_line(local_core, farm_core_of(farm))
    docs, results, why, units = {}, [], dict((t, w) for t, _r, w in picked), {}
    base_cache = {}

    def base_of(sym):
        if sym not in base_cache:
            base_cache[sym] = K.champion_card_config(sym)
        return dict(base_cache[sym])
    for tag, r, _w in picked:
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
        parent_cfg = base_of(r["sym"])
        if r["kind"] == KIND_F:
            parent_cfg.update(S1.old_draw(r["sym"])["patch"][r["parent"]])
        ref_path, ref_label = None, ""
        if tag == "V1":
            ref_path, ref_label = S1.local_ref_path(r["sym"], r["era"], "noop", "t514"), "the champion's local ADAPTIVE noop (the other route)"
        elif tag == "V2":
            ref_label = "the farm static noop V1"
        else:
            ref_path, ref_label = S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool"), "its local f_ parent"
        ref_doc = docs.get("V1") if tag == "V2" else S1.read_doc_or_none(ref_path)
        rj = dict(r, scaled=dict(r["config_patch"])) if tag == "V2" else r             # every field of the st160 patch is a scaled one; the S1e plan rows do not carry the list
        j = S1.judge_job(tag, rj, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg)
        j["numbers"] = []
        if doc is not None:
            u = S1.load_unit(path, r["sym"], r["era"], base_of(r["sym"]), True)
            units[tag] = u
            j["numbers"].append(unit_line("this document", u))
            if tag == "V2":
                ref_u = units.get("V1")
            else:
                ref_u = S1.load_unit(ref_path, r["sym"], r["era"], base_of(r["sym"]), True) if ref_path else None
            j["numbers"].append(unit_line(ref_label, ref_u))
            if tag in ("V4", "V5"):
                wp = T14.farm_doc_path("s1b", r["sym"], "w16_" + r["parent"].split("_", 1)[1], d0, d1)
                j["numbers"].append(unit_line("S1b w16 (step x1.6 alone)", S1.load_unit(wp, r["sym"], r["era"], base_of(r["sym"]), True)))
        results.append(j)
    if core_ok is False:
        for j in results:
            j["fail"].append("the farm core differs from the local core")
            j["ok"] = False
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": T14.tree_digest(T14.local_code_hashes())[:12], "check_rc": rc_code, "plan_sha": plan_sha, "why": why, "mem": mem, "core": core_text}
    text = render_mini_v(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== units and the scorer (pure functions over units)

def median(v) -> float:
    s = sorted(v)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def red_of(pairs: list, key: str) -> tuple:
    """(reduction, parent sum, arm sum) of `key` over (arm unit, parent unit, ...) pairs: (parent - arm) / parent, None when the parent sum is not positive."""
    b = sum(p[1][key] for p in pairs)
    a = sum(p[0][key] for p in pairs)
    return ((b - a) / float(b) if b > 0 else None), b, a


def cells_e(units: list) -> dict:
    """{(sym, era): {arm: unit}} of the S1e units."""
    out = {}
    for u in units:
        out.setdefault((u["sym"], u["era"]), {})[u["name"]] = u
    return out


def e_pairs(units: list, arm: str) -> list:
    """[(arm unit, static noop unit)] of the cells that hold both."""
    return [(d[arm], d["noop"]) for _k, d in sorted(cells_e(units).items()) if arm in d and "noop" in d]


def has_money(pairs: list) -> list:
    return [p for p in pairs if p[0].get("income") is not None and p[1].get("income") is not None]


def floor_ratios(pairs: list) -> list:
    """Floor of the arm over the floor of the parent, per pair with both floors (a floor is positive, so the ratio is always defined)."""
    return [p[0]["floor"] / float(p[1]["floor"]) for p in pairs if p[0].get("floor") is not None and p[1].get("floor") not in (None, 0, 0.0)]


def loo_rows(pairs: list, stat, ok) -> list:
    """[(sym, value, bar met or None)] with each pair of the list left out in turn: value = stat(rest), bar met = ok(value)."""
    out = []
    for sym in sorted({p[0]["sym"] for p in pairs}):
        rest = [p for p in pairs if p[0]["sym"] != sym]
        v = stat(rest) if rest else None
        out.append((sym, v, ok(v) if v is not None else None))
    return out


def loo_line(label: str, rows: list, spec: str = "%.3f") -> str:
    vals = [v for _s, v, _o in rows if v is not None]
    if not vals:
        return "leave-one-pair-out %s: no value" % label
    met = sum(1 for _s, _v, o in rows if o)
    flips = [s for s, _v, o in rows if o is False]
    return "leave-one-pair-out %s: %s; bar met in %d of %d leave-outs%s" % (
        label, ", ".join("%s %s" % (s, _f(v, spec)) for s, v, _o in rows), met, len(rows), ("; FAILS without " + ", ".join(flips)) if flips else "")


def num(x) -> str:
    return "%d" % x if isinstance(x, int) else "%.0f" % x


def by_era_line(label: str, pairs: list, key: str) -> str:
    parts = []
    for era in S1.ERAS:
        sel = [p for p in pairs if p[0]["era"] == era]
        r, b, a = red_of(sel, key) if sel else (None, 0, 0)
        parts.append("%s %s (%s -> %s)" % (era, _f(r), num(b), num(a)))
    return "%s by era: %s" % (label, "; ".join(parts))


def extra_lines(pairs: list) -> list:
    """Under a paired table: units with fewer / more / equal baskets, lower / higher stuck days, closed profit lower in how many, and the floor ratio (arm over parent) median, min and max."""
    n = len(pairs)
    if not n:
        return []
    fewer = sum(1 for a, b in ((p[0], p[1]) for p in pairs) if a["n365"] < b["n365"])
    more = sum(1 for a, b in ((p[0], p[1]) for p in pairs) if a["n365"] > b["n365"])
    low = sum(1 for p in pairs if p[0]["stuck"] < p[1]["stuck"])
    high = sum(1 for p in pairs if p[0]["stuck"] > p[1]["stuck"])
    s = "    per unit: baskets fewer/more/equal %d/%d/%d; stuck days lower/higher %d/%d" % (fewer, more, n - fewer - more, low, high)
    if has_money(pairs):
        fr = floor_ratios(pairs)
        s += "; closed profit lower in %d of %d; floor ratio (arm over parent) median %s min %s max %s" % (
            sum(1 for p in pairs if p[0]["closed"] < p[1]["closed"]), n, _f(median(fr)), _f(min(fr) if fr else None), _f(max(fr) if fr else None))
    return [s]


def table_lines(title: str, pairs: list) -> list:
    return S1.paired_lines(title, [(p[0], p[1]) for p in pairs]) + extra_lines(pairs)


def item_v(i, text, hit, value, alts=None, **facts):
    it = S1.item(i, text, hit, value, alts)
    it["facts"] = dict(facts)
    return it


def word_v(it: dict) -> str:
    if it.get("incomplete"):
        return "INCOMPLETE"
    if it.get("split"):
        return "SPLIT"
    return S1.word(it["hit"])


def mark_incomplete_v(items: list, missing: dict) -> list:
    """An item whose documents are not all there keeps its numbers and loses its word (the reading so far is printed beside it)."""
    for it in items:
        miss = sum(missing.get(k, 0) for k in NEEDS.get(it["id"], ()))
        if miss > 0:
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (miss, word_v(it)))
            it["incomplete"] = True
    return items


def pred17(s1e: list) -> dict:
    txt = "S1e: days beyond day 180 of st160 at least 15 percent lower than the STATIC noop (pooled over the cells)"
    pairs = e_pairs(s1e, "st160")
    if not pairs:
        return item_v(17, txt, None, "no cell holds both the static noop and st160", [])
    r, b, a = red_of(pairs, "stuck")
    hit = None if r is None else ge(r, P17_DROP)
    rb = red_of(pairs, "n365")
    alts = ["%d of %d cells; stuck days noop %.0f -> st160 %.0f; baskets %d -> %d (reduction %s)" % (len(pairs), N_CELLS, b, a, rb[1], rb[2], _f(rb[0])), by_era_line("stuck-day reduction", pairs, "stuck")]
    p200 = e_pairs(s1e, "st200")
    if p200:
        r2 = red_of(p200, "stuck")
        alts.append("st200 (not part of the item): stuck days %.0f -> %.0f, reduction %s on %d cells" % (r2[1], r2[2], _f(r2[0]), len(p200)))
    alts.append(loo_line("stuck-day reduction of st160", loo_rows(pairs, lambda ps: red_of(ps, "stuck")[0], lambda v: ge(v, P17_DROP))))
    return item_v(17, txt, hit, "stuck-day reduction of st160 %s (bar >= %.2f)" % (_f(r), P17_DROP), alts)


def pred18(s1e: list) -> dict:
    txt = "S1e: the yearly ratio of st160 is won in at least 8 of the 14 cells"
    pairs = has_money(e_pairs(s1e, "st160"))
    if not pairs:
        return item_v(18, txt, None, "money not computed or no cell holds both (run --score without --no-money)", [])
    v = [T.tie_verdict(p[1]["yearly"], p[0]["yearly"]) for p in pairs]
    won = v.count("win")
    alts = ["won/lost/tied %d/%d/%d of %d cells (tie band of the project)" % (won, v.count("loss"), v.count("tie"), len(pairs)),
            "per cell: " + ", ".join("%s %s %s" % (p[0]["sym"], p[0]["era"], x) for p, x in zip(pairs, v))]
    return item_v(18, txt, won >= P18_WON, "st160 wins %d of %d cells (bar >= %d of %d)" % (won, len(pairs), P18_WON, N_CELLS), alts)


def pred19(s1e: list) -> dict:
    txt = "S1e: the piggy floor of st160 is lower in at least 10 of 14 cells"
    pairs = has_money(e_pairs(s1e, "st160"))
    if not pairs:
        return item_v(19, txt, None, "money not computed or no cell holds both (run --score without --no-money)", [])
    lower = sum(1 for p in pairs if p[0]["floor"] < p[1]["floor"])
    fr = floor_ratios(pairs)
    alts = ["floor ratio st160 over the static noop: median %s, min %s, max %s; floor sums %.0f -> %.0f" % (_f(median(fr)), _f(min(fr)), _f(max(fr)), sum(p[1]["floor"] for p in pairs), sum(p[0]["floor"] for p in pairs))]
    return item_v(19, txt, lower >= P19_LOWER, "floor lower in %d of %d cells (bar >= %d of %d)" % (lower, len(pairs), P19_LOWER, N_CELLS), alts)


def f_pairs(s1f: list, parents: dict, arm: str) -> list:
    return S1.pair_units([u for u in s1f if u["arm_kind"] == arm], parents)


def pred20(s1f: list, parents: dict) -> dict:
    txt = "S1f mdp: baskets of 365 days or more down by at least 10 percent AND the median floor ratio at least 1.10"
    pm = f_pairs(s1f, parents, "mdp")
    if not pm:
        return item_v(20, txt, None, "no mdp unit with a parent", [], baskets_up=None)
    r, b, a = red_of(pm, "n365")
    drop_ok = None if r is None else ge(r, P20_DROP)
    fr = floor_ratios(pm)
    med = median(fr)
    floor_ok = None if med is None else ge(med, P20_FLOOR)
    alts = [by_era_line("basket reduction", pm, "n365"), "stuck days %.0f -> %.0f; units fewer/more baskets %d/%d of %d" % (
        sum(p[1]["stuck"] for p in pm), sum(p[0]["stuck"] for p in pm), sum(1 for p in pm if p[0]["n365"] < p[1]["n365"]), sum(1 for p in pm if p[0]["n365"] > p[1]["n365"]), len(pm)),
        loo_line("basket reduction of mdp", loo_rows(pm, lambda ps: red_of(ps, "n365")[0], lambda v: ge(v, P20_DROP))),
        loo_line("median floor ratio of mdp", loo_rows([p for p in pm if p[0].get("floor") is not None], lambda ps: median(floor_ratios(ps)), lambda v: ge(v, P20_FLOOR)), "%.3f")]
    return item_v(20, txt, S1.tri_all([drop_ok, floor_ok]),
                  "baskets %s -> %s (reduction %s, bar >= %.2f: %s); median floor ratio %s over %d units (bar >= %.2f: %s)" % (b, a, _f(r), P20_DROP, drop_ok, _f(med), len(fr), P20_FLOOR, floor_ok), alts, baskets_up=(a > b))


def same_unit_triples(pairs: list, w16: dict) -> list:
    """[(arm unit, parent unit, w16 unit)] of the pairs whose parent also has an S1b w16 unit on the same window."""
    out = []
    for p in pairs:
        c = w16.get((p[0]["sym"], p[0]["era"], p[0]["parent"]))
        if c is not None:
            out.append((p[0], p[1], c))
    return out


def same_stat(tri: list):
    """Reduction of the arm minus reduction of w16, both against the parent, on the same units; None when undefined."""
    ra, rw = red_of([(t[0], t[1]) for t in tri], "n365")[0], red_of([(t[2], t[1]) for t in tri], "n365")[0]
    return None if ra is None or rw is None else (ra, rw)


def full_population_line(pm: list, parents: dict, w16: dict, emitted) -> str:
    """INFORMATION, not part of any word: the reduction of baskets over EVERY parent when a parent whose w16mdp arm was dropped (its raised stop moves no lot) stands in with its S1b w16 document - an
    INFERENCE, not a measurement: the lots are the same, so its w16mdp run would repeat its w16 run.  This is the like-for-like reading of the written 17.3 percent, which was measured over all 112 units."""
    if not emitted or not parents:
        return None
    have = dict(((p[0]["sym"], p[0]["era"], p[0]["parent"]), p[0]) for p in pm)
    if any(k not in have for k in emitted):
        return "FULL POPULATION: not computed, some w16mdp documents are missing"
    pairs = []
    for k in sorted(parents):
        a = have.get(k) or w16.get(k)
        if a is None:
            return "FULL POPULATION: not computed, no S1b w16 document for %s %s %s" % k
        pairs.append((a, parents[k]))
    r, b, a_ = red_of(pairs, "n365")
    return "FULL POPULATION (inference, not a measurement - %d of %d units are real w16mdp runs, the others stand in with their S1b w16 document: same lots, same cycles; not part of the word): baskets %s -> %s on %d units, reduction %s against the written bar %.3f -> %s" % (
        len(have), len(pairs), num(b), num(a_), len(pairs), _f(r), W16_REDUCTION + P21_POINTS, "n/a" if r is None else ("HIT" if ge(r - W16_REDUCTION, P21_POINTS) else "MISS"))


def pred21(s1f: list, parents: dict, w16: dict, emitted=None) -> dict:
    txt = "S1f w16mdp: the reduction of baskets exceeds that of w16 (17.3 percent) by at least 5 points"
    pm = f_pairs(s1f, parents, "w16mdp")
    if not pm:
        return item_v(21, txt, None, "no w16mdp unit with a parent", [])
    r, b, a = red_of(pm, "n365")
    text_hit = None if r is None else ge(r - W16_REDUCTION, P21_POINTS)
    tri = same_unit_triples(pm, w16)
    st = same_stat(tri) if tri else None
    same_hit = None if st is None else ge(st[0] - st[1], P21_POINTS)
    alts = ["baskets %d -> %d on %d units; written bar: reduction >= %.3f + %.2f = %.3f" % (b, a, len(pm), W16_REDUCTION, P21_POINTS, W16_REDUCTION + P21_POINTS)]
    if st is not None:
        alts.append("SAME UNITS (%d units with an S1b w16 document): w16mdp reduction %s, w16 reduction %s, difference %s points (bar >= %.0f) -> %s" % (
            len(tri), _f(st[0]), _f(st[1]), _f(100.0 * (st[0] - st[1]), "%.1f"), 100.0 * P21_POINTS, "HIT" if same_hit else "MISS"))
        alts.append(loo_line("w16mdp minus w16 on the same units", loo_rows(tri, lambda ps: (lambda s: None if s is None else s[0] - s[1])(same_stat(ps)), lambda v: ge(v, P21_POINTS))))
    else:
        alts.append("SAME UNITS: no S1b w16 document for these parents")
    alts.append(loo_line("w16mdp reduction against the written 0.173", loo_rows(pm, lambda ps: red_of(ps, "n365")[0], lambda v: ge(v - W16_REDUCTION, P21_POINTS))))
    fp = full_population_line(pm, parents, w16, emitted)
    if fp:
        alts.append(fp)
    it = item_v(21, txt, text_hit, "w16mdp reduction %s against %.3f + %.2f (written bar); on the same units %s" % (_f(r), W16_REDUCTION, P21_POINTS, "n/a" if st is None else "%s minus %s" % (_f(st[0]), _f(st[1]))), alts)
    if text_hit is not None and same_hit is not None and text_hit != same_hit:
        it["split"] = True
        it["alts"].insert(0, "SPLIT: the written bar reads %s, the same-units reading %s - both printed, neither chosen" % (S1.word(text_hit), S1.word(same_hit)))
    return it


def pred22(s1f: list, parents: dict, w16: dict) -> dict:
    txt = "S1f w20: the reduction of baskets is within 5 points of w16's (saturation)"
    pw = f_pairs(s1f, parents, "w20")
    if not pw:
        return item_v(22, txt, None, "no w20 unit with a parent", [])
    r, b, a = red_of(pw, "n365")
    text_hit = None if r is None else le(abs(r - W16_REDUCTION), P22_POINTS)
    tri = same_unit_triples(pw, w16)
    st = same_stat(tri) if tri else None
    same_hit = None if st is None else le(abs(st[0] - st[1]), P22_POINTS)
    alts = ["baskets %d -> %d on %d units; written bar: |reduction - %.3f| <= %.2f" % (b, a, len(pw), W16_REDUCTION, P22_POINTS), by_era_line("w20 basket reduction", pw, "n365")]
    if st is not None:
        alts.append("SAME UNITS (%d units with an S1b w16 document): w20 reduction %s, w16 reduction %s, |difference| %s points (bar <= %.0f) -> %s" % (
            len(tri), _f(st[0]), _f(st[1]), _f(100.0 * abs(st[0] - st[1]), "%.1f"), 100.0 * P22_POINTS, "HIT" if same_hit else "MISS"))
        alts.append(loo_line("|w20 minus w16| on the same units", loo_rows(tri, lambda ps: (lambda s: None if s is None else abs(s[0] - s[1]))(same_stat(ps)), lambda v: le(v, P22_POINTS))))
    else:
        alts.append("SAME UNITS: no S1b w16 document for these parents")
    alts.append(loo_line("w20 reduction against the written 0.173", loo_rows(pw, lambda ps: red_of(ps, "n365")[0], lambda v: le(abs(v - W16_REDUCTION), P22_POINTS))))
    it = item_v(22, txt, text_hit, "w20 reduction %s against %.3f (written bar +-%.2f); on the same units %s" % (_f(r), W16_REDUCTION, P22_POINTS, "n/a" if st is None else "%s against w16 %s" % (_f(st[0]), _f(st[1]))), alts)
    if text_hit is not None and same_hit is not None and text_hit != same_hit:
        it["split"] = True
        it["alts"].insert(0, "SPLIT: the written bar reads %s, the same-units reading %s - both printed, neither chosen" % (S1.word(text_hit), S1.word(same_hit)))
    return it


def pred23(s1f: list, parents: dict) -> dict:
    txt = "S1f w20: closed profit lower than the parent in more than half of the units"
    pw = f_pairs(s1f, parents, "w20")
    if not pw:
        return item_v(23, txt, None, "no w20 unit with a parent", [])
    down = sum(1 for p in pw if p[0]["closed"] < p[1]["closed"])
    alts = ["sum of closed-profit differences (arm minus parent) %.0f; lower in %d, higher in %d, equal in %d" % (
        sum(p[0]["closed"] - p[1]["closed"] for p in pw), down, sum(1 for p in pw if p[0]["closed"] > p[1]["closed"]), sum(1 for p in pw if p[0]["closed"] == p[1]["closed"]))]
    return item_v(23, txt, down > len(pw) / 2.0, "closed profit lower in %d of %d units (%.1f percent; bar: more than half)" % (down, len(pw), 100.0 * down / len(pw)), alts)


def decision_lines_v(items: list) -> list:
    """The decision rules written in predict_1024v, applied to the scored items; a rule whose item is incomplete, split or not scorable is printed as pending."""
    by = dict((i["id"], i) for i in items)

    def h(i):
        it = by.get(i)
        return None if (it is None or it.get("incomplete") or it.get("split")) else it["hit"]
    L = []
    up = (by.get(20) or {}).get("facts", {}).get("baskets_up")
    L.append("(20) with baskets UP -> depth is not a protective lever in the raised direction (asymmetric): say so, stop: " + (
        "PENDING" if by.get(20) is None or by[20].get("incomplete") or up is None else ("APPLIES (baskets are up)" if up else "does not apply (baskets are not up)")))
    L.append("(21) holds -> the combined 'step x1.6 + deeper' is the strongest hang-lean variant measured: a proposal with its price from the ours cards, the operator's word needed: " + (
        "PENDING" if h(21) is None else ("APPLIES" if h(21) else "does not apply")))
    L.append("(22) holds -> the dose is capped at x1.6 in every proposal: " + ("PENDING" if h(22) is None else ("APPLIES" if h(22) else "does not apply")))
    L.append("(17) fails -> the static route does not carry the step lever: the proposal is not stated for the live route: " + ("PENDING" if h(17) is None else ("APPLIES" if h(17) is False else "does not apply (17 holds)")))
    L.append("a search is NOT designed by any outcome.")
    return L


def score_all(data: dict) -> list:
    s1e, s1f, parents, w16 = data["s1e"], data["s1f"], data["parents"], data["w16"]
    emitted = set((r["sym"], r["era"], r["parent"]) for r in (data.get("plans") or {}).get("s1f", []) if r.get("arm_kind") == "w16mdp")
    items = [pred17(s1e), pred18(s1e), pred19(s1e), pred20(s1f, parents), pred21(s1f, parents, w16, emitted), pred22(s1f, parents, w16), pred23(s1f, parents)]
    return mark_incomplete_v(items, data.get("missing") or {})


def score_counts(items: list) -> tuple:
    """(hit, miss, incomplete, split, not scorable) of a scored list."""
    inc = [i for i in items if i.get("incomplete")]
    live = [i for i in items if not i.get("incomplete")]
    return (sum(1 for i in live if i["hit"] is True and not i.get("split")), sum(1 for i in live if i["hit"] is False and not i.get("split")), len(inc), sum(1 for i in live if i.get("split")),
            sum(1 for i in live if i["hit"] is None))


def render_score(items: list, data: dict, info: dict) -> str:
    L = ["T-613 VARIANTS S1e / S1f: predictions (17)-(23) of predict_1024v SCORED BY THEIR OWN TEXT, with the paired tables",
         "%s: written %s (by date) by `python -X utf8 scripts/t613_variants.py --score%s` from the farm documents of logs/t614_farm_pool/{s1e,s1f} (and the S1b w16 farm documents as the same-units comparator), the local f_ parent documents of "
         "logs/t485_hist/pool and the plan files logs/t613/plan_{s1e,s1f}.json (sha256 %s); script md5 %s; prediction: docs/tasks.yaml T-613 predict_1024v (00:25 24.10, written before any run of S1e / S1f)." % (
             PROV, info["when"], info["flags"], info["plan_sha"], info["md5"]),
         "",
         "DOCUMENTS: s1e %d read, %d missing; s1f %d read, %d missing; f_ parents (local) %d read, %d missing; S1b w16 comparator %d read, %d missing" % (
             len(data["s1e"]), data["missing"]["s1e"], len(data["s1f"]), data["missing"]["s1f"], len(data["parents"]), data["missing"]["parents"], len(data["w16"]), data["missing"]["w16"]),
         "A prediction whose documents are not all there is scored on those that are and says how many; one with none is NOT SCORABLE, never a MISS.  SPLIT = the written bar and the same-units reading give different words.", ""]
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], word_v(it), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    n = score_counts(items)
    L += ["", "SCORE: %d HIT, %d MISS, %d incomplete, %d split, %d not scorable of %d items" % (n + (len(items),)), ""]
    L.append("DECISION RULES of predict_1024v:")
    L += ["  " + x for x in decision_lines_v(items)]
    L.append("")
    s1e, s1f, parents, w16 = data["s1e"], data["s1f"], data["parents"], data["w16"]
    for arm in ("st160", "st200"):
        pr = e_pairs(s1e, arm)
        if pr:
            L += table_lines("PAIRED: champion %s against the STATIC noop on the same window (S1e, static route, history cells; parent = the farm static noop)" % arm, pr)
            L.append("")
    for arm in ("mdp", "w16mdp", "w20"):
        pr = f_pairs(s1f, parents, arm)
        if pr:
            L += table_lines("PAIRED: %s against its f_ parent on the same window (S1f; the parent is a LOCAL document, the arm a farm one: parity proved in T-614 and in the S1d noop check of stage 1)" % arm, pr)
            L.append("")
            if arm in ("w16mdp", "w20"):
                tri = same_unit_triples(pr, w16)
                if tri:
                    L += table_lines("PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME %d units as %s" % (len(tri), arm), [(t[2], t[1]) for t in tri])
                    L.append("")
    L += info.get("tail", [])
    return "\n".join(L) + "\n"


# ============================================================================== loading the documents

def load_variants(money: bool, log=say, plans=None, base_of=None, loader=None, parent_loader=None) -> dict:
    """The units of both plans, the local f_ parents of S1f and the S1b w16 farm documents of the same parents (the same-units comparator).  {'s1e', 's1f', 'parents', 'w16', 'missing', 'plans'}."""
    if base_of is None:
        import t514_lever_tournament as K
        cache = {}

        def base_of(sym):
            if sym not in cache:
                cache[sym] = K.champion_card_config(sym)
            return cache[sym]
    if plans is None:
        plans = {}
        for k in PLAN_NAMES:
            p = PLAN_PATH % k
            plans[k] = S1.load_plan(p) if os.path.exists(p) else build_plan(k)[0]
    s1e, me = S1.units_of_rows(plans["s1e"], base_of, money, loader=loader, log=log)
    s1f, mf = S1.units_of_rows(plans["s1f"], base_of, money, loader=loader, log=log)
    load_parent = parent_loader or S1.load_unit
    parents, wanted = {}, set()
    for r in plans["s1f"]:
        k = (r["sym"], r["era"], r["parent"])
        if k in wanted:
            continue
        wanted.add(k)
        pu = load_parent(S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool"), r["sym"], r["era"], base_of(r["sym"]), money)
        if pu is not None:
            parents[k] = pu
    b_path = PLAN_PATH % "s1b"
    b_rows = S1.load_plan(b_path) if (plans.get("s1b") is None and os.path.exists(b_path)) else (plans.get("s1b") or [])
    w_rows = [r for r in b_rows if r.get("arm_kind") == "w16" and (r["sym"], r["era"], r["parent"]) in wanted]
    wu, mw = S1.units_of_rows(w_rows, base_of, money, loader=loader, log=log)
    w16 = dict(((u["sym"], u["era"], u["parent"]), u) for u in wu)
    return {"plans": plans, "s1e": s1e, "s1f": s1f, "parents": parents, "w16": w16, "missing": {"s1e": len(me), "s1f": len(mf), "w16": len(mw), "parents": len(wanted) - len(parents)}}


def cmd_score(no_money: bool = False, write: str = None, log=say) -> int:
    data = load_variants(not no_money, log)
    items = score_all(data)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": (" --no-money" if no_money else ""), "md5": script_md5(),
            "plan_sha": "/".join(S1.file_sha(PLAN_PATH % k)[:8] if os.path.exists(PLAN_PATH % k) else "-" for k in PLAN_NAMES)}
    text = render_score(items, data, info)
    with io.open(write or SCORE_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data)

def _uv(sym, era, name, n365=0, stuck=0.0, closed=0.0, parent=None, arm_kind=None, income=None, floor=None, yearly=None, trades=None, n_cyc=10):
    u = {"sym": sym, "era": era, "name": name, "n365": n365, "stuck": stuck, "closed": closed, "kind": "x", "stratum": None, "parent": parent, "arm_kind": arm_kind, "n_cyc": n_cyc, "blocks": {}}
    if income is not None:
        u.update(income=income, floor=floor, yearly=yearly, trades=trades, endmark=income - closed)
    return u


_VBASE = {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 10, "mult_stop_base_buy": 8, "mult_stop_base_sell": 8,
          "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "max_spread": 40}


def _t_arms(check, near) -> None:
    import dataclasses
    from python_bridge.config import SupervisorConfig
    defaults = {f.name: f.default for f in dataclasses.fields(SupervisorConfig)}
    check(defaults["max_open_orders_base_buy"] == DEFAULT_MAX_OPEN == defaults["max_open_orders_base_sell"], "the default ceiling of the engine is the one this module assumes: %s" % defaults.get("max_open_orders_base_buy"))
    check(side_cap({}, "buy") == 15 and side_cap({"max_open_orders_base_buy": 12}, "buy") == 12 and side_cap({"max_open_orders_base_buy": 12}, "sell") == 15 and side_cap({"max_open_orders_base_sell": 0}, "sell") == 15
          and side_cap({"max_open_orders_base_sell": None}, "sell") == 15, "side_cap: the field, else the default 15 (0 and None are 'not set')")
    p, n = depth_raise_patch({"mult_stop_base_buy": 4, "mult_stop_base_sell": 6, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15})
    check(p == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 9} and n == [], "mdp: raised by 3 on both sides: %s" % p)
    p, n = depth_raise_patch({"mult_stop_base_buy": 14, "mult_stop_base_sell": 13, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15})
    check(p == {"mult_stop_base_buy": 15, "mult_stop_base_sell": 15} and len(n) == 2 and "raised 14 -> 15 (asked 17, repaired to the ceiling 15)" in n[0] and "raised 13 -> 15 (asked 16" in n[1],
          "mdp: never above the side's ceiling (14 -> 15, 13 -> 15) and the repair is said: %s" % n)
    p, n = depth_raise_patch({"mult_stop_base_buy": 13, "mult_stop_base_sell": 7, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 8})
    check(p == {"mult_stop_base_buy": 15, "mult_stop_base_sell": 8} and len(n) == 2 and "ceiling 15" in n[0] and "ceiling 8" in n[1], "mdp: each side has its own ceiling (buy 13 -> 15 under 15, sell 7 -> 8 under 8): %s %s" % (p, n))
    p, n = depth_raise_patch({"mult_stop_base_buy": 12, "mult_stop_base_sell": 9, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15})
    check(p == {"mult_stop_base_buy": 15, "mult_stop_base_sell": 12} and n == [], "mdp: a raise that lands exactly on the ceiling (12 -> 15) is not clipped and says nothing: %s %s" % (p, n))
    p, n = depth_raise_patch({"mult_stop_base_buy": 0, "mult_stop_base_sell": 15, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15})
    check(p == {} and len(n) == 2 and "mult_stop_base_buy is 0 (uncapped natively)" in n[0] and "at the ceiling max_open_orders_base_sell 15" in n[1], "mdp: a side at 0 (uncapped) and a side at its ceiling are left as they are and said: %s" % n)
    check(depth_raise_patch({"mult_stop_base_buy": None, "mult_stop_base_sell": 2})[0] == {"mult_stop_base_sell": 5} and depth_raise_patch({"mult_stop_base_buy": 4, "mult_stop_base_sell": 4}, up=1)[0] == {"mult_stop_base_buy": 5, "mult_stop_base_sell": 5},
          "mdp: a missing value counts as 0 (uncapped); the amount is a parameter")
    check(depth_raise_patch({"mult_stop_base_buy": 2, "mult_stop_base_sell": 2})[0] == {"mult_stop_base_buy": 5, "mult_stop_base_sell": 5}, "mdp: 2 -> 5 with the default ceiling")
    for v, cap in ((3, 5), (4, 5), (5, 5), (6, 15), (14, 15), (12, 14)):
        pp = depth_raise_patch({"mult_stop_base_buy": v, "max_open_orders_base_buy": cap, "mult_stop_base_sell": 0})[0]
        if pp:
            check(pp["mult_stop_base_buy"] <= cap and pp["mult_stop_base_buy"] == min(v + 3, cap) and v < pp["mult_stop_base_buy"], "mdp never breaks validate(): stop %d under ceiling %d -> %s" % (v, cap, pp))
    cfg = {"grid_step_base_pips_buy": 25, "grid_step_base_pips_sell": 10, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 7, "mult_stop_base_buy": 10, "mult_stop_base_sell": 0}
    check(f_arm_patch(cfg, "mdp") == depth_raise_patch(cfg) and f_arm_patch(cfg, "w20")[0] == {"grid_step_base_pips_buy": 50, "grid_step_base_pips_sell": 20} and f_arm_patch(cfg, "w20")[1] == [],
          "f_arm_patch: mdp is the depth patch, w20 is the step x2.0 with the take held: %s" % f_arm_patch(cfg, "w20")[0])
    ex, nt = f_arm_patch(cfg, "w16mdp")
    check(ex == {"grid_step_base_pips_buy": 40, "grid_step_base_pips_sell": 16, "mult_stop_base_buy": 13} and nt == depth_raise_patch(cfg)[1], "f_arm_patch: w16mdp is step x1.6 plus the raised stop: %s" % ex)
    try:
        f_arm_patch(cfg, "w99")
        check(False, "an unknown S1f arm must raise")
    except ValueError:
        pass
    import t514_lever_tournament as K
    check(DEPTH_RAISE == 3 and K_W20 == 2.0 and S1.K_W16 == 1.6 and E_ARMS == S1.S1D_ARMS and S1.ST_K["st200"] == K_W20 and S1.ST_K["st160"] == S1.K_W16, "the constants of the arms agree with the model's: raise 3, x2.0, x1.6, the S1d arms")
    check(S1.geom_patch(cfg, K_W20) == {"grid_step_base_pips_buy": 50, "grid_step_base_pips_sell": 20} and K.patch_for("st130", cfg, None) == S1.geom_patch(cfg, 1.3), "geom_patch is the model's step formula (x2.0 here, x1.3 is t514's own)")
    check(N_CELLS == 14 and len(S1.PAIRS) == 7, "14 history cells in S1e")


def _fake_f(n_par: int = 2):
    """A fake world of S1f: base config, a draw document with n_par parents per pair, a levp document."""
    def base_of(sym):
        return dict(_VBASE)

    def fresh_of(sym):
        patch = {}
        for i in range(n_par):
            patch["f_%s%02d" % (sym[:3].lower() + "0" * 3, i)] = {"mult_stop_base_buy": 4 + i, "mult_stop_base_sell": 6, "grid_step_base_pips_buy": 20 + i} if i != 1 else {"mult_stop_base_buy": 0, "mult_stop_base_sell": 15}
        return {"patch": patch, "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}

    def levp_of(sym):
        names = sorted(fresh_of(sym)["patch"])
        return {"chosen": ["champion"] + ["w13_" + n.split("_", 1)[1] for n in names], "parent_of": dict(("w13_" + n.split("_", 1)[1], n) for n in names)}
    return base_of, fresh_of, levp_of


def _t_plans(check, near) -> None:
    base_of, fresh_of, levp_of = _fake_f()
    # S1e = the S1d plan on the static route
    e, en = plan_s1e(lambda s: dict(_VBASE), lambda s: ("CAT", "abcd1234"), problems=lambda s, c: [])
    d, _dn = S1.plan_s1d(lambda s: dict(_VBASE), lambda s: ("CAT", "abcd1234"), problems=lambda s, c: [])
    check(len(e) == 42 and en == [] and all(r["static"] is True and r["interleaved"] is False and r["sub"] == "s1e" and r["kind"] == "s1e" and r["champion"] == "CAT/abcd1234" for r in e), "S1e: 7 pairs x 3 arms x 2 eras = 42 static jobs in sub s1e")
    check([(r["sym"], r["era"], r["arm"], r["config_patch"]) for r in e] == [(r["sym"], r["era"], r["arm"], r["config_patch"]) for r in d], "S1e: the patches are those of S1d, row for row")
    pn = dict(((r["arm"], r["era"]), r["config_patch"]) for r in e if r["sym"] == "AUDCAD")
    check(pn[("noop", "early")] == {"max_spread": 40} and pn[("st160", "mid")] == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48} and pn[("st200", "early")] == {"grid_step_base_pips_buy": 40, "grid_step_base_pips_sell": 60},
          "S1e patches: the no-op, step x1.6 and x2.0 of the champion's own config (20 / 30): %s" % pn)
    # the static switch: the farm worker adds use_adx_gate False and keeps the arm
    pe, ae = W.effective_patch(e[0]["config_patch"], e[0]["arm"], e[0]["static"])
    check(pe == dict(e[0]["config_patch"], use_adx_gate=False) and ae == e[0]["arm"], "S1e: the worker turns a row into the static twin (use_adx_gate False) and keeps the arm name: %s %s" % (pe, ae))
    e2, en2 = plan_s1e(lambda s: dict(_VBASE), lambda s: ("CAT", "abcd1234"), problems=lambda s, c: ["bad"] if c.get("grid_step_base_pips_buy") == 32 else [])
    check(sorted({r["arm"] for r in e2}) == ["noop", "st200"] and len(en2) == 7, "S1e: an arm the engine refuses is not emitted and is said")
    # S1f
    ids = lambda rows: sorted({r["arm"] for r in rows})                                               # noqa: E731
    rows, notes, drops, n_par = plan_s1f(base_of, fresh_of, levp_of, problems=lambda s, c: [], ladder_same_fn=lambda c0, c1: False)
    check(n_par == 14 and drops == {("mdp", WHY_NOTHING): 7, ("w16mdp", WHY_NOTHING): 7}, "S1f: 7 pairs x 2 parents = 14; the parent with both stops unraisable (0 and 15) is dropped for mdp and w16mdp, counted by reason: %s" % drops)
    arms = [r["arm"] for r in rows]
    n_mdp = sum(1 for r in rows if r["arm_kind"] == "mdp")
    n_w16 = sum(1 for r in rows if r["arm_kind"] == "w16mdp")
    n_w20 = sum(1 for r in rows if r["arm_kind"] == "w20")
    check((n_mdp, n_w16, n_w20) == (14, 14, 28) and len(rows) == 56, "S1f: both eras per emitted parent: mdp 7 parents, w16mdp 7 parents, w20 14 parents = 14 + 14 + 28 jobs: %s" % ((n_mdp, n_w16, n_w20),))
    ra = [r for r in rows if r["sym"] == "AUDCAD" and r["era"] == "early"]
    by = dict((r["arm_kind"], r) for r in ra if r["parent"] == "f_aud00000")
    check(sorted(by) == ["mdp", "w16mdp", "w20"] and by["mdp"]["arm"] == "mdp_aud00000" and by["w16mdp"]["arm"] == "w16mdp_aud00000" and by["w20"]["arm"] == "w20_aud00000", "S1f: names are <arm>_<hex of the parent>")
    check(by["mdp"]["config_patch"] == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 9, "grid_step_base_pips_buy": 20} and by["mdp"]["scaled"] == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 9},
          "S1f mdp row: the parent's draw patch plus the raised stops (4 -> 7, 6 -> 9): %s" % by["mdp"]["config_patch"])
    check(by["w16mdp"]["config_patch"] == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 9, "grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48} and by["w16mdp"]["scaled"] == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48, "mult_stop_base_buy": 7, "mult_stop_base_sell": 9},
          "S1f w16mdp row: step x1.6 of the candidate's OWN config (20 / 30 -> 32 / 48) and the raised stops: %s" % by["w16mdp"]["config_patch"])
    check(by["w20"]["config_patch"] == {"mult_stop_base_buy": 4, "mult_stop_base_sell": 6, "grid_step_base_pips_buy": 40, "grid_step_base_pips_sell": 60} and by["w20"]["scaled"] == {"grid_step_base_pips_buy": 40, "grid_step_base_pips_sell": 60},
          "S1f w20 row: step x2.0 (20 / 30 -> 40 / 60), the take and the stops of the parent held: %s" % by["w20"]["config_patch"])
    check(all(r["sub"] == "s1f" and r["kind"] == "s1f" and r["static"] is False and r["interleaved"] is False and r["champion"] == "CAT/abcd1234" and r["parent"].startswith("f_") for r in rows), "S1f rows: sub, kind, adaptive route, the champion of the draw, the parent")
    check(sum(1 for r in rows if r["era"] == "early") == sum(1 for r in rows if r["era"] == "mid") == 28, "S1f: every arm in both eras")
    check(any("AUDCAD w20_aud00001" not in n for n in notes) and any("AUDCAD mdp_aud00001: NOT EMITTED - the arm changes nothing" in n for n in notes) and any("AUDCAD w16mdp_aud00001: NOT EMITTED" in n for n in notes), "S1f: a dropped arm is said with its reason: %s" % notes[:3])
    # the ladder rule
    rows2, notes2, drops2, _n = plan_s1f(base_of, fresh_of, levp_of, problems=lambda s, c: [], ladder_same_fn=lambda c0, c1: True)
    check(not [r for r in rows2 if r["arm_kind"] in DEPTH_ARMS] and drops2[("mdp", WHY_LADDER)] == 7 and drops2[("w16mdp", WHY_LADDER)] == 7 and drops2[("mdp", WHY_NOTHING)] == 7 and sum(1 for r in rows2 if r["arm_kind"] == "w20") == 28
          and any("the lot ladder stays" in n for n in notes2), "S1f: an mdp / w16mdp arm whose raised stop changes no lot is dropped and counted; w20 is never asked about the ladder: %s" % drops2)
    seen = []

    def ladder_spy(c0, c1):
        seen.append((c0.get("mult_stop_base_buy"), c1.get("mult_stop_base_buy"), c1.get("grid_step_base_pips_buy")))
        return False
    plan_s1f(base_of, fresh_of, levp_of, problems=lambda s, c: [], ladder_same_fn=ladder_spy)
    check(seen[0] == (4, 7, 20) and len(seen) == 7, "S1f: the ladder question is asked once per parent with the stops alone raised (no step in it): %s" % seen[:2])
    rows3, notes3, drops3, _n = plan_s1f(base_of, fresh_of, levp_of, problems=lambda s, c: ["boom"] if c.get("grid_step_base_pips_buy") == 32 else [], ladder_same_fn=lambda c0, c1: False)
    check(drops3 == {("mdp", WHY_NOTHING): 7, ("w16mdp", WHY_NOTHING): 7, ("w16mdp", WHY_INVALID): 7} and any("w16mdp_aud00000: NOT EMITTED - the patched config is invalid: boom" in n for n in notes3) and sum(1 for r in rows3 if r["arm_kind"] == "mdp") == 14,
          "S1f: a patched config the engine refuses is not emitted, said and counted: %s" % drops3)
    pv = []

    def prob_spy(sym, cfg):
        pv.append((cfg.get("grid_step_base_pips_buy"), cfg.get("mult_stop_base_buy"), cfg.get("max_spread")))
        return []
    plan_s1f(base_of, fresh_of, levp_of, problems=prob_spy, ladder_same_fn=lambda c0, c1: False)
    check((7, 4) == pv[0][1:2] + (4,) and pv[0] == (20, 7, 40) and (32, 7, 40) in pv, "S1f: validate() is asked of the champion's config WITH the whole patch: %s" % pv[:3])
    summ2 = drop_summary({("mdp", WHY_INVALID): 2, ("mdp", WHY_LADDER): 3, ("mdp", WHY_NOTHING): 1, ("w20", WHY_INVALID): 4}, 10)
    check(summ2[0].endswith("dropped 6 (nothing to change 1, lot ladder unchanged 3, invalid config 2)") and "4 of 10 parents emitted = 8 jobs" in summ2[0] and "6 of 10 parents emitted = 12 jobs" in summ2[2] and summ2[2].endswith("dropped 4 (nothing to change 0, lot ladder unchanged 0, invalid config 4)"),
          "drop_summary: the three reasons are told apart: %s" % summ2)
    summ = drop_summary(drops, n_par)
    check(len(summ) == 3 and summ[0].startswith("S1f mdp   : 7 of 14 parents emitted = 14 jobs; dropped 7 (nothing to change 7, lot ladder unchanged 0, invalid config 0)") and summ[2].startswith("S1f w20   : 14 of 14 parents emitted = 28 jobs; dropped 0"), "drop_summary: per arm, parents emitted, jobs, the reasons: %s" % summ)
    check(plan_summary(rows[:3] + e[:2]).endswith("= 5 jobs") and "s1f mdp early" in plan_summary(rows) and "s1e noop early 1" in plan_summary(e[:1]) and arm_label(rows[0]) == rows[0]["arm_kind"] and arm_label(e[0]) == "noop", "plan_summary counts by kind, arm and era")
    try:
        build_plan("zzz")
        check(False, "an unknown plan name must stop")
    except SystemExit:
        pass
    g2 = globals()
    real_e, real_f = g2["plan_s1e"], g2["plan_s1f"]
    import t514_lever_tournament as K2
    import t485_reserve as R2
    got_calls = []
    with tempfile.TemporaryDirectory() as td2:
        real_levp = S1.LEVP_PATH
        S1.LEVP_PATH = os.path.join(td2, "levp_%s.json")
        with io.open(S1.LEVP_PATH % "AUDCAD", "w", encoding="utf-8") as fh:
            json.dump({"chosen": ["champion"], "tag": "L"}, fh)
        try:
            g2["plan_s1e"] = lambda b, r, *a: got_calls.append(("e", b is K2.champion_card_config, r is R2.champion_ref)) or (["E"], ["nE"])
            g2["plan_s1f"] = lambda b, f, lv, *a: got_calls.append(("f", b is K2.champion_card_config, f is S1.old_draw, lv("AUDCAD"))) or (["F"], ["nF"], {"d": 1}, 3)
            be = build_plan("s1e")
            bf = build_plan("s1f")
        finally:
            g2["plan_s1e"], g2["plan_s1f"] = real_e, real_f
            S1.LEVP_PATH = real_levp
    check(be == (["E"], ["nE"], {}, 0) and bf == (["F"], ["nF"], {"d": 1}, 3) and got_calls == [("e", True, True), ("f", True, True, {"chosen": ["champion"], "tag": "L"})],
          "build_plan: s1e goes to plan_s1e with the champion card config and resolver, s1f to plan_s1f with the seed-1004 draw and the levp file of the pair: %s" % got_calls)
    g = globals()
    real_build, real_plan_path = g["build_plan"], g["PLAN_PATH"]
    try:
        g["build_plan"] = lambda name: (rows, ["note A"], drops, n_par) if name == "s1f" else (e, ["note E"], {}, 0)
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "default_%s.json")
            outl = []
            pth = os.path.join(td, "plan_f.json")
            rc_f = cmd_plan("s1f", pth, log=outl.append)
            loaded = S1.load_plan(pth)
            check(rc_f == 0 and loaded == json.loads(json.dumps(rows)) and any(m == "[T-613v] note: note A" for m in outl) and sum(1 for m in outl if m.startswith("[T-613v] S1f ")) == 3 and any("stage 1 dropped 29 of 55 md arms" in m for m in outl)
                  and outl[-1].startswith("[T-613v] plan s1f: ") and "= 56 jobs" in outl[-1] and S1.file_sha(pth) in outl[-1], "cmd_plan s1f: writes the rows, prints the notes, the three drop lines and the summary with the sha256: %s" % outl[-1][:120])
            outl2 = []
            pth2 = os.path.join(td, "plan_e.json")
            rc_e = cmd_plan("s1e", pth2, log=outl2.append)
            check(rc_e == 0 and S1.load_plan(pth2) == json.loads(json.dumps(e)) and not any(m.startswith("[T-613v] S1f ") for m in outl2) and any("note E" in m for m in outl2) and "= 42 jobs" in outl2[-1], "cmd_plan s1e: no drop lines, the 42 rows written")
            outl3 = []
            cmd_plan("s1e", None, log=outl3.append)
            check(os.path.exists(os.path.join(td, "default_s1e.json")) and S1.load_plan(os.path.join(td, "default_s1e.json")) == json.loads(json.dumps(e)), "cmd_plan: without --write the plan goes to the default path of its name")
    finally:
        g["build_plan"], g["PLAN_PATH"] = real_build, real_plan_path
    check(rel(os.path.join(ROOT, "logs", "x.json")).replace("\\", "/") == "logs/x.json", "rel: relative to the repository")
    nostep = lambda sym: dict((k, v) for k, v in _VBASE.items() if not k.startswith("grid_step"))                          # noqa: E731
    fresh_ns = lambda sym: {"patch": {"f_ns0000": {"mult_stop_base_buy": 4, "mult_stop_base_sell": 6}}, "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}      # noqa: E731
    lev_ns = lambda sym: {"chosen": ["champion", "w13_ns0000"], "parent_of": {"w13_ns0000": "f_ns0000"}}                         # noqa: E731
    rows_ns, notes_ns, drops_ns, _n2 = plan_s1f(nostep, fresh_ns, lev_ns, problems=lambda s, c: [], ladder_same_fn=lambda c0, c1: False)
    check(drops_ns == {("w20", WHY_NOTHING): 7} and sorted(set(r["arm_kind"] for r in rows_ns)) == ["mdp", "w16mdp"] and [r for r in rows_ns if r["arm_kind"] == "w16mdp"][0]["scaled"] == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 9}
          and any("w20_ns0000: NOT EMITTED - the arm changes nothing" in n for n in notes_ns), "S1f: w20 of a config with no step to scale changes nothing and is dropped; w16mdp then carries the raised stops alone: %s" % drops_ns)
    # the real lot ladder, in the raised direction (the model's own test config)
    lad = {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 1.5, "mult_start_base_buy": 2, "mult_start_base_sell": 2, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
           "mult_stop_base_buy": 9, "mult_stop_base_sell": 9, "max_lot_base_buy": 3.0, "max_lot_base_sell": 3.0, "grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 20, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 10}
    for _b in ("grid_add_pips_base", "grid_level_base", "grid_level2_start_base", "grid_level2_add_pips_base", "grid_level3_base", "grid_level3_add_pips_base", "grid_stop_base", "multi_lots_level3_base", "multi_lots_level3_corr_base",
               "mult4_base", "mult4_add_base", "take_proffit_level1_base", "take_proffit_level1_corr_base", "take_proffit_level2_base", "take_proffit_level2_corr_base", "take_proffit_level3_base", "take_proffit_level3_fix_pips_base"):
        lad[_b + "_buy"] = lad[_b + "_sell"] = 0
    lad.update(multi_lots_level2_start_base_buy=4, multi_lots_level2_start_base_sell=4, multi_lots_level2_corr_base_buy=0.2, multi_lots_level2_corr_base_sell=0.2)
    unc = dict(lad, max_lot_base_buy=0, max_lot_base_sell=0)
    dep_c, _x = depth_raise_patch(lad)
    dep_u, _y = depth_raise_patch(unc)
    check(dep_c == {"mult_stop_base_buy": 12, "mult_stop_base_sell": 12} and S1.ladder_same_cfg(lad, dict(lad, **dep_c)), "real ladder: with the lot cap binding at knee 3 a stop raised from 9 to 12 changes no lot (the arm is dropped)")
    check(not S1.ladder_same_cfg(unc, dict(unc, **dep_u)) and S1.ladder_lots(dict(unc, **dep_u), "buy")[11] > S1.ladder_lots(unc, "buy")[11] and S1.ladder_lots(dict(unc, **dep_u), "buy")[:9] == S1.ladder_lots(unc, "buy")[:9],
          "real ladder: with no cap the same raise moves the lots of the knees above the old stop and leaves the knees below it alone")
    # the validate() rule the cap stands for
    from python_bridge.config import SupervisorConfig
    import dataclasses
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    ok_cfg = dict(unc, **depth_raise_patch(dict(unc, mult_stop_base_buy=14, mult_stop_base_sell=13))[0])
    bad_cfg = dict(unc, mult_stop_base_buy=17, mult_stop_base_sell=13)
    v_ok = SupervisorConfig(symbol="EURCAD", **{k: v for k, v in ok_cfg.items() if k in names}).validate()
    v_bad = SupervisorConfig(symbol="EURCAD", **{k: v for k, v in bad_cfg.items() if k in names}).validate()
    check(not [p for p in v_ok if "mult_stop" in p] and any("mult_stop_base_buy" in p for p in v_bad), "validate(): a stop clipped to the ceiling is valid, a stop 17 over a ceiling of 15 is refused: %s" % v_bad)
    world = lambda cfg0: ((lambda sym: dict(cfg0)), (lambda sym: {"patch": {"f_rl0000": {}}, "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}),            # noqa: E731
                          (lambda sym: {"chosen": ["champion", "w13_rl0000"], "parent_of": {"w13_rl0000": "f_rl0000"}}))
    r_c, _nc, d_c, _x = plan_s1f(*world(lad), problems=lambda s, c: [])
    r_u, _nu, d_u, _y = plan_s1f(*world(unc), problems=lambda s, c: [])
    check(d_c == {("mdp", WHY_LADDER): 7, ("w16mdp", WHY_LADDER): 7} and not [r for r in r_c if r["arm_kind"] in DEPTH_ARMS] and not d_u and len([r for r in r_u if r["arm_kind"] in DEPTH_ARMS]) == 7 * 2 * 2 and len([r for r in r_c if r["arm_kind"] == "w20"]) == 14,
          "S1f with the model's own ladder as the default test: the capped config drops the depth arms (ladder unchanged), the uncapped keeps them, w20 is never asked: %s %s" % (d_c, d_u))


def _t_lint(check, near) -> None:
    base_of, fresh_of, levp_of = _fake_f()
    rows, _n, _d, _np = plan_s1f(base_of, fresh_of, levp_of, problems=lambda s, c: [], ladder_same_fn=lambda c0, c1: False)
    e, _en = plan_s1e(lambda s: dict(_VBASE), lambda s: ("CAT", "abcd1234"), problems=lambda s, c: [])
    jobs_of = lambda rs: [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r in enumerate(rs)]       # noqa: E731
    man = {"files": {"a.parquet": {"verified": True}}}
    kw = dict(base_of=lambda s: dict(_VBASE), make_jobs=jobs_of, files_of=lambda j: [{"rel": "a.parquet"}], manifest=man, written=lambda j: False, problems=lambda s, c: [], exists=lambda p: True, champion_now=lambda s: ("CAT", "abcd1234ffff"))
    rep = variant_lint(e + rows, fresh_of=fresh_of, **kw)
    check(rep["problems"] == [] and rep["warnings"] == [] and rep["n"] == 42 + 56 and rep["to_run"] == 98, "a clean variants plan: no problem, no warning, 98 jobs to run: %s %s" % (rep["problems"][:2], rep["warnings"]))
    check(S1.SUB.get("s1e") is None and S1.SUB.get("s1f") is None, "the model's SUB is restored after the lint")
    try:
        S1.check_plan([e[0]], **kw)
        base_ok = False
    except Exception:                                                                                         # noqa: BLE001
        base_ok = True
    plain = S1.check_plan([e[0]], **kw)
    check(any("outside the design" in p for p in plain["problems"]) or base_ok, "the model's own lint refuses a variants sub (that is why the lint of this module admits it)")
    r0 = dict(e[0])
    check(any("kind 'zzz'" in p for p in pairing_problems([dict(r0, kind="zzz")], lambda s: dict(_VBASE))), "pairing: a kind outside the variants")
    check(any("sub 'pool'" in p and "lives in sub s1e" in p for p in pairing_problems([dict(r0, sub="pool")], lambda s: dict(_VBASE))) and any("sub 's1e'" in p and "lives in sub s1f" in p for p in pairing_problems([dict(rows[0], sub="s1e")], lambda s: dict(_VBASE), fresh_of)),
          "pairing: a row lives in the sub of its kind")
    check(any("STATIC route" in p for p in pairing_problems([dict(r0, static=False)], lambda s: dict(_VBASE))) and any("ADAPTIVE route" in p for p in pairing_problems([dict(rows[0], static=True)], lambda s: dict(_VBASE), fresh_of)), "pairing: S1e is static, S1f adaptive")
    check(any("arm outside" in p for p in pairing_problems([dict(r0, arm="st130")], lambda s: dict(_VBASE))), "pairing: an S1e arm outside noop / st160 / st200")
    check(any("differs from the arm formula" in p for p in pairing_problems([dict(r0, config_patch={"max_spread": 41})], lambda s: dict(_VBASE))) and not pairing_problems([r0], lambda s: dict(_VBASE)), "pairing: the noop patch is the champion's own max_spread")
    st = [r for r in e if r["arm"] == "st160"][0]
    check(any("differs from the arm formula" in p for p in pairing_problems([dict(st, config_patch={"grid_step_base_pips_buy": 33, "grid_step_base_pips_sell": 48})], lambda s: dict(_VBASE))) and not pairing_problems([st], lambda s: dict(_VBASE)), "pairing: the st160 patch is the step x1.6 formula")
    rm = [r for r in rows if r["arm_kind"] == "mdp"][0]
    check(any("arm_kind 'zzz'" in p for p in pairing_problems([dict(rm, arm_kind="zzz")], lambda s: dict(_VBASE), fresh_of)), "pairing: an S1f arm_kind outside the three")
    check(any("name does not follow" in p for p in pairing_problems([dict(rm, arm="mdp_other")], lambda s: dict(_VBASE), fresh_of)) and any("name does not follow" in p for p in pairing_problems([dict(rm, parent=None)], lambda s: dict(_VBASE), fresh_of)),
          "pairing: the name is <arm_kind>_<hex of the parent>")
    check(any("no scaled fields" in p for p in pairing_problems([dict(rm, scaled={})], lambda s: dict(_VBASE), fresh_of)), "pairing: an S1f row records what it scaled")
    check(any("scaled" in p and "differs from the arm formula" in p for p in pairing_problems([dict(rm, scaled={"mult_stop_base_buy": 8, "mult_stop_base_sell": 9}, config_patch=dict(rm["config_patch"], mult_stop_base_buy=8))], lambda s: dict(_VBASE), fresh_of)),
          "pairing: scaled fields are recomputed from the parent's own config")
    check(any("not the parent's draw patch plus the scaled fields" in p for p in pairing_problems([dict(rm, config_patch=dict(rm["config_patch"], max_spread=99))], lambda s: dict(_VBASE), fresh_of)), "pairing: the patch is the parent's draw patch plus the scaled fields, nothing else")
    check(not pairing_problems(rows, lambda s: dict(_VBASE), fresh_of), "pairing: every row of the clean plan passes: %s" % pairing_problems(rows, lambda s: dict(_VBASE), fresh_of)[:2])
    check(any("parent f_zzz is not in the seed-1004 draw" in p for p in pairing_problems([dict(rm, parent="f_zzz", arm="mdp_zzz")], lambda s: dict(_VBASE), fresh_of)), "pairing: a parent that is not in the draw is a problem, not a crash")
    check(pairing_problems([{"era": "early"}], lambda s: dict(_VBASE), fresh_of) == [], "pairing: a row without its pair is left to the model's lint")
    nospread = dict((k, v) for k, v in _VBASE.items() if k != "max_spread")
    check(not pairing_problems([dict(r0, config_patch={"max_spread": 50})], lambda s: dict(nospread)) and any("differs from the arm formula" in p for p in pairing_problems([dict(r0, config_patch={"max_spread": 40})], lambda s: dict(nospread))),
          "pairing: a champion with no max_spread runs the noop on the default 50")
    calls_b = []
    pairing_problems(rows[:6] + [r for r in rows if r["sym"] == "EURCAD"][:2] + e[:3], lambda s: calls_b.append(s) or dict(_VBASE), fresh_of)
    calls_f = []
    pairing_problems(rows[:6] + [r for r in rows if r["sym"] == "EURCAD"][:2], lambda s: dict(_VBASE), lambda s: calls_f.append(s) or fresh_of(s))
    check(sorted(calls_f) == ["AUDCAD", "EURCAD"], "pairing: the draw document is read once per pair: %s" % calls_f)
    check(sorted(calls_b) == ["AUDCAD", "EURCAD"], "pairing: the champion config is read once per pair: %s" % calls_b)
    sell8 = lambda s: dict(_VBASE, max_open_orders_base_sell=8)                                                              # noqa: E731
    fresh_s8 = lambda sym: {"patch": {"f_s80000": {"mult_stop_base_buy": 4, "mult_stop_base_sell": 5}}}                       # noqa: E731
    row_s8 = dict(rm, arm="mdp_s80000", parent="f_s80000", scaled={"mult_stop_base_buy": 7, "mult_stop_base_sell": 10}, config_patch={"mult_stop_base_buy": 7, "mult_stop_base_sell": 10})
    check(any("mult_stop_base_sell = 10 is not above the parent's 5 and within the ceiling 8" in p for p in pairing_problems([row_s8], sell8, fresh_s8)), "pairing: the stop of a side is held to the ceiling of THAT side")
    want_doc = "AUDCAD_f_aud00000_2010-05-20_2014-12-01.json.gz"
    ex_only = variant_lint(rows[:1], fresh_of=fresh_of, **dict(kw, exists=lambda p: os.path.basename(p) == want_doc))
    check(rows[0]["sym"] == "AUDCAD" and rows[0]["era"] == "early" and rows[0]["parent"] == "f_aud00000" and ex_only["warnings"] == [], "a local f_ parent is looked for under the parent's own name in the pool: %s" % ex_only["warnings"])
    low = dict(rm, scaled=dict(rm["scaled"], mult_stop_base_buy=3), config_patch=dict(rm["config_patch"], mult_stop_base_buy=3))
    check(any("is not above the parent's" in p for p in pairing_problems([low], lambda s: dict(_VBASE), fresh_of)), "pairing: a stop at or below the parent's, or above the ceiling, is a problem")
    def fresh_cc(sym):
        return {"patch": {"f_cc0000": {"mult_stop_base_buy": 13, "mult_stop_base_sell": 12}}, "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}
    lev_cc = lambda sym: {"chosen": ["champion", "w13_cc0000"], "parent_of": {"w13_cc0000": "f_cc0000"}}                    # noqa: E731
    rows_cc = plan_s1f(base_of, fresh_cc, lev_cc, problems=lambda s, c: [], ladder_same_fn=lambda c0, c1: False)[0]
    mcc = [r for r in rows_cc if r["arm_kind"] == "mdp"][0]
    check(mcc["scaled"] == {"mult_stop_base_buy": 15, "mult_stop_base_sell": 15} and not pairing_problems(rows_cc, lambda s: dict(_VBASE), fresh_cc), "pairing: a raise that lands exactly on the ceiling (13 -> 15 clipped, 12 -> 15) is valid: %s" % pairing_problems(rows_cc, lambda s: dict(_VBASE), fresh_cc)[:2])
    notes_cc = plan_s1f(base_of, fresh_cc, lev_cc, problems=lambda s, c: [], ladder_same_fn=lambda c0, c1: False)[1]
    clip = "mult_stop_base_buy raised 13 -> 15 (asked 16, repaired to the ceiling 15)"
    check("AUDCAD mdp_cc0000: " + clip in notes_cc and "AUDCAD w16mdp_cc0000: " + clip in notes_cc and mcc["notes"] == [clip] and not any("sell" in n for n in notes_cc), "S1f: a raise clipped at the ceiling is said in the notes and in the row; a raise that lands on it is not: %s" % notes_cc[:2])
    same_stop = dict(mcc, scaled={"mult_stop_base_buy": 13, "mult_stop_base_sell": 15}, config_patch={"mult_stop_base_buy": 13, "mult_stop_base_sell": 15})
    check(any("mult_stop_base_buy = 13 is not above the parent's 13" in p for p in pairing_problems([same_stop], lambda s: dict(_VBASE), fresh_cc)), "pairing: a stop equal to the parent's is not a raise")
    over = dict(mcc, scaled={"mult_stop_base_buy": 16, "mult_stop_base_sell": 15}, config_patch={"mult_stop_base_buy": 16, "mult_stop_base_sell": 15})
    check(any("mult_stop_base_buy = 16 is not above the parent's 13 and within the ceiling 15" in p for p in pairing_problems([over], lambda s: dict(_VBASE), fresh_cc)), "pairing: a stop above the ceiling is a problem")
    dr = variant_lint(e[:1] + rows[:1], fresh_of=fresh_of, **dict(kw, exists=lambda p: False))
    check(len(dr["warnings"]) == 2 and "local f_ parent document missing" in dr["warnings"][0] and "1 local f_ parent documents missing in all" in dr["warnings"][1], "a missing local f_ parent is a warning with its count: %s" % dr["warnings"])
    d4 = variant_lint(rows[:8], fresh_of=fresh_of, **dict(kw, exists=lambda p: False))
    check(sum(1 for w in d4["warnings"] if w.startswith("local f_ parent document missing")) == 3 and "8 local f_ parent documents missing in all" in d4["warnings"][-1], "only the first three missing parents are named: %s" % d4["warnings"])
    bad = variant_lint([dict(e[0], arm="st130")] + rows[:1], fresh_of=fresh_of, **kw)
    check(any("arm outside" in p for p in bad["problems"]), "variant_lint carries the pairing problems in its report")
    pr = variant_lint(e[:1], fresh_of=fresh_of, **dict(kw, problems=lambda s, c: ["field X must be > 0"]))["problems"]
    check(any("validate(): field X" in p for p in pr), "variant_lint carries the model's validate() problems")
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "p.json")
        S1.write_plan(e[:2], pp)
        msgs = []
        rc_ok = S1._cmd_check_plan_impl(pp, msgs.append, checker=lambda r: {"problems": [], "warnings": [], "to_run": 2, "n": 2, "jobs": [{"est_mb": 14964}]})
        check(rc_ok == 0 and any("14964: 1" in m for m in msgs), "the model's --check-plan driver runs with the variants' lint as its checker")


class _FakeFarm:
    """A farm that answers MemAvailable from a script (a number of GB per read, an Exception for a dropped connection, a text for garbage)."""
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


def _t_farm(check, near) -> None:
    check(near(parse_avail_gb("MemAvailable:  188573216 kB"), 188573216 / 1048576.0) and parse_avail_gb("garbage") is None and parse_avail_gb("") is None and parse_avail_gb("MemAvailable: x kB") is None, "parse_avail_gb: kB to GB, None when unreadable")
    sl = []
    check(read_avail_gb(_FakeFarm([100.0]), sleep=sl.append, out=lambda m: None) == 100.0 and sl == [], "read_avail_gb: one clean read")
    check(read_avail_gb(_FakeFarm([OSError("ssh dropped"), 90.0]), sleep=sl.append, out=lambda m: None) == 90.0 and sl == [5], "read_avail_gb: a dropped connection is asked again: %s" % sl)
    sl2 = []
    ff = _FakeFarm([OSError("ssh dropped")])
    check(read_avail_gb(ff, sleep=sl2.append, out=lambda m: None) is None and len(ff.calls) == MEM_TRIES and sl2 == [5] * MEM_TRIES, "read_avail_gb: three failures in a row give None, not a number: %d calls" % len(ff.calls))
    sl4 = []
    check(read_avail_gb(_FakeFarm(["garbage", 80.0]), sleep=sl4.append, out=lambda m: None) == 80.0 and sl4 == [5], "read_avail_gb: garbage is asked again after a pause: %s" % sl4)
    check(wait_for_memory(_FakeFarm([70.0]), 70.0, 0, out=lambda m: None) == (True, 70.0) and wait_for_memory(_FakeFarm([69.9]), 70.0, 0, out=lambda m: None)[0] is False, "wait_for_memory: exactly 70 GB starts, 69.9 does not")
    msgs, sl3 = [], []
    clk = iter(range(5000, 100000, 100))
    ok, gb = wait_for_memory(_FakeFarm([30.0, 50.0, 71.0]), 70.0, 1000, poll_s=300, sleep=sl3.append, clock=lambda: next(clk), out=msgs.append)
    check(ok and gb == 71.0 and sl3 == [300, 300] and sum(1 for m in msgs if m.endswith("; waiting")) == 2 and not any("not waiting" in m for m in msgs), "wait_for_memory: waits and asks again every poll until the memory is there: %s %s" % (sl3, msgs))
    sl3b, msgs3b = [], []
    clk3b = iter(range(5000, 100000, 100))
    wait_for_memory(_FakeFarm([30.0, 99.0]), 70.0, 1000, sleep=sl3b.append, clock=lambda: next(clk3b), out=msgs3b.append)
    check(sl3b == [300.0] and MEM_POLL_S == 300.0, "wait_for_memory: the default poll is five minutes: %s" % sl3b)
    clk2 = iter(range(5000, 100000, 400))
    msgs2 = []
    ok2, gb2 = wait_for_memory(_FakeFarm([30.0]), 70.0, 1000, poll_s=300, sleep=lambda s: None, clock=lambda: next(clk2), out=msgs2.append)
    check(ok2 is False and gb2 == 30.0 and any("not waiting any more" in m for m in msgs2), "wait_for_memory: gives up when the wait is over, and says it is not waiting any more")
    clk2b = iter([5000, 5000, 5999, 5999, 6000, 6000, 6000, 6000])
    ok2b = wait_for_memory(_FakeFarm([30.0, 30.0, 99.0]), 70.0, 1000, poll_s=1, sleep=lambda s: None, clock=lambda: next(clk2b), out=lambda m: None)
    check(ok2b[0] is False, "wait_for_memory: a wait of exactly max_wait_s is over (the elapsed time at the bar ends the wait)")
    check(wait_for_memory(_FakeFarm([OSError("x")]), 70.0, 0, sleep=lambda s: None, out=lambda m: None) == (False, None), "wait_for_memory: a farm that never answers is not a go")
    # launch
    called = []
    rc = cmd_launch("plan.json", 1, "early", True, 70.0, 0.0, farm=_FakeFarm([50.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    check(rc == 3 and called == [], "launch: refused with exit 3 under 70 GB, the launcher is not called")
    msgs = []
    fm = _FakeFarm([120.0])
    rc = cmd_launch("plan.json", 2, "mid", True, 70.0, 0.0, farm=fm, launcher=lambda *a, **k: called.append((a, k)) or 7, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
    check(rc == 7 and called[0][0] == ("plan.json", 2, "mid") and called[0][1]["farm"] is fm and called[0][1]["dry"] is True and called[0][1]["hooks"] == {"lint": variant_lint} and any("going on" in m for m in msgs),
          "launch: with the memory there it hands plan, stage, era, farm, dry and the variants' lint to the launcher and returns its exit code: %s" % (called,))
    real_launch, spied = S1.launch, []
    try:
        S1.launch = lambda *a, **k: spied.append((a, k)) or 11
        rc_default = cmd_launch("plan.json", 1, "mid", False, 70.0, 0.0, farm=_FakeFarm([120.0]), sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
    finally:
        S1.launch = real_launch
    check(rc_default == 11 and len(spied) == 1 and spied[0][0] == ("plan.json", 1, "mid"), "launch: without a launcher given it is the model's t613_stage1.launch that runs")
    clkw = iter(range(5000, 100000, 400))
    rcw = cmd_launch("plan.json", None, None, False, 70.0, 0.5, farm=_FakeFarm([30.0, 100.0]), launcher=lambda *a, **k: called.append((a, k)) or 9, sleep=lambda s: None, clock=lambda: next(clkw), out=lambda m: None)
    check(rcw == 9 and called[-1][0] == ("plan.json", None, None) and called[-1][1]["dry"] is False, "launch: --wait-hours is hours (half an hour is 1800 s: a second read 800 s later still happens): %s" % rcw)
    gate = mem_gate(70.0, 0.0, out=lambda m: None)
    check(gate(_FakeFarm([80.0])) == (True, 80.0) and gate(_FakeFarm([60.0]))[0] is False, "mem_gate: the question of the mini-run as a function of the farm")
    clk4 = iter(range(0, 100000, 100))
    wait_gate = mem_gate(70.0, 1000.0, out=lambda m: None, poll_s=10, sleep=lambda s: None, clock=lambda: next(clk4))
    check(wait_gate(_FakeFarm([10.0, 20.0, 99.0])) == (True, 99.0), "mem_gate: waits for the memory when it is given a wait")
    check(MIN_AVAIL_GB == 70.0 and MEM_TRIES == 3 and MINI_WAIT_H == 6.0, "constants: 70 GB, three reads, six hours of waiting")


def _t_mini(check, near) -> None:
    mk = lambda kind, sub, sym, era, arm, **m: S1.row(sym, era, arm, {"p": 1}, kind == "s1e", sub, kind, **m)               # noqa: E731
    plans = {"s1e": [mk("s1e", "s1e", "EURCAD", "early", "noop"), mk("s1e", "s1e", "EURCAD", "early", "st160"), mk("s1e", "s1e", "EURCAD", "mid", "st160")],
             "s1f": [mk("s1f", "s1f", "AUDCAD", "early", "mdp_a", arm_kind="mdp", parent="f_a"),
                     mk("s1f", "s1f", "AUDCAD", "early", "w20_a", arm_kind="w20", parent="f_a"),
                     mk("s1f", "s1f", "EURCAD", "early", "mdp_b", arm_kind="mdp", parent="f_b"), mk("s1f", "s1f", "EURCAD", "early", "w16mdp_b", arm_kind="w16mdp", parent="f_b"), mk("s1f", "s1f", "EURCAD", "early", "w20_b", arm_kind="w20", parent="f_b"),
                     mk("s1f", "s1f", "EURCAD", "mid", "mdp_b", arm_kind="mdp", parent="f_b"),
                     mk("s1f", "s1f", "AUDCAD", "early", "w16mdp_c", arm_kind="w16mdp", parent="f_c"),
                     mk("s1f", "s1f", "GBPCAD", "early", "mdp_d", arm_kind="mdp", parent="f_d"), mk("s1f", "s1f", "GBPCAD", "early", "w16mdp_d", arm_kind="w16mdp", parent="f_d"), mk("s1f", "s1f", "GBPCAD", "early", "w20_d", arm_kind="w20", parent="f_d")]}
    pk = pick_rows_v(plans)
    got = dict((t, r) for t, r, _w in pk)
    check([t for t, _r, _w in pk] == ["V1", "V2", "V3", "V4", "V5"] and got["V1"]["arm"] == "noop" and got["V2"]["arm"] == "st160" and got["V1"]["era"] == "early" == got["V2"]["era"], "the mini-run has five jobs V1..V5, V1/V2 the static noop and st160")
    check(got["V3"]["arm"] == "mdp_b" and got["V4"]["arm"] == "w16mdp_b" and got["V5"]["arm"] == "w20_b", "V3-V5 are the three S1f arms of the first early parent that has all of them (AUDCAD f_a lacks w16mdp): %s" % [got[t]["arm"] for t in ("V3", "V4", "V5")])
    check(got["V3"]["parent"] == got["V4"]["parent"] == got["V5"]["parent"] and got["V3"]["sym"] == got["V4"]["sym"] and all(r["era"] == "early" for r in got.values()), "V3-V5 share one parent and the early era")
    check(got["V3"]["sym"] == "EURCAD", "V3-V5: the FIRST early parent with all three arms (a later GBPCAD trio is not taken), and AUDCAD f_a is not completed by an arm of another AUDCAD parent")
    for bad_plans, what in ((dict(plans, s1e=plans["s1e"][2:]), "noop / st160"), (dict(plans, s1f=plans["s1f"][:2]), "all three")):
        try:
            pick_rows_v(bad_plans)
            check(False, "a plan without the jobs must stop the mini-run")
        except SystemExit as e:
            check(what in str(e), "the mini-run says what it cannot find: %s" % e)
    # the flow: one at a time, each started only with the memory
    log, gbs = [], iter([100.0, 90.0, 60.0, 80.0, 80.0])
    res = mini_flow(pk, None, lambda r: log.append(r["arm"]) or 0, lambda f: (lambda g: (g >= 70.0, g))(next(gbs)), out=lambda m: None)
    check(log == ["noop", "st160"] and res == [("V1", 0, 100.0), ("V2", 0, 90.0), ("V3", None, 60.0)], "mini flow: jobs run one after the other, a start refused for memory stops the flow and is recorded: %s %s" % (log, res))
    order = []
    mini_flow(pk, None, lambda r: order.append(("run", r["arm"])) or 0, lambda f: order.append(("mem", None)) or (True, 99.0), out=lambda m: None)
    check([o[0] for o in order] == ["mem", "run"] * 5, "mini flow: the memory is asked before EVERY job: %s" % order)
    ran, asked = [], []
    res3 = mini_flow(pk[:3], None, lambda r: ran.append(r["arm"]) or 0, lambda f: asked.append(1) or (True, 88.0), out=lambda m: None, done_fn=lambda r: r["arm"] == "noop")
    check(ran == ["st160", "mdp_b"] and len(asked) == 2 and res3 == [("V1", 0, None), ("V2", 0, 88.0), ("V3", 0, 88.0)], "mini flow: a job whose document is already written is neither run nor asked about memory: %s %s" % (ran, res3))
    seen_start = []
    mini_flow(pk[:3], None, lambda r: seen_start.append(("run", r["arm"])) or 0, lambda f: (True, 77.0), out=lambda m: None, done_fn=lambda r: r["arm"] == "noop", on_start=lambda t, g: seen_start.append((t, g)))
    check(seen_start == [("V2", 77.0), ("run", "st160"), ("V3", 77.0), ("run", "mdp_b")], "mini flow: on_start is called before the job runs and only for jobs that start: %s" % seen_start)
    res2 = mini_flow(pk[:2], None, lambda r: 1 if r["arm"] == "noop" else 0, lambda f: (True, 99.0), out=lambda m: None)
    check(res2 == [("V1", 1, 99.0), ("V2", 0, 99.0)], "mini flow: a failed job does not stop the next one")
    # retry
    import subprocess
    cnt = []

    def flaky():
        cnt.append(1)
        if len(cnt) == 1:
            raise subprocess.TimeoutExpired("ssh", 1)
        return 5
    sl = []
    check(with_retry(flaky, 2, sl.append, lambda m: None) == 5 and len(cnt) == 2 and sl == [20], "with_retry: a dropped call is asked again once")
    try:
        with_retry(lambda: (_ for _ in ()).throw(OSError("down")), 2, lambda s: None, lambda m: None)
        check(False, "a call that keeps failing must raise")
    except OSError:
        pass
    try:
        with_retry(lambda: (_ for _ in ()).throw(SystemExit("refused")), 2, lambda s: None, lambda m: None)
        check(False, "a refusal of the farm path must not be retried")
    except SystemExit:
        pass
    vcalls = []
    try:
        with_retry(lambda: vcalls.append(1) or (_ for _ in ()).throw(ValueError("bad job")), 3, lambda s: None, lambda m: None)
        check(False, "a ValueError must not be retried")
    except ValueError:
        check(len(vcalls) == 1, "with_retry: only a dropped call (OSError, SubprocessError) is asked again, a ValueError after one try: %d" % len(vcalls))
    ocalls = []
    try:
        with_retry(lambda: ocalls.append(1) or (_ for _ in ()).throw(OSError("down")), 3, lambda s: None, lambda m: None)
    except OSError:
        pass
    check(len(ocalls) == 3 and JOB_TRIES == 2, "with_retry: `tries` attempts in all")
    with tempfile.TemporaryDirectory() as td:
        sp = os.path.join(td, "sub", "state.json")
        m1 = merge_mem_state(sp, "p1", {"V1": 100.0, "V2": None})
        m2 = merge_mem_state(sp, "p1", {"V2": 90.0, "V1": None})
        m3 = merge_mem_state(sp, "p2", {"V3": 80.0})
        with io.open(sp, "w", encoding="utf-8") as f:
            f.write("{broken")
        m4 = merge_mem_state(sp, "p2", {"V4": 70.0})
        check(m1 == {"V1": 100.0} and m2 == {"V1": 100.0, "V2": 90.0} and m3 == {"V3": 80.0} and m4 == {"V4": 70.0}, "merge_mem_state: readings accumulate over invocations of the same plan, a new plan or a broken file starts again, None is never stored: %s %s %s %s" % (m1, m2, m3, m4))
    # core
    check(core_line("41c36b9f", "deadbeef")[1].endswith("MISS") and core_line("deadbeef", "41c36b9f")[1].endswith("MISS"), "core_line: the predicted core is a HIT only when both cores are it")
    check(core_line("41c36b9f", "41c36b9f")[0] is True and core_line("41c36b9f", "41c36b9f")[1].endswith("HIT") and core_line("41c36b9f", "deadbeef")[0] is False and core_line("41c36b9f", None)[0] is False
          and core_line("aaaaaaaa", "aaaaaaaa")[0] is True and core_line("aaaaaaaa", "aaaaaaaa")[1].endswith("MISS"), "core_line: equal cores pass, the predicted value is a separate HIT / MISS")
    fcore = _FakeFarm(["warn\n41c36b9f\n"])
    check(farm_core_of(fcore) == "41c36b9f" and fcore.calls[0].startswith("cd %s && %s -c" % (T14.FARM_ROOT, T14.FARM_PY)) and T14.FARM_ROOT in fcore.calls[0] and T14.FARM_PY in fcore.calls[0] and "provenance.core_sha256()[:8]" in fcore.calls[0] and farm_core_of(_FakeFarm(["a 41c36b9f\n deadbeef\n"])) == "deadbeef"
          and farm_core_of(_FakeFarm(["nothing\n"])) is None and farm_core_of(_FakeFarm(["x123456789y\n"])) is None and EXPECT_CORE == "41c36b9f", "farm_core_of: the last eight-hex word of the answer, asked of the farm's interpreter in the t614 tree")
    # judge: the model's judge on the variants' rows
    day = 24.0
    cyc = lambda h: {"lifetime_hours": h, "x": h}                                                                                       # noqa: E731
    doc = {"config_patch": {"grid_step_base_pips_buy": 32, "use_adx_gate": False}, "static": True, "driver": "per_side", "seconds": 150.0, "cycles_raw": [cyc(10 * day), cyc(365 * day)]}
    ref = {"cycles_raw": [cyc(10 * day), cyc(5 * day)]}
    r = S1.row("EURCAD", "early", "st160", {"grid_step_base_pips_buy": 32}, True, "s1e", "s1e", scaled={"grid_step_base_pips_buy": 32})
    j = S1.judge_job("V2", r, doc, {"wall_s": 170.0, "maxrss_mb": 10000.0}, ref, "the farm static noop V1", parent_cfg={"grid_step_base_pips_buy": 20})
    check(j["ok"] and j["static_ok"] and j["diff"]["n_differ"] == 1 and any("HELD" in x for x in j["lines"]), "the model's judge passes a static S1e job with use_adx_gate False in its patch: %s" % j["fail"])
    check(not S1.judge_job("V2", r, dict(doc, static=False), None, ref, "x", parent_cfg={})["ok"], "the judge refuses a static row whose document is adaptive")
    check(not S1.judge_job("V2", r, dict(doc, config_patch={"grid_step_base_pips_buy": 32}), None, ref, "x", parent_cfg={})["ok"], "the judge refuses a static document that lacks use_adx_gate False")
    # units line and the report
    u = _uv("EURCAD", "early", "st160", n365=2, stuck=40.0, closed=10.0, income=14.0, floor=100.0, yearly=0.1, trades=77)
    check("baskets 2, stuck days 40, cycles 10; closed profit 10, end mark 4, floor 100, trades 77" in unit_line("lab", u) and "no unit" in unit_line("x", None) and "money not computed" in unit_line("y", _uv("A", "early", "n")), "unit_line: the numbers of a unit, money or not")
    info = {"when": "24.10.2026 01:00", "md5": "abc", "tree": "b7af381928b9", "check_rc": 0, "plan_sha": "a/b", "why": {"V1": "static noop", "V2": "st160"}, "mem": {"V1": 100.0, "V2": 91.5}, "core": "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes, the predicted 41c36b9f: HIT"}
    j1 = dict(j, tag="V1", kind="s1e", numbers=["    this document: x"])
    j2 = dict(S1.judge_job("V2", r, None, None, ref, "x"), tag="V2", kind="s1e")
    txt = render_mini_v([j1, j2], info)
    ls = txt.split("\n")
    check(ls[1].startswith(PROV + ": written 24.10.2026 01:00 (by date)") and "PREDICTION" in txt and "V1 s1e" in txt and "PASS" in txt and "FAIL" in txt and "MemAvailable at the start: 100.0 GB" in txt, "mini report: provenance line second, the prediction, a verdict per job, the memory at each start")
    check("SUMMARY: 1 of 2 jobs PASS; failed: V2 (no farm document)" in txt and "cycles different from the reference: 1 of 1" in txt and "core_sha256[:8] local 41c36b9f" in txt and "MemAvailable before each start (GB): V1 100.0, V2 91.5" in txt and "this document: x" in txt, "mini report: the summary counts, the core line, the memory line, the numbers of a job")
    check("MemAvailable at the start: 91.5 GB" in txt, "mini report: each job shows its own memory reading")
    same_doc = dict(doc, cycles_raw=ref["cycles_raw"])
    rA = dict(j, tag="A", kind="s1e", maxrss_mb=9000.0, wall_s=100.0)
    rD = dict(j, tag="D", kind="s1e", maxrss_mb=12000.0, wall_s=120.0)
    rE = dict(j, tag="E", kind="s1e", maxrss_mb=11000.0, wall_s=140.0)
    rC = dict(S1.judge_job("C", r, same_doc, {"wall_s": 90.0, "maxrss_mb": 8000.0}, ref, "x", parent_cfg={}), tag="C", kind="s1e")
    rB = dict(S1.judge_job("B", r, None, None, ref, "x"), tag="B", kind="s1e")
    info2 = dict(info, mem={"V2": 91.5, "V1": 100.0, "A": 1.0, "D": 2.0, "E": 3.0, "C": 4.0, "B": 5.0})
    txt2 = render_mini_v([rA, rB, rC, rD, rE], info2)
    check("SUMMARY: 3 of 5 jobs PASS; failed: B (no farm document), C (the cycles are the reference's: the changed path did not fire)" in txt2 and "cycles different from the reference: 3 of 4; positions that differ: A 1, C 0, D 1, E 1" in txt2,
          "mini report: the summary counts passes and differing jobs (a job with zero differing cycles does not count as differing): %s" % [x for x in txt2.split(chr(10)) if x.startswith(("SUMMARY", "  jobs with"))])
    check("; largest 12000 MB against" in txt2 and "MemAvailable before each start (GB): A 1.0, B 5.0, C 4.0, D 2.0, E 3.0, V1 100.0, V2 91.5" in txt2, "mini report: the largest peak, the readings in order of the tags: %s" % [x for x in txt2.split(chr(10)) if "largest" in x or x.startswith("  MemAvailable before")])
    check("farm wall time per job (s): V1 170" in txt and "peak memory per job (MB, ru_maxrss): V1 10000" in txt and "largest 10000 MB" in txt, "mini report: wall time and peak memory per job")
    check(mini_exit([("V1", 0, 1.0), ("V2", 1, 1.0)], [{"ok": True}, {"ok": True}], True) == 1 and mini_exit([("V1", 0, 1.0), ("V2", 0, 1.0)], [{"ok": True}, {"ok": False}], True) == 1, "mini exit: one failed job, or one failed judge, is a failure")
    check(mini_exit([("V1", 0, 1.0)], [{"ok": True}], True) == 0 and mini_exit([("V1", 1, 1.0)], [{"ok": True}], True) == 1 and mini_exit([("V1", 0, 1.0)], [{"ok": False}], True) == 1 and mini_exit([("V1", 0, 1.0)], [{"ok": True}], False) == 1
          and mini_exit([], [], True) == 1 and mini_exit([("V1", 0, 1.0)], [{"ok": True}, {"ok": True}], True) == 1, "mini exit: 0 only when every job ran, every judged job passed and the cores agree")
    check("written 00:44 24.10 by date" in MINI_PRED and "five" not in MINI_PRED and "all 5 jobs" in MINI_PRED and "41c36b9f" in MINI_PRED and "70 GB" in MINI_PRED, "the mini-run prediction is in the script with its numbers")


def _e_world(win=True, miss_cell=False):
    """S1e units of 7 pairs x 2 eras: noop with 10 stuck days / 2 baskets, st160 with 8 stuck days (a 20 percent fall), yearly 0.10 -> 0.20 (win) or 0.10 -> 0.10 (tie), floors 100 -> 90."""
    out = []
    for sym in S1.PAIRS:
        for era in S1.ERAS:
            out.append(_uv(sym, era, "noop", n365=2, stuck=10.0, closed=5.0, income=7.0, floor=100.0, yearly=0.10, trades=100))
            if miss_cell and sym == S1.PAIRS[0] and era == "early":
                continue
            out.append(_uv(sym, era, "st160", n365=1, stuck=8.0, closed=4.0, income=6.0, floor=90.0, yearly=0.20 if win else 0.10, trades=90))
            out.append(_uv(sym, era, "st200", n365=1, stuck=7.0, closed=3.0, income=5.0, floor=85.0, yearly=0.10, trades=80))
    return out


def _f_world(mdp_base=10, mdp_arm=8, fr=1.2, w_tot=None, n_par=2, closed_down=True):
    """S1f units: for every pair/era n_par parents with `mdp_base` baskets each; mdp arms with `mdp_arm` baskets and floor ratio `fr`; w16mdp, w20 and the S1b w16 comparator from w_tot = {arm: baskets per unit}."""
    w_tot = w_tot or {"w16mdp": 8, "w20": 8, "w16": 8}
    parents, s1f, w16 = {}, [], {}
    for sym in S1.PAIRS:
        for era in S1.ERAS:
            for i in range(n_par):
                par = "f_%s%d" % (sym[:3].lower(), i)
                parents[(sym, era, par)] = _uv(sym, era, par, n365=mdp_base, stuck=100.0, closed=10.0, income=12.0, floor=100.0, yearly=0.1, trades=100)
                s1f.append(_uv(sym, era, "mdp_x", n365=mdp_arm, stuck=90.0, closed=9.0 if closed_down else 11.0, parent=par, arm_kind="mdp", income=11.0, floor=100.0 * fr, yearly=0.1, trades=95))
                for arm in ("w16mdp", "w20"):
                    s1f.append(_uv(sym, era, arm + "_x", n365=w_tot[arm], stuck=80.0, closed=9.0 if closed_down else 11.0, parent=par, arm_kind=arm, income=11.0, floor=90.0, yearly=0.1, trades=90))
                w16[(sym, era, par)] = _uv(sym, era, "w16_x", n365=w_tot["w16"], stuck=85.0, closed=9.0, parent=par, arm_kind="w16", income=11.0, floor=90.0, yearly=0.1, trades=90)
    return s1f, parents, w16


def _t_score(check, near) -> None:
    # --- (17) (18) (19)
    e = _e_world()
    i17 = pred17(e)
    check(i17["hit"] is True and "0.200 (bar >= 0.15)" in i17["value"], "(17) st160 stuck days 8 against 10 is a fall of 20 percent: %s" % i17["value"])
    e15 = [dict(u, stuck=8.5) if u["name"] == "st160" else u for u in _e_world()]
    check(pred17(e15)["hit"] is True and "0.150" in pred17(e15)["value"], "(17) boundary: a fall of exactly 15 percent counts (at least)")
    check(pred17([dict(u, stuck=8.6) if u["name"] == "st160" else u for u in _e_world()])["hit"] is False, "(17) 14 percent fails")
    check(pred17([u for u in _e_world() if u["name"] == "noop"])["hit"] is None and pred17([])["hit"] is None, "(17) without a cell holding both is not scorable")
    check(pred17([dict(u, stuck=0.0) for u in _e_world()])["hit"] is None, "(17) a static noop with no stuck day has no reduction to read (undefined, not infinite)")
    # st200 is not the item
    e200 = [dict(u, stuck=0.0) if u["name"] == "st200" else u for u in _e_world()]
    check(pred17(e200)["hit"] is True and any("st200 (not part of the item)" in a for a in pred17(e200)["alts"]), "(17) reads st160 only; st200 is printed apart")
    # leave-one-pair-out of (17): the first pair carries the fall (noop 100 -> st160 2 against 10 -> 10 elsewhere)
    carry = [dict(u, stuck=(2.0 if u["sym"] == S1.PAIRS[0] else 10.0)) if u["name"] == "st160" else (dict(u, stuck=100.0) if (u["name"] == "noop" and u["sym"] == S1.PAIRS[0]) else u) for u in _e_world()]
    c17 = pred17(carry)
    loo = [a for a in c17["alts"] if a.startswith("leave-one-pair-out")][0]
    check(c17["hit"] is True and "bar met in 6 of 7 leave-outs" in loo and "FAILS without %s" % S1.PAIRS[0] in loo and loo.count("FAILS without") == 1 and "%s 0.000" % S1.PAIRS[0] in loo,
          "(17) when one pair carries the fall the item holds, six leave-outs keep it and the leave-out of that pair fails (named): %s" % loo)
    era_line = [a for a in c17["alts"] if a.startswith("stuck-day reduction by era")]
    check(era_line and "early 0.613 (320 -> 124)" not in era_line[0] and "early" in era_line[0] and "mid" in era_line[0], "(17) the reduction is also given by era: %s" % era_line)
    i18 = pred18(e)
    check(i18["hit"] is True and "wins 14 of 14 cells" in i18["value"], "(18) all 14 cells won: %s" % i18["value"])
    def won_n(n):
        out, k = [], 0
        for sym in S1.PAIRS:
            for era in S1.ERAS:
                out.append(_uv(sym, era, "noop", n365=2, stuck=10.0, closed=5.0, income=7.0, floor=100.0, yearly=0.10, trades=100))
                out.append(_uv(sym, era, "st160", n365=1, stuck=8.0, closed=4.0, income=6.0, floor=90.0, yearly=0.20 if k < n else 0.10, trades=90))
                k += 1
        return out
    check(pred18(won_n(8))["hit"] is True and pred18(won_n(7))["hit"] is False and "wins 8 of 14 cells (bar >= 8 of 14)" in pred18(won_n(8))["value"], "(18) boundary: 8 won cells of 14 count, 7 do not")
    tied = [dict(u, yearly=0.101) if u["name"] == "st160" else u for u in _e_world(win=False)]
    check(pred18(tied)["hit"] is False and "won/lost/tied 0/0/14" in pred18(tied)["alts"][0], "(18) ties are not wins")
    lost = [dict(u, yearly=0.05) if u["name"] == "st160" else u for u in _e_world()]
    check(pred18(lost)["hit"] is False and "won/lost/tied 0/14/0" in pred18(lost)["alts"][0], "(18) losses are not wins")
    nm = [{k: v for k, v in u.items() if k not in ("income", "floor", "yearly", "trades", "endmark")} for u in _e_world()]
    check(pred18(nm)["hit"] is None and pred19(nm)["hit"] is None and pred17(nm)["hit"] is True, "(18) and (19) need money, (17) does not")
    def lower_n(n):
        out, k = [], 0
        for sym in S1.PAIRS:
            for era in S1.ERAS:
                out.append(_uv(sym, era, "noop", n365=2, stuck=10.0, closed=5.0, income=7.0, floor=100.0, yearly=0.10, trades=100))
                out.append(_uv(sym, era, "st160", n365=1, stuck=8.0, closed=4.0, income=6.0, floor=90.0 if k < n else 100.0, yearly=0.2, trades=90))
                k += 1
        return out
    check(pred19(lower_n(10))["hit"] is True and pred19(lower_n(9))["hit"] is False and "lower in 10 of 14 cells (bar >= 10 of 14)" in pred19(lower_n(10))["value"], "(19) boundary: the floor lower in 10 of 14 cells counts, 9 does not; an equal floor is not lower")
    check("median 0.900" in pred19(e)["alts"][0] and "floor sums 1400 -> 1260" in pred19(e)["alts"][0], "(19) the floor ratio and the floor sums are printed")
    # --- (20)
    s1f, parents, w16 = _f_world()
    i20 = pred20(s1f, parents)
    check(i20["hit"] is True and "baskets 280 -> 224 (reduction 0.200, bar >= 0.10: True)" in i20["value"] and "median floor ratio 1.200" in i20["value"] and i20["facts"]["baskets_up"] is False, "(20) baskets down 20 percent and floors 1.2: %s" % i20["value"])
    check(pred20(*_f_world(mdp_arm=9)[:2])["hit"] is True and pred20(*_f_world(mdp_arm=9)[:2])["hit"] is True, "(20) boundary: baskets down exactly 10 percent count")
    check(pred20(*_f_world(mdp_base=100, mdp_arm=91)[:2])["hit"] is False, "(20) 9 percent fails")
    check(pred20(*_f_world(fr=1.1)[:2])["hit"] is True and pred20(*_f_world(fr=1.099)[:2])["hit"] is False, "(20) boundary: the median floor ratio 1.10 counts, 1.099 does not")
    check(pred20(*_f_world(mdp_arm=12)[:2])["hit"] is False and pred20(*_f_world(mdp_arm=12)[:2])["facts"]["baskets_up"] is True, "(20) baskets UP is a MISS and is flagged for the decision rule")
    nm20 = [{k: v for k, v in u.items() if k not in ("income", "floor", "yearly", "trades", "endmark")} for u in s1f]
    nmp = dict((k, {kk: vv for kk, vv in v.items() if kk not in ("income", "floor", "yearly", "trades", "endmark")}) for k, v in parents.items())
    check(pred20(nm20, nmp)["hit"] is None and pred20(nm20[:0] and nm20 or [dict(u, n365=100) for u in nm20], nmp)["hit"] is False, "(20) without money the floor half is unknown: not scorable when the baskets half holds, a MISS when it fails")
    check(pred20([], parents)["hit"] is None and pred20([u for u in s1f if u["arm_kind"] != "mdp"], parents)["hit"] is None, "(20) without an mdp unit is not scorable")
    even = [dict(u, floor=(110.0 if i % 2 else 130.0)) if u["arm_kind"] == "mdp" else u for i, u in enumerate(s1f)]
    check(near(median([1.0, 3.0, 2.0]), 2.0) and near(median([1.0, 4.0]), 2.5) and median([]) is None and pred20(even, parents)["hit"] is not None, "median: odd, even, empty")
    loo20 = [a for a in i20["alts"] if a.startswith("leave-one-pair-out basket")][0]
    check("bar met in 7 of 7 leave-outs" in loo20 and any(a.startswith("leave-one-pair-out median floor ratio") for a in i20["alts"]), "(20) leave-one-pair-out of both halves: %s" % loo20)
    # --- (21) (22) (23): reductions
    # parents 10 baskets; w16mdp 7 (30 percent), w16 8 (20 percent), w20 8 (20 percent)
    s1f, parents, w16 = _f_world(w_tot={"w16mdp": 7, "w20": 8, "w16": 8})
    i21 = pred21(s1f, parents, w16)
    check(i21["hit"] is True and not i21.get("split") and "w16mdp reduction 0.300" in i21["value"] and "SAME UNITS (28 units" in i21["alts"][1] and "difference 10.0 points" in i21["alts"][1], "(21) 30 percent against 17.3 + 5: HIT on both readings: %s | %s" % (i21["value"], i21["alts"][:2]))
    s1f, parents, w16 = _f_world(w_tot={"w16mdp": 7.77, "w20": 8, "w16": 8})
    i21b = pred21(s1f, parents, w16)
    check("0.223" in i21b["value"] or "0.222" in i21b["value"], "(21) the written bar is 0.223")
    s1f, parents, w16 = _f_world(w_tot={"w16mdp": 7.77, "w20": 8, "w16": 8})
    s1f2, parents2, w162 = _f_world(w_tot={"w16mdp": 7, "w20": 8, "w16": 8})
    check(pred21(s1f2, parents2, w162)["hit"] is True, "(21) world ok")
    # exactly at the bar: reduction 0.223 needs baskets 7.77 per 10; use sums: parents 1000 baskets, arm 777
    s1f3, par3, w3 = _f_world(mdp_base=1000, w_tot={"w16mdp": 777, "w20": 827, "w16": 827})
    i3 = pred21(s1f3, par3, w3)
    check(i3["hit"] is True and not i3.get("split"), "(21) boundary: a reduction of exactly 22.3 percent against 17.3 + 5 counts on the written bar: %s" % i3["value"])
    s1f4, par4, w4 = _f_world(mdp_base=1000, w_tot={"w16mdp": 778, "w20": 827, "w16": 827})
    check(pred21(s1f4, par4, w4)["hit"] is False, "(21) 22.2 percent fails the written bar")
    # split: the written bar says HIT (reduction 0.30 vs 0.223) but on the same units w16 does as well (0.28): difference 2 points
    s1f5, par5, w5 = _f_world(w_tot={"w16mdp": 7, "w20": 8, "w16": 7.2})
    i5 = pred21(s1f5, par5, w5)
    check(i5["hit"] is True and i5.get("split") is True and i5["alts"][0].startswith("SPLIT: the written bar reads HIT, the same-units reading MISS") and word_v(i5) == "SPLIT", "(21) SPLIT when the written bar and the same units disagree: %s" % i5["alts"][:2])
    # the other split direction
    s1f6, par6, w6 = _f_world(w_tot={"w16mdp": 8, "w20": 8, "w16": 11})
    i6 = pred21(s1f6, par6, w6)
    check(i6["hit"] is False and i6.get("split") is True and "the written bar reads MISS, the same-units reading HIT" in i6["alts"][0], "(21) SPLIT the other way round")
    s1f7, par7, _w7 = _f_world(w_tot={"w16mdp": 7, "w20": 8, "w16": 8})
    i7 = pred21(s1f7, par7, {})
    check(i7["hit"] is True and not i7.get("split") and any("no S1b w16 document" in a for a in i7["alts"]), "(21) without the comparator documents the written bar stands and the lack is said")
    check(pred21([], parents, w16)["hit"] is None, "(21) without w16mdp units is not scorable")
    # (21) the full-population line: a parent without a w16mdp arm stands in with its w16 document
    rows_fp = [("AUDCAD", "early", "f_A", "w16mdp", 60, 100, 90.0, 100.0, 4.0, 6.0)]
    s_fp, p_fp = [], {}
    for sym_, era_, par_, ak_, an_, pn_, af_, pf_, ac_, pc_ in rows_fp:
        p_fp[(sym_, era_, par_)] = _uv(sym_, era_, par_, n365=pn_, stuck=10.0, closed=pc_, income=pc_ + 1.0, floor=pf_, yearly=0.1, trades=10)
        s_fp.append(_uv(sym_, era_, ak_ + "_x", n365=an_, stuck=9.0, closed=ac_, parent=par_, arm_kind=ak_, income=ac_ + 1.0, floor=af_, yearly=0.1, trades=10))
    p_fp[("AUDCAD", "early", "f_B")] = _uv("AUDCAD", "early", "f_B", n365=100, stuck=10.0, closed=6.0, income=7.0, floor=100.0, yearly=0.1, trades=10)
    w_fp = {("AUDCAD", "early", "f_A"): _uv("AUDCAD", "early", "w16_x", n365=90, parent="f_A", arm_kind="w16"), ("AUDCAD", "early", "f_B"): _uv("AUDCAD", "early", "w16_x", n365=80, parent="f_B", arm_kind="w16")}
    emit_fp = {("AUDCAD", "early", "f_A")}
    i_fp = pred21(s_fp, p_fp, w_fp, emit_fp)
    fpl = [a for a in i_fp["alts"] if a.startswith("FULL POPULATION")]
    check(len(fpl) == 1 and "1 of 2 units are real w16mdp runs" in fpl[0] and "baskets 200 -> 140 on 2 units, reduction 0.300 against the written bar 0.223 -> HIT" in fpl[0] and "not part of the word" in fpl[0], "(21) the full-population line: the dropped parent stands in with its w16 document: %s" % fpl)
    check(not [a for a in pred21(s_fp, p_fp, w_fp)["alts"] if a.startswith("FULL POPULATION")], "(21) no emitted set, no full-population line")
    miss_fp = pred21(s_fp, p_fp, w_fp, emit_fp | {("AUDCAD", "early", "f_C")})
    check([a for a in miss_fp["alts"] if a.startswith("FULL POPULATION")] == ["FULL POPULATION: not computed, some w16mdp documents are missing"], "(21) the full-population line is not computed while an emitted w16mdp document is missing")
    nw_fp = pred21(s_fp, p_fp, {("AUDCAD", "early", "f_A"): w_fp[("AUDCAD", "early", "f_A")]}, emit_fp)
    check([a for a in nw_fp["alts"] if a.startswith("FULL POPULATION")] == ["FULL POPULATION: not computed, no S1b w16 document for AUDCAD early f_B"], "(21) nor while a stand-in w16 document is missing")
    s_lo = [dict(s_fp[0], n365=90)]
    w_lo = dict(w_fp)
    w_lo[("AUDCAD", "early", "f_B")] = _uv("AUDCAD", "early", "w16_x", n365=90, parent="f_B", arm_kind="w16")
    fp_lo = [a for a in pred21(s_lo, p_fp, w_lo, emit_fp)["alts"] if a.startswith("FULL POPULATION")]
    check(len(fp_lo) == 1 and "reduction 0.100 against the written bar 0.223 -> MISS" in fp_lo[0], "(21) the full-population line is read against the WRITTEN bar (a reduction of 10 percent is a MISS): %s" % fp_lo)
    p_two = {("AUDCAD", "early", "f_Z"): p_fp[("AUDCAD", "early", "f_B")], ("AUDCAD", "early", "f_B"): p_fp[("AUDCAD", "early", "f_B")], ("AUDCAD", "early", "f_A"): p_fp[("AUDCAD", "early", "f_A")]}
    two = [a for a in pred21(s_fp, p_two, {("AUDCAD", "early", "f_A"): w_fp[("AUDCAD", "early", "f_A")]}, emit_fp)["alts"] if a.startswith("FULL POPULATION")]
    check(two == ["FULL POPULATION: not computed, no S1b w16 document for AUDCAD early f_B"], "(21) the first parent without a stand-in is named in sorted order: %s" % two)
    check(full_population_line([], {}, {}, emit_fp) is None and full_population_line([], p_fp, w_fp, set()) is None and full_population_line([], p_fp, w_fp, None) is None, "full_population_line: nothing emitted or no parents gives no line")
    # (22)
    s1f, parents, w16 = _f_world(w_tot={"w16mdp": 7, "w20": 8, "w16": 8})
    i22 = pred22(s1f, parents, w16)
    check(i22["hit"] is True and not i22.get("split") and "w20 reduction 0.200 against 0.173" in i22["value"], "(22) 20 percent is within 5 points of 17.3: %s" % i22["value"])
    s1f8, par8, w8 = _f_world(mdp_base=1000, w_tot={"w16mdp": 700, "w20": 777, "w16": 827})
    check(pred22(s1f8, par8, w8)["hit"] is True, "(22) boundary: a reduction of 22.3 percent is exactly 5 points from 17.3 and counts (within)")
    s1f9, par9, w9 = _f_world(mdp_base=1000, w_tot={"w16mdp": 700, "w20": 776, "w16": 827})
    check(pred22(s1f9, par9, w9)["hit"] is False, "(22) 22.4 percent is outside")
    s1f10, par10, w10 = _f_world(mdp_base=1000, w_tot={"w16mdp": 700, "w20": 877, "w16": 827})
    check(pred22(s1f10, par10, w10)["hit"] is True and pred22(s1f10, par10, w10)["value"].count("0.123") >= 1, "(22) boundary below: 12.3 percent is 5 points under 17.3 and counts (the bar is two-sided)")
    s1f11, par11, w11 = _f_world(mdp_base=1000, w_tot={"w16mdp": 700, "w20": 878, "w16": 827})
    check(pred22(s1f11, par11, w11)["hit"] is False, "(22) 12.2 percent is outside, below")
    s1f12, par12, w12 = _f_world(w_tot={"w16mdp": 7, "w20": 8, "w16": 7})
    i12 = pred22(s1f12, par12, w12)
    check(i12["hit"] is True and i12.get("split") is True and "the written bar reads HIT, the same-units reading MISS" in i12["alts"][0], "(22) SPLIT: w16 on these units reduces 30 percent, w20 20")
    check(pred22([], parents, w16)["hit"] is None, "(22) without w20 units is not scorable")
    # (23)
    i23 = pred23(s1f, parents)
    check(i23["hit"] is True and "lower in 28 of 28 units (100.0 percent;" in i23["value"], "(23) closed profit lower in all units: %s" % i23["value"])
    half = []
    for i, u in enumerate(s1f):
        if u["arm_kind"] == "w20":
            u = dict(u, closed=9.0 if (len(half) % 2 == 0) else 11.0)
            half.append(u)
        else:
            half.append(u)
    n_w = sum(1 for u in half if u["arm_kind"] == "w20")
    d_w = sum(1 for u in half if u["arm_kind"] == "w20" and u["closed"] < 10.0)
    check(pred23(half, parents)["hit"] is (d_w > n_w / 2.0) and d_w * 2 == n_w and pred23(half, parents)["hit"] is False, "(23) exactly half is not more than half")
    check(pred23(_f_world(closed_down=False)[0], _f_world(closed_down=False)[1])["hit"] is False and pred23([], parents)["hit"] is None, "(23) closed profit higher is a MISS; no w20 unit is not scorable")
    # incomplete
    data = {"s1e": e, "s1f": s1f, "parents": parents, "w16": w16, "missing": {"s1e": 0, "s1f": 0, "w16": 0, "parents": 0}}
    items = score_all(data)
    check([i["id"] for i in items] == [17, 18, 19, 20, 21, 22, 23] and not any(i.get("incomplete") for i in items), "score_all returns (17)-(23) in order, complete")
    plan_rows = [{"arm_kind": "w16mdp", "sym": k[0], "era": k[1], "parent": k[2]} for k in parents]
    items_fp = score_all(dict(data, plans={"s1f": plan_rows}))
    check(any(a.startswith("FULL POPULATION") and "28 of 28 units are real w16mdp runs" in a for a in items_fp[4]["alts"]) and not any(a.startswith("FULL POPULATION") for a in items[4]["alts"]), "score_all hands the parents that carry a w16mdp arm in the plan to (21): the full-population line appears only then")
    items_e = score_all(dict(data, missing={"s1e": 3, "s1f": 0, "w16": 0, "parents": 0}))
    check([i["id"] for i in items_e if i.get("incomplete")] == [17, 18, 19] and items_e[0]["alts"][0].startswith("INCOMPLETE: 3 documents missing; the reading so far would be HIT") and word_v(items_e[0]) == "INCOMPLETE", "missing S1e documents make (17)-(19) incomplete and nothing else")
    items_f = score_all(dict(data, missing={"s1e": 0, "s1f": 2, "w16": 0, "parents": 0}))
    check([i["id"] for i in items_f if i.get("incomplete")] == [20, 21, 22, 23], "missing S1f documents make (20)-(23) incomplete")
    items_w = score_all(dict(data, missing={"s1e": 0, "s1f": 0, "w16": 1, "parents": 0}))
    check([i["id"] for i in items_w if i.get("incomplete")] == [21, 22], "missing S1b w16 comparator documents make only (21) and (22) incomplete")
    items_p = score_all(dict(data, missing={"s1e": 0, "s1f": 0, "w16": 0, "parents": 4}))
    check([i["id"] for i in items_p if i.get("incomplete")] == [20, 21, 22, 23] and items_p[3]["alts"][0].startswith("INCOMPLETE: 4 documents missing"), "missing local f_ parents make (20)-(23) incomplete")
    # decision lines
    dl = decision_lines_v(items)
    check(dl[0].endswith("does not apply (baskets are not up)") and dl[1].endswith("APPLIES") and dl[2].endswith("APPLIES") and dl[3].endswith("does not apply (17 holds)") and dl[4] == "a search is NOT designed by any outcome.", "decision rules on the world where everything holds: %s" % dl)
    s_up = _f_world(mdp_arm=12)
    dl_up = decision_lines_v(score_all(dict(data, s1f=s_up[0], parents=s_up[1], w16=s_up[2])))
    check(dl_up[0].endswith("APPLIES (baskets are up)"), "decision rule (20): baskets up applies: %s" % dl_up[0])
    dl_inc = decision_lines_v(items_f)
    check(dl_inc[0].endswith("PENDING") and dl_inc[1].endswith("PENDING") and dl_inc[2].endswith("PENDING") and not dl_inc[3].endswith("PENDING"), "decision rules: an incomplete item leaves its rule pending")
    dl_split = decision_lines_v([i21b if False else i5, i22])
    check(dl_split[1].endswith("PENDING") and dl_split[2].endswith("APPLIES"), "decision rules: a SPLIT item leaves its rule pending")
    dl_fail = decision_lines_v(score_all(dict(data, s1e=[dict(u, stuck=10.0) if u["name"] == "st160" else u for u in e])))
    check(dl_fail[3].endswith("APPLIES"), "decision rule (17): a failed (17) applies")
    check(decision_lines_v([])[0].endswith("PENDING") and decision_lines_v([])[3].endswith("PENDING"), "decision rules: nothing scored is pending")
    # counts and the report
    check(score_counts(items) == (7, 0, 0, 0, 0) and score_counts(items_e) == (4, 0, 3, 0, 0) and score_counts([i5, i22, item_v(1, "", None, "", [])]) == (1, 0, 0, 1, 1) and score_counts([item_v(1, "", False, "", [])]) == (0, 1, 0, 0, 0) and score_counts([i6]) == (0, 0, 0, 1, 0), "score_counts: hit, miss, incomplete, split, not scorable")
    info = {"when": "24.10.2026 12:00", "flags": " --no-money", "md5": "abc", "plan_sha": "a/b", "tail": ["TAIL"]}
    d = dict(data, missing={"s1e": 0, "s1f": 0, "w16": 0, "parents": 0})
    txt = render_score(items, d, info)
    ls = txt.split("\n")
    check(ls[0].startswith("T-613 VARIANTS") and ls[1].startswith(PROV + ": written 24.10.2026 12:00 (by date)") and "predict_1024v" in ls[1] and "(17) HIT" in txt and "(23) HIT" in txt and "SCORE: 7 HIT, 0 MISS, 0 incomplete, 0 split, 0 not scorable of 7 items" in txt, "the score report: provenance, a word per prediction, the score line")
    check("DOCUMENTS: s1e 42 read, 0 missing; s1f 84 read, 0 missing; f_ parents (local) 28 read, 0 missing; S1b w16 comparator 28 read, 0 missing" in txt and "DECISION RULES of predict_1024v:" in txt and txt.rstrip().endswith("TAIL"), "the score report: the documents line, the decision rules, the tail")
    check("PAIRED: champion st160 against the STATIC noop" in txt and "PAIRED: champion st200 against the STATIC noop" in txt and "PAIRED: mdp against its f_ parent" in txt and "PAIRED: w16mdp against its f_ parent" in txt and "PAIRED: w20 against its f_ parent" in txt
          and "PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME 28 units as w16mdp" in txt and "as w20" in txt, "the score report: a paired table per arm and the w16 comparator tables")
    check("both" in txt and "per unit: baskets fewer/more/equal" in txt and "floor ratio (arm over parent) median" in txt, "the tables carry the per-unit counts and the floor ratio")
    txt3 = render_score([i5, i22, items[0]], d, info)
    check("of 3 items" in txt3, "the score line counts the items it was given")
    dn = dict(data, missing={"s1e": 1, "s1f": 2, "w16": 3, "parents": 4})
    check("DOCUMENTS: s1e 42 read, 1 missing; s1f 84 read, 2 missing; f_ parents (local) 28 read, 4 missing; S1b w16 comparator 28 read, 3 missing" in render_score(score_all(dn), dn, info), "the documents line gives every kind its own counts")
    check("as mdp" not in txt and "280>224" in txt.split("as w16mdp")[1][:700] and "280>196" in txt.split("PAIRED: w16mdp against its f_ parent")[1][:700], "the comparator tables exist for w16mdp and w20 only, and show the w16 numbers (280>224), not the arm's (280>196)")
    txt_i = render_score(items_e, dict(data, missing={"s1e": 3, "s1f": 0, "w16": 0, "parents": 0}), info)
    check("(17) INCOMPLETE:" in txt_i and "3 incomplete" in txt_i, "the report prints INCOMPLETE as the word and counts it apart")
    txt_s = render_score([i5], d, info)
    check("(21) SPLIT:" in txt_s and "1 split" in txt_s, "the report prints SPLIT as the word and counts it apart")
    # tables
    tl = table_lines("TITLE", e_pairs(e, "st160"))
    check(tl[0] == "TITLE" and any(x.strip().startswith("both") and "14/0/0" in x for x in tl) and any("trades p>a" in x for x in tl) and any("baskets fewer/more/equal 14/0/0; stuck days lower/higher 14/0" in x for x in tl), "table_lines: the model's paired table plus the per-unit line: %s" % tl)
    check(extra_lines([]) == [] and "closed profit lower in 14 of 14" in extra_lines(e_pairs(e, "st160"))[0] and "floor ratio (arm over parent) median 0.900 min 0.900 max 0.900" in extra_lines(e_pairs(e, "st160"))[0] and "floor ratio" not in extra_lines(e_pairs(nm, "st160"))[0],
          "extra_lines: counts, closed profit lower, floor ratio; no money, no floor part")
    # --- boundaries and leave-one-pair-out on hand-built worlds
    P = S1.PAIRS

    def mk(rows_):
        s1f_, par_ = [], {}
        for sym, era, par, ak, an, pn, af, pf, ac, pc in rows_:
            par_[(sym, era, par)] = _uv(sym, era, par, n365=pn, stuck=10.0, closed=pc, income=pc + 1.0, floor=pf, yearly=0.1, trades=10)
            s1f_.append(_uv(sym, era, ak + "_x", n365=an, stuck=9.0, closed=ac, parent=par, arm_kind=ak, income=ac + 1.0, floor=af, yearly=0.1, trades=10))
        return s1f_, par_
    e_l = []
    for sym in P:
        for era in S1.ERAS:
            e_l.append(_uv(sym, era, "noop", n365=2, stuck=100.0 if sym == P[0] else 10.0, closed=5.0, income=7.0, floor=100.0, yearly=0.1, trades=100))
            e_l.append(_uv(sym, era, "st160", n365=1, stuck=2.0 if sym == P[0] else 9.0, closed=4.0, income=6.0, floor=90.0, yearly=0.1, trades=90))
    i_l = pred17(e_l)
    loo_l = [a for a in i_l["alts"] if a.startswith("leave-one-pair-out")][0]
    check(i_l["hit"] is True and "bar met in 6 of 7 leave-outs; FAILS without %s" % P[0] in loo_l, "(17) the leave-out is judged at the written bar (0.15), not at a softer one: %s" % loo_l)
    rows_a = [(sym, "early", "f_%d" % i, "mdp", 10 if i == 0 else 95, 100, 120.0, 100.0, 5.0, 6.0) for i, sym in enumerate(P)]
    i_a = pred20(*mk(rows_a))
    loo_a = [a for a in i_a["alts"] if a.startswith("leave-one-pair-out basket reduction of mdp")][0]
    check(i_a["hit"] is True and "bar met in 6 of 7 leave-outs; FAILS without %s" % P[0] in loo_a and i_a["alts"][0].startswith("basket reduction by era: early 0.171 (700 -> 580)"), "(20) the leave-out of the baskets is judged at the written bar (0.10); the era line comes first: %s | %s" % (loo_a, i_a["alts"][0]))
    rows_b = []
    for i, sym in enumerate(P):
        for era in S1.ERAS:
            for j in range(4 if i == 0 else 0):
                rows_b.append((sym, era, "f_%d_%d" % (i, j), "mdp", 9, 10, 120.0, 100.0, 5.0, 6.0))
    others = [(sym, era) for sym in P[1:] for era in S1.ERAS]
    for n_, r_ in enumerate([1.2] * 7 + [1.0] * 13):
        sym, era = others[n_ % 12]
        rows_b.append((sym, era, "f_%s_%d" % (sym, n_), "mdp", 9, 10, 100.0 * r_, 100.0, 5.0, 6.0))
    i_b = pred20(*mk(rows_b))
    loo_b = [a for a in i_b["alts"] if a.startswith("leave-one-pair-out median floor ratio of mdp")][0]
    check(i_b["hit"] is True and "median floor ratio 1.200 over 28 units" in i_b["value"] and "FAILS without %s" % P[0] in loo_b, "(20) the leave-out of the floor median is judged at the written bar (1.10): %s" % loo_b)
    i_m = pred20(*mk([("AUDCAD", "early", "f_0", "mdp", 5, 10, 100.0, 100.0, 5.0, 6.0), ("AUDCAD", "early", "f_1", "mdp", 5, 10, 100.0, 100.0, 5.0, 6.0), ("AUDCAD", "early", "f_2", "mdp", 5, 10, 500.0, 100.0, 5.0, 6.0)]))
    check(i_m["hit"] is False and "median floor ratio 1.000" in i_m["value"], "(20) the floor is the MEDIAN of the unit ratios (1, 1, 5 gives 1, not the mean 2.33): %s" % i_m["value"])
    i_e = pred20(*mk([("AUDCAD", "early", "f_0", "mdp", 10, 10, 120.0, 100.0, 5.0, 6.0), ("AUDCAD", "early", "f_1", "mdp", 10, 10, 120.0, 100.0, 5.0, 6.0)]))
    check(i_e["hit"] is False and i_e["facts"]["baskets_up"] is False, "(20) equal baskets are not 'baskets up'")
    rows_c = [("AUDCAD", "early", "f_%d" % i, "w20", 8, 10, 90.0, 100.0, 4.0 if i < 2 else 6.0, 6.0) for i in range(4)]
    i_c = pred23(*mk(rows_c))
    check(i_c["hit"] is False and "closed profit lower in 2 of 4 units (50.0 percent; bar: more than half)" in i_c["value"] and "lower in 2, higher in 0, equal in 2" in i_c["alts"][0], "(23) units with an equal closed profit are not lower: %s" % i_c["value"])

    def mk_w(arm_kind, an, pn, wn):
        s_, p_ = mk([("AUDCAD", "early", "f_0", arm_kind, an, pn, 90.0, 100.0, 4.0, 6.0)])
        return s_, p_, {("AUDCAD", "early", "f_0"): _uv("AUDCAD", "early", "w16_x", n365=wn, parent="f_0", arm_kind="w16", income=1.0, floor=1.0, yearly=0.1, trades=1)}
    i_b21 = pred21(*mk_w("w16mdp", 777000000.5, 1e9, 827000000.0))
    check(i_b21["hit"] is True and not i_b21.get("split"), "(21) a margin of 5e-10 under the bar is inside the tolerance on both readings: %s" % i_b21["alts"][:2])
    i_b22 = pred22(*mk_w("w20", 776999999.5, 1e9, 827000000.0))
    check(i_b22["hit"] is True and not i_b22.get("split"), "(22) a margin of 5e-10 over the bar is inside the tolerance on both readings: %s" % i_b22["alts"][:2])

    def mk_multi(arm_kind, arm_by_sym):
        rows_ = [(sym, "early", "f_%d" % i, arm_kind, arm_by_sym[sym], 100, 90.0, 100.0, 4.0, 6.0) for i, sym in enumerate(P)]
        s_, p_ = mk(rows_)
        return s_, p_, dict(((sym, "early", "f_%d" % i), _uv(sym, "early", "w16_x", n365=82.7, parent="f_%d" % i, arm_kind="w16", income=1.0, floor=1.0, yearly=0.1, trades=1)) for i, sym in enumerate(P))
    i_21 = pred21(*mk_multi("w16mdp", dict((sym, 0 if sym == P[0] else 80) for sym in P)))
    lw = [a for a in i_21["alts"] if a.startswith("leave-one-pair-out w16mdp reduction against the written")][0]
    ls = [a for a in i_21["alts"] if a.startswith("leave-one-pair-out w16mdp minus w16 on the same units")]
    check(i_21["hit"] is True and not i_21.get("split") and "bar met in 6 of 7 leave-outs; FAILS without %s" % P[0] in lw and len(ls) == 1 and "bar met in 6 of 7 leave-outs; FAILS without %s" % P[0] in ls[0],
          "(21) both leave-outs are judged at their own bars: %s | %s" % (lw, ls))
    i_22 = pred22(*mk_multi("w20", dict((sym, 10 if sym == P[0] else 95) for sym in P)))
    lw2 = [a for a in i_22["alts"] if a.startswith("leave-one-pair-out w20 reduction against the written")][0]
    ls2 = [a for a in i_22["alts"] if a.startswith("leave-one-pair-out |w20 minus w16| on the same units")]
    check(i_22["hit"] is True and not i_22.get("split") and "bar met in 6 of 7 leave-outs; FAILS without %s" % P[0] in lw2 and len(ls2) == 1 and "bar met in 6 of 7 leave-outs; FAILS without %s" % P[0] in ls2[0],
          "(22) both leave-outs are judged at their own bars: %s | %s" % (lw2, ls2))
    rev = pred18(list(reversed(_e_world())))
    check(rev["alts"][1].startswith("per cell: AUDCAD early win, AUDCAD mid win, EURCAD early win"), "(18) the cells are listed in order whatever the order of the documents: %s" % rev["alts"][1][:80])
    check(has_money([(_uv("A", "e", "a", income=1.0, floor=1.0), _uv("A", "e", "p"))]) == [] and has_money([(_uv("A", "e", "a"), _uv("A", "e", "p", income=1.0, floor=1.0))]) == [], "has_money: both units must carry their money")
    check(floor_ratios([(_uv("A", "e", "a"), _uv("A", "e", "p", income=1.0, floor=100.0))]) == [], "floor_ratios: an arm without a floor is left out")
    check(loo_rows([(_uv("A", "e", "a"), _uv("A", "e", "p"))], lambda ps: len(ps), lambda v: True) == [("A", None, None)], "loo_rows: leaving out the only pair leaves nothing to compute")
    check([x[0] for x in loo_rows(e_pairs(e, "st160"), lambda ps: len(ps), lambda v: True)] == list(S1.PAIRS) == sorted(S1.PAIRS), "loo_rows: the pairs are left out in alphabetical order (a set would give a different order in every process)")
    check("FAILS" not in loo_line("x", [("A", 0.5, True), ("B", None, None)]) and loo_line("x", [("A", 0.5, True), ("B", None, None)]).endswith("bar met in 1 of 2 leave-outs"), "loo_line: a leave-out with no value is not a failure")
    mix = [(_uv("A", "early", "a1", n365=1, stuck=5.0, closed=1.0, income=2.0, floor=10.0), _uv("A", "early", "p1", n365=2, stuck=10.0, closed=2.0, income=3.0, floor=10.0)),
           (_uv("A", "early", "a2", n365=3, stuck=20.0, closed=3.0, income=4.0, floor=10.0), _uv("A", "early", "p2", n365=2, stuck=10.0, closed=2.0, income=3.0, floor=10.0)),
           (_uv("A", "early", "a3", n365=2, stuck=10.0, closed=2.0, income=3.0, floor=10.0), _uv("A", "early", "p3", n365=2, stuck=10.0, closed=2.0, income=3.0, floor=10.0))]
    check(extra_lines(mix)[0].startswith("    per unit: baskets fewer/more/equal 1/1/1; stuck days lower/higher 1/1; closed profit lower in 1 of 3;"), "extra_lines: fewer, more and equal baskets are counted apart: %s" % extra_lines(mix)[0])
    tri_mid = same_unit_triples([(_uv("A", "mid", "a", parent="f_0"), _uv("A", "mid", "p"))], {("A", "mid", "f_0"): _uv("A", "mid", "w", parent="f_0")})
    check(len(tri_mid) == 1 and same_unit_triples([(_uv("A", "mid", "a", parent="f_0"), _uv("A", "mid", "p"))], {("A", "early", "f_0"): _uv("A", "early", "w", parent="f_0")}) == [] and same_unit_triples([], {}) == [], "same_unit_triples: the comparator of the SAME era")
    check(same_stat([(_uv("A", "e", "a", n365=0), _uv("A", "e", "p", n365=0), _uv("A", "e", "w", n365=0))]) is None and same_stat([(_uv("A", "e", "a", n365=1), _uv("A", "e", "p", n365=2), _uv("A", "e", "w", n365=1))]) == (0.5, 0.5), "same_stat: undefined without a parent basket, else the two reductions")
    # helpers
    pr = e_pairs(e, "st160")
    check(len(pr) == 14 and pr[0][0]["name"] == "st160" and pr[0][1]["name"] == "noop" and pr[0][0]["sym"] == pr[0][1]["sym"] and pr[0][0]["era"] == pr[0][1]["era"] and len(e_pairs(_e_world(miss_cell=True), "st160")) == 13 and e_pairs(e, "st300") == [], "e_pairs: arm against the static noop of the SAME cell, only cells that hold both")
    check(red_of([(_uv("A", "e", "a", n365=1), _uv("A", "e", "p", n365=4))], "n365") == (0.75, 4, 1) and red_of([(_uv("A", "e", "a", n365=1), _uv("A", "e", "p", n365=0))], "n365")[0] is None and red_of([], "n365")[0] is None, "red_of: (parent - arm) / parent, undefined without a parent")
    check(floor_ratios([(_uv("A", "e", "a", income=1.0, floor=50.0), _uv("A", "e", "p", income=1.0, floor=100.0)), (_uv("A", "e", "a"), _uv("A", "e", "p")), (_uv("A", "e", "a", income=1.0, floor=5.0), _uv("A", "e", "p", income=1.0, floor=0.0))]) == [0.5], "floor_ratios: arm over parent, units without a positive parent floor are left out")
    lr = loo_rows([(_uv("A", "e", "a", n365=1), _uv("A", "e", "p", n365=2)), (_uv("B", "e", "a", n365=2), _uv("B", "e", "p", n365=2))], lambda ps: red_of(ps, "n365")[0], lambda v: ge(v, 0.4))
    check(lr == [("A", 0.0, False), ("B", 0.5, True)] and loo_line("x", lr).endswith("bar met in 1 of 2 leave-outs; FAILS without A") and "A 0.000, B 0.500" in loo_line("x", lr) and "no value" in loo_line("x", [("A", None, None)]) and loo_rows([], lambda p: 1, lambda v: True) == [],
          "loo_rows / loo_line: each pair left out in turn, the bar met, the pairs whose removal fails the bar: %s" % loo_line("x", lr))
    one = loo_rows([(_uv("A", "e", "a", n365=1), _uv("A", "e", "p", n365=2))], lambda ps: red_of(ps, "n365")[0], lambda v: True)
    check(one == [("A", None, None)], "loo_rows: leaving out the only pair leaves nothing to read")
    check(by_era_line("L", [(_uv("A", "early", "a", n365=1), _uv("A", "early", "p", n365=2))], "n365") == "L by era: early 0.500 (2 -> 1); mid n/a (0 -> 0)", "by_era_line: the reduction per era")
    check(by_era_line("L", [(_uv("A", "mid", "a", stuck=10.4), _uv("A", "mid", "p", stuck=20.6))], "stuck") == "L by era: early n/a (0 -> 0); mid 0.495 (21 -> 10)" and num(3) == "3" and num(2.6) == "3", "by_era_line: whole numbers in the sums, floats rounded")
    check(word_v({"hit": True}) == "HIT" and word_v({"hit": False}) == "MISS" and word_v({"hit": None}) == "NOT SCORABLE" and word_v({"hit": True, "incomplete": True}) == "INCOMPLETE" and word_v({"hit": True, "split": True}) == "SPLIT"
          and word_v({"hit": True, "incomplete": True, "split": True}) == "INCOMPLETE", "word_v: HIT, MISS, NOT SCORABLE, INCOMPLETE, SPLIT")


def _t_load(check, near) -> None:
    """load_variants with stubs: the plans, the loader, the parents and the S1b comparator rows."""
    e_rows = [S1.row("AUDCAD", "early", "noop", {"max_spread": 40}, True, "s1e", "s1e"), S1.row("AUDCAD", "early", "st160", {"grid_step_base_pips_buy": 32}, True, "s1e", "s1e")]
    f_rows = [S1.row("AUDCAD", "early", "mdp_a", {"mult_stop_base_buy": 7}, False, "s1f", "s1f", parent="f_a", arm_kind="mdp"), S1.row("AUDCAD", "mid", "mdp_a", {"mult_stop_base_buy": 7}, False, "s1f", "s1f", parent="f_a", arm_kind="mdp"),
              S1.row("AUDCAD", "early", "w20_a", {"grid_step_base_pips_buy": 40}, False, "s1f", "s1f", parent="f_a", arm_kind="w20")]
    b_rows = [S1.row("AUDCAD", "early", "w16_a", {"grid_step_base_pips_buy": 32}, False, "s1b", "s1b", parent="f_a", arm_kind="w16"), S1.row("AUDCAD", "early", "w16_z", {"grid_step_base_pips_buy": 32}, False, "s1b", "s1b", parent="f_z", arm_kind="w16"),
              S1.row("AUDCAD", "early", "md_a", {"mult_stop_base_buy": 5}, False, "s1b", "s1b", parent="f_a", arm_kind="md"), S1.row("AUDCAD", "mid", "w16_a", {"grid_step_base_pips_buy": 32}, False, "s1b", "s1b", parent="f_a", arm_kind="w16")]
    seen, plist = [], []

    def loader(path, sym, era, base, money, cache_dir):
        seen.append((os.path.basename(os.path.dirname(path)), os.path.basename(path), money))
        if "st160" in path:
            return None
        return None if ("w16_a" in path and "2015" in path) else {"sym": sym, "era": era, "n365": 1}

    def ploader(path, sym, era, base, money):
        plist.append((os.path.basename(os.path.dirname(path)), os.path.basename(path), money))
        return None if era == "mid" else {"sym": sym, "era": era, "n365": 3}
    d = load_variants(True, log=lambda m: None, plans={"s1e": e_rows, "s1f": f_rows, "s1b": b_rows}, base_of=lambda s: {}, loader=loader, parent_loader=ploader)
    check(len(d["s1e"]) == 1 and len(d["s1f"]) == 3 and d["missing"] == {"s1e": 1, "s1f": 0, "w16": 1, "parents": 1} and sorted(d["w16"]) == [("AUDCAD", "early", "f_a")],
          "load_variants: units of both plans, the S1b w16 comparator rows of the wanted parents only (not f_z, not md), every kind counted apart: %s %s" % (d["missing"], sorted(d["w16"])))
    check(sorted(d["parents"]) == [("AUDCAD", "early", "f_a")] and len(plist) == 2 and plist[0] == ("pool", "AUDCAD_f_a_2010-05-20_2014-12-01.json.gz", True) and plist[1][1] == "AUDCAD_f_a_2015-01-20_2022-05-01.json.gz",
          "load_variants: each wanted parent is read once per era, from the pool; a missing parent is absent: %s" % plist)
    check(sorted(set(x[0] for x in seen)) == ["s1b", "s1e", "s1f"] and any(x[:2] == ("s1e", "AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz") for x in seen) and not any("md_a" in x[1] or "w16_z" in x[1] for x in seen) and all(x[2] is True for x in seen) and all(x[2] is True for x in plist),
          "load_variants: documents from the farm sub-directories s1e, s1f, s1b only for the wanted rows, money asked everywhere: %s" % seen[:5])
    seen.clear()
    plist.clear()
    load_variants(False, log=lambda m: None, plans={"s1e": e_rows, "s1f": f_rows, "s1b": b_rows}, base_of=lambda s: {}, loader=loader, parent_loader=ploader)
    check(seen and all(x[2] is False for x in seen) and plist and all(x[2] is False for x in plist), "load_variants without money asks for none, for S1e, S1f, the comparator and the parents")


def _t_cmds(check, near) -> None:
    """The routing of main() with every command replaced by a recorder, and cmd_score with a stub loader."""
    g = globals()
    names = ("cmd_plan", "cmd_check_plan", "cmd_mini", "cmd_launch", "cmd_progress", "cmd_score")
    real = dict((n, g[n]) for n in names)
    calls = []
    try:
        for n in names:
            g[n] = (lambda n_: lambda *a: calls.append((n_,) + a) or 0)(n)
        main(["--plan", "s1f", "--write", "x.json"])
        main(["--plan", "s1e"])
        main(["--check-plan", "p.json"])
        main(["--mini"])
        main(["--mini", "--dry", "--wait-hours", "1.5"])
        main(["--launch", "p.json", "--stage", "2", "--era", "mid", "--dry", "--min-gb", "80", "--wait-hours", "2"])
        main(["--launch", "q.json"])
        main(["--progress"])
        main(["--score", "--no-money", "--write", "w.txt"])
        main(["--score"])
        import contextlib as cl
        with cl.redirect_stdout(io.StringIO()) as buf:
            rc_help = main([])
    finally:
        g.update(real)
    check(calls == [("cmd_plan", "s1f", "x.json"), ("cmd_plan", "s1e", None), ("cmd_check_plan", "p.json"), ("cmd_mini", False, 6.0), ("cmd_mini", True, 1.5), ("cmd_launch", "p.json", 2, "mid", True, 80.0, 2.0),
                      ("cmd_launch", "q.json", None, None, False, 70.0, 0.0), ("cmd_progress",), ("cmd_score", True, "w.txt"), ("cmd_score", False, None)], "main: every command gets its arguments (the mini-run waits six hours by default, the launch does not wait): %s" % calls)
    check(rc_help == 0 and "--launch" in buf.getvalue(), "main: no command prints the help")
    real_plan_path, real_load = g["PLAN_PATH"], g["load_variants"]
    try:
        s1f, parents, w16 = _f_world(w_tot={"w16mdp": 7, "w20": 8, "w16": 8})
        seen = []
        g["load_variants"] = lambda money, log=say: seen.append(money) or {"plans": {}, "s1e": _e_world(), "s1f": s1f, "parents": parents, "w16": w16, "missing": {"s1e": 0, "s1f": 0, "w16": 0, "parents": 0}}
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
        g["PLAN_PATH"], g["load_variants"] = real_plan_path, real_load
    check(rc_a == 0 and rc_b == 0 and seen == [True, False], "cmd_score: money is computed unless --no-money: %s" % seen)
    check(txt.split("\n")[1].startswith(PROV + ": written ") and "--score --no-money" in txt.split("\n")[1] and "(sha256 -/-)" in txt.split("\n")[1] and "script md5 %s" % script_md5() in txt.split("\n")[1] and "SCORE: 7 HIT" in txt and buf2.getvalue().startswith("T-613 VARIANTS"),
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
    check(SUB_E == "s1e" and SUB_F == "s1f" and KIND_E == "s1e" and KIND_F == "s1f" and PLAN_NAMES == ("s1e", "s1f") and E_ARMS == ("noop", "st160", "st200") and F_ARMS == ("mdp", "w16mdp", "w20") and DEPTH_ARMS == ("mdp", "w16mdp"), "the design names are those of the brief")
    check(W16_REDUCTION == 0.173 and P17_DROP == 0.15 and P18_WON == 8 and P19_LOWER == 10 and P20_DROP == 0.10 and P20_FLOOR == 1.10 and P21_POINTS == 0.05 and P22_POINTS == 0.05 and N_CELLS == 14, "the thresholds of the scorer are the numbers of predict_1024v")
    check(NEEDS == {17: ("s1e",), 18: ("s1e",), 19: ("s1e",), 20: ("s1f", "parents"), 21: ("s1f", "parents", "w16"), 22: ("s1f", "parents", "w16"), 23: ("s1f", "parents")}, "the documents each item reads")
    check(MINI_REPORT.replace("\\", "/").endswith("docs/reports/T613_variants_mini.txt") and SCORE_REPORT.replace("\\", "/").endswith("docs/reports/T613_variants_score.txt") and PLAN_PATH == S1.PLAN_PATH, "the report and plan paths")
    check(len(script_md5()) == 12, "script md5")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t613_variants self-test: a process start (ssh / engine) was attempted")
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
    for fn in (_t_arms, _t_plans, _t_lint, _t_farm, _t_mini, _t_score, _t_load, _t_cmds, _t_misc):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t613_variants self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t613_variants: OK (%.1f s: the arm formulas (the raised stop under its ceiling, the real lot ladder and validate()), the two plans (42 static jobs, up to 3 x 112 adaptive jobs, every drop counted), the lint and the pairing check, "
          "the memory gate and the launch, the mini-run picker, flow, judge and report, every prediction at its boundary with the leave-one-pair-out and the two readings, the tables and the report)" % (time.time() - t0))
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
