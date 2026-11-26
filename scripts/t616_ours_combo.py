#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run cards (t514.adjusted_leg + t508.measure), not from cards of the catalog, so scripts/verdict_table.py cannot take them; each one is PAIRED (an arm against the champion on the SAME window), DECOMPOSED (closed profit and end mark apart, floor apart) and carries a trades column
"""T-616 S1k: THE PRICE ON OUR TAPE of the deeper ladder (mdp) and of step x1.6 + deeper (st160mdp), 7 champions, 2022-06-01..2026-07-15, through the farm job server.

Designed in docs/tasks.yaml T-616 (accept (4), predict_1024side items (33)-(34) and their decision rules: WRITTEN 24.10 09:43 BEFORE any run, not edited here).
This module IMPORTS scripts/t613_stage1.py (ours_jobs, ladder test, step formula, cycle diff, item/word helpers) and scripts/t613_variants.py (the raised-stop builder under the
ceiling, the memory gate, the retry) and edits nothing of them.  It starts no engine locally; the only machine it talks to is the farm, in --mini and --run only.

DEFINITIONS (fixed before any S1k outcome existed)
  LEGS      the seven champions of t613 (S1.PAIRS): AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY.  Config = the champion card config; the jobs run on the book-padded config (rm.champion_config(sym,
            'robo'), spread pad 0.3), the flags rm.flags_for('control'), exactly as S1.cmd_ours_farm does.
  mdp       mult_stop_base of both sides RAISED by 3, capped at the side's max_open_orders (V.depth_raise_patch); a side at 0 ('uncapped natively') or at its ceiling is left as it is.
  st160mdp  grid_step_base_pips of both sides x1.6 (take held, S1.geom_patch) AND the mdp patch (V.f_arm_patch 'w16mdp').
  DROP RULE (as in stage 1 and in T-613 S1f): an arm whose raised stop changes NO lot of the 15-knee ladder on either side (t363_geometry.ladder through S1.ladder_lots), or has nothing to raise, is
            reported and dropped for that leg; st160mdp is dropped together with mdp (without its depth part it is st160, whose card exists).  A dropped arm is entered in the score as a STAND-IN
            (mdp := the champion card, st160mdp := the st160 card) and every table says so; --plan --identity-legs L1,L2 keeps the dropped arms of those legs in the plan as IDENTITY CARDS, which verify
            the stand-in on the farm.
  REACH     an annotation, NOT a drop rule: the first knee whose lot changes, against the deepest basket the reference card ever opened on that side (champion for mdp, st160 for st160mdp).  A raised stop
            that moves only knees the reference never opened cannot change a single cycle (the run is deterministic): the arm is PREDICTED IDENTICAL to its reference.
  CONTROL   run_catalog/T613_S1D/<SYM>/champion.json (the champion card of 19.10 on core 41c36b9f, the same dispatch, flags and window as the st160 card next to it); the lint proves it is the champion of TODAY by
            the input fingerprint of the card (the card stores no config, only input_fp = fingerprint(padded config, window, flags)).  run_catalog/T608_RERUN/<SYM>/champion.json is the same run (T-608.1: control
            identical in 7 of 7 legs) and does not hold AUDCAD, so it is not used.
  BASKET    a cycle of 365 days or more (open cycles aged to the tape end); STUCK DAYS = days beyond day 180 (t613_probe.extras_of).
  PAIRED    an arm against the champion on the SAME window: win / loss / tie by the yearly ratio with the project's tie band (t514.verdict); income only ever as a DIFFERENCE split into closed profit and end
            mark; the floor is the piggy-bank floor (t508.measure through t514.adjusted_leg), a positive ratio, never a ratio across negative medians; a trades column is in every table.
  MARGIN    the peak hourly margin of the two sides together and the worst floating hour (t508.measure 'worst') per card: a deeper ladder buys fewer hangs with capital, so its price is read there.

COMMANDS (exit codes: 0 ok, 2 lint / farm refusal / failed judge, 3 memory gate, 4 code gate)
    python -X utf8 scripts/t616_ours_combo.py --self-test
    python -X utf8 scripts/t616_ours_combo.py --plan [--write [PATH]] [--identity-legs A,B]     # size, dropped legs, reach, lint; --write stores logs/t616/plan_ours.json
    python -X utf8 scripts/t616_ours_combo.py --mini [--dry] [--wait-hours H]                  # ONE card, judged; writes docs/reports/T616_ours_combo_mini.txt
    python -X utf8 scripts/t616_ours_combo.py --run [--legs A,B] [--dry] [--wait-hours H]      # every missing card of the plan, leg by leg, resumable by key; detach-friendly
    python -X utf8 scripts/t616_ours_combo.py --progress                                       # cards present per leg
    python -X utf8 scripts/t616_ours_combo.py --score [--write PATH]                           # (33)-(34) HIT / MISS by their text, the paired tables, leave-one-leg-out, margin use
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the model (never edited)
import t613_variants as V                         # noqa: E402 - the raised-stop builder, the memory gate, the retry (never edited)

T14 = S1.T14
PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
say = S1.say
ge, le, _f = S1.ge, S1.le, S1._f

SCHEMA = 1
STUDY = "t616_ours"
LOG_DIR = os.path.join(ROOT, "logs", "t616")
PLAN_FILE = os.path.join(LOG_DIR, "plan_ours.json")
STATE_FILE = os.path.join(LOG_DIR, "ours_mini_state.json")
NEW_CATALOG = os.path.join(ROOT, "run_catalog", "T616_OURS")
CONTROL_CATALOG = S1.OURS_CATALOG                 # run_catalog/T613_S1D: champion.json and st160.json of every leg
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T616_ours_combo_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T616_ours_combo_score.txt")
S1F_SCORE = os.path.join(ROOT, "docs", "reports", "T613_variants_score.txt")
WINDOW = S1.OURS_WINDOW
EXPECT_CORE = V.EXPECT_CORE                       # 41c36b9f
MIN_AVAIL_GB = V.MIN_AVAIL_GB                     # 70
MINI_WAIT_H = V.MINI_WAIT_H
RUN_WAIT_H = 6.0
SIDES = ("buy", "sell")
DIRECTION = {"buy": 1, "sell": -1}                # the 'direction' of a cycle in a card payload
CTRL, REF = "champion", "st160"                   # the control card and the existing step-only card
ARMS = ("mdp", "st160mdp")
ARM_SOURCE = {"mdp": "mdp", "st160mdp": "w16mdp"}  # the arm name inside V.f_arm_patch
REF_OF = {"mdp": CTRL, "st160mdp": REF}           # the card an arm reproduces when its changed knees are never opened
TIME_FACTOR, MEM_FACTOR = 1.5, 1.25               # the mini-run bars: farm total_seconds and peak memory against the reference card
N_LEGS = len(S1.PAIRS)
# the scorer: the numbers of predict_1024side (docs/tasks.yaml T-616), word for word
P33_INCOME, P33_FLOOR = 0.05, 1.05                # (33) income within +-5 percent (sum over 7 legs) and the median floor ratio at most 1.05
P34_LOSSES = 5                                    # (34) the yearly ratio lost in at least 5 of 7 legs
BORDER = "".join(chr(c) for c in (0x413, 0x420, 0x410, 0x41D, 0x418, 0x426, 0x410, 0x20, 0x41A, 0x41E, 0x420, 0x41F, 0x423, 0x421, 0x410))   # the two words that type a caveat as a limit of the corpus

WHY_TEXT = {V.WHY_NOTHING: "the arm changes nothing (no stop to raise: every stop is 0 'uncapped natively' or already at its ceiling)",
            V.WHY_LADDER: "the lot ladder stays the champion's (the lot cap binds below the raised stop): the run would repeat the champion cycle for cycle",
            V.WHY_INVALID: "the patched config is invalid: "}

MINI_PRED = ("PREDICTION (in this script before the first farm job, written 10:22 24.10 by date; the one card is NZDCHF st160mdp, the only leg the stage-1 ladder rule keeps): the card finishes and its input_fp equals the "
             "fingerprint of the padded champion plus the asked patch (step buy 8 -> 13, step sell 28 -> 45, stop buy 5 -> 8, stop sell 9 -> 12), differs from the control's and from the st160 reference's, and the "
             "control's input_fp equals the fingerprint of the champion of today; core_sha256[:8] of the card equals the local one and both are 41c36b9f; the tick count, tick-cache sha, spread pad, worker flags "
             "and window equal the control's; the cycles differ from the champion's in at least one position (the step path fired) and are IDENTICAL to the st160 reference card in every position (0 positions "
             "differ): the only lot the raised stop changes is the SELL lot at knee 11 and the sell baskets of the st160 card reach 9 levels at most (the champion's 10), so the depth part cannot fire on this tape "
             "and the lever is a null for NZDCHF as the ladder rule makes it a null for the other six legs; farm total_seconds at most 1.5 times and peak memory at most 1.25 times the st160 card's; "
             "MemAvailable of at least 70 GB at the start.")


# ============================================================================== small pure helpers

def rel(path: str) -> str:
    return V.rel(path)


def digest(c) -> str:
    """12 hex characters of the canonical JSON of one cycle (the identity test of two cards keeps these, not the cycles: 28 cards of 5 MB do not fit in memory at once)."""
    return hashlib.md5(S1._canon(c).encode("utf-8")).hexdigest()[:12]


def diff_digests(a: list, b: list) -> dict:
    """Cycles of two cards compared by position through their digests: {n_a, n_b, n_differ (positions that differ plus the length gap), first (index or None)}."""
    n = min(len(a), len(b))
    nd = abs(len(a) - len(b))
    first = None
    for i in range(n):
        if a[i] != b[i]:
            nd += 1
            if first is None:
                first = i
    if first is None and len(a) != len(b):
        first = n
    return {"n_a": len(a), "n_b": len(b), "n_differ": nd, "first": first}


def halfyear_label(ts) -> str:
    """'2024H1' of an ISO time stamp (the label of t612.block_label)."""
    s = str(ts)
    return "%04dH%d" % (int(s[:4]), 1 if int(s[5:7]) <= 6 else 2)


def flat_from(lots: list) -> int:
    """The first knee (1-based) from which the lot ladder is flat to its end (0 for an empty ladder)."""
    k = len(lots)
    while k > 1 and lots[k - 2] == lots[-1]:
        k -= 1
    return k


def differing_knees(cfg0: dict, cfg1: dict, lots_fn=None) -> dict:
    """{side: [1-based knees whose lot differs between the two configs]} by the engine's own ladder formula."""
    lots_fn = lots_fn or S1.ladder_lots
    out = {}
    for side in SIDES:
        l0, l1 = list(lots_fn(cfg0, side)), list(lots_fn(cfg1, side))
        n = max(len(l0), len(l1))
        l0 += [None] * (n - len(l0))
        l1 += [None] * (n - len(l1))
        out[side] = [i + 1 for i in range(n) if l0[i] != l1[i]]
    return out


def levels_by_side(cycles: list):
    """{side: the deepest basket (levels) among the cycles of that side, open ones included}; None when the card holds no cycle at all."""
    if not cycles:
        return None
    out = {}
    for side in SIDES:
        lv = [int(c.get("levels") or 0) for c in cycles if c.get("direction") == DIRECTION[side]]
        out[side] = max(lv) if lv else 0
    return out


def reach_verdict(knees: dict, levels) -> dict:
    """{identical: True / False / None, per_side}: the arm is PREDICTED IDENTICAL to its reference iff on every side the deepest basket the reference opened is above the first knee whose lot changes
    (a knee that is never opened is never priced).  None when the reference card has no cycles to read."""
    if levels is None:
        return {"identical": None, "per_side": {}}
    per, reached = {}, False
    for side in SIDES:
        ks = knees.get(side) or []
        first = ks[0] if ks else None
        mx = int(levels.get(side) or 0)
        hit = first is not None and mx >= first
        reached = reached or hit
        per[side] = {"first_knee": first, "max_levels": mx, "reached": hit}
    return {"identical": not reached, "per_side": per}


def reach_text(rv: dict) -> str:
    if rv["identical"] is None:
        return "no reference cycles to read"
    parts = []
    for side in SIDES:
        p = rv["per_side"][side]
        if p["first_knee"] is None:
            parts.append("%s: no changed knee" % side)
        else:
            parts.append("%s: first changed knee %d, deepest basket %d (%s)" % (side, p["first_knee"], p["max_levels"], "REACHED" if p["reached"] else "never opened"))
    return "; ".join(parts) + " -> predicted %s" % ("IDENTICAL to the reference" if rv["identical"] else "DIFFERENT from the reference")


def median(v):
    return V.median(v)


# ============================================================================== arms and the plan

def arm_patch_for(cfg: dict, arm: str) -> tuple:
    """(patch, notes) of an arm over the champion card config; no drop rule applied."""
    return V.f_arm_patch(cfg, ARM_SOURCE[arm])


def build_leg(sym: str, cfg: dict, problems, lots_fn=None, padded=None) -> dict:
    """The arms of one leg: {arms: {arm: patch}, dropped: {arm: [why, detail]}, knees, flat_from, stops, notes}.  The drop rule is the stage-1 one: nothing to raise, or no lot of the ladder changes, or the patched config is invalid."""
    lots_fn = lots_fn or S1.ladder_lots
    dep, notes = V.depth_raise_patch(cfg)
    knees = differing_knees(cfg, dict(cfg, **dep), lots_fn) if dep else dict((s, []) for s in SIDES)
    flat = dict((s, flat_from(list(lots_fn(cfg, s)))) for s in SIDES)
    stops = {}
    for s in SIDES:
        f = "%s_%s" % (S1.STOP, s)
        old = int(cfg.get(f) or 0)
        stops[s] = [old, int(dep.get(f, old))]
    if not dep:
        why = V.WHY_NOTHING
    elif not any(knees.values()):
        why = V.WHY_LADDER
    else:
        why = None
    arms, dropped = {}, {}
    for arm in ARMS:
        extra, _n = arm_patch_for(cfg, arm)
        if why is not None:
            dropped[arm] = [why, ""]
            continue
        bad = problems(sym, dict(padded if padded is not None else cfg, **extra))
        if bad:
            dropped[arm] = [V.WHY_INVALID, "; ".join(bad)[:200]]
            continue
        arms[arm] = extra
    return {"arms": arms, "dropped": dropped, "knees": knees, "flat_from": flat, "stops": stops, "notes": notes}


def build_plan(base_of, padded_of, problems=None, lots_fn=None, identity_legs=()) -> dict:
    """The plan object of S1k: per leg the arms to run, the arms dropped (with the reason), the changed knees and the notes.  identity_legs keep the arms dropped for an unchanged ladder as IDENTITY CARDS."""
    problems = problems or S1.cfg_problems
    unknown = [s for s in identity_legs if s not in S1.PAIRS]
    if unknown:
        raise SystemExit("[T-616] identity legs %s are not among the seven legs %s" % (",".join(unknown), ",".join(S1.PAIRS)))
    legs = {}
    for sym in S1.PAIRS:
        cfg = base_of(sym)
        padded = padded_of(sym) if padded_of else None
        L = build_leg(sym, cfg, problems, lots_fn, padded)
        entry = {"arms": L["arms"], "dropped": L["dropped"], "knees": L["knees"], "flat_from": L["flat_from"], "stops": L["stops"], "notes": L["notes"], "identity": []}
        if sym in identity_legs:
            for arm in list(L["dropped"]):
                if L["dropped"][arm][0] != V.WHY_LADDER:
                    continue                                    # nothing to raise: there is no patch to run
                extra, _n = arm_patch_for(cfg, arm)
                if problems(sym, dict(padded if padded is not None else cfg, **extra)):
                    continue
                entry["arms"][arm] = extra
                entry["identity"].append(arm)
        legs[sym] = entry
    return {"schema": SCHEMA, "study": STUDY, "window": list(WINDOW), "catalog": rel(NEW_CATALOG), "control_catalog": rel(CONTROL_CATALOG), "raise": V.DEPTH_RAISE, "k_step": S1.K_W16, "legs": legs}


def plan_cards(plan: dict) -> list:
    """[(sym, arm, patch, identity)] in plan order (the order of the seven legs, mdp before st160mdp)."""
    out = []
    for sym in S1.PAIRS:
        leg = (plan.get("legs") or {}).get(sym) or {}
        for arm in ARMS:
            if arm in (leg.get("arms") or {}):
                out.append((sym, arm, dict(leg["arms"][arm]), arm in (leg.get("identity") or [])))
    return out


def plan_size(plan: dict) -> dict:
    cards = plan_cards(plan)
    keep = [s for s in S1.PAIRS if any(c[0] == s and not c[3] for c in cards)]
    drop = [s for s in S1.PAIRS if s not in keep]
    return {"legs_kept": keep, "legs_dropped": drop, "cards": len(cards), "identity_cards": sum(1 for c in cards if c[3]), "by_arm": dict((a, sum(1 for c in cards if c[1] == a)) for a in ARMS)}


def plan_sha(path: str) -> str:
    return S1.file_sha(path)[:12]


def write_plan(plan: dict, path: str) -> str:
    return S1.write_plan(plan, path)


def load_plan(path: str) -> dict:
    if not os.path.exists(path):
        raise SystemExit("[T-616] the plan file %s is missing: run --plan --write first" % rel(path))
    with io.open(path, encoding="utf-8") as f:
        plan = json.load(f)
    if not isinstance(plan, dict) or plan.get("study") != STUDY or not isinstance(plan.get("legs"), dict):
        raise SystemExit("[T-616] %s is not a plan of this study" % rel(path))
    return plan


# ============================================================================== cards and the world (every outside touch is a field of Env, so the self-test never reaches the farm or the catalog)

def card_file(catalog: str, sym: str, key: str):
    base = os.path.join(catalog, sym, key)
    for ext in (".json", ".json.gz"):
        if os.path.exists(base + ext):
            return base + ext
    return None


def read_card(path: str) -> dict:
    from python_bridge.catalog import cardfile
    return cardfile.read_json(path)


_CFG = {}


def champion_cfg(sym: str) -> dict:
    """The champion card config (what the patches are computed on)."""
    if sym not in _CFG:
        import t514_lever_tournament as K
        _CFG[sym] = K.champion_card_config(sym)
    return dict(_CFG[sym])


def padded_cfg(sym: str) -> dict:
    """The champion config with the book pad inside: the config every job of the campaign ran."""
    import t215_realmoney as rm
    rm.set_profile("robo")
    return dict(rm.champion_config(sym, "robo"))


def world_flags() -> list:
    import t215_realmoney as rm
    rm.set_profile("robo")
    return list(rm.flags_for("control"))


def real_fp(sym: str, cfg: dict) -> str:
    """The input fingerprint a study card of this config on this window with these flags records (python_bridge.study.card_fingerprint)."""
    from python_bridge.study import card_fingerprint
    return card_fingerprint(sym, cfg, WINDOW[0], WINDOW[1], world_flags())


def fp_state(card, fp: str) -> str:
    from python_bridge.catalog.fingerprint import fp_state as st
    return st(card, fp)


def local_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def real_dispatch(sym: str, jobs: dict, log=say) -> tuple:
    """A COPY of the dispatch of S1.cmd_ours_farm (same warm-up, same book, same flags, same retry) for the jobs given, cards into run_catalog/T616_OURS/<SYM>.  Returns (results, failures)."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K9
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")
    cat = os.path.join(NEW_CATALOG, sym)
    os.makedirs(cat, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, WINDOW[0], WINDOW[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    return K9.dispatch_retry(lambda: dispatch_configs(STUDY, jobs, sym, WINDOW[0], WINDOW[1], rm.flags_for("control"), cat, mem_per_worker_mb=mem_per_worker_for(sym, WINDOW[0], WINDOW[1]),
                                                      local_per_worker_gb=3.0, local_cap=0, job_timeout=14400, allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module reaches a file, the farm or an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.base_of = champion_cfg
        self.padded_of = padded_cfg
        self.problems = S1.cfg_problems
        self.lots_fn = None
        self.fp_fn = real_fp
        self.fp_state = fp_state
        self.read_card = read_card
        self.card_file = card_file
        self.local_core = local_core
        self.check_code = None
        self.dispatch = real_dispatch
        self.wait_for_memory = V.wait_for_memory
        self.sleep = time.sleep
        self.clock = time.time
        self.plan_path = PLAN_FILE
        self.state_path = STATE_FILE
        self.mini_report = MINI_REPORT
        self.score_report = SCORE_REPORT
        self.s1f_score = S1F_SCORE
        self.new_catalog = NEW_CATALOG
        self.control_catalog = CONTROL_CATALOG
        self.metrics = None
        self.tree_digest = None
        self.__dict__.update(kw)

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def path_of(self, which: str, sym: str, key: str):
        return self.card_file(self.control_catalog if which == "control" else self.new_catalog, sym, key)

    def card_of(self, which: str, sym: str, key: str):
        p = self.path_of(which, sym, key)
        return (p, self.read_card(p)) if p else (None, None)


# ============================================================================== lint (no ssh, no engine)

def expected_patch_problems(sym: str, arm: str, patch: dict, cfg: dict) -> list:
    """The plan's patch against the patch of the champion of TODAY (a champion re-judged since the plan was written would make the cards stand for another config), plus the shape of the arm."""
    out = []
    want, _n = arm_patch_for(cfg, arm)
    if patch != want:
        out.append("%s %s: the patch %s is not the patch of the champion of today %s" % (sym, arm, json.dumps(patch, sort_keys=True), json.dumps(want, sort_keys=True)))
    stop_keys = [k for k in patch if k.startswith(S1.STOP)]
    step_keys = [k for k in patch if k.startswith(S1.STEP)]
    if len(stop_keys) + len(step_keys) != len(patch):
        out.append("%s %s: the patch holds a field that is neither a stop nor a step: %s" % (sym, arm, sorted(patch)))
    if not stop_keys:
        out.append("%s %s: the patch raises no stop" % (sym, arm))
    if arm == "mdp" and step_keys:
        out.append("%s mdp: the patch touches the step" % sym)
    if arm == "st160mdp" and not step_keys:
        out.append("%s st160mdp: the patch does not scale the step" % sym)
    return out


def lint(plan: dict, env: Env) -> dict:
    """{problems, notes}: the shape of the plan, every patch against the champion of today, the validity of every patched config, the control and the st160 reference cards (they must be the champion of
    today by input fingerprint and on the core the prediction names), and the cards already in the new catalog (their fingerprint must match, or the dispatch would refuse to reuse them)."""
    problems, notes = [], []
    if plan.get("window") != list(WINDOW):
        problems.append("the plan window %s is not %s" % (plan.get("window"), list(WINDOW)))
    if plan.get("catalog") != rel(NEW_CATALOG):
        problems.append("the plan catalog %s is not %s" % (plan.get("catalog"), rel(NEW_CATALOG)))
    for sym in sorted(plan.get("legs") or {}):
        if sym not in S1.PAIRS:
            problems.append("%s is not one of the seven legs" % sym)
    for sym in S1.PAIRS:
        leg = (plan.get("legs") or {}).get(sym)
        if leg is None:
            problems.append("%s: the leg is missing from the plan" % sym)
            continue
        cfg, pad = env.base_of(sym), env.padded_of(sym)
        for arm, patch in sorted((leg.get("arms") or {}).items()):
            if arm not in ARMS:
                problems.append("%s: unknown arm %s" % (sym, arm))
                continue
            problems += expected_patch_problems(sym, arm, patch, cfg)
            bad = env.problems(sym, dict(pad, **patch))
            if bad:
                problems.append("%s %s: the patched config is invalid for the engine: %s" % (sym, arm, "; ".join(bad)[:200]))
        for key, want_cfg in ((CTRL, pad), (REF, dict(pad, **S1.geom_patch(cfg, S1.K_W16)))):
            _cp, card = env.card_of("control", sym, key)
            if card is None:
                problems.append("%s: the control-side card %s/%s is missing" % (sym, rel(env.control_catalog), key))
                continue
            core = str(((card.get("payload") or {}).get("provenance") or {}).get("core_sha256") or "")[:8]
            if core != EXPECT_CORE:
                problems.append("%s %s: the card was computed on core %s, not on %s" % (sym, key, core or "none", EXPECT_CORE))
            if env.fp_state(card, env.fp_fn(sym, want_cfg)) != "match":
                problems.append("%s %s: the card is not the champion of today %s (its input fingerprint differs from the one of the padded champion config on this window with these flags)" % (
                    sym, key, "with the step x1.6 patch" if key == REF else ""))
        for arm in sorted(leg.get("arms") or {}):
            if arm not in ARMS:
                continue
            _p, card = env.card_of("new", sym, arm)
            if card is None:
                continue
            if env.fp_state(card, env.fp_fn(sym, dict(pad, **leg["arms"][arm]))) != "match":
                problems.append("%s %s: a card of ANOTHER input already sits in the new catalog (the dispatch refuses it and never overwrites): move it away" % (sym, arm))
            core = str(((card.get("payload") or {}).get("provenance") or {}).get("core_sha256") or "")[:8]
            if core != EXPECT_CORE:
                problems.append("%s %s: the card in the new catalog was computed on core %s, not on %s" % (sym, arm, core or "none", EXPECT_CORE))
        for n in leg.get("notes") or []:
            notes.append("%s: %s" % (sym, n))
    return {"problems": problems, "notes": notes}


# ============================================================================== --plan

def reach_for_leg(env: Env, sym: str, leg: dict, arm: str):
    """The reach verdict of an arm: its changed knees against the deepest basket of the reference card on each side (None when the card cannot be read)."""
    _p, card = env.card_of("control", sym, REF_OF[arm])
    if card is None:
        return None
    return reach_verdict(leg.get("knees") or {}, levels_by_side((card.get("payload") or {}).get("cycles") or []))


def plan_lines(plan: dict, env: Env) -> list:
    sz = plan_size(plan)
    L = ["T-616 S1k PLAN on OUR tape %s .. %s: %d of %d legs keep an arm (%s); %d cards (%s; identity cards %d); %d legs dropped (%s)" % (
        WINDOW[0], WINDOW[1], len(sz["legs_kept"]), N_LEGS, ", ".join(sz["legs_kept"]) or "none", sz["cards"], ", ".join("%s %d" % (a, sz["by_arm"][a]) for a in ARMS), sz["identity_cards"],
        len(sz["legs_dropped"]), ", ".join(sz["legs_dropped"]) or "none")]
    for sym in S1.PAIRS:
        leg = plan["legs"][sym]
        kept = [a for a in ARMS if a in leg["arms"]]
        why = sorted(set(w for w, _d in (leg.get("dropped") or {}).values()))
        head = "%s: %s" % (sym, ("KEEPS " + ", ".join(kept)) if kept and not set(kept) <= set(leg.get("identity") or []) else ("DROPPED " + ", ".join(ARMS) + " (" + "; ".join(WHY_TEXT[w] for w in why if w in WHY_TEXT) + ")"))
        if leg.get("identity"):
            head += " [identity cards kept: %s]" % ", ".join(leg["identity"])
        L.append(head)
        L.append("    stops buy %d -> %d, sell %d -> %d; the ladder is flat from knee buy %d, sell %d; knees whose lot changes: buy %s, sell %s" % (
            leg["stops"]["buy"][0], leg["stops"]["buy"][1], leg["stops"]["sell"][0], leg["stops"]["sell"][1], leg["flat_from"]["buy"], leg["flat_from"]["sell"],
            leg["knees"]["buy"] or "none", leg["knees"]["sell"] or "none"))
        for arm in ARMS:
            if arm in leg["arms"] and any(leg["knees"].values()):
                rv = reach_for_leg(env, sym, leg, arm)
                L.append("    reach of %s: %s" % (arm, reach_text(rv) if rv else "the reference card %s is missing" % REF_OF[arm]))
            if arm in leg["arms"]:
                L.append("    %s patch %s" % (arm, json.dumps(leg["arms"][arm], sort_keys=True)))
        for arm, (w, d) in sorted((leg.get("dropped") or {}).items()):
            if w == V.WHY_INVALID:
                L.append("    %s dropped: %s%s" % (arm, WHY_TEXT[w], d))
        for n in leg.get("notes") or []:
            L.append("    note: " + n)
    return L


def cmd_plan(write=None, identity=(), env: Env = None) -> int:
    env = env or Env()
    plan = build_plan(env.base_of, env.padded_of, env.problems, env.lots_fn, tuple(identity))
    rep = lint(plan, env)
    for ln in plan_lines(plan, env):
        env.out("[T-616] " + ln)
    for n in rep["notes"]:
        env.out("[T-616] note: " + n)
    for p in rep["problems"]:
        env.out("[T-616] PROBLEM: " + p)
    if write:
        path = write_plan(plan, write)
        env.out("[T-616] plan written: %s (sha256 %s)" % (rel(path), plan_sha(path)))
    env.out("[T-616] lint: %d problems" % len(rep["problems"]))
    return 2 if rep["problems"] else 0


# ============================================================================== the farm: gates, one leg, the run

def jobs_for(sym: str, padded: dict, patches: dict, problems=None) -> dict:
    """{arm: padded config + the arm's patch}: the jobs of a dispatch.  The control is NOT in it (its card exists in run_catalog/T613_S1D)."""
    jobs = S1.ours_jobs(sym, padded, patches, problems or S1.cfg_problems)
    jobs.pop("champion", None)
    return jobs


def gates(env: Env) -> int:
    """0 when the local core is the predicted one and the farm code equals this tree (the dispatch would otherwise re-sync python_bridge on the farm); else 4."""
    core = env.local_core()
    if core != EXPECT_CORE:
        env.out("[T-616] REFUSED: the local core is %s, the prediction names %s" % (core, EXPECT_CORE))
        return 4
    farm = env.get_farm()
    rc = (env.check_code or T14.cmd_check_code)(farm)
    if rc != 0:
        env.out("[T-616] REFUSED: --check-code of t614_farm_hist exited %s (the farm code differs from this tree)" % rc)
        return 4
    return 0


def memory_gate(env: Env, wait_hours: float) -> tuple:
    return env.wait_for_memory(env.get_farm(), MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)


def run_arms(env: Env, plan: dict, sym: str, arms: list) -> tuple:
    """One dispatch of the given arms of one leg (resumable: a card that exists is skipped by the dispatch).  Returns (ok, failures)."""
    patches = dict((a, plan["legs"][sym]["arms"][a]) for a in arms)
    jobs = jobs_for(sym, env.padded_of(sym), patches, env.problems)
    res, fail = V.with_retry(lambda: env.dispatch(sym, jobs, env.out), sleep=env.sleep, out=env.out)
    missing = [a for a in arms if env.path_of("new", sym, a) is None]
    return (not fail and not missing), dict(fail, **dict((a, "no card after the dispatch") for a in missing if a not in fail))


def cards_missing(env: Env, plan: dict) -> list:
    """[(sym, [arms without a card])] in plan order."""
    out = []
    for sym in S1.PAIRS:
        leg = (plan.get("legs") or {}).get(sym) or {}
        arms = [a for a in ARMS if a in (leg.get("arms") or {}) and env.path_of("new", sym, a) is None]
        if arms:
            out.append((sym, arms))
    return out


def cmd_progress(env: Env = None) -> int:
    env = env or Env()
    plan = load_plan(env.plan_path)
    cards = plan_cards(plan)
    have = [c for c in cards if env.path_of("new", c[0], c[1])]
    for sym in S1.PAIRS:
        mine = [c for c in cards if c[0] == sym]
        if mine:
            env.out("[T-616] %s: %s" % (sym, ", ".join("%s %s" % (c[1], "present" if env.path_of("new", c[0], c[1]) else "missing") for c in mine)))
    env.out("[T-616] cards present %d of %d" % (len(have), len(cards)))
    return 0


def cmd_run(legs_sel=None, wait_hours: float = RUN_WAIT_H, dry: bool = False, env: Env = None) -> int:
    env = env or Env()
    plan = load_plan(env.plan_path)
    rep = lint(plan, env)
    for p in rep["problems"]:
        env.out("[T-616] PROBLEM: " + p)
    if rep["problems"]:
        return 2
    todo = [(s, a) for s, a in cards_missing(env, plan) if not legs_sel or s in legs_sel]
    total = len(plan_cards(plan))
    env.out("[T-616] run: %d cards in the plan, %d legs with missing cards: %s" % (total, len(todo), "; ".join("%s %s" % (s, "+".join(a)) for s, a in todo) or "none"))
    if dry or not todo:
        return 0
    rc = gates(env)
    if rc:
        return rc
    failed = []
    for sym, arms in todo:
        ok, gb = memory_gate(env, wait_hours)
        if not ok:
            env.out("[T-616] REFUSED: MemAvailable %s GB is under the %.0f GB a start needs; leg %s not started (a second --run resumes by key)" % (_f(gb, "%.1f"), MIN_AVAIL_GB, sym))
            return 3
        env.out("[T-616] leg %s starts (%s) with MemAvailable %.1f GB" % (sym, "+".join(arms), gb))
        ok, fail = run_arms(env, plan, sym, arms)
        if not ok:
            env.out("[T-616] leg %s FAILED: %s" % (sym, "; ".join("%s: %s" % (k, str(v)[:160]) for k, v in sorted(fail.items()))))
            failed.append(sym)
    left = cards_missing(env, plan)
    env.out("[T-616] run finished: cards present %d of %d; failed legs %s" % (total - sum(len(a) for _s, a in left), total, ",".join(failed) or "none"))
    return 2 if failed else 0


# ============================================================================== card facts and metrics

def card_facts(card) -> dict:
    """What the judge and the lint read from a study card: fingerprint, core, tape and flag identity, timing, stop-out flag, cycle digests and the deepest basket per side."""
    card = card or {}
    pl = card.get("payload") or {}
    cyc = pl.get("cycles") or []
    return {"fp": card.get("input_fp"), "core": str((pl.get("provenance") or {}).get("core_sha256") or "")[:8], "tick_count": pl.get("tick_count"), "tick_sha": pl.get("tick_cache_sha256"),
            "pad": pl.get("spread_pad_pips"), "flags": list(card.get("worker_flags") or []), "window": list(card.get("window") or []),
            "stopped_out": bool((((pl.get("stop_out") or {}).get("outcome")) or {}).get("stopped_out")), "total_s": pl.get("total_seconds"), "peak_mb": pl.get("peak_memory_mb"),
            "n_cycles": len(cyc), "digests": [digest(c) for c in cyc], "levels": levels_by_side(cyc)}


def metrics_of_card(card: dict, path: str, base: dict, sym: str) -> dict:
    """The numbers of one card over the window: money from t514.adjusted_leg + t508.measure (checked against t514.cell_metric), baskets and stuck days from t613_probe.extras_of, the peak margin, the closed profit
    per half-year of the close, and the card facts."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    import t613_probe as P0
    a, b = T8._ep(WINDOW[0]), T8._ep(WINDOW[1])
    doc = T8._doc_of_card(card, path)
    if doc is None:
        return None
    leg = K.adjusted_leg(doc, a, b)
    m = T8.measure(leg)
    cm = K.cell_metric(doc, a, b)
    if abs(cm["income"] - m["income"]) > 1e-6 or cm["trades"] != m["trades"]:
        raise ValueError("t514.cell_metric and t508.measure(adjusted_leg) disagree on %s" % path)
    x = P0.extras_of(doc, base, (a, b), fields=())
    half = {}
    for c in doc.get("cycles_raw") or []:
        if c.get("closed") and c.get("profit") is not None and c.get("close_time"):
            t = T8._ep(str(c["close_time"])[:10])
            if a <= t < b:
                k = halfyear_label(c["close_time"])
                half[k] = half.get(k, 0.0) + float(c["profit"])
    hours = leg["hours"]
    facts = card_facts(card)
    out = {"sym": sym, "income": m["income"], "closed": m["closed"], "endmark": m["terminal"], "floor": m["floor"], "yearly": cm["yearly"], "trades": m["trades"], "worst": m["worst"],
           "peak_margin": max((h[2] for h in hours), default=0.0), "n365": x["n365"], "stuck": x["stuck"], "n_cyc": x["n_cyc"], "half": half, "blocks": x["blocks"],
           "tape_ok": bool(hours) and hours[-1][0] >= b - 14 * 86400}
    out.update(dict((k, facts[k]) for k in ("core", "stopped_out", "total_s", "peak_mb", "digests", "levels", "fp")))
    return out


def metrics_for(env: Env, which: str, sym: str, key: str):
    """The metrics of one card, or None when it is not there."""
    if env.metrics is not None:
        return env.metrics(which, sym, key)
    p, card = env.card_of(which, sym, key)
    if card is None:
        return None
    out = metrics_of_card(card, p, env.base_of(sym), sym)
    del card
    return out


# ============================================================================== --mini

def pick_mini(plan: dict):
    """(sym, arm, patch): the first leg of the plan that keeps an arm for its own sake (not an identity card), its st160mdp (it exercises both patches), else its first arm; None for an empty plan."""
    cards = [c for c in plan_cards(plan) if not c[3]]
    for c in cards:
        if c[1] == "st160mdp":
            return c[0], c[1], c[2]
    return (cards[0][0], cards[0][1], cards[0][2]) if cards else None


def judge_mini(sym: str, arm: str, patch: dict, parent: dict, facts: dict, ctrl: dict, ref: dict, fps: dict, core_local: str, reach_identical) -> dict:
    """The verdict of the mini card BY NUMBER, in two parts: the PIPELINE (fail: the card is the asked one, on the predicted core and the same tape, the step path fired, no stop-out, time and memory in the bars)
    and the written PREDICTION of the reach analysis (miss: identical to the reference or not).  A missed prediction is a finding, not a broken pipeline.  facts / ctrl / ref = card_facts of the card, the champion card and the reference card of the arm (ctrl for mdp, st160 for st160mdp); fps = {asked, ctrl, ref}
    are the fingerprints of the padded config with the patch, of the padded champion, and of the reference config; reach_identical = the prediction of the reach analysis (True / False / None)."""
    j = {"sym": sym, "arm": arm, "ok": False, "pred_ok": False, "fail": [], "miss": [], "lines": [], "diff_ctrl": None, "diff_ref": None, "fp_ok": False, "core_ok": False}
    if facts is None or not facts.get("n_cycles"):
        j["fail"].append("no card with cycles")
        return j
    for f in sorted(patch):
        j["lines"].append("    field %-34s parent %-6s asked %-6s" % (f, parent.get(f), patch[f]))
    j["core_ok"] = facts["core"] == core_local and facts["core"] == EXPECT_CORE
    if not j["core_ok"]:
        j["fail"].append("core of the card %s, local %s, predicted %s" % (facts["core"], core_local, EXPECT_CORE))
    j["fp_ok"] = facts["fp"] == fps["asked"]
    if not j["fp_ok"]:
        j["fail"].append("the input fingerprint of the card is not the one of the padded champion plus the asked patch")
    if ctrl.get("fp") != fps["ctrl"]:
        j["fail"].append("the control is not the champion of today (input fingerprint differs)")
    if ref.get("fp") != fps["ref"]:
        j["fail"].append("the reference card is not the one the plan names (its input fingerprint differs)")
    if facts["fp"] == ctrl.get("fp"):
        j["fail"].append("the card has the control's input fingerprint: the patch was not applied")
    if arm == "st160mdp" and facts["fp"] == ref.get("fp"):
        j["fail"].append("the card has the reference's input fingerprint: the depth part was not applied")
    for k, label in (("tick_count", "tick count"), ("tick_sha", "tick-cache sha256"), ("pad", "spread pad"), ("flags", "worker flags"), ("window", "window")):
        if facts[k] != ctrl.get(k):
            j["fail"].append("%s differs from the control's (%s against %s)" % (label, facts[k], ctrl.get(k)))
    d_ctrl = diff_digests(facts["digests"], ctrl["digests"])
    d_ref = diff_digests(facts["digests"], ref["digests"])
    j["diff_ctrl"], j["diff_ref"] = d_ctrl, d_ref
    j["lines"].append("    against the champion (control): %d cycles here, %d there, %d positions differ, first at %s" % (d_ctrl["n_a"], d_ctrl["n_b"], d_ctrl["n_differ"], d_ctrl["first"]))
    if any(k.startswith(S1.STEP) for k in patch) and d_ctrl["n_differ"] == 0:
        j["fail"].append("the cycles are the champion's: the step path did not fire")
    if arm == "st160mdp":
        j["lines"].append("    against the st160 reference (the arm without its depth part): %d cycles here, %d there, %d positions differ, first at %s" % (d_ref["n_a"], d_ref["n_b"], d_ref["n_differ"], d_ref["first"]))
    if reach_identical is True and d_ref["n_differ"] != 0:
        j["miss"].append("PREDICTED IDENTICAL to the reference (the changed knees are never opened) but %d positions differ: the reach analysis is wrong" % d_ref["n_differ"])
    if reach_identical is False and d_ref["n_differ"] == 0:
        j["miss"].append("PREDICTED DIFFERENT from the reference but the cycles are identical")
    if facts["stopped_out"]:
        j["fail"].append("the card was stopped out")
    if facts.get("total_s") is None or ref.get("total_s") is None or not le(facts["total_s"], TIME_FACTOR * ref["total_s"]):
        j["fail"].append("farm total_seconds %s is not within %.1f times the reference's %s" % (facts.get("total_s"), TIME_FACTOR, ref.get("total_s")))
    if facts.get("peak_mb") is None or ref.get("peak_mb") is None or not le(facts["peak_mb"], MEM_FACTOR * ref["peak_mb"]):
        j["fail"].append("peak memory %s MB is not within %.2f times the reference's %s MB" % (facts.get("peak_mb"), MEM_FACTOR, ref.get("peak_mb")))
    j["ok"] = not j["fail"]
    j["pred_ok"] = not j["miss"]
    return j


def metric_line(label: str, m) -> str:
    if m is None:
        return "    %-34s no card" % label
    return "    %-34s baskets %d, stuck days %.0f, cycles %d; closed profit %.0f, end mark %.0f, floor %.0f, trades %d; peak margin %.0f, worst floating hour %.0f" % (
        label, m["n365"], m["stuck"], m["n_cyc"], m["closed"], m["endmark"], m["floor"], m["trades"], m["peak_margin"], m["worst"])


def render_mini(j: dict, info: dict) -> str:
    L = ["T-616 S1k: THE JUDGED MINI-RUN ON THE FARM (ONE card on OUR tape, started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t616_ours_combo.py --mini` from the card %s, the control %s and the st160 reference %s, the plan file logs/t616/plan_ours.json (sha256 %s); "
         "script md5 %s; farm code tree digest %s (check-code exit %s); prediction: MINI_PRED of the script, written before the first job." % (
             PROV, info["when"], info["card"], info["control"], info["ref"], info["plan_sha"], info["md5"], info["tree"], info["check_rc"]),
         "",
         MINI_PRED,
         "",
         "M1 %s %s: PIPELINE %s; PREDICTION OF THE REACH ANALYSIS %s" % (j["sym"], j["arm"], "PASS" if j["ok"] else "FAIL", "HIT" if j["pred_ok"] else "MISS")]
    for f in j["fail"]:
        L.append("    FAIL: " + f)
    for f in j["miss"]:
        L.append("    MISS: " + f)
    L.append("    MemAvailable at the start: %s" % _f(info.get("mem_gb"), "%.1f GB", "not read in this invocation (the card was written by an earlier one)"))
    L += j["lines"]
    L += info.get("numbers", [])
    L += ["", "SUMMARY: pipeline %s, reach prediction %s; core %s (%s); patched config fingerprint %s; cycles differing from the champion %s, from the %s %s" % (
        "PASS" if j["ok"] else "FAIL", "HIT" if j["pred_ok"] else "MISS", info.get("core", "?"), "local and predicted" if j["core_ok"] else "NOT the local and predicted core", "matches" if j["fp_ok"] else "DOES NOT MATCH",
        j["diff_ctrl"]["n_differ"] if j["diff_ctrl"] else "n/a", "st160 reference" if j["arm"] == "st160mdp" else "reference (the champion)", j["diff_ref"]["n_differ"] if j["diff_ref"] else "n/a")]
    return "\n".join(L) + "\n"


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def cmd_mini(dry: bool = False, wait_hours: float = MINI_WAIT_H, env: Env = None) -> int:
    env = env or Env()
    plan = load_plan(env.plan_path)
    rep = lint(plan, env)
    for p in rep["problems"]:
        env.out("[T-616] PROBLEM: " + p)
    if rep["problems"]:
        return 2
    pick = pick_mini(plan)
    if pick is None:
        env.out("[T-616] the plan holds no card to run: nothing for a mini-run")
        return 2
    sym, arm, patch = pick
    env.out("[T-616] mini-run: ONE card, %s %s, patch %s; plan sha256 %s" % (sym, arm, json.dumps(patch, sort_keys=True), plan_sha(env.plan_path)))
    if dry:
        return 0
    mem_gb = None
    if env.path_of("new", sym, arm) is None:
        rc = gates(env)
        if rc:
            return rc
        ok, mem_gb = memory_gate(env, wait_hours)
        if not ok:
            env.out("[T-616] REFUSED: MemAvailable %s GB is under the %.0f GB a start needs" % (_f(mem_gb, "%.1f"), MIN_AVAIL_GB))
            return 3
        V.merge_mem_state(env.state_path, plan_sha(env.plan_path), {"M1": mem_gb})
        env.out("[T-616] M1 starts with MemAvailable %.1f GB" % mem_gb)
        ok, fail = run_arms(env, plan, sym, [arm])
        if not ok:
            env.out("[T-616] the mini card FAILED: %s" % "; ".join("%s: %s" % (k, str(v)[:160]) for k, v in sorted(fail.items())))
            return 2
    else:
        env.out("[T-616] the card is already written, not started again")
    mem_gb = mem_gb if mem_gb is not None else (V.merge_mem_state(env.state_path, plan_sha(env.plan_path), {}) or {}).get("M1")
    cfg, pad = env.base_of(sym), env.padded_of(sym)
    p_new, c_new = env.card_of("new", sym, arm)
    p_ctrl, c_ctrl = env.card_of("control", sym, CTRL)
    p_ref, c_ref = env.card_of("control", sym, REF_OF[arm])
    facts, f_ctrl, f_ref = card_facts(c_new), card_facts(c_ctrl), card_facts(c_ref)
    fps = {"asked": env.fp_fn(sym, dict(pad, **patch)), "ctrl": env.fp_fn(sym, pad), "ref": env.fp_fn(sym, dict(pad, **S1.geom_patch(cfg, S1.K_W16))) if REF_OF[arm] == REF else env.fp_fn(sym, pad)}
    rv = reach_verdict(plan["legs"][sym].get("knees") or {}, f_ref["levels"])
    j = judge_mini(sym, arm, patch, cfg, facts, f_ctrl, f_ref, fps, env.local_core(), rv["identical"])
    j["lines"].append("    reach: " + reach_text(rv))
    numbers = []
    for label, which, ck in (("this card (%s)" % arm, "new", arm), ("the champion (control)", "control", CTRL), ("the st160 reference", "control", REF)):
        numbers.append(metric_line(label, metrics_for(env, which, sym, ck)))
    tree = "n/a"
    try:
        tree = (env.tree_digest or (lambda: T14.tree_digest(T14.local_code_hashes())[:12]))()
    except Exception as e:                                       # noqa: BLE001 - the digest is a header field, not a verdict
        tree = "unreadable (%s)" % type(e).__name__
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "card": rel(p_new), "control": rel(p_ctrl), "ref": rel(p_ref), "plan_sha": plan_sha(env.plan_path), "md5": script_md5(), "tree": tree, "check_rc": 0,
            "mem_gb": mem_gb, "numbers": numbers, "core": facts["core"]}
    text = render_mini(j, info)
    with io.open(env.mini_report, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    return 0 if j["ok"] else 2


# ============================================================================== the scorer

def assemble_units(plan: dict, mets: dict) -> dict:
    """units[sym][arm] = {m: metrics or None, status: control | ref | run | standin | missing, identity: bool}.  A dropped arm without a card is a STAND-IN of its reference (mdp := champion, st160mdp := st160)."""
    units = {}
    for sym in S1.PAIRS:
        leg = (plan.get("legs") or {}).get(sym) or {}
        planned, dropped, ident = leg.get("arms") or {}, leg.get("dropped") or {}, set(leg.get("identity") or [])
        u = {CTRL: {"m": mets.get((sym, CTRL)), "status": "control" if mets.get((sym, CTRL)) else "missing", "identity": False},
             REF: {"m": mets.get((sym, REF)), "status": "ref" if mets.get((sym, REF)) else "missing", "identity": False}}
        for arm in ARMS:
            m = mets.get((sym, arm))
            if m is not None:
                u[arm] = {"m": m, "status": "run", "identity": arm in ident}
            elif arm in dropped and arm not in planned:
                u[arm] = {"m": u[REF_OF[arm]]["m"], "status": "standin", "identity": False}
            else:
                u[arm] = {"m": None, "status": "missing", "identity": False}
        units[sym] = u
    return units


def have(units: dict, sym: str, arm: str):
    u = units.get(sym, {}).get(arm)
    return u["m"] if u and u.get("m") else None


def reading_33(legs: list, units: dict) -> dict:
    """Item (33) on the given legs: the sum of income of mdp against the champion's, and the median of the floor ratios."""
    pairs = [(units[s]["mdp"]["m"], units[s][CTRL]["m"]) for s in legs]
    inc_a, inc_c = sum(a["income"] for a, c in pairs), sum(c["income"] for a, c in pairs)
    dev = (inc_a / inc_c - 1.0) if inc_c > 0 else None
    fr = [a["floor"] / c["floor"] for a, c in pairs if c["floor"] > 0]
    med = median(fr)
    ok_inc = None if dev is None else le(abs(dev), P33_INCOME)
    ok_floor = None if med is None else le(med, P33_FLOOR)
    return {"legs": list(legs), "dev": dev, "median": med, "ok_inc": ok_inc, "ok_floor": ok_floor, "hit": S1.tri_all([ok_inc, ok_floor]), "income": (inc_a, inc_c)}


def stat_33(units: dict, legs: list):
    if not legs:
        return None
    r = reading_33(legs, units)
    return (r["dev"], r["median"], r["hit"])


def loo(legs: list, stat, ok) -> list:
    """[(leg, value, bar met or None)] with each leg left out in turn."""
    rows = []
    for s in legs:
        rest = [x for x in legs if x != s]
        v = stat(rest) if rest else None
        rows.append((s, v, ok(v) if v is not None else None))
    return rows


def loo_text(label: str, rows: list, fmt, standins: set) -> str:
    met = sum(1 for _s, _v, o in rows if o)
    flips = [s for s, _v, o in rows if o is False]
    return "leave-one-leg-out %s: %s; bar met in %d of %d leave-outs%s" % (
        label, ", ".join("%s%s %s" % (s, "*" if s in standins else "", fmt(v)) for s, v, _o in rows), met, len(rows), ("; FAILS without " + ", ".join(flips)) if flips else "")


def legs_status(units: dict, arm: str) -> dict:
    return dict((s, units[s][arm]["status"]) for s in S1.PAIRS)


def item33(units: dict) -> dict:
    txt = "S1k mdp on OUR tape keeps the champion's income within +-5 percent (sum over 7 legs) and the median floor ratio at most 1.05"
    st = legs_status(units, "mdp")
    legs_a = [s for s in S1.PAIRS if have(units, s, "mdp") and have(units, s, CTRL)]
    if not legs_a:
        return S1.item(33, txt, None, "no leg holds both the champion card and an mdp card or stand-in", [])
    a = reading_33(legs_a, units)
    standins = set(s for s in legs_a if st[s] == "standin")
    legs_b = [s for s in legs_a if st[s] == "run" and not units[s]["mdp"]["identity"]]
    b = reading_33(legs_b, units) if legs_b else None
    alts = ["reading A (as written: all legs, a dropped leg enters as the champion itself, marked *): income of mdp %.0f against the champion's %.0f (deviation %s, bar +-%.2f: %s); median floor ratio %s over %d legs (bar <= %.2f: %s); legs %d, stand-ins %s" % (
        a["income"][0], a["income"][1], _f(a["dev"], "%+.4f"), P33_INCOME, a["ok_inc"], _f(a["median"], "%.3f"), len(legs_a), P33_FLOOR, a["ok_floor"], len(legs_a), ",".join(sorted(standins)) or "none")]
    if b:
        alts.append("reading B (the legs where the arm really ran, no stand-in): legs %s; income %.0f against %.0f (deviation %s: %s); median floor ratio %s (%s) -> %s" % (
            ",".join(b["legs"]), b["income"][0], b["income"][1], _f(b["dev"], "%+.4f"), b["ok_inc"], _f(b["median"], "%.3f"), b["ok_floor"], S1.word(b["hit"])))
    alts.append("carried by: %d of %d legs enter reading A as the champion itself (deviation 0, floor ratio 1.000 by construction); %s" % (
        len(standins), len(legs_a), ("only %s can move the sum" % ",".join(b["legs"])) if b else "no leg with a card of the lever can move the sum yet"))
    alts.append(loo_text("income deviation and median floor ratio", loo(legs_a, lambda rest: stat_33(units, rest), lambda v: v[2]), lambda v: "n/a" if v is None else "%s/%s" % (_f(v[0], "%+.3f"), _f(v[1], "%.3f")), standins))
    it = S1.item(33, txt, a["hit"], "income deviation %s (bar +-%.2f), median floor ratio %s (bar <= %.2f) over %d legs" % (_f(a["dev"], "%+.4f"), P33_INCOME, _f(a["median"], "%.3f"), P33_FLOOR, len(legs_a)), alts)
    if b and b["hit"] != a["hit"]:
        it["split"] = True
        it["alts"].insert(0, "SPLIT: reading A says %s, reading B says %s; both are printed, the builder does not pick one" % (S1.word(a["hit"]), S1.word(b["hit"])))
    it["incomplete_legs"] = [s for s in S1.PAIRS if s not in legs_a]
    return it


def verdicts_34(legs: list, units: dict) -> dict:
    import t514_lever_tournament as K
    return dict((s, K.verdict(units[s][CTRL]["m"]["yearly"], units[s]["st160mdp"]["m"]["yearly"])) for s in legs)


def item34(units: dict) -> dict:
    txt = "S1k st160mdp on OUR tape loses the yearly ratio in at least 5 of 7 legs"
    st = legs_status(units, "st160mdp")
    legs_a = [s for s in S1.PAIRS if have(units, s, "st160mdp") and have(units, s, CTRL) and units[s][CTRL]["m"].get("yearly") is not None and units[s]["st160mdp"]["m"].get("yearly") is not None]
    if not legs_a:
        return S1.item(34, txt, None, "no leg holds both the champion card and an st160mdp card or stand-in", [])
    v = verdicts_34(legs_a, units)
    losses = sum(1 for x in v.values() if x == "loss")
    standins = set(s for s in legs_a if st[s] == "standin")
    complete = len(legs_a) == N_LEGS
    hit = (losses >= P34_LOSSES) if (complete or losses >= P34_LOSSES) else None
    alts = ["won/lost/tied by the yearly ratio against the champion (tie band of the project): %d/%d/%d of %d legs; per leg: %s" % (
        sum(1 for x in v.values() if x == "win"), losses, sum(1 for x in v.values() if x == "tie"), len(legs_a), ", ".join("%s%s %s" % (s, "*" if s in standins else "", v[s]) for s in legs_a)),
        "stand-ins marked *: the leg's lot ladder does not change under the raised stop, so st160mdp is the st160 card (the arm is dropped, S1.plan_s1f rule)"]
    act = [s for s in legs_a if st[s] == "run" and not units[s]["st160mdp"]["identity"]]
    alts.append("reading B (legs where the arm really ran): %d of %d legs lost%s (the bar of 5 of 7 cannot be met by fewer than 5 legs, so this reading carries no word)" % (
        sum(1 for s in act if v[s] == "loss"), len(act), (": " + ", ".join("%s %s" % (s, v[s]) for s in act)) if act else ""))
    rows = loo(legs_a, lambda rest: sum(1 for s in rest if v[s] == "loss") * 1.0 / len(rest), lambda x: ge(x, P34_LOSSES / float(N_LEGS)))
    alts.append(loo_text("loss share (bar 5/7 = %.3f)" % (P34_LOSSES / float(N_LEGS)), rows, lambda x: "n/a" if x is None else "%.3f" % x, standins))
    it = S1.item(34, txt, hit, "st160mdp loses %d of %d legs (bar >= %d of %d)" % (losses, len(legs_a), P34_LOSSES, N_LEGS), alts)
    it["incomplete_legs"] = [s for s in S1.PAIRS if s not in legs_a]
    return it


def s1f_word(path: str):
    """The word of item (20) in the score report of the T-613 variants, or None when the report does not exist yet."""
    try:
        with io.open(path, encoding="utf-8") as f:
            for ln in f:
                m = re.match(r"^\(20\) (HIT|MISS|SPLIT|INCOMPLETE|NOT SCORABLE): ", ln)
                if m:
                    return m.group(1)
    except OSError:
        return None
    return None


def decision_lines(items: list, s1f: str) -> list:
    """The decision rule of predict_1024side that this stage can apply: (33) holds and S1f's mdp reduction stands -> 'deeper ladder' is a nearly free lever on the current tape and is proposed first."""
    w33 = [i for i in items if i["id"] == 33][0]
    word33 = "INCOMPLETE" if w33.get("incomplete") else ("SPLIT" if w33.get("split") else S1.word(w33["hit"]))
    if word33 in ("INCOMPLETE", "SPLIT", "NOT SCORABLE"):
        verdict = "PENDING (item 33 is %s)" % word33
    elif word33 == "MISS":
        verdict = "does not apply (33 fails)"
    elif s1f == "HIT":
        verdict = "APPLIES: 'deeper ladder' is a nearly free lever on the current tape and is proposed first (the operator's word needed; read the status block for the legs where the arm is a stand-in)"
    elif s1f is None:
        verdict = "PENDING (docs/reports/T613_variants_score.txt holds no item (20) yet)"
    else:
        verdict = "does not apply or PENDING (S1f item (20) is %s: read its line, the rule needs the S1f mdp reduction to stand)" % s1f
    return ["(33) holds and S1f's mdp reduction stands -> 'deeper ladder' is a nearly free lever on the current tape and is proposed first: " + verdict,
            "(34) is information for the price of step x1.6 + deeper next to step x1.6 alone; no rule hangs on it.  A SEARCH is not designed by any outcome; nothing here changes a live bot or a champion."]


def score_all(units: dict) -> list:
    return [item33(units), item34(units)]


def mark_incomplete(items: list, units: dict) -> list:
    for it in items:
        miss = it.get("incomplete_legs") or []
        if miss:
            it["incomplete"] = True
            it["alts"].insert(0, "INCOMPLETE: no number for legs %s; the reading so far would be %s" % (",".join(miss), S1.word(it["hit"])))
    return items


def word_of(it: dict) -> str:
    if it.get("incomplete"):
        return "INCOMPLETE"
    if it.get("split"):
        return "SPLIT"
    return S1.word(it["hit"])


# ----------------------------------------------------------------------------- tables

def pair_vs_control(u: dict, c: dict) -> dict:
    import t514_lever_tournament as K
    return {"verdict": K.verdict(c["yearly"], u["yearly"]), "d_closed": u["closed"] - c["closed"], "d_end": u["endmark"] - c["endmark"], "d_income": u["income"] - c["income"],
            "floor_ratio": (u["floor"] / c["floor"]) if c["floor"] > 0 else None, "trades_ratio": (u["trades"] / float(c["trades"])) if c["trades"] else None,
            "margin_ratio": (u["peak_margin"] / c["peak_margin"]) if c["peak_margin"] > 0 else None, "worst_ratio": (u["worst"] / c["worst"]) if c["worst"] > 0 else None}


def status_text(unit: dict) -> str:
    return {"control": "control", "ref": "existing", "run": "IDENTITY RUN" if unit.get("identity") else "run", "standin": "stand-in", "missing": "MISSING"}[unit["status"]]


def table_levels(units: dict) -> list:
    L = ["TABLE 1: levels per leg and arm on OUR tape %s .. %s (income = closed profit + end mark; floor = the piggy-bank floor; yearly = income per year over floor)" % WINDOW,
         "  %-7s %-9s %-9s %7s %-6s %9s %9s %9s %8s %7s %6s %7s %-8s" % ("leg", "arm", "source", "yearly", "vs ch.", "income", "closed", "end mark", "floor", "trades", "baskt", "stuck d", "stop-out")]
    for sym in S1.PAIRS:
        c = units[sym][CTRL]["m"]
        for arm in (CTRL, REF) + ARMS:
            u = units[sym][arm]
            m = u["m"]
            if m is None:
                L.append("  %-7s %-9s %-9s (no card)" % (sym, arm, status_text(u)))
                continue
            vd = "-" if arm == CTRL or c is None or c.get("yearly") is None or m.get("yearly") is None else pair_vs_control(m, c)["verdict"]
            L.append("  %-7s %-9s %-9s %7s %-6s %9.0f %9.0f %9.0f %8.0f %7d %6d %7.0f %-8s" % (sym, arm, status_text(u), _f(m["yearly"], "%.3f"), vd, m["income"], m["closed"], m["endmark"], m["floor"], m["trades"], m["n365"], m["stuck"],
                                                                                              "STOPPED" if m["stopped_out"] else ("no" if m["tape_ok"] else "TRUNCATED?")))
    return L


def table_paired(units: dict) -> list:
    L = ["TABLE 2: PAIRED against the champion on the same window (differences: arm minus champion; floor and trades as ratios of the arm over the champion)",
         "  %-7s %-9s %-9s %-5s %10s %10s %10s %7s %7s" % ("leg", "arm", "source", "w/l/t", "d closed", "d end mark", "d income", "floor", "trades")]
    pooled = {}
    for arm in (REF,) + ARMS:
        rows = []
        for sym in S1.PAIRS:
            u, c = units[sym][arm], units[sym][CTRL]["m"]
            if u["m"] is None or c is None or u["m"].get("yearly") is None or c.get("yearly") is None:
                if u["m"] is None:
                    L.append("  %-7s %-9s %-9s (no card)" % (sym, arm, status_text(u)))
                continue
            p = pair_vs_control(u["m"], c)
            rows.append((sym, u, p))
            L.append("  %-7s %-9s %-9s %-5s %10.0f %10.0f %10.0f %7s %7s" % (sym, arm, status_text(u), p["verdict"], p["d_closed"], p["d_end"], p["d_income"], _f(p["floor_ratio"], "%.3f"), _f(p["trades_ratio"], "%.3f")))
        if rows:
            fa, fc = sum(u["m"]["floor"] for _s, u, _p in rows), sum(units[s][CTRL]["m"]["floor"] for s, _u, _p in rows)
            ta, tc = sum(u["m"]["trades"] for _s, u, _p in rows), sum(units[s][CTRL]["m"]["trades"] for s, _u, _p in rows)
            v = [p["verdict"] for _s, _u, p in rows]
            pooled[arm] = "  %-7s %-9s %-9s %d/%d/%d %10.0f %10.0f %10.0f %7s %7s" % ("POOLED", arm, "%d legs" % len(rows), v.count("win"), v.count("loss"), v.count("tie"), sum(p["d_closed"] for _s, _u, p in rows),
                                                                                       sum(p["d_end"] for _s, _u, p in rows), sum(p["d_income"] for _s, _u, p in rows), _f(fa / fc if fc > 0 else None, "%.3f"),
                                                                                       _f(ta / float(tc) if tc else None, "%.3f"))
    L += [pooled[a] for a in (REF,) + ARMS if a in pooled]
    return L


def table_margin(units: dict) -> list:
    L = ["TABLE 3: MARGIN USE (the deeper ladder buys fewer hangs with capital: peak hourly margin of both sides together and the worst floating hour, with the ratio to the champion)",
         "  %-7s %-9s %-9s %11s %7s %11s %7s %7s" % ("leg", "arm", "source", "peak margin", "ratio", "worst hour", "ratio", "floor")]
    for sym in S1.PAIRS:
        c = units[sym][CTRL]["m"]
        for arm in (CTRL, REF) + ARMS:
            u = units[sym][arm]
            if u["m"] is None:
                continue
            p = pair_vs_control(u["m"], c) if (c is not None and arm != CTRL) else None
            L.append("  %-7s %-9s %-9s %11.0f %7s %11.0f %7s %7s" % (sym, arm, status_text(u), u["m"]["peak_margin"], _f(p["margin_ratio"], "%.3f") if p else "-", u["m"]["worst"], _f(p["worst_ratio"], "%.3f") if p else "-",
                                                                     _f(p["floor_ratio"], "%.3f") if p else "-"))
    for arm in (REF,) + ARMS:
        run = [s for s in S1.PAIRS if units[s][arm]["status"] in ("run", "ref") and units[s][arm]["m"] is not None and units[s][CTRL]["m"] is not None and not units[s][arm].get("identity")]
        if run:
            mr = [pair_vs_control(units[s][arm]["m"], units[s][CTRL]["m"])["margin_ratio"] for s in run]
            wr = [pair_vs_control(units[s][arm]["m"], units[s][CTRL]["m"])["worst_ratio"] for s in run]
            L.append("  %s over %d legs where the card is not a stand-in: median peak-margin ratio %s, median worst-hour ratio %s" % (
                arm, len(run), _f(median([x for x in mr if x is not None]), "%.3f"), _f(median([x for x in wr if x is not None]), "%.3f")))
    return L


def segments(units: dict) -> list:
    """SEGMENT DECOMPOSITION: per leg and arm that really differs from the champion, the closed-profit difference by half-year of the close, the share of the tape-start half-year and the blocks that carry it."""
    L = ["SEGMENTS: closed-profit difference (arm minus champion) by half-year of the close; the tape-start half-year share and the three blocks that carry most of the absolute difference"]
    n = 0
    for sym in S1.PAIRS:
        c = units[sym][CTRL]["m"]
        for arm in (REF,) + ARMS:
            u = units[sym][arm]
            if u["m"] is None or c is None or (u["status"] == "standin" and arm != REF):
                continue
            if arm != REF and diff_digests(u["m"]["digests"], c["digests"])["n_differ"] == 0:
                L.append("  %s %s: identical to the champion in every cycle: nothing to decompose" % (sym, arm))
                continue
            keys = sorted(set(u["m"]["half"]) | set(c["half"]))
            d = dict((k, u["m"]["half"].get(k, 0.0) - c["half"].get(k, 0.0)) for k in keys)
            tot = sum(abs(x) for x in d.values())
            if tot <= 0:
                L.append("  %s %s: closed profit equal in every half-year" % (sym, arm))
                continue
            first = keys[0]
            top = sorted(keys, key=lambda k: -abs(d[k]))[:3]                # rank:ok - display only: the blocks that carry most of an observed difference, no choice is made from them
            n += 1
            L.append("  %s %s: d closed %.0f; tape-start half-year %s share %.0f%%; top blocks %s carry %.0f%% (%d half-years)" % (
                sym, arm, sum(d.values()), first, 100.0 * abs(d[first]) / tot, ", ".join("%s %.0f" % (k, d[k]) for k in top), 100.0 * sum(abs(d[k]) for k in top) / tot, len(keys)))
    if not n:
        L.append("  no arm differs from the champion in closed profit")
    return L


def status_block(plan: dict, units: dict) -> list:
    L = ["STATUS of the arms (run = a card of run_catalog/T616_OURS; stand-in = the arm is dropped by the ladder rule and enters as its reference: mdp := champion card, st160mdp := st160 card; existing = run_catalog/T613_S1D)"]
    for sym in S1.PAIRS:
        leg = (plan.get("legs") or {}).get(sym) or {}
        parts, reasons = [], []
        for arm in ARMS:
            u = units[sym][arm]
            t = status_text(u)
            if u["status"] == "standin":
                why = ((leg.get("dropped") or {}).get(arm) or ["?", ""])[0]
                if WHY_TEXT.get(why, why) not in reasons:
                    reasons.append(WHY_TEXT.get(why, why))
            if u["status"] == "run" and u["m"] is not None:
                ref = units[sym][REF_OF[arm]]["m"]
                chm = units[sym][CTRL]["m"]
                if ref is not None:
                    d = diff_digests(u["m"]["digests"], ref["digests"])
                    t += ": %d positions differ from %s" % (d["n_differ"], REF_OF[arm])
                    if arm == "st160mdp" and chm is not None:
                        t += ", %d from the champion" % diff_digests(u["m"]["digests"], chm["digests"])["n_differ"]
                if u.get("identity") and ref is not None and diff_digests(u["m"]["digests"], ref["digests"])["n_differ"] != 0:
                    t += " - STAND-IN PREMISE FALSIFIED (the ladder rule does not guarantee identity)"
            parts.append("%s %s" % (arm, t))
        L.append("  %-7s %s%s" % (sym, "; ".join(parts), (" [stand-in because: %s]" % "; ".join(reasons)) if reasons else ""))
    return L


def caveat_lines(units: dict) -> list:
    n_stand = sum(1 for s in S1.PAIRS for a in ARMS if units[s][a]["status"] == "standin")
    if n_stand:
        debt = ("  DEBT (owner T-616, S1k): %d of %d arm cells are STAND-INS resting on the stage-1 ladder rule (the static lot ladder is identical, so the run is taken as identical); the judged mini-run of 24.10 "
                "(docs/reports/T616_ours_combo_mini.txt) showed that rule APPROXIMATE, not exact - read the STATUS block for the cards that differ from their reference; "
                "the farm re-run that cures it is `--plan --identity-legs <legs> --write` followed by `--run` (one card per leg and arm)." % (n_stand, N_LEGS * len(ARMS)))
    else:
        debt = "  no DEBT of stand-ins: every arm cell has a card of its own."
    return ["CAVEATS (typed):", debt,
            "  %s: one tape (4.1 years), seven legs, one start date per leg: there are as many independent yearly observations as there are; no run can add more, and a backtest does not know restart slippage." % BORDER]


def render_score(items: list, plan: dict, units: dict, info: dict) -> str:
    L = ["T-616 S1k: predictions (33)-(34) of predict_1024side SCORED BY THEIR OWN TEXT, with the paired tables on OUR tape",
         "%s: written %s (by date) by `python -X utf8 scripts/t616_ours_combo.py --score` from the cards run_catalog/T613_S1D/<SYM>/{champion,st160}.json (control and existing) and run_catalog/T616_OURS/<SYM>/{mdp,st160mdp}.json, "
         "the plan file logs/t616/plan_ours.json (sha256 %s); script md5 %s; prediction: docs/tasks.yaml T-616 predict_1024side (09:43 24.10, written before any run of S1g-S1k)." % (PROV, info["when"], info["plan_sha"], info["md5"]),
         "A prediction whose cards are not all there is scored on those that are and says so; one with none is NOT SCORABLE, never a MISS.", ""]
    L += status_block(plan, units) + [""]
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], word_of(it), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    L += ["", "DECISION RULES of predict_1024side applied:"] + ["  " + x for x in decision_lines(items, info.get("s1f"))] + [""]
    L += table_levels(units) + [""] + table_paired(units) + [""] + table_margin(units) + [""] + segments(units) + [""] + caveat_lines(units)
    return "\n".join(L) + "\n"


def load_mets(plan: dict, env: Env) -> dict:
    mets = {}
    for sym in S1.PAIRS:
        for which, key in (("control", CTRL), ("control", REF), ("new", "mdp"), ("new", "st160mdp")):
            m = metrics_for(env, which, sym, key)
            if m is not None:
                mets[(sym, key)] = m
    return mets


def cmd_score(write=None, env: Env = None) -> int:
    env = env or Env()
    plan = load_plan(env.plan_path)
    mets = load_mets(plan, env)
    units = assemble_units(plan, mets)
    items = mark_incomplete(score_all(units), units)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": plan_sha(env.plan_path), "md5": script_md5(), "s1f": s1f_word(env.s1f_score)}
    text = render_score(items, plan, units, info)
    with io.open(write or env.score_report, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    return 0


# ============================================================================== self-test (synthetic: no ssh, no engine, no catalog, no repository data)

_TOY = {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 10,
        "mult_stop_base_buy": 5, "mult_stop_base_sell": 5, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "max_lot_base_buy": 99.0, "max_lot_base_sell": 99.0}


def _toy_lots(cfg, side):
    """A toy 15-knee ladder: 0.1 x 1.5^min(k, stop) capped at max_lot_base; a stop of 0 is 'uncapped natively'."""
    stop = int(cfg.get("mult_stop_base_%s" % side) or 0)
    cap = float(cfg.get("max_lot_base_%s" % side) or 99.0)
    return [round(min(cap, 0.1 * 1.5 ** (k if stop == 0 else min(k, stop))), 6) for k in range(15)]


def _fake_fp(sym, cfg):
    return hashlib.md5(json.dumps([sym, cfg, list(WINDOW)], sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _cyc(direction, levels, i, profit=None):
    return {"direction": direction, "levels": levels, "open_time": "2022-07-%02dT10:00:00" % (1 + i % 28), "close_time": "2022-07-%02dT12:00:00" % (1 + i % 28), "lifetime_hours": 2.0 + i,
            "profit": (1.0 + i) if profit is None else profit, "closed": True, "close_reason": None}


def _ref_cycles(bump=0.0):
    """Six cycles: buy levels 1, 4, 3 (deepest 4) and sell levels 1, 2, 1 (deepest 2); `bump` moves the profit of the first one."""
    return [_cyc(1 if i % 2 == 0 else -1, lv, i, profit=(1.0 + i + (bump if i == 0 else 0.0))) for i, lv in enumerate((1, 1, 4, 2, 3, 1))]


def _card(sym, fp, cycles, core=None, total_s=100.0, peak=1000.0, tick=1000, sha="sha", pad=0.3, flags=("--f",), window=None, stopped=False):
    return {"study": STUDY, "key": "x", "symbol": sym, "window": list(window or WINDOW), "worker_flags": list(flags), "input_fp": fp,
            "payload": {"tick_count": tick, "tick_cache_sha256": sha, "spread_pad_pips": pad, "total_seconds": total_s, "peak_memory_mb": peak, "stop_out": {"outcome": {"stopped_out": stopped}},
                        "provenance": {"core_sha256": (core or EXPECT_CORE) + "0" * 56}, "cycles": cycles}}


class _Farm:
    """A farm that only answers `grep MemAvailable`: one reading (GB) per call, the last one repeated."""

    def __init__(self, readings):
        self.readings, self.calls = list(readings), 0

    def run(self, script, timeout=600):
        gb = self.readings[min(self.calls, len(self.readings) - 1)]
        self.calls += 1
        return 0, "MemAvailable:  %d kB\n" % int(gb * 1048576)


def _m(sym, income=1000.0, closed=None, floor=500.0, yearly=1.0, trades=100, worst=300.0, peak_margin=50.0, n365=0, stuck=0.0, digests=None, half=None, stopped_out=False, tape_ok=True):
    """A metrics dict as metrics_of_card returns it."""
    closed = income if closed is None else closed
    return {"sym": sym, "income": income, "closed": closed, "endmark": income - closed, "floor": floor, "yearly": yearly, "trades": trades, "worst": worst, "peak_margin": peak_margin, "n365": n365,
            "stuck": stuck, "n_cyc": 6, "half": dict(half or {"2022H2": closed}), "blocks": {}, "tape_ok": tape_ok, "core": EXPECT_CORE, "stopped_out": stopped_out, "total_s": 100.0, "peak_mb": 1000.0,
            "digests": list(digests if digests is not None else ["a", "b", "c"]), "levels": {"buy": 4, "sell": 2}, "fp": "fp"}


class _World:
    """The catalogs, the farm and the engine of the self-test, in memory.  keep=None: the toy default (AUDCAD has nothing to raise, EURCAD's lot cap binds below the stop, the rest keep both arms);
    keep=(...): only those legs keep arms, the others have a binding lot cap."""

    def __init__(self, tmp, memory=(190.0,), keep=None):
        self.cfgs = dict((s, dict(_TOY)) for s in S1.PAIRS)
        if keep is None:
            self.cfgs["AUDCAD"].update(mult_stop_base_buy=0, mult_stop_base_sell=0)
            self.cfgs["EURCAD"].update(max_lot_base_buy=0.4, max_lot_base_sell=0.4)
        else:
            for s in S1.PAIRS:
                if s not in keep:
                    self.cfgs[s].update(max_lot_base_buy=0.4, max_lot_base_sell=0.4)
        self.invalid, self.cards, self.dispatched, self.fail_keys, self.mets = set(), {}, [], set(), {}
        self.oserrors, self.differ, self.core, self.code_rc = 0, False, EXPECT_CORE, 0
        self.checked, self.silent, self.fail_keep, self.check_calls, self.stopped = [], False, set(), 0, False
        self.sleeps, self.log, self.tmp = [], [], tmp
        self.farm = _Farm(memory)
        self.ticks = [0.0]
        for sym in S1.PAIRS:
            pad = self.pad(sym)
            self.cards["CTRL/%s/champion.json" % sym] = _card(sym, _fake_fp(sym, pad), _ref_cycles())
            self.cards["CTRL/%s/st160.json" % sym] = _card(sym, _fake_fp(sym, dict(pad, **S1.geom_patch(self.cfgs[sym], S1.K_W16))), _ref_cycles(bump=5.0))

    def pad(self, sym):
        return dict(self.cfgs[sym], spread_pad_pips=0.3)

    def problems(self, sym, cfg):
        self.checked.append((sym, dict(cfg)))
        return ["validate: refused"] if sym in self.invalid else []

    def card_file(self, catalog, sym, key):
        p = "%s/%s/%s.json" % (catalog, sym, key)
        return p if p in self.cards else None

    def dispatch(self, sym, jobs, log):
        if self.oserrors > 0:
            self.oserrors -= 1
            raise OSError("ssh dropped")
        self.dispatched.append((sym, sorted(jobs), dict(jobs)))
        fail = {}
        for k, cfg in sorted(jobs.items()):
            if k in self.fail_keys:
                fail[k] = "boom"
                continue
            if self.silent:
                continue
            cyc = list(self.cards["CTRL/%s/%s.json" % (sym, REF_OF[k])]["payload"]["cycles"])
            if self.differ:
                cyc = cyc[:-1]
            self.cards["NEW/%s/%s.json" % (sym, k)] = _card(sym, _fake_fp(sym, cfg), cyc, stopped=self.stopped)
            if k in self.fail_keep:
                fail[k] = "boom"
        return {}, fail

    def check(self, farm):
        self.check_calls += 1
        return self.code_rc

    def clock(self):
        self.ticks[0] += 400.0
        return self.ticks[0]

    def metrics(self, which, sym, key):
        return self.mets.get((which, sym, key))

    def env(self, **kw):
        t = self.tmp
        base = dict(out=self.log.append, base_of=lambda s: dict(self.cfgs[s]), padded_of=self.pad, problems=self.problems, lots_fn=_toy_lots, fp_fn=_fake_fp, read_card=lambda p: self.cards[p],
                    card_file=self.card_file, local_core=lambda: self.core, check_code=self.check, dispatch=self.dispatch, sleep=lambda s: self.sleeps.append(s), clock=self.clock,
                    plan_path=os.path.join(t, "plan.json"), state_path=os.path.join(t, "state.json"), mini_report=os.path.join(t, "mini.txt"), score_report=os.path.join(t, "score.txt"),
                    s1f_score=os.path.join(t, "s1f.txt"), new_catalog="NEW", control_catalog="CTRL", farm=self.farm, tree_digest=lambda: "abcdef123456", metrics=self.metrics)
        base.update(kw)
        return Env(**base)

    def plan(self, identity=()):
        return build_plan(lambda s: dict(self.cfgs[s]), self.pad, self.problems, _toy_lots, identity)


def _t_helpers(check, near):
    import unicodedata
    names = ("GHE", "ER", "A", "EN", "I", "TSE", "A", None, "KA", "O", "ER", "PE", "U", "ES", "A")
    check(BORDER == "".join(" " if n is None else unicodedata.lookup("CYRILLIC CAPITAL LETTER " + n) for n in names), "BORDER is the Cyrillic words of the corpus limit")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "PROV is the provenance word of the T-612 report")
    check(EXPECT_CORE == "41c36b9f" and MIN_AVAIL_GB == 70.0 and WINDOW == ("2022-06-01", "2026-07-15") and STUDY == "t616_ours", "constants: core, memory bar, window, study")
    check(ARMS == ("mdp", "st160mdp") and ARM_SOURCE == {"mdp": "mdp", "st160mdp": "w16mdp"} and REF_OF == {"mdp": "champion", "st160mdp": "st160"} and CTRL == "champion" and REF == "st160", "arms, their sources and references")
    check(TIME_FACTOR == 1.5 and MEM_FACTOR == 1.25 and P33_INCOME == 0.05 and P33_FLOOR == 1.05 and P34_LOSSES == 5 and N_LEGS == 7, "bars of the mini-run and of the predictions")
    check(SIDES == ("buy", "sell") and DIRECTION == {"buy": 1, "sell": -1}, "sides and cycle directions")
    check(NEW_CATALOG.replace(os.sep, "/").endswith("run_catalog/T616_OURS") and CONTROL_CATALOG.replace(os.sep, "/").endswith("run_catalog/T613_S1D"), "catalogs")
    check(os.path.basename(MINI_REPORT) == "T616_ours_combo_mini.txt" and os.path.basename(SCORE_REPORT) == "T616_ours_combo_score.txt" and os.path.basename(PLAN_FILE) == "plan_ours.json", "report and plan names")
    check(all(ord(ch) < 128 for ch in MINI_PRED) and "41c36b9f" in MINI_PRED and "70 GB" in MINI_PRED and "1.5 times" in MINI_PRED and "1.25 times" in MINI_PRED, "MINI_PRED is ASCII and names the bars")
    check(digest({"a": 1}) == digest({"a": 1}) and digest({"a": 1}) != digest({"a": 2}) and len(digest({})) == 12, "digest")
    check(diff_digests(["a", "b"], ["a", "b"]) == {"n_a": 2, "n_b": 2, "n_differ": 0, "first": None}, "diff_digests: equal")
    d = diff_digests(["a", "x", "c"], ["a", "b", "z"])
    check(d["n_differ"] == 2 and d["first"] == 1, "diff_digests: two positions, first at 1")
    d = diff_digests(["a", "b", "c", "d"], ["a", "b"])
    check(d["n_differ"] == 2 and d["first"] == 2 and d["n_a"] == 4 and d["n_b"] == 2, "diff_digests: a length gap counts and starts where the shorter ends")
    d = diff_digests(["q", "b", "c"], ["a", "b"])
    check(d["n_differ"] == 2 and d["first"] == 0, "diff_digests: a difference and a gap")
    check(halfyear_label("2024-06-30T23:59:59") == "2024H1" and halfyear_label("2024-07-01T00:00:00") == "2024H2" and halfyear_label("2022-01-01") == "2022H1", "halfyear_label")
    check(flat_from([1, 2, 3, 3, 3]) == 3 and flat_from([1, 1, 1]) == 1 and flat_from([1, 2, 3]) == 3 and flat_from([]) == 0 and flat_from([5]) == 1, "flat_from")
    cfg = dict(_TOY)
    up = dict(cfg, mult_stop_base_buy=8, mult_stop_base_sell=8)
    check(differing_knees(cfg, up, _toy_lots) == {"buy": list(range(7, 16)), "sell": list(range(7, 16))}, "differing_knees: a raised stop changes knee 7 and deeper in the toy ladder")
    capped = dict(cfg, max_lot_base_buy=0.4, max_lot_base_sell=0.4)
    check(differing_knees(capped, dict(capped, mult_stop_base_buy=8, mult_stop_base_sell=8), _toy_lots) == {"buy": [], "sell": []}, "differing_knees: a binding lot cap hides the raised stop")
    check(differing_knees(cfg, cfg, lambda c, s: [1.0, 2.0]) == {"buy": [], "sell": []} and differing_knees(cfg, dict(cfg), lambda c, s: ([1.0] if c is cfg else [1.0, 2.0])) == {"buy": [2], "sell": [2]}, "differing_knees: a longer ladder differs where it is longer")
    check(levels_by_side([]) is None, "levels_by_side: no cycles -> None")
    lv = levels_by_side(_ref_cycles())
    check(lv == {"buy": 4, "sell": 2}, "levels_by_side: the deepest basket per direction (%s)" % lv)
    check(levels_by_side([_cyc(1, 3, 0), dict(_cyc(1, 9, 1), closed=False)]) == {"buy": 9, "sell": 0}, "levels_by_side: an open basket counts, an unused side is 0")
    check(levels_by_side([{"direction": -1, "levels": None}]) == {"buy": 0, "sell": 0}, "levels_by_side: a missing depth is 0")
    kn = {"buy": [], "sell": [11]}
    check(reach_verdict(kn, {"buy": 15, "sell": 10})["identical"] is True, "reach: the deepest basket 10 never opens knee 11")
    check(reach_verdict(kn, {"buy": 0, "sell": 11})["identical"] is False, "reach: a basket of 11 levels opens knee 11")
    check(reach_verdict(kn, None)["identical"] is None, "reach: no reference cycles -> unknown")
    rv = reach_verdict({"buy": [3, 4], "sell": [11]}, {"buy": 3, "sell": 2})
    check(rv["identical"] is False and rv["per_side"]["buy"] == {"first_knee": 3, "max_levels": 3, "reached": True} and rv["per_side"]["sell"]["reached"] is False, "reach: one reached side is enough")
    txt = reach_text(reach_verdict(kn, {"buy": 15, "sell": 10}))
    check("sell: first changed knee 11, deepest basket 10 (never opened)" in txt and "buy: no changed knee" in txt and txt.endswith("predicted IDENTICAL to the reference"), "reach_text (%s)" % txt)
    check("REACHED" in reach_text(reach_verdict(kn, {"buy": 0, "sell": 12})) and "DIFFERENT" in reach_text(reach_verdict(kn, {"buy": 0, "sell": 12})), "reach_text: reached / different")
    check(reach_text({"identical": None, "per_side": {}}) == "no reference cycles to read", "reach_text: unknown")
    check(median([3, 1, 2]) == 2 and median([1, 2, 3, 4]) == 2.5 and median([]) is None, "median")


def _t_arms_plan(check, near):
    import tempfile
    cfg = dict(_TOY)
    mdp, _n = arm_patch_for(cfg, "mdp")
    check(mdp == {"mult_stop_base_buy": 8, "mult_stop_base_sell": 8}, "mdp: both stops raised by 3 (%s)" % mdp)
    st, _n = arm_patch_for(cfg, "st160mdp")
    check(st == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48, "mult_stop_base_buy": 8, "mult_stop_base_sell": 8}, "st160mdp: step x1.6 (take held) and the raised stops (%s)" % st)
    check(arm_patch_for(dict(cfg, mult_stop_base_buy=14, mult_stop_base_sell=15), "mdp")[0] == {"mult_stop_base_buy": 15}, "mdp: a stop is capped at the side's ceiling, a stop AT the ceiling is left")
    check(arm_patch_for(dict(cfg, mult_stop_base_buy=0), "mdp")[0] == {"mult_stop_base_sell": 8}, "mdp: a stop of 0 (uncapped natively) is left")
    seen = []

    def prob(sym, c):
        seen.append(dict(c))
        return []
    pad = dict(cfg, spread_pad_pips=0.3)
    L = build_leg("NZDCHF", cfg, prob, _toy_lots, pad)
    check(sorted(L["arms"]) == ["mdp", "st160mdp"] and not L["dropped"] and L["arms"]["mdp"] == mdp and L["arms"]["st160mdp"] == st, "build_leg: both arms kept")
    check(L["knees"] == {"buy": list(range(7, 16)), "sell": list(range(7, 16))} and L["stops"] == {"buy": [5, 8], "sell": [5, 8]} and L["flat_from"] == {"buy": 6, "sell": 6}, "build_leg: knees, stops and flat-from knee (%s %s %s)" % (L["knees"]["buy"][:2], L["stops"], L["flat_from"]))
    check(len(seen) == 2 and all(c.get("spread_pad_pips") == 0.3 for c in seen) and seen[0]["mult_stop_base_buy"] == 8, "build_leg: validate() sees the padded config with the patch")
    L = build_leg("AUDCAD", dict(cfg, mult_stop_base_buy=0, mult_stop_base_sell=0), prob, _toy_lots, pad)
    check(not L["arms"] and L["dropped"] == {"mdp": [V.WHY_NOTHING, ""], "st160mdp": [V.WHY_NOTHING, ""]} and L["knees"] == {"buy": [], "sell": []}, "build_leg: nothing to raise -> both dropped")
    L = build_leg("EURCAD", dict(cfg, max_lot_base_buy=0.4, max_lot_base_sell=0.4), prob, _toy_lots, pad)
    check(not L["arms"] and L["dropped"]["mdp"][0] == V.WHY_LADDER and L["dropped"]["st160mdp"][0] == V.WHY_LADDER, "build_leg: an unchanged ladder drops mdp and st160mdp TOGETHER")
    L = build_leg("GBPCAD", cfg, lambda s, c: ["refused"], _toy_lots, pad)
    check(not L["arms"] and L["dropped"]["mdp"] == [V.WHY_INVALID, "refused"], "build_leg: an invalid config is dropped with its reason")
    L = build_leg("USDJPY", dict(cfg, mult_stop_base_buy=15, mult_stop_base_sell=15), prob, _toy_lots, None)
    check(L["dropped"]["mdp"][0] == V.WHY_NOTHING, "build_leg: stops at the ceiling -> nothing to raise")
    L = build_leg("NZDCHF", dict(cfg, max_lot_base_buy=0.4), prob, _toy_lots, pad)
    check(sorted(L["arms"]) == ["mdp", "st160mdp"] and L["knees"]["buy"] == [] and L["knees"]["sell"] == list(range(7, 16)), "build_leg: a ladder that changes on ONE side keeps the arms")
    L = build_leg("USDJPY", cfg, lambda s, c: (["bad"] if "grid_step_base_pips_buy" in c and c["grid_step_base_pips_buy"] != 20 else []), _toy_lots, pad)
    check(sorted(L["arms"]) == ["mdp"] and L["dropped"] == {"st160mdp": [V.WHY_INVALID, "bad"]}, "build_leg: one arm invalid, the other kept")
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp)
        plan = w.plan()
        sz = plan_size(plan)
        check(plan["window"] == list(WINDOW) and plan["study"] == STUDY and plan["catalog"] == rel(NEW_CATALOG) and plan["raise"] == 3 and plan["k_step"] == 1.6, "plan header")
        check(sz["legs_dropped"] == ["AUDCAD", "EURCAD"] and sz["legs_kept"] == ["GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY"] and sz["cards"] == 10 and sz["by_arm"] == {"mdp": 5, "st160mdp": 5} and sz["identity_cards"] == 0, "plan size (%s)" % sz)
        cards = plan_cards(plan)
        check(cards[0][:2] == ("GBPCAD", "mdp") and cards[1][:2] == ("GBPCAD", "st160mdp") and cards[-1][:2] == ("USDJPY", "st160mdp") and not any(c[3] for c in cards), "plan_cards: leg order, mdp before st160mdp")
        w2 = _World(tmp, keep=("NZDCHF",))
        p2 = w2.plan()
        s2 = plan_size(p2)
        check(s2["legs_kept"] == ["NZDCHF"] and s2["cards"] == 2 and len(s2["legs_dropped"]) == 6, "plan size with one leg kept")
        pi = w2.plan(identity=("EURCAD",))
        si = plan_size(pi)
        check(pi["legs"]["EURCAD"]["identity"] == ["mdp", "st160mdp"] and si["cards"] == 4 and si["identity_cards"] == 2 and si["legs_kept"] == ["NZDCHF"] and "EURCAD" in si["legs_dropped"], "identity legs keep their dropped arms as identity cards (%s)" % si)
        check(pi["legs"]["EURCAD"]["arms"]["mdp"] == arm_patch_for(w2.cfgs["EURCAD"], "mdp")[0], "identity card carries the real patch")
        wv = _World(tmp, keep=("NZDCHF",))
        wv.invalid.add("EURCAD")
        pv = wv.plan(identity=("EURCAD",))
        check(pv["legs"]["EURCAD"]["identity"] == [] and pv["legs"]["EURCAD"]["arms"] == {}, "an identity card whose patched config is invalid is not kept")
        wr = _World(tmp, keep=("NZDCHF",))
        wr.cards["CTRL/NZDCHF/st160.json"]["payload"]["cycles"].append(_cyc(-1, 9, 7))
        lr = plan_lines(wr.plan(), wr.env())
        check(any("reach of mdp:" in ln and "predicted IDENTICAL" in ln for ln in lr) and any("reach of st160mdp:" in ln and "REACHED" in ln and "predicted DIFFERENT" in ln for ln in lr),
              "plan_lines: each arm is read against ITS reference card (mdp: the champion, st160mdp: st160)")
        pn = _World(tmp).plan(identity=("AUDCAD",))
        check(pn["legs"]["AUDCAD"]["identity"] == [] and pn["legs"]["AUDCAD"]["arms"] == {}, "an arm with nothing to raise has no identity card")
        try:
            w2.plan(identity=("EURUSD",))
            check(False, "an identity leg outside the seven legs is refused")
        except SystemExit:
            check(True, "")
        lines = plan_lines(p2, w2.env())
        head = lines[0]
        check("1 of 7 legs keep an arm (NZDCHF)" in head and "2 cards" in head and "6 legs dropped" in head, "plan_lines: the size line (%s)" % head)
        check(any(ln.startswith("AUDCAD: DROPPED") for ln in lines) and any(ln.startswith("NZDCHF: KEEPS mdp, st160mdp") for ln in lines), "plan_lines: dropped and kept legs")
        check(any("reach of mdp: buy: first changed knee 7, deepest basket 4 (never opened); sell: first changed knee 7, deepest basket 2 (never opened) -> predicted IDENTICAL" in ln for ln in lines) and any("reach of st160mdp" in ln for ln in lines), "plan_lines: the reach of both arms against their reference cards")
        check(sum(1 for ln in lines if "patch {" in ln) == 2 and any("knees whose lot changes: buy none, sell none" in ln for ln in lines), "plan_lines: the patches and the changed knees")
        li = plan_lines(pi, w2.env())
        check(any(ln.startswith("EURCAD: DROPPED") and "[identity cards kept: mdp, st160mdp]" in ln for ln in li), "plan_lines: identity cards are said")
        pw = write_plan(p2, os.path.join(tmp, "p.json"))
        env = w2.env(plan_path=pw)
        check(load_plan(pw)["legs"]["NZDCHF"]["arms"] == p2["legs"]["NZDCHF"]["arms"] and len(plan_sha(pw)) == 12, "plan file round trip")
        try:
            load_plan(os.path.join(tmp, "nothing.json"))
            check(False, "a missing plan file is refused")
        except SystemExit:
            check(True, "")
        with io.open(os.path.join(tmp, "q.json"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"study": "other", "legs": {}}))
        try:
            load_plan(os.path.join(tmp, "q.json"))
            check(False, "a plan of another study is refused")
        except SystemExit:
            check(True, "")
        rc = cmd_plan(os.path.join(tmp, "w.json"), (), w2.env())
        check(rc == 0 and os.path.exists(os.path.join(tmp, "w.json")) and any("lint: 0 problems" in x for x in w2.log) and any("plan written" in x for x in w2.log), "cmd_plan: writes the plan and lints clean")
        w3 = _World(tmp, keep=("NZDCHF",))
        del w3.cards["CTRL/AUDCAD/champion.json"]
        check(cmd_plan(None, (), w3.env()) == 2 and any("PROBLEM" in x for x in w3.log), "cmd_plan: a problem is exit 2")


def _lint_problems(mutate_world=None, mutate_plan=None, keep=("NZDCHF",)):
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp, keep=keep)
        plan = w.plan()
        if mutate_world:
            mutate_world(w)
        if mutate_plan:
            mutate_plan(plan)
        return lint(plan, w.env())["problems"], w


def _has(problems, *needles):
    return any(all(n in p for n in needles) for p in problems)


def _t_lint(check, near):
    pr, w = _lint_problems()
    check(pr == [], "lint: the clean world has no problem (%s)" % pr[:2])
    pr, _w = _lint_problems(mutate_plan=lambda p: p.update(window=["2022-06-01", "2026-07-16"]))
    check(_has(pr, "plan window"), "lint: a wrong window")
    pr, _w = _lint_problems(mutate_plan=lambda p: p.update(catalog="run_catalog/other"))
    check(_has(pr, "plan catalog"), "lint: a wrong catalog")
    pr, _w = _lint_problems(mutate_plan=lambda p: p["legs"].update(EURUSD={}))
    check(_has(pr, "EURUSD is not one of the seven legs"), "lint: a foreign leg")
    pr, _w = _lint_problems(mutate_plan=lambda p: p["legs"].pop("USDJPY"))
    check(_has(pr, "USDJPY: the leg is missing"), "lint: a missing leg")
    pr, _w = _lint_problems(mutate_plan=lambda p: p["legs"]["NZDCHF"]["arms"]["mdp"].update(mult_stop_base_buy=9))
    check(_has(pr, "NZDCHF mdp", "not the patch of the champion of today"), "lint: a patch that is not the champion's of today")
    pr, _w = _lint_problems(mutate_plan=lambda p: p["legs"]["NZDCHF"]["arms"]["mdp"].update(max_lot_base_buy=3.0))
    check(_has(pr, "neither a stop nor a step"), "lint: a foreign field in a patch")
    pr, _w = _lint_problems(mutate_plan=lambda p: p["legs"]["NZDCHF"]["arms"].__setitem__("mdp", {"grid_step_base_pips_buy": 32}))
    check(_has(pr, "NZDCHF mdp", "raises no stop") and _has(pr, "NZDCHF mdp: the patch touches the step"), "lint: an mdp patch must raise stops and not touch the step")
    pr, _w = _lint_problems(mutate_plan=lambda p: p["legs"]["NZDCHF"]["arms"].__setitem__("st160mdp", {"mult_stop_base_buy": 8, "mult_stop_base_sell": 8}))
    check(_has(pr, "NZDCHF st160mdp: the patch does not scale the step"), "lint: an st160mdp patch must scale the step")
    pr, _w = _lint_problems(mutate_plan=lambda p: p["legs"]["NZDCHF"]["arms"].__setitem__("zzz", {"mult_stop_base_buy": 8}))
    check(_has(pr, "NZDCHF: unknown arm zzz"), "lint: an unknown arm")
    pr, _w = _lint_problems(mutate_world=lambda w: w.invalid.add("NZDCHF"))
    check(_has(pr, "NZDCHF mdp", "invalid for the engine"), "lint: an invalid patched config")
    pr, _w = _lint_problems(mutate_world=lambda w: w.cards.pop("CTRL/NZDCHF/champion.json"))
    check(_has(pr, "NZDCHF: the control-side card", "champion is missing") or _has(pr, "NZDCHF: the control-side card", "/champion is missing"), "lint: a missing control card (%s)" % pr[:1])
    pr, _w = _lint_problems(mutate_world=lambda w: w.cards.pop("CTRL/NZDCHF/st160.json"))
    check(_has(pr, "NZDCHF: the control-side card", "st160 is missing"), "lint: a missing st160 reference card")
    pr, _w = _lint_problems(mutate_world=lambda w: w.cards["CTRL/NZDCHF/champion.json"]["payload"]["provenance"].update(core_sha256="deadbeef" + "0" * 56))
    check(_has(pr, "NZDCHF champion", "core deadbeef"), "lint: a control on another core")
    pr, _w = _lint_problems(mutate_world=lambda w: w.cards["CTRL/NZDCHF/champion.json"].update(input_fp="x"))
    check(_has(pr, "NZDCHF champion", "not the champion of today"), "lint: a control that is not the champion of today")
    pr, _w = _lint_problems(mutate_world=lambda w: w.cards["CTRL/NZDCHF/st160.json"].update(input_fp="x"))
    check(_has(pr, "NZDCHF st160", "not the champion of today", "step x1.6"), "lint: an st160 card of another input")
    pr, _w = _lint_problems(mutate_world=lambda w: w.cards["CTRL/NZDCHF/champion.json"].pop("input_fp"))
    check(_has(pr, "NZDCHF champion", "not the champion of today"), "lint: a control without a fingerprint is not trusted")

    def add_new(w, fp=None, core=None):
        sym = "NZDCHF"
        cfg = dict(w.pad(sym), **w.plan()["legs"][sym]["arms"]["mdp"])
        w.cards["NEW/NZDCHF/mdp.json"] = _card(sym, fp or _fake_fp(sym, cfg), _ref_cycles(), core=core)
    pr, _w = _lint_problems(mutate_world=add_new)
    check(pr == [], "lint: a card in the new catalog with the right fingerprint is fine (%s)" % pr[:1])
    pr, _w = _lint_problems(mutate_world=lambda w: add_new(w, fp="other"))
    check(_has(pr, "NZDCHF mdp", "ANOTHER input"), "lint: a card of another input in the new catalog")
    pr, _w = _lint_problems(mutate_world=lambda w: add_new(w, core="deadbeef"))
    check(_has(pr, "NZDCHF mdp", "core deadbeef"), "lint: a card of another core in the new catalog")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp)
        rep_ = lint(w.plan(), w.env())
        check(any(n.startswith("AUDCAD: mult_stop_base_buy is 0") for n in rep_["notes"]), "lint: the notes of a leg are carried (%s)" % rep_["notes"][:2])
        check(bool(w.checked) and all("spread_pad_pips" in c for _s, c in w.checked), "plan and lint validate the PADDED config every time (%d calls)" % len(w.checked))


def _t_run(check, near):
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp, keep=("GBPCAD", "NZDCHF"))
        p = w.plan()
        pw = write_plan(p, os.path.join(tmp, "plan.json"))
        env = w.env(plan_path=pw)
        check([(s, a) for s, a in cards_missing(env, p)] == [("GBPCAD", ["mdp", "st160mdp"]), ("NZDCHF", ["mdp", "st160mdp"])], "cards_missing: plan order, both arms")
        check(cmd_run(None, 6.0, True, env) == 0 and not w.dispatched and any("4 cards in the plan, 2 legs with missing cards: GBPCAD mdp+st160mdp; NZDCHF mdp+st160mdp" in x for x in w.log), "run --dry: lists, dispatches nothing")
        check(cmd_progress(env) == 0 and any("cards present 0 of 4" in x for x in w.log), "progress: nothing yet")
        w.log.clear()
        rc = cmd_run(None, 6.0, False, w.env(plan_path=pw))
        check(rc == 0 and [d[0] for d in w.dispatched] == ["GBPCAD", "NZDCHF"] and all(d[1] == ["mdp", "st160mdp"] for d in w.dispatched), "run: one dispatch per leg, in plan order, both arms (%s)" % [d[:2] for d in w.dispatched])
        job = w.dispatched[1][2]
        check("champion" not in job and job["mdp"] == dict(w.pad("NZDCHF"), **p["legs"]["NZDCHF"]["arms"]["mdp"]) and job["st160mdp"]["grid_step_base_pips_buy"] == 32 and job["st160mdp"]["spread_pad_pips"] == 0.3,
              "run: jobs are the PADDED config plus the patch and carry no control")
        check(w.farm.calls == 2 and any("finished: cards present 4 of 4" in x for x in w.log) or any("run finished: cards present 4 of 4; failed legs none" in x for x in w.log), "run: one memory read per leg, the finish line")
        n = len(w.dispatched)
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 0 and len(w.dispatched) == n and any("2 legs with missing cards" not in x for x in w.log[-3:]), "run: a second run finds every card and dispatches nothing (resumable by key)")
        check(cmd_progress(w.env(plan_path=pw)) == 0 and any("cards present 4 of 4" in x for x in w.log), "progress: all present")
        check(w.check_calls == 1, "run: nothing to do means no code gate (%d gates)" % w.check_calls)
        # one arm missing -> only that arm is dispatched; the legs filter
        del w.cards["NEW/NZDCHF/st160mdp.json"]
        del w.cards["NEW/GBPCAD/mdp.json"]
        w.log.clear()
        check(cmd_progress(w.env(plan_path=pw)) == 0 and any("NZDCHF: mdp present, st160mdp missing" in x for x in w.log) and any("GBPCAD: mdp missing, st160mdp present" in x for x in w.log) and any("cards present 2 of 4" in x for x in w.log), "progress: present and missing are told apart")
        w.dispatched.clear()
        check(cmd_run(("NZDCHF",), 6.0, False, w.env(plan_path=pw)) == 0 and [(d[0], d[1]) for d in w.dispatched] == [("NZDCHF", ["st160mdp"])], "run: --legs and a missing arm: only that card is dispatched")
        w.dispatched.clear()
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 0 and [(d[0], d[1]) for d in w.dispatched] == [("GBPCAD", ["mdp"])], "run: the rest resumes")
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp, keep=("NZDCHF",), memory=(40.0,))
        pw = write_plan(w.plan(), os.path.join(tmp, "plan.json"))
        check(cmd_run(None, 0.0, False, w.env(plan_path=pw)) == 3 and not w.dispatched and any("REFUSED: MemAvailable 40.0 GB" in x for x in w.log), "run: 40 GB of memory refuses with exit 3, nothing dispatched")
        w.farm = _Farm((40.0, 69.9, 70.0))
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw, farm=w.farm)) == 0 and len(w.dispatched) == 1 and w.farm.calls == 3 and w.sleeps, "run: waits for 70 GB (69.9 refuses, 70.0 starts)")
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp, keep=("NZDCHF",))
        pw = write_plan(w.plan(), os.path.join(tmp, "plan.json"))
        w.code_rc = 1
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 4 and not w.dispatched and w.farm.calls == 0, "run: a failing check-code is exit 4 before any memory read")
        w.code_rc, w.core = 0, "00000000"
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 4 and not w.dispatched and any("the local core is 00000000" in x for x in w.log), "run: another local core is exit 4")
        w.core = EXPECT_CORE
        w.fail_keys = {"mdp"}
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 2 and any("leg NZDCHF FAILED: mdp: boom" in x for x in w.log) and any("failed legs NZDCHF" in x for x in w.log), "run: a failed job is exit 2 and named")
        w.fail_keys = set()
        w.oserrors = 1
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 0 and len(w.dispatched) == 2 and 20 in w.sleeps, "run: one dropped ssh call is retried once")
        w.oserrors = 5
        w.cards.pop("NEW/NZDCHF/mdp.json")
        try:
            cmd_run(None, 6.0, False, w.env(plan_path=pw))
            check(False, "run: a farm that keeps dropping raises after the retries")
        except OSError:
            check(True, "")
        w.oserrors = 0
        w.cards["CTRL/NZDCHF/champion.json"]["input_fp"] = "x"
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 2 and any("PROBLEM" in x for x in w.log), "run: a lint problem is exit 2")
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp, keep=("NZDCHF",))
        pw = write_plan(w.plan(), os.path.join(tmp, "plan.json"))
        w.silent = True
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 2 and any("no card after the dispatch" in x for x in w.log), "run: a dispatch that reports no failure but writes no card is a failure")
        w.silent = False
        w.fail_keep = {"mdp"}
        w.log.clear()
        check(cmd_run(None, 6.0, False, w.env(plan_path=pw)) == 2 and any("leg NZDCHF FAILED: mdp: boom" in x for x in w.log), "run: a reported failure is a failure even when a card was written")
    jobs = jobs_for("NZDCHF", {"a": 1}, {"mdp": {"mult_stop_base_buy": 8}}, lambda s, c: [])
    check(jobs == {"mdp": {"a": 1, "mult_stop_base_buy": 8}}, "jobs_for: the patch laid over the padded config, no control")
    try:
        jobs_for("NZDCHF", {"a": 1}, {"mdp": {"mult_stop_base_buy": 8}}, lambda s, c: ["refused"])
        check(False, "jobs_for: an invalid config stops the plan")
    except SystemExit:
        check(True, "")


def _judge_args(**over):
    """A passing judge case for st160mdp: the card is the st160 reference cycle for cycle, differs from the champion, has the asked fingerprint."""
    champ = card_facts(_card("X", "fpc", _ref_cycles()))
    ref = card_facts(_card("X", "fpr", _ref_cycles(bump=5.0), total_s=100.0, peak=1000.0))
    new = card_facts(_card("X", "fpn", _ref_cycles(bump=5.0), total_s=150.0, peak=1250.0))
    a = dict(sym="X", arm="st160mdp", patch={"grid_step_base_pips_buy": 32, "mult_stop_base_buy": 8}, parent={"grid_step_base_pips_buy": 20, "mult_stop_base_buy": 5}, facts=new, ctrl=champ, ref=ref,
             fps={"asked": "fpn", "ctrl": "fpc", "ref": "fpr"}, core_local=EXPECT_CORE, reach_identical=True)
    a.update(over)
    return a


def _t_mini(check, near):
    import tempfile
    j = judge_mini(**_judge_args())
    check(j["ok"] and j["pred_ok"] and not j["fail"] and not j["miss"] and j["core_ok"] and j["fp_ok"] and j["diff_ref"]["n_differ"] == 0 and j["diff_ctrl"]["n_differ"] == 1, "judge: the baseline case passes (%s)" % j["fail"])
    check(any("field grid_step_base_pips_buy" in ln and "parent 20" in ln and "asked 32" in ln for ln in j["lines"]), "judge: the patched fields are listed with parent and asked values")

    def fails(over, needle, label):
        a = _judge_args(**over)
        r = judge_mini(**a)
        check((not r["ok"]) and any(needle in f for f in r["fail"]), "judge: %s -> FAIL (%s)" % (label, r["fail"]))
    fac = _judge_args()["facts"]
    r = judge_mini(**_judge_args(core_local="00000000"))
    check(not r["ok"] and not r["core_ok"], "judge: another core fails the pipeline")
    fails({"core_local": "00000000"}, "core of the card", "the local core is not the card's")
    fails({"facts": dict(fac, core="00000000"), "core_local": "00000000"}, "core of the card", "a card on another core")
    fails({"fps": {"asked": "other", "ctrl": "fpc", "ref": "fpr"}}, "not the one of the padded champion plus the asked patch", "a wrong asked fingerprint")
    fails({"fps": {"asked": "fpn", "ctrl": "other", "ref": "fpr"}}, "control is not the champion of today", "a control that is not today's champion")
    fails({"fps": {"asked": "fpn", "ctrl": "fpc", "ref": "other"}}, "reference card is not the one the plan names", "a reference that is not the planned one")
    fails({"facts": dict(fac, fp="fpc"), "fps": {"asked": "fpc", "ctrl": "fpc", "ref": "fpr"}}, "control's input fingerprint", "a card with the control's fingerprint")
    fails({"facts": dict(fac, fp="fpr"), "fps": {"asked": "fpr", "ctrl": "fpc", "ref": "fpr"}}, "reference's input fingerprint", "a card with the reference's fingerprint")
    for k, label in (("tick_count", "tick count"), ("tick_sha", "tick-cache sha256"), ("pad", "spread pad"), ("flags", "worker flags"), ("window", "window")):
        v = {"tick_count": 5, "tick_sha": "z", "pad": 0.1, "flags": ["--g"], "window": ["a", "b"]}[k]
        fails({"facts": dict(fac, **{k: v})}, label, "a different " + label)
    fails({"facts": dict(fac, digests=_judge_args()["ctrl"]["digests"])}, "the step path did not fire", "a step patch whose cycles are the champion's")
    r = judge_mini(**_judge_args(facts=dict(fac, digests=fac["digests"][:-1], n_cycles=5)))
    check(r["ok"] and not r["pred_ok"] and any("PREDICTED IDENTICAL" in m and "1 positions differ" in m for m in r["miss"]) and not r["fail"], "judge: a predicted identity that fails is a MISS of the prediction, the pipeline still passes (%s)" % r["miss"])
    r = judge_mini(**_judge_args(reach_identical=False))
    check(r["ok"] and not r["pred_ok"] and any("PREDICTED DIFFERENT" in m for m in r["miss"]), "judge: a predicted difference that does not happen is a MISS, the pipeline still passes")
    check(judge_mini(**_judge_args(reach_identical=None))["pred_ok"] and judge_mini(**_judge_args(reach_identical=False, facts=dict(fac, digests=fac["digests"][:-1], n_cycles=5)))["pred_ok"], "judge: an unknown reach asks nothing, a predicted difference accepts one")
    fails({"facts": dict(fac, stopped_out=True)}, "stopped out", "a stopped-out card")
    fails({"facts": dict(fac, total_s=150.1)}, "total_seconds", "wall time over 1.5 x the reference")
    check(judge_mini(**_judge_args(facts=dict(fac, total_s=150.0, peak_mb=1250.0)))["ok"], "judge: exactly 1.5 x and 1.25 x are inside the bars")
    fails({"facts": dict(fac, total_s=None)}, "total_seconds", "no wall time")
    fails({"facts": dict(fac, peak_mb=1250.1)}, "peak memory", "memory over 1.25 x the reference")
    fails({"facts": dict(fac, peak_mb=None)}, "peak memory", "no peak memory")
    fails({"facts": dict(fac, n_cycles=0, digests=[])}, "no card with cycles", "a card without cycles")
    # mdp judge: the reference is the champion; the step patch rule does not apply
    champ = card_facts(_card("X", "fpc", _ref_cycles()))
    mdp = card_facts(_card("X", "fpm", _ref_cycles(), total_s=100.0, peak=1000.0))
    jm = judge_mini("X", "mdp", {"mult_stop_base_buy": 8}, {"mult_stop_base_buy": 5}, mdp, champ, champ, {"asked": "fpm", "ctrl": "fpc", "ref": "fpc"}, EXPECT_CORE, True)
    check(jm["ok"] and not any("st160 reference" in ln for ln in jm["lines"]), "judge: an mdp card identical to the champion passes when predicted identical")
    jm = judge_mini("X", "mdp", {"mult_stop_base_buy": 8}, {"mult_stop_base_buy": 5}, mdp, champ, champ, {"asked": "fpm", "ctrl": "fpc", "ref": "fpc"}, EXPECT_CORE, False)
    check(jm["ok"] and not jm["pred_ok"] and any("PREDICTED DIFFERENT" in f for f in jm["miss"]), "judge: an mdp card identical to the champion misses when a difference was predicted")
    check(pick_mini({"legs": {}}) is None, "pick_mini: an empty plan has no card")
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp, keep=("GBPCAD", "NZDCHF"))
        p = w.plan(identity=("EURCAD",))
        pk = pick_mini(p)
        check(pk[0] == "GBPCAD" and pk[1] == "st160mdp" and pk[2] == p["legs"]["GBPCAD"]["arms"]["st160mdp"], "pick_mini: the first leg's st160mdp (both patches), never an identity card")
        pm = w.plan()
        for sym in S1.PAIRS:
            pm["legs"][sym]["arms"].pop("st160mdp", None)
        check(pick_mini(pm)[1] == "mdp" and pick_mini(pm)[0] == "GBPCAD", "pick_mini: falls back to the first arm of the first leg")
        pw = write_plan(p, os.path.join(tmp, "plan.json"))
        w.mets = {("new", "GBPCAD", "st160mdp"): _m("GBPCAD", digests=["a"]), ("control", "GBPCAD", "champion"): _m("GBPCAD"), ("control", "GBPCAD", "st160"): _m("GBPCAD")}
        env = w.env(plan_path=pw)
        check(cmd_mini(True, 6.0, env) == 0 and not w.dispatched and any("ONE card, GBPCAD st160mdp" in x for x in w.log), "mini --dry: names the card, dispatches nothing")
        rc = cmd_mini(False, 6.0, env)
        text = io.open(env.mini_report, encoding="utf-8").read()
        lines = text.split("\n")
        check(rc == 0 and len(w.dispatched) == 1 and w.dispatched[0][1] == ["st160mdp"], "mini: ONE card is dispatched (%s)" % [d[:2] for d in w.dispatched])
        check(lines[1].startswith(PROV + ": written ") and MINI_PRED in text and "M1 GBPCAD st160mdp: PIPELINE PASS; PREDICTION OF THE REACH ANALYSIS HIT" in text and "MemAvailable at the start: 190.0 GB" in text and "SUMMARY: pipeline PASS, reach prediction HIT" in text, "mini: report with provenance line, prediction, PASS and the memory reading")
        check("0 positions differ" in text and "from the st160 reference 0" in text and "tree digest abcdef123456" in text and "this card (st160mdp)" in text and "the st160 reference" in text, "mini: report names the identity with the reference, the code digest and the numbers")
        check(json.load(io.open(env.state_path, encoding="utf-8"))["mem"] == {"M1": 190.0}, "mini: the memory reading is kept in the state file")
        w.dispatched.clear()
        w.log.clear()
        w.farm.calls = 0
        rc2 = cmd_mini(False, 6.0, env)
        text2 = io.open(env.mini_report, encoding="utf-8").read()
        check(rc2 == 0 and not w.dispatched and w.farm.calls == 0 and any("already written" in x for x in w.log) and "MemAvailable at the start: 190.0 GB" in text2, "mini: a second call does not start the card again and keeps the first memory reading")
        # the depth part fires although predicted not to -> FAIL and exit 2
        w2 = _World(tmp, keep=("NZDCHF",))
        w2.differ = True
        pw2 = write_plan(w2.plan(), os.path.join(tmp, "plan2.json"))
        w2.mets = dict(w.mets)
        e2 = w2.env(plan_path=pw2, state_path=os.path.join(tmp, "s2.json"), mini_report=os.path.join(tmp, "m2.txt"))
        rc3 = cmd_mini(False, 6.0, e2)
        t3 = io.open(e2.mini_report, encoding="utf-8").read()
        check(rc3 == 0 and "MISS: PREDICTED IDENTICAL" in t3 and "M1 NZDCHF st160mdp: PIPELINE PASS; PREDICTION OF THE REACH ANALYSIS MISS" in t3 and "SUMMARY: pipeline PASS, reach prediction MISS" in t3 and "FAIL:" not in t3, "mini: cycles that differ from a predicted identity are a MISS named by number, the pipeline passes, exit 0")
        w4 = _World(tmp, keep=("NZDCHF",), memory=(10.0,))
        pw4 = write_plan(w4.plan(), os.path.join(tmp, "plan4.json"))
        check(cmd_mini(False, 0.0, w4.env(plan_path=pw4, state_path=os.path.join(tmp, "s4.json"))) == 3 and not w4.dispatched, "mini: no memory -> exit 3, nothing dispatched")
        w4.code_rc = 1
        w4.farm = _Farm((190.0,))
        check(cmd_mini(False, 0.0, w4.env(plan_path=pw4, state_path=os.path.join(tmp, "s4.json"), farm=w4.farm)) == 4 and not w4.dispatched, "mini: a failing check-code -> exit 4")
        w4.code_rc = 0
        w4.fail_keys = {"st160mdp"}
        check(cmd_mini(False, 0.0, w4.env(plan_path=pw4, state_path=os.path.join(tmp, "s4.json"), farm=w4.farm)) == 2 and any("the mini card FAILED" in x for x in w4.log), "mini: a failed job -> exit 2")
        w5 = _World(tmp, keep=("NZDCHF",))
        w5.invalid.add("NZDCHF")
        pw5 = write_plan(build_plan(lambda s: dict(w5.cfgs[s]), w5.pad, lambda s, c: [], _toy_lots, ()), os.path.join(tmp, "plan5.json"))
        check(cmd_mini(False, 0.0, w5.env(plan_path=pw5)) == 2 and any("PROBLEM" in x for x in w5.log), "mini: a lint problem -> exit 2")
        w6 = _World(tmp, keep=("NZDCHF",))
        w6.cards["CTRL/NZDCHF/st160.json"]["payload"]["cycles"].append(_cyc(-1, 9, 7))
        pw7 = write_plan(w6.plan(), os.path.join(tmp, "plan7.json"))
        e7 = w6.env(plan_path=pw7, state_path=os.path.join(tmp, "s7.json"), mini_report=os.path.join(tmp, "m7.txt"))
        rc7 = cmd_mini(False, 6.0, e7)
        t7 = io.open(e7.mini_report, encoding="utf-8").read()
        check(rc7 == 0 and "MISS: PREDICTED DIFFERENT" in t7, "mini: the reach is read from the st160 reference, not from the champion")
        w8 = _World(tmp, keep=("NZDCHF",))
        w8.stopped = True
        pw8 = write_plan(w8.plan(), os.path.join(tmp, "plan8.json"))
        e8 = w8.env(plan_path=pw8, state_path=os.path.join(tmp, "s8.json"), mini_report=os.path.join(tmp, "m8.txt"))
        rc8 = cmd_mini(False, 6.0, e8)
        t8 = io.open(e8.mini_report, encoding="utf-8").read()
        check(rc8 == 2 and "PIPELINE FAIL" in t8 and "FAIL: the card was stopped out" in t8 and "SUMMARY: pipeline FAIL" in t8, "mini: a pipeline failure (a stopped-out card) is exit 2")
        empty = _World(tmp, keep=())
        pw6 = write_plan(empty.plan(), os.path.join(tmp, "plan6.json"))
        check(cmd_mini(False, 0.0, empty.env(plan_path=pw6)) == 2 and any("no card to run" in x for x in empty.log), "mini: an empty plan -> exit 2")


def _t_money(check, near):
    import datetime as dt
    import t508_floor_levers as T8
    a, b = T8._ep(WINDOW[0]), T8._ep(WINDOW[1])

    def iso(e):
        return dt.datetime.utcfromtimestamp(e).strftime("%Y-%m-%dT%H:%M:%S")
    hours = [a + 3600 * i for i in range(48)] + [b - 3600]

    def side(fl, mg):
        return {"hour_epoch": hours, "floating_close": [fl * (i % 5) for i in range(len(hours))], "floating_min": [0.0] * len(hours), "margin_close": [mg + (10.0 if i == 3 else 0.0) for i in range(len(hours))]}
    cyc = [{"direction": 1, "levels": 3, "open_time": iso(a + 100), "close_time": iso(a + 7200), "closed": True, "profit": 10.0, "lifetime_hours": 2.0},
           {"direction": -1, "levels": 5, "open_time": iso(a + 200), "close_time": iso(a + 9 * 3600), "closed": True, "profit": -4.0, "lifetime_hours": 9.0},
           {"direction": 1, "levels": 2, "open_time": iso(a + 30000), "close_time": None, "closed": False, "profit": None, "lifetime_hours": 24 * 400.0},
           {"direction": 1, "levels": 1, "open_time": iso(a + 28 * 86400), "close_time": iso(a + 31 * 86400 + 3600), "closed": True, "profit": 5.0, "lifetime_hours": 75.0},
           {"direction": -1, "levels": 1, "open_time": iso(b - 86400), "close_time": iso(b + 36000), "closed": True, "profit": 99.0, "lifetime_hours": 34.0},
           {"direction": 1, "levels": 1, "open_time": iso(a + 10), "close_time": iso(a + 3600), "closed": False, "profit": 3.0, "lifetime_hours": 1.0}]
    card = _card("NZDCHF", "fp1", cyc, total_s=12.0, peak=345.0)
    card["payload"]["hourly_curves"] = {"long": side(-1.0, 7.0), "short": side(-2.0, 3.0)}
    m = metrics_of_card(card, "p.json", dict(_TOY), "NZDCHF")
    check(near(m["income"], 2.0) and near(m["closed"], 11.0) and near(m["endmark"], -9.0) and m["trades"] == 3 and near(m["worst"], 12.0), "metrics: income 2 = closed 11 + end mark -9, 3 trades (a cycle closed after the window and an open one are not counted), worst hour 12 (%s)" % {k: m[k] for k in ("income", "closed", "endmark", "trades", "worst")})
    check(m["floor"] > 0 and near(m["yearly"], (m["income"] / (b - a) * T8._YEAR) / m["floor"]), "metrics: yearly = income per year over the floor")
    check(near(m["peak_margin"], 30.0) and m["n365"] == 1 and near(m["stuck"], 220.0) and m["n_cyc"] == 6 and m["half"] == {"2022H1": 6.0, "2022H2": 5.0}, "metrics: peak margin 30, one basket of 365 days, 220 stuck days, closed profit by half-year of the CLOSE inside the window (%s)" % m["half"])
    check(m["tape_ok"] is True and m["core"] == EXPECT_CORE and m["stopped_out"] is False and m["total_s"] == 12.0 and m["peak_mb"] == 345.0 and m["levels"] == {"buy": 3, "sell": 5} and len(m["digests"]) == 6 and m["fp"] == "fp1", "metrics: the card facts ride along")

    def card_with_last(last):
        hs = [a + 3600 * i for i in range(48)] + [last]
        c = _card("NZDCHF", "fp1", cyc, total_s=12.0, peak=345.0)
        c["payload"]["hourly_curves"] = dict((k, {"hour_epoch": hs, "floating_close": [fl * (i % 5) for i in range(len(hs))], "floating_min": [0.0] * len(hs), "margin_close": [mg] * len(hs)})
                                             for k, fl, mg in (("long", -1.0, 7.0), ("short", -2.0, 3.0)))
        return c
    check(metrics_of_card(card_with_last(b - 10 * 86400), "p.json", dict(_TOY), "NZDCHF")["tape_ok"] is True, "metrics: a tape that ends 10 days early is fine")
    check(metrics_of_card(card_with_last(b - 20 * 86400), "p.json", dict(_TOY), "NZDCHF")["tape_ok"] is False, "metrics: a tape that ends 20 days early is flagged")
    check(metrics_of_card(card_with_last(a + 47 * 3600 + 3600), "p.json", dict(_TOY), "NZDCHF")["tape_ok"] is False, "metrics: a tape that ends 4 years early is flagged")
    import t514_lever_tournament as K
    real_cm = K.cell_metric
    K.cell_metric = lambda doc, a_, b_: dict(real_cm(doc, a_, b_), income=real_cm(doc, a_, b_)["income"] + 1.0)
    try:
        metrics_of_card(card, "p.json", dict(_TOY), "NZDCHF")
        check(False, "metrics: a disagreement between cell_metric and measure is refused")
    except ValueError:
        check(True, "")
    finally:
        K.cell_metric = real_cm
    check(metrics_of_card(_card("X", "f", []), "p.json", dict(_TOY), "X") is None, "metrics: a card without curves has no metrics")
    f = card_facts(_card("X", "f", _ref_cycles(), stopped=True, flags=("--a", "--b")))
    check(f["stopped_out"] is True and f["flags"] == ["--a", "--b"] and f["n_cycles"] == 6 and f["levels"] == {"buy": 4, "sell": 2} and f["core"] == EXPECT_CORE and f["window"] == list(WINDOW), "card_facts")
    check(card_facts(None)["n_cycles"] == 0 and card_facts({})["levels"] is None, "card_facts: nothing -> zeros")
    check(fp_state({"input_fp": "a"}, "a") == "match" and fp_state({"input_fp": "a"}, "b") == "mismatch" and fp_state({}, "b") == "unknown", "fp_state: match / mismatch / unknown")
    check(card_file(os.path.join(os.path.dirname(os.path.abspath(__file__)), "no_such_catalog"), "X", "y") is None, "card_file: a missing card is None")


def _units_for(w, mets_over=None, keep=("NZDCHF",), ref_y=None):
    """The plan of a world and its units: champion at yearly 1.0 / income 1000 / floor 500 everywhere, st160 at the yearlies given, the NZDCHF arms from mets_over."""
    plan = w.plan()
    mets = {}
    ref_y = ref_y or dict((s, 0.8) for s in S1.PAIRS)
    for i, s in enumerate(S1.PAIRS):
        mets[(s, CTRL)] = _m(s, digests=["a", "b", "c"])
        mets[(s, REF)] = _m(s, yearly=ref_y[s], income=900.0, closed=950.0, floor=450.0, trades=80, digests=["a", "x", "c"], peak_margin=40.0 + 5.0 * i)
    mets.update(mets_over or {})
    return plan, assemble_units(plan, mets), mets


def _t_score(check, near):
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        w = _World(tmp, keep=("NZDCHF",))
        mdp = _m("NZDCHF", income=1049.0, floor=520.0, digests=["a", "b", "c"])
        s160 = _m("NZDCHF", yearly=0.7, income=800.0, floor=400.0, digests=["a", "x", "c"], peak_margin=40.0)
        plan, units, mets = _units_for(w, {("NZDCHF", "mdp"): mdp, ("NZDCHF", "st160mdp"): s160})
        check([units["AUDCAD"]["mdp"]["status"], units["NZDCHF"]["mdp"]["status"], units["NZDCHF"][CTRL]["status"], units["NZDCHF"][REF]["status"]] == ["standin", "run", "control", "ref"], "assemble_units: statuses")
        check(units["AUDCAD"]["mdp"]["m"] is units["AUDCAD"][CTRL]["m"] and units["AUDCAD"]["st160mdp"]["m"] is units["AUDCAD"][REF]["m"], "assemble_units: a stand-in IS its reference (mdp := champion, st160mdp := st160)")
        pm = dict(mets)
        pm.pop(("NZDCHF", "mdp"), None)
        pm.pop(("USDJPY", REF), None)
        pm.pop(("USDCAD", CTRL), None)
        u2 = assemble_units(plan, pm)
        check(u2["NZDCHF"]["mdp"]["status"] == "missing" and u2["NZDCHF"]["mdp"]["m"] is None and u2["USDJPY"]["st160mdp"]["m"] is None and u2["USDCAD"][CTRL]["status"] == "missing" and u2["USDJPY"][REF]["status"] == "missing", "assemble_units: a planned arm without a card is MISSING, a stand-in whose reference is missing has no number")
        it = item33(units)
        check(it["hit"] is True and not it.get("split") and "income deviation +0.0070" in it["value"] and "over 7 legs" in it["value"], "(33) baseline: HIT, deviation +0.7 percent (%s)" % it["value"])
        check(any("reading A" in x and "stand-ins AUDCAD,EURCAD,GBPCAD,GBPCHF,USDCAD,USDJPY" in x for x in it["alts"]) and any("reading B" in x and "legs NZDCHF" in x and "-> HIT" in x for x in it["alts"]), "(33): both readings are printed")
        check(any("carried by: 6 of 7 legs enter reading A as the champion itself" in x and "only NZDCHF can move the sum" in x for x in it["alts"]), "(33): the carrying leg is named")
        nb = item33(assemble_units(plan, dict((k, v) for k, v in mets.items() if k[1] not in ("mdp", "st160mdp"))))
        check(any("no leg with a card of the lever can move the sum yet" in x for x in nb["alts"]) and nb.get("incomplete_legs") == ["NZDCHF"], "(33): before the lever has a card nothing can move the sum")
        check(any(x.startswith("leave-one-leg-out") and "bar met in 7 of 7" in x and "AUDCAD*" in x and "NZDCHF " in x for x in it["alts"]), "(33): leave-one-leg-out with stand-ins marked")
        mu = {}
        for i, s in enumerate(S1.PAIRS):
            mu[s] = {CTRL: {"m": _m(s, floor=100.0), "status": "control", "identity": False}, "mdp": {"m": _m(s, floor=100.0 * [1.0, 1.0, 1.0, 1.05, 1.06, 1.06, 1.06][i]), "status": "run", "identity": False}}
        im = item33(mu)
        check(im["hit"] is True and not im.get("split") and any("bar met in 4 of 7 leave-outs; FAILS without AUDCAD, EURCAD, GBPCAD" in x for x in im["alts"]), "(33): leave-one-leg-out names the legs whose removal breaks the bar (%s)" % [x for x in im["alts"] if x.startswith("leave")])

        def it33(inc, fl=500.0):
            ps, un, _ = _units_for(w, {("NZDCHF", "mdp"): _m("NZDCHF", income=inc, floor=fl)})
            return item33(un)
        check(it33(650.0)["hit"] is True, "(33): a deviation of exactly -5.0 percent is inside the bar")
        check(it33(643.0)["hit"] is False, "(33): -5.1 percent is outside the bar (reading A)")
        x = it33(700.0)
        check(x["hit"] is True and x.get("split") and any(a.startswith("SPLIT: reading A says HIT, reading B says MISS") for a in x["alts"]), "(33): reading A HIT and reading B MISS is a SPLIT, both printed")
        check(word_of(x) == "SPLIT" and word_of({"incomplete": True, "split": True, "hit": True}) == "INCOMPLETE" and word_of({"hit": None}) == "NOT SCORABLE" and word_of({"hit": False}) == "MISS", "word_of: SPLIT, INCOMPLETE first, NOT SCORABLE, MISS")
        # floor bar, reading_33 on hand-made units
        def manual(ratios, inc=1000.0):
            un = {}
            for i, s in enumerate(S1.PAIRS):
                un[s] = {CTRL: {"m": _m(s, floor=100.0, income=inc), "status": "control"}, "mdp": {"m": _m(s, floor=100.0 * ratios[i], income=inc), "status": "run", "identity": False}}
            return un
        rd = reading_33(list(S1.PAIRS), manual([1.06, 1.06, 1.06, 1.06, 1.0, 1.0, 1.0]))
        check(rd["median"] == 1.06 and rd["ok_floor"] is False and rd["hit"] is False and rd["ok_inc"] is True, "reading_33: a median floor ratio of 1.06 misses the bar")
        rd = reading_33(list(S1.PAIRS), manual([1.05, 1.05, 1.05, 1.05, 1.0, 1.0, 1.0]))
        check(rd["median"] == 1.05 and rd["ok_floor"] is True and rd["hit"] is True, "reading_33: a median floor ratio of exactly 1.05 meets the bar")
        rd2 = reading_33(list(S1.PAIRS), {s: {CTRL: {"m": _m(s, income=1000.0)}, "mdp": {"m": _m(s, income=1051.0)}} for s in S1.PAIRS})
        check(rd2["ok_inc"] is False and rd2["dev"] > 0.0509, "reading_33: +5.1 percent income misses the bar")
        check(reading_33(["AUDCAD"], {"AUDCAD": {CTRL: {"m": _m("AUDCAD", income=-5.0)}, "mdp": {"m": _m("AUDCAD", income=-5.0)}}})["dev"] is None, "reading_33: a champion income that is not positive gives no deviation")
        check(stat_33(units, []) is None, "stat_33: no legs")
        check(item33(assemble_units(plan, {}))["hit"] is None, "(33): no card at all is NOT SCORABLE")
        # item 34
        ry = dict((s, 0.8) for s in S1.PAIRS)
        ry["AUDCAD"], ry["EURCAD"] = 1.0, 1.2
        p34, un34, _ = _units_for(w, {("NZDCHF", "st160mdp"): _m("NZDCHF", yearly=0.8)}, ref_y=ry)
        it = item34(un34)
        check(it["hit"] is True and "loses 5 of 7 legs" in it["value"] and any("0/5" in x or "won/lost/tied" in x and "1/5/1" in x for x in it["alts"]), "(34): 5 losses of 7 is a HIT (%s)" % it["value"])
        check(any("AUDCAD* tie" in x and "EURCAD* win" in x for x in it["alts"]), "(34): a tie and a win are not losses; stand-ins are marked *")
        check(any("AUDCAD* 0.833" in x and "GBPCAD* 0.667" in x for x in it["alts"]), "(34): the leave-out share is over the remaining legs (%s)" % [x for x in it["alts"] if x.startswith("leave")])
        check(any("reading B (legs where the arm really ran): 1 of 1 legs lost: NZDCHF loss" in x for x in it["alts"]), "(34): reading B is the legs where the arm really ran")
        mn = dict(mets)
        mn[("AUDCAD", REF)] = _m("AUDCAD", yearly=None)
        i34n = item34(assemble_units(plan, mn))
        check("of 6 legs" in i34n["value"] and "AUDCAD" in i34n["incomplete_legs"], "(34): a leg without a yearly ratio is not counted (%s)" % i34n["value"])
        check(any(x.startswith("leave-one-leg-out loss share") and "FAILS without" in x for x in it["alts"]), "(34): 5 of 7 is fragile: it fails without any losing leg")
        ry["GBPCAD"] = 1.0
        p34, un34, _ = _units_for(w, {("NZDCHF", "st160mdp"): _m("NZDCHF", yearly=0.8)}, ref_y=ry)
        it = item34(un34)
        check(it["hit"] is False and "loses 4 of 7 legs" in it["value"], "(34): 4 losses of 7 is a MISS")
        p34, un34, _ = _units_for(w, {("NZDCHF", "st160mdp"): _m("NZDCHF", yearly=1.2)}, ref_y=dict((s, 0.8) for s in S1.PAIRS))
        it = item34(un34)
        check(it["hit"] is True and "loses 6 of 7 legs" in it["value"], "(34): the run leg wins, six stand-ins lose: HIT")
        p34, un34, _ = _units_for(w, {("NZDCHF", "st160mdp"): _m("NZDCHF", yearly=0.99)}, ref_y=dict((s, 0.8) for s in S1.PAIRS))
        check(any("NZDCHF tie" in x for x in item34(un34)["alts"]), "(34): 0.99 against 1.0 is inside the tie band")
        mm = dict(mets)
        mm.pop(("NZDCHF", "st160mdp"), None)
        mm.pop(("AUDCAD", REF), None)
        ui = assemble_units(plan, mm)
        it = mark_incomplete(score_all(ui), ui)
        check(it[1]["incomplete"] and word_of(it[1]) == "INCOMPLETE" and it[1]["hit"] is True and any("INCOMPLETE: no number for legs AUDCAD,NZDCHF" in x for x in it[1]["alts"]), "(34): missing cards -> INCOMPLETE, the reading so far (5 losses of 5 legs) is kept (%s)" % it[1]["value"])
        mm2 = dict(mets)
        for s in ("AUDCAD", "EURCAD", "GBPCAD"):
            mm2[(s, REF)] = _m(s, yearly=1.0)
        mm2.pop(("NZDCHF", "st160mdp"), None)
        ui2 = assemble_units(plan, mm2)
        it2 = item34(ui2)
        check(it2["hit"] is None, "(34): fewer than 5 losses with legs missing cannot be called a MISS")
        check(item34(assemble_units(plan, {}))["hit"] is None, "(34): no card at all is NOT SCORABLE")
        # decision rules
        d = decision_lines([{"id": 33, "hit": True, "alts": []}, {"id": 34, "hit": True, "alts": []}], "HIT")
        check("APPLIES" in d[0] and "nothing here changes a live bot" in d[1], "decision: (33) HIT and S1f (20) HIT applies")
        check("PENDING (docs/reports/T613_variants_score.txt holds no item (20) yet)" in decision_lines([{"id": 33, "hit": True, "alts": []}], None)[0], "decision: S1f not scored yet")
        check("S1f item (20) is MISS" in decision_lines([{"id": 33, "hit": True, "alts": []}], "MISS")[0], "decision: S1f MISS")
        check("does not apply (33 fails)" in decision_lines([{"id": 33, "hit": False, "alts": []}], "HIT")[0], "decision: (33) MISS")
        check("PENDING (item 33 is INCOMPLETE)" in decision_lines([{"id": 33, "hit": True, "incomplete": True, "alts": []}], "HIT")[0] and "PENDING (item 33 is SPLIT)" in decision_lines([{"id": 33, "hit": True, "split": True, "alts": []}], "HIT")[0], "decision: INCOMPLETE and SPLIT are pending")
        p = os.path.join(tmp, "s1f.txt")
        io.open(p, "w", encoding="utf-8").write("(19) HIT: x\n(20) MISS: S1f mdp\n(21) HIT: y\n")
        check(s1f_word(p) == "MISS" and s1f_word(os.path.join(tmp, "none.txt")) is None, "s1f_word: reads item (20), None when the report is absent")
        io.open(p, "w", encoding="utf-8").write("(20) NOT SCORABLE: s\n")
        check(s1f_word(p) == "NOT SCORABLE", "s1f_word: NOT SCORABLE")
        # loo and pairs
        rows = loo(["A", "B", "C"], lambda rest: len(rest), lambda v: v >= 2)
        check(rows == [("A", 2, True), ("B", 2, True), ("C", 2, True)] and loo(["A"], lambda rest: 1, lambda v: True) == [("A", None, None)], "loo: each leg left out in turn")
        lt = loo_text("x", [("A", 1.0, True), ("B", 2.0, False)], lambda v: "%.1f" % v, {"B"})
        check("A 1.0" in lt and "B* 2.0" in lt and "bar met in 1 of 2" in lt and "FAILS without B" in lt, "loo_text (%s)" % lt)
        pv = pair_vs_control(_m("X", income=900.0, closed=1000.0, floor=400.0, yearly=1.2, trades=50, peak_margin=60.0, worst=150.0), _m("X", income=1000.0, closed=950.0, floor=500.0, yearly=1.0, trades=100, peak_margin=50.0, worst=300.0))
        check(pv["verdict"] == "win" and near(pv["d_closed"], 50.0) and near(pv["d_end"], -150.0) and near(pv["d_income"], -100.0) and near(pv["floor_ratio"], 0.8) and near(pv["trades_ratio"], 0.5) and near(pv["margin_ratio"], 1.2) and near(pv["worst_ratio"], 0.5), "pair_vs_control: decomposition and ratios (%s)" % pv)
        check(pair_vs_control(_m("X", floor=100.0), _m("X", floor=0.0, trades=0, peak_margin=0.0, worst=0.0))["floor_ratio"] is None, "pair_vs_control: a zero floor gives no ratio")
        # tables
        t1 = table_levels(units)
        check(t1[0].startswith("TABLE 1") and "trades" in t1[1] and "stop-out" in t1[1] and len([x for x in t1 if x.strip().startswith("NZDCHF")]) == 4, "table 1: header with trades and the stop-out flag, 4 arms for a leg")
        check(any("AUDCAD  mdp       stand-in" in x for x in t1) and any("NZDCHF  mdp       run" in x for x in t1), "table 1: stand-in and run sources")
        tu = dict(units)
        tu["USDJPY"] = dict(units["USDJPY"])
        tu["USDJPY"][REF] = {"m": _m("USDJPY", stopped_out=True), "status": "ref", "identity": False}
        tu["USDCAD"] = dict(units["USDCAD"])
        tu["USDCAD"][REF] = {"m": _m("USDCAD", tape_ok=False), "status": "ref", "identity": False}
        t1b = table_levels(tu)
        check(any(x.split()[:2] == ["USDJPY", "st160"] and x.split()[-1] == "STOPPED" for x in t1b) and any(x.split()[:2] == ["USDCAD", "st160"] and x.split()[-1] == "TRUNCATED?" for x in t1b), "table 1: the stop-out flag and a truncated tape are shown")
        check(any(x.split()[:2] == ["NZDCHF", "champion"] and x.split()[4] == "-" for x in t1), "table 1: the control row has no verdict against itself")
        t2 = table_paired(units)
        check(any(x.startswith("  POOLED  st160") for x in t2) and any(x.startswith("  POOLED  mdp") for x in t2) and "floor" in t2[1] and "trades" in t2[1], "table 2: pooled rows per arm with floor and trades")
        pooled_st = [x for x in t2 if x.startswith("  POOLED  st160 ")][0]
        check(pooled_st.split() == ["POOLED", "st160", "7", "legs", "0/7/0", "-350", "-350", "-700", "0.900", "0.800"], "table 2: the pooled st160 row (%s)" % pooled_st)
        t3 = table_margin(units)
        check(t3[0].startswith("TABLE 3: MARGIN USE") and "peak margin" in t3[1] and any("st160 over 7 legs" in x and "median peak-margin ratio 1.100" in x and "median worst-hour ratio 1.000" in x for x in t3), "table 3: margin ratios (%s)" % t3[-2:])
        sg = segments(units)
        check(any("NZDCHF st160: d closed" in x for x in sg), "segments: the st160 card differs from the champion")
        hu = dict(units)
        hu["NZDCHF"] = dict(units["NZDCHF"])
        hu["NZDCHF"]["st160"] = {"m": _m("NZDCHF", half={"2022H1": -100.0, "2022H2": 300.0, "2023H1": -50.0, "2023H2": 10.0, "2024H1": 20.0}, digests=["z"]), "status": "ref", "identity": False}
        hu["NZDCHF"][CTRL] = {"m": _m("NZDCHF", half={"2022H1": 0.0, "2022H2": 0.0, "2023H1": 0.0, "2023H2": 0.0, "2024H1": 0.0}, digests=["a"]), "status": "control", "identity": False}
        sg = [x for x in segments(hu) if x.startswith("  NZDCHF st160")][0]
        check("d closed 180" in sg and "tape-start half-year 2022H1 share 21%" in sg and "top blocks 2022H2 300, 2022H1 -100, 2023H1 -50 carry 94%" in sg and "(5 half-years)" in sg, "segments: arithmetic of the shares (%s)" % sg)
        check(not any(x.startswith("  AUDCAD mdp") or x.startswith("  AUDCAD st160mdp") for x in segments(units)), "segments: a stand-in is not decomposed")
        zu = dict(units)
        zu["NZDCHF"] = dict(units["NZDCHF"])
        zu["NZDCHF"][REF] = {"m": _m("NZDCHF", half={"2022H2": 1000.0}, digests=["z"]), "status": "ref", "identity": False}
        check(any("NZDCHF st160: closed profit equal in every half-year" in x for x in segments(zu)), "segments: equal closed profit in every half-year is said, not divided by")
        same = dict(hu)
        same["NZDCHF"] = dict(hu["NZDCHF"])
        same["NZDCHF"]["st160mdp"] = {"m": _m("NZDCHF", digests=["a"]), "status": "run", "identity": False}
        check(any("NZDCHF st160mdp: identical to the champion in every cycle: nothing to decompose" in x for x in segments(same)), "segments: an arm identical to the champion is said so")
        # status block and caveats
        sb = status_block(plan, units)
        check(sb[0].startswith("STATUS") and any(x.startswith("  AUDCAD") and "mdp stand-in; st160mdp stand-in [stand-in because: the lot ladder stays the champion" in x for x in sb) and sum(x.count("lot ladder stays") for x in sb) == 6, "status block: one reason per leg (%s)" % sb[1][:140])
        check(any(x.startswith("  NZDCHF") and "mdp run: 0 positions differ from champion" in x and "st160mdp run: 0 positions differ from st160, 1 from the champion" in x for x in sb), "status block: run arms say how many positions differ from their reference")
        wi = _World(tmp, keep=("NZDCHF",))
        pi = wi.plan(identity=("EURCAD",))
        mi = dict(mets)
        mi[("EURCAD", "mdp")] = _m("EURCAD", digests=["q"])
        ui = assemble_units(pi, mi)
        sbi = status_block(pi, ui)
        check(any(x.startswith("  EURCAD") and "mdp IDENTITY RUN" in x and "STAND-IN PREMISE FALSIFIED" in x for x in sbi), "status block: an identity card that differs falsifies the premise")
        mi[("EURCAD", "mdp")] = _m("EURCAD", digests=["a", "b", "c"])
        sbi = status_block(pi, assemble_units(pi, mi))
        mj = dict(mi)
        mj[("EURCAD", "mdp")] = _m("EURCAD", income=2000.0, digests=["a", "b", "c"])
        uj = assemble_units(pi, mj)
        ij = item33(uj)
        check(any(x.startswith("reading B") and "legs NZDCHF;" in x for x in ij["alts"]), "(33): an identity card is not a reading-B leg (%s)" % [x[:90] for x in ij["alts"] if x.startswith("reading B")])
        check(any(x.startswith("  mdp over 1 legs") for x in table_margin(uj)), "table 3: identity cards do not enter the margin median")
        mq = dict(mi)
        mq.pop(("EURCAD", "mdp"), None)
        check(assemble_units(pi, mq)["EURCAD"]["mdp"]["status"] == "missing", "assemble_units: an identity card not yet run is MISSING, not a stand-in")
        check(any(x.startswith("  EURCAD") and "mdp IDENTITY RUN: 0 positions differ from champion" in x and "FALSIFIED" not in x for x in sbi), "status block: an identity card that matches verifies the premise")
        cv = caveat_lines(units)
        check(any("DEBT (owner T-616" in x and "12 of 14 arm cells" in x and "APPROXIMATE" in x for x in cv) and any(x.startswith("  " + BORDER) for x in cv), "caveats: a typed DEBT with an owner and a typed corpus limit (%s)" % cv[1][:80])
        full = dict(mets)
        for s_ in S1.PAIRS:
            full[(s_, "mdp")] = _m(s_)
            full[(s_, "st160mdp")] = _m(s_)
        check("no DEBT of stand-ins" in caveat_lines(assemble_units(plan, full))[1], "caveats: with a card in every cell there is no stand-in debt")
        # the whole report
        items = mark_incomplete(score_all(units), units)
        text = render_score(items, plan, units, {"when": "24.10.2026 12:00", "plan_sha": "abc", "md5": "def", "s1f": None})
        lines = text.split("\n")
        check(lines[1].startswith(PROV + ": written 24.10.2026 12:00") and "T-616 S1k" in lines[0], "report: title and provenance line")
        check(all(ord(ch) < 128 or ch in PROV or ch in BORDER for ch in text), "report: ASCII apart from the two Cyrillic words")
        check("(33) HIT:" in text and "(34) HIT:" in text and "DECISION RULES of predict_1024side applied:" in text and "TABLE 1" in text and "TABLE 2" in text and "TABLE 3" in text and "SEGMENTS" in text and "CAVEATS (typed):" in text, "report: items, decision rules, three tables, segments, caveats")
        # score end to end
        w.mets = {}
        for (s, k), m in mets.items():
            w.mets[("control" if k in (CTRL, REF) else "new", s, k)] = m
        pw = write_plan(plan, os.path.join(tmp, "plan.json"))
        e = w.env(plan_path=pw)
        check(cmd_score(None, e) == 0, "cmd_score runs")
        sc = io.open(e.score_report, encoding="utf-8").read()
        check(sc.split("\n")[1].startswith(PROV + ": written ") and "(33)" in sc and "(34)" in sc and "mdp run: 0 positions differ from champion" in sc and ("plan file logs/t616/plan_ours.json (sha256 %s)" % plan_sha(pw)) in sc, "cmd_score: the report file carries the provenance line and the plan sha")
        wp = os.path.join(tmp, "elsewhere.txt")
        check(cmd_score(wp, e) == 0 and os.path.exists(wp), "cmd_score: --write sends the report elsewhere")
        check(metrics_for(e, "new", "NZDCHF", "mdp") is mdp and metrics_for(e, "new", "AUDCAD", "mdp") is None, "metrics_for uses the hook")


def _t_misc(check, near):
    import io as _io
    import contextlib
    buf = _io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            main(["--help"])
        except SystemExit:
            pass
    h = buf.getvalue()
    check(all(f in h for f in ("--self-test", "--plan", "--write", "--identity-legs", "--mini", "--run", "--legs", "--dry", "--wait-hours", "--progress", "--score")), "main: every command is a flag")
    check(len(rel(os.path.abspath(__file__))) > 0 and script_md5() and len(script_md5()) == 12, "rel and script_md5")
    check(RUN_WAIT_H == 6.0 and MINI_WAIT_H == 6.0, "the default waits for memory are six hours")
    src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
    check(all(ord(ch) < 128 for ch in src), "this script is ASCII")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t616_ours_combo self-test: a process start (ssh / engine) was attempted")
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
    for fn in (_t_helpers, _t_arms_plan, _t_lint, _t_run, _t_mini, _t_money, _t_score, _t_misc):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t616_ours_combo self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t616_ours_combo: OK (%.1f s: the arms and the stage-1 drop rule on a toy ladder, the reach test, the plan and its identity cards, the lint (every problem class), the run (resume by key, memory and code gates, retries, "
          "failures), the judged mini-run (every FAIL branch, the report), the money path on a synthetic card, predictions (33)-(34) at their boundaries with two readings, leave-one-leg-out, the tables, segments and the report)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--write", nargs="?", const="DEFAULT", default=None, metavar="PATH", help="with --plan: store the plan (default logs/t616/plan_ours.json); with --score: the report path")
    ap.add_argument("--identity-legs", default="", help="with --plan: legs whose dropped arms stay in the plan as identity cards (verify the stand-in on the farm)")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--legs", default="", help="with --run: only these legs")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    legs = tuple(s.strip().upper() for s in a.legs.split(",") if s.strip())
    ident = tuple(s.strip().upper() for s in a.identity_legs.split(",") if s.strip())
    if a.plan:
        return cmd_plan(PLAN_FILE if a.write == "DEFAULT" else a.write, ident)
    if a.mini:
        return cmd_mini(a.dry, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.run:
        return cmd_run(legs, RUN_WAIT_H if a.wait_hours is None else a.wait_hours, a.dry)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(None if a.write in (None, "DEFAULT") else a.write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
