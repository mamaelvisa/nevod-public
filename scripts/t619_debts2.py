#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from run documents and study cards (t613_stage1.load_unit, t619_clean_pairs.make_cells), not through scripts/verdict_table.py; each one is PAIRED (an arm against its parent / reference on the SAME window), DECOMPOSED (closed profit and end mark apart as differences, floor apart as a ratio of two positive floors) and carries a trades column
# rank:ok - no candidate is ranked: the picks of the mini-run are mechanical rules on counts (largest exposure, fewest saved cycles, smallest memory peak) that choose WHICH job proves the path first, never a performance ranking; every other sorted() orders printed lines
"""T-619 P6b: THE FARM PLANS THAT CURE THE DEBTS P1-P3 LEFT OPEN - plans, lint, cost, judged mini-run, launchers, scorers and the local-proof spec.

WHY.  The three packages of 26-27.10 (docs/tasks.yaml T-619 p1_result_1026, p2_result_1026, p3_result_1027) closed what the farm could close and typed what it could not.  Four typed DEBTS need the farm (or one local job) and nothing else:
  D1  (owner T-616)  the by-construction statements of S1n: (a) 7 of the 9 parents the corrected drop rule DROPPED have no arm document (2 are measured), (b) 34 of the 36 static-flat parents have no static arm document (2 are
                     measured), (c) the knee-11 arithmetic of the NZDCHF static ladder is untested because the twin on OUR tape never opens a sell basket of 11 levels: the STATIC champion twin of NZDCHF on a HISTORY era with the sell stop 9 -> 12.
  D2  (owner T-590)  13 of the 14 saved swap-off documents of 03.10 (7 pairs x early / mid; USDCAD early is re-run and identical) were never re-run on the current core.
  D3  (owner T-495)  (a) the 9 CHAMP parents of cap05 without a re-run on the current core (the brief said 8: EURGBP pool_1de6c603 is a RAND parent, not one of the 10 CHAMP picks), and the 25 RAND parents, which are the reading of 4 of 5 legs;
                     (b) the STATIC twin of cap05 (the live bots run the static route): the 10 CHAMP parents and their cap arms with --static-mode on OUR tape, 20 runs on the job server.
  D4  (owner T-619)  a static STEP arm has no local engine twin: the farm path was proven on static PARENTS (triple C), a static patch arm (triple E) and an ADAPTIVE step arm (triple F), never on the composition.

DEFINITIONS (fixed before any new number existed)
  COMPLEMENT  the rows of the plan s1n_cure that were NOT run: dropped parents = candidates of t619_small_debts.cure_candidates['drop'] minus the parents of the rows 'drop' of logs/t619/plan_s1n_cure.json; static-flat = candidates['flat'] minus the
              rows 'flat'.  The 9 dropped parents are a SUBSET of the 36 flat ones, so the A2 complement holds the static twin of 7 dropped and 2 A1 parents as well.
  COMPARATOR  an arm is judged against the SAME-LAUNCH farm document of its parent (adaptive: a farm parent row of this plan; static: the farm static parent of s19 / s1n, or a farm parent row of this plan where only a LOCAL static document
              exists), and, as a second column, against the local f_ parent.  Core drift (09.10 local documents against the 41c36b9f farm) is then separated from the lever by the first column.
  IDENTICAL   two documents are identical when their cycle lists are equal position by position (canonical JSON).  EXPOSURE = baskets of the arm document that opened a knee deeper than the changed stop; an identical document with exposure 0
              is UNINFORMATIVE and does not count as a cure.
  UNIT OF EVIDENCE = THE LEG (CLAUDE.md, 24.10): every table is per leg first and per era inside; counts over parents are references; parents of one leg and era share ONE tape (14 price paths in the S1n rows).
  NO ROUTE IS GUESSED: the history path of t614_farm_hist carries D1 / D2 (documents), the job server of farm_pool (dispatch_configs, flags of the realmoney arm plus --static-mode for D3b) carries D3; nothing runs locally except the
              plans, the lints, the scorers and, if the duty session says so, ONE local engine job of D4 behind scripts/heavy_gate.py.

COMMANDS (exit codes: 0 ok, 2 lint / farm refusal / failed judge, 3 memory gate, 4 code gate)
    python -X utf8 scripts/t619_debts2.py --self-test
    python -X utf8 scripts/t619_debts2.py --plan hist|d3a_champ|d3a_rand|d3b [--write]      # emit (logs/t619/debts2/plan_*.json), print sizes, notes, the lint; --write writes the file only if the lint is clean
    python -X utf8 scripts/t619_debts2.py --check-plan hist|d3a_champ|d3a_rand|d3b          # the lint of the file, no ssh, no engine
    python -X utf8 scripts/t619_debts2.py --cost                                            # jobs, worker-hours, wall hours, memory fleet per stage
    python -X utf8 scripts/t619_debts2.py --mini [--dry] [--wait-hours H]                   # the judged mini-run: 7 jobs ONE AT A TIME; docs/reports/T619_debts2_mini.txt (SUMMARY: 7 of 7 jobs PASS)
    python -X utf8 scripts/t619_debts2.py --launch hist [--stage N] [--era early|mid] [--dry] [--wait-hours H]      # stage 1 D1a, 2 D1c, 3 D1b, 4 D2
    python -X utf8 scripts/t619_debts2.py --launch d3a_champ|d3a_rand|d3b [--stage N] [--legs A,B] [--dry] [--wait-hours H]      # d3a: stage 3 = the re-runs; d3b: stage 1 CHAMP (default), 2 RAND
    python -X utf8 scripts/t619_debts2.py --progress
    python -X utf8 scripts/t619_debts2.py --score d1|d2|d3a|d3b [--out PATH]                # d1 = D1a + D1b + D1c; per-leg tables, predictions by their text, segments, typed caveats
    python -X utf8 scripts/t619_debts2.py --d4 [--local-run] [--wait-hours H]               # D4: the unit table and the spec; --local-run is the ONE local engine job (behind heavy_gate)
    python -X utf8 scripts/t619_debts2.py --chain [--write]                                 # logs/chains/T619_debts2_chain_plan.json
    python -X utf8 scripts/t619_debts2.py --design [--out PATH]                             # docs/reports/T619_debts2_design.txt

Provenance: written 27.10.2026, package P6b of the five-day plan T-619 (instrument id T-619; the debts keep the owners named above).
"""
from __future__ import annotations

import argparse
import collections
import contextlib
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

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): rows, units, launcher with its memory-sized fleet
import t613_variants as V                         # noqa: E402 - the memory gate, the mini flow, the core line, the retry (never edited)
import t616_dropfix as D                          # noqa: E402 - the corrected drop rule, the engine's own lot ladder (never edited)
import t619_small_debts as SD                     # noqa: E402 - the cure candidates, the cycle comparison, the judge of a farm document, the weak side (never edited)
import t619_clean_pairs as CP                     # noqa: E402 - the cap05 plan, the cells of a card pair, the cap launcher (never edited)
import t619_static_steps as SS                    # noqa: E402 - the static parent resolution (never edited)
import leg_or_law as LL                           # noqa: E402 - the verdict word per leg effect vector (never edited)

T, T14, W = S1.T, S1.T14, S1.W
PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
NAV_CUT_TEXT = ("the halves are cut from ONE full-window run and each half's income is the NAV reading of t274_side_doctor (closed profit by CLOSE time inside the half, plus the floating mark: half A gets the floating at its last hour, half B the floating at "
                "the end of the run minus that value), so a basket open at the cut adds its floating at the cut to half A and only the CHANGE of its floating plus its closed profit to half B; it is NOT counted whole in the half it closes in "
                "(that was the closed-only reading before T-505); the hourly floating carries no swap")
BORDER = D.BORDER                                 # the typed caveat words: a limit of the corpus (CLAUDE.md: every other caveat is a DEBT with an owning task id)
SCHEMA = 1
OWNER = "T-619"
DEBT_OWNER = {"d1": "T-616", "d2": "T-590", "d3": "T-495", "d4": "T-619"}
EXPECT_CORE = V.EXPECT_CORE                       # core_sha256()[:8] of the engine the documents are meant to be made on
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
ERAS = tuple(S1.ERAS)
SIDES = ("buy", "sell")
canon = W.canon
ge, le, _f = S1.ge, S1.le, S1._f
EPS = S1.EPS

LOG_DIR = os.path.join(ROOT, "logs", "t619", "debts2")
PLAN_HIST = os.path.join(LOG_DIR, "plan_hist.json")
PLAN_D3A = {"d3a_champ": os.path.join(LOG_DIR, "plan_d3a_champ.json"), "d3a_rand": os.path.join(LOG_DIR, "plan_d3a_rand.json")}
PLAN_D3B = os.path.join(LOG_DIR, "plan_d3b.json")
PLAN_NAMES = ("hist", "d3a_champ", "d3a_rand", "d3b")
CAP05_PLAN = os.path.join(ROOT, "logs", "t619", "clean_pairs", "plan_cap05.json")
S1N_PLAN = os.path.join(ROOT, "logs", "t619", "plan_s1n_cure.json")
UNIT_DIR = os.path.join(LOG_DIR, "units")
STATE_PATH = os.path.join(LOG_DIR, "mini_state.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_debts2_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_debts2_score_%s.txt")
DESIGN_REPORT = os.path.join(ROOT, "docs", "reports", "T619_debts2_design.txt")
CHAIN_PATH = os.path.join(ROOT, "logs", "chains", "T619_debts2_chain_plan.json")
D4_SPEC = os.path.join(LOG_DIR, "d4_spec.json")
D4_SUB = "t619d4"                                  # logs/t485_hist/t619d4: a side directory the reports do not read as history

SUB_D1A, SUB_D1B, SUB_D1C, SUB_D2 = "t619da", "t619db", "t619dc", "t619d2"        # farm sub-directories: adaptive D1a, static D1b, the NZDCHF twin, the swap-off re-runs (never the subs of the earlier plans: a static and an adaptive arm of one parent share a file name)
HIST_SUBS = (SUB_D1A, SUB_D1B, SUB_D1C, SUB_D2)
KIND_OF_SUB = {SUB_D1A: "d1a", SUB_D1B: "d1b", SUB_D1C: "d1c", SUB_D2: "d2"}
STAGE_OF = {"d1a": 1, "d1c": 2, "d1b": 3, "d2": 4}
STAGE_NAME = {1: "D1a adaptive mdp arms of the 7 other dropped parents and their farm parents (early)", 2: "D1c NZDCHF static champion and sell stop 12 (early, mid)",
              3: "D1b static mdp arms of the 34 other static-flat parents (early)", 4: "D2 the 13 swap-off re-runs (early, mid)"}
HIST_REQUIRED = ("sym", "era", "arm", "config_patch", "static", "interleaved", "sub", "kind", "part", "stage", "champion", "catalog", "run_id")
D1C_SYM = "NZDCHF"
D1C_PATCH_FIELD = "mult_stop_base_sell"
D1C_KNEE = 11                                      # the first knee at which the static sell ladder of the NZDCHF champion differs under the stop 12 (SD.static_changes)
D2_SKIP = tuple([SD.C_PARITY])                     # ("USDCAD", "early"): re-run on the farm and identical (T-619 p1_result_1026)
SUB_CAP_S = "T619_CAP05S_"                         # run_catalog prefix of the static twin cards of cap05
STATIC_FLAG = "--static-mode"
PARENT_KEY, ARM_KEY = "sp", "sc"                   # card keys of the static parent twin and the static cap arm: sp_<hex>, sc_<hex>

FARM_GB, RESERVE_GB, SLOT_CAP = CP.FARM_GB, CP.RESERVE_GB, CP.SLOT_CAP
START_S = 45.0                                     # the farm scheduler starts one history job per 45 s (t614_farm_worker.RAMP_S)
FLEET_CAP = {"early": S1.EARLY_FLEET, "mid": S1.MID_FLEET}
DEFAULT_S = {"early": 150.0, "mid": 330.0}         # worker seconds of a history job when no sidecar measured it
MINI_TAGS = ("M1", "M2", "M3", "M4", "M5", "M6", "M7")
MINI_N = len(MINI_TAGS)
MINI_MIN_DIFF = 0.01                               # a changed path must differ from its reference in at least this share of cycle positions
DRIFT_BAR = 0.01                                   # a parent re-run within this share of the pool card counts as the same run (CP.MINI_MIN_DIFF)
LOCAL_PEAK_BAR_MB = 10000.0                        # the local rule of the brief: one engine job at a time, under 10 GB

# ============================================================================== the predictions, WRITTEN BEFORE ANY JOB OF THIS PACKAGE (this block is printed verbatim in every report)

PRED_STAMP = "04:42 27.10.2026"
#: what I had read when the predictions were written (the honest list, printed with them): no document of any ROW of these plans exists; the cells below were read, by code, from existing documents.
PRED_READ = ("(1) the cure candidates (9 dropped, 36 static-flat; exposure of each in the LOCAL adaptive parent document) and which farm / local documents already exist for them; (2) the S1e / S1d noop documents of NZDCHF "
             "(static: 3 sell baskets of 11 or more levels early, 7 mid; adaptive: 5 and 7) and the first changed knee of the static sell ladder; (3) the headers of the 14 saved swap-off documents (champion, cycle counts, peaks, seconds) "
             "and the T-590 / T-594 results (14 of 14 noop controls identical across cores, 56 of 71 arms identical, USDCAD early swap-off identical); (4) the plan cap05 (10 CHAMP picks, 25 RAND, the 10 stage-3 rows), the one existing "
             "re-run (NZDUSD rr_bb2b66d3, 1649 of 1649) and the first differing knee of every cap arm at the STATIC factor (weak-side ladder flat for EURCHF 37ceee85, GBPCHF 2427976c, NZDUSD 8e373e9e); (5) the memory sidecars of "
             "the farm documents and the peaks of the local documents per pair and era; (6) the parity report T614_parity.txt (triples A, B, C, E, F, G bit-identical).  NO arm document of D1, no swap-off re-run other than USDCAD early, "
             "no CHAMP re-run other than NZDUSD bb2b66d3, no static cap card and no local step-arm document was read.")
PRED = (
    (90, 0.75, "MINI (7 jobs one at a time: M1-M3 USDCAD f_a9af7bff adaptive arm / farm parent / static arm, M4 NZDCHF early static sell stop 12, M5 NZDUSD early swap off, M6-M7 the static twin of NZDUSD bb2b66d3 parent and cap arm): "
               "every job finishes; every config_patch / card config is the asked one (swap off, static, --static-mode, use_adx_gate False); the farm core equals the local core and both are 41c36b9f; M6 differs from the adaptive re-run "
               "rr_bb2b66d3 in at least 1 percent of the cycle positions (the static route fired)."),
    (91, 0.65, "D1a: all 7 farm adaptive parent controls reproduce their LOCAL f_ parent cycle for cycle (7 of 7; per row 0.94, the 14 noop controls of T-594 were 14 of 14 identical across cores)."),
    (92, 0.60, "D1a: all 7 adaptive mdp arms are identical to their same-launch farm parent (7 of 7) and every one is informative (exposure above 0 in the arm document)."),
    (93, 0.90, "D1a: at least 6 of the 7 adaptive mdp arms are identical to their same-launch farm parent."),
    (94, 0.40, "D1b: all 34 static mdp arms are identical to their static parent (34 of 34)."),
    (95, 0.85, "D1b: at least 32 of the 34 static mdp arms are identical to their static parent."),
    (96, 0.80, "D1b: at least 30 of the 34 static arms are informative (exposure above 0 in the static arm document)."),
    (97, 0.85, "D1c: the fresh static noop of NZDCHF reproduces the S1e noop document cycle for cycle in both eras (2 of 2)."),
    (98, 0.80, "D1c: the static arm with the sell stop 12 differs from the static noop in at least 1 cycle in BOTH eras (the ladder differs from knee 11 and the S1e noop documents hold 3 (early) and 7 (mid) sell baskets of 11 or more levels)."),
    (99, 0.85, "D1c: no BUY cycle differs between the arm and the noop in either era (the history documents are per_side: the sides are independent)."),
    (100, 0.75, "D1c: the earliest differing cycle (by open time) of each era is a sell basket of 11 or more levels."),
    (101, 0.60, "D1c: the piggy-bank floor of the sell-stop-12 arm is above the noop's in both eras (the larger deep lots raise the worst floating loss)."),
    (102, 0.40, "D2: all 13 swap-off re-runs are identical to the saved documents of 03.10 cycle for cycle (13 of 13)."),
    (103, 0.80, "D2: at least 11 of the 13 swap-off re-runs are identical to the saved documents."),
    (104, 0.75, "D2: the weak side without swap (the side with the smaller closed income of the era window, t508 side_facts) of every re-run equals the saved document's weak side (13 of 13; the two edge cells GBPCHF mid and GBPCAD mid keep their side)."),
    (105, 0.75, "D3a: at least 8 of the 9 new CHAMP parent re-runs equal their pool card (core 009cb538) within 1 percent of the cycle positions."),
    (106, 0.60, "D3a: all 9 new CHAMP re-runs are identical to their pool card cycle for cycle."),
    (107, 0.80, "D3a: with the re-run cards as parents the number of CHAMP cells where the cap x0.5 ARM LOSES on the primary reading is between 7 and 9 (the registered count with pool parents is 8)."),
    (108, 0.65, "D3a (only if the RAND plan runs): at least 20 of the 25 RAND parent re-runs equal their pool card within 1 percent of the cycle positions."),
    (109, 0.75, "D3a (only if the RAND plan runs): in at least 8 of the 10 leg-half cells the sign of the RAND median change of income per capital is the same with the re-run parents as with the pool parents."),
    (110, 0.80, "D3b: at least 8 of the 10 static cap arms differ from their static parent in at least 1 percent of the cycle positions (the cap bites at the static factor on at least one side of 10 of 10 CHAMP arms)."),
    (111, 0.70, "D3b: on the primary reading (piggy income per capital, T-449 band) the static ARM LOSES in at least 6 of the 10 CHAMP cells (adaptive: 8 of 10)."),
    (112, 0.75, "D3b: the NAV income of the static ARM on the judged half is below its static parent's in at least 8 of the 10 CHAMP cells (adaptive: 10 of 10)."),
    (113, 0.60, "D3b: the word of a static CHAMP cell equals the word of the same cell on the adaptive route in at least 7 of the 10 cells."),
    (114, 0.92, "D4 (only if the local job runs): the local static w16 arm of USDCAD early is bit-identical to its farm document in every HARD section."),
    (115, 0.80, "D4 (only if the local job runs): the peak memory of the local job stays under 10000 MB."),
)
PROB = dict((i, p) for i, p, _t in PRED)
PRED_TEXT = dict((i, t) for i, _p, t in PRED)
PRED_DIGEST = "89f0ab20ad5a260113cc8550c709066f"                              # md5 of prediction_text(), frozen when the text was final (a prediction is not edited after its run); the self-test recomputes it
#: per leg, D1b: P(every static arm of the leg is identical to its static parent), the number of arms per leg is in the plan (AUDCAD 5, EURCAD 4, GBPCAD 5, GBPCHF 4, NZDCHF 5, USDCAD 5, USDJPY 6)
PER_LEG_D1B = {"AUDCAD": 0.86, "EURCAD": 0.88, "GBPCAD": 0.86, "GBPCHF": 0.88, "NZDCHF": 0.86, "USDCAD": 0.86, "USDJPY": 0.84}
#: per pair, D2: P(the re-run is identical to the saved document) early | mid (USDCAD early is the document already re-run and identical)
PER_PAIR_D2 = {"USDJPY": (0.90, 0.80), "USDCAD": (None, 0.85), "NZDUSD": (0.90, 0.80), "GBPCHF": (0.85, 0.75), "EURCAD": (0.80, 0.70), "GBPCAD": (0.85, 0.55), "NZDCHF": (0.90, 0.80)}
#: per leg, D3b: P(the static ARM LOSES the primary reading in the CHAMP cell judged on half A | on half B)
PER_LEG_D3B = {"AUDCAD": (0.85, 0.55), "EURCHF": (0.75, 0.55), "EURGBP": (0.65, 0.55), "GBPCHF": (0.75, 0.70), "NZDUSD": (0.80, 0.55)}
P91_MIN, P93_MIN, P94_ALL, P95_MIN, P96_MIN = 7, 6, 34, 32, 30
P102_ALL, P103_MIN = 13, 11
P105_MIN, P107_LO, P107_HI, P108_MIN, P109_MIN = 8, 7, 9, 20, 8
P110_MIN, P111_MIN, P112_MIN, P113_MIN = 8, 6, 8, 7
DECISIONS = (
    "D1a / D1b (a row is judged against its SAME-LAUNCH farm parent; the local parent is the second column): every informative row identical -> the sentence 'the corrected drop rule dropped 9 parents that would not move' becomes MEASURED on 9 of 9 "
    "(2 + 7) and 'the static route is flat for 36 parents' on 36 of 36 (2 + 34); a row that differs (arm against farm parent) -> the rule dropped (or called flat) a parent whose arm moves: that row is a COUNTEREXAMPLE, listed by leg with its "
    "differing cycles by side and depth, the invariance sentence is withdrawn for it and for its leg until the core-digger names the mechanism; a row identical to the farm parent but different from the local parent is CORE DRIFT of the "
    "local document (named, not a counterexample); an identical row with exposure 0 is UNINFORMATIVE and is counted apart.",
    "D1c: the arm differs from the noop in the sell cycles that reach knee 11 -> the ladder arithmetic is CONFIRMED at the knee it names ('NZDCHF sell is not flat on the static route' stops being an arithmetic statement); identical although the noop "
    "document holds sell baskets of 11 or more levels -> the arithmetic is WRONG for the engine path (a raised sell stop does not change the sell ladder at knee 11) and the static-route statement about the champions is withdrawn; a differing BUY "
    "cycle -> the sides of the history document are not independent (named).  No outcome changes a live bot, a set or a champion.",
    "D2: all 13 identical -> the saved swap-off documents of 03.10 stand and the T-619.3 weak-side table stands (the DEBT is closed); 11 or 12 identical -> the differing cells are NAMED and the weak side of each is re-read on the new document: "
    "none moves -> the table stands with the cells named; one moves -> the table is restated on the new documents for that cell and the persistence count is recomputed; 10 or fewer identical -> the saved world is not the current core's: the "
    "persistence count (5 of 7 constant) is recomputed from the 14 new documents and the saved ones are labelled old.  Nothing is searched.",
    "D3a: the 9 new CHAMP re-runs within 1 percent of their pool card in 9 of 9 -> the DEBT 'parent core drift' is cured for the CHAMP parents and T-619.6 stands as registered (8 of 10 lost); a re-run beyond 1 percent -> the CHAMP cells are re-scored "
    "with the re-run card as the parent (the scorer of cap05 already prefers it) and the REGISTERED rule of predict_1026clean is applied to the new lost count L: 6 or more stands, exactly 5 is a property of the window, 4 or fewer withdraws for the legs "
    "where the arm did not lose; RAND re-runs (the reading of 4 of 5 legs) move the RAND medians the same way: a sign change in more than 2 of 10 leg-half cells rewrites the per-leg reading.  No search is designed.",
    "D3b: the LOST count Ls on the primary reading over the 10 static CHAMP cells: 6 or more -> the adaptive cap result TRANSFERS to the live (static) route and T-619.6 reads the same on both routes; exactly 5 -> a property of the window (" + BORDER + ", one tape, five legs); "
    "4 or fewer -> the adaptive result does NOT transfer: T-619.6 is restated as 'a property of the adaptive route' and the lot-cap family stays OPEN on the live route (no runs are designed by this outcome); the per-leg word (static against adaptive) is "
    "printed for every leg first, a pooled count is a reference.",
    "D4: the local job bit-identical to the farm document -> the farm path is proven for a static STEP arm on ONE pair-era unit (USDCAD early; the mid era cannot run locally, 21 to 28 GB): the DEBT 'no parity of a static arm with a local engine run' is "
    "narrowed to the mid era and the other pairs; not identical -> every static step arm of P2 is SUSPENDED until the core-digger explains the difference (the 112 units of T-619.4 / T-619.5 stay as measurements of the farm path only).",
)


def prediction_text() -> str:
    """The text the digest freezes: the written predictions, the per-leg tables, the bars and the decision rules, exactly as printed."""
    bars = json.dumps([P91_MIN, P93_MIN, P94_ALL, P95_MIN, P96_MIN, P102_ALL, P103_MIN, P105_MIN, P107_LO, P107_HI, P108_MIN, P109_MIN, P110_MIN, P111_MIN, P112_MIN, P113_MIN])
    return ("\n".join("(%d) p=%.2f %s" % (i, p, t) for i, p, t in PRED) + "\n" + json.dumps(PER_LEG_D1B, sort_keys=True) + "\n" + json.dumps(PER_PAIR_D2, sort_keys=True) + "\n"
            + json.dumps(PER_LEG_D3B, sort_keys=True) + "\n" + bars + "\n" + "\n".join(DECISIONS))


def prediction_lines() -> list:
    L = ["PREDICTIONS (90)-(115), written %s by date BEFORE any job of this package (no document of a row of these plans exists); the probabilities are beliefs (ДОГАДКА), not computations:" % PRED_STAMP,
         "  CELLS I HAD ALREADY READ: " + PRED_READ]
    for i, p, txt in PRED:
        L.append("  (%d) p=%.2f  %s" % (i, p, txt))
    L.append("PER LEG, D1b (P that every static arm of the leg is identical to its static parent): " + "; ".join("%s %.2f" % kv for kv in PER_LEG_D1B.items()))
    L.append("PER PAIR, D2 (P that the re-run is identical to the saved document, early | mid): " + "; ".join("%s %s | %s" % (s, "done" if a is None else "%.2f" % a, "%.2f" % b) for s, (a, b) in PER_PAIR_D2.items()))
    L.append("PER LEG, D3b (P that the static ARM LOSES the primary reading in the CHAMP cell judged on half A | on half B): " + "; ".join("%s %.2f | %.2f" % (s, a, b) for s, (a, b) in PER_LEG_D3B.items()))
    L.append("DECISION RULES (written with the predictions):")
    L += ["  " + d for d in DECISIONS]
    return L


def say(msg):
    print(msg)
    sys.stdout.flush()


def rel(path: str) -> str:
    """The path relative to the repository (the path itself when it lies on another drive)."""
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:
        return path


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def load_json(path: str):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(obj, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=True, indent=1, sort_keys=True)
    os.replace(tmp, path)
    return path


def num(x) -> str:
    return SD.num(x)


def pct(x, nd: int = 1) -> str:
    return "n/a" if x is None else ("%." + str(nd) + "f") % (100.0 * x)


# ============================================================================== PLAN HIST (D1 + D2): rows of the history path of t614_farm_hist

EXPECT_COUNTS = {"d1a_arm": 7, "d1a_ctl": 7, "d1b_arm": 34, "d1c_noop": 2, "d1c_arm": 2, "d2": 13}      # the registry numbers: 9 - 2 dropped, 36 - 2 static-flat, the 4 NZDCHF jobs, 14 - 1 swap-off documents


def champ_text(cat, rid) -> str:
    return "%s/%s" % (cat, str(rid)[:8])


def mdp_name(par: str) -> str:
    """'f_a9af7bff' -> 'mdp_a9af7bff': the arm name of the raised-stop arm of a parent (as the plan s1n_cure spells it)."""
    return "mdp_%s" % par.split("_", 1)[1]


def d1_row(c: dict, role: str, static: bool, champ: tuple, ref: dict = None, local_ref: str = None) -> dict:
    """The farm row of a D1 candidate `c` (t619_small_debts.cure_candidates): role 'ctl' = the parent run on the farm in this launch (adaptive for D1a, static for D1b), role 'arm' = its mdp arm (the raised stop of V.depth_raise_patch).
    Early era only (the picks of s1n_cure ran early).  `ref` says where the reference document of an arm lives: the parent row of this plan or an existing farm document."""
    sym, par = c["sym"], c["par"]
    sub = SUB_D1B if static else SUB_D1A
    kind = KIND_OF_SUB[sub]
    meta = dict(catalog=champ[0], run_id=str(champ[1])[:8], champion=champ_text(*champ), stage=STAGE_OF[kind], exposure=c.get("exposure"), parent=par)
    if role == "ctl":
        return S1.row(sym, "early", par, dict(c["ppatch"]), static, sub, kind, part=kind + "_ctl", arm_kind="par", **meta)
    patch = dict(c["ppatch"])
    patch.update(c["dep"])
    return S1.row(sym, "early", mdp_name(par), patch, static, sub, kind, part=kind + "_arm", arm_kind="mdp", scaled=dict(c["dep"]), notes=list(c.get("notes") or []), ref=ref, local_ref=local_ref, **meta)


def plan_d1(cands: dict, a1_done: set, a2_done: set, champ_of, served_of, problems, local_ref_of=None) -> tuple:
    """(rows, notes, info) of D1a and D1b: the complement of plan s1n_cure.
    D1a = the dropped candidates not in a1_done: their farm adaptive parent (stage 1) and the adaptive mdp arm.  D1b = the static-flat candidates not in a2_done: the static mdp arm (stage 3), and a farm static parent row only for a parent
    whose reference would be a LOCAL document (served_of(c) = 'farm:s19' / 'farm:s1n' / 'local' / None)."""
    rows, notes = [], []
    drop = [c for c in cands["drop"] if (c["sym"], c["par"]) not in a1_done]
    flat = [c for c in cands["flat"] if (c["sym"], c["par"]) not in a2_done]
    for c in drop:
        champ = champ_of(c["sym"])
        rows.append(d1_row(c, "ctl", False, champ))
        rows.append(d1_row(c, "arm", False, champ, ref={"sub": SUB_D1A, "arm": c["par"]}, local_ref=(local_ref_of(c) if local_ref_of else None)))
        bad = problems(c["sym"], dict(c["base"], **rows[-1]["config_patch"]))
        if bad:
            raise SystemExit("[T-619] %s %s: the adaptive mdp config is invalid for the engine: %s" % (c["sym"], c["par"], "; ".join(bad)[:300]))
        notes.append("D1a %s %s: dropped by the corrected rule, exposure %s baskets deeper than the raised stop in the LOCAL adaptive parent; %s" % (c["sym"], c["par"], c.get("exposure"), "; ".join(c.get("notes") or []) or "both stops raised"))
    n_own = 0
    for c in flat:
        champ = champ_of(c["sym"])
        src = served_of(c)
        if src in ("farm:s19", "farm:s1n"):
            ref = {"sub": src.split(":")[1], "arm": c["par"]}
        else:
            ref = {"sub": SUB_D1B, "arm": c["par"]}
            rows.append(d1_row(c, "ctl", True, champ))
            n_own += 1
        rows.append(d1_row(c, "arm", True, champ, ref=ref, local_ref=(local_ref_of(c) if local_ref_of else None)))
        bad = problems(c["sym"], dict(c["base"], **rows[-1]["config_patch"], use_adx_gate=False))
        if bad:
            raise SystemExit("[T-619] %s %s: the static mdp config is invalid for the engine: %s" % (c["sym"], c["par"], "; ".join(bad)[:300]))
        notes.append("D1b %s %s: static-flat by the old rule, exposure %s (adaptive proxy); static parent from %s; %s" % (c["sym"], c["par"], c.get("exposure"), src or "NOWHERE (own farm row)", "; ".join(c.get("notes") or []) or "both stops raised"))
    info = {"n_dropped_rest": len(drop), "n_flat_rest": len(flat), "own_static_parents": n_own, "served": dict(collections.Counter((served_of(c) or "none") for c in flat)),
            "by_leg_d1b": dict(sorted(collections.Counter(c["sym"] for c in flat).items())), "by_leg_d1a": dict(sorted(collections.Counter(c["sym"] for c in drop).items()))}
    return rows, notes, info


def plan_d1c(sym: str, cfg: dict, champ: tuple, noop_patch: dict, field_value: int, problems) -> tuple:
    """(rows, notes): the static champion (arm noop, the no-op patch of t514 = the S1e noop) and the static champion with the sell stop raised, both eras, sub SUB_D1C.  The control of the arm is the noop of this plan; the S1e noop document of the
    pair is the second, older reference (same route, same core family)."""
    arm_patch = {D1C_PATCH_FIELD: int(field_value)}
    bad = problems(sym, dict(cfg, **arm_patch, use_adx_gate=False))
    if bad:
        raise SystemExit("[T-619] %s: the config with the sell stop %s is invalid for the engine: %s" % (sym, field_value, "; ".join(bad)[:300]))
    rows, notes = [], []
    meta = dict(catalog=champ[0], run_id=str(champ[1])[:8], champion=champ_text(*champ), stage=STAGE_OF["d1c"])
    for era in ERAS:
        rows.append(S1.row(sym, era, "noop", dict(noop_patch), True, SUB_D1C, "d1c", part="d1c_noop", arm_kind="noop", **meta))
        rows.append(S1.row(sym, era, "sell%d" % int(field_value), arm_patch, True, SUB_D1C, "d1c", part="d1c_arm", arm_kind="sell", first_knee={"sell": D1C_KNEE}, control={"sub": SUB_D1C, "arm": "noop"},
                           s1e_ref={"sub": "s1e", "arm": "noop"}, **meta))
    notes.append("D1c %s: the static champion with %s %s -> %s (first changed knee of the static sell ladder: %d); both eras" % (sym, D1C_PATCH_FIELD, cfg.get(D1C_PATCH_FIELD), field_value, D1C_KNEE))
    return rows, notes


def d2_row(sym: str, era: str, doc: dict, path: str, champ: tuple) -> dict:
    """The farm row that reproduces a saved SWAP-OFF document of T-532: the document's own champion card, no patch, per-side driver, swap 'off' (as t619_small_debts.c_parity_row, in a sub of its own)."""
    arm = doc.get("arm") or ""
    return S1.row(sym, era, "" if arm == "control" else arm, doc.get("config_patch") or {}, bool(doc.get("static")), SUB_D2, "d2", interleaved=doc.get("driver") == "interleaved", swap=doc.get("swap") or "off",
                  catalog=champ[0], run_id=str(champ[1])[:8], deposit=doc.get("deposit") or T14.HIST_DEPOSIT, part="d2", stage=STAGE_OF["d2"], champion=champ_text(*champ), old=rel(path),
                  old_cycles=len(SD.cycles_of(doc)), old_ticks=doc.get("ticks"), old_seconds=doc.get("seconds"))


def plan_d2(swap0_of, skip=D2_SKIP, legs=SD.C_LEGS) -> tuple:
    """(rows, notes): one row per saved swap-off document (7 pairs x early / mid) except the cells in `skip`; swap0_of(sym, era) -> (doc, path, champion (catalog, run id)).  A document that is not swap off is refused."""
    rows, notes = [], []
    for sym in legs:
        for era in ERAS:
            if (sym, era) in skip:
                notes.append("D2 %s %s: SKIPPED - already re-run on the farm and identical (t619 p1_result_1026, 845 cycles)" % (sym, era))
                continue
            doc, path, champ = swap0_of(sym, era)
            if doc is None:
                raise SystemExit("[T-619] the saved swap-off document %s %s cannot be read" % (sym, era))
            if (doc.get("swap") or "") != "off":
                raise SystemExit("[T-619] %s is not a swap-off document (swap %r)" % (path, doc.get("swap")))
            rows.append(d2_row(sym, era, doc, path, champ))
    return rows, notes


def build_hist(env) -> tuple:
    """(rows, notes, info) of plan hist from the files on disk: D1a, D1b (the complement of s1n_cure), D1c (NZDCHF), D2 (13 swap-off re-runs)."""
    cands = env.candidates()
    a1_done, a2_done = env.done_picks()
    rows1, notes1, info1 = plan_d1(cands, a1_done, a2_done, env.champion_ref, env.served_static, env.problems, env.local_parent_path)
    chg = env.static_changes(D1C_SYM)
    if not chg or "sell" not in chg["sides"] or chg["sides"]["sell"] != D1C_KNEE or D1C_PATCH_FIELD not in chg["dep"]:
        raise SystemExit("[T-619] the static ladder of %s does not change at the sell side from knee %d under the raised stop (%s): the premise of D1c is gone" % (D1C_SYM, D1C_KNEE, chg))
    rows3, notes3 = plan_d1c(D1C_SYM, env.base(D1C_SYM), env.champion_ref(D1C_SYM), env.noop_patch(D1C_SYM), chg["dep"][D1C_PATCH_FIELD], env.problems)
    rows4, notes4 = plan_d2(env.swap0_of)
    rows = rows1 + rows3 + rows4
    rows.sort(key=lambda r: (r["stage"], r["era"] != "early", r["sym"], r["part"], r["arm"]))
    info = dict(info1, d1c_value=chg["dep"][D1C_PATCH_FIELD], counts=part_counts(rows))
    return rows, notes1 + notes3 + notes4, info


def part_counts(rows: list) -> dict:
    return dict(sorted(collections.Counter(r.get("part") for r in rows).items()))


def plan_summary(rows: list) -> str:
    by = collections.Counter((r.get("stage"), r.get("part"), r.get("era")) for r in rows)
    return ", ".join("stage %s %s %s %d" % (s, p, e, n) for (s, p, e), n in sorted(by.items(), key=str)) + " = %d jobs" % len(rows)


def jobs_of(rows: list) -> list:
    """The farm jobs of the rows of plan hist: every row names its OWN card (catalog, run id), deposit, route flags and swap switch."""
    jobs = []
    for r in rows:
        d0, d1 = T14.era_window(r["era"])
        jobs.append(T14.make_job(r["sym"], d0, d1, arm=r["arm"], config_patch=r["config_patch"], static=bool(r.get("static")), interleaved=bool(r.get("interleaved")), swap=r.get("swap", "on"), sub=r["sub"],
                                 catalog=r["catalog"], run_id=r["run_id"], est_mb=r.get("est_mb") or T14.default_est_mb(d0, d1), deposit=r.get("deposit") or T14.HIST_DEPOSIT))
    return jobs


def farm_doc(r: dict) -> str:
    """The path of the farm document a row writes."""
    return S1.farm_path(r)


# ---------------------------------------------------------------------------------------------- the lint of plan hist (no ssh, no engine)

def lint_hist(rows: list, env, complete: bool = True) -> dict:
    """The lint of plan hist with nothing sent anywhere.  Row shape; per part the arm / patch pairing recomputed from the champion card and the parent's draw patch (the mdp formula of V.depth_raise_patch), the drop rule (D1a rows must be parents
    the CORRECTED rule drops, D1b rows parents the OLD rule calls static-flat), the references (a farm parent row of the plan or an existing farm document that answers the parent), the complement (no parent of the earlier plan), the
    NZDCHF rows (the no-op patch of the champion, a RAISED sell stop, the first changed knee), the D2 rows (the saved document exists, swap off, the champion of today), the counts against the registry numbers, and t613_stage1.check_plan
    (validate(), one key per job, the champion of today, the tapes in the manifest).  {'n', 'problems', 'warnings', 'to_run', 'keys', 'by', 'jobs'}."""
    bad, warn = [], []
    bases, draws = {}, {}
    names = set((r.get("sym"), r.get("sub"), r.get("arm")) for r in rows)
    a1_done, a2_done = env.done_picks()
    for i, r in enumerate(rows):
        miss = [k for k in HIST_REQUIRED if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        part, sym = r["part"], r["sym"]
        tag = "%s %s %s %s" % (part, sym, r["era"], r["arm"])
        kind = {"d1a_ctl": "d1a", "d1a_arm": "d1a", "d1b_ctl": "d1b", "d1b_arm": "d1b", "d1c_noop": "d1c", "d1c_arm": "d1c", "d2": "d2"}.get(part)
        if kind is None or r["kind"] != kind or r["sub"] != {"d1a": SUB_D1A, "d1b": SUB_D1B, "d1c": SUB_D1C, "d2": SUB_D2}[kind] or r["stage"] != STAGE_OF[kind]:
            bad.append("%s: part, kind, sub and stage disagree" % tag)
            continue
        if sym not in bases:
            bases[sym] = env.base(sym)
        base = bases[sym]
        if kind in ("d1a", "d1b"):
            static = kind == "d1b"
            if r["era"] != "early" or bool(r["static"]) != static or r["interleaved"]:
                bad.append("%s: a D1 row is early, per-side, static exactly for D1b" % tag)
            par = r.get("parent")
            if sym not in draws:
                draws[sym] = env.fresh_of(sym)["patch"]
            if par not in draws[sym]:
                bad.append("%s: parent %s is not in the seed-1004 draw of the pair" % (tag, par))
                continue
            ppatch = dict(draws[sym][par])
            cfg = dict(base)
            cfg.update(ppatch)
            if r["arm_kind"] == "par":
                if r["arm"] != par or r["config_patch"] != ppatch or r.get("scaled"):
                    bad.append("%s: a parent row carries the parent's draw patch under the parent's name and nothing else" % tag)
                continue
            want = V.depth_raise_patch(cfg)[0]
            if r["arm"] != mdp_name(par):
                bad.append("%s: the name is not mdp_<hex of the parent>" % tag)
            if r.get("scaled") != want or dict(ppatch, **want) != r["config_patch"]:
                bad.append("%s: scaled %s / patch differ from the mdp formula %s over the parent's draw patch" % (tag, r.get("scaled"), want))
            cfg0, cfg1 = D.arm_cfgs(base, ppatch, r.get("scaled") or {})
            if kind == "d1a" and not D.same_everywhere(cfg0, cfg1):
                bad.append("%s: the corrected rule KEEPS this arm (the ladder differs at a factor of the envelope): it is not a dropped parent" % tag)
            if kind == "d1b" and not D.static_same(cfg0, cfg1):
                bad.append("%s: the ladder at the static factor CHANGES: it is not a static-flat parent" % tag)
            if (sym, par) in (a1_done if kind == "d1a" else a2_done):
                bad.append("%s: this parent is already in the rows of the plan s1n_cure: the plan is the COMPLEMENT" % tag)
            ref = r.get("ref") or {}
            if kind == "d1a":
                if (sym, ref.get("sub"), ref.get("arm")) not in names or ref.get("sub") != SUB_D1A:
                    bad.append("%s: the farm adaptive parent row is not in the plan" % tag)
            elif ref.get("sub") == SUB_D1B:
                if (sym, SUB_D1B, par) not in names:
                    bad.append("%s: the static parent row named as the reference is not in the plan" % tag)
            elif ref.get("sub") in ("s19", "s1n"):
                d0, d1 = T14.era_window("early")
                if not env.exists(T14.farm_doc_path(ref["sub"], sym, par, d0, d1)):
                    bad.append("%s: the reference document of the sub %s is not on disk" % (tag, ref["sub"]))
            else:
                bad.append("%s: no reference named" % tag)
            if kind == "d1a" and not env.exists(S1.local_ref_path(sym, "early", par, "pool")):
                warn.append("%s: the local f_ parent document is missing (second column of the table)" % tag)
        elif kind == "d1c":
            if sym != D1C_SYM or not r["static"] or r["interleaved"]:
                bad.append("%s: a D1c row is the static per-side champion of %s" % (tag, D1C_SYM))
            if r["part"] == "d1c_noop":
                if r["arm"] != "noop" or r["config_patch"] != env.noop_patch(sym):
                    bad.append("%s: the noop row is named noop and carries the no-op patch of the champion" % tag)
            else:
                f, v = D1C_PATCH_FIELD, r["config_patch"].get(D1C_PATCH_FIELD)
                if set(r["config_patch"]) != {f} or v is None or int(v) <= int(base.get(f) or 0):
                    bad.append("%s: the arm raises %s above the champion's %s and touches nothing else (patch %s)" % (tag, f, base.get(f), r["config_patch"]))
                if r.get("first_knee") != {"sell": D1C_KNEE}:
                    bad.append("%s: the first changed knee is %s, not sell %d" % (tag, r.get("first_knee"), D1C_KNEE))
                chg = env.static_changes(sym)
                if not chg or chg["sides"].get("sell") != D1C_KNEE or chg["dep"].get(f) != v:
                    bad.append("%s: the lot ladder at the static factor does not first change at sell knee %d under %s = %s" % (tag, D1C_KNEE, f, v))
                if r.get("control") != {"sub": SUB_D1C, "arm": "noop"} or (sym, SUB_D1C, "noop") not in names:
                    bad.append("%s: the control is not the noop row of this plan" % tag)
        else:
            if r["arm"] != "" or r["config_patch"] != {} or r["static"] or r["interleaved"] or r.get("swap") != "off" or r["era"] not in ERAS:
                bad.append("%s: a D2 row is the champion's own card, no patch, no arm, per-side, swap off" % tag)
            if (sym, r["era"]) in D2_SKIP:
                bad.append("%s: this cell is already re-run and identical, not a row of the plan" % tag)
            if not r.get("old") or not env.exists(os.path.join(ROOT, r["old"])):
                bad.append("%s: the saved swap-off document %s is gone" % (tag, r.get("old")))
            if r.get("old_ticks") is None:
                bad.append("%s: no tick count of the saved document is recorded" % tag)
    if complete:
        got = part_counts(rows)
        for k, want in EXPECT_COUNTS.items():
            if got.get(k, 0) != want:
                bad.append("the plan holds %d rows of %s, the registry numbers say %d" % (got.get(k, 0), k, want))
    with SD.widened(subs=HIST_SUBS, pairs=SD.C_LEGS):
        rep = S1.check_plan(rows, base_of=env.base, make_jobs=jobs_of, files_of=env.files_of, manifest=env.manifest(), written=env.written, problems=env.problems, exists=env.exists, champion_now=env.champion_ref)
    bad += list(rep["problems"])
    warn += list(rep["warnings"])
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": rep["to_run"], "keys": rep["keys"], "by": rep["by"], "jobs": rep["jobs"]}


# ---------------------------------------------------------------------------------------------- cost: jobs, worker-hours, wall hours, fleet by memory

def fleet_by_memory(price_mb: float, farm_gb: float = FARM_GB, cap: int = SLOT_CAP) -> int:
    """Workers that fit the farm: (memory - the system's reserve) / the price of one job, at most `cap`."""
    return W.fleet_size(farm_gb * 1024.0, price_mb, reserve_mb=RESERVE_GB * 1024.0, cap=cap)


def hist_cost(rows: list, seconds_fn, farm_gb: float = FARM_GB) -> list:
    """Per (stage, era) group: jobs, worker-seconds (the measured seconds of a farm document of the pair and era and route; DEFAULT_S when none), the fleet by memory capped at 10 early / 5 mid, and the wall time = the larger of
    the worker-seconds over the fleet and the start rate (one job per 45 s) plus the mean job."""
    groups = {}
    for r in rows:
        groups.setdefault((r["stage"], r["era"]), []).append(r)
    out = []
    for (stage, era), rs in sorted(groups.items(), key=lambda kv: (kv[0][0], ERAS.index(kv[0][1]))):
        d0, d1 = T14.era_window(era)
        secs = [float(seconds_fn(r["sym"], era, bool(r.get("static"))) or DEFAULT_S[era]) for r in rs]
        price = T14.default_est_mb(d0, d1)
        fleet = max(1, min(FLEET_CAP[era], fleet_by_memory(price, farm_gb, cap=FLEET_CAP[era])))
        wall = max(sum(secs) / fleet, (len(rs) - 1) * START_S + sum(secs) / len(secs))
        out.append({"stage": stage, "era": era, "jobs": len(rs), "worker_s": sum(secs), "wall_s": wall, "fleet": fleet, "longest_s": max(secs), "price_mb": price})
    return out


def cap_cost(rows: list, stage_of=lambda r: r.get("stage", 1), price_fn=lambda sym: 12500.0, farm_gb: float = FARM_GB) -> list:
    """Per stage of a cap-format plan: legs are dispatched one after the other (the job server), the wall time of a leg is the larger of its longest job and its worker-seconds over its fleet (as t619_clean_pairs.cap_cost)."""
    out = []
    for stage in sorted({stage_of(r) for r in rows}):
        legs = {}
        for r in rows:
            if stage_of(r) == stage:
                legs.setdefault(r["sym"], []).append(r)
        jobs = worker_s = wall = longest = 0
        fleets, prices = [], []
        for sym, rs in sorted(legs.items()):
            price = float(price_fn(sym))
            fleet = max(1, fleet_by_memory(price, farm_gb))
            secs = [float(r.get("est_s") or 0.0) for r in rs]
            jobs += len(rs)
            worker_s += sum(secs)
            longest = max(longest, max(secs))
            wall += max(max(secs), sum(secs) / fleet)
            fleets.append(fleet)
            prices.append(price)
        out.append({"stage": stage, "jobs": jobs, "worker_s": worker_s, "wall_s": wall, "fleet": min(fleets), "longest_s": longest, "price_mb": max(prices)})
    return out


def cost_lines(hist: list, d3: dict) -> list:
    """The cost tables: jobs, worker-hours, wall hours and the fleet by memory, per stage and era, with the totals."""
    L = ["COST (estimates from measured run seconds of the sidecars; the farm streams run ONE AT A TIME because memory is the ceiling; 188 GB less the 20 GB system reserve; one history start per %.0f s):" % START_S]
    if hist:
        L.append("  plan hist, the history path of t614_farm_hist (early fleet <= %d, mid fleet <= %d):" % (S1.EARLY_FLEET, S1.MID_FLEET))
        L.append("    %-7s %-5s %5s %12s %10s %6s %10s %9s  %s" % ("stage", "era", "jobs", "worker-hours", "wall hours", "fleet", "longest s", "price MB", "what"))
        for c in hist:
            L.append("    %-7d %-5s %5d %12.2f %10.2f %6d %10.0f %9.0f  %s" % (c["stage"], c["era"], c["jobs"], c["worker_s"] / 3600.0, c["wall_s"] / 3600.0, c["fleet"], c["longest_s"], c["price_mb"], STAGE_NAME.get(c["stage"], "")))
        L.append("    total   %-5s %5d %12.2f %10.2f" % ("", sum(c["jobs"] for c in hist), sum(c["worker_s"] for c in hist) / 3600.0, sum(c["wall_s"] for c in hist) / 3600.0))
    for name, tab in sorted(d3.items()):
        if not tab:
            continue
        L.append("  plan %s, the job server of farm_pool (dispatch_configs, one leg at a time, price = max(12500 MB, tick estimate) per worker, at most %d workers):" % (name, SLOT_CAP))
        L.append("    %-7s %5s %12s %10s %6s %10s %9s" % ("stage", "jobs", "worker-hours", "wall hours", "fleet", "longest s", "price MB"))
        for c in tab:
            L.append("    %-7d %5d %12.2f %10.2f %6d %10.0f %9.0f" % (c["stage"], c["jobs"], c["worker_s"] / 3600.0, c["wall_s"] / 3600.0, c["fleet"], c["longest_s"], c["price_mb"]))
        L.append("    total   %5d %12.2f %10.2f" % (sum(c["jobs"] for c in tab), sum(c["worker_s"] for c in tab) / 3600.0, sum(c["wall_s"] for c in tab) / 3600.0))
    return L


def where_lines() -> list:
    return ["WHERE IT RUNS: every ENGINE job runs on the farm - the history documents through the t614 scheduler (early era peaks 8 to 13 GB, mid era 12 to 28 GB, priced 14964 / 27369 MB), the cap cards through the job server of farm_pool.",
            "  Nothing of the engine runs locally except the ONE optional D4 job (USDCAD early, peak 9.3 to 9.5 GB locally) behind scripts/heavy_gate.py; the farm streams are ONE AT A TIME (memory, 188 GB, is the ceiling): the chain runs",
            "  mini-run, then stage after stage.  LOCAL: the plans, the lints, the dry runs and the scorers (documents are read through the unit cache, cards through cardfile)."]


# ============================================================================== PLANS D3a / D3b: cap-format plans (the job server of farm_pool)

def static_catalog_of(pool_catalog: str) -> str:
    """run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30 -> run_catalog/T619_CAP05S_SELL_AUDCAD_PAD0p30: a NEW catalog for the static twins, never the pool's and never the adaptive arms' (a card key answered 'match' would compute nothing)."""
    base = os.path.basename(pool_catalog.rstrip("/\\"))
    if not base.startswith("T274_POOL_"):
        raise ValueError("%r is not a pool catalog" % pool_catalog)
    return os.path.join(os.path.dirname(pool_catalog), SUB_CAP_S + base[len("T274_POOL_"):])


def static_knees(cfg0: dict, cfg1: dict) -> dict:
    """{side: first knee (1-based) whose lot differs between two configs at the config's OWN (static) factor, or None}: the lot ladder by the engine's own formula (t363 ladder through t613_stage1.ladder_lots)."""
    out = {}
    for side in SIDES:
        a, b = S1.ladder_lots(cfg0, side), S1.ladder_lots(cfg1, side)
        out[side] = next((i + 1 for i in range(min(len(a), len(b))) if a[i] != b[i]), None)
    return out


def d3a_rows(cap_plan: dict, tier: str) -> list:
    """The plan rows of D3a for a tier: every arm row of the cap05 plan (stages 1 and 2, unchanged: the lint of t619_clean_pairs checks the whole selection) and the parent RE-RUN rows (stage 3, tier 'rerun', no patch) of the parents
    of that tier: 'champ' = the 10 CHAMP picks (the stage-3 rows of the cap05 plan), 'rand' = the 25 RAND parents (synthesised from their arm rows: the same card, patch empty)."""
    rows = [dict(r) for r in cap_plan["rows"] if r["tier"] != "rerun"]
    if tier == "champ":
        rows += [dict(r) for r in cap_plan["rows"] if r["tier"] == "rerun"]
    else:
        for r in cap_plan["rows"]:
            if r["tier"] == "rand":
                rows.append(dict(r, tier="rerun", dirs=[], arm=CP.arm_key(r["parent"], "rr"), patch={}, parent_values={}, stage=3, bite=0.0, knee=None))
    rows.sort(key=lambda r: (r["stage"], r["sym"], r["parent"]))
    return rows


def plan_d3a(cap_plan: dict, tier: str) -> dict:
    """The cap-format plan of the parent re-runs of one tier (launch with --stage 3; the arms already have their cards and are skipped by key)."""
    plan = dict((k, v) for k, v in cap_plan.items() if k != "rows")
    plan.update({"name": "cap05", "rows": d3a_rows(cap_plan, tier), "built": cap_plan.get("built"), "d3a_tier": tier, "from": "logs/t619/clean_pairs/plan_cap05.json"})
    return plan


def d3b_rows(cap_plan: dict, parent_cfg_of, tiers=("champ",)) -> list:
    """The static twins: for every parent of the given tiers a static PARENT row (patch use_adx_gate False; stage 1 for CHAMP, 2 for RAND) and a static ARM row (the cap patch of the cap05 row plus use_adx_gate False), both with the
    flag --static-mode of the plan header.  Each row records the first knee at which the lot ladder of the arm differs from the parent's at the STATIC factor, per side (None = flat on that side)."""
    rows = []
    for r in cap_plan["rows"]:
        if r["tier"] == "rerun" or r["tier"] not in tiers:
            continue
        cfg = parent_cfg_of(r["sym"], r["side"], r["parent"])
        cat = rel(static_catalog_of(os.path.join(ROOT, r["pool_catalog"])))
        stage = 1 if r["tier"] == "champ" else 2
        base = dict((k, r[k]) for k in ("plan", "kind", "era", "sym", "side", "parent", "pool_catalog", "est_s", "est_mb", "tier", "dirs"))
        base.update(catalog=cat, plan="cap05s", route="static", stage=stage)
        arm_patch = dict(r["patch"], use_adx_gate=False)
        knees = static_knees(cfg, dict(cfg, **r["patch"]))
        rows.append(dict(base, role="sparent", arm=CP.arm_key(r["parent"], PARENT_KEY), patch={"use_adx_gate": False}, parent_values={}, static_knee={}, bite=0.0, knee=None))
        rows.append(dict(base, role="sarm", arm=CP.arm_key(r["parent"], ARM_KEY), patch=arm_patch, parent_values=dict(r["parent_values"]), static_knee=knees, bite=r.get("bite"), knee=r.get("knee")))
    rows.sort(key=lambda r: (r["stage"], r["sym"], r["parent"], r["role"] != "sparent"))
    return rows


def plan_d3b(cap_plan: dict, parent_cfg_of, flags: list, tiers=("champ", "rand")) -> dict:
    """The cap-format plan of the static twin of cap05: header (window, dose, STATIC flags, expected core), the legs record of the cap05 plan (picks, pre-check) and the rows."""
    plan = dict((k, v) for k, v in cap_plan.items() if k not in ("rows", "flags"))
    plan.update({"name": "cap05s", "flags": list(flags), "rows": d3b_rows(cap_plan, parent_cfg_of, tiers), "from": "logs/t619/clean_pairs/plan_cap05.json", "static_flag": STATIC_FLAG})
    return plan


def d3_counts(plan: dict) -> str:
    c = collections.Counter((r["stage"], r["tier"], r.get("role") or "-") for r in plan["rows"])
    return ", ".join("stage %d %s %s %d" % (s, t, ro, n) for (s, t, ro), n in sorted(c.items())) + " = %d jobs" % len(plan["rows"])


def cap_header_problems(plan: dict, cap_plan: dict, name: str, flags: list) -> list:
    bad = []
    if plan.get("schema") != cap_plan.get("schema") or plan.get("name") != name:
        bad.append("not a %s plan (schema %s, name %s)" % (name, plan.get("schema"), plan.get("name")))
    if plan.get("window") != cap_plan.get("window"):
        bad.append("the plan window %s is not the cap05 plan's %s" % (plan.get("window"), cap_plan.get("window")))
    if plan.get("k") != CP.CAP_K:
        bad.append("the plan dose %s is not %s" % (plan.get("k"), CP.CAP_K))
    if plan.get("flags") != list(flags):
        bad.append("the plan flags differ from the flags of today (%s)" % " ".join(flags))
    if plan.get("legs") != cap_plan.get("legs"):
        bad.append("the legs record (picks, pre-check) differs from the cap05 plan's: rebuild the plan")
    if plan.get("core_expected") != EXPECT_CORE:
        bad.append("the plan expects core %s, this script expects %s" % (plan.get("core_expected"), EXPECT_CORE))
    return bad


def lint_d3a(plan: dict, env, cap_plan: dict, tier: str) -> dict:
    """t619_clean_pairs.lint_cap on the plan (every arm row against its parent card, the selection recomputed from the pool) plus: the rows are those of cap_plan, the re-run rows are exactly the parents of the tier, each has the empty patch
    and the parent's own est, and a re-run card that exists is counted."""
    rep = CP.lint_cap(plan, env.cp)
    bad, notes = list(rep["problems"]), list(rep["notes"])
    if plan.get("core_expected") != EXPECT_CORE:
        bad.append("the plan expects core %s, this script expects %s" % (plan.get("core_expected"), EXPECT_CORE))
    arms = [r for r in plan.get("rows") or [] if r["tier"] != "rerun"]
    want_arms = [r for r in cap_plan["rows"] if r["tier"] != "rerun"]
    if canon(sorted(arms, key=lambda r: r["arm"])) != canon(sorted(want_arms, key=lambda r: r["arm"])):
        bad.append("the arm rows of the plan differ from the cap05 plan's")
    rer = sorted((r["sym"], r["parent"]) for r in plan.get("rows") or [] if r["tier"] == "rerun")
    want = sorted((r["sym"], r["parent"]) for r in cap_plan["rows"] if r["tier"] == tier)
    if rer != want:
        bad.append("the re-run parents (%d) are not the %s parents of the cap05 plan (%d)" % (len(rer), tier.upper(), len(want)))
    for r in plan.get("rows") or []:
        if r["tier"] == "rerun" and (r["patch"] != {} or r["stage"] != 3):
            bad.append("%s %s: a re-run row has no patch and sits in stage 3" % (r["sym"], r["arm"]))
    have = sum(1 for r in plan.get("rows") or [] if r["tier"] == "rerun" and env.cp.arm_card(r["catalog"], r["arm"]) is not None)
    notes.append("re-run cards already present: %d of %d" % (have, len(rer)))
    return {"problems": bad, "notes": notes, "n": len(plan.get("rows") or []), "have": have, "total": len(rer)}


def lint_d3b(plan: dict, env, cap_plan: dict) -> dict:
    """The lint of the static twin plan: header (name, window, dose, STATIC flags = today's realmoney flags + --static-mode, legs record), then per row: the catalog is the NEW static catalog, the card key is sp_<hex> / sc_<hex>, the parent card
    exists in the pool and carries use_adx_gate / use_probe the static mode can drop (use_probe False), the patch is exactly {use_adx_gate: False} (parent) or the cap05 cap patch + {use_adx_gate: False} (arm), validate() passes, the input
    fingerprint of the planned config can be computed, the first static knee is the ladder's, the pair parent + arm exists for every parent, and the parents are those of the cap05 plan."""
    bad, notes = [], []
    flags = env.static_flags()
    bad += cap_header_problems(plan, cap_plan, "cap05s", flags)
    if plan.get("static_flag") != STATIC_FLAG or STATIC_FLAG not in flags:
        bad.append("the static flag %s is not in the flags of the plan" % STATIC_FLAG)
    seen = set()
    by_parent = collections.defaultdict(list)
    for r in plan.get("rows") or []:
        miss = [k for k in ("sym", "side", "tier", "role", "parent", "arm", "patch", "catalog", "pool_catalog", "stage", "dirs", "static_knee") if k not in r]
        if miss:
            bad.append("row %s lacks %s" % (r.get("arm"), ",".join(miss)))
            continue
        tag = "%s %s" % (r["sym"], r["arm"])
        if r["sym"] not in CP.SIDE_OF or r["side"] != CP.SIDE_OF[r["sym"]] or r["tier"] not in ("champ", "rand") or r["role"] not in ("sparent", "sarm") or r["stage"] != (1 if r["tier"] == "champ" else 2):
            bad.append("%s: leg, side, tier, role or stage outside the design" % tag)
            continue
        key = (r["catalog"], r["arm"])
        if key in seen:
            bad.append("%s: duplicate card key in %s" % (tag, r["catalog"]))
        seen.add(key)
        want_cat = rel(static_catalog_of(env.cp.pool_catalog(r["sym"])))
        if r["catalog"] != want_cat or r["catalog"] == r["pool_catalog"] or r["pool_catalog"] != rel(env.cp.pool_catalog(r["sym"])):
            bad.append("%s: the catalog %s is not the static catalog %s of this pool" % (tag, r["catalog"], want_cat))
        want_key = CP.arm_key(r["parent"], PARENT_KEY if r["role"] == "sparent" else ARM_KEY)
        if r["arm"] != want_key:
            bad.append("%s: the card key is not %s" % (tag, want_key))
        card = env.cp.parent_card(r["sym"], r["side"], r["parent"])
        if card is None or not card.get("config"):
            bad.append("%s: the parent card %s is missing or carries no config" % (tag, r["parent"]))
            continue
        cfg = CP.config_of(card)
        if cfg.get("use_probe"):
            bad.append("%s: the parent config has use_probe True: --static-mode refuses it" % tag)
        if list(card.get("worker_flags") or []) + [STATIC_FLAG] != flags:
            bad.append("%s: the parent's worker flags + %s differ from the plan's flags" % (tag, STATIC_FLAG))
        cap = CP.cap_patch(cfg, plan.get("k", CP.CAP_K))
        want_patch = {"use_adx_gate": False} if r["role"] == "sparent" else dict(cap, use_adx_gate=False)
        if r["patch"] != want_patch:
            bad.append("%s: the patch %s is not %s" % (tag, json.dumps(r["patch"], sort_keys=True), json.dumps(want_patch, sort_keys=True)))
        if r["role"] == "sarm":
            if not cap:
                bad.append("%s: the cap patch is empty, the arm is its parent" % tag)
            kn = static_knees(cfg, dict(cfg, **cap))
            if r["static_knee"] != kn:
                bad.append("%s: the first static knees %s are not the ladder's %s" % (tag, r["static_knee"], kn))
            if all(v is None for v in kn.values()):
                notes.append("%s: the lot ladder of the arm equals its parent's at the static factor on both sides (the arm cannot differ; the run stays in the plan)" % tag)
        for p in env.problems(r["sym"], dict(cfg, **r["patch"])):
            bad.append("%s: validate(): %s" % (tag, str(p)[:160]))
        try:
            fp = env.cp.fp_fn(r["sym"], dict(cfg, **r["patch"]), flags)
        except Exception as e:                                   # noqa: BLE001 - a lint reports
            fp = None
            bad.append("%s: the fingerprint of the job cannot be computed: %s" % (tag, str(e)[:100]))
        if fp is not None and not isinstance(fp, str):
            bad.append("%s: the fingerprint is not a string" % tag)
        by_parent[(r["sym"], r["parent"], r["tier"])].append(r["role"])
    for k, roles in sorted(by_parent.items()):
        if sorted(roles) != ["sarm", "sparent"]:
            bad.append("%s %s: the parent %s needs exactly one static parent row and one static arm row (%s)" % (k[0], k[2], k[1], roles))
    got = sorted((s, p, t) for (s, p, t) in by_parent)
    want = sorted((r["sym"], r["parent"], r["tier"]) for r in cap_plan["rows"] if r["tier"] in ("champ", "rand"))
    if got != want:
        bad.append("the parents of the plan (%d) are not the parents of the cap05 plan (%d)" % (len(got), len(want)))
    return {"problems": bad, "notes": notes, "n": len(plan.get("rows") or [])}


# ============================================================================== the outside world (every touch of a file, the farm or an engine is a field of Env: the self-test replaces them)

def real_base_of(sym: str) -> dict:
    import t514_lever_tournament as K
    return K.champion_card_config(sym)


def real_champion_ref(sym: str) -> tuple:
    import t485_reserve as R
    cat, rid = R.champion_ref(sym)
    return cat, str(rid)[:8]


def real_noop_patch(base: dict) -> dict:
    import t514_lever_tournament as K
    return K.patch_for("noop", base, None)


def real_meta(path: str):
    try:
        return load_json(path + ".meta.json")
    except (OSError, ValueError):
        return None


def real_local_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def real_tree() -> str:
    return T14.tree_digest(T14.local_code_hashes())[:12]


def real_run_jobs(jobs: list, out=say) -> int:
    """Farm jobs of the history path of t614 (ships them, waits, collects), one worker; the mini-run starts ONE job at a time."""
    return T14.run_jobs(jobs, 1, True, out=out)


def real_unit(path: str, sym: str, era: str, base: dict):
    """The unit (baskets, stuck days, closed profit, end mark, income, floor, trades) of a run document from its cache, None when the document is not there."""
    return S1.load_unit(path, sym, era, base, True, UNIT_DIR) if os.path.exists(path) else None


def real_heavy_wait(label: str, log=say, max_wait_h: float = 48.0) -> bool:
    """The heavy gate (one heavy local driver at a time); `max_wait_h` is the ceiling of the wait, the --wait-hours of the command."""
    import heavy_gate as HG
    return HG.wait_until_free(label, max_wait_h=max_wait_h, log=log)


def real_static_dispatch(sym: str, side: str, catalog: str, jobs: dict, log=say) -> tuple:
    """A COPY of t619_clean_pairs.real_dispatch (same warm-up, window, book pad, slot price, retry) with ONE difference: the worker flags are the realmoney flags + --static-mode.  Cards go into the NEW static catalog.  Returns (results, failures)."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K9
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")
    os.makedirs(catalog, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, CP.DATE_FROM, CP.DATE_TO)
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    flags = list(rm.flags_for("realmoney", CP.DEPOSIT)) + [STATIC_FLAG]
    return K9.dispatch_retry(lambda: dispatch_configs("t619_cap05s", jobs, sym, CP.DATE_FROM, CP.DATE_TO, flags, catalog, mem_per_worker_mb=CP.SD.slot_mb(sym), local_per_worker_gb=3.0, local_cap=0,
                                                      job_timeout=21600, allow_local_fallback=False, remote_max_workers=SLOT_CAP), log=log, between=warm)


def real_static_flags() -> list:
    """The realmoney flags of the cap05 plan + --static-mode (remote_worker.py accepts the flag; the config must carry use_adx_gate False and use_probe False)."""
    return list(CP.real_flags()) + [STATIC_FLAG]


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module reaches a file, the farm or an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.sleep = time.sleep
        self.clock = time.time
        self.base_fn = real_base_of
        self.champion_ref_fn = real_champion_ref
        self.fresh_of = S1.old_draw
        self.levp_of = lambda s: load_json(S1.LEVP_PATH % s)
        self.problems = S1.cfg_problems
        self.exists = os.path.exists
        self.files_of = T14.job_files
        self.manifest_fn = T14.load_manifest
        self.written = T14.already_written
        self.read_doc = S1.read_doc_or_none
        self.read_meta = real_meta
        self.cp = CP.Env()                                  # the adaptive cap05 world: pool cards, arm cards, the dispatch of the cap05 plan (D3a)
        self.cps = CP.Env(dispatch=real_static_dispatch, flags_fn=real_static_flags)      # the static twin: the same cards and pool, the static flags and the static dispatch (D3b)
        self.wait_for_memory = V.wait_for_memory
        self.check_code = None
        self.farm_core = V.farm_core_of
        self.local_core = real_local_core
        self.tree_fn = real_tree
        self.run_jobs = real_run_jobs
        self.unit_of = real_unit
        self.heavy_wait = real_heavy_wait
        self.candidates_fn = None
        self.done_picks_fn = None
        self.served_static_fn = None
        self.static_changes_fn = SD.static_changes
        self.noop_patch_fn = real_noop_patch
        self.swap0_fn = None
        self.cap_plan_fn = lambda: load_json(CAP05_PLAN)
        self.sidecar_seconds = CP.real_doc_seconds
        self.__dict__.update(kw)
        self._base = {}

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def base(self, sym: str) -> dict:
        if sym not in self._base:
            self._base[sym] = self.base_fn(sym)
        return dict(self._base[sym])

    def champion_ref(self, sym: str) -> tuple:
        return self.champion_ref_fn(sym)

    def manifest(self):
        return self.manifest_fn()

    def noop_patch(self, sym: str) -> dict:
        return self.noop_patch_fn(self.base(sym))

    def static_changes(self, sym: str):
        return self.static_changes_fn(self.base, [sym]).get(sym)

    def static_flags(self) -> list:
        return list(self.cps.flags())

    def cap_plan(self) -> dict:
        return self.cap_plan_fn()

    def local_parent_path(self, c: dict) -> str:
        return rel(S1.local_ref_path(c["sym"], "early", c["par"], "pool"))

    def candidates(self) -> dict:
        if self.candidates_fn is not None:
            return self.candidates_fn()
        table = D.drop_table(self.base, self.fresh_of, self.levp_of, None, None)

        def doc_of(sym, era, par):
            p = S1.local_ref_path(sym, era, par, "pool")
            doc = self.read_doc(p)
            if doc is None:
                raise SystemExit("[T-619] the local parent document %s cannot be read" % rel(p))
            return doc
        return SD.cure_candidates(table, self.base, self.fresh_of, doc_of)

    def done_picks(self) -> tuple:
        """({(sym, parent)} of the dropped parents plan s1n_cure ran, {(sym, parent)} of its static-flat ones): read from the rows of logs/t619/plan_s1n_cure.json, so the complement is the complement of what really ran."""
        if self.done_picks_fn is not None:
            return self.done_picks_fn()
        if not os.path.exists(S1N_PLAN):
            raise SystemExit("[T-619] %s is missing: the complement of the plan s1n_cure needs its rows" % rel(S1N_PLAN))
        rows = S1.load_plan(S1N_PLAN)
        return (set((r["sym"], r["parent"]) for r in rows if r.get("arm_kind") == "mdp" and r.get("part") == "drop"),
                set((r["sym"], r["parent"]) for r in rows if r.get("arm_kind") == "mdp" and r.get("part") == "flat"))

    def served_static(self, c: dict):
        """'farm:s19' / 'farm:s1n' when a farm static document answers the parent, 'local' when only logs/t485_hist/static does, else None."""
        if self.served_static_fn is not None:
            return self.served_static_fn(c)
        cat, rid = self.champion_ref(c["sym"])
        d0, d1 = T14.era_window("early")
        for sub in ("s19", "s1n"):
            job = T14.make_job(c["sym"], d0, d1, arm=c["par"], config_patch=c["ppatch"], static=True, sub=sub, catalog=cat, run_id=rid)
            if self.written(job):
                return "farm:" + sub
        row = S1.row(c["sym"], "early", c["par"], c["ppatch"], True, "s19", "x", catalog=cat, run_id=rid)
        return "local" if SS.local_static_path(row) else None

    def swap0_of(self, sym: str, era: str) -> tuple:
        if self.swap0_fn is not None:
            return self.swap0_fn(sym, era)
        path = SD.swap0_path(sym, era)
        doc = self.read_doc(path)
        return doc, path, ((doc["catalog"], str(doc["run_id"])[:8]) if doc else None)

    def seconds(self, sym: str, era: str, static: bool):
        return self.sidecar_seconds("s1e" if static else "s1d", sym, "noop", era)


# ============================================================================== commands: plan, check-plan, cost, progress

def build_obj(env: Env, name: str) -> tuple:
    """(object, notes, info) of a plan from the files on disk: hist -> the list of rows, the others -> a cap-format dict."""
    if name == "hist":
        return build_hist(env)
    cap = env.cap_plan()
    if name in PLAN_D3A:
        return plan_d3a(cap, name.split("_", 1)[1]), [], {}
    if name == "d3b":
        return plan_d3b(cap, env.cp.parent_config, env.static_flags()), [], {}
    raise SystemExit("[T-619] unknown plan %r (%s)" % (name, " ".join(PLAN_NAMES)))


def path_of(name: str) -> str:
    return PLAN_HIST if name == "hist" else (PLAN_D3A.get(name) or PLAN_D3B)


def lint_obj(env: Env, name: str, obj, complete: bool = True) -> dict:
    if name == "hist":
        return lint_hist(obj, env, complete)
    cap = env.cap_plan()
    if name in PLAN_D3A:
        return lint_d3a(obj, env, cap, name.split("_", 1)[1])
    return lint_d3b(obj, env, cap)


def obj_summary(name: str, obj) -> str:
    return plan_summary(obj) if name == "hist" else d3_counts(obj)


def cmd_plan(env: Env, name: str, write: bool = False) -> int:
    with S1.cached_cards():
        obj, notes, info = build_obj(env, name)
        for n in notes:
            env.out("[T-619d2] note: " + n[:400])
        env.out("[T-619d2] plan %s: %s" % (name, obj_summary(name, obj)))
        if info:
            env.out("[T-619d2] info: " + json.dumps(info, sort_keys=True, default=str)[:1500])
        rep = lint_obj(env, name, obj)
        env.out("[T-619d2] lint: %d problems, %d warnings%s" % (len(rep["problems"]), len(rep.get("warnings") or []), (", %d of %d jobs still to run" % (rep["to_run"], rep["n"])) if "to_run" in rep else ""))
        for p in rep["problems"][:30]:
            env.out("  PROBLEM " + p)
        for n in (rep.get("notes") or [])[:12]:
            env.out("  note " + n)
        if write and not rep["problems"]:
            path = write_json(obj, path_of(name))
            env.out("[T-619d2] plan written: %s (sha256 %s)" % (rel(path), S1.file_sha(path)[:12]))
        return 2 if rep["problems"] else 0


def rows_equal_obj(name: str, have, want) -> list:
    """Problems of a plan file that must be the plan the rules give now (rows by key for hist, the whole record for a cap-format plan)."""
    if name == "hist":
        return SD.rows_equal(have, want)
    return [] if canon(have) == canon(want) else ["the plan file differs from the plan the rules give now"]


def cmd_check_plan(env: Env, name: str) -> int:
    path = path_of(name)
    if not os.path.exists(path):
        env.out("[T-619d2] the plan file %s is missing: run --plan %s --write first" % (rel(path), name))
        return 2
    with S1.cached_cards():
        obj = load_json(path)
        rep = lint_obj(env, name, obj)
        want, _n, _i = build_obj(env, name)
        rep["problems"] = list(rep["problems"]) + rows_equal_obj(name, obj, want)
    env.out("[T-619d2] plan %s (sha256 %s): %s" % (rel(path), S1.file_sha(path)[:12], obj_summary(name, obj)))
    env.out("[T-619d2] lint: %d problems, %d warnings%s" % (len(rep["problems"]), len(rep.get("warnings") or []), (", %d of %d jobs still to run" % (rep["to_run"], rep["n"])) if "to_run" in rep else ""))
    for p in rep["problems"][:40]:
        env.out("  PROBLEM " + p)
    for w in (rep.get("warnings") or [])[:10]:
        env.out("  warning " + w)
    for n in (rep.get("notes") or [])[:12]:
        env.out("  note " + n)
    return 2 if rep["problems"] else 0


def cap_to_run(env: Env, plan: dict, stage: int = None) -> list:
    """The rows of a cap-format plan whose card is not there yet (for a stage or all)."""
    return [r for r in plan["rows"] if (stage is None or r["stage"] == stage) and env.cp.arm_card(r["catalog"], r["arm"]) is None]


def cost_tables(env: Env, plans: dict) -> tuple:
    """(hist table, {name: cap table}) from the plan objects given (the jobs still to run for the cap-format plans: a card that exists costs nothing)."""
    hist = hist_cost(plans["hist"], env.seconds) if plans.get("hist") else []
    price = lambda sym: env.cp.slot_fn(sym)                                # noqa: E731
    d3 = {}
    for name in ("d3a_champ", "d3a_rand", "d3b"):
        if plans.get(name):
            rows = cap_to_run(env, plans[name], 3 if name.startswith("d3a") else None)
            d3[name] = cap_cost(rows, price_fn=price)
    return hist, d3


def cmd_cost(env: Env) -> int:
    plans = {}
    for name in PLAN_NAMES:
        p = path_of(name)
        plans[name] = load_json(p) if os.path.exists(p) else None
        if plans[name] is None:
            with S1.cached_cards():
                plans[name] = build_obj(env, name)[0]
            env.out("[T-619d2] cost: no plan file %s, the plan is built in memory" % rel(p))
    hist, d3 = cost_tables(env, plans)
    for ln in cost_lines(hist, d3) + where_lines():
        env.out(ln)
    return 0


def cmd_progress(env: Env) -> int:
    for name in PLAN_NAMES:
        p = path_of(name)
        if not os.path.exists(p):
            env.out("[T-619d2] no plan file %s" % rel(p))
            continue
        obj = load_json(p)
        if name == "hist":
            jobs = jobs_of(obj)
            done = collections.Counter(r["stage"] for r, j in zip(obj, jobs) if env.written(j))
            tot = collections.Counter(r["stage"] for r in obj)
            env.out("[T-619d2] hist: %s" % "; ".join("stage %d %d of %d documents written" % (s, done.get(s, 0), tot[s]) for s in sorted(tot)))
        else:
            have = collections.Counter(r["stage"] for r in obj["rows"] if env.cp.arm_card(r["catalog"], r["arm"]) is not None)
            tot = collections.Counter(r["stage"] for r in obj["rows"])
            env.out("[T-619d2] %s: %s" % (name, "; ".join("stage %d %d of %d cards present" % (s, have.get(s, 0), tot[s]) for s in sorted(tot))))
    return 0


# ============================================================================== launching

def gates(env: Env) -> int:
    """0 when the local core is the predicted one and the farm code equals this tree; else 4."""
    core = env.local_core()
    if core != EXPECT_CORE:
        env.out("[T-619d2] REFUSED: the local core is %s, the prediction names %s" % (core, EXPECT_CORE))
        return 4
    rc = (env.check_code or T14.cmd_check_code)()
    if rc != 0:
        env.out("[T-619d2] REFUSED: --check-code of t614_farm_hist exited %s (the farm code differs from this tree)" % rc)
        return 4
    return 0


def cmd_launch_hist(env: Env, stage=None, era=None, dry: bool = False, wait_hours: float = 0.0, launcher=None) -> int:
    """t613_stage1.launch with the lint of plan hist and its own job maker: the memory gate first (70 GB MemAvailable), then the launcher, which refuses unless --check-code exits 0 and the lint is clean, sizes the fleet by memory
    and collects in chunks."""
    if not os.path.exists(PLAN_HIST):
        env.out("[T-619d2] the plan file %s is missing: run --plan hist --write first" % rel(PLAN_HIST))
        return 2
    farm = env.get_farm()
    ok, gb = env.wait_for_memory(farm, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
    if not ok:
        env.out("[T-619d2] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs; try again later or pass --wait-hours" % (_f(gb, "%.1f"), MIN_AVAIL_GB))
        return 3
    env.out("[T-619d2] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, MIN_AVAIL_GB))
    with SD.widened(subs=HIST_SUBS, pairs=SD.C_LEGS):
        return (launcher or S1.launch)(PLAN_HIST, stage, era, farm=farm, dry=dry, hooks={"lint": lambda rows: lint_hist(rows, env), "make_jobs": jobs_of})


def cmd_launch_cap(env: Env, name: str, stage=None, legs=None, dry: bool = False, wait_hours: float = 0.0) -> int:
    """D3a: the launcher of t619_clean_pairs on the plan file of this module (stage 3 = the parent re-runs; a card that exists is skipped by key).  D3b: the same machinery on the static environment (static flags, static dispatch)."""
    path = path_of(name)
    if not os.path.exists(path):
        env.out("[T-619d2] the plan file %s is missing: run --plan %s --write first" % (rel(path), name))
        return 2
    plan = load_json(path)
    cap = env.cap_plan()
    if name in PLAN_D3A:
        rep = lint_d3a(plan, env, cap, name.split("_", 1)[1])
        for p in rep["problems"]:
            env.out("[T-619d2] PROBLEM: " + p)
        if rep["problems"]:
            return 2
        return CP.cmd_launch_cap(env.cp, path, 3 if stage is None else stage, legs, dry, wait_hours)
    rep = lint_d3b(plan, env, cap)
    for p in rep["problems"]:
        env.out("[T-619d2] PROBLEM: " + p)
    if rep["problems"]:
        return 2
    stage = 1 if stage is None else stage
    todo = CP.cap_todo(env.cps, plan, stage, legs)
    env.out("[T-619d2] launch d3b stage %d (plan sha256 %s): %d legs with missing cards: %s" % (stage, S1.file_sha(path)[:12], len(todo), "; ".join("%s %s" % (s, "+".join(r["arm"] for r in rs)) for s, rs in todo) or "none"))
    if dry or not todo:
        return 0
    rc = CP.cap_gates(env.cps)
    if rc:
        return rc
    failed = []
    for sym, rows in todo:
        ok, gb = env.wait_for_memory(env.get_farm(), MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
        if not ok:
            env.out("[T-619d2] REFUSED: MemAvailable %s GB is under the %.0f GB a start needs; leg %s not started (a second --launch resumes by key)" % (_f(gb, "%.1f"), MIN_AVAIL_GB, sym))
            return 3
        env.out("[T-619d2] leg %s starts (%s) with MemAvailable %.1f GB" % (sym, "+".join(r["arm"] for r in rows), gb))
        ok, fail = CP.run_cap_rows(env.cps, sym, rows)
        if not ok:
            env.out("[T-619d2] leg %s FAILED: %s" % (sym, "; ".join("%s: %s" % (k, str(v)[:160]) for k, v in sorted(fail.items()))))
            failed.append(sym)
    left = CP.cap_todo(env.cps, plan, stage, legs)
    env.out("[T-619d2] launch finished: legs still missing cards %s; failed legs %s" % (",".join(s for s, _r in left) or "none", ",".join(failed) or "none"))
    return 2 if failed else 0


# ============================================================================== the judged mini-run: pickers and judges (pure functions over documents and cards)

MINI_PRED = ("PREDICTION OF THE MINI-RUN (in this script before the first job, written 27.10 by date): all 7 jobs finish; every config_patch of a history document / every patched field of a card is the asked one; the swap / static / driver switches "
             "are the asked ones (M5 swap off, M3 and M4 static, M6 and M7 --static-mode with use_adx_gate False in the card); every document stands on its own champion card and tape (tick count equal to the saved document's); the farm "
             "core_sha256[:8] equals the local one and both are 41c36b9f; M6 differs from the ADAPTIVE re-run of the same parent in at least 1 percent of the cycle positions (the static route fired); every job starts with MemAvailable of at "
             "least 70 GB.  The numbered predictions (91)-(113) are the results of the full plans, judged by their text, not part of the pipeline verdict.")
MINI_WHAT = {"M1": "D1a the adaptive mdp arm of the dropped parent with the largest exposure (84 baskets in the local parent): predicted identical to its parent",
             "M2": "D1a the farm adaptive PARENT of the same unit: the same-launch comparator of M1 (core drift of the local f_ document shows here)",
             "M3": "D1b the static mdp arm of the same parent (flat at the static factor), against the farm static parent of s19",
             "M4": "D1c NZDCHF early, static champion with the sell stop 9 -> 12 against the S1e static noop (3 sell baskets of 11 or more levels): the path that cannot fire on OUR tape",
             "M5": "D2 the early swap-off re-run with the fewest saved cycles (the first run of the swap-off route on this pair): against the saved document of 03.10",
             "M6": "D3b the static twin of the cap05 CHAMP parent NZDUSD pool_bb2b66d3 (--static-mode, use_adx_gate False): must differ from the adaptive re-run of the same parent",
             "M7": "D3b the static cap x0.5 arm of the same parent: the cap acts at the static factor on the first differing knee"}


def pick_mini(rows: list, d3b_plan: dict) -> list:
    """[(tag, kind, row, why)] of the mini-run: M1 / M2 / M3 the adaptive arm, its farm parent and the static arm of the D1a parent with the LARGEST exposure (the strongest test of 'would not move'; a mechanical rule), M4 the early
    D1c arm, M5 the early D2 row with the fewest saved cycles, M6 / M7 the static parent twin and the static cap arm of the NZDUSD CHAMP parent whose adaptive re-run exists (pool_bb2b66d3)."""
    d1a = [r for r in rows if r["part"] == "d1a_arm"]
    if not d1a:
        raise SystemExit("[T-619d2] the plan holds no D1a arm")
    m1 = max(d1a, key=lambda r: (r.get("exposure") or 0, r["sym"], r["arm"]))               # rank:ok - the unit where the changed path is most exposed: a mechanics check, not a performance ranking
    par = m1["parent"]
    m2 = [r for r in rows if r["part"] == "d1a_ctl" and r["sym"] == m1["sym"] and r["arm"] == par]
    m3 = [r for r in rows if r["part"] == "d1b_arm" and r["sym"] == m1["sym"] and r["parent"] == par]
    m4 = [r for r in rows if r["part"] == "d1c_arm" and r["era"] == "early"]
    d2 = [r for r in rows if r["part"] == "d2" and r["era"] == "early"]
    if len(m2) != 1 or len(m3) != 1 or len(m4) != 1 or not d2:
        raise SystemExit("[T-619d2] the mini-run needs the farm parent, the static arm of %s %s, the early D1c arm and an early D2 row in the plan" % (m1["sym"], par))
    m5 = min(d2, key=lambda r: (r.get("old_cycles") or 0, r["sym"]))                         # rank:ok - the cheapest swap-off cell: a mechanics check
    cap = [r for r in d3b_plan["rows"] if r["sym"] == "NZDUSD" and r["parent"] == "pool_bb2b66d3" and r["tier"] == "champ"]
    m6 = [r for r in cap if r["role"] == "sparent"]
    m7 = [r for r in cap if r["role"] == "sarm"]
    if len(m6) != 1 or len(m7) != 1:
        raise SystemExit("[T-619d2] the static plan holds no parent / arm pair for NZDUSD pool_bb2b66d3")
    out = [("M1", "hist", m1), ("M2", "hist", m2[0]), ("M3", "hist", m3[0]), ("M4", "hist", m4[0]), ("M5", "hist", m5), ("M6", "cap", m6[0]), ("M7", "cap", m7[0])]
    return [(t, k, r, MINI_WHAT[t]) for t, k, r in out]


def lines_cmp(c: dict, label: str) -> str:
    return "    against %s: %d cycles there, %d here, %d positions differ, %d only there, %d only here, first at %s" % (label, c["n_old"], c["n_new"], c["n_differ"], c["n_only_old"], c["n_only_new"], c["first"])


def judge_static_card(tag: str, row: dict, card, parent_cfg: dict, flags: list, core_local: str, fp_expected: str, window, ref_card, ref_label: str, must_differ: bool) -> dict:
    """The verdict of ONE static-twin card BY NUMBER: the card exists with cycles, its worker flags are the plan's (--static-mode included), use_adx_gate False in its config, every patched field held, its input fingerprint is the planned config's,
    the core is the local and the predicted one, the window is the plan's; RESULT lines: the cycles against the reference card (the adaptive re-run for the parent twin, the static parent twin for the arm).  must_differ: identical is a failure of the route."""
    j = {"tag": tag, "kind": "cap05s", "sym": row["sym"], "era": "ours", "arm": row["arm"], "ok": False, "fail": [], "lines": [], "cmp": None, "identical": None, "n_cycles": None, "wall_s": None, "maxrss_mb": None}
    if card is None:
        j["fail"].append("no card")
        return j
    pay = card.get("payload") or {}
    cyc = pay.get("cycles") or []
    j["n_cycles"] = len(cyc)
    if not cyc:
        j["fail"].append("the card holds no cycles")
    if list(card.get("worker_flags") or []) != list(flags):
        j["fail"].append("the worker flags of the card are not the plan's (--static-mode must be among them)")
    cfg = card.get("config") or {}
    if cfg.get("use_adx_gate") is not False:
        j["fail"].append("use_adx_gate in the card config is %r, not False" % cfg.get("use_adx_gate"))
    for f, v in sorted(row["patch"].items()):
        held = cfg.get(f) == v
        j["lines"].append("    field %-20s parent %-8s asked %-8s card %-8s %s" % (f, parent_cfg.get(f), v, cfg.get(f), "HELD" if held else "NOT HELD"))
        if not held:
            j["fail"].append("%s: asked %s, the card holds %s" % (f, v, cfg.get(f)))
    st = CP.fp_state_of(card, fp_expected)
    j["lines"].append("    input fingerprint of the card against the planned config: %s" % st)
    if st != "match":
        j["fail"].append("the input fingerprint is %s (the card was not computed from the planned config)" % st)
    core = CP.core_of_card(card)
    j["core"] = core
    j["lines"].append("    core_sha256[:8] of the card %s, local %s, the predicted %s" % (core, core_local, EXPECT_CORE))
    if core != EXPECT_CORE or core_local != EXPECT_CORE:
        j["fail"].append("the card core %s / local core %s is not the predicted %s" % (core, core_local, EXPECT_CORE))
    if list(card.get("window") or []) != list(window or []):
        j["fail"].append("the card window %s is not the plan's %s" % (card.get("window"), window))
    if ref_card is not None:
        c = SD.compare_cycles((ref_card.get("payload") or {}).get("cycles") or [], cyc)
        j["cmp"], j["identical"] = c, c["identical"]
        share = c["n_differ"] / float(max(c["n_old"], c["n_new"], 1))
        j["share"] = share
        j["lines"].append(lines_cmp(c, ref_label) + " (%.2f percent)" % (100.0 * share))
        if must_differ and share < MINI_MIN_DIFF:
            j["fail"].append("the cycles are the reference's in %.2f percent of the positions (< %.0f percent): the changed route did not fire" % (100.0 * (1.0 - share), 100.0 * (1.0 - MINI_MIN_DIFF)))
    else:
        j["lines"].append("    the reference card (%s) is not available" % ref_label)
        if must_differ:
            j["fail"].append("the reference card is not available")
    j["wall_s"] = pay.get("total_seconds")
    j["maxrss_mb"] = pay.get("peak_memory_mb")
    j["lines"].append("    run %s s, peak memory %s MB, stopped out %s" % (_f(pay.get("total_seconds"), "%.0f"), _f(pay.get("peak_memory_mb"), "%.0f"), bool(((pay.get("stop_out") or {}).get("outcome") or {}).get("stopped_out"))))
    j["ok"] = not j["fail"]
    return j


def judge_hist(tag: str, row: dict, doc, meta, ref_doc, ref_label: str, parent_cfg=None, d1c_knee: dict = None) -> dict:
    """SD.judge_doc plus the exposure of an NZDCHF twin (baskets of the reference that opened the first changed knee) and the money-free headline of the result."""
    j = SD.judge_doc(tag, row, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg, must_differ=False, same_tape=None)
    if d1c_knee and ref_doc is not None and doc is not None:
        j["exposure"] = SD.twin_exposure(SD.cycles_of(ref_doc), d1c_knee)
        j["informative"] = j["exposure"] > 0
        j["lines"].append("    exposure: %d baskets of the reference opened the first changed knee (%s): %s" % (j["exposure"], ", ".join("%s knee %d" % kv for kv in sorted(d1c_knee.items())),
                                                                                                        "the arm was exposed to the raised stop" if j["informative"] else "REACH: an identity says nothing about the ladder"))
    return j


def render_mini(results: list, info: dict) -> str:
    L = ["T-619 P6b DEBTS 2: THE JUDGED MINI-RUN ON THE FARM (seven jobs, one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --mini` from the farm documents logs/t614_farm_pool/{%s}, the farm cards run_catalog/T619_CAP05S_*, the local documents of logs/t485_hist (pool: the f_ parent; "
         "t485_hist_swap0/common: the saved swap-off documents), the pool and re-run cards of run_catalog/T274_POOL_* / T619_CAP05_*, the plan files logs/t619/debts2/plan_{hist,d3b}.json (sha256 %s); script md5 %s; farm code tree digest %s "
         "(check-code exit %s); prediction: MINI_PRED of the script, written before the first job." % (PROV, info["when"], ",".join(HIST_SUBS), info["plan_sha"], info["md5"], info["tree"], info["check_rc"]),
         "", MINI_PRED, ""]
    for r in results:
        L.append("%s %s  %s %s  arm %s  -- %s: %s" % (r["tag"], r["kind"], r["sym"], r["era"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        for f in r["fail"]:
            L.append("    FAIL: " + f)
        L.append("    MemAvailable at the start: %s" % (_f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation (the job was finished by an earlier one)")))
        L.append("    farm wall %s s, peak memory (ru_maxrss) %s MB, %s cycles" % (r.get("wall_s"), r.get("maxrss_mb"), r.get("n_cycles")))
        L += r["lines"]
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    failed = ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"
    if info.get("needle_ok", True):
        L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), failed))
    else:
        L.append("SUMMARY: not a clean mini-run (%s); %d of %d jobs judged ok; failed: %s" % (info.get("not_clean", "see the core line"), n_ok, len(results), failed))
    L.append("  jobs whose cycles differ from the reference: %s" % (", ".join("%s %s" % (r["tag"], r["cmp"]["n_differ"]) for r in results if r.get("cmp") and r["cmp"]["n_differ"] > 0) or "none"))
    L.append("  " + info["core"])
    L.append("  farm wall time per job (s): " + ", ".join("%s %.0f" % (r["tag"], float(r["wall_s"])) for r in results if r.get("wall_s") is not None))
    L.append("  peak memory per job (MB): " + ", ".join("%s %.0f" % (r["tag"], float(r["maxrss_mb"])) for r in results if r.get("maxrss_mb") is not None))
    L.append("")
    L.append("PLAIN LANGUAGE (for the operator; every guess is marked ДОГАДКА):")
    L += plain_mini(results)
    return "\n".join(L) + "\n"


def plain_mini(results: list) -> list:
    n_ok = sum(1 for r in results if r["ok"])
    by = dict((r["tag"], r) for r in results)

    def same(t):
        r = by.get(t)
        return None if not r or not r.get("cmp") else r["cmp"]["identical"]
    L = ["  Прогнано %d проб на ферме по одной; проверку трубы прошли %d из %d. Это проверка, что задания вообще считают то, что заказано (стоп, статический режим, своп выключен, ядро 41c36b9f), а не ответ на вопросы долгов." % (len(results), n_ok, len(results))]
    if by.get("M1") and by.get("M2"):
        L.append("  Рука с поднятым стопом у брошенного родителя USDCAD повторила родителя цикл в цикл: %s; сам родитель на ферме повторил старый файл: %s." % (
            {True: "да", False: "нет", None: "нет данных"}[same("M1")], {True: "да", False: "нет", None: "нет данных"}[same("M2")]))
    if by.get("M4") and by.get("M4").get("cmp") is not None:
        c = by["M4"]["cmp"]
        L.append("  Статический чемпион NZDCHF со стопом продажи 12 вместо 9 отличается от статического чемпиона в %d циклах (в старом файле было %s циклов продажи глубиной 11 уровней и больше)." % (c["n_differ"], by["M4"].get("exposure")))
    L.append("  ДОГАДКА: если все семь проб прошли, полные планы можно пускать цепочкой; если нет, цепочка сама остановится (проверка 'needs'), и это надо разбирать до запуска.")
    return L


# ---------------------------------------------------------------------------------------------- the mini-run flow

def parent_cfg_of(env: Env, row: dict) -> dict:
    """The config the row's parent ran with (champion card config + the parent's draw patch) for D1 rows, the champion's for the others."""
    cfg = env.base(row["sym"])
    if row["part"].startswith("d1") and row["part"] not in ("d1c_noop", "d1c_arm") and row.get("parent"):
        cfg.update(env.fresh_of(row["sym"])["patch"][row["parent"]])
    return cfg


def hist_ref(env: Env, tag: str, row: dict) -> tuple:
    """(reference document, label, path) of a mini-run job of the history path."""
    d0, d1 = T14.era_window(row["era"])
    if row["part"] == "d1a_arm" or row["part"] == "d1a_ctl":
        p = S1.local_ref_path(row["sym"], row["era"], row["parent"], "pool")
        return env.read_doc(p), "the local f_ parent " + row["parent"], p
    if row["part"] == "d1b_arm":
        ref = row["ref"]
        p = T14.farm_doc_path(ref["sub"], row["sym"], ref["arm"], d0, d1)
        return env.read_doc(p), "the static parent (farm, sub %s)" % ref["sub"], p
    if row["part"] == "d1c_arm":
        ref = row["s1e_ref"]
        p = T14.farm_doc_path(ref["sub"], row["sym"], ref["arm"], d0, d1)
        return env.read_doc(p), "the S1e static noop document", p
    p = os.path.join(ROOT, row["old"])
    return env.read_doc(p), "the saved swap-off document of 03.10", p


def cap_ref(env: Env, tag: str, row: dict, m6_card):
    """(reference card, label) of a mini-run job of the job server: M6 the ADAPTIVE re-run of the same parent (the pool card when the re-run is not there), M7 the static parent twin M6."""
    if tag == "M7":
        return m6_card, "the static parent twin (M6)"
    rr = env.cp.arm_card(rel(CP.arm_catalog_of(os.path.join(ROOT, row["pool_catalog"]))), CP.arm_key(row["parent"], "rr"))
    if rr is not None:
        return rr, "the adaptive re-run rr_%s on the current core" % row["parent"].split("_", 1)[1]
    return env.cp.parent_card(row["sym"], row["side"], row["parent"]), "the adaptive pool card (core %s)" % CP.POOL_CORE


def mini_job_done(env: Env, kind: str, r: dict) -> bool:
    if kind == "hist":
        return bool(env.written(jobs_of([r])[0]))
    return env.cps.arm_card(r["catalog"], r["arm"]) is not None


def judge_all(env: Env, picked: list, d3b_plan: dict, core_local: str) -> list:
    results, m6 = [], None
    flags = d3b_plan.get("flags") or env.static_flags()
    for tag, kind, r, why in picked:
        if kind == "hist":
            path = farm_doc(r)
            doc, meta = env.read_doc(path), env.read_meta(path)
            ref_doc, label, _p = hist_ref(env, tag, r)
            knee = {"sell": D1C_KNEE} if r["part"] == "d1c_arm" else None
            j = judge_hist(tag, r, doc, meta, ref_doc, label, parent_cfg=parent_cfg_of(env, r) if r.get("scaled") else None, d1c_knee=knee)
            if tag == "M2" and doc is not None and ref_doc is not None:
                j["lines"].append("    (the same-launch comparator of M1: a difference here is core drift of the local f_ document, not the lever)")
        else:
            card = env.cps.arm_card(r["catalog"], r["arm"])
            if tag == "M6":
                m6 = card
            parent_cfg = env.cps.parent_config(r["sym"], r["side"], r["parent"])
            ref, label = cap_ref(env, tag, r, m6)
            try:
                fp = env.cps.fp_fn(r["sym"], dict(parent_cfg, **r["patch"]), flags)
            except Exception as e:                                       # noqa: BLE001 - a judge reports
                fp = "unavailable: %s" % str(e)[:60]
            j = judge_static_card(tag, r, card, parent_cfg, flags, core_local, fp, d3b_plan.get("window"), ref, label, must_differ=(tag == "M6"))
            if tag == "M7" and j.get("cmp") is not None and j["cmp"]["identical"]:
                j["lines"].append("    the cap arm is identical to its static parent: the cap did not bite on this run (UNINFORMATIVE for the ladder at the static factor)")
        results.append(j)
    return results


def mini_exit(rc_by_tag: list, results: list, core_ok: bool) -> int:
    """0 only when every job ran (rc 0), every judged job passed and the farm core is the local one."""
    return 0 if (rc_by_tag and all(rc == 0 for _t, rc, _g in rc_by_tag) and len(rc_by_tag) == len(results) and all(r["ok"] for r in results) and core_ok) else 1


def cmd_mini(env: Env, dry: bool = False, wait_hours: float = MINI_WAIT_H, report_only: bool = False) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(env, dry, wait_hours, report_only)


def _cmd_mini_impl(env: Env, dry: bool, wait_hours: float, report_only: bool) -> int:
    for p in (PLAN_HIST, PLAN_D3B):
        if not os.path.exists(p):
            env.out("[T-619d2] the plan file %s is missing: run --plan hist --write and --plan d3b --write first" % rel(p))
            return 2
    rows, d3b = S1.load_plan(PLAN_HIST), load_json(PLAN_D3B)
    picked = pick_mini(rows, d3b)
    rep, rep_b = lint_hist(rows, env), lint_d3b(d3b, env, env.cap_plan())
    sha = "%s/%s" % (S1.file_sha(PLAN_HIST)[:8], S1.file_sha(PLAN_D3B)[:8])
    env.out("[T-619d2] mini-run: %d jobs (%s); lint hist: %d problems, d3b: %d problems; plan sha256 %s" % (len(picked), ", ".join(t for t, _k, _r, _w in picked), len(rep["problems"]), len(rep_b["problems"]), sha))
    for p in rep["problems"][:20] + rep_b["problems"][:20]:
        env.out("  PROBLEM " + p)
    if rep["problems"] or rep_b["problems"]:
        return 2
    if dry:
        for tag, kind, r, why in picked:
            env.out("  %s %s %s %s %s patch %s" % (tag, kind, r["sym"], r["era"], r["arm"], json.dumps(r["config_patch"] if kind == "hist" else r["patch"], sort_keys=True)[:200]))
            env.out("      proves: " + why)
            env.out("      state: %s" % ("DONE (document / card on disk)" if mini_job_done(env, kind, r) else "to run"))
        return 0
    core_local = env.local_core()
    rc_by_tag, mem, check_rc = [], {}, None
    key = "mini/%s" % sha
    if not report_only:
        rc = gates(env)
        if rc:
            return rc
        check_rc = 0
        farm = env.get_farm()

        by_id = dict((id(r), (t, k)) for t, k, r, _w in picked)

        def run_job(r):
            tag, kind = by_id[id(r)]
            if kind == "hist":
                return V.with_retry(lambda: env.run_jobs(jobs_of([r]), env.out), sleep=env.sleep, out=env.out)
            ok, fail = CP.run_cap_rows(env.cps, r["sym"], [r])
            for k, v in sorted((fail or {}).items()):
                env.out("[T-619d2] %s FAILED: %s: %s" % (tag, k, str(v)[:200]))
            return 0 if ok else 1
        rc_by_tag = V.mini_flow([(t, r, w) for t, _k, r, w in picked], farm, run_job,
                                lambda f: env.wait_for_memory(f, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out), out=env.out,
                                done_fn=lambda r: mini_job_done(env, by_id[id(r)][1], r),
                                on_start=lambda t, g: V.merge_mem_state(STATE_PATH, key, {t: g}))
        mem = V.merge_mem_state(STATE_PATH, key, dict((t, g) for t, _rc, g in rc_by_tag))
    else:
        try:
            mem = V.merge_mem_state(STATE_PATH, key, {})                 # the readings of THIS plan version only: a state file of other plan files gives nothing
        except OSError:
            mem = {}
        rc_by_tag = [(t, 0, None) for t, _k, _r, _w in picked]
    results = judge_all(env, picked, d3b, core_local)
    farm_core = env.farm_core(env.get_farm()) if not report_only else None
    core_ok, core_text = V.core_line(core_local, farm_core) if not report_only else (True, "core_sha256[:8] local %s (report-only: the farm was not asked)" % core_local)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": env.tree_fn(), "check_rc": check_rc, "plan_sha": sha, "why": dict((t, w) for t, _k, _r, w in picked), "mem": mem, "core": core_text,
            "needle_ok": bool(core_ok) and not report_only, "not_clean": "report-only reading, the farm was not asked" if report_only else "farm core differs from the local core"}
    text = render_mini(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    return mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== the scorers: D1 (the complement of s1n_cure) and D1c (the NZDCHF knee-11 twin)

def item(i: int, hit, value: str, alts=None) -> dict:
    return {"id": i, "text": PRED_TEXT[i], "p": PROB[i], "hit": hit, "value": value, "alts": list(alts or [])}


def word_of_hit(it: dict) -> str:
    return "INCOMPLETE" if it.get("incomplete") else S1.word(it["hit"])


def doc_of_row(env: Env, r: dict):
    p = farm_doc(r)
    return env.read_doc(p), p


def ref_row_doc(env: Env, r: dict, rows_by_key: dict) -> tuple:
    """(reference document, label, path) an ARM row of D1 is judged against FIRST: the same-launch farm parent (D1a: the ctl row; D1b: the farm static parent named in `ref`)."""
    d0, d1 = T14.era_window(r["era"])
    ref = r["ref"]
    if r["part"] == "d1a_arm":
        ctl = rows_by_key.get((r["sym"], "d1a_ctl", r["parent"]))
        if ctl is None:
            return None, "no farm parent row", None
        d, p = doc_of_row(env, ctl)
        return d, "the farm adaptive parent " + r["parent"], p
    p = T14.farm_doc_path(ref["sub"], r["sym"], ref["arm"], d0, d1)
    return env.read_doc(p), "the farm static parent (sub %s)" % ref["sub"], p


def local_second(env: Env, r: dict):
    """The second column: the LOCAL document of the parent (D1a: the adaptive f_ document of logs/t485_hist/pool; D1b: the local static document when it exists)."""
    import t485_reserve as R
    d0, d1 = T14.era_window(r["era"])
    if r["part"] == "d1a_arm":
        p = S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool")
    else:
        p = R.hist_path(r["sym"], d0, d1, arm=r["parent"], sub=SS.LOCAL_SUB)
    return (env.read_doc(p) if env.exists(p) else None), p


def d1_first_knee(parent_cfg: dict, row: dict, ref_doc) -> tuple:
    """(knees, exposure) of a D1 arm on the FIRST CHANGED KNEE: knees = {side: first knee whose lot differs between the parent config and the arm config (parent + the row's config_patch)}, exposure = the baskets of the
    reference document that opened that knee of their side (SD.twin_exposure).  (None, None) when the config cannot build a ladder.  An arm that changes only the stop leaves the ladder as it is: no knee, exposure 0."""
    try:
        arm_cfg = dict(parent_cfg, **(row.get("config_patch") or {}))
        knees = dict((s, k) for s, k in static_knees(parent_cfg, arm_cfg).items() if k)
    except Exception:                                                                    # noqa: BLE001 - a config without a ladder (a fake world); the real rows always build one
        return None, None
    return knees, (SD.twin_exposure(SD.cycles_of(ref_doc), knees) if ref_doc is not None else None)


def d1_records(env: Env, rows: list) -> list:
    """One record per D1 arm row: the comparison with the primary reference (the same-launch farm parent), the second column (the local parent), the exposure of the arm document and the paired money."""
    by_key = dict(((r["sym"], r["part"], r["arm"]), r) for r in rows if r["part"].endswith("_ctl"))
    out = []
    for r in rows:
        if r["part"] not in ("d1a_arm", "d1b_arm"):
            continue
        cfg = parent_cfg_of(env, r)
        arm_doc, arm_p = doc_of_row(env, r)
        ref_doc, label, ref_p = ref_row_doc(env, r, by_key)
        base = env.base(r["sym"])
        u_arm = env.unit_of(arm_p, r["sym"], r["era"], base) if arm_doc is not None else None
        u_ref = env.unit_of(ref_p, r["sym"], r["era"], base) if (ref_doc is not None and ref_p) else None
        rec = SD.a_result("%s %s" % (r["sym"], r["arm"]), arm_doc, ref_doc, u_arm, u_ref, cfg, r["scaled"], "A1" if r["part"] == "d1a_arm" else "A2")
        loc_doc, _lp = local_second(env, r)
        rec.update({"sym": r["sym"], "arm": r["arm"], "parent": r["parent"], "part": r["part"], "ref": label, "second": SD.compare_cycles(SD.cycles_of(loc_doc), SD.cycles_of(arm_doc)) if (loc_doc is not None and arm_doc is not None) else None,
                    "exposure_proxy": r.get("exposure"), "arm_trades": (u_arm or {}).get("trades"), "n_arm": len(SD.cycles_of(arm_doc)) if arm_doc else None})
        knees, kx = d1_first_knee(cfg, r, ref_doc if ref_doc is not None else arm_doc)
        rec.update({"first_knees": knees, "knee_exposure": kx, "same_launch": r["part"] == "d1a_arm" or (r.get("ref") or {}).get("sub") == SUB_D1B})
        if r["part"] == "d1a_arm":
            ctl = by_key.get((r["sym"], "d1a_ctl", r["parent"]))
            cd, _cp = doc_of_row(env, ctl) if ctl else (None, None)
            rec["ctl_vs_local"] = SD.compare_cycles(SD.cycles_of(loc_doc), SD.cycles_of(cd)) if (loc_doc is not None and cd is not None) else None
        out.append(rec)
    return out


def prior_records(env: Env) -> dict:
    """The measured pairs of plan s1n_cure (A1: the arm against the local parent; A2: the static arm against the farm static parent), compared by the same function: the totals '2 + k of 9' and '2 + k of 36' need them."""
    out = {"d1a": [], "d1b": []}
    if not os.path.exists(S1N_PLAN):
        return out
    rows = S1.load_plan(S1N_PLAN)
    par = dict(((r["sym"], r["arm"]), r) for r in rows if r.get("arm_kind") == "par")
    for r in rows:
        if r.get("arm_kind") != "mdp":
            continue
        arm_doc = env.read_doc(S1.farm_path(r))
        if r["part"] == "drop":
            ref_doc = env.read_doc(S1.local_ref_path(r["sym"], r["era"], r["parent"], "pool"))
        else:
            pr = par.get((r["sym"], r["parent"]))
            ref_doc = env.read_doc(S1.farm_path(pr)) if pr else None
        have = arm_doc is not None and ref_doc is not None
        cmpr = SD.compare_cycles(SD.cycles_of(ref_doc), SD.cycles_of(arm_doc)) if have else None
        out["d1a" if r["part"] == "drop" else "d1b"].append({"sym": r["sym"], "arm": r["arm"], "parent": r["parent"], "have": have, "cmp": cmpr})
    return out


def identical_n(recs: list) -> int:
    return sum(1 for x in recs if x["have"] and x["cmp"]["identical"])


def informative_n(recs: list) -> int:
    return sum(1 for x in recs if x["have"] and (x.get("exposure") or 0) > 0)


def knee_informative_n(recs: list) -> int:
    """Rows informative on the FIRST CHANGED KNEE (the baskets of the reference that opened a knee whose lot differs): the definition the lesson of T-619 asks for; informative_n above keeps the registered stop reading."""
    return sum(1 for x in recs if x["have"] and (x.get("knee_exposure") or 0) > 0)


def launch_line(recs: list) -> str:
    """Where the primary reference of the arms comes from: the parent row of THIS launch (D1a always; D1b only where the plan ran its own farm static parent) or a farm document of an EARLIER launch (s19, s1n)."""
    h = [x for x in recs if x["have"]]
    same = sum(1 for x in h if x.get("same_launch"))
    return "primary reference: the parent of THIS launch for %d of %d rows, a farm document of an EARLIER launch (s19 / s1n) for %d" % (same, len(h), len(h) - same)


def knee_line(recs: list) -> str:
    """One line: how many rows have a first changed knee at all and how many are informative on it."""
    n_have = [x for x in recs if x["have"]]
    with_k = sum(1 for x in n_have if x.get("first_knees"))
    return "first changed knee: %d of %d rows have a knee whose lot differs from the parent's (the others change no lot), %d informative on it (a basket of the reference opened that knee)" % (with_k, len(n_have), knee_informative_n(recs))


def d1_items(recs: list) -> list:
    """Predictions (91)-(96) by their text; an item whose documents are not all there keeps its numbers and loses its word (INCOMPLETE)."""
    a = [x for x in recs if x["part"] == "d1a_arm"]
    b = [x for x in recs if x["part"] == "d1b_arm"]
    items = []
    ctl = [x.get("ctl_vs_local") for x in a]
    inc_a = any(not x["have"] for x in a) or len(a) < EXPECT_COUNTS["d1a_arm"]
    inc_b = any(not x["have"] for x in b) or len(b) < EXPECT_COUNTS["d1b_arm"]
    n_ctl = sum(1 for c in ctl if c and c["identical"])
    it = item(91, (n_ctl >= P91_MIN) if len(ctl) == EXPECT_COUNTS["d1a_arm"] and all(ctl) else None, "%d of %d farm parents identical to their local f_ parent (bar %d)" % (n_ctl, len(ctl), P91_MIN))
    items.append(it)
    ia, na = identical_n(a), informative_n(a)
    items.append(item(92, None if inc_a else (ia == len(a) and na == len(a)), "%d of %d adaptive mdp arms identical to the farm parent, %d informative (exposure above 0)" % (ia, len(a), na),
                      ["READ ALSO ON THE FIRST CHANGED KNEE (the registered 'exposure' counts baskets deeper than the raised stop, which is not the knee where the ladder changes): " + knee_line(a)]))
    items.append(item(93, None if inc_a else ia >= P93_MIN, "%d of %d adaptive mdp arms identical to the farm parent (bar %d)" % (ia, len(a), P93_MIN)))
    ib, nb = identical_n(b), informative_n(b)
    items.append(item(94, None if inc_b else ib == P94_ALL, "%d of %d static mdp arms identical to their static parent (bar %d)" % (ib, len(b), P94_ALL)))
    items.append(item(95, None if inc_b else ib >= P95_MIN, "%d of %d static mdp arms identical (bar %d)" % (ib, len(b), P95_MIN)))
    items.append(item(96, None if inc_b else nb >= P96_MIN, "%d of %d static arms informative (bar %d)" % (nb, len(b), P96_MIN),
                      ["READ ALSO ON THE FIRST CHANGED KNEE: " + knee_line(b)]))
    for it in items:
        if it["hit"] is None:
            it["incomplete"] = True
    return items


def d1_block_lines(recs: list) -> list:
    """SEGMENTS of the differing rows: the cycles that differ (only in the reference or only in the arm) by pair x half-year of the open date, the tape-start half-year, leave-one-leg-out of the count of differing rows."""
    diff = [x for x in recs if x["have"] and not x["cmp"]["identical"]]
    L = ["SEGMENTS (a count over parents is a reference: the parents of one leg share ONE tape, 14 price paths in the S1n rows):"]
    if not diff:
        L.append("  every comparison is identical: the segments, the tape-start half-year and the blocks that carry an effect are empty")
        return L
    blocks = collections.Counter()
    for x in diff:
        for c in x["cmp"]["only_old"] + x["cmp"]["only_new"]:
            blocks[SD.block_of(x["sym"], "early", c.get("open_time"))] += 1
    total = sum(blocks.values())
    first = {}
    for (sym, _era, lab) in blocks:
        first[sym] = min(first.get(sym, lab), lab)
    start = sum(n for (sym, _era, lab), n in blocks.items() if lab == first[sym])
    L.append("  differing rows %d of %d; differing cycles %d; in the tape-start half-year of their pair: %d (share %s)" % (len(diff), len(recs), total, start, "n/a" if not total else "%.2f" % (start / float(total))))
    legs = sorted({x["sym"] for x in recs})
    L.append("  leave-one-leg-out, differing rows: all %d; %s" % (len(diff), "; ".join("without %s %d" % (s, sum(1 for x in diff if x["sym"] != s)) for s in legs)))
    top = sorted(blocks.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    L.append("  the largest blocks (pair, era, half-year): " + ", ".join("%s %s %s %d" % (k[0], k[1], k[2], n) for k, n in top))
    return L


def d1_tables(recs: list, prior: dict) -> list:
    L = []
    for part, title in (("d1a_arm", "TABLE D1a (the adaptive mdp arm of a DROPPED parent against the farm adaptive parent of this launch; second column: the local f_ parent; money as DIFFERENCES, floor and trades ratios)"),
                        ("d1b_arm", "TABLE D1b (the static mdp arm of a static-flat parent against its farm static parent: of this launch or of an earlier one, see the line below the table; second column: the local static document where one exists)")):
        sub = [x for x in recs if x["part"] == part]
        L.append(title)
        L.append("  %-7s %-12s %7s %7s %5s %9s %9s %8s %9s | %-26s | %s" % ("leg", "arm", "cyc ref", "cyc arm", "diff", "only ref", "only arm", "exposure", "knee expo", "vs local: diff / only/only", "money vs the farm parent"))
        for x in sorted(sub, key=lambda x: (x["sym"], x["arm"])):
            c, s = x["cmp"], x["second"]
            L.append("  %-7s %-12s %7s %7s %5s %9s %9s %8s %9s | %-26s | %s" % (x["sym"], x["arm"], SD.num(x["n_ref"]), SD.num(x["n_arm"]), "n/a" if c is None else c["n_differ"], "n/a" if c is None else c["n_only_old"], "n/a" if c is None else c["n_only_new"],
                                                                             SD.num(x["exposure"]), SD.num(x.get("knee_exposure")), "n/a" if s is None else "%d / %d / %d" % (s["n_differ"], s["n_only_old"], s["n_only_new"]), SD.fmt_money(x["money"])))
        by_leg = dict((s, [x for x in sub if x["sym"] == s]) for s in sorted({x["sym"] for x in sub}))
        L.append("  PER LEG (rows | identical to the primary reference | informative | arm trades): " + "; ".join(
            "%s %d | %d | %d | %s" % (s, len(g), identical_n(g), informative_n(g), SD.num(sum(x["arm_trades"] or 0 for x in g))) for s, g in by_leg.items()))
        L.append("  PER LEG on the FIRST CHANGED KNEE (rows | rows with a changed knee | informative on it): " + "; ".join(
            "%s %d | %d | %d" % (s, len(g), sum(1 for x in g if x.get("first_knees")), knee_informative_n(g)) for s, g in by_leg.items()))
        L.append("  " + knee_line(sub))
        L.append("  " + launch_line(sub))
        L.append("")
    pa, pb = prior["d1a"], prior["d1b"]
    ia = identical_n([x for x in recs if x["part"] == "d1a_arm"]) + identical_n(pa)
    ib = identical_n([x for x in recs if x["part"] == "d1b_arm"]) + identical_n(pb)
    L.append("MEASURED PAIRS INCLUDING THE EARLIER PICKS (plan s1n_cure): dropped parents identical %d of %d measured (of 9); static-flat parents identical %d of %d measured (of 36)" % (
        ia, len([x for x in recs if x["part"] == "d1a_arm" and x["have"]]) + len([x for x in pa if x["have"]]), ib, len([x for x in recs if x["part"] == "d1b_arm" and x["have"]]) + len([x for x in pb if x["have"]])))
    return L


def d1_leg_law(recs: list) -> list:
    """leg_or_law on the per-leg effect vector 'arm minus parent' in closed profit (all zero when every arm is identical): the word is printed with the number of legs that carry a non-zero effect."""
    eff = {}
    for x in recs:
        m = x["money"]
        if m["d_income"] is not None:
            eff[x["sym"]] = eff.get(x["sym"], 0.0) + m["d_income"]
    if len([v for v in eff.values() if v != 0]) < 3:
        return ["LEG OR LAW: %d of %d legs carry a non-zero income difference (the effect vector is %s): leg_or_law needs three signed legs and judges nothing here" % (len([v for v in eff.values() if v != 0]), len(eff), ", ".join("%s %+.0f" % kv for kv in sorted(eff.items())) or "empty")]
    return ["LEG OR LAW (effect = the summed income difference arm minus parent per leg):", LL.render([LL.judge(eff, material=None, name="D1 arm minus parent, income")])]


def caveats_d1() -> list:
    return ["TYPED CAVEATS:",
            "  - DEBT (owner T-616): the D1 rows run the EARLY era only (as the picks of s1n_cure did); the mid era of the 9 dropped and 36 static-flat parents has no arm document, and the S1n rows that kept 'returned' parents are not touched.",
            "  - DEBT (owner T-616): the local f_ parent documents are of 5 October, farm documents carry no core stamp; the same-launch farm parent is the primary comparator, the local parent is the second column, and a difference between the two is drift of the local document, not the lever.",
            "  - " + SD.NO_ORACLE,
            "  - %s: the parents of one leg and era share ONE tape (14 price paths in the S1n rows); an identity over 34 parents is an identity over a few price episodes, not over 34 independent markets." % BORDER,
            "  - %s: the static parents of EURCAD and USDJPY have a local static document; where this plan ran a farm static parent row the farm parent is the reference (the farm equals the local engine on the parity triples of T614_parity.txt, tree digest b7af381928b9)." % BORDER]


def render_d1(recs: list, items: list, prior: dict, info: dict) -> str:
    L = ["T-619 P6b D1: THE COMPLEMENT OF THE PLAN s1n_cure - THE 7 OTHER DROPPED PARENTS (adaptive) AND THE 34 OTHER STATIC-FLAT PARENTS (static), EARLY ERA (owner T-616)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --score d1` from the farm documents logs/t614_farm_pool/{%s,%s,s19,s1n} and the local parents of logs/t485_hist/{pool,static}, the plan logs/t619/debts2/plan_hist.json (sha256 %s) and "
         "logs/t619/plan_s1n_cure.json; script md5 %s; no engine run by the scorer." % (PROV, info["when"], SUB_D1A, SUB_D1B, info["plan_sha"], info["md5"]),
         "",
         "POPULATION. D1a = the %d dropped parents plan s1n_cure did NOT run, D1b = the %d static-flat parents it did not run (the 9 dropped are a subset of the 36 flat ones, so D1b holds the static twin of 7 dropped and of the 2 A1 parents); the earlier 2 + 2 picks "
         "were the MOST exposed parents (a selected subset), this population is the complement and is NOT selected by the lever." % (EXPECT_COUNTS["d1a_arm"], EXPECT_COUNTS["d1b_arm"]), ""]
    L += d1_tables(recs, prior)
    L.append("")
    L += d1_block_lines(recs)
    L.append("")
    L += d1_leg_law(recs)
    L.append("")
    L.append("PREDICTIONS (91)-(96), judged by their text:")
    for it in items:
        L.append("  (%d) %s -- %s (p %.2f)" % (it["id"], word_of_hit(it), it["text"], it["p"]))
        L.append("       " + it["value"])
        for a in it["alts"]:
            L.append("       " + a)
    L.append("")
    L += decision_d1(recs)
    L.append("")
    L += caveats_d1()
    return "\n".join(L) + "\n"


def decision_d1(recs: list) -> list:
    """The registered decision rule of D1a / D1b applied to the documents that exist (a rule whose documents are not all there is printed as pending)."""
    L = ["DECISION (D1a / D1b):"]
    for part, name, need in (("d1a_arm", "D1a", EXPECT_COUNTS["d1a_arm"]), ("d1b_arm", "D1b", EXPECT_COUNTS["d1b_arm"])):
        sub = [x for x in recs if x["part"] == part]
        have = [x for x in sub if x["have"]]
        if len(have) < need:
            L.append("  %s: PENDING - %d of %d arm rows have their documents" % (name, len(have), need))
            continue
        diff = [x for x in have if not x["cmp"]["identical"]]
        unin = [x for x in have if x["cmp"]["identical"] and not (x.get("exposure") or 0) > 0]
        drift = [x for x in have if x["cmp"]["identical"] and x.get("second") is not None and not x["second"]["identical"]]
        if not diff:
            L.append("  %s: all %d rows identical to the farm parent (%s) -> the by-construction sentence becomes MEASURED (%s); uninformative identities: %d%s" % (
                name, need, launch_line(have).replace("primary reference: ", ""), "9 of 9 dropped parents (2 + 7)" if name == "D1a" else "36 of 36 static-flat parents (2 + 34)", len(unin), (" (%s)" % ", ".join("%s %s" % (x["sym"], x["parent"]) for x in unin)) if unin else ""))
            L.append("  %s: ON THE FIRST CHANGED KNEE (the count above is the registered stop reading; this is the definition of 'informative' the lesson asks for): %d of %d rows informative -> %s" % (
                name, knee_informative_n(have), len(have), "the identity is an arithmetic check of the plan (the ladder never reaches a changed lot in these populations), NOT a test of the raised stop: 'measured' means the arm reproduces the parent where nothing is expected to change" if knee_informative_n(have) == 0 else "the identity is a test on the rows that reached the knee"))
        else:
            L.append("  %s: %d rows DIFFER from the farm parent -> COUNTEREXAMPLES, the invariance sentence is withdrawn for these rows and their legs until the core-digger names the mechanism: %s" % (
                name, len(diff), "; ".join("%s %s (%d cycles only in the parent, %d only in the arm)" % (x["sym"], x["parent"], x["cmp"]["n_only_old"], x["cmp"]["n_only_new"]) for x in diff)))
        if drift:
            L.append("  %s: %d rows are identical to the farm parent but differ from the LOCAL document: core drift of the local file, named: %s" % (name, len(drift), ", ".join("%s %s" % (x["sym"], x["parent"]) for x in drift)))
    return L


def sell_buy_split(cycles: list) -> tuple:
    return sum(1 for c in cycles if c.get("direction") == -1), sum(1 for c in cycles if c.get("direction") == 1)


def d1c_records(env: Env, rows: list) -> dict:
    """{era: record}: the fresh static noop against the S1e noop document (parity of the route), the sell-stop arm against the fresh noop (the test), the differing cycles by side and depth, the exposure of the noop, the earliest differing cycle,
    the paired money.  None documents leave the fields None."""
    out = {}
    base = env.base(D1C_SYM)
    for era in ERAS:
        noop = next((r for r in rows if r["part"] == "d1c_noop" and r["era"] == era), None)
        arm = next((r for r in rows if r["part"] == "d1c_arm" and r["era"] == era), None)
        rec = {"era": era, "have": False, "arm": arm["arm"] if arm else None}
        if noop is None or arm is None:
            out[era] = rec
            continue
        nd, np_ = doc_of_row(env, noop)
        ad, ap = doc_of_row(env, arm)
        s1e = env.read_doc(T14.farm_doc_path(arm["s1e_ref"]["sub"], D1C_SYM, arm["s1e_ref"]["arm"], *T14.era_window(era)))
        rec["have"] = nd is not None and ad is not None
        rec["noop_vs_s1e"] = SD.compare_cycles(SD.cycles_of(s1e), SD.cycles_of(nd)) if (s1e is not None and nd is not None) else None
        if rec["have"]:
            c = SD.compare_cycles(SD.cycles_of(nd), SD.cycles_of(ad))
            diff = c["only_old"] + c["only_new"]
            first = min(diff, key=lambda x: (str(x.get("open_time")), x.get("direction") or 0)) if diff else None         # rank:ok - the earliest differing cycle by open time: a position in time, not a performance ranking
            rec.update({"cmp": c, "n_noop": len(SD.cycles_of(nd)), "n_arm": len(SD.cycles_of(ad)), "diff_sell": sum(1 for x in diff if x.get("direction") == -1), "diff_buy": sum(1 for x in diff if x.get("direction") == 1),
                        "diff_deep": sum(1 for x in diff if x.get("direction") == -1 and int(x.get("levels") or 0) >= D1C_KNEE), "exposure": SD.twin_exposure(SD.cycles_of(nd), {"sell": D1C_KNEE}),
                        "deepest_sell_noop": SD.deepest(SD.cycles_of(nd), -1), "deepest_sell_arm": SD.deepest(SD.cycles_of(ad), -1), "first": first,
                        "money": SD.money_diff(env.unit_of(ap, D1C_SYM, era, base), env.unit_of(np_, D1C_SYM, era, base)), "diff_cycles": diff})
        out[era] = rec
    return out


def d1c_items(recs: dict) -> list:
    eras = [recs.get(e) or {} for e in ERAS]
    complete = all(r.get("have") for r in eras)
    items = []
    n_par = sum(1 for r in eras if r.get("noop_vs_s1e") and r["noop_vs_s1e"]["identical"])
    items.append(item(97, None if any(r.get("noop_vs_s1e") is None for r in eras) else n_par == len(ERAS), "the fresh static noop equals the S1e noop document in %d of %d eras" % (n_par, len(ERAS))))
    n_diff = sum(1 for r in eras if r.get("have") and r["cmp"]["n_differ"] > 0)
    items.append(item(98, (n_diff == len(ERAS)) if complete else None, "the sell-stop-12 arm differs from the noop in %d of %d eras (%s); sell baskets of %d or more levels in the noop: %s" % (
        n_diff, len(ERAS), ", ".join("%s %s cycles" % (r["era"], r["cmp"]["n_differ"]) for r in eras if r.get("have")), D1C_KNEE, ", ".join("%s %s" % (r["era"], r.get("exposure")) for r in eras if r.get("have")))))
    n_buy = sum(r["diff_buy"] for r in eras if r.get("have"))
    items.append(item(99, (n_buy == 0) if complete else None, "differing BUY cycles: %d (sell: %s)" % (n_buy, ", ".join("%s %d" % (r["era"], r["diff_sell"]) for r in eras if r.get("have")))))
    ok100 = [r for r in eras if r.get("have") and r["first"] is not None and r["first"].get("direction") == -1 and int(r["first"].get("levels") or 0) >= D1C_KNEE]
    items.append(item(100, (len(ok100) == len(ERAS)) if complete else None, "the earliest differing cycle is a sell basket of %d or more levels in %d of %d eras (%s)" % (
        D1C_KNEE, len(ok100), len(ERAS), "; ".join("%s: %s" % (r["era"], "no difference" if r["first"] is None else "%s %s levels %s" % ("sell" if r["first"].get("direction") == -1 else "buy", r["first"].get("levels"), str(r["first"].get("open_time"))[:10])) for r in eras if r.get("have")))))
    fl = [(r["era"], r["money"]["floor_x"]) for r in eras if r.get("have") and r["money"]["floor_x"] is not None]
    items.append(item(101, (len(fl) == len(ERAS) and all(x > 1.0 + EPS for _e, x in fl)) if complete else None, "floor of the arm over the noop's: %s" % (", ".join("%s x%.3f" % kv for kv in fl) or "n/a")))
    for it in items:
        if it["hit"] is None:
            it["incomplete"] = True
    return items


def render_d1c(recs: dict, items: list, info: dict) -> str:
    L = ["T-619 P6b D1c: THE STATIC CHAMPION TWIN OF %s ON A HISTORY ERA WITH THE SELL STOP 9 -> 12 (owner T-616; the knee-11 arithmetic of the static ladder)" % D1C_SYM,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --score d1` from the farm documents logs/t614_farm_pool/{%s,s1e}; plan logs/t619/debts2/plan_hist.json (sha256 %s); script md5 %s; no engine run by the scorer." % (PROV, info["when"], SUB_D1C, info["plan_sha"], info["md5"]),
         "",
         "TABLE D1c (per era: the arm against the fresh static noop of the same launch; money as DIFFERENCES, floor and trades ratios; the first changed knee of the static sell ladder is %d)" % D1C_KNEE,
         "  %-5s %6s %6s %5s %9s %9s %8s %9s %10s | %s" % ("era", "cyc n", "cyc a", "diff", "sell/buy", "deep>=11", "exposure", "deepest s", "first diff", "money (arm minus noop)")]
    for e in ERAS:
        r = recs.get(e) or {}
        if not r.get("have"):
            L.append("  %-5s documents missing" % e)
            continue
        f = r["first"]
        L.append("  %-5s %6d %6d %5d %4d/%-4d %9d %8d %4d->%-4d %10s | %s" % (e, r["n_noop"], r["n_arm"], r["cmp"]["n_differ"], r["diff_sell"], r["diff_buy"], r["diff_deep"], r["exposure"], r["deepest_sell_noop"], r["deepest_sell_arm"],
                                                                       "-" if f is None else "%s %s" % ("S" if f.get("direction") == -1 else "B", str(f.get("open_time"))[:10]), SD.fmt_money(r["money"])))
        if r.get("noop_vs_s1e") is not None:
            L.append("        fresh noop against the S1e noop document: %d positions differ (%s)" % (r["noop_vs_s1e"]["n_differ"], "identical" if r["noop_vs_s1e"]["identical"] else "NOT identical"))
    L.append("")
    allc = [c for e in ERAS for c in ((recs.get(e) or {}).get("diff_cycles") or [])]
    if allc:
        blocks = collections.Counter(SD.block_of(D1C_SYM, "early", c.get("open_time"))[2] for c in allc)
        L.append("SEGMENTS: %d differing cycles in %d half-year blocks of the open date; the largest: %s; the tape-start half-years carry %d of them" % (
            len(allc), len(blocks), ", ".join("%s %d" % kv for kv in sorted(blocks.items(), key=lambda kv: (-kv[1], kv[0]))[:5]), sum(1 for c in allc if str(c.get("open_time"))[:7] in ("2010-05", "2010-06", "2015-01", "2015-02", "2015-03", "2015-04", "2015-05", "2015-06"))))
    L.append("LEG OR LAW: one leg (%s), two eras: leg_or_law judges nothing here; the unit of evidence is the leg and the leg has two eras on two price paths." % D1C_SYM)
    L.append("")
    L.append("PREDICTIONS (97)-(101), judged by their text:")
    for it in items:
        L.append("  (%d) %s -- %s (p %.2f)" % (it["id"], word_of_hit(it), it["text"], it["p"]))
        L.append("       " + it["value"])
    L.append("")
    L += decision_d1c(recs)
    L.append("")
    L += ["TYPED CAVEATS:",
          "  - DEBT (owner T-616): this is ONE leg: the static ladder of the other six champions is flat under +3 by arithmetic and is covered only by the D1b rows of the parents, not by a champion run.",
          "  - " + SD.NO_ORACLE,
          "  - %s: the history documents are per_side (the sides are independent), the ladder is tested on 2 price paths of one pair; the sell baskets of 11 or more levels are 3 (early) and 7 (mid) in the noop documents read before the predictions." % BORDER]
    return "\n".join(L) + "\n"


def decision_d1c(recs: dict) -> list:
    L = ["DECISION (D1c):"]
    eras = [recs.get(e) or {} for e in ERAS]
    if not all(r.get("have") for r in eras):
        return L + ["  PENDING - %d of %d eras have both documents" % (sum(1 for r in eras if r.get("have")), len(ERAS))]
    expo = sum(r["exposure"] for r in eras)
    diff = sum(r["cmp"]["n_differ"] for r in eras)
    buy = sum(r["diff_buy"] for r in eras)
    if expo == 0 and diff == 0:
        L.append("  UNINFORMATIVE: the noop documents hold no sell basket of %d levels or more (REACH, as on OUR tape); the arithmetic is still untested" % D1C_KNEE)
    elif diff == 0:
        L.append("  the arm is IDENTICAL to the noop although the noop holds %d sell baskets of %d or more levels -> the ladder arithmetic is WRONG for the engine path: the static-route statement about the champions is withdrawn" % (expo, D1C_KNEE))
    else:
        L.append("  the arm DIFFERS from the noop in %d cycles (%d exposed sell baskets) -> the ladder arithmetic is CONFIRMED at the knee it names ('%s sell is not flat on the static route' stops being an arithmetic statement)" % (diff, expo, D1C_SYM))
    if buy:
        L.append("  %d BUY cycles differ: the sides of the history document are not independent (named, to the core-digger)" % buy)
    return L


# ============================================================================== D2: the 13 swap-off re-runs against the saved documents

def d2_records(env: Env, rows: list) -> list:
    """One record per swap-off cell: the re-run against the saved document of 03.10 (cycle lists), the weak side by t508 side_facts of both, the closed income by side, the paired money.  The cell already re-run in T-619 p1 (USDCAD early, sub t590h)
    is added as a record of its own."""
    recs = []
    cells = [(r, farm_doc(r), os.path.join(ROOT, r["old"])) for r in rows if r["part"] == "d2"]
    prior_p = T14.farm_doc_path(SD.SUB_C, SD.C_PARITY[0], "", *T14.era_window(SD.C_PARITY[1]))
    cells.append(({"sym": SD.C_PARITY[0], "era": SD.C_PARITY[1], "arm": "", "prior": True}, prior_p, SD.swap0_path(*SD.C_PARITY)))
    for r, new_p, old_p in cells:
        new, old = env.read_doc(new_p), env.read_doc(old_p)
        rec = {"sym": r["sym"], "era": r["era"], "prior": bool(r.get("prior")), "have": new is not None and old is not None, "cmp": None, "weak_old": None, "weak_new": None}
        if rec["have"]:
            a, b = SD.window_epochs_of(r["era"])
            so, sn = SD.side_row(old, a, b), SD.side_row(new, a, b)
            base = env.base(r["sym"])
            rec.update({"cmp": SD.compare_cycles(SD.cycles_of(old), SD.cycles_of(new)), "n_old": len(SD.cycles_of(old)), "n_new": len(SD.cycles_of(new)), "old_row": so, "new_row": sn,
                        "weak_old": (so or {}).get("weak"), "weak_new": (sn or {}).get("weak"),
                        "money": SD.money_diff(env.unit_of(new_p, r["sym"], r["era"], base), env.unit_of(old_p, r["sym"], r["era"], base))})
        recs.append(rec)
    return recs


def d2_margin(x: dict):
    """The margin of the weak side without swap in percent: |closed income buy - closed income sell| / (|buy| + |sell|) of the NEW document; None without the two incomes."""
    n = x.get("new_row") or {}
    b, s = n.get("inc_buy"), n.get("inc_sell")
    if b is None or s is None or abs(b) + abs(s) <= 0:
        return None
    return 100.0 * abs(b - s) / (abs(b) + abs(s))


def d2_edge_cells(recs: list, k: int = 3) -> list:
    """The k cells (of the 13 new re-runs) with the smallest margin of the weak side, smallest first: [(sym, era, margin percent)]."""
    m = [(d2_margin(x), x["sym"], x["era"]) for x in recs if x["have"] and not x["prior"] and d2_margin(x) is not None]
    return [(s, e_, mg) for mg, s, e_ in sorted(m)[:k]]


def d2_persistence(recs: list) -> dict:
    """The persistence of the weak side without swap over early + mid for the pairs that have both cells, once with the SAVED documents and once with the NEW ones (the exact permutation p of t585 through SD.constant_table)."""
    old, new = {}, {}
    for x in recs:
        if x["have"]:
            old.setdefault(x["sym"], {})[x["era"]] = x["weak_old"]
            new.setdefault(x["sym"], {})[x["era"]] = x["weak_new"]
    tab = lambda d: dict((s, [v.get("early"), v.get("mid")]) for s, v in d.items())            # noqa: E731
    return {"saved": SD.constant_table(tab(old), 2), "new": SD.constant_table(tab(new), 2)}


def d2_items(recs: list) -> list:
    new = [x for x in recs if not x["prior"]]
    complete = len(new) == EXPECT_COUNTS["d2"] and all(x["have"] for x in new)
    ident = sum(1 for x in new if x["have"] and x["cmp"]["identical"])
    items = [item(102, (ident == P102_ALL) if complete else None, "%d of %d re-runs identical to the saved document (bar %d)" % (ident, len(new), P102_ALL)),
             item(103, (ident >= P103_MIN) if complete else None, "%d of %d re-runs identical (bar %d)" % (ident, len(new), P103_MIN))]
    moved = [x for x in new if x["have"] and x["weak_old"] != x["weak_new"]]
    edge = [x for x in new if x["have"] and (x["sym"], x["era"]) in (("GBPCHF", "mid"), ("GBPCAD", "mid"))]
    byd = d2_edge_cells(recs)
    items.append(item(104, (not moved) if complete else None, "the weak side moves in %d cells (%s); the edge cells GBPCHF mid / GBPCAD mid named in the prediction: %s" % (
        len(moved), ", ".join("%s %s %s -> %s" % (x["sym"], x["era"], x["weak_old"], x["weak_new"]) for x in moved) or "none", ", ".join("%s %s %s -> %s" % (x["sym"], x["era"], x["weak_old"], x["weak_new"]) for x in edge) or "n/a"),
        ["THE EDGE CELLS BY THE DATA (the smallest margin of the weak side, |buy - sell| / (|buy| + |sell|) of the closed incomes, new documents): " + (", ".join("%s %s %.1f percent (%s -> %s)" % (s, e_, mg, next(x["weak_old"] for x in recs if x["sym"] == s and x["era"] == e_ and not x["prior"]), next(x["weak_new"] for x in recs if x["sym"] == s and x["era"] == e_ and not x["prior"])) for s, e_, mg in byd) or "n/a"),
         "the two cells the prediction names have margins " + (", ".join("%s %s %.1f percent" % (x["sym"], x["era"], d2_margin(x)) for x in edge if d2_margin(x) is not None) or "n/a") + ": they are not the cells closest to a flip"]))
    for it in items:
        if it["hit"] is None:
            it["incomplete"] = True
    return items


def decision_d2(recs: list) -> list:
    new = [x for x in recs if not x["prior"]]
    if len(new) < EXPECT_COUNTS["d2"] or not all(x["have"] for x in new):
        return ["DECISION (D2): PENDING - %d of %d re-runs have their documents" % (sum(1 for x in new if x["have"]), EXPECT_COUNTS["d2"])]
    ident = [x for x in new if x["cmp"]["identical"]]
    diff = [x for x in new if not x["cmp"]["identical"]]
    moved = [x for x in new if x["weak_old"] != x["weak_new"]]
    per = d2_persistence(recs)
    if len(ident) == len(new):
        L = ["DECISION (D2): all %d re-runs identical to the saved documents -> the saved swap-off documents of 03.10 stand and the T-619.3 weak-side table stands; the DEBT (T-590, 13 of 14 documents not re-run) is CLOSED" % len(new)]
    elif len(ident) >= P103_MIN:
        L = ["DECISION (D2): %d of %d identical; the %d differing cells are NAMED: %s -> %s" % (len(ident), len(new), len(diff), ", ".join("%s %s (%d cycles only in the saved one, %d only in the re-run)" % (x["sym"], x["era"], x["cmp"]["n_only_old"], x["cmp"]["n_only_new"]) for x in diff),
                                                                                              "no weak side moves: the table stands with the cells named" if not moved else "weak side moves in %s: the T-619.3 table is restated on the new documents for these cells" % ", ".join("%s %s" % (x["sym"], x["era"]) for x in moved))]
    else:
        L = ["DECISION (D2): only %d of %d identical -> the saved swap-off world is not the current core's: the persistence count is recomputed from the 14 new documents (below) and the saved ones are labelled old" % (len(ident), len(new))]
    L.append("  persistence of the no-swap weak side, early + mid: saved documents %d of %d pairs constant (p %s, flips %s); new documents %d of %d (p %s, flips %s)" % (
        per["saved"]["const"], per["saved"]["n"], _f(per["saved"]["p"], "%.4f"), per["saved"]["flips"] or "none", per["new"]["const"], per["new"]["n"], _f(per["new"]["p"], "%.4f"), per["new"]["flips"] or "none"))
    return L


def render_d2(recs: list, items: list, info: dict) -> str:
    L = ["T-619 P6b D2: THE 13 SAVED SWAP-OFF DOCUMENTS OF 03.10 RE-RUN ON THE CURRENT CORE (owner T-590; the weak side of a pair without swap)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --score d2` from the farm documents logs/t614_farm_pool/{%s,%s} and the saved documents logs/t485_hist_swap0/common; plan logs/t619/debts2/plan_hist.json (sha256 %s); script md5 %s; no engine run by the scorer." % (
             PROV, info["when"], SUB_D2, SD.SUB_C, info["plan_sha"], info["md5"]),
         "",
         "TABLE D2 (per pair and era: the re-run against the saved swap-off document; the weak side = the side with the smaller CLOSED income of the era window, t508 side_facts; money as DIFFERENCES new minus saved, floor and trades ratios)",
         "  %-7s %-5s %6s %6s %5s %9s %9s | %-5s %-5s | %11s %11s %11s %11s %9s | %s" % ("pair", "era", "cyc sv", "cyc nw", "diff", "only sv", "only nw", "weak", "weak", "buy sv", "sell sv", "buy nw", "sell nw", "margin %", "money (new minus saved)")]
    for x in sorted(recs, key=lambda x: (x["sym"], ERAS.index(x["era"]))):
        if not x["have"]:
            L.append("  %-7s %-5s documents missing%s" % (x["sym"], x["era"], " (earlier re-run)" if x["prior"] else ""))
            continue
        c, o, n = x["cmp"], x["old_row"] or {}, x["new_row"] or {}
        L.append("  %-7s %-5s %6d %6d %5d %9d %9d | %-5s %-5s | %11.0f %11.0f %11.0f %11.0f %9s | %s%s" % (x["sym"], x["era"], x["n_old"], x["n_new"], c["n_differ"], c["n_only_old"], c["n_only_new"], x["weak_old"] or "-", x["weak_new"] or "-",
                                                                                              o.get("inc_buy", 0.0), o.get("inc_sell", 0.0), n.get("inc_buy", 0.0), n.get("inc_sell", 0.0), _f(d2_margin(x), "%.1f"), SD.fmt_money(x["money"]), "  (earlier re-run, T-619 p1)" if x["prior"] else ""))
    L.append("  PER PAIR (cells identical of the cells present): " + "; ".join("%s %d of %d" % (s, sum(1 for x in recs if x["sym"] == s and x["have"] and x["cmp"]["identical"]), sum(1 for x in recs if x["sym"] == s and x["have"])) for s in sorted({x["sym"] for x in recs})))
    diff = [x for x in recs if x["have"] and not x["cmp"]["identical"]]
    if diff:
        blocks = collections.Counter()
        for x in diff:
            for c in x["cmp"]["only_old"] + x["cmp"]["only_new"]:
                blocks[SD.block_of(x["sym"], x["era"], c.get("open_time"))] += 1
        L.append("SEGMENTS: differing cycles by pair x era x half-year of the open date: " + ", ".join("%s %s %s %d" % (k[0], k[1], k[2], n) for k, n in sorted(blocks.items(), key=lambda kv: (-kv[1], kv[0]))[:6]))
        L.append("  leave-one-pair-out, differing cells: all %d; %s" % (len(diff), "; ".join("without %s %d" % (s, sum(1 for x in diff if x["sym"] != s)) for s in sorted({x["sym"] for x in recs}))))
    else:
        L.append("SEGMENTS: every comparison is identical: the segments are empty")
    L.append("LEG OR LAW: the effect of a leg here is a count of differing cycles; with every cell identical there is no signed effect to judge")
    L.append("")
    L.append("PREDICTIONS (102)-(104), judged by their text:")
    for it in items:
        L.append("  (%d) %s -- %s (p %.2f)" % (it["id"], word_of_hit(it), it["text"], it["p"]))
        L.append("       " + it["value"])
        for a_ in it["alts"]:
            L.append("       " + a_)
    L.append("")
    L += decision_d2(recs)
    L.append("")
    L += ["TYPED CAVEATS:",
          "  - %s: the swap-off arm is the optimistic BOUND (T-532): rates were not zero and the broker adds a markup; only the SIGN of the swap is removed, not its history." % BORDER,
          "  - DEBT (owner T-590): the ours-era cards of T-619.3 (run_catalog/T619_NOSWAP) run on the job server, not on the history path; their agreement with the history path is the parity of the swap-off route (USDCAD early) and this table.",
          "  - " + SD.NO_ORACLE,
          "  - %s: the 7 pairs share currencies and each pair-era cell is one price path: the 14 cells are 14 price paths of 7 pairs that share currencies, a count over them is anti-conservative." % BORDER]
    return "\n".join(L) + "\n"


# ============================================================================== D3a / D3b: the parent re-runs and the static twin of cap05

DONE_RR = (("NZDUSD", "pool_bb2b66d3"),)           # the CHAMP re-run that exists since the mini-run of cap05 (1649 of 1649 cycles identical to the pool card)


def rr_records(env: Env, plan: dict, tier: str) -> list:
    """One record per re-run row of a tier: the re-run card against the pool card of the parent (cycle lists by position, the share that differs), both cores, the run seconds and the peak memory."""
    out = []
    for r in plan["rows"]:
        if r["tier"] != "rerun":
            continue
        rr = env.cp.arm_card(r["catalog"], r["arm"])
        pool = env.cp.parent_card(r["sym"], r["side"], r["parent"])
        rec = {"sym": r["sym"], "parent": r["parent"], "tier": tier, "have": rr is not None and pool is not None, "done_before": (r["sym"], r["parent"]) in DONE_RR}
        if rec["have"]:
            st = CP.cycle_stats((rr.get("payload") or {}).get("cycles") or [], (pool.get("payload") or {}).get("cycles") or [])
            rec.update({"stats": st, "core_rr": CP.core_of_card(rr), "core_pool": CP.core_of_card(pool), "sec": (rr.get("payload") or {}).get("total_seconds"), "mem": (rr.get("payload") or {}).get("peak_memory_mb")})
        out.append(rec)
    return out


def cells_of_plan(env: Env, plan: dict, use_rerun: bool, tiers=("champ",), machine=None) -> list:
    """The cap05 cells (t619_clean_pairs.collect_cap) of the arms of `tiers`, with the parent = the RE-RUN card where one exists and `use_rerun`, else the pool card."""
    rows = [r for r in plan["rows"] if (r["tier"] in tiers) or (use_rerun and r["tier"] == "rerun")]
    return CP.collect_cap(env.cp, dict(plan, rows=rows), machine)["cells"]


def lost_n(cells: list) -> int:
    return sum(1 for c in CP.champ_of(cells) if c["word"] == CP.LOST_EN)


def d3a_items(recs_c: list, recs_r: list, cells_pool: list, cells_rr: list, rand_pool: list, rand_rr: list) -> list:
    new_c = [x for x in recs_c if not x["done_before"]]
    complete = len(new_c) == 9 and all(x["have"] for x in new_c)
    within = sum(1 for x in new_c if x["have"] and x["stats"]["share"] <= DRIFT_BAR)
    ident = sum(1 for x in new_c if x["have"] and x["stats"]["n_differ"] == 0)
    items = [item(105, (within >= P105_MIN) if complete else None, "%d of %d new CHAMP re-runs within %.0f percent of their pool card (bar %d)" % (within, len(new_c), 100 * DRIFT_BAR, P105_MIN)),
             item(106, (ident == len(new_c)) if complete else None, "%d of %d new CHAMP re-runs identical to their pool card" % (ident, len(new_c)))]
    lp, lr = lost_n(cells_pool), lost_n(cells_rr)
    items.append(item(107, (P107_LO <= lr <= P107_HI) if (complete and len(CP.champ_of(cells_rr)) == 10) else None, "CHAMP cells where the ARM LOSES: %d with the pool parents, %d with the re-run parents (bar %d..%d; the registered count is 8)" % (lp, lr, P107_LO, P107_HI)))
    rr_ok = [x for x in recs_r if x["have"]]
    r_in = sum(1 for x in rr_ok if x["stats"]["share"] <= DRIFT_BAR)
    items.append(item(108, (r_in >= P108_MIN) if len(rr_ok) == 25 else None, "%d of %d RAND re-runs within %.0f percent of their pool card (bar %d)" % (r_in, len(rr_ok), 100 * DRIFT_BAR, P108_MIN)))
    agree, cmp_, rows = sign_agreement(rand_pool, rand_rr)
    items.append(item(109, (agree >= P109_MIN) if (len(rr_ok) == 25 and cmp_ == 10) else None, "the RAND median keeps its sign in %d of %d leg-half cells (bar %d)" % (agree, cmp_, P109_MIN), ["%s %s: pool %+.3f, re-run %+.3f%s" % (s, h.upper(), a, b, "" if ok else "  SIGN CHANGES") for s, h, a, b, ok in rows]))
    for it in items:
        if it["hit"] is None:
            it["incomplete"] = True
    return items


def sign_agreement(rand_a: list, rand_b: list) -> tuple:
    """(agree, compared, rows): for every (leg, judged half) the median change of income per capital of the RAND cells in two readings, same sign (zero is a sign of its own)."""
    rows = []
    for s in sorted({c["sym"] for c in rand_a} | {c["sym"] for c in rand_b}):
        for h in ("a", "b"):
            xa = [CP.d_ipc(c) for c in rand_a if c["sym"] == s and c["judged"] == h and c["valid"]]
            xb = [CP.d_ipc(c) for c in rand_b if c["sym"] == s and c["judged"] == h and c["valid"]]
            if xa and xb:
                ma, mb = CP.median(xa), CP.median(xb)
                rows.append((s, h, ma, mb, CP.sgn(ma) == CP.sgn(mb)))
    return sum(1 for r in rows if r[4]), len(rows), rows


def decision_d3a(recs_c: list, cells_pool: list, cells_rr: list) -> list:
    new_c = [x for x in recs_c if not x["done_before"]]
    if len(new_c) < 9 or not all(x["have"] for x in new_c):
        return ["DECISION (D3a): PENDING - %d of 9 new CHAMP re-runs have their cards" % sum(1 for x in new_c if x["have"])]
    far = [x for x in new_c if x["stats"]["share"] > DRIFT_BAR]
    lr = lost_n(cells_rr)
    if not far:
        return ["DECISION (D3a): the 9 new CHAMP re-runs are within %.0f percent of their pool card -> the DEBT 'parent core drift' is CURED for the CHAMP parents and T-619.6 stands as registered (lost %d of 10 with the re-run parents, 8 registered)" % (100 * DRIFT_BAR, lr)]
    rule = "6 or more lost: T-479.1 STANDS" if lr >= 6 else ("exactly 5 lost: a property of the window, " + BORDER if lr == 5 else "4 or fewer lost: T-479.1 WITHDRAWN for the legs where the arm did not lose")
    return ["DECISION (D3a): %d CHAMP re-runs beyond %.0f percent of the pool card (%s) -> the CHAMP cells are re-scored with the re-run card as the parent; the registered rule on the new lost count %d of 10 (pool parents: %d): %s" % (
        len(far), 100 * DRIFT_BAR, ", ".join("%s %s %.2f percent" % (x["sym"], x["parent"], 100 * x["stats"]["share"]) for x in far), lr, lost_n(cells_pool), rule)]


def render_d3a(recs_c: list, recs_r: list, items: list, cells_pool: list, cells_rr: list, info: dict) -> str:
    L = ["T-619 P6b D3a: THE PARENT RE-RUNS OF cap05 ON THE CURRENT CORE (owner T-495; the pool parents are on core %s, the arms on %s)" % (CP.POOL_CORE, EXPECT_CORE),
         "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --score d3a` from the cards run_catalog/T619_CAP05_*/ (re-runs rr_*, arms c05_*) and run_catalog/T274_POOL_*_PAD0p30 (parents); plan logs/t619/debts2/plan_d3a_champ.json (sha256 %s); script md5 %s; no engine run by the scorer." % (
             PROV, info["when"], info["plan_sha"], info["md5"]),
         "",
         "THE COUNT: the brief said 8 CHAMP parents without a re-run; the plan cap05 has 10 CHAMP picks with 10 stage-3 rows and ONE re-run exists (NZDUSD pool_bb2b66d3, 1649 of 1649 cycles): the missing CHAMP re-runs are 9. EURGBP pool_1de6c603 is a RAND parent (its evidence, 232 of 232, is an arm equal to its parent, not a parent re-run).",
         "",
         "TABLE D3a-1 (per leg: the re-run card against the pool card of the same parent, cycle lists by position)",
         "  %-7s %-6s %-14s %-5s %7s %7s %6s %8s  %-9s %-9s %8s %8s" % ("leg", "tier", "parent", "new", "cyc rr", "cyc pool", "diff", "share %", "core rr", "core pool", "sec", "peak MB")]
    for x in sorted(recs_c + recs_r, key=lambda x: (x["sym"], x["tier"] != "champ", x["parent"])):
        if not x["have"]:
            L.append("  %-7s %-6s %-14s %-5s card missing" % (x["sym"], x["tier"], x["parent"], "no" if x["done_before"] else "yes"))
            continue
        st = x["stats"]
        L.append("  %-7s %-6s %-14s %-5s %7d %7d %6d %8.2f  %-9s %-9s %8s %8s" % (x["sym"], x["tier"], x["parent"], "no" if x["done_before"] else "yes", st["n_a"], st["n_b"], st["n_differ"], 100.0 * st["share"], x["core_rr"], x["core_pool"], _f(x["sec"], "%.0f"), _f(x["mem"], "%.0f")))
    legs = sorted({x["sym"] for x in recs_c})
    L.append("  PER LEG (CHAMP re-runs within %.0f percent | present): " % (100 * DRIFT_BAR) + "; ".join("%s %d | %d" % (s, sum(1 for x in recs_c if x["sym"] == s and x["have"] and x["stats"]["share"] <= DRIFT_BAR), sum(1 for x in recs_c if x["sym"] == s and x["have"])) for s in legs))
    L += ["", "TABLE D3a-2 (the 10 CHAMP cells: the word of the ARM with the POOL parent and with the RE-RUN parent; income per capital p -> a; the primary reading is the piggy income per capital, T-449 band)",
          "  %-7s %-6s %-14s | %-26s %-6s | %-26s %-6s | %s" % ("leg", "judged", "parent", "pool parent: p -> a", "word", "re-run parent: p -> a", "word", "d closed / d end mark (re-run reading)")]
    pool_by = dict(((c["sym"], c["judged"]), c) for c in CP.champ_of(cells_pool))
    for c in sorted(CP.champ_of(cells_rr), key=lambda c: (c["sym"], c["judged"])):
        p = pool_by.get((c["sym"], c["judged"]))
        L.append("  %-7s %-6s %-14s | %9.3f -> %-13.3f %-6s | %9.3f -> %-13.3f %-6s | %+.0f / %+.0f%s" % (c["sym"], c["judged"].upper() + "/" + c["dir"], c["parent"], p["p_ipc"] if p else float("nan"), p["a_ipc"] if p else float("nan"), p["word"] if p else "-",
                                                                                                         c["p_ipc"], c["a_ipc"], c["word"], c["d_closed"], c["d_mark"], "  (par_src %s)" % c.get("par_src")))
    L.append("  LOST counts: pool parents %d of %d, re-run parents %d of %d" % (lost_n(cells_pool), len(CP.champ_of(cells_pool)), lost_n(cells_rr), len(CP.champ_of(cells_rr))))
    L.append("")
    L += CP.table_liq(CP.champ_of(cells_rr))
    L.append("")
    L.append("PREDICTIONS (105)-(109), judged by their text:")
    for it in items:
        L.append("  (%d) %s -- %s (p %.2f)" % (it["id"], word_of_hit(it), it["text"], it["p"]))
        L.append("       " + it["value"])
        for a in it["alts"]:
            L.append("       " + a)
    L.append("")
    L += decision_d3a(recs_c, cells_pool, cells_rr)
    L.append("")
    L += ["TYPED CAVEATS:",
          "  - DEBT (owner T-495): the RAND parents (25) are the reading of 4 of 5 legs (the pre-check forbids ranking there); their re-runs are the separate plan d3a_rand and items (108) (109) are scored only when it ran.",
          "  - DEBT (owner T-495): the pool is on the ADAPTIVE route while the live bots run STATIC: the static twin is plan d3b.",
          "  - %s: the five pool legs come from ONE tape of 4.1 years; %s" % (BORDER, NAV_CUT_TEXT),
          swap_debt(CP.champ_of(cells_rr)),
          "  - " + SD.NO_ORACLE]
    return "\n".join(L) + "\n"


def one_list_share(arm_cycles: list, par_cycles: list) -> float:
    """The share of cycles present in ONE list only (the multiset difference both ways over the cycles of both lists): a cycle inserted early moves every later position, so the share of differing POSITIONS (cycle_stats) is inflated; this one is not."""
    c = SD.compare_cycles(par_cycles, arm_cycles)
    return (c["n_only_old"] + c["n_only_new"]) / float(max(len(arm_cycles) + len(par_cycles), 1))


def one_list_line(bite: dict) -> str:
    """One line over the arms: the range of the one-list share and the number of arms at or above the 1 percent bar (the bar of prediction (110), read on the cleaner measure)."""
    v = sorted(s["one_list"] for s in bite.values() if s.get("one_list") is not None)
    if not v:
        return "share of cycles present in one list only: n/a"
    return "share of cycles present in one list only (cleaner than positions): %d of %d arms at or above %.0f percent, range %.1f to %.1f percent" % (sum(1 for x in v if x >= MINI_MIN_DIFF), len(v), 100 * MINI_MIN_DIFF, 100 * v[0], 100 * v[-1])


def d3b_cells(env: Env, plan: dict, tiers=("champ",), machine=None) -> tuple:
    """(cells, missing, bite): the cells of every static arm that has both cards (arm card against the static PARENT card on the half each direction judges), the rows without cards, and per pair the share of cycle positions where the arm differs from its static parent."""
    cells, missing, bite = [], [], {}
    by = dict(((r["sym"], r["parent"], r["role"]), r) for r in plan["rows"])
    for r in plan["rows"]:
        if r["role"] != "sarm" or r["tier"] not in tiers:
            continue
        pr = by[(r["sym"], r["parent"], "sparent")]
        arm, par = env.cps.arm_card(r["catalog"], r["arm"]), env.cps.arm_card(pr["catalog"], pr["arm"])
        if arm is None or par is None:
            missing.append(r)
            continue
        cells += CP.make_cells(r["sym"], r["side"], r["tier"], r["dirs"], r["parent"], par, arm, machine, {"par_src": "static"})
        ac, pc = (arm.get("payload") or {}).get("cycles") or [], (par.get("payload") or {}).get("cycles") or []
        bite[(r["sym"], r["parent"])] = dict(CP.cycle_stats(ac, pc), one_list=one_list_share(ac, pc))
    return cells, missing, bite


def d3b_items(champ_s: list, champ_a: list, bite: dict) -> list:
    complete = len(champ_s) == 10 and len(bite) == 10
    items = []
    n_bite = sum(1 for s in bite.values() if s["share"] >= MINI_MIN_DIFF)
    items.append(item(110, (n_bite >= P110_MIN) if complete else None, "%d of %d static arms differ from their static parent in at least %.0f percent of the cycle positions (bar %d)" % (n_bite, len(bite), 100 * MINI_MIN_DIFF, P110_MIN),
                      ["READ ALSO on the cycles present in one list only (positions shift after an inserted cycle): " + one_list_line(bite)]))
    lost = lost_n(champ_s)
    items.append(item(111, (lost >= P111_MIN) if complete else None, "static ARM LOSES (piggy income per capital) in %d of %d CHAMP cells (bar %d; adaptive %d)" % (lost, len(champ_s), P111_MIN, lost_n(champ_a))))
    down = sum(1 for c in champ_s if c["a_income"] < c["p_income"])
    items.append(item(112, (down >= P112_MIN) if complete else None, "NAV income of the static arm below its static parent's in %d of %d CHAMP cells (bar %d)" % (down, len(champ_s), P112_MIN)))
    adap = dict(((c["sym"], c["judged"]), c["word"]) for c in champ_a)
    same = sum(1 for c in champ_s if adap.get((c["sym"], c["judged"])) == c["word"])
    items.append(item(113, (same >= P113_MIN) if complete else None, "the static word equals the adaptive word in %d of %d CHAMP cells (bar %d)" % (same, len(champ_s), P113_MIN), ["%s %s: static %s, adaptive %s" % (c["sym"], c["judged"].upper(), c["word"], adap.get((c["sym"], c["judged"]), "-")) for c in sorted(champ_s, key=lambda c: (c["sym"], c["judged"]))]))
    for it in items:
        if it["hit"] is None:
            it["incomplete"] = True
    return items


def decision_d3b(champ_s: list, champ_a: list) -> list:
    if len(champ_s) < 10:
        return ["DECISION (D3b): PENDING - %d of 10 static CHAMP cells are scored" % len(champ_s)]
    ls, la = lost_n(champ_s), lost_n(champ_a)
    if ls >= 6:
        rule = "the adaptive cap result TRANSFERS to the live (static) route: T-619.6 reads the same on both routes"
    elif ls == 5:
        rule = "a property of the WINDOW (%s, one tape, five legs): neither route decides" % BORDER
    else:
        rule = "the adaptive result does NOT transfer: T-619.6 is restated as 'a property of the adaptive route' and the lot-cap family stays OPEN on the live route (no runs are designed by this outcome)"
    return ["DECISION (D3b): the static ARM LOSES in %d of 10 CHAMP cells (adaptive %d of 10) -> %s" % (ls, la, rule)]


def table_d3b(champ_s: list, champ_a: list, bite: dict, plan: dict) -> list:
    adap = dict(((c["sym"], c["judged"]), c) for c in champ_a)
    knees = dict(((r["sym"], r["parent"]), r["static_knee"]) for r in plan["rows"] if r["role"] == "sarm")
    L = ["TABLE D3b (the 10 CHAMP cells on the STATIC route, leg first; the arm = max_lot_base x%.1f + use_adx_gate False against the static parent twin, judged on the OTHER half; fwd = select A judge B, back = select B judge A)" % CP.CAP_K,
         "  %-7s %-6s %-14s | %-24s %-6s | %-6s | %-11s %-11s %-13s %-9s | %-21s | %-10s %-8s %s" % ("leg", "judged", "parent", "income/capital p -> a", "word", "adapt", "d closed", "d end mark", "floor p -> a", "trades", "capital p -> a", "bite % pos", "1-list %", "static knee b/s")]
    for c in sorted(champ_s, key=lambda c: (c["sym"], c["judged"])):
        a = adap.get((c["sym"], c["judged"]))
        b = bite.get((c["sym"], c["parent"]))
        k = knees.get((c["sym"], c["parent"])) or {}
        L.append("  %-7s %-6s %-14s | %8.3f -> %-12.3f %-6s | %-6s | %+11.0f %+11.0f %6.0f -> %-6.0f %4d -> %-4d | %8.0f -> %-10.0f | %-10s %-8s %s/%s" % (
            c["sym"], c["judged"].upper() + "/" + c["dir"], c["parent"], c["p_ipc"], c["a_ipc"], c["word"], a["word"] if a else "-", c["d_closed"], c["d_mark"], c["p_floor"], c["a_floor"], c["p_trades"], c["a_trades"], c["p_cap"], c["a_cap"],
            "n/a" if not b else "%.2f" % (100.0 * b["share"]), "n/a" if not b or b.get("one_list") is None else "%.2f" % (100.0 * b["one_list"]), k.get("buy"), k.get("sell")))
    L.append("  " + one_list_line(bite))
    return L


def leg_law_d3b_lines(champ_s: list, champ_a: list) -> list:
    """LEG OR LAW of the static and the adaptive route in income-per-capital UNITS (arm minus parent; the percent of a possibly negative or tiny parent explodes), one material threshold from the typical |parent| of both routes; the percent reading is kept as a reference."""
    ce, _r1 = CP.leg_effects_cap_ipc(champ_s, [])
    ca, _r2 = CP.leg_effects_cap_ipc(champ_a, [])
    mat = CP.material_ipc(champ_s, champ_a)
    n = max(len(ce), len(ca))
    L = ["LEG OR LAW (scripts/leg_or_law.py; the effect of a leg = the change of income per capital, arm minus parent, IN ITS OWN UNITS, the mean of the leg's two cells; material = %.0f percent of the median |parent income per capital| = %s; %d legs of ONE tape)" % (
        100.0 * CP.MATERIAL_SHARE, "n/a" if mat is None else "%.3f" % mat, n),
         "  the smallest two-sided sign p that %d legs of one sign can reach is %.4f, so the word ЗАКОН cannot be printed on this table whatever the data; a sign count is a reference." % (n, CP.min_sign_p(n)) if n else "  no leg has a cell"]
    rows = [LL.judge(e, material=mat, name=nm) for nm, e in (("cap x0.5 STATIC route", ce), ("cap x0.5 ADAPTIVE route (same cells)", ca)) if len(e) >= 3 and mat is not None]
    if rows:
        L.append(LL.render(rows))
    for nm, e in (("STATIC", ce), ("ADAPTIVE", ca)):
        L.append("  %-9s %s" % (nm, ", ".join("%s %+.3f" % kv for kv in sorted(e.items())) or "-"))
    pe, _p1 = CP.leg_effects_cap(champ_s, [])
    pa, _p2 = CP.leg_effects_cap(champ_a, [])
    L.append("  REFERENCE, the earlier unit (percent of the parent's value): STATIC %s | ADAPTIVE %s" % (", ".join("%s %+.1f" % kv for kv in sorted(pe.items())) or "-", ", ".join("%s %+.1f" % kv for kv in sorted(pa.items())) or "-"))
    return L


SWAP_DEBT = ("  - DEBT (owner T-619): the hourly end mark (floating_close) carries NO swap of the open baskets, so the capital of a cell whose parent or arm holds a large open basket at the end of the run is UNDERSTATED; the card liquidation of TABLE 3 "
             "carries the swap and prints the gap (card minus hourly) per cell; no capital of the other tables is corrected.")
SWAP_ESTIMATES = " The registry's estimates of the gap (EURGBP fwd parent about -34561, NZDUSD fwd about -9006) are compared with the table below."


def swap_gaps(cells: list, k: int = 3) -> list:
    """The k largest |card liquidation - hourly NAV income| gaps over the parents and the arms of the cells, each parent or arm once (both halves of a pair share the whole-run numbers): [(gap, sym, parent, 'parent' or 'arm')]."""
    seen, out = set(), []
    for c in cells:
        for which, liq, run in (("parent", c.get("p_liq"), c.get("p_run")), ("arm", c.get("a_liq"), c.get("a_run"))):
            key = (c["sym"], c["parent"], which)
            if liq is None or run is None or key in seen:
                continue
            seen.add(key)
            out.append((liq - run, c["sym"], c["parent"], which))
    return sorted(out, key=lambda t: (-abs(t[0]), t[1], t[2], t[3]))[:k]


def swap_debt(cells: list, estimates: bool = False) -> str:
    """The typed swap DEBT with the largest gaps MEASURED in the cells of the report (and, for the static CHAMP table, the registry's two estimates)."""
    g = swap_gaps(cells)
    return SWAP_DEBT + (" Largest gaps in this report: " + ", ".join("%s %s %s %+.0f" % (sym, par, which, gap) for gap, sym, par, which in g) + "." if g else " The cells of this report carry no card liquidation metric.") + (SWAP_ESTIMATES if estimates else "")


def render_d3b(champ_s: list, champ_a: list, items: list, bite: dict, plan: dict, missing: list, info: dict) -> str:
    L = ["T-619 P6b D3b: THE STATIC TWIN OF cap05 - THE CAP x%.1f ON THE LIVE (STATIC) ROUTE, OUR TAPE (owner T-495)" % CP.CAP_K,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --score d3b` from the cards run_catalog/T619_CAP05S_*/ (static parents sp_*, static arms sc_*), the adaptive cells of run_catalog/T619_CAP05_* / T274_POOL_*; plan logs/t619/debts2/plan_d3b.json (sha256 %s); script md5 %s; no engine run by the scorer." % (
             PROV, info["when"], info["plan_sha"], info["md5"]),
         ""]
    L += table_d3b(champ_s, champ_a, bite, plan)
    L.append("  %s" % CP.pooled_cap_line(champ_s))
    L += leg_law_d3b_lines(champ_s, champ_a)
    L.append("")
    L += CP.table_liq(champ_s)
    L.append("")
    L += CP.segments_cap(champ_s)
    L.append("")
    L.append("PREDICTIONS (110)-(113), judged by their text:")
    for it in items:
        L.append("  (%d) %s -- %s (p %.2f)" % (it["id"], word_of_hit(it), it["text"], it["p"]))
        L.append("       " + it["value"])
        for a in it["alts"]:
            L.append("       " + a)
    L.append("PER LEG (written probabilities that the static arm LOSES in the CHAMP cell judged on A | on B):")
    for s, (pa, pb) in PER_LEG_D3B.items():
        ca_ = next((c for c in champ_s if c["sym"] == s and c["judged"] == "a"), None)
        cb_ = next((c for c in champ_s if c["sym"] == s and c["judged"] == "b"), None)
        L.append("  %-7s A: P(lost) %.2f, observed %s | B: P(lost) %.2f, observed %s" % (s, pa, "n/a" if ca_ is None else ca_["word"], pb, "n/a" if cb_ is None else cb_["word"]))
    L.append("")
    L += decision_d3b(champ_s, champ_a)
    L.append("")
    L += ["TYPED CAVEATS:",
          "  - DEBT (owner T-495): the adaptive cells beside the static ones use the pool parents unless their re-runs exist (plan d3a); the static twin has both its parent and its arm on core %s, so it is free of the drift the adaptive cells owe." % EXPECT_CORE,
          "  - DEBT (owner T-495): the static job is the realmoney flag set + --static-mode with use_adx_gate False; no static twin of a pool card was ever compared with a local engine run of the same config (the judged mini-run proves the route by the config and flags in the card, not by a parity).",
          "  - %s: the five pool legs come from ONE tape of 4.1 years; %s" % (BORDER, NAV_CUT_TEXT),
          swap_debt(champ_s, True),
          "  - " + SD.NO_ORACLE]
    if missing:
        L += ["", "MISSING ARM CARDS (%d): %s" % (len(missing), ", ".join("%s %s" % (r["sym"], r["arm"]) for r in missing[:12]))]
    return "\n".join(L) + "\n"


# ============================================================================== D3b RAND: the 25 static random pairs (plan d3b stage 2), the reading of the legs where ranking is forbidden

def rand_pair_key(c: dict) -> tuple:
    return (c["sym"], c["parent"], c["dir"])


def rand_leg_rows(rand_s: list, rand_a: list) -> list:
    """Per leg and judged half: (sym, half, n parents, static median d i/c, static won/tied/lost, adaptive median d i/c, adaptive won/tied/lost, static median d closed, static median d end mark, trades arm, trades parent)."""
    out = []
    for sym in sorted({c["sym"] for c in rand_s}):
        for h in ("a", "b"):
            cs = [c for c in rand_s if c["sym"] == sym and c["judged"] == h]
            ca = [c for c in rand_a if c["sym"] == sym and c["judged"] == h]
            if not cs:
                continue
            ws, wa = [c["word"] for c in cs], [c["word"] for c in ca]
            out.append((sym, h, len(cs), CP.median([CP.d_ipc(c) for c in cs]), (ws.count(CP.WON_EN), ws.count(CP.TIED_EN), ws.count(CP.LOST_EN)),
                        CP.median([CP.d_ipc(c) for c in ca]) if ca else None, (wa.count(CP.WON_EN), wa.count(CP.TIED_EN), wa.count(CP.LOST_EN)) if ca else None,
                        CP.median([c["d_closed"] for c in cs]), CP.median([c["d_mark"] for c in cs]), sum(c["a_trades"] for c in cs), sum(c["p_trades"] for c in cs)))
    return out


def rand_pair_agreement(rand_s: list, rand_a: list) -> dict:
    """{leg: (cells with both routes, same word, same sign of the change of income per capital, static better, adaptive better)}: each static RAND cell against the adaptive cell of the SAME parent, half and direction."""
    ad = dict((rand_pair_key(c) + (c["judged"],), c) for c in rand_a)
    out = {}
    for c in rand_s:
        o = ad.get(rand_pair_key(c) + (c["judged"],))
        if o is None:
            continue
        n, w, sg, sb, ab = out.get(c["sym"], (0, 0, 0, 0, 0))
        ds, da = CP.d_ipc(c), CP.d_ipc(o)
        out[c["sym"]] = (n + 1, w + (c["word"] == o["word"]), sg + ((ds > 0) == (da > 0)), sb + (ds > da), ab + (da > ds))
    return out


def d3b_rand_lines(rand_s: list, rand_a: list, champ_s: list, plan_cap: dict, bite: dict, missing: list) -> list:
    """The score of the static RAND pairs, per leg first: table, the reading per leg with the pre-check, the paired agreement with the adaptive cells of the same parents, leg or law in income-per-capital units, the liquidation table and a prediction-free description."""
    L = ["TABLE R1 (per leg and judged half: the static RAND pairs, arm = max_lot_base x%.1f + use_adx_gate False against the static parent twin; the median over the leg's parents is the reading where ranking is forbidden; adaptive = the same parents on the adaptive route)" % CP.CAP_K,
         "  %-7s %-6s %7s | %12s %-9s | %12s %-9s | %12s %12s %9s" % ("leg", "judged", "parents", "static d i/c", "w/t/l", "adapt d i/c", "w/t/l", "d closed", "d end mark", "trades a/p")]
    for sym, h, n, ms, wl, ma, wla, dc, dm, ta, tp in rand_leg_rows(rand_s, rand_a):
        L.append("  %-7s %-6s %7d | %+12.3f %-9s | %12s %-9s | %+12.0f %+12.0f %4d/%-4d" % (sym, h.upper(), n, ms, "%d/%d/%d" % wl, "n/a" if ma is None else "%+.3f" % ma, "n/a" if wla is None else "%d/%d/%d" % wla, dc, dm, ta, tp))
    L.append("  POOLED over %d static RAND cells (reference only, never the verdict): won %d, tied %d, lost %d; d closed %+.0f, d end mark %+.0f, trades %d -> %d; adaptive cells of the same parents: won %d, tied %d, lost %d (%d cells)" % (
        len(rand_s), sum(1 for c in rand_s if c["word"] == CP.WON_EN), sum(1 for c in rand_s if c["word"] == CP.TIED_EN), sum(1 for c in rand_s if c["word"] == CP.LOST_EN), sum(c["d_closed"] for c in rand_s), sum(c["d_mark"] for c in rand_s),
        sum(c["p_trades"] for c in rand_s), sum(c["a_trades"] for c in rand_s), sum(1 for c in rand_a if c["word"] == CP.WON_EN), sum(1 for c in rand_a if c["word"] == CP.TIED_EN), sum(1 for c in rand_a if c["word"] == CP.LOST_EN), len(rand_a)))
    L.append("  " + one_list_line(bite))
    L.append("")
    L.append("READING PER LEG (the pre-check of the cap05 plan says where ranking is forbidden; there the RAND median is the reading, elsewhere the CHAMP cell is a reading with the RAND median beside it):")
    L += CP.reading_per_leg_cap(champ_s, rand_s, plan_cap)
    L.append("")
    L.append("PAIRED WITH THE ADAPTIVE ROUTE (each static cell against the adaptive cell of the SAME parent, half and direction; per leg: cells | same word | same sign of the change | static better | adaptive better):")
    ag = rand_pair_agreement(rand_s, rand_a)
    for sym in sorted(ag):
        n, w, sg, sb, ab = ag[sym]
        L.append("  %-7s %3d | %3d | %3d | %3d | %3d" % (sym, n, w, sg, sb, ab))
    tot = [sum(v[i] for v in ag.values()) for i in range(5)]
    L.append("  ALL     %3d | %3d | %3d | %3d | %3d   (a total over legs of different size: reference)" % tuple(tot))
    L.append("")
    _ce, re_ = CP.leg_effects_cap_ipc([], rand_s)
    _ca, ra_ = CP.leg_effects_cap_ipc([], rand_a)
    mat = CP.material_ipc(champ_s, rand_s)
    n = len(re_)
    L.append("LEG OR LAW (scripts/leg_or_law.py; the effect of a leg = the MEDIAN over its RAND parents of the change of income per capital, arm minus parent, in its own units; material = %.0f percent of the median |parent income per capital| = %s; %d legs of ONE tape)" % (
        100.0 * CP.MATERIAL_SHARE, "n/a" if mat is None else "%.3f" % mat, n))
    if n:
        L.append("  the smallest two-sided sign p that %d legs of one sign can reach is %.4f, so the word ЗАКОН cannot be printed on this table whatever the data; a sign count is a reference." % (n, CP.min_sign_p(n)))
    rows = [LL.judge(e, material=mat, name=nm) for nm, e in (("RAND cap x0.5 STATIC route, median of parents", re_), ("RAND cap x0.5 ADAPTIVE route, median of the same parents", ra_)) if len(e) >= 3 and mat is not None]
    if rows:
        L.append(LL.render(rows))
    for nm, e in (("STATIC", re_), ("ADAPTIVE", ra_)):
        L.append("  %-9s %s" % (nm, ", ".join("%s %+.3f" % kv for kv in sorted(e.items())) or "-"))
    L.append("")
    L += CP.table_liq(rand_s)
    L.append("")
    L.append("WHAT THE CARDS SHOW (a description, no prediction was written for these cards):")
    legs = sorted(re_)
    L.append("  static route: the median change of income per capital is positive on %s, negative on %s, zero on %s" % (", ".join(s for s in legs if re_[s] > 0) or "no leg", ", ".join(s for s in legs if re_[s] < 0) or "no leg", ", ".join(s for s in legs if re_[s] == 0) or "no leg"))
    for sym in legs:
        hs = [r for r in rand_leg_rows(rand_s, rand_a) if r[0] == sym]
        L.append("  %-7s static median / adaptive median of the change of income per capital: %s" % (sym, "; ".join("%s %+.3f / %s" % (h.upper(), ms, "n/a" if ma is None else "%+.3f" % ma) for _s, h, _n, ms, _wl, ma, _wla, _dc, _dm, _ta, _tp in hs)))
    L.append("  the static arm LOSES in %d of %d RAND cells, the adaptive arm of the same parents in %d of %d; %d of %d static arms are identical to their parent as cycle lists (the cap did not bite)" % (
        sum(1 for c in rand_s if c["word"] == CP.LOST_EN), len(rand_s), sum(1 for c in rand_a if c["word"] == CP.LOST_EN), len(rand_a), sum(1 for v in bite.values() if v.get("one_list") == 0.0), len(bite)))
    both = [s for s in legs if s in ra_]
    flip = [s for s in both if (re_[s] > 0) != (ra_[s] > 0)]
    L.append("  the sign of the static median differs from the adaptive one on %d of %d legs%s" % (len(flip), len(both), (": " + ", ".join(flip)) if flip else ""))
    if missing:
        L.append("  MISSING CARDS (%d): %s" % (len(missing), ", ".join("%s %s" % (r["sym"], r["arm"]) for r in missing[:12])))
    return L


def render_d3b_rand(rand_s: list, rand_a: list, champ_s: list, plan_cap: dict, bite: dict, missing: list, plan: dict, info: dict) -> str:
    n_rows = len([r for r in plan["rows"] if r["role"] == "sarm" and r["tier"] == "rand"])
    L = ["T-619 P6b D3b RAND: THE STATIC RANDOM PAIRS OF cap05 - THE CAP x%.1f ON THE LIVE (STATIC) ROUTE, THE READING OF THE LEGS WHERE RANKING IS FORBIDDEN (owner T-495)" % CP.CAP_K,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --score d3b_rand` from the cards run_catalog/T619_CAP05S_*/ (static parents sp_*, static arms sc_*, tier rand; read through python_bridge/catalog/cardfile.py), the adaptive cells of run_catalog/T619_CAP05_* / T274_POOL_* (re-run parents where they exist); plan logs/t619/debts2/plan_d3b.json (sha256 %s); script md5 %s; no engine run by the scorer." % (
             PROV, info["when"], info["plan_sha"], info["md5"]),
         "",
         "COVERAGE: %d static RAND cells (two directions per arm row) from %d RAND arm rows of the plan; %d arm rows without both cards." % (len(rand_s), n_rows, len(missing)),
         ""]
    L += d3b_rand_lines(rand_s, rand_a, champ_s, plan_cap, bite, missing)
    L.append("")
    L += ["TYPED CAVEATS:",
          "  - %s: the RAND median is the reading of a leg only where the pre-check forbids ranking; where it allows, the CHAMP cell is a reading and the RAND median stands beside it; the parents of 5 legs are five legs of ONE tape, not independent markets." % BORDER,
          "  - DEBT (owner T-495): the static job is the realmoney flag set + --static-mode with use_adx_gate False; no static twin of a pool card was ever compared with a local engine run of the same config (the judged mini-run proves the route by the config and flags in the card, not by a parity).",
          "  - DEBT (owner T-495): the adaptive cells of the RAND parents read the re-run parents of the plans d3a where they exist and the pool cards (core %s) elsewhere; the static twin has both its parent and its arm on core %s." % (CP.POOL_CORE, EXPECT_CORE),
          "  - %s: the five pool legs come from ONE tape of 4.1 years; %s" % (BORDER, NAV_CUT_TEXT),
          swap_debt(rand_s),
          "  - " + SD.NO_ORACLE]
    return "\n".join(L) + "\n"


# ============================================================================== D4: what ONE local engine job could prove about a static step arm

PEAK_HEAD = re.compile(r'"peak_memory_mb": ([0-9.]+)')
D4_PROVEN_ERA = "early"
D4_NEED_FREE_GB = 25.0                             # the local job peaks near 9.5 GB; it starts only with this much available memory (heavy_gate keeps the other heavy drivers away)


def farm_peak_table(pool_dir: str = None, listing=None, reader=None) -> dict:
    """{(sym, era): {n, min, med, max (ru_maxrss MB of the farm sidecars), sec_med}} over every sidecar of logs/t614_farm_pool/*/*.meta.json."""
    import glob
    pool_dir = pool_dir or T14.POOL_DIR
    paths = (listing or (lambda: glob.glob(os.path.join(pool_dir, "*", "*.meta.json"))))()          # cards:ok - lists the farm *.meta.json job sidecars (memory and seconds of a job), not card files
    agg = collections.defaultdict(lambda: ([], []))
    for p in paths:
        try:
            m = (reader or load_json)(p)
        except (OSError, ValueError):
            continue
        mm = re.match(r"([A-Z]{6})_.*?(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.farm\.json\.gz\.meta\.json$", os.path.basename(p))
        if not mm or not isinstance(m, dict):
            continue
        sym, d0, _d1 = mm.groups()
        era = "early" if d0 == T14.ERAS["early"][0] else ("mid" if d0 == T14.ERAS["mid"][0] else None)
        pk = m.get("maxrss_mb") or m.get("peak_memory_mb")
        if era and pk:
            agg[(sym, era)][0].append(float(pk))
            if m.get("seconds"):
                agg[(sym, era)][1].append(float(m["seconds"]))
    out = {}
    for k, (pks, secs) in agg.items():
        pks.sort()
        secs.sort()
        out[k] = {"n": len(pks), "min": pks[0], "med": pks[len(pks) // 2], "max": pks[-1], "sec_med": secs[len(secs) // 2] if secs else None}
    return out


def local_peak_table(hist_dir: str = None, subs=("pool", "static", "t514", "common"), listing=None, head=None) -> dict:
    """{(sym, era): {n, min, max (the peak_memory_mb a LOCAL document recorded)}} over logs/t485_hist/<sub>/*.json.gz: the field sits in the first kilobytes of the document, so only the head is read."""
    import glob
    import gzip
    hist_dir = hist_dir or T14.HIST_DIR

    def read_head(p):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            return f.read(6000)
    out = {}
    paths = (listing or (lambda: [p for s in subs for p in glob.glob(os.path.join(hist_dir, s, "*.json.gz"))]))()
    for p in paths:
        mm = re.match(r"([A-Z]{6})_.*?(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.json\.gz$", os.path.basename(p))
        if not mm:
            continue
        sym, d0, _d1 = mm.groups()
        era = "early" if d0 == T14.ERAS["early"][0] else ("mid" if d0 == T14.ERAS["mid"][0] else None)
        if not era:
            continue
        try:
            m = PEAK_HEAD.search((head or read_head)(p))
        except (OSError, EOFError, ValueError):
            continue
        if m:
            v = float(m.group(1))
            cur = out.setdefault((sym, era), {"n": 0, "min": v, "max": v})
            cur["n"] += 1
            cur["min"], cur["max"] = min(cur["min"], v), max(cur["max"], v)
    return out


def pick_d4_unit(farm: dict, proven=None) -> tuple:
    """(sym, era) of the SMALLEST proven pair-era unit: the early-era unit of a proven pair with the smallest farm peak (max over its sidecars); ties by name.  A mechanical rule on a memory number."""
    proven = proven or T14.PAIRS
    cands = [(farm[(s, D4_PROVEN_ERA)]["max"], s) for s in proven if (s, D4_PROVEN_ERA) in farm]
    if not cands:
        raise SystemExit("[T-619d2] no farm sidecar of a proven pair in the early era")
    return min(cands)[1], D4_PROVEN_ERA                                         # rank:ok - the unit that fits under 10 GB, a memory fact


def pick_d4_arm(arm_rows: list, diff_fn) -> dict:
    """The static step arm of the unit whose farm document differs from its static parent in the MOST cycles (so that a parity on it is a parity of a CHANGED path; diff_fn(row) -> number or None); ties by arm name."""
    scored = [(diff_fn(r), r) for r in arm_rows]
    scored = [(d, r) for d, r in scored if d is not None]
    if not scored:
        raise SystemExit("[T-619d2] no static w16 arm of the unit has both its farm document and its static parent")
    return max(scored, key=lambda t: (t[0], t[1]["arm"]))[1]                    # rank:ok - the arm that changes the most cycles: it makes the parity informative, not a performance ranking


def d4_spec(env: Env, farm: dict, local: dict, s19_rows: list, diff_fn) -> dict:
    sym, era = pick_d4_unit(farm)
    d0, d1 = T14.era_window(era)
    arms = [r for r in s19_rows if r["sym"] == sym and r["era"] == era and r.get("arm_kind") == "w16"]
    row = pick_d4_arm(arms, diff_fn)
    loc = local.get((sym, era))
    out_path = os.path.join(T14.HIST_DIR, D4_SUB, "%s_%s_%s_%s.json.gz" % (sym, row["arm"], d0, d1))
    return {"schema": SCHEMA, "unit": {"sym": sym, "era": era, "d0": d0, "d1": d1}, "arm": row["arm"], "parent": row["parent"], "config_patch": row["config_patch"], "farm_doc": rel(S1.farm_path(row)),
            "farm_peak_mb": farm[(sym, era)], "local_peak_mb": loc, "differs_from_parent": diff_fn(row), "local_doc": rel(out_path),
            "local_ok_under_bar": bool(loc and loc["max"] < LOCAL_PEAK_BAR_MB), "bar_mb": LOCAL_PEAK_BAR_MB,
            "command": "python -X utf8 scripts/t619_debts2.py --d4 --local-run --wait-hours 2", "heavy_label": "t619_debts2 D4 local static w16 arm %s %s" % (sym, era)}


def d4_lines(spec: dict, farm: dict, local: dict, free_gb=None, gate_state: str = "") -> list:
    u = spec["unit"]
    L = ["D4 - WHAT ONE LOCAL ENGINE JOB COULD PROVE (the farm path has no local twin of a static STEP arm)",
         "  What is proven: triple C (static PARENT, USDJPY early), triple E (static patch arm, USDJPY mid), triple F (ADAPTIVE step arm w13, AUDCAD early), triples A, B, G: bit-identical (docs/reports/T614_parity.txt).  Not proven: the COMPOSITION (static route + a step arm).",
         "  Memory per pair-era unit of the proven pairs, early era (farm ru_maxrss of the sidecars | local peak_memory_mb of the local documents), MB:"]
    for s in sorted(T14.PAIRS):
        f, lo = farm.get((s, D4_PROVEN_ERA)), local.get((s, D4_PROVEN_ERA))
        L.append("    %-7s farm %s | local %s" % (s, "n/a" if not f else "n %d, min %.0f, med %.0f, max %.0f, median %s s" % (f["n"], f["min"], f["med"], f["max"], _f(f["sec_med"], "%.0f")), "n/a" if not lo else "n %d, min %.0f, max %.0f" % (lo["n"], lo["min"], lo["max"])))
    mid = [(s, farm[(s, "mid")]["min"]) for s in T14.PAIRS if (s, "mid") in farm]
    small = min(mid, key=lambda t: t[1]) if mid else ("n/a", 0.0)
    fits = [s for s, v in mid if v < LOCAL_PEAK_BAR_MB]
    L.append("  Mid era: the smallest farm peak of a proven pair is %s %.0f MB; proven pairs with a mid-era peak under %.0f MB: %s (so the mid era %s)." % (
        small[0], small[1], LOCAL_PEAK_BAR_MB, ", ".join(fits) or "none", "can be tried locally for those pairs" if fits else "cannot be proven locally"))
    L.append("  THE UNIT: %s %s (%s..%s), the smallest proven pair-era unit: farm max %.0f MB, local max %s MB against the bar of %.0f MB (%s)." % (
        u["sym"], u["era"], u["d0"], u["d1"], spec["farm_peak_mb"]["max"], "n/a" if not spec["local_peak_mb"] else "%.0f" % spec["local_peak_mb"]["max"], spec["bar_mb"], "UNDER the bar" if spec["local_ok_under_bar"] else "NOT under the bar: do not run it locally"))
    L.append("  THE ARM: %s (w16 = grid step x1.6 on both sides, static route), parent %s; its farm document %s differs from its static parent in %s cycles (the arm of the unit that changes the most, so the parity is a parity of a CHANGED path)." % (spec["arm"], spec["parent"], spec["farm_doc"], spec["differs_from_parent"]))
    L.append("  THE JOB: t485_reserve.run_history(%s, %s, %s, config_patch=<the row's>, arm=%s, sub=%s, static=True, interleaved=False) - the local twin of the farm job - written to %s; then t614_farm_hist.compare_docs(local, farm) on every HARD section." % (u["sym"], u["d0"], u["d1"], spec["arm"], D4_SUB, spec["local_doc"]))
    L.append("  THE GATE: heavy_gate.wait_until_free (one heavy driver at a time; %s), MemAvailable of the local machine at least %.0f GB at the start (%s), local core 41c36b9f.  Command: %s" % (gate_state or "state not read", D4_NEED_FREE_GB, "now %.1f GB" % free_gb if free_gb is not None else "not read", spec["command"]))
    L.append("  WHAT IT PROVES: if bit-identical, the composition (static + step arm) is reproduced by the local engine on ONE pair-era unit (early era); it does NOT prove the mid era (21 to 28 GB, cannot run here), the other pairs, or the other arms (sk5 / sk7 / st115 / st145).")
    L.append("  WHAT IT CANNOT PROVE: an MT5 parity (T-243: the tester was removed).  FARM-SIDE ALTERNATIVE if the local rule forbids the job: run the same arm job a second time on the farm (determinism of the farm path, not parity with the local engine), or rely on triples E and F (the two halves of the composition); this is a weaker proof and is said so.")
    return L


def d4_local_run(env: Env, spec: dict, wait_hours: float = 2.0, free_gb_fn=None, run_fn=None, compare_fn=None) -> int:
    """The ONE local engine job: refuses unless the local core is 41c36b9f and the local machine has D4_NEED_FREE_GB available, waits for the heavy gate, runs the local twin and compares it with the farm document.  Writes the result next to the spec.
    Exit 0 identical, 1 not identical, 3 refusal."""
    if spec["config_patch"] is None or not spec["local_ok_under_bar"]:
        env.out("[T-619d2] REFUSED: the unit is not under the %.0f MB bar of the local rule" % spec["bar_mb"])
        return 3
    core = env.local_core()
    if core != EXPECT_CORE:
        env.out("[T-619d2] REFUSED: the local core is %s, not %s" % (core, EXPECT_CORE))
        return 4
    free = (free_gb_fn or (lambda: __import__("psutil").virtual_memory().available / 1073741824.0))()
    if free < D4_NEED_FREE_GB:
        env.out("[T-619d2] REFUSED: %.1f GB available locally, %.0f GB needed" % (free, D4_NEED_FREE_GB))
        return 3
    if not env.heavy_wait(spec["heavy_label"], env.out, wait_hours):
        env.out("[T-619d2] REFUSED: the heavy gate did not free up")
        return 3
    u = spec["unit"]

    def run_local():
        import t485_reserve as R
        return R.run_history(u["sym"], u["d0"], u["d1"], log=env.out, config_patch=spec["config_patch"], arm=spec["arm"], sub=D4_SUB, static=True, interleaved=False)
    out = (run_fn or run_local)()
    local_doc, farm_doc_ = env.read_doc(out), env.read_doc(os.path.join(ROOT, spec["farm_doc"]))
    if local_doc is None or farm_doc_ is None:
        env.out("[T-619d2] the local document or the farm document cannot be read")
        return 2
    cmp_ = (compare_fn or T14.compare_docs)(local_doc, farm_doc_)
    peak = local_doc.get("peak_memory_mb")
    res = {"identical": bool(cmp_["identical"]), "sections": dict((k, v["equal"]) for k, v in cmp_["sections"].items()), "n_cycles": cmp_["n_cycles"], "local_peak_mb": peak, "seconds": local_doc.get("seconds"),
           "under_bar": (peak is not None and peak < LOCAL_PEAK_BAR_MB), "first_cycle": cmp_.get("first_cycle"), "when": time.strftime("%d.%m.%Y %H:%M")}
    write_json(dict(spec, result=res), D4_SPEC)
    env.out("[T-619d2] D4: local %s farm: %s (cycles %s / %s); local peak %s MB (%s the bar of %.0f MB)" % ("IDENTICAL to" if res["identical"] else "NOT identical to", rel(spec["farm_doc"]), res["n_cycles"][0], res["n_cycles"][1], _f(peak, "%.0f"), "under" if res["under_bar"] else "NOT under", spec["bar_mb"]))
    return 0 if res["identical"] else 1


def d4_score_lines(spec: dict) -> list:
    """The D4 score: what the ONE local job of the spec found (identical to the farm document, or not, or not run) with the sections, the cycle counts, the peak and the typed limits.  Reads the spec file only; no engine."""
    u = spec["unit"]
    res = spec.get("result")
    L = ["D4 SCORE - the local static w16 arm %s %s (%s..%s), arm %s, parent %s, against the farm document %s" % (u["sym"], u["era"], u["d0"], u["d1"], spec["arm"], spec["parent"], spec["farm_doc"])]
    if not res:
        return L + ["  NOT RUN: the spec has no result (the command is `%s`); nothing is claimed about the composition of the static route and a step arm." % spec["command"]]
    bad = sorted(k for k, v in res["sections"].items() if not v)
    L.append("  RESULT (written %s): the local twin is %s the farm document: %d of %d HARD sections equal%s; cycles local %s, farm %s%s" % (
        res["when"], "IDENTICAL to" if res["identical"] else "NOT identical to", len(res["sections"]) - len(bad), len(res["sections"]), (" (differ: %s)" % ", ".join(bad)) if bad else "",
        res["n_cycles"][0], res["n_cycles"][1], "" if res["identical"] else "; first differing cycle %s" % res.get("first_cycle")))
    L.append("  LOCAL JOB: peak %s MB against the bar of %.0f MB (%s), %s seconds; the farm peak of this unit: max %.0f MB over %d sidecars." % (
        _f(res.get("local_peak_mb"), "%.0f"), spec["bar_mb"], "under" if res.get("under_bar") else "NOT under", _f(res.get("seconds"), "%.0f"), spec["farm_peak_mb"]["max"], spec["farm_peak_mb"]["n"]))
    L.append("  THE ARM CHANGES THE PATH: the farm document differs from its static parent in %s cycle POSITIONS (position by position, both lists counted, so the number may exceed the cycle count and shifts after an inserted cycle; the point is that the parity is on a CHANGED path)." % spec["differs_from_parent"])
    L.append("  WORD: " + ("the composition (static route + a step arm) is REPRODUCED by the local engine on ONE pair-era unit (%s %s)" % (u["sym"], u["era"]) if res["identical"] else "the composition is NOT reproduced on this unit: the mechanism goes to the core-digger before any static step result is read as engine-parity proven"))
    L.append("  DEBT (owner T-495): ONE pair-era unit of ONE arm is proven (the mid era needs 21 to 28 GB and does not fit the local rule; the other pairs and the arms sk5 / sk7 / st115 / st145 are not run, and the farm document here is the arm w16, not the sk5 / sk7 of the static-step verdicts); the same job on a second pair and on sk5 / sk7 would make it a family check and is not scheduled by this score.")
    L.append("  NOTE: one identical unit confirms the arithmetic of that unit; two numbers that agree to the cycle are a SUSPICION, not a confirmation, until a unit with another tape agrees too.")
    L.append("  " + SD.NO_ORACLE.strip())
    return L


def real_d4_spec(env: Env) -> dict:
    s19 = S1.load_plan(os.path.join(ROOT, "logs", "t619", "plan_s19.json"))
    farm, local = farm_peak_table(), local_peak_table()

    def diff_fn(r):
        arm = env.read_doc(S1.farm_path(r))
        if arm is None:
            return None
        par = None
        for p, _src in SS.parent_candidates(r["sym"], r["era"], r["parent"]):
            if env.exists(p):
                par = env.read_doc(p)
                if par is not None:
                    break
        return None if par is None else SD.compare_cycles(SD.cycles_of(par), SD.cycles_of(arm))["n_differ"]
    return d4_spec(env, farm, local, s19, diff_fn), farm, local


def cmd_d4(env: Env, local_run: bool = False, wait_hours: float = 2.0) -> int:
    spec, farm, local = real_d4_spec(env)
    for ln in d4_lines(spec, farm, local):
        env.out(ln)
    write_json(spec, D4_SPEC)
    if local_run:
        return d4_local_run(env, spec, wait_hours)
    return 0


# ============================================================================== the score command

def merged_cap_rows(env: Env) -> dict:
    """The cap05 plan with the re-run rows of BOTH d3a plans (CHAMP and RAND) in one list, for the cells of the scorer (a rerun card is found by catalog and key, whichever plan asked for it)."""
    cap = env.cap_plan()
    rows = [dict(r) for r in cap["rows"] if r["tier"] != "rerun"]
    seen = set()
    for name in PLAN_D3A:
        p = PLAN_D3A[name]
        if not os.path.exists(p):
            continue
        for r in load_json(p)["rows"]:
            if r["tier"] == "rerun" and (r["catalog"], r["arm"]) not in seen:
                seen.add((r["catalog"], r["arm"]))
                rows.append(r)
    return dict(cap, rows=rows)


def score_text(env: Env, name: str) -> str:
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5()}
    if name == "d1":
        info["plan_sha"] = S1.file_sha(PLAN_HIST)[:12]
        rows = S1.load_plan(PLAN_HIST)
        recs, prior = d1_records(env, rows), prior_records(env)
        crec = d1c_records(env, rows)
        return render_d1(recs, d1_items(recs), prior, info) + "\n" + render_d1c(crec, d1c_items(crec), info)
    if name == "d2":
        info["plan_sha"] = S1.file_sha(PLAN_HIST)[:12]
        rows = S1.load_plan(PLAN_HIST)
        recs = d2_records(env, rows)
        return render_d2(recs, d2_items(recs), info)
    if name == "d3a":
        path = PLAN_D3A["d3a_champ"]
        info["plan_sha"] = S1.file_sha(path)[:12]
        plan = load_json(path)
        recs_c = rr_records(env, plan, "champ")
        rand_p = PLAN_D3A["d3a_rand"]
        recs_r = rr_records(env, load_json(rand_p), "rand") if os.path.exists(rand_p) else []
        merged = merged_cap_rows(env)
        cells_pool, cells_rr = cells_of_plan(env, merged, False), cells_of_plan(env, merged, True)
        have_rand = any(x["have"] for x in recs_r)
        rp, rr_ = (CP.rand_of(cells_of_plan(env, merged, False, ("rand",))), CP.rand_of(cells_of_plan(env, merged, True, ("rand",)))) if have_rand else ([], [])
        return render_d3a(recs_c, recs_r, d3a_items(recs_c, recs_r, cells_pool, cells_rr, rp, rr_), cells_pool, cells_rr, info)
    if name == "d3b":
        info["plan_sha"] = S1.file_sha(PLAN_D3B)[:12]
        plan = load_json(PLAN_D3B)
        cells, missing, bite = d3b_cells(env, plan, ("champ",))
        champ_s = CP.champ_of(cells)
        champ_a = CP.champ_of(cells_of_plan(env, merged_cap_rows(env), True))
        return render_d3b(champ_s, champ_a, d3b_items(champ_s, champ_a, bite), bite, plan, missing, info)
    if name == "d3b_rand":
        info["plan_sha"] = S1.file_sha(PLAN_D3B)[:12]
        plan = load_json(PLAN_D3B)
        cells, missing, bite = d3b_cells(env, plan, ("champ", "rand"))
        rand_s, champ_s = CP.rand_of(cells), CP.champ_of(cells)
        rand_keys = set((r["sym"], r["parent"]) for r in plan["rows"] if r["role"] == "sarm" and r["tier"] == "rand")
        bite = dict((k, v) for k, v in bite.items() if k in rand_keys)
        merged = merged_cap_rows(env)
        rand_a = CP.rand_of(cells_of_plan(env, merged, True, ("rand",)))
        return render_d3b_rand(rand_s, rand_a, champ_s, env.cap_plan(), bite, missing, plan, info)
    if name == "d4":
        spec = load_json(D4_SPEC)
        head = ["T-619 P6b D4 SCORE: THE LOCAL TWIN OF A STATIC STEP ARM (owner T-495)",
                "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --score d4` from %s (the spec and the result of the one local job); script md5 %s; no engine run by the scorer." % (PROV, info["when"], rel(D4_SPEC), info["md5"]), ""]
        return "\n".join(head + d4_score_lines(spec)) + "\n"
    raise SystemExit("[T-619d2] unknown score %r (d1 d2 d3a d3b d3b_rand d4)" % name)


def cmd_score(env: Env, name: str, write: str = None) -> int:
    with S1.cached_cards():
        text = score_text(env, name)
    path = write or (SCORE_REPORT % name)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    env.out("[T-619d2] score written to %s" % rel(path))
    return 0


# ============================================================================== the chain files (the duty session's queue)

def mini_need() -> str:
    """The 'needs' condition of every step after the mini-run: after_job.py does NOT stop on a failed step, so each farm step is skipped, loudly, unless the mini-report holds the summary line of a clean run."""
    return "docs/reports/T619_debts2_mini.txt:SUMMARY: %d of %d jobs PASS" % (MINI_N, MINI_N)


def chain_plans() -> dict:
    py = ["python", "-u", "-X", "utf8", "scripts/t619_debts2.py"]
    need = [mini_need()]

    def step(name, args, heavy=False, guarded=True):
        d = {"name": name, "cmd": py + args, "heavy": heavy}
        if guarded:
            d["needs"] = list(need)
        return d
    main = {"job": "T619_debts2_prev", "max_wait_h": 1, "then": [
        step("T619 debts2 judged mini-run (7 jobs, one at a time)", ["--mini", "--wait-hours", "6"], guarded=False),
        step("T619 debts2 D1c NZDCHF static sell stop 12 (4 jobs: early, mid)", ["--launch", "hist", "--stage", "2", "--wait-hours", "4"]),
        step("T619 debts2 D1a adaptive mdp arms of the 7 dropped parents + 7 farm parents (14 jobs, early)", ["--launch", "hist", "--stage", "1", "--wait-hours", "4"]),
        step("T619 debts2 D2 the 13 swap-off re-runs (6 early, 7 mid)", ["--launch", "hist", "--stage", "4", "--wait-hours", "4"]),
        step("T619 debts2 D1b static mdp arms of the 34 static-flat parents + 10 farm parents (44 jobs, early)", ["--launch", "hist", "--stage", "3", "--wait-hours", "4"]),
        step("T619 debts2 D3a the 9 missing CHAMP parent re-runs of cap05 (job server)", ["--launch", "d3a_champ", "--wait-hours", "4"]),
        step("T619 debts2 D3b static twin of cap05, CHAMP parents and arms (20 cards, job server)", ["--launch", "d3b", "--stage", "1", "--wait-hours", "4"])]}
    optional = {"job": "T619_debts2_chain", "max_wait_h": 20, "then": [
        step("T619 debts2 D3a the 25 RAND parent re-runs of cap05 (job server)", ["--launch", "d3a_rand", "--wait-hours", "4"]),
        step("T619 debts2 D3b static twin of cap05, RAND parents and arms (50 cards, job server)", ["--launch", "d3b", "--stage", "2", "--wait-hours", "4"]),
        step("T619 debts2 D4 the ONE local engine job (USDCAD early, static w16 arm)", ["--d4", "--local-run", "--wait-hours", "2"], heavy=True)]}
    return {"main": main, "optional": optional}


CHAIN_FILES = {"main": CHAIN_PATH, "optional": os.path.join(ROOT, "logs", "chains", "T619_debts2_optional_chain_plan.json")}


def cmd_chain(env: Env, write: bool = False) -> int:
    for k, plan in sorted(chain_plans().items()):
        env.out("[T-619d2] chain %s (%s):" % (k, rel(CHAIN_FILES[k])))
        env.out(json.dumps(plan, indent=1, sort_keys=False))
        if write:
            write_json(plan, CHAIN_FILES[k])
            env.out("[T-619d2] written %s" % rel(CHAIN_FILES[k]))
    return 0


# ============================================================================== the design report

def command_lines() -> list:
    return ["python -X utf8 scripts/t619_debts2.py --self-test",
            "python -X utf8 scripts/t619_debts2.py --plan hist --write        # and d3a_champ, d3a_rand, d3b (zero engine; the lint of the written file follows)",
            "python -X utf8 scripts/t619_debts2.py --check-plan hist          # the full lint and the equality with the plan the rules give now (no ssh)",
            "python -X utf8 scripts/t619_debts2.py --cost",
            "python -X utf8 scripts/t619_debts2.py --mini --dry               # the picks and what each proves, no ssh",
            "python -X utf8 scripts/t619_debts2.py --mini --wait-hours 6      # the judged mini-run, 7 jobs one at a time -> docs/reports/T619_debts2_mini.txt (SUMMARY: 7 of 7 jobs PASS)",
            "python -X utf8 scripts/farm_check.py --sync                      # before any launch (the duty session's standing check)",
            "python -X utf8 scripts/t619_debts2.py --launch hist --stage 2 --wait-hours 4      # D1c, 4 jobs",
            "python -X utf8 scripts/t619_debts2.py --launch hist --stage 1 --wait-hours 4      # D1a, 14 jobs",
            "python -X utf8 scripts/t619_debts2.py --launch hist --stage 4 --wait-hours 4      # D2, 13 jobs",
            "python -X utf8 scripts/t619_debts2.py --launch hist --stage 3 --wait-hours 4      # D1b, 44 jobs",
            "python -X utf8 scripts/t619_debts2.py --launch d3a_champ --wait-hours 4           # D3a, the 9 missing CHAMP re-runs (stage 3 of the cap05 machinery)",
            "python -X utf8 scripts/t619_debts2.py --launch d3b --stage 1 --wait-hours 4       # D3b, 20 static cards",
            "python -X utf8 scripts/t619_debts2.py --launch d3a_rand --wait-hours 4            # optional: the 25 RAND re-runs",
            "python -X utf8 scripts/t619_debts2.py --launch d3b --stage 2 --wait-hours 4       # optional: the 50 static RAND cards",
            "python -X utf8 scripts/t619_debts2.py --d4 --local-run --wait-hours 2             # optional: the ONE local engine job (behind heavy_gate)",
            "python -X utf8 scripts/t619_debts2.py --score d1|d2|d3a|d3b                       # after the documents are there",
            "python -X utf8 scripts/detach_run.py --name T619_debts2_chain -- python -u -X utf8 scripts/after_job.py --plan logs/chains/T619_debts2_chain_plan.json"]


def registry_blocks(stamp: str) -> dict:
    """The text blocks the duty session appends to docs/tasks.yaml (English; the time by date is theirs)."""
    pred = " ".join("(%d) %.2f: %s" % (i, p, t) for i, p, t in PRED)
    return {
        "predict_1027debts2": "%s (time by date), WRITTEN BEFORE THE FULL PLANS RUN (scripts/t619_debts2.py; the builder froze the block in the script before its first job; probabilities are the builder's GUESSES; the cells read before are named in the script and in docs/reports/T619_debts2_design.txt). "
                              "Plans: hist (75 farm jobs: D1a 14, D1c 4, D1b 44, D2 13), d3a_champ (9 jobs to run), d3b (20 cards) and the optional d3a_rand (25), d3b stage 2 (50), D4 (1 local job). %s DECISION RULES: %s "
                              "DEBTS: owners T-616 (D1), T-590 (D2), T-495 (D3), T-619 (D4)." % (stamp, pred, " ".join(DECISIONS)),
        "plan_1027debts2": "27.10 (time by date): P6b plans for the typed debts: python -X utf8 scripts/t619_debts2.py --plan hist|d3a_champ|d3a_rand|d3b --write (files logs/t619/debts2/plan_*.json), judged mini-run --mini (7 jobs, docs/reports/T619_debts2_mini.txt, summary line "
                           "'SUMMARY: 7 of 7 jobs PASS'), chain logs/chains/T619_debts2_chain_plan.json (every farm step guarded by that summary line), scorers --score d1|d2|d3a|d3b, design docs/reports/T619_debts2_design.txt.  ONE farm stream at a time.  Nothing changes a live bot, a set or a champion."}


def design_data(env: Env) -> dict:
    """Everything the design report prints, read from the plan files and the documents on disk (no engine, no farm)."""
    d = {"rows": S1.load_plan(PLAN_HIST), "plans": {n: load_json(PLAN_D3A[n]) for n in PLAN_D3A}, "d3b": load_json(PLAN_D3B), "cap": env.cap_plan()}
    d["mini"] = pick_mini(d["rows"], d["d3b"])
    d["cost"] = cost_tables(env, dict(hist=d["rows"], **dict((n, d["plans"][n]) for n in PLAN_D3A), d3b=d["d3b"]))
    d["spec"], d["farm_peaks"], d["local_peaks"] = real_d4_spec(env)
    base = env.base(D1C_SYM)
    ex = {}
    for era in ERAS:
        p = T14.farm_doc_path("s1e", D1C_SYM, "noop", *T14.era_window(era))
        doc = env.read_doc(p)
        cy = SD.cycles_of(doc) if doc else []
        ex[era] = {"exposure": SD.twin_exposure(cy, {"sell": D1C_KNEE}), "deepest_sell": SD.deepest(cy, -1), "n": len(cy), "levels": sorted(int(c.get("levels") or 0) for c in cy if c.get("direction") == -1 and int(c.get("levels") or 0) >= D1C_KNEE)}
    d["d1c_noop"] = ex
    d["d1c_base"] = {f: base.get(f) for f in (D1C_PATCH_FIELD, "max_open_orders_base_sell", "max_lot_base_sell", "multi_lots_factor_base_sell")}
    d["rr_missing"] = [(r["sym"], r["parent"]) for r in d["plans"]["d3a_champ"]["rows"] if r["tier"] == "rerun" and env.cp.arm_card(r["catalog"], r["arm"]) is None]
    d["rr_rand_missing"] = [(r["sym"], r["parent"]) for r in d["plans"]["d3a_rand"]["rows"] if r["tier"] == "rerun" and env.cp.arm_card(r["catalog"], r["arm"]) is None]
    return d


def defect_lines(d: dict) -> list:
    n_miss = len(d["rr_missing"])
    return ["DEFECTS AND DOUBTS (first, as asked):",
            "  1. A COUNT IN THE BRIEF IS WRONG: the CHAMP parents of cap05 without a re-run are %d, not 8. The plan cap05 holds 10 CHAMP picks and 10 stage-3 rows; ONE re-run exists (NZDUSD pool_bb2b66d3, 1649 of 1649); EURGBP pool_1de6c603 is a RAND parent (an arm equal to its parent, 232 of 232), not a CHAMP re-run." % n_miss,
            "  2. THE 9 DROPPED PARENTS ARE A SUBSET OF THE 36 STATIC-FLAT ONES: D1b (34 static arms) therefore holds the static twin of 7 dropped parents and of the 2 A1 picks; there are 34 distinct parents, not 41.",
            "  3. SUB COLLISION: a farm document is named <sub>/<SYM>_<arm>_<window>; the route is NOT in the name, so a static and an adaptive arm of one parent in one sub would overwrite each other (the 7 dropped parents have both).  The plan uses four subs of its own (%s) and never s1nc / t590h." % ", ".join(HIST_SUBS),
            "  4. THE COMPARATOR: the earlier A1 test compared a farm arm with a LOCAL document of 5 October on an older core; here the primary comparator is the SAME-LAUNCH farm parent (7 farm adaptive parent rows, and 10 farm static parent rows for the EURCAD and USDJPY parents that only have a local static document), the local document is the second column.",
            "  5. THE STATIC CAP JOB IS A SHAPE, NOT A PRECEDENT: flags = the realmoney flags + --static-mode, use_adx_gate False in the config (supervisor_worker refuses static mode otherwise).  remote_worker.py accepts the flag, but no static card of this pool was ever made through dispatch_configs; the mini-run proves it by number (M6: use_adx_gate False in the card, the flag in worker_flags, cycles different from the adaptive re-run).",
            "  6. THE WEAK-SIDE LADDER IS FLAT AT THE STATIC FACTOR for 3 of the 10 CHAMP cap arms (EURCHF 37ceee85, GBPCHF 2427976c, NZDUSD 8e373e9e: the cap acts only on the OTHER side there); every arm differs somewhere (a side, a knee from 3 to 12), the bite share is printed per row and scored (110).",
            "  7. RAND RE-RUNS ARE AN ADDITION: the registered debt names the CHAMP parents; the RAND parents (25) are the reading of 4 of 5 legs and are on the same old core; plan d3a_rand and the RAND stage of d3b are optional and costed apart.",
            "  8. heavy_gate.py counts scripts/t619_debts2.py with --mini as a heavy driver (pattern tNNN_*.py --mini): the mini-run computes on the farm only, but it waits for / is waited for by a neighbouring heavy driver; the local D4 job is deliberately gated by the same code.",
            "  9. THE SCORERS WERE EXERCISED ONLY ON FAKES: no document of any row exists yet; the self-test builds documents and cards at every word boundary of the predictions, the real files were exercised by the plan builders and the lints (all four plans lint-clean) and by the D4 tables.  The scoring time of d3a / d3b is the piggy-bank bisection of t354_short_ladder (a minute or two per card pair): 20 to 70 pairs.",
            "  10. D1 IS THE EARLY ERA ONLY (as the picks of s1n_cure were); the mid era of the 9 and 36 parents has no arm document and is typed as a DEBT of T-616.",
            "  11. D4: the local peak of the unit is 9532 MB at most against the 10000 bar (4.7 percent of room, Windows peak working set against the farm's ru_maxrss of 9726 MB): the job is allowed by the numbers and refused by code if the numbers change.",
            "  12. D4: the signed local tape of USDCAD 2010-05-20..2014-12-01 is ASSUMED present because local documents of that window exist; t485_reserve.run_history re-verifies it (ensure_signed, ensure_bars) and may build bars: this was not run here (no engine run by the builder), the first minute of the job says.",
            "  13. THE MINI-RUN IS ALSO A PART OF THE FULL PLANS: its seven jobs are rows of the plans (resume by key), so the full stages skip them; if the duty session deletes a mini document, the stage re-runs it."]


def d1_lines_design(d: dict) -> list:
    rows = d["rows"]
    c = part_counts(rows)
    by_leg = collections.defaultdict(lambda: collections.Counter())
    for r in rows:
        if r["part"] in ("d1a_arm", "d1b_arm"):
            by_leg[r["sym"]][r["part"]] += 1
    L = ["D1 (owner T-616): the by-construction statements of S1n",
         "  rows: D1a adaptive mdp arms %d + their farm adaptive parents %d (early); D1b static mdp arms %d + farm static parents %d (only the parents whose static document is LOCAL: EURCAD, USDJPY); D1c %d NZDCHF rows (static noop + static with %s -> %s, early and mid)." % (
             c.get("d1a_arm", 0), c.get("d1a_ctl", 0), c.get("d1b_arm", 0), c.get("d1b_ctl", 0), c.get("d1c_noop", 0) + c.get("d1c_arm", 0), D1C_PATCH_FIELD, next((r["config_patch"][D1C_PATCH_FIELD] for r in rows if r["part"] == "d1c_arm"), "?")),
         "  PER LEG (D1a arms | D1b arms): " + "; ".join("%s %d | %d" % (s, v["d1a_arm"], v["d1b_arm"]) for s, v in sorted(by_leg.items())),
         "  exposure of the candidates in the LOCAL adaptive parent document (baskets deeper than the raised stop; read before the predictions): D1a " + ", ".join("%s %s %s" % (r["sym"], r["parent"], r.get("exposure")) for r in rows if r["part"] == "d1a_arm"),
         "  D1b exposure range %s to %s (smallest: %s)" % (min(r.get("exposure") or 0 for r in rows if r["part"] == "d1b_arm"), max(r.get("exposure") or 0 for r in rows if r["part"] == "d1b_arm"), ", ".join("%s %s" % (r["sym"], r["parent"]) for r in rows if r["part"] == "d1b_arm" and (r.get("exposure") or 0) <= 3)),
         "  D1c: the champion's %s is %s (max open orders %s, lot cap %s, factor %.3f); the S1e static noop documents already hold sell baskets of %d or more levels: early %d (levels %s), mid %d (levels %s) - so the knee-11 arithmetic CAN be tested on the history path, which OUR tape (the twin: deepest sell 10 levels) cannot." % (
             D1C_PATCH_FIELD, d["d1c_base"].get(D1C_PATCH_FIELD), d["d1c_base"].get("max_open_orders_base_sell"), _f(d["d1c_base"].get("max_lot_base_sell"), "%.2f"), d["d1c_base"].get("multi_lots_factor_base_sell") or 0.0, D1C_KNEE,
             d["d1c_noop"]["early"]["exposure"], d["d1c_noop"]["early"]["levels"], d["d1c_noop"]["mid"]["exposure"], d["d1c_noop"]["mid"]["levels"])]
    return L


def d2_lines_design(d: dict) -> list:
    rows = [r for r in d["rows"] if r["part"] == "d2"]
    L = ["D2 (owner T-590): the 13 saved swap-off documents of 03.10 re-run on the current core (swap off, no patch, the champion's own card; USDCAD early is already re-run and identical, 845 cycles)",
         "  %-7s %-5s %9s %12s %9s  %s" % ("pair", "era", "cycles sv", "ticks sv", "seconds", "saved document")]
    for r in sorted(rows, key=lambda r: (r["sym"], ERAS.index(r["era"]))):
        L.append("  %-7s %-5s %9s %12s %9s  %s" % (r["sym"], r["era"], r.get("old_cycles"), r.get("old_ticks"), _f(r.get("old_seconds"), "%.0f"), r["old"]))
    return L


def d3_lines_design(d: dict) -> list:
    L = ["D3 (owner T-495): cap05 on the honest pool",
         "  D3a - the CHAMP parents without a re-run (%d): %s" % (len(d["rr_missing"]), ", ".join("%s %s" % kv for kv in d["rr_missing"])),
         "  D3a (optional) - RAND parents without a re-run: %d" % len(d["rr_rand_missing"]),
         "  D3b - the static twin: the first knee at which the cap x%.1f ladder differs from the parent's at the STATIC factor (per side; none = flat there), CHAMP arms (weak side marked *):" % CP.CAP_K]
    for r in d["d3b"]["rows"]:
        if r["role"] == "sarm" and r["tier"] == "champ":
            k = r["static_knee"]
            L.append("    %-7s %-14s buy %s%s sell %s%s   adaptive bite %.2f, knee %s" % (r["sym"], r["parent"], k.get("buy"), "*" if r["side"] == "buy" else " ", k.get("sell"), "*" if r["side"] == "sell" else " ", r.get("bite") or 0.0, r.get("knee")))
    return L


MINI_H = 0.6                                       # the judged mini-run: 5 history jobs of about 150 s and 2 job-server cards of about 450 s one at a time, plus the ssh, warm-up and memory-gate overhead of each


def chain_hours_lines(hist: list, d3: dict) -> list:
    """The wall time of the main chain and of the optional one, summed from the cost tables (stages one after the other: the farm streams run one at a time)."""
    h = sum(c["wall_s"] for c in hist) / 3600.0
    a = sum(c["wall_s"] for c in d3.get("d3a_champ", [])) / 3600.0
    b1 = sum(c["wall_s"] for c in d3.get("d3b", []) if c["stage"] == 1) / 3600.0
    b2 = sum(c["wall_s"] for c in d3.get("d3b", []) if c["stage"] == 2) / 3600.0
    r = sum(c["wall_s"] for c in d3.get("d3a_rand", [])) / 3600.0
    return ["CHAIN WALL TIME (estimate, hours): main chain = mini-run %.1f + hist %.2f + D3a CHAMP re-runs %.2f + D3b CHAMP static twin %.2f = %.1f; optional chain = D3a RAND re-runs %.2f + D3b RAND static twin %.2f + D4 local job 0.1 = %.1f" % (
        MINI_H, h, a, b1, MINI_H + h + a + b1, r, b2, r + b2 + 0.1)]


def design_lines(d: dict, env: Env = None) -> list:
    hist, d3 = d["cost"]
    L = []
    L += defect_lines(d)
    L.append("")
    L += d1_lines_design(d)
    L.append("")
    L += d2_lines_design(d)
    L.append("")
    L += d3_lines_design(d)
    L.append("")
    L += d4_lines(d["spec"], d["farm_peaks"], d["local_peaks"])
    L.append("")
    L.append("THE JUDGED MINI-RUN (dry description; the real one is `--mini`): 7 jobs ONE AT A TIME, each started with MemAvailable of at least %.0f GB; each of them is also a job of the full plans (resume by key), so nothing is run twice:" % MIN_AVAIL_GB)
    for tag, kind, r, why in d["mini"]:
        L.append("  %s  %-4s %-7s %-5s %-16s %s" % (tag, kind, r["sym"], r["era"], r["arm"] or "(control)", why))
    L.append("  judged by number: " + MINI_PRED)
    L.append("")
    L += cost_lines(hist, d3) + where_lines()
    L += chain_hours_lines(hist, d3)
    L.append("")
    L += prediction_lines()
    L.append("")
    L.append("COMMAND LINES (exact):")
    L += ["  " + c for c in command_lines()]
    L.append("CHAIN (logs/chains/T619_debts2_chain_plan.json, written by `--chain --write`; every farm step carries needs = %s):" % mini_need())
    for k, plan in sorted(chain_plans().items()):
        L.append("  chain %s (job %s, max_wait_h %s):" % (k, plan["job"], plan["max_wait_h"]))
        for s in plan["then"]:
            L.append("    - %s: %s%s%s" % (s["name"], " ".join(s["cmd"]), "  [heavy]" if s["heavy"] else "", "  needs " + s["needs"][0] if s.get("needs") else ""))
    L.append("")
    L.append("TYPED CAVEATS:")
    L += ["  - DEBT (owner T-616): the mid era of the 9 dropped and 36 static-flat parents is not run (D1 is early, as the picks were).",
          "  - DEBT (owner T-495): the static cap job through dispatch_configs has no precedent on this pool; M6 / M7 prove the route by number, not by a parity with a local engine run.",
          "  - DEBT (owner T-619): the scorers of d1 / d2 / d3a / d3b were exercised on fakes only; the first real score is the duty session's and must be read by an independent reader before any summary.",
          "  - " + SD.NO_ORACLE,
          "  - %s: the parents of one leg and era share ONE tape (the S1n rows are 14 price paths); the five cap legs come from ONE tape of 4.1 years; the 14 swap-off cells are 14 price paths of 7 pairs that share currencies; a count over such units is anti-conservative." % BORDER]
    L.append("")
    L.append("TEXT BLOCKS FOR THE DUTY SESSION (docs/tasks.yaml T-619, new fields; the duty session sets the time by date):")
    for k, v in sorted(registry_blocks(PRED_STAMP).items()):
        L.append("  %s: >" % k)
        L.append("    " + v)
    L.append("")
    L.append("PLAIN LANGUAGE (for the operator; every guess is marked ДОГАДКА):")
    L += plain_ru(d)
    return L


def plain_ru(d: dict) -> list:
    hist, d3 = d["cost"]
    hist_h = sum(c["wall_s"] for c in hist) / 3600.0
    n_hist = sum(c["jobs"] for c in hist)
    cap_h = (sum(c["wall_s"] for c in d3.get("d3a_champ", [])) + sum(c["wall_s"] for c in d3.get("d3b", []) if c["stage"] == 1)) / 3600.0
    cnt = part_counts(d["rows"])
    n_par = cnt.get("d1a_ctl", 0) + cnt.get("d1b_ctl", 0)
    n_rr = len(d["rr_missing"])
    return ["  Долги, которые остались после трёх пакетов, можно закрыть прогонами на ферме; здесь собраны планы на четыре из них. Ничего не запускалось: это планы, проверки, описание пробного прогона и расчёт стоимости.",
            "  Первый долг (S1n): у 7 из 9 'брошенных' родителей и у 34 из 36 родителей 'плоской статики' вывод 'рука не двигается' держался на арифметике лестницы лотов, а не на прогоне. План ставит по руке на каждого (и ещё %d родителей на ферме для честного сравнения), и отдельно проверяет колено 11 у NZDCHF на истории, где циклов продажи глубиной 11 уровней и больше достаточно (в старых файлах: %d в ранней эпохе, %d в средней), а на нашей ленте таких циклов нет." % (n_par, d["d1c_noop"]["early"]["exposure"], d["d1c_noop"]["mid"]["exposure"]),
            "  Второй долг (своп): 13 сохранённых документов 'без свопа' от 3 октября заново считаются на текущем ядре; один (USDCAD, ранняя эпоха) уже совпал. Если совпадёт всё, таблица слабой стороны остаётся как есть.",
            "  Третий долг (ограничение лота вдвое): не хватает перепрогонов девяти родителей на новом ядре (в задании было сказано '8', по плану их %d), и нет статического двойника, а живые боты работают в статике. План делает %d перепрогонов и 20 статических карточек (10 родителей и 10 рук)." % (n_rr, n_rr),
            "  Четвёртый долг (шаг): статическая рука с шагом x1.6 не имеет двойника на этом компьютере. Один локальный расчёт (USDCAD, ранняя эпоха, пик памяти около 9.5 ГБ при пороге 10) мог бы доказать совпадение для одной пары; средняя эпоха локально не считается (от 17 до 28 ГБ).",
            "  Стоимость: на ферме примерно %d заданий истории (около %.1f часа стенных, по одному потоку за раз) и около %.1f часа на сервере заданий; запуск цепочкой после пробного прогона из 7 заданий." % (n_hist, hist_h, cap_h),
            "  Ни один исход не меняет живых ботов, наборов и чемпионов: это измерения, а не решения; поиск по их итогам не назначается.",
            "  ДОГАДКА: самое вероятное - все руки совпадут с родителями (ставка 40 процентов на 'все 34', 85 на 'не меньше 32 из 34'), своп-документы совпадут почти все, а статическая рука ограничения лота проиграет примерно так же, как адаптивная (ставка 70 процентов на '6 из 10 и больше'). Это ставки, а не вычисления."]


def cmd_design(env: Env, write: str = DESIGN_REPORT) -> int:
    with S1.cached_cards():
        d = design_data(env)
        body = design_lines(d, env)
    head = ["T-619 P6b DEBTS 2: FARM PLANS THAT CURE THE DEBTS OWED BY P1-P3 (D1 S1n complement and knee 11, D2 swap-off re-runs, D3 cap05 re-runs and static twin, D4 local proof of a static step arm) - DESIGN",
            "%s: written %s (by date) by `python -X utf8 scripts/t619_debts2.py --design` from the plan files logs/t619/debts2/plan_{hist,d3a_champ,d3a_rand,d3b}.json (sha256 %s), the registries and documents named in the sections; script md5 %s; no engine run, no farm job, no ssh." % (
                PROV, time.strftime("%d.%m.%Y %H:%M"), "/".join(S1.file_sha(p)[:8] for p in (PLAN_HIST, PLAN_D3A["d3a_champ"], PLAN_D3A["d3a_rand"], PLAN_D3B)), script_md5()), ""]
    text = "\n".join(head + body) + "\n"
    with io.open(write, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    env.out("[T-619d2] design written to %s" % rel(write))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", choices=PLAN_NAMES)
    ap.add_argument("--write", action="store_true", help="with --plan / --chain: write the file")
    ap.add_argument("--out", help="with --design / --score: the report path")
    ap.add_argument("--check-plan", choices=PLAN_NAMES, metavar="PLAN")
    ap.add_argument("--cost", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--launch", choices=PLAN_NAMES, metavar="PLAN")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=ERAS)
    ap.add_argument("--legs")
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", choices=("d1", "d2", "d3a", "d3b", "d3b_rand", "d4"))
    ap.add_argument("--d4", action="store_true")
    ap.add_argument("--local-run", action="store_true")
    ap.add_argument("--chain", action="store_true")
    ap.add_argument("--design", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    env = Env()
    wait = a.wait_hours
    legs = [s for s in (a.legs or "").split(",") if s] or None
    if a.plan:
        return cmd_plan(env, a.plan, a.write)
    if a.check_plan:
        return cmd_check_plan(env, a.check_plan)
    if a.cost:
        return cmd_cost(env)
    if a.mini:
        return cmd_mini(env, a.dry, MINI_WAIT_H if wait is None else wait, a.report_only)
    if a.launch:
        if a.launch == "hist":
            return cmd_launch_hist(env, a.stage, a.era, a.dry, 0.0 if wait is None else wait)
        return cmd_launch_cap(env, a.launch, a.stage, legs, a.dry, 0.0 if wait is None else wait)
    if a.progress:
        return cmd_progress(env)
    if a.score:
        return cmd_score(env, a.score, a.out)
    if a.d4:
        return cmd_d4(env, a.local_run, 2.0 if wait is None else wait)
    if a.chain:
        return cmd_chain(env, a.write)
    if a.design:
        return cmd_design(env, a.out or DESIGN_REPORT)
    ap.print_help()
    return 0


# ============================================================================== self-test (starts no process, reads no repository file of its own, calls no engine and no farm)

import tempfile                                                                        # noqa: E402


@contextlib.contextmanager
def _st_patched(obj, **attrs):
    """Replace module attributes for the duration of a block (restored on exit)."""
    old = dict((k, getattr(obj, k)) for k in attrs)
    for k, v in attrs.items():
        setattr(obj, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(obj, k, v)


@contextlib.contextmanager
def _st_paths(td: str):
    """This module's output and plan paths moved into a temporary directory."""
    g = globals()
    keys = ("PLAN_HIST", "PLAN_D3A", "PLAN_D3B", "MINI_REPORT", "STATE_PATH", "D4_SPEC", "CHAIN_FILES", "UNIT_DIR", "DESIGN_REPORT", "EXPECT_COUNTS")
    old = dict((k, g[k]) for k in keys)
    g.update(PLAN_HIST=os.path.join(td, "plan_hist.json"), PLAN_D3A={"d3a_champ": os.path.join(td, "plan_d3a_champ.json"), "d3a_rand": os.path.join(td, "plan_d3a_rand.json")}, PLAN_D3B=os.path.join(td, "plan_d3b.json"),
             MINI_REPORT=os.path.join(td, "mini.txt"), STATE_PATH=os.path.join(td, "state.json"), D4_SPEC=os.path.join(td, "d4.json"), CHAIN_FILES={"main": os.path.join(td, "main_chain.json"), "optional": os.path.join(td, "opt_chain.json")},
             UNIT_DIR=os.path.join(td, "units"), DESIGN_REPORT=os.path.join(td, "design.txt"), EXPECT_COUNTS={"d1a_arm": 3, "d1a_ctl": 3, "d1b_arm": 6, "d1c_noop": 2, "d1c_arm": 2, "d2": 13})
    try:
        yield
    finally:
        g.update(old)


_RULES = {"new": True, "old": True}
_CHAMP = ("CAT_X", "abcd1234ef56")


def _st_cfg(**over) -> dict:
    c = {"mult_stop_base_buy": 5, "mult_stop_base_sell": 9, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "max_lot_base_buy": 12.0, "max_lot_base_sell": 10.0,
         "use_adx_gate": True, "use_probe": False}
    c.update(over)
    return c


def _st_cy(direction=1, levels=3, open_time="2010-06-01T00:00:00", closed=True, profit=1.0, close_time="2010-06-02T00:00:00", life=24.0) -> dict:
    return {"direction": direction, "levels": levels, "open_time": open_time, "close_time": close_time, "closed": closed, "profit": profit, "lifetime_hours": life}


def _st_doc(cycles, patch=None, static=False, swap="on", arm="x", driver="per_side", ticks=1000, sides=None, **kw) -> dict:
    d = {"symbol": "AUDCAD", "window": ["2010-05-20", "2014-12-01"], "catalog": _CHAMP[0], "run_id": _CHAMP[1], "arm": arm, "config_patch": dict(patch or {}), "static": static, "driver": driver, "swap": swap, "ticks": ticks,
         "cycles_raw": list(cycles), "deposit": 1.0e7, "seconds": 140.0, "peak_memory_mb": 9500.0}
    if sides is not None:
        d["sides"] = sides
    d.update(kw)
    return d


def _st_cand(sym="AUDCAD", par="f_aaaa0001", exposure=5, **over) -> dict:
    base = _st_cfg()
    pp = {"grid_step_base_pips_buy": 22}
    cfg = dict(base, **pp)
    c = {"sym": sym, "par": par, "ppatch": pp, "cfg": cfg, "base": base, "dep": {"mult_stop_base_buy": 8}, "notes": [], "fresh": {}, "exposure": exposure}
    c.update(over)
    return c


def _st_cands() -> dict:
    drop = [_st_cand("AUDCAD", "f_aaaa0001", 84), _st_cand("EURCAD", "f_bbbb0002", 3), _st_cand("GBPCAD", "f_cccc0003", 15)]
    flat = drop + [_st_cand("USDJPY", "f_dddd0004", 74), _st_cand("USDCAD", "f_eeee0005", 11), _st_cand("NZDCHF", "f_ffff0006", 1214)]
    return {"drop": drop, "flat": flat}


def _st_served(c):
    return {"USDJPY": "local", "EURCAD": "local"}.get(c["sym"], "farm:s19")


def _st_depth(cfg, up=3):
    return {"mult_stop_base_buy": int(cfg["mult_stop_base_buy"]) + up}, []


@contextlib.contextmanager
def _st_world():
    """The patches every plan test needs: the lot-ladder rules (switchable), the depth formula, the card reader of the farm path, the ladder lots of a config."""
    card = {"name": "card.json.gz", "sha": "0" * 64, "doc": {"config": {}}}
    with _st_patched(D, same_everywhere=lambda a, b, step=0.01: _RULES["new"], static_same=lambda a, b: _RULES["old"]), _st_patched(V, depth_raise_patch=_st_depth), \
            _st_patched(T14, card_of=lambda c, r: dict(card), job_files=lambda j, man=None: []), \
            _st_patched(S1, ladder_lots=_st_ladder):
        _RULES.update(new=True, old=True)
        yield


def _st_ladder(cfg, side):
    """A toy lot ladder: grows by 0.5 a knee (the buy side half as fast when the config has `cap`, the sell side times `sell_mult`), and no lot exceeds the side's max_lot_base."""
    k = 0.5 if (side == "buy" and cfg.get("cap")) else 1.0
    m = float(cfg.get("sell_mult", 1.0)) if side == "sell" else 1.0
    cap_lot = float(cfg.get("max_lot_base_%s" % side) or 1e9)
    return [min(1.0 + 0.5 * i * k * m, cap_lot) for i in range(15)]


def _st_swap0(sym, era):
    doc = _st_doc([_st_cy(1, 3), _st_cy(-1, 4)], swap="off", arm="control", ticks=900 + len(sym), seconds=100.0 + len(sym))
    return doc, "/fake/swap0/%s_%s.json.gz" % (sym, era), _CHAMP


def _st_env(td=None, **over):
    docs = over.pop("docs", {})
    cands = over.pop("cands", None) or _st_cands()
    done = over.pop("done", ({("NZDCHF", "f_zzzz9001")}, {("GBPCHF", "f_zzzz9002")}))
    kw = dict(out=lambda m: None, base_fn=lambda sym: _st_cfg(), champion_ref_fn=lambda sym: _CHAMP, fresh_of=lambda sym: {"patch": dict((c["par"], c["ppatch"]) for c in cands["flat"] if c["sym"] == sym)},
              problems=lambda sym, cfg: [], exists=lambda p: True, files_of=lambda j: [], manifest_fn=lambda: {"files": {}}, written=lambda j: None, read_doc=lambda p: docs.get(p), read_meta=lambda p: None,
              candidates_fn=lambda: cands, done_picks_fn=lambda: done, served_static_fn=_st_served, static_changes_fn=lambda base, syms: {"NZDCHF": {"dep": {"mult_stop_base_sell": 12}, "sides": {"sell": D1C_KNEE}}},
              noop_patch_fn=lambda base: {"max_spread": 50}, swap0_fn=_st_swap0, cap_plan_fn=lambda: {"schema": 1, "name": "cap05", "rows": [], "legs": {}}, sidecar_seconds=lambda sub, sym, arm, era: 150.0,
              unit_of=lambda p, sym, era, base: None, sleep=lambda s: None, clock=lambda: 0.0, local_core=lambda: EXPECT_CORE, tree_fn=lambda: "treedigest12")
    kw.update(over)
    return Env(**kw)


def _st_hist_rows(env=None):
    env = env or _st_env()
    rows, notes, info = build_hist(env)
    return env, rows, notes, info


def _st_consts(check, near) -> None:
    ids = [i for i, _p, _t in PRED]
    check(ids == list(range(90, 116)), "PRED: the ids run (90)..(115) without a gap")
    check(all(0.0 < p < 1.0 for _i, p, _t in PRED), "PRED: every probability is a guess strictly between 0 and 1")
    check(len(set(t for _i, _p, t in PRED)) == len(PRED), "PRED: no two predictions share a text")
    check(PRED_DIGEST == hashlib.md5(prediction_text().encode("utf-8")).hexdigest(), "PRED: the digest of the frozen text equals the md5 of prediction_text()")
    check(all(d.strip() for d in DECISIONS) and len(DECISIONS) == 6, "DECISIONS: six rules (D1 a/b, D1c, D2, D3a, D3b, D4), none empty")
    check(MINI_N == 7 and MINI_TAGS == tuple("M%d" % i for i in range(1, 8)) and set(MINI_WHAT) == set(MINI_TAGS), "the mini-run has seven tagged jobs and a sentence for each")
    check(mini_need() == "docs/reports/T619_debts2_mini.txt:SUMMARY: 7 of 7 jobs PASS", "the needs guard names the summary line of a clean mini-run")
    check(len(set(HIST_SUBS)) == 4 and "s1nc" not in HIST_SUBS and SD.SUB_C not in HIST_SUBS, "the four subs are new: no collision with s1nc or t590h")
    check(set(STAGE_OF) == set(KIND_OF_SUB.values()) and sorted(STAGE_OF.values()) == [1, 2, 3, 4], "stages 1..4 map to the four kinds")
    check(sum(EXPECT_COUNTS.values()) == 7 + 7 + 34 + 2 + 2 + 13 and EXPECT_COUNTS["d1b_arm"] == 34 and EXPECT_COUNTS["d2"] == 13, "the registry counts: 7 + 7 + 34 + 4 + 13 rows (parents of D1b are conditional)")
    check(D2_SKIP == (("USDCAD", "early"),), "D2 skips exactly the cell that is already re-run")
    check(PER_PAIR_D2["USDCAD"][0] is None and set(PER_PAIR_D2) == set(SD.C_LEGS), "the per-pair table of D2 covers the seven pairs, USDCAD early is 'done'")
    check(set(PER_LEG_D3B) == set(CP.CAP_LEGS) and set(PER_LEG_D1B) == set(T14.PAIRS), "the per-leg tables cover the cap legs and the seven history pairs")
    check(P91_MIN == 7 and P93_MIN == 6 and P94_ALL == 34 and P95_MIN == 32 and P96_MIN == 30 and P102_ALL == 13 and P103_MIN == 11, "the bars of D1 and D2 are those of the written text")
    check(P105_MIN == 8 and (P107_LO, P107_HI) == (7, 9) and P108_MIN == 20 and P109_MIN == 8 and P110_MIN == 8 and P111_MIN == 6 and P112_MIN == 8 and P113_MIN == 7, "the bars of D3 are those of the written text")
    check(all(("(%d)" % i) in "\n".join(prediction_lines()) for i in ids), "prediction_lines prints every prediction")
    check(BORDER in "\n".join(DECISIONS) and PROV == "ПРОИСХОЖДЕНИЕ", "the typed caveat words and the provenance word come from the project's own modules")
    check(DEFAULT_S == {"early": 150.0, "mid": 330.0} and STATIC_FLAG == "--static-mode" and START_S == 45.0 and LOCAL_PEAK_BAR_MB == 10000.0 and D1C_KNEE == 11 and MINI_MIN_DIFF == 0.01 and DRIFT_BAR == 0.01, "the estimates and the flag name the farm and the engine know are pinned by their literals")


def _st_helpers(check, near) -> None:
    check(champ_text("C", "abcdef123456") == "C/abcdef12", "champ_text cuts the run id to 8 characters")
    check(mdp_name("f_abcd1234") == "mdp_abcd1234", "mdp_name drops the f_ prefix")
    check(static_catalog_of("run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30").replace("\\", "/") == "run_catalog/T619_CAP05S_SELL_AUDCAD_PAD0p30", "static_catalog_of: a new static catalog, never the pool's")
    try:
        static_catalog_of("run_catalog/OTHER")
        check(False, "static_catalog_of refuses a catalog that is not a pool")
    except ValueError:
        check(True, "static_catalog_of refuses a catalog that is not a pool")
    with _st_world():
        a, b = _st_cfg(), _st_cfg(cap=1)
        k = static_knees(a, b)
        check(k["buy"] == 2 and k["sell"] is None, "static_knees: the first knee where the lots differ (1-based) and None where they never do")
    check(fleet_by_memory(14964) == 10 and fleet_by_memory(27369, cap=5) == 5 and fleet_by_memory(27369) == 6 and fleet_by_memory(200000) == 0, "fleet_by_memory: 10 early, 5 mid (cap), 6 mid uncapped, 0 when one job does not fit")
    check(pct(0.5) == "50.0" and pct(None) == "n/a" and num(3.0) == "3", "pct and num format as the project's helpers do")
    with tempfile.TemporaryDirectory() as td:
        p = write_json({"b": 1, "a": [1, 2]}, os.path.join(td, "sub", "x.json"))
        check(load_json(p) == {"a": [1, 2], "b": 1}, "write_json / load_json round-trip, creating the directory")
    check(rel(os.path.join(ROOT, "scripts", "x.py")) == "scripts/x.py", "rel: a path inside the repository is relative with forward slashes")
    check(item(91, True, "v")["p"] == 0.65 and item(91, None, "v")["hit"] is None and word_of_hit({"hit": None, "incomplete": True}) == "INCOMPLETE" and word_of_hit({"hit": True}) == "HIT", "item and word_of_hit carry the written probability and the INCOMPLETE word")


def _st_plan_d1(check, near) -> None:
    with _st_world():
        env, rows, notes, info = _st_hist_rows()
        c = part_counts(rows)
        check(c == {"d1a_arm": 3, "d1a_ctl": 3, "d1b_arm": 6, "d1b_ctl": 2, "d1c_arm": 2, "d1c_noop": 2, "d2": 13}, "build_hist: 3 + 3 D1a rows, 6 static arms + 2 local-served parents, 4 NZDCHF rows, 13 swap-off rows: %s" % c)
        check(info["own_static_parents"] == 2 and info["served"].get("local") == 2 and info["served"].get("farm:s19") == 4, "the farm static parent rows are emitted only where the reference would be LOCAL")
        arms = [r for r in rows if r["part"] == "d1b_arm"]
        check(all(r["ref"]["sub"] == (SUB_D1B if r["sym"] in ("USDJPY", "EURCAD") else "s19") for r in arms), "a static arm's reference is the own farm parent (local-served) or the s19 document")
        a1 = [r for r in rows if r["part"] == "d1a_arm"]
        check(all(r["sub"] == SUB_D1A and not r["static"] and r["stage"] == 1 and r["era"] == "early" and r["scaled"] == {"mult_stop_base_buy": 8} for r in a1), "D1a arms: adaptive, sub t619da, stage 1, early, the raised stop in `scaled`")
        check(all(r["sub"] == SUB_D1B and r["static"] and r["stage"] == 3 for r in rows if r["part"].startswith("d1b")), "D1b rows: static, sub t619db, stage 3")
        check(a1[0]["config_patch"] == {"grid_step_base_pips_buy": 22, "mult_stop_base_buy": 8} and a1[0]["arm"] == "mdp_aaaa0001" and a1[0]["parent"] == "f_aaaa0001", "an arm carries the parent's draw patch plus the raised stop, named mdp_<hex>")
        ctl = [r for r in rows if r["part"] == "d1a_ctl"]
        check(all(r["config_patch"] == {"grid_step_base_pips_buy": 22} and r["arm"] == r["parent"] and not r["static"] for r in ctl), "a farm parent row is the parent's draw patch under its own name")
        check(all(r["champion"] == "CAT_X/abcd1234" and r["catalog"] == "CAT_X" and r["run_id"] == "abcd1234" for r in rows), "every row names its card and the champion text")
        done_a2 = {("USDJPY", "f_dddd0004")}
        rows2, _n, info2 = build_hist(_st_env(done_picks_fn=lambda: (set(), done_a2)))
        check(part_counts(rows2)["d1b_arm"] == 5 and not any(r["sym"] == "USDJPY" and r["part"] == "d1b_arm" for r in rows2), "the complement drops a parent that already ran (A2 done)")
        check(all(r["sym"] != "NZDCHF" or r["part"].startswith("d1c") or r["part"] == "d2" or r["parent"] != "f_zzzz9001" for r in rows), "the done picks never appear")
        try:
            plan_d1(_st_cands(), set(), set(), lambda s: _CHAMP, _st_served, lambda sym, cfg: ["bad"])
            check(False, "plan_d1 refuses an invalid config")
        except SystemExit:
            check(True, "plan_d1 refuses an invalid config")
        r1, n1, i1 = plan_d1(_st_cands(), set(), set(), lambda s: _CHAMP, lambda c: None, lambda sym, cfg: [])
        check(i1["own_static_parents"] == 6 and i1["served"] == {"none": 6}, "a parent served nowhere gets an own farm row")
        check(plan_summary(rows).endswith("= %d jobs" % len(rows)) and "stage 4 d2 mid" in plan_summary(rows), "plan_summary counts stage, part and era")
        order = [r["stage"] for r in rows]
        check(order == sorted(order), "build_hist sorts the rows by stage")


def _st_plan_d1c_d2(check, near) -> None:
    with _st_world():
        env, rows, notes, info = _st_hist_rows()
        c1 = [r for r in rows if r["part"].startswith("d1c")]
        arm = [r for r in c1 if r["part"] == "d1c_arm"]
        check(len(c1) == 4 and {r["era"] for r in c1} == set(ERAS) and all(r["static"] and r["sub"] == SUB_D1C and r["stage"] == 2 for r in c1), "D1c: four static rows, both eras, sub t619dc, stage 2")
        check(all(r["config_patch"] == {D1C_PATCH_FIELD: 12} and r["arm"] == "sell12" and r["first_knee"] == {"sell": D1C_KNEE} and r["control"] == {"sub": SUB_D1C, "arm": "noop"} and r["s1e_ref"] == {"sub": "s1e", "arm": "noop"} for r in arm), "D1c arm: the raised sell stop only, the control is the noop row, the S1e noop is the second reference")
        check(all(r["config_patch"] == {"max_spread": 50} for r in c1 if r["part"] == "d1c_noop"), "D1c noop: the no-op patch of the champion")
        try:
            build_hist(_st_env(static_changes_fn=lambda base, syms: {"NZDCHF": {"dep": {"mult_stop_base_sell": 12}, "sides": {"sell": 9}}}))
            check(False, "build_hist refuses a ladder whose first changed knee is not 11")
        except SystemExit:
            check(True, "build_hist refuses a ladder whose first changed knee is not 11")
        try:
            build_hist(_st_env(static_changes_fn=lambda base, syms: {}))
            check(False, "build_hist refuses when the static ladder does not change")
        except SystemExit:
            check(True, "build_hist refuses when the static ladder does not change")
        d2 = [r for r in rows if r["part"] == "d2"]
        check(len(d2) == 13 and not any((r["sym"], r["era"]) == ("USDCAD", "early") for r in d2) and sum(1 for r in d2 if r["era"] == "early") == 6, "D2: 13 rows, USDCAD early skipped, 6 early + 7 mid")
        check(all(r["swap"] == "off" and r["arm"] == "" and r["config_patch"] == {} and not r["static"] and r["sub"] == SUB_D2 and r["stage"] == 4 and r["old"] and r["old_ticks"] for r in d2), "D2 rows: swap off, the control, no patch, sub t619d2, stage 4, the saved document recorded")
        check(all(r["deposit"] == 1.0e7 for r in d2), "D2 rows keep the deposit of the saved document")
        try:
            plan_d2(lambda s, e: (_st_doc([_st_cy()], swap="on"), "p", _CHAMP))
            check(False, "plan_d2 refuses a document that is not swap off")
        except SystemExit:
            check(True, "plan_d2 refuses a document that is not swap off")
        try:
            plan_d2(lambda s, e: (None, "p", None))
            check(False, "plan_d2 refuses an unreadable document")
        except SystemExit:
            check(True, "plan_d2 refuses an unreadable document")
        r_, n_ = plan_d2(_st_swap0, skip=())
        check(len(r_) == 14 and len(n_) == 0, "plan_d2 without a skip list emits the 14 cells")
        jobs = jobs_of(rows)
        check(len(jobs) == len(rows) and len({j["key"] for j in jobs}) == len(jobs), "jobs_of: one job per row, one key per job")
        check(all(j["catalog"] == "CAT_X" and j["run_id"] == "abcd1234" for j in jobs) and all(j["swap"] == "off" for j, r in zip(jobs, rows) if r["part"] == "d2"), "jobs_of: the row's own card and swap switch")
        check(all(j["static"] == bool(r["static"]) for j, r in zip(jobs, rows)), "jobs_of: the static flag follows the row")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t619_debts2 self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _st_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _st_body() -> int:
    bad = []
    n_checks = [0]

    def check(cond, msg):
        n_checks[0] += 1
        if not cond:
            bad.append(msg)

    def near(a, b, tol=1e-9):
        return abs(a - b) <= tol * max(1.0, abs(a), abs(b))
    t0 = time.time()
    quiet = io.StringIO()
    for name in SECTIONS:
        try:
            fn = globals()[name]
            with contextlib.redirect_stdout(quiet):
                fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (name, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t619_debts2 self-test FAILED: %d of %d checks" % (len(bad), n_checks[0]))
        return 1
    print("self-test t619_debts2: OK (%d checks, %.1f s)" % (n_checks[0], time.time() - t0))
    return 0


SECTIONS = ("_st_consts", "_st_helpers", "_st_plan_d1", "_st_plan_d1c_d2", "_st_lint_hist", "_st_lint_cases", "_st_cap_plans", "_st_cap_lints", "_st_cost", "_st_judges", "_st_mini", "_st_score_d1", "_st_score_d1c", "_st_score_d2",
            "_st_score_d3", "_st_records", "_st_d4", "_st_chain_design", "_st_commands", "_st_gaps1", "_st_gaps2", "_st_gaps3", "_st_gaps4", "_st_gaps5", "_st_gaps6", "_st_gaps7", "_st_gaps8", "_st_gaps9", "_st_gaps10", "_st_gaps11")


def _st_has(rep: dict, text: str) -> bool:
    return any(text in p for p in rep["problems"])


def _st_mut(rows: list, pred, **chg) -> list:
    out, done = [], False
    for r in rows:
        r = json.loads(json.dumps(r))
        if not done and pred(r):
            r.update(chg)
            done = True
        out.append(r)
    return out


def _st_lint_hist(check, near) -> None:
    with _st_world():
        env, rows, _n, _i = _st_hist_rows()
        rep = lint_hist(rows, env, complete=False)
        check(rep["problems"] == [] and rep["n"] == len(rows) and rep["to_run"] == len(rows) and len(rep["keys"]) == len(rows), "lint_hist: a clean plan has no problem and one key per job: %s" % rep["problems"][:3])
        check(_st_has(lint_hist(rows, env, complete=True), "the plan holds 3 rows of d1a_arm, the registry numbers say 7") and _st_has(lint_hist(rows, env, complete=True), "13 rows of d2") is False, "lint_hist: the counts are checked against the registry numbers (the fake plan has 3 dropped parents)")
        check(rep["by"] and sum(rep["by"].values()) == len(rows), "lint_hist: the counts by (stage, route, era, lever) add up")
        check(isinstance(lint_hist(rows, _st_env(exists=lambda p: "t485_hist" not in p), complete=False)["warnings"], list), "lint_hist: the warnings are a list")
        miss = [r for r in rows if r["part"] == "d1a_arm"][0]
        w = lint_hist(rows, _st_env(exists=lambda p: "t485_hist" not in p), complete=False)
        check(any("local f_ parent document is missing" in x for x in w["warnings"]) and not w["problems"], "lint_hist: the missing local f_ parent is named in a warning")
        check(miss["ref"] == {"sub": SUB_D1A, "arm": miss["parent"]}, "the D1a arm names its own farm parent as the reference")


def _st_lint_cases(check, near) -> None:
    with _st_world():
        env, rows, _n, _i = _st_hist_rows()
        lh = lambda rs, e=None, **kw: lint_hist(rs, e or env, complete=False, **kw)             # noqa: E731
        check(_st_has(lh([dict((k, v) for k, v in rows[0].items() if k != "stage")] + rows[1:]), "lacks stage"), "lint: a row without a required field is named")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", stage=3)), "part, kind, sub and stage disagree"), "lint: a D1a arm in the wrong stage")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", sub=SUB_D1B)), "part, kind, sub and stage disagree"), "lint: a D1a arm in the static sub")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", era="mid")), "a D1 row is early, per-side, static exactly for D1b"), "lint: a D1 row in the mid era")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", static=True)), "a D1 row is early, per-side, static exactly for D1b"), "lint: a D1a arm on the static route")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", parent="f_nope0000")), "is not in the seed-1004 draw"), "lint: a parent that is not in the draw")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", scaled={"mult_stop_base_buy": 9})), "differ from the mdp formula"), "lint: a scaled field that is not the mdp formula")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", arm="mdp_wrong")), "the name is not mdp_<hex of the parent>"), "lint: a wrongly named arm")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_ctl", config_patch={})), "carries the parent's draw patch"), "lint: a parent row with another patch")
        _RULES["new"] = False
        check(_st_has(lh(rows), "the corrected rule KEEPS this arm"), "lint: a D1a arm the corrected rule keeps is not a dropped parent")
        _RULES["new"] = True
        _RULES["old"] = False
        check(_st_has(lh(rows), "the ladder at the static factor CHANGES"), "lint: a D1b arm whose static ladder changes is not static-flat")
        _RULES["old"] = True
        done = ({(r["sym"], r["parent"]) for r in rows if r["part"] == "d1a_arm"}, set())
        check(_st_has(lh(rows, _st_env(done_picks_fn=lambda: done)), "already in the rows of the plan s1n_cure"), "lint: a parent of the earlier plan is not part of the complement")
        no_ctl = [r for r in rows if r["part"] != "d1a_ctl"]
        check(_st_has(lh(no_ctl), "the farm adaptive parent row is not in the plan"), "lint: a D1a arm without its farm parent")
        no_sctl = [r for r in rows if r["part"] != "d1b_ctl"]
        check(_st_has(lh(no_sctl), "the static parent row named as the reference is not in the plan"), "lint: a D1b arm whose own static parent row is gone")
        check(_st_has(lh(rows, _st_env(exists=lambda p: "s19" not in p)), "reference document of the sub s19 is not on disk"), "lint: a farm static reference that is not on disk")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1b_arm" and r["ref"]["sub"] == "s19", ref={"sub": "x", "arm": "y"})), "no reference named"), "lint: a static arm with no usable reference")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1c_arm", config_patch={D1C_PATCH_FIELD: 9})), "raises"), "lint: D1c must RAISE the sell stop above the champion's")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1c_arm", first_knee={"sell": 9})), "first changed knee"), "lint: D1c names the first changed knee")
        check(_st_has(lh(rows, _st_env(static_changes_fn=lambda base, syms: {"NZDCHF": {"dep": {"mult_stop_base_sell": 13}, "sides": {"sell": D1C_KNEE}}})), "does not first change at sell knee"), "lint: D1c patch value that is not the ladder's")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1c_arm", control={"sub": SUB_D1C, "arm": "x"})), "the control is not the noop row"), "lint: D1c control")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1c_noop", config_patch={"max_spread": 9})), "no-op patch"), "lint: D1c noop patch")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1c_noop", static=False)), "static per-side champion"), "lint: D1c must be static")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d2", swap="on")), "swap off"), "lint: a D2 row with the swap on")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d2", config_patch={"a": 1}, arm="x")), "swap off"), "lint: a D2 row with a patch")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d2", sym="USDCAD", era="early")), "already re-run and identical"), "lint: the already re-run cell is not a row")
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d2", old_ticks=None)), "no tick count"), "lint: a D2 row without the tick count")
        check(_st_has(lh(rows, _st_env(exists=lambda p: "swap0" not in p and "fake" not in p)), "is gone"), "lint: a missing saved swap-off document")
        check(_st_has(lh(rows, _st_env(champion_ref_fn=lambda s: ("CAT_X", "ffff0000"))), "champion of today"), "lint: the champion moved since the plan was built")
        check(_st_has(lh(rows, _st_env(problems=lambda sym, cfg: ["boom"])), "validate()"), "lint: validate() problems of the engine are reported")
        check(_st_has(lh(rows + [rows[0]]), "duplicate job keys"), "lint: one key per job")
        check(_st_has(lh(rows, _st_env(files_of=lambda j: [{"rel": "t.parquet"}])), "tape files not verified"), "lint: a tape the farm manifest does not hold")
        check(_st_has(lint_hist(rows, env, complete=True), "the registry numbers say"), "lint: the counts of the registry")


class _FakeCP:
    """The stand-in for t619_clean_pairs.Env: pool cards with configs, arm cards, flags, slot price, fingerprint."""

    def __init__(self, flags=("--interleaved", "--enable-swap"), probe=False, cards=None, fp_fail=False, cycles=None):
        self._flags = list(flags)
        self.probe = probe
        self.cards = cards if cards is not None else {}
        self.fp_fail = fp_fail
        self.slot_fn = lambda sym: 12500.0
        self.out = lambda m: None
        self.sleep = lambda s: None
        self.cycles = cycles or {}
        self.dispatched = []
        self.fail_dispatch = False
        self.fail_msg = "worker died"
        self.same_arm = False

    def dispatch(self, sym, side, catalog, jobs, log=None):
        """Writes a card for every job (the static twin: the job's config, the static flags, the planned fingerprint, the predicted core)."""
        self.dispatched.append((sym, sorted(jobs)))
        if self.fail_dispatch:
            return {}, dict((k, self.fail_msg) for k in jobs)
        cat = CP.rel(catalog)                                  # the cap launcher joins its own ROOT to the row's catalog: map it back the same way
        for key, cfg in jobs.items():
            cyc = self.cycles.get(key[:2], [_st_cy(1, 3 + len(key) % 3), _st_cy(-1, 4)])
            self.cards[(cat, key)] = {"config": dict(cfg), "worker_flags": list(self._flags), "input_fp": self.fp_fn(sym, cfg, self._flags), "window": ["2022-06-01", "2026-07-01"],
                                      "payload": {"cycles": cyc + ([_st_cy(1, 9)] if (key.startswith("sc_") and not self.same_arm) else []), "total_seconds": 450.0, "peak_memory_mb": 11000.0, "tick_count": 5, "provenance": {"core_sha256": EXPECT_CORE + "ff"}, "stop_out": {}}}
        return {}, {}

    def stamp(self, catalog, key, cfg, sym):
        return "stamped"

    def flags(self):
        return list(self._flags)

    def pool_catalog(self, sym):
        return os.path.join(ROOT, "run_catalog", "T274_POOL_%s_%s_PAD0p30" % (CP.SIDE_OF[sym].upper(), sym))

    def parent_config(self, sym, side, parent):
        return _st_cfg(max_lot_base_buy=12.0, max_lot_base_sell=10.0, use_probe=self.probe, spread_pad_pips=0.3)

    def parent_card(self, sym, side, parent):
        return {"config": self.parent_config(sym, side, parent), "worker_flags": list(self._flags), "window": ["2022-06-01", "2026-07-01"],
                "payload": {"cycles": list(self.cycles.get("pool", [_st_cy(1, 3), _st_cy(-1, 4)])), "tick_count": 5, "provenance": {"core_sha256": CP.POOL_CORE + "00"}, "total_seconds": 430.0, "peak_memory_mb": 10000.0}}

    def arm_card(self, catalog_rel, key):
        return self.cards.get((catalog_rel, key))

    def fp_fn(self, sym, cfg, flags):
        if self.fp_fail:
            raise RuntimeError(self.fp_fail if isinstance(self.fp_fail, str) else "no fp")
        return "fp-" + hashlib.md5(json.dumps([sym, cfg, list(flags)], sort_keys=True, default=str).encode("utf-8")).hexdigest()[:8]


def _st_cap_plan(first: str = "pool_aaaa1111") -> dict:
    rows = []
    legs = {}
    for sym in ("AUDCAD", "NZDUSD"):
        side = CP.SIDE_OF[sym]
        pool = rel(os.path.join(ROOT, "run_catalog", "T274_POOL_%s_%s_PAD0p30" % (side.upper(), sym)))
        legs[sym] = {"champion": "pool_00000000", "picks": {"champ_fwd": first, "champ_back": "pool_bbbb2222"}, "rand": ["pool_cccc3333"]}
        for parent, tier, dirs in ((first, "champ", ["fwd"]), ("pool_bbbb2222", "champ", ["back"]), ("pool_cccc3333", "rand", ["fwd", "back"])):
            base = {"plan": "cap05", "kind": "cap05", "era": "ours", "sym": sym, "side": side, "parent": parent, "catalog": rel(CP.arm_catalog_of(os.path.join(ROOT, pool))), "pool_catalog": pool, "est_s": 400.0, "est_mb": 11000.0}
            rows.append(dict(base, tier=tier, dirs=dirs, arm=CP.arm_key(parent), patch={"max_lot_base_buy": 6.0, "max_lot_base_sell": 5.0}, parent_values={"max_lot_base_buy": 12.0, "max_lot_base_sell": 10.0},
                             stage=1 if tier == "champ" else 2, bite=0.5, knee=5))
            if tier == "champ":
                rows.append(dict(base, tier="rerun", dirs=[], arm=CP.arm_key(parent, "rr"), patch={}, parent_values={}, stage=3, bite=0.0, knee=None))
    return {"schema": 1, "name": "cap05", "built": "27.10.2026 01:00", "window": ["2022-06-01", "2026-07-01"], "k": 0.5, "seed": 619, "rand_k": 5, "flags": ["--interleaved", "--enable-swap"], "core_expected": EXPECT_CORE,
            "pool_core": CP.POOL_CORE, "legs": legs, "rows": rows}


def _st_cap_env(cap=None, cp=None, cps=None, **over):
    cap = cap or _st_cap_plan()
    cp = cp or _FakeCP()
    cps = cps or _FakeCP(flags=list(cp.flags()) + [STATIC_FLAG])
    return _st_env(cap_plan_fn=lambda: cap, cp=cp, cps=cps, **over), cap


def _st_cap_plans(check, near) -> None:
    with _st_world():
        env, cap = _st_cap_env()
        pc = plan_d3a(cap, "champ")
        pr = plan_d3a(cap, "rand")
        arms = [r for r in cap["rows"] if r["tier"] != "rerun"]
        check(pc["name"] == "cap05" and pc["d3a_tier"] == "champ" and len([r for r in pc["rows"] if r["tier"] == "rerun"]) == 4 and len([r for r in pc["rows"] if r["tier"] != "rerun"]) == len(arms), "plan_d3a champ: every arm row and the 4 CHAMP re-run rows")
        check(len([r for r in pr["rows"] if r["tier"] == "rerun"]) == 2 and all(r["patch"] == {} and r["stage"] == 3 and r["arm"].startswith("rr_") and r["dirs"] == [] for r in pr["rows"] if r["tier"] == "rerun"), "plan_d3a rand: one empty-patch re-run row per RAND parent")
        check(pc["rows"] == sorted(pc["rows"], key=lambda r: (r["stage"], r["sym"], r["parent"])), "plan_d3a: rows sorted by stage, leg, parent")
        check(plan_d3a(cap, "champ") == pc and "rows" in pc and pc["from"].endswith("plan_cap05.json"), "plan_d3a is deterministic and names its source")
        flags = env.static_flags()
        pb = plan_d3b(cap, env.cp.parent_config, flags)
        check(pb["name"] == "cap05s" and pb["flags"] == flags and flags[-1] == STATIC_FLAG and pb["static_flag"] == STATIC_FLAG, "plan_d3b: the static flag is the last flag of the plan")
        sp = [r for r in pb["rows"] if r["role"] == "sparent"]
        sa = [r for r in pb["rows"] if r["role"] == "sarm"]
        check(len(sp) == 6 and len(sa) == 6 and all(r["patch"] == {"use_adx_gate": False} for r in sp), "plan_d3b: a static parent row (use_adx_gate False) and a static arm row for each of the 6 parents")
        check(all(r["patch"] == {"max_lot_base_buy": 6.0, "max_lot_base_sell": 5.0, "use_adx_gate": False} for r in sa), "plan_d3b: the arm = the cap05 cap patch + use_adx_gate False")
        check(all(r["catalog"].replace("\\", "/").split("/")[-1].startswith("T619_CAP05S_") and r["catalog"] != r["pool_catalog"] for r in pb["rows"]), "plan_d3b: the cards go into a NEW static catalog")
        check({r["stage"] for r in pb["rows"] if r["tier"] == "champ"} == {1} and {r["stage"] for r in pb["rows"] if r["tier"] == "rand"} == {2}, "plan_d3b: CHAMP stage 1, RAND stage 2")
        check(all(r["arm"] in ("sp_" + r["parent"].split("_", 1)[1], "sc_" + r["parent"].split("_", 1)[1]) for r in pb["rows"]), "plan_d3b: card keys sp_<hex> / sc_<hex>")
        check(all(r["static_knee"] == {"buy": 2, "sell": 2} or r["role"] == "sparent" for r in pb["rows"]) or all("static_knee" in r for r in pb["rows"]), "plan_d3b: every row records its static knees")
        check(plan_d3b(cap, env.cp.parent_config, flags, tiers=("champ",))["rows"] == [r for r in pb["rows"] if r["tier"] == "champ"], "plan_d3b: a tier filter keeps the same rows")
        check(d3_counts(pb) == "stage 1 champ sarm 4, stage 1 champ sparent 4, stage 2 rand sarm 2, stage 2 rand sparent 2 = 12 jobs", "d3_counts spells stage, tier, role")
        check(len(cap_to_run(env, pc, 3)) == 4 and len(cap_to_run(_st_cap_env(cp=_FakeCP(cards={(pc["rows"][-1]["catalog"], pc["rows"][-1]["arm"]): {}}))[0], pc, 3)) == 3, "cap_to_run counts the rows without a card")
        check(os.path.basename(static_catalog_of(os.path.join(ROOT, cap["rows"][0]["pool_catalog"]))) == "T619_CAP05S_SELL_AUDCAD_PAD0p30", "static_catalog_of on a real-shaped pool path")


def _st_cap_lints(check, near) -> None:
    with _st_world(), _st_patched(CP, lint_cap=lambda plan, env: {"problems": [], "notes": [], "n": len(plan["rows"])}):
        env, cap = _st_cap_env()
        pc, pr = plan_d3a(cap, "champ"), plan_d3a(cap, "rand")
        rep = lint_d3a(pc, env, cap, "champ")
        check(rep["problems"] == [] and rep["total"] == 4 and rep["have"] == 0, "lint_d3a: a clean champ plan (4 re-runs, none present)")
        check(lint_d3a(pr, env, cap, "rand")["problems"] == [], "lint_d3a: a clean rand plan")
        check(any("are not the RAND parents" in p for p in lint_d3a(pc, env, cap, "rand")["problems"]), "lint_d3a: the re-run parents are those of the tier")
        bad = dict(pc, rows=[dict(r, patch={"max_lot_base_buy": 1.0}) if r["tier"] == "rerun" else r for r in pc["rows"]])
        check(any("no patch and sits in stage 3" in p for p in lint_d3a(bad, env, cap, "champ")["problems"]), "lint_d3a: a re-run row carries no patch")
        bad2 = dict(pc, rows=[dict(r, patch={"max_lot_base_buy": 1.0}) if r["tier"] == "champ" else r for r in pc["rows"]])
        check(any("arm rows of the plan differ" in p for p in lint_d3a(bad2, env, cap, "champ")["problems"]), "lint_d3a: the arm rows are those of the cap05 plan")
        stub = _FakeCP(cards={(r["catalog"], r["arm"]): {} for r in pc["rows"] if r["tier"] == "rerun"})
        check(lint_d3a(pc, _st_cap_env(cap, cp=stub)[0], cap, "champ")["have"] == 4, "lint_d3a counts the re-run cards present")
        pb = plan_d3b(cap, env.cp.parent_config, env.static_flags())
        rb = lint_d3b(pb, env, cap)
        check(rb["problems"] == [] and rb["n"] == 12, "lint_d3b: a clean static plan: %s" % rb["problems"][:3])
        L = lambda p, e=env: lint_d3b(p, e, cap)                                            # noqa: E731
        check(_st_has(L(dict(pb, name="cap05")), "not a cap05s plan"), "lint_d3b: the name")
        check(_st_has(L(dict(pb, window=["2020-01-01", "2021-01-01"])), "plan window"), "lint_d3b: the window")
        check(_st_has(L(dict(pb, k=0.75)), "plan dose"), "lint_d3b: the dose")
        check(_st_has(L(dict(pb, flags=env.cp.flags())), "plan flags differ"), "lint_d3b: the plan must carry the static flags")
        check(_st_has(L(dict(pb, static_flag="--other")), "static flag"), "lint_d3b: the static flag is named")
        check(_st_has(L(dict(pb, legs={})), "legs record"), "lint_d3b: the legs record is the cap05 plan's")
        check(_st_has(L(dict(pb, core_expected="deadbeef")), "plan expects core"), "lint_d3b: the expected core of the plan is the predicted one")
        check(any("plan expects core" in p for p in lint_d3a(dict(pc, core_expected="deadbeef"), env, cap, "champ")["problems"]), "lint_d3a: the expected core of the plan is the predicted one")
        check(_st_has(L(dict(pb, rows=_st_mut(pb["rows"], lambda r: r["role"] == "sarm", catalog="run_catalog/T619_CAP05_X"))), "static catalog"), "lint_d3b: the catalog must be the static one")
        check(_st_has(L(dict(pb, rows=_st_mut(pb["rows"], lambda r: r["role"] == "sarm", arm="sc_wrong"))), "card key is not"), "lint_d3b: the card key")
        check(_st_has(L(dict(pb, rows=_st_mut(pb["rows"], lambda r: r["role"] == "sarm", patch={"use_adx_gate": False}))), "is not"), "lint_d3b: the arm patch is the cap patch + use_adx_gate False")
        check(_st_has(L(dict(pb, rows=_st_mut(pb["rows"], lambda r: r["role"] == "sparent", patch={}))), "is not"), "lint_d3b: the parent patch is use_adx_gate False")
        check(_st_has(L(dict(pb, rows=_st_mut(pb["rows"], lambda r: r["role"] == "sarm", static_knee={"buy": 9, "sell": 9}))), "first static knees"), "lint_d3b: the static knees are the ladder's")
        check(_st_has(L(dict(pb, rows=pb["rows"][:-1])), "needs exactly one static parent row and one static arm row"), "lint_d3b: a parent without its arm")
        check(_st_has(L(dict(pb, rows=pb["rows"] + [pb["rows"][0]])), "duplicate card key"), "lint_d3b: duplicate card key")
        check(_st_has(L(pb, _st_cap_env(cap, cp=_FakeCP(probe=True))[0]), "use_probe True"), "lint_d3b: a parent with use_probe True cannot run static")
        check(_st_has(L(pb, _st_cap_env(cap, cp=_FakeCP(flags=["--x"]), cps=_FakeCP(flags=["--interleaved", "--enable-swap", STATIC_FLAG]))[0]), "worker flags"), "lint_d3b: the parent's worker flags + the static flag are the plan's flags")
        check(_st_has(L(pb, _st_env(cap_plan_fn=lambda: cap, cp=_FakeCP(), cps=_FakeCP(flags=["--interleaved", "--enable-swap", STATIC_FLAG]), problems=lambda s, c: ["boom"])), "validate()"), "lint_d3b: validate()")
        check(_st_has(L(pb, _st_cap_env(cap, cp=_FakeCP(fp_fail=True))[0]), "fingerprint"), "lint_d3b: the fingerprint of the job must be computable")
        short = dict(cap, rows=[r for r in cap["rows"] if r["parent"] != "pool_cccc3333"])
        check(_st_has(lint_d3b(pb, env, short), "not the parents of the cap05 plan"), "lint_d3b: the parents are those of the cap05 plan")
        check(_st_has(L(dict(pb, rows=[dict(r, role="x") for r in pb["rows"][:1]] + pb["rows"][1:])), "outside the design"), "lint_d3b: a row outside the design")
        check(_st_has(L(dict(pb, rows=[dict((k, v) for k, v in pb["rows"][0].items() if k != "role")] + pb["rows"][1:])), "lacks role"), "lint_d3b: a row without a required field")
        cap_header = cap_header_problems(dict(pb, name="cap05s"), cap, "cap05s", env.static_flags())
        check(cap_header == [], "cap_header_problems: the clean header")


def _st_cost(check, near) -> None:
    with _st_world():
        env, rows, _n, _i = _st_hist_rows()
        t = hist_cost(rows, lambda sym, era, static: 100.0)
        check(sum(c["jobs"] for c in t) == len(rows) and {(c["stage"], c["era"]) for c in t} >= {(1, "early"), (2, "mid"), (4, "mid")}, "hist_cost: one group per (stage, era), all rows counted")
        early = next(c for c in t if c["stage"] == 3 and c["era"] == "early")
        check(early["fleet"] == 10 and near(early["worker_s"], 100.0 * early["jobs"]) and early["wall_s"] >= (early["jobs"] - 1) * START_S, "hist_cost: the early fleet is 10 and the wall time is bound by the start rate")
        mid = next(c for c in t if c["stage"] == 4 and c["era"] == "mid")
        check(mid["fleet"] == 5 and mid["price_mb"] == 27369, "hist_cost: the mid fleet is 5 at the mid price")
        t0 = hist_cost(rows[:2], lambda sym, era, static: None)
        check(all(near(c["worker_s"], DEFAULT_S[c["era"]] * c["jobs"]) for c in t0), "hist_cost: DEFAULT_S when no sidecar measured the job")
        cap = _st_cap_plan()
        ct = cap_cost([r for r in cap["rows"] if r["tier"] == "rerun"], price_fn=lambda s: 12500.0)
        check(len(ct) == 1 and ct[0]["jobs"] == 4 and near(ct[0]["worker_s"], 1600.0) and ct[0]["fleet"] == 10, "cap_cost: stage 3, 4 jobs of 400 s, fleet 10")
        check(cap_cost([r for r in cap["rows"] if r["tier"] == "rerun"], price_fn=lambda s: 90000.0)[0]["fleet"] == 1, "cap_cost: a big price still gets one worker")
        text = "\n".join(cost_lines(t, {"d3a_champ": ct, "empty": []}))
        check("plan hist" in text and "plan d3a_champ" in text and "empty" not in text and "total" in text and "D1b static mdp arms" in text, "cost_lines: the tables and totals of the plans that have rows")
        check(len(where_lines()) == 3 and "ONE AT A TIME" in " ".join(where_lines()), "where_lines: the farm streams are one at a time")


def _st_card(cycles, flags, cfg=None, core=EXPECT_CORE, fp="fp1", window=("2022-06-01", "2026-07-01")) -> dict:
    return {"config": dict(cfg if cfg is not None else {"use_adx_gate": False}), "worker_flags": list(flags), "input_fp": fp, "window": list(window),
            "payload": {"cycles": list(cycles), "total_seconds": 450.0, "peak_memory_mb": 11000.0, "provenance": {"core_sha256": core + "ab"}, "stop_out": {}}}


def _st_judges(check, near) -> None:
    flags = ["--interleaved", STATIC_FLAG]
    row = {"sym": "NZDUSD", "arm": "sc_x", "patch": {"max_lot_base_buy": 6.0, "use_adx_gate": False}}
    cfg = {"use_adx_gate": False, "max_lot_base_buy": 6.0}
    ref = _st_card([_st_cy(1, 3), _st_cy(-1, 4)], ["--interleaved"], cfg={})
    good = _st_card([_st_cy(1, 3), _st_cy(-1, 6)], flags, cfg=cfg)
    J = lambda card, ref_=ref, must=True, **kw: judge_static_card("M6", row, card, {"max_lot_base_buy": 12.0}, flags, kw.get("core", EXPECT_CORE), kw.get("fp", "fp1"), ["2022-06-01", "2026-07-01"], ref_, "the adaptive card", must)      # noqa: E731
    j = J(good)
    check(j["ok"] and j["fail"] == [] and j["identical"] is False and j["cmp"]["n_differ"] == 1 and near(j["share"], 0.5) and j["n_cycles"] == 2, "judge_static_card: a clean card that differs from the adaptive reference in half its positions")
    check(not J(None)["ok"] and "no card" in J(None)["fail"], "judge_static_card: no card")
    check(any("no cycles" in f for f in J(_st_card([], flags, cfg=cfg))["fail"]), "judge_static_card: a card without cycles")
    check(any("worker flags" in f for f in J(_st_card(good["payload"]["cycles"], ["--interleaved"], cfg=cfg))["fail"]), "judge_static_card: --static-mode must be among the worker flags")
    check(any("use_adx_gate" in f for f in J(_st_card(good["payload"]["cycles"], flags, cfg=dict(cfg, use_adx_gate=True)))["fail"]), "judge_static_card: use_adx_gate must be False in the card config")
    check(any("max_lot_base_buy" in f for f in J(_st_card(good["payload"]["cycles"], flags, cfg=dict(cfg, max_lot_base_buy=7.0)))["fail"]), "judge_static_card: a patched field that is not held")
    check(any("fingerprint" in f for f in J(good, fp="other")["fail"]), "judge_static_card: the input fingerprint of the planned config")
    check(any("core" in f for f in J(_st_card(good["payload"]["cycles"], flags, cfg=cfg, core="deadbeef"))["fail"]) and any("core" in f for f in J(good, core="deadbeef")["fail"]), "judge_static_card: the card core and the local core are the predicted one")
    check(any("window" in f for f in J(_st_card(good["payload"]["cycles"], flags, cfg=cfg, window=("2020-01-01", "2021-01-01")))["fail"]), "judge_static_card: the window of the plan")
    same = _st_card(ref["payload"]["cycles"], flags, cfg=cfg)
    check(any("changed route did not fire" in f for f in J(same)["fail"]) and J(same, must=False)["ok"] and J(same, must=False)["identical"] is True, "judge_static_card: identical to the reference fails only when a difference is required")
    check(any("reference card is not available" in f for f in J(good, ref_=None)["fail"]) and J(good, ref_=None, must=False)["ok"], "judge_static_card: no reference card fails only when a difference is required")
    check(any("peak memory 11000" in ln for ln in j["lines"]) and j["maxrss_mb"] == 11000.0 and j["wall_s"] == 450.0, "judge_static_card: seconds and peak memory are carried")
    with _st_world():
        env, rows, _n, _i = _st_hist_rows()
        r = next(x for x in rows if x["part"] == "d1c_arm" and x["era"] == "early")
        patch, _a = W.effective_patch(r["config_patch"], r["arm"], True)
        ref_doc = _st_doc([_st_cy(-1, 11), _st_cy(-1, 13), _st_cy(1, 3)], static=True, patch={"max_spread": 50, "use_adx_gate": False}, arm="noop")
        arm_doc = _st_doc([_st_cy(-1, 11, profit=2.0), _st_cy(-1, 13), _st_cy(1, 3)], static=True, patch=patch, arm=r["arm"])
        jh = judge_hist("M4", r, arm_doc, {"wall_s": 150, "maxrss_mb": 9000}, ref_doc, "the S1e noop", d1c_knee={"sell": D1C_KNEE})
        check(jh["ok"] and jh["exposure"] == 2 and jh["informative"] and jh["cmp"]["n_differ"] == 1 and jh["wall_s"] == 150, "judge_hist: the NZDCHF twin exposure counts the reference's baskets that opened the first changed knee")
        check(not judge_hist("M4", r, dict(arm_doc, config_patch={}), None, ref_doc, "x")["ok"] and not judge_hist("M4", r, None, None, ref_doc, "x")["ok"], "judge_hist: a patch that is not the asked one, and no document, fail")
        check(not judge_hist("M4", r, dict(arm_doc, static=False), None, ref_doc, "x")["ok"], "judge_hist: the static switch of the document must be the asked one")
        check(judge_hist("M4", r, arm_doc, None, None, "x")["ok"] is False, "judge_hist: no reference document fails the judge")


def _st_mini_world(td, mem_ok=True, farm_core=EXPECT_CORE, fail_cap=False, pre_done=(), all_present=False):
    """A complete fake world for the mini-run: plan files in a temp directory, documents and cards in dicts, a farm whose jobs write the documents into the dict."""
    cap = _st_cap_plan("pool_bb2b66d3")
    cp = _FakeCP()
    cps = _FakeCP(flags=list(cp.flags()) + [STATIC_FLAG])
    cps.fail_dispatch = fail_cap
    env0, rows, _n, _i = _st_hist_rows()
    d3b = plan_d3b(cap, cp.parent_config, cps.flags())
    write_json(rows, PLAN_HIST)
    write_json(d3b, PLAN_D3B)
    docs, pending = {}, {}
    norm = os.path.normpath

    def setd(path, doc, now=True):
        (docs if now else pending)[norm(path)] = doc
    r1 = next(r for r in rows if r["part"] == "d1a_arm")
    par = r1["parent"]
    deep = [_st_cy(1, 7), _st_cy(1, 3), _st_cy(-1, 4)]
    setd(S1.local_ref_path(r1["sym"], "early", par, "pool"), _st_doc(deep, patch=env0.fresh_of(r1["sym"])["patch"][par], arm=par))
    for r in rows:
        patch, arm = W.effective_patch(r["config_patch"], r["arm"], r["static"])
        if r["part"] == "d1a_arm":
            setd(farm_doc(r), _st_doc(deep, patch=patch, arm=arm, static=False))
        elif r["part"] == "d1a_ctl":
            setd(farm_doc(r), _st_doc(deep, patch=patch, arm=arm, static=False))
        elif r["part"] == "d1b_arm":
            setd(farm_doc(r), _st_doc(deep, patch=patch, arm=arm, static=True))
            ref = r["ref"]
            setd(T14.farm_doc_path(ref["sub"], r["sym"], ref["arm"], *T14.era_window("early")), _st_doc(deep, patch=dict(env0.fresh_of(r["sym"])["patch"][r["parent"]], use_adx_gate=False), arm=ref["arm"], static=True), now=True)
        elif r["part"] == "d1b_ctl":
            setd(farm_doc(r), _st_doc(deep, patch=patch, arm=arm, static=True))
        elif r["part"] == "d1c_noop":
            setd(farm_doc(r), _st_doc([_st_cy(-1, 11), _st_cy(1, 3)], patch=patch, arm=arm, static=True))
            setd(T14.farm_doc_path("s1e", D1C_SYM, "noop", *T14.era_window(r["era"])), _st_doc([_st_cy(-1, 11), _st_cy(1, 3)], patch=patch, arm="noop", static=True))
        elif r["part"] == "d1c_arm":
            setd(farm_doc(r), _st_doc([_st_cy(-1, 11, profit=5.0), _st_cy(1, 3)], patch=patch, arm=arm, static=True))
        elif r["part"] == "d2":
            setd(os.path.join(ROOT, r["old"]), _st_doc([_st_cy(1, 3), _st_cy(-1, 4)], swap="off", arm="control", ticks=r["old_ticks"]))
            setd(farm_doc(r), _st_doc([_st_cy(1, 3), _st_cy(-1, 4)], swap="off", arm="control", ticks=r["old_ticks"]), now=False)
    # the jobs of the mini-run write their documents when the farm "runs" them; the other documents are there from the start
    m_rows = dict((t, r) for t, k, r, _w in pick_mini(rows, d3b))
    runnable = {}
    if all_present:
        docs.update(pending)
        pending.clear()
    else:
        for t in ("M1", "M2", "M3", "M4", "M5"):
            p = norm(farm_doc(m_rows[t]))
            if p in docs and t not in pre_done:
                runnable[p] = docs.pop(p)
            elif p in pending:
                runnable[p] = pending.pop(p)
    pend_done = {p: d for p, d in runnable.items()}
    # M6 reference: the adaptive re-run card of the same parent (different cycles from the static twin)
    m6 = m_rows["M6"]
    cp.cards[(rel(CP.arm_catalog_of(os.path.join(ROOT, m6["pool_catalog"]))), CP.arm_key(m6["parent"], "rr"))] = _st_card([_st_cy(1, 2), _st_cy(-1, 2), _st_cy(1, 5), _st_cy(-1, 6)], cp.flags(), cfg={})
    ran = []

    def run_jobs(jobs, out):
        for j in jobs:
            ran.append(j["key"])
            patch, arm = W.effective_patch(j["config_patch"], j["arm"], j["static"])
            p = norm(T14.farm_doc_path(j["sub"], j["sym"], arm, j["d0"], j["d1"]))
            if p in pend_done:
                docs[p] = pend_done[p]
        return 0
    env = _st_env(docs=docs, cp=cp, cps=cps, cap_plan_fn=lambda: cap, read_doc=lambda p: docs.get(norm(p)), written=lambda j: (norm(T14.farm_doc_path(j["sub"], j["sym"], W.effective_patch(j["config_patch"], j["arm"], j["static"])[1], j["d0"], j["d1"])) in docs) or None,
                  run_jobs=run_jobs, wait_for_memory=lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (mem_ok, 120.0 if mem_ok else 30.0), check_code=lambda: 0, farm_core=lambda farm: farm_core,
                  farm=object(), unit_of=lambda p, sym, era, base: {"closed": 10.0, "endmark": 2.0, "income": 12.0, "floor": 100.0, "trades": 50})
    return env, rows, d3b, docs, ran


def _st_mini(check, near) -> None:
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td)
        picked = pick_mini(rows, d3b)
        check([t for t, _k, _r, _w in picked] == list(MINI_TAGS) and [k for _t, k, _r, _w in picked] == ["hist"] * 5 + ["cap"] * 2, "pick_mini: seven jobs, five of the history path and two of the job server")
        m = dict((t, r) for t, _k, r, _w in picked)
        check(m["M1"]["part"] == "d1a_arm" and m["M1"]["sym"] == "AUDCAD" and m["M2"]["part"] == "d1a_ctl" and m["M2"]["arm"] == m["M1"]["parent"] and m["M3"]["part"] == "d1b_arm" and m["M3"]["parent"] == m["M1"]["parent"], "pick_mini: M1 the D1a arm with the largest exposure, M2 its farm parent, M3 its static arm")
        check(m["M4"]["part"] == "d1c_arm" and m["M4"]["era"] == "early" and m["M5"]["part"] == "d2" and m["M5"]["era"] == "early" and m["M6"]["role"] == "sparent" and m["M7"]["role"] == "sarm" and m["M6"]["parent"] == "pool_bb2b66d3", "pick_mini: M4 early D1c, M5 early D2, M6 / M7 the static twin of NZDUSD pool_bb2b66d3")
        check(all(MINI_WHAT[t] == w for t, _k, _r, w in picked), "pick_mini: each job carries its sentence")
        try:
            pick_mini([r for r in rows if r["part"] != "d1a_ctl"], d3b)
            check(False, "pick_mini refuses a plan without the farm parent")
        except SystemExit:
            check(True, "pick_mini refuses a plan without the farm parent")
        try:
            pick_mini(rows, dict(d3b, rows=[]))
            check(False, "pick_mini refuses a static plan without the NZDUSD pair")
        except SystemExit:
            check(True, "pick_mini refuses a static plan without the NZDUSD pair")
        out = []
        env.out = out.append
        rc = cmd_mini(env, dry=True)
        txt = "\n".join(out)
        check(rc == 0 and "M7 cap" in txt and "proves:" in txt and "to run" in txt and not ran, "cmd_mini --dry: the picks, what each proves, no job started")
        rc = cmd_mini(env, dry=False, wait_hours=0.0)
        report = io.open(MINI_REPORT, encoding="utf-8").read()
        check(rc == 0 and mini_need().partition(":")[2] in report, "cmd_mini: a clean run writes the summary line the chain guard waits for (rc %s)" % rc)
        check(len(ran) == 5 and len(env.cps.dispatched) == 2 and [d[0] for d in env.cps.dispatched] == ["NZDUSD", "NZDUSD"], "cmd_mini: five farm jobs and two job-server legs, one job each, in order")
        check("PASS" in report and report.count("FAIL") == 0 and "PLAIN LANGUAGE" in report and "ДОГАДКА" in report and "M6" in report and "farm wall" in report, "the report has the verdicts, the plain-language part and the wall times")
        check(all(x in report for x in ("M6 cap05s", "M7 cap05s", "M1 d1a", "M4 d1c", "M5 d2", "NZDUSD ours  arm sp_bb2b66d3")), "the report lines name kind, leg, era and arm")
        ran.clear()
        rc2 = cmd_mini(env, dry=False, wait_hours=0.0)
        check(rc2 == 0 and not ran and not env.cps.dispatched[2:], "cmd_mini: a second invocation finds every document written and starts nothing")
        rc3 = cmd_mini(env, dry=False, report_only=True)
        rep3 = io.open(MINI_REPORT, encoding="utf-8").read()
        check(rc3 == 0 and mini_need().partition(":")[2] not in rep3 and "not a clean mini-run" in rep3, "report-only never writes the clean summary line (the chain would not pass on a stale reading)")
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td, mem_ok=False)
        env.out = lambda m: None
        rc = cmd_mini(env, dry=False, wait_hours=0.0)
        rep = io.open(MINI_REPORT, encoding="utf-8").read()
        check(rc != 0 and mini_need().partition(":")[2] not in rep and not ran, "memory refusal: no job starts, no clean summary, a non-zero exit")
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td, farm_core="deadbeef")
        env.out = lambda m: None
        rc = cmd_mini(env, dry=False, wait_hours=0.0)
        rep = io.open(MINI_REPORT, encoding="utf-8").read()
        check(rc != 0 and mini_need().partition(":")[2] not in rep and "not a clean mini-run" in rep and "farm core differs" in rep, "core mismatch: the jobs ran, the summary line is NOT the clean one, the exit is non-zero")
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td, fail_cap=True)
        env.out = lambda m: None
        rc = cmd_mini(env, dry=False, wait_hours=0.0)
        rep = io.open(MINI_REPORT, encoding="utf-8").read()
        check(rc != 0 and mini_need().partition(":")[2] not in rep and "FAIL" in rep, "a failed job-server leg: FAIL lines and no clean summary")
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td)
        check(cmd_mini(_st_env(read_doc=lambda p: None), dry=True) == 2, "cmd_mini: the plan files must exist")
        env2, *_rest = _st_mini_world(td)
        _RULES["new"] = False
        check(cmd_mini(env2, dry=True) == 2, "cmd_mini: a lint problem stops the mini-run before any job")
        _RULES["new"] = True
    check(mini_exit([("M1", 0, 1.0)], [{"ok": True}], True) == 0 and mini_exit([("M1", 1, 1.0)], [{"ok": True}], True) == 1 and mini_exit([("M1", 0, 1.0)], [{"ok": False}], True) == 1 and mini_exit([("M1", 0, 1.0)], [{"ok": True}], False) == 1 and mini_exit([], [], True) == 1, "mini_exit: only a clean run on a matching core exits 0")


_LEGS7 = ["AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY"]


def _st_cmp(identical=True, nd=None, only_old=None, only_new=None, n=10) -> dict:
    oo, on = list(only_old or []), list(only_new or [])
    nd = (0 if identical else (len(oo) + len(on) or 1)) if nd is None else nd
    return {"n_old": n, "n_new": n, "only_old": oo, "only_new": on, "n_only_old": len(oo), "n_only_new": len(on), "n_differ": nd, "first": None if identical else 0, "identical": identical}


def _st_rec(part, sym="AUDCAD", i=0, identical=True, expo=3, have=True, second_identical=True, ctl_identical=True) -> dict:
    cmpv = _st_cmp(identical, only_old=[] if identical else [_st_cy(1, 7)], only_new=[] if identical else [_st_cy(1, 8, open_time="2011-03-01T00:00:00")])
    rec = {"label": "%s mdp_%04d" % (sym, i), "tag": "A1" if part == "d1a_arm" else "A2", "have": have, "cmp": cmpv if have else None, "exposure": expo if have else None, "money": SD.money_diff(None, None), "n_arm": 10, "n_ref": 10,
           "sym": sym, "arm": "mdp_%04d" % i, "parent": "f_%04d" % i, "part": part, "ref": "the farm parent", "second": _st_cmp(second_identical), "exposure_proxy": expo, "arm_trades": 5}
    if part == "d1a_arm":
        rec["ctl_vs_local"] = _st_cmp(ctl_identical)
    return rec


def _st_d1_recs(n_a=7, n_b=34, **kw):
    a = [_st_rec("d1a_arm", _LEGS7[i % 7], i, **kw) for i in range(n_a)]
    b = [_st_rec("d1b_arm", _LEGS7[i % 7], 100 + i, **kw) for i in range(n_b)]
    return a, b


def _st_score_d1(check, near) -> None:
    ids = range(91, 97)
    H = lambda recs: dict((it["id"], it) for it in d1_items(recs))                         # noqa: E731
    a, b = _st_d1_recs()
    it = H(a + b)
    check(all(it[i]["hit"] is True for i in ids) and not any(it[i].get("incomplete") for i in ids), "d1_items: every arm identical and informative: (91)-(96) all HIT")
    a1, b1 = _st_d1_recs()
    a1[0] = _st_rec("d1a_arm", "AUDCAD", 0, identical=False)
    it = H(a1 + b1)
    check(it[92]["hit"] is False and it[93]["hit"] is True, "d1_items: one dropped parent moves: (92) MISS, (93) HIT at 6 of 7")
    a1[1] = _st_rec("d1a_arm", "EURCAD", 1, identical=False)
    check(H(a1 + b1)[93]["hit"] is False, "d1_items: two moving arms: (93) MISS (5 of 7)")
    a2, b2 = _st_d1_recs()
    b2[0] = _st_rec("d1b_arm", "AUDCAD", 100, identical=False)
    it = H(a2 + b2)
    check(it[94]["hit"] is False and it[95]["hit"] is True, "d1_items: one static arm moves: (94) MISS, (95) HIT at 33 of 34")
    b2[1] = _st_rec("d1b_arm", "EURCAD", 101, identical=False)
    check(H(a2 + b2)[95]["hit"] is True, "d1_items: 32 of 34 is the bar of (95)")
    b2[2] = _st_rec("d1b_arm", "GBPCAD", 102, identical=False)
    check(H(a2 + b2)[95]["hit"] is False, "d1_items: 31 of 34 misses (95)")
    a3, b3 = _st_d1_recs()
    for k in range(4):
        b3[k] = _st_rec("d1b_arm", _LEGS7[k], 100 + k, expo=0)
    check(H(a3 + b3)[96]["hit"] is True and H(a3 + b3)[94]["hit"] is True, "d1_items: 30 informative of 34 hits (96); uninformative identities do not change (94)")
    b3[4] = _st_rec("d1b_arm", "NZDCHF", 104, expo=0)
    check(H(a3 + b3)[96]["hit"] is False, "d1_items: 29 informative misses (96)")
    a4, b4 = _st_d1_recs()
    a4[3] = _st_rec("d1a_arm", "GBPCHF", 3, have=False)
    it = H(a4 + b4)
    check(it[92]["hit"] is None and it[93]["hit"] is None and it[92].get("incomplete") and it[94]["hit"] is True, "d1_items: a missing document makes the dependent items INCOMPLETE and no others")
    check(H(a[:6] + b)[92]["hit"] is None, "d1_items: fewer rows than the plan holds is INCOMPLETE")
    a5, b5 = _st_d1_recs()
    a5[0] = _st_rec("d1a_arm", "AUDCAD", 0, ctl_identical=False)
    check(H(a5 + b5)[91]["hit"] is False and H(a5 + b5)[92]["hit"] is True, "d1_items: a drifted farm parent misses (91) and leaves (92) alone")
    check(identical_n(a) == 7 and informative_n(a) == 7 and identical_n([_st_rec("d1a_arm", have=False)]) == 0, "identical_n / informative_n count only documents that exist")
    dec = "\n".join(decision_d1(a + b))
    check("MEASURED" in dec and "9 of 9" in dec and "36 of 36" in dec and "COUNTEREX" not in dec, "decision_d1: all identical -> measured on 9 of 9 and 36 of 36")
    check(dec.count("ON THE FIRST CHANGED KNEE") == 2,"decision_d1: the first-knee reading is printed for both parts")
    zk = [dict(x, first_knees={}, knee_exposure=0, same_launch=(i % 2 == 0)) for i, x in enumerate(a + b)]
    dz = "\n".join(decision_d1(zk))
    check(dz.count("0 of 7 rows informative") == 1 and dz.count("0 of 34 rows informative") == 1 and dz.count("NOT a test of the raised stop") == 2, "decision_d1: zero rows informative on the first knee -> the identity is an arithmetic check, said for D1a and D1b")
    check(launch_line(zk[:4]) == "primary reference: the parent of THIS launch for 2 of 4 rows, a farm document of an EARLIER launch (s19 / s1n) for 2", "launch_line: %s" % launch_line(zk[:4]))
    dec = "\n".join(decision_d1(a1 + b2))
    check("COUNTEREXAMPLES" in dec and dec.count("DIFFER") == 2, "decision_d1: a moving arm is a counterexample in its part")
    dec = "\n".join(decision_d1(a3 + b3))
    check("uninformative identities: 5" in dec, "decision_d1: uninformative identities are counted apart")
    a6, b6 = _st_d1_recs()
    a6[0] = _st_rec("d1a_arm", "AUDCAD", 0, second_identical=False)
    check("core drift of the local file" in "\n".join(decision_d1(a6 + b6)), "decision_d1: identical to the farm parent but different from the local document is core drift")
    check("PENDING" in "\n".join(decision_d1(a[:3] + b)), "decision_d1: pending while arm rows lack documents")
    seg = "\n".join(d1_block_lines(a1 + b2))
    check("differing rows 5 of 41" in seg and "leave-one-leg-out" in seg and "2011" in seg, "d1_block_lines: differing rows, cycles by half-year block, leave-one-leg-out")
    check("empty" in "\n".join(d1_block_lines(a + b)), "d1_block_lines: nothing to decompose when every comparison is identical")
    eff = [dict(x, money={"d_income": v, "d_closed": v, "d_endmark": 0.0, "floor_x": 1.0, "trades_x": 1.0}) for x, v in zip(a, (1.0, 2.0, -3.0, 4.0, 5.0, 6.0, 7.0))]
    ll = "\n".join(d1_leg_law(eff))
    check("ЗАКОН" in ll or "СВОЙСТВО" in ll or "НЕ ЗАКОН" in ll or "НИЧЕГО" in ll, "d1_leg_law: three signed legs get a word from leg_or_law")
    check("judges nothing here" in "\n".join(d1_leg_law(a)), "d1_leg_law: no signed effect, no word")
    prior = {"d1a": [{"have": True, "cmp": _st_cmp()}] * 2, "d1b": [{"have": True, "cmp": _st_cmp()}] * 2}
    info = {"when": "t", "plan_sha": "abc", "md5": "m"}
    text = render_d1(a1 + b2, H(a1 + b2) and d1_items(a1 + b2), prior, info)
    check(text.startswith("T-619 P6b D1") and PROV in text.splitlines()[1] and "TABLE D1a" in text and "TABLE D1b" in text and "MEASURED PAIRS INCLUDING THE EARLIER PICKS" in text and "PER LEG" in text, "render_d1: title, provenance line, the two tables, the measured pairs, the per-leg line")
    check("(91)" in text and "(96)" in text and "DECISION (D1a / D1b)" in text and "TYPED CAVEATS" in text and text.count(BORDER) >= 2 and "DEBT (owner T-616)" in text, "render_d1: the predictions, the decision, the typed caveats")
    check("measured" in text and text.split("MEASURED PAIRS")[1].splitlines()[0].count("of") >= 2, "render_d1: the totals line counts the earlier picks")
    check(all(ord(ch) < 128 or ch in "".join(set(PROV + BORDER)) or "Ѐ" <= ch <= "ӿ" for ch in text), "render_d1: ASCII except the Cyrillic words")


def _st_c_rec(era, have=True, nd=3, expo=3, buy=0, first_dir=-1, first_lv=11, floor_x=1.2, noop_ok=True) -> dict:
    first = {"direction": first_dir, "levels": first_lv, "open_time": "2011-02-03T00:00:00"} if nd else None
    diff = [_st_cy(-1, 11, open_time="2011-02-03T00:00:00")] * nd if nd else []
    return {"era": era, "have": have, "arm": "sell12", "noop_vs_s1e": _st_cmp(noop_ok), "cmp": _st_cmp(nd == 0, nd=nd, only_old=diff[:1], only_new=diff[1:2]), "n_noop": 100, "n_arm": 100, "diff_sell": nd - buy, "diff_buy": buy, "diff_deep": nd - buy,
            "exposure": expo, "deepest_sell_noop": 13, "deepest_sell_arm": 13, "first": first, "money": SD.money_diff({"closed": 10.0, "endmark": 1.0, "income": 11.0, "floor": 100.0 * floor_x, "trades": 5}, {"closed": 9.0, "endmark": 1.0, "income": 10.0, "floor": 100.0, "trades": 5}),
            "diff_cycles": diff}


def _st_score_d1c(check, near) -> None:
    recs = dict((e, _st_c_rec(e)) for e in ERAS)
    it = dict((i["id"], i) for i in d1c_items(recs))
    check([it[i]["hit"] for i in range(97, 102)] == [True] * 5, "d1c_items: the predicted outcome hits (97)-(101)")
    r2 = dict(recs, mid=_st_c_rec("mid", nd=0, expo=7))
    it = dict((i["id"], i) for i in d1c_items(r2))
    check(it[98]["hit"] is False and it[100]["hit"] is False, "d1c_items: an identical mid era misses (98) and (100)")
    it = dict((i["id"], i) for i in d1c_items(dict(recs, early=_st_c_rec("early", buy=1))))
    check(it[99]["hit"] is False and it[98]["hit"] is True, "d1c_items: one differing BUY cycle misses (99)")
    it = dict((i["id"], i) for i in d1c_items(dict(recs, early=_st_c_rec("early", first_dir=1))))
    check(it[100]["hit"] is False, "d1c_items: the earliest differing cycle must be a sell basket")
    it = dict((i["id"], i) for i in d1c_items(dict(recs, early=_st_c_rec("early", first_lv=10))))
    check(it[100]["hit"] is False, "d1c_items: ... of 11 or more levels")
    it = dict((i["id"], i) for i in d1c_items(dict(recs, early=_st_c_rec("early", floor_x=1.0))))
    check(it[101]["hit"] is False, "d1c_items: a floor ratio of exactly 1 is not above 1")
    it = dict((i["id"], i) for i in d1c_items(dict(recs, early=_st_c_rec("early", noop_ok=False))))
    check(it[97]["hit"] is False, "d1c_items: the fresh noop must equal the S1e noop in both eras")
    it = dict((i["id"], i) for i in d1c_items({"early": _st_c_rec("early"), "mid": {"era": "mid", "have": False}}))
    check(it[98]["hit"] is None and it[98].get("incomplete") and it[101]["hit"] is None, "d1c_items: a missing era makes the items INCOMPLETE")
    check("CONFIRMED" in "\n".join(decision_d1c(recs)) and "WRONG" in "\n".join(decision_d1c(dict((e, _st_c_rec(e, nd=0)) for e in ERAS))) and "UNINFORMATIVE" in "\n".join(decision_d1c(dict((e, _st_c_rec(e, nd=0, expo=0)) for e in ERAS))), "decision_d1c: confirmed / wrong / uninformative")
    check("not independent" in "\n".join(decision_d1c(dict(recs, early=_st_c_rec("early", buy=1)))) and "PENDING" in "\n".join(decision_d1c({"early": recs["early"]})), "decision_d1c: a differing buy cycle is named, a missing era is pending")
    text = render_d1c(recs, d1c_items(recs), {"when": "t", "plan_sha": "abc", "md5": "m"})
    check(text.startswith("T-619 P6b D1c") and "TABLE D1c" in text and "deep>=11" in text and "SEGMENTS" in text and "LEG OR LAW" in text and "(97)" in text and "DECISION (D1c)" in text and "DEBT (owner T-616)" in text and BORDER in text, "render_d1c: title, table, segments, predictions, decision, typed caveats")
    check(sell_buy_split([_st_cy(-1), _st_cy(-1), _st_cy(1)]) == (2, 1), "sell_buy_split counts sell then buy")


def _st_d2_rec(sym, era, ident=True, weak_old="sell", weak_new="sell", prior=False, have=True) -> dict:
    c = _st_cmp(ident, only_old=[] if ident else [_st_cy(1, 3)], only_new=[] if ident else [_st_cy(1, 4, open_time="2013-01-01T00:00:00")])
    return {"sym": sym, "era": era, "prior": prior, "have": have, "cmp": c if have else None, "n_old": 10, "n_new": 10, "old_row": {"inc_buy": 5.0, "inc_sell": 3.0, "weak": weak_old, "margin": 2.0}, "new_row": {"inc_buy": 5.0, "inc_sell": 3.0, "weak": weak_new, "margin": 2.0},
            "weak_old": weak_old, "weak_new": weak_new, "money": SD.money_diff(None, None)}


def _st_d2_all(over=None) -> list:
    out = []
    for s in SD.C_LEGS:
        for e in ERAS:
            if (s, e) == SD.C_PARITY:
                out.append(_st_d2_rec(s, e, prior=True))
            else:
                out.append(_st_d2_rec(s, e, **(over or {}).get((s, e), {})))
    return out


def _st_score_d2(check, near) -> None:
    recs = _st_d2_all()
    it = dict((i["id"], i) for i in d2_items(recs))
    check([it[i]["hit"] for i in (102, 103, 104)] == [True, True, True] and sum(1 for r in recs if not r["prior"]) == 13, "d2_items: 13 identical, no weak side moves: (102)-(104) HIT")
    bad = _st_d2_all({("EURCAD", "mid"): {"ident": False}})
    it = dict((i["id"], i) for i in d2_items(bad))
    check(it[102]["hit"] is False and it[103]["hit"] is True and it[104]["hit"] is True, "d2_items: one differing cell: (102) MISS, (103) HIT at 12 of 13")
    bad2 = _st_d2_all(dict(((s, "mid"), {"ident": False}) for s in ("EURCAD", "GBPCAD", "NZDUSD")))
    check(dict((i["id"], i) for i in d2_items(bad2))[103]["hit"] is False, "d2_items: 10 of 13 identical misses (103)")
    bad3 = _st_d2_all(dict(((s, "mid"), {"ident": False}) for s in ("EURCAD", "GBPCAD")))
    check(dict((i["id"], i) for i in d2_items(bad3))[103]["hit"] is True, "d2_items: 11 of 13 is the bar of (103)")
    flip = _st_d2_all({("GBPCAD", "mid"): {"weak_old": "sell", "weak_new": "buy"}})
    it = dict((i["id"], i) for i in d2_items(flip))
    check(it[104]["hit"] is False and "GBPCAD mid sell -> buy" in it[104]["value"] and it[102]["hit"] is True, "d2_items: a weak side that moves misses (104) and is named, whatever the cycle identity")
    short = recs[:-1]
    check(dict((i["id"], i) for i in d2_items(short))[102]["hit"] is None, "d2_items: fewer than 13 re-runs is INCOMPLETE")
    check(dict((i["id"], i) for i in d2_items([dict(r, have=False) if i == 0 else r for i, r in enumerate(recs)]))[102]["hit"] is None, "d2_items: a missing document is INCOMPLETE")
    check("CLOSED" in "\n".join(decision_d2(recs)) and "5 of 7" not in "\n".join(decision_d2(recs)) and "persistence" in "\n".join(decision_d2(recs)), "decision_d2: all identical closes the DEBT and prints the persistence")
    d = "\n".join(decision_d2(bad3))
    check("11 of 13 identical" in d and "the table stands with the cells named" in d, "decision_d2: 11 or 12 identical, no weak side moves: the table stands, cells named")
    d = "\n".join(decision_d2(_st_d2_all({("EURCAD", "mid"): {"ident": False, "weak_old": "sell", "weak_new": "buy"}, ("GBPCAD", "mid"): {"ident": False}})))
    check("restated on the new documents" in d, "decision_d2: a weak side that moves restates the table for the cell")
    d = "\n".join(decision_d2(_st_d2_all(dict(((s, e), {"ident": False}) for s in SD.C_LEGS for e in ERAS if (s, e) != SD.C_PARITY and (s, e) != ("AUDCAD", "early")))))
    check("not the current core's" in d or "only" in d, "decision_d2: 10 or fewer identical: the saved world is not the current core's")
    check("PENDING" in "\n".join(decision_d2(recs[:5])), "decision_d2: pending")
    per = d2_persistence(_st_d2_all({("NZDUSD", "mid"): {"weak_old": "buy", "weak_new": "sell"}}))
    check(per["saved"]["n"] == 7 and per["new"]["n"] == 7 and per["saved"]["const"] == 6 and per["new"]["const"] == 7 and per["saved"]["flips"] == ["NZDUSD"] and per["new"]["flips"] == [], "d2_persistence: the saved reading flips NZDUSD, the new one is constant in 7 of 7")
    text = render_d2(bad3, d2_items(bad3), {"when": "t", "plan_sha": "abc", "md5": "m"})
    check(text.startswith("T-619 P6b D2") and "TABLE D2" in text and "PER PAIR" in text and "SEGMENTS" in text and "leave-one-pair-out" in text and "(102)" in text and "DECISION (D2)" in text and "earlier re-run" in text and "TYPED CAVEATS" in text and BORDER in text, "render_d2: table, per pair, segments, predictions, decision, caveats")
    check("every comparison is identical" in render_d2(recs, d2_items(recs), {"when": "t", "plan_sha": "abc", "md5": "m"}), "render_d2: identical cells have empty segments")
    missing = [dict(r, have=False) if i == 3 else r for i, r in enumerate(recs)]
    check("documents missing" in render_d2(missing, d2_items(missing), {"when": "t", "plan_sha": "abc", "md5": "m"}), "render_d2: a missing document is named in the table")


def _st_cell(sym="AUDCAD", judged="a", word="lost", tier="champ", parent="pool_x", p_ipc=1.0, a_ipc=0.5, p_income=100.0, a_income=90.0, blocks=None, par_src="rerun", valid=True) -> dict:
    return {"sym": sym, "side": CP.SIDE_OF.get(sym, "sell"), "tier": tier, "dir": "fwd" if judged == "b" else "back", "judged": judged, "parent": parent, "valid": valid, "why": "", "mid": "2024-06-01", "p_ipc": p_ipc, "a_ipc": a_ipc,
            "p_cap": 1000.0, "a_cap": 900.0, "p_pinc": 10.0, "a_pinc": 9.0, "word": word, "p_ipf": 1.0, "a_ipf": 0.9, "word_ipf": word, "p_income": p_income, "a_income": a_income, "d_closed": a_income - p_income, "d_mark": 0.0,
            "p_floor": 100.0, "a_floor": 110.0, "p_trades": 50, "a_trades": 60, "blocks": dict(blocks or {"2022H2": -5.0}), "par_src": par_src}


def _st_champ_cells(lost: int, **kw) -> list:
    out, n = [], 0
    for s in CP.CAP_LEGS:
        for j in ("a", "b"):
            out.append(_st_cell(s, j, "lost" if n < lost else "won", parent="pool_%s%s" % (s[:2].lower(), j), **kw))
            n += 1
    return out


def _st_rr(sym="AUDCAD", parent="pool_a", share=0.0, done=False, have=True, tier="champ") -> dict:
    nd = int(round(share * 100))
    rec = {"sym": sym, "parent": parent, "tier": tier, "have": have, "done_before": done}
    if have:
        rec.update({"stats": {"n_a": 100, "n_b": 100, "n_differ": nd, "first": None if not nd else 3, "share": nd / 100.0}, "core_rr": EXPECT_CORE, "core_pool": CP.POOL_CORE, "sec": 400.0, "mem": 11000.0})
    return rec


def _st_rr_champ(shares=(0.0,) * 9, **kw) -> list:
    return [_st_rr("NZDUSD", "pool_bb2b66d3", 0.0, done=True)] + [_st_rr(CP.CAP_LEGS[i % 5], "pool_%d" % i, shares[i], **kw) for i in range(9)]


def _st_rand_cells(signs, tier="rand") -> list:
    out = []
    for k, s in enumerate(signs):
        sym, j = CP.CAP_LEGS[k // 2], "ab"[k % 2]
        out.append(_st_cell(sym, j, "won", tier=tier, parent="pool_r%d" % k, p_ipc=1.0, a_ipc=1.0 + s))
    return out


def _st_score_d3(check, near) -> None:
    rc = _st_rr_champ()
    pool, rrc = _st_champ_cells(8), _st_champ_cells(8)
    I = lambda **kw: dict((i["id"], i) for i in d3a_items(kw.get("rc", rc), kw.get("rr", []), kw.get("pool", pool), kw.get("cells", rrc), kw.get("rp", []), kw.get("rrr", [])))        # noqa: E731
    it = I()
    check(it[105]["hit"] is True and it[106]["hit"] is True and it[107]["hit"] is True and it[108]["hit"] is None and it[109]["hit"] is None and it[108].get("incomplete"), "d3a_items: 9 identical re-runs, 8 lost: (105)-(107) HIT, the RAND items INCOMPLETE without RAND re-runs")
    it = I(rc=_st_rr_champ((0.02,) + (0.0,) * 8))
    check(it[105]["hit"] is True and it[106]["hit"] is False, "d3a_items: one re-run beyond 1 percent: (105) HIT at 8 of 9, (106) MISS")
    check(I(rc=_st_rr_champ((0.02, 0.03) + (0.0,) * 7))[105]["hit"] is False, "d3a_items: two beyond 1 percent miss (105)")
    check(I(rc=_st_rr_champ((0.01,) + (0.0,) * 8))[105]["hit"] is True and I(rc=_st_rr_champ((0.01,) + (0.0,) * 8))[106]["hit"] is False, "d3a_items: exactly 1 percent is within the bar, but not identical")
    check(I(rc=_st_rr_champ(have=False))[105]["hit"] is None and I(rc=_st_rr_champ(have=False)[:5])[105]["hit"] is None, "d3a_items: missing re-run cards make (105)-(107) INCOMPLETE")
    check(I(cells=_st_champ_cells(6))[107]["hit"] is False and I(cells=_st_champ_cells(7))[107]["hit"] is True and I(cells=_st_champ_cells(9))[107]["hit"] is True and I(cells=_st_champ_cells(10))[107]["hit"] is False, "d3a_items: the lost count with the re-run parents must be between 7 and 9")
    check(I(cells=_st_champ_cells(8)[:9])[107]["hit"] is None, "d3a_items: (107) needs all 10 CHAMP cells")
    rr25 = [_st_rr(CP.CAP_LEGS[i % 5], "pool_r%d" % i, 0.0, tier="rand") for i in range(25)]
    rp, rrr = _st_rand_cells([0.3, -0.2] * 5), _st_rand_cells([0.1, -0.1] * 5)
    it = I(rr=rr25, rp=rp, rrr=rrr)
    check(it[108]["hit"] is True and it[109]["hit"] is True, "d3a_items: 25 RAND re-runs within the bar and the same RAND signs: (108) (109) HIT")
    bad = [_st_rr(CP.CAP_LEGS[i % 5], "pool_r%d" % i, 0.05 if i < 6 else 0.0, tier="rand") for i in range(25)]
    check(I(rr=bad, rp=rp, rrr=rrr)[108]["hit"] is False, "d3a_items: 19 of 25 within the bar misses (108)")
    check(I(rr=rr25, rp=rp, rrr=_st_rand_cells([-0.1, -0.1] * 5))[109]["hit"] is False, "d3a_items: the RAND median flips sign in 5 of 10 cells: (109) MISS")
    check(I(rr=rr25[:20], rp=rp, rrr=rrr)[108]["hit"] is None, "d3a_items: 20 RAND re-runs of 25 present is INCOMPLETE")
    ag, cm, rows = sign_agreement(_st_rand_cells([0.3, 0.3] * 5), _st_rand_cells([0.1, -0.2] * 5))
    check(cm == 10 and ag == 5 and len(rows) == 10 and rows[0][4] is True and rows[1][4] is False, "sign_agreement: compares the median sign per leg-half cell")
    check(sign_agreement([], rrr)[1] == 0, "sign_agreement: nothing to compare")
    check(lost_n(_st_champ_cells(4)) == 4 and lost_n([_st_cell(valid=False)]) == 0, "lost_n counts valid CHAMP cells that lost")
    d = "\n".join(decision_d3a(rc, pool, rrc))
    check("CURED" in d and "T-619.6 stands" in d, "decision_d3a: all within 1 percent -> the drift DEBT is cured for the CHAMP parents")
    d = "\n".join(decision_d3a(_st_rr_champ((0.05,) + (0.0,) * 8), pool, _st_champ_cells(5)))
    check("exactly 5 lost" in d and BORDER in d and "0.05" not in d and "5.00 percent" in d, "decision_d3a: a re-run beyond the bar -> the registered rule on the new lost count (5 = a property of the window)")
    check("6 or more lost" in "\n".join(decision_d3a(_st_rr_champ((0.05,) + (0.0,) * 8), pool, _st_champ_cells(7))) and "4 or fewer lost" in "\n".join(decision_d3a(_st_rr_champ((0.05,) + (0.0,) * 8), pool, _st_champ_cells(3))), "decision_d3a: 6 or more stands, 4 or fewer withdraws")
    check("PENDING" in "\n".join(decision_d3a(_st_rr_champ(have=False), pool, rrc)), "decision_d3a: pending without the cards")
    text = render_d3a(rc, rr25, d3a_items(rc, rr25, pool, rrc, rp, rrr), pool, rrc, {"when": "t", "plan_sha": "abc", "md5": "m"})
    check(text.startswith("T-619 P6b D3a") and "THE COUNT" in text and "TABLE D3a-1" in text and "TABLE D3a-2" in text and "LOST counts: pool parents 8 of 10, re-run parents 8 of 10" in text and "(105)" in text and "DECISION (D3a)" in text and BORDER in text and "DEBT (owner T-495)" in text, "render_d3a: the count, both tables, the lost counts, the predictions, the decision, the caveats")
    check("card missing" in render_d3a([_st_rr(have=False)] + rc[1:], [], d3a_items(rc, [], pool, rrc, [], []), pool, rrc, {"when": "t", "plan_sha": "a", "md5": "m"}), "render_d3a: a missing re-run card is named in table 1")
    # D3b
    cs, ca = _st_champ_cells(7, par_src="static"), _st_champ_cells(8)
    bite = dict((("%s" % c["sym"], c["parent"]), {"share": 0.2, "n_differ": 20, "n_a": 100, "n_b": 100, "first": 1}) for c in cs)
    it = dict((i["id"], i) for i in d3b_items(cs, ca, bite))
    check(it[110]["hit"] is True and it[111]["hit"] is True and it[112]["hit"] is True and it[113]["hit"] is True, "d3b_items: static arm loses in 7, income down in 10, words equal in 9: (110)-(113) HIT")
    bite2 = dict((k, dict(v, share=0.005 if i < 3 else 0.2)) for i, (k, v) in enumerate(sorted(bite.items())))
    check(dict((i["id"], i) for i in d3b_items(cs, ca, bite2))[110]["hit"] is False, "d3b_items: 7 of 10 arms with a bite misses (110)")
    check(dict((i["id"], i) for i in d3b_items(_st_champ_cells(5), ca, bite))[111]["hit"] is False and dict((i["id"], i) for i in d3b_items(_st_champ_cells(6), ca, bite))[111]["hit"] is True, "d3b_items: 6 lost is the bar of (111)")
    up = [dict(c, a_income=c["p_income"] + 1.0) if i < 3 else c for i, c in enumerate(cs)]
    check(dict((i["id"], i) for i in d3b_items(up, ca, bite))[112]["hit"] is False and dict((i["id"], i) for i in d3b_items(cs[:2] + [dict(c, a_income=c["p_income"] + 1.0) for c in cs[2:4]] + cs[4:], ca, bite))[112]["hit"] is True, "d3b_items: income below the parent's in 8 of 10 is the bar of (112)")
    other = _st_champ_cells(7, par_src="static")
    adap = [dict(c, word="won") if i < 4 else c for i, c in enumerate(_st_champ_cells(7))]
    check(dict((i["id"], i) for i in d3b_items(other, adap, bite))[113]["hit"] is False, "d3b_items: static and adaptive words equal in 6 of 10 misses (113)")
    check(all(it_["hit"] is None and it_.get("incomplete") for it_ in d3b_items(cs[:9], ca, bite)), "d3b_items: fewer than 10 static cells make every item INCOMPLETE")
    check("TRANSFERS" in "\n".join(decision_d3b(cs, ca)) and "WINDOW" in "\n".join(decision_d3b(_st_champ_cells(5), ca)) and "does NOT transfer" in "\n".join(decision_d3b(_st_champ_cells(4), ca)) and "PENDING" in "\n".join(decision_d3b(cs[:5], ca)), "decision_d3b: transfers / a property of the window / does not transfer / pending")
    plan = {"rows": [{"role": "sarm", "sym": c["sym"], "parent": c["parent"], "static_knee": {"buy": 3, "sell": None}, "bite": 0.5, "knee": 4} for c in cs], "window": ["2022-06-01", "2026-07-01"]}
    text = render_d3b(cs, ca, d3b_items(cs, ca, bite), bite, plan, [{"sym": "AUDCAD", "arm": "sc_x"}], {"when": "t", "plan_sha": "abc", "md5": "m"})
    check(text.startswith("T-619 P6b D3b") and "TABLE D3b" in text and "static knee b/s" in text and "LEG OR LAW" in text and "SEGMENTS" in text and "PER LEG" in text and "DECISION (D3b)" in text and "MISSING ARM CARDS (1)" in text and BORDER in text, "render_d3b: table, leg or law, segments, per leg, decision, caveats, missing cards")
    check("IN ITS OWN UNITS" in text and "ЗАКОН cannot be printed" in text and "REFERENCE, the earlier unit (percent" in text and "TABLE 3  CARD LIQUIDATION" in text and swap_debt(cs, True) in text and NAV_CUT_TEXT in text and "NOT counted whole in the half it closes in" in text and "(a basket open at the cut is counted in the half it closes in)" not in text, "render_d3b: leg or law in income-per-capital units with the sign-p sentence and the percent reference, the card liquidation table, the typed swap DEBT, the NAV sentence of the halves")
    ll = leg_law_d3b_lines(cs, ca)
    check(ll[0].startswith("LEG OR LAW") and "5 legs of ONE tape" in ll[0] and "0.0625" in ll[1] and any(x.startswith("  STATIC ") for x in ll) and any(x.startswith("  REFERENCE") for x in ll), "leg_law_d3b_lines: units, the smallest sign p of five legs (0.0625), the legs' numbers and the percent reference: %s" % ll[:2])
    # the static RAND pairs: per leg first, the pairing with the adaptive cells of the same parent, units, the description without a prediction
    rs = [_st_cell(sy, h, w, tier="rand", parent="p%d" % k, p_ipc=2.0, a_ipc=2.0 + d) for sy, d in (("AUDCAD", 0.4), ("EURCHF", -0.3), ("NZDUSD", 0.2)) for h in ("a", "b") for k, w in ((1, "won"), (2, "lost"), (3, "tied"))]
    ra = [dict(c, a_ipc=c["a_ipc"] - (0.5 if c["sym"] == "NZDUSD" else 0.0), word="lost" if c["sym"] == "NZDUSD" else c["word"]) for c in rs]
    lr = rand_leg_rows(rs, ra)
    check(len(lr) == 6 and lr[0][0] == "AUDCAD" and lr[0][1] == "a" and lr[0][2] == 3 and abs(lr[0][3] - 0.4) < 1e-9 and lr[0][4] == (1, 1, 1) and lr[-1][0] == "NZDUSD" and abs(lr[-1][5] - (-0.3)) < 1e-9 and lr[-1][6] == (0, 0, 3), "rand_leg_rows: per leg and half, parents, static median and w/t/l, adaptive median and w/t/l")
    ag_ = rand_pair_agreement(rs, ra)
    check(ag_["AUDCAD"] == (6, 6, 6, 0, 0) and ag_["NZDUSD"][0] == 6 and ag_["NZDUSD"][1] == 2 and ag_["NZDUSD"][3] == 6 and ag_["NZDUSD"][4] == 0 and ag_["NZDUSD"][2] == 0, "rand_pair_agreement: the same parent, half and direction; the word equals in the untouched legs only; the sign differs in NZDUSD; static better when the adaptive change is lower: %s" % ag_["NZDUSD"].__repr__())
    check(rand_pair_agreement(rs, []) == {} and rand_pair_agreement([], ra) == {}, "rand_pair_agreement: nothing without the other route")
    plan_c = {"legs": {"AUDCAD": {"precheck": {"allowed": False}}, "EURCHF": {"precheck": {"allowed": True}}}}
    ln = d3b_rand_lines(rs, ra, [], plan_c, {("AUDCAD", "p1"): {"share": 0.5, "one_list": 0.2}}, [{"sym": "AUDCAD", "arm": "sc_x"}])
    tx_ = "\n".join(ln)
    check(ln[0].startswith("TABLE R1") and "POOLED over 18 static RAND cells" in tx_ and "READING PER LEG" in tx_ and "AUDCAD  ranking FORBIDDEN" in tx_ and "PAIRED WITH THE ADAPTIVE ROUTE" in tx_ and "TABLE 3  CARD LIQUIDATION" in tx_ and "WHAT THE CARDS SHOW (a description, no prediction was written for these cards)" in tx_ and "MISSING CARDS (1)" in tx_ and "1 of 1 arms at or above 1 percent" in tx_, "d3b_rand_lines: table, pooled reference, reading per leg with the pre-check, pairing, liquidation table, description, missing cards")
    check("3 legs of ONE tape" in tx_ and "RAND cap x0.5 STATIC route" in tx_ and "RAND cap x0.5 ADAPTIVE route" in tx_ and "0.2500" in tx_ and "ЗАКОН cannot be printed" in tx_ and "differs from the adaptive one on 1 of 3 legs: NZDUSD" in tx_, "d3b_rand_lines: leg or law in units with the sign p of three legs (0.25); the sign of the static median differs on NZDUSD: %s" % [x for x in ln if "differs from" in x])
    check("AUDCAD  static median / adaptive median of the change of income per capital: A +0.400 / +0.400; B +0.400 / +0.400" in tx_ and "the static arm LOSES in 6 of 18 RAND cells, the adaptive arm of the same parents in 10 of 18; 0 of 1 static arms are identical" in tx_, "d3b_rand_lines: the description names the medians of both routes per leg and half, and the lost counts of the two routes")
    # asymmetric halves, a zero median, an adaptive-better leg, two legs only
    spec = (("AUDCAD", {"a": (0.0, 0.3), "b": (0.0, 0.3)}), ("EURCHF", {"a": (0.5, 0.1), "b": (-0.2, -0.6)}), ("NZDUSD", {"a": (0.2, 0.9), "b": (-0.1, -0.1)}), ("EURGBP", {"a": (0.3, 0.0), "b": (0.3, 0.0)}))
    r2s, r2a = [], []
    for sy, hv in spec:
        for h, (dsx, dax) in hv.items():
            for k, w in ((1, "won"), (2, "lost"), (3, "tied")):
                r2s.append(_st_cell(sy, h, w, tier="rand", parent="p%d" % k, p_ipc=2.0, a_ipc=2.0 + dsx))
                r2a.append(_st_cell(sy, h, w, tier="rand", parent="p%d" % k, p_ipc=2.0, a_ipc=2.0 + dax))
    l2 = dict(((r[0], r[1]), r) for r in rand_leg_rows(r2s, r2a))
    check(abs(l2[("EURCHF", "a")][3] - 0.5) < 1e-9 and abs(l2[("EURCHF", "b")][3] + 0.2) < 1e-9 and abs(l2[("EURCHF", "a")][5] - 0.1) < 1e-9 and abs(l2[("EURCHF", "b")][5] + 0.6) < 1e-9 and abs(l2[("NZDUSD", "a")][5] - 0.9) < 1e-9 and l2[("AUDCAD", "a")][3] == 0.0 and l2[("NZDUSD", "b")][2] == 3,
          "rand_leg_rows: the two halves of a leg keep their own medians (static and adaptive)")
    check(rand_leg_rows(r2s, [])[0][5] is None and rand_leg_rows(r2s, [])[0][6] is None and "n/a" in "\n".join(d3b_rand_lines(r2s, [], [], plan_c, {}, [])), "rand_leg_rows: no adaptive cell -> None and 'n/a' printed")
    ag2 = rand_pair_agreement(r2s, r2a)
    check(ag2["AUDCAD"] == (6, 6, 0, 0, 6) and ag2["EURCHF"] == (6, 6, 6, 6, 0) and ag2["NZDUSD"] == (6, 6, 6, 0, 3) and ag2["EURGBP"] == (6, 6, 0, 6, 0), "rand_pair_agreement: a zero change differs in sign from a positive one; static better / adaptive better / equal are counted apart: %s" % ag2)
    t2 = "\n".join(d3b_rand_lines(r2s, r2a, _st_champ_cells(2), plan_c, {}, []))
    check("POOLED over 24 static RAND cells (reference only, never the verdict): won 8, tied 8, lost 8;" in t2 and "adaptive cells of the same parents: won 8, tied 8, lost 8 (24 cells)" in t2, "d3b_rand_lines: the pooled counts of the two routes")
    check("static route: the median change of income per capital is positive on EURCHF, EURGBP, NZDUSD, negative on no leg, zero on AUDCAD" in t2 and "differs from the adaptive one on 3 of 4 legs: AUDCAD, EURCHF, EURGBP" in t2 and "RAND cap x0.5 STATIC route" in t2 and "RAND cap x0.5 ADAPTIVE route" in t2, "d3b_rand_lines: zero is not positive; the sign comparison names the flipped legs; both leg-or-law rows with exactly three legs")
    t3 = "\n".join(d3b_rand_lines([c for c in r2s if c["sym"] in ("AUDCAD", "EURCHF")], [c for c in r2a if c["sym"] in ("AUDCAD", "EURCHF")], _st_champ_cells(2), plan_c, {}, []))
    check("RAND cap x0.5 STATIC route" not in t3 and "2 legs of ONE tape" in t3 and "judged" in t3, "d3b_rand_lines: two legs are too few to judge (no leg-or-law row)")
    t4 = "\n".join(d3b_rand_lines(r2s, r2a, [], plan_c, {}, []))
    check(t4.startswith("TABLE R1") and "RAND cap x0.5 STATIC route" in t4, "d3b_rand_lines: no champion cell still prints the table and the leg-or-law rows")
    ll5 = leg_law_d3b_lines(cs, cs[:4])
    check("5 legs of ONE tape" in ll5[0] and "0.0625" in ll5[1], "leg_law_d3b_lines: the number of legs is the larger of the two routes: %s" % ll5[0][-40:])
    tr = render_d3b_rand(rs, ra, [], plan_c, {}, [], {"rows": [{"role": "sarm", "tier": "rand"}] * 9 + [{"role": "sparent", "tier": "rand"}] * 7 + [{"role": "sarm", "tier": "champ"}] * 4}, {"when": "t", "plan_sha": "abc", "md5": "m"})
    check(tr.startswith("T-619 P6b D3b RAND") and "COVERAGE: 18 static RAND cells (two directions per arm row) from 9 RAND arm rows of the plan; 0 arm rows without both cards." in tr and swap_debt(rs) in tr and NAV_CUT_TEXT in tr and "HIT" not in tr and "MISS" not in tr and "(p 0." not in tr, "render_d3b_rand: header, coverage, typed caveats, and no prediction word, no probability")
    # D4: the score of the one local job
    d4s = {"unit": {"sym": "USDCAD", "era": "early", "d0": "2010-05-20", "d1": "2014-12-01"}, "arm": "w16_x", "parent": "f_x", "farm_doc": "logs/x.gz", "differs_from_parent": 4397, "command": "cmd", "bar_mb": 10000.0, "farm_peak_mb": {"max": 9725.7, "n": 197},
           "result": {"identical": True, "sections": {"arm": True, "cycles_raw": True}, "n_cycles": [3263, 3263], "local_peak_mb": 9435.7, "seconds": 120.0, "under_bar": True, "first_cycle": None, "when": "27.10.2026 20:50"}}
    d4t = "\n".join(d4_score_lines(d4s))
    check("IDENTICAL to the farm document: 2 of 2 HARD sections equal; cycles local 3263, farm 3263" in d4t and "REPRODUCED by the local engine on ONE pair-era unit (USDCAD early)" in d4t and "peak 9436 MB against the bar of 10000 MB (under)" in d4t and "DEBT (owner T-495)" in d4t and "SUSPICION" in d4t and "4397 cycle POSITIONS" in d4t, "d4_score_lines: identical result, sections, cycles, peak, the word, the typed DEBT and the suspicion note")
    d4b = "\n".join(d4_score_lines(dict(d4s, result=dict(d4s["result"], identical=False, sections={"arm": True, "cycles_raw": False}, first_cycle=17))))
    check("NOT identical to the farm document: 1 of 2 HARD sections equal (differ: cycles_raw)" in d4b and "first differing cycle 17" in d4b and "NOT reproduced" in d4b and "core-digger" in d4b, "d4_score_lines: a difference names the sections and the first cycle and goes to the core-digger")
    d4n = d4_score_lines({k: v for k, v in d4s.items() if k != "result"})
    check(len(d4n) == 2 and d4n[1].startswith("  NOT RUN") and "nothing is claimed" in d4n[1], "d4_score_lines: no result -> NOT RUN and no claim")
    check("DEBT (owner T-619)" in SWAP_DEBT and "UNDERSTATED" in SWAP_DEBT and "-34561" not in SWAP_DEBT and "-34561" in swap_debt([], True) and "no card liquidation metric" in swap_debt([_st_cell()]) and "-34561" not in swap_debt([_st_cell()]), "SWAP_DEBT: typed with the owner; the registry's estimates only where asked; no metric -> said")
    gc = [dict(_st_cell("EURGBP", "a", parent="pool_x"), p_liq=-43750.0, p_run=-9190.0, a_liq=-22058.0, a_run=-3892.0), dict(_st_cell("EURGBP", "b", parent="pool_x"), p_liq=-43750.0, p_run=-9190.0, a_liq=-22058.0, a_run=-3892.0),
          dict(_st_cell("NZDUSD", "a", parent="pool_y"), p_liq=100.0, p_run=90.0, a_liq=-6845.0, a_run=2160.0), dict(_st_cell("AUDCAD", "a", parent="pool_z"), p_liq=5.0, p_run=5.0, a_liq=7.0, a_run=5.0)]
    gg = swap_gaps(gc)
    check([(round(g), sy, w) for g, sy, _p, w in gg] == [(-34560, "EURGBP", "parent"), (-18166, "EURGBP", "arm"), (-9005, "NZDUSD", "arm")] and len(swap_gaps(gc, 10)) == 6 and len(swap_gaps(gc, 5)) == 5 and len(swap_gaps([dict(gc[0], p_liq=None, a_liq=None)])) == 0, "swap_gaps: the largest |card - hourly| gaps, each parent or arm once, biggest first, a cell without the metric left out: %s" % gg)
    check("Largest gaps in this report: EURGBP pool_x parent -34560, EURGBP pool_x arm -18166, NZDUSD pool_y arm -9005." in swap_debt(gc), "swap_debt: names the measured gaps")
    check(table_d3b(cs, ca, bite, plan)[0].startswith("TABLE D3b") and len(table_d3b(cs, ca, bite, plan)) == 13, "table_d3b: a header, a column line, ten rows and the one-list line")
    with _st_world(), _st_patched(CP, make_cells=lambda sym, side, tier, dirs, parent, par, arm, machine, extra: [_st_cell(sym, "b" if d == "fwd" else "a", "lost", tier=tier, parent=parent, par_src=extra["par_src"]) for d in dirs]):
        cap = _st_cap_plan()
        cp = _FakeCP()
        cps = _FakeCP(flags=list(cp.flags()) + [STATIC_FLAG])
        env, _c = _st_cap_env(cap, cp=cp, cps=cps)
        pb = plan_d3b(cap, cp.parent_config, cps.flags())
        champ_rows = [r for r in pb["rows"] if r["tier"] == "champ"]
        for r in champ_rows:
            cps.cards[(r["catalog"], r["arm"])] = _st_card([_st_cy(1, 3), _st_cy(-1, 4)] + ([_st_cy(1, 9)] if r["role"] == "sarm" else []), cps.flags(), cfg={"use_adx_gate": False})
        cells, missing, bt = d3b_cells(env, pb, ("champ",))
        check(len(cells) == 4 and not missing and len(bt) == 4 and all(v["share"] > 0 for v in bt.values()) and all(c["par_src"] == "static" for c in cells), "d3b_cells: the static arm against the static parent twin of each CHAMP pair, the bite share per pair")
        del cps.cards[(champ_rows[0]["catalog"], champ_rows[0]["arm"])]
        cells2, missing2, bt2 = d3b_cells(env, pb, ("champ",))
        check(len(missing2) == 1 and len(cells2) == 3, "d3b_cells: an arm without its parent card is a missing row")
    seen = []
    with _st_patched(CP, collect_cap=lambda e, plan, machine=None: seen.append([r["tier"] for r in plan["rows"]]) or {"cells": [], "missing": [], "reruns": {}}):
        cells_of_plan(_st_env(), _st_cap_plan(), False)
        cells_of_plan(_st_env(), _st_cap_plan(), True)
        cells_of_plan(_st_env(), _st_cap_plan(), True, ("rand",))
    check("rerun" not in seen[0] and "rerun" in seen[1] and set(seen[0]) == {"champ"} and set(seen[2]) == {"rand", "rerun"}, "cells_of_plan: the pool reading drops the re-run rows, the re-run reading keeps them, the tier filter holds")
    rcs = rr_records(_st_cap_env(_st_cap_plan(), cp=_FakeCP(cards={(r["catalog"], r["arm"]): _st_card([_st_cy(1, 3), _st_cy(-1, 5)], ["--x"]) for r in _st_cap_plan()["rows"] if r["tier"] == "rerun"}))[0], plan_d3a(_st_cap_plan(), "champ"), "champ")
    check(len(rcs) == 4 and all(x["have"] and x["stats"]["n_differ"] == 1 and near(x["stats"]["share"], 0.5) and x["core_rr"] == EXPECT_CORE and x["core_pool"] == CP.POOL_CORE for x in rcs), "rr_records: the re-run card against the pool card, both cores")
    check(all(not x["have"] for x in rr_records(_st_cap_env()[0], plan_d3a(_st_cap_plan(), "champ"), "champ")), "rr_records: no card, no record")
    check(all(x["done_before"] is False for x in rcs) and rr_records(_st_cap_env()[0], dict(rows=[dict(_st_cap_plan()["rows"][-1], sym="NZDUSD", parent="pool_bb2b66d3", tier="rerun")]), "champ")[0]["done_before"], "rr_records: the existing NZDUSD re-run is marked done before")


def _st_side_row(doc, a, b):
    return {"weak": doc.get("_weak", "sell"), "inc_buy": 5.0, "inc_sell": 3.0, "margin": 2.0}


@contextlib.contextmanager
def _st_gpatch(**kw):
    """Module globals of this script replaced for a block."""
    g = globals()
    old = dict((k, g[k]) for k in kw)
    g.update(kw)
    try:
        yield
    finally:
        g.update(old)


def _st_records(check, near) -> None:
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(SD, side_row=_st_side_row, window_epochs_of=lambda era: (0, 1)):
        env, rows, d3b, docs, ran = _st_mini_world(td, all_present=True)
        recs = d1_records(env, rows)
        a = [x for x in recs if x["part"] == "d1a_arm"]
        b = [x for x in recs if x["part"] == "d1b_arm"]
        check(len(a) == 3 and len(b) == 6 and all(x["have"] and x["cmp"]["identical"] and x["exposure"] > 0 for x in recs), "d1_records: nine arms, all with documents, identical to their reference and exposed to the raised stop")
        check(all(x["ref"].startswith("the farm adaptive parent") for x in a) and all(x["ref"].startswith("the farm static parent") for x in b), "d1_records: the primary reference is the same-launch farm parent")
        check(sum(1 for x in a if x["second"] is not None) == 1 and all(x["ctl_vs_local"] is None or x["ctl_vs_local"]["identical"] for x in a), "d1_records: the second column exists where the local f_ parent exists; the farm parent against the local one")
        arm_r = next(r for r in rows if r["part"] == "d1a_arm")
        docs[os.path.normpath(farm_doc(arm_r))] = _st_doc([_st_cy(1, 7, profit=9.0), _st_cy(1, 3), _st_cy(-1, 4)], patch=arm_r["config_patch"], arm=arm_r["arm"])
        recs2 = d1_records(env, rows)
        moved = next(x for x in recs2 if x["part"] == "d1a_arm" and x["arm"] == arm_r["arm"])
        check(not moved["cmp"]["identical"] and moved["cmp"]["n_only_old"] == 1 and moved["cmp"]["n_only_new"] == 1, "d1_records: a changed arm document shows as a counterexample")
        del docs[os.path.normpath(farm_doc(arm_r))]
        check(next(x for x in d1_records(env, rows) if x["arm"] == arm_r["arm"] and x["part"] == "d1a_arm")["have"] is False, "d1_records: a missing arm document is a record without documents")
        crec = d1c_records(env, rows)
        check(all(crec[e]["have"] and crec[e]["noop_vs_s1e"]["identical"] and crec[e]["cmp"]["n_differ"] == 1 and crec[e]["exposure"] == 1 and crec[e]["diff_buy"] == 0 and crec[e]["diff_sell"] == 2 and crec[e]["first"]["direction"] == -1 for e in ERAS), "d1c_records: the fresh noop equals the S1e noop, the arm differs in the sell cycle that reached knee 11")
        it = dict((i["id"], i) for i in d1c_items(crec))
        check([it[i]["hit"] for i in (97, 98, 99, 100)] == [True] * 4 and it[101]["hit"] is False, "d1c_items on records from documents: floor ratio 1.000 is not above 1")
        d2 = d2_records(env, rows)
        check(len(d2) == 14 and sum(1 for x in d2 if x["prior"]) == 1 and [x["have"] for x in d2 if x["prior"]] == [False] and all(x["have"] and x["cmp"]["identical"] for x in d2 if not x["prior"]), "d2_records: 13 cells with documents and the earlier re-run as a record of its own")
        r_d2 = next(r for r in rows if r["part"] == "d2")
        docs[os.path.normpath(farm_doc(r_d2))]["_weak"] = "buy"
        d2b = d2_records(env, rows)
        moved = next(x for x in d2b if x["sym"] == r_d2["sym"] and x["era"] == r_d2["era"] and not x["prior"])
        check(moved["weak_old"] == "sell" and moved["weak_new"] == "buy", "d2_records: the weak side of the saved and of the new document are read separately")
        # prior records and the real Env methods
        s1n_rows = [S1.row("AUDCAD", "early", "mdp_aaaa0001", {"x": 1}, False, "s1nc", "s1nc", parent="f_aaaa0001", arm_kind="mdp", part="drop", scaled={"mult_stop_base_buy": 8}),
                    S1.row("AUDCAD", "early", "f_aaaa0002", {"y": 1}, True, "s1nc", "s1nc", arm_kind="par", part="flat"),
                    S1.row("AUDCAD", "early", "mdp_aaaa0002", {"y": 1, "z": 2}, True, "s1nc", "s1nc", parent="f_aaaa0002", arm_kind="mdp", part="flat", scaled={"mult_stop_base_buy": 8})]
        write_json(s1n_rows, os.path.join(td, "s1n.json"))
        with _st_gpatch(S1N_PLAN=os.path.join(td, "s1n.json")):
            e2 = _st_env(docs=docs, read_doc=lambda p: docs.get(os.path.normpath(p)), done_picks_fn=None)
            check(e2.done_picks() == ({("AUDCAD", "f_aaaa0001")}, {("AUDCAD", "f_aaaa0002")}), "Env.done_picks: the dropped and the static-flat parents of the rows of plan s1n_cure")
            for r in s1n_rows:
                if r["arm_kind"] == "mdp":
                    docs[os.path.normpath(S1.farm_path(r))] = _st_doc([_st_cy(1, 3)])
            docs[os.path.normpath(S1.farm_path(s1n_rows[1]))] = _st_doc([_st_cy(1, 3)])
            docs[os.path.normpath(S1.local_ref_path("AUDCAD", "early", "f_aaaa0001", "pool"))] = _st_doc([_st_cy(1, 3)])
            pr = prior_records(e2)
            check(len(pr["d1a"]) == 1 and len(pr["d1b"]) == 1 and pr["d1a"][0]["cmp"]["identical"] and pr["d1b"][0]["cmp"]["identical"] and pr["d1a"][0]["have"], "prior_records: the earlier picks compared by the same function")
        with _st_gpatch(S1N_PLAN=os.path.join(td, "absent.json")):
            check(prior_records(_st_env()) == {"d1a": [], "d1b": []}, "prior_records: no earlier plan, no records")
            try:
                _st_env(done_picks_fn=None).done_picks()
                check(False, "Env.done_picks refuses without the rows of plan s1n_cure")
            except SystemExit:
                check(True, "Env.done_picks refuses without the rows of plan s1n_cure")
        e3 = _st_env(served_static_fn=None, written=lambda j: True if j["sub"] == "s1n" else None)
        c0 = _st_cand()
        check(e3.served_static(c0) == "farm:s1n", "Env.served_static: a farm static document of s19 / s1n")
        with _st_patched(SS, local_static_path=lambda row: "/x"):
            check(_st_env(served_static_fn=None).served_static(c0) == "local", "Env.served_static: only a local static document")
        with _st_patched(SS, local_static_path=lambda row: None):
            check(_st_env(served_static_fn=None).served_static(c0) is None, "Env.served_static: nowhere")
        with _st_patched(D, drop_table=lambda *a: []), _st_patched(SD, cure_candidates=lambda t, b, f, d: {"drop": ["d"], "flat": ["f"]}):
            check(_st_env(candidates_fn=None).candidates() == {"drop": ["d"], "flat": ["f"]}, "Env.candidates: the table of the drop rule and the cure candidates")
        e4 = _st_env(swap0_fn=None, read_doc=lambda p: _st_doc([_st_cy()], swap="off") if "SYM" in p else None)
        with _st_patched(SD, swap0_path=lambda sym, era: "/p/SYM_%s_%s" % (sym, era)):
            d_, p_, ch_ = e4.swap0_of("AUDCAD", "early")
            check(d_ is not None and p_ == "/p/SYM_AUDCAD_early" and ch_ == (_CHAMP[0], _CHAMP[1][:8]), "Env.swap0_of: the saved document, its path and its champion")
        check(e4.base("X") == _st_cfg() and e4.base("X") is not e4.base("X") and e4.noop_patch("X") == {"max_spread": 50} and e4.static_changes("NZDCHF")["sides"] == {"sell": D1C_KNEE} and e4.champion_ref("X") == _CHAMP, "Env: base is cached and copied, noop patch, static changes, champion")
        check(e4.manifest() == {"files": {}} and e4.seconds("AUDCAD", "early", True) == 150.0 and e4.local_parent_path(c0).endswith("pool/AUDCAD_f_aaaa0001_2010-05-20_2014-12-01.json.gz"), "Env: manifest, seconds, local parent path")
        # score_text end to end on the full world
        txt = score_text(env, "d1")
        check(txt.count("T-619 P6b D1") == 2 and "TABLE D1a" in txt and "TABLE D1c" in txt, "score_text d1: the D1 report and the D1c report in one text")
        txt = score_text(env, "d2")
        check(txt.startswith("T-619 P6b D2") and "TABLE D2" in txt, "score_text d2")
        plan_c = plan_d3a(_st_cap_plan(), "champ")
        write_json(plan_c, PLAN_D3A["d3a_champ"])
        with _st_patched(CP, collect_cap=lambda e, plan, machine=None: {"cells": _st_champ_cells(8), "missing": [], "reruns": {}}):
            txt = score_text(_st_cap_env(_st_cap_plan())[0], "d3a")
            check(txt.startswith("T-619 P6b D3a") and "TABLE D3a-1" in txt, "score_text d3a (no RAND re-runs yet)")
            cap = _st_cap_plan()
            cps = _FakeCP(flags=["--interleaved", "--enable-swap", STATIC_FLAG])
            pb = plan_d3b(cap, cps.parent_config, cps.flags())
            write_json(pb, PLAN_D3B)
            for r in pb["rows"]:
                if r["tier"] == "champ":
                    cps.cards[(r["catalog"], r["arm"])] = _st_card([_st_cy(1, 3), _st_cy(-1, 4)] + ([_st_cy(1, 9)] if r["role"] == "sarm" else []), cps.flags(), cfg={"use_adx_gate": False})
            with _st_patched(CP, make_cells=lambda sym, side, tier, dirs, parent, par, arm, machine, extra: [_st_cell(sym, "b" if d == "fwd" else "a", "lost", tier=tier, parent=parent, par_src="static") for d in dirs]):
                txt = score_text(_st_cap_env(cap, cps=cps)[0], "d3b")
            check(txt.startswith("T-619 P6b D3b") and "TABLE D3b" in txt, "score_text d3b")
        try:
            score_text(env, "zzz")
            check(False, "score_text refuses an unknown score")
        except SystemExit:
            check(True, "score_text refuses an unknown score")
        out_p = os.path.join(td, "score.txt")
        envq = _st_env(docs=docs, read_doc=lambda p: docs.get(os.path.normpath(p)), unit_of=lambda *a: None)
        check(cmd_score(envq, "d2", out_p) == 0 and io.open(out_p, encoding="utf-8").read().startswith("T-619 P6b D2"), "cmd_score writes the report to the path given")


def _st_peak_world():
    d0e, d1e = T14.ERAS["early"]
    d0m, d1m = T14.ERAS["mid"]
    metas = {}
    for sym, era, vals in (("USDCAD", "early", (9630.0, 9726.0)), ("AUDCAD", "early", (10293.0, 10956.0)), ("NZDUSD", "early", (7989.0,)), ("NZDCHF", "mid", (17232.0, 17400.0)), ("USDCAD", "mid", (23267.0,)), ("GBPCHF", "early", (13058.0,))):
        d0, d1 = (d0e, d1e) if era == "early" else (d0m, d1m)
        for i, v in enumerate(vals):
            metas["/pool/s19/%s_w16_%04d_%s_%s.farm.json.gz.meta.json" % (sym, i, d0, d1)] = {"maxrss_mb": v, "seconds": 100.0 + i}
    metas["/pool/s19/USDCAD_w16_zzzz_2008-01-01_2009-01-01.farm.json.gz.meta.json"] = {"maxrss_mb": 1.0}
    metas["/pool/s19/broken.meta.json"] = {"maxrss_mb": 5.0}
    metas["/pool/s19/AUDCAD_x_%s_%s.farm.json.gz.meta.json" % (d0e, d1e)] = ["not a dict"]

    def reader(p):
        return metas[p]
    return sorted(metas), reader


def _st_d4(check, near) -> None:
    paths, reader = _st_peak_world()
    farm = farm_peak_table(listing=lambda: paths, reader=reader)
    check(farm[("USDCAD", "early")] == {"n": 2, "min": 9630.0, "med": 9726.0, "max": 9726.0, "sec_med": 101.0} and farm[("AUDCAD", "early")]["max"] == 10956.0 and ("USDCAD", "mid") in farm, "farm_peak_table: per pair and era the count, min, median, max and the median seconds")
    check(all(k[1] in ("early", "mid") for k in farm) and ("USDCAD", "2008") not in farm and len([k for k in farm if k == ("AUDCAD", "early")]) == 1, "farm_peak_table: other windows and malformed sidecars are skipped")
    check(farm_peak_table(listing=lambda: paths, reader=lambda p: (_ for _ in ()).throw(OSError("gone"))) == {}, "farm_peak_table: an unreadable sidecar is skipped")
    d0e, d1e = T14.ERAS["early"]
    lpaths = ["/h/pool/USDCAD_f_aaaa0001_%s_%s.json.gz" % (d0e, d1e), "/h/static/USDCAD_f_aaaa0002_%s_%s.json.gz" % (d0e, d1e), "/h/pool/AUDCAD_f_x_2008-02-01_2008-10-10.json.gz", "/h/pool/badname.json.gz", "/h/pool/GBPCHF_f_y_%s_%s.json.gz" % (d0e, d1e)]
    heads = {lpaths[0]: '{"peak_memory_mb": 9285.2, "x": 1}', lpaths[1]: '{"peak_memory_mb": 9532.0}', lpaths[2]: '{"peak_memory_mb": 1.0}', lpaths[3]: '{"peak_memory_mb": 2.0}', lpaths[4]: "{}"}
    loc = local_peak_table(listing=lambda: lpaths, head=lambda p: heads[p])
    check(loc == {("USDCAD", "early"): {"n": 2, "min": 9285.2, "max": 9532.0}}, "local_peak_table: the peak recorded in the head of each local document, the other windows, bad names and documents without the field skipped")
    check(local_peak_table(listing=lambda: lpaths[:2], head=lambda p: (_ for _ in ()).throw(OSError("x"))) == {}, "local_peak_table: an unreadable document is skipped")
    check(pick_d4_unit(farm) == ("USDCAD", "early") and pick_d4_unit({("NZDUSD", "early"): {"max": 1.0}, ("AUDCAD", "early"): {"max": 5.0}}) == ("AUDCAD", "early"), "pick_d4_unit: the smallest PROVEN pair (NZDUSD is not one) in the early era")
    try:
        pick_d4_unit({})
        check(False, "pick_d4_unit refuses without sidecars")
    except SystemExit:
        check(True, "pick_d4_unit refuses without sidecars")
    arms = [{"arm": "w16_b", "sym": "USDCAD", "era": "early", "arm_kind": "w16", "parent": "f_b", "config_patch": {"g": 1}, "sub": "s19", "static": True}, {"arm": "w16_a", "sym": "USDCAD", "era": "early", "arm_kind": "w16", "parent": "f_a", "config_patch": {"g": 2}, "sub": "s19", "static": True},
            {"arm": "w16_c", "sym": "USDCAD", "era": "early", "arm_kind": "w16", "parent": "f_c", "config_patch": {"g": 3}, "sub": "s19", "static": True}]
    diffs = {"w16_a": 7, "w16_b": 7, "w16_c": None}
    check(pick_d4_arm(arms, lambda r: diffs[r["arm"]])["arm"] == "w16_b", "pick_d4_arm: the most differing cycles, a tie by arm name, a missing document skipped")
    try:
        pick_d4_arm(arms, lambda r: None)
        check(False, "pick_d4_arm refuses when no arm has documents")
    except SystemExit:
        check(True, "pick_d4_arm refuses when no arm has documents")
    env = _st_env()
    spec = d4_spec(env, farm, loc, arms, lambda r: diffs[r["arm"]])
    check(spec["unit"] == {"sym": "USDCAD", "era": "early", "d0": d0e, "d1": d1e} and spec["arm"] == "w16_b" and spec["local_ok_under_bar"] and spec["differs_from_parent"] == 7 and spec["local_doc"].endswith("%s/USDCAD_w16_b_%s_%s.json.gz" % (D4_SUB, d0e, d1e)) and spec["bar_mb"] == LOCAL_PEAK_BAR_MB, "d4_spec: the unit, the arm, the local path, the bar")
    over = d4_spec(env, farm, {("USDCAD", "early"): {"n": 1, "min": 1.0, "max": 10400.0}}, arms, lambda r: diffs[r["arm"]])
    check(over["local_ok_under_bar"] is False and d4_spec(env, farm, {}, arms, lambda r: 1)["local_ok_under_bar"] is False, "d4_spec: a local peak at or over the bar, or none recorded, is not allowed")
    txt = "\n".join(d4_lines(spec, farm, loc, free_gb=40.0, gate_state="free"))
    check("USDCAD early" in txt and "UNDER the bar" in txt and "w16_b" in txt and "proven" in txt and "now 40.0 GB" in txt and "mid era cannot be proven locally" in txt.replace("so the mid era ", "mid era ") or "cannot be proven locally" in txt, "d4_lines: the unit table, the unit, the arm, the gate, the mid-era statement")
    txt2 = "\n".join(d4_lines(over, farm, loc))
    check("NOT under the bar" in txt2 and "not read" in txt2, "d4_lines: a unit over the bar says so")
    farm_mid_small = {**farm, ("USDCAD", "mid"): {"n": 1, "min": 9000.0, "med": 9000.0, "max": 9000.0, "sec_med": 1.0}}
    check("can be tried locally for those pairs" in "\n".join(d4_lines(spec, farm_mid_small, loc)), "d4_lines: a proven pair with a mid-era peak under the bar is named")
    with tempfile.TemporaryDirectory() as td, _st_paths(td):
        local_doc = _st_doc([_st_cy(1, 3)], peak_memory_mb=9400.0)
        farm_doc_ = _st_doc([_st_cy(1, 3)])
        cmpd = {"identical": True, "sections": {"cycles_raw": {"equal": True}}, "n_cycles": (1, 1), "first_cycle": None}
        run = lambda: os.path.join(td, "local.json.gz")                                            # noqa: E731
        E = lambda **kw: _st_env(heavy_wait=lambda label, log=None, max_wait_h=48.0: True, read_doc=lambda p: local_doc if p.endswith("local.json.gz") else farm_doc_, **kw)            # noqa: E731
        rc = d4_local_run(E(), spec, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: cmpd)
        res = load_json(D4_SPEC)["result"]
        check(rc == 0 and res["identical"] and res["under_bar"] and res["local_peak_mb"] == 9400.0 and res["n_cycles"] == [1, 1], "d4_local_run: identical -> exit 0, the result and the peak written next to the spec")
        rc = d4_local_run(E(), spec, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: dict(cmpd, identical=False, first_cycle={"index": 3}))
        check(rc == 1 and load_json(D4_SPEC)["result"]["identical"] is False, "d4_local_run: not identical -> exit 1")
        check(d4_local_run(E(), over, free_gb_fn=lambda: 40.0, run_fn=run) == 3, "d4_local_run: refuses a unit over the bar")
        check(d4_local_run(E(local_core=lambda: "deadbeef"), spec, free_gb_fn=lambda: 40.0, run_fn=run) == 4, "d4_local_run: refuses on another local core")
        check(d4_local_run(E(), spec, free_gb_fn=lambda: 10.0, run_fn=run) == 3, "d4_local_run: refuses without the free memory")
        check(d4_local_run(_st_env(heavy_wait=lambda label, log=None, max_wait_h=48.0: False), spec, free_gb_fn=lambda: 40.0, run_fn=run) == 3, "d4_local_run: refuses when the heavy gate does not free up")
        check(d4_local_run(_st_env(heavy_wait=lambda label, log=None, max_wait_h=48.0: True, read_doc=lambda p: None), spec, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: cmpd) == 2, "d4_local_run: an unreadable document is exit 2")
        check(d4_local_run(E(), dict(spec, config_patch=None), free_gb_fn=lambda: 40.0, run_fn=run) == 3, "d4_local_run: a spec without a patch is refused")
        out = []
        with _st_gpatch(real_d4_spec=lambda e: (spec, farm, loc)):
            ee = E(out=out.append)
            check(cmd_d4(ee, False) == 0 and any("THE UNIT" in x for x in out) and os.path.exists(D4_SPEC), "cmd_d4: prints the lines and writes the spec")


def _st_chain_design(check, near) -> None:
    import after_job as AJ
    plans = chain_plans()
    check(set(plans) == {"main", "optional"} and all(set(p) == {"job", "max_wait_h", "then"} for p in plans.values()), "chain_plans: two plans in the chain format {job, max_wait_h, then}")
    steps = plans["main"]["then"] + plans["optional"]["then"]
    check(plans["main"]["then"][0]["name"].startswith("T619 debts2 judged mini-run") and "needs" not in plans["main"]["then"][0] and all(s.get("needs") == [mini_need()] for s in steps[1:]), "chain: only the mini-run is unguarded; every other step needs the clean summary line")
    check([s["heavy"] for s in plans["main"]["then"]] == [False] * 7 and [s["heavy"] for s in plans["optional"]["then"]] == [False, False, True], "chain: the farm steps are not heavy, the one local D4 job is")
    check(all(s["cmd"][:5] == ["python", "-u", "-X", "utf8", "scripts/t619_debts2.py"] and all(isinstance(x, str) for x in s["cmd"]) for s in steps), "chain: every step is one python command line of this script")
    cmds = [" ".join(s["cmd"][5:]) for s in plans["main"]["then"]]
    check(cmds == ["--mini --wait-hours 6", "--launch hist --stage 2 --wait-hours 4", "--launch hist --stage 1 --wait-hours 4", "--launch hist --stage 4 --wait-hours 4", "--launch hist --stage 3 --wait-hours 4",
                   "--launch d3a_champ --wait-hours 4", "--launch d3b --stage 1 --wait-hours 4"], "chain: mini, D1c, D1a, D2, D1b, D3a, D3b in this order")
    check(" ".join(plans["optional"]["then"][2]["cmd"][5:]) == "--d4 --local-run --wait-hours 2", "chain: the optional D4 step")
    with tempfile.TemporaryDirectory() as td, _st_paths(td):
        out = []
        env = _st_env(out=out.append)
        check(cmd_chain(env, False) == 0 and not os.path.exists(CHAIN_FILES["main"]), "cmd_chain without --write writes nothing")
        check(cmd_chain(env, True) == 0 and load_json(CHAIN_FILES["main"]) == plans["main"] and load_json(CHAIN_FILES["optional"]) == plans["optional"], "cmd_chain --write: both files hold the plans")
        rep_dir = os.path.join(td, "docs", "reports")
        os.makedirs(rep_dir)
        need = plans["main"]["then"][1]["needs"]
        rp = os.path.join(rep_dir, "T619_debts2_mini.txt")
        io.open(rp, "w", encoding="utf-8").write("x\nSUMMARY: 7 of 7 jobs PASS; failed: none\n")
        check(AJ.needs_ok(need, root=td)[0] is True, "after_job.needs_ok: the clean summary line lets the queue go on")
        io.open(rp, "w", encoding="utf-8").write("x\nSUMMARY: 6 of 7 jobs PASS; failed: M4 (x)\n")
        check(AJ.needs_ok(need, root=td)[0] is False, "after_job.needs_ok: a failed mini-run stops the queue")
        io.open(rp, "w", encoding="utf-8").write("x\nSUMMARY: not a clean mini-run (farm core differs from the local core); 7 of 7 jobs judged ok; failed: none\n")
        check(AJ.needs_ok(need, root=td)[0] is False, "after_job.needs_ok: a core mismatch stops the queue although the jobs were judged ok")
        os.remove(rp)
        check(AJ.needs_ok(need, root=td)[0] is False, "after_job.needs_ok: no report, no queue")
    blocks = registry_blocks("03:50 27.10.2026")
    check(set(blocks) == {"predict_1027debts2", "plan_1027debts2"} and all(("(%d)" % i) in blocks["predict_1027debts2"] for i in range(90, 116)) and "WRITTEN BEFORE THE FULL PLANS RUN" in blocks["predict_1027debts2"] and "03:50 27.10.2026" in blocks["predict_1027debts2"], "registry_blocks: the prediction block holds every number and the stamp")
    check(all(ord(c) < 128 for c in blocks["plan_1027debts2"]) and "Nothing changes a live bot" in blocks["plan_1027debts2"], "registry_blocks: the plan block is ASCII and says nothing changes live")
    cl = command_lines()
    check(any("--mini --wait-hours 6" in c for c in cl) and any("after_job.py --plan logs/chains/T619_debts2_chain_plan.json" in c for c in cl) and any("--score d1|d2|d3a|d3b" in c for c in cl) and len(cl) == 18, "command_lines: the exact lines of the duty session")
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(SD, side_row=_st_side_row, window_epochs_of=lambda era: (0, 1)):
        env, rows, d3b, docs, ran = _st_mini_world(td, all_present=True)
        cap = _st_cap_plan("pool_bb2b66d3")
        plans_ = {"d3a_champ": plan_d3a(cap, "champ"), "d3a_rand": plan_d3a(cap, "rand")}
        for n in plans_:
            write_json(plans_[n], PLAN_D3A[n])
        env.cap_plan_fn = lambda: cap
        paths, reader = _st_peak_world()
        farm = farm_peak_table(listing=lambda: paths, reader=reader)
        loc = local_peak_table(listing=lambda: [], head=None)
        spec = d4_spec(env, farm, {("USDCAD", "early"): {"n": 1, "min": 9000.0, "max": 9500.0}}, [{"arm": "w16_a", "sym": "USDCAD", "era": "early", "arm_kind": "w16", "parent": "f_a", "config_patch": {"g": 1}, "sub": "s19", "static": True}], lambda r: 5)
        with _st_gpatch(real_d4_spec=lambda e: (spec, farm, loc)):
            d = design_data(env)
        check(set(d) >= {"rows", "plans", "d3b", "cap", "mini", "cost", "spec", "farm_peaks", "local_peaks", "d1c_noop", "d1c_base", "rr_missing", "rr_rand_missing"} and len(d["mini"]) == 7 and len(d["rr_missing"]) == 3 and len(d["rr_rand_missing"]) == 2, "design_data: everything the report prints %s" % ([len(d["mini"]), len(d["rr_missing"]), len(d["rr_rand_missing"]), sorted(set(d))],))
        check(d["d1c_noop"]["early"]["exposure"] == 1 and d["d1c_noop"]["early"]["levels"] == [11] and d["d1c_base"][D1C_PATCH_FIELD] == 9, "design_data: the D1c exposure is read from the S1e noop documents")
        L = design_lines(d)
        text = "\n".join(L)
        check("CHAIN WALL TIME" in text and "main chain = mini-run 0.6" in text and "optional chain" in text, "design_lines: the wall time of the chains is summed from the cost tables")
        for key in ("DEFECTS AND DOUBTS", "D1 (owner T-616)", "D2 (owner T-590)", "D3 (owner T-495)", "D4 - WHAT ONE LOCAL ENGINE JOB", "THE JUDGED MINI-RUN", "COST (estimates", "PREDICTIONS (90)-(115)", "COMMAND LINES (exact)",
                    "CHAIN (logs/chains/T619_debts2_chain_plan.json", "TYPED CAVEATS", "TEXT BLOCKS FOR THE DUTY SESSION", "PLAIN LANGUAGE", "ДОГАДКА", "predict_1027debts2"):
            check(key in text, "design_lines: section %r" % key)
        check("1. A COUNT IN THE BRIEF IS WRONG: the CHAMP parents of cap05 without a re-run are 3, not 8" in text, "design_lines: defect 1 carries the count found by code")
        odd = sorted(set(c for c in text if ord(c) >= 128 and not ("Ѐ" <= c <= "ӿ" or c in "''")))
        check(not odd, "design_lines: ASCII except the Cyrillic words (found %s)" % odd)
        check("корзин" not in text.lower(), "design_lines: the plain-language part says цикл / портфель, never корзина")
        p = os.path.join(td, "design_out.txt")
        with _st_patched(sys.modules[__name__], design_data=lambda e: d):
            check(cmd_design(env, p) == 0, "cmd_design returns 0")
        written = io.open(p, encoding="utf-8").read().splitlines()
        check(written[0].startswith("T-619 P6b DEBTS 2:") and written[1].startswith(PROV + ": written ") and "script md5" in written[1] and "no engine run, no farm job, no ssh" in written[1], "cmd_design: a title line and the provenance line first")


def _st_commands(check, near) -> None:
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(CP, lint_cap=lambda plan, env: {"problems": [], "notes": [], "n": len(plan["rows"])}):
        cap = _st_cap_plan("pool_bb2b66d3")
        cp = _FakeCP()
        cps = _FakeCP(flags=list(cp.flags()) + [STATIC_FLAG])
        out = []
        env = _st_env(out=out.append, cap_plan_fn=lambda: cap, cp=cp, cps=cps)
        for n in PLAN_NAMES:
            check(cmd_plan(env, n, write=True) == 0 and os.path.exists(path_of(n)), "cmd_plan %s --write: a lint-clean plan is written" % n)
            check(cmd_check_plan(env, n) == 0, "cmd_check_plan %s: the written plan lints clean and equals the plan the rules give now" % n)
        txt = "\n".join(out)
        check("plan hist:" in txt and "plan d3b:" in txt and "lint: 0 problems" in txt and "plan written" in txt, "cmd_plan prints the sizes, the lint and the written file")
        rows = S1.load_plan(PLAN_HIST)
        write_json(rows[:-1] + [dict(rows[-1], sub="x")], PLAN_HIST)
        check(cmd_check_plan(env, "hist") == 2, "cmd_check_plan: a tampered plan file fails")
        write_json(rows, PLAN_HIST)
        tam = load_json(PLAN_D3B)
        write_json(dict(tam, k=0.75), PLAN_D3B)
        check(cmd_check_plan(env, "d3b") == 2, "cmd_check_plan: a tampered cap-format plan fails")
        write_json(tam, PLAN_D3B)
        os.remove(PLAN_D3B)
        check(cmd_check_plan(env, "d3b") == 2 and any("is missing" in x for x in out), "cmd_check_plan: a missing file is named")
        write_json(tam, PLAN_D3B)
        _RULES["new"] = False
        os.remove(PLAN_HIST)
        check(cmd_plan(env, "hist", write=True) == 2 and not os.path.exists(PLAN_HIST), "cmd_plan: a lint problem returns 2 and writes nothing")
        _RULES["new"] = True
        cmd_plan(env, "hist", write=True)
        out.clear()
        check(cmd_cost(env) == 0 and any("plan hist" in x for x in out) and any("plan d3b" in x for x in out), "cmd_cost: the tables of every plan")
        out.clear()
        check(cmd_progress(env) == 0 and any("hist:" in x and "documents written" in x for x in out) and any("d3b:" in x and "cards present" in x for x in out), "cmd_progress: documents written and cards present per stage")
        # launchers
        seen = {}

        def fake_launcher(path, stage, era, farm=None, dry=False, hooks=None):
            seen.update(path=path, stage=stage, era=era, dry=dry, hooks=hooks)
            return 0
        env.farm = object()
        env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (True, 99.0)
        check(cmd_launch_hist(env, 2, "early", True, 0.0, launcher=fake_launcher) == 0 and seen["stage"] == 2 and seen["era"] == "early" and seen["dry"] and seen["path"] == PLAN_HIST, "cmd_launch_hist: the launcher gets the plan, the stage, the era")
        rep = seen["hooks"]["lint"](S1.load_plan(PLAN_HIST))
        check(rep["problems"] == [] and seen["hooks"]["make_jobs"] is jobs_of, "cmd_launch_hist: the lint of this module and its job maker are the hooks")
        env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (False, 30.0)
        check(cmd_launch_hist(env, 2, None, False, 0.0, launcher=fake_launcher) == 3, "cmd_launch_hist: the memory gate refuses with exit 3")
        env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (True, 99.0)
        os.remove(PLAN_HIST)
        check(cmd_launch_hist(env, 2, None, False, 0.0, launcher=fake_launcher) == 2, "cmd_launch_hist: no plan file, exit 2")
        calls = []
        with _st_patched(CP, cmd_launch_cap=lambda e, path, stage, legs, dry, wait: calls.append((path, stage, legs, dry, wait)) or 0):
            check(cmd_launch_cap(env, "d3a_champ", None, ["AUDCAD"], True, 1.0) == 0 and calls == [(PLAN_D3A["d3a_champ"], 3, ["AUDCAD"], True, 1.0)], "cmd_launch_cap d3a: the stage-3 launcher of t619_clean_pairs on this plan")
            check(cmd_launch_cap(env, "d3a_rand", 3, None, False, 0.0) == 0 and calls[-1][0] == PLAN_D3A["d3a_rand"], "cmd_launch_cap d3a_rand")
        write_json(dict(load_json(PLAN_D3A["d3a_champ"]), rows=load_json(PLAN_D3A["d3a_champ"])["rows"][:-1] + [dict(load_json(PLAN_D3A["d3a_champ"])["rows"][-1], patch={"x": 1})]), PLAN_D3A["d3a_champ"])
        check(cmd_launch_cap(env, "d3a_champ", None, None, True, 0.0) == 2, "cmd_launch_cap d3a: a lint problem stops the launch")
        os.remove(PLAN_D3A["d3a_rand"])
        check(cmd_launch_cap(env, "d3a_rand", None, None, True, 0.0) == 2, "cmd_launch_cap: no plan file, exit 2")
        with _st_patched(CP, cap_gates=lambda e: 0):
            out.clear()
            check(cmd_launch_cap(env, "d3b", 1, None, True, 0.0) == 0 and not cps.dispatched and any("2 legs with missing cards" in x for x in out), "cmd_launch_cap d3b --dry: the legs with missing cards, nothing dispatched")
            check(cmd_launch_cap(env, "d3b", None, None, False, 0.0) == 0 and [d[0] for d in cps.dispatched] == ["AUDCAD", "NZDUSD"] and all(len(d[1]) == 4 for d in cps.dispatched), "cmd_launch_cap d3b: stage 1 by default, one dispatch per leg with the two parents and the two arms")
            n_cards = len(cps.cards)
            check(cmd_launch_cap(env, "d3b", 1, None, False, 0.0) == 0 and len(cps.dispatched) == 2 and len(cps.cards) == n_cards, "cmd_launch_cap d3b: a second launch finds every card and dispatches nothing")
            env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (False, 30.0)
            cps.cards.clear()
            check(cmd_launch_cap(env, "d3b", 1, None, False, 0.0) == 3 and len(cps.dispatched) == 2, "cmd_launch_cap d3b: the memory gate refuses with exit 3 before a leg starts")
            env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (True, 99.0)
            cps.fail_dispatch = True
            check(cmd_launch_cap(env, "d3b", 1, ["AUDCAD"], False, 0.0) == 2 and any("FAILED" in x for x in out), "cmd_launch_cap d3b: a failed leg returns 2 and says so")
            cps.fail_dispatch = False
        with _st_patched(CP, cap_gates=lambda e: 4):
            check(cmd_launch_cap(env, "d3b", 1, None, False, 0.0) == 4, "cmd_launch_cap d3b: the gates of the cap launcher stop the launch (exit 4)")
        # gates of the history launcher
        check(gates(_st_env(check_code=lambda: 0)) == 0, "gates: the local core and the farm code are the predicted ones")
        check(gates(_st_env(local_core=lambda: "deadbeef")) == 4 and gates(_st_env(check_code=lambda: 1)) == 4, "gates: another local core, or a farm tree that differs, stops the launch")
        # main
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2):
            rc_h = main([])
            rc_c = main(["--chain"])
        check(rc_h == 0 and rc_c == 0 and "--launch" in out2.getvalue() and "T619_debts2_prev" in out2.getvalue(), "main: no argument prints the help, --chain prints the chain plans")
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                main(["--score", "zzz"])
            check(False, "main refuses an unknown score")
        except SystemExit as e:
            check(e.code == 2, "main refuses an unknown score")
    check(prediction_lines()[0].startswith("PREDICTIONS (90)-(115), written ") and defect_lines({"rr_missing": [1, 2, 3]})[0].startswith("DEFECTS AND DOUBTS") and "are 3, not 8" in defect_lines({"rr_missing": [1, 2, 3]})[1], "prediction_lines and defect_lines carry their headers and the count found")


def _st_gaps1(check, near) -> None:
    check(len(script_md5()) == 12 and all(c in "0123456789abcdef" for c in script_md5()), "script_md5: twelve hex characters")
    with tempfile.TemporaryDirectory() as td:
        p = write_json({"b": 1, "a": "x" + chr(233)}, os.path.join(td, "w.json"))
        raw = io.open(p, encoding="utf-8", newline="").read()
        check(raw == '{\n "a": "x' + chr(92) + 'u00e9",\n "b": 1\n}', "write_json: sorted keys, indent 1, ASCII escapes of non-ASCII characters")
    check(mdp_name("f_ab_cd") == "mdp_ab_cd" and mdp_name("f_x") == "mdp_x", "mdp_name keeps everything after the first underscore")
    check(num(3.0) == "3" and num(2.5) == "2.5" and num(None) == "n/a" and pct(0.256, 2) == "25.60" and pct(0.5) == "50.0", "num and pct format as the project's helpers do")
    big = ("CAT_X", "abcd1234ef56")
    with _st_world():
        c = _st_cand(notes=["asked 16, repaired"])
        arm = d1_row(c, "arm", False, big, ref={"sub": SUB_D1A, "arm": c["par"]})
        ctl = d1_row(c, "ctl", False, big)
        check(arm["notes"] == ["asked 16, repaired"] and arm["run_id"] == "abcd1234" and arm["champion"] == "CAT_X/abcd1234" and ctl["run_id"] == "abcd1234" and arm["exposure"] == 5 and arm["parent"] == "f_aaaa0001", "d1_row: the notes survive, the run id is cut to 8 characters, the exposure proxy and the parent are kept")
        check(d1_row(dict(c, notes=None), "arm", False, big)["notes"] == [] and "scaled" not in ctl and ctl["part"] == "d1a_ctl" and arm["part"] == "d1a_arm", "d1_row: no notes -> an empty list; a parent row carries no scaled field")
        sa = d1_row(c, "arm", True, big, ref={"sub": "s19", "arm": c["par"]}, local_ref="x")
        check(sa["sub"] == SUB_D1B and sa["static"] is True and sa["stage"] == 3 and sa["kind"] == "d1b" and sa["local_ref"] == "x" and sa["ref"] == {"sub": "s19", "arm": c["par"]}, "d1_row: a static arm sits in the static sub, stage 3, with its references")
        c1 = _st_cand("AUDCAD", "f_n0000001", 5, notes=["note one"])
        c2 = _st_cand("EURCAD", "f_n0000002", 6)
        rows_, notes_, info_ = plan_d1({"drop": [c1, c2], "flat": [c1, c2]}, set(), set(), lambda s: _CHAMP, lambda c_: None, lambda sym, cfg: [])
        txt = "\n".join(notes_)
        check("note one" in txt and txt.count("both stops raised") == 2 and txt.count("note one") == 2 and txt.count("NOWHERE (own farm row)") == 2 and "exposure 5 baskets" in txt and "exposure 6 (adaptive proxy)" in txt, "plan_d1: the notes name the exposure, the notes of the candidate or 'both stops raised', and a parent served nowhere")
        check(info_["n_dropped_rest"] == 2 and info_["n_flat_rest"] == 2 and info_["by_leg_d1a"] == {"AUDCAD": 1, "EURCAD": 1} and info_["by_leg_d1b"] == {"AUDCAD": 1, "EURCAD": 1}, "plan_d1: the info counts the rest by leg")
        probs_a = lambda sym, cfg: ["bad"] if cfg.get("mult_stop_base_buy") == 8 else []                                  # noqa: E731
        probs_b = lambda sym, cfg: ["bad"] if (cfg.get("mult_stop_base_buy") == 8 and cfg.get("use_adx_gate") is False) else []         # noqa: E731
        for cands_, pr_, what in (({"drop": [c], "flat": []}, probs_a, "the adaptive arm"), ({"drop": [], "flat": [c]}, probs_b, "the static arm with use_adx_gate False")):
            try:
                plan_d1(cands_, set(), set(), lambda s: _CHAMP, _st_served, pr_)
                check(False, "plan_d1 validates %s (the raised config, not the parent's)" % what)
            except SystemExit as e:
                check("invalid for the engine" in str(e) and "bad" in str(e), "plan_d1 validates %s (the raised config, not the parent's)" % what)
        probs_c = lambda sym, cfg: ["bad"] if (cfg.get("mult_stop_base_sell") == 12 and cfg.get("use_adx_gate") is False) else []        # noqa: E731
        try:
            plan_d1c("NZDCHF", _st_cfg(), big, {"max_spread": 50}, 12, probs_c)
            check(False, "plan_d1c validates the static config with the raised sell stop")
        except SystemExit as e:
            check("sell stop 12" in str(e) or "mult_stop_base_sell" in str(e) or "invalid for the engine" in str(e), "plan_d1c validates the static config with the raised sell stop")
        rows_c, notes_c = plan_d1c("NZDCHF", _st_cfg(), big, {"max_spread": 50}, 12, lambda sym, cfg: [])
        check(all(r["run_id"] == "abcd1234" and r["champion"] == "CAT_X/abcd1234" for r in rows_c) and "9 -> 12" in notes_c[0], "plan_d1c: the run id is cut to 8 characters, the note names 9 -> 12")
        d0 = {"cycles_raw": [], "ticks": 5}
        r1 = d2_row("AUDCAD", "early", d0, "/x/y.json.gz", big)
        check(r1["arm"] == "" and r1["config_patch"] == {} and r1["swap"] == "off" and r1["deposit"] == T14.HIST_DEPOSIT and r1["run_id"] == "abcd1234" and r1["static"] is False and r1["interleaved"] is False and r1["old_cycles"] == 0 and r1["old_ticks"] == 5, "d2_row: a document without arm, patch, swap, deposit and driver gets the control defaults")
        r2 = d2_row("AUDCAD", "early", {"arm": "control", "config_patch": {"a": 1}, "swap": "off", "deposit": 5.0, "driver": "interleaved", "static": True, "ticks": 7, "seconds": 3.0}, "/x/y.json.gz", big)
        check(r2["arm"] == "" and r2["config_patch"] == {"a": 1} and r2["deposit"] == 5.0 and r2["interleaved"] is True and r2["static"] is True and r2["old_seconds"] == 3.0, "d2_row: 'control' is the empty arm, the document's patch, deposit and driver are kept")
        check(d2_row("AUDCAD", "early", {"arm": "xarm", "config_patch": {"a": 1}}, "/x/y", big)["arm"] == "xarm", "d2_row: a named arm is kept")
        check(d2_row("AUDCAD", "early", {"swap": "on"}, "/x/y", big)["swap"] == "on", "d2_row: the document's swap switch is kept (the planner refuses a document that is not swap off)")
        env, rows, _n, _i = _st_hist_rows()
        st2 = [r for r in rows if r["stage"] == 2]
        check([r["era"] for r in st2] == ["early", "early", "mid", "mid"], "build_hist: inside a stage the early era comes first")
        j = jobs_of([rows[0], st2[-1]])
        check(j[0]["est_mb"] == 14964 and j[1]["est_mb"] == 27369 and j[0]["deposit"] == T14.HIST_DEPOSIT, "jobs_of: the memory price of the window and the history deposit when the row names none")
        j2 = jobs_of([dict(rows[0], est_mb=5000, deposit=3.0)])[0]
        check(j2["est_mb"] == 5000 and j2["deposit"] == 3.0, "jobs_of: the row's own memory price and deposit win")
        rep = lint_hist(rows, env)
        check(_st_has(rep, "the registry numbers say"), "lint_hist: the counts are checked by default (complete=True)")
        lh = lambda rs, e=None, **kw: lint_hist(rs, e or env, complete=False, **kw)             # noqa: E731
        check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d1a_arm", kind="d1b")), "part, kind, sub and stage disagree"), "lint_hist: a kind that disagrees with the part is named alone")
        no_scaled = [dict((k, v) for k, v in r.items() if k != "scaled") if r["part"] == "d1a_arm" else r for r in rows]
        check(_st_has(lh(no_scaled), "differ from the mdp formula"), "lint_hist: an arm row without its scaled field is a pairing problem, not a crash")
        _RULES["new"] = False
        keeps = [p for p in lh(rows)["problems"] if "KEEPS" in p]
        _RULES["new"] = True
        _RULES["old"] = False
        chg = [p for p in lh(rows)["problems"] if "CHANGES" in p]
        _RULES["old"] = True
        check(len(keeps) == 3 and all(p.startswith("d1a_arm ") for p in keeps) and len(chg) == 6 and all(p.startswith("d1b_arm ") for p in chg), "lint_hist: the drop rule is applied to D1a rows only, the static rule to D1b rows only")
        first_a = next(r for r in rows if r["part"] == "d1a_arm")
        done_b = (set(), {(first_a["sym"], first_a["parent"])})
        done_a = ({(first_a["sym"], first_a["parent"])}, set())
        pb_ = [p for p in lh(rows, _st_env(done_picks_fn=lambda: done_b))["problems"] if "COMPLEMENT" in p]
        pa_ = [p for p in lh(rows, _st_env(done_picks_fn=lambda: done_a))["problems"] if "COMPLEMENT" in p]
        check(len(pb_) == 1 and pb_[0].startswith("d1b_arm ") and len(pa_) == 1 and pa_[0].startswith("d1a_arm "), "lint_hist: a parent already run is excluded from its own part only (A1 for D1a, A2 for D1b)")
        warns = [w for w in lh(rows, _st_env(exists=lambda p: "t485_hist" not in p))["warnings"] if "local f_ parent" in w]
        check(len(warns) == 3 and all(w.startswith("d1a_arm ") for w in warns), "lint_hist: the missing local parent is a warning of the D1a arms only")
        arm_c = lambda **chg_: _st_mut(rows, lambda r: r["part"] == "d1c_arm", **chg_)                    # noqa: E731
        check(_st_has(lh(arm_c(config_patch={D1C_PATCH_FIELD: 12, "x": 1})), "raises"), "lint_hist: the D1c arm touches nothing but the sell stop")
        rep_e = lh(arm_c(config_patch={}))
        check(_st_has(rep_e, "raises"), "lint_hist: a D1c arm with no patch is named, not a crash")
        no_field = _st_env(base_fn=lambda sym: dict((k, v) for k, v in _st_cfg().items() if k != D1C_PATCH_FIELD))
        check(not _st_has(lint_hist(_st_mut(rows, lambda r: r["part"] == "d1c_arm", config_patch={D1C_PATCH_FIELD: 1}), no_field, complete=False), "raises"), "lint_hist: a champion without the field counts as 0, so a stop of 1 is a raise")
        check(_st_has(lh(rows, _st_env(static_changes_fn=lambda base, syms: {})), "does not first change at sell knee"), "lint_hist: no static change at all is a problem, not a crash")
        for chg_, what in (({"arm": "x"}, "an arm name"), ({"config_patch": {"a": 1}}, "a patch"), ({"static": True}, "the static route"), ({"interleaved": True}, "the interleaved driver"), ({"swap": "on"}, "the swap on"), ({"era": "never"}, "a bad era")):
            check(_st_has(lh(_st_mut(rows, lambda r: r["part"] == "d2", **chg_)), "a D2 row is the champion's own card"), "lint_hist: a D2 row with %s alone is refused" % what)
        no_d2 = [r for r in rows if r["part"] != "d2"]
        check(_st_has(lint_hist(no_d2, env, complete=True), "the plan holds 0 rows of d2, the registry numbers say 13"), "lint_hist: a part with no row says 0 rows (not 1)")


def _st_diffrec(part, sym, old_opens=(), new_opens=(), expo=3, arm_trades=5, money=None, ident=None) -> dict:
    only_old = [_st_cy(1, 7, open_time=o) for o in old_opens]
    only_new = [_st_cy(1, 8, open_time=o) for o in new_opens]
    identical = (not only_old and not only_new) if ident is None else ident
    r = _st_rec(part, sym, 1, identical=identical, expo=expo)
    r["cmp"] = _st_cmp(identical, only_old=only_old, only_new=only_new)
    r["arm_trades"] = arm_trades
    if money is not None:
        r["money"] = money
    return r


def _st_gaps2(check, near) -> None:
    row = lambda era, stage: {"sym": "AUDCAD", "era": era, "stage": stage, "static": False}            # noqa: E731
    t = hist_cost([row("early", 1)] * 3, lambda sym, era, static: 100.0)
    check(len(t) == 1 and near(t[0]["wall_s"], 190.0) and near(t[0]["worker_s"], 300.0) and t[0]["fleet"] == 10 and near(t[0]["longest_s"], 100.0), "hist_cost: 3 jobs of 100 s start 45 s apart: the wall time is 2 x 45 + 100 = 190 s")
    t = hist_cost([row("early", 1)] * 100, lambda sym, era, static: 1000.0)
    check(near(t[0]["wall_s"], 10000.0), "hist_cost: 100 jobs of 1000 s on 10 workers: the worker-seconds over the fleet bind (10000 s)")
    t = hist_cost([row("early", 1)] * 2, lambda sym, era, static: 200.0)
    check(near(t[0]["wall_s"], 245.0), "hist_cost: the mean job length is added to the start ramp (45 + 200)")
    t = hist_cost([row("early", 2), row("mid", 1), row("early", 1)], lambda sym, era, static: 10.0)
    check([(c["stage"], c["era"]) for c in t] == [(1, "early"), (1, "mid"), (2, "early")], "hist_cost: groups by stage first, then the early era before the mid era")
    check(hist_cost([row("early", 1)], lambda *a: 10.0, farm_gb=1.0)[0]["fleet"] == 1, "hist_cost: a farm that cannot hold one job still gets a fleet of one")
    crows = [{"sym": "AUDCAD", "est_s": 100.0}] * 20
    ct = cap_cost(crows)
    check(len(ct) == 1 and ct[0]["stage"] == 1 and ct[0]["fleet"] == 10 and near(ct[0]["worker_s"], 2000.0) and near(ct[0]["wall_s"], 200.0) and near(ct[0]["price_mb"], 12500.0) and ct[0]["jobs"] == 20, "cap_cost: defaults (stage 1, price 12500 MB, fleet 10); 20 jobs of 100 s on 10 workers take 200 s")
    check(near(cap_cost([{"sym": "AUDCAD", "est_s": None}])[0]["worker_s"], 0.0) and near(cap_cost([{"sym": "AUDCAD"}])[0]["wall_s"], 0.0), "cap_cost: a job with no estimate counts 0 s")
    ct2 = cap_cost([{"sym": "AUDCAD", "est_s": 100.0, "stage": 3}, {"sym": "NZDUSD", "est_s": 300.0, "stage": 3}], price_fn=lambda s: 60000.0)
    check(ct2[0]["stage"] == 3 and ct2[0]["fleet"] == 2 and near(ct2[0]["wall_s"], 400.0) and near(ct2[0]["longest_s"], 300.0) and near(ct2[0]["price_mb"], 60000.0), "cap_cost: legs run one after the other (100 + 300 s), the fleet is the memory arithmetic of the dearest leg")
    hist = [{"stage": 1, "era": "early", "jobs": 3, "worker_s": 7200.0, "wall_s": 3600.0, "fleet": 10, "longest_s": 150.0, "price_mb": 14964.0},
            {"stage": 2, "era": "mid", "jobs": 2, "worker_s": 1800.0, "wall_s": 900.0, "fleet": 5, "longest_s": 300.0, "price_mb": 27369.0}]
    tab = [{"stage": 3, "jobs": 9, "worker_s": 10800.0, "wall_s": 5400.0, "fleet": 10, "longest_s": 555.0, "price_mb": 12500.0}]
    lines = cost_lines(hist, {"d3a_champ": tab})
    row1 = next(x for x in lines if x.strip().startswith("1 ") and "early" in x).split()
    total = next(x for x in lines if x.strip().startswith("total") and "early" not in x and "9" not in x.split()[1:2]).split()
    check(row1[:9] == ["1", "early", "3", "2.00", "1.00", "10", "150", "14964", "D1a"], "cost_lines: a stage row prints jobs, worker-hours, wall hours, fleet, longest, price: %s" % row1[:9])
    check(total == ["total", "5", "2.50", "1.25"], "cost_lines: the hist total is 5 jobs, 2.50 worker-hours, 1.25 wall hours: %s" % total)
    cap_rows = [x for x in lines if x.strip().startswith("3 ")]
    cap_total = [x.split() for x in lines if x.strip().startswith("total") and x.split()[1] == "9"]
    check(cap_rows and cap_rows[0].split()[:8] == ["3", "9", "3.00", "1.50", "10", "555", "12500"][:7] + [] or cap_rows[0].split()[:7] == ["3", "9", "3.00", "1.50", "10", "555", "12500"], "cost_lines: a cap-format stage row")
    check(cap_total == [["total", "9", "3.00", "1.50"]], "cost_lines: the cap-format total")
    cl = chain_hours_lines([{"wall_s": 7200.0}], {"d3a_champ": [{"wall_s": 1800.0}], "d3b": [{"stage": 1, "wall_s": 3600.0}, {"stage": 2, "wall_s": 1800.0}], "d3a_rand": [{"wall_s": 5400.0}]})[0]
    check("hist 2.00" in cl and "D3a CHAMP re-runs 0.50" in cl and "D3b CHAMP static twin 1.00" in cl and "= 4.1;" in cl and "D3a RAND re-runs 1.50 + D3b RAND static twin 0.50 + D4 local job 0.1 = 2.1" in cl, "chain_hours_lines: the stages add up (0.6 + 2.0 + 0.5 + 1.0 = 4.1; 1.5 + 0.5 + 0.1 = 2.1): %s" % cl)
    check("= 0.6;" in chain_hours_lines([], {})[0] and "= 0.1" in chain_hours_lines([], {})[0], "chain_hours_lines: empty tables leave the mini-run and the D4 job")
    # builders of the cap-format plans
    cap = _st_cap_plan()
    pr = plan_d3a(cap, "rand")
    check(all(r["bite"] == 0.0 and r["knee"] is None and r["parent_values"] == {} and r["dirs"] == [] for r in pr["rows"] if r["tier"] == "rerun"), "d3a_rows: a synthesised re-run row has bite 0.0, no knee, no parent values")
    with _st_world():
        pb = plan_d3b(cap, _FakeCP().parent_config, ["--x", STATIC_FLAG])
        sp0 = next(r for r in pb["rows"] if r["role"] == "sparent")
        check(sp0["bite"] == 0.0 and sp0["knee"] is None and sp0["static_knee"] == {}, "d3b_rows: a static parent row has bite 0.0 and no knee")
        order = [(r["stage"], r["sym"], r["parent"], r["role"]) for r in pb["rows"]]
        check(order == sorted(order, key=lambda t: (t[0], t[1], t[2], t[3] != "sparent")) and order[0][3] == "sparent" and order[1][3] == "sarm" and order[0][2] == order[1][2], "d3b_rows: the parent row comes before its arm row")
        env, cap2 = _st_cap_env(cap)
        with _st_patched(CP, lint_cap=lambda plan, e: {"problems": [], "notes": [], "n": 99}):
            pc = plan_d3a(cap, "champ")
            check(lint_d3a(pc, env, cap, "champ")["n"] == len(pc["rows"]), "lint_d3a: the row count is the plan's own")
        pbl = plan_d3b(cap, env.cp.parent_config, env.static_flags())
        rb = lint_d3b(pbl, env, cap)
        check(rb["problems"] == [] and rb["notes"] == [], "lint_d3b: a clean plan has no note")
        L = lambda p, e=env: lint_d3b(p, e, cap)                                                    # noqa: E731
        for chg, what in (({"sym": "ZZZZZZ"}, "a leg outside the pool"), ({"side": "buy"}, "the wrong side"), ({"tier": "x"}, "a bad tier"), ({"role": "x"}, "a bad role"), ({"stage": 9}, "a bad stage")):
            check(_st_has(L(dict(pbl, rows=_st_mut(pbl["rows"], lambda r: r["role"] == "sarm" and r["tier"] == "champ", **chg))), "outside the design"), "lint_d3b: %s alone is outside the design" % what)
        check(_st_has(L(dict(pbl, rows=_st_mut(pbl["rows"], lambda r: r["role"] == "sarm", pool_catalog="run_catalog/other"))), "is not the static catalog"), "lint_d3b: the pool catalog of a row must be the pool's")
        rev = L(dict(pbl, rows=_st_mut(pbl["rows"], lambda r: r["role"] == "sarm", patch={"use_adx_gate": False, "max_lot_base_buy": 1.0})))
        check(any('{"max_lot_base_buy": 1.0, "use_adx_gate": false}' in p for p in rev["problems"]), "lint_d3b: the patch is printed with sorted keys")
        with _st_patched(S1, ladder_lots=lambda cfg, side: [1.0] * 15):
            pflat = plan_d3b(cap, env.cp.parent_config, env.static_flags())
            rflat = lint_d3b(pflat, env, cap)
        check(rflat["problems"] == [] and any("cannot differ" in n for n in rflat["notes"]), "lint_d3b: an arm whose ladder equals its parent's on both sides is a note, not a problem")
        short = L(dict(pbl, rows=[r for r in pbl["rows"] if not (r["role"] == "sarm" and r["sym"] == "AUDCAD" and r["parent"] == "pool_aaaa1111")]))
        check(any("AUDCAD champ: the parent pool_aaaa1111 needs exactly one static parent row and one static arm row" in p for p in short["problems"]), "lint_d3b: the missing arm of a parent is named by leg, tier and parent")
    # pick_mini on edited plans
    with _st_world():
        env, rows, _n, _i = _st_hist_rows()
        d3b = plan_d3b(_st_cap_plan("pool_bb2b66d3"), _FakeCP().parent_config, ["--x", STATIC_FLAG])
        arms = [r for r in rows if r["part"] == "d1a_arm"]
        two = [dict(r, exposure=None) if r["sym"] == "AUDCAD" else dict(r, exposure=None, sym="USDCAD") for r in arms[:1]]
        alt = [dict(arms[0], exposure=None, sym="USDCAD", arm="mdp_zzzz9999", parent="f_zzzz9999"), dict(arms[1], exposure=1)]
        ctl_z = dict(next(r for r in rows if r["part"] == "d1a_ctl"), sym="USDCAD", arm="f_zzzz9999", parent="f_zzzz9999")
        st_z = dict(next(r for r in rows if r["part"] == "d1b_arm"), sym="USDCAD", arm="mdp_zzzz9999", parent="f_zzzz9999")
        others = [r for r in rows if r["part"] != "d1a_arm"]
        picked = pick_mini(others + alt + [ctl_z, st_z], d3b)
        check(picked[0][2]["arm"] == arms[1]["arm"], "pick_mini: an arm with no exposure counts as 0, an arm with exposure 1 is picked first")
        extra_ctl = dict(next(r for r in rows if r["part"] == "d1a_ctl"), sym="EURCAD", arm="f_other001", parent="f_other001")
        check(pick_mini(rows + [extra_ctl], d3b)[1][2]["arm"] == next(r for r in rows if r["part"] == "d1a_arm" and r["sym"] == "AUDCAD" and r["exposure"] == 84)["parent"], "pick_mini: the farm parent is the one of M1's leg and parent")
        for what, edit in (("a second farm parent", lambda rs: rs + [next(r for r in rs if r["part"] == "d1a_ctl" and r["sym"] == "AUDCAD")]), ("a second static arm", lambda rs: rs + [next(r for r in rs if r["part"] == "d1b_arm" and r["sym"] == "AUDCAD" and r["parent"] == "f_aaaa0001")]),
                           ("a second early D1c arm", lambda rs: rs + [next(r for r in rs if r["part"] == "d1c_arm" and r["era"] == "early")]), ("no early D2 row", lambda rs: [r for r in rs if not (r["part"] == "d2" and r["era"] == "early")])):
            try:
                pick_mini(edit(rows), d3b)
                check(False, "pick_mini refuses %s" % what)
            except SystemExit:
                check(True, "pick_mini refuses %s" % what)
        d2e = [r for r in rows if r["part"] == "d2" and r["era"] == "early"]
        mod = [dict(r, old_cycles=None) if r["sym"] == "USDJPY" else dict(r, old_cycles=1) for r in d2e]
        rest = [r for r in rows if not (r["part"] == "d2" and r["era"] == "early")]
        check(pick_mini(rest + mod, d3b)[4][2]["sym"] == "USDJPY", "pick_mini: a D2 row with no saved cycle count counts 0 and is the cheapest")
        d3_dup = dict(d3b, rows=d3b["rows"] + [next(r for r in d3b["rows"] if r["role"] == "sarm" and r["sym"] == "NZDUSD" and r["parent"] == "pool_bb2b66d3")])
        try:
            pick_mini(rows, d3_dup)
            check(False, "pick_mini refuses a second static arm of the pair")
        except SystemExit:
            check(True, "pick_mini refuses a second static arm of the pair")


def _st_gaps3(check, near) -> None:
    # ---- D1 segments, tables, leg or law, decision
    recs = [_st_diffrec("d1a_arm", "AUDCAD", ["2010-06-01T00:00:00"], ["2010-06-02T00:00:00"]), _st_diffrec("d1a_arm", "AUDCAD", ["2012-07-01T00:00:00"], []), _st_diffrec("d1b_arm", "EURCAD", ["2011-03-01T00:00:00"], []),
            _st_diffrec("d1b_arm", "GBPCAD"), _st_diffrec("d1b_arm", "GBPCAD")]
    L = d1_block_lines(recs)
    check(L[1] == "  differing rows 3 of 5; differing cycles 4; in the tape-start half-year of their pair: 3 (share 0.75)", "d1_block_lines: rows, cycles, the share in the tape-start half-year: %s" % L[1])
    check(L[2] == "  leave-one-leg-out, differing rows: all 3; without AUDCAD 1; without EURCAD 2; without GBPCAD 3", "d1_block_lines: leave-one-leg-out counts the differing rows of the other legs: %s" % L[2])
    check(L[3] == "  the largest blocks (pair, era, half-year): AUDCAD early 2010H1 2, AUDCAD early 2012H2 1, EURCAD early 2011H1 1", "d1_block_lines: blocks by count, then by label: %s" % L[3])
    six = [_st_diffrec("d1a_arm", "AUDCAD", ["%d-0%d-01T00:00:00" % (2010 + k // 2, 1 + 6 * (k % 2))]) for k in range(6)]
    check(d1_block_lines(six)[3].count("AUDCAD early") == 5 and "2012H2" not in d1_block_lines(six)[3], "d1_block_lines: only the five largest blocks are listed (ties by label)")
    none_ = d1_block_lines([_st_diffrec("d1a_arm", "AUDCAD", ident=False)])
    check("differing cycles 0" in none_[1] and none_[1].endswith("(share n/a)"), "d1_block_lines: a differing row with no differing cycle has no share")
    a = [_st_rec("d1a_arm", "AUDCAD", 1), _st_rec("d1a_arm", "EURCAD", 2), _st_rec("d1a_arm", "EURCAD", 3, identical=False)]
    b = [_st_rec("d1b_arm", "AUDCAD", 101), _st_rec("d1b_arm", "AUDCAD", 102, identical=False)]
    prior = {"d1a": [{"have": True, "cmp": _st_cmp()}] * 2, "d1b": [{"have": True, "cmp": _st_cmp()}, {"have": False, "cmp": None}]}
    T = d1_tables(a + b, prior)
    row1 = next(x for x in T if x.split()[:2] == ["AUDCAD", "mdp_0001"]).split()
    # the FIRST CHANGED KNEE: a row informative on it, one with no changed knee, one without a number
    kn = [dict(x, first_knees={"sell": 5}, knee_exposure=1) for x in a[:1]] + [dict(x, first_knees={}, knee_exposure=0) for x in a[1:2]] + [dict(a[2], first_knees=None, knee_exposure=None)]
    check(knee_informative_n(kn) == 1 and knee_informative_n([dict(kn[0], have=False)]) == 0, "knee_informative_n: only a row with documents and a basket on the first changed knee counts")
    check(knee_line(kn) == "first changed knee: 1 of 3 rows have a knee whose lot differs from the parent's (the others change no lot), 1 informative on it (a basket of the reference opened that knee)", "knee_line: %s" % knee_line(kn))
    ft = d1_tables(kn + b, prior)
    check(any(x.startswith("  PER LEG on the FIRST CHANGED KNEE") and "AUDCAD 1 | 1 | 1" in x for x in ft) and any(x.startswith("  first changed knee:") for x in ft), "d1_tables: the per-leg first-knee line and the totals line are printed")
    it_k = dict((i["id"], i) for i in d1_items(kn + b))
    check(any(a_.startswith("READ ALSO ON THE FIRST CHANGED KNEE") for a_ in it_k[92]["alts"]) and any(a_.startswith("READ ALSO ON THE FIRST CHANGED KNEE") for a_ in it_k[96]["alts"]), "d1_items: (92) and (96) carry the first-knee reading beside the registered one")
    _sk = static_knees
    try:
        def _boom(c0, c1):
            raise KeyError("no ladder")
        globals()["static_knees"] = _boom
        kx, ke = d1_first_knee({}, {"config_patch": {}}, None)
        check(kx is None and ke is None, "d1_first_knee: a config that builds no ladder gives (None, None), not a crash")
        globals()["static_knees"] = lambda c0, c1: {"buy": None, "sell": 2 if (c1.get("x") == 1 and c0.get("x") is None) else None}
        kx, ke = d1_first_knee({}, {"config_patch": {"x": 1}}, {"cycles_raw": [{"direction": -1, "levels": 2}, {"direction": -1, "levels": 1}, {"direction": 1, "levels": 9}]})
        k0, e0 = d1_first_knee({}, {}, {"cycles_raw": [{"direction": -1, "levels": 2}]})
        check(k0 == {} and e0 == 0, "d1_first_knee: a row without a config_patch is the parent itself: no changed knee, exposure 0")
        check(kx == {"sell": 2} and ke == 1, "d1_first_knee: the knee is a side's first changed lot; exposure counts the baskets of that side that opened it (not the buy side's deep basket): %s %s" % (kx, ke))
    finally:
        globals()["static_knees"] = _sk
    row3 = next(x for x in T if x.split()[:2] == ["EURCAD", "mdp_0003"]).split()
    check(row1 == ["AUDCAD", "mdp_0001", "10", "10", "0", "0", "0", "3", "n/a", "|", "0", "/", "0", "/", "0", "|", "money", "n/a"], "d1_tables: a row prints the cycles, the differences, the exposure, the local column and the money: %s" % row1)
    check(row3[2:8] == ["10", "10", "2", "1", "1", "3"], "d1_tables: a differing row prints 2 positions, 1 only in the reference, 1 only in the arm: %s" % row3)
    check("  PER LEG (rows | identical to the primary reference | informative | arm trades): AUDCAD 1 | 1 | 1 | 5; EURCAD 2 | 1 | 2 | 10" in T, "d1_tables: the per-leg line of D1a")
    check("  PER LEG (rows | identical to the primary reference | informative | arm trades): AUDCAD 2 | 1 | 2 | 10" in T, "d1_tables: the per-leg line of D1b")
    check(T[-1] == "MEASURED PAIRS INCLUDING THE EARLIER PICKS (plan s1n_cure): dropped parents identical 4 of 5 measured (of 9); static-flat parents identical 2 of 3 measured (of 36)", "d1_tables: the totals add the earlier picks that have documents: %s" % T[-1])
    ordered = [x.split()[1] for x in T if x.split()[:1] in (["AUDCAD"], ["EURCAD"]) and x.split()[1].startswith("mdp_")]
    check(ordered == ["mdp_0001", "mdp_0002", "mdp_0003", "mdp_0101", "mdp_0102"], "d1_tables: rows sorted by leg and arm inside each table")
    mk = lambda sym, v: _st_diffrec("d1a_arm", sym, money={"d_income": v, "d_closed": v, "d_endmark": 0.0, "floor_x": 1.0, "trades_x": 1.0})                  # noqa: E731
    ll3 = "\n".join(d1_leg_law([mk("AUDCAD", 1.0), mk("EURCAD", 2.0), mk("GBPCAD", -3.0), mk("GBPCHF", 0.0)]))
    check(ll3.startswith("LEG OR LAW (effect = the summed income difference arm minus parent per leg):") and "D1 arm minus parent, income" in ll3, "d1_leg_law: exactly three signed legs reach leg_or_law")
    ll2 = d1_leg_law([mk("AUDCAD", 3.0), mk("AUDCAD", 2.0), mk("EURCAD", -2.0), mk("GBPCAD", 0.0)])
    check(ll2 == ["LEG OR LAW: 2 of 3 legs carry a non-zero income difference (the effect vector is AUDCAD +5, EURCAD -2, GBPCAD +0): leg_or_law needs three signed legs and judges nothing here"], "d1_leg_law: effects of one leg add up, zero legs are counted apart: %s" % ll2)
    noinc = dict(mk("AUDCAD", 1.0), money={"d_income": None, "d_closed": None, "d_endmark": None, "floor_x": None, "trades_x": None})
    check("0 of 0 legs" in d1_leg_law([noinc])[0] and d1_leg_law([noinc])[0].count("empty") == 1, "d1_leg_law: a record without money has no effect and no leg")
    ex1 = [_st_rec("d1a_arm", "AUDCAD", i, expo=1) for i in range(7)] + [_st_rec("d1b_arm", "AUDCAD", 100 + i, expo=1) for i in range(34)]
    dec = "\n".join(decision_d1(ex1))
    check("uninformative identities: 0" in dec and dec.count("uninformative identities: 0") == 2, "decision_d1: one exposed basket is informative")
    dec_a = [l for l in decision_d1(ex1) if l.startswith("  D1a")][0]
    dec_b = [l for l in decision_d1(ex1) if l.startswith("  D1b")][0]
    check("9 of 9 dropped parents (2 + 7)" in dec_a and "36 of 36 static-flat parents (2 + 34)" in dec_b, "decision_d1: each part names its own measured count")
    drift_rows = [_st_rec("d1a_arm", "AUDCAD", i) for i in range(7)]
    drift_rows[0] = dict(drift_rows[0], second=None)
    drift_rows[1] = dict(drift_rows[1], second=_st_cmp(True))
    drift_rows[2] = dict(drift_rows[2], second=_st_cmp(False, only_old=[_st_cy()]))
    dd = [l for l in decision_d1(drift_rows + [_st_rec("d1b_arm", "AUDCAD", 100 + i) for i in range(34)]) if "core drift" in l]
    check(len(dd) == 1 and dd[0] == "  D1a: 1 rows are identical to the farm parent but differ from the LOCAL document: core drift of the local file, named: AUDCAD f_0002", "decision_d1: only a row identical to the farm parent and different from the local one is drift: %s" % dd)
    # ---- D1c records
    dfk = {"direction": -1}
    A = _st_cy(-1, 11, open_time="2010-06-01T00:00:00", profit=1.0)
    B = _st_cy(-1, 13, open_time="2010-07-01T00:00:00", profit=1.0)
    C = _st_cy(1, 3, open_time="2010-06-15T00:00:00", profit=1.0)
    with _st_world():
        env0, rows, _n, _i = _st_hist_rows()
        docs = {}
        norm = os.path.normpath

        def put(row, cycles):
            docs[norm(farm_doc(row))] = _st_doc(cycles, static=True)

        def put_s1e(era, cycles):
            docs[norm(T14.farm_doc_path("s1e", D1C_SYM, "noop", *T14.era_window(era)))] = _st_doc(cycles, static=True)
        rr = lambda part, era: next(r for r in rows if r["part"] == part and r["era"] == era)         # noqa: E731
        put(rr("d1c_noop", "early"), [A, B, C])
        put(rr("d1c_arm", "early"), [dict(A, profit=2.0), dict(B, profit=3.0), C])
        put_s1e("early", [A, B, C])
        put(rr("d1c_noop", "mid"), [A, B, C, dict(C, open_time="2010-08-01T00:00:00")])
        put(rr("d1c_arm", "mid"), [dict(A, profit=2.0), B, C, dict(C, open_time="2010-08-01T00:00:00")])
        put_s1e("mid", [A, dict(B, profit=9.0), C, dict(C, open_time="2010-08-01T00:00:00")])
        E = _st_env(read_doc=lambda p: docs.get(norm(p)), unit_of=lambda p, s, e, b: None)
        rc = d1c_records(E, rows)
        e, m = rc["early"], rc["mid"]
        check(e["have"] and e["n_noop"] == 3 and e["n_arm"] == 3 and m["n_noop"] == 4 and m["n_arm"] == 4, "d1c_records: each era reads the rows of its own era")
        check(e["diff_sell"] == 4 and e["diff_buy"] == 0 and e["diff_deep"] == 4 and e["exposure"] == 2 and e["deepest_sell_noop"] == 13 and e["deepest_sell_arm"] == 13 and e["first"]["levels"] == 11 and e["cmp"]["n_differ"] == 2 and e["noop_vs_s1e"]["identical"], "d1c_records: the differing sell cycles, the exposure of the noop, the deepest baskets, the earliest cycle")
        check(m["noop_vs_s1e"]["identical"] is False and m["cmp"]["n_differ"] == 1 and m["diff_sell"] == 2 and m["exposure"] == 2, "d1c_records: the S1e comparison is per era")
        S10 = _st_cy(-1, 10, open_time="2010-05-30T00:00:00", profit=1.0)
        S11 = _st_cy(-1, 11, open_time="2010-06-01T00:00:00", profit=1.0)
        BUY = _st_cy(1, 3, open_time="2010-06-15T00:00:00", profit=1.0)
        put(rr("d1c_noop", "early"), [S10, S11, BUY])
        put(rr("d1c_arm", "early"), [dict(S10, profit=2.0), S11, dict(BUY, profit=2.0)])
        e2 = d1c_records(E, rows)["early"]
        check(e2["diff_sell"] == 2 and e2["diff_buy"] == 2 and e2["diff_deep"] == 0 and e2["exposure"] == 1 and e2["first"]["levels"] == 10 and e2["first"]["direction"] == -1, "d1c_records: a sell basket of 10 levels is not deep, a buy cycle is counted apart, the earliest by open time wins")
        del docs[norm(farm_doc(rr("d1c_arm", "early")))]
        e3 = d1c_records(E, rows)["early"]
        check(e3["have"] is False and "cmp" not in e3 and e3["noop_vs_s1e"] is not None, "d1c_records: a missing arm document leaves the era without a comparison")
        put(rr("d1c_arm", "early"), [S10, S11, BUY])
        del docs[norm(farm_doc(rr("d1c_noop", "early")))]
        check(d1c_records(E, rows)["early"]["have"] is False and d1c_records(E, rows)["early"]["noop_vs_s1e"] is None, "d1c_records: a missing noop document leaves the era without a comparison and without the S1e check")
        put(rr("d1c_noop", "early"), [S10, S11, BUY])
        del docs[norm(T14.farm_doc_path("s1e", D1C_SYM, "noop", *T14.era_window("early")))]
        check(d1c_records(E, rows)["early"]["noop_vs_s1e"] is None and d1c_records(E, rows)["early"]["have"], "d1c_records: a missing S1e document only drops the parity line")
        no_arm = [r for r in rows if not (r["part"] == "d1c_arm" and r["era"] == "mid")]
        rn = d1c_records(E, no_arm)["mid"]
        check(rn == {"era": "mid", "have": False, "arm": None}, "d1c_records: an era without an arm row is an empty record")
        no_noop = [r for r in rows if not (r["part"] == "d1c_noop" and r["era"] == "mid")]
        rn2 = d1c_records(E, no_noop)["mid"]
        check(rn2["have"] is False and "cmp" not in rn2 and rn2["arm"] == rr("d1c_arm", "mid")["arm"], "d1c_records: an era without a noop row is an empty record that keeps the arm name")
    # ---- D1c items and render
    it = dict((i["id"], i) for i in d1c_items(dict((e_, _st_c_rec(e_)) for e_ in ERAS)))
    check(it[100]["value"] == "the earliest differing cycle is a sell basket of 11 or more levels in 2 of 2 eras (early: sell 11 levels 2011-02-03; mid: sell 11 levels 2011-02-03)", "d1c_items: (100) names the earliest differing cycle of each era: %s" % it[100]["value"])
    it = dict((i["id"], i) for i in d1c_items({"early": _st_c_rec("early", first_dir=1), "mid": _st_c_rec("mid", nd=0)}))
    check("early: buy 11 levels 2011-02-03; mid: no difference" in it[100]["value"], "d1c_items: a buy cycle and an era without a difference are spelled out")
    r_eq = _st_c_rec("early")
    r_eq["money"] = dict(r_eq["money"], floor_x=1.0 + EPS)
    it = dict((i["id"], i) for i in d1c_items({"early": r_eq, "mid": _st_c_rec("mid")}))
    check(it[101]["hit"] is False, "d1c_items: a floor ratio of exactly 1 + EPS is not above 1")
    r_none = _st_c_rec("early")
    r_none["money"] = dict(r_none["money"], floor_x=None)
    it = dict((i["id"], i) for i in d1c_items({"early": r_none, "mid": r_none}))
    check(it[101]["value"] == "floor of the arm over the noop's: n/a" and it[101]["hit"] is False, "d1c_items: no floor ratio at all")
    tp = _st_c_rec("early")
    tp["diff_cycles"] = [_st_cy(-1, 11, open_time="2010-06-15T00:00:00")] * 2 + [_st_cy(-1, 11, open_time="%d-%02d-01T00:00:00" % (2011 + k // 2, 1 + 6 * (k % 2))) for k in range(6)]
    txt = render_d1c({"early": tp, "mid": _st_c_rec("mid")}, d1c_items({"early": tp, "mid": _st_c_rec("mid")}), {"when": "t", "plan_sha": "abc", "md5": "m"})
    seg = next(x for x in txt.splitlines() if x.startswith("SEGMENTS"))
    check("SEGMENTS: 11 differing cycles in 7 half-year blocks of the open date" in seg and seg.endswith("the tape-start half-years carry 2 of them") and len(seg.split("the largest: ")[1].split("; ")[0].split(", ")) == 5, "render_d1c: the segments count the differing cycles, the blocks, the tape-start months and list five blocks: %s" % seg)
    rowl = next(x for x in txt.splitlines() if x.split()[:1] == ["early"] and "|" in x).split()
    check(rowl[:11] == ["early", "100", "100", "3", "3/0", "3", "3", "13->13", "S", "2011-02-03", "|"] and " ".join(rowl[11:]) == "d closed +1, d end mark +0, d income +1, floor x1.200, trades x1.000", "render_d1c: the era row prints the counts, the first cycle and the money: %s" % rowl)
    check("  mid   documents missing" in render_d1c({"early": tp, "mid": {"era": "mid", "have": False}}, d1c_items({}), {"when": "t", "plan_sha": "a", "md5": "m"}) and "  mid   documents missing" in render_d1c({"early": tp}, d1c_items({}), {"when": "t", "plan_sha": "a", "md5": "m"}), "render_d1c: an era without documents, or without a record, is named")
    check("fresh noop against the S1e noop document: 0 positions differ (identical)" in txt, "render_d1c: the parity line of the fresh noop")
    check("PENDING - 1 of 2 eras have both documents" in "\n".join(decision_d1c({"early": _st_c_rec("early"), "mid": {"have": False}})), "decision_d1c: the pending count is exact")
    # ---- D2
    rr_ = _st_d2_all()
    rr_[0] = dict(rr_[0], old_row=None, new_row=None, weak_old=None, weak_new=None)
    tx = render_d2(rr_, d2_items(rr_), {"when": "t", "plan_sha": "abc", "md5": "m"}).splitlines()
    ra = next(x for x in tx if x.split()[:2] == ["EURCAD", "mid"] and "|" in x).split()
    check(ra == ["EURCAD", "mid", "10", "10", "0", "0", "0", "|", "sell", "sell", "|", "5", "3", "5", "3", "25.0", "|", "money", "n/a"], "render_d2: a cell prints the cycles, the weak sides, the closed income by side and the money: %s" % ra)
    r0 = next(x for x in tx if x.split()[:2] == [rr_[0]["sym"], rr_[0]["era"]] and "|" in x).split()
    check(r0[7:17] == ["|", "-", "-", "|", "0", "0", "0", "0", "n/a", "|"], "render_d2: a missing side row prints '-' and zero incomes: %s" % r0)
    sub = [_st_d2_rec("EURCAD", "early"), _st_d2_rec("EURCAD", "mid", ident=False), _st_d2_rec("USDJPY", "early"), _st_d2_rec("USDJPY", "mid", have=False)]
    tx2 = render_d2(sub, d2_items(sub), {"when": "t", "plan_sha": "abc", "md5": "m"}).splitlines()
    check("  PER PAIR (cells identical of the cells present): EURCAD 1 of 2; USDJPY 1 of 1" in tx2, "render_d2: the per-pair line counts only cells with documents")
    seg2 = next(x for x in tx2 if x.startswith("SEGMENTS"))
    check(seg2 == "SEGMENTS: differing cycles by pair x era x half-year of the open date: EURCAD mid 2010H1 1, EURCAD mid 2013H1 1" and "  leave-one-pair-out, differing cells: all 1; without EURCAD 0; without USDJPY 1" in tx2, "render_d2: the differing cycles by block and leave-one-pair-out: %s" % seg2)
    blocks8 = []
    for k in range(8):
        rcd = _st_d2_rec("EURCAD", "mid", ident=False)
        rcd["cmp"] = _st_cmp(False, only_old=[_st_cy(1, 3, open_time="%d-0%d-01T00:00:00" % (2015 + k // 2, 1 + 6 * (k % 2)))], only_new=[])
        blocks8.append(rcd)
    tx3 = next(x for x in render_d2(blocks8, d2_items(blocks8), {"when": "t", "plan_sha": "a", "md5": "m"}).splitlines() if x.startswith("SEGMENTS"))
    check(len(tx3.split(": ", 1)[1].split(", ")) == 6, "render_d2: at most six blocks are listed")
    it = dict((i["id"], i) for i in d2_items(_st_d2_all()))
    check(it[104]["value"] == "the weak side moves in 0 cells (none); the edge cells GBPCHF mid / GBPCAD mid named in the prediction: GBPCHF mid sell -> sell, GBPCAD mid sell -> sell", "d2_items: the cells the prediction names are printed as named: %s" % it[104]["value"])
    it = dict((i["id"], i) for i in d2_items([_st_d2_rec("USDJPY", "early"), _st_d2_rec("USDJPY", "mid")]))
    check(it[104]["value"] == "the weak side moves in 0 cells (none); the edge cells GBPCHF mid / GBPCAD mid named in the prediction: n/a", "d2_items: no edge cell among the cells given -> n/a")
    # the edge cells BY THE DATA: the smallest margin of the weak side, not the cells a prediction named
    mk = lambda sym, era, b, s: dict(_st_d2_rec(sym, era), new_row={"inc_buy": b, "inc_sell": s}, weak_old="sell", weak_new="sell")                  # noqa: E731
    cells_m = [mk("AUDCAD", "early", 100.0, 0.0), mk("USDCAD", "mid", 3668.0, 3621.0), mk("GBPCAD", "mid", 11297.0, 12417.0), mk("GBPCHF", "mid", 16220.0, 22694.0), mk("EURCAD", "early", -50.0, 50.0)]
    check(abs(d2_margin(cells_m[1]) - 100.0 * 47.0 / 7289.0) < 1e-9 and d2_margin(cells_m[0]) == 100.0 and d2_margin(cells_m[4]) == 100.0 and d2_margin(dict(cells_m[0], new_row=None)) is None and d2_margin(mk("X", "early", 0.0, 0.0)) is None and d2_margin(dict(cells_m[0], new_row={"inc_buy": 5.0})) is None and d2_margin(dict(cells_m[0], new_row={"inc_sell": 5.0})) is None, "d2_margin: |buy - sell| over |buy| + |sell| in percent; None for no row or no income at all")
    ec = d2_edge_cells(cells_m)
    check([(s, e_) for s, e_, _m in ec] == [("USDCAD", "mid"), ("GBPCAD", "mid"), ("GBPCHF", "mid")] and ec[0][2] < ec[1][2] < ec[2][2] and len(d2_edge_cells(cells_m, 1)) == 1 and d2_edge_cells([dict(cells_m[1], prior=True)]) == [] and d2_edge_cells([dict(cells_m[1], have=False)]) == [], "d2_edge_cells: the smallest margins first, the prior re-run and a missing document are left out")
    full_m = [mk(s, e_, 100.0 + i, 90.0) for i, (s, e_) in enumerate((s, e_) for s in ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "NZDUSD", "USDCAD") for e_ in ERAS)][:13]
    full_m[3] = mk("GBPCHF", "mid", 16220.0, 22694.0)
    itm = dict((i["id"], i) for i in d2_items(full_m))
    check(any(a.startswith("THE EDGE CELLS BY THE DATA") and "percent (sell -> sell)" in a for a in itm[104]["alts"]) and any(a.startswith("the two cells the prediction names have margins") and "not the cells closest to a flip" in a for a in itm[104]["alts"]), "d2_items: (104) carries the edge cells by the data and the margins of the cells the prediction named")
    check("       THE EDGE CELLS BY THE DATA" in render_d2(full_m, d2_items(full_m), {"when": "t", "plan_sha": "abc", "md5": "m"}), "render_d2: the edge cells by the data are printed under (104)")
    only_old_ok = _st_d2_rec("EURCAD", "early")
    only_old_ok["have"] = False
    check(dict((i["id"], i) for i in d2_items(_st_d2_all()[:-1] + [only_old_ok]))[104]["hit"] is None, "d2_items: a cell without documents makes the weak-side item INCOMPLETE")
    pend = decision_d2([_st_d2_rec(s, e) for s in SD.C_LEGS for e in ERAS if (s, e) != SD.C_PARITY][:12] + [_st_d2_rec("NZDCHF", "mid", have=False)])
    check(pend == ["DECISION (D2): PENDING - 12 of 13 re-runs have their documents"], "decision_d2: the pending count is exact: %s" % pend)
    d11 = decision_d2(_st_d2_all({("EURCAD", "mid"): {"ident": False}, ("GBPCAD", "mid"): {"ident": False}}))
    check(d11[0].startswith("DECISION (D2): 11 of 13 identical; the 2 differing cells are NAMED: EURCAD mid (1 cycles only in the saved one, 1 only in the re-run), GBPCAD mid (1 cycles only in the saved one, 1 only in the re-run) -> no weak side moves"), "decision_d2: only the differing cells are named: %s" % d11[0])
    dflip = decision_d2(_st_d2_all({("NZDUSD", "mid"): {"weak_old": "buy", "weak_new": "sell"}}))
    check(dflip[-1].endswith("flips ['NZDUSD']); new documents 7 of 7 (p 1.0000, flips none)") or "flips ['NZDUSD']" in dflip[-1], "decision_d2: the flips of both readings are printed")
    all_ok = decision_d2(_st_d2_all())[-1]
    check("flips none); new documents" in all_ok and all_ok.endswith("flips none)"), "decision_d2: no flip in either reading prints 'none'")
    # ---- D2 records
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(SD, side_row=_st_side_row, window_epochs_of=lambda era: (0, 1)):
        env, rows, d3b, docs, ran = _st_mini_world(td, all_present=True)
        d2 = d2_records(env, rows)
        pri = next(x for x in d2 if x["prior"])
        check((pri["sym"], pri["era"]) == ("USDCAD", "early"), "d2_records: the earlier re-run is the cell of SD.C_PARITY")
        r0_ = next(r for r in rows if r["part"] == "d2")
        del docs[os.path.normpath(farm_doc(r0_))]
        miss = next(x for x in d2_records(env, rows) if (x["sym"], x["era"]) == (r0_["sym"], r0_["era"]) and not x["prior"])
        check(miss["have"] is False and miss["cmp"] is None, "d2_records: a missing new document makes the cell incomplete although the saved one exists")
        docs[os.path.normpath(farm_doc(r0_))] = _st_doc([_st_cy()], swap="off")
        del docs[os.path.normpath(os.path.join(ROOT, r0_["old"]))]
        miss2 = next(x for x in d2_records(env, rows) if (x["sym"], x["era"]) == (r0_["sym"], r0_["era"]) and not x["prior"])
        check(miss2["have"] is False, "d2_records: a missing saved document makes the cell incomplete although the new one exists")



@contextlib.contextmanager
def _st_modules(**mods):
    """sys.modules entries replaced for a block (fake t485_reserve, heavy_gate ...); restored on exit."""
    old = dict((k, sys.modules.get(k)) for k in mods)
    sys.modules.update(mods)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


@contextlib.contextmanager
def _st_cmd_world(**env_over):
    """The world of the command tests: plan files in a temp directory, a fake cap05 plan, the adaptive and the static fake job servers, an Env that collects its output."""
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(CP, lint_cap=lambda plan, env: {"problems": [], "notes": [], "n": len(plan["rows"])}):
        cap = _st_cap_plan("pool_bb2b66d3")
        cp = _FakeCP()
        cps = _FakeCP(flags=list(cp.flags()) + [STATIC_FLAG])
        out = []
        env = _st_env(out=out.append, cap_plan_fn=lambda: cap, cp=cp, cps=cps, **env_over)
        yield env, out, cap, cp, cps, td


def _st_gaps4(check, near) -> None:
    import types
    # ---- the wrappers of the outside world, against fake modules
    with _st_modules(t485_reserve=types.SimpleNamespace(champion_ref=lambda sym: ("CAT_" + sym, "0123456789abcdef")),
                     t514_lever_tournament=types.SimpleNamespace(champion_card_config=lambda sym: {"sym": sym}, patch_for=lambda kind, base, x: {"kind": kind, "base": base, "x": x}),
                     heavy_gate=types.SimpleNamespace(wait_until_free=lambda label, poll=60.0, max_wait_h=48.0, log=None: (label, max_wait_h, log))):
        check(real_champion_ref("AUDCAD") == ("CAT_AUDCAD", "01234567"), "real_champion_ref: the run id is cut to 8 characters")
        check(real_base_of("AUDCAD") == {"sym": "AUDCAD"} and real_noop_patch({"b": 1}) == {"kind": "noop", "base": {"b": 1}, "x": None}, "real_base_of / real_noop_patch ask the lever tournament's own functions")
        lg = object()
        check(real_heavy_wait("lbl", log=lg) == ("lbl", 48.0, lg) and real_heavy_wait("lbl", lg, 2.5) == ("lbl", 2.5, lg), "real_heavy_wait passes the label, the ceiling of the wait (48 h by default) and the log to the heavy gate")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "doc.json.gz")
        write_json({"wall": 3}, p + ".meta.json")
        check(real_meta(p) == {"wall": 3}, "real_meta reads the sidecar next to the document")
        check(real_meta(os.path.join(td, "none.json.gz")) is None, "real_meta: no sidecar -> None")
        with io.open(p + ".meta.json", "w", encoding="utf-8") as f:
            f.write("{broken")
        check(real_meta(p) is None, "real_meta: a broken sidecar -> None")
        import python_bridge.provenance as PV
        with _st_patched(PV, core_sha256=lambda: "0123456789abcdef"):
            check(real_local_core() == "01234567", "real_local_core: the first 8 characters of the core hash")
        with _st_patched(T14, tree_digest=lambda h: "0123456789abcdefghij", local_code_hashes=lambda: {"a": 1}):
            check(real_tree() == "0123456789ab", "real_tree: the first 12 characters of the tree digest")
        outf = object()
        with _st_patched(T14, run_jobs=lambda jobs, n, wait, out=None: ("ran", jobs, n, wait, out)):
            check(real_run_jobs(["j"], out=outf) == ("ran", ["j"], 1, True, outf), "real_run_jobs: one worker, wait for the result")
        with _st_paths(td), _st_patched(S1, load_unit=lambda path, sym, era, base, flag, ud: ("unit", path, sym, era, base, flag, ud)):
            check(real_unit(p, "AUDCAD", "early", {"b": 1}) is None, "real_unit: no document, no unit")
            with io.open(p, "w", encoding="utf-8") as f:
                f.write("x")
            check(real_unit(p, "AUDCAD", "early", {"b": 1}) == ("unit", p, "AUDCAD", "early", {"b": 1}, True, os.path.join(td, "units")), "real_unit: the unit cache directory of this module and the cached flag")
    with _st_patched(CP, real_flags=lambda: ["--a", "--b"]):
        check(real_static_flags() == ["--a", "--b", STATIC_FLAG], "real_static_flags: the cap05 flags and --static-mode")
    # ---- the static dispatch: a copy of the cap05 dispatch with ONE difference
    calls = {"warm": [], "profile": []}
    rm = types.SimpleNamespace(set_profile=lambda prof: calls["profile"].append(prof), flags_for=lambda kind, dep: ["--rm", kind, str(dep)])
    fw = types.SimpleNamespace(warm=lambda sym, a, b: (calls["warm"].append((sym, a, b)), (True, ["w1", "w2"]))[1])

    def fake_dispatch(name, jobs, sym, a, b, flags, catalog, **kw):
        calls["dispatch"] = (name, jobs, sym, a, b, flags, catalog, kw)
        return ({"k": 1}, {})

    k9 = types.SimpleNamespace(dispatch_retry=lambda fn, log=None, between=None: (between(), fn())[1])
    study = types.SimpleNamespace(dispatch_configs=fake_dispatch)
    with tempfile.TemporaryDirectory() as td, _st_modules(t215_realmoney=rm, farm_cache_warm=fw, t509_rank_transfer=k9, **{"python_bridge.study": study}), _st_patched(CP.SD, slot_mb=lambda sym: 4321.0):
        cat = os.path.join(td, "cat")
        logs = []
        res = real_static_dispatch("AUDCAD", "buy", cat, {"k": {"x": 1}}, log=logs.append)
        check(res == ({"k": 1}, {}) and os.path.isdir(cat) and calls["profile"] == ["robo"], "real_static_dispatch: the profile robo, the catalog directory, the result of the dispatch")
        name, jobs, sym, a, b, flags, catalog, kw = calls["dispatch"]
        check((name, jobs, sym, a, b, catalog) == ("t619_cap05s", {"k": {"x": 1}}, "AUDCAD", CP.DATE_FROM, CP.DATE_TO, cat), "real_static_dispatch: the study name, the jobs, the leg, the cap05 dates, the NEW static catalog")
        check(flags == ["--rm", "realmoney", str(CP.DEPOSIT), STATIC_FLAG], "real_static_dispatch: the realmoney flags + --static-mode: %s" % flags)
        check(kw == {"mem_per_worker_mb": 4321.0, "local_per_worker_gb": 3.0, "local_cap": 0, "job_timeout": 21600, "allow_local_fallback": False, "remote_max_workers": SLOT_CAP}, "real_static_dispatch: the slot price, no local workers, a 6 hour timeout, no local fallback, the worker cap: %s" % kw)
        check(len(calls["warm"]) == 2 and calls["warm"][0] == ("AUDCAD", CP.DATE_FROM, CP.DATE_TO) and logs == ["[warm] w1", "[warm] w2", "[warm] w1", "[warm] w2"], "real_static_dispatch: warms the tape before and between the retries and logs it: %s" % logs)
        real_static_dispatch("AUDCAD", "buy", cat, {"k": {"x": 1}}, log=logs.append)
        check(os.path.isdir(cat), "real_static_dispatch: an existing catalog directory is no error")


def _st_gaps5(check, near) -> None:
    sha_re = re.compile(r"sha256 ([0-9a-f]+)")
    # ---- cmd_plan: output caps, defaults, the written file
    with _st_cmd_world() as (env, out, cap, cp, cps, td):
        rows0, _n0, _i0 = build_hist(env)
        check(cmd_plan(env, "hist") == 0 and not os.path.exists(PLAN_HIST), "cmd_plan: write is off by default")
        out.clear()
        check(cmd_plan(env, "hist", write=True) == 0 and os.path.exists(PLAN_HIST), "cmd_plan --write writes a lint-clean plan")
        got = [m.group(1) for m in (sha_re.search(x) for x in out if "plan written" in x) if m]
        check(len(got) == 1 and len(got[0]) == 12, "cmd_plan: the written plan is named with 12 characters of its sha256: %s" % got)
        out.clear()
        many = {"problems": ["p%d" % i for i in range(35)], "notes": ["n%d" % i for i in range(15)], "warnings": [], "n": 3, "to_run": 3}
        with _st_gpatch(build_obj=lambda e, n: (rows0, ["N" * 500], {"b": 1, "a": 2}), lint_obj=lambda e, n, o, complete=True: many):
            rc = cmd_plan(env, "hist", write=True)
        pl = [x for x in out if x.startswith("  PROBLEM ")]
        nl = [x for x in out if x.startswith("  note ")]
        check(rc == 2 and len(pl) == 30 and pl[-1] == "  PROBLEM p29" and len(nl) == 12 and nl[-1] == "  note n11", "cmd_plan: at most 30 problems and 12 notes are printed, and a problem returns 2: %d %d" % (len(pl), len(nl)))
        check("[T-619d2] note: " + "N" * 400 in out and "[T-619d2] note: " + "N" * 401 not in out, "cmd_plan: a note is cut at 400 characters")
        check('[T-619d2] info: {"a": 2, "b": 1}' in out, "cmd_plan: the info is printed with sorted keys")
        check("[T-619d2] lint: 35 problems, 0 warnings, 3 of 3 jobs still to run" in out, "cmd_plan: the lint line names problems, warnings and the jobs still to run")
        out.clear()
        with _st_gpatch(build_obj=lambda e, n: (rows0, [], {"a": "x" * 2000}), lint_obj=lambda e, n, o, complete=True: {"problems": [], "notes": [], "n": 1}):
            cmd_plan(env, "hist")
        il = [x for x in out if x.startswith("[T-619d2] info: ")]
        check(len(il) == 1 and len(il[0]) == len("[T-619d2] info: ") + 1500, "cmd_plan: the info is cut at 1500 characters")
        check("[T-619d2] lint: 0 problems, 0 warnings" in out and not any("still to run" in x for x in out), "cmd_plan: no 'still to run' part when the lint has no job count")
        # ---- cmd_check_plan
        cmd_plan(env, "hist", write=True)
        out.clear()
        big = {"problems": ["p%d" % i for i in range(45)], "notes": ["n%d" % i for i in range(15)], "warnings": ["w%d" % i for i in range(15)], "n": 3, "to_run": 1}
        with _st_gpatch(lint_obj=lambda e, n, o, complete=True: dict(big)):
            rc = cmd_check_plan(env, "hist")
        pl = [x for x in out if x.startswith("  PROBLEM ")]
        wl = [x for x in out if x.startswith("  warning ")]
        nl = [x for x in out if x.startswith("  note ")]
        check(rc == 2 and len(pl) == 40 and len(wl) == 10 and wl[0] == "  warning w0" and len(nl) == 12, "cmd_check_plan: at most 40 problems, 10 warnings and 12 notes are printed: %d %d %d" % (len(pl), len(wl), len(nl)))
        head = [x for x in out if x.startswith("[T-619d2] plan ")][0]
        m = sha_re.search(head)
        check(m is not None and len(m.group(1)) == 12, "cmd_check_plan: the plan is named with 12 characters of its sha256: %s" % head)
        check(any(x.startswith("[T-619d2] lint: 45 problems, 15 warnings, 1 of 3 jobs still to run") for x in out), "cmd_check_plan: the lint line counts problems, warnings and jobs still to run")
        # ---- cost tables
        pc = plan_d3a(cap, "champ")
        hist_t, d3 = cost_tables(env, {"hist": rows0, "d3a_champ": pc})
        check(len(hist_t) >= 4 and sum(c["jobs"] for c in hist_t) == len(rows0), "cost_tables: the history table counts every row")
        check(list(d3) == ["d3a_champ"] and len(d3["d3a_champ"]) == 1 and d3["d3a_champ"][0]["stage"] == 3 and d3["d3a_champ"][0]["jobs"] == 4, "cost_tables: a D3a plan costs its stage-3 re-runs only: %s" % d3)
        check(cost_tables(env, {"hist": None})[0] == [] and cost_tables(env, {})[1] == {}, "cost_tables: a plan that is not there costs nothing")
        pd = plan_d3b(cap, cp.parent_config, cps.flags())
        d3b_t = cost_tables(env, {"d3b": pd})[1]["d3b"]
        check([c["stage"] for c in d3b_t] == [1, 2] and d3b_t[0]["jobs"] == sum(1 for r in pd["rows"] if r["stage"] == 1), "cost_tables: a D3b plan costs every stage that still has cards to run")
        # ---- cmd_cost without plan files: the plans are built in memory
        for pth in list(PLAN_D3A.values()) + [PLAN_HIST, PLAN_D3B]:
            if os.path.exists(pth):
                os.remove(pth)
        out.clear()
        check(cmd_cost(env) == 0 and sum(1 for x in out if "no plan file" in x) == 4 and any("plan hist" in x for x in out) and any("plan d3a_champ" in x for x in out), "cmd_cost: a plan with no file is built in memory and costed (4 of 4)")
        for n in PLAN_NAMES:
            cmd_plan(env, n, write=True)
        out.clear()
        check(cmd_cost(env) == 0 and not any("no plan file" in x for x in out), "cmd_cost: plans with files are read, not rebuilt")
        # ---- cmd_progress exact
        out.clear()
        cmd_progress(env)
        line_h = next(x for x in out if x.startswith("[T-619d2] hist:"))
        check(line_h == "[T-619d2] hist: stage 1 0 of 6 documents written; stage 2 0 of 4 documents written; stage 3 0 of 8 documents written; stage 4 0 of 13 documents written", "cmd_progress: zero documents written are counted as 0: %s" % line_h)
        line_b = next(x for x in out if x.startswith("[T-619d2] d3b:"))
        check(line_b == "[T-619d2] d3b: stage 1 0 of 8 cards present; stage 2 0 of 4 cards present", "cmd_progress: zero cards present are counted as 0: %s" % line_b)
        os.remove(PLAN_D3B)
        out.clear()
        cmd_progress(env)
        check(any(x.startswith("[T-619d2] no plan file") and x.endswith("plan_d3b.json") for x in out), "cmd_progress: a missing plan file is named")
        cmd_plan(env, "d3b", write=True)
        # ---- the launchers: defaults and the memory wait
        mem_calls = []
        env.farm = object()
        env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (mem_calls.append((min_gb, wait_s)) or (True, 99.0))
        seen = {}

        def fake_launcher(path, stage, era, farm=None, dry=False, hooks=None):
            seen.update(path=path, stage=stage, era=era, dry=dry)
            return 7
        out.clear()
        check(cmd_launch_hist(env, launcher=fake_launcher) == 7 and seen["dry"] is False and seen["stage"] is None and seen["era"] is None and mem_calls[-1] == (MIN_AVAIL_GB, 0.0), "cmd_launch_hist: not a dry run, no stage, no era and no waiting by default; the launcher's exit code is returned")
        check(("[T-619d2] MemAvailable 99.0 GB (at least %.0f GB needed): going on to the launcher" % MIN_AVAIL_GB) in out, "cmd_launch_hist: the memory line names the free memory and the bar")
        cmd_launch_hist(env, 1, "mid", True, 2.0, launcher=fake_launcher)
        check(mem_calls[-1] == (MIN_AVAIL_GB, 7200.0) and seen["dry"] is True and seen["stage"] == 1 and seen["era"] == "mid", "cmd_launch_hist: wait hours become seconds (2 h = 7200 s)")
        env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (False, None)
        out.clear()
        check(cmd_launch_hist(env, launcher=fake_launcher) == 3 and any("REFUSED: MemAvailable n/a GB is under the %.0f GB the launch needs" % MIN_AVAIL_GB in x for x in out), "cmd_launch_hist: a refusal names the missing reading as n/a")
        env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (mem_calls.append((min_gb, wait_s)) or (True, 99.0))
        calls = []
        with _st_patched(CP, cmd_launch_cap=lambda e, path, stage, legs, dry, wait: calls.append((path, stage, legs, dry, wait)) or 5):
            check(cmd_launch_cap(env, "d3a_champ") == 5 and calls[-1] == (PLAN_D3A["d3a_champ"], 3, None, False, 0.0), "cmd_launch_cap d3a: stage 3, all legs, not a dry run, no waiting by default")
            check(cmd_launch_cap(env, "d3a_rand", 3, ["AUDCAD"], True, 1.5) == 5 and calls[-1] == (PLAN_D3A["d3a_rand"], 3, ["AUDCAD"], True, 1.5), "cmd_launch_cap d3a: the stage, the legs, dry and the wait are passed on")
        with _st_patched(CP, cap_gates=lambda e: 0):
            out.clear()
            check(cmd_launch_cap(env, "d3b", dry=True) == 0, "cmd_launch_cap d3b --dry returns 0")
            line = next(x for x in out if x.startswith("[T-619d2] launch d3b stage 1"))
            m = sha_re.search(line)
            check(m is not None and len(m.group(1)) == 12 and "2 legs with missing cards: AUDCAD " in line and "; NZDUSD " in line and "+" in line, "cmd_launch_cap d3b: stage 1 by default, the sha256 of the plan in 12 characters, the legs with their arms: %s" % line)
            mem_calls[:] = []
            out.clear()
            check(cmd_launch_cap(env, "d3b", 1, ["AUDCAD"], False, 2.0) == 0 and mem_calls and mem_calls[0] == (MIN_AVAIL_GB, 7200.0), "cmd_launch_cap d3b: wait hours become seconds")
            check(any(x.startswith("[T-619d2] leg AUDCAD starts (") and x.endswith("with MemAvailable 99.0 GB") for x in out), "cmd_launch_cap d3b: the start line of a leg")
            check("[T-619d2] launch finished: legs still missing cards none; failed legs none" in out, "cmd_launch_cap d3b: nothing missing and nothing failed is spelled 'none'")
            out.clear()
            cmd_launch_cap(env, "d3b", 1, ["AUDCAD"], True, 0.0)
            check(any("launch d3b stage 1" in x and ": 0 legs with missing cards: none" in x for x in out), "cmd_launch_cap d3b: a leg whose cards exist is not listed ('none')")
            cps.cards.clear()
            cps.fail_dispatch = True
            cps.fail_msg = "Z" * 200
            out.clear()
            rc = cmd_launch_cap(env, "d3b", 1, ["NZDUSD"], False, 0.0)
            fl = [x for x in out if " FAILED: " in x]
            check(rc == 2 and len(fl) == 1 and fl[0].endswith(": " + "Z" * 160) and "Z" * 161 not in fl[0], "cmd_launch_cap d3b: a failure text is cut at 160 characters")
            check("[T-619d2] launch finished: legs still missing cards NZDUSD; failed legs NZDUSD" in out, "cmd_launch_cap d3b: the legs still missing and the failed legs are named")
            cps.fail_dispatch = False


def _st_jres(tag, ok=True, fail=(), cmp=None, wall=100.0, rss=9000.0, n=5, exposure=None) -> dict:
    return {"tag": tag, "kind": "hist", "sym": "AUDCAD", "era": "early", "arm": "a_" + tag, "ok": ok, "fail": list(fail), "lines": ["    line of " + tag], "cmp": cmp, "wall_s": wall, "maxrss_mb": rss, "n_cycles": n, "exposure": exposure}


def _st_gaps6(check, near) -> None:
    # ---- judge_static_card: shares, boundaries, texts
    flags = ["--interleaved", STATIC_FLAG]
    row = {"sym": "NZDUSD", "arm": "sc_x", "patch": {"use_adx_gate": False}}
    cfg = {"use_adx_gate": False}
    J = lambda card, ref_, must=True: judge_static_card("M6", row, card, {}, flags, EXPECT_CORE, "fp1", ["2022-06-01", "2026-07-01"], ref_, "the ref", must)      # noqa: E731
    one_ref = _st_card([_st_cy(1, 3)], ["--interleaved"], cfg={})
    one_new = _st_card([_st_cy(1, 4)], flags, cfg=cfg)
    j = J(one_new, one_ref)
    check(near(j["share"], 1.0) and "(100.00 percent)" in j["lines"][-3] + j["lines"][-2] + j["lines"][-1] + "".join(j["lines"]), "judge_static_card: one differing cycle of one is a share of 1.0 (100.00 percent): %s" % j.get("share"))
    many = [_st_cy(1, 3, open_time="2010-%02d-01T00:00:00" % (1 + k % 12), profit=float(k)) for k in range(100)]
    one_off = [dict(c) for c in many]
    one_off[50]["profit"] = -1.0
    jb = J(_st_card(one_off, flags, cfg=cfg), _st_card(many, ["--interleaved"], cfg={}))
    check(near(jb["share"], 0.01) and jb["ok"] and jb["cmp"]["n_differ"] == 1, "judge_static_card: exactly 1 percent of the positions is enough when a difference is required: %s %s" % (jb["share"], jb["fail"]))
    jz = J(_st_card(many, flags, cfg=cfg), _st_card(many, ["--interleaved"], cfg={}))
    check(jz["fail"] == ["the cycles are the reference's in 100.00 percent of the positions (< 99 percent): the changed route did not fire"], "judge_static_card: the identical-card message is exact: %s" % jz["fail"])
    so = _st_card([_st_cy(1, 3)], flags, cfg=cfg)
    so["payload"]["stop_out"] = {"outcome": {"stopped_out": True}}
    check("stopped out True" in J(so, None, False)["lines"][-1] and "stopped out False" in J(one_new, None, False)["lines"][-1], "judge_static_card: the stop-out flag of the card is read")
    # ---- judge_hist: the exposure is informative only above zero
    with _st_world():
        env, rows, _n, _i = _st_hist_rows()
        r = next(x for x in rows if x["part"] == "d1c_arm" and x["era"] == "early")
        patch, _a = W.effective_patch(r["config_patch"], r["arm"], True)
        arm_doc = _st_doc([_st_cy(-1, 5)], static=True, patch=patch, arm=r["arm"])
        j0 = judge_hist("M4", r, arm_doc, None, _st_doc([_st_cy(-1, 5)], static=True, patch={"max_spread": 50, "use_adx_gate": False}, arm="noop"), "ref", d1c_knee={"sell": D1C_KNEE})
        j1 = judge_hist("M4", r, arm_doc, None, _st_doc([_st_cy(-1, 5), _st_cy(-1, D1C_KNEE)], static=True, patch={"max_spread": 50, "use_adx_gate": False}, arm="noop"), "ref", d1c_knee={"sell": D1C_KNEE})
        check(j0["exposure"] == 0 and j0["informative"] is False and j1["exposure"] == 1 and j1["informative"] is True, "judge_hist: no basket at the changed knee is not informative, one is: %s %s" % (j0["exposure"], j1["exposure"]))
        check(any("REACH" in x for x in j0["lines"]) and any("the arm was exposed to the raised stop" in x for x in j1["lines"]) and judge_hist("M1", r, arm_doc, None, None, "ref", d1c_knee=None).get("exposure") is None, "judge_hist: the exposure line only for a knee")
    # ---- render_mini and plain_mini: exact summary lines
    info = {"when": "w", "plan_sha": "psha", "md5": "m5", "tree": "tr", "check_rc": 0, "why": {"M1": "why1"}, "mem": {"M1": 120.0}, "core": "CORELINE"}
    res = [_st_jres("M1", cmp=_st_cmp(True)), _st_jres("M2", cmp=_st_cmp(False, nd=2)), _st_jres("M3", cmp=_st_cmp(False, nd=1))]
    t = render_mini(res, info).splitlines()
    check("SUMMARY: 3 of 3 jobs PASS; failed: none" in t and "  jobs whose cycles differ from the reference: M2 2, M3 1" in t, "render_mini: a clean summary names no failure and only the jobs with a difference: %s" % [x for x in t if x.startswith("SUMMARY") or "differ from" in x])
    check("M1 hist  AUDCAD early  arm a_M1  -- why1: PASS" in t and "    MemAvailable at the start: 120.0 GB" in t and any("not read in this invocation" in x for x in t), "render_mini: a job line, the memory reading, and the note for a job finished earlier")
    check("  farm wall time per job (s): M1 100, M2 100, M3 100" in t and "  peak memory per job (MB): M1 9000, M2 9000, M3 9000" in t and "  CORELINE" in t, "render_mini: wall time, peak memory and the core line")
    t2 = render_mini([_st_jres("M1", cmp=_st_cmp(True))], info).splitlines()
    check("  jobs whose cycles differ from the reference: none" in t2, "render_mini: no difference at all is spelled 'none'")
    bad = [_st_jres("M1", ok=False, fail=["fa", "fb"]), _st_jres("M2", ok=False, fail=["fc"]), _st_jres("M3")]
    t3 = render_mini(bad, info).splitlines()
    check("SUMMARY: 1 of 3 jobs PASS; failed: M1 (fa), M2 (fc)" in t3 and "    FAIL: fa" in t3 and "    FAIL: fb" in t3, "render_mini: the failed jobs with their first reason, every reason below the job: %s" % [x for x in t3 if x.startswith("SUMMARY")])
    t4 = render_mini(bad, dict(info, needle_ok=False)).splitlines()
    check("SUMMARY: not a clean mini-run (see the core line); 1 of 3 jobs judged ok; failed: M1 (fa), M2 (fc)" in t4, "render_mini: an unclean mini-run says why with the default reason: %s" % [x for x in t4 if x.startswith("SUMMARY")])
    t5 = render_mini(res, dict(info, needle_ok=False, not_clean="my reason")).splitlines()
    check("SUMMARY: not a clean mini-run (my reason); 3 of 3 jobs judged ok; failed: none" in t5, "render_mini: the reason given is the one printed")
    pm = plain_mini([_st_jres("M1", cmp=_st_cmp(True)), _st_jres("M2", cmp=_st_cmp(False, nd=2)), dict(_st_jres("M4", cmp=_st_cmp(False, nd=3)), exposure=2)])
    check(pm[0].startswith("  Прогнано 3 проб на ферме по одной; проверку трубы прошли 3 из 3.") and "цикл в цикл: да; сам родитель на ферме повторил старый файл: нет." in pm[1], "plain_mini: the counts, and the answers for M1 and M2 (yes / no): %s" % pm[1][:200])
    check("отличается от статического чемпиона в 3 циклах (в старом файле было 2 циклов" in pm[2] and pm[-1].startswith("  ДОГАДКА:"), "plain_mini: the M4 line carries the differing cycles and the exposure; the last line is marked as a guess")
    pm2 = plain_mini([_st_jres("M1", ok=False, cmp=None), _st_jres("M2", cmp=_st_cmp(True))])
    check("прошли 1 из 2" in pm2[0] and "цикл в цикл: нет данных; сам родитель на ферме повторил старый файл: да." in pm2[1], "plain_mini: a job without a comparison is 'no data', not 'no'")
    pm3 = plain_mini([_st_jres("M1", cmp=_st_cmp(True))])
    check(len(pm3) == 2 and "родител" not in pm3[1], "plain_mini: the parent sentence needs both M1 and M2")
    pm4 = plain_mini([_st_jres("M2", cmp=_st_cmp(True))])
    check(len(pm4) == 2, "plain_mini: M2 alone does not print the parent sentence either")
    pm5 = plain_mini([_st_jres("M4", cmp=None)])
    check(len(pm5) == 2, "plain_mini: an M4 without a comparison prints no M4 sentence")
    # ---- parent_cfg_of and cap_ref
    env0 = _st_env(base_fn=lambda sym: _st_cfg(), fresh_of=lambda sym: {"patch": {"f_aaaa0001": {"grid_step_base_pips_buy": 22}}})
    check(parent_cfg_of(env0, {"part": "d1a_arm", "sym": "AUDCAD", "parent": "f_aaaa0001"})["grid_step_base_pips_buy"] == 22, "parent_cfg_of: a D1 row's parent config carries the parent's draw patch")
    check(parent_cfg_of(env0, {"part": "d1c_arm", "sym": "AUDCAD", "parent": "f_aaaa0001"}) == _st_cfg() and parent_cfg_of(env0, {"part": "d1c_noop", "sym": "AUDCAD"}) == _st_cfg(), "parent_cfg_of: the D1c rows run on the champion's own config")
    check(parent_cfg_of(env0, {"part": "d2", "sym": "AUDCAD", "parent": "f_aaaa0001"}) == _st_cfg() and parent_cfg_of(env0, {"part": "d1b_ctl", "sym": "AUDCAD", "parent": None}) == _st_cfg(), "parent_cfg_of: a D2 row, or a D1 row with no parent, runs on the champion's own config")
    # ---- judge_all against the mini world
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td)
        env.out = lambda m: None
        check(cmd_mini(env, wait_hours=0.0) == 0, "the mini world runs clean")
        picked = pick_mini(rows, d3b)
        res = judge_all(env, picked, d3b, EXPECT_CORE)
        check([x["tag"] for x in res] == list(MINI_TAGS) and all(x["ok"] for x in res), "judge_all: seven verdicts, all passing on the clean world: %s" % [x["fail"] for x in res if not x["ok"]])
        check(res[3].get("exposure") == 1 and any("opened the first changed knee" in x for x in res[3]["lines"]) and not any("opened the first changed knee" in x for i in (0, 1, 2, 4) for x in res[i]["lines"]), "judge_all: only the D1c job (M4) carries the line on the first changed knee")
        note = "the same-launch comparator of M1"
        check(any(note in x for x in res[1]["lines"]) and not any(note in x for i in (0, 2, 3, 4) for x in res[i]["lines"]), "judge_all: only M2 carries the note on the same-launch comparator")
        m2 = picked[1][2]
        m1 = picked[0][2]
        par_p = os.path.normpath(S1.local_ref_path(m1["sym"], "early", m1["parent"], "pool"))
        saved = docs.pop(par_p)
        check(not any(note in x for x in judge_all(env, picked, d3b, EXPECT_CORE)[1]["lines"]), "judge_all: no reference document, no note on M2")
        docs[par_p] = saved
        m2_p = os.path.normpath(farm_doc(m2))
        saved2 = docs.pop(m2_p)
        check(not any(note in x for x in judge_all(env, picked, d3b, EXPECT_CORE)[1]["lines"]), "judge_all: no farm document, no note on M2")
        docs[m2_p] = saved2
        check(any("against the adaptive re-run rr_bb2b66d3 on the current core" in x for x in res[5]["lines"]) and any("against the static parent twin (M6)" in x for x in res[6]["lines"]), "judge_all: M6 is read against the adaptive re-run, M7 against the card of M6")
        check(res[6]["cmp"]["identical"] is False and res[6]["cmp"]["n_differ"] >= 1 and res[5]["cmp"]["identical"] is False, "judge_all: M7 is compared with the card of M6, not with itself")
        wrong = judge_all(env, picked, dict(d3b, flags=["--zzz"]), EXPECT_CORE)
        check(all(any("worker flags" in f for f in wrong[i]["fail"]) for i in (5, 6)), "judge_all: the flags of the plan are the ones the cards must carry")
        noflags = judge_all(env, picked, dict((k, v) for k, v in d3b.items() if k != "flags"), EXPECT_CORE)
        check(noflags[5]["ok"] and noflags[6]["ok"], "judge_all: a plan with no flags falls back on the flags of the static environment")
        m6_row, m7_row = picked[5][2], picked[6][2]
        c6, c7 = env.cps.arm_card(m6_row["catalog"], m6_row["arm"]), env.cps.arm_card(m7_row["catalog"], m7_row["arm"])
        rr_key = (rel(CP.arm_catalog_of(os.path.join(ROOT, m6_row["pool_catalog"]))), CP.arm_key(m6_row["parent"], "rr"))
        saved_rr = env.cp.cards[rr_key]
        env.cp.cards[rr_key] = dict(saved_rr, payload=dict(saved_rr["payload"], cycles=list(c6["payload"]["cycles"])))
        same6 = judge_all(env, picked, d3b, EXPECT_CORE)
        check(not same6[5]["ok"] and any("changed route did not fire" in f for f in same6[5]["fail"]) and not any("identical to its static parent" in x for x in same6[5]["lines"]), "judge_all: M6 identical to the adaptive re-run fails, and does not get the M7 note")
        env.cp.cards[rr_key] = saved_rr
        saved7 = c7["payload"]["cycles"]
        c7["payload"]["cycles"] = list(c6["payload"]["cycles"])
        same7 = judge_all(env, picked, d3b, EXPECT_CORE)
        check(same7[6]["ok"] and any("identical to its static parent" in x for x in same7[6]["lines"]) and same7[6]["identical"] is True, "judge_all: M7 identical to M6 passes (no difference is required of it) with the UNINFORMATIVE note")
        c7["payload"]["cycles"] = saved7
        # ---- _cmd_mini_impl: lint caps, sha, the dry lines, the check-code field, the failure texts, the wait
        out = []
        env.out = out.append
        manyp = lambda tag: {"problems": ["%s%d" % (tag, i) for i in range(25)], "notes": [], "warnings": [], "n": 1}      # noqa: E731
        with _st_gpatch(lint_hist=lambda r, e, complete=True: manyp("h"), lint_d3b=lambda p, e, c: manyp("b")):
            rc = cmd_mini(env, dry=True)
        pl = [x for x in out if x.startswith("  PROBLEM ")]
        check(rc == 2 and len(pl) == 40 and pl[0] == "  PROBLEM h0" and pl[19] == "  PROBLEM h19" and pl[20] == "  PROBLEM b0" and pl[-1] == "  PROBLEM b19", "cmd_mini: at most 20 problems of each lint are printed, and a problem returns 2: %d" % len(pl))
        head = next(x for x in out if x.startswith("[T-619d2] mini-run: "))
        mm = re.search(r"plan sha256 ([0-9a-f]+)/([0-9a-f]+)$", head)
        check(mm is not None and len(mm.group(1)) == 8 and len(mm.group(2)) == 8 and "7 jobs (M1, M2, M3, M4, M5, M6, M7)" in head and "lint hist: 25 problems, d3b: 25 problems" in head, "cmd_mini: the head line names the jobs, the problem counts and the two plan shas in 8 characters each: %s" % head)
        real_pick = pick_mini
        long_patch = lambda rows_, d3b_: [(t, k, (dict(r, config_patch={"z": 1, "a": "Q" * 300}) if t == "M1" else r) if k == "hist" else dict(r, patch={"z": 1, "a": "Q" * 300}), w) for t, k, r, w in real_pick(rows_, d3b_)]      # noqa: E731
        out.clear()
        with _st_gpatch(pick_mini=long_patch):
            cmd_mini(env, dry=True)
        lines = [x for x in out if x.startswith("  M1 hist ")]
        check(len(lines) == 1 and lines[0].endswith(' patch {"a": "' + "Q" * 193) and lines[0].count("Q") == 193, "cmd_mini --dry: the patch is printed with sorted keys and cut at 200 characters")
        check(any(x.startswith("  M7 cap ") and x.endswith('"a": "' + "Q" * 193) for x in out) and "      state: DONE (document / card on disk)" in out, "cmd_mini --dry: a cap row prints its own patch; a finished job says DONE")
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td)
        env.out = lambda m: None
        waits = []
        orig = env.wait_for_memory
        env.wait_for_memory = lambda farm, min_gb, wait_s, sleep=None, clock=None, out=None: (waits.append(wait_s), orig(farm, min_gb, wait_s, sleep=sleep, clock=clock, out=out))[1]
        check(cmd_mini(env, wait_hours=2.0) == 0 and waits and waits[0] == 7200.0, "cmd_mini: wait hours become seconds for the memory gate (2 h = 7200 s)")
        rep = io.open(MINI_REPORT, encoding="utf-8").read()
        check("(check-code exit 0)" in rep and "MemAvailable at the start: 120.0 GB" in rep, "cmd_mini: the report records the check-code exit (0) and the memory readings")
        cmd_mini(env, report_only=True)
        rep2 = io.open(MINI_REPORT, encoding="utf-8").read()
        check("(check-code exit None)" in rep2 and "MemAvailable at the start: 120.0 GB" in rep2, "cmd_mini --report-only: no check-code exit, and the memory readings of the earlier invocation are read back from the state file")
        write_json(dict(load_json(PLAN_D3B), zz_note="another plan version"), PLAN_D3B)
        cmd_mini(env, report_only=True)
        rep3 = io.open(MINI_REPORT, encoding="utf-8").read()
        check("MemAvailable at the start: 120.0 GB" not in rep3 and "not read in this invocation" in rep3, "cmd_mini --report-only: the readings of ANOTHER version of the plan files are not shown")
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td):
        env, rows, d3b, docs, ran = _st_mini_world(td, fail_cap=True)
        out = []
        env.out = out.append
        env.cps.fail_msg = "Y" * 300
        rc = cmd_mini(env, wait_hours=0.0)
        fl = [x for x in out if " FAILED: " in x]
        check(rc == 1 and fl and all(x.startswith("[T-619d2] M6 FAILED: ") and x.endswith(": " + "Y" * 200) for x in fl[:1]) and not any("Y" * 201 in x for x in fl), "cmd_mini: a failed job-server leg is named with its reason cut at 200 characters, and the exit is exactly 1: %d %s" % (rc, fl[:1]))


def _st_gaps7(check, near) -> None:
    info = {"when": "t", "plan_sha": "abc", "md5": "m"}
    H = lambda recs: dict((it["id"], it) for it in d1_items(recs))                         # noqa: E731
    a, b = _st_d1_recs()
    # ---- D1 items: a missing document and a short plan make the static items INCOMPLETE
    b_miss = list(b)
    b_miss[0] = _st_rec("d1b_arm", "AUDCAD", 100, have=False)
    it = H(a + b_miss)
    check(all(it[i]["hit"] is None and it[i].get("incomplete") for i in (94, 95, 96)) and it[92]["hit"] is True, "d1_items: a static arm without its document makes (94)-(96) INCOMPLETE and leaves (92)")
    it = H(a + b[:30])
    check(all(it[i]["hit"] is None for i in (94, 95, 96)), "d1_items: fewer static rows than the plan holds is INCOMPLETE")
    a_none = list(a)
    a_none[0] = dict(a[0], ctl_vs_local=None)
    check(H(a_none + b)[91]["hit"] is None and H(a[:6] + b)[91]["hit"] is None, "d1_items: (91) needs all 7 comparisons of the farm parent with the local one")
    check(informative_n([_st_rec("d1a_arm", expo=1)]) == 1 and informative_n([_st_rec("d1a_arm", expo=0)]) == 0, "informative_n: an exposure of 1 basket is informative, 0 is not")
    # ---- the ties of the block lines are broken by the label
    recs = [_st_diffrec("d1a_arm", "AUDCAD", ["2012-07-01T00:00:00"]), _st_diffrec("d1a_arm", "AUDCAD", ["2011-01-01T00:00:00"]), _st_diffrec("d1a_arm", "AUDCAD", ["2010-01-01T00:00:00"])]
    check(d1_block_lines(recs)[3] == "  the largest blocks (pair, era, half-year): AUDCAD early 2010H1 1, AUDCAD early 2011H1 1, AUDCAD early 2012H2 1", "d1_block_lines: blocks of equal size are listed by label: %s" % d1_block_lines(recs)[3])
    tl = d1_tables([_st_diffrec("d1a_arm", "AUDCAD", arm_trades=None)], {"d1a": [], "d1b": []})
    per = next(x for x in tl if x.startswith("  PER LEG") and "AUDCAD" in x)
    check(per.endswith("AUDCAD 1 | 1 | 1 | 0"), "d1_tables: an arm with no trade count adds 0 trades: %s" % per)
    # ---- D1c: the earliest differing cycle, ties by direction
    with _st_world():
        env0, rows, _n, _i = _st_hist_rows()
        docs = {}
        norm = os.path.normpath
        rr = lambda part, era: next(r for r in rows if r["part"] == part and r["era"] == era)         # noqa: E731
        BUY = _st_cy(1, 3, open_time="2010-06-01T00:00:00", profit=1.0)
        SELL = _st_cy(-1, 11, open_time="2010-06-01T00:00:00", profit=1.0)
        for era in ERAS:
            docs[norm(farm_doc(rr("d1c_noop", era)))] = _st_doc([BUY], static=True)
            docs[norm(farm_doc(rr("d1c_arm", era)))] = _st_doc([SELL], static=True)
        E = _st_env(read_doc=lambda p: docs.get(norm(p)), unit_of=lambda p, s, e, bb: None)
        rec = d1c_records(E, rows)["early"]
        check(rec["first"]["direction"] == -1 and rec["diff_sell"] == 1 and rec["diff_buy"] == 1 and rec["diff_deep"] == 1, "d1c_records: of two differing cycles opened at the same moment the sell (-1) is the earliest: %s" % rec["first"])
        nodir = dict(SELL, direction=None, levels=None)
        docs[norm(farm_doc(rr("d1c_arm", "early")))] = _st_doc([nodir], static=True)
        rec = d1c_records(E, rows)["early"]
        check(rec["first"]["direction"] is None and rec["diff_deep"] == 0 and rec["diff_sell"] == 0, "d1c_records: a cycle without a direction sorts as 0, before a buy, and is no deep sell")
    # ---- render_d1c: the segments of the differing cycles
    recs_c = dict((e, _st_c_rec(e)) for e in ERAS)
    recs_c["early"]["diff_cycles"] = [_st_cy(-1, 11, open_time="2012-07-01T00:00:00"), _st_cy(-1, 11, open_time="2011-01-01T00:00:00"), _st_cy(-1, 11, open_time="2010-06-15T00:00:00")]
    recs_c["mid"]["diff_cycles"] = []
    seg = next(x for x in render_d1c(recs_c, d1c_items(recs_c), info).splitlines() if x.startswith("SEGMENTS"))
    check(seg == "SEGMENTS: 3 differing cycles in 3 half-year blocks of the open date; the largest: 2010H1 1, 2011H1 1, 2012H2 1; the tape-start half-years carry 1 of them", "render_d1c: ties by label, the tape-start months are matched on 7 characters: %s" % seg)
    six = [_st_cy(-1, 11, open_time="%d-%02d-01T00:00:00" % (2020 - k // 2, 1 + 6 * (k % 2))) for k in range(7)]
    recs_c["early"]["diff_cycles"] = six
    seg = next(x for x in render_d1c(recs_c, d1c_items(recs_c), info).splitlines() if x.startswith("SEGMENTS"))
    check(seg.count(" 1,") == 4 and seg.split("the largest: ")[1].split(";")[0].count(",") == 4, "render_d1c: at most five blocks are listed: %s" % seg)
    # ---- D2: the earlier re-run is read from its own document; the per-pair counts and the ties
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(SD, side_row=_st_side_row, window_epochs_of=lambda era: (0, 1)):
        env, rows, d3b, docs, ran = _st_mini_world(td, all_present=True)
        norm = os.path.normpath
        prior_p = T14.farm_doc_path(SD.SUB_C, SD.C_PARITY[0], "", *T14.era_window(SD.C_PARITY[1]))
        both = _st_doc([_st_cy(1, 3), _st_cy(-1, 4)], swap="off", arm="control")
        docs[norm(prior_p)] = both
        docs[norm(SD.swap0_path(*SD.C_PARITY))] = both
        pri = next(x for x in d2_records(env, rows) if x["prior"])
        check(pri["have"] is True and pri["cmp"]["identical"] and (pri["sym"], pri["era"]) == SD.C_PARITY, "d2_records: the earlier re-run is read from the t590h document and the saved one")
    sub = [_st_d2_rec("EURCAD", "early"), _st_d2_rec("EURCAD", "mid"), _st_d2_rec("USDJPY", "early", ident=False), _st_d2_rec("USDJPY", "mid")]
    tx = render_d2(sub, d2_items(sub), info).splitlines()
    check("  PER PAIR (cells identical of the cells present): EURCAD 2 of 2; USDJPY 1 of 2" in tx, "render_d2: the per-pair counts are per pair: %s" % [x for x in tx if x.startswith("  PER PAIR")])
    blocks8 = []
    for k in reversed(range(8)):
        rcd = _st_d2_rec("EURCAD", "mid", ident=False)
        rcd["cmp"] = _st_cmp(False, only_old=[_st_cy(1, 3, open_time="%d-0%d-01T00:00:00" % (2015 + k // 2, 1 + 6 * (k % 2)))], only_new=[])
        blocks8.append(rcd)
    seg = next(x for x in render_d2(blocks8, d2_items(blocks8), info).splitlines() if x.startswith("SEGMENTS"))
    want = "SEGMENTS: differing cycles by pair x era x half-year of the open date: " + ", ".join("EURCAD mid %s 1" % lab for lab in ("2015H1", "2015H2", "2016H1", "2016H2", "2017H1", "2017H2"))
    check(seg == want, "render_d2: the six listed blocks are the first six by label when the sizes tie: %s" % seg)
    # ---- rr_records carry the seconds and the peak memory of the re-run card
    rcs = rr_records(_st_cap_env(_st_cap_plan(), cp=_FakeCP(cards={(r["catalog"], r["arm"]): _st_card([_st_cy(1, 3)], ["--x"]) for r in _st_cap_plan()["rows"] if r["tier"] == "rerun"}))[0], plan_d3a(_st_cap_plan(), "champ"), "champ")
    check(all(x["sec"] == 450.0 and x["mem"] == 11000.0 for x in rcs) and len(rcs) == 4, "rr_records: the seconds and the peak memory of the re-run card")

    # ---- D3a items: boundaries and exact texts
    pool, rrc = _st_champ_cells(8), _st_champ_cells(8)
    I = lambda rc, rr_=(), rp=(), rrr=(): dict((i["id"], i) for i in d3a_items(rc, list(rr_), pool, rrc, list(rp), list(rrr)))                  # noqa: E731
    it = I(_st_rr_champ((0.01, 0.01) + (0.0,) * 7))
    check(it[105]["hit"] is True and it[105]["value"] == "9 of 9 new CHAMP re-runs within 1 percent of their pool card (bar 8)" and it[106]["value"] == "7 of 9 new CHAMP re-runs identical to their pool card", "d3a_items: exactly 1 percent is within the bar; the texts name the counts: %s" % it[105]["value"])
    check(it[107]["value"] == "CHAMP cells where the ARM LOSES: 8 with the pool parents, 8 with the re-run parents (bar 7..9; the registered count is 8)", "d3a_items: (107) names both lost counts and the bar")
    rc = _st_rr_champ()
    r20 = [_st_rr(CP.CAP_LEGS[i % 5], "pool_r%d" % i, 0.05 if i < 5 else 0.0, tier="rand") for i in range(25)]
    rp, rrr = _st_rand_cells([0.3] * 10), _st_rand_cells([0.1] * 8 + [-0.1] * 2)
    it = I(rc, r20, rp, rrr)
    check(it[108]["hit"] is True and it[108]["value"] == "20 of 25 RAND re-runs within 1 percent of their pool card (bar 20)", "d3a_items: exactly 20 of 25 RAND re-runs within the bar is a HIT: %s" % it[108]["value"])
    check(it[109]["hit"] is True and it[109]["value"] == "the RAND median keeps its sign in 8 of 10 leg-half cells (bar 8)", "d3a_items: exactly 8 of 10 signs kept is a HIT: %s" % it[109]["value"])
    edge = [_st_rr(CP.CAP_LEGS[i % 5], "pool_r%d" % i, 0.01 if i < 6 else 0.0, tier="rand") for i in range(25)]
    check(I(rc, edge, rp, rrr)[108]["value"].startswith("25 of 25 RAND re-runs within 1 percent"), "d3a_items: RAND re-runs at exactly 1 percent are within the bar")
    check(I(rc, r20[:20], rp, rrr)[109]["hit"] is None and I(rc, r20, _st_rand_cells([0.3] * 9), _st_rand_cells([0.1] * 9))[109]["hit"] is None, "d3a_items: (109) needs 25 RAND re-runs and 10 compared cells")
    # ---- sign_agreement: cells are matched by leg and half, invalid cells are left out
    legs = sorted(CP.CAP_LEGS)[:3]
    ra = [_st_cell(s, h, tier="rand", p_ipc=1.0, a_ipc=1.5) for s in legs for h in "ab"]
    rb = [_st_cell(s, h, tier="rand", p_ipc=1.0, a_ipc=(0.5 if s == legs[0] else 2.5)) for s in legs for h in "ab"] + [_st_cell(legs[1], "a", tier="rand", p_ipc=1.0, a_ipc=-9.0, valid=False)]
    ag, cm, rws = sign_agreement(ra, rb)
    check(cm == 6 and ag == 4 and [x[4] for x in rws] == [False, False, True, True, True, True] and [(x[0], x[1]) for x in rws][:2] == [(legs[0], "a"), (legs[0], "b")], "sign_agreement: per leg and half, an invalid cell is left out: %d of %d" % (ag, cm))
    ag2, cm2, rws2 = sign_agreement(rb, ra)
    check(cm2 == 6 and ag2 == 4 and [x[4] for x in rws2] == [False, False, True, True, True, True], "sign_agreement: the first reading is matched by leg and half too: %d of %d" % (ag2, cm2))
    # ---- decision_d3a: texts and boundaries
    pend = _st_rr_champ()
    pend[9] = _st_rr("EURCAD", "pool_x", have=False)
    check(decision_d3a(pend, pool, rrc) == ["DECISION (D3a): PENDING - 8 of 9 new CHAMP re-runs have their cards"], "decision_d3a: the pending count is exact: %s" % decision_d3a(pend, pool, rrc))
    cured = decision_d3a(_st_rr_champ((0.01,) + (0.0,) * 8), pool, rrc)
    check(cured == ["DECISION (D3a): the 9 new CHAMP re-runs are within 1 percent of their pool card -> the DEBT 'parent core drift' is CURED for the CHAMP parents and T-619.6 stands as registered (lost 8 of 10 with the re-run parents, 8 registered)"], "decision_d3a: exactly 1 percent is within the bar and the text is exact: %s" % cured)
    far = decision_d3a(_st_rr_champ((0.05,) + (0.0,) * 8), pool, _st_champ_cells(6))[0]
    check(far.startswith("DECISION (D3a): 1 CHAMP re-runs beyond 1 percent of the pool card (%s pool_0 5.00 percent) -> " % CP.CAP_LEGS[0]) and far.endswith("lost count 6 of 10 (pool parents: 8): 6 or more lost: T-479.1 STANDS"), "decision_d3a: 6 lost is '6 or more': %s" % far)
    # ---- render_d3a: the order of the table, the share column, the per-leg counts
    small = [_st_rr("AUDCAD", "pool_a", 0.0), _st_rr("AUDCAD", "pool_b", 0.05), _st_rr("AUDCAD", "pool_e", 0.0), _st_rr("EURCAD", "pool_c", 0.01), _st_rr("EURCAD", "pool_d", have=False)]
    rand_one = [_st_rr("AUDCAD", "pool_r0", 0.0, tier="rand")]
    tx = render_d3a(small, rand_one, d3a_items(small, rand_one, pool, rrc, [], []), pool, rrc, info).splitlines()
    check("  PER LEG (CHAMP re-runs within 1 percent | present): AUDCAD 2 | 3; EURCAD 1 | 1" in tx, "render_d3a: the per-leg counts: %s" % [x for x in tx if "PER LEG" in x])
    aud = [x.split()[1] for x in tx if x.startswith("  AUDCAD ") and x.split()[1] in ("champ", "rand")]
    check(aud == ["champ", "champ", "champ", "rand"], "render_d3a: of one leg the CHAMP rows come before the RAND rows: %s" % aud)
    line_b = next(x for x in tx if x.startswith("  AUDCAD ") and "pool_b" in x)
    check(" 5.00 " in line_b, "render_d3a: the share column is in percent: %s" % line_b)

    # ---- D3b items and tables
    cs, ca = _st_champ_cells(7, par_src="static"), _st_champ_cells(8)
    mk = lambda shares: dict((("%s" % c["sym"], c["parent"]), {"share": s, "n_differ": 1, "n_a": 100, "n_b": 100, "first": 1}) for c, s in zip(cs, shares))      # noqa: E731
    B = lambda bt, st=cs, ad=ca: dict((i["id"], i) for i in d3b_items(st, ad, bt))                                                            # noqa: E731
    it = B(mk([0.2] * 8 + [0.0] * 2))
    check(it[110]["hit"] is True and it[110]["value"] == "8 of 10 static arms differ from their static parent in at least 1 percent of the cycle positions (bar 8)", "d3b_items: exactly 8 of 10 is the bar of (110): %s" % it[110]["value"])
    check(B(mk([0.01] * 8 + [0.0] * 2))[110]["hit"] is True, "d3b_items: a bite of exactly 1 percent counts")
    tie = [dict(c, a_income=c["p_income"]) if k < 3 else c for k, c in enumerate(cs)]
    check(B(mk([0.2] * 10), st=tie)[112]["hit"] is False and B(mk([0.2] * 10), st=tie)[112]["value"].startswith("NAV income of the static arm below its static parent's in 7 of 10"), "d3b_items: an income equal to the parent's is not below it")
    same7 = B(mk([0.2] * 10), st=_st_champ_cells(10, par_src="static"), ad=_st_champ_cells(7))
    check(same7[113]["hit"] is True and same7[113]["value"].startswith("the static word equals the adaptive word in 7 of 10 CHAMP cells (bar 7)"), "d3b_items: exactly 7 equal words is the bar of (113)")
    check("TRANSFERS" in "\n".join(decision_d3b(_st_champ_cells(6), ca)), "decision_d3b: 6 lost transfers")
    plan = {"rows": [{"role": "sarm", "sym": c["sym"], "parent": c["parent"], "static_knee": {"buy": 3, "sell": None}, "bite": 0.5, "knee": 4} for c in cs] + [{"role": "sparent", "sym": c["sym"], "parent": c["parent"], "static_knee": {}, "bite": 0.0, "knee": None} for c in cs]}
    bt = mk([0.2] * 9 + [0.0])
    del bt[(cs[9]["sym"], cs[9]["parent"])]
    tb = table_d3b(cs, ca, bt, plan)
    # the cycles present in ONE list only: a cycle inserted early shifts every later position, the multiset share does not
    cyc = lambda i: {"direction": 1, "levels": 3, "open_time": "2022-07-%02dT00:00:00" % (1 + i), "profit": float(i)}                                   # noqa: E731
    base_c = [cyc(i) for i in range(10)]
    check(one_list_share(base_c, base_c) == 0.0 and abs(one_list_share([cyc(99)] + base_c, base_c) - 1.0 / 21) < 1e-12 and one_list_share([], []) == 0.0, "one_list_share: one inserted cycle is 1 of 21 cycles, not the shifted positions; equal lists 0; empty lists 0")
    check(CP.cycle_stats([cyc(99)] + base_c, base_c)["share"] > 0.9, "cycle_stats positions share explodes on one inserted cycle (the reason for the cleaner measure)")
    bl = {("A", "p1"): {"share": 0.5, "one_list": 0.13}, ("B", "p2"): {"share": 0.9, "one_list": 0.78}, ("C", "p3"): {"share": 0.0, "one_list": 0.0}, ("D", "p4"): {"share": 0.1}, ("E", "p5"): {"share": 0.1, "one_list": MINI_MIN_DIFF}}
    check(one_list_line(bl) == "share of cycles present in one list only (cleaner than positions): 3 of 4 arms at or above 1 percent, range 0.0 to 78.0 percent" and one_list_line({}) == "share of cycles present in one list only: n/a", "one_list_line: range and count at the bar; arms without the number are left out: %s" % one_list_line(bl))
    row0 = next(x for x in tb if x.startswith("  %-7s " % cs[0]["sym"]) and cs[0]["parent"] in x)
    row9 = next(x for x in tb if x.startswith("  %-7s " % cs[9]["sym"]) and cs[9]["parent"] in x)
    check(row0.rstrip().endswith("20.00      n/a      3/None") and row9.rstrip().endswith("n/a        n/a      3/None"), "table_d3b: the bite in percent, n/a without a bite, the static knees of the ARM row: %s | %s" % (row0[-30:], row9[-30:]))

    # ---- render_d3b: leg or law needs three legs; empty effects print '-'; per-leg observed words; the missing list
    pl = {"rows": plan["rows"], "window": ["2022-06-01", "2026-07-01"]}
    three = [c for c in cs if c["sym"] in sorted(CP.CAP_LEGS)[:3]]
    three_a = [c for c in ca if c["sym"] in sorted(CP.CAP_LEGS)[:3]]
    two = [c for c in cs if c["sym"] in sorted(CP.CAP_LEGS)[:2]]
    two_a = [c for c in ca if c["sym"] in sorted(CP.CAP_LEGS)[:2]]
    t3 = render_d3b(three, three_a, d3b_items(three, three_a, {}), {}, pl, [], info)
    t2 = render_d3b(two, two_a, d3b_items(two, two_a, {}), {}, pl, [], info)
    l3, l2 = t3.splitlines(), t2.splitlines()
    n3 = (sum(1 for x in l3 if x.startswith("cap x0.5 STATIC route")), sum(1 for x in l3 if x.startswith("cap x0.5 ADAPTIVE route")))
    n2 = (sum(1 for x in l2 if x.startswith("cap x0.5 STATIC route")), sum(1 for x in l2 if x.startswith("cap x0.5 ADAPTIVE route")))
    check(n3 == (1, 1) and n2 == (0, 0), "render_d3b: leg_or_law judges from 3 legs on (a STATIC and an ADAPTIVE row): %s, %s" % (n3, n2))
    t0 = render_d3b([], [], d3b_items([], [], {}), {}, pl, [], info).splitlines()
    check("  STATIC    -" in t0 and "  ADAPTIVE  -" in t0, "render_d3b: empty effects are printed as '-'")
    obs = [c for c in _st_champ_cells(1, par_src="static") if c["sym"] == "AUDCAD"]
    t1 = render_d3b(obs, obs, d3b_items(obs, obs, {}), {}, pl, [], info).splitlines()
    leg_line = next(x for x in t1 if x.startswith("  AUDCAD  A: P(lost)"))
    other = next(x for x in t1 if x.startswith("  EURCHF  A: P(lost)"))
    check(leg_line.endswith("observed lost | B: P(lost) 0.55, observed won") and "A: P(lost) 0.85, observed lost" in leg_line and other.endswith("observed n/a | B: P(lost) 0.55, observed n/a"), "render_d3b: the observed word of the A cell and of the B cell of a leg: %s | %s" % (leg_line, other))
    miss13 = [{"sym": "AUDCAD", "arm": "sc_%02d" % k} for k in range(13)]
    tm = next(x for x in render_d3b(cs, ca, d3b_items(cs, ca, {}), {}, pl, miss13, info).splitlines() if x.startswith("MISSING ARM CARDS"))
    check(tm.startswith("MISSING ARM CARDS (13): ") and tm.count("AUDCAD sc_") == 12 and "sc_12" not in tm, "render_d3b: at most 12 missing arms are listed: %s" % tm[:60])

    # ---- d3b_cells: the statistics of the arm against its static parent
    with _st_world(), _st_patched(CP, make_cells=lambda sym, side, tier, dirs, parent, par, arm, machine, extra: [_st_cell(sym, "b" if d == "fwd" else "a", "lost", tier=tier, parent=parent, par_src=extra["par_src"]) for d in dirs]):
        cap = _st_cap_plan()
        cp_ = _FakeCP()
        cps_ = _FakeCP(flags=list(cp_.flags()) + [STATIC_FLAG])
        env, _c = _st_cap_env(cap, cp=cp_, cps=cps_)
        pb = plan_d3b(cap, cp_.parent_config, cps_.flags())
        for r in [r for r in pb["rows"] if r["tier"] == "champ"]:
            cps_.cards[(r["catalog"], r["arm"])] = _st_card([_st_cy(1, 3), _st_cy(-1, 4)] + ([_st_cy(1, 9)] if r["role"] == "sarm" else []), cps_.flags(), cfg={"use_adx_gate": False})
        _cells, _missing, bt2 = d3b_cells(env, pb, ("champ",))
        check(len(bt2) == 4 and all(v["n_a"] == 3 and v["n_b"] == 2 and v["n_differ"] >= 1 for v in bt2.values()), "d3b_cells: the arm has 3 cycles, its static parent 2: %s" % list(bt2.values())[:1])


def _st_gaps8(check, near) -> None:
    # ---- main forwards every option to its command, with the documented defaults
    names = ("cmd_plan", "cmd_check_plan", "cmd_cost", "cmd_mini", "cmd_launch_hist", "cmd_launch_cap", "cmd_progress", "cmd_score", "cmd_d4", "cmd_chain", "cmd_design")
    fakes = dict((n, (lambda n_: (lambda *a: (n_,) + a))(n)) for n in names)
    fakes["Env"] = lambda: "ENV"
    with _st_gpatch(**fakes):
        check(main(["--plan", "hist"]) == ("cmd_plan", "ENV", "hist", False) and main(["--plan", "d3b", "--write"]) == ("cmd_plan", "ENV", "d3b", True), "main --plan [--write]")
        check(main(["--check-plan", "hist"]) == ("cmd_check_plan", "ENV", "hist") and main(["--cost"]) == ("cmd_cost", "ENV") and main(["--progress"]) == ("cmd_progress", "ENV"), "main --check-plan / --cost / --progress")
        check(main(["--mini"]) == ("cmd_mini", "ENV", False, MINI_WAIT_H, False), "main --mini: the default wait is MINI_WAIT_H, not a dry run, not report-only")
        check(main(["--mini", "--dry", "--report-only", "--wait-hours", "3"]) == ("cmd_mini", "ENV", True, 3.0, True) and main(["--mini", "--wait-hours", "0"])[3] == 0.0, "main --mini: the options and an explicit wait of 0 are passed on")
        check(main(["--launch", "hist", "--stage", "2", "--era", "mid", "--dry"]) == ("cmd_launch_hist", "ENV", 2, "mid", True, 0.0), "main --launch hist: stage, era, dry, no wait by default")
        check(main(["--launch", "hist", "--wait-hours", "1.5"]) == ("cmd_launch_hist", "ENV", None, None, False, 1.5) and main(["--launch", "hist", "--wait-hours", "0"])[-1] == 0.0, "main --launch hist: the wait given is the wait used")
        check(main(["--launch", "d3b", "--stage", "1", "--legs", "AUDCAD,,NZDUSD"]) == ("cmd_launch_cap", "ENV", "d3b", 1, ["AUDCAD", "NZDUSD"], False, 0.0), "main --launch d3b: the legs are split on commas, empty names dropped")
        check(main(["--launch", "d3a_rand", "--legs", "", "--dry", "--wait-hours", "0.5"]) == ("cmd_launch_cap", "ENV", "d3a_rand", None, None, True, 0.5), "main --launch d3a_rand: no legs is None, dry and the wait are passed on")
        check(main(["--score", "d1"]) == ("cmd_score", "ENV", "d1", None) and main(["--score", "d2", "--out", "x.txt"]) == ("cmd_score", "ENV", "d2", "x.txt"), "main --score [--out]")
        check(main(["--d4"]) == ("cmd_d4", "ENV", False, 2.0) and main(["--d4", "--local-run", "--wait-hours", "5"]) == ("cmd_d4", "ENV", True, 5.0) and main(["--d4", "--wait-hours", "0"])[-1] == 0.0, "main --d4: the default wait is 2 h, the wait given is the wait used")
        check(main(["--chain"]) == ("cmd_chain", "ENV", False) and main(["--chain", "--write"]) == ("cmd_chain", "ENV", True), "main --chain [--write]")
        check(main(["--design"]) == ("cmd_design", "ENV", DESIGN_REPORT) and main(["--design", "--out", "d.txt"]) == ("cmd_design", "ENV", "d.txt"), "main --design [--out]")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            main(["--help"])
    except SystemExit as e:
        check(e.code == 0 and __doc__.split("\n")[0][:30] in buf.getvalue(), "main --help prints the first line of the module docstring as the description")
    # ---- the chain files: the plan output is the JSON text of the plans, nothing is written by default
    plans = chain_plans()
    check(plans["main"]["job"] == "T619_debts2_prev" and plans["main"]["max_wait_h"] == 1 and plans["optional"]["job"] == "T619_debts2_chain" and plans["optional"]["max_wait_h"] == 20, "chain_plans: the job names and the longest wait of each queue")
    with tempfile.TemporaryDirectory() as td, _st_paths(td):
        out = []
        env = _st_env(out=out.append)
        check(cmd_chain(env) == 0 and not os.path.exists(CHAIN_FILES["main"]) and not os.path.exists(CHAIN_FILES["optional"]), "cmd_chain: nothing is written by default")
        txt = next(x for x in out if x.startswith("{") and '"T619_debts2_prev"' in x)
        check(txt.startswith('{\n "job": "T619_debts2_prev",\n "max_wait_h": 1,\n "then": [\n  {\n   "name": "T619 debts2 judged mini-run') and txt.index('"name"') < txt.index('"cmd"'), "cmd_chain: the plan is printed with an indent of 1 and its keys in the written order: %s" % txt[:120])
    # ---- the design text pieces, from hand-made data
    rows_d = [{"part": "d1a_arm", "sym": "AUDCAD", "parent": "f_a", "exposure": 84}, {"part": "d1a_ctl", "sym": "AUDCAD", "parent": "f_a"},
              {"part": "d1b_arm", "sym": "AUDCAD", "parent": "f_a", "exposure": 2}, {"part": "d1b_arm", "sym": "EURCAD", "parent": "f_b", "exposure": None},
              {"part": "d1b_arm", "sym": "GBPCAD", "parent": "f_c", "exposure": 3}, {"part": "d1b_arm", "sym": "USDJPY", "parent": "f_d", "exposure": 4},
              {"part": "d1b_ctl", "sym": "EURCAD", "parent": "f_b"}, {"part": "d1c_noop", "sym": "NZDCHF"}, {"part": "d1c_arm", "sym": "NZDCHF", "config_patch": {D1C_PATCH_FIELD: 12}}]
    dd = {"rows": rows_d, "d1c_base": {D1C_PATCH_FIELD: 9, "max_open_orders_base_sell": 15, "max_lot_base_sell": 10.0, "multi_lots_factor_base_sell": None},
          "d1c_noop": {"early": {"exposure": 3, "levels": [11, 13, 15]}, "mid": {"exposure": 7, "levels": [11]}}}
    L = d1_lines_design(dd)
    check(L[1] == "  rows: D1a adaptive mdp arms 1 + their farm adaptive parents 1 (early); D1b static mdp arms 4 + farm static parents 1 (only the parents whose static document is LOCAL: EURCAD, USDJPY); D1c 2 NZDCHF rows (static noop + static with mult_stop_base_sell -> 12, early and mid).", "d1_lines_design: the row counts: %s" % L[1])
    check(L[2] == "  PER LEG (D1a arms | D1b arms): AUDCAD 1 | 1; EURCAD 0 | 1; GBPCAD 0 | 1; USDJPY 0 | 1", "d1_lines_design: the arms per leg: %s" % L[2])
    check(L[3].endswith("read before the predictions): D1a AUDCAD f_a 84") and L[4] == "  D1b exposure range 0 to 4 (smallest: AUDCAD f_a, EURCAD f_b, GBPCAD f_c)", "d1_lines_design: the exposure of the D1a arms and the range of the D1b arms: %s | %s" % (L[3][-40:], L[4]))
    check("is 9 (max open orders 15, lot cap 10.00, factor 0.000)" in L[5] and "early 3 (levels [11, 13, 15]), mid 7 (levels [11])" in L[5] and "11 or more levels" in L[5], "d1_lines_design: the D1c champion fields and the noop exposure: %s" % L[5][:200])
    dd["d1c_base"]["multi_lots_factor_base_sell"] = 1.58
    check("factor 1.580)" in d1_lines_design(dd)[5], "d1_lines_design: the lot factor of the champion is printed")
    no_arm = dict(dd, rows=[r for r in rows_d if r["part"] != "d1c_arm"])
    check("-> ?," in d1_lines_design(no_arm)[1] or "-> ?" in d1_lines_design(no_arm)[1], "d1_lines_design: a plan with no D1c arm prints a question mark for the raised stop")
    d3d = {"rr_missing": [("AUDCAD", "pool_a"), ("EURCHF", "pool_b")], "rr_rand_missing": [("X", "y")] * 3,
           "d3b": {"rows": [{"role": "sarm", "tier": "champ", "sym": "AUDCAD", "parent": "pool_a", "side": "buy", "static_knee": {"buy": 3, "sell": None}, "bite": 0.5, "knee": 4},
                            {"role": "sarm", "tier": "champ", "sym": "EURCHF", "parent": "pool_b", "side": "sell", "static_knee": {"buy": None, "sell": 7}, "bite": None, "knee": None},
                            {"role": "sparent", "tier": "champ", "sym": "NZDUSD", "parent": "pool_c", "side": "sell", "static_knee": {}, "bite": 0.0, "knee": None},
                            {"role": "sarm", "tier": "rand", "sym": "GBPCHF", "parent": "pool_d", "side": "sell", "static_knee": {"buy": 1, "sell": 1}, "bite": 0.1, "knee": 2}]}}
    L = d3_lines_design(d3d)
    check(L[0] == "D3 (owner T-495): cap05 on the honest pool" and L[1] == "  D3a - the CHAMP parents without a re-run (2): AUDCAD pool_a, EURCHF pool_b" and L[2] == "  D3a (optional) - RAND parents without a re-run: 3", "d3_lines_design: the missing re-runs")
    check(len(L) == 6 and L[4] == "    AUDCAD  pool_a         buy 3* sell None    adaptive bite 0.50, knee 4" and L[5] == "    EURCHF  pool_b         buy None  sell 7*   adaptive bite 0.00, knee None", "d3_lines_design: one line per CHAMP arm, the weak side marked, no parent row, no RAND row: %s" % L[4:])
    hist_t = [{"wall_s": 7200.0}]
    d3_t = {"d3a_champ": [{"wall_s": 1800.0}], "d3b": [{"stage": 1, "wall_s": 3600.0}, {"stage": 2, "wall_s": 1800.0}], "d3a_rand": [{"wall_s": 5400.0}]}
    check(chain_hours_lines(hist_t, d3_t) == ["CHAIN WALL TIME (estimate, hours): main chain = mini-run 0.6 + hist 2.00 + D3a CHAMP re-runs 0.50 + D3b CHAMP static twin 1.00 = 4.1; optional chain = D3a RAND re-runs 1.50 + D3b RAND static twin 0.50 + D4 local job 0.1 = 2.1"], "chain_hours_lines: the exact line")
    dp = {"cost": ([{"jobs": 6, "wall_s": 7200.0}, {"jobs": 8, "wall_s": 3600.0}], {"d3a_champ": [{"wall_s": 1800.0}], "d3b": [{"stage": 1, "wall_s": 3600.0}, {"stage": 2, "wall_s": 9000.0}]}),
          "rows": [{"part": "d1a_ctl"}, {"part": "d1a_ctl"}, {"part": "d1b_ctl"}], "d1c_noop": {"early": {"exposure": 3}, "mid": {"exposure": 7}}, "rr_missing": [("a", "b")] * 9}
    pr = plain_ru(dp)
    check("и ещё 3 родителей на ферме" in pr[1] and "в старых файлах: 3 в ранней эпохе, 7 в средней" in pr[1], "plain_ru: the farm parents and the exposures of the D1c noop: %s" % pr[1][-160:])
    check("по плану их 9" in pr[3] and "План делает 9 перепрогонов и 20 статических карточек" in pr[3], "plain_ru: the count of the missing re-runs")
    check("примерно 14 заданий истории (около 3.0 часа стенных, по одному потоку за раз) и около 1.5 часа на сервере заданий" in pr[5], "plain_ru: the farm cost in jobs and hours (the second D3b stage is not counted): %s" % pr[5])
    check(len(pr) == 8 and pr[-1].startswith("  ДОГАДКА:"), "plain_ru: eight paragraphs, the last one a marked guess")


def _st_gaps9(check, near) -> None:
    import gzip
    import types
    d0e, d1e = T14.ERAS["early"]
    # ---- the sidecar and document readers on real (temporary) directories
    with tempfile.TemporaryDirectory() as td:
        sub = os.path.join(td, "pool", "s19")
        os.makedirs(sub)
        write_json({"maxrss_mb": 9000.0, "seconds": 10.0}, os.path.join(sub, "USDCAD_x_%s_%s.farm.json.gz.meta.json" % (d0e, d1e)))
        write_json({"peak_memory_mb": 9100.0}, os.path.join(sub, "USDCAD_y_%s_%s.farm.json.gz.meta.json" % (d0e, d1e)))
        got = farm_peak_table(pool_dir=os.path.join(td, "pool"))
        check(got == {("USDCAD", "early"): {"n": 2, "min": 9000.0, "med": 9100.0, "max": 9100.0, "sec_med": 10.0}}, "farm_peak_table: the sidecars of the directory given are read (maxrss_mb, else peak_memory_mb): %s" % got)
        hd = os.path.join(td, "hist", "pool")
        os.makedirs(hd)
        for name, text in (("USDCAD_f_a_%s_%s.json.gz" % (d0e, d1e), '{"peak_memory_mb": 9300.5, "x": 1}'), ("USDCAD_f_b_%s_%s.json.gz" % (d0e, d1e), '{"pad": "' + "p" * 6100 + '", "peak_memory_mb": 9900.0}')):
            with gzip.open(os.path.join(hd, name), "wt", encoding="utf-8") as f:
                f.write(text)
        gl = local_peak_table(hist_dir=os.path.join(td, "hist"))
        check(gl == {("USDCAD", "early"): {"n": 1, "min": 9300.5, "max": 9300.5}}, "local_peak_table: only the first 6000 characters of a document are read: %s" % gl)
    # ---- d4_spec: the arm is looked for among the w16 arms of the unit only
    mk = lambda arm, sym="USDCAD", era="early", kind="w16": {"arm": arm, "sym": sym, "era": era, "arm_kind": kind, "parent": "f_" + arm, "config_patch": {"g": 1}, "sub": "s19", "static": True}      # noqa: E731
    rows4 = [mk("w16_ok"), mk("w16_other_sym", sym="AUDCAD"), mk("w16_mid", era="mid"), mk("w13_kind", kind="w13")]
    diffs = {"w16_ok": 1, "w16_other_sym": 99, "w16_mid": 98, "w13_kind": 97}
    farm = {("USDCAD", "early"): {"n": 2, "min": 9630.0, "med": 9726.0, "max": 9726.0, "sec_med": 101.0}}
    env = _st_env()
    spec = d4_spec(env, farm, {}, rows4, lambda r: diffs[r["arm"]])
    check(spec["arm"] == "w16_ok" and spec["differs_from_parent"] == 1, "d4_spec: the arm must be a w16 arm of this pair and this era: %s" % spec["arm"])
    check(d4_spec(env, farm, {("USDCAD", "early"): {"n": 1, "min": 1.0, "max": 10000.0}}, rows4, lambda r: 1)["local_ok_under_bar"] is False and d4_spec(env, farm, {("USDCAD", "early"): {"n": 1, "min": 1.0, "max": 9999.9}}, rows4, lambda r: 1)["local_ok_under_bar"] is True, "d4_spec: a local peak of exactly the bar is not under it")
    # ---- d4_lines: exact statements
    loc = {("USDCAD", "early"): {"n": 2, "min": 9254.0, "max": 9532.0}}
    spec = d4_spec(env, farm, loc, rows4, lambda r: 5)
    L = d4_lines(spec, farm, loc, free_gb=40.0, gate_state="free")
    check("    USDCAD  farm n 2, min 9630, med 9726, max 9726, median 101 s | local n 2, min 9254, max 9532" in L and "    AUDCAD  farm n/a | local n/a" in L, "d4_lines: the unit table of the proven pairs: %s" % [x for x in L if "USDCAD " in x][:1])
    mid_none = next(x for x in L if x.startswith("  Mid era:"))
    check(mid_none == "  Mid era: the smallest farm peak of a proven pair is n/a 0 MB; proven pairs with a mid-era peak under 10000 MB: none (so the mid era cannot be proven locally).", "d4_lines: no mid-era peak at all: %s" % mid_none)
    farm_mid = {**farm, ("USDCAD", "mid"): {"n": 1, "min": 10000.0, "med": 10000.0, "max": 10000.0, "sec_med": 1.0}}
    mid_edge = next(x for x in d4_lines(spec, farm_mid, loc) if x.startswith("  Mid era:"))
    check(mid_edge == "  Mid era: the smallest farm peak of a proven pair is USDCAD 10000 MB; proven pairs with a mid-era peak under 10000 MB: none (so the mid era cannot be proven locally).", "d4_lines: a mid-era peak of exactly the bar does not fit: %s" % mid_edge)
    farm_fit = {**farm_mid, ("AUDCAD", "mid"): {"n": 1, "min": 9000.0, "med": 9000.0, "max": 9000.0, "sec_med": 1.0}}
    mid_fit = next(x for x in d4_lines(spec, farm_fit, loc) if x.startswith("  Mid era:"))
    check(mid_fit == "  Mid era: the smallest farm peak of a proven pair is AUDCAD 9000 MB; proven pairs with a mid-era peak under 10000 MB: AUDCAD (so the mid era can be tried locally for those pairs).", "d4_lines: the pair with a mid-era peak under the bar is named: %s" % mid_fit)
    unit = next(x for x in L if x.startswith("  THE UNIT:"))
    check(unit == "  THE UNIT: USDCAD early (%s..%s), the smallest proven pair-era unit: farm max 9726 MB, local max 9532 MB against the bar of 10000 MB (UNDER the bar)." % (d0e, d1e), "d4_lines: the unit line: %s" % unit)
    nolocal = d4_spec(env, farm, {}, rows4, lambda r: 5)
    unit2 = next(x for x in d4_lines(nolocal, farm, {}) if x.startswith("  THE UNIT:"))
    check("local max n/a MB against the bar of 10000 MB (NOT under the bar: do not run it locally)." in unit2, "d4_lines: no local peak recorded: %s" % unit2)
    gate = next(x for x in L if x.startswith("  THE GATE:"))
    gate0 = next(x for x in d4_lines(spec, farm, loc) if x.startswith("  THE GATE:"))
    check("one heavy driver at a time; free), MemAvailable of the local machine at least 25 GB at the start (now 40.0 GB)" in gate and "one heavy driver at a time; state not read), MemAvailable of the local machine at least 25 GB at the start (not read)" in gate0, "d4_lines: the gate state and the free memory, or 'not read': %s" % gate0[:200])
    # ---- d4_local_run: the wait, the memory reading, the call of the local twin, the exits
    with tempfile.TemporaryDirectory() as td, _st_paths(td):
        local_doc = _st_doc([_st_cy(1, 3)], peak_memory_mb=9400.0)
        farm_doc_ = _st_doc([_st_cy(1, 3)])
        cmpd = {"identical": True, "sections": {"cycles_raw": {"equal": True}}, "n_cycles": (3, 4), "first_cycle": None}
        run = lambda: os.path.join(td, "local.json.gz")                                            # noqa: E731
        waits = []
        out = []
        E = lambda **kw: _st_env(out=out.append, heavy_wait=lambda label, log=None, max_wait_h=48.0: (waits.append(max_wait_h), True)[1], read_doc=lambda p: local_doc if p.endswith("local.json.gz") else farm_doc_, **kw)            # noqa: E731
        sp = dict(spec, local_ok_under_bar=True)
        check(d4_local_run(E(), sp, 3.5, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: cmpd) == 0 and waits == [3.5], "d4_local_run: the --wait-hours reaches the heavy gate: %s" % waits)
        check(any("(cycles 3 / 4)" in x and "local peak 9400 MB (under the bar of 10000 MB)" in x for x in out), "d4_local_run: the result line names both cycle counts and the peak: %s" % out[-1:])
        d4_local_run(E(), sp, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: cmpd)
        check(waits[-1] == 2.0, "d4_local_run: the default wait is 2 hours")
        check(d4_local_run(E(), sp, free_gb_fn=lambda: 25.0, run_fn=run, compare_fn=lambda a, b: cmpd) == 0 and d4_local_run(E(), sp, free_gb_fn=lambda: 24.9, run_fn=run, compare_fn=lambda a, b: cmpd) == 3, "d4_local_run: exactly 25 GB free is enough, 24.9 is not")
        gb = 1073741824
        with _st_modules(psutil=types.SimpleNamespace(virtual_memory=lambda: types.SimpleNamespace(available=10 * gb))):
            check(d4_local_run(E(), sp, run_fn=run, compare_fn=lambda a, b: cmpd) == 3, "d4_local_run: the available memory is read in GB (10 GB of memory is a refusal)")
        with _st_modules(psutil=types.SimpleNamespace(virtual_memory=lambda: types.SimpleNamespace(available=40 * gb))):
            check(d4_local_run(E(), sp, run_fn=run, compare_fn=lambda a, b: cmpd) == 0, "d4_local_run: 40 GB of available memory goes on")
        seen = {}

        def fake_run(sym, d0, d1, **kw):
            seen.update(args=(sym, d0, d1), kw=kw)
            return run()
        with _st_modules(t485_reserve=types.SimpleNamespace(run_history=fake_run)):
            check(d4_local_run(E(), sp, free_gb_fn=lambda: 40.0, compare_fn=lambda a, b: cmpd) == 0, "d4_local_run runs the local twin when no run function is given")
        check(seen["args"] == ("USDCAD", d0e, d1e) and seen["kw"]["config_patch"] == sp["config_patch"] and seen["kw"]["arm"] == sp["arm"] and seen["kw"]["sub"] == D4_SUB and seen["kw"]["static"] is True and seen["kw"]["interleaved"] is False, "d4_local_run: the local twin is the static, per-side job of the unit under the sub of its own: %s" % seen)
        E2 = lambda ld, fd: _st_env(out=out.append, heavy_wait=lambda label, log=None, max_wait_h=48.0: True, read_doc=lambda p: ld if p.endswith("local.json.gz") else fd)            # noqa: E731
        check(d4_local_run(E2(local_doc, None), sp, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: cmpd) == 2 and d4_local_run(E2(None, farm_doc_), sp, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: cmpd) == 2, "d4_local_run: either document missing is exit 2")

        def under(peak):
            d4_local_run(E2(_st_doc([_st_cy(1, 3)], peak_memory_mb=peak), farm_doc_), sp, free_gb_fn=lambda: 40.0, run_fn=run, compare_fn=lambda a, b: cmpd)
            return load_json(D4_SPEC)["result"]["under_bar"]
        check(under(9999.9) is True and under(10000.0) is False and under(None) is False, "d4_local_run: a local peak is under the bar only when it is recorded and below it")
        # ---- real_d4_spec on fake documents
        s19 = [mk("w16_a"), mk("w16_b"), mk("w16_c")]
        c1, c2 = _st_cy(1, 3, open_time="2010-06-01T00:00:00"), _st_cy(-1, 4, open_time="2010-06-02T00:00:00")
        pdocs = {"/f/w16_b": _st_doc([c1]), "/f/w16_c": _st_doc([c1, c2]), "/p/f_w16_c": _st_doc([c1])}
        e5 = _st_env(read_doc=lambda p: pdocs.get(p), exists=lambda p: p != "/p/none")
        want = SD.compare_cycles([c1], [c1, c2])["n_differ"]
        with _st_patched(S1, load_plan=lambda path: s19 if path.endswith("plan_s19.json") else None, farm_path=lambda r: "/f/" + r["arm"]), _st_patched(SS, parent_candidates=lambda sym, era, parent: [("/p/none", "x"), ("/p/" + parent, "y")]), \
                _st_gpatch(farm_peak_table=lambda: farm, local_peak_table=lambda: loc):
            sp5, fm5, lc5 = real_d4_spec(e5)
        check(sp5["arm"] == "w16_c" and sp5["differs_from_parent"] == want and want >= 1 and fm5 is farm and lc5 is loc, "real_d4_spec: an arm without its document or without its parent document is no candidate (the arm picked: %s)" % sp5["arm"])
        # ---- cmd_d4 defaults
        with _st_gpatch(real_d4_spec=lambda e: (spec, farm, loc), d4_local_run=lambda e, s_, w: ("run", w)):
            check(cmd_d4(E()) == 0 and cmd_d4(E(), True) == ("run", 2.0) and cmd_d4(E(), True, 7.0) == ("run", 7.0), "cmd_d4: no local run by default, the default wait is 2 h, the wait given is passed on")
    # ---- merged_cap_rows
    with _st_cmd_world() as (env, out, cap, cp, cps, td):
        for n in PLAN_NAMES:
            cmd_plan(env, n, write=True)
        champ_p, rand_p = load_json(PLAN_D3A["d3a_champ"]), load_json(PLAN_D3A["d3a_rand"])
        champ_rr = [r for r in champ_p["rows"] if r["tier"] == "rerun"]
        write_json(dict(rand_p, rows=rand_p["rows"] + champ_rr), PLAN_D3A["d3a_rand"])
        rand_rr = [r for r in rand_p["rows"] if r["tier"] == "rerun"]
        merged = merged_cap_rows(env)
        rr = [r for r in merged["rows"] if r["tier"] == "rerun"]
        keys = [(r["catalog"], r["arm"]) for r in rr]
        non = [r for r in merged["rows"] if r["tier"] != "rerun"]
        check(len(keys) == len(set(keys)) == len(set((r["catalog"], r["arm"]) for r in champ_rr + rand_rr)) and len(non) == sum(1 for r in cap["rows"] if r["tier"] != "rerun") and merged["name"] == cap["name"], "merged_cap_rows: the cap rows without their own re-run rows plus the re-run rows of both plans, each once")
        os.remove(PLAN_D3A["d3a_rand"])
        m2 = merged_cap_rows(env)
        check(sorted(r["arm"] for r in m2["rows"] if r["tier"] == "rerun") == sorted(r["arm"] for r in champ_rr) and len(m2["rows"]) == len(non) + len(champ_rr), "merged_cap_rows: a plan file that is not there adds nothing")
        # ---- score_text: which reading of the cells each scorer asks for
        calls = []
        cells_fn = lambda e, plan, use_rerun, tiers=("champ",), machine=None: (calls.append((use_rerun, tuple(tiers))), _st_champ_cells(8))[1]      # noqa: E731
        cap_rendered = []
        write_json(rand_p, PLAN_D3A["d3a_rand"])
        with _st_gpatch(cells_of_plan=cells_fn, rr_records=lambda e, plan, tier: [_st_rr(have=(tier == "champ"), tier=tier)], d3a_items=lambda *a: [], render_d3a=lambda *a: cap_rendered.append(a[-1]) or "RENDERED"):
            check(score_text(env, "d3a") == "RENDERED" and calls == [(False, ("champ",)), (True, ("champ",))], "score_text d3a: with no RAND re-run card only the CHAMP readings are asked for (pool, then re-run): %s" % calls)
            calls.clear()
        with _st_gpatch(cells_of_plan=cells_fn, rr_records=lambda e, plan, tier: [_st_rr(tier=tier)], d3a_items=lambda *a: [], render_d3a=lambda *a: cap_rendered.append(a[-1]) or "RENDERED"):
            score_text(env, "d3a")
        check(calls == [(False, ("champ",)), (True, ("champ",)), (False, ("rand",)), (True, ("rand",))] and len(cap_rendered[-1]["plan_sha"]) == 12, "score_text d3a: with RAND re-run cards the RAND readings follow (pool, then re-run), the plan sha is 12 characters: %s" % calls)
        calls.clear()
        shown = []
        with _st_gpatch(cells_of_plan=cells_fn, d3b_cells=lambda e, plan, tiers=("champ",), machine=None: ([], [], {}), render_d3b=lambda *a: shown.append(a[-1]) or "R3B"):
            check(score_text(env, "d3b") == "R3B" and calls == [(True, ("champ",))] and len(shown[-1]["plan_sha"]) == 12, "score_text d3b: the adaptive cells are read with the re-run parents, the plan sha is 12 characters: %s" % calls)
        shown.clear()
        with _st_gpatch(d1_records=lambda e, r: [], prior_records=lambda e: {"d1a": [], "d1b": []}, d1c_records=lambda e, r: {}, render_d1=lambda recs, items, prior, info: shown.append(info) or "R1", render_d1c=lambda *a: "R1C", d2_records=lambda e, r: [], render_d2=lambda recs, items, info: shown.append(info) or "R2"):
            check(score_text(env, "d1") == "R1\nR1C" and score_text(env, "d2") == "R2" and all(len(i["plan_sha"]) == 12 and len(i["md5"]) == 12 for i in shown), "score_text d1 / d2: the plan sha is 12 characters, the script md5 12")

    # ---- design_data reads the S1e noop documents and the CHAMP re-run cards
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(SD, side_row=_st_side_row, window_epochs_of=lambda era: (0, 1)):
        env, rows, d3b, docs, ran = _st_mini_world(td, all_present=True)
        cap = _st_cap_plan("pool_bb2b66d3")
        for n, tier in (("d3a_champ", "champ"), ("d3a_rand", "rand")):
            write_json(plan_d3a(cap, tier), PLAN_D3A[n])
        env.cap_plan_fn = lambda: cap
        norm = os.path.normpath
        for era in ERAS:
            docs[norm(T14.farm_doc_path("s1e", D1C_SYM, "noop", *T14.era_window(era)))] = _st_doc([_st_cy(-1, 12), _st_cy(1, 13), _st_cy(-1, 5), _st_cy(-1, 15)], static=True)
        spec9 = d4_spec(env, farm, loc, rows4, lambda r: 5)
        with _st_gpatch(real_d4_spec=lambda e: (spec9, farm, loc)):
            d = design_data(env)
        check(d["d1c_noop"]["early"] == {"exposure": 2, "deepest_sell": 15, "n": 4, "levels": [12, 15]}, "design_data: exposure, deepest sell, cycle count and the deep sell levels of the S1e noop: %s" % d["d1c_noop"]["early"])
        check(d["d1c_base"] == {D1C_PATCH_FIELD: 9, "max_open_orders_base_sell": 15, "max_lot_base_sell": 10.0, "multi_lots_factor_base_sell": None} and ("NZDUSD", "pool_bb2b66d3") not in d["rr_missing"], "design_data: the champion's fields of the D1c ladder; the existing re-run is not missing")
        L = design_lines(d)
        check(any(x.startswith("  M5  ") and "(control)" in x for x in L) and not any(x.startswith("  M1  ") and "(control)" in x for x in L), "design_lines: the control arm of a D2 job is printed as (control), a named arm by its name")
        p = os.path.join(td, "design_x.txt")
        with _st_gpatch(design_data=lambda e: d):
            cmd_design(env, p)
        second = io.open(p, encoding="utf-8").read().splitlines()[1]
        check(re.search(r"sha256 [0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8}/[0-9a-f]{8}[)]", second) is not None, "cmd_design: the four plan shas are given in 8 characters each: %s" % second[:300])


def _st_gaps10(check, near) -> None:
    # ---- the long texts of the refusals are cut at their written lengths
    with _st_world():
        c = _st_cand()
        long_bad = lambda sym, cfg: ["B" * 400]                                                  # noqa: E731
        for cands_, what in (({"drop": [c], "flat": []}, "adaptive"), ({"drop": [], "flat": [c]}, "static")):
            try:
                plan_d1(cands_, set(), set(), lambda s: _CHAMP, _st_served, long_bad)
                check(False, "plan_d1 refuses the %s config" % what)
            except SystemExit as e:
                msg = str(e)
                check(msg.endswith(": " + "B" * 300) and "B" * 301 not in msg, "plan_d1: the %s refusal is cut at 300 characters" % what)
        try:
            plan_d1c("NZDCHF", _st_cfg(), _CHAMP, {"max_spread": 50}, 12, long_bad)
            check(False, "plan_d1c refuses the config")
        except SystemExit as e:
            msg = str(e)
            check(msg.endswith(": " + "B" * 300) and "B" * 301 not in msg, "plan_d1c: the refusal is cut at 300 characters")
        cap = _st_cap_plan()
        env, _c = _st_cap_env(cap, problems=lambda sym, cfg: ["V" * 400])
        pbl = plan_d3b(cap, env.cp.parent_config, env.static_flags())
        rb = lint_d3b(pbl, env, cap)
        vl = [p for p in rb["problems"] if "validate():" in p]
        check(vl and all(p.endswith("validate(): " + "V" * 160) for p in vl), "lint_d3b: a validation text is cut at 160 characters")
        env2, _c2 = _st_cap_env(cap, cp=_FakeCP(fp_fail="E" * 300))
        pbl2 = plan_d3b(cap, env2.cp.parent_config, env2.static_flags())
        fl = [p for p in lint_d3b(pbl2, env2, cap)["problems"] if "cannot be computed" in p]
        check(fl and all(p.endswith("cannot be computed: " + "E" * 100) for p in fl), "lint_d3b: a fingerprint error text is cut at 100 characters")


def _st_gaps11(check, near) -> None:
    import gzip
    # ---- the registry counts are checked by the plan and check-plan commands (the lint of the whole plan is the default)
    with _st_cmd_world() as (env, out, cap, cp, cps, td):
        check(cmd_plan(env, "hist", write=True) == 0, "cmd_plan hist: clean with the counts of the fake registry")
        with _st_gpatch(EXPECT_COUNTS=dict(EXPECT_COUNTS, d1a_arm=99)):
            out.clear()
            rc_p = cmd_plan(env, "hist")
            rc_c = cmd_check_plan(env, "hist")
        check(rc_p == 2 and rc_c == 2 and sum(1 for x in out if "the registry numbers say 99" in x) == 2, "cmd_plan / cmd_check_plan: a plan whose counts differ from the registry numbers is refused (exit 2)")
    # ---- judge_static_card: the message of a card almost equal to its reference
    many = [_st_cy(1, 3, open_time="2010-%02d-%02dT00:00:00" % (1 + k % 12, 1 + k % 28), profit=float(k)) for k in range(200)]
    off = [dict(c) for c in many]
    off[100]["profit"] = -5.0
    flags = ["--interleaved", STATIC_FLAG]
    row = {"sym": "NZDUSD", "arm": "sc_x", "patch": {"use_adx_gate": False}}
    jn = judge_static_card("M6", row, _st_card(off, flags, cfg={"use_adx_gate": False}), {}, flags, EXPECT_CORE, "fp1", ["2022-06-01", "2026-07-01"], _st_card(many, ["--interleaved"], cfg={}), "the ref", True)
    check(jn["fail"] == ["the cycles are the reference's in 99.50 percent of the positions (< 99 percent): the changed route did not fire"] and near(jn["share"], 0.005), "judge_static_card: half a percent of the positions differing is below the bar, and the message is exact: %s" % jn["fail"])
    # ---- d1_records: the unit of the reference is asked only for a reference that exists; the tags of the parts
    with _st_world(), tempfile.TemporaryDirectory() as td, _st_paths(td), _st_patched(SD, side_row=_st_side_row, window_epochs_of=lambda era: (0, 1)):
        env, rows, d3b, docs, ran = _st_mini_world(td, all_present=True)
        asked = []
        env.unit_of = lambda p, sym, era, base: (asked.append(os.path.normpath(p)), {"closed": 1.0, "endmark": 0.0, "income": 1.0, "floor": 10.0, "trades": 3})[1]
        r_arm = next(r for r in rows if r["part"] == "d1a_arm")
        ctl = next(r for r in rows if r["part"] == "d1a_ctl" and r["sym"] == r_arm["sym"] and r["arm"] == r_arm["parent"])
        ctl_p = os.path.normpath(farm_doc(ctl))
        recs = d1_records(env, rows)
        check(ctl_p in asked and all(x["tag"] == "A1" for x in recs if x["part"] == "d1a_arm") and all(x["tag"] == "A2" for x in recs if x["part"] == "d1b_arm"), "d1_records: the unit of an existing reference is asked for; the D1a records carry the tag A1, the D1b records A2")
        del docs[ctl_p]
        asked.clear()
        d1_records(env, rows)
        check(ctl_p not in asked, "d1_records: no unit is asked for a reference document that is not there")
    # ---- prior_records: both documents are needed; the parts go to their own lists
    with _st_world(), tempfile.TemporaryDirectory() as td:
        docs = {}
        norm = os.path.normpath
        sc = {"mult_stop_base_buy": 8}
        s1n = [S1.row("AUDCAD", "early", "mdp_aaaa0001", {"x": 1}, False, "s1nc", "s1nc", parent="f_aaaa0001", arm_kind="mdp", part="drop", scaled=sc),
               S1.row("EURCAD", "early", "mdp_bbbb0001", {"x": 1}, False, "s1nc", "s1nc", parent="f_bbbb0001", arm_kind="mdp", part="drop", scaled=sc),
               S1.row("AUDCAD", "early", "f_aaaa0002", {"y": 1}, True, "s1nc", "s1nc", arm_kind="par", part="flat"),
               S1.row("AUDCAD", "early", "mdp_aaaa0002", {"y": 1, "z": 2}, True, "s1nc", "s1nc", parent="f_aaaa0002", arm_kind="mdp", part="flat", scaled=sc)]
        write_json(s1n, os.path.join(td, "s1n.json"))
        with _st_gpatch(S1N_PLAN=os.path.join(td, "s1n.json")):
            e2 = _st_env(read_doc=lambda p: docs.get(norm(p)))
            loc_a, loc_b = norm(S1.local_ref_path("AUDCAD", "early", "f_aaaa0001", "pool")), norm(S1.local_ref_path("EURCAD", "early", "f_bbbb0001", "pool"))
            for r in s1n:
                if r["arm_kind"] == "mdp":
                    docs[norm(S1.farm_path(r))] = _st_doc([_st_cy(1, 3)])
            docs[norm(S1.farm_path(s1n[2]))] = _st_doc([_st_cy(1, 3)])
            docs[loc_a] = docs[loc_b] = _st_doc([_st_cy(1, 3)])
            pr = prior_records(e2)
            check(len(pr["d1a"]) == 2 and len(pr["d1b"]) == 1 and all(x["have"] and x["cmp"]["identical"] for x in pr["d1a"] + pr["d1b"]), "prior_records: two dropped parents and one static-flat parent go to their own lists")
            del docs[loc_a]
            pr = prior_records(e2)
            check([x["have"] for x in pr["d1a"]] == [False, True] and pr["d1a"][0]["cmp"] is None, "prior_records: a missing reference document leaves the record without documents")
            docs[loc_a] = _st_doc([_st_cy(1, 3)])
            del docs[norm(S1.farm_path(s1n[1]))]
            pr = prior_records(e2)
            check([x["have"] for x in pr["d1a"]] == [True, False], "prior_records: a missing arm document leaves the record without documents")
    # ---- local_peak_table reads exactly the first 6000 characters
    d0e, d1e = T14.ERAS["early"]
    with tempfile.TemporaryDirectory() as td:
        hd = os.path.join(td, "hist", "pool")
        os.makedirs(hd)
        with gzip.open(os.path.join(hd, "AUDCAD_f_a_%s_%s.json.gz" % (d0e, d1e)), "wt", encoding="utf-8") as f:
            f.write('{"pad": "' + "p" * 5970 + '", "peak_memory_mb": 9900.0}')
        check(local_peak_table(hist_dir=os.path.join(td, "hist")) == {}, "local_peak_table: the head is exactly 6000 characters: a peak whose first digit is character 6001 is not read")
    # ---- the design text with no rows and with asymmetric exposures
    base = {D1C_PATCH_FIELD: 9, "max_open_orders_base_sell": 15, "max_lot_base_sell": 11.450000000000001, "multi_lots_factor_base_sell": 1.573}
    noop = {"early": {"exposure": 3, "levels": [11]}, "mid": {"exposure": 7, "levels": [11]}}
    L0 = d1_lines_design({"rows": [{"part": "d1b_arm", "sym": "AUDCAD", "parent": "f_a", "exposure": None}], "d1c_base": base, "d1c_noop": noop})
    check("D1a adaptive mdp arms 0 + their farm adaptive parents 0 (early); D1b static mdp arms 1 + farm static parents 0 (only" in L0[1] and "D1c 0 NZDCHF rows (static noop + static with mult_stop_base_sell -> ?, early and mid)." in L0[1], "d1_lines_design: parts with no row count 0: %s" % L0[1][:200])
    check(L0[4] == "  D1b exposure range 0 to 0 (smallest: AUDCAD f_a)" and "lot cap 11.45," in L0[5], "d1_lines_design: no exposure at all is a range of 0 to 0, the lot cap is printed with two decimals: %s | %s" % (L0[4], L0[5][:90]))
    rows_e = [{"part": "d1a_arm", "sym": "AUDCAD", "parent": "f_a", "exposure": 84}, {"part": "d1a_ctl", "sym": "AUDCAD", "parent": "f_a"},
              {"part": "d1b_arm", "sym": "AUDCAD", "parent": "f_a", "exposure": 2}, {"part": "d1b_arm", "sym": "EURCAD", "parent": "f_b", "exposure": 1},
              {"part": "d1b_arm", "sym": "GBPCAD", "parent": "f_c", "exposure": 3}, {"part": "d1b_arm", "sym": "USDJPY", "parent": "f_d", "exposure": 4}]
    L1 = d1_lines_design({"rows": rows_e, "d1c_base": base, "d1c_noop": noop})
    check(L1[4] == "  D1b exposure range 1 to 4 (smallest: AUDCAD f_a, EURCAD f_b, GBPCAD f_c)", "d1_lines_design: the range is over the D1b arms only: %s" % L1[4])
    pr0 = plain_ru({"cost": ([{"jobs": 1, "wall_s": 3600.0}], {}), "rows": [], "d1c_noop": {"early": {"exposure": 3}, "mid": {"exposure": 7}}, "rr_missing": []})
    check("и ещё 0 родителей на ферме" in pr0[1], "plain_ru: no farm parent rows is 0: %s" % pr0[1][-170:])
    pr1 = plain_ru({"cost": ([{"jobs": 1, "wall_s": 3600.0}], {}), "rows": [{"part": "d1a_ctl"}], "d1c_noop": {"early": {"exposure": 3}, "mid": {"exposure": 7}}, "rr_missing": []})
    pr2 = plain_ru({"cost": ([{"jobs": 1, "wall_s": 3600.0}], {}), "rows": [{"part": "d1b_ctl"}], "d1c_noop": {"early": {"exposure": 3}, "mid": {"exposure": 7}}, "rr_missing": []})
    check("и ещё 1 родителей на ферме" in pr1[1] and "и ещё 1 родителей на ферме" in pr2[1], "plain_ru: the farm parents are counted from both parts")


# @@SELFTEST@@

if __name__ == "__main__":
    sys.exit(main())
