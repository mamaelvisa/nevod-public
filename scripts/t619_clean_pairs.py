#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from run cards and run documents (halves of a card, t514.cell_metric of a document), not through scripts/verdict_table.py; each one is PAIRED (an arm against its parent on the SAME judged half or window), DECOMPOSED (closed profit and end mark apart as differences, floor apart) and carries a trades column
# rank:ok - the ranking inside the cap05 plan (champion_A) is the MEASURED object of the clean pair and is preceded by the scripts/rank_signal.py pre-check; the random parents are drawn, not ranked
"""T-619: THE CLEAN PAIRS OWED BY THE CENSUS T-495 - the lot cap x0.5 on the honest pool (plan cap05) and the volatility-gate family on the history eras (plan gate_eras): the plans, the lint, the cost, the judged mini-run, the launchers and the scorer.

WHY.  docs/reports/T495_biased_verdict_census.txt found that a verdict of the shape 'arm X lost to the CHAMPION on the window the champion was selected on' is biased in favour of the champion (CLAUDE.md, ranking rule: 'the comparator
must be built on the same half as the arms').  The only completed clean pair is T-274.8.  Two cures are owed and are pure engine work: T-479.1 / T-479.2 (the lot cap x0.5; the honest pool run_catalog/T274_POOL_*_PAD0p30 holds the comparator
built on the same half, the ARM is missing) and T-426.3 (the volatility gate family; the clean path is the history eras 2010-2022, where the champion was not selected).  This module BUILDS the jobs, JUDGES a mini-run, LAUNCHES (only when the duty
session calls it) and SCORES.  It starts no engine locally and writes nothing under python_bridge; every engine job goes to the farm.

DEFINITIONS (fixed before any T-619 outcome existed)
  CLEAN PAIR (cap05).  Per leg of the honest pool (AUDCAD sell, EURCHF sell, EURGBP buy, GBPCHF sell, NZDUSD buy; 100 configs per leg on the window 2022-06-01..2026-07-01, the book pad inside, flags of t215_realmoney.flags_for('realmoney')):
      the PARENT is a pool config; the ARM is the same config with max_lot_base_buy and max_lot_base_sell x0.5 (t479_lot_cap.arm_cfg, 4 decimals), run on the SAME window, flags and pad.  Both are judged on ONE half of the window (cut at the middle of
      the hourly curves, as t274_side_doctor.halves_of cuts).  CHAMP parents: champion_A = the best config on the SELECTION half by engine income/floor among the pool configs WITHOUT the registry champion (it saw both halves), through the passport
      gate of the campaign (champion_judge lab-4y) when at least 3 rivals pass it, ungated otherwise (as t274_honest_pool.honest does), judged on the OTHER half; both directions of the split (forward: select A, judge B; back: select B, judge A).
      RAND parents: RAND_K = 5 pool configs per leg drawn at random (random.Random('619|<SYM>')) from the same rival set minus the CHAMP picks, judged on BOTH halves: the random-subset control that separates 'the lever has this effect' from 'the effect on a
      selected config'.  RERUN parents: the CHAMP parents re-run unchanged on the current core (the pool cards were computed on core 009cb538, the arms are computed on 41c36b9f): needed only if the mini-run shows drift.
      The PRE-CHECK (rank_signal.signal, rho > 0.4 and drift/spread < 1.0) is computed on the very set the selection is made from and printed per leg; where it forbids ranking the CHAMP cell is a REFERENCE and the RAND median is the reading.
  READINGS.  PRIMARY = the piggy bank (CLAUDE.md money rule): income per capital of the half, capital = the least deposit the withdrawal machine (t268 mode tp) lives through the half with (t354_short_ladder.half_row); the word is
      t354_short_ladder.word at the T-449 noise floor 0.27 percent (won / tied / lost of the ARM against its parent).  SECOND = the HALF FLOOR reading: NAV income of the half over the half's floor (t274_side_doctor.halves_of; it is the floor of the HALF, not the engine's floor of the whole run).
      Income is a DIFFERENCE in two parts, closed profit (cycles closed in the half) and end mark (the floating at the cut or at the end); the floor and the trades are columns; a ratio across a negative base is never taken.
  CLEAN PAIR (gate_eras).  History eras early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01 on the farm path of t614_farm_hist: the ARM = the champion card with the gate OFF (vol_stop_trade_timing 0) or with the equal-volume threshold of
      docs/reports/T426_gate_calibrate.json (vol_candle_max_size = the rounded pips_vol, as t426_gate_run.patch_for); the CONTROL = the champion card as it stands (gate 15 pips) on the same window and route.  The champion was selected on 2022-2026 on OUR tape,
      so on the epochs it is not an advantaged comparator.  The route is the ADAPTIVE one (the farm control documents of S1d exist for the seven proven pairs); the STATIC twin (the route of the live bots) is stage 2.  Only the pairs with a history tape
      on the farm can be done: AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY (proven) and EURUSD NZDUSD (tapes on the farm, no parity proof yet); GBPNZD has a local history tape that is not on the farm.  USDJPY has no calibration row, so no eqvol arm.
  UNIT OF EVIDENCE = THE LEG (CLAUDE.md, 24.10).  Every result is a per-leg row first (and per era / per half); a pooled number is a reference; the verdict word per leg effect vector is scripts/leg_or_law.py; units of one pair and era
      share one tape (the 14 price paths of the pair-era cells and the 5 tapes of the cap05 legs are not independent observations): sign tests on units are anti-conservative, and the report says so.
  SEGMENTS every time: leave-one-leg-out of every count, the tape-start half-year share of the closed-profit effect, and the few half-year blocks that carry it.

COMMANDS
    python -X utf8 scripts/t619_clean_pairs.py --self-test
    python -X utf8 scripts/t619_clean_pairs.py --precheck                     # the rank pre-check of the five pool legs on today's definitions (T-505 NAV), the picks, written to docs/reports/T619_precheck.txt
    python -X utf8 scripts/t619_clean_pairs.py --plan cap05|gate_eras [--write logs/t619/plan_<name>.json]
    python -X utf8 scripts/t619_clean_pairs.py --check-plan logs/t619/plan_<name>.json
    python -X utf8 scripts/t619_clean_pairs.py --cost [--plan-file PATH ...]  # jobs, worker-hours, wall hours and the fleet by memory
    python -X utf8 scripts/t619_clean_pairs.py --mini [--dry] [--report-only] [--wait-hours H]   # the judged mini-run: 2 jobs per plan, ONE AT A TIME, each started with MemAvailable >= 70 GB; docs/reports/T619_clean_pairs_mini.txt
    python -X utf8 scripts/t619_clean_pairs.py --launch PLAN [--stage N] [--era early|mid] [--legs A,B] [--dry] [--wait-hours H]   # the duty session's
    python -X utf8 scripts/t619_clean_pairs.py --progress
    python -X utf8 scripts/t619_clean_pairs.py --score cap05|gate_eras [--write PATH]

Provenance: written 25.10.2026 (evening), task T-495 (the cure of the census), instrument id T-619.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import glob
import hashlib
import io
import json
import math
import os
import random
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): units, paired statistics, launcher with its memory-sized fleet, judge_job
import t613_variants as V                         # noqa: E402 - the memory gate, the mini flow, the core line, the retry (never edited)
import t616_dropfix as D                          # noqa: E402 - the engine's own lot ladder over the adaptive factor envelope (never edited)
import t274_side_doctor as SD                     # noqa: E402 - halves_of, pad_of, slot_mb, the window of the pool (never edited)
import t274_honest_pool as HP                     # noqa: E402 - the pool: legs, catalog names, champion key (never edited)
import t354_short_ladder as S354                  # noqa: E402 - the piggy bank of a card (leg_of, half_row, word) (never edited)
import t426_gate_run as G26                       # noqa: E402 - patch_for (the arms of the gate) and outcome (the old floor-first word) (never edited)
import t479_lot_cap as T479                       # noqa: E402 - arm_cfg (the cap arm) (never edited)
import rank_signal as RS                          # noqa: E402 - the pre-check (never edited)
import leg_or_law as LL                           # noqa: E402 - the verdict word per leg effect vector (never edited)

T, T14, W = S1.T, S1.T14, S1.W
PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
BORDER = D.BORDER                                 # the typed caveat words: a limit of the corpus
SCHEMA = 1
OWNER = "T-495"                                   # the task that owns the debts typed below
EXPECT_CORE = V.EXPECT_CORE                       # core_sha256()[:8] of the engine the arms run on
POOL_CORE = "009cb538"                            # core_sha256()[:8] of the pool cards (captured 17.09.2026)
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
LOG_DIR = os.path.join(ROOT, "logs", "t619", "clean_pairs")      # a sub-directory of its own: the siblings of the T-619 batch write plan_*.json and units/ into logs/t619
PLAN_PATH = os.path.join(LOG_DIR, "plan_%s.json")
POOL_CACHE = os.path.join(LOG_DIR, "pool_%s_%s.json")
STATE_PATH = os.path.join(LOG_DIR, "mini_state.json")
PLAIN_PATH = os.path.join(LOG_DIR, "plain_ru.txt")           # the operator paragraph, written by hand AFTER the numbers and embedded verbatim in the mini report
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_clean_pairs_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_clean_pairs_score_%s.txt")
PRECHECK_REPORT = os.path.join(ROOT, "docs", "reports", "T619_precheck.txt")
OLD_CAP_REPORT = os.path.join(ROOT, "docs", "reports", "T479_lot_cap.txt")
OLD_GATE_JSON = os.path.join(ROOT, "docs", "reports", "T426_gate_run.json")
CAL_JSON = os.path.join(ROOT, "docs", "reports", "T426_gate_calibrate.json")
PLANS = ("cap05", "gate_eras")
CAP_K = 0.5                                       # the lot cap dose of T-479.1
CAP_STUDY = "t619_cap05"
CAP_FIELDS = ("max_lot_base_buy", "max_lot_base_sell")
RAND_K = 5                                        # random parents per leg (RAND tier): the pre-check forbids ranking on 4 of the 5 legs, so the RAND median is the reading there and three parents are too few for a median
RAND_SEED = 619
GATE_MIN = 3                                      # the passport gate applies to the choice when at least this many rivals pass it (t274_honest_pool.honest)
DATE_FROM, DATE_TO, DEPOSIT = SD.DATE_FROM, SD.DATE_TO, SD.DEPOSIT
SIDE_OF = dict(HP.LEGS)                           # {symbol: weak side} of the five pool legs
CAP_LEGS = tuple(s for s, _d in HP.LEGS)
SUB_G, SUB_GS = "t619g", "t619gs"                 # farm sub-directories of the adaptive and static gate documents
KIND_G = "gate"
GATE_PROVEN = tuple(S1.PAIRS)                     # the seven pairs with a farm-proven history path and an S1d / S1e control document
GATE_EXT = ("EURUSD", "NZDUSD")                   # tapes on the farm (manifest labels), no parity proof yet: their controls are rows of the plan
GATE_LEVERS = ("noop", "off", "eqvol")
ERAS = tuple(S1.ERAS)
FLEET_CAP = {"early": S1.EARLY_FLEET, "mid": S1.MID_FLEET}
START_S = 45.0                                    # the farm scheduler starts one history job per 45 s (t614_farm_worker.RAMP_S)
FARM_GB, RESERVE_GB, SLOT_CAP = 188.0, 20.0, 10   # the memory arithmetic of the farm (188 GB, 20 GB for the system) and remote_max_workers of the pool drivers
BLOCK_SHARE = 0.5                                 # the few blocks that carry the effect: the fewest whose absolute effects add to this share of the total
MINI_MIN_DIFF = 0.01                              # an ARM must differ from its parent in at least this share of cycle positions; a RERUN must stay within it
MATERIAL = 5.0                                    # leg_or_law: a leg effect from 5 percent of the parent's value is material (as T-479)
MATERIAL_GATE = 0.05                              # leg_or_law on the gate: a pair effect from 0.05 points of the yearly ratio, summed over the eras

#: the three words of t354_short_ladder.word, taken from the function itself so that no Cyrillic literal is typed here
WON, TIED, LOST = S354.word(2.0, 1.0), S354.word(1.0, 1.0), S354.word(1.0, 2.0)
WON_EN, TIED_EN, LOST_EN = "won", "tied", "lost"
WORD_EN = {WON: WON_EN, TIED: TIED_EN, LOST: LOST_EN}

# ============================================================================== the predictions, WRITTEN BEFORE ANY T-619 JOB (this block is printed verbatim in every report)

PRED_STAMP = "19:47 25.10.2026"
PRED = (
    (70, 0.55, "MINI cap05 (M1 the arm, M2 the parent re-run): both cards finish; the arm card's input_fp equals the fingerprint of the parent config with both max_lot_base fields at 0.5 x the parent's (4 decimals); the arm differs from its "
               "parent pool card in at least 1 percent of cycle positions; both cards carry core 41c36b9f; the parent re-run on the current core differs from the pool card (core 009cb538) in at most 1 percent of cycle positions."),
    (71, 0.75, "MINI gate_eras (G1 gate off, G2 eqvol, one pair, early era, adaptive route): both farm documents finish; each document's config_patch equals the asked patch; each differs from the farm noop control in at least one cycle; "
               "G1 differs from G2 in at least one cycle; the farm core equals the local core and both are 41c36b9f."),
    (72, 0.75, "cap05 income: in at least 8 of the 10 CHAMP cells (5 legs x forward / back) the NAV income of the ARM on the judged half is below its parent's."),
    (73, 0.60, "cap05 verdict count on the PRIMARY reading (piggy income per capital, T-449 band): the ARM LOSES in 5 to 8 of the 10 CHAMP cells."),
    (74, 0.50, "cap05 flips: at most 3 of the 10 CHAMP cells have another word than the corresponding cell of the OLD T-479 table (control = champion card; the cell judged on half A against the old half-A word, half B against half B)."),
    (75, 0.40, "cap05 half dependence: on AUDCAD, EURCHF and NZDUSD (old: lost on half A, won on half B) the clean ARM LOSES when judged on A on all three AND does not lose (won or tied) when judged on B on at least two of the three."),
    (76, 0.60, "cap05 random control: for at least 7 of the 10 leg-half cells the median change of income per capital over the RAND parents has the same sign as the CHAMP cell of that leg and half."),
    (77, 0.70, "gate_eras off: the median over the 14 pair-era cells of |closed profit of the arm - closed profit of the control| / |closed profit of the control| is below 3 percent."),
    (78, 0.70, "gate_eras off: the arm WINS (t594_age_report.tie_verdict on the yearly ratio) in at most 5 of the 14 cells."),
    (79, 0.60, "gate_eras eqvol: the arm LOSES or TIES in at least 8 of the 12 cells (6 pairs x 2 eras; USDJPY has no calibration row)."),
)
#: per leg: P(the cap ARM LOSES the PRIMARY reading in the CHAMP cell judged on half A, judged on half B)
PRED_DIGEST = "46f4d935764e34537e7f33343d617a53"     # md5 of the text below, frozen when the first T-619 job started (a prediction is not edited after its run)
PER_LEG_CAP = {"AUDCAD": (0.80, 0.35), "EURCHF": (0.80, 0.40), "EURGBP": (0.45, 0.50), "GBPCHF": (0.70, 0.65), "NZDUSD": (0.80, 0.40)}
#: per pair: P(the gate ARM does NOT win in both eras) for off and for eqvol
PER_LEG_GATE = {"AUDCAD": (0.85, 0.85), "EURCAD": (0.90, 0.90), "GBPCAD": (0.90, 0.90), "GBPCHF": (0.85, 0.85), "NZDCHF": (0.75, 0.75), "USDCAD": (0.90, 0.90), "USDJPY": (0.90, None)}
P72_MIN = 8
P73_LO, P73_HI = 5, 8
P74_MAX = 3
P75_A, P75_B = 3, 2
P76_MIN = 7
P77_MAX = 0.03
P78_MAX = 5
P79_MIN = 8
P71_SYMS = ("NZDCHF",)
DECISIONS = (
    "cap05, the LOST count on the PRIMARY reading over the 10 CHAMP cells (the SECOND reading may not contradict it by more than 2 cells):",
    "    6 or more lost  -> T-479.1 STANDS on the clean pair: write the correction 'confirmed per leg' (the old numbers and the clean ones side by side) and do NOT spend 20 runs on the band x0.75 / x0.25;",
    "    4 or fewer lost -> T-479.1 is WITHDRAWN for the legs where the arm did not lose (a correction per leg), the lot-cap family REOPENS and the band x0.75 / x0.25 (20 runs) and the static twin of the winning legs are the next jobs;",
    "    exactly 5 lost, or prediction (75) holds -> the verdict is a property of the WINDOW (the halves disagree), not of the champion: " + BORDER + " (one tape, five legs), the family is neither closed nor opened;",
    "    the RAND control (76) with fewer than 7 agreeing cells -> the CHAMP cells are references and the RAND median is the reading of the leg; where the pre-check forbids ranking the RAND median is the reading anyway.",
    "gate_eras, the WON count of the arm 'off' on the old floor-first rule (t426_gate_run.outcome) over the 14 cells:",
    "    8 or more won   -> the sentence 'any gate setting loses' of T-426.3 is WITHDRAWN for these pairs; next the static twin (stage 2, 26 jobs) and the 10 legs without a history tape (cap05's selection machinery on the gate arms, 20 runs on OUR tape);",
    "    3 or fewer won  -> T-426.3 is CONFIRMED on the epochs for the pairs that have a history tape; the other legs stay a limit: " + BORDER + " (no history tape), to be cured only by shipping the tapes (GBPNZD first);",
    "    4 to 7 won      -> SPLIT: read per pair with leg_or_law; no family verdict either way.",
    "the census guess for the family T-495 was 'at most a quarter of the verdicts flip'; for T-479 cap x0.5 I say 'at most 3 of 10 cells' (74, p 0.50) and for the gate family 'the epochs show no systematic gain and no systematic loss: ties dominate' (77, 78, 79).",
)


def say(msg):
    print(msg)
    sys.stdout.flush()


ge, le, _f = S1.ge, S1.le, S1._f
canon = W.canon


def rel(path: str) -> str:
    """The path relative to the repository (the path itself when it lies on another drive)."""
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:
        return path


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def prediction_lines() -> list:
    """The written predictions, verbatim, with their probabilities, the per-leg tables and the decision rules."""
    L = ["PREDICTIONS (70)-(79), written %s by date BEFORE any T-619 job ran (the plans, the pre-check and the selection rules were fixed first); the probabilities are beliefs, not computations:" % PRED_STAMP]
    for i, p, txt in PRED:
        L.append("  (%d) p=%.2f  %s" % (i, p, txt))
    L.append("PER LEG, cap05 (P that the ARM LOSES the PRIMARY reading in the CHAMP cell judged on half A | on half B): " + "; ".join("%s %.2f | %.2f" % (s, a, b) for s, (a, b) in PER_LEG_CAP.items()))
    L.append("PER PAIR, gate_eras (P that the ARM does NOT win in both eras, off | eqvol): " + "; ".join("%s %.2f | %s" % (s, a, ("%.2f" % b) if b is not None else "-") for s, (a, b) in PER_LEG_GATE.items()))
    L.append("DECISION RULES (written with the predictions):")
    L += ["  " + d for d in DECISIONS]
    return L


# ============================================================================== blocks of a window (half-years of the close date), pure

def block_label(iso: str) -> str:
    """'2022H2' for a close time '2022-09-03T10:00:00...': the calendar half-year of the date."""
    y, m = int(iso[0:4]), int(iso[5:7])
    return "%dH%d" % (y, 1 if m <= 6 else 2)


def closed_pairs(cycles) -> list:
    """[(close time to the second, profit)] of the closed cycles of a card payload or a document (cycles_raw)."""
    out = []
    for c in cycles or []:
        t = str(c.get("close_time") or "")[:19]
        if t and c.get("closed", True) and c.get("profit") is not None:
            out.append((t, float(c["profit"])))
    return out


def block_deltas(arm: list, par: list, lo: str = None, hi: str = None) -> dict:
    """{half-year: closed profit of the arm - closed profit of the parent} over the cycles closed in [lo, hi) (ISO strings, either may be None)."""
    out = {}
    for sign, rows in ((1.0, arm), (-1.0, par)):
        for t, p in rows:
            if (lo is not None and t < lo) or (hi is not None and t >= hi):
                continue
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
        if sgn * acc >= share * abs(total) - S1.EPS:
            break
    return n, acc, total


def first_block_share(deltas: dict, first: str):
    """The share of the total effect carried by the tape-start half-year `first` (None when the total is zero)."""
    total = sum(deltas.values())
    return None if total == 0 else deltas.get(first, 0.0) / total


# ============================================================================== the two readings of a card (halves)

def floor_halves(card: dict, side: str):
    """The NAV halves of t274_side_doctor.halves_of (income, floor, trades, income per floor) with the income split into closed profit (cycles closed in the half, by close time) and end mark; None when the card has no hourly curve."""
    h = SD.halves_of(card, side)
    if not h:
        return None
    pay = card.get("payload") or card
    mid = h["mid"]
    out = {"mid": mid}
    for half in ("a", "b"):
        closed = 0.0
        for c in pay.get("cycles") or []:
            t = str(c.get("close_time") or "")[:19]
            if not t:
                continue
            if (t < mid) if half == "a" else (t >= mid):
                closed += float(c.get("profit") or 0.0)
        x = h[half]
        out[half] = {"income": x["income"], "closed": closed, "mark": x["income"] - closed, "floor": x["floor"], "trades": x["trades"], "ipf": x["ipf"]}
    return out


def piggy_halves(card: dict, machine=None):
    """The piggy-bank halves of a card (t354_short_ladder.half_row): income, closed profit, end mark, capital (the least deposit the withdrawal machine lives through the half with), income per capital, trades.  None without hours."""
    leg = S354.leg_of(card)
    ep = [h[0] for h in leg["hours"]]
    if not ep:
        return None
    mid = ep[0] + (ep[-1] - ep[0]) // 2
    out = {"mid_epoch": mid}
    for half, (lo, hi) in (("a", (None, mid)), ("b", (mid, None))):
        r = S354.half_row(leg, lo, hi, machine)
        closed = sum(p for _t, p in S354.cut(leg, lo, hi)["cycles"])
        out[half] = {"income": r["income"], "closed": closed, "mark": r["income"] - closed, "capital": r["capital"], "ipc": r["ipc"], "trades": r["trades"]}
    return out


def word_of(arm: float, par: float) -> str:
    """won / tied / lost of an arm value against its parent's at the T-449 noise floor (t354_short_ladder.word), in English."""
    return WORD_EN[S354.word(arm, par)]


def half_of_dir(direction: str) -> str:
    """The judged half of a direction: forward = select on A, judge B; back = select on B, judge A."""
    return "b" if direction == "fwd" else "a"


def liq_of(card: dict):
    """The card's own end-of-run liquidation (metrics): closed profit, the floating of the open baskets WITH their swap, and net_profit_liquidation = closed + open; None when the card has no such metrics."""
    m = (card.get("payload") or card).get("metrics") or {}
    if m.get("net_profit_liquidation") is None or m.get("net_profit") is None:
        return None
    return {"closed": float(m["net_profit"]), "open": float(m.get("open_cycle_floating") or 0.0), "liq": float(m["net_profit_liquidation"])}


def make_cells(sym: str, side: str, tier: str, dirs: list, parent: str, par_card: dict, arm_card: dict, machine=None, extra: dict = None) -> list:
    """The cells of a clean pair: the arm card against its parent card on the half each direction judges, both readings, the income as a difference in two parts, floor and trades, the closed-profit effect by half-year block.
    The two cards are read ONCE for all directions.  A cell whose cards do not share the cut or the tape is marked invalid with the reason."""
    pf, af = floor_halves(par_card, side), floor_halves(arm_card, side)
    pp, ap = piggy_halves(par_card, machine), piggy_halves(arm_card, machine)
    pl, al = liq_of(par_card), liq_of(arm_card)
    ppay, apay = par_card.get("payload") or par_card, arm_card.get("payload") or arm_card
    out = []
    for direction in dirs:
        j = half_of_dir(direction)
        cell = {"sym": sym, "side": side, "tier": tier, "dir": direction, "judged": j, "parent": parent, "valid": True, "why": ""}
        if not (pf and af and pp and ap):
            cell.update(valid=False, why="a card has no hourly curve")
        elif pf["mid"] != af["mid"] or pp["mid_epoch"] != ap["mid_epoch"] or ppay.get("tick_count") != apay.get("tick_count"):
            cell.update(valid=False, why="the cut or the tape of the two cards differ (mid %s / %s, ticks %s / %s)" % (pf["mid"], af["mid"], ppay.get("tick_count"), apay.get("tick_count")))
        else:
            mid = pf["mid"]
            lo, hi = (None, mid) if j == "a" else (mid, None)
            cell.update({
                "mid": mid, "p_ipc": pp[j]["ipc"], "a_ipc": ap[j]["ipc"], "p_cap": pp[j]["capital"], "a_cap": ap[j]["capital"], "p_pinc": pp[j]["income"], "a_pinc": ap[j]["income"],
                "word": word_of(ap[j]["ipc"], pp[j]["ipc"]),
                "p_ipf": pf[j]["ipf"], "a_ipf": af[j]["ipf"], "word_ipf": word_of(af[j]["ipf"], pf[j]["ipf"]),
                "p_income": pf[j]["income"], "a_income": af[j]["income"], "d_closed": af[j]["closed"] - pf[j]["closed"], "d_mark": af[j]["mark"] - pf[j]["mark"],
                "p_floor": pf[j]["floor"], "a_floor": af[j]["floor"], "p_trades": pf[j]["trades"], "a_trades": af[j]["trades"],
                "p_run": pf["a"]["income"] + pf["b"]["income"], "a_run": af["a"]["income"] + af["b"]["income"], "p_liq": None if pl is None else pl["liq"], "a_liq": None if al is None else al["liq"],
                "p_open": None if pl is None else pl["open"], "a_open": None if al is None else al["open"],
                "blocks": block_deltas(closed_pairs(apay.get("cycles")), closed_pairs(ppay.get("cycles")), lo, hi)})
        cell.update(extra or {})
        out.append(cell)
    return out


def d_ipc(cell: dict) -> float:
    """The change of income per capital (arm - parent) of a cell."""
    return cell["a_ipc"] - cell["p_ipc"]


def rel_effect(cell: dict):
    """The change of income per capital in percent of the parent's |value| (the leg effect of t479_lot_cap.report); None when the parent's is zero."""
    return None if not cell["p_ipc"] else 100.0 * (cell["a_ipc"] - cell["p_ipc"]) / abs(cell["p_ipc"])


# ============================================================================== the pool of cap05: rows, selection (with the pre-check), arms

def card_file(catalog: str, key: str):
    """The path of a card file of a catalog directory (plain or gzip), or None."""
    for ext in (".json", ".json.gz"):
        p = os.path.join(catalog, key + ext)
        if os.path.exists(p):
            return p
    return None


def arm_catalog_of(pool_catalog: str) -> str:
    """run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30 -> run_catalog/T619_CAP05_SELL_AUDCAD_PAD0p30: a NEW catalog, never the pool's own (a re-run under the same dir would be answered 'match' and compute nothing)."""
    base = os.path.basename(pool_catalog.rstrip("/\\"))
    if not base.startswith("T274_POOL_"):
        raise ValueError("%r is not a pool catalog" % pool_catalog)
    return os.path.join(os.path.dirname(pool_catalog), "T619_CAP05_" + base[len("T274_POOL_"):])


def arm_key(parent: str, prefix: str = "c05") -> str:
    """'pool_7c62bd32' -> 'c05_7c62bd32' (the arm) or 'rr_7c62bd32' (the parent re-run): the hex of the pool card in the name."""
    return "%s_%s" % (prefix, parent.split("_", 1)[1])


def summarize_card(card: dict, sym: str, side: str, name: str, judge) -> dict:
    """The row of one pool card: both NAV halves (closed / mark / income / floor / trades / income per floor), the passport verdict of `judge(card, sym, name)`, the run's seconds and memory, the core, the cap fields; None without a curve."""
    h = floor_halves(card, side)
    if not h:
        return None
    pay = card.get("payload") or {}
    cfg = card.get("config") or {}
    return {"name": name, "a": h["a"], "b": h["b"], "mid": h["mid"], "pass": bool(judge(card, sym, name)), "sec": pay.get("total_seconds"), "mem": pay.get("peak_memory_mb"),
            "core": str((pay.get("provenance") or {}).get("core_sha256") or "")[:8], "cap": [cfg.get(f) for f in CAP_FIELDS]}


def pool_signature(catalog: str, files: list, code_fp: str) -> str:
    body = [(os.path.basename(p), os.path.getsize(p)) for p in files]
    return hashlib.md5(json.dumps([SCHEMA, code_fp, body], sort_keys=True).encode("utf-8")).hexdigest()


def code_fp() -> str:
    """md5 of the source of the row builder: a cached row is only as good as the code that wrote it."""
    import inspect
    try:
        src = inspect.getsource(summarize_card) + inspect.getsource(floor_halves)
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5(src.encode("utf-8")).hexdigest()[:12]


def read_pool_rows(catalog: str, sym: str, side: str, cache_path: str, read_card, judge, log=say) -> list:
    """The rows of a pool catalog, sorted by card name, from the cache while the file list, the sizes and the row builder are unchanged, else computed (3 minutes for five legs) and kept."""
    files = sorted(set(glob.glob(os.path.join(catalog, "pool_*.json")) + glob.glob(os.path.join(catalog, "pool_*.json.gz"))))
    if not files:
        raise SystemExit("[T-619] no pool cards in %s" % catalog)
    sig = pool_signature(catalog, files, code_fp())
    try:
        with io.open(cache_path, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("sig") == sig:
            return old["rows"]
    except (OSError, ValueError, KeyError):
        pass
    rows = []
    for p in files:
        name = os.path.basename(p).split(".")[0]
        r = summarize_card(read_card(p), sym, side, name, judge)
        if r is not None:
            rows.append(r)
    rows.sort(key=lambda r: r["name"])
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    tmp = cache_path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"sig": sig, "rows": rows}, f, separators=(",", ":"))
    os.replace(tmp, cache_path)
    log("[T-619] pool %s: %d cards read, %d rows kept (%s)" % (sym, len(files), len(rows), rel(cache_path)))
    return rows


def signal_summary(sig: dict) -> dict:
    """The fields of a rank_signal.signal result the plan keeps."""
    return {k: sig.get(k) for k in ("n", "rho", "spread", "drift", "ratio", "verdict", "allowed")}


def select_leg(sym: str, rows: list, champ_name: str, k: int = RAND_K, seed: int = RAND_SEED) -> dict:
    """The selection of one leg: the rival set (the pool without the registry champion), the passport gate when at least GATE_MIN rivals pass it, the pre-check on the set the choice is made FROM, champion_A of each direction (the best income per floor
    on the selection half; the first of equal values in card-name order), and k RAND parents drawn at random from the rivals the picks did not take.  Deterministic."""
    rows = sorted(rows, key=lambda r: r["name"])
    rivals = [r for r in rows if r["name"] != champ_name]
    if not rivals:
        raise ValueError("%s: the pool has no rival of the champion %s" % (sym, champ_name))
    gated = [r for r in rivals if r["pass"]]
    gate_on = len(gated) >= GATE_MIN
    use = gated if gate_on else rivals
    sig = RS.signal([r["a"]["ipf"] for r in use], [r["b"]["ipf"] for r in use], sym)
    sig_all = RS.signal([r["a"]["ipf"] for r in rows], [r["b"]["ipf"] for r in rows], sym + " (whole pool)")
    picks = {}
    for tag, src in (("champ_fwd", "a"), ("champ_back", "b")):
        picks[tag] = max(use, key=lambda r: r[src]["ipf"])["name"]
    taken = set(picks.values())
    cand = sorted(r["name"] for r in use if r["name"] not in taken)
    rng = random.Random("%d|%s" % (seed, sym))
    rand = sorted(rng.sample(cand, min(k, len(cand))))
    champ = next((r for r in rows if r["name"] == champ_name), None)
    by = dict((r["name"], r) for r in rows)
    return {"sym": sym, "champion": champ_name, "champion_ipf": {"a": champ["a"]["ipf"], "b": champ["b"]["ipf"]} if champ else None, "n_pool": len(rows), "n_rivals": len(rivals), "n_gated": len(gated), "gate_on": gate_on,
            "n_use": len(use), "precheck": signal_summary(sig), "precheck_all": signal_summary(sig_all), "picks": picks, "rand": rand,
            "pick_src": dict((t, by[n]["a" if t == "champ_fwd" else "b"]["ipf"]) for t, n in picks.items()), "pick_dst": dict((t, by[n]["b" if t == "champ_fwd" else "a"]["ipf"]) for t, n in picks.items())}


def cap_patch(cfg: dict, k: float = CAP_K) -> dict:
    """{field: new value} of the cap arm over a config: t479_lot_cap.arm_cfg (a side whose cap is 0 or missing is left alone), only the fields that changed."""
    arm = T479.arm_cfg(cfg, k)
    return dict((f, arm[f]) for f in arm if arm[f] != cfg.get(f))


_BITE = {}


def bite_of(cfg0: dict, cfg1: dict) -> dict:
    """How strongly the arm CAN differ from its parent: t616_dropfix.strength over the adaptive factor envelope -> {share of the tested factors where a ladder differs, shallowest differing knee}."""
    key = json.dumps([cfg0, cfg1], sort_keys=True, default=str)
    st = _BITE.get(key)
    if st is None:
        st = _BITE[key] = D.strength(cfg0, cfg1)
    return {"share": (st["differ"] / float(st["tested"])) if st["tested"] else 0.0, "knee": st["knee"]}


def cap_rows(sel: dict, side: str, pool_catalog: str, cfg_of, rows_by_name: dict) -> list:
    """The plan rows of one leg: stage 1 the CHAMP arms, stage 2 the RAND arms, stage 3 the parent re-runs of the CHAMP parents.  cfg_of(parent) = the stamped config of the parent's pool card."""
    plan = {}
    for tag, direction in (("champ_fwd", "fwd"), ("champ_back", "back")):
        plan.setdefault(sel["picks"][tag], {"tier": "champ", "dirs": []})["dirs"].append(direction)
    for p in sel["rand"]:
        plan[p] = {"tier": "rand", "dirs": ["fwd", "back"]}
    out, rer = [], []
    cat = rel(arm_catalog_of(pool_catalog))
    for parent in sorted(plan, key=lambda p: (plan[p]["tier"] != "champ", p)):
        cfg = cfg_of(parent)
        patch = cap_patch(cfg)
        info = rows_by_name.get(parent) or {}
        bite = bite_of(cfg, dict(cfg, **patch))
        base = {"plan": "cap05", "kind": "cap05", "era": "ours", "sym": sel["sym"], "side": side, "parent": parent, "catalog": cat, "pool_catalog": rel(pool_catalog), "est_s": info.get("sec"), "est_mb": info.get("mem")}
        out.append(dict(base, tier=plan[parent]["tier"], dirs=plan[parent]["dirs"], arm=arm_key(parent), patch=patch, parent_values=dict((f, cfg.get(f)) for f in patch),
                        stage=1 if plan[parent]["tier"] == "champ" else 2, bite=bite["share"], knee=bite["knee"]))
        if plan[parent]["tier"] == "champ":
            rer.append(dict(base, tier="rerun", dirs=[], arm=arm_key(parent, "rr"), patch={}, parent_values={}, stage=3, bite=0.0, knee=None))
    return out + rer


def build_cap_plan(env, legs=CAP_LEGS) -> dict:
    """The plan cap05: the header (window, flags, dose, seed), the selection record of every leg (with the pre-check) and the rows."""
    plan = {"schema": SCHEMA, "name": "cap05", "built": time.strftime("%d.%m.%Y %H:%M"), "window": [DATE_FROM, DATE_TO], "k": CAP_K, "seed": RAND_SEED, "rand_k": RAND_K, "flags": list(env.flags()),
            "core_expected": EXPECT_CORE, "pool_core": POOL_CORE, "legs": {}, "rows": []}
    for sym in legs:
        side = SIDE_OF[sym]
        rows = env.pool_rows(sym, side)
        sel = select_leg(sym, rows, env.champion_key(sym))
        plan["legs"][sym] = dict(sel, side=side)
        by = dict((r["name"], r) for r in rows)
        plan["rows"] += cap_rows(sel, side, env.pool_catalog(sym), lambda p, s=sym, sd=side: env.parent_config(s, sd, p), by)
    return plan


def plan_counts(plan: dict) -> str:
    c = {}
    for r in plan["rows"]:
        c[(r["stage"], r["tier"])] = c.get((r["stage"], r["tier"]), 0) + 1
    return ", ".join("stage %d %s %d" % (s, t, n) for (s, t), n in sorted(c.items())) + " = %d jobs" % len(plan["rows"])


# ============================================================================== the lint of cap05 (no ssh, no engine)

def lint_cap(plan: dict, env) -> dict:
    """{problems, notes, n}: the header (window, dose, flags), every row against its parent card (the config the parent ran, the patch that is exactly 0.5 x on the cap fields and nothing else, validate(), the book pad, the window and flags of the parent),
    the selection recomputed from the pool rows (a champion_A that is not the plan's is a problem: the rows were built for another pool), the catalogs, the keys, the counts."""
    problems, notes = [], []
    if plan.get("schema") != SCHEMA or plan.get("name") != "cap05":
        problems.append("not a cap05 plan (schema %s, name %s)" % (plan.get("schema"), plan.get("name")))
        return {"problems": problems, "notes": notes, "n": 0}
    if plan.get("window") != [DATE_FROM, DATE_TO]:
        problems.append("the plan window %s is not the pool's %s" % (plan.get("window"), [DATE_FROM, DATE_TO]))
    if plan.get("k") != CAP_K:
        problems.append("the plan dose %s is not %s" % (plan.get("k"), CAP_K))
    flags = list(env.flags())
    if plan.get("flags") != flags:
        problems.append("the plan flags differ from t215_realmoney.flags_for('realmoney', %s) of today" % DEPOSIT)
    rows = plan.get("rows") or []
    seen = set()
    for r in rows:
        miss = [k for k in ("sym", "side", "tier", "parent", "arm", "patch", "catalog", "pool_catalog", "stage", "dirs") if k not in r]
        if miss:
            problems.append("row %s lacks %s" % (r.get("arm"), ",".join(miss)))
            continue
        tag = "%s %s" % (r["sym"], r["arm"])
        if r["sym"] not in SIDE_OF or r["side"] != SIDE_OF[r["sym"]]:
            problems.append("%s: leg or side outside the pool legs" % tag)
            continue
        if r["tier"] not in ("champ", "rand", "rerun") or r["stage"] not in (1, 2, 3) or (r["tier"] == "rerun") != (r["stage"] == 3):
            problems.append("%s: tier %s / stage %s outside the design" % (tag, r["tier"], r["stage"]))
        key = (r["catalog"], r["arm"])
        if key in seen:
            problems.append("%s: duplicate card key in %s" % (tag, r["catalog"]))
        seen.add(key)
        want_cat = rel(arm_catalog_of(env.pool_catalog(r["sym"])))
        if r["catalog"] != want_cat or r["pool_catalog"] != rel(env.pool_catalog(r["sym"])) or r["catalog"] == r["pool_catalog"]:
            problems.append("%s: the catalog %s is not the arm catalog %s of this pool" % (tag, r["catalog"], want_cat))
        want_key = arm_key(r["parent"], "rr" if r["tier"] == "rerun" else "c05")
        if r["arm"] != want_key:
            problems.append("%s: the card key is not %s" % (tag, want_key))
        card = env.parent_card(r["sym"], r["side"], r["parent"])
        if card is None or not card.get("config"):
            problems.append("%s: the parent card %s is missing or carries no config" % (tag, r["parent"]))
            continue
        cfg = config_of(card)
        pay = card.get("payload") or {}
        if list(card.get("window") or []) != plan.get("window"):
            problems.append("%s: the parent ran on %s, not on the plan window" % (tag, card.get("window")))
        if list(card.get("worker_flags") or []) != flags:
            problems.append("%s: the parent's worker flags differ from the plan's" % tag)
        pad = pay.get("spread_pad_pips")
        if pad is not None and float(cfg.get("spread_pad_pips") or 0.0) != float(pad):
            problems.append("%s: the parent's config pad %s is not the payload's %s" % (tag, cfg.get("spread_pad_pips"), pad))
        core = str((pay.get("provenance") or {}).get("core_sha256") or "")[:8]
        if core != plan.get("pool_core"):
            notes.append("%s: the parent card is on core %s, not %s" % (tag, core or "?", plan.get("pool_core")))
        want = {} if r["tier"] == "rerun" else cap_patch(cfg, plan["k"])
        if r["patch"] != want:
            problems.append("%s: the patch %s is not the cap patch of the parent config %s" % (tag, json.dumps(r["patch"], sort_keys=True), json.dumps(want, sort_keys=True)))
        if r["tier"] != "rerun":
            if not want:
                problems.append("%s: the patch is empty, the arm is its parent" % tag)
            if set(r["patch"]) - set(CAP_FIELDS):
                problems.append("%s: the patch touches a field that is not a cap field: %s" % (tag, sorted(set(r["patch"]) - set(CAP_FIELDS))))
            if r.get("knee") is None:
                notes.append("%s: the lot ladder of the arm equals its parent's at every factor of the adaptive envelope (the arm cannot differ; the run is still part of the plan)" % tag)
        for p in env.problems(r["sym"], dict(cfg, **r["patch"])):
            problems.append("%s: validate(): %s" % (tag, str(p)[:160]))
        try:
            fp = env.fp(r["sym"], dict(cfg, **r["patch"]))
        except Exception as e:                                   # noqa: BLE001 - a lint reports
            fp = None
            problems.append("%s: the fingerprint of the job cannot be computed: %s" % (tag, str(e)[:100]))
        if fp is not None and not isinstance(fp, str):
            problems.append("%s: the fingerprint is not a string" % tag)
    legs = plan.get("legs") or {}
    for sym, rec in sorted(legs.items()):
        if sym not in SIDE_OF:
            problems.append("leg %s is outside the pool legs" % sym)
            continue
        sel = select_leg(sym, env.pool_rows(sym, SIDE_OF[sym]), env.champion_key(sym), plan.get("rand_k", RAND_K), plan.get("seed", RAND_SEED))
        if rec.get("champion") != sel["champion"] or rec.get("picks") != sel["picks"] or rec.get("rand") != sel["rand"]:
            problems.append("%s: the selection of today (champion_A %s, random %s) is not the plan's (%s, %s): the pool changed, rebuild the plan" % (sym, sel["picks"], sel["rand"], rec.get("picks"), rec.get("rand")))
        if sel["champion"] in list(sel["picks"].values()) + sel["rand"]:
            problems.append("%s: the registry champion is among the parents" % sym)
        got = sorted(r["parent"] for r in rows if r["sym"] == sym and r["tier"] != "rerun")
        if got != sorted(set(sel["picks"].values()) | set(sel["rand"])):
            problems.append("%s: the parents of the rows are not the selection's" % sym)
    miss_legs = [s for s in CAP_LEGS if s not in legs]
    if miss_legs:
        notes.append("legs not in the plan: %s" % ",".join(miss_legs))
    return {"problems": problems, "notes": notes, "n": len(rows)}


# ============================================================================== the pre-check report (--precheck)

def precheck_lines(sels: dict, stored: dict = None) -> list:
    """The pre-check of every leg on the definitions of today: the rival set, the gate, rho and drift/spread of the very set the choice is made from, and champion_A of both directions beside the names the stored T-274.8 report holds."""
    L = ["T-619 PRE-CHECK OF THE FIVE POOL LEGS (rank_signal.signal on the set the selection is made FROM; today's halves = the T-505 NAV definition of t274_side_doctor.halves_of)",
         "%-7s %5s %6s %6s %5s %7s %7s %-9s | %-30s | %s" % ("leg", "pool", "riv", "gated", "gate", "rho", "d/s", "ranking", "champion_A fwd (src -> dst)", "champion_A back (src -> dst)")]
    nallow = 0
    for sym in CAP_LEGS:
        s = sels.get(sym)
        if not s:
            continue
        pc = s["precheck"]
        nallow += 1 if pc.get("allowed") else 0
        L.append("%-7s %5d %6d %6d %5s %7s %7s %-9s | %-30s | %s" % (
            sym, s["n_pool"], s["n_rivals"], s["n_gated"], "yes" if s["gate_on"] else "no", _f(pc.get("rho"), "%+.3f"), _f(pc.get("ratio"), "%.2f"), "allowed" if pc.get("allowed") else "FORBIDDEN",
            "%s %.3f -> %.3f" % (s["picks"]["champ_fwd"], s["pick_src"]["champ_fwd"], s["pick_dst"]["champ_fwd"]), "%s %.3f -> %.3f" % (s["picks"]["champ_back"], s["pick_src"]["champ_back"], s["pick_dst"]["champ_back"])))
    L.append("ranking allowed on %d of %d legs" % (nallow, len([s for s in CAP_LEGS if s in sels])))
    if stored:
        diff = []
        for sym in CAP_LEGS:
            s = sels.get(sym)
            st = stored.get(sym)
            if not s or not st:
                continue
            for tag, key in (("champ_fwd", "forward"), ("champ_back", "back")):
                if (st.get(key) or {}).get("honest") != s["picks"][tag]:
                    diff.append("%s %s: today %s, stored in T274_honest_pool.json %s" % (sym, key, s["picks"][tag], (st.get(key) or {}).get("honest")))
        L.append("champion_A names of today against the stored T-274.8 report (it predates the T-505 NAV change): %s" % ("; ".join(diff) if diff else "all equal"))
    L.append("The registry champion is excluded from the rivals in every leg (it saw both halves); the recount of the census (T495_census_reader_recount.txt section 7) found that allowing it gives 6 of 10 instead of 7 of 10 for the T-274.8 gap.")
    L.append("Gate: applied where at least %d rivals pass the passport (lab-4y); a gate that uses the full window is structural, not a money ranking (named in t274_honest_pool.passport_of)." % GATE_MIN)
    return L


# ============================================================================== gate_eras: the arms, the plan and its lint

def gate_patch(lever: str, cfg: dict, cal_row):
    """The config patch of a gate lever: 'noop' = t514's no-op patch (the champion's own max_spread), 'off' / 'eqvol' = t426_gate_run.patch_for (the gate switched off by vol_stop_trade_timing 0, or the whole-pip equal-volume threshold of
    the calibration row).  None when the lever is impossible for this leg (eqvol without a calibration row)."""
    if lever == "noop":
        import t514_lever_tournament as K
        return K.patch_for("noop", cfg, None)
    if lever not in ("off", "eqvol"):
        raise ValueError("unknown gate lever %r" % (lever,))
    return G26.patch_for(lever, cal_row)


def control_ref(static: bool, own: bool) -> dict:
    """Where the control (the champion's noop on the same window and route) lives: the S1d / S1e farm documents for the proven pairs, a row of this plan for the others."""
    if own:
        return {"sub": SUB_GS if static else SUB_G, "arm": "noop"}
    return {"sub": "s1e" if static else "s1d", "arm": "noop"}


def gate_row(sym: str, era: str, lever: str, patch: dict, static: bool, stage: int, champion: str, control: dict) -> dict:
    return S1.row(sym, era, lever, patch, static, SUB_GS if static else SUB_G, KIND_G, lever=lever, route="static" if static else "adaptive", stage=stage, champion=champion, control=control)


#: stage, pairs, static route, the plan carries its own noop control rows
GATE_STAGES = ((1, GATE_PROVEN, False, False), (2, GATE_PROVEN, True, False), (3, GATE_EXT, False, True), (4, GATE_EXT, True, True))


def build_gate_plan(env) -> tuple:
    """(rows, notes): stage 1 the adaptive off / eqvol arms of the seven proven pairs against the existing S1d controls, stage 2 their static twins against the S1e controls, stages 3 and 4 the same for EURUSD and NZDUSD with noop
    control rows of their own.  An arm that is impossible (eqvol without a calibration row) or invalid is not emitted and is said."""
    cal = env.calibration()
    rows, notes = [], []
    for stage, pairs, static, own in GATE_STAGES:
        for sym in pairs:
            cfg = env.base_of(sym)
            ref = env.champion_ref(sym)
            champ = "%s/%s" % (ref[0], str(ref[1])[:8])
            for era in ERAS:
                if own:
                    rows.append(gate_row(sym, era, "noop", gate_patch("noop", cfg, None), static, stage, champ, None))
                for lever in ("off", "eqvol"):
                    patch = gate_patch(lever, cfg, cal.get(sym))
                    if not patch:
                        notes.append("%s %s %s: NOT EMITTED - no calibration row (T426_gate_calibrate.json)" % (sym, era, lever))
                        continue
                    if all(cfg.get(f) == v for f, v in patch.items()):
                        notes.append("%s %s %s: NOT EMITTED - the patch is the champion's own value" % (sym, era, lever))
                        continue
                    bad = env.problems(sym, dict(cfg, **patch))
                    if bad:
                        notes.append("%s %s %s: NOT EMITTED - invalid: %s" % (sym, era, lever, "; ".join(bad)[:160]))
                        continue
                    rows.append(gate_row(sym, era, lever, patch, static, stage, champ, control_ref(static, own)))
    return rows, notes


def lint_gate(rows: list, env) -> dict:
    """The lint of gate_eras with nothing sent anywhere: row shape, the patch of every lever against the calibration and the champion of today, validate(), the champion the rows were built around, one key per job, the tapes verified in the
    manifest of t614, the control documents (on disk, or noop rows of the plan), the resume state.  {'n', 'problems', 'warnings', 'to_run', 'keys', 'by', 'jobs'}."""
    bad, warn = [], []
    cal = env.calibration()
    bases, nows = {}, {}
    own_controls = set((r.get("sym"), r.get("era"), r.get("route")) for r in rows if r.get("lever") == "noop")
    for i, r in enumerate(rows):
        miss = [k for k in ("sym", "era", "arm", "config_patch", "sub", "kind", "lever", "route", "stage", "champion") if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        tag = "%s %s %s %s" % (r["sym"], r["era"], r["route"], r["lever"])
        if r["sym"] not in GATE_PROVEN + GATE_EXT or r["era"] not in ERAS or r["kind"] != KIND_G or r["lever"] not in GATE_LEVERS:
            bad.append("%s: pair, era, kind or lever outside the design" % tag)
            continue
        static = r["route"] == "static"
        if r["route"] not in ("adaptive", "static") or bool(r.get("static")) != static or r["sub"] != (SUB_GS if static else SUB_G) or r["arm"] != r["lever"]:
            bad.append("%s: route, static flag, sub or arm name disagree" % tag)
        if r.get("interleaved"):
            bad.append("%s: the history documents of the control are per_side, the row is interleaved" % tag)
        if r["sym"] not in bases:
            bases[r["sym"]] = env.base_of(r["sym"])
            cat_, rid_ = env.champion_ref(r["sym"])
            nows[r["sym"]] = "%s/%s" % (cat_, str(rid_)[:8])
        if r["champion"] != nows[r["sym"]]:
            bad.append("%s: the champion of today is %s, the plan was built around %s (rebuild the plan)" % (tag, nows[r["sym"]], r["champion"]))
        want = gate_patch(r["lever"], bases[r["sym"]], cal.get(r["sym"]))
        if r["config_patch"] != want:
            bad.append("%s: the patch %s is not the patch of the lever %s" % (tag, json.dumps(r["config_patch"], sort_keys=True), json.dumps(want, sort_keys=True)))
        elif r["lever"] != "noop" and all(bases[r["sym"]].get(f) == v for f, v in r["config_patch"].items()):
            bad.append("%s: the patch changes nothing in the champion's config" % tag)
        try:
            patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        except ValueError as e:
            bad.append("%s: %s" % (tag, e))
            continue
        for p in env.problems(r["sym"], dict(bases[r["sym"]], **patch)):
            bad.append("%s: validate(): %s" % (tag, str(p)[:160]))
        if r["lever"] != "noop":
            ctl = r.get("control") or {}
            if (ctl.get("arm") or "") != "noop" or not ctl.get("sub"):
                bad.append("%s: no control named" % tag)
            elif ctl["sub"] in (SUB_G, SUB_GS):
                if (r["sym"], r["era"], r["route"]) not in own_controls:
                    bad.append("%s: the control is a noop row of this plan, and the plan has none for the pair, era and route" % tag)
            else:
                d0, d1 = T14.era_window(r["era"])
                path = T14.farm_doc_path(ctl["sub"], r["sym"], "noop", d0, d1)
                if not env.exists(path):
                    bad.append("%s: the control document %s is missing" % (tag, rel(path)))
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
        by[(r.get("stage"), r.get("route"), r.get("era"), r.get("lever"))] = by.get((r.get("stage"), r.get("route"), r.get("era"), r.get("lever")), 0) + 1
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": to_run, "keys": keys, "by": by, "jobs": jobs}


def gate_counts(rows: list) -> str:
    c = {}
    for r in rows:
        c[(r["stage"], r["route"], r["lever"])] = c.get((r["stage"], r["route"], r["lever"]), 0) + 1
    return ", ".join("stage %d %s %s %d" % (s, rt, lv, n) for (s, rt, lv), n in sorted(c.items())) + " = %d jobs" % len(rows)


# ============================================================================== cost: jobs, worker-hours, wall hours, fleet by memory

def fleet_by_memory(price_mb: float, farm_gb: float = FARM_GB, cap: int = SLOT_CAP) -> int:
    """Workers that fit the farm: (memory - the system's reserve) / the price of one job, at most `cap`."""
    return W.fleet_size(farm_gb * 1024.0, price_mb, reserve_mb=RESERVE_GB * 1024.0, cap=cap)


def cap_cost(plan: dict, price_fn, farm_gb: float = FARM_GB) -> list:
    """Per stage: [{stage, jobs, worker_s, wall_s, fleet, longest_s, price_mb}].  A leg is dispatched on its own, the legs one after the other: the wall time of a leg is the larger of its longest job and its worker-seconds over its fleet."""
    out = []
    price_cache = {}
    for stage in (1, 2, 3):
        legs = {}
        for r in plan["rows"]:
            if r["stage"] == stage:
                legs.setdefault(r["sym"], []).append(r)
        if not legs:
            continue
        jobs = worker_s = wall = longest = 0
        fleets, prices = [], []
        for sym, rs in sorted(legs.items()):
            if sym not in price_cache:
                price_cache[sym] = float(price_fn(sym))
            price = price_cache[sym]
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


def gate_cost(rows: list, seconds_fn, farm_gb: float = FARM_GB) -> list:
    """Per (stage, era) group: jobs, worker-seconds (measured seconds of the control document of the pair and era, 150 s / 330 s when none), the fleet by memory capped at 10 early / 5 mid, and the wall time = the larger of the worker-seconds
    over the fleet and the start rate (one job per 45 s) plus the mean job."""
    out = []
    groups = {}
    for r in rows:
        groups.setdefault((r["stage"], r["era"]), []).append(r)
    for (stage, era), rs in sorted(groups.items(), key=lambda kv: (kv[0][0], ERAS.index(kv[0][1]))):
        d0, d1 = T14.era_window(era)
        secs = [float(seconds_fn(r["sym"], era, r["route"]) or (150.0 if era == "early" else 330.0)) for r in rs]
        price = T14.default_est_mb(d0, d1)
        fleet = max(1, min(FLEET_CAP[era], fleet_by_memory(price, farm_gb, cap=FLEET_CAP[era])))
        wall = max(sum(secs) / fleet, (len(rs) - 1) * START_S + sum(secs) / len(secs))
        out.append({"stage": stage, "era": era, "jobs": len(rs), "worker_s": sum(secs), "wall_s": wall, "fleet": fleet, "longest_s": max(secs), "price_mb": price})
    return out


def where_lines() -> list:
    """Which part runs where, and why."""
    return ["WHERE IT RUNS: every ENGINE job runs on the farm - the cap05 arms through the job server of farm_pool (a worker is priced at 12500 MB or the tick estimate, peaks 9 to 13 GB), the history documents through the t614 scheduler (early era peaks 10 to 13 GB,",
            "  mid era 22 to 28 GB, priced 14964 / 27369 MB). Nothing of the engine can run locally: the local rule is ONE engine job at a time under 10 GB (scripts/heavy_gate.py), and a mid-era job alone needs 22 GB; the farm streams are ONE AT A TIME (memory, 188 GB, is the ceiling).",
            "  LOCAL: the plans, the lint, the rank pre-check (about 3 minutes the first time for the 500 pool cards, then cached in logs/t619/clean_pairs), the dry runs and the scorer (the piggy capital of a card is found by bisection on the withdrawal machine, a minute or two per cell pair; the gate documents are read through the unit cache)."]


def cost_lines(cap: list, gate: list) -> list:
    """The cost tables: jobs, worker-hours, wall hours and the fleet by memory, per stage, with the totals."""
    L = ["COST (estimates from measured run seconds; the farm streams run ONE AT A TIME because memory is the ceiling; 188 GB less the 20 GB system reserve):"]
    if cap:
        L.append("  cap05 on OUR tape, dispatch_configs through the farm job server, one leg at a time, price = max(12500 MB, tick estimate) per worker:")
        L.append("    %-7s %5s %12s %10s %6s %10s %9s" % ("stage", "jobs", "worker-hours", "wall hours", "fleet", "longest s", "price MB"))
        for c in cap:
            L.append("    %-7d %5d %12.2f %10.2f %6d %10.0f %9.0f" % (c["stage"], c["jobs"], c["worker_s"] / 3600.0, c["wall_s"] / 3600.0, c["fleet"], c["longest_s"], c["price_mb"]))
        L.append("    total   %5d %12.2f %10.2f" % (sum(c["jobs"] for c in cap), sum(c["worker_s"] for c in cap) / 3600.0, sum(c["wall_s"] for c in cap) / 3600.0))
    if gate:
        L.append("  gate_eras on the HISTORY path (t614_farm_hist; one start per %.0f s; early fleet <= %d, mid fleet <= %d):" % (START_S, S1.EARLY_FLEET, S1.MID_FLEET))
        L.append("    %-7s %-5s %5s %12s %10s %6s %10s %9s" % ("stage", "era", "jobs", "worker-hours", "wall hours", "fleet", "longest s", "price MB"))
        for c in gate:
            L.append("    %-7d %-5s %5d %12.2f %10.2f %6d %10.0f %9.0f" % (c["stage"], c["era"], c["jobs"], c["worker_s"] / 3600.0, c["wall_s"] / 3600.0, c["fleet"], c["longest_s"], c["price_mb"]))
        L.append("    total   %-5s %5d %12.2f %10.2f" % ("", sum(c["jobs"] for c in gate), sum(c["worker_s"] for c in gate) / 3600.0, sum(c["wall_s"] for c in gate) / 3600.0))
    return L


# ============================================================================== the outside world (every touch of a file, the farm or an engine is a field of Env: the self-test replaces them)

def real_read_card(path: str) -> dict:
    from python_bridge.catalog import cardfile
    return cardfile.read_json(path)


def real_flags() -> list:
    import t215_realmoney as rm
    rm.set_profile("robo")
    return list(rm.flags_for("realmoney", DEPOSIT))


def real_fp(sym: str, cfg: dict, flags: list) -> str:
    """The input fingerprint a study card of this config on the pool window with these flags records (python_bridge.study.card_fingerprint)."""
    from python_bridge.study import card_fingerprint
    return card_fingerprint(sym, cfg, DATE_FROM, DATE_TO, flags)


def real_local_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def real_dispatch(sym: str, side: str, catalog: str, jobs: dict, log=say) -> tuple:
    """The dispatch of t274_honest_pool.run_pool for the ARMS: the same window, the same worker flags of the realmoney arm, the same book pad (inside the configs), the same slot price, the farm only (no local fallback), the retry of t509 for the
    quality-report race.  Cards go into the NEW catalog.  Returns (results, failures)."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K9
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")
    os.makedirs(catalog, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, DATE_FROM, DATE_TO)
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    return K9.dispatch_retry(lambda: dispatch_configs(CAP_STUDY, jobs, sym, DATE_FROM, DATE_TO, rm.flags_for("realmoney", DEPOSIT), catalog, mem_per_worker_mb=SD.slot_mb(sym), local_per_worker_gb=3.0, local_cap=0,
                                                      job_timeout=21600, allow_local_fallback=False, remote_max_workers=SLOT_CAP), log=log, between=warm)


def real_stamp(catalog: str, key: str, cfg: dict, sym: str) -> str:
    """Write the config a card was computed from into the card (t294_live_passport_run.stamp_config, as t274_honest_pool.run_pool does after a dispatch)."""
    import t294_live_passport_run as T294
    return T294.stamp_config(catalog, key, cfg, sym)


def real_base_of(sym: str) -> dict:
    import t514_lever_tournament as K
    return K.champion_card_config(sym)


def real_champion_ref(sym: str) -> tuple:
    import t485_reserve as R
    return R.champion_ref(sym)


def real_calibration() -> dict:
    """{symbol: calibration row} of docs/reports/T426_gate_calibrate.json (the thresholds of the equal-volume gate; calibrated WITHOUT money)."""
    with io.open(CAL_JSON, encoding="utf-8") as f:
        return dict((r["symbol"], r) for r in (json.load(f).get("rows") or []))


def real_text(path: str):
    try:
        with io.open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def real_old_gate():
    """The old T-426 table {symbol: {base, off, eqvol: {income, floor, ratio, trades}}} of the full OUR-tape window, or {}."""
    try:
        with io.open(OLD_GATE_JSON, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def real_stored_honest() -> dict:
    """{symbol: {forward: {...}, back: {...}}} of the stored T-274.8 report."""
    try:
        with io.open(os.path.join(ROOT, "docs", "reports", "T274_honest_pool.json"), encoding="utf-8") as f:
            return dict((r["symbol"], r) for r in json.load(f))
    except (OSError, ValueError):
        return {}


def real_doc_seconds(sub: str, sym: str, arm: str, era: str):
    """The run seconds of a farm document from its sidecar (the control of a pair and era), or None."""
    d0, d1 = T14.era_window(era)
    p = T14.farm_doc_path(sub, sym, arm, d0, d1) + ".meta.json"
    try:
        with io.open(p, encoding="utf-8") as f:
            return json.load(f).get("seconds")
    except (OSError, ValueError):
        return None


def real_meta(path: str):
    """The sidecar of a farm document, or None."""
    try:
        with io.open(path + ".meta.json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def real_run_gate_job(row: dict, out=say) -> int:
    """One history job through the farm path of t614 (ships the job, waits for it, collects the document)."""
    return T14.run_jobs(T14.plan_jobs([row]), 1, True, out=out)


def real_tree() -> str:
    return T14.tree_digest(T14.local_code_hashes())[:12]


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module reaches a file, the farm or an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.sleep = time.sleep
        self.clock = time.time
        self.read_card = real_read_card
        self.flags_fn = real_flags
        self.fp_fn = real_fp
        self.local_core = real_local_core
        self.dispatch = real_dispatch
        self.stamp = real_stamp
        self.check_code = None
        self.wait_for_memory = V.wait_for_memory
        self.problems = S1.cfg_problems
        self.machine = None
        self.exists = os.path.exists
        self.plan_jobs = T14.plan_jobs
        self.files_of = T14.job_files
        self.check_tapes = T14.check_tapes_on_farm
        self.manifest = T14.load_manifest
        self.written = T14.already_written
        self.base_of = real_base_of
        self.champion_ref = real_champion_ref
        self.calibration_fn = real_calibration
        self.read_text = real_text
        self.old_gate_fn = real_old_gate
        self.stored_fn = real_stored_honest
        self.doc_seconds = real_doc_seconds
        self.slot_fn = SD.slot_mb
        self.read_doc = S1.read_doc_or_none
        self.read_meta = real_meta
        self.farm_core = V.farm_core_of
        self.run_gate_job = real_run_gate_job
        self.tree_fn = real_tree
        self.unit_of = None                                # gate units: (path, sym, era) -> unit (defaults to the cached S1.load_unit)
        self.doc_cycles = None                             # gate documents: path -> [(close time, profit)] (defaults to the document's cycles_raw)
        self.__dict__.update(kw)

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def flags(self) -> list:
        return list(self.flags_fn())

    def fp(self, sym: str, cfg: dict) -> str:
        return self.fp_fn(sym, cfg, self.flags())

    def calibration(self) -> dict:
        return self.calibration_fn()

    def old_gate(self) -> dict:
        return self.old_gate_fn()

    def pool_catalog(self, sym: str) -> str:
        return HP.catalog_pool(sym, SIDE_OF[sym])

    def champion_key(self, sym: str) -> str:
        return HP.champion_key(sym)

    def pool_rows(self, sym: str, side: str) -> list:
        return read_pool_rows(self.pool_catalog(sym), sym, side, POOL_CACHE % (sym, side), self.read_card, HP.passport_of, self.out)

    def parent_card(self, sym: str, side: str, name: str):
        p = card_file(self.pool_catalog(sym), name)
        return self.read_card(p) if p else None

    def parent_config(self, sym: str, side: str, name: str) -> dict:
        c = self.parent_card(sym, side, name)
        if c is None or not c.get("config"):
            raise SystemExit("[T-619] the pool card %s of %s carries no config" % (name, sym))
        return config_of(c)

    def arm_card(self, catalog_rel: str, key: str):
        p = card_file(os.path.join(ROOT, catalog_rel), key)
        return self.read_card(p) if p else None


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


def fp_state_of(card: dict, expected: str) -> str:
    """'match' | 'mismatch' | 'unknown' (the card records no fingerprint): python_bridge.catalog.fingerprint.fp_state, restated so that no engine module is imported here."""
    got = (card or {}).get("input_fp")
    if not got:
        return "unknown"
    return "match" if got == expected else "mismatch"


def config_of(card: dict) -> dict:
    """The config a card was computed from, WITHOUT the symbol (t294 stamps the symbol into it; SupervisorConfig takes it as a keyword of its own and the input fingerprint leaves it out)."""
    cfg = dict((card or {}).get("config") or {})
    cfg.pop("symbol", None)
    return cfg


def core_of_card(card: dict) -> str:
    return str((((card or {}).get("payload") or {}).get("provenance") or {}).get("core_sha256") or "")[:8]


# ============================================================================== commands: plan, check-plan, cost, precheck, progress

def sels_of(env, legs=CAP_LEGS) -> dict:
    return dict((s, select_leg(s, env.pool_rows(s, SIDE_OF[s]), env.champion_key(s))) for s in legs)


def cmd_precheck(env, write: str = PRECHECK_REPORT) -> int:
    L = precheck_lines(sels_of(env), env.stored_fn())
    text = "\n".join(["T-619: THE PRE-CHECK OF THE CLEAN PAIR (cap05)",
                      "%s: written %s (by date) by `python -X utf8 scripts/t619_clean_pairs.py --precheck` from the pool cards run_catalog/T274_POOL_*_PAD0p30 (rows cached in logs/t619); script md5 %s; no engine, no farm." % (PROV, time.strftime("%d.%m.%Y %H:%M"), script_md5()),
                      ""] + L) + "\n"
    with io.open(write, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


def cmd_plan(env, name: str, write: str = None) -> int:
    if name == "cap05":
        plan = build_cap_plan(env)
        rep = lint_cap(plan, env)
        env.out("[T-619] cap05: %s" % plan_counts(plan))
        for sym in CAP_LEGS:
            rec = plan["legs"][sym]
            pc = rec["precheck"]
            env.out("  %-7s champion %s, rivals %d, gated %d (gate %s), pre-check rho %s ratio %s -> ranking %s; champion_A fwd %s back %s; random %s" % (
                sym, rec["champion"], rec["n_rivals"], rec["n_gated"], "on" if rec["gate_on"] else "off", _f(pc.get("rho"), "%+.3f"), _f(pc.get("ratio"), "%.2f"), "allowed" if pc.get("allowed") else "FORBIDDEN",
                rec["picks"]["champ_fwd"], rec["picks"]["champ_back"], ",".join(rec["rand"])))
        env.out("[T-619] lint: %d problems, %d notes" % (len(rep["problems"]), len(rep["notes"])))
        for p in rep["problems"]:
            env.out("  PROBLEM " + p)
        if write and not rep["problems"]:
            env.out("[T-619] plan written: %s" % rel(write_json(plan, write)))
        return 1 if rep["problems"] else 0
    if name == "gate_eras":
        rows, notes = build_gate_plan(env)
        env.out("[T-619] gate_eras: %s" % gate_counts(rows))
        for n in notes:
            env.out("  note " + n)
        rep = lint_gate(rows, env)
        env.out("[T-619] lint: %d problems, %d warnings, %d of %d jobs still to run" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"]))
        for p in rep["problems"][:30]:
            env.out("  PROBLEM " + p)
        if write and not rep["problems"]:
            env.out("[T-619] plan written: %s" % rel(write_json(rows, write)))
        return 1 if rep["problems"] else 0
    raise SystemExit("[T-619] unknown plan %r (%s)" % (name, " ".join(PLANS)))


def cmd_check_plan(env, path: str) -> int:
    obj = load_json(path)
    if isinstance(obj, dict):
        rep = lint_cap(obj, env)
        env.out("[T-619] cap05 plan %s (sha256 %s): %s" % (rel(path), S1.file_sha(path)[:12], plan_counts(obj) if not rep["problems"] or obj.get("rows") else "?"))
    else:
        rep = lint_gate(obj, env)
        env.out("[T-619] gate_eras plan %s (sha256 %s): %s" % (rel(path), S1.file_sha(path)[:12], gate_counts(obj)))
        env.out("[T-619] %d of %d jobs still to run" % (rep["to_run"], rep["n"]))
    for n in rep.get("notes", []):
        env.out("  note " + n)
    for w in rep.get("warnings", []):
        env.out("  warning " + w)
    for p in rep["problems"][:40]:
        env.out("  PROBLEM " + p)
    env.out("[T-619] lint: %d problems" % len(rep["problems"]))
    return 1 if rep["problems"] else 0


def cmd_cost(env, paths: list = None) -> int:
    paths = paths or [PLAN_PATH % n for n in PLANS]
    cap, gate = [], []
    for p in paths:
        if not os.path.exists(p):
            env.out("[T-619] cost: no plan file %s" % rel(p))
            continue
        obj = load_json(p)
        if isinstance(obj, dict):
            cap = cap_cost(obj, env.slot_fn)
        else:
            gate = gate_cost(obj, lambda sym, era, route, e=env: e.doc_seconds("s1e" if route == "static" else "s1d", sym, "noop", era))
    for ln in cost_lines(cap, gate) + where_lines():
        env.out(ln)
    return 0


def cmd_progress(env) -> int:
    p = PLAN_PATH % "cap05"
    if os.path.exists(p):
        plan = load_json(p)
        have = [r for r in plan["rows"] if env.arm_card(r["catalog"], r["arm"]) is not None]
        for sym in CAP_LEGS:
            mine = [r for r in plan["rows"] if r["sym"] == sym]
            env.out("[T-619] cap05 %s: %s" % (sym, ", ".join("%s %s" % (r["arm"], "present" if r in have else "missing") for r in mine)))
        env.out("[T-619] cap05 cards present %d of %d" % (len(have), len(plan["rows"])))
    p = PLAN_PATH % "gate_eras"
    if os.path.exists(p):
        rows = S1.load_plan(p)
        jobs = env.plan_jobs(rows)
        n = sum(1 for j in jobs if env.written(j))
        env.out("[T-619] gate_eras: %d of %d farm documents written (%s)" % (n, len(jobs), gate_counts(rows)))
    return 0


# ============================================================================== launching

def cap_jobs(env, rows: list) -> dict:
    """{card key: config} of the rows of one leg: the parent's own config (the one it ran, the pad inside) with the row's patch laid over it."""
    return dict((r["arm"], dict(env.parent_config(r["sym"], r["side"], r["parent"]), **r["patch"])) for r in rows)


def cap_todo(env, plan: dict, stage=None, legs=None) -> list:
    """[(sym, [rows without a card])] in leg order, for a stage and a subset of legs; without a stage the CHAMP and RAND arms (1 and 2), never the parent re-runs of stage 3 (the mini-run measured the drift of the current core: ask for them with --stage 3)."""
    out = []
    for sym in CAP_LEGS:
        if legs and sym not in legs:
            continue
        rs = [r for r in plan["rows"] if r["sym"] == sym and ((r["stage"] != 3) if stage is None else r["stage"] == stage) and env.arm_card(r["catalog"], r["arm"]) is None]
        if rs:
            out.append((sym, rs))
    return out


def run_cap_rows(env, sym: str, rows: list) -> tuple:
    """One dispatch of the given rows of ONE leg (resumable: a card that exists is skipped by the dispatch), then the config is written into every new card.  Returns (ok, failures)."""
    side = SIDE_OF[sym]
    catalog = os.path.join(ROOT, rows[0]["catalog"])
    jobs = cap_jobs(env, rows)
    res, fail = V.with_retry(lambda: env.dispatch(sym, side, catalog, jobs, env.out), sleep=env.sleep, out=env.out)
    fails = dict(fail or {})
    for r in rows:
        if env.arm_card(r["catalog"], r["arm"]) is None:
            fails.setdefault(r["arm"], "no card after the dispatch")
        elif r["arm"] not in fails:
            env.stamp(catalog, r["arm"], jobs[r["arm"]], sym)
    return (not fails), fails


def cap_gates(env) -> int:
    """0 when the local core is the one the arms are meant to run on and the farm code equals this tree (the dispatch would otherwise re-sync python_bridge on the farm); else 4."""
    core = env.local_core()
    if core != EXPECT_CORE:
        env.out("[T-619] REFUSED: the local core is %s, the arms are meant to run on %s" % (core, EXPECT_CORE))
        return 4
    rc = (env.check_code or T14.cmd_check_code)(env.get_farm())
    if rc != 0:
        env.out("[T-619] REFUSED: --check-code of t614_farm_hist exited %s (the farm code differs from this tree)" % rc)
        return 4
    return 0


def cmd_launch_cap(env, plan_path: str, stage=None, legs=None, dry: bool = False, wait_hours: float = 0.0) -> int:
    plan = load_json(plan_path)
    rep = lint_cap(plan, env)
    for p in rep["problems"]:
        env.out("[T-619] PROBLEM: " + p)
    if rep["problems"]:
        return 2
    todo = cap_todo(env, plan, stage, legs)
    env.out("[T-619] launch cap05 (plan sha256 %s): %d legs with missing cards: %s" % (S1.file_sha(plan_path)[:12], len(todo), "; ".join("%s %s" % (s, "+".join(r["arm"] for r in rs)) for s, rs in todo) or "none"))
    if dry or not todo:
        return 0
    rc = cap_gates(env)
    if rc:
        return rc
    failed = []
    for sym, rows in todo:
        ok, gb = env.wait_for_memory(env.get_farm(), MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
        if not ok:
            env.out("[T-619] REFUSED: MemAvailable %s GB is under the %.0f GB a start needs; leg %s not started (a second --launch resumes by key)" % (_f(gb, "%.1f"), MIN_AVAIL_GB, sym))
            return 3
        env.out("[T-619] leg %s starts (%s) with MemAvailable %.1f GB" % (sym, "+".join(r["arm"] for r in rows), gb))
        ok, fail = run_cap_rows(env, sym, rows)
        if not ok:
            env.out("[T-619] leg %s FAILED: %s" % (sym, "; ".join("%s: %s" % (k, str(v)[:160]) for k, v in sorted(fail.items()))))
            failed.append(sym)
    left = cap_todo(env, plan, stage, legs)
    env.out("[T-619] launch finished: legs still missing cards %s; failed legs %s" % (",".join(s for s, _r in left) or "none", ",".join(failed) or "none"))
    return 2 if failed else 0


def cmd_launch_gate(env, plan_path: str, stage=None, era=None, dry: bool = False, wait_hours: float = 0.0, launcher=None) -> int:
    """t613_stage1.launch with the lint of gate_eras: the memory gate first (70 GB MemAvailable), then the launcher, which refuses unless --check-code exits 0 and the lint is clean, sizes the fleet by memory and collects in chunks."""
    farm = env.get_farm()
    ok, gb = env.wait_for_memory(farm, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
    if not ok:
        env.out("[T-619] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs; try again later or pass --wait-hours" % (_f(gb, "%.1f"), MIN_AVAIL_GB))
        return 3
    env.out("[T-619] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, MIN_AVAIL_GB))
    return (launcher or S1.launch)(plan_path, stage, era, farm=farm, dry=dry, hooks={"lint": lambda rows: lint_gate(rows, env)})


def cmd_launch(env, path: str, stage=None, era=None, legs=None, dry: bool = False, wait_hours: float = 0.0) -> int:
    obj = load_json(path)
    if isinstance(obj, dict):
        return cmd_launch_cap(env, path, stage, legs, dry, wait_hours)
    return cmd_launch_gate(env, path, stage, era, dry, wait_hours)


# ============================================================================== the judged mini-run

def pick_mini(cap_plan: dict, gate_rows: list, old_gate: dict) -> list:
    """[(tag, row, why)]: M1 the stage-1 CHAMP arm of cap05 whose ladder differs from its parent's at the largest share of the adaptive factor envelope (ties: the shorter parent run, then the name), M2 the re-run of M1's parent on the current
    core (the positive control for the change of cores), G1 the early adaptive 'off' arm of the pair whose floor moved most under 'off' on OUR tape (T426_gate_run.json), G2 the early eqvol arm of the same pair (the next pair when it has none)."""
    champ = [r for r in cap_plan["rows"] if r["tier"] == "champ" and r["stage"] == 1]
    if not champ:
        raise SystemExit("[T-619] the cap05 plan has no stage-1 CHAMP row")
    m1 = max(champ, key=lambda r: (r["bite"], -float(r.get("est_s") or 1e9), r["sym"], r["arm"]))
    m2 = next((r for r in cap_plan["rows"] if r["tier"] == "rerun" and r["sym"] == m1["sym"] and r["parent"] == m1["parent"]), None)
    if m2 is None:
        raise SystemExit("[T-619] the cap05 plan has no re-run row for %s %s" % (m1["sym"], m1["parent"]))

    def moved(r):
        o = old_gate.get(r["sym"]) or {}
        b, f = (o.get("base") or {}).get("floor"), (o.get("off") or {}).get("floor")
        return (f / b) if (b and f) else 0.0
    offs = sorted([r for r in gate_rows if r["stage"] == 1 and r["lever"] == "off" and r["era"] == "early"], key=lambda r: (-moved(r), r["sym"]))
    if not offs:
        raise SystemExit("[T-619] the gate_eras plan has no stage-1 early off row")
    g1 = g2 = None
    for r in offs:
        e = next((x for x in gate_rows if x["stage"] == 1 and x["lever"] == "eqvol" and x["era"] == "early" and x["sym"] == r["sym"]), None)
        if e is not None:
            g1, g2 = r, e
            break
    if g1 is None:
        raise SystemExit("[T-619] no pair of the gate_eras plan has both an off and an eqvol early row")
    return [("M1", m1, "cap05 CHAMP arm (max_lot_base x0.5): the stage-1 parent whose ladder the cap changes at the largest share of the adaptive factors"),
            ("M2", m2, "the same parent re-run UNCHANGED on the current core (the pool card was computed on core %s)" % POOL_CORE),
            ("G1", g1, "gate OFF (vol_stop_trade_timing 0) on the early era of the pair whose floor moved most under 'off' on OUR tape"),
            ("G2", g2, "gate eqvol (the whole-pip equal-volume threshold) on the same pair and era")]


def cycle_stats(a: list, b: list) -> dict:
    """Cycles compared by position (canonical JSON): S1.cycle_diff plus the share of positions that differ."""
    d = S1.cycle_diff(a, b)
    d["share"] = d["n_differ"] / float(max(d["n_a"], d["n_b"], 1))
    return d


def judge_cap(tag: str, row: dict, card, parent_card: dict, parent_cfg: dict, fp_expected: str, core_local: str) -> dict:
    """The verdict of one cap05 mini job BY NUMBER: the card exists, its input fingerprint is the one of the planned config, the core is the predicted one and the local one, the same tape / pad / flags / window as the parent, the patched fields
    where the card holds a config, the cycles against the parent's (an ARM must differ in at least MINI_MIN_DIFF of the positions, a RERUN is expected to stay within it: drift is reported, not failed)."""
    j = {"tag": tag, "kind": "cap05", "sym": row["sym"], "era": "ours", "arm": row["arm"], "tier": row["tier"], "ok": False, "lines": [], "fail": []}
    if card is None:
        j["fail"].append("no card")
        return j
    pay, ppay = card.get("payload") or {}, parent_card.get("payload") or {}
    st = fp_state_of(card, fp_expected)
    j["lines"].append("    input fingerprint of the card against the planned config (parent + patch %s): %s" % (json.dumps(row["patch"], sort_keys=True), st))
    if st != "match":
        j["fail"].append("the input fingerprint is %s (the card was not computed from the planned config)" % st)
    core = core_of_card(card)
    j["core"] = core
    j["lines"].append("    core_sha256[:8] of the card %s, local %s, the predicted %s, the parent's pool card %s" % (core, core_local, EXPECT_CORE, core_of_card(parent_card) or "?"))
    if core != EXPECT_CORE or core_local != EXPECT_CORE:
        j["fail"].append("the card core %s / local core %s is not the predicted %s" % (core, core_local, EXPECT_CORE))
    same = [("tick_count", pay.get("tick_count"), ppay.get("tick_count")), ("tick_cache_sha256", pay.get("tick_cache_sha256"), ppay.get("tick_cache_sha256")),
            ("spread_pad_pips", pay.get("spread_pad_pips"), ppay.get("spread_pad_pips")), ("worker_flags", card.get("worker_flags"), parent_card.get("worker_flags")), ("window", card.get("window"), parent_card.get("window"))]
    for name, a, b in same:
        if a != b:
            j["fail"].append("%s differs from the parent's card: %s / %s" % (name, str(a)[:60], str(b)[:60]))
    j["lines"].append("    same tape, pad, flags and window as the parent: %s" % ("yes" if not [n for n, a, b in same if a != b] else "NO"))
    if card.get("config"):
        for f, v in sorted(row["patch"].items()):
            held = card["config"].get(f) == v
            j["lines"].append("    field %-20s parent %-8s asked %-8s card %-8s %s" % (f, parent_cfg.get(f), v, card["config"].get(f), "HELD" if held else "NOT HELD"))
            if not held:
                j["fail"].append("%s: asked %s, the card holds %s" % (f, v, card["config"].get(f)))
    else:
        j["lines"].append("    the card holds no config block (the fingerprint above stands for it)")
    d = cycle_stats(pay.get("cycles") or [], ppay.get("cycles") or [])
    j["diff"] = d
    j["lines"].append("    against the parent's pool card: %d cycles here, %d there, %d positions differ (%.2f percent), first at %s" % (d["n_a"], d["n_b"], d["n_differ"], 100.0 * d["share"], d["first"]))
    if row["tier"] == "rerun":
        j["drift"] = d["share"] > MINI_MIN_DIFF
        j["lines"].append("    DRIFT of the current core against the pool core: %s" % (("YES (%.2f percent > %.0f percent): the stage-3 re-runs of the CHAMP parents are REQUIRED before scoring" % (100.0 * d["share"], 100.0 * MINI_MIN_DIFF)) if j["drift"] else "no (within %.0f percent)" % (100.0 * MINI_MIN_DIFF)))
    elif d["share"] < MINI_MIN_DIFF:
        j["fail"].append("the cycles are the parent's in %.2f percent of the positions (< %.0f percent): the changed path did not fire" % (100.0 * (1.0 - d["share"]), 100.0 * (1.0 - MINI_MIN_DIFF)))
    j["lines"].append("    run %s s, peak memory %s MB, stopped out %s" % (_f(pay.get("total_seconds"), "%.0f"), _f(pay.get("peak_memory_mb"), "%.0f"), bool(((pay.get("stop_out") or {}).get("outcome") or {}).get("stopped_out"))))
    j["ok"] = not j["fail"]
    return j


def cell_line(c: dict) -> str:
    if not c["valid"]:
        return "    %s judged on %s: INVALID (%s)" % (c["parent"], c["judged"].upper(), c["why"])
    return ("    judged on half %s (%s): income/capital %.3f -> %.3f (%s), capital %.0f -> %.0f; half-floor reading %.3f -> %.3f (%s); NAV income %.0f -> %.0f = closed %+.0f, end mark %+.0f; floor %.0f -> %.0f; trades %d -> %d" % (
        c["judged"].upper(), c["dir"], c["p_ipc"], c["a_ipc"], c["word"], c["p_cap"], c["a_cap"], c["p_ipf"], c["a_ipf"], c["word_ipf"], c["p_income"], c["a_income"], c["d_closed"], c["d_mark"], c["p_floor"], c["a_floor"],
        c["p_trades"], c["a_trades"]))


def old_cap_cell_line(old: dict, sym: str, half: str) -> str:
    o = ((old or {}).get(sym) or {}).get(half)
    if not o:
        return "    OLD (T-479.1, the champion card as control): not available"
    return "    OLD (T-479.1, the champion card as control, half %s): income/capital %.3f -> %.3f (%s), capital %.0f -> %.0f, income %.0f -> %.0f, trades %d -> %d" % (
        half.upper(), o["ctl"]["ipc"], o["arm"]["ipc"], o["word"], o["ctl"]["capital"], o["arm"]["capital"], o["ctl"]["income"], o["arm"]["income"], o["ctl"]["trades"], o["arm"]["trades"])


def mini_cap_numbers(env, plan: dict, m1: dict, m2: dict, old: dict) -> list:
    """The restated verdict of the mini leg: M1 against its pool parent on both halves (the clean cells), M1 against the re-run M2 (same core), with the old numbers beside."""
    L = []
    par = env.parent_card(m1["sym"], m1["side"], m1["parent"])
    arm = env.arm_card(m1["catalog"], m1["arm"])
    rr = env.arm_card(m2["catalog"], m2["arm"])
    if par is None or arm is None:
        return ["    no numbers: the arm card or the parent card is missing"]
    for lab, pc in (("the pool parent card", par), ("the parent RE-RUN on the current core", rr)):
        if pc is None:
            L.append("  against %s: not available" % lab)
            continue
        L.append("  %s %s: M1 (cap x%.1f) against %s" % (m1["sym"], m1["parent"], plan["k"], lab))
        for c in make_cells(m1["sym"], m1["side"], "champ", ["back", "fwd"], m1["parent"], pc, arm, env.machine):
            clean = c["dir"] in (m1.get("dirs") or ["back", "fwd"])
            L.append(cell_line(c) + ("" if clean else "  [the SELECTION half of this parent: in-sample, a reference, not a clean cell]"))
            L.append(old_cap_cell_line(old, c["sym"], c["judged"]))
    return L


def gate_mini_lines(env, rows_by_tag: dict, docs: dict) -> list:
    """The numbers of the gate mini jobs: each document against the farm noop control, closed profit and end mark as differences, floor, trades, baskets, and the old OUR-tape numbers beside."""
    L = []
    old = env.old_gate()
    for tag in ("G1", "G2"):
        r = rows_by_tag[tag]
        d0, d1 = T14.era_window(r["era"])
        arm_path = T14.farm_doc_path(r["sub"], r["sym"], W.effective_patch(r["config_patch"], r["arm"], r.get("static"))[1], d0, d1)
        ctl = r["control"]
        ctl_path = T14.farm_doc_path(ctl["sub"], r["sym"], ctl["arm"], d0, d1)
        base = env.base_of(r["sym"])
        fetch = env.unit_of or (lambda path, sym, era: S1.load_unit(path, sym, era, base, True, UNIT_DIR))
        ua, uc = fetch(arm_path, r["sym"], r["era"]), fetch(ctl_path, r["sym"], r["era"])
        if ua is None or uc is None:
            L.append("  %s: a document is missing" % tag)
            continue
        L.append("  %s %s %s %s against the farm noop control: %s" % (tag, r["sym"], r["era"], r["lever"], gate_unit_line(uc, ua)))
        o = old.get(r["sym"]) or {}
        b, a = o.get("base"), o.get(r["lever"])
        if b and a:
            L.append("    OLD (T-426 on OUR tape 2022-06..2026-07, the champion card as control): income %.0f -> %.0f, floor %.0f -> %.0f, trades %s -> %s, word %s" % (
                b["income"], a["income"], b["floor"], a["floor"], b["trades"], a["trades"], old_gate_word(b, a)))
    return L


def old_gate_word(b: dict, a: dict) -> str:
    """The word of the old T-426 rule (t426_gate_run.outcome, the floor first) in English."""
    w = G26.outcome(b, a)
    return {G26.outcome({"floor": 2.0, "ratio": 1.0}, {"floor": 1.0, "ratio": 2.0}): "won", G26.outcome({"floor": 1.0, "ratio": 2.0}, {"floor": 2.0, "ratio": 1.0}): "lost"}.get(w, "split")


def gate_unit_line(p: dict, a: dict) -> str:
    """One pair-era cell, parent (control) -> arm: closed profit and end mark as differences, floor, trades, baskets of 365 days or more, stuck days, the yearly ratio and its tie-band word."""
    word = T.tie_verdict(p.get("yearly"), a.get("yearly"))
    return "closed %.0f -> %.0f (%+.0f), end mark %+.0f, income %.0f -> %.0f, floor %.0f -> %.0f, trades %s -> %s, baskets %d -> %d, stuck days %.0f -> %.0f, yearly ratio %s -> %s (%s)" % (
        p["closed"], a["closed"], a["closed"] - p["closed"], a["endmark"] - p["endmark"], p["income"], a["income"], p["floor"], a["floor"], p["trades"], a["trades"], p["n365"], a["n365"], p["stuck"], a["stuck"],
        _f(p.get("yearly")), _f(a.get("yearly")), word)


def render_mini(results: list, info: dict, numbers: list) -> str:
    L = ["T-619 CLEAN PAIRS: THE JUDGED MINI-RUN (cap05: 2 jobs on OUR tape; gate_eras: 2 jobs on the history path; one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_clean_pairs.py --mini` from the pool cards run_catalog/T274_POOL_*_PAD0p30, the arm cards run_catalog/T619_CAP05_*, the farm documents logs/t614_farm_pool/{s1d,%s}, "
         "the plan files logs/t619/plan_{cap05,gate_eras}.json (sha256 %s); script md5 %s; farm code tree digest %s (check-code exit %s); predictions: the block below, written %s BEFORE any job." % (
             PROV, info["when"], SUB_G, info["plan_sha"], info["md5"], info["tree"], info["check_rc"], PRED_STAMP), ""]
    if info.get("plain"):
        L += ["IN PLAIN WORDS (RU, written by the builder after the numbers; every guess is marked)", info["plain"].rstrip(), ""]
    L += prediction_lines()
    L.append("")
    L += info.get("cost", [])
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
    drift = [r for r in results if r.get("drift") is not None]
    for r in drift:
        L.append("  %s: drift of the current core against the pool core %s (%.2f percent of the positions differ)" % (r["tag"], "YES" if r["drift"] else "no", 100.0 * r["diff"]["share"]))
    L.append("")
    L.append("THE RESTATED VERDICT OF THE MINI LEGS (clean cells; the old numbers beside; these are ONE leg and ONE gate pair-era each: a reading of the path, not a verdict of the family):")
    L += numbers
    L.append("")
    L += scored_mini_items(results, info)
    L.append("")
    L += caveat_lines()
    return "\n".join(L) + "\n"


def scored_mini_items(results: list, info: dict) -> list:
    """Predictions (70) and (71) scored by their own text; (72)-(79) wait for the full plans."""
    by = dict((r["tag"], r) for r in results)
    L = ["PREDICTIONS SCORED BY THEIR TEXT (the mini-run can score (70) and (71); (72)-(79) need the full plans):"]
    i70 = item(70, "MINI cap05", mini70(by), "M1 %s, M2 %s; M1 share of differing positions %s; M2 drift share %s" % (
        word_pass(by.get("M1")), word_pass(by.get("M2")), _f((by.get("M1") or {}).get("diff", {}).get("share"), "%.4f"), _f((by.get("M2") or {}).get("diff", {}).get("share"), "%.4f")))
    i71 = item(71, "MINI gate_eras", mini71(by, info), "G1 %s, G2 %s; G1 against G2: %s positions differ; core %s" % (
        word_pass(by.get("G1")), word_pass(by.get("G2")), info.get("g1g2", "n/a"), info.get("core_equal", "n/a")))
    for it in (i70, i71):
        L.append("  (%d) %s: %s -- %s" % (it["id"], S1.word(it["hit"]), PRED_TEXT[it["id"]], it["value"]))
    return L


def word_pass(j) -> str:
    return "not run" if j is None else ("PASS" if j["ok"] else "FAIL")


def item(i: int, text: str, hit, value: str, alts=None) -> dict:
    return S1.item(i, text, hit, value, alts)


PRED_TEXT = dict((i, t) for i, _p, t in PRED)


def mini70(by: dict):
    """(70): both cards finish and pass the judge (fingerprint, cores, tape), the arm differs in at least 1 percent of the positions, the re-run stays within 1 percent."""
    m1, m2 = by.get("M1"), by.get("M2")
    if m1 is None or m2 is None:
        return None
    return bool(m1["ok"] and m2["ok"] and m1["diff"]["share"] >= MINI_MIN_DIFF and m2["diff"]["share"] <= MINI_MIN_DIFF)


def mini71(by: dict, info: dict):
    """(71): both documents pass the judge (finished, patch held, cycles differ from the control), G1 differs from G2, the farm core equals the local one and is the predicted one."""
    g1, g2 = by.get("G1"), by.get("G2")
    if g1 is None or g2 is None or info.get("g1g2_n") is None:
        return None
    return bool(g1["ok"] and g2["ok"] and info["g1g2_n"] > 0 and info.get("core_equal") is True)


def caveat_lines() -> list:
    """The typed caveats (CLAUDE.md): a DEBT names the task that owns its cure, a limit of the corpus carries the typed words."""
    return [
        "CAVEATS (each typed: a DEBT with its owning task, or the typed words of a limit of the corpus):",
        "  DEBT %s: the pool cards (parents) were computed on core %s, the arms on %s; the mini-run measures the drift (M2) on ONE re-run; the stage-3 re-runs make a pair same-core only for the parents that HAVE one (see PARENT CORE DRIFT: the other CHAMP parents are not measured and not cured)." % (OWNER, POOL_CORE, EXPECT_CORE),
        "  DEBT %s: the pool is on the ADAPTIVE route (use_adx_gate true) and the live bots run the STATIC route; the static twin of cap05 (the CHAMP parents and arms with --static-mode) is not planned here: 20 more runs once the adaptive reading is in." % OWNER,
        "  DEBT %s: the gate family has a history tape for 9 of the 19 legs of T-426.3 (8 on the farm, GBPNZD local only: ship it with t614_farm_hist.py --tapes GBPNZD); the other 10 legs have none, and the census estimate of 114 documents counted 19 legs at the cost of an OUR-tape run each." % OWNER,
        "  DEBT %s: T-479.2 (the band x0.75 and x0.25) is not part of these plans; it is 20 runs of the cap05 machinery (set CAP_K) once x0.5 reads." % OWNER,
        "  DEBT T-619: the capital and the end mark of every cell come from the HOURLY curve, whose floating_close carries no swap of the open baskets; TABLE 3 prints the card's own liquidation beside it and the gap per cell. A capital recomputed WITH the swap needs the swap per hour, which the card does not carry (a core question): the indicative ~16229 against the 28575 of GBPCHF B/fwd was an ESTIMATE, not a measurement, and no capital figure of TABLE 1 is corrected by it.",
        "  %s: the five pool legs come from ONE tape of 4.1 years and the 14 pair-era cells of the gate from 14 price paths of 7 pairs that share currencies: a sign test over cells is anti-conservative; the verdict word per leg is leg_or_law, and a count is a reference." % BORDER,
        "  %s: the passport gate passes 1 or 2 of 99 rivals on EURGBP, GBPCHF and NZDUSD, so champion_A there is an UNGATED pick (choice-set width differs from the campaign's); the RAND control is the reading on those legs." % BORDER,
        "  %s: the halves are cut from ONE full-window run (the middle of the hourly curves, the convention of T-274.8): a basket open at the cut is counted in the half it closes in, and its floating at the cut is the end mark of half A and the opening mark of half B; a run started cold at the cut is not simulated (a backtest does not know a restart)." % BORDER,
        "  The stored T-274.8 yardstick (T274_honest_pool.json) predates the T-505 NAV change of the halves: today's picks are printed beside the stored names in docs/reports/T619_precheck.txt."]


def tree_or_na(env) -> str:
    try:
        return env.tree_fn()
    except Exception:                                                       # noqa: BLE001 - the digest is context in the report
        return "n/a"


def cmd_mini(env, dry: bool = False, report_only: bool = False, wait_hours: float = MINI_WAIT_H) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(env, dry, report_only, wait_hours)


def _cmd_mini_impl(env, dry: bool, report_only: bool, wait_hours: float) -> int:
    out = env.out
    cap_path, gate_path = PLAN_PATH % "cap05", PLAN_PATH % "gate_eras"
    for p in (cap_path, gate_path):
        if not os.path.exists(p):
            raise SystemExit("[T-619] the plan file %s is missing: run --plan <name> --write first" % rel(p))
    cap_plan, gate_rows = load_json(cap_path), S1.load_plan(gate_path)
    plan_sha = "/".join(S1.file_sha(p)[:8] for p in (cap_path, gate_path))
    picked = pick_mini(cap_plan, gate_rows, env.old_gate())
    rep_c = lint_cap(cap_plan, env)
    rep_g = lint_gate([r for _t, r, _w in picked if r["kind"] == KIND_G] + [x for x in gate_rows if x.get("lever") == "noop"], env)
    out("[T-619] mini-run: %s; lint cap05 %d problems, lint gate rows %d problems; plan sha256 %s" % (", ".join("%s %s %s %s" % (t, r["kind"], r["sym"], r["arm"]) for t, r, _w in picked), len(rep_c["problems"]), len(rep_g["problems"]), plan_sha))
    for p in rep_c["problems"] + rep_g["problems"]:
        out("  PROBLEM " + p)
    if rep_c["problems"] or rep_g["problems"]:
        return 2
    if dry:
        for t, r, w in picked:
            out("  %s %s %s %s patch %s -- %s" % (t, r["kind"], r["sym"], r["arm"], json.dumps(r.get("patch") if r["kind"] == "cap05" else r["config_patch"], sort_keys=True)[:160], w))
        return 0
    rc_code = "n/a (report-only)"
    farm = None
    rc_by_tag = []
    mem = {}
    if not report_only:
        if env.local_core() != EXPECT_CORE:
            out("[T-619] REFUSED: the local core is %s, the arms are meant to run on %s" % (env.local_core(), EXPECT_CORE))
            return 2
        rc_code = (env.check_code or T14.cmd_check_code)()
        if rc_code != 0:
            out("[T-619] REFUSED: --check-code exited %s" % rc_code)
            return 2
        farm = env.get_farm()

        def run_job(r):
            if r["kind"] == "cap05":
                ok, _fail = run_cap_rows(env, r["sym"], [r])
                return 0 if ok else 1
            return V.with_retry(lambda: env.run_gate_job(r, out), sleep=env.sleep, out=out)

        def done(r):
            if r["kind"] == "cap05":
                return env.arm_card(r["catalog"], r["arm"]) is not None
            return bool(env.written(env.plan_jobs([r])[0]))
        rc_by_tag = V.mini_flow(picked, farm, run_job, lambda f: env.wait_for_memory(f, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=out), out=out, done_fn=done,
                                on_start=lambda t, g: V.merge_mem_state(STATE_PATH, plan_sha, {t: g}))
        mem = V.merge_mem_state(STATE_PATH, plan_sha, dict((t, g) for t, _rc, g in rc_by_tag))
    else:
        try:
            with io.open(STATE_PATH, encoding="utf-8") as f:
                st = json.load(f)
            mem = dict(st.get("mem") or {}) if st.get("plan") == plan_sha else {}
        except (OSError, ValueError):
            mem = {}
    local_core = env.local_core()
    farm_core = None
    try:
        farm_core = env.farm_core(farm or env.get_farm())
    except Exception as e:                                                   # noqa: BLE001 - the report names a farm that cannot be asked
        out("[T-619] the farm core could not be read (%s: %s)" % (type(e).__name__, str(e)[:100]))
    core_ok, core_text = V.core_line(local_core, farm_core)
    by_tag = dict((t, r) for t, r, _w in picked)
    why = dict((t, w) for t, _r, w in picked)
    results, numbers = [], []
    # --- cap05
    m1, m2 = by_tag["M1"], by_tag["M2"]
    par = env.parent_card(m1["sym"], m1["side"], m1["parent"])
    cfg = config_of(par) if par and par.get("config") else {}
    for tag, r in (("M1", m1), ("M2", m2)):
        card = env.arm_card(r["catalog"], r["arm"])
        fp = env.fp(r["sym"], dict(cfg, **r["patch"])) if cfg else ""
        results.append(judge_cap(tag, r, card, par or {}, cfg, fp, local_core))
    old = parse_old_cap(env.read_text(OLD_CAP_REPORT) or "")
    numbers.append("CAP05 (OUR tape, pool window %s..%s):" % (DATE_FROM, DATE_TO))
    numbers += mini_cap_numbers(env, cap_plan, m1, m2, old)
    # --- gate_eras
    docs = {}
    for tag in ("G1", "G2"):
        r = by_tag[tag]
        patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        d0, d1 = T14.era_window(r["era"])
        path = T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1)
        doc = env.read_doc(path)
        meta = env.read_meta(path)
        docs[tag] = doc
        ctl = r["control"]
        ref_path = T14.farm_doc_path(ctl["sub"], r["sym"], ctl["arm"], d0, d1)
        ref_doc = env.read_doc(ref_path)
        j = S1.judge_job(tag, dict(r, scaled=dict(r["config_patch"])), doc, meta, ref_doc, "the farm noop control (%s)" % ctl["sub"], parent_cfg=env.base_of(r["sym"]))
        results.append(j)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": tree_or_na(env), "check_rc": rc_code,
            "plan_sha": plan_sha, "why": why, "mem": mem, "core": core_text, "core_equal": bool(core_ok and local_core == EXPECT_CORE)}
    if docs.get("G1") is not None and docs.get("G2") is not None:
        d = S1.cycle_diff(docs["G1"].get("cycles_raw") or [], docs["G2"].get("cycles_raw") or [])
        info["g1g2_n"] = d["n_differ"]
        info["g1g2"] = "%d (of %d / %d cycles)" % (d["n_differ"], d["n_a"], d["n_b"])
    numbers.append("")
    numbers.append("GATE_ERAS (history path, adaptive route):")
    numbers += gate_mini_lines(env, by_tag, docs)
    info["cost"] = []
    try:
        info["cost"] = cost_lines(cap_cost(cap_plan, env.slot_fn), gate_cost(gate_rows, lambda sym, era, route: env.doc_seconds("s1e" if route == "static" else "s1d", sym, "noop", era))) + where_lines()
    except Exception as e:                                                   # noqa: BLE001 - the cost table is context, not a judge
        info["cost"] = ["COST: not computed (%s: %s)" % (type(e).__name__, str(e)[:100])]
    plain = env.read_text(PLAIN_PATH)
    info["plain"] = plain
    text = render_mini(results, info, numbers)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    if report_only:
        return 0 if all(r["ok"] for r in results) else 1
    return V.mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== the OLD T-479 table, parsed from the printed report (the old numbers stay visible next to the clean ones)

OLD_HEAD = re.compile(r"^([A-Z]{6}),\s")
OLD_ROW = re.compile(r"^(control|lotcap_x\d+)\s*\|\s*(-?\d+)\s+(-?\d+)\s+(-?[\d.]+)\s+(\d+)\s*\|\s*(-?\d+)\s+(-?\d+)\s+(-?[\d.]+)\s+(\d+)\s+(\S+)\s*\|\s*(-?\d+)\s+(-?\d+)\s+(-?[\d.]+)\s+(\d+)\s+(\S+)")


def parse_old_cap(text: str) -> dict:
    """{symbol: {'a': {ctl, arm, word}, 'b': {...}, 'whole': {ctl, arm}}} from the piggy-bank tables of docs/reports/T479_lot_cap.txt (income, capital, income per capital, trades of the control and of the arm; the word is the arm's against
    the control on that half).  A table whose control row is not followed by an arm row is skipped."""
    out, sym, ctl = {}, None, None
    for ln in (text or "").splitlines():
        m = OLD_HEAD.match(ln)
        if m:
            sym, ctl = m.group(1), None
            continue
        m = OLD_ROW.match(ln)
        if not m or sym is None:
            continue
        g = m.groups()

        def half(i):
            return {"income": float(g[i]), "capital": float(g[i + 1]), "ipc": float(g[i + 2]), "trades": int(g[i + 3])}
        row = {"whole": half(1), "a": half(5), "b": half(10), "wa": g[9], "wb": g[14]}
        if g[0] == "control":
            ctl = row
        elif ctl is not None:
            out[sym] = {"a": {"ctl": ctl["a"], "arm": row["a"], "word": WORD_EN.get(row["wa"])}, "b": {"ctl": ctl["b"], "arm": row["b"], "word": WORD_EN.get(row["wb"])}, "whole": {"ctl": ctl["whole"], "arm": row["whole"]}}
            ctl = None
    return out


def old_effects(old: dict) -> dict:
    """{leg: change of income per capital in percent of the control's, whole window} of the old T-479 table (the leg effect vector t479_lot_cap.report fed to leg_or_law)."""
    return dict((s, 100.0 * (v["whole"]["arm"]["ipc"] - v["whole"]["ctl"]["ipc"]) / abs(v["whole"]["ctl"]["ipc"])) for s, v in old.items() if v["whole"]["ctl"]["ipc"])


# ============================================================================== cap05: the cells from the cards and the scorer

#: the re-run plans of scripts/t619_debts2.py (D3a): their re-run cards belong to the same parents; read for the coverage statement, never to change a cell
OTHER_RERUN_PLANS = (os.path.join(ROOT, "logs", "t619", "debts2", "plan_d3a_champ.json"), os.path.join(ROOT, "logs", "t619", "debts2", "plan_d3a_rand.json"))


def other_rerun_drift(env, extra_plans: list, have: dict) -> dict:
    """{(symbol, parent): cycle_stats of the re-run against the pool card} for the re-run rows of other plans whose card exists and which this plan has no re-run of."""
    out = {}
    for pl in extra_plans or []:
        for r in pl.get("rows") or []:
            k = (r["sym"], r["parent"])
            if r.get("tier") != "rerun" or k in have or k in out:
                continue
            c = env.arm_card(r["catalog"], r["arm"])
            pool = env.parent_card(r["sym"], r["side"], r["parent"]) if c is not None else None
            if c is not None and pool is not None:
                out[k] = cycle_stats((pool.get("payload") or pool).get("cycles") or [], (c.get("payload") or c).get("cycles") or [])
    return out


def collect_cap(env, plan: dict, machine=None, extra_plans=()) -> dict:
    """{cells, missing, reruns}: the cells of every planned arm that has a card (the parent is the RE-RUN card when one exists, else the pool card), the rows still without a card."""
    reruns, cells, missing = {}, [], []
    drift = {}
    for r in plan["rows"]:
        if r["tier"] == "rerun":
            c = env.arm_card(r["catalog"], r["arm"])
            if c is not None:
                reruns[(r["sym"], r["parent"])] = c
                pool = env.parent_card(r["sym"], r["side"], r["parent"])
                if pool is not None:
                    drift[(r["sym"], r["parent"])] = cycle_stats((pool.get("payload") or pool).get("cycles") or [], (c.get("payload") or c).get("cycles") or [])
    for r in plan["rows"]:
        if r["tier"] == "rerun":
            continue
        arm = env.arm_card(r["catalog"], r["arm"])
        rr = reruns.get((r["sym"], r["parent"]))
        par = rr if rr is not None else env.parent_card(r["sym"], r["side"], r["parent"])
        if arm is None or par is None:
            missing.append(r)
            continue
        cells += make_cells(r["sym"], r["side"], r["tier"], r["dirs"], r["parent"], par, arm, machine, {"par_src": "rerun" if rr is not None else "pool"})
    return {"cells": cells, "missing": missing, "reruns": reruns, "drift": drift, "other_drift": other_rerun_drift(env, list(extra_plans), reruns)}


def sgn(x: float) -> int:
    return (x > 0) - (x < 0)


def median(v: list) -> float:
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def champ_of(cells: list) -> list:
    return [c for c in cells if c["tier"] == "champ" and c["valid"]]


def rand_of(cells: list) -> list:
    return [c for c in cells if c["tier"] == "rand" and c["valid"]]


def cell_old_word(old: dict, c: dict):
    return (((old or {}).get(c["sym"]) or {}).get(c["judged"]) or {}).get("word")


def pred74_flips(champ: list, old: dict) -> tuple:
    """(flips, compared): CHAMP cells whose word differs from the old table's word for the same leg and half, over the cells the old table has."""
    pairs = [(c["word"], cell_old_word(old, c)) for c in champ if cell_old_word(old, c) is not None]
    return sum(1 for a, b in pairs if a != b), len(pairs)


def pred75_values(champ: list) -> dict:
    """The three legs AUDCAD, EURCHF, NZDUSD: the word of the CHAMP cell judged on A and on B."""
    out = {}
    for s in ("AUDCAD", "EURCHF", "NZDUSD"):
        out[s] = dict((c["judged"], c["word"]) for c in champ if c["sym"] == s)
    return out


def pred76_agree(champ: list, rand: list) -> tuple:
    """(agree, compared, rows): for every leg-half cell the CHAMP change of income per capital against the median of the RAND parents' changes, same sign (zero is a sign of its own)."""
    rows = []
    for c in champ:
        rs = [d_ipc(x) for x in rand if x["sym"] == c["sym"] and x["judged"] == c["judged"]]
        if not rs:
            continue
        med = median(rs)
        rows.append((c["sym"], c["judged"], d_ipc(c), med, len(rs), sgn(d_ipc(c)) == sgn(med)))
    return sum(1 for r in rows if r[5]), len(rows), rows


def score_cap(data: dict, old: dict, plan: dict) -> list:
    """Predictions (72)-(76) of the written block, scored by their own text; an item whose cells are not all there keeps its numbers and loses its word (INCOMPLETE)."""
    champ, rand = champ_of(data["cells"]), rand_of(data["cells"])
    miss = dict((t, sum(1 for r in data["missing"] if r["tier"] == t)) for t in ("champ", "rand"))
    items = []
    n_inc = sum(1 for c in data["cells"] if c["tier"] == "champ" and not c["valid"])
    down = sum(1 for c in champ if c["a_income"] < c["p_income"])
    items.append(item(72, PRED_TEXT[72], down >= P72_MIN if champ else None, "NAV income below the parent's in %d of %d CHAMP cells (bar >= %d)" % (down, len(champ), P72_MIN), ["invalid CHAMP cells: %d" % n_inc]))
    lost = sum(1 for c in champ if c["word"] == LOST_EN)
    won = sum(1 for c in champ if c["word"] == WON_EN)
    lost_f = sum(1 for c in champ if c["word_ipf"] == LOST_EN)
    items.append(item(73, PRED_TEXT[73], (P73_LO <= lost <= P73_HI) if champ else None, "lost %d, tied %d, won %d of %d CHAMP cells on the piggy reading (bar %d..%d lost); the half-floor reading: lost %d" % (lost, len(champ) - lost - won, won, len(champ), P73_LO, P73_HI, lost_f), []))
    fl, cmp_ = pred74_flips(champ, old)
    items.append(item(74, PRED_TEXT[74], (fl <= P74_MAX) if cmp_ else None, "%d of %d compared CHAMP cells changed their word against the old T-479 table (bar <= %d)" % (fl, cmp_, P74_MAX), []))
    v75 = pred75_values(champ)
    if all(len(v75[s]) == 2 for s in v75):
        a_lost = sum(1 for s in v75 if v75[s]["a"] == LOST_EN)
        b_notlost = sum(1 for s in v75 if v75[s]["b"] != LOST_EN)
        h75 = a_lost >= P75_A and b_notlost >= P75_B
    else:
        a_lost = b_notlost = None
        h75 = None
    items.append(item(75, PRED_TEXT[75], h75, "judged on A the arm lost on %s of 3 legs (bar %d), judged on B it did not lose on %s of 3 (bar %d): %s" % (
        a_lost, P75_A, b_notlost, P75_B, "; ".join("%s A %s B %s" % (s, v75[s].get("a", "-"), v75[s].get("b", "-")) for s in v75)), []))
    ag, cmp2, rows = pred76_agree(champ, rand)
    items.append(item(76, PRED_TEXT[76], (ag >= P76_MIN) if cmp2 else None, "the RAND median has the CHAMP cell's sign in %d of %d leg-half cells (bar >= %d)" % (ag, cmp2, P76_MIN),
                      ["%s %s: CHAMP %+.3f, RAND median %+.3f over %d parents%s" % (s, h.upper(), x, m, n, "" if ok else "  DISAGREE") for s, h, x, m, n, ok in rows]))
    need = {72: miss["champ"], 73: miss["champ"], 74: miss["champ"], 75: miss["champ"], 76: miss["champ"] + miss["rand"]}
    for it in items:
        if need.get(it["id"]):
            it["alts"].insert(0, "INCOMPLETE: %d arm cards missing; the reading so far would be %s" % (need[it["id"]], S1.word(it["hit"])))
            it["incomplete"] = True
    return items



def per_leg_cap_lines(champ: list) -> tuple:
    """(lines, expected, observed): per leg the probability written for 'the arm loses' in the CHAMP cell judged on A and on B against what the cards say."""
    L, exp, obs = [], 0.0, 0
    for s, (pa, pb) in PER_LEG_CAP.items():
        ca = next((c for c in champ if c["sym"] == s and c["judged"] == "a"), None)
        cb = next((c for c in champ if c["sym"] == s and c["judged"] == "b"), None)
        oa = None if ca is None else ca["word"] == LOST_EN
        ob = None if cb is None else cb["word"] == LOST_EN
        for p, o in ((pa, oa), (pb, ob)):
            if o is not None:
                exp += p
                obs += 1 if o else 0
        L.append("  %-7s judged on A: P(lost) %.2f, observed %s | judged on B: P(lost) %.2f, observed %s" % (s, pa, "n/a" if oa is None else ("lost" if oa else ca["word"]), pb, "n/a" if ob is None else ("lost" if ob else cb["word"])))
    return L, exp, obs


def segments_cap(champ: list) -> list:
    """Leave-one-leg-out of the lost count and of the income-down count, the tape-start half-year share of the closed-profit effect, and the few half-year blocks that carry it."""
    L = ["SEGMENTS of the CHAMP cells (a count over cells of 5 legs on ONE tape is a reference):"]
    legs = sorted({c["sym"] for c in champ})
    for lab, pred in (("lost on the piggy reading", lambda c: c["word"] == LOST_EN), ("NAV income below the parent's", lambda c: c["a_income"] < c["p_income"])):
        row = []
        for s in legs:
            rest = [c for c in champ if c["sym"] != s]
            row.append("without %s %d of %d" % (s, sum(1 for c in rest if pred(c)), len(rest)))
        L.append("  leave-one-leg-out, %s: all %d of %d; %s" % (lab, sum(1 for c in champ if pred(c)), len(champ), "; ".join(row)))
    pooled = {}
    for half in ("a", "b"):
        cs = [c for c in champ if c["judged"] == half]
        blocks = {}
        for c in cs:
            for k, v in c["blocks"].items():
                blocks[k] = blocks.get(k, 0.0) + v
                pooled[(half, k)] = pooled.get((half, k), 0.0) + v
        if blocks:
            first = min(blocks)
            sh = first_block_share(blocks, first)
            L.append("  half %s: closed-profit effect %+.0f, the tape-start half-year %s carries %s of it" % (half.upper(), sum(blocks.values()), first, _f(sh, "%.2f")))
    n, acc, tot = fewest_blocks(pooled)
    if tot:
        top = sorted(pooled.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:5]
        L.append("  the fewest half-year blocks (half, block) that add to %d percent of the pooled closed-profit effect %+.0f: %d (%s)" % (int(100 * BLOCK_SHARE), tot, n, ", ".join("%s %s %+.0f" % (k[0].upper(), k[1], v) for k, v in top)))
    return L


def table_cap(champ: list, old: dict) -> list:
    """The per-leg table: CHAMP cells, leg first, both directions of the split, the old word and numbers beside."""
    L = ["TABLE 1  CHAMP cells per leg (the arm = max_lot_base x%.1f against champion_A of the direction, judged on the OTHER half; fwd = select A judge B, back = select B judge A)" % CAP_K,
         "  %-7s %-5s %-13s | %-26s %-6s | %-19s %-6s | %-11s %-11s %-13s %-9s | %-23s | %s" % ("leg", "judged", "parent", "income/capital p -> a", "word", "half floor p -> a", "word", "d closed", "d end mark", "floor p -> a", "trades", "capital p -> a", "OLD T-479 (half): income/capital ctl -> arm, word")]
    for c in sorted(champ, key=lambda c: (c["sym"], c["judged"])):
        o = ((old or {}).get(c["sym"]) or {}).get(c["judged"])
        ot = ("%.3f -> %.3f %s" % (o["ctl"]["ipc"], o["arm"]["ipc"], o["word"])) if o else "n/a"
        L.append("  %-7s %-5s %-13s | %9.3f -> %-13.3f %-6s | %7.3f -> %-9.3f %-6s | %+11.0f %+11.0f %6.0f -> %-6.0f %4d -> %-4d | %8.0f -> %-11.0f | %s" % (
            c["sym"], c["judged"].upper() + "/" + c["dir"], c["parent"], c["p_ipc"], c["a_ipc"], c["word"], c["p_ipf"], c["a_ipf"], c["word_ipf"], c["d_closed"], c["d_mark"], c["p_floor"], c["a_floor"], c["p_trades"], c["a_trades"],
            c["p_cap"], c["a_cap"], ot))
    return L


def table_liq(champ: list) -> list:
    """The card's own LIQUIDATION (net_profit_liquidation = closed profit + the floating of the open baskets at the end of the run, WITH their swap) beside the hourly NAV income of the whole run (closed by close time + the hourly floating_close at the last hour,
    which carries NO swap): per CHAMP cell the two numbers of the parent and of the arm, the gap (card minus hourly) and whether the two readings move the same way."""
    L = ["TABLE 3  CARD LIQUIDATION beside the hourly end mark (whole run of the cell's parent pair and arm; the hourly curve omits the swap of the open baskets, the card's liquidation carries it)",
         "  %-7s %-5s %-13s | %-24s %-24s | %-22s | %-9s %s" % ("leg", "judged", "parent", "hourly NAV income p -> a", "card liquidation p -> a", "gap (card - hourly) p / a", "d hourly", "d card  same way?")]
    ok = n = 0
    for c in sorted(champ, key=lambda c: (c["sym"], c["judged"])):
        if c.get("p_liq") is None or c.get("a_liq") is None:
            L.append("  %-7s %-5s %-13s | the card has no liquidation metric" % (c["sym"], c["judged"].upper() + "/" + c["dir"], c["parent"]))
            continue
        dh, dl = c["a_run"] - c["p_run"], c["a_liq"] - c["p_liq"]
        same = (dh > 0) == (dl > 0) or (abs(dh) < S1.EPS and abs(dl) < S1.EPS)
        ok += 1 if same else 0
        n += 1
        L.append("  %-7s %-5s %-13s | %9.0f -> %-12.0f %9.0f -> %-12.0f | %+9.1f / %+-10.1f | %+9.0f %+9.0f  %s" % (
            c["sym"], c["judged"].upper() + "/" + c["dir"], c["parent"], c["p_run"], c["a_run"], c["p_liq"], c["a_liq"], c["p_liq"] - c["p_run"], c["a_liq"] - c["a_run"], dh, dl, "yes" if same else "NO"))
    L.append("  the two readings of the whole-run income change move the same way in %d of %d cells; the capital of a cell (TABLE 1) is built from the hourly curve WITHOUT the swap of the open baskets, so the size of the gap is the size of what the capital column leaves out" % (ok, n))
    return L


def table_rand(rand: list) -> list:
    """The RAND control per leg and half: parents, the median change of income per capital, the words, the median change of the NAV income in two parts."""
    L = ["TABLE 2  RAND control per leg and half (random parents of the same rival set, both halves judged; the median over parents is the reading)",
         "  %-7s %-6s %7s %12s %-17s %12s %12s %10s" % ("leg", "judged", "parents", "median d i/c", "won/tied/lost", "median d clo", "median d mrk", "trades a/p")]
    for s in sorted({c["sym"] for c in rand}):
        for h in ("a", "b"):
            cs = [c for c in rand if c["sym"] == s and c["judged"] == h]
            if not cs:
                continue
            w = [x["word"] for x in cs]
            L.append("  %-7s %-6s %7d %+12.3f %-17s %+12.0f %+12.0f %5d/%-4d" % (s, h.upper(), len(cs), median([d_ipc(x) for x in cs]), "%d/%d/%d" % (w.count(WON_EN), w.count(TIED_EN), w.count(LOST_EN)),
                                                                                      median([x["d_closed"] for x in cs]), median([x["d_mark"] for x in cs]), sum(x["a_trades"] for x in cs), sum(x["p_trades"] for x in cs)))
    return L



def pooled_cap_line(champ: list) -> str:
    """The pooled reference line (never the verdict): sums over the CHAMP cells, closed profit and end mark apart, floor and trades."""
    if not champ:
        return "POOLED (reference only): no CHAMP cell"
    return "POOLED over %d CHAMP cells (reference only, a sum across legs of different size): d closed %+.0f, d end mark %+.0f, floor %.0f -> %.0f, trades %d -> %d" % (
        len(champ), sum(c["d_closed"] for c in champ), sum(c["d_mark"] for c in champ), sum(c["p_floor"] for c in champ), sum(c["a_floor"] for c in champ), sum(c["p_trades"] for c in champ), sum(c["a_trades"] for c in champ))


def leg_effects_cap(champ: list, rand: list) -> tuple:
    """(champ effects, rand effects): per leg the change of income per capital in percent of the parent's, the mean over the leg's two CHAMP cells and the median over the RAND cells."""
    ce, re_ = {}, {}
    for s in sorted({c["sym"] for c in champ}):
        v = [rel_effect(c) for c in champ if c["sym"] == s and rel_effect(c) is not None]
        if v:
            ce[s] = sum(v) / len(v)
    for s in sorted({c["sym"] for c in rand}):
        v = [rel_effect(c) for c in rand if c["sym"] == s and rel_effect(c) is not None]
        if v:
            re_[s] = median(v)
    return ce, re_


def old_effects_ipc(old: dict) -> dict:
    """{leg: change of income per capital, arm minus control, IN ITS OWN UNITS} of the old T-479 table on the SAME two halves as the clean CHAMP cells (the mean of the half A and the half B differences)."""
    out = {}
    for s, v in (old or {}).items():
        d = [v[h]["arm"]["ipc"] - v[h]["ctl"]["ipc"] for h in ("a", "b") if v.get(h)]
        if len(d) == 2:
            out[s] = sum(d) / 2.0
    return out


def leg_effects_cap_ipc(champ: list, rand: list) -> tuple:
    """(champ effects, rand effects) per leg in income-per-capital UNITS (arm minus parent): the mean over the leg's CHAMP cells and the median over its RAND cells (both halves)."""
    ce, re_ = {}, {}
    for s in sorted({c["sym"] for c in champ}):
        v = [d_ipc(c) for c in champ if c["sym"] == s]
        if v:
            ce[s] = sum(v) / len(v)
    for s in sorted({c["sym"] for c in rand}):
        v = [d_ipc(c) for c in rand if c["sym"] == s]
        if v:
            re_[s] = median(v)
    return ce, re_


MATERIAL_SHARE = 0.05                             # the 5 percent bar of the percent unit, expressed in income-per-capital units as 5 percent of the typical parent value


def material_ipc(champ: list, rand: list):
    """The material effect of a leg in income-per-capital units: 5 percent of the median |parent income per capital| over every CHAMP and RAND cell (one threshold for the three rows; None without cells)."""
    v = [abs(c["p_ipc"]) for c in list(champ) + list(rand)]
    return MATERIAL_SHARE * median(v) if v else None


def min_sign_p(n: int):
    """The smallest two-sided sign-test p that n legs of one sign can reach (leg_or_law.sign_test): above 0.05 for n <= 5, so the word ЗАКОН cannot be printed on n legs however the data fall."""
    return LL.sign_test([1.0] * n)[2]


def leg_or_law_cap_lines(champ: list, rand: list, old: dict) -> list:
    """The LEG OR LAW block in income-per-capital units: OLD (same two halves), CLEAN CHAMP, CLEAN RAND, the sentence about n legs, and the earlier percent reading kept as a reference."""
    ce, re_ = leg_effects_cap_ipc(champ, rand)
    oe = old_effects_ipc(old)
    mat = material_ipc(champ, rand)
    n = max(len(ce), len(re_), len(oe))
    L = ["LEG OR LAW (scripts/leg_or_law.py; the effect of a leg = the change of income per capital, arm minus parent, IN ITS OWN UNITS; material = %.0f percent of the median |parent income per capital| = %s, one threshold for the three rows)" % (
        100.0 * MATERIAL_SHARE, "n/a" if mat is None else "%.3f" % mat),
         "  the OLD row is the old T-479 table on the SAME two halves as the CLEAN rows (the mean of its half A and half B differences), not its whole window.",
         "  n = %d legs of ONE tape: the smallest two-sided sign p that %d legs of one sign can reach is %.4f (> 0.05), so the word ЗАКОН (and ЗАКОН ПО ЗНАКУ) CANNOT be printed on this table whatever the data; the best words are СВОЙСТВО ПАРЫ and НИЧЕГО, and a sign count is a reference." % (n, n, min_sign_p(n))]
    rows = []
    for name, eff in (("OLD T-479, same halves", oe), ("CLEAN CHAMP, mean of cells", ce), ("CLEAN RAND, median of parents", re_)):
        if len(eff) >= 3 and mat is not None:
            rows.append(LL.judge(eff, material=mat, name=name))
        else:
            L.append("  %s: %d legs with an effect, too few to judge" % (name, len(eff)))
    if rows:
        L.append(LL.render(rows))
    for name, eff in (("OLD", oe), ("CLEAN CHAMP", ce), ("CLEAN RAND", re_)):
        L.append("  %-12s %s" % (name, ", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items())) or "-"))
    pc, pr = leg_effects_cap(champ, rand)
    po = old_effects(old)
    L.append("  REFERENCE, the earlier unit (percent of the parent's value; it explodes when the parent is small): " + "; ".join(
        "%s %s" % (nm, ", ".join("%s %+.1f" % (s, v) for s, v in sorted(eff.items())) or "-") for nm, eff in (("OLD whole window", po), ("CLEAN CHAMP", pc), ("CLEAN RAND", pr))))
    return L


def reading_per_leg_cap(champ: list, rand: list, plan=None) -> list:
    """Per leg: may the CHAMP cell be ranked (the pre-check), the RAND median change of income per capital and the won / tied / lost of the RAND parents on each half, and the CHAMP words: the reading the registered (76) rule names."""
    L = []
    for s in sorted({c["sym"] for c in champ} | {c["sym"] for c in rand}):
        allowed = (((plan or {}).get("legs") or {}).get(s) or {}).get("precheck", {}).get("allowed")
        parts, words = [], []
        for h in ("a", "b"):
            rs = [x for x in rand if x["sym"] == s and x["judged"] == h]
            cw = [c["word"] for c in champ if c["sym"] == s and c["judged"] == h]
            w = [x["word"] for x in rs]
            parts.append("%s %s (won/tied/lost %d/%d/%d of %d)" % (h.upper(), ("%+.3f" % median([d_ipc(x) for x in rs])) if rs else "n/a", w.count(WON_EN), w.count(TIED_EN), w.count(LOST_EN), len(rs)))
            words.append("%s %s" % (h.upper(), cw[0] if cw else "n/a"))
        L.append("    %-7s ranking %s -> %s: RAND median change of income per capital: %s; CHAMP cell words: %s" % (
            s, "?" if allowed is None else ("allowed" if allowed else "FORBIDDEN"), "the RAND median is the reading" if allowed is False else "the CHAMP cell is a reading, the RAND median beside it", "; ".join(parts), "; ".join(words)))
    return L


def rerun_coverage_lines(plan: dict, data: dict) -> list:
    """How far the 'parent core drift' is MEASURED: the CHAMP and RAND parents of the plan, those with a re-run on the current core, and for each re-run the cycle positions that differ from its pool card (core 009cb538); the rest are pool cards beside arms of the newer core."""
    rows = (plan or {}).get("rows") or []
    champ = sorted({(r["sym"], r["parent"]) for r in rows if r["tier"] == "champ"})
    rand = sorted({(r["sym"], r["parent"]) for r in rows if r["tier"] == "rand"})
    re_ = data.get("reruns") or {}
    dr = data.get("drift") or {}
    kc = [k for k in champ if k in re_]
    kr = [k for k in rand if k in re_]
    L = ["PARENT CORE DRIFT (the parents are pool cards of core %s, the arms are runs of core %s):" % (POOL_CORE, EXPECT_CORE),
         "  CHAMP parents %d, with a re-run on the current core %d; RAND parents %d, with a re-run %d; re-runs in all %d" % (len(champ), len(kc), len(rand), len(kr), len(re_))]
    for k in sorted(re_):
        d = dr.get(k)
        L.append("    re-run %s %s: %s" % (k[0], k[1], "no pool card to compare" if d is None else "%d of %d cycle positions differ from the pool card (share %.4f)" % (d["n_differ"], max(d["n_a"], d["n_b"]), d["share"])))
    n_diff = sum(1 for k in kc if dr.get(k) and dr[k]["n_differ"] > 0)
    if champ and len(kc) == len(champ):
        L.append("  every one of the %d CHAMP parents has a re-run on the current core: %d of them differ from their pool card (the drift is MEASURED on every CHAMP parent)" % (len(champ), n_diff))
    else:
        L.append("  %d of %d CHAMP parents have NO re-run: their drift is not measured; 'the parent core drift is cured' holds for the re-run parents only (%d of the %d CHAMP re-runs differ from their pool card)" % (len(champ) - len(kc), len(champ), n_diff, len(kc)))
    od = data.get("other_drift") or {}
    ro = [k for k in rand if k not in re_ and k in od]
    co = [k for k in champ if k not in re_ and k in od]
    if ro or co:
        L.append("  re-runs of OTHER plans (the optional plans d3a of scripts/t619_debts2.py; they change no cell here): %d CHAMP and %d RAND parents; %d of them differ from their pool card (cycle positions differing: %d of %d)" % (
            len(co), len(ro), sum(1 for k in co + ro if od[k]["n_differ"] > 0), sum(od[k]["n_differ"] for k in co + ro), sum(max(od[k]["n_a"], od[k]["n_b"]) for k in co + ro)))
    left = [k for k in rand if k not in re_ and k not in od]
    if left:
        L.append("  %d of %d RAND parents have NO re-run in this plan or in the plans d3a: the RAND median (the reading on the legs where ranking is forbidden) rests on pool cards of core %s beside arms of core %s for them, and the drift measured on the other re-runs is not a measurement of them" % (len(left), len(rand), POOL_CORE, EXPECT_CORE))
    elif len(rand) > len(kr):
        L.append("  the %d RAND parents have no re-run in this plan; their re-runs are in the plans d3a (line above), the cells of this report still read the pool cards of core %s" % (len(rand) - len(kr), POOL_CORE))
    return L


def decision_cap(champ: list, items: list, rand=None, plan=None) -> list:
    """The decision rule written with the predictions, applied to the scored data (a rule whose data is not all there is printed as pending).  BOTH registered rows are printed: the LOST count and the RAND control (76)."""
    it = dict((i["id"], i) for i in items)
    complete = len(champ) == 10 and not it[73].get("incomplete")
    if not complete:
        return ["DECISION (cap05): PENDING - %d of 10 CHAMP cells are scored" % len(champ)]
    lost = sum(1 for c in champ if c["word"] == LOST_EN)
    lost_f = sum(1 for c in champ if c["word_ipf"] == LOST_EN)
    half = it[75]["hit"]
    if lost == 5 or half:
        rule = "SPLIT / a property of the window: %s (lost %d of 10%s)" % (BORDER, lost, "; prediction (75) holds" if half else "")
    elif lost >= 6:
        rule = "T-479.1 STANDS on the clean pair for the SELECTED champion parent (lost %d of 10)" % lost
    elif lost <= 4:
        rule = "T-479.1 WITHDRAWN for the legs where the arm did not lose; the band x0.75 / x0.25 and the static twin are next (lost %d of 10)" % lost
    else:
        rule = "no rule applies"
    ag, cmp2, _rows = pred76_agree(champ, rand if rand is not None else [])
    h76 = it[76].get("hit")
    L = ["DECISION (cap05): both registered rows are printed, each applies on its own condition:",
         "  row 1, the LOST count on the PRIMARY reading: " + rule + ("; the 20 runs of the band x0.75 / x0.25 are NOT spent" if (lost >= 6 and not half) else ""),
         "  row 1, the second reading (half floor, the floor of the judged HALF) lost %d of 10: %s" % (lost_f, "agrees within 2 cells" if abs(lost_f - lost) <= 2 else "CONTRADICTS the primary reading by more than 2 cells"),
         "  row 2, the RAND control (76): %s -> %s" % (it[76]["value"], "APPLIES: the CHAMP cells are references and the RAND median is the reading of the leg; where the pre-check forbids ranking the RAND median is the reading anyway" if h76 is False
                                                       else "does not apply (the CHAMP cells keep their weight)" if h76 else "PENDING (an item is incomplete or not scorable)")]
    if h76 is False:
        L.append("  READING PER LEG under row 2 (the RAND median where ranking is forbidden):")
        L += reading_per_leg_cap(champ, rand or [], plan)
        L.append("  prediction (76) missed: the CHAMP cells are references and the RAND median is the reading of each leg")
    return L


def render_score_cap(items: list, data: dict, plan: dict, old: dict, info: dict) -> str:
    champ, rand = champ_of(data["cells"]), rand_of(data["cells"])
    ce, re_ = leg_effects_cap(champ, rand)
    oe = old_effects(old)
    L = ["T-619 CAP05: THE LOT CAP x%.1f ON THE HONEST POOL - THE CLEAN PAIR, SCORED" % CAP_K,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_clean_pairs.py --score cap05` from the cards run_catalog/T619_CAP05_*/ (arms), run_catalog/T274_POOL_*_PAD0p30 (parents), the plan logs/t619/plan_cap05.json (sha256 %s) and the old table %s; script md5 %s; "
         "predictions: the block below, written %s BEFORE any job." % (PROV, info["when"], info["plan_sha"], rel(OLD_CAP_REPORT), info["md5"], PRED_STAMP), ""]
    L.append("PARENTS PER LEG (the pre-check and the picks of the plan; where ranking is FORBIDDEN the CHAMP cell is a reference and the RAND median is the reading):")
    for s in CAP_LEGS:
        rec = (plan.get("legs") or {}).get(s)
        if not rec:
            continue
        pc = rec["precheck"]
        L.append("  %-7s rivals %d, gated %d (gate %s), rho %s drift/spread %s -> ranking %s; champion_A fwd %s back %s; RAND %s" % (
            s, rec["n_rivals"], rec["n_gated"], "on" if rec["gate_on"] else "off", _f(pc.get("rho"), "%+.3f"), _f(pc.get("ratio"), "%.2f"), "allowed" if pc.get("allowed") else "FORBIDDEN", rec["picks"]["champ_fwd"], rec["picks"]["champ_back"], ",".join(rec["rand"])))
    src = sorted({c.get("par_src") for c in data["cells"]})
    L.append("  parent cards used: %s (a re-run on the current core when one exists, else the pool card of core %s)" % (", ".join(src) or "none", POOL_CORE))
    L.append("")
    L += table_cap(champ, old)
    L.append("  " + pooled_cap_line(champ))
    L.append("")
    L += table_liq(champ)
    L.append("")
    L += rerun_coverage_lines(plan, data)
    L.append("")
    L += table_rand(rand)
    L.append("")
    L += leg_or_law_cap_lines(champ, rand, old)
    L.append("")
    L += segments_cap(champ)
    L.append("")
    L.append("PREDICTIONS SCORED BY THEIR TEXT:")
    for it in items:
        L.append("  (%d) %s -- %s" % (it["id"], S1.word(it["hit"], bool(it.get("incomplete"))), it["text"]))
        L.append("      p=%.2f; %s" % (dict((i, p) for i, p, _t in PRED)[it["id"]], it["value"]))
        for a in it["alts"]:
            L.append("      " + a)
    pl, exp, obs = per_leg_cap_lines(champ)
    L.append("PER LEG (written probabilities that the arm LOSES in the CHAMP cell):")
    L += pl
    L.append("  expected losses %.2f, observed %d over the %d cells that exist" % (exp, obs, sum(1 for c in champ)))
    L.append("")
    L += decision_cap(champ, items, rand, plan)
    L.append("")
    L += caveat_lines()
    if data["missing"]:
        L.append("")
        L.append("MISSING ARM CARDS (%d): %s" % (len(data["missing"]), ", ".join("%s %s" % (r["sym"], r["arm"]) for r in data["missing"][:12])))
    return "\n".join(L) + "\n"


# ============================================================================== gate_eras: the cells from the documents and the scorer

UNIT_DIR = os.path.join(LOG_DIR, "units")


def gate_paths(r: dict) -> tuple:
    """(arm document path, control document path) of a plan row."""
    patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
    d0, d1 = T14.era_window(r["era"])
    ctl = r["control"]
    return T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1), T14.farm_doc_path(ctl["sub"], r["sym"], ctl["arm"], d0, d1)


def doc_closed_pairs(path: str) -> list:
    return closed_pairs(T.read_doc(path).get("cycles_raw"))


def old_rule_word(p: dict, a: dict) -> str:
    """The word of the old floor-first rule (t426_gate_run.outcome) on a pair-era cell, in English."""
    base = {"floor": p["floor"], "ratio": (p["income"] / p["floor"]) if p["floor"] else 0.0}
    arm = {"floor": a["floor"], "ratio": (a["income"] / a["floor"]) if a["floor"] else 0.0}
    return old_gate_word(base, arm)


def gate_cell(r: dict, p: dict, a: dict, blocks: dict) -> dict:
    """A pair-era cell: the arm unit against the control unit, the words (tie band of the yearly ratio; the old floor-first rule), the income as a difference in closed profit and end mark, floor ratio, trades, baskets, stuck days."""
    tv = T.tie_verdict(p.get("yearly"), a.get("yearly"))
    return {"sym": r["sym"], "era": r["era"], "lever": r["lever"], "route": r["route"], "stage": r["stage"], "word": {"win": WON_EN, "loss": LOST_EN, "tie": TIED_EN}.get(tv), "old_word": old_rule_word(p, a),
            "p": dict((k, p.get(k)) for k in ("closed", "endmark", "income", "floor", "yearly", "trades", "n365", "stuck")), "a": dict((k, a.get(k)) for k in ("closed", "endmark", "income", "floor", "yearly", "trades", "n365", "stuck")),
            "d_closed": a["closed"] - p["closed"], "d_mark": a["endmark"] - p["endmark"], "floor_ratio": (a["floor"] / p["floor"]) if p["floor"] else None, "blocks": blocks}


def collect_gate(env, rows: list) -> dict:
    """{cells, missing}: the cells of every plan row (not the noop controls) whose document and control document exist."""
    cells, missing = [], []
    for r in rows:
        if r["lever"] == "noop":
            continue
        ap, cp = gate_paths(r)
        base = env.base_of(r["sym"])
        fetch = env.unit_of or (lambda path, sym, era: S1.load_unit(path, sym, era, base, True, UNIT_DIR))
        ua, uc = fetch(ap, r["sym"], r["era"]), fetch(cp, r["sym"], r["era"])
        if ua is None or uc is None:
            missing.append(r)
            continue
        cyc = env.doc_cycles or doc_closed_pairs
        cells.append(gate_cell(r, uc, ua, block_deltas(cyc(ap), cyc(cp))))
    return {"cells": cells, "missing": missing}


def gate_group(cells: list, lever: str, route: str = "adaptive", stage: int = 1) -> list:
    return [c for c in cells if c["lever"] == lever and c["route"] == route and c["stage"] == stage]


def pred77_value(off: list):
    """Median over the cells of |d closed| / |closed of the control|, cells with a zero control skipped."""
    v = [abs(c["d_closed"]) / abs(c["p"]["closed"]) for c in off if c["p"]["closed"]]
    return median(v) if v else None


def per_pair_gate(cells: list) -> tuple:
    """(lines, expected, observed): per pair the written probability that the arm does NOT win in both eras, off and eqvol, against the cells."""
    L, exp, obs = [], 0.0, 0
    for s, (po, pe) in PER_LEG_GATE.items():
        parts = []
        for lever, p in (("off", po), ("eqvol", pe)):
            cs = [c for c in gate_group(cells, lever) if c["sym"] == s]
            if p is None or len(cs) < 2:
                parts.append("%s: P %s observed n/a" % (lever, "-" if p is None else "%.2f" % p))
                continue
            notboth = not all(c["word"] == WON_EN for c in cs)
            exp += p
            obs += 1 if notboth else 0
            parts.append("%s: P %.2f observed %s (%s)" % (lever, p, "not won in both" if notboth else "WON in both", "/".join("%s %s" % (c["era"], c["word"]) for c in sorted(cs, key=lambda c: c["era"]))))
        L.append("  %-7s %s" % (s, " | ".join(parts)))
    return L, exp, obs


def score_gate(data: dict) -> list:
    cells = data["cells"]
    off, eq = gate_group(cells, "off"), gate_group(cells, "eqvol")
    miss1 = sum(1 for r in data["missing"] if r["stage"] == 1)
    items = []
    v77 = pred77_value(off)
    items.append(item(77, PRED_TEXT[77], (v77 < P77_MAX) if v77 is not None else None, "median |d closed| / |closed of the control| over %d 'off' cells = %s (bar < %.2f)" % (len(off), _f(v77, "%.4f"), P77_MAX), []))
    wins = sum(1 for c in off if c["word"] == WON_EN)
    items.append(item(78, PRED_TEXT[78], (wins <= P78_MAX) if off else None, "'off' won %d, tied %d, lost %d of %d cells on the tie band of the yearly ratio (bar won <= %d)" % (
        wins, sum(1 for c in off if c["word"] == TIED_EN), sum(1 for c in off if c["word"] == LOST_EN), len(off), P78_MAX), []))
    nl = sum(1 for c in eq if c["word"] in (LOST_EN, TIED_EN))
    items.append(item(79, PRED_TEXT[79], (nl >= P79_MIN) if eq else None, "eqvol lost or tied in %d of %d cells (bar >= %d); won %d" % (nl, len(eq), P79_MIN, sum(1 for c in eq if c["word"] == WON_EN)), []))
    for it in items:
        if miss1:
            it["alts"].insert(0, "INCOMPLETE: %d stage-1 documents missing; the reading so far would be %s" % (miss1, S1.word(it["hit"])))
            it["incomplete"] = True
    return items


def segments_gate(cells: list, lever: str) -> list:
    """Leave-one-pair-out of the won / lost counts, the era split, the tape-start half-year share and the few blocks that carry the closed-profit effect, for the adaptive stage-1 cells of a lever."""
    cs = gate_group(cells, lever)
    L = ["SEGMENTS of the '%s' cells (14 or 12 cells on 14 price paths of 7 pairs that share currencies: a count over cells is anti-conservative):" % lever]
    if not cs:
        return L + ["  no cell"]
    pairs = sorted({c["sym"] for c in cs})
    L.append("  leave-one-pair-out, won / lost on the tie band: all %d / %d; %s" % (sum(1 for c in cs if c["word"] == WON_EN), sum(1 for c in cs if c["word"] == LOST_EN),
                                                                                   "; ".join("without %s %d / %d" % (s, sum(1 for c in cs if c["sym"] != s and c["word"] == WON_EN), sum(1 for c in cs if c["sym"] != s and c["word"] == LOST_EN)) for s in pairs)))
    for era in ERAS:
        e = [c for c in cs if c["era"] == era]
        L.append("  era %-5s: won %d, tied %d, lost %d of %d; d closed %+.0f, d end mark %+.0f" % (era, sum(1 for c in e if c["word"] == WON_EN), sum(1 for c in e if c["word"] == TIED_EN), sum(1 for c in e if c["word"] == LOST_EN), len(e),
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
    n, acc, tot = fewest_blocks(pooled)
    if tot:
        top = sorted(pooled.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:5]
        L.append("  the fewest (era, half-year) blocks that add to %d percent of the pooled closed-profit effect %+.0f: %d (%s)" % (int(100 * BLOCK_SHARE), tot, n, ", ".join("%s %s %+.0f" % (k[0], k[1], v) for k, v in top)))
    return L


def table_gate(cells: list, lever: str, route: str, stage: int, old: dict) -> list:
    """Per pair and era: the control -> the arm, closed profit and end mark apart as differences, floor, trades, baskets, stuck days, the two words, and the OLD OUR-tape row beside."""
    cs = gate_group(cells, lever, route, stage)
    L = ["TABLE  %s, %s route, stage %d (the arm against the champion's noop on the SAME window; PAIR first, the era inside)" % (lever, route, stage),
         "  %-7s %-5s | %-24s | %-11s %-11s | %-17s | %-9s | %-9s %-9s | %-16s | %-5s %-5s | %s" % ("pair", "era", "yearly ratio p -> a", "d closed", "d end mark", "floor p -> a", "trades", "baskets", "stuck d", "income p -> a", "word", "old", "OLD T-426 OUR tape: income, floor, trades base -> arm, old word")]
    for c in sorted(cs, key=lambda c: (c["sym"], ERAS.index(c["era"]))):
        o = (old or {}).get(c["sym"]) or {}
        b, a = o.get("base"), o.get(lever)
        ot = ("%.0f->%.0f, %.0f->%.0f, %s->%s %s" % (b["income"], a["income"], b["floor"], a["floor"], b["trades"], a["trades"], old_gate_word(b, a))) if (b and a) else "n/a"
        L.append("  %-7s %-5s | %9s -> %-11s | %+11.0f %+11.0f | %7.0f -> %-7.0f | %4s>%-4s | %3s>%-4s %4.0f>%-4.0f | %7.0f -> %-7.0f | %-5s %-5s | %s" % (
            c["sym"], c["era"], _f(c["p"]["yearly"]), _f(c["a"]["yearly"]), c["d_closed"], c["d_mark"], c["p"]["floor"], c["a"]["floor"], c["p"]["trades"], c["a"]["trades"], c["p"]["n365"], c["a"]["n365"], c["p"]["stuck"], c["a"]["stuck"],
            c["p"]["income"], c["a"]["income"], c["word"], c["old_word"], ot))
    if cs:
        L.append("  POOLED (reference only): d closed %+.0f, d end mark %+.0f, floor %.0f -> %.0f, trades %d -> %d" % (
            sum(c["d_closed"] for c in cs), sum(c["d_mark"] for c in cs), sum(c["p"]["floor"] for c in cs), sum(c["a"]["floor"] for c in cs), sum(c["p"]["trades"] for c in cs), sum(c["a"]["trades"] for c in cs)))
    return L


def gate_effects(cells: list, lever: str, route: str = "adaptive", stage: int = 1) -> dict:
    """Per pair: the change of the yearly ratio (arm - control) summed over the eras that have both numbers."""
    out = {}
    for c in gate_group(cells, lever, route, stage):
        if c["p"]["yearly"] is not None and c["a"]["yearly"] is not None:
            out[c["sym"]] = out.get(c["sym"], 0.0) + (c["a"]["yearly"] - c["p"]["yearly"])
    return out


def decision_gate(cells: list) -> list:
    off = gate_group(cells, "off")
    if len(off) < 14:
        return ["DECISION (gate_eras): PENDING - %d of 14 'off' cells are scored" % len(off)]
    won_old = sum(1 for c in off if c["old_word"] == WON_EN)
    if won_old >= 8:
        rule = "the sentence 'any gate setting loses' of T-426.3 is WITHDRAWN for these pairs (off won %d of 14 on the old floor-first rule); next the static twin (stage 2) and the legs without a history tape" % won_old
    elif won_old <= 3:
        rule = "T-426.3 is CONFIRMED on the epochs for the pairs that have a history tape (off won %d of 14); the other legs stay a limit: %s (no history tape)" % (won_old, BORDER)
    else:
        rule = "SPLIT: off won %d of 14; read per pair with leg_or_law, no family verdict either way" % won_old
    return ["DECISION (gate_eras): " + rule]


NULL_WON_P = 0.25                                 # the null of the registry (p3_result_1027): under a do-nothing lever each cell is 'won' on the old unbanded rule with probability 1/4 (expected 3.5 of 14), an assumption stated there and not measured here
GATE_GROUPS = (("off", "adaptive", 1), ("eqvol", "adaptive", 1), ("off", "static", 2), ("eqvol", "static", 2), ("off", "adaptive", 3), ("eqvol", "adaptive", 3), ("off", "static", 4), ("eqvol", "static", 4))


def binom_tail(n: int, k_lo: int, k_hi: int, p: float = NULL_WON_P) -> float:
    """P(k_lo <= X <= k_hi) for X ~ Binomial(n, p)."""
    return sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(k_lo, k_hi + 1))


def group_name(lever: str, route: str, stage: int) -> str:
    return "%s, %s route, stage %d" % (lever, route, stage)


def gate_group_lines(cells: list) -> list:
    """COUNTS AND WORDS of every group of cells (lever x route x stage), the static ones included: the tie-band words of the yearly ratio, the old floor-first words, the leg_or_law word over the pairs with the effects beside it (pair effect = the change of the yearly ratio summed over the eras)."""
    L = ["COUNTS AND WORDS PER GROUP (tie band of the yearly ratio / the old floor-first rule; leg_or_law over the pairs, material from %.2f points):" % MATERIAL_GATE]
    for lever, route, stage in GATE_GROUPS:
        cs = gate_group(cells, lever, route, stage)
        if not cs:
            continue
        w = [c["word"] for c in cs]
        ow = [c["old_word"] for c in cs]
        eff = gate_effects(cells, lever, route, stage)
        if len(eff) >= 3:
            r = LL.judge(eff, material=MATERIAL_GATE, name=group_name(lever, route, stage))
            word = "%s (signs %d/%d, p %.4f)" % (r["verdict"], r["pos"], r["n_signed"], r["p_sign"])
        else:
            word = "not judged (%d pairs, fewer than 3)" % len(eff)
        L.append("  %-27s %2d cells | tie band won %d / tied %d / lost %d | old rule won %d / split %d / lost %d | leg_or_law: %s" % (
            group_name(lever, route, stage), len(cs), w.count(WON_EN), w.count(TIED_EN), w.count(LOST_EN), ow.count(WON_EN), ow.count("split"), ow.count(LOST_EN), word))
        L.append("      effects: %s" % (", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items())) or "-"))
    return L


def route_sign_lines(cells: list) -> list:
    """Per lever the sign of the summed yearly-ratio effect of every pair on the adaptive route (stage 1) against the static route (stage 2): the pairs whose sign reverses are named."""
    L = ["ADAPTIVE AGAINST STATIC, the sign of the pair effect (change of the yearly ratio summed over the eras):"]
    for lever in ("off", "eqvol"):
        ea, es = gate_effects(cells, lever, "adaptive", 1), gate_effects(cells, lever, "static", 2)
        both = sorted(set(ea) & set(es))
        rev = [s for s in both if ea[s] != 0 and es[s] != 0 and sgn(ea[s]) != sgn(es[s])]
        L.append("  %-6s pairs on both routes %d; same sign %d, reversed %d%s" % (lever, len(both), sum(1 for s in both if sgn(ea[s]) == sgn(es[s])), len(rev), (": " + ", ".join("%s %+.3f -> %+.3f" % (s, ea[s], es[s]) for s in rev)) if rev else ""))
    return L


def decision_gate_more(cells: list) -> list:
    """The decision lines the registered rule does not cover: eqvol and the static route.  The registered rule counts 'off' on the adaptive route only; these lines STATE the result per group with the numbers and the null, they design nothing."""
    L = ["DECISION (gate_eras), the groups the registered rule does not cover (it counts 'off' on the adaptive route over 14 cells); the result per group, no search is designed by it:"]
    for lever, route, stage in GATE_GROUPS[1:4]:
        cs = gate_group(cells, lever, route, stage)
        if not cs:
            continue
        w = [c["word"] for c in cs]
        ow = [c["old_word"] for c in cs]
        n, nw = len(cs), ow.count(WON_EN)
        L.append("  %s: %d cells; tie band won %d / tied %d / lost %d; old rule won %d / split %d / lost %d; under the registry's null (p %.2f per cell) P(old-rule won >= %d of %d) = %.4f and P(won <= %d) = %.4f" % (
            group_name(lever, route, stage), n, w.count(WON_EN), w.count(TIED_EN), w.count(LOST_EN), nw, ow.count("split"), ow.count(LOST_EN), NULL_WON_P, nw, n, binom_tail(n, nw, n), nw, binom_tail(n, 0, nw)))
    L += ["  " + x for x in route_sign_lines(cells)]
    return L


def caveat_lines_gate() -> list:
    """The typed caveats of the gate_eras report: its own, not the ones of cap05."""
    return [
        "CAVEATS (each typed: a DEBT with its owning task, or the typed words of a limit of the corpus):",
        "  DEBT %s: the gate family has a history tape for 9 of the 19 legs of T-426.3 (8 on the farm, GBPNZD local only: ship it with t614_farm_hist.py --tapes GBPNZD); the other 10 legs have none, and the census estimate of 114 documents counted 19 legs at the cost of an OUR-tape run each." % OWNER,
        "  DEBT %s: EURUSD and NZDUSD (stages 3 and 4) have a tape on the farm but no parity proof of the pair yet; their controls are noop rows of the plan, to be read next to the local noop documents of logs/t485_hist/t514 before use, and 2 pairs are fewer than the 3 legs leg_or_law needs." % OWNER,
        "  %s: the 14 pair-era cells are 14 price paths of 7 pairs that share currencies and ONE tape per era: a sign test over cells is anti-conservative; the verdict word per pair is leg_or_law, and a count is a reference." % BORDER,
        "  %s: a won / lost count under the old UNBANDED floor-first rule is a coin flip on do-nothing cells: under the registry's null (p %.2f per cell, expected %.1f of 14) P(won <= 3 of 14) = %.2f and P(won >= 8 of 14) = %.2f, so the registered thresholds are asymmetric; the tie band of the yearly ratio is read first." % (
            BORDER, NULL_WON_P, 14 * NULL_WON_P, binom_tail(14, 0, 3), binom_tail(14, 8, 14)),
        "  %s: a backtest does not know restart slippage, and the two routes are two engine paths on the same tape (the static route is the one the live bots trade)." % BORDER]


def render_score_gate(items: list, data: dict, rows: list, old: dict, info: dict) -> str:
    cells = data["cells"]
    L = ["T-619 GATE_ERAS: THE VOLATILITY-GATE FAMILY ON THE HISTORY ERAS - THE CLEAN PAIR, SCORED",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_clean_pairs.py --score gate_eras` from the farm documents logs/t614_farm_pool/{%s,%s,s1d,s1e}, the plan logs/t619/plan_gate_eras.json (sha256 %s) and the old table %s; script md5 %s; "
         "predictions: the block below, written %s BEFORE any job." % (PROV, info["when"], SUB_G, SUB_GS, info["plan_sha"], rel(OLD_GATE_JSON), info["md5"], PRED_STAMP), ""]
    for lever in ("off", "eqvol"):
        L += table_gate(cells, lever, "adaptive", 1, old)
        L.append("")
    stat = [c for c in cells if c["route"] == "static"]
    if stat:
        for lever in ("off", "eqvol"):
            L += table_gate(cells, lever, "static", 2, old)
            L.append("")
    ext = [c for c in cells if c["stage"] in (3, 4)]
    if ext:
        L.append("EXTENSION (EURUSD, NZDUSD: tapes on the farm, no parity proof of the pair yet; their controls are noop rows of the plan, to be read next to the local noop documents of logs/t485_hist/t514 for parity before use):")
        for stage, route in ((3, "adaptive"), (4, "static")):
            for lever in ("off", "eqvol"):
                if gate_group(cells, lever, route, stage):
                    L += table_gate(cells, lever, route, stage, old)
                    L.append("")
    L += gate_group_lines(cells)
    L.append("")
    L.append("LEG OR LAW (scripts/leg_or_law.py; the effect of a pair = the change of the yearly ratio summed over the two eras, material from %.2f points; the pairs of one era share currencies):" % MATERIAL_GATE)
    rows_ll = []
    for lever in ("off", "eqvol"):
        eff = gate_effects(cells, lever)
        if len(eff) >= 3:
            rows_ll.append(LL.judge(eff, material=MATERIAL_GATE, name="gate %s (clean, epochs)" % lever))
        L.append("  %-6s %s" % (lever, ", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items())) or "-"))
    if rows_ll:
        L.append(LL.render(rows_ll))
    L.append("")
    for lever in ("off", "eqvol"):
        L += segments_gate(cells, lever)
        L.append("")
    L.append("PREDICTIONS SCORED BY THEIR TEXT:")
    for it in items:
        L.append("  (%d) %s -- %s" % (it["id"], S1.word(it["hit"], bool(it.get("incomplete"))), it["text"]))
        L.append("      p=%.2f; %s" % (dict((i, p) for i, p, _t in PRED)[it["id"]], it["value"]))
        for a in it["alts"]:
            L.append("      " + a)
    pl, exp, obs = per_pair_gate(cells)
    L.append("PER PAIR (written probabilities that the arm does NOT win in both eras):")
    L += pl
    L.append("  expected %.2f, observed %d over the pair-levers that have both eras" % (exp, obs))
    L.append("")
    L += decision_gate(cells)
    L += decision_gate_more(cells)
    L.append("")
    L += caveat_lines_gate()
    if data["missing"]:
        L.append("")
        L.append("MISSING DOCUMENTS (%d): %s" % (len(data["missing"]), ", ".join("%s %s %s %s" % (r["sym"], r["era"], r["route"], r["lever"]) for r in data["missing"][:12])))
    return "\n".join(L) + "\n"


def cmd_score(env, name: str, write: str = None) -> int:
    old_cap = parse_old_cap(env.read_text(OLD_CAP_REPORT) or "")
    if name == "cap05":
        path = PLAN_PATH % "cap05"
        plan = load_json(path)
        data = collect_cap(env, plan, env.machine, [load_json(p) for p in OTHER_RERUN_PLANS if os.path.exists(p)])
        items = score_cap(data, old_cap, plan)
        info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": S1.file_sha(path)[:12], "md5": script_md5()}
        text = render_score_cap(items, data, plan, old_cap, info)
    elif name == "gate_eras":
        path = PLAN_PATH % "gate_eras"
        rows = S1.load_plan(path)
        data = collect_gate(env, rows)
        items = score_gate(data)
        info = {"when": time.strftime("%d.%m.%Y %H:%M"), "plan_sha": S1.file_sha(path)[:12], "md5": script_md5()}
        text = render_score_gate(items, data, rows, env.old_gate(), info)
    else:
        raise SystemExit("[T-619] unknown plan %r" % name)
    out_path = write or (SCORE_REPORT % name)
    with io.open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== self-test (starts no process, touches no repository file, calls no engine and no farm)

START_EP = int(dt.datetime(2022, 6, 1, tzinfo=dt.timezone.utc).timestamp())
DAY = 86400


def _iso(ep: int) -> str:
    return dt.datetime.fromtimestamp(ep, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _card(profits, fc=None, fm=None, ticks=1000, cfg=None, flags=("--f",), window=None, core=POOL_CORE, fp=None, seconds=500.0, cycles_extra=None):
    """A synthetic card: 49 monthly 'hours' from 2022-06-01, so the cut sits at day 720 (2024-05-21); profits = [(day offset, profit)]; fc / fm = floating_close / floating_min of the long curve (the short curve is flat)."""
    n = 49
    hours = [START_EP + 30 * DAY * i for i in range(n)]
    zero = [0.0] * n
    cyc = [{"close_time": _iso(START_EP + d * DAY), "open_time": _iso(START_EP + d * DAY - 3600), "profit": p, "direction": 1, "closed": True, "levels": 3, "lifetime_hours": 1.0} for d, p in profits]
    cyc += list(cycles_extra or [])
    pay = {"cycles": cyc, "hourly_curves": {"long": {"hour_epoch": hours, "floating_close": list(fc) if fc is not None else list(zero), "floating_min": list(fm) if fm is not None else list(zero), "margin_close": [1.0] * n},
                                            "short": {"hour_epoch": hours, "floating_close": zero, "floating_min": zero, "margin_close": [0.0] * n}},
           "tick_count": ticks, "total_seconds": seconds, "peak_memory_mb": 9000.0, "spread_pad_pips": 0.3, "provenance": {"core_sha256": core + "0" * 56}, "stop_out": {"outcome": {"stopped_out": False}}}
    card = {"study": "s", "key": "k", "symbol": "AUDCAD", "window": list(window or (DATE_FROM, DATE_TO)), "worker_flags": list(flags), "payload": pay}
    if cfg is not None:
        card["config"] = cfg
    if fp is not None:
        card["input_fp"] = fp
    return card


def _fl(a23=0.0, a48=0.0):
    out = [0.0] * 49
    out[23], out[48] = a23, a48
    return out


def _fm(a10=0.0, a40=0.0):
    out = [0.0] * 49
    out[10], out[40] = a10, a40
    return out


def _parent_card(**kw):
    return _card([(100, 100.0), (300, 60.0), (800, 80.0), (1000, 40.0)], _fl(-50.0, -20.0), _fm(-20.0, -30.0), **kw)


def _arm_card(**kw):
    return _card([(100, 70.0), (300, 60.0), (800, 100.0), (1000, 50.0)], _fl(-10.0, -30.0), _fm(-25.0, -15.0), **kw)


def _stub_machine(legs, capital):
    leg = legs["X"]
    need = max(1.0, -min([h[1] for h in leg["hours"]] or [0.0]))
    return {"alive": 1 if capital >= need else 0}


def _approx(a, b, rel=0.02):
    return abs(a - b) <= rel * max(1.0, abs(a), abs(b))


def _t_blocks(check, near) -> None:
    check(block_label("2022-06-30T23:59:59") == "2022H1" and block_label("2022-07-01T00:00:00") == "2022H2" and block_label("2024-12-31T10:00:00.5") == "2024H2" and block_label("2025-01-01") == "2025H1", "block_label: the half-year edges")
    cy = [{"close_time": "2022-09-01T10:00:00.123", "profit": 5.0, "closed": True}, {"close_time": "2022-09-02T10:00:00", "profit": 7.0, "closed": False}, {"close_time": "", "profit": 1.0}, {"close_time": "2022-09-03T10:00:00", "profit": None},
          {"close_time": "2022-09-04T10:00:00", "profit": 2.5}]
    check(closed_pairs(cy) == [("2022-09-01T10:00:00", 5.0), ("2022-09-04T10:00:00", 2.5)], "closed_pairs: open, timeless and profitless cycles dropped, the time cut to the second, a missing 'closed' flag is closed")
    a = [("2022-09-01T00:00:00", 10.0), ("2023-02-01T00:00:00", 4.0), ("2023-08-01T00:00:00", 6.0)]
    p = [("2022-09-01T00:00:00", 3.0), ("2023-02-01T00:00:00", 9.0)]
    d = block_deltas(a, p)
    check(d == {"2022H2": 7.0, "2023H1": -5.0, "2023H2": 6.0}, "block_deltas: arm minus parent per half-year")
    d2 = block_deltas(a, p, lo="2023-02-01T00:00:00", hi="2023-08-01T00:00:00")
    check(d2 == {"2023H1": -5.0}, "block_deltas: the lower edge is inside, the upper edge is outside")
    check(block_deltas([], []) == {}, "block_deltas: empty")
    check(fewest_blocks({"a": 10.0, "b": 6.0, "c": -2.0, "d": 1.0}) == (1, 10.0, 15.0), "fewest_blocks: one block of 10 reaches half of 15")
    check(fewest_blocks({"a": 3.0, "b": 3.0, "c": 3.0, "d": 3.0})[0] == 2, "fewest_blocks: four equal blocks, two reach half (a threshold met to nine digits is met)")
    check(fewest_blocks({"a": -10.0, "b": -6.0, "c": 2.0}) == (1, -10.0, -14.0), "fewest_blocks: a negative total is counted in its own direction")
    check(fewest_blocks({"a": 1.0, "b": -1.0}) == (0, 0.0, 0.0) and fewest_blocks({}) == (0, 0.0, 0.0), "fewest_blocks: a zero total has no blocks")
    check(fewest_blocks({"a": 4.0, "b": 4.0, "c": -6.0}) == (1, 4.0, 2.0), "fewest_blocks: a block against the effect is never counted toward the share (total 2, one block of 4 reaches half)")
    check(near(first_block_share({"2022H1": 3.0, "2022H2": 9.0}, "2022H1"), 0.25) and first_block_share({"a": 1.0, "b": -1.0}, "a") is None and near(first_block_share({"a": 2.0}, "zz"), 0.0), "first_block_share: a quarter, none for a zero total, zero for an absent block")


def _t_cards(check, near) -> None:
    par = _parent_card()
    h = floor_halves(par, "sell")
    check(h is not None and near(h["a"]["income"], 110.0) and near(h["b"]["income"], 150.0), "floor_halves: NAV income of the halves (closed plus the floating at the cut / the change of it)")
    check(near(h["a"]["closed"], 160.0) and near(h["b"]["closed"], 120.0) and near(h["a"]["mark"], -50.0) and near(h["b"]["mark"], 30.0), "floor_halves: closed profit and end mark apart (160 / -50 and 120 / +30)")
    check(near(h["a"]["floor"], 20.0) and near(h["b"]["floor"], 30.0) and near(h["a"]["ipf"], 5.5) and near(h["b"]["ipf"], 5.0) and h["a"]["trades"] == 2 and h["b"]["trades"] == 2, "floor_halves: floor, income per floor and trades per half")
    ref = SD.halves_of(par, "sell")
    check(all(near(ref[x][k], h[x][k]) for x in ("a", "b") for k in ("income", "floor", "trades", "ipf")) and ref["mid"] == h["mid"], "floor_halves: income, floor, trades and ratio are exactly t274_side_doctor.halves_of's")
    check(h["mid"] == _iso(START_EP + 720 * DAY), "floor_halves: the cut is the middle of the hourly curves")
    check(floor_halves({"payload": {"cycles": [], "hourly_curves": {}}}, "sell") is None, "floor_halves: no curve, no halves")
    pg = piggy_halves(par, _stub_machine)
    check(pg is not None and near(pg["a"]["income"], 110.0) and near(pg["b"]["income"], 150.0) and near(pg["a"]["closed"], 160.0) and near(pg["b"]["closed"], 120.0) and near(pg["a"]["mark"], -50.0) and near(pg["b"]["mark"], 30.0), "piggy_halves: the same income split in two parts as the floor reading")
    check(_approx(pg["a"]["capital"], 50.0, 0.02) and _approx(pg["b"]["capital"], 20.0, 0.03) and _approx(pg["a"]["ipc"], 2.2) and _approx(pg["b"]["ipc"], 7.5, 0.03) and pg["a"]["trades"] == 2, "piggy_halves: the capital the machine needs (stubbed: the worst floating) and income per capital, 2.2 and 7.5")
    check(pg["mid_epoch"] == START_EP + 720 * DAY, "piggy_halves: the cut epoch")
    check(piggy_halves({"payload": {"cycles": [], "hourly_curves": {}}}, _stub_machine) is None, "piggy_halves: no hours, no halves")
    check((word_of(1.004, 1.0), word_of(1.002, 1.0), word_of(0.996, 1.0), word_of(1.0, 1.0)) == ("won", "tied", "lost", "tied"), "word_of: the T-449 band of 0.27 percent, in English")
    check(WORD_EN == {WON: "won", TIED: "tied", LOST: "lost"} and len({WON, TIED, LOST}) == 3, "the three words of t354_short_ladder.word map to won / tied / lost")
    check((half_of_dir("fwd"), half_of_dir("back")) == ("b", "a"), "half_of_dir: forward judges B, back judges A")
    arm = _arm_card()
    cs = make_cells("AUDCAD", "sell", "champ", ["back", "fwd"], "pool_x", par, arm, _stub_machine, {"par_src": "pool"})
    a, b = cs[0], cs[1]
    check(a["judged"] == "a" and b["judged"] == "b" and a["dir"] == "back" and b["dir"] == "fwd" and a["valid"] and b["valid"] and a["par_src"] == "pool" and a["tier"] == "champ" and a["parent"] == "pool_x", "make_cells: one cell per direction, the judged half, the extra fields")
    check(near(a["p_income"], 110.0) and near(a["a_income"], 120.0) and near(a["d_closed"], -30.0) and near(a["d_mark"], 40.0) and near(b["d_closed"], 30.0) and near(b["d_mark"], -50.0), "make_cells: income as a DIFFERENCE in closed profit and end mark (-30 / +40 on A, +30 / -50 on B)")
    check(near(a["a_income"] - a["p_income"], a["d_closed"] + a["d_mark"]) and near(b["a_income"] - b["p_income"], b["d_closed"] + b["d_mark"]), "make_cells: the two differences add up to the income difference")
    check(near(a["p_floor"], 20.0) and near(a["a_floor"], 25.0) and near(b["p_floor"], 30.0) and near(b["a_floor"], 15.0) and (a["p_trades"], a["a_trades"], b["p_trades"], b["a_trades"]) == (2, 2, 2, 2), "make_cells: floor and trades columns")
    check(near(a["p_ipf"], 5.5) and near(a["a_ipf"], 4.8) and a["word_ipf"] == "lost" and near(b["a_ipf"], 130.0 / 15.0) and b["word_ipf"] == "won", "make_cells: the half-floor reading (5.5 -> 4.8 lost on A, 5.0 -> 8.67 won on B)")
    check(any(x.startswith("  DEBT T-619: the capital and the end mark of every cell come from the HOURLY curve") and "ESTIMATE" in x for x in caveat_lines()), "caveat_lines: the swap omitted by the hourly curve is a typed DEBT with its owner, the 16229 is called an estimate")
    check(_approx(a["p_ipc"], 2.2) and _approx(a["a_ipc"], 12.0, 0.03) and a["word"] == "won" and _approx(b["p_ipc"], 7.5, 0.03) and _approx(b["a_ipc"], 130.0 / 30.0, 0.03) and b["word"] == "lost", "make_cells: the piggy reading (2.2 -> 12 won on A, 7.5 -> 4.33 lost on B): the two readings can disagree")
    check(a["blocks"] == {"2022H2": -30.0, "2023H1": 0.0} and b["blocks"] == {"2024H2": 20.0, "2025H1": 10.0}, "make_cells: the closed-profit effect by half-year block of the judged half only")
    check(near(d_ipc(a), a["a_ipc"] - a["p_ipc"]) and near(rel_effect(a), 100.0 * (a["a_ipc"] - a["p_ipc"]) / a["p_ipc"]), "d_ipc and rel_effect: arm minus parent, and in percent of the parent")
    # the card's own liquidation beside the hourly end mark (28.10 fix, item 3)
    import copy as _copy
    parl, arml = _copy.deepcopy(par), _copy.deepcopy(arm)
    parl["payload"]["metrics"] = {"net_profit": 280.0, "open_cycle_floating": -20.5, "net_profit_liquidation": 259.5}
    arml["payload"]["metrics"] = {"net_profit": 280.0, "open_cycle_floating": -34.0, "net_profit_liquidation": 246.0}
    check(liq_of(parl) == {"closed": 280.0, "open": -20.5, "liq": 259.5} and liq_of(par) is None and liq_of({"payload": {"metrics": {"net_profit": 1.0}}}) is None, "liq_of: closed, open and liquidation from the metrics; None without them")
    la, lb = make_cells("AUDCAD", "sell", "champ", ["back", "fwd"], "pool_x", parl, arml, _stub_machine)
    check(near(la["p_run"], la["p_income"] + lb["p_income"]) and near(la["a_run"], la["a_income"] + lb["a_income"]) and near(la["p_run"], lb["p_run"]) and near(la["p_run"], 260.0) and near(la["a_run"], 250.0), "make_cells: the whole-run hourly NAV income is the two halves added (closed by close time + the hourly end floating): 260 and 250: %s %s" % (la["p_run"], la["a_run"]))
    check(near(la["p_liq"], 259.5) and near(la["a_liq"], 246.0) and near(la["p_open"], -20.5) and near(la["a_open"], -34.0) and a["p_liq"] is None and a["a_liq"] is None, "make_cells: the card liquidation is kept per parent and arm, None when the cards have no metrics")
    tl = chr(10).join(table_liq([la, lb]))
    check("TABLE 3" in tl and "-0.5 /" in tl and "-4.0" in tl and "same way in 2 of 2" in tl and "yes" in tl, "table_liq: the gap (card minus hourly) of the parent and the arm and the same-way count: %s" % tl[-200:])
    opp = dict(la, a_liq=270.0)
    to = chr(10).join(table_liq([opp]))
    check(" NO" in to and "same way in 0 of 1" in to, "table_liq: a cell whose card liquidation moves against the hourly income says NO")
    tn = chr(10).join(table_liq([a]))
    check("no liquidation metric" in tn and "same way in 0 of 0" in tn, "table_liq: a cell without card metrics says so and is not counted")
    zero = dict(a, p_ipc=0.0)
    check(rel_effect(zero) is None, "rel_effect: a zero parent has no percent")
    neg = dict(a, p_ipc=-2.0, a_ipc=-1.0)
    check(near(rel_effect(neg), 50.0), "rel_effect: a negative parent is divided by its absolute value (an improvement is positive)")
    nocurve = _copy.deepcopy(par)
    nocurve["payload"]["hourly_curves"] = {}
    nc = make_cells("AUDCAD", "sell", "champ", ["fwd"], "p", nocurve, arm, _stub_machine)[0]
    nc2 = make_cells("AUDCAD", "sell", "champ", ["fwd"], "p", par, _copy.deepcopy(dict(arm, payload=dict(arm["payload"], hourly_curves={}))), _stub_machine)[0]
    check(not nc["valid"] and "no hourly curve" in nc["why"] and not nc2["valid"] and "no hourly curve" in nc2["why"], "make_cells: a card without an hourly curve, parent OR arm, makes the cell invalid (the guard is an AND of four, not an OR)")
    bad = make_cells("AUDCAD", "sell", "champ", ["fwd"], "p", par, _arm_card(ticks=999), _stub_machine)[0]
    check(not bad["valid"] and "tape" in bad["why"], "make_cells: another tick count makes the cell invalid with a reason")
    cut_ = _card([(100, 1.0)], _fl(0, 0), _fm())
    cut_["payload"]["hourly_curves"]["long"]["hour_epoch"] = [e + 7 * DAY for e in cut_["payload"]["hourly_curves"]["long"]["hour_epoch"]]
    cut_["payload"]["hourly_curves"]["short"]["hour_epoch"] = list(cut_["payload"]["hourly_curves"]["long"]["hour_epoch"])
    bad2 = make_cells("AUDCAD", "sell", "champ", ["fwd"], "p", par, cut_, _stub_machine)[0]
    check(not bad2["valid"] and "cut" in bad2["why"], "make_cells: another cut makes the cell invalid")
    flat = {"payload": {"cycles": [], "hourly_curves": {}, "tick_count": 1}}
    bad3 = make_cells("AUDCAD", "sell", "champ", ["fwd", "back"], "p", flat, flat, _stub_machine)
    check(len(bad3) == 2 and not bad3[0]["valid"] and "curve" in bad3[0]["why"], "make_cells: a card without a curve gives invalid cells")


def _prow(name, a, b, ok=True, sec=500.0, mem=9000.0):
    return {"name": name, "a": {"ipf": a, "income": a, "closed": a, "mark": 0.0, "floor": 1.0, "trades": 1}, "b": {"ipf": b, "income": b, "closed": b, "mark": 0.0, "floor": 1.0, "trades": 1}, "mid": "m", "pass": ok, "sec": sec, "mem": mem,
            "core": POOL_CORE, "cap": [10.0, 10.0]}


def _pool(passers=4):
    rows = [_prow("pool_champ", 9.0, 9.0)]
    for i in range(1, 9):
        rows.append(_prow("pool_%02d" % i, float(i), float(9 - i), ok=i <= passers))
    return rows


def _t_select(check, near) -> None:
    sel = select_leg("AUDCAD", _pool(4), "pool_champ")
    check(sel["gate_on"] and sel["n_gated"] == 4 and sel["n_use"] == 4 and sel["n_rivals"] == 8 and sel["n_pool"] == 9, "select_leg: four passers of eight rivals switch the gate on and the choice is among the passers")
    check(sel["picks"] == {"champ_fwd": "pool_04", "champ_back": "pool_01"}, "select_leg: champion_A forward = best on A among passers, back = best on B (the champion with the best of both is never a rival)")
    check(sel["pick_src"] == {"champ_fwd": 4.0, "champ_back": 8.0} and sel["pick_dst"] == {"champ_fwd": 5.0, "champ_back": 1.0}, "select_leg: the source and the judged value of each pick")
    check(sel["champion_ipf"] == {"a": 9.0, "b": 9.0}, "select_leg: the champion's own numbers are kept")
    ex = RS.signal([1.0, 2.0, 3.0, 4.0], [8.0, 7.0, 6.0, 5.0], "AUDCAD")
    check(sel["precheck"]["rho"] == ex["rho"] == -1.0 and sel["precheck"]["allowed"] is False and sel["precheck"]["verdict"] == ex["verdict"], "select_leg: the pre-check is computed on the very set the choice is made from (the four passers)")
    allr = RS.signal([r["a"]["ipf"] for r in _pool(4)], [r["b"]["ipf"] for r in _pool(4)], "x")
    check(sel["precheck_all"]["rho"] == allr["rho"], "select_leg: the whole-pool pre-check is kept beside it")
    check(set(sel["rand"]).isdisjoint(set(sel["picks"].values())) and "pool_champ" not in sel["rand"] and set(sel["rand"]) <= {"pool_02", "pool_03"}, "select_leg: random parents come from the rival set minus the picks")
    check(len(sel["rand"]) == 2 and sel["rand"] == ["pool_02", "pool_03"], "select_leg: only two candidates are left, so two parents (min of k and the candidates), sorted")
    s2 = select_leg("AUDCAD", _pool(2), "pool_champ")
    check(not s2["gate_on"] and s2["n_gated"] == 2 and s2["n_use"] == 8, "select_leg: two passers are not enough (GATE_MIN %d): ungated choice among all rivals" % GATE_MIN)
    check(s2["picks"] == {"champ_fwd": "pool_08", "champ_back": "pool_01"}, "select_leg: ungated picks are the best on each half among all rivals")
    check(len(s2["rand"]) == RAND_K and set(s2["rand"]).isdisjoint({"pool_08", "pool_01", "pool_champ"}) and s2["rand"] == sorted(s2["rand"]), "select_leg: RAND_K random parents (sorted) when enough candidates are left")
    check(len(select_leg("AUDCAD", _pool(2), "pool_champ", 3)["rand"]) == 3 and select_leg("AUDCAD", _pool(2), "pool_champ", 0)["rand"] == [], "select_leg: k is a parameter")
    check(select_leg("AUDCAD", _pool(2), "pool_champ")["rand"] == s2["rand"], "select_leg: deterministic")
    other = select_leg("EURCHF", _pool(2), "pool_champ")["rand"]
    seeds = {tuple(select_leg(s, _pool(2), "pool_champ")["rand"]) for s in ("AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD")}
    check(len(seeds) > 1 and other == sorted(other), "select_leg: the seed depends on the leg")
    rows = _pool(4)
    rows.append(_prow("pool_09", 4.0, 0.0, ok=True))
    s3 = select_leg("AUDCAD", rows, "pool_champ")
    check(s3["picks"]["champ_fwd"] == "pool_04", "select_leg: equal values go to the first card in name order")
    try:
        select_leg("AUDCAD", [_prow("pool_champ", 1.0, 1.0)], "pool_champ")
        check(False, "select_leg: no rival must raise")
    except ValueError:
        check(True, "")
    s4 = select_leg("AUDCAD", _pool(4), "pool_nochamp")
    check(s4["champion_ipf"] is None and s4["n_rivals"] == 9, "select_leg: a champion that is not in the pool leaves nine rivals and no champion numbers")
    check(signal_summary({"n": 3, "rho": 0.5, "extra": 1, "allowed": True}) == {"n": 3, "rho": 0.5, "spread": None, "drift": None, "ratio": None, "verdict": None, "allowed": True}, "signal_summary: only the fields the plan keeps")
    check(core_of_card(_card([], core="41c36b9f")) == "41c36b9f" and core_of_card({}) == "" and core_of_card(None) == "", "core_of_card")
    check((fp_state_of({"input_fp": "x"}, "x"), fp_state_of({"input_fp": "x"}, "y"), fp_state_of({}, "x"), fp_state_of(None, "x")) == ("match", "mismatch", "unknown", "unknown"), "fp_state_of: match, mismatch, unknown")
    check(arm_key("pool_7c62bd32") == "c05_7c62bd32" and arm_key("pool_7c62bd32", "rr") == "rr_7c62bd32", "arm_key")
    check(os.path.basename(arm_catalog_of(os.path.join("x", "run_catalog", "T274_POOL_SELL_AUDCAD_PAD0p30"))) == "T619_CAP05_SELL_AUDCAD_PAD0p30", "arm_catalog_of: a new catalog under the same directory")
    try:
        arm_catalog_of("run_catalog/T215_CHAMPIONS")
        check(False, "arm_catalog_of: a non-pool catalog must raise")
    except ValueError:
        check(True, "")


def _toy_cfg(cap=12.0, **kw):
    cfg = D._toy(cap=cap, **kw)
    cfg["spread_pad_pips"] = 0.3
    cfg["symbol"] = "AUDCAD"
    return cfg


def _t_cap_plan(check, near) -> None:
    c = _toy_cfg(13.18)
    c["max_lot_base_sell"] = 9.94
    p = cap_patch(c)
    check(p == {"max_lot_base_buy": 6.59, "max_lot_base_sell": 4.97}, "cap_patch: both caps x0.5")
    check(cap_patch(dict(c, max_lot_base_sell=8.725)) == {"max_lot_base_buy": 6.59, "max_lot_base_sell": 4.3625}, "cap_patch: four decimals")
    check(cap_patch(dict(c, max_lot_base_sell=0)) == {"max_lot_base_buy": 6.59} and cap_patch({"lots_base_buy": 0.01}) == {}, "cap_patch: a side whose cap is 0 or missing is left alone, no cap no patch")
    check(cap_patch(c, 0.25) == {"max_lot_base_buy": 3.295, "max_lot_base_sell": 2.485}, "cap_patch: another dose")
    b = bite_of(_toy_cfg(12.0), dict(_toy_cfg(12.0), **cap_patch(_toy_cfg(12.0))))
    check(b["knee"] is not None and 0.0 < b["share"] <= 1.0, "bite_of: a cap that binds changes the ladder at some factors")
    b0 = bite_of(_toy_cfg(1000.0, n=3), dict(_toy_cfg(1000.0, n=3), **cap_patch(_toy_cfg(1000.0, n=3))))
    check(b0["knee"] is None and b0["share"] == 0.0, "bite_of: a cap that never binds cannot differ")
    sel = select_leg("AUDCAD", _pool(2), "pool_champ")
    by = dict((r["name"], r) for r in _pool(2))
    rows = cap_rows(sel, "sell", os.path.join(ROOT, "run_catalog", "T274_POOL_SELL_AUDCAD_PAD0p30"), lambda p: _toy_cfg(12.0), by)
    st = dict(((r["stage"], r["tier"]), 0) for r in rows)
    check(len(rows) == 2 + RAND_K + 2 and [r["stage"] for r in rows] == [1, 1] + [2] * RAND_K + [3, 3], "cap_rows: two CHAMP arms (stage 1), RAND_K RAND arms (stage 2), two re-runs (stage 3), in that order")
    champ = [r for r in rows if r["tier"] == "champ"]
    check(sorted(r["parent"] for r in champ) == ["pool_01", "pool_08"] and [r["dirs"] for r in champ] == [["back"], ["fwd"]] or [r["dirs"] for r in champ] == [["fwd"], ["back"]], "cap_rows: each CHAMP parent carries its direction")
    check(all(r["dirs"] == ["fwd", "back"] for r in rows if r["tier"] == "rand") and all(r["dirs"] == [] and r["patch"] == {} for r in rows if r["tier"] == "rerun"), "cap_rows: RAND parents are judged on both halves, re-runs have no patch")
    check(all(r["arm"] == arm_key(r["parent"], "rr" if r["tier"] == "rerun" else "c05") and r["catalog"] == "run_catalog/T619_CAP05_SELL_AUDCAD_PAD0p30" and r["pool_catalog"] == "run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30" for r in rows), "cap_rows: keys and catalogs")
    check(all(r["patch"] == {"max_lot_base_buy": 6.0, "max_lot_base_sell": 6.0} and r["parent_values"] == {"max_lot_base_buy": 12.0, "max_lot_base_sell": 12.0} for r in rows if r["tier"] != "rerun"), "cap_rows: the patch and the parent's own values")
    check(all(r["est_s"] == 500.0 and r["est_mb"] == 9000.0 for r in rows), "cap_rows: the parent's run seconds and memory are the estimates")
    same = cap_rows(select_leg("AUDCAD", _pool(4), "pool_champ"), "sell", "x/T274_POOL_SELL_AUDCAD_PAD0p30", lambda p: _toy_cfg(12.0), dict((r["name"], r) for r in _pool(4)))
    check(len([r for r in same if r["tier"] == "champ"]) == 2, "cap_rows: two different CHAMP parents")
    one = {"sym": "AUDCAD", "picks": {"champ_fwd": "pool_03", "champ_back": "pool_03"}, "rand": []}
    r1 = cap_rows(one, "sell", "x/T274_POOL_SELL_AUDCAD_PAD0p30", lambda p: _toy_cfg(12.0), {})
    check(len(r1) == 2 and r1[0]["dirs"] == ["fwd", "back"] and r1[0]["tier"] == "champ" and r1[1]["tier"] == "rerun", "cap_rows: one parent picked in both directions is ONE run judged on both halves, with one re-run")
    check(r1[0]["est_s"] is None, "cap_rows: no pool row, no estimate")
    plan = {"rows": [{"stage": 1, "tier": "champ"}, {"stage": 1, "tier": "champ"}, {"stage": 3, "tier": "rerun"}]}
    check(plan_counts(plan) == "stage 1 champ 2, stage 3 rerun 1 = 3 jobs", "plan_counts")


def _fp_of(sym, cfg, flags):
    return "fp:" + hashlib.md5((sym + json.dumps(cfg, sort_keys=True, default=str) + "|".join(flags)).encode("utf-8")).hexdigest()[:12]


def _env_cap(cap=12.0, mem=100.0, core=EXPECT_CORE, rc=0, fail_keys=(), problems=None, knees=8):
    """An Env for the cap05 tests: five-leg pools of _pool(2), a toy config for every parent, arm cards in a dict, a dispatch that writes fake cards, a farm that never exists."""
    S = {"cards": {}, "dispatch": [], "stamp": [], "out": [], "mem": mem, "core": core, "rc": rc, "fail": set(fail_keys), "cap": cap, "knees": knees}
    flags = ["--f"]
    pools = {}

    def pool_rows(sym, side):
        return _pool(2)

    def parent_card(sym, side, name):
        return _parent_card(cfg=_toy_cfg(S["cap"], n=S["knees"]), flags=flags)

    def arm_card(cat, key):
        return S["cards"].get((cat, key))

    def dispatch(sym, side, catalog, jobs, log=None):
        S["dispatch"].append((sym, side, rel(catalog), sorted(jobs)))
        bad = {}
        for k, cfg in jobs.items():
            if "%s:%s" % (sym, k) in S["fail"]:
                bad[k] = "boom"
                continue
            S["cards"][(rel(catalog), k)] = (_parent_card if k.startswith("rr_") else _arm_card)(core=EXPECT_CORE, fp=_fp_of(sym, cfg, flags), flags=flags)
        return {}, bad

    def stamp(catalog, key, cfg, sym):
        S["stamp"].append((rel(catalog), key))
        c = S["cards"].get((rel(catalog), key))
        if c is not None:
            c["config"] = dict(cfg)
        return ""

    def wait(farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None):
        return S["mem"] >= min_gb, S["mem"]
    env = Env(out=S["out"].append, flags_fn=lambda: flags, fp_fn=lambda sym, cfg, fl: _fp_of(sym, cfg, fl), local_core=lambda: S["core"], dispatch=dispatch, stamp=stamp, check_code=lambda farm=None: S["rc"], wait_for_memory=wait,
              problems=problems or (lambda sym, cfg: []), pool_rows=pool_rows, champion_key=lambda sym: "pool_champ", pool_catalog=lambda sym: os.path.join(ROOT, "run_catalog", "T274_POOL_%s_%s_PAD0p30" % (SIDE_OF[sym].upper(), sym)),
              parent_card=parent_card, parent_config=lambda sym, side, name: config_of({"config": _toy_cfg(S["cap"], n=S["knees"])}), arm_card=arm_card, farm=object(), sleep=lambda s: None, machine=_stub_machine,
              slot_fn=lambda sym: 12500.0)
    return env, S


def _probs(rep) -> str:
    return " | ".join(rep["problems"])


def _t_lint_cap(check, near) -> None:
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD", "EURCHF"))
    check(plan["name"] == "cap05" and plan["schema"] == SCHEMA and plan["window"] == [DATE_FROM, DATE_TO] and plan["k"] == CAP_K and plan["flags"] == ["--f"] and plan["pool_core"] == POOL_CORE and plan["core_expected"] == EXPECT_CORE, "build_cap_plan: the header")
    check(sorted(plan["legs"]) == ["AUDCAD", "EURCHF"] and plan["legs"]["AUDCAD"]["side"] == "sell" and plan["legs"]["EURCHF"]["picks"] == {"champ_fwd": "pool_08", "champ_back": "pool_01"} and len(plan["rows"]) == 2 * (2 + RAND_K + 2), "build_cap_plan: two legs of nine rows (2 CHAMP + 5 RAND + 2 re-runs)")
    rep = lint_cap(plan, env)
    check(rep["problems"] == [] and rep["n"] == 18 and any("legs not in the plan" in n for n in rep["notes"]), "lint_cap: a clean plan has no problem and says which legs it lacks")

    def mut(fn):
        p = json.loads(json.dumps(plan))
        fn(p)
        return lint_cap(p, env)
    check("not a cap05 plan" in _probs(mut(lambda p: p.update(name="gate"))) and mut(lambda p: p.update(schema=9))["n"] == 0, "lint_cap: a foreign plan stops at once")
    check("window" in _probs(mut(lambda p: p.update(window=["2022-06-01", "2026-07-15"]))), "lint_cap: another window is a problem")
    check("dose" in _probs(mut(lambda p: p.update(k=0.75))), "lint_cap: another dose is a problem")
    check("flags differ" in _probs(mut(lambda p: p.update(flags=["--g"]))), "lint_cap: other worker flags are a problem")
    check("lacks" in _probs(mut(lambda p: p["rows"][0].pop("patch"))), "lint_cap: a row without a field")
    check("outside the pool legs" in _probs(mut(lambda p: p["rows"][0].update(sym="GBPJPY"))), "lint_cap: a leg outside the pool legs")
    check("outside the design" in _probs(mut(lambda p: p["rows"][0].update(stage=3))), "lint_cap: a CHAMP arm in stage 3")
    check("outside the design" in _probs(mut(lambda p: p["rows"][-1].update(stage=1))), "lint_cap: a re-run in stage 1")
    check("outside the design" in _probs(mut(lambda p: p["rows"][0].update(tier="weird"))), "lint_cap: an unknown tier")
    check("duplicate card key" in _probs(mut(lambda p: p["rows"][1].update(arm=p["rows"][0]["arm"], parent=p["rows"][0]["parent"]))), "lint_cap: a duplicate card key")
    check("not the arm catalog" in _probs(mut(lambda p: p["rows"][0].update(catalog="run_catalog/T274_POOL_SELL_AUDCAD_PAD0p30"))), "lint_cap: the arm may not be written into the pool catalog")
    check("card key is not" in _probs(mut(lambda p: p["rows"][0].update(arm="c05_zzzz"))), "lint_cap: the key must name the parent")
    envn = Env(**dict(env.__dict__, parent_card=lambda sym, side, name: None))
    check("missing or carries no config" in _probs(lint_cap(plan, envn)), "lint_cap: a parent card that is missing")
    envw = Env(**dict(env.__dict__, parent_card=lambda sym, side, name: _parent_card(cfg=_toy_cfg(12.0), flags=["--f"], window=("2022-06-01", "2026-07-15"))))
    check("the parent ran on" in _probs(lint_cap(plan, envw)), "lint_cap: a parent that ran on another window")
    envf = Env(**dict(env.__dict__, parent_card=lambda sym, side, name: _parent_card(cfg=_toy_cfg(12.0), flags=["--other"])))
    check("worker flags differ" in _probs(lint_cap(plan, envf)), "lint_cap: a parent with other worker flags")
    envp = Env(**dict(env.__dict__, parent_card=lambda sym, side, name: _parent_card(cfg=dict(_toy_cfg(12.0), spread_pad_pips=0.0), flags=["--f"])))
    check("pad" in _probs(lint_cap(plan, envp)), "lint_cap: the book pad of the config must be the payload's")
    envc = Env(**dict(env.__dict__, parent_card=lambda sym, side, name: _parent_card(cfg=_toy_cfg(12.0), flags=["--f"], core="deadbeef")))
    repc = lint_cap(plan, envc)
    check(any("core deadbeef" in n for n in repc["notes"]) and not repc["problems"], "lint_cap: a parent on another core is a note, not a problem")
    check("not the cap patch" in _probs(mut(lambda p: p["rows"][0]["patch"].update(max_lot_base_buy=7.0))), "lint_cap: a patch that is not 0.5 x the parent's")
    check("touches a field" in _probs(mut(lambda p: p["rows"][0]["patch"].update(lots_base_buy=0.5))), "lint_cap: a patch with a field that is not a cap field")
    env_nc, _s_nc = _env_cap(cap=0.0)
    plan_nc = build_cap_plan(env_nc, legs=("AUDCAD",))
    check("patch is empty" in _probs(lint_cap(plan_nc, env_nc)) and all(r["patch"] == {} for r in plan_nc["rows"]), "lint_cap: a parent without a cap gives an empty arm patch, the arm is its parent")
    check("not the cap patch" in _probs(mut(lambda p: p["rows"][-1].update(patch={"max_lot_base_buy": 6.0}))), "lint_cap: a re-run with a patch")
    seen_cfgs = []
    envv = Env(**dict(env.__dict__, problems=lambda sym, cfg: seen_cfgs.append(cfg) or ["stop above cap"]))
    check("validate(): stop above cap" in _probs(lint_cap(plan, envv)) and seen_cfgs and all("symbol" not in c for c in seen_cfgs), "lint_cap: validate() of the engine is asked, on the config without the symbol")

    def boom(sym, cfg, fl):
        raise RuntimeError("no fp")
    envb = Env(**dict(env.__dict__, fp_fn=boom))
    check("fingerprint of the job cannot be computed" in _probs(lint_cap(plan, envb)), "lint_cap: a fingerprint that cannot be computed")
    envs = Env(**dict(env.__dict__, fp_fn=lambda sym, cfg, fl: 7))
    check("fingerprint is not a string" in _probs(lint_cap(plan, envs)), "lint_cap: a fingerprint that is not a string")
    envr = Env(**dict(env.__dict__, pool_rows=lambda sym, side: _pool(4)))
    check("rebuild the plan" in _probs(lint_cap(plan, envr)), "lint_cap: the pool changed since the plan: the selection differs")
    check("not the selection's" in _probs(mut(lambda p: p.update(rows=[r for r in p["rows"] if not (r["sym"] == "AUDCAD" and r["tier"] == "rand")]))), "lint_cap: the parents of the rows are not the selection's when a RAND row is missing")
    check("outside the pool legs" in _probs(mut(lambda p: p["legs"].update(GBPJPY=dict(p["legs"]["AUDCAD"])))), "lint_cap: a leg record outside the pool legs")
    env0, _s0 = _env_cap(cap=1000.0, knees=3)
    plan0 = build_cap_plan(env0, legs=("AUDCAD",))
    rep0 = lint_cap(plan0, env0)
    check(not rep0["problems"] and any("cannot differ" in n for n in rep0["notes"]), "lint_cap: an arm whose cap never binds is a note (it cannot differ), not a problem")
    rows_by_parent = dict((r["parent"], r) for r in plan["rows"] if r["sym"] == "AUDCAD" and r["tier"] != "rerun")
    check(all(r["knee"] is not None and 0.0 < r["bite"] <= 1.0 for r in rows_by_parent.values()), "build_cap_plan: every arm of the toy ladder bites")
    check(all(abs(sum(1 for r in plan["rows"] if r["sym"] == "AUDCAD" and r["stage"] == s) - n) == 0 for s, n in ((1, 2), (2, RAND_K), (3, 2))), "build_cap_plan: 2 / RAND_K / 2 rows per stage and leg")


def _t_cost(check, near) -> None:
    plan = {"rows": [{"stage": 1, "sym": "AUDCAD", "est_s": 600.0}, {"stage": 1, "sym": "AUDCAD", "est_s": 300.0}, {"stage": 1, "sym": "EURCHF", "est_s": 400.0}, {"stage": 2, "sym": "AUDCAD", "est_s": 100.0}]}
    c = cap_cost(plan, lambda sym: 12500.0)
    check([x["stage"] for x in c] == [1, 2] and c[0]["jobs"] == 3 and near(c[0]["worker_s"], 1300.0) and near(c[0]["longest_s"], 600.0), "cap_cost: jobs, worker-seconds and the longest job per stage")
    check(near(c[0]["wall_s"], 600.0 + 400.0) and c[0]["fleet"] == 10 and near(c[0]["price_mb"], 12500.0), "cap_cost: legs one after the other, each at the larger of its longest job and its worker-seconds over the fleet")
    asked = []
    cap_cost({"rows": [{"stage": 1, "sym": "AUDCAD", "est_s": 1.0}, {"stage": 2, "sym": "AUDCAD", "est_s": 1.0}, {"stage": 2, "sym": "EURCHF", "est_s": 1.0}]}, lambda sym: asked.append(sym) or 12500.0)
    check(asked == ["AUDCAD", "EURCHF"], "cap_cost: the price of a leg is asked once, whatever the number of stages")
    c2 = cap_cost({"rows": [{"stage": 1, "sym": "AUDCAD", "est_s": 100.0}] * 40}, lambda sym: 40000.0)
    check(c2[0]["fleet"] == 4 and near(c2[0]["wall_s"], 40 * 100.0 / 4), "cap_cost: a dear job (40 GB) leaves a fleet of 4 by memory and the wall time follows the worker-seconds")
    check(fleet_by_memory(12500.0) == 10 and fleet_by_memory(12500.0, cap=20) == 13 and fleet_by_memory(30000.0, 100.0) == 2 and fleet_by_memory(10 ** 9) == 0, "fleet_by_memory: the memory arithmetic with the 20 GB reserve and the cap")
    rows = [{"stage": 1, "era": "early", "sym": "A", "route": "adaptive"}] * 12 + [{"stage": 1, "era": "mid", "sym": "A", "route": "adaptive"}] * 6
    g = gate_cost(rows, lambda sym, era, route: None)
    check(g[0]["era"] == "early" and g[0]["jobs"] == 12 and near(g[0]["worker_s"], 12 * 150.0) and g[0]["fleet"] == 10 and near(g[0]["wall_s"], max(12 * 150.0 / 10, 11 * START_S + 150.0)), "gate_cost: early jobs default to 150 s, the fleet is 10, the wall time is the larger of the memory bound and the start rate")
    check(g[1]["era"] == "mid" and near(g[1]["worker_s"], 6 * 330.0) and g[1]["fleet"] == 5 and near(g[1]["wall_s"], max(6 * 330.0 / 5, 5 * START_S + 330.0)), "gate_cost: mid jobs default to 330 s and the fleet is 5")
    g2 = gate_cost(rows[:2], lambda sym, era, route: 100.0)
    check(near(g2[0]["worker_s"], 200.0) and near(g2[0]["longest_s"], 100.0), "gate_cost: measured seconds replace the default")
    txt = "\n".join(cost_lines(c, g))
    check("cap05 on OUR tape" in txt and "gate_eras on the HISTORY path" in txt and "total" in txt and "%.2f" % (sum(x["worker_s"] for x in c) / 3600.0) in txt, "cost_lines: both tables with their totals")
    check(len(cost_lines([], [])) == 1 and cost_lines([], [])[0].startswith("COST"), "cost_lines: nothing planned, only the heading")
    wl = "\n".join(where_lines())
    check("every ENGINE job runs on the farm" in wl and "ONE engine job at a time under 10 GB" in wl and "LOCAL:" in wl, "where_lines: what runs where and why")


def _gate_world(done=(), missing_tape=(), have_docs=True):
    cfg = {"vol_candle_max_size": 15, "vol_stop_trade_timing": 60, "max_spread": 50}
    syms = GATE_PROVEN + GATE_EXT
    cal = dict((s, {"symbol": s, "pips_vol": 8.9 + i}) for i, s in enumerate(syms) if s != "USDJPY")

    def stub_jobs(rows):
        out = []
        for r in rows:
            patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
            d0, d1 = T14.era_window(r["era"])
            out.append({"key": "%s__%s_%s_%s" % (r["sub"], r["sym"], arm, d0), "sym": r["sym"], "d0": d0, "d1": d1, "est_mb": 14964})
        return out
    man = {"files": dict(("f_%s_%s" % (s, e), {"verified": s not in missing_tape}) for s in syms for e in ("2010-05-20", "2015-01-20"))}
    env = Env(base_of=lambda s: dict(cfg), champion_ref=lambda s: ("CAT_" + s, "abcdef0123456789"), calibration_fn=lambda: cal, problems=lambda s, c: [], exists=lambda p: have_docs, plan_jobs=stub_jobs,
              files_of=lambda j: [{"rel": "f_%s_%s" % (j["sym"], j["d0"])}], check_tapes=lambda files, m: sorted({e["rel"] for fl in files for e in fl if not (m["files"].get(e["rel"]) or {}).get("verified")}),
              manifest=lambda: man, written=lambda j: j["key"] in done, out=lambda m: None)
    return env, cal, cfg


def _t_gate_plan(check, near) -> None:
    env, cal, cfg = _gate_world()
    check(gate_patch("off", cfg, None) == {"vol_stop_trade_timing": 0} and gate_patch("eqvol", cfg, {"pips_vol": 12.7}) == {"vol_candle_max_size": 13} and gate_patch("eqvol", cfg, None) is None and gate_patch("noop", cfg, None) == {"max_spread": 50}, "gate_patch: off, eqvol (whole pips), no calibration, noop")
    try:
        gate_patch("weird", cfg, None)
        check(False, "gate_patch: an unknown lever must raise")
    except ValueError:
        check(True, "")
    check(control_ref(False, False) == {"sub": "s1d", "arm": "noop"} and control_ref(True, False) == {"sub": "s1e", "arm": "noop"} and control_ref(False, True) == {"sub": SUB_G, "arm": "noop"} and control_ref(True, True) == {"sub": SUB_GS, "arm": "noop"}, "control_ref: S1d / S1e for the proven pairs, a row of the plan for the others")
    rows, notes = build_gate_plan(env)
    by = {}
    for r in rows:
        by[(r["stage"], r["lever"])] = by.get((r["stage"], r["lever"]), 0) + 1
    check(by == {(1, "off"): 14, (1, "eqvol"): 12, (2, "off"): 14, (2, "eqvol"): 12, (3, "noop"): 4, (3, "off"): 4, (3, "eqvol"): 4, (4, "noop"): 4, (4, "off"): 4, (4, "eqvol"): 4} and len(rows) == 76, "build_gate_plan: 26 + 26 + 12 + 12 = 76 jobs, no eqvol arm for USDJPY")
    check(sum(1 for n in notes if "USDJPY" in n and "no calibration row" in n) == 4, "build_gate_plan: the missing calibration row of USDJPY is said (2 eras x 2 stages)")
    r0 = rows[0]
    check(r0["kind"] == KIND_G and r0["sub"] == SUB_G and r0["route"] == "adaptive" and r0["static"] is False and r0["interleaved"] is False and r0["champion"] == "CAT_AUDCAD/abcdef01" and r0["control"] == {"sub": "s1d", "arm": "noop"} and r0["arm"] == r0["lever"], "build_gate_plan: the row of the first job")
    st = [r for r in rows if r["stage"] == 2][0]
    check(st["static"] is True and st["route"] == "static" and st["sub"] == SUB_GS and st["control"] == {"sub": "s1e", "arm": "noop"}, "build_gate_plan: stage 2 is the static twin against the S1e control")
    ext = [r for r in rows if r["stage"] == 3 and r["lever"] != "noop"][0]
    check(ext["control"] == {"sub": SUB_G, "arm": "noop"} and ext["sym"] in GATE_EXT, "build_gate_plan: the extension pairs are judged against noop rows of the plan")
    noop = [r for r in rows if r["lever"] == "noop"][0]
    check(noop["control"] is None and noop["config_patch"] == {"max_spread": 50}, "build_gate_plan: a noop row carries the t514 no-op patch and no control")
    off = [r for r in rows if r["lever"] == "off" and r["stage"] == 1]
    eq = dict(((r["sym"], r["era"]), r) for r in rows if r["lever"] == "eqvol" and r["stage"] == 1)
    check(all(r["config_patch"] == {"vol_stop_trade_timing": 0} for r in off) and eq[("AUDCAD", "early")]["config_patch"] == {"vol_candle_max_size": 9} and eq[("EURCAD", "mid")]["config_patch"] == {"vol_candle_max_size": 10}, "build_gate_plan: off holds vol_stop_trade_timing 0, eqvol the rounded calibration of the pair")
    same = dict(cfg, vol_candle_max_size=9)
    envs = Env(**dict(env.__dict__, base_of=lambda s: dict(same)))
    rows2, notes2 = build_gate_plan(envs)
    check(sum(1 for n in notes2 if "champion's own value" in n) == 4 and not any(r["sym"] == "AUDCAD" and r["lever"] == "eqvol" for r in rows2), "build_gate_plan: an eqvol threshold equal to the champion's own value is not an arm")
    envb = Env(**dict(env.__dict__, problems=lambda s, c: ["bad"] if s == "GBPCAD" else []))
    rows3, notes3 = build_gate_plan(envb)
    check(not any(r["sym"] == "GBPCAD" and r["lever"] in ("off", "eqvol") for r in rows3) and any("GBPCAD" in n and "invalid: bad" in n for n in notes3), "build_gate_plan: an arm that fails validate() is not emitted and is said")
    check(gate_counts(rows[:3]) == "stage 1 adaptive eqvol 1, stage 1 adaptive off 2 = 3 jobs", "gate_counts")
    rep = lint_gate(rows, env)
    check(rep["problems"] == [] and rep["n"] == 76 and rep["to_run"] == 76 and len(rep["keys"]) == 76 and len(rep["jobs"]) == 76, "lint_gate: the plan is clean, 76 jobs to run")

    def lint_with(fn, e=env):
        rr = json.loads(json.dumps(rows))
        fn(rr)
        return lint_gate(rr, e)
    check("lacks" in _probs(lint_with(lambda rr: rr[0].pop("lever"))), "lint_gate: a row without a field")
    check("outside the design" in _probs(lint_with(lambda rr: rr[0].update(sym="GBPNZD"))), "lint_gate: a pair without a farm tape is outside the design")
    check("outside the design" in _probs(lint_with(lambda rr: rr[0].update(lever="weird"))), "lint_gate: an unknown lever")
    check("disagree" in _probs(lint_with(lambda rr: rr[0].update(route="static"))), "lint_gate: route and static flag disagree")
    check("disagree" in _probs(lint_with(lambda rr: rr[0].update(sub=SUB_GS))), "lint_gate: route and sub disagree")
    check("disagree" in _probs(lint_with(lambda rr: rr[0].update(arm="zzz"))), "lint_gate: the arm name is the lever")
    check("interleaved" in _probs(lint_with(lambda rr: rr[0].update(interleaved=True))), "lint_gate: the control documents are per_side")
    check("rebuild the plan" in _probs(lint_with(lambda rr: rr[0].update(champion="X/y"))), "lint_gate: the champion of today differs from the one the rows were built around")
    check("not the patch of the lever" in _probs(lint_with(lambda rr: rr[0].update(config_patch={"vol_stop_trade_timing": 5}))), "lint_gate: a patch that is not the lever's")
    check("changes nothing" in _probs(lint_with(lambda rr: None, Env(**dict(env.__dict__, base_of=lambda s: dict(cfg, vol_stop_trade_timing=0))))), "lint_gate: an off patch on a champion that has the gate off already changes nothing")
    check("validate(): bad" in _probs(lint_with(lambda rr: None, Env(**dict(env.__dict__, problems=lambda s, c: ["bad"])))), "lint_gate: validate() of the engine is asked")
    check("no control named" in _probs(lint_with(lambda rr: rr[0].update(control=None))), "lint_gate: an arm needs a control")
    check("control document" in _probs(lint_with(lambda rr: None, Env(**dict(env.__dict__, exists=lambda p: False)))), "lint_gate: a missing control document")
    check("noop row of this plan" in _probs(lint_with(lambda rr: [x for x in rr if x["stage"] == 1 and x["lever"] == "off"][0].update(control={"sub": SUB_G, "arm": "noop"}))), "lint_gate: a control that is a plan row must be in the plan")
    check("duplicate job keys" in _probs(lint_with(lambda rr: rr.append(dict(rr[0])))), "lint_gate: duplicate job keys")
    envt, _c, _g = _gate_world(missing_tape=("NZDCHF",))
    check("tape files not verified on the farm" in _probs(lint_gate(rows, envt)), "lint_gate: a tape the farm manifest does not hold verified")

    def bad_files(j):
        raise OSError("no tape")
    check("cannot be resolved" in _probs(lint_gate(rows, Env(**dict(env.__dict__, files_of=bad_files)))), "lint_gate: a tape that cannot be resolved is reported")
    done = {j["key"] for j in lint_gate(rows, env)["jobs"][:10]}
    envd, _c2, _g2 = _gate_world(done=done)
    check(lint_gate(rows, envd)["to_run"] == 66, "lint_gate: resume by key (10 documents written, 66 to run)")
    check(lint_gate(rows, env)["by"][(1, "adaptive", "early", "off")] == 7, "lint_gate: the count per stage, route, era and lever")


def _t_launch(check, near) -> None:
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD", "EURCHF"))
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "plan_cap05.json")
        write_json(plan, path)
        check(load_json(path)["rows"][0]["arm"] == plan["rows"][0]["arm"] and S1.file_sha(path), "write_json / load_json: a round trip")
        todo = cap_todo(env, plan, 1)
        check([s for s, _r in todo] == ["AUDCAD", "EURCHF"] and all(len(r) == 2 for _s, r in todo), "cap_todo: stage 1 = the two CHAMP arms of each leg")
        check([s for s, _r in cap_todo(env, plan, None, ["EURCHF"])] == ["EURCHF"] and len(cap_todo(env, plan, None)[0][1]) == 2 + RAND_K and len(cap_todo(env, plan, 3)[0][1]) == 2 and all(r["stage"] == 3 for r in cap_todo(env, plan, 3)[0][1]), "cap_todo: a leg filter; no stage filter takes the CHAMP and RAND arms of the leg, stage 3 only on request")
        jobs = cap_jobs(env, [r for r in plan["rows"] if r["sym"] == "AUDCAD" and r["stage"] == 1])
        check(sorted(jobs) == sorted(r["arm"] for r in plan["rows"] if r["sym"] == "AUDCAD" and r["stage"] == 1) and all(j["max_lot_base_buy"] == 6.0 and j["spread_pad_pips"] == 0.3 and j["lots_base_buy"] == 1.0 for j in jobs.values()), "cap_jobs: the parent's own config with the patch over it, the pad inside")
        rr = [r for r in plan["rows"] if r["tier"] == "rerun" and r["sym"] == "AUDCAD"][0]
        check(cap_jobs(env, [rr])[rr["arm"]] == config_of({"config": _toy_cfg(12.0)}) and "symbol" not in cap_jobs(env, [rr])[rr["arm"]], "cap_jobs: a re-run is the parent's config unchanged, without the symbol")
        rc = cmd_launch_cap(env, path, 1, None, dry=True)
        check(rc == 0 and S["dispatch"] == [] and any("2 legs with missing cards" in m for m in S["out"]), "cmd_launch_cap --dry: nothing is dispatched")
        S["core"] = "deadbeef"
        check(cmd_launch_cap(env, path, 1) == 4 and S["dispatch"] == [], "cmd_launch_cap: a local core that is not the predicted one refuses (4)")
        S["core"] = EXPECT_CORE
        S["rc"] = 1
        check(cmd_launch_cap(env, path, 1) == 4 and S["dispatch"] == [], "cmd_launch_cap: --check-code that fails refuses (4)")
        S["rc"] = 0
        S["mem"] = 50.0
        check(cmd_launch_cap(env, path, 1) == 3 and S["dispatch"] == [], "cmd_launch_cap: under 70 GB MemAvailable refuses (3)")
        S["mem"] = 100.0
        S["fail"] = {"EURCHF:" + todo[1][1][0]["arm"]}
        rc = cmd_launch_cap(env, path, 1)
        check(rc == 2 and [d[0] for d in S["dispatch"]] == ["AUDCAD", "EURCHF"] and len(S["stamp"]) == 3 and any("leg EURCHF FAILED" in m for m in S["out"]), "cmd_launch_cap: a failed arm fails its leg (2), the other legs still run, only good cards are stamped")
        check(S["dispatch"][0][2:] == ("run_catalog/T619_CAP05_SELL_AUDCAD_PAD0p30", sorted(r["arm"] for r in plan["rows"] if r["sym"] == "AUDCAD" and r["stage"] == 1)) or S["dispatch"][0][3] == sorted(r["arm"] for r in plan["rows"] if r["sym"] == "AUDCAD" and r["stage"] == 1), "cmd_launch_cap: one dispatch per leg into the arm catalog")
        S["fail"] = set()
        S["dispatch"].clear()
        rc = cmd_launch_cap(env, path, 1)
        check(rc == 0 and [d[0] for d in S["dispatch"]] == ["EURCHF"] and len(S["dispatch"][0][3]) == 1, "cmd_launch_cap: resume by key - only the missing arm is dispatched again")
        S["dispatch"].clear()
        check(cmd_launch_cap(env, path, 1) == 0 and S["dispatch"] == [], "cmd_launch_cap: nothing missing, nothing dispatched")
        prm = json.loads(json.dumps(plan))
        prm["rows"][0]["patch"] = {}
        write_json(prm, os.path.join(td, "bad.json"))
        check(cmd_launch_cap(env, os.path.join(td, "bad.json"), 1) == 2, "cmd_launch_cap: a plan that fails its lint refuses (2)")
        ok, fails = run_cap_rows(env, "AUDCAD", [r for r in plan["rows"] if r["sym"] == "AUDCAD" and r["stage"] == 2][:1])
        check(ok and fails == {}, "run_cap_rows: a stage-2 arm runs")
        envx, Sx = _env_cap(fail_keys=["AUDCAD:" + plan["rows"][0]["arm"]])
        ok2, fails2 = run_cap_rows(envx, "AUDCAD", [plan["rows"][0]])
        check(not ok2 and plan["rows"][0]["arm"] in fails2, "run_cap_rows: a failure is returned")
        envn, Sn = _env_cap()
        envn.dispatch = lambda sym, side, catalog, jobs, log=None: ({}, {})
        ok3, fails3 = run_cap_rows(envn, "AUDCAD", [plan["rows"][0]])
        check(not ok3 and "no card after the dispatch" in fails3[plan["rows"][0]["arm"]], "run_cap_rows: a dispatch that reports no failure but wrote no card is a failure")
        calls = []

        def launcher(plan_path, stage, era, farm=None, dry=False, hooks=None):
            calls.append((plan_path, stage, era, dry, sorted(hooks)))
            return 0
        genv, G, gcfg = _gate_world()
        genv.farm, genv.wait_for_memory, genv.sleep = object(), (lambda farm, g, w=0, sleep=None, clock=None, out=None: (True, 100.0)), (lambda s: None)
        rows, _n = build_gate_plan(genv)
        gp = os.path.join(td, "plan_gate.json")
        write_json(rows, gp)
        check(cmd_launch_gate(genv, gp, 1, "early", True, 0.0, launcher) == 0 and calls == [(gp, 1, "early", True, ["lint"])], "cmd_launch_gate: the launcher gets the stage, the era, the dry flag and the gate lint")
        genv.wait_for_memory = lambda farm, g, w=0, sleep=None, clock=None, out=None: (False, 12.0)
        check(cmd_launch_gate(genv, gp, 1, "early", False, 0.0, launcher) == 3 and len(calls) == 1, "cmd_launch_gate: under 70 GB refuses (3) and the launcher is not called")
        check(cmd_launch(genv, gp, 1, "early", None, True, 0.0) == 3, "cmd_launch: a list plan goes to the gate launcher")
        check(cmd_launch(env, path, 1, None, ["AUDCAD"], True, 0.0) == 0, "cmd_launch: a dict plan goes to the cap launcher")
    check(S1.EARLY_FLEET == 10 and S1.MID_FLEET == 5, "the fleet caps of the history path are those of T-614")


def _unit(closed, endmark, floor, yearly, trades=100, n365=0, stuck=0.0):
    return {"closed": closed, "endmark": endmark, "income": closed + endmark, "floor": floor, "yearly": yearly, "trades": trades, "n365": n365, "stuck": stuck}


def _doc(patch, cycles, arm="noop", static=False):
    return {"config_patch": patch, "arm": arm, "static": static, "driver": "per_side", "cycles_raw": cycles, "seconds": 150.0, "peak_memory_mb": 10000.0}


def _t_mini(check, near) -> None:
    caps = [{"tier": "champ", "stage": 1, "sym": "AUDCAD", "side": "sell", "parent": "pool_a", "arm": "c05_a", "bite": 0.40, "est_s": 500.0, "kind": "cap05", "era": "ours", "patch": {}},
            {"tier": "champ", "stage": 1, "sym": "EURCHF", "side": "sell", "parent": "pool_b", "arm": "c05_b", "bite": 0.90, "est_s": 300.0, "kind": "cap05", "era": "ours", "patch": {}},
            {"tier": "champ", "stage": 1, "sym": "EURGBP", "side": "buy", "parent": "pool_c", "arm": "c05_c", "bite": 0.90, "est_s": 200.0, "kind": "cap05", "era": "ours", "patch": {}},
            {"tier": "rand", "stage": 2, "sym": "EURGBP", "side": "buy", "parent": "pool_d", "arm": "c05_d", "bite": 0.99, "est_s": 100.0, "kind": "cap05", "era": "ours", "patch": {}},
            {"tier": "rerun", "stage": 3, "sym": "EURCHF", "side": "sell", "parent": "pool_b", "arm": "rr_b", "bite": 0.0, "est_s": 300.0, "kind": "cap05", "era": "ours", "patch": {}},
            {"tier": "rerun", "stage": 3, "sym": "EURGBP", "side": "buy", "parent": "pool_c", "arm": "rr_c", "bite": 0.0, "est_s": 200.0, "kind": "cap05", "era": "ours", "patch": {}}]
    genv, _c, _g = _gate_world()
    grows, _n = build_gate_plan(genv)
    old = {"AUDCAD": {"base": {"floor": 100.0}, "off": {"floor": 150.0}}, "NZDCHF": {"base": {"floor": 100.0}, "off": {"floor": 500.0}}, "USDCAD": {"base": {"floor": 100.0}, "off": {"floor": 100.0}}, "USDJPY": {"base": {"floor": 10.0}, "off": {"floor": 90.0}}}
    pk = pick_mini({"rows": caps}, grows, old)
    check([t for t, _r, _w in pk] == ["M1", "M2", "G1", "G2"], "pick_mini: four jobs, two per plan")
    check(pk[0][1]["arm"] == "c05_c" and pk[1][1]["arm"] == "rr_c", "pick_mini: M1 = the largest bite, a tie goes to the shorter parent run, never a RAND arm; M2 = the re-run of the same parent")
    check(pk[2][1]["lever"] == "off" and pk[2][1]["era"] == "early" and pk[2][1]["stage"] == 1 and pk[3][1]["stage"] == 1, "pick_mini: G1 is an early stage-1 off row")
    check(pk[2][1]["sym"] == "NZDCHF" and pk[3][1]["sym"] == "NZDCHF" and pk[3][1]["lever"] == "eqvol" and pk[3][1]["era"] == "early", "pick_mini: USDJPY moved most (x9) but has no eqvol row, so the next pair (NZDCHF x5) gives G1 and G2")
    check(all("x0.5" in w or "re-run" in w or "gate" in w for _t, _r, w in pk), "pick_mini: every pick says why")
    try:
        pick_mini({"rows": [r for r in caps if r["tier"] != "champ"]}, grows, old)
        check(False, "pick_mini: no CHAMP row must stop")
    except SystemExit:
        check(True, "")
    try:
        pick_mini({"rows": [r for r in caps if r["tier"] != "rerun"]}, grows, old)
        check(False, "pick_mini: no re-run row must stop")
    except SystemExit:
        check(True, "")
    try:
        pick_mini({"rows": caps}, [r for r in grows if r["lever"] != "eqvol"], old)
        check(False, "pick_mini: no pair with off and eqvol must stop")
    except SystemExit:
        check(True, "")
    # judge_cap
    par = _parent_card(flags=["--f"])
    cfg = _toy_cfg(12.0)
    row = {"sym": "AUDCAD", "arm": "c05_a", "tier": "champ", "patch": {"max_lot_base_buy": 6.0}}
    arm = _arm_card(core=EXPECT_CORE, fp="FPX", flags=["--f"])
    j = judge_cap("M1", row, arm, par, cfg, "FPX", EXPECT_CORE)
    check(j["ok"] and j["fail"] == [] and j["diff"]["n_differ"] == 3 and near(j["diff"]["share"], 0.75) and j["core"] == EXPECT_CORE, "judge_cap: a good arm passes (3 of 4 positions differ)")
    check(not judge_cap("M1", row, None, par, cfg, "FPX", EXPECT_CORE)["ok"] and judge_cap("M1", row, None, par, cfg, "FPX", EXPECT_CORE)["fail"] == ["no card"], "judge_cap: no card")
    check("mismatch" in " ".join(judge_cap("M1", row, arm, par, cfg, "OTHER", EXPECT_CORE)["fail"]), "judge_cap: another input fingerprint fails")
    arm_unk = _arm_card(core=EXPECT_CORE, flags=["--f"])
    check("unknown" in " ".join(judge_cap("M1", row, arm_unk, par, cfg, "FPX", EXPECT_CORE)["fail"]), "judge_cap: a card without a fingerprint is 'unknown' and fails")
    check("is not the predicted" in " ".join(judge_cap("M1", row, _arm_card(core="deadbeef", fp="FPX", flags=["--f"]), par, cfg, "FPX", EXPECT_CORE)["fail"]), "judge_cap: another card core fails")
    check("is not the predicted" in " ".join(judge_cap("M1", row, arm, par, cfg, "FPX", "deadbeef")["fail"]), "judge_cap: another local core fails")
    check("tick_count differs" in " ".join(judge_cap("M1", row, _arm_card(core=EXPECT_CORE, fp="FPX", flags=["--f"], ticks=7), par, cfg, "FPX", EXPECT_CORE)["fail"]), "judge_cap: another tape fails")
    check("worker_flags differs" in " ".join(judge_cap("M1", row, _arm_card(core=EXPECT_CORE, fp="FPX", flags=["--g"]), par, cfg, "FPX", EXPECT_CORE)["fail"]), "judge_cap: other worker flags fail")
    check("window differs" in " ".join(judge_cap("M1", row, _arm_card(core=EXPECT_CORE, fp="FPX", flags=["--f"], window=("2022-06-01", "2026-07-15")), par, cfg, "FPX", EXPECT_CORE)["fail"]), "judge_cap: another window fails")
    same_cyc = _parent_card(core=EXPECT_CORE, fp="FPX", flags=["--f"])
    jj = judge_cap("M1", row, same_cyc, par, cfg, "FPX", EXPECT_CORE)
    check(not jj["ok"] and "did not fire" in " ".join(jj["fail"]), "judge_cap: an arm whose cycles are the parent's did not fire")
    held = _arm_card(core=EXPECT_CORE, fp="FPX", flags=["--f"], cfg={"max_lot_base_buy": 6.0})
    check(judge_cap("M1", row, held, par, cfg, "FPX", EXPECT_CORE)["ok"] and any("HELD" in ln for ln in judge_cap("M1", row, held, par, cfg, "FPX", EXPECT_CORE)["lines"]), "judge_cap: a stamped config that holds the asked value is HELD")
    notheld = _arm_card(core=EXPECT_CORE, fp="FPX", flags=["--f"], cfg={"max_lot_base_buy": 7.0})
    check("asked 6.0, the card holds 7.0" in " ".join(judge_cap("M1", row, notheld, par, cfg, "FPX", EXPECT_CORE)["fail"]), "judge_cap: a stamped config that differs is NOT HELD")
    rrow = dict(row, tier="rerun", arm="rr_a", patch={})
    rr_same = _parent_card(core=EXPECT_CORE, fp="FPY", flags=["--f"])
    jr = judge_cap("M2", rrow, rr_same, par, cfg, "FPY", EXPECT_CORE)
    check(jr["ok"] and jr["drift"] is False and near(jr["diff"]["share"], 0.0), "judge_cap: a re-run identical to the pool card has no drift and passes")
    rr_drift = _card([(100, 100.0), (300, 60.0), (800, 80.0), (1000, 41.0)], _fl(-50.0, -20.0), _fm(-20.0, -30.0), core=EXPECT_CORE, fp="FPY", flags=["--f"])
    jd = judge_cap("M2", rrow, rr_drift, par, cfg, "FPY", EXPECT_CORE)
    check(jd["ok"] and jd["drift"] is True and any("REQUIRED" in ln for ln in jd["lines"]), "judge_cap: a drifted re-run still passes the judge but says the stage-3 re-runs are required")
    cs = cycle_stats([{"a": 1}, {"a": 2}], [{"a": 1}, {"a": 3}, {"a": 4}])
    check(cs["n_differ"] == 2 and cs["first"] == 1 and near(cs["share"], 2.0 / 3.0) and cycle_stats([], [])["share"] == 0.0, "cycle_stats: positions that differ plus the length gap, over the longer list")
    # mini70 / mini71
    ok1 = {"ok": True, "diff": {"share": 0.5}}
    ok2 = {"ok": True, "diff": {"share": 0.0}}
    check(mini70({"M1": ok1, "M2": ok2}) is True and mini70({"M1": ok1, "M2": dict(ok2, diff={"share": 0.011})}) is False and mini70({"M1": dict(ok1, diff={"share": 0.0099}), "M2": ok2}) is False and mini70({"M1": dict(ok1, ok=False), "M2": ok2}) is False and mini70({"M1": ok1}) is None,
          "mini70: both pass, the arm differs in >= 1 percent, the re-run in <= 1 percent")
    check(mini70({"M1": dict(ok1, diff={"share": 0.01}), "M2": dict(ok2, diff={"share": 0.01})}) is True, "mini70: the 1 percent bars are inclusive")
    g = {"ok": True}
    check(mini71({"G1": g, "G2": g}, {"g1g2_n": 3, "core_equal": True}) is True and mini71({"G1": g, "G2": g}, {"g1g2_n": 0, "core_equal": True}) is False and mini71({"G1": g, "G2": g}, {"g1g2_n": 3, "core_equal": False}) is False
          and mini71({"G1": g, "G2": {"ok": False}}, {"g1g2_n": 3, "core_equal": True}) is False and mini71({"G1": g}, {"g1g2_n": 3}) is None and mini71({"G1": g, "G2": g}, {"core_equal": True}) is None, "mini71: both pass, G1 differs from G2, the cores agree")
    items = scored_mini_items([dict(ok1, tag="M1"), dict(ok2, tag="M2")], {})
    check(len(items) == 3 and "(70) HIT" in items[1] and "(71) NOT SCORABLE" in items[2] and "need the full plans" in items[0], "scored_mini_items: (70) scored, (71) not scorable without its jobs")
    check(word_pass(None) == "not run" and word_pass({"ok": True}) == "PASS" and word_pass({"ok": False}) == "FAIL", "word_pass")
    check(item(9, "t", True, "v")["hit"] is True and PRED_TEXT[70].startswith("MINI cap05"), "item and PRED_TEXT")
    # the lines of the restated verdict
    old_cap = parse_old_cap(_old_text())
    env, S = _env_cap()
    m1 = {"sym": "AUDCAD", "side": "sell", "parent": "pool_x", "arm": "c05_x", "catalog": "run_catalog/T619_CAP05_SELL_AUDCAD_PAD0p30", "tier": "champ", "patch": {}}
    m2 = dict(m1, arm="rr_x", tier="rerun")
    S["cards"][(m1["catalog"], "c05_x")] = _arm_card()
    S["cards"][(m1["catalog"], "rr_x")] = _parent_card()
    plan = {"k": CAP_K}
    L = mini_cap_numbers(env, plan, m1, m2, old_cap)
    txt = "\n".join(L)
    check("against the pool parent card" in txt and "the parent RE-RUN on the current core" in txt and txt.count("OLD (T-479.1") == 4 and "judged on half A (back)" in txt and "judged on half B (fwd)" in txt, "mini_cap_numbers: two parents, two halves, the old numbers beside every clean cell")
    del S["cards"][(m1["catalog"], "rr_x")]
    check("not available" in "\n".join(mini_cap_numbers(env, plan, m1, m2, old_cap)), "mini_cap_numbers: a missing re-run card is said")
    del S["cards"][(m1["catalog"], "c05_x")]
    check("no numbers" in mini_cap_numbers(env, plan, m1, m2, old_cap)[0], "mini_cap_numbers: a missing arm card is said")
    check("not available" in old_cap_cell_line({}, "AUDCAD", "a") and "income/capital 4.022 -> 0.814" in old_cap_cell_line(old_cap, "AUDCAD", "a") and "half B" in old_cap_cell_line(old_cap, "AUDCAD", "b"), "old_cap_cell_line")
    cl = cell_line(make_cells("AUDCAD", "sell", "champ", ["fwd"], "p", _parent_card(), _arm_card(), _stub_machine)[0])
    check("judged on half B (fwd)" in cl and "closed +30" in cl and "end mark -50" in cl and "trades 2 -> 2" in cl, "cell_line: the numbers of a cell")
    check("INVALID" in cell_line({"valid": False, "parent": "p", "judged": "a", "why": "w"}), "cell_line: an invalid cell")
    gl = gate_unit_line(_unit(100.0, 10.0, 50.0, 0.5, 10, 1, 20.0), _unit(90.0, 30.0, 40.0, 0.6, 12, 0, 0.0))
    check("closed 100 -> 90 (-10)" in gl and "end mark +20" in gl and "floor 50 -> 40" in gl and "trades 10 -> 12" in gl and "baskets 1 -> 0" in gl and "stuck days 20 -> 0" in gl and "(win)" in gl, "gate_unit_line: closed profit and end mark apart as differences, floor, trades, baskets, the tie-band word")
    check(old_gate_word({"floor": 100.0, "ratio": 3.0}, {"floor": 90.0, "ratio": 3.5}) == "won" and old_gate_word({"floor": 100.0, "ratio": 3.0}, {"floor": 110.0, "ratio": 2.5}) == "lost" and old_gate_word({"floor": 100.0, "ratio": 3.0}, {"floor": 110.0, "ratio": 3.5}) == "split", "old_gate_word: the floor-first rule of t426_gate_run in English")
    # the end-to-end mini-run on fakes
    _t_mini_e2e(check, near)


def _old_text() -> str:
    return "\n".join([
        "T-479: header",
        "AUDCAD, piggy table (t268 mode tp)",
        "rule  | whole | A | B",
        "control    |      6601       829   7.962   5486 |      3335       829   4.022   2909 -         |      3267       782   4.179   2577 -        ",
        "lotcap_x05 |      4007      1916   2.091   4861 |      1561      1916   0.814   2506 %s |      2446       559   4.376   2355 %s " % (LOST, WON),
        "AUDCAD: not a table line",
        "GBPCHF, piggy table",
        "control    |     28986     18265   1.587   1539 |     16318      9757   1.672    962 -         |     12667     16985   0.746    577 -        ",
        "lotcap_x05 |     21448     12432   1.725   1298 |     14383      9016   1.595    777 %s |      7065     12432   0.568    521 %s " % (LOST, LOST),
        "EURGBP, orphan control",
        "control    |      1152      1312   0.878   1336 |       917      1312   0.699    817 -         |       235       751   0.312    519 -        "])


def _t_mini_e2e(check, near) -> None:
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD", "EURCHF"))
    gp = _gate_world()[0]
    grows, _n = build_gate_plan(gp)
    with tempfile.TemporaryDirectory() as td:
        g = globals()
        saved = dict((k, g[k]) for k in ("PLAN_PATH", "MINI_REPORT", "STATE_PATH", "PLAIN_PATH", "OLD_CAP_REPORT"))
        g["PLAN_PATH"], g["MINI_REPORT"], g["STATE_PATH"], g["PLAIN_PATH"], g["OLD_CAP_REPORT"] = os.path.join(td, "plan_%s.json"), os.path.join(td, "mini.txt"), os.path.join(td, "state.json"), os.path.join(td, "plain.txt"), os.path.join(td, "old.txt")
        try:
            write_json(plan, g["PLAN_PATH"] % "cap05")
            write_json(grows, g["PLAN_PATH"] % "gate_eras")
            with io.open(g["PLAIN_PATH"], "w", encoding="utf-8") as f:
                f.write("PLAIN-RU-PARAGRAPH\n")
            pk = pick_mini(plan, grows, {})
            gdocs = {}
            ctl_cycles = [{"lifetime_hours": 5.0, "profit": 1.0, "close_time": "2010-06-01T00:00:00", "closed": True}] * 3
            for tag, r, _w in pk[2:]:
                patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
                d0, d1 = T14.era_window(r["era"])
                ap = T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1)
                cp = T14.farm_doc_path(r["control"]["sub"], r["sym"], "noop", d0, d1)
                extra = 1 if tag == "G1" else 2
                gdocs[ap] = _doc(patch, ctl_cycles[:3 - extra] + [dict(ctl_cycles[0], profit=9.0 + extra)] * extra, arm)
                gdocs[cp] = _doc({"max_spread": 50}, ctl_cycles)
            runs, done_keys = [], set()

            def run_gate(r, out):
                runs.append(r["arm"])
                done_keys.add(gp.plan_jobs([r])[0]["key"])
                return 0
            env.read_doc = lambda p: gdocs.get(p)
            env.read_meta = lambda p: {"wall_s": 160.0, "maxrss_mb": 10000.0}
            env.farm_core = lambda farm: EXPECT_CORE
            env.run_gate_job = run_gate
            env.tree_fn = lambda: "treeabc"
            env.base_of = _gate_world()[0].base_of
            env.champion_ref = gp.champion_ref
            env.calibration_fn = gp.calibration_fn
            env.plan_jobs = gp.plan_jobs
            env.files_of, env.check_tapes, env.manifest, env.written, env.exists = gp.files_of, gp.check_tapes, gp.manifest, (lambda j: j["key"] in done_keys), (lambda p: True)
            env.unit_of = lambda path, sym, era: _unit(100.0, 0.0, 50.0, 0.5) if "noop" in path else _unit(95.0, 5.0, 45.0, 0.55)
            env.read_text = lambda p: _old_text() if p == g["OLD_CAP_REPORT"] else (open(p, encoding="utf-8").read() if os.path.exists(p) else None)
            env.old_gate_fn = lambda: {}
            rc = cmd_mini(env, dry=True)
            check(rc == 0 and runs == [] and not os.path.exists(g["MINI_REPORT"]) and any("M1" in m and "c05_" in m for m in S["out"]), "cmd_mini --dry: the picks are listed, nothing runs, no report")
            rc = cmd_mini(env)
            txt = open(g["MINI_REPORT"], encoding="utf-8").read() if os.path.exists(g["MINI_REPORT"]) else ""
            check(rc == 0 and runs == [pk[2][1]["arm"], pk[3][1]["arm"]] and [d[0] for d in S["dispatch"]] == [pk[0][1]["sym"], pk[1][1]["sym"]], "cmd_mini: the four jobs run ONE AT A TIME in order (M1 M2 through the dispatch, G1 G2 through the gate runner)")
            check("PREDICTIONS (70)-(79)" in txt and "PLAIN-RU-PARAGRAPH" in txt and "M1 cap05" in txt and "G2 gate" in txt and "THE RESTATED VERDICT" in txt and "CAVEATS" in txt and "COST" in txt, "cmd_mini: the report holds the predictions, the operator paragraph, the jobs, the restated verdict, the caveats and the cost")
            check("SUMMARY: 4 of 4 jobs PASS" in txt and "(70) HIT" in txt and "(71) HIT" in txt and "core_sha256[:8] local" in txt, "cmd_mini: four of four PASS and (70) / (71) scored HIT")
            S["dispatch"].clear()
            runs.clear()
            rc = cmd_mini(env)
            check(rc == 0 and S["dispatch"] == [] and runs == [], "cmd_mini: a repeated call finds the cards and the documents and starts no job again")
            for k in list(S["cards"]):
                del S["cards"][k]
            envf, Sf = _env_cap(fail_keys=["%s:%s" % (pk[0][1]["sym"], pk[0][1]["arm"])])
            for k in ("read_doc", "read_meta", "farm_core", "run_gate_job", "tree_fn", "base_of", "champion_ref", "calibration_fn", "plan_jobs", "files_of", "check_tapes", "manifest", "written", "exists", "unit_of", "read_text", "old_gate_fn"):
                setattr(envf, k, getattr(env, k))
            rc2 = cmd_mini(envf)
            check(rc2 != 0, "cmd_mini: a failed M1 dispatch makes the mini-run fail")
            rc3 = cmd_mini(env, report_only=True)
            check(rc3 in (0, 1) and os.path.exists(g["MINI_REPORT"]), "cmd_mini --report-only: judges what exists and writes the report without starting anything")
            envm, Sm = _env_cap(mem=10.0)
            for k in ("read_doc", "read_meta", "farm_core", "run_gate_job", "tree_fn", "base_of", "champion_ref", "calibration_fn", "plan_jobs", "files_of", "check_tapes", "manifest", "written", "exists", "unit_of", "read_text", "old_gate_fn"):
                setattr(envm, k, getattr(env, k))
            runs.clear()
            rc4 = cmd_mini(envm)
            check(rc4 != 0 and Sm["dispatch"] == [] and runs == [], "cmd_mini: under 70 GB MemAvailable no job starts and the mini-run fails")
            env.local_core = lambda: "deadbeef"
            check(cmd_mini(env) == 2, "cmd_mini: a local core that is not the predicted one refuses (2)")
            env.local_core = lambda: EXPECT_CORE
            env.check_code = lambda farm=None: 1
            check(cmd_mini(env) == 2, "cmd_mini: --check-code that fails refuses (2)")
        finally:
            g.update(saved)
    envp = Env(**dict(env.__dict__))
    with tempfile.TemporaryDirectory() as td:
        g = globals()
        saved = g["PLAN_PATH"]
        g["PLAN_PATH"] = os.path.join(td, "plan_%s.json")
        try:
            try:
                cmd_mini(envp)
                check(False, "cmd_mini: a missing plan file must stop")
            except SystemExit:
                check(True, "")
        finally:
            g["PLAN_PATH"] = saved


def _c(sym, judged, word, down=True, d=-0.5, p_ipc=2.0, tier="champ", word_ipf=None, blocks=None, par="pool_x"):
    """A hand-made cell for the scorer: `down` = the NAV income of the arm is below the parent's, `d` = the change of income per capital."""
    return {"sym": sym, "side": "sell", "tier": tier, "dir": "fwd" if judged == "b" else "back", "judged": judged, "parent": par, "valid": True, "why": "", "mid": "m", "p_ipc": p_ipc, "a_ipc": p_ipc + d, "p_cap": 100.0, "a_cap": 90.0,
            "p_pinc": 200.0, "a_pinc": 180.0, "word": word, "p_ipf": 3.0, "a_ipf": 2.5, "word_ipf": word_ipf or word, "p_income": 100.0, "a_income": 90.0 if down else 110.0, "d_closed": -8.0 if down else 12.0, "d_mark": -2.0 if down else -2.0,
            "p_floor": 50.0, "a_floor": 45.0, "p_trades": 20, "a_trades": 18, "blocks": blocks if blocks is not None else {("2022H2" if judged == "a" else "2024H2"): -8.0}, "par_src": "pool"}


def _cells10(words_a, words_b, down=10, ipf_same=True):
    legs = ["AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD"]
    out = []
    for i, s in enumerate(legs):
        out.append(_c(s, "a", words_a[i], down=i < down))
        out.append(_c(s, "b", words_b[i], down=(i + 5) < down))
    return out


def _old_for(words_a, words_b):
    legs = ["AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD"]
    side = lambda w: {"ctl": {"income": 1.0, "capital": 1.0, "ipc": 2.0, "trades": 1}, "arm": {"income": 1.0, "capital": 1.0, "ipc": 1.0, "trades": 1}, "word": w}
    return dict((s, {"a": side(words_a[i]), "b": side(words_b[i]), "whole": {"ctl": {"ipc": 2.0}, "arm": {"ipc": 1.0}}}) for i, s in enumerate(legs))


def _score(cells, old=None, missing=None):
    return dict((it["id"], it) for it in score_cap({"cells": cells, "missing": missing or []}, old or {}, {}))


def _t_score_cap(check, near) -> None:
    old = parse_old_cap(_old_text())
    check(sorted(old) == ["AUDCAD", "GBPCHF"], "parse_old_cap: two complete tables (a control row with no arm row is skipped)")
    a = old["AUDCAD"]
    check(a["a"]["word"] == "lost" and a["b"]["word"] == "won" and near(a["a"]["ctl"]["ipc"], 4.022) and near(a["a"]["arm"]["capital"], 1916.0) and a["b"]["arm"]["trades"] == 2355 and near(a["whole"]["ctl"]["income"], 6601.0), "parse_old_cap: the words and the numbers of the halves and of the whole window")
    check(old["GBPCHF"]["b"]["word"] == "lost" and parse_old_cap("") == {} and parse_old_cap(None) == {}, "parse_old_cap: another leg, and no text")
    eff = old_effects(old)
    check(near(eff["AUDCAD"], 100.0 * (2.091 - 7.962) / 7.962) and near(eff["GBPCHF"], 100.0 * (1.725 - 1.587) / 1.587), "old_effects: the percent change of income per capital of the whole window")
    check(old_effects({"X": {"whole": {"ctl": {"ipc": 0.0}, "arm": {"ipc": 1.0}}}}) == {}, "old_effects: a zero control has no percent")
    ch = [_c("AUDCAD", "a", "lost"), _c("AUDCAD", "b", "won")]
    check(champ_of(ch + [_c("X", "a", "lost", tier="rand")]) == ch and len(rand_of([_c("X", "a", "lost", tier="rand")])) == 1 and champ_of([dict(_c("X", "a", "lost"), valid=False)]) == [], "champ_of / rand_of: tier and validity")
    check((sgn(0.3), sgn(-2), sgn(0.0)) == (1, -1, 0) and median([3, 1, 2]) == 2 and median([1, 2, 3, 4]) == 2.5, "sgn and median (even count = the mean of the middle two)")
    lw = ["lost"] * 5
    # (72) income down
    check(_score(_cells10(lw, lw, down=10))[72]["hit"] is True and _score(_cells10(lw, lw, down=8))[72]["hit"] is True and _score(_cells10(lw, lw, down=7))[72]["hit"] is False, "(72): 8 of 10 cells with income down is the bar")
    check(_score([])[72]["hit"] is None, "(72): no cell, not scorable")
    # (73) lost count 5..8
    def lost_n(n):
        return _score(_cells10((["lost"] * 5)[:min(n, 5)] + ["tied"] * (5 - min(n, 5)), (["lost"] * max(0, n - 5)) + ["tied"] * (5 - max(0, n - 5))))[73]["hit"]
    check((lost_n(4), lost_n(5), lost_n(8), lost_n(9)) == (False, True, True, False), "(73): 5 to 8 lost cells hit, 4 and 9 miss")
    # (74) flips against the old table
    oa = ["lost"] * 5
    ob = ["won", "won", "lost", "lost", "won"]
    o = _old_for(oa, ob)
    same = _score(_cells10(oa, ob), o)[74]
    check(same["hit"] is True and "0 of 10" in same["value"], "(74): the clean pair says what the old table said: 0 flips")
    f3 = _score(_cells10(["lost", "lost", "won", "won", "tied"], ob), o)[74]
    f4 = _score(_cells10(["lost", "won", "won", "won", "tied"], ob), o)[74]
    check(f3["hit"] is True and "3 of 10" in f3["value"] and f4["hit"] is False and "4 of 10" in f4["value"], "(74): 3 flips hit, 4 miss")
    check(_score(_cells10(oa, ob), {})[74]["hit"] is None, "(74): no old table, not scorable")
    # (75) half dependence
    p75 = _score(_cells10(["lost", "lost", "tied", "lost", "lost"], ["won", "tied", "lost", "lost", "lost"]))[75]
    check(p75["hit"] is True and "lost on 3 of 3 legs" in p75["value"], "(75): lost on A on the three legs and not lost on B on two of three hits")
    p75b = _score(_cells10(["lost", "lost", "tied", "lost", "lost"], ["lost", "tied", "lost", "lost", "lost"]))[75]
    check(p75b["hit"] is False, "(75): not lost on B on only one of three misses")
    p75c = _score(_cells10(["lost", "tied", "tied", "lost", "lost"], ["won", "won", "lost", "lost", "won"]))[75]
    check(p75c["hit"] is False, "(75): lost on A on only two of three misses")
    check(_score(_cells10(lw, lw)[:-1])[75]["hit"] is None, "(75): a missing cell, not scorable")
    # (76) random control
    ch10 = _cells10(lw, lw)
    rnd = []
    for c in ch10:
        rnd.append(_c(c["sym"], c["judged"], "lost", d=-0.7, tier="rand", par="r1"))
        rnd.append(_c(c["sym"], c["judged"], "lost", d=-0.2, tier="rand", par="r2"))
        rnd.append(_c(c["sym"], c["judged"], "lost", d=0.9, tier="rand", par="r3"))
    ag, cmp_, rows = pred76_agree(ch10, rnd)
    check(ag == 10 and cmp_ == 10 and near(rows[0][3], -0.2) and len(rows[0]) == 6, "pred76_agree: the RAND median has the CHAMP sign in all 10 cells")
    rnd2 = [dict(r, a_ipc=r["p_ipc"] + 0.5) if r["sym"] in ("AUDCAD", "EURCHF", "EURGBP") and r["judged"] == "a" else r for r in rnd]
    rnd2 = [dict(r, a_ipc=r["p_ipc"] + 0.5) if r["sym"] in ("AUDCAD", "EURCHF", "EURGBP") else r for r in rnd]
    ag2, _c2, _r2 = pred76_agree(ch10, [dict(r, a_ipc=r["p_ipc"] + 0.5) if r["sym"] in ("AUDCAD", "EURCHF", "EURGBP") else r for r in rnd])
    check(ag2 == 4, "pred76_agree: three legs whose RAND median has the other sign (+0.5 against -0.5): 4 of 10 agree")
    it = score_cap({"cells": ch10 + rnd, "missing": []}, {}, {})
    check([i["id"] for i in it] == [72, 73, 74, 75, 76] and dict((i["id"], i) for i in it)[76]["hit"] is True, "score_cap: five items, (76) hit with 10 of 10 agreeing")
    def with7(n):
        keep = n
        mod = []
        for c in rnd:
            idx = [x for x in ch10 if x["sym"] == c["sym"] and x["judged"] == c["judged"]]
            mod.append(c)
        return mod
    rnd7 = [dict(r, a_ipc=r["p_ipc"] + 0.5) if (r["sym"], r["judged"]) in (("AUDCAD", "a"), ("AUDCAD", "b"), ("EURCHF", "a")) else r for r in rnd]
    rnd6 = [dict(r, a_ipc=r["p_ipc"] + 0.5) if (r["sym"], r["judged"]) in (("AUDCAD", "a"), ("AUDCAD", "b"), ("EURCHF", "a"), ("EURCHF", "b")) else r for r in rnd]
    check(pred76_agree(ch10, rnd7)[0] == 7 and pred76_agree(ch10, rnd6)[0] == 6, "pred76_agree: counts 7 and 6")
    s7 = dict((i["id"], i) for i in score_cap({"cells": ch10 + rnd7, "missing": []}, {}, {}))[76]
    s6 = dict((i["id"], i) for i in score_cap({"cells": ch10 + rnd6, "missing": []}, {}, {}))[76]
    check(s7["hit"] is True and s6["hit"] is False, "(76): 7 agreeing cells hit, 6 miss")
    check(sum(1 for a_ in s6["alts"] if "DISAGREE" in a_) == 4, "(76): the disagreeing cells are listed")
    # incomplete
    inc = dict((i["id"], i) for i in score_cap({"cells": ch10, "missing": [{"tier": "champ"}]}, {}, {}))
    check(all(inc[i].get("incomplete") for i in (72, 73, 74, 75, 76)) and "INCOMPLETE" in inc[72]["alts"][0], "score_cap: a missing CHAMP card makes every item INCOMPLETE and keeps its numbers")
    inc2 = dict((i["id"], i) for i in score_cap({"cells": ch10, "missing": [{"tier": "rand"}]}, {}, {}))
    check(inc2[76].get("incomplete") and not inc2[72].get("incomplete"), "score_cap: a missing RAND card makes only (76) INCOMPLETE")
    # per leg
    pl, exp, obs = per_leg_cap_lines(_cells10(["lost", "tied", "lost", "lost", "lost"], ["won", "lost", "lost", "lost", "won"]))
    check(len(pl) == 5 and near(exp, sum(a_ + b_ for a_, b_ in PER_LEG_CAP.values())) and obs == 7, "per_leg_cap_lines: expected losses 6.40 against the 7 observed")
    check(per_leg_cap_lines([])[1] == 0.0 and per_leg_cap_lines([])[2] == 0, "per_leg_cap_lines: no cell, nothing expected")
    # segments
    seg = "\n".join(segments_cap(_cells10(lw, lw, down=8)))
    check("without AUDCAD 8 of 8" in seg and "all 10 of 10" in seg and "NAV income below the parent's: all 8 of 10" in seg and "leave-one-leg-out" in seg, "segments_cap: leave-one-leg-out of the lost count and of the income-down count")
    check("tape-start half-year 2022H2 carries 1.00" in seg and "half B" in seg and "the fewest half-year blocks" in seg, "segments_cap: the tape-start share per half and the fewest blocks")
    # tables and effects
    tc = "\n".join(table_cap(_cells10(lw, lw), old))
    check("TABLE 1" in tc and tc.count("AUDCAD") == 2 and "4.022 -> 0.814 lost" in tc and "n/a" in tc, "table_cap: leg first, both halves, the old numbers beside (n/a where the old table lacks the leg)")
    tr = "\n".join(table_rand(rnd))
    check("TABLE 2" in tr and "AUDCAD" in tr and "0/0/3" in tr and "-0.200" in tr, "table_rand: three parents per leg and half, the median change of income per capital")
    ce, re_ = leg_effects_cap(ch10, rnd)
    check(sorted(ce) == sorted(re_) and len(ce) == 5 and near(ce["AUDCAD"], 100.0 * -0.5 / 2.0) and near(re_["AUDCAD"], 100.0 * -0.2 / 2.0), "leg_effects_cap: the mean over the two CHAMP cells and the median over the RAND cells, in percent of the parent's")
    check("reference only" in pooled_cap_line(ch10) and "d closed -80" in pooled_cap_line(ch10) and "no CHAMP cell" in pooled_cap_line([]), "pooled_cap_line: a reference line, closed profit and end mark apart")
    # decision rules
    def dec(wa, wb, half_hit=False, down=10):
        cells = _cells10(wa, wb, down)
        its = score_cap({"cells": cells + rnd, "missing": []}, {}, {})
        if half_hit:
            for i in its:
                if i["id"] == 75:
                    i["hit"] = True
        return "\n".join(decision_cap(champ_of(cells), its))
    check("STANDS" in dec(["lost"] * 5, ["lost", "lost", "tied", "tied", "tied"]) and "lost 7 of 10" in dec(["lost"] * 5, ["lost", "lost", "tied", "tied", "tied"]), "decision_cap: 6 or more lost: T-479.1 stands")
    check("WITHDRAWN" in dec(["lost", "lost", "tied", "tied", "tied"], ["won", "won", "tied", "tied", "tied"]) and "lost 2 of 10" in dec(["lost", "lost", "tied", "tied", "tied"], ["won", "won", "tied", "tied", "tied"]), "decision_cap: 4 or fewer lost: withdrawn")
    check("SPLIT" in dec(["lost"] * 5, ["tied"] * 5) and BORDER in dec(["lost"] * 5, ["tied"] * 5), "decision_cap: exactly 5 lost: split, a limit of the corpus")
    check("SPLIT" in dec(["lost"] * 5, ["lost"] * 5, half_hit=True) and "prediction (75) holds" in dec(["lost"] * 5, ["lost"] * 5, half_hit=True), "decision_cap: prediction (75) true: a property of the window")
    check("PENDING" in "\n".join(decision_cap(ch10[:6], score_cap({"cells": ch10[:6], "missing": []}, {}, {}))), "decision_cap: fewer than 10 cells is pending")
    ch_won = [dict(c, word_ipf="won") for c in ch10]
    contra = "\n".join(decision_cap(ch_won, score_cap({"cells": ch_won + rnd, "missing": []}, {}, {})))
    check("CONTRADICTS" in contra and "agrees within 2 cells" in dec(lw, lw), "decision_cap: the second reading may not contradict the first by more than 2 cells")
    miss76 = "\n".join(decision_cap(ch10, score_cap({"cells": ch10 + rnd6, "missing": []}, {}, {})))
    check("RAND median is the reading" in miss76, "decision_cap: a missed random control moves the reading to the RAND median")
    plan_f = {"legs": dict((s, {"precheck": {"allowed": s == "GBPCHF"}}) for s in CAP_LEGS)}
    its6 = score_cap({"cells": ch10 + rnd6, "missing": []}, {}, {})
    dtxt = decision_cap(champ_of(ch10), its6, rand_of(rnd6), plan_f)
    check(dtxt[0].startswith("DECISION (cap05): both registered rows") and dtxt[1].startswith("  row 1, the LOST count") and dtxt[2].startswith("  row 1, the second reading (half floor") and dtxt[3].startswith("  row 2, the RAND control (76)") and dtxt[3].endswith("the RAND median is the reading anyway"),
          "decision_cap: BOTH registered rows are printed, the second one applying when (76) missed: %s" % dtxt[:4])
    pl_ = [x for x in dtxt if x.startswith("    ")]
    check(len(pl_) == len(CAP_LEGS) and all(("ranking FORBIDDEN -> the RAND median is the reading" in x) for x in pl_ if not x.strip().startswith("GBPCHF")) and any(x.strip().startswith("GBPCHF") and "ranking allowed -> the CHAMP cell is a reading" in x for x in pl_),
          "reading_per_leg_cap: one line per leg, the RAND median is the reading where ranking is forbidden and only there: %s" % pl_[:2])
    check(all("won/tied/lost" in x and "CHAMP cell words: A " in x for x in pl_), "reading_per_leg_cap: the RAND counts and the CHAMP words of both halves are printed")
    ok76 = [dict(i, hit=True) if i["id"] == 76 else i for i in its6]
    dok = decision_cap(champ_of(ch10), ok76, rand_of(rnd6), plan_f)
    check(dok[3].endswith("does not apply (the CHAMP cells keep their weight)") and not any("READING PER LEG" in x for x in dok), "decision_cap: when (76) holds the second row does not apply and no per-leg reading is printed")
    dn = decision_cap(champ_of(ch10), its6)
    check("APPLIES" in dn[3] and any("ranking ?" in x and "n/a" in x for x in dn), "decision_cap: without rand and plan (older callers) the row prints and the per-leg lines say ranking ? and n/a, no crash")
    # --- boundaries found by the first mutation pass (28.10)
    check(liq_of({"payload": {"metrics": {"net_profit": 1.0, "net_profit_liquidation": 1.0}}}) == {"closed": 1.0, "open": 0.0, "liq": 1.0}, "liq_of: a card without open_cycle_floating has open 0.0")
    mk = lambda dh, dl: dict(_c("AUDCAD", "a", "lost"), p_run=100.0, a_run=100.0 + dh, p_liq=100.0, a_liq=100.0 + dl)                   # noqa: E731
    tw = lambda dh, dl: chr(10).join(table_liq([mk(dh, dl)]))
    check("same way in 1 of 1" in tw(0, 0) and "same way in 1 of 1" in tw(-5, -3) and "same way in 1 of 1" in tw(5, 3) and "same way in 1 of 1" in tw(0.5, 5) and "same way in 1 of 1" in tw(5, 0.5), "table_liq: both zero, both down and both up (a move below 1 included) are the same way")
    check("same way in 0 of 1" in tw(0, 5) and "same way in 0 of 1" in tw(5, 0) and "same way in 0 of 1" in tw(0.5, -0.5) and "same way in 0 of 1" in tw(-5, 5), "table_liq: a zero against a move, and a small opposite pair, are NOT the same way")
    check("no liquidation metric" in chr(10).join(table_liq([dict(mk(1, 1), a_liq=None)])) and "no liquidation metric" in chr(10).join(table_liq([dict(mk(1, 1), p_liq=None)])), "table_liq: a missing liquidation on EITHER card is said, not computed")
    lc = [_c(s, h, "lost", d=(1.0 if s == "AUDCAD" else 3.0)) for s in ("AUDCAD", "EURCHF") for h in ("a", "b")]
    lr = [_c("AUDCAD", "a", "won", tier="rand", d=0.1), _c("AUDCAD", "a", "won", tier="rand", d=0.2), _c("AUDCAD", "a", "won", tier="rand", d=0.9), _c("EURCHF", "a", "lost", tier="rand", d=-1.0)]
    cx, rx = leg_effects_cap_ipc(lc, lr)
    check(near(cx["AUDCAD"], 1.0) and near(cx["EURCHF"], 3.0) and near(rx["AUDCAD"], 0.2) and near(rx["EURCHF"], -1.0), "leg_effects_cap_ipc: each leg reads its OWN cells (distinct values per leg)")
    c3 = [_c(s, h, "lost", d=-0.5) for s in ("AUDCAD", "EURCHF", "EURGBP") for h in ("a", "b")]
    t3 = chr(10).join(leg_or_law_cap_lines(c3, [], {}))
    check(re.search(r"CLEAN CHAMP, mean of cells\s+3\s+0/3", t3) is not None and "n = 3 legs" in t3, "leg_or_law_cap_lines: exactly three legs are judged, and n is the largest leg count")
    t2 = chr(10).join(leg_or_law_cap_lines(c3[:4], [], {}))
    check("CLEAN CHAMP, mean of cells: 2 legs with an effect, too few to judge" in t2 and "n = 2 legs" in t2, "leg_or_law_cap_lines: two legs are too few")
    t5 = chr(10).join(leg_or_law_cap_lines(c3, [], _old_for(["lost"] * 5, ["lost"] * 5)))
    check("n = 5 legs" in t5 and re.search(r"OLD T-479, same halves\s+5", t5) is not None, "leg_or_law_cap_lines: n is the MAXIMUM over the rows (5 from the old table although the clean rows have 3)")
    tn = chr(10).join(leg_or_law_cap_lines([], [], _old_for(["lost"] * 5, ["lost"] * 5)))
    check("OLD T-479, same halves: 5 legs with an effect, too few to judge" in tn, "leg_or_law_cap_lines: without cells there is no material threshold and nothing is judged")
    rc = [_c("AUDCAD", "a", "lost"), _c("AUDCAD", "b", "won"), _c("EURCHF", "a", "tied")]
    rr = [_c("AUDCAD", "a", "won", tier="rand", d=0.1), _c("AUDCAD", "a", "tied", tier="rand", d=0.2), _c("AUDCAD", "a", "lost", tier="rand", d=0.9), _c("AUDCAD", "b", "lost", tier="rand", d=-0.4), _c("EURCHF", "b", "won", tier="rand", d=0.3)]
    pl6 = reading_per_leg_cap(rc, rr, {"legs": {"AUDCAD": {"precheck": {"allowed": False}}, "EURCHF": {"precheck": {"allowed": True}}}})
    check(len(pl6) == 2 and "AUDCAD  ranking FORBIDDEN" in pl6[0] and "A +0.200 (won/tied/lost 1/1/1 of 3); B -0.400 (won/tied/lost 0/0/1 of 1); CHAMP cell words: A lost; B won" in pl6[0]
          and "EURCHF  ranking allowed" in pl6[1] and "A n/a (won/tied/lost 0/0/0 of 0); B +0.300 (won/tied/lost 1/0/0 of 1); CHAMP cell words: A tied; B n/a" in pl6[1], "reading_per_leg_cap: each leg and half reads its own RAND and CHAMP cells: %s" % pl6)
    inc73 = [dict(i, incomplete=True) if i["id"] == 73 else i for i in its6]
    check("PENDING" in chr(10).join(decision_cap(champ_of(ch10), inc73, rand_of(rnd6), plan_f)), "decision_cap: ten cells with an INCOMPLETE item (73) is still pending")
    d6 = dec(["lost", "lost", "lost", "lost", "tied"], ["lost", "lost", "tied", "tied", "tied"])
    check("lost 6 of 10" in d6 and "NOT spent" in d6 and "NOT spent" in dec(["lost"] * 5, ["lost", "lost", "tied", "tied", "tied"]), "decision_cap: exactly 6 lost stands and the 20 runs are not spent")
    check("NOT spent" not in dec(["lost"] * 5, ["lost"] * 5, half_hit=True) and "NOT spent" not in dec(["lost", "lost", "tied", "tied", "tied"], ["won", "won", "tied", "tied", "tied"]), "decision_cap: a split (75 holds) or a withdrawal does not say the runs are not spent")
    plan = {"legs": dict((s, {"n_rivals": 99, "n_gated": 37, "gate_on": True, "precheck": {"rho": 0.5, "ratio": 0.5, "allowed": True}, "picks": {"champ_fwd": "pool_a", "champ_back": "pool_b"}, "rand": ["pool_c"]}) for s in CAP_LEGS)}
    txt = render_score_cap(score_cap({"cells": ch10 + rnd, "missing": []}, old, plan), {"cells": ch10 + rnd, "missing": [{"sym": "EURCHF", "arm": "c05_z", "tier": "rand"}]}, plan, old, {"when": "now", "plan_sha": "abc", "md5": "m"})
    check("PREDICTIONS SCORED BY THEIR TEXT" in txt and "(72) " in txt and "(76) " in txt and "LEG OR LAW" in txt and "SEGMENTS" in txt and "PARENTS PER LEG" in txt and "DECISION (cap05)" in txt and "MISSING ARM CARDS (1)" in txt and "CAVEATS" in txt and "OLD T-479, same halves" in txt and "TABLE 3" in txt and "CANNOT be printed" in txt, "render_score_cap: every section is there")
    lol = chr(10).join(leg_or_law_cap_lines(champ_of(ch10), rand_of(rnd), old))
    check("IN ITS OWN UNITS" in lol and "SAME two halves" in lol and "0.0625" in lol and "CANNOT be printed" in lol and "REFERENCE, the earlier unit" in lol and "OLD whole window" in lol, "leg_or_law_cap_lines: ipc units, the OLD row on the same halves, the n = 5 sentence, the percent reference")
    check(abs(min_sign_p(5) - 0.0625) < 1e-12 and abs(min_sign_p(6) - 0.03125) < 1e-12 and min_sign_p(5) > 0.05 > min_sign_p(6), "min_sign_p: five legs cannot reach 0.05 (0.0625), six legs can (0.03125)")
    c3 = [dict(x, p_ipc=2.0, a_ipc=3.0) for x in champ_of(ch10)[:3]] + [dict(x, p_ipc=-4.0, a_ipc=-3.0) for x in champ_of(ch10)[3:6]]
    check(near(material_ipc(c3, []), 0.05 * 3.0) and material_ipc([], []) is None, "material_ipc: 5 percent of the median |parent value| (median of 2,2,2,4,4,4 is 3)")
    oi = old_effects_ipc({"AUDCAD": {"a": {"ctl": {"ipc": 4.0}, "arm": {"ipc": 1.0}}, "b": {"ctl": {"ipc": 4.0}, "arm": {"ipc": 5.0}}, "whole": {"ctl": {"ipc": 8.0}, "arm": {"ipc": 4.0}}}, "EURCHF": {"a": {"ctl": {"ipc": 1.0}, "arm": {"ipc": 2.0}}}})
    check(near(oi["AUDCAD"], (-3.0 + 1.0) / 2.0) and "EURCHF" not in oi, "old_effects_ipc: the mean of the half A and half B differences (not the whole window), a leg with one half is left out")
    ci, ri = leg_effects_cap_ipc(champ_of(ch10), rand_of(rnd))
    check(sorted(ci) == sorted(ri) and len(ci) == 5 and near(ci["AUDCAD"], sum(d_ipc(x) for x in champ_of(ch10) if x["sym"] == "AUDCAD") / 2.0) and near(ri["AUDCAD"], median([d_ipc(x) for x in rand_of(rnd) if x["sym"] == "AUDCAD"])), "leg_effects_cap_ipc: the mean over the leg's CHAMP cells and the median over its RAND cells, in units, not percent")
    check("allowed" in txt and "champion_A fwd pool_a back pool_b" in txt and "parent cards used: pool" in txt, "render_score_cap: the parents per leg and the pre-check")
    mini = _c("AUDCAD", "a", "lost")
    dd = collect_cap_cells_demo()
    check(dd["n"] == 2 and dd["src"] == ["pool", "rerun"] and dd["missing"] == ["rand"] * RAND_K, "collect_cap: cells from the arm cards, the re-run card as the parent where it exists, the pool card otherwise, missing arms listed")


def collect_cap_cells_demo() -> dict:
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD",))
    r_champ = [r for r in plan["rows"] if r["tier"] == "champ"]
    cat = r_champ[0]["catalog"]
    S["cards"][(cat, r_champ[0]["arm"])] = _arm_card()
    S["cards"][(cat, r_champ[1]["arm"])] = _arm_card()
    rr = [r for r in plan["rows"] if r["tier"] == "rerun"][0]
    S["cards"][(cat, rr["arm"])] = _parent_card()
    data = collect_cap(env, plan, _stub_machine)
    src = [c["par_src"] for c in data["cells"]]
    return {"n": len(data["cells"]), "src": sorted(src), "missing": sorted(r["tier"] for r in data["missing"])}


def _gc(sym, era, lever, word, p_closed=100.0, d_closed=-1.0, d_mark=0.0, p_yearly=0.5, a_yearly=0.5, route="adaptive", stage=1, old_word="lost", floor_ratio=1.0, blocks=None):
    p = _unit(p_closed, 0.0, 50.0, p_yearly)
    a = _unit(p_closed + d_closed, d_mark, 50.0 * floor_ratio, a_yearly)
    return {"sym": sym, "era": era, "lever": lever, "route": route, "stage": stage, "word": word, "old_word": old_word, "p": p, "a": a, "d_closed": d_closed, "d_mark": d_mark, "floor_ratio": floor_ratio, "blocks": blocks if blocks is not None else {"2010H2": d_closed}}


def _off14(words, d_closed=-1.0, old_words=None):
    out = []
    for i, s in enumerate(GATE_PROVEN):
        for j, e in enumerate(ERAS):
            k = 2 * i + j
            out.append(_gc(s, e, "off", words[k], d_closed=d_closed, old_word=(old_words or ["lost"] * 14)[k]))
    return out


def _t_score_gate(check, near) -> None:
    row = {"sym": "AUDCAD", "era": "early", "lever": "off", "route": "adaptive", "stage": 1, "config_patch": {"vol_stop_trade_timing": 0}, "arm": "off", "sub": SUB_G, "control": {"sub": "s1d", "arm": "noop"}, "static": False}
    ap, cp = gate_paths(row)
    check(ap.endswith("AUDCAD_off_2010-05-20_2014-12-01.farm.json.gz") and os.sep + SUB_G + os.sep in ap and cp.endswith("AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz") and os.sep + "s1d" + os.sep in cp, "gate_paths: the arm document and its control document")
    srow = dict(row, static=True, route="static", sub=SUB_GS, control={"sub": "s1e", "arm": "noop"})
    check(gate_paths(srow)[0].endswith("AUDCAD_off_2010-05-20_2014-12-01.farm.json.gz") and os.sep + SUB_GS + os.sep in gate_paths(srow)[0], "gate_paths: the static twin lives in its own sub")
    p, a = _unit(100.0, 10.0, 50.0, 0.5), _unit(90.0, 30.0, 40.0, 0.6)
    c = gate_cell(dict(row, stage=1), p, a, {"2010H2": -10.0})
    check(c["word"] == "won" and c["old_word"] == "won" and near(c["d_closed"], -10.0) and near(c["d_mark"], 20.0) and near(c["floor_ratio"], 0.8) and c["p"]["trades"] == 100 and c["blocks"] == {"2010H2": -10.0}, "gate_cell: the words, closed profit and end mark as differences, the floor ratio")
    c2 = gate_cell(dict(row), _unit(100.0, 0.0, 50.0, 0.5), _unit(100.0, 0.0, 0.0, 0.5), {})
    check(c2["floor_ratio"] == 0.0 and c2["word"] == "tied" and gate_cell(row, _unit(1.0, 0.0, 0.0, None), _unit(1.0, 0.0, 10.0, 0.5), {})["word"] is None, "gate_cell: a zero arm floor, a missing yearly ratio has no word")
    check(gate_cell(row, _unit(1.0, 0.0, 0.0, 0.5), _unit(1.0, 0.0, 10.0, 0.5), {})["floor_ratio"] is None, "gate_cell: a zero control floor has no floor ratio")
    check(old_rule_word(p, a) == "won" and old_rule_word(_unit(100.0, 0.0, 40.0, 0.5), _unit(50.0, 0.0, 50.0, 0.5)) == "lost" and old_rule_word(_unit(0.0, 0.0, 0.0, 0.0), _unit(0.0, 0.0, 0.0, 0.0)) == "split", "old_rule_word: the floor-first rule on units (a zero floor gives ratio 0)")
    cells = _off14(["won"] * 5 + ["tied"] * 4 + ["lost"] * 5)
    check(len(gate_group(cells, "off")) == 14 and gate_group(cells, "off", "static") == [] and gate_group(cells, "eqvol") == [], "gate_group: lever, route and stage")
    check(pred77_value(cells) == 0.01 and pred77_value([]) is None and pred77_value([_gc("A", "early", "off", "tied", p_closed=0.0)]) is None, "pred77_value: the median |d closed| / |closed of the control|; a zero control is skipped")
    s = dict((i["id"], i) for i in score_gate({"cells": cells + [_gc(s_, e, "eqvol", "lost") for s_ in GATE_PROVEN[:6] for e in ERAS], "missing": []}))
    check(s[77]["hit"] is True and s[78]["hit"] is True and s[79]["hit"] is True and [i for i in s] == [77, 78, 79], "score_gate: three items, all hit on the base case")
    def p77(d_closed):
        return dict((i["id"], i) for i in score_gate({"cells": _off14(["tied"] * 14, d_closed=d_closed), "missing": []}))[77]["hit"]
    check((p77(-2.99), p77(-3.0), p77(-5.0)) == (True, False, False), "(77): the median share must be strictly below 3 percent")
    def p78(n):
        return dict((i["id"], i) for i in score_gate({"cells": _off14(["won"] * n + ["tied"] * (14 - n)), "missing": []}))[78]["hit"]
    check((p78(5), p78(6)) == (True, False), "(78): at most 5 wins hits, 6 misses")
    def p79(n):
        cs = [_gc(s_, e, "eqvol", "lost" if k < n else "won") for k, (s_, e) in enumerate((s_, e) for s_ in GATE_PROVEN[:6] for e in ERAS)]
        return dict((i["id"], i) for i in score_gate({"cells": cs, "missing": []}))[79]
    check((p79(8)["hit"], p79(7)["hit"]) == (True, False) and "lost or tied in 8 of 12" in p79(8)["value"], "(79): 8 of 12 losses or ties hit, 7 miss")
    ties = [_gc(s_, e, "eqvol", "tied") for s_ in GATE_PROVEN[:6] for e in ERAS]
    check(dict((i["id"], i) for i in score_gate({"cells": ties, "missing": []}))[79]["hit"] is True, "(79): ties count with losses")
    none_ = dict((i["id"], i) for i in score_gate({"cells": [], "missing": []}))
    check(none_[77]["hit"] is None and none_[78]["hit"] is None and none_[79]["hit"] is None, "score_gate: no cells, not scorable")
    inc = dict((i["id"], i) for i in score_gate({"cells": cells, "missing": [{"stage": 1}]}))
    check(all(inc[i].get("incomplete") for i in (77, 78, 79)), "score_gate: a missing stage-1 document makes the items INCOMPLETE")
    inc3 = dict((i["id"], i) for i in score_gate({"cells": cells, "missing": [{"stage": 3}]}))
    check(not any(inc3[i].get("incomplete") for i in (77, 78, 79)), "score_gate: a missing extension document does not")
    # per pair
    allc = _off14(["won", "won"] + ["tied"] * 12) + [_gc(s_, e, "eqvol", "tied") for s_ in GATE_PROVEN[:6] for e in ERAS]
    pl, exp, obs = per_pair_gate(allc)
    check(len(pl) == 7 and "AUDCAD" in pl[0] and "WON in both" in pl[0] and obs == 12 and near(exp, sum(a_ + (b_ or 0.0) for a_, b_ in PER_LEG_GATE.values())), "per_pair_gate: the pair that won in both eras is named, 12 of 13 observed")
    check(per_pair_gate([])[1] == 0.0 and "n/a" in per_pair_gate([])[0][0], "per_pair_gate: no cell, nothing expected")
    # segments
    cs = _off14(["won", "lost"] * 7)
    seg = "\n".join(segments_gate(cs, "off"))
    check("all 7 / 7" in seg and "without AUDCAD 6 / 6" in seg and "era early" in seg and "era mid" in seg and "2010H2 carries 1.00" in seg and "the fewest (era, half-year) blocks" in seg, "segments_gate: leave-one-pair-out, the eras, the tape-start share, the few blocks")
    check("no cell" in "\n".join(segments_gate([], "off")), "segments_gate: no cell")
    # tables, effects
    old = {"AUDCAD": {"base": {"income": 100.0, "floor": 50.0, "trades": 10}, "off": {"income": 90.0, "floor": 60.0, "trades": 9}}}
    tb = "\n".join(table_gate(cs, "off", "adaptive", 1, old))
    check("TABLE  off, adaptive route, stage 1" in tb and "POOLED (reference only)" in tb and "100->90, 50->60, 10->9 lost" in tb and tb.count("AUDCAD") == 2, "table_gate: pair first, the era inside, the old row beside, a pooled reference")
    eff = gate_effects([_gc("A", "early", "off", "tied", p_yearly=0.5, a_yearly=0.7), _gc("A", "mid", "off", "tied", p_yearly=0.5, a_yearly=0.4), _gc("B", "early", "off", "tied", p_yearly=None, a_yearly=0.4)], "off")
    check(list(eff) == ["A"] and near(eff["A"], 0.1), "gate_effects: the change of the yearly ratio summed over the eras, a missing ratio skipped")
    # decision
    def dec(n):
        return "\n".join(decision_gate(_off14(["tied"] * 14, old_words=["won"] * n + ["lost"] * (14 - n))))
    check("WITHDRAWN" in dec(8) and "WITHDRAWN" not in dec(7) and "SPLIT" in dec(7) and "SPLIT" in dec(4) and "CONFIRMED" in dec(3) and BORDER in dec(3) and "PENDING" in "\n".join(decision_gate(cs[:5])), "decision_gate: 8 or more won withdraws, 3 or fewer confirms, between is split, fewer than 14 cells is pending")
    items = score_gate({"cells": cs + [_gc("EURUSD", "early", "off", "tied", route="adaptive", stage=3)] + [_gc("AUDCAD", "early", "off", "tied", route="static", stage=2)], "missing": [{"sym": "NZDCHF", "era": "mid", "route": "adaptive", "lever": "off", "stage": 3}]})
    txt = render_score_gate(items, {"cells": cs + [_gc("EURUSD", "early", "off", "tied", route="adaptive", stage=3)] + [_gc("AUDCAD", "early", "off", "tied", route="static", stage=2)], "missing": [{"sym": "NZDCHF", "era": "mid", "route": "adaptive", "lever": "off", "stage": 3}]},
                            [], old, {"when": "now", "plan_sha": "abc", "md5": "m"})
    check("PREDICTIONS SCORED BY THEIR TEXT" in txt and "LEG OR LAW" in txt and "SEGMENTS of the 'off' cells" in txt and "PER PAIR" in txt and "DECISION (gate_eras)" in txt and "EXTENSION" in txt and "MISSING DOCUMENTS (1)" in txt and "stage 2" in txt, "render_score_gate: every section is there")
    # collect_gate with fake units and documents
    genv, G, gcfg = _gate_world()
    rows, _n = build_gate_plan(genv)
    genv.unit_of = lambda path, sym, era: None if sym == "USDJPY" else (_unit(100.0, 0.0, 50.0, 0.5) if "noop" in path else _unit(99.0, 0.0, 50.0, 0.5))
    genv.doc_cycles = lambda path: [("2010-06-01T00:00:00", 5.0 if "noop" not in path else 4.0)]
    data = collect_gate(genv, [r for r in rows if r["stage"] == 1])
    check(len(data["cells"]) == 24 and len(data["missing"]) == 2 and data["cells"][0]["blocks"] == {"2010H1": 1.0} and data["cells"][0]["lever"] in ("off", "eqvol"), "collect_gate: 24 cells, the two USDJPY off rows missing, the closed-profit blocks from the documents' cycles")
    check(all(r["lever"] != "noop" for r in data["missing"]) and collect_gate(genv, [r for r in rows if r["lever"] == "noop"])["cells"] == [], "collect_gate: noop rows are controls, not cells")


def _t_misc(check, near) -> None:
    pl = "\n".join(prediction_lines())
    check(all("(%d) p=" % i in pl for i in range(70, 80)) and PRED_STAMP in pl and "DECISION RULES" in pl and "PER LEG, cap05" in pl and "PER PAIR, gate_eras" in pl and [i for i, _p, _t in PRED] == list(range(70, 80)), "prediction_lines: ten numbered predictions with probabilities, the per-leg tables, the decision rules")
    check(all(0.0 < p < 1.0 for _i, p, _t in PRED) and re.match(r"^\d\d:\d\d \d\d\.\d\d\.2026$", PRED_STAMP) is not None, "the probabilities are beliefs between 0 and 1 and the stamp is a time of 2026")
    check(set(PER_LEG_CAP) == set(CAP_LEGS) and set(PER_LEG_GATE) == set(GATE_PROVEN), "the per-leg tables name the five cap legs and the seven proven pairs")
    frozen = "|".join("%d:%.2f:%s" % (i, p, t) for i, p, t in PRED) + "||" + json.dumps(PER_LEG_CAP, sort_keys=True) + "||" + json.dumps(PER_LEG_GATE, sort_keys=True) + "||" + "|".join(DECISIONS) + "||" + PRED_STAMP
    check(hashlib.md5(frozen.encode("utf-8")).hexdigest() == PRED_DIGEST, "the written predictions, per-leg tables, decision rules and stamp are the ones written at %s, before the first job: any edit fails this check" % PRED_STAMP)
    check((P72_MIN, P73_LO, P73_HI, P74_MAX, P75_A, P75_B, P76_MIN, P77_MAX, P78_MAX, P79_MIN) == (8, 5, 8, 3, 3, 2, 7, 0.03, 5, 8), "the bars of the written predictions")
    check(rel(os.path.join(ROOT, "docs", "reports", "x.txt")) == "docs/reports/x.txt", "rel: repository-relative with forward slashes")
    check(len(script_md5()) == 12, "script_md5")
    check(SIDE_OF == {"AUDCAD": "sell", "EURCHF": "sell", "EURGBP": "buy", "GBPCHF": "sell", "NZDUSD": "buy"} and CAP_LEGS == tuple(SIDE_OF) and set(GATE_PROVEN) == set(S1.PAIRS) and ERAS == ("early", "mid"), "the legs, sides and eras")
    check(DATE_FROM == "2022-06-01" and DATE_TO == "2026-07-01" and DEPOSIT == 90000.0 and CAP_K == 0.5 and CAP_FIELDS == ("max_lot_base_buy", "max_lot_base_sell"), "the pool window, the dose and the cap fields")
    cav = "\n".join(caveat_lines())
    check("DEBT %s" % OWNER in cav and BORDER in cav and cav.count("DEBT") >= 4 and "ONE tape" in cav, "caveat_lines: every caveat is a DEBT with an owner or a typed limit of the corpus")
    # the pre-check report
    sels = {"AUDCAD": select_leg("AUDCAD", _pool(4), "pool_champ"), "EURCHF": select_leg("EURCHF", _pool(2), "pool_champ")}
    stored = {"AUDCAD": {"forward": {"honest": "pool_04"}, "back": {"honest": "pool_zz"}}, "EURCHF": {"forward": {"honest": "pool_08"}, "back": {"honest": "pool_01"}}}
    L = "\n".join(precheck_lines(sels, stored))
    check("FORBIDDEN" in L and "ranking allowed on 0 of 2 legs" in L and "AUDCAD back: today pool_01, stored in T274_honest_pool.json pool_zz" in L and "AUDCAD forward" not in L and "pool_04 4.000 -> 5.000" in L, "precheck_lines: the pre-check per leg and the names that differ from the stored report")
    check("all equal" in "\n".join(precheck_lines({"EURCHF": sels["EURCHF"]}, {"EURCHF": stored["EURCHF"]})) and "stored" not in "\n".join(precheck_lines(sels, None)).split("The registry")[0].split("legs")[-1], "precheck_lines: all equal, or no stored report")
    # read_pool_rows with a temp directory, a cache and a counting reader
    with tempfile.TemporaryDirectory() as td:
        cat = os.path.join(td, "T274_POOL_SELL_AUDCAD_PAD0p30")
        os.makedirs(cat)
        for nm in ("pool_bbb", "pool_aaa", "pool_ccc"):
            with io.open(os.path.join(cat, nm + ".json"), "w", encoding="utf-8") as f:
                json.dump(_parent_card(cfg={"max_lot_base_buy": 5.0, "max_lot_base_sell": 6.0}), f)
        with io.open(os.path.join(cat, "other.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        reads = []

        def reader(p):
            reads.append(os.path.basename(p))
            with io.open(p, encoding="utf-8") as f:
                return json.load(f)
        cache = os.path.join(td, "logs", "pool.json")
        msgs = []
        rows = read_pool_rows(cat, "AUDCAD", "sell", cache, reader, lambda card, sym, name: name != "pool_bbb", msgs.append)
        check([r["name"] for r in rows] == ["pool_aaa", "pool_bbb", "pool_ccc"] and [r["pass"] for r in rows] == [True, False, True] and len(reads) == 3 and os.path.exists(cache), "read_pool_rows: pool cards only, sorted, passport verdicts, the cache written")
        check(config_of({"config": {"a": 1, "symbol": "X"}}) == {"a": 1} and config_of({}) == {} and config_of(None) == {}, "config_of: the config without the symbol")
        check(rows[0]["cap"] == [5.0, 6.0] and rows[0]["core"] == POOL_CORE and near(rows[0]["a"]["ipf"], 5.5) and rows[0]["sec"] == 500.0 and rows[0]["mem"] == 9000.0, "read_pool_rows: the row holds the halves, the cap fields, the core, the seconds and the memory")
        rows2 = read_pool_rows(cat, "AUDCAD", "sell", cache, reader, lambda card, sym, name: True, msgs.append)
        check(len(reads) == 3 and rows2 == rows, "read_pool_rows: a valid cache is used and no card is read")
        with io.open(os.path.join(cat, "pool_ddd.json"), "w", encoding="utf-8") as f:
            json.dump(_parent_card(cfg={}), f)
        rows3 = read_pool_rows(cat, "AUDCAD", "sell", cache, reader, lambda card, sym, name: True, msgs.append)
        check(len(rows3) == 4 and len(reads) == 7, "read_pool_rows: a new card invalidates the cache")
        empty = os.path.join(td, "empty")
        os.makedirs(empty)
        try:
            read_pool_rows(empty, "AUDCAD", "sell", cache, reader, lambda *a: True, msgs.append)
            check(False, "read_pool_rows: no cards must stop")
        except SystemExit:
            check(True, "")
        check(summarize_card({"payload": {"cycles": [], "hourly_curves": {}}}, "AUDCAD", "sell", "pool_x", lambda *a: True) is None, "summarize_card: no curve, no row")
        check(card_file(cat, "pool_aaa").endswith("pool_aaa.json") and card_file(cat, "nope") is None, "card_file")
        check(pool_signature(cat, [os.path.join(cat, "pool_aaa.json")], "x") != pool_signature(cat, [os.path.join(cat, "pool_aaa.json")], "y") and len(code_fp()) == 12, "pool_signature and code_fp")
        # commands on fakes: plan, check-plan, cost, progress, precheck
        env, S = _env_cap()
        env.stored_fn = lambda: {}
        g = globals()
        saved = dict((k, g[k]) for k in ("PLAN_PATH", "PRECHECK_REPORT"))
        g["PLAN_PATH"], g["PRECHECK_REPORT"] = os.path.join(td, "plan_%s.json"), os.path.join(td, "pre.txt")
        try:
            out_path = os.path.join(td, "cap.json")
            rc = cmd_plan(env, "cap05", out_path)
            check(rc == 0 and os.path.exists(out_path) and len(load_json(out_path)["rows"]) == 5 * (2 + RAND_K + 2) and any("cap05: stage 1 champ 10" in m for m in S["out"]), "cmd_plan cap05: five legs, 45 rows (10 CHAMP + 25 RAND + 10 re-runs), written")
            envb = Env(**dict(env.__dict__, problems=lambda s, c: ["bad"]))
            out2 = os.path.join(td, "cap_bad.json")
            check(cmd_plan(envb, "cap05", out2) == 1 and not os.path.exists(out2), "cmd_plan cap05: a plan that fails its lint is not written")
            genv, _c, _g = _gate_world()
            gout = os.path.join(td, "gate.json")
            msgs2 = []
            genv.out = msgs2.append
            check(cmd_plan(genv, "gate_eras", gout) == 0 and len(load_json(gout)) == 76 and any("gate_eras: stage 1" in m for m in msgs2), "cmd_plan gate_eras: 76 rows written")
            check(cmd_plan(Env(**dict(genv.__dict__, problems=lambda s, c: ["bad"])), "gate_eras", os.path.join(td, "g2.json")) == 1 and not os.path.exists(os.path.join(td, "g2.json")), "cmd_plan gate_eras: a plan whose rows fail validate() is refused and not written")
            try:
                cmd_plan(env, "weird", None)
                check(False, "cmd_plan: an unknown plan must stop")
            except SystemExit:
                check(True, "")
            S["out"].clear()
            check(cmd_check_plan(env, out_path) == 0 and any("cap05 plan" in m for m in S["out"]), "cmd_check_plan: a clean cap05 plan")
            msgs2.clear()
            check(cmd_check_plan(genv, gout) == 0 and any("gate_eras plan" in m for m in msgs2) and any("76 of 76 jobs still to run" in m for m in msgs2), "cmd_check_plan: a clean gate_eras plan")
            check(cmd_check_plan(Env(**dict(env.__dict__, flags_fn=lambda: ["--zzz"])), out_path) == 1, "cmd_check_plan: a plan whose flags changed fails")
            S["out"].clear()
            genv.doc_seconds = lambda sub, sym, arm, era: 100.0
            env.doc_seconds = genv.doc_seconds
            write_json(load_json(out_path), g["PLAN_PATH"] % "cap05")
            write_json(load_json(gout), g["PLAN_PATH"] % "gate_eras")
            check(cmd_cost(env) == 0 and any("COST" in m for m in S["out"]) and any("cap05 on OUR tape" in m for m in S["out"]) and any("gate_eras on the HISTORY path" in m for m in S["out"]) and any("WHERE IT RUNS" in m for m in S["out"]), "cmd_cost: both tables from the plan files, and where the parts run")
            S["out"].clear()
            check(cmd_cost(env, [os.path.join(td, "none.json")]) == 0 and any("no plan file" in m for m in S["out"]), "cmd_cost: a missing plan file is said")
            S["out"].clear()
            S["cards"][("run_catalog/T619_CAP05_SELL_AUDCAD_PAD0p30", load_json(out_path)["rows"][0]["arm"])] = _arm_card()
            envp = Env(**dict(env.__dict__, plan_jobs=genv.plan_jobs, written=lambda j: j["key"].endswith("2010-05-20")))
            check(cmd_progress(envp) == 0 and any("cap05 cards present 1 of 45" in m for m in S["out"]) and any("gate_eras: " in m and "of 76 farm documents written" in m for m in S["out"]), "cmd_progress: the cap05 cards and the gate_eras documents present")
            envq = Env(**dict(env.__dict__, stored_fn=lambda: stored))
            check(cmd_precheck(envq, g["PRECHECK_REPORT"]) == 0 and "T-619: THE PRE-CHECK" in open(g["PRECHECK_REPORT"], encoding="utf-8").read() and "ranking allowed on" in open(g["PRECHECK_REPORT"], encoding="utf-8").read(), "cmd_precheck: the report is written")
        finally:
            g.update(saved)
    check(sels_of(Env(pool_rows=lambda s, side: _pool(2), champion_key=lambda s: "pool_champ"), ("AUDCAD",))["AUDCAD"]["picks"]["champ_fwd"] == "pool_08", "sels_of")
    e = Env()
    check(callable(e.get_farm) and e.flags_fn is real_flags and e.calibration_fn is real_calibration and e.pool_catalog("AUDCAD").endswith("T274_POOL_SELL_AUDCAD_PAD0p30"), "Env: the defaults are the real world")
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "t.txt")
        check(real_text(pth) is None and real_meta(pth) is None, "real_text / real_meta: a missing file is None")
        with io.open(pth, "w", encoding="utf-8") as f:
            f.write("abc")
        with io.open(pth + ".meta.json", "w", encoding="utf-8") as f:
            f.write('{"seconds": 7}')
        check(real_text(pth) == "abc" and real_meta(pth) == {"seconds": 7}, "real_text / real_meta: read")
    check(tree_or_na(Env(tree_fn=lambda: "abc")) == "abc" and tree_or_na(Env(tree_fn=lambda: 1 / 0)) == "n/a", "tree_or_na")


def _mutated(plan, env, fn):
    p = json.loads(json.dumps(plan))
    fn(p)
    return lint_cap(p, env)


def _t_gaps1(check, near) -> None:
    """Cards, blocks, selection, constants, files: the cases the first self-test left to chance (found by the strict mutants)."""
    check(fewest_blocks({"a": 4.0, "b": 3.0, "c": 3.0}) == (2, 7.0, 10.0), "fewest_blocks: 4 of 10 is not half, 7 is (two blocks)")
    check(fewest_blocks({"a": -4.0, "b": -3.0, "c": -3.0}) == (2, -7.0, -10.0), "fewest_blocks: the same in the negative direction")
    check(fewest_blocks({"a": 1.0, "b": 1.0, "c": 1.0, "d": 1.0})[0] == 2, "fewest_blocks: blocks of 1 are counted (a block of 1 is not 'nothing')")
    hh = floor_halves(_card([(720, 1000.0)], _fl(), _fm()), "sell")
    check(near(hh["a"]["closed"], 0.0) and near(hh["b"]["closed"], 1000.0), "floor_halves: a cycle that closes exactly at the cut belongs to half B")
    nn = _card([], _fl(), _fm(), cycles_extra=[{"close_time": _iso(START_EP + 100 * DAY), "profit": None, "closed": True}])
    check(near(floor_halves(nn, "sell")["a"]["closed"], 0.0), "floor_halves: a cycle without a profit adds nothing")
    flat = {"payload": {"cycles": [], "hourly_curves": {}, "tick_count": 1000}}
    par, arm = _parent_card(), _arm_card()
    check(not make_cells("A", "sell", "champ", ["fwd"], "p", par, flat, _stub_machine)[0]["valid"] and not make_cells("A", "sell", "champ", ["fwd"], "p", flat, arm, _stub_machine)[0]["valid"], "make_cells: a missing curve in either card invalidates the cell")
    arm2 = _arm_card()
    for k in arm2["payload"]["hourly_curves"]["long"]:
        arm2["payload"]["hourly_curves"]["long"][k] = arm2["payload"]["hourly_curves"]["long"][k][:48]
    c2 = make_cells("A", "sell", "champ", ["fwd"], "p", par, arm2, _stub_machine)[0]
    check(not c2["valid"] and "cut" in c2["why"], "make_cells: a piggy cut that differs alone invalidates the cell")
    check(arm_key("pool_ab_cd") == "c05_ab_cd" and arm_key("pool_ab_cd", "rr") == "rr_ab_cd", "arm_key: everything after the first underscore is kept")
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "x", "t.json")
        write_json({"b": 1, "a": chr(233)}, pth)
        txt = io.open(pth, encoding="utf-8").read()
        check(txt.index('"a"') < txt.index('"b"') and "\\u00e9" in txt and txt.startswith('{\n "a"'), "write_json: sorted keys, ASCII only, indent 1")
    check(code_fp() != hashlib.md5(b"nosource").hexdigest()[:12], "code_fp: the source of the row builder is readable")
    s3 = select_leg("AUDCAD", _pool(3), "pool_champ")
    check(s3["gate_on"] and s3["n_gated"] == 3 and not select_leg("AUDCAD", _pool(2), "pool_champ")["gate_on"], "select_leg: exactly GATE_MIN passers switch the gate on")
    check((RAND_SEED, GATE_MIN, START_S, MATERIAL, MATERIAL_GATE, SCHEMA, RAND_K) == (619, 3, 45.0, 5.0, 0.05, 1, 5), "the design constants (seed, gate minimum, start rate, materiality bars, schema, random parents)")
    ok_rows = [_prow("pool_champ", 9.0, 9.0)] + [_prow("pool_%02d" % i, float(i), float(i), ok=False) for i in range(1, 9)]
    allowed = select_leg("AUDCAD", ok_rows, "pool_champ")
    check(allowed["precheck"]["allowed"] is True, "select_leg: a ranking that carries over is allowed")
    L = "\n".join(precheck_lines({"AUDCAD": allowed, "EURCHF": select_leg("EURCHF", _pool(2), "pool_champ")}, None))
    check("ranking allowed on 1 of 2 legs" in L and "allowed" in L.split("\n")[2], "precheck_lines: the count of legs where ranking is allowed")
    check(median([1, 2, 3, 4, 5, 6]) == 3.5 and median([5, 1, 3, 2, 4]) == 3 and median([7]) == 7, "median: odd and even counts")
    check(rand_of([_c("A", "a", "lost", tier="rand"), dict(_c("A", "a", "lost", tier="rand"), valid=False), _c("A", "a", "lost")]) == [_c("A", "a", "lost", tier="rand")], "rand_of: valid RAND cells only")
    check(champ_of([dict(_c("A", "a", "lost"), valid=False), _c("A", "a", "lost", tier="rand")]) == [], "champ_of: valid CHAMP cells only")
    cs1 = cycle_stats([{"a": 1}], [{"a": 2}])
    check(near(cs1["share"], 1.0) and cs1["n_differ"] == 1, "cycle_stats: one differing position of one is share 1")
    e = Env(farm="F")
    check(e.get_farm() == "F", "Env.get_farm: an existing farm object is returned as it is")
    for pc in (lambda *a: None, lambda *a: {"payload": {}}):
        try:
            Env(parent_card=pc).parent_config("AUDCAD", "sell", "pool_x")
            check(False, "Env.parent_config: a missing card or config must stop")
        except SystemExit:
            check(True, "")
    check(Env(parent_card=lambda *a: {"config": {"a": 1, "symbol": "S"}}).parent_config("AUDCAD", "sell", "pool_x") == {"a": 1}, "Env.parent_config: the config without the symbol")


def _t_gaps2(check, near) -> None:
    """Lint, cost and the commands."""
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD", "EURCHF"))
    check(any(n == "legs not in the plan: EURGBP,GBPCHF,NZDUSD" for n in lint_cap(plan, env)["notes"]) and not any("core" in n for n in lint_cap(plan, env)["notes"]), "lint_cap: the legs the plan lacks are named, a parent on the pool core gives no core note")
    check("not the arm catalog" in _probs(_mutated(plan, env, lambda p: p["rows"][0].update(pool_catalog="run_catalog/X"))), "lint_cap: the pool catalog of a row must be this pool's")
    cfg_np = _toy_cfg(12.0)
    cfg_np.pop("spread_pad_pips")

    def pc(sym, side, name):
        c = _parent_card(cfg=dict(cfg_np), flags=["--f"])
        c["payload"]["spread_pad_pips"] = 0.0
        return c
    check("config pad" not in _probs(lint_cap(plan, Env(**dict(env.__dict__, parent_card=pc)))), "lint_cap: a config without a pad against a payload pad of 0 is consistent")
    check(sum(1 for ch in [p for p in lint_cap(plan, Env(**dict(env.__dict__, problems=lambda s, c: ["x" * 300])))["problems"] if "validate()" in p][0] if ch == "x") == 160, "lint_cap: a validate() message is cut at 160 characters")

    def boom(sym, cfg, fl):
        raise RuntimeError("Z" * 300)
    check(sum(1 for ch in [p for p in lint_cap(plan, Env(**dict(env.__dict__, fp_fn=boom)))["problems"] if "cannot be computed" in p][0] if ch == "Z") == 100, "lint_cap: a fingerprint error is cut at 100 characters")
    check("rebuild the plan" in _probs(_mutated(plan, env, lambda p: p["legs"]["AUDCAD"].update(champion="pool_zzzz"))), "lint_cap: another champion in the leg record")
    check("rebuild the plan" in _probs(_mutated(plan, env, lambda p: p["legs"]["AUDCAD"]["picks"].update(champ_fwd="pool_zz"))), "lint_cap: another pick in the leg record")
    check("rebuild the plan" in _probs(_mutated(plan, env, lambda p: p["legs"]["AUDCAD"].update(rand=["pool_zz"]))), "lint_cap: other random parents in the leg record")
    # lint_gate: one broken condition at a time
    genv, _c0, _g0 = _gate_world()
    rows, _n = build_gate_plan(genv)

    def lg(fn, e=genv):
        rr = json.loads(json.dumps(rows))
        fn(rr)
        return lint_gate(rr, e)
    check("outside the design" in _probs(lg(lambda rr: rr[0].update(era="weird"))), "lint_gate: an era outside the design alone")
    check("outside the design" in _probs(lg(lambda rr: rr[0].update(kind="x"))), "lint_gate: a kind outside the design alone")
    check("disagree" in _probs(lg(lambda rr: rr[0].update(route="weird"))), "lint_gate: an unknown route alone")
    check("disagree" in _probs(lg(lambda rr: rr[0].update(static=True))), "lint_gate: a static flag that disagrees with the route alone")
    check("no control named" in _probs(lg(lambda rr: rr[0]["control"].update(arm="zzz"))), "lint_gate: a control that is not a noop")
    check("no control named" in _probs(lg(lambda rr: rr[0]["control"].update(sub=""))), "lint_gate: a control without a sub")
    check(lg(lambda rr: rr[0].pop("lever"))["to_run"] == 0, "lint_gate: a plan with a problem has no jobs to run")
    rep_v = lg(lambda rr: None, Env(**dict(genv.__dict__, problems=lambda s, c: ["x" * 300])))
    check(sum(1 for ch in [p for p in rep_v["problems"] if "validate()" in p][0] if ch == "x") == 160, "lint_gate: a validate() message is cut at 160 characters")

    def bad_files(j):
        raise OSError("Y" * 300)
    rep_f = lint_gate(rows, Env(**dict(genv.__dict__, files_of=bad_files)))
    check(sum(1 for ch in [p for p in rep_f["problems"] if "cannot be resolved" in p][0] if ch == "Y") == 120 and "AUDCAD 2010-05-20..2014-12-01: the tape files cannot be resolved" in [p for p in rep_f["problems"] if "cannot be resolved" in p][0], "lint_gate: a tape error is cut at 120 characters and names the pair and the window")
    many = Env(**dict(genv.__dict__, files_of=lambda j: [{"rel": "f%d_%s" % (i, j["sym"])} for i in range(5)], manifest=lambda: {"files": {}}))
    msg = [p for p in lint_gate(rows, many)["problems"] if "AUDCAD" in p][0]
    check("AUDCAD 2010-05-20..2014-12-01:" in msg and msg.count(", ") == 2, "lint_gate: the cell is named by pair and window, at most three tape files are listed")
    # cost
    plan_c = {"rows": [{"stage": 1, "sym": "AUDCAD", "est_s": 600.0}, {"stage": 1, "sym": "AUDCAD", "est_s": 300.0}, {"stage": 1, "sym": "EURCHF", "est_s": 400.0}, {"stage": 2, "sym": "AUDCAD", "est_s": 100.0}, {"stage": 3, "sym": "EURCHF", "est_s": None}]}
    cc = cap_cost(plan_c, lambda sym: 12500.0)
    check([x["stage"] for x in cc] == [1, 2, 3] and near(cc[2]["worker_s"], 0.0), "cap_cost: stage 3 is costed, a missing estimate is zero")
    check(cap_cost({"rows": [{"stage": 1, "sym": "A", "est_s": 10.0}]}, lambda s: 500000.0)[0]["fleet"] == 1, "cap_cost: a price no memory can carry still leaves one worker")
    cl = cost_lines(cc, [])
    row1 = [x for x in cl if x.startswith("    1 ")][0]
    tot = [x for x in cl if x.startswith("    total")][0]
    check("0.36" in row1 and "0.28" in row1 and "  600" in row1 and "12500" in row1 and "0.39" in tot and "0.31" in tot, "cost_lines: worker-hours and wall hours of the cap05 stages and their total")
    rows_g = [{"stage": 2, "era": "early", "sym": "A", "route": "adaptive"}] + [{"stage": 1, "era": "mid", "sym": "A", "route": "adaptive"}] * 6 + [{"stage": 1, "era": "early", "sym": "A", "route": "adaptive"}] * 12
    gg = gate_cost(rows_g, lambda sym, era, route: None)
    check([(x["stage"], x["era"]) for x in gg] == [(1, "early"), (1, "mid"), (2, "early")], "gate_cost: groups in the order of launch (stage, then the early era)")
    check(gate_cost(rows_g[:1], lambda s, e, r: 100.0, farm_gb=10.0)[0]["fleet"] == 1, "gate_cost: a farm too small for one job still leaves one worker")
    gl = cost_lines([], gg)
    gtot = [x for x in gl if x.startswith("    total")][0]
    grow = [x for x in gl if x.startswith("    1       early")][0]
    check("0.50" in grow and "0.18" in grow and "1.09" in gtot and "0.38" in gtot, "cost_lines: worker-hours and wall hours of the gate groups and their total")
    # commands
    with tempfile.TemporaryDirectory() as td:
        g = globals()
        saved = dict((k, g[k]) for k in ("PLAN_PATH",))
        g["PLAN_PATH"] = os.path.join(td, "plan_%s.json")
        try:
            env2, S2 = _env_cap()
            full = build_cap_plan(env2)
            write_json(full, os.path.join(td, "cap.json"))
            S2["out"].clear()
            check(cmd_check_plan(env2, os.path.join(td, "cap.json")) == 0 and any("= 45 jobs" in m for m in S2["out"]), "cmd_check_plan: a clean cap05 plan prints its counts")
            bad = json.loads(json.dumps(full))
            bad["window"] = ["2022-06-01", "2026-07-15"]
            write_json(bad, os.path.join(td, "bad.json"))
            S2["out"].clear()
            check(cmd_check_plan(env2, os.path.join(td, "bad.json")) == 1 and any("= 45 jobs" in m for m in S2["out"]), "cmd_check_plan: a plan with a problem still prints its counts")
            write_json({"name": "gate", "schema": 1, "rows": []}, os.path.join(td, "foreign.json"))
            S2["out"].clear()
            check(cmd_check_plan(env2, os.path.join(td, "foreign.json")) == 1 and any("): ?" in m for m in S2["out"]), "cmd_check_plan: a foreign dict prints '?' for its counts")
            write_json(full, g["PLAN_PATH"] % "cap05")
            first = full["rows"][0]
            S2["cards"][(first["catalog"], first["arm"])] = _arm_card()
            S2["out"].clear()
            cmd_progress(env2)
            lines = [m for m in S2["out"] if m.startswith("[T-619] cap05 AUDCAD")]
            check(len(lines) == 1 and "%s present" % first["arm"] in lines[0] and lines[0].count("present") == 1 and not any(m.startswith("[T-619] cap05 EURCHF") and "present" in m for m in S2["out"]), "cmd_progress: the arms of each leg and which of them have a card")
            genv.out = lambda m: None
            gro, _n2 = build_gate_plan(genv)
            write_json(gro, g["PLAN_PATH"] % "gate_eras")
            S2["out"].clear()
            envp = Env(**dict(env2.__dict__, plan_jobs=genv.plan_jobs, written=lambda j: j["key"].endswith("2010-05-20")))
            cmd_progress(envp)
            check(any("38 of 76 farm documents written" in m for m in S2["out"]), "cmd_progress: the written documents are counted")
            # the cost of a plan file with static rows only is read from the S1e documents
            write_json([r for r in gro if r["route"] == "static"], g["PLAN_PATH"] % "gate_eras")
            S2["out"].clear()
            env2.doc_seconds = lambda sub, sym, arm, era: {"s1d": 100.0, "s1e": 200.0}.get(sub)
            cmd_cost(env2)
            tl = [m for m in S2["out"] if m.startswith("    total") and m.split()[1] == "38"]
            check(len(tl) == 1 and "2.11" in tl[0], "cmd_cost: the static documents are costed from the S1e controls (38 jobs x 200 s = 2.11 hours)")
            # the launchers: the wait given and the exact summary
            env3, S3 = _env_cap()
            waited = []
            env3.wait_for_memory = lambda farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None: (waited.append(max_wait_s) or (True, 100.0))
            cap_path = os.path.join(td, "capl.json")
            write_json(build_cap_plan(env3, legs=("AUDCAD", "EURCHF")), cap_path)
            S3["fail"] = {"EURCHF:c05_01"}
            rc = cmd_launch_cap(env3, cap_path, 1)
            check(rc == 2 and waited[0] == 0.0 and any("c05_01: boom" in m for m in S3["out"]) and any(m.endswith("legs still missing cards EURCHF; failed legs EURCHF") for m in S3["out"]), "cmd_launch_cap: the default wait is none, the failure text is the farm's, the summary names the legs")
            S3["fail"] = set()
            waited.clear()
            cmd_launch_cap(env3, cap_path, 1, None, False, 2.0)
            check(waited and waited[0] == 7200.0, "cmd_launch_cap: wait-hours are seconds x 3600")
            genv2, _c1, _g1 = _gate_world()
            gw = []
            genv2.farm, genv2.sleep = object(), (lambda s: None)
            genv2.wait_for_memory = lambda farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None: (gw.append(max_wait_s) or (True, 100.0))
            gpath = os.path.join(td, "gl.json")
            write_json(gro, gpath)
            cmd_launch_gate(genv2, gpath, 1, "early", True, 0.0, lambda *a, **k: 0)
            cmd_launch_gate(genv2, gpath, 1, "early", True, 3.0, lambda *a, **k: 0)
            check(gw == [0.0, 10800.0], "cmd_launch_gate: wait-hours are seconds x 3600")
        finally:
            g.update(saved)


def _pk_world():
    genv, _c, _g = _gate_world()
    grows, _n = build_gate_plan(genv)
    base = {"kind": "cap05", "era": "ours", "side": "sell", "patch": {}}
    return grows, base


def _t_gaps3(check, near) -> None:
    """The mini-run: the picker, the judge at its edges, the report and the commands."""
    grows, base = _pk_world()

    def cp(sym, tier, stage, bite, est, parent):
        return dict(base, sym=sym, tier=tier, stage=stage, bite=bite, est_s=est, parent=parent, arm=("rr_" if tier == "rerun" else "c05_") + parent)
    caps = [cp("EURGBP", "champ", 1, 0.9, 300.0, "p1"), cp("EURCHF", "champ", 1, 0.9, 200.0, "p2"), cp("AUDCAD", "champ", 2, 1.0, 100.0, "p3"), cp("EURCHF", "rerun", 3, 0.0, 200.0, "p2"), cp("EURGBP", "rerun", 3, 0.0, 300.0, "p1")]
    old = {"NZDCHF": {"base": {"floor": 100.0}, "off": {"floor": 200.0}}, "AUDCAD": {"base": {"floor": 1000.0}, "off": {"floor": 1500.0}}}
    pk = pick_mini({"rows": caps}, grows, old)
    check(pk[0][1]["sym"] == "EURCHF" and pk[1][1]["arm"] == "rr_p2", "pick_mini: equal bites go to the shorter parent run even when its name sorts first; a champ row of stage 2 is never taken")
    check(pk[2][1]["sym"] == "NZDCHF", "pick_mini: the floor that moved most is the RATIO of the floors (x2.0 against x1.5), not their product")
    old2 = {"AUDCAD": {"base": {"floor": 100.0}, "off": {"floor": 90.0}}, "NZDCHF": {"base": {"floor": 100.0}, "off": {}}}
    check(pick_mini({"rows": caps}, grows, old2)[2][1]["sym"] == "AUDCAD", "pick_mini: a pair with no floors on record ranks below one whose floor fell (0.9)")
    pkr = pick_mini({"rows": caps}, list(reversed(grows)), old)
    check((pkr[2][1]["sym"], pkr[2][1]["era"], pkr[2][1]["stage"], pkr[2][1]["lever"]) == ("NZDCHF", "early", 1, "off") and (pkr[3][1]["era"], pkr[3][1]["stage"], pkr[3][1]["lever"]) == ("early", 1, "eqvol"), "pick_mini: the order of the plan rows does not matter")
    # judge_cap on 100 cycles: the edges of the 1 percent bars
    prof = [(d, 1.0) for d in range(100)]
    par = _card(prof, flags=["--f"])

    def variant(n_diff, **kw):
        p2 = [(d, 2.0 if d < n_diff else 1.0) for d, _x in prof]
        return _card(p2, flags=["--f"], core=EXPECT_CORE, fp="FPX", **kw)
    row = {"sym": "AUDCAD", "arm": "c05_a", "tier": "champ", "patch": {}}
    rrow = dict(row, tier="rerun", arm="rr_a")
    cfg = _toy_cfg(12.0)
    j1 = judge_cap("M1", row, variant(1), par, cfg, "FPX", EXPECT_CORE)
    check(j1["ok"] and near(j1["diff"]["share"], 0.01) and any("(1.00 percent), first at 0" in ln for ln in j1["lines"]), "judge_cap: an arm that differs in exactly 1 percent of the positions passes")
    j0 = judge_cap("M1", row, variant(0), par, cfg, "FPX", EXPECT_CORE)
    check(not j0["ok"] and "the cycles are the parent's in 100.00 percent of the positions (< 99 percent): the changed path did not fire" in j0["fail"][0], "judge_cap: an arm identical to its parent says so in percent")
    r1 = judge_cap("M2", rrow, variant(1), par, cfg, "FPX", EXPECT_CORE)
    r2 = judge_cap("M2", rrow, variant(2), par, cfg, "FPX", EXPECT_CORE)
    check(r1["ok"] and r1["drift"] is False and any("no (within 1 percent)" in ln for ln in r1["lines"]), "judge_cap: a re-run that differs in exactly 1 percent has no drift")
    check(r2["ok"] and r2["drift"] is True and any("YES (2.00 percent > 1 percent)" in ln for ln in r2["lines"]), "judge_cap: a re-run that differs in 2 percent drifts")
    good = judge_cap("M1", row, variant(5), par, cfg, "FPX", EXPECT_CORE)
    check(any(ln.endswith("as the parent: yes") for ln in good["lines"]) and any("the parent's pool card 009cb538" in ln for ln in good["lines"]) and any("stopped out False" in ln for ln in good["lines"]), "judge_cap: the lines of a good arm (same tape yes, the pool core, not stopped out)")
    so = variant(5)
    so["payload"]["stop_out"] = {"outcome": {"stopped_out": True}}
    check(any("stopped out True" in ln for ln in judge_cap("M1", row, so, par, cfg, "FPX", EXPECT_CORE)["lines"]), "judge_cap: a stopped-out run is said")
    badt = judge_cap("M1", row, variant(5, ticks=7), par, cfg, "FPX", EXPECT_CORE)
    check(any(ln.endswith("as the parent: NO") for ln in badt["lines"]), "judge_cap: another tape is said NO")
    nopr = _card(prof, flags=["--f"])
    del nopr["payload"]["provenance"]
    check(any("the parent's pool card ?" in ln for ln in judge_cap("M1", row, variant(5), nopr, cfg, "FPX", EXPECT_CORE)["lines"]), "judge_cap: a parent without a core stamp shows '?'")
    # report pieces
    ok1 = {"ok": True, "diff": {"share": 0.5}}
    check(mini71({"G1": {"ok": True}, "G2": {"ok": True}}, {"g1g2_n": 1, "core_equal": True}) is True, "mini71: one differing position between G1 and G2 is enough")
    nm = scored_mini_items([dict(ok1, tag="M2")], {})
    check("NOT SCORABLE" in nm[1], "scored_mini_items: without M1 (70) is not scorable and nothing crashes")
    txt = render_mini([{"tag": "M1", "kind": "cap05", "sym": "A", "era": "ours", "arm": "c", "ok": False, "fail": ["no card"], "lines": []}], {"when": "w", "plan_sha": "s", "md5": "m", "tree": "t", "check_rc": 0, "why": {}, "mem": {}, "core": "c", "plain": None, "cost": []}, [])
    check("failed: M1 (no card)" in txt and "FAIL: no card" in txt, "render_mini: the failed jobs are named in the summary")
    m1 = {"sym": "AUDCAD", "side": "sell", "parent": "pool_x", "arm": "c05_x", "catalog": "run_catalog/T619_CAP05_SELL_AUDCAD_PAD0p30", "tier": "champ", "patch": {}, "dirs": ["fwd"]}
    m2 = dict(m1, arm="rr_x", tier="rerun")
    env, S = _env_cap()
    S["cards"][(m1["catalog"], "c05_x")] = _arm_card()
    S["cards"][(m1["catalog"], "rr_x")] = _parent_card()
    nums = "\n".join(mini_cap_numbers(env, {"k": CAP_K}, m1, m2, parse_old_cap(_old_text())))
    check(nums.count("[the SELECTION half of this parent") == 2 and "judged on half A (back): income" in nums.split("[the SELECTION")[0], "mini_cap_numbers: the half the parent was selected on is marked in-sample, once per parent source")
    nums2 = "\n".join(mini_cap_numbers(env, {"k": CAP_K}, dict(m1, dirs=["fwd", "back"]), m2, {}))
    check("SELECTION half" not in nums2, "mini_cap_numbers: nothing is marked when both directions are clean")
    # the numbers of the gate pair: partial old rows
    genv, _c, _g = _gate_world()
    g1 = [r for r in grows if r["lever"] == "off" and r["stage"] == 1 and r["era"] == "early"][0]
    g2 = [r for r in grows if r["lever"] == "eqvol" and r["stage"] == 1 and r["era"] == "early" and r["sym"] == g1["sym"]][0]
    genv.unit_of = lambda path, sym, era: _unit(100.0, 0.0, 50.0, 0.5)
    genv.old_gate_fn = lambda: {g1["sym"]: {"base": {"income": 1.0, "floor": 1.0, "trades": 1}}}
    gl = gate_mini_lines(genv, {"G1": g1, "G2": g2}, {})
    check(len(gl) == 2 and not any("OLD" in x for x in gl), "gate_mini_lines: an old row with only a base has nothing to show")
    genv.old_gate_fn = lambda: {g1["sym"]: {"base": {"income": 100.0, "floor": 50.0, "ratio": 2.0, "trades": 10}, "off": {"income": 90.0, "floor": 60.0, "ratio": 1.5, "trades": 9}, "eqvol": {"income": 110.0, "floor": 40.0, "ratio": 2.75, "trades": 11}}}
    gl2 = gate_mini_lines(genv, {"G1": g1, "G2": g2}, {})
    check(len(gl2) == 4 and "income 100 -> 90" in gl2[1] and "word lost" in gl2[1] and "income 100 -> 110" in gl2[3] and "word won" in gl2[3], "gate_mini_lines: the old OUR-tape row beside each document")
    genv.unit_of = lambda path, sym, era: None
    check(all("a document is missing" in x for x in gate_mini_lines(genv, {"G1": g1, "G2": g2}, {})), "gate_mini_lines: a missing document is said")
    _t_mini_world(check, near, grows)


def _t_mini_world(check, near, grows) -> None:
    """cmd_mini on a fake farm with the plan files in a temporary directory: the lint branches, report-only, the core question, a missing document, the cost of the S1d controls."""
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD", "EURCHF"))
    gp = _gate_world()[0]
    adaptive = [r for r in grows if r["route"] == "adaptive"]
    with tempfile.TemporaryDirectory() as td:
        g = globals()
        saved = dict((k, g[k]) for k in ("PLAN_PATH", "MINI_REPORT", "STATE_PATH", "PLAIN_PATH", "OLD_CAP_REPORT"))
        g["PLAN_PATH"], g["MINI_REPORT"], g["STATE_PATH"], g["PLAIN_PATH"], g["OLD_CAP_REPORT"] = os.path.join(td, "plan_%s.json"), os.path.join(td, "mini.txt"), os.path.join(td, "state.json"), os.path.join(td, "plain.txt"), os.path.join(td, "old.txt")
        try:
            write_json(plan, g["PLAN_PATH"] % "cap05")
            write_json(adaptive, g["PLAN_PATH"] % "gate_eras")
            pk = pick_mini(plan, adaptive, {})
            ctl_cycles = [{"lifetime_hours": 5.0, "profit": 1.0, "close_time": "2010-06-01T00:00:00", "closed": True}] * 3
            gdocs = {}
            for tag, r, _w in pk[2:]:
                patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
                d0, d1 = T14.era_window(r["era"])
                extra = 1 if tag == "G1" else 2
                gdocs[T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1)] = _doc(patch, ctl_cycles[:3 - extra] + [dict(ctl_cycles[0], profit=9.0 + extra)] * extra, arm)
                gdocs[T14.farm_doc_path(r["control"]["sub"], r["sym"], "noop", d0, d1)] = _doc({"max_spread": 50}, ctl_cycles)
            runs, done_keys = [], set()

            def run_gate(r, out):
                runs.append(r["arm"])
                done_keys.add(gp.plan_jobs([r])[0]["key"])
                return 0

            def wire(e):
                e.read_doc = lambda p: gdocs.get(p)
                e.read_meta = lambda p: {"wall_s": 160.0, "maxrss_mb": 10000.0}
                e.farm_core = lambda farm: EXPECT_CORE if farm is not None else None
                e.run_gate_job = run_gate
                e.tree_fn = lambda: "treeabc"
                e.base_of, e.champion_ref, e.calibration_fn, e.plan_jobs, e.files_of = gp.base_of, gp.champion_ref, gp.calibration_fn, gp.plan_jobs, gp.files_of
                e.check_tapes, e.manifest, e.written, e.exists = gp.check_tapes, gp.manifest, (lambda j: j["key"] in done_keys), (lambda p: True)
                e.unit_of = lambda path, sym, era: _unit(100.0, 0.0, 50.0, 0.5) if "noop" in path else _unit(95.0, 5.0, 45.0, 0.55)
                e.read_text = lambda p: _old_text() if p == g["OLD_CAP_REPORT"] else (io.open(p, encoding="utf-8").read() if os.path.exists(p) else None)
                e.old_gate_fn = lambda: {}
                e.doc_seconds = lambda sub, sym, arm, era: {"s1d": 100.0}.get(sub)
                return e
            wire(env)
            # the lint branches: a problem in the cap plan alone, in the gate rows alone
            envc = wire(Env(**dict(env.__dict__, parent_card=lambda sym, side, name: None)))
            S["out"].clear()
            check(cmd_mini(envc) == 2 and any(m.startswith("  PROBLEM ") for m in S["out"]) and runs == [], "cmd_mini: a problem of the cap05 plan alone refuses (2) and prints the problem")
            envg = wire(Env(**dict(env.__dict__)))
            envg.exists = lambda p: False
            check(cmd_mini(envg) == 2 and runs == [], "cmd_mini: a problem of the gate rows alone refuses (2)")
            rc = cmd_mini(env)
            txt = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            check(rc == 0 and "SUMMARY: 4 of 4 jobs PASS" in txt and "WHERE IT RUNS" in txt, "cmd_mini: four of four PASS, the report says where the parts run")
            tl = [ln for ln in txt.split("\n") if ln.startswith("    total") and ln.split()[1] == "38"]
            check(len(tl) == 1 and "1.06" in tl[0], "cmd_mini: the gate cost counts 38 adaptive jobs at the 100 s of the S1d controls (1.06 hours)")
            waits = []
            ww = env.wait_for_memory
            env.wait_for_memory = lambda farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None: (waits.append(max_wait_s) or ww(farm, min_gb, max_wait_s, sleep, clock, out))
            for k in list(S["cards"]):
                del S["cards"][k]
            done_keys.clear()
            cmd_mini(env, wait_hours=2.0)
            check(waits and set(waits) == {7200.0}, "cmd_mini: the wait before each job is wait-hours x 3600 seconds")
            env.wait_for_memory = ww
            rc2 = cmd_mini(env, report_only=True)
            txt2 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            check(rc2 == 0 and "MemAvailable at the start: 100.0 GB" in txt2 and "farm 41c36b9f" in txt2 and "(check-code exit n/a (report-only))" in txt2, "cmd_mini --report-only: the readings of the run, the farm core asked of a farm, no check-code claimed")
            with io.open(g["STATE_PATH"], "w", encoding="utf-8") as f:
                json.dump({"plan": "other", "mem": {"M1": 99.0}}, f)
            cmd_mini(env, report_only=True)
            txt3 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            check("MemAvailable at the start: 99.0 GB" not in txt3 and "not read in this invocation" in txt3, "cmd_mini --report-only: the readings of another plan are not used")
            env.local_core = lambda: "deadbeef"
            env.farm_core = lambda farm: "deadbeef"
            cmd_mini(env, report_only=True)
            txt4 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            check("(71) MISS" in txt4, "cmd_mini: two cores that agree but are not the predicted one do not score (71)")
            env.local_core = lambda: EXPECT_CORE
            env.farm_core = lambda farm: EXPECT_CORE
            first_g2 = [p for p, d in gdocs.items() if "eqvol" in p][0]
            saved_doc = gdocs.pop(first_g2)
            rc5 = cmd_mini(env, report_only=True)
            txt5 = io.open(g["MINI_REPORT"], encoding="utf-8").read()
            check(rc5 == 1 and "no farm document" in txt5 and "(71) NOT SCORABLE" in txt5, "cmd_mini: a missing G2 document fails the judge, (71) is not scorable and nothing crashes")
            gdocs[first_g2] = saved_doc
        finally:
            g.update(saved)


def _words(lost_a, lost_b):
    legs = ["AUDCAD", "EURCHF", "EURGBP", "GBPCHF", "NZDUSD"]
    return ["lost" if s in lost_a else "tied" for s in legs], ["lost" if s in lost_b else "tied" for s in legs]


def _t_gaps4(check, near) -> None:
    """The scorer: the text of every item, the counts, the decision rules at their edges, the segments with asymmetric data."""
    lw = ["lost"] * 5
    ch10 = _cells10(lw, lw)
    for it in score_cap({"cells": ch10, "missing": []}, {}, {}):
        check(it["text"] == PRED_TEXT[it["id"]], "score_cap: item (%d) carries its own written text" % it["id"])
    for it in score_gate({"cells": _off14(["tied"] * 14), "missing": []}):
        check(it["text"] == PRED_TEXT[it["id"]], "score_gate: item (%d) carries its own written text" % it["id"])
    wa, wb = ["lost", "tied", "tied", "won", "lost"], ["won", "lost", "tied", "lost", "tied"]
    it = dict((i["id"], i) for i in score_cap({"cells": _cells10(wa, wb), "missing": []}, {}, {}))
    check("lost 4, tied 4, won 2 of 10" in it[73]["value"], "(73): the counts of lost, tied and won are printed")
    eq = _cells10(lw, lw)
    eq[0] = dict(eq[0], a_income=eq[0]["p_income"])
    inv = dict(ch10[1], valid=False)
    it2 = dict((i["id"], i) for i in score_cap({"cells": eq + [inv], "missing": []}, {}, {}))
    check("in 9 of 10 CHAMP cells" in it2[72]["value"] and it2[72]["alts"][0] == "invalid CHAMP cells: 1", "(72): an arm with the parent's income is not below it; invalid cells are counted")
    it3 = dict((i["id"], i) for i in score_cap({"cells": ch10, "missing": [{"tier": "champ"}] * 2 + [{"tier": "rand"}] * 3}, {}, {}))
    check("INCOMPLETE: 2 arm cards missing" in it3[72]["alts"][0] and "INCOMPLETE: 5 arm cards missing" in it3[76]["alts"][0], "score_cap: the missing CHAMP and RAND cards are counted in the INCOMPLETE line")
    pl, exp, obs = per_leg_cap_lines(_cells10(["lost", "tied", "lost", "lost", "lost"], ["won", "lost", "lost", "lost", "won"]))
    check(any("EURCHF  judged on A: P(lost) 0.80, observed tied | judged on B: P(lost) 0.40, observed lost" in x for x in pl), "per_leg_cap_lines: each half of each leg is read from its own cell")
    # pred76 with a leg-dependent control
    rnd = []
    for c in ch10:
        d = 0.9 if c["sym"] == "AUDCAD" else -0.7
        for k in range(3):
            rnd.append(_c(c["sym"], c["judged"], "lost", d=d, tier="rand", par="r%d" % k))
    check(pred76_agree(ch10, rnd)[0] == 8, "pred76_agree: only the RAND parents of the same leg and half are read (AUDCAD's two cells disagree)")
    # decision rules at their edges, with prediction (75) false
    def dec(lost_a, lost_b, tie_ipf=0):
        wa_, wb_ = _words(lost_a, lost_b)
        cells = _cells10(wa_, wb_)
        k = tie_ipf
        for i, c in enumerate(cells):
            if c["word"] == "lost" and k > 0:
                cells[i] = dict(c, word_ipf="tied")
                k -= 1
        its = score_cap({"cells": cells, "missing": []}, {}, {})
        return "\n".join(decision_cap(champ_of(cells), its)), dict((i["id"], i) for i in its)
    five, its5 = dec({"AUDCAD", "EURCHF", "EURGBP"}, {"AUDCAD", "EURCHF"})
    six, _i6 = dec({"AUDCAD", "EURCHF", "EURGBP"}, {"AUDCAD", "EURCHF", "EURGBP"})
    four, _i4 = dec({"AUDCAD", "EURCHF"}, {"AUDCAD", "EURCHF"})
    check(its5[75]["hit"] is False and "SPLIT" in five and "lost 5 of 10" in five and "prediction (75) holds" not in five, "decision_cap: exactly 5 lost with (75) false is a split by the count alone")
    check("STANDS" in six and "lost 6 of 10" in six and "STANDS" not in five, "decision_cap: 6 lost stands")
    check("WITHDRAWN" in four and "lost 4 of 10" in four and "WITHDRAWN" not in five, "decision_cap: 4 lost withdraws")
    two, _i = dec({"AUDCAD", "EURCHF", "EURGBP"}, {"AUDCAD", "EURCHF", "EURGBP"}, tie_ipf=2)
    three, _i = dec({"AUDCAD", "EURCHF", "EURGBP"}, {"AUDCAD", "EURCHF", "EURGBP"}, tie_ipf=3)
    check("agrees within 2 cells" in two and "CONTRADICTS" in three, "decision_cap: the second reading may differ by 2 cells, not by 3")
    # segments with the exact text
    seg = "\n".join(segments_cap(_cells10(lw, lw, down=8)))
    check("half A: closed-profit effect -40, the tape-start half-year 2022H2 carries 1.00 of it" in seg and "half B: closed-profit effect -40, the tape-start half-year 2024H2 carries 1.00 of it" in seg, "segments_cap: the tape-start share is read per half from that half's cells")
    check("add to 50 percent of the pooled closed-profit effect -80: 1 (" in seg, "segments_cap: the fewest blocks and the 50 percent")
    eq10 = _cells10(lw, lw, down=10)
    eq10[0] = dict(eq10[0], a_income=eq10[0]["p_income"])
    check("NAV income below the parent's: all 9 of 10" in "\n".join(segments_cap(eq10)), "segments_cap: an arm with the parent's income is not below it")
    # table_rand and leg effects
    rr = []
    for k in range(3):
        rr.append(_c("AUDCAD", "a", "lost", d=-0.2, tier="rand", par="r%d" % k))
        rr.append(_c("AUDCAD", "b", "won", d=0.4, tier="rand", par="r%d" % k))
    tr = table_rand(rr)
    rowa = [x for x in tr if x.startswith("  AUDCAD  A")][0]
    rowb = [x for x in tr if x.startswith("  AUDCAD  B")][0]
    check("-0.200" in rowa and "0/0/3" in rowa and "+0.400" in rowb and "3/0/0" in rowb, "table_rand: each half has its own median and words")
    pz = [dict(_c("AUDCAD", "a", "lost"), p_ipc=0.0, a_ipc=1.0), _c("AUDCAD", "b", "lost")]
    ce, re_ = leg_effects_cap(pz, [])
    check(near(ce["AUDCAD"], -25.0) and re_ == {}, "leg_effects_cap: a cell with a zero parent has no percent and is skipped")
    pz2 = [_c("AUDCAD", "a", "lost", tier="rand"), _c("EURCHF", "a", "lost", tier="rand", d=0.2)]
    ce2, re2 = leg_effects_cap([_c("AUDCAD", "a", "lost"), _c("EURCHF", "a", "lost", d=0.2)], pz2)
    check(near(ce2["AUDCAD"], -25.0) and near(ce2["EURCHF"], 10.0) and near(re2["AUDCAD"], -25.0) and near(re2["EURCHF"], 10.0), "leg_effects_cap: legs are separated")
    # collect_cap: which parent card each cell used
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD",))
    champs = [r for r in plan["rows"] if r["tier"] == "champ"]
    cat = champs[0]["catalog"]
    S["cards"][(cat, champs[0]["arm"])] = _arm_card()
    S["cards"][(cat, champs[1]["arm"])] = _arm_card()
    S["cards"][(cat, [r for r in plan["rows"] if r["tier"] == "rerun"][0]["arm"])] = _parent_card()
    data = collect_cap(env, plan, _stub_machine)
    src = dict((c["parent"], c["par_src"]) for c in data["cells"])
    check(src[champs[0]["parent"]] == "rerun" and src[champs[1]["parent"]] == "pool", "collect_cap: a parent with a re-run card is read from it, the other from the pool card")
    k0 = ("AUDCAD", champs[0]["parent"])
    check(list(data["drift"]) == [k0] and data["drift"][k0]["n_differ"] == 0 and data["drift"][k0]["share"] == 0.0 and data["drift"][k0]["n_a"] > 0, "collect_cap: the drift of every re-run against its pool card is measured (an identical card: 0 positions differ)")
    n_champ = len({r["parent"] for r in champs})
    rl = chr(10).join(rerun_coverage_lines(plan, data))
    check(("CHAMP parents %d, with a re-run on the current core 1" % n_champ) in rl and "re-run AUDCAD %s: 0 of" % champs[0]["parent"] in rl and ("%d of %d CHAMP parents have NO re-run" % (n_champ - 1, n_champ)) in rl and "holds for the re-run parents only" in rl, "rerun_coverage_lines: how many CHAMP parents have a re-run, the drift of each, the rest named as not measured: %s" % rl[:200])
    fake = {"reruns": data["reruns"], "drift": {k0: {"n_differ": 3, "n_a": 10, "n_b": 12, "share": 0.25}}}
    check("3 of 12 cycle positions differ from the pool card (share 0.2500)" in chr(10).join(rerun_coverage_lines(plan, fake)) and "no pool card to compare" in chr(10).join(rerun_coverage_lines(plan, {"reruns": data["reruns"], "drift": {}})), "rerun_coverage_lines: a differing re-run is printed with its count and share; a missing pool card is said")
    fake1 = {"reruns": data["reruns"], "drift": {k0: {"n_differ": 1, "n_a": 10, "n_b": 10, "share": 0.1}}}
    check("(1 of the 1 CHAMP re-runs differ from their pool card)" in chr(10).join(rerun_coverage_lines(plan, fake1)), "rerun_coverage_lines: ONE differing position is counted as a differing re-run")
    rand_p = sorted({r["parent"] for r in plan["rows"] if r["tier"] == "rand"})
    with_rand = dict(data, reruns=dict(data["reruns"], **{}))
    with_rand["reruns"][("AUDCAD", rand_p[0])] = data["reruns"][k0]
    rw = chr(10).join(rerun_coverage_lines(plan, with_rand))
    check(("%d of %d RAND parents have NO re-run" % (len(rand_p) - 1, len(rand_p))) in rw and ("RAND parents %d, with a re-run 1" % len(rand_p)) in rw, "rerun_coverage_lines: a RAND parent that has a re-run is subtracted from the ones without")
    check(rerun_coverage_lines({}, {})[1].startswith("  CHAMP parents 0, with a re-run on the current core 0") and "NO re-run" in rerun_coverage_lines({}, {})[-1], "rerun_coverage_lines: an empty plan does not crash")
    # the re-runs of OTHER plans (the optional plans d3a of scripts/t619_debts2.py) are read for the coverage statement only
    rr_row = [r for r in plan["rows"] if r["tier"] == "rerun"][0]
    extra_row = dict(rr_row, parent=rand_p[0], arm=arm_key(rand_p[0], "rr"))
    S["cards"][(rr_row["catalog"], extra_row["arm"])] = _parent_card()
    dx = collect_cap(env, plan, _stub_machine, [{"rows": [extra_row, dict(extra_row, parent="pool_nocard", arm=arm_key("pool_nocard", "rr")), dict(rr_row)]}])
    check(list(dx["other_drift"]) == [("AUDCAD", rand_p[0])] and dx["other_drift"][("AUDCAD", rand_p[0])]["n_differ"] == 0 and len(dx["cells"]) == len(data["cells"]) and dx["reruns"].keys() == data["reruns"].keys(),
          "collect_cap: a re-run row of another plan whose card exists is read for the drift (a missing card and a row this plan already has are skipped) and no cell changes: %s" % list(dx["other_drift"]))
    rx = chr(10).join(rerun_coverage_lines(plan, dx))
    check("re-runs of OTHER plans" in rx and "0 CHAMP and 1 RAND parents; 0 of them differ from their pool card" in rx and ("%d of %d RAND parents have NO re-run in this plan or in the plans d3a" % (len(rand_p) - 1, len(rand_p))) in rx, "rerun_coverage_lines: the RAND parents re-run by another plan are counted, the rest are named as not measured: %s" % rx[-300:])
    alln = dict(dx, other_drift=dict(((r_["sym"], r_["parent"]), {"n_differ": 0, "n_a": 5, "n_b": 5, "share": 0.0}) for r_ in plan["rows"] if r_["tier"] == "rand"))
    ra = chr(10).join(rerun_coverage_lines(plan, alln))
    check("have NO re-run in this plan or in the plans d3a" not in ra and "their re-runs are in the plans d3a" in ra, "rerun_coverage_lines: when the other plans cover every RAND parent the 'not measured' line is replaced by a pointer")
    envn2 = Env(**dict(env.__dict__, parent_card=lambda s_, sd_, nm_: None))
    check(other_rerun_drift(envn2, [{"rows": [extra_row]}], {}) == {} and other_rerun_drift(env, None, {}) == {}, "other_rerun_drift: a re-run card whose pool card is missing is skipped, no plans means no drift")
    ch_in = dict(data, other_drift={k0: {"n_differ": 0, "n_a": 5, "n_b": 5, "share": 0.0}})
    check("re-runs of OTHER plans" not in chr(10).join(rerun_coverage_lines(plan, ch_in)), "rerun_coverage_lines: a CHAMP parent that this plan re-ran is not counted a second time as another plan's")
    mixed = dict(alln, reruns=dict(list(alln["reruns"].items()) + [(("AUDCAD", rand_p[0]), alln["reruns"][k0])]))
    check(("the %d RAND parents have no re-run in this plan" % (len(rand_p) - 1)) in chr(10).join(rerun_coverage_lines(plan, mixed)), "rerun_coverage_lines: the RAND parents without a re-run in this plan are counted net of the ones it has")
    dd = dict(dx, other_drift={("AUDCAD", rand_p[0]): {"n_differ": 2, "n_a": 10, "n_b": 12, "share": 0.17}})
    check("1 of them differ from their pool card (cycle positions differing: 2 of 12)" in chr(10).join(rerun_coverage_lines(plan, dd)).replace("0 CHAMP and 1 RAND parents; ", ""), "rerun_coverage_lines: the differing positions of the other re-runs are counted")
    n_rand = len({r["parent"] for r in plan["rows"] if r["tier"] == "rand"})
    check(("%d of %d RAND parents have NO re-run" % (n_rand, n_rand)) in rl and "RAND median" in rl and "(0 of the 1 CHAMP re-runs differ from their pool card)" in rl, "rerun_coverage_lines: the RAND parents without a re-run are named (the reading where ranking is forbidden rests on them) and the differing CHAMP re-runs are counted: %s" % rl[-300:])
    rl_d = chr(10).join(rerun_coverage_lines(plan, fake))
    one_champ = {"rows": [r for r in plan["rows"] if r["tier"] == "champ" and r["parent"] == champs[0]["parent"]]}
    check("every one of the 1 CHAMP parents has a re-run on the current core: 0 of them differ" in chr(10).join(rerun_coverage_lines(one_champ, data)) and "NO re-run" not in chr(10).join(rerun_coverage_lines(one_champ, data)), "rerun_coverage_lines: when every CHAMP parent has a re-run the line says so instead of '0 have NO re-run'")
    check("(1 of the 1 CHAMP re-runs differ from their pool card)" in rl_d, "rerun_coverage_lines: a differing CHAMP re-run is counted")
    # gate scorer
    def gate_items(words, missing=None):
        return dict((i["id"], i) for i in score_gate({"cells": _off14(words), "missing": missing or []}))
    ws = ["won"] * 9 + ["lost"] * 3 + ["tied"] * 2
    gi = gate_items(ws)
    check("won 9, tied 2, lost 3 of 14" in gi[78]["value"], "(78): the counts of won, tied and lost 'off' cells are printed")
    gi2 = dict((i["id"], i) for i in score_gate({"cells": _off14(ws) + [_gc(s, e, "eqvol", "won" if k < 4 else "tied") for k, (s, e) in enumerate((s_, e_) for s_ in GATE_PROVEN[:6] for e_ in ERAS)], "missing": []}))
    check("lost or tied in 8 of 12 cells (bar >= 8); won 4" in gi2[79]["value"], "(79): the counts of the eqvol cells are printed")
    gi3 = dict((i["id"], i) for i in score_gate({"cells": _off14(ws), "missing": [{"stage": 2}]}))
    check(not any(gi3[i].get("incomplete") for i in (77, 78, 79)), "score_gate: a missing static document (stage 2) does not make the adaptive items INCOMPLETE")
    gi4 = dict((i["id"], i) for i in score_gate({"cells": _off14(ws), "missing": [{"stage": 1}]}))
    check("INCOMPLETE: 1 stage-1 documents missing" in gi4[77]["alts"][0], "score_gate: the missing stage-1 documents are counted")
    seg = "\n".join(segments_gate(_off14(ws), "off"))
    check("all 9 / 3" in seg and "without AUDCAD 7 / 3" in seg and "era early: won 5, tied 1, lost 1 of 7" in seg and "era mid  : won 4, tied 1, lost 2 of 7" in seg, "segments_gate: asymmetric counts, leave-one-pair-out and the eras")
    check("add to 50 percent of the pooled closed-profit effect -14: 1 (" in seg and "d closed -7, d end mark +0" in seg, "segments_gate: the pooled effect and the 50 percent")
    tb = "\n".join(table_gate(_off14(ws), "off", "adaptive", 1, {"AUDCAD": {"base": {"income": 1.0, "floor": 1.0, "trades": 1}}}))
    check("adaptive route, stage 1" in tb and tb.count("n/a") == 14, "table_gate: an old row with only a base is n/a")
    cells = _off14(ws) + [_gc("AUDCAD", "early", "off", "tied", route="static", stage=2), _gc("EURUSD", "early", "off", "tied", route="static", stage=4), _gc("EURUSD", "early", "off", "tied", route="adaptive", stage=3)]
    txt = render_score_gate(score_gate({"cells": cells, "missing": []}), {"cells": cells, "missing": []}, [], {}, {"when": "now", "plan_sha": "abc", "md5": "m"})
    st2 = txt.split("TABLE  off, static route, stage 2")[1].split("TABLE")[0]
    check("AUDCAD" in st2 and "TABLE  off, static route, stage 4" in txt and "TABLE  off, adaptive route, stage 3" in txt and "TABLE  off, adaptive route, stage 1" in txt, "render_score_gate: the static table holds the static cells, the extension has its stages")
    _t_cmd_score(check, near)


def _t_cmd_score(check, near) -> None:
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD",))
    champs = [r for r in plan["rows"] if r["tier"] == "champ"]
    for r in champs:
        S["cards"][(r["catalog"], r["arm"])] = _arm_card()
    genv, _c, _g = _gate_world()
    rows, _n = build_gate_plan(genv)
    genv.unit_of = lambda path, sym, era: _unit(100.0, 0.0, 50.0, 0.5) if "noop" in path else _unit(99.0, 0.0, 50.0, 0.5)
    genv.doc_cycles = lambda path: [("2010-06-01T00:00:00", 5.0)]
    genv.out = lambda m: None
    genv.old_gate_fn = lambda: {}
    with tempfile.TemporaryDirectory() as td:
        g = globals()
        saved = dict((k, g[k]) for k in ("PLAN_PATH", "OLD_CAP_REPORT", "SCORE_REPORT"))
        g["PLAN_PATH"], g["OLD_CAP_REPORT"], g["SCORE_REPORT"] = os.path.join(td, "plan_%s.json"), os.path.join(td, "old.txt"), os.path.join(td, "score_%s.txt")
        try:
            write_json(plan, g["PLAN_PATH"] % "cap05")
            write_json([r for r in rows if r["stage"] == 1], g["PLAN_PATH"] % "gate_eras")
            env.read_text = lambda p: _old_text()
            genv.read_text = env.read_text
            check(cmd_score(env, "cap05") == 0 and os.path.exists(g["SCORE_REPORT"] % "cap05") and "T-619 CAP05" in io.open(g["SCORE_REPORT"] % "cap05", encoding="utf-8").read(), "cmd_score cap05: the report is written to the default path")
            outp = os.path.join(td, "elsewhere.txt")
            check(cmd_score(genv, "gate_eras", outp) == 0 and os.path.exists(outp) and not os.path.exists(g["SCORE_REPORT"] % "gate_eras") and "T-619 GATE_ERAS" in io.open(outp, encoding="utf-8").read(), "cmd_score gate_eras: the report is written to the path asked for")
            try:
                cmd_score(env, "weird")
                check(False, "cmd_score: an unknown plan must stop")
            except SystemExit:
                check(True, "")
        finally:
            g.update(saved)


def _t_gaps5(check, near) -> None:
    """The last gaps of the strict mutants: small totals, defaults, percent arithmetic, empty reports."""
    check(fewest_blocks({"a": 0.5}) == (1, 0.5, 0.5), "fewest_blocks: a total under 1 still has its direction")
    env, S = _env_cap()
    plan = build_cap_plan(env, legs=("AUDCAD",))
    check(all(r["bite"] == 0.0 and r["knee"] is None and r["dirs"] == [] for r in plan["rows"] if r["tier"] == "rerun"), "cap_rows: a re-run has no bite, no knee and no direction")
    prof = [(d, 1.0) for d in range(200)]
    par = _card(prof, flags=["--f"])
    arm1 = _card([(d, 2.0 if d < 1 else 1.0) for d, _x in prof], flags=["--f"], core=EXPECT_CORE, fp="FPX")
    j = judge_cap("M1", {"sym": "AUDCAD", "arm": "c05_a", "tier": "champ", "patch": {}}, arm1, par, _toy_cfg(12.0), "FPX", EXPECT_CORE)
    check(not j["ok"] and "in 99.50 percent of the positions (< 99 percent)" in j["fail"][0], "judge_cap: one differing cycle of 200 is under the bar and the percent is worked out")
    # defaults of the launchers
    genv, _cal, _cfg = _gate_world()
    gw, calls = [], []
    genv.farm, genv.sleep = object(), (lambda x: None)
    genv.wait_for_memory = lambda farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None: (gw.append(max_wait_s) or (True, 100.0))
    rows, _n = build_gate_plan(genv)
    with tempfile.TemporaryDirectory() as td:
        gpath = os.path.join(td, "g.json")
        write_json(rows, gpath)
        cmd_launch_gate(genv, gpath, 1, "early", launcher=lambda plan_path, stage, era, farm=None, dry=False, hooks=None: calls.append(dry) or 0)
        check(calls == [False] and gw == [0.0], "cmd_launch_gate: by default nothing is dry and nothing is waited for")
        env3, S3 = _env_cap()
        w3 = []
        env3.wait_for_memory = lambda farm, min_gb, max_wait_s=0.0, sleep=None, clock=None, out=None: (w3.append(max_wait_s) or (True, 100.0))
        cpath = os.path.join(td, "c.json")
        write_json(build_cap_plan(env3, legs=("AUDCAD",)), cpath)
        rc = cmd_launch(env3, cpath, 1)
        check(rc == 0 and w3 == [0.0] and len(S3["dispatch"]) == 1, "cmd_launch: a cap05 plan by default is not dry and waits for nothing")
    # pred76: the half of the control matters
    ch10 = [dict(c, a_ipc=c["p_ipc"] + 0.5) if (c["sym"] == "AUDCAD" and c["judged"] == "b") else c for c in _cells10(["lost"] * 5, ["lost"] * 5)]
    rnd = []
    for c in ch10:
        d = 0.9 if (c["sym"] == "AUDCAD" and c["judged"] == "a") else -0.7
        rnd.append(_c(c["sym"], c["judged"], "lost", d=d, tier="rand", par="r1"))
    check(pred76_agree(ch10, rnd)[0] == 8, "pred76_agree: the RAND cells of the other half of the same leg are not read (the two AUDCAD halves have opposite signs on both sides)")
    # empty reports
    plan5 = {"legs": {}}
    info = {"when": "now", "plan_sha": "abc", "md5": "m"}
    txt = render_score_cap(score_cap({"cells": [], "missing": []}, {}, plan5), {"cells": [], "missing": []}, plan5, {}, info)
    check("  CLEAN CHAMP  -" in txt and "  OLD          -" in txt, "render_score_cap: no effect is shown as a dash")
    tg = render_score_gate(score_gate({"cells": [], "missing": []}), {"cells": [], "missing": []}, [], {}, info)
    check("  off    -" in tg and "EXTENSION" not in tg and "static route, stage" not in tg, "render_score_gate: nothing static and nothing extended is printed without such cells; no effect is a dash")
    cells_a = _off14(["tied"] * 14)
    ta = render_score_gate(score_gate({"cells": cells_a, "missing": []}), {"cells": cells_a, "missing": []}, [], {}, info)
    check("static route, stage" not in ta and "EXTENSION" not in ta and "TABLE  off, adaptive route, stage 1" in ta, "render_score_gate: adaptive stage-1 cells alone print neither a static table nor the extension")
    # --- the 28.10 fixes: counts, words and leg_or_law for the static groups, the decision lines the registered rule does not cover, the own caveats
    pairs3 = GATE_PROVEN[:3]
    st = [_gc(s, e_, "off", "lost", route="static", stage=2, p_yearly=0.5, a_yearly=0.3, old_word="won") for s in pairs3 for e_ in ERAS]
    ad = [_gc(s, e_, "off", "tied", route="adaptive", stage=1, p_yearly=0.5, a_yearly=0.6) for s in pairs3 for e_ in ERAS]
    gl = chr(10).join(gate_group_lines(ad + st))
    check("off, static route, stage 2" in gl and "6 cells | tie band won 0 / tied 0 / lost 6 | old rule won 6 / split 0 / lost 0" in gl and "off, adaptive route, stage 1" in gl and "tied 6" in gl, "gate_group_lines: counts of the static group beside the adaptive one: %s" % gl[:300])
    check(gl.count("leg_or_law: ") == 2 and "effects: " + ", ".join("%s -0.400" % s for s in sorted(pairs3)) in gl and "effects: " + ", ".join("%s +0.200" % s for s in sorted(pairs3)) in gl, "gate_group_lines: the leg_or_law word line and the pair effects (summed over the two eras) of both groups")
    two = [_gc(s, e_, "off", "lost", route="static", stage=4, p_yearly=0.5, a_yearly=0.3) for s in GATE_PROVEN[:2] for e_ in ERAS]
    check("not judged (2 pairs, fewer than 3)" in chr(10).join(gate_group_lines(two)), "gate_group_lines: two pairs are not judged by leg_or_law")
    check(gate_group_lines([])[0].startswith("COUNTS AND WORDS PER GROUP") and len(gate_group_lines([])) == 1, "gate_group_lines: no cell, no group line")
    zad = [_gc(s, e_, "off", "tied", route="adaptive", stage=1, p_yearly=0.5, a_yearly=0.5) for s in pairs3 for e_ in ERAS]
    zr = chr(10).join(route_sign_lines(zad + st))
    zr2 = chr(10).join(route_sign_lines(ad + [_gc(s, e_, "off", "tied", route="static", stage=2, p_yearly=0.5, a_yearly=0.5) for s in pairs3 for e_ in ERAS]))
    check("off    pairs on both routes 3; same sign 0, reversed 0" in zr and "off    pairs on both routes 3; same sign 0, reversed 0" in zr2, "route_sign_lines: a zero effect on either route is not a reversal of sign")
    rs = chr(10).join(route_sign_lines(ad + st))
    check("off    pairs on both routes 3; same sign 0, reversed 3: " in rs and "AUDCAD +0.200 -> -0.400" in rs and "eqvol  pairs on both routes 0; same sign 0, reversed 0" in rs, "route_sign_lines: the pairs whose sign reverses between the routes are named: %s" % rs)
    dm = chr(10).join(decision_gate_more(ad + st))
    check("off, static route, stage 2: 6 cells; tie band won 0 / tied 0 / lost 6; old rule won 6 / split 0 / lost 0" in dm and "P(old-rule won >= 6 of 6) = 0.0002" in dm and "no search is designed by it" in dm and "ADAPTIVE AGAINST STATIC" in dm and "eqvol, static route" not in dm, "decision_gate_more: the static group is stated with the registry's null; a group with no cell is not printed")
    check(abs(binom_tail(14, 0, 3) - 0.5213) < 1e-4 and abs(binom_tail(14, 8, 14) - 0.0103) < 1e-4 and abs(binom_tail(6, 6, 6) - 0.25 ** 6) < 1e-12 and abs(binom_tail(3, 0, 3) - 1.0) < 1e-12, "binom_tail: the registry's 0.52 and 0.01 of the asymmetric thresholds, and the edges")
    cg = caveat_lines_gate()
    check(cg[0].startswith("CAVEATS") and len(cg) == 6 and all(x.startswith("  DEBT T-495") or x.startswith("  " + BORDER) for x in cg[1:]) and not any(w in x for x in cg for w in ("pool cards", "champion_A", "halves are cut", "five pool legs", "T-479.2")), "caveat_lines_gate: its own typed caveats, none of the cap05 ones pasted")
    check("P(won <= 3 of 14) = 0.52" in cg[4] and "P(won >= 8 of 14) = 0.01" in cg[4], "caveat_lines_gate: the unbanded-rule null is computed (0.52 and 0.01)")
    tgs = render_score_gate(score_gate({"cells": ad + st, "missing": []}), {"cells": ad + st, "missing": []}, [], {}, info)
    check("COUNTS AND WORDS PER GROUP" in tgs and "DECISION (gate_eras), the groups the registered rule does not cover" in tgs and "T-479.2" not in tgs and "pool cards" not in tgs and "gate family has a history tape" in tgs, "render_score_gate: group counts, the extra decision lines and the own caveats reach the report")
    c4 = cells_a + [_gc("EURUSD", "early", "off", "tied", route="static", stage=4)]
    t4 = render_score_gate(score_gate({"cells": c4, "missing": []}), {"cells": c4, "missing": []}, [], {}, info)
    check("EXTENSION" in t4 and "TABLE  off, static route, stage 4" in t4, "render_score_gate: a stage-4 cell alone opens the extension")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t619_clean_pairs self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _self_test_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _self_test_body() -> int:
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
    for fn in (_t_blocks, _t_cards, _t_select, _t_cap_plan, _t_lint_cap, _t_cost, _t_gate_plan, _t_launch, _t_mini, _t_score_cap, _t_score_gate, _t_misc, _t_gaps1, _t_gaps2, _t_gaps3, _t_gaps4, _t_gaps5):
        try:
            with contextlib.redirect_stdout(quiet):
                fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t619_clean_pairs self-test FAILED: %d of %d checks" % (len(bad), n_checks[0]))
        return 1
    print("self-test t619_clean_pairs: OK (%d checks, %.1f s: blocks and the fewest-blocks rule, the two readings of a card (NAV halves with closed profit and end mark apart, the piggy bank with a stubbed machine), cells at the "
          "word boundaries, the selection with the gate and the pre-check, the cap patch and the plan rows, the lint of cap05 (every problem class), the cost, the gate_eras plan and its lint, both launchers, the mini-run picker, judge, report "
          "and its end to end on a fake farm, the old T-479 table parser, predictions (72)-(79) at their boundaries, the segments, leg_or_law, the decision rules, the pool reader with its cache, every command on fakes)" % (n_checks[0], time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--precheck", action="store_true")
    ap.add_argument("--plan", choices=PLANS)
    ap.add_argument("--write")
    ap.add_argument("--check-plan", metavar="PLAN")
    ap.add_argument("--cost", action="store_true")
    ap.add_argument("--plan-file", nargs="*")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--launch", metavar="PLAN")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=ERAS)
    ap.add_argument("--legs")
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", choices=PLANS)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    env = Env()
    if a.precheck:
        return cmd_precheck(env)
    if a.plan:
        return cmd_plan(env, a.plan, a.write)
    if a.check_plan:
        with S1.cached_cards():
            return cmd_check_plan(env, a.check_plan)
    if a.cost:
        return cmd_cost(env, a.plan_file)
    if a.mini:
        return cmd_mini(env, a.dry, a.report_only, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.launch:
        with S1.cached_cards():
            return cmd_launch(env, a.launch, a.stage, a.era, [s.strip().upper() for s in a.legs.split(",")] if a.legs else None, a.dry, 0.0 if a.wait_hours is None else a.wait_hours)
    if a.progress:
        return cmd_progress(env)
    if a.score:
        with S1.cached_cards():
            return cmd_score(env, a.score, a.write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
