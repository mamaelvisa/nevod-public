#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the tables below compare a STRATUM of candidates (R1, or the G2 passers) with the other candidates of the SAME draw, pair by pair: the candidates are different configs drawn from one distribution, not arms of one control card, so scripts/verdict_table.py (one 'control' row and arms against it) cannot take them; each table is PAIRED (a stratum against its own draw on the same tape, the pair is the unit), DECOMPOSED (closed profit and end mark apart, floor apart, differences and never ratios across negative medians) and carries a trades column
"""T-613 STAGE 2: THE CURRENT REGIME of the 252 candidates of S1a on OUR tape (2022-06-01..2026-07-15) on the farm: the plan, the judged mini-run, the run, the structural passport and the scorer.

The stage is designed in docs/tasks.yaml T-613 (accept (3), predict_1019s1 items (12) and (13), predict_1024s2 with the definition of G2 and items (14)-(16), word_1024s2).  Those texts were WRITTEN before any stage-2
run and are not edited here.  This module BUILDS the farm job plan, JUDGES a mini-run, RUNS the 252 cards through the farm job server, JUDGES each card with the project's own passport function and SCORES (12)-(16) by their text.

DEFINITIONS (fixed before any stage-2 number existed)
  CANDIDATES   the 252 of S1a: per pair (AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY) 12 controls + 24 R1 candidates in three dose bands (logs/t613/fresh1019_<SYM>.json, the 'stratum' map of each file).
  THE CARD     one card per candidate on our tape, run_catalog/T613_S2/<SYM>/<name>.json: the champion's card config with the candidate's patch and the BOOK PAD (the 'padded' config of the draw file, exactly the config
               t509_rank_transfer.farm_jobs ships: spread_pad_pips = t215_realmoney.book_pad), ONE world, the flags t215_realmoney.flags_for('control'), the dispatch of t613_stage1.cmd_ours_farm (a copy of
               t514_lever_tournament.farm_ours).  A card of this catalog exists only if the farm computed it: the catalog is NEW (the study input_fp holds no core, so a re-used directory would match silently).
  PASSPORT     champion_judge.judge_card(card, SYM, 'lab-4y', card_ref=name) - the function t274_honest_pool.passport_of / t359 / t363 call and the certificates of t215_certify_catalog are written with.  Thresholds
               are POLICY['lab-4y'] of champion_judge (JUDGE_VERSION in the report): window_days >= 1000, has_monster, both_legs, no_dead_side (no basket longer than 180 days, none older than 180 days open at the
               edge), finite_deposit (the card carries --reference-deposit and no stop-out), validator_clean; axes_live and costs_on are soft (WARN).  STRUCTURAL, not money.  A study card of the farm carries no
               'config' of its own (the optimizer cards the judge was written for do): the job's config is INJECTED into a copy of the card, as the T-214 re-selection driver does - without it validator_clean
               would validate the defaults and a one-sided config would be judged as a two-sided one.  A judge that raises is 'not computed' (None, the item is INCOMPLETE), never a silent failure.
  MONEY        the lab view of t514_lever_tournament.cell_metric (T8.measure over adjusted_leg), income split into closed profit and END MARK apart, floor apart, yearly ratio = income per year over the floor, trades.
  HANG-FREE    the stage-1 unit of the S1a history documents (logs/t614_farm_pool/s1a through t613_stage1.load_unit): no cycle of 365 days or more, an open cycle at its age at the tape end (lifetime_hours / 24 >= 365).
  G2           PASSPORT AND hang-free on the TRAIN era (predict_1024s2); directions: train early -> judge on mid, train mid -> judge on early; the unit of the verdict is the pair; no money ranking is performed.
  THIN         fewer than 5 candidates in a group of a pair: the number is printed with a star and is not a finding.

READINGS FIXED BEFORE ANY STAGE-2 NUMBER (the prediction texts are ambiguous in these places; both readings are printed, the verdict is on the first)
  (12) pooled over the pairs: passers / candidates of the R1 stratum (168) against the same for the controls (84); equal rates are a HIT ('at least equal').  Per pair and per band printed.
  (13) per pair: the median yearly ratio of the R1 PASSERS against the median of ALL the pair's controls (the literal 'the controls' median'); the alternative reading (against the control passers) is printed beside it.
       'Not below' is the literal inequality (equal medians hold).  A pair without an R1 passer, or without a defined median, does not hold.
  (14) the shares are pooled over the pairs (counts added), as the stage-1 'pooled' lift is; the pair-standardised form is printed beside it.  A zero share in the comparison group with a positive one in G2 is an
       infinite lift (a HIT, flagged); both zero, or an empty group, is undefined and does NOT show a lift (a MISS, flagged).  Also printed: the same lift inside R1 only and inside the controls only (transfer 'beyond
       the rule R1 itself').
  (15) per direction at least 4 pairs hold at least 5 G2 passers of their 36 candidates, in BOTH directions; the stricter reading (a pair must hold in both directions) is printed beside it.
  (16) per direction the pairs where the median yearly ratio of G2 is not below the median of the passport passers outside G2 (both groups non-empty); at least 4 of 7 in each direction.  Information only.
  Candidate-level bootstrap intervals (resampling candidates inside pair and stratum class, seed BOOT_SEED) are printed for (12) and (14); the verdict is the point estimate, as the prediction words it.

COMMANDS
    python -X utf8 scripts/t613_stage2.py --self-test
    python -X utf8 scripts/t613_stage2.py --plan [--write logs/t613/plan_s2.json]   # the 252 jobs from the draw files; lint (champion of today, padded = champion + patch, book pad, validate(), strata, S1a keys)
    python -X utf8 scripts/t613_stage2.py --check-plan                               # the lint of the written plan
    python -X utf8 scripts/t613_stage2.py --mini [--dry|--judge-only]                # the judged mini-run: ONE pair, 3 candidates (control, band1, band3), judged by number; writes docs/reports/T613_stage2_mini.txt
    python -X utf8 scripts/t613_stage2.py --run [--workers N] [--only AUDCAD,..]     # all cards through the farm job server, leg by leg, resumable by key; refused unless the mini-run was judged OK on this run path
    python -X utf8 scripts/t613_stage2.py --progress                                 # cards present per leg
    python -X utf8 scripts/t613_stage2.py --score [--write PATH] [--boot N]          # (12)-(16) HIT / MISS by their text, tables, leave-one-pair-out

PROVENANCE OF THE CONSTANTS: the thresholds are the text of predict_1019s1 (12), (13) and predict_1024s2 (14)-(16): 1.3, 4 of 7 pairs, 5 passers, 4 of 7 pairs; the bootstrap size and seed, the thin limit 5, the worker cap 16
and the mini-run's pair and picks were chosen when this module was written, before any stage-2 card existed.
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

import t613_stage1 as S1                          # noqa: E402 - the draw files, the plan of S1a, units of the history documents, cfg_problems (never edited)

SCHEMA = 1
PROV = S1.PROV
LOG_DIR = os.path.join(ROOT, "logs", "t613")
PLAN_PATH = os.path.join(LOG_DIR, "plan_s2.json")
MINI_STATE = os.path.join(LOG_DIR, "s2_mini_state.json")
UNIT_DIR = os.path.join(LOG_DIR, "s2_units")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T613_stage2_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T613_stage2_score.txt")
CATALOG = os.path.join(ROOT, "run_catalog", "T613_S2")
S1D_CATALOG = S1.OURS_CATALOG
STUDY = "t613_s2"
OURS_WINDOW = S1.OURS_WINDOW
PAIRS = S1.PAIRS
ERAS = S1.ERAS
STRATA = S1.STRATA
BAND_LABELS = S1.BAND_LABELS
N_CTRL, PER_BAND = S1.N_CTRL, S1.PER_BAND
PROFILE = "lab-4y"
CORE_EXPECT8 = "41c36b9f"
DEFAULT_WORKERS = 16
JOB_TIMEOUT = 14400
MINI_PAIR = "AUDCAD"
MINI_PICK = ("control", "r1_band1", "r1_band3")
MINI_WALL_MIN = 12.0
BORN_SLACK_S = 300.0                                   # the farm clock against ours: a card captured less than this before the call started is still 'born in the call'
MIN_TICKS = 50e6                                       # a four-year tape holds ~130 million ticks (the S1D cards); fewer means a clamped window
THIN = 5
BOOT_N, BOOT_SEED = 2000, 6151
DIRECTIONS = (("early", "mid"), ("mid", "early"))      # (train era, judged era)

# the thresholds of the scorer: the numbers of predict_1019s1 (12), (13) and predict_1024s2 (14)-(16), word for word
P13_PAIRS = 4
P14_LIFT = 1.3
P15_PAIRS, P15_PASSERS = 4, 5
P16_PAIRS = 4
EPS = 1e-9


def say(msg):
    print(msg)
    sys.stdout.flush()


def ge(a, b) -> bool:
    return a >= b - EPS


def le(a, b) -> bool:
    return a <= b + EPS


def _f(v, spec="%.3f", none="n/a"):
    return none if v is None else spec % v


def fr(x, spec="%.2f"):
    """A ratio for print: None -> n/a, an infinite lift -> inf."""
    if x is None:
        return "n/a"
    return "inf" if (x == math.inf or x > 1e6) else spec % x


def med(vals):
    v = sorted(x for x in vals if x is not None)
    n = len(v)
    if not n:
        return None
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def fd(v, spec="%+.0f", none="n/a"):
    """A signed difference for print; a difference that rounds to zero is +0, never -0."""
    if v is None:
        return none
    t = spec % v
    return (spec % 0.0) if float(t) == 0 else t


def thin(n) -> bool:
    return n < THIN


def mark(n) -> str:
    return "*" if thin(n) else " "


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def cfg_sha(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")).hexdigest()[:16]


# ============================================================================== the plan: 252 cards, the config of every one fixed by its hash

ROW_KEYS = ("sym", "name", "stratum", "S", "seed", "kind", "patch", "cfg_sha", "champion")


def plan_s2(draws: dict, pairs=PAIRS) -> list:
    """One row per candidate of the draw files (controls first, then the three bands, in the draw's order): the config itself stays in the draw file, the row holds its hash."""
    rows = []
    for sym in pairs:
        d = draws[sym]
        for st in STRATA:
            for nm in d["strata"][st]:
                rows.append({"sym": sym, "name": nm, "stratum": st, "S": d["S"][nm], "seed": S1.SEED, "kind": "s2", "patch": dict(d["patch"][nm]), "cfg_sha": cfg_sha(d["padded"][nm]), "champion": S1.cref_text(d)})
    return rows


def check_plan(rows: list, draws: dict, champion_padded_of, champion_now_of, problems, pairs=PAIRS, s1a_keys=None) -> dict:
    """The lint of the plan, with nothing sent anywhere: row shape, one row per (pair, name), the draw file unchanged since the plan (hash), the config = the champion of TODAY with the candidate's patch and the book
    pad, the champion of today = the one the draw was made around, validate() of every config, 12 + 8 + 8 + 8 per pair, the same candidates as the S1a plan.  {'n', 'problems', 'by'}."""
    bad, seen, by = [], set(), {}
    for i, r in enumerate(rows):
        miss = [k for k in ROW_KEYS if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        sym, name = r["sym"], r["name"]
        if sym not in pairs or r["stratum"] not in STRATA:
            bad.append("row %d (%s %s): pair or stratum outside the design" % (i, sym, name))
            continue
        if (sym, name) in seen:
            bad.append("%s %s: duplicate row" % (sym, name))
        seen.add((sym, name))
        by[(sym, r["stratum"])] = by.get((sym, r["stratum"]), 0) + 1
        d = draws.get(sym)
        if d is None or name not in (d.get("padded") or {}):
            bad.append("%s %s: not in the draw file" % (sym, name))
            continue
        cfg = d["padded"][name]
        if cfg_sha(cfg) != r["cfg_sha"]:
            bad.append("%s %s: the draw file changed after the plan was written (config hash differs)" % (sym, name))
        if d["stratum"].get(name) != r["stratum"]:
            bad.append("%s %s: stratum %s in the plan, %s in the draw" % (sym, name, r["stratum"], d["stratum"].get(name)))
        if d["patch"].get(name) != r["patch"]:
            bad.append("%s %s: the patch differs from the draw's" % (sym, name))
        champ = champion_padded_of(sym)
        want = dict(champ, **d["patch"][name])
        want.pop("symbol", None)
        if cfg != want:
            diff = sorted(k for k in set(cfg) | set(want) if cfg.get(k) != want.get(k))
            bad.append("%s %s: the drawn config is not the champion of today with the patch (differs in %s)" % (sym, name, ", ".join(diff[:5])))
        if cfg.get("spread_pad_pips") != champ.get("spread_pad_pips") or not champ.get("spread_pad_pips"):
            bad.append("%s %s: the book pad is not in the config (%s against the champion's %s)" % (sym, name, cfg.get("spread_pad_pips"), champ.get("spread_pad_pips")))
        now = champion_now_of(sym)
        if r["champion"] != now:
            bad.append("%s %s: the champion of today is %s, the plan was built around %s (rebuild the plan)" % (sym, name, now, r["champion"]))
        for p in problems(sym, cfg):
            bad.append("%s %s: validate(): %s" % (sym, name, str(p)[:160]))
    for sym in pairs:
        for st in STRATA:
            want_n = N_CTRL if st == "control" else PER_BAND
            if by.get((sym, st), 0) != want_n:
                bad.append("%s %s: %d candidates, the design has %d" % (sym, st, by.get((sym, st), 0), want_n))
    if s1a_keys is not None and seen != set(s1a_keys):
        bad.append("the candidates differ from the S1a plan's: %d only here, %d only there" % (len(seen - set(s1a_keys)), len(set(s1a_keys) - seen)))
    return {"n": len(rows), "problems": bad, "by": by}


def load_draws(pairs=PAIRS) -> dict:
    return dict((s, S1.load_draw(s)) for s in pairs)


def lint_real(rows: list, draws: dict) -> dict:
    import t215_realmoney as rm
    import t485_reserve as R
    rm.set_profile("robo")
    cache = {}

    def champion_padded(sym):
        if sym not in cache:
            cache[sym] = rm.champion_config(sym, "robo")
        return cache[sym]

    def champion_now(sym):
        cat, rid = R.champion_ref(sym)
        return "%s/%s" % (cat, str(rid)[:8])
    keys = None
    p1 = S1.PLAN_PATH % "s1a"
    if os.path.exists(p1):
        keys = set((r["sym"], r["arm"]) for r in S1.load_plan(p1) if r["era"] == ERAS[0])
    return check_plan(rows, draws, champion_padded, champion_now, S1.cfg_problems, PAIRS, keys)


def cmd_plan(write: str = None, log=say, draws=None, lint_fn=None) -> int:
    draws = draws if draws is not None else load_draws()
    rows = plan_s2(draws)
    rep = (lint_fn or lint_real)(rows, draws)
    log("[T-613 s2] plan: %d jobs, lint %d problems" % (len(rows), len(rep["problems"])))
    for p in rep["problems"][:30]:
        log("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    path = S1.write_plan(rows, write or PLAN_PATH)
    per = {}
    for r in rows:
        per[r["stratum"]] = per.get(r["stratum"], 0) + 1
    log("[T-613 s2] %d cards (%s), sha256 %s -> %s" % (len(rows), ", ".join("%s %d" % (st, per.get(st, 0)) for st in STRATA), S1.file_sha(path)[:12], os.path.relpath(path, ROOT)))
    return 0


def cmd_check_plan(log=say, path: str = None, draws=None, lint_fn=None) -> int:
    path = path or PLAN_PATH
    rows = S1.load_plan(path)
    draws = draws if draws is not None else load_draws()
    rep = (lint_fn or lint_real)(rows, draws)
    log("[T-613 s2] plan %s (sha256 %s): %d jobs, lint %d problems" % (os.path.relpath(path, ROOT), S1.file_sha(path)[:12], len(rows), len(rep["problems"])))
    for p in rep["problems"][:30]:
        log("  PROBLEM " + p)
    return 1 if rep["problems"] else 0


# ============================================================================== running: one dispatch per leg, the proven path of t613_stage1.cmd_ours_farm

def jobs_of_leg(sym: str, rows: list, draws: dict, names=None) -> dict:
    """{name: padded config} of the leg in plan order (the config is read from the draw file and must hash to the plan's).  names = a subset."""
    d = draws[sym]
    out = {}
    for r in rows:
        if r["sym"] != sym or (names is not None and r["name"] not in names):
            continue
        cfg = dict(d["padded"][r["name"]])
        if cfg_sha(cfg) != r["cfg_sha"]:
            raise SystemExit("[T-613 s2] %s %s: the draw file changed after the plan was written - the job is not submitted" % (sym, r["name"]))
        cfg.pop("symbol", None)
        out[r["name"]] = cfg
    return out


def run_leg(sym: str, jobs: dict, workers: int = DEFAULT_WORKERS, log=say, hooks=None, catalog: str = None) -> int:
    """The jobs of one leg through the farm: warm the tape, dispatch_configs with the farm required (no local fallback), the resumable dispatch retried by t509.dispatch_retry.  0 = every card is there; 2 = the farm
    refused something.  `hooks` replaces the farm calls in the self-test: warm, dispatch, flags, mem, retry."""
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
        ok, lines = warm_fn(sym, OURS_WINDOW[0], OURS_WINDOW[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    res, fail = retry(lambda: dispatch(STUDY, jobs, sym, OURS_WINDOW[0], OURS_WINDOW[1], flags, cat, mem_per_worker_mb=mem(sym, OURS_WINDOW[0], OURS_WINDOW[1]), local_per_worker_gb=3.0, local_cap=0,
                                       job_timeout=JOB_TIMEOUT, allow_local_fallback=False, remote_max_workers=workers), log=log, between=warm)
    if fail:
        log("[T-613 s2] farm refused %s: %s" % (sym, str(fail)[:600]))
        return 2
    log("[T-613 s2] farm %s: %d cards in %s" % (sym, len(jobs), cat))
    return 0


def run_path_fp() -> str:
    """md5 of the source of the run path (plan, lint, the leg's jobs, the dispatch): the mini-run is only a judgement of THIS code; --run refuses when the code changed after the mini-run was judged."""
    try:
        src = "".join(inspect.getsource(f) for f in (plan_s2, check_plan, jobs_of_leg, run_leg, cfg_sha, cmd_run, mini_ok, card_path, cards_present, load_draws, lint_real))
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr((SCHEMA, OURS_WINDOW, STUDY, JOB_TIMEOUT))).encode("utf-8")).hexdigest()[:12]


def read_json_or_none(path):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def mini_ok(state_path: str = None, fp: str = None) -> tuple:
    """(ok, why): the recorded mini-run was judged OK on the current run path."""
    st = read_json_or_none(state_path or MINI_STATE)
    if not st:
        return False, "no judged mini-run on record (%s)" % os.path.relpath(state_path or MINI_STATE, ROOT)
    if not st.get("ok"):
        return False, "the recorded mini-run was NOT judged OK (%s)" % st.get("when")
    now = fp or run_path_fp()
    if st.get("run_path_fp") != now:
        return False, "the run path changed after the mini-run was judged (%s then, %s now): judge a mini-run again" % (st.get("run_path_fp"), now)
    return True, "mini-run judged OK %s on run path %s" % (st.get("when"), now)


def cards_present(sym: str, names: list, catalog: str = None) -> int:
    return sum(1 for n in names if card_path(sym, n, catalog) is not None)


def card_path(sym: str, name: str, catalog: str = None):
    for ext in (".json", ".json.gz"):
        p = os.path.join(catalog or CATALOG, sym, name + ext)
        if os.path.exists(p):
            return p
    return None


def cmd_run(workers: int = DEFAULT_WORKERS, only=None, log=say, leg_fn=None, lint_fn=None, ok_fn=None, rows=None, draws=None) -> int:
    ok, why = (ok_fn or mini_ok)()
    if not ok:
        log("[T-613 s2] REFUSED: %s" % why)
        return 2
    log("[T-613 s2] %s" % why)
    rows = rows if rows is not None else S1.load_plan(PLAN_PATH)
    draws = draws if draws is not None else load_draws()
    rep = (lint_fn or lint_real)(rows, draws)
    if rep["problems"]:
        for p in rep["problems"][:20]:
            log("  PROBLEM " + p)
        log("[T-613 s2] REFUSED: the plan does not pass the lint")
        return 2
    legs = [s for s in PAIRS if not only or s in only]
    log("[T-613 s2] run: %d legs %s, workers cap %d, %d jobs in the plan" % (len(legs), ",".join(legs), workers, len(rows)))
    rcs = {}
    for sym in legs:
        jobs = jobs_of_leg(sym, rows, draws)
        t0 = time.time()
        have = cards_present(sym, list(jobs))
        log("[T-613 s2] leg %s: %d jobs, %d cards already there" % (sym, len(jobs), have))
        try:
            rcs[sym] = (leg_fn or run_leg)(sym, jobs, workers, log)
        except Exception as e:                                                   # noqa: BLE001 - a lost channel saves the finished cards and raises; the other legs still get their turn, a second --run resumes by key
            log("[T-613 s2] leg %s: %s: %s" % (sym, type(e).__name__, str(e)[:300]))
            rcs[sym] = 3
        log("[T-613 s2] leg %s: rc %s in %.0f s, cards now %d of %d" % (sym, rcs[sym], time.time() - t0, cards_present(sym, list(jobs)), len(jobs)))
    bad = sorted(s for s, rc in rcs.items() if rc != 0)
    log("[T-613 s2] run finished: %s" % ("all legs rc 0" if not bad else "legs with a refusal: " + ",".join(bad) + " (a second --run resumes them)"))
    return 0 if not bad else 2


def cmd_progress(log=say, rows=None, catalog: str = None) -> int:
    rows = rows if rows is not None else S1.load_plan(PLAN_PATH)
    tot = 0
    for sym in PAIRS:
        names = [r["name"] for r in rows if r["sym"] == sym]
        n = cards_present(sym, names, catalog)
        tot += n
        log("[T-613 s2] %s: %d of %d cards" % (sym, n, len(names)))
    log("[T-613 s2] total %d of %d cards" % (tot, len(rows)))
    return 0


# ============================================================================== the passport, the money and the unit of one card

def passport_verdict(card: dict, sym: str, name: str, cfg: dict, judge=None, inject: bool = True) -> dict:
    """champion_judge.judge_card(card, SYM, 'lab-4y', card_ref=name) on a COPY of the card with the job's config injected (a study card carries none).  passed is True / False, or None when the judge raised or
    returned no verdict (not computed, never a silent failure).  inject=False asks the card as it is (the mini-run prints both)."""
    if judge is None:
        import champion_judge as cj
        judge = cj.judge_card
    c2 = dict(card)
    if inject:
        c2["config"] = dict(cfg, symbol=sym)
    try:
        cert = judge(c2, sym.upper(), PROFILE, card_ref=name)
    except Exception as e:                                                   # noqa: BLE001 - not computed is a value, not a pass and not a fail
        return {"passed": None, "error": "%s: %s" % (type(e).__name__, str(e)[:120]), "hard_fail": [], "warn": [], "crit": {}, "notes": {}, "side_class": None}
    if not isinstance(cert, dict) or "passed" not in cert:
        return {"passed": None, "error": "no verdict in the judge's answer", "hard_fail": [], "warn": [], "crit": {}, "notes": {}, "side_class": None}
    crit = cert.get("criteria") or {}
    return {"passed": bool(cert["passed"]), "error": None, "hard_fail": list(cert.get("hard_fail") or []), "warn": list(cert.get("warn") or []), "crit": dict((k, bool(v.get("ok"))) for k, v in crit.items()),
            "notes": dict((k, str(v.get("note"))) for k, v in crit.items()), "side_class": cert.get("side_class"), "judge_version": cert.get("judge_version")}


def decompose(m: dict, years: float) -> dict:
    """The numbers of one measured leg (t508.measure): income = closed profit + END MARK (the floating of the open cycles at the last hour), floor apart, the yearly ratio = income per year over the floor, trades."""
    floor = m["floor"]
    income = m["income"]
    return {"income": income, "closed": m["closed"], "endmark": income - m["closed"], "floor": floor, "yearly": ((income / years) / floor) if floor > 0 else None, "trades": m["trades"]}


def card_money(card: dict, window=None):
    """decompose() of the card over the ours window through the instruments of t514.cell_metric (the document of the card, adjusted_leg, measure); None when the card has no hourly curves."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    w = window or OURS_WINDOW
    doc = T8._doc_of_card(card, "")
    if doc is None:
        return None
    a, b = T8._ep(w[0]), T8._ep(w[1])
    return decompose(T8.measure(K.adjusted_leg(doc, a, b)), (b - a) / T8._YEAR)


def unit_of_card(card: dict, sym: str, name: str, cfg: dict, judge=None, money_fn=None, window=None) -> dict:
    """Everything the scorer needs from one S2 card: the passport verdict (config injected), the money (closed / end mark / floor / yearly / trades), the stop-out, the longest basket, the core and the machine's numbers."""
    import champion_judge as cj
    from edge_columns import card_cycles
    pv = passport_verdict(card, sym, name, cfg, judge)
    pl = card.get("payload") or {}
    cyc = card_cycles(card)
    prov = pl.get("provenance") or {}
    mon = (money_fn or card_money)(card)
    w = list(window or OURS_WINDOW)
    cw = card.get("window") or []
    u = {"sym": sym, "name": name, "passed": pv["passed"], "error": pv["error"], "hard_fail": pv["hard_fail"], "warn": pv["warn"], "crit": pv["crit"], "side_class": pv["side_class"],
         "stopped": bool(cj.stopped_out(pl.get("stop_out"), pl.get("metrics") or {})), "longest": max([float(c.get("lifetime_hours") or 0) / 24.0 for c in cyc] or [0.0]), "n_cyc": len(cyc),
         "core8": str(prov.get("core_sha256") or "")[:8], "ticks": pl.get("tick_count"), "seconds": pl.get("total_seconds"), "peak_memory_mb": pl.get("peak_memory_mb"),
         "window_ok": [str(x)[:10] for x in cw] == w, "income": None, "closed": None, "endmark": None, "floor": None, "yearly": None, "trades": None}
    if mon:
        u.update(mon)
    return u


def extractor_fp() -> str:
    """md5 of the source of the extraction and of the passport's thresholds: a cached unit is only as good as the code and the policy that wrote it."""
    import champion_judge as cj
    try:
        src = "".join(inspect.getsource(f) for f in (unit_of_card, passport_verdict, decompose, card_money))
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr((SCHEMA, cj.JUDGE_VERSION, sorted(cj.POLICY[PROFILE].items(), key=str)))).encode("utf-8")).hexdigest()[:12]


def load_s2_unit(path: str, sym: str, name: str, cfg: dict, cache_dir: str = None, reader=None, fp=None, unit_fn=None):
    """The unit of one card from its cache (valid while the card's size and mtime, the extractor md5 and the config hash are unchanged), else computed and kept; None when the card cannot be read."""
    cache_dir = cache_dir or UNIT_DIR
    try:
        st = os.stat(path)
    except OSError:
        return None
    meta = {"schema": SCHEMA, "fp": fp or extractor_fp(), "size": st.st_size, "mtime_ns": st.st_mtime_ns, "cfg": cfg_sha(cfg)}
    cp = os.path.join(cache_dir, "%s__%s.json" % (sym, name))
    old = read_json_or_none(cp)
    if old and old.get("meta") == meta:
        return old["u"]
    if reader is None:
        from python_bridge.catalog import cardfile
        reader = cardfile.read_json
    try:
        card = reader(path)
    except (OSError, ValueError, EOFError):
        return None
    u = (unit_fn or unit_of_card)(card, sym, name, cfg)
    del card
    os.makedirs(cache_dir, exist_ok=True)
    tmp = cp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"meta": meta, "u": u}, f, separators=(",", ":"))
    os.replace(tmp, cp)
    return u


# ============================================================================== the judged mini-run: ONE pair, 3 candidates

MINI_PRED = ("PREDICTION (in this script before the first job): the 3 jobs finish with a card each in run_catalog/T613_S2/%s, none of which existed before the call; every card carries a core_sha256 starting %s and equal to the local core, "
             "a captured_at inside the call, engine remote-worker, the requested window with no clamp, a four-year tape (tick_count above 50 million), the book pad in payload.spread_pad_pips, and an input_fp equal to the one this script "
             "computes from the job's config; the cycle count of each card differs from the other two and from the champion's S1D card - the number that could only appear if the drawn config ran; the passport function returns a "
             "verdict (True or False, never None) for each, with and without the injected config; the money extraction equals t514.cell_metric to 1e-9 on yearly, floor, income and trades and closed + end mark = income; "
             "the call takes at most %d minutes." % (MINI_PAIR, CORE_EXPECT8, int(MINI_WALL_MIN)))


def pick_mini(rows: list, pair: str = MINI_PAIR, pick=MINI_PICK) -> list:
    """[(tag, row)]: the first candidate of each picked stratum of the pair, in plan order."""
    out = []
    for st in pick:
        r = next((x for x in rows if x["sym"] == pair and x["stratum"] == st), None)
        if r is None:
            raise SystemExit("[T-613 s2] the plan has no %s candidate of %s" % (st, pair))
        out.append(("M%d" % (len(out) + 1), r))
    return out


def parse_utc(s):
    """Epoch seconds of an ISO time stamp with an offset ('2026-10-19T09:20:45+00:00'), None when it cannot be read."""
    import datetime as dt
    try:
        t = dt.datetime.fromisoformat(str(s))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.timestamp()


def judge_birth(card: dict, cfg: dict, sym: str, t_start: float, local_core: str, window, fp_of, others_cycles=(), champ_cycles=None, file_mtime=None) -> list:
    """The checks that a card was BORN in the mini-run's call from this config: [(name, ok, detail)].  fp_of(date_to) = the input fingerprint the script computes for the job."""
    pl = card.get("payload") or {}
    prov = pl.get("provenance") or {}
    core = str(prov.get("core_sha256") or "")
    cap = parse_utc(prov.get("captured_at"))
    cw = [str(x)[:10] for x in (card.get("window") or [])]
    checks = []
    checks.append(("core_sha256 starts with %s" % CORE_EXPECT8, core[:8] == CORE_EXPECT8, core[:8] or "none"))
    checks.append(("core_sha256 equals the local core", bool(core) and core == local_core, "%s / %s" % (core[:8], local_core[:8])))
    checks.append(("captured_at inside the call", cap is not None and cap >= t_start - BORN_SLACK_S, "%s s after the start" % ("n/a" if cap is None else "%.0f" % (cap - t_start))))
    if file_mtime is not None:
        checks.append(("the card file was written after the call started", file_mtime >= t_start - 2.0, "%.0f s after the start" % (file_mtime - t_start)))
    checks.append(("engine is the farm worker", prov.get("engine") == "remote-worker", str(prov.get("engine"))))
    checks.append(("the requested window, no clamp", cw == [str(window[0])[:10], str(window[1])[:10]] and str(pl.get("date_to"))[:10] == str(window[1])[:10], "%s / %s" % (cw, str(pl.get("date_to"))[:10])))
    checks.append(("a four-year tape (ticks above %d million)" % int(MIN_TICKS / 1e6), (pl.get("tick_count") or 0) > MIN_TICKS, "%s ticks" % pl.get("tick_count")))
    checks.append(("the book pad is in payload.spread_pad_pips", pl.get("spread_pad_pips") == cfg.get("spread_pad_pips") and bool(cfg.get("spread_pad_pips")), "%s against the config's %s" % (pl.get("spread_pad_pips"), cfg.get("spread_pad_pips"))))
    want_fp = fp_of(cw[1] if len(cw) == 2 else str(window[1])[:10])
    checks.append(("input_fp equals the script's fingerprint of the job", bool(card.get("input_fp")) and card.get("input_fp") == want_fp, "%s / %s" % (str(card.get("input_fp"))[:10], str(want_fp)[:10])))
    n = len(pl.get("cycles") or [])
    checks.append(("the card has cycles", n > 0, "%d cycles" % n))
    checks.append(("the cycle count differs from the other cards", all(n != o for o in others_cycles), "%d against %s" % (n, list(others_cycles))))
    if champ_cycles is not None:
        checks.append(("the cycle count differs from the champion's S1D card", n != champ_cycles, "%d against %d" % (n, champ_cycles)))
    return checks


def judge_card_numbers(card: dict, sym: str, name: str, cfg: dict, judge=None, money_fn=None, cell_fn=None) -> list:
    """The passport and the money of a mini-run card: [(name, ok, detail)] - the verdict exists with and without the injected config, and the extraction equals t514.cell_metric."""
    out = []
    with_cfg = passport_verdict(card, sym, name, cfg, judge, True)
    without = passport_verdict(card, sym, name, cfg, judge, False)
    out.append(("the passport function returns a verdict", with_cfg["passed"] is not None, "passed=%s hard_fail=%s warn=%s side_class=%s%s" % (with_cfg["passed"], with_cfg["hard_fail"], with_cfg["warn"], with_cfg["side_class"], (" ERROR " + with_cfg["error"]) if with_cfg["error"] else "")))
    out.append(("the verdict without the injected config is also computed", without["passed"] is not None, "passed=%s hard_fail=%s" % (without["passed"], without["hard_fail"])))
    m = (money_fn or card_money)(card)
    cm = (cell_fn or _cell_metric)(card)
    ok_m = bool(m) and bool(cm)
    detail = "no money" if not m else "income %.2f closed %.2f end mark %.2f floor %.2f yearly %s trades %s" % (m["income"], m["closed"], m["endmark"], m["floor"], _f(m["yearly"], "%.4f"), m["trades"])
    out.append(("the card has hourly curves and a measured leg", ok_m, detail))
    if ok_m:
        same = all(_close(m[k], cm[k]) for k in ("income", "floor", "trades")) and _close(m["yearly"], cm["yearly"])
        out.append(("the extraction equals t514.cell_metric (income, floor, yearly, trades to 1e-9)", same, "yearly %s against %s, floor %s against %s" % (_f(m["yearly"], "%.6f"), _f(cm["yearly"], "%.6f"), _f(m["floor"], "%.4f"), _f(cm["floor"], "%.4f"))))
        out.append(("closed + end mark = income", abs(m["closed"] + m["endmark"] - m["income"]) < 1e-6 * max(1.0, abs(m["income"])), "%.4f + %.4f against %.4f" % (m["closed"], m["endmark"], m["income"])))
    return out


def _close(a, b, tol=1e-9) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def _cell_metric(card: dict):
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    doc = T8._doc_of_card(card, "")
    if doc is None:
        return None
    return K.cell_metric(doc, T8._ep(OURS_WINDOW[0]), T8._ep(OURS_WINDOW[1]))


def render_mini(results: list, info: dict) -> str:
    L = ["T-613 STAGE 2: the judged MINI-RUN (%s, %d candidates) of the current regime on OUR tape" % (info["pair"], len(results)),
         "%s: written %s (by date) by `python -X utf8 scripts/t613_stage2.py --mini`; script md5 %s, run path %s, plan sha256 %s; catalog run_catalog/T613_S2/%s (new); call started %s UTC, wall %.1f min; local core %s; passport champion_judge.judge_card profile %s (%s)." % (
             PROV, info["when"], info["md5"], info["run_path_fp"], info["plan_sha"], info["pair"], info["started"], info["wall_min"], info["core"][:8], PROFILE, info["judge_version"]),
         "", MINI_PRED, "", "Pre-state: %s" % info["pre"], ""]
    for r in results:
        L.append("%s %s %s %s (S %.2f): %s" % (r["tag"], r["pair"], r["stratum"], r["name"], r["S"], "ALL CHECKS HOLD" if r["ok"] else "FAILED: " + "; ".join(n for n, ok, _d in r["checks"] if not ok)))
        for n, ok, d in r["checks"]:
            L.append("      %s %s: %s" % ("ok  " if ok else "FAIL", n, d))
    L += ["", "WALL TIME: %.1f min against the prediction of at most %d: %s" % (info["wall_min"], int(MINI_WALL_MIN), "HIT" if info["wall_min"] <= MINI_WALL_MIN else "MISS"),
          "MINI-RUN VERDICT: %s" % ("OK - %d of %d candidates pass every check; --run may start on this run path" % (sum(1 for r in results if r["ok"]), len(results)) if info["ok"] else "NOT OK - see the failed checks; --run is refused")]
    return "\n".join(L) + "\n"


def mini_results(picked: list, jobs: dict, cards: dict, t_start: float, local_core: str, fp_for, champ_cycles, judge=None, money_fn=None, cell_fn=None) -> list:
    """The judged result of each picked candidate.  cards = {name: (card or None, file mtime or None)}; fp_for(cfg, date_to) = the fingerprint this script computes for the job."""
    counts = dict((n, len(((c[0] or {}).get("payload") or {}).get("cycles") or [])) for n, c in cards.items())
    results = []
    for tag, r in picked:
        card, mt = cards[r["name"]]
        cfg = jobs[r["name"]]
        head = {"tag": tag, "pair": r["sym"], "stratum": r["stratum"], "name": r["name"], "S": r["S"]}
        if card is None:
            results.append(dict(head, ok=False, checks=[("the card exists", False, "missing")]))
            continue
        chk = judge_birth(card, cfg, r["sym"], t_start, local_core, OURS_WINDOW, lambda dt_, cfg=cfg: fp_for(cfg, dt_), [v for k, v in counts.items() if k != r["name"]], champ_cycles, mt)
        chk += judge_card_numbers(card, r["sym"], r["name"], cfg, judge, money_fn, cell_fn)
        results.append(dict(head, ok=all(ok for _n, ok, _d in chk), checks=chk))
    return results


def mini_gate(results: list, picked: list) -> bool:
    """The mini-run is OK only when every picked candidate has a result and every result holds every check."""
    return len(results) == len(picked) and all(r["ok"] for r in results)


def write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f)


def mini_env() -> dict:
    """The real inputs of the mini-run (the self-test passes a stub environment instead)."""
    from python_bridge import provenance
    from python_bridge.study import card_fingerprint
    from python_bridge.catalog import cardfile
    import champion_judge as cj
    import t215_realmoney as rm
    rm.set_profile("robo")
    flags = rm.flags_for("control")

    def champ_cycles():
        champ = read_json_or_none(os.path.join(S1D_CATALOG, MINI_PAIR, "champion.json"))
        return len(((champ or {}).get("payload") or {}).get("cycles") or []) if champ else None
    return {"rows": S1.load_plan(PLAN_PATH), "draws": load_draws(), "lint": lint_real, "run_leg": run_leg, "local_core": provenance.core_sha256, "read_card": cardfile.read_json,
            "fp_for": lambda cfg, dt_: card_fingerprint(MINI_PAIR, cfg, OURS_WINDOW[0], dt_, flags), "champ_cycles": champ_cycles, "judge_version": cj.JUDGE_VERSION,
            "plan_sha": lambda: S1.file_sha(PLAN_PATH)[:12], "state_path": MINI_STATE, "report_path": MINI_REPORT, "catalog": CATALOG, "now": time.time}


def cmd_mini(dry: bool = False, judge_only: bool = False, log=say, env=None) -> int:
    env = env or mini_env()
    rows, draws = env["rows"], env["draws"]
    rep = env["lint"](rows, draws)
    plan_sha = env["plan_sha"]()
    picked = pick_mini(rows)
    names = [r["name"] for _t, r in picked]
    log("[T-613 s2] mini-run: %s %s, lint %d problems, plan sha256 %s" % (MINI_PAIR, ", ".join("%s=%s(%s)" % (t, r["name"], r["stratum"]) for t, r in picked), len(rep["problems"]), plan_sha))
    for p in rep["problems"][:20]:
        log("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    if dry:
        return 0
    jobs = jobs_of_leg(MINI_PAIR, rows, draws, names=names)
    st = read_json_or_none(env["state_path"]) or {}
    if judge_only:
        if not st.get("started_epoch") or st.get("pair") != MINI_PAIR or st.get("names") != names:
            log("[T-613 s2] --judge-only: no recorded start of a mini-run of these cards")
            return 2
        t_start, pre, wall = float(st["started_epoch"]), st.get("pre", "recorded"), float(st.get("wall_min", 0.0))
    else:
        existing = [n for n in names if card_path(MINI_PAIR, n, env["catalog"]) is not None]
        if existing:
            log("[T-613 s2] REFUSED: %d of the 3 mini cards already exist (%s): their birth cannot be shown again; --mini --judge-only re-judges the recorded call, or move them aside" % (len(existing), ", ".join(existing)))
            return 2
        cat = os.path.join(env["catalog"], MINI_PAIR)
        n_other = len(os.listdir(cat)) if os.path.isdir(cat) else 0
        pre = "none of %s existed before the call; the leg directory held %d other files" % (", ".join(names), n_other)
        t_start = env["now"]()
        rc = env["run_leg"](MINI_PAIR, jobs, 3, log)
        wall = (env["now"]() - t_start) / 60.0
        write_json(env["state_path"], {"ok": False, "when": time.strftime("%d.%m.%Y %H:%M"), "started_epoch": t_start, "pair": MINI_PAIR, "names": names, "pre": pre, "wall_min": wall, "rc": rc, "run_path_fp": run_path_fp()})
        if rc != 0:
            log("[T-613 s2] the mini-run's dispatch refused (rc %s)" % rc)
            return 2
    cards = {}
    for n in names:
        p = card_path(MINI_PAIR, n, env["catalog"])
        cards[n] = (env["read_card"](p), os.path.getmtime(p)) if p else (None, None)
    local_core = env["local_core"]()
    results = mini_results(picked, jobs, cards, t_start, local_core, env["fp_for"], env["champ_cycles"](), env.get("judge"), env.get("money_fn"), env.get("cell_fn"))
    ok = mini_gate(results, picked)
    info = {"pair": MINI_PAIR, "when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "run_path_fp": run_path_fp(), "plan_sha": plan_sha, "started": time.strftime("%H:%M:%S", time.gmtime(t_start)), "wall_min": wall,
            "core": local_core, "judge_version": env["judge_version"], "pre": pre, "ok": ok}
    text = render_mini(results, info)
    with io.open(env["report_path"], "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    write_json(env["state_path"], {"ok": ok, "when": info["when"], "started_epoch": t_start, "pair": MINI_PAIR, "names": names, "pre": pre, "wall_min": wall, "run_path_fp": info["run_path_fp"], "plan_sha": plan_sha})
    print(text)
    return 0 if ok else 1


# ============================================================================== the scorer: pure functions over the candidate table

def is_r1(c) -> bool:
    return c["stratum"] in BAND_LABELS


def rate(group: list):
    return (sum(1 for c in group if c["passed"]) / float(len(group))) if group else None


def known(cands: list) -> list:
    """The candidates that have a passport verdict (a judge that raised leaves None)."""
    return [c for c in cands if c.get("passed") is not None]


def syms_of(cands: list) -> list:
    return sorted({c["sym"] for c in cands})


def yvals(group: list) -> list:
    return [c["yearly"] for c in group if c.get("yearly") is not None]


def hf_share(group: list, era: str):
    g = [c for c in group if c["H"].get(era) is not None]
    return (sum(1 for c in g if c["H"][era]) / float(len(g))) if g else None


def resample(cands: list, key, rng) -> list:
    groups = {}
    for c in cands:
        groups.setdefault(key(c), []).append(c)
    out = []
    for k in sorted(groups):
        g = groups[k]
        idx = rng.integers(0, len(g), len(g))
        out.extend(g[int(i)] for i in idx)
    return out


def boot_interval(cands: list, stat, key, n_boot: int, seed: int) -> tuple:
    """(lo, hi, n_valid) of the 95 percent percentile interval of stat(resample); stat may return None (undefined replicate), an infinite lift counts as a very large number."""
    if not n_boot or not cands:
        return None, None, 0
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        v = stat(resample(cands, key, rng))
        if v is not None:
            vals.append(1e9 if v == math.inf else float(v))
    if not vals:
        return None, None, 0
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5)), len(vals)


def band_text(lo, hi, n, spec="%.2f") -> str:
    return "[%s, %s] (%d valid replicates)" % (fr(lo, spec), fr(hi, spec), n) if n else "[no valid replicate]"


# ---- (12) the passport pass rate of the R1 stratum against the controls

def pooled_rates(cands: list) -> tuple:
    k = known(cands)
    return rate([c for c in k if is_r1(c)]), rate([c for c in k if c["stratum"] == "control"])


def pooled_diff(cands: list):
    a, b = pooled_rates(cands)
    return None if (a is None or b is None) else a - b


def p12(cands: list, n_boot: int) -> dict:
    k = known(cands)
    r1, ct = [c for c in k if is_r1(c)], [c for c in k if c["stratum"] == "control"]
    rr, rc = rate(r1), rate(ct)
    hit = None if (rr is None or rc is None) else ge(rr, rc)
    per, lopo = [], []
    for s in syms_of(k):
        a = [c for c in r1 if c["sym"] == s]
        b = [c for c in ct if c["sym"] == s]
        per.append((s, len(a), sum(1 for c in a if c["passed"]), len(b), sum(1 for c in b if c["passed"])))
        d = pooled_diff([c for c in k if c["sym"] != s])
        lopo.append((s, d, None if d is None else ge(d, 0.0)))
    pairs_ge = sum(1 for _s, na, xa, nb, xb in per if na and nb and ge(xa / float(na), xb / float(nb)))
    lo, hi, nv = boot_interval(k, pooled_diff, lambda c: (c["sym"], is_r1(c)), n_boot, BOOT_SEED)
    val = "R1 %d/%d = %s, controls %d/%d = %s, difference %s points; pairs with the R1 rate at least the controls': %d of %d" % (
        sum(1 for c in r1 if c["passed"]), len(r1), _f(rr), sum(1 for c in ct if c["passed"]), len(ct), _f(rc), "n/a" if hit is None else "%+.1f" % (100.0 * (rr - rc)), pairs_ge, len(per))
    alts = ["bootstrap 95 percent of the difference (candidates resampled inside pair and stratum class): " + band_text(None if lo is None else 100.0 * lo, None if hi is None else 100.0 * hi, nv, "%.1f") + " points"]
    alts.append("leave-one-pair-out difference (points) and its HIT: " + "; ".join("without %s %s %s" % (s, "n/a" if d is None else "%+.1f" % (100.0 * d), "HIT" if h else "MISS") for s, d, h in lopo))
    flips = [s for s, _d, h in lopo if hit is not None and h is not None and h != hit]
    alts.append("the verdict flips when one pair is left out: %s" % (", ".join(flips) if flips else "no pair does"))
    alts.append("per pair (R1 passers/candidates against controls passers/candidates): " + "; ".join("%s %d/%d against %d/%d" % (s, xa, na, xb, nb) for s, na, xa, nb, xb in per))
    return item(12, "the R1 stratum passes the structural passport at a rate at least equal to the controls'", hit, val, alts)


# ---- (13) the median yearly ratio of the R1 passers against the controls', pair by pair

def pair_medians(cands: list, sym: str) -> dict:
    mine = [c for c in known(cands) if c["sym"] == sym]
    r1p = [c for c in mine if is_r1(c) and c["passed"]]
    ct = [c for c in mine if c["stratum"] == "control"]
    ctp = [c for c in ct if c["passed"]]
    return {"sym": sym, "n_r1p": len(r1p), "m_r1p": med(yvals(r1p)), "n_ct": len(ct), "m_ct": med(yvals(ct)), "n_ctp": len(ctp), "m_ctp": med(yvals(ctp))}


def holds13(p: dict, alt: bool = False) -> bool:
    base = p["m_ctp"] if alt else p["m_ct"]
    return p["m_r1p"] is not None and base is not None and ge(p["m_r1p"], base)


def p13(cands: list, verdict_fn=None) -> dict:
    ps = [pair_medians(cands, s) for s in syms_of(known(cands))]
    n1 = sum(1 for p in ps if holds13(p))
    n2 = sum(1 for p in ps if holds13(p, True))
    hit = None if not ps else n1 >= P13_PAIRS
    vf = verdict_fn or (lambda a, b: None)
    rows = []
    for p in ps:
        w = vf(p["m_ct"], p["m_r1p"]) if (p["m_ct"] is not None and p["m_r1p"] is not None) else None
        rows.append("%-7s R1 passers %2d%s median %9s | controls %2d median %9s hold %-3s | control passers %2d%s median %9s hold %-3s | tie-band verdict vs controls %s" % (
            p["sym"], p["n_r1p"], mark(p["n_r1p"]), _f(p["m_r1p"], "%.3f"), p["n_ct"], _f(p["m_ct"], "%.3f"), "yes" if holds13(p) else "no",
            p["n_ctp"], mark(p["n_ctp"]), _f(p["m_ctp"], "%.3f"), "yes" if holds13(p, True) else "no", w or "n/a"))
    val = "pairs where the median yearly ratio of the R1 passers is not below the median of all the pair's controls: %d of %d (bar %d); alternative reading (against the control passers): %d of %d" % (n1, len(ps), P13_PAIRS, n2, len(ps))
    alts = rows + ["* thin: fewer than %d candidates in the group; a pair without an R1 passer or without a defined median does not hold" % THIN]
    alts.append("the alternative reading would score %s" % ("n/a" if not ps else ("HIT" if n2 >= P13_PAIRS else "MISS")))
    lop = []
    for s in [p["sym"] for p in ps]:
        c = sum(1 for p in ps if p["sym"] != s and holds13(p))
        lop.append("without %s %d of %d" % (s, c, len(ps) - 1))
    alts.append("leave-one-pair-out (bar %d): %s" % (P13_PAIRS, "; ".join(lop)))
    return item(13, "the median yearly ratio of the R1 passers on ours is not below the controls' median in at least 4 of 7 pairs", hit, val, alts)


# ---- (14)-(16) the widened gate G2, both directions

def g2_groups(cands: list, train: str) -> tuple:
    """(G2 = passport AND hang-free on the train era, passport passers that fail the train-era flag).  A candidate without the train flag is in neither."""
    ok = [c for c in cands if c.get("passed") is True]
    return [c for c in ok if c["H"].get(train) is True], [c for c in ok if c["H"].get(train) is False]


def lift14(cands: list, train: str, judge: str) -> dict:
    g2, out = g2_groups(cands, train)
    sg, so = hf_share(g2, judge), hf_share(out, judge)
    ratio = None
    if sg is not None and so is not None:
        ratio = (sg / so) if so > 0 else (math.inf if sg > 0 else None)
    return {"train": train, "judge": judge, "n_g2": len(g2), "n_out": len(out), "hf_g2": sum(1 for c in g2 if c["H"].get(judge)), "hf_out": sum(1 for c in out if c["H"].get(judge)), "share_g2": sg, "share_out": so, "ratio": ratio}


def lift_ok(ratio) -> bool:
    return ratio is not None and (ratio == math.inf or ge(ratio, P14_LIFT))


def lift_standardised(cands: list, train: str, judge: str):
    """The pair-standardised lift: hang-free G2 passers over (G2 members x the share of the comparison group of the same pair), summed over the pairs where both groups exist and the comparison share is positive."""
    num = den = 0.0
    for s in syms_of(cands):
        g2, out = g2_groups([c for c in cands if c["sym"] == s], train)
        so = hf_share(out, judge)
        if not g2 or so is None or so <= 0:
            continue
        num += sum(1 for c in g2 if c["H"].get(judge))
        den += len(g2) * so
    return (num / den) if den > 0 else None


def p14(cands: list, n_boot: int) -> dict:
    ls = [lift14(cands, tr, jd) for tr, jd in DIRECTIONS]
    hits = [lift_ok(x["ratio"]) for x in ls]
    hit = all(hits)
    val = "; ".join("train %s -> judged on %s: G2 passers %d (hang-free %d, share %s) against the passport passers failing the %s flag %d (hang-free %d, share %s): lift %s" % (
        x["train"], x["judge"], x["n_g2"], x["hf_g2"], _f(x["share_g2"]), x["train"], x["n_out"], x["hf_out"], _f(x["share_out"]), fr(x["ratio"])) for x in ls) + " (bar %.2f in both)" % P14_LIFT
    alts = []
    for x in ls:
        flag = "" if x["ratio"] is not None else " UNDEFINED (an empty group or both shares zero: no lift shown)"
        if x["ratio"] == math.inf:
            flag = " INFINITE (the comparison group has no hang-free candidate)"
        alts.append("%s -> %s: %s%s; pair-standardised lift %s" % (x["train"], x["judge"], "HIT" if lift_ok(x["ratio"]) else "MISS", flag, fr(lift_standardised(cands, x["train"], x["judge"]))))
        lo, hi, nv = boot_interval([c for c in cands if c.get("passed") is True], lambda r, x=x: lift14(r, x["train"], x["judge"])["ratio"], lambda c: c["sym"], n_boot, BOOT_SEED + 1)
        alts.append("   bootstrap 95 percent of the lift: " + band_text(lo, hi, nv))
        lop = []
        for s in syms_of(cands):
            y = lift14([c for c in cands if c["sym"] != s], x["train"], x["judge"])["ratio"]
            lop.append("without %s %s %s" % (s, fr(y), "HIT" if lift_ok(y) else "MISS"))
        alts.append("   leave-one-pair-out: " + "; ".join(lop))
        for lab, sub in (("inside R1 only", [c for c in cands if is_r1(c)]), ("inside the controls only", [c for c in cands if c["stratum"] == "control"])):
            y = lift14(sub, x["train"], x["judge"])
            alts.append("   %s (transfer beyond the rule R1 itself): G2 %d (hang-free %d), failing the train flag %d (hang-free %d), lift %s" % (lab, y["n_g2"], y["hf_g2"], y["n_out"], y["hf_out"], fr(y["ratio"])))
    return item(14, "in BOTH directions the hang-free share on the held-out era among the G2 passers is at least 1.3 times that of the passport passers that fail the train-era flag, pooled by pair", hit, val, alts)


def g2_counts(cands: list, train: str, pairs) -> dict:
    out = dict((s, 0) for s in pairs)
    for c in g2_groups(cands, train)[0]:
        if c["sym"] in out:
            out[c["sym"]] += 1
    return out


def p15(cands: list, pairs=PAIRS) -> dict:
    cnt = dict((tr, g2_counts(cands, tr, pairs)) for tr, _jd in DIRECTIONS)
    per_dir = dict((tr, [s for s in pairs if cnt[tr][s] >= P15_PASSERS]) for tr, _jd in DIRECTIONS)
    both = [s for s in pairs if all(cnt[tr][s] >= P15_PASSERS for tr, _jd in DIRECTIONS)]
    hit = all(len(per_dir[tr]) >= P15_PAIRS for tr, _jd in DIRECTIONS)
    val = "pairs with at least %d G2 passers of their %d candidates: %s (bar %d of %d in each direction)" % (
        P15_PASSERS, N_CTRL + 3 * PER_BAND, "; ".join("train %s %d of %d" % (tr, len(per_dir[tr]), len(pairs)) for tr, _jd in DIRECTIONS), P15_PAIRS, len(pairs))
    alts = ["%-7s %s" % (s, "  ".join("train %s: %2d G2 passers%s" % (tr, cnt[tr][s], "" if cnt[tr][s] >= P15_PASSERS else " (below %d)" % P15_PASSERS) for tr, _jd in DIRECTIONS)) for s in pairs]
    alts.append("the stricter reading (a pair must hold at least %d in BOTH directions): %d of %d pairs (%s) -> %s" % (P15_PASSERS, len(both), len(pairs), ",".join(both) or "none", "HIT" if len(both) >= P15_PAIRS else "MISS"))
    return item(15, "at least 4 of 7 pairs keep at least 5 G2 passers out of their 36 candidates in each direction", hit, val, alts)


def p16(cands: list, pairs=PAIRS) -> dict:
    per, hits = {}, {}
    for tr, _jd in DIRECTIONS:
        rows = []
        for s in pairs:
            g2, out = g2_groups([c for c in cands if c["sym"] == s], tr)
            a, b = med(yvals(g2)), med(yvals(out))
            rows.append((s, len(g2), a, len(out), b, a is not None and b is not None and ge(a, b)))
        per[tr] = rows
        hits[tr] = sum(1 for r in rows if r[5])
    hit = all(hits[tr] >= P16_PAIRS for tr, _jd in DIRECTIONS)
    val = "pairs where the median yearly ratio of G2 is not below that of the passport passers outside G2: %s (bar %d of %d in each direction; information only)" % ("; ".join("train %s %d of %d" % (tr, hits[tr], len(pairs)) for tr, _jd in DIRECTIONS), P16_PAIRS, len(pairs))
    alts = []
    for tr, _jd in DIRECTIONS:
        for s, ng, a, no, b, h in per[tr]:
            alts.append("train %-5s %-7s G2 %2d%s median %9s | outside G2 %2d%s median %9s | %s" % (tr, s, ng, mark(ng), _f(a, "%.3f"), no, mark(no), _f(b, "%.3f"), "holds" if h else "does not hold"))
    alts.append("* thin: fewer than %d candidates in the group" % THIN)
    return item(16, "the median yearly ratio on ours of the G2 passers is not below that of the passport passers outside G2 in at least 4 of 7 pairs, in each direction", hit, val, alts)


# ---- items, decisions, words

def item(i, text, hit, value, alts=None) -> dict:
    return {"id": i, "text": text, "hit": hit, "value": value, "alts": list(alts or [])}


def word(h, incomplete: bool = False) -> str:
    if incomplete:
        return "INCOMPLETE"
    return "NOT SCORABLE" if h is None else ("HIT" if h else "MISS")


#: the data an item reads: 's2' = the cards (with a passport verdict), 's1a' = the history documents' hang-free flags
NEEDS = {12: ("s2",), 13: ("s2",), 14: ("s2", "s1a"), 15: ("s2", "s1a"), 16: ("s2", "s1a")}


def mark_incomplete(items: list, missing: dict) -> list:
    """An item whose data are not all there keeps its numbers but loses its word: a half-finished campaign is not a MISS."""
    for it in items:
        miss = sum(missing.get(k, 0) for k in NEEDS.get(it["id"], ()))
        if miss > 0:
            it["alts"].insert(0, "INCOMPLETE: %d cards or documents missing or not judged; the reading so far would be %s" % (miss, word(it["hit"])))
            it["incomplete"] = True
    return items


def decision_lines(items: list) -> list:
    """The decision rules of predict_1024s2, applied to the scored items."""
    d = dict((i["id"], i) for i in items)

    def h(n):
        it = d.get(n)
        return None if (it is None or it.get("incomplete")) else it["hit"]
    out = []
    if h(12) is None:
        out.append("(12): PENDING (not scorable or incomplete)")
    elif not h(12):
        out.append("(12) MISS -> the wide-step region is hang-lean but passport-poor: the proposal for new sets is dropped to 'dose lever on a champion only'")
    elif h(13) is None:
        out.append("(12) HIT, (13): PENDING")
    elif not h(13):
        out.append("(12) HIT and (13) MISS -> the region costs money in the current regime: state the price and stop")
    else:
        out.append("(12) HIT and (13) HIT -> the region shows no passport or money cost in the current regime; the proposal stays a proposal (the operator's word is needed to change any champion or live set)")
    if h(14) is None:
        out.append("(14): PENDING")
    elif not h(14):
        out.append("(14) MISS in at least one direction -> G2 gives no transfer beyond the rule R1 itself: drop G2 and say so")
    elif h(15) is None:
        out.append("(14) HIT, (15): PENDING")
    elif h(15):
        out.append("(14) HIT and (15) HIT -> G2 is a lawful structural gate for a future search; its yield per pair is the (15) table")
    else:
        out.append("(14) HIT and (15) MISS -> G2 transfers but keeps too few candidates in too many pairs to be a gate; its yield per pair is the (15) table")
    out.append("(16): information only")
    out.append("A SEARCH (stage 3) is not designed by any outcome of stage 2")
    return out


# ---- tables

def pass_tables(cands: list) -> list:
    k = known(cands)
    L = ["PASSPORT lab-4y on OUR tape (champion_judge.judge_card, config injected): pass rate by stratum and dose band, pooled over the pairs",
         "  %-10s %4s %8s %7s" % ("stratum", "n", "passers", "rate")]
    for st in STRATA:
        g = [c for c in k if c["stratum"] == st]
        L.append("  %-10s %4d %8d %7s" % (st, len(g), sum(1 for c in g if c["passed"]), _f(rate(g))))
    r1 = [c for c in k if is_r1(c)]
    L.append("  %-10s %4d %8d %7s" % ("R1 (all)", len(r1), sum(1 for c in r1 if c["passed"]), _f(rate(r1))))
    L += ["", "  per pair (passers / candidates)", "  %-7s %9s %9s %9s %9s %9s  %s" % ("pair", "control", "band1", "band2", "band3", "R1 all", "R1 minus controls (points)")]
    for s in syms_of(k):
        cells = []
        for st in STRATA:
            g = [c for c in k if c["sym"] == s and c["stratum"] == st]
            cells.append("%d/%d" % (sum(1 for c in g if c["passed"]), len(g)))
        a = [c for c in k if c["sym"] == s and is_r1(c)]
        b = [c for c in k if c["sym"] == s and c["stratum"] == "control"]
        d = None if (rate(a) is None or rate(b) is None) else 100.0 * (rate(a) - rate(b))
        L.append("  %-7s %9s %9s %9s %9s %9s  %s" % (s, cells[0], cells[1], cells[2], cells[3], "%d/%d" % (sum(1 for c in a if c["passed"]), len(a)), "n/a" if d is None else "%+.1f" % d))
    L += ["", "  hard criteria that failed (a candidate can fail several), controls and R1 apart", "  %-16s %9s %9s" % ("criterion", "controls", "R1")]
    crits = sorted({x for c in k for x in c.get("hard_fail") or []})
    for cr in crits:
        L.append("  %-16s %9d %9d" % (cr, sum(1 for c in k if c["stratum"] == "control" and cr in (c.get("hard_fail") or [])), sum(1 for c in k if is_r1(c) and cr in (c.get("hard_fail") or []))))
    if not crits:
        L.append("  (none failed)")
    L.append("  stopped out (a hard fail of finite_deposit): controls %d, R1 %d" % (sum(1 for c in k if c["stratum"] == "control" and c.get("stopped")), sum(1 for c in k if is_r1(c) and c.get("stopped"))))
    return L


def paired_money_table(cands: list, title: str, passers_only: bool, verdict_fn=None) -> list:
    """R1 against the controls of the same draw, pair by pair: medians of closed profit, END MARK, floor, trades and the yearly ratio, the differences (R1 minus controls) apart, the tie-band verdict on the yearly medians."""
    pool = [c for c in known(cands) if (c["passed"] if passers_only else True)]
    L = [title, "  %-7s %9s %9s %9s %9s %9s %7s | %9s %9s %9s %9s %9s %7s | %9s %9s %9s %9s %9s  %s" % (
        "pair", "R1 n", "closed", "end mark", "floor", "yearly", "trades", "ctrl n", "closed", "end mark", "floor", "yearly", "trades", "d closed", "d endmark", "d floor", "d yearly", "d trades", "verdict")]
    vf = verdict_fn or (lambda a, b: None)
    diffs = {"closed": [], "endmark": [], "floor": [], "yearly": [], "trades": []}
    words = []
    for s in syms_of(known(cands)):
        a = [c for c in pool if c["sym"] == s and is_r1(c)]
        b = [c for c in pool if c["sym"] == s and c["stratum"] == "control"]
        ma = dict((k, med([c.get(k) for c in a])) for k in diffs)
        mb = dict((k, med([c.get(k) for c in b])) for k in diffs)
        dd = dict((k, None if (ma[k] is None or mb[k] is None) else ma[k] - mb[k]) for k in diffs)
        for k in diffs:
            if dd[k] is not None:
                diffs[k].append(dd[k])
        w = vf(mb["yearly"], ma["yearly"]) if (ma["yearly"] is not None and mb["yearly"] is not None) else None
        words.append(w)
        L.append("  %-7s %8d%s %9s %9s %9s %9s %7s | %8d%s %9s %9s %9s %9s %7s | %9s %9s %9s %9s %9s  %s" % (
            s, len(a), mark(len(a)), _f(ma["closed"], "%.0f"), _f(ma["endmark"], "%.0f"), _f(ma["floor"], "%.0f"), _f(ma["yearly"], "%.3f"), _f(ma["trades"], "%.0f"),
            len(b), mark(len(b)), _f(mb["closed"], "%.0f"), _f(mb["endmark"], "%.0f"), _f(mb["floor"], "%.0f"), _f(mb["yearly"], "%.3f"), _f(mb["trades"], "%.0f"),
            fd(dd["closed"]), fd(dd["endmark"]), fd(dd["floor"]), fd(dd["yearly"], "%+.3f"), fd(dd["trades"]), w or "n/a"))
    L.append("  median of the pair differences: closed %s, end mark %s, floor %s, yearly %s, trades %s" % (
        fd(med(diffs["closed"])), fd(med(diffs["endmark"])), fd(med(diffs["floor"])), fd(med(diffs["yearly"]), "%+.3f"), fd(med(diffs["trades"]))))
    L.append("  paired count on the yearly medians (R1 against its own controls, tie band of t514): won %d, lost %d, tied %d, no verdict %d of %d pairs" % (
        sum(1 for w in words if w == "win"), sum(1 for w in words if w == "loss"), sum(1 for w in words if w == "tie"), sum(1 for w in words if w is None), len(words)))
    L.append("  (income = closed + end mark; differences, never ratios, across the medians; * thin: fewer than %d candidates in the group)" % THIN)
    return L


def g2_table(cands: list, pairs=PAIRS) -> list:
    L = ["G2 YIELD AND TRANSFER per pair: G2 = passport AND hang-free on the train era; cells are hang-free on the judged era / members (a star: fewer than %d members)" % THIN,
         "  %-7s | %s" % ("pair", " | ".join("%-28s %-12s %-12s" % ("train %s, judged %s" % (tr, jd), "G2", "outside G2") for tr, jd in DIRECTIONS))]
    for s in pairs:
        cells = []
        for tr, jd in DIRECTIONS:
            x = lift14([c for c in cands if c["sym"] == s], tr, jd)
            cells.append("%-28s %-12s %-12s" % ("", "G2 %d/%d%s" % (x["hf_g2"], x["n_g2"], mark(x["n_g2"]).strip()), "out %d/%d%s" % (x["hf_out"], x["n_out"], mark(x["n_out"]).strip())))
        L.append("  %-7s | %s" % (s, " | ".join(cells)))
    return L


def crosstab(cands: list) -> list:
    """Passport against the history hang-free flags, pooled: the structural gate of the current regime against the two earlier eras."""
    L = ["PASSPORT AGAINST THE HISTORY FLAGS (pooled over the pairs; hang-free = no basket of 365 days or more in the era)",
         "  %-6s %-22s %6s %9s %7s" % ("era", "group", "n", "hang-free", "share")]
    k = known(cands)
    for era in ERAS:
        for lab, g in (("passport passers", [c for c in k if c["passed"]]), ("passport failers", [c for c in k if not c["passed"]])):
            gg = [c for c in g if c["H"].get(era) is not None]
            L.append("  %-6s %-22s %6d %9d %7s" % (era, lab, len(gg), sum(1 for c in gg if c["H"][era]), _f(hf_share(gg, era))))
    return L


def throughput_lines(units: list) -> list:
    """The first fleet above 4 jobs on OUR tape: run time and peak memory of the cards."""
    secs = [float(u["seconds"]) for u in units if u.get("seconds")]
    mem = [float(u["peak_memory_mb"]) for u in units if u.get("peak_memory_mb")]
    if not secs:
        return ["throughput: no card carries a run time"]
    return ["throughput (our tape, fleet cap %d): %d cards, run time median %.0f s max %.0f s; peak memory median %.0f MB max %.0f MB; cores of the cards: %s" % (
        DEFAULT_WORKERS, len(secs), med(secs), max(secs), med(mem) if mem else float("nan"), max(mem) if mem else float("nan"), ",".join(sorted({u.get("core8") or "none" for u in units})))]


def score_all(cands: list, missing: dict, n_boot: int = BOOT_N, verdict_fn=None) -> list:
    items = [p12(cands, n_boot), p13(cands, verdict_fn), p14(cands, n_boot), p15(cands), p16(cands)]
    return mark_incomplete(items, missing)


def render_score(items: list, cands: list, info: dict, verdict_fn=None) -> str:
    L = ["T-613 STAGE 2: predictions (12) and (13) of predict_1019s1 and (14)-(16) of predict_1024s2 SCORED BY THEIR OWN TEXT, with the passport tables on OUR tape",
         "%s: written %s (by date) by `python -X utf8 scripts/t613_stage2.py --score%s` from the S2 cards run_catalog/T613_S2/<SYM> (core %s, passport champion_judge.judge_card profile %s, judge %s, config injected), the S1a history documents "
         "logs/t614_farm_pool/s1a through the stage-1 unit cache (hang-free = no cycle of 365 days or more) and the plan logs/t613/plan_s2.json (sha256 %s); script md5 %s; bootstrap %d replicates, seed %d, candidates resampled inside "
         "pair and stratum class; predictions: docs/tasks.yaml T-613 predict_1019s1 (12) (13) and predict_1024s2 (14)-(16), written before any stage-2 run." % (
             PROV, info["when"], info["flags"], info["cores"], PROFILE, info["judge"], info["plan_sha"], info["md5"], info["n_boot"], BOOT_SEED),
         "",
         "DOCUMENTS: S2 cards %d read, %d missing or unreadable, %d without a passport verdict; S1a history units %d read, %d missing; windows not equal to the requested one: %d; stopped out: %d" % (
             info["s2_read"], info["s2_missing"], info["s2_unjudged"], info["s1a_read"], info["s1a_missing"], info["window_bad"], info["stopped"]),
         "An item whose data are not all there is INCOMPLETE and keeps its numbers; one with none is NOT SCORABLE, never a MISS.  Readings fixed before any number are in the script's docstring.", ""]
    n_hit = sum(1 for i in items if i["hit"] is True and not i.get("incomplete"))
    n_miss = sum(1 for i in items if i["hit"] is False and not i.get("incomplete"))
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], word(it["hit"], it.get("incomplete", False)), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    L += ["", "SCORE: %d HIT, %d MISS, %d incomplete, %d not scorable of %d items" % (n_hit, n_miss, sum(1 for i in items if i.get("incomplete")), sum(1 for i in items if i["hit"] is None and not i.get("incomplete")), len(items)), "",
          "DECISION RULES of predict_1024s2 (and predict_1019s1):"]
    L += ["  " + x for x in decision_lines(items)]
    L.append("")
    L += pass_tables(cands)
    L.append("")
    L += paired_money_table(cands, "R1 AGAINST THE CONTROLS OF THE SAME DRAW, ALL CANDIDATES (medians per pair on our tape; paired by pair, decomposed, trades)", False, verdict_fn)
    L.append("")
    L += paired_money_table(cands, "R1 AGAINST THE CONTROLS OF THE SAME DRAW, PASSPORT PASSERS ONLY (medians per pair on our tape)", True, verdict_fn)
    L.append("")
    L += g2_table(cands)
    L.append("")
    L += crosstab(cands)
    L.append("")
    L += info.get("tail", [])
    return "\n".join(L) + "\n"


# ---- loading

def candidates_table(plan: list, s2_units: dict, s1a_units: list) -> list:
    """One row per plan candidate: the passport verdict and the money of its S2 card (None when the card is missing) and the hang-free flag of each history era (None when the document is missing)."""
    flags = {}
    for u in s1a_units:
        flags[(u["sym"], u["name"], u["era"])] = (u["n365"] == 0)
    out = []
    for r in plan:
        u = s2_units.get((r["sym"], r["name"])) or {}
        c = {"sym": r["sym"], "name": r["name"], "stratum": r["stratum"], "passed": u.get("passed"), "hard_fail": u.get("hard_fail") or [], "stopped": u.get("stopped"),
             "H": dict((e, flags.get((r["sym"], r["name"], e))) for e in ERAS)}
        for k in ("income", "closed", "endmark", "floor", "yearly", "trades"):
            c[k] = u.get(k)
        out.append(c)
    return out


def real_s1a_loader(log=say) -> tuple:
    """(units of the S1a history documents, number missing): the stage-1 unit cache, hang-free = no basket of 365 days or more."""
    import t514_lever_tournament as K
    rows = S1.load_plan(S1.PLAN_PATH % "s1a")
    base = {}

    def base_of(sym):
        if sym not in base:
            base[sym] = K.champion_card_config(sym)
        return base[sym]
    units, miss = S1.units_of_rows(rows, base_of, False, log=log)
    return units, len(miss)


def load_all(log=say, plan=None, draws=None, finder=None, unit_loader=None, s1a_loader=None) -> dict:
    plan = plan if plan is not None else S1.load_plan(PLAN_PATH)
    draws = draws if draws is not None else load_draws()
    finder = finder or card_path
    unit_loader = unit_loader or load_s2_unit
    s2, miss, bad_window = {}, 0, 0
    for r in plan:
        cfg = draws[r["sym"]]["padded"][r["name"]]
        if cfg_sha(cfg) != r["cfg_sha"]:
            raise SystemExit("[T-613 s2] %s %s: the draw file changed after the plan was written" % (r["sym"], r["name"]))
        p = finder(r["sym"], r["name"])
        u = unit_loader(p, r["sym"], r["name"], cfg) if p else None
        if u is None:
            miss += 1
            continue
        if not u.get("window_ok"):
            bad_window += 1
        s2[(r["sym"], r["name"])] = u
        if len(s2) % 50 == 0:
            log("[T-613 s2] %d cards read" % len(s2))
    s1a, m1 = (s1a_loader or real_s1a_loader)(log)
    return {"plan": plan, "s2": s2, "s2_missing": miss, "window_bad": bad_window, "s1a": s1a, "s1a_missing": m1}


def make_report(data: dict, n_boot: int, verdict_fn, meta: dict) -> str:
    """The text of the score report from loaded data; meta = when, flags, md5, judge, plan_sha."""
    cands = candidates_table(data["plan"], data["s2"], data["s1a"])
    unjudged = sum(1 for c in cands if c["passed"] is None and (c["sym"], c["name"]) in data["s2"])
    missing = {"s2": data["s2_missing"] + unjudged, "s1a": data["s1a_missing"]}
    items = score_all(cands, missing, n_boot, verdict_fn)
    units = list(data["s2"].values())
    info = dict(meta, n_boot=n_boot, cores=",".join(sorted({u.get("core8") or "none" for u in units})) or "none", s2_read=len(data["s2"]), s2_missing=data["s2_missing"], s2_unjudged=unjudged,
                s1a_read=len(data["s1a"]), s1a_missing=data["s1a_missing"], window_bad=data["window_bad"], stopped=sum(1 for u in units if u.get("stopped")), tail=throughput_lines(units))
    return render_score(items, cands, info, verdict_fn)


def cmd_score(write: str = None, n_boot: int = BOOT_N, log=say, data=None) -> int:
    import t514_lever_tournament as K
    import champion_judge as cj
    data = data if data is not None else load_all(log)
    meta = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": "", "md5": script_md5(), "judge": cj.JUDGE_VERSION, "plan_sha": S1.file_sha(PLAN_PATH)[:12] if os.path.exists(PLAN_PATH) else "none"}
    text = make_report(data, n_boot, K.verdict, meta)
    with io.open(write or SCORE_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data)

FAKE_REF = "CAT/abcdef12"


def _fake_champ(sym):
    return {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "spread_pad_pips": 0.3}


def _fake_draw(sym, pad=0.3):
    champ = dict(_fake_champ(sym), spread_pad_pips=pad)
    d = {"strata": {}, "patch": {}, "padded": {}, "stratum": {}, "S": {}, "champion_ref": {"catalog": "CAT", "run_id": "abcdef12ffff"}}
    i = 0
    for st in STRATA:
        d["strata"][st] = []
        for _k in range(N_CTRL if st == "control" else PER_BAND):
            nm = "f_%s%03d" % (sym[:3].lower(), i)
            i += 1
            patch = {"grid_step_base_pips_buy": 10 + i}
            d["strata"][st].append(nm)
            d["patch"][nm] = patch
            d["padded"][nm] = dict(champ, **patch)
            d["stratum"][nm] = st
            d["S"][nm] = 10.0 + i
    return d


def _t_plan(check, near):
    import copy
    draws = dict((s, _fake_draw(s)) for s in PAIRS)
    rows = plan_s2(draws)
    check(len(rows) == 252 and len({(r["sym"], r["name"]) for r in rows}) == 252, "plan: 252 distinct candidates (7 pairs x 36)")
    first = rows[:36]
    check([r["stratum"] for r in first] == ["control"] * 12 + ["r1_band1"] * 8 + ["r1_band2"] * 8 + ["r1_band3"] * 8 and rows[0]["sym"] == "AUDCAD" and rows[-1]["sym"] == "USDJPY", "plan: controls first then the three bands, pairs in the design order")
    check(all(r["champion"] == FAKE_REF and r["seed"] == 1019 and r["kind"] == "s2" for r in rows), "plan: each row records the champion of the draw, the seed and the kind")
    check(all(r["cfg_sha"] == cfg_sha(draws[r["sym"]]["padded"][r["name"]]) and r["patch"] == draws[r["sym"]]["patch"][r["name"]] and r["S"] == draws[r["sym"]]["S"][r["name"]] for r in rows), "plan: hash, patch and S are the draw's")
    keys = set((r["sym"], r["name"]) for r in rows)

    def full(rows2=rows, draws2=draws, champ=_fake_champ, now=lambda s: FAKE_REF, valid=lambda s, c: [], ks=keys):
        return check_plan(rows2, draws2, champ, now, valid, PAIRS, ks)

    def lint(**kw):
        return full(**kw)["problems"]
    rep = full()
    check(rep["problems"] == [] and rep["n"] == 252 and rep["by"][("AUDCAD", "control")] == 12 and rep["by"][("USDJPY", "r1_band3")] == 8, "lint: the clean plan has no problem")
    d2 = copy.deepcopy(draws)
    d2["AUDCAD"]["padded"][rows[0]["name"]]["grid_step_base_pips_buy"] += 1
    p = lint(draws2=d2)
    check(any("changed after the plan" in x for x in p), "lint: a draw file edited after the plan is named")
    rows_b = plan_s2(d2)
    p = lint(rows2=rows_b, draws2=d2)
    check(any("not the champion of today with the patch" in x and "grid_step_base_pips_buy" in x for x in p) and not any("changed after" in x for x in p), "lint: a config that is not champion + patch is named with the field")
    d3 = copy.deepcopy(draws)
    d3["GBPCAD"]["padded"][rows[72]["name"]]["spread_pad_pips"] = 0.0
    p = lint(rows2=plan_s2(d3), draws2=d3)
    check(any("book pad" in x for x in p), "lint: a config without the book pad is named")
    check(any("book pad" in x for x in lint(champ=lambda s: dict(_fake_champ(s), spread_pad_pips=0.0))), "lint: a champion without a pad is not a book world")
    check(any("the champion of today is CAT/other" in x for x in lint(now=lambda s: "CAT/other")), "lint: the champion of today must be the one the draw was made around")
    check(any("validate(): boom" in x for x in lint(valid=lambda s, c: ["boom"])), "lint: validate() messages are problems")
    check(any("AUDCAD control: 11 candidates, the design has 12" in x for x in lint(rows2=rows[1:])), "lint: 12 + 8 + 8 + 8 per pair")
    check(any("duplicate row" in x for x in lint(rows2=rows + [rows[3]])), "lint: a duplicate row is named")
    bad_row = dict(rows[0], sym="EURUSD")
    check(any("outside the design" in x for x in lint(rows2=[bad_row] + rows[1:])), "lint: a pair outside the design")
    r_missing = dict(rows[0])
    del r_missing["cfg_sha"]
    check(any("lacks cfg_sha" in x for x in lint(rows2=[r_missing] + rows[1:])), "lint: a row without a key")
    check(any("differ from the S1a plan's" in x for x in lint(ks=keys - {(rows[0]["sym"], rows[0]["name"])})), "lint: the candidates must be those of S1a")
    r_st = dict(rows[0], stratum="r1_band1")
    check(any("stratum r1_band1 in the plan, control in the draw" in x for x in lint(rows2=[r_st] + rows[1:])), "lint: a stratum that differs from the draw's")
    r_pa = dict(rows[0], patch={"x": 1})
    check(any("patch differs" in x for x in lint(rows2=[r_pa] + rows[1:])), "lint: a patch that differs from the draw's")
    check(any("not in the draw file" in x for x in lint(rows2=[dict(rows[0], name="f_nope")] + rows[1:])), "lint: a candidate absent from the draw file")


def _t_jobs(check, near):
    draws = dict((s, _fake_draw(s)) for s in PAIRS)
    rows = plan_s2(draws)
    jobs = jobs_of_leg("AUDCAD", rows, draws)
    mine = [r["name"] for r in rows if r["sym"] == "AUDCAD"]
    check(list(jobs) == mine and len(jobs) == 36, "jobs: the leg's 36 candidates in plan order")
    check(all(jobs[n] == draws["AUDCAD"]["padded"][n] and "symbol" not in jobs[n] for n in mine), "jobs: the drawn config, no symbol field")
    sub = jobs_of_leg("AUDCAD", rows, draws, names=[mine[5], mine[2]])
    check(list(sub) == [mine[2], mine[5]], "jobs: a subset keeps the plan order")
    check(jobs_of_leg("EURCAD", rows, draws, names=[mine[0]]) == {}, "jobs: a name of another leg is not a job")
    draws["AUDCAD"]["padded"][mine[0]]["symbol"] = "AUDCAD"
    rows_s = plan_s2(draws)
    j2 = jobs_of_leg("AUDCAD", rows_s, draws)
    check("symbol" not in j2[mine[0]], "jobs: a symbol field in the drawn config is dropped before shipping")
    draws["AUDCAD"]["padded"][mine[1]]["lots_base_buy"] = 0.5
    try:
        jobs_of_leg("AUDCAD", rows_s, draws)
        refused = False
    except SystemExit:
        refused = True
    check(refused, "jobs: a draw file edited after the plan is refused")


def _t_run(check, near):
    import tempfile
    draws = dict((s, _fake_draw(s)) for s in PAIRS)
    rows = plan_s2(draws)
    jobs = jobs_of_leg("AUDCAD", rows, draws)
    calls = {"warm": [], "dispatch": [], "mem": []}
    plan_fail = {"left": 0}

    def warm(sym, a, b):
        calls["warm"].append((sym, a, b))
        return True, ["WARM_OK %s" % sym]

    def dispatch(name, jb, sym, d0, d1, flags, cat, **kw):
        calls["dispatch"].append({"name": name, "jobs": jb, "sym": sym, "d0": d0, "d1": d1, "flags": flags, "cat": cat, "kw": kw})
        if plan_fail["left"] > 0:
            plan_fail["left"] -= 1
            return {}, {"f_x": "boom"}
        return dict((k, {}) for k in jb), {}

    def mem(sym, a, b):
        calls["mem"].append((sym, a, b))
        return 4321.0

    def retry(fn, retries=2, log=print, between=None):
        res, fail = {}, {}
        for attempt in range(1 + retries):
            if attempt and between is not None:
                between()
            r, fail = fn()
            res.update(r)
            if not fail:
                break
        return res, fail
    hooks = {"warm": warm, "dispatch": dispatch, "flags": ["--f", "1"], "mem": mem, "retry": retry}
    with tempfile.TemporaryDirectory() as td:
        logs = []
        rc = run_leg("AUDCAD", jobs, 12, logs.append, hooks, td)
        c = calls["dispatch"][0]
        check(rc == 0 and len(calls["dispatch"]) == 1 and len(calls["warm"]) == 1 and calls["warm"][0] == ("AUDCAD", "2022-06-01", "2026-07-15"), "run_leg: one warm-up and one dispatch on success")
        check(c["name"] == "t613_s2" and c["sym"] == "AUDCAD" and c["d0"] == "2022-06-01" and c["d1"] == "2026-07-15" and c["flags"] == ["--f", "1"] and c["jobs"] == jobs, "run_leg: study, symbol, window, flags and jobs as asked")
        check(c["cat"] == os.path.join(td, "AUDCAD") and os.path.isdir(c["cat"]), "run_leg: the cards go to <catalog>/<SYM>, created")
        kw = c["kw"]
        check(kw["mem_per_worker_mb"] == 4321.0 and kw["local_per_worker_gb"] == 3.0 and kw["local_cap"] == 0 and kw["job_timeout"] == 14400 and kw["allow_local_fallback"] is False and kw["remote_max_workers"] == 12, "run_leg: the farm is required, the cap is the argument, the memory price is the policy's")
        check(calls["mem"] == [("AUDCAD", "2022-06-01", "2026-07-15")], "run_leg: the memory price is asked for this window")
        calls["warm"].clear()
        calls["dispatch"].clear()
        plan_fail["left"] = 1
        rc = run_leg("AUDCAD", jobs, 8, logs.append, hooks, td)
        check(rc == 0 and len(calls["dispatch"]) == 2 and len(calls["warm"]) == 2, "run_leg: a refusal is retried after a new warm-up and a success ends it")
        calls["warm"].clear()
        calls["dispatch"].clear()
        plan_fail["left"] = 9
        logs.clear()
        rc = run_leg("AUDCAD", jobs, 8, logs.append, hooks, td)
        check(rc == 2 and len(calls["dispatch"]) == 3 and len(calls["warm"]) == 3 and any("farm refused AUDCAD" in x for x in logs), "run_leg: a refusal that repeats returns 2 and is logged")
    # the driver
    legs = []
    logs = []

    def leg_fn(sym, jb, workers, log):
        legs.append((sym, len(jb), workers))
        return 0
    ok_fn = lambda: (True, "judged")                          # noqa: E731
    lint_ok = lambda r, d: {"problems": []}                   # noqa: E731
    rc = cmd_run(8, None, logs.append, leg_fn, lint_ok, ok_fn, rows, draws)
    check(rc == 0 and legs == [(s, 36, 8) for s in PAIRS], "cmd_run: seven legs of 36 in the design order with the cap given")
    legs.clear()
    logs.clear()
    rc = cmd_run(8, None, logs.append, leg_fn, lint_ok, lambda: (False, "no mini"), rows, draws)
    check(rc == 2 and legs == [] and any("REFUSED: no mini" in x for x in logs), "cmd_run: without a judged mini-run nothing starts")
    rc = cmd_run(8, None, logs.append, leg_fn, lambda r, d: {"problems": ["bad"]}, ok_fn, rows, draws)
    check(rc == 2 and legs == [], "cmd_run: a plan that fails the lint does not start")
    rc = cmd_run(8, ["GBPCAD"], logs.append, leg_fn, lint_ok, ok_fn, rows, draws)
    check(rc == 0 and legs == [("GBPCAD", 36, 8)], "cmd_run: --only runs the named legs")
    legs.clear()
    logs.clear()

    def leg_fail(sym, jb, workers, log):
        legs.append((sym, len(jb), workers))
        return 2 if sym == "USDCAD" else 0
    rc = cmd_run(8, None, logs.append, leg_fail, lint_ok, ok_fn, rows, draws)
    check(rc == 2 and len(legs) == 7 and any("legs with a refusal: USDCAD" in x for x in logs), "cmd_run: a refused leg does not stop the others and is named")
    legs.clear()
    logs.clear()

    def leg_lost(sym, jb, workers, log):
        legs.append(sym)
        if sym == "EURCAD":
            raise RuntimeError("channel lost")
        return 0
    rc = cmd_run(8, None, logs.append, leg_lost, lint_ok, ok_fn, rows, draws)
    check(rc == 2 and len(legs) == 7 and any("leg EURCAD: RuntimeError: channel lost" in x for x in logs) and any("legs with a refusal: EURCAD" in x for x in logs), "cmd_run: a leg that raises (a lost channel) is logged, the other legs still run, the run ends 2")
    import tempfile as tf
    with tf.TemporaryDirectory() as td:
        p = os.path.join(td, "st.json")
        ok, why = mini_ok(p, "abc")
        check(not ok and "no judged mini-run" in why, "mini_ok: no record, no run")
        with io.open(p, "w", encoding="utf-8") as f:
            json.dump({"ok": False, "run_path_fp": "abc", "when": "w"}, f)
        ok, why = mini_ok(p, "abc")
        check(not ok and "NOT judged OK" in why, "mini_ok: a failed mini-run does not open the run")
        with io.open(p, "w", encoding="utf-8") as f:
            json.dump({"ok": True, "run_path_fp": "abc", "when": "w"}, f)
        ok, why = mini_ok(p, "abd")
        check(not ok and "run path changed" in why, "mini_ok: code changed after the mini-run closes the run")
        ok, why = mini_ok(p, "abc")
        check(ok and "judged OK" in why, "mini_ok: a judged mini-run on the same run path opens it")
    fp = run_path_fp()
    check(len(fp) == 12 and fp == run_path_fp(), "run_path_fp: a stable 12-character digest")


def _syn_card(years=(2022, 2023, 2024, 2025, 2026), life_days=100.0, window=("2022-06-01", "2026-07-15"), stopped=False, flags=None, open_age=None, dirs=(1, -1)):
    cycles = []
    for y in years:
        for d in dirs:
            cycles.append({"direction": d, "levels": 3, "open_time": "%d-03-01 10:00:00" % y, "close_time": "%d-03-05 10:00:00" % y, "lifetime_hours": 96.0, "profit": 5.0, "closed": True})
    cycles[0]["lifetime_hours"] = life_days * 24.0
    if open_age is not None:
        import datetime as dt
        o = dt.datetime.strptime(window[1], "%Y-%m-%d") - dt.timedelta(days=open_age)
        cycles.append({"direction": 1, "levels": 2, "open_time": o.strftime("%Y-%m-%d 00:00:00"), "close_time": None, "lifetime_hours": 24.0, "profit": 0.0, "closed": False})
    return {"window": list(window), "worker_flags": flags if flags is not None else ["--reference-deposit", "90000", "--enable-swap", "--enable-commission"],
            "payload": {"cycles": cycles, "metrics": {}, "stop_out": {"outcome": {"stopped_out": stopped}}}}


def _t_passport(check, near):
    import champion_judge as cj
    calls = []

    def judge(card, sym, profile, card_ref=""):
        calls.append((card, sym, profile, card_ref))
        return {"passed": True, "hard_fail": [], "warn": ["axes_live"], "side_class": "two", "judge_version": "v", "criteria": {"window_days": {"ok": True, "note": "n1"}, "axes_live": {"ok": False, "note": "n2"}}}
    card = {"payload": {"cycles": []}}
    pv = passport_verdict(card, "audcad", "f_a", {"lots_base_buy": 0.01}, judge)
    c, sym, prof, ref = calls[0]
    check(pv["passed"] is True and prof == "lab-4y" and sym == "AUDCAD" and ref == "f_a", "passport: the lab-4y profile, the symbol upper-cased, the card named")
    check(c.get("config") == {"lots_base_buy": 0.01, "symbol": "audcad"} and "config" not in card, "passport: the job's config is injected into a COPY of the card")
    check(pv["warn"] == ["axes_live"] and pv["crit"] == {"window_days": True, "axes_live": False} and pv["notes"]["axes_live"] == "n2" and pv["side_class"] == "two", "passport: warnings, criteria and notes are carried")
    passport_verdict(card, "audcad", "f_a", {"x": 1}, judge, False)
    check("config" not in calls[1][0], "passport: inject=False asks the card as it is")

    def boom(card, sym, profile, card_ref=""):
        raise ValueError("tape missing")
    pv = passport_verdict(card, "audcad", "f_a", {}, boom)
    check(pv["passed"] is None and "ValueError" in pv["error"], "passport: a judge that raises is 'not computed' (None), not a fail")
    check(passport_verdict(card, "audcad", "f_a", {}, lambda *a, **k: {"hard_fail": []})["passed"] is None, "passport: an answer without a verdict is not computed")
    check(passport_verdict(card, "audcad", "f_a", {}, lambda *a, **k: {"passed": False, "hard_fail": ["x"]})["passed"] is False, "passport: a refusal is False")
    # the REAL judge on synthetic cards (the monster lookup is stubbed: it reads the tape)
    real = (cj.max_excursion_date, cj.max_excursion)
    cj.max_excursion_date = lambda s, n: "2023-01-26"
    cj.max_excursion = lambda s, n, w0=None, w1=None: ("2023-01-26", 1.0)
    try:
        cfg = {"lots_base_buy": 0.01, "lots_base_sell": 0.01}

        def verdict(card, c=cfg, inject=True):
            return passport_verdict(card, "AUDCAD", "f_t", c, None, inject)
        v = verdict(_syn_card())
        check(v["passed"] is True and v["hard_fail"] == [] and v["crit"].get("validator_clean") is True, "real judge: a clean two-sided four-year card passes (%s)" % v["hard_fail"])
        check(verdict(_syn_card(life_days=180.0))["passed"] is True, "real judge: a basket of exactly 180 days passes")
        v = verdict(_syn_card(life_days=181.0))
        check(v["passed"] is False and v["hard_fail"] == ["no_dead_side"], "real judge: a basket of 181 days is a dead side (%s)" % v["hard_fail"])
        check(verdict(_syn_card(open_age=180))["passed"] is True, "real judge: a basket open at the edge for 180 days passes")
        check(verdict(_syn_card(open_age=181))["hard_fail"] == ["no_dead_side"], "real judge: a basket open at the edge for 181 days fails")
        check(verdict(_syn_card(stopped=True))["hard_fail"] == ["finite_deposit"], "real judge: a stop-out fails the finite deposit")
        check(verdict(_syn_card(flags=["--enable-swap"]))["hard_fail"] == ["finite_deposit"], "real judge: a card without --reference-deposit fails")
        check(verdict(_syn_card(window=("2022-06-01", "2023-06-01")))["hard_fail"] == ["window_days"], "real judge: a window under 1000 days fails")
        check("both_legs" in verdict(_syn_card(dirs=(1,)))["hard_fail"], "real judge: a side that never trades fails both_legs")
        one = dict(cfg, trade_sell=False)
        check(verdict(_syn_card(dirs=(1,)), one)["passed"] is True and verdict(_syn_card(dirs=(1,)), one)["side_class"] != verdict(_syn_card())["side_class"], "real judge: a declared one-sided config passes only with its config injected")
        check(verdict(_syn_card(dirs=(1,)), one, False)["passed"] is False, "real judge: the same card judged without its config is judged as two-sided and fails")
        cj.max_excursion_date = lambda s, n: "2020-01-01"
        check(verdict(_syn_card())["hard_fail"] == ["has_monster"], "real judge: a window without the tape's monster fails")
    finally:
        cj.max_excursion_date, cj.max_excursion = real
    check(cj.POLICY[PROFILE]["MAX_BASKET_DAYS"] == 180 and cj.POLICY[PROFILE]["MIN_WINDOW_DAYS"] == 1000, "the lab-4y thresholds are those of the design (180 days, 1000 days)")


def _t_unit(check, near):
    import tempfile
    d = decompose({"income": 100.0, "closed": 130.0, "floor": 50.0, "trades": 7, "terminal": -30.0}, 2.0)
    check(near(d["yearly"], 1.0) and d["endmark"] == -30.0 and d["closed"] == 130.0 and d["floor"] == 50.0 and d["trades"] == 7 and d["income"] == 100.0, "decompose: income = closed + end mark, yearly = income per year over the floor")
    check(decompose({"income": 100.0, "closed": 10.0, "floor": 0.0, "trades": 1}, 2.0)["yearly"] is None, "decompose: a zero floor has no ratio")
    check(decompose({"income": -90.0, "closed": 10.0, "floor": 45.0, "trades": 1}, 4.0)["endmark"] == -100.0 and near(decompose({"income": -90.0, "closed": 10.0, "floor": 45.0, "trades": 1}, 4.0)["yearly"], -0.5), "decompose: negative income keeps its sign")
    card = _syn_card()
    card["payload"].update({"provenance": {"core_sha256": "41c36b9f" + "0" * 56}, "tick_count": 132000000, "total_seconds": 366.5, "peak_memory_mb": 10465.1})
    cert = {"passed": True, "hard_fail": [], "warn": [], "side_class": "two", "criteria": {"window_days": {"ok": True, "note": "n"}}}
    mon = {"income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}
    u = unit_of_card(card, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: mon)
    check(u["passed"] is True and u["core8"] == "41c36b9f" and u["ticks"] == 132000000 and u["seconds"] == 366.5 and u["peak_memory_mb"] == 10465.1 and u["n_cyc"] == 10 and near(u["longest"], 100.0), "unit: passport, core, ticks, seconds, memory, cycles and the longest basket")
    check(u["income"] == 10.0 and u["closed"] == 4.0 and u["endmark"] == 6.0 and u["floor"] == 5.0 and u["yearly"] == 0.5 and u["trades"] == 12 and u["stopped"] is False and u["window_ok"] is True, "unit: the money of the leg is carried, no stop-out, the window as asked")
    card2 = _syn_card(stopped=True, window=("2022-06-01", "2026-07-10"))
    u2 = unit_of_card(card2, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: None)
    check(u2["stopped"] is True and u2["window_ok"] is False and u2["yearly"] is None and u2["income"] is None, "unit: a stopped-out card, a clamped window and a card without curves are flagged")
    u3 = unit_of_card(card, "AUDCAD", "f_a", {}, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")), lambda c: mon)
    check(u3["passed"] is None and "RuntimeError" in u3["error"], "unit: a raising judge leaves the passport None")
    # the cache
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "card.json")
        with io.open(path, "w", encoding="utf-8") as f:
            f.write("{}")
        cache = os.path.join(td, "cache")
        reads, units = [], []

        def reader(p):
            reads.append(p)
            return {"c": 1}

        def unit_fn(card_, sym, name, cfg):
            units.append(name)
            return {"sym": sym, "name": name, "passed": True}
        a = load_s2_unit(path, "AUDCAD", "f_a", {"k": 1}, cache, reader, "fpA", unit_fn)
        b = load_s2_unit(path, "AUDCAD", "f_a", {"k": 1}, cache, reader, "fpA", unit_fn)
        check(a == b == {"sym": "AUDCAD", "name": "f_a", "passed": True} and len(reads) == 1 and len(units) == 1, "cache: the second read is served from the cache")
        load_s2_unit(path, "AUDCAD", "f_a", {"k": 2}, cache, reader, "fpA", unit_fn)
        check(len(reads) == 2, "cache: a changed config recomputes")
        load_s2_unit(path, "AUDCAD", "f_a", {"k": 2}, cache, reader, "fpB", unit_fn)
        check(len(reads) == 3, "cache: a changed extractor recomputes")
        with io.open(path, "w", encoding="utf-8") as f:
            f.write("{ }")
        load_s2_unit(path, "AUDCAD", "f_a", {"k": 2}, cache, reader, "fpB", unit_fn)
        check(len(reads) == 4, "cache: a changed card file recomputes")
        check(load_s2_unit(os.path.join(td, "nope.json"), "AUDCAD", "f_a", {}, cache, reader, "fpA", unit_fn) is None, "cache: a missing card is None")

        def bad_reader(p):
            raise ValueError("torn")
        with io.open(path, "w", encoding="utf-8") as f:
            f.write("{  }")
        check(load_s2_unit(path, "AUDCAD", "f_a", {"k": 2}, cache, bad_reader, "fpB", unit_fn) is None, "cache: an unreadable card is None, not a crash")
        check(os.path.exists(os.path.join(cache, "AUDCAD__f_a.json")), "cache: one file per card, named pair__name")
    check(len(extractor_fp()) == 12, "extractor_fp: a 12-character digest")


def _t_birth(check, near):
    t0 = 1_800_000_000.0
    import datetime as dt
    cap = lambda off: dt.datetime.fromtimestamp(t0 + off, dt.timezone.utc).isoformat()          # noqa: E731
    core = CORE_EXPECT8 + "a" * 56
    cfg = {"spread_pad_pips": 0.3, "lots_base_buy": 0.01}
    w = OURS_WINDOW

    def card(**ov):
        c = {"window": [w[0], w[1]], "input_fp": "FP1", "payload": {"provenance": {"core_sha256": core, "captured_at": cap(30), "engine": "remote-worker"}, "date_to": w[1] + "T00:00:00", "tick_count": 132_000_000,
                                                                      "spread_pad_pips": 0.3, "cycles": [{}] * 100}}
        for k, v in ov.items():
            if k in ("window", "input_fp"):
                c[k] = v
            else:
                c["payload"][k] = v
        return c

    def run(c, **kw):
        base = {"cfg": cfg, "sym": "AUDCAD", "t_start": t0, "local_core": core, "window": w, "fp_of": lambda dt_: "FP1", "others_cycles": (90, 80), "champ_cycles": 5486, "file_mtime": t0 + 100}
        base.update(kw)
        return judge_birth(c, base.pop("cfg"), base.pop("sym"), base.pop("t_start"), base.pop("local_core"), base.pop("window"), base.pop("fp_of"), base.pop("others_cycles"), base.pop("champ_cycles"), base.pop("file_mtime"))

    def failed(res):
        return [n for n, ok, _d in res if not ok]
    check(failed(run(card())) == [], "birth: a card computed in the call from this config passes every check: %s" % failed(run(card())))
    prov = lambda **ov: {"core_sha256": core, "captured_at": cap(30), "engine": "remote-worker", **ov}          # noqa: E731
    check(failed(run(card(provenance=prov(core_sha256="deadbeef" + "a" * 56)))) == ["core_sha256 starts with 41c36b9f", "core_sha256 equals the local core"], "birth: another core fails both core checks")
    check(failed(run(card(), local_core="41c36b9f" + "b" * 56)) == ["core_sha256 equals the local core"], "birth: a core that is not the local one")
    check(failed(run(card(provenance=prov(captured_at=cap(-400))))) == ["captured_at inside the call"], "birth: a card captured 400 s before the call is not born in it")
    check(failed(run(card(provenance=prov(captured_at=cap(-200))))) == [], "birth: a clock skew inside the slack is tolerated")
    check(failed(run(card(provenance=prov(captured_at="not a time")))) == ["captured_at inside the call"], "birth: an unreadable time stamp fails")
    check(failed(run(card(), file_mtime=t0 - 10)) == ["the card file was written after the call started"], "birth: a card file older than the call")
    check(failed(run(card(provenance=prov(engine="local")))) == ["engine is the farm worker"], "birth: a local engine")
    check(failed(run(card(window=[w[0], "2026-07-10"]))) == ["the requested window, no clamp"], "birth: a clamped window")
    check(failed(run(card(date_to="2026-07-10T00:00:00"))) == ["the requested window, no clamp"], "birth: a payload that ends early")
    check(failed(run(card(tick_count=40_000_000))) == ["a four-year tape (ticks above 50 million)"], "birth: a short tape")
    check(failed(run(card(spread_pad_pips=0.0))) == ["the book pad is in payload.spread_pad_pips"], "birth: the pad did not reach the engine")
    check(failed(run(card(), cfg={"spread_pad_pips": 0.0})) == ["the book pad is in payload.spread_pad_pips"], "birth: a job config without a pad")
    check(failed(run(card(), fp_of=lambda dt_: "FP2")) == ["input_fp equals the script's fingerprint of the job"], "birth: a fingerprint of another input")
    got = []
    run(card(window=[w[0], "2026-07-10"]), fp_of=lambda dt_: got.append(dt_) or "FP1")
    check(got == ["2026-07-10"], "birth: the fingerprint is asked for the date the card ran to")
    check(failed(run(card(input_fp=None))) == ["input_fp equals the script's fingerprint of the job"], "birth: a card without a fingerprint")
    check(failed(run(card(cycles=[]))) == ["the card has cycles"], "birth: a card without cycles")
    check(failed(run(card(), others_cycles=(100, 80))) == ["the cycle count differs from the other cards"], "birth: the same cycle count as another card")
    check(failed(run(card(), champ_cycles=100)) == ["the cycle count differs from the champion's S1D card"], "birth: the champion's cycle count")
    check(not any("champion" in n for n, _ok, _d in run(card(), champ_cycles=None)), "birth: no champion card, no champion check")
    check(not any("written after" in n for n, _ok, _d in run(card(), file_mtime=None)), "birth: no mtime, no file check")
    check(parse_utc("2026-10-19T09:20:45+00:00") == dt.datetime(2026, 10, 19, 9, 20, 45, tzinfo=dt.timezone.utc).timestamp() and parse_utc("junk") is None, "parse_utc: an offset time stamp and a junk one")
    # the numbers of the passport and the money
    good = {"income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}
    cert = {"passed": True, "hard_fail": [], "warn": [], "side_class": "two", "criteria": {}}
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: dict(good), lambda c: dict(good))
    check([n for n, ok, _d in res if not ok] == [] and len(res) == 5, "numbers: a verdict with and without the config, the extraction equal to cell_metric, closed + end mark = income")
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: dict(good), lambda c: dict(good, yearly=0.51))
    check([n for n, ok, _d in res if not ok] == ["the extraction equals t514.cell_metric (income, floor, yearly, trades to 1e-9)"], "numbers: a yearly ratio that differs from cell_metric")
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: dict(good, endmark=7.0), lambda c: dict(good))
    check([n for n, ok, _d in res if not ok] == ["closed + end mark = income"], "numbers: income that is not closed + end mark")
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: None, lambda c: None)
    check([n for n, ok, _d in res if not ok] == ["the card has hourly curves and a measured leg"], "numbers: a card without hourly curves")
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k: (_ for _ in ()).throw(KeyError("x")), lambda c: dict(good), lambda c: dict(good))
    check("the passport function returns a verdict" in [n for n, ok, _d in res if not ok], "numbers: a judge that raises is a failed check")
    rows = [{"sym": s, "name": "%s_%s" % (st, i), "stratum": st} for s in ("AUDCAD", "EURCAD") for st in STRATA for i in range(3)]
    pk = pick_mini(rows)
    check([(t, r["sym"], r["stratum"], r["name"]) for t, r in pk] == [("M1", "AUDCAD", "control", "control_0"), ("M2", "AUDCAD", "r1_band1", "r1_band1_0"), ("M3", "AUDCAD", "r1_band3", "r1_band3_0")], "pick_mini: the first control, band1 and band3 candidate of the pair")
    try:
        pick_mini([r for r in rows if r["stratum"] != "r1_band3"])
        refused = False
    except SystemExit:
        refused = True
    check(refused, "pick_mini: a plan without a band3 candidate is refused")
    info = {"pair": "AUDCAD", "when": "w", "md5": "m", "run_path_fp": "r", "plan_sha": "p", "started": "s", "wall_min": 9.0, "core": core, "judge_version": "j", "pre": "pre", "ok": True}
    res_ok = [{"tag": "M1", "pair": "AUDCAD", "stratum": "control", "name": "f_a", "S": 1.5, "ok": True, "checks": [("c", True, "d")]}]
    txt = render_mini(res_ok, info)
    lines = txt.split("\n")
    check(lines[1].startswith(PROV) and "MINI-RUN VERDICT: OK - 1 of 1" in txt and "WALL TIME: 9.0 min against the prediction of at most 12: HIT" in txt and MINI_PRED in txt, "render_mini: provenance line second, the prediction, the wall time and the verdict")
    txt2 = render_mini([dict(res_ok[0], ok=False, checks=[("c", False, "d")])], dict(info, ok=False, wall_min=13.0))
    check("NOT OK" in txt2 and "FAILED: c" in txt2 and "MISS" in txt2 and "FAIL c: d" in txt2, "render_mini: a failed check and a late call are shown")


def _c(sym, stratum, passed=True, he=None, hm=None, y=None, **kw):
    _c.n += 1
    c = {"sym": sym, "name": "f_%s%d" % (sym[:2], _c.n), "stratum": stratum, "passed": passed, "hard_fail": [], "stopped": False, "H": {"early": he, "mid": hm},
         "income": None, "closed": None, "endmark": None, "floor": None, "yearly": y, "trades": None}
    c.update(kw)
    return c


_c.n = 0


def _pop(sym, tt, tf, ft, ff, stratum="r1_band1"):
    """Passport passers by their (early, mid) hang-free flags: TT, TF, FT, FF counts."""
    out = []
    for (he, hm), n in (((True, True), tt), ((True, False), tf), ((False, True), ft), ((False, False), ff)):
        out += [_c(sym, stratum, True, he, hm) for _ in range(n)]
    return out


def _t_stats(check, near):
    # --- (12)
    def mk12(sym, r1_pass, r1_n, ct_pass, ct_n):
        return [_c(sym, "r1_band1", i < r1_pass) for i in range(r1_n)] + [_c(sym, "control", i < ct_pass) for i in range(ct_n)]
    eq = mk12("AUDCAD", 6, 12, 3, 6)
    it = p12(eq, 0)
    check(it["hit"] is True and near(pooled_diff(eq), 0.0), "p12: equal rates (6/12 against 3/6) are a HIT")
    check(p12(mk12("AUDCAD", 5, 12, 3, 6), 0)["hit"] is False, "p12: a lower R1 rate is a MISS")
    check(p12(mk12("AUDCAD", 7, 12, 3, 6), 0)["hit"] is True, "p12: a higher R1 rate is a HIT")
    unj = mk12("AUDCAD", 6, 12, 3, 6) + [_c("AUDCAD", "r1_band1", None) for _ in range(30)]
    check(near(pooled_rates(unj)[0], 0.5) and p12(unj, 0)["hit"] is True, "p12: candidates without a verdict are left out of the rates")
    check(p12([_c("AUDCAD", "control", True)], 0)["hit"] is None, "p12: no R1 candidate, nothing to score")
    two = mk12("AUDCAD", 12, 12, 3, 6) + mk12("EURCAD", 2, 12, 3, 6)
    it = p12(two, 0)
    check(it["hit"] is True and "pairs with the R1 rate at least the controls': 1 of 2" in it["value"] and "without AUDCAD -33.3 MISS" in it["alts"][1] and "without EURCAD +50.0 HIT" in it["alts"][1] and "the verdict flips when one pair is left out: AUDCAD" in it["alts"][2], "p12: pooled HIT carried by one pair, the pair and the flip are named")
    check(it["value"].startswith("R1 14/24 = 0.583, controls 6/12 = 0.500, difference +8.3 points"), "p12: the counts are printed")
    itb = p12(two, 40)
    check("valid replicates" in itb["alts"][0], "p12: the bootstrap interval is printed when asked")
    # --- (13): seven pairs, k of them hold
    def mk13(k, alt_split=False, r1_passers=5):
        out = []
        for i, s in enumerate(PAIRS):
            a, b = (1.0, 1.0) if i < k else (0.5, 1.0)
            out += [_c(s, "r1_band1", True, y=a) for _ in range(r1_passers)] + [_c(s, "r1_band1", False, y=-9.0) for _ in range(3)]
            if alt_split:
                out += [_c(s, "control", True, y=2.0) for _ in range(6)] + [_c(s, "control", False, y=0.0) for _ in range(6)]
            else:
                out += [_c(s, "control", j < 6, y=b) for j in range(12)]
        return out
    check(p13(mk13(4))["hit"] is True and p13(mk13(3))["hit"] is False, "p13: 4 of 7 pairs is the bar")
    check(near(pair_medians(mk13(7), "AUDCAD")["m_r1p"], 1.0) and pair_medians(mk13(7), "AUDCAD")["n_ct"] == 12 and pair_medians(mk13(7), "AUDCAD")["n_ctp"] == 6, "p13: R1 passers only, all controls and control passers counted")
    it = p13(mk13(7, True))
    check(it["hit"] is True and "alternative reading (against the control passers): 0 of 7" in it["value"] and "alternative reading would score MISS" in "\n".join(it["alts"]), "p13: the literal reading holds and the alternative does not; both are printed")
    check(near(pair_medians(mk13(7, True), "AUDCAD")["m_ct"], 1.0) and near(pair_medians(mk13(7, True), "AUDCAD")["m_ctp"], 2.0), "p13: the median of all controls against that of the control passers")
    nor1 = [c for c in mk13(7) if not (c["sym"] == "AUDCAD" and is_r1(c) and c["passed"])]
    check(p13(nor1)["hit"] is True and pair_medians(nor1, "AUDCAD")["m_r1p"] is None and not holds13(pair_medians(nor1, "AUDCAD")), "p13: a pair without an R1 passer does not hold (6 of 7 still pass the bar)")
    check(p13([c for c in nor1 if c["sym"] not in ("EURCAD", "GBPCAD", "GBPCHF")])["hit"] is False, "p13: 3 holding pairs of 6 are not 4")
    check(any("R1 passers  5  median" in x for x in p13(mk13(7))["alts"]) and not any("5*" in x for x in p13(mk13(7))["alts"][:7]), "p13: a group of 5 is not thin")
    check(any("R1 passers  4* median" in x for x in p13(mk13(7, False, 4))["alts"]), "p13: a group of 4 is thin")
    check(any("without AUDCAD 6 of 6" in x for x in p13(mk13(7))["alts"]), "p13: leave-one-pair-out counts")
    vf13 = p13(mk13(4), lambda a, b: "win" if b > a else ("tie" if b == a else "loss"))["alts"]
    check(vf13[0].endswith("tie-band verdict vs controls tie") and vf13[4].endswith("tie-band verdict vs controls loss") and vf13[6].endswith("tie-band verdict vs controls loss"), "p13: the tie-band verdict (controls against R1 passers) is printed per pair")
    # --- (14): lifts by hand
    # early->mid: G2 = H_e: TT+TF = 50, hang-free on mid TT = 13 (0.26); out = FT+FF = 50, FT = 10 (0.20) -> 1.3
    # mid->early: G2 = H_m: TT+FT = 23, hang-free on early TT = 13 (0.565); out = TF+FF = 77, TF = 37 (0.481) -> 1.176
    pop = _pop("AUDCAD", 13, 37, 10, 40)
    lm = lift14(pop, "early", "mid")
    check(lm["n_g2"] == 50 and lm["hf_g2"] == 13 and lm["n_out"] == 50 and lm["hf_out"] == 10 and near(lm["ratio"], 1.3), "lift14: early -> mid on the planted population")
    ml = lift14(pop, "mid", "early")
    check(ml["n_g2"] == 23 and ml["hf_g2"] == 13 and ml["n_out"] == 77 and ml["hf_out"] == 37 and near(ml["ratio"], (13 / 23.0) / (37 / 77.0)), "lift14: mid -> early is the other quantity")
    check(lift_ok(lm["ratio"]) and not lift_ok(ml["ratio"]) and p14(pop, 0)["hit"] is False, "p14: HIT in one direction only is a MISS (the boundary 1.3 is met)")
    check(lift_ok(1.3) and not lift_ok(1.29) and lift_ok(math.inf) and not lift_ok(None) and lift_ok(1.3000000000000003), "lift_ok: the bar is 1.3, inclusive; infinity passes; undefined does not")
    sym_pop = _pop("AUDCAD", 30, 10, 10, 10)
    check(p14(sym_pop, 0)["hit"] is True and p14(sym_pop, 0)["alts"][0].startswith("early -> mid: HIT"), "p14: both directions above 1.3 is a HIT")
    junk = [_c("AUDCAD", "control", False, True, True) for _ in range(20)] + [_c("AUDCAD", "control", None, True, True) for _ in range(20)] + [_c("AUDCAD", "control", True, None, True) for _ in range(5)]
    check(lift14(pop + junk, "early", "mid") == lift14(pop, "early", "mid"), "lift14: a failed passport, an unjudged card or a candidate without the train flag are in neither group")
    zero_out = _pop("AUDCAD", 5, 5, 0, 10)
    z = lift14(zero_out, "early", "mid")
    check(z["share_out"] == 0.0 and z["ratio"] == math.inf and lift_ok(z["ratio"]), "lift14: a comparison group with no hang-free candidate is an infinite lift")
    check("INFINITE" in "\n".join(p14(zero_out, 0)["alts"]), "p14: the infinite lift is flagged")
    both0 = _pop("AUDCAD", 0, 10, 0, 10)
    check(lift14(both0, "early", "mid")["ratio"] is None and "UNDEFINED" in "\n".join(p14(both0, 0)["alts"]) and p14(both0, 0)["hit"] is False, "p14: both shares zero is undefined, flagged and not a lift")
    check(lift14(_pop("AUDCAD", 5, 5, 0, 0), "early", "mid")["ratio"] is None, "lift14: an empty comparison group is undefined")
    # pair-standardised: two pairs with different comparison shares
    two = _pop("AUDCAD", 4, 0, 5, 5) + _pop("EURCAD", 3, 3, 1, 9)
    st = lift_standardised(two, "early", "mid")
    # AUDCAD: G2 4 (hf 4), out share 0.5 -> expected 2.0; EURCAD: G2 6 (hf 3), out share 0.1 -> expected 0.6; lift = 7 / 2.6
    check(near(st, 7.0 / 2.6), "lift_standardised: hang-free G2 over the members times the pair's comparison share")
    check(lift_standardised(_pop("AUDCAD", 4, 0, 0, 5), "early", "mid") is None, "lift_standardised: a pair whose comparison share is zero adds nothing")
    it = p14(two, 0)
    check("without AUDCAD" in "\n".join(it["alts"]) and "inside R1 only" in "\n".join(it["alts"]) and "inside the controls only" in "\n".join(it["alts"]), "p14: leave-one-pair-out and the R1 / controls splits are printed")
    r1c = _pop("AUDCAD", 8, 2, 3, 7, "r1_band1") + _pop("AUDCAD", 1, 4, 4, 1, "control")
    sub_r1 = lift14([c for c in r1c if is_r1(c)], "early", "mid")
    check(sub_r1["n_g2"] == 10 and sub_r1["hf_g2"] == 8 and sub_r1["n_out"] == 10 and sub_r1["hf_out"] == 3, "p14: the R1-only split uses the R1 candidates only")
    check("(transfer beyond the rule R1 itself): G2 10 (hang-free 8), failing the train flag 10 (hang-free 3)" in "\n".join(p14(r1c, 0)["alts"]), "p14: the R1-only line carries the split's counts")
    itb = p14(sym_pop, 40)
    check("bootstrap 95 percent of the lift" in "\n".join(itb["alts"]), "p14: the bootstrap line")
    # --- (15)
    def g2_pop(counts_em, counts_me):
        out = []
        for s in PAIRS:
            # n G2 passers in direction early->mid (flag early True) and mid->early (flag mid True) per pair: a candidate with both flags counts in both
            a, b = counts_em.get(s, 0), counts_me.get(s, 0)
            both = min(a, b)
            out += [_c(s, "r1_band1", True, True, True) for _ in range(both)]
            out += [_c(s, "r1_band1", True, True, False) for _ in range(a - both)]
            out += [_c(s, "r1_band1", True, False, True) for _ in range(b - both)]
            out += [_c(s, "r1_band1", True, False, False) for _ in range(3)]
        return out
    four5 = dict((s, 5) for s in PAIRS[:4])
    four5.update(dict((s, 4) for s in PAIRS[4:]))
    check(p15(g2_pop(four5, four5))["hit"] is True, "p15: 4 pairs with exactly 5 G2 passers in both directions is a HIT")
    three5 = dict((s, 5) for s in PAIRS[:3])
    three5.update(dict((s, 4) for s in PAIRS[3:]))
    check(p15(g2_pop(three5, four5))["hit"] is False and p15(g2_pop(four5, three5))["hit"] is False, "p15: 3 pairs in either direction is a MISS")
    other = dict((s, 5) for s in PAIRS[3:])
    other.update(dict((s, 4) for s in PAIRS[:3]))
    it = p15(g2_pop(four5, other))
    check(it["hit"] is True and "the stricter reading (a pair must hold at least 5 in BOTH directions): 1 of 7 pairs (GBPCHF) -> MISS" in "\n".join(it["alts"]), "p15: different pairs in the two directions are a HIT on the primary reading and the strict reading is printed")
    c15 = g2_counts(g2_pop(four5, other), "early", PAIRS)
    check(c15["AUDCAD"] == 5 and c15["USDJPY"] == 4 and set(c15) == set(PAIRS), "g2_counts: per pair, passport and the train flag")
    check(g2_counts(g2_pop(four5, other), "mid", PAIRS)["AUDCAD"] == 4 and g2_counts([], "mid", PAIRS)["AUDCAD"] == 0, "g2_counts: the other direction, and an empty pair is zero")
    # --- (16): the four flag types of a passer (early, mid): TT, TF, FT, FF; the yearly ratio of each type is planted
    #     direction early: G2 = TT + TF against outside = FT + FF; direction mid: G2 = TT + FT against outside = TF + FF
    def mk16(k_em, k_me):
        out = []
        for i, s in enumerate(PAIRS):
            em, me = i < k_em, i < k_me
            tt, tf, ft, ff = {(True, True): (2.0, 1.0, 1.0, 0.0), (True, False): (0.0, 2.0, 0.0, 1.0), (False, True): (0.0, 0.0, 2.0, 1.0), (False, False): (0.0, 0.0, 0.0, 1.0)}[(em, me)]
            for (he, hm), y in (((True, True), tt), ((True, False), tf), ((False, True), ft), ((False, False), ff)):
                out += [_c(s, "r1_band1", True, he, hm, y=y) for _ in range(5)]
        return out
    check(p16(mk16(4, 4))["hit"] is True and p16(mk16(3, 4))["hit"] is False and p16(mk16(4, 3))["hit"] is False and p16(mk16(7, 7))["hit"] is True, "p16: 4 of 7 pairs in each direction is the bar")
    eqm = [_c("AUDCAD", "r1_band1", True, he, hm, y=1.0) for (he, hm) in ((True, True), (True, False), (False, True), (False, False)) for _ in range(5)]
    check(p16(eqm)["alts"][0].endswith("| holds") and p16(eqm)["alts"][7].endswith("| holds"), "p16: equal medians hold, in both directions")
    it16 = p16(mk16(4, 4))
    check("train early 4 of 7; train mid 4 of 7" in it16["value"] and any(x.startswith("train early AUDCAD  G2 10  median     1.500") and x.endswith("| holds") for x in it16["alts"]) and any(x.startswith("train mid   GBPCHF  G2 10  median     1.500") for x in it16["alts"])
          and any(x.startswith("train mid   USDCAD  G2 10  median     0.000") and x.endswith("does not hold") for x in it16["alts"]), "p16: the per-pair medians are printed with the direction")
    # per-pair planted medians by hand: both directions hold for pair 0 (tt 2, tf 1 | ft 1, ff 0 -> early 1.5 against 0.5; mid 1.5 against 0.5)
    g_e, o_e = g2_groups(mk16(7, 7), "early")
    check(len(g_e) == 70 and len(o_e) == 70 and near(med(yvals([c for c in g_e if c["sym"] == "AUDCAD"])), 1.5) and near(med(yvals([c for c in o_e if c["sym"] == "AUDCAD"])), 0.5), "g2_groups: early direction = flag early; outside = the passers failing it")
    # --- decisions and words
    def itm(i, hit, inc=False):
        return {"id": i, "text": "t", "hit": hit, "value": "v", "alts": [], "incomplete": inc}
    d = lambda *hs: decision_lines([itm(12 + i, h) for i, h in enumerate(hs)])          # noqa: E731
    check("dropped to 'dose lever on a champion only'" in d(False, True, True, True, True)[0], "decision: (12) MISS drops the proposal")
    check("costs money in the current regime" in d(True, False, True, True, True)[0], "decision: (12) HIT and (13) MISS states the price and stops")
    check("no passport or money cost" in d(True, True, True, True, True)[0], "decision: (12) and (13) HIT")
    check("drop G2" in d(True, True, False, True, True)[1] and "lawful structural gate" in d(True, True, True, True, True)[1] and "too few candidates" in d(True, True, True, False, True)[1], "decision: (14) fails -> drop G2; (14) and (15) -> a lawful gate; (14) only -> not a gate")
    check(d(None, True, True, True, True)[0].startswith("(12): PENDING") and d(True, None, True, True, True)[0].startswith("(12) HIT, (13): PENDING") and d(True, True, None, True, True)[1] == "(14): PENDING", "decision: unscored items are pending")
    inc = decision_lines([itm(12, True, True), itm(13, True), itm(14, True), itm(15, True), itm(16, True)])
    check(inc[0].startswith("(12): PENDING"), "decision: an incomplete item decides nothing")
    check(decision_lines([itm(12, True), itm(13, True), itm(14, True), itm(15, None), itm(16, True)])[1] == "(14) HIT, (15): PENDING", "decision: (14) HIT with (15) unscored")
    check(d(True, True, True, True, True)[-1] == "A SEARCH (stage 3) is not designed by any outcome of stage 2" and d(True, True, True, True, True)[-2] == "(16): information only", "decision: (16) is information, no search follows")
    check(word(True) == "HIT" and word(False) == "MISS" and word(None) == "NOT SCORABLE" and word(True, True) == "INCOMPLETE", "word: the four words")
    its = [itm(12, True), itm(13, False), itm(14, True), itm(15, True), itm(16, True)]
    for i in its:
        i["incomplete"] = False
    mark_incomplete(its, {"s2": 0, "s1a": 3})
    check([i.get("incomplete") for i in its] == [False, False, True, True, True] and "INCOMPLETE: 3 cards" in its[2]["alts"][0], "mark_incomplete: (14)-(16) read the history flags, (12) and (13) do not")
    its = [itm(12, True), itm(13, False), itm(14, True), itm(15, True), itm(16, True)]
    mark_incomplete(its, {"s2": 2, "s1a": 0})
    check(all(i["incomplete"] for i in its), "mark_incomplete: missing cards make every item incomplete")
    # --- helpers
    check(med([3, 1, 2]) == 2 and med([4, 1, 3, 2]) == 2.5 and med([None, 5]) == 5 and med([]) is None, "med: odd, even, None-skipping and empty")
    check(thin(4) and not thin(5) and mark(4) == "*" and mark(5) == " ", "thin: fewer than 5 is thin")
    check(ge(0.1 + 0.2, 0.3) and le(0.3, 0.1 + 0.2) and not ge(0.299, 0.3), "ge / le: a tie to nine digits is met")
    check(fr(None) == "n/a" and fr(math.inf) == "inf" and fr(1.234) == "1.23" and fr(2e9) == "inf", "fr: ratio formatting")
    check(hf_share([_c("A", "control", True, True, None), _c("A", "control", True, False, None)], "early") == 0.5 and hf_share([_c("A", "control", True, True, None)], "mid") is None, "hf_share: the share among candidates with the flag; none, none")
    lo, hi, n = boot_interval(pop, lambda r: lift14(r, "early", "mid")["ratio"], lambda c: c["sym"], 60, 5)
    check(n > 0 and lo <= hi, "boot_interval: an interval of the valid replicates")
    check(boot_interval(pop, lambda r: 1.0, lambda c: c["sym"], 0, 5) == (None, None, 0), "boot_interval: no replicates asked, none made")
    a1 = boot_interval(pop, lambda r: lift14(r, "early", "mid")["ratio"], lambda c: c["sym"], 60, 5)
    a2 = boot_interval(pop, lambda r: lift14(r, "early", "mid")["ratio"], lambda c: c["sym"], 60, 5)
    check(a1 == a2, "boot_interval: the same seed gives the same interval")
    check(boot_interval(pop, lambda r: None, lambda c: c["sym"], 10, 5) == (None, None, 0), "boot_interval: undefined replicates are not counted")
    inf_lo, inf_hi, inf_n = boot_interval(pop, lambda r: math.inf, lambda c: c["sym"], 10, 5)
    check(inf_n == 10 and inf_hi >= 1e8, "boot_interval: an infinite lift counts as a very large number")


def _t_tables(check, near):
    cands = []
    for i, s in enumerate(("AUDCAD", "EURCAD")):
        for st, n, base in (("r1_band1", 6, 10.0), ("control", 6, 4.0)):
            for j in range(n):
                cands.append(_c(s, st, j % 2 == 0 or st == "control", True, False, y=base + j, closed=100.0 * (base + j), endmark=-10.0 * (base + j), floor=50.0 + j, trades=200 + j, income=90.0 * (base + j)))
    cands.append(_c("AUDCAD", "r1_band2", False, False, True, hard_fail=["no_dead_side", "both_legs"], stopped=True))
    cands.append(_c("AUDCAD", "r1_band3", None))
    L = pass_tables(cands)
    txt = "\n".join(L)

    def tok(text, label):
        for ln in text.split("\n"):
            if ln.strip().startswith(label):
                return ln.split()
        return None
    check(tok(txt, "control") == ["control", "12", "12", "1.000"], "pass_tables: the control row counts and rates")
    check(tok(txt, "r1_band1") == ["r1_band1", "12", "6", "0.500"] and tok(txt, "r1_band2") == ["r1_band2", "1", "0", "0.000"] and tok(txt, "r1_band3") == ["r1_band3", "0", "0", "n/a"] and tok(txt, "R1 (all)") == ["R1", "(all)", "13", "6", "0.462"], "pass_tables: band rows and the R1 total (the unjudged candidate is left out)")
    check(tok(txt, "no_dead_side") == ["no_dead_side", "0", "1"] and tok(txt, "both_legs") == ["both_legs", "0", "1"] and "stopped out (a hard fail of finite_deposit): controls 0, R1 1" in txt, "pass_tables: failing criteria and stop-outs")
    check(tok(txt, "AUDCAD") == ["AUDCAD", "6/6", "3/6", "0/1", "0/0", "3/7", "-57.1"] and tok(txt, "EURCAD") == ["EURCAD", "6/6", "3/6", "0/0", "0/0", "3/6", "-50.0"], "pass_tables: per pair cells and the difference in points")
    vf = lambda a, b: "win" if b > a else "loss"                                    # noqa: E731
    T1 = "\n".join(paired_money_table(cands, "TITLE", False, vf))
    # per pair: R1 yearly 10..15 -> median 12.5, controls 4..9 -> 6.5; closed 100 x yearly -> 1250 against 650; end mark -10 x yearly -> -125 against -65; floors 50..55 on both (52.5)
    check(T1.startswith("TITLE") and tok(T1, "EURCAD")[:7] == ["EURCAD", "6", "1250", "-125", "52", "12.500", "202"] and tok(T1, "EURCAD")[7:] == ["|", "6", "650", "-65", "52", "6.500", "202", "|", "+600", "-60", "+0", "+6.000", "+0", "win"], "paired_money_table: medians per pair and the differences (closed, end mark, floor, yearly, trades) apart")
    check("won 2, lost 0, tied 0, no verdict 0 of 2 pairs" in T1 and "median of the pair differences: closed +600, end mark -60, floor +0, yearly +6.000, trades +0" in T1, "paired_money_table: the paired count and the median of the pair differences")
    T2 = "\n".join(paired_money_table(cands, "TITLE", True, vf))
    check(tok(T2, "EURCAD")[:3] == ["EURCAD", "3*", "1200"] and "thin: fewer than 5" in T2, "paired_money_table: passers only keeps the 3 R1 passers of the pair, thin")
    check("no verdict 2 of 2 pairs" in "\n".join(paired_money_table(cands, "T", False, None)), "paired_money_table: without a verdict function there is no verdict")
    pop = _pop("AUDCAD", 3, 2, 1, 4) + [_c("AUDCAD", "control", False, True, True)]
    g = "\n".join(g2_table(pop, ("AUDCAD", "EURCAD")))
    ra, re_ = tok(g, "AUDCAD"), tok(g, "EURCAD")
    check(ra is not None and ra[2:] == ["G2", "3/5", "out", "1/5", "|", "G2", "3/4*", "out", "2/6"] and re_[2:] == ["G2", "0/0*", "out", "0/0*", "|", "G2", "0/0*", "out", "0/0*"], "g2_table: G2 and outside counts per direction (the failed passport is in neither)")
    x = "\n".join(crosstab(pop + [_c("EURCAD", "control", False, False, False)]))
    check(tok(x, "early  passport passers") == ["early", "passport", "passers", "10", "5", "0.500"] and tok(x, "early  passport failers") == ["early", "passport", "failers", "2", "1", "0.500"]
          and tok(x, "mid    passport passers") == ["mid", "passport", "passers", "10", "4", "0.400"] and tok(x, "mid    passport failers") == ["mid", "passport", "failers", "2", "1", "0.500"], "crosstab: counts and shares of passers and failers in both eras")
    units = [{"seconds": 300.0, "peak_memory_mb": 10000.0, "core8": "41c36b9f"}, {"seconds": 400.0, "peak_memory_mb": 12000.0, "core8": "41c36b9f"}, {"seconds": 500.0, "peak_memory_mb": 11000.0, "core8": "41c36b9f"}]
    tl = throughput_lines(units)[0]
    check("3 cards, run time median 400 s max 500 s; peak memory median 11000 MB max 12000 MB; cores of the cards: 41c36b9f" in tl and "fleet cap 16" in tl, "throughput_lines: median and max of run time and memory")
    check("no card carries a run time" in throughput_lines([{}])[0], "throughput_lines: nothing to report")


def _t_load_report(check, near):
    plan = [{"sym": "AUDCAD", "name": "f_a", "stratum": "control"}, {"sym": "AUDCAD", "name": "f_b", "stratum": "r1_band1"}, {"sym": "EURCAD", "name": "f_c", "stratum": "r1_band3"}]
    s2 = {("AUDCAD", "f_a"): {"passed": True, "hard_fail": [], "stopped": False, "income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12},
          ("AUDCAD", "f_b"): {"passed": False, "hard_fail": ["no_dead_side"], "stopped": True}}
    s1a = [{"sym": "AUDCAD", "name": "f_a", "era": "early", "n365": 0}, {"sym": "AUDCAD", "name": "f_a", "era": "mid", "n365": 2}, {"sym": "AUDCAD", "name": "f_b", "era": "early", "n365": 1}]
    cs = candidates_table(plan, s2, s1a)
    check([c["name"] for c in cs] == ["f_a", "f_b", "f_c"] and cs[0]["H"] == {"early": True, "mid": False} and cs[1]["H"] == {"early": False, "mid": None} and cs[2]["H"] == {"early": None, "mid": None}, "candidates_table: hang-free = no basket, a missing document is None")
    check(cs[0]["passed"] is True and cs[1]["passed"] is False and cs[2]["passed"] is None and cs[0]["yearly"] == 0.5 and cs[0]["endmark"] == 6.0 and cs[1]["yearly"] is None and cs[1]["hard_fail"] == ["no_dead_side"] and cs[1]["stopped"] is True, "candidates_table: the verdict and the money of the card, None for a missing card")
    pop = []
    for s in PAIRS:
        pop += _pop(s, 6, 4, 3, 7, "r1_band1") + [_c(s, "control", j % 2 == 0, j % 3 == 0, j % 2 == 0, y=float(j)) for j in range(12)]
    items = score_all(pop, {"s2": 0, "s1a": 0}, 20, lambda a, b: "tie")
    check([i["id"] for i in items] == [12, 13, 14, 15, 16], "score_all: items (12) to (16) in order")
    info = {"when": "w", "flags": "", "md5": "m", "n_boot": 20, "judge": "jv", "plan_sha": "ps", "cores": "41c36b9f", "s2_read": 252, "s2_missing": 0, "s2_unjudged": 0, "s1a_read": 504, "s1a_missing": 0, "window_bad": 0, "stopped": 0, "tail": ["tail line"]}
    txt = render_score(items, pop, info, lambda a, b: "tie")
    ls = txt.split("\n")
    check(ls[1].startswith(PROV) and "predict_1019s1 (12) (13) and predict_1024s2 (14)-(16)" in ls[1], "render_score: the provenance line is second and names the predictions")
    for n in (12, 13, 14, 15, 16):
        check(any(x.startswith("(%d) " % n) for x in ls), "render_score: item (%d) is printed" % n)
    check("SCORE:" in txt and "DECISION RULES of predict_1024s2" in txt and "PASSPORT lab-4y on OUR tape" in txt and "G2 YIELD AND TRANSFER" in txt and "PASSPORT AGAINST THE HISTORY FLAGS" in txt and "tail line" in txt, "render_score: score, decisions, tables and the tail")
    check("DOCUMENTS: S2 cards 252 read, 0 missing or unreadable, 0 without a passport verdict; S1a history units 504 read, 0 missing" in txt, "render_score: the document counts")
    items2 = score_all(pop, {"s2": 5, "s1a": 0}, 0)
    check(all(i.get("incomplete") for i in items2) and "INCOMPLETE" in render_score(items2, pop, info) and "0 HIT, 0 MISS, 5 incomplete" in render_score(items2, pop, info), "render_score: missing cards make a half-finished campaign INCOMPLETE, never a MISS")


def _t_commands(check, near):
    import tempfile
    draws = dict((s_, _fake_draw(s_)) for s_ in PAIRS)
    with tempfile.TemporaryDirectory() as td:
        # --plan / --check-plan
        path = os.path.join(td, "plan.json")
        logs = []
        rc = cmd_plan(path, logs.append, draws, lambda r, d: {"problems": []})
        rows = S1.load_plan(path)
        check(rc == 0 and len(rows) == 252 and rows == plan_s2(draws), "cmd_plan: a clean lint writes the 252-row plan")
        check(any("252 cards (control 84, r1_band1 56, r1_band2 56, r1_band3 56)" in x for x in logs), "cmd_plan: the strata counts are logged")
        path2 = os.path.join(td, "plan2.json")
        logs.clear()
        rc = cmd_plan(path2, logs.append, draws, lambda r, d: {"problems": ["bad one"]})
        check(rc == 2 and not os.path.exists(path2) and any("PROBLEM bad one" in x for x in logs), "cmd_plan: a lint problem writes nothing and returns 2")
        logs.clear()
        check(cmd_check_plan(logs.append, path, draws, lambda r, d: {"problems": []}) == 0 and any("252 jobs, lint 0 problems" in x for x in logs), "cmd_check_plan: a clean plan returns 0")
        check(cmd_check_plan(logs.append, path, draws, lambda r, d: {"problems": ["x"]}) == 1, "cmd_check_plan: a problem returns 1")
        # --progress
        cat = os.path.join(td, "cat")
        os.makedirs(os.path.join(cat, "AUDCAD"))
        for r in [x for x in rows if x["sym"] == "AUDCAD"][:5]:
            with io.open(os.path.join(cat, "AUDCAD", r["name"] + ".json"), "w", encoding="utf-8") as f:
                f.write("{}")
        logs.clear()
        cmd_progress(logs.append, rows, cat)
        check("[T-613 s2] AUDCAD: 5 of 36 cards" in logs and "[T-613 s2] EURCAD: 0 of 36 cards" in logs and logs[-1] == "[T-613 s2] total 5 of 252 cards", "cmd_progress: cards per leg and in total")
        check(cards_present("AUDCAD", [x["name"] for x in rows if x["sym"] == "AUDCAD"], cat) == 5 and card_path("AUDCAD", "f_nope", cat) is None, "cards_present / card_path: the catalog is <catalog>/<SYM>/<name>.json")
        # --mini with a stub environment
        import contextlib

        def qmini(*args):
            with contextlib.redirect_stdout(io.StringIO()):
                return cmd_mini(*args)
        core = CORE_EXPECT8 + "c" * 56
        w = OURS_WINDOW
        names = [r["name"] for _t, r in pick_mini(rows)]
        state_path, report_path, mcat = os.path.join(td, "mini_state.json"), os.path.join(td, "mini.txt"), os.path.join(td, "mcat")
        good = {"income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}
        cert = {"passed": False, "hard_fail": ["no_dead_side"], "warn": [], "side_class": "two", "criteria": {}}
        calls = {"run": [], "now": [1000.0]}

        def mk_card(i, engine="remote-worker"):
            return {"window": [w[0], w[1]], "input_fp": "FP", "payload": {"provenance": {"core_sha256": core, "captured_at": "2000-01-01T00:00:00+00:00", "engine": engine}, "date_to": w[1] + "T00:00:00",
                                                                           "tick_count": 132_000_000, "spread_pad_pips": 0.3, "cycles": [{}] * (100 + i)}}

        def now():
            calls["now"][0] += 60.0
            return calls["now"][0]

        def run_leg_stub(sym, jobs, workers, log, rc=0, engine="remote-worker"):
            calls["run"].append((sym, sorted(jobs), workers))
            os.makedirs(os.path.join(mcat, sym), exist_ok=True)
            for i, n in enumerate(jobs):
                with io.open(os.path.join(mcat, sym, n + ".json"), "w", encoding="utf-8") as f:
                    f.write("{}")
            return rc
        stub_cards = {}

        def read_card(path):
            return stub_cards[os.path.basename(path)[:-5]]

        def env(rc=0, engine="remote-worker", lint=None, champ=5486):
            for i, n in enumerate(names):
                stub_cards[n] = mk_card(i, engine)
            cfg_pad = draws[MINI_PAIR]["padded"]
            return {"rows": rows, "draws": draws, "lint": lint or (lambda r, d: {"problems": []}), "run_leg": lambda sym, jobs, workers, log: run_leg_stub(sym, jobs, workers, log, rc), "local_core": lambda: core,
                    "read_card": read_card, "fp_for": lambda cfg, dt_: "FP", "champ_cycles": lambda: champ, "judge_version": "jv", "plan_sha": lambda: "psha", "state_path": state_path, "report_path": report_path,
                    "catalog": mcat, "now": now, "judge": lambda *a, **k: cert, "money_fn": lambda c: dict(good), "cell_fn": lambda c: dict(good)}
        # captured_at is far in the past in the stub, so the birth check must fail unless the stub clock is far in the past too: use a 'now' near 2000
        calls["now"][0] = 946_684_800.0 - 10.0

        def clean():
            import shutil
            shutil.rmtree(mcat, ignore_errors=True)
            for f_ in (state_path, report_path):
                if os.path.exists(f_):
                    os.remove(f_)
            calls["run"].clear()
            calls["now"][0] = 946_684_800.0 - 10.0
        logs.clear()
        check(qmini(True, False, logs.append, env()) == 0 and calls["run"] == [] and not os.path.exists(state_path), "cmd_mini --dry: lint and the picks only, nothing runs, nothing is written")
        check(qmini(False, False, logs.append, env(lint=lambda r, d: {"problems": ["bad"]})) == 2 and calls["run"] == [], "cmd_mini: a lint problem stops before the run")
        clean()
        logs.clear()
        rc = qmini(False, False, logs.append, env())
        st = read_json_or_none(state_path)
        check(rc == 0 and calls["run"] == [(MINI_PAIR, sorted(names), 3)] and st["ok"] is True and st["names"] == names and st["pair"] == MINI_PAIR and st["run_path_fp"] == run_path_fp() and st["plan_sha"] == "psha", "cmd_mini: three jobs of one pair on 3 workers, the state records the judgement and the run path")
        txt = io.open(report_path, encoding="utf-8").read()
        check("MINI-RUN VERDICT: OK - 3 of 3" in txt and "the leg directory held 0 other files" in txt and mini_ok(state_path, run_path_fp())[0], "cmd_mini: the report says OK and the gate of --run opens")
        logs.clear()
        rc = qmini(False, False, logs.append, env())
        check(rc == 2 and len(calls["run"]) == 1 and any("REFUSED: 3 of the 3 mini cards already exist" in x for x in logs), "cmd_mini: cards that already exist refuse a second call (their birth cannot be shown again)")
        os.remove(report_path)
        rc = qmini(False, True, logs.append, env())
        check(rc == 0 and len(calls["run"]) == 1 and os.path.exists(report_path), "cmd_mini --judge-only: re-judges the recorded call without running")
        clean()
        check(qmini(False, True, logs.append, env()) == 2 and calls["run"] == [], "cmd_mini --judge-only: without a recorded call there is nothing to judge")
        clean()
        rc = qmini(False, False, logs.append, env(engine="local"))
        st = read_json_or_none(state_path)
        txt = io.open(report_path, encoding="utf-8").read()
        check(rc == 1 and st["ok"] is False and "MINI-RUN VERDICT: NOT OK" in txt and "engine is the farm worker" in txt and not mini_ok(state_path, run_path_fp())[0], "cmd_mini: a failed check is NOT OK, exit 1, and the gate of --run stays shut")
        clean()
        logs.clear()
        rc = qmini(False, False, logs.append, env(rc=2))
        check(rc == 2 and read_json_or_none(state_path)["ok"] is False and not os.path.exists(report_path) and any("dispatch refused (rc 2)" in x for x in logs), "cmd_mini: a refused dispatch is exit 2, no report, state not OK")
        # mini_results / mini_gate
        picked = pick_mini(rows)
        res = mini_results(picked, dict((n, draws[MINI_PAIR]["padded"][n]) for n in names), dict((n, (None, None)) for n in names), 0.0, core, lambda c, d: "FP", None)
        check(len(res) == 3 and not any(r["ok"] for r in res) and res[0]["checks"] == [("the card exists", False, "missing")] and not mini_gate(res, picked), "mini_results: a missing card fails its result and the gate")
        check(mini_gate([{"ok": True}] * 3, picked) and not mini_gate([{"ok": True}] * 2, picked) and not mini_gate([{"ok": True}, {"ok": True}, {"ok": False}], picked), "mini_gate: every picked candidate must have a passing result")
        write_json(os.path.join(td, "deep", "a.json"), {"k": 1})
        check(read_json_or_none(os.path.join(td, "deep", "a.json")) == {"k": 1} and read_json_or_none(os.path.join(td, "nope.json")) is None, "write_json / read_json_or_none: a round trip, a missing file is None")


def _t_load_cmd(check, near):
    import tempfile
    draws = dict((s_, _fake_draw(s_)) for s_ in PAIRS)
    rows = plan_s2(draws)
    ok_unit = {"passed": True, "hard_fail": [], "stopped": False, "window_ok": True, "core8": "41c36b9f", "seconds": 300.0, "peak_memory_mb": 10000.0, "income": 1.0, "closed": 1.0, "endmark": 0.0, "floor": 1.0, "yearly": 0.5, "trades": 3}
    paths = {}

    def finder(sym, name):
        return paths.get((sym, name))

    def loader(path, sym, name, cfg):
        return paths[(sym, name)] if isinstance(paths[(sym, name)], dict) else None
    for r in rows[:100]:
        paths[(r["sym"], r["name"])] = dict(ok_unit)
    paths[(rows[0]["sym"], rows[0]["name"])] = dict(ok_unit, window_ok=False)
    paths[(rows[1]["sym"], rows[1]["name"])] = "unreadable"
    s1a = [{"sym": r["sym"], "name": r["name"], "era": e, "n365": 0 if r["stratum"] == "control" else 1} for r in rows for e in ERAS]
    logs = []
    data = load_all(logs.append, rows, draws, finder, loader, lambda log: (s1a, 3))
    check(len(data["s2"]) == 99 and data["s2_missing"] == 153 and data["window_bad"] == 1 and data["s1a_missing"] == 3 and data["s1a"] == s1a and data["plan"] is rows, "load_all: cards read, missing (absent or unreadable), clamped windows and the history units")
    check(("AUDCAD", rows[1]["name"]) not in data["s2"] and ("AUDCAD", rows[0]["name"]) in data["s2"] and "[T-613 s2] 50 cards read" in logs, "load_all: an unreadable card is missing, a clamped one is read and counted, progress is logged")
    bad_draws = dict(draws)
    bad_draws["AUDCAD"] = dict(draws["AUDCAD"], padded=dict(draws["AUDCAD"]["padded"]))
    bad_draws["AUDCAD"]["padded"][rows[0]["name"]] = dict(bad_draws["AUDCAD"]["padded"][rows[0]["name"]], lots_base_buy=9.0)
    try:
        load_all(logs.append, rows, bad_draws, finder, loader, lambda log: ([], 0))
        refused = False
    except SystemExit:
        refused = True
    check(refused, "load_all: a draw file that changed after the plan is refused")
    meta = {"when": "w", "flags": "", "md5": "m", "judge": "jv", "plan_sha": "ps"}
    for r in rows:
        paths[(r["sym"], r["name"])] = dict(ok_unit, passed=(None if r["name"] == rows[5]["name"] else True))
    data2 = load_all(logs.append, rows, draws, finder, loader, lambda log: (s1a, 0))
    check(data2["s2_missing"] == 0, "load_all: every card present")
    txt = make_report(data2, 0, lambda a, b: "tie", meta)
    check("DOCUMENTS: S2 cards 252 read, 0 missing or unreadable, 1 without a passport verdict; S1a history units 504 read, 0 missing" in txt, "make_report: a card whose judge did not compute is counted as unjudged")
    check("INCOMPLETE" in txt and "0 HIT, 0 MISS, 5 incomplete" in txt, "make_report: an unjudged card makes the items incomplete")
    check("cores of the cards: 41c36b9f" in txt and "(core 41c36b9f," in txt and "judge jv" in txt and "plan_s2.json (sha256 ps)" in txt and "script md5 m" in txt, "make_report: the core, the judge version, the plan hash and the script md5 are in the provenance line")
    data3 = dict(data2, s2_missing=0, s1a_missing=0)
    for k in list(data3["s2"]):
        data3["s2"][k] = dict(ok_unit, stopped=(k[1] == rows[7]["name"]))
    txt3 = make_report(data3, 0, lambda a, b: "tie", meta)
    check("stopped out: 1" in txt3 and "0 without a passport verdict" in txt3 and "0 incomplete" in txt3.split("SCORE:")[1].split("\n")[0], "make_report: stop-outs counted, a complete campaign has no incomplete item")
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "score.txt")
        import contextlib
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            rc = cmd_score(out, 0, lambda m: None, data3)
        written = io.open(out, encoding="utf-8").read()
        check(printed.getvalue() == written + chr(10), "cmd_score: the report is also printed")
        check(rc == 0 and written.split("\n")[0].startswith("T-613 STAGE 2: predictions (12)") and "script md5" in written, "cmd_score: the report is written to the path given")
    d1 = {"sym": "AUDCAD", "name": "f_a", "era": "early", "n365": 0}
    check(candidates_table([{"sym": "AUDCAD", "name": "f_a", "stratum": "control"}], {}, [d1])[0]["H"]["early"] is True, "candidates_table: n365 == 0 is hang-free")


def _t_money_main(check, near):
    # the money extraction on a tiny synthetic card with hourly curves: closed by hand, end mark = the floating of the last hour, equal to t514.cell_metric
    import math
    import t508_floor_levers as T8
    a, b = T8._ep(OURS_WINDOW[0]), T8._ep(OURS_WINDOW[1])
    ep = [a + 3600 * i for i in range(24 * 60)]
    fl_l = [-5.0 * math.sin(i / 50.0) - 1.0 for i in range(len(ep))]
    fl_s = [-3.0 * math.cos(i / 70.0) - 1.0 for i in range(len(ep))]
    mg = [10.0] * len(ep)

    def cyc(d, o, c, prof, closed=True):
        return {"direction": d, "levels": 1, "open_time": o, "close_time": c, "lifetime_hours": 24.0, "profit": prof, "closed": closed, "close_reason": "tp" if closed else None, "lot_seconds": 1.0}
    card = {"window": [OURS_WINDOW[0], OURS_WINDOW[1]], "symbol": "AUDCAD", "payload": {
        "hourly_curves": {"long": {"hour_epoch": ep, "floating_min": fl_l, "floating_max": fl_l, "floating_close": fl_l, "margin_close": mg},
                          "short": {"hour_epoch": ep, "floating_min": fl_s, "floating_max": fl_s, "floating_close": fl_s, "margin_close": mg}},
        "cycles": [cyc(1, "2022-06-02T00:00:00", "2022-06-03T00:00:00", 4.0), cyc(-1, "2022-06-04T00:00:00", "2022-06-05T00:00:00", 6.0), cyc(1, "2022-07-04T00:00:00", None, 0.0, False)]}}
    m = card_money(card)
    cm = _cell_metric(card)
    check(near(m["closed"], 10.0) and m["trades"] == 2 and near(m["endmark"], fl_l[-1] + fl_s[-1]) and near(m["income"], 10.0 + fl_l[-1] + fl_s[-1]), "card_money: closed profit by hand, the end mark is the floating of the last hour, trades = closed cycles")
    years = (b - a) / T8._YEAR
    check(m["floor"] > 0 and near(m["yearly"], (m["income"] / years) / m["floor"]), "card_money: yearly = income per year over the floor, the years of the ours window")
    check(near(m["income"], cm["income"]) and near(m["floor"], cm["floor"]) and near(m["yearly"], cm["yearly"]) and m["trades"] == cm["trades"], "card_money: equal to t514.cell_metric")
    check(card_money({"payload": {"cycles": []}}) is None and _cell_metric({"payload": {}}) is None, "card_money: a card without hourly curves has no money")
    # main(): the arguments reach the right command
    seen = []
    keep = dict((k, globals()[k]) for k in ("cmd_plan", "cmd_check_plan", "cmd_mini", "cmd_run", "cmd_progress", "cmd_score", "self_test"))
    try:
        globals()["cmd_plan"] = lambda *a: seen.append(("plan",) + a) or 0
        globals()["cmd_check_plan"] = lambda *a: seen.append(("check",) + a) or 0
        globals()["cmd_mini"] = lambda *a: seen.append(("mini",) + a) or 0
        globals()["cmd_run"] = lambda *a: seen.append(("run",) + a) or 0
        globals()["cmd_progress"] = lambda *a: seen.append(("progress",) + a) or 0
        globals()["cmd_score"] = lambda *a: seen.append(("score",) + a) or 0
        globals()["self_test"] = lambda *a: seen.append(("self",)) or 0
        main(["--plan", "--write", "x.json"])
        main(["--check-plan"])
        main(["--mini", "--dry"])
        main(["--mini", "--judge-only"])
        main(["--run", "--workers", "9", "--only", "audcad, eurcad"])
        main(["--run"])
        main(["--progress"])
        main(["--score", "--write", "o.txt", "--boot", "7"])
        main(["--self-test"])
    finally:
        globals().update(keep)
    check(seen == [("plan", "x.json"), ("check",), ("mini", True, False), ("mini", False, True), ("run", 9, ["AUDCAD", "EURCAD"]), ("run", DEFAULT_WORKERS, None), ("progress",), ("score", "o.txt", 7), ("self",)], "main: every option reaches its command with its arguments: %s" % seen)


def _t_details1(check, near):
    """Boundaries and texts of the plumbing: helpers, lint messages, the commands' logs, the mini-run's judging."""
    import copy
    import contextlib
    import tempfile
    import types
    # ---- helpers
    check(ge(0.3 - EPS, 0.3) and le(0.3 + EPS, 0.3) and not ge(0.3 - 3 * EPS, 0.3) and not le(0.3 + 3 * EPS, 0.3), "ge / le: a tie to EPS is met, three EPS is not")
    check(fr(1e6) == "1000000.00" and fr(1000001.0) == "inf" and fr(0.0) == "0.00" and fr(math.inf) == "inf", "fr: a million is printed, above it is infinite")
    check(med([1, 2, 3, 4, 5]) == 3 and med([1, 2, 3]) == 2 and med([1, 2, 3, 4, 5, 6]) == 3.5 and med([5, 1, 4, 2, 3, 9, 7]) == 4 and med([2, 1]) == 1.5, "med: odd and even sizes")
    check(fd(-0.2) == "+0" and fd(0.2) == "+0" and fd(-0.7) == "-1" and fd(0.7) == "+1" and fd(None) == "n/a" and fd(-0.0004, "%+.3f") == "+0.000", "fd: a difference that rounds to zero is +0, never -0")
    check(cfg_sha({"a": 1, "b": 2}) == cfg_sha({"b": 2, "a": 1}) and len(cfg_sha({"a": 1})) == 16 and cfg_sha({"a": 1}) != cfg_sha({"a": 2}), "cfg_sha: key order does not matter, 16 characters, a value matters")
    check(_close(None, None) and not _close(None, 1.0) and not _close(1.0, None) and _close(1e6, 1e6 + 5e-4) and not _close(1e6, 1e6 + 5e-3) and _close(0.0, 0.0) and not _close(1.0, 1.0 + 1e-6), "_close: None only equals None, a relative tolerance of 1e-9")
    check(decompose({"income": 1.0, "closed": 1.0, "floor": 0.5, "trades": 1}, 1.0)["yearly"] == 2.0, "decompose: a floor of 0.5 has a ratio")
    # ---- lint texts
    draws = dict((s_, _fake_draw(s_)) for s_ in PAIRS)
    rows = plan_s2(draws)
    keys = set((r["sym"], r["name"]) for r in rows)

    def lint(rows2=rows, draws2=draws, valid=lambda s, c: [], ks=keys):
        return check_plan(rows2, draws2, _fake_champ, lambda s: FAKE_REF, valid, PAIRS, ks)["problems"]
    d7 = copy.deepcopy(draws)
    for i in range(7):
        d7["AUDCAD"]["padded"][rows[0]["name"]]["zz_extra_%d" % i] = i
    msg = [x for x in lint(plan_s2(d7), d7) if "not the champion of today" in x]
    check(len(msg) == 1 and msg[0].endswith("(differs in zz_extra_0, zz_extra_1, zz_extra_2, zz_extra_3, zz_extra_4)"), "lint: at most five differing fields are listed")
    check(lint(valid=lambda s, c: ["x" * 300])[0].endswith("validate(): " + "x" * 160), "lint: a validate() message is cut at 160 characters")
    rows_wo = [r for r in rows if not (r["sym"] == "AUDCAD" and r["stratum"] == "r1_band3")]
    check("AUDCAD r1_band3: 0 candidates, the design has 8" in lint(rows_wo), "lint: a stratum with no candidate is counted as 0")
    # ---- lint_real with fake champion modules and a synthetic S1a plan
    calls = []
    fake_rm = types.ModuleType("t215_realmoney")
    fake_rm.set_profile = lambda name: calls.append(("profile", name))
    fake_rm.champion_config = lambda sym, prof=None: calls.append(("cfg", sym, prof)) or _fake_champ(sym)
    fake_r = types.ModuleType("t485_reserve")
    fake_r.champion_ref = lambda sym: ("CAT", "abcdef12ffff")
    saved = dict((k, sys.modules.get(k)) for k in ("t215_realmoney", "t485_reserve"))
    old_pp, old_cp = S1.PLAN_PATH, S1.cfg_problems
    with tempfile.TemporaryDirectory() as td:
        S1.PLAN_PATH = os.path.join(td, "plan_%s.json")
        S1.cfg_problems = lambda s, c: []
        sys.modules["t215_realmoney"], sys.modules["t485_reserve"] = fake_rm, fake_r
        try:
            rep = lint_real(rows, draws)
            check(rep["problems"] == [] and [c for c in calls if c[0] == "cfg"] == [("cfg", s_, "robo") for s_ in PAIRS] and ("profile", "robo") in calls, "lint_real: no S1a plan, no comparison; the champion config is read once per pair in the robo book")
            s1a_rows = [{"sym": r["sym"], "arm": r["name"], "era": "early"} for r in rows] + [{"sym": r["sym"], "arm": r["name"], "era": "mid"} for r in rows[:100]]
            S1.write_plan(s1a_rows, S1.PLAN_PATH % "s1a")
            check(lint_real(rows, draws)["problems"] == [], "lint_real: the candidates are those of the S1a plan (the first era's rows decide)")
            S1.write_plan(s1a_rows[1:], S1.PLAN_PATH % "s1a")
            check(any("differ from the S1a plan's" in x for x in lint_real(rows, draws)["problems"]), "lint_real: a candidate missing from the S1a plan is a problem")
        finally:
            S1.PLAN_PATH, S1.cfg_problems = old_pp, old_cp
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v
    # ---- the commands' logs
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "p.json")
        logs = []
        many = lambda r, d: {"problems": ["p%d" % i for i in range(40)]}                   # noqa: E731
        cmd_plan(path, logs.append, draws, many)
        check(sum(1 for x in logs if x.startswith("  PROBLEM ")) == 30, "cmd_plan: at most 30 problems are printed")
        logs.clear()
        cmd_plan(path, logs.append, draws, lambda r, d: {"problems": [] if d is draws else ["not the given draws"]})
        sha = S1.file_sha(path)
        check(any(("sha256 " + sha[:12] + " ->") in x for x in logs), "cmd_plan: the plan's sha256 is printed to 12 characters")
        thin_draws = copy.deepcopy(draws)
        for s_ in PAIRS:
            thin_draws[s_]["strata"]["r1_band3"] = []
        logs.clear()
        cmd_plan(os.path.join(td, "t.json"), logs.append, thin_draws, lambda r, d: {"problems": []})
        check(any("196 cards (control 84, r1_band1 56, r1_band2 56, r1_band3 0)" in x for x in logs), "cmd_plan: a stratum without rows is logged as 0")
        logs.clear()
        cmd_check_plan(logs.append, path, draws, many)
        check(sum(1 for x in logs if x.startswith("  PROBLEM ")) == 30 and ("(sha256 " + sha[:12] + "):") in logs[0], "cmd_check_plan: at most 30 problems, the sha256 to 12 characters")
        keep = load_draws
        globals()["load_draws"] = lambda: draws
        try:
            good_draws = lambda r, d: {"problems": [] if d is draws else ["not the patched draws"]}          # noqa: E731
            check(cmd_plan(os.path.join(td, "q.json"), logs.append, None, good_draws) == 0 and cmd_check_plan(logs.append, path, None, good_draws) == 0, "cmd_plan / cmd_check_plan: without draws they are read from the draw files")
            check(cmd_check_plan(logs.append, path, draws, good_draws) == 0, "cmd_check_plan: given draws are used as they are")
        finally:
            globals()["load_draws"] = keep
        check(cmd_progress(logs.append, rows, td) == 0, "cmd_progress: returns 0")
        # mini_ok with the default state path
        keep_ms = MINI_STATE
        globals()["MINI_STATE"] = os.path.join(td, "default_state.json")
        try:
            ok, why = mini_ok()
            check(not ok and "default_state.json" in why, "mini_ok: the default state path is MINI_STATE")
        finally:
            globals()["MINI_STATE"] = keep_ms
        ok, why = mini_ok(os.path.join(td, "given.json"), "abc")
        check("given.json" in why, "mini_ok: the given path is the one named")
    # ---- cmd_run texts
    legs, logs = [], []
    ok_fn = lambda: (True, "judged")                          # noqa: E731

    def leg_ok(sym, jb, workers, log):
        legs.append(sym)
        return 0
    cmd_run(8, None, logs.append, leg_ok, lambda r, d: {"problems": ["q%d" % i for i in range(25)]}, ok_fn, rows, draws)
    check(sum(1 for x in logs if x.startswith("  PROBLEM ")) == 20, "cmd_run: at most 20 lint problems are printed")

    def leg_boom(sym, jb, workers, log):
        raise RuntimeError("y" * 400)
    logs.clear()
    cmd_run(8, ["EURCAD"], logs.append, leg_boom, lambda r, d: {"problems": []}, ok_fn, rows, draws)
    check(any(x.endswith("RuntimeError: " + "y" * 300) for x in logs) and any("leg EURCAD: rc 3 in " in x for x in logs), "cmd_run: a raised error is cut at 300 characters and is rc 3")
    logs.clear()
    cmd_run(8, ["EURCAD"], logs.append, leg_ok, lambda r, d: {"problems": []}, ok_fn, rows, draws)
    took = [x for x in logs if "leg EURCAD: rc 0 in " in x]
    check(len(took) == 1 and int(took[0].split(" in ")[1].split(" s")[0]) < 100 and " of 36" in took[0], "cmd_run: the leg's elapsed seconds are a difference")
    # ---- run_leg refusal text
    hooks = {"warm": lambda sym, a, b: (True, []), "dispatch": lambda name, jb, sym, d0, d1, flags, cat, **kw: ({}, {"f_x": "z" * 700}), "flags": [], "mem": lambda sym, a, b: 1.0,
             "retry": lambda fn, retries=2, log=print, between=None: fn()}
    with tempfile.TemporaryDirectory() as td:
        logs = []
        check(run_leg("AUDCAD", {"f_x": {}}, 4, logs.append, hooks, td) == 2, "run_leg: a refusal is 2")
        line = [x for x in logs if "farm refused AUDCAD" in x][0]
        check(len(line) == len("[T-613 s2] farm refused AUDCAD: ") + 600, "run_leg: the refusal text is cut at 600 characters")
    # ---- passport / unit details
    def boom(card_, sym_, profile_, card_ref=""):
        raise ValueError("e" * 300)
    check(passport_verdict({}, "AUDCAD", "f_a", {}, boom)["error"] == "ValueError: " + "e" * 120, "passport: a judge's error text is cut at 120 characters")
    cert = {"passed": True, "hard_fail": [], "warn": [], "side_class": "two", "criteria": {}}
    mon = {"income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}
    cm = _syn_card()
    cm["payload"]["metrics"] = {"stopped_out_at": "2023-01-01"}
    check(unit_of_card(cm, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: mon)["stopped"] is True, "unit: a stop-out recorded in the metrics counts")
    cl = _syn_card()
    for c in cl["payload"]["cycles"]:
        c.pop("lifetime_hours")
    check(unit_of_card(cl, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: mon)["longest"] == 0.0, "unit: a cycle without a lifetime is zero days")
    cw = _syn_card(window=("2022-06-01T00:00:00", "2026-07-15T00:00:00"))
    check(unit_of_card(cw, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: mon)["window_ok"] is True, "unit: the window is compared by date")
    # ---- birth details
    t0 = 1_800_000_000.0
    import datetime as dt
    cap = lambda off: dt.datetime.fromtimestamp(t0 + off, dt.timezone.utc).isoformat()          # noqa: E731
    core = CORE_EXPECT8 + "a" * 56
    w = OURS_WINDOW
    cfg = {"spread_pad_pips": 0.3}

    def card(**ov):
        c = {"window": [w[0], w[1]], "input_fp": "FP1", "payload": {"provenance": {"core_sha256": core, "captured_at": cap(30), "engine": "remote-worker"}, "date_to": w[1] + "T00:00:00", "tick_count": 132_000_000,
                                                                      "spread_pad_pips": 0.3, "cycles": [{}] * 100}}
        for k, v in ov.items():
            if k in ("window", "input_fp"):
                c[k] = v
            else:
                c["payload"][k] = v
        return c

    def run(c, fp_of=lambda d_: "FP1", file_mtime=t0 + 100, **kw):
        return judge_birth(c, cfg, "AUDCAD", t0, core, w, fp_of, (90, 80), 5486, file_mtime)

    def detail(res, name):
        return [d for n, ok, d in res if n == name][0]

    def failed(res):
        return [n for n, ok, _d in res if not ok]
    res = run(card())
    check(detail(res, "core_sha256 starts with 41c36b9f") == "41c36b9f" and detail(res, "core_sha256 equals the local core") == "41c36b9f / 41c36b9f", "birth: the core details are the first eight characters")
    check(detail(res, "the requested window, no clamp") == "['2022-06-01', '2026-07-15'] / 2026-07-15", "birth: the window detail is the card's window and the payload's end date")
    check(detail(res, "captured_at inside the call") == "30 s after the start" and detail(res, "the card file was written after the call started") == "100 s after the start", "birth: the time details are differences")
    check(detail(run(card(provenance={})), "core_sha256 starts with 41c36b9f") == "none", "birth: a card without a core says none")
    prov = lambda **ov: {"core_sha256": core, "captured_at": cap(30), "engine": "remote-worker", **ov}          # noqa: E731
    check(failed(run(card(provenance=prov(captured_at=cap(-300))))) == [], "birth: a card captured exactly 300 s before the call is born in it")
    check(failed(run(card(), file_mtime=t0)) == [] and failed(run(card(), file_mtime=t0 - 2.0)) == [] and failed(run(card(), file_mtime=t0 - 3.0)) == ["the card file was written after the call started"], "birth: the file may be written up to 2 s before the call's start")
    check(failed(run(card(window=[w[0] + "T00:00:00", w[1] + "T00:00:00"]))) == [], "birth: the window is compared by date")
    check(failed(run(card(tick_count=int(MIN_TICKS)))) == ["a four-year tape (ticks above 50 million)"] and failed(run(card(tick_count=int(MIN_TICKS) + 1))) == [], "birth: exactly 50 million ticks is not above 50 million")
    got = []
    c_nowin = card()
    del c_nowin["window"]
    failed(run(c_nowin, lambda d_: got.append(d_) or "FP1"))
    check(got == [w[1]], "birth: a card without a window is fingerprinted at the requested end")
    res = run(card(input_fp="0123456789abcdef"), lambda d_: "ABCDEFGHIJKLMNOP")
    check(detail(res, "input_fp equals the script's fingerprint of the job") == "0123456789 / ABCDEFGHIJ", "birth: the fingerprint detail is ten characters of each")
    check(failed(run(card(cycles=[{}]))) == [], "birth: one cycle is a card with cycles")
    # ---- judge_card_numbers
    good = {"income": 10.0, "closed": 4.0, "endmark": 6.0, "floor": 5.0, "yearly": 0.5, "trades": 12}
    flip = lambda card_, sym_, profile_, card_ref="": {"passed": "config" in card_, "hard_fail": [], "warn": [], "side_class": "s", "criteria": {}}          # noqa: E731
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, flip, lambda c: dict(good), lambda c: dict(good))
    check(detail(res, "the passport function returns a verdict").startswith("passed=True") and detail(res, "the verdict without the injected config is also computed").startswith("passed=False"), "numbers: the first verdict has the config injected, the second has not")
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k: cert, lambda c: dict(good), lambda c: None)
    check(failed(res) == ["the card has hourly curves and a measured leg"] and len(res) == 3, "numbers: money without a cell_metric answer fails the leg check and stops there")
    name_eq = "the extraction equals t514.cell_metric (income, floor, yearly, trades to 1e-9)"
    for k, v in (("income", 10.5), ("floor", 5.5), ("trades", 13), ("yearly", 0.6)):
        res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k_: cert, lambda c: dict(good), lambda c, k=k, v=v: dict(good, **{k: v}))
        check(failed(res) == [name_eq], "numbers: a different %s alone fails the equality with cell_metric" % k)
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k_: cert, lambda c: dict(good, endmark=6.000005), lambda c: dict(good))
    check(failed(res) == [], "numbers: closed + end mark equal to income to a relative 1e-6")
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k_: cert, lambda c: dict(good, endmark=6.0001), lambda c: dict(good))
    check(failed(res) == ["closed + end mark = income"], "numbers: closed + end mark off by 1e-4 is not income")
    # ---- the last boundaries: dates compared by their first ten characters, a design count of one, a tick count that is missing, tolerances met exactly
    wt = (w[0] + "T00:00:00", w[1] + "T00:00:00")
    check(failed(judge_birth(card(), cfg, "AUDCAD", t0, core, wt, lambda d_: "FP1", (90, 80), 5486, t0 + 100)) == [], "birth: a window given with a time of day is compared by date")
    got = []
    c_nowin2 = card()
    del c_nowin2["window"]
    judge_birth(c_nowin2, cfg, "AUDCAD", t0, core, wt, lambda d_: got.append(d_) or "FP1", (90, 80), 5486, t0 + 100)
    check(got == [w[1]], "birth: a card without a window is fingerprinted at the first ten characters of the requested end")
    keep_ticks = MIN_TICKS
    globals()["MIN_TICKS"] = 0.5
    try:
        check(failed(run(card(tick_count=None))) == ["a four-year tape (ticks above 0 million)"], "birth: a card without a tick count is not a tape")
    finally:
        globals()["MIN_TICKS"] = keep_ticks
    keep_pb = PER_BAND
    globals()["PER_BAND"] = 1
    try:
        check("AUDCAD r1_band3: 0 candidates, the design has 1" in lint(rows_wo), "lint: a missing stratum is a problem even when the design asks for one candidate")
    finally:
        globals()["PER_BAND"] = keep_pb
    check(_close(0.0, 1e-9) and not _close(0.0, 2e-9), "_close: a difference exactly at the tolerance is met")
    edge = {"income": 0.0, "closed": 1e-6, "endmark": 0.0, "floor": 5.0, "yearly": 0.0, "trades": 1}
    res = judge_card_numbers({"x": 1}, "AUDCAD", "f_a", {}, lambda *a, **k_: cert, lambda c: dict(edge), lambda c: dict(edge))
    check(failed(res) == ["closed + end mark = income"], "numbers: closed + end mark off by exactly the tolerance is not income")
    info = {"pair": "AUDCAD", "when": "w", "md5": "m", "run_path_fp": "r", "plan_sha": "p", "started": "s", "wall_min": 12.0, "core": core, "judge_version": "j", "pre": "pre", "ok": True}
    txt = render_mini([{"tag": "M1", "pair": "AUDCAD", "stratum": "control", "name": "f_a", "S": 1.5, "ok": True, "checks": [("c", True, "d")]}], info)
    check("local core 41c36b9f;" in txt and "WALL TIME: 12.0 min against the prediction of at most 12: HIT" in txt, "render_mini: the core to eight characters; exactly 12 minutes is in time")
    # ---- cmd_mini: defaults, the judge-only guards, the wall time
    with tempfile.TemporaryDirectory() as td:
        state_path, report_path, mcat = os.path.join(td, "ms.json"), os.path.join(td, "m.txt"), os.path.join(td, "mc")
        names = [r["name"] for _t, r in pick_mini(rows)]
        clock = [946_684_790.0]

        def now():
            clock[0] += 60.0
            return clock[0]
        ran = []

        def leg(sym, jobs, workers, log):
            ran.append(sorted(jobs))
            os.makedirs(os.path.join(mcat, sym), exist_ok=True)
            for n in jobs:
                with io.open(os.path.join(mcat, sym, n + ".json"), "w", encoding="utf-8") as f:
                    f.write("{}")
            return 0
        stub_card = {"window": [w[0], w[1]], "input_fp": "FP", "payload": {"provenance": {"core_sha256": core, "captured_at": "2000-01-01T00:00:00+00:00", "engine": "remote-worker"}, "date_to": w[1] + "T00:00:00",
                                                                           "tick_count": 132_000_000, "spread_pad_pips": 0.3, "cycles": []}}
        counter = [0]

        def read_card(path_):
            counter[0] += 1
            return dict(stub_card, payload=dict(stub_card["payload"], cycles=[{}] * (100 + counter[0])))
        env = {"rows": rows, "draws": draws, "lint": lambda r, d: {"problems": []}, "run_leg": leg, "local_core": lambda: core, "read_card": read_card, "fp_for": lambda cfg_, d_: "FP", "champ_cycles": lambda: 5486,
               "judge_version": "jv", "plan_sha": lambda: "psha", "state_path": state_path, "report_path": report_path, "catalog": mcat, "now": now,
               "judge": lambda *a, **k: cert, "money_fn": lambda c: dict(good), "cell_fn": lambda c: dict(good)}
        mlogs = []
        check(cmd_mini(True, False, mlogs.append, dict(env, lint=lambda r, d: {"problems": ["m%d" % i for i in range(25)]})) == 2 and sum(1 for x in mlogs if x.startswith("  PROBLEM ")) == 20, "cmd_mini: at most 20 lint problems are printed")
        with contextlib.redirect_stdout(io.StringIO()):
            rc = cmd_mini(log=lambda m: None, env=env)
        st = read_json_or_none(state_path)
        check(rc == 0 and len(ran) == 1 and near(st["wall_min"], 1.0) and st["ok"] is True, "cmd_mini: the defaults run the mini-run (not dry, not judge-only); the wall time is the difference of two clock readings in minutes")

        def judge_only(mut):
            write_json(state_path, dict(st, **mut))
            with contextlib.redirect_stdout(io.StringIO()):
                return cmd_mini(False, True, lambda m: None, env)
        check(judge_only({}) == 0 and len(ran) == 1, "cmd_mini --judge-only: a complete record is re-judged")
        check(judge_only({"started_epoch": 0}) == 2 and judge_only({"started_epoch": None}) == 2, "cmd_mini --judge-only: a record without a start time is refused")
        check(judge_only({"pair": "EURCAD"}) == 2, "cmd_mini --judge-only: a record of another pair is refused")
        check(judge_only({"names": list(reversed(names))}) == 2, "cmd_mini --judge-only: a record of other cards is refused")

def tok_line(text, label):
    for ln in text.split(chr(10)):
        if ln.strip().startswith(label):
            return ln.split()
    return None


PIN_LO, PIN_HI = 0.9223, 3.3367


def _t_details2(check, near):
    """Boundaries and texts of the scorer: the pair splits, the alternative readings, the standardised lift, the leave-one-pair-out lines, the tables and the report counts."""
    import tempfile
    # ---- resample / boot_interval / pooled_diff
    pop3 = [_c("AUDCAD", "control", True) for _ in range(3)]
    rng = np.random.default_rng(3)
    seen = set()
    for _i in range(40):
        r = resample(pop3, lambda c: c["sym"], rng)
        check(len(r) == 3, "resample: as many as the group had")
        seen.update(c["name"] for c in r)
    check(seen == set(c["name"] for c in pop3), "resample: every member can be drawn, the first too")
    check(boot_interval([], lambda r: 1.0, lambda c: c, 5, 1) == (None, None, 0) and boot_interval(pop3, lambda r: 1.0, lambda c: c["sym"], 0, 1) == (None, None, 0), "boot_interval: nothing to resample or nothing asked")
    check(pooled_diff([_c("AUDCAD", "r1_band1", True)]) is None and pooled_diff([_c("AUDCAD", "control", True)]) is None, "pooled_diff: needs both groups")
    # ---- (12) texts
    def mk12(sym, r1_pass, r1_n, ct_pass, ct_n):
        return [_c(sym, "r1_band1", i < r1_pass) for i in range(r1_n)] + [_c(sym, "control", i < ct_pass) for i in range(ct_n)]
    two = mk12("AUDCAD", 12, 12, 3, 6) + mk12("EURCAD", 2, 12, 3, 6)
    it = p12(two, 0)
    check(it["alts"][-1] == "per pair (R1 passers/candidates against controls passers/candidates): AUDCAD 12/12 against 3/6; EURCAD 2/12 against 3/6", "p12: the per-pair counts are printed")
    three_p = mk12("AUDCAD", 12, 12, 3, 6) + mk12("EURCAD", 2, 12, 5, 6) + mk12("GBPCAD", 9, 12, 3, 6)
    it3 = p12(three_p, 0)
    check(it3["alts"][-1] == "per pair (R1 passers/candidates against controls passers/candidates): AUDCAD 12/12 against 3/6; EURCAD 2/12 against 5/6; GBPCAD 9/12 against 3/6" and "pairs with the R1 rate at least the controls': 2 of 3" in it3["value"], "p12: the per-pair counts and the number of pairs at least equal, with controls that differ between the pairs")
    both_all = [_c("AUDCAD", "r1_band1", True) for _ in range(10)] + [_c("AUDCAD", "control", True) for _ in range(10)]
    check("[0.0, 0.0] (30 valid replicates) points" in p12(both_all, 30)["alts"][0], "p12: the bootstrap interval of an equal pair is zero points")
    allr1 = [_c("AUDCAD", "r1_band1", True) for _ in range(10)] + [_c("AUDCAD", "control", False) for _ in range(10)]
    check("[100.0, 100.0] (30 valid replicates) points" in p12(allr1, 30)["alts"][0], "p12: the bootstrap interval of the difference is in points")
    same = mk12("AUDCAD", 6, 6, 1, 6) + mk12("EURCAD", 5, 6, 1, 6)
    it = p12(same, 0)
    check(it["hit"] is True and it["alts"][2] == "the verdict flips when one pair is left out: no pair does", "p12: no pair flips a verdict that every leave-one-out keeps")
    # ---- (13) alternative reading, hold columns, no verdict for a pair without R1 passers
    def mk13(k, n_alt_hold, r1_passers=5):
        out = []
        for i, s in enumerate(PAIRS):
            out += [_c(s, "r1_band1", True, y=1.0) for _ in range(r1_passers)]
            out += [_c(s, "control", True, y=(1.0 if i < n_alt_hold else 2.0)) for _ in range(6)] + [_c(s, "control", False, y=0.0) for _ in range(6)]
        return out
    it = p13(mk13(7, 7))
    check("alternative reading (against the control passers): 7 of 7" in it["value"] and "the alternative reading would score HIT" in it["alts"], "p13: the alternative count and its HIT")
    check("the alternative reading would score HIT" in p13(mk13(7, 4))["alts"] and "the alternative reading would score MISS" in p13(mk13(7, 3))["alts"], "p13: the alternative reading's bar is 4 pairs")
    it = p13(mk13(7, 0))
    row = [x for x in it["alts"] if x.startswith("AUDCAD")][0]
    check("hold yes | control passers  6  median     2.000 hold no" in row and "controls 12 median     1.000 hold yes" in row, "p13: the primary and the alternative hold columns are apart")
    nor1 = [c for c in mk13(7, 7) if not (c["sym"] == "AUDCAD" and c["passed"] and is_r1(c))]
    it = p13(nor1, lambda a, b: "w%s" % (a + b))
    check([x for x in it["alts"] if x.startswith("AUDCAD")][0].endswith("tie-band verdict vs controls n/a") and [x for x in it["alts"] if x.startswith("EURCAD")][0].endswith("controls w1.5"), "p13: no verdict is asked for a pair without R1 passers, the argument order is (controls, R1)")
    # ---- the standardised lift on three pairs, by hand
    a3, b3, c3 = _pop("AUDCAD", 4, 0, 5, 5), _pop("EURCAD", 3, 3, 1, 9), _pop("GBPCAD", 2, 2, 2, 2)
    three = a3 + b3 + c3
    check(near(lift_standardised(three, "early", "mid"), 9 / 4.6), "lift_standardised: 9 hang-free G2 passers over 4.6 expected (three pairs)")
    check(near(lift_standardised(three + _pop("GBPCHF", 3, 0, 0, 5), "early", "mid"), 9 / 4.6), "lift_standardised: a pair whose comparison group has no hang-free candidate is left out whole")
    check(near(lift_standardised(_pop("AUDCAD", 1, 1, 1, 3), "early", "mid"), 2.0), "lift_standardised: an expected count under 1 still gives a lift")
    check(lift_standardised(_pop("AUDCAD", 5, 5, 0, 0), "early", "mid") is None and lift_standardised([], "early", "mid") is None, "lift_standardised: an empty comparison group, or nobody, has no lift")
    # ---- leave-one-pair-out lines and the splits of (14), by hand
    em = lift14(three, "early", "mid")
    check(em["n_g2"] == 14 and em["hf_g2"] == 9 and em["n_out"] == 24 and em["hf_out"] == 8 and near(em["ratio"], (9 / 14.0) / (8 / 24.0)), "lift14: pooled early -> mid of the three pairs")
    it = p14(three, 0)
    lop = [x for x in it["alts"] if x.startswith("   leave-one-pair-out")]
    check(len(lop) == 2 and lop[0] == "   leave-one-pair-out: without AUDCAD 2.33 HIT; without EURCAD 1.50 HIT; without GBPCAD 2.33 HIT", "p14: leave-one-pair-out of early -> mid (by hand 2.33, 1.50, 2.33): %s" % lop[:1])
    check(lop[1].startswith("   leave-one-pair-out: without AUDCAD 2.00 HIT; without EURCAD 2.08 HIT; without GBPCAD 3.05 HIT"), "p14: leave-one-pair-out of mid -> early (by hand 2.00, 2.08, 3.05): %s" % lop[1:])
    mixed = _pop("AUDCAD", 8, 2, 3, 7, "r1_band1") + _pop("AUDCAD", 1, 4, 4, 1, "control")
    ctl = [x for x in p14(mixed, 0)["alts"] if "inside the controls only" in x][0]
    check(ctl == "   inside the controls only (transfer beyond the rule R1 itself): G2 5 (hang-free 1), failing the train flag 5 (hang-free 4), lift 0.25", "p14: the controls-only split by hand: %s" % ctl)
    r1l = [x for x in p14(mixed, 0)["alts"] if "inside R1 only" in x][0]
    check(r1l == "   inside R1 only (transfer beyond the rule R1 itself): G2 10 (hang-free 8), failing the train flag 10 (hang-free 3), lift 2.67", "p14: the R1-only split by hand: %s" % r1l)
    lo_, hi_, nv_ = boot_interval(three, lambda r: lift14(r, "early", "mid")["ratio"], lambda c: c["sym"], 40, BOOT_SEED + 1)
    check(nv_ == 40 and abs(lo_ - PIN_LO) < 5e-4 and abs(hi_ - PIN_HI) < 5e-4, "boot_interval: the interval of the seeded resampling is reproducible (pinned %.4f %.4f, got %.4f %.4f)" % (PIN_LO, PIN_HI, lo_, hi_))
    bt = [x for x in p14(three, 40)["alts"] if x.startswith("   bootstrap")]
    check(bt[0] == "   bootstrap 95 percent of the lift: " + band_text(lo_, hi_, nv_), "p14: the bootstrap line is the interval of seed BOOT_SEED + 1 (the same call)")
    check(len(bt) == 2 and all("valid replicates" in x for x in bt), "p14: the bootstrap of each direction has valid replicates (only the passport passers are resampled)")
    # ---- (15) texts
    def g2_pop(counts_em, counts_me):
        out = []
        for s, a, b in ((s_, counts_em.get(s_, 0), counts_me.get(s_, 0)) for s_ in PAIRS):
            both = min(a, b)
            out += [_c(s, "r1_band1", True, True, True) for _ in range(both)] + [_c(s, "r1_band1", True, True, False) for _ in range(a - both)] + [_c(s, "r1_band1", True, False, True) for _ in range(b - both)]
            out += [_c(s, "r1_band1", True, False, False) for _ in range(3)]
        return out
    four5 = dict((s, 5) for s in PAIRS[:4])
    four5.update(dict((s, 4) for s in PAIRS[4:]))
    it = p15(g2_pop(four5, four5))
    check("of their 36 candidates" in it["value"] and "AUDCAD  train early:  5 G2 passers  train mid:  5 G2 passers" == it["alts"][0] and it["alts"][4] == "NZDCHF  train early:  4 G2 passers (below 5)  train mid:  4 G2 passers (below 5)", "p15: the per-pair rows, the bar of 5 passers")
    check(it["alts"][-1] == "the stricter reading (a pair must hold at least 5 in BOTH directions): 4 of 7 pairs (AUDCAD,EURCAD,GBPCAD,GBPCHF) -> HIT", "p15: exactly 4 pairs holding in both directions is a HIT on the stricter reading")
    three5 = dict((s, 5) for s in PAIRS[:3])
    three5.update(dict((s, 4) for s in PAIRS[3:]))
    check(p15(g2_pop(three5, three5))["alts"][-1].endswith("3 of 7 pairs (AUDCAD,EURCAD,GBPCAD) -> MISS"), "p15: 3 pairs holding in both directions is a MISS on the stricter reading")
    # ---- incomplete items
    def itm(i, hit):
        return {"id": i, "text": "t", "hit": hit, "value": "v", "alts": ["first"]}
    its = [itm(12, True), itm(13, True), itm(14, True)]
    mark_incomplete(its, {"s2": 0})
    check(not any(i.get("incomplete") for i in its), "mark_incomplete: a data kind that is not in the dictionary counts as nothing missing")
    its = [itm(14, True)]
    mark_incomplete(its, {"s2": 1})
    check(its[0]["alts"][0].startswith("INCOMPLETE: 1 cards") and its[0]["alts"][1] == "first", "mark_incomplete: the warning goes first")
    # ---- pass_tables on a population whose pairs differ
    cands = ([_c("AUDCAD", "control", i < 4) for i in range(6)] + [_c("AUDCAD", "r1_band1", i < 3) for i in range(6)]
             + [_c("EURCAD", "control", i < 1) for i in range(4)] + [_c("EURCAD", "r1_band2", True) for _ in range(5)])
    for c in cands:
        if not c["passed"]:
            c["hard_fail"] = ["no_dead_side"]
    cands[0]["hard_fail"] = ["both_legs"]
    cands[5]["hard_fail"] = ["no_dead_side", "both_legs"]
    cands[2]["stopped"] = True
    cands[17]["stopped"] = True
    txt = "\n".join(pass_tables(cands + [_c("GBPCAD", "control", True)]))
    check(tok_line(txt, "GBPCAD") == ["GBPCAD", "1/1", "0/0", "0/0", "0/0", "0/0", "n/a"], "pass_tables: a pair with controls only has no R1 difference")
    txt = "\n".join(pass_tables(cands))
    nof = "\n".join(pass_tables([_c("AUDCAD", "control", True), _c("AUDCAD", "r1_band1", True)]))
    check("(none failed)" in nof and "(none failed)" not in txt, "pass_tables: '(none failed)' only when no hard criterion failed")

    def tok(text, label):
        for ln in text.split("\n"):
            if ln.strip().startswith(label):
                return ln.split()
        return None
    check(tok(txt, "AUDCAD") == ["AUDCAD", "4/6", "3/6", "0/0", "0/0", "3/6", "-16.7"] and tok(txt, "EURCAD") == ["EURCAD", "1/4", "0/0", "5/5", "0/0", "5/5", "+75.0"], "pass_tables: per pair cells differ between the pairs")
    # control failers: AUDCAD 2 (no_dead_side), EURCAD 3 (no_dead_side); the planted both_legs on cands[0] (a control passer) and cands[5] (a control, i=5 < 4 false -> failer)
    check(tok(txt, "no_dead_side") == ["no_dead_side", "5", "3"] and tok(txt, "both_legs") == ["both_legs", "2", "0"], "pass_tables: failing criteria counted for controls and R1 apart: %s" % tok(txt, "no_dead_side"))
    check([x for x in txt.split("\n") if "stopped out" in x] == ["  stopped out (a hard fail of finite_deposit): controls 1, R1 1"], "pass_tables: stop-outs counted for controls and R1 apart: %s" % [x for x in txt.split("\n") if "stopped out" in x])
    # ---- paired_money_table on pairs that differ, with win / loss / tie / no verdict
    def money(sym, stratum, base, n, passed=True):
        return [_c(sym, stratum, passed, True, False, y=base + j, closed=100.0 * (base + j), endmark=-10.0 * (base + j), floor=50.0 + j, trades=200 + j) for j in range(n)]
    mc = (money("AUDCAD", "r1_band1", 10.0, 5) + money("AUDCAD", "control", 4.0, 5) + money("EURCAD", "r1_band1", 2.0, 5) + money("EURCAD", "control", 8.0, 5)
          + money("GBPCAD", "r1_band1", 5.0, 5) + money("GBPCAD", "control", 5.0, 5) + [_c("GBPCHF", "r1_band1", True, True, False)] + money("GBPCHF", "control", 3.0, 5))

    def vf(a, b):
        return "win" if b > a else ("loss" if b < a else "tie")
    T1 = "\n".join(paired_money_table(mc, "TITLE", False, vf))
    check(tok(T1, "AUDCAD")[:7] == ["AUDCAD", "5", "1200", "-120", "52", "12.000", "202"] and tok(T1, "AUDCAD")[-6:] == ["+600", "-60", "+0", "+6.000", "+0", "win"], "paired_money_table: AUDCAD medians and differences")
    check(tok(T1, "EURCAD")[-6:] == ["-600", "+60", "+0", "-6.000", "+0", "loss"] and tok(T1, "GBPCAD")[-1] == "tie" and tok(T1, "GBPCHF")[-1] == "n/a", "paired_money_table: loss, tie and no verdict (a pair whose R1 has no yearly ratio)")
    check("won 1, lost 1, tied 1, no verdict 1 of 4 pairs" in T1, "paired_money_table: the paired count: %s" % [x for x in T1.split("\n") if "paired count" in x])
    mc_pass = [c for c in mc if c["stratum"] != "r1_band1"] + [dict(c, passed=False) for c in mc if c["stratum"] == "r1_band1" and c["sym"] == "AUDCAD"] + [c for c in mc if c["stratum"] == "r1_band1" and c["sym"] != "AUDCAD"]
    T2 = "\n".join(paired_money_table(mc_pass, "TITLE", True, vf))
    check(tok(T2, "AUDCAD")[:3] == ["AUDCAD", "0*", "n/a"] and tok(T1, "AUDCAD")[1] == "5", "paired_money_table: passers only drops the failers, all candidates keeps them")
    # ---- the report counts
    def it_(i, hit, inc=None):
        d = {"id": i, "text": "t%d" % i, "hit": hit, "value": "v%d" % i, "alts": []}
        if inc is not None:
            d["incomplete"] = inc
        return d
    items = [it_(12, True), it_(13, True), it_(14, False), it_(15, None), it_(16, True, True)]
    info = {"when": "w", "flags": "", "md5": "m", "n_boot": 20, "judge": "jv", "plan_sha": "ps", "cores": "41c36b9f", "s2_read": 252, "s2_missing": 0, "s2_unjudged": 0, "s1a_read": 504, "s1a_missing": 0, "window_bad": 0, "stopped": 0, "tail": []}
    rtxt = render_score(items, mc, info, vf)
    check("SCORE: 2 HIT, 1 MISS, 1 incomplete, 1 not scorable of 5 items" in rtxt, "render_score: the SCORE counts: %s" % [x for x in rtxt.split("\n") if x.startswith("SCORE")])
    check("(12) HIT: t12" in rtxt and "(13) HIT: t13" in rtxt and "(14) MISS: t14" in rtxt and "(15) NOT SCORABLE: t15" in rtxt and "(16) INCOMPLETE: t16" in rtxt, "render_score: the word of each item")
    mc2 = [dict(c, passed=(c["passed"] and c["sym"] != "AUDCAD")) for c in mc]
    rtxt2 = render_score(items, mc2, info, vf)
    check(tok(rtxt2.split("ALL CANDIDATES")[1].split("PASSPORT PASSERS ONLY")[0], "AUDCAD")[1] == "5" and tok(rtxt2.split("PASSPORT PASSERS ONLY")[1], "AUDCAD")[1] == "0*", "render_score: the first money table keeps every candidate, the second only the passers")
    # ---- cmd_score: the plan hash in the provenance
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "plan_s2.json")
        S1.write_plan([{"sym": "AUDCAD", "name": "f_a"}], pp)
        keep = PLAN_PATH
        globals()["PLAN_PATH"] = pp
        try:
            data = {"plan": [{"sym": "AUDCAD", "name": "f_a", "stratum": "control"}], "s2": {}, "s2_missing": 1, "window_bad": 0, "s1a": [], "s1a_missing": 0}
            out = os.path.join(td, "s.txt")
            import contextlib
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_score(out, 0, lambda m: None, data)
            check(("(sha256 " + S1.file_sha(pp)[:12] + ");") in io.open(out, encoding="utf-8").read(), "cmd_score: the plan's sha256 to 12 characters is in the provenance line")
            os.remove(pp)
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_score(out, 0, lambda m: None, data)
            check("(sha256 none);" in io.open(out, encoding="utf-8").read(), "cmd_score: no plan file, no hash")
        finally:
            globals()["PLAN_PATH"] = keep


def _t_details3(check, near):
    """The thin wrappers over real modules, with fake modules in their place: mini_env, real_s1a_loader, script_md5."""
    import tempfile
    import types
    check(script_md5() == hashlib.md5(io.open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12] and len(script_md5()) == 12, "script_md5: the first twelve characters of this file's md5")
    draws = dict((s_, _fake_draw(s_)) for s_ in PAIRS)
    rows = plan_s2(draws)
    saved = dict((k, sys.modules.get(k)) for k in ("t215_realmoney", "t514_lever_tournament"))
    fake_rm = types.ModuleType("t215_realmoney")
    seen = []
    fake_rm.set_profile = lambda name: seen.append(("profile", name))
    fake_rm.flags_for = lambda arm, deposit=None: ["--flag-" + arm]
    with tempfile.TemporaryDirectory() as td:
        keep = dict((k, globals()[k]) for k in ("PLAN_PATH", "S1D_CATALOG", "load_draws"))
        old_pp, old_units = S1.PLAN_PATH, S1.units_of_rows
        pp = os.path.join(td, "plan_s2.json")
        S1.write_plan(rows, pp)
        os.makedirs(os.path.join(td, "s1d", MINI_PAIR))
        globals()["PLAN_PATH"], globals()["S1D_CATALOG"], globals()["load_draws"] = pp, os.path.join(td, "s1d"), (lambda: draws)
        sys.modules["t215_realmoney"] = fake_rm
        try:
            env = mini_env()
            check(env["rows"] == rows and env["draws"] is draws and env["lint"] is lint_real and env["run_leg"] is run_leg, "mini_env: the plan, the draws, the lint and the leg runner")
            check(env["state_path"] == MINI_STATE and env["report_path"] == MINI_REPORT and env["catalog"] == CATALOG and env["now"] is time.time and ("profile", "robo") in seen, "mini_env: the state, the report and the catalog paths, the clock, the robo book")
            check(env["plan_sha"]() == S1.file_sha(pp)[:12], "mini_env: the plan hash is the first twelve characters")
            from python_bridge.study import card_fingerprint
            import champion_judge as cj
            cfg = {"lots_base_buy": 0.01, "spread_pad_pips": 0.3}
            check(env["fp_for"](cfg, "2026-07-15") == card_fingerprint(MINI_PAIR, cfg, OURS_WINDOW[0], "2026-07-15", ["--flag-control"]) and env["fp_for"](cfg, "2026-07-14") != env["fp_for"](cfg, "2026-07-15"), "mini_env: the fingerprint is that of the job, from the window start, the date asked and the control flags")
            check(env["judge_version"] == cj.JUDGE_VERSION, "mini_env: the judge version")
            check(env["champ_cycles"]() is None, "mini_env: no champion card, no cycle count")
            write_json(os.path.join(td, "s1d", MINI_PAIR, "champion.json"), {"payload": {"cycles": [{}] * 7}})
            check(env["champ_cycles"]() == 7, "mini_env: the cycle count of the champion's S1D card")
            # real_s1a_loader
            fake_k = types.ModuleType("t514_lever_tournament")
            built = []
            fake_k.champion_card_config = lambda sym: built.append(sym) or {"sym": sym}
            sys.modules["t514_lever_tournament"] = fake_k
            S1.PLAN_PATH = os.path.join(td, "p_%s.json")
            S1.write_plan([{"sym": "AUDCAD", "arm": "f_a", "era": "early"}], S1.PLAN_PATH % "s1a")
            got = {}

            def units_stub(rows_, base_of, money, log=None):
                got["rows"], got["money"] = rows_, money
                got["bases"] = [base_of("AUDCAD"), base_of("AUDCAD"), base_of("EURCAD")]
                return ["u1", "u2"], ["m1"]
            S1.units_of_rows = units_stub
            units, n_miss = real_s1a_loader(lambda m: None)
            check(units == ["u1", "u2"] and n_miss == 1 and got["rows"] == [{"sym": "AUDCAD", "arm": "f_a", "era": "early"}] and got["money"] is False, "real_s1a_loader: the S1a plan's units without money, the number missing")
            check(got["bases"] == [{"sym": "AUDCAD"}, {"sym": "AUDCAD"}, {"sym": "EURCAD"}] and built == ["AUDCAD", "EURCAD"], "real_s1a_loader: the champion's config is read once per pair")
        finally:
            S1.PLAN_PATH, S1.units_of_rows = old_pp, old_units
            for k, v in keep.items():
                globals()[k] = v
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t613_stage2 self-test: a process start (ssh / engine) was attempted")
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
    for fn in (_t_plan, _t_jobs, _t_run, _t_passport, _t_unit, _t_birth, _t_stats, _t_tables, _t_load_report, _t_commands, _t_load_cmd, _t_money_main, _t_details1, _t_details2, _t_details3):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(PAIRS == ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY") and ERAS == ("early", "mid") and STRATA == ("control", "r1_band1", "r1_band2", "r1_band3") and N_CTRL == 12 and PER_BAND == 8
          and OURS_WINDOW == ("2022-06-01", "2026-07-15") and DIRECTIONS == (("early", "mid"), ("mid", "early")), "the design constants are those of the brief")
    check(P13_PAIRS == 4 and P14_LIFT == 1.3 and P15_PAIRS == 4 and P15_PASSERS == 5 and P16_PAIRS == 4 and THIN == 5, "the thresholds of the scorer are the numbers of predict_1019s1 (12), (13) and predict_1024s2 (14)-(16)")
    check(PROFILE == "lab-4y" and CORE_EXPECT8 == "41c36b9f" and STUDY == "t613_s2" and DEFAULT_WORKERS == 16 and MINI_PAIR == "AUDCAD" and MINI_PICK == ("control", "r1_band1", "r1_band3"), "the passport profile, the core, the study and the mini-run's picks are the brief's")
    check(os.path.basename(CATALOG) == "T613_S2" and os.path.basename(os.path.dirname(CATALOG)) == "run_catalog" and CATALOG != S1D_CATALOG, "the catalog is the NEW run_catalog/T613_S2")
    if bad:
        for m in bad:
            print("  - " + m)
        print("t613_stage2 self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t613_stage2: OK (%.1f s: the plan and its lint, the jobs of a leg, the leg run with a stub dispatch and the driver, the mini-run gate, the passport (the real judge on synthetic cards), the money decomposition and the unit cache, "
          "the birth checks of the mini-run, (12)-(16) at their boundaries, the decision rules, the tables and the report)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--write")
    ap.add_argument("--check-plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--judge-only", action="store_true")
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
        return cmd_mini(a.dry, a.judge_only)
    if a.run:
        only = [s.strip().upper() for s in a.only.split(",") if s.strip()]
        return cmd_run(a.workers, only or None)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(a.write, a.boot)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
