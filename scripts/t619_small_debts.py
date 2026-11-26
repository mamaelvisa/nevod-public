#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric through scripts/t613_stage1.py load_unit) and from cycle lists, not from cards, so scripts/verdict_table.py cannot take them; each one is PAIRED (a document against its reference on the SAME window), DECOMPOSED (closed profit and end mark apart as differences, floor apart as a ratio of sums) and carries a trades column
"""T-619: THREE SMALL DEBTS, EACH WITH A PLAN OF ITS OWN: emit, lint, judged mini-run, launcher and scorer.

  s1n_cure   (owner T-616, docs/reports/T616_dropfix_reader_recount.txt section 12e: the statements of S1n that stand BY CONSTRUCTION):
             (A1) the mdp arm of 2 of the 9 parents the corrected drop rule DROPPED (two pairs, early era, adaptive route) against the local f_ parent: predicted identical;
             (A2) the static parent and the static mdp arm of 2 of the 36 static-flat parents (two pairs, early era): predicted identical;
             (A3) the NZDCHF champion static twin on OUR tape (scripts/t556_static_twin.py, CARD profile, schedule off) with the sell stop raised 9 -> 12 (and the whole mdp patch) against its own base twin.
  t594_docs  (owner T-594, docs/reports/T608_reader_recount.txt section 7 item 1): the 71 history documents of the cap family, gF, gH, pause and tpause (logs/t485_hist/t514, written 02.10, per-side driver,
             no core stamp) re-run on the CURRENT core on the farm history path, plus the 14 noop controls of the same cells (the same-core comparator of every verdict).
  t590_noswap (owner T-590, docs/tasks.yaml T-590): the weak side of a pair WITHOUT swap in three eras.  METHOD (named before any count): early and mid are read from the SAVED swap-off documents of T-532
             (logs/t485_hist_swap0/common) with the SAME weak-side function as T-508 (scripts/t508_floor_levers.py side_facts: the side with the smaller closed income), a zero-engine scorer; the ours era has no
             swap-off document, so 7 farm cards are owed (the farm job server of OUR tape with the worker flags of the control minus --enable-swap); one history job re-runs a saved swap-off document on the farm
             (the parity of the swap-off route, USDCAD early).

This module IMPORTS scripts/t613_stage1.py (the model: plan lint, units and their cache, the launcher), scripts/t613_variants.py (the raised-stop builder, the memory gate, the mini flow), scripts/t616_dropfix.py
(the corrected drop rule, the drop table, the exposure count), scripts/t556_static_twin.py (the CARD-profile static twin), scripts/t508_floor_levers.py / t532_swap_arm.py / t585_multiplicity.py (the weak side, the
saved swap-off world, the exact permutation null), scripts/leg_or_law.py, and edits nothing of them.  It starts no engine of its own: the farm is reached through t614's SshFarm and the job server, the one
LOCAL engine run is the NZDCHF twin (one at a time, behind scripts/heavy_gate.py, a run of about one minute and 4.5 GB).

DEFINITIONS (fixed before any outcome existed)
  IDENTICAL   two documents are identical when their cycle lists are equal position by position (canonical JSON of every cycle row); the cycles present in one and not in the other are counted as a multiset
              difference.  A document that was NOT run through the changed path is no evidence: EXPOSURE = the baskets of the arm document that opened a knee deeper than the changed stop; an identical document with
              exposure 0 is reported UNINFORMATIVE, not as a cure.
  PICK RULE   (A1, A2) the early-era parent whose local adaptive parent document holds the most baskets deeper than the raised stop (the strongest test of 'would not move'), ONE per pair, the two pairs with the largest
              counts (ties: pair order); A2 never takes a parent A1 took.  This is a mechanics choice, not a performance ranking (rank:ok).
  BASKET      a cycle of 365 days or more; STUCK DAYS = days beyond day 180 (t612 definitions).  VERDICT of a history cell = scripts/t514_lever_tournament.py verdict (the tie band 0.02) of the arm's yearly ratio against
              the control's ON THE SAME CORE (old arm against old control, new arm against new control); a verdict MOVES when the two words differ.
  SEGMENTS    every table of t594_docs is decomposed: per leg and era, leave-one-pair-out, the tape-start half-year share of the differing cycles, the few pair x era x half-year blocks that carry them; the unit of evidence
              is the LEG-ERA CELL (the arms of one cell share one price path), a count of documents is a reference.

COMMANDS (exit codes: 0 ok, 2 lint / farm refusal / failed judge, 3 memory gate, 4 code gate)
    python -X utf8 scripts/t619_small_debts.py --self-test
    python -X utf8 scripts/t619_small_debts.py --plan s1n_cure|t594_docs|t590_noswap [--write]       # emit (logs/t619/plan_<name>.json), print sizes, picks, notes
    python -X utf8 scripts/t619_small_debts.py --check-plan s1n_cure|t594_docs|t590_noswap          # the lint, no ssh, no engine
    python -X utf8 scripts/t619_small_debts.py --mini s1n_cure|t594_docs|t590_noswap [--dry] [--wait-hours H]   # the judged mini-run of ONE plan (a few jobs, one at a time, MemAvailable >= 70 GB each)
    python -X utf8 scripts/t619_small_debts.py --mini-report                                          # docs/reports/T619_small_debts_mini.txt from the saved mini results and the prediction block
    python -X utf8 scripts/t619_small_debts.py --launch s1n_cure|t594_docs [--stage N] [--era early|mid] [--dry] [--min-gb 70] [--wait-hours H]   # the duty session's: refuses unless check-code exits 0
    python -X utf8 scripts/t619_small_debts.py --run-ours [--legs A,B] [--dry] [--wait-hours H]     # t590_noswap: the ours cards, leg by leg, resumable by key (the duty session's)
    python -X utf8 scripts/t619_small_debts.py --run-twin [--arms a,b] [--dry]                       # s1n_cure A3: the local NZDCHF twin arms, one at a time behind heavy_gate (the duty session's)
    python -X utf8 scripts/t619_small_debts.py --progress
    python -X utf8 scripts/t619_small_debts.py --score s1n_cure|t594_docs|t590_noswap [--write PATH]  # per-leg tables, the predictions (50)-(59) by their text, the segments, the typed caveats
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): plans, lint, launcher, units
import t613_variants as V                         # noqa: E402 - the raised-stop builder, the memory gate, the mini flow (never edited)
import t616_dropfix as D                          # noqa: E402 - the corrected drop rule, the drop table, the exposure count (never edited)
T = S1.T                                          # noqa: E402 - t612 helpers: window_labels, block_label, read_doc
T14 = S1.T14                                      # noqa: E402 - the farm path
W = S1.W                                          # noqa: E402

PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
BORDER = D.BORDER                                 # the typed caveat words of CLAUDE.md
say = S1.say
ge, le, _f = S1.ge, S1.le, S1._f
canon = W.canon
SIDES = ("buy", "sell")
DIRECTION = {"buy": 1, "sell": -1}
STOP = S1.STOP

PLAN_NAMES = ("s1n_cure", "t594_docs", "t590_noswap")
OWNER = {"s1n_cure": "T-616", "t594_docs": "T-594", "t590_noswap": "T-590"}
#: no MT5 oracle: the tester was removed and T-243 (its restoration) is DEFERRED by the operator's decision of 11.09, so no scheduled run cures it; a DEBT whose owner is a deferred task has no active owner, this is a limit of the corpus
NO_ORACLE = BORDER + ": no MT5 oracle for any number here: the tester was removed and its restoration (T-243) is DEFERRED by the operator's decision of 11.09, so no scheduled run cures it; the clone reproduces its own documents and a backtest does not know restart slippage."
LOG_DIR = os.path.join(ROOT, "logs", "t619")
PLAN_PATH = os.path.join(LOG_DIR, "plan_%s.json")           # the farm rows (a list): s1n_cure, t594_docs, t590_noswap
LOCAL_PATH = os.path.join(LOG_DIR, "plan_s1n_cure_local.json")    # A3: the local twin arms (a dict)
OURS_PATH = os.path.join(LOG_DIR, "plan_t590_noswap_ours.json")   # C: the ours cards of the job server (a dict)
UNIT_DIR = os.path.join(LOG_DIR, "units")
STATE_PATH = os.path.join(LOG_DIR, "mini_state_%s.json")
RESULT_PATH = os.path.join(LOG_DIR, "mini_%s.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_small_debts_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_%s_score.txt")
TWIN_CATALOG = os.path.join(ROOT, "run_catalog", "T619_TWIN_%s")      # <arm>.json.gz of the local twin arms
NOSWAP_CATALOG = os.path.join(ROOT, "run_catalog", "T619_NOSWAP")     # <SYM>/noswap.json of the ours cards
CONTROL_CATALOG = os.path.join(ROOT, "run_catalog", "T608_RERUN")     # <SYM>/champion.json: the ours control (swap on, core 41c36b9f, the same dispatch)
T514_DIR = os.path.join(ROOT, "logs", "t485_hist", "t514")
SWAP0_DIR = os.path.join(ROOT, "logs", "t485_hist_swap0", "common")
OLD_TWIN = os.path.join(ROOT, "run_catalog", "T556_TWINC_%s", "twin.json.gz")
SUB_A, KIND_A = "s1nc", "s1nc"                    # the S1n cure rows (farm documents logs/t614_farm_pool/s1nc)
SUB_B, KIND_B = "t514", "t594d"                   # the history re-run of the t514 documents (the sub of the local twins)
SUB_C, KIND_C = "t590h", "t590h"                  # the history parity job of the swap-off route
EXPECT_CORE = V.EXPECT_CORE                       # 41c36b9f
MIN_AVAIL_GB = V.MIN_AVAIL_GB                     # 70
MINI_WAIT_H = V.MINI_WAIT_H
OURS_WINDOW = S1.OURS_WINDOW
B_ARMS = ("cap", "cap2", "cap3", "gF", "gH", "pause", "tpause")      # the arms of T-608 (docs/reports/T608_reader_recount.txt section 7 item 1)
B_CONTROL = "noop"
B_LEGS = ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF", "EURCAD", "GBPCAD", "NZDCHF")      # t514_lever_tournament.LEGS, the seven legs of T-508 / T-590 (NOT the seven of T-613)
B_EXPECT = {"arm": 71, "control": 14}             # the reader's count: cap 13, cap2 14, cap3 14, gF 14, gH 14, pause 1, tpause 1; one noop per leg and era
C_LEGS = B_LEGS
C_PARITY = ("USDCAD", "early")                    # the smallest saved swap-off document (844 cycles in T-532)
NO_SWAP_FLAG = "--enable-swap"
TIE = 0.02                                        # t514 TIE: the yearly-ratio band of a verdict
EPS = S1.EPS

# ---- the prediction block (50)-(59): WRITTEN 25.10 BEFORE any number of these plans was read; the scorer judges each by its own text
P = {50: dict(p=0.90, text="A1: the mdp arm of each of the 2 picked DROPPED parents (adaptive route, early) reproduces its local f_ parent cycle for cycle (2 of 2), and its document holds baskets deeper than the raised stop (exposure > 0)"),
     51: dict(p=0.90, text="A2: for each of the 2 picked static-flat parents the static mdp arm reproduces the static parent cycle for cycle (2 of 2), with exposure > 0"),
     52: dict(p=0.85, text="A3: the base NZDCHF static twin re-run today reproduces the saved twin of 11.10 (run_catalog/T556_TWINC_NZDCHF) cycle for cycle"),
     53: dict(p=0.60, text="A3: the NZDCHF static twin with the sell stop 9 -> 12 differs from the base twin in no cycle (the deepest sell basket of the twin has 10 levels, the sell ladder differs from knee 11); any cycle that differs is a sell cycle of 11 levels or more"),
     54: dict(p=0.70, text="B: at least 25 of the 71 history arm documents (35 percent) reproduce cycle for cycle on the current core"),
     55: dict(p=0.70, text="B: no arm document differs from its old twin in more than 5 cycles, and none in more than 0.5 percent of its cycles"),
     56: dict(p=0.80, text="B: the yearly-ratio verdict (arm against its same-core control, tie band 0.02) moves in at most 3 of the 71 arm cells"),
     57: dict(p=0.70, text="C: the farm re-run of the saved swap-off document USDCAD early (T-532) reproduces it cycle for cycle"),
     58: dict(p=0.65, text="C: from the saved swap-off documents the weak side of the pair is the same in early and mid in at least 6 of 7 pairs"),
     59: dict(p=0.50, text="C: with the ours-era swap-off cards the weak side without swap is constant in all three eras in 5 or 6 of 7 pairs (7 of 7: 0.20; 4 or fewer: 0.30)")}
DECISION = {50: "HIT -> 'the 9 dropped parents would not move' moves from mechanism to one measured pair of runs (2 of 9; the other 7 stay a mechanism); MISS -> the corrected drop rule dropped a parent whose arm moves: the 7 other rows of the dropped parents are owed and the invariance sentence is withdrawn for them",
            51: "HIT -> 'the static route is flat for the 36 static-flat parents' becomes a measured pair (2 of 36); MISS -> the t363 ladder arithmetic is not the whole static story: all 36 static-flat parents are owed a run",
            52: "HIT -> the arms of A3 are judged against the saved twin as well as the fresh base; MISS -> the arms are compared with the fresh base only, and the saved twin of 11.10 is a different-core document (the difference is named by cycles)",
            53: "HIT -> NZDCHF sell is flat on OUR tape because the twin never opens knee 11 (reach, not arithmetic: a deeper basket would differ); MISS with differing sell cycles of 11 levels or more -> the ladder arithmetic is confirmed at the knee it names; MISS with any other differing cycle -> the arithmetic missed a path, and the static-route statement about the 6 flat champions is withdrawn",
            54: "HIT -> the per-side history documents of 02.10 stand on the current core for most cells and the rest are small shifts; MISS -> the 71 documents are not the current core's numbers and every verdict built on them needs the new ones",
            55: "HIT -> the footprint is the idle-align footprint of T-523 R1 (1-2 cycles of thousands); MISS -> another path of the core moved a history cell: name the cell, re-read the verdicts of its leg",
            56: "HIT -> T-594's debt (a) is closed by measurement for the history cells: the verdict table of the stage-1 arms stands; MISS -> the moved cells are re-judged and named by leg and era",
            57: "HIT -> the swap-off route on the farm path reproduces the saved world, so the ours cards and the saved early / mid documents may share a table; MISS -> the saved swap-off documents are of another core and the early / mid weak sides need a re-run (14 farm jobs)",
            58: "evaluated from saved documents only (zero engine); the three-era count is (59)",
            59: "5 or 6 of 7 -> the weak side is mostly the market's; 7 of 7 -> the premise 'the constancy is set by the swap' is killed; 3 or fewer of 7 -> the T-585 weak_side row gets the verdict 'explained by the mechanism' (T-590 accept (3))"}


# ============================================================================== small pure helpers

def rel(path: str) -> str:
    """The path relative to the repository with forward slashes (the plan files read the same on every machine); the path itself when it lies on another drive."""
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:
        return path


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def num(x) -> str:
    return "n/a" if x is None else ("%d" % x if float(x) == int(x) else "%.1f" % x)


def lt(a, b) -> bool:
    return a < b - EPS


def era_of(window) -> str:
    """'early' / 'mid' of a document window, else the window text."""
    w = tuple(window or ())
    for era, win in T14.ERAS.items():
        if w == tuple(win):
            return era
    return "..".join(str(x) for x in w)


def read_doc(path):
    """A run document (gzip JSON) or None when it cannot be read."""
    return S1.read_doc_or_none(path)


def cycles_of(doc) -> list:
    return list((doc or {}).get("cycles_raw") or [])


def compare_cycles(old: list, new: list) -> dict:
    """Two cycle lists: position by position (identical = every cycle row equal), and as multisets (the cycles present in one list and not in the other, kept as rows)."""
    ca, cb = collections.Counter(canon(c) for c in old), collections.Counter(canon(c) for c in new)
    ro, rn = dict((canon(c), c) for c in old), dict((canon(c), c) for c in new)
    only_old = [ro[k] for k, n in sorted((ca - cb).items()) for _ in range(n)]
    only_new = [rn[k] for k, n in sorted((cb - ca).items()) for _ in range(n)]
    pos = S1.cycle_diff(old, new)
    return {"n_old": len(old), "n_new": len(new), "only_old": only_old, "only_new": only_new, "n_only_old": len(only_old), "n_only_new": len(only_new),
            "n_differ": pos["n_differ"], "first": pos["first"], "identical": pos["n_differ"] == 0}


def closed_sum(cycles: list) -> float:
    return sum(float(c.get("profit") or 0.0) for c in cycles if c.get("closed"))


def open_sum(cycles: list) -> float:
    return sum(float(c.get("profit") or 0.0) for c in cycles if not c.get("closed"))


def deepest(cycles: list, direction: int) -> int:
    return max([int(c.get("levels") or 0) for c in cycles if c.get("direction") == direction] or [0])


def block_of(sym: str, era: str, open_time) -> tuple:
    """(pair, era, half-year label of the open date) of a cycle row: the block the segment decomposition counts in."""
    import t594_ceiling_paired as P0
    return (sym, era, T.block_label(P0.halfyear(open_time))) if open_time else (sym, era, "no-open-time")


def exposure_of(doc, parent_cfg: dict, scaled: dict) -> int:
    """Baskets of a document that opened a knee deeper than the changed stop of their side (t616_dropfix.deep_count): the arm CAN differ only through them."""
    return D.deep_count(doc or {}, parent_cfg or {}, scaled or {})


@contextlib.contextmanager
def widened(subs=(), pairs=(), eras=()):
    """The lint of t613_stage1 refuses a sub, a pair or an era it does not know; the ones of these plans are added to the module for the duration of one call and put back."""
    old = (S1.SUB, S1.PAIRS, S1.ERAS)
    S1.SUB = dict(old[0], **dict((s, s) for s in subs))
    S1.PAIRS = tuple(old[1]) + tuple(p for p in pairs if p not in old[1])
    S1.ERAS = tuple(old[2]) + tuple(e for e in eras if e not in old[2])
    try:
        yield
    finally:
        S1.SUB, S1.PAIRS, S1.ERAS = old


def row_key(r: dict) -> tuple:
    return (r.get("kind"), r.get("sym"), r.get("era"), r.get("sub"), r.get("arm"))


def rows_equal(a: list, b: list) -> list:
    """The problems of two plans that must be the same: rows only in one, rows that differ (compared as canonical JSON)."""
    ka, kb = dict((row_key(r), r) for r in a), dict((row_key(r), r) for r in b)
    bad = []
    for k in sorted(set(ka) - set(kb), key=str):
        bad.append("the plan has a row the rules do not produce now: %s" % (k,))
    for k in sorted(set(kb) - set(ka), key=str):
        bad.append("the plan lacks a row the rules produce now: %s" % (k,))
    for k in sorted(set(ka) & set(kb), key=str):
        if canon(ka[k]) != canon(kb[k]):
            diff = sorted(f for f in set(ka[k]) | set(kb[k]) if canon(ka[k].get(f)) != canon(kb[k].get(f)))
            bad.append("row %s differs from the rebuilt one in %s" % (k, ",".join(diff)))
    return bad


# ============================================================================== PLAN A: s1n_cure (farm rows A1, A2 and the local twin arms A3)

def cure_candidates(table: list, base_of, fresh_of, doc_of) -> dict:
    """{'drop': [...], 'flat': [...]}: every parent whose mdp arm the CORRECTED rule drops ('drop': new_keep False, something to raise) and every parent the OLD rule dropped for a flat STATIC ladder ('flat':
    old_keep False).  Each entry: sym, par, ppatch, cfg, dep, notes, fresh, exposure = baskets of the LOCAL early parent document deeper than the raised stop."""
    out = {"drop": [], "flat": []}
    bases, draws = {}, {}
    for r in table:
        m = r["mdp"]
        if m["nothing"]:
            continue
        sym, par = r["sym"], r["parent"]
        if sym not in bases:
            bases[sym], draws[sym] = base_of(sym), fresh_of(sym)
        ppatch = dict(draws[sym]["patch"][par])
        cfg = dict(bases[sym])
        cfg.update(ppatch)
        dep, nts = V.depth_raise_patch(cfg)
        ent = {"sym": sym, "par": par, "ppatch": ppatch, "cfg": cfg, "base": bases[sym], "dep": dep, "notes": nts, "fresh": draws[sym],
               "exposure": exposure_of(doc_of(sym, "early", par), cfg, dep)}
        if not m["new_keep"]:
            out["drop"].append(ent)
        if not m["old_keep"]:
            out["flat"].append(ent)
    return out


def pick_cure(cands: list, take: int = 2) -> list:
    """The PICK RULE: per pair the candidate with the largest exposure (ties: the first in table order), then the `take` pairs with the largest exposure (ties: S1.PAIRS order).  [] when fewer pairs than `take`
    have a candidate.  A rule on a mechanical count, not a performance ranking."""
    best = {}
    for c in cands:
        if c["sym"] not in best or c["exposure"] > best[c["sym"]]["exposure"]:
            best[c["sym"]] = c
    order = sorted(best.values(), key=lambda c: (-c["exposure"], S1.PAIRS.index(c["sym"]) if c["sym"] in S1.PAIRS else 99))      # rank:ok - the unit where the changed path is most exposed: a mechanics check, not a performance ranking
    return order[:take] if len(order) >= take else []


def cure_row(c: dict, kind_arm: str, problems, era: str = "early") -> dict:
    """The farm row of one pick: kind_arm 'drop' (adaptive mdp arm), 'flat_par' (static parent), 'flat_arm' (static mdp arm)."""
    sym, par = c["sym"], c["par"]
    nm = "mdp_%s" % par.split("_", 1)[1]
    champ = S1.cref_text(c["fresh"])
    if kind_arm == "flat_par":
        return S1.row(sym, era, par, c["ppatch"], True, SUB_A, KIND_A, arm_kind="par", champion=champ, stage=2, part="flat", exposure=c["exposure"])
    patch = dict(c["ppatch"])
    patch.update(c["dep"])
    bad = problems(sym, dict(c["base"], **patch))
    if bad:
        raise SystemExit("[T-619] %s %s: the config is invalid for the engine: %s" % (sym, nm, "; ".join(bad)[:300]))
    if kind_arm == "drop":
        return S1.row(sym, era, nm, patch, False, SUB_A, KIND_A, parent=par, arm_kind="mdp", scaled=dict(c["dep"]), notes=list(c["notes"]), champion=champ, stage=1, part="drop", exposure=c["exposure"])
    return S1.row(sym, era, nm, patch, True, SUB_A, KIND_A, parent=par, arm_kind="mdp", scaled=dict(c["dep"]), notes=list(c["notes"]), champion=champ, stage=2, part="flat", exposure=c["exposure"])


def plan_s1n_cure(base_of, fresh_of, levp_of, doc_of, problems=S1.cfg_problems, new_fn=None, old_fn=None) -> tuple:
    """(rows, notes, info): A1 = the adaptive mdp arm of the 2 picked DROPPED parents (stage 1); A2 = the static parent and the static mdp arm of the 2 picked static-flat parents (stage 2); early era only."""
    table = D.drop_table(base_of, fresh_of, levp_of, new_fn, old_fn)
    cands = cure_candidates(table, base_of, fresh_of, doc_of)
    drop = pick_cure(cands["drop"])
    if not drop:
        raise SystemExit("[T-619] fewer than two pairs have a dropped parent with a mdp arm: nothing to cure")
    used = set((c["sym"], c["par"]) for c in drop)
    flat = pick_cure([c for c in cands["flat"] if (c["sym"], c["par"]) not in used])
    if not flat:
        raise SystemExit("[T-619] fewer than two pairs have a static-flat parent left after A1: nothing to cure")
    rows, notes = [], []
    for c in drop:
        rows.append(cure_row(c, "drop", problems))
        notes.append("A1 %s %s: dropped by the corrected rule, exposure %d baskets deeper than the raised stop in the local early parent document; %s" % (c["sym"], c["par"], c["exposure"], "; ".join(c["notes"]) or "both stops raised"))
    for c in flat:
        rows.append(cure_row(c, "flat_par", problems))
        rows.append(cure_row(c, "flat_arm", problems))
        notes.append("A2 %s %s: flat at the static factor, exposure %d (adaptive proxy); %s" % (c["sym"], c["par"], c["exposure"], "; ".join(c["notes"]) or "both stops raised"))
    info = {"n_dropped": len(cands["drop"]), "n_flat": len(cands["flat"]), "drop": [(c["sym"], c["par"], c["exposure"]) for c in drop], "flat": [(c["sym"], c["par"], c["exposure"]) for c in flat],
            "table": D.drop_counts(table)}
    return rows, notes, info


def static_changes(base_of, syms=None) -> dict:
    """{sym: {'dep': patch, 'sides': {side: first knee whose lot differs at the STATIC factor}}} for the champions whose raised-stop (mdp) patch changes the lot ladder at the config's own static factor: the arithmetic
    of the claim 'the static route is flat for 6 of 7 champions, NZDCHF sell differs from knee 11'."""
    out = {}
    for sym in (syms or S1.PAIRS):
        cfg = base_of(sym)
        dep, _n = V.depth_raise_patch(cfg)
        if not dep:
            continue
        cfg1 = dict(cfg, **dep)
        sides = {}
        for side in SIDES:
            a, b = S1.ladder_lots(cfg, side), S1.ladder_lots(cfg1, side)
            if a != b:
                sides[side] = next(i for i in range(min(len(a), len(b))) if a[i] != b[i]) + 1
        if sides:
            out[sym] = {"dep": dep, "sides": sides}
    return out


def plan_twin_local(base_of, card_of, twin_exists, syms=None) -> dict:
    """A3: for every champion with a non-flat static ladder AND a CARD-profile twin: the base twin, one arm per changed side (that side's stop raised by 3, capped), and the whole mdp patch.
    card_of(sym) -> the card path of the twin (read from the saved twin document), twin_exists(sym) -> bool."""
    ch = static_changes(base_of, syms)
    legs = {}
    for sym, v in sorted(ch.items()):
        if not twin_exists(sym):
            continue
        arms = {"base": {}}
        for side in sorted(v["sides"]):
            f = "%s_%s" % (STOP, side)
            if f in v["dep"]:
                arms["%s_up" % side] = {f: v["dep"][f]}
        arms["mdp"] = dict(v["dep"])
        seen, uniq = [], {}
        for k, patch in arms.items():                    # an arm whose patch equals an earlier arm's is not run twice
            if canon(patch) in seen:
                continue
            seen.append(canon(patch))
            uniq[k] = patch
        legs[sym] = {"arms": uniq, "first_knee": v["sides"], "card": card_of(sym), "reference": rel(OLD_TWIN % sym), "window": list(OURS_WINDOW)}
    return {"schema": 1, "legs": legs}


def a_pairing_problems(rows: list, base_of, fresh_of=None) -> list:
    """The arm / patch pairing of every A row, recomputed from the champion card config and the parent's draw patch by the arm formulas (kind, sub, era, route, names, patch, scaled fields, stage), plus the
    static parent row of every static arm."""
    fresh_of = fresh_of or S1.old_draw
    bad, bases, draws = [], {}, {}
    par_rows, arm_rows = set(), []
    for i, r in enumerate(rows):
        tag = "row %d (%s %s %s)" % (i, r.get("sym"), r.get("era"), r.get("arm"))
        if "sym" not in r:
            continue
        if r.get("kind") != KIND_A or r.get("sub") != SUB_A or r.get("era") != "early" or r.get("interleaved"):
            bad.append("%s: an A row is kind %s, sub %s, early era, per-side driver (kind %r, sub %r, era %r, interleaved %r)" % (tag, KIND_A, SUB_A, r.get("kind"), r.get("sub"), r.get("era"), r.get("interleaved")))
            continue
        if r["sym"] not in bases:
            bases[r["sym"]], draws[r["sym"]] = base_of(r["sym"]), fresh_of(r["sym"])["patch"]
        part, ak = r.get("part"), r.get("arm_kind")
        if ak not in ("par", "mdp"):
            bad.append("%s: arm_kind %r is neither par nor mdp" % (tag, ak))
            continue
        par = r.get("parent") if ak == "mdp" else r.get("arm")
        if par not in draws[r["sym"]]:
            bad.append("%s: parent %s is not in the seed-1004 draw of the pair" % (tag, par))
            continue
        ppatch = dict(draws[r["sym"]][par])
        cfg = dict(bases[r["sym"]])
        cfg.update(ppatch)
        if ak == "par":
            if part != "flat" or r.get("static") is not True or r.get("config_patch") != ppatch or r.get("scaled") or r.get("parent") or r.get("stage") != 2:
                bad.append("%s: a static parent row carries the parent's draw patch, part flat, static True, stage 2 and nothing else" % tag)
            par_rows.add((r["sym"], par))
        else:
            want = V.depth_raise_patch(cfg)[0]
            if r.get("arm") != "mdp_%s" % par.split("_", 1)[1]:
                bad.append("%s: name does not follow arm_kind and parent" % tag)
            if r.get("scaled") != want or dict(ppatch, **want) != r.get("config_patch"):
                bad.append("%s: scaled %s / patch differ from the mdp formula %s over the parent's draw patch" % (tag, r.get("scaled"), want))
            if (part, r.get("static"), r.get("stage")) not in (("drop", False, 1), ("flat", True, 2)):
                bad.append("%s: part %r, static %r, stage %r is none of drop/False/1, flat/True/2" % (tag, part, r.get("static"), r.get("stage")))
            arm_rows.append((tag, r["sym"], par, part))
    for tag, sym, par, part in arm_rows:
        if part == "flat" and (sym, par) not in par_rows:
            bad.append("%s: the plan holds no static parent row for %s %s" % (tag, sym, par))
    return bad


def a_rule_problems(rows: list, base_of, fresh_of=None, new_fn=None, old_fn=None) -> list:
    """Every drop row must be a parent the CORRECTED rule drops (the arm is predicted identical because the ladder is equal at every factor of the envelope) and every flat row a parent the OLD rule drops
    (the static ladder is flat); a row of either kind whose rule says otherwise is not a cure of the debt."""
    new_fn, old_fn = new_fn or D.same_everywhere, old_fn or D.static_same
    fresh_of = fresh_of or S1.old_draw
    bad, bases, draws = [], {}, {}
    for i, r in enumerate(rows):
        if r.get("arm_kind") != "mdp" or "sym" not in r:
            continue
        sym = r["sym"]
        if sym not in bases:
            bases[sym], draws[sym] = base_of(sym), fresh_of(sym)["patch"]
        par = r.get("parent")
        if par not in draws[sym]:
            continue                                                   # a_pairing_problems reports it
        cfg0, cfg1 = D.arm_cfgs(bases[sym], draws[sym][par], r.get("scaled") or {})
        if r.get("part") == "drop" and not new_fn(cfg0, cfg1):
            bad.append("row %d (%s %s): the corrected rule KEEPS this arm (the ladder differs at a factor of the envelope): it is not a dropped parent" % (i, sym, r.get("arm")))
        if r.get("part") == "flat" and not old_fn(cfg0, cfg1):
            bad.append("row %d (%s %s): the ladder at the static factor CHANGES: it is not a static-flat parent" % (i, sym, r.get("arm")))
    return bad


def a_lint(rows: list, base_of=None, fresh_of=None, expected=None, exists=os.path.exists, new_fn=None, old_fn=None, **kw) -> dict:
    """t613_stage1.check_plan (row shape, validate(), one key per job, tapes in the manifest, the champion of today, resume state) with the cure sub admitted, plus the pairing check, the rule check and, when
    `expected` is given, the plan against the plan the rules produce now."""
    if base_of is None:
        import t514_lever_tournament as K
        base_of = K.champion_card_config
    with widened(subs=(SUB_A,)):
        rep = S1.check_plan(rows, base_of=base_of, **kw)
    rep["problems"] = list(rep["problems"]) + a_pairing_problems(rows, base_of, fresh_of) + a_rule_problems(rows, base_of, fresh_of, new_fn, old_fn)
    if expected is not None:
        rep["problems"] = rep["problems"] + rows_equal(rows, expected)
    warn = list(rep["warnings"])
    for r in rows:
        if r.get("arm_kind") == "mdp" and r.get("part") == "drop":
            s1f_doc = T14.farm_doc_path("s1f", r["sym"], r["arm"], *T14.era_window(r["era"]))
            if exists(s1f_doc):
                warn.append("a document of this arm already exists in the S1f pool (%s): the parent is not undocumented" % rel(s1f_doc))
        par = r.get("parent") or (r.get("arm") if r.get("arm_kind") == "par" else None)
        if par and not exists(S1.local_ref_path(r["sym"], r["era"], par, "pool")):
            warn.append("local f_ parent document missing: %s %s %s" % (r["sym"], r["era"], par))
    rep["warnings"] = warn
    return rep


def a_local_problems(spec: dict, base_of, twin_doc_of=None, syms=None) -> list:
    """The lint of the local twin spec: every leg is a champion with a non-flat static ladder, every arm patch is the patch of the champion of today and RAISES a stop of the champion, the first knees are those of the
    ladder, the base arm is empty, and the saved twin document can be read.  (That the CARD of the twin carries the champion's stops is checked when an arm runs: run_twin_arm.)"""
    bad = []
    ch = static_changes(base_of, syms)
    for sym, leg in sorted((spec.get("legs") or {}).items()):
        if sym not in ch:
            bad.append("%s: the champion's static ladder does not change under mdp: no twin is owed" % sym)
            continue
        if leg.get("first_knee") != ch[sym]["sides"]:
            bad.append("%s: first knees %s differ from the ladder's %s" % (sym, leg.get("first_knee"), ch[sym]["sides"]))
        if leg.get("arms", {}).get("mdp") != ch[sym]["dep"]:
            bad.append("%s: the mdp arm %s is not the champion's patch %s" % (sym, leg.get("arms", {}).get("mdp"), ch[sym]["dep"]))
        if "base" not in leg.get("arms", {}) or leg["arms"]["base"] != {}:
            bad.append("%s: the base arm is missing or not empty" % sym)
        cfg = base_of(sym)
        for arm, patch in leg.get("arms", {}).items():
            for f, v in patch.items():
                if not f.startswith(STOP + "_") or v <= int(cfg.get(f) or 0):
                    bad.append("%s %s: %s = %s is not a raised stop (champion %s)" % (sym, arm, f, v, cfg.get(f)))
        if twin_doc_of is not None and twin_doc_of(sym) is None:
            bad.append("%s: the saved twin document %s cannot be read" % (sym, leg.get("reference")))
    return bad


# ============================================================================== PLAN B: t594_docs (the 71 history documents and their 14 controls)

def b_index(hist_dir: str = T514_DIR, listdir=os.listdir) -> list:
    """[(sym, era, arm, path)] of the saved documents of the cap family, gF, gH, pause, tpause and the noop controls of the seven legs, both eras: the files that exist."""
    names = set(listdir(hist_dir))
    out = []
    for sym in B_LEGS:
        for era in ("early", "mid"):
            d0, d1 = T14.era_window(era)
            for arm in B_ARMS + (B_CONTROL,):
                fn = "%s_%s_%s_%s.json.gz" % (sym, arm, d0, d1)
                if fn in names:
                    out.append((sym, era, arm, os.path.join(hist_dir, fn)))
    return out


def b_row(sym: str, era: str, arm: str, path: str, doc: dict, size=None) -> dict:
    """The farm row that reproduces a saved t514 document: its own champion card, arm, patch, route flags and deposit (nothing is taken from the champion of today)."""
    cat, rid = doc["catalog"], str(doc["run_id"])[:8]
    role = "control" if arm == B_CONTROL else "arm"
    return S1.row(sym, era, arm, doc.get("config_patch") or {}, bool(doc.get("static")), SUB_B, KIND_B, interleaved=doc.get("driver") == "interleaved", swap=doc.get("swap") or "on", catalog=cat, run_id=rid,
                  deposit=doc.get("deposit") or T14.HIST_DEPOSIT, role=role, stage=1 if role == "control" else 2, champion="%s/%s" % (cat, rid), old=rel(path), old_bytes=size, old_cycles=len(cycles_of(doc)), old_ticks=doc.get("ticks"))


def plan_t594_docs(index: list, doc_of, size_of=lambda p: None) -> tuple:
    """(rows, notes, info): one row per saved document: the 14 noop controls are stage 1, the arm documents stage 2.  doc_of(path) -> the document."""
    rows, notes = [], []
    cats = {}
    for sym, era, arm, path in index:
        doc = doc_of(path)
        if doc is None:
            raise SystemExit("[T-619] the saved document %s cannot be read" % rel(path))
        row = b_row(sym, era, arm, path, doc, size_of(path))
        rows.append(row)
        cats.setdefault(sym, set()).add(row["champion"])
    for sym, s in sorted(cats.items()):
        if len(s) > 1:
            notes.append("%s: the documents ran on %d different champions %s" % (sym, len(s), sorted(s)))
    n_arm = sum(1 for r in rows if r["role"] == "arm")
    n_ctl = sum(1 for r in rows if r["role"] == "control")
    info = {"arms": n_arm, "controls": n_ctl, "by_arm": dict(collections.Counter(r["arm"] for r in rows)), "champions": dict((s, sorted(v)) for s, v in cats.items())}
    return rows, notes, info


def b_jobs(rows: list) -> list:
    """The farm jobs of the rows: each with the DOCUMENT's own champion card (catalog, run id), deposit, route flags and swap switch, the memory price of its window."""
    jobs = []
    for r in rows:
        d0, d1 = T14.era_window(r["era"])
        jobs.append(T14.make_job(r["sym"], d0, d1, arm=r["arm"], config_patch=r["config_patch"], static=bool(r.get("static")), interleaved=bool(r.get("interleaved")), swap=r.get("swap", "on"),
                                 sub=r["sub"], catalog=r["catalog"], run_id=r["run_id"], est_mb=r.get("est_mb") or T14.default_est_mb(d0, d1), deposit=r.get("deposit") or T14.HIST_DEPOSIT))
    return jobs


def card_config_of_row(row: dict) -> dict:
    """The champion card config the document ran on."""
    return dict(T14.card_of(row["catalog"], row["run_id"])["doc"].get("config", {}))


def b_lint(rows: list, expected=None, exists=os.path.exists, today_of=None, expect=None, **kw) -> dict:
    """check_plan with the document's own card as the base (the champion may have moved since 02.10), the tapes of the seven legs in the manifest (NZDUSD is not a pair of T-613, so it is admitted), counts of the
    reader (71 arm documents + 14 controls), one champion per leg, the saved documents unchanged since the plan was written, and the plan against the plan the documents give now."""
    bases = {}

    def base_of(sym):
        if sym not in bases:
            first = next(r for r in rows if r["sym"] == sym)
            bases[sym] = card_config_of_row(first)
        return dict(bases[sym])
    champ = {}
    for r in rows:
        champ.setdefault(r["sym"], (r["catalog"], r["run_id"]))
    args = dict(make_jobs=b_jobs, champion_now=lambda s: champ[s])
    args.update(kw)
    with widened(subs=(SUB_B,), pairs=B_LEGS):
        rep = S1.check_plan(rows, base_of=base_of, **args)
    bad, warn = list(rep["problems"]), list(rep["warnings"])
    counts = collections.Counter(r.get("role") for r in rows)
    for role, want in sorted((expect or B_EXPECT).items()):
        if counts.get(role, 0) != want:
            bad.append("the plan holds %d %s documents, the reader's count is %d" % (counts.get(role, 0), role, want))
    per = collections.defaultdict(set)
    for r in rows:
        per[r["sym"]].add((r["catalog"], r["run_id"]))
        if r.get("kind") != KIND_B or r.get("sub") != SUB_B or r.get("era") not in ("early", "mid"):
            bad.append("%s %s %s: kind %r, sub %r, era %r are not those of the history re-run" % (r["sym"], r["era"], r["arm"], r.get("kind"), r.get("sub"), r.get("era")))
        if r.get("role") == "arm" and r.get("arm") not in B_ARMS or r.get("role") == "control" and r.get("arm") != B_CONTROL:
            bad.append("%s %s %s: role %r does not match the arm" % (r["sym"], r["era"], r["arm"], r.get("role")))
        if r.get("old") and not exists(os.path.join(ROOT, r["old"])):
            bad.append("%s %s %s: the saved document %s is gone" % (r["sym"], r["era"], r["arm"], r["old"]))
    for sym, s in sorted(per.items()):
        if len(s) > 1:
            warn.append("%s: the saved documents ran on %d different champions" % (sym, len(s)))
        if today_of is not None and today_of(sym) is not None and (today_of(sym)[0], str(today_of(sym)[1])[:8]) not in s:
            warn.append("%s: the champion of today is not the champion of the saved documents (the re-run keeps the documents' own card)" % sym)
    if expected is not None:
        bad += rows_equal(rows, expected)
    rep["problems"], rep["warnings"] = bad, warn
    return rep


# ============================================================================== PLAN C: t590_noswap (one history parity job + the ours cards of the job server)

def c_parity_row(sym: str, era: str, doc: dict, path: str) -> dict:
    """The farm row that reproduces a saved SWAP-OFF document of T-532: its own champion card, no patch, the swap switch 'off', per-side driver."""
    cat, rid = doc["catalog"], str(doc["run_id"])[:8]
    arm = doc.get("arm") or ""
    return S1.row(sym, era, "" if arm == "control" else arm, doc.get("config_patch") or {}, bool(doc.get("static")), SUB_C, KIND_C, interleaved=doc.get("driver") == "interleaved", swap=doc.get("swap") or "off",
                  catalog=cat, run_id=rid, deposit=doc.get("deposit") or T14.HIST_DEPOSIT, stage=1, champion="%s/%s" % (cat, rid), old=rel(path), old_cycles=len(cycles_of(doc)), old_ticks=doc.get("ticks"))


def swap0_path(sym: str, era: str) -> str:
    d0, d1 = T14.era_window(era)
    return os.path.join(SWAP0_DIR, "%s_%s_%s.json.gz" % (sym, d0, d1))


def plan_t590_noswap(doc_of, sym: str = C_PARITY[0], era: str = C_PARITY[1]) -> tuple:
    """(rows, notes): the one history parity row (the saved swap-off document re-run on the farm)."""
    path = swap0_path(sym, era)
    doc = doc_of(path)
    if doc is None:
        raise SystemExit("[T-619] the saved swap-off document %s cannot be read" % rel(path))
    if (doc.get("swap") or "") != "off":
        raise SystemExit("[T-619] %s is not a swap-off document (swap %r)" % (rel(path), doc.get("swap")))
    return [c_parity_row(sym, era, doc, path)], ["parity job: %s %s swap off, the saved document %s (%d cycles)" % (sym, era, rel(path), len(cycles_of(doc)))]


def noswap_flags(flags: list) -> list:
    """The worker flags of the control minus the swap switch: the ONLY difference of the ours cards."""
    return [x for x in flags if x != NO_SWAP_FLAG]


def plan_ours(padded_of, flags: list, legs=C_LEGS, window=OURS_WINDOW, problems=S1.cfg_problems) -> dict:
    """The job-server spec of the ours cards: per leg one job (the padded champion config, no patch) with the worker flags of the control minus --enable-swap, a card named noswap in run_catalog/T619_NOSWAP/<SYM>."""
    legs_out = {}
    for sym in legs:
        cfg = padded_of(sym)
        bad = problems(sym, dict(cfg))
        if bad:
            raise SystemExit("[T-619] %s: the padded champion config is invalid for the engine: %s" % (sym, "; ".join(bad)[:300]))
        legs_out[sym] = {"key": "noswap", "catalog": rel(os.path.join(NOSWAP_CATALOG, sym)), "control": rel(os.path.join(CONTROL_CATALOG, sym, "champion.json"))}
    return {"schema": 1, "study": "t619_noswap", "window": list(window), "flags": noswap_flags(flags), "flags_control": list(flags), "legs": legs_out}


def c_lint(rows: list, ours: dict, flags_now: list, exists=os.path.exists, expected=None, **kw) -> dict:
    """The history parity row through check_plan (the saved swap-off document's own card; its tapes in the manifest) and the ours spec (window, flags = the control's minus the swap switch, seven legs, catalogs)."""
    bases = {}

    def base_of(sym):
        if sym not in bases:
            bases[sym] = card_config_of_row(next(r for r in rows if r["sym"] == sym))
        return dict(bases[sym])
    champ = dict((r["sym"], (r["catalog"], r["run_id"])) for r in rows)
    args = dict(make_jobs=b_jobs, champion_now=lambda s: champ[s])
    args.update(kw)
    with widened(subs=(SUB_C,), pairs=C_LEGS):
        rep = S1.check_plan(rows, base_of=base_of, **args)
    bad, warn = list(rep["problems"]), list(rep["warnings"])
    for r in rows:
        if r.get("kind") != KIND_C or r.get("sub") != SUB_C or r.get("swap") != "off":
            bad.append("%s %s: a parity row is kind %s, sub %s, swap off (kind %r, sub %r, swap %r)" % (r["sym"], r["era"], KIND_C, SUB_C, r.get("kind"), r.get("sub"), r.get("swap")))
        if r.get("old") and not exists(os.path.join(ROOT, r["old"])):
            bad.append("%s %s: the saved swap-off document %s is gone" % (r["sym"], r["era"], r["old"]))
    if expected is not None:
        bad += rows_equal(rows, expected)
    if ours.get("window") != list(OURS_WINDOW):
        bad.append("the ours window %s is not %s" % (ours.get("window"), list(OURS_WINDOW)))
    if NO_SWAP_FLAG in (ours.get("flags") or []):
        bad.append("the ours flags still carry %s" % NO_SWAP_FLAG)
    if ours.get("flags") != noswap_flags(flags_now):
        bad.append("the ours flags are not the control's flags of today minus %s" % NO_SWAP_FLAG)
    if ours.get("flags_control") != list(flags_now):
        bad.append("the control flags of the spec differ from those of today (%s)" % flags_now)
    if sorted((ours.get("legs") or {})) != sorted(C_LEGS):
        bad.append("the ours legs %s are not the seven legs of T-508 %s" % (sorted(ours.get("legs") or {}), sorted(C_LEGS)))
    for sym, leg in sorted((ours.get("legs") or {}).items()):
        if leg.get("key") != "noswap" or leg.get("catalog") != rel(os.path.join(NOSWAP_CATALOG, sym)):
            bad.append("%s: the ours job is not a card 'noswap' of %s" % (sym, rel(os.path.join(NOSWAP_CATALOG, sym))))
        if not exists(os.path.join(ROOT, leg.get("control", ""))):
            warn.append("%s: the ours control card %s is missing" % (sym, leg.get("control")))
    rep["problems"], rep["warnings"] = bad, warn
    return rep


# ============================================================================== the outside world (every touch of a file, the farm or an engine is a field of Env: the self-test replaces them)

def real_card_fp(sym: str, cfg: dict, flags: list, window=OURS_WINDOW) -> str:
    from python_bridge.study import card_fingerprint
    return card_fingerprint(sym, cfg, window[0], window[1], flags)


def real_padded(sym: str) -> dict:
    import t215_realmoney as rm
    rm.set_profile("robo")
    return dict(rm.champion_config(sym, "robo"))


def real_flags() -> list:
    import t215_realmoney as rm
    rm.set_profile("robo")
    return list(rm.flags_for("control"))


def real_card_doc(path: str):
    """A run document built from an ours study card (t508_floor_levers._doc_of_card): the per-side hourly curves and the cycles, None when the card holds no curves."""
    import t508_floor_levers as T8
    return T8._doc_of_card(real_read_card(path), path)


def real_spec(sym: str) -> dict:
    """tick_cache/<SYM>/spec.json: the symbol specification of today (swap points per lot per night by side)."""
    try:
        with io.open(os.path.join(ROOT, "tick_cache", sym, "spec.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def real_read_card(path: str) -> dict:
    from python_bridge.catalog import cardfile
    return cardfile.read_json(path)


def real_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def real_dispatch(sym: str, jobs: dict, flags: list, catalog_dir: str, log=say) -> tuple:
    """A COPY of the dispatch of t616_ours_combo.real_dispatch (same warm-up, same book, same retry) for the jobs given, with the worker flags and the catalog of this module.  Returns (results, failures)."""
    import farm_cache_warm as FW
    import t509_rank_transfer as K9
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    os.makedirs(catalog_dir, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, OURS_WINDOW[0], OURS_WINDOW[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    return K9.dispatch_retry(lambda: dispatch_configs("t619_noswap", jobs, sym, OURS_WINDOW[0], OURS_WINDOW[1], flags, catalog_dir, mem_per_worker_mb=mem_per_worker_for(sym, OURS_WINDOW[0], OURS_WINDOW[1]),
                                                      local_per_worker_gb=3.0, local_cap=0, job_timeout=14400, allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)


def real_heavy_wait(label: str, log=say) -> bool:
    import heavy_gate as HG
    return HG.wait_until_free(label, log=log)


def real_trial(card_doc: dict, pair: str, window: tuple, flags_doc):
    """The card's own pipeline over the card's window with the schedule OFF (t556_static_twin.run_trial) and the cycles of the result in study-card rows."""
    import t556_static_twin as TW
    res = TW.run_trial(card_doc, pair, window, "off", None, flags_doc=flags_doc)
    return {"tick_count": int(res["tick_count"]), "tick_sha": res.get("tick_cache_sha256"), "engine_seconds": res.get("engine_seconds"), "peak_memory_mb": res.get("peak_memory_mb"), "cycles": TW.cycles_from_trial(res)}


def real_card_pair(card_path: str, pair: str) -> tuple:
    """(card document, document that holds the worker flags, window) of a twin card, as t556_static_twin.run_card_twin reads them."""
    import t556_static_twin as TW
    card_doc = TW.load_doc(card_path)
    ref_doc = TW.flags_document(card_doc, pair)
    ct = TW.tape_of(ref_doc)
    if card_doc is None or ref_doc is None or ct is None or not ct.get("period"):
        raise SystemExit("[T-619] the twin card %s has no worker flags / period: the twin cannot be repeated" % card_path)
    import datetime as dtm
    return card_doc, ref_doc, (dtm.datetime.fromisoformat(ct["period"][0]), dtm.datetime.fromisoformat(ct["period"][1])), ct


def real_unit(path: str, sym: str, era: str, base: dict):
    """The unit (baskets, stuck days, closed profit, end mark, income, floor, trades) of a run document from its cache, None when the document is not there."""
    return S1.load_unit(path, sym, era, base, True, UNIT_DIR) if os.path.exists(path) else None


def write_gz(path: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=True, separators=(",", ":"))
    os.replace(tmp, path)


def read_gz(path: str):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, EOFError):
        return None


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module starts a process, reaches the farm or runs an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.base_of = None                     # champion card config (default: t514.champion_card_config)
        self.fresh_of = S1.old_draw
        self.levp_of = lambda s: json.load(io.open(S1.LEVP_PATH % s, encoding="utf-8"))
        self.read_doc = read_doc
        self.check_code = None
        self.wait_for_memory = V.wait_for_memory
        self.run_jobs = lambda jobs, out: T14.run_jobs(jobs, 1, True, out=out)
        self.core_of_farm = V.farm_core_of
        self.local_core = real_core
        self.padded_of = real_padded
        self.flags_now = real_flags
        self.fp_fn = real_card_fp
        self.read_card = real_read_card
        self.dispatch = real_dispatch
        self.heavy_wait = real_heavy_wait
        self.trial = real_trial
        self.card_pair = real_card_pair
        self.sleep = time.sleep
        self.clock = time.time
        self.tree_digest = lambda: T14.tree_digest(T14.local_code_hashes())[:12]
        self.cards = S1.cached_cards
        self.card_doc = real_card_doc
        self.spec_of = real_spec
        self.index_b = b_index
        self.size_of = os.path.getsize
        self.doc_and_meta = doc_and_meta
        self.saved_worlds = saved_world_docs
        self.written = T14.already_written
        self.jobs_of = jobs_of
        self.unit_of = real_unit
        self.plan_path = PLAN_PATH
        self.local_path = LOCAL_PATH
        self.ours_path = OURS_PATH
        self.state_path = STATE_PATH
        self.result_path = RESULT_PATH
        self.twin_catalog = TWIN_CATALOG
        self.noswap_catalog = NOSWAP_CATALOG
        self.control_catalog = CONTROL_CATALOG
        self.old_twin = OLD_TWIN
        self.lint_a = lambda rows, expected=None: a_lint(rows, base_of=self.base, fresh_of=self.fresh_of, expected=expected)
        self.lint_b = lambda rows, expected=None: b_lint(rows, expected=expected, today_of=today_champion)
        self.lint_c = lambda rows, ours, expected=None: c_lint(rows, ours, self.flags_now(), expected=expected)
        self.__dict__.update(kw)

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def base(self, sym: str) -> dict:
        if self.base_of is None:
            import t514_lever_tournament as K
            self.base_of = K.champion_card_config
        return self.base_of(sym)


def load_rows(env: Env, name: str) -> list:
    p = env.plan_path % name
    if not os.path.exists(p):
        raise SystemExit("[T-619] the plan file %s is missing: run --plan %s --write first" % (rel(p), name))
    return S1.load_plan(p)


def load_dict(path: str, what: str) -> dict:
    if not os.path.exists(path):
        raise SystemExit("[T-619] %s is missing: run --plan --write first" % rel(path))
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def jobs_of(name: str, rows: list) -> list:
    """The farm jobs of the rows of a plan: A rows are the champion of today's jobs (T14.plan_jobs), B and C rows carry their own card."""
    return T14.plan_jobs(rows) if name == "s1n_cure" else b_jobs(rows)


def lint_of(name: str, env: Env, rows: list, complete: bool = False) -> dict:
    """The lint of a plan from the files on disk; complete=True also rebuilds the plan and demands equality (the full --check-plan, 25 s for s1n_cure and 30 s for t594_docs)."""
    exp = build_plan(name, env)[0] if complete else None
    if name == "s1n_cure":
        return env.lint_a(rows, exp)
    if name == "t594_docs":
        return env.lint_b(rows, exp)
    return env.lint_c(rows, load_dict(env.ours_path, "the ours spec"), exp)


def today_champion(sym: str):
    import t485_reserve as R
    return R.champion_ref(sym)


def build_plan(name: str, env: Env) -> tuple:
    """(rows, notes, info) of a plan from the files on disk (s1n_cure also returns the local twin spec in info['local'], t590_noswap the ours spec in info['ours'])."""
    if name == "s1n_cure":
        def doc_of(sym, era, par):
            path = S1.local_ref_path(sym, era, par, "pool")
            doc = env.read_doc(path)
            if doc is None:
                raise SystemExit("[T-619] the local parent document %s cannot be read" % rel(path))
            return doc
        rows, notes, info = plan_s1n_cure(env.base, env.fresh_of, env.levp_of, doc_of)
        info["local"] = plan_twin_local(env.base, lambda s: ((read_gz(env.old_twin % s) or {}).get("twin") or {}).get("card"), lambda s: os.path.exists(env.old_twin % s))
        return rows, notes, info
    if name == "t594_docs":
        return plan_t594_docs(env.index_b(), env.read_doc, env.size_of)
    if name == "t590_noswap":
        rows, notes = plan_t590_noswap(env.read_doc)
        return rows, notes, {"ours": plan_ours(env.padded_of, env.flags_now())}
    raise SystemExit("[T-619] unknown plan %r (%s)" % (name, " ".join(PLAN_NAMES)))


def plan_summary(rows: list) -> str:
    """One count per (kind, role or part, arm kind, era, stage), and the number of jobs."""
    by = collections.Counter((r["kind"], r.get("role") or r.get("part") or "-", r.get("arm_kind") or "-", r["era"], r.get("stage")) for r in rows)
    return ", ".join("%s/%s/%s/%s/stage %s %d" % (k + (n,)) for k, n in sorted(by.items(), key=str)) + "; %d jobs" % len(rows)


def cmd_plan(name: str, write: bool, env: Env = None) -> int:
    env = env or Env()
    with env.cards():
        rows, notes, info = build_plan(name, env)
        for n in notes:
            env.out("[T-619] note: " + n[:500])
        env.out("[T-619] plan %s (owner %s): %s" % (name, OWNER[name], plan_summary(rows)))
        env.out("[T-619] info: " + json.dumps(dict((k, v) for k, v in info.items() if k not in ("local", "ours", "table")), sort_keys=True, default=str)[:1500])
        if write:
            path = S1.write_plan(rows, env.plan_path % name)
            env.out("[T-619] plan file %s (sha256 %s)" % (rel(path), S1.file_sha(path)[:16]))
            if name == "s1n_cure":
                S1.write_plan(info["local"], env.local_path)
                env.out("[T-619] local twin spec %s: %s" % (rel(env.local_path), json.dumps(dict((s, sorted(v["arms"])) for s, v in info["local"]["legs"].items()), sort_keys=True)))
            if name == "t590_noswap":
                S1.write_plan(info["ours"], env.ours_path)
                env.out("[T-619] ours spec %s: %d legs, window %s" % (rel(env.ours_path), len(info["ours"]["legs"]), info["ours"]["window"]))
        rep = lint_of(name, env, rows, complete=False) if write else {"problems": [], "warnings": []}
        if write:
            env.out("[T-619] lint of the written plan: %d problems, %d warnings" % (len(rep["problems"]), len(rep["warnings"])))
            for p in rep["problems"][:10]:
                env.out("  PROBLEM " + p)
    return 2 if (write and rep["problems"]) else 0


def cmd_check_plan(name: str, env: Env = None) -> int:
    env = env or Env()
    with env.cards():
        rows = load_rows(env, name)
        rep = lint_of(name, env, rows, complete=True)
        if name == "s1n_cure":
            spec = load_dict(env.local_path, "the local twin spec")
            rep["problems"] = list(rep["problems"]) + a_local_problems(spec, env.base, lambda s: read_gz(env.old_twin % s))
            exp_local = build_plan(name, env)[2]["local"]
            if canon(spec) != canon(exp_local):
                rep["problems"] = list(rep["problems"]) + ["the local twin spec differs from the one the rules give now"]
    env.out("[T-619] plan %s: %s; sha256 %s" % (name, plan_summary(rows), S1.file_sha(env.plan_path % name)[:16]))
    env.out("[T-619] lint: %d problems, %d warnings, %d of %d jobs still to run (the rest have a farm document)" % (len(rep["problems"]), len(rep["warnings"]), rep.get("to_run", 0), rep.get("n", len(rows))))
    for p in rep["problems"][:30]:
        env.out("  PROBLEM " + p)
    for w in rep["warnings"][:10]:
        env.out("  warning " + w)
    return 2 if rep["problems"] else 0


# ============================================================================== the judged mini-run: judges (pure functions over documents)

def judge_doc(tag: str, row: dict, doc, meta, ref_doc, ref_label: str, parent_cfg=None, must_differ: bool = False, same_tape=None) -> dict:
    """The verdict of ONE farm document BY NUMBER, in two parts.  PIPELINE (ok / fail): the document exists, its config_patch is the asked one, the scaled fields hold the asked values, static / driver / swap are
    the asked ones, the champion card and the tape (tick count) are the reference's when the reference names them.  RESULT (not a failure): the cycle lists against the reference (identical or the counts of the cycles
    that differ), the EXPOSURE of the arm (baskets deeper than the changed stop; an identical document with exposure 0 is UNINFORMATIVE).  must_differ: the document is expected NOT to repeat the reference (the static parent
    against the local adaptive parent): identical is then a failure of the route."""
    j = {"tag": tag, "kind": row.get("kind"), "sym": row["sym"], "era": row["era"], "arm": row["arm"], "ok": False, "fail": [], "lines": [], "cmp": None, "identical": None, "exposure": None, "informative": None,
         "ref": ref_label, "wall_s": None, "maxrss_mb": None, "n_cycles": None}
    if doc is None:
        j["fail"].append("no farm document")
        return j
    patch, _arm = W.effective_patch(row["config_patch"], row["arm"], row.get("static"))
    if canon(doc.get("config_patch") or {}) != canon(patch):
        j["fail"].append("the document's config_patch differs from the asked one")
    for f, pv, asked, dv, ratio in S1.held_fields(doc.get("config_patch") or {}, row, parent_cfg):
        okf = dv == asked
        if not okf:
            j["fail"].append("%s: asked %s, the document holds %s" % (f, asked, dv))
        j["lines"].append("    field %-24s parent %-5s asked %-5s document %-5s %s" % (f, pv, asked, dv, "HELD" if okf else "NOT HELD"))
    want_drv = "interleaved" if row.get("interleaved") else "per_side"
    if bool(doc.get("static")) != bool(row.get("static")) or (doc.get("driver") or "per_side") != want_drv or (doc.get("swap") or "on") != row.get("swap", "on"):
        j["fail"].append("static / driver / swap of the document (%s / %s / %s) are not the asked (%s / %s / %s)" % (doc.get("static"), doc.get("driver"), doc.get("swap"), bool(row.get("static")), want_drv, row.get("swap", "on")))
    if row.get("catalog") and (doc.get("catalog") != row["catalog"] or str(doc.get("run_id"))[:8] != str(row.get("run_id"))[:8]):
        j["fail"].append("the document ran on %s/%s, the row names %s/%s" % (doc.get("catalog"), str(doc.get("run_id"))[:8], row["catalog"], str(row["run_id"])[:8]))
    if row.get("old_ticks") is not None and doc.get("ticks") != row["old_ticks"]:
        j["fail"].append("the tape differs: %s ticks against %s in the saved document" % (doc.get("ticks"), row["old_ticks"]))
    if same_tape is not None and doc.get("ticks") != same_tape:
        j["fail"].append("the tape differs: %s ticks against %s in the reference" % (doc.get("ticks"), same_tape))
    cy = cycles_of(doc)
    j["n_cycles"] = len(cy)
    m = meta or {}
    j["wall_s"], j["maxrss_mb"] = m.get("wall_s"), m.get("maxrss_mb")
    if ref_doc is None:
        j["fail"].append("the reference document is not available (%s)" % ref_label)
    else:
        c = compare_cycles(cycles_of(ref_doc), cy)
        j["cmp"] = c
        j["identical"] = c["identical"]
        j["lines"].append("    against %s: %d cycles there, %d here, %d positions differ, %d cycles only there, %d only here, first at %s" % (ref_label, c["n_old"], c["n_new"], c["n_differ"], c["n_only_old"], c["n_only_new"], c["first"]))
        if must_differ and c["identical"]:
            j["fail"].append("the cycles are the reference's: the changed route did not fire")
    if row.get("scaled") and parent_cfg is not None:
        j["exposure"] = exposure_of(doc, parent_cfg, row["scaled"])
        j["informative"] = j["exposure"] > 0
        j["lines"].append("    exposure: %d baskets deeper than the changed stop (%s)" % (j["exposure"], "the arm was exposed to the raised stop" if j["informative"] else "NO basket reached the changed knees: an identical document would be UNINFORMATIVE"))
    j["ok"] = not j["fail"]
    return j


def side_of_direction(d) -> str:
    return "buy" if d == 1 else "sell"


def twin_exposure(cycles: list, knees: dict) -> int:
    """Baskets of a twin that opened the first changed knee of their side (knees = {side: first knee whose lot differs}): the only baskets in which the raised stop CAN change a cycle.  0 means the identity of an
    arm with its base is REACH (the tape never opened the changed knees), not a test of the ladder."""
    return sum(1 for c in cycles if side_of_direction(c.get("direction")) in (knees or {}) and int(c.get("levels") or 0) >= knees[side_of_direction(c.get("direction"))])


def judge_twin(tag: str, arm: str, doc, ref, ref_label: str, knees: dict = None) -> dict:
    """The verdict of one LOCAL twin arm: the pipeline (the document exists, the tape equals the card's tape, the arm's patch is the asked one) and the result against the reference cycle list (identical or the
    cycles that differ, by side and depth, and whether every differing cycle is a basket of a side that reached the first changed knee)."""
    j = {"tag": tag, "kind": "twin", "arm": arm, "ok": False, "fail": [], "lines": [], "cmp": None, "identical": None, "ref": ref_label, "n_cycles": None, "deepest": None, "only_deep": None, "exposure": None, "informative": None}
    if doc is None:
        j["fail"].append("no twin document")
        return j
    if not doc.get("tape_equal"):
        j["fail"].append("the tape of the twin is not the card's tape")
    cy = doc.get("cycles") or []
    j["n_cycles"] = len(cy)
    j["deepest"] = dict((s, deepest(cy, DIRECTION[s])) for s in SIDES)
    if ref is not None:
        c = compare_cycles(ref, cy)
        j["cmp"], j["identical"] = c, c["identical"]
        j["lines"].append("    against %s: %d cycles there, %d here, %d positions differ, %d only there, %d only here, first at %s" % (ref_label, c["n_old"], c["n_new"], c["n_differ"], c["n_only_old"], c["n_only_new"], c["first"]))
        if knees:
            differing = c["only_old"] + c["only_new"]
            deep = [x for x in differing if side_of_direction(x.get("direction")) in knees and int(x.get("levels") or 0) >= knees[side_of_direction(x.get("direction"))]]
            j["only_deep"] = (len(deep) == len(differing))
            j["lines"].append("    differing cycles: %d, of them baskets that opened the first changed knee of their side (%s): %d" % (len(differing), ", ".join("%s knee %d" % kv for kv in sorted(knees.items())), len(deep)))
            j["exposure"] = twin_exposure(ref, knees)
            j["informative"] = j["exposure"] > 0
            j["lines"].append("    exposure: %d baskets of the reference opened the first changed knee (%s)" % (j["exposure"], "the arm was exposed to the raised stop" if j["informative"] else "REACH: an identity here says nothing about the arithmetic of the ladder"))
    j["lines"].append("    deepest basket: buy %d levels, sell %d levels; %d cycles, closed profit %.2f, open cycles %d (profit %.2f)" % (j["deepest"]["buy"], j["deepest"]["sell"], len(cy), closed_sum(cy), sum(1 for c in cy if not c.get("closed")), open_sum(cy)))
    j["ok"] = not j["fail"]
    return j


def judge_ours(sym: str, facts: dict, ctrl: dict, flags_noswap: list, flags_full: list, fps: dict, core_local: str) -> dict:
    """The verdict of the ours swap-off card: the card exists with cycles, its worker flags are the control's minus the swap switch, its input fingerprint is the asked one and the control's is the champion of today,
    the tape / pad / window equal the control's, the core is the local and the predicted one, no stop-out; the RESULT lines: cycles against the control, closed profit of both."""
    j = {"tag": "C2", "kind": "ours", "sym": sym, "ok": False, "fail": [], "lines": [], "cmp": None, "identical": None, "n_cycles": None}
    if not facts or not facts.get("n_cycles"):
        j["fail"].append("no card with cycles")
        return j
    j["n_cycles"] = facts["n_cycles"]
    if facts["flags"] != flags_noswap:
        j["fail"].append("the worker flags of the card %s are not the control's minus %s" % (facts["flags"], NO_SWAP_FLAG))
    if NO_SWAP_FLAG in facts["flags"]:
        j["fail"].append("the card still carries %s" % NO_SWAP_FLAG)
    if facts["fp"] != fps["asked"]:
        j["fail"].append("the input fingerprint of the card is not the padded champion with the no-swap flags")
    if ctrl.get("fp") != fps["ctrl"]:
        j["fail"].append("the control card is not the champion of today (input fingerprint differs)")
    if facts["fp"] == ctrl.get("fp"):
        j["fail"].append("the card has the control's input fingerprint: the flag change was not applied")
    for k, label in (("tick_count", "tick count"), ("tick_sha", "tick-cache sha256"), ("pad", "spread pad"), ("window", "window")):
        if facts[k] != ctrl.get(k):
            j["fail"].append("%s differs from the control's (%s against %s)" % (label, facts[k], ctrl.get(k)))
    if facts["core"] != core_local or facts["core"] != EXPECT_CORE:
        j["fail"].append("core of the card %s, local %s, predicted %s" % (facts["core"], core_local, EXPECT_CORE))
    if facts["stopped_out"]:
        j["fail"].append("the card was stopped out")
    import t616_ours_combo as OC
    d = OC.diff_digests(facts["digests"], ctrl["digests"])
    j["cmp"], j["identical"] = d, d["n_differ"] == 0
    j["lines"].append("    against the swap-on control: %d cycles here, %d there, %d positions differ in some number (the profit of a cycle carries the swap), first at %s" % (d["n_a"], d["n_b"], d["n_differ"], d["first"]))
    if facts.get("struct") is not None and ctrl.get("struct") is not None:
        st = OC.diff_digests(facts["struct"], ctrl["struct"])
        j["struct"] = st["n_differ"]
        j["identical"] = st["n_differ"] == 0                       # swap changes the MONEY of a cycle: the RESULT line asks about its entries, exits and knees
        j["lines"].append("    STRUCTURE of the cycles (direction, levels, open and close time; no money): %d positions differ, first at %s (swap does not move entries except through margin and stop-out)" % (st["n_differ"], st["first"]))
    j["ok"] = not j["fail"]
    return j


# ============================================================================== the judged mini-run: pickers

def pick_a(rows: list) -> list:
    """[(tag, row, why)] of the farm part of the mini-run of s1n_cure: A1 the first drop row (the largest exposure), A2 the static parent and A3 the static mdp arm of the first flat pair."""
    drop = [r for r in rows if r.get("part") == "drop"]
    flat_par = [r for r in rows if r.get("part") == "flat" and r.get("arm_kind") == "par"]
    if not drop or not flat_par:
        raise SystemExit("[T-619] the plan holds no drop row or no flat pair")
    par = flat_par[0]
    arm = [r for r in rows if r.get("part") == "flat" and r.get("arm_kind") == "mdp" and r["sym"] == par["sym"] and r.get("parent") == par["arm"]]
    if len(arm) != 1:
        raise SystemExit("[T-619] the static arm of %s %s is not in the plan exactly once" % (par["sym"], par["arm"]))
    return [("A1", drop[0], "A1 adaptive mdp arm of the dropped parent with the largest exposure (%s baskets deeper than the raised stop in the local parent)" % drop[0].get("exposure")),
            ("A2", par, "A2 static PARENT of the first static-flat pair (the reference of A3; it must differ from the local adaptive parent: the static route fires)"),
            ("A3", arm[0], "A3 static mdp arm of the same parent (predicted identical to A2)")]


def pick_b(rows: list) -> list:
    """The mini-run of t594_docs: the early ARM document with the most cycles in the saved version (the largest exposure to the idle-align footprint of T-523 R1), and the noop control of the same leg and era."""
    arms = [r for r in rows if r.get("role") == "arm" and r["era"] == "early"]
    if not arms:
        raise SystemExit("[T-619] the plan holds no early arm document")
    top = max(arms, key=lambda r: (r.get("old_cycles") or 0, -rows.index(r)))              # rank:ok - the cell most exposed to the footprint: a mechanics check, not a performance ranking
    ctl = [r for r in rows if r.get("role") == "control" and r["sym"] == top["sym"] and r["era"] == top["era"]]
    if len(ctl) != 1:
        raise SystemExit("[T-619] the control of %s %s is not in the plan exactly once" % (top["sym"], top["era"]))
    return [("B1", top, "B1 the early arm document with the most cycles (%s cycles saved): %s %s" % (top.get("old_cycles"), top["sym"], top["arm"])),
            ("B2", ctl[0], "B2 the noop control of the same leg and era (the same-core comparator of B1's verdict)")]


def pick_c(rows: list, ours: dict) -> tuple:
    """(the parity row, the leg of the ours card): the parity row of the plan and the first leg of the ours spec in the order of the plan (USDCAD, the shortest run)."""
    if not rows:
        raise SystemExit("[T-619] the plan holds no parity row")
    legs = ours.get("legs") or {}
    sym = rows[0]["sym"] if rows[0]["sym"] in legs else sorted(legs)[0]
    return rows[0], sym


# ============================================================================== the judged mini-run: flows

MINI_PRED = ("PREDICTION OF THE MINI-RUN (in this script before the first job, written 25.10 by date): every job finishes with a document; every patched field in a document's config_patch equals the asked value; the static / "
             "driver / swap switches are the asked ones; every document of the history path stands on its own champion card and tape (tick count equal to the saved document's); the farm core_sha256[:8] equals the local one and both are "
             "41c36b9f; every job starts with MemAvailable of at least 70 GB.  The numbered predictions (50)-(59) are the results of the jobs, judged by their text, not part of the pipeline verdict.")


def doc_and_meta(row: dict) -> tuple:
    path = S1.farm_path(row)
    doc = S1.read_doc_or_none(path)
    meta = None
    try:
        with io.open(path + ".meta.json", encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        pass
    return path, doc, meta


def save_result(env: Env, name: str, res: dict) -> None:
    os.makedirs(os.path.dirname(env.result_path % name), exist_ok=True)
    tmp = (env.result_path % name) + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1, sort_keys=True, default=str)
    os.replace(tmp, env.result_path % name)


def gates(env: Env) -> int:
    """0 when the local core is the predicted one and the farm code equals this tree; else 4."""
    core = env.local_core()
    if core != EXPECT_CORE:
        env.out("[T-619] REFUSED: the local core is %s, the prediction names %s" % (core, EXPECT_CORE))
        return 4
    rc = (env.check_code or T14.cmd_check_code)()
    if rc != 0:
        env.out("[T-619] REFUSED: --check-code of t614_farm_hist exited %s (the farm code differs from this tree)" % rc)
        return 4
    return 0


def state_key(env: Env, name: str) -> str:
    """The key under which the memory readings of a mini-run are kept: the readings of an earlier invocation survive while the plan file is the same."""
    return "%s/%s" % (name, S1.file_sha(env.plan_path % name)[:8])


def farm_flow(env: Env, picked: list, name: str, wait_hours: float) -> tuple:
    """The farm jobs of a mini-run ONE AT A TIME (each started only with MemAvailable of at least 70 GB, a document already written is not started again): (rc_by_tag, mem by tag)."""
    farm = env.get_farm()
    key = state_key(env, name)

    def run_job(r):
        return V.with_retry(lambda: env.run_jobs(env.jobs_of(name, [r]), env.out), sleep=env.sleep, out=env.out)
    rc_by_tag = V.mini_flow(picked, farm, run_job, lambda f: env.wait_for_memory(f, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out), out=env.out,
                            done_fn=lambda r: bool(env.written(env.jobs_of(name, [r])[0])), on_start=lambda t, g: V.merge_mem_state(env.state_path % name, key, {t: g}))
    mem = V.merge_mem_state(env.state_path % name, key, dict((t, g) for t, _rc, g in rc_by_tag))
    return rc_by_tag, mem


def mini_exit(rc_by_tag: list, results: list, core_ok: bool) -> int:
    """0 only when every job ran (rc 0), every judged job passed and the farm core is the local one."""
    return 0 if (rc_by_tag is not None and all(rc == 0 for _t, rc, _g in rc_by_tag) and all(r["ok"] for r in results) and core_ok) else 1


def core_check(env: Env) -> tuple:
    local = env.local_core()
    return V.core_line(local, env.core_of_farm(env.get_farm()))


def parent_cfg_of(env: Env, row: dict) -> dict:
    par = row.get("parent") or (row["arm"] if row.get("arm_kind") == "par" else None)
    cfg = dict(env.base(row["sym"]))
    if par:
        cfg.update(env.fresh_of(row["sym"])["patch"][par])
    return cfg


def mini_a(env: Env, dry: bool, wait_hours: float) -> int:
    rows = load_rows(env, "s1n_cure")
    spec = load_dict(env.local_path, "the local twin spec")
    picked = pick_a(rows)
    rep = env.lint_a(rows)
    env.out("[T-619] mini-run s1n_cure: farm %s, local twin arms %s; lint %d problems" % (", ".join(t for t, _r, _w in picked), json.dumps(dict((s, sorted(v["arms"])) for s, v in spec["legs"].items())), len(rep["problems"])))
    for p in rep["problems"]:
        env.out("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    if dry:
        for t, r, w in picked:
            env.out("  %s %s %s %s patch %s -- %s" % (t, r["sym"], r["era"], r["arm"], json.dumps(r["config_patch"], sort_keys=True)[:160], w))
        return 0
    rc = gates(env)
    if rc:
        return rc
    rc_by_tag, mem = farm_flow(env, picked, "s1n_cure", wait_hours)
    core_ok, core_text = core_check(env)
    results, docs = [], {}
    for tag, r, why in picked:
        path, doc, meta = env.doc_and_meta(r)
        docs[tag] = doc
        cfg = parent_cfg_of(env, r)
        par = r.get("parent") or r["arm"]
        local_parent = env.read_doc(S1.local_ref_path(r["sym"], r["era"], par, "pool"))
        if tag == "A1":
            ref, label, must = local_parent, "the local f_ parent (adaptive)", False
        elif tag == "A2":
            ref, label, must = local_parent, "the local ADAPTIVE document of the same parent (the other route)", True
        else:
            ref, label, must = docs.get("A2"), "the farm static parent A2", False
        j = judge_doc(tag, r, doc, meta, ref, label, parent_cfg=cfg, must_differ=must)
        j["why"], j["mem"] = why, mem.get(tag)
        results.append(j)
    allr = results + mini_twin(env, spec)
    ok_all = mini_exit(rc_by_tag, allr, core_ok)
    save_result(env, "s1n_cure", {"plan": "s1n_cure", "when": time.strftime("%d.%m.%Y %H:%M"), "results": allr, "core": core_text, "core_ok": core_ok, "mem": mem, "rc": ok_all, "tree": env.tree_digest(),
                                  "plan_sha": S1.file_sha(env.plan_path % "s1n_cure")[:12], "md5": script_md5()})
    for j in allr:
        env.out("%s %s: %s%s" % (j["tag"], j.get("arm"), "PASS" if j["ok"] else "FAIL", "" if j["ok"] else " (%s)" % "; ".join(j["fail"])[:300]))
        for ln in j["lines"]:
            env.out(ln)
    env.out("  " + core_text)
    return ok_all


def mini_twin(env: Env, spec: dict) -> list:
    """The LOCAL part of the mini-run of s1n_cure: every arm of every twin leg of the spec, ONE AT A TIME behind scripts/heavy_gate.py (the base arm first: its parity with the saved twin is item (52))."""
    results = []
    for sym, leg in sorted(spec["legs"].items()):
        order = ["base"] + [a for a in sorted(leg["arms"]) if a != "base"]
        docs = {}
        for i, arm in enumerate(order):
            path = os.path.join(env.twin_catalog % sym, arm + ".json.gz")
            doc = read_gz(path)
            if doc is None:
                if not env.heavy_wait("t619 twin %s %s" % (sym, arm), env.out):
                    env.out("[T-619] the local machine stayed busy: twin %s %s not started" % (sym, arm))
                    continue
                doc = run_twin_arm(env, sym, arm, leg["arms"][arm], leg, path)
            docs[arm] = doc
            saved = read_gz(env.old_twin % sym)
            saved_cy = ((saved or {}).get("payload") or {}).get("cycles")
            tag = "L%d" % (i + 1)
            if arm == "base":
                j = judge_twin(tag, arm, doc, saved_cy, "the saved twin of 11.10 (%s)" % rel(env.old_twin % sym))
            else:
                base_cy = (docs.get("base") or {}).get("cycles")
                j = judge_twin(tag, arm, doc, base_cy, "the base twin of today (this core)", knees=leg.get("first_knee") if arm != "base" else None)
            j["sym"], j["why"] = sym, "local static twin of %s, arm %s, patch %s" % (sym, arm, json.dumps(leg["arms"][arm], sort_keys=True))
            results.append(j)
    return results


def run_twin_arm(env: Env, sym: str, arm: str, patch: dict, leg: dict, path: str) -> dict:
    """ONE local twin arm: the CARD's own pipeline with the schedule off and the patch laid over the card config; the document keeps the cycles, the tape identity and the timings."""
    card_path = os.path.join(ROOT, leg["card"]) if not os.path.isabs(leg["card"]) else leg["card"]
    card_doc, flags_doc, window, ct = env.card_pair(card_path, sym)
    champ = env.base(sym)
    for f in sorted(f for f in champ if f.startswith(STOP + "_")):
        if card_doc["config"].get(f) != champ.get(f):
            raise SystemExit("[T-619] the twin card %s carries %s = %s, the champion of today has %s: the patch would be laid over another set" % (leg["card"], f, card_doc["config"].get(f), champ.get(f)))
    card2 = dict(card_doc, config=dict(card_doc["config"], **patch))
    t0 = env.clock()
    res = env.trial(card2, sym, window, flags_doc)
    equal = res["tick_count"] == ct.get("ticks") and (not ct.get("sha") or res.get("tick_sha") == ct.get("sha"))
    doc = {"study": "t619_twin", "pair": sym, "arm": arm, "patch": dict(patch), "window": [window[0].strftime("%Y-%m-%d"), window[1].strftime("%Y-%m-%d")], "tick_count": res["tick_count"], "tick_sha": res.get("tick_sha"),
           "tape_equal": bool(equal), "card": leg["card"], "engine_seconds": res.get("engine_seconds"), "peak_memory_mb": res.get("peak_memory_mb"), "wall_s": round(env.clock() - t0, 1), "core": env.local_core(),
           "made": time.strftime("%d.%m.%Y %H:%M"), "script": "scripts/t619_small_debts.py", "cycles": res["cycles"]}
    write_gz(path, doc)
    env.out("[T-619] twin %s %s: %d cycles, tape equal %s, %.0f s, peak %s MB -> %s" % (sym, arm, len(res["cycles"]), equal, doc["wall_s"], doc["peak_memory_mb"], rel(path)))
    return doc


def mini_b(env: Env, dry: bool, wait_hours: float) -> int:
    rows = load_rows(env, "t594_docs")
    picked = pick_b(rows)
    rep = env.lint_b(rows)
    env.out("[T-619] mini-run t594_docs: %s; lint %d problems, %d warnings" % (", ".join(t for t, _r, _w in picked), len(rep["problems"]), len(rep["warnings"])))
    for p in rep["problems"]:
        env.out("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    if dry:
        for t, r, w in picked:
            env.out("  %s %s %s %s patch %s -- %s" % (t, r["sym"], r["era"], r["arm"], json.dumps(r["config_patch"], sort_keys=True)[:160], w))
        return 0
    rc = gates(env)
    if rc:
        return rc
    rc_by_tag, mem = farm_flow(env, picked, "t594_docs", wait_hours)
    core_ok, core_text = core_check(env)
    results = []
    for tag, r, why in picked:
        path, doc, meta = env.doc_and_meta(r)
        old = env.read_doc(os.path.join(ROOT, r["old"]))
        j = judge_doc(tag, r, doc, meta, old, "the saved document of 02.10 / 13.10 (%s)" % r["old"])
        j["why"], j["mem"] = why, mem.get(tag)
        results.append(j)
    ok_all = mini_exit(rc_by_tag, results, core_ok)
    save_result(env, "t594_docs", {"plan": "t594_docs", "when": time.strftime("%d.%m.%Y %H:%M"), "results": results, "core": core_text, "core_ok": core_ok, "mem": mem, "rc": ok_all, "tree": env.tree_digest(),
                                   "plan_sha": S1.file_sha(env.plan_path % "t594_docs")[:12], "md5": script_md5()})
    for j in results:
        env.out("%s %s %s %s: %s%s" % (j["tag"], j["sym"], j["era"], j["arm"], "PASS" if j["ok"] else "FAIL", "" if j["ok"] else " (%s)" % "; ".join(j["fail"])[:300]))
        for ln in j["lines"]:
            env.out(ln)
    env.out("  " + core_text)
    return ok_all


def struct_digests(cycles: list) -> list:
    """12 hex characters per cycle of its STRUCTURE (direction, levels, open and close time), without the profit: swap changes the money of a cycle and leaves its entries and exits as they were."""
    return [hashlib.md5(canon([c.get("direction"), c.get("levels"), c.get("open_time"), c.get("close_time")]).encode("utf-8")).hexdigest()[:12] for c in cycles]


def ours_facts(env: Env, path: str) -> dict:
    """card_facts of an ours card (t616_ours_combo) plus the structure digests of its cycles; None without a path or a file."""
    import t616_ours_combo as OC
    if not (path and os.path.exists(path)):
        return None
    card = env.read_card(path)
    facts = OC.card_facts(card)
    facts["struct"] = struct_digests(((card or {}).get("payload") or {}).get("cycles") or [])
    return facts


def ours_card_path(env: Env, sym: str):
    for ext in (".json", ".json.gz"):
        p = os.path.join(env.noswap_catalog, sym, "noswap" + ext)
        if os.path.exists(p):
            return p
    return None


def run_ours_leg(env: Env, sym: str, wait_hours: float) -> tuple:
    """One dispatch of the swap-off card of one leg (resumable: a card that exists is skipped by the dispatch).  Returns (ok, failures)."""
    ours = load_dict(env.ours_path, "the ours spec")
    cfg = env.padded_of(sym)
    cat = os.path.join(env.noswap_catalog, sym)
    res, fail = V.with_retry(lambda: env.dispatch(sym, {"noswap": cfg}, ours["flags"], cat, env.out), sleep=env.sleep, out=env.out)
    miss = ours_card_path(env, sym) is None
    return (not fail and not miss), dict(fail, **({"noswap": "no card after the dispatch"} if miss and "noswap" not in fail else {}))


def mini_c(env: Env, dry: bool, wait_hours: float) -> int:
    rows = load_rows(env, "t590_noswap")
    ours = load_dict(env.ours_path, "the ours spec")
    prow, sym = pick_c(rows, ours)
    rep = env.lint_c(rows, ours)
    env.out("[T-619] mini-run t590_noswap: C1 the swap-off parity job %s %s, C2 the ours card %s; lint %d problems, %d warnings" % (prow["sym"], prow["era"], sym, len(rep["problems"]), len(rep["warnings"])))
    for p in rep["problems"]:
        env.out("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    if dry:
        return 0
    rc = gates(env)
    if rc:
        return rc
    picked = [("C1", prow, "C1 the saved swap-off document %s %s re-run on the farm path with swap off" % (prow["sym"], prow["era"]))]
    rc_by_tag, mem = farm_flow(env, picked, "t590_noswap", wait_hours)
    core_ok, core_text = core_check(env)
    path, doc, meta = env.doc_and_meta(prow)
    old = env.read_doc(os.path.join(ROOT, prow["old"]))
    j1 = judge_doc("C1", prow, doc, meta, old, "the saved swap-off document of T-532 (%s)" % prow["old"])
    j1["why"], j1["mem"] = picked[0][2], mem.get("C1")
    results = [j1]
    mem_gb = None
    if ours_card_path(env, sym) is None:
        ok, mem_gb = env.wait_for_memory(env.get_farm(), MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
        if not ok:
            env.out("[T-619] C2 not started: MemAvailable %s GB" % _f(mem_gb, "%.1f"))
            rc_by_tag = list(rc_by_tag) + [("C2", None, mem_gb)]
        else:
            V.merge_mem_state(env.state_path % "t590_noswap", state_key(env, "t590_noswap"), {"C2": mem_gb})
            env.out("[T-619] C2 starts (ours card %s, swap off) with MemAvailable %.1f GB" % (sym, mem_gb))
            ok2, fail = run_ours_leg(env, sym, wait_hours)
            rc_by_tag = list(rc_by_tag) + [("C2", 0 if ok2 else 2, mem_gb)]
            if not ok2:
                env.out("[T-619] C2 FAILED: %s" % "; ".join("%s: %s" % (k, str(v)[:160]) for k, v in sorted(fail.items())))
    if ours_card_path(env, sym):
        flags_full = env.flags_now()
        pad = env.padded_of(sym)
        fps = {"asked": env.fp_fn(sym, pad, noswap_flags(flags_full)), "ctrl": env.fp_fn(sym, pad, flags_full)}
        facts = ours_facts(env, ours_card_path(env, sym))
        ctrl = ours_facts(env, os.path.join(env.control_catalog, sym, "champion.json")) or {}
        j2 = judge_ours(sym, facts, ctrl, noswap_flags(flags_full), flags_full, fps, env.local_core())
        j2["why"], j2["mem"] = "C2 the ours card of %s with the control's worker flags minus %s" % (sym, NO_SWAP_FLAG), mem_gb
        results.append(j2)
    ok_all = mini_exit(rc_by_tag, results, core_ok) if len(results) == 2 else 1
    save_result(env, "t590_noswap", {"plan": "t590_noswap", "when": time.strftime("%d.%m.%Y %H:%M"), "results": results, "core": core_text, "core_ok": core_ok, "mem": mem, "rc": ok_all, "tree": env.tree_digest(),
                                     "plan_sha": S1.file_sha(env.plan_path % "t590_noswap")[:12], "md5": script_md5()})
    for j in results:
        env.out("%s: %s%s" % (j["tag"], "PASS" if j["ok"] else "FAIL", "" if j["ok"] else " (%s)" % "; ".join(j["fail"])[:300]))
        for ln in j["lines"]:
            env.out(ln)
    env.out("  " + core_text)
    return ok_all


def cmd_mini(name: str, dry: bool = False, wait_hours: float = MINI_WAIT_H, env: Env = None) -> int:
    env = env or Env()
    with env.cards():
        return {"s1n_cure": mini_a, "t594_docs": mini_b, "t590_noswap": mini_c}[name](env, dry, wait_hours)


# ============================================================================== the launchers (the duty session's)

def cmd_launch(name: str, stage=None, era=None, dry: bool = False, min_gb: float = MIN_AVAIL_GB, wait_hours: float = 0.0, env: Env = None, launcher=None) -> int:
    """t613_stage1.launch for a plan with this module's lint (and jobs): refuses (exit 3) unless the farm shows `min_gb` GB MemAvailable within `wait_hours`; the launcher itself refuses unless check-code exits 0
    and the lint is clean, and sizes the fleet by the memory it finds."""
    env = env or Env()
    if name == "t590_noswap" and not dry:
        env.out("[T-619] t590_noswap has ONE farm row (the parity job); the ours cards go through --run-ours")
    farm = env.get_farm()
    ok, gb = env.wait_for_memory(farm, min_gb, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
    if not ok:
        env.out("[T-619] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs; try again later or pass --wait-hours" % (_f(gb, "%.1f"), min_gb))
        return 3
    env.out("[T-619] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, min_gb))
    hooks = {"lint": lambda rows: lint_of(name, env, rows, complete=False)}
    if name != "s1n_cure":
        hooks["make_jobs"] = b_jobs
    ctx = widened(subs=(SUB_A, SUB_B, SUB_C), pairs=B_LEGS)
    with ctx:
        return (launcher or S1.launch)(env.plan_path % name, stage, era, farm=farm, dry=dry, hooks=hooks)


def cmd_run_ours(legs_sel=None, dry: bool = False, wait_hours: float = 6.0, env: Env = None) -> int:
    """The ours swap-off cards, leg by leg (the duty session's): each leg started only with MemAvailable of 70 GB, resumable by key."""
    env = env or Env()
    ours = load_dict(env.ours_path, "the ours spec")
    rows = load_rows(env, "t590_noswap")
    rep = env.lint_c(rows, ours)
    for p in rep["problems"]:
        env.out("[T-619] PROBLEM: " + p)
    if rep["problems"]:
        return 2
    todo = [s for s in C_LEGS if (not legs_sel or s in legs_sel) and ours_card_path(env, s) is None]
    env.out("[T-619] run-ours: %d legs without a card: %s" % (len(todo), ",".join(todo) or "none"))
    if dry or not todo:
        return 0
    rc = gates(env)
    if rc:
        return rc
    failed = []
    for sym in todo:
        ok, gb = env.wait_for_memory(env.get_farm(), MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
        if not ok:
            env.out("[T-619] REFUSED: MemAvailable %s GB is under %.0f GB; leg %s not started (a second --run-ours resumes by key)" % (_f(gb, "%.1f"), MIN_AVAIL_GB, sym))
            return 3
        env.out("[T-619] leg %s starts with MemAvailable %.1f GB" % (sym, gb))
        ok2, fail = run_ours_leg(env, sym, wait_hours)
        if not ok2:
            env.out("[T-619] leg %s FAILED: %s" % (sym, "; ".join("%s: %s" % (k, str(v)[:160]) for k, v in sorted(fail.items()))))
            failed.append(sym)
    return 2 if failed else 0


def cmd_run_twin(arms_sel=None, dry: bool = False, env: Env = None) -> int:
    """The local twin arms of s1n_cure A3 (the duty session's), one at a time behind heavy_gate; an arm whose document exists is skipped."""
    env = env or Env()
    spec = load_dict(env.local_path, "the local twin spec")
    todo = [(s, a) for s, leg in sorted(spec["legs"].items()) for a in ["base"] + sorted(x for x in leg["arms"] if x != "base") if (not arms_sel or a in arms_sel) and read_gz(os.path.join(env.twin_catalog % s, a + ".json.gz")) is None]
    env.out("[T-619] run-twin: %d arms without a document: %s" % (len(todo), ", ".join("%s %s" % x for x in todo) or "none"))
    if dry:
        return 0
    for sym, arm in todo:
        if not env.heavy_wait("t619 twin %s %s" % (sym, arm), env.out):
            env.out("[T-619] the local machine stayed busy: %s %s not started" % (sym, arm))
            return 3
        run_twin_arm(env, sym, arm, spec["legs"][sym]["arms"][arm], spec["legs"][sym], os.path.join(env.twin_catalog % sym, arm + ".json.gz"))
    return 0


def cmd_progress(env: Env = None) -> int:
    env = env or Env()
    with env.cards():
        for name in PLAN_NAMES:
            p = env.plan_path % name
            if not os.path.exists(p):
                env.out("[T-619] %s: no plan file %s" % (name, rel(p)))
                continue
            rows = S1.load_plan(p)
            jobs = env.jobs_of(name, rows)
            n = sum(1 for j in jobs if env.written(j))
            env.out("[T-619] %s: %d of %d farm documents written (%s)" % (name, n, len(jobs), plan_summary(rows)))
        if os.path.exists(env.local_path):
            spec = load_dict(env.local_path, "")
            have = [(s, a) for s, leg in spec["legs"].items() for a in leg["arms"] if read_gz(os.path.join(env.twin_catalog % s, a + ".json.gz")) is not None]
            env.out("[T-619] s1n_cure local twin arms present: %d of %d" % (len(have), sum(len(leg["arms"]) for leg in spec["legs"].values())))
        if os.path.exists(env.ours_path):
            ours = load_dict(env.ours_path, "")
            env.out("[T-619] t590_noswap ours cards present: %d of %d" % (sum(1 for s in ours["legs"] if ours_card_path(env, s)), len(ours["legs"])))
    return 0


# ============================================================================== the scorers: statistics (pure functions over records) and the readers that feed them

def word(h) -> str:
    return {True: "HIT", False: "MISS", None: "INCOMPLETE"}[h]


def money_diff(arm_u, ref_u) -> dict:
    """The paired money of a unit against its reference as DIFFERENCES: closed profit, end mark, income, floor ratio of the two floors (positive both), trades ratio."""
    if not arm_u or not ref_u or arm_u.get("income") is None or ref_u.get("income") is None:
        return {"d_closed": None, "d_endmark": None, "d_income": None, "floor_x": None, "trades_x": None}
    return {"d_closed": arm_u["closed"] - ref_u["closed"], "d_endmark": arm_u["endmark"] - ref_u["endmark"], "d_income": arm_u["income"] - ref_u["income"],
            "floor_x": S1.ratio_of(arm_u["floor"], ref_u["floor"]), "trades_x": S1.ratio_of(arm_u["trades"], ref_u["trades"])}


def fmt_money(m: dict) -> str:
    if m["d_income"] is None:
        return "money n/a"
    return "d closed %+.0f, d end mark %+.0f, d income %+.0f, floor x%s, trades x%s" % (m["d_closed"], m["d_endmark"], m["d_income"], _f(m["floor_x"], "%.3f"), _f(m["trades_x"], "%.3f"))


# ---- A ------------------------------------------------------------------------------------------------------------------

def a_result(label: str, arm_doc, ref_doc, arm_u, ref_u, parent_cfg, scaled, tag: str) -> dict:
    """One cure comparison: the cycle lists of an arm document against its reference, the exposure of the arm, the paired money.  None documents give an INCOMPLETE record (cmp None)."""
    r = {"label": label, "tag": tag, "have": arm_doc is not None and ref_doc is not None, "cmp": None, "exposure": None, "money": money_diff(arm_u, ref_u), "n_arm": len(cycles_of(arm_doc)) if arm_doc else None,
         "n_ref": len(cycles_of(ref_doc)) if ref_doc else None}
    if r["have"]:
        r["cmp"] = compare_cycles(cycles_of(ref_doc), cycles_of(arm_doc))
        r["exposure"] = exposure_of(arm_doc, parent_cfg, scaled) if scaled else None
    return r


def cure_word(rs: list, need: int) -> tuple:
    """(hit, why) of an identity claim over `need` comparisons: HIT only when all `need` are present, identical and informative (exposure > 0); None (INCOMPLETE) when one is missing; False on a difference
    or on an uninformative identity."""
    have = [r for r in rs if r["have"]]
    if len(have) < need:
        return None, "%d of %d comparisons have their documents" % (len(have), need)
    bad = [r for r in have if not r["cmp"]["identical"]]
    if bad:
        return False, "%d of %d differ (%s)" % (len(bad), need, "; ".join("%s: %d cycles only in the reference, %d only in the arm" % (r["label"], r["cmp"]["n_only_old"], r["cmp"]["n_only_new"]) for r in bad))
    unin = [r for r in have if not (r["exposure"] or 0) > 0]
    if unin:
        return False, "identical but UNINFORMATIVE: %s reached no changed knee" % ", ".join(r["label"] for r in unin)
    return True, "%d of %d identical, exposure %s" % (need, need, ", ".join(str(r["exposure"]) for r in have))


def twin_word(drop: dict) -> str:
    return "n/a" if drop is None else ("identical" if drop["identical"] else "%d cycles only in the reference, %d only in the arm" % (drop["n_only_old"], drop["n_only_new"]))


def score_a_items(a1: list, a2: list, twin_docs: dict, saved_cycles, knees: dict) -> dict:
    """Predictions (50)-(53): {n: (hit, why)}.  twin_docs = {arm: twin document or None}; saved_cycles = the cycle rows of the saved twin; knees = {side: first changed knee}."""
    items = {50: cure_word(a1, 2), 51: cure_word(a2, 2)}
    base = (twin_docs or {}).get("base")
    if base is None or saved_cycles is None:
        items[52] = (None, "the base twin or the saved twin is missing")
    else:
        c = compare_cycles(saved_cycles, base["cycles"])
        items[52] = (c["identical"], "base twin %d cycles against %d saved: %s" % (len(base["cycles"]), len(saved_cycles), twin_word(c)))
    arm = (twin_docs or {}).get("sell_up") or (twin_docs or {}).get("buy_up")
    if base is None or arm is None:
        items[53] = (None, "the base twin or the sell-up twin is missing")
    else:
        c = compare_cycles(base["cycles"], arm["cycles"])
        differing = c["only_old"] + c["only_new"]
        deep = [x for x in differing if side_of_direction(x.get("direction")) in knees and int(x.get("levels") or 0) >= knees[side_of_direction(x.get("direction"))]]
        expo = twin_exposure(base["cycles"], knees)
        items[53] = (c["identical"], "%s; deepest basket of the base twin: buy %d, sell %d levels; first changed knee %s; differing cycles %d, of them at or beyond that knee %d; exposure of the base twin %d%s" % (
            twin_word(c), deepest(base["cycles"], 1), deepest(base["cycles"], -1), json.dumps(knees, sort_keys=True), len(differing), len(deep), expo,
            " (UNINFORMATIVE: no basket reached the changed knee, the identity is REACH and not a test of the ladder arithmetic)" if (expo == 0 and c["identical"]) else ""))
    return items


def render_a(res: dict, info: dict) -> str:
    """The score report of s1n_cure."""
    L = ["T-619 s1n_cure: THE CURE OF THE BY-CONSTRUCTION STATEMENTS OF S1n (owner T-616; docs/reports/T616_dropfix_reader_recount.txt section 12e)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_small_debts.py --score s1n_cure` from the farm documents logs/t614_farm_pool/s1nc, the local parent documents logs/t485_hist/pool, the twin documents run_catalog/T619_TWIN_NZDCHF "
         "and the saved twin run_catalog/T556_TWINC_NZDCHF; plan logs/t619/plan_s1n_cure.json (sha256 %s); script md5 %s; no engine run by the scorer." % (PROV, info["when"], info["plan_sha"], info["md5"]),
         "",
         "POPULATION. A1 = 2 of the %d parents the corrected drop rule DROPPED; A2 = 2 of the %d static-flat parents; picked by the PICK RULE (the early parent with the most baskets deeper than the raised stop in its local adaptive document, "
         "one per pair, the two largest; A2 never takes an A1 parent): A1 %s; A2 %s (the third number of a pick is its PICK SCORE, counted on the local ADAPTIVE parent document).  This is a SELECTED subset by construction (the most exposed parents, the strongest test of 'would not move'); the other %d dropped and %d static-flat "
         "parents stay mechanism (DEBT, owner T-616)." % (info["n_dropped"], info["n_flat"], info["drop"], info["flat"], info["n_dropped"] - 2, info["n_flat"] - 2),
         ""]
    L.append("TABLE A1 / A2 (an arm against its reference on the SAME window; money as DIFFERENCES, floor a ratio of two positive floors, trades a ratio):")
    L.append("  %-3s %-7s %-12s %-12s %7s %7s %6s %9s %9s  %s" % ("tag", "leg", "arm", "reference", "cyc ref", "cyc arm", "diff", "only ref", "only arm", "arm exposure (pick score) | money"))
    pick_score = {}
    for tag_, lst_ in (("A1", info.get("drop") or []), ("A2", info.get("flat") or [])):
        for p_ in lst_:
            pick_score[(tag_, p_[0])] = p_[2]
    for r in res["rows"]:
        c = r["cmp"]
        L.append("  %-3s %-7s %-12s %-12s %7s %7s %6s %9s %9s  %s (%s) | %s" % (r["tag"], r["sym"], r["arm"], r["ref"], num(r["n_ref"]), num(r["n_arm"]), "n/a" if c is None else c["n_differ"],
                                                                    "n/a" if c is None else c["n_only_old"], "n/a" if c is None else c["n_only_new"], num(r["exposure"]), num(pick_score.get((r["tag"], r["sym"]))), fmt_money(r["money"])))
    L.append("  EXPOSURE has two meanings, kept apart: ARM EXPOSURE = baskets of the ARM document (A1 the adaptive mdp arm, A2 the STATIC mdp arm) that opened a knee deeper than the changed stop (A3: at or beyond the first changed knee): it is what makes an identical result informative, and it is the number the predictions (50) (51) mean by 'exposure > 0'; PICK SCORE = the same count on the local ADAPTIVE parent document, used only to choose the parent (A2: 458 / 340 on the adaptive parents, 401 / 308 on the static arms).")
    L += ["", "TABLE A3 (the NZDCHF static twin on OUR tape, the CARD profile with the schedule off; the twin document keeps cycles only, no hourly curve: cycle-level numbers, no floor):"]
    for arm, d in sorted((res["twin"] or {}).items()):
        if d is None:
            L.append("  %-8s no document" % arm)
            continue
        cy = d["cycles"]
        L.append("  %-8s patch %-46s %4d cycles, closed profit %.2f, open cycles %d (profit %.2f), deepest buy %d / sell %d levels, tape equal %s, core %s, engine %s s" % (
            arm, json.dumps(d.get("patch"), sort_keys=True), len(cy), closed_sum(cy), sum(1 for c in cy if not c.get("closed")), open_sum(cy), deepest(cy, 1), deepest(cy, -1), d.get("tape_equal"), d.get("core"), d.get("engine_seconds")))
    L += ["", "PREDICTIONS (50)-(53), judged by their text:"]
    for n in (50, 51, 52, 53):
        h, why = res["items"][n]
        L.append("  (%d) %s (p %.2f): %s -- %s" % (n, P[n]["text"], P[n]["p"], word(h), why))
        L.append("       decision: " + DECISION[n])
    if "UNINFORMATIVE" in res["items"][53][1]:
        L += ["  READING OF (53): the prediction is a HIT as written and it cures NOTHING about the ladder: the base twin opens no basket of the changed side at or beyond the first changed knee, so a raised stop had nothing to change. "
              "'NZDCHF sell is not flat on the static route' stays an arithmetic statement (DEBT, owner T-616). A run that tests it needs a window in which the static sell stack reaches knee 11: the champion's static twin on a history era "
              "(the history path: the static champion and the static champion with the sell stop 12, early and mid = 4 farm jobs; NO prediction is registered for it here, one is to be written before its launch)."]
    L += ["", "LEG OR LAW: two legs per cure (A1 two pairs, A2 two pairs, A3 one pair): leg_or_law needs three signed legs and judges nothing here; the unit of evidence is the leg and there are two of each kind: a counterexample would be decisive, agreement is a pair of observations.",
          "SEGMENTS: n is 2 + 2 + 1; the tape-start half-year, leave-one-pair-out and the blocks that carry an effect are empty when every comparison is identical, and are printed with the differing cycles otherwise (the differing cycles above are listed by their open times in the table of the report of the mini-run).",
          "",
          "TYPED CAVEATS:",
          "  - DEBT (owner T-616): the picks are the most exposed parents of their kind (a selected subset by construction), 2 + 2 + 1 observations: a measured pair is not the population of 9 and 36, and the rows that would make it one are in the plan (a selection is cured by running the rest).",
          "  - %s: the parents are LOCAL documents of 5 October and the arms are farm documents; the farm equals the local engine on every launch of record (tree digest b7af381928b9), but no document stores a core stamp." % BORDER,
          "  - DEBT (owner T-616): the 7 other dropped parents and the 34 other static-flat parents are not run; their invariance stays a mechanism until the duty session chains the remaining rows of the plan (stage 1 and 2 hold only the picks).",
          "  - " + NO_ORACLE,
          "  - DEBT (owner T-582 items 4 and 5): the factor in force at a knee comes from a schedule row stamped at the bar open; which stamp the MT5 tester applies has no real log.",
          "  - %s: the NZDCHF twin runs one price path of 4.12 years in which the buy stack of 15 levels hangs from 2022-06-16 to the tape end and the free-margin gate stops further buys; it is one observation of a sell ladder that opens at most 10 levels." % BORDER]
    return "\n".join(L) + "\n"


def score_a(env: Env) -> tuple:
    """(text, res): reads the farm documents of the plan, the local parents and the twin documents; nothing is run."""
    rows = load_rows(env, "s1n_cure")
    spec = load_dict(env.local_path, "the local twin spec")
    out_rows, a1, a2 = [], [], []
    unit_cache = {}

    def unit(path, sym, era):
        if path not in unit_cache:
            unit_cache[path] = env.unit_of(path, sym, era, env.base(sym))
        return unit_cache[path]
    farm_doc = lambda r: env.read_doc(S1.farm_path(r))             # noqa: E731
    for r in rows:
        if r.get("arm_kind") != "mdp":
            continue
        cfg = parent_cfg_of(env, r)
        par = r["parent"]
        local_path = S1.local_ref_path(r["sym"], r["era"], par, "pool")
        if r["part"] == "drop":
            ref_doc, ref_path, ref_label = env.read_doc(local_path), local_path, par
            tag = "A1"
        else:
            sp = [x for x in rows if x.get("arm_kind") == "par" and x["sym"] == r["sym"] and x["arm"] == par][0]
            ref_doc, ref_path, ref_label = farm_doc(sp), S1.farm_path(sp), par + "/static"
            tag = "A2"
        arm_doc = farm_doc(r)
        res = a_result("%s %s" % (r["sym"], r["arm"]), arm_doc, ref_doc, unit(S1.farm_path(r), r["sym"], r["era"]), unit(ref_path, r["sym"], r["era"]), cfg, r["scaled"], tag)
        res.update({"sym": r["sym"], "arm": r["arm"], "ref": ref_label})
        (a1 if tag == "A1" else a2).append(res)
        out_rows.append(res)
    sym0 = sorted(spec["legs"])[0]
    twin_docs = dict((arm, read_gz(os.path.join(env.twin_catalog % sym0, arm + ".json.gz"))) for arm in spec["legs"][sym0]["arms"])
    saved = read_gz(env.old_twin % sym0)
    knees = spec["legs"][sym0]["first_knee"]
    items = score_a_items(a1, a2, twin_docs, ((saved or {}).get("payload") or {}).get("cycles"), knees)
    cands = collections.Counter(r["part"] for r in rows)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": S1.file_sha(env.plan_path % "s1n_cure")[:12], "md5": script_md5(), "n_dropped": D.EXPECTED["s1f_env_dropped"], "n_flat": D.EXPECTED["s1f_static_dropped"],
            "drop": [(r["sym"], r["parent"], r.get("exposure")) for r in rows if r.get("part") == "drop"], "flat": [(r["sym"], r["parent"], r.get("exposure")) for r in rows if r.get("part") == "flat" and r.get("arm_kind") == "mdp"]}
    res = {"rows": out_rows, "items": items, "twin": twin_docs}
    return render_a(res, info), res


# ---- B ------------------------------------------------------------------------------------------------------------------

def verdict_word(ctl_yearly, arm_yearly):
    import t514_lever_tournament as K
    return K.verdict(ctl_yearly, arm_yearly)


def terminal_floating(doc, era: str):
    """The floating of all open baskets at the LAST HOUR of the era window (the hourly leg of t508_floor_levers, both sides summed, a closed hour carrying the last live floating): the TRUE end mark, with no risk-off adjustment; None when the document has no hourly leg.
    The unit's own 'endmark' is income minus closed profit, and for a gH arm that difference also holds the drain pieces of riskoff_stats (the cycle profits are adjusted in the income, not in the closed profit)."""
    try:
        import t508_floor_levers as F8
        a, b = T.window_epochs(era)
        hrs = [h for h in F8._leg(doc)["hours"] if a <= h[0] < b]
        return float(hrs[-1][1]) if hrs else None
    except Exception:                                                                    # noqa: BLE001 - a document without an hourly leg has no terminal floating
        return None


def b_record(row: dict, old_doc, new_doc, old_u, new_u) -> dict:
    """The record of one cell document: old against new cycle lists, the differing cycles by block, the money of both."""
    rec = {"sym": row["sym"], "era": row["era"], "arm": row["arm"], "role": row["role"], "have": old_doc is not None and new_doc is not None, "cmp": None, "blocks": [], "old": old_u, "new": new_u,
           "n_old": len(cycles_of(old_doc)) if old_doc else None, "n_new": len(cycles_of(new_doc)) if new_doc else None,
           "old_term": terminal_floating(old_doc, row["era"]) if old_doc else None, "new_term": terminal_floating(new_doc, row["era"]) if new_doc else None}
    if rec["have"]:
        c = compare_cycles(cycles_of(old_doc), cycles_of(new_doc))
        rec["cmp"] = dict((k, v) for k, v in c.items() if k not in ("only_old", "only_new"))
        rec["blocks"] = [block_of(row["sym"], row["era"], x.get("open_time")) for x in c["only_old"] + c["only_new"]]
        rec["sides"] = collections.Counter(side_of_direction(x.get("direction")) for x in c["only_old"] + c["only_new"])
    return rec


def b_verdicts(recs: list) -> list:
    """[(arm record, old verdict, new verdict, moved)] for every arm record whose cell control and whose own money exist in both versions; verdict = t514 verdict of the arm's yearly ratio against the control's."""
    ctl = dict(((r["sym"], r["era"]), r) for r in recs if r["role"] == "control" and r["have"])
    out = []
    for r in recs:
        if r["role"] != "arm" or not r["have"]:
            continue
        c = ctl.get((r["sym"], r["era"]))
        if c is None or not (r["old"] and r["new"] and c["old"] and c["new"]):
            continue
        vo = verdict_word(c["old"].get("yearly"), r["old"].get("yearly"))
        vn = verdict_word(c["new"].get("yearly"), r["new"].get("yearly"))
        out.append((r, vo, vn, vo != vn))
    return out


def b_stats(recs: list) -> dict:
    """Every number of the t594_docs score from the records (pure)."""
    arms = [r for r in recs if r["role"] == "arm"]
    have = [r for r in arms if r["have"]]
    ident = [r for r in have if r["cmp"]["identical"]]
    diff = [r for r in have if not r["cmp"]["identical"]]
    verd = b_verdicts(recs)
    moved = [v for v in verd if v[3]]
    worst = max([max(r["cmp"]["n_only_old"], r["cmp"]["n_only_new"]) for r in diff] or [0])
    worst_share = max([max(r["cmp"]["n_only_old"], r["cmp"]["n_only_new"]) / float(max(r["n_old"] or 1, 1)) for r in diff] or [0.0])
    cells = collections.defaultdict(list)
    for r in have:
        cells[(r["sym"], r["era"])].append(r)
    cell_rows = []
    for (sym, era), rs in sorted(cells.items()):
        ctl = [x for x in recs if x["role"] == "control" and x["sym"] == sym and x["era"] == era and x["have"]]
        cell_rows.append({"sym": sym, "era": era, "n": len(rs), "identical": sum(1 for x in rs if x["cmp"]["identical"]), "ctl_identical": None if not ctl else ctl[0]["cmp"]["identical"],
                          "cycles_differ": max([max(x["cmp"]["n_only_old"], x["cmp"]["n_only_new"]) for x in rs] or [0])})
    blocks = collections.Counter(b for r in diff for b in r["blocks"])
    only_old_total = sum(r["cmp"]["n_only_old"] for r in diff)
    only_new_total = sum(r["cmp"]["n_only_new"] for r in diff)
    vword = dict(((v[0]["sym"], v[0]["era"], v[0]["arm"]), (v[1], v[2], v[3])) for v in verd)
    diff_rows = []
    for r in sorted(diff, key=lambda r: (-(r["cmp"]["n_only_old"] + r["cmp"]["n_only_new"]), r["sym"], r["era"], str(r["arm"]))):
        t0, t1 = r.get("old_term"), r.get("new_term")
        diff_rows.append({"sym": r["sym"], "era": r["era"], "arm": r["arm"], "only_old": r["cmp"]["n_only_old"], "only_new": r["cmp"]["n_only_new"], "first": r["cmp"].get("first"), "n_old": r["n_old"],
                          "d_term": None if (t0 is None or t1 is None) else t1 - t0, "verdict": vword.get((r["sym"], r["era"], r["arm"]))})
    first_lab = dict((era, T.window_labels(era)[0]) for era in ("early", "mid"))
    tape_start = sum(n for (s, e, lab), n in blocks.items() if lab == first_lab.get(e))
    legs = sorted(set(r["sym"] for r in arms))
    loo = []
    for leg in legs:
        h2 = [r for r in have if r["sym"] != leg]
        v2 = [v for v in verd if v[0]["sym"] != leg]
        loo.append((leg, len(h2), sum(1 for r in h2 if r["cmp"]["identical"]), len(v2), sum(1 for v in v2 if v[3])))
    effect = {}
    for r in have:
        if r["old"] and r["new"] and r["old"].get("income") is not None and r["new"].get("income") is not None:
            effect[r["sym"]] = effect.get(r["sym"], 0.0) + (r["new"]["income"] - r["old"]["income"])
    return {"arms": len(arms), "have": len(have), "identical": len(ident), "diff": len(diff), "worst": worst, "worst_share": worst_share, "verdicts": len(verd), "moved": len(moved),
            "moved_rows": [(v[0]["sym"], v[0]["era"], v[0]["arm"], v[1], v[2]) for v in moved], "cells": cell_rows, "blocks": blocks, "tape_start": tape_start, "n_diff_cycles": sum(blocks.values()), "only_old_total": only_old_total, "only_new_total": only_new_total, "diff_rows": diff_rows,
            "loo": loo, "effect": effect, "controls_have": sum(1 for r in recs if r["role"] == "control" and r["have"]), "controls_identical": sum(1 for r in recs if r["role"] == "control" and r["have"] and r["cmp"]["identical"]),
            "cells_with_diff": sum(1 for c in cell_rows if c["identical"] < c["n"]), "n_cells": len(cell_rows), "sides": dict(sum((collections.Counter(r.get("sides") or {}) for r in diff), collections.Counter()))}


def score_b_items(st: dict) -> dict:
    """Predictions (54)-(56) by their text; INCOMPLETE until all 71 arm documents (and, for (56), the controls of their cells) are there."""
    full = st["have"] >= B_EXPECT["arm"]
    items = {}
    items[54] = (None if not full else st["identical"] >= 25, "%d of %d arm documents identical (bar 25)%s" % (st["identical"], st["have"], "" if full else "; %d of 71 present" % st["have"]))
    items[55] = (None if not full else (st["worst"] <= 5 and st["worst_share"] <= 0.005 + EPS), "the largest number of cycles differing in one document is %d (bar 5), the largest share %.4f (bar 0.005)%s" % (st["worst"], st["worst_share"], "" if full else "; %d of 71 present" % st["have"]))
    full_v = st["verdicts"] >= B_EXPECT["arm"]
    items[56] = (None if not full_v else st["moved"] <= 3, "%d of %d verdicts move (bar 3)%s" % (st["moved"], st["verdicts"], "" if full_v else "; %d of 71 judged" % st["verdicts"]))
    return items


def render_b(st: dict, items: dict, info: dict, ll: dict) -> str:
    L = ["T-619 t594_docs: THE 71 HISTORY DOCUMENTS OF THE STAGE-1 ARMS ON THE CURRENT CORE (owner T-594; docs/reports/T608_reader_recount.txt section 7 item 1)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_small_debts.py --score t594_docs` from the saved documents logs/t485_hist/t514 (02.10 arms, 12-13.10 controls) and the farm documents logs/t614_farm_pool/t514; plan logs/t619/plan_t594_docs.json "
         "(sha256 %s); script md5 %s; no engine run by the scorer." % (PROV, info["when"], info["plan_sha"], info["md5"]),
         "",
         "POPULATION. The arm documents present: %d of %d (cap 13, cap2 14, cap3 14, gF 14, gH 14, pause 1, tpause 1); controls present: %d of 14 (identical %d).  THE UNIT OF EVIDENCE IS THE LEG-ERA CELL: the arms of one cell share one price path, "
         "so %d cells are %d observations, not %d documents." % (st["have"], B_EXPECT["arm"], st["controls_have"], st["controls_identical"], st["n_cells"], st["n_cells"], st["have"]),
         "",
         "TABLE B1 (per leg and era: arm documents identical to the saved document cycle for cycle; the largest number of cycles that differ in one document of the cell):",
         "  %-7s %-5s %5s %9s %12s %10s" % ("leg", "era", "arms", "identical", "control same", "max diff")]
    for c in st["cells"]:
        L.append("  %-7s %-5s %5d %9d %12s %10d" % (c["sym"], c["era"], c["n"], c["identical"], {True: "yes", False: "NO", None: "n/a"}[c["ctl_identical"]], c["cycles_differ"]))
    L += ["", "TABLE B2 (per leg, all its arm documents summed; money as DIFFERENCES new minus old, the floor a ratio of sums, trades a ratio of sums).  d income = d closed + d end mark + d drain etc, where d closed = the closed profit of the cycles, d end mark = the change of the FLOATING of the open baskets at the last hour of the window (the true end mark), d drain etc = what is left: the risk-off drain pieces of the gH arms, whose cycle profits are adjusted in the income and not in the closed profit:"]
    L.append("  %-7s %6s %9s %12s %12s %12s %12s %9s %9s" % ("leg", "docs", "identical", "d closed", "d end mark", "d drain etc", "d income", "floor x", "trades x"))
    for leg, row in sorted(info["per_leg"].items()):
        term = row.get("d_term") if row.get("n_term") == row["n"] else None
        L.append("  %-7s %6d %9d %+12.0f %12s %12s %+12.0f %9s %9s" % (leg, row["n"], row["identical"], row["d_closed"], "n/a" if term is None else "%+.0f" % term, "n/a" if term is None else "%+.0f" % (row["d_income"] - row["d_closed"] - term),
                                                                    row["d_income"], _f(row["floor_x"], "%.3f"), _f(row["trades_x"], "%.3f")))
    L += ["", "VERDICTS (the yearly-ratio verdict of the arm against its control of the SAME core, tie band %.2f): %d judged, %d move%s" % (TIE, st["verdicts"], st["moved"],
                                                                                                                              (": " + "; ".join("%s %s %s %s -> %s" % m for m in st["moved_rows"])) if st["moved_rows"] else "")]
    L += ["", "PREDICTIONS (54)-(56), judged by their text:"]
    for n in (54, 55, 56):
        h, why = items[n]
        L.append("  (%d) %s (p %.2f): %s -- %s" % (n, P[n]["text"], P[n]["p"], word(h), why))
        L.append("       decision: " + DECISION[n])
    L += ["", "SEGMENT DECOMPOSITION (cycle RECORDS that differ: %d in all = %d only in the old documents + %d only in the new ones; a cycle that MOVED is one record on each side, so at most %d cycles are affected, not %d; sides of the records %s):" % (
        st["n_diff_cycles"], st["only_old_total"], st["only_new_total"], max(st["only_old_total"], st["only_new_total"]), st["n_diff_cycles"], json.dumps(st["sides"], sort_keys=True)),
          "  leave-one-pair-out (documents present / identical | verdicts judged / moved):  " + "; ".join("without %s %d/%d | %d/%d" % x for x in st["loo"]),
          "  cells with at least one differing document: %d of %d" % (st["cells_with_diff"], st["n_cells"])]
    first = sorted(st["blocks"].items(), key=lambda kv: (-kv[1], str(kv[0])))
    tot = float(st["n_diff_cycles"])
    L.append("  tape-start half-year (the first half-year of each window): %d of %d differing cycle records opened there (share %s)" % (st["tape_start"], st["n_diff_cycles"], _f(S1.ratio_of(st["tape_start"], tot), "%.2f") if tot else "n/a"))
    if first:
        acc, n = 0, 0
        for _k, v in first:
            acc += v
            n += 1
            if acc >= 0.5 * tot - EPS:
                break
        L.append("  blocks (pair x era x half-year of the open date): %d blocks hold differing cycle records; the %d largest hold %d of %d (at least 50 percent); top 5: %s" % (len(first), n, acc, st["n_diff_cycles"], ", ".join("%s %s %s %d" % (k + (v,)) for k, v in first[:5])))
    else:
        L.append("  no document differs: no block to name")
    dr = st["diff_rows"]
    L += ["", "DIFFERING ARM DOCUMENTS (every one named, the largest first; the decision of (55) asks to NAME the cell and to re-read the verdicts of its leg): %d of %d" % (len(dr), st["have"])]
    for x in dr:
        vw = x["verdict"]
        L.append("  %-7s %-5s %-12s records only old / only new %3d / %-3d first differing position %s of %s cycles | d floating end mark %s | verdict %s" % (
            x["sym"], x["era"], x["arm"], x["only_old"], x["only_new"], "n/a" if x["first"] is None else x["first"], "n/a" if x["n_old"] is None else x["n_old"],
            "n/a" if x["d_term"] is None else "%+.2f" % x["d_term"], "n/a" if vw is None else ("%s -> %s%s" % (vw[0], vw[1], " MOVED" if vw[2] else " (same word)"))))
    terms = [abs(x["d_term"]) for x in dr if x["d_term"] is not None]
    if dr:
        L.append("  the true floating end mark changed in %d of the %d differing documents (largest change %s); the verdict moved in %d of them" % (sum(1 for t in terms if t > EPS), len(dr), "n/a" if not terms else "%.2f" % max(terms), sum(1 for x in dr if x["verdict"] and x["verdict"][2])))
    L += ["", "LEG OR LAW (effect = the sum over the arm documents of a leg of d income, new minus old; scripts/leg_or_law.py, no material bar named for money): %s" % ll["text"],
          "",
          "TYPED CAVEATS:",
          "  - %s: the arm documents of one leg and era share ONE price path (14 cells, 7 legs); a count of documents is a reference, the cell is the unit." % BORDER,
          "  - DEBT (owner T-594): the gate windows of pause / tpause / gF / gH are the OLD windows (copied intervals of the pre-T-521 rule); a verdict on the arms as today's code builds them is a different experiment.",
          "  - DEBT (owner T-594): the firing counts of T-523 R1 / R2 on these arms were never measured (an outcome equality, not a count of firings).",
          "  - " + NO_ORACLE,
          "  - DEBT (owner T-619): the farm path is proven bit for bit against local per-side documents only on the parity triples of docs/reports/T614_parity.txt (tree digest b7af381928b9), which are USDJPY (A, B, C, E) and AUDCAD (F, G): of the 7 legs of this table ONE (USDJPY) is in the proof, the other 6 (EURCAD, GBPCAD, GBPCHF, NZDCHF, NZDUSD, USDCAD) are covered by the controls being identical (the 'control same' column), not by a parity proof of their own."]
    return "\n".join(L) + "\n"


def b_per_leg(recs: list) -> dict:
    out = {}
    for r in recs:
        if r["role"] != "arm" or not r["have"] or not (r["old"] and r["new"]) or r["old"].get("income") is None:
            continue
        d = out.setdefault(r["sym"], {"n": 0, "identical": 0, "d_closed": 0.0, "d_endmark": 0.0, "d_income": 0.0, "fo": 0.0, "fn": 0.0, "to": 0.0, "tn": 0.0, "d_term": 0.0, "n_term": 0})
        d["n"] += 1
        if r.get("old_term") is not None and r.get("new_term") is not None:
            d["d_term"] += r["new_term"] - r["old_term"]
            d["n_term"] += 1
        d["identical"] += 1 if r["cmp"]["identical"] else 0
        d["d_closed"] += r["new"]["closed"] - r["old"]["closed"]
        d["d_endmark"] += r["new"]["endmark"] - r["old"]["endmark"]
        d["d_income"] += r["new"]["income"] - r["old"]["income"]
        d["fo"] += r["old"]["floor"]
        d["fn"] += r["new"]["floor"]
        d["to"] += r["old"]["trades"]
        d["tn"] += r["new"]["trades"]
    for d in out.values():
        d["floor_x"], d["trades_x"] = S1.ratio_of(d["fn"], d["fo"]), S1.ratio_of(d["tn"], d["to"])
    return out


def law_text(effects: dict, material=None) -> dict:
    """The word of scripts/leg_or_law.py on a {leg: signed effect} vector, or a note when fewer than three legs are signed."""
    import leg_or_law as LL
    signed = dict((k, v) for k, v in effects.items() if v == v and v != 0.0)
    if len(signed) < 3:
        return {"text": "fewer than three signed legs (%d): not judged" % len(signed), "verdict": None}
    j = LL.judge(effects, material=material, name="t619")
    return {"text": "%d legs signed, %d positive, sign p %.4f, strongest leg %s %+.0f (share %.2f against the uniform %.2f), p without it %s -> %s" % (
        j["n_signed"], j["pos"], j["p_sign"], j["top_leg"], j["top_effect"], j["share_top"], j["uniform"], _f(j["p_without_top"], "%.4f"), j["verdict"]), "verdict": j["verdict"]}


def score_b(env: Env) -> tuple:
    rows = load_rows(env, "t594_docs")
    recs = []
    for r in rows:
        old_path, new_path = os.path.join(ROOT, r["old"]), S1.farm_path(r)
        old_doc = env.read_doc(old_path)
        new_doc = env.read_doc(new_path)
        both = old_doc is not None and new_doc is not None
        old_u = env.unit_of(old_path, r["sym"], r["era"], env.base(r["sym"])) if both else None
        new_u = env.unit_of(new_path, r["sym"], r["era"], env.base(r["sym"])) if both else None
        recs.append(b_record(r, old_doc, new_doc, old_u, new_u))
        del old_doc, new_doc
    st = b_stats(recs)
    items = score_b_items(st)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": S1.file_sha(env.plan_path % "t594_docs")[:12], "md5": script_md5(), "per_leg": b_per_leg(recs)}
    ll = law_text(st["effect"])
    return render_b(st, items, info, ll), {"stats": st, "items": items}


# ---- C ------------------------------------------------------------------------------------------------------------------

def side_row(doc, a: int, b: int) -> dict:
    """The T-508 reading of a document over the window [a, b): the side with the smaller CLOSED income is the weak one (t508_floor_levers.side_facts), with both closed incomes."""
    import t508_floor_levers as T8
    if not doc or not doc.get("sides"):
        return None
    f = T8.side_facts(doc, a, b)
    w = f.get("weak_side")
    inc_b, inc_s = f["long"]["closed_income"], f["short"]["closed_income"]
    return {"weak": {"long": "buy", "short": "sell", None: None}[w], "inc_buy": inc_b, "inc_sell": inc_s, "margin": inc_b - inc_s}


def swap_signs(spec: dict) -> dict:
    """{'buy': swap_long, 'sell': swap_short} of a symbol spec (points per lot per night; negative = the side pays)."""
    return {"buy": spec.get("swap_long"), "sell": spec.get("swap_short")}


def constant_table(table: dict, eras: int) -> dict:
    """Persistence of the weak side over `eras` eras for the pairs that have all of them: {n, const, p (the exact permutation p of t585 persist_exact), flips}."""
    import t585_multiplicity as M
    full = dict((s, v[:eras]) for s, v in table.items() if len(v) >= eras and all(x is not None for x in v[:eras]))
    if not full:
        return {"n": 0, "const": 0, "p": None, "flips": []}
    const = sorted(s for s, v in full.items() if len(set(v)) == 1)
    return {"n": len(full), "const": len(const), "p": M.persist_exact(full) if len(full) >= 2 else None, "flips": sorted(s for s in full if s not in const)}


def c_tables(rows_sw: dict, rows_ns: dict) -> dict:
    """rows_sw / rows_ns: {sym: {era: side_row or None}} with swap and without.  The weak-side tables, the persistence of each, the flips, and the per-leg effect of removing the swap on the closed income of the
    side that was weak with swap (positive = the weak side gains)."""
    eras = ("early", "mid", "ours")
    sw = dict((s, [(rows_sw.get(s, {}).get(e) or {}).get("weak") for e in eras]) for s in C_LEGS)
    ns = dict((s, [(rows_ns.get(s, {}).get(e) or {}).get("weak") for e in eras]) for s in C_LEGS)
    flips = []
    for s in C_LEGS:
        for i, e in enumerate(eras):
            if sw[s][i] and ns[s][i] and sw[s][i] != ns[s][i]:
                flips.append((s, e, sw[s][i], ns[s][i]))
    effect = {}
    for s in C_LEGS:
        tot, n = 0.0, 0
        for e in eras:
            a, b = (rows_sw.get(s, {}).get(e) or None), (rows_ns.get(s, {}).get(e) or None)
            if a and b and a["weak"]:
                key = "inc_buy" if a["weak"] == "buy" else "inc_sell"
                tot += b[key] - a[key]
                n += 1
        if n:
            effect[s] = tot
    return {"sw": sw, "ns": ns, "flips": flips, "persist_sw2": constant_table(sw, 2), "persist_ns2": constant_table(ns, 2), "persist_sw3": constant_table(sw, 3), "persist_ns3": constant_table(ns, 3), "effect": effect}


def score_c_items(tab: dict, parity: dict, n_ours: int) -> dict:
    """Predictions (57)-(59) by their text."""
    items = {}
    if parity is None:
        items[57] = (None, "the farm parity document is not there")
    else:
        items[57] = (parity["identical"], "the farm re-run of the saved swap-off document: %s" % ("identical, %d cycles" % parity["n_old"] if parity["identical"] else "%d positions differ, %d cycles only in the saved one, %d only in the re-run" % (parity["n_differ"], parity["n_only_old"], parity["n_only_new"])))
    p2 = tab["persist_ns2"]
    items[58] = (None if p2["n"] < len(C_LEGS) else p2["const"] >= 6, "no-swap weak side constant in early and mid for %d of %d pairs (bar 6); flips %s; exact permutation p %s" % (p2["const"], p2["n"], p2["flips"] or "none", _f(p2["p"], "%.4f")))
    p3 = tab["persist_ns3"]
    items[59] = (None if (n_ours < len(C_LEGS) or p3["n"] < len(C_LEGS)) else p3["const"] in (5, 6), "no-swap weak side constant in three eras for %d of %d pairs (the ours cards present: %d of %d); flips %s; exact permutation p %s" % (p3["const"], p3["n"], n_ours, len(C_LEGS), p3["flips"] or "none", _f(p3["p"], "%.4f")))
    return items


def render_c(tab: dict, items: dict, info: dict, ll: dict, rows_sw: dict, rows_ns: dict, swaps: dict) -> str:
    L = ["T-619 t590_noswap: THE WEAK SIDE OF A PAIR WITHOUT SWAP (owner T-590; docs/tasks.yaml T-590, docs/reports/T508_verdicts.txt (a))",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_small_debts.py --score t590_noswap` from the saved documents of T-532 (the control world of logs/t485_hist resolved by scripts/t532_swap_arm.py control_doc, and logs/t485_hist_swap0/common), the ours cards "
         "run_catalog/T619_NOSWAP (swap off) and run_catalog/T608_RERUN (swap on, the same dispatch), the T-508 ours table run_catalog/T215_ROBO_*; plan logs/t619/plan_t590_noswap.json (sha256 %s); script md5 %s; no engine run by the scorer." % (PROV, info["when"], info["plan_sha"], info["md5"]),
         "",
         "METHOD (named before any count): early and mid from the SAVED swap-off documents of T-532 (zero engine), the ours era from 7 cards of the farm job server whose worker flags are the control's minus --enable-swap (%s); the weak side is the side with the smaller CLOSED income "
         "of the era window, exactly t508_floor_levers.side_facts; swap = today's specification in all eras (T-470.2: the engine charges the CURRENT swap to the whole history)." % info["cost_text"],
         "",
         "TABLE C1 (per pair and era: closed income by side WITH swap | WITHOUT swap, the weak side in each; the swap points per lot per night by side of today's specification):",
         "  %-7s %-9s %-5s %12s %12s %5s | %12s %12s %5s | %s" % ("pair", "swap b/s", "era", "buy sw", "sell sw", "weak", "buy nosw", "sell nosw", "weak", "flip")]
    for s in C_LEGS:
        for e in ("early", "mid", "ours"):
            a, b = rows_sw.get(s, {}).get(e), rows_ns.get(s, {}).get(e)
            sg = swaps.get(s) or {}
            L.append("  %-7s %-9s %-5s %12s %12s %5s | %12s %12s %5s | %s" % (s, "%s/%s" % (num(sg.get("buy")), num(sg.get("sell"))) if e == "early" else "", e, "n/a" if not a else "%.0f" % a["inc_buy"], "n/a" if not a else "%.0f" % a["inc_sell"], (a or {}).get("weak") or "-",
                                                                           "n/a" if not b else "%.0f" % b["inc_buy"], "n/a" if not b else "%.0f" % b["inc_sell"], (b or {}).get("weak") or "-", "FLIP" if (a and b and a["weak"] != b["weak"]) else ""))
    p = tab
    L += ["", "PERSISTENCE (exact permutation p of scripts/t585_multiplicity.py persist_exact, the labels permuted between pairs inside an era):",
          "  WITH swap, early+mid: constant in %d of %d pairs (p %s); three eras: %d of %d (p %s)" % (p["persist_sw2"]["const"], p["persist_sw2"]["n"], _f(p["persist_sw2"]["p"], "%.4f"), p["persist_sw3"]["const"], p["persist_sw3"]["n"], _f(p["persist_sw3"]["p"], "%.4f")),
          "  WITHOUT swap, early+mid: constant in %d of %d pairs (p %s), flips %s; three eras: %d of %d (p %s), flips %s" % (p["persist_ns2"]["const"], p["persist_ns2"]["n"], _f(p["persist_ns2"]["p"], "%.4f"), p["persist_ns2"]["flips"] or "none",
                                                                                                              p["persist_ns3"]["const"], p["persist_ns3"]["n"], _f(p["persist_ns3"]["p"], "%.4f"), p["persist_ns3"]["flips"] or "none"),
          "  pair-era cells whose weak side changes when the swap is taken off: %d (%s)" % (len(p["flips"]), "; ".join("%s %s %s -> %s" % f for f in p["flips"]) or "none"),
          "  the ours weak side WITH swap, two sources: the T608 champion cards (this table) %s; the T-508 ours table (T215 control cards) %s; they agree in %d of %d pairs" % (
              json.dumps(dict((s, (rows_sw.get(s, {}).get("ours") or {}).get("weak")) for s in C_LEGS), sort_keys=True), json.dumps(p.get("t215") or {}, sort_keys=True),
              sum(1 for s in C_LEGS if (p.get("t215") or {}).get(s) and (p["t215"][s] == (rows_sw.get(s, {}).get("ours") or {}).get("weak"))), len(C_LEGS)),
          "", "PREDICTIONS (57)-(59), judged by their text:"]
    for n in (57, 58, 59):
        h, why = items[n]
        L.append("  (%d) %s (p %.2f): %s -- %s" % (n, P[n]["text"], P[n]["p"], word(h), why))
        L.append("       decision: " + DECISION[n])
    L += ["", "T-590 accept (3): the T-585 weak_side row gets 'explained by the mechanism' only if the weak side without swap is constant in AT MOST 3 of 7 pairs over three eras; this report says %s." % (
        "INCOMPLETE (the ours era has %d of 7 cards)" % info["n_ours"] if p["persist_ns3"]["n"] < len(C_LEGS) else ("YES (%d of 7)" % p["persist_ns3"]["const"] if p["persist_ns3"]["const"] <= 3 else "NO (%d of 7)" % p["persist_ns3"]["const"])),
          "",
          "LEG OR LAW (effect = the change of the closed income of the side that was weak WITH swap when the swap is taken off, summed over the eras; positive = the weak side gains): %s" % ll["text"],
          "SEGMENTS: the pairs share currencies (six of seven are crosses or USD pairs of the same currencies) and the 7 pairs x 3 eras are 21 cells on 3 price paths per pair; the tape-start half-year and the block that carries a flip are not defined for a weak side read over a whole era window.",
          "",
          "TYPED CAVEATS:",
          "  - %s: the swap-off arm is the optimistic BOUND (T-532): rates were not zero and the broker adds a markup; only the SIGN of the swap is removed, not its history." % BORDER,
          "  - DEBT (owner T-590): the saved swap-off documents of early and mid were written 03.10 (before T-523 R1-R5 and the core windows of 18.10); the farm re-run of one of them is item (57), and a full re-run (14 farm jobs) is owed if it misses.",
          "  - DEBT (owner T-590): the ours cards run the padded Robo champion on the job server (the book of T-508's ours column is the T215 control cards); the table prints both swap-on sources.",
          "  - " + NO_ORACLE,
          "  - %s: the 7 pairs are a description made after the results (T-585): the four anchors (NZDUSD, EURCAD, GBPCAD, NZDCHF) are the only test written before the count; no run can cure a selection that was made after the data." % BORDER]
    return "\n".join(L) + "\n"


def window_epochs_of(era: str) -> tuple:
    import t508_floor_levers as T8
    d0, d1 = (T8.COMMON_ERA[era] if era in T8.COMMON_ERA else OURS_WINDOW)
    return T8._ep(d0), T8._ep(d1)


def saved_world_docs():
    """(control_doc, swap0_doc, T-508's ours cards): the readers of the saved worlds of T-532 and of the T-508 ours table (scripts/t532_swap_arm.py doc_of, scripts/t508_floor_levers.py load_card_docs)."""
    import t508_floor_levers as T8
    import t532_swap_arm as SA
    return (lambda s, e: SA.doc_of("control", s, e)), (lambda s, e: SA.doc_of("swap0", s, e)), (lambda: T8.load_card_docs(C_LEGS))


def score_c(env: Env) -> tuple:
    import t508_floor_levers as T8
    ctl_doc, swap0_doc, t215_docs = env.saved_worlds()
    rows = load_rows(env, "t590_noswap")
    ours = load_dict(env.ours_path, "the ours spec")
    rows_sw, rows_ns, swaps = {}, {}, {}
    for s in C_LEGS:
        rows_sw[s], rows_ns[s] = {}, {}
        for e in ("early", "mid"):
            a, b = window_epochs_of(e)
            rows_sw[s][e] = side_row(ctl_doc(s, e), a, b)
            rows_ns[s][e] = side_row(swap0_doc(s, e), a, b)
        a, b = window_epochs_of("ours")
        ctl = os.path.join(env.control_catalog, s, "champion.json")
        rows_sw[s]["ours"] = side_row(env.card_doc(ctl), a, b) if os.path.exists(ctl) else None
        ns = ours_card_path(env, s)
        rows_ns[s]["ours"] = side_row(env.card_doc(ns), a, b) if ns else None
        swaps[s] = swap_signs(env.spec_of(s))
    tab = c_tables(rows_sw, rows_ns)
    a_o, b_o = window_epochs_of("ours")
    t215 = {}
    for d in t215_docs():
        r_ = side_row(d, a_o, b_o)
        if r_:
            t215[d["symbol"]] = r_["weak"]
    tab["t215"] = t215
    parity = None
    prow = rows[0]
    ppath = S1.farm_path(prow)
    pdoc = env.read_doc(ppath)
    old = env.read_doc(os.path.join(ROOT, prow["old"]))
    if pdoc is not None and old is not None:
        c = compare_cycles(cycles_of(old), cycles_of(pdoc))
        parity = dict((k, v) for k, v in c.items() if k not in ("only_old", "only_new"))
    n_ours = sum(1 for s in C_LEGS if rows_ns[s].get("ours"))
    items = score_c_items(tab, parity, n_ours)
    jobs_ours = len(C_LEGS)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": S1.file_sha(env.plan_path % "t590_noswap")[:12], "md5": script_md5(), "n_ours": n_ours, "cost_text": cost_text_c(jobs_ours)}
    ll = law_text(tab["effect"])
    return render_c(tab, items, info, ll, rows_sw, rows_ns, swaps), {"tab": tab, "items": items}


def cost_text_c(n: int) -> str:
    return "%d farm cards of about 6 minutes each on the job server, one leg at a time: about %.1f hours" % (n, n * 8 / 60.0)


def cmd_score(name: str, write=None, env: Env = None) -> int:
    env = env or Env()
    with env.cards():
        text, _res = {"s1n_cure": score_a, "t594_docs": score_b, "t590_noswap": score_c}[name](env)
    path = write or (SCORE_REPORT % name)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    env.out("[T-619] score written to %s" % rel(path))
    return 0


# ============================================================================== the report of the mini-runs: the prediction block, the cost, the commands

#: measured runtimes of the T-614 queue (docs/reports/T614_queue_proof.txt, T613_stage1_mini.txt): an early job about 190 s, a mid job about 300 s, one start per 45 s
RUN_S = {"early": 190.0, "mid": 300.0}
START_PER_H = 80.0
FLEET_CAP = {"early": 10, "mid": 5}


def cost_estimate(rows: list) -> dict:
    """The farm cost of a plan from the T-614 prices: per era the number of jobs, the memory price, the fleet (10 early / 5 mid on 183 GB), and the hours = max(start rate, runtime x jobs / fleet); the eras run one
    after the other.  An ESTIMATE, printed as one."""
    by = collections.Counter(r["era"] for r in rows)
    out, total = {}, 0.0
    for era in ("early", "mid"):
        n = by.get(era, 0)
        if not n:
            continue
        d0, d1 = T14.era_window(era)
        h = max(n / START_PER_H, n * RUN_S[era] / FLEET_CAP[era] / 3600.0)
        out[era] = {"jobs": n, "price_mb": T14.default_est_mb(d0, d1), "fleet": FLEET_CAP[era], "hours": h}
        total += h
    out["total_hours"] = total
    out["jobs"] = len(rows)
    return out


def cost_lines(env: Env) -> list:
    L = ["PLAN SIZES AND FARM COST (an ESTIMATE from the T-614 prices: early job ~190 s and 15.0 GB, mid job ~300 s and 27.4 GB, one start per 45 s, fleet by memory 10 early / 5 mid on 183 GB with 20 GB left for the system):"]
    for name in PLAN_NAMES:
        p = env.plan_path % name
        if not os.path.exists(p):
            L.append("  %-12s no plan file" % name)
            continue
        rows = S1.load_plan(p)
        c = cost_estimate(rows)
        L.append("  %-12s %3d farm jobs: %s; about %.1f hours%s" % (name, c["jobs"], "; ".join("%s %d jobs at %d MB, fleet %d, %.1f h" % (e, c[e]["jobs"], c[e]["price_mb"], c[e]["fleet"], c[e]["hours"]) for e in ("early", "mid") if e in c), c["total_hours"],
                                                                 {"s1n_cure": "; plus 3 LOCAL twin arms of about 1.5 minutes and 4.5 GB each (heavy_gate)", "t590_noswap": "; plus 7 job-server cards of OUR tape (about 6-10 minutes each, one leg at a time: about 1 hour)", "t594_docs": ""}[name]))
    return L


def prediction_block() -> list:
    L = ["THE PREDICTION BLOCK (50)-(59) (written 25.10 BEFORE any number of these plans was read; to be registered by the duty session in docs/tasks.yaml; the miss is named by number):"]
    for n in sorted(P):
        L.append("  (%d) [%.2f] %s" % (n, P[n]["p"], P[n]["text"]))
        L.append("       DECISION: " + DECISION[n])
    return L


def duty_commands() -> list:
    c = "python -X utf8 scripts/t619_small_debts.py"
    return ["COMMAND LINES FOR THE DUTY SESSION (long runs through scripts/detach_run.py; ONE farm stream at a time; every farm start needs MemAvailable >= 70 GB):",
            "  python -X utf8 scripts/t614_farm_hist.py --check-code                       # must exit 0",
            "  --- plan s1n_cure (6 farm rows, 3 local twin arms; the mini-run already holds A1, A2, A3 and L1-L3):",
            "  %s --launch s1n_cure --stage 1 --wait-hours 6        # the second dropped parent (A1 of the first is written)" % c,
            "  %s --launch s1n_cure --stage 2 --wait-hours 6        # the second static-flat pair" % c,
            "  %s --run-twin                                          # the local NZDCHF twin arms that have no document yet" % c,
            "  %s --score s1n_cure" % c,
            "  --- plan t594_docs (85 farm rows: stage 1 the 14 noop controls, stage 2 the 71 arm documents; the mini-run holds B1, B2):",
            "  %s --launch t594_docs --stage 1 --wait-hours 6" % c,
            "  %s --launch t594_docs --stage 2 --wait-hours 6" % c,
            "  %s --score t594_docs" % c,
            "  --- plan t590_noswap (1 farm parity row, 7 ours cards; the mini-run holds C1 and the ours card of USDCAD):",
            "  %s --run-ours --wait-hours 6" % c,
            "  %s --score t590_noswap" % c,
            "  --- the lint of every plan, no ssh, no engine: %s --check-plan s1n_cure|t594_docs|t590_noswap" % c]


DISCLOSURE = ["DISCLOSURE OF ORDER (what was seen before the results were registered): the predictions (50)-(59) are the dictionary P of this script, fixed in its first version, before any run of the plans.  The instrument was tried on real data while it was built: "
              "the zero-engine scorer of t590_noswap was run ONCE on the saved swap-off documents of T-532 to test its code path, and it printed (58) as MISS (the weak side without swap changes in some pairs of the mid era); the scorer of t594_docs was run "
              "when only the old documents existed (every item INCOMPLETE); the scorer of s1n_cure before any farm document existed.  So (58) is NOT a clean test of a prediction written before the number; it is reported as the MISS it printed."]


def same_words(j) -> str:
    """One Russian phrase for the result of a judged job: the cycle lists equal or the counts of the cycles that differ."""
    c = j.get("cmp") or {}
    if j.get("identical") is True:
        return "совпали цикл в цикл"
    if j.get("identical") is False and "n_only_old" in c:
        return "разошлись (циклов только в эталоне %d, только в новом %d)" % (c["n_only_old"], c["n_only_new"])
    if j.get("identical") is False:
        return "разошлись (позиций с другим циклом %s)" % c.get("n_differ", "?")
    return "не сравнивались"


def plain_russian(results: dict) -> list:
    """The paragraph for the operator, in plain Russian, generated from the saved mini results (no number is typed by hand); every guess is marked ДОГАДКА."""
    L = ["ПРОСТЫМИ СЛОВАМИ (для оператора; числа посчитаны этим же прибором из результатов пробных прогонов, каждая догадка помечена словом ДОГАДКА):"]
    a = results.get("s1n_cure")
    if a:
        js = dict((j["tag"], j) for j in a["results"])
        want = [js[t] for t in ("A1", "A3", "L1", "L2", "L3") if t in js]
        same = [j for j in want if j.get("identical") is True]
        L.append("  1. Долг S1n («глубже лестница не двигает циклы» было выведено арифметикой, не прогоном). Пробный прогон: %d заданий, конвейер прошёл у %d. Там, где предсказано совпадение с эталоном, циклы совпали в %d случаях из %d "
                 "(родитель, отброшенный новым правилом: %s; статический родитель и его статическая рука: %s; двойник NZDCHF на нашей ленте с правкой остановки против базового: %s). Статический прогон отличается от адаптивного эталона: %s. "
                 "ДОГАДКА: если совпало везде, то на двух самых нагруженных родителях арифметика верна, а на остальных семи отброшенных и 34 статически ровных родителях это так и остаётся механизмом, пока не пройдут их строки плана." % (
                     len(a["results"]), sum(1 for j in a["results"] if j["ok"]), len(same), len(want), same_words(js["A1"]) if "A1" in js else "нет данных", same_words(js["A3"]) if "A3" in js else "нет данных",
                     same_words(js["L3"]) if "L3" in js else "нет данных", same_words(js["A2"]) if "A2" in js else "нет данных"))
    b = results.get("t594_docs")
    if b:
        js = dict((j["tag"], j) for j in b["results"])
        L.append("  2. Долг T-594 (71 исторический документ рычагов, посчитанный 02.10 на старом ядре). Пробный прогон: документ руки (B1) и контроль той же ячейки (B2) пересчитаны на текущем ядре: рука %s, контроль %s. "
                 "ДОГАДКА: перепись R1 из T-523 дала 5 ячеек из 10 без изменений и по 1-2 цикла из тысяч у остальных, поэтому ждём, что у большинства из 71 документов циклы совпадут, а у остальных разойдутся на единицы; полный счёт покажет." % (
                     same_words(js["B1"]) if "B1" in js else "нет данных", same_words(js["B2"]) if "B2" in js else "нет данных"))
    c = results.get("t590_noswap")
    if c:
        js = dict((j["tag"], j) for j in c["results"])
        c2 = js.get("C2") or {}
        L.append("  3. Долг T-590 (постоянна ли слабая сторона пары без свопа). Пробный прогон: сохранённый документ без свопа (USDCAD, ранняя эпоха), пересчитанный на ферме: %s; карточка нашей ленты без свопа против контроля со свопом: по структуре циклов (вход, выход, колена) %s, "
                 "по деньгам разошлись %s циклов из %s (своп - это только плата на счёте, поэтому деньги расходятся, а сделки те же). ДОГАДКА: ранняя и средняя эпохи уже читаются из сохранённых документов, а третья (наша лента) ждёт семи карточек; "
                 "вывод «слабая сторона объяснена механизмом» делается только по трём эпохам." % (same_words(js["C1"]) if "C1" in js else "нет данных", same_words(c2) if c2 else "нет данных", (c2.get("cmp") or {}).get("n_differ", "?"), (c2.get("cmp") or {}).get("n_a", "?")))
    return L


def render_mini_report(env: Env, results: dict, info: dict) -> str:
    """docs/reports/T619_small_debts_mini.txt from the saved mini results of the three plans."""
    L = ["T-619 SMALL DEBTS: THE JUDGED MINI-RUN OF THE THREE PLANS (s1n_cure, t594_docs, t590_noswap)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_small_debts.py --mini-report` from the saved mini results logs/t619/mini_<plan>.json (written by --mini of each plan), the plan files logs/t619/plan_<plan>.json (sha256 %s), "
         "the farm documents logs/t614_farm_pool/{s1nc,t514,t590h}, the local documents they are judged against (logs/t485_hist/pool, t514, logs/t485_hist_swap0/common), the twin documents run_catalog/T619_TWIN_NZDCHF and the ours card "
         "run_catalog/T619_NOSWAP; script md5 %s; farm code tree digest %s; prediction of the mini-run: MINI_PRED of the script, written before the first job." % (PROV, info["when"], info["plan_sha"], info["md5"], info["tree"]),
         "",
         MINI_PRED,
         ""]
    L += prediction_block() + [""]
    L += cost_lines(env) + [""]
    n_pass = n_all = 0
    for name in PLAN_NAMES:
        res = results.get(name)
        L.append("=== PLAN %s (owner %s) ===" % (name, OWNER[name]))
        if res is None:
            L += ["  no mini result saved (run --mini %s first)" % name, ""]
            continue
        L.append("  run %s; plan sha256 %s; script md5 %s; farm code tree %s; %s" % (res.get("when"), res.get("plan_sha"), res.get("md5"), res.get("tree"), res.get("core")))
        for j in res["results"]:
            n_all += 1
            n_pass += 1 if j["ok"] else 0
            L.append("%s %s %s %s  %s: %s" % (j["tag"], j.get("kind"), j.get("sym", ""), j.get("era", ""), j.get("arm", ""), "PASS" if j["ok"] else "FAIL"))
            L.append("    " + str(j.get("why", "")))
            for f in j["fail"]:
                L.append("    FAIL: " + f)
            if j.get("mem") is not None:
                L.append("    MemAvailable at the start: %.1f GB" % j["mem"])
            if j.get("wall_s") is not None:
                L.append("    farm wall %s s, peak memory (ru_maxrss) %s MB, %s cycles" % (j.get("wall_s"), j.get("maxrss_mb"), j.get("n_cycles")))
            elif j.get("n_cycles") is not None:
                L.append("    %s cycles" % j.get("n_cycles"))
            L += j["lines"]
            if j.get("identical") is not None:
                L.append("    RESULT: %s%s" % ("IDENTICAL" if j["identical"] else "DIFFERENT", "" if j.get("informative") in (None, True) else " (UNINFORMATIVE: exposure 0)"))
        L.append("")
    L += ["SUMMARY: %d of %d judged jobs PASS (the PIPELINE verdict: documents, held fields, flags, tape, core); the RESULT lines are the first instances of the numbered items and are scored in full by --score." % (n_pass, n_all), ""]
    L += DISCLOSURE + [""]
    L += plain_russian(results) + [""]
    L += duty_commands() + [""]
    L += ["TYPED CAVEATS:",
          "  - DEBT (owner T-616): the invariance of the 7 other dropped parents and the 34 other static-flat parents is mechanism until their rows run (the plan s1n_cure holds the picks only).",
          "  - DEBT (owner T-594): the 71 history documents are re-run by t594_docs; until the full run the verdicts built on them are mixed-core; the gate windows of pause / tpause / gF / gH are the OLD windows.",
          "  - DEBT (owner T-590): the ours cards (7) are owed; until they exist (59) is INCOMPLETE and the T-585 weak_side row is not re-judged.",
          "  - %s: one price path per pair and era; the arms of a cell share it; the farm equals the local engine on every launch of record (tree digest) but no document stores a core stamp; no MT5 oracle (T-243)." % BORDER]
    return "\n".join(L) + "\n"


def cmd_mini_report(env: Env = None, write: str = None) -> int:
    env = env or Env()
    results = {}
    for name in PLAN_NAMES:
        try:
            with io.open(env.result_path % name, encoding="utf-8") as f:
                results[name] = json.load(f)
        except (OSError, ValueError):
            results[name] = None
    have = [r for r in results.values() if r]
    shas = "/".join(S1.file_sha(env.plan_path % n)[:8] for n in PLAN_NAMES if os.path.exists(env.plan_path % n))
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": shas, "md5": script_md5(), "tree": (have[0].get("tree") if have else "n/a")}
    text = render_mini_report(env, results, info)
    path = write or MINI_REPORT
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    env.out("[T-619] mini report written to %s" % rel(path))
    return 0

# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data; subprocess is replaced by a raiser)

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
    """The ladder of _toy by an independent closed form: the factor of knee i is f from knee 2, f + 0.1 x (i + 1 - 4) from knee 4, i clamped to the stop."""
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


def _stops_patch(stop, cap):
    return {"mult_stop_base_buy": stop, "mult_stop_base_sell": stop, "max_lot_base_buy": cap, "max_lot_base_sell": cap}


_PARENTS = (("f_aaaaaaa1", 7, 12.0), ("f_bbbbbbb2", 4, 100.0), ("f_ccccccc3", 4, 1.5), ("f_ddddddd4", 0, 12.0), ("f_eeeeeee5", 8, 12.0))
_EXPO = {"AUDCAD": 5, "EURCAD": 9, "GBPCAD": 9, "GBPCHF": 2, "NZDCHF": 1, "USDCAD": 7, "USDJPY": 3}


def _world(only_c_in=None):
    """The fake seed-1004 draw: the toy base config and five parents per pair.  A (stop 7, cap 12): static ladder flat, the envelope differs (a RETURNED parent); B (stop 4, cap 100): kept by both rules; C (stop 4, cap 1.5):
    dropped by both rules; D (stop 0): nothing to raise; E (stop 8, the ceiling): nothing to raise.  only_c_in: the only pair that keeps parent C (the others lose it)."""
    def base_of(sym):
        return _toy(stop=5, cap=12.0)

    def parents(sym):
        return [p for p in _PARENTS if not (only_c_in is not None and p[0] == "f_ccccccc3" and sym != only_c_in)]

    def fresh_of(sym):
        return {"patch": dict((n, _stops_patch(s, c)) for n, s, c in parents(sym)), "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}

    def levp_of(sym):
        ps = parents(sym)
        return {"chosen": ["champion"] + ["w13_" + n.split("_", 1)[1] for n, _s, _c in ps], "parent_of": dict(("w13_" + n.split("_", 1)[1], n) for n, _s, _c in ps)}
    return base_of, fresh_of, levp_of


def _no_problems(sym, cfg):
    return []


def _cy(direction=1, levels=3, open_time="2010-06-01T00:00:00", close_time="2010-06-02T00:00:00", closed=True, profit=1.0, life=24.0):
    return {"direction": direction, "levels": levels, "open_time": open_time, "close_time": close_time if closed else None, "closed": closed, "profit": profit, "lifetime_hours": life, "close_reason": "tp" if closed else None}


def _doc(cycles, patch=None, static=False, driver="per_side", swap="on", catalog="CAT", run_id="abcd1234", ticks=1000, **kw):
    d = {"symbol": "EURCAD", "window": ["2010-05-20", "2014-12-01"], "catalog": catalog, "run_id": run_id, "deposit": 1.0e7, "arm": kw.get("arm", ""), "config_patch": dict(patch or {}), "static": static, "driver": driver, "swap": swap,
         "ticks": ticks, "cycles_raw": list(cycles)}
    d.update(kw)
    return d


def _deep(n, levels=8):
    return [_cy(1, levels, "2010-06-%02dT00:00:00" % (1 + i % 27), "2010-07-01T00:00:00") for i in range(n)]


def _fake_jobs(rows):
    return [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r in enumerate(rows)]


def _lint_kw(champion=True, jobs=True):
    kw = dict(files_of=lambda j: [], manifest={"files": {}, "batches": []}, written=lambda j: None, problems=_no_problems)
    if champion:
        kw["champion_now"] = lambda sym: ("CAT", "abcd1234ffff")
    if jobs:
        kw["make_jobs"] = _fake_jobs
    return kw


@contextlib.contextmanager
def _fake_card_of(cfg_of=None):
    old = T14.card_of
    T14.card_of = lambda catalog, run_id: {"name": "card.json", "sha": "sha", "path": "p", "doc": {"config": (cfg_of or (lambda c, r: _toy(stop=5, cap=12.0)))(catalog, run_id)}}
    try:
        yield
    finally:
        T14.card_of = old


def _t_helpers(check, near) -> None:
    c1, c2, c3 = _cy(1, 3), _cy(-1, 4, "2010-06-03T00:00:00", "2010-06-04T00:00:00", profit=2.0), _cy(1, 5, "2010-06-05T00:00:00", closed=False, profit=-4.0)
    same = compare_cycles([c1, c2], [c1, c2])
    check(same["identical"] and same["n_only_old"] == 0 and same["n_only_new"] == 0 and same["n_differ"] == 0 and same["first"] is None, "compare_cycles: equal lists are identical")
    sw = compare_cycles([c1, c2], [c2, c1])
    check(not sw["identical"] and sw["n_only_old"] == 0 and sw["n_only_new"] == 0 and sw["n_differ"] == 2 and sw["first"] == 0, "compare_cycles: the same cycles in another order are NOT identical (positions) and no multiset difference")
    sh = compare_cycles([c1, c2], [c1])
    check(not sh["identical"] and sh["n_only_old"] == 1 and sh["n_only_new"] == 0 and sh["n_differ"] == 1 and sh["first"] == 1 and sh["only_old"] == [c2], "compare_cycles: a missing cycle is one cycle only in the old list and a length gap")
    ch = compare_cycles([c1, c2], [c1, c3])
    check(ch["n_only_old"] == 1 and ch["n_only_new"] == 1 and ch["only_old"] == [c2] and ch["only_new"] == [c3] and ch["first"] == 1 and ch["n_differ"] == 1 and ch["n_old"] == 2 and ch["n_new"] == 2, "compare_cycles: one cycle swapped for another: one on each side, first at 1")
    dup = compare_cycles([c1, c1], [c1])
    check(dup["n_only_old"] == 1 and dup["n_only_new"] == 0, "compare_cycles: a duplicated cycle counts as a multiset difference of one")
    check(closed_sum([c1, c2, c3]) == 3.0 and open_sum([c1, c2, c3]) == -4.0 and closed_sum([]) == 0.0 and open_sum([c1]) == 0.0, "closed_sum counts closed profits only, open_sum the open ones")
    check(deepest([c1, c2, c3], 1) == 5 and deepest([c1, c2, c3], -1) == 4 and deepest([], 1) == 0 and deepest([c1], -1) == 0, "deepest: the most levels of one direction, 0 for none")
    check(block_of("EURCAD", "early", "2013-08-01T00:00:00") == ("EURCAD", "early", "2013H2") and block_of("EURCAD", "mid", "2016-02-01T00:00:00") == ("EURCAD", "mid", "2016H1") and block_of("EURCAD", "mid", None)[2] == "no-open-time",
          "block_of: pair, era and the half-year of the open date")
    check(side_of_direction(1) == "buy" and side_of_direction(-1) == "sell" and DIRECTION == {"buy": 1, "sell": -1} and SIDES == ("buy", "sell"), "side_of_direction and DIRECTION")
    check(rel(os.path.join(ROOT, "logs", "t619", "x.json")) == "logs/t619/x.json" and "\\" not in rel(os.path.join(ROOT, "a", "b")), "rel: relative to the repository with forward slashes")
    check(lt(0.04, 0.05) and not lt(0.05, 0.05) and not lt(0.05 + 1e-12, 0.05), "lt: strictly below, a bar met to nine digits is not below it")
    check(num(None) == "n/a" and num(3) == "3" and num(3.0) == "3" and num(2.5) == "2.5", "num")
    check(era_of(["2010-05-20", "2014-12-01"]) == "early" and era_of(("2015-01-20", "2022-05-01")) == "mid" and era_of(["2022-06-01", "2026-07-15"]) == "2022-06-01..2026-07-15" and era_of(None) == "", "era_of: the two history eras by their windows")
    old = (S1.SUB, S1.PAIRS, S1.ERAS)
    with widened(subs=("zz",), pairs=("NZDUSD", "AUDCAD"), eras=("ours",)):
        inside = (S1.SUB, S1.PAIRS, S1.ERAS)
    after = (S1.SUB, S1.PAIRS, S1.ERAS)
    check("zz" in inside[0] and "NZDUSD" in inside[1] and inside[1].count("AUDCAD") == 1 and inside[2][-1] == "ours" and after == old, "widened adds a sub, the pairs not yet known and an era for the call and puts the lists back")
    try:
        with widened(subs=("zz",)):
            raise RuntimeError("x")
    except RuntimeError:
        pass
    check((S1.SUB, S1.PAIRS, S1.ERAS) == old, "widened restores the lists after an exception")
    a = [{"kind": "k", "sym": "A", "era": "early", "sub": "s", "arm": "x", "v": 1}, {"kind": "k", "sym": "B", "era": "early", "sub": "s", "arm": "y", "v": 2}]
    check(rows_equal(a, [dict(r) for r in a]) == [] and rows_equal(a, a[:1]) != [] and rows_equal(a[:1], a) != [], "rows_equal: equal plans, a missing row and an extra row")
    b2 = [dict(a[0], v=9), a[1]]
    pr = rows_equal(a, b2)
    check(len(pr) == 1 and "differs from the rebuilt one in v" in pr[0], "rows_equal names the field that differs: %s" % pr)
    fl = ["--interleaved", "--enable-swap", "--enable-commission"]
    check(noswap_flags(fl) == ["--interleaved", "--enable-commission"] and noswap_flags(["--x"]) == ["--x"] and NO_SWAP_FLAG == "--enable-swap" and fl == ["--interleaved", "--enable-swap", "--enable-commission"], "noswap_flags removes only the swap switch and leaves the input alone")
    check(money_diff(None, None)["d_income"] is None, "money_diff without units is empty")
    u1 = {"income": 110.0, "closed": 100.0, "endmark": 10.0, "floor": 50.0, "trades": 10}
    u0 = {"income": 90.0, "closed": 95.0, "endmark": -5.0, "floor": 40.0, "trades": 8}
    md = money_diff(u1, u0)
    check(near(md["d_closed"], 5.0) and near(md["d_endmark"], 15.0) and near(md["d_income"], 20.0) and near(md["floor_x"], 1.25) and near(md["trades_x"], 1.25) and "d income +20" in fmt_money(md) and "floor x1.250" in fmt_money(md), "money_diff: differences of closed profit, end mark and income, ratios of the two positive floors and of the trades")
    check(fmt_money(money_diff(None, u0)) == "money n/a", "fmt_money without a unit")
    check(word(True) == "HIT" and word(False) == "MISS" and word(None) == "INCOMPLETE", "word")


def _t_pick(check, near) -> None:
    c = lambda sym, e, i=0: {"sym": sym, "exposure": e, "i": i}            # noqa: E731
    got = pick_cure([c("EURCAD", 5), c("EURCAD", 9, 1), c("GBPCAD", 9), c("AUDCAD", 3)])
    check([(x["sym"], x["exposure"]) for x in got] == [("EURCAD", 9), ("GBPCAD", 9)], "pick_cure: per pair the largest exposure, then the two largest pairs, ties by pair order: %s" % [(x["sym"], x["exposure"]) for x in got])
    check(got[0]["i"] == 1, "pick_cure: the largest exposure of a pair, not the first")
    t = pick_cure([c("USDJPY", 4), c("AUDCAD", 4), c("GBPCHF", 4)])
    check([x["sym"] for x in t] == ["AUDCAD", "GBPCHF"], "pick_cure: all tied, the pair order of S1.PAIRS decides: %s" % [x["sym"] for x in t])
    check(pick_cure([c("EURCAD", 5), c("EURCAD", 9)]) == [], "pick_cure: one pair only is not a pick of two")
    check(pick_cure([]) == [], "pick_cure: nothing to pick")
    check(len(pick_cure([c("EURCAD", 5), c("GBPCAD", 4), c("AUDCAD", 3)], take=3)) == 3 and len(pick_cure([c("EURCAD", 5), c("GBPCAD", 4), c("AUDCAD", 3)], take=1)) == 1, "pick_cure: the number taken is a parameter")
    z = pick_cure([c("EURCAD", 0), c("GBPCAD", 0)])
    check([x["sym"] for x in z] == ["EURCAD", "GBPCAD"], "pick_cure: zero exposure is still a pick (the judge calls the identity uninformative)")


def _t_plan_a(check, near) -> None:
    base_of, fresh_of, levp_of = _world()
    doc_of = lambda sym, era, par: {"cycles_raw": _deep(_EXPO[sym])}            # noqa: E731
    rows, notes, info = plan_s1n_cure(base_of, fresh_of, levp_of, doc_of, problems=_no_problems)
    drop = [r for r in rows if r["part"] == "drop"]
    flat_par = [r for r in rows if r["part"] == "flat" and r["arm_kind"] == "par"]
    flat_arm = [r for r in rows if r["part"] == "flat" and r["arm_kind"] == "mdp"]
    check(len(rows) == 6 and len(drop) == 2 and len(flat_par) == 2 and len(flat_arm) == 2, "plan A: 2 drop rows + 2 static parents + 2 static arms = 6: %d" % len(rows))
    check([(r["sym"], r["parent"]) for r in drop] == [("EURCAD", "f_ccccccc3"), ("GBPCAD", "f_ccccccc3")] and [r["exposure"] for r in drop] == [9, 9], "A1: the dropped parents of the two pairs with the largest exposure (ties by pair order): %s" % [(r["sym"], r["parent"]) for r in drop])
    check([(r["sym"], r["arm"]) for r in flat_par] == [("EURCAD", "f_aaaaaaa1"), ("GBPCAD", "f_aaaaaaa1")] and all((r["sym"], r["arm"]) not in [(d["sym"], d["parent"]) for d in drop] for r in flat_par), "A2: never a parent A1 took; the pair may serve both (a different parent): %s" % [(r["sym"], r["arm"]) for r in flat_par])
    check(all(r["era"] == "early" and r["sub"] == SUB_A and r["kind"] == KIND_A and r["interleaved"] is False and r["champion"] == "CAT/abcd1234" for r in rows), "every row: early era, sub s1nc, kind s1nc, per-side driver, the champion of the draw")
    check(all(r["static"] is False and r["stage"] == 1 for r in drop) and all(r["static"] is True and r["stage"] == 2 for r in flat_par + flat_arm), "drop rows: adaptive, stage 1; flat rows: static, stage 2")
    dep = {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}
    d0 = drop[0]
    check(d0["arm"] == "mdp_ccccccc3" and d0["scaled"] == dep and d0["config_patch"] == dict(_stops_patch(4, 1.5), **dep) and d0["parent"] == "f_ccccccc3" and d0["arm_kind"] == "mdp", "the drop arm: name, scaled fields (stops 4 -> 7) and patch = the parent's draw patch plus the raised stops: %s" % d0["config_patch"])
    p0 = flat_par[0]
    check(p0["config_patch"] == _stops_patch(7, 12.0) and p0["parent"] if "parent" in p0 else True, "a static parent row carries the parent's draw patch")
    check("parent" not in p0 and "scaled" not in p0, "a static parent row has no parent and no scaled field")
    a0 = flat_arm[0]
    check(a0["arm"] == "mdp_aaaaaaa1" and a0["parent"] == "f_aaaaaaa1" and a0["scaled"] == {"mult_stop_base_buy": 8, "mult_stop_base_sell": 8}, "the static arm: the stop 7 raised to the ceiling 8: %s" % a0["scaled"])
    check(info["n_dropped"] == 7 and info["n_flat"] == 14 and info["drop"] == [("EURCAD", "f_ccccccc3", 9), ("GBPCAD", "f_ccccccc3", 9)] and info["table"]["parents"] == 35, "info: 7 dropped (C of every pair), 14 static-flat (A and C), the picks with exposure, the table counts: %s" % info["drop"])
    check(len(notes) == 4 and notes[0].startswith("A1 EURCAD f_ccccccc3") and "exposure 9" in notes[0] and notes[2].startswith("A2 EURCAD f_aaaaaaa1"), "notes: one per pick with the exposure")
    # invalid config stops the plan
    try:
        plan_s1n_cure(base_of, fresh_of, levp_of, doc_of, problems=lambda s, c: ["bad field"])
        check(False, "an invalid arm config stops the plan")
    except SystemExit as e:
        check("invalid for the engine" in str(e), "an invalid arm config stops the plan with the validate() message")
    # fewer than two pairs with a dropped parent
    b2, f2, l2 = _world(only_c_in="EURCAD")
    try:
        plan_s1n_cure(b2, f2, l2, doc_of, problems=_no_problems)
        check(False, "one pair with a dropped parent cannot be a pick of two")
    except SystemExit as e:
        check("fewer than two pairs have a dropped parent" in str(e), "one pair with a dropped parent cannot be a pick of two")
    # the pairing lint
    check(a_pairing_problems(rows, base_of, fresh_of) == [], "the pairing lint accepts the plan: %s" % a_pairing_problems(rows, base_of, fresh_of))
    mut = lambda i, **kw: [dict(r, **kw) if k == i else r for k, r in enumerate(rows)]            # noqa: E731
    for label, bad_rows, needle in (("part", mut(0, part="flat"), "none of drop/False/1"), ("stage", mut(0, stage=2), "none of drop/False/1"), ("static", mut(0, static=True), "none of drop/False/1"),
                                    ("name", mut(0, arm="mdp_zzzz"), "name does not follow"), ("scaled", mut(0, scaled={"mult_stop_base_buy": 6}), "differ from the mdp formula"),
                                    ("era", mut(0, era="mid"), "early era"), ("kind", mut(0, kind="s1f"), "early era"), ("sub", mut(0, sub="s1f"), "early era"), ("drv", mut(0, interleaved=True), "early era"),
                                    ("parentpatch", mut(2, config_patch={"x": 1}), "static parent row carries"), ("arm_kind", mut(0, arm_kind="w16"), "neither par nor mdp"), ("unknown parent", mut(0, parent="f_nope"), "not in the seed-1004 draw")):
        got = a_pairing_problems(bad_rows, base_of, fresh_of)
        check(any(needle in g for g in got), "the pairing lint catches a wrong %s: %s" % (label, got))
    no_par = [r for r in rows if not (r["arm_kind"] == "par" and r["arm"] == "f_aaaaaaa1" and r["sym"] == "EURCAD")]
    check(any("no static parent row" in g for g in a_pairing_problems(no_par, base_of, fresh_of)), "a static arm without its static parent row is caught")
    # the rule lint: the corrected rule drops the drop rows, the old rule drops the flat rows
    check(a_rule_problems(rows, base_of, fresh_of) == [], "the rule lint accepts the plan: %s" % a_rule_problems(rows, base_of, fresh_of))
    b_par = "f_bbbbbbb2"
    kept_drop = [dict(rows[0], parent=b_par, arm="mdp_bbbbbbb2", scaled={"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}, config_patch=dict(_stops_patch(4, 100.0), mult_stop_base_buy=7, mult_stop_base_sell=7))]
    check(any("corrected rule KEEPS" in g for g in a_rule_problems(kept_drop, base_of, fresh_of)), "a drop row of a parent the corrected rule keeps is caught")
    changed_flat = [dict(rows[3], part="flat", parent=b_par, arm="mdp_bbbbbbb2", scaled={"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}, config_patch=dict(_stops_patch(4, 100.0), mult_stop_base_buy=7, mult_stop_base_sell=7))]
    check(any("static factor CHANGES" in g for g in a_rule_problems(changed_flat, base_of, fresh_of)), "a flat row of a parent whose static ladder changes is caught")
    stubbed = a_rule_problems(rows, base_of, fresh_of, new_fn=lambda a, b: False, old_fn=lambda a, b: False)
    check(len([g for g in stubbed if "corrected rule KEEPS" in g]) == 2 and len([g for g in stubbed if "static factor CHANGES" in g]) == 2, "the rules are parameters: with stubs that say 'kept' and 'changes' every arm row is flagged: %s" % stubbed)
    check(a_rule_problems(rows, base_of, fresh_of, new_fn=lambda a, b: True, old_fn=lambda a, b: True) == [], "the rules are parameters: with stubs that say 'dropped' and 'flat' no row is flagged")
    # the full lint with the outside world injected
    rep = a_lint(rows, base_of=base_of, fresh_of=fresh_of, expected=rows, exists=lambda p: False, **_lint_kw())
    check(rep["problems"] == [] and rep["n"] == 6 and len(rep["warnings"]) >= 1 and "local f_ parent document missing" in rep["warnings"][0], "a_lint: clean, 6 jobs, a warning for a missing local parent: %s %s" % (rep["problems"][:2], rep["warnings"][:2]))
    rep2 = a_lint(rows, base_of=base_of, fresh_of=fresh_of, expected=rows[:5], exists=lambda p: True, **_lint_kw())
    check(any("the plan has a row the rules do not produce now" in p for p in rep2["problems"]) and any("already exists in the S1f pool" in w for w in rep2["warnings"]), "a_lint: a plan with an extra row is a problem, an S1f document of a drop arm a warning")
    rep3 = a_lint([dict(r, champion="OLD/00000000") if k == 0 else r for k, r in enumerate(rows)], base_of=base_of, fresh_of=fresh_of, exists=lambda p: True, **_lint_kw())
    check(any("champion of today" in p for p in rep3["problems"]), "a_lint: a plan built around another champion is refused by the model's lint")


def _t_twin_spec(check, near) -> None:
    sell_free = lambda sym: _toy(stop=4, cap=100.0, max_lot_base_buy=1.5)            # noqa: E731
    ch = static_changes(sell_free, ("NZDCHF",))
    hand_sell = next(i for i in range(8) if _hand(2.0, 4, 100.0) [i] != _hand(2.0, 7, 100.0)[i]) + 1
    check(list(ch) == ["NZDCHF"] and ch["NZDCHF"]["sides"] == {"sell": hand_sell} and ch["NZDCHF"]["dep"] == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7},
          "static_changes: the sell ladder changes from knee %d (independent closed form), the buy side is held flat by its coefficient cap: %s" % (hand_sell, ch))
    check(static_changes(lambda s: _toy(stop=4, cap=1.5), ("NZDCHF",)) == {}, "static_changes: a champion whose ladder is flat on both sides is not listed")
    check(static_changes(lambda s: _toy(stop=0, cap=100.0), ("NZDCHF",)) == {}, "static_changes: a champion with nothing to raise (stops 0) is not listed")
    both = static_changes(lambda s: _toy(stop=4, cap=100.0), ("NZDCHF",))
    check(both["NZDCHF"]["sides"] == {"buy": hand_sell, "sell": hand_sell}, "static_changes: both sides when both ladders change")
    spec = plan_twin_local(sell_free, lambda s: "run_catalog/X/card.json.gz", lambda s: True, ("NZDCHF",))
    leg = spec["legs"]["NZDCHF"]
    check(spec["schema"] == 1 and sorted(leg["arms"]) == ["base", "mdp", "sell_up"] and leg["arms"]["base"] == {} and leg["arms"]["sell_up"] == {"mult_stop_base_sell": 7} and leg["arms"]["mdp"] == {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}
          and leg["first_knee"] == {"sell": hand_sell} and leg["card"] == "run_catalog/X/card.json.gz" and leg["window"] == list(OURS_WINDOW) and leg["reference"] == rel(OLD_TWIN % "NZDCHF"), "plan_twin_local: base, the changed side alone, and the whole mdp patch: %s" % spec)
    spec2 = plan_twin_local(both and (lambda s: _toy(stop=4, cap=100.0)), lambda s: "c", lambda s: True, ("NZDCHF",))
    check(sorted(spec2["legs"]["NZDCHF"]["arms"]) == ["base", "buy_up", "mdp", "sell_up"], "plan_twin_local: one arm per changed side plus mdp")
    spec3 = plan_twin_local(lambda s: _toy(stop=4, cap=100.0, mult_stop_base_sell=8, max_open_orders_base_sell=8), lambda s: "c", lambda s: True, ("NZDCHF",))
    check(sorted(spec3["legs"]["NZDCHF"]["arms"]) == ["base", "buy_up"] if "NZDCHF" in spec3["legs"] else True, "plan_twin_local: an arm whose patch equals the mdp patch is not run twice (the sell side at its ceiling)")
    check(plan_twin_local(sell_free, lambda s: "c", lambda s: False, ("NZDCHF",))["legs"] == {}, "plan_twin_local: a champion without a saved twin gets no leg")
    docs = {"NZDCHF": {"x": 1}}
    check(a_local_problems(spec, sell_free, lambda s: docs.get(s), ("NZDCHF",)) == [], "a_local_problems: the spec is clean: %s" % a_local_problems(spec, sell_free, lambda s: docs.get(s), ("NZDCHF",)))

    def bad(**kw):
        sp = json.loads(json.dumps(spec))
        for k, v in kw.items():
            sp["legs"]["NZDCHF"][k] = v
        return a_local_problems(sp, sell_free, lambda s: docs.get(s), ("NZDCHF",))
    check(any("first knees" in p for p in bad(first_knee={"sell": hand_sell + 1})), "a_local_problems: a wrong first knee is caught")
    check(any("not the champion's patch" in p for p in bad(arms={"base": {}, "mdp": {"mult_stop_base_sell": 7}})), "a_local_problems: a wrong mdp arm is caught")
    check(any("base arm" in p for p in bad(arms={"mdp": {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}})), "a_local_problems: a missing base arm is caught")
    check(any("not a raised stop" in p for p in bad(arms={"base": {}, "mdp": {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}, "x": {"mult_stop_base_sell": 3}})), "a_local_problems: an arm that lowers a stop is caught")
    check(any("no twin is owed" in p for p in a_local_problems(spec, lambda s: _toy(stop=4, cap=1.5), lambda s: docs.get(s), ("NZDCHF",))), "a_local_problems: a leg whose ladder is flat is caught")
    check(any("cannot be read" in p for p in a_local_problems(spec, sell_free, lambda s: None, ("NZDCHF",))), "a_local_problems: an unreadable saved twin is caught")


def _t_plan_b(check, near) -> None:
    names = ["EURCAD_cap_2010-05-20_2014-12-01.json.gz", "EURCAD_noop_2010-05-20_2014-12-01.json.gz", "EURCAD_gF_2015-01-20_2022-05-01.json.gz", "EURCAD_noop_2015-01-20_2022-05-01.json.gz", "NZDUSD_pause_2010-05-20_2014-12-01.json.gz",
             "EURUSD_cap_2010-05-20_2014-12-01.json.gz", "EURCAD_cap4_2010-05-20_2014-12-01.json.gz", "README.txt"]
    idx = b_index("/h", listdir=lambda d: names)
    check([(s, e, a) for s, e, a, _p in idx] == [("NZDUSD", "early", "pause"), ("EURCAD", "early", "cap"), ("EURCAD", "early", "noop"), ("EURCAD", "mid", "gF"), ("EURCAD", "mid", "noop")],
          "b_index: the seven legs of T-508 only (EURUSD is out), the seven arms and the noop, the family arms cap4 and the like are out: %s" % [(s, e, a) for s, e, a, _p in idx])
    check(idx[1][3].replace("\\", "/") == "/h/EURCAD_cap_2010-05-20_2014-12-01.json.gz", "b_index: the path of the file")
    check(B_LEGS == ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF", "EURCAD", "GBPCAD", "NZDCHF") and B_ARMS == ("cap", "cap2", "cap3", "gF", "gH", "pause", "tpause") and B_EXPECT == {"arm": 71, "control": 14} and B_CONTROL == "noop", "the arms, legs and counts of the reader")
    docs = {}
    for k, (s, e, a, p) in enumerate(idx):
        docs[p] = _doc(_deep(2 + k), patch={"max_spread": 50 + k} if a != "noop" else {"max_spread": 50}, driver="per_side", ticks=500 + k, arm=a, catalog="CAT_" + s, run_id="abcd1234ffff", size=0)
    docs[idx[2][3]]["swap"] = None
    del docs[idx[2][3]]["swap"]
    rows, notes, info = plan_t594_docs(idx, lambda p: docs[p], size_of=lambda p: 123)
    check(len(rows) == 5 and info["arms"] == 3 and info["controls"] == 2 and info["by_arm"] == {"pause": 1, "cap": 1, "noop": 2, "gF": 1}, "plan_t594_docs: 3 arm documents + 2 controls: %s" % info["by_arm"])
    r0 = rows[1]
    check(r0["kind"] == KIND_B and r0["sub"] == SUB_B and r0["sym"] == "EURCAD" and r0["era"] == "early" and r0["arm"] == "cap" and r0["role"] == "arm" and r0["stage"] == 2 and r0["catalog"] == "CAT_EURCAD" and r0["run_id"] == "abcd1234"
          and r0["champion"] == "CAT_EURCAD/abcd1234" and r0["deposit"] == 1.0e7 and r0["swap"] == "on" and r0["static"] is False and r0["interleaved"] is False and r0["old_cycles"] == 3 and r0["old_ticks"] == 501 and r0["old_bytes"] == 123, "an arm row: the document's own identity: %s" % r0)
    check(rows[2]["role"] == "control" and rows[2]["stage"] == 1 and rows[2]["arm"] == "noop", "a control row: role control, stage 1")
    check(rows[3]["swap"] == "on", "a document without the swap key re-runs with swap on")
    docs[idx[0][3]]["driver"] = "interleaved"
    docs[idx[0][3]]["static"] = True
    docs[idx[0][3]]["swap"] = "off"
    r1 = plan_t594_docs(idx[:1], lambda p: docs[p])[0][0]
    check(r1["interleaved"] is True and r1["static"] is True and r1["swap"] == "off" and r1["old_bytes"] is None, "the route flags and the swap switch of the document are carried into the row")
    docs2 = dict(docs)
    docs2[idx[1][3]] = dict(docs[idx[1][3]], catalog="OTHER")
    n2 = plan_t594_docs(idx, lambda p: docs2[p])[1]
    check(len(n2) == 1 and "EURCAD" in n2[0] and "2 different champions" in n2[0], "two champions in one leg are said: %s" % n2)
    try:
        plan_t594_docs(idx, lambda p: None)
        check(False, "an unreadable document stops the plan")
    except SystemExit as e:
        check("cannot be read" in str(e), "an unreadable document stops the plan")
    with _fake_card_of():
        jobs = b_jobs(rows)
        check(len(jobs) == 5 and len(set(j["key"] for j in jobs)) == 5 and jobs[0]["catalog"] == "CAT_NZDUSD" and jobs[0]["run_id"] == "abcd1234" and jobs[0]["sub"] == SUB_B and jobs[0]["swap"] == "on" and jobs[0]["deposit"] == 1.0e7
              and jobs[0]["config_patch"] == rows[0]["config_patch"] and jobs[0]["arm"] == "pause" and jobs[0]["d0"] == "2010-05-20" and jobs[0]["d1"] == "2014-12-01" and jobs[3]["d0"] == "2015-01-20", "b_jobs: the document's own champion, patch, arm, deposit and window")
        check(jobs[0]["est_mb"] == 14964 and jobs[3]["est_mb"] == 27369, "b_jobs: the memory price of the window (15.0 GB early, 27.4 GB mid): %s %s" % (jobs[0]["est_mb"], jobs[3]["est_mb"]))
        check(b_jobs([dict(rows[0], est_mb=1234)])[0]["est_mb"] == 1234 and b_jobs([dict(rows[0], swap="off")])[0]["swap"] == "off" and b_jobs([dict(rows[0], interleaved=True)])[0]["interleaved"] is True and b_jobs([dict(rows[0], static=True)])[0]["static"] is True,
              "b_jobs: an explicit price, swap, driver and route survive")
        full = lambda: [dict(r) for r in rows]            # noqa: E731
        rep = b_lint(full(), expected=full(), exists=lambda p: True, today_of=lambda s: ("CAT_" + s, "abcd1234ffff"), expect={"arm": 3, "control": 2}, **_lint_kw(False, False))
        check(rep["problems"] == [] and rep["warnings"] == [] and rep["n"] == 5, "b_lint: clean on the plan: %s %s" % (rep["problems"][:3], rep["warnings"][:3]))
        rep = b_lint(full(), exists=lambda p: True, today_of=lambda s: ("OTHER", "ffffffff00"), expect={"arm": 3, "control": 2}, **_lint_kw(False, False))
        check(rep["problems"] == [] and len([w for w in rep["warnings"] if "champion of today is not" in w]) >= 1, "b_lint: a champion that moved since the documents is a warning, not a problem")
        rep = b_lint(full(), exists=lambda p: True, today_of=None, **_lint_kw(False, False))
        check(any("holds 3 arm documents, the reader's count is 71" in p for p in rep["problems"]) and any("2 control documents, the reader's count is 14" in p for p in rep["problems"]), "b_lint: the counts of the reader (71 + 14) are demanded")
        rep = b_lint(full(), exists=lambda p: False, today_of=None, expect={"arm": 3, "control": 2}, **_lint_kw(False, False))
        check(len([p for p in rep["problems"] if "is gone" in p]) == 5, "b_lint: a saved document that is gone is a problem for every row")
        rep = b_lint([dict(r, kind="x") if k == 0 else r for k, r in enumerate(full())], exists=lambda p: True, expect={"arm": 3, "control": 2}, **_lint_kw(False, False))
        check(any("are not those of the history re-run" in p for p in rep["problems"]), "b_lint: a foreign kind is caught")
        rep = b_lint([dict(r, role="control") if k == 1 else r for k, r in enumerate(full())], exists=lambda p: True, expect={"arm": 3, "control": 2}, **_lint_kw(False, False))
        check(any("does not match the arm" in p for p in rep["problems"]), "b_lint: a role that does not match the arm is caught")
        rep = b_lint(full(), expected=full()[:4], exists=lambda p: True, expect={"arm": 3, "control": 2}, **_lint_kw(False, False))
        check(any("the plan has a row the rules do not produce now" in p for p in rep["problems"]), "b_lint: the plan against the plan the documents give now")
        other = full()
        other[2] = dict(other[2], run_id="eeeeeeee")
        rep = b_lint(other, exists=lambda p: True, expect={"arm": 3, "control": 2}, **_lint_kw(False, False))
        check(any("EURCAD: the saved documents ran on 2 different champions" in w for w in rep["warnings"]), "b_lint: two cards in one leg are a warning: %s" % rep["warnings"])


def _t_plan_c(check, near) -> None:
    doc = _doc(_deep(3), swap="off", ticks=777, arm="control", catalog="CAT_USDCAD", run_id="abcd1234ffff")
    rows, notes = plan_t590_noswap(lambda p: doc)
    r = rows[0]
    check(len(rows) == 1 and r["sym"] == "USDCAD" and r["era"] == "early" and r["arm"] == "" and r["config_patch"] == {} and r["sub"] == SUB_C and r["kind"] == KIND_C and r["swap"] == "off" and r["catalog"] == "CAT_USDCAD" and r["run_id"] == "abcd1234"
          and r["champion"] == "CAT_USDCAD/abcd1234" and r["stage"] == 1 and r["old_cycles"] == 3 and r["old_ticks"] == 777 and r["old"].endswith("USDCAD_2010-05-20_2014-12-01.json.gz") and "logs/t485_hist_swap0/common" in r["old"], "the parity row: the saved swap-off document's own card, no patch, swap off: %s" % r)
    check(len(notes) == 1 and "3 cycles" in notes[0], "the parity note")
    try:
        plan_t590_noswap(lambda p: dict(doc, swap="on"))
        check(False, "a document with swap on is not a swap-off parity document")
    except SystemExit as e:
        check("not a swap-off document" in str(e), "a document with swap on is refused")
    try:
        plan_t590_noswap(lambda p: None)
        check(False, "an unreadable document stops the plan")
    except SystemExit as e:
        check("cannot be read" in str(e), "an unreadable swap-off document stops the plan")
    check(swap0_path("USDCAD", "mid").replace("\\", "/").endswith("logs/t485_hist_swap0/common/USDCAD_2015-01-20_2022-05-01.json.gz"), "swap0_path: the T-532 layout")
    flags = ["--interleaved", "--enable-swap", "--check-stop-out", "--reference-deposit", "90000"]
    ours = plan_ours(lambda s: {"x": 1}, flags, problems=_no_problems)
    check(ours["window"] == list(OURS_WINDOW) and ours["flags"] == ["--interleaved", "--check-stop-out", "--reference-deposit", "90000"] and ours["flags_control"] == flags and sorted(ours["legs"]) == sorted(C_LEGS) and ours["study"] == "t619_noswap"
          and ours["legs"]["USDCAD"] == {"key": "noswap", "catalog": "run_catalog/T619_NOSWAP/USDCAD", "control": "run_catalog/T608_RERUN/USDCAD/champion.json"}, "plan_ours: the control's flags minus the swap switch, the seven legs of T-508, the catalogs: %s" % ours["legs"]["USDCAD"])
    try:
        plan_ours(lambda s: {"x": 1}, flags, problems=lambda s, c: ["bad"])
        check(False, "an invalid padded config stops the plan")
    except SystemExit as e:
        check("invalid for the engine" in str(e), "an invalid padded config stops the plan")
    with _fake_card_of():
        rep = c_lint(rows, ours, flags, exists=lambda p: True, expected=rows, **_lint_kw(False, False))
        check(rep["problems"] == [] and rep["warnings"] == [] and rep["n"] == 1, "c_lint: clean: %s %s" % (rep["problems"][:3], rep["warnings"][:3]))
        bad = lambda **kw: c_lint(rows, dict(ours, **kw), flags, exists=lambda p: True, **_lint_kw(False, False))["problems"]            # noqa: E731
        check(any("ours window" in p for p in bad(window=["2022-06-01", "2026-07-14"])), "c_lint: a wrong window is caught")
        check(any("still carry" in p for p in bad(flags=flags)), "c_lint: flags that still carry the swap switch are caught")
        check(any("minus --enable-swap" in p for p in bad(flags=["--x"])), "c_lint: flags that are not the control's minus the swap switch are caught")
        check(any("control flags of the spec differ" in p for p in bad(flags_control=["--x"])), "c_lint: control flags that are not today's are caught")
        check(any("seven legs of T-508" in p for p in bad(legs=dict((k, v) for k, v in ours["legs"].items() if k != "USDCAD"))), "c_lint: a missing leg is caught")
        check(any("not a card 'noswap'" in p for p in bad(legs=dict(ours["legs"], USDCAD={"key": "x", "catalog": "run_catalog/T619_NOSWAP/USDCAD", "control": "c"}))), "c_lint: a wrong key is caught")
        check(any("is gone" in p for p in c_lint(rows, ours, flags, exists=lambda p: False, **_lint_kw(False, False))["problems"]), "c_lint: the saved document is gone")
        w = c_lint(rows, ours, flags, exists=lambda p: p.endswith("swap0") or "swap0" in p or "t485_hist_swap0" in p.replace("\\", "/"), **_lint_kw(False, False))["warnings"]
        check(len(w) == 7 and "ours control card" in w[0], "c_lint: a missing control card is a warning per leg: %d" % len(w))
        bad_row = [dict(rows[0], swap="on")]
        check(any("parity row is kind" in p for p in c_lint(bad_row, ours, flags, exists=lambda p: True, **_lint_kw(False, False))["problems"]), "c_lint: a parity row with swap on is caught")
        check(any("the plan lacks a row" in p for p in c_lint(rows, ours, flags, exists=lambda p: True, expected=rows + [dict(rows[0], sym="EURCAD")], **_lint_kw(False, False))["problems"]), "c_lint: the plan against the plan now")
    check(C_LEGS == B_LEGS and C_PARITY == ("USDCAD", "early"), "the pairs of T-590 are the seven of T-508 and the parity job is the smallest saved document")


def _t_judge(check, near) -> None:
    row = {"sym": "EURCAD", "era": "early", "arm": "mdp_ccccccc3", "kind": KIND_A, "config_patch": dict(_stops_patch(4, 1.5), mult_stop_base_buy=7, mult_stop_base_sell=7), "static": False, "interleaved": False, "scaled": {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}}
    parent = _toy(stop=5, cap=12.0)
    parent.update(_stops_patch(4, 1.5))
    ref = _doc(_deep(3) + [_cy(1, 2)], patch=_stops_patch(4, 1.5))
    arm = _doc(_deep(3) + [_cy(1, 2)], patch=row["config_patch"], arm="mdp_ccccccc3")
    meta = {"wall_s": 200.0, "maxrss_mb": 9000.0}
    j = judge_doc("A1", row, arm, meta, ref, "the local parent", parent_cfg=parent)
    check(j["ok"] and j["identical"] is True and j["exposure"] == 3 and j["informative"] is True and j["cmp"]["identical"] and j["wall_s"] == 200.0 and j["maxrss_mb"] == 9000.0 and j["n_cycles"] == 4 and j["fail"] == [], "judge_doc: an identical, exposed arm passes: %s" % j["fail"])
    check(sum(1 for ln in j["lines"] if "HELD" in ln) == 2 and any("exposure: 3 baskets" in ln for ln in j["lines"]) and any("0 positions differ" in ln for ln in j["lines"]), "judge_doc: the held fields, the exposure and the comparison are printed")
    j0 = judge_doc("A1", row, None, None, ref, "ref", parent_cfg=parent)
    check(not j0["ok"] and j0["fail"] == ["no farm document"], "judge_doc: no document fails")
    check(any("config_patch differs" in f for f in judge_doc("A1", row, dict(arm, config_patch={}), meta, ref, "ref", parent_cfg=parent)["fail"]), "judge_doc: a patch that is not the asked one fails")
    nh = dict(row["config_patch"], mult_stop_base_buy=6)
    j2 = judge_doc("A1", dict(row, config_patch=row["config_patch"]), dict(arm, config_patch=nh), meta, ref, "ref", parent_cfg=parent)
    check(any("mult_stop_base_buy: asked 7, the document holds 6" in f for f in j2["fail"]), "judge_doc: a scaled field that does not hold the asked value fails: %s" % j2["fail"])
    for label, kw in (("static", dict(static=True)), ("driver", dict(driver="interleaved")), ("swap", dict(swap="off"))):
        check(any("static / driver / swap" in f for f in judge_doc("A1", row, dict(arm, **kw), meta, ref, "ref", parent_cfg=parent)["fail"]), "judge_doc: a wrong %s fails" % label)
    check(judge_doc("A1", dict(row, swap="off"), dict(arm, swap="off"), meta, ref, "ref", parent_cfg=parent)["ok"], "judge_doc: swap off is fine when asked")
    check(judge_doc("A1", dict(row, static=True, interleaved=True), dict(arm, static=True, driver="interleaved", config_patch=dict(row["config_patch"], use_adx_gate=False)), meta, ref, "ref", parent_cfg=parent)["ok"], "judge_doc: static and interleaved are fine when asked (the farm worker adds use_adx_gate False)")
    check(any("ran on CAT/abcd1234" in f or "the row names" in f for f in judge_doc("A1", dict(row, catalog="OTHER", run_id="ffffffff"), arm, meta, ref, "ref", parent_cfg=parent)["fail"]), "judge_doc: a document of another champion card fails")
    check(judge_doc("A1", dict(row, catalog="CAT", run_id="abcd1234ffffffff"), arm, meta, ref, "ref", parent_cfg=parent)["ok"], "judge_doc: the run id is compared by its first eight characters")
    check(any("tape differs: 1000 ticks against 999" in f for f in judge_doc("A1", dict(row, old_ticks=999), arm, meta, ref, "ref", parent_cfg=parent)["fail"]), "judge_doc: a tape that is not the saved document's fails")
    check(any("against 7 in the reference" in f for f in judge_doc("A1", row, arm, meta, ref, "ref", parent_cfg=parent, same_tape=7)["fail"]), "judge_doc: a tape that is not the reference's fails")
    check(any("reference document is not available" in f for f in judge_doc("A1", row, arm, meta, None, "ref", parent_cfg=parent)["fail"]), "judge_doc: no reference fails")
    diff = judge_doc("A1", row, dict(arm, cycles_raw=_deep(3) + [_cy(1, 9)]), meta, ref, "ref", parent_cfg=parent)
    check(diff["ok"] and diff["identical"] is False and diff["cmp"]["n_only_old"] == 1 and diff["cmp"]["n_only_new"] == 1 and diff["cmp"]["n_differ"] == 1, "judge_doc: a different cycle list is a RESULT, not a failure of the pipeline")
    check(any("the changed route did not fire" in f for f in judge_doc("A2", row, arm, meta, ref, "adaptive", parent_cfg=parent, must_differ=True)["fail"]) and judge_doc("A2", row, diff and dict(arm, cycles_raw=[_cy(1, 9)]), meta, ref, "adaptive", parent_cfg=parent, must_differ=True)["ok"],
          "judge_doc: must_differ fails an identical document (the static route did not fire) and passes a different one")
    flat = judge_doc("A1", row, dict(arm, cycles_raw=[_cy(1, 2)]), meta, dict(ref, cycles_raw=[_cy(1, 2)]), "ref", parent_cfg=parent)
    check(flat["ok"] and flat["identical"] and flat["exposure"] == 0 and flat["informative"] is False and any("UNINFORMATIVE" in ln for ln in flat["lines"]), "judge_doc: an identical document with exposure 0 is UNINFORMATIVE")
    noscaled = judge_doc("B1", {"sym": "EURCAD", "era": "early", "arm": "cap", "kind": KIND_B, "config_patch": {"max_spread": 50}, "static": False, "interleaved": False}, _doc(_deep(1), patch={"max_spread": 50}, arm="cap"), None, ref, "old")
    check(noscaled["ok"] and noscaled["exposure"] is None and noscaled["informative"] is None and noscaled["wall_s"] is None, "judge_doc: a row without scaled fields has no exposure; no sidecar leaves the timings empty")
    # the twin judge
    base_cy = [_cy(1, 3), _cy(-1, 10), _cy(-1, 4)]
    tw = {"tape_equal": True, "cycles": base_cy, "patch": {}}
    jt = judge_twin("L1", "base", tw, base_cy, "the saved twin")
    check(jt["ok"] and jt["identical"] is True and jt["deepest"] == {"buy": 3, "sell": 10} and jt["n_cycles"] == 3 and jt["only_deep"] is None, "judge_twin: the base twin identical to the saved twin: %s" % jt["fail"])
    check(not judge_twin("L1", "base", dict(tw, tape_equal=False), base_cy, "ref")["ok"] and judge_twin("L1", "base", None, base_cy, "ref")["fail"] == ["no twin document"], "judge_twin: a tape that is not the card's fails; no document fails")
    deep_diff = {"tape_equal": True, "cycles": [_cy(1, 3), _cy(-1, 10), _cy(-1, 12)], "patch": {}}
    j3 = judge_twin("L2", "sell_up", deep_diff, base_cy, "the base twin", knees={"sell": 11})
    check(j3["ok"] and j3["identical"] is False, "judge_twin: a different arm is a result, not a failure")
    check(j3["only_deep"] is False, "judge_twin: the cycles that differ (the sell cycle of 4 levels leaves, the one of 12 comes) are not all at or beyond knee 11: %s" % j3["only_deep"])
    deep_only = {"tape_equal": True, "cycles": [_cy(1, 3), _cy(-1, 10), _cy(-1, 4), _cy(-1, 12, "2011-01-01T00:00:00")], "patch": {}}
    j4 = judge_twin("L2", "sell_up", deep_only, base_cy, "the base twin", knees={"sell": 11})
    check(j4["only_deep"] is True and j4["cmp"]["n_only_new"] == 1 and any("opened the first changed knee of their side (sell knee 11): 1" in ln for ln in j4["lines"]), "judge_twin: every differing cycle is a sell basket at or beyond knee 11")
    check(j4["exposure"] == 0 and j4["informative"] is False and any("exposure: 0 baskets of the reference" in ln and "REACH" in ln for ln in j4["lines"]), "judge_twin: the base twin opens no sell basket of 11 levels (deepest 10): exposure 0, REACH")
    base_deep = base_cy + [_cy(-1, 11, "2023-03-01T00:00:00")]
    j6 = judge_twin("L2", "sell_up", {"tape_equal": True, "cycles": list(base_deep), "patch": {}}, base_deep, "the base twin", knees={"sell": 11})
    check(j6["exposure"] == 1 and j6["informative"] is True and any("the arm was exposed to the raised stop" in ln for ln in j6["lines"]) and twin_exposure(base_deep, {"sell": 11}) == 1 and twin_exposure(base_deep, {"sell": 12}) == 0 and twin_exposure(base_deep, {"buy": 3}) == 1 and twin_exposure(base_deep, {}) == 0 and twin_exposure(base_deep, None) == 0,
          "judge_twin / twin_exposure: a basket of exactly the first changed knee is exposure, a side that does not change is not")
    j5 = judge_twin("L2", "sell_up", dict(deep_only, cycles=base_cy + [_cy(1, 12, "2011-01-01T00:00:00")]), base_cy, "the base twin", knees={"sell": 11})
    check(j5["only_deep"] is False, "judge_twin: a deep BUY cycle is not a sell basket at the first changed knee")
    check(judge_twin("L2", "x", tw, None, "none")["cmp"] is None, "judge_twin: no reference leaves the comparison empty")
    # the ours judge
    import t616_ours_combo as OC
    flags = ["--interleaved", "--enable-swap", "--x"]
    ns = noswap_flags(flags)
    ctrl = {"fp": "FPC", "tick_count": 9, "tick_sha": "S", "pad": 0.3, "window": ["2022-06-01", "2026-07-15"], "digests": ["a", "b", "c"], "flags": flags}
    facts = {"fp": "FPN", "tick_count": 9, "tick_sha": "S", "pad": 0.3, "window": ["2022-06-01", "2026-07-15"], "digests": ["a", "b", "c"], "flags": ns, "core": EXPECT_CORE, "stopped_out": False, "n_cycles": 3}
    fps = {"asked": "FPN", "ctrl": "FPC"}
    jo = judge_ours("USDCAD", facts, ctrl, ns, flags, fps, EXPECT_CORE)
    check(jo["ok"] and jo["identical"] is True and jo["cmp"]["n_differ"] == 0 and jo["n_cycles"] == 3 and jo["tag"] == "C2", "judge_ours: a clean card passes: %s" % jo["fail"])
    for label, kw, needle in (("flags", dict(flags=flags), "worker flags"), ("fp", dict(fp="X"), "input fingerprint of the card"), ("tick", dict(tick_count=8), "tick count"), ("sha", dict(tick_sha="T"), "tick-cache sha256"), ("pad", dict(pad=0.0), "spread pad"),
                              ("window", dict(window=["a", "b"]), "window differs"), ("core", dict(core="deadbeef"), "core of the card"), ("stop", dict(stopped_out=True), "stopped out")):
        g = judge_ours("USDCAD", dict(facts, **kw), ctrl, ns, flags, fps, EXPECT_CORE)
        check(any(needle in f for f in g["fail"]), "judge_ours: a wrong %s fails: %s" % (label, g["fail"]))
    check(any("still carries" in f for f in judge_ours("USDCAD", dict(facts, flags=flags), ctrl, ns, flags, fps, EXPECT_CORE)["fail"]), "judge_ours: a card that still carries the swap switch fails")
    check(any("not the champion of today" in f for f in judge_ours("USDCAD", facts, dict(ctrl, fp="OLD"), ns, flags, fps, EXPECT_CORE)["fail"]), "judge_ours: a control that is not the champion of today fails")
    check(any("flag change was not applied" in f for f in judge_ours("USDCAD", dict(facts, fp="FPC"), ctrl, ns, flags, dict(fps, asked="FPC"), EXPECT_CORE)["fail"]), "judge_ours: the control's own fingerprint means the flag change was not applied")
    check(any("core of the card" in f for f in judge_ours("USDCAD", facts, ctrl, ns, flags, fps, "deadbeef")["fail"]), "judge_ours: a local core that differs fails")
    check(judge_ours("USDCAD", None, ctrl, ns, flags, fps, EXPECT_CORE)["fail"] == ["no card with cycles"] and not judge_ours("USDCAD", dict(facts, n_cycles=0), ctrl, ns, flags, fps, EXPECT_CORE)["ok"], "judge_ours: no card, or a card without cycles, fails")
    dj = judge_ours("USDCAD", dict(facts, digests=["a", "x", "c", "d"], n_cycles=4), ctrl, ns, flags, fps, EXPECT_CORE)
    check(dj["ok"] and dj["identical"] is False and dj["cmp"]["n_differ"] > 0, "judge_ours: cycles that differ from the control's are a result, not a failure")
    check(OC.card_facts(None)["n_cycles"] == 0, "the card facts of no card")


class _Fake:
    """A fake world for the commands: the farm documents (by job key and by path), the references, the calls."""

    def __init__(self, td, same=True):
        self.td, self.same = td, same
        self.out = []
        self.store, self.written, self.refs, self.calls = {}, set(), {}, []
        self.index_b = []
        self.waits, self.mem_seq, self.static_same = [], [], False
        self.base_cycles = [_cy(1, 3), _cy(-1, 10, "2023-01-02T00:00:00", "2023-01-09T00:00:00"), _cy(-1, 4, "2023-02-02T00:00:00", "2023-02-03T00:00:00")]
        self.mem = (True, 150.0)

    def put(self, path, doc):
        self.refs[os.path.normpath(path)] = doc

    def get(self, path):
        return self.refs.get(os.path.normpath(path))

    def key(self, r):
        return "%s|%s|%s|%s" % (r["sub"], r["sym"], r["era"], r["arm"])

    def cycles_for(self, r):
        extra = [] if self.same else [_cy(-1, 9, "2012-01-01T00:00:00")]
        if r["kind"] == KIND_A:
            par = r.get("parent") or r["arm"]
            local = self.get(S1.local_ref_path(r["sym"], r["era"], par, "pool"))["cycles_raw"]
            if r.get("arm_kind") == "par":
                if self.static_same:
                    return list(local)
                return local + [_cy(1, 9 + S1.PAIRS.index(r["sym"]), "2012-02-01T00:00:00")]            # the static route fired: another cycle list than the adaptive parent (a different one for every pair)
            if r.get("part") == "drop":
                return local + extra
            sp = [x for x in self.rows_a if x.get("arm_kind") == "par" and x["sym"] == r["sym"] and x["arm"] == par][0]
            return self.store[self.key(sp)]["cycles_raw"] + extra
        return self.get(os.path.join(ROOT, r["old"]))["cycles_raw"] + extra

    def make_doc(self, r):
        patch, _a = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        return _doc(self.cycles_for(r), patch=patch, static=bool(r.get("static")), driver="interleaved" if r.get("interleaved") else "per_side", swap=r.get("swap", "on"), catalog=r.get("catalog", "CAT"),
                    run_id=r.get("run_id", "abcd1234"), ticks=r.get("old_ticks") or 1000)

    def run_jobs(self, jobs, out):
        for j in jobs:
            self.calls.append(j["key"])
            self.written.add(j["key"])
            doc = self.make_doc(j["row"])
            self.store[j["key"]] = doc
            self.put(S1.farm_path(j["row"]), doc)
        return 0


def _card_json(fp, flags, core=EXPECT_CORE, cycles=None, window=OURS_WINDOW, ticks=9, sha="S", pad=0.3, stopped=False):
    cyc = cycles if cycles is not None else [{"direction": 1, "levels": 3, "profit": 1.0}, {"direction": -1, "levels": 4, "profit": 2.0}]
    return {"input_fp": fp, "worker_flags": list(flags), "window": list(window), "payload": {"tick_count": ticks, "tick_cache_sha256": sha, "spread_pad_pips": pad, "provenance": {"core_sha256": core + "0" * 56},
                                                                                              "stop_out": {"outcome": {"stopped_out": stopped}}, "total_seconds": 300.0, "peak_memory_mb": 8000.0, "cycles": cyc}}


def _mk_env(td, fk, mem_ok=True):
    base_of, fresh_of, levp_of = _world()
    sell_free = _toy(stop=4, cap=100.0, max_lot_base_buy=1.5)
    flags = ["--interleaved", "--enable-swap", "--x"]
    fp = lambda sym, cfg, fl: "fp:" + hashlib.md5((sym + canon(cfg) + canon(fl)).encode("utf-8")).hexdigest()[:8]            # noqa: E731
    pad = {"padded": 1}
    log = fk.out

    def dispatch(sym, jobs, fl, cat, out):
        fk.calls.append("dispatch " + sym)
        os.makedirs(cat, exist_ok=True)
        with io.open(os.path.join(cat, "noswap.json"), "w", encoding="utf-8") as f:
            json.dump(_card_json(fp(sym, jobs["noswap"], fl), fl, cycles=[{"direction": 1, "levels": 3, "profit": 1.5}, {"direction": -1, "levels": 4, "profit": 2.5}] if not fk.same else None), f)
        return {}, {}
    env = Env(out=log.append, farm=object(), base_of=lambda sym: sell_free if sym == "NZDCHF" else base_of(sym), fresh_of=fresh_of, levp_of=levp_of, read_doc=lambda p: fk.get(p), check_code=lambda: 0,
              wait_for_memory=lambda farm, gb, wait, **kw: (fk.waits.append((gb, wait)), fk.mem_seq.pop(0) if fk.mem_seq else fk.mem)[1], run_jobs=fk.run_jobs, core_of_farm=lambda farm: EXPECT_CORE, local_core=lambda: EXPECT_CORE, padded_of=lambda sym: dict(pad, sym=sym),
              flags_now=lambda: list(flags), fp_fn=fp, read_card=lambda path: json.load(io.open(path, encoding="utf-8")), dispatch=dispatch, heavy_wait=lambda label, out=None: True,
              sleep=lambda s: None, tree_digest=lambda: "treedigest12", cards=contextlib.nullcontext, written=lambda job: job["key"] in fk.written, jobs_of=lambda name, rows: [{"key": fk.key(r), "row": r, "plan": name} for r in rows],
              doc_and_meta=lambda r: ("farm/" + fk.key(r), fk.store.get(fk.key(r)), {"wall_s": 120.0, "maxrss_mb": 9000.0} if fk.key(r) in fk.store else None),
              plan_path=os.path.join(td, "plan_%s.json"), local_path=os.path.join(td, "local.json"), ours_path=os.path.join(td, "ours.json"), state_path=os.path.join(td, "state_%s.json"), result_path=os.path.join(td, "mini_%s.json"),
              twin_catalog=os.path.join(td, "twin_%s"), noswap_catalog=os.path.join(td, "noswap"), control_catalog=os.path.join(td, "control"), old_twin=os.path.join(td, "oldtwin_%s.json.gz"),
              lint_a=lambda rows, expected=None: {"problems": [], "warnings": []}, lint_b=lambda rows, expected=None: {"problems": [], "warnings": []}, lint_c=lambda rows, ours, expected=None: {"problems": [], "warnings": []},
              unit_of=lambda path, sym, era, base: None, index_b=lambda: list(fk.index_b), size_of=lambda p: 100)

    def card_pair(path, sym):
        import datetime as dtm
        return {"config": dict(sell_free)}, {"flags": 1}, (dtm.datetime(2022, 6, 1), dtm.datetime(2026, 7, 15)), {"ticks": 777, "sha": "abc"}

    def trial(card2, sym, window, flags_doc):
        cy = list(fk.base_cycles)
        if not fk.same and card2["config"].get("mult_stop_base_sell") == 7:
            cy.append(_cy(-1, 12, "2024-01-01T00:00:00", "2024-02-01T00:00:00"))
        return {"tick_count": 777, "tick_sha": "abc", "engine_seconds": 5.0, "peak_memory_mb": 4000.0, "cycles": cy}
    env.card_pair, env.trial = card_pair, trial
    return env, sell_free, flags, fp


def _write_plans(td, fk, env, sell_free, flags):
    """The three plans of the fake world on disk: A from the toy world, B from five fake documents, C from a fake swap-off document and a fake ours spec."""
    base_of, fresh_of, levp_of = _world()
    doc_of = lambda sym, era, par: {"cycles_raw": _deep(_EXPO[sym])}            # noqa: E731
    rows_a, _n, _i = plan_s1n_cure(base_of, fresh_of, levp_of, doc_of, problems=_no_problems)
    fk.rows_a = rows_a
    for sym in S1.PAIRS:
        for par, _s, _c in _PARENTS:
            fk.put(S1.local_ref_path(sym, "early", par, "pool"), _doc(_deep(_EXPO[sym]) + [_cy(1, 2)], patch=_stops_patch(4, 1.5)))
    S1.write_plan(rows_a, env.plan_path % "s1n_cure")
    spec = plan_twin_local(lambda s: sell_free, lambda s: "run_catalog/X/card.json.gz", lambda s: True, ("NZDCHF",))
    S1.write_plan(spec, env.local_path)
    write_gz(env.old_twin % "NZDCHF", {"payload": {"cycles": fk.base_cycles}, "twin": {"card": "run_catalog/X/card.json.gz"}})
    rows_b = []
    for k, (sym, era, arm) in enumerate((("EURCAD", "early", "cap"), ("EURCAD", "early", "noop"), ("GBPCAD", "early", "gF"), ("GBPCAD", "early", "noop"), ("EURCAD", "mid", "cap"))):
        path = os.path.join(T514_DIR, "%s_%s_%s_%s.json.gz" % ((sym, arm) + T14.era_window(era)))
        d = _doc(_deep(2 + 3 * k), patch={"max_spread": 50 + (arm != "noop")}, arm=arm, catalog="CAT_" + sym, run_id="abcd1234ffff", ticks=500 + k)
        rows_b.append(b_row(sym, "mid" if era == "mid" else "early", arm, path, d, 100))
        fk.put(path, d)
        fk.index_b.append((sym, era, arm, path))
    S1.write_plan(rows_b, env.plan_path % "t594_docs")
    sw = _doc(_deep(4), swap="off", ticks=777, arm="control", catalog="CAT_USDCAD", run_id="abcd1234ffff")
    rows_c, _n = plan_t590_noswap(lambda p: sw)
    fk.put(os.path.join(ROOT, rows_c[0]["old"]), sw)
    fk.put(swap0_path("USDCAD", "early"), sw)
    S1.write_plan(rows_c, env.plan_path % "t590_noswap")
    ours = plan_ours(env.padded_of, flags, problems=_no_problems)
    S1.write_plan(ours, env.ours_path)
    ctl = os.path.join(env.control_catalog, "USDCAD", "champion.json")
    os.makedirs(os.path.dirname(ctl), exist_ok=True)
    with io.open(ctl, "w", encoding="utf-8") as f:
        json.dump(_card_json(env.fp_fn("USDCAD", env.padded_of("USDCAD"), flags), flags), f)
    return rows_a, rows_b, rows_c, ours


def _t_flows(check, near) -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        fk = _Fake(td, same=True)
        env, sell_free, flags, fp = _mk_env(td, fk)
        rows_a, rows_b, rows_c, ours = _write_plans(td, fk, env, sell_free, flags)
        # --- the pickers
        pa = pick_a(rows_a)
        check([t for t, _r, _w in pa] == ["A1", "A2", "A3"] and pa[0][1]["part"] == "drop" and pa[1][1]["arm_kind"] == "par" and pa[2][1]["arm_kind"] == "mdp" and pa[2][1]["parent"] == pa[1][1]["arm"] and pa[2][1]["sym"] == pa[1][1]["sym"], "pick_a: the first drop row, the first static parent and its static arm")
        check("exposure" in pa[0][2] or "9 baskets" in pa[0][2], "pick_a: the exposure is in the why-line: %s" % pa[0][2])
        for bad_rows, needle in (([r for r in rows_a if r.get("part") != "drop"], "no drop row"), ([r for r in rows_a if r.get("part") != "flat"], "no drop row or no flat pair")):
            try:
                pick_a(bad_rows)
                check(False, "pick_a refuses a plan without a drop row or a flat pair")
            except SystemExit as e:
                check(needle in str(e) or "flat pair" in str(e), "pick_a refuses a plan without a drop row or a flat pair")
        try:
            pick_a([r for r in rows_a if not (r.get("arm_kind") == "mdp" and r.get("part") == "flat")])
            check(False, "pick_a refuses a static parent without its arm")
        except SystemExit as e:
            check("not in the plan exactly once" in str(e), "pick_a refuses a static parent without its arm")
        pb = pick_b(rows_b)
        check([t for t, _r, _w in pb] == ["B1", "B2"] and pb[0][1]["arm"] == "gF" and pb[0][1]["old_cycles"] == 8 and pb[1][1]["role"] == "control" and pb[1][1]["sym"] == "GBPCAD" and pb[1][1]["era"] == "early", "pick_b: the early arm document with the most cycles and the control of its leg and era: %s" % [(t, r["arm"]) for t, r, _w in pb])
        try:
            pick_b([r for r in rows_b if r["role"] == "control"])
            check(False, "pick_b refuses a plan without early arm documents")
        except SystemExit as e:
            check("no early arm document" in str(e), "pick_b refuses a plan without early arm documents")
        try:
            pick_b([r for r in rows_b if not (r["role"] == "control" and r["sym"] == "GBPCAD")])
            check(False, "pick_b refuses a plan without the control of the cell")
        except SystemExit as e:
            check("not in the plan exactly once" in str(e), "pick_b refuses a plan without the control of the cell")
        pr, psym = pick_c(rows_c, ours)
        check(pr is rows_c[0] and psym == "USDCAD", "pick_c: the parity row and the first leg of the ours spec")
        check(pick_c(rows_c, {"legs": {"EURCAD": {}, "AUDCAD": {}}})[1] == "AUDCAD", "pick_c: a leg of the spec when the parity pair is not in it")
        try:
            pick_c([], ours)
            check(False, "pick_c refuses a plan without a parity row")
        except SystemExit as e:
            check("no parity row" in str(e), "pick_c refuses a plan without a parity row")
        # --- loaders
        try:
            load_rows(env, "nope")
            check(False, "load_rows: a missing plan file stops")
        except SystemExit as e:
            check("plan file" in str(e) and "--write first" in str(e), "load_rows: a missing plan file stops with the command")
        try:
            load_dict(os.path.join(td, "no.json"), "x")
            check(False, "load_dict: a missing file stops")
        except SystemExit as e:
            check("is missing" in str(e), "load_dict: a missing file stops")
        check(len(load_rows(env, "s1n_cure")) == 6 and load_dict(env.ours_path, "")["study"] == "t619_noswap", "the plan files are read back")
        check(state_key(env, "s1n_cure") == "s1n_cure/" + S1.file_sha(env.plan_path % "s1n_cure")[:8], "state_key: the plan name and the plan sha")
        check([j["plan"] for j in env.jobs_of("t594_docs", rows_b[:1])] == ["t594_docs"], "the fake jobs carry the plan name")
        # --- mini A: dry, then for real (all identical)
        check(mini_a(env, True, 1.0) == 0 and fk.calls == [] and any("mini-run s1n_cure" in x for x in fk.out), "mini_a --dry: nothing is started")
        env.lint_a = lambda rows, expected=None: {"problems": ["bad row"], "warnings": []}
        check(mini_a(env, False, 1.0) == 2 and fk.calls == [], "mini_a: a lint problem stops before any job")
        env.lint_a = lambda rows, expected=None: {"problems": [], "warnings": []}
        env.check_code = lambda: 1
        check(mini_a(env, False, 1.0) == 4 and fk.calls == [] and any("REFUSED: --check-code" in x for x in fk.out), "mini_a: the code gate refuses (exit 4)")
        env.check_code = lambda: 0
        env.local_core = lambda: "deadbeef"
        check(mini_a(env, False, 1.0) == 4 and fk.calls == [], "mini_a: a local core other than the predicted one refuses (exit 4)")
        env.local_core = lambda: EXPECT_CORE
        fk.out.clear()
        rc = mini_a(env, False, 1.0)
        res_a = json.load(io.open(env.result_path % "s1n_cure", encoding="utf-8"))
        tags = [j["tag"] for j in res_a["results"]]
        check(rc == 0 and tags == ["A1", "A2", "A3", "L1", "L2", "L3"] and all(j["ok"] for j in res_a["results"]), "mini_a: three farm documents and three local twin arms, all judged PASS: %s %s" % (rc, [(j["tag"], j["fail"]) for j in res_a["results"] if not j["ok"]]))
        check(len(fk.calls) == 3 + 0 and fk.calls[0].startswith(SUB_A) and res_a["core_ok"] and res_a["mem"].get("A1") == 150.0 and res_a["plan_sha"] == S1.file_sha(env.plan_path % "s1n_cure")[:12] and res_a["tree"] == "treedigest12" and res_a["md5"] == script_md5(),
              "mini_a: the farm jobs ran one at a time (3 starts), the memory reading, the plan sha, the tree and the script md5 are saved: %s" % fk.calls)
        a1 = res_a["results"][0]
        check(a1["identical"] is True and a1["exposure"] == 9 and a1["informative"] is True and res_a["results"][1]["identical"] is False and res_a["results"][2]["identical"] is True, "mini_a: A1 identical and exposed, A2 differs from the adaptive parent (the static route fired), A3 identical to A2")
        l = res_a["results"][3:]
        check([j["arm"] for j in l] == ["base", "mdp", "sell_up"] and all(j["identical"] for j in l) and all(os.path.exists(os.path.join(td, "twin_NZDCHF", a + ".json.gz")) for a in ("base", "mdp", "sell_up")), "mini_a: the three twin arms ran in the order base, mdp, sell_up, identical to the saved twin and to the base")
        n_calls = len(fk.calls)
        mini_a(env, False, 1.0)
        check(len(fk.calls) == n_calls and any("already written" in x for x in fk.out), "mini_a: a second invocation starts nothing again (resume by document)")
        # --- mini A with arms that differ
        fk2 = _Fake(td + "/d", same=False)
        os.makedirs(td + "/d", exist_ok=True)
        env2, sf2, fl2, fp2 = _mk_env(td + "/d", fk2)
        _write_plans(td + "/d", fk2, env2, sf2, fl2)
        rc2 = mini_a(env2, False, 1.0)
        res2 = json.load(io.open(env2.result_path % "s1n_cure", encoding="utf-8"))
        check(rc2 == 0 and [j["identical"] for j in res2["results"]] == [False, False, False, True, False, False], "mini_a: arms that DIFFER are a result, not a failure of the pipeline (exit 0), the base twin still equals the saved one: %s" % [j["identical"] for j in res2["results"]])
        l2 = res2["results"][4:]
        check(l2[0]["arm"] == "mdp" and l2[0]["only_deep"] is True and l2[1]["arm"] == "sell_up" and l2[1]["only_deep"] is True, "mini_a: the extra twin cycle is a sell basket of 12 levels at or beyond knee %s" % (json.load(io.open(env2.local_path, encoding="utf-8"))["legs"]["NZDCHF"]["first_knee"],))
        # --- the memory gate stops the mini-run
        fk3 = _Fake(td + "/e", same=True)
        os.makedirs(td + "/e", exist_ok=True)
        env3, sf3, fl3, fp3 = _mk_env(td + "/e", fk3)
        _write_plans(td + "/e", fk3, env3, sf3, fl3)
        fk3.mem = (False, 12.0)
        rc3 = mini_a(env3, False, 0.0)
        res3 = json.load(io.open(env3.result_path % "s1n_cure", encoding="utf-8"))
        check(rc3 == 1 and fk3.calls == [] and any("A1 not started: MemAvailable 12.0 GB" in x for x in fk3.out) and len(res3["results"]) >= 1 and not res3["results"][0]["ok"], "mini_a: MemAvailable under 70 GB starts nothing and fails the mini-run (exit 1)")
        # --- mini B
        check(mini_b(env, True, 1.0) == 0, "mini_b --dry")
        fk.calls.clear()
        rc = mini_b(env, False, 1.0)
        res_b = json.load(io.open(env.result_path % "t594_docs", encoding="utf-8"))
        check(rc == 0 and [j["tag"] for j in res_b["results"]] == ["B1", "B2"] and all(j["ok"] and j["identical"] for j in res_b["results"]) and len(fk.calls) == 2 and fk.calls[0].startswith("t514|GBPCAD|early|gF"), "mini_b: the arm document and its control, judged against the saved documents: %s" % [(j["tag"], j["fail"]) for j in res_b["results"]])
        # --- mini C
        check(mini_c(env, True, 1.0) == 0, "mini_c --dry")
        fk.calls.clear()
        rc = mini_c(env, False, 1.0)
        res_c = json.load(io.open(env.result_path % "t590_noswap", encoding="utf-8"))
        check(rc == 0 and [j["tag"] for j in res_c["results"]] == ["C1", "C2"] and all(j["ok"] for j in res_c["results"]) and fk.calls[0].startswith(SUB_C) and "dispatch USDCAD" in fk.calls and res_c["results"][0]["identical"] is True
              and res_c["results"][1]["identical"] is True, "mini_c: the swap-off parity job and the ours card, judged: %s %s" % (rc, [(j["tag"], j["fail"]) for j in res_c["results"]]))
        check(ours_card_path(env, "USDCAD") is not None and ours_card_path(env, "EURCAD") is None, "ours_card_path: the card of a leg, None for a leg without one")
        n_calls = len(fk.calls)
        mini_c(env, False, 1.0)
        check(fk.calls.count("dispatch USDCAD") == 1 and len(fk.calls) == n_calls, "mini_c: a card that exists is not dispatched again")
        fk4 = _Fake(td + "/f", same=False)
        os.makedirs(td + "/f", exist_ok=True)
        env4, sf4, fl4, fp4 = _mk_env(td + "/f", fk4)
        _write_plans(td + "/f", fk4, env4, sf4, fl4)
        rc4 = mini_c(env4, False, 1.0)
        res4 = json.load(io.open(env4.result_path % "t590_noswap", encoding="utf-8"))
        check(rc4 == 0 and res4["results"][0]["identical"] is False and res4["results"][1]["identical"] is True and res4["results"][1]["cmp"]["n_differ"] == 2 and res4["results"][1]["struct"] == 0,
          "mini_c: a parity document that differs is a result; ours cards with other profits and the same structure are IDENTICAL by structure, the money difference is in cmp: %s" % res4["results"][1]["cmp"])
        env4.dispatch = lambda sym, jobs, fl, cat, out: ({}, {"noswap": "boom"})
        os.remove(os.path.join(env4.noswap_catalog, "USDCAD", "noswap.json"))
        rc5 = mini_c(env4, False, 1.0)
        check(rc5 == 1 and any("C2 FAILED" in x for x in fk4.out), "mini_c: a failed dispatch fails the mini-run")
        # --- cmd_mini
        check(cmd_mini("s1n_cure", True, 1.0, env) == 0, "cmd_mini routes to the plan")
        # --- cmd_check_plan: the written plan against the plan the rules give now (the lint hooks compare the rows)
        cmp_lint = lambda rows, expected=None: {"problems": rows_equal(rows, expected) if expected is not None else ["no expected plan"], "warnings": [], "n": len(rows), "to_run": len(rows)}            # noqa: E731
        env.lint_a, env.lint_b = cmp_lint, cmp_lint
        env.lint_c = lambda rows, ours, expected=None: cmp_lint(rows, expected)
        for nm in PLAN_NAMES:
            fk.out.clear()
            check(cmd_check_plan(nm, env) == 0 and any("lint: 0 problems" in x for x in fk.out), "cmd_check_plan %s: the written plan equals the plan the rules give now: %s" % (nm, [x for x in fk.out if "PROBLEM" in x][:3]))
        spec_ok = load_dict(env.local_path, "")
        rows_changed = load_rows(env, "t594_docs")
        rows_changed[0]["old_cycles"] += 1
        S1.write_plan(rows_changed, env.plan_path % "t594_docs")
        fk.out.clear()
        check(cmd_check_plan("t594_docs", env) == 2 and any("differs from the rebuilt one in old_cycles" in x for x in fk.out), "cmd_check_plan: a plan file that is not the plan the rules give is a problem (exit 2)")
        S1.write_plan(rows_b, env.plan_path % "t594_docs")
        spec_bad = json.loads(json.dumps(spec_ok))
        spec_bad["legs"]["NZDCHF"]["window"] = ["x", "y"]
        S1.write_plan(spec_bad, env.local_path)
        fk.out.clear()
        check(cmd_check_plan("s1n_cure", env) == 2 and any("local twin spec differs" in x for x in fk.out), "cmd_check_plan: a local twin spec that is not the one the rules give is a problem (exit 2)")
        S1.write_plan(spec_ok, env.local_path)
        ok_lint = lambda *a, **k: {"problems": [], "warnings": []}            # noqa: E731
        env.lint_a, env.lint_b, env.lint_c = ok_lint, ok_lint, ok_lint
        # --- the launcher
        seen = {}

        def launcher(path, stage, era, farm=None, dry=False, hooks=None):
            seen.update(path=path, stage=stage, era=era, dry=dry, hooks=sorted(hooks), subs=sorted(S1.SUB), pairs=len(S1.PAIRS))
            return 0
        fk.out.clear()
        rc = cmd_launch("t594_docs", 2, "early", True, 70.0, 0.0, env, launcher)
        check(rc == 0 and seen["path"] == env.plan_path % "t594_docs" and seen["stage"] == 2 and seen["era"] == "early" and seen["dry"] is True and seen["hooks"] == ["lint", "make_jobs"] and SUB_B in seen["subs"] and seen["pairs"] == len(S1.PAIRS) + 1
              and "NZDUSD" not in S1.PAIRS, "cmd_launch: the plan, the stage, the era, the lint and the jobs of t594_docs, the lists widened for the call and restored: %s" % seen)
        rc = cmd_launch("s1n_cure", None, None, False, 70.0, 0.0, env, launcher)
        check(rc == 0 and seen["hooks"] == ["lint"], "cmd_launch: s1n_cure uses the champion-of-today jobs (no make_jobs hook)")
        rc = cmd_launch("t590_noswap", None, None, False, 70.0, 0.0, env, launcher)
        check(rc == 0 and any("ONE farm row" in x for x in fk.out), "cmd_launch: t590_noswap says its ours cards go through --run-ours")
        fk.mem = (False, 20.0)
        seen.clear()
        check(cmd_launch("t594_docs", None, None, False, 70.0, 0.0, env, launcher) == 3 and not seen, "cmd_launch: MemAvailable under the bar refuses (exit 3) and calls no launcher")
        fk.mem = (True, 150.0)
        # --- run-ours and run-twin and progress
        fk.calls.clear()
        os.remove(os.path.join(env.noswap_catalog, "USDCAD", "noswap.json"))
        check(cmd_run_ours(["USDCAD"], True, 1.0, env) == 0 and fk.calls == [], "cmd_run_ours --dry: nothing is dispatched")
        check(cmd_run_ours(["USDCAD", "EURCAD"], False, 1.0, env) == 0 and fk.calls == ["dispatch USDCAD", "dispatch EURCAD"], "cmd_run_ours: the legs without a card, one dispatch each: %s" % fk.calls)
        check(cmd_run_ours(None, False, 1.0, env) == 0 and len([c for c in fk.calls if c.startswith("dispatch")]) == 7, "cmd_run_ours: the other five legs, the two done are skipped")
        fk.mem = (False, 20.0)
        for leg_ in ("GBPCAD",):
            if ours_card_path(env, leg_):
                os.remove(ours_card_path(env, leg_))
        check(cmd_run_ours(["GBPCAD"], False, 0.0, env) == 3, "cmd_run_ours: the memory gate refuses (exit 3)")
        fk.mem = (True, 150.0)
        env.check_code = lambda: 1
        check(cmd_run_ours(["GBPCAD"], False, 0.0, env) == 4, "cmd_run_ours: the code gate refuses (exit 4)")
        env.check_code = lambda: 0
        env.lint_c = lambda rows, ours, expected=None: {"problems": ["x"], "warnings": []}
        check(cmd_run_ours(["GBPCAD"], False, 0.0, env) == 2, "cmd_run_ours: a lint problem stops (exit 2)")
        env.lint_c = lambda rows, ours, expected=None: {"problems": [], "warnings": []}
        import shutil
        shutil.rmtree(os.path.join(td, "twin_NZDCHF"))
        fk.out.clear()
        check(cmd_run_twin(["mdp"], True, env) == 0 and any("1 arms without a document: NZDCHF mdp" in x for x in fk.out), "cmd_run_twin --dry names the arms without a document")
        check(cmd_run_twin(["mdp"], False, env) == 0 and os.path.exists(os.path.join(td, "twin_NZDCHF", "mdp.json.gz")) and not os.path.exists(os.path.join(td, "twin_NZDCHF", "base.json.gz")), "cmd_run_twin: only the arm asked for is run")
        env.heavy_wait = lambda label, out=None: False
        check(cmd_run_twin(None, False, env) == 3, "cmd_run_twin: a busy machine is not waited for beyond the gate (exit 3)")
        env.heavy_wait = lambda label, out=None: True
        check(cmd_run_twin(None, False, env) == 0 and os.path.exists(os.path.join(td, "twin_NZDCHF", "sell_up.json.gz")), "cmd_run_twin: the rest")
        tw = read_gz(os.path.join(td, "twin_NZDCHF", "base.json.gz"))
        check(tw["tape_equal"] is True and tw["tick_count"] == 777 and tw["arm"] == "base" and tw["core"] == EXPECT_CORE and tw["window"] == ["2022-06-01", "2026-07-15"] and len(tw["cycles"]) == 3 and tw["study"] == "t619_twin", "run_twin_arm: the twin document keeps the tape identity, the core, the window and the cycles")
        # a twin card carrying other stops than the champion is refused
        spec = load_dict(env.local_path, "")
        env.card_pair = lambda path, sym: ({"config": _toy(stop=9, cap=100.0)}, {}, (None, None), {"ticks": 1, "sha": None})
        try:
            run_twin_arm(env, "NZDCHF", "base", {}, spec["legs"]["NZDCHF"], os.path.join(td, "x.json.gz"))
            check(False, "run_twin_arm refuses a card with other stops")
        except SystemExit as e:
            check("another set" in str(e), "run_twin_arm refuses a card whose stops are not the champion's")
        fk.out.clear()
        check(cmd_progress(env) == 0 and any("s1n_cure local twin arms present" in x for x in fk.out) and any("ours cards present" in x for x in fk.out), "cmd_progress prints the plans, the twin arms and the ours cards")
        # --- cmd_plan on a fresh directory: the plans are written, the specs too, and they equal the plans written by the helper
        os.makedirs(td + "/g", exist_ok=True)
        fk5 = _Fake(td + "/g", same=True)
        env5, sf5, fl5, fp5 = _mk_env(td + "/g", fk5)
        ra, rb, rc_, ours5 = _write_plans(td + "/g", fk5, env5, sf5, fl5)
        want = dict((nm, canon(S1.load_plan(env5.plan_path % nm))) for nm in PLAN_NAMES)
        want_local, want_ours = canon(load_dict(env5.local_path, "")), canon(load_dict(env5.ours_path, ""))
        for nm in PLAN_NAMES:
            os.remove(env5.plan_path % nm)
        os.remove(env5.local_path)
        os.remove(env5.ours_path)
        check(all(cmd_plan(nm, False, env5) == 0 for nm in PLAN_NAMES) and not any(os.path.exists(env5.plan_path % nm) for nm in PLAN_NAMES), "cmd_plan without --write writes nothing")
        check(all(cmd_plan(nm, True, env5) == 0 for nm in PLAN_NAMES), "cmd_plan --write: the three plans")
        check(all(canon(S1.load_plan(env5.plan_path % nm)) == want[nm] for nm in PLAN_NAMES) and canon(load_dict(env5.local_path, "")) == want_local and canon(load_dict(env5.ours_path, "")) == want_ours, "cmd_plan --write: the plan files, the local twin spec and the ours spec are those the rules give")
        env5.lint_b = lambda rows, expected=None: {"problems": ["bad row"], "warnings": []}
        check(cmd_plan("t594_docs", True, env5) == 2, "cmd_plan --write: a lint problem in the written plan is exit 2")
        try:
            build_plan("nope", env5)
            check(False, "build_plan refuses an unknown plan")
        except SystemExit as e:
            check("unknown plan" in str(e), "build_plan refuses an unknown plan")
        # --- the mini report
        check(cmd_mini_report(env, os.path.join(td, "mini.txt")) == 0, "cmd_mini_report")
        txt = io.open(os.path.join(td, "mini.txt"), encoding="utf-8").read()
        check(all(("(%d)" % n) in txt for n in range(50, 60)) and "PLAN s1n_cure" in txt and "PLAN t594_docs" in txt and "PLAN t590_noswap" in txt and "COMMAND LINES FOR THE DUTY SESSION" in txt and txt.startswith("T-619 SMALL DEBTS") and PROV in txt.splitlines()[1]
              and "A1 s1nc" in txt and "SUMMARY:" in txt and "PASS" in txt and BORDER in txt, "the mini report: the prediction block, all three plans, the commands, the provenance word on its second line")


def _t_score_a(check, near) -> None:
    ident = lambda ex=3: {"label": "x", "tag": "A1", "have": True, "cmp": {"identical": True, "n_only_old": 0, "n_only_new": 0, "n_differ": 0, "first": None, "n_old": 5, "n_new": 5}, "exposure": ex, "money": money_diff(None, None), "n_arm": 5, "n_ref": 5}      # noqa: E731
    diff = lambda: {"label": "y", "tag": "A1", "have": True, "cmp": {"identical": False, "n_only_old": 1, "n_only_new": 2, "n_differ": 2, "first": 3, "n_old": 5, "n_new": 6}, "exposure": 3, "money": money_diff(None, None), "n_arm": 6, "n_ref": 5}            # noqa: E731
    miss = {"label": "z", "tag": "A1", "have": False, "cmp": None, "exposure": None, "money": money_diff(None, None), "n_arm": None, "n_ref": None}
    h, why = cure_word([ident(), ident(9)], 2)
    check(h is True and "2 of 2 identical, exposure 3, 9" in why, "cure_word: two identical exposed comparisons are a HIT: %s" % why)
    h, why = cure_word([ident(), miss], 2)
    check(h is None and "1 of 2 comparisons have their documents" in why, "cure_word: a missing document is INCOMPLETE")
    h, why = cure_word([ident()], 2)
    check(h is None, "cure_word: one comparison where two are needed is INCOMPLETE")
    h, why = cure_word([ident(), diff()], 2)
    check(h is False and "1 of 2 differ" in why and "1 cycles only in the reference, 2 only in the arm" in why, "cure_word: a difference is a MISS and says how many cycles: %s" % why)
    h, why = cure_word([ident(), ident(0)], 2)
    check(h is False and "UNINFORMATIVE" in why and "x" in why, "cure_word: an identical arm that reached no changed knee is a MISS (uninformative)")
    h, why = cure_word([ident(), ident(None)], 2)
    check(h is False, "cure_word: an unknown exposure is not informative")
    h, why = cure_word([], 2)
    check(h is None, "cure_word: nothing is INCOMPLETE")
    check(twin_word(None) == "n/a" and twin_word({"identical": True}) == "identical" and "3 cycles only in the reference, 4 only in the arm" in twin_word({"identical": False, "n_only_old": 3, "n_only_new": 4}), "twin_word")
    base = [_cy(1, 3), _cy(-1, 10)]
    docs = {"base": {"cycles": base}, "sell_up": {"cycles": list(base)}, "mdp": {"cycles": list(base)}}
    it = score_a_items([ident(), ident()], [ident(), ident()], docs, list(base), {"sell": 11})
    check(it[50][0] is True and it[51][0] is True and it[52][0] is True and it[53][0] is True and "deepest basket of the base twin: buy 3, sell 10 levels" in it[53][1], "score_a_items: everything identical -> (50)-(53) HIT: %s" % it[53][1])
    check("exposure of the base twin 0 (UNINFORMATIVE: no basket reached the changed knee" in it[53][1], "score_a_items: an identity with exposure 0 is flagged UNINFORMATIVE: %s" % it[53][1])
    deep_base = base + [_cy(-1, 11, "2023-03-01T00:00:00")]
    it_d = score_a_items([ident(), ident()], [ident(), ident()], {"base": {"cycles": deep_base}, "sell_up": {"cycles": list(deep_base)}}, list(deep_base), {"sell": 11})
    check(it_d[53][0] is True and "exposure of the base twin 1" in it_d[53][1] and "UNINFORMATIVE" not in it_d[53][1], "score_a_items: an identity with a basket at the changed knee is a test, not flagged: %s" % it_d[53][1])
    it = score_a_items([ident(), diff()], [ident(), ident()], docs, base + [_cy(1, 2)], {"sell": 11})
    check(it[50][0] is False and it[51][0] is True and it[52][0] is False and "base twin 2 cycles against 3 saved" in it[52][1], "score_a_items: a difference in A1 and a base twin that is not the saved one -> MISS")
    arm_deep = dict(docs, sell_up={"cycles": base + [_cy(-1, 12, "2024-01-01T00:00:00")]})
    it = score_a_items([ident(), ident()], [ident(), ident()], arm_deep, list(base), {"sell": 11})
    check(it[53][0] is False and "1 cycles only in the reference" not in it[53][1] and "differing cycles 1, of them at or beyond that knee 1" in it[53][1] and "UNINFORMATIVE" not in it[53][1], "score_a_items: (53) MISS names the differing cycles and the ones at or beyond the first changed knee: %s" % it[53][1])
    it = score_a_items([ident(), ident()], [ident(), ident()], {"base": docs["base"], "sell_up": None, "mdp": None}, list(base), {"sell": 11})
    check(it[53][0] is None and it[52][0] is True, "score_a_items: a missing sell-up twin is INCOMPLETE, the base parity still counts")
    it = score_a_items([ident(), ident()], [ident(), ident()], {"base": None}, list(base), {"sell": 11})
    check(it[52][0] is None and it[53][0] is None, "score_a_items: no base twin is INCOMPLETE")
    it = score_a_items([ident(), ident()], [ident(), ident()], docs, None, {"sell": 11})
    check(it[52][0] is None, "score_a_items: no saved twin is INCOMPLETE")
    it = score_a_items([ident(), ident()], [ident(), ident()], {"base": docs["base"], "buy_up": {"cycles": list(base)}}, list(base), {"buy": 6})
    check(it[53][0] is True, "score_a_items: a buy-up twin stands in for the sell-up twin when the buy side is the one that changes")
    # a_result against real small documents
    parent = _toy(stop=5, cap=12.0)
    ref = _doc(_deep(3))
    armd = _doc(_deep(3))
    r = a_result("l", armd, ref, {"income": 5.0, "closed": 4.0, "endmark": 1.0, "floor": 2.0, "trades": 3}, {"income": 4.0, "closed": 4.0, "endmark": 0.0, "floor": 2.0, "trades": 3}, parent, {"mult_stop_base_buy": 7}, "A1")
    check(r["have"] and r["cmp"]["identical"] and r["exposure"] == 3 and near(r["money"]["d_income"], 1.0) and r["n_arm"] == 3 and r["n_ref"] == 3 and r["tag"] == "A1" and r["label"] == "l", "a_result: identical documents, the exposure, the money difference")
    r2 = a_result("l", None, ref, None, None, parent, {}, "A1")
    check(not r2["have"] and r2["cmp"] is None and r2["exposure"] is None and r2["n_arm"] is None and r2["n_ref"] == 3, "a_result: a missing arm document is not 'have'")
    r3 = a_result("l", armd, ref, None, None, parent, {}, "A1")
    check(r3["exposure"] is None, "a_result: no scaled field, no exposure")


def _t_score_b(check, near) -> None:
    def rec(sym, era, arm, role, ident, n_old=100, only=(0, 0), old=None, new=None, blocks=()):
        c = {"identical": ident, "n_only_old": only[0], "n_only_new": only[1], "n_differ": 0 if ident else 1, "first": None if ident else 3, "n_old": n_old, "n_new": n_old}
        return {"sym": sym, "era": era, "arm": arm, "role": role, "have": True, "cmp": c, "blocks": list(blocks), "old": old, "new": new, "n_old": n_old, "n_new": n_old, "sides": collections.Counter({"sell": 1} if not ident else {})}
    u = lambda income, yearly, floor=10.0, closed=None, trades=50: {"income": income, "yearly": yearly, "floor": floor, "closed": income if closed is None else closed, "endmark": 0.0 if closed is None else income - closed, "trades": trades}            # noqa: E731
    recs = [rec("EURCAD", "early", "noop", "control", True, old=u(100, 0.10), new=u(100, 0.10)),
            rec("EURCAD", "early", "cap", "arm", True, old=u(120, 0.20), new=u(120, 0.20)),
            rec("EURCAD", "early", "gF", "arm", False, old=u(90, 0.05), new=u(95, 0.20), only=(1, 2), blocks=[("EURCAD", "early", "2010H1")]),
            rec("GBPCAD", "mid", "noop", "control", True, old=u(100, 0.10), new=u(100, 0.10)),
            rec("GBPCAD", "mid", "cap", "arm", False, old=u(130, 0.30), new=u(110, 0.30), only=(2, 0), blocks=[("GBPCAD", "mid", "2016H2"), ("GBPCAD", "mid", "2016H2")])]
    st = b_stats(recs)
    check(st["arms"] == 3 and st["have"] == 3 and st["identical"] == 1 and st["diff"] == 2 and st["worst"] == 2 and near(st["worst_share"], 0.02) and st["controls_have"] == 2 and st["controls_identical"] == 2, "b_stats: counts of arm documents: %s" % {k: st[k] for k in ("arms", "have", "identical", "diff", "worst")})
    verd = b_verdicts(recs)
    check(len(verd) == 3, "b_verdicts: three arm records have their control and their money")
    words = dict(((v[0]["sym"], v[0]["arm"]), (v[1], v[2], v[3])) for v in verd)
    check(words[("EURCAD", "cap")] == ("win", "win", False) and words[("EURCAD", "gF")] == ("loss", "win", True) and words[("GBPCAD", "cap")] == ("win", "win", False), "b_verdicts: the old and the new word against the control of the SAME version, a move when they differ: %s" % words)
    check(st["verdicts"] == 3 and st["moved"] == 1 and st["moved_rows"] == [("EURCAD", "early", "gF", "loss", "win")], "b_stats: one verdict moves: %s" % st["moved_rows"])
    check(st["cells"] == [{"sym": "EURCAD", "era": "early", "n": 2, "identical": 1, "ctl_identical": True, "cycles_differ": 2}, {"sym": "GBPCAD", "era": "mid", "n": 1, "identical": 0, "ctl_identical": True, "cycles_differ": 2}] and st["cells_with_diff"] == 2 and st["n_cells"] == 2,
          "b_stats: the cell rows: %s" % st["cells"])
    check(st["n_diff_cycles"] == 3 and st["blocks"][("GBPCAD", "mid", "2016H2")] == 2 and st["tape_start"] == 1 and st["sides"] == {"sell": 2}, "b_stats: the differing cycles by block, the tape-start half-year (2010H1 of early) and the sides: %s %s" % (st["tape_start"], st["sides"]))
    loo = dict((x[0], x[1:]) for x in st["loo"])
    check(loo["EURCAD"] == (1, 0, 1, 0) and loo["GBPCAD"] == (2, 1, 2, 1), "b_stats: leave-one-pair-out of the documents present / identical and the verdicts judged / moved: %s" % loo)
    check(near(st["effect"]["EURCAD"], 5.0) and near(st["effect"]["GBPCAD"], -20.0) if "EURCAD" in st["effect"] and "GBPCAD" in st["effect"] else False, "b_stats: the per-leg effect is the sum of d income over the arm documents: %s" % st["effect"])
    pl = b_per_leg(recs)
    check(pl["EURCAD"]["n"] == 2 and pl["EURCAD"]["identical"] == 1 and near(pl["EURCAD"]["d_income"], 5.0) and near(pl["EURCAD"]["floor_x"], 1.0) and near(pl["EURCAD"]["trades_x"], 1.0) and near(pl["GBPCAD"]["d_income"], -20.0), "b_per_leg: differences summed per leg, ratios of sums")
    # the predictions at their bars
    full = dict(st, have=71, identical=25, worst=5, worst_share=0.005, verdicts=71, moved=3)
    it = score_b_items(full)
    check(it[54][0] is True and it[55][0] is True and it[56][0] is True, "score_b_items: every bar met exactly -> HIT, HIT, HIT")
    it = score_b_items(dict(full, identical=24))
    check(it[54][0] is False, "(54): 24 identical of 71 misses")
    it = score_b_items(dict(full, worst=6))
    check(it[55][0] is False, "(55): 6 differing cycles in one document misses")
    it = score_b_items(dict(full, worst_share=0.0051))
    check(it[55][0] is False, "(55): a share of 0.0051 misses")
    it = score_b_items(dict(full, moved=4))
    check(it[56][0] is False, "(56): 4 moved verdicts miss")
    it = score_b_items(dict(full, have=70, verdicts=70))
    check(it[54][0] is None and it[55][0] is None and it[56][0] is None and "70 of 71" in it[54][1], "score_b_items: 70 of 71 documents is INCOMPLETE for all three")
    # b_record from documents
    row = {"sym": "EURCAD", "era": "early", "arm": "cap", "role": "arm"}
    c1, c2 = _cy(1, 3), _cy(-1, 4, "2013-08-01T00:00:00")
    br = b_record(row, _doc([c1, c2]), _doc([c1, _cy(-1, 5, "2013-08-01T00:00:00")]), None, None)
    check(br["have"] and not br["cmp"]["identical"] and br["cmp"]["n_only_old"] == 1 and br["cmp"]["n_only_new"] == 1 and "only_old" not in br["cmp"] and br["blocks"] == [("EURCAD", "early", "2013H2")] * 2 and br["sides"] == {"sell": 2}
          and br["n_old"] == 2 and br["n_new"] == 2, "b_record: the differing cycles by block and side, the rows themselves are not kept")
    # --- the 28.10 fixes: the TRUE floating end mark, the records, the named documents
    a_, b_ = T.window_epochs("early")
    legdoc = lambda last: {"leg": {"hours": [[a_ + 1, -5.0, 0.0], [a_ + 3600, last, 0.0], [b_ + 10, 99.0, 0.0]], "cycles": []}}          # noqa: E731
    check(terminal_floating(legdoc(-7.5), "early") == -7.5 and terminal_floating({"leg": {"hours": [[b_ + 10, 99.0, 0.0]], "cycles": []}}, "early") is None and terminal_floating({}, "early") is None and terminal_floating(None, "early") is None,
          "terminal_floating: the floating of the last hour INSIDE the window, None for a window with no hour and for a document without an hourly leg")
    check(terminal_floating({"leg": {"hours": [[a_, 4.25, 0.0]], "cycles": []}}, "early") == 4.25 and terminal_floating({"leg": {"hours": [[a_ + 1, -5.0, 0.0], [b_, 99.0, 0.0]], "cycles": []}}, "early") == -5.0, "terminal_floating: the window is [a, b): an hour exactly at a is inside, an hour exactly at b is outside")
    brt = b_record(row, dict(_doc([c1, c2]), **legdoc(-7.5)), dict(_doc([c1, c2]), **legdoc(-9.0)), None, None)
    check(brt["old_term"] == -7.5 and brt["new_term"] == -9.0 and b_record(row, None, _doc([c1]), None, None)["old_term"] is None and br["old_term"] is None and br["new_term"] is None, "b_record: the true floating end mark of both versions is kept, None when there is no hourly leg or no document")
    br2 = b_record(row, None, _doc([c1]), None, None)
    check(not br2["have"] and br2["cmp"] is None and br2["n_old"] is None and br2["n_new"] == 1, "b_record: a missing old document")
    # the rendering
    info = {"when": "t", "plan_sha": "abc", "md5": "m", "per_leg": b_per_leg(recs)}
    txt = render_b(st, score_b_items(st), info, law_text(st["effect"]))
    check(txt.splitlines()[1].startswith(PROV + ":") and "TABLE B1" in txt and "TABLE B2" in txt and "VERDICTS" in txt and "EURCAD early gF loss -> win" in txt and "(54)" in txt and "(56)" in txt and "SEGMENT DECOMPOSITION" in txt and BORDER in txt
          and "DEBT (owner T-594)" in txt, "render_b: the provenance word on the second line, the tables, the moved verdict, the predictions: %s" % txt[:300])
    check("tape-start half-year" in txt and "blocks (pair x era x half-year of the open date): 2 blocks hold differing cycle records" in txt, "render_b: the segments are printed")
    cav_b = txt[txt.index("TYPED CAVEATS"):]
    check(NO_ORACLE in cav_b and "DEBT (owner T-243)" not in cav_b and "DEBT (owner T-619): the farm path is proven bit for bit against local per-side documents only" in cav_b and "ONE (USDJPY) is in the proof" in cav_b and "the other 6 (EURCAD, GBPCAD, GBPCHF, NZDCHF, NZDUSD, USDCAD)" in cav_b
          and all(x.startswith("  - " + BORDER) or x.startswith("  - DEBT (owner T-") for x in cav_b.splitlines()[1:] if x.strip()), "render_b caveats: the parity statement is a DEBT that says it covers one leg of seven, every bullet is typed")
    check("cycle RECORDS that differ: 3 in all = 3 only in the old documents + 2 only in the new ones" in txt and "at most 3 cycles are affected, not 3" in txt, "render_b: the records are not called cycles: a moved cycle is one record on each side")
    check("DIFFERING ARM DOCUMENTS (every one named" in txt and "EURCAD  early gF" in txt and "GBPCAD  mid   cap" in txt and "verdict " in txt and "the true floating end mark changed in 0 of the 2 differing documents" in txt, "render_b: every differing arm document is named with its verdict, and the true end mark change is counted: %s" % txt[txt.index("DIFFERING"):][:400])
    stx = dict(b_stats(recs), diff_rows=[{"sym": "EURCAD", "era": "early", "arm": "gF", "only_old": 1, "only_new": 1, "first": None, "n_old": None, "d_term": 0.5, "verdict": None},
                                         {"sym": "GBPCAD", "era": "mid", "arm": "gH", "only_old": 2, "only_new": 2, "first": 5, "n_old": 10, "d_term": -2.0, "verdict": ("win", "tie", True)}])
    tx = render_b(stx, score_b_items(stx), info, law_text(stx["effect"]))
    check("first differing position n/a of n/a cycles | d floating end mark +0.50 | verdict n/a" in tx and "first differing position 5 of 10 cycles | d floating end mark -2.00 | verdict win -> tie MOVED" in tx
          and "changed in 2 of the 2 differing documents (largest change 2.00); the verdict moved in 1 of them" in tx, "render_b: an unknown first position / cycle count / verdict is n/a, the largest change is the largest absolute one, the moved verdicts are counted")
    dr_ = b_stats(recs)["diff_rows"]
    check(len(dr_) == 2 and (dr_[0]["sym"], dr_[1]["sym"]) == ("EURCAD", "GBPCAD") and all("only_old" in x and "only_new" in x and "verdict" in x and "d_term" in x for x in dr_) and (b_stats(recs)["only_old_total"], b_stats(recs)["only_new_total"]) == (3, 2), "b_stats: diff_rows names every differing document and the two side totals are summed over them")
    check(all(ord(ch) < 128 or ch in "".join(chr(c) for c in range(0x400, 0x500)) for ch in txt), "render_b: only ASCII and Cyrillic letters")
    lt = law_text({"A": 5.0, "B": 3.0, "C": 2.0, "D": 4.0, "E": 1.0})
    check(lt["verdict"] is not None and "5 legs signed, 5 positive" in lt["text"] and "sign p 0.0625" in lt["text"], "law_text: the word of leg_or_law on five legs of one sign: %s" % lt["text"])
    check(law_text({"A": 1.0, "B": -1.0})["verdict"] is None and "fewer than three signed legs (2)" in law_text({"A": 1.0, "B": -1.0})["text"] and law_text({"A": 0.0, "B": 0.0, "C": 1.0})["verdict"] is None, "law_text: fewer than three signed legs is not judged; zeros are not signed")
    check(verdict_word(0.10, 0.20) == "win" and verdict_word(0.20, 0.10) == "loss" and verdict_word(0.10, 0.105) == "tie" and verdict_word(None, 0.1) is None and TIE == 0.02, "verdict_word: the t514 verdict with the tie band 0.02")
    # an arm without its control or without money is not judged
    r_nc = [rec("EURCAD", "early", "cap", "arm", True, old=u(1, 0.2), new=u(1, 0.2))]
    check(b_verdicts(r_nc) == [] and b_verdicts([dict(recs[1], old=None)] + [recs[0]]) == [], "b_verdicts: an arm without its control, or without money, is not judged")


def _fake_doc_sides(inc_long, inc_short, cl_long=-1.0, cl_short=-1.0):
    """A document whose closed income by side is given: two cycles, hourly curves of three hours."""
    hours = [1262304000 + 3600 * i for i in range(3)]
    side = lambda fl: {"hour_epoch": hours, "floating_close": [fl, fl, fl], "margin_close": [1.0, 1.0, 1.0]}            # noqa: E731
    return {"symbol": "EURCAD", "window": ["2010-01-01", "2010-01-02"], "sides": {"long": side(cl_long), "short": side(cl_short)},
            "cycles_raw": [{"direction": 1, "closed": True, "profit": inc_long, "close_time": "2010-01-01T01:00:00"}, {"direction": -1, "closed": True, "profit": inc_short, "close_time": "2010-01-01T01:30:00"}]}


def _t_score_c(check, near) -> None:
    a, b = 1262304000 - 86400, 1262304000 + 86400 * 3
    r = side_row(_fake_doc_sides(10.0, 4.0), a, b)
    check(r["weak"] == "sell" and r["inc_buy"] == 10.0 and r["inc_sell"] == 4.0 and r["margin"] == 6.0, "side_row: the side with the smaller CLOSED income is weak (t508 side_facts): %s" % r)
    r = side_row(_fake_doc_sides(2.0, 4.0), a, b)
    check(r["weak"] == "buy" and r["margin"] == -2.0, "side_row: buy weak when its closed income is smaller")
    check(side_row(_fake_doc_sides(3.0, 3.0), a, b)["weak"] == "buy", "side_row: a tie goes to buy (<=), as in side_facts")
    check(side_row(None, a, b) is None and side_row({"cycles_raw": []}, a, b) is None, "side_row: no document, or one without per-side curves, has no reading")
    check(swap_signs({"swap_long": -6.2, "swap_short": -4.5}) == {"buy": -6.2, "sell": -4.5} and swap_signs({}) == {"buy": None, "sell": None}, "swap_signs: long is buy, short is sell")
    t = constant_table({"A": ["buy", "buy", "buy"], "B": ["sell", "sell", "sell"], "C": ["sell", "buy", None], "D": ["sell", "sell", "sell"]}, 2)
    check(t["n"] == 4 and t["const"] == 3 and t["flips"] == ["C"] and t["p"] is not None, "constant_table: two eras, one flipping pair: %s" % t)
    t3 = constant_table({"A": ["buy", "buy", "buy"], "B": ["sell", "sell", "sell"], "C": ["sell", "buy", None], "D": ["sell", "sell", "sell"]}, 3)
    check(t3["n"] == 3 and t3["const"] == 3, "constant_table: a pair without its third era is not counted in three eras")
    check(constant_table({}, 2) == {"n": 0, "const": 0, "p": None, "flips": []} and constant_table({"A": ["buy", "buy"]}, 2)["p"] is None, "constant_table: nothing, or one pair, has no permutation p")
    import t585_multiplicity as M
    seven = dict((s, ["sell"] * 3) for s in C_LEGS)
    seven["NZDUSD"] = ["buy"] * 3
    check(near(constant_table(seven, 3)["p"], 1.0 / 49.0) and near(M.persist_exact(dict((k, v) for k, v in seven.items())), 1.0 / 49.0), "constant_table: the T-585 weak_side figure (1/7)^2 = 0.0204 reproduces")
    rs = lambda w, ib, is_: {"weak": w, "inc_buy": ib, "inc_sell": is_, "margin": ib - is_}            # noqa: E731
    sw = dict((s, {"early": rs("sell", 10.0, 2.0), "mid": rs("sell", 10.0, 2.0), "ours": rs("sell", 10.0, 2.0)}) for s in C_LEGS)
    ns = json.loads(json.dumps(sw))
    ns["GBPCHF"]["mid"] = rs("buy", 4.0, 9.0)
    ns["USDJPY"]["ours"] = None
    for s in C_LEGS:
        for e in ("early", "mid", "ours"):
            if ns[s][e] and ns[s][e]["weak"] == "sell":
                ns[s][e] = rs("sell", 12.0, 5.0)
    tab = c_tables(sw, ns)
    check(tab["flips"] == [("GBPCHF", "mid", "sell", "buy")] and tab["persist_sw3"]["const"] == 7 and tab["persist_ns2"]["const"] == 6 and tab["persist_ns2"]["flips"] == ["GBPCHF"] and tab["persist_ns3"]["n"] == 6, "c_tables: the flip, the persistence with and without swap: %s" % tab["persist_ns2"])
    check(near(tab["effect"]["EURCAD"], 3.0 * 3.0) and near(tab["effect"]["USDJPY"], 2 * 3.0) and "GBPCHF" in tab["effect"], "c_tables: the effect is the change of the closed income of the side that was weak with swap, summed over the eras where both readings exist: %s" % tab["effect"])
    tab_none = c_tables(sw, dict((s, {}) for s in C_LEGS))
    check(tab_none["flips"] == [] and tab_none["effect"] == {} and tab_none["persist_ns2"]["n"] == 0, "c_tables: no swap-off readings, no flips and no effect")
    par_ok = {"identical": True, "n_old": 845, "n_differ": 0, "n_only_old": 0, "n_only_new": 0}
    par_bad = {"identical": False, "n_old": 845, "n_differ": 3, "n_only_old": 1, "n_only_new": 2}
    it = score_c_items(tab, par_ok, 7)
    check(it[57][0] is True and "identical, 845 cycles" in it[57][1] and it[58][0] is True, "score_c_items: parity identical, six of seven constant in two eras -> (57) and (58) HIT")
    check(it[59][0] is None, "score_c_items: (59) needs 7 ours cards and 7 pairs with three eras: %s" % it[59][1])
    tab7 = c_tables(sw, json.loads(json.dumps(sw)))
    it = score_c_items(tab7, par_bad, 7)
    check(it[57][0] is False and "3 positions differ, 1 cycles only in the saved one, 2 only in the re-run" in it[57][1] and it[59][0] is False and it[58][0] is True, "score_c_items: seven of seven constant misses (59) (5 or 6 asked); a parity that differs misses (57)")
    ns6 = json.loads(json.dumps(sw))
    for s in ("GBPCHF", "EURCAD"):
        ns6[s]["mid"] = rs("buy", 4.0, 9.0)
    it = score_c_items(c_tables(sw, ns6), None, 7)
    check(it[57][0] is None and it[58][0] is False and it[59][0] is True, "score_c_items: five of seven constant over two eras misses (58) (6 asked); the same five over three eras is a HIT of (59) (5 or 6 asked): %s" % it[59][1])
    ns5 = json.loads(json.dumps(sw))
    for s in ("GBPCHF", "EURCAD"):
        ns5[s]["ours"] = rs("buy", 4.0, 9.0)
    it = score_c_items(c_tables(sw, ns5), par_ok, 7)
    check(it[58][0] is True and it[59][0] is True and "constant in three eras for 5 of 7" in it[59][1], "score_c_items: five of seven constant over three eras is a HIT of (59)")
    it = score_c_items(c_tables(sw, ns5), par_ok, 6)
    check(it[59][0] is None, "score_c_items: six ours cards of seven is INCOMPLETE")
    # the rendering
    info = {"when": "t", "plan_sha": "abc", "md5": "m", "n_ours": 7, "cost_text": cost_text_c(7)}
    tab5 = c_tables(sw, ns5)
    tab5["t215"] = dict((s, "sell") for s in C_LEGS)
    txt = render_c(tab5, score_c_items(tab5, par_ok, 7), info, law_text(tab5["effect"]), sw, ns5, dict((s, {"buy": 1.0, "sell": -2.0}) for s in C_LEGS))
    check(txt.splitlines()[1].startswith(PROV + ":") and "TABLE C1" in txt and "FLIP" in txt and "PERSISTENCE" in txt and "(57)" in txt and "(59)" in txt and "T-590 accept (3)" in txt and "NO (5 of 7)" in txt and "METHOD (named before any count)" in txt
          and "they agree in 7 of 7 pairs" in txt and BORDER in txt and "DEBT (owner T-590)" in txt, "render_c: provenance, the table with the flips, the persistence, the accept (3) reading, the sources agreeing: %s" % txt[:200])
    check(NO_ORACLE in txt and "DEBT (owner T-243)" not in txt and (BORDER + ": the 7 pairs are a description made after the results (T-585)") in txt and "- the 7 pairs are a description" not in txt, "render_c caveats: the oracle is a limit of the corpus, the post-hoc 7 pairs are typed as a limit and no bullet is untyped")
    txt2 = render_c(c_tables(sw, dict((s, {}) for s in C_LEGS)), score_c_items(c_tables(sw, dict((s, {}) for s in C_LEGS)), None, 0), dict(info, n_ours=0), law_text({}), sw, dict((s, {}) for s in C_LEGS), {})
    check("INCOMPLETE (the ours era has 0 of 7 cards)" in txt2 and "n/a" in txt2, "render_c: without swap-off documents the report says INCOMPLETE")
    check("cards of about 6 minutes" in cost_text_c(7) and "about 0.9 hours" in cost_text_c(7), "cost_text_c: seven cards, about 0.9 hours")
    check(window_epochs_of("early")[1] > window_epochs_of("early")[0] and window_epochs_of("ours")[0] < window_epochs_of("ours")[1] and window_epochs_of("mid")[0] > window_epochs_of("early")[1], "window_epochs_of: the common windows of the eras and the ours window")


def _t_score_e2e(check, near) -> None:
    import datetime as dtm
    import tempfile
    year = {"early": 2011, "mid": 2016, "ours": 2023}

    def sides_doc(inc_l, inc_s, era):
        h = [int(dtm.datetime(year[era], 3, 1, tzinfo=dtm.timezone.utc).timestamp()) + 3600 * i for i in range(3)]
        side = lambda: {"hour_epoch": list(h), "floating_close": [-1.0] * 3, "margin_close": [1.0] * 3}            # noqa: E731
        return {"symbol": "X", "sides": {"long": side(), "short": side()},
                "cycles_raw": [{"direction": 1, "closed": True, "profit": inc_l, "close_time": "%d-03-01T05:00:00" % year[era]}, {"direction": -1, "closed": True, "profit": inc_s, "close_time": "%d-03-01T06:00:00" % year[era]}]}
    with tempfile.TemporaryDirectory() as td:
        fk = _Fake(td, same=True)
        env, sell_free, flags, fp = _mk_env(td, fk)
        rows_a, rows_b, rows_c, ours = _write_plans(td, fk, env, sell_free, flags)
        env.unit_of = lambda path, sym, era, base: {"income": 100.0, "closed": 90.0, "endmark": 10.0, "floor": 50.0, "trades": 20, "yearly": 0.1}
        check(mini_a(env, False, 1.0) == 0 and mini_c(env, False, 1.0) == 0, "e2e: the mini-runs of A and C produced their documents")
        fk.run_jobs(env.jobs_of("t594_docs", rows_b), None)
        fk.run_jobs(env.jobs_of("s1n_cure", rows_a), None)
        # --- A
        text, res = score_a(env)
        it = res["items"]
        check(it[50][0] is True and it[51][0] is True and it[52][0] is True and it[53][0] is True, "score_a end to end: (50)-(53) HIT on identical documents: %s" % {k: v[1][:80] for k, v in it.items()})
        check(len(res["rows"]) == 4 and [r["tag"] for r in res["rows"]] == ["A1", "A1", "A2", "A2"] and res["rows"][0]["ref"] == "f_ccccccc3" and res["rows"][2]["ref"].endswith("/static") and res["rows"][0]["exposure"] == 9
              and near(res["rows"][0]["money"]["d_income"], 0.0) and sorted(res["twin"]) == ["base", "mdp", "sell_up"], "score_a: the four comparisons, the references (the local parent, the static parent), the exposure, the money, the three twin arms")
        check(text.splitlines()[1].startswith(PROV + ":") and "TABLE A1 / A2" in text and "TABLE A3" in text and "(50)" in text and "A1 [('EURCAD', 'f_ccccccc3', 9), ('GBPCAD', 'f_ccccccc3', 9)]" in text, "render_a: provenance, the tables, the picks")
        # a difference in one arm document turns (50) into a MISS
        key = fk.key(rows_a[0])
        doc = dict(fk.store[key], cycles_raw=fk.store[key]["cycles_raw"] + [_cy(-1, 9, "2012-03-01T00:00:00")])
        fk.store[key] = doc
        fk.put(S1.farm_path(rows_a[0]), doc)
        it2 = score_a(env)[1]["items"]
        check(it2[50][0] is False and it2[51][0] is True and "1 of 2 differ" in it2[50][1], "score_a: one arm document with an extra cycle misses (50) and not (51): %s" % it2[50][1])
        # --- B
        text_b, res_b = score_b(env)
        st = res_b["stats"]
        check(st["arms"] == 3 and st["have"] == 3 and st["identical"] == 3 and st["verdicts"] == 2 and st["moved"] == 0 and st["controls_have"] == 2 and st["controls_identical"] == 2, "score_b end to end: 3 arm documents identical, 2 verdicts judged (the mid arm has no control), none moved: %s" % {k: st[k] for k in ("arms", "have", "identical", "verdicts", "moved")})
        check(all(res_b["items"][n][0] is None for n in (54, 55, 56)) and "TABLE B1" in text_b and text_b.splitlines()[1].startswith(PROV + ":") and "3 of 71 present" in res_b["items"][54][1], "score_b: three documents of 71 are INCOMPLETE: %s" % res_b["items"][54][1])
        # --- C
        ctl_doc = lambda s_, e: sides_doc(10.0, 4.0, e)            # noqa: E731
        swap0_doc = lambda s_, e: sides_doc(4.0, 9.0, e) if (s_, e) == ("GBPCHF", "mid") else sides_doc(12.0, 5.0, e)            # noqa: E731
        env.saved_worlds = lambda: (ctl_doc, swap0_doc, lambda: [dict(sides_doc(10.0, 4.0, "ours"), symbol=s_) for s_ in C_LEGS])
        env.card_doc = lambda path: sides_doc(12.0, 5.0, "ours") if "noswap" in path else sides_doc(10.0, 4.0, "ours")
        env.spec_of = lambda s_: {"swap_long": 1.0, "swap_short": -2.0}
        text_c, res_c = score_c(env)
        tab, it = res_c["tab"], res_c["items"]
        check(tab["flips"] == [("GBPCHF", "mid", "sell", "buy")] and tab["persist_ns2"]["const"] == 6 and tab["persist_sw3"]["n"] == 1 and tab["t215"] == dict((s_, "sell") for s_ in C_LEGS) and tab["sw"]["USDCAD"] == ["sell", "sell", "sell"] and tab["ns"]["USDCAD"] == ["sell", "sell", "sell"]
              and tab["ns"]["EURCAD"][2] is None, "score_c end to end: the tables from the saved worlds and the ours card of USDCAD: %s" % tab["flips"])
        check(it[57][0] is True and it[58][0] is True and it[59][0] is None and "GBPCHF mid sell -> buy" in text_c and "1/-2" in text_c and "INCOMPLETE (the ours era has 1 of 7 cards)" in text_c, "score_c: parity identical, (58) HIT with one flip, (59) INCOMPLETE with one ours card: %s" % it[59][1])
        # --- cmd_score writes the report
        out_path = os.path.join(td, "score_a.txt")
        check(cmd_score("s1n_cure", out_path, env) == 0 and io.open(out_path, encoding="utf-8").read().splitlines()[1].startswith(PROV + ":"), "cmd_score writes the report of a plan")
        out_path = os.path.join(td, "score_c.txt")
        check(cmd_score("t590_noswap", out_path, env) == 0 and "TABLE C1" in io.open(out_path, encoding="utf-8").read(), "cmd_score routes t590_noswap")


def _t_more(check, near) -> None:
    import tempfile
    import types
    # ---- small functions at their edges
    check(closed_sum([{"closed": True}, {"closed": True, "profit": 2.5}, {"closed": False, "profit": 9.0}]) == 2.5 and open_sum([{"closed": False}, {"closed": False, "profit": -1.5}, {"closed": True, "profit": 9.0}]) == -1.5, "closed_sum / open_sum: a cycle without a profit counts for 0")
    check(deepest([{"direction": 1}, {"direction": 1, "levels": 4}], 1) == 4 and deepest([{"direction": 1}], 1) == 0, "deepest: a cycle without levels counts for 0")
    c = lambda sym, e, i=0: {"sym": sym, "exposure": e, "i": i}            # noqa: E731
    check(pick_cure([c("EURCAD", 5, 0), c("EURCAD", 5, 1), c("GBPCAD", 4)])[0]["i"] == 0, "pick_cure: equal exposures inside a pair keep the FIRST in table order")
    # ---- the pairing lint: every field of a static parent row, separately
    base_of, fresh_of, levp_of = _world()
    doc_of = lambda sym, era, par: {"cycles_raw": _deep(_EXPO[sym])}            # noqa: E731
    rows, notes, info = plan_s1n_cure(base_of, fresh_of, levp_of, doc_of, problems=_no_problems)
    check(notes[0].endswith("; both stops raised") and "repaired to the ceiling 8" in notes[2], "the notes say 'both stops raised' when no side was left alone and carry the repair of the ceiling otherwise: %s" % notes)
    par_i = 2
    for label, kw in (("part", dict(part="drop")), ("static", dict(static=False)), ("scaled", dict(scaled={"mult_stop_base_buy": 8})), ("parent", dict(parent="f_x")), ("stage", dict(stage=1))):
        bad_rows = [dict(r, **kw) if k == par_i else r for k, r in enumerate(rows)]
        got = a_pairing_problems(bad_rows, base_of, fresh_of)
        check(any("a static parent row carries" in g for g in got), "the pairing lint catches a static parent row with a wrong %s: %s" % (label, got))
    only = a_rule_problems([rows[par_i]], base_of, fresh_of)
    check(only == [], "the rule lint skips static parent rows")
    check(a_rule_problems([{"arm_kind": "mdp"}], base_of, fresh_of) == [] and a_rule_problems([dict(rows[0], parent="f_nope")], base_of, fresh_of) == [], "the rule lint skips rows without a pair and rows whose parent the pairing lint reports")
    # lint warnings: an S1f document only for drop rows, a missing local parent for every row with a parent
    rep = a_lint(rows, base_of=base_of, fresh_of=fresh_of, exists=lambda p: "s1f" in p.replace("\\", "/"), **_lint_kw())
    check(len([w for w in rep["warnings"] if "already exists in the S1f pool" in w]) == 2 and len([w for w in rep["warnings"] if "local f_ parent document missing" in w]) == 6, "a_lint: the S1f warning is for the 2 drop rows, the missing local parent for all 6: %s" % rep["warnings"])
    rep = a_lint(rows, base_of=base_of, fresh_of=fresh_of, exists=lambda p: "t485_hist" in p.replace("\\", "/"), **_lint_kw())
    check(rep["warnings"] == [], "a_lint: no S1f document and every local parent present is silent: %s" % rep["warnings"])
    # the local twin spec: a lowered stop and an unchanged stop are not raised stops
    sell_free = lambda sym: _toy(stop=4, cap=100.0, max_lot_base_buy=1.5)            # noqa: E731
    spec = plan_twin_local(sell_free, lambda s: "c", lambda s: True, ("NZDCHF",))
    docs = {"NZDCHF": {"x": 1}}

    def bad_arm(patch):
        sp = json.loads(json.dumps(spec))
        sp["legs"]["NZDCHF"]["arms"]["x"] = patch
        return a_local_problems(sp, sell_free, lambda s: docs.get(s), ("NZDCHF",))
    check(any("not a raised stop" in p for p in bad_arm({"mult_stop_base_sell": 4})), "a_local_problems: a stop equal to the champion's is not a raised stop")
    check(not any("not a raised stop" in p for p in bad_arm({"mult_stop_base_sell": 5})), "a_local_problems: a stop above the champion's is a raised stop")
    check(any("not a raised stop" in p for p in bad_arm({"grid_step_base_pips_sell": 99})) and any("not a raised stop" in p for p in bad_arm({"mult_stop_base_sell": 0})), "a_local_problems: a field that is not a stop, or a stop of 0, is not a raised stop")
    # ---- plan B: the base of every leg is its own card; counts; each field of the row
    with _fake_card_of(lambda cat, rid: dict(_toy(stop=5, cap=12.0), marker=cat)):
        marker_problems = lambda sym, cfg: [] if cfg.get("marker") == "CAT_" + sym else ["wrong card for %s: %s" % (sym, cfg.get("marker"))]            # noqa: E731
        mk = lambda sym, era, arm, role: dict(S1.row(sym, era, arm, {"max_spread": 50}, False, SUB_B, KIND_B, interleaved=False, swap="on", catalog="CAT_" + sym, run_id="abcd1234", deposit=1.0e7, role=role, stage=1 if role == "control" else 2, champion="CAT_%s/abcd1234" % sym,
                                              old="logs/x/%s.gz" % sym, old_cycles=1, old_ticks=2))            # noqa: E731
        two = [mk("EURCAD", "early", "cap", "arm"), mk("GBPCAD", "early", "cap", "arm"), mk("GBPCAD", "early", "noop", "control")]
        kw = dict(_lint_kw(False, False), problems=marker_problems)
        rep = b_lint(two, exists=lambda p: True, expect={"arm": 2, "control": 1}, **kw)
        check(rep["problems"] == [], "b_lint: the base of every leg is the card of ITS first row: %s" % rep["problems"])
        rep = b_lint(two[:2], exists=lambda p: True, expect={"arm": 2, "control": 1}, **kw)
        check(any("0 control documents, the reader's count is 1" in p for p in rep["problems"]), "b_lint: a plan with no control is short of the reader's count")
        for label, row_kw in (("sub", dict(sub="zz")), ("era", dict(era="ours")), ("kind", dict(kind="zz"))):
            rep = b_lint([dict(r, **row_kw) if k == 0 else r for k, r in enumerate(two)], exists=lambda p: True, expect={"arm": 2, "control": 1}, **_lint_kw(False, True))
            check(any("are not those of the history re-run" in p for p in rep["problems"]), "b_lint: a wrong %s is caught on its own" % label)
        rep = b_lint([dict(r, role="control") if k == 0 else r for k, r in enumerate(two)], exists=lambda p: True, expect={"arm": 1, "control": 2}, **_lint_kw(False, False))
        check(any("does not match the arm" in p for p in rep["problems"]), "b_lint: an arm document marked as control is caught")
        rep = b_lint([dict(r, role="arm", arm="noop") if k == 2 else r for k, r in enumerate(two)], exists=lambda p: True, expect={"arm": 3, "control": 0}, **_lint_kw(False, False))
        check(any("does not match the arm" in p for p in rep["problems"]), "b_lint: the noop control marked as an arm is caught")
        rep = b_lint(two, exists=lambda p: True, today_of=lambda s: None, expect={"arm": 2, "control": 1}, **_lint_kw(False, False))
        check(rep["warnings"] == [], "b_lint: no champion of today is silent")
        rep = b_lint(two, exists=lambda p: True, today_of=lambda s: ("CAT_" + s, "abcd1234ffffffff"), expect={"arm": 2, "control": 1}, **_lint_kw(False, False))
        check(rep["warnings"] == [], "b_lint: the champion of today equal to the documents' (run id by its first eight characters) is silent")
    # ---- plan C: a document without an arm key, the ours legs
    r0 = c_parity_row("USDCAD", "early", {"catalog": "C", "run_id": "abcd1234ffff"}, "logs/x.gz")
    check(r0["arm"] == "" and r0["swap"] == "off" and r0["deposit"] == T14.HIST_DEPOSIT, "c_parity_row: a document without an arm key is the champion's own run; swap defaults to off; the deposit to the history deposit")
    check(c_parity_row("USDCAD", "early", {"catalog": "C", "run_id": "abcd1234ffff", "arm": "control", "swap": "off"}, "x")["arm"] == "" and c_parity_row("USDCAD", "early", {"catalog": "C", "run_id": "abcd1234ffff", "arm": "foo", "swap": "off", "config_patch": {"a": 1}}, "x")["arm"] == "foo", "c_parity_row: 'control' is the unnamed arm, a named arm stays")
    flags = ["--interleaved", "--enable-swap", "--check-stop-out"]
    ours = plan_ours(lambda s: {"x": 1}, flags, problems=_no_problems)
    prow = [S1.row("USDCAD", "early", "", {}, False, SUB_C, KIND_C, interleaved=False, swap="off", catalog="C", run_id="abcd1234", deposit=1.0e7, stage=1, champion="C/abcd1234", old="logs/x.gz", old_cycles=1, old_ticks=2)]
    with _fake_card_of():
        no_legs = dict(ours)
        del no_legs["legs"]
        rep = c_lint(prow, no_legs, flags, exists=lambda p: True, **_lint_kw(False, False))
        check(any("the ours legs [] are not the seven legs" in p for p in rep["problems"]), "c_lint: an ours spec without legs is caught: %s" % rep["problems"])
        for label, row_kw in (("kind", dict(kind="zz")), ("sub", dict(sub="zz")), ("swap", dict(swap="on"))):
            rep = c_lint([dict(prow[0], **row_kw)], ours, flags, exists=lambda p: True, **_lint_kw(False, False))
            check(any("parity row is kind" in p for p in rep["problems"]), "c_lint: a parity row with a wrong %s is caught on its own" % label)
    # ---- the judges: each half of the identity of the card
    row = {"sym": "EURCAD", "era": "early", "arm": "x", "kind": KIND_B, "config_patch": {"max_spread": 50}, "static": False, "interleaved": False, "catalog": "CAT", "run_id": "abcd1234"}
    arm = _doc(_deep(1), patch={"max_spread": 50})
    ref = _doc(_deep(1))
    check(any("ran on" in f for f in judge_doc("B1", row, dict(arm, run_id="ffffffff"), None, ref, "ref")["fail"]), "judge_doc: a wrong run id alone fails")
    check(any("ran on" in f for f in judge_doc("B1", row, dict(arm, catalog="OTHER"), None, ref, "ref")["fail"]), "judge_doc: a wrong catalog alone fails")
    check(not judge_twin("L1", "base", None, [], "ref")["ok"], "judge_twin: no document is not ok")
    jt = judge_twin("L1", "base", {"tape_equal": True, "cycles": [_cy(1, 3)], "patch": {}}, [_cy(1, 3)], "ref")
    check(any("deepest basket: buy 3 levels, sell 0 levels; 1 cycles, closed profit 1.00, open cycles 0 (profit 0.00)" in ln for ln in jt["lines"]), "judge_twin: the deepest-basket line is printed")
    # ---- mini_exit, parent_cfg_of
    ok = [{"ok": True}]
    check(mini_exit([("A", 0, 1.0)], ok, True) == 0 and mini_exit(None, ok, True) == 1 and mini_exit([("A", 0, 1.0), ("B", 2, 1.0)], ok, True) == 1 and mini_exit([("A", 0, 1.0)], [{"ok": True}, {"ok": False}], True) == 1
          and mini_exit([("A", 0, 1.0)], ok, False) == 1 and mini_exit([("A", 0, 1.0), ("B", 2, 1.0)], ok, True) == 1 and mini_exit([("A", 2, 1.0), ("B", 0, 1.0)], ok, True) == 1 and mini_exit([("A", 0, 1.0)], [{"ok": False}, {"ok": True}], True) == 1,
          "mini_exit: zero only when every job ran, every judge passed and the core is the local one")
    env0 = Env(base_of=lambda sym: {"a": 1}, fresh_of=lambda sym: {"patch": {"f_x": {"b": 2}}})
    check(parent_cfg_of(env0, {"sym": "A", "arm": "f_x", "arm_kind": "par"}) == {"a": 1, "b": 2} and parent_cfg_of(env0, {"sym": "A", "arm": "mdp_x", "parent": "f_x", "arm_kind": "mdp"}) == {"a": 1, "b": 2}
          and parent_cfg_of(env0, {"sym": "A", "arm": "z", "arm_kind": "mdp"}) == {"a": 1}, "parent_cfg_of: the parent of an arm, a static parent itself, and a row without a parent")
    # ---- the picks in a shuffled plan
    base_rows = rows
    shuffled = [r for r in base_rows if r.get("part") == "drop"] + [base_rows[3], base_rows[2], base_rows[5], base_rows[4]]
    pa = pick_a(shuffled)
    check(pa[1][1]["arm_kind"] == "par" and pa[1][1]["sym"] == "EURCAD" and pa[2][1]["sym"] == "EURCAD" and pa[2][1]["parent"] == pa[1][1]["arm"] and pa[0][1]["sym"] == "EURCAD", "pick_a: the first static PARENT row in plan order, not the first row of the flat part")
    check(pick_a(base_rows)[1][1]["sym"] == "EURCAD", "pick_a: the first flat pair of the plan")
    # ---- the real wrappers, with the modules they import replaced
    old_mods = dict((k, sys.modules.get(k)) for k in ("python_bridge.study", "farm_cache_warm", "t509_rank_transfer", "python_bridge.fleet_policy", "t556_static_twin"))
    calls = []
    try:
        sys.modules["python_bridge.study"] = types.SimpleNamespace(card_fingerprint=lambda sym, cfg, a, b, fl: calls.append(("fp", sym, cfg, a, b, fl)) or "FP",
                                                                   dispatch_configs=lambda name, jobs, sym, a, b, fl, cat, **k: calls.append(("dispatch", name, sorted(jobs), sym, a, b, fl, cat, k.get("mem_per_worker_mb"), k.get("allow_local_fallback"), k.get("remote_max_workers"))) or ({}, {}))
        sys.modules["farm_cache_warm"] = types.SimpleNamespace(warm=lambda sym, a, b: calls.append(("warm", sym, a, b)) or (True, ["w1"]))
        sys.modules["t509_rank_transfer"] = types.SimpleNamespace(dispatch_retry=lambda fn, log=None, between=None: (between(), fn())[1])
        sys.modules["python_bridge.fleet_policy"] = types.SimpleNamespace(mem_per_worker_for=lambda sym, a, b: 1234)
        check(real_card_fp("EURCAD", {"a": 1}, ["f"]) == "FP" and calls[-1] == ("fp", "EURCAD", {"a": 1}, OURS_WINDOW[0], OURS_WINDOW[1], ["f"]), "real_card_fp: the window of the ours tape and the flags go to the fingerprint")
        with tempfile.TemporaryDirectory() as td:
            logs = []
            catdir = os.path.join(td, "cat", "EURCAD")
            res = real_dispatch("EURCAD", {"noswap": {"a": 1}}, ["f"], catdir, logs.append)
            check(res == ({}, {}) and os.path.isdir(catdir) and logs == ["[warm] w1", "[warm] w1"], "real_dispatch: the catalog is made, the cache warmed before the dispatch and again between retries: %s" % logs)
            real_dispatch("EURCAD", {"noswap": {"a": 1}}, ["f"], catdir, logs.append)
            check(("warm", "EURCAD", OURS_WINDOW[0], OURS_WINDOW[1]) in calls and ("dispatch", "t619_noswap", ["noswap"], "EURCAD", OURS_WINDOW[0], OURS_WINDOW[1], ["f"], catdir, 1234, False, 10) in calls,
                  "real_dispatch: the window, the flags, the catalog, the memory price of a worker, no local fallback and ten remote workers: %s" % calls[-1:])
        tw_calls = []
        fake_tw = types.SimpleNamespace(run_trial=lambda card_doc, pair, window, sched, runner, flags_doc=None: tw_calls.append((card_doc, pair, window, sched, runner, flags_doc)) or {"tick_count": 5, "tick_cache_sha256": "S", "engine_seconds": 2.5, "peak_memory_mb": 100.0},
                                        cycles_from_trial=lambda res: [_cy(1, 2)], load_doc=lambda p: {"config": {"a": 1}, "p": p}, flags_document=lambda doc, pair: {"flags": 1}, tape_of=lambda doc: {"period": ["2022-06-01", "2026-07-15"], "ticks": 5, "sha": "S"})
        sys.modules["t556_static_twin"] = fake_tw
        got = real_trial({"config": {}}, "NZDCHF", ("w0", "w1"), {"flags": 1})
        check(got == {"tick_count": 5, "tick_sha": "S", "engine_seconds": 2.5, "peak_memory_mb": 100.0, "cycles": [_cy(1, 2)]} and tw_calls[0][1:] == ("NZDCHF", ("w0", "w1"), "off", None, {"flags": 1}), "real_trial: the card's own pipeline with the schedule off and the result in rows: %s" % tw_calls)
        cd, fd, win, ct = real_card_pair("card.json.gz", "NZDCHF")
        check(cd == {"config": {"a": 1}, "p": "card.json.gz"} and fd == {"flags": 1} and win[0].strftime("%Y-%m-%d") == "2022-06-01" and win[1].strftime("%Y-%m-%d") == "2026-07-15" and ct["ticks"] == 5, "real_card_pair: the card, the flags document, the window of the card's period and its tape")
        fake_tw.tape_of = lambda doc: {"period": None, "ticks": 5}
        try:
            real_card_pair("card.json.gz", "NZDCHF")
            check(False, "a card without a period is refused")
        except SystemExit as e:
            check("cannot be repeated" in str(e), "real_card_pair: a card without a period is refused")
        fake_tw.tape_of = lambda doc: None
        try:
            real_card_pair("card.json.gz", "NZDCHF")
            check(False, "a card without a tape is refused")
        except SystemExit:
            check(True, "")
    finally:
        for k, v in old_mods.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    # real_unit, write_gz, real_spec, Env defaults
    with tempfile.TemporaryDirectory() as td:
        seen = []
        old_lu = S1.load_unit
        S1.load_unit = lambda path, sym, era, base, money, cache_dir: seen.append((path, sym, era, base, money, cache_dir)) or {"u": 1}
        try:
            p = os.path.join(td, "d.gz")
            check(real_unit(p, "EURCAD", "early", {"b": 1}) is None and seen == [], "real_unit: no document, no unit")
            io.open(p, "w").close()
            check(real_unit(p, "EURCAD", "early", {"b": 1}) == {"u": 1} and seen == [(p, "EURCAD", "early", {"b": 1}, True, UNIT_DIR)], "real_unit: the unit of an existing document with money, in the cache of this module")
        finally:
            S1.load_unit = old_lu
        write_gz(os.path.join(td, "sub", "x.json.gz"), {"s": "Бы", "n": [1, 2]})
        raw = gzip.open(os.path.join(td, "sub", "x.json.gz"), "rb").read()
        check(all(b < 128 for b in raw) and read_gz(os.path.join(td, "sub", "x.json.gz")) == {"s": "Бы", "n": [1, 2]} and b" " not in raw and read_gz(os.path.join(td, "nope.gz")) is None, "write_gz: ASCII JSON without spaces, atomic; read_gz gives it back and None for a missing file")
        old_root = globals()["ROOT"]
        globals()["ROOT"] = td
        try:
            os.makedirs(os.path.join(td, "tick_cache", "XYZ"))
            with io.open(os.path.join(td, "tick_cache", "XYZ", "spec.json"), "w", encoding="utf-8") as f:
                json.dump({"swap_long": 1.5}, f)
            check(real_spec("XYZ") == {"swap_long": 1.5} and real_spec("NOPE") == {}, "real_spec: the symbol specification, {} for a missing one")
        finally:
            globals()["ROOT"] = old_root
    check(len(real_core()) == 8 and set(real_core()) <= set("0123456789abcdef"), "real_core: eight hex characters")
    e = Env()
    f1 = e.get_farm()
    check(isinstance(f1, T14.SshFarm) and e.get_farm() is f1, "Env.get_farm: one SshFarm, kept")
    sentinel = object()
    check(Env(farm=sentinel).get_farm() is sentinel, "Env.get_farm: a given farm is kept")
    rj = []
    old_rj = T14.run_jobs
    T14.run_jobs = lambda jobs, mw, wait, out=None: rj.append((jobs, mw, wait, out)) or 0
    try:
        check(Env().run_jobs(["j"], "OUT") == 0 and rj == [(["j"], 1, True, "OUT")], "Env.run_jobs: one worker, waiting")
    finally:
        T14.run_jobs = old_rj
    hw = []
    import heavy_gate as HG
    old_hg = HG.wait_until_free
    HG.wait_until_free = lambda label, log=None, **k: hw.append((label, log)) or True
    try:
        check(real_heavy_wait("L", "LOG") is True and hw == [("L", "LOG")], "real_heavy_wait: the gate with the label and the log")
    finally:
        HG.wait_until_free = old_hg
    # ---- jobs_of, lint_of, load_rows
    check(jobs_of("s1n_cure", []) == [] and jobs_of("t594_docs", []) == [], "jobs_of: no rows, no jobs")
    with _fake_card_of():
        r_a = S1.row("EURCAD", "early", "x", {"max_spread": 50}, False, SUB_B, KIND_B, interleaved=False, swap="on", catalog="C", run_id="abcd1234", deposit=1.0e7)
        jb = jobs_of("t594_docs", [r_a])
        check(len(jb) == 1 and jb[0]["catalog"] == "C", "jobs_of: B and C rows carry their own card")
    # ---- the scorer details
    unit = {"income": 100.0, "closed": 60.0, "endmark": 40.0, "floor": 50.0, "trades": 20}
    unit2 = {"income": 90.0, "closed": 50.0, "endmark": 40.0, "floor": 25.0, "trades": 10}
    md = money_diff(unit, unit2)
    check(near(md["d_closed"], 10.0) and near(md["d_endmark"], 0.0) and near(md["d_income"], 10.0) and near(md["floor_x"], 2.0) and near(md["trades_x"], 2.0), "money_diff: every half separately")
    check(money_diff(dict(unit, income=None), unit2)["d_income"] is None and money_diff(unit, dict(unit2, income=None))["d_income"] is None, "money_diff: an income of None on either side is no money")
    # lawful edge: exactly three signed legs are judged; zeros do not count
    check(law_text({"A": 1.0, "B": 2.0, "C": 3.0})["verdict"] is not None and law_text({"A": 1.0, "B": 2.0, "C": 3.0, "D": 0.0})["verdict"] is not None and law_text({"A": 1.0, "B": 2.0, "D": 0.0})["verdict"] is None, "law_text: three signed legs are judged, two are not, zero is not a sign")
    # constant_table: two pairs have a p, one does not
    check(constant_table({"A": ["buy", "sell"], "B": ["sell", "buy"]}, 2)["p"] is not None and constant_table({"A": ["buy", "sell"]}, 2)["p"] is None, "constant_table: the exact p needs two pairs")
    # c_tables: rows with a missing side are skipped one by one
    rs = lambda w, ib, is_: {"weak": w, "inc_buy": ib, "inc_sell": is_, "margin": ib - is_}            # noqa: E731
    sw = dict((s, {"early": rs("sell", 10.0, 2.0), "mid": rs("sell", 10.0, 2.0), "ours": rs("sell", 10.0, 2.0)}) for s in C_LEGS)
    ns = json.loads(json.dumps(sw))
    ns["EURCAD"]["early"] = rs("sell", 11.0, 3.0)
    ns["EURCAD"]["mid"] = None
    ns["EURCAD"]["ours"] = rs("sell", 14.0, 6.0)
    sw["GBPCAD"]["early"] = rs(None, 1.0, 1.0)
    ns["GBPCAD"]["early"] = rs("sell", 5.0, 3.0)
    ns["GBPCAD"]["mid"] = rs("sell", 11.0, 4.0)
    ns["GBPCAD"]["ours"] = None
    tab = c_tables(sw, ns)
    check(near(tab["effect"]["EURCAD"], (3.0 - 2.0) + (6.0 - 2.0)) and near(tab["effect"]["GBPCAD"], 4.0 - 2.0), "c_tables: the effect skips the eras without a swap-off reading and the eras without a weak side: %s" % tab["effect"])
    check(tab["flips"] == [] and tab["ns"]["GBPCAD"] == ["sell", "sell", None] and tab["sw"]["GBPCAD"] == [None, "sell", "sell"], "c_tables: a missing weak side is no flip")
    # score_c_items: the two reasons for INCOMPLETE of (59) separately; (58) needs seven pairs
    sw7 = dict((s, {"early": rs("sell", 10.0, 2.0), "mid": rs("sell", 10.0, 2.0), "ours": rs("sell", 10.0, 2.0)}) for s in C_LEGS)
    t7 = c_tables(sw7, json.loads(json.dumps(sw7)))
    it = score_c_items(t7, {"identical": True, "n_old": 1}, 6)
    check(it[59][0] is None and it[58][0] is True, "score_c_items: six ours cards is INCOMPLETE even when the table is full")
    few = c_tables(sw7, dict((s, json.loads(json.dumps(sw7[s])) if s != "USDJPY" else {"early": rs("sell", 1.0, 0.0), "mid": rs("sell", 1.0, 0.0), "ours": None}) for s in C_LEGS))
    it = score_c_items(few, {"identical": True, "n_old": 1}, 7)
    check(it[59][0] is None and few["persist_ns3"]["n"] == 6, "score_c_items: seven ours cards but a pair without its third era is INCOMPLETE")
    pairs_short = c_tables(dict((s, sw7[s]) for s in list(C_LEGS)[:5]), dict((s, sw7[s]) for s in list(C_LEGS)[:5]))
    check(score_c_items(pairs_short, None, 7)[58][0] is None, "score_c_items: (58) needs the early and mid weak sides of all seven pairs")
    # ---- render_b: the blocks that carry the differing cycles, the ties, the half
    def brec(sym, era, arm, blocks):
        return {"sym": sym, "era": era, "arm": arm, "role": "arm", "have": True, "cmp": {"identical": False, "n_only_old": 0, "n_only_new": len(blocks), "n_differ": 1, "first": 0, "n_old": 200, "n_new": 200}, "blocks": list(blocks), "old": None, "new": None, "n_old": 200, "n_new": 200,
                "sides": collections.Counter({"buy": len(blocks)})}
    recs = [brec("EURCAD", "early", "cap", [("EURCAD", "early", "2013H2")] * 3), brec("GBPCAD", "early", "cap", [("GBPCAD", "early", "2012H1"), ("GBPCAD", "early", "2011H1")]), brec("USDJPY", "mid", "cap", [("USDJPY", "mid", "2016H1")])]
    st = b_stats(recs)
    txt = render_b(st, score_b_items(st), {"when": "t", "plan_sha": "p", "md5": "m", "per_leg": {}}, law_text({}))
    check("the 1 largest hold 3 of 6 (at least 50 percent)" in txt and "top 5: EURCAD early 2013H2 3, GBPCAD early 2011H1 1, GBPCAD early 2012H1 1, USDJPY mid 2016H1 1" in txt, "render_b: the fewest blocks that hold half, and the top blocks with ties in the order of their names: %s" % [x for x in txt.splitlines() if "blocks (pair" in x])
    check(near(st["worst_share"], 0.015) and st["worst"] == 3 and st["n_diff_cycles"] == 6, "b_stats: the worst document by its share of the cycles (3 of 200) and the count of differing cycles")
    two_docs = [brec("EURCAD", "early", "cap", [("EURCAD", "early", "2013H2")]), brec("GBPCAD", "early", "cap", [("GBPCAD", "early", "2012H1")] * 4)]
    two_docs[0]["cmp"]["n_only_new"], two_docs[1]["cmp"]["n_only_new"] = 1, 4
    st2 = b_stats(two_docs)
    check(st2["worst"] == 4 and near(st2["worst_share"], 4.0 / 200), "b_stats: the worst is the maximum over the documents")
    no_old = dict(brec("EURCAD", "early", "cap", []), n_old=None)
    no_old["cmp"] = dict(no_old["cmp"], n_only_new=1)
    check(near(b_stats([no_old])["worst_share"], 1.0), "b_stats: a document with no cycle count has its share over 1 cycle")
    check(b_stats([])["worst"] == 0 and b_stats([])["worst_share"] == 0.0 and b_stats([])["effect"] == {} and b_stats([])["cells"] == [], "b_stats: nothing present, nothing counted")
    # b_per_leg and the effect: values and the identity of the old money in every field
    def mrec(sym, era, arm, role, old, new):
        return {"sym": sym, "era": era, "arm": arm, "role": role, "have": True, "cmp": {"identical": True, "n_only_old": 0, "n_only_new": 0, "n_differ": 0, "first": None, "n_old": 10, "n_new": 10}, "blocks": [], "old": old, "new": new, "n_old": 10, "n_new": 10, "sides": collections.Counter()}
    o = {"income": 100.0, "closed": 70.0, "endmark": 30.0, "floor": 50.0, "trades": 40, "yearly": 0.1}
    n = {"income": 130.0, "closed": 90.0, "endmark": 40.0, "floor": 60.0, "trades": 44, "yearly": 0.1}
    pl = b_per_leg([mrec("EURCAD", "early", "cap", "arm", o, n), mrec("EURCAD", "mid", "gF", "arm", o, n), mrec("EURCAD", "early", "noop", "control", o, n)])
    e = pl["EURCAD"]
    check(e["n"] == 2 and e["identical"] == 2 and near(e["d_closed"], 40.0) and near(e["d_endmark"], 20.0) and near(e["d_income"], 60.0) and near(e["floor_x"], 1.2) and near(e["trades_x"], 1.1) and set(pl) == {"EURCAD"}, "b_per_leg: every half summed and the ratios of sums, controls left out: %s" % e)
    rt = lambda sym, era, arm, t0, t1: dict(mrec(sym, era, arm, "arm", o, n), old_term=t0, new_term=t1)                       # noqa: E731
    plt = b_per_leg([rt("EURCAD", "early", "cap", 10.0, 14.0), rt("EURCAD", "mid", "gF", -2.0, -3.0)])["EURCAD"]
    check(plt["n_term"] == 2 and near(plt["d_term"], 3.0) and near(plt["d_income"] - plt["d_closed"] - plt["d_term"], 60.0 - 40.0 - 3.0), "b_per_leg: the true end mark change is summed, the drain etc is what is left of income minus closed minus end mark: %s" % plt)
    plm = b_per_leg([rt("EURCAD", "early", "cap", 10.0, 14.0), rt("EURCAD", "mid", "gF", None, -3.0)])["EURCAD"]
    check(plm["n_term"] == 1 and plm["n"] == 2, "b_per_leg: a document without a terminal floating is not counted in n_term")
    txt_t = render_b(b_stats([rt("EURCAD", "early", "cap", 10.0, 14.0)]), score_b_items(b_stats([])), {"when": "t", "plan_sha": "p", "md5": "m", "per_leg": b_per_leg([rt("EURCAD", "early", "cap", 10.0, 14.0)])}, law_text({}))
    rowb2 = [x for x in txt_t.splitlines() if x.startswith("  EURCAD ") and "+4" in x]
    check(rowb2 and rowb2[0].split()[4:6] == ["+4", "+6"] and "d drain etc" in txt_t, "render_b: the B2 row shows the true end mark change (+4) and the drain etc (+6 = d income 30 minus d closed 20 minus 4): %s" % rowb2[:1])
    ln_ = render_b(b_stats([rt("EURCAD", "early", "cap", None, 14.0)]), score_b_items(b_stats([])), {"when": "t", "plan_sha": "p", "md5": "m", "per_leg": b_per_leg([rt("EURCAD", "early", "cap", None, 14.0)])}, law_text({})).splitlines()
    nt_ = [ln_[i + 1] for i, x in enumerate(ln_) if "d drain etc" in x and x.startswith("  leg")]
    check(nt_ and nt_[0].split()[4:6] == ["n/a", "n/a"], "render_b: without the terminal floating of every document the end mark and the drain are n/a, not zero")
    check(b_per_leg([mrec("EURCAD", "early", "cap", "arm", None, n)]) == {} and b_per_leg([mrec("EURCAD", "early", "cap", "arm", dict(o, income=None), n)]) == {} and b_per_leg([mrec("EURCAD", "early", "cap", "arm", o, None)]) == {}, "b_per_leg: an arm without money in either version is left out")
    check(b_stats([mrec("EURCAD", "early", "cap", "arm", o, None)])["effect"] == {} and b_stats([mrec("EURCAD", "early", "cap", "arm", None, n)])["effect"] == {} and b_stats([mrec("EURCAD", "early", "cap", "arm", dict(o, income=None), n)])["effect"] == {}
          and near(b_stats([mrec("EURCAD", "early", "cap", "arm", o, n)])["effect"]["EURCAD"], 30.0) and b_stats([mrec("EURCAD", "early", "cap", "arm", o, dict(n, income=None))])["effect"] == {}, "b_stats: the per-leg effect needs the income of both versions")
    ctl = mrec("EURCAD", "early", "noop", "control", o, n)
    arm_ok = mrec("EURCAD", "early", "cap", "arm", o, n)
    check(len(b_verdicts([ctl, arm_ok])) == 1 and b_verdicts([ctl, dict(arm_ok, new=None)]) == [] and b_verdicts([dict(ctl, old=None), arm_ok]) == [] and b_verdicts([dict(ctl, new=None), arm_ok]) == [] and b_verdicts([ctl, dict(arm_ok, old=None)]) == []
          and b_verdicts([dict(ctl, have=False), arm_ok]) == [] and b_verdicts([ctl, dict(arm_ok, have=False)]) == [] and b_verdicts([ctl, dict(arm_ok, era="mid")]) == [] and b_verdicts([ctl, dict(arm_ok, sym="GBPCAD")]) == [], "b_verdicts: every missing piece (the arm's or the control's money in either version, a record that is not there, another cell) leaves the arm unjudged")
    # leave-one-pair-out at its exact numbers
    l2 = [mrec("EURCAD", "early", "cap", "arm", o, n), mrec("GBPCAD", "early", "cap", "arm", o, n), mrec("EURCAD", "early", "noop", "control", o, n), mrec("GBPCAD", "early", "noop", "control", o, n)]
    l2[1]["cmp"] = dict(l2[1]["cmp"], identical=False)
    st3 = b_stats(l2)
    loo = dict((x[0], x[1:]) for x in st3["loo"])
    check(loo == {"EURCAD": (1, 0, 1, 0), "GBPCAD": (1, 1, 1, 0)} and st3["verdicts"] == 2, "b_stats: leave-one-pair-out of (documents, identical, verdicts, moved): %s" % loo)
    # an arm with the old and the new money that moves its verdict
    o2 = dict(o, yearly=0.05)
    mv = b_stats([mrec("EURCAD", "early", "cap", "arm", o2, n), mrec("EURCAD", "early", "noop", "control", o, n)])
    check(mv["moved"] == 1 and mv["moved_rows"] == [("EURCAD", "early", "cap", "loss", "tie")], "b_verdicts: the old ratio below the control's is a loss, the new one equal a tie: %s" % mv["moved_rows"])
    # ---- cure/score A text: the other parents are counted from the digger's counts
    ia = {"when": "t", "plan_sha": "p", "md5": "m", "n_dropped": 9, "n_flat": 36, "drop": [("A", "f_a", 5), ("B", "f_b", 4)], "flat": [("C", "f_c", 3), ("D", "f_d", 2)]}
    ra = render_a({"rows": [], "items": dict((n_, (None, "x")) for n_ in (50, 51, 52, 53)), "twin": {"base": None, "x": {"cycles": [_cy(1, 3)], "patch": {"a": 1}, "tape_equal": True, "core": EXPECT_CORE, "engine_seconds": 5.0}}}, ia)
    check("READING OF (53)" not in ra, "render_a: no reading of (53) when the item is not uninformative")
    items_u = dict((n_, (None, "x")) for n_ in (50, 51, 52))
    items_u[53] = (True, "identical; exposure of the base twin 0 (UNINFORMATIVE: no basket reached)")
    ra_u = render_a({"rows": [], "items": items_u, "twin": {}}, ia)
    check("READING OF (53): the prediction is a HIT as written and it cures NOTHING about the ladder" in ra_u and "4 farm jobs" in ra_u, "render_a: an uninformative (53) is read as reach and the extension is proposed")
    mrow = lambda tag, sym, ex: {"tag": tag, "sym": sym, "arm": "mdp_x", "ref": "f_x", "n_ref": 5, "n_arm": 5, "cmp": {"n_differ": 0, "n_only_old": 0, "n_only_new": 0}, "exposure": ex, "money": {"d_income": None}}               # noqa: E731
    ra_p = render_a({"rows": [mrow("A1", "A", 9), mrow("A2", "C", 4), mrow("A3", "Z", 1)], "items": dict((n_, (None, "x")) for n_ in (50, 51, 52, 53)), "twin": {}}, ia)
    prow = dict((x.split()[1], x) for x in ra_p.splitlines() if x.startswith("  A") and "mdp_x" in x)
    check("arm exposure (pick score)" in ra_p and "9 (5)" in prow["A"] and "4 (3)" in prow["C"] and "1 (n/a)" in prow["Z"] and "EXPOSURE has two meanings, kept apart" in ra_p and "PICK SCORE" in ra_p, "render_a: the arm exposure and the pick score of the parent (adaptive document) are two columns of one cell, an A3 row has no pick score: %s" % prow)
    cav_a = ra_p[ra_p.index("TYPED CAVEATS"):]
    check("DEBT (owner T-616): the picks are the most exposed parents" in cav_a and BORDER + ": the picks" not in cav_a and NO_ORACLE in cav_a and "DEBT (owner T-243)" not in cav_a and cav_a.count(BORDER) == 3, "render_a caveats: the selection is a DEBT with its owner (cured by running the rest), the oracle is a limit of the corpus, a deferred task owns no DEBT: %s" % cav_a.count(BORDER))
    check("the other 7 dropped and 34 static-flat parents stay mechanism" in ra and "base     no document" in ra and "patch {\"a\": 1}" in ra and "deepest buy 3 / sell 0" in ra and "closed profit 1.00" in ra, "render_a: the other parents (9 - 2 and 36 - 2), a missing twin document, the numbers of a present one")
    # ---- the paragraph for the operator
    check(same_words({"identical": True}) == "совпали цикл в цикл" and same_words({"identical": None}) == "не сравнивались" and same_words({"identical": False, "cmp": {"n_only_old": 1, "n_only_new": 2}}) == "разошлись (циклов только в эталоне 1, только в новом 2)"
          and same_words({"identical": False, "cmp": {"n_differ": 4}}) == "разошлись (позиций с другим циклом 4)" and same_words({"identical": False}) == "разошлись (позиций с другим циклом ?)", "same_words: identical, not compared, the multiset counts, the digest counts")
    jr = lambda tag, ident, ok=True: {"tag": tag, "ok": ok, "identical": ident, "cmp": {"n_only_old": 0, "n_only_new": 0}}            # noqa: E731
    pr = plain_russian({"s1n_cure": {"results": [jr("A1", True), jr("A2", False), jr("A3", True), jr("L1", True), jr("L2", False, False), jr("L3", True)]},
                        "t594_docs": {"results": [jr("B1", True), jr("B2", False)]}, "t590_noswap": {"results": [jr("C1", True), jr("C2", False)]}})
    txt_pr = chr(10).join(pr)
    check(len(pr) == 4 and pr[0].startswith("ПРОСТЫМИ СЛОВАМИ") and "6 заданий, конвейер прошёл у 5" in txt_pr and "совпали в 4 случаях из 5" in txt_pr and "ДОГАДКА" in txt_pr and "рука совпали цикл в цикл, контроль разошлись" in txt_pr
          and "пересчитанный на ферме: совпали цикл в цикл; карточка нашей ленты без свопа против контроля со свопом: по структуре циклов (вход, выход, колена) разошлись" in txt_pr, "plain_russian: the counts and phrases come from the results: %s" % txt_pr[:400])
    check(plain_russian({}) == [pr[0]] and len(plain_russian({"t594_docs": {"results": [jr("B1", True)]}})) == 2 and "нет данных" in plain_russian({"t594_docs": {"results": [jr("B1", True)]}})[1], "plain_russian: a plan without a result is left out; a missing job says 'нет данных'")
    # ---- the mini report with its optional lines
    res = {"when": "w", "plan_sha": "p", "md5": "m", "tree": "tr", "core": "core line", "results": [
        {"tag": "A1", "kind": "s1nc", "sym": "NZDCHF", "era": "early", "arm": "mdp_x", "ok": True, "fail": [], "lines": ["    line one"], "why": "because", "mem": 150.0, "wall_s": 120.0, "maxrss_mb": 9000.0, "n_cycles": 5, "identical": True, "informative": True},
        {"tag": "A2", "kind": "s1nc", "sym": "GBPCHF", "era": "early", "arm": "f_y", "ok": False, "fail": ["bad thing"], "lines": [], "why": "w2", "mem": None, "wall_s": None, "n_cycles": 7, "identical": False, "informative": False},
        {"tag": "L1", "kind": "twin", "sym": "NZDCHF", "arm": "base", "ok": True, "fail": [], "lines": [], "why": "w3", "n_cycles": 9, "identical": True, "informative": None},
        {"tag": "C2", "kind": "ours", "sym": "USDCAD", "ok": True, "fail": [], "lines": [], "why": "w4"}]}
    env_r = Env(plan_path="/nonexistent/plan_%s.json")
    rm_ = render_mini_report(env_r, {"s1n_cure": res, "t594_docs": None, "t590_noswap": None}, {"when": "t", "plan_sha": "p", "md5": "m", "tree": "tr"})
    check("DISCLOSURE OF ORDER" in rm_ and "NOT a clean test of a prediction" in rm_, "render_mini_report: the disclosure of what was seen before the registration")
    check("MemAvailable at the start: 150.0 GB" in rm_ and "farm wall 120.0 s, peak memory (ru_maxrss) 9000.0 MB, 5 cycles" in rm_ and "    7 cycles" in rm_ and "RESULT: IDENTICAL" in rm_ and "RESULT: DIFFERENT (UNINFORMATIVE: exposure 0)" in rm_ and "RESULT: IDENTICAL (UNINFORMATIVE" not in rm_
          and "    FAIL: bad thing" in rm_ and "SUMMARY: 3 of 4 judged jobs PASS" in rm_ and "no mini result saved (run --mini t594_docs first)" in rm_ and "    line one" in rm_ and "A1 s1nc NZDCHF early  mdp_x: PASS" in rm_ and "L1 twin NZDCHF   base: PASS" in rm_ and "no plan file" in rm_, "render_mini_report: the optional lines of a job appear only when the field is there: %s" % [x for x in rm_.splitlines() if "RESULT" in x or "SUMMARY" in x])
    with tempfile.TemporaryDirectory() as td:
        p_ = os.path.join(td, "res_%s.json")
        io.open(p_ % "s1n_cure", "w", encoding="utf-8").write(json.dumps(res))
        io.open(os.path.join(td, "plan_s1n_cure.json"), "w", encoding="utf-8").write("[]")
        out_ = []
        env_m = Env(out=out_.append, plan_path=os.path.join(td, "plan_%s.json"), result_path=p_)
        check(cmd_mini_report(env_m, os.path.join(td, "m.txt")) == 0, "cmd_mini_report with one result")
        txt_ = io.open(os.path.join(td, "m.txt"), encoding="utf-8").read()
        check("farm code tree digest tr" in txt_ and "(sha256 " in txt_.splitlines()[1] and "no mini result saved (run --mini t590_noswap first)" in txt_, "cmd_mini_report: the tree digest of the first saved result, the plan sha of the plans that exist")


def _fresh(td, name, same=True):
    """A fake world in its own sub-directory of td: (fk, env, sell_free, flags, fp, rows_a, rows_b, rows_c, ours)."""
    d = os.path.join(td, name)
    os.makedirs(d, exist_ok=True)
    fk = _Fake(d, same=same)
    env, sell_free, flags, fp = _mk_env(d, fk)
    rows_a, rows_b, rows_c, ours = _write_plans(d, fk, env, sell_free, flags)
    return fk, env, sell_free, flags, fp, rows_a, rows_b, rows_c, ours


def _t_more2(check, near) -> None:
    import tempfile
    check(not lt(0.5 - EPS, 0.5) and lt(0.5 - 2 * EPS, 0.5), "lt: a gap of exactly EPS is not below, a gap of two EPS is")
    base_of, fresh_of, levp_of = _world()
    doc_of = lambda sym, era, par: {"cycles_raw": _deep(_EXPO[sym])}            # noqa: E731
    rows, notes, info = plan_s1n_cure(base_of, fresh_of, levp_of, doc_of, problems=_no_problems)
    rep = a_lint(rows, base_of=base_of, fresh_of=fresh_of, exists=lambda p: "s1f" in p.replace("\\", "/"), **_lint_kw())
    s1f_w = [w for w in rep["warnings"] if "already exists in the S1f pool" in w]
    check(len(s1f_w) == 2 and all("mdp_ccccccc3" in w for w in s1f_w) and not any("mdp_aaaaaaa1" in w for w in rep["warnings"]), "a_lint: the S1f warning names the drop arms and only them: %s" % s1f_w)
    nobuy = lambda sym: _toy(stop=4, cap=100.0, mult_stop_base_buy=0, max_lot_base_buy=1.5)            # noqa: E731
    spec = plan_twin_local(nobuy, lambda s: "c", lambda s: True, ("NZDCHF",))
    sp = json.loads(json.dumps(spec))
    sp["legs"]["NZDCHF"]["arms"]["x"] = {"mult_stop_base_buy": 1}
    check(not any("not a raised stop" in p for p in a_local_problems(sp, nobuy, lambda s: {"x": 1}, ("NZDCHF",))), "a_local_problems: a stop of 1 on a side the champion leaves uncapped (0) is a raised stop")
    # ---- real_card_pair: every None refuses
    import types
    old_tw = sys.modules.get("t556_static_twin")
    try:
        for label, kw in (("card", dict(load_doc=lambda p: None)), ("flags document", dict(flags_document=lambda doc, pair: None)), ("tape", dict(tape_of=lambda doc: None)), ("period", dict(tape_of=lambda doc: {"period": [], "ticks": 1}))):
            base = dict(load_doc=lambda p: {"config": {}}, flags_document=lambda doc, pair: {"f": 1}, tape_of=lambda doc: {"period": ["2022-06-01", "2026-07-15"], "ticks": 1})
            base.update(kw)
            sys.modules["t556_static_twin"] = types.SimpleNamespace(**base)
            try:
                real_card_pair("c", "NZDCHF")
                check(False, "real_card_pair refuses a missing %s" % label)
            except SystemExit as e:
                check("cannot be repeated" in str(e), "real_card_pair refuses a missing %s" % label)
    finally:
        if old_tw is None:
            sys.modules.pop("t556_static_twin", None)
        else:
            sys.modules["t556_static_twin"] = old_tw
    # ---- lint_of defaults, plan_summary, the files the commands write
    seen = []
    env_l = Env(lint_a=lambda rows_, expected=None: (seen.append(("a", expected)), {"problems": [], "warnings": []})[1], lint_b=lambda rows_, expected=None: (seen.append(("b", expected)), {"problems": [], "warnings": []})[1])
    lint_of("s1n_cure", env_l, [])
    lint_of("t594_docs", env_l, [])
    check(seen == [("a", None), ("b", None)], "lint_of: the plan is not rebuilt unless complete is asked for: %s" % seen)
    ps = plan_summary([{"kind": "k1", "role": "arm", "era": "early", "stage": 2}, {"kind": "k1", "part": "drop", "arm_kind": "mdp", "era": "early", "stage": 1}, {"kind": "k2", "era": "mid"}, {"kind": "k2", "era": "mid"}])
    check(ps == "k1/arm/-/early/stage 2 1, k1/drop/mdp/early/stage 1 1, k2/-/-/mid/stage None 2; 4 jobs", "plan_summary: kind / role or part / arm kind / era / stage with counts: %s" % ps)
    with tempfile.TemporaryDirectory() as td:
        env_s = Env(result_path=os.path.join(td, "r_%s.json"))
        save_result(env_s, "n", {"b": 1, "a": 2})
        raw = io.open(os.path.join(td, "r_n.json"), encoding="utf-8").read()
        check(raw.index('"a"') < raw.index('"b"') and json.loads(raw) == {"a": 2, "b": 1}, "save_result: sorted keys, readable back")
        tmp = os.path.join(td, "x.farm.json.gz")
        write_gz(tmp, {"a": 1})
        with io.open(tmp + ".meta.json", "w", encoding="utf-8") as f:
            json.dump({"wall_s": 5}, f)
        old_fp, old_rd = S1.farm_path, S1.read_doc_or_none
        S1.farm_path, S1.read_doc_or_none = (lambda r: tmp), (lambda p: read_gz(p))
        try:
            check(doc_and_meta({"x": 1}) == (tmp, {"a": 1}, {"wall_s": 5}), "doc_and_meta: the farm document and its sidecar")
            S1.farm_path = lambda r: tmp + "zz"
            check(doc_and_meta({"x": 1}) == (tmp + "zz", None, None), "doc_and_meta: no document, no sidecar")
        finally:
            S1.farm_path, S1.read_doc_or_none = old_fp, old_rd
        # ---- cmd_plan prints what it writes
        fk, env, sell_free, flags, fp, rows_a, rows_b, rows_c, ours = _fresh(td, "p")
        calls_l = []
        env.lint_a = lambda rows_, expected=None: (calls_l.append(expected), {"problems": [], "warnings": []})[1]
        cmd_plan("s1n_cure", True, env)
        info_line = [x for x in fk.out if x.startswith("[T-619] info:")][0]
        check(calls_l == [None] and '"local"' not in info_line and info_line.index('"drop"') < info_line.index('"flat"') < info_line.index('"n_dropped"'), "cmd_plan: the lint of the written plan does not rebuild it; the info line has sorted keys and no spec: %s" % info_line[:160])
        env.lint_a = lambda rows_, expected=None: {"problems": [], "warnings": ["w one"], "n": 6}
        fk.out.clear()
        cmd_check_plan("s1n_cure", env)
        check("  warning w one" in fk.out and any("lint: 0 problems, 1 warnings, 0 of 6 jobs still to run" in x for x in fk.out), "cmd_check_plan: warnings are printed; a lint without a count says 0 jobs to run: %s" % [x for x in fk.out if "lint:" in x])
        env.lint_a = lambda rows_, expected=None: {"problems": [], "warnings": []}
        env.lint_b = env.lint_a
        # ---- mini_a: the static route did not fire -> A2 fails
        fk2, env2, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "q")
        fk2.static_same = True
        rc2 = mini_a(env2, False, 1.0)
        res2 = json.load(io.open(env2.result_path % "s1n_cure", encoding="utf-8"))["results"]
        check(rc2 == 1 and not res2[1]["ok"] and any("did not fire" in f for f in res2[1]["fail"]) and res2[0]["ok"], "mini_a: a static parent equal to the adaptive document means the static route did not fire (A2 fails, exit 1)")
        # ---- mini_twin: the why line, the card path, the tape identity
        fk3, env3, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "r")
        spec_m = {"legs": {"NZDCHF": {"arms": {"base": {}, "x": {"mult_stop_base_sell": 7, "mult_stop_base_buy": 7}}, "first_knee": {"sell": 11}, "card": "run_catalog/X/card.json.gz"}}}
        res_m = mini_twin(env3, spec_m)
        check([j["tag"] for j in res_m] == ["L1", "L2"] and res_m[1]["why"] == 'local static twin of NZDCHF, arm x, patch {"mult_stop_base_buy": 7, "mult_stop_base_sell": 7}' and res_m[0]["why"] == "local static twin of NZDCHF, arm base, patch {}"
              and res_m[0]["sym"] == "NZDCHF", "mini_twin: the why line has the patch with sorted keys")
        paths = []
        orig_pair = env3.card_pair
        env3.card_pair = lambda path, sym: (paths.append(path), orig_pair(path, sym))[1]
        leg = spec_m["legs"]["NZDCHF"]
        absolute = os.path.join(td, "card.json.gz")
        run_twin_arm(env3, "NZDCHF", "base", {}, dict(leg, card=absolute), os.path.join(td, "t1.gz"))
        run_twin_arm(env3, "NZDCHF", "base", {}, dict(leg, card="run_catalog/X/card.json.gz"), os.path.join(td, "t2.gz"))
        check(paths == [absolute, os.path.join(ROOT, "run_catalog/X/card.json.gz")], "run_twin_arm: an absolute card path is used as it is, a relative one is read from the repository: %s" % paths)
        env3.card_pair = lambda path, sym: ({"config": dict(sell_free_cfg())}, {}, orig_pair(path, sym)[2], {"ticks": 777, "sha": "abc"})

        def trial_with(ticks, sha):
            env3.trial = lambda card2, sym, window, flags_doc: {"tick_count": ticks, "tick_sha": sha, "engine_seconds": 1.0, "peak_memory_mb": 1.0, "cycles": []}
            return run_twin_arm(env3, "NZDCHF", "base", {}, leg, os.path.join(td, "t3.gz"))["tape_equal"]
        check(trial_with(777, "abc") is True and trial_with(776, "abc") is False and trial_with(777, "zzz") is False, "run_twin_arm: the tape is the card's only when the tick count and the checksum are")
        env3.card_pair = lambda path, sym: ({"config": dict(sell_free_cfg())}, {}, orig_pair(path, sym)[2], {"ticks": 777, "sha": None})
        check(trial_with(777, "anything") is True and trial_with(776, "anything") is False, "run_twin_arm: a card without a checksum is compared by the tick count alone")
        # ---- ours_facts, run_ours_leg
        fk4, env4, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "s")
        check(ours_facts(env4, None) is None and ours_facts(env4, os.path.join(td, "no.json")) is None, "ours_facts: no path, or no file, gives no facts")
        card = os.path.join(td, "s", "card.json")
        io.open(card, "w", encoding="utf-8").write(json.dumps(_card_json("FP", ["--x"])))
        check(ours_facts(env4, card)["fp"] == "FP" and ours_facts(env4, card)["n_cycles"] == 2, "ours_facts: the facts of an existing card")
        outcomes = {}

        def disp(write, fail):
            def f(sym, jobs, fl, cat, out):
                if write:
                    os.makedirs(cat, exist_ok=True)
                    io.open(os.path.join(cat, "noswap.json"), "w", encoding="utf-8").write(json.dumps(_card_json("FP", fl)))
                return {}, fail
            return f
        for label, write, fail, want in (("card, no failure", True, {}, (True, {})), ("no card, a failure", False, {"noswap": "boom"}, (False, {"noswap": "boom"})), ("no card, no failure", False, {}, (False, {"noswap": "no card after the dispatch"})),
                                         ("card, a failure", True, {"x": "y"}, (False, {"x": "y"})), ("no card, another failure", False, {"x": "y"}, (False, {"x": "y", "noswap": "no card after the dispatch"}))):
            sub = os.path.join(td, "ro_" + label.replace(",", "").replace(" ", "_"))
            env4.noswap_catalog = sub
            env4.dispatch = disp(write, fail)
            outcomes[label] = run_ours_leg(env4, "EURCAD", 1.0) == want
        check(all(outcomes.values()), "run_ours_leg: the card and the failures of a dispatch together decide: %s" % [k for k, v in outcomes.items() if not v])
        # ---- the waits and the defaults
        fk5, env5, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "u")
        fk5.out.clear()
        cmd_run_ours(None, True, 1.0, env5)
        check(any(x.endswith("run-ours: 7 legs without a card: " + ",".join(C_LEGS)) for x in fk5.out), "cmd_run_ours: the legs without a card are listed")
        cmd_run_ours(["EURCAD"], False, 2.0, env5)
        check(fk5.waits[-1] == (70.0, 7200.0), "cmd_run_ours waits wait_hours x 3600 seconds for 70 GB: %s" % (fk5.waits[-1],))
        for sym in C_LEGS:
            if not ours_card_path(env5, sym):
                os.makedirs(os.path.join(env5.noswap_catalog, sym), exist_ok=True)
                io.open(os.path.join(env5.noswap_catalog, sym, "noswap.json"), "w", encoding="utf-8").write("{}")
        fk5.out.clear()
        check(cmd_run_ours(env=env5) == 0 and any(x.endswith("0 legs without a card: none") for x in fk5.out), "cmd_run_ours: the defaults (not dry, 6 hours) and the word 'none' when every leg has its card")
        n_before = len(fk5.waits)
        cmd_run_ours(["GBPCAD"], True, 1.0, env5)
        check(len(fk5.waits) == n_before, "cmd_run_ours --dry asks for no memory")
        seen_l = {}

        def launcher(path, stage, era, farm=None, dry=False, hooks=None):
            seen_l.update(dry=dry, stage=stage, era=era)
            hooks["lint"]([])
            return 0
        exps = []
        env5.lint_b = lambda rows_, expected=None: (exps.append(expected), {"problems": [], "warnings": []})[1]
        fk5.out.clear()
        cmd_launch("t594_docs", env=env5, launcher=launcher)
        check(seen_l == {"dry": False, "stage": None, "era": None} and fk5.waits[-1] == (70.0, 0.0) and exps == [None] and not any("ONE farm row" in x for x in fk5.out), "cmd_launch defaults: not dry, no waiting, the lint does not rebuild the plan; t594_docs has no note about the ours cards: %s %s" % (seen_l, fk5.waits[-1]))
        cmd_launch("t594_docs", None, None, False, 70.0, 0.5, env5, launcher)
        check(fk5.waits[-1] == (70.0, 1800.0), "cmd_launch waits wait_hours x 3600 seconds")
        fk5.out.clear()
        cmd_launch("t590_noswap", None, None, True, 70.0, 0.0, env5, launcher)
        check(not any("ONE farm row" in x for x in fk5.out), "cmd_launch --dry of t590_noswap does not print the ours note")
        cmd_launch("t590_noswap", None, None, False, 70.0, 0.0, env5, launcher)
        check(any("ONE farm row" in x for x in fk5.out), "cmd_launch of t590_noswap prints the ours note")
        # the defaults of cmd_mini and cmd_run_twin
        fk6, env6, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "v")
        check(cmd_mini("t594_docs", env=env6) == 0 and fk6.calls != [] and fk6.waits[-1] == (70.0, MINI_WAIT_H * 3600.0), "cmd_mini defaults: not dry, six hours of waiting")
        shutil_rm = __import__("shutil").rmtree
        shutil_rm(os.path.join(td, "v", "twin_NZDCHF"), ignore_errors=True)
        check(cmd_run_twin(env=env6) == 0 and os.path.exists(os.path.join(td, "v", "twin_NZDCHF", "base.json.gz")), "cmd_run_twin default: not dry, every missing arm")
        fk6.out.clear()
        cmd_progress(env6)
        check(any("local twin arms present: 3 of 3" in x for x in fk6.out) and any("ours cards present: 0 of 7" in x for x in fk6.out), "cmd_progress: the twin arms and ours cards present: %s" % [x for x in fk6.out if "present" in x])
        shutil_rm(os.path.join(td, "v", "twin_NZDCHF"), ignore_errors=True)
        fk6.out.clear()
        cmd_progress(env6)
        check(any("local twin arms present: 0 of 3" in x for x in fk6.out), "cmd_progress: no twin arm present")
        # ---- mini_c: the memory refusal of the second job
        fk7, env7, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "w")
        fk7.mem_seq = [(True, 150.0), (False, 12.0)]
        rc7 = mini_c(env7, False, 0.25)
        res7 = json.load(io.open(env7.result_path % "t590_noswap", encoding="utf-8"))
        check(rc7 == 1 and len(res7["results"]) == 1 and any("C2 not started: MemAvailable 12.0 GB" in x for x in fk7.out) and fk7.waits[-1] == (70.0, 900.0) and "dispatch USDCAD" not in fk7.calls, "mini_c: a refusal of the memory gate for the ours card starts nothing and fails the mini-run; wait seconds = hours x 3600")
        # ---- score_b: units are read only when both documents are there; a control that does not repeat
        fk8, env8, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "x")
        unit_calls = []
        env8.unit_of = lambda path, sym, era, base: (unit_calls.append(path), {"income": 1.0, "closed": 1.0, "endmark": 0.0, "floor": 1.0, "trades": 1, "yearly": 0.1})[1]
        score_b(env8)
        check(unit_calls == [], "score_b: no new document, no unit is computed")
        fk8.run_jobs(env8.jobs_of("t594_docs", rows_b[:2]), None)
        score_b(env8)
        check(len(unit_calls) == 4, "score_b: two documents present in both versions, four units: %d" % len(unit_calls))
        # ---- score_c: a parity that cannot be judged; flips in the messages
        fk9, env9, _s, _f, _p, ra, rb, rc, ou = _fresh(td, "y")
        env9.saved_worlds = lambda: ((lambda s_, e: None), (lambda s_, e: None), (lambda: []))
        env9.spec_of = lambda s_: {}
        fk9.run_jobs(env9.jobs_of("t590_noswap", rc), None)
        old_key = os.path.normpath(os.path.join(ROOT, rc[0]["old"]))
        fk9.refs.pop(old_key, None)
        res9 = score_c(env9)[1]
        check(res9["items"][57][0] is None, "score_c: a farm document without its saved twin cannot be judged for parity")
    rs = lambda w, ib, is_: {"weak": w, "inc_buy": ib, "inc_sell": is_, "margin": ib - is_}            # noqa: E731
    sw7 = dict((s, {"early": rs("sell", 10.0, 2.0), "mid": rs("sell", 10.0, 2.0), "ours": rs("sell", 10.0, 2.0)}) for s in C_LEGS)
    t_ok = c_tables(sw7, json.loads(json.dumps(sw7)))
    it = score_c_items(t_ok, {"identical": True, "n_old": 1}, 7)
    check("flips none" in it[58][1] and "flips none" in it[59][1], "score_c_items: no flip says 'none'")
    ns_f = json.loads(json.dumps(sw7))
    ns_f["GBPCHF"]["mid"] = rs("buy", 4.0, 9.0)
    it = score_c_items(c_tables(sw7, ns_f), {"identical": True, "n_old": 1}, 7)
    check("flips ['GBPCHF']" in it[58][1] and "flips ['GBPCHF']" in it[59][1], "score_c_items: a flip is named")
    # ---- render_c: the sources of the ours weak side, sorted
    info = {"when": "t", "plan_sha": "abc", "md5": "m", "n_ours": 7, "cost_text": cost_text_c(7)}
    tab = dict(t_ok, t215={"USDJPY": "sell", "EURCAD": "sell"})
    txt = render_c(tab, score_c_items(tab, None, 7), info, law_text({}), sw7, sw7, {})
    check('the T-508 ours table (T215 control cards) {"EURCAD": "sell", "USDJPY": "sell"}' in txt and '{"EURCAD": "sell", "GBPCAD": "sell", "GBPCHF": "sell", "NZDCHF": "sell", "NZDUSD": "sell", "USDCAD": "sell", "USDJPY": "sell"}' in txt and "they agree in 2 of 7 pairs" in txt,
          "render_c: both sources of the ours weak side are printed with sorted keys and counted: %s" % [x for x in txt.splitlines() if "two sources" in x])
    tab_no = dict(t_ok)
    tab_no.pop("t215", None)
    txt = render_c(tab_no, score_c_items(tab_no, None, 7), info, law_text({}), sw7, sw7, {})
    check("the T-508 ours table (T215 control cards) {}" in txt and "they agree in 0 of 7 pairs" in txt, "render_c: no T-508 ours table prints {}")
    check("about 4.0 hours" in cost_text_c(30) and "30 farm cards" in cost_text_c(30), "cost_text_c: 8 minutes a card")
    # ---- the structure of the ours card against its control
    fl = ["--interleaved", "--enable-swap"]
    ctrl = {"fp": "FPC", "tick_count": 9, "tick_sha": "S", "pad": 0.3, "window": list(OURS_WINDOW), "digests": ["a", "b"], "struct": ["s1", "s2"], "flags": fl}
    facts = {"fp": "FPN", "tick_count": 9, "tick_sha": "S", "pad": 0.3, "window": list(OURS_WINDOW), "digests": ["a", "x"], "struct": ["s1", "s2"], "flags": noswap_flags(fl), "core": EXPECT_CORE, "stopped_out": False, "n_cycles": 2}
    fps = {"asked": "FPN", "ctrl": "FPC"}
    jo = judge_ours("USDCAD", facts, ctrl, noswap_flags(fl), fl, fps, EXPECT_CORE)
    check(jo["ok"] and jo["struct"] == 0 and jo["identical"] is True and jo["cmp"]["n_differ"] == 1 and any("STRUCTURE of the cycles" in ln and "0 positions differ" in ln for ln in jo["lines"]),
          "judge_ours: the structure of the cycles equal to the control's while the money differs: the RESULT is IDENTICAL (structure), the money difference stays in cmp")
    jo = judge_ours("USDCAD", dict(facts, struct=["s1", "zz"]), ctrl, noswap_flags(fl), fl, fps, EXPECT_CORE)
    check(jo["struct"] == 1 and jo["identical"] is False and any("1 positions differ, first at 1" in ln for ln in jo["lines"]), "judge_ours: a different structure is counted and makes the result DIFFERENT")
    jo = judge_ours("USDCAD", facts, dict(ctrl, struct=None), noswap_flags(fl), fl, fps, EXPECT_CORE)
    check("struct" not in jo and not any("STRUCTURE" in ln for ln in jo["lines"]), "judge_ours: no structure digests, no structure line")
    check(struct_digests([{"direction": 1, "levels": 3, "open_time": "a", "close_time": "b", "profit": 5.0}]) == struct_digests([{"direction": 1, "levels": 3, "open_time": "a", "close_time": "b", "profit": 9.0}]) != struct_digests([{"direction": 1, "levels": 4, "open_time": "a", "close_time": "b"}])
          and len(struct_digests([{"direction": 1}])[0]) == 12 and struct_digests([]) == [], "struct_digests: the profit is not part of the structure, the levels are")
    # ---- b_stats: the control of a cell is the control of THAT cell; render_b: the half rule and the table
    def mr(sym, era, arm, role, ident, blocks=()):
        c = {"identical": ident, "n_only_old": 0, "n_only_new": len(blocks), "n_differ": 0 if ident else 1, "first": None, "n_old": 100, "n_new": 100}
        return {"sym": sym, "era": era, "arm": arm, "role": role, "have": True, "cmp": c, "blocks": list(blocks), "old": None, "new": None, "n_old": 100, "n_new": 100, "sides": collections.Counter()}
    recs = [mr("EURCAD", "early", "noop", "control", True), mr("EURCAD", "early", "cap", "arm", True), mr("GBPCAD", "mid", "noop", "control", False), mr("GBPCAD", "mid", "cap", "arm", True)]
    stc = b_stats(recs)
    check([(c["sym"], c["ctl_identical"]) for c in stc["cells"]] == [("EURCAD", True), ("GBPCAD", False)], "b_stats: every cell reads the control of its own leg and era: %s" % stc["cells"])
    txt = render_b(stc, score_b_items(stc), {"when": "t", "plan_sha": "p", "md5": "m", "per_leg": {}}, law_text({}))
    check(re.search(r"GBPCAD\s+mid\s+1\s+1\s+NO\s+0", txt) is not None and re.search(r"EURCAD\s+early\s+1\s+1\s+yes\s+0", txt) is not None, "render_b: the control column says yes and NO: %s" % [x for x in txt.splitlines() if "GBPCAD" in x][:2])
    three = [mr("EURCAD", "early", "cap", "arm", False, [("EURCAD", "early", "2013H2")] * 2), mr("GBPCAD", "early", "cap", "arm", False, [("GBPCAD", "early", "2012H1")] * 2), mr("USDJPY", "mid", "cap", "arm", False, [("USDJPY", "mid", "2016H1")] * 2)]
    st3 = b_stats(three)
    txt3 = render_b(st3, score_b_items(st3), {"when": "t", "plan_sha": "p", "md5": "m", "per_leg": {}}, law_text({}))
    check("the 2 largest hold 4 of 6 (at least 50 percent)" in txt3, "render_b: two blocks of three are needed to hold half: %s" % [x for x in txt3.splitlines() if "largest" in x])
    sec = [mr("EURCAD", "early", "cap", "arm", False, [("EURCAD", "early", "2013H2")] * 3), mr("GBPCAD", "early", "cap", "arm", False, [("GBPCAD", "early", "2012H1")])]
    stp = b_stats(sec)
    check(stp["blocks"][("EURCAD", "early", "2013H2")] == 3 and stp["n_diff_cycles"] == 4, "b_stats: blocks counted over the documents")
    # ---- the last survivors
    check(twin_exposure([{"direction": -1}], {"sell": 1}) == 0 and twin_exposure([{"direction": -1, "levels": 1}], {"sell": 1}) == 1, "twin_exposure: a cycle without levels counts for 0")
    with tempfile.TemporaryDirectory() as td2:
        fk10, env10, _s, _f, _p, ra10, rb10, rc10, ou10 = _fresh(td2, "z")
        card2 = os.path.join(td2, "card.json")
        io.open(card2, "w", encoding="utf-8").write(json.dumps(_card_json("FP", ["--x"])))
        check(len(ours_facts(env10, card2)["struct"]) == 2, "ours_facts: one structure digest per cycle of the card")
        seen_calls = []
        env10.dispatch = lambda sym, jobs, fl, cat, out: (seen_calls.append(sym), os.makedirs(cat, exist_ok=True), io.open(os.path.join(cat, "noswap.json"), "w", encoding="utf-8").write(json.dumps(_card_json("FP", fl))), ({}, {}))[3]
        check(cmd_run_ours(["EURCAD"], env=env10) == 0 and seen_calls == ["EURCAD"], "cmd_run_ours default: not dry, a leg without a card is dispatched")
    base3 = [_cy(1, 3), _cy(-1, 10)]
    one_ok = {"label": "x", "tag": "A1", "have": True, "cmp": {"identical": True, "n_only_old": 0, "n_only_new": 0}, "exposure": 1}
    it_k = score_a_items([one_ok] * 2, [one_ok] * 2, {"base": {"cycles": base3}, "sell_up": {"cycles": list(base3)}}, list(base3), {"sell": 11, "buy": 6})
    check('first changed knee {"buy": 6, "sell": 11}' in it_k[53][1], "score_a_items: the knees are printed with sorted keys: %s" % it_k[53][1])
    recs2 = [mr("EURCAD", "mid", "noop", "control", True), mr("GBPCAD", "mid", "noop", "control", False), mr("GBPCAD", "mid", "cap", "arm", True)]
    st_c = b_stats(recs2)
    check([(c["sym"], c["ctl_identical"]) for c in st_c["cells"]] == [("GBPCAD", False)], "b_stats: the control of a cell is the control of its own leg even when another leg's control of the same era comes first: %s" % st_c["cells"])
    jr2 = lambda tag, ident, ok=True: {"tag": tag, "ok": ok, "identical": ident, "cmp": {"n_only_old": 0, "n_only_new": 0}}            # noqa: E731
    pr_a = plain_russian({"s1n_cure": {"results": [jr2("A1", True), jr2("A2", False), jr2("A3", False), jr2("L1", True), jr2("L2", True), jr2("L3", True)]}})[1]
    check("родитель, отброшенный новым правилом: совпали цикл в цикл; статический родитель и его статическая рука: разошлись (циклов только в эталоне 0, только в новом 0); двойник NZDCHF на нашей ленте с правкой остановки против базового: совпали цикл в цикл" in pr_a
          and "Статический прогон отличается от адаптивного эталона: разошлись" in pr_a, "plain_russian: every phrase of the first paragraph comes from its own job: %s" % pr_a[:600])
    pr_c = plain_russian({"t590_noswap": {"results": [jr2("C1", True), {"tag": "C2", "ok": True, "identical": True, "struct": 0, "cmp": {"n_differ": 398, "n_a": 671}}]}})[1]
    check("по структуре циклов (вход, выход, колена) совпали цикл в цикл, по деньгам разошлись 398 циклов из 671" in pr_c, "plain_russian: the ours card is judged by its structure, the money difference is counted: %s" % pr_c[:300])
    pr_none = plain_russian({"s1n_cure": {"results": []}})[1]
    check(pr_none.count("нет данных") == 4 and "0 заданий" in pr_none, "plain_russian: a plan with no jobs says 'нет данных' for each phrase")


def sell_free_cfg():
    return _toy(stop=4, cap=100.0, max_lot_base_buy=1.5)


def _t_report(check, near) -> None:
    rows = [{"era": "early"}] * 43 + [{"era": "mid"}] * 42
    c = cost_estimate(rows)
    check(c["jobs"] == 85 and c["early"]["jobs"] == 43 and c["mid"]["jobs"] == 42 and c["early"]["price_mb"] == 14964 and c["mid"]["price_mb"] == 27369 and c["early"]["fleet"] == 10 and c["mid"]["fleet"] == 5
          and near(c["early"]["hours"], 43 / 80.0) and near(c["mid"]["hours"], 42 * 300.0 / 5 / 3600.0) and near(c["total_hours"], 43 / 80.0 + 42 * 300.0 / 5 / 3600.0), "cost_estimate: 85 jobs, the prices, the fleets and the hours (start rate against runtime): %s" % c)
    c2 = cost_estimate([{"era": "early"}] * 6)
    check(near(c2["early"]["hours"], 6 / 80.0) and "mid" not in c2 and near(c2["total_hours"], 6 / 80.0), "cost_estimate: 6 early jobs are bound by the start rate")
    c3 = cost_estimate([{"era": "early"}] * 400)
    check(near(c3["early"]["hours"], 400 / 80.0), "cost_estimate: early jobs run 19 s of fleet time each against 45 s between starts: bound by the start rate")
    c4 = cost_estimate([{"era": "mid"}] * 100)
    check(near(c4["mid"]["hours"], 100 * 300.0 / 5 / 3600.0) and "early" not in c4, "cost_estimate: mid jobs (60 s of fleet time each) are bound by the runtime")
    pb = prediction_block()
    check(pb[0].startswith("THE PREDICTION BLOCK (50)-(59)") and len(pb) == 1 + 2 * 10 and "(50) [0.90]" in pb[1] and "(59) [0.50]" in pb[-2] and pb[2].strip().startswith("DECISION:"), "prediction_block: ten items with their probabilities and decision rules")
    dc = duty_commands()
    check(dc[0].startswith("COMMAND LINES FOR THE DUTY SESSION") and any("--launch t594_docs --stage 2" in x for x in dc) and any("--run-ours" in x for x in dc) and any("--run-twin" in x for x in dc) and any("--score t590_noswap" in x for x in dc), "duty_commands: launch, run-ours, run-twin and score lines")
    check(sorted(P) == list(range(50, 60)) and sorted(DECISION) == list(range(50, 60)) and all(0.0 < P[n]["p"] < 1.0 and P[n]["text"] for n in P), "the prediction block is numbered (50)-(59), every item with a probability and a decision rule")
    check(set(PLAN_NAMES) == set(OWNER) and OWNER == {"s1n_cure": "T-616", "t594_docs": "T-594", "t590_noswap": "T-590"}, "every plan has its owning task")


def _t_misc(check, near) -> None:
    glyphs = "".join(chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(BORDER == "".join(chr(c) for c in (0x413, 0x420, 0x410, 0x41D, 0x418, 0x426, 0x410, 0x20, 0x41A, 0x41E, 0x420, 0x41F, 0x423, 0x421, 0x410)), "the typed caveat words")
    check(PLAN_NAMES == ("s1n_cure", "t594_docs", "t590_noswap") and SUB_A == "s1nc" and KIND_A == "s1nc" and SUB_B == "t514" and KIND_B == "t594d" and SUB_C == "t590h" and KIND_C == "t590h" and STOP == "mult_stop_base", "the design names are those of the brief")
    check(EXPECT_CORE == "41c36b9f" and MIN_AVAIL_GB == 70.0 and MINI_WAIT_H == 6.0 and OURS_WINDOW == ("2022-06-01", "2026-07-15") and TIE == 0.02 and NO_SWAP_FLAG == "--enable-swap", "the core stamp, 70 GB, six hours, the ours window, the tie band and the swap switch")
    check(PLAN_PATH.replace("\\", "/").endswith("logs/t619/plan_%s.json") and MINI_REPORT.replace("\\", "/").endswith("docs/reports/T619_small_debts_mini.txt") and SCORE_REPORT.replace("\\", "/").endswith("docs/reports/T619_%s_score.txt")
          and TWIN_CATALOG.replace("\\", "/").endswith("run_catalog/T619_TWIN_%s") and NOSWAP_CATALOG.replace("\\", "/").endswith("run_catalog/T619_NOSWAP") and CONTROL_CATALOG.replace("\\", "/").endswith("run_catalog/T608_RERUN")
          and OLD_TWIN.replace("\\", "/").endswith("run_catalog/T556_TWINC_%s/twin.json.gz") and T514_DIR.replace("\\", "/").endswith("logs/t485_hist/t514") and SWAP0_DIR.replace("\\", "/").endswith("logs/t485_hist_swap0/common"), "the report, plan and catalog paths")
    check(len(script_md5()) == 12 and RUN_S == {"early": 190.0, "mid": 300.0} and START_PER_H == 80.0 and FLEET_CAP == {"early": 10, "mid": 5}, "script md5 and the T-614 prices")
    check(MINI_PRED.startswith("PREDICTION OF THE MINI-RUN") and "(50)-(59)" in MINI_PRED, "the mini-run prediction is in the script")
    import dataclasses
    from python_bridge.config import SupervisorConfig
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    check("mult_stop_base_buy" in names and "max_open_orders_base_sell" in names and "mult_stop_base_sell" in names, "the config fields the plans read exist in SupervisorConfig")
    check(os.path.basename(os.path.abspath(__file__)) == "t619_small_debts.py", "the script keeps its registered name (the mutation harness runs the copy under the real name)")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t619_small_debts self-test: a process start (ssh / engine) was attempted")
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
    for fn in (_t_helpers, _t_pick, _t_plan_a, _t_twin_spec, _t_plan_b, _t_plan_c, _t_judge, _t_flows, _t_score_a, _t_score_b, _t_score_c, _t_score_e2e, _t_more, _t_more2, _t_report, _t_misc):
        try:
            fn(check, near)
        except (Exception, SystemExit) as e:                                     # noqa: BLE001 - a crashing section (a refusal included) is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t619_small_debts self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t619_small_debts: OK (%.1f s: the pick rule, the three plans and their lints on a toy world, the local twin spec by an independent closed form, the judges of a farm document / a twin arm / an ours card at every failure branch, "
          "the mini-runs end to end on a fake farm (gates, memory, resume, identical and different arms), the launchers, the scorers of the three plans at the bars of predictions (50)-(59), the report)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", choices=PLAN_NAMES)
    ap.add_argument("--write", nargs="?", const="1", default=None, help="--plan: write the plan files; --score: the report path")
    ap.add_argument("--check-plan", choices=PLAN_NAMES)
    ap.add_argument("--mini", choices=PLAN_NAMES)
    ap.add_argument("--mini-report", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--launch", choices=PLAN_NAMES)
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=("early", "mid"))
    ap.add_argument("--min-gb", type=float, default=MIN_AVAIL_GB)
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--run-ours", action="store_true")
    ap.add_argument("--legs")
    ap.add_argument("--run-twin", action="store_true")
    ap.add_argument("--arms")
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", choices=PLAN_NAMES)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan(a.plan, a.write is not None)
    if a.check_plan:
        return cmd_check_plan(a.check_plan)
    if a.mini:
        return cmd_mini(a.mini, a.dry, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.mini_report:
        return cmd_mini_report()
    if a.launch:
        return cmd_launch(a.launch, a.stage, a.era, a.dry, a.min_gb, 0.0 if a.wait_hours is None else a.wait_hours)
    if a.run_ours:
        return cmd_run_ours([x for x in (a.legs or "").split(",") if x] or None, a.dry, 6.0 if a.wait_hours is None else a.wait_hours)
    if a.run_twin:
        return cmd_run_twin([x for x in (a.arms or "").split(",") if x] or None, a.dry)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(a.score, None if a.write in (None, "1") else a.write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
