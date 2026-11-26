#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the tables below compare a STRATUM of candidates (R1, the three dose bands together) with the controls of the SAME draw, pair by pair: the candidates are different configs drawn from one distribution, not arms of one control card, so scripts/verdict_table.py (one 'control' row and arms against it) cannot take them; each table is PAIRED (a stratum against its own draw on the same tape, the pair is the unit), DECOMPOSED (closed profit and end mark apart, floor apart, differences and never ratios across negative medians) and carries a trades column
"""T-616 S1m: THE RESTART-DATE EXPERIMENT on OUR tape - the 252 candidates of S1a started 12 months later (window 2023-06-01..2026-07-15), through the farm job server.

WHY (docs/tasks.yaml T-616, redteam_1024; docs/reports/T613_redteam_1024.txt sections 4 and 10): on our tape (2022-06-01..2026-07-15) 60 percent of the net reduction of baskets of 365 days or more (R1 over the controls)
comes from baskets OPENED in 2022 and the 8 largest half-year blocks carry 100 percent.  The red team's dating variants DELETE cycles; they do not restart the grid.  Only an engine run with a later start can tell whether
the hang-lean on the current tape is a 2022-episode artifact.  This module builds that run: the SAME 252 candidates (the plan of t613_stage2: the draw files logs/t613/fresh1019_<SYM>.json, 7 pairs x (12 controls + 3 bands
of 8), the champion's card config with the candidate's patch and the BOOK PAD), the SAME dispatch (t613_stage2.run_leg, a copy), only date_from moved to 2023-06-01; cards go to the NEW catalog run_catalog/T616_RESTART/<SYM>.

THE FARM PATH FOR A LATER START (read in the source, proved by the judged mini-run): dispatch_configs(date_from, date_to) -> clamp_window_to_cache -> _remote_preflight: the farm needs a window file with
start <= date_from and end >= date_to (+grace, capped at the cache edge) and the same for the H1 rates; the covering file of the 4-year run (AUDCAD_2022-06-01_2026-07-15_*.parquet and the rates file
AUDCAD_H1_2022-05-15_2026-07-15_*) COVERS 2023-06-01 and 2023-05-15, so no TICK file is shipped; the preflight cuts and ships only the small H1 rates slice of the new window (AUDCAD_H1_2023-05-15_2026-07-15_*, USDCAD_H1_2023-05-15_*, under 1 MB each;
checked bar for bar equal to the covering rates file on the overlap); the worker takes the sub-window as a VIEW on the covering window's sidecars (tick_cache._covering_window_view, T-281) and the data gate judges the covering window's
quality report narrowed to the run window.  No sidecar and no signed window has to be made, no script has to be edited.  The card's provenance names the covering tape file (the same
tick_cache_sha256 as the 2022-start card of the same candidate) - that identity is one of the mini-run's checks: ONE tape, a different start.

DEFINITIONS (fixed before any restart card existed)
  RESTART      window (2023-06-01, 2026-07-15): 1140 days; the engine opens the first order at the first tick on or after 2023-06-01 from a CLEAN account.
  CANDIDATES   the 252 rows of the S2 plan (logs/t613/plan_s2.json), unchanged: name, stratum, patch, config hash; the lint proves them equal to the S2 plan's and to the champion of today.
  BASKET       a cycle of 365 days or more (lifetime_hours / 24 >= 365; an open cycle is aged to the tape end by the engine); STUCK DAYS = sum of max(0, lifetime_days - 180); the unit of t612 / t613.
  R1, CONTROLS R1 = the three dose bands together (24 candidates per pair); controls = the 12 first names of the unconditioned stream (20 of the 84 happen to lie in the R1 region); the strata of the draw file.
  RR           the red team's ratio: the sum over the pairs of the R1 MEAN baskets per candidate over the sum over the pairs of the control mean (the Poisson fixed-effect ratio when cells are equal); LOWER = more hang-lean.
               Cells where one of the groups has no card are left out of both sums.  The same statistic is computed on the 2022-start cards of the same candidates (the reproduction of the red team's 0.667, 6 pairs lower, 1 higher, 0 equal).

PREDICTION (35), WRITTEN in docs/tasks.yaml T-616 redteam_1024 BEFORE the run (not edited here), and the READINGS FIXED BEFORE ANY RESTART CARD
  (35a) RR <= 0.85 (equal holds, to 1e-9).  RR undefined (no basket in either group) = NOT SCORABLE, never a MISS; controls without baskets and R1 with some = an infinite ratio = MISS.
  (35b) the sign holds in at least 5 of 7 pairs: a pair HOLDS when its R1 mean is STRICTLY lower than its controls' mean (an equal pair, 0 against 0 included, does not hold; the alternative reading lower-or-equal is printed beside it).
  DECISION as written: a miss means the ours-tape hang-lean is a 2022-episode artifact and the sentence about the current tape is withdrawn; both HIT means it survives a restart.  Which half missed is named.  Nothing here
  changes a champion or a live set and no search is designed by any outcome.
  Printed beside, never replacing: the pooled ratio with a bootstrap interval (candidates resampled inside pair and class), the within-pair label permutation P (one-sided lower), leave-one-pair-out, the ratio without
  the baskets opened in the first 183 days, without each half-year of the open in turn, the net reduction by half-year of the OPEN (the segment decomposition) and its largest blocks, the same table for the 2022-start cards,
  the deletion variant of the 2022-start cards (baskets opened on or after 2023-06-01 only) against the real restart, and THIN flags (fewer than 5 control baskets in all).

THE PASSPORT HAS A STRUCTURAL ZERO ON THIS WINDOW (found while designing, before any restart card): champion_judge.crit_has_monster asks whether THE tape's largest 60-day excursion falls INSIDE the card's window.  Those dates
are 2022-09-26 (GBPCHF), 2022-10-13 (USDCAD), 2022-12-14 (GBPCAD), 2022-12-15 (EURCAD), 2023-01-13 (USDJPY), 2023-01-26 (AUDCAD) and 2024-08-05 (NZDCHF): six of the seven are BEFORE 2023-06-01, so the literal lab-4y
passport fails has_monster for every candidate of those pairs by construction, whatever the config.  The literal pass rate is printed (the brief asks for it) AND the pass rate on the other five hard criteria (window_days,
both_legs, no_dead_side, finite_deposit, validator_clean) beside it; the second is the informative one.  ГРАНИЦА КОРПУСА, not a debt: no re-run cures it, a later start cannot contain a 2022 monster.

CAVEATS, TYPED (each one is a DEBT with the owning task, or ГРАНИЦА КОРПУСА)
  ГРАНИЦА КОРПУСА: the restart tape is the SAME price path as the 2022-start tape from 2023-06-01 on; it is not a fourth independent path, it removes the first year (and the 2022 monsters) and nothing else.
  ГРАНИЦА КОРПУСА: one restart date; a different date is another sample, not a replicate, and none is claimed.
  ГРАНИЦА КОРПУСА: a baskets-of-365-days definition on a 1140-day window cannot count a basket opened after 2025-07-15, so the last year of opens is structurally empty for it.
  DEBT: no MT5 Tester reconciliation of these cards - owner T-243; no restart/slippage model - owner T-155.

COMMANDS (exit codes: 0 ok, 1 a failed judgement, 2 lint / farm refusal, 3 memory gate, 4 code gate)
    python -X utf8 scripts/t616_restart.py --self-test
    python -X utf8 scripts/t616_restart.py --plan [--write [PATH]]               # the 252 jobs from the draw files; lint (champion of today, book pad, validate(), strata, S1a keys, equal to the S2 plan's rows)
    python -X utf8 scripts/t616_restart.py --check-plan                          # the lint of the written plan logs/t616/plan_restart.json
    python -X utf8 scripts/t616_restart.py --mini [--dry] [--judge-only] [--wait-hours H]   # the judged mini-run: ONE pair, 3 candidates, ONE AT A TIME, each with MemAvailable >= 70 GB; docs/reports/T616_restart_mini.txt
    python -X utf8 scripts/t616_restart.py --run [--only A,B] [--workers N] [--dry] [--wait-hours H]   # every missing card, leg by leg, resumable by key; refused unless the mini-run was judged OK on this run path; detach-friendly
    python -X utf8 scripts/t616_restart.py --progress                            # cards present per leg
    python -X utf8 scripts/t616_restart.py --score [--write [PATH]] [--boot N]   # prediction (35) HIT / MISS by its text, tables, leave-one-pair-out, segments; INCOMPLETE while cards are missing

PROVENANCE OF THE CONSTANTS: 0.85 and 5 of 7 are the text of redteam_1024 (35); the restart date 2023-06-01, the bootstrap size 2000 and seed 6161, the permutation size 4000 and seed 6162, the thin limit 5, the cut at 90 days
for the long-cycle list and the 12-minute wall bar of a mini job were chosen when this module was written, before any restart card existed.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import io
import json
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the draw files, plan IO, cfg_problems (never edited)
import t613_stage2 as S2                          # noqa: E402 - the plan of the 252, its lint, the jobs of a leg, the passport, the money, the tables (never edited)
import t613_variants as V                         # noqa: E402 - the memory gate and the retry (never edited)

T14 = S1.T14
PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
SCHEMA = 1
STUDY = "t616_restart"
OLD_WINDOW = S1.OURS_WINDOW                       # ("2022-06-01", "2026-07-15"): the window of the S2 cards
RESTART_FROM = "2023-06-01"
WINDOW = (RESTART_FROM, OLD_WINDOW[1])
LOG_DIR = os.path.join(ROOT, "logs", "t616")
PLAN_FILE = os.path.join(LOG_DIR, "plan_restart.json")
STATE_FILE = os.path.join(LOG_DIR, "restart_mini_state.json")
UNIT_DIR = os.path.join(LOG_DIR, "restart_units")
OLD_UNIT_DIR = os.path.join(LOG_DIR, "restart_old_units")
CATALOG = os.path.join(ROOT, "run_catalog", "T616_RESTART")
OLD_CATALOG = S2.CATALOG                          # run_catalog/T613_S2: the 2022-start cards of the same candidates
S2_PLAN = S2.PLAN_PATH
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T616_restart_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T616_restart_score.txt")
PAIRS = S1.PAIRS
STRATA = S1.STRATA
BAND_LABELS = S1.BAND_LABELS
N_CTRL, PER_BAND = S1.N_CTRL, S1.PER_BAND
PROFILE = S2.PROFILE
EXPECT_CORE = V.EXPECT_CORE                       # 41c36b9f
MIN_AVAIL_GB = V.MIN_AVAIL_GB                     # 70
MINI_WAIT_H = V.MINI_WAIT_H
RUN_WAIT_H = 6.0
DEFAULT_WORKERS = S2.DEFAULT_WORKERS
JOB_TIMEOUT = S2.JOB_TIMEOUT
HANG_DAYS = S1.T.HANG_DAYS                        # 365.0
STUCK_FROM = S1.T.STUCK_FROM                      # 180.0
LONG_MIN = 90.0                                   # the unit keeps the cycles of at least this many days (every definition used here is at or above it)
P35_RR = 0.85
P35_PAIRS = 5
BOOT_N, BOOT_SEED = 2000, 6161
PERM_N, PERM_SEED = 4000, 6162
THIN = S2.THIN
THIN_BASKETS = 5                                  # fewer control baskets than this in all: the ratio is printed with a THIN flag
MINI_PAIR, MINI_PICK = S2.MINI_PAIR, S2.MINI_PICK
MINI_WALL_MIN = 12.0                              # per mini job, wall clock
TIME_FACTOR, MEM_FACTOR = 1.25, 1.25              # the restart job against the 2022-start card of the same candidate (fewer ticks: it should not be slower)
TICK_BAND = (0.60, 0.90)                          # restart tick_count over the 2022-start card's: 1140 of 1505 days = 0.76
START_SLACK_DAYS = 7                              # the first cycle opens within this many days of the restart date
CURVE_SLACK_DAYS = 2
AGE_SPREAD_H = 2.0                                # open cycles are aged to ONE tape end: their end instants agree within this
BORN_SLACK_S = S2.BORN_SLACK_S
CONVERGE_FROM = "2024-06-01"                      # the share of cycles opened from here on that equal the 2022-start card's (information)
RT_REF = (0.667, 6, 1, 0)                         # what docs/reports/T613_redteam_1024.txt prints for ours (n365): RR, pairs lower / higher / equal
EPS = S1.EPS

ge, le, _f = S1.ge, S1.le, S1._f
say = S1.say
fr = S2.fr


def rel(path: str) -> str:
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def epoch_of(s) -> float:
    """Epoch seconds (UTC) of 'YYYY-MM-DD[ T]HH:MM:SS[.fraction]' (nanosecond fractions included); None when it cannot be read."""
    import calendar
    try:
        t = str(s)[:19].replace("T", " ")
        if len(t) == 10:
            t += " 00:00:00"
        return float(calendar.timegm(time.strptime(t, "%Y-%m-%d %H:%M:%S")))
    except (ValueError, TypeError):
        return None


def days_between(a: str, b: str) -> int:
    return int((epoch_of(b) - epoch_of(a)) // 86400)


def half_label(t) -> str:
    """'2023H2' for an open time '2023-08-01T...'; '' when the time is missing."""
    s = str(t or "")
    if len(s) < 7 or not s[:4].isdigit() or not s[5:7].isdigit():
        return ""
    return "%sH%d" % (s[:4], 1 if int(s[5:7]) <= 6 else 2)


# ============================================================================== the plan: the S2 rows, the restart window

def build_plan(draws: dict) -> dict:
    """The restart plan: the S2 rows of the draw files unchanged (kind 'restart'), the window, the catalog."""
    rows = [dict(r, kind="restart") for r in S2.plan_s2(draws)]
    return {"schema": SCHEMA, "study": STUDY, "window": list(WINDOW), "old_window": list(OLD_WINDOW), "catalog": rel(CATALOG), "old_catalog": rel(OLD_CATALOG), "rows": rows}


def load_plan(path: str = None) -> dict:
    with io.open(path or PLAN_FILE, encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, dict) or not isinstance(obj.get("rows"), list):
        raise SystemExit("[T-616 s1m] %s is not a restart plan (a dict with rows)" % (path or PLAN_FILE))
    return obj


def write_json(path: str, obj) -> str:
    return S1.write_plan(obj, path)


def plan_sha(path: str = None) -> str:
    p = path or PLAN_FILE
    return S1.file_sha(p)[:12] if os.path.exists(p) else "none"


def key_of(r: dict) -> tuple:
    return (r["sym"], r["name"], r["stratum"], r["cfg_sha"], json.dumps(r["patch"], sort_keys=True))


def lint(plan: dict, draws: dict, lint_fn=None, base_rows=None, min_days: int = None) -> dict:
    """{problems, n}: the window against the design, the catalog is a NEW one, every row of kind 'restart', the rows against the champion of today (t613_stage2.lint_real: book pad, validate(), strata, S1a keys) and
    equal, name for name, hash for hash, to the rows of the S2 plan - the SAME 252 candidates."""
    bad = []
    if plan.get("schema") != SCHEMA:
        bad.append("the plan schema %s is not %s" % (plan.get("schema"), SCHEMA))
    if plan.get("window") != list(WINDOW):
        bad.append("the plan window %s is not %s" % (plan.get("window"), list(WINDOW)))
    if not (WINDOW[0] > OLD_WINDOW[0] and WINDOW[1] == OLD_WINDOW[1]):
        bad.append("the restart window %s is not a LATER start on the same end as the S2 window %s" % (list(WINDOW), list(OLD_WINDOW)))
    if min_days is None:
        try:
            import champion_judge as cj
            min_days = int(cj.POLICY[PROFILE]["MIN_WINDOW_DAYS"])
        except Exception:                                                     # noqa: BLE001 - the floor is a lint, the passport asks again
            min_days = 1000
    if days_between(WINDOW[0], WINDOW[1]) < min_days:
        bad.append("the restart window is %d days, the passport wants %d" % (days_between(WINDOW[0], WINDOW[1]), min_days))
    if plan.get("catalog") != rel(CATALOG):
        bad.append("the plan catalog %s is not %s" % (plan.get("catalog"), rel(CATALOG)))
    if os.path.abspath(CATALOG) == os.path.abspath(OLD_CATALOG):
        bad.append("the restart catalog is the S2 catalog: a card of the 2022 start would be mistaken for a restart card")
    rows = plan.get("rows") or []
    for r in rows:
        if r.get("kind") != "restart":
            bad.append("%s %s: kind %s is not 'restart'" % (r.get("sym"), r.get("name"), r.get("kind")))
            break
    rep = (lint_fn or S2.lint_real)(rows, draws)
    bad += list(rep["problems"])
    if base_rows is not None:
        mine = dict((k[:2], k) for k in (key_of(r) for r in rows if all(x in r for x in ("sym", "name", "stratum", "cfg_sha", "patch"))))
        base = dict((k[:2], k) for k in (key_of(r) for r in base_rows))
        only_here, only_there = sorted(set(mine) - set(base)), sorted(set(base) - set(mine))
        if only_here or only_there:
            bad.append("the candidates differ from the S2 plan's: %d only here (%s), %d only there (%s)" % (len(only_here), only_here[:2], len(only_there), only_there[:2]))
        diff = sorted(k for k in set(mine) & set(base) if mine[k] != base[k])
        if diff:
            bad.append("%d candidates differ from the S2 plan's in stratum, patch or config hash, e.g. %s" % (len(diff), diff[:2]))
    return {"problems": bad, "n": len(rows)}


def lint_real(plan: dict, draws: dict) -> dict:
    base = S1.load_plan(S2_PLAN) if os.path.exists(S2_PLAN) else None
    return lint(plan, draws, None, base)


def cmd_plan(write=None, log=say, draws=None, lint_fn=None) -> int:
    draws = draws if draws is not None else S2.load_draws()
    plan = build_plan(draws)
    rep = (lint_fn or lint_real)(plan, draws)
    log("[T-616 s1m] plan: %d jobs, window %s..%s, catalog %s, lint %d problems" % (rep["n"], WINDOW[0], WINDOW[1], plan["catalog"], len(rep["problems"])))
    for p in rep["problems"][:30]:
        log("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    per = {}
    for r in plan["rows"]:
        per[r["stratum"]] = per.get(r["stratum"], 0) + 1
    legs = dict((s, sum(1 for r in plan["rows"] if r["sym"] == s)) for s in PAIRS)
    log("[T-616 s1m] strata %s; jobs per leg %s" % (", ".join("%s %d" % (st, per.get(st, 0)) for st in STRATA), ", ".join("%s %d" % kv for kv in legs.items())))
    if write:
        path = write_json(PLAN_FILE if write is True else write, plan)
        log("[T-616 s1m] plan written: %s, sha256 %s" % (rel(path), S1.file_sha(path)[:12]))
    return 0


def cmd_check_plan(log=say, path: str = None, draws=None, lint_fn=None) -> int:
    plan = load_plan(path)
    draws = draws if draws is not None else S2.load_draws()
    rep = (lint_fn or lint_real)(plan, draws)
    log("[T-616 s1m] plan %s (sha256 %s): %d jobs, lint %d problems" % (rel(path or PLAN_FILE), plan_sha(path), rep["n"], len(rep["problems"])))
    for p in rep["problems"][:30]:
        log("  PROBLEM " + p)
    return 1 if rep["problems"] else 0


# ============================================================================== running: one dispatch per leg (a copy of t613_stage2.run_leg with the restart window)

def jobs_of_leg(sym: str, rows: list, draws: dict, names=None) -> dict:
    """{name: padded config} of the leg in plan order: the S2 function (the config is read from the draw file and must hash to the plan's)."""
    return S2.jobs_of_leg(sym, rows, draws, names)


def run_leg(sym: str, jobs: dict, workers: int = DEFAULT_WORKERS, log=say, hooks=None, catalog: str = None) -> int:
    """The jobs of one leg through the farm job server: warm the tape for the RESTART window, dispatch_configs with the farm required (no local fallback), the resumable dispatch retried by t509.dispatch_retry.  0 = every card
    is there; 2 = the farm refused something.  `hooks` replaces the farm calls in the self-test: warm, dispatch, flags, mem, retry."""
    h = hooks or {}
    cat = os.path.join(catalog or CATALOG, sym)
    os.makedirs(cat, exist_ok=True)
    if h:
        warm_fn, dispatch, flags, mem, retry = h["warm"], h["dispatch"], h["flags"], h["mem"], h["retry"]
    else:
        import t215_realmoney as rm
        import farm_cache_warm as FW
        import t509_rank_transfer as K9
        from python_bridge.fleet_policy import mem_per_worker_for
        from python_bridge.study import dispatch_configs
        rm.set_profile("robo")
        warm_fn, dispatch, flags, retry = FW.warm, dispatch_configs, rm.flags_for("control"), K9.dispatch_retry
        mem = mem_per_worker_for

    def warm():
        ok, lines = warm_fn(sym, WINDOW[0], WINDOW[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    res, fail = retry(lambda: dispatch(STUDY, jobs, sym, WINDOW[0], WINDOW[1], flags, cat, mem_per_worker_mb=mem(sym, WINDOW[0], WINDOW[1]), local_per_worker_gb=3.0, local_cap=0,
                                       job_timeout=JOB_TIMEOUT, allow_local_fallback=False, remote_max_workers=workers), log=log, between=warm)
    if fail:
        log("[T-616 s1m] farm refused %s: %s" % (sym, str(fail)[:600]))
        return 2
    log("[T-616 s1m] farm %s: %d cards in %s" % (sym, len(jobs), cat))
    return 0


def card_path(sym: str, name: str, catalog: str = None):
    return S2.card_path(sym, name, catalog or CATALOG)


def cards_present(sym: str, names: list, catalog: str = None) -> int:
    return sum(1 for n in names if card_path(sym, n, catalog) is not None)


def run_path_fp() -> str:
    """md5 of the source of the run path and the constants that steer it: the mini-run only judges THIS code; --run refuses when it changed after the mini-run was judged."""
    try:
        src = "".join(inspect.getsource(f) for f in (build_plan, lint, jobs_of_leg, run_leg, cmd_run, mini_ok, card_path, cards_present, gates, memory_gate, run_one_job))
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr((SCHEMA, WINDOW, STUDY, JOB_TIMEOUT, EXPECT_CORE, MIN_AVAIL_GB, DEFAULT_WORKERS))).encode("utf-8")).hexdigest()[:12]


def read_json_or_none(path):
    return S2.read_json_or_none(path)


def mini_ok(state_path: str = None, fp: str = None, psha: str = None) -> tuple:
    """(ok, why): the recorded mini-run was judged OK on the current run path and the current plan."""
    st = read_json_or_none(state_path or STATE_FILE)
    if not st:
        return False, "no judged mini-run on record (%s)" % rel(state_path or STATE_FILE)
    if not st.get("ok"):
        return False, "the recorded mini-run was NOT judged OK (%s)" % st.get("when")
    now = fp or run_path_fp()
    if st.get("run_path_fp") != now:
        return False, "the run path changed after the mini-run was judged (%s then, %s now): judge a mini-run again" % (st.get("run_path_fp"), now)
    ps = psha if psha is not None else plan_sha()
    if st.get("plan") != ps:
        return False, "the plan changed after the mini-run was judged (%s then, %s now)" % (st.get("plan"), ps)
    return True, "mini-run judged OK %s on run path %s, plan %s" % (st.get("when"), now, ps)


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module reaches a file, the farm or an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.plan_path = PLAN_FILE
        self.state_path = STATE_FILE
        self.mini_report = MINI_REPORT
        self.catalog = CATALOG
        self.old_catalog = OLD_CATALOG
        self.load_plan = load_plan
        self.draws = S2.load_draws
        self.lint = lint_real
        self.local_core = local_core
        self.check_code = None
        self.wait_for_memory = V.wait_for_memory
        self.run_leg = run_leg
        self.read_card = read_card
        self.fp_for = real_fp
        self.judge = None
        self.money_fn = None
        self.cell_fn = None
        self.tree_digest = None
        self.sleep = time.sleep
        self.clock = time.time
        self.mini_ok = mini_ok
        self.__dict__.update(kw)

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def path_of(self, sym: str, name: str, old: bool = False):
        return card_path(sym, name, self.old_catalog if old else self.catalog)


def local_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()


def read_card(path: str):
    from python_bridge.catalog import cardfile
    return cardfile.read_json(path)


def real_fp(cfg: dict, date_to: str) -> str:
    import t215_realmoney as rm
    from python_bridge.study import card_fingerprint
    rm.set_profile("robo")
    return card_fingerprint(MINI_PAIR, cfg, WINDOW[0], date_to, rm.flags_for("control"))


def gates(env: Env) -> int:
    """0 when the local core is the predicted one and the farm code equals this tree (the dispatch would otherwise re-sync python_bridge on the farm); else 4."""
    core = env.local_core()
    if core[:8] != EXPECT_CORE:
        env.out("[T-616 s1m] REFUSED: the local core is %s, the prediction names %s" % (core[:8], EXPECT_CORE))
        return 4
    rc = (env.check_code or T14.cmd_check_code)(env.get_farm())
    if rc != 0:
        env.out("[T-616 s1m] REFUSED: --check-code of t614_farm_hist exited %s (the farm code differs from this tree)" % rc)
        return 4
    return 0


def memory_gate(env: Env, wait_hours: float) -> tuple:
    return env.wait_for_memory(env.get_farm(), MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)


def run_one_job(env: Env, sym: str, jobs: dict, workers: int):
    """One dispatch (resumable: a card that exists is skipped by the dispatch) with ONE retry after a dropped ssh call; the return code of run_leg."""
    return V.with_retry(lambda: env.run_leg(sym, jobs, workers, env.out), sleep=env.sleep, out=env.out)



def cmd_run(workers: int = DEFAULT_WORKERS, only=None, wait_hours: float = RUN_WAIT_H, dry: bool = False, env: Env = None) -> int:
    env = env or Env()
    ok, why = env.mini_ok(env.state_path)
    if not ok:
        env.out("[T-616 s1m] REFUSED: %s" % why)
        return 2
    env.out("[T-616 s1m] %s" % why)
    plan = env.load_plan(env.plan_path)
    draws = env.draws()
    rep = env.lint(plan, draws)
    if rep["problems"]:
        for p in rep["problems"][:20]:
            env.out("  PROBLEM " + p)
        env.out("[T-616 s1m] REFUSED: the plan does not pass the lint")
        return 2
    rows = plan["rows"]
    legs = [s for s in PAIRS if not only or s in only]
    todo = []
    for sym in legs:
        names = [r["name"] for r in rows if r["sym"] == sym]
        miss = [n for n in names if env.path_of(sym, n) is None]
        if miss:
            todo.append((sym, miss))
    env.out("[T-616 s1m] run: %d jobs in the plan, %d legs with missing cards: %s; workers cap %d" % (len(rows), len(todo), "; ".join("%s %d" % (s, len(m)) for s, m in todo) or "none", workers))
    if dry or not todo:
        return 0
    rc = gates(env)
    if rc:
        return rc
    bad = []
    for sym, miss in todo:
        ok, gb = memory_gate(env, wait_hours)
        if not ok:
            env.out("[T-616 s1m] REFUSED: MemAvailable %s GB is under the %.0f GB a start needs; leg %s not started (a second --run resumes by key)" % (_f(gb, "%.1f"), MIN_AVAIL_GB, sym))
            return 3
        env.out("[T-616 s1m] leg %s starts (%d jobs) with MemAvailable %.1f GB" % (sym, len(miss), gb))
        jobs = jobs_of_leg(sym, rows, draws, names=set(miss))
        t0 = env.clock()
        try:
            rc_leg = run_one_job(env, sym, jobs, workers)
        except Exception as e:                                               # noqa: BLE001 - a lost channel saves the finished cards; the other legs still get their turn, a second --run resumes by key
            env.out("[T-616 s1m] leg %s: %s: %s" % (sym, type(e).__name__, str(e)[:300]))
            rc_leg = 3
        have = cards_present(sym, [r["name"] for r in rows if r["sym"] == sym], env.catalog)
        env.out("[T-616 s1m] leg %s: rc %s in %.0f s, cards now %d of %d" % (sym, rc_leg, env.clock() - t0, have, sum(1 for r in rows if r["sym"] == sym)))
        if rc_leg != 0:
            bad.append(sym)
    env.out("[T-616 s1m] run finished: %s" % ("all legs rc 0" if not bad else "legs with a refusal: " + ",".join(bad) + " (a second --run resumes them)"))
    return 0 if not bad else 2


def cmd_progress(log=say, rows=None, catalog: str = None) -> int:
    rows = rows if rows is not None else load_plan()["rows"]
    tot = 0
    for sym in PAIRS:
        names = [r["name"] for r in rows if r["sym"] == sym]
        n = cards_present(sym, names, catalog)
        tot += n
        log("[T-616 s1m] %s: %d of %d cards" % (sym, n, len(names)))
    log("[T-616 s1m] total %d of %d cards" % (tot, len(rows)))
    return 0


# ============================================================================== one card: facts, hang fields, the unit

def cycles_of(card: dict) -> list:
    from edge_columns import card_cycles
    return card_cycles(card)


def hang_fields(cycles: list) -> dict:
    """What the scorer needs from the cycle list: counts at 365 and 180 days, stuck days, and the list of the cycles of at least LONG_MIN days [open time, life in days, closed].  An open cycle's life is the engine's, aged to the tape end."""
    lifes = [(float(c.get("lifetime_hours") or 0.0) / 24.0, c) for c in cycles]
    return {"n_cyc": len(lifes), "n365": sum(1 for l, _c in lifes if l >= HANG_DAYS), "n180": sum(1 for l, _c in lifes if l >= STUCK_FROM), "stuck": sum(max(0.0, l - STUCK_FROM) for l, _c in lifes),
            "long": [[str(c.get("open_time") or "")[:19], l, 1 if c.get("closed") else 0] for l, c in lifes if l >= LONG_MIN],
            "first_open": min([str(c.get("open_time") or "")[:19] for c in cycles if c.get("open_time")] or [""]) or None}


def digest(c: dict) -> tuple:
    return (c.get("direction"), str(c.get("open_time"))[:23], str(c.get("close_time"))[:23] if c.get("close_time") else None, round(float(c.get("profit") or 0.0), 4))


def tape_sha(s) -> str:
    """The sha256 of the tape FILE behind a card's tick_cache_sha256: the bare digest of an exact-window run, or the middle of the covering-window form 'covering:<sha>:<date_from>..<date_to>' that a run on a sub-window of a larger file records."""
    t = str(s or "")
    if t.startswith("covering:"):
        parts = t.split(":")
        return parts[1] if len(parts) >= 2 else ""
    return t


def card_facts(card) -> dict:
    """What the judge reads from a card: fingerprint, core, tape identity, window, timing, curves, the end instants of the open cycles, the cycle digests."""
    card = card or {}
    pl = card.get("payload") or {}
    cyc = cycles_of(card) if card else []
    prov = pl.get("provenance") or {}
    hc = (pl.get("hourly_curves") or {})
    ep = ((hc.get("long") or {}).get("hour_epoch")) or ((hc.get("short") or {}).get("hour_epoch")) or []
    ends = []
    for c in cyc:
        if not c.get("closed") and c.get("open_time") and c.get("lifetime_hours") is not None:
            o = epoch_of(c["open_time"])
            if o is not None:
                ends.append(o + float(c["lifetime_hours"]) * 3600.0)
    return {"fp": card.get("input_fp"), "core": str(prov.get("core_sha256") or ""), "captured_at": prov.get("captured_at"), "engine": prov.get("engine"), "window": [str(x)[:10] for x in (card.get("window") or [])],
            "date_to": str(pl.get("date_to") or "")[:10], "date_from": str(pl.get("date_from") or "")[:10], "tick_count": pl.get("tick_count"), "tick_sha": pl.get("tick_cache_sha256"), "tape": tape_sha(pl.get("tick_cache_sha256")), "pad": pl.get("spread_pad_pips"),
            "flags": list(card.get("worker_flags") or []), "stopped_out": bool((((pl.get("stop_out") or {}).get("outcome")) or {}).get("stopped_out")), "total_s": pl.get("total_seconds"), "peak_mb": pl.get("peak_memory_mb"),
            "n_cycles": len(cyc), "digests": [digest(c) for c in cyc], "first_open": min([str(c.get("open_time"))[:19] for c in cyc if c.get("open_time")] or [""]) or None,
            "min_open": min([str(c.get("open_time"))[:19] for c in cyc if c.get("open_time")] or [""]) or None,
            "first_hour": ep[0] if ep else None, "last_hour": ep[-1] if ep else None, "open_ends": ends, "n_open": len(ends)}


def money_restart(card: dict):
    return S2.card_money(card, WINDOW)


def money_old(card: dict):
    return S2.card_money(card, OLD_WINDOW)


def unit_of_restart(card: dict, sym: str, name: str, cfg: dict, judge=None, money_fn=None) -> dict:
    """The unit of a restart card: the S2 unit (passport verdict with the config injected, money over the RESTART window, stop-out, machine numbers; window_ok against the restart window) plus the hang fields."""
    u = S2.unit_of_card(card, sym, name, cfg, judge, money_fn or money_restart, WINDOW)
    u.update(hang_fields(cycles_of(card)))
    return u


def unit_of_old(card: dict, sym: str, name: str, cfg: dict) -> dict:
    """The unit of a 2022-start card: the hang fields only (no passport, no money)."""
    cw = card.get("window") or []
    u = {"sym": sym, "name": name, "window_ok": [str(x)[:10] for x in cw] == list(OLD_WINDOW), "core8": str(((card.get("payload") or {}).get("provenance") or {}).get("core_sha256") or "")[:8]}
    u.update(hang_fields(cycles_of(card)))
    return u


def extractor_fp(old: bool = False) -> str:
    """md5 of the source of the extraction (this module's unit builders and the S2 extractor) and of the window: a cached unit is only as good as the code that wrote it."""
    try:
        src = "".join(inspect.getsource(f) for f in ((unit_of_old, hang_fields) if old else (unit_of_restart, hang_fields, money_restart)))
    except (OSError, TypeError):
        src = "nosource"
    base = "" if old else S2.extractor_fp()
    return hashlib.md5((src + base + repr((SCHEMA, WINDOW, OLD_WINDOW, LONG_MIN))).encode("utf-8")).hexdigest()[:12]


def load_unit(path: str, sym: str, name: str, cfg: dict, old: bool = False, cache_dir: str = None, reader=None, fp=None, unit_fn=None):
    """The unit of one card from its cache (valid while the card's size and mtime, the extractor md5 and the config hash are unchanged), else computed and kept; None when the card cannot be read."""
    return S2.load_s2_unit(path, sym, name, cfg, cache_dir or (OLD_UNIT_DIR if old else UNIT_DIR), reader, fp or extractor_fp(old), unit_fn or (unit_of_old if old else unit_of_restart))


# ============================================================================== the judged mini-run: ONE pair, 3 candidates, ONE AT A TIME

PRED_NOTES = ["FOUND IN THE RUN, NOT PREDICTED: the restart card's tick_cache_sha256 is the composite 'covering:<sha of the covering file>:<window>', not the bare digest the prediction names; the digest inside it is the 2022-start card's (one tape file): the substance of the prediction held, its wording did not; the check reads the digest through the composite form.",
              "FOUND IN THE RUN, NOT PREDICTED: the restart card's hourly curves end at the window end (2026-07-14 23:00), the 2022-start card's at 2026-07-15 ~08:00: an exact-window file is run to its last tick, a covering-window view is cut at date_to; an input difference of about 8 hours at the END of the tape (the aging of open baskets and the end mark see it, a basket of 365 days does not).  ГРАНИЦА КОРПУСА on this path (no re-run on it cures it)."]

MINI_PRED = ("PREDICTION (in this script before the first farm job, written 10:56 24.10 by date): the 3 jobs (AUDCAD control, r1_band1 and r1_band3 of the S2 plan, run ONE AT A TIME, each started with MemAvailable of at least 70 GB) "
             "finish with a card each in run_catalog/T616_RESTART/AUDCAD, none of which existed before the call; every card carries a core_sha256 starting 41c36b9f and equal to the local core, a captured_at inside the call, engine "
             "remote-worker, the window 2023-06-01..2026-07-15 with no clamp, a tick_count between 0.60 and 0.90 of the 2022-start card's of the SAME candidate and the SAME tick_cache_sha256 (one tape file, a different start), "
             "the book pad in payload.spread_pad_pips, an input_fp equal to the one this script computes from the job's config and the restart window; its first cycle opens within 7 days of 2023-06-01 and no cycle opens before "
             "it, its hourly curves start within 2 days of 2023-06-01, all its open cycles are aged to ONE tape end; its cycle count differs from the 2022-start card's of the same candidate (the number that could only appear if the "
             "later start ran) and from the other two; the passport function returns a verdict (True or False, never None) with and without the injected config - and, because the AUDCAD monster (2023-01-26) lies before the start, "
             "has_monster FAILS and the literal passport is False for all three while the other five hard criteria hold for at least two of the three; the money extraction over the restart window equals t514.cell_metric to 1e-9 "
             "and closed + end mark = income; farm total_seconds at most 1.25 times the 2022-start card's and peak memory at most 1.25 times its; each job takes at most 12 minutes of wall clock.")


def judge_birth(card: dict, cfg: dict, sym: str, t_start: float, local_core_: str, fp_of, old_facts: dict, others_cycles=(), file_mtime=None) -> list:
    """The checks that a card was BORN in the call from this config on the RESTART window and is the same tape as the 2022-start card of the same candidate: [(name, ok, detail)]."""
    f = card_facts(card)
    checks = []
    checks.append(("core_sha256 starts with %s" % EXPECT_CORE, f["core"][:8] == EXPECT_CORE, f["core"][:8] or "none"))
    checks.append(("core_sha256 equals the local core", bool(f["core"]) and f["core"] == local_core_, "%s / %s" % (f["core"][:8], local_core_[:8])))
    cap = S2.parse_utc(f["captured_at"])
    checks.append(("captured_at inside the call", cap is not None and cap >= t_start - BORN_SLACK_S, "%s s after the start" % ("n/a" if cap is None else "%.0f" % (cap - t_start))))
    if file_mtime is not None:
        checks.append(("the card file was written after the call started", file_mtime >= t_start - 2.0, "%.0f s after the start" % (file_mtime - t_start)))
    checks.append(("engine is the farm worker", f["engine"] == "remote-worker", str(f["engine"])))
    checks.append(("the requested restart window, no clamp", f["window"] == [WINDOW[0], WINDOW[1]] and f["date_to"] == WINDOW[1] and f["date_from"] == WINDOW[0], "%s / %s..%s" % (f["window"], f["date_from"], f["date_to"])))
    o_ticks = old_facts.get("tick_count")
    n_ticks = f["tick_count"] or 0
    ratio = (n_ticks / float(o_ticks)) if o_ticks else None
    checks.append(("tick_count is %.2f..%.2f of the 2022-start card's and above 50 million" % TICK_BAND, ratio is not None and TICK_BAND[0] <= ratio <= TICK_BAND[1] and n_ticks > S2.MIN_TICKS,
                   "%s against %s ticks (ratio %s)" % (n_ticks, o_ticks, _f(ratio, "%.3f"))))
    checks.append(("the SAME tape file as the 2022-start card (tick_cache_sha256, read through its covering-window form; one tape file, a different start)", bool(f["tape"]) and f["tape"] == old_facts.get("tape"), "%s (%s) / %s (%s)" % (f["tape"][:12], str(f["tick_sha"])[:9], str(old_facts.get("tape"))[:12], str(old_facts.get("tick_sha"))[:9])))
    checks.append(("the book pad is in payload.spread_pad_pips", f["pad"] == cfg.get("spread_pad_pips") and bool(cfg.get("spread_pad_pips")), "%s against the config's %s" % (f["pad"], cfg.get("spread_pad_pips"))))
    want_fp = fp_of(f["window"][1] if len(f["window"]) == 2 else WINDOW[1])
    checks.append(("input_fp equals the script's fingerprint of the job", bool(f["fp"]) and f["fp"] == want_fp, "%s / %s" % (str(f["fp"])[:10], str(want_fp)[:10])))
    checks.append(("the card has cycles", f["n_cycles"] > 0, "%d cycles" % f["n_cycles"]))
    mo = f["min_open"]
    start_ok = mo is not None and mo >= WINDOW[0] and (epoch_of(mo) - epoch_of(WINDOW[0])) <= START_SLACK_DAYS * 86400
    checks.append(("no cycle opens before the restart date and the first opens within %d days of it" % START_SLACK_DAYS, start_ok, "first open %s" % mo))
    w0 = epoch_of(WINDOW[0])
    fh = f["first_hour"]
    checks.append(("the hourly curves start within %d days of the restart date" % CURVE_SLACK_DAYS, fh is not None and 0 <= fh - w0 <= CURVE_SLACK_DAYS * 86400, "first hour %s s after the restart date" % ("n/a" if fh is None else "%.0f" % (fh - w0))))
    lh = f["last_hour"]
    checks.append(("the hourly curves end within a day of the window end", lh is not None and abs(lh - epoch_of(WINDOW[1])) <= 86400, "last hour %s s from the window end" % ("n/a" if lh is None else "%.0f" % (lh - epoch_of(WINDOW[1])))))
    if f["open_ends"]:
        spread = (max(f["open_ends"]) - min(f["open_ends"])) / 3600.0
        w1 = epoch_of(WINDOW[1])
        checks.append(("the open cycles are aged to ONE tape end (spread %.1f h at most) at the window end" % AGE_SPREAD_H, spread <= AGE_SPREAD_H and max(f["open_ends"]) >= w1 - 3 * 86400, "%d open cycles, spread %.2f h, latest end %.1f days from the window end" % (f["n_open"], spread, (max(f["open_ends"]) - w1) / 86400.0)))
    else:
        checks.append(("the open cycles are aged to ONE tape end at the window end", True, "no open cycle at the end"))
    checks.append(("the cycle count differs from the other mini cards", all(f["n_cycles"] != o for o in others_cycles), "%d against %s" % (f["n_cycles"], list(others_cycles))))
    oc = old_facts.get("n_cycles")
    checks.append(("the cycle count differs from the 2022-start card's of the same candidate", oc is not None and f["n_cycles"] != oc, "%d against %s" % (f["n_cycles"], oc)))
    tot, otot = f["total_s"], old_facts.get("total_s")
    checks.append(("farm total_seconds at most %.2f times the 2022-start card's" % TIME_FACTOR, tot is not None and otot is not None and le(tot, TIME_FACTOR * otot), "%s against %s s" % (tot, otot)))
    pk, opk = f["peak_mb"], old_facts.get("peak_mb")
    checks.append(("peak memory at most %.2f times the 2022-start card's" % MEM_FACTOR, pk is not None and opk is not None and le(pk, MEM_FACTOR * opk), "%s against %s MB" % (pk, opk)))
    return checks


def converge_info(new_digests: list, old_digests: list) -> dict:
    """How far the restart path equals the 2022-start path: cycles identical to one of the old card's (direction, open, close, profit), the first such open, and the share among the cycles opened from CONVERGE_FROM on."""
    old = set(old_digests)
    same = [d for d in new_digests if d in old]
    late = [d for d in new_digests if d[1] >= CONVERGE_FROM]
    late_same = [d for d in late if d in old]
    return {"n_new": len(new_digests), "n_old": len(old_digests), "n_same": len(same), "first_same": min([d[1] for d in same] or [None]) if same else None, "n_late": len(late), "n_late_same": len(late_same)}


def judge_numbers(card: dict, sym: str, name: str, cfg: dict, judge=None, money_fn=None, cell_fn=None) -> list:
    """The passport and the money of a mini card over the RESTART window (t613_stage2.judge_card_numbers), plus the expected has_monster failure and the five other hard criteria."""
    out = S2.judge_card_numbers(card, sym, name, cfg, judge, money_fn or money_restart, cell_fn or cell_restart)
    return out


def cell_restart(card: dict):
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    doc = T8._doc_of_card(card, "")
    if doc is None:
        return None
    return K.cell_metric(doc, T8._ep(WINDOW[0]), T8._ep(WINDOW[1]))


def passport_split(pv: dict) -> dict:
    """The literal passport and the passport on the other hard criteria, from a passport_verdict dict (the criteria map is {name: ok})."""
    crit = pv.get("crit") or {}
    hard = tuple(_hard_criteria())
    rest = [k for k in hard if k != "has_monster"]
    nm = None if (not crit or any(k not in crit for k in rest)) else all(crit[k] for k in rest)
    return {"literal": pv.get("passed"), "monster_ok": crit.get("has_monster"), "other_ok": nm, "failed_other": [k for k in rest if k in crit and not crit[k]]}


def _hard_criteria():
    try:
        import champion_judge as cj
        return cj.POLICY[PROFILE]["HARD"]
    except Exception:                                                         # noqa: BLE001 - the list of the policy of 24.10; the self-test pins it against the judge
        return ("window_days", "has_monster", "both_legs", "no_dead_side", "finite_deposit", "validator_clean")


def mini_results(picked: list, jobs: dict, cards: dict, olds: dict, starts: dict, local_core_: str, fp_for, judge=None, money_fn=None, cell_fn=None) -> list:
    """The judged result of each picked candidate.  cards / olds = {name: (card or None, file mtime or None)}; starts = {name: start epoch}; fp_for(cfg, date_to) = the fingerprint this script computes for the job."""
    counts = dict((n, len(cycles_of(c[0])) if c[0] else None) for n, c in cards.items())
    results = []
    for tag, r in picked:
        name = r["name"]
        card, mt = cards[name]
        old, _omt = olds.get(name, (None, None))
        cfg = jobs[name]
        head = {"tag": tag, "pair": r["sym"], "stratum": r["stratum"], "name": name, "S": r["S"]}
        if card is None:
            results.append(dict(head, ok=False, checks=[("the card exists", False, "missing")], info=[]))
            continue
        if old is None:
            results.append(dict(head, ok=False, checks=[("the 2022-start card of the same candidate exists (%s)" % rel(OLD_CATALOG), False, "missing")], info=[]))
            continue
        of = card_facts(old)
        chk = judge_birth(card, cfg, r["sym"], starts[name], local_core_, lambda dt_, cfg=cfg: fp_for(cfg, dt_), of, [v for k, v in counts.items() if k != name and v is not None], mt)
        chk += judge_numbers(card, r["sym"], name, cfg, judge, money_fn, cell_fn)
        pv = S2.passport_verdict(card, r["sym"], name, cfg, judge, True)
        ps = passport_split(pv)
        chk.append(("the literal passport is False (the AUDCAD monster lies before the restart date: has_monster fails by construction)" if r["sym"] == "AUDCAD" else "the literal passport has a verdict",
                    (ps["literal"] is False and ps["monster_ok"] is False) if r["sym"] == "AUDCAD" else ps["literal"] is not None,
                    "passed=%s has_monster ok=%s; the other five hard criteria ok=%s failed %s" % (ps["literal"], ps["monster_ok"], ps["other_ok"], ps["failed_other"])))
        f = card_facts(card)
        hf, ho = hang_fields(cycles_of(card)), hang_fields(cycles_of(old))
        n_from = sum(1 for o, l, _c in ho["long"] if l >= HANG_DAYS and o[:10] >= WINDOW[0])
        cv = converge_info(f["digests"], of["digests"])
        info = ["baskets of 365 days or more: restart %d, the 2022-start card %d (of them opened on or after %s: %d); stuck days: restart %.0f, 2022-start %.0f; cycles %d against %d; stopped out: restart %s, 2022-start %s" % (
                    hf["n365"], ho["n365"], WINDOW[0], n_from, hf["stuck"], ho["stuck"], f["n_cycles"], of["n_cycles"], "yes" if f["stopped_out"] else "no", "yes" if of["stopped_out"] else "no"),
                "convergence onto the 2022-start path: %d of %d restart cycles equal a cycle of the old card (first one opened %s); from %s on %d of %d" % (cv["n_same"], cv["n_new"], cv["first_same"], CONVERGE_FROM, cv["n_late_same"], cv["n_late"])]
        m_new, m_old = (money_fn or money_restart)(card), money_old(old) if money_fn is None else None
        info.append("money, restart window:   %s" % money_line(m_new))
        if m_old is not None:
            info.append("money, 2022-start window: %s" % money_line(m_old))
        results.append(dict(head, ok=all(ok for _n, ok, _d in chk), checks=chk, info=info))
    return results


def money_line(m) -> str:
    if not m:
        return "no hourly curves"
    return "closed profit %.0f, end mark %.0f, floor %.0f, yearly ratio %s, trades %s" % (m["closed"], m["endmark"], m["floor"], _f(m["yearly"], "%.4f"), m["trades"])


def mini_gate(results: list, picked: list) -> bool:
    return len(results) == len(picked) and all(r["ok"] for r in results)


def render_mini(results: list, info: dict) -> str:
    L = ["T-616 S1m: THE JUDGED MINI-RUN (%s, %d candidates, one at a time, each started with MemAvailable of at least %.0f GB) of the RESTART on OUR tape, window %s..%s" % (info["pair"], len(results), MIN_AVAIL_GB, WINDOW[0], WINDOW[1]),
         "%s: written %s (by date) by `python -X utf8 scripts/t616_restart.py --mini`; script md5 %s, run path %s, plan sha256 %s; catalog %s (new), the 2022-start cards %s; call started %s UTC, wall %.1f min in all; local core %s; "
         "passport champion_judge.judge_card profile %s (%s); farm code tree digest %s." % (PROV, info["when"], info["md5"], info["run_path_fp"], info["plan_sha"], rel(CATALOG), rel(OLD_CATALOG), info["started"], info["wall_min"], info["core"][:8], PROFILE, info["judge_version"], info["tree"]),
         "", MINI_PRED, "", "Pre-state: %s" % info["pre"], ""]
    for r in results:
        L.append("%s %s %s %s (S %.2f): %s" % (r["tag"], r["pair"], r["stratum"], r["name"], r["S"], "ALL CHECKS HOLD" if r["ok"] else "FAILED: " + "; ".join(n for n, ok, _d in r["checks"] if not ok)))
        L.append("      MemAvailable at the start: %s; wall %s min" % (_f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation"), _f(info["wall"].get(r["tag"]), "%.1f", "n/a")))
        for n, ok, d in r["checks"]:
            L.append("      %s %s: %s" % ("ok  " if ok else "FAIL", n, d))
        for x in r.get("info") or []:
            L.append("      info: " + x)
    walls = [w for w in info["wall"].values() if w is not None]
    L += ["", "NOTES (found in the run; the prediction above is left as it was written):"] + ["  " + x for x in PRED_NOTES]
    L += ["", "WALL TIME per job: %s against the prediction of at most %d minutes each: %s" % (", ".join("%s %.1f" % (t, w) for t, w in sorted(info["wall"].items()) if w is not None) or "n/a", int(MINI_WALL_MIN),
                                                                                              "HIT" if walls and all(w <= MINI_WALL_MIN for w in walls) else "MISS"),
          "MINI-RUN VERDICT: %s" % ("OK - %d of %d candidates pass every check; --run may start on this run path" % (sum(1 for r in results if r["ok"]), len(results)) if info["ok"] else "NOT OK - see the failed checks; --run is refused")]
    return "\n".join(L) + "\n"


def read_state(env: Env) -> dict:
    return read_json_or_none(env.state_path) or {}


def cmd_mini(dry: bool = False, judge_only: bool = False, wait_hours: float = MINI_WAIT_H, env: Env = None) -> int:
    env = env or Env()
    plan = env.load_plan(env.plan_path)
    draws = env.draws()
    rep = env.lint(plan, draws)
    rows = plan["rows"]
    psha = plan_sha(env.plan_path)
    picked = S2.pick_mini(rows, MINI_PAIR, MINI_PICK)
    names = [r["name"] for _t, r in picked]
    env.out("[T-616 s1m] mini-run: %s %s, lint %d problems, plan sha256 %s" % (MINI_PAIR, ", ".join("%s=%s(%s)" % (t, r["name"], r["stratum"]) for t, r in picked), len(rep["problems"]), psha))
    for p in rep["problems"][:20]:
        env.out("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    jobs = jobs_of_leg(MINI_PAIR, rows, draws, names=set(names))
    if dry:
        for t, r in picked:
            env.out("  %s %s %s S %.2f patch %s" % (t, r["name"], r["stratum"], r["S"], json.dumps(r["patch"], sort_keys=True)[:200]))
        return 0
    st = read_state(env)
    tags = dict(st.get("tags") or {}) if st.get("plan") == psha else {}
    rpf = run_path_fp()

    def save(ok=False):
        write_json(env.state_path, {"plan": psha, "ok": ok, "when": time.strftime("%d.%m.%Y %H:%M"), "run_path_fp": rpf, "tags": tags, "pair": MINI_PAIR, "names": names})
    if judge_only:
        if not all(tags.get(t, {}).get("started_epoch") for t, _r in picked):
            env.out("[T-616 s1m] --judge-only: no recorded start of a mini-run of these cards")
            return 2
    else:
        rc = gates(env)
        if rc:
            return rc
        for tag, r in picked:
            name = r["name"]
            have = env.path_of(MINI_PAIR, name)
            rec = tags.get(tag) or {}
            if have and rec.get("name") == name and rec.get("started_epoch") and os.path.getmtime(have) >= rec["started_epoch"] - 2.0:
                env.out("[T-616 s1m] %s (%s): the card is already written after the recorded start, not started again" % (tag, name))
                continue
            if have:
                env.out("[T-616 s1m] REFUSED: the card of %s %s already exists without a recorded start of this mini-run: its birth cannot be shown (move it aside; nothing is deleted here)" % (tag, name))
                return 2
            ok, gb = memory_gate(env, wait_hours)
            if not ok:
                env.out("[T-616 s1m] %s not started: MemAvailable %s GB is under the %.0f GB a start needs" % (tag, _f(gb, "%.1f"), MIN_AVAIL_GB))
                save()
                return 3
            t0 = env.clock()
            tags[tag] = {"name": name, "started_epoch": t0, "mem_gb": gb}
            save()
            env.out("[T-616 s1m] %s starts (%s %s) with MemAvailable %.1f GB" % (tag, MINI_PAIR, name, gb))
            rc_job = run_one_job(env, MINI_PAIR, {name: jobs[name]}, 1)
            tags[tag].update(wall_min=(env.clock() - t0) / 60.0, rc=rc_job)
            save()
            if rc_job != 0:
                env.out("[T-616 s1m] the mini job %s FAILED (rc %s)" % (tag, rc_job))
                return 2
    cards, olds = {}, {}
    for _t, r in picked:
        p = env.path_of(MINI_PAIR, r["name"])
        cards[r["name"]] = (env.read_card(p), os.path.getmtime(p)) if p else (None, None)
        po = env.path_of(MINI_PAIR, r["name"], old=True)
        olds[r["name"]] = (env.read_card(po), os.path.getmtime(po)) if po else (None, None)
    core = env.local_core()
    starts = dict((r["name"], float((tags.get(t) or {}).get("started_epoch") or 0.0)) for t, r in picked)
    results = mini_results(picked, jobs, cards, olds, starts, core, env.fp_for, env.judge, env.money_fn, env.cell_fn)
    ok = mini_gate(results, picked)
    first = min([s for s in starts.values() if s] or [env.clock()])
    wall = dict((t, (tags.get(t) or {}).get("wall_min")) for t, _r in picked)
    try:
        import champion_judge as cj
        jv = cj.JUDGE_VERSION
    except Exception:                                                         # noqa: BLE001 - a header field
        jv = "?"
    try:
        tree = (env.tree_digest or (lambda: T14.tree_digest(T14.local_code_hashes())[:12]))()
    except Exception as e:                                                    # noqa: BLE001 - the digest is a header field, not a verdict
        tree = "unreadable (%s)" % type(e).__name__
    info = {"pair": MINI_PAIR, "when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "run_path_fp": rpf, "plan_sha": psha, "started": time.strftime("%H:%M:%S", time.gmtime(first)),
            "wall_min": sum(w for w in wall.values() if w) if any(wall.values()) else 0.0, "core": core, "judge_version": jv, "tree": tree, "ok": ok,
            "pre": "none of the %d mini cards existed before the call (recorded starts: %s)" % (len(names), ", ".join("%s %s" % (t, time.strftime("%H:%M:%S", time.gmtime(float(v["started_epoch"])))) for t, v in sorted(tags.items()) if v.get("started_epoch"))),
            "mem": dict((t, (tags.get(t) or {}).get("mem_gb")) for t, _r in picked), "wall": wall}
    text = render_mini(results, info)
    with io.open(env.mini_report, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    save(ok)
    print(text)
    return 0 if ok else 1


# ============================================================================== the scorer: pure functions over the candidate table

def is_r1(c) -> bool:
    return c["stratum"] in BAND_LABELS


def count_long(c: dict, min_days: float = HANG_DAYS, field: str = "long", start: str = None, end: str = None, skip_half: str = None) -> int:
    """Baskets of at least min_days (>= LONG_MIN) in the cycle list `field` of a candidate; start / end = open-date bounds 'YYYY-MM-DD' (start inclusive, end exclusive); skip_half = a half-year label of the open to leave out."""
    if min_days < LONG_MIN:
        raise ValueError("the long list holds cycles of at least %s days" % LONG_MIN)
    n = 0
    for o, life, _cl in c.get(field) or []:
        if life < min_days:
            continue
        if start is not None and o[:10] < start:
            continue
        if end is not None and o[:10] >= end:
            continue
        if skip_half is not None and half_label(o) == skip_half:
            continue
        n += 1
    return n


def key_n365(c):
    return c["n365"] if c.get("have") and c.get("n365") is not None else None


def key_old_n365(c):
    return c["o_n365"] if c.get("have_old") and c.get("o_n365") is not None else None


def key_old_from_restart(c):
    return count_long(c, HANG_DAYS, "o_long", start=WINDOW[0]) if c.get("have_old") else None


def key_without_first(days: int = 183):
    cut = time.strftime("%Y-%m-%d", time.gmtime(epoch_of(WINDOW[0]) + days * 86400))

    def key(c):
        return count_long(c, HANG_DAYS, "long", start=cut) if c.get("have") else None
    return key


def key_without_half(half: str):
    def key(c):
        return count_long(c, HANG_DAYS, "long", skip_half=half) if c.get("have") else None
    return key


def cells_of(cands: list, key) -> list:
    """[(sym, n_r1, mean_r1, n_ct, mean_ct, sum_r1, sum_ct)] for the pairs where BOTH groups have at least one candidate with a value, in PAIRS order."""
    groups = {}
    for c in cands:
        v = key(c)
        if v is None:
            continue
        g = groups.setdefault(c["sym"], ([], []))
        (g[0] if is_r1(c) else g[1]).append(v)
    out = []
    for s in PAIRS:
        a, b = groups.get(s, ([], []))
        if a and b:
            out.append((s, len(a), sum(a) / float(len(a)), len(b), sum(b) / float(len(b)), sum(a), sum(b)))
    return out


def rr_of_cells(cells: list):
    """The red team's ratio: sum of R1 means over sum of control means; None when both sums are zero (undefined), math.inf when only the control sum is zero."""
    a = sum(c[2] for c in cells)
    b = sum(c[4] for c in cells)
    if b > 0:
        return a / b
    return math.inf if a > 0 else None


def rr_of(cands: list, key):
    return rr_of_cells(cells_of(cands, key))


def signs(cells: list) -> dict:
    """Pairs where the R1 mean is lower / higher / equal (to 1e-9) than the controls'."""
    lt = [c[0] for c in cells if c[2] < c[4] - EPS]
    gt = [c[0] for c in cells if c[2] > c[4] + EPS]
    eq = [c[0] for c in cells if abs(c[2] - c[4]) <= EPS]
    return {"lt": lt, "gt": gt, "eq": eq, "n": len(cells)}


def holds_35a(rr) -> bool:
    return rr is not None and (rr != math.inf) and le(rr, P35_RR)


def perm_p(cands: list, key, n_perm: int = PERM_N, seed: int = PERM_SEED):
    """One-sided within-pair label permutation P that the ratio is as low as observed: (1 + permutations at or below) / (n_perm + 1); the labels R1 / control are exchangeable inside a pair.  None when the ratio is undefined."""
    obs = rr_of(cands, key)
    if obs is None or obs == math.inf:
        return None
    rng = np.random.default_rng(seed)
    groups = {}
    for c in cands:
        v = key(c)
        if v is None:
            continue
        g = groups.setdefault(c["sym"], ([], []))
        (g[0] if is_r1(c) else g[1]).append(v)
    per = []
    for s in PAIRS:
        a, b = groups.get(s, ([], []))
        if a and b:
            per.append((np.array(a + b, dtype=float), len(a)))
    if not per:
        return None
    num = np.zeros(n_perm)
    den = np.zeros(n_perm)
    for vals, n1 in per:
        order = rng.random((n_perm, len(vals))).argsort(axis=1)
        r1 = vals[order[:, :n1]].sum(axis=1) / n1
        ct = (vals.sum() - vals[order[:, :n1]].sum(axis=1)) / (len(vals) - n1)
        num += r1
        den += ct
    ok = den > 0
    rr = np.where(ok, num / np.where(ok, den, 1.0), np.inf)        # a permutation without a control basket has R1 baskets (the total is not zero): an infinite ratio, never at or below the observed one
    hits = int(np.sum(rr <= obs + EPS))
    return (1.0 + hits) / (n_perm + 1.0)


def lopo(cands: list, key) -> list:
    """[(sym, rr, signs, hit35a)] with each pair left out in turn."""
    out = []
    for s in PAIRS:
        rest = [c for c in cands if c["sym"] != s]
        cells = cells_of(rest, key)
        rr = rr_of_cells(cells)
        out.append((s, rr, signs(cells), holds_35a(rr)))
    return out


def segment_blocks(cands: list, key_field: str = "long", min_days: float = HANG_DAYS) -> list:
    """The net reduction by (pair, half-year of the OPEN): [(sym, half, r1_count, expected_at_control_rate, ctrl_count, excess)] with excess = expected - observed R1 count, expected = n_r1 x (control count / n_controls).
    The excesses of a pair add up to n_r1 x (control mean - R1 mean), so all of them add up to the net reduction of baskets; positive = fewer R1 baskets than the controls' rate."""
    out = []
    for s in PAIRS:
        r1 = [c for c in cands if c["sym"] == s and is_r1(c) and c.get("have" if key_field == "long" else "have_old")]
        ct = [c for c in cands if c["sym"] == s and c["stratum"] == "control" and c.get("have" if key_field == "long" else "have_old")]
        if not r1 or not ct:
            continue
        halves = set()
        for c in r1 + ct:
            for o, life, _cl in c.get(key_field) or []:
                if life >= min_days:
                    halves.add(half_label(o))
        for h in sorted(halves):
            rc = sum(count_long(c, min_days, key_field, start=None) - count_long(c, min_days, key_field, skip_half=h) for c in r1)
            cc = sum(count_long(c, min_days, key_field, start=None) - count_long(c, min_days, key_field, skip_half=h) for c in ct)
            exp = len(r1) * cc / float(len(ct))
            out.append((s, h, rc, exp, cc, exp - rc))
    return out


def segment_summary(blocks: list) -> dict:
    """Totals of the blocks: the net reduction, by half-year pooled over the pairs, the share of the positive blocks, the top-k shares."""
    total = sum(b[5] for b in blocks)
    by_half = {}
    for s, h, rc, exp, cc, ex in blocks:
        a = by_half.setdefault(h, [0, 0.0, 0, 0.0])
        a[0] += rc
        a[1] += exp
        a[2] += cc
        a[3] += ex
    pos = sorted((b for b in blocks if b[5] > 0), key=lambda b: -b[5])
    topk = dict((k, (sum(b[5] for b in pos[:k]) / total) if total > EPS else None) for k in (1, 2, 3, 5, 8, 12))
    return {"total": total, "by_half": by_half, "pos": pos, "topk": topk, "pos_sum": sum(b[5] for b in pos)}


def share_text(x) -> str:
    return "n/a" if x is None else "%.0f%%" % (100.0 * x)


# ---- the candidate table

def candidates_table(rows: list, units: dict, olds: dict) -> list:
    """One row per plan candidate: the restart unit's passport, money and hang fields (have False when the card is missing) and the 2022-start card's hang fields (o_*, have_old)."""
    out = []
    for r in rows:
        u = units.get((r["sym"], r["name"]))
        o = olds.get((r["sym"], r["name"]))
        c = {"sym": r["sym"], "name": r["name"], "stratum": r["stratum"], "have": u is not None, "have_old": o is not None, "passed": None, "passed_nm": None, "hard_fail": [], "stopped": None,
             "n365": None, "n180": None, "stuck": None, "n_cyc": None, "long": [], "o_n365": None, "o_n180": None, "o_stuck": None, "o_long": [], "window_ok": None}
        if u is not None:
            ps = passport_split({"passed": u.get("passed"), "crit": u.get("crit") or {}})
            c.update({"passed": u.get("passed"), "passed_nm": ps["other_ok"], "hard_fail": u.get("hard_fail") or [], "stopped": u.get("stopped"), "n365": u.get("n365"), "n180": u.get("n180"), "stuck": u.get("stuck"),
                      "n_cyc": u.get("n_cyc"), "long": u.get("long") or [], "window_ok": u.get("window_ok"), "core8": u.get("core8"), "error": u.get("error")})
            for k in ("income", "closed", "endmark", "floor", "yearly", "trades"):
                c[k] = u.get(k)
        else:
            for k in ("income", "closed", "endmark", "floor", "yearly", "trades"):
                c[k] = None
        if o is not None:
            c.update({"o_n365": o.get("n365"), "o_n180": o.get("n180"), "o_stuck": o.get("stuck"), "o_long": o.get("long") or []})
        out.append(c)
    return out


# ---- the item (35)

def item35(cands: list, missing: int, n_boot: int, n_perm: int = PERM_N) -> dict:
    present = [c for c in cands if c.get("have")]
    cells = cells_of(present, key_n365)
    rr = rr_of_cells(cells)
    sg = signs(cells)
    sum_r1 = sum(c[5] for c in cells)
    sum_ct = sum(c[6] for c in cells)
    hit_a = None if rr is None else holds_35a(rr)
    hit_b = None if not cells else len(sg["lt"]) >= P35_PAIRS
    lo, hi, nv = S2.boot_interval(present, lambda cs: rr_of(cs, key_n365), lambda c: (c["sym"], is_r1(c)), n_boot, BOOT_SEED)
    pval = perm_p(present, key_n365, n_perm) if rr is not None else None
    thin = sum_ct < THIN_BASKETS
    va = "R1 over controls %s (bar %.2f): the sum over %d pairs of the R1 mean %.3f over the sum of the control mean %.3f; baskets of 365 days or more: R1 %d in %d candidates, controls %d in %d%s" % (
        S2.fr(rr, "%.3f"), P35_RR, len(cells), sum(c[2] for c in cells), sum(c[4] for c in cells), sum_r1, sum(c[1] for c in cells), sum_ct, sum(c[3] for c in cells),
        " - THIN: fewer than %d control baskets in all, the ratio is not stable" % THIN_BASKETS if thin else "")
    vb = "pairs where the R1 mean baskets per candidate is STRICTLY lower than the controls': %d of %d (bar %d); higher in %d, equal in %d; alternative reading (lower or equal): %d of %d" % (
        len(sg["lt"]), sg["n"], P35_PAIRS, len(sg["gt"]), len(sg["eq"]), len(sg["lt"]) + len(sg["eq"]), sg["n"])
    alts_a = ["bootstrap 95 percent of the ratio (candidates resampled inside pair and class): " + S2.band_text(lo, hi, nv, "%.3f"),
              "within-pair label permutation P (one-sided, ratio as low as observed, %d permutations, seed %d): %s" % (n_perm, PERM_SEED, "n/a" if pval is None else "%.4f" % pval)]
    lp = lopo(present, key_n365)
    alts_a.append("leave-one-pair-out ratio and its (35a) reading: " + "; ".join("without %s %s %s (lower in %d of %d)" % (s, fr(r, "%.3f"), "HIT" if h else "MISS", len(g["lt"]), g["n"]) for s, r, g, h in lp))
    flips = [s for s, _r, _g, h in lp if hit_a is not None and h != hit_a]
    alts_a.append("the (35a) verdict flips when one pair is left out: %s" % (", ".join(flips) if flips else "no pair does"))
    alts_b = ["per pair (R1 mean / controls mean baskets, candidates counted): " + "; ".join("%s %.3f/%.3f (%d/%d) %s" % (c[0], c[2], c[4], c[1], c[3], "lower" if c[0] in sg["lt"] else "higher" if c[0] in sg["gt"] else "equal") for c in cells)]
    alts_b.append("leave-one-pair-out count of lower pairs: " + "; ".join("without %s %d of %d" % (s, len(g["lt"]), g["n"]) for s, _r, g, _h in lp))
    return {"id": "35", "hit_a": hit_a, "hit_b": hit_b, "rr": rr, "signs": sg, "cells": cells, "va": va, "vb": vb, "alts_a": alts_a, "alts_b": alts_b, "incomplete": missing > 0, "thin": thin, "sum_ct": sum_ct, "sum_r1": sum_r1}


def word(h, incomplete: bool = False) -> str:
    return S2.word(h, incomplete)


def decision_lines(it: dict) -> list:
    a, b, inc = it["hit_a"], it["hit_b"], it["incomplete"]
    out = []
    if inc:
        out.append("(35): PENDING - cards are missing; the numbers so far would read (35a) %s, (35b) %s" % (word(a), word(b)))
    elif a is None:
        out.append("(35): NOT SCORABLE - no basket of 365 days or more in either group on the restart tape: the ratio does not exist; this run neither confirms nor withdraws the sentence about the current tape")
    elif a and b:
        out.append("(35) HIT in both halves -> the hang-lean on OUR tape survives a start 12 months later: it does not need the 2022 episodes; the sentence about the current tape stands, with the size of THIS table (%s)%s" % (S2.fr(it["rr"], "%.3f"), "; THIN: read it as a sign, not as a size" if it["thin"] else ""))
    else:
        missed = [n for n, h in (("(35a) the ratio", a), ("(35b) the sign in 5 of 7 pairs", b)) if not h]
        out.append("(35) MISS in %s -> as written in redteam_1024: the ours-tape hang-lean is read as a 2022-episode artifact and the sentence about the current tape is withdrawn%s" % (" and ".join(missed), "; the other half held" if len(missed) == 1 else ""))
    out.append("nothing here changes a champion or a live set; no search is designed by any outcome")
    return out


# ---- tables

def cells_line(label: str, cells: list, rr) -> str:
    sg = signs(cells)
    return "  %-62s RR %s, pairs lower/higher/equal %d/%d/%d" % (label, fr(rr, "%.3f"), len(sg["lt"]), len(sg["gt"]), len(sg["eq"]))


def contrast_lines(cands: list) -> list:
    """The 2022-start cards of the same candidates (reproduction of the red team's number), their deletion variant, the restart, and the variants of the restart that delete opens."""
    L = ["THE SAME STATISTIC ON THE SAME CANDIDATES, BY START (RR = sum of R1 means over sum of control means, baskets of 365 days or more; the red team's own number for the 2022 start is %.3f with %d / %d / %d pairs lower / higher / equal)" % (RT_REF[0], RT_REF[1], RT_REF[2], RT_REF[3])]
    rows = [("2022 start (run_catalog/T613_S2), all cycles", key_old_n365, [c for c in cands if c.get("have_old")]),
            ("2022 start, only baskets OPENED on or after %s (the DELETION variant)" % WINDOW[0], key_old_from_restart, [c for c in cands if c.get("have_old")]),
            ("RESTART %s (run_catalog/T616_RESTART), all cycles" % WINDOW[0], key_n365, [c for c in cands if c.get("have")])]
    for lab, k, cs in rows:
        cl = cells_of(cs, k)
        L.append(cells_line(lab, cl, rr_of_cells(cl)) + "; baskets R1 %d / controls %d" % (sum(c[5] for c in cl), sum(c[6] for c in cl)))
    old = rr_of([c for c in cands if c.get("have_old")], key_old_n365)
    L.append("  reproduction of the red team's %.3f: %s" % (RT_REF[0], "YES (to three decimals)" if old is not None and old != math.inf and abs(round(old, 3) - RT_REF[0]) < 5e-4 else "NO - the recount differs, the table above is the recount"))
    pr = [c for c in cands if c.get("have")]
    for lab, k in (("restart without the baskets opened in the first 183 days", key_without_first(183)),) + tuple(("restart without the baskets opened in %s" % h, key_without_half(h)) for h in halves_of(pr)):
        cl = cells_of(pr, k)
        L.append(cells_line(lab, cl, rr_of_cells(cl)) + "; baskets R1 %d / controls %d" % (sum(c[5] for c in cl), sum(c[6] for c in cl)))
    return L


def halves_of(cands: list, field: str = "long") -> list:
    return sorted({half_label(o) for c in cands for o, life, _cl in c.get(field) or [] if life >= HANG_DAYS})


def segment_lines(cands: list, field: str, title: str) -> list:
    blocks = segment_blocks(cands, field)
    sm = segment_summary(blocks)
    L = [title, "  %-8s %10s %14s %12s %18s %8s" % ("half", "R1 baskets", "R1 at ctrl rate", "ctrl baskets", "net reduction", "share")]
    for h in sorted(sm["by_half"]):
        rc, exp, cc, ex = sm["by_half"][h]
        L.append("  %-8s %10d %14.2f %12d %18.2f %8s" % (h, rc, exp, cc, ex, share_text(ex / sm["total"] if sm["total"] > EPS else None)))
    L.append("  %-8s %10d %14.2f %12d %18.2f" % ("all", sum(v[0] for v in sm["by_half"].values()), sum(v[1] for v in sm["by_half"].values()), sum(v[2] for v in sm["by_half"].values()), sm["total"]))
    L.append("  largest positive blocks (pair, half-year of the open): " + (", ".join("%s %s %.1f" % (b[0], b[1], b[5]) for b in sm["pos"][:8]) or "none"))
    L.append("  share of the net reduction carried by the largest k positive blocks: " + ", ".join("k=%d %s" % (k, share_text(v)) for k, v in sorted(sm["topk"].items())))
    return L


def pass_lines(cands: list, monster: str = None) -> list:
    k = [c for c in cands if c.get("have") and c.get("passed") is not None]
    L = ["PASSPORT lab-4y on the RESTART window (champion_judge.judge_card, config injected) - the LITERAL pass rate next to the pass rate on the five other hard criteria (has_monster left out)"]
    L.append("  tape monster dates (largest 60-day excursion, champion_judge.max_excursion_date) against the window start %s: %s" % (WINDOW[0], monster if monster is not None else monster_text()))
    L += S2.pass_tables(k)
    alt = [dict(c, passed=c.get("passed_nm")) for c in k]
    L += ["", "  the same on the five other hard criteria (window_days, both_legs, no_dead_side, finite_deposit, validator_clean)"]
    L += ["  " + x for x in S2.pass_tables([c for c in alt if c["passed"] is not None])[:12]]
    return L


def monster_text(fn=None) -> str:
    """The date of the tape's largest 60-day excursion per pair against the window start (fn(sym, span_days) -> date or None; the champion judge's own function by default)."""
    try:
        if fn is None:
            import champion_judge as cj
            fn = cj.max_excursion_date
        parts = []
        for s in PAIRS:
            d = fn(s, 60)
            parts.append("%s %s %s" % (s, d, "INSIDE" if d and d >= WINDOW[0] else "before"))
        return "; ".join(parts)
    except Exception as e:                                                    # noqa: BLE001 - a header field
        return "not computed (%s)" % type(e).__name__


CAVEATS = ["ГРАНИЦА КОРПУСА: the restart tape is the SAME price path as the 2022-start tape from %s on; it is not a fourth independent path, it removes the first year (and the 2022 monsters) and nothing else." % WINDOW[0],
           "ГРАНИЦА КОРПУСА: one restart date; a different date is another sample, not a replicate, and none is claimed.",
           "ГРАНИЦА КОРПУСА: a basket of 365 days or more cannot be OPENED after 2025-07-15 on a window ending 2026-07-15, so the last year of opens is structurally empty for this definition; the has_monster criterion of the literal passport fails by construction on the pairs whose tape monster lies before the start.",
           "DEBT: no MT5 Tester reconciliation of these cards - owner T-243; no restart / slippage model - owner T-155."]


def render_score(it: dict, cands: list, info: dict, verdict_fn=None) -> str:
    L = ["T-616 S1m: prediction (35) of redteam_1024 SCORED BY ITS OWN TEXT - the 252 candidates of S1a restarted at %s on OUR tape, with the paired tables, the segments and the passport" % WINDOW[0],
         "%s: written %s (by date) by `python -X utf8 scripts/t616_restart.py --score` from the restart cards %s/<SYM> (window %s..%s, core %s, passport champion_judge.judge_card profile %s judge %s, config injected), the 2022-start cards %s/<SYM> "
         "and the plan %s (sha256 %s); script md5 %s; bootstrap %d replicates (seed %d), permutation %d (seed %d); prediction: docs/tasks.yaml T-616 redteam_1024 (35), written before the run." % (
             PROV, info["when"], rel(CATALOG), WINDOW[0], WINDOW[1], info["cores"], PROFILE, info["judge"], rel(OLD_CATALOG), rel(PLAN_FILE), info["plan_sha"], info["md5"], info["n_boot"], BOOT_SEED, info["n_perm"], PERM_SEED),
         "",
         "DOCUMENTS: restart cards %d read, %d missing or unreadable, %d without a passport verdict; 2022-start cards %d read, %d missing; windows not equal to the requested one: %d; stopped out: %d" % (
             info["read"], info["missing"], info["unjudged"], info["old_read"], info["old_missing"], info["window_bad"], info["stopped"]),
         "An item whose cards are not all there is INCOMPLETE and keeps its numbers; one with no basket anywhere is NOT SCORABLE, never a MISS.  Readings fixed before any number are in the script's docstring.", ""]
    inc = it["incomplete"]
    L.append("(35a) %s: the ratio of baskets of 365 days or more, R1 over controls, stays at or below %.2f" % (word(it["hit_a"], inc), P35_RR))
    L.append("      " + it["va"])
    L += ["      " + a for a in it["alts_a"]]
    L.append("(35b) %s: the sign holds (R1 lower than controls) in at least %d of 7 pairs" % (word(it["hit_b"], inc), P35_PAIRS))
    L.append("      " + it["vb"])
    L += ["      " + a for a in it["alts_b"]]
    L += ["", "DECISION as written in redteam_1024:"] + ["  " + x for x in decision_lines(it)] + [""]
    L += contrast_lines(cands) + [""]
    L += segment_lines(cands, "long", "SEGMENTS OF THE RESTART: the net reduction of baskets of 365 days or more (R1 below the controls' rate) by the half-year of the OPEN, pooled over the pairs (restart window; the first half-year is June 2023 only)") + [""]
    L += segment_lines(cands, "o_long", "SEGMENTS OF THE 2022 START, the same candidates (the red team: 60 percent of the net reduction opened in 2022)") + [""]
    L += pass_lines(cands, info.get("monster")) + [""]
    pr = [c for c in cands if c.get("have")]
    L += S2.paired_money_table(pr, "R1 AGAINST THE CONTROLS OF THE SAME DRAW, ALL CANDIDATES (medians per pair on the restart window; paired by pair, decomposed, trades)", False, verdict_fn) + [""]
    L += S2.paired_money_table([dict(c, passed=c.get("passed")) for c in pr], "R1 AGAINST THE CONTROLS OF THE SAME DRAW, LITERAL PASSPORT PASSERS ONLY (medians per pair on the restart window; empty where has_monster fails by construction)", True, verdict_fn) + [""]
    L += S2.paired_money_table([dict(c, passed=c.get("passed_nm")) for c in pr], "R1 AGAINST THE CONTROLS OF THE SAME DRAW, PASSERS OF THE FIVE OTHER HARD CRITERIA (medians per pair on the restart window)", True, verdict_fn) + [""]
    L.append("CAVEATS (typed: a DEBT names the owning task, ГРАНИЦА КОРПУСА names a limit no run can cure)")
    L += ["  " + x for x in CAVEATS]
    L += info.get("tail", [])
    return "\n".join(L) + "\n"


# ---- loading

def load_all(log=say, rows=None, draws=None, finder=None, loader=None) -> dict:
    rows = rows if rows is not None else load_plan()["rows"]
    draws = draws if draws is not None else S2.load_draws()
    finder = finder or card_path
    loader = loader or load_unit
    units, olds, miss, miss_old, bad_window = {}, {}, 0, 0, 0
    for i, r in enumerate(rows):
        cfg = draws[r["sym"]]["padded"][r["name"]]
        if S2.cfg_sha(cfg) != r["cfg_sha"]:
            raise SystemExit("[T-616 s1m] %s %s: the draw file changed after the plan was written" % (r["sym"], r["name"]))
        p = finder(r["sym"], r["name"], CATALOG)
        u = loader(p, r["sym"], r["name"], cfg, False) if p else None
        if u is None:
            miss += 1
        else:
            units[(r["sym"], r["name"])] = u
            if not u.get("window_ok"):
                bad_window += 1
        po = finder(r["sym"], r["name"], OLD_CATALOG)
        o = loader(po, r["sym"], r["name"], cfg, True) if po else None
        if o is None:
            miss_old += 1
        else:
            olds[(r["sym"], r["name"])] = o
        if (i + 1) % 50 == 0:
            log("[T-616 s1m] %d of %d candidates read" % (i + 1, len(rows)))
    return {"rows": rows, "units": units, "olds": olds, "missing": miss, "old_missing": miss_old, "window_bad": bad_window}


def make_report(data: dict, n_boot: int, verdict_fn, meta: dict, n_perm: int = PERM_N) -> str:
    cands = candidates_table(data["rows"], data["units"], data["olds"])
    unjudged = sum(1 for c in cands if c["have"] and c["passed"] is None)
    it = item35(cands, data["missing"], n_boot, n_perm)
    units = list(data["units"].values())
    info = dict(meta, monster=meta.get("monster") or monster_text(), n_boot=n_boot, n_perm=n_perm, cores=",".join(sorted({u.get("core8") or "none" for u in units})) or "none", read=len(data["units"]), missing=data["missing"], unjudged=unjudged,
                old_read=len(data["olds"]), old_missing=data["old_missing"], window_bad=data["window_bad"], stopped=sum(1 for u in units if u.get("stopped")), tail=S2.throughput_lines(units))
    return render_score(it, cands, info, verdict_fn)


def cmd_score(write=None, n_boot: int = BOOT_N, log=say, data=None, n_perm: int = PERM_N, monster=None) -> int:
    import t514_lever_tournament as K
    import champion_judge as cj
    data = data if data is not None else load_all(log)
    meta = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "judge": cj.JUDGE_VERSION, "plan_sha": plan_sha(), "monster": monster}
    text = make_report(data, n_boot, K.verdict, meta, n_perm)
    path = SCORE_REPORT if (write is None or write is True) else write
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data)

def _syn_cycle(open_t, life_days, closed=True, direction=1, profit=5.0):
    return {"direction": direction, "levels": 3, "open_time": open_t, "close_time": ("2099-01-01T00:00:00" if closed else None), "lifetime_hours": life_days * 24.0, "profit": profit, "closed": closed}


def _syn_card(cycles, window=WINDOW, ticks=100_000_000, sha="TAPE1", core=EXPECT_CORE + "a" * 56, captured="2026-10-24T12:00:30+00:00", fp="FP1", total_s=300.0, peak=9000.0, pad=0.3,
              first_hour=None, last_hour=None, stopped=False, engine="remote-worker", date_from=None, date_to=None):
    w0 = epoch_of(window[0])
    return {"window": list(window), "worker_flags": ["--reference-deposit", "90000"], "input_fp": fp,
            "payload": {"cycles": cycles, "date_from": date_from or (window[0] + "T00:00:00"), "date_to": date_to or (window[1] + "T00:00:00"), "tick_count": ticks, "tick_cache_sha256": sha, "spread_pad_pips": pad,
                        "total_seconds": total_s, "peak_memory_mb": peak, "metrics": {}, "stop_out": {"outcome": {"stopped_out": stopped}},
                        "provenance": {"core_sha256": core, "captured_at": captured, "engine": engine},
                        "hourly_curves": {"long": {"hour_epoch": [first_hour if first_hour is not None else w0, last_hour if last_hour is not None else epoch_of(window[1]) + 8 * 3600]}}}}


def _cand(sym, name, stratum, n365=0, long_=None, o_n365=0, o_long=None, have=True, have_old=True, passed=None, passed_nm=None, closed=0.0, endmark=0.0, floor=1.0, yearly=0.1, trades=10):
    return {"sym": sym, "name": name, "stratum": stratum, "have": have, "have_old": have_old, "n365": n365 if have else None, "long": long_ if long_ is not None else [["2024-03-01T00:00:00", 400.0, 0]] * n365,
            "o_n365": o_n365 if have_old else None, "o_long": o_long if o_long is not None else [["2022-09-01T00:00:00", 500.0, 0]] * o_n365, "passed": passed, "passed_nm": passed_nm, "hard_fail": [], "stopped": False,
            "closed": closed, "endmark": endmark, "floor": floor, "yearly": yearly, "trades": trades, "income": closed + endmark}


def _world(r1=None, ct=None, pairs=PAIRS):
    """cands: for each pair a list of R1 counts (24 candidates by default) and control counts (12)."""
    out = []
    for s in pairs:
        a = (r1 or {}).get(s, [0] * 24)
        b = (ct or {}).get(s, [0] * 12)
        for i, n in enumerate(a):
            out.append(_cand(s, "r%d" % i, BAND_LABELS[i % 3], n))
        for i, n in enumerate(b):
            out.append(_cand(s, "c%d" % i, "control", n))
    return out


def _t_basics(check, near):
    check(PAIRS == ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY") and STRATA == ("control", "r1_band1", "r1_band2", "r1_band3") and N_CTRL == 12 and PER_BAND == 8, "design constants: 7 pairs, 12 controls and 3 bands of 8")
    check(OLD_WINDOW == ("2022-06-01", "2026-07-15") and WINDOW == ("2023-06-01", "2026-07-15") and days_between(*WINDOW) == 1140 and days_between(*OLD_WINDOW) == 1505, "windows: the S2 window and the restart window (1140 days)")
    check(HANG_DAYS == 365.0 and STUCK_FROM == 180.0 and LONG_MIN <= 180.0 and P35_RR == 0.85 and P35_PAIRS == 5, "thresholds: 365 days, 180 days, 0.85 and 5 of 7 are the texts of the prediction")
    check(os.path.basename(CATALOG) == "T616_RESTART" and os.path.basename(os.path.dirname(CATALOG)) == "run_catalog" and CATALOG != OLD_CATALOG and os.path.basename(OLD_CATALOG) == "T613_S2", "catalogs: a NEW run_catalog/T616_RESTART beside the S2 one")
    check(STUDY == "t616_restart" and EXPECT_CORE == "41c36b9f" and MIN_AVAIL_GB == 70.0 and MINI_PAIR == "AUDCAD" and MINI_PICK == ("control", "r1_band1", "r1_band3") and PROFILE == "lab-4y", "constants: the study, the core, the memory bar, the mini picks and the passport profile")
    check(epoch_of("1970-01-02") == 86400.0 and epoch_of("2023-06-01T00:05:02.166000000") == epoch_of("2023-06-01 00:05:02") and epoch_of("junk") is None, "epoch_of: a date, a nanosecond stamp, junk")
    check(half_label("2023-xx-01") == "" and half_label("2023-06-30T10:00:00") == "2023H1" and half_label("2023-07-01") == "2023H2" and half_label("") == "" and half_label(None) == "" and half_label("20") == "", "half_label: H1 up to June, H2 from July, empty for a missing time")
    check(rel(os.path.join(ROOT, "run_catalog", "X")) == "run_catalog/X", "rel: forward slashes relative to the repository")
    check((BOOT_N, BOOT_SEED, PERM_N, PERM_SEED, THIN_BASKETS, LONG_MIN, MINI_WALL_MIN, DEFAULT_WORKERS, RUN_WAIT_H, JOB_TIMEOUT, MINI_WAIT_H) == (2000, 6161, 4000, 6162, 5, 90.0, 12.0, 16, 6.0, 14400, V.MINI_WAIT_H), "constants chosen when this module was written: bootstrap and permutation sizes and seeds, the thin limit, the long-list cut, the wall bar, the worker cap, the waits, the job timeout")
    check((TIME_FACTOR, MEM_FACTOR, TICK_BAND, START_SLACK_DAYS, CURVE_SLACK_DAYS, AGE_SPREAD_H, CONVERGE_FROM) == (1.25, 1.25, (0.60, 0.90), 7, 2, 2.0, "2024-06-01"), "constants of the mini-run's judgement: the factors, the tick band, the slacks, the age spread, the convergence date")
    check(len(script_md5()) == 12 and script_md5() == hashlib.md5(io.open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12], "script_md5: twelve characters of this file's md5")
    check(_hard_criteria() == ("window_days", "has_monster", "both_legs", "no_dead_side", "finite_deposit", "validator_clean"), "the hard criteria of the policy are the six this script splits")


def _t_plan(check, near):
    import copy
    draws = dict((s, S2._fake_draw(s)) for s in PAIRS)
    plan = build_plan(draws)
    rows = plan["rows"]
    check(len(rows) == 252 and all(r["kind"] == "restart" for r in rows) and plan["window"] == list(WINDOW) and plan["catalog"] == "run_catalog/T616_RESTART" and plan["old_window"] == list(OLD_WINDOW), "plan: 252 rows of kind restart, the restart window and the new catalog")
    base = S2.plan_s2(draws)
    check([key_of(r) for r in rows] == [key_of(r) for r in base], "plan: the rows equal the S2 rows in name, stratum, hash and patch")
    keys = set((r["sym"], r["name"]) for r in rows)

    def ok_lint(plan_, draws_=draws, base_=base, champ=S2._fake_champ, now=lambda s: S2.FAKE_REF, valid=lambda s, c: []):
        fn = lambda rows_, d_: S2.check_plan(rows_, d_, champ, now, valid, PAIRS, keys)               # noqa: E731
        return lint(plan_, draws_, fn, base_, 1000)["problems"]
    check(ok_lint(plan) == [], "lint: the clean plan has no problem: %s" % ok_lint(plan))
    p2 = dict(plan, window=["2022-06-01", "2026-07-15"])
    check(any("plan window" in x for x in ok_lint(p2)), "lint: a plan whose window is not the restart one")
    p3 = dict(plan, catalog="run_catalog/T613_S2")
    check(any("plan catalog" in x for x in ok_lint(p3)), "lint: a plan that points at the S2 catalog")
    p4 = dict(plan, schema=99)
    check(any("schema" in x for x in ok_lint(p4)), "lint: another schema")
    rows_k = [dict(rows[0], kind="s2")] + rows[1:]
    check(any("kind s2 is not 'restart'" in x for x in ok_lint(dict(plan, rows=rows_k))), "lint: a row of the wrong kind")
    check(any("differ from the S2 plan's" in x and "1 only here" in x for x in ok_lint(plan, base_=base[1:])), "lint: a candidate that is not in the S2 plan is named")
    check(any("1 only there" in x for x in ok_lint(dict(plan, rows=rows[1:]), base_=base)), "lint: a candidate of the S2 plan that is missing here is named")
    rows_h = [dict(rows[0], cfg_sha="0" * 16)] + rows[1:]
    check(any("differ from the S2 plan's in stratum, patch or config hash" in x for x in ok_lint(dict(plan, rows=rows_h))), "lint: a changed config hash against the S2 plan")
    check(any("champion of today is CAT/other" in x for x in ok_lint(plan, now=lambda s: "CAT/other")), "lint: the champion of today is checked by the S2 lint")
    check(any("book pad" in x for x in ok_lint(plan, champ=lambda s: dict(S2._fake_champ(s), spread_pad_pips=0.0))), "lint: the book pad is checked by the S2 lint")
    quiet = lambda r_, d_: {"problems": [], "n": len(r_)}                                              # noqa: E731
    check(any("passport wants" in x for x in lint(plan, draws, quiet, base, 2000)["problems"]), "lint: a window shorter than the passport floor")
    check(lint(plan, draws, quiet, base, 1140)["problems"] == [] and any("passport wants 1141" in x for x in lint(plan, draws, quiet, base, 1141)["problems"]), "lint: the passport floor is a bar met at equality (1140 days against 1140 passes, against 1141 fails)")
    keep_cat = globals()["CATALOG"]
    try:
        globals()["CATALOG"] = OLD_CATALOG
        check(any("restart catalog is the S2 catalog" in x for x in lint(dict(plan, catalog=rel(OLD_CATALOG)), draws, quiet, base, 1000)["problems"]), "lint: a restart catalog that is the S2 catalog is named")
    finally:
        globals()["CATALOG"] = keep_cat
    check(not any("restart catalog is the S2 catalog" in x for x in lint(plan, draws, quiet, base, 1000)["problems"]), "lint: the real catalog is not the S2 one")
    rep = lint(plan, draws, lambda r_, d_: {"problems": ["boom"], "n": len(r_)}, None, 1000)
    check(rep["problems"] == ["boom"] and rep["n"] == 252, "lint: the S2 lint's problems are carried and no base plan means no equality check")
    # the written plan round trip and the commands
    import tempfile
    import contextlib
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "plan.json")
        logs = []
        stub = lambda plan_, draws_: {"problems": [], "n": len(plan_["rows"])}                      # noqa: E731
        rc = cmd_plan(pp, logs.append, draws, stub)
        check(rc == 0 and os.path.exists(pp) and load_plan(pp) == plan and any("252 jobs" in x for x in logs) and any("AUDCAD 36" in x for x in logs), "cmd_plan: writes the plan and prints 252 jobs, 36 per leg")
        logs2 = []
        check(cmd_plan(None, logs2.append, draws, lambda p_, d_: {"problems": ["bad"], "n": 252}) == 2 and any("PROBLEM bad" in x for x in logs2), "cmd_plan: a lint problem is exit 2 and nothing is written")
        logs3 = []
        check(cmd_check_plan(logs3.append, pp, draws, stub) == 0 and cmd_check_plan(logs3.append, pp, draws, lambda p_, d_: {"problems": ["x"], "n": 1}) == 1, "cmd_check_plan: 0 clean, 1 with a problem")
        with io.open(os.path.join(td, "bad.json"), "w", encoding="utf-8") as f:
            f.write("[1, 2]")
        try:
            load_plan(os.path.join(td, "bad.json"))
            refused = False
        except SystemExit:
            refused = True
        check(refused, "load_plan: a file that is not a restart plan is refused")
        check(plan_sha(pp) == S1.file_sha(pp)[:12] and plan_sha(os.path.join(td, "none.json")) == "none", "plan_sha: twelve characters of the file's sha256, 'none' without a file")


def _t_run(check, near):
    import tempfile
    draws = dict((s, S2._fake_draw(s)) for s in PAIRS)
    plan = build_plan(draws)
    rows = plan["rows"]
    calls = {"warm": [], "dispatch": []}

    def warm(sym, a, b):
        calls["warm"].append((sym, a, b))
        return True, ["WARM_OK %s" % sym]

    def dispatch(name, jb, sym, d0, d1, flags, cat, **kw):
        calls["dispatch"].append({"name": name, "jobs": jb, "sym": sym, "d0": d0, "d1": d1, "flags": flags, "cat": cat, "kw": kw})
        return dict((k, {}) for k in jb), {}

    def retry(fn, retries=2, log=print, between=None):
        return fn()
    mem_calls = []
    hooks = {"warm": warm, "dispatch": dispatch, "flags": ["--f"], "mem": lambda s, a, b: mem_calls.append((s, a, b)) or 1234.0, "retry": retry}
    with tempfile.TemporaryDirectory() as td:
        jobs = jobs_of_leg("AUDCAD", rows, draws)
        check(list(jobs) == [r["name"] for r in rows if r["sym"] == "AUDCAD"] and len(jobs) == 36, "jobs: the leg's 36 candidates in plan order")
        logs = []
        rc = run_leg("AUDCAD", jobs, 7, logs.append, hooks, td)
        d = calls["dispatch"][0]
        check(rc == 0 and calls["warm"] == [("AUDCAD", WINDOW[0], WINDOW[1])] and d["name"] == STUDY and d["d0"] == WINDOW[0] and d["d1"] == WINDOW[1] and d["sym"] == "AUDCAD" and d["cat"] == os.path.join(td, "AUDCAD")
              and d["kw"]["remote_max_workers"] == 7 and d["kw"]["allow_local_fallback"] is False and d["kw"]["local_cap"] == 0 and d["kw"]["local_per_worker_gb"] == 3.0 and d["kw"]["mem_per_worker_mb"] == 1234.0 and d["kw"]["job_timeout"] == JOB_TIMEOUT and d["jobs"] == jobs,
              "run_leg: warm and dispatch carry the RESTART window, the restart study, the farm required, the worker cap and the memory price")

        check(mem_calls == [("AUDCAD", WINDOW[0], WINDOW[1])], "run_leg: the memory price is asked for the RESTART window: %s" % mem_calls)

        def retry_fail(fn, retries=2, log=print, between=None):
            return {}, {"f_x": "boom"}
        check(run_leg("AUDCAD", jobs, 7, logs.append, dict(hooks, retry=retry_fail), td) == 2 and any("farm refused AUDCAD" in x for x in logs), "run_leg: a farm refusal is rc 2")
    check(isinstance(run_path_fp(), str) and len(run_path_fp()) == 12, "run_path_fp: a 12-character digest")
    with tempfile.TemporaryDirectory() as td:
        keep_cat = (globals()["CATALOG"], globals()["OLD_CATALOG"])
        try:
            globals()["CATALOG"], globals()["OLD_CATALOG"] = os.path.join(td, "new"), os.path.join(td, "old")
            os.makedirs(os.path.join(td, "new", "AUDCAD"))
            with io.open(os.path.join(td, "new", "AUDCAD", "n1.json"), "w", encoding="utf-8") as f:
                f.write("{}")
            check(card_path("AUDCAD", "n1") == os.path.join(td, "new", "AUDCAD", "n1.json") and card_path("AUDCAD", "n1", os.path.join(td, "old")) is None and cards_present("AUDCAD", ["n1", "n2"]) == 1, "card_path: the default catalog is the restart one")
        finally:
            globals()["CATALOG"], globals()["OLD_CATALOG"] = keep_cat
    attempts, naps = [], []

    def flaky(sym, jobs, workers, log):
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("ssh dropped")
        return 0
    e_flaky = Env(out=lambda m: None, run_leg=flaky, sleep=naps.append)
    check(run_one_job(e_flaky, "AUDCAD", {}, 1) == 0 and len(attempts) == 2 and naps == [20], "run_one_job: one dropped ssh call is retried once after 20 s")

    def broken(sym, jobs, workers, log):
        raise RuntimeError("refused")
    try:
        run_one_job(Env(out=lambda m: None, run_leg=broken, sleep=naps.append), "AUDCAD", {}, 1)
        passed_through = False
    except RuntimeError:
        passed_through = True
    check(passed_through, "run_one_job: a refusal of the farm path (RuntimeError) is not retried")
    # mini_ok
    with tempfile.TemporaryDirectory() as td:
        sp = os.path.join(td, "st.json")
        check(mini_ok(sp, "fpA", "p1")[0] is False and "no judged mini-run" in mini_ok(sp, "fpA", "p1")[1], "mini_ok: no state, no go")
        write_json(sp, {"ok": False, "when": "x", "run_path_fp": "fpA", "plan": "p1"})
        check(mini_ok(sp, "fpA", "p1")[0] is False and "NOT judged OK" in mini_ok(sp, "fpA", "p1")[1], "mini_ok: a failed mini-run is no go")
        write_json(sp, {"ok": True, "when": "t", "run_path_fp": "fpA", "plan": "p1"})
        check(mini_ok(sp, "fpA", "p1")[0] is True, "mini_ok: a judged mini-run on this run path and plan")
        check(mini_ok(sp, "fpB", "p1")[0] is False and "run path changed" in mini_ok(sp, "fpB", "p1")[1], "mini_ok: another run path is no go")
        check(mini_ok(sp, "fpA", "p2")[0] is False and "plan changed" in mini_ok(sp, "fpA", "p2")[1], "mini_ok: another plan is no go")

    class World:
        def __init__(self, td, mem=190.0, ok_mini=True, core=EXPECT_CORE + "f" * 56, check_rc=0, fail_legs=(), raise_legs=()):
            self.td, self.log, self.mem, self.sleeps = td, [], mem, []
            self.dispatched, self.t = [], 1000.0
            self.fail_legs, self.raise_legs = set(fail_legs), set(raise_legs)
            self.cat = os.path.join(td, "cat")
            self.env = Env(out=self.log.append, state_path=os.path.join(td, "st.json"), catalog=self.cat, old_catalog=os.path.join(td, "old"), load_plan=lambda p: plan, draws=lambda: draws,
                           lint=lambda p, d: {"problems": [], "n": 252}, local_core=lambda: core, check_code=lambda farm: check_rc, wait_for_memory=self.wait, run_leg=self.run_leg, farm=object(),
                           mini_ok=lambda sp: (ok_mini, "mini ok" if ok_mini else "no mini"), sleep=self.sleeps.append, clock=self.clock)

        def clock(self):
            self.t += 10.0
            return self.t

        def wait(self, farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None):
            self.waits = getattr(self, "waits", []) + [(min_gb, max_wait_s)]
            return (self.mem >= min_gb), self.mem

        def run_leg(self, sym, jobs, workers, log):
            self.dispatched.append((sym, sorted(jobs), workers))
            if sym in self.raise_legs:
                raise RuntimeError("channel lost")
            if sym in self.fail_legs:
                return 2
            for n in jobs:
                os.makedirs(os.path.join(self.cat, sym), exist_ok=True)
                with io.open(os.path.join(self.cat, sym, n + ".json"), "w", encoding="utf-8") as f:
                    f.write("{}")
            return 0
    with tempfile.TemporaryDirectory() as td:
        w = World(td, ok_mini=False)
        check(cmd_run(16, None, 6.0, False, w.env) == 2 and not w.dispatched and any("REFUSED: no mini" in x for x in w.log), "run: refused without a judged mini-run")
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        check(cmd_run(16, None, 6.0, True, w.env) == 0 and not w.dispatched and any("7 legs with missing cards" in x for x in w.log), "run --dry: lists 7 legs, dispatches nothing")
        rc = cmd_run(9, None, 6.0, False, w.env)
        check(rc == 0 and [d[0] for d in w.dispatched] == list(PAIRS) and all(len(d[1]) == 36 and d[2] == 9 for d in w.dispatched), "run: one dispatch per leg in plan order, 36 jobs each, the worker cap passed (%s)" % [d[:1] + (len(d[1]),) for d in w.dispatched])
        n = len(w.dispatched)
        check(cmd_run(9, None, 6.0, False, w.env) == 0 and len(w.dispatched) == n and any("0 legs with missing cards" in x for x in w.log[-4:]), "run: a second run finds every card and dispatches nothing (resumable by key)")
        os.remove(os.path.join(w.cat, "NZDCHF", "%s.json" % [r["name"] for r in rows if r["sym"] == "NZDCHF"][3]))
        w.dispatched.clear()
        check(cmd_run(9, None, 6.0, False, w.env) == 0 and [(d[0], len(d[1])) for d in w.dispatched] == [("NZDCHF", 1)], "run: one card missing, only that card is dispatched")
        w.dispatched.clear()
        check(cmd_run(9, ["USDJPY"], 6.0, True, w.env) == 0 and not w.dispatched, "run --only: a leg that is complete is not dispatched")
    with tempfile.TemporaryDirectory() as td:
        w = World(td, mem=40.0)
        check(cmd_run(16, None, 0.0, False, w.env) == 3 and not w.dispatched and any("REFUSED: MemAvailable 40.0 GB" in x for x in w.log), "run: 40 GB of memory refuses with exit 3, nothing dispatched")
        w = World(td, mem=70.0)
        check(cmd_run(16, ["GBPCAD"], 0.0, False, w.env) == 0 and [d[0] for d in w.dispatched] == ["GBPCAD"], "run: exactly 70 GB starts (the bar is at least)")
        w = World(td, mem=65.0)
        check(cmd_run(16, ["EURCAD"], 0.0, False, w.env) == 3 and not w.dispatched, "run: 65 GB is under the bar of 70")
        w = World(td, mem=190.0)
        cmd_run(16, ["EURCAD"], 2.0, False, w.env)
        check(w.waits == [(70.0, 7200.0)], "run: the memory gate is asked for 70 GB and the wait is the hours in seconds: %s" % w.waits)
    with tempfile.TemporaryDirectory() as td:
        w = World(td, check_rc=1)
        check(cmd_run(16, None, 6.0, False, w.env) == 4 and not w.dispatched, "run: a failing check-code is exit 4 before any dispatch")
        w = World(td, core="00000000" + "0" * 56)
        check(cmd_run(16, None, 6.0, False, w.env) == 4 and not w.dispatched and any("the local core is 00000000" in x for x in w.log), "run: another local core is exit 4")
    with tempfile.TemporaryDirectory() as td:
        w = World(td, fail_legs=("EURCAD",), raise_legs=("GBPCAD",))
        rc = cmd_run(16, None, 6.0, False, w.env)
        check(rc == 2 and [d[0] for d in w.dispatched] == list(PAIRS) and any("legs with a refusal: EURCAD,GBPCAD" in x for x in w.log), "run: a refused leg and a lost channel do not stop the other legs; exit 2 names them")
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        w.env.lint = lambda p, d: {"problems": ["P1"], "n": 1}
        check(cmd_run(16, None, 6.0, False, w.env) == 2 and not w.dispatched and any("does not pass the lint" in x for x in w.log), "run: a lint problem refuses the run")
    with tempfile.TemporaryDirectory() as td:
        logs = []
        for sym in PAIRS[:2]:
            os.makedirs(os.path.join(td, sym))
        for r in rows[:5]:
            with io.open(os.path.join(td, r["sym"], r["name"] + ".json"), "w", encoding="utf-8") as f:
                f.write("{}")
        cmd_progress(logs.append, rows, td)
        check(logs[0] == "[T-616 s1m] AUDCAD: 5 of 36 cards" and logs[-1] == "[T-616 s1m] total 5 of 252 cards", "progress: cards present per leg and in all")
        with io.open(os.path.join(td, "AUDCAD", "zz.json.gz"), "w", encoding="utf-8") as f:
            f.write("x")
        check(cards_present("AUDCAD", ["zz", "nope"], td) == 1, "cards_present: a gz card counts, a missing one does not")


def _t_birth(check, near):
    t0 = 1_800_000_000.0
    import datetime as dt
    cap = lambda off: dt.datetime.fromtimestamp(t0 + off, dt.timezone.utc).isoformat()          # noqa: E731
    core = EXPECT_CORE + "a" * 56
    cfg = {"spread_pad_pips": 0.3, "lots_base_buy": 0.01}
    old = card_facts(_syn_card([_syn_cycle("2022-06-01T00:00:05", 10)] * 120, window=OLD_WINDOW, ticks=132_000_000, sha="TAPE1", total_s=400.0, peak=10000.0))
    cyc = [_syn_cycle("2023-06-01T00:00:07", 3)] + [_syn_cycle("2024-01-01T00:00:00", 20)] * 99 + [_syn_cycle("2025-01-01T00:00:00", 10, closed=False)]
    # open cycle aged to the tape end: open 2025-01-01, life to 2026-07-15 08:00 UTC
    end_ep = epoch_of(WINDOW[1]) + 8 * 3600
    cyc[-1]["lifetime_hours"] = (end_ep - epoch_of("2025-01-01T00:00:00")) / 3600.0

    def card(**ov):
        kw = dict(cycles=list(cyc), ticks=100_000_000, sha="TAPE1", core=core, captured=cap(30), fp="FP1", total_s=300.0, peak=9000.0)
        kw.update(ov)
        return _syn_card(**kw)

    def run(c, **kw):
        base = {"cfg": cfg, "sym": "AUDCAD", "t_start": t0, "local_core": core, "fp_of": lambda dt_: "FP1", "old_facts": old, "others_cycles": (90, 80), "file_mtime": t0 + 100}
        base.update(kw)
        return judge_birth(c, base.pop("cfg"), base.pop("sym"), base.pop("t_start"), base.pop("local_core"), base.pop("fp_of"), base.pop("old_facts"), base.pop("others_cycles"), base.pop("file_mtime"))

    def failed(res):
        return [n for n, ok, _d in res if not ok]
    check(failed(run(card())) == [], "birth: a card computed in the call from this config on the restart window passes every check: %s" % failed(run(card())))
    check(failed(run(card(core="deadbeef" + "a" * 56))) == ["core_sha256 starts with 41c36b9f", "core_sha256 equals the local core"], "birth: another core fails both core checks")
    check(failed(run(card(), local_core=EXPECT_CORE + "b" * 56)) == ["core_sha256 equals the local core"], "birth: a core that is not the local one")
    check(failed(run(card(captured=cap(-400)))) == ["captured_at inside the call"] and failed(run(card(captured=cap(-200)))) == [] and failed(run(card(captured="not a time"))) == ["captured_at inside the call"], "birth: captured 400 s before the call fails, 200 s is tolerated, junk fails")
    check(failed(run(card(), file_mtime=t0 - 10)) == ["the card file was written after the call started"], "birth: a card file older than the call")
    check(failed(run(card(engine="local"))) == ["engine is the farm worker"], "birth: a local engine")
    check("the requested restart window, no clamp" in failed(run(card(window=OLD_WINDOW))), "birth: the 2022 window is not the restart window")
    check("the requested restart window, no clamp" in failed(run(card(window=(WINDOW[0], "2026-07-10")))), "birth: a clamped window")
    check("the requested restart window, no clamp" in failed(run(card(window=(WINDOW[0], "2026-07-10"), date_to=WINDOW[1] + "T00:00:00"))), "birth: a card whose window ends early while the payload says otherwise")
    check("the requested restart window, no clamp" in failed(run(card(date_to="2026-07-10T00:00:00"))) and "the requested restart window, no clamp" in failed(run(card(date_from="2022-06-01T00:00:00"))), "birth: a payload that ends early or starts early")
    check(any(n.startswith("tick_count is 0.60..0.90") for n in failed(run(card(ticks=132_000_000)))), "birth: the same tick count as the 2022-start card means the start did not move")
    check(any(n.startswith("tick_count is 0.60..0.90") for n in failed(run(card(ticks=40_000_000)))) and any(n.startswith("tick_count is 0.60..0.90") for n in failed(run(card(ticks=125_000_000)))), "birth: a short tape and a tape too close to the old one")
    check(failed(run(card(), old_facts=dict(old, tick_count=None))) != [] and any(n.startswith("tick_count") for n in failed(run(card(), old_facts=dict(old, tick_count=None)))), "birth: no old tick count, no tick judgement")
    tick_failed = lambda n_: any(x.startswith("tick_count is 0.60..0.90") for x in failed(run(card(ticks=n_))))                    # noqa: E731
    check(tick_failed(72_000_000) and not tick_failed(82_000_000) and not tick_failed(116_000_000) and tick_failed(121_500_000), "birth: the tick band is 0.60..0.90 of the old count (0.545 fails, 0.621 and 0.879 pass, 0.920 fails)")
    check(any(x.startswith("tick_count is 0.60..0.90") for x in failed(run(card(ticks=40_000_000), old_facts=dict(old, tick_count=60_000_000)))), "birth: a ratio inside the band is still refused when the tape is under 50 million ticks")
    check(not any(x.startswith("tick_count is 0.60..0.90") for x in failed(run(card(ticks=55_000_000), old_facts=dict(old, tick_count=70_000_000)))), "birth: 55 million ticks at a ratio of 0.786 passes")
    check(not tick_failed(79_200_000) and not tick_failed(118_800_000), "birth: the band edges 0.60 and 0.90 of the old count pass")
    first_failed = lambda t_: any(x.startswith("no cycle opens before") for x in failed(run(card(cycles=[_syn_cycle(t_, 3)] + cyc[1:]))))      # noqa: E731
    check(not first_failed("2023-06-07T00:00:00") and first_failed("2023-06-09T00:00:00") and not first_failed("2023-06-01T00:00:00") and first_failed("2023-05-31T23:59:59"), "birth: the first cycle may open up to 7 days after the restart date, never before it (6 days pass, 8 fail)")
    hour_failed = lambda d_: any(x.startswith("the hourly curves start") for x in failed(run(card(first_hour=epoch_of(WINDOW[0]) + d_ * 86400))))     # noqa: E731
    check(not hour_failed(1.5) and hour_failed(2.5) and not hour_failed(0.0) and hour_failed(-0.01), "birth: the curves start within 2 days of the restart date and not before it")
    def aged(delta_h=0.0, back_days=0.0):
        second = dict(cyc[-1], open_time="2025-02-01T00:00:00", lifetime_hours=cyc[-1]["lifetime_hours"] - 31 * 24 + delta_h - back_days * 24)
        first = dict(cyc[-1], lifetime_hours=cyc[-1]["lifetime_hours"] - back_days * 24)
        return cyc[:-1] + [first, second]
    age_failed = lambda cs_: any(x.startswith("the open cycles are aged to ONE tape end") for x in failed(run(card(cycles=cs_))))             # noqa: E731
    check(not age_failed(aged(1.5)) and age_failed(aged(2.5)) and not age_failed(aged(2.0)) and not age_failed(aged(-1.5)), "birth: open cycles may end 2 hours apart, not 2.5")
    check(not age_failed(aged(0.0, 3.2)) and age_failed(aged(0.0, 3.5)), "birth: the latest open end may lie up to 3 days before the window end (the tape ends 8 hours after it: 3.2 days before the tape end pass, 3.5 fail)")
    same_tape = "the SAME tape file as the 2022-start card (tick_cache_sha256, read through its covering-window form; one tape file, a different start)"
    check(failed(run(card(sha="TAPE2"))) == [same_tape] and failed(run(card(sha=""))) == [same_tape], "birth: another tape file / none")
    check(failed(run(card(sha="covering:TAPE1:2023-06-01..2026-07-15"))) == [] and failed(run(card(sha="covering:TAPE2:2023-06-01..2026-07-15"))) == [same_tape], "birth: the covering-window form 'covering:<sha>:<window>' is read through to the file's digest")
    check(failed(run(card(sha="covering:TAPE1:2023-06-01..2026-07-15"), old_facts=dict(old, tape=None, tick_sha=None))) == [same_tape] and tape_sha("covering:abc:2023-06-01..2026-07-15") == "abc" and tape_sha("abc") == "abc" and tape_sha(None) == "" and tape_sha("covering:") == "", "birth: tape_sha strips the covering form; a missing old digest never matches")
    end_failed = lambda d_: any(x.startswith("the hourly curves end within a day") for x in failed(run(card(last_hour=epoch_of(WINDOW[1]) + d_ * 86400))))      # noqa: E731
    check(not end_failed(0.5) and not end_failed(-0.5) and end_failed(1.5) and end_failed(-1.5) and not end_failed(-1.0) and not end_failed(1.0), "birth: the curves end within a day of the window end on either side")
    check(failed(run(card(pad=0.0))) == ["the book pad is in payload.spread_pad_pips"] and failed(run(card(), cfg={"spread_pad_pips": 0.0})) == ["the book pad is in payload.spread_pad_pips"], "birth: the pad did not reach the engine / a job config without a pad")
    check(failed(run(card(), fp_of=lambda dt_: "FP2")) == ["input_fp equals the script's fingerprint of the job"] and failed(run(card(fp=None))) == ["input_fp equals the script's fingerprint of the job"], "birth: a fingerprint of another input / none")
    got = []
    run(card(window=(WINDOW[0], "2026-07-10")), fp_of=lambda dt_: got.append(dt_) or "FP1")
    check(got == ["2026-07-10"], "birth: the fingerprint is asked for the date the card ran to")
    check("the card has cycles" in failed(run(card(cycles=[]))), "birth: a card without cycles")
    nocurve = card()
    del nocurve["payload"]["hourly_curves"]
    f_nc = failed(run(nocurve))
    check(any(x.startswith("the hourly curves start") for x in f_nc) and any(x.startswith("the hourly curves end") for x in f_nc), "birth: a card without hourly curves fails both curve checks")
    noopen = [{"direction": 1, "levels": 1, "open_time": None, "close_time": None, "lifetime_hours": 5.0, "profit": 0.0, "closed": False}]
    check(any(x.startswith("no cycle opens before") for x in failed(run(card(cycles=noopen)))), "birth: cycles without an open time cannot show where the first one opened")
    check("the cycle count differs from the 2022-start card's of the same candidate" in failed(run(card(), old_facts=dict(old, n_cycles=None))), "birth: no cycle count of the old card, no comparison")
    check("farm total_seconds at most 1.25 times the 2022-start card's" in failed(run(card(), old_facts=dict(old, total_s=None))) and "farm total_seconds at most 1.25 times the 2022-start card's" in failed(run(card(total_s=None))), "birth: a missing run time, new or old, fails")
    check("peak memory at most 1.25 times the 2022-start card's" in failed(run(card(), old_facts=dict(old, peak_mb=None))) and "peak memory at most 1.25 times the 2022-start card's" in failed(run(card(peak=None))), "birth: a missing peak memory, new or old, fails")
    early = [_syn_cycle("2023-05-31T23:00:00", 3)] + cyc[1:]
    late = [_syn_cycle("2023-06-20T00:00:00", 3)] + cyc[1:]
    check(any(n.startswith("no cycle opens before") for n in failed(run(card(cycles=early)))) and any(n.startswith("no cycle opens before") for n in failed(run(card(cycles=late)))), "birth: a cycle before the restart date / a first cycle too late")
    check(any(n.startswith("the hourly curves start") for n in failed(run(card(first_hour=epoch_of(WINDOW[0]) - 3600)))) and any(n.startswith("the hourly curves start") for n in failed(run(card(first_hour=epoch_of(WINDOW[0]) + 5 * 86400)))), "birth: curves that start before / long after the restart date")
    two = cyc[:-1] + [dict(cyc[-1]), dict(cyc[-1], open_time="2025-02-01T00:00:00", lifetime_hours=cyc[-1]["lifetime_hours"] - 31 * 24)]
    check(failed(run(card(cycles=two))) == [] , "birth: two open cycles aged to the same end pass")
    skew = cyc[:-1] + [dict(cyc[-1]), dict(cyc[-1], open_time="2025-02-01T00:00:00", lifetime_hours=cyc[-1]["lifetime_hours"] - 31 * 24 + 10)]
    check(any(n.startswith("the open cycles are aged to ONE tape end") for n in failed(run(card(cycles=skew)))), "birth: open cycles aged to different ends")
    stale = cyc[:-1] + [dict(cyc[-1], lifetime_hours=100.0)]
    check(any(n.startswith("the open cycles are aged to ONE tape end") for n in failed(run(card(cycles=stale)))), "birth: an open cycle not aged to the window end")
    closed_only = cyc[:-1]
    check(failed(run(card(cycles=closed_only))) == [] and [d for n, ok, d in run(card(cycles=closed_only)) if n.startswith("the open cycles")][0] == "no open cycle at the end", "birth: no open cycle at the end passes")
    check(failed(run(card(), others_cycles=(101, 80))) == ["the cycle count differs from the other mini cards"], "birth: the same cycle count as another mini card")
    check(failed(run(card(), old_facts=dict(old, n_cycles=101))) == ["the cycle count differs from the 2022-start card's of the same candidate"], "birth: the cycle count of the 2022-start card")
    check(failed(run(card(total_s=520.0))) == ["farm total_seconds at most 1.25 times the 2022-start card's"] and failed(run(card(total_s=500.0))) == [], "birth: 520 s against 400 s fails, 500 s (exactly 1.25) passes")
    check(failed(run(card(peak=13000.0))) == ["peak memory at most 1.25 times the 2022-start card's"] and failed(run(card(peak=12500.0))) == [], "birth: 13000 MB against 10000 fails, 12500 passes")
    check(not any("written after" in n for n, _ok, _d in run(card(), file_mtime=None)), "birth: no mtime, no file check")
    # facts
    f = card_facts(card())
    check(f["n_cycles"] == 101 and f["n_open"] == 1 and f["min_open"] == "2023-06-01T00:00:07" and f["first_hour"] == epoch_of(WINDOW[0]) and f["core"] == core and f["window"] == list(WINDOW) and f["tick_count"] == 100_000_000, "card_facts: cycles, the open one, the first open, the curve start, the core, the window, the tick count")
    check(card_facts(None)["n_cycles"] == 0 and card_facts({})["fp"] is None, "card_facts: a missing card has nothing")
    # convergence
    nd = [digest(_syn_cycle("2023-07-01T00:00:00", 3, profit=1.0)), digest(_syn_cycle("2024-08-01T00:00:00", 3, profit=2.0)), digest(_syn_cycle("2025-01-01T00:00:00", 3, profit=3.0))]
    od = [nd[1], nd[2], digest(_syn_cycle("2022-07-01T00:00:00", 3, profit=9.0))]
    cv = converge_info(nd, od)
    check(cv["n_new"] == 3 and cv["n_old"] == 3 and cv["n_same"] == 2 and cv["first_same"] == "2024-08-01T00:00:00" and cv["n_late"] == 2 and cv["n_late_same"] == 2, "converge_info: identical cycles, the first one, the late share")
    d_a, d_b = _syn_cycle("2024-01-01T00:00:00", 1), _syn_cycle("2024-01-01T00:00:00", 1)
    d_a["close_time"], d_b["close_time"] = "2024-01-02T00:00:00.123456", "2024-01-02T00:00:00.124456"
    check(digest(d_a) != digest(d_b) and digest(_syn_cycle("2024-01-01T00:00:00", 1, direction=1)) != digest(_syn_cycle("2024-01-01T00:00:00", 1, direction=-1)), "digest: the close time to the millisecond and the direction count")
    fs = card_facts(_syn_card(cyc, stopped=True))
    check(fs["stopped_out"] is True and card_facts(card())["stopped_out"] is False and card_facts(card())["tick_sha"] == "TAPE1" and card_facts(card())["tape"] == "TAPE1", "card_facts: the stop-out flag and the tape digest are read from the card")
    check(digest(_syn_cycle("2024-01-01T00:00:00", 1, profit=5.00004)) != digest(_syn_cycle("2024-01-01T00:00:00", 1, profit=5.00006)) and digest(_syn_cycle("2024-01-01T00:00:00", 1, profit=5.00001)) == digest(_syn_cycle("2024-01-01T00:00:00", 1, profit=5.00002)), "digest: profit to four decimals")
    check(converge_info(nd, [])["n_same"] == 0 and converge_info(nd, [])["first_same"] is None and digest(_syn_cycle("2024-01-01T00:00:00.123456789", 1, profit=1.00004))[1] == "2024-01-01T00:00:00.123", "converge_info: no overlap; digest truncates the nanoseconds and rounds the profit")


def _t_units(check, near):
    import tempfile
    cyc = [_syn_cycle("2023-06-02T00:00:00", 400.0), _syn_cycle("2023-07-01T00:00:00", 365.0), _syn_cycle("2023-08-01T00:00:00", 364.9999), _syn_cycle("2024-01-01T00:00:00", 100.0), _syn_cycle("2024-02-01T00:00:00", 89.9),
           _syn_cycle("2025-01-01T00:00:00", 200.0, closed=False), _syn_cycle("2024-03-01T00:00:00", 180.0), _syn_cycle("2024-04-01T00:00:00", 90.0)]
    h = hang_fields(cyc)
    check(h["n365"] == 2 and h["n180"] == 5 and near(h["stuck"], (400 - 180) + (365 - 180) + (364.9999 - 180) + (200 - 180)) and h["n_cyc"] == 8 and h["first_open"] == "2023-06-02T00:00:00", "hang_fields: 365.0 days counts, 364.9999 does not, exactly 180.0 days counts at 180; stuck days beyond day 180: %s" % h)
    check([x[0] for x in h["long"]] == ["2023-06-02T00:00:00", "2023-07-01T00:00:00", "2023-08-01T00:00:00", "2024-01-01T00:00:00", "2025-01-01T00:00:00", "2024-03-01T00:00:00", "2024-04-01T00:00:00"] and h["long"][4][2] == 0 and h["long"][0][2] == 1, "hang_fields: the long list keeps the cycles of 90 days or more (90.0 itself included) with the closed flag, drops 89.9")
    c = {"long": h["long"], "have": True}
    check(count_long(c, 365.0) == h["n365"] and count_long(c, 180.0) == h["n180"] and count_long(c, 90.0) == 7, "count_long agrees with the unit's counts at 365, 180 and 90 days")
    check(count_long(c, 365.0, start="2023-07-01") == 1 and count_long(c, 365.0, end="2023-07-01") == 1 and count_long(c, 365.0, skip_half="2023H1") == 1 and count_long(c, 365.0, skip_half="2023H2") == 1, "count_long: start inclusive, end exclusive, a half-year skipped")
    try:
        count_long(c, 30.0)
        raised = False
    except ValueError:
        raised = True
    check(raised, "count_long: a definition below the list's 90 days is refused, not silently wrong")
    check(hang_fields([])["n365"] == 0 and hang_fields([])["first_open"] is None and hang_fields([{"lifetime_hours": None, "open_time": None}])["n_cyc"] == 1, "hang_fields: empty and degenerate cycle lists")
    cert = {"passed": False, "hard_fail": ["has_monster"], "warn": [], "side_class": "two", "criteria": {"window_days": {"ok": True, "note": "n"}, "has_monster": {"ok": False, "note": "m"}, "both_legs": {"ok": True, "note": "b"},
                                                                                                          "no_dead_side": {"ok": True, "note": "d"}, "finite_deposit": {"ok": True, "note": "f"}, "validator_clean": {"ok": True, "note": "v"}}}
    mon = {"income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}
    card = _syn_card(cyc)
    u = unit_of_restart(card, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c_: mon)
    check(u["passed"] is False and u["n365"] == 2 and u["window_ok"] is True and u["yearly"] == 0.5 and u["trades"] == 12 and u["core8"] == EXPECT_CORE and len(u["long"]) == 7 and u["stopped"] is False, "unit_of_restart: passport, hang fields, money, window_ok against the RESTART window, core")
    u2 = unit_of_restart(_syn_card(cyc, window=OLD_WINDOW), "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c_: mon)
    check(u2["window_ok"] is False, "unit_of_restart: a card of the 2022 window is not window_ok")
    uo = unit_of_old(_syn_card(cyc, window=OLD_WINDOW), "AUDCAD", "f_a", {})
    check(uo["window_ok"] is True and uo["n365"] == 2 and "passed" not in uo and uo["sym"] == "AUDCAD", "unit_of_old: hang fields and the old window, no passport")
    ps = passport_split({"passed": False, "crit": dict((k, v["ok"]) for k, v in cert["criteria"].items())})
    check(ps == {"literal": False, "monster_ok": False, "other_ok": True, "failed_other": []}, "passport_split: the monster fails, the other five hold")
    ps2 = passport_split({"passed": False, "crit": dict((k, v["ok"] and k != "no_dead_side") for k, v in cert["criteria"].items())})
    check(ps2["other_ok"] is False and ps2["failed_other"] == ["no_dead_side"], "passport_split: a failing other criterion is named")
    check(passport_split({"passed": None, "crit": {}})["other_ok"] is None and passport_split({"passed": True, "crit": {"window_days": True}})["other_ok"] is None, "passport_split: no criteria map or an incomplete one leaves the second reading undefined")
    check(passport_split({"passed": None, "crit": {}})["literal"] is None and passport_split({"passed": True, "crit": {}})["literal"] is True and passport_split({"passed": False, "crit": {}})["literal"] is False, "passport_split: the literal verdict is carried as it is (None stays None)")
    check(len(extractor_fp()) == 12 and len(extractor_fp(True)) == 12 and extractor_fp() != extractor_fp(True), "extractor_fp: a 12-character digest, different for the two kinds of unit")
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "card.json")
        with io.open(path, "w", encoding="utf-8") as f:
            f.write("{}")
        reads = []

        def reader(p):
            reads.append(p)
            return card
        a = load_unit(path, "AUDCAD", "f_a", {"k": 1}, False, os.path.join(td, "cache"), reader, "fpA", lambda c_, s, n, cfg: {"sym": s, "name": n, "n365": 7})
        b = load_unit(path, "AUDCAD", "f_a", {"k": 1}, False, os.path.join(td, "cache"), reader, "fpA", lambda c_, s, n, cfg: {"sym": s, "name": n, "n365": 7})
        check(a == b == {"sym": "AUDCAD", "name": "f_a", "n365": 7} and len(reads) == 1, "load_unit: the second read is served from the cache")
        check(load_unit(os.path.join(td, "nope.json"), "AUDCAD", "f_a", {}, False, os.path.join(td, "cache"), reader, "fpA", None) is None, "load_unit: a missing card is None")
        keep_card_money = S2.card_money
        try:
            S2.card_money = lambda card_, window=None: window
            check(money_restart(card) == WINDOW and money_old(card) == OLD_WINDOW, "money_restart / money_old: the restart window and the 2022 window")
        finally:
            S2.card_money = keep_card_money
        keep_dirs = (globals()["UNIT_DIR"], globals()["OLD_UNIT_DIR"])
        try:
            globals()["UNIT_DIR"], globals()["OLD_UNIT_DIR"] = os.path.join(td, "new_units"), os.path.join(td, "old_units")
            u_old = load_unit(path, "AUDCAD", "f_c", {"k": 1}, True, None, lambda p_: _syn_card(cyc, window=OLD_WINDOW), None, None)
            meta_old = read_json_or_none(os.path.join(td, "old_units", "AUDCAD__f_c.json"))["meta"]
            check(u_old["n365"] == 2 and "passed" not in u_old and meta_old["fp"] == extractor_fp(True) and meta_old["fp"] != extractor_fp(False), "load_unit: a 2022-start card gets the old unit function and the old extractor digest by default")
            load_unit(path, "AUDCAD", "f_a", {"k": 1}, False, None, reader, "fpA", lambda c_, s_, n_, cfg_: {"sym": s_})
            load_unit(path, "AUDCAD", "f_b", {"k": 1}, True, None, reader, "fpA", lambda c_, s_, n_, cfg_: {"sym": s_})
            check(os.path.exists(os.path.join(td, "new_units", "AUDCAD__f_a.json")) and os.path.exists(os.path.join(td, "old_units", "AUDCAD__f_b.json")) and not os.path.exists(os.path.join(td, "new_units", "AUDCAD__f_b.json")), "load_unit: restart units and 2022-start units are cached in their own directories")
        finally:
            globals()["UNIT_DIR"], globals()["OLD_UNIT_DIR"] = keep_dirs


def _t_stats(check, near):
    # hand-computed world: pair A R1 [1, 1] ctrl [2]; pair B R1 [0, 0] ctrl [1]
    def mk(sym, r1, ct):
        return [_cand(sym, "r%d" % i, BAND_LABELS[i % 3], n) for i, n in enumerate(r1)] + [_cand(sym, "c%d" % i, "control", n) for i, n in enumerate(ct)]
    cands = mk("AUDCAD", [1, 1], [2]) + mk("EURCAD", [0, 0], [1])
    cells = cells_of(cands, key_n365)
    check([c[0] for c in cells] == ["AUDCAD", "EURCAD"] and cells[0][1:] == (2, 1.0, 1, 2.0, 2, 2) and cells[1][1:] == (2, 0.0, 1, 1.0, 0, 1), "cells_of: pairs in design order with n, mean and sum of both groups: %s" % cells)
    check(near(rr_of_cells(cells), 1.0 / 3.0) and signs(cells)["lt"] == ["AUDCAD", "EURCAD"] and signs(cells)["n"] == 2, "RR by hand: (1 + 0) / (2 + 1) = 1/3, both pairs lower")
    check(rr_of_cells([("A", 1, 0.0, 1, 0.0, 0, 0)]) is None and rr_of_cells([("A", 1, 1.0, 1, 0.0, 1, 0)]) == math.inf and rr_of_cells([]) is None, "RR: 0/0 undefined, R1 over a zero control is infinite, no cells undefined")
    eq = cells_of(mk("AUDCAD", [0, 0], [0]) + mk("EURCAD", [1], [1]) + mk("GBPCAD", [3], [1]), key_n365)
    sg = signs(eq)
    check(sg["eq"] == ["AUDCAD", "EURCAD"] and sg["gt"] == ["GBPCAD"] and sg["lt"] == [], "signs: 0 against 0 and 1 against 1 are equal, 3 against 1 is higher")
    check(holds_35a(0.85) and holds_35a(0.85 + 1e-12) and not holds_35a(0.8501) and not holds_35a(math.inf) and not holds_35a(None) and holds_35a(0.0), "holds_35a: 0.85 holds to 1e-9, 0.8501 does not, infinite and undefined do not")
    # the boundary through real counts: R1 mean 0.85 (17 in 20) over control mean 1
    b = mk("AUDCAD", [1] * 17 + [0] * 3, [1])
    check(holds_35a(rr_of(b, key_n365)) and not holds_35a(rr_of(mk("AUDCAD", [1] * 1701 + [0] * 299, [1]), key_n365)), "RR boundary through counts: 17 of 20 against 1 holds, 1701 of 2000 does not")
    # a cell missing one group is left out of both sums
    one_sided = mk("AUDCAD", [1, 1], [2]) + mk("EURCAD", [5, 5], [])
    check(len(cells_of(one_sided, key_n365)) == 1 and near(rr_of(one_sided, key_n365), 0.5), "cells_of: a pair without controls is left out of both sums")
    check(cells_of([_cand("AUDCAD", "r0", "r1_band1", 3, have=False), _cand("AUDCAD", "c0", "control", 1)], key_n365) == [], "cells_of: a candidate without a card has no value")
    # lopo
    lp = lopo(cands, key_n365)
    check([x[0] for x in lp][:2] == ["AUDCAD", "EURCAD"] and near(lp[0][1], 0.0) and near(lp[1][1], 0.5) and lp[0][3] is True and near(lp[2][1], 1.0 / 3.0), "lopo: without AUDCAD the ratio is 0/1 = 0, without EURCAD 1/2, without a pair that is not there 1/3")
    # permutation P
    allr0 = _world(r1=dict((s, [0] * 24) for s in PAIRS), ct=dict((s, [1] * 12) for s in PAIRS))
    p = perm_p(allr0, key_n365, 300, 5)
    check(p is not None and near(p, 1.0 / 301.0), "perm_p: R1 all zero against controls all one gives the floor 1/(B+1): %s" % p)
    flat = _world(r1=dict((s, [1] * 24) for s in PAIRS), ct=dict((s, [1] * 12) for s in PAIRS))
    check(near(perm_p(flat, key_n365, 300, 5), 1.0), "perm_p: identical counts give P = 1")
    check(perm_p(_world(), key_n365, 50, 5) is None and perm_p([], key_n365, 50, 5) is None, "perm_p: an undefined ratio has no P")
    check(perm_p(allr0, key_n365, 100, 5) == perm_p(allr0, key_n365, 100, 5), "perm_p: the seed makes it repeatable")
    rnd = np.random.default_rng(3)
    mixed = _world(r1=dict((s, list(rnd.integers(0, 3, 24))) for s in PAIRS), ct=dict((s, list(rnd.integers(0, 3, 12))) for s in PAIRS))
    pm = perm_p(mixed, key_n365, 400, 5)
    check(pm is not None and 0.0 < pm <= 1.0, "perm_p: a random world gives a probability")
    # the permutation P against the exact enumeration of all label assignments of one small pair
    import itertools

    def exact_p(r1_vals, ct_vals):
        vals = list(r1_vals) + list(ct_vals)
        n1 = len(r1_vals)
        obs = (sum(r1_vals) / float(n1)) / (sum(ct_vals) / float(len(ct_vals)))
        hit = tot = 0
        for idx in itertools.combinations(range(len(vals)), n1):
            a = [vals[i] for i in idx]
            b = [vals[i] for i in range(len(vals)) if i not in idx]
            den = sum(b) / float(len(b))
            r = (sum(a) / float(n1)) / den if den > 0 else math.inf
            tot += 1
            hit += 1 if r <= obs + 1e-9 else 0
        return hit / float(tot)
    for r1v, ctv in (([2, 0], [1, 1, 0]), ([0, 0], [1]), ([1, 0, 0], [2, 1]), ([3, 1], [1, 1, 1, 0]), ([2, 2], [3, 3, 3]), ([2, 1], [3, 3, 2])):
        got = perm_p(mk("AUDCAD", r1v, ctv), key_n365, 4000, 11)
        want = exact_p(r1v, ctv)
        check(abs(got - want) < 0.04, "perm_p: R1 %s controls %s: %.3f against the exact enumeration %.3f" % (r1v, ctv, got, want))
    # variants of the key
    long_ = [["2023-06-10T00:00:00", 400.0, 0], ["2023-09-10T00:00:00", 400.0, 0], ["2024-03-10T00:00:00", 400.0, 0]]
    c1 = _cand("AUDCAD", "r0", "r1_band1", 3, long_=long_)
    check(key_without_first(183)(c1) == 1 and key_without_first(100)(c1) == 2 and key_without_first(5)(c1) == 3 and key_without_half("2023H1")(c1) == 2 and key_without_half("2024H1")(c1) == 2 and key_without_half("2025H1")(c1) == 3,
          "key_without_first / key_without_half: opens before the cut (restart date + days) or in the skipped half-year are dropped")
    check(key_without_first(183)(_cand("AUDCAD", "r0", "r1_band1", 3, long_=long_, have=False)) is None and key_without_half("2024H1")(_cand("AUDCAD", "r0", "r1_band1", 3, long_=long_, have=False)) is None, "key_without_first / key_without_half: no card, no value")
    o = _cand("AUDCAD", "r0", "r1_band1", 0, o_n365=2, o_long=[["2022-09-01T00:00:00", 500.0, 0], ["2023-08-01T00:00:00", 500.0, 0]])
    check(key_old_n365(o) == 2 and key_old_from_restart(o) == 1 and key_old_n365(_cand("AUDCAD", "r0", "r1_band1", 0, have_old=False)) is None and key_old_from_restart(_cand("AUDCAD", "r0", "r1_band1", 0, have_old=False)) is None, "key_old_*: the 2022-start counts and the deletion variant")


def _t_segments(check, near):
    # pair AUDCAD: 2 R1 candidates, 2 controls.  Controls hold baskets opened in 2022H2 (2) and 2023H2 (1); R1 holds 2022H2 (1) and 2024H1 (1).
    def lg(*opens):
        return [[o, 400.0, 0] for o in opens]
    r1 = [_cand("AUDCAD", "r0", "r1_band1", o_long=lg("2022-09-01T00:00:00", "2024-02-01T00:00:00")), _cand("AUDCAD", "r1", "r1_band2", o_long=[]),
          _cand("EURCAD", "r2", "r1_band1", o_long=lg("2022-09-01T00:00:00"))]
    ct = [_cand("AUDCAD", "c0", "control", o_long=lg("2022-09-01T00:00:00", "2022-10-01T00:00:00", "2022-11-01T00:00:00")), _cand("AUDCAD", "c1", "control", o_long=[["2023-08-01T00:00:00", 365.0, 0]]),
          _cand("EURCAD", "c2", "control", o_long=lg("2022-09-01T00:00:00"))]
    bl = segment_blocks(r1 + ct, "o_long")
    d = dict(((b[0], b[1]), b[2:]) for b in bl)
    # AUDCAD: 2022H2: R1 1, ctrl 3 -> expected 2 * 3 / 2 = 3, excess 2; 2023H2: R1 0, ctrl 1 (a basket of exactly 365.0 days) -> expected 1, excess 1; 2024H1: R1 1, ctrl 0 -> expected 0, excess -1.
    # EURCAD: 2022H2: R1 1, ctrl 1 -> expected 1 * 1 / 1 = 1, excess 0
    check(set(d) == {("AUDCAD", "2022H2"), ("AUDCAD", "2023H2"), ("AUDCAD", "2024H1"), ("EURCAD", "2022H2")} and d[("AUDCAD", "2022H2")] == (1, 3.0, 3, 2.0) and d[("AUDCAD", "2023H2")] == (0, 1.0, 1, 1.0)
          and d[("AUDCAD", "2024H1")] == (1, 0.0, 0, -1.0) and d[("EURCAD", "2022H2")] == (1, 1.0, 1, 0.0), "segment_blocks by hand: %s" % d)
    sm = segment_summary(bl)
    # total net reduction = AUDCAD 2 x (4/2 - 2/2) = 2, EURCAD 1 x (1 - 1) = 0 -> 2 = 2 + 1 - 1 + 0
    check(near(sm["total"], 2.0) and near(sm["pos_sum"], 3.0) and [(b[0], b[1]) for b in sm["pos"]] == [("AUDCAD", "2022H2"), ("AUDCAD", "2023H2")], "segment_summary: the blocks add up to the sum of n_r1 x (control mean - R1 mean) = 2; the positive blocks, the largest first, without the zero block")
    check(near(sm["topk"][1], 1.0) and near(sm["topk"][2], 1.5) and near(sm["by_half"]["2022H2"][0], 2) and near(sm["by_half"]["2022H2"][1], 4.0) and near(sm["by_half"]["2022H2"][2], 4) and near(sm["by_half"]["2022H2"][3], 2.0), "segment_summary: top-1 share 100%, top-2 share 150% (negatives pull the total down), pooled by half")
    have_h = segment_blocks([_cand("AUDCAD", "r0", "r1_band1", 1, long_=lg("2024-02-01T00:00:00"), have_old=False), _cand("AUDCAD", "c0", "control", 1, long_=lg("2024-02-01T00:00:00"), have_old=False)], "long")
    old_h = segment_blocks([_cand("AUDCAD", "r0", "r1_band1", long_=[], o_long=lg("2022-09-01T00:00:00"), have=False), _cand("AUDCAD", "c0", "control", long_=[], o_long=lg("2022-09-01T00:00:00"), have=False)], "o_long")
    no_h = segment_blocks([_cand("AUDCAD", "r0", "r1_band1", 1, long_=lg("2024-02-01T00:00:00"), have=False), _cand("AUDCAD", "c0", "control", 1, long_=lg("2024-02-01T00:00:00"), have=False)], "long")
    check(len(have_h) == 1 and len(old_h) == 1 and no_h == [], "segment_blocks: the restart blocks need the restart cards, the 2022 blocks need the 2022-start cards, and nothing else")
    check(segment_summary([])["topk"][1] is None and segment_summary([])["total"] == 0, "segment_summary: no blocks, no shares")
    # a pair without controls contributes nothing
    check(segment_blocks([_cand("EURCAD", "r0", "r1_band1", o_long=lg("2022-09-01T00:00:00"))], "o_long") == [], "segment_blocks: a pair without a control group is left out")
    # the totals agree with the RR cells for the restart field as well
    w = _world(r1={"AUDCAD": [1] * 24}, ct={"AUDCAD": [2] * 12}, pairs=("AUDCAD",))
    sm2 = segment_summary(segment_blocks(w, "long"))
    check(near(sm2["total"], 24 * (2.0 - 1.0)), "segment_blocks on the restart field: the total is n_r1 x (control mean - R1 mean) = 24")
    L = segment_lines(r1 + ct, "o_long", "T")
    check(L[0] == "T" and any(x.startswith("  2022H2") for x in L) and any("k=1 100%, k=2 150%" in x for x in L) and any(x.startswith("  all") for x in L), "segment_lines: the title, a row per half-year, the totals, the top-k shares")
    check(halves_of(r1 + ct, "o_long") == ["2022H2", "2023H2", "2024H1"] and halves_of(r1 + ct, "long") == [], "halves_of: the half-years that hold a basket, per field")


def _t_score(check, near):
    import tempfile
    # (35) at its boundaries through the full item: 7 pairs, 24 R1 and 12 controls
    def world(r1_sum, ct_sum, lower_pairs=7):
        """each of the 7 pairs: 12 controls with ct_sum baskets in all; R1 with r1_sum baskets in all (24 candidates); pairs beyond lower_pairs get an R1 mean above the controls'."""
        r1, ct = {}, {}
        for i, s in enumerate(PAIRS):
            up = i >= lower_pairs
            a, b = (ct_sum * 2 + 2, ct_sum) if up else (r1_sum, ct_sum)
            r1[s] = [1] * a + [0] * (24 - a)
            ct[s] = [1] * b + [0] * (12 - b)
        return _world(r1, ct)
    # controls 6 per pair (mean 0.5), R1 10 per pair (mean 10/24 = 0.41667): ratio 0.8333
    it = item35(world(10, 6), 0, 200, 200)
    check(near(it["rr"], (10 / 24.0) / (6 / 12.0)) and it["hit_a"] is True and it["hit_b"] is True and len(it["signs"]["lt"]) == 7 and not it["incomplete"] and not it["thin"], "item35: ratio 0.833 and 7 of 7 lower is HIT in both halves")
    it = item35(world(11, 6), 0, 50, 50)
    check(near(it["rr"], (11 / 24.0) / 0.5) and it["rr"] > 0.85 and it["hit_a"] is False and it["hit_b"] is True, "item35: ratio 0.917 misses (35a), the sign still holds")
    it = item35(world(10, 6, lower_pairs=5), 0, 50, 50)
    check(len(it["signs"]["lt"]) == 5 and it["hit_b"] is True, "item35: exactly 5 lower pairs holds (35b)")
    it4 = item35(world(10, 6, lower_pairs=4), 0, 50, 50)
    check(len(it4["signs"]["lt"]) == 4 and it4["hit_b"] is False and "(35b)" in " and ".join(["(35b)"] if not it4["hit_b"] else []), "item35: 4 lower pairs misses (35b)")
    # undefined and infinite
    it0 = item35(_world(), 0, 50, 50)
    check(it0["rr"] is None and it0["hit_a"] is None and it0["hit_b"] is False and it0["signs"]["eq"] == list(PAIRS), "item35: no basket anywhere is undefined (NOT SCORABLE), every pair equal, the sign does not hold")
    check("NOT SCORABLE" in decision_lines(it0)[0], "decision: undefined says NOT SCORABLE and neither confirms nor withdraws")
    itinf = item35(_world(r1={"AUDCAD": [1] * 24}, ct={}), 0, 50, 50)
    check(itinf["rr"] == math.inf and itinf["hit_a"] is False, "item35: baskets in R1 and none in the controls is an infinite ratio and a MISS")
    # INCOMPLETE
    iti = item35(world(10, 6), 5, 50, 50)
    check(iti["incomplete"] is True and iti["hit_a"] is True and decision_lines(iti)[0].startswith("(35): PENDING") and word(iti["hit_a"], iti["incomplete"]) == "INCOMPLETE", "item35: missing cards keep the numbers and lose the word (PENDING)")
    # THIN
    thin4 = item35(_world(r1={"AUDCAD": [0] * 24}, ct={"AUDCAD": [1] * 4 + [0] * 8}, pairs=("AUDCAD",)), 0, 20, 20)
    thin5 = item35(_world(r1={"AUDCAD": [0] * 24}, ct={"AUDCAD": [1] * 5 + [0] * 7}, pairs=("AUDCAD",)), 0, 20, 20)
    check(thin4["thin"] is True and thin5["thin"] is False, "item35: 4 control baskets in all are THIN, 5 are not")
    thin = item35(_world(r1={"AUDCAD": [0] * 24}, ct={"AUDCAD": [1] + [0] * 11}, pairs=("AUDCAD",)), 0, 50, 50)
    check(thin["thin"] is True and thin["sum_ct"] == 1 and "THIN" in thin["va"] and item35(world(10, 6), 0, 50, 50)["thin"] is False, "item35: fewer than 5 control baskets in all is flagged THIN")
    # decisions
    dh = decision_lines(item35(world(10, 6), 0, 50, 50))
    dm = decision_lines(item35(world(11, 6), 0, 50, 50))
    db = decision_lines(item35(world(11, 6, lower_pairs=4), 0, 50, 50))
    check(dh[0].startswith("(35) HIT in both halves") and "stands" in dh[0] and dm[0].startswith("(35) MISS in (35a) the ratio") and "withdrawn" in dm[0] and "the other half held" in dm[0] and "(35a) the ratio and (35b)" in db[0], "decisions: HIT in both stands, a miss withdraws and names the half, both halves missed are both named")
    check(dh[-1].startswith("nothing here changes a champion"), "decisions: the closing line forbids a champion change and a search")
    # leave-one-pair-out flips: one pair carries everything
    carry = _world(r1={"AUDCAD": [0] * 24}, ct={"AUDCAD": [1] * 12})
    ic = item35([c for c in carry if c["sym"] == "AUDCAD"] + [c for s in PAIRS[1:] for c in _world(r1={s: [1] * 24}, ct={s: [1] * 12}, pairs=(s,))], 0, 50, 50)
    check(ic["hit_a"] is False and any("flips when one pair is left out: EURCAD, GBPCAD" in a for a in ic["alts_a"]), "item35: the leave-one-pair-out line names the pairs whose removal flips the verdict")
    allz = _world(r1=dict((s_, [0] * 24) for s_ in PAIRS), ct=dict((s_, [1] * 12) for s_ in PAIRS))
    itz = item35(allz, 0, 20, 200)
    check(any("permutation P (one-sided, ratio as low as observed, 200 permutations, seed 6162): 0.0050" in a for a in itz["alts_a"]) and itz["hit_a"] is True and itz["hit_b"] is True, "item35: the permutation P is in the report (1/201 at the floor)")
    thin_hit = {"hit_a": True, "hit_b": True, "incomplete": False, "thin": True, "rr": 0.5}
    check("THIN: read it as a sign, not as a size" in decision_lines(thin_hit)[0] and "THIN" not in decision_lines(dict(thin_hit, thin=False))[0], "decision: a HIT on few control baskets is read as a sign, not as a size")
    lg3 = lambda *opens: [[o, 400.0, 0] for o in opens]                                            # noqa: E731
    before, after = "2022-09-01T00:00:00", "2024-02-01T00:00:00"
    cs3 = [_cand("AUDCAD", "r0", "r1_band1", 1, long_=lg3(after), o_n365=2, o_long=lg3(before, after)), _cand("AUDCAD", "r1", "r1_band2", 0, long_=[], o_n365=2, o_long=lg3(before, after)),
           _cand("AUDCAD", "c0", "control", 2, long_=lg3(after, after), o_n365=4, o_long=lg3(before, after, after, after))]
    cl = contrast_lines(cs3)
    check("RR 0.500" in cl[1] and "RR 0.333" in cl[2] and "RR 0.250" in cl[3] and cl[1].startswith("  2022 start (") and "DELETION" in cl[2] and cl[3].startswith("  RESTART"), "contrast_lines: the 2022 start 0.500, its deletion variant 0.333 and the restart 0.250 on the same three candidates: %s" % cl[1:4])
    tbl = candidates_table([{"sym": "AUDCAD", "name": "r0", "stratum": "r1_band1"}], {("AUDCAD", "r0"): {"long": [["2024-02-01T00:00:00", 400.0, 0]], "n365": 1, "crit": {}}}, {("AUDCAD", "r0"): {"long": [["2022-09-01T00:00:00", 400.0, 0]], "n365": 1}})
    check(tbl[0]["long"] == [["2024-02-01T00:00:00", 400.0, 0]] and tbl[0]["o_long"] == [["2022-09-01T00:00:00", 400.0, 0]] and tbl[0]["have"] is True and tbl[0]["have_old"] is True, "candidates_table: the cycle lists of both starts are carried")
    # the reproduction line of the red team's number: 2/3 over 1 is 0.667 (YES), 0.6 is not
    def old_world(r1_old, ct_old):
        return [_cand("AUDCAD", "r%d" % i, "r1_band1", 0, o_n365=n) for i, n in enumerate(r1_old)] + [_cand("AUDCAD", "c%d" % i, "control", 0, o_n365=n) for i, n in enumerate(ct_old)]
    yes = chr(10).join(contrast_lines(old_world([1, 1, 0], [1])))
    no = chr(10).join(contrast_lines(old_world([3, 3, 0], [5])))
    check("reproduction of the red team's 0.667: YES" in yes and "reproduction of the red team's 0.667: NO" in no, "contrast_lines: the reproduction line says YES at 0.667 (to three decimals) and NO at 0.4")
    # report
    cands = world(10, 6)
    for c in cands:
        c["long"] = [["2024-03-01T00:00:00", 400.0, 0]] * c["n365"]
        c["o_long"] = [["2022-09-01T00:00:00", 500.0, 0]] * 2
        c["o_n365"] = 2
        c["passed"] = False
        c["passed_nm"] = True
    meta = {"when": "24.10.2026 12:00", "md5": "abc", "judge": "jv", "plan_sha": "psha", "monster": "AUDCAD 2023-01-26 before; NZDCHF 2024-08-05 INSIDE"}
    rows = [{"sym": c["sym"], "name": c["name"], "stratum": c["stratum"]} for c in cands]
    units = {}
    for c in cands:
        u = {"passed": False, "crit": {"window_days": True, "has_monster": False, "both_legs": True, "no_dead_side": True, "finite_deposit": True, "validator_clean": True}, "hard_fail": ["has_monster"], "stopped": False,
             "n365": c["n365"], "n180": c["n365"], "stuck": 0.0, "n_cyc": 100, "long": c["long"], "window_ok": True, "core8": EXPECT_CORE, "seconds": 100.0, "peak_memory_mb": 8000.0,
             "income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}
        units[(c["sym"], c["name"])] = u
    olds = dict(((c["sym"], c["name"]), {"n365": 2, "n180": 2, "stuck": 0.0, "long": [["2022-09-01T00:00:00", 500.0, 0]] * 2}) for c in cands)
    data = {"rows": rows, "units": units, "olds": olds, "missing": 0, "old_missing": 0, "window_bad": 0}
    text = make_report(data, 30, lambda a, b: "tie", meta, 30)
    lines = text.splitlines()
    check(lines[0].startswith("T-616 S1m: prediction (35)") and lines[1].startswith(PROV + ": written 24.10.2026 12:00 (by date) by `python -X utf8 scripts/t616_restart.py --score`"), "report: the title and the provenance line start with the Cyrillic word")
    check("(35a) HIT:" in text and "(35b) HIT:" in text and "DECISION as written in redteam_1024:" in text and "SEGMENTS OF THE RESTART" in text and "SEGMENTS OF THE 2022 START" in text, "report: both halves, the decision, both segment tables")
    check("DOCUMENTS: restart cards 252 read, 0 missing or unreadable, 0 without a passport verdict; 2022-start cards 252 read, 0 missing" in text and "stopped out: 0" in text, "report: the documents line counts the cards")
    check("THE SAME STATISTIC ON THE SAME CANDIDATES, BY START" in text and "DELETION variant" in text and "reproduction of the red team's 0.667: NO" in text and "without the baskets opened in the first 183 days" in text, "report: the contrast by start, the deletion variant, the reproduction line and the first-183-days variant")
    check("LITERAL pass rate" in text and "LITERAL PASSPORT PASSERS ONLY" in text and "PASSERS OF THE FIVE OTHER HARD CRITERIA" in text and text.count("ГРАНИЦА КОРПУСА") >= 3 and "DEBT: no MT5 Tester reconciliation of these cards - owner T-243" in text, "report: the literal and the five-criteria passport, the typed caveats with an owner")
    check("trades" in text and "d closed" in text and "d endmark" in text and "d floor" in text, "report: the paired money table carries closed profit, end mark and floor apart and a trades column")
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    check(not [ch for ch in text if ch in glyphs], "report: no typographic math glyph in the rendered report")
    units3 = dict(units)
    for k_ in list(units3)[:3]:
        units3[k_] = dict(units3[k_], passed=None, stopped=True)
    text3 = make_report(dict(data, units=units3), 20, lambda a, b: "tie", meta, 20)
    check("3 without a passport verdict" in text3 and "stopped out: 3" in text3 and "(35a) HIT:" in text3, "report: cards without a verdict and stopped-out cards are counted, and the item is still scored when the cards are all there")
    # the report with missing cards is INCOMPLETE
    data2 = dict(data, units=dict(list(units.items())[:200]), missing=52)
    text2 = make_report(data2, 20, lambda a, b: "tie", meta, 20)
    check("(35a) INCOMPLETE:" in text2 and "(35): PENDING" in text2 and "200 read, 52 missing" in text2, "report: missing cards make both halves INCOMPLETE and the decision PENDING")
    # cmd_score writes the file and prints the text
    import contextlib
    with tempfile.TemporaryDirectory() as td:
        keep = globals()["plan_sha"]
        out = os.path.join(td, "s.txt")
        try:
            globals()["plan_sha"] = lambda path=None: "psha"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cmd_score(out, 20, lambda m: None, data, 20, "stub monster dates")
        finally:
            globals()["plan_sha"] = keep
        check(rc == 0 and io.open(out, encoding="utf-8").read().startswith("T-616 S1m: prediction (35)") and "(sha256 psha)" in io.open(out, encoding="utf-8").read(), "cmd_score: writes the report where asked and carries the plan hash")
    # candidates_table
    tbl = candidates_table(rows[:2], {(rows[0]["sym"], rows[0]["name"]): units[(rows[0]["sym"], rows[0]["name"])]}, {})
    check(tbl[0]["have"] is True and tbl[0]["passed"] is False and tbl[0]["passed_nm"] is True and tbl[0]["yearly"] == 0.5 and tbl[1]["have"] is False and tbl[1]["yearly"] is None and tbl[0]["have_old"] is False, "candidates_table: a present card carries its passport split and money, a missing one is empty")
    check(is_r1({"stratum": "r1_band2"}) and not is_r1({"stratum": "control"}), "is_r1: the three bands")


def _t_load(check, near):
    import tempfile
    draws = dict((s, S2._fake_draw(s)) for s in PAIRS)
    plan = build_plan(draws)
    rows = plan["rows"][:4]
    with tempfile.TemporaryDirectory() as td:
        loaded = []

        finder_calls = []

        def finder(sym, name, cat=None):
            finder_calls.append((name, cat))
            return None if name == rows[1]["name"] else os.path.join(cat or "", sym, name + ".json")

        def loader(p, sym, name, cfg, old):
            loaded.append((name, old))
            return None if name == rows[2]["name"] and old else {"sym": sym, "name": name, "window_ok": name != rows[3]["name"] or old, "old": old}
        d = load_all(lambda m: None, rows, draws, finder, loader)
        check(sorted(k[1] for k in d["units"]) == sorted([rows[0]["name"], rows[2]["name"], rows[3]["name"]]) and d["missing"] == 1 and d["window_bad"] == 1 and sorted(k[1] for k in d["olds"]) == sorted([rows[0]["name"], rows[3]["name"]]) and d["old_missing"] == 2,
              "load_all: present, missing and window-bad restart cards; the 2022-start cards counted apart")
        check((rows[0]["name"], False) in loaded and (rows[0]["name"], True) in loaded and (rows[0]["name"], CATALOG) in finder_calls and (rows[0]["name"], OLD_CATALOG) in finder_calls and loaded.index((rows[0]["name"], False)) < loaded.index((rows[0]["name"], True)),
              "load_all: both cards of a candidate are read, the restart one from the restart catalog and the 2022-start one from the S2 catalog")
        bad = [dict(rows[0], cfg_sha="0" * 16)]
        try:
            load_all(lambda m: None, bad, draws, finder, loader)
            refused = False
        except SystemExit:
            refused = True
        check(refused, "load_all: a draw file edited after the plan was written is refused")


def _t_mini(check, near):
    import tempfile
    t0 = time.time() - 7200.0                       # the fake clock lives in the real past: the card files written by the test (real mtime) are younger than the recorded starts
    import datetime as dt
    draws = dict((s, S2._fake_draw(s)) for s in PAIRS)
    plan = build_plan(draws)
    rows = plan["rows"]
    picked = S2.pick_mini(rows, MINI_PAIR, MINI_PICK)
    names = [r["name"] for _t, r in picked]
    core = EXPECT_CORE + "a" * 56
    end_ep = epoch_of(WINDOW[1]) + 8 * 3600

    def cycles_for(k):
        base = [_syn_cycle("2023-06-01T00:00:07", 3)] + [_syn_cycle("2024-01-01T00:00:00", 20 + k, profit=float(k + i)) for i in range(60 + 10 * k)]
        op = _syn_cycle("2025-01-01T00:00:00", 10, closed=False)
        op["lifetime_hours"] = (end_ep - epoch_of("2025-01-01T00:00:00")) / 3600.0
        return base + [op]

    def old_cycles(k):
        return [_syn_cycle("2022-06-01T00:00:07", 3), _syn_cycle("2022-07-01T00:00:00", 400.0), _syn_cycle("2023-08-01T00:00:00", 400.0), _syn_cycle("2024-08-01T00:00:00", 400.0)] + [_syn_cycle("2022-07-01T00:00:00", 20, profit=float(i)) for i in range(150 + 5 * k)]
    cert = {"passed": False, "hard_fail": ["has_monster"], "warn": [], "side_class": "two", "criteria": dict((k, {"ok": k != "has_monster", "note": "n"}) for k in _hard_criteria())}
    mon = {"income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}

    class World:
        def __init__(self, td, mem=190.0, check_rc=0, tamper=None, fail_tag=None, ticks=100_000_000, step=30.0):
            self.td, self.log, self.mem, self.dispatched, self.t, self.step = td, [], mem, [], t0, step
            self.cat, self.old = os.path.join(td, "cat"), os.path.join(td, "old")
            self.tamper, self.fail_tag, self.ticks, self.cards = tamper or {}, fail_tag, ticks, {}
            os.makedirs(os.path.join(self.old, MINI_PAIR), exist_ok=True)
            for k, n in enumerate(names):
                self.write(os.path.join(self.old, MINI_PAIR, n + ".json"), _syn_card(old_cycles(k), window=OLD_WINDOW, ticks=132_000_000, total_s=400.0, peak=10000.0, captured="2026-10-23T21:00:00+00:00"))
            self.env = Env(out=self.log.append, state_path=os.path.join(td, "st.json"), mini_report=os.path.join(td, "mini.txt"), catalog=self.cat, old_catalog=self.old, load_plan=lambda p: plan, draws=lambda: draws,
                           lint=lambda p, d: {"problems": [], "n": 252}, local_core=lambda: core, check_code=lambda farm: check_rc, wait_for_memory=self.wait, run_leg=self.run_leg, farm=object(),
                           read_card=lambda p: self.cards[p], fp_for=lambda cfg, d_to: "FPX", judge=lambda *a, **k: cert, money_fn=lambda c_: mon, cell_fn=lambda c_: dict(mon), clock=self.clock, tree_digest=lambda: "tree0")

        def write(self, path, card):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with io.open(path, "w", encoding="utf-8") as f:
                f.write("{}")
            self.cards[path] = card

        def clock(self):
            self.t += self.step
            return self.t

        def wait(self, farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None):
            return (self.mem >= min_gb), self.mem

        def run_leg(self, sym, jobs, workers, log):
            self.dispatched.append((sym, sorted(jobs), workers, self.mem))
            (name,) = list(jobs)
            k = names.index(name)
            tag = "M%d" % (k + 1)
            if tag == self.fail_tag:
                return 2
            kw = dict(cycles=cycles_for(k), ticks=self.ticks, sha="covering:TAPE1:2023-06-01..2026-07-15", core=core, captured=dt.datetime.fromtimestamp(self.t + 5, dt.timezone.utc).isoformat(), fp="FPX", total_s=300.0, peak=9000.0)
            kw.update(self.tamper.get(tag, {}))
            self.write(os.path.join(self.cat, sym, name + ".json"), _syn_card(**kw))
            return 0
    # dry
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        check(cmd_mini(True, False, 6.0, w.env) == 0 and not w.dispatched and any("M1=" in x for x in w.log) and len([x for x in w.log if x.startswith("  M")]) == 3, "mini --dry: names the three jobs, dispatches nothing")
    # the whole flow, one at a time
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        rc = cmd_mini(False, False, 6.0, w.env)
        check(rc == 0 and [d[1] for d in w.dispatched] == [[n] for n in names] and all(d[0] == MINI_PAIR and d[2] == 1 for d in w.dispatched), "mini: three single-job dispatches, one at a time, one worker (%s)" % [(d[0], len(d[1]), d[2]) for d in w.dispatched])
        text = io.open(w.env.mini_report, encoding="utf-8").read()
        st = read_json_or_none(w.env.state_path)
        check(st["ok"] is True and set(st["tags"]) == {"M1", "M2", "M3"} and all(v["mem_gb"] == 190.0 and v["started_epoch"] > t0 and v["wall_min"] > 0 and v["rc"] == 0 for v in st["tags"].values()), "mini: the state records each start, the memory reading and the wall time")
        check("baskets of 365 days or more: restart 1, the 2022-start card 3 (of them opened on or after 2023-06-01: 2); stuck days: restart 380, 2022-start 660; cycles 62 against 154" in text, "mini report: the basket counts of both starts, the ones opened after the restart date, the stuck days and the cycle counts")
        check("MINI-RUN VERDICT: OK - 3 of 3 candidates pass every check" in text and "FOUND IN THE RUN, NOT PREDICTED" in text and "composite 'covering:" in text and text.splitlines()[1].startswith(PROV + ": written") and "WALL TIME per job" in text and "convergence onto the 2022-start path" in text and "baskets of 365 days or more: restart" in text,
              "mini report: verdict OK, the provenance word, wall time per job, the convergence and basket lines")
        check("PREDICTION (in this script before the first farm job" in text and "MemAvailable at the start: 190.0 GB" in text and "closed profit 4, end mark 6, floor 5" in text, "mini report: the prediction text, the memory reading and the money line")
        n = len(w.dispatched)
        rc2 = cmd_mini(False, False, 6.0, w.env)
        check(rc2 == 0 and len(w.dispatched) == n and sum(1 for x in w.log if "already written after the recorded start" in x) == 3, "mini: a second call does not start the cards again (born after the recorded start) and judges them again")
        rc3 = cmd_mini(False, True, 6.0, w.env)
        check(rc3 == 0 and len(w.dispatched) == n, "mini --judge-only: judges the recorded call without a farm")
        st_partial = read_json_or_none(w.env.state_path)
        st_partial["tags"].pop("M3")
        write_json(w.env.state_path, st_partial)
        check(cmd_mini(False, True, 6.0, w.env) == 2 and any("no recorded start" in x for x in w.log), "mini --judge-only: one start of three missing from the record is exit 2")
    # judge-only without a record, and a card with no recorded start
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        check(cmd_mini(False, True, 6.0, w.env) == 2 and any("no recorded start" in x for x in w.log), "mini --judge-only: nothing recorded is exit 2")
        w.write(os.path.join(w.cat, MINI_PAIR, names[0] + ".json"), _syn_card(cycles_for(0)))
        check(cmd_mini(False, False, 6.0, w.env) == 2 and not w.dispatched and any("without a recorded start" in x for x in w.log), "mini: a card that exists without a recorded start is refused (its birth cannot be shown)")
    # memory gate and code gate
    with tempfile.TemporaryDirectory() as td:
        w = World(td, mem=40.0)
        check(cmd_mini(False, False, 0.0, w.env) == 3 and not w.dispatched and any("M1 not started: MemAvailable 40.0 GB" in x for x in w.log), "mini: 40 GB refuses with exit 3 before the first job")
        w2 = World(td, check_rc=1)
        check(cmd_mini(False, False, 6.0, w2.env) == 4 and not w2.dispatched, "mini: a failing check-code is exit 4")
    # memory drops between jobs
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        seq = iter([200.0, 200.0, 20.0])

        def wait_seq(farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None):
            g = next(seq)
            w.mem = g
            return g >= min_gb, g
        w.env.wait_for_memory = wait_seq
        rc = cmd_mini(False, False, 0.0, w.env)
        st = read_json_or_none(w.env.state_path)
        check(rc == 3 and len(w.dispatched) == 2 and "M3" not in st["tags"] and st["ok"] is False, "mini: the memory gate is asked before EACH job; the third does not start when the farm is full")
    # a failing job
    with tempfile.TemporaryDirectory() as td:
        w = World(td, fail_tag="M2")
        check(cmd_mini(False, False, 6.0, w.env) == 2 and len(w.dispatched) == 2 and any("mini job M2 FAILED" in x for x in w.log), "mini: a failed job stops the flow with exit 2")
    # tampered cards fail named checks
    with tempfile.TemporaryDirectory() as td:
        w = World(td, tamper={"M1": {"ticks": 132_000_000}})
        rc = cmd_mini(False, False, 6.0, w.env)
        text = io.open(w.env.mini_report, encoding="utf-8").read()
        check(rc == 1 and "NOT OK" in text and "FAIL tick_count is 0.60..0.90" in text and read_json_or_none(w.env.state_path)["ok"] is False, "mini: a card on the old tick count (the start did not move) fails the mini-run and --run stays refused")
    with tempfile.TemporaryDirectory() as td:
        w = World(td, tamper={"M2": {"sha": "covering:OTHERTAPE:2023-06-01..2026-07-15"}})
        check(cmd_mini(False, False, 6.0, w.env) == 1 and "FAIL the SAME tape file" in io.open(w.env.mini_report, encoding="utf-8").read(), "mini: another tape file fails")
    # a passport that does not fail has_monster on AUDCAD is flagged (the prediction of the structural zero)
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        w.env.judge = lambda *a, **k: dict(cert, passed=True, criteria=dict((k_, {"ok": True, "note": "n"}) for k_ in _hard_criteria()))
        check(cmd_mini(False, False, 6.0, w.env) == 1 and "FAIL the literal passport is False" in io.open(w.env.mini_report, encoding="utf-8").read(), "mini: a literal pass on AUDCAD contradicts the structural zero and is named")
    # a literal pass that does not come from a failing has_monster contradicts the structural zero on AUDCAD
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        crit_other = dict((k_, {"ok": k_ != "no_dead_side", "note": "n"}) for k_ in _hard_criteria())
        w.env.judge = lambda *a, **k: dict(cert, passed=False, hard_fail=["no_dead_side"], criteria=crit_other)
        check(cmd_mini(False, False, 6.0, w.env) == 1 and "FAIL the literal passport is False" in io.open(w.env.mini_report, encoding="utf-8").read(), "mini: a literal False that does not come from has_monster contradicts the structural zero")
    # a missing 2022-start card
    with tempfile.TemporaryDirectory() as td:
        w = World(td)
        os.remove(os.path.join(w.old, MINI_PAIR, names[1] + ".json"))
        check(cmd_mini(False, False, 6.0, w.env) == 1 and "the 2022-start card of the same candidate exists" in io.open(w.env.mini_report, encoding="utf-8").read(), "mini: a missing 2022-start card cannot be compared and fails")
    # the wall bar: exactly 12 minutes per job is a HIT, 12.2 a MISS (a prediction miss, not a pipeline failure)
    with tempfile.TemporaryDirectory() as td:
        w = World(td, step=720.0)
        rc = cmd_mini(False, False, 6.0, w.env)
        text = io.open(w.env.mini_report, encoding="utf-8").read()
        check(rc == 0 and "M1 12.0, M2 12.0, M3 12.0 against the prediction of at most 12 minutes each: HIT" in text, "mini: 12.0 minutes per job is a HIT of the wall prediction: %s" % [x for x in text.splitlines() if x.startswith("WALL")])
    with tempfile.TemporaryDirectory() as td:
        w = World(td, step=732.0)
        rc = cmd_mini(False, False, 6.0, w.env)
        text = io.open(w.env.mini_report, encoding="utf-8").read()
        check(rc == 0 and "at most 12 minutes each: MISS" in text and "MINI-RUN VERDICT: OK" in text, "mini: 12.2 minutes per job is a MISS of the wall prediction and does not fail the pipeline")
    with tempfile.TemporaryDirectory() as td:
        w = World(td, mem=65.0)
        check(cmd_mini(False, False, 0.0, w.env) == 3 and not w.dispatched, "mini: 65 GB is under the bar of 70")
    res1 = [{"tag": "M1", "pair": "AUDCAD", "stratum": "control", "name": "n", "S": 1.0, "ok": True, "checks": [], "info": []}]
    info1 = {"pair": MINI_PAIR, "when": "x", "md5": "m", "run_path_fp": "r", "plan_sha": "p", "started": "00:00:00", "wall_min": 10.0, "core": EXPECT_CORE + "a" * 56, "judge_version": "j", "tree": "t", "ok": True, "pre": "p",
             "mem": {"M1": 190.0, "M2": 190.0}, "wall": {"M1": 5.0, "M2": 13.0}}
    check("M1 5.0, M2 13.0 against the prediction of at most 12 minutes each: MISS" in render_mini(res1, info1) and "M1 5.0, M2 6.0 against the prediction of at most 12 minutes each: HIT" in render_mini(res1, dict(info1, wall={"M1": 5.0, "M2": 6.0})), "render_mini: ONE slow job is a MISS of the wall prediction")
    # mini_gate and render
    check(mini_gate([{"ok": True}] * 3, picked) and not mini_gate([{"ok": True}] * 2, picked) and not mini_gate([{"ok": True}, {"ok": False}, {"ok": True}], picked), "mini_gate: every picked candidate must have a result and pass")
    check(money_line(None) == "no hourly curves" and money_line(mon).startswith("closed profit 4, end mark 6, floor 5, yearly ratio 0.5000, trades 12"), "money_line: a missing leg and a measured one")


def _t_misc(check, near):
    import tempfile
    # the glyph / lint checks on this very file
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    border = "".join(chr(c) for c in (0x413, 0x420, 0x410, 0x41D, 0x418, 0x426, 0x410, 0x20, 0x41A, 0x41E, 0x420, 0x41F, 0x423, 0x421, 0x410))
    check(all(border in x or "DEBT" in x for x in CAVEATS) and any(x.startswith("DEBT") and "T-243" in x and "T-155" in x for x in CAVEATS) and sum(1 for x in CAVEATS if border in x) == 3, "caveats: every one is typed (the limit-of-the-corpus words or a DEBT with its owning tasks)")
    check(RT_REF == (0.667, 6, 1, 0), "the red team's published reference for ours is 0.667 with 6 / 1 / 0 pairs")
    # monster_text names every pair (the champion judge may not have the tape on a bare checkout: the text is then 'not computed')
    dates = {"AUDCAD": "2023-01-26", "NZDCHF": "2024-08-05", "GBPCHF": None}
    mt = monster_text(lambda s_, span: dates.get(s_, "2022-10-01"))
    check(all(s in mt for s in PAIRS) and "NZDCHF 2024-08-05 INSIDE" in mt and "AUDCAD 2023-01-26 before" in mt and "GBPCHF None before" in mt and "EURCAD 2022-10-01 before" in mt, "monster_text: every pair against the window start, INSIDE only from the start on: %s" % mt)
    check(monster_text(lambda s_, span: 1 / 0).startswith("not computed (ZeroDivisionError)"), "monster_text: a failing source is 'not computed', never a crash")
    # Env defaults are the real glue (not called here)
    e = Env()
    check(e.plan_path == PLAN_FILE and e.state_path == STATE_FILE and e.catalog == CATALOG and e.old_catalog == OLD_CATALOG and e.mini_report == MINI_REPORT and e.run_leg is run_leg and e.lint is lint_real, "Env: the defaults are this script's paths and functions")
    e2 = Env(catalog="/x")
    check(e2.catalog == "/x" and e2.path_of("AUDCAD", "n") is None, "Env: a keyword replaces a field; a card that is not there has no path")
    check(e.get_farm() is e.get_farm(), "Env.get_farm: one farm object per environment")
    # the stats of `contrast_lines` and `pass_lines` on a tiny world run without the farm
    c = _world()
    check(contrast_lines(c)[0].startswith("THE SAME STATISTIC ON THE SAME CANDIDATES") and len(pass_lines([dict(x, passed=False, passed_nm=True) for x in c], "stub")) > 5, "contrast_lines / pass_lines: render on a calm world")


def _t_main(check, near):
    names = ("cmd_run", "cmd_mini", "cmd_score", "cmd_plan", "cmd_check_plan", "cmd_progress")
    keep = dict((k, globals()[k]) for k in names)
    calls = []
    try:
        for k in names:
            globals()[k] = (lambda tag: lambda *a, **kw: calls.append((tag,) + a) or 0)(k)
        main(["--run"])
        main(["--run", "--workers", "4", "--only", "audcad, eurcad", "--wait-hours", "2", "--dry"])
        main(["--mini"])
        main(["--mini", "--dry", "--judge-only", "--wait-hours", "0.5"])
        main(["--score", "--boot", "50"])
        main(["--score", "--write"])
        main(["--plan"])
        main(["--plan", "--write"])
        main(["--check-plan"])
        main(["--progress"])
    finally:
        for k, v in keep.items():
            globals()[k] = v
    want = [("cmd_run", 16, None, 6.0, False), ("cmd_run", 4, ["AUDCAD", "EURCAD"], 2.0, True), ("cmd_mini", False, False, MINI_WAIT_H), ("cmd_mini", True, True, 0.5), ("cmd_score", None, 50), ("cmd_score", True, 2000),
            ("cmd_plan", None), ("cmd_plan", True), ("cmd_check_plan",), ("cmd_progress",)]
    check(calls == want, "main: the arguments reach the commands with their defaults (run waits 6 hours, mini waits V.MINI_WAIT_H, workers 16): %s" % calls)


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t616_restart self-test: a process start (ssh / engine) was attempted")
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
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):                              # the commands under test print their reports; only the failed checks are shown
        for fn in (_t_basics, _t_plan, _t_run, _t_birth, _t_units, _t_stats, _t_segments, _t_score, _t_load, _t_mini, _t_misc, _t_main):
            try:
                fn(check, near)
            except Exception as e:                                               # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
                import traceback
                bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t616_restart self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t616_restart: OK (%.1f s: the plan and its lint against the S2 plan, the leg run with a stub dispatch on the restart window, the memory and code gates, the mini-run flow one job at a time with every birth check, "
          "the unit and its cache, the ratio and the sign at their boundaries, the permutation P, leave-one-pair-out, the segment decomposition by hand, the contrast by start, the passport split, the report and its INCOMPLETE form)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--write", nargs="?", const=True, default=None)
    ap.add_argument("--check-plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--judge-only", action="store_true")
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    ap.add_argument("--only", default="")
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--boot", type=int, default=BOOT_N)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan(a.write)
    if a.check_plan:
        return cmd_check_plan()
    if a.mini:
        return cmd_mini(a.dry, a.judge_only, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.run:
        only = [s.strip().upper() for s in a.only.split(",") if s.strip()]
        return cmd_run(a.workers, only or None, RUN_WAIT_H if a.wait_hours is None else a.wait_hours, a.dry)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(a.write, a.boot)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
