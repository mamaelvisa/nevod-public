#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric through t613_stage1.load_unit), not through scripts/verdict_table.py; each one is PAIRED (the incumbent against the champion on the SAME window), DECOMPOSED (closed profit and end mark apart as differences, floor apart) and carries a trades column
# rank:ok - no candidate is ranked: the champion and its incumbent are FIXED objects of the registries (CLAUDE.md, ranking rule); every sorted() below only orders printed lines or picks a job of the mini-run by a stated mechanical rule
"""T-619 P5 / T-421: DOES SELECTION PAY OFF - THE CHAMPION AGAINST ITS INCUMBENT ON THE HISTORY ERAS: the legs, the plan, the lint, the cost, the judged mini-run, the launcher and the scorer.

WHY.  docs/tasks.yaml T-421 asks the most unpleasant question available: the campaigns keep choosing a champion by income/floor on the whole window while rank_signal found that ranking a leg's GEOMETRY carries no usable signal.  Does the whole
machine of selection pay, or does the PREVIOUS champion of the leg, which nobody re-optimised, behave no worse?  The pilot of 28.09 (docs/reports/T421_incumbent_history.txt) answered it for ONE leg (GBPCHF, 14 clean-start years 2008-2021): 'did not pay'.
Its own border: one leg is an answer about the leg.  This module builds the answer for every leg that has BOTH a current champion and a mechanically defined incumbent AND a history tape on the farm.  It starts no engine locally and writes nothing under
python_bridge; every engine job goes to the farm and only when the duty session calls --launch.

DEFINITIONS (fixed before any new number existed)
  CHAMPION   the T215 entry of the leg (run_catalog/T215_CHAMPIONS/champions.json: passport lab-4y, income/floor on 2022-06..2026-07, certified by champion_judge) - the card scripts/champions.py and t485_reserve.champion_ref return.
  INCUMBENT  the previous champion of the SAME leg by the registries and their dates, never chosen by performance: the entry of run_catalog/T187_CHAMPIONS/champions.json (written 02.09.2026, selection on 2025-01..06 by capped_income / consistent_income).
             PRIMARY = V9_<SYM>_CONS (consistent_income; the entry scripts/champions.py returned for the leg before T215 existed), SECONDARY = V8_<SYM>_CAP (capped_income; the registry held two families on a leg).  A leg that T187 never held has NO incumbent
             and is not a leg of this experiment (GBPCAD, NZDCHF, USDJPY today); an entry whose run id is the champion's own is not an incumbent.
  UNSEEN     the judging windows are the two history eras of t614_farm_hist (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01).  An arm is UNSEEN when no window recorded for it (test_runs of its card, the T159_V2_JUDGE record of its family)
             overlaps an era; an arm with no record at all is NOT PROVEN and is not run.
  ARM        the incumbent is run as the CHAMPION CARD plus a config_patch of the fields in which the two cards differ (both cards hold the same 190 fields): the history path of t614 takes a plan row, not a card name.  The judged mini-run proves the
             patch route against the DIRECT route of the incumbent's own card, cycle for cycle (M1 against M2).
  CELL       leg x era x route.  The INCUMBENT is the baseline, the CHAMPION is the arm: 'won' = the champion's yearly ratio (income per year over the piggy-bank floor of t508) is above the incumbent's by more than the project's tie band
             (t594_age_report.tie_verdict: 2 percent of the larger ratio, at least 0.005).  Income is only ever a DIFFERENCE in two parts, closed profit and end mark; the floor, the trades, the baskets of 365 days or more and the stuck days are columns.
  ROUTES     ADAPTIVE first (the documents of S1d exist for the proven pairs), the STATIC twin (--static-mode, use_adx_gate false: the route of the live bots; S1e) second.
  LEG WORD   from the two era words of the PRIMARY adaptive cell: PAYS (the champion wins at least one era and loses none), NOT_PAY (loses at least one, wins none), TIE (two ties), SPLIT (wins one, loses the other).
  REUSE      the S1d / S1e noop controls ARE the champion's documents for the seven proven pairs (arm noop = the champion card with its own max_spread): the champion arm costs no job there; EURUSD and NZDUSD (tapes on the farm, no parity proof) get
             noop rows of their own, and the mini-run proves one of them against the local noop document of logs/t485_hist/t514.
  UNIT OF EVIDENCE = THE LEG (CLAUDE.md, 24.10).  Every table is per leg first and per era inside; a pooled number is printed as a reference; the word per leg effect vector is scripts/leg_or_law.py; the legs of one era share currencies
             and the two eras of one leg share a tape: a count over cells is anti-conservative.  SEGMENTS every time: leave-one-leg-out, the tape-start half-year share of the closed-profit effect, the few blocks that carry it.

COMMANDS
    python -X utf8 scripts/t619_incumbents.py --self-test
    python -X utf8 scripts/t619_incumbents.py --design [--write PATH]      # the design report docs/reports/T619_incumbents_design.txt (legs, arms, unseen proof, plan, cost, predictions, rules); no engine, no farm
    python -X utf8 scripts/t619_incumbents.py --legs                       # the legs table and the unseen proof only
    python -X utf8 scripts/t619_incumbents.py --plan [--write logs/t619/incumbents/plan_incumbents.json]
    python -X utf8 scripts/t619_incumbents.py --check-plan PLAN
    python -X utf8 scripts/t619_incumbents.py --cost [--plan-file PATH]
    python -X utf8 scripts/t619_incumbents.py --mini [--dry] [--report-only] [--wait-hours H]   # the judged mini-run, 4 jobs ONE AT A TIME, each started with MemAvailable >= 70 GB; docs/reports/T619_incumbents_mini.txt
    python -X utf8 scripts/t619_incumbents.py --launch PLAN [--stage N] [--era early|mid] [--dry] [--wait-hours H]
    python -X utf8 scripts/t619_incumbents.py --progress
    python -X utf8 scripts/t619_incumbents.py --score [--write PATH]       # docs/reports/T619_incumbents_score.txt

Provenance: written 26.10.2026, package P5 of the five-day plan T-619, registry task T-421 (instrument id T-619, owner of the debts T-421).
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

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): rows, units, launcher with its memory-sized fleet, judge helpers
import t613_variants as V                         # noqa: E402 - the memory gate, the mini flow, the core line, the retry (never edited)
import leg_or_law as LL                           # noqa: E402 - the verdict word per leg effect vector (never edited)
import t354_short_ladder as S354                  # noqa: E402 - _ep: the epoch of a close time (never edited)

T, T14, W = S1.T, S1.T14, S1.W
PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
BORDER = "ГРАНИЦА КОРПУСА"                        # the typed caveat words: a limit of the corpus (CLAUDE.md: every other caveat is a DEBT with an owning task id)
SCHEMA = 1
OWNER = "T-421"                                   # the task that owns the debts typed below
EXPECT_CORE = V.EXPECT_CORE                       # core_sha256()[:8] of the engine the documents are meant to be made on
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
ERAS = tuple(S1.ERAS)
PROVEN = tuple(T14.PAIRS)                         # seven pairs with a farm-proven history path and an S1d / S1e control document
EXT = ("EURUSD", "NZDUSD")                        # tapes on the farm (manifest labels), no parity proof of the pair yet: their champion controls are rows of the plan
TAPES = PROVEN + EXT
SUB_I, SUB_IS = "t619i", "t619is"                 # farm sub-directories of the adaptive and static documents of this plan
KIND_I = "inc"
LEVERS = ("inc", "noop")
ROUTES = ("adaptive", "static")
FLEET_CAP = {"early": S1.EARLY_FLEET, "mid": S1.MID_FLEET}
START_S = 45.0                                    # the farm scheduler starts one history job per 45 s (t614_farm_worker.RAMP_S)
FARM_GB, RESERVE_GB = 188.0, 20.0                 # the memory arithmetic of the farm (188 GB, 20 GB for the system)
HALF_BAND = 0.02                                  # the tie band of the diagnostic words (a half or a negative-base income judged by the DIFFERENCE): 2 percent of the larger absolute value, as the written 0.02 band of the yearly ratio
BLOCK_SHARE = 0.5                                 # the few blocks that carry the effect: the fewest whose absolute effects add to this share of the total
MINI_MIN_DIFF = 0.01                              # a changed path must differ from its reference in at least this share of cycle positions
MATERIAL = 0.05                                   # leg_or_law: a leg effect from 0.05 points of the yearly ratio, summed over the two eras, is material (as the gate plan of T-619)
N_MIN_LEGS = 4                                    # a FAMILY verdict needs this many legs scored on a route; fewer is a per-leg reading only
NOT_PAY_FRAC, PAYS_FRAC = 0.45, 0.70              # the rule of the brief 'at most 3 of 7 legs = does not pay, 5 or more = pays', as shares of the legs scored (floor / ceil)
DEFAULT_S = {"early": 150.0, "mid": 330.0}        # worker seconds of a history job when no control document of the pair measured it
FAMILIES = {"V9": ("primary", re.compile(r"^V9_([A-Z]{6})_CONS$")), "V8": ("secondary", re.compile(r"^V8_([A-Z]{6})_CAP$"))}
REQUIRED = ("sym", "era", "arm", "config_patch", "static", "sub", "kind", "lever", "route", "stage", "champion")

LOG_DIR = os.path.join(ROOT, "logs", "t619", "incumbents")
PLAN_PATH = os.path.join(LOG_DIR, "plan_incumbents.json")
UNIT_DIR = os.path.join(LOG_DIR, "units")
INFO_DIR = os.path.join(LOG_DIR, "card_info")
STATE_PATH = os.path.join(LOG_DIR, "mini_state.json")
DESIGN_REPORT = os.path.join(ROOT, "docs", "reports", "T619_incumbents_design.txt")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_incumbents_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_incumbents_score.txt")
T215_LIST = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
T187_LIST = os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json")
JUDGE_DIR = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE")
PILOT_JSON = os.path.join(ROOT, "docs", "reports", "T421_incumbent_history.json")
LOCAL_HIST = os.path.join(ROOT, "logs", "t485_hist")
ARCHIVE_DIR = os.path.join("D:" + os.sep, "Nevod_run_catalog_archive")      # where run_catalog keeps the catalogs it moved off the system disk (symbolic links in run_catalog point there)

# ============================================================================== the predictions, WRITTEN BEFORE ANY NEW NUMBER (this block is printed verbatim in every report)

PRED_STAMP = "26.10.2026 12:47"
#: what I had read when the predictions were written (the honest list, printed with them): the pilot table docs/reports/T421_incumbent_history.txt (all 42 cells of GBPCHF: 14 clean-start years x 3 arms), the header fields of the S1d / S1e documents
#: (symbol, window, catalog, run id, patch, cycles_n - for instance EURCAD 5932 / 10458 and GBPCHF 3030 / 1863 cycles of the champion), the configs and test_runs periods of the cards.  NO era number of any incumbent exists; no income, floor or trades of any S1d / S1e
#: champion document was read.
PRED_READ = ("the pilot table of GBPCHF (14 clean-start years x champion, V9, V8); the header fields of the S1d / S1e champion documents (patch, cycle counts) and the card configs / test_runs periods; "
             "no era income, floor or trade count of any champion document or of any incumbent")
PRED = (
    (80, 0.70, "MINI (adaptive route, early era; M1 the GBPCHF PRIMARY incumbent through the patch route, M2 the same incumbent through its own card, M3 the EURUSD champion control, M4 the EURUSD PRIMARY incumbent): all four documents finish; the config_patch "
               "of every document equals the asked one; M1 and M2 are the same run (cycles, curves, ticks and the stop-out record equal); M1 differs from the S1d champion control in at least 1 percent of the cycle positions and M4 from M3 in at least 1 percent; "
               "M3 is bit-identical to the local noop document of logs/t485_hist/t514 (the parity of the EURUSD path); the farm core equals the local core and both are 41c36b9f."),
    (81, 0.65, "adaptive route, PRIMARY incumbents: the champion WINS on the tie band of the yearly ratio in at most half of the scored leg-era cells."),
    (82, 0.65, "adaptive route, PRIMARY: the champion's floor is above the incumbent's in at least 60 percent of the scored cells (selection by income/floor pulls to the edge; the pilot needed more capital for the champion in most of its years)."),
    (83, 0.75, "adaptive route, PRIMARY: the champion makes more trades than the incumbent in at least 70 percent of the scored cells."),
    (84, 0.55, "adaptive route, PRIMARY: at most 45 percent of the scored legs have the word PAYS."),
    (85, 0.45, "adaptive route, PRIMARY: at least one scored leg has the word SPLIT (the champion wins one era and loses the other)."),
    (86, 0.50, "static twin: the word of a cell on the static route is the word of the same cell on the adaptive route in at least 60 percent of the cells that have both."),
    (87, 0.50, "SECONDARY (V8) reading, adaptive route: wherever a V8 incumbent is scored (EURUSD today) the champion's word against V8 equals its word against V9 in every era."),
    (88, 0.55, "PILOT CONSISTENCY, GBPCHF against V9 on the adaptive route: the champion's income (closed profit plus end mark) minus the incumbent's, summed over the two eras, is positive (the pilot's clean-start years INSIDE 2010-2021 put the champion ahead; its total is carried by 2008, which no era contains)."),
    (89, 0.85, "adaptive route, PRIMARY: at most one of the scored cells is a TIE (two different geometries do not land inside a 2 percent band)."),
)
PROB = dict((i, p) for i, p, _t in PRED)
PRED_DIGEST = "77ad9392aa52385552374cc63b158143"                            # md5 of prediction_text(), frozen when the text was final (a prediction is not edited after its run); the self-test recomputes it
#: per leg: P(the champion WINS the PRIMARY adaptive cell) in the early and in the mid era.  AUDCAD, USDCAD and NZDUSD only if their V9 cards are restored; no information about them, so a coin.
PER_LEG = {"GBPCHF": (0.40, 0.45), "EURCAD": (0.45, 0.45), "EURUSD": (0.45, 0.45), "AUDCAD": (0.50, 0.50), "USDCAD": (0.50, 0.50), "NZDUSD": (0.50, 0.50)}
P81_FRAC, P82_FRAC, P83_FRAC, P84_FRAC, P86_FRAC = 0.5, 0.6, 0.7, 0.45, 0.6
P89_MAX = 1
DECISIONS = (
    "FAMILY WORD (primary incumbents, per route; a leg is scored when both eras have a word): with n legs scored on a route, PAYS legs <= floor(%.2f x n) is 'does not pay', PAYS legs >= ceil(%.2f x n) is 'pays' (7 legs: 3 and 5, the brief); both routes must say it." % (NOT_PAY_FRAC, PAYS_FRAC),
    "    fewer than %d legs scored on a route -> NO FAMILY WORD, a per-leg reading only (the sign test over so few legs cannot reach 0.05: the report prints the smallest p n legs can give); say " % N_MIN_LEGS + BORDER + " and restore the missing cards before spending more.",
    "    DOES NOT PAY on both routes -> 'selection does not pay on the unseen window': the champion campaigns that RE-SELECT a leg's geometry (income/floor on the whole window) stop; their machine time goes to (1) levers acting on a MEASURED property of the leg's own tape "
    "(hang-free rules, the step lever, T-616), judged per leg, (2) the clean pairs of the census T-495, (3) stress runs of the incumbents on the eras; a new campaign only where scripts/rank_signal.py allows ranking, with the random-subset control.",
    "    PAYS on both routes -> 'selection pays on the unseen window': the campaign machinery stays and is pointed first at the legs still held by a T187 nominal champion; rank_signal is re-measured on the eras, because an antisignal of the half-split would then be a property of the half, not of the machine.",
    "    anything else (the routes disagree, or the count is between the bars) -> SPLIT: read per leg with scripts/leg_or_law.py, no family verdict, the machine time stays as it is.",
    "    A LEG that is NOT_PAY on both routes keeps its incumbent-or-champion pair unchanged (no live change without the operator's word); a leg that is PAYS on both routes is the one place where a re-selection earned its machine time.",
)


def prediction_text() -> str:
    """The text the digest freezes: the written predictions, the per-leg table, the bars and the decision rules, exactly as printed."""
    return "\n".join("(%d) p=%.2f %s" % (i, p, t) for i, p, t in PRED) + "\n" + json.dumps(PER_LEG, sort_keys=True) + "\n" + json.dumps([P81_FRAC, P82_FRAC, P83_FRAC, P84_FRAC, P86_FRAC, P89_MAX]) + "\n" + "\n".join(DECISIONS)


def prediction_lines() -> list:
    """The written predictions, verbatim, with their probabilities, the per-leg table and the decision rules."""
    L = ["PREDICTIONS (80)-(89), written %s by date BEFORE any new number (no engine run of this package exists); the probabilities are beliefs (ДОГАДКА), not computations:" % PRED_STAMP,
         "  CELLS I HAD ALREADY READ: " + PRED_READ + "."]
    for i, p, txt in PRED:
        L.append("  (%d) p=%.2f  %s" % (i, p, txt))
    L.append("PER LEG (P that the champion WINS the PRIMARY adaptive cell, early | mid; AUDCAD, USDCAD and NZDUSD exist only if their V9 cards are restored): " + "; ".join("%s %.2f | %.2f" % (s, a, b) for s, (a, b) in PER_LEG.items()))
    L.append("DECISION RULES (written with the predictions):")
    L += ["  " + d for d in DECISIONS]
    return L


def say(msg):
    print(msg)
    sys.stdout.flush()


ge, le, _f = S1.ge, S1.le, S1._f
EPS = S1.EPS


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


# ============================================================================== registries: the legs and their arms (pure)

def fam_of(entry: dict):
    """(symbol, family, role) of a T187 entry whose catalog is V9_<SYM>_CONS (primary) or V8_<SYM>_CAP (secondary); None for any other entry (the V11 exits families are not previous champions)."""
    cat = str((entry or {}).get("catalog") or "")
    for fam, (role, rx) in FAMILIES.items():
        m = rx.match(cat)
        if m:
            return m.group(1), fam, role
    return None


def champion_record(entry: dict, dated: str = "") -> dict:
    """The champion of a leg from its T215 entry: catalog, run id (8 characters), objective, and the date the registry gives it (the entry's own update time, else the real-money stamp, else the date of the registry file)."""
    rm = entry.get("realmoney") or {}
    if entry.get("updated"):
        when, src = entry["updated"], "updated"
    elif rm.get("stamped"):
        when, src = rm["stamped"], "realmoney.stamped"
    else:
        when, src = dated, "registry file"
    return {"catalog": entry.get("catalog") or "", "run_id": str(entry.get("run_id") or "")[:8], "objective": entry.get("objective") or "", "role": "champion", "family": "T215", "dated": when, "dated_from": src}


def incumbent_record(entry: dict, fam: str, role: str, dated: str = "") -> dict:
    return {"catalog": entry.get("catalog") or "", "run_id": str(entry.get("run_id") or "")[:8], "objective": entry.get("objective") or "", "score": entry.get("score"), "role": role, "family": fam, "dated": dated, "dated_from": "registry file"}


def build_legs(t215: list, t187: list, dates: dict, tapes: tuple = TAPES) -> tuple:
    """(legs, excluded): every symbol of the T215 registry is a LEG when it has an incumbent (a T187 entry of the family V9 or V8 whose run id is not the champion's) and a history tape on the farm; else it is excluded with the reasons.
    An incumbent list is ordered primary (V9) first.  The incumbent is a registry fact, never a choice by performance."""
    champs = {}
    for e in t215 or []:
        s = str(e.get("symbol") or "").upper()
        if s and s not in champs:
            champs[s] = e
    fam = {}
    for e in t187 or []:
        f = fam_of(e)
        if f:
            fam.setdefault(f[0], {}).setdefault(f[1], (e, f[2]))
    legs, excluded = [], []
    for sym in sorted(champs):
        cr = champion_record(champs[sym], dates.get("t215", ""))
        incs = []
        for fname in FAMILIES:
            got = fam.get(sym, {}).get(fname)
            if got and str(got[0].get("run_id") or "")[:8] != cr["run_id"]:
                incs.append(incumbent_record(got[0], fname, got[1], dates.get("t187", "")))
        why = []
        if not cr["run_id"] or not cr["catalog"]:
            why.append("the T215 entry names no catalog or run id")
        if not incs:
            why.append("no previous champion in T187 (it never held the leg, or its entry is the champion itself)")
        if sym not in tapes:
            why.append("no history tape on the farm")
        rec = {"sym": sym, "proven": sym in PROVEN, "champion": cr, "incumbents": incs}
        if why:
            excluded.append(dict(rec, why=why))
        else:
            legs.append(rec)
    return legs, excluded


# ============================================================================== the unseen-window proof (pure)

def window_overlaps(w, era_w) -> bool:
    """A recorded window (start, end) overlaps an era window when it starts before the era ends and ends after the era starts (ISO date strings)."""
    return str(w[0]) < str(era_w[1]) and str(w[1]) > str(era_w[0])


def exposure_of(info, judge) -> dict:
    """What the records say an arm was selected or judged on: the periods of the tests recorded in its card ('periods') and the windows of the T159_V2_JUDGE record of its family ('windows').  status: 'unseen' (windows recorded, none overlaps an era),
    'SEEN' (one does), 'NO RECORD' (nothing recorded: the arm is not proven unseen and is not run)."""
    windows, sources = set(), []
    for src, rec, key in (("card test_runs", info, "periods"), ("T159_V2_JUDGE", judge, "windows")):
        ws = [(str(p[0]), str(p[1])) for p in ((rec or {}).get(key) or []) if p and len(p) == 2]
        if ws:
            sources.append(src)
            windows |= set(ws)
    hits = [(w, era) for w in sorted(windows) for era in ERAS if window_overlaps(w, T14.era_window(era))]
    status = "SEEN" if hits else ("NO RECORD" if not windows else "unseen")
    return {"windows": sorted(windows), "sources": sources, "overlaps": hits, "status": status, "first": min(w[0] for w in windows) if windows else None}


# ============================================================================== the arm: the incumbent as a patch over the champion card (pure)

def clean_cfg(cfg) -> dict:
    """A card config without the symbol (t294 stamps it into some configs; the engine takes it as a keyword of its own)."""
    return dict((k, v) for k, v in (cfg or {}).items() if k != "symbol")


def incumbent_patch(champ_cfg, inc_cfg) -> tuple:
    """(patch, problems): the fields in which the incumbent's config differs from the champion's, laid over the champion card by the farm path.  Problems: no config, a field in only one of the two (a patch cannot delete a field), no difference at all."""
    a, b = clean_cfg(champ_cfg), clean_cfg(inc_cfg)
    problems = []
    if not b:
        problems.append("the incumbent card holds no config")
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    if b and only_a:
        problems.append("fields only in the champion's config (%d): %s" % (len(only_a), ", ".join(only_a[:4])))
    if b and only_b:
        problems.append("fields only in the incumbent's config (%d): %s" % (len(only_b), ", ".join(only_b[:4])))
    patch = dict((k, b[k]) for k in sorted(b) if k in a and a[k] != b[k])
    if b and not patch and not problems:
        problems.append("the incumbent's config is the champion's: there is nothing to run")
    return patch, problems


# ============================================================================== the plan: rows, notes, ghosts

def inc_arm_name(run_id) -> str:
    return "inc_" + str(run_id)[:8]


def route_of(static: bool) -> str:
    return "static" if static else "adaptive"


def control_ref(static: bool, own: bool) -> dict:
    """Where the champion's document (the control: the champion card's noop on the same window and route) lives: the S1d / S1e farm documents for the proven pairs, a noop row of this plan for the others."""
    if own:
        return {"sub": SUB_IS if static else SUB_I, "arm": "noop"}
    return {"sub": "s1e" if static else "s1d", "arm": "noop"}


def noop_row(sym: str, era: str, patch: dict, static: bool, stage: int, champ: str) -> dict:
    return S1.row(sym, era, "noop", patch, static, SUB_IS if static else SUB_I, KIND_I, lever="noop", route=route_of(static), stage=stage, champion=champ, control=None)


def inc_row(sym: str, era: str, inc: dict, patch: dict, static: bool, stage: int, champ: str, control: dict) -> dict:
    return S1.row(sym, era, inc_arm_name(inc["run_id"]), patch, static, SUB_IS if static else SUB_I, KIND_I, lever="inc", route=route_of(static), stage=stage, champion=champ, control=control,
                  incumbent=dict((k, inc.get(k)) for k in ("catalog", "run_id", "family", "role", "objective")), role=inc["role"])


#: stage, pairs, static route, the plan carries its own noop rows (the champion's documents)
STAGES = ((1, PROVEN, False, False), (2, PROVEN, True, False), (3, EXT, False, True), (4, EXT, True, True))


def build_plan(env, legs: list) -> tuple:
    """(rows, notes, blocked): stage 1 the adaptive incumbent arms of the proven legs against the S1d champion documents, stage 2 their static twins against S1e, stages 3 and 4 the same for EURUSD / NZDUSD with noop rows of the plan as the
    champion's documents.  An incumbent whose card is gone, whose config cannot be a patch over the champion, that fails validate() or whose windows are not proven unseen is NOT emitted and is said; `blocked` lists the arms lost to a missing card
    (the cost of restoring them is printed)."""
    rows, notes, blocked, said = [], [], [], set()
    for stage, syms, static, own in STAGES:
        for leg in legs:
            sym = leg["sym"]
            if sym not in syms:
                continue
            cfg = env.base_of(sym)
            ref = env.champion_ref(sym)
            champ = "%s/%s" % (ref[0], str(ref[1])[:8])
            want = "%s/%s" % (leg["champion"]["catalog"], leg["champion"]["run_id"])
            if champ != want:
                notes.append("%s stage %d: LEG NOT EMITTED - the champion resolver names %s, the T215 registry %s" % (sym, stage, champ, want))
                continue
            arms = []
            for inc in leg["incumbents"]:
                tag = "%s %s/%s" % (sym, inc["catalog"], inc["run_id"])
                info = env.card_info(inc["catalog"], inc["run_id"])
                if info is None:
                    blocked.append({"sym": sym, "incumbent": inc, "stage": stage, "route": route_of(static)})
                    if (tag, "gone") not in said:
                        said.add((tag, "gone"))
                        notes.append("%s: NOT EMITTED - the card is gone from disk (a patch over the champion needs the incumbent's config)" % tag)
                    continue
                patch, probs = incumbent_patch(cfg, info.get("config"))
                if probs:
                    if (tag, "patch") not in said:
                        said.add((tag, "patch"))
                        notes.append("%s: NOT EMITTED - %s" % (tag, "; ".join(probs)[:200]))
                    continue
                bad = env.problems(sym, dict(cfg, **patch))
                if bad:
                    if (tag, "valid") not in said:
                        said.add((tag, "valid"))
                        notes.append("%s: NOT EMITTED - invalid for the engine: %s" % (tag, "; ".join(str(b) for b in bad)[:200]))
                    continue
                ex = env.exposure(inc)
                if ex["status"] != "unseen":
                    if (tag, "seen") not in said:
                        said.add((tag, "seen"))
                        notes.append("%s: NOT EMITTED - the unseen-window proof is %s" % (tag, ex["status"]))
                    continue
                arms.append((inc, patch))
            if not arms:
                continue
            for era in ERAS:
                if own:
                    rows.append(noop_row(sym, era, env.noop(cfg), static, stage, champ))
                for inc, patch in arms:
                    rows.append(inc_row(sym, era, inc, patch, static, stage, champ, control_ref(static, own)))
    return rows, notes, blocked


def ghost_rows(blocked: list, rows: list) -> list:
    """The jobs that would exist if the cards of the blocked arms were restored: one per blocked arm, era and route, plus the noop rows of an extension leg that has none in the plan for that era and route."""
    out = []
    have = set((r["sym"], r["era"], r["route"]) for r in rows if r["lever"] == "noop")
    need = set()
    for b in blocked:
        for era in ERAS:
            out.append({"sym": b["sym"], "era": era, "route": b["route"], "stage": b["stage"], "lever": "inc", "arm": inc_arm_name(b["incumbent"]["run_id"])})
            if b["sym"] in EXT and (b["sym"], era, b["route"]) not in have:
                need.add((b["sym"], era, b["route"], b["stage"]))
    for sym, era, route, stage in sorted(need):
        out.append({"sym": sym, "era": era, "route": route, "stage": stage, "lever": "noop", "arm": "noop"})
    return out


def counts_text(rows: list) -> str:
    c = {}
    for r in rows:
        k = (str(r.get("stage")), str(r.get("route")), str(r.get("lever")))
        c[k] = c.get(k, 0) + 1
    return ", ".join("stage %s %s %s %d" % (s, rt, lv, n) for (s, rt, lv), n in sorted(c.items())) + " = %d jobs" % len(rows)


def reuse_counts(rows: list, exists) -> dict:
    """The champion's documents the plan reads: per (leg, era, route) cell the control named by the inc rows; `reused` = cells whose control is an S1d / S1e document (exist = how many of them are on disk), `own` = cells whose champion document is a noop job of this plan."""
    cells = {}
    for r in rows:
        if r.get("lever") != "inc":
            continue
        ctl = r.get("control") or {}
        cells[(r["sym"], r["era"], r["route"])] = ctl.get("sub")
    reused = dict((k, v) for k, v in cells.items() if v in ("s1d", "s1e"))
    on_disk = 0
    for (sym, era, route), sub in reused.items():
        d0, d1 = T14.era_window(era)
        if exists(T14.farm_doc_path(sub, sym, "noop", d0, d1)):
            on_disk += 1
    return {"cells": len(cells), "reused": len(reused), "exist": on_disk, "own": sum(1 for v in cells.values() if v in (SUB_I, SUB_IS)),
            "by_sub": dict((s, sum(1 for v in reused.values() if v == s)) for s in ("s1d", "s1e"))}


# ============================================================================== the lint of the plan (no ssh, no engine)

def lint_plan(rows: list, env) -> dict:
    """The lint of the plan with nothing sent anywhere: row shape, route / sub / arm names, the champion of today against the one the rows were built around, the incumbent's card against the patch (the patch IS the difference of the two cards and
    champion + patch IS the incumbent's config), validate(), the unseen-window proof, the control documents (on disk and holding the champion of today on the right route, or a noop row of the plan), one key per job, the tapes verified in the manifest.
    {'n', 'problems', 'warnings', 'to_run', 'keys', 'by', 'jobs'}."""
    bad, warn = [], []
    base_of, now_of, card_of, ex_of, head_of = {}, {}, {}, {}, {}
    own = set((r.get("sym"), r.get("era"), r.get("route")) for r in rows if r.get("lever") == "noop")
    for i, r in enumerate(rows):
        miss = [k for k in REQUIRED if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        tag = "%s %s %s %s" % (r["sym"], r["era"], r["route"], r["arm"])
        if r["sym"] not in TAPES or r["era"] not in ERAS or r["kind"] != KIND_I or r["lever"] not in LEVERS:
            bad.append("%s: pair, era, kind or lever outside the design" % tag)
            continue
        static = r["route"] == "static"
        if r["route"] not in ROUTES or bool(r.get("static")) != static or r["sub"] != (SUB_IS if static else SUB_I):
            bad.append("%s: route, static flag or sub disagree" % tag)
        if r.get("interleaved"):
            bad.append("%s: the history documents of the champion are per_side, the row is interleaved" % tag)
        sym = r["sym"]
        if sym not in base_of:
            base_of[sym] = env.base_of(sym)
            cat_, rid_ = env.champion_ref(sym)
            now_of[sym] = "%s/%s" % (cat_, str(rid_)[:8])
        base = base_of[sym]
        if r["champion"] != now_of[sym]:
            bad.append("%s: the champion of today is %s, the plan was built around %s (rebuild the plan)" % (tag, now_of[sym], r["champion"]))
        if r["lever"] == "noop":
            if r["arm"] != "noop":
                bad.append("%s: a noop row is named noop" % tag)
            if r["config_patch"] != env.noop(base):
                bad.append("%s: the patch is not the no-op patch of the champion" % tag)
            if r.get("control") is not None:
                bad.append("%s: a noop row has no control" % tag)
        else:
            inc = r.get("incumbent") or {}
            gaps = [k for k in ("catalog", "run_id", "family", "role") if not inc.get(k)]
            if gaps:
                bad.append("%s: the incumbent record lacks %s" % (tag, ",".join(gaps)))
                continue
            rid = str(inc["run_id"])[:8]
            if r["arm"] != inc_arm_name(rid):
                bad.append("%s: the arm name is not inc_<run id of the incumbent>" % tag)
            if now_of[sym].endswith("/" + rid):
                bad.append("%s: the incumbent IS the champion" % tag)
            key = (inc["catalog"], rid)
            if key not in card_of:
                card_of[key] = env.card_info(key[0], key[1])
            info = card_of[key]
            if info is None:
                bad.append("%s: the card of the incumbent %s/%s is gone from disk" % (tag, key[0], rid))
            else:
                want, probs = incumbent_patch(base, info.get("config"))
                for p in probs:
                    bad.append("%s: %s" % (tag, p))
                if not probs and r["config_patch"] != want:
                    bad.append("%s: the patch is not the difference of the two cards" % tag)
                if not probs and clean_cfg(dict(base, **r["config_patch"])) != clean_cfg(info.get("config")):
                    bad.append("%s: champion config + patch is not the incumbent's config" % tag)
            if key not in ex_of:
                ex_of[key] = env.exposure(inc)
            if ex_of[key]["status"] != "unseen":
                bad.append("%s: the unseen-window proof of the incumbent is %s" % (tag, ex_of[key]["status"]))
            ctl = r.get("control") or {}
            if ctl.get("arm") != "noop" or not ctl.get("sub"):
                bad.append("%s: no control named" % tag)
            elif ctl["sub"] in (SUB_I, SUB_IS):
                if ctl["sub"] != (SUB_IS if static else SUB_I) or (sym, r["era"], r["route"]) not in own:
                    bad.append("%s: the control is a noop row of this plan, and the plan has none for the pair, era and route" % tag)
            elif ctl["sub"] != ("s1e" if static else "s1d") or sym not in PROVEN:
                bad.append("%s: the control %s is not the S1d / S1e document of a proven pair on this route" % (tag, ctl["sub"]))
            else:
                d0, d1 = T14.era_window(r["era"])
                path = T14.farm_doc_path(ctl["sub"], sym, "noop", d0, d1)
                if not env.exists(path):
                    bad.append("%s: the control document %s is missing" % (tag, rel(path)))
                else:
                    if path not in head_of:
                        head_of[path] = env.doc_head(path) or {}
                    h = head_of[path]
                    if "%s/%s" % (h.get("catalog"), str(h.get("run_id"))[:8]) != now_of[sym]:
                        bad.append("%s: the control document holds %s/%s, not the champion of today %s" % (tag, h.get("catalog"), str(h.get("run_id"))[:8], now_of[sym]))
                    if bool(h.get("static")) != static:
                        bad.append("%s: the control document is on the other route (static %s)" % (tag, h.get("static")))
                    if h.get("driver") not in (None, "per_side") or h.get("swap", "on") != "on":
                        bad.append("%s: the control document is not per_side with the swap on (driver %s, swap %s)" % (tag, h.get("driver"), h.get("swap")))
        try:
            patch, _arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        except ValueError as e:
            bad.append("%s: %s" % (tag, e))
            continue
        for p in env.problems(sym, dict(base, **patch)):
            bad.append("%s: validate(): %s" % (tag, str(p)[:160]))
    jobs = env.plan_jobs(rows) if not bad else []
    keys = [j["key"] for j in jobs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        bad.append("%d duplicate job keys, first: %s" % (len(dup), dup[0]))
    cells = {}
    for j in jobs:
        cells.setdefault((j["sym"], j["d0"], j["d1"]), j)
    manifest = env.manifest()
    for cell, j in sorted(cells.items()):
        try:
            miss = env.check_tapes([env.files_of(j)], manifest)
        except Exception as e:                                   # noqa: BLE001 - a lint reports, it does not die
            bad.append("%s %s..%s: the tape files cannot be resolved: %s" % (cell[0], cell[1], cell[2], str(e)[:120]))
            continue
        if miss:
            bad.append("%s %s..%s: tape files not verified on the farm: %s" % (cell[0], cell[1], cell[2], ", ".join(miss[:3])))
    to_run = sum(1 for j in jobs if not env.written(j)) if jobs else 0
    by = {}
    for r in rows:
        k = (r.get("stage"), r.get("route"), r.get("era"), r.get("lever"))
        by[k] = by.get(k, 0) + 1
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": to_run, "keys": keys, "by": by, "jobs": jobs}


# ============================================================================== cost: jobs, worker-hours, wall hours, fleet by memory

def fleet_by_memory(price_mb: float, farm_gb: float = FARM_GB, cap: int = 10) -> int:
    """Workers that fit the farm: (memory - the system's reserve) / the price of one job, at most `cap`."""
    return W.fleet_size(farm_gb * 1024.0, price_mb, reserve_mb=RESERVE_GB * 1024.0, cap=cap)


def plan_cost(rows: list, seconds_fn, farm_gb: float = FARM_GB) -> list:
    """Per (stage, era) group: jobs, worker-seconds (the measured seconds of the champion document of the pair, era and route; DEFAULT_S when none), the fleet by memory capped at 10 early / 5 mid, and the wall time = the larger of the
    worker-seconds over the fleet and the start rate (one job per 45 s) plus the mean job."""
    groups = {}
    for r in rows:
        groups.setdefault((r["stage"], r["era"]), []).append(r)
    out = []
    for (stage, era), rs in sorted(groups.items(), key=lambda kv: (kv[0][0], ERAS.index(kv[0][1]))):
        d0, d1 = T14.era_window(era)
        secs = [float(seconds_fn(r["sym"], era, r["route"]) or DEFAULT_S[era]) for r in rs]
        price = T14.default_est_mb(d0, d1)
        fleet = max(1, min(FLEET_CAP[era], fleet_by_memory(price, farm_gb, cap=FLEET_CAP[era])))
        wall = max(sum(secs) / fleet, (len(rs) - 1) * START_S + sum(secs) / len(secs))
        out.append({"stage": stage, "era": era, "jobs": len(rs), "worker_s": sum(secs), "wall_s": wall, "fleet": fleet, "longest_s": max(secs), "price_mb": price})
    return out


def where_lines() -> list:
    return ["WHERE IT RUNS: every ENGINE job runs on the farm through the t614 scheduler (early era peaks 10 to 13 GB, mid era 22 to 28 GB, priced 14964 / 27369 MB); nothing of the engine can run locally (the local rule is ONE engine job at a time under 10 GB, and a mid-era job",
            "  alone needs 22 GB); the farm streams are ONE AT A TIME (memory, 188 GB, is the ceiling) - this plan is one stream, stage after stage.  LOCAL: the plan, the lint, the design report, the dry runs and the scorer (the documents are read through the unit cache)."]


def cost_lines(cur: list, ghost: list, title: str = "COST") -> list:
    """The cost tables: jobs, worker-hours, wall hours and the fleet by memory, per stage and era, with the totals; `ghost` = the same for the arms that wait for restored cards."""
    L = ["%s (estimates from measured run seconds of the champion documents; the farm streams run ONE AT A TIME because memory is the ceiling; 188 GB less the 20 GB system reserve; one start per %.0f s):" % (title, START_S)]
    for name, tab in (("the plan as it stands", cur), ("arms that wait for restored cards (ghosts)", ghost)):
        if not tab:
            continue
        L.append("  %s:" % name)
        L.append("    %-7s %-5s %5s %12s %10s %6s %10s %9s" % ("stage", "era", "jobs", "worker-hours", "wall hours", "fleet", "longest s", "price MB"))
        for c in tab:
            L.append("    %-7d %-5s %5d %12.2f %10.2f %6d %10.0f %9.0f" % (c["stage"], c["era"], c["jobs"], c["worker_s"] / 3600.0, c["wall_s"] / 3600.0, c["fleet"], c["longest_s"], c["price_mb"]))
        L.append("    total   %-5s %5d %12.2f %10.2f" % ("", sum(c["jobs"] for c in tab), sum(c["worker_s"] for c in tab) / 3600.0, sum(c["wall_s"] for c in tab) / 3600.0))
    return L


# ============================================================================== the outside world (every touch of a file, the farm or an engine is a field of Env: the self-test replaces them)

def real_registry(path: str) -> list:
    try:
        obj = load_json(path)
    except (OSError, ValueError):
        return []
    return obj if isinstance(obj, list) else []


def real_mtime(path: str) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))
    except OSError:
        return ""


def real_card_path(catalog: str, run_id: str):
    """The card file of a run id in a catalog directory (plain or gzip, through cardfile), or None when the directory or the card is gone."""
    from python_bridge.catalog import cardfile
    d = os.path.join(ROOT, "run_catalog", catalog)
    if not os.path.isdir(d):
        return None
    hits = [p for p in cardfile.card_paths(d) if str(run_id)[:8] in os.path.basename(p) and not p.endswith(".cert.json")]
    return sorted(hits)[0] if hits else None


def real_card_info(catalog: str, run_id: str):
    """{path, created_at, config, periods, direction, broker, n_runs} of a card (the periods of its recorded test_runs), kept in a small cache file while the card's size and mtime are unchanged (a T215 champion card holds 20 MB of test runs); None when the card is gone."""
    from python_bridge.catalog import cardfile
    p = real_card_path(catalog, run_id)
    if p is None:
        return None
    st = os.stat(p)
    sig = {"schema": SCHEMA, "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    cp = os.path.join(INFO_DIR, "%s__%s.json" % (catalog, str(run_id)[:8]))
    try:
        old = load_json(cp)
    except (OSError, ValueError):
        old = None
    if old and old.get("sig") == sig:
        return old["info"]
    card = cardfile.read_json(p)
    periods = sorted({(str(t["period"][0]), str(t["period"][1])) for t in (card.get("test_runs") or []) if t.get("period") and len(t["period"]) == 2})
    info = {"path": rel(p), "created_at": card.get("created_at"), "config": card.get("config") or {}, "periods": [list(x) for x in periods], "direction": card.get("direction"),
            "broker": card.get("broker"), "n_runs": len(card.get("test_runs") or [])}
    del card
    write_json({"sig": sig, "info": info}, cp)
    return info


def real_judge(catalog: str):
    """The T159_V2_JUDGE record of a catalog (champion.json: the champion id and its selection window; runs.json: the windows it was judged on) as {champion, windows}, or None when there is none."""
    d = os.path.join(JUDGE_DIR, catalog)
    try:
        ch = load_json(os.path.join(d, "champion.json"))
        runs = load_json(os.path.join(d, "runs.json"))
    except (OSError, ValueError):
        return None
    ws = set()
    if isinstance(ch, dict) and ch.get("is_window") and len(ch["is_window"]) == 2:
        ws.add((str(ch["is_window"][0]), str(ch["is_window"][1])))
    for r in runs if isinstance(runs, list) else []:
        w = r.get("window") if isinstance(r, dict) else None
        if w and len(w) == 2:
            ws.add((str(w[0]), str(w[1])))
    return {"champion": str((ch or {}).get("champion") or "")[:8], "windows": sorted(ws), "n_runs": len(runs) if isinstance(runs, list) else 0}


def real_base_of(sym: str) -> dict:
    import t514_lever_tournament as K
    return K.champion_card_config(sym)


def real_champion_ref(sym: str) -> tuple:
    import t485_reserve as R
    return R.champion_ref(sym)


def real_noop(cfg: dict) -> dict:
    """The no-op patch of t514 (the champion with max_spread set to its own value): the patch path with NO change of behaviour."""
    import t514_lever_tournament as K
    return K.patch_for("noop", cfg, None)


def real_doc_head(path: str):
    """The identity fields of a farm document (catalog, run id, patch, static, driver, swap, window, cycles_n), or None when it cannot be read."""
    try:
        d = T14.read_document(path)
    except (OSError, ValueError, EOFError):
        return None
    return dict((k, d.get(k)) for k in ("catalog", "run_id", "arm", "config_patch", "static", "driver", "swap", "window", "cycles_n", "ticks"))


def real_doc_seconds(sub: str, sym: str, arm: str, era: str):
    """The run seconds of a farm document from its sidecar, or None."""
    d0, d1 = T14.era_window(era)
    try:
        return load_json(T14.farm_doc_path(sub, sym, arm, d0, d1) + ".meta.json").get("seconds")
    except (OSError, ValueError):
        return None


def real_meta(path: str):
    try:
        return load_json(path + ".meta.json")
    except (OSError, ValueError):
        return None


def real_text(path: str):
    try:
        with io.open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def real_pilot() -> dict:
    """{'arm|year': {income, capital_piggy, trades, ...}} of the pilot T421_incumbent_history.json, or {}."""
    try:
        obj = load_json(PILOT_JSON)
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def real_local_doc(sym: str, era: str):
    """The local noop document of t514 for (pair, era) - the adaptive twin the farm control of an extension pair is proven against - or None."""
    import t485_reserve as R
    d0, d1 = T14.era_window(era)
    p = R.hist_path(sym, d0, d1, arm="noop", sub="t514")
    return T.read_doc(p) if os.path.exists(p) else None


def real_local_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def real_tree() -> str:
    return T14.tree_digest(T14.local_code_hashes())[:12]


def real_run_job(row: dict, out=say) -> int:
    """One history job through the farm path of t614 (ships the job, waits for it, collects the document)."""
    return T14.run_jobs(jobs_of([row]), 1, True, out=out)


def jobs_of(rows: list) -> list:
    """The farm jobs of plan rows.  A row that names a DIRECT card (the parity twin of the mini-run: the incumbent through its own card) becomes a job on that card; every other row is the champion card plus its patch (t614.plan_jobs)."""
    jobs = []
    for r in rows:
        if r.get("direct"):
            d0, d1 = T14.era_window(r["era"])
            d = r["direct"]
            jobs.append(T14.make_job(r["sym"], d0, d1, arm=r.get("arm", ""), config_patch=r.get("config_patch"), static=bool(r.get("static")), interleaved=bool(r.get("interleaved")), swap=r.get("swap", "on"),
                                     sub=r.get("sub", "pool"), catalog=d["catalog"], run_id=d["run_id"], est_mb=r.get("est_mb") or T14.default_est_mb(d0, d1)))
        else:
            jobs.extend(T14.plan_jobs([r]))
    return jobs


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module reaches a file, the farm or an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.sleep = time.sleep
        self.clock = time.time
        self.registry_fn = real_registry
        self.mtime_fn = real_mtime
        self.card_info_fn = real_card_info
        self.judge_fn = real_judge
        self.base_of = real_base_of
        self.champion_ref = real_champion_ref
        self.noop = real_noop
        self.problems = S1.cfg_problems
        self.exists = os.path.exists
        self.plan_jobs = jobs_of
        self.files_of = T14.job_files
        self.check_tapes = T14.check_tapes_on_farm
        self.manifest = T14.load_manifest
        self.written = T14.already_written
        self.doc_head = real_doc_head
        self.doc_seconds = real_doc_seconds
        self.read_doc = S1.read_doc_or_none
        self.read_meta = real_meta
        self.read_text = real_text
        self.pilot_fn = real_pilot
        self.local_doc = real_local_doc
        self.local_core = real_local_core
        self.tree_fn = real_tree
        self.wait_for_memory = V.wait_for_memory
        self.check_code = None
        self.farm_core = V.farm_core_of
        self.run_job = real_run_job
        self.unit_of = None                                # (path, sym, era, base) -> unit (defaults to the cached S1.load_unit)
        self.doc_cycles = None                             # path -> [(close time, profit)] (defaults to the document's cycles_raw)
        self.doc_facts = None                              # (path, era) -> ([(close time, profit)] cut to the era window, positions) (defaults to the document's cycles_raw)
        self.__dict__.update(kw)

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def registry(self, path: str) -> list:
        return self.registry_fn(path)

    def mtime(self, path: str) -> str:
        return self.mtime_fn(path)

    def card_info(self, catalog: str, run_id: str):
        return self.card_info_fn(catalog, run_id)

    def exposure(self, arm: dict) -> dict:
        """The unseen-window proof of an arm record: its card's recorded periods and, for an incumbent, the T159_V2_JUDGE record of its family when that record is about THIS run (the V9_EURCAD_CONS record describes 53b10f8c, not the champion 402c713f that lives in the same catalog)."""
        rid = str(arm["run_id"])[:8]
        judge = self.judge_fn(arm["catalog"]) if arm.get("role") != "champion" else None
        if judge and str(judge.get("champion") or "")[:8] != rid:
            judge = None
        return exposure_of(self.card_info(arm["catalog"], rid), judge)


# ============================================================================== the legs: what the registries say, what the cards prove

def same_pool_legs(legs: list) -> list:
    """The legs whose champion lives in the SAME catalog as one of its incumbents (a sibling card of one campaign: both were tested on the same 2025 window before the passport picked the champion)."""
    return sorted(l["sym"] for l in legs if any(i["catalog"] == l["champion"]["catalog"] for i in l["incumbents"]))


def legs_data(env) -> dict:
    t215, t187 = env.registry(T215_LIST), env.registry(T187_LIST)
    dates = {"t215": env.mtime(T215_LIST), "t187": env.mtime(T187_LIST)}
    legs, excluded = build_legs(t215, t187, dates)
    no_pred = [e["sym"] for e in excluded if e["sym"] in TAPES and any("no previous champion" in w for w in e["why"])]
    return {"legs": legs, "excluded": excluded, "dates": dates, "no_pred": no_pred, "same_pool": same_pool_legs(legs)}


def arm_view(env, rec: dict, champ_cfg: dict) -> dict:
    """The facts of one arm: its card (created, on disk), the unseen-window proof, and for an incumbent the number of config fields that differ from the champion's."""
    info = env.card_info(rec["catalog"], rec["run_id"])
    ex = env.exposure(rec)
    ndiff = None
    if info is not None and rec.get("role") != "champion":
        patch, probs = incumbent_patch(champ_cfg, info.get("config"))
        ndiff = (len(patch), len(clean_cfg(info.get("config"))), probs)
    return {"info": info, "ex": ex, "ndiff": ndiff}


def window_text(ex: dict) -> str:
    if not ex["windows"]:
        return "no window recorded"
    return "; ".join("%s..%s" % w for w in ex["windows"][:6]) + ((" (+%d more)" % (len(ex["windows"]) - 6)) if len(ex["windows"]) > 6 else "") + " [" + ", ".join(ex["sources"]) + "]"


def legs_lines(env, data: dict) -> list:
    """The legs table: for every symbol of the T215 registry whether it is a leg of this experiment and why not; for every leg the champion and its incumbents with dates, cards, config distance and the unseen-window proof."""
    L = ["REGISTRIES: T215 champions.json written %s; T187 champions.json written %s.  Incumbent = the previous champion of the leg by T187: PRIMARY V9_<SYM>_CONS, SECONDARY V8_<SYM>_CAP (never chosen by performance)." % (data["dates"]["t215"] or "?", data["dates"]["t187"] or "?"),
         "LEGS (a champion AND an incumbent AND a history tape on the farm): %s" % (", ".join(l["sym"] for l in data["legs"]) or "none"),
         "EXCLUDED: " + ("; ".join("%s (%s)" % (e["sym"], " + ".join(e["why"])) for e in data["excluded"]) or "none"), ""]
    for leg in data["legs"]:
        sym = leg["sym"]
        cfg = env.base_of(sym)
        c = leg["champion"]
        v = arm_view(env, c, cfg)
        L.append("LEG %s (%s pair)" % (sym, "proven" if leg["proven"] else "tape without parity proof"))
        L.append("  champion  %s/%s  (T215, dated %s from %s; card created %s; objective: %s)" % (c["catalog"], c["run_id"], c["dated"] or "?", c["dated_from"], (v["info"] or {}).get("created_at") or "card gone", c["objective"][:70]))
        L.append("            windows recorded: %s -> %s" % (window_text(v["ex"]), v["ex"]["status"]))
        for inc in leg["incumbents"]:
            w = arm_view(env, inc, cfg)
            if w["info"] is None:
                dist = "CARD GONE FROM DISK"
            elif w["ndiff"][2]:
                dist = "card on disk, NOT a patch over the champion: %s" % "; ".join(w["ndiff"][2])[:100]
            else:
                dist = "card on disk (created %s), config differs from the champion's in %d of %d fields" % (w["info"].get("created_at"), w["ndiff"][0], w["ndiff"][1])
            L.append("  incumbent %-9s %s/%s  (%s %s, score %s, dated %s from %s; %s)" % (inc["role"].upper(), inc["catalog"], inc["run_id"], inc["family"], inc["objective"], inc["score"], inc["dated"] or "?", inc["dated_from"], dist))
            L.append("            windows recorded: %s -> %s" % (window_text(w["ex"]), w["ex"]["status"]))
        L.append("")
    return L


def cmd_legs(env) -> int:
    for ln in legs_lines(env, legs_data(env)):
        env.out(ln)
    return 0


# ============================================================================== commands: plan, check-plan, cost, progress

def load_plan_file(path: str) -> list:
    return S1.load_plan(path)


def cmd_plan(env, write: str = None) -> int:
    data = legs_data(env)
    rows, notes, blocked = build_plan(env, data["legs"])
    env.out("[T-619i] plan: %s" % counts_text(rows))
    for n in notes:
        env.out("  note " + n)
    rep = lint_plan(rows, env)
    env.out("[T-619i] lint: %d problems, %d warnings, %d of %d jobs still to run; %d arms blocked by missing cards" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"], len(blocked)))
    for p in rep["problems"][:30]:
        env.out("  PROBLEM " + p)
    if not rows:
        env.out("[T-619i] the plan is EMPTY: no incumbent arm could be built (see the notes); nothing is written")
        return 1
    if write and not rep["problems"]:
        env.out("[T-619i] plan written: %s (sha256 %s)" % (rel(S1.write_plan(rows, write)), S1.file_sha(write)[:12]))
    return 1 if rep["problems"] else 0


def cmd_check_plan(env, path: str) -> int:
    rows = load_plan_file(path)
    rep = lint_plan(rows, env)
    env.out("[T-619i] plan %s (sha256 %s): %s" % (rel(path), S1.file_sha(path)[:12], counts_text(rows)))
    env.out("[T-619i] %d of %d jobs still to run" % (rep["to_run"], rep["n"]))
    for w in rep["warnings"]:
        env.out("  warning " + w)
    for p in rep["problems"][:40]:
        env.out("  PROBLEM " + p)
    env.out("[T-619i] lint: %d problems" % len(rep["problems"]))
    return 1 if rep["problems"] else 0


def cost_tables(env, rows: list, ghost: list) -> list:
    sec = lambda sym, era, route: env.doc_seconds("s1e" if route == "static" else "s1d", sym, "noop", era)           # noqa: E731
    return cost_lines(plan_cost(rows, sec), plan_cost(ghost, sec)) + where_lines()


def cmd_cost(env, plan_file: str = None) -> int:
    data = legs_data(env)
    rows_b, _notes, blocked = build_plan(env, data["legs"])
    rows = load_plan_file(plan_file) if plan_file else rows_b
    for ln in cost_tables(env, rows, ghost_rows(blocked, rows_b)):
        env.out(ln)
    return 0


def cmd_progress(env, path: str = PLAN_PATH) -> int:
    if not os.path.exists(path):
        env.out("[T-619i] no plan file %s" % rel(path))
        return 0
    rows = load_plan_file(path)
    jobs = env.plan_jobs(rows)
    n = sum(1 for j in jobs if env.written(j))
    env.out("[T-619i] %d of %d farm documents written (%s)" % (n, len(jobs), counts_text(rows)))
    return 0


# ============================================================================== launching

def cmd_launch(env, path: str, stage=None, era=None, dry: bool = False, wait_hours: float = 0.0, launcher=None) -> int:
    """t613_stage1.launch with the lint of this plan and its job maker: the memory gate first (70 GB MemAvailable), then the launcher, which refuses unless --check-code exits 0 and the lint is clean, sizes the fleet by memory and collects in chunks."""
    farm = env.get_farm()
    ok, gb = env.wait_for_memory(farm, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
    if not ok:
        env.out("[T-619i] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs; try again later or pass --wait-hours" % (_f(gb, "%.1f"), MIN_AVAIL_GB))
        return 3
    env.out("[T-619i] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, MIN_AVAIL_GB))
    return (launcher or S1.launch)(path, stage, era, farm=farm, dry=dry, hooks={"lint": lambda rows: lint_plan(rows, env), "make_jobs": env.plan_jobs})


# ============================================================================== the judged mini-run

PILOT_LEG = "GBPCHF"                              # the leg of the pilot T421_incumbent_history: the mini-run starts there, so that its numbers sit next to the pilot's
#: sections of a run document that must agree when two routes are the SAME run (the identity fields - catalog, run id, arm, patch - differ by design)
SAME_SECTIONS = ("ticks", "stop_out", "cycles_n", "riskoff_stats", "cycles_raw", "leg", "leg_min", "sides", "symbol", "window", "deposit")


def direct_twin(env, m1: dict) -> dict:
    """The parity twin of a patch-route row: the SAME incumbent through its OWN card (catalog and run id of the incumbent, arm incdir_<run id>, the no-op patch of the incumbent's own config), early adaptive.  Not a plan row: only the mini-run runs it."""
    inc = m1["incumbent"]
    info = env.card_info(inc["catalog"], inc["run_id"])
    cfg = (info or {}).get("config") or {}
    return S1.row(m1["sym"], m1["era"], "incdir_" + str(inc["run_id"])[:8], env.noop(cfg), False, SUB_I, KIND_I, lever="direct", route="adaptive", stage=0, champion=m1["champion"], control=None,
                  incumbent=dict(inc), role=inc["role"], direct={"catalog": inc["catalog"], "run_id": str(inc["run_id"])[:8]})


def pick_mini(env, rows: list) -> list:
    """[(tag, row, why)]: M1 the stage-1 early adaptive PRIMARY incumbent row of the pilot leg (the first leg of the stage when the plan has no GBPCHF), M2 its DIRECT-route twin (the same incumbent through its own card), M3 the first stage-3 early noop row
    (the champion of an extension pair, proven against the local noop document), M4 the PRIMARY incumbent row of the same extension leg, early.  Without an extension leg in the plan the mini-run is M1 and M2."""
    s1 = [r for r in rows if r.get("stage") == 1 and r.get("era") == "early" and r.get("lever") == "inc" and r.get("role") == "primary"]
    if not s1:
        raise SystemExit("[T-619i] the plan has no stage-1 early primary incumbent row")
    m1 = next((r for r in s1 if r["sym"] == PILOT_LEG), s1[0])
    out = [("M1", m1, "the PRIMARY incumbent of %s through the PATCH route (champion card + the fields in which the incumbent's card differs), early era, adaptive: the changed path" % m1["sym"]),
           ("M2", direct_twin(env, m1), "the SAME incumbent through its OWN card (the direct route): M1 must be the same run, cycle for cycle")]
    ext = [r for r in rows if r.get("stage") == 3 and r.get("era") == "early" and r.get("lever") == "noop"]
    if ext:
        m3 = ext[0]
        m4 = next((r for r in rows if r.get("stage") == 3 and r.get("era") == "early" and r.get("lever") == "inc" and r.get("role") == "primary" and r["sym"] == m3["sym"]), None)
        if m4 is None:
            raise SystemExit("[T-619i] the plan has a stage-3 noop row of %s but no primary incumbent row of it" % m3["sym"])
        out.append(("M3", m3, "the champion of the extension pair %s (noop, early, adaptive): bit-identical to the local noop document of logs/t485_hist/t514, or the pair's farm path is not proven" % m3["sym"]))
        out.append(("M4", m4, "the PRIMARY incumbent of %s through the patch route against M3" % m4["sym"]))
    return out


def lint_direct(row: dict, env) -> list:
    """Problems of the direct twin row: the incumbent's card is on disk, the arm name, the no-op patch of the incumbent's own config, the route (adaptive, early), the card named is the incumbent's own."""
    bad = []
    d = row.get("direct") or {}
    inc = row.get("incumbent") or {}
    info = env.card_info(d.get("catalog"), d.get("run_id")) if d else None
    if not d or info is None:
        return ["%s: the direct card %s/%s is not on disk" % (row.get("arm"), d.get("catalog"), d.get("run_id"))]
    if (d.get("catalog"), str(d.get("run_id"))[:8]) != (inc.get("catalog"), str(inc.get("run_id"))[:8]):
        bad.append("%s: the direct card is not the incumbent's own" % row.get("arm"))
    if row.get("arm") != "incdir_" + str(inc.get("run_id"))[:8]:
        bad.append("%s: the arm name of a direct twin is incdir_<run id>" % row.get("arm"))
    if row.get("config_patch") != env.noop(info.get("config") or {}):
        bad.append("%s: the patch of a direct twin is the no-op patch of the incumbent's own config" % row.get("arm"))
    if row.get("static") or row.get("route") != "adaptive" or row.get("sub") != SUB_I:
        bad.append("%s: a direct twin is an adaptive-route row of the adaptive sub" % row.get("arm"))
    return bad


def share_of(d: dict) -> float:
    return d["n_differ"] / float(max(d["n_a"], d["n_b"], 1))


def cycle_stats(a: list, b: list) -> dict:
    """Cycles compared by position (canonical JSON): S1.cycle_diff plus the share of positions that differ (over the longer list)."""
    d = S1.cycle_diff(a, b)
    d["share"] = share_of(d)
    return d


def differing_sections(a: dict, b: dict) -> list:
    """The sections of SAME_SECTIONS in which two run documents differ (canonical JSON)."""
    return [k for k in SAME_SECTIONS if W.canon(a.get(k)) != W.canon(b.get(k))]


def expected_card(row: dict) -> str:
    """'catalog/run_id8' of the card a row's job runs on: the champion's for a patch-route row, the incumbent's own for a direct twin."""
    d = row.get("direct")
    return ("%s/%s" % (d["catalog"], str(d["run_id"])[:8])) if d else row["champion"]


def judge_mini(tag: str, row: dict, doc, meta, mode: str, ref_doc=None, ref_label: str = "", base_cfg=None, inc_cfg=None, parity=None) -> dict:
    """The verdict of one mini job BY NUMBER.  Always: the document exists, its config_patch is the asked one (every field of an incumbent patch HELD), it ran on the card the row names, the route and the driver are the asked ones, and for an incumbent
    row champion config + the document's patch REBUILDS the incumbent's config.  mode 'arm': its cycles differ from the reference's in at least MINI_MIN_DIFF of the positions (the changed path fired); mode 'same': it is the reference's run
    (no section of SAME_SECTIONS differs); mode 'parity': bit-identical to the local document (T14.compare_docs)."""
    j = {"tag": tag, "sym": row["sym"], "era": row["era"], "arm": row["arm"], "kind": row["lever"], "ok": False, "lines": [], "fail": []}
    if doc is None:
        j["fail"].append("no farm document")
        return j
    patch, _arm = W.effective_patch(row["config_patch"], row["arm"], row.get("static"))
    doc_patch = doc.get("config_patch") or {}
    if W.canon(doc_patch) != W.canon(patch):
        j["fail"].append("the document's config_patch differs from the asked one")
    held = [f for f in sorted(row["config_patch"]) if doc_patch.get(f) == row["config_patch"][f]]
    notheld = [f for f in sorted(row["config_patch"]) if f not in held]
    j["lines"].append("    patch fields HELD %d of %d%s" % (len(held), len(row["config_patch"]), ("; NOT HELD: " + ", ".join(notheld[:6])) if notheld else ""))
    for f in notheld:
        j["fail"].append("%s: asked %s, the document holds %s" % (f, row["config_patch"][f], doc_patch.get(f)))
    want = expected_card(row)
    got = "%s/%s" % (doc.get("catalog"), str(doc.get("run_id"))[:8])
    if got != want:
        j["fail"].append("the document ran on %s, the row names %s" % (got, want))
    j["lines"].append("    card of the run %s (asked %s)" % (got, want))
    if row["lever"] == "inc" and base_cfg is not None and inc_cfg is not None:
        rebuilt = clean_cfg(dict(base_cfg, **doc_patch))
        same = rebuilt == clean_cfg(inc_cfg)
        j["lines"].append("    champion config + the document's patch rebuilds the incumbent's config: %s" % ("yes" if same else "NO"))
        if not same:
            j["fail"].append("champion config + the document's patch is not the incumbent's config")
    j["n365"] = sum(1 for c in doc.get("cycles_raw") or [] if (c.get("lifetime_hours") or 0) / 24.0 >= T.HANG_DAYS)
    j["hang_free"] = j["n365"] == 0
    m = meta or {}
    j["wall_s"], j["maxrss_mb"], j["run_s"] = m.get("wall_s"), m.get("maxrss_mb"), doc.get("seconds")
    j["static_ok"] = bool(doc.get("static")) == bool(row.get("static")) and doc.get("driver") == ("interleaved" if row.get("interleaved") else "per_side")
    if not j["static_ok"]:
        j["fail"].append("static / driver of the document (%s / %s) is not the asked (%s / per_side)" % (doc.get("static"), doc.get("driver"), bool(row.get("static"))))
    if mode == "parity":
        if parity is None:
            j["fail"].append("the local reference document is not available: the pair's farm path is not proven")
        else:
            j["identical"] = bool(parity["identical"])
            j["lines"].append("    parity with the local document: %s; cycles local %d / farm %d; whole-document digest local %s / farm %s" % (
                "BIT-IDENTICAL" if parity["identical"] else "DIFFERENT", parity["n_cycles"][0], parity["n_cycles"][1], parity["whole"]["local"], parity["whole"]["farm"]))
            if not parity["identical"]:
                fc = parity.get("first_cycle")
                j["fail"].append("not bit-identical to the local document" + ((" (first differing cycle %d)" % fc["index"]) if fc else ""))
    elif ref_doc is None:
        j["lines"].append("    reference %s: not available" % ref_label)
        j["fail"].append("the reference document is not available")
    elif mode == "same":
        diff = differing_sections(doc, ref_doc)
        d = cycle_stats(doc.get("cycles_raw") or [], ref_doc.get("cycles_raw") or [])
        j["diff"], j["sections_differ"] = d, diff
        j["lines"].append("    against %s: %d cycles here, %d there, %d positions differ; sections that differ: %s" % (ref_label, d["n_a"], d["n_b"], d["n_differ"], ", ".join(diff) or "none"))
        if diff or d["n_differ"]:
            j["fail"].append("not the same run as %s (sections that differ: %s; %d positions)" % (ref_label, ", ".join(diff) or "none", d["n_differ"]))
    else:
        d = cycle_stats(doc.get("cycles_raw") or [], ref_doc.get("cycles_raw") or [])
        j["diff"] = d
        j["lines"].append("    against %s: %d cycles here, %d there, %d positions differ (%.2f percent), first at %s" % (ref_label, d["n_a"], d["n_b"], d["n_differ"], 100.0 * d["share"], d["first"]))
        if d["share"] < MINI_MIN_DIFF:
            j["fail"].append("the cycles are the reference's in %.2f percent of the positions (< %.0f percent differ): the changed path did not fire" % (100.0 * (1.0 - d["share"]), 100.0 * MINI_MIN_DIFF))
    j["ok"] = not j["fail"]
    return j


def word_pass(j) -> str:
    return "not run" if j is None else ("PASS" if j["ok"] else "FAIL")


def item(i: int, text: str, hit, value: str, alts=None) -> dict:
    return S1.item(i, text, hit, value, alts)


PRED_TEXT = dict((i, t) for i, _p, t in PRED)


def mini80(by: dict, info: dict):
    """(80): all four jobs pass the judge, M1 and M2 are the same run, M1 differs from its champion control and M4 from M3 in at least 1 percent (the judge's own bar), M3 is bit-identical to the local noop document, the farm core equals the local one and is
    the predicted one.  None while a job is missing."""
    need = [by.get(t) for t in ("M1", "M2", "M3", "M4")]
    if any(x is None for x in need) or info.get("core_equal") is None:
        return None
    m1, m2, m3, m4 = need
    return bool(all(x["ok"] for x in need) and m2.get("sections_differ") == [] and m2["diff"]["n_differ"] == 0 and m1["diff"]["share"] >= MINI_MIN_DIFF and m4["diff"]["share"] >= MINI_MIN_DIFF
                and m3.get("identical") is True and info["core_equal"] is True)


def scored_mini_items(results: list, info: dict) -> list:
    """Prediction (80) scored by its own text; (81)-(89) wait for the full plan."""
    by = dict((r["tag"], r) for r in results)
    it = item(80, PRED_TEXT[80], mini80(by, info), "M1 %s, M2 %s, M3 %s, M4 %s; M2 against M1: %s positions differ; M1 against its control %s of positions; M4 against M3 %s; M3 bit-identical to the local noop: %s; core equal and predicted: %s" % (
        word_pass(by.get("M1")), word_pass(by.get("M2")), word_pass(by.get("M3")), word_pass(by.get("M4")), (by.get("M2") or {}).get("diff", {}).get("n_differ", "n/a"),
        _f((by.get("M1") or {}).get("diff", {}).get("share"), "%.4f"), _f((by.get("M4") or {}).get("diff", {}).get("share"), "%.4f"), (by.get("M3") or {}).get("identical", "n/a"), info.get("core_equal", "n/a")))
    return ["PREDICTIONS SCORED BY THEIR TEXT (the mini-run can score (80); (81)-(89) need the full plan):",
            "  (%d) %s: %s -- %s" % (it["id"], S1.word(it["hit"]), it["text"], it["value"])]


def tree_or_na(env) -> str:
    try:
        return env.tree_fn()
    except Exception:                                                       # noqa: BLE001 - the digest is context in the report
        return "n/a"


def render_mini(results: list, info: dict, numbers: list, caveats: list) -> str:
    L = ["T-619 INCUMBENTS: THE JUDGED MINI-RUN (4 jobs on the history path, early era, adaptive route; one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_incumbents.py --mini` from the plan %s (sha256 %s), the farm documents logs/t614_farm_pool/{s1d,%s}, the local noop documents of logs/t485_hist/t514 and the cards of run_catalog; "
         "script md5 %s; farm code tree digest %s (check-code exit %s); predictions: the block below, written %s BEFORE any job." % (PROV, info["when"], rel(PLAN_PATH), info["plan_sha"], SUB_I, info["md5"], info["tree"], info["check_rc"], PRED_STAMP), ""]
    if info.get("plain"):
        L += ["IN PLAIN WORDS (RU, written by the builder after the numbers; every guess is marked)", info["plain"].rstrip(), ""]
    L += prediction_lines()
    L.append("")
    for r in results:
        L.append("%s %s  %s %s  arm %s  -- %s: %s" % (r["tag"], r["kind"], r["sym"], r["era"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        for f in r["fail"]:
            L.append("    FAIL: " + f)
        L.append("    MemAvailable at the start: %s" % _f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation (the job was finished by an earlier one)"))
        if "n365" in r:
            L.append("    baskets of 365 days or more: %d (hang-free %s); farm wall %s s, run %s s, peak memory (ru_maxrss) %s MB" % (r["n365"], "yes" if r["hang_free"] else "no", r.get("wall_s"), r.get("run_s"), r.get("maxrss_mb")))
        L += r["lines"]
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"))
    L.append("  " + info["core"])
    L.append("")
    L.append("THE NUMBERS OF THE MINI JOBS (a reading of the path, not a verdict: one leg and one era each; the champion's and the incumbent's yearly ratios of a cell are the pair the full plan judges):")
    L += numbers
    L.append("")
    L += scored_mini_items(results, info)
    L.append("")
    L += caveats
    return "\n".join(L) + "\n"


def cmd_mini(env, dry: bool = False, report_only: bool = False, wait_hours: float = MINI_WAIT_H) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(env, dry, report_only, wait_hours)


def doc_path_of(row: dict) -> str:
    patch, arm = W.effective_patch(row["config_patch"], row["arm"], row.get("static"))
    d0, d1 = T14.era_window(row["era"])
    return T14.farm_doc_path(row["sub"], row["sym"], arm, d0, d1)


def control_path_of(row: dict) -> str:
    ctl = row["control"]
    d0, d1 = T14.era_window(row["era"])
    return T14.farm_doc_path(ctl["sub"], row["sym"], ctl["arm"], d0, d1)


def _cmd_mini_impl(env, dry: bool, report_only: bool, wait_hours: float) -> int:
    out = env.out
    if not os.path.exists(PLAN_PATH):
        raise SystemExit("[T-619i] the plan file %s is missing: run --plan --write %s first" % (rel(PLAN_PATH), rel(PLAN_PATH)))
    rows = load_plan_file(PLAN_PATH)
    plan_sha = S1.file_sha(PLAN_PATH)[:12]
    picked = pick_mini(env, rows)
    plan_rows = [r for _t, r, _w in picked if not r.get("direct")]
    rep = lint_plan(plan_rows, env)
    probs = list(rep["problems"])
    for _t, r, _w in picked:
        if r.get("direct"):
            probs += lint_direct(r, env)
    out("[T-619i] mini-run: %s; lint %d problems; plan sha256 %s" % (", ".join("%s %s %s %s" % (t, r["lever"], r["sym"], r["arm"]) for t, r, _w in picked), len(probs), plan_sha))
    for p in probs:
        out("  PROBLEM " + p)
    if probs:
        return 2
    if dry:
        for t, r, w in picked:
            out("  %s %s %s %s patch of %d fields -- %s" % (t, r["lever"], r["sym"], r["arm"], len(r["config_patch"]), w))
        return 0
    rc_code = "n/a (report-only)"
    farm = None
    rc_by_tag = []
    mem = {}
    if not report_only:
        if env.local_core() != EXPECT_CORE:
            out("[T-619i] REFUSED: the local core is %s, the documents are meant to be made on %s" % (env.local_core(), EXPECT_CORE))
            return 2
        rc_code = (env.check_code or T14.cmd_check_code)()
        if rc_code != 0:
            out("[T-619i] REFUSED: --check-code exited %s" % rc_code)
            return 2
        farm = env.get_farm()

        def run_job(r):
            return V.with_retry(lambda: env.run_job(r, out), sleep=env.sleep, out=out)

        def done(r):
            return bool(env.written(env.plan_jobs([r])[0]))
        rc_by_tag = V.mini_flow(picked, farm, run_job, lambda f: env.wait_for_memory(f, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=out), out=out, done_fn=done,
                                on_start=lambda t, g: V.merge_mem_state(STATE_PATH, plan_sha, {t: g}))
        mem = V.merge_mem_state(STATE_PATH, plan_sha, dict((t, g) for t, _rc, g in rc_by_tag))
    else:
        try:
            st = load_json(STATE_PATH)
            mem = dict(st.get("mem") or {}) if st.get("plan") == plan_sha else {}
        except (OSError, ValueError):
            mem = {}
    local_core = env.local_core()
    farm_core = None
    try:
        farm_core = env.farm_core(farm or env.get_farm())
    except Exception as e:                                                   # noqa: BLE001 - the report names a farm that cannot be asked
        out("[T-619i] the farm core could not be read (%s: %s)" % (type(e).__name__, str(e)[:100]))
    core_ok, core_text = V.core_line(local_core, farm_core)
    by_row = dict((t, r) for t, r, _w in picked)
    why = dict((t, w) for t, _r, w in picked)
    docs, results, numbers = {}, [], []
    for tag, r, _w in picked:
        docs[tag] = env.read_doc(doc_path_of(r))
    for tag, r, _w in picked:
        base = env.base_of(r["sym"])
        inc_cfg = (env.card_info(r["incumbent"]["catalog"], r["incumbent"]["run_id"]) or {}).get("config") if r.get("incumbent") else None
        meta = env.read_meta(doc_path_of(r))
        if tag == "M1":
            j = judge_mini(tag, r, docs[tag], meta, "arm", env.read_doc(control_path_of(r)), "the S1d champion control", base, inc_cfg)
        elif tag == "M2":
            j = judge_mini(tag, r, docs[tag], meta, "same", docs.get("M1"), "M1 (the patch route)", base, inc_cfg)
        elif tag == "M3":
            ld = env.local_doc(r["sym"], r["era"])
            pc = T14.compare_docs(ld, docs[tag]) if (ld is not None and docs[tag] is not None) else None
            j = judge_mini(tag, r, docs[tag], meta, "parity", None, "", base, None, pc)
        else:
            j = judge_mini(tag, r, docs[tag], meta, "arm", docs.get("M3"), "M3 (the champion of %s)" % r["sym"], base, inc_cfg)
        results.append(j)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": tree_or_na(env), "check_rc": rc_code, "plan_sha": plan_sha, "why": why, "mem": mem, "core": core_text,
            "core_equal": bool(core_ok and local_core == EXPECT_CORE)}
    for tag, ctl_tag in (("M1", None), ("M4", "M3")):
        r = by_row.get(tag)
        if r is None:
            continue
        base = env.base_of(r["sym"])
        fetch = env.unit_of or (lambda path, sym, era, b=base: S1.load_unit(path, sym, era, b, True, UNIT_DIR))
        cp = control_path_of(r) if ctl_tag is None else doc_path_of(by_row[ctl_tag])
        uc, ua = fetch(cp, r["sym"], r["era"]), fetch(doc_path_of(r), r["sym"], r["era"])
        numbers.append("  %s %s %s: the incumbent -> the champion is read in the full plan; here, %s against %s: %s" % (tag, r["sym"], r["era"], r["arm"], "its champion control" if ctl_tag is None else ctl_tag,
                                                                                                                         unit_line(ua, uc) if (uc is not None and ua is not None) else "a document is missing"))
    info["plain"] = env.read_text(os.path.join(LOG_DIR, "plain_mini_ru.txt"))
    text = render_mini(results, info, numbers, caveat_lines(None))
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    if report_only:
        return 0 if all(r["ok"] for r in results) else 1
    return V.mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== blocks of a window (half-years of the close date), pure

def block_label(iso: str) -> str:
    """'2022H2' for a close time '2022-09-03T10:00:00...': the calendar half-year of the date."""
    y, m = int(iso[0:4]), int(iso[5:7])
    return "%dH%d" % (y, 1 if m <= 6 else 2)


def closed_pairs(cycles) -> list:
    """[(close time to the second, profit)] of the closed cycles of a run document (cycles_raw)."""
    out = []
    for c in cycles or []:
        t = str(c.get("close_time") or "")[:19]
        if t and c.get("closed", True) and c.get("profit") is not None:
            out.append((t, float(c["profit"])))
    return out


def cut_pairs(pairs: list, a: int, b: int) -> list:
    """The (close time, profit) pairs whose close time lies in [a, b) epochs: the window cut of the money cell (t514.adjusted_leg cuts the cycles by their exact close time), so the blocks and the table add up to the same closed profit."""
    out = []
    for t, p in pairs:
        ep = S354._ep(t)
        if ep is not None and a <= ep < b:
            out.append((t, p))
    return out


def positions_in(cycles, a: int, b: int) -> int:
    """The positions opened by the closed cycles of the window: the sum of the levels of the closed cycles whose close time lies in [a, b) (a cycle of n levels is n positions; the 'trades' column counts cycles)."""
    n = 0
    for c in cycles or []:
        if not c.get("closed", True) or c.get("levels") is None:
            continue
        ep = S354._ep(c.get("close_time"))
        if ep is not None and a <= ep < b:
            n += int(c["levels"])
    return n


def doc_cycle_facts(path: str, era: str) -> tuple:
    """([(close time, profit)] cut to the era window, positions) of a run document."""
    cyc = T.read_doc(path).get("cycles_raw")
    a, b = T.window_epochs(era)
    return cut_pairs(closed_pairs(cyc), a, b), positions_in(cyc, a, b)


def block_deltas(arm: list, par: list) -> dict:
    """{half-year: closed profit of the arm - closed profit of the parent} over the cycles of the two lists."""
    out = {}
    for sign, rows in ((1.0, arm), (-1.0, par)):
        for t, p in rows:
            k = block_label(t)
            out[k] = out.get(k, 0.0) + sign * p
    return out


def fewest_blocks(deltas: dict, share: float = BLOCK_SHARE) -> tuple:
    """(n, covered, total): the fewest blocks, taken from the largest effect in the direction of the total, whose effects add to at least `share` of the total; (0, 0.0, 0.0) when the total is zero."""
    total = sum(deltas.values())
    if total == 0:
        return 0, 0.0, 0.0
    sgn = 1.0 if total > 0 else -1.0
    acc, n = 0.0, 0
    for _k, v in sorted(deltas.items(), key=lambda kv: (-sgn * kv[1], kv[0])):
        if sgn * v <= 0:
            break
        acc += v
        n += 1
        if sgn * acc >= share * abs(total) - EPS:
            break
    return n, acc, total


def first_block_share(deltas: dict, first: str):
    """The share of the total effect carried by the tape-start half-year `first` (None when the total is zero)."""
    total = sum(deltas.values())
    return None if total == 0 else deltas.get(first, 0.0) / total


# ============================================================================== cells: the incumbent (baseline) against the champion (arm), both from run documents

UNIT_KEYS = ("closed", "endmark", "income", "floor", "yearly", "trades", "n365", "stuck")


def unit_line(p: dict, a: dict) -> str:
    """One cell, baseline -> arm: closed profit and end mark as differences, income, floor, trades, baskets of 365 days or more, stuck days, the yearly ratio and its tie-band word."""
    word = T.tie_verdict(p.get("yearly"), a.get("yearly"))
    return "closed %.0f -> %.0f (%+.0f), end mark %+.0f, income %.0f -> %.0f, floor %.0f -> %.0f, trades %s -> %s, baskets %d -> %d, stuck days %.0f -> %.0f, yearly ratio %s -> %s (%s)" % (
        p["closed"], a["closed"], a["closed"] - p["closed"], a["endmark"] - p["endmark"], p["income"], a["income"], p["floor"], a["floor"], p["trades"], a["trades"], p["n365"], a["n365"], p["stuck"], a["stuck"],
        _f(p.get("yearly")), _f(a.get("yearly")), word)


def diff_word(champ: float, inc: float, higher_is_better: bool = True) -> str:
    """win / tie / loss of the champion's value against the incumbent's by the DIFFERENCE, tie band HALF_BAND of the larger absolute value (no ratio, so no ratio across a negative base); with higher_is_better False a LOWER value wins (the floor)."""
    tol = HALF_BAND * max(abs(champ), abs(inc))
    d = (champ - inc) if higher_is_better else (inc - champ)
    return "win" if d > tol + EPS else "loss" if -d > tol + EPS else "tie"


def cell_of(row: dict, p: dict, a: dict, blocks: dict, pos=None) -> dict:
    """A leg-era cell of a route.  p = the INCUMBENT's unit (the baseline), a = the CHAMPION's unit (the arm): word 'win' means the champion's yearly ratio beats the incumbent's beyond the tie band.  The income is a DIFFERENCE in two parts
    (closed profit, end mark); the floor is a ratio of the champion's to the incumbent's."""
    inc = row["incumbent"]
    return {"sym": row["sym"], "era": row["era"], "route": row["route"], "stage": row["stage"], "role": row["role"], "family": inc["family"], "inc": str(inc["run_id"])[:8],
            "word": T.tie_verdict(p.get("yearly"), a.get("yearly")), "p": dict((k, p.get(k)) for k in UNIT_KEYS), "a": dict((k, a.get(k)) for k in UNIT_KEYS),
            "d_closed": a["closed"] - p["closed"], "d_mark": a["endmark"] - p["endmark"], "d_income": a["income"] - p["income"],
            "floor_ratio": (a["floor"] / p["floor"]) if p["floor"] else None, "blocks": blocks,
            "pos_p": None if pos is None else pos[0], "pos_a": None if pos is None else pos[1],
            "neg_base": a["income"] < 0 and p["income"] < 0, "word_diff": diff_word(a["income"], p["income"])}


def doc_closed_pairs(path: str) -> list:
    return closed_pairs(T.read_doc(path).get("cycles_raw"))


def collect(env, rows: list) -> dict:
    """{cells, missing}: a cell for every inc row whose incumbent document and champion document (the control of the row) both exist."""
    cells, missing, seen, fseen = [], [], {}, {}
    for r in rows:
        if r.get("lever") != "inc":
            continue
        ip, cp = doc_path_of(r), control_path_of(r)
        base = env.base_of(r["sym"])
        fetch = env.unit_of or (lambda path, sym, era, b=base: S1.load_unit(path, sym, era, b, True, UNIT_DIR))
        for pth in (ip, cp):
            if pth not in seen:
                seen[pth] = fetch(pth, r["sym"], r["era"])
        ui, uc = seen[ip], seen[cp]
        if ui is None or uc is None:
            missing.append(r)
            continue
        if env.doc_cycles:
            cp_pairs, ip_pairs, pos = env.doc_cycles(cp), env.doc_cycles(ip), None
        else:
            facts = env.doc_facts or doc_cycle_facts
            for pth in (cp, ip):
                if (pth, r["era"]) not in fseen:
                    fseen[(pth, r["era"])] = facts(pth, r["era"])
            (cp_pairs, pos_c), (ip_pairs, pos_i) = fseen[(cp, r["era"])], fseen[(ip, r["era"])]
            pos = (pos_i, pos_c)
        cells.append(cell_of(r, ui, uc, block_deltas(cp_pairs, ip_pairs), pos))
    return {"cells": cells, "missing": missing}


def group(cells: list, role: str = "primary", route: str = "adaptive") -> list:
    return [c for c in cells if c["role"] == role and c["route"] == route]


def leg_word(words: list) -> str:
    """The word of a leg from its era words (champion against incumbent, tie band): PAYS (a win and no loss), NOT_PAY (a loss and no win), TIE (all ties), SPLIT (a win and a loss), PARTIAL (an era is missing)."""
    w = [x for x in words if x is not None]
    if len(w) < len(ERAS):
        return "PARTIAL"
    if "win" in w and "loss" in w:
        return "SPLIT"
    if "win" in w:
        return "PAYS"
    if "loss" in w:
        return "NOT_PAY"
    return "TIE"


def leg_word_table(cells_g: list) -> dict:
    by = {}
    for c in cells_g:
        by.setdefault(c["sym"], {})[c["era"]] = c["word"]
    return dict((s, leg_word([e.get(era) for era in ERAS])) for s, e in sorted(by.items()))


def thresholds(n: int) -> tuple:
    """(most PAYS legs that still means 'does not pay', fewest that means 'pays') for n legs scored: floor(0.45 n) and ceil(0.70 n) (7 legs: 3 and 5, the brief)."""
    return int(math.floor(NOT_PAY_FRAC * n + EPS)), int(math.ceil(PAYS_FRAC * n - EPS))


def route_family(words: dict) -> dict:
    """The family word of one route from the leg words: PER_LEG when fewer than N_MIN_LEGS legs are scored, else NOT_PAY / PAYS / SPLIT by the bars of thresholds()."""
    scored = dict((s, w) for s, w in words.items() if w != "PARTIAL")
    n = len(scored)
    pays = sum(1 for w in scored.values() if w == "PAYS")
    lo, hi = thresholds(n)
    if n < N_MIN_LEGS:
        v = "PER_LEG"
    elif pays <= lo:
        v = "NOT_PAY"
    elif pays >= hi:
        v = "PAYS"
    else:
        v = "SPLIT"
    return {"n": n, "pays": pays, "lo": lo, "hi": hi, "verdict": v, "words": scored}


def family_word(cells: list) -> tuple:
    """(word, adaptive, static): the family word needs BOTH routes to say the same thing; a route with fewer than N_MIN_LEGS legs makes it PER_LEG."""
    a = route_family(leg_word_table(group(cells, "primary", "adaptive")))
    s = route_family(leg_word_table(group(cells, "primary", "static")))
    if "PER_LEG" in (a["verdict"], s["verdict"]):
        w = "PER_LEG"
    elif a["verdict"] == s["verdict"]:
        w = a["verdict"]
    else:
        w = "SPLIT"
    return w, a, s


def min_sign_p(n: int):
    """The smallest two-sided p the sign test over n legs can give (all legs one sign): leg_or_law.sign_test on n equal signs; nan for fewer than 3 legs."""
    return LL.sign_test([1.0] * n)[2]


# ============================================================================== the predictions (81)-(89), scored by their own text

def p81(cells):
    g = group(cells)
    if not g:
        return None, "no scored primary adaptive cell"
    wins = sum(1 for c in g if c["word"] == "win")
    return le(wins, P81_FRAC * len(g)), "the champion won %d, tied %d, lost %d of %d cells (bar: won <= %.1f)" % (wins, sum(1 for c in g if c["word"] == "tie"), sum(1 for c in g if c["word"] == "loss"), len(g), P81_FRAC * len(g))


def p82(cells):
    g = [c for c in group(cells) if c["floor_ratio"] is not None]
    if not g:
        return None, "no scored primary adaptive cell"
    hi = sum(1 for c in g if c["floor_ratio"] > 1.0)
    return ge(hi, P82_FRAC * len(g)), "the champion's floor is above the incumbent's in %d of %d cells (bar >= %.1f)" % (hi, len(g), P82_FRAC * len(g))


def p83(cells):
    g = group(cells)
    if not g:
        return None, "no scored primary adaptive cell"
    more = sum(1 for c in g if c["a"]["trades"] > c["p"]["trades"])
    return ge(more, P83_FRAC * len(g)), "the champion trades more in %d of %d cells (bar >= %.1f)" % (more, len(g), P83_FRAC * len(g))


def p84(cells):
    lw = leg_word_table(group(cells))
    lw = dict((s, w) for s, w in lw.items() if w != "PARTIAL")
    if not lw:
        return None, "no leg scored on both eras"
    pays = sum(1 for w in lw.values() if w == "PAYS")
    return le(pays, P84_FRAC * len(lw)), "PAYS legs %d of %d scored (bar <= %.2f); words %s" % (pays, len(lw), P84_FRAC * len(lw), ", ".join("%s %s" % kv for kv in sorted(lw.items())))


def p85(cells):
    lw = dict((s, w) for s, w in leg_word_table(group(cells)).items() if w != "PARTIAL")
    if not lw:
        return None, "no leg scored on both eras"
    sp = sorted(s for s, w in lw.items() if w == "SPLIT")
    return bool(sp), "SPLIT legs: %s of %d scored" % (", ".join(sp) or "none", len(lw))


def p86(cells):
    a = dict(((c["sym"], c["era"]), c["word"]) for c in group(cells, "primary", "adaptive"))
    s = dict(((c["sym"], c["era"]), c["word"]) for c in group(cells, "primary", "static"))
    both = sorted(k for k in a if k in s)
    if not both:
        return None, "no cell has both routes"
    agree = sum(1 for k in both if a[k] == s[k])
    return ge(agree, P86_FRAC * len(both)), "the word agrees in %d of %d cells that have both routes (bar >= %.1f)" % (agree, len(both), P86_FRAC * len(both))


def p87(cells):
    p = dict(((c["sym"], c["era"]), c["word"]) for c in group(cells, "primary", "adaptive"))
    s = dict(((c["sym"], c["era"]), c["word"]) for c in group(cells, "secondary", "adaptive"))
    both = sorted(k for k in s if k in p)
    if not both:
        return None, "no V8 incumbent is scored"
    eq = [k for k in both if p[k] == s[k]]
    return len(eq) == len(both), "the word against V8 equals the word against V9 in %d of %d cells (%s)" % (len(eq), len(both), ", ".join("%s %s: V9 %s V8 %s" % (k[0], k[1], p[k], s[k]) for k in both))


def p88(cells):
    g = [c for c in group(cells) if c["sym"] == PILOT_LEG]
    if len(g) < len(ERAS):
        return None, "%s is not scored on both eras" % PILOT_LEG
    d = sum(c["d_income"] for c in g)
    return d > 0, "%s, champion minus V9 incumbent, closed + end mark summed over the two eras: %+.0f (closed %+.0f, end mark %+.0f)" % (PILOT_LEG, d, sum(c["d_closed"] for c in g), sum(c["d_mark"] for c in g))


def p89(cells):
    g = group(cells)
    if not g:
        return None, "no scored primary adaptive cell"
    ties = sum(1 for c in g if c["word"] == "tie")
    return ties <= P89_MAX, "%d tied cells of %d (bar <= %d)" % (ties, len(g), P89_MAX)


PRED_FNS = {81: p81, 82: p82, 83: p83, 84: p84, 85: p85, 86: p86, 87: p87, 88: p88, 89: p89}


def score_items(data: dict) -> list:
    """Predictions (81)-(89) by their text; an item is INCOMPLETE while a document of the plan is missing (its numbers are printed, its word is not HIT or MISS)."""
    items = []
    for i in sorted(PRED_FNS):
        hit, val = PRED_FNS[i](data["cells"])
        items.append(item(i, PRED_TEXT[i], hit, val, []))
    if data["missing"]:
        for it in items:
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (len(data["missing"]), S1.word(it["hit"])))
            it["incomplete"] = True
    return items


def per_leg_lines(cells: list) -> list:
    """The written per-leg probabilities beside what was observed (the PRIMARY adaptive cell of the leg, early | mid)."""
    L = []
    for s, (pe, pm) in PER_LEG.items():
        obs = dict((c["era"], c["word"]) for c in group(cells) if c["sym"] == s)
        L.append("  %-7s P(champion wins) early %.2f | mid %.2f; observed early %s | mid %s" % (s, pe, pm, obs.get("early", "not scored"), obs.get("mid", "not scored")))
    return L


# ============================================================================== tables, segments, leg or law, the pilot

#: the calendar years of the pilot that fall inside each era (the eras start on 2010-05-20 and 2015-01-20, the pilot's years on 1 January)
PILOT_YEARS = {"early": (2010, 2014), "mid": (2015, 2021)}


def pilot_era_sums(rows: dict, era: str, inc: str = "incumbent_v9"):
    """The pilot's clean-start years inside an era, champion against the incumbent: {years, champ, inc, trades: (champ, inc), won, lost} (income of liquidation per year, summed), or None without a pair of years."""
    lo, hi = PILOT_YEARS[era]
    pairs = [(rows.get("champion|%d" % y), rows.get("%s|%d" % (inc, y))) for y in range(lo, hi + 1)]
    pairs = [(a, b) for a, b in pairs if a and b]
    if not pairs:
        return None
    return {"years": len(pairs), "champ": sum(a["income"] for a, _b in pairs), "inc": sum(b["income"] for _a, b in pairs), "trades": (sum(int(a.get("trades") or 0) for a, _b in pairs), sum(int(b.get("trades") or 0) for _a, b in pairs)),
            "won": sum(1 for a, b in pairs if a["income"] > b["income"]), "lost": sum(1 for a, b in pairs if a["income"] < b["income"]), "span": (lo, hi)}


def table_lines(cells: list, role: str, route: str, pilot: dict = None) -> list:
    """The table of a role and route, the leg first and the era inside.  `pilot` (the rows of the pilot) adds, under the rows of the pilot leg of the PRIMARY adaptive table, the pilot's reference line of the same era."""
    cs = group(cells, role, route)
    L = ["TABLE  %s incumbents, %s route (the INCUMBENT -> the CHAMPION on the SAME window; the LEG first, the era inside; word = the champion's yearly ratio against the incumbent's on the tie band)" % (role, route),
         "  %-7s %-5s %-6s | %-22s | %-11s %-11s | %-17s | %-9s %-11s | %-9s %-9s | %-17s | %s" % ("leg", "era", "inc", "yearly ratio inc -> champ", "d closed", "d end mark", "floor inc -> champ", "trades", "positions", "baskets", "stuck d", "income inc -> champ", "word")]
    for c in sorted(cs, key=lambda c: (c["sym"], ERAS.index(c["era"]))):
        L.append("  %-7s %-5s %-6s | %9s -> %-10s | %+11.0f %+11.0f | %7.0f -> %-7.0f | %4s>%-4s %5s>%-5s | %3s>%-4s %4.0f>%-4.0f | %7.0f -> %-7.0f | %s%s" % (
            c["sym"], c["era"], c["inc"][:6], _f(c["p"]["yearly"]), _f(c["a"]["yearly"]), c["d_closed"], c["d_mark"], c["p"]["floor"], c["a"]["floor"], c["p"]["trades"], c["a"]["trades"],
            "n/a" if c.get("pos_p") is None else c["pos_p"], "n/a" if c.get("pos_a") is None else c["pos_a"], c["p"]["n365"], c["a"]["n365"],
            c["p"]["stuck"], c["a"]["stuck"], c["p"]["income"], c["a"]["income"], c["word"], ("  [both incomes negative: by the income difference %s]" % c["word_diff"]) if (c.get("neg_base") and c.get("word_diff") != c["word"]) else ""))
        ps = pilot_era_sums(pilot, c["era"]) if (pilot and role == "primary" and route == "adaptive" and c["sym"] == PILOT_LEG) else None
        if ps:
            L.append("    PILOT REFERENCE %s %s, clean-start calendar years %d-%d (%d years, NOT this window): income of liquidation champion %+.0f, V9 incumbent %+.0f, difference %+.0f; trades %d against %d; the champion won %d, lost %d years" % (
                c["sym"], c["era"], ps["span"][0], ps["span"][1], ps["years"], ps["champ"], ps["inc"], ps["champ"] - ps["inc"], ps["trades"][0], ps["trades"][1], ps["won"], ps["lost"]))
    if cs:
        L.append("  POOLED (reference only, one tape per leg and era): d closed %+.0f, d end mark %+.0f, floor %.0f -> %.0f, trades %d -> %d%s" % (
            sum(c["d_closed"] for c in cs), sum(c["d_mark"] for c in cs), sum(c["p"]["floor"] for c in cs), sum(c["a"]["floor"] for c in cs), sum(c["p"]["trades"] for c in cs), sum(c["a"]["trades"] for c in cs),
            (", positions %d -> %d" % (sum(c["pos_p"] for c in cs), sum(c["pos_a"] for c in cs))) if all(c.get("pos_p") is not None and c.get("pos_a") is not None for c in cs) else ""))
        lw = leg_word_table(cs)
        L.append("  LEG WORDS: " + ", ".join("%s %s" % kv for kv in sorted(lw.items())))
    return L


def swap_word(c: dict, word: str) -> dict:
    return dict(c, word=word)


def negbase_lines(cells: list) -> list:
    """The cells whose two incomes are both negative: the yearly ratio improves there when the champion's floor is the larger, so the word is read a second time by the income DIFFERENCE; the leg words and the PAYS count of each route are given under both."""
    L = []
    for role in ("primary", "secondary"):
        for route in ROUTES:
            cs = group(cells, role, route)
            neg = [c for c in cs if c.get("neg_base")]
            if not cs or not neg:
                continue
            alt = [swap_word(c, c["word_diff"] if c.get("neg_base") else c["word"]) for c in cs]
            w0, w1 = leg_word_table(cs), leg_word_table(alt)
            f0, f1 = route_family(w0), route_family(w1)
            L.append("  %s %s: %d cell(s) with BOTH incomes negative: %s" % (role, route, len(neg), "; ".join(
                "%s %s income %.0f -> %.0f, ratio word %s, income-difference word %s%s" % (c["sym"], c["era"], c["p"]["income"], c["a"]["income"], c["word"], c["word_diff"], "" if c["word"] == c["word_diff"] else " (CHANGES)") for c in sorted(neg, key=lambda c: (c["sym"], ERAS.index(c["era"]))))))
            L.append("      leg words written: %s | PAYS %d of %d -> %s" % (", ".join("%s %s" % kv for kv in sorted(w0.items())), f0["pays"], f0["n"], f0["verdict"]))
            L.append("      leg words with the income difference in those cells: %s | PAYS %d of %d -> %s" % (", ".join("%s %s" % kv for kv in sorted(w1.items())), f1["pays"], f1["n"], f1["verdict"]))
    return ["NEGATIVE-BASE CELLS (a ratio across a negative base is not a measurement; the written word stays the registered one, this is the second reading):"] + (L or ["  no cell has both incomes negative"])


HALVES = (("closed profit", "closed", True), ("end mark", "endmark", True), ("income (closed + end mark)", "income", True), ("floor (lower wins)", "floor", False))


def halves_lines(cells: list) -> list:
    """The written word is the yearly ratio (income over floor); this block reads each HALF alone, champion against incumbent, by the DIFFERENCE with the band HALF_BAND of the larger absolute value: cells won / tied / lost, the leg words and the PAYS count by the same bars.  A DIAGNOSTIC, not the written rule."""
    L = ["HALVES (a diagnostic, NOT the written rule: each half judged alone, champion against incumbent, win = better beyond %.0f percent of the larger absolute value; the written word is the yearly ratio, income over floor):" % (100 * HALF_BAND)]
    for role in ("primary", "secondary"):
        for route in ROUTES:
            cs = group(cells, role, route)
            if not cs:
                continue
            L.append("  %s incumbents, %s route (%d cells):" % (role, route, len(cs)))
            for label, key, hib in HALVES:
                ws = [swap_word(c, diff_word(c["a"][key], c["p"][key], hib)) for c in cs]
                w = [c["word"] for c in ws]
                lw = leg_word_table(ws)
                f = route_family(lw)
                L.append("    %-27s cells won %d / tied %d / lost %d | legs PAYS %d of %d (bars %d / %d) -> %s | %s" % (
                    label, w.count("win"), w.count("tie"), w.count("loss"), f["pays"], f["n"], f["lo"], f["hi"], f["verdict"], ", ".join("%s %s" % kv for kv in sorted(lw.items()))))
    return L


def segments_lines(cells: list, role: str = "primary", route: str = "adaptive") -> list:
    """Leave-one-leg-out of the won / lost counts, the era split, the tape-start half-year share of the closed-profit effect and the few blocks that carry it."""
    cs = group(cells, role, route)
    L = ["SEGMENTS of the %s %s cells (a few legs on a few price paths that share currencies: a count over cells is anti-conservative):" % (role, route)]
    if not cs:
        return L + ["  no cell"]
    legs = sorted({c["sym"] for c in cs})
    L.append("  leave-one-leg-out, champion won / lost on the tie band: all %d / %d; %s" % (sum(1 for c in cs if c["word"] == "win"), sum(1 for c in cs if c["word"] == "loss"),
                                                                                         "; ".join("without %s %d / %d" % (s, sum(1 for c in cs if c["sym"] != s and c["word"] == "win"), sum(1 for c in cs if c["sym"] != s and c["word"] == "loss")) for s in legs)))
    for era in ERAS:
        e = [c for c in cs if c["era"] == era]
        L.append("  era %-5s: won %d, tied %d, lost %d of %d; d closed %+.0f, d end mark %+.0f" % (era, sum(1 for c in e if c["word"] == "win"), sum(1 for c in e if c["word"] == "tie"), sum(1 for c in e if c["word"] == "loss"), len(e),
                                                                                              sum(c["d_closed"] for c in e), sum(c["d_mark"] for c in e)))
        blocks = {}
        for c in e:
            for k, v in c["blocks"].items():
                blocks[k] = blocks.get(k, 0.0) + v
        if blocks:
            first = min(blocks)
            L.append("             tape-start half-year %s carries %s of the closed-profit effect %+.0f" % (first, _f(first_block_share(blocks, first), "%.2f"), sum(blocks.values())))
    pooled = {}
    for c in cs:
        for k, v in c["blocks"].items():
            pooled[(c["era"], k)] = pooled.get((c["era"], k), 0.0) + v
    n, _acc, tot = fewest_blocks(pooled)
    if tot:
        top = sorted(pooled.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:5]
        L.append("  the fewest (era, half-year) blocks that add to %d percent of the pooled closed-profit effect %+.0f: %d (%s)" % (int(100 * BLOCK_SHARE), tot, n, ", ".join("%s %s %+.0f" % (k[0], k[1], v) for k, v in top)))
    return L


def leg_effects(cells_g: list) -> dict:
    """Per leg: the change of the yearly ratio (champion - incumbent) summed over the eras that have both numbers; a leg missing an era is left out (its effect is not comparable)."""
    by = {}
    for c in cells_g:
        if c["p"]["yearly"] is not None and c["a"]["yearly"] is not None:
            by.setdefault(c["sym"], {})[c["era"]] = c["a"]["yearly"] - c["p"]["yearly"]
    return dict((s, sum(e.values())) for s, e in by.items() if len(e) == len(ERAS))


def leg_or_law_lines(cells: list) -> list:
    L = ["LEG OR LAW (scripts/leg_or_law.py; the effect of a leg = the change of the yearly ratio, champion minus incumbent, summed over the two eras; material from %.2f points):" % MATERIAL]
    rows_ll = []
    for role in ("primary", "secondary"):
        for route in ROUTES:
            eff = leg_effects(group(cells, role, route))
            if not eff:
                continue
            pmin = min_sign_p(len(eff))
            L.append("  %-9s %-8s %s; the smallest p a sign test over %d legs can give: %s" % (role, route, ", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items())), len(eff), "n/a (fewer than 3 legs)" if pmin != pmin else "%.4f" % pmin))
            rows_ll.append(LL.judge(eff, material=MATERIAL, name="champ-inc %s %s" % (role, route)))
    if rows_ll:
        L.append(LL.render(rows_ll))
    else:
        L.append("  no leg has both eras scored")
    return L


def pilot_lines(rows: dict) -> list:
    """The pilot cell of the same leg (docs/reports/T421_incumbent_history.json: clean-start calendar years 2008-2021, deposit 90000, the pilot's money rule) cut at the era years: a REFERENCE, not a cell of the table."""
    if not rows:
        return ["PILOT REFERENCE: %s is not available" % rel(PILOT_JSON)]
    years = sorted({int(k.split("|")[1]) for k in rows})
    blocks = (("2008-2009 (outside both eras)", [y for y in years if y <= 2009]), ("2010-2014 (the years of the early era)", [y for y in years if 2010 <= y <= 2014]),
              ("2015-2021 (the years of the mid era)", [y for y in years if 2015 <= y <= 2021]), ("2008-2021 (all)", years))
    L = ["PILOT REFERENCE (%s, %s: clean-start CALENDAR YEARS, deposit 90000, income of liquidation per year; NOT comparable cell for cell with the era cells - another start rule, another money rule - but the same leg and the same objects):" % (PILOT_LEG, rel(PILOT_JSON))]
    for inc in ("incumbent_v9", "incumbent_v8"):
        for name, ys in blocks:
            pairs = [(rows.get("champion|%d" % y), rows.get("%s|%d" % (inc, y))) for y in ys]
            pairs = [(a, b) for a, b in pairs if a and b]
            if not pairs:
                continue
            won = sum(1 for a, b in pairs if a["income"] > b["income"])
            lost = sum(1 for a, b in pairs if a["income"] < b["income"])
            L.append("  champion against %-12s %-40s: %2d years, income won %d lost %d tied %d; sum %+.0f against %+.0f (difference %+.0f); trades %d against %d" % (
                inc, name, len(pairs), won, lost, len(pairs) - won - lost, sum(a["income"] for a, _b in pairs), sum(b["income"] for _a, b in pairs), sum(a["income"] - b["income"] for a, b in pairs),
                sum(int(a.get("trades") or 0) for a, _b in pairs), sum(int(b.get("trades") or 0) for _a, b in pairs)))
    return L


# ============================================================================== the decision, the caveats

DECISION_TEXT = {
    "PER_LEG": "NO FAMILY WORD: fewer than %d legs are scored on a route; read the legs one by one (the table and the leg words above).  " % N_MIN_LEGS + BORDER + ": the sign test over so few legs cannot reach 0.05; "
               "restore the missing incumbent cards (see the caveats) before spending more machine time on the question.  The machine time of the champion campaigns stays as it is until then.",
    "NOT_PAY": "SELECTION DOES NOT PAY on the unseen window (both routes): the champion campaigns that re-select a leg's geometry stop; their machine time goes to levers acting on a MEASURED property of the leg's own tape (hang-free rules, the step lever, "
               "T-616) judged per leg, to the clean pairs of the census T-495 and to stress runs of the incumbents on the eras; a new campaign only where scripts/rank_signal.py allows ranking, with the random-subset control.",
    "PAYS": "SELECTION PAYS on the unseen window (both routes): the campaign machinery stays and is pointed first at the legs still held by a T187 nominal champion; rank_signal is re-measured on the eras (an antisignal of the half-split would then be a property of the half, not of the machine).",
    "SPLIT": "SPLIT: the routes disagree or the count is between the bars; read per leg with scripts/leg_or_law.py, no family verdict, the machine time stays as it is.",
}


def decision_lines(cells: list) -> list:
    w, a, s = family_word(cells)
    L = ["DECISION (the rules written with the predictions): family word %s" % w,
         "  adaptive: %d legs scored, PAYS %d, bars %d (does not pay) / %d (pays) -> %s; words %s" % (a["n"], a["pays"], a["lo"], a["hi"], a["verdict"], ", ".join("%s %s" % kv for kv in sorted(a["words"].items())) or "none"),
         "  static:   %d legs scored, PAYS %d, bars %d / %d -> %s; words %s" % (s["n"], s["pays"], s["lo"], s["hi"], s["verdict"], ", ".join("%s %s" % kv for kv in sorted(s["words"].items())) or "none"),
         "  " + DECISION_TEXT[w]]
    return L


def caveat_lines(ctx) -> list:
    """The typed caveats (CLAUDE.md): a DEBT names the task that owns its cure, a limit of the corpus carries the typed words.  ctx = {'gone': [...names of incumbent cards gone from disk...], 'legs': [...]} or None."""
    ctx = ctx or {}
    gone = ctx.get("gone")
    L = ["CAVEATS (each typed: a DEBT with its owning task, or the typed words of a limit of the corpus):"]
    if gone:
        L.append("  DEBT %s: %d incumbent cards are gone from disk (%s): their arms are NOT in the plan.  Cure = a copy of the cards (a backup of run_catalog, the farm: `ssh worker@192.0.2.40 'find /home/worker /data /data2 -name \"*<run id>*\"'`), then rebuild the plan; the cards cannot be recomputed here." % (
            OWNER, len(gone), "; ".join(gone[:12]) + ("; ..." if len(gone) > 12 else "")))
    L += [
        "  DEBT %s: the patch route (champion card + the fields in which the incumbent differs) is proven against the DIRECT route of the incumbent's own card on ONE incumbent (M1 against M2, GBPCHF early, adaptive); every other arm rests on the lint identity (champion config + patch IS the incumbent's config, checked for every row).  If M1 and M2 differ, no document of this plan may be read." % OWNER,
        "  DEBT %s: the farm path of the STATIC route has no local twin on the era windows (logs/t485_hist holds no static champion document for 2010-2022), so no static farm document of this plan is put next to a local one; the ADAPTIVE route is cured: the farm champion documents of all 6 legs and both eras are engine-identical with the local no-op documents of logs/t485_hist/t514 in 12 of 12 leg-eras (7 bit-identical as whole documents, 5 equal in every section but the metadata key 'driver' that the older local documents lack: docs/reports/T619_incumbents_reader_recount.txt section 2b)." % OWNER,
        ("  %s: the T187 registry holds NO V8 (SECONDARY) entry for %s: nothing is gone there and no restoration cures it; the V8 reading exists only for %s." % (BORDER, ", ".join(ctx["no_v8"]), ", ".join(ctx.get("v8") or []) or "no leg")) if ctx.get("no_v8") else
        ("  DEBT %s: the V8 (SECONDARY) reading exists only for %s." % (OWNER, ", ".join(ctx["v8"]) or "no leg")) if ctx.get("v8") is not None and ctx.get("no_v8") is None else
        ("  DEBT %s: the V8 (SECONDARY) reading rests on the legs whose V8 card is still on disk." % OWNER) if ctx.get("v8") is None else
        ("  the V8 (SECONDARY) reading exists for %s, every leg of the plan has a V8 entry in the T187 registry." % ", ".join(ctx["v8"])),
        ("  DEBT %s: the V8 (SECONDARY) cards of %s are in the T187 registry and gone from disk: their V8 arms are NOT in the plan." % (OWNER, ", ".join(ctx["v8_gone"]))) if ctx.get("v8_gone") else "",
        "  %s: the incumbent was selected on 2025-01..2025-06 by consistent_income / capped_income, the champion on 2022-06..2026-07 by income/floor with a passport: the comparison is 'the registry's previous champion against the current one', which includes the wider window and the different objective - it is not an ablation of the search algorithm." % BORDER,
        "  DEBT %s: the END MARK omits the swap of the open baskets: the hourly floating_close carries no swap (scripts/t399_gross_summary.py:201-203), the profit of the open cycles at the tape end does, and it is the larger in size the older the basket.  The reading with the tape-end liquidation of the open cycles next to the hourly end mark, and the leg words with the swap gap added, are TABLE B and the 'with the swap gap' lines of docs/reports/T619_padarm_score.txt (scripts/t619_padarm.py); this report is the hourly reading, its end marks of the long hangs are understated." % OWNER,
        "  DEBT %s: the eras carry the Dukascopy tape WITHOUT the book's spread pad (spread_pad_pips is 0.0 in all 16 cards; the pad arm of T-414 is named in scripts/run_fixed_pass.py) and without the Robo ECN cost world the selection windows had: an edge that lives in the cost world cannot show here, and a champion tuned to a cost world is judged in another.  The pad arm of these cells is an ordinary farm stream and has its own instrument, scripts/t619_padarm.py (docs/reports/T619_padarm_score.txt, FINDINGS T-619.11): this report is the pad-0.0 reading, read the pad arms next to it.  Evidence on pads: T-470.1, T-414.1, T-491.3 (on the 2022-2026 overlap the Dukascopy tape's own spread is WIDER than the book tape's)." % OWNER,
        "  %s: a few legs, two eras each, on tapes that share currencies and dates (the two eras of one leg share a tape): a count over cells is anti-conservative; the verdict word per leg effect vector is leg_or_law, and a count is a reference." % BORDER,
        "  %s: %s have a champion and a history tape but no previous champion (T187 never held them): nothing can be judged on them, and no run can cure it." % (BORDER, ", ".join(ctx["no_pred"]) if ctx.get("no_pred") else "the legs that T187 never held"),
        "  %s: one previous champion per leg and family - there is no distribution of 'what an earlier pick does' to read the champion against; a loss to the incumbent is one comparison, not a rate." % BORDER]
    if ctx.get("same_pool"):
        L.append("  %s: for %s the champion is a card of the SAME catalog as its incumbent (a sibling of one campaign: both were tested on the same 2025 window, and the passport on 2022-2026 then picked the champion): the pair measures the passport re-pick inside one campaign pool, not a second campaign." % (BORDER, ", ".join(ctx["same_pool"])))
    L = [x for x in L if x]
    return L


def render_score(items: list, data: dict, rows: list, pilot: dict, info: dict, ctx) -> str:
    cells = data["cells"]
    L = ["T-619 INCUMBENTS AGAINST CHAMPIONS ON THE HISTORY ERAS (T-421), SCORED",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_incumbents.py --score` from the farm documents logs/t614_farm_pool/{s1d,s1e,%s,%s}, the plan %s (sha256 %s) and the pilot %s; script md5 %s; predictions: the block below, written %s BEFORE any new number." % (
             PROV, info["when"], SUB_I, SUB_IS, rel(PLAN_PATH), info["plan_sha"], rel(PILOT_JSON), info["md5"], PRED_STAMP), ""]
    for role in ("primary", "secondary"):
        for route in ROUTES:
            if group(cells, role, route):
                L += table_lines(cells, role, route, pilot)
                L.append("")
    L += negbase_lines(cells)
    L.append("")
    L += halves_lines(cells)
    L.append("")
    L += pilot_lines(pilot)
    L.append("")
    L += leg_or_law_lines(cells)
    L.append("")
    for role, route in (("primary", "adaptive"), ("primary", "static")):
        L += segments_lines(cells, role, route)
        L.append("")
    L.append("PREDICTIONS SCORED BY THEIR TEXT:")
    for it in items:
        L.append("  (%d) %s -- %s" % (it["id"], S1.word(it["hit"], bool(it.get("incomplete"))), it["text"]))
        L.append("      p=%.2f; %s" % (dict((i, p) for i, p, _t in PRED)[it["id"]], it["value"]))
        for a in it["alts"]:
            L.append("      " + a)
    L.append("PER LEG (written probabilities beside the observed words):")
    L += per_leg_lines(cells)
    L.append("")
    L += decision_lines(cells)
    L.append("")
    L += caveat_lines(ctx)
    if data["missing"]:
        L.append("")
        L.append("MISSING DOCUMENTS (%d): %s" % (len(data["missing"]), ", ".join("%s %s %s %s" % (r["sym"], r["era"], r["route"], r["arm"]) for r in data["missing"][:12])))
    return "\n".join(L) + "\n"


def cmd_score(env, write: str = None) -> int:
    if not os.path.exists(PLAN_PATH):
        raise SystemExit("[T-619i] the plan file %s is missing" % rel(PLAN_PATH))
    rows = load_plan_file(PLAN_PATH)
    data = collect(env, rows)
    items = score_items(data)
    ldata = legs_data(env)
    _r, _n, blocked = build_plan(env, ldata["legs"])
    ctx = {"gone": sorted({"%s %s/%s" % (b["sym"], b["incumbent"]["catalog"], b["incumbent"]["run_id"]) for b in blocked}), "no_pred": ldata["no_pred"], "same_pool": ldata["same_pool"],
           "v8": sorted({r["sym"] for r in rows if r["lever"] == "inc" and r["role"] == "secondary"}),
           "no_v8": sorted(l["sym"] for l in ldata["legs"] if not any(i.get("role") == "secondary" for i in l["incumbents"])),
           "v8_gone": sorted({b["sym"] for b in blocked if (b.get("incumbent") or {}).get("role") == "secondary"})}
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": S1.file_sha(PLAN_PATH)[:12], "md5": script_md5()}
    text = render_score(items, data, rows, env.pilot_fn(), info, ctx)
    path = write or SCORE_REPORT
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== the design report (--design): everything in it is produced by this code from the registries, the cards and the farm documents

#: the paragraph for the operator, written by the builder AFTER the numbers; the figures are filled in by code (a placeholder per number), every guess is marked
PLAIN_RU = (
    "Что проверяем и зачем. Кампании подбора выбирают для каждой ноги чемпиона по доход/пол. Задача T-421 спрашивает прямо: окупается ли вся эта машина отбора, или прежний чемпион той же ноги, "
    "которого никто не переподбирал, ведёт себя не хуже? Судить надо на окне, которого не видел ни один из двух. Такое окно есть: старые годы 2010-2022 на ленте Dukascopy. По записям в карточках и в реестре судей "
    "оба отбирались только после мая 2022 (чемпион на 2022-2026, прежний на пяти месяцах 2025 и на окнах суда 2023-2025): самое раннее окно в записях начинается %(first)s, а эпохи кончаются 2022-05-01.\n"
    "Кого сравниваем. Прежний чемпион - не тот, кого выбрали мы по результату, а тот, кто записан в реестре T187 на конец августа (основной - V9, запасной - V8). У ног %(no_pred)s прежнего чемпиона не было, "
    "им сравнивать не с кем. Всего ног с чемпионом, прежним чемпионом и лентой на ферме - %(n_all)d.\n"
    "Что нашли плохого. Из %(n_inc)d прежних чемпионов этих ног на диске остались карточки только у %(n_have)d, ещё %(n_gone)d карточек стёрты (ДОГАДКА: при очистке диска C: в октябре; в журнале причина не записана). "
    "Без карточки нельзя собрать руку: нужен её конфиг. Поэтому сейчас сравнение возможно на %(n_now)d ногах из %(n_all)d, а ответ 'для всей машины отбора' на трёх ногах дать нельзя: знаковый критерий на трёх ногах не может "
    "опуститься ниже p=%(p3)s (на шести ногах - p=%(p6)s). Если карточки удастся вернуть (копия в архиве или на ферме - проверить одной командой find, она приведена в отчёте), ног станет шесть и ответ станет возможен.\n"
    "Что построено. Один прибор: ноги, проверка 'окно не видели' по записям, сборка руки (карточка чемпиона плюс разница полей с прежним), проверка плана, цена, судимый мини-прогон на четыре задания (в нём прежний чемпион GBPCHF "
    "считается двумя путями и должен выйти цикл в цикл), запуск и разбор. Документы чемпионов для проверенных пар плана (%(reuse_pairs)s) уже лежат на ферме (S1d и S1e): %(reuse)d документов, на них не тратится ни одного задания. "
    "Остаётся %(jobs)d заданий (%(wh).1f рабочих часа, около %(wall).1f часа стенных), одним потоком, потому что потолок - память фермы.\n"
    "Чего ждём (ДОГАДКА, вероятности - мои ощущения, записаны до счёта): чемпион выигрывает у прежнего не больше чем в половине ячеек (%(p81)d%%), его пол чаще выше (%(p82)d%%), сделок у него больше (%(p83)d%%). Правила решения записаны "
    "заранее: 'не окупается' - машина переподбора геометрии останавливается, время уходит на рычаги по измеренным свойствам ленты ноги и на чистые пары переписи; 'окупается' - машина остаётся; 'раскол' - читать по ногам. "
    "Пока ног меньше четырёх, семейного слова нет вообще.\n"
    "Границы, которые не лечатся прогоном: старые годы - лента без надбавки книги, другой мир издержек, чем у окна отбора; прежний и нынешний чемпион отбирались на окнах разной длины и по разным целям, так что это сравнение "
    "'прежний реестровый чемпион против нынешнего', а не чистая проверка алгоритма поиска; ноги делят валюты и даты, поэтому счёт по ячейкам не опора, опора - слово по ноге.")


def plain_text(ctx: dict) -> str:
    return PLAIN_RU % ctx


def design_data(env) -> dict:
    ld = legs_data(env)
    rows, notes, blocked = build_plan(env, ld["legs"])
    rep = lint_plan(rows, env)
    ghost = ghost_rows(blocked, rows)
    sec = lambda sym, era, route: env.doc_seconds("s1e" if route == "static" else "s1d", sym, "noop", era)           # noqa: E731
    arms = {}
    firsts = []
    for leg in ld["legs"]:
        for rec in [leg["champion"]] + leg["incumbents"]:
            ex = env.exposure(rec)
            arms[(leg["sym"], rec["role"], rec["catalog"], rec["run_id"])] = ex
            if ex["first"]:
                firsts.append(ex["first"])
    n_inc = sum(len(l["incumbents"]) for l in ld["legs"])
    gone = sorted({"%s %s/%s" % (b["sym"], b["incumbent"]["catalog"], b["incumbent"]["run_id"]) for b in blocked})
    have_legs = sorted({r["sym"] for r in rows if r["lever"] == "inc" and r["role"] == "primary"})
    all_legs = sorted(l["sym"] for l in ld["legs"] if any(i["role"] == "primary" for i in l["incumbents"]))
    cur, gh = plan_cost(rows, sec), plan_cost(ghost, sec)
    ru = reuse_counts(rows, env.exists)
    return {"ld": ld, "rows": rows, "notes": notes, "blocked": blocked, "rep": rep, "ghost": ghost, "cur": cur, "gh": gh, "arms": arms, "n_inc": n_inc, "gone": gone, "have_legs": have_legs, "all_legs": all_legs,
            "reuse": ru, "first": min(firsts) if firsts else "n/a", "sec": sec,
            "champ_docs": dict((sub_, sum(1 for sym in PROVEN for era in ERAS if env.exists(T14.farm_doc_path(sub_, sym, "noop", *T14.era_window(era))))) for sub_ in ("s1d", "s1e")),
            "same_pool": ld["same_pool"],
            "reuse_pairs": sorted({r["sym"] for r in rows if r["lever"] == "inc" and (r.get("control") or {}).get("sub") in ("s1d", "s1e")}),
            "v8": sorted({r["sym"] for r in rows if r["lever"] == "inc" and r["role"] == "secondary"}),
            "no_v8": sorted(l["sym"] for l in ld["legs"] if not any(i.get("role") == "secondary" for i in l["incumbents"])),
            "v8_gone": sorted({b["sym"] for b in blocked if (b.get("incumbent") or {}).get("role") == "secondary"}),
            "archive": sorted({b["incumbent"]["catalog"] for b in blocked if env.exists(os.path.join(ARCHIVE_DIR, b["incumbent"]["catalog"])) or env.exists(os.path.join(ROOT, "run_catalog", b["incumbent"]["catalog"]))})}


def plain_ctx(d: dict) -> dict:
    return {"first": d["first"], "n_all": len(d["all_legs"]), "n_inc": d["n_inc"], "n_gone": len(d["gone"]), "n_have": d["n_inc"] - len(d["gone"]), "n_now": len(d["have_legs"]),
            "p3": _f(min_sign_p(3), "%.2f"), "p6": _f(min_sign_p(6), "%.3f"), "reuse": d["reuse"]["exist"], "reuse_pairs": ", ".join(d["reuse_pairs"]) or "нет",
            "no_pred": ", ".join(d["ld"]["no_pred"]) or "нет таких", "p81": int(round(100 * PROB[81])), "p82": int(round(100 * PROB[82])), "p83": int(round(100 * PROB[83])), "jobs": d["rep"]["n"], "wh": sum(c["worker_s"] for c in d["cur"]) / 3600.0, "wall": sum(c["wall_s"] for c in d["cur"]) / 3600.0}


def accept_lines(d: dict) -> list:
    """The four points of the accept of T-421 against this design, each with the figure the code found."""
    ld = d["ld"]
    seen = [k for k, ex in d["arms"].items() if ex["status"] != "unseen"]
    return ["THE ACCEPT OF T-421 AGAINST THIS DESIGN",
            "  1. THE JUDGING WINDOW WAS SEEN BY NEITHER: %d arms of %d legs checked against the two eras (early %s..%s, mid %s..%s) by the periods recorded in their cards and by the T159_V2_JUDGE record of their family; arms not proven unseen: %s; "
            "the earliest window start in any record is %s." % (len(d["arms"]), len(ld["legs"]), *T14.era_window("early"), *T14.era_window("mid"), ("; ".join("%s %s %s/%s" % k for k in seen) or "none"), d["first"]),
            "  2. THE INCUMBENT IS DEFINED MECHANICALLY: the T187 entry V9_<SYM>_CONS (primary) / V8_<SYM>_CAP (secondary) of the leg, dated by the registry file (%s) and by its card; legs without such an entry are listed as excluded, never given a chosen incumbent." % (ld["dates"]["t187"] or "?"),
            "  3. THE JUDGMENT IS PAIRED PER LEG AND CARRIES TRADES: the same leg, era, route and window for both objects; closed profit and end mark as differences, floor, trades, baskets of 365 days or more and stuck days as columns; the word per leg by leg_or_law; segments every time.",
            "  4. THE ANSWER IS GIVEN DIRECTLY, INCLUDING 'THE MACHINE DOES NOT PAY' AND WHAT TO DO WITH THE MACHINE TIME: the decision rules above (family word needs at least %d legs on a route; with fewer the answer is per leg and the debt is named)." % N_MIN_LEGS]


def command_lines() -> list:
    pl = rel(PLAN_PATH)
    return ["COMMANDS FOR THE DUTY SESSION (one farm stream at a time - memory is the ceiling; first make sure that no chain of the T-619 family is running on the farm):",
            "  python -X utf8 scripts/t614_farm_hist.py --check-code                                          # must exit 0 (the farm code equals this tree)",
            "  python -X utf8 scripts/t619_incumbents.py --plan --write %s                  # builds the plan and lints it; refuses to write a plan with a problem" % pl,
            "  python -X utf8 scripts/t619_incumbents.py --check-plan %s" % pl,
            "  python -X utf8 scripts/t619_incumbents.py --mini --dry                                          # the four jobs of the judged mini-run, nothing is sent",
            "  python -X utf8 scripts/t619_incumbents.py --mini --wait-hours 6                                 # THE JUDGED MINI-RUN: M1 GBPCHF V9 patch route, M2 the same incumbent through its own card, M3 EURUSD champion control, M4 EURUSD V9; "
            "docs/reports/T619_incumbents_mini.txt must show 4 of 4 PASS, M2 against M1 0 positions differ, M3 BIT-IDENTICAL to the local noop document, M1 and M4 at least 1 percent of positions different from their references, core 41c36b9f on both sides",
            "  python -X utf8 scripts/t619_incumbents.py --launch %s --stage 1 --wait-hours 6   # then --stage 2, 3, 4 (resume by key; each group waits for MemAvailable >= 70 GB)" % pl,
            "  python -X utf8 scripts/t619_incumbents.py --progress",
            "  python -X utf8 scripts/t619_incumbents.py --score                                               # docs/reports/T619_incumbents_score.txt: tables, segments, leg_or_law, predictions (81)-(89), the decision"]


def registry_sentence(d: dict) -> str:
    return ("T-421 / T-619 P5 (26.10.2026): scripts/t619_incumbents.py builds the clean comparison of the T215 champion against its mechanically defined incumbent (the T187 V9 entry, V8 as the second reading) on the history eras 2010-2022 "
            "(%d legs possible, %d with the incumbent's card on disk: %s; %d jobs on the farm in one stream, %d champion documents reused from S1d / S1e); predictions (80)-(89) and the decision rules are in docs/reports/T619_incumbents_design.txt; "
            "DEBT %s: %d incumbent cards are gone from disk, restoring them is the cure that makes a family answer possible." % (
                len(d["all_legs"]), len(d["have_legs"]), ", ".join(d["have_legs"]) or "none", d["rep"]["n"], d["reuse"]["exist"], OWNER, len(d["gone"])))


def design_lines(env, d: dict) -> list:
    ld = d["ld"]
    L = ["T-619 P5 / T-421: THE INCUMBENTS AGAINST THE CHAMPIONS ON THE HISTORY ERAS - THE DESIGN (legs, arms, unseen-window proof, plan, cost, predictions, decision rules)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_incumbents.py --design` from run_catalog/T215_CHAMPIONS/champions.json (written %s), run_catalog/T187_CHAMPIONS/champions.json (written %s), the cards of run_catalog, "
         "run_catalog/T159_V2_JUDGE, the farm documents logs/t614_farm_pool/{s1d,s1e}, the tape manifest logs/t614_tapes_manifest.json and the pilot %s; no engine, no farm, no ssh; script md5 %s." % (
             PROV, time.strftime("%d.%m.%Y %H:%M"), ld["dates"]["t215"] or "?", ld["dates"]["t187"] or "?", rel(PILOT_JSON), script_md5()), ""]
    L += accept_lines(d)
    L.append("")
    L.append("1. THE LEGS, THE PAIRS AND THE PROOF THAT THE ERAS ARE UNSEEN")
    L += legs_lines(env, ld)
    L.append("2. THE DEBT: INCUMBENT CARDS GONE FROM DISK (%d)" % len(d["gone"]))
    L.append("  " + ("; ".join(d["gone"]) if d["gone"] else "none"))
    L.append("  The pilot of 28.09 still ran V8_GBPCHF_CAP a8c8cf92.  Searched by this run: run_catalog/<catalog> and %s/<catalog> for each gone catalog - found: %s.  run_catalog/T159_V2_JUDGE/<catalog>/champion.json keeps the run id and the selection window, never the config." % (ARCHIVE_DIR.replace(os.sep, "/"), ", ".join(d["archive"]) or "none"))
    L.append("  Cause: not recorded (ДОГАДКА: the disk clean-up of C: in October).  Cure options for the duty session: (a) `ssh worker@192.0.2.40 'find /home/worker /data /data2 -name \"*<run id>*\" 2>/dev/null | head'` for the run ids above (one call), (b) ask the operator for a backup of run_catalog, (c) nothing: the plan then covers %s only." % (", ".join(d["have_legs"]) or "no leg"))
    L.append("")
    L.append("3. THE PLAN (stage 1 adaptive proven pairs, stage 2 their static twins, stage 3 / 4 the extension pairs EURUSD / NZDUSD with noop rows of their own): %s" % counts_text(d["rows"]))
    for n in d["notes"]:
        L.append("  note " + n)
    L.append("  lint: %d problems, %d warnings, %d of %d jobs still to run (the rest have a farm document)" % (len(d["rep"]["problems"]), len(d["rep"]["warnings"]), d["rep"]["to_run"], d["rep"]["n"]))
    for p in d["rep"]["problems"][:20]:
        L.append("  PROBLEM " + p)
    ru = d["reuse"]
    L.append("  REUSE OF THE CHAMPION'S DOCUMENTS: %d leg-era-route cells need a champion document; %d are S1d / S1e noop controls (adaptive %d, static %d; %d of them on disk, each holding the champion of today on the right route - checked by the lint) and cost NO job; %d are noop rows of this plan." % (
        ru["cells"], ru["reused"], ru["by_sub"]["s1d"], ru["by_sub"]["s1e"], ru["exist"], ru["own"]))
    L.append("  The champion documents that exist for the seven proven pairs: S1d noop documents on disk: %d of %d, S1e: %d of %d; the plan reads %d of them (the proven legs whose incumbent cards are gone wait for them)." % (
        d["champ_docs"]["s1d"], len(PROVEN) * len(ERAS), d["champ_docs"]["s1e"], len(PROVEN) * len(ERAS), ru["exist"]))
    L.append("  ARM = champion card + a config_patch of the fields in which the incumbent differs (the fields count is in the legs table); the lint proves champion config + patch IS the incumbent's config for every row; the mini-run proves the route against the incumbent's own card.")
    L.append("")
    L.append("4. " + "THE COST")
    L += cost_lines(d["cur"], d["gh"])
    L += where_lines()
    L.append("  MEMORY FLEET: early jobs are priced %d MB (fleet %d of the 188 GB), mid jobs %d MB (fleet %d); ONE stream, stage after stage; the launcher waits for MemAvailable >= %.0f GB before each group." % (
        T14.default_est_mb("2010-05-20", "2014-12-01"), FLEET_CAP["early"], T14.default_est_mb("2015-01-20", "2022-05-01"), FLEET_CAP["mid"], MIN_AVAIL_GB))
    early_s = [c["longest_s"] for c in d["cur"] if c["era"] == "early"]
    L.append("  The mini-run is four early jobs (the measured seconds of the early champion documents put the longest at %s s), one at a time." % (_f(max(early_s), "%.0f") if early_s else "n/a"))
    L.append("")
    L.append("5. THE EVIDENCE THE DESIGN CAN BUY: %d legs have a primary incumbent card on disk (%s), %d legs would have one if the gone cards came back (%s).  The smallest p a sign test over n legs can give: n=3 %s, n=4 %s, n=5 %s, n=6 %s; "
             "a family word needs at least %d legs on a route (the table and the words per leg are the answer below that)." % (len(d["have_legs"]), ", ".join(d["have_legs"]) or "none", len(d["all_legs"]), ", ".join(d["all_legs"]),
                                                                                                                              *[_f(min_sign_p(n), "%.4f") for n in (3, 4, 5, 6)], N_MIN_LEGS))
    L.append("")
    L.append("6. THE PILOT CELL OF THE SAME LEG (a reference for the reader of the predictions; read before they were written)")
    L += pilot_lines(env.pilot_fn())
    L.append("")
    L += command_lines()
    L.append("")
    L += prediction_lines()
    L.append("")
    L += caveat_lines({"gone": d["gone"], "v8": d["v8"], "no_v8": d["no_v8"], "v8_gone": d["v8_gone"], "no_pred": ld["no_pred"], "same_pool": d["same_pool"]})
    L.append("")
    L.append("REGISTRY SENTENCE FOR THE DUTY SESSION (docs/tasks.yaml T-421, a new field):")
    L.append("  " + registry_sentence(d))
    L.append("")
    L.append("IN PLAIN WORDS (RU, written by the builder AFTER the numbers; the figures are filled in by the code, every guess is marked)")
    L.append(plain_text(plain_ctx(d)))
    return L


def cmd_design(env, write: str = DESIGN_REPORT) -> int:
    d = design_data(env)
    text = "\n".join(design_lines(env, d)) + "\n"
    with io.open(write, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 1 if d["rep"]["problems"] else 0


# ============================================================================== self-test (starts no process, touches no repository file, calls no engine and no farm)

def _st_icfg(**kw) -> dict:
    c = {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 20, "take_proffit_base_pips_buy": 5, "take_proffit_base_pips_sell": 6, "max_spread": 50, "use_adx_gate": True, "lots_base_buy": 0.01}
    c.update(kw)
    return c


def _st_info(cfg: dict, periods, created="2026-08-31T10:00:00+00:00") -> dict:
    return {"path": "run_catalog/x", "created_at": created, "config": cfg, "periods": [list(p) for p in periods], "direction": "BS", "broker": "B", "n_runs": len(periods)}


_JW = [["2023-12-01", "2024-03-01"], ["2024-12-01", "2025-03-01"], ["2025-01-01", "2025-06-01"]]


def _st_fixture() -> dict:
    def e(sym, cat, rid, upd=None, stamped=None):
        d = {"symbol": sym, "catalog": cat, "run_id": rid, "objective": "passport lab-4y + income/floor"}
        if upd:
            d["updated"] = upd
        if stamped:
            d["realmoney"] = {"stamped": stamped}
        return d

    def t(cat, rid, obj="consistent_income", score=1000.0):
        return {"catalog": cat, "family": cat, "objective": obj, "run_id": rid, "score": score}
    t215 = [e("GBPCHF", "T215_PASSPORT_GBPCHF", "ac949a15", "2026-09-06 02:21"), e("EURCAD", "V9_EURCAD_CONS", "402c713f", None, "2026-09-06 13:29"), e("EURUSD", "T215_PASSPORT_EURUSD", "6942bdb4", "2026-09-05 22:45"),
            e("NZDUSD", "T215_PASSPORT_NZDUSD", "b9557d17", "2026-09-06 03:53"), e("AUDCAD", "T215_PASSPORT_AUDCAD", "90ca23f6", "2026-09-05 23:44"), e("GBPCAD", "T215_PASSPORT_GBPCAD", "332e5752", "2026-09-16 23:43"),
            e("CADJPY", "T215_PASSPORT_CADJPY_s7", "91df2499", "2026-09-06 10:21"), e("USDJPY", "T215_PASSPORT_USDJPY", "93db825a", "2026-09-17 00:29"), e("USDCAD", "T215_PASSPORT_USDCAD", "f30b7270", "2026-09-06 04:19")]
    t187 = [t("V9_GBPCHF_CONS", "ea97d832"), t("V8_GBPCHF_CAP", "a8c8cf92", "capped_income"), t("V9_EURCAD_CONS", "53b10f8c"), t("V8_EURCAD_CAP", "4b2b889a", "capped_income"), t("V9_EURUSD_CONS", "da7a88f3"),
            t("V8_EURUSD_CAP", "fa792d92", "capped_income"), t("V9_NZDUSD_CONS", "dbeebeda"), t("V9_AUDCAD_CONS", "a0e160be"), t("V9_CADJPY_CONS", "cc53451b"), t("V9_USDCAD_CONS", "f30b7270"),
            t("V11_EURCAD_CONS_EXITS", "f6976e06")]
    champ_p = [["2022-06-01", "2026-07-15"]]
    inc_p = [["2025-01-01", "2025-06-01"]]
    infos = {("T215_PASSPORT_GBPCHF", "ac949a15"): _st_info(_st_icfg(), champ_p), ("V9_EURCAD_CONS", "402c713f"): _st_info(_st_icfg(), champ_p + inc_p), ("T215_PASSPORT_EURUSD", "6942bdb4"): _st_info(_st_icfg(), champ_p),
             ("T215_PASSPORT_NZDUSD", "b9557d17"): _st_info(_st_icfg(), champ_p), ("T215_PASSPORT_AUDCAD", "90ca23f6"): _st_info(_st_icfg(), champ_p),
             ("V9_GBPCHF_CONS", "ea97d832"): _st_info(_st_icfg(grid_step_base_pips_buy=42, take_proffit_base_pips_sell=30), inc_p), ("V9_EURCAD_CONS", "53b10f8c"): _st_info(_st_icfg(grid_step_base_pips_buy=11), inc_p),
             ("V9_EURUSD_CONS", "da7a88f3"): _st_info(_st_icfg(grid_step_base_pips_sell=33, lots_base_buy=0.02, use_adx_gate=True), inc_p), ("V8_EURUSD_CAP", "fa792d92"): _st_info(_st_icfg(take_proffit_base_pips_buy=9), inc_p),
             ("V9_CADJPY_CONS", "cc53451b"): _st_info(_st_icfg(grid_step_base_pips_buy=3), inc_p)}
    judge = dict((cat, {"champion": rid, "windows": [tuple(w) for w in _JW], "n_runs": 3}) for cat, rid in
                 (("V9_GBPCHF_CONS", "ea97d832"), ("V8_GBPCHF_CAP", "a8c8cf92"), ("V9_EURCAD_CONS", "53b10f8c"), ("V8_EURCAD_CAP", "4b2b889a"), ("V9_EURUSD_CONS", "da7a88f3"), ("V8_EURUSD_CAP", "fa792d92"),
                  ("V9_NZDUSD_CONS", "dbeebeda"), ("V9_AUDCAD_CONS", "a0e160be")))
    ref = dict((s, (c, r + "00000000")) for s, c, r in (("GBPCHF", "T215_PASSPORT_GBPCHF", "ac949a15"), ("EURCAD", "V9_EURCAD_CONS", "402c713f"), ("EURUSD", "T215_PASSPORT_EURUSD", "6942bdb4"),
                                                         ("NZDUSD", "T215_PASSPORT_NZDUSD", "b9557d17"), ("AUDCAD", "T215_PASSPORT_AUDCAD", "90ca23f6")))
    return {"t215": t215, "t187": t187, "infos": infos, "judge": judge, "ref": ref}


def _st_stub_jobs(rows):
    out = []
    for r in rows:
        patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        d0, d1 = T14.era_window(r["era"])
        out.append({"key": "%s__%s_%s_%s" % (r["sub"], r["sym"], arm, d0), "sym": r["sym"], "d0": d0, "d1": d1, "est_mb": 14964, "catalog": "C", "run_id": "r", "arm": arm, "config_patch": patch, "static": bool(r.get("static"))})
    return out


def _st_env(done=(), missing_tape=(), exists=None, heads=None, infos=None, judge=None, **over):
    f = _st_fixture()
    if infos is not None:
        f["infos"] = infos
    if judge is not None:
        f["judge"] = judge
    syms = TAPES
    man = {"files": dict(("f_%s_%s" % (s, e), {"verified": s not in missing_tape}) for s in syms for e in ("2010-05-20", "2015-01-20"))}

    def head(p):
        sym = os.path.basename(p).split("_")[0]
        c, r = f["ref"][sym]
        return {"catalog": c, "run_id": r[:8], "static": "/s1e/" in p.replace(os.sep, "/"), "driver": "per_side", "swap": "on"}
    kw = dict(registry_fn=lambda p: f["t215"] if p == T215_LIST else f["t187"], mtime_fn=lambda p: "2026-09-21 21:11" if p == T215_LIST else "2026-09-02 07:52",
              card_info_fn=lambda c, r: f["infos"].get((c, str(r)[:8])), judge_fn=lambda c: f["judge"].get(c), base_of=lambda s: _st_icfg(), champion_ref=lambda s: f["ref"][s],
              noop=lambda cfg: {"max_spread": cfg.get("max_spread", 50)}, problems=lambda s, c: [], exists=exists or (lambda p: True), plan_jobs=_st_stub_jobs,
              files_of=lambda j: [{"rel": "f_%s_%s" % (j["sym"], j["d0"])}],
              check_tapes=lambda files, m: sorted({e["rel"] for fl in files for e in fl if not (m["files"].get(e["rel"]) or {}).get("verified")}), manifest=lambda: man,
              written=lambda j: j["key"] in done, doc_head=heads or head, doc_seconds=lambda sub, sym, arm, era: {"early": 150.0, "mid": 300.0}[era] if sym == "GBPCHF" else None, out=lambda m: None)
    kw.update(over)
    return Env(**kw), f


def _st_probs(rep) -> str:
    return " | ".join(rep["problems"])


def _st_registry(check, near) -> None:
    check(fam_of({"catalog": "V9_GBPCHF_CONS"}) == ("GBPCHF", "V9", "primary") and fam_of({"catalog": "V8_AUDCAD_CAP"}) == ("AUDCAD", "V8", "secondary"), "fam_of: V9 is primary, V8 secondary")
    check(fam_of({"catalog": "V11_EURCAD_CONS_EXITS"}) is None and fam_of({"catalog": "V9_GBPCHF_CAP"}) is None and fam_of({"catalog": "V8_GBPCHF_CONS"}) is None and fam_of({"catalog": "V9_gbpchf_CONS"}) is None
          and fam_of({"catalog": "XV9_GBPCHF_CONS"}) is None and fam_of({"catalog": "V9_GBPCHF_CONSX"}) is None and fam_of({}) is None and fam_of(None) is None, "fam_of: any other catalog is not a previous champion")
    c = champion_record({"catalog": "CAT", "run_id": "abcdef0123456789", "objective": "obj", "updated": "U", "realmoney": {"stamped": "S"}}, "F")
    check(c == {"catalog": "CAT", "run_id": "abcdef01", "objective": "obj", "role": "champion", "family": "T215", "dated": "U", "dated_from": "updated"}, "champion_record: the entry's update time wins, the run id has 8 characters")
    check(champion_record({"catalog": "CAT", "run_id": "x1", "realmoney": {"stamped": "S"}}, "F")["dated"] == "S" and champion_record({"catalog": "CAT", "run_id": "x1", "realmoney": {"stamped": "S"}}, "F")["dated_from"] == "realmoney.stamped", "champion_record: then the real-money stamp")
    check(champion_record({"catalog": "CAT", "run_id": "x1"}, "F")["dated"] == "F" and champion_record({"catalog": "CAT", "run_id": "x1"}, "F")["dated_from"] == "registry file" and champion_record({}, "F")["run_id"] == "" and champion_record({}, "F")["catalog"] == "", "champion_record: then the date of the registry file; an empty entry names nothing")
    i = incumbent_record({"catalog": "V9_X_CONS", "run_id": "0123456789ab", "objective": "o", "score": 3.5}, "V9", "primary", "D")
    check(i == {"catalog": "V9_X_CONS", "run_id": "01234567", "objective": "o", "score": 3.5, "role": "primary", "family": "V9", "dated": "D", "dated_from": "registry file"}, "incumbent_record: fields, 8-character run id")
    fx = _st_fixture()
    legs, excl = build_legs(fx["t215"], fx["t187"], {"t215": "d215", "t187": "d187"})
    check([l["sym"] for l in legs] == ["AUDCAD", "EURCAD", "EURUSD", "GBPCHF", "NZDUSD"], "build_legs: the legs are sorted and need a champion, an incumbent and a tape: %s" % [l["sym"] for l in legs])
    ex = dict((e["sym"], e) for e in excl)
    check(sorted(ex) == ["CADJPY", "GBPCAD", "USDCAD", "USDJPY"], "build_legs: the others are excluded: %s" % sorted(ex))
    check(ex["CADJPY"]["why"] == ["no history tape on the farm"] and len(ex["GBPCAD"]["why"]) == 1 and "no previous champion" in ex["GBPCAD"]["why"][0] and "no previous champion" in ex["USDCAD"]["why"][0], "build_legs: the reason is named (no tape / no previous champion; an entry that IS the champion is no incumbent)")
    check(not any(i["run_id"] == "f30b7270" for l in legs for i in l["incumbents"]), "build_legs: the champion's own run id is never an incumbent")
    g = dict((l["sym"], l) for l in legs)
    check([(i["family"], i["role"], i["run_id"]) for i in g["GBPCHF"]["incumbents"]] == [("V9", "primary", "ea97d832"), ("V8", "secondary", "a8c8cf92")], "build_legs: the incumbents are ordered primary (V9) first")
    check([i["family"] for i in g["NZDUSD"]["incumbents"]] == ["V9"] and g["EURCAD"]["champion"]["dated"] == "2026-09-06 13:29" and g["EURCAD"]["champion"]["dated_from"] == "realmoney.stamped", "build_legs: only the families a leg has; the champion date comes from the entry")
    check(g["GBPCHF"]["proven"] is True and g["EURUSD"]["proven"] is False and g["GBPCHF"]["incumbents"][0]["dated"] == "d187" and g["GBPCHF"]["champion"]["dated"] == "2026-09-06 02:21", "build_legs: proven flag, the T187 date of an incumbent")
    legs2, excl2 = build_legs([{"symbol": "gbpchf", "catalog": "", "run_id": ""}, {"symbol": "gbpchf", "catalog": "C", "run_id": "ac949a15"}, {"symbol": ""}, {}], fx["t187"], {})
    check(legs2 == [] and len(excl2) == 1 and any("names no catalog or run id" in w for w in excl2[0]["why"]) and excl2[0]["sym"] == "GBPCHF", "build_legs: symbols are upper-cased, the first entry of a symbol counts, an entry without catalog or run id is excluded")
    legs3, excl3 = build_legs(fx["t215"], fx["t187"], {}, tapes=("AUDCAD",))
    check([l["sym"] for l in legs3] == ["AUDCAD"], "build_legs: the tape set is a parameter")
    check(window_overlaps(("2010-01-01", "2010-06-01"), ("2010-05-20", "2014-12-01")) and window_overlaps(("2014-11-30", "2014-12-30"), ("2010-05-20", "2014-12-01")) and window_overlaps(("2011-01-01", "2012-01-01"), ("2010-05-20", "2014-12-01"))
          and window_overlaps(("2009-01-01", "2020-01-01"), ("2010-05-20", "2014-12-01")), "window_overlaps: partial, inside and enclosing windows overlap")
    check(not window_overlaps(("2009-01-01", "2010-05-20"), ("2010-05-20", "2014-12-01")) and not window_overlaps(("2014-12-01", "2015-01-01"), ("2010-05-20", "2014-12-01")) and not window_overlaps(("2022-06-01", "2026-07-15"), ("2015-01-20", "2022-05-01")), "window_overlaps: touching at an edge is not an overlap")
    e1 = exposure_of({"periods": [["2022-06-01", "2026-07-15"]]}, {"windows": [("2023-12-01", "2024-03-01")]})
    check(e1["status"] == "unseen" and e1["sources"] == ["card test_runs", "T159_V2_JUDGE"] and e1["first"] == "2022-06-01" and e1["overlaps"] == [] and len(e1["windows"]) == 2, "exposure_of: windows from the card and from the judge record, both sources named, the earliest start")
    e2 = exposure_of({"periods": [["2012-01-01", "2012-06-01"]]}, None)
    check(e2["status"] == "SEEN" and e2["overlaps"] == [(("2012-01-01", "2012-06-01"), "early")] and e2["sources"] == ["card test_runs"], "exposure_of: a window inside the early era is SEEN, with the era named")
    e3 = exposure_of(None, {"windows": [["2015-03-01", "2015-04-01"]]})
    check(e3["status"] == "SEEN" and e3["overlaps"][0][1] == "mid" and e3["sources"] == ["T159_V2_JUDGE"], "exposure_of: a judge window inside the mid era is SEEN")
    e4 = exposure_of(None, None)
    check(e4["status"] == "NO RECORD" and e4["windows"] == [] and e4["first"] is None and e4["sources"] == [], "exposure_of: no record is NO RECORD, not 'unseen'")
    e5 = exposure_of({"periods": [["2022-04-01", "2022-07-01"]]}, None)
    check(e5["status"] == "SEEN" and e5["overlaps"][0][1] == "mid", "exposure_of: a window that starts inside the last month of the mid era is SEEN")
    check(exposure_of({"periods": [[ "2022-05-01", "2022-06-01"]]}, None)["status"] == "unseen" and exposure_of({"periods": [["bad"], []]}, {"windows": [None]})["status"] == "NO RECORD", "exposure_of: a window that starts on the era's last day is unseen; malformed windows are no record")


def _st_patch(check, near) -> None:
    a = _st_icfg()
    p, pr = incumbent_patch(a, _st_icfg(grid_step_base_pips_buy=42, lots_base_buy=0.02))
    check(p == {"grid_step_base_pips_buy": 42, "lots_base_buy": 0.02} and pr == [], "incumbent_patch: exactly the fields that differ, with the incumbent's values")
    p, pr = incumbent_patch(dict(a, symbol="X"), dict(_st_icfg(max_spread=40), symbol="Y"))
    check(p == {"max_spread": 40} and pr == [], "incumbent_patch: the symbol is not a field")
    p, pr = incumbent_patch(a, dict(a))
    check(p == {} and len(pr) == 1 and "nothing to run" in pr[0], "incumbent_patch: identical configs are a problem")
    b = dict(a)
    del b["max_spread"]
    p, pr = incumbent_patch(a, b)
    check(any("only in the champion" in x and "max_spread" in x for x in pr) and "max_spread" not in p, "incumbent_patch: a field only in the champion's config cannot be patched away")
    p, pr = incumbent_patch(a, dict(a, extra_field=1))
    check(any("only in the incumbent" in x and "extra_field" in x for x in pr) and "extra_field" not in p, "incumbent_patch: a field only in the incumbent's config is a problem")
    p, pr = incumbent_patch(a, {})
    check(pr == ["the incumbent card holds no config"] and p == {}, "incumbent_patch: an incumbent without a config; no second complaint")
    p, pr = incumbent_patch(a, None)
    check(pr == ["the incumbent card holds no config"], "incumbent_patch: None config")
    p, pr = incumbent_patch(a, dict(a, grid_step_base_pips_buy=10.0))
    check(p == {} and len(pr) == 1, "incumbent_patch: 10 and 10.0 are the same value (nothing to run)")
    p, pr = incumbent_patch(a, dict(a, grid_step_base_pips_buy=10.000000001))
    check(p == {"grid_step_base_pips_buy": 10.000000001}, "incumbent_patch: a float that differs in the ninth digit is a difference")
    check(clean_cfg({"symbol": "X", "a": 1}) == {"a": 1} and clean_cfg(None) == {} and clean_cfg({}) == {}, "clean_cfg")
    check(inc_arm_name("0123456789ab") == "inc_01234567" and route_of(True) == "static" and route_of(False) == "adaptive", "inc_arm_name, route_of")
    check(control_ref(False, False) == {"sub": "s1d", "arm": "noop"} and control_ref(True, False) == {"sub": "s1e", "arm": "noop"} and control_ref(False, True) == {"sub": SUB_I, "arm": "noop"} and control_ref(True, True) == {"sub": SUB_IS, "arm": "noop"},
          "control_ref: S1d / S1e for the proven pairs, a noop row of the plan for the others")


def _st_plan_of(env):
    data = legs_data(env)
    rows, notes, blocked = build_plan(env, data["legs"])
    return data, rows, notes, blocked


def _st_plan(check, near) -> None:
    env, f = _st_env()
    data, rows, notes, blocked = _st_plan_of(env)
    by = {}
    for r in rows:
        by[(r["stage"], r["lever"])] = by.get((r["stage"], r["lever"]), 0) + 1
    check(by == {(1, "inc"): 4, (2, "inc"): 4, (3, "inc"): 4, (3, "noop"): 2, (4, "inc"): 4, (4, "noop"): 2} and len(rows) == 20, "build_plan: 4 + 4 + (4 + 2) + (4 + 2) = 20 jobs: %s" % by)
    r0 = rows[0]
    check((r0["sym"], r0["era"], r0["arm"], r0["lever"], r0["role"], r0["stage"], r0["route"], r0["sub"], r0["kind"], r0["static"], r0["interleaved"]) == ("EURCAD", "early", "inc_53b10f8c", "inc", "primary", 1, "adaptive", SUB_I, KIND_I, False, False),
          "build_plan: the first row is the EURCAD primary incumbent, early, adaptive: %s" % r0)
    check(r0["config_patch"] == {"grid_step_base_pips_buy": 11} and r0["champion"] == "V9_EURCAD_CONS/402c713f" and r0["control"] == {"sub": "s1d", "arm": "noop"}
          and r0["incumbent"] == {"catalog": "V9_EURCAD_CONS", "run_id": "53b10f8c", "family": "V9", "role": "primary", "objective": "consistent_income"}, "build_plan: the patch is the difference of the cards, the control is S1d, the incumbent is recorded")
    check([(r["sym"], r["era"]) for r in rows[:4]] == [("EURCAD", "early"), ("EURCAD", "mid"), ("GBPCHF", "early"), ("GBPCHF", "mid")] and rows[2]["config_patch"] == {"grid_step_base_pips_buy": 42, "take_proffit_base_pips_sell": 30},
          "build_plan: stage 1 by leg, the early era first; GBPCHF's patch holds its two differing fields")
    st2 = [r for r in rows if r["stage"] == 2]
    check(all(r["static"] is True and r["route"] == "static" and r["sub"] == SUB_IS and r["control"] == {"sub": "s1e", "arm": "noop"} for r in st2) and [r["arm"] for r in st2] == [r["arm"] for r in rows[:4]], "build_plan: stage 2 is the static twin against the S1e documents")
    st3 = [r for r in rows if r["stage"] == 3]
    check([(r["sym"], r["era"], r["lever"], r["arm"]) for r in st3] == [("EURUSD", "early", "noop", "noop"), ("EURUSD", "early", "inc", "inc_da7a88f3"), ("EURUSD", "early", "inc", "inc_fa792d92"),
                                                                       ("EURUSD", "mid", "noop", "noop"), ("EURUSD", "mid", "inc", "inc_da7a88f3"), ("EURUSD", "mid", "inc", "inc_fa792d92")], "build_plan: stage 3 = EURUSD, per era the noop row first, then V9, then V8")
    check(st3[0]["config_patch"] == {"max_spread": 50} and st3[0]["control"] is None and st3[1]["control"] == {"sub": SUB_I, "arm": "noop"} and st3[1]["config_patch"] == {"grid_step_base_pips_sell": 33, "lots_base_buy": 0.02}
          and st3[2]["config_patch"] == {"take_proffit_base_pips_buy": 9} and st3[2]["role"] == "secondary" and st3[2]["incumbent"]["family"] == "V8", "build_plan: the noop row carries the no-op patch, the extension arms the noop rows of the plan as control")
    check(not any(r["sym"] in ("NZDUSD", "AUDCAD") for r in rows), "build_plan: a leg whose arms are all gone has no rows, not even the noop controls of an extension leg")
    check(len(blocked) == 8 and sorted({(b["sym"], b["incumbent"]["run_id"]) for b in blocked}) == [("AUDCAD", "a0e160be"), ("EURCAD", "4b2b889a"), ("GBPCHF", "a8c8cf92"), ("NZDUSD", "dbeebeda")]
          and sorted((b["stage"], b["route"]) for b in blocked if b["sym"] == "NZDUSD") == [(3, "adaptive"), (4, "static")], "build_plan: the arms lost to missing cards are listed per stage: %s" % len(blocked))
    check(len(notes) == 4 and all("card is gone from disk" in n for n in notes) and any("AUDCAD V9_AUDCAD_CONS/a0e160be" in n for n in notes), "build_plan: each missing card is said once, not once per stage")
    gh = ghost_rows(blocked, rows)
    gb = {}
    for g in gh:
        gb[(g["stage"], g["lever"])] = gb.get((g["stage"], g["lever"]), 0) + 1
    check(len(gh) == 20 and gb == {(1, "inc"): 6, (2, "inc"): 6, (3, "inc"): 2, (4, "inc"): 2, (3, "noop"): 2, (4, "noop"): 2}, "ghost_rows: 16 arms (8 blocked x 2 eras) and the 4 noop rows NZDUSD would need: %s" % gb)
    check(not any(g["lever"] == "noop" and g["sym"] != "NZDUSD" for g in gh) and all(set(g) == {"sym", "era", "route", "stage", "lever", "arm"} for g in gh), "ghost_rows: no noop row for a proven leg or for an extension leg that has one already")
    check(counts_text(rows[:3]) == "stage 1 adaptive inc 3 = 3 jobs" and counts_text([]) == " = 0 jobs", "counts_text")
    ru = reuse_counts(rows, lambda p: True)
    check(ru == {"cells": 12, "reused": 8, "exist": 8, "own": 4, "by_sub": {"s1d": 4, "s1e": 4}}, "reuse_counts: 8 champion documents reused (4 adaptive, 4 static), 4 noop rows of the plan: %s" % ru)
    check(reuse_counts(rows, lambda p: False)["exist"] == 0 and reuse_counts(rows, lambda p: "/s1e/" in p.replace(os.sep, "/"))["exist"] == 4 and reuse_counts([], lambda p: True)["cells"] == 0, "reuse_counts: only documents on disk are counted as existing")
    envc, _f2 = _st_env(base_of=lambda s: _st_icfg(), champion_ref=lambda s: ("OTHER", "ffffffff") if s == "GBPCHF" else f["ref"][s])
    _d, rc, nc, _b = _st_plan_of(envc)
    check(not any(r["sym"] == "GBPCHF" for r in rc) and any("LEG NOT EMITTED" in n and "OTHER/ffffffff" in n for n in nc), "build_plan: a leg whose champion resolver disagrees with the registry is not emitted, and is said")
    envp, _f3 = _st_env(base_of=lambda s: _st_icfg(grid_step_base_pips_buy=11, grid_step_base_pips_sell=20) if s == "EURCAD" else _st_icfg())
    _d, rp, npn, _b = _st_plan_of(envp)
    check(not any(r["sym"] == "EURCAD" for r in rp) and any("EURCAD" in n and "nothing to run" in n for n in npn), "build_plan: an incumbent whose config is the champion's is not an arm, and is said")
    envv, _f4 = _st_env(problems=lambda s, c: ["bad field"] if c.get("grid_step_base_pips_buy") == 42 else [])
    _d, rv, nv, _b = _st_plan_of(envv)
    check(not any(r["sym"] == "GBPCHF" for r in rv) and any("GBPCHF" in n and "invalid for the engine: bad field" in n for n in nv) and len([n for n in nv if "bad field" in n]) == 1, "build_plan: an arm that fails validate() is not emitted and is said once")
    seen = dict(f["infos"])
    seen[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(_st_icfg(grid_step_base_pips_buy=11), [["2012-01-01", "2012-06-01"]])
    envs, _f5 = _st_env(infos=seen)
    _d, rs, ns, _b = _st_plan_of(envs)
    check(not any(r["sym"] == "EURCAD" for r in rs) and any("EURCAD" in n and "unseen-window proof is SEEN" in n for n in ns), "build_plan: an arm whose windows overlap an era is not run, and is said")
    none = dict(f["infos"])
    none[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(_st_icfg(grid_step_base_pips_buy=11), [])
    envn, _f6 = _st_env(infos=none, judge={})
    _d, rn, nn, _b = _st_plan_of(envn)
    check(not any(r["sym"] == "EURCAD" for r in rn) and any("proof is NO RECORD" in n for n in nn), "build_plan: an arm with no recorded window is not proven unseen and is not run")


def _st_lint_with(rows, env, fn=None):
    rr = json.loads(json.dumps(rows))
    if fn:
        fn(rr)
    return lint_plan(rr, env)


def _st_lint(check, near) -> None:
    env, f = _st_env()
    _data, rows, _n, _b = _st_plan_of(env)
    rep = lint_plan(rows, env)
    check(rep["problems"] == [] and rep["n"] == 20 and rep["to_run"] == 20 and len(rep["keys"]) == 20 and len(rep["jobs"]) == 20, "lint_plan: the plan is clean, 20 jobs to run: %s" % _st_probs(rep))
    check(rep["by"][(1, "adaptive", "early", "inc")] == 2 and rep["by"][(3, "adaptive", "mid", "noop")] == 1 and rep["warnings"] == [], "lint_plan: the count per stage, route, era and lever")
    first = rows[0]
    ext_noop = [r for r in rows if r["lever"] == "noop"][0]
    ext_inc = [r for r in rows if r["stage"] == 3 and r["lever"] == "inc"][0]
    i_first = rows.index(first)
    i_noop = rows.index(ext_noop)
    i_ext = rows.index(ext_inc)

    def lw(fn, e=env):
        return _st_probs(_st_lint_with(rows, e, fn))
    check("lacks lever" in lw(lambda rr: rr[0].pop("lever")), "lint_plan: a row without a field")
    check("outside the design" in lw(lambda rr: rr[0].update(sym="GBPNZD")) and "outside the design" in lw(lambda rr: rr[0].update(era="late")) and "outside the design" in lw(lambda rr: rr[0].update(kind="gate"))
          and "outside the design" in lw(lambda rr: rr[0].update(lever="weird")), "lint_plan: pair, era, kind and lever outside the design")
    check("disagree" in lw(lambda rr: rr[0].update(route="static")) and "disagree" in lw(lambda rr: rr[0].update(sub=SUB_IS)) and "disagree" in lw(lambda rr: rr[0].update(static=True)) and "disagree" in lw(lambda rr: rr[0].update(route="weird")),
          "lint_plan: route, static flag and sub must agree")
    check("interleaved" in lw(lambda rr: rr[0].update(interleaved=True)), "lint_plan: the champion documents are per_side")
    check("rebuild the plan" in lw(lambda rr: rr[0].update(champion="X/y")), "lint_plan: the champion of today differs from the one the rows were built around")
    check("a noop row is named noop" in lw(lambda rr: rr[i_noop].update(arm="zzz")) and "no-op patch" in lw(lambda rr: rr[i_noop].update(config_patch={"max_spread": 1})) and "has no control" in lw(lambda rr: rr[i_noop].update(control={"sub": "s1d", "arm": "noop"})),
          "lint_plan: a noop row is named noop, carries the no-op patch and has no control")
    check("incumbent record lacks run_id" in lw(lambda rr: rr[0]["incumbent"].pop("run_id")), "lint_plan: an incumbent record without a field")
    check("arm name is not inc_" in lw(lambda rr: rr[0].update(arm="inc_zzzzzzzz")), "lint_plan: the arm name carries the incumbent's run id")
    check("IS the champion" in lw(lambda rr: (rr[0]["incumbent"].update(run_id="402c713f"), rr[0].update(arm="inc_402c713f"))), "lint_plan: an incumbent that is the champion")
    check("gone from disk" in lw(lambda rr: (rr[0]["incumbent"].update(run_id="99999999"), rr[0].update(arm="inc_99999999"))), "lint_plan: the incumbent's card is gone")
    check("not the difference of the two cards" in lw(lambda rr: rr[0].update(config_patch={"grid_step_base_pips_buy": 12})), "lint_plan: the patch must be the difference of the cards")
    bad_inf = dict(f["infos"])
    bad_inf[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(dict(_st_icfg(grid_step_base_pips_buy=11), extra_field=1), [["2025-01-01", "2025-06-01"]])
    check("only in the incumbent" in lw(lambda rr: None, _st_env(infos=bad_inf)[0]), "lint_plan: a card whose config cannot be a patch over the champion")
    seen = dict(f["infos"])
    seen[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(_st_icfg(grid_step_base_pips_buy=11), [["2012-01-01", "2012-06-01"]])
    check("proof of the incumbent is SEEN" in lw(lambda rr: None, _st_env(infos=seen)[0]), "lint_plan: an incumbent whose windows overlap an era")
    check("proof of the incumbent is NO RECORD" in lw(lambda rr: None, _st_env(infos=dict(f["infos"], **{}), judge={}, exists=None, **{"card_info_fn": lambda c, r: _st_info(_st_icfg(grid_step_base_pips_buy=11), []) if c == "V9_EURCAD_CONS" and r == "53b10f8c" else f["infos"].get((c, str(r)[:8]))})[0]),
          "lint_plan: an incumbent with no recorded window")
    check("no control named" in lw(lambda rr: rr[0].update(control=None)) and "no control named" in lw(lambda rr: rr[0].update(control={"sub": "s1d", "arm": "zzz"})) and "no control named" in lw(lambda rr: rr[0].update(control={"sub": "", "arm": "noop"})), "lint_plan: an arm needs a control")
    check("noop row of this plan, and the plan has none" in lw(lambda rr: rr[0].update(control={"sub": SUB_I, "arm": "noop"})) and "noop row of this plan, and the plan has none" in lw(lambda rr: rr[i_ext].update(control={"sub": SUB_IS, "arm": "noop"})),
          "lint_plan: a control that is a plan row must be in the plan, on the same route")
    check("not the S1d / S1e document of a proven pair" in lw(lambda rr: rr[0].update(control={"sub": "s1e", "arm": "noop"})) and "not the S1d / S1e document of a proven pair" in lw(lambda rr: rr[i_ext].update(control={"sub": "s1d", "arm": "noop"}))
          and "not the S1d / S1e document of a proven pair" in lw(lambda rr: rr[0].update(control={"sub": "t514", "arm": "noop"})), "lint_plan: a control from the other route, from an extension pair, or from another folder")
    check("control document" in lw(lambda rr: None, _st_env(exists=lambda p: False)[0]) and "is missing" in lw(lambda rr: None, _st_env(exists=lambda p: False)[0]), "lint_plan: a missing control document")
    check("not the champion of today" in lw(lambda rr: None, _st_env(heads=lambda p: {"catalog": "OTHER", "run_id": "ffffffff", "static": "/s1e/" in p.replace(os.sep, "/"), "driver": "per_side", "swap": "on"})[0]), "lint_plan: a control document that holds another champion")
    check("on the other route" in lw(lambda rr: None, _st_env(heads=lambda p: {"catalog": "V9_EURCAD_CONS" if "EURCAD" in p else "T215_PASSPORT_GBPCHF", "run_id": "402c713f" if "EURCAD" in p else "ac949a15", "static": True, "driver": "per_side", "swap": "on"})[0]), "lint_plan: a control document on the other route")
    check("not per_side with the swap on" in lw(lambda rr: None, _st_env(heads=lambda p: {"catalog": "V9_EURCAD_CONS" if "EURCAD" in p else "T215_PASSPORT_GBPCHF", "run_id": "402c713f" if "EURCAD" in p else "ac949a15", "static": "/s1e/" in p.replace(os.sep, "/"), "driver": "interleaved", "swap": "on"})[0])
          and "not per_side with the swap on" in lw(lambda rr: None, _st_env(heads=lambda p: {"catalog": "V9_EURCAD_CONS" if "EURCAD" in p else "T215_PASSPORT_GBPCHF", "run_id": "402c713f" if "EURCAD" in p else "ac949a15", "static": "/s1e/" in p.replace(os.sep, "/"), "driver": "per_side", "swap": "off"})[0]),
          "lint_plan: a control document must be per_side with the swap on")
    check("given together" in lw(lambda rr: rr[i_first].update(config_patch={})), "lint_plan: an arm and its patch come together")
    check("validate(): bad" in lw(lambda rr: None, _st_env(problems=lambda s, c: ["bad"])[0]), "lint_plan: validate() of the engine is asked")
    check("duplicate job keys" in lw(lambda rr: rr.append(dict(rr[0]))), "lint_plan: duplicate job keys")
    check("tape files not verified on the farm" in _st_probs(lint_plan(rows, _st_env(missing_tape=("EURCAD",))[0])), "lint_plan: a tape the farm manifest does not hold verified")

    def bad_files(j):
        raise OSError("no tape")
    check("cannot be resolved" in lw(lambda rr: None, _st_env(files_of=bad_files)[0]), "lint_plan: a tape that cannot be resolved is reported")
    done = {j["key"] for j in lint_plan(rows, env)["jobs"][:5]}
    check(lint_plan(rows, _st_env(done=done)[0])["to_run"] == 15, "lint_plan: resume by key (5 documents written, 15 to run)")
    check(lint_plan([], env)["n"] == 0 and lint_plan([], env)["problems"] == [] and lint_plan([], env)["to_run"] == 0, "lint_plan: an empty plan is clean")


def _st_cost(check, near) -> None:
    env, _f = _st_env()
    _d, rows, _n, blocked = _st_plan_of(env)
    sec = lambda sym, era, route: env.doc_seconds("s1d", sym, "noop", era)           # noqa: E731
    tab = plan_cost(rows, sec)
    check([(c["stage"], c["era"]) for c in tab] == [(1, "early"), (1, "mid"), (2, "early"), (2, "mid"), (3, "early"), (3, "mid"), (4, "early"), (4, "mid")] and sum(c["jobs"] for c in tab) == 20, "plan_cost: groups by stage, the early era first")
    c1, c2 = tab[0], tab[1]
    check((c1["jobs"], c1["worker_s"], c1["fleet"], c1["longest_s"], c1["price_mb"]) == (2, 300.0, 10, 150.0, 14964) and near(c1["wall_s"], 195.0), "plan_cost: stage 1 early = 2 jobs, 300 worker-seconds (the default 150 s for EURCAD, 150 s measured for GBPCHF), fleet 10, wall 195 s: %s" % c1)
    check((c2["jobs"], c2["worker_s"], c2["fleet"], c2["longest_s"], c2["price_mb"]) == (2, 630.0, 5, 330.0, 27369) and near(c2["wall_s"], 360.0), "plan_cost: stage 1 mid = 630 worker-seconds (default 330 s, measured 300 s), fleet 5, wall 360 s: %s" % c2)
    c3 = tab[4]
    check((c3["jobs"], c3["worker_s"], c3["fleet"]) == (3, 450.0, 10) and near(c3["wall_s"], 240.0), "plan_cost: stage 3 early = 3 jobs of the default 150 s, wall = the start rate (2 x 45 s) plus the mean job: %s" % c3)
    check(fleet_by_memory(14964.0) == 10 and fleet_by_memory(27369.0) == 6 and fleet_by_memory(27369.0, cap=5) == 5 and fleet_by_memory(14964.0, 100.0) == 5 and fleet_by_memory(14964.0, 20.0) == 0, "fleet_by_memory: (188 GB - 20 GB) / price, at most the cap")
    check(plan_cost([], sec) == [], "plan_cost: an empty plan")
    L = cost_lines([dict(c1, worker_s=3600.0, wall_s=7200.0)], [])
    check(len(L) == 5 and "1.00" in L[3] and "2.00" in L[3] and "total" in L[4] and L[4].split()[1] == "2" and "ghosts" not in "\n".join(L), "cost_lines: a table with the totals; no ghost table without ghosts: %s" % L)
    L2 = cost_lines([c1], plan_cost(ghost_rows(blocked, rows), sec), title="X")
    check(L2[0].startswith("X (estimates") and any("ghosts" in x for x in L2) and sum(1 for x in L2 if x.strip().startswith("total")) == 2, "cost_lines: the title is a parameter, the ghost table follows")
    wl = where_lines()
    check(len(wl) == 2 and "ONE AT A TIME" in wl[1] and "ONE engine job at a time" in wl[0] and "every ENGINE job runs on the farm" in wl[0], "where_lines")


@contextlib.contextmanager
def _st_patched(**kw):
    """Module globals replaced for the length of a block (paths pointed at a temporary directory)."""
    g = globals()
    old = dict((k, g[k]) for k in kw)
    g.update(kw)
    try:
        yield
    finally:
        g.update(old)


@contextlib.contextmanager
def _st_patched_attrs(obj, **kw):
    old = dict((k, getattr(obj, k)) for k in kw)
    for k, v in kw.items():
        setattr(obj, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(obj, k, v)


def _st_real(check, near) -> None:
    import gzip
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "reg.json")
        write_json([{"symbol": "A"}], p)
        check(real_registry(p) == [{"symbol": "A"}] and real_registry(os.path.join(td, "none.json")) == [], "real_registry: a list, and [] for a missing file")
        write_json({"a": 1}, p)
        check(real_registry(p) == [], "real_registry: a registry that is not a list is empty")
        with io.open(p, "w", encoding="utf-8") as fh:
            fh.write("{broken")
        check(real_registry(p) == [], "real_registry: a broken file is empty")
        m = real_mtime(p)
        check(re.match(r"^\d{4}-\d\d-\d\d \d\d:\d\d$", m) is not None and real_mtime(os.path.join(td, "none.json")) == "", "real_mtime: 'YYYY-MM-DD HH:MM', empty for a missing file")
        # the judge record
        with _st_patched(JUDGE_DIR=os.path.join(td, "J")):
            write_json({"champion": "abcdef0123", "is_window": ["2025-01-01", "2025-06-01"]}, os.path.join(td, "J", "CAT", "champion.json"))
            write_json([{"window": ["2024-03-01", "2024-06-01"]}, {"window": ["2023-12-01", "2024-03-01"]}, {"nowindow": 1}, {"window": ["2024-03-01", "2024-06-01"]}], os.path.join(td, "J", "CAT", "runs.json"))
            j = real_judge("CAT")
            check(j == {"champion": "abcdef01", "windows": [("2023-12-01", "2024-03-01"), ("2024-03-01", "2024-06-01"), ("2025-01-01", "2025-06-01")], "n_runs": 4}, "real_judge: the champion id (8 characters), the sorted distinct windows with the selection window, the number of runs: %s" % j)
            check(real_judge("NONE") is None, "real_judge: no record is None")
            write_json({"x": 1}, os.path.join(td, "J", "CAT", "runs.json"))
            check(real_judge("CAT")["n_runs"] == 0 and real_judge("CAT")["windows"] == [("2025-01-01", "2025-06-01")], "real_judge: a runs file that is not a list holds no windows")
        # cards
        card = {"run_id": "deadbeef", "config": {"a": 1, "symbol": "X"}, "created_at": "2026-08-31", "direction": "BS", "broker": "B",
                "test_runs": [{"period": ["2025-01-01", "2025-06-01"]}, {"period": ["2025-01-01", "2025-06-01"]}, {"period": ["2022-06-01", "2026-07-15"]}, {"period": None}, {}]}
        cdir = os.path.join(td, "run_catalog", "CAT")
        with _st_patched(ROOT=td, INFO_DIR=os.path.join(td, "info")):
            write_json(card, os.path.join(cdir, "X_NA_NA_NA_BS_deadbeef.json"))
            write_json({"run_id": "deadbeef"}, os.path.join(cdir, "X_NA_NA_NA_BS_deadbeef.cert.json"))
            write_json({"run_id": "cafebabe"}, os.path.join(cdir, "X_NA_NA_NA_BS_cafebabe.json"))
            cp = real_card_path("CAT", "deadbeefXX")
            check(cp is not None and os.path.basename(cp) == "X_NA_NA_NA_BS_deadbeef.json", "real_card_path: the card of the run id (8 characters), never the certificate")
            check(real_card_path("CAT", "00000000") is None and real_card_path("NOCAT", "deadbeef") is None, "real_card_path: a missing card or catalog is None")
            info = real_card_info("CAT", "deadbeef")
            check(info["periods"] == [["2022-06-01", "2026-07-15"], ["2025-01-01", "2025-06-01"]] and info["n_runs"] == 5 and info["config"] == {"a": 1, "symbol": "X"} and info["created_at"] == "2026-08-31" and info["direction"] == "BS"
                  and info["broker"] == "B" and info["path"] == "run_catalog/CAT/X_NA_NA_NA_BS_deadbeef.json", "real_card_info: the distinct periods sorted, the config, the dates: %s" % info)
            cache = os.path.join(td, "info", "CAT__deadbeef.json")
            check(os.path.exists(cache), "real_card_info: the answer is cached")
            c = load_json(cache)
            c["info"]["marker"] = 1
            write_json(c, cache)
            check(real_card_info("CAT", "deadbeef").get("marker") == 1, "real_card_info: a cache whose card is unchanged is used")
            write_json(dict(card, extra="more text to change the size"), os.path.join(cdir, "X_NA_NA_NA_BS_deadbeef.json"))
            check("marker" not in real_card_info("CAT", "deadbeef"), "real_card_info: a card that changed is read again")
            check(real_card_info("CAT", "00000000") is None, "real_card_info: a missing card is None")
        # texts and sidecars
        tp = os.path.join(td, "t.txt")
        with io.open(tp, "w", encoding="utf-8") as fh:
            fh.write("hello")
        check(real_text(tp) == "hello" and real_text(os.path.join(td, "none.txt")) is None, "real_text")
        write_json({"wall_s": 5}, tp + ".meta.json")
        check(real_meta(tp) == {"wall_s": 5} and real_meta(os.path.join(td, "none")) is None, "real_meta")
        with _st_patched(PILOT_JSON=os.path.join(td, "pilot.json")):
            write_json({"champion|2008": {"income": 1.0}}, PILOT_JSON)
            check(real_pilot() == {"champion|2008": {"income": 1.0}}, "real_pilot")
            write_json([1], PILOT_JSON)
            check(real_pilot() == {}, "real_pilot: a pilot that is not a dict is empty")
            os.remove(PILOT_JSON)
            check(real_pilot() == {}, "real_pilot: no pilot file is empty")
        dp = os.path.join(td, "doc.farm.json.gz")
        with gzip.open(dp, "wt", encoding="utf-8") as fh:
            json.dump({"catalog": "C", "run_id": "r", "arm": "noop", "config_patch": {"a": 1}, "static": False, "driver": "per_side", "swap": "on", "window": ["a", "b"], "cycles_n": 3, "ticks": 9, "leg": {"big": 1}}, fh)
        h = real_doc_head(dp)
        check(h == {"catalog": "C", "run_id": "r", "arm": "noop", "config_patch": {"a": 1}, "static": False, "driver": "per_side", "swap": "on", "window": ["a", "b"], "cycles_n": 3, "ticks": 9} and real_doc_head(os.path.join(td, "none.gz")) is None, "real_doc_head: the identity fields only; None for a missing document")
        write_json({"seconds": 151.5}, dp + ".meta.json")
        with _st_patched_attrs(T14, farm_doc_path=lambda sub, sym, arm, d0, d1, base=None: dp):
            check(real_doc_seconds("s1d", "X", "noop", "early") == 151.5, "real_doc_seconds: the seconds of the sidecar")
        with _st_patched_attrs(T14, farm_doc_path=lambda sub, sym, arm, d0, d1, base=None: os.path.join(td, "nothing.gz")):
            check(real_doc_seconds("s1d", "X", "noop", "early") is None, "real_doc_seconds: no sidecar is None")
    check(real_noop({"max_spread": 33}) == {"max_spread": 33} and real_noop({}) == {"max_spread": 50}, "real_noop: the champion's own max_spread (50 when it has none)")
    # jobs_of: a direct row goes to make_job on its own card, every other row to plan_jobs
    seen = []
    with _st_patched_attrs(T14, make_job=lambda *a, **k: (seen.append(("make_job", a, k)) or {"key": "direct"}), plan_jobs=lambda rows: (seen.append(("plan_jobs", rows)) or [{"key": "p%d" % len(seen)}])):
        direct = {"sym": "GBPCHF", "era": "early", "arm": "incdir_x", "config_patch": {"max_spread": 50}, "static": False, "interleaved": False, "sub": SUB_I, "direct": {"catalog": "V9_GBPCHF_CONS", "run_id": "ea97d832"}}
        plain = {"sym": "GBPCHF", "era": "early", "arm": "inc_x", "config_patch": {"a": 1}, "static": False, "sub": SUB_I}
        jobs = jobs_of([direct, plain])
    check([j["key"] for j in jobs] == ["direct", "p2"] and seen[0][0] == "make_job" and seen[0][1] == ("GBPCHF", "2010-05-20", "2014-12-01") and seen[0][2]["catalog"] == "V9_GBPCHF_CONS" and seen[0][2]["run_id"] == "ea97d832"
          and seen[0][2]["arm"] == "incdir_x" and seen[0][2]["config_patch"] == {"max_spread": 50} and seen[0][2]["sub"] == SUB_I and seen[0][2]["static"] is False and seen[0][2]["interleaved"] is False and seen[0][2]["swap"] == "on"
          and seen[0][2]["est_mb"] == 14964 and seen[1] == ("plan_jobs", [plain]), "jobs_of: a direct row is a job on the incumbent's own card, any other row goes through t614.plan_jobs: %s" % seen)
    seen.clear()
    with _st_patched_attrs(T14, make_job=lambda *a, **k: (seen.append(k) or {"key": "d"})):
        jobs_of([dict(direct, swap="off", est_mb=7, static=True, interleaved=True)])
    check(seen[0]["swap"] == "off" and seen[0]["est_mb"] == 7 and seen[0]["static"] is True and seen[0]["interleaved"] is True, "jobs_of: the swap, the memory price, the route and the driver of a direct row are passed on")


def _st_envclass(check, near) -> None:
    env, f = _st_env()
    fe = Env()
    check(callable(fe.registry_fn) and callable(fe.wait_for_memory) and callable(fe.problems) and fe.farm is None and fe.check_code is None and fe.unit_of is None and fe.doc_cycles is None and fe.plan_jobs is jobs_of, "Env: the defaults are the real functions")
    check(Env(farm="F").get_farm() == "F" and Env(zzz=5).zzz == 5, "Env: a field can be replaced; a farm that is set is the farm")
    check(env.registry(T215_LIST) == f["t215"] and env.mtime(T215_LIST) == "2026-09-21 21:11" and env.card_info("V9_GBPCHF_CONS", "ea97d832") is f["infos"][("V9_GBPCHF_CONS", "ea97d832")], "Env: registry, mtime and card_info pass through")
    inc = {"catalog": "V9_EURCAD_CONS", "run_id": "53b10f8c", "role": "primary"}
    ch = {"catalog": "V9_EURCAD_CONS", "run_id": "402c713f", "role": "champion"}
    check(env.exposure(inc)["sources"] == ["card test_runs", "T159_V2_JUDGE"], "Env.exposure: an incumbent is read from its card and from the judge record of its family")
    check(env.exposure(ch)["sources"] == ["card test_runs"] and env.exposure(ch)["status"] == "unseen", "Env.exposure: the champion is never read from the judge record (the V9_EURCAD_CONS record describes 53b10f8c, not 402c713f)")
    check(env.exposure(dict(inc, run_id="11111111"))["status"] == "NO RECORD", "Env.exposure: a judge record about another run is not used")
    envj, _f = _st_env(judge_fn=lambda c: {"champion": "53b10f8cdeadbeef", "windows": [("2013-01-01", "2013-06-01")]})
    check(envj.exposure(inc)["status"] == "SEEN" and envj.exposure(dict(inc, run_id="53b10f8cffffffff"))["status"] == "SEEN", "Env.exposure: the judge record counts when its champion matches on 8 characters")
    d = legs_data(env)
    check(sorted(d) == ["dates", "excluded", "legs", "no_pred", "same_pool"] and d["same_pool"] == ["EURCAD"] and same_pool_legs([]) == [] and d["dates"] == {"t215": "2026-09-21 21:11", "t187": "2026-09-02 07:52"} and d["no_pred"] == ["GBPCAD", "USDCAD", "USDJPY"],
          "legs_data: the dates of the registries; the legs with a tape but no previous champion (a leg without a tape is not named): %s" % d["no_pred"])


def _st_legs_lines(check, near) -> None:
    env, f = _st_env()
    data = legs_data(env)
    L = legs_lines(env, data)
    text = "\n".join(L)
    check(L[0].startswith("REGISTRIES: T215 champions.json written 2026-09-21 21:11; T187 champions.json written 2026-09-02 07:52") and L[1] == "LEGS (a champion AND an incumbent AND a history tape on the farm): AUDCAD, EURCAD, EURUSD, GBPCHF, NZDUSD",
          "legs_lines: the registries and the legs: %s" % L[:2])
    check(L[2].startswith("EXCLUDED: CADJPY (no history tape on the farm); GBPCAD (no previous champion") and "USDJPY" in L[2], "legs_lines: the excluded symbols with their reasons")
    check("LEG GBPCHF (proven pair)" in text and "LEG EURUSD (tape without parity proof pair)" in text, "legs_lines: proven and extension pairs")
    check("CARD GONE FROM DISK" in text and text.count("CARD GONE FROM DISK") == 4, "legs_lines: the four gone cards are said: %d" % text.count("CARD GONE FROM DISK"))
    check("config differs from the champion's in 2 of 7 fields" in text, "legs_lines: the distance of an incumbent's config from the champion's")
    check("T215, dated 2026-09-06 02:21 from updated" in text and "dated 2026-09-06 13:29 from realmoney.stamped" in text and "V9 consistent_income, score 1000.0, dated 2026-09-02 07:52 from registry file" in text, "legs_lines: the dates and their sources")
    check("windows recorded: 2022-06-01..2026-07-15 [card test_runs] -> unseen" in text and "[card test_runs, T159_V2_JUDGE] -> unseen" in text and "[T159_V2_JUDGE] -> unseen" in text, "legs_lines: the windows and the verdict of the proof")
    bad = dict(f["infos"])
    bad[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(dict(_st_icfg(grid_step_base_pips_buy=11), extra_field=1), [["2025-01-01", "2025-06-01"]])
    env2, _f = _st_env(infos=bad)
    check("card on disk, NOT a patch over the champion: fields only in the incumbent's config" in "\n".join(legs_lines(env2, legs_data(env2))), "legs_lines: a card that cannot be a patch is said")
    check(window_text({"windows": [], "sources": []}) == "no window recorded" and window_text({"windows": [("a", "b")], "sources": ["s"]}) == "a..b [s]"
          and window_text({"windows": [("%d" % i, "x") for i in range(8)], "sources": ["s"]}).count("(+2 more)") == 1 and window_text({"windows": [("%d" % i, "x") for i in range(6)], "sources": ["s"]}).count("more") == 0, "window_text")
    av = arm_view(env, {"catalog": "V9_GBPCHF_CONS", "run_id": "ea97d832", "role": "primary"}, _st_icfg())
    check(av["ndiff"][0] == 2 and av["ndiff"][1] == 7 and av["ndiff"][2] == [] and av["ex"]["status"] == "unseen" and av["info"] is not None, "arm_view: an incumbent: 2 of 7 fields differ")
    avc = arm_view(env, {"catalog": "T215_PASSPORT_GBPCHF", "run_id": "ac949a15", "role": "champion"}, _st_icfg())
    check(avc["ndiff"] is None and arm_view(env, {"catalog": "V9_AUDCAD_CONS", "run_id": "a0e160be", "role": "primary"}, _st_icfg())["ndiff"] is None, "arm_view: the champion has no distance from itself; a gone card has none")
    out = []
    env3, _f = _st_env(out=out.append)
    check(cmd_legs(env3) == 0 and len(out) == len(L), "cmd_legs prints the table and returns 0")


def _st_commands(check, near) -> None:
    with tempfile.TemporaryDirectory() as td:
        with _st_patched(PLAN_PATH=os.path.join(td, "plan.json"), LOG_DIR=td):
            out = []
            env, f = _st_env(out=out.append)
            rc = cmd_plan(env, os.path.join(td, "plan.json"))
            txt = "\n".join(out)
            check(rc == 0 and os.path.exists(os.path.join(td, "plan.json")) and "stage 1 adaptive inc 4" in txt and "= 20 jobs" in txt and "lint: 0 problems" in txt and "8 arms blocked" in txt and "plan written" in txt and txt.count("note ") == 4,
                  "cmd_plan: the counts, the notes, a clean lint and the plan file: %s" % txt[:300])
            saved = S1.load_plan(os.path.join(td, "plan.json"))
            check(len(saved) == 20 and saved[0]["arm"] == "inc_53b10f8c", "cmd_plan: the plan file round-trips")
            out.clear()
            check(cmd_plan(env) == 0 and "plan written" not in "\n".join(out), "cmd_plan: without --write nothing is written")
            outb = []
            envb, _f = _st_env(out=outb.append, problems=lambda s, c: ["boom"])
            os.remove(os.path.join(td, "plan.json"))
            outb.clear()
            check(cmd_plan(envb, os.path.join(td, "plan.json")) == 1 and not os.path.exists(os.path.join(td, "plan.json")) and any("plan is EMPTY" in m for m in outb), "cmd_plan: a plan without a single arm is EMPTY: returns 1 and writes nothing")
            outp = []
            envp, _f = _st_env(out=outp.append, exists=lambda p: False)
            check(cmd_plan(envp, os.path.join(td, "plan2.json")) == 1 and not os.path.exists(os.path.join(td, "plan2.json")) and any("PROBLEM" in m for m in outp), "cmd_plan: a plan with a problem is not written and returns 1")
            out2 = []
            env2, _f = _st_env(out=out2.append)
            S1.write_plan(saved, os.path.join(td, "plan.json"))
            check(cmd_check_plan(env2, os.path.join(td, "plan.json")) == 0 and any("20 of 20 jobs still to run" in m for m in out2) and any("lint: 0 problems" in m for m in out2) and any(S1.file_sha(os.path.join(td, "plan.json"))[:12] in m for m in out2), "cmd_check_plan: the sha, the jobs to run, a clean lint")
            bad = json.loads(json.dumps(saved))
            bad[0].pop("lever")
            S1.write_plan(bad, os.path.join(td, "bad.json"))
            out2.clear()
            check(cmd_check_plan(env2, os.path.join(td, "bad.json")) == 1 and any("PROBLEM row 0 lacks lever" in m for m in out2), "cmd_check_plan: a plan with a problem returns 1")
            out3 = []
            env3, _f = _st_env(out=out3.append)
            check(cmd_cost(env3) == 0 and any("ghosts" in m for m in out3) and any("total" in m and " 20 " in m for m in out3), "cmd_cost: the cost of the plan and of the ghosts")
            out3.clear()
            check(cmd_cost(env3, os.path.join(td, "plan.json")) == 0 and any("total" in m for m in out3), "cmd_cost: from a plan file")
            out4 = []
            env4, _f = _st_env(out=out4.append, written=lambda j: j["sym"] == "GBPCHF")
            check(cmd_progress(env4, os.path.join(td, "none.json")) == 0 and "no plan file" in out4[0], "cmd_progress: no plan file")
            out4.clear()
            check(cmd_progress(env4, os.path.join(td, "plan.json")) == 0 and out4[0].startswith("[T-619i] 4 of 20 farm documents written"), "cmd_progress: the documents written: %s" % out4)
    # the launcher
    calls, waits = [], []

    def launcher(path, stage, era, farm=None, dry=False, hooks=None):
        calls.append((path, stage, era, farm, dry, hooks))
        return 0
    marker = object()
    out5 = []

    def wait_ok(farm, g, w=0, sleep=None, clock=None, out=None):
        waits.append((farm, g, w))
        return True, 100.0
    envl, _f = _st_env(out=out5.append, farm=marker, wait_for_memory=wait_ok, sleep=lambda s: None)
    check(cmd_launch(envl, "P.json", 2, "mid", True, 1.5, launcher) == 0 and len(calls) == 1 and calls[0][:5] == ("P.json", 2, "mid", marker, True) and sorted(calls[0][5]) == ["lint", "make_jobs"]
          and waits == [(marker, MIN_AVAIL_GB, 5400.0)] and calls[0][5]["make_jobs"] is envl.plan_jobs, "cmd_launch: the memory gate (70 GB, the wait in seconds), then the launcher with the stage, the era, the dry flag and the two hooks")
    _d, rows, _n, _b = _st_plan_of(envl)
    check(calls[0][5]["lint"](rows)["n"] == 20 and calls[0][5]["lint"](rows)["problems"] == [], "cmd_launch: the lint hook is the lint of this plan")
    envr, _f = _st_env(out=out5.append, farm=marker, wait_for_memory=lambda farm, g, w=0, sleep=None, clock=None, out=None: (False, 12.0), sleep=lambda s: None)
    calls.clear()
    out5.clear()
    check(cmd_launch(envr, "P.json", None, None, False, 0.0, launcher) == 3 and calls == [] and "REFUSED" in out5[0] and "12.0" in out5[0], "cmd_launch: under 70 GB MemAvailable refuses (3) and the launcher is not called")


def _st_cyc(n: int, shift: float = 0.0, hours: float = 10.0) -> list:
    return [{"direction": 1, "levels": 2, "open_time": "2011-01-%02dT10:00:00" % (1 + i % 28), "close_time": "2011-02-%02dT10:00:00" % (1 + i % 28), "lifetime_hours": hours, "profit": float(i) + shift, "closed": True, "close_reason": "tp"} for i in range(n)]


def _st_mdoc(catalog, run_id, patch, cycles, arm="x", static=False, driver="per_side", ticks=100) -> dict:
    return {"symbol": "GBPCHF", "window": ["2010-05-20", "2014-12-01"], "catalog": catalog, "run_id": run_id, "deposit": 1e7, "arm": arm, "config_patch": patch, "swap": "on", "static": static, "driver": driver,
            "stop_out": {"outcome": {"stopped_out": False}}, "ticks": ticks, "seconds": 150.0, "peak_memory_mb": 9000.0, "cycles_n": len(cycles), "leg": {"hours": [[1, 0.0, 0.0]], "cycles": []}, "leg_min": {}, "sides": {},
            "cycles_raw": cycles, "riskoff_stats": None}


def _st_mini_world(env_rows=None, **over):
    """(env, rows, picks, docs, state): the fake farm world of the mini-run - the plan of the fixture, a document for every pick and the champion control, a local noop document for M3."""
    env0, f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env0)
    picks = pick_mini(env0, rows)
    by = dict((t, r) for t, r, _w in picks)
    docs = {}
    ctl = control_path_of(by["M1"])
    docs[ctl] = _st_mdoc("T215_PASSPORT_GBPCHF", "ac949a15", {"max_spread": 50}, _st_cyc(10), arm="noop")
    docs[doc_path_of(by["M1"])] = _st_mdoc("T215_PASSPORT_GBPCHF", "ac949a15", by["M1"]["config_patch"], _st_cyc(10, 0.5), arm="inc_ea97d832")
    docs[doc_path_of(by["M2"])] = _st_mdoc("V9_GBPCHF_CONS", "ea97d832", by["M2"]["config_patch"], _st_cyc(10, 0.5), arm="incdir_ea97d832")
    docs[doc_path_of(by["M3"])] = _st_mdoc("T215_PASSPORT_EURUSD", "6942bdb4", {"max_spread": 50}, _st_cyc(8), arm="noop")
    docs[doc_path_of(by["M4"])] = _st_mdoc("T215_PASSPORT_EURUSD", "6942bdb4", by["M4"]["config_patch"], _st_cyc(8, 0.7), arm="inc_da7a88f3")
    state = {"ran": [], "done": set(), "mem": 177.0, "core": EXPECT_CORE, "farm_core": EXPECT_CORE, "check_rc": 0, "out": []}
    local = dict(docs[doc_path_of(by["M3"])])

    def run_job(r, out=None):
        state["ran"].append(r["arm"])
        state["done"].add(_st_stub_jobs([r])[0]["key"])
        return 0
    unit = lambda path, sym, era, b=None: _st_u(100.0, 5.0, 50.0, 0.40 if path == ctl else 0.45, trades=120 if path == ctl else 150) if path in docs else None           # noqa: E731
    kw = dict(out=state["out"].append, farm="FARM", sleep=lambda s: None, clock=lambda: 0.0, read_doc=lambda p: docs.get(p), read_meta=lambda p: {"wall_s": 180.0, "maxrss_mb": 9000.0},
              written=lambda j: j["key"] in state["done"], run_job=run_job, wait_for_memory=lambda farm, g, w=0, sleep=None, clock=None, out=None: (state["mem"] >= g, state["mem"]),
              local_core=lambda: state["core"], farm_core=lambda farm: state["farm_core"], check_code=lambda: state["check_rc"], tree_fn=lambda: "treedigest12", local_doc=lambda sym, era: local,
              unit_of=unit, read_text=lambda p: None)
    kw.update(over)
    env, _f = _st_env(**kw)
    return env, rows, picks, docs, state, local


def _st_u(closed, endmark, floor, yearly, trades=100, n365=0, stuck=0.0) -> dict:
    return {"closed": closed, "endmark": endmark, "income": closed + endmark, "floor": floor, "yearly": yearly, "trades": trades, "n365": n365, "stuck": stuck}


def _st_pick(check, near) -> None:
    env, f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env)
    pk = pick_mini(env, rows)
    check([t for t, _r, _w in pk] == ["M1", "M2", "M3", "M4"], "pick_mini: four jobs")
    by = dict((t, r) for t, r, _w in pk)
    check((by["M1"]["sym"], by["M1"]["arm"], by["M1"]["stage"], by["M1"]["era"], by["M1"]["role"]) == ("GBPCHF", "inc_ea97d832", 1, "early", "primary"), "pick_mini: M1 is the pilot leg's early primary incumbent of stage 1 (EURCAD comes first in the plan)")
    m2 = by["M2"]
    check(m2["lever"] == "direct" and m2["arm"] == "incdir_ea97d832" and m2["direct"] == {"catalog": "V9_GBPCHF_CONS", "run_id": "ea97d832"} and m2["config_patch"] == {"max_spread": 50} and m2["static"] is False and m2["route"] == "adaptive"
          and m2["sub"] == SUB_I and m2["stage"] == 0 and m2["era"] == "early" and m2["sym"] == "GBPCHF" and m2["champion"] == by["M1"]["champion"] and m2["incumbent"] == by["M1"]["incumbent"], "direct_twin: the same incumbent through its own card, the no-op patch of its own config: %s" % m2)
    check((by["M3"]["sym"], by["M3"]["lever"], by["M3"]["stage"], by["M3"]["era"]) == ("EURUSD", "noop", 3, "early") and (by["M4"]["sym"], by["M4"]["arm"], by["M4"]["role"], by["M4"]["stage"], by["M4"]["era"]) == ("EURUSD", "inc_da7a88f3", "primary", 3, "early"),
          "pick_mini: M3 the extension pair's noop row, M4 its primary incumbent")
    check(all(len(w) > 20 for _t, _r, w in pk), "pick_mini: every pick says why")
    rows_nogbp = [r for r in rows if r["sym"] != "GBPCHF"]
    check(dict((t, r) for t, r, _w in pick_mini(env, rows_nogbp))["M1"]["sym"] == "EURCAD", "pick_mini: without the pilot leg M1 is the first leg of the stage")
    check([t for t, _r, _w in pick_mini(env, [r for r in rows if r["stage"] != 3])] == ["M1", "M2"], "pick_mini: without an extension leg the mini-run is M1 and M2")
    for label, sel in (("no stage-1 early primary row", lambda r: r["stage"] != 1), ("no early row", lambda r: r["era"] != "early"), ("no primary", lambda r: r.get("role") != "primary")):
        try:
            pick_mini(env, [r for r in rows if sel(r)])
            check(False, "pick_mini: %s must stop" % label)
        except SystemExit:
            check(True, "")
    try:
        pick_mini(env, [r for r in rows if not (r["stage"] == 3 and r["lever"] == "inc" and r["role"] == "primary")])
        check(False, "pick_mini: a stage-3 noop row without a primary incumbent row must stop")
    except SystemExit as e:
        check("no primary incumbent row" in str(e), "pick_mini: a stage-3 noop row without a primary incumbent row stops, and says so")
    check(lint_direct(m2, env) == [], "lint_direct: the twin is clean")
    check("not on disk" in lint_direct(dict(m2, direct={"catalog": "V9_GBPCHF_CONS", "run_id": "00000000"}), env)[0] and "not on disk" in lint_direct(dict(m2, direct=None), env)[0] and "not on disk" in lint_direct(dict(m2, direct={}), env)[0], "lint_direct: a card that is gone")
    check(any("not the incumbent's own" in p for p in lint_direct(dict(m2, direct={"catalog": "V9_EURCAD_CONS", "run_id": "53b10f8c"}), env)), "lint_direct: the direct card must be the incumbent's own")
    check(any("incdir_" in p for p in lint_direct(dict(m2, arm="zzz"), env)) and any("no-op patch" in p for p in lint_direct(dict(m2, config_patch={"max_spread": 1}), env)), "lint_direct: the arm name and the patch")
    check(any("adaptive-route row" in p for p in lint_direct(dict(m2, static=True), env)) and any("adaptive-route row" in p for p in lint_direct(dict(m2, route="static"), env)) and any("adaptive-route row" in p for p in lint_direct(dict(m2, sub=SUB_IS), env)), "lint_direct: a direct twin is an adaptive-route row of the adaptive sub")
    check(share_of({"n_differ": 1, "n_a": 4, "n_b": 2}) == 0.25 and share_of({"n_differ": 0, "n_a": 0, "n_b": 0}) == 0.0, "share_of: over the longer list")
    cs = cycle_stats([{"a": 1}, {"a": 2}], [{"a": 1}, {"a": 3}, {"a": 4}])
    check(cs["n_differ"] == 2 and cs["first"] == 1 and near(cs["share"], 2.0 / 3.0) and cycle_stats([], [])["share"] == 0.0, "cycle_stats: positions that differ plus the length gap, over the longer list")
    a, b = _st_mdoc("C", "r", {}, _st_cyc(3)), _st_mdoc("C", "r", {}, _st_cyc(3))
    check(differing_sections(a, b) == [] and differing_sections(a, dict(b, ticks=5)) == ["ticks"] and differing_sections(a, dict(b, cycles_raw=_st_cyc(3, 1.0), leg={"x": 1})) == ["cycles_raw", "leg"] and differing_sections(a, dict(b, arm="other", catalog="Z")) == [],
          "differing_sections: the data sections only, not the identity fields")
    check(expected_card(by["M1"]) == "T215_PASSPORT_GBPCHF/ac949a15" and expected_card(m2) == "V9_GBPCHF_CONS/ea97d832", "expected_card: the champion's for a patch route, the incumbent's own for a direct twin")


def _st_judge(check, near) -> None:
    env, rows, picks, docs, state, local = _st_mini_world()
    by = dict((t, r) for t, r, _w in picks)
    m1, m2, m3, m4 = by["M1"], by["M2"], by["M3"], by["M4"]
    base = _st_icfg()
    inc = _st_icfg(grid_step_base_pips_buy=42, take_proffit_base_pips_sell=30)
    d1, d0 = docs[doc_path_of(m1)], docs[control_path_of(m1)]
    j = judge_mini("M1", m1, d1, {"wall_s": 7, "maxrss_mb": 8}, "arm", d0, "the S1d champion control", base, inc)
    check(j["ok"] and j["fail"] == [] and j["diff"]["share"] == 1.0 and j["n365"] == 0 and j["hang_free"] and j["wall_s"] == 7 and j["maxrss_mb"] == 8 and j["run_s"] == 150.0 and j["static_ok"], "judge_mini: a good arm passes: %s" % j["fail"])
    check(any("HELD 2 of 2" in ln for ln in j["lines"]) and any("rebuilds the incumbent's config: yes" in ln for ln in j["lines"]) and any("card of the run T215_PASSPORT_GBPCHF/ac949a15" in ln for ln in j["lines"]), "judge_mini: the lines name the held fields, the rebuild and the card")
    check(judge_mini("M1", m1, None, None, "arm", d0, "x", base, inc)["fail"] == ["no farm document"], "judge_mini: no document")
    check("config_patch differs" in " ".join(judge_mini("M1", m1, dict(d1, config_patch={"grid_step_base_pips_buy": 1}), None, "arm", d0, "x", base, inc)["fail"]), "judge_mini: another patch fails")
    jn = judge_mini("M1", m1, dict(d1, config_patch={"grid_step_base_pips_buy": 42, "take_proffit_base_pips_sell": 31}), None, "arm", d0, "x", base, inc)
    check(any("NOT HELD: take_proffit_base_pips_sell" in ln for ln in jn["lines"]) and any("take_proffit_base_pips_sell: asked 30, the document holds 31" in x for x in jn["fail"]), "judge_mini: a field that is not held is named")
    check("ran on OTHER/zzzzzzzz, the row names T215_PASSPORT_GBPCHF/ac949a15" in " ".join(judge_mini("M1", m1, dict(d1, catalog="OTHER", run_id="zzzzzzzz"), None, "arm", d0, "x", base, inc)["fail"]), "judge_mini: the document ran on another card")
    check("is not the incumbent's config" in " ".join(judge_mini("M1", m1, d1, None, "arm", d0, "x", base, _st_icfg(grid_step_base_pips_buy=1))["fail"]) and any("rebuilds the incumbent's config: NO" in ln for ln in judge_mini("M1", m1, d1, None, "arm", d0, "x", base, _st_icfg(grid_step_base_pips_buy=1))["lines"]),
          "judge_mini: champion config + the document's patch must rebuild the incumbent's config")
    check(judge_mini("M1", m1, d1, None, "arm", d0, "x", None, inc)["ok"] and judge_mini("M1", m1, d1, None, "arm", d0, "x", base, None)["ok"], "judge_mini: the rebuild is only asked when both configs are known")
    check("static / driver" in " ".join(judge_mini("M1", m1, dict(d1, driver="interleaved"), None, "arm", d0, "x", base, inc)["fail"]) and "static / driver" in " ".join(judge_mini("M1", m1, dict(d1, static=True), None, "arm", d0, "x", base, inc)["fail"]), "judge_mini: the route and the driver of the document")
    check(judge_mini("M1", m1, d1, None, "arm", None, "the control", base, inc)["fail"] == ["the reference document is not available"], "judge_mini: a missing reference fails")
    same = dict(d1, cycles_raw=d0["cycles_raw"])
    js = judge_mini("M1", m1, same, None, "arm", d0, "the control", base, inc)
    check(not js["ok"] and "did not fire" in " ".join(js["fail"]) and js["diff"]["n_differ"] == 0, "judge_mini: an arm whose cycles are the reference's did not fire")
    one_in_hundred = _st_cyc(100)
    one = [dict(c) for c in one_in_hundred]
    one[3]["profit"] += 1.0
    check(judge_mini("M1", m1, dict(d1, cycles_raw=one), None, "arm", dict(d0, cycles_raw=one_in_hundred), "x", base, inc)["ok"], "judge_mini: 1 position of 100 is exactly the bar (inclusive)")
    two_hundred = _st_cyc(200)
    two = [dict(c) for c in two_hundred]
    two[3]["profit"] += 1.0
    check(not judge_mini("M1", m1, dict(d1, cycles_raw=two), None, "arm", dict(d0, cycles_raw=two_hundred), "x", base, inc)["ok"], "judge_mini: 1 position of 200 is under the bar")
    long = judge_mini("M1", m1, dict(d1, cycles_raw=_st_cyc(10, 0.5, hours=24.0 * 365)), None, "arm", d0, "x", base, inc)
    check(long["n365"] == 10 and long["hang_free"] is False and judge_mini("M1", m1, dict(d1, cycles_raw=_st_cyc(10, 0.5, hours=24.0 * 365 - 1)), None, "arm", d0, "x", base, inc)["n365"] == 0, "judge_mini: baskets of 365 days or more")
    # same
    d2 = docs[doc_path_of(m2)]
    jm = judge_mini("M2", m2, d2, None, "same", d1, "M1 (the patch route)", base, None)
    check(jm["ok"] and jm["sections_differ"] == [] and jm["diff"]["n_differ"] == 0 and jm["kind"] == "direct", "judge_mini: the direct route is the same run as the patch route")
    check(not judge_mini("M2", m2, dict(d2, ticks=7), None, "same", d1, "M1", base, None)["ok"] and not judge_mini("M2", m2, dict(d2, cycles_raw=_st_cyc(10, 0.9)), None, "same", d1, "M1", base, None)["ok"]
          and "not the same run" in " ".join(judge_mini("M2", m2, dict(d2, ticks=7), None, "same", d1, "M1", base, None)["fail"]), "judge_mini: another section or other cycles is not the same run")
    check("ran on" in " ".join(judge_mini("M2", m2, dict(d2, catalog="T215_PASSPORT_GBPCHF", run_id="ac949a15"), None, "same", d1, "M1", base, None)["fail"]), "judge_mini: the direct twin must run on the incumbent's own card")
    check(judge_mini("M2", m2, d2, None, "same", None, "M1", base, None)["fail"] == ["the reference document is not available"], "judge_mini: 'same' without its reference fails")
    # parity
    d3 = docs[doc_path_of(m3)]
    pc = T14.compare_docs(local, d3)
    jp = judge_mini("M3", m3, d3, None, "parity", None, "", base, None, pc)
    check(jp["ok"] and jp["identical"] is True and any("BIT-IDENTICAL" in ln for ln in jp["lines"]), "judge_mini: a farm document bit-identical to the local one passes")
    pc2 = T14.compare_docs(dict(local, cycles_raw=_st_cyc(8, 0.3)), d3)
    jp2 = judge_mini("M3", m3, d3, None, "parity", None, "", base, None, pc2)
    check(not jp2["ok"] and jp2["identical"] is False and "not bit-identical to the local document (first differing cycle 0)" in " ".join(jp2["fail"]) and any("DIFFERENT" in ln for ln in jp2["lines"]), "judge_mini: a document that differs from the local one fails and names the first differing cycle")
    check("not proven" in " ".join(judge_mini("M3", m3, d3, None, "parity", None, "", base, None, None)["fail"]), "judge_mini: without a local document the pair's path is not proven")
    # mini80
    ok = {"ok": True}
    r1, r2, r3, r4 = dict(ok, diff={"share": 0.5, "n_differ": 5}), dict(ok, diff={"share": 0.0, "n_differ": 0}, sections_differ=[]), dict(ok, identical=True), dict(ok, diff={"share": 0.02, "n_differ": 1})
    allr = {"M1": r1, "M2": r2, "M3": r3, "M4": r4}
    info = {"core_equal": True}
    check(mini80(allr, info) is True and mini80(dict(allr, M1=dict(r1, ok=False)), info) is False and mini80(dict(allr, M2=dict(r2, sections_differ=["ticks"])), info) is False and mini80(dict(allr, M2=dict(r2, diff={"share": 0.1, "n_differ": 1})), info) is False
          and mini80(dict(allr, M1=dict(r1, diff={"share": 0.0099, "n_differ": 1})), info) is False and mini80(dict(allr, M4=dict(r4, diff={"share": 0.0099, "n_differ": 1})), info) is False and mini80(dict(allr, M3=dict(r3, identical=False)), info) is False
          and mini80(allr, {"core_equal": False}) is False and mini80({"M1": r1}, info) is None and mini80(allr, {}) is None, "mini80: the truth table")
    check(mini80(dict(allr, M1=dict(r1, diff={"share": 0.01, "n_differ": 1}), M4=dict(r4, diff={"share": 0.01, "n_differ": 1})), info) is True, "mini80: the 1 percent bars are inclusive")
    items = scored_mini_items([dict(r1, tag="M1"), dict(r2, tag="M2"), dict(r3, tag="M3"), dict(r4, tag="M4")], info)
    check(len(items) == 2 and "(80) HIT" in items[1] and "need the full plan" in items[0] and "M3 bit-identical to the local noop: True" in items[1], "scored_mini_items: (80) scored by its text: %s" % items[1][:200])
    its2 = scored_mini_items([dict(r1, tag="M1")], {})
    check("(80) NOT SCORABLE" in its2[1], "scored_mini_items: (80) is not scorable without its jobs")
    check(word_pass(None) == "not run" and word_pass({"ok": True}) == "PASS" and word_pass({"ok": False}) == "FAIL", "word_pass")
    check(item(9, "t", True, "v")["hit"] is True and PRED_TEXT[80].startswith("MINI (adaptive") and sorted(PRED_TEXT) == list(range(80, 90)), "item and PRED_TEXT")
    check(doc_path_of(m1).endswith("GBPCHF_inc_ea97d832_2010-05-20_2014-12-01.farm.json.gz") and control_path_of(m1).replace(os.sep, "/").endswith("/s1d/GBPCHF_noop_2010-05-20_2014-12-01.farm.json.gz")
          and doc_path_of(m2).endswith("GBPCHF_incdir_ea97d832_2010-05-20_2014-12-01.farm.json.gz"), "doc_path_of, control_path_of: the farm document paths of a row")


def _st_mini_e2e(check, near) -> None:
    with tempfile.TemporaryDirectory() as td:
        plan = os.path.join(td, "plan.json")
        paths = dict(PLAN_PATH=plan, STATE_PATH=os.path.join(td, "state.json"), MINI_REPORT=os.path.join(td, "mini.txt"), LOG_DIR=td)
        env, rows, picks, docs, state, local = _st_mini_world(read_text=lambda p: "ПРОВЕРКА ТЕКСТА" if p.endswith("plain_mini_ru.txt") else None)
        S1.write_plan(rows, plan)
        by = dict((t, r) for t, r, _w in picks)
        with _st_patched(**paths):
            with _st_patched_attrs(S1, cached_cards=lambda: contextlib.nullcontext()):
                check(cmd_mini(env, dry=True) == 0 and state["ran"] == [] and sum(1 for m in state["out"] if m.startswith("  M")) == 4 and any("patch of 2 fields" in m for m in state["out"]) and any("mini-run: M1 inc GBPCHF inc_ea97d832" in m for m in state["out"]),
                      "cmd_mini --dry: the four picks are listed and nothing runs: %s" % state["out"][:3])
                state["out"].clear()
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cmd_mini(env, wait_hours=0.0)
                text = io.open(paths["MINI_REPORT"], encoding="utf-8").read()
                check(rc == 0 and state["ran"] == ["inc_ea97d832", "incdir_ea97d832", "noop", "inc_da7a88f3"], "cmd_mini: the four jobs run in order, one at a time, and the exit code is 0: %s rc=%s" % (state["ran"], rc))
                check("SUMMARY: 4 of 4 jobs PASS; failed: none" in text and "(80) HIT" in text and "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes" in text and buf.getvalue() == text + chr(10), "cmd_mini: the report: summary, prediction (80) HIT, the core line, printed as written")
                check(text.startswith("T-619 INCUMBENTS: THE JUDGED MINI-RUN") and "\n" + PROV + ": written " in text and rel(plan) in text and ("(sha256 " + S1.file_sha(plan)[:12] + ")") in text and ("script md5 " + script_md5()) in text and "farm code tree digest treedigest12 (check-code exit 0)" in text
                      and ("written " + PRED_STAMP + " BEFORE any job") in text, "cmd_mini: the title and the origin line")
                check("IN PLAIN WORDS" in text and "ПРОВЕРКА ТЕКСТА" in text and "PREDICTIONS (80)-(89)" in text and "CAVEATS" in text and "THE NUMBERS OF THE MINI JOBS" in text, "cmd_mini: the plain paragraph (when written), the predictions, the numbers and the caveats are in the report")
                check("M1 inc  GBPCHF early  arm inc_ea97d832" in text and "M2 direct  GBPCHF early  arm incdir_ea97d832" in text and "M3 noop  EURUSD early  arm noop" in text and "M4 inc  EURUSD early  arm inc_da7a88f3" in text and text.count("MemAvailable at the start: 177.0 GB") == 4,
                      "cmd_mini: one block per job with the memory it started with")
                check("M1 GBPCHF early: the incumbent -> the champion is read in the full plan; here, inc_ea97d832 against its champion control" in text and "yearly ratio 0.450 -> 0.400 (loss)" in text and "yearly ratio 0.400 -> 0.450" not in text and "M4 EURUSD early" in text and "against M3: " in text and "(tie)" in text, "cmd_mini: the unit lines of the numbers section")
                st = load_json(paths["STATE_PATH"])
                check(st["mem"] == {"M1": 177.0, "M2": 177.0, "M3": 177.0, "M4": 177.0} and st["plan"] == S1.file_sha(plan)[:12], "cmd_mini: the memory of every start is kept with the plan sha")
                state["ran"].clear()
                state["out"].clear()
                check(cmd_mini(env) == 0 and state["ran"] == [] and sum(1 for m in state["out"] if "already written" in m) == 4, "cmd_mini: a second invocation finds every document written and starts nothing")
                state["mem"] = 10.0
                check(cmd_mini(env, report_only=True) == 0 and "check-code exit n/a (report-only)" in io.open(paths["MINI_REPORT"], encoding="utf-8").read() and "MemAvailable at the start: 177.0 GB" in io.open(paths["MINI_REPORT"], encoding="utf-8").read(), "cmd_mini --report-only: no job, no check-code, the memory readings of the earlier invocation are kept")
                state["mem"] = 177.0
            # refusals and failures
            envs = []

            def fresh(**kw):
                e, r, pk, d, s, loc = _st_mini_world(**kw)
                S1.write_plan(r, plan)
                return e, d, s
            with _st_patched_attrs(S1, cached_cards=lambda: contextlib.nullcontext()):
                e, d, s = fresh()
                s["core"] = "deadbeef"
                check(cmd_mini(e) == 2 and s["ran"] == [] and any("REFUSED: the local core is deadbeef" in m for m in s["out"]), "cmd_mini: a local core that is not the expected one refuses (2)")
                e, d, s = fresh()
                s["check_rc"] = 1
                check(cmd_mini(e) == 2 and s["ran"] == [] and any("--check-code exited 1" in m for m in s["out"]), "cmd_mini: --check-code that fails refuses (2)")
                e, d, s = fresh(exists=lambda p: False)
                check(cmd_mini(e) == 2 and s["ran"] == [] and any("PROBLEM" in m for m in s["out"]), "cmd_mini: a plan that fails its lint refuses (2)")
                e, d, s = fresh()
                s["mem"] = 50.0
                check(cmd_mini(e) == 1 and s["ran"] == [] and any("M1 not started: MemAvailable 50.0 GB" in m for m in s["out"]), "cmd_mini: under 70 GB nothing starts and the exit code is 1")
                e, d, s = fresh()
                m2p = [p for p in d if "incdir" in p][0]
                d[m2p] = dict(d[m2p], cycles_raw=_st_cyc(10, 0.9))
                check(cmd_mini(e) == 1 and "FAIL: not the same run as M1" in io.open(paths["MINI_REPORT"], encoding="utf-8").read() and "(80) MISS" in io.open(paths["MINI_REPORT"], encoding="utf-8").read(), "cmd_mini: a direct twin that is not the patch route's run fails the mini-run and misses (80)")
                e, d, s = fresh()
                s["farm_core"] = "cafebabe"
                check(cmd_mini(e) == 1 and "equal NO" in io.open(paths["MINI_REPORT"], encoding="utf-8").read() and "(80) MISS" in io.open(paths["MINI_REPORT"], encoding="utf-8").read(), "cmd_mini: a farm core that is not the local one fails and misses (80)")

                def boom(farm):
                    raise OSError("ssh down")
                e, d, s = fresh(farm_core=boom)
                check(cmd_mini(e) == 1 and any("the farm core could not be read (OSError: ssh down)" in m for m in s["out"]), "cmd_mini: a farm that cannot tell its core is said, and the mini-run fails")
                e, d, s = fresh()
                s["ran"] = []
                dd = dict(d)
                ld = [p for p in dd if p.endswith("GBPCHF_noop_2010-05-20_2014-12-01.farm.json.gz") and "s1d" in p.replace(os.sep, "/")]
                for p in ld:
                    del d[p]
                check(cmd_mini(e) == 1 and "FAIL: the reference document is not available" in io.open(paths["MINI_REPORT"], encoding="utf-8").read() and "a document is missing" in io.open(paths["MINI_REPORT"], encoding="utf-8").read(), "cmd_mini: a missing champion control fails M1 and the numbers say a document is missing")
            os.remove(plan)
            try:
                cmd_mini(env)
                check(False, "cmd_mini: a missing plan file must stop")
            except SystemExit as ex:
                check("plan file" in str(ex) and "--plan --write" in str(ex), "cmd_mini: a missing plan file stops and says what to run")
        # the wrapper uses the card cache of the launcher
        used = []

        @contextlib.contextmanager
        def cc():
            used.append(1)
            yield
        with _st_patched(PLAN_PATH=os.path.join(td, "none.json")), _st_patched_attrs(S1, cached_cards=cc):
            try:
                cmd_mini(env, dry=True)
            except SystemExit:
                pass
        check(used == [1], "cmd_mini: runs inside t613_stage1.cached_cards()")
    L = render_mini([{"tag": "M1", "kind": "inc", "sym": "S", "era": "early", "arm": "a", "ok": False, "fail": ["why not"], "lines": ["    line"]}], {"when": "W", "md5": "m", "tree": "t", "check_rc": 0, "plan_sha": "p", "why": {}, "mem": {}, "core": "CORE"}, ["  n"], ["CAVEATS"]).splitlines()
    check(L[0].startswith("T-619 INCUMBENTS: THE JUDGED MINI-RUN") and "IN PLAIN WORDS" not in "\n".join(L) and "    FAIL: why not" in L and "    line" in L and "SUMMARY: 0 of 1 jobs PASS; failed: M1 (why not)" in L and "  n" in L and "  CORE" in L and L[-1] == "CAVEATS"
          and any("not read in this invocation" in x for x in L), "render_mini: a failed job, no plain paragraph without one, the caveats last")


def _st_c(sym, era, word, route="adaptive", role="primary", p_y=0.5, a_y=0.6, p_floor=100.0, a_floor=120.0, p_tr=100, a_tr=150, d_closed=10.0, d_mark=5.0, blocks=None, inc="ea97d832", p_n365=0, a_n365=0, p_stuck=0.0, a_stuck=0.0) -> dict:
    p = _st_u(1000.0, 0.0, p_floor, p_y, trades=p_tr, n365=p_n365, stuck=p_stuck)
    a = _st_u(1000.0 + d_closed, d_mark, a_floor, a_y, trades=a_tr, n365=a_n365, stuck=a_stuck)
    return {"sym": sym, "era": era, "route": route, "stage": 1, "role": role, "family": "V9" if role == "primary" else "V8", "inc": inc, "word": word, "p": p, "a": a, "d_closed": d_closed, "d_mark": d_mark, "d_income": d_closed + d_mark,
            "floor_ratio": (a_floor / p_floor) if p_floor else None, "blocks": {"2011H1": d_closed} if blocks is None else blocks}


_WORDS2 = {"PAYS": ("win", "win"), "NOT_PAY": ("loss", "loss"), "SPLIT": ("win", "loss"), "TIE": ("tie", "tie")}


def _st_legs_cells(spec: dict, route: str = "adaptive", role: str = "primary") -> list:
    out = []
    for sym, w in spec.items():
        for era, word in zip(ERAS, _WORDS2[w]):
            out.append(_st_c(sym, era, word, route=route, role=role))
    return out


def _st_blocks(check, near) -> None:
    check(block_label("2022-09-03T10:00:00") == "2022H2" and block_label("2022-06-30T23:59:59") == "2022H1" and block_label("2022-07-01T00:00:00") == "2022H2" and block_label("2022-01-01T00:00:00") == "2022H1", "block_label: the calendar half-year")
    cp = closed_pairs([{"close_time": "2011-02-03T10:20:30.123456", "profit": 2}, {"close_time": "", "profit": 1}, {"profit": 1}, {"close_time": "2011-02-04T00:00:00", "profit": None}, {"close_time": "2011-02-05T00:00:00", "profit": 3.5, "closed": False},
                       {"close_time": "2011-02-06T00:00:00", "profit": -1.5, "closed": True}, {"close_time": "2011-02-07T00:00:00", "profit": 4}])
    check(cp == [("2011-02-03T10:20:30", 2.0), ("2011-02-06T00:00:00", -1.5), ("2011-02-07T00:00:00", 4.0)] and closed_pairs(None) == [], "closed_pairs: closed cycles with a close time and a profit, the time cut to the second, the profit a float")
    bd = block_deltas([("2011-03-01T00:00:00", 10.0), ("2012-09-01T00:00:00", 2.0)], [("2011-04-01T00:00:00", 4.0), ("2013-01-01T00:00:00", 1.0)])
    check(bd == {"2011H1": 6.0, "2012H2": 2.0, "2013H1": -1.0}, "block_deltas: the arm minus the parent by half-year: %s" % bd)
    check(fewest_blocks({"a": 10.0, "b": 5.0, "c": -3.0, "d": 1.0}) == (1, 10.0, 13.0) and fewest_blocks({"a": 10.0, "b": 5.0, "c": -3.0, "d": 1.0}, 1.0) == (2, 15.0, 13.0), "fewest_blocks: the largest blocks in the direction of the total until the share is reached")
    check(fewest_blocks({"a": -10.0, "b": -5.0, "c": 3.0}) == (1, -10.0, -12.0) and fewest_blocks({"a": 5.0, "b": -5.0}) == (0, 0.0, 0.0) and fewest_blocks({}) == (0, 0.0, 0.0), "fewest_blocks: a negative total, a zero total, nothing")
    check(fewest_blocks({"a": 10.0, "b": -4.0}, 2.0) == (1, 10.0, 6.0) and fewest_blocks({"b": 1.0, "a": 1.0}, 1.0)[0] == 2, "fewest_blocks: blocks against the direction are never taken; ties by name")
    check(first_block_share({"a": 6.0, "b": -1.0}, "a") == 1.2 and first_block_share({"a": 6.0, "b": -6.0}, "a") is None and first_block_share({"a": 6.0, "b": 4.0}, "zz") == 0.0, "first_block_share")


def _st_cells(check, near) -> None:
    row = {"sym": "GBPCHF", "era": "early", "route": "adaptive", "stage": 1, "role": "primary", "incumbent": {"family": "V9", "run_id": "ea97d832zz"}}
    p, a = _st_u(1000.0, 10.0, 100.0, 0.40, trades=100, n365=2, stuck=30.0), _st_u(1100.0, 5.0, 120.0, 0.60, trades=150, n365=1, stuck=0.0)
    c = cell_of(row, p, a, {"2011H1": 100.0})
    check(c["word"] == "win" and c["d_closed"] == 100.0 and c["d_mark"] == -5.0 and c["d_income"] == 95.0 and near(c["floor_ratio"], 1.2) and c["inc"] == "ea97d832" and c["family"] == "V9" and c["blocks"] == {"2011H1": 100.0}
          and c["p"]["yearly"] == 0.40 and c["a"]["n365"] == 1 and set(c["p"]) == set(UNIT_KEYS) and (c["sym"], c["era"], c["route"], c["stage"], c["role"]) == ("GBPCHF", "early", "adaptive", 1, "primary"), "cell_of: the champion (arm) against the incumbent (baseline): %s" % c)
    check(cell_of(row, p, dict(a, yearly=0.30), {})["word"] == "loss" and cell_of(row, p, dict(a, yearly=0.40), {})["word"] == "tie" and cell_of(row, dict(p, yearly=None), a, {})["word"] is None and cell_of(row, dict(p, floor=0.0), a, {})["floor_ratio"] is None, "cell_of: win / loss / tie / no word, no ratio over a zero floor")
    ul = unit_line(_st_u(100.0, 5.0, 50.0, 0.40, trades=120, n365=2, stuck=30.0), _st_u(130.0, 8.0, 60.0, 0.45, trades=150, n365=1, stuck=0.0))
    check(ul == "closed 100 -> 130 (+30), end mark +3, income 105 -> 138, floor 50 -> 60, trades 120 -> 150, baskets 2 -> 1, stuck days 30 -> 0, yearly ratio 0.400 -> 0.450 (win)", "unit_line: closed profit and end mark as differences, every column: %s" % ul)
    env, f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env)
    calls = []

    def unit_of(path, sym, era, b=None):
        calls.append(path)
        bn = os.path.basename(path).split("_")
        if bn[1] == "noop":
            return _st_u(1000.0, 10.0, 100.0, 0.50, trades=200)
        if bn[2] == "ea97d832" and era == "mid" and sym == "GBPCHF" and "/t619i/" in path.replace(os.sep, "/"):
            return None
        return _st_u(900.0, 5.0, 100.0, 0.60 if bn[2] == "fa792d92" else 0.40, trades=100)

    def doc_cycles(path):
        return [("2011-03-01T00:00:00", 10.0)] if os.path.basename(path).split("_")[1] == "noop" else [("2011-03-01T00:00:00", 4.0), ("2012-09-01T00:00:00", 1.0)]
    envc, _f = _st_env(unit_of=unit_of, doc_cycles=doc_cycles)
    data = collect(envc, rows)
    check(len(data["cells"]) == 15 and len(data["missing"]) == 1 and data["missing"][0]["sym"] == "GBPCHF" and data["missing"][0]["era"] == "mid" and data["missing"][0]["stage"] == 1, "collect: a cell per incumbent row; a row whose document has no unit is missing: %d cells, %d missing" % (len(data["cells"]), len(data["missing"])))
    check(len(calls) == len(set(calls)) and len(calls) == 28, "collect: every document is read once (the champion's document is shared by the V9 and V8 rows): %d reads" % len(calls))
    prim = group(data["cells"])
    check(sorted((c["sym"], c["era"]) for c in prim) == [("EURCAD", "early"), ("EURCAD", "mid"), ("EURUSD", "early"), ("EURUSD", "mid"), ("GBPCHF", "early")] and all(c["word"] == "win" for c in prim), "group: primary adaptive cells; the champion (0.50) beats the V9 incumbents (0.40)")
    sec = group(data["cells"], "secondary", "adaptive")
    check(len(sec) == 2 and all(c["word"] == "loss" and c["family"] == "V8" for c in sec) and len(group(data["cells"], "primary", "static")) == 6 and len(group(data["cells"], "secondary", "static")) == 2, "group: the V8 incumbent (0.60) beats the champion; the static twin cells")
    check(prim[0]["blocks"] == {"2011H1": 6.0, "2012H2": -1.0} and near(prim[0]["floor_ratio"], 1.0) and prim[0]["d_closed"] == 100.0 and prim[0]["d_mark"] == 5.0, "collect: the blocks are champion minus incumbent closed profit by half-year; the difference of closed profit and end mark")
    envm, _f = _st_env(unit_of=lambda path, sym, era, b=None: None, doc_cycles=doc_cycles)
    dm = collect(envm, rows)
    check(dm["cells"] == [] and len(dm["missing"]) == 16, "collect: no unit, no cell, every inc row missing (the noop rows are not cells)")
    import gzip
    with tempfile.TemporaryDirectory() as td:
        dp = os.path.join(td, "d.farm.json.gz")
        with gzip.open(dp, "wt", encoding="utf-8") as fh:
            json.dump({"cycles_raw": _st_cyc(3)}, fh)
        check(doc_closed_pairs(dp) == [("2011-02-01T10:00:00", 0.0), ("2011-02-02T10:00:00", 1.0), ("2011-02-03T10:00:00", 2.0)], "doc_closed_pairs: the closed cycles of a farm document")


def _st_family(check, near) -> None:
    table = {("win", "win"): "PAYS", ("win", "tie"): "PAYS", ("tie", "win"): "PAYS", ("tie", "tie"): "TIE", ("loss", "tie"): "NOT_PAY", ("tie", "loss"): "NOT_PAY", ("loss", "loss"): "NOT_PAY", ("win", "loss"): "SPLIT", ("loss", "win"): "SPLIT",
             (None, "win"): "PARTIAL", ("win", None): "PARTIAL", (None, None): "PARTIAL"}
    check(all(leg_word(list(k)) == v for k, v in table.items()) and leg_word(["win"]) == "PARTIAL" and leg_word([]) == "PARTIAL", "leg_word: every pair of era words")
    cells = [_st_c("A", "early", "win"), _st_c("A", "mid", "loss"), _st_c("B", "early", "tie"), _st_c("C", "mid", "win")]
    check(leg_word_table(cells) == {"A": "SPLIT", "B": "PARTIAL", "C": "PARTIAL"} and list(leg_word_table(cells)) == ["A", "B", "C"], "leg_word_table: the words per leg, sorted")
    exp = {0: (0, 0), 1: (0, 1), 2: (0, 2), 3: (1, 3), 4: (1, 3), 5: (2, 4), 6: (2, 5), 7: (3, 5), 8: (3, 6), 10: (4, 7), 20: (9, 14)}
    check(all(thresholds(n) == v for n, v in exp.items()), "thresholds: floor(0.45 n) and ceil(0.70 n): 7 legs give 3 and 5 as the brief says: %s" % dict((n, thresholds(n)) for n in exp))
    rf = route_family({"A": "PAYS", "B": "PAYS", "C": "NOT_PAY"})
    check(rf["verdict"] == "PER_LEG" and rf["n"] == 3 and rf["pays"] == 2, "route_family: three legs are a per-leg reading")
    w4 = lambda k: dict(zip("ABCD", ["PAYS"] * k + ["NOT_PAY"] * (4 - k)))           # noqa: E731
    check([route_family(w4(k))["verdict"] for k in range(5)] == ["NOT_PAY", "NOT_PAY", "SPLIT", "PAYS", "PAYS"], "route_family: four legs: bars 1 and 3")
    w5 = lambda k: dict(zip("ABCDE", ["PAYS"] * k + ["SPLIT"] * (5 - k)))           # noqa: E731
    check([route_family(w5(k))["verdict"] for k in range(6)] == ["NOT_PAY", "NOT_PAY", "NOT_PAY", "SPLIT", "PAYS", "PAYS"], "route_family: five legs: bars 2 and 4")
    rp = route_family({"A": "PAYS", "B": "PAYS", "C": "PAYS", "D": "PAYS", "E": "PARTIAL"})
    check(rp["n"] == 4 and rp["words"] == {"A": "PAYS", "B": "PAYS", "C": "PAYS", "D": "PAYS"} and rp["verdict"] == "PAYS" and (rp["lo"], rp["hi"]) == (1, 3), "route_family: a PARTIAL leg is not scored")
    legs4 = dict(zip("ABCD", ["NOT_PAY"] * 4))
    w, a, s = family_word(_st_legs_cells(legs4) + _st_legs_cells(legs4, "static"))
    check(w == "NOT_PAY" and a["verdict"] == "NOT_PAY" and s["verdict"] == "NOT_PAY", "family_word: both routes say 'does not pay'")
    w, _a, _s = family_word(_st_legs_cells(dict(zip("ABCD", ["PAYS"] * 4))) + _st_legs_cells(legs4, "static"))
    check(w == "SPLIT", "family_word: the routes disagree")
    w, _a, _s = family_word(_st_legs_cells(dict(zip("ABCD", ["PAYS"] * 4))) + _st_legs_cells(dict(zip("ABCD", ["PAYS"] * 4)), "static"))
    check(w == "PAYS", "family_word: both routes say 'pays'")
    w, _a, s = family_word(_st_legs_cells(legs4))
    check(w == "PER_LEG" and s["n"] == 0, "family_word: without the static twin there is no family word")
    w, _a, _s = family_word(_st_legs_cells(dict(zip("ABC", ["PAYS"] * 3))) + _st_legs_cells(dict(zip("ABCD", ["PAYS"] * 4)), "static"))
    check(w == "PER_LEG", "family_word: three legs on a route make it a per-leg reading")
    w, _a, _s = family_word(_st_legs_cells(dict(zip("ABCDE", ["PAYS", "PAYS", "PAYS", "SPLIT", "SPLIT"]))) + _st_legs_cells(dict(zip("ABCDE", ["PAYS", "PAYS", "PAYS", "SPLIT", "SPLIT"])), "static"))
    check(w == "SPLIT", "family_word: both routes between the bars")
    check(near(min_sign_p(3), 0.25) and near(min_sign_p(4), 0.125) and near(min_sign_p(6), 0.03125) and math.isnan(min_sign_p(2)), "min_sign_p: the smallest p n legs can give (all of one sign)")


def _st_preds(check, near) -> None:
    def cells_n(n, wins, **kw):
        return [_st_c("L%d" % i, "early", "win" if i < wins else "loss", **kw) for i in range(n)]
    h, v = p81(cells_n(6, 3))
    check(h is True and "won 3, tied 0, lost 3 of 6 cells (bar: won <= 3.0)" in v, "p81: 3 wins of 6 cells is at most half: %s" % v)
    check(p81(cells_n(6, 4))[0] is False and p81(cells_n(5, 2))[0] is True and p81(cells_n(5, 3))[0] is False and p81([])[0] is None and p81(cells_n(6, 0, route="static"))[0] is None, "p81: boundaries; no primary adaptive cell is not scorable; static cells are not read")
    fl = lambda n, hi: [_st_c("L%d" % i, "early", "win", a_floor=120.0 if i < hi else 80.0) for i in range(n)]           # noqa: E731
    check(p82(fl(5, 3))[0] is True and p82(fl(5, 2))[0] is False and p82(fl(10, 6))[0] is True and p82(fl(10, 5))[0] is False and p82([])[0] is None and "floor is above the incumbent's in 3 of 5 cells (bar >= 3.0)" in p82(fl(5, 3))[1], "p82: the champion's floor above the incumbent's in at least 60 percent")
    check(p82([_st_c("A", "early", "win", p_floor=0.0)])[0] is None and p82(fl(5, 3) + [_st_c("Z", "early", "win", p_floor=0.0)])[0] is True, "p82: a cell without a floor ratio is left out")
    tr = lambda n, more: [_st_c("L%d" % i, "early", "win", a_tr=150 if i < more else 100) for i in range(n)]           # noqa: E731
    check(p83(tr(10, 7))[0] is True and p83(tr(10, 6))[0] is False and p83(tr(5, 4))[0] is True and p83(tr(5, 3))[0] is False and p83([])[0] is None, "p83: the champion trades more in at least 70 percent (equal trades are not more)")
    check(p84(_st_legs_cells({"A": "PAYS", "B": "NOT_PAY", "C": "NOT_PAY", "D": "SPLIT"}))[0] is True and p84(_st_legs_cells({"A": "PAYS", "B": "PAYS", "C": "NOT_PAY", "D": "SPLIT"}))[0] is False
          and p84(_st_legs_cells({"A": "PAYS", "B": "NOT_PAY"}))[0] is False and p84(_st_legs_cells({"A": "NOT_PAY", "B": "NOT_PAY"}))[0] is True and p84([])[0] is None and p84([_st_c("A", "early", "win")])[0] is None, "p84: PAYS legs at most 45 percent of the scored legs (a PARTIAL leg is not scored)")
    check("A PAYS" in p84(_st_legs_cells({"A": "PAYS", "B": "NOT_PAY"}))[1] and "PAYS legs 1 of 2 scored (bar <= 0.90)" in p84(_st_legs_cells({"A": "PAYS", "B": "NOT_PAY"}))[1], "p84: the words are printed")
    h85, v85 = p85(_st_legs_cells({"A": "PAYS", "B": "SPLIT"}))
    check(h85 is True and "SPLIT legs: B of 2 scored" in v85 and p85(_st_legs_cells({"A": "PAYS", "B": "TIE"}))[0] is False and p85([])[0] is None, "p85: at least one SPLIT leg")
    a = _st_legs_cells({"A": "PAYS", "B": "NOT_PAY", "C": "SPLIT"})
    s_same = _st_legs_cells({"A": "PAYS", "B": "NOT_PAY", "C": "SPLIT"}, "static")
    h86, v86 = p86(a + s_same)
    check(h86 is True and "agrees in 6 of 6 cells that have both routes (bar >= 3.6)" in v86, "p86: static agrees with adaptive: %s" % v86)
    s_half = _st_legs_cells({"A": "NOT_PAY", "B": "PAYS", "C": "SPLIT"}, "static")
    check(p86(a + s_half)[0] is False and p86(a)[0] is None and p86(a + _st_legs_cells({"A": "PAYS"}, "static"))[0] is True, "p86: static mostly disagrees; no static cell is not scorable; only the cells that have both count")
    check(p86(_st_legs_cells({"A": "PAYS", "B": "PAYS", "C": "PAYS", "D": "PAYS", "E": "PAYS"}) + _st_legs_cells({"A": "PAYS", "B": "NOT_PAY", "C": "NOT_PAY", "D": "NOT_PAY", "E": "PAYS"}, "static"))[0] is False
          and p86(_st_legs_cells({"A": "PAYS", "B": "PAYS", "C": "PAYS", "D": "PAYS", "E": "PAYS"}) + _st_legs_cells({"A": "PAYS", "B": "PAYS", "C": "PAYS", "D": "NOT_PAY", "E": "NOT_PAY"}, "static"))[0] is True, "p86: 60 percent of the cells that have both is the bar (inclusive)")
    v8 = _st_legs_cells({"EURUSD": "PAYS"}, role="secondary")
    check(p87(_st_legs_cells({"EURUSD": "PAYS"}) + v8)[0] is True and p87(_st_legs_cells({"EURUSD": "NOT_PAY"}) + v8)[0] is False and p87(_st_legs_cells({"EURUSD": "PAYS"}))[0] is None
          and p87(_st_legs_cells({"GBPCHF": "PAYS"}) + v8)[0] is None and "EURUSD early: V9 win V8 win" in p87(_st_legs_cells({"EURUSD": "PAYS"}) + v8)[1], "p87: the word against V8 equals the word against V9 in every era")
    h88, v88 = p88([_st_c("GBPCHF", "early", "win", d_closed=10.0, d_mark=5.0), _st_c("GBPCHF", "mid", "loss", d_closed=-4.0, d_mark=-3.0)])
    check(h88 is True and "+8" in v88 and "closed +6, end mark +2" in v88 and p88([_st_c("GBPCHF", "early", "win", d_closed=1.0, d_mark=-3.0), _st_c("GBPCHF", "mid", "win", d_closed=0.0, d_mark=0.0)])[0] is False
          and p88([_st_c("GBPCHF", "early", "win")])[0] is None and p88([_st_c("EURCAD", "early", "win"), _st_c("EURCAD", "mid", "win")])[0] is None and p88([_st_c("GBPCHF", "early", "win", d_closed=0.0, d_mark=0.0), _st_c("GBPCHF", "mid", "win", d_closed=0.0, d_mark=0.0)])[0] is False,
          "p88: the pilot leg's income difference summed over the two eras must be positive (zero is not): %s" % v88)
    ties = lambda n, k: [_st_c("L%d" % i, "early", "tie" if i < k else "win") for i in range(n)]           # noqa: E731
    check(p89(ties(5, 1))[0] is True and p89(ties(5, 2))[0] is False and p89(ties(5, 0))[0] is True and p89([])[0] is None and "1 tied cells of 5 (bar <= 1)" in p89(ties(5, 1))[1], "p89: at most one tied cell")
    data = {"cells": a, "missing": []}
    its = score_items(data)
    check([i["id"] for i in its] == list(range(81, 90)) and all(i["alts"] == [] and not i.get("incomplete") for i in its) and its[0]["text"] == PRED_TEXT[81] and its[0]["hit"] is not None, "score_items: (81)-(89), complete")
    its2 = score_items({"cells": a, "missing": [{"x": 1}, {"x": 2}]})
    check(all(i.get("incomplete") and i["alts"][0].startswith("INCOMPLETE: 2 documents missing; the reading so far would be ") for i in its2), "score_items: an item is INCOMPLETE while a document is missing")
    pl = per_leg_lines([_st_c("GBPCHF", "early", "win"), _st_c("GBPCHF", "mid", "loss"), _st_c("EURCAD", "early", "tie")])
    check(len(pl) == len(PER_LEG) and "GBPCHF" in pl[0] and "early 0.40 | mid 0.45; observed early win | mid loss" in pl[0] and "observed early tie | mid not scored" in pl[1] and "observed early not scored | mid not scored" in pl[2], "per_leg_lines: the written probability beside the observed word")


def _st_tables(check, near) -> None:
    c = _st_c("GBPCHF", "early", "win", p_n365=1, a_n365=0, p_stuck=40.0, a_stuck=0.0)
    L = table_lines([c], "primary", "adaptive")
    check(L[0].startswith("TABLE  primary incumbents, adaptive route (the INCUMBENT -> the CHAMPION on the SAME window") and "yearly ratio inc -> champ" in L[1] and "trades" in L[1] and "baskets" in L[1] and "stuck d" in L[1], "table_lines: title and columns (trades, baskets, stuck days)")
    row = L[2]
    toks = ["GBPCHF", "early", "ea97d8", "0.500 -> 0.600", "+10", "+5", "100 -> 120", "100>150", "1>0", "40>0", "1000 -> 1015"]
    check(all(t in row for t in toks) and row.rstrip().endswith("win"), "table_lines: the row has the ratios, the differences of closed profit and end mark, floor, trades, baskets, stuck days, income, the word: %s" % row)
    check(L[3] == "  POOLED (reference only, one tape per leg and era): d closed +10, d end mark +5, floor 100 -> 120, trades 100 -> 150" and L[4] == "  LEG WORDS: GBPCHF PARTIAL", "table_lines: the pooled line is a reference; the leg word: %s" % L[3:])
    L2 = table_lines(_st_legs_cells({"A": "PAYS", "B": "NOT_PAY"}), "primary", "adaptive")
    check(L2[-1] == "  LEG WORDS: A PAYS, B NOT_PAY" and [ln.split()[0] for ln in L2[2:6]] == ["A", "A", "B", "B"] and "early" in L2[2] and "mid" in L2[3], "table_lines: the leg first, the era inside")
    check(len(table_lines([], "primary", "adaptive")) == 2 and table_lines([c], "secondary", "static")[0].startswith("TABLE  secondary incumbents, static route") and len(table_lines([c], "secondary", "static")) == 2, "table_lines: an empty group has no row")
    check(len(table_lines([c], "secondary", "adaptive")) == 2, "table_lines: only the cells of the asked role and route")
    prow = {}
    for y in range(2008, 2022):
        prow["champion|%d" % y] = {"income": 10.0, "trades": 5}
        prow["incumbent_v9|%d" % y] = {"income": 4.0 if y % 2 else 12.0, "trades": 3}
    Lp = table_lines([c, _st_c("GBPCHF", "mid", "loss")], "primary", "adaptive", prow)
    check(Lp[3].startswith("    PILOT REFERENCE GBPCHF early, clean-start calendar years 2010-2014 (5 years, NOT this window): income of liquidation champion +50, V9 incumbent +44, difference +6; trades 25 against 15; the champion won 2, lost 3 years")
          and Lp[5].startswith("    PILOT REFERENCE GBPCHF mid, clean-start calendar years 2015-2021 (7 years, NOT this window): income of liquidation champion +70, V9 incumbent +52, difference +18; trades 35 against 21; the champion won 4, lost 3 years")
          and sum(1 for x in Lp if "PILOT REFERENCE" in x) == 2, "table_lines: the pilot's years of each era stand under the pilot leg's rows of the primary adaptive table: %s" % Lp[2:6])
    other = [_st_c("EURCAD", "early", "win")]
    check(not any("PILOT" in x for x in table_lines(other, "primary", "adaptive", prow)) and not any("PILOT" in x for x in table_lines([c], "primary", "static", prow)) and not any("PILOT" in x for x in table_lines([c], "primary", "adaptive"))
          and not any("PILOT" in x for x in table_lines([c], "primary", "adaptive", {})) and not any("PILOT" in x for x in table_lines([dict(c, role="secondary")], "secondary", "adaptive", prow)), "table_lines: no pilot line for another leg, the static route, the secondary role, or without a pilot")
    check(pilot_era_sums({}, "early") is None and pilot_era_sums(prow, "mid")["span"] == (2015, 2021) and pilot_era_sums(prow, "early", "incumbent_v8") is None and pilot_era_sums({"champion|2012": {"income": 1.0}, "incumbent_v9|2012": {"income": 1.0}}, "early")["won"] == 0, "pilot_era_sums: the years of the era; a tie is neither won nor lost")
    none_yield = table_lines([_st_c("A", "early", "win", p_y=None)], "primary", "adaptive")
    check("n/a" in none_yield[2], "table_lines: a missing yearly ratio is n/a")


def _st_segments(check, near) -> None:
    cells = _st_legs_cells({"A": "PAYS", "B": "NOT_PAY"})
    L = segments_lines(cells, "primary", "adaptive")
    check(L[0].startswith("SEGMENTS of the primary adaptive cells") and "all 2 / 2; without A 0 / 2; without B 2 / 0" in L[1], "segments_lines: leave-one-leg-out of the won / lost counts: %s" % L[1])
    check("era early: won 1, tied 0, lost 1 of 2; d closed +20, d end mark +10" in L[2] and "tape-start half-year 2011H1 carries 1.00 of the closed-profit effect +20" in L[3] and "era mid  : won 1" in L[4], "segments_lines: the era split and the tape-start share: %s" % L[2:5])
    check("add to 50 percent of the pooled closed-profit effect +40: 1 (early 2011H1 +20, mid 2011H1 +20)" in L[-1], "segments_lines: the few blocks that carry the effect: %s" % L[-1])
    check(segments_lines([], "primary", "adaptive")[1] == "  no cell" and len(segments_lines([], "primary", "adaptive")) == 2, "segments_lines: no cell")
    cz = [_st_c("A", "early", "tie", d_closed=0.0, d_mark=0.0, blocks={})]
    Lz = segments_lines(cz, "primary", "adaptive")
    check(not any("tape-start" in x or "fewest" in x for x in Lz), "segments_lines: no blocks, no tape-start line; a zero effect, no block line")
    cs = [_st_c("A", "early", "win", blocks={"2011H1": 3.0, "2012H2": -1.0}), _st_c("B", "early", "win", blocks={"2010H2": 2.0})]
    check("tape-start half-year 2010H2 carries 0.50 of the closed-profit effect +4" in "\n".join(segments_lines(cs, "primary", "adaptive")), "segments_lines: the tape-start half-year is the earliest block of the era")


def _st_ll(check, near) -> None:
    cells = _st_legs_cells({"A": "PAYS", "B": "PAYS", "C": "PAYS"})
    eff = leg_effects(cells)
    check(sorted(eff) == ["A", "B", "C"] and all(near(v, 0.2) for v in eff.values()), "leg_effects: the change of the yearly ratio summed over the two eras: %s" % eff)
    check(leg_effects([_st_c("A", "early", "win")]) == {} and leg_effects([_st_c("A", "early", "win", p_y=None), _st_c("A", "mid", "win")]) == {} and leg_effects([]) == {}, "leg_effects: a leg missing an era (or a ratio) is left out")
    L = leg_or_law_lines(cells)
    check(L[0].startswith("LEG OR LAW (scripts/leg_or_law.py;") and "material from 0.05 points" in L[0] and L[1].startswith("  primary   adaptive A +0.200, B +0.200, C +0.200; the smallest p a sign test over 3 legs can give: 0.2500"), "leg_or_law_lines: the effects per leg and the smallest p: %s" % L[1])
    check("champ-inc primary adaptive" in "\n".join(L) and "СВОЙСТВО ПАРЫ" in "\n".join(L), "leg_or_law_lines: the word per leg effect vector (a large effect without a consistent sign is a property of the pair)")
    L2 = leg_or_law_lines(cells + _st_legs_cells({"A": "NOT_PAY"}, "static") + _st_legs_cells({"A": "PAYS"}, role="secondary"))
    check(sum(1 for x in L2 if x.startswith("  primary") or x.startswith("  secondary")) == 3 and "n/a (fewer than 3 legs)" in "\n".join(L2), "leg_or_law_lines: a vector per role and route that has a leg; fewer than 3 legs has no p")
    check(leg_or_law_lines([])[1] == "  no leg has both eras scored", "leg_or_law_lines: no leg")
    def word_of_effect(d):
        cs = []
        for s in "ABC":
            for era in ERAS:
                cs.append(_st_c(s, era, "win", p_y=0.5, a_y=0.5 + d))
        return "\n".join(leg_or_law_lines(cs))
    check("СВОЙСТВО ПАРЫ" in word_of_effect(0.0275) and "НИЧЕГО" in word_of_effect(0.0225) and "НИЧЕГО" not in word_of_effect(0.0275), "leg_or_law_lines: an effect of 0.055 points is material, 0.045 is not (material = 0.05)")
    six = _st_legs_cells(dict(zip("ABCDEF", ["PAYS"] * 6)))
    check("СВОЙСТВО ПАРЫ" not in "\n".join(leg_or_law_lines(six)) and ("ЗАКОН" in "\n".join(leg_or_law_lines(six))), "leg_or_law_lines: six legs of one sign can be a law")


def _st_pilot(check, near) -> None:
    rows = {}
    for y in range(2008, 2022):
        rows["champion|%d" % y] = {"income": 10.0, "trades": 5, "capital_piggy": 1.0}
        rows["incumbent_v9|%d" % y] = {"income": 4.0 if y % 2 else 12.0, "trades": 3}
    L = pilot_lines(rows)
    txt = "\n".join(L)
    check(L[0].startswith("PILOT REFERENCE (GBPCHF, docs/reports/T421_incumbent_history.json: clean-start CALENDAR YEARS") and "NOT comparable cell for cell" in L[0], "pilot_lines: the reference is labelled")
    r2 = [x for x in L if "2008-2009 (outside both eras)" in x and "incumbent_v9" in x][0]
    r3 = [x for x in L if "2010-2014 (the years of the early era)" in x and "incumbent_v9" in x][0]
    r4 = [x for x in L if "2008-2021 (all)" in x and "incumbent_v9" in x][0]
    check(" 2 years, income won 1 lost 1 tied 0; sum +20 against +16 (difference +4); trades 10 against 6" in r2, "pilot_lines: 2008-2009: %s" % r2)
    check(" 5 years, income won 2 lost 3 tied 0; sum +50 against +44 (difference +6); trades 25 against 15" in r3, "pilot_lines: the years of the early era: %s" % r3)
    check("14 years, income won 7 lost 7 tied 0; sum +140 against +112 (difference +28); trades 70 against 42" in r4 and "incumbent_v8" not in txt and "2015-2021 (the years of the mid era)" in txt, "pilot_lines: all years; a missing V8 arm prints no V8 line")
    rows2 = dict(rows)
    for y in range(2008, 2022):
        rows2["incumbent_v8|%d" % y] = {"income": 10.0, "trades": 1}
    check(any("incumbent_v8" in x and "tied 14" in x for x in pilot_lines(rows2)), "pilot_lines: a tie is counted as a tie")
    check(pilot_lines({}) == ["PILOT REFERENCE: docs/reports/T421_incumbent_history.json is not available"], "pilot_lines: no pilot")
    only = {"champion|2008": {"income": 1.0, "trades": 1}}
    check(len(pilot_lines(only)) == 1, "pilot_lines: years without a pair are not a row")


def _st_decision(check, near) -> None:
    four = dict(zip("ABCD", ["NOT_PAY"] * 4))
    L = decision_lines(_st_legs_cells(four) + _st_legs_cells(four, "static"))
    check(L[0] == "DECISION (the rules written with the predictions): family word NOT_PAY" and "adaptive: 4 legs scored, PAYS 0, bars 1 (does not pay) / 3 (pays) -> NOT_PAY; words A NOT_PAY, B NOT_PAY, C NOT_PAY, D NOT_PAY" in L[1] and "static:   4 legs scored" in L[2]
          and L[3] == "  " + DECISION_TEXT["NOT_PAY"] and "SELECTION DOES NOT PAY" in L[3], "decision_lines: does not pay: %s" % L[:2])
    pays = dict(zip("ABCD", ["PAYS"] * 4))
    check("SELECTION PAYS" in decision_lines(_st_legs_cells(pays) + _st_legs_cells(pays, "static"))[3] and "SPLIT" in decision_lines(_st_legs_cells(pays) + _st_legs_cells(four, "static"))[3], "decision_lines: pays; split")
    three = dict(zip("ABC", ["PAYS"] * 3))
    L3 = decision_lines(_st_legs_cells(three) + _st_legs_cells(three, "static"))
    check(L3[0].endswith("PER_LEG") and "NO FAMILY WORD" in L3[3] and BORDER in L3[3] and "words none" in decision_lines([])[1], "decision_lines: fewer than 4 legs on a route is no family word; an empty set says so")
    check(sorted(DECISION_TEXT) == ["NOT_PAY", "PAYS", "PER_LEG", "SPLIT"], "DECISION_TEXT: one text per family word")


def _st_caveats(check, near) -> None:
    L0 = caveat_lines(None)
    check(L0[0].startswith("CAVEATS (each typed") and not any("are gone from disk" in x for x in L0) and any("rests on the legs whose V8 card is still on disk" in x for x in L0) and any("the legs that T187 never held have a champion" in x for x in L0), "caveat_lines: without a context the debts are generic")
    check(all(x.startswith("  DEBT " + OWNER + ":") or x.startswith("  " + BORDER + ":") for x in L0[1:]) and sum(1 for x in L0 if x.startswith("  " + BORDER)) == 4 and sum(1 for x in L0 if x.startswith("  DEBT")) == 5, "caveat_lines: every caveat is a DEBT with the owning task or a limit of the corpus: %d debts" % sum(1 for x in L0 if x.startswith("  DEBT")))
    gone = ["g%d" % i for i in range(13)]
    L1 = caveat_lines({"gone": gone, "v8": ["EURUSD"], "no_pred": ["GBPCAD", "USDJPY"]})
    t1 = "\n".join(L1)
    check("13 incumbent cards are gone from disk (g0; g1;" in t1 and "g11; ...)" in t1 and "g12" not in t1 and "exists only for EURUSD" in t1 and "GBPCAD, USDJPY have a champion and a history tape" in t1, "caveat_lines: the gone cards (twelve named), the V8 legs, the legs without a predecessor")
    L2 = caveat_lines({"gone": ["g0", "g1"], "v8": []})
    check("2 incumbent cards are gone from disk (g0; g1)" in "\n".join(L2) and "exists only for no leg" in "\n".join(L2) and "..." not in "\n".join(L2).split("gone from disk")[1].split(")")[0], "caveat_lines: two gone cards; no V8 leg")
    L3 = caveat_lines({"same_pool": ["EURCAD", "X"]})
    check(sum(1 for x in L3 if x.startswith("  " + BORDER)) == 5 and any("for EURCAD, X the champion is a card of the SAME catalog as its incumbent" in x for x in L3) and not any("SAME catalog" in x for x in caveat_lines({"same_pool": []})), "caveat_lines: the sibling-card limit is said when a leg has it")
    check(caveat_lines({"gone": []}) == L0 and "0 incumbent cards are gone" not in chr(10).join(caveat_lines({"gone": []})), "caveat_lines: an EMPTY list of gone cards says nothing (the debt is cured; a typed DEBT that is not a debt is not printed)")
    tc = chr(10).join(L0)
    check("the farm path of the STATIC route has no local twin on the era windows" in tc and "12 of 12 leg-eras" in tc and "ADAPTIVE route is cured" in tc and "EURUSD and NZDUSD has no parity proof beyond M3" not in tc, "caveat_lines: the parity debt is narrowed to the static route, the adaptive route is said to be cured (12 of 12)")
    swl = [x for x in L0 if x.startswith("  DEBT " + OWNER + ": the END MARK omits the swap")]
    check(len(swl) == 1 and "t399_gross_summary.py:201-203" in swl[0] and "TABLE B" in swl[0] and "T619_padarm_score.txt" in swl[0] and "understated" in swl[0], "caveat_lines: the end mark without the swap of the open baskets is a typed DEBT that points at the tape-end liquidation of the pad-arm instrument")
    padl = [x for x in L0 if "WITHOUT the book's spread pad" in x]
    check(len(padl) == 1 and padl[0].startswith("  DEBT " + OWNER + ":") and "T-470.1, T-414.1, T-491.3" in padl[0] and "T-553.1" not in tc and "scripts/t619_padarm.py" in padl[0], "caveat_lines: the missing pad is a DEBT (a config field with a cure) and cites the pad findings, not T-553.1")
    L4 = caveat_lines({"gone": [], "v8": ["AUDCAD", "EURCAD"], "no_v8": ["NZDUSD", "USDCAD"], "v8_gone": []})
    t4 = chr(10).join(L4)
    check(("  " + BORDER + ": the T187 registry holds NO V8 (SECONDARY) entry for NZDUSD, USDCAD: nothing is gone there and no restoration cures it; the V8 reading exists only for AUDCAD, EURCAD.") in t4 and "the V8 (SECONDARY) cards of" not in t4 and all(x for x in L4), "caveat_lines: a leg the registry never held a V8 for is a limit of the corpus, not a debt, and no empty line is printed")
    L5 = caveat_lines({"gone": [], "v8": ["AUDCAD"], "no_v8": [], "v8_gone": ["GBPCHF"]})
    t5 = chr(10).join(L5)
    check("  DEBT " + OWNER + ": the V8 (SECONDARY) cards of GBPCHF are in the T187 registry and gone from disk" in t5 and "every leg of the plan has a V8 entry in the T187 registry" in t5 and "NO V8 (SECONDARY) entry" not in t5, "caveat_lines: a V8 card that IS in the registry and is gone is a DEBT with its owner")


def _st_fixes(check, near) -> None:
    """The scorer fixes of 28.10.2026: the window cut of the block pairs, the positions, the income-difference word of a negative-base cell, the halves."""
    import datetime as _dt
    a_, b_ = T.window_epochs("early")
    iso = lambda ep: _dt.datetime.fromtimestamp(ep, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")                                  # noqa: E731
    pairs = [(iso(a_ - 1), 1.0), (iso(a_), 2.0), (iso(b_ - 1), 3.0), (iso(b_), 4.0)]
    check(cut_pairs(pairs, a_, b_) == [(iso(a_), 2.0), (iso(b_ - 1), 3.0)] and cut_pairs([("junk", 1.0)], a_, b_) == [], "cut_pairs: the window is [a, b): a cycle closed at a is in, one closed at b is out, an unreadable time is dropped")
    cyc = [{"close_time": iso(a_ - 1), "levels": 5, "closed": True}, {"close_time": iso(a_), "levels": 3, "closed": True}, {"close_time": iso(b_ - 1), "levels": 4, "closed": True}, {"close_time": iso(b_), "levels": 7, "closed": True},
           {"close_time": iso(a_ + 5), "levels": 11, "closed": False}, {"close_time": iso(a_ + 6), "closed": True}, {"close_time": iso(a_ + 7), "levels": 2}]
    check(positions_in(cyc, a_, b_) == 9 and positions_in(None, a_, b_) == 0, "positions_in: the levels of the closed cycles closed inside the window (an open cycle and a cycle without levels are not counted, a cycle with no closed flag counts as closed like closed_pairs)")
    check(diff_word(103.0, 100.0) == "win" and diff_word(102.0, 100.0) == "tie" and diff_word(97.0, 100.0) == "loss" and diff_word(98.0, 100.0) == "tie" and diff_word(0.0, 0.0) == "tie", "diff_word: the band is 2 percent of the larger absolute value")
    check(diff_word(-70096.0, -42593.0) == "loss" and diff_word(-4402.0, -17011.0) == "win" and diff_word(-100.0, -101.0) == "tie", "diff_word: negative incomes are judged by the difference, the champion further down loses")
    check(diff_word(80.0, 100.0, False) == "win" and diff_word(100.0, 80.0, False) == "loss" and diff_word(99.0, 100.0, False) == "tie", "diff_word: for the floor a LOWER value wins")
    row = {"incumbent": {"family": "V9", "run_id": "ea97d832x"}, "sym": "GBPCHF", "era": "mid", "route": "static", "stage": 2, "role": "primary"}
    cn = cell_of(row, _st_u(-42593.0, 0.0, 56536.0, -0.104), _st_u(-70096.0, 0.0, 118976.0, -0.081), {}, (2116, 5079))
    check(cn["neg_base"] is True and cn["word"] == "win" and cn["word_diff"] == "loss" and cn["pos_p"] == 2116 and cn["pos_a"] == 5079, "cell_of: both incomes negative, the ratio word is win and the income-difference word is loss; the positions are kept")
    cp = cell_of(row, _st_u(1000.0, 0.0, 100.0, 0.10), _st_u(900.0, 50.0, 100.0, 0.20), {})
    check(cp["neg_base"] is False and cp["word"] == "win" and cp["word_diff"] == "loss" and cp["pos_p"] is None and cp["pos_a"] is None, "cell_of: a positive base is not flagged, no positions without the documents")
    # collect: the facts hook gives the cut pairs and the positions, every (document, era) is read once
    env, f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env)
    calls, reads = [], []

    def unit_of(path, sym, era, b=None):
        calls.append(path)
        return _st_u(900.0, 5.0, 100.0, 0.60 if os.path.basename(path).split("_")[1] == "noop" else 0.40, trades=100)

    def facts(path, era):
        reads.append((path, era))
        return ([("2011-03-01T00:00:00", 10.0)], 11) if os.path.basename(path).split("_")[1] == "noop" else ([("2011-03-01T00:00:00", 4.0)], 7)
    envf, _f = _st_env(unit_of=unit_of, doc_facts=facts)
    data = collect(envf, rows)
    c0 = group(data["cells"])[0]
    check(len(reads) == len(set(reads)) and c0["pos_a"] == 11 and c0["pos_p"] == 7 and c0["blocks"] == {"2011H1": 6.0}, "collect: the positions are (incumbent, champion), the blocks come from the cut pairs, every document and era is read once: %s" % ((c0["pos_p"], c0["pos_a"], c0["blocks"]),))
    table = chr(10).join(table_lines([cn, cp], "primary", "static"))
    check("positions" in table and "2116>5079" in table and "n/a>n/a" in table and "[both incomes negative: by the income difference loss]" in table.split(chr(10))[2] and "both incomes negative" not in table.split(chr(10))[3] and ", positions " not in table, "table_lines: a positions column, the negative-base flag only on the cell that has it, the pooled positions only when every cell has them")
    full = chr(10).join(table_lines([cn, dict(cn, era="early")], "primary", "static"))
    check("positions 4232 -> 10158" in full, "table_lines: the pooled positions when every cell has them")
    # negative-base lines: the written word and the income-difference word side by side, the PAYS count under both
    base = _st_legs_cells({"A": "PAYS", "B": "PAYS", "C": "PAYS", "D": "NOT_PAY"})
    flagged = [dict(c, neg_base=True, word_diff="loss") if (c["sym"], c["era"]) == ("C", "mid") else c for c in base]
    nb = chr(10).join(negbase_lines(flagged))
    check("primary adaptive: 1 cell(s) with BOTH incomes negative: C mid" in nb and "ratio word win, income-difference word loss (CHANGES)" in nb and "leg words written: A PAYS, B PAYS, C PAYS, D NOT_PAY | PAYS 3 of 4 -> PAYS" in nb
          and "with the income difference in those cells: A PAYS, B PAYS, C SPLIT, D NOT_PAY | PAYS 2 of 4 -> SPLIT" in nb, "negbase_lines: the written word, the income-difference word, and the PAYS count under both: %s" % nb)
    same = chr(10).join(negbase_lines([dict(c, neg_base=True, word_diff=c["word"]) if (c["sym"], c["era"]) == ("C", "mid") else c for c in base]))
    check("(CHANGES)" not in same and "PAYS 3 of 4 -> PAYS" in same.split("leg words with the income difference in those cells")[1], "negbase_lines: a flagged cell whose word does not change changes nothing")
    check("no cell has both incomes negative" in chr(10).join(negbase_lines(base)) and "no cell has both incomes negative" in chr(10).join(negbase_lines([])), "negbase_lines: no flagged cell, no claim")
    # halves: each half alone by the difference
    hc = [_st_c(s, e_, "win", d_closed=100.0, d_mark=-50.0) for s in ("A", "B", "C", "D") for e_ in ERAS]
    hl = chr(10).join(halves_lines(hc))
    check("primary incumbents, adaptive route (8 cells):" in hl and "closed profit               cells won 8 / tied 0 / lost 0 | legs PAYS 4 of 4 (bars 1 / 3) -> PAYS" in hl and "end mark                    cells won 0 / tied 0 / lost 8 | legs PAYS 0 of 4 (bars 1 / 3) -> NOT_PAY" in hl
          and "income (closed + end mark)  cells won 8 / tied 0 / lost 0" in hl and "floor (lower wins)          cells won 0 / tied 0 / lost 8" in hl and "NOT the written rule" in hl and "beyond 2 percent of the larger absolute value" in hl, "halves_lines: closed profit up, end mark down, income up, floor higher: each half has its own count and its own leg words: %s" % hl[:300])
    check(len(halves_lines([])) == 1 and "secondary incumbents" not in hl, "halves_lines: no cell, no group; only the groups that exist are printed")
    ds = chr(10).join(render_score(score_items({"cells": hc, "missing": []}), {"cells": hc, "missing": []}, [], {}, {"when": "w", "plan_sha": "p", "md5": "m"}, None).splitlines())
    check("NEGATIVE-BASE CELLS" in ds and "HALVES (a diagnostic" in ds and ds.index("NEGATIVE-BASE CELLS") < ds.index("HALVES (a diagnostic") < ds.index("PREDICTIONS SCORED BY THEIR TEXT"), "render_score: the negative-base block and the halves block are in the report, before the predictions")


def _st_render_score(check, near) -> None:
    pri = _st_legs_cells({"A": "PAYS", "B": "NOT_PAY", "C": "SPLIT", "D": "PAYS"})
    cells = pri + _st_legs_cells({"A": "PAYS", "B": "NOT_PAY", "C": "SPLIT", "D": "PAYS"}, "static") + _st_legs_cells({"A": "NOT_PAY"}, role="secondary")
    data = {"cells": cells, "missing": []}
    info = {"when": "W", "plan_sha": "PLANSHA", "md5": "MD5"}
    ctx = {"gone": ["x y/z"], "v8": ["A"], "no_pred": ["Q"]}
    text = render_score(score_items(data), data, [], {"champion|2008": {"income": 1.0, "trades": 1}, "incumbent_v9|2008": {"income": 0.0, "trades": 1}}, info, ctx)
    lines = text.splitlines()
    check(lines[0].startswith("T-619 INCUMBENTS AGAINST CHAMPIONS ON THE HISTORY ERAS (T-421), SCORED") and lines[1].startswith(PROV + ": written W (by date) by `python -X utf8 scripts/t619_incumbents.py --score`") and "(sha256 PLANSHA)" in lines[1]
          and "script md5 MD5" in lines[1] and ("written " + PRED_STAMP + " BEFORE any new number") in lines[1], "render_score: the title and the origin line")
    check(text.count("\nTABLE  ") == 3 and "TABLE  primary incumbents, adaptive route" in text and "TABLE  primary incumbents, static route" in text and "TABLE  secondary incumbents, adaptive route" in text and "TABLE  secondary incumbents, static route" not in text, "render_score: a table per role and route that has cells")
    order = [text.index(k) for k in ("TABLE  primary incumbents, adaptive", "PILOT REFERENCE", "LEG OR LAW", "SEGMENTS of the primary adaptive", "SEGMENTS of the primary static", "PREDICTIONS SCORED BY THEIR TEXT:", "PER LEG (written", "DECISION (", "CAVEATS")]
    check(order == sorted(order), "render_score: the sections come in the order tables, pilot, leg or law, segments, predictions, per leg, decision, caveats")
    check(text.count("\n  (8") + text.count("\n  (9") == 9 and "      p=0.65;" in text and ("HIT -- " in text or "MISS -- " in text), "render_score: nine predictions with their probabilities")
    check("MISSING DOCUMENTS" not in text and "1 incumbent cards are gone from disk (x y/z)" in text, "render_score: no missing section when nothing is missing")
    miss = [{"sym": "S%d" % i, "era": "early", "route": "adaptive", "arm": "inc_x"} for i in range(14)]
    text2 = render_score(score_items({"cells": cells, "missing": miss}), {"cells": cells, "missing": miss}, [], {}, info, None)
    check("MISSING DOCUMENTS (14): S0 early adaptive inc_x" in text2 and "S11 early adaptive inc_x" in text2 and "S12" not in text2 and "INCOMPLETE -- " in text2, "render_score: the missing documents (twelve named) and INCOMPLETE items")


def _st_cmd_score(check, near) -> None:
    env0, f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env0)

    def unit_of(path, sym, era, b=None):
        bn = os.path.basename(path).split("_")
        if bn[1] == "noop":
            return _st_u(1000.0, 10.0, 100.0, 0.50, trades=200)
        return _st_u(900.0, 5.0, 100.0, 0.60 if bn[2] == "fa792d92" else 0.40, trades=100)
    out = []
    env, _f = _st_env(unit_of=unit_of, doc_cycles=lambda path: [("2011-03-01T00:00:00", 10.0)], pilot_fn=lambda: {}, out=out.append)
    with tempfile.TemporaryDirectory() as td:
        plan = os.path.join(td, "plan.json")
        S1.write_plan(rows, plan)
        rep = os.path.join(td, "score.txt")
        with _st_patched(PLAN_PATH=plan, SCORE_REPORT=os.path.join(td, "default_score.txt")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_score(env, rep)
            text = io.open(rep, encoding="utf-8").read()
            check(rc == 0 and buf.getvalue() == text + chr(10), "cmd_score: the report is written to the given path and printed")
            check("TABLE  primary incumbents, adaptive route" in text and "TABLE  secondary incumbents, static route" in text and "(81) " in text and "(89) " in text and "DECISION (the rules written with the predictions): family word PER_LEG" in text
                  and "4 incumbent cards are gone from disk" in text and "for EURCAD the champion is a card of the SAME catalog" in text and "exists only for EURUSD" in text and "GBPCAD, USDCAD, USDJPY have a champion" in text and ("(sha256 " + S1.file_sha(plan)[:12] + ")") in text, "cmd_score: tables, predictions, the per-leg decision (3 legs), the typed debts from the registries")
            check(cmd_score(env) == 0 and os.path.exists(os.path.join(td, "default_score.txt")), "cmd_score: without a path the report goes to SCORE_REPORT")
            os.remove(plan)
            try:
                cmd_score(env, rep)
                check(False, "cmd_score: a missing plan must stop")
            except SystemExit as e:
                check("plan file" in str(e), "cmd_score: a missing plan file stops")


def _st_design(check, near) -> None:
    only_docs = lambda p: "/s1d/" in p.replace(os.sep, "/") or "/s1e/" in p.replace(os.sep, "/")           # noqa: E731
    env, f = _st_env(pilot_fn=lambda: {})
    d = design_data(env)
    check(d["n_inc"] == 8 and d["gone"] == ["AUDCAD V9_AUDCAD_CONS/a0e160be", "EURCAD V8_EURCAD_CAP/4b2b889a", "GBPCHF V8_GBPCHF_CAP/a8c8cf92", "NZDUSD V9_NZDUSD_CONS/dbeebeda"], "design_data: 8 incumbents, 4 cards gone: %s" % d["gone"])
    check(d["have_legs"] == ["EURCAD", "EURUSD", "GBPCHF"] and d["all_legs"] == ["AUDCAD", "EURCAD", "EURUSD", "GBPCHF", "NZDUSD"] and d["first"] == "2022-06-01" and len(d["arms"]) == 13 and d["reuse_pairs"] == ["EURCAD", "GBPCHF"] and d["v8"] == ["EURUSD"],
          "design_data: the legs that can be judged now and in principle, the earliest window start, the arms checked, the reused pairs, the V8 legs")
    check(d["reuse"]["exist"] == 8 and d["rep"]["n"] == 20 and d["rep"]["problems"] == [] and len(d["blocked"]) == 8 and len(d["ghost"]) == 20 and len(d["cur"]) == 8 and len(d["gh"]) == 8 and d["archive"] == ["V8_EURCAD_CAP", "V8_GBPCHF_CAP", "V9_AUDCAD_CONS", "V9_NZDUSD_CONS"],
          "design_data: the plan, its lint, the ghosts, the cost tables, the catalogs found where a gone card was searched")
    check(isinstance(d["no_v8"], list) and isinstance(d["v8_gone"], list) and set(d["no_v8"]).isdisjoint(d["v8"]) and set(d["v8_gone"]) <= {"AUDCAD", "EURCAD", "EURUSD", "GBPCHF", "NZDUSD"}
          and ("NO V8 (SECONDARY) entry for" in chr(10).join(design_lines(env, d))) == bool(d["no_v8"]), "design_data: the legs without a V8 entry in the registry and the V8 cards that are gone are kept for the caveats of the design report")
    dn = design_data(_st_env(pilot_fn=lambda: {}, exists=only_docs)[0])
    check(dn["archive"] == [] and dn["rep"]["problems"] == [], "design_data: nothing found in the archive when the catalogs are not there")
    check(d["champ_docs"] == {"s1d": 14, "s1e": 14} and d["same_pool"] == ["EURCAD"] and dn["champ_docs"] == {"s1d": 14, "s1e": 14} and design_data(_st_env(pilot_fn=lambda: {}, exists=lambda p: "/s1d/" in p.replace(os.sep, "/") and "GBPCHF" in p)[0])["champ_docs"] == {"s1d": 2, "s1e": 0}, "design_data: the champion documents on disk, per folder, and the legs with a sibling champion")
    pc = plain_ctx(d)
    check((pc["first"], pc["n_all"], pc["n_inc"], pc["n_gone"], pc["n_have"], pc["n_now"], pc["p3"], pc["p6"], pc["reuse"], pc["jobs"], pc["reuse_pairs"], pc["no_pred"], pc["p81"], pc["p82"], pc["p83"]) ==
          ("2022-06-01", 5, 8, 4, 4, 3, "0.25", "0.031", 8, 20, "EURCAD, GBPCHF", "GBPCAD, USDCAD, USDJPY", 65, 65, 75) and near(pc["wh"], 4740.0 / 3600.0) and near(pc["wall"], 2430.0 / 3600.0), "plain_ctx: every figure of the Russian paragraph is computed: %s" % pc)
    ru = plain_text(pc)
    check("(65%), его пол чаще выше (65%), сделок у него больше (75%)" in ru and "сравнение возможно на 3 ногах из 5" in ru and "p=0.25" in ru and "p=0.031" in ru and "(EURCAD, GBPCHF)" in ru and "У ног GBPCAD, USDCAD, USDJPY прежнего чемпиона не было" in ru
          and "Остаётся 20 заданий (1.3 рабочих часа, около 0.7 часа стенных)" in ru and "начинается 2022-06-01" in ru and "ДОГАДКА" in ru and "корзин" not in ru.lower(), "plain_text: the paragraph is filled from the figures, a guess is marked, no 'корзина'")
    L = accept_lines(d)
    check(len(L) == 5 and "13 arms of 5 legs checked against the two eras (early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01)" in L[1] and "arms not proven unseen: none; the earliest window start in any record is 2022-06-01." in L[1]
          and "dated by the registry file (2026-09-02 07:52)" in L[2] and "at least 4 legs on a route" in L[4] and L[0] == "THE ACCEPT OF T-421 AGAINST THIS DESIGN", "accept_lines: the four points with the figures the code found")
    seen = dict(f["infos"])
    seen[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(_st_icfg(grid_step_base_pips_buy=11), [["2012-01-01", "2012-06-01"]])
    ds = design_data(_st_env(infos=seen, pilot_fn=lambda: {})[0])
    check("arms not proven unseen: EURCAD primary V9_EURCAD_CONS/53b10f8c;" in accept_lines(ds)[1], "accept_lines: an arm that is not proven unseen is named")
    C = command_lines()
    t = "\n".join(C)
    pl = rel(PLAN_PATH)
    check(len(C) == 9 and "t614_farm_hist.py --check-code" in C[1] and ("--plan --write " + pl) in C[2] and ("--check-plan " + pl) in C[3] and "--mini --dry" in C[4] and "--mini --wait-hours 6" in C[5] and "4 of 4 PASS" in C[5] and "M2 against M1 0 positions differ" in C[5]
          and "M3 BIT-IDENTICAL to the local noop document" in C[5] and ("--launch " + pl + " --stage 1 --wait-hours 6") in C[6] and "--progress" in C[7] and "--score" in C[8] and "41c36b9f" in t, "command_lines: the sequence for the duty session, the mini-run before the launch")
    rs = registry_sentence(d)
    check("(5 legs possible, 3 with the incumbent's card on disk: EURCAD, EURUSD, GBPCHF; 20 jobs on the farm in one stream, 8 champion documents reused from S1d / S1e)" in rs and "DEBT T-421: 4 incumbent cards are gone from disk" in rs and rs.startswith("T-421 / T-619 P5 (26.10.2026)")
          and "predictions (80)-(89)" in rs, "registry_sentence: legs, jobs, reuse and the debt")
    Ld = design_lines(env, d)
    text = "\n".join(Ld)
    heads = ["THE ACCEPT OF T-421", "1. THE LEGS, THE PAIRS AND THE PROOF THAT THE ERAS ARE UNSEEN", "2. THE DEBT: INCUMBENT CARDS GONE FROM DISK (4)", "3. THE PLAN (", "4. THE COST", "5. THE EVIDENCE THE DESIGN CAN BUY: 3 legs", "6. THE PILOT CELL OF THE SAME LEG",
             "COMMANDS FOR THE DUTY SESSION", "PREDICTIONS (80)-(89)", "CAVEATS (each typed", "REGISTRY SENTENCE FOR THE DUTY SESSION", "IN PLAIN WORDS (RU"]
    pos = [text.index(h) for h in heads]
    check(pos == sorted(pos) and Ld[0].startswith("T-619 P5 / T-421: THE INCUMBENTS AGAINST THE CHAMPIONS ON THE HISTORY ERAS - THE DESIGN") and Ld[1].startswith(PROV + ": written ") and "(written 2026-09-21 21:11)" in Ld[1] and ("script md5 " + script_md5()) in Ld[1],
          "design_lines: the sections in order, the title, the origin line with the dates of the registries")
    check("Searched by this run: run_catalog/<catalog> and " in text and "found: V8_EURCAD_CAP, V8_GBPCHF_CAP, V9_AUDCAD_CONS, V9_NZDUSD_CONS." in text and "(c) nothing: the plan then covers EURCAD, EURUSD, GBPCHF only." in text, "design_lines: the search for the gone cards is reported by the code, and the legs left if nothing is found")
    tn = "\n".join(design_lines(_st_env(pilot_fn=lambda: {}, exists=only_docs)[0], dn))
    check("found: none." in tn and "the longest at 150 s" in tn and "MEMORY FLEET: early jobs are priced 14964 MB (fleet 10 of the 188 GB), mid jobs 27369 MB (fleet 5)" in tn and "REUSE OF THE CHAMPION'S DOCUMENTS: 12 leg-era-route cells need a champion document; 8 are S1d / S1e noop controls (adaptive 4, static 4; 8 of them on disk" in tn
          and "4 are noop rows of this plan" in tn and "S1d noop documents on disk: 14 of 14, S1e: 14 of 14; the plan reads 8 of them" in tn and "for EURCAD the champion is a card of the SAME catalog" in tn and "lint: 0 problems, 0 warnings, 20 of 20 jobs still to run" in tn and "n=3 0.2500, n=4 0.1250, n=5 0.0625, n=6 0.0312" in tn and "PILOT REFERENCE: " in tn, "design_lines: reuse, memory fleet, the evidence the design can buy, the pilot")
    out = []
    with tempfile.TemporaryDirectory() as td:
        buf = io.StringIO()
        envw, _f = _st_env(pilot_fn=lambda: {}, out=out.append)
        with contextlib.redirect_stdout(buf):
            rc = cmd_design(envw, os.path.join(td, "design.txt"))
        written = io.open(os.path.join(td, "design.txt"), encoding="utf-8").read()
        check(rc == 0 and buf.getvalue() == written + chr(10) and "IN PLAIN WORDS (RU" in written, "cmd_design: the report is written and printed, exit 0")
        envb, _f = _st_env(pilot_fn=lambda: {}, exists=lambda p: False)
        with contextlib.redirect_stdout(io.StringIO()):
            rcb = cmd_design(envb, os.path.join(td, "design2.txt"))
        check(rcb == 1 and "PROBLEM " in io.open(os.path.join(td, "design2.txt"), encoding="utf-8").read(), "cmd_design: a plan with a lint problem returns 1 and prints the problem")


def _st_misc(check, near) -> None:
    check(hashlib.md5(prediction_text().encode("utf-8")).hexdigest() == PRED_DIGEST, "the predictions are frozen: the digest of prediction_text() is the one written when the text was final")
    check([i for i, _p, _t in PRED] == list(range(80, 90)) and all(0.0 < p < 1.0 for _i, p, _t in PRED) and PROB == dict((i, p) for i, p, _t in PRED) and all(len(t) > 40 for _i, _p, t in PRED), "PRED: (80)-(89), probabilities strictly between 0 and 1")
    check(set(PER_LEG) <= set(TAPES) and all(0.0 < a < 1.0 and 0.0 < b < 1.0 for a, b in PER_LEG.values()) and PER_LEG["GBPCHF"] == (0.40, 0.45), "PER_LEG: legs with a tape, probabilities strictly between 0 and 1")
    check((P81_FRAC, P82_FRAC, P83_FRAC, P84_FRAC, P86_FRAC, P89_MAX) == (0.5, 0.6, 0.7, 0.45, 0.6, 1), "the bars of the predictions are the written ones")
    check(len(DECISIONS) == 6 and DECISIONS[0].startswith("FAMILY WORD") and "floor(0.45 x n)" in DECISIONS[0] and "ceil(0.70 x n)" in DECISIONS[0] and "fewer than 4 legs" in DECISIONS[1] and BORDER in DECISIONS[1], "DECISIONS: the written rules")
    L = prediction_lines()
    check(re.match(r"^\d\d\.\d\d\.2026 \d\d:\d\d$", PRED_STAMP) is not None and L[0].startswith("PREDICTIONS (80)-(89), written " + PRED_STAMP + " by date BEFORE any new number") and L[1].startswith("  CELLS I HAD ALREADY READ: the pilot table of GBPCHF") and sum(1 for x in L if x.startswith("  (8")) == 10 and sum(1 for x in L if x.startswith("  (80)")) == 1
          and any(x.startswith("PER LEG (P that the champion WINS") for x in L) and "DECISION RULES (written with the predictions):" in L and len(L) == 2 + 10 + 1 + 1 + len(DECISIONS), "prediction_lines: the stamp, what was read, the ten predictions, the per-leg table, the rules: %d lines" % len(L))
    check(ERAS == ("early", "mid") and PROVEN == ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY") and EXT == ("EURUSD", "NZDUSD") and TAPES == PROVEN + EXT, "constants: the eras, the proven pairs, the extension pairs")
    check((SUB_I, SUB_IS, KIND_I, LEVERS, ROUTES) == ("t619i", "t619is", "inc", ("inc", "noop"), ("adaptive", "static")) and list(FAMILIES) == ["V9", "V8"] and FAMILIES["V9"][0] == "primary" and FAMILIES["V8"][0] == "secondary", "constants: sub-directories, kinds, families")
    check(EXPECT_CORE == "41c36b9f" and MIN_AVAIL_GB == 70.0 and FLEET_CAP == {"early": 10, "mid": 5} and START_S == 45.0 and (FARM_GB, RESERVE_GB) == (188.0, 20.0) and DEFAULT_S == {"early": 150.0, "mid": 330.0} and N_MIN_LEGS == 4 and (NOT_PAY_FRAC, PAYS_FRAC) == (0.45, 0.70)
          and MATERIAL == 0.05 and BLOCK_SHARE == 0.5 and MINI_MIN_DIFF == 0.01 and PILOT_LEG == "GBPCHF" and OWNER == "T-421" and BORDER == "ГРАНИЦА КОРПУСА", "constants: the numbers of the farm, the bars of the scorer, the owner of the debts")
    check(REQUIRED == ("sym", "era", "arm", "config_patch", "static", "sub", "kind", "lever", "route", "stage", "champion") and SAME_SECTIONS[0] == "ticks" and "cycles_raw" in SAME_SECTIONS and "arm" not in SAME_SECTIONS and "catalog" not in SAME_SECTIONS, "REQUIRED, SAME_SECTIONS")
    check([rel(p) for p in (PLAN_PATH, UNIT_DIR, INFO_DIR, STATE_PATH, DESIGN_REPORT, MINI_REPORT, SCORE_REPORT, T215_LIST, T187_LIST, JUDGE_DIR, PILOT_JSON, LOCAL_HIST, LOG_DIR)] ==
          ["logs/t619/incumbents/plan_incumbents.json", "logs/t619/incumbents/units", "logs/t619/incumbents/card_info", "logs/t619/incumbents/mini_state.json", "docs/reports/T619_incumbents_design.txt", "docs/reports/T619_incumbents_mini.txt",
           "docs/reports/T619_incumbents_score.txt", "run_catalog/T215_CHAMPIONS/champions.json", "run_catalog/T187_CHAMPIONS/champions.json", "run_catalog/T159_V2_JUDGE", "docs/reports/T421_incumbent_history.json", "logs/t485_hist", "logs/t619/incumbents"]
          and ARCHIVE_DIR.replace(os.sep, "/").endswith("Nevod_run_catalog_archive") and SCHEMA == 1, "the paths of the instrument")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        say("hello")
    check(buf.getvalue() == "hello" + chr(10), "say prints")
    check(rel(os.path.join(ROOT, "scripts", "x.py")) == "scripts/x.py" and (os.name != "nt" or rel("D:" + os.sep + "x" + os.sep + "y") == "D:" + os.sep + "x" + os.sep + "y"), "rel: relative to the repository, the path itself on another drive")
    m = script_md5()
    check(len(m) == 12 and all(c in "0123456789abcdef" for c in m), "script_md5")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "sub", "x.json")
        check(write_json({"b": 1, "a": "я"}, p) == p and load_json(p) == {"a": "я", "b": 1} and not os.path.exists(p + ".tmp") and io.open(p, encoding="utf-8").read().index('"a"') < io.open(p, encoding="utf-8").read().index('"b"')
              and "\\u044f" in io.open(p, encoding="utf-8").read(), "write_json / load_json: a round trip, sorted keys, ASCII, atomic")


def _st_main(check, near) -> None:
    calls = []
    mk = lambda name, rv: (lambda *a, **k: (calls.append((name, a, k)) or rv))           # noqa: E731
    patches = dict(cmd_legs=mk("legs", 11), cmd_design=mk("design", 12), cmd_plan=mk("plan", 13), cmd_check_plan=mk("check", 14), cmd_cost=mk("cost", 15), cmd_mini=mk("mini", 16), cmd_launch=mk("launch", 17), cmd_progress=mk("progress", 18),
                   cmd_score=mk("score", 19), self_test=mk("selftest", 20), Env=lambda: "ENV")
    with _st_patched(**patches), _st_patched_attrs(S1, cached_cards=lambda: contextlib.nullcontext()):
        def run(*argv):
            calls.clear()
            rc = main(list(argv))
            return rc, list(calls)
        check(run("--self-test") == (20, [("selftest", (), {})]), "main: --self-test")
        check(run("--legs") == (11, [("legs", ("ENV",), {})]), "main: --legs")
        check(run("--design") == (12, [("design", ("ENV", DESIGN_REPORT), {})]) and run("--design", "--write", "X.txt") == (12, [("design", ("ENV", "X.txt"), {})]), "main: --design, with and without --write")
        check(run("--plan") == (13, [("plan", ("ENV", None), {})]) and run("--plan", "--write", "P.json") == (13, [("plan", ("ENV", "P.json"), {})]), "main: --plan")
        check(run("--check-plan", "P.json") == (14, [("check", ("ENV", "P.json"), {})]), "main: --check-plan")
        check(run("--cost") == (15, [("cost", ("ENV", None), {})]) and run("--cost", "--plan-file", "F.json") == (15, [("cost", ("ENV", "F.json"), {})]), "main: --cost")
        check(run("--mini") == (16, [("mini", ("ENV", False, False, MINI_WAIT_H), {})]) and run("--mini", "--dry", "--report-only", "--wait-hours", "0") == (16, [("mini", ("ENV", True, True, 0.0), {})])
              and run("--mini", "--wait-hours", "2.5")[1] == [("mini", ("ENV", False, False, 2.5), {})], "main: --mini; a wait of 0 is a wait of 0, not the default")
        check(run("--launch", "P.json") == (17, [("launch", ("ENV", "P.json", None, None, False, 0.0), {})]) and run("--launch", "P.json", "--stage", "2", "--era", "mid", "--dry", "--wait-hours", "1")[1] == [("launch", ("ENV", "P.json", 2, "mid", True, 1.0), {})], "main: --launch")
        check(run("--progress") == (18, [("progress", ("ENV",), {})]), "main: --progress")
        check(run("--score") == (19, [("score", ("ENV", None), {})]) and run("--score", "--write", "S.txt")[1] == [("score", ("ENV", "S.txt"), {})], "main: --score")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc, cl = run()
        check(rc == 0 and cl == [] and "--self-test" in buf.getvalue() and "usage" in buf.getvalue().lower(), "main: no argument prints the help")


def _st_noisy_env(**over):
    """An environment whose validate() is silent while the plan is built (8 arms) and noisy afterwards: three problems per row of the lint."""
    calls = [0]

    def problems(sym, cfg):
        calls[0] += 1
        return [] if calls[0] <= 8 else ["p1", "p2", "p3"]
    return _st_env(problems=problems, **over)


def _st_gaps1(check, near) -> None:
    fx = _st_fixture()
    # ---- registries and legs
    t187 = [dict(e) for e in fx["t187"]]
    for e in t187:
        if e["catalog"] == "V9_USDCAD_CONS":
            e["run_id"] = "f30b7270ffff"
    legs, _ex = build_legs(fx["t215"], t187, {})
    check("USDCAD" not in [l["sym"] for l in legs], "build_legs: run ids are compared on 8 characters (a longer id of the champion's own card is no incumbent)")
    legs2, ex2 = build_legs([{"symbol": "GBPCHF", "catalog": "C", "run_id": ""}, {"symbol": "EURCAD", "catalog": "", "run_id": "402c713f"}], fx["t187"], {})
    check(legs2 == [] and len(ex2) == 2 and all(any("names no catalog or run id" in w for w in e["why"]) for e in ex2), "build_legs: an entry without a catalog OR without a run id is excluded")
    check(fam_of({"catalog": "V8_GBPCHF_CAPX"}) is None and fam_of({"catalog": "V8_GBPCHF_CAP"}) == ("GBPCHF", "V8", "secondary"), "fam_of: the V8 pattern is anchored at the end")
    a6 = dict(_st_icfg(), **dict(("zz%d" % i, i) for i in range(6)))
    p, pr = incumbent_patch(a6, _st_icfg())
    check(pr == ["fields only in the champion's config (6): zz0, zz1, zz2, zz3"], "incumbent_patch: six fields only in the champion's config are counted, four named: %s" % pr)
    p, pr = incumbent_patch(_st_icfg(), a6)
    check(pr == ["fields only in the incumbent's config (6): zz0, zz1, zz2, zz3"], "incumbent_patch: the same for the incumbent's config")
    # ---- long notes are cut at 200 characters
    longcfg = dict(_st_icfg(), **dict(("long_field_name_number_%02d_" % i + "x" * 30, i) for i in range(12)))
    env, _f = _st_env(base_of=lambda s: dict(longcfg))
    _d, rows, notes, _b = _st_plan_of(env)
    fo = [n for n in notes if "fields only in the champion's config" in n]
    check(len(fo) == 4 and all(len(n) == len(n.split("NOT EMITTED - ")[0]) + len("NOT EMITTED - ") + 200 for n in fo), "build_plan: a note about the patch is cut at 200 characters")
    env2, _f = _st_env(problems=lambda s, c: ["y" * 300])
    _d, _r, notes2, _b = _st_plan_of(env2)
    iv = [n for n in notes2 if "invalid for the engine: " in n]
    check(len(iv) == 4 and all(len(n.split("invalid for the engine: ")[1]) == 200 for n in iv), "build_plan: a validate() note is cut at 200 characters")
    # ---- the lint messages
    env, _f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env)

    def lw(fn, e=env):
        return _st_probs(_st_lint_with(rows, e, fn))
    check("the card of the incumbent V9_EURCAD_CONS/99999999 is gone from disk" in lw(lambda rr: (rr[0]["incumbent"].update(run_id="99999999"), rr[0].update(arm="inc_99999999"))), "lint_plan: the gone card is named by catalog and run id")
    bad_inf = dict(fx["infos"])
    bad_inf[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(dict(_st_icfg(grid_step_base_pips_buy=11), extra_field=1), [["2025-01-01", "2025-06-01"]])
    rep = lint_plan(rows, _st_env(infos=bad_inf)[0])
    check(len(rep["problems"]) == 4 and all("only in the incumbent" in p for p in rep["problems"]) and "is not the incumbent's config" not in _st_probs(rep), "lint_plan: a card that is no patch is ONE problem per row, not a second complaint about the rebuilt config: %d" % len(rep["problems"]))
    rv = lint_plan(rows, _st_env(problems=lambda s, c: ["z" * 300])[0])
    check(len(rv["problems"]) == 20 and all(len(p.split("validate(): ")[1]) == 160 for p in rv["problems"]), "lint_plan: a validate() problem is cut at 160 characters")
    five = lambda j: [{"rel": "f%d" % i} for i in range(5)]           # noqa: E731
    rt = lint_plan(rows, _st_env(files_of=five)[0])
    check("EURCAD 2010-05-20..2014-12-01: tape files not verified on the farm: f0, f1, f2" in rt["problems"] and "EURCAD 2015-01-20..2022-05-01: tape files not verified on the farm: f0, f1, f2" in rt["problems"] and not any("f3" in p for p in rt["problems"]),
          "lint_plan: the pair, the window and three unverified files are named")

    def boom(j):
        raise OSError("e" * 200)
    rb = lint_plan(rows, _st_env(files_of=boom)[0])
    check("EURCAD 2010-05-20..2014-12-01: the tape files cannot be resolved: " + "e" * 120 in rb["problems"] and "EURCAD 2015-01-20..2022-05-01: the tape files cannot be resolved: " + "e" * 120 in rb["problems"], "lint_plan: an error is cut at 120 characters and named with its pair and window")
    # ---- cost
    sec = lambda sym, era, route: None           # noqa: E731
    check(all(c["fleet"] == 1 for c in plan_cost(rows, sec, farm_gb=10.0)), "plan_cost: a farm too small for one job still gets a fleet of 1")
    c1 = {"stage": 1, "era": "early", "jobs": 2, "worker_s": 3600.0, "wall_s": 7200.0, "fleet": 10, "longest_s": 150.0, "price_mb": 14964.0}
    check(cost_lines([c1], [])[4].split() == ["total", "2", "1.00", "2.00"], "cost_lines: the totals are worker-hours and wall hours (seconds over 3600)")
    check(reuse_counts(rows[:4], lambda p: True)["by_sub"] == {"s1d": 4, "s1e": 0} and reuse_counts([r for r in rows if r["stage"] == 2], lambda p: True)["by_sub"] == {"s1d": 0, "s1e": 4}, "reuse_counts: the documents per folder, not mirrored")
    _d2, r2, _n2, bl2 = _st_plan_of(env)
    gh = ghost_rows([b for b in bl2 if b["sym"] == "NZDUSD"], [r for r in r2 if r["lever"] == "inc"])
    check(sum(1 for g in gh if g["lever"] == "noop") == 4, "ghost_rows: an extension leg without a noop row in the plan needs four (the noop rows of the plan are the only ones that count)")
    # ---- window text and the legs table
    ws = [("2023-%02d-01" % i, "2023-%02d-28" % i) for i in range(1, 9)]
    check(window_text({"windows": ws, "sources": ["s"]}) == "; ".join("%s..%s" % w for w in ws[:6]) + " (+2 more) [s]" and window_text({"windows": ws[:6], "sources": ["s", "t"]}) == "; ".join("%s..%s" % w for w in ws[:6]) + " [s, t]", "window_text: six windows, then the number of the rest")
    t215 = [dict(e) for e in fx["t215"]]
    for e in t215:
        if e["symbol"] == "AUDCAD":
            e["objective"] = "o" * 100
    infos = dict(fx["infos"])
    del infos[("T215_PASSPORT_AUDCAD", "90ca23f6")]
    envl, _f = _st_env(infos=infos, registry_fn=lambda p: t215 if p == T215_LIST else fx["t187"])
    text = "\n".join(legs_lines(envl, legs_data(envl)))
    check("card created card gone; objective: " + "o" * 70 + ")" in text, "legs_lines: a champion whose card is gone says so, and its objective is cut at 70 characters")
    envl2, _f = _st_env()
    check("card created 2026-08-31T10:00:00+00:00; objective: passport lab-4y" in "\n".join(legs_lines(envl2, legs_data(envl2))), "legs_lines: the card's creation time is printed when the card is there")
    bad2 = dict(fx["infos"])
    bad2[("V9_EURCAD_CONS", "53b10f8c")] = _st_info(dict(_st_icfg(grid_step_base_pips_buy=11), **dict(("q" * 40 + "%d" % i, 1) for i in range(5))), [["2025-01-01", "2025-06-01"]])
    envb, _f = _st_env(infos=bad2)
    tb = "\n".join(legs_lines(envb, legs_data(envb)))
    prob = "fields only in the incumbent's config (5): " + ", ".join("q" * 40 + "%d" % i for i in range(4))
    check("card on disk, NOT a patch over the champion: " + prob[:100] + ")" in tb, "legs_lines: the problem of a card is cut at 100 characters")
    # ---- legs_data: a leg with a tape that is excluded for another reason is not 'without a predecessor'
    t215x = fx["t215"] + [{"symbol": "NZDCHF", "catalog": "C", "run_id": ""}]
    t187x = fx["t187"] + [{"catalog": "V9_NZDCHF_CONS", "family": "V9_NZDCHF_CONS", "objective": "consistent_income", "run_id": "abc12345", "score": 1.0}]
    envn, _f = _st_env(registry_fn=lambda p: t215x if p == T215_LIST else t187x)
    dn = legs_data(envn)
    check("NZDCHF" not in dn["no_pred"] and any(e["sym"] == "NZDCHF" for e in dn["excluded"]), "legs_data: a symbol excluded only for a missing run id is not listed as a leg without a predecessor")
    # ---- commands
    sha = None
    with tempfile.TemporaryDirectory() as td:
        out = []
        envp, _f = _st_env(out=out.append)
        pth = os.path.join(td, "plan.json")
        cmd_plan(envp, pth)
        sha = S1.file_sha(pth)
        check(("plan written: %s (sha256 %s)" % (rel(pth), sha[:12])) in out[-1], "cmd_plan: the file and the first 12 characters of its sha256 (no more)")
        out.clear()
        cmd_check_plan(envp, pth)
        check(("(sha256 %s): stage 1" % sha[:12]) in out[0], "cmd_check_plan: the first 12 characters of the sha256")
        envq, _f = _st_noisy_env(out=out.append)
        out.clear()
        rc = cmd_plan(envq, os.path.join(td, "p2.json"))
        check(rc == 1 and sum(1 for m in out if m.startswith("  PROBLEM ")) == 30, "cmd_plan: thirty problems are printed, not more: %d" % sum(1 for m in out if m.startswith("  PROBLEM ")))
        out.clear()
        rc = cmd_check_plan(_st_env(out=out.append, problems=lambda s, c: ["p1", "p2", "p3"])[0], pth)
        check(rc == 1 and sum(1 for m in out if m.startswith("  PROBLEM ")) == 40, "cmd_check_plan: forty problems are printed, not more: %d" % sum(1 for m in out if m.startswith("  PROBLEM ")))
        out.clear()
        with _st_patched(lint_plan=lambda rows, e: {"n": 1, "problems": [], "warnings": ["w1", "w2"], "to_run": 0, "keys": [], "by": {}, "jobs": []}):
            rcw = cmd_check_plan(envp, pth)
        check(rcw == 0 and "  warning w1" in out and "  warning w2" in out, "cmd_check_plan: warnings are printed")
        d = design_data(_st_noisy_env(pilot_fn=lambda: {})[0])
        lines = design_lines(_st_env(pilot_fn=lambda: {})[0], d)
        check(sum(1 for x in lines if x.startswith("  PROBLEM ")) == 20, "design_lines: twenty problems are printed, not more: %d" % sum(1 for x in lines if x.startswith("  PROBLEM ")))
    calls = []
    marker = object()
    envd, _f = _st_env(farm=marker, wait_for_memory=lambda farm, g, w=0, sleep=None, clock=None, out=None: (calls.append(("wait", g, w)) or (True, 100.0)), sleep=lambda s: None)
    got = []
    cmd_launch(envd, "P.json", launcher=lambda path, stage, era, farm=None, dry=False, hooks=None: got.append((path, stage, era, dry)) or 0)
    check(got == [("P.json", None, None, False)] and calls == [("wait", MIN_AVAIL_GB, 0.0)], "cmd_launch: the defaults are no stage, no era, no dry run, no waiting: %s %s" % (got, calls))


def _st_gaps2(check, near) -> None:
    fx = _st_fixture()
    # ---- the mini-run: long ids, other max_spread
    infos = dict(fx["infos"])
    infos[("V9_GBPCHF_CONS", "ea97d832")] = _st_info(_st_icfg(grid_step_base_pips_buy=42, max_spread=40), [["2025-01-01", "2025-06-01"]])
    env, _f = _st_env(infos=infos)
    _d, rows, _n, _b = _st_plan_of(env)
    pk = dict((t, r) for t, r, _w in pick_mini(env, rows))
    check(pk["M1"]["config_patch"] == {"grid_step_base_pips_buy": 42, "max_spread": 40} and pk["M2"]["config_patch"] == {"max_spread": 40}, "direct_twin: the no-op patch is the incumbent's OWN max_spread")
    check(lint_direct(pk["M2"], env) == [], "lint_direct: a twin with the incumbent's own max_spread is clean")
    m1 = dict(pk["M1"], incumbent=dict(pk["M1"]["incumbent"], run_id="ea97d832zz"))
    tw = direct_twin(env, m1)
    check(tw["arm"] == "incdir_ea97d832" and tw["direct"] == {"catalog": "V9_GBPCHF_CONS", "run_id": "ea97d832"} and tw["config_patch"] == {"max_spread": 40}, "direct_twin: a long run id is cut at 8 characters in the arm name and in the card reference")
    envn, _f = _st_env(infos={})
    check(direct_twin(envn, pk["M1"])["config_patch"] == {"max_spread": 50}, "direct_twin: without the card the no-op patch is the default max_spread")
    tw2 = dict(tw, incumbent=dict(m1["incumbent"]))
    check(lint_direct(tw2, env) == [] and expected_card(tw2) == "V9_GBPCHF_CONS/ea97d832", "lint_direct, expected_card: long run ids are compared on 8 characters")
    check(lint_direct(dict(tw2, direct={"catalog": "V9_GBPCHF_CONS", "run_id": "ea97d832zz"}), env) == [], "lint_direct: a long run id of the direct card is the same card")
    check(any("incdir_" in p for p in lint_direct(dict(tw2, arm="incdir_ea97d83"), env)), "lint_direct: the arm name carries 8 characters of the run id")
    check(share_of({"n_differ": 1, "n_a": 0, "n_b": 0}) == 1.0, "share_of: the denominator is at least 1")
    # ---- judge_mini texts
    d0, d1 = _st_mdoc("T215_PASSPORT_GBPCHF", "ac949a15", {"max_spread": 50}, _st_cyc(10)), _st_mdoc("T215_PASSPORT_GBPCHF", "ac949a15ffff", pk["M1"]["config_patch"], _st_cyc(10, 0.5))
    base = _st_icfg()
    inc = _st_icfg(grid_step_base_pips_buy=42, max_spread=40)
    j = judge_mini("M1", pk["M1"], d1, None, "arm", d0, "the S1d champion control", base, inc)
    check(j["ok"] and "    against the S1d champion control: 10 cycles here, 10 there, 10 positions differ (100.00 percent), first at 0" in j["lines"], "judge_mini: a long run id of the document is the same card; the arm line is exact: %s" % j["lines"])
    check(judge_mini("M1", pk["M1"], None, None, "arm", d0, "x", base, inc)["ok"] is False, "judge_mini: no document is not ok")
    many = dict((("f%d" % i), i) for i in range(8))
    rowm = dict(pk["M1"], config_patch=many)
    jm = judge_mini("M1", rowm, dict(d1, config_patch={}), None, "arm", d0, "x", None, None)
    check("    patch fields HELD 0 of 8; NOT HELD: f0, f1, f2, f3, f4, f5" in jm["lines"], "judge_mini: six fields that are not held are named")
    same = dict(d1, cycles_raw=d0["cycles_raw"])
    js = judge_mini("M1", pk["M1"], same, None, "arm", d0, "the control", base, inc)
    check("the cycles are the reference's in 100.00 percent of the positions (< 1 percent differ): the changed path did not fire" in " ".join(js["fail"]), "judge_mini: the message of a path that did not fire is exact: %s" % js["fail"])
    one = _st_cyc(200)
    two = [dict(c) for c in one]
    two[3]["profit"] += 1.0
    jn = judge_mini("M1", pk["M1"], dict(d1, cycles_raw=two), None, "arm", dict(d0, cycles_raw=one), "x", base, inc)
    check("the cycles are the reference's in 99.50 percent of the positions (< 1 percent differ)" in " ".join(jn["fail"]), "judge_mini: 1 position of 200 is 99.50 percent the reference's")
    d2 = _st_mdoc("V9_GBPCHF_CONS", "ea97d832", {"max_spread": 40}, _st_cyc(10, 0.5))
    jsame = judge_mini("M2", pk["M2"], d2, None, "same", dict(d1, cycles_raw=_st_cyc(10, 0.5)), "M1", base, None)
    check(jsame["ok"] and "    against M1: 10 cycles here, 10 there, 0 positions differ; sections that differ: none" in jsame["lines"], "judge_mini: the line of a same-run comparison says 'none': %s" % jsame["lines"])
    jd = judge_mini("M2", pk["M2"], dict(d2, ticks=7), None, "same", dict(d1, cycles_raw=_st_cyc(10, 0.5)), "M1", base, None)
    check("not the same run as M1 (sections that differ: ticks; 0 positions)" in " ".join(jd["fail"]), "judge_mini: the failing same-run message names the sections")
    pc = {"identical": False, "n_cycles": (3, 5), "whole": {"local": "L", "farm": "F"}, "first_cycle": {"index": 2}}
    jp = judge_mini("M3", pk["M3"], _st_mdoc("T215_PASSPORT_EURUSD", "6942bdb4", {"max_spread": 50}, _st_cyc(5), arm="noop"), None, "parity", None, "", base, None, pc)
    check("    parity with the local document: DIFFERENT; cycles local 3 / farm 5; whole-document digest local L / farm F" in jp["lines"] and "(first differing cycle 2)" in " ".join(jp["fail"]), "judge_mini: the parity line is exact: %s" % jp["lines"])
    its = scored_mini_items([{"tag": "M1", "ok": True, "diff": {"share": 0.5, "n_differ": 5}}], {})
    check(PRED_TEXT[80] in its[1] and "M1 against its control 0.5000 of positions" in its[1], "scored_mini_items: the text of (80) and the share of positions of M1")
    # ---- the mini-run end to end: more of what the report must say
    with tempfile.TemporaryDirectory() as td:
        plan = os.path.join(td, "plan.json")
        paths = dict(PLAN_PATH=plan, STATE_PATH=os.path.join(td, "state.json"), MINI_REPORT=os.path.join(td, "mini.txt"), LOG_DIR=td)
        waits, cores = [], []
        envm, rowsm, picks, docs, state, local = _st_mini_world(wait_for_memory=lambda farm, g, w=0, sleep=None, clock=None, out=None: (waits.append(w) or (True, 177.0)), farm_core=lambda farm: (cores.append(farm) or EXPECT_CORE))
        S1.write_plan(rowsm, plan)
        with _st_patched(**paths), _st_patched_attrs(S1, cached_cards=lambda: contextlib.nullcontext()):
            with contextlib.redirect_stdout(io.StringIO()):
                rc = cmd_mini(envm, wait_hours=2.0)
            text = io.open(paths["MINI_REPORT"], encoding="utf-8").read()
            check(rc == 0 and waits == [7200.0] * 4 and cores == ["FARM"], "cmd_mini: the wait is given in seconds; the farm is asked for its core: %s %s" % (waits, cores))
            check(text.count("champion config + the document's patch rebuilds the incumbent's config: yes") == 2 and "M1 against its control 0.5000" not in text and "(80) HIT" in text, "cmd_mini: M1 and M4 rebuild the incumbent's config from the document's patch")
            cores.clear()
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_mini(envm, report_only=True)
            check(cores == ["FARM"], "cmd_mini --report-only: the farm is asked for its core through the farm of the environment")
            m2p = [p for p in docs if "incdir" in p][0]
            docs[m2p] = dict(docs[m2p], cycles_raw=_st_cyc(10, 0.9))
            with contextlib.redirect_stdout(io.StringIO()):
                check(cmd_mini(envm, report_only=True) == 1, "cmd_mini --report-only: a failing job makes the exit code 1")
        envl, rowsl, picksl, docsl, statel, locall = _st_mini_world(local_doc=lambda sym, era: None)
        S1.write_plan(rowsl, plan)
        with _st_patched(**paths), _st_patched_attrs(S1, cached_cards=lambda: contextlib.nullcontext()):
            with contextlib.redirect_stdout(io.StringIO()):
                rcl = cmd_mini(envl)
            tl = io.open(paths["MINI_REPORT"], encoding="utf-8").read()
            check(rcl == 1 and "FAIL: the local reference document is not available: the pair's farm path is not proven" in tl, "cmd_mini: without a local document M3 fails ('not proven') and nothing crashes")

        def boom(farm):
            raise OSError("e" * 300)
        enve, _r, _p, _d, statee, _l = _st_mini_world(farm_core=boom)
        S1.write_plan(rowsm, plan)
        with _st_patched(**paths), _st_patched_attrs(S1, cached_cards=lambda: contextlib.nullcontext()):
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_mini(enve)
            check(any(m == "[T-619i] the farm core could not be read (OSError: " + "e" * 100 + ")" for m in statee["out"]), "cmd_mini: the error of the farm core is cut at 100 characters")


def _st_gaps3(check, near) -> None:
    # ---- blocks
    check(block_label("2022-10-15T00:00:00") == "2022H2" and block_label("2022-11-01T00:00:00") == "2022H2" and block_label("2022-12-31T00:00:00") == "2022H2" and block_label("2022-06-30T00:00:00") == "2022H1", "block_label: the month is two characters (10, 11, 12 are the second half)")
    check(fewest_blocks({"a": 0.5}) == (1, 0.5, 0.5) and fewest_blocks({"a": -3.0, "b": -3.0, "c": -3.0}) == (2, -6.0, -9.0), "fewest_blocks: a total under 1 keeps its sign; a negative total counts its blocks one by one")
    check(fewest_blocks({"a": 10.0, "b": 0.0, "c": -4.0}, 2.0) == (1, 10.0, 6.0), "fewest_blocks: a block of zero effect is not taken")
    # ---- predictions
    h, v = p81([_st_c("A", "early", "win"), _st_c("B", "early", "tie"), _st_c("C", "early", "loss"), _st_c("D", "early", "loss")])
    check("the champion won 1, tied 1, lost 2 of 4 cells (bar: won <= 2.0)" in v, "p81: the tied and lost counts are exact: %s" % v)
    check(p82([_st_c("A", "early", "win", a_floor=100.0), _st_c("B", "early", "win", a_floor=100.0), _st_c("C", "early", "win", a_floor=120.0)])[0] is False, "p82: equal floors are not 'above'")
    h, v = p83([_st_c("L%d" % i, "early", "win", a_tr=150 if i < 7 else 100) for i in range(10)])
    check(h is True and "the champion trades more in 7 of 10 cells (bar >= 7.0)" in v, "p83: the bar in the text is 70 percent of the cells: %s" % v)
    check(p88([_st_c("GBPCHF", "early", "win", d_closed=0.25, d_mark=0.0), _st_c("GBPCHF", "mid", "win", d_closed=0.25, d_mark=0.0)])[0] is True, "p88: a difference of +0.5 is positive")
    # ---- pilot
    rows = {"champion|2012": {"income": 1.0}, "incumbent_v9|2012": {"income": 1.0}}
    s = pilot_era_sums(rows, "early")
    check(s["won"] == 0 and s["lost"] == 0 and s["trades"] == (0, 0), "pilot_era_sums: a tie is neither won nor lost; a missing trade count is 0")
    rows2 = {}
    for y in range(2008, 2022):
        rows2["champion|%d" % y] = {"income": 10.0}
        rows2["incumbent_v9|%d" % y] = {"income": 4.0 if y % 2 else 12.0}
    L = pilot_lines(rows2)
    r3 = [x for x in L if "2015-2021 (the years of the mid era)" in x and "incumbent_v9" in x][0]
    check(" 7 years, income won 4 lost 3 tied 0; sum +70 against +52 (difference +18); trades 0 against 0" in r3, "pilot_lines: the years of the mid era are 2015-2021: %s" % r3)
    t1 = {"champion|2012": {"income": 1.0}, "incumbent_v9|2012": {"income": 1.0}}
    check(any("trades 0 against 0" in x for x in pilot_lines(t1)), "pilot_lines: a missing trade count is 0")
    # ---- tables and segments
    c = _st_c("GBPCHF", "early", "win")
    check("early ea97d8 |" in table_lines([c], "primary", "adaptive")[2], "table_lines: the incumbent's run id is cut at 6 characters")
    cells = [_st_c("A", "early", "win"), _st_c("A", "mid", "win"), _st_c("B", "early", "loss"), _st_c("B", "mid", "tie"), _st_c("C", "early", "win"), _st_c("C", "mid", "win")]
    L = segments_lines(cells, "primary", "adaptive")
    check("all 4 / 1; without A 2 / 1; without B 4 / 0; without C 2 / 1" in L[1], "segments_lines: leave-one-leg-out with unequal counts: %s" % L[1])
    check("era early: won 2, tied 0, lost 1 of 3; d closed +30" in L[2] and "era mid  : won 2, tied 1, lost 0 of 3; d closed +30" in "\n".join(L), "segments_lines: the era counts are exact: %s" % L[2:6])
    bl = {}
    for i in range(7):
        bl["2011H%d" % (1 + i % 2) + "-%d" % i] = float(10 - i)
    big = [_st_c("A", "early", "win", blocks=bl)]
    Lb = segments_lines(big, "primary", "adaptive")
    top = [x for x in Lb if "the fewest" in x][0]
    check(top.count("early ") == 5 and top.endswith("early 2011H1-0 +10, early 2011H2-1 +9, early 2011H1-2 +8, early 2011H2-3 +7, early 2011H1-4 +6)"), "segments_lines: five blocks are listed, the largest first: %s" % top)
    tie_blocks = {"2010H2": 5.0, "2011H1": -5.0, "2012H1": 4.0}
    tb = segments_lines([_st_c("A", "early", "win", blocks=tie_blocks)], "primary", "adaptive")
    check([x for x in tb if "the fewest" in x][0].endswith("(early 2010H2 +5, early 2011H1 -5, early 2012H1 +4)"), "segments_lines: blocks of equal size are listed by name")
    # ---- decision, caveats
    L = decision_lines([])
    check("words none" in L[1] and "words none" in L[2], "decision_lines: both routes say 'words none' when nothing is scored")
    twelve = caveat_lines({"gone": ["g%d" % i for i in range(12)]})
    check("(g0; g1;" in twelve[1] and "g11)" in "\n".join(twelve) and "; ...)" not in "\n".join(twelve), "caveat_lines: exactly twelve cards are named in full, no '...'")
    # ---- design
    fx = _st_fixture()
    lib = lambda p: ("Nevod_run_catalog_archive" in p) and ("V9_AUDCAD_CONS" in p)           # noqa: E731
    d = design_data(_st_env(pilot_fn=lambda: {}, exists=lambda p: lib(p) or "/s1d/" in p.replace(os.sep, "/") or "/s1e/" in p.replace(os.sep, "/"))[0])
    check(d["archive"] == ["V9_AUDCAD_CONS"], "design_data: a gone catalog found in the archive is reported")
    lrc = lambda p: p.replace(os.sep, "/").endswith("run_catalog/V8_GBPCHF_CAP") or "/s1d/" in p.replace(os.sep, "/") or "/s1e/" in p.replace(os.sep, "/")           # noqa: E731
    d = design_data(_st_env(pilot_fn=lambda: {}, exists=lrc)[0])
    check(d["archive"] == ["V8_GBPCHF_CAP"], "design_data: a gone catalog found in run_catalog is reported")
    with _st_patched(PROB={81: 0.11, 82: 0.22, 83: 0.33}):
        pc = plain_ctx(design_data(_st_env(pilot_fn=lambda: {})[0]))
    check((pc["p81"], pc["p82"], pc["p83"]) == (11, 22, 33), "plain_ctx: the three probabilities of the paragraph are those of (81), (82), (83)")
    envh, _f = _st_env(pilot_fn=lambda: {}, mtime_fn=lambda p: "")
    check("(written ?)" in design_lines(envh, design_data(envh))[1] and "T187_CHAMPIONS/champions.json (written ?)" in design_lines(envh, design_data(envh))[1], "design_lines: a registry without a date is '?'")
    envx, _f = _st_env(pilot_fn=lambda: {}, infos={})
    dx = design_data(envx)
    check("(c) nothing: the plan then covers no leg only." in "\n".join(design_lines(envx, dx)), "design_lines: when every incumbent card is gone the plan covers no leg")
    # ---- files and the local reading
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "x.json")
        write_json({"b": [1, 2], "a": "z"}, p)
        check(io.open(p, encoding="utf-8").read() == json.dumps({"b": [1, 2], "a": "z"}, ensure_ascii=True, indent=1, sort_keys=True), "write_json: one space of indentation, sorted keys")
        jd = os.path.join(td, "J")
        with _st_patched(JUDGE_DIR=jd):
            write_json({"champion": "abc"}, os.path.join(jd, "C2", "champion.json"))
            write_json([{"window": ["a", "b"]}], os.path.join(jd, "C2", "runs.json"))
            check(real_judge("C2")["windows"] == [("a", "b")], "real_judge: a record without a selection window")
            write_json({"champion": "abc", "is_window": ["1", "2", "3"]}, os.path.join(jd, "C2", "champion.json"))
            check(real_judge("C2")["windows"] == [("a", "b")], "real_judge: a selection window of three dates is not a window")
            write_json({"champion": "abc", "is_window": ["1", "2"]}, os.path.join(jd, "C2", "champion.json"))
            check(real_judge("C2")["windows"] == [("1", "2"), ("a", "b")], "real_judge: the selection window counts")
        card = {"run_id": "deadbeef12", "config": {"a": 1}, "test_runs": []}
        with _st_patched(ROOT=td, INFO_DIR=os.path.join(td, "info")):
            write_json(card, os.path.join(td, "run_catalog", "CAT", "X_NA_NA_NA_BS_deadbeef12.json"))
            real_card_info("CAT", "deadbeef12")
            check(os.path.exists(os.path.join(td, "info", "CAT__deadbeef.json")) and not os.path.exists(os.path.join(td, "info", "CAT__deadbeef1.json")), "real_card_info: the cache file is named with 8 characters of the run id")
    seen = []
    with _st_patched_attrs(T14, run_jobs=lambda jobs, w, wait, out=None: (seen.append((len(jobs), w, wait)) or 0), make_job=lambda *a, **k: {"key": "k"}, plan_jobs=lambda rows: [{"key": "k"}]):
        rc = real_run_job({"sym": "S", "era": "early", "arm": "a", "config_patch": {"x": 1}, "sub": "s"}, out=lambda m: None)
    check(rc == 0 and seen == [(1, 1, True)], "real_run_job: one job, one worker, wait for it: %s" % seen)
    from python_bridge import provenance as _prov
    with _st_patched_attrs(_prov, core_sha256=lambda: "0123456789abcdef"):
        check(real_local_core() == "01234567", "real_local_core: eight characters of the core hash")
    with _st_patched_attrs(T14, tree_digest=lambda h: "0123456789abcdef0123", local_code_hashes=lambda: {}):
        check(real_tree() == "0123456789ab", "real_tree: twelve characters of the tree digest")


def _st_gaps4(check, near) -> None:
    noop_rows = [{"sym": "EURUSD", "era": e, "route": "adaptive", "lever": "noop", "stage": 3} for e in ERAS]
    bl = [{"sym": "EURUSD", "incumbent": {"run_id": "fa792d92"}, "stage": 3, "route": "adaptive"}]
    gh = ghost_rows(bl, noop_rows)
    check(len(gh) == 2 and all(g["lever"] == "inc" for g in gh), "ghost_rows: an extension leg that has its noop rows in the plan needs no more")
    env, f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env)
    check(_st_probs(_st_lint_with(rows, env, lambda rr: rr[0]["incumbent"].update(run_id="53b10f8cZZ"))) == "", "lint_plan: a run id of the incumbent record longer than 8 characters is the same card")

    def heads_long(p):
        sym = os.path.basename(p).split("_")[0]
        c, r = f["ref"][sym]
        return {"catalog": c, "run_id": r[:8] + "ZZZZ", "static": "/s1e/" in p.replace(os.sep, "/"), "driver": "per_side", "swap": "on"}
    check(_st_probs(lint_plan(rows, _st_env(heads=heads_long)[0])) == "", "lint_plan: a run id of the control document longer than 8 characters is the same card")
    rb = lint_plan(rows, _st_env(heads=lambda p: {"catalog": "OTHER", "run_id": "ffffffffEXTRA", "static": "/s1e/" in p.replace(os.sep, "/"), "driver": "per_side", "swap": "on"})[0])
    check(any("the control document holds OTHER/ffffffff, not the champion of today " in p for p in rb["problems"]), "lint_plan: the message names the control document's card on 8 characters")
    ws7 = [("2023-%02d-01" % i, "2023-%02d-28" % i) for i in range(1, 8)]
    check(window_text({"windows": ws7, "sources": ["s"]}).endswith(" (+1 more) [s]"), "window_text: seven windows show six and '+1 more'")
    row = {"direct": {"catalog": "V9_GBPCHF_CONS", "run_id": "ea97d832zz"}, "champion": "X/y"}
    check(expected_card(row) == "V9_GBPCHF_CONS/ea97d832" and expected_card({"champion": "X/y"}) == "X/y", "expected_card: 8 characters of the direct run id; the champion's text for a patch route")
    h, v = p81([_st_c("A", "early", "win"), _st_c("B", "early", "tie"), _st_c("C", "early", "loss"), _st_c("D", "early", "loss"), _st_c("E", "early", "loss")])
    check("the champion won 1, tied 1, lost 3 of 5 cells (bar: won <= 2.5)" in v, "p81: the counts are exact with unequal groups: %s" % v)
    rows2 = {}
    for y in range(2008, 2023):
        rows2["champion|%d" % y] = {"income": 10.0, "trades": 1}
        rows2["incumbent_v9|%d" % y] = {"income": 4.0 if y % 2 else 12.0, "trades": 1}
    L = pilot_lines(rows2)
    r3 = [x for x in L if "2015-2021 (the years of the mid era)" in x and "incumbent_v9" in x][0]
    r4 = [x for x in L if "2008-2021 (all)" in x and "incumbent_v9" in x][0]
    check(" 7 years, income won 4 lost 3" in r3 and "15 years" in r4, "pilot_lines: a year after 2021 belongs to no era block (but to 'all'): %s | %s" % (r3[:90], r4[:90]))
    envx, _f = _st_env(pilot_fn=lambda: {}, infos={})
    check("5. THE EVIDENCE THE DESIGN CAN BUY: 0 legs have a primary incumbent card on disk (none)" in "\n".join(design_lines(envx, design_data(envx))), "design_lines: no leg with a card is 'none'")


def _st_gaps5(check, near) -> None:
    env, _f = _st_env()
    _d, rows, _n, _b = _st_plan_of(env)
    p = _st_probs(_st_lint_with(rows, env, lambda rr: (rr[0]["incumbent"].update(run_id="402c713fZZ"), rr[0].update(arm="inc_402c713f"))))
    check("the incumbent IS the champion" in p, "lint_plan: an incumbent record whose run id is the champion's on 8 characters IS the champion (a longer id does not hide it)")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t619_incumbents self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _st_body()
    finally:
        subprocess.run, subprocess.Popen = real


SECTIONS = ("_st_fixes", "_st_registry", "_st_patch", "_st_plan", "_st_lint", "_st_cost", "_st_real", "_st_envclass", "_st_legs_lines", "_st_commands", "_st_pick", "_st_judge", "_st_mini_e2e", "_st_blocks", "_st_cells", "_st_family", "_st_preds", "_st_tables", "_st_segments", "_st_ll", "_st_pilot", "_st_decision", "_st_caveats", "_st_render_score", "_st_cmd_score", "_st_design", "_st_misc", "_st_main", "_st_gaps1", "_st_gaps2", "_st_gaps3", "_st_gaps4", "_st_gaps5")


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
        fn = globals()[name]
        try:
            with contextlib.redirect_stdout(quiet):
                fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (name, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t619_incumbents self-test FAILED: %d of %d checks" % (len(bad), n_checks[0]))
        return 1
    print("self-test t619_incumbents: OK (%d checks, %.1f s)" % (n_checks[0], time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--design", action="store_true")
    ap.add_argument("--legs", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--write")
    ap.add_argument("--check-plan", metavar="PLAN")
    ap.add_argument("--cost", action="store_true")
    ap.add_argument("--plan-file")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--launch", metavar="PLAN")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=ERAS)
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    env = Env()
    if a.legs:
        return cmd_legs(env)
    if a.design:
        with S1.cached_cards():
            return cmd_design(env, a.write or DESIGN_REPORT)
    if a.plan:
        with S1.cached_cards():
            return cmd_plan(env, a.write)
    if a.check_plan:
        with S1.cached_cards():
            return cmd_check_plan(env, a.check_plan)
    if a.cost:
        return cmd_cost(env, a.plan_file)
    if a.mini:
        return cmd_mini(env, a.dry, a.report_only, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.launch:
        with S1.cached_cards():
            return cmd_launch(env, a.launch, a.stage, a.era, a.dry, 0.0 if a.wait_hours is None else a.wait_hours)
    if a.progress:
        with S1.cached_cards():
            return cmd_progress(env)
    if a.score:
        with S1.cached_cards():
            return cmd_score(env, a.write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
