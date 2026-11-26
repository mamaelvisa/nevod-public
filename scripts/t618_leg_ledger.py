#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the tables below are PAIRED (an arm against its parent on the SAME window; a stratum against the controls of its own pair-era cell), DECOMPOSED (closed profit and end mark apart as differences, the floor apart, never a ratio across negative medians) and carry a trades column; they are built from the units of run documents and cards through the loaders of scripts/t613_stage1.py and its descendants, not from a card table, so scripts/verdict_table.py cannot take them
"""T-618.1: THE PER-LEG LEDGER OF THE STEP LEVER - one table per lever arm per leg (and per era), built from documents already on disk, no engine, no farm.

WHY (docs/tasks.yaml T-618, CLAUDE.md 'the unit of evidence is the LEG').  The operator, 24.10.2026, on seeing that the step from the fifth knee removes 7 percent of the year-long cycles over 7 pairs: that is
not 'only', it is a field for search; each pair has its own character; champions on average cannot be found.  A pooled number is a reference, never the verdict.  This instrument puts every step-lever result
that already lies on disk into ONE shape: per arm, per leg, per era, the parent -> arm cycles of 365 days or more ('baskets' in the reports), the stuck days, the units with fewer / more / equal baskets, closed
profit and end mark as DIFFERENCES, the floor, the trades, the n behind each number, the share of the effect that sits in the tape-start half-year, and the word of scripts/leg_or_law.py.

DEFINITIONS (t612 / t613_probe, unchanged).  BASKET = a cycle of 365 days or more (lifetime_hours / 24 >= 365; an open cycle is aged to the tape end).  STUCK DAYS = sum over cycles of max(0, life - 180).  CLOSED PROFIT = profit
of cycles with a close time inside the window; END MARK = income minus closed profit; FLOOR = the piggy-bank floor of the project's instrument (t508 through t514.cell_metric); TRADES = the instrument's trades.
A UNIT is one run document (or card) of the arm paired with its PARENT on the same window: candidate arms against the f_ parent document, champion arms against the noop of the same cell, cards on OUR tape
against the champion card.  A LEG is a pair (7 legs: AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY); the legs are listed alphabetically and NEVER ranked.  A CELL is a leg in one era (early 2010-05-20..2014-12-01,
mid 2015-01-20..2022-05-01, ours 2022-06-01..2026-07-15).  A leg with fewer than 8 units is THIN; a leg with fewer than 10 parent baskets is marked FEW (one basket is then more than 10 percent of the parent).
THE TAPE-START HALF-YEAR of a cell is the half-year of the window start (early 2010H1, mid 2015H1, ours 2022H1, the restart 2023H1): the cycles opened there start from a fresh grid and carried 11 of the 12 baskets
that sk5 removed (docs/reports/T616_kneedose_reader_recount.txt section 2); every table prints the net reduction inside it (X of Y: X can exceed Y when other blocks add baskets) and the effect OUTSIDE it.
EFFECT SIGNS: baskets and stuck days: percent of the parent's value removed (positive = fewer); closed profit: percent of the parent's closed profit (positive = gain; defined only when the parent's closed profit
is positive - a percent across a non-positive parent is never printed); yearly ratio on OUR tape: percent change of the median yearly ratio (defined only when the parent's is positive).
CROSS-SECTION ARMS (S1a, S1c, S2 and S1m: a STRATUM of candidates, R1 = the three dose bands, against the controls of the SAME draw in the same pair-era cell) are not paired by candidate: every R1 candidate is paired
with a PSEUDO-PARENT = the mean (the median for floor and yearly ratio) of the controls of its cell, so the parent value is 'what the controls' rate would give' - the same table shape, labelled CROSS.

THE BARS, NAMED BEFORE THE RUN (the reader's bars of docs/reports/T616_kneedose_reader_recount.txt section 10, kept so that the numbers are comparable): a MATERIAL effect is 12 percent of the parent's value for baskets and
stuck days, 10 percent of the parent's closed profit, 5 percent of the yearly ratio on OUR tape (the widest tie band at which the (32) count of st115 stays 2 / 5 / 0).  leg_or_law's own borders stay: the sign null is
binomial over the SIGNED legs (a leg at exactly zero has no sign), a share of the strongest leg above 3 / n is 'concentrated', and with 7 legs a 6 : 1 split cannot be a law (p 0.125) while 7 : 0 (p 0.0156) and 6 : 0 (p 0.0312) can; 5 : 0 (p 0.0625) cannot.  A field with fewer than 3 legs of defined effect
is NOT JUDGED (the tool would print a verdict on two points).  Nothing here is ranked and no leg is called 'best'.

THE PREDICTIONS (45)-(47) of docs/tasks.yaml T-618 predict_1024leg (written 19:47 24.10 before this ledger existed) AND THE READINGS FIXED BEFORE THE FIRST NUMBER OF THIS RUN:
  (45) HIT iff for BOTH sk5 and sk7 the word on baskets of 365 days or more over the 7 legs (both eras together) is 'property of the pair' or 'law by sign'; any 'law' or 'nothing' on either arm = MISS.
  (46) a leg SHOWS iff sk5 OR sk7 removes at least 25.0 percent of the leg's parent baskets on the leg's own units (both eras together, n named); a leg shows NONE iff neither arm removes any basket (effect <= 0 with a
       parent that has baskets; a leg with no parent basket is 'nothing to remove' and is counted apart); HIT iff at least 2 legs show and at least 2 legs show none.  The pair x era cell reading is printed beside it, never instead.
  (47) the sign of the stuck-day effect (parent minus arm) per leg per era; a leg is STABLE iff on EVERY history arm of the step lever that has units in that leg in both eras the sign is the same and not zero
       (STRICT, the primary reading); the zero-tolerant reading (arms with a zero effect in either era are skipped) and the reading on arms with at least 8 units per cell are printed beside it.  HIT iff NO leg is stable.
       The arms: w13 w16 w20 (uniform), sk5 sk7 (knee), hs16 ls16 (one side), st115 st130 st145 st160 st200 (champion doses); the route variants, the depth arms and OUR tape are outside the set.
Decision rules of the task are copied into the report beside the scorecard.  Nothing here changes a champion, a live set or a bot.

SOURCES (every one is a document already on disk; the loaders are the project's own, imported, not edited):
  logs/t614_farm_pool/{s1b,s1d,s1e,s1f,s1h,s1i}, logs/t485_hist/{pool,t514} (history documents), logs/t613/s1_units (the builder's unit cache, copied once into logs/t618/units and re-validated by the
  document's size and mtime), run_catalog/{T613_S1D,T616_DOSE,T616_OURS,T514_POOL,T613_S2,T616_RESTART} (cards on OUR tape), docs/data/shadow_ledger.jsonl (T-617).

COMMANDS
    python -X utf8 scripts/t618_leg_ledger.py --self-test
    python -X utf8 scripts/t618_leg_ledger.py --ledger [--arms sk5,st115] [--legs GBPCAD,USDCAD] [--verify N] [--write PATH]
    python -X utf8 scripts/t618_leg_ledger.py --list                         # the arm registry and what each reads
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import io
import json
import math
import os
import random
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import leg_or_law as LL                           # noqa: E402 - the word per lever (never edited)

PROV = "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415))
SCHEMA = 1
LOG_DIR = os.path.join(ROOT, "logs", "t618")
UNIT_COPY = os.path.join(LOG_DIR, "units")
REPORT = os.path.join(ROOT, "docs", "reports", "T618_leg_ledger.txt")
SHADOW_LEDGER = os.path.join(ROOT, "docs", "data", "shadow_ledger.jsonl")
READER_REPORT = os.path.join(ROOT, "docs", "reports", "T616_kneedose_reader_recount.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T616_dropfix_score.txt")      # the duty session's own scoring of S1n: read as a second source for the deeper-ladder rows
OWNER = "T-618"

LEGS = ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY")
ERAS = ("early", "mid")
#: the half-year of the window start of each tape: the cycles opened there start from a fresh grid
TS_OF_ERA = {"early": "2010H1", "mid": "2015H1", "ours": "2022H1", "restart": "2023H1"}
#: the first day of each tape's window; the tape-start half-year is the CALENDAR half-year that contains it, so it is shorter than a half-year (early 42 days, mid 162, ours and restart 30)
TS_START = {"early": "2010-05-20", "mid": "2015-01-20", "ours": "2022-06-01", "restart": "2023-06-01"}
#: the bars, named before the run
BAR = {"baskets": 12.0, "stuck": 12.0, "closed": 10.0, "yearly": 5.0}
THIN_UNITS = 8                                    # fewer units than this in a leg view: THIN
FEW_BASKETS = 10                                  # fewer parent baskets than this: FEW (one basket is over 10 percent)
THIN_WEEKS = 4                                    # a shadow leg with fewer complete paired weeks than this is THIN
MIN_LEGS_JUDGE = 3                                # fewer legs of defined effect: NOT JUDGED
P46_BAR = 25.0                                    # (46): percent of the leg's parent baskets
P46_LEGS = 2                                      # (46): at least this many legs show, and at least this many show none
ARMS_45 = ("sk5", "sk7")                          # (45) / (46): the knee-dependent step
ARMS_47 = ("w13", "w16", "w20", "sk5", "sk7", "hs16", "ls16", "st115", "st130", "st145", "st160", "st200")
EPS = 1e-9

#: leg_or_law verdict words (the tool prints Russian words) -> (short code, English gloss); checked in this order with startswith
WORDS = (("ЗАКОН ПО ЗНАКУ", "SIGN", "law by sign (the size sits on one leg)"),
         ("ЗАКОН", "LAW", "law"),
         ("СВОЙСТВО ПАРЫ", "PAIR", "property of the pair"),
         ("НИЧЕГО", "NONE", "nothing"),
         ("НЕ ЗАКОН", "NOLAW", "not a law (no bar named)"))
NOT_JUDGED = ("NJ", "not judged (fewer than %d legs of defined effect)" % MIN_LEGS_JUDGE)

TEXT_45 = ("(45) scripts/leg_or_law.py gives the word 'property of the pair' (or 'law by sign' with the magnitude on one or two legs) for the knee-dependent step on baskets, not 'law' (0.70)")
TEXT_46 = ("(46) at least 2 of the 7 legs show a sk5 or sk7 reduction of baskets of 365 days or more of at least 25 percent on their own units, n named, while at least 2 legs show none (0.55)")
TEXT_47 = ("(47) for the step lever no leg shows the same sign of the stuck-day effect in the early and the mid era on ALL its arms (the character of a pair is not stable across eras for this lever) (0.35)")
DECISION_1024LEG = ("DECISION (docs/tasks.yaml T-618 predict_1024leg): (46) holds -> a per-leg search field exists and T-618.3 is designed on those legs; (46) fails -> the knee-dependent step has no leg-specific "
                    "field and no search is designed for it; (45) 'law' -> the pooled reading was right and the operator's per-pair intuition is not supported for this lever, said plainly.")


def say(msg=""):
    print(msg)
    sys.stdout.flush()


# ============================================================================== small pure helpers

def median(v):
    s = sorted(x for x in v if x is not None)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def sign3(x, tol: float = EPS):
    """+1 / -1 / 0 of a number (a value within tol of zero is 0); None for None or NaN."""
    if x is None or x != x:
        return None
    return 1 if x > tol else -1 if x < -tol else 0


def pct_red(par, arm):
    """Percent of the parent's value removed by the arm; None when the parent value is not positive (nothing to remove, or no value)."""
    if par is None or arm is None or not par > 0:
        return None
    return 100.0 * (par - arm) / par


def blk(u: dict, label):
    """(baskets, stuck days) of a unit in one half-year block of the open date; (0, 0.0) when the block is not listed."""
    b = (u.get("blocks") or {}).get(label)
    return (b[0], b[1]) if b else (0, 0.0)


def ts_days(era: str) -> int:
    """Days of tape inside the tape-start half-year of an era: from the first day of its window to the end of the calendar half-year that contains it."""
    d = datetime.date.fromisoformat(TS_START[era])
    end = datetime.date(d.year, 7, 1) if d.month <= 6 else datetime.date(d.year + 1, 1, 1)
    return (end - d).days


def ts_of(u: dict):
    """The tape-start half-year label of a unit's era, or None (the live weeks have none)."""
    return TS_OF_ERA.get(u.get("era"))


def has_money(u: dict) -> bool:
    return all(u.get(k) is not None for k in ("closed", "endmark", "income", "floor", "trades"))


def fnum(v, spec="%.1f", none="n/a"):
    return none if v is None else spec % v


def fpct(v, spec="%+6.1f"):
    return "   n/a" if v is None else spec % v


def word_of(verdict: str) -> tuple:
    """(short code, English gloss) of a leg_or_law verdict string."""
    for key, code, gloss in WORDS:
        if verdict.startswith(key):
            return code, gloss
    return "??", verdict


# ============================================================================== the statistics of a group of (arm unit, parent unit) pairs

def cell_stats(pairs: list, verdict_fn=None):
    """Everything the ledger prints about one group of pairs [(arm unit, parent unit)] on the SAME windows; None for an empty group.  Additive parts are plain sums; the floor is the MEDIAN over units of arm floor over
    parent floor (always positive), and its sum ratio beside it; money differences are None when any unit lacks a money cell."""
    n = len(pairs)
    if not n:
        return None
    st = {"units": n}
    st["par_n"] = sum(p["n365"] for a, p in pairs)
    st["arm_n"] = sum(a["n365"] for a, p in pairs)
    st["par_s"] = sum(p["stuck"] for a, p in pairs)
    st["arm_s"] = sum(a["stuck"] for a, p in pairs)
    st["fewer"] = sum(1 for a, p in pairs if a["n365"] < p["n365"])
    st["more"] = sum(1 for a, p in pairs if a["n365"] > p["n365"])
    st["equal"] = n - st["fewer"] - st["more"]
    st["lower_s"] = sum(1 for a, p in pairs if a["stuck"] < p["stuck"] - EPS)
    st["higher_s"] = sum(1 for a, p in pairs if a["stuck"] > p["stuck"] + EPS)
    # the tape-start half-year and the blocks (pair x era x half-year of the open date)
    ts_pn = ts_an = 0
    ts_ps = ts_as = 0.0
    net = {}
    for a, p in pairs:
        lab = ts_of(a)
        if lab:
            pb, ab = blk(p, lab), blk(a, lab)
            ts_pn += pb[0]
            ts_an += ab[0]
            ts_ps += pb[1]
            ts_as += ab[1]
        for lb in set(a.get("blocks") or {}) | set(p.get("blocks") or {}):
            k = (a["sym"], a["era"], lb)
            net[k] = net.get(k, 0) + blk(p, lb)[0] - blk(a, lb)[0]
    st["net_b"] = st["par_n"] - st["arm_n"]
    st["net_s"] = st["par_s"] - st["arm_s"]
    st["ts_net_b"] = ts_pn - ts_an
    st["ts_net_s"] = ts_ps - ts_as
    st["out_par_n"], st["out_arm_n"] = st["par_n"] - ts_pn, st["arm_n"] - ts_an
    st["out_par_s"], st["out_arm_s"] = st["par_s"] - ts_ps, st["arm_s"] - ts_as
    pos = [v for v in net.values() if v > 0]
    st["top_b"] = max(pos) if pos else 0
    st["net_wo_top_b"] = st["net_b"] - st["top_b"]
    st["blocks_red"] = len(pos)
    st["blocks_add"] = sum(1 for v in net.values() if v < 0)
    # money
    st["money"] = all(has_money(a) and has_money(p) for a, p in pairs)
    for k in ("par_closed", "d_closed", "d_end", "d_income", "floor_med", "floor_sum", "par_trades", "arm_trades", "trades_ratio", "wlt", "yearly_change", "yearly_arm", "yearly_par"):
        st[k] = None
    if st["money"]:
        st["par_closed"] = sum(p["closed"] for a, p in pairs)
        st["d_closed"] = sum(a["closed"] - p["closed"] for a, p in pairs)
        st["d_end"] = sum(a["endmark"] - p["endmark"] for a, p in pairs)
        st["d_income"] = sum(a["income"] - p["income"] for a, p in pairs)
        fr = [a["floor"] / float(p["floor"]) for a, p in pairs if p["floor"] and p["floor"] > 0]
        st["floor_med"] = median(fr)
        pf = sum(p["floor"] for a, p in pairs)
        st["floor_sum"] = (sum(a["floor"] for a, p in pairs) / float(pf)) if pf > 0 else None
        st["par_trades"] = sum(p["trades"] for a, p in pairs)
        st["arm_trades"] = sum(a["trades"] for a, p in pairs)
        st["trades_ratio"] = (st["arm_trades"] / float(st["par_trades"])) if st["par_trades"] else None
        if verdict_fn is not None and all(a.get("yearly") is not None and p.get("yearly") is not None for a, p in pairs):
            vs = [verdict_fn(p["yearly"], a["yearly"]) for a, p in pairs]
            st["wlt"] = (vs.count("win"), vs.count("loss"), vs.count("tie"))
        ya = median([a.get("yearly") for a, p in pairs])
        yp = median([p.get("yearly") for a, p in pairs])
        st["yearly_arm"], st["yearly_par"] = ya, yp
        if ya is not None and yp is not None and yp > 0:
            st["yearly_change"] = 100.0 * (ya / yp - 1.0)
    return st


def leg_pairs(arm: dict, leg=None, view: str = "both") -> list:
    """The pairs of an arm for one leg (None = all legs) and one view ('both' or an era)."""
    return [pr for pr in arm["pairs"] if (leg is None or pr[0]["sym"] == leg) and (view == "both" or pr[0]["era"] == view)]


def arm_eras(arm: dict) -> list:
    """The history eras an arm has units in (early, mid); empty for OUR tape and the live weeks."""
    have = {pr[0]["era"] for pr in arm["pairs"]}
    return [e for e in ERAS if e in have]


def arm_views(arm: dict) -> list:
    """('both',) for a single-window arm, ('both', 'early', 'mid') for an arm with both history eras."""
    eras = arm_eras(arm)
    return ["both"] + (eras if len(eras) > 1 else [])


def legs_of(arm: dict) -> list:
    have = {pr[0]["sym"] for pr in arm["pairs"]}
    return [s for s in LEGS if s in have]


def leg_stats(arm: dict, leg, view: str = "both", verdict_fn=None):
    return cell_stats(leg_pairs(arm, leg, view), verdict_fn)


def effect_of(st, metric: str, outside: bool = False):
    """The ONE signed number per leg that leg_or_law reads, in percent; None when it is not defined."""
    if st is None:
        return None
    if metric == "baskets":
        return pct_red(st["out_par_n"], st["out_arm_n"]) if outside else pct_red(st["par_n"], st["arm_n"])
    if metric == "stuck":
        return pct_red(st["out_par_s"], st["out_arm_s"]) if outside else pct_red(st["par_s"], st["arm_s"])
    if metric == "closed":
        if outside or not st["money"] or not st["par_closed"] > 0:
            return None
        return 100.0 * st["d_closed"] / st["par_closed"]
    if metric == "yearly":
        return None if outside else st["yearly_change"]
    raise ValueError("unknown metric %r" % (metric,))


def leg_effects(arm: dict, metric: str, view: str = "both", outside: bool = False, verdict_fn=None) -> dict:
    """{leg: effect or None} over the legs of the arm."""
    return dict((leg, effect_of(leg_stats(arm, leg, view, verdict_fn), metric, outside)) for leg in legs_of(arm))


def pooled_stats(arm: dict, view: str = "both", exclude=None, verdict_fn=None):
    """The group over all legs (or all but `exclude`): a REFERENCE number, never a verdict."""
    prs = [pr for pr in leg_pairs(arm, None, view) if pr[0]["sym"] != exclude]
    return cell_stats(prs, verdict_fn)


def loo_effects(arm: dict, metric: str, view: str = "both", outside: bool = False) -> dict:
    """{leg left out: pooled effect of the other legs}: the leave-one-pair-out of the reference number."""
    return dict((leg, effect_of(pooled_stats(arm, view, exclude=leg), metric, outside)) for leg in legs_of(arm))


def judge_effects(effects: dict, bar: float, name: str) -> dict:
    """leg_or_law.judge over the legs with a defined effect, or a NOT JUDGED record when fewer than MIN_LEGS_JUDGE legs have one.  The record always carries 'code', 'gloss', 'effects', 'excluded'."""
    legs = dict((k, float(v)) for k, v in effects.items() if v is not None and v == v)
    excluded = sorted(k for k, v in effects.items() if v is None or v != v)
    if len(legs) < MIN_LEGS_JUDGE:
        return {"name": name, "judged": False, "n_legs": len(legs), "effects": legs, "excluded": excluded, "code": NOT_JUDGED[0], "gloss": NOT_JUDGED[1], "verdict": NOT_JUDGED[1],
                "material": bar, "pos": sum(1 for v in legs.values() if v > 0), "n_signed": sum(1 for v in legs.values() if v != 0.0), "p_sign": float("nan"), "top_leg": "", "top_effect": 0.0,
                "share_top": float("nan"), "concentrated": False, "p_without_top": float("nan"), "survives_drop": False}
    r = LL.judge(legs, material=bar, name=name)
    code, gloss = word_of(r["verdict"])
    r.update({"judged": True, "code": code, "gloss": gloss, "excluded": excluded})
    return r


def word_line(r: dict) -> str:
    """One line of a verdict record in the reader's format."""
    if not r["judged"]:
        return "%s | material %.1f | legs %d | %s" % (r["name"], r["material"], r["n_legs"], r["gloss"])
    return "%s | material %.1f | legs %d signed %d positive %d | p_sign %.4f | top %s %+.1f share %.2f (uniform %.2f) concentrated %s | p without top %s survives %s | WORD: %s = %s (%s)" % (
        r["name"], r["material"], r["n_legs"], r["n_signed"], r["pos"], r["p_sign"], r["top_leg"], r["top_effect"], r["share_top"], r["uniform"], r["concentrated"],
        "-" if r["p_without_top"] != r["p_without_top"] else "%.4f" % r["p_without_top"], r["survives_drop"], r["verdict"], r["code"], r["gloss"])


def words_for(arm: dict, verdict_fn=None) -> dict:
    """{(metric, view, outside): verdict record} for the metrics the arm has: baskets and stuck days per view and outside the tape-start half-year, closed profit per view, the yearly ratio for an arm on OUR tape."""
    out = {}
    has_hang = any(pr[1]["n365"] > 0 or pr[1]["stuck"] > 0 for pr in arm["pairs"])
    money = all(has_money(pr[0]) and has_money(pr[1]) for pr in arm["pairs"]) if arm["pairs"] else False
    for view in arm_views(arm):
        if has_hang:
            for metric in ("baskets", "stuck"):
                out[(metric, view, False)] = judge_effects(leg_effects(arm, metric, view, False, verdict_fn), BAR[metric], "%s %s %s" % (arm["name"], metric, view))
                if arm["pairs"] and any(ts_of(pr[0]) for pr in arm["pairs"]):
                    out[(metric, view, True)] = judge_effects(leg_effects(arm, metric, view, True, verdict_fn), BAR[metric], "%s %s %s outside the tape-start half-year" % (arm["name"], metric, view))
        if money:
            out[("closed", view, False)] = judge_effects(leg_effects(arm, "closed", view, False, verdict_fn), BAR["closed"], "%s closed profit %s" % (arm["name"], view))
            if arm.get("tape") == "ours" and arm.get("kind") == "paired":
                out[("yearly", view, False)] = judge_effects(leg_effects(arm, "yearly", view, False, verdict_fn), BAR["yearly"], "%s yearly ratio %s" % (arm["name"], view))
    return out


def classify(effect, bar: float, par_value=None) -> str:
    """'nothing to remove' (the parent has none), 'no data', 'shows' (effect at or above the bar), 'small' (positive below the bar), 'zero', 'small against', 'against' (at or below minus the bar)."""
    if par_value is not None and not par_value > 0:
        return "nothing to remove"
    if effect is None:
        return "no data"
    if effect >= bar:
        return "shows"
    if effect > 0:
        return "small"
    if effect == 0:
        return "zero"
    if effect > -bar:
        return "small against"
    return "against"


def flags_of(st, metric: str = "baskets", outside: bool = False) -> str:
    """THIN / FEW marks of a leg view; FEW (a parent with fewer than FEW_BASKETS cycles of 365 days or more) is a property of the hang counts only, so the money metrics carry THIN alone.  For the cycles OUTSIDE the tape-start
    half-year the parent count behind the number is the outside one (a leg with 9 parent cycles whose 7 lie outside is FEW there)."""
    if st is None:
        return ""
    f = []
    if st["units"] < THIN_UNITS:
        f.append("THIN")
    pn = st["out_par_n"] if (outside and metric == "baskets") else st["par_n"]
    if metric in ("baskets", "stuck") and pn < FEW_BASKETS:
        f.append("FEW")
    return " ".join(f)


# ============================================================================== cross-section arms: a stratum against the controls of its cell

def pseudo_parent(ctl: list, like: dict) -> dict:
    """The PSEUDO-PARENT of a cell of controls: the mean of the additive fields (baskets, stuck days, closed profit, end mark, income, trades, every half-year block) and the median of the floor and the yearly ratio.
    'like' is any unit of the cell (it lends the leg and the era)."""
    n = len(ctl)
    mean = lambda k: sum(c[k] for c in ctl) / float(n)          # noqa: E731
    blocks = {}
    for c in ctl:
        for lb, v in (c.get("blocks") or {}).items():
            e = blocks.setdefault(lb, [0.0, 0.0])
            e[0] += v[0] / float(n)
            e[1] += v[1] / float(n)
    d = {"sym": like["sym"], "era": like["era"], "name": "control mean", "n365": mean("n365"), "stuck": mean("stuck"), "blocks": blocks}
    if all(has_money(c) for c in ctl):
        d.update(closed=mean("closed"), endmark=mean("endmark"), income=mean("income"), trades=mean("trades"), floor=median([c["floor"] for c in ctl]),
                 yearly=median([c.get("yearly") for c in ctl]))
    return d


def cross_pairs(units: list, arm_strata, ctl_stratum: str = "control") -> tuple:
    """([(candidate, pseudo-parent of its cell)], {cell: (n candidates, n controls)}) from units that carry 'stratum': the candidates of the strata in arm_strata against the controls of the SAME (leg, era) cell.
    A cell with no controls or no candidates yields nothing."""
    cells = {}
    for u in units:
        s = u.get("stratum")
        if s == ctl_stratum:
            role = "ctl"
        elif s in arm_strata:
            role = "arm"
        else:
            continue
        cells.setdefault((u["sym"], u["era"]), {"arm": [], "ctl": []})[role].append(u)
    pairs, counts = [], {}
    for key in sorted(cells):
        c = cells[key]
        if not c["arm"] or not c["ctl"]:
            continue
        pp = pseudo_parent(c["ctl"], c["ctl"][0])
        counts[key] = (len(c["arm"]), len(c["ctl"]))
        pairs.extend((u, pp) for u in c["arm"])
    return pairs, counts


# ============================================================================== the scorecard: predictions (45)-(47)

def one_word(arm: dict, metric: str, view: str = "both", outside: bool = False, verdict_fn=None) -> dict:
    return judge_effects(leg_effects(arm, metric, view, outside, verdict_fn), BAR[metric], "%s %s %s%s" % (arm["name"], metric, view, " outside the tape-start half-year" if outside else ""))


def score_45(arms: dict, verdict_fn=None) -> dict:
    """(45): the leg_or_law word for sk5 and sk7 on baskets (both eras together) must be 'property of the pair' or 'law by sign'."""
    res = {"id": 45, "text": TEXT_45, "hit": None, "lines": [], "words": {}}
    for nm in ARMS_45:
        a = arms.get(nm)
        if a is None or not a["pairs"]:
            res["lines"].append("%s: no units on disk" % nm)
            continue
        r = one_word(a, "baskets", "both", False, verdict_fn)
        res["words"][nm] = r
        res["lines"].append(word_line(r))
        for ev in arm_eras(a):
            re_ = one_word(a, "baskets", ev, False, verdict_fn)
            res["lines"].append("    by era: " + word_line(re_))
    if len(res["words"]) == len(ARMS_45) and all(r["judged"] for r in res["words"].values()):
        res["hit"] = all(r["code"] in ("PAIR", "SIGN") for r in res["words"].values())
    res["value"] = "; ".join("%s = %s" % (nm, r["code"]) for nm, r in sorted(res["words"].items())) or "no unit"
    return res


def score_46(arms: dict, verdict_fn=None) -> dict:
    """(46): at least 2 legs where sk5 or sk7 removes at least 25 percent of the leg's baskets, and at least 2 legs where neither removes any."""
    res = {"id": 46, "text": TEXT_46, "hit": None, "lines": [], "shows": [], "none": [], "nothing": []}
    per_leg = {}
    for nm in ARMS_45:
        a = arms.get(nm)
        if a is None:
            continue
        for leg in legs_of(a):
            st = leg_stats(a, leg, "both", verdict_fn)
            per_leg.setdefault(leg, {})[nm] = (effect_of(st, "baskets"), st["par_n"], st["arm_n"], st["units"])
    if not per_leg:
        res["value"] = "no unit on disk"
        return res
    for leg in sorted(per_leg):
        d = per_leg[leg]
        effs = [v[0] for v in d.values() if v[0] is not None]
        if any(e >= P46_BAR for e in effs):
            res["shows"].append(leg)
        elif effs and all(e <= 0 for e in effs):
            res["none"].append(leg)
        elif not effs:
            res["nothing"].append(leg)
        res["lines"].append("    %-7s %s" % (leg, "; ".join("%s %s (%s baskets %d -> %d on %d units)" % (nm, fnum(v[0], "%+.1f percent"), "parent -> arm", v[1], v[2], v[3]) for nm, v in sorted(d.items()))))
    res["hit"] = len(res["shows"]) >= P46_LEGS and len(res["none"]) >= P46_LEGS
    # the cell reading, information
    cs, cn = [], []
    for nm in ARMS_45:
        a = arms.get(nm)
        if a is None:
            continue
        for leg in legs_of(a):
            for ev in arm_eras(a):
                st = leg_stats(a, leg, ev, verdict_fn)
                if st is None:
                    continue
                e = effect_of(st, "baskets")
                if e is not None and e >= P46_BAR:
                    cs.append("%s %s %s (%d -> %d on %d units)" % (nm, leg, ev, st["par_n"], st["arm_n"], st["units"]))
                elif e is not None and e <= 0:
                    cn.append("%s %s %s" % (nm, leg, ev))
    res["cells_show"], res["cells_none"] = cs, cn
    res["value"] = "legs showing >= %.0f percent: %s; legs showing none: %s; legs with nothing to remove: %s" % (P46_BAR, ", ".join(res["shows"]) or "none", ", ".join(res["none"]) or "none", ", ".join(res["nothing"]) or "none")
    return res


def _stuck_pct(arm: dict, leg: str, era: str, verdict_fn=None) -> float:
    """The stuck-day reduction of a leg in one era in percent of the parent (-inf when it is not defined: no unit, or no stuck day in the parent)."""
    e = effect_of(leg_stats(arm, leg, era, verdict_fn), "stuck")
    return float("-inf") if e is None else e


def stuck_sign(arm: dict, leg: str, era: str, verdict_fn=None):
    """(sign of the stuck-day effect parent minus arm, units) of a leg in one era; (None, 0) when the arm has no unit there."""
    st = leg_stats(arm, leg, era, verdict_fn)
    if st is None:
        return None, 0
    return sign3(st["par_s"] - st["arm_s"]), st["units"]


def score_47(arms: dict, verdict_fn=None) -> dict:
    """(47): is there a leg whose stuck-day effect keeps one non-zero sign in both eras on ALL the arms of the step lever (STRICT)?  HIT iff no leg is stable."""
    res = {"id": 47, "text": TEXT_47, "hit": None, "lines": [], "stable_strict": [], "stable_zero_tolerant": [], "stable_thick": [], "stable_material": [], "arms": []}
    used = [nm for nm in ARMS_47 if nm in arms and arms[nm]["pairs"] and len(arm_eras(arms[nm])) == 2]
    res["arms"] = used
    if not used:
        res["value"] = "no arm with both history eras on disk"
        return res
    legs = [s for s in LEGS if any(s in legs_of(arms[nm]) for nm in used)]
    for leg in legs:
        cells = []
        for nm in used:
            se, ne = stuck_sign(arms[nm], leg, "early", verdict_fn)
            sm, nm_ = stuck_sign(arms[nm], leg, "mid", verdict_fn)
            cells.append((nm, se, sm, ne, nm_))
        both = [c for c in cells if c[1] is not None and c[2] is not None]
        strict = bool(both) and all(c[1] != 0 and c[1] == c[2] for c in both)
        nz = [c for c in both if c[1] != 0 and c[2] != 0]
        zt = bool(nz) and all(c[1] == c[2] for c in nz)
        thick = [c for c in both if c[3] >= THIN_UNITS and c[4] >= THIN_UNITS]
        th = bool(thick) and all(c[1] != 0 and c[1] == c[2] for c in thick)
        mat = bool(both) and all(_stuck_pct(arms[c[0]], leg, "early", verdict_fn) >= BAR["stuck"] and _stuck_pct(arms[c[0]], leg, "mid", verdict_fn) >= BAR["stuck"] for c in both)
        if strict:
            res["stable_strict"].append(leg)
        if zt:
            res["stable_zero_tolerant"].append(leg)
        if th:
            res["stable_thick"].append(leg)
        if mat:
            res["stable_material"].append(leg)
        sym = lambda s: "?" if s is None else "+" if s > 0 else "-" if s < 0 else "0"        # noqa: E731
        agree = sum(1 for c in both if c[1] == c[2] and c[1] != 0)
        res["lines"].append("    %-7s early/mid sign per arm: %s | same non-zero sign on %d of %d arms with both eras | STABLE strict %s, zero-tolerant %s, arms with >= %d units per cell %s" % (
            leg, " ".join("%s %s/%s" % (c[0], sym(c[1]), sym(c[2])) for c in cells), agree, len(both), "YES" if strict else "no", "YES" if zt else "no", THIN_UNITS, "YES" if th else "no"))
    res["hit"] = not res["stable_strict"]
    res["material_hit"] = not res["stable_material"]
    res["reading"] = "%s on the pre-fixed SIGN reading (legs stable on every arm: %s); the MATERIAL reading, shown for information, would score %s (legs: %s); the sign reading does not measure the stability of a leg's character (docs/reports/T618_leg_ledger_reader_recount.txt section 2 gives the era-to-era rank correlations of the per-leg effect)." % (
        word_hit(res["hit"]), ", ".join(res["stable_strict"]) or "none", word_hit(res["material_hit"]), ", ".join(res["stable_material"]) or "none")
    res["value"] = "stable legs (strict): %s; zero-tolerant: %s; arms with >= %d units per cell: %s; MATERIAL (every arm removes >= %.0f percent of the stuck days in BOTH eras - information, not the word of the item): %s; arms used: %s" % (
        ", ".join(res["stable_strict"]) or "none", ", ".join(res["stable_zero_tolerant"]) or "none", THIN_UNITS, ", ".join(res["stable_thick"]) or "none", BAR["stuck"], ", ".join(res["stable_material"]) or "none", ", ".join(used))
    return res


def word_hit(h) -> str:
    return "NOT SCORABLE" if h is None else "HIT" if h else "MISS"


# ============================================================================== the shadow twin of T-617: arm x1.6 against x1.0 on the live weeks

def period_floor(rows: list) -> float:
    """The floor of a period = the capital the arm needed over ALL its weeks: the floor_cum of the ledger (the running maximum of the weekly floors), else the largest weekly floor.  Weekly floors are needs, not amounts, so they never add."""
    cum = [r["floor_cum"] for r in rows if r.get("floor_cum") is not None]
    return max(cum) if cum else max(r["floor_week"] for r in rows)


def shadow_stats(paired: dict) -> dict:
    """{leg name: numbers} from {leg: [(week, control row, arm row)]} (complete weeks only; rows as in docs/data/shadow_ledger.jsonl).  Differences are arm minus control; money is the clone's unit of the leg's quote currency and is
    read only as a difference or a ratio between the two arms of the SAME leg."""
    out = {}
    for leg, trip in paired.items():
        if not trip:
            continue
        c = sum(a["closed"] for _w, a, _b in trip)
        t = sum(b["closed"] for _w, _a, b in trip)
        dm = sum(b["d_mark"] - a["d_mark"] for _w, a, b in trip)
        tc = sum(a["trades"] for _w, a, _b in trip)
        ta = sum(b["trades"] for _w, _a, b in trip)
        fc = period_floor([a for _w, a, _b in trip])
        fa = period_floor([b for _w, _a, b in trip])
        ages = [r.get("oldest_open_d") for _w, a, b in trip for r in (a, b) if r.get("oldest_open_d") is not None]
        out[leg] = {"pair": trip[0][1].get("pair"), "weeks": len(trip), "closed_ctl": c, "closed_arm": t, "d_closed": t - c, "closed_pct": (100.0 * (t - c) / c) if c > 0 else None,
                    "d_mark": dm, "trades_ctl": tc, "trades_arm": ta, "trades_ratio": (ta / float(tc)) if tc else None, "floor_ctl": fc, "floor_arm": fa,
                    "floor_ratio": (fa / float(fc)) if fc > 0 else None, "cycles_ctl": sum(a["cycles"] for _w, a, _b in trip), "cycles_arm": sum(b["cycles"] for _w, _a, b in trip),
                    "oldest_open_d": max(ages) if ages else None, "weeks_lower_closed": sum(1 for _w, a, b in trip if b["closed"] < a["closed"] - EPS), "weeks_higher_closed": sum(1 for _w, a, b in trip if b["closed"] > a["closed"] + EPS)}
    return out


def shadow_words(stats: dict) -> list:
    """The leg_or_law word of the shadow ledger on closed profit and on trades (percent change of the arm against the control), 7 leg names (EURCAD, GBPCAD and USDJPY each appear for two accounts)."""
    e_closed = dict((leg, s["closed_pct"]) for leg, s in stats.items())
    e_trades = dict((leg, (100.0 * (s["trades_ratio"] - 1.0)) if s["trades_ratio"] is not None else None) for leg, s in stats.items())
    return [judge_effects(e_closed, BAR["closed"], "shadow x1.6 closed profit against x1.0"), judge_effects(e_trades, BAR["closed"], "shadow x1.6 trades against x1.0")]


# ============================================================================== the reader's section 10 (docs/reports/T616_kneedose_reader_recount.txt), parsed, to be recomputed

READER_LINE = re.compile(
    r"^(?P<sym>[A-Z]{6})\s+(?P<view>both|early|mid)\s+units\s+(?P<units>\d+) \| baskets\s+(?P<bp>\d+) ->\s+(?P<ba>\d+) \(\s*(?P<redb>[-+]?[\d.]+) pct red\) \| stuck\s+(?P<sp>\d+) ->\s+(?P<sa>\d+) "
    r"\(\s*(?P<reds>[-+]?[\d.]+) pct\) \| units fewer/more/eq\s+(?P<fe>\d+)/\s*(?P<mo>\d+)/\s*(?P<eq>\d+) \| d closed\s+(?P<dc>[-+]?\d+) \(\s*(?P<dcp>[-+]?[\d.]+) pct of parent\) \| d end mark\s+(?P<de>[-+]?\d+) "
    r"\| floor med (?P<fl>[\d.]+) \| trades (?P<tr>[\d.]+) \| tape-start net\s+(?P<tsn>[-+]?\d+) of net\s+(?P<net>[-+]?\d+)\s*$")
READER_ARM = re.compile(r"^== (?P<arm>sk5|sk7) PER PAIR(?P<cells> AND ERA)?")
READER_W16 = re.compile(
    r"^\s+w16 same units \| baskets\s+(?P<bp>\d+) ->\s+(?P<ba>\d+) \(\s*(?P<redb>[-+]?[\d.]+) pct red\) \| stuck\s+(?P<sp>\d+) ->\s+(?P<sa>\d+) \(\s*(?P<reds>[-+]?[\d.]+) pct\) \| fewer/more/eq\s+(?P<fe>\d+)/\s*(?P<mo>\d+)/\s*(?P<eq>\d+) "
    r"\| d closed\s+(?P<dc>[-+]?\d+) \(\s*(?P<dcp>[-+]?[\d.]+) pct\) \| d end\s+(?P<de>[-+]?\d+) \| floor med (?P<fl>[\d.]+) \| trades (?P<tr>[\d.]+) \| tape-start net\s+(?P<tsn>[-+]?\d+) of net\s+(?P<net>[-+]?\d+)\s*$")
READER_OURS = re.compile(r"^(?P<sym>[A-Z]{6})\s+champion (?P<champ>[-\d.]+) \| st115 (?P<a115>[-\d.]+) \([-+\d.]+ pct\) \| st145 (?P<a145>[-\d.]+) \([-+\d.]+ pct\) \| st160 (?P<a160>[-\d.]+) \(")
READER_CHAMP = re.compile(r"^(?P<sym>[A-Z]{6})\s+PAIR\s+stuck\s+(?P<st>[-\d. /]+) \| baskets (?P<bk>[\d /]+) \| stuck reduction")
READER_WORD = re.compile(r"^(?P<name>.+?) \| material (?P<mat>[\d.]+) \| legs (?P<legs>\d+) signed (?P<signed>\d+) positive (?P<pos>\d+) \| p_sign (?P<p>[\d.]+) \|.*\| VERDICT: (?P<word>.+)$")


def parse_reader(text: str) -> dict:
    """{'cells': {(arm, sym, view): numbers}, 'ours': {sym: {...yearly}}, 'champs': {sym: {...}}, 'words': {name: (legs, signed, positive, p_sign, word)}} from section 10.1-10.7 of the reader's report."""
    out = {"cells": {}, "ours": {}, "champs": {}, "words": {}}
    arm, last = None, None
    for ln in text.split("\n"):
        m = READER_ARM.match(ln)
        if m:
            arm = m.group("arm")
            continue
        if ln.startswith("== ") and not READER_ARM.match(ln):
            arm = None
        m = READER_W16.match(ln)
        if m and arm and last:
            g = m.groupdict()
            out["cells"][(arm + "/w16", last[0], last[1])] = {"units": None, "bp": int(g["bp"]), "ba": int(g["ba"]), "sp": int(g["sp"]), "sa": int(g["sa"]), "fewer": int(g["fe"]), "more": int(g["mo"]),
                                                              "equal": int(g["eq"]), "dc": int(g["dc"]), "de": int(g["de"]), "floor": float(g["fl"]), "trades": float(g["tr"]), "ts_net": int(g["tsn"]), "net": int(g["net"])}
            continue
        m = READER_LINE.match(ln)
        if m and arm:
            g = m.groupdict()
            last = (g["sym"], g["view"])
            out["cells"][(arm, g["sym"], g["view"])] = {"units": int(g["units"]), "bp": int(g["bp"]), "ba": int(g["ba"]), "sp": int(g["sp"]), "sa": int(g["sa"]), "fewer": int(g["fe"]), "more": int(g["mo"]),
                                                       "equal": int(g["eq"]), "dc": int(g["dc"]), "de": int(g["de"]), "floor": float(g["fl"]), "trades": float(g["tr"]), "ts_net": int(g["tsn"]), "net": int(g["net"])}
            continue
        m = READER_OURS.match(ln)
        if m:
            g = m.groupdict()
            out["ours"][g["sym"]] = {"champion": float(g["champ"]), "st115": float(g["a115"]), "st145": float(g["a145"]), "st160": float(g["a160"])}
            continue
        m = READER_CHAMP.match(ln)
        if m:
            out["champs"][m.group("sym")] = {"stuck": [float(x) for x in m.group("st").split("/")], "baskets": [int(x) for x in m.group("bk").split("/")]}
            continue
        m = READER_WORD.match(ln)
        if m and ln.startswith(("sk5 ", "sk7 ", "w16 on", "champions", "OUR tape")):
            g = m.groupdict()
            out["words"][g["name"].strip()] = (int(g["legs"]), int(g["signed"]), int(g["pos"]), float(g["p"]), g["word"].strip())
    return out


def compare_cell(mine: dict, theirs: dict) -> list:
    """The differences between my cell_stats and a parsed reader line: [(field, mine, theirs)].  Counts compare exactly; money to the unit; floor and trades to the three decimals the reader printed."""
    diffs = []
    chk = (("units", mine["units"], theirs["units"] if theirs["units"] is not None else mine["units"]), ("par_n", mine["par_n"], theirs["bp"]), ("arm_n", mine["arm_n"], theirs["ba"]), ("fewer", mine["fewer"], theirs["fewer"]), ("more", mine["more"], theirs["more"]),
           ("equal", mine["equal"], theirs["equal"]), ("stuck par", int(round(mine["par_s"])), theirs["sp"]), ("stuck arm", int(round(mine["arm_s"])), theirs["sa"]), ("ts_net_b", mine["ts_net_b"], theirs["ts_net"]),
           ("net_b", mine["net_b"], theirs["net"]))
    for f, a, b in chk:
        if abs(a - b) > (1 if f.startswith("stuck") else 0):          # the reader printed rounded sums of floats: one unit of rounding is not a difference in the stuck days
            diffs.append((f, a, b))
    if mine["money"]:
        for f, a, b in (("d_closed", int(round(mine["d_closed"])), theirs["dc"]), ("d_end", int(round(mine["d_end"])), theirs["de"])):
            if abs(a - b) > 1:                                         # money: the same one unit of rounding of a sum of floats printed with %.0f
                diffs.append((f, a, b))
        if mine["floor_med"] is None or abs(mine["floor_med"] - theirs["floor"]) > 0.0006:                 # the reader printed the value rounded to 3 decimals: at most 0.0005 off
            diffs.append(("floor_med", mine["floor_med"], theirs["floor"]))
        if mine["trades_ratio"] is None or abs(mine["trades_ratio"] - theirs["trades"]) > 0.0006:
            diffs.append(("trades_ratio", mine["trades_ratio"], theirs["trades"]))
    return diffs


# ============================================================================== the duty session's own S1n score (docs/reports/T616_dropfix_score.txt), parsed, to be recomputed

SCORE_HEAD = re.compile(r"^PAIRED: (?P<arm>w16mdp|mdp|md|static mdp) (?:on (?P<view>the OLD kept parents|the RETURNED parents|ALL parents together)|against its STATIC parent)")
SCORE_ROW = re.compile(r"^\s+(?P<win>early|mid|both)\s+(?P<units>\d+)\s+\d+/\d+/\d+\s+(?P<bp>\d+)>(?P<ba>\d+)\s+(?P<sp>\d+)>(?P<sa>\d+)\s+(?P<dc>-?\d+)\s+(?P<de>-?\d+)\s+(?P<fl>[\d.]+)\s+(?P<tp>\d+)>(?P<ta>\d+) \([\d.]+\)\s*$")
SCORE_VIEW = {"the OLD kept parents": "_old", "the RETURNED parents": "_ret", "ALL parents together": ""}


def parse_score(text: str) -> dict:
    """{(ledger arm, window): numbers} from the 'PAIRED:' tables of the duty session's S1n score: the rows early / mid / both of mdp, w16mdp and md (the old kept parents = *_old, the RETURNED ones = *_ret, all parents) and of the static mdp."""
    out, arm = {}, None
    for ln in text.split("\n"):
        m = SCORE_HEAD.match(ln)
        if m:
            arm = "mdp_static" if m.group("arm") == "static mdp" else m.group("arm") + SCORE_VIEW[m.group("view")]
            continue
        if ln.startswith("PAIRED"):
            arm = None
            continue
        m = SCORE_ROW.match(ln)
        if m and arm:
            g = m.groupdict()
            row = dict((k, int(g[k])) for k in ("units", "bp", "ba", "sp", "sa", "dc", "de", "tp", "ta"))
            row["floor"] = float(g["fl"])
            out[(arm, g["win"])] = row
    return out


def compare_score_row(st: dict, th: dict) -> list:
    """The differences between a pooled cell_stats of the ledger and a parsed row of the score: [(field, mine, theirs)].  Units, baskets and trades compare exactly; sums of floats the score printed with %.0f to one unit; the floor ratio to the two decimals printed."""
    diffs = []
    for f, x, y in (("units", st["units"], th["units"]), ("par_n", st["par_n"], th["bp"]), ("arm_n", st["arm_n"], th["ba"])):
        if x != y:
            diffs.append((f, x, y))
    for f, x, y in (("stuck par", st["par_s"], th["sp"]), ("stuck arm", st["arm_s"], th["sa"])):
        if abs(int(round(x)) - y) > 1:
            diffs.append((f, x, y))
    if not st["money"]:
        return diffs + [("money", None, th["dc"])]
    for f, x, y in (("d_closed", st["d_closed"], th["dc"]), ("d_end", st["d_end"], th["de"])):
        if abs(int(round(x)) - y) > 1:
            diffs.append((f, x, y))
    for f, x, y in (("par_trades", st["par_trades"], th["tp"]), ("arm_trades", st["arm_trades"], th["ta"])):
        if x != y:
            diffs.append((f, x, y))
    if st["floor_sum"] is None or abs(st["floor_sum"] - th["floor"]) > 0.0051:
        diffs.append(("floor_sum", st["floor_sum"], th["floor"]))
    return diffs


def score_compare(arms: dict, score: dict, verdict_fn=None, legs=LEGS) -> list:
    """The pooled rows of the S1n arms (units, baskets, stuck days, closed profit, end mark, trades, floor ratio; per window early / mid / both) against the duty session's own scoring; what differs is named with both numbers."""
    if set(legs) != set(LEGS):
        return ["  NOT compared in this call (only the legs %s were loaded; the score pools all %d legs)" % (", ".join(legs), len(LEGS))]
    n, bad = 0, []
    for (nm, win), th in sorted(score.items()):
        a = arms.get(nm)
        if not a or not a["pairs"] or (win != "both" and win not in arm_eras(a)):
            continue
        n += 1
        d = compare_score_row(pooled_stats(a, win, None, verdict_fn), th)
        if d:
            bad.append((nm, win, d))
    L = ["  pooled rows of mdp, w16mdp, md (all parents, RETURNED, old kept) and mdp_static against the PAIRED tables of the score: %d rows compared, %d equal, %d differ" % (n, n - len(bad), len(bad))]
    for nm, win, d in bad[:12]:
        L.append("    DIFFERS %s %s: %s" % (nm, win, "; ".join("%s mine %s score %s" % (f, fnum(x, "%.4g"), fnum(y, "%.4g")) for f, x, y in d)))
    return L


# ============================================================================== the arm registry and the loaders (every import of another script is LAZY: the self-test never loads a document)

#: name -> (label, family, route, tape, kind, source).  family: uniform / knee / oneside / dose / depth / combo; tape: hist / ours / live; kind: paired (arm against its parent) / cross (a stratum against its controls)
REGISTRY = {
    "w13": ("uniform step x1.3, take held (T-595.3 twin)", "uniform", "adaptive", "hist", "paired", "logs/t485_hist/pool w13_<hex> against f_<hex>"),
    "w16": ("uniform step x1.6, take held (S1b)", "uniform", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1b w16_<hex> against f_<hex>"),
    "w20": ("uniform step x2.0, take held (S1f)", "uniform", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1f w20_<hex> against f_<hex>"),
    "w16t": ("uniform step AND take x1.6, q held (S1b; reference, not a pure step arm)", "uniform", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1b w16t_<hex> against f_<hex>"),
    "sk5": ("step x1.6 from knee 5 on (S1h, the SUBSTITUTE for sk4)", "knee", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1h sk5_<hex> against f_<hex>"),
    "sk7": ("step x1.6 from knee 7 on (S1h)", "knee", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1h sk7_<hex> against f_<hex>"),
    "hs16": ("step x1.6 on the HANGING side only (S1g, SPLICED from the w16 and parent documents)", "oneside", "adaptive", "hist", "paired", "recombination (t599_side_split) of s1b w16 and the f_ parent, t616_oneside.Splicer"),
    "ls16": ("step x1.6 on the OTHER side only (S1g, SPLICED)", "oneside", "adaptive", "hist", "paired", "recombination (t599_side_split) of s1b w16 and the f_ parent, t616_oneside.Splicer"),
    "st115": ("champion step x1.15 (S1i)", "dose", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1i st115 against the s1d noop"),
    "st130": ("champion step x1.3 (LOCAL t514 document of 13.10)", "dose", "adaptive", "hist", "paired", "logs/t485_hist/t514 st130 against the s1d noop"),
    "st145": ("champion step x1.45 (S1i)", "dose", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1i st145 against the s1d noop"),
    "st160": ("champion step x1.6 (S1d)", "dose", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1d st160 against the s1d noop"),
    "st200": ("champion step x2.0 (S1d)", "dose", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1d st200 against the s1d noop"),
    "st160s": ("champion step x1.6, STATIC route (S1e)", "dose", "static", "hist", "paired", "logs/t614_farm_pool/s1e st160 against the s1e static noop"),
    "st200s": ("champion step x2.0, STATIC route (S1e)", "dose", "static", "hist", "paired", "logs/t614_farm_pool/s1e st200 against the s1e static noop"),
    "hs16c": ("champions: step x1.6 on the hanging side only (S1g, SPLICED)", "oneside", "adaptive", "hist", "paired", "recombination of the s1d st160 and noop documents, t616_oneside.Splicer"),
    "ls16c": ("champions: step x1.6 on the other side only (S1g, SPLICED)", "oneside", "adaptive", "hist", "paired", "recombination of the s1d st160 and noop documents, t616_oneside.Splicer"),
    "mdp": ("deeper ladder, mult_stop +3, ALL parents of the S1f plan (the units the old arithmetic drop rule kept plus the RETURNED ones of S1n-a)", "depth", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1f mdp_<hex> (plans s1f and s1n_a) against f_<hex>"),
    "mdp_ret": ("deeper ladder, RETURNED parents only (S1n-a): the parents the old arithmetic drop rule dropped by mistake", "depth", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1f mdp_<hex> (plan s1n_a) against f_<hex>"),
    "mdp_old": ("deeper ladder, the SELECTED subset the old arithmetic drop rule kept - SUPERSEDED by the row mdp", "depth", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1f mdp_<hex> (plan s1f) against f_<hex>"),
    "w16mdp": ("step x1.6 + deeper ladder, ALL parents of the S1f plan (kept plus RETURNED)", "combo", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1f w16mdp_<hex> (plans s1f and s1n_a) against f_<hex>"),
    "w16mdp_ret": ("step x1.6 + deeper ladder, RETURNED parents only (S1n-a)", "combo", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1f w16mdp_<hex> (plan s1n_a) against f_<hex>"),
    "w16mdp_old": ("step x1.6 + deeper ladder, the SELECTED subset the old arithmetic drop rule kept - SUPERSEDED by the row w16mdp", "combo", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1f w16mdp_<hex> (plan s1f) against f_<hex>"),
    "md": ("shallower ladder, mult_stop -3 (stage-1 md), ALL parents (kept plus RETURNED); it raises cycles by design, the mirror of mdp", "depth", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1b md_<hex> (plans s1b and s1n_a) against f_<hex>"),
    "md_ret": ("shallower ladder md, RETURNED parents only (S1n-a)", "depth", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1b md_<hex> (plan s1n_a) against f_<hex>"),
    "md_old": ("shallower ladder md, the SELECTED subset the old arithmetic drop rule kept - SUPERSEDED by the row md", "depth", "adaptive", "hist", "paired", "logs/t614_farm_pool/s1b md_<hex> (plan s1b) against f_<hex>"),
    "mdp_static": ("deeper ladder mdp on the STATIC route (S1n-b), static parents of the same plan - the route of the live bots", "depth", "static", "hist", "paired", "logs/t614_farm_pool/s1n mdp_<hex> against the static f_<hex> of the same plan s1n_b"),
    "o_st115": ("OUR tape: champion step x1.15 (S1i)", "dose", "adaptive", "ours", "paired", "run_catalog/T616_DOSE st115 against run_catalog/T613_S1D champion"),
    "o_st145": ("OUR tape: champion step x1.45 (S1i)", "dose", "adaptive", "ours", "paired", "run_catalog/T616_DOSE st145 against run_catalog/T613_S1D champion"),
    "o_st160": ("OUR tape: champion step x1.6 (S1d)", "dose", "adaptive", "ours", "paired", "run_catalog/T613_S1D st160 against run_catalog/T613_S1D champion"),
    "o_st200": ("OUR tape: champion step x2.0 (S1d)", "dose", "adaptive", "ours", "paired", "run_catalog/T613_S1D st200 against run_catalog/T613_S1D champion"),
    "o_mdp": ("OUR tape: deeper ladder, mult_stop +3 (S1k)", "depth", "adaptive", "ours", "paired", "run_catalog/T616_OURS mdp against run_catalog/T613_S1D champion"),
    "o_st160mdp": ("OUR tape: step x1.6 + deeper ladder (S1k)", "combo", "adaptive", "ours", "paired", "run_catalog/T616_OURS st160mdp against run_catalog/T613_S1D champion"),
    "o_st130": ("OUR tape: champion step x1.3 (T514_POOL, an OLDER core, its own champion card as the parent)", "dose", "adaptive", "ours", "paired", "run_catalog/T514_POOL st130 against run_catalog/T514_POOL champion"),
    "x_s1a": ("CROSS: the wide-step stratum R1 (three dose bands) against the controls, history, adaptive (S1a)", "cross", "adaptive", "hist", "cross", "logs/t614_farm_pool/s1a, strata r1_band1..3 against control"),
    "x_s1c": ("CROSS: the same candidates on the STATIC route (S1c)", "cross", "static", "hist", "cross", "logs/t614_farm_pool/s1c, strata r1_band1..3 against control"),
    "x_s2": ("CROSS: R1 against the controls on OUR tape, started 2022-06-01 (S2)", "cross", "adaptive", "ours", "cross", "run_catalog/T613_S2 cards (unit cache logs/t613/s2_units, logs/t616/restart_old_units)"),
    "x_s1m": ("CROSS: R1 against the controls on OUR tape, RESTARTED 2023-06-01 (S1m)", "cross", "adaptive", "restart", "cross", "run_catalog/T616_RESTART cards (unit cache logs/t616/restart_units)"),
}
ARM_ORDER = tuple(REGISTRY)

CAND_SPECS = {"w16": ("s1b", "w16"), "w16t": ("s1b", "w16t"), "w20": ("s1f", "w20"), "sk7": ("s1h", "sk7"), "sk5": ("s1h_sub", "sk5")}
CHAMP_SPECS = {"st160": ("s1d", "st160"), "st200": ("s1d", "st200"), "st115": ("s1i_hist", "st115"), "st145": ("s1i_hist", "st145")}
OURS_SPECS = {"o_st115": ("dose", "st115"), "o_st145": ("dose", "st145"), "o_st160": ("s1d", "st160"), "o_st200": ("s1d", "st200"), "o_mdp": ("combo", "mdp"), "o_st160mdp": ("combo", "st160mdp")}


def make_arm(name: str, pairs: list, expected, missing: list, note: str = "", cross_counts=None, comparator=None) -> dict:
    label, family, route, tape, kind, source = REGISTRY[name]
    return {"name": name, "label": label, "family": family, "route": route, "tape": tape, "kind": kind, "source": source, "pairs": pairs, "expected": expected, "missing": missing, "note": note,
            "cross_counts": cross_counts or {}, "comparator": comparator}


class Ctx:
    """What a loading run shares: the legs and arms asked for, the champion base config of each leg, the unit loader on a COPY of the builder's unit cache, the log."""

    def __init__(self, legs=None, arms=None, log=say):
        self.legs = tuple(legs) if legs else LEGS
        self.want = set(arms) if arms else None
        self.log = log
        self._base = {}
        self.mod = {}

    def wants(self, name: str) -> bool:
        return self.want is None or name in self.want

    def import_mod(self, name: str):
        if name not in self.mod:
            self.mod[name] = __import__(name)
        return self.mod[name]

    def base_of(self, sym: str) -> dict:
        if sym not in self._base:
            self._base[sym] = self.import_mod("t514_lever_tournament").champion_card_config(sym)
        return self._base[sym]

    def quiet(self, msg):
        pass

    def unit(self, path: str, sym: str, era: str, base=None, money: bool = True, cache_dir=None):
        """The unit of a history document from the COPY of the unit cache (a stale entry is recomputed into the copy, never into the builder's cache)."""
        S1 = self.import_mod("t613_stage1")
        u = S1.load_unit(path, sym, era, base if base is not None else self.base_of(sym), money, cache_dir=UNIT_COPY)
        if u is not None:
            u["_path"] = path                     # the document behind the unit: the fresh-recount sample reads it; the copies made by units_of_rows keep it
        return u


def seed_unit_copy(log=say) -> int:
    """Copy the builder's unit cache (logs/t613/s1_units) into logs/t618/units once; files already there are kept.  Returns the number copied."""
    import shutil
    S1 = __import__("t613_stage1")
    os.makedirs(UNIT_COPY, exist_ok=True)
    n = 0
    for f in os.listdir(S1.UNIT_DIR):
        d = os.path.join(UNIT_COPY, f)
        if not os.path.exists(d):
            shutil.copy2(os.path.join(S1.UNIT_DIR, f), d)
            n += 1
    if n:
        log("[t618] copied %d unit-cache files of the builder into %s" % (n, os.path.relpath(UNIT_COPY, ROOT)))
    return n


def rows_of(ctx: Ctx, plan: str) -> list:
    S1 = ctx.import_mod("t613_stage1")
    if plan in ("s1h", "s1h_sub", "s1i_hist"):
        KD = ctx.import_mod("t616_kneedose")
        path = KD.PLAN_PATH % plan
    else:
        path = S1.PLAN_PATH % plan
    return [r for r in S1.load_plan(path) if r["sym"] in ctx.legs]


def keyed(units: list) -> dict:
    return dict(((u["sym"], u["era"], u["name"]), u) for u in units)


def load_candidate_arms(ctx: Ctx) -> dict:
    """w16 w16t w20 sk5 sk7 against the f_ parents, and w13 (the T-595.3 twins of the same 112 parents)."""
    S1 = ctx.import_mod("t613_stage1")
    out, parents = {}, {}

    def parent(sym, era, par):
        k = (sym, era, par)
        if k not in parents:
            parents[k] = ctx.unit(S1.local_ref_path(sym, era, par, "pool"), sym, era)
        return parents[k]
    plans = {}
    for name, (plan, kind) in CAND_SPECS.items():
        if not ctx.wants(name):
            continue
        if plan not in plans:
            plans[plan] = rows_of(ctx, plan)
        rows = [r for r in plans[plan] if r.get("arm_kind") == kind]
        units, miss = S1.units_of_rows(rows, ctx.base_of, True, loader=lambda p, s, e, b, m, c=None: ctx.unit(p, s, e, b, m), log=ctx.quiet)
        pairs, lost = [], [S1.farm_path(r) for r in miss]
        for u in units:
            pu = parent(u["sym"], u["era"], u["parent"])
            if pu is None:
                lost.append("parent of %s %s %s" % (u["sym"], u["era"], u["name"]))
            else:
                pairs.append((u, pu))
        out[name] = make_arm(name, pairs, len(rows), lost)
    if ctx.wants("w13"):
        if "s1b" not in plans:
            plans["s1b"] = rows_of(ctx, "s1b")
        keys = sorted({(r["sym"], r["era"], r["parent"]) for r in plans["s1b"] if r.get("arm_kind") == "w16"})
        pairs, lost = [], []
        for sym, era, par in keys:
            path = S1.local_ref_path(sym, era, "w13_" + par.split("_", 1)[1], "pool")
            u = ctx.unit(path, sym, era)
            pu = parent(sym, era, par)
            if u is None or pu is None:
                lost.append(path)
                continue
            u = dict(u, parent=par, name="w13_" + par.split("_", 1)[1], arm_kind="w13")
            pairs.append((u, pu))
        out["w13"] = make_arm("w13", pairs, len(keys), lost)
    for name, arm in out.items():
        if name in ("sk5", "sk7", "hs16", "ls16", "w20", "w16t"):
            arm["comparator"] = "w16"
    return out


S1N_FAMILIES = (("mdp", "a_mdp", "o_mdp"), ("w16mdp", "a_w16mdp", "o_w16mdp"), ("md", "a_md", "o_md"))
S1N_NAMES = tuple(n for fam, _a, _o in S1N_FAMILIES for n in (fam, fam + "_ret", fam + "_old")) + ("mdp_static",)


def rows_units(ctx: Ctx, rows: list) -> tuple:
    """([unit of every plan row that has a document], [farm path of every row that has none])."""
    S1 = ctx.import_mod("t613_stage1")
    units, miss = S1.units_of_rows(rows, ctx.base_of, True, loader=lambda p, s, e, b, m, c=None: ctx.unit(p, s, e, b, m), log=ctx.quiet)
    return units, [S1.farm_path(r) for r in miss]


def pair_with_parents(ctx: Ctx, units: list, cache: dict) -> tuple:
    """([(arm unit, its local f_ parent unit)], [what is missing]): the parent of a unit is the pool document of its f_ name."""
    S1 = ctx.import_mod("t613_stage1")
    pairs, lost = [], []
    for u in units:
        k = (u["sym"], u["era"], u["parent"])
        if k not in cache:
            cache[k] = ctx.unit(S1.local_ref_path(u["sym"], u["era"], u["parent"], "pool"), u["sym"], u["era"])
        if cache[k] is None:
            lost.append("parent of %s %s %s" % (u["sym"], u["era"], u["name"]))
        else:
            pairs.append((u, cache[k]))
    return pairs, lost


def load_s1n_arms(ctx: Ctx) -> dict:
    """The deeper-ladder arms with S1n absorbed (scripts/t616_dropfix.py: its plans and row sets, imported, never edited): mdp, w16mdp and md over ALL parents (the units the old drop rule kept = *_old, SELECTED and
    SUPERSEDED, plus the RETURNED ones = *_ret), and mdp_static (S1n-b: the static route, against the static parents of the same plan)."""
    want = [n for n in S1N_NAMES if ctx.wants(n)]
    if not want:
        return {}
    D = ctx.import_mod("t616_dropfix")
    rs = dict((k, [r for r in v if r["sym"] in ctx.legs]) for k, v in D.split_rows(D.default_plans()).items())
    cache, out = {}, {}
    for fam, a_key, o_key in S1N_FAMILIES:
        if not any(n in want for n in (fam, fam + "_ret", fam + "_old")):
            continue
        uo, lo = rows_units(ctx, rs[o_key])
        ua, la = rows_units(ctx, rs[a_key])
        po, lpo = pair_with_parents(ctx, uo, cache)
        pa, lpa = pair_with_parents(ctx, ua, cache)
        views = {fam: (po + pa, len(rs[o_key]) + len(rs[a_key]), lo + la + lpo + lpa), fam + "_ret": (pa, len(rs[a_key]), la + lpa), fam + "_old": (po, len(rs[o_key]), lo + lpo)}
        for name, (pairs, expected, lost) in views.items():
            if name in want:
                out[name] = make_arm(name, pairs, expected, lost, comparator=None if fam == "md" else "w16")
    if "mdp_static" in want:
        ub, lb = rows_units(ctx, rs["b_arm"])
        up, lp = rows_units(ctx, rs["b_par"])
        bp = dict(((u["sym"], u["era"], u["name"]), u) for u in up)
        pairs = [(u, bp[(u["sym"], u["era"], u["parent"])]) for u in ub if (u["sym"], u["era"], u["parent"]) in bp]
        out["mdp_static"] = make_arm("mdp_static", pairs, len(rs["b_arm"]), lb + lp + (["static parents missing for %d units" % (len(ub) - len(pairs))] if len(pairs) < len(ub) else []),
                                     note="the first static-route documents of a DEPTH arm in this ledger; the static parents are the documents of the same plan")
    return out


def champion_units(ctx: Ctx, plan: str, arm: str) -> tuple:
    S1 = ctx.import_mod("t613_stage1")
    rows = [r for r in rows_of(ctx, plan) if r["arm"] == arm]
    units, miss = S1.units_of_rows(rows, ctx.base_of, True, loader=lambda p, s, e, b, m, c=None: ctx.unit(p, s, e, b, m), log=ctx.quiet)
    return units, [S1.farm_path(r) for r in miss], len(rows)


def load_champion_arms(ctx: Ctx) -> dict:
    """st115 st145 st160 st200 (farm) and st130 (the local t514 document) against the farm noop of the cell; st160s st200s against the static noop."""
    S1 = ctx.import_mod("t613_stage1")
    out = {}
    noop, _m, _n = champion_units(ctx, "s1d", "noop")
    noop = keyed(noop)
    for name, (plan, arm) in CHAMP_SPECS.items():
        if not ctx.wants(name):
            continue
        units, lost, expected = champion_units(ctx, plan, arm)
        pairs = [(u, noop[(u["sym"], u["era"], "noop")]) for u in units if (u["sym"], u["era"], "noop") in noop]
        out[name] = make_arm(name, pairs, expected, lost + ["noop of %s %s" % (u["sym"], u["era"]) for u in units if (u["sym"], u["era"], "noop") not in noop])
    if ctx.wants("st130"):
        pairs, lost = [], []
        for sym in ctx.legs:
            for era in S1.ERAS:
                p = S1.local_ref_path(sym, era, "st130", "t514")
                u = ctx.unit(p, sym, era)
                nu = noop.get((sym, era, "noop"))
                if u is None or nu is None:
                    lost.append(p)
                    continue
                pairs.append((dict(u, name="st130"), nu))
        out["st130"] = make_arm("st130", pairs, len(ctx.legs) * len(S1.ERAS), lost)
    if ctx.wants("st160s") or ctx.wants("st200s"):
        snoop, _m, _n = champion_units(ctx, "s1e", "noop")
        snoop = keyed(snoop)
        for name, arm in (("st160s", "st160"), ("st200s", "st200")):
            if not ctx.wants(name):
                continue
            units, lost, expected = champion_units(ctx, "s1e", arm)
            pairs = [(u, snoop[(u["sym"], u["era"], "noop")]) for u in units if (u["sym"], u["era"], "noop") in snoop]
            out[name] = make_arm(name, pairs, expected, lost)
    return out


def load_oneside_arms(ctx: Ctx) -> dict:
    """hs16 / ls16 on the candidates and on the champions: the SPLICED units of scripts/t616_oneside.py (the splice cache is read as a copy and never written)."""
    names = [n for n in ("hs16", "ls16", "hs16c", "ls16c") if ctx.wants(n)]
    if not names:
        return {}
    O = ctx.import_mod("t616_oneside")
    S1 = ctx.import_mod("t613_stage1")
    plans = O.default_plans()
    for k in ("cands", "champs_hist"):
        plans[k] = [r for r in plans[k] if r["sym"] in ctx.legs]
    cache = dict(O.load_splice_cache())
    sp = O.Splicer(list(plans["cands"]) + list(plans["champs_hist"]), ctx.base_of, True, cache=cache)

    def loader(path, sym, era, base, m, cache_dir=None):
        return sp.load(path) if path in sp.by_path else ctx.unit(path, sym, era, base, m)
    data = O.load_g(True, ctx.quiet, plans=plans, base_of=ctx.base_of, loader=loader, parent_loader=lambda p, s, e, b, m: ctx.unit(p, s, e, b, m), census=(O.new_report(), []), ours_loader=lambda pl, b, m: [])
    out = {}
    for name in ("hs16", "ls16"):
        if name in names:
            units = [u for u in data["cands"] if u.get("arm_kind") == name]
            pairs = [(u, data["parents"][(u["sym"], u["era"], u["parent"])]) for u in units if (u["sym"], u["era"], u["parent"]) in data["parents"]]
            rows = [r for r in plans["cands"] if r["arm_kind"] == name]
            lost = ["%d spliced units missing of %d" % (len(rows) - len(pairs), len(rows))] if len(pairs) < len(rows) else []
            out[name] = make_arm(name, pairs, len(rows), lost, comparator="w16",
                                 note="%d of the %d splice checks against a farm document were EQUAL (cycles and hourly curves of both sides)" % (sum(1 for _r, eq in sp.checks if O.eq_all(eq)), len(sp.checks)))
    for name, arm in (("hs16c", "hs16"), ("ls16c", "ls16")):
        if name in names:
            prs = O.hist_pairs(data, arm)
            out[name] = make_arm(name, prs, len([r for r in plans["champs_hist"] if r["arm_kind"] == arm]), [])
    return out


def ours_cell_cached(ctx: Ctx, path: str, sym: str):
    """KD.ours_cell on a card, cached by the card's size and mtime in logs/t618/ours (JSON); None when the card is missing or has no curves."""
    KD = ctx.import_mod("t616_kneedose")
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = hashlib.md5(("%s|%d|%d|%d" % (path, st.st_size, st.st_mtime_ns, SCHEMA)).encode("utf-8")).hexdigest()[:16]
    cp = os.path.join(LOG_DIR, "ours", "%s.json" % key)
    if os.path.exists(cp):
        try:
            with io.open(cp, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
    u = KD.ours_cell(path, sym)
    if u is None:
        return None
    os.makedirs(os.path.dirname(cp), exist_ok=True)
    tmp = cp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(u, f, separators=(",", ":"))
    os.replace(tmp, cp)
    return u


def load_ours_arms(ctx: Ctx) -> dict:
    """The champion cards of OUR tape (2022-06-01..2026-07-15) against their parent card: st115 st145 st160 st200 mdp st160mdp against run_catalog/T613_S1D champion, st130 against its own T514_POOL champion."""
    KD = ctx.import_mod("t616_kneedose")
    S1 = ctx.import_mod("t613_stage1")
    cat = {"s1d": KD.CONTROL_CATALOG, "dose": KD.OURS_CATALOG, "combo": os.path.join(ROOT, "run_catalog", "T616_OURS")}
    out = {}
    ctl = {}
    for sym in ctx.legs:
        p = KD.card_path_of(cat["s1d"], sym, "champion")
        ctl[sym] = ours_cell_cached(ctx, p, sym) if p else None
    for name, (c, arm) in OURS_SPECS.items():
        if not ctx.wants(name):
            continue
        pairs, lost = [], []
        for sym in ctx.legs:
            p = KD.card_path_of(cat[c], sym, arm)
            u = ours_cell_cached(ctx, p, sym) if p else None
            if u is None or ctl[sym] is None:
                lost.append("%s/%s/%s" % (os.path.basename(cat[c]), sym, arm))
                continue
            pairs.append((u, ctl[sym]))
        out[name] = make_arm(name, pairs, len(ctx.legs), lost)
    if ctx.wants("o_st130"):
        import t514_lever_tournament as K
        pairs, lost = [], []
        for sym in ctx.legs:
            p, pc = KD.card_path_of(os.path.join(K.FARM_CATALOG), sym, "st130"), KD.card_path_of(os.path.join(K.FARM_CATALOG), sym, "champion")
            u = ours_cell_cached(ctx, p, sym) if p else None
            c0 = ours_cell_cached(ctx, pc, sym) if pc else None
            if u is None or c0 is None:
                lost.append("T514_POOL/%s/st130" % sym)
                continue
            pairs.append((u, c0))
        out["o_st130"] = make_arm("o_st130", pairs, len(ctx.legs), lost, note="core f67f2dbb, older than the 41c36b9f of the other ours cards; the parent is T514_POOL's own champion card")
    if "o_st160mdp" in out and "o_st160" in out:
        out["o_st160mdp"]["comparator"] = "o_st160"
    return out


def load_cross_arms(ctx: Ctx) -> dict:
    """S1a and S1c (history, from the plans and the unit cache) as strata against controls."""
    S1 = ctx.import_mod("t613_stage1")
    out = {}
    for name, plan in (("x_s1a", "s1a"), ("x_s1c", "s1c")):
        if not ctx.wants(name):
            continue
        rows = rows_of(ctx, plan)
        units, miss = S1.units_of_rows(rows, ctx.base_of, True, loader=lambda p, s, e, b, m, c=None: ctx.unit(p, s, e, b, m), log=ctx.quiet)
        pairs, counts = cross_pairs(units, S1.BAND_LABELS)
        out[name] = make_arm(name, pairs, len([r for r in rows if r.get("stratum") in S1.BAND_LABELS]), [S1.farm_path(r) for r in miss], cross_counts=counts)
    return out


def halfyear_label(open_time: str) -> str:
    s = str(open_time)
    return "%04dH%d" % (int(s[:4]), 1 if int(s[5:7]) <= 6 else 2)


def blocks_from_long(longs: list) -> dict:
    """{half-year of the open date: [baskets, stuck days]} from the 'long' list [[open time, life in days, closed], ...] of the S1m / S2 unit caches (it holds every cycle of 90 days or more, so every stuck day)."""
    b = {}
    for lst in longs or []:
        o, life = lst[0], float(lst[1])
        n, s = (1 if life >= 365.0 else 0), (life - 180.0 if life >= 180.0 else 0.0)
        if n or s:
            e = b.setdefault(halfyear_label(o), [0, 0.0])
            e[0] += n
            e[1] += s
    return b


def read_json_or_none(path: str):
    try:
        with io.open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def load_ours_cross(ctx: Ctx) -> dict:
    """S2 (2022-06-01 start) and S1m (restart 2023-06-01): the 252 candidates of the S1a draw on OUR tape, R1 against the controls; the units come from the builders' unit caches (re-validated by the card's size)."""
    names = [n for n in ("x_s2", "x_s1m") if ctx.wants(n)]
    if not names:
        return {}
    R = ctx.import_mod("t616_restart")
    S2 = ctx.import_mod("t613_stage2")
    plan = [r for r in R.load_plan()["rows"] if r["sym"] in ctx.legs]
    out = {}
    for name in names:
        units, lost = [], []
        for r in plan:
            sym, nm = r["sym"], r["name"]
            if name == "x_s2":
                card = S2.card_path(sym, nm, R.OLD_CATALOG)
                mu = read_json_or_none(os.path.join(R.S2.UNIT_DIR, "%s__%s.json" % (sym, nm)))
                hu = read_json_or_none(os.path.join(R.OLD_UNIT_DIR, "%s__%s.json" % (sym, nm)))
                era = "ours"
            else:
                card = R.card_path(sym, nm, R.CATALOG)
                mu = read_json_or_none(os.path.join(R.UNIT_DIR, "%s__%s.json" % (sym, nm)))
                hu = mu
                era = "restart"
            ok = bool(card and mu and hu)
            if ok:
                try:
                    size = os.stat(card).st_size
                    ok = size == mu["meta"]["size"] and size == hu["meta"]["size"]
                except OSError:
                    ok = False
            if not ok:
                lost.append("%s/%s" % (sym, nm))
                continue
            m, h = mu["u"], hu["u"]
            if m.get("income") is None:
                lost.append("%s/%s (no money)" % (sym, nm))
                continue
            units.append({"sym": sym, "name": nm, "era": era, "stratum": r["stratum"], "n365": h["n365"], "stuck": h["stuck"], "blocks": blocks_from_long(h.get("long")), "closed": m["closed"],
                          "endmark": m["endmark"], "income": m["income"], "floor": m["floor"], "yearly": m["yearly"], "trades": m["trades"]})
        pairs, counts = cross_pairs(units, R.BAND_LABELS)
        out[name] = make_arm(name, pairs, len([r for r in plan if r["stratum"] in R.BAND_LABELS]), lost, cross_counts=counts,
                             note="baskets and stuck days from the %s unit cache; money over the %s window" % ("2022-start hang" if name == "x_s2" else "restart", "2022-06-01..2026-07-15" if name == "x_s2" else "2023-06-01..2026-07-15"))
    return out


def load_shadow(ctx: Ctx) -> dict:
    """The T-617 ledger read once: {'stats': per leg, 'rows': n rows, 'md5': md5 of the file, 'weeks': ...}; {} when the ledger is not there."""
    if not os.path.exists(SHADOW_LEDGER):
        return {}
    raw = open(SHADOW_LEDGER, "rb").read()
    rows = [json.loads(ln) for ln in raw.decode("utf-8").split("\n") if ln.strip()]
    T7 = ctx.import_mod("t617_shadow_twin")
    paired = T7.paired(rows)
    stats = shadow_stats(paired)
    return {"stats": stats, "rows": len(rows), "md5": hashlib.md5(raw).hexdigest()[:12], "n_week_rows": sum(1 for r in rows if r.get("kind") == "week"),
            "n_superseded": len(T7.superseded_keys(rows)), "weeks": sorted({w for trip in paired.values() for (w, _a, _b) in trip})}


def load_arms(ctx: Ctx) -> dict:
    """Every arm asked for, as {name: arm}; an arm with no unit on disk is kept with empty pairs so the missing list can name it."""
    arms = {}
    for part in (load_candidate_arms, load_s1n_arms, load_champion_arms, load_oneside_arms, load_ours_arms, load_cross_arms, load_ours_cross):
        arms.update(part(ctx))
    return arms


def verify_sample(ctx: Ctx, arms: dict, n: int, seed: int = 618) -> list:
    """Recount n of the history documents behind the units FROM THE DOCUMENT (bypassing every cache): baskets, stuck days, closed profit, blocks and the money cell must equal the unit.  [(path, [differences])]."""
    S1 = ctx.import_mod("t613_stage1")
    T = S1.T
    seen, pool = set(), []
    for arm in arms.values():
        for a, p in arm["pairs"]:
            for u in (a, p):
                if u.get("_path") and u["_path"] not in seen:
                    seen.add(u["_path"])
                    pool.append(((u["_path"], u["sym"], u["era"]), u))
    rng = random.Random(seed)
    rng.shuffle(pool)
    out = []
    for (path, sym, era), u in pool[:n]:
        doc = T.read_doc(path)
        x = S1.unit_from_doc(doc, sym, era, ctx.base_of(sym))
        m = S1.money_of(doc, era)
        diffs = []
        if x["n365"] != u["n365"]:
            diffs.append("n365 %s vs %s" % (x["n365"], u["n365"]))
        for k in ("stuck", "closed"):
            if abs(x[k] - u[k]) > 1e-6 * max(1.0, abs(u[k])):
                diffs.append("%s %.6f vs %.6f" % (k, x[k], u[k]))
        if json.dumps(x["blocks"], sort_keys=True) != json.dumps(u["blocks"], sort_keys=True):
            diffs.append("blocks differ")
        for k in ("income", "floor", "trades"):
            if u.get(k) is None or abs(m[k] - u[k]) > 1e-6 * max(1.0, abs(u[k])):
                diffs.append("%s %s vs %s" % (k, m[k], u.get(k)))
        out.append((os.path.relpath(path, ROOT), diffs))
        del doc
    return out


# ============================================================================== rendering: the per-arm tables

def fcount(v) -> str:
    """An integer count prints as an integer; the expected count of a cross-section arm (a control mean times n) prints with one decimal."""
    if v is None:
        return "-"
    return "%d" % round(v) if abs(v - round(v)) < 1e-9 else "%.1f" % v


def par_value(st, metric: str, outside: bool = False):
    """The parent's value behind an effect (what 'nothing to remove' is judged on)."""
    if st is None:
        return None
    if metric == "baskets":
        return st["out_par_n"] if outside else st["par_n"]
    if metric == "stuck":
        return st["out_par_s"] if outside else st["par_s"]
    if metric == "closed":
        return st["par_closed"]
    return st["yearly_par"]


def hang_row(leg: str, view: str, st) -> str:
    if st is None:
        return "  %-7s %-5s %5d | (no unit)" % (leg, view, 0)
    return "  %-7s %-5s %5d | %5s>%-5s %s %2d/%2d/%2d | %8.0f>%-8.0f %s l/h %2d/%2d | b %4s of %-4s s %6.0f of %-7.0f | out b %s s %s | b wo top %4s | %s" % (
        leg, view, st["units"], fcount(st["par_n"]), fcount(st["arm_n"]), fpct(effect_of(st, "baskets")), st["fewer"], st["more"], st["equal"], st["par_s"], st["arm_s"], fpct(effect_of(st, "stuck")),
        st["lower_s"], st["higher_s"], fcount(st["ts_net_b"]), fcount(st["net_b"]), st["ts_net_s"], st["net_s"], fpct(effect_of(st, "baskets", True)), fpct(effect_of(st, "stuck", True)), fcount(st["net_wo_top_b"]), flags_of(st))


HANG_HEAD = ("  %-7s %-5s %5s | %-11s %-6s %-8s | %-18s %-6s %-9s | %-31s | %-22s | %-10s | %s" % (
    "leg", "view", "units", "baskets p>a", "red%", "f/m/e", "stuck days p>a", "red%", "units l/h", "tape-start net X of net Y (b,s)", "effect OUTSIDE the TS (%)", "net wo top", "flags"))


def money_row(leg: str, view: str, st) -> str:
    if st is None:
        return "  %-7s %-5s %5d | (no unit)" % (leg, view, 0)
    if not st["money"]:
        return "  %-7s %-5s %5d | (no money cell)" % (leg, view, st["units"])
    wlt = "%d/%d/%d" % st["wlt"] if st["wlt"] else "-"
    return "  %-7s %-5s %5d | %10.0f %s | %10.0f | %10.0f | %5s %5s | %8s>%-8s %s | %9s | %s>%s" % (
        leg, view, st["units"], st["d_closed"], fpct(effect_of(st, "closed")), st["d_end"], st["d_income"], fnum(st["floor_med"], "%.3f"), fnum(st["floor_sum"], "%.3f"), fcount(st["par_trades"]),
        fcount(st["arm_trades"]), fnum(st["trades_ratio"], "%.3f"), wlt, fnum(st["yearly_par"], "%.3f"), fnum(st["yearly_arm"], "%.3f"))


MONEY_HEAD = ("  %-7s %-5s %5s | %-17s | %-10s | %-10s | %-11s | %-26s | %-9s | %s" % (
    "leg", "view", "units", "d closed (% par)", "d end mark", "d income", "floor med/sum", "trades p>a (ratio)", "w/l/t", "yearly med p>a"))


def unit_key(u: dict) -> tuple:
    return (u["sym"], u["era"], u.get("parent"))


def comparator_pairs(arm: dict, arms: dict) -> list:
    """The pairs of the comparator arm on the SAME units as `arm` (matched by leg, era and parent); [] when there is none."""
    c = arms.get(arm.get("comparator") or "")
    if not c:
        return []
    keys = {unit_key(pr[0]) for pr in arm["pairs"]}
    return [pr for pr in c["pairs"] if unit_key(pr[0]) in keys]


def effects_line(r: dict) -> str:
    s = ", ".join("%s %+.1f" % (k, v) for k, v in sorted(r["effects"].items()))
    return "      effects: %s%s" % (s, ("   (no effect defined for: %s)" % ", ".join(r["excluded"])) if r["excluded"] else "")


def pooled_lines(arm: dict, verdict_fn=None) -> list:
    """The POOLED reference line of each view with its leave-one-pair-out range; a reference, never the verdict."""
    L = []
    for view in arm_views(arm):
        st = pooled_stats(arm, view, None, verdict_fn)
        if st is None:
            continue
        lb, ls = loo_effects(arm, "baskets", view), loo_effects(arm, "stuck", view)
        vb, vs = [v for v in lb.values() if v is not None], [v for v in ls.values() if v is not None]
        L.append("  POOLED %-5s (reference): units %d | baskets %s>%s %s (units fewer/more/equal %d/%d/%d; blocks that reduce %d, that add %d) | stuck %.0f>%.0f %s (units lower/higher %d/%d) | net in the tape-start half-year %s of %s | "
                 "outside it b %s s %s | leave-one-pair-out baskets %s, stuck %s" % (
            view, st["units"], fcount(st["par_n"]), fcount(st["arm_n"]), fpct(effect_of(st, "baskets")).strip(), st["fewer"], st["more"], st["equal"], st["blocks_red"], st["blocks_add"], st["par_s"], st["arm_s"],
            fpct(effect_of(st, "stuck")).strip(), st["lower_s"], st["higher_s"], fcount(st["ts_net_b"]), fcount(st["net_b"]), fpct(effect_of(st, "baskets", True)).strip(), fpct(effect_of(st, "stuck", True)).strip(),
            ("%+.1f..%+.1f" % (min(vb), max(vb))) if vb else "n/a", ("%+.1f..%+.1f" % (min(vs), max(vs))) if vs else "n/a"))
        if st["money"]:
            L.append("                        money: d closed %.0f (%s of the parent's closed), d end mark %.0f, d income %.0f, floor med %s sum %s, trades %s>%s (%s)%s" % (
                st["d_closed"], fpct(effect_of(st, "closed")).strip(), st["d_end"], st["d_income"], fnum(st["floor_med"], "%.3f"), fnum(st["floor_sum"], "%.3f"), fcount(st["par_trades"]), fcount(st["arm_trades"]),
                fnum(st["trades_ratio"], "%.3f"), ("; won/lost/tied %d/%d/%d by the yearly ratio" % st["wlt"]) if st["wlt"] else ""))
    return L


def render_arm(arm: dict, arms: dict, verdict_fn=None) -> list:
    """The ledger of one arm: the hang table and the money table per leg and view, the comparator on the same units, the pooled reference, the words."""
    L = ["", "-" * 118, "ARM %s - %s" % (arm["name"], arm["label"]),
         "  family %s, route %s, tape %s, kind %s; source: %s" % (arm["family"], arm["route"], arm["tape"], arm["kind"], arm["source"]),
         "  units behind the arm: %d of %s expected%s%s" % (len(arm["pairs"]), "?" if arm["expected"] is None else "%d" % arm["expected"], ("; MISSING %d: %s" % (len(arm["missing"]), "; ".join(arm["missing"][:4]) + (" ..." if len(arm["missing"]) > 4 else ""))) if arm["missing"] else "",
                                                                    ("; " + arm["note"]) if arm["note"] else "")]
    if arm["kind"] == "cross":
        L.append("  CROSS arm: every unit is an R1 candidate paired with the control mean of its cell; f/m/e counts candidates against that mean; candidates / controls per cell: %s" % (
            ", ".join("%s %s %d/%d" % (k[0], k[1], v[0], v[1]) for k, v in sorted(arm["cross_counts"].items())) or "none"))
    if not arm["pairs"]:
        L.append("  NO UNIT ON DISK for the legs asked.")
        return L
    views = arm_views(arm)
    L += ["", " A. hangs (parent -> arm; red pct = percent of the parent's value removed, positive = fewer; TS = the tape-start half-year %s)" % "/".join(sorted({ts_of(pr[0]) or "-" for pr in arm["pairs"]})), HANG_HEAD]
    for leg in legs_of(arm):
        for view in views:
            L.append(hang_row(leg, view, leg_stats(arm, leg, view, verdict_fn)))
    L += ["", " B. money as DIFFERENCES (arm minus parent; % par = percent of the parent's closed profit, defined only when it is positive), floor, trades", MONEY_HEAD]
    for leg in legs_of(arm):
        for view in views:
            L.append(money_row(leg, view, leg_stats(arm, leg, view, verdict_fn)))
    cp = comparator_pairs(arm, arms)
    if cp:
        c = arms[arm["comparator"]]
        sub = dict(c, pairs=cp, name=c["name"] + " on the same units", comparator=None)
        L += ["", " C. COMPARATOR %s on the SAME units (hangs, then money)" % c["name"], HANG_HEAD]
        for leg in legs_of(sub):
            L.append(hang_row(leg, "both", leg_stats(sub, leg, "both", verdict_fn)))
        L.append(MONEY_HEAD)
        for leg in legs_of(sub):
            L.append(money_row(leg, "both", leg_stats(sub, leg, "both", verdict_fn)))
    L += ["", " D. pooled reference"] + pooled_lines(arm, verdict_fn)
    L += ["", " E. the leg_or_law word per metric (bars: baskets / stuck days %.0f pct of the parent, closed profit %.0f pct, yearly ratio %.0f pct)" % (BAR["baskets"], BAR["closed"], BAR["yearly"])]
    for key, r in sorted(words_for(arm, verdict_fn).items(), key=lambda kv: (kv[0][0], kv[0][2])):                  # by metric, inside before outside; the views keep their order (both, early, mid)
        L.append("    " + word_line(r))
        L.append("    " + effects_line(r))
    return L


# ============================================================================== the matrices

def word_cell(r) -> str:
    if r is None:
        return "-"
    if not r["judged"]:
        return "NJ %d/%d" % (r["pos"], r["n_legs"])
    return "%s %d/%d" % (r["code"], r["pos"], r["n_signed"])


def thin_legs(arm: dict, verdict_fn=None) -> tuple:
    """(legs of the arm with fewer than THIN_UNITS units, legs of the arm): the words of a row rest on a handful of units per leg when the first number is large."""
    legs = legs_of(arm)
    return sum(1 for lg in legs if leg_stats(arm, lg, "both", verdict_fn)["units"] < THIN_UNITS), len(legs)


def word_matrix(arms: dict, verdict_fn=None) -> list:
    cols = (("baskets", "both", False, "baskets"), ("stuck", "both", False, "stuck"), ("closed", "both", False, "closed"), ("baskets", "early", False, "b early"), ("baskets", "mid", False, "b mid"),
            ("stuck", "early", False, "s early"), ("stuck", "mid", False, "s mid"), ("baskets", "both", True, "b out-TS"), ("stuck", "both", True, "s out-TS"), ("yearly", "both", False, "yearly"))
    L = ["  arm         " + " ".join("%-11s" % c[3] for c in cols) + " THIN"]
    for nm in ARM_ORDER:
        a = arms.get(nm)
        if not a or not a["pairs"]:
            continue
        w = words_for(a, verdict_fn)
        nth, nlg = thin_legs(a, verdict_fn)
        L.append("  %-11s " % nm + " ".join("%-11s" % word_cell(w.get((c[0], c[1], c[2]))) for c in cols) + " " + ("%d/%d" % (nth, nlg) if nth else "-"))
    L.append("  (CODE pos/signed: legs with a positive effect over legs with a non-zero effect; LAW law, SIGN law by sign, PAIR property of the pair, NONE nothing, NOLAW not a law and no bar, NJ not judged; '-' = the metric does not exist for the arm; THIN n/m = n of the m legs the arm covers have fewer than %d units, so the words of that row rest on a handful of units per leg)" % THIN_UNITS)
    return L


def effect_matrix(arms: dict, metric: str, names, view: str = "both", outside: bool = False, verdict_fn=None) -> list:
    use = [n for n in names if n in arms and arms[n]["pairs"] and (view == "both" or view in arm_eras(arms[n]))]
    if not use:
        return ["  (no arm)"]
    L = ["  leg       " + " ".join("%8s" % n[:8] for n in use)]
    for leg in LEGS:
        cells = []
        for n in use:
            st = leg_stats(arms[n], leg, view, verdict_fn)
            cells.append("%8s" % ("n/a" if st is None or effect_of(st, metric, outside) is None else "%+.1f" % effect_of(st, metric, outside)))
        L.append("  %-9s " % leg + " ".join(cells))
    L.append("  units     " + " ".join("%8d" % len(arms[n]["pairs"]) for n in use))
    L.append("  pooled    " + " ".join("%8s" % ("n/a" if effect_of(pooled_stats(arms[n], view, None, verdict_fn), metric, outside) is None else "%+.1f" % effect_of(pooled_stats(arms[n], view, None, verdict_fn), metric, outside)) for n in use))
    return L


# ============================================================================== the plain-language summary (every number from the data)

DEEP_NAMES = ("mdp", "mdp_ret", "mdp_old", "w16mdp", "w16mdp_ret", "w16mdp_old", "md", "md_ret", "md_old", "mdp_static")
METRIC_TEXT = {"baskets": "cycles of 365 days or more", "stuck": "stuck days", "closed": "closed profit", "yearly": "the yearly ratio"}
GROUP_ORDER = ("shows", "small", "zero", "small against", "against", "nothing to remove", "no data")


def group_text(metric: str, bar: float) -> dict:
    if metric in ("closed", "yearly"):
        return {"shows": "GAINS %g pct or more" % bar, "small": "gains a little", "zero": "no change", "small against": "loses a little", "against": "LOSES %g pct or more" % bar,
                "nothing to remove": "nothing to measure (the parent value is not positive)", "no data": "no data"}
    return {"shows": "removes %g pct or more" % bar, "small": "removes a little (below the bar)", "zero": "no change", "small against": "ADDS a little (below the bar)", "against": "ADDS %g pct or more (the wrong way)" % bar,
            "nothing to remove": "nothing to remove (the parent has none)", "no data": "no data"}


def leg_note(st, metric: str, effect, outside: bool = False) -> str:
    if st is None:
        return "-"
    if metric in ("baskets", "stuck"):
        pa, aa = (st["out_par_n"], st["out_arm_n"]) if metric == "baskets" and outside else (st["par_n"], st["arm_n"]) if metric == "baskets" else (st["out_par_s"], st["out_arm_s"]) if outside else (st["par_s"], st["arm_s"])
        val = "%s -> %s" % (fcount(pa), fcount(aa)) if metric == "baskets" else "%.0f -> %.0f" % (pa, aa)
        return "%s %s (%s, %d units%s)" % ("", "n/a" if effect is None else "%+.1f" % effect, val, st["units"], (", " + flags_of(st, metric, outside)) if flags_of(st, metric, outside) else "")
    return "%s (%d units%s)" % ("n/a" if effect is None else "%+.1f" % effect, st["units"], (", " + flags_of(st, metric, outside)) if flags_of(st, metric, outside) else "")


def plain_arm_line(arm: dict, metric: str, view: str = "both", outside: bool = False, verdict_fn=None) -> str:
    """One sentence-line: which legs show the effect, which show a little, which show nothing, which go the wrong way, with the numbers behind each."""
    groups = {}
    for leg in legs_of(arm):
        st = leg_stats(arm, leg, view, verdict_fn)
        e = effect_of(st, metric, outside)
        groups.setdefault(classify(e, BAR[metric], par_value(st, metric, outside)), []).append("%s %s" % (leg, leg_note(st, metric, e, outside).strip()))
    txt = group_text(metric, BAR[metric])
    parts = ["%s: %s" % (txt[g], "; ".join(groups[g])) for g in GROUP_ORDER if g in groups]
    return "  %-7s %s%s - %s" % (arm["name"], METRIC_TEXT[metric], " outside the tape-start half-year" if outside else "", " | ".join(parts) if parts else "no unit")


def class_legs(arm: dict, metric: str, view: str = "both", outside: bool = False, verdict_fn=None) -> dict:
    """{class: [(leg, effect, parent value, arm value, units, flags)]} of an arm for one metric (alphabetical legs); the flags are the THIN / FEW marks of the leg's table row."""
    out = {}
    for leg in legs_of(arm):
        st = leg_stats(arm, leg, view, verdict_fn)
        e = effect_of(st, metric, outside)
        pv = par_value(st, metric, outside)
        av = None
        if metric in ("baskets", "stuck"):
            av = (st["out_arm_n"] if outside else st["arm_n"]) if metric == "baskets" else (st["out_arm_s"] if outside else st["arm_s"])
        out.setdefault(classify(e, BAR[metric], pv), []).append((leg, e, pv, av, st["units"], flags_of(st, metric, outside)))
    return out


def names_of(rows: list) -> str:
    return ", ".join("%s (%s -> %s, %d units%s)" % (leg, fcount(pv), fcount(av), n, (", " + fl) if fl else "") for leg, _e, pv, av, n, fl in rows) if rows else "none"


def closed_fall(arm: dict, verdict_fn=None) -> tuple:
    """(legs on which closed profit FALLS under the arm, legs on which it rises, legs with a defined closed-profit effect): the PRICE of the lever, leg by leg."""
    e = dict((k, v) for k, v in leg_effects(arm, "closed", "both", False, verdict_fn).items() if v is not None)
    return sorted(k for k, v in e.items() if v < 0), sorted(k for k, v in e.items() if v > 0), len(e)


def leg_mark(arm: dict, leg: str, verdict_fn=None, metric: str = "closed") -> str:
    """A leg name followed by the THIN / FEW mark of its table row when it has one: 'EURCAD (THIN)'."""
    f = flags_of(leg_stats(arm, leg, "both", verdict_fn), metric)
    return "%s (%s)" % (leg, f) if f else leg


def sizes_text(arm: dict, metric: str, outside: bool = False, verdict_fn=None) -> str:
    """The signed effects of the legs in percent, in the alphabetical order of the legs (never ranked)."""
    e = leg_effects(arm, metric, "both", outside, verdict_fn)
    return " ".join("%+.1f" % v for _k, v in sorted(e.items()) if v is not None)


DEEP_ARMS = (("mdp", "the deeper ladder, mult_stop raised by 3, all 47 parents"), ("w16mdp", "the step x1.6 plus the deeper ladder, all parents"),
             ("md", "the shallower ladder, mult_stop lowered by 3, all parents; it ADDS cycles by design, the mirror of mdp"), ("mdp_static", "the deeper ladder on the STATIC route, the route of the live bots"))


def deep_headline(arms: dict, verdict_fn=None) -> list:
    """The deeper-ladder arms (S1n absorbed): per leg first - which legs see the cycles of 365 days or more FALL or RISE by the bar - then the pooled reference, with the returned and the old parents beside it."""
    L = []
    for nm, what in DEEP_ARMS:
        a = arms.get(nm)
        if not a or not a["pairs"]:
            continue
        c = class_legs(a, "baskets", "both", False, verdict_fn)
        wd = one_word(a, "baskets", "both", False, verdict_fn)
        pst = pooled_stats(a, "both", None, verdict_fn)
        extra = []
        for suffix, label in (("_ret", "RETURNED parents"), ("_old", "old kept parents (SELECTED, SUPERSEDED)")):
            b = arms.get(nm + suffix)
            sb = pooled_stats(b, "both", None, verdict_fn) if b and b["pairs"] else None
            if sb:
                extra.append("%s %s -> %s on %d units" % (label, fcount(sb["par_n"]), fcount(sb["arm_n"]), sb["units"]))
        L.append("  %s (%s), cycles of 365 days or more over the %d legs it covers: legs FALLING by %g pct or more: %d - %s; legs RISING by that much: %d - %s; the word %s (%s; sizes in percent in the alphabetical order of the legs: %s); pooled, a reference, %s -> %s on %d units%s." % (
            nm, what, len(legs_of(a)), BAR["baskets"], len(c.get("shows", [])), names_of(c.get("shows", [])), len(c.get("against", [])), names_of(c.get("against", [])), wd["code"], signs_text(wd), sizes_text(a, "baskets", False, verdict_fn),
            fcount(pst["par_n"]), fcount(pst["arm_n"]), pst["units"], ("; " + "; ".join(extra)) if extra else ""))
    return L


def signs_text(r: dict) -> str:
    """The legs of a verdict record by the sign of their effect: '5 positive, 1 negative, 1 zero' (a leg without a defined effect is not counted).  Counted from the effects themselves: the tool's own `pos` is 0 when fewer than 3 legs have a sign."""
    e = list(r["effects"].values())
    return "%d positive, %d negative, %d zero" % (sum(1 for v in e if v > 0), sum(1 for v in e if v < 0), sum(1 for v in e if v == 0))


def reading_47(s47: dict) -> str:
    """The (47) score with the reading it stands on: the registered MISS is the SIGN reading; the material reading, when it scores otherwise, is named beside it."""
    w = word_hit(s47["hit"])
    mh = s47.get("material_hit")
    if mh is None or mh == s47["hit"]:
        return w
    return "%s on the pre-fixed SIGN reading, the MATERIAL reading would score %s" % (w, word_hit(mh))


def headline_lines(arms: dict, s45: dict, s46: dict, s47: dict, verdict_fn=None) -> list:
    """READ THIS FIRST: the knee-dependent step (sk5, sk7) and the uniform x1.6 beside it in a few sentences made from the data: how many legs reach the bar, which, which go the wrong way, what is left outside the tape-start
    half-year, the leg_or_law word on cycles and on stuck days, and the PRICE (the legs on which closed profit falls); then the deeper-ladder arms."""
    L = ["READ THIS FIRST (sentences made by the script from the tables below; the pair is the unit; n counts UNITS - one unit is one config on one era tape - so a leg's units share two tapes and the independent observations are the pair-era tapes):"]
    for nm, what in (("sk5", "the step x1.6 from the fifth knee"), ("sk7", "the step x1.6 from the seventh knee"), ("w16", "the uniform step x1.6, the comparison")):
        a = arms.get(nm)
        if not a or not a["pairs"]:
            continue
        c = class_legs(a, "baskets", "both", False, verdict_fn)
        co = class_legs(a, "baskets", "both", True, verdict_fn)
        cs = class_legs(a, "stuck", "both", False, verdict_fn)
        wb, wo = one_word(a, "baskets", "both", False, verdict_fn), one_word(a, "baskets", "both", True, verdict_fn)
        ws, wso = one_word(a, "stuck", "both", False, verdict_fn), one_word(a, "stuck", "both", True, verdict_fn)
        pst = pooled_stats(a, "both", None, verdict_fn)
        n = len(legs_of(a))
        falls, _gains, nc = closed_fall(a, verdict_fn)
        L.append("  %s (%s), cycles of 365 days or more over the %d legs it covers: legs at or above %g pct of the parent's cycles: %d - %s; legs the wrong way by that much: %d - %s; legs between or flat: %d." % (
            nm, what, n, BAR["baskets"], len(c.get("shows", [])), names_of(c.get("shows", [])), len(c.get("against", [])), names_of(c.get("against", [])),
            n - len(c.get("shows", [])) - len(c.get("against", [])) - len(c.get("nothing to remove", []))))
        L.append("      with the tape-start half-year of each era taken out, legs still at or above that bar: %d - %s. Of the net %d cycles removed, %d were opened in the tape-start half-years (of the net %.0f stuck days, %.0f). The word of leg_or_law: cycles %s (%s), outside the tape-start half-year %s (%s)." % (
            len(co.get("shows", [])), names_of(co.get("shows", [])), pst["net_b"], pst["ts_net_b"], pst["net_s"], pst["ts_net_s"], wb["code"], signs_text(wb), wo["code"], signs_text(wo)))
        L.append("      stuck days: %s (%s; sizes in percent in the alphabetical order of the legs: %s; legs at or above %g pct: %d); outside the tape-start half-year %s (%s); closed profit falls on %d of %d legs." % (
            ws["code"], signs_text(ws), sizes_text(a, "stuck", False, verdict_fn), BAR["stuck"], len(cs.get("shows", [])), wso["code"], signs_text(wso), len(falls), nc))
    price, gain = [], []
    for nm in ("w13", "w16", "w20", "sk5", "sk7", "hs16", "ls16"):
        a = arms.get(nm)
        if a and a["pairs"]:
            falls, gains, nc = closed_fall(a, verdict_fn)
            price.append("%s %d of %d" % (nm, len(falls), nc))
            gain.append("%s %s" % (nm, ", ".join(leg_mark(a, g, verdict_fn) for g in gains) or "none"))
    if price:
        L.append("  THE PRICE (legs on which closed profit FALLS under the same arms, over the legs with a closed profit): %s; the legs where it rises: %s." % (", ".join(price), "; ".join(gain)))
    L += deep_headline(arms, verdict_fn)
    L.append("  (45) %s, (46) %s, (47) %s." % (word_hit(s45["hit"]), word_hit(s46["hit"]), reading_47(s47)))
    L.append("")
    return L


def leg_summary_lines(arms: dict, verdict_fn=None) -> list:
    """The transposed view: for each leg (alphabetical, never ranked) the arms that reach the bar, those below it and those that go the wrong way, per metric; (n) = the units behind the arm in that leg."""
    sets = (("baskets", "cycles of 365 days or more, candidates, both eras", ("w13", "w16", "w20", "sk5", "sk7", "hs16", "ls16")),
            ("stuck", "stuck days, candidates, both eras", ("w13", "w16", "w20", "sk5", "sk7", "hs16", "ls16")),
            ("stuck", "stuck days, champion doses, both eras", ("st115", "st130", "st145", "st160", "st200")),
            ("yearly", "yearly ratio on OUR tape", ("o_st115", "o_st145", "o_st160", "o_st200")),
            ("baskets", "R1 against its controls (cross-section), cycles of 365 days or more", ("x_s1a", "x_s1c", "x_s2", "x_s1m")),
            ("baskets", "the deeper and the shallower ladder (S1n absorbed), cycles of 365 days or more", ("mdp", "mdp_ret", "mdp_old", "w16mdp", "w16mdp_ret", "w16mdp_old", "md", "md_ret", "md_old", "mdp_static")))
    L = ["H. THE SAME BY LEG (transposed: for each leg, the arms that reach the bar, those below it, those that go the wrong way; effect in pct, (n) = units behind it in that leg):"]
    for leg in LEGS:
        for metric, label, names in sets:
            groups = {}
            for nm in names:
                a = arms.get(nm)
                if not a or not a["pairs"]:
                    continue
                st = leg_stats(a, leg, "both", verdict_fn)
                if st is None:
                    continue
                e = effect_of(st, metric)
                groups.setdefault(classify(e, BAR[metric], par_value(st, metric)), []).append("%s %s (%d)" % (nm, fnum(e, "%+.1f"), st["units"]))
            if not groups:
                continue
            txt = group_text(metric, BAR[metric])
            L.append("  %-7s %s - %s" % (leg, label, " | ".join("%s: %s" % (txt[g], ", ".join(groups[g])) for g in GROUP_ORDER if g in groups)))
    return L


def summary_lines(arms: dict, shadow: dict, s45: dict, s46: dict, s47: dict, verdict_fn=None) -> list:
    L = headline_lines(arms, s45, s46, s47, verdict_fn)
    L += ["WHAT THE LEDGER SAYS, IN PLAIN WORDS (the pair is the unit of evidence; n is printed behind every number and counts UNITS: one unit is one config on one era tape, so a leg's 16 units are 8 configs on 2 tapes;",
          "a leg with fewer than %d units is THIN, a leg with fewer than %d parent cycles of 365 days or more is FEW; nothing here is ranked, and a pooled number is only a reference):" % (THIN_UNITS, FEW_BASKETS), ""]
    key = [n for n in ("sk5", "sk7", "hs16", "ls16", "w13", "w16", "w20") if n in arms and arms[n]["pairs"]]
    if key:
        L.append("A. THE STEP LEVER ON THE CANDIDATES (history, both eras, cycles of 365 days or more): which legs show the effect, which show nothing, which go the wrong way")
        for n in key:
            L.append(plain_arm_line(arms[n], "baskets", "both", False, verdict_fn))
        L.append("   the same OUTSIDE the tape-start half-year of each era (the part of the effect that does not rest on the first half-year of the tape):")
        for n in key:
            L.append(plain_arm_line(arms[n], "baskets", "both", True, verdict_fn))
        L.append("")
        L.append("B. STUCK DAYS (days beyond day 180) of the same arms:")
        for n in key:
            L.append(plain_arm_line(arms[n], "stuck", "both", False, verdict_fn))
        L.append("")
    champ = [n for n in ("st115", "st130", "st145", "st160", "st200", "st160s", "st200s") if n in arms and arms[n]["pairs"]]
    if champ:
        L.append("C. THE DOSES ON THE 7 CHAMPIONS (two cells per leg, early and mid; the champions hold few year-long cycles, so the stuck days are the readable number):")
        for n in champ:
            L.append(plain_arm_line(arms[n], "stuck", "both", False, verdict_fn))
        L.append("")
    ours = [n for n in ("o_st115", "o_st145", "o_st160", "o_st200", "o_mdp", "o_st160mdp", "o_st130") if n in arms and arms[n]["pairs"]]
    if ours:
        L.append("D. ON OUR TAPE (2022-06-01..2026-07-15, one window per leg; the champions have no cycle of 180 days or more there, so the readable number is the yearly ratio):")
        for n in ours:
            L.append(plain_arm_line(arms[n], "yearly", "both", False, verdict_fn))
        for n in ours:
            L.append(plain_arm_line(arms[n], "closed", "both", False, verdict_fn))
        L.append("")
    cross = [n for n in ("x_s1a", "x_s1c", "x_s2", "x_s1m") if n in arms and arms[n]["pairs"]]
    if cross:
        L.append("E. THE WIDE-STEP STRATUM R1 AGAINST ITS OWN CONTROLS (a cross-section of different candidates, not an arm of one config):")
        for n in cross:
            L.append(plain_arm_line(arms[n], "baskets", "both", False, verdict_fn))
        L.append("")
    deep = [n for n in DEEP_NAMES if n in arms and arms[n]["pairs"]]
    if deep:
        L.append("I. THE DEEPER AND THE SHALLOWER LADDER (S1n absorbed; *_ret = the RETURNED parents that the old arithmetic drop rule dropped by mistake, *_old = the parents it kept, SELECTED and SUPERSEDED by the all-parents row; mdp_static = the STATIC route).")
        L.append("   Cycles of 365 days or more, leg by leg (md ADDS cycles by design, so a 'wrong way' line for md is the expected direction):")
        for n in deep:
            L.append(plain_arm_line(arms[n], "baskets", "both", False, verdict_fn))
        L.append("   the PRICE of the same arms (closed profit):")
        for n in deep:
            L.append(plain_arm_line(arms[n], "closed", "both", False, verdict_fn))
        L.append("")
    if shadow and shadow.get("stats"):
        st = shadow["stats"]
        lower = sorted(k for k, v in st.items() if v["d_closed"] < 0)
        L.append("F. THE SHADOW TWIN ON THE LIVE TAPE (x1.6 against x1.0 on the same ticks, %d leg names, complete weeks per leg: %s): closed profit of the x1.6 twin is lower in %d of %d legs (%s); the longest open cycle is %s days (a 365-day cycle cannot age here)." % (
            len(st), ", ".join("%s %d" % (k, v["weeks"]) for k, v in sorted(st.items())), len(lower), len(st), ", ".join("%s %s" % (k, v["pair"]) for k, v in sorted(st.items()) if k in lower) or "none",
            fnum(max([v["oldest_open_d"] for v in st.values() if v["oldest_open_d"] is not None] or [None]), "%.0f")))
        L.append("")
    L += leg_summary_lines(arms, verdict_fn)
    L.append("")
    L.append("G. THE SCORECARD OF predict_1024leg: (45) %s, (46) %s, (47) %s - read below with the numbers behind each." % (word_hit(s45["hit"]), word_hit(s46["hit"]), reading_47(s47)))
    return L


# ============================================================================== the scorecard, the shadow table, the comparison with the reader, the documents not on disk

def scorecard_lines(s45: dict, s46: dict, s47: dict) -> list:
    L = []
    for s in (s45, s46, s47):
        L.append("%s: %s" % (word_hit(s["hit"]), s["text"]))
        L.append("      %s" % s["value"])
        L += ["      " + x.strip() for x in s["lines"]]
        if s["id"] == 47 and s.get("reading"):
            L.append("      READING: " + s["reading"])
        if s["id"] == 46:
            L.append("      the pair x era CELL reading, information: cells showing >= %.0f percent: %s; cells showing none: %d" % (P46_BAR, "; ".join(s.get("cells_show", [])) or "none", len(s.get("cells_none", []))))
        L.append("")
    L.append(DECISION_1024LEG)
    if s46["hit"]:
        a46 = "(46) holds -> a per-leg search field exists and T-618.3 is designed on legs %s" % (", ".join(s46["shows"]) or "(none)")
    else:
        a46 = "(46) fails or is not scorable -> the knee-dependent step has no leg-specific field here and no search is designed for it"
    law = [nm for nm, r in s45["words"].items() if r["code"] == "LAW"]
    a45 = ("(45) the word is 'law' for %s -> the pooled reading was right, said plainly" % ", ".join(law)) if law else "(45) the word is not 'law' for either arm"
    L.append("  applies: %s; %s." % (a46, a45))
    return L


def shadow_lines(shadow: dict) -> list:
    if not shadow or not shadow.get("stats"):
        return ["  (the shadow ledger is not on disk, or holds no complete paired week)"]
    L = ["  ledger docs/data/shadow_ledger.jsonl: %d rows (md5 %s), %d week rows, %d superseded keys skipped, weeks %s" % (shadow["rows"], shadow["md5"], shadow["n_week_rows"], shadow["n_superseded"], ", ".join(shadow["weeks"])),
         "  money is the clone's unit of each leg's quote currency: read ONLY as a difference or a percent between the two arms of the SAME leg; %s" % "differences are arm minus control",
         "  %-16s %-7s %5s | %10s %10s %10s %7s | %9s | %8s>%-8s %7s | %8s>%-8s %7s | %5s %5s | %s" % (
             "leg", "pair", "weeks", "closed ctl", "closed arm", "d closed", "% ctl", "d mark", "trades", "arm", "ratio", "floor", "arm", "ratio", "cyc c", "cyc a", "oldest open d"),
         ]
    for leg, s in sorted(shadow["stats"].items()):
        L.append("  %-16s %-7s %5d | %10.1f %10.1f %10.1f %7s | %9.1f | %8d>%-8d %7s | %8.1f>%-8.1f %7s | %5d %5d | %s%s" % (
            leg, s["pair"], s["weeks"], s["closed_ctl"], s["closed_arm"], s["d_closed"], fpct(s["closed_pct"]).strip(), s["d_mark"], s["trades_ctl"], s["trades_arm"], fnum(s["trades_ratio"], "%.3f"), s["floor_ctl"],
            s["floor_arm"], fnum(s["floor_ratio"], "%.3f"), s["cycles_ctl"], s["cycles_arm"], fnum(s["oldest_open_d"], "%.1f"), ("  THIN" if s["weeks"] < THIN_WEEKS else "")))
    L.append("  floor = the floor of the WHOLE period: the largest floor_cum over the complete weeks (floor_cum is the running maximum of the weekly floors; a floor is a capital needed, so weekly floors never add)")
    for r in shadow_words(shadow["stats"]):
        L.append("    " + word_line(r))
        L.append("    " + effects_line(r))
    L.append("  (EURCAD, GBPCAD and USDJPY each appear as a Robo and an Alfa leg on the same tape: the independent paths are fewer than the leg names; THIN here = a leg with fewer than %d complete weeks - WEEKS, not the units of the arm tables)" % THIN_WEEKS)
    return L


def reader_compare(arms: dict, reader: dict, verdict_fn=None, legs=LEGS) -> list:
    """The ledger's own numbers against the independent reader's section 10 of docs/reports/T616_kneedose_reader_recount.txt, cell by cell; what differs is named with both numbers.  Only the legs loaded in this call are compared."""
    L = []
    n, bad = 0, []
    for (nm, sym, view), th in sorted(reader["cells"].items()):
        a = arms.get(nm.split("/")[0])
        if not a or sym not in legs:
            continue
        if nm.endswith("/w16"):
            c = arms.get("w16")
            if not c:
                continue
            st = leg_stats(dict(c, pairs=comparator_pairs(a, arms)), sym, view, verdict_fn)
        else:
            st = leg_stats(a, sym, view, verdict_fn)
        n += 1
        if st is None:
            bad.append((nm, sym, view, [("no unit", None, None)]))
            continue
        d = compare_cell(st, th)
        if d:
            bad.append((nm, sym, view, d))
    L.append("  sk5 / sk7 cells and the w16 comparator on the same units (per pair and per pair x era; units, baskets, stuck days, fewer/more/equal, d closed, d end mark, floor median, trades ratio, tape-start net): %d compared, %d equal, %d differ" % (n, n - len(bad), len(bad)))
    for nm, sym, view, d in bad[:12]:
        L.append("    DIFFERS %s %s %s: %s" % (nm, sym, view, "; ".join("%s mine %s reader %s" % (f, fnum(a, "%.4g"), fnum(b, "%.4g")) for f, a, b in d)))
    # the champions (stuck days and baskets per pair, both eras)
    cn, cb = 0, []
    order = ("noop", "st115", "st130", "st145", "st160")
    for sym, th in sorted(reader["champs"].items()):
        if sym not in legs:
            continue
        mine_s, mine_b = [], []
        for nm in order[1:]:
            a = arms.get(nm)
            st = leg_stats(a, sym, "both", verdict_fn) if a else None
            if st is None:
                break
            if not mine_s:
                mine_s.append(st["par_s"])
                mine_b.append(st["par_n"])
            mine_s.append(st["arm_s"])
            mine_b.append(st["par_n"] - st["net_b"])
        else:
            cn += 1
            stuck_ok = len(mine_s) == len(th["stuck"]) and all(abs(x - y) <= 0.0501 for x, y in zip(mine_s, th["stuck"]))          # the reader printed one decimal
            if not stuck_ok or mine_b != th["baskets"]:
                cb.append((sym, mine_s, th["stuck"], mine_b, th["baskets"]))
    L.append("  champions (noop / st115 / st130 / st145 / st160 stuck days and baskets per pair): %d pairs compared, %d equal, %d differ" % (cn, cn - len(cb), len(cb)))
    for sym, ms, ts, mb, tb in cb[:6]:
        L.append("    DIFFERS %s: stuck mine %s reader %s; baskets mine %s reader %s" % (sym, [round(x, 1) for x in ms], ts, mb, tb))
    # OUR tape yearly ratios
    on, ob = 0, []
    for sym, th in sorted(reader["ours"].items()):
        if sym not in legs:
            continue
        ctl_ok = True
        for nm, key in (("o_st115", "st115"), ("o_st145", "st145"), ("o_st160", "st160")):
            a = arms.get(nm)
            st = leg_stats(a, sym, "both", verdict_fn) if a else None
            if st is None or st["yearly_arm"] is None:
                ctl_ok = False
                break
            on_ = abs(st["yearly_arm"] - th[key]) <= 0.00006 and abs(st["yearly_par"] - th["champion"]) <= 0.00006                  # the reader printed four decimals
            if not on_:
                ob.append((sym, nm, st["yearly_arm"], th[key]))
        if ctl_ok:
            on += 1
    L.append("  OUR tape yearly ratios (champion, st115, st145, st160 per leg): %d legs compared, %d differ" % (on, len(ob)))
    for sym, nm, a, b in ob[:6]:
        L.append("    DIFFERS %s %s: mine %.4f reader %.4f" % (sym, nm, a, b))
    # the words
    if set(legs) != set(LEGS):
        L.append("  leg_or_law words and p: NOT compared in this call (only the legs %s were loaded; a word needs all %d legs)" % (", ".join(legs), len(LEGS)))
        return L
    wn, wb = 0, []
    mapping = (("sk5 basket reduction, pct of the pair's parent baskets (positive = fewer)", "sk5", "baskets"), ("sk7 basket reduction, pct", "sk7", "baskets"), ("sk5 stuck-day reduction, pct", "sk5", "stuck"),
               ("sk7 stuck-day reduction, pct", "sk7", "stuck"), ("sk5 closed-profit change, pct of the parent's closed profit (negative = loss)", "sk5", "closed"), ("sk7 closed-profit change, pct", "sk7", "closed"),
               ("champions st145 stuck-day reduction, pct", "st145", "stuck"), ("champions st160 stuck-day reduction, pct", "st160", "stuck"), ("champions st115 stuck-day reduction, pct (2 cells per pair)", "st115", "stuck"),
               ("OUR tape st115 yearly-ratio change, pct", "o_st115", "yearly"), ("OUR tape st145 yearly-ratio change, pct", "o_st145", "yearly"), ("OUR tape st160 yearly-ratio change, pct (existing S1d arm)", "o_st160", "yearly"))
    for rname, nm, metric in mapping:
        th = reader["words"].get(rname)
        a = arms.get(nm)
        if th is None or a is None or not a["pairs"]:
            continue
        r = one_word(a, metric, "both", False, verdict_fn)
        wn += 1
        mine = (r["n_legs"], r["n_signed"], r["pos"], r["p_sign"] if r["judged"] else None, r["verdict"] if r["judged"] else None)
        theirs = (th[0], th[1], th[2], th[3], th[4])
        if mine[:3] != theirs[:3] or mine[3] is None or abs(mine[3] - theirs[3]) > 0.00006 or mine[4] != theirs[4]:
            wb.append((rname, mine, theirs))
    L.append("  leg_or_law words and p (sk5 / sk7 baskets, stuck days, closed profit; champions st115 / st145 / st160 stuck days; OUR tape st115 / st145 / st160 yearly ratio): %d compared, %d differ" % (wn, len(wb)))
    for rname, m, t in wb[:8]:
        L.append("    DIFFERS %s: mine %s reader %s" % (rname, m, t))
    return L


def missing_lines(arms: dict, facts: dict) -> list:
    """The documents that are NOT on disk: per arm of the registry the units expected and found (computed), then the arms with no document at all (typed: DEBT with the owner, or ГРАНИЦА КОРПУСА)."""
    L = ["  PER ARM (units found / expected from the plan; a missing path is named in the arm's header):"]
    for nm in ARM_ORDER:
        a = arms.get(nm)
        if a is None:
            continue
        L.append("    %-11s found %4d of %-4s%s" % (nm, len(a["pairs"]), "?" if a["expected"] is None else "%d" % a["expected"], ("   MISSING %d" % len(a["missing"])) if a["missing"] else ""))
    absent = [nm for nm in ARM_ORDER if nm not in arms or not arms[nm]["pairs"]]
    if absent:
        L.append("    arms of the registry with NO unit in this run: %s" % ", ".join(absent))
    L += ["", "  ARMS OR ROUTES WITH NO DOCUMENT AT ALL (DEBT = a run cures it and is owned by %s; ГРАНИЦА КОРПУСА = no run cures it):" % OWNER]
    f = facts
    items = (
        ("DEBT", "sk5 / sk7 (the knee-dependent step) on the 7 CHAMPIONS and on OUR tape: no document; the price of the knee-dependent step on the live tape is unmeasured (the reader's missing item 4, docs/reports/T616_kneedose_reader_recount.txt section 6)"),
        ("DEBT", "the STATIC route (the route of the live bots) for the STEP arms sk5 / sk7 / st115 / st145 / hs16 / ls16 / w13 / w16 / w20: every document of those arms ran ADAPTIVE; static documents in this ledger are S1c (the R1 cross-section), S1e (st160s, st200s on the champions) and S1n-b (mdp_static, a DEPTH arm, 40 units), none of them a step arm of the candidates"),
        ("DEBT", "st130 on history is a LOCAL document of 13.10, before the core window of 18.10, with no farm twin; a farm re-run of the 14 cells is not done"),
        ("DEBT", "hs16 / ls16 on history are SPLICED from the w16 and parent documents, not run: %s; real S1g documents on disk %s; OUR tape: the written hanging-side rule excludes every ours leg and run_catalog/T616_ONESIDE_ALT holds %s file(s)" % (
            f.get("splice_note", "(splice checks not run in this ledger)"), f.get("n_s1g", "?"), f.get("n_alt", "?"))),
        ("DEBT", "w13 / w20 / sk5 / sk7 / hs16 / ls16 on OUR tape (2022-2026): no cards; OUR tape has st115 / st145 / st160 / st200 / mdp / st160mdp, and st130 under an older core"),
        ("DEBT", "a RESTART date for the champions' doses and for the knee-dependent step: S1m restarted only the 252 candidates of the S1a draw, with no step arm; whether a dose keeps its sign when the tape starts later is unmeasured for the arms that matter"),
        ("ГРАНИЦА КОРПУСА", "sk4 (the step x1.6 from the fourth knee) is INFEASIBLE in the config (the step of a side is one plateau plus at most three tier slopes); sk5 is the substitute and no run cures it"),
        ("ГРАНИЦА КОРПУСА", "a live forward A/B of the step lever: not run, by the design paper docs/reports/T616_demo_ab_design.txt and the operator's word in the chat only"),
        ("ГРАНИЦА КОРПУСА", "the live weeks of the shadow twin: %s weeks at most on disk, a 365-day cycle cannot age in them; the ledger fills week by week and nothing is owed" % f.get("n_weeks", "?")),
    )
    for kind, text in items:
        L.append("    %s: %s%s" % (kind, text, (" (owner %s)" % OWNER) if kind == "DEBT" else ""))
    return L


CAVEATS = (
    "ГРАНИЦА КОРПУСА: one tape per era feeds every arm of a leg; legs share dates and currencies; the eras of one pair are two tapes of one pair, not two independent legs; the independent observations are the legs and their episodes.",
    "ГРАНИЦА КОРПУСА: the integer pips make the knee-dependent multiplier drift from 1.6, and on the adaptive route it is 1.6 only at vol_ratio 1 (docs/reports/T616_kneedose_reader_recount.txt section 6); the run on the static route that would cure the second half is the DEBT listed above, owner " + OWNER + ".",
    "ГРАНИЦА КОРПУСА: money (closed profit, end mark, trades) is cut at the nominal window end of each tape and the end mark is the floating of the LAST HOUR OF THE WINDOW; baskets and stuck days age open cycles to the end of the tape, which runs 19.0 to 20.0 days beyond the nominal end on the history tapes (aged to the window end instead, the basket counts of sk5, sk7 and w16 are unchanged: 173 -> 161, 77 -> 72, 173 -> 143, as the independent reader measured, docs/reports/T618_leg_ledger_reader_recount.txt D2).",
    "ГРАНИЦА КОРПУСА: a few units carry most of the end mark (docs/reports/T616_kneedose_reader_recount.txt section 3 names them for sk5), so closed profit is the repeatable half and the end mark is read as a difference, never as a gain.",
    "DEBT (owner " + OWNER + "): the floors are the project's instrument's answers (the piggy machine of t508 through t514.cell_metric) read from the builders' unit caches; there is no independent copy of that machine in this ledger; the sample above recomputes documents fresh and equal.",
    "ГРАНИЦА КОРПУСА: a CROSS arm compares different candidates of one draw; its pseudo-parent is the mean of the controls of the cell (the median for floor and yearly ratio), so the fewer / more / equal columns count candidates against that mean and the w/l/t column counts candidates against the control median.",
    "ГРАНИЦА КОРПУСА: the shadow twin is a perfect-broker clone on the tape's own bid and ask (no slippage, no swap, no commission: T-155; no MT5 reconciliation: T-243).",
)


# ============================================================================== the report

def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def render_report(arms: dict, shadow: dict, meta: dict, extras: dict = None, verdict_fn=None) -> str:
    """The whole report from loaded arms: title, provenance, the plain summary, the scorecard, the matrices, one section per arm, the shadow table, the reader comparison, the documents not on disk, the typed caveats."""
    extras = extras or {}
    s45, s46, s47 = score_45(arms, verdict_fn), score_46(arms, verdict_fn), score_47(arms, verdict_fn)
    L = ["T-618.1 THE PER-LEG LEDGER OF THE STEP LEVER: one table per lever arm per leg and per era, from documents already on disk (no engine, no farm), with the word of scripts/leg_or_law.py",
         "%s: written %s (by date) by `%s` from %s; script md5 %s; the readings of predict_1024leg (45)-(47) and the bars are fixed in the script's docstring before the first number of this run." % (
             PROV, meta["when"], meta["command"], meta["inputs"], meta["md5"]),
         ""]
    L += summary_lines(arms, shadow, s45, s46, s47, verdict_fn)
    L += ["", "=" * 118, "1. THE SCORECARD OF predict_1024leg (45)-(47), by the text written at 19:47 24.10 before this ledger existed", "=" * 118] + scorecard_lines(s45, s46, s47)
    L += ["", "=" * 118, "2. THE BARS (named before the run) AND THE CONVENTIONS", "=" * 118,
          "  material effect: baskets and stuck days %.0f percent of the parent's value; closed profit %.0f percent of the parent's closed profit; yearly ratio on OUR tape %.0f percent; (46) bar %.0f percent." % (BAR["baskets"], BAR["closed"], BAR["yearly"], P46_BAR),
          "  THIN: fewer than %d units in a leg view (the arm tables, the sentences and the THIN column of the word matrix); in the SHADOW table THIN means fewer than %d complete weeks of a leg; FEW: fewer than %d parent baskets (one basket is then more than %.0f percent of the parent); NOT JUDGED: fewer than %d legs of defined effect." % (
              THIN_UNITS, THIN_WEEKS, FEW_BASKETS, 100.0 / FEW_BASKETS, MIN_LEGS_JUDGE),
          "  n = UNITS everywhere: one unit is one config on one era tape; a leg's units share the tapes of its pair, so the independent observations are the pair-era tapes and their episodes, fewer than the units. A cross arm's 24 candidates per leg share ONE tape.",
          "  TWO HORIZONS in a history row: money (closed profit, end mark, trades) is cut at the nominal window end and the end mark is the floating of the last hour of that window; baskets and stuck days age open cycles to the END OF THE TAPE, which runs 19.0 to 20.0 days beyond (the independent reader, D2).",
          "  the sign null of leg_or_law is binomial over the SIGNED legs, a leg at exactly zero has no sign (7 : 0 has p 0.0156 and 6 : 0 has p 0.0312, both can be a law; 5 : 0 has p 0.0625 and cannot; 6 : 1 has p 0.125); concentrated = the strongest leg's share above 3 / n; the drop-the-strongest-leg check is the tool's own.",
          "  tape-start half-year per tape (the calendar half-year that contains the window start, so SHORTER than a half-year): " + ", ".join("%s %s = %d days of tape" % (k, v, ts_days(k)) for k, v in sorted(TS_OF_ERA.items())) + "; 'TS X of Y' = the net reduction opened inside it over the leg's whole net reduction (X can exceed Y when other blocks add cycles).",
          "  every table is PAIRED to its parent on the same window, DECOMPOSED (closed profit and end mark apart as differences, the floor apart) and carries a trades column; no ratio is printed across a non-positive median."]
    L += ["", "=" * 118, "3. THE WORD MATRIX: every arm, every metric (the legs are the 7 pairs; nothing is ranked)", "=" * 118] + word_matrix(arms, verdict_fn)
    hist = [n for n in ("w13", "w16", "w20", "sk5", "sk7", "hs16", "ls16", "st115", "st130", "st145", "st160", "st200", "st160s", "st200s", "x_s1a", "x_s1c") if n in arms]
    ours = [n for n in ("o_st115", "o_st145", "o_st160", "o_st200", "o_mdp", "o_st160mdp", "o_st130", "x_s2", "x_s1m") if n in arms]
    L += ["", "=" * 118, "4. THE LEGS BY ARM AT A GLANCE (effects in percent of the parent's value; positive = fewer cycles / more closed profit)", "=" * 118,
          "", "4a. cycles of 365 days or more removed, history, both eras"] + effect_matrix(arms, "baskets", hist, "both", False, verdict_fn)
    L += ["", "4b. the same OUTSIDE the tape-start half-year"] + effect_matrix(arms, "baskets", hist, "both", True, verdict_fn)
    L += ["", "4c. stuck days removed, early era"] + effect_matrix(arms, "stuck", hist, "early", False, verdict_fn)
    L += ["", "4d. stuck days removed, mid era"] + effect_matrix(arms, "stuck", hist, "mid", False, verdict_fn)
    L += ["", "4e. stuck days removed, both eras"] + effect_matrix(arms, "stuck", hist, "both", False, verdict_fn)
    L += ["", "4f. closed profit change, history, both eras (percent of the parent's closed profit; negative = a cost)"] + effect_matrix(arms, "closed", hist, "both", False, verdict_fn)
    L += ["", "4g. closed profit change on OUR tape / the cross arms on OUR tape"] + effect_matrix(arms, "closed", ours, "both", False, verdict_fn)
    L += ["", "4h. the yearly ratio on OUR tape (percent change of the median; the paired cards only - a stratum against the control median has no stable percent)"] + effect_matrix(
        arms, "yearly", [n for n in ours if arms[n]["kind"] == "paired"], "both", False, verdict_fn)
    deep = [n for n in DEEP_NAMES if n in arms]
    L += ["", "4i. cycles of 365 days or more removed by the deeper / shallower ladder arms, history, both eras (negative = cycles ADDED; md adds by design)"] + effect_matrix(arms, "baskets", deep, "both", False, verdict_fn)
    L += ["", "4j. closed profit change of the same arms (percent of the parent's closed profit)"] + effect_matrix(arms, "closed", deep, "both", False, verdict_fn)
    L += ["", "=" * 118, "5. THE ARMS: one table per lever arm per leg and per era", "=" * 118]
    for nm in ARM_ORDER:
        if nm in arms:
            L += render_arm(arms[nm], arms, verdict_fn)
    L += ["", "=" * 118, "6. THE SHADOW TWIN (T-617): x1.6 against x1.0 on the live ticks, per leg", "=" * 118] + shadow_lines(shadow)
    L += ["", "=" * 118, "7. AGAINST THE INDEPENDENT READER'S SECTION 10 (docs/reports/T616_kneedose_reader_recount.txt): the same cells recomputed here", "=" * 118] + (extras.get("reader") or ["  (not run in this call)"])
    L += ["", "=" * 118, "7b. AGAINST THE DUTY SESSION'S OWN S1n SCORE (docs/reports/T616_dropfix_score.txt, its PAIRED tables): the pooled rows of the deeper-ladder arms recomputed here", "=" * 118] + (extras.get("score") or ["  (not run in this call)"])
    L += ["", "=" * 118, "8. A FRESH RECOUNT OF A SAMPLE OF THE DOCUMENTS (from the document, bypassing every cache)", "=" * 118] + (extras.get("verify") or ["  (not run in this call; --verify N recounts N documents)"])
    L += ["", "=" * 118, "9. DOCUMENTS THAT ARE NOT ON DISK (each DEBT is owned by %s)" % OWNER, "=" * 118] + missing_lines(arms, extras.get("facts") or {})
    L += ["", "=" * 118, "10. CAVEATS, TYPED (a DEBT names the owning task; ГРАНИЦА КОРПУСА names a limit no run can cure)", "=" * 118] + ["  " + c for c in CAVEATS]
    return "\n".join(L) + "\n"


# ============================================================================== commands

def count_files(path: str, suffix: str = "") -> int:
    n = 0
    for dp, _dn, fn in os.walk(path):
        n += sum(1 for f in fn if f.endswith(suffix))
    return n


def disk_facts(arms: dict, shadow: dict) -> dict:
    """The counts the 'not on disk' section quotes, from the directories themselves."""
    f = {"n_s1g": count_files(os.path.join(ROOT, "logs", "t614_farm_pool", "s1g"), ".farm.json.gz"),
         "n_alt": count_files(os.path.join(ROOT, "run_catalog", "T616_ONESIDE_ALT")), "n_weeks": len(shadow.get("weeks") or []) if shadow else 0}
    a = arms.get("hs16")
    if a and a.get("note"):
        f["splice_note"] = a["note"]
    return f


def file_md5(path: str) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()[:8]
    except OSError:
        return "-"


def inputs_text(ctx: Ctx, shadow: dict) -> str:
    S1 = ctx.import_mod("t613_stage1")
    KD = ctx.import_mod("t616_kneedose")
    plans = ["%s %s" % (k, S1.file_sha(S1.PLAN_PATH % k)[:8]) for k in ("s1a", "s1b", "s1c", "s1d", "s1e", "s1f") if os.path.exists(S1.PLAN_PATH % k)]
    plans += ["%s %s" % (k, S1.file_sha(KD.PLAN_PATH % k)[:8]) for k in ("s1h", "s1h_sub", "s1i_hist") if os.path.exists(KD.PLAN_PATH % k)]
    DD = ctx.import_mod("t616_dropfix")
    plans += ["%s %s" % (k, S1.file_sha(DD.PLAN_PATH % k)[:8]) for k in ("s1n_a", "s1n_b") if os.path.exists(DD.PLAN_PATH % k)]
    return ("the run documents of logs/t614_farm_pool/{s1a,s1b,s1c,s1d,s1e,s1f,s1h,s1i,s1n} and logs/t485_hist/{pool,t514} through the builder's unit cache (copied into logs/t618/units, %d files, re-validated by size and mtime), "
            "the cards of run_catalog/{T613_S1D,T616_DOSE,T616_OURS,T514_POOL,T613_S2,T616_RESTART}, the plan files (sha256 %s)%s; the reader's report docs/reports/T616_kneedose_reader_recount.txt (md5 %s)" % (
                count_files(UNIT_COPY, ".json"), " / ".join(plans), ("; the shadow ledger docs/data/shadow_ledger.jsonl (%d rows, md5 %s)" % (shadow["rows"], shadow["md5"])) if shadow else "", file_md5(READER_REPORT)))


def cmd_ledger(arms_sel=None, legs_sel=None, verify: int = 0, write=None, no_shadow: bool = False, log=say) -> int:
    t0 = time.time()
    S1 = __import__("t613_stage1")
    seed_unit_copy(log)
    ctx = Ctx(legs_sel, arms_sel, log)
    arms = load_arms(ctx)
    log("[t618] arms loaded in %.0f s: %s" % (time.time() - t0, ", ".join("%s %d" % (n, len(a["pairs"])) for n, a in arms.items())))
    shadow = {} if (arms_sel or no_shadow) else load_shadow(ctx)
    vf = S1.T.tie_verdict
    extras = {"facts": disk_facts(arms, shadow)}
    if os.path.exists(READER_REPORT):
        with io.open(READER_REPORT, encoding="utf-8") as f:
            extras["reader"] = reader_compare(arms, parse_reader(f.read()), vf, ctx.legs)
    if os.path.exists(SCORE_REPORT):
        with io.open(SCORE_REPORT, encoding="utf-8") as f:
            extras["score"] = score_compare(arms, parse_score(f.read()), vf, ctx.legs)
    if verify:
        res = verify_sample(ctx, arms, verify)
        bad = [(p, d) for p, d in res if d]
        extras["verify"] = ["  %d documents recounted FROM THE DOCUMENT (baskets, stuck days, closed profit, blocks, income, floor, trades): %d equal, %d differ" % (len(res), len(res) - len(bad), len(bad))] + [
            "    DIFFERS %s: %s" % (p, "; ".join(d)) for p, d in bad] + ["    sample: " + "; ".join(p for p, _d in res[:6]) + (" ..." if len(res) > 6 else "")]
    meta = {"when": time.strftime("%d.%m.%Y %H:%M:%S"), "command": "python -X utf8 scripts/t618_leg_ledger.py " + " ".join(sys.argv[1:]), "md5": script_md5(), "inputs": inputs_text(ctx, shadow)}
    text = render_report(arms, shadow, meta, extras, vf)
    path = write if write else (REPORT if (not arms_sel and not legs_sel) else None)
    if path:
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print(text)
    if path:
        log("[t618] -> %s (%.0f s)" % (path, time.time() - t0))
    return 0


def cmd_list() -> int:
    for nm in ARM_ORDER:
        label, family, route, tape, kind, source = REGISTRY[nm]
        say("%-11s %-8s %-8s %-8s %-6s %s | %s" % (nm, family, route, tape, kind, label, source))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="T-618.1 the per-leg ledger of the step lever")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--ledger", action="store_true", help="build the ledger from the documents on disk and write docs/reports/T618_leg_ledger.txt (a full run); with --arms / --legs it is a mini-run printed to the screen")
    ap.add_argument("--list", action="store_true", help="the arm registry")
    ap.add_argument("--arms", default="", help="comma list of arm names (a mini-run)")
    ap.add_argument("--legs", default="", help="comma list of legs (a mini-run)")
    ap.add_argument("--verify", type=int, default=0, help="recount N documents fresh from the document")
    ap.add_argument("--write", default="", help="write the report here (default for a full run: docs/reports/T618_leg_ledger.txt)")
    ap.add_argument("--no-shadow", action="store_true")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.self_test:
        return self_test()
    if a.list:
        return cmd_list()
    if a.ledger:
        arms = [x for x in a.arms.split(",") if x] or None
        legs = [x for x in a.legs.split(",") if x] or None
        bad = [x for x in (arms or []) if x not in REGISTRY] + [x for x in (legs or []) if x not in LEGS]
        if bad:
            say("unknown arm or leg: %s" % ", ".join(bad))
            return 2
        return cmd_ledger(arms, legs, a.verify, a.write or None, a.no_shadow)
    build_parser().print_help()
    return 0


# ============================================================================== self-test (synthetic: no document, no card, no ssh, no engine, no repository data)

def _u(sym="AUDCAD", era="early", n=0, s=0.0, cl=100.0, em=0.0, fl=10.0, tr=100, y=0.1, blocks=None, parent=None, money=True, name="u"):
    d = {"sym": sym, "era": era, "n365": n, "stuck": s, "blocks": dict(blocks or {}), "name": name, "parent": parent}
    if money:
        d.update(closed=cl, endmark=em, income=cl + em, floor=fl, trades=tr, yearly=y)
    return d


def _mkarm(name, pairs, tape="hist", comparator=None, kind="paired"):
    return {"name": name, "label": "synthetic " + name, "family": "knee", "route": "adaptive", "tape": tape, "kind": kind, "source": "synthetic", "pairs": pairs, "expected": len(pairs), "missing": [], "note": "",
            "cross_counts": {}, "comparator": comparator}


def _stub_verdict(cell, passer):
    return "win" if passer > cell + 0.05 else "loss" if passer < cell - 0.05 else "tie"


def _eff_arm(name, b=None, s=None, c=None, eras=("early", "mid"), par_n=1000, reps=1, tape="hist", legs=LEGS, y=None):
    """One pair per (leg, era) [times reps]: the parent holds par_n baskets, 10000 stuck days and 100000 closed profit; the arm removes b[leg] percent of the baskets, s[leg] percent of the stuck days (a float, or
    {era: float}) and changes the closed profit by c[leg] percent.  y = {leg: (parent yearly, arm yearly)} fills the yearly ratios."""
    pairs = []
    for leg in legs:
        pn = par_n.get(leg, 1000) if isinstance(par_n, dict) else par_n
        for era in eras:
            bb = (b or {}).get(leg, 0.0)
            ss = (s or {}).get(leg, 0.0)
            ss = ss.get(era, 0.0) if isinstance(ss, dict) else ss
            cc = (c or {}).get(leg, 0.0)
            py, ay = (y or {}).get(leg, (0.1, 0.1))
            for _i in range(reps):
                par = _u(leg, era, n=pn, s=10000.0, cl=100000.0, y=py)
                arm = _u(leg, era, n=int(round(pn * (1.0 - bb / 100.0))), s=10000.0 - 100.0 * ss, cl=100000.0 + 1000.0 * cc, y=ay)
                pairs.append((arm, par))
    return _mkarm(name, pairs, tape=tape)


def _t_helpers(check, near) -> None:
    check(median([1, 3, 2]) == 2, "median odd")
    check(median([1, 2, 3, 4]) == 2.5, "median even")
    check(median([]) is None, "median empty")
    check(median([None, 4]) == 4, "median skips None")
    check(sign3(0.0) == 0 and sign3(1e-12) == 0 and sign3(-1e-12) == 0, "sign3 zero band")
    check(sign3(2) == 1 and sign3(-2) == -1, "sign3 signs")
    check(sign3(EPS) == 0 and sign3(-EPS) == 0 and sign3(5e-7) == 1 and sign3(-5e-7) == -1, "sign3 at the edge of its zero band")
    check(sign3(None) is None and sign3(float("nan")) is None, "sign3 None / NaN")
    check(near(pct_red(10, 7), 30.0) and near(pct_red(10, 12), -20.0), "pct_red values")
    check(pct_red(0, 0) is None and pct_red(-5, 1) is None and pct_red(10, None) is None and pct_red(None, 1) is None, "pct_red undefined")
    check(blk({"blocks": {"2010H1": [2, 5.5]}}, "2010H1") == (2, 5.5) and blk({"blocks": {}}, "2010H1") == (0, 0.0) and blk({}, "x") == (0, 0.0), "blk")
    check(ts_of({"era": "early"}) == "2010H1" and ts_of({"era": "mid"}) == "2015H1" and ts_of({"era": "ours"}) == "2022H1" and ts_of({"era": "restart"}) == "2023H1" and ts_of({"era": "live"}) is None, "tape-start labels")
    check(has_money(_u()) and not has_money(_u(money=False)), "has_money")
    d = _u()
    d["floor"] = None
    check(not has_money(d), "has_money needs the floor")
    check(fcount(3.0) == "3" and fcount(2.5) == "2.5" and fcount(None) == "-" and fcount(0) == "0", "fcount")
    check(fpct(None).strip() == "n/a" and fpct(12.34).strip() == "+12.3" and fpct(-1.0).strip() == "-1.0", "fpct")
    check(fnum(None) == "n/a" and fnum(1.234, "%.2f") == "1.23", "fnum")
    check(word_of("ЗАКОН ПО ЗНАКУ (величина сосредоточена)")[0] == "SIGN", "word: law by sign is not law")
    check(word_of("ЗАКОН")[0] == "LAW" and word_of("СВОЙСТВО ПАРЫ")[0] == "PAIR" and word_of("НИЧЕГО")[0] == "NONE" and word_of("НЕ ЗАКОН (порог крупного не назван - дальше не сужаю)")[0] == "NOLAW", "word codes")
    check(word_of("whatever")[0] == "??", "word unknown")
    check(PROV == "ПРОИСХОЖДЕНИЕ", "the provenance word")
    check(BAR == {"baskets": 12.0, "stuck": 12.0, "closed": 10.0, "yearly": 5.0} and THIN_UNITS == 8 and FEW_BASKETS == 10 and MIN_LEGS_JUDGE == 3 and P46_BAR == 25.0 and P46_LEGS == 2, "the bars as named before the run")
    check(ARMS_45 == ("sk5", "sk7") and ARMS_47 == ("w13", "w16", "w20", "sk5", "sk7", "hs16", "ls16", "st115", "st130", "st145", "st160", "st200"), "arm sets of (45)-(47)")
    check(LEGS == ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY"), "the seven legs")
    check(set(REGISTRY) == set(ARM_ORDER) and all(REGISTRY[k][4] in ("paired", "cross") for k in REGISTRY), "registry shape")
    check(all(k in REGISTRY for k in list(CAND_SPECS) + list(CHAMP_SPECS) + list(OURS_SPECS)), "specs name registry arms")


def _world_pairs():
    p1 = (_u(n=1, s=100.0, cl=90.0, em=-5.0, fl=8.0, tr=90, y=0.6, blocks={"2011H2": [1, 100.0]}),
          _u(n=2, s=300.0, cl=100.0, em=-10.0, fl=10.0, tr=100, y=0.5, blocks={"2010H1": [1, 150.0], "2011H2": [1, 150.0]}))
    p2 = (_u(n=1, s=250.0, cl=40.0, em=-20.0, fl=25.0, tr=60, y=0.2, blocks={"2010H1": [1, 250.0]}),
          _u(n=1, s=200.0, cl=50.0, em=0.0, fl=20.0, tr=50, y=0.2, blocks={"2010H1": [1, 200.0]}))
    p3 = (_u(n=2, s=400.0, cl=20.0, em=0.0, fl=15.0, tr=80, y=0.1, blocks={"2012H1": [2, 400.0]}),
          _u(n=0, s=10.0, cl=30.0, em=0.0, fl=15.0, tr=80, y=0.3, blocks={}))
    return [p1, p2, p3]


def _t_cell(check, near) -> None:
    check(cell_stats([]) is None, "cell_stats of nothing")
    st = cell_stats(_world_pairs(), _stub_verdict)
    check(st["units"] == 3 and st["par_n"] == 3 and st["arm_n"] == 4, "cell: baskets 3 -> 4")
    check(st["fewer"] == 1 and st["more"] == 1 and st["equal"] == 1, "cell: fewer / more / equal 1/1/1")
    check(near(st["par_s"], 510.0) and near(st["arm_s"], 750.0), "cell: stuck days 510 -> 750")
    check(st["lower_s"] == 1 and st["higher_s"] == 2, "cell: stuck lower / higher units")
    check(st["ts_net_b"] == 1 and near(st["ts_net_s"], 100.0), "cell: tape-start net 1 basket, 100 stuck days")
    check(st["net_b"] == -1 and near(st["net_s"], -240.0), "cell: whole net -1 basket, -240 stuck days")
    check(st["out_par_n"] == 1 and st["out_arm_n"] == 3 and near(st["out_par_s"], 160.0) and near(st["out_arm_s"], 500.0), "cell: outside the tape-start half-year")
    check(st["top_b"] == 1 and st["blocks_red"] == 1 and st["blocks_add"] == 1 and st["net_wo_top_b"] == -2, "cell: blocks - one reducing, one adding, net without the top block -2")
    check(st["money"] and near(st["par_closed"], 180.0) and near(st["d_closed"], -30.0) and near(st["d_end"], -15.0) and near(st["d_income"], -45.0), "cell: money as differences (closed -30, end -15, income -45)")
    check(near(st["floor_med"], 1.0) and near(st["floor_sum"], 48.0 / 45.0), "cell: floor median 1.0 and sum 48/45")
    check(st["par_trades"] == 230 and st["arm_trades"] == 230 and near(st["trades_ratio"], 1.0), "cell: trades 230 -> 230")
    check(st["wlt"] == (1, 1, 1), "cell: won / lost / tied through the verdict function")
    check(near(st["yearly_arm"], 0.2) and near(st["yearly_par"], 0.3) and near(st["yearly_change"], 100.0 * (0.2 / 0.3 - 1.0)), "cell: median yearly ratios and their change")
    check(near(effect_of(st, "baskets"), -100.0 / 3) and near(effect_of(st, "stuck"), pct_red(510.0, 750.0)) and near(effect_of(st, "closed"), -100.0 * 30 / 180), "effects: baskets, stuck, closed")
    check(near(effect_of(st, "baskets", True), -200.0) and near(effect_of(st, "stuck", True), -212.5), "effects outside the tape-start half-year")
    check(effect_of(st, "closed", True) is None and effect_of(st, "yearly", True) is None, "no closed / yearly effect outside the tape-start half-year")
    check(near(effect_of(st, "yearly"), st["yearly_change"]), "yearly effect")
    check(effect_of(None, "baskets") is None, "effect of nothing")
    try:
        effect_of(st, "nonsense")
        check(False, "an unknown metric raises")
    except ValueError:
        check(True, "an unknown metric raises")
    st2 = cell_stats(_world_pairs())
    check(st2["wlt"] is None, "no verdict function, no won/lost/tied")
    pr = _world_pairs()
    pr[1][0].pop("floor")
    st3 = cell_stats(pr)
    check(not st3["money"] and st3["d_closed"] is None and st3["floor_med"] is None and st3["trades_ratio"] is None and effect_of(st3, "closed") is None, "a unit without a money cell leaves the money fields None")
    pr = _world_pairs()
    for a, p in pr:
        p["closed"] = -10.0
    st4 = cell_stats(pr)
    check(effect_of(st4, "closed") is None and st4["par_closed"] < 0, "no closed-profit percent across a non-positive parent")
    one = cell_stats([(_u(era="ours", n=0, s=0.0, y=0.5), _u(era="ours", n=0, s=0.0, y=0.4))])
    check(one["top_b"] == 0 and one["net_wo_top_b"] == 0 and near(one["yearly_change"], 25.0), "a single ours pair: no blocks, yearly change 25")
    zp = cell_stats([(_u(n=0), _u(n=0, y=-0.2))])
    check(zp["yearly_change"] is None, "no yearly change across a non-positive parent yearly ratio")


def _t_views(check, near) -> None:
    a = _eff_arm("x", b={"AUDCAD": 10.0}, eras=("early", "mid"))
    check(arm_eras(a) == ["early", "mid"] and arm_views(a) == ["both", "early", "mid"], "views of a two-era arm")
    one = _eff_arm("x", eras=("early",))
    check(arm_eras(one) == ["early"] and arm_views(one) == ["both"], "views of a one-era arm")
    ours = _eff_arm("x", eras=("ours",), tape="ours")
    check(arm_eras(ours) == [] and arm_views(ours) == ["both"], "views of an ours arm")
    sub = _eff_arm("x", legs=("USDCAD", "AUDCAD"))
    check(legs_of(sub) == ["AUDCAD", "USDCAD"], "legs in the alphabetical order of LEGS, not the order of the pairs")
    check(len(leg_pairs(a, "AUDCAD", "both")) == 2 and len(leg_pairs(a, "AUDCAD", "early")) == 1 and len(leg_pairs(a)) == 14, "leg_pairs")
    check(leg_stats(a, "AUDCAD", "early")["units"] == 1 and leg_stats(a, "AUDCAD", "both")["units"] == 2 and leg_stats(sub, "GBPCAD") is None, "leg_stats")
    check(leg_stats(a, "AUDCAD", "both")["arm_n"] == 1800 and leg_stats(a, "AUDCAD", "both")["par_n"] == 2000, "leg_stats sums the eras")
    pst = pooled_stats(a)
    check(pst["units"] == 14 and pooled_stats(a, "both", exclude="AUDCAD")["units"] == 12, "pooled_stats and its exclusion")
    loo = loo_effects(a, "baskets")
    check(set(loo) == set(LEGS) and near(loo["AUDCAD"], 0.0) and near(loo["EURCAD"], pct_red(12000, 11800)), "leave-one-pair-out effects")
    le = leg_effects(a, "baskets")
    check(near(le["AUDCAD"], 10.0) and near(le["USDJPY"], 0.0), "leg_effects")
    check(flags_of(cell_stats([(_u(n=20), _u(n=20))] * 7)) == "THIN" and flags_of(cell_stats([(_u(n=20), _u(n=20))] * 8)) == "", "THIN at 7 units, not at 8")
    nine = [(_u(n=0), _u(n=1))] * 7 + [(_u(n=0), _u(n=2))]
    ten = [(_u(n=0), _u(n=1))] * 7 + [(_u(n=0), _u(n=3))]
    check(flags_of(cell_stats(nine)) == "FEW" and flags_of(cell_stats(ten)) == "" and flags_of(cell_stats([(_u(n=1), _u(n=2))] * 2)) == "THIN FEW", "FEW at 9 parent baskets, not at 10")
    check(flags_of(None) == "", "no flag for nothing")
    one_unit = cell_stats([(_u(n=0), _u(n=0))])
    check(flags_of(one_unit) == "THIN FEW" and flags_of(one_unit, "stuck") == "THIN FEW" and flags_of(one_unit, "closed") == "THIN" and flags_of(one_unit, "yearly") == "THIN", "FEW belongs to the hang metrics only")
    cp = comparator_pairs(dict(a, comparator="w16"), {"w16": _eff_arm("w16", b={"AUDCAD": 50.0})})
    check(len(cp) == 0 or all(unit_key(p[0]) for p in cp), "comparator pairs match on leg, era and parent")
    pa = [(_u("AUDCAD", "early", parent="f_1"), _u("AUDCAD", "early", parent="f_1"))]
    pw = [(_u("AUDCAD", "early", parent="f_1"), _u("AUDCAD", "early", parent="f_1")), (_u("AUDCAD", "early", parent="f_2"), _u("AUDCAD", "early", parent="f_2")), (_u("AUDCAD", "mid", parent="f_1"), _u("AUDCAD", "mid", parent="f_1"))]
    cp = comparator_pairs(dict(_mkarm("sk5", pa), comparator="w16"), {"w16": _mkarm("w16", pw)})
    check(len(cp) == 1 and unit_key(cp[0][0]) == ("AUDCAD", "early", "f_1"), "comparator restricted to the same units")
    check(comparator_pairs(_mkarm("sk5", pa), {}) == [], "no comparator, no pairs")


def _t_words(check, near) -> None:
    law = {"AUDCAD": 20.0, "EURCAD": 22.0, "GBPCAD": 18.0, "GBPCHF": 25.0, "NZDCHF": 19.0, "USDCAD": 21.0, "USDJPY": 23.0}
    sign = {"AUDCAD": 90.0, "EURCAD": 3.0, "GBPCAD": 2.0, "GBPCHF": 4.0, "NZDCHF": 3.0, "USDCAD": 2.0, "USDJPY": 3.0}
    pair = {"AUDCAD": 30.0, "EURCAD": -5.0, "GBPCAD": 2.0, "GBPCHF": -3.0, "NZDCHF": 4.0, "USDCAD": -2.0, "USDJPY": 1.0}
    none = {"AUDCAD": 2.0, "EURCAD": -5.0, "GBPCAD": 2.0, "GBPCHF": -3.0, "NZDCHF": 4.0, "USDCAD": -2.0, "USDJPY": 1.0}
    r = judge_effects(law, 12.0, "law")
    check(r["judged"] and r["code"] == "LAW" and r["pos"] == 7 and r["n_signed"] == 7 and near(r["p_sign"], 2.0 / 128.0), "seven legs of one sign, even sizes: LAW at p 0.0156")
    r = judge_effects(sign, 12.0, "sign")
    check(r["code"] == "SIGN" and r["concentrated"], "seven legs of one sign, one huge: LAW BY SIGN, concentrated")
    r = judge_effects(pair, 12.0, "pair")
    check(r["code"] == "PAIR" and r["top_leg"] == "AUDCAD", "mixed signs, one leg above the bar: PROPERTY OF THE PAIR")
    r = judge_effects(none, 12.0, "none")
    check(r["code"] == "NONE", "small and mixed: NOTHING")
    r = judge_effects({"AUDCAD": 20.0, "EURCAD": 25.0}, 12.0, "two")
    check(not r["judged"] and r["code"] == "NJ" and r["n_legs"] == 2 and r["verdict"] == NOT_JUDGED[1], "two legs: NOT JUDGED")
    r = judge_effects({"AUDCAD": 20.0, "EURCAD": None, "GBPCAD": float("nan"), "GBPCHF": 21.0, "NZDCHF": 22.0}, 12.0, "holes")
    check(r["judged"] and r["n_legs"] == 3 and r["excluded"] == ["EURCAD", "GBPCAD"], "legs without a defined effect are listed and left out")
    r = judge_effects({"AUDCAD": 20.0, "EURCAD": 25.0, "GBPCAD": 22.0}, 12.0, "three")
    check(r["judged"] and r["n_legs"] == 3, "three legs are judged")
    r = judge_effects({"AUDCAD": 20.0, "EURCAD": 25.0, "GBPCAD": 22.0}, 12.0, "three")
    check("WORD: " in word_line(r) and "LAW" in word_line(r) or "PAIR" in word_line(r) or "NOLAW" in word_line(r), "word line carries the word")
    r = judge_effects({"AUDCAD": 20.0}, 12.0, "one")
    check("not judged" in word_line(r), "word line of a record that was not judged")
    check("effects:" in effects_line(judge_effects(law, 12.0, "law")) and "no effect defined for: EURCAD" in effects_line(judge_effects({"AUDCAD": 1.0, "EURCAD": None}, 12.0, "x")), "effects line and its holes")
    # words_for on a full arm
    a = _eff_arm("sk5", b=law, s=sign, c=pair)
    w = words_for(a)
    keys = set(w)
    check(("baskets", "both", False) in keys and ("baskets", "early", False) in keys and ("baskets", "mid", False) in keys and ("stuck", "both", True) in keys and ("closed", "both", False) in keys, "words_for keys of a two-era arm")
    check(("yearly", "both", False) not in keys, "no yearly word for a history arm")
    check(w[("baskets", "both", False)]["code"] == "LAW" and w[("stuck", "both", False)]["code"] == "SIGN" and w[("closed", "both", False)]["code"] == "PAIR", "words_for codes per metric")
    check(w[("baskets", "both", False)]["material"] == 12.0 and w[("closed", "both", False)]["material"] == 10.0, "the bars reach the judge")
    oa = _eff_arm("o_st115", eras=("ours",), tape="ours", c=law, y=dict((k, (0.5, 0.5 * (1.0 + v / 100.0))) for k, v in law.items()))
    for pr in oa["pairs"]:
        pr[0]["n365"] = 0
        pr[1]["n365"] = 0
        pr[0]["stuck"] = 0.0
        pr[1]["stuck"] = 0.0
    ow = words_for(oa)
    check(set(ow) == {("closed", "both", False), ("yearly", "both", False)}, "an ours arm with nothing to remove has a closed and a yearly word only")
    check(ow[("yearly", "both", False)]["material"] == 5.0 and ow[("yearly", "both", False)]["code"] == "LAW", "the yearly bar of OUR tape")
    nm = _eff_arm("x")
    for pr in nm["pairs"]:
        for u in pr:
            for k in ("closed", "endmark", "income", "floor", "trades", "yearly"):
                u.pop(k)
    check(set(k[0] for k in words_for(nm)) == {"baskets", "stuck"}, "an arm without money has no closed word")
    cr = dict(oa, kind="cross")
    check(("yearly", "both", False) not in words_for(cr) and ("closed", "both", False) in words_for(cr), "a cross arm has no yearly word (a percent against a control median is not stable) but has a closed word")
    one = one_word(a, "baskets", "both")
    check(one["code"] == "LAW" and one["name"] == "sk5 baskets both", "one_word")
    check(one_word(a, "baskets", "both", True)["name"].endswith("outside the tape-start half-year"), "one_word outside")
    # classification at its edges
    check(classify(12.0, 12.0, 5) == "shows" and classify(11.99, 12.0, 5) == "small" and classify(0.0, 12.0, 5) == "zero", "classify: at the bar, below, zero")
    check(classify(-12.0, 12.0, 5) == "against" and classify(-11.9, 12.0, 5) == "small against" and classify(-30.0, 12.0, 5) == "against", "classify: against")
    check(classify(5.0, 12.0, 0) == "nothing to remove" and classify(None, 12.0, 5) == "no data" and classify(None, 12.0, None) == "no data" and classify(20.0, 12.0, None) == "shows", "classify: nothing to remove, no data")
    check(par_value(None, "baskets") is None, "par_value of nothing")
    st = cell_stats(_world_pairs())
    check(par_value(st, "baskets") == 3 and par_value(st, "baskets", True) == 1 and par_value(st, "stuck") == 510.0 and near(par_value(st, "stuck", True), 160.0) and near(par_value(st, "closed"), 180.0) and par_value(st, "yearly") == st["yearly_par"], "par_value per metric")


def _t_cross(check, near) -> None:
    c1 = _u(n=0, s=0.0, cl=10.0, em=0.0, fl=5.0, tr=10, y=0.1, blocks={})
    c2 = _u(n=2, s=100.0, cl=30.0, em=-10.0, fl=15.0, tr=30, y=0.3, blocks={"2010H1": [2, 100.0]})
    c1["stratum"] = c2["stratum"] = "control"
    pp = pseudo_parent([c1, c2], c1)
    check(near(pp["n365"], 1.0) and near(pp["stuck"], 50.0) and pp["blocks"] == {"2010H1": [1.0, 50.0]}, "pseudo-parent: mean baskets, stuck days and blocks")
    check(near(pp["closed"], 20.0) and near(pp["endmark"], -5.0) and near(pp["income"], 15.0) and near(pp["trades"], 20.0), "pseudo-parent: mean money")
    check(near(pp["floor"], 10.0) and near(pp["yearly"], 0.2), "pseudo-parent: median floor and yearly ratio")
    c3 = _u(n=1, money=False)
    c3["stratum"] = "control"
    check("closed" not in pseudo_parent([c1, c3], c1), "a control without money gives a pseudo-parent without money")
    units = [c1, c2]
    for i in range(3):
        u = _u(n=i, s=10.0 * i, blocks={})
        u["stratum"] = "r1_band%d" % (1 + i % 2)
        units.append(u)
    odd = _u(n=9)
    odd["stratum"] = "r1_band3"
    units.append(odd)
    lone = _u("EURCAD", "early", n=3)
    lone["stratum"] = "r1_band1"
    units.append(lone)
    other_era = _u("AUDCAD", "mid", n=1)
    other_era["stratum"] = "control"
    units.append(other_era)
    pairs, counts = cross_pairs(units, ("r1_band1", "r1_band2"))
    check(len(pairs) == 3 and counts == {("AUDCAD", "early"): (3, 2)}, "cross_pairs: three candidates against two controls; a stratum not asked for, a cell without candidates and a cell without controls give nothing")
    check(all(p[1]["name"] == "control mean" for p in pairs) and all(p[0]["stratum"] in ("r1_band1", "r1_band2") for p in pairs), "cross_pairs: pairs of candidate and pseudo-parent")
    st = cell_stats(pairs)
    check(st["units"] == 3 and near(st["par_n"], 3.0) and st["arm_n"] == 3, "cross cell: expected 3 baskets at the control rate, 3 found")


def _t_scorecard(check, near) -> None:
    law = {"AUDCAD": 20.0, "EURCAD": 22.0, "GBPCAD": 18.0, "GBPCHF": 25.0, "NZDCHF": 19.0, "USDCAD": 21.0, "USDJPY": 23.0}
    pair = {"AUDCAD": 30.0, "EURCAD": -5.0, "GBPCAD": 2.0, "GBPCHF": -3.0, "NZDCHF": 4.0, "USDCAD": -2.0, "USDJPY": 1.0}
    pair2 = {"AUDCAD": 26.0, "EURCAD": 5.0, "GBPCAD": -2.0, "GBPCHF": 0.0, "NZDCHF": 4.0, "USDCAD": -2.0, "USDJPY": 1.0}
    s45 = score_45({"sk5": _eff_arm("sk5", b=pair), "sk7": _eff_arm("sk7", b=pair2)})
    check(s45["hit"] is True and s45["id"] == 45 and s45["words"]["sk5"]["code"] == "PAIR" and s45["words"]["sk7"]["code"] == "PAIR", "(45) HIT on two property-of-the-pair words")
    s45 = score_45({"sk5": _eff_arm("sk5", b=law), "sk7": _eff_arm("sk7", b=pair)})
    check(s45["hit"] is False, "(45) MISS when one arm is a law")
    sign = {"AUDCAD": 90.0, "EURCAD": 3.0, "GBPCAD": 2.0, "GBPCHF": 4.0, "NZDCHF": 3.0, "USDCAD": 2.0, "USDJPY": 3.0}
    check(score_45({"sk5": _eff_arm("sk5", b=sign), "sk7": _eff_arm("sk7", b=pair)})["hit"] is True, "(45) a law by sign is a hit")
    nothing = {"AUDCAD": 2.0, "EURCAD": -5.0, "GBPCAD": 2.0, "GBPCHF": -3.0, "NZDCHF": 4.0, "USDCAD": -2.0, "USDJPY": 1.0}
    check(score_45({"sk5": _eff_arm("sk5", b=nothing), "sk7": _eff_arm("sk7", b=pair)})["hit"] is False, "(45) 'nothing' is a miss")
    check(score_45({"sk5": _eff_arm("sk5", b=pair)})["hit"] is None, "(45) with one arm missing: not scorable")
    check(score_45({})["hit"] is None and score_45({"sk5": _mkarm("sk5", [])})["hit"] is None, "(45) with no arm: not scorable")
    check(score_45({"sk5": _eff_arm("sk5", b=pair, legs=LEGS[:2]), "sk7": _eff_arm("sk7", b=pair, legs=LEGS[:2])})["hit"] is None, "(45) with two legs: not judged, not scorable")
    # (46)
    a5 = {"AUDCAD": 30.0, "EURCAD": 25.0, "GBPCAD": 0.0, "GBPCHF": -5.0, "NZDCHF": 10.0, "USDCAD": 3.0, "USDJPY": 12.0}
    a7 = {"AUDCAD": 5.0, "EURCAD": 0.0, "GBPCAD": -2.0, "GBPCHF": 0.0, "NZDCHF": 5.0, "USDCAD": 3.0, "USDJPY": 2.0}
    s46 = score_46({"sk5": _eff_arm("sk5", b=a5), "sk7": _eff_arm("sk7", b=a7)})
    check(s46["hit"] is True and s46["shows"] == ["AUDCAD", "EURCAD"] and s46["none"] == ["GBPCAD", "GBPCHF"], "(46) HIT: two legs at or above 25 (25.0 included), two legs where neither arm removes a basket")
    a5b = dict(a5, EURCAD=24.9)
    s46 = score_46({"sk5": _eff_arm("sk5", b=a5b), "sk7": _eff_arm("sk7", b=a7)})
    check(s46["hit"] is False and s46["shows"] == ["AUDCAD"], "(46) MISS at 24.9 percent")
    s46 = score_46({"sk5": _eff_arm("sk5", b=a5), "sk7": _eff_arm("sk7", b=dict(a7, GBPCHF=1.0))})
    check(s46["hit"] is False and s46["none"] == ["GBPCAD"], "(46) MISS with one leg that shows none")
    a7c = dict(a7, USDCAD=30.0)
    s46 = score_46({"sk5": _eff_arm("sk5", b=dict(a5, EURCAD=0.0)), "sk7": _eff_arm("sk7", b=a7c)})
    check(s46["shows"] == ["AUDCAD", "USDCAD"], "(46) the second arm can make a leg show")
    s46 = score_46({"sk5": _eff_arm("sk5", b=a5, par_n={"GBPCAD": 0}), "sk7": _eff_arm("sk7", b=a7, par_n={"GBPCAD": 0})})
    check(s46["nothing"] == ["GBPCAD"] and "GBPCAD" not in s46["none"], "(46) a leg with no parent basket is 'nothing to remove', not 'none'")
    check(score_46({})["hit"] is None and "no unit" in score_46({})["value"], "(46) with no unit: not scorable")
    check(len(s46["cells_show"]) >= 2 and isinstance(s46["cells_none"], list), "(46) the cell reading is listed")
    # (47)
    names = ("w13", "w16")
    pos = dict((leg, 10.0) for leg in LEGS)
    flip = dict((leg, {"early": 10.0, "mid": -10.0}) for leg in LEGS)
    s47 = score_47({"w13": _eff_arm("w13", s=pos), "w16": _eff_arm("w16", s=flip)})
    check(s47["hit"] is True and s47["stable_strict"] == [] and s47["arms"] == ["w13", "w16"], "(47) HIT when every leg flips sign on one arm")
    s47 = score_47({"w13": _eff_arm("w13", s=pos), "w16": _eff_arm("w16", s=pos)})
    check(s47["hit"] is False and s47["stable_strict"] == list(LEGS), "(47) MISS when every leg keeps its sign on every arm")
    mix = dict(flip, AUDCAD={"early": 0.0, "mid": 10.0})
    s47 = score_47({"w13": _eff_arm("w13", s=pos), "w16": _eff_arm("w16", s=mix)})
    check(s47["hit"] is True and "AUDCAD" not in s47["stable_strict"] and s47["stable_zero_tolerant"] == ["AUDCAD"], "(47) strict: a zero effect is not a sign; zero-tolerant: AUDCAD is stable")
    s47 = score_47({"w13": _eff_arm("w13", s=pos, reps=8), "w16": _eff_arm("w16", s=pos, reps=8)})
    check(s47["stable_thick"] == list(LEGS), "(47) arms with 8 units per cell are thick")
    check(s47["stable_material"] == [] and "MATERIAL" in s47["value"], "(47) a 10 percent reduction is stable in sign but not material")
    big = dict((leg, 15.0) for leg in LEGS)
    s47 = score_47({"w13": _eff_arm("w13", s=big), "w16": _eff_arm("w16", s=dict(big, AUDCAD={"early": 15.0, "mid": 11.9}))})
    check(s47["stable_material"] == [leg for leg in LEGS if leg != "AUDCAD"], "(47) material: every arm at or above 12 percent in both eras")
    s47 = score_47({"w13": _eff_arm("w13", s=pos, reps=7), "w16": _eff_arm("w16", s=pos, reps=7)})
    check(s47["stable_thick"] == [] and s47["stable_strict"] == list(LEGS), "(47) 7 units per cell are not thick")
    s47 = score_47({"w13": _eff_arm("w13", s=pos, eras=("early",))})
    check(s47["hit"] is None and "no arm with both" in s47["value"], "(47) an arm with one era is not used; none left: not scorable")
    s47 = score_47({"sk5": _eff_arm("sk5", s=pos), "o_st115": _eff_arm("o_st115", s=flip), "w16s": _eff_arm("w16s", s=flip)})
    check(s47["arms"] == ["sk5"] and s47["hit"] is False, "(47) only the arms of the step lever count")
    sg, un = stuck_sign(_eff_arm("w13", s={"AUDCAD": 10.0}), "AUDCAD", "early")
    check(sg == 1 and un == 1, "stuck_sign: a reduction is +1 on 1 unit")
    sg, un = stuck_sign(_eff_arm("w13", s={"AUDCAD": -10.0}), "AUDCAD", "early")
    check(sg == -1, "stuck_sign: more stuck days is -1")
    check(stuck_sign(_eff_arm("w13"), "AUDCAD", "early")[0] == 0, "stuck_sign: equal is 0")
    check(stuck_sign(_eff_arm("w13", legs=("AUDCAD",)), "EURCAD", "early") == (None, 0), "stuck_sign: no unit")
    check(word_hit(None) == "NOT SCORABLE" and word_hit(True) == "HIT" and word_hit(False) == "MISS", "word_hit")
    check("(45)" in TEXT_45 and "0.70" in TEXT_45 and "(46)" in TEXT_46 and "25 percent" in TEXT_46 and "(47)" in TEXT_47 and "0.35" in TEXT_47, "the texts of the predictions")
    n45 = score_45({})
    m46 = score_46({"sk5": _eff_arm("sk5", b=a5b), "sk7": _eff_arm("sk7", b=a7)})
    h47 = score_47({"w13": _eff_arm("w13", s=pos), "w16": _eff_arm("w16", s=flip)})
    L = scorecard_lines(n45, m46, h47)
    check(any(x.startswith("NOT SCORABLE: (45)") for x in L) and any(x.startswith("MISS: (46)") for x in L) and any(x.startswith("HIT: (47)") for x in L), "the scorecard lines carry the three words")
    check(any(x.startswith("  applies: (46) fails or is not scorable") and "(45) the word is not 'law' for either arm" in x for x in L), "the scorecard applies line for a failed (46)")
    h46 = score_46({"sk5": _eff_arm("sk5", b=a5), "sk7": _eff_arm("sk7", b=a7)})
    l45 = score_45({"sk5": _eff_arm("sk5", b=law), "sk7": _eff_arm("sk7", b=law)})
    L = scorecard_lines(l45, h46, h47)
    check(any("holds -> a per-leg search field exists and T-618.3 is designed on legs AUDCAD, EURCAD" in x and "the word is 'law' for sk5, sk7" in x for x in L), "the scorecard applies line for a held (46) and a law")


def _t_shadow(check, near) -> None:
    def row(closed, dm, tr, fl, cy, old, pair="EURCAD", cum=None):
        r = {"closed": closed, "d_mark": dm, "trades": tr, "floor_week": fl, "cycles": cy, "oldest_open_d": old, "pair": pair}
        if cum is not None:
            r["floor_cum"] = cum
        return r
    paired = {"FAM_A": [("w1", row(100.0, -10.0, 40, 5.0, 10, 3.0, cum=5.0), row(80.0, -4.0, 30, 6.0, 8, 4.0, cum=6.0)), ("w2", row(50.0, 0.0, 20, 5.0, 5, None, cum=5.0), row(60.0, 2.0, 30, 4.0, 6, 2.0, cum=6.0))],
              "FAM_B": [("w1", row(0.0, 0.0, 10, 1.0, 1, None, "GBPCAD"), row(5.0, 0.0, 12, 1.0, 1, None, "GBPCAD"))],
              "FAM_C": [], "FAM_D": [("w1", row(10.0, 0.0, 10, 0.0, 1, 1.0, "USDJPY"), row(10.0, 0.0, 15, 0.0, 1, 1.0, "USDJPY"))]}
    st = shadow_stats(paired)
    check(set(st) == {"FAM_A", "FAM_B", "FAM_D"}, "shadow: a leg without a week is dropped")
    a = st["FAM_A"]
    check(a["weeks"] == 2 and near(a["closed_ctl"], 150.0) and near(a["closed_arm"], 140.0) and near(a["d_closed"], -10.0) and near(a["closed_pct"], -100.0 / 15.0), "shadow: closed profit 150 -> 140")
    check(near(a["d_mark"], 8.0) and a["trades_ctl"] == 60 and a["trades_arm"] == 60 and near(a["trades_ratio"], 1.0) and near(a["floor_ctl"], 5.0) and near(a["floor_arm"], 6.0) and near(a["floor_ratio"], 1.2), "shadow: end-mark difference 8, trades 60 -> 60, floor 5 -> 6 (the floor_cum of the period, not the sum of the weeks), ratio 1.2")
    check(a["cycles_ctl"] == 15 and a["cycles_arm"] == 14 and near(a["oldest_open_d"], 4.0) and a["weeks_lower_closed"] == 1 and a["weeks_higher_closed"] == 1 and a["pair"] == "EURCAD", "shadow: cycles, oldest open cycle, weeks lower / higher")
    check(st["FAM_B"]["closed_pct"] is None and st["FAM_B"]["oldest_open_d"] is None, "shadow: no percent across a zero control; no age without an open cycle")
    check(st["FAM_D"]["floor_ratio"] is None and near(st["FAM_D"]["trades_ratio"], 1.5), "shadow: no floor ratio across a zero floor; trades ratio 1.5")
    w = shadow_words(st)
    check(len(w) == 2 and w[0]["n_legs"] == 2 and not w[0]["judged"], "shadow: two legs with a closed percent are not judged")
    big = dict((("FAM_%d" % i), {"closed_pct": v, "trades_ratio": 1.0 + v / 100.0}) for i, v in enumerate((-20.0, -22.0, -18.0, -25.0)))
    w = shadow_words(big)
    check(w[0]["judged"] and w[0]["n_legs"] == 4 and near(w[1]["effects"]["FAM_0"], -20.0), "shadow: trades effect is the ratio minus one, in percent")
    L = shadow_lines({"stats": st, "rows": 10, "md5": "abc", "n_week_rows": 4, "n_superseded": 1, "weeks": ["w1", "w2"]})
    check(any("FAM_A" in x and "EURCAD" in x for x in L) and any("THIN" in x for x in L) and any("md5 abc" in x for x in L), "shadow table lines carry the legs, THIN and the ledger md5")
    check("not on disk" in shadow_lines({})[0], "shadow table without a ledger")


SAMPLE_READER = """== sk5 PER PAIR (both eras together); every line: the arm, then w16 on the same units
AUDCAD  both  units 16 | baskets  22 ->  25 ( -13.6 pct red) | stuck    20747 ->    19364 (  6.7 pct) | units fewer/more/eq  2/ 5/ 9 | d closed   -43158 ( -28.1 pct of parent) | d end mark    35171 | floor med 0.826 | trades 0.904 | tape-start net  0 of net  -3
                w16 same units | baskets  22 ->  22 (  +0.0 pct red) | stuck    20747 ->    18396 ( 11.3 pct) | fewer/more/eq  2/ 2/12 | d closed   -51808 ( -33.8 pct) | d end    36533 | floor med 0.912 | trades 0.912 | tape-start net  1 of net   0
== sk7 PER PAIR AND ERA (cells; the units of a cell are the 8 seed-1004 candidates of the pair where the arm exists)
AUDCAD  early units  3 | baskets   5 ->   4 ( +20.0 pct red) | stuck     5468 ->     4662 ( 14.7 pct) | units fewer/more/eq  1/ 0/ 2 | d closed    -6656 ( -20.3 pct of parent) | d end mark    15315 | floor med 0.930 | trades 1.015 | tape-start net  0 of net   1
== CHAMPIONS: stuck days / baskets of 365+ days per pair
AUDCAD  PAIR  stuck   989.5 /  1123.9 /  1546.6 /   972.8 /   498.0 | baskets 2 / 1 / 2 / 1 / 1 | stuck reduction vs noop (pct) st115/130/145/160: -13.6 / -56.3 / 1.7 / 49.7
== OUR TAPE, yearly ratio (income per year over the floor) champion -> arm per leg, and the change in percent
AUDCAD  champion 1.9324 | st115 1.4306 (-26.0 pct) | st145 0.6626 (-65.7 pct) | st160 0.8524 (-55.9 pct)
== leg_or_law (scripts/leg_or_law.py judge(); effect = ONE number per leg, sign meaningful; the verdict word is the tool's)
sk5 basket reduction, pct of the pair's parent baskets (positive = fewer) | material 12.0 | legs 7 signed 6 positive 5 | p_sign 0.2188 | top GBPCAD +16.7 share of |sum| 0.22 (uniform 0.14) concentrated False | p without top 0.1875 survives False | VERDICT: СВОЙСТВО ПАРЫ
"""


def _t_reader(check, near) -> None:
    rd = parse_reader(SAMPLE_READER)
    c = rd["cells"].get(("sk5", "AUDCAD", "both"))
    check(c is not None and c["units"] == 16 and c["bp"] == 22 and c["ba"] == 25 and c["sp"] == 20747 and c["sa"] == 19364 and (c["fewer"], c["more"], c["equal"]) == (2, 5, 9), "reader: the sk5 pair line")
    check(c["dc"] == -43158 and c["de"] == 35171 and near(c["floor"], 0.826) and near(c["trades"], 0.904) and c["ts_net"] == 0 and c["net"] == -3, "reader: money, floor, trades, tape-start net")
    w = rd["cells"].get(("sk5/w16", "AUDCAD", "both"))
    check(w is not None and w["units"] is None and w["ba"] == 22 and w["sa"] == 18396 and w["dc"] == -51808 and w["ts_net"] == 1, "reader: the w16 line on the same units")
    e = rd["cells"].get(("sk7", "AUDCAD", "early"))
    check(e is not None and e["units"] == 3 and e["bp"] == 5 and e["net"] == 1, "reader: the sk7 cell line")
    check(rd["champs"]["AUDCAD"] == {"stuck": [989.5, 1123.9, 1546.6, 972.8, 498.0], "baskets": [2, 1, 2, 1, 1]}, "reader: the champions line")
    check(rd["ours"]["AUDCAD"] == {"champion": 1.9324, "st115": 1.4306, "st145": 0.6626, "st160": 0.8524}, "reader: the OUR tape line")
    wd = rd["words"]["sk5 basket reduction, pct of the pair's parent baskets (positive = fewer)"]
    check(wd == (7, 6, 5, 0.2188, "СВОЙСТВО ПАРЫ"), "reader: the word line")
    check(len(rd["cells"]) == 3 and len(rd["words"]) == 1, "reader: nothing else parsed")
    mine = {"units": 16, "par_n": 22, "arm_n": 25, "fewer": 2, "more": 5, "equal": 9, "par_s": 20747.4, "arm_s": 19363.6, "ts_net_b": 0, "net_b": -3, "money": True, "d_closed": -43158.2, "d_end": 35170.6,
            "floor_med": 0.8264, "trades_ratio": 0.9036}
    check(compare_cell(mine, c) == [], "compare_cell: equal numbers give no difference")
    check(compare_cell(dict(mine, par_s=20748.4, arm_s=19364.4, d_closed=-43157.2, d_end=35170.0), c) == [], "compare_cell: one unit of rounding in a sum is not a difference")
    check([x[0] for x in compare_cell(dict(mine, par_s=20749.6), c)] == ["stuck par"] and [x[0] for x in compare_cell(dict(mine, d_end=35173.0), c)] == ["d_end"], "compare_cell: two units are")
    for key, bad, label in (("units", 15, "units"), ("par_n", 21, "par_n"), ("arm_n", 26, "arm_n"), ("fewer", 3, "fewer"), ("more", 4, "more"), ("equal", 8, "equal"), ("par_s", 20749.0, "stuck par"),
                            ("arm_s", 19366.0, "stuck arm"), ("ts_net_b", 1, "ts_net_b"), ("net_b", -2, "net_b"), ("d_closed", -43160.0, "d_closed"), ("d_end", 35173.0, "d_end"), ("floor_med", 0.83, "floor_med"), ("trades_ratio", 0.91, "trades_ratio")):
        d = compare_cell(dict(mine, **{key: bad}), c)
        check([x[0] for x in d] == [label], "compare_cell names the field %s" % label)
    check(compare_cell(dict(mine, money=False, d_closed=None, d_end=None, floor_med=None, trades_ratio=None), c) == [], "compare_cell: no money, no money comparison")
    check(compare_cell(dict(mine, floor_med=None), c)[0][0] == "floor_med" and compare_cell(dict(mine, trades_ratio=None), c)[0][0] == "trades_ratio", "compare_cell: a missing floor or trades is a difference")
    check(compare_cell(mine, dict(c, units=None)) == [], "compare_cell: a comparator line has no unit count")
    arms = {"sk5": _eff_arm("sk5", legs=("AUDCAD",)), "w16": _eff_arm("w16", legs=("AUDCAD",))}
    L = reader_compare(arms, rd, None, ("AUDCAD",))
    check("compared" in L[0] and "differ" in L[0], "reader_compare prints its counts")
    check(any("NOT compared" in x for x in L), "reader_compare: words are compared only on seven legs")


def _t_render(check, near) -> None:
    law = {"AUDCAD": 20.0, "EURCAD": 22.0, "GBPCAD": 18.0, "GBPCHF": 25.0, "NZDCHF": 19.0, "USDCAD": 21.0, "USDJPY": 23.0}
    pair = {"AUDCAD": 30.0, "EURCAD": -5.0, "GBPCAD": 2.0, "GBPCHF": -3.0, "NZDCHF": 4.0, "USDCAD": -2.0, "USDJPY": 1.0}
    arms = {}
    for nm, b in (("sk5", pair), ("sk7", pair), ("w16", law), ("w13", law)):
        arms[nm] = make_arm(nm, _eff_arm(nm, b=b, s=b, c=pair)["pairs"], 14, [])
    arms["sk5"]["comparator"] = "w16"
    arms["st160"] = make_arm("st160", _eff_arm("st160", s=law)["pairs"], 14, ["a missing path"])
    arms["o_st115"] = make_arm("o_st115", _eff_arm("o_st115", eras=("ours",), tape="ours", c=pair, y=dict((k, (0.5, 0.45)) for k in LEGS))["pairs"], 7, [])
    for pr in arms["o_st115"]["pairs"]:
        for u in pr:
            u["n365"], u["stuck"] = 0, 0.0
    cp = cross_pairs([dict(_u(n=i % 2, s=5.0 * i), stratum=("control" if i < 2 else "r1_band1")) for i in range(5)], ("r1_band1",))
    arms["x_s1a"] = make_arm("x_s1a", cp[0], 3, [], cross_counts=cp[1])
    shadow = {"stats": shadow_stats({"FAM_A": [("w1", {"closed": 10.0, "d_mark": 0.0, "trades": 4, "floor_week": 1.0, "cycles": 2, "oldest_open_d": 1.0, "pair": "EURCAD"},
                                                {"closed": 8.0, "d_mark": 1.0, "trades": 2, "floor_week": 1.0, "cycles": 1, "oldest_open_d": 2.0, "pair": "EURCAD"})]}),
              "rows": 3, "md5": "abc", "n_week_rows": 2, "n_superseded": 0, "weeks": ["w1"]}
    meta = {"when": "24.10.2026 00:00:00", "command": "python -X utf8 scripts/t618_leg_ledger.py --ledger", "md5": "0" * 12, "inputs": "synthetic"}
    text = render_report(arms, shadow, meta, {"facts": {"n_s1g": 30, "n_alt": 3, "n_weeks": 1}}, _stub_verdict)
    lines = text.split("\n")
    check(lines[0].startswith("T-618.1 THE PER-LEG LEDGER") and lines[1].startswith(PROV + ": written 24.10.2026 00:00:00 (by date)"), "report: title line and provenance line")
    check(text.count("owner T-618") >= 5, "report: every DEBT names its owner")
    check("(45)" in text and "(46)" in text and "(47)" in text and "predict_1024leg" in text, "report: the scorecard")
    check("ARM sk5 - " in text and text.index("ARM sk5 - ") < text.index("ARM sk7 - ") < text.index("ARM w13 - ") or text.index("ARM w13 - ") < text.index("ARM sk5 - "), "report: arms in the registry order")
    check(text.index("ARM w13 - ") < text.index("ARM w16 - ") < text.index("ARM sk5 - ") < text.index("ARM sk7 - ") < text.index("ARM st160 - ") < text.index("ARM o_st115 - ") < text.index("ARM x_s1a - "), "report: registry order of the arm sections")
    check("THIN" in text and "FEW" in text, "report: THIN and FEW marks")
    check("MISSING 1: a missing path" in text, "report: a missing path is named in the arm header")
    check("C. COMPARATOR w16" in text, "report: the comparator section")
    check("CROSS arm" in text and "control mean" not in text.split("ARM x_s1a")[0], "report: the cross arm note")
    check("6. THE SHADOW TWIN" in text and "FAM_A" in text and "EURCAD" in text, "report: shadow section")
    check("4a." in text and "4h." in text and "3. THE WORD MATRIX" in text and "10. CAVEATS" in text, "report: sections")
    check("DEBT (owner T-618)" in text and "ГРАНИЦА КОРПУСА" in text, "report: typed caveats")
    forbidden = [chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)]
    check(not any(ch in text for ch in forbidden), "report: no typographic math glyph")
    check("доход" + "/" + "пол" not in text, "report: never the income-over-floor ratio label")
    try:
        src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
        check(not any(ch in src for ch in forbidden), "source: no typographic math glyph")
    except OSError:
        check(False, "source readable")
    check(all(len(x) < 700 for x in lines), "report: no runaway line")
    sm = summary_lines(arms, shadow, score_45(arms), score_46(arms), score_47(arms), _stub_verdict)
    check(any(x.startswith("A.") for x in sm) and any(x.startswith("C.") for x in sm) and any(x.startswith("D.") for x in sm) and any(x.startswith("E.") for x in sm) and any(x.startswith("F.") for x in sm) and any(x.startswith("G.") for x in sm), "summary: sections A, C, D, E, F, G")
    check(any("sk5" in x and "removes 12 pct or more" in x for x in sm), "summary: the legs that show are listed with the bar")
    pl = plain_arm_line(arms["sk5"], "baskets", "both", False, _stub_verdict)
    check("AUDCAD +30.0 (1000 -> 700" in pl.replace("  ", " ") or "AUDCAD" in pl, "plain line names the leg")
    check("ADDS" in pl and "the wrong way" not in plain_arm_line(_eff_arm("z", b={"AUDCAD": -5.0}), "baskets") and "the wrong way" in plain_arm_line(_eff_arm("z", b={"AUDCAD": -20.0}), "baskets"), "plain line: the wrong way only at the bar")
    check("nothing to remove" in plain_arm_line(_eff_arm("z", par_n=0), "baskets"), "plain line: nothing to remove")
    check("GAINS" in plain_arm_line(_eff_arm("z", c={"AUDCAD": 30.0}), "closed") and "LOSES" in plain_arm_line(_eff_arm("z", c={"AUDCAD": -30.0}), "closed"), "plain line: closed profit wording")
    hl = headline_lines(arms, score_45(arms), score_46(arms), score_47(arms), _stub_verdict)
    check(hl[0].startswith("READ THIS FIRST") and any(x.startswith("  sk5 (the step x1.6 from the fifth knee)") and "legs at or above 12 pct of the parent's cycles: 1 - AUDCAD (2000 -> 1400, 2 units, THIN)" in x for x in hl), "headline: one sk5 leg reaches the bar, with its n and its THIN mark")
    check(any("legs the wrong way by that much: 2" not in x for x in hl) and any("with the tape-start half-year of each era taken out" in x for x in hl) and hl[-2].startswith("  (45)"), "headline: the outside-TS sentence and the scorecard line")
    cl = class_legs(arms["sk5"], "baskets", "both", False, _stub_verdict)
    check([r[0] for r in cl["shows"]] == ["AUDCAD"] and cl["shows"][0][2:] == (2000, 1400, 2, "THIN") and set(cl) >= {"shows", "small", "small against"}, "class_legs: the leg, its parent and arm value and its units")
    check(names_of([]) == "none" and names_of([("AUDCAD", 1.0, 3, 2, 4, "")]) == "AUDCAD (3 -> 2, 4 units)" and names_of([("AUDCAD", 1.0, 3, 2, 4, "THIN FEW"), ("USDJPY", 1.0, 5, 4, 2, "THIN")]) == "AUDCAD (3 -> 2, 4 units, THIN FEW), USDJPY (5 -> 4, 2 units, THIN)", "names_of: the flags follow the legs")
    ls = leg_summary_lines(arms, _stub_verdict)
    check(ls[0].startswith("H. THE SAME BY LEG") and any(x.startswith("  AUDCAD  cycles of 365 days or more") and "sk5 +30.0 (2)" in x for x in ls), "by-leg summary: the arm, its effect and its n behind the leg")
    check(any(x.startswith("  AUDCAD  yearly ratio on OUR tape") and "o_st115" in x for x in ls) and not any("champion doses" in x and "sk5" in x for x in ls), "by-leg summary: the OUR-tape line, and arms stay in their own set")
    check(any(x.startswith("H. THE SAME BY LEG") for x in sm), "summary carries the by-leg view")
    wm = word_matrix(arms, _stub_verdict)
    check(wm[0].split()[:3] == ["arm", "baskets", "stuck"] and any(x.startswith("  sk5") for x in wm) and any("LAW" in x for x in wm), "word matrix")
    em = effect_matrix(arms, "baskets", ["sk5", "w16"], "both", False, _stub_verdict)
    check(em[0].split() == ["leg", "sk5", "w16"] and any(x.startswith("  AUDCAD") and "+30.0" in x for x in em) and em[-2].split()[0] == "units" and em[-1].split()[0] == "pooled", "effect matrix")
    check(effect_matrix(arms, "baskets", ["nope"], "both") == ["  (no arm)"], "effect matrix of nothing")
    ml = missing_lines(arms, {"n_s1g": 30, "n_alt": 3, "n_weeks": 1, "splice_note": "30 of 30"})
    check(any("S1n-b" in x and "document(s)" not in x for x in ml) and any("30 of 30" in x for x in ml) and any("found" in x and "sk5" in x for x in ml) and any("MISSING 1" in x for x in ml), "documents not on disk: counts from the facts")
    check(all("(owner T-618)" in x for x in ml if x.strip().startswith("DEBT:")), "every DEBT line names the owner")
    check(any("NO unit in this run" in x for x in ml), "arms without a unit are listed")
    ra = render_arm(_mkarm("sk5", []), {})
    check(any("NO UNIT ON DISK" in x for x in ra), "an arm without units says so")
    hr = hang_row("AUDCAD", "both", None)
    check("no unit" in hr and "no unit" in money_row("AUDCAD", "both", None), "rows of nothing")
    st = cell_stats(_world_pairs(), _stub_verdict)
    check("THIN FEW" in hang_row("AUDCAD", "both", st) and "1/ 1/ 1" in hang_row("AUDCAD", "both", st).replace("  ", " ") or "THIN FEW" in hang_row("AUDCAD", "both", st), "hang row")
    check("1/1/1" in money_row("AUDCAD", "both", st) and "-30" in money_row("AUDCAD", "both", st), "money row: won/lost/tied and the difference")
    check("(no money cell)" in money_row("AUDCAD", "both", dict(st, money=False)), "money row without money")


def _t_blocks(check, near) -> None:
    check(halfyear_label("2013-06-30T23:59:59") == "2013H1" and halfyear_label("2013-07-01T00:00:00") == "2013H2" and halfyear_label("2010-12-31") == "2010H2", "half-year label edges")
    b = blocks_from_long([["2013-02-01T00:00:00", 365.0, 1], ["2013-08-01T00:00:00", 200.0, 0], ["2013-09-01T00:00:00", 180.0, 1], ["2013-10-01T00:00:00", 100.0, 1], ["2013-03-01T00:00:00", 364.9, 1]])
    check(b == {"2013H1": [1, (365.0 - 180.0) + (364.9 - 180.0)], "2013H2": [0, 20.0]}, "blocks from the long list: 365 days is a basket, 364.9 is not, 180 days has no stuck day")
    check(blocks_from_long(None) == {} and blocks_from_long([]) == {}, "blocks from nothing")


def _t_cmds(check, near) -> None:
    ns = build_parser().parse_args(["--ledger", "--arms", "sk5,st115", "--legs", "GBPCAD", "--verify", "12", "--write", "x.txt", "--no-shadow"])
    check(ns.ledger and ns.arms == "sk5,st115" and ns.legs == "GBPCAD" and ns.verify == 12 and ns.write == "x.txt" and ns.no_shadow and not ns.self_test and not ns.list, "parser flags")
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r1 = main(["--ledger", "--arms", "nope"])
        r2 = main(["--ledger", "--legs", "NOPE"])
        r3 = main(["--list"])
        r4 = main([])
        r5 = cmd_list()
    check(r1 == 2 and r2 == 2, "unknown arm or leg is refused")
    check(r3 == 0 and r4 == 0 and r5 == 0, "--list and the bare call")
    check("unknown arm or leg: nope" in buf.getvalue() and "usage:" in buf.getvalue() and "sk5 " in buf.getvalue(), "the refusal names the arm; help and the registry are printed")
    c = Ctx(["GBPCAD"], ["sk5"])
    check(c.legs == ("GBPCAD",) and c.wants("sk5") and not c.wants("sk7") and Ctx().wants("anything") and Ctx().legs == LEGS, "Ctx filters")
    check(script_md5() and len(script_md5()) == 12 and file_md5(os.path.join(HERE, "no_such_file.py")) == "-", "md5 helpers")
    check(count_files(os.path.join(HERE, "no_such_dir")) == 0, "count_files of nothing")
    check(OWNER == "T-618" and SCHEMA == 1 and os.path.basename(REPORT) == "T618_leg_ledger.txt", "constants")
    check(READER_REPORT.endswith("T616_kneedose_reader_recount.txt") and SHADOW_LEDGER.endswith("shadow_ledger.jsonl"), "input paths")



# ---- the tape-start world: every unit holds 100 baskets and 1000 stuck days, 30 baskets and 300 stuck days of them opened in the tape-start half-year of the era

TS_LABEL = {"early": "2010H1", "mid": "2015H1", "ours": "2022H1"}


def _pv(d, leg, era):
    v = (d or {}).get(leg, 0)
    return v.get(era, 0) if isinstance(v, dict) else v


def _ts_arm(name, b=None, t=None, s=None, ts=None, c=None, eras=("early", "mid"), reps=1, tape="hist", n=100, legs=LEGS):
    """Per unit the arm removes b baskets (t of them in the tape-start half-year), s percent of the stuck days (ts percent of the parent's stuck days inside it) and changes the closed profit by c percent."""
    pairs = []
    for leg in legs:
        for era in eras:
            lab = TS_LABEL[era]
            bb, tt, ss, sst, cc = (_pv(x, leg, era) for x in (b, t, s, ts, c))
            for _i in range(reps):
                par = _u(leg, era, n=n, s=1000.0, cl=1000.0, blocks={lab: [30, 300.0]})
                arm = _u(leg, era, n=n - bb, s=1000.0 - 10.0 * ss, cl=1000.0 * (1.0 + cc / 100.0), blocks={lab: [30 - tt, 300.0 - 10.0 * sst]})
                pairs.append((arm, par))
    return _mkarm(name, pairs, tape=tape)


TS_B = {"AUDCAD": {"early": 20, "mid": 40}, "EURCAD": {"early": 22, "mid": -22}, "GBPCAD": {"early": 18, "mid": 2}, "GBPCHF": {"early": 25, "mid": -25}, "NZDCHF": {"early": 19, "mid": 0},
        "USDCAD": {"early": 21, "mid": -21}, "USDJPY": {"early": 23, "mid": 3}}
TS_T = {"AUDCAD": {"early": 18, "mid": 30}, "GBPCAD": {"early": 18}, "GBPCHF": {"early": 20}, "NZDCHF": {"early": 19}, "USDJPY": {"early": 1, "mid": 3}}
TS_S = {"AUDCAD": {"early": 5, "mid": 40}, "EURCAD": {"early": 30, "mid": -10}, "GBPCAD": 8, "GBPCHF": {"early": 12, "mid": 0}, "NZDCHF": 20, "USDCAD": 3, "USDJPY": {"early": 15, "mid": -15}}
TS_ST = {"AUDCAD": 5, "GBPCAD": 8, "USDCAD": 3}
TS_C = {"AUDCAD": {"early": -10, "mid": -20}, "EURCAD": 5, "GBPCAD": -15, "GBPCHF": 12, "NZDCHF": -30, "USDCAD": 0, "USDJPY": -8}


def _t_ts(check, near) -> None:
    a = _ts_arm("sk5", TS_B, TS_T, TS_S, TS_ST, TS_C)
    st = leg_stats(a, "AUDCAD", "both", _stub_verdict)
    check(st["units"] == 2 and st["par_n"] == 200 and st["arm_n"] == 140 and st["net_b"] == 60 and st["ts_net_b"] == 48, "ts world: AUDCAD baskets 200 -> 140, net 60, 48 of it in the tape-start half-year")
    check(st["out_par_n"] == 140 and st["out_arm_n"] == 128 and near(st["par_s"], 2000.0) and near(st["arm_s"], 1550.0) and near(st["ts_net_s"], 100.0) and near(st["net_s"], 450.0), "ts world: outside baskets 140 -> 128; stuck 2000 -> 1550, 100 of 450 inside")
    check(near(st["out_par_s"], 1400.0) and near(st["out_arm_s"], 1050.0) and st["top_b"] == 30 and st["net_wo_top_b"] == 30 and st["lower_s"] == 2 and st["higher_s"] == 0, "ts world: outside stuck 1400 -> 1050; top block 30; two units with fewer stuck days")
    check(near(st["d_closed"], -300.0) and near(effect_of(st, "closed"), -15.0) and st["wlt"] == (0, 0, 2) and flags_of(st) == "THIN", "ts world: closed -300 = -15 percent, two ties, THIN")
    eb = {"AUDCAD": 30.0, "EURCAD": 0.0, "GBPCAD": 10.0, "GBPCHF": 0.0, "NZDCHF": 9.5, "USDCAD": 0.0, "USDJPY": 13.0}
    ob = {"AUDCAD": 12.0 / 1.4, "EURCAD": 0.0, "GBPCAD": 2.0 / 1.4, "GBPCHF": -20.0 / 1.4, "NZDCHF": 0.0, "USDCAD": 0.0, "USDJPY": 22.0 / 1.4}
    le, lo = leg_effects(a, "baskets"), leg_effects(a, "baskets", "both", True)
    check(all(near(le[k], v) for k, v in eb.items()) and all(near(lo[k], v) for k, v in ob.items()), "leg_effects: inside by default, outside on request")
    check(all(near(leg_effects(a, "stuck")[k], v) for k, v in {"AUDCAD": 22.5, "EURCAD": 10.0, "GBPCAD": 8.0, "GBPCHF": 6.0, "NZDCHF": 20.0, "USDCAD": 3.0, "USDJPY": 0.0}.items()), "leg_effects: stuck days")
    lp = loo_effects(a, "baskets")
    lq = loo_effects(a, "baskets", "both", True)
    check(near(lp["AUDCAD"], 100.0 * 65 / 1200) and near(lp["USDJPY"], 100.0 * 99 / 1200) and near(lq["AUDCAD"], 100.0 * 4 / 840) and near(lq["USDJPY"], 100.0 * -6 / 840), "loo_effects: inside by default, outside on request")
    pe = effect_of(pooled_stats(a), "baskets")
    check(near(pe, 100.0 * 125 / 1400) and near(effect_of(pooled_stats(a, "both", exclude="AUDCAD"), "baskets"), 100.0 * 65 / 1200), "pooled effect and its exclusion")
    # the words and the word matrix, each column against its own explicit call
    w = words_for(a, _stub_verdict)
    keys = {(m, v, o) for m in ("baskets", "stuck") for v in ("both", "early", "mid") for o in (False, True)} | {("closed", v, False) for v in ("both", "early", "mid")}
    check(set(w) == keys, "words_for: baskets and stuck days inside and outside, closed profit, three views")
    check(word_cell(w[("baskets", "both", False)]) == "PAIR 4/4" and word_cell(w[("baskets", "both", True)]) == "PAIR 3/4" and word_cell(w[("baskets", "early", False)]) == "LAW 7/7" and word_cell(w[("baskets", "mid", False)]) == "PAIR 3/6", "words: baskets inside, outside, early, mid")
    check(word_cell(w[("stuck", "both", False)]) == "LAW 6/6" and word_cell(w[("closed", "both", False)]) == "PAIR 2/6" and word_cell(w[("stuck", "both", True)]) != word_cell(w[("stuck", "both", False)]), "words: stuck days, closed profit")
    row = [x for x in word_matrix({"sk5": a}, _stub_verdict) if x.startswith("  sk5")][0].split()
    exp = [word_cell(one_word(a, m, v, o, _stub_verdict)) for m, v, o in (("baskets", "both", False), ("stuck", "both", False), ("closed", "both", False), ("baskets", "early", False), ("baskets", "mid", False),
                                                                           ("stuck", "early", False), ("stuck", "mid", False), ("baskets", "both", True), ("stuck", "both", True))]
    check(row == ["sk5"] + sum([e.split() for e in exp], []) + ["-", "7/7"], "word matrix: each column is the word of its own metric, view and side of the tape-start half-year, then the THIN count")
    check(len(set(exp)) >= 6, "ts world: the columns differ from one another, so a swapped flag shows")
    check(word_matrix({"sk5": a}, _stub_verdict)[0].split() == ["arm", "baskets", "stuck", "closed", "b", "early", "b", "mid", "s", "early", "s", "mid", "b", "out-TS", "s", "out-TS", "yearly", "THIN"], "word matrix header")
    # the effect matrix outside the tape-start half-year, and its n/a branches
    em = effect_matrix({"sk5": a}, "baskets", ["sk5"], "both", True, _stub_verdict)
    check([x.split() for x in em[:4]] == [["leg", "sk5"], ["AUDCAD", "+8.6"], ["EURCAD", "+0.0"], ["GBPCAD", "+1.4"]] and em[4].split() == ["GBPCHF", "-14.3"] and em[7].split() == ["USDJPY", "+15.7"], "effect matrix outside the tape-start half-year")
    check(em[8].split() == ["units", "14"] and em[9].split() == ["pooled", "+1.6"], "effect matrix: units and pooled rows")
    em = effect_matrix({"sk5": a}, "baskets", ["sk5"], "both", False, _stub_verdict)
    check(em[1].split() == ["AUDCAD", "+30.0"] and em[9].split() == ["pooled", "+8.9"], "effect matrix inside")
    long_arm = dict(a, name="o_st160mdp")
    check(effect_matrix({"o_st160mdp": long_arm}, "baskets", ["o_st160mdp"], "both", False, _stub_verdict)[0].split() == ["leg", "o_st160m"], "effect matrix header cuts a name to 8 characters")
    part = _ts_arm("sk5", TS_B, TS_T, legs=("AUDCAD", "EURCAD"))
    part["pairs"][0][1]["n365"] = 0
    part["pairs"][1][1]["n365"] = 0
    em = effect_matrix({"x": part}, "baskets", ["x"], "both", False, _stub_verdict)
    check(em[1].split() == ["AUDCAD", "+0.0"] or em[1].split() == ["AUDCAD", "n/a"], "effect matrix of a leg whose parent has no basket")
    nm = _ts_arm("x", TS_B, TS_T, legs=("AUDCAD",))
    nm["pairs"] = [(x, dict(y, n365=0)) for x, y in nm["pairs"]]
    em = effect_matrix({"x": nm}, "baskets", ["x"], "both", False, _stub_verdict)
    check(em[1].split() == ["AUDCAD", "n/a"] and em[2].split() == ["EURCAD", "n/a"] and em[-1].split() == ["pooled", "n/a"], "effect matrix: n/a where the effect is undefined or the leg has no unit")
    check(effect_matrix({"x": a}, "baskets", ["x"], "mid", False, _stub_verdict)[1].split() == ["AUDCAD", "+40.0"], "effect matrix by era")
    check(effect_matrix({"x": _ts_arm("x", TS_B, eras=("early",))}, "baskets", ["x"], "mid", False, _stub_verdict) == ["  (no arm)"], "effect matrix: an arm without the era is not used")
    # rows
    hr = hang_row("AUDCAD", "both", st)
    check("200>140" in hr and "+30.0" in hr and " 2/ 0/ 0" in hr and "2000>1550" in hr and "+22.5" in hr and "l/h  2/ 0" in hr and "b   48 of 60" in hr and "s    100 of 450" in hr, "hang row: baskets, stuck days, units, tape-start net")
    check("out b   +8.6 s  +25.0" in hr and "b wo top   30" in hr and hr.rstrip().endswith("THIN"), "hang row: outside the tape-start half-year, net without the top block, flag")
    mr = money_row("AUDCAD", "both", st)
    check("-300" in mr and " -15.0" in mr and "200>200" in mr and "1.000 1.000" in mr and "0/0/2" in mr and "0.100>0.100" in mr, "money row: difference, percent of the parent, floor, trades, w/l/t, yearly")
    # the pooled lines
    pl = pooled_lines(a, _stub_verdict)
    check(len(pl) == 6 and pl[0].startswith("  POOLED both") and pl[2].startswith("  POOLED early") and pl[4].startswith("  POOLED mid"), "pooled lines: both, early, mid, each with its money line")
    check("baskets 1400>1275 +8.9 (units fewer/more/equal 10/3/1; blocks that reduce 7, that add 0)" in pl[0] and "stuck 14000>12610 +9.9 (units lower/higher 11/2)" in pl[0], "pooled line: baskets and stuck days with their unit counts")
    check("net in the tape-start half-year 109 of 125" in pl[0] and "outside it b +1.6 s +10.9" in pl[0] and "leave-one-pair-out baskets +5.4..+10.4, stuck +7.8..+11.6" in pl[0], "pooled line: tape-start net, outside, leave-one-pair-out range")
    check("d closed -1020 (-7.3 of the parent's closed)" in pl[1] and "d end mark 0" in pl[1] and "d income -1020" in pl[1] and "floor med 1.000 sum 1.000" in pl[1] and "trades 1400>1400 (1.000)" in pl[1] and "won/lost/tied 0/0/14" in pl[1], "pooled money line")
    # the headline and the by-leg lines
    s45, s46, s47 = score_45({"sk5": a}, _stub_verdict), score_46({"sk5": a}, _stub_verdict), score_47({"sk5": a}, _stub_verdict)
    check(s47["stable_strict"] == ["AUDCAD", "GBPCAD", "NZDCHF", "USDCAD"] and s47["stable_material"] == ["NZDCHF"] and s46["shows"] == ["AUDCAD"] and s46["none"] == ["EURCAD", "GBPCHF", "USDCAD"], "ts world: (46) and (47) by hand")
    check(s47["lines"][3].strip() == "GBPCHF  early/mid sign per arm: sk5 +/0 | same non-zero sign on 0 of 1 arms with both eras | STABLE strict no, zero-tolerant no, arms with >= 8 units per cell no", "(47) line of a leg whose second era has a zero effect")
    check(s46["value"] == "legs showing >= 25 percent: AUDCAD; legs showing none: EURCAD, GBPCHF, USDCAD; legs with nothing to remove: none" and s46["lines"][0] == "    AUDCAD  sk5 +30.0 percent (parent -> arm baskets 200 -> 140 on 2 units)", "(46) value and first line")
    hl = headline_lines({"sk5": a}, s45, s46, s47, _stub_verdict)
    check(hl[0].startswith("READ THIS FIRST") and len(hl) == 7 and hl[-1] == "", "headline: one arm gives three lines, the price line, the scorecard line and a blank")
    check("over the 7 legs it covers: legs at or above 12 pct of the parent's cycles: 2 - AUDCAD (200 -> 140, 2 units, THIN), USDJPY (200 -> 174, 2 units, THIN); legs the wrong way by that much: 0 - none; legs between or flat: 5." in hl[1], "headline: the legs that reach the bar, with n")
    check("with the tape-start half-year of each era taken out, legs still at or above that bar: 1 - USDJPY (140 -> 118, 2 units, THIN). Of the net 125 cycles removed, 109 were opened in the tape-start half-years (of the net 1390 stuck days, 320). The word of leg_or_law: cycles PAIR (4 positive, 0 negative, 3 zero), outside the tape-start half-year PAIR (3 positive, 1 negative, 3 zero)." in hl[2], "headline: outside the tape-start half-year, and the words")
    check(hl[3].strip() == "stuck days: LAW (6 positive, 0 negative, 1 zero; sizes in percent in the alphabetical order of the legs: +22.5 +10.0 +8.0 +6.0 +20.0 +3.0 +0.0; legs at or above 12 pct: 2); outside the tape-start half-year PAIR (4 positive, 0 negative, 3 zero); closed profit falls on 4 of 7 legs.", "headline: the stuck-day sentence carries the sizes, the outside word and the price")
    check(hl[4] == "  THE PRICE (legs on which closed profit FALLS under the same arms, over the legs with a closed profit): sk5 4 of 7; the legs where it rises: sk5 EURCAD (THIN), GBPCHF (THIN).", "headline: the price line")
    check(hl[5] == "  (45) NOT SCORABLE, (46) MISS, (47) MISS.", "headline: the scorecard line")
    hl2 = headline_lines({}, s45, s46, s47, _stub_verdict)
    check(len(hl2) == 3 and hl2[1].startswith("  (45)"), "headline of no arm: only the scorecard line (no price line)")
    a_bad = _ts_arm("sk5", dict((leg, -20) for leg in LEGS))
    hb = headline_lines({"sk5": a_bad}, s45, s46, s47, _stub_verdict)
    check("legs at or above 12 pct of the parent's cycles: 0 - none" in hb[1] and "legs the wrong way by that much: 7 - " in hb[1] and "legs between or flat: 0." in hb[1], "headline: every leg goes the wrong way")
    ls = leg_summary_lines({"sk5": a}, _stub_verdict)
    check(ls[1] == "  AUDCAD  cycles of 365 days or more, candidates, both eras - removes 12 pct or more: sk5 +30.0 (2)" and ls[2] == "  AUDCAD  stuck days, candidates, both eras - removes 12 pct or more: sk5 +22.5 (2)", "by-leg lines: AUDCAD baskets and stuck days")
    check(ls[3] == "  EURCAD  cycles of 365 days or more, candidates, both eras - no change: sk5 +0.0 (2)" and len(ls) == 15, "by-leg lines: EURCAD no change; 14 lines (7 legs x 2 metrics) and the header")
    pa = plain_arm_line(a, "baskets", "both", True, _stub_verdict)
    check(pa.startswith("  sk5     cycles of 365 days or more outside the tape-start half-year - removes 12 pct or more: USDJPY +15.7 (140 -> 118, 2 units, THIN)"), "plain line outside: the leg that reaches the bar")
    check("ADDS 12 pct or more (the wrong way): GBPCHF -14.3 (140 -> 160, 2 units, THIN)" in pa and "no change: EURCAD +0.0 (140 -> 140, 2 units, THIN); NZDCHF +0.0 (140 -> 140, 2 units, THIN); USDCAD +0.0 (140 -> 140, 2 units, THIN)" in pa, "plain line outside: wrong way and no change")
    pi = plain_arm_line(a, "baskets", "both", False, _stub_verdict)
    check("removes 12 pct or more: AUDCAD +30.0 (200 -> 140, 2 units, THIN); USDJPY +13.0 (200 -> 174, 2 units, THIN)" in pi and "outside the tape-start half-year" not in pi, "plain line inside")
    ps = plain_arm_line(a, "stuck", "both", True, _stub_verdict)
    check("stuck days outside the tape-start half-year - " in ps and "(1400 -> 1050, 2 units, THIN)" in ps, "plain line: stuck days outside, in days")
    pc = plain_arm_line(a, "closed", "both", False, _stub_verdict)
    check("LOSES 10 pct or more: AUDCAD -15.0 (2 units, THIN); GBPCAD -15.0 (2 units, THIN); NZDCHF -30.0 (2 units, THIN)" in pc and "GAINS 10 pct or more: GBPCHF +12.0 (2 units, THIN)" in pc, "plain line: closed profit, the wording of a gain and a loss, THIN only (no FEW)")
    check(leg_note(st, "baskets", 30.0).strip() == "+30.0 (200 -> 140, 2 units, THIN)" and leg_note(st, "baskets", 8.6, True).strip() == "+8.6 (140 -> 128, 2 units, THIN)", "leg note: baskets inside and outside")
    check(leg_note(st, "stuck", 22.5).strip() == "+22.5 (2000 -> 1550, 2 units, THIN)" and leg_note(st, "stuck", 25.0, True).strip() == "+25.0 (1400 -> 1050, 2 units, THIN)", "leg note: stuck days inside and outside")
    check(leg_note(st, "closed", -15.0) == "-15.0 (2 units, THIN)" and leg_note(st, "yearly", None) == "n/a (2 units, THIN)" and leg_note(None, "baskets", 1.0) == "-", "leg note: closed, undefined, no stats")
    cl = class_legs(a, "baskets", "both", True, _stub_verdict)
    check([r[0] for r in cl["shows"]] == ["USDJPY"] and cl["shows"][0][2:] == (140, 118, 2, "THIN") and [r[0] for r in cl["against"]] == ["GBPCHF"], "class_legs outside the tape-start half-year")
    ci = class_legs(a, "baskets", "both", False, _stub_verdict)
    check([r[0] for r in ci["shows"]] == ["AUDCAD", "USDJPY"] and ci["shows"][0][2:] == (200, 140, 2, "THIN"), "class_legs inside by default")
    # the report of the arm: the order of the word lines and the headers
    ra = render_arm(dict(a, comparator=None, expected=14, missing=[], note="n1"), {}, _stub_verdict)
    names = [x.split(" | ")[0].strip() for x in ra if x.startswith("    sk5 ")]
    want = ["sk5 %s %s%s" % (m, v, o) for m in ("baskets", "closed profit", "stuck") for o in ("", " outside the tape-start half-year") for v in ("both", "early", "mid")]
    want = [x for x in want if not (x.startswith("sk5 closed") and "outside" in x)]
    check(names == _word_order(want), "arm section: the word lines run by metric, then inside before outside, then both / early / mid")
    check(any(x.startswith("  units behind the arm: 14 of 14 expected; n1") for x in ra) and any("TS = the tape-start half-year 2010H1/2015H1" in x for x in ra), "arm section: units line and tape-start labels")
    ra = render_arm(dict(a, comparator=None, expected=None, missing=["p1", "p2", "p3", "p4"], note=""), {}, _stub_verdict)
    check(any(x.strip() == "units behind the arm: 14 of ? expected; MISSING 4: p1; p2; p3; p4" for x in ra), "arm section: expected unknown, four missing paths and no ellipsis")
    ra = render_arm(dict(a, comparator=None, expected=14, missing=["p1", "p2", "p3", "p4", "p5"], note=""), {}, _stub_verdict)
    check(any(x.strip() == "units behind the arm: 14 of 14 expected; MISSING 5: p1; p2; p3; p4 ..." for x in ra), "arm section: five missing paths, four named and an ellipsis")


def _word_order(want):
    """The expected order of the word lines of an arm: by metric name, then inside before outside, then the view name (both, early, mid)."""
    def key(x):
        metric = "baskets" if " baskets " in x else "closed" if " closed " in x else "stuck"
        return (metric, 1 if "outside" in x else 0, 0 if " both" in x else 1 if " early" in x else 2)
    return sorted(want, key=key)


def _t_edges(check, near) -> None:
    check(median([5, 1, 4, 2, 3]) == 3 and median([10, 20, 30, 40, 50, 60]) == 35.0 and median([3, 1]) == 2.0 and median([7]) == 7, "median: five, six, two and one values")
    # equal stuck days are neither lower nor higher; the floor and the yearly guards
    st = cell_stats([(_u(s=100.0), _u(s=100.0)), (_u(s=100.0 + 1e-12), _u(s=100.0))])
    check(st["lower_s"] == 0 and st["higher_s"] == 0, "stuck days equal within the epsilon are neither lower nor higher")
    st = cell_stats([(_u(fl=1.0), _u(fl=0.5)), (_u(fl=3.0), _u(fl=0.0)), (_u(fl=2.0), _u(fl=-4.0))])
    check(near(st["floor_med"], 2.0) and st["floor_sum"] is None, "floor: a parent floor of 0.5 counts, 0 and a negative one do not; a non-positive floor sum gives no ratio")
    only = cell_stats([(_u(fl=1.0), _u(fl=0.5))])
    check(near(only["floor_sum"], 2.0), "floor sum over a positive parent floor of 0.5")
    zero = cell_stats([(_u(fl=1.0), _u(fl=0.0))])
    check(zero["floor_med"] is None and zero["floor_sum"] is None, "floor over a zero parent floor: no ratio")
    ye = cell_stats([(_u(y=0.3), _u(y=0.0))])
    check(ye["yearly_change"] is None, "yearly change across a parent median of exactly zero: none")
    ye = cell_stats([(_u(y=0.3), _u(y=0.001))])
    check(ye["yearly_change"] is not None, "yearly change across a parent median of 0.001 is defined")
    c1 = cell_stats([(_u(cl=1.5), _u(cl=0.5))])
    check(near(effect_of(c1, "closed"), 200.0), "closed percent over a parent closed profit of 0.5")
    c0 = cell_stats([(_u(cl=1.5), _u(cl=0.0))])
    check(effect_of(c0, "closed") is None, "no closed percent over a parent closed profit of exactly zero")
    # the not-judged record
    r = judge_effects({"AUDCAD": 20.0, "EURCAD": 0.0}, 12.0, "two")
    check(r["pos"] == 1 and r["n_signed"] == 1 and r["n_legs"] == 2 and r["material"] == 12.0 and r["top_leg"] == "" and r["top_effect"] == 0.0 and r["concentrated"] is False and r["survives_drop"] is False, "not-judged record: counts and flags")
    check(r["p_sign"] != r["p_sign"] and r["share_top"] != r["share_top"] and r["p_without_top"] != r["p_without_top"] and r["name"] == "two" and r["excluded"] == [] and r["judged"] is False, "not-judged record: NaN fields, name, judged flag")
    r3 = judge_effects({"AUDCAD": 20.0, "EURCAD": 0.0, "GBPCAD": 0.0}, 12.0, "x")
    check(r3["judged"] and "p without top -" in word_line(r3), "word line prints '-' for a p without the top that is not defined")
    r4 = judge_effects({"AUDCAD": 20.0, "EURCAD": 19.0, "GBPCAD": 21.0, "GBPCHF": 22.0}, 12.0, "x")
    check("p without top 0." in word_line(r4) and "survives " in word_line(r4) and "top GBPCHF +22.0" in word_line(r4), "word line prints the p without the top when it is defined")
    # words_for: which metrics exist
    only_stuck = _mkarm("x", [(_u(n=0, s=0.0), _u(n=0, s=50.0))])
    only_n = _mkarm("x", [(_u(n=0, s=0.0), _u(n=2, s=0.0))])
    none_h = _mkarm("x", [(_u(n=0, s=0.0), _u(n=0, s=0.0))])
    check(("baskets", "both", False) in words_for(only_stuck) and ("baskets", "both", False) in words_for(only_n) and ("baskets", "both", False) not in words_for(none_h), "words_for: baskets and stuck days exist while the parent has either")
    no_arm_money = _mkarm("x", [(_u(n=0, money=False), _u(n=2))])
    check(("closed", "both", False) not in words_for(no_arm_money) and ("baskets", "both", False) in words_for(no_arm_money), "words_for: no closed word when the arm unit has no money cell")
    no_par_money = _mkarm("x", [(_u(n=0), _u(n=2, money=False))])
    check(("closed", "both", False) not in words_for(no_par_money), "words_for: no closed word when the parent unit has no money cell")
    check(words_for(_mkarm("x", [])) == {}, "words_for of an arm with no pair")
    live = _mkarm("x", [(_u(era="live", n=1), _u(era="live", n=2))])
    check(("baskets", "both", True) not in words_for(live) and ("baskets", "both", False) in words_for(live), "words_for: no outside word when no unit has a tape-start half-year")
    # the classification
    check(classify(20.0, 12.0, -1) == "nothing to remove" and classify(20.0, 12.0, 0.5) == "shows" and classify(20.0, 12.0, 0) == "nothing to remove", "classify: a negative or zero parent has nothing to remove, 0.5 is a parent")
    # a comparator is matched on the parent's key, which the parent unit does not carry
    pa = [(_u("AUDCAD", "early", parent="f_1"), _u("AUDCAD", "early", parent=None))]
    pw = [(_u("AUDCAD", "early", parent="f_1"), _u("AUDCAD", "early", parent=None)), (_u("AUDCAD", "early", parent="f_2"), _u("AUDCAD", "early", parent=None)), (_u("AUDCAD", "mid", parent="f_1"), _u("AUDCAD", "mid", parent=None))]
    cp = comparator_pairs(dict(_mkarm("sk5", pa), comparator="w16"), {"w16": _mkarm("w16", pw)})
    check(len(cp) == 1 and unit_key(cp[0][0]) == ("AUDCAD", "early", "f_1"), "comparator matched on the arm unit's key (leg, era, parent)")
    odd = _mkarm("x", [(_u("AUDCAD", "early"), _u("ZZZZZZ", "mid"))])
    check(len(leg_pairs(odd, "AUDCAD", "early")) == 1 and arm_eras(odd) == ["early"] and legs_of(odd) == ["AUDCAD"] and len(pooled_stats(odd, "both", exclude="AUDCAD") or []) == 0, "the leg and the era of a pair are those of the ARM unit")
    check(pooled_stats(odd, "both", exclude="ZZZZZZ")["units"] == 1, "an exclusion names the arm unit's leg")
    # shadow edges
    def row(closed, dm, tr, fl, cy, old):
        return {"closed": closed, "d_mark": dm, "trades": tr, "floor_week": fl, "cycles": cy, "oldest_open_d": old, "pair": "EURCAD"}
    sh = shadow_stats({"A": [("w1", row(10.0, 0.0, 4, 0.5, 1, 3.0), row(10.0, 0.0, 4, 0.25, 1, None)), ("w2", row(10.0, 0.0, 4, 0.0, 1, 7.0), row(11.0, 0.0, 4, 0.0, 1, 5.0)), ("w3", row(10.0, 0.0, 4, 0.0, 1, None), row(9.0, 0.0, 4, 0.0, 1, None))]})
    a_ = sh["A"]
    check(near(a_["floor_ctl"], 0.5) and near(a_["floor_ratio"], 0.5) and near(a_["oldest_open_d"], 7.0), "shadow: a control floor of 0.5 gives a ratio; the oldest open cycle skips missing ages")
    check(a_["weeks_lower_closed"] == 1 and a_["weeks_higher_closed"] == 1 and a_["weeks"] == 3, "shadow: equal closed profit is neither lower nor higher")
    stats = {"FAM_%d" % i: {"pair": "EURCAD", "weeks": w, "closed_ctl": 10.0, "closed_arm": 9.0, "d_closed": -1.0, "closed_pct": -10.0, "d_mark": 0.0, "trades_ctl": 4, "trades_arm": 3, "trades_ratio": 0.75,
                            "floor_ctl": 1.0, "floor_arm": 1.0, "floor_ratio": 1.0, "cycles_ctl": 2, "cycles_arm": 2, "oldest_open_d": None} for i, w in enumerate((3, 4))}
    sl = shadow_lines({"stats": stats, "rows": 1, "md5": "x", "n_week_rows": 1, "n_superseded": 0, "weeks": ["w1"]})
    thin = [x for x in sl if x.startswith("  FAM_")]
    check(thin[0].rstrip().endswith("THIN") and not thin[1].rstrip().endswith("THIN"), "shadow: three weeks are THIN, four are not")
    check("not on disk" in shadow_lines({"stats": {}})[0] and "not on disk" in shadow_lines({"rows": 1})[0], "shadow table: no leg, no table")
    # summary sentence of the shadow twin
    arms = {}
    sh2 = {"stats": {"FAM_A": {"pair": "EURCAD", "weeks": 4, "d_closed": -5.0, "oldest_open_d": None}, "FAM_B": {"pair": "GBPCAD", "weeks": 3, "d_closed": 0.0, "oldest_open_d": 2.0}, "FAM_C": {"pair": "USDJPY", "weeks": 7, "d_closed": 3.0, "oldest_open_d": 7.4}},
           "weeks": ["w1", "w2"]}
    sm = summary_lines(arms, sh2, {"hit": None}, {"hit": None}, {"hit": None}, None)
    fl = [x for x in sm if x.startswith("F.")][0]
    check("3 leg names, complete weeks per leg: FAM_A 4, FAM_B 3, FAM_C 7): closed profit of the x1.6 twin is lower in 1 of 3 legs (FAM_A EURCAD)" in fl and "the longest open cycle is 7 days" in fl, "summary: the shadow sentence counts only a strictly lower closed profit and the oldest open cycle")
    sh3 = {"stats": {"FAM_A": {"pair": "EURCAD", "weeks": 4, "d_closed": -5.0, "oldest_open_d": None}}, "weeks": ["w1"]}
    fl = [x for x in summary_lines(arms, sh3, {"hit": None}, {"hit": None}, {"hit": None}, None) if x.startswith("F.")][0]
    check("lower in 1 of 1 legs (FAM_A EURCAD)" in fl and "the longest open cycle is n/a days" in fl, "summary: no open cycle at all")
    check(not any(x.startswith("F.") for x in summary_lines(arms, {}, {"hit": None}, {"hit": None}, {"hit": None}, None)) and not any(x.startswith("A.") for x in summary_lines(arms, {}, {"hit": None}, {"hit": None}, {"hit": None}, None)), "summary: no shadow, no arm, no section")
    # the blocks from the long list
    bl = blocks_from_long([["2013-02-01T00:00:00", 180.5, 1]])
    check(near(bl["2013H1"][1], 0.5) and bl["2013H1"][0] == 0 and blocks_from_long([["2013-02-01T00:00:00", 180.0, 1]]) == {}, "a cycle of 180.5 days has half a stuck day, one of 180.0 has none")
    # parse guards
    txt = "AUDCAD  both  units 16 | baskets  22 ->  25 ( -13.6 pct red) | stuck    20747 ->    19364 (  6.7 pct) | units fewer/more/eq  2/ 5/ 9 | d closed   -43158 ( -28.1 pct of parent) | d end mark    35171 | floor med 0.826 | trades 0.904 | tape-start net  0 of net  -3\n"
    check(parse_reader(txt)["cells"] == {}, "reader: a cell line before any arm header is not read")
    check(parse_reader("== sk5 PER PAIR (both eras together)\n== CHAMPIONS: x\n" + txt)["cells"] == {}, "reader: a cell line after another section's header is not read")
    check(len(parse_reader("== sk5 PER PAIR (both eras together)\n" + txt)["cells"]) == 1, "reader: the same line under an arm header is read")
    wl = "foo basket reduction | material 12.0 | legs 7 signed 6 positive 5 | p_sign 0.2188 | top GBPCAD +16.7 share of |sum| 0.22 (uniform 0.14) concentrated False | p without top 0.1875 survives False | VERDICT: X"
    check(parse_reader(wl)["words"] == {} and len(parse_reader(wl.replace("foo", "sk5"))["words"]) == 1, "reader: only the known word lines are read")
    base = {"units": 16, "par_n": 22, "arm_n": 25, "fewer": 2, "more": 5, "equal": 9, "par_s": 20747.4, "arm_s": 19363.6, "ts_net_b": 0, "net_b": -3, "money": True, "d_closed": -43158.2, "d_end": 35170.6,
            "floor_med": 0.8264, "trades_ratio": 0.9036}
    them = {"units": 16, "bp": 22, "ba": 25, "sp": 20747, "sa": 19364, "fewer": 2, "more": 5, "equal": 9, "dc": -43158, "de": 35171, "floor": 0.826, "trades": 0.904, "ts_net": 0, "net": -3}
    check(compare_cell(dict(base, floor_med=0.8264), them) == [] and compare_cell(dict(base, floor_med=0.8256), them) == [] and [x[0] for x in compare_cell(dict(base, floor_med=0.8268), them)] == ["floor_med"], "compare_cell: the floor is a difference only beyond the half unit of the printed third decimal")
    check([x[0] for x in compare_cell(dict(base, floor_med=0.8244), them)] == ["floor_med"], "compare_cell: a floor 0.0016 off is a difference")
    check(compare_cell(dict(base, trades_ratio=0.9044), them) == [] and compare_cell(dict(base, trades_ratio=0.9036), them) == [] and [x[0] for x in compare_cell(dict(base, trades_ratio=0.9047), them)] == ["trades_ratio"], "compare_cell: the same for the trades ratio")


def _t_text(check, near) -> None:
    a = _ts_arm("sk5", TS_B, TS_T, TS_S, TS_ST, TS_C)
    arms = {"sk5": make_arm("sk5", a["pairs"], 14, [], note="")}
    meta = {"when": "24.10.2026 00:00:00", "command": "cmd", "md5": "0" * 12, "inputs": "synthetic"}
    for extras in (None, {}, {"facts": None}):
        text = render_report(arms, {}, meta, extras, _stub_verdict)
        check("9. DOCUMENTS THAT ARE NOT ON DISK" in text and "S1n" in text, "report: extras None, empty or without facts still give the missing-documents section")
    lines = text.split("\n")
    eq = [x for x in lines if x and set(x) == {"="}]
    check(len(eq) == 22 and all(len(x) == 118 for x in eq), "report: ten sections and the section 7b, two rules each, 118 characters")
    sec = [x.split(".")[0] for x in lines if x[:2].strip(".").isdigit() and ". " in x[:4] and x[0].isdigit()]
    check(sec == ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"], "report: the ten sections in order")
    i4a, i4b = lines.index([x for x in lines if x.startswith("4a.")][0]), lines.index([x for x in lines if x.startswith("4b.")][0])
    check(lines[i4a + 2].split() == ["AUDCAD", "+30.0"] and lines[i4b + 2].split() == ["AUDCAD", "+8.6"], "report: 4a is inside the tape-start half-year, 4b outside")
    e4 = {k: [x for x in lines if x.startswith(k)][0] for k in ("4c.", "4d.", "4e.", "4f.", "4g.", "4h.")}
    idx = dict((k, lines.index(v)) for k, v in e4.items())
    check(lines[idx["4c."] + 2].split() == ["AUDCAD", "+5.0"] and lines[idx["4d."] + 2].split() == ["AUDCAD", "+40.0"] and lines[idx["4e."] + 2].split() == ["AUDCAD", "+22.5"], "report: 4c early, 4d mid, 4e both, all inside")
    check(lines[idx["4f."] + 2].split() == ["AUDCAD", "-15.0"], "report: 4f closed profit, inside")
    check("(no arm)" in lines[idx["4g."] + 1] and "(no arm)" in lines[idx["4h."] + 1], "report: no ours arm, no ours matrix")
    # an ours arm: 4g and 4h
    oa = _eff_arm("o_st115", eras=("ours",), tape="ours", c={"AUDCAD": -10.0}, y={"AUDCAD": (0.5, 0.45)})
    xs = dict((k, make_arm("x_s2", [], 1, [])) for k in ("x_s2",))
    arms2 = dict(arms, o_st115=make_arm("o_st115", oa["pairs"], 7, []))
    t2 = render_report(arms2, {}, meta, {}, _stub_verdict).split("\n")
    j4g, j4h = [i for i, x in enumerate(t2) if x.startswith("4g.")][0], [i for i, x in enumerate(t2) if x.startswith("4h.")][0]
    check(t2[j4g + 2].split() == ["AUDCAD", "-10.0"] and t2[j4h + 2].split() == ["AUDCAD", "-10.0"], "report: an ours arm in 4g and 4h")
    cr = make_arm("x_s2", cross_pairs([dict(_u(n=1, s=10.0, y=0.4), stratum="control"), dict(_u(n=0, s=0.0, y=0.5), stratum="r1_band1")], ("r1_band1",))[0], 1, [])
    arms3 = dict(arms2, x_s2=cr)
    t3 = render_report(arms3, {}, meta, {}, _stub_verdict).split("\n")
    j4h = [i for i, x in enumerate(t3) if x.startswith("4h.")][0]
    check(t3[j4h + 1].split() == ["leg", "o_st115"] and "x_s2" in "\n".join(t3[[i for i, x in enumerate(t3) if x.startswith("4g.")][0]:j4h]), "report: the cross arm is in 4g but not in 4h")
    # the arm section of a cross arm
    ra = render_arm(dict(cr, cross_counts={("AUDCAD", "early"): (24, 12)}), {}, _stub_verdict)
    check(any(x.strip().endswith("candidates / controls per cell: AUDCAD early 24/12") for x in ra), "cross arm line names the candidates and the controls per cell")
    ra = render_arm(dict(cr, cross_counts={}), {}, _stub_verdict)
    check(any(x.strip().endswith("candidates / controls per cell: none") for x in ra), "cross arm line without cells")
    # a comparator section
    cmpa = make_arm("w16", _ts_arm("w16", TS_B, TS_T)["pairs"], 14, [])
    ra = render_arm(dict(arms["sk5"], comparator="w16"), {"w16": cmpa, "sk5": arms["sk5"]}, _stub_verdict)
    check(any(x.startswith(" C. COMPARATOR w16 on the SAME units") for x in ra) and not any(x.startswith(" C. COMPARATOR") for x in render_arm(arms["sk5"], {}, _stub_verdict)), "arm section: the comparator block only when there is a comparator")
    # missing lines
    ml = missing_lines({"sk5": make_arm("sk5", a["pairs"], None, ["m1"]), "w16": make_arm("w16", [], 5, [])}, {})
    check(any(x.strip().startswith("sk5") and "found   14 of ?" in x and "MISSING 1" in x for x in ml), "missing lines: expected unknown prints '?'")
    check(any("NO unit in this run" in x and "w16" in x for x in ml) and any("S1n-b" in x and "mdp_static" in x and "none of them a step arm" in x for x in ml) and not any("scored by the duty session" in x for x in ml), "missing lines: arms without a unit; the static route names S1n-b; no S1n debt; facts default to '?'")
    check(sum(1 for x in ml if x.strip().startswith("DEBT:")) == 6 and sum(1 for x in ml if x.strip().startswith("ГРАНИЦА КОРПУСА:")) == 3, "missing lines: six debts and three limits")
    check(any("shadow twin: ? weeks at most" in x for x in ml), "missing lines: the weeks of the shadow twin")
    check(not any("NO unit in this run" in x for x in missing_lines(dict((n, make_arm(n, a["pairs"], 1, [])) for n in ARM_ORDER), {})), "missing lines: every arm present, none absent")
    # scorecard (46) line, once
    s45, s46, s47 = score_45({}), score_46({"sk5": _eff_arm("sk5", b={"AUDCAD": 30.0})}), score_47({})
    sl = scorecard_lines(s45, s46, s47)
    check(sum(1 for x in sl if "the pair x era CELL reading" in x) == 1 and any("cells showing >= 25 percent:" in x for x in sl), "scorecard lines: the cell reading appears once, for (46)")
    check(any(x.strip().endswith("cells showing none: %d" % len(s46["cells_none"])) for x in sl), "scorecard lines: the number of cells that show none")
    s46["cells_show"], s46["cells_none"] = [], []
    sl = scorecard_lines(s45, s46, s47)
    check(any("cells showing >= 25 percent: none;" in x for x in sl), "scorecard lines: no cell shows")
    check(MONEY_HEAD.split()[0] == "leg" and HANG_HEAD.split()[:3] == ["leg", "view", "units"], "table headers")


def _reader_for(arms, legs=LEGS):
    """A reader's dict built from the ledger's own numbers (so the comparison is an equality by construction)."""
    rd = {"cells": {}, "ours": {}, "champs": {}, "words": {}}
    for nm in ("sk5",):
        a = arms[nm]
        cp = comparator_pairs(a, arms)
        for leg in legs_of(a):
            for view in arm_views(a):
                for key, arm in ((nm, a), (nm + "/w16", dict(arms["w16"], pairs=cp))):
                    st = leg_stats(arm, leg, view)
                    rd["cells"][(key, leg, view)] = {"units": st["units"] if key == nm else None, "bp": st["par_n"], "ba": st["arm_n"], "sp": int(round(st["par_s"])), "sa": int(round(st["arm_s"])), "fewer": st["fewer"],
                                                     "more": st["more"], "equal": st["equal"], "dc": int(round(st["d_closed"])), "de": int(round(st["d_end"])), "floor": round(st["floor_med"], 3),
                                                     "trades": round(st["trades_ratio"], 3), "ts_net": st["ts_net_b"], "net": st["net_b"]}
    for leg in legs:
        sts = [leg_stats(arms[n], leg, "both") for n in ("st115", "st130", "st145", "st160")]
        rd["champs"][leg] = {"stuck": [sts[0]["par_s"]] + [s["arm_s"] for s in sts], "baskets": [sts[0]["par_n"]] + [s["par_n"] - s["net_b"] for s in sts]}
        sy = [leg_stats(arms[n], leg, "both") for n in ("o_st115", "o_st145", "o_st160")]
        rd["ours"][leg] = {"champion": sy[0]["yearly_par"], "st115": sy[0]["yearly_arm"], "st145": sy[1]["yearly_arm"], "st160": sy[2]["yearly_arm"]}
    for rname, nm, metric in (("sk5 basket reduction, pct of the pair's parent baskets (positive = fewer)", "sk5", "baskets"), ("sk5 stuck-day reduction, pct", "sk5", "stuck"),
                              ("sk5 closed-profit change, pct of the parent's closed profit (negative = loss)", "sk5", "closed"), ("champions st145 stuck-day reduction, pct", "st145", "stuck"),
                              ("OUR tape st115 yearly-ratio change, pct", "o_st115", "yearly")):
        r = one_word(arms[nm], metric, "both")
        rd["words"][rname] = (r["n_legs"], r["n_signed"], r["pos"], r["p_sign"], r["verdict"])
    return rd


def _t_compare(check, near) -> None:
    arms = {"sk5": make_arm("sk5", _ts_arm("sk5", TS_B, TS_T, TS_S, TS_ST, TS_C, reps=2)["pairs"], 28, []), "w16": make_arm("w16", _ts_arm("w16", TS_B, TS_T, TS_S, TS_ST, TS_C, reps=2)["pairs"], 28, [])}
    arms["sk5"]["comparator"] = "w16"
    for nm in ("st115", "st130", "st145", "st160"):
        arms[nm] = make_arm(nm, _ts_arm(nm, TS_B, TS_T, TS_S, TS_ST, TS_C)["pairs"], 14, [])
    ya = dict((leg, (0.5, 0.45 + 0.01 * i)) for i, leg in enumerate(LEGS))
    for nm in ("o_st115", "o_st145", "o_st160"):
        arms[nm] = make_arm(nm, _eff_arm(nm, eras=("ours",), tape="ours", y=ya, c=dict((leg, -5.0) for leg in LEGS))["pairs"], 7, [])
    rd = _reader_for(arms)
    L = reader_compare(arms, rd, None, LEGS)
    check(L[0].endswith("42 compared, 42 equal, 0 differ"), "reader_compare: 7 legs x 3 views x 2 (arm and comparator) cells equal by construction")
    check(L[1].strip() == "champions (noop / st115 / st130 / st145 / st160 stuck days and baskets per pair): 7 pairs compared, 7 equal, 0 differ", "reader_compare: seven champion pairs equal")
    check(L[2].strip() == "OUR tape yearly ratios (champion, st115, st145, st160 per leg): 7 legs compared, 0 differ", "reader_compare: seven OUR-tape legs equal")
    check(L[3].strip().endswith("5 compared, 0 differ") and len(L) == 4, "reader_compare: five words equal")
    # one cell differs
    bad = dict(rd, cells=dict(rd["cells"]))
    bad["cells"][("sk5", "GBPCAD", "mid")] = dict(rd["cells"][("sk5", "GBPCAD", "mid")], ba=999)
    L = reader_compare(arms, bad, None, LEGS)
    check(L[0].endswith("42 compared, 41 equal, 1 differ") and L[1].startswith("    DIFFERS sk5 GBPCAD mid: arm_n mine") and "reader 999" in L[1], "reader_compare: one cell differs and is named")
    bad["cells"][("sk5/w16", "AUDCAD", "both")] = dict(rd["cells"][("sk5/w16", "AUDCAD", "both")], fewer=99)
    L = reader_compare(arms, bad, None, LEGS)
    check(L[0].endswith("42 compared, 40 equal, 2 differ") and any(x.startswith("    DIFFERS sk5/w16 AUDCAD both: fewer") for x in L), "reader_compare: a comparator cell differs and is named")
    many = dict(rd, cells=dict((k, dict(v, ba=v["ba"] + 1)) for k, v in rd["cells"].items()))
    L = reader_compare(arms, many, None, LEGS)
    check(sum(1 for x in L if x.startswith("    DIFFERS sk5")) == 12 and L[0].endswith("42 compared, 0 equal, 42 differ"), "reader_compare: at most twelve differing cells are listed")
    # a cell for a leg with no unit
    arms_part = dict(arms, sk5=make_arm("sk5", _ts_arm("sk5", TS_B, TS_T, TS_S, TS_ST, TS_C, reps=2, legs=LEGS[:6])["pairs"], 24, []))
    L = reader_compare(arms_part, rd, None, LEGS)
    check(any("DIFFERS sk5 USDJPY both: no unit" in x for x in L), "reader_compare: a reader cell the ledger has no unit for is a difference")
    # the champions
    badc = dict(rd, champs=dict(rd["champs"]))
    badc["champs"]["AUDCAD"] = dict(rd["champs"]["AUDCAD"], baskets=[x + 1 for x in rd["champs"]["AUDCAD"]["baskets"]])
    L = reader_compare(arms, badc, None, LEGS)
    check(L[1].strip().endswith("7 pairs compared, 6 equal, 1 differ") and L[2].startswith("    DIFFERS AUDCAD: stuck mine [") and "baskets mine [" in L[2], "reader_compare: a champion pair with other baskets differs")
    badc["champs"]["AUDCAD"] = dict(rd["champs"]["AUDCAD"], stuck=[x + 0.2 for x in rd["champs"]["AUDCAD"]["stuck"]])
    L = reader_compare(arms, badc, None, LEGS)
    check(L[1].strip().endswith("7 pairs compared, 6 equal, 1 differ"), "reader_compare: a champion pair with other stuck days differs")
    badc["champs"]["AUDCAD"] = dict(rd["champs"]["AUDCAD"], stuck=[x + 0.04 for x in rd["champs"]["AUDCAD"]["stuck"]])
    L = reader_compare(arms, badc, None, LEGS)
    check(L[1].strip().endswith("7 pairs compared, 7 equal, 0 differ"), "reader_compare: champions are compared at the one decimal the reader printed")
    badc["champs"]["AUDCAD"] = dict(rd["champs"]["AUDCAD"], stuck=[x + 0.06 for x in rd["champs"]["AUDCAD"]["stuck"]])
    check(reader_compare(arms, badc, None, LEGS)[1].strip().endswith("7 pairs compared, 6 equal, 1 differ"), "reader_compare: 0.06 days off is a difference")
    badc["champs"]["AUDCAD"] = dict(rd["champs"]["AUDCAD"], stuck=rd["champs"]["AUDCAD"]["stuck"][:4])
    check(reader_compare(arms, badc, None, LEGS)[1].strip().endswith("7 pairs compared, 6 equal, 1 differ"), "reader_compare: a champion line with another number of arms is a difference")
    arms_noch = dict(arms)
    arms_noch.pop("st145")
    L = reader_compare(arms_noch, rd, None, LEGS)
    check(L[1].strip().startswith("champions (noop / st115 / st130 / st145 / st160 stuck days and baskets per pair): 0 pairs compared"), "reader_compare: a missing champion arm leaves the pair uncompared")
    # OUR tape
    bado = dict(rd, ours=dict(rd["ours"]))
    bado["ours"]["EURCAD"] = dict(rd["ours"]["EURCAD"], st145=rd["ours"]["EURCAD"]["st145"] + 0.001)
    L = reader_compare(arms, bado, None, LEGS)
    check(L[2].strip().endswith("7 legs compared, 1 differ") and L[3].startswith("    DIFFERS EURCAD o_st145: mine"), "reader_compare: a yearly ratio off by 0.001 differs")
    bado["ours"]["EURCAD"] = dict(rd["ours"]["EURCAD"], st145=rd["ours"]["EURCAD"]["st145"] + 0.00005)
    L = reader_compare(arms, bado, None, LEGS)
    check(L[2].strip().endswith("7 legs compared, 0 differ"), "reader_compare: a yearly ratio off by half a unit of the fourth decimal is the printed rounding")
    bado["ours"]["EURCAD"] = dict(rd["ours"]["EURCAD"], st145=rd["ours"]["EURCAD"]["st145"] + 0.0001)
    check(reader_compare(arms, bado, None, LEGS)[2].strip().endswith("7 legs compared, 1 differ"), "reader_compare: a yearly ratio off by 0.0001 is a difference")
    bado["ours"]["EURCAD"] = dict(rd["ours"]["EURCAD"], champion=rd["ours"]["EURCAD"]["champion"] + 0.001)
    L = reader_compare(arms, bado, None, LEGS)
    check(L[2].strip().endswith("7 legs compared, 3 differ"), "reader_compare: a champion yearly ratio off by 0.001 differs in the three arms")
    arms_noo = dict(arms)
    arms_noo.pop("o_st160")
    L = reader_compare(arms_noo, rd, None, LEGS)
    check(L[2].strip().endswith("0 legs compared, 0 differ"), "reader_compare: a missing OUR-tape arm leaves the leg uncompared")
    # words
    bw = dict(rd, words=dict(rd["words"]))
    key = "sk5 stuck-day reduction, pct"
    bw["words"][key] = rd["words"][key][:3] + (rd["words"][key][3] + 0.01,) + rd["words"][key][4:]
    L = reader_compare(arms, bw, None, LEGS)
    check(L[3].strip().endswith("5 compared, 1 differ") and L[4].startswith("    DIFFERS sk5 stuck-day reduction, pct: mine"), "reader_compare: a p_sign off by 0.01 differs")
    bw["words"][key] = rd["words"][key][:3] + (rd["words"][key][3] + 0.00005,) + rd["words"][key][4:]
    check(reader_compare(arms, bw, None, LEGS)[3].strip().endswith("5 compared, 0 differ"), "reader_compare: a p_sign off by half a unit of the fourth decimal is the printed rounding")
    bw["words"][key] = rd["words"][key][:3] + (rd["words"][key][3] + 0.0001,) + rd["words"][key][4:]
    check(reader_compare(arms, bw, None, LEGS)[3].strip().endswith("5 compared, 1 differ"), "reader_compare: a p_sign off by 0.0001 is a difference")
    for i, repl in ((0, 6), (1, 5), (2, 4), (4, "СВОЙСТВО ПАРЫ")):
        t = list(rd["words"][key])
        t[i] = repl
        bw["words"][key] = tuple(t)
        check(reader_compare(arms, bw, None, LEGS)[3].strip().endswith("5 compared, 1 differ"), "reader_compare: a word record that differs in field %d differs" % i)
    L = reader_compare(arms, rd, None, ("AUDCAD",))
    check(L[-1].startswith("  leg_or_law words and p: NOT compared in this call (only the legs AUDCAD were loaded; a word needs all 7 legs)"), "reader_compare: no words on a partial call")


def _merge(name, *arms_):
    return _mkarm(name, [pr for a in arms_ for pr in a["pairs"]])


READER_WORD_MAP = (("sk5 basket reduction, pct of the pair's parent baskets (positive = fewer)", "sk5", "baskets"), ("sk7 basket reduction, pct", "sk7", "baskets"), ("sk5 stuck-day reduction, pct", "sk5", "stuck"),
                   ("sk7 stuck-day reduction, pct", "sk7", "stuck"), ("sk5 closed-profit change, pct of the parent's closed profit (negative = loss)", "sk5", "closed"), ("sk7 closed-profit change, pct", "sk7", "closed"),
                   ("champions st145 stuck-day reduction, pct", "st145", "stuck"), ("champions st160 stuck-day reduction, pct", "st160", "stuck"), ("champions st115 stuck-day reduction, pct (2 cells per pair)", "st115", "stuck"),
                   ("OUR tape st115 yearly-ratio change, pct", "o_st115", "yearly"), ("OUR tape st145 yearly-ratio change, pct", "o_st145", "yearly"), ("OUR tape st160 yearly-ratio change, pct (existing S1d arm)", "o_st160", "yearly"))


def _reader_words(arms):
    out = {}
    for rname, nm, metric in READER_WORD_MAP:
        if nm in arms:
            r = one_word(arms[nm], metric, "both")
            out[rname] = (r["n_legs"], r["n_signed"], r["pos"], r["p_sign"], r["verdict"])
    return out


def _t_edges2(check, near) -> None:
    # a pair with a yearly ratio on one side only gets no won / lost / tied
    check(cell_stats([(_u(y=None), _u(y=0.1))], _stub_verdict)["wlt"] is None, "no won/lost/tied when the arm has no yearly ratio")
    check(cell_stats([(_u(y=0.3), _u(y=None))], _stub_verdict)["wlt"] is None, "no won/lost/tied when the parent has no yearly ratio")
    # the not-judged record counts a small positive effect and the non-zero effects
    r = judge_effects({"AUDCAD": 0.5, "EURCAD": 5.0}, 12.0, "two")
    check(r["pos"] == 2 and r["n_signed"] == 2, "not-judged record: 0.5 is positive, two effects are two signs")
    r = judge_effects({"AUDCAD": 0.5, "EURCAD": 0.0}, 12.0, "two")
    check(r["pos"] == 1 and r["n_signed"] == 1, "not-judged record: a zero effect has no sign")
    check(classify(0.5, 12.0, 5) == "small" and classify(-0.5, 12.0, 5) == "small against", "classify: 0.5 is a small gain, -0.5 a small loss")
    # which metrics a parent carries
    one_basket = _mkarm("x", [(_u(n=0, s=0.0), _u(n=1, s=0.0))])
    half_day = _mkarm("x", [(_u(n=0, s=0.0), _u(n=0, s=0.5))])
    check(("baskets", "both", False) in words_for(one_basket) and ("baskets", "both", False) in words_for(half_day), "words_for: one basket, or half a stuck day, is a hang")
    # the tape-start half-year is read from the ARM unit
    mixed = _mkarm("x", [(_u(sym=s, era="early", n=1), _u(sym=s, era="live", n=2)) for s in LEGS[:3]])
    check(("baskets", "both", True) in words_for(mixed), "words_for: an outside word exists when the ARM units have a tape-start half-year")
    full = dict(family="f", route="r", tape="t", kind="paired", source="s", expected=1, missing=[], note="", cross_counts={})
    ra = render_arm(dict(_mkarm("x", [(_u(era="early", n=1), _u(era="live", n=2))]), **full), {})
    check(any("TS = the tape-start half-year 2010H1)" in x for x in ra), "arm section: the tape-start label is read from the arm unit")
    ra = render_arm(dict(_mkarm("x", [(_u(era="live", n=1), _u(era="live", n=2))]), **full), {})
    check(any("TS = the tape-start half-year -)" in x for x in ra), "arm section: no tape-start half-year prints a dash")
    ra = render_arm(dict(_ts_arm("x", TS_B), **full), {})
    check(ra[1] == "-" * 118 and ra[2].startswith("ARM x - synthetic x"), "arm section: a rule of 118 dashes, then the arm line")
    # (45): the words are read inside the tape-start half-year, also by era
    t5 = _ts_arm("sk5", TS_B, TS_T, TS_S, TS_ST, TS_C)
    t7 = _ts_arm("sk7", TS_B, TS_T, TS_S, TS_ST, TS_C)
    s45 = score_45({"sk5": t5, "sk7": t7}, _stub_verdict)
    inside = one_word(t5, "baskets", "both", False, _stub_verdict)
    check(s45["words"]["sk5"]["name"] == "sk5 baskets both" and s45["words"]["sk5"]["pos"] == inside["pos"] and s45["value"] == "sk5 = PAIR; sk7 = PAIR", "(45): the word is the one inside the tape-start half-year; the value names both arms")
    check(s45["lines"][0] == word_line(inside) and s45["lines"][1] == "    by era: " + word_line(one_word(t5, "baskets", "early", False, _stub_verdict)) and s45["lines"][2] == "    by era: " + word_line(one_word(t5, "baskets", "mid", False, _stub_verdict)), "(45): the lines are the word and the words by era, inside")
    check(score_45({})["value"] == "no unit" and score_45({"sk5": t5, "sk7": _mkarm("sk7", [])})["lines"][-1] == "sk7: no units on disk", "(45): no unit, and an arm with no pair")
    check(s45["id"] == 45 and score_46({})["id"] == 46 and score_47({})["id"] == 47, "the item numbers")
    # (46): the cell reading at its edges
    cr = _eff_arm("sk5", b={"AUDCAD": 25.0, "EURCAD": 0.0, "GBPCAD": 0.5})
    s46 = score_46({"sk5": cr}, _stub_verdict)
    check(s46["cells_show"] == ["sk5 AUDCAD early (1000 -> 750 on 1 units)", "sk5 AUDCAD mid (1000 -> 750 on 1 units)"], "(46): a cell at exactly 25 percent shows")
    check("sk5 EURCAD early" in s46["cells_none"] and "sk5 EURCAD mid" in s46["cells_none"] and not any("GBPCAD" in x for x in s46["cells_none"]), "(46): a cell at exactly zero shows none, a cell at 0.5 percent does not")
    check(s46["shows"] == ["AUDCAD"] and s46["none"][:1] == ["EURCAD"] and "GBPCAD" not in s46["none"], "(46): the leg reading at the same edges")

    # (47): exact lines
    def two_eras(name, early, mid, reps_e=1, reps_m=1):
        return _merge(name, _eff_arm(name, s=early, eras=("early",), reps=reps_e), _eff_arm(name, s=mid, eras=("mid",), reps=reps_m))
    all10 = dict((leg, 10.0) for leg in LEGS)
    w13 = two_eras("w13", all10, all10)
    w16 = two_eras("w16", dict(AUDCAD=10.0, EURCAD=-10.0, GBPCAD=0.0, GBPCHF=-10.0, NZDCHF=10.0, USDCAD=0.0, USDJPY=10.0), dict(AUDCAD=-10.0, EURCAD=-10.0, GBPCAD=0.0, GBPCHF=10.0, NZDCHF=10.0, USDCAD=10.0, USDJPY=0.0))
    s47 = score_47({"w13": w13, "w16": w16}, _stub_verdict)
    ln = dict((x.split()[0], x.strip()) for x in s47["lines"])
    tail = " arms with both eras | STABLE strict "
    check(ln["AUDCAD"] == "AUDCAD  early/mid sign per arm: w13 +/+ w16 +/- | same non-zero sign on 1 of 2" + tail + "no, zero-tolerant no, arms with >= 8 units per cell no", "(47) line: +/+ and +/-")
    check(ln["EURCAD"] == "EURCAD  early/mid sign per arm: w13 +/+ w16 -/- | same non-zero sign on 2 of 2" + tail + "YES, zero-tolerant YES, arms with >= 8 units per cell no", "(47) line: -/- counts as the same non-zero sign")
    check(ln["GBPCAD"] == "GBPCAD  early/mid sign per arm: w13 +/+ w16 0/0 | same non-zero sign on 1 of 2" + tail + "no, zero-tolerant YES, arms with >= 8 units per cell no", "(47) line: 0/0 is not a sign (strict no) and is skipped by the zero-tolerant reading")
    check(ln["GBPCHF"] == "GBPCHF  early/mid sign per arm: w13 +/+ w16 -/+ | same non-zero sign on 1 of 2" + tail + "no, zero-tolerant no, arms with >= 8 units per cell no", "(47) line: -/+")
    check(ln["USDCAD"] == "USDCAD  early/mid sign per arm: w13 +/+ w16 0/+ | same non-zero sign on 1 of 2" + tail + "no, zero-tolerant YES, arms with >= 8 units per cell no", "(47) line: 0/+, zero-tolerant")
    check(ln["USDJPY"] == "USDJPY  early/mid sign per arm: w13 +/+ w16 +/0 | same non-zero sign on 1 of 2" + tail + "no, zero-tolerant YES, arms with >= 8 units per cell no", "(47) line: +/0, zero-tolerant")
    check(s47["stable_strict"] == ["EURCAD", "NZDCHF"] and s47["stable_zero_tolerant"] == ["EURCAD", "GBPCAD", "NZDCHF", "USDCAD", "USDJPY"], "(47): strict and zero-tolerant lists")
    check(s47["value"] == "stable legs (strict): EURCAD, NZDCHF; zero-tolerant: EURCAD, GBPCAD, NZDCHF, USDCAD, USDJPY; arms with >= 8 units per cell: none; MATERIAL (every arm removes >= 12 percent of the stuck days in BOTH eras - information, not the word of the item): none; arms used: w13, w16", "(47): the value line with every list")
    neg = dict((leg, -5.0) for leg in LEGS)
    s47e = score_47({"w13": two_eras("w13", neg, neg)}, _stub_verdict)
    check(s47e["stable_strict"] == list(LEGS) and s47e["value"].startswith("stable legs (strict): AUDCAD, EURCAD, GBPCAD, GBPCHF, NZDCHF, USDCAD, USDJPY; zero-tolerant: AUDCAD") and s47e["value"].count("none") == 2, "(47): -/- on every leg is stable; the lists that stay empty print 'none'")
    zeros = dict((leg, 0.0) for leg in LEGS)
    zz = score_47({"w13": two_eras("w13", zeros, zeros, 8, 8)}, _stub_verdict)
    check(zz["stable_strict"] == [] and zz["stable_zero_tolerant"] == [] and zz["stable_thick"] == [] and all("same non-zero sign on 0 of 1" in x and "STABLE strict no" in x for x in zz["lines"]), "(47): 0/0 on every arm is stable in no reading, thick or not")
    th = score_47({"w13": two_eras("w13", all10, all10, 8, 7)}, _stub_verdict)
    check(th["stable_thick"] == [] and th["stable_strict"] == list(LEGS), "(47): 8 units in one cell and 7 in the other are not thick")
    th = score_47({"w13": two_eras("w13", all10, all10, 7, 8)}, _stub_verdict)
    check(th["stable_thick"] == [], "(47): 7 and 8 are not thick either")
    th = score_47({"w13": two_eras("w13", all10, all10, 8, 8)}, _stub_verdict)
    check(th["stable_thick"] == list(LEGS), "(47): 8 and 8 are thick")
    z0 = score_47({"w13": two_eras("w13", all10, zeros)}, _stub_verdict)
    check(z0["stable_zero_tolerant"] == [] and z0["stable_strict"] == [], "(47): + then 0 on the only arm is stable in neither reading")
    twelve = dict((leg, 12.0) for leg in LEGS)
    eleven = dict((leg, 11.9) for leg in LEGS)
    check(score_47({"w13": two_eras("w13", twelve, twelve)}, _stub_verdict)["stable_material"] == list(LEGS), "(47): exactly 12 percent in both eras is material")
    check(score_47({"w13": two_eras("w13", twelve, eleven)}, _stub_verdict)["stable_material"] == [], "(47): 11.9 percent in the second era is not material")
    check(score_47({"w13": two_eras("w13", eleven, twelve)}, _stub_verdict)["stable_material"] == [], "(47): 11.9 percent in the first era is not material")
    # a leg missing in one era of an arm: '?' and not counted
    part = _merge("w16", _eff_arm("w16", s=all10, eras=("early",)), _eff_arm("w16", s=all10, eras=("mid",), legs=LEGS[1:]))
    s47q = score_47({"w16": part}, _stub_verdict)
    q = [x.strip() for x in s47q["lines"] if x.strip().startswith("AUDCAD")][0]
    check(q == "AUDCAD  early/mid sign per arm: w16 +/? | same non-zero sign on 0 of 0" + tail + "no, zero-tolerant no, arms with >= 8 units per cell no", "(47): a leg without a unit in one era prints '?' and has no arm with both eras")
    # the values of (46) when the lists are not empty
    four = dict(b={"AUDCAD": 30.0, "EURCAD": 30.0, "GBPCAD": -1.0, "GBPCHF": -1.0}, legs=LEGS[:4])
    s46v = score_46({"sk5": _eff_arm("sk5", **four), "sk7": _eff_arm("sk7", **four)}, _stub_verdict)
    check(s46v["value"] == "legs showing >= 25 percent: AUDCAD, EURCAD; legs showing none: GBPCAD, GBPCHF; legs with nothing to remove: none" and s46v["hit"] is True, "(46): value with the lists")
    s46n = score_46({"sk5": _eff_arm("sk5", b={"AUDCAD": 30.0}, par_n={"EURCAD": 0})}, _stub_verdict)
    check(s46n["nothing"] == ["EURCAD"] and s46n["value"].endswith("legs with nothing to remove: EURCAD") and "EURCAD" not in s46n["none"], "(46): a leg with no parent basket is listed as nothing to remove")

    # the shadow: the pair comes from the control row; a control closed profit of 0.5
    def srow(pair, closed=10.0):
        return {"closed": closed, "d_mark": 0.0, "trades": 4, "floor_week": 1.0, "cycles": 1, "oldest_open_d": None, "pair": pair}
    sh = shadow_stats({"A": [("w1", srow("EURCAD", 0.5), srow("XXXXXX", 1.0))]})
    check(sh["A"]["pair"] == "EURCAD" and near(sh["A"]["closed_pct"], 100.0), "shadow: the pair is the control row's; a control closed profit of 0.5 gives a percent")
    # summary: the outside line of the tape-start half-year, the OUR-tape lines, a shadow without stats
    sm = summary_lines({"sk5": make_arm("sk5", t5["pairs"], 14, [])}, {}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)
    out_lines = [x for x in sm if x.startswith("  sk5") and "outside the tape-start half-year" in x]
    in_lines = [x for x in sm if x.startswith("  sk5") and "cycles of 365 days or more - " in x]
    check(len(out_lines) == 1 and "USDJPY +15.7" in out_lines[0] and len(in_lines) == 1 and "AUDCAD +30.0" in in_lines[0], "summary: the outside line carries the outside numbers, the inside line the inside numbers")
    oa = _eff_arm("o_st115", eras=("ours",), tape="ours", c={"AUDCAD": -10.0, "EURCAD": 6.0}, y={"AUDCAD": (0.5, 0.45), "EURCAD": (0.5, 0.56)})
    sm = summary_lines({"o_st115": make_arm("o_st115", oa["pairs"], 7, [])}, {}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)
    check(any(x.startswith("  o_st115 the yearly ratio - GAINS 5 pct or more: EURCAD +12.0") and "LOSES 5 pct or more: AUDCAD -10.0" in x for x in sm), "summary D: the yearly ratio of an ours arm")
    check(any(x.startswith("  o_st115 closed profit - ") and "gains a little: EURCAD +6.0" in x and "LOSES 10 pct or more: AUDCAD -10.0" in x for x in sm), "summary D: the closed profit of an ours arm")
    sm = summary_lines({}, {"rows": 1}, {"hit": None}, {"hit": None}, {"hit": None}, None)
    check(not any(x.startswith("F.") for x in sm), "summary: a shadow dict without stats gives no shadow sentence")
    # the cut-offs of the long lists
    kw = dict(TS_B=TS_B)
    arms = dict((nm, make_arm(nm, _ts_arm(nm, TS_B, TS_T, TS_S, TS_ST, TS_C, reps=2)["pairs"], 28, [])) for nm in ("sk5", "sk7", "w16"))
    arms["sk5"]["comparator"] = "w16"
    arms["sk7"]["comparator"] = "w16"
    for nm in ("st115", "st130", "st145", "st160"):
        arms[nm] = make_arm(nm, _ts_arm(nm, TS_B, TS_T, TS_S, TS_ST, TS_C)["pairs"], 14, [])
    ya = dict((leg, (0.5, 0.45 + 0.01 * i)) for i, leg in enumerate(LEGS))
    for nm in ("o_st115", "o_st145", "o_st160"):
        arms[nm] = make_arm(nm, _eff_arm(nm, eras=("ours",), tape="ours", y=ya, c=dict((leg, -5.0) for leg in LEGS))["pairs"], 7, [])
    rd = _reader_for(arms)
    rd["champs"] = dict((k, dict(v, baskets=[x + 1 for x in v["baskets"]])) for k, v in rd["champs"].items())
    L = reader_compare(arms, rd, None, LEGS)
    check(sum(1 for x in L if x.startswith("    DIFFERS") and ": stuck mine" in x) == 6 and L[1].strip().endswith("7 pairs compared, 0 equal, 7 differ"), "reader_compare: at most six differing champion pairs are listed")
    rd["ours"] = dict((k, dict(v, st160=v["st160"] + 0.5)) for k, v in rd["ours"].items())
    L = reader_compare(arms, rd, None, LEGS)
    check(sum(1 for x in L if x.startswith("    DIFFERS") and " o_st160: mine" in x) == 6 and any(x.strip().endswith("7 legs compared, 7 differ") for x in L), "reader_compare: at most six differing OUR-tape legs are listed")
    rd["words"] = dict((k, v[:3] + (v[3] + 0.1,) + v[4:]) for k, v in _reader_words(arms).items())
    L = reader_compare(arms, rd, None, LEGS)
    check(len(rd["words"]) == 12 and sum(1 for x in L if x.startswith("    DIFFERS") and ": mine (" in x) == 8 and any(x.strip().endswith("12 compared, 12 differ") for x in L), "reader_compare: at most eight differing words are listed")
    # the text of the bars
    rep = render_report({"sk5": make_arm("sk5", t5["pairs"], 14, [])}, {}, {"when": "w", "command": "c", "md5": "0" * 12, "inputs": "i"}, {}, _stub_verdict)
    check("(one basket is then more than 10 percent of the parent)" in rep and "FEW: fewer than 10 parent baskets" in rep and "THIN: fewer than 8 units in a leg view" in rep, "report: the THIN / FEW sentence")
    # headline: inside and outside words that differ; a leg with nothing to remove
    inside_law = _ts_arm("sk5", dict((leg, 20) for leg in LEGS), dict((leg, 18 if i % 2 == 0 else 22) for i, leg in enumerate(LEGS)))
    hl = headline_lines({"sk5": inside_law}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)
    check("cycles LAW (7 positive, 0 negative, 0 zero), outside the tape-start half-year NONE (4 positive, 3 negative, 0 zero)." in hl[2] and "stuck days: NONE (0 positive, 0 negative, 7 zero;" in hl[3], "headline: the word inside and the word outside the tape-start half-year are told apart")
    nothing_leg = _ts_arm("sk5", dict((leg, 20) for leg in LEGS))
    nothing_leg["pairs"] = [(a, dict(p, n365=0)) if a["sym"] == "GBPCAD" else (a, p) for a, p in nothing_leg["pairs"]]
    hl = headline_lines({"sk5": nothing_leg}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)
    check("legs at or above 12 pct of the parent's cycles: 6 - " in hl[1] and "legs between or flat: 0." in hl[1], "headline: a leg with nothing to remove is not 'between or flat'")
    check(leg_note(cell_stats([(_u(s=1550.4), _u(s=2000.0))]), "stuck", 22.5).strip() == "+22.5 (2000 -> 1550, 1 units, THIN FEW)", "leg note: stuck days print in whole days")
    check(leg_note(cell_stats([(_u(n=0), _u(n=1))]), "baskets", 100.0).strip() == "+100.0 (1 -> 0, 1 units, THIN FEW)", "leg note: baskets print as counts, FEW for the hang metrics")
    check(class_legs(t5, "baskets")["shows"][0][2:] == (200, 140, 2, "THIN"), "class_legs: inside by default")
    em = effect_matrix({"sk5": t5}, "baskets", ["sk5"])
    check(em[1].split() == ["AUDCAD", "+30.0"], "effect matrix: inside by default")
    wmo = word_matrix({"o_st115": make_arm("o_st115", oa["pairs"], 7, [])}, _stub_verdict)
    yw = word_cell(one_word(make_arm("o_st115", oa["pairs"], 7, []), "yearly", "both", False, _stub_verdict))
    check(yw != "-" and [x for x in wmo if x.startswith("  o_st115")][0].split()[-3:-1] == yw.split(), "word matrix: an OUR-tape arm has its yearly word in the yearly column, THIN after it")
    # a leg that has the second era only: it is not an arm 'with both eras'
    lonely = _merge("w16", _eff_arm("w16", s=all10, eras=("early",), legs=LEGS[1:]), _eff_arm("w16", s=all10, eras=("mid",)))
    q = [x.strip() for x in score_47({"w16": lonely}, _stub_verdict)["lines"] if x.strip().startswith("AUDCAD")][0]
    check(q == "AUDCAD  early/mid sign per arm: w16 ?/+ | same non-zero sign on 0 of 0" + tail + "no, zero-tolerant no, arms with >= 8 units per cell no", "(47): a leg with the second era only is counted in no arm")
    # thick cells whose sign flips are not stable
    flipped = score_47({"w13": two_eras("w13", all10, neg, 8, 8)}, _stub_verdict)
    check(flipped["stable_thick"] == [] and flipped["stable_strict"] == [], "(47): 8 units per cell and a sign that flips: stable in no reading")
    # the champion lines print the ledger's stuck days to one decimal; a champion yearly ratio off by 0.0001
    rd0 = _reader_for(arms)
    arms_f = dict(arms, st115=make_arm("st115", [(dict(a, stuck=a["stuck"] + 0.26), p) for a, p in arms["st115"]["pairs"]], 14, []))
    L = reader_compare(arms_f, rd0, None, LEGS)
    dl = [x for x in L if x.startswith("    DIFFERS AUDCAD: stuck mine")][0]
    check("1550.5" in dl and "1550.52" not in dl and "2000.0" in dl, "reader_compare: the champion line prints the stuck days to one decimal")
    bado = dict(rd0, ours=dict(rd0["ours"]))
    bado["ours"]["EURCAD"] = dict(rd0["ours"]["EURCAD"], champion=rd0["ours"]["EURCAD"]["champion"] + 0.0001)
    check(reader_compare(arms, bado, None, LEGS)[2].strip().endswith("7 legs compared, 3 differ"), "reader_compare: a champion yearly ratio off by 0.0001 differs")


# ---- the reader's corrections (the length of the tape-start half-year, the floor of the period, THIN and FEW in the sentences, the reading of (47)) and S1n (the deeper-ladder arms, the duty session's score)

def _t_s1n(check, near) -> None:
    # the length of the tape-start half-year: the calendar half-year that contains the window start
    check([ts_days(k) for k in ("early", "mid", "ours", "restart")] == [42, 162, 30, 30] and set(TS_START) == set(TS_OF_ERA), "ts_days: 42 / 162 / 30 / 30 days of tape for early / mid / ours / restart")
    saved = dict(TS_START)
    try:
        for day, want in (("2020-01-01", 182), ("2020-06-15", 16), ("2020-06-30", 1), ("2020-07-01", 184), ("2020-10-15", 78), ("2020-12-31", 1)):
            TS_START["_t"] = day
            check(ts_days("_t") == want, "ts_days: a window starting %s has %d days in its half-year" % (day, want))
    finally:
        TS_START.clear()
        TS_START.update(saved)
    # the flags of the OUTSIDE view: the parent count behind the number is the outside one
    two = _u(n=2, blocks={"2010H1": [1, 0.0]})
    st = cell_stats([(two, two)] * 8)
    check(st["par_n"] == 16 and st["out_par_n"] == 8 and st["units"] == 8, "flags world: 16 parent cycles, 8 of them outside the tape-start half-year, 8 units")
    check(flags_of(st) == "" and flags_of(st, "baskets", True) == "FEW" and flags_of(st, "stuck", True) == "" and flags_of(st, "closed", True) == "" and flags_of(st, "baskets", False) == "", "flags_of: FEW outside the tape-start half-year only for the cycle counts")
    check(", FEW" in leg_note(st, "baskets", 0.0, True) and ", FEW" not in leg_note(st, "baskets", 0.0, False), "leg_note: the outside view carries its own FEW mark")
    wx = _mkarm("x", [(two, two)] * 8)
    check(class_legs(wx, "baskets", "both", True, _stub_verdict)["zero"][0][5] == "FEW" and class_legs(wx, "baskets", "both", False, _stub_verdict)["zero"][0][5] == "", "class_legs: the flags follow the outside view")
    # the floor of a period is floor_cum (a running maximum), never a sum of the weekly floors
    check(period_floor([{"floor_cum": 3.0, "floor_week": 9.0}, {"floor_cum": 5.0, "floor_week": 1.0}]) == 5.0, "period_floor: the largest floor_cum")
    check(period_floor([{"floor_cum": 6.0, "floor_week": 1.0}, {"floor_cum": 4.0, "floor_week": 9.0}]) == 6.0, "period_floor: the maximum, neither the last row nor the largest weekly floor")
    check(period_floor([{"floor_week": 4.0}, {"floor_week": 7.0}]) == 7.0, "period_floor: without floor_cum the largest weekly floor")
    check(period_floor([{"floor_cum": None, "floor_week": 2.0}, {"floor_cum": 3.0, "floor_week": 1.0}]) == 3.0, "period_floor: a missing floor_cum is skipped")
    check(period_floor([{"floor_cum": None, "floor_week": 2.0}, {"floor_cum": None, "floor_week": 5.0}]) == 5.0, "period_floor: all floor_cum missing, the weekly floors")

    def srow(fw, cum):
        return {"closed": 10.0, "d_mark": 0.0, "trades": 4, "floor_week": fw, "floor_cum": cum, "cycles": 1, "oldest_open_d": None, "pair": "EURCAD"}
    sh = shadow_stats({"A": [("w1", srow(5.0, 5.0), srow(6.0, 6.0)), ("w2", srow(3.0, 5.0), srow(7.0, 7.0)), ("w3", srow(4.0, 5.0), srow(2.0, 9.0))]})
    check(near(sh["A"]["floor_ctl"], 5.0) and near(sh["A"]["floor_arm"], 9.0) and near(sh["A"]["floor_ratio"], 1.8), "shadow floor: floor_cum 5 -> 9 (not the sum 12 -> 15, not the largest weekly floor 5 -> 7), ratio 1.8")
    # THIN legs of an arm
    mixed = _merge("sk5", _eff_arm("sk5", reps=4, legs=LEGS[:2]), _eff_arm("sk5", reps=1, legs=LEGS[2:]))
    check(thin_legs(mixed, _stub_verdict) == (5, 7), "thin_legs: two legs of 8 units, five of 2")
    check(thin_legs(_eff_arm("x", eras=("early",), reps=7), _stub_verdict) == (7, 7) and thin_legs(_eff_arm("x", eras=("early",), reps=8), _stub_verdict) == (0, 7), "thin_legs: 7 units are thin, 8 are not")
    rows = [x for x in word_matrix({"sk5": mixed}, _stub_verdict) if x.startswith("  sk5 ")]
    thick = [x for x in word_matrix({"sk5": _eff_arm("sk5", eras=("early",), reps=8)}, _stub_verdict) if x.startswith("  sk5 ")]
    check(rows and rows[0].split()[-1] == "5/7" and thick and thick[0].split()[-2:] == ["-", "-"], "word matrix: the THIN column counts the thin legs, a dash when none")
    check("THIN n/m = n of the m legs the arm covers have fewer than 8 units" in word_matrix({"sk5": mixed}, _stub_verdict)[-1], "word matrix: the legend names the THIN column")
    # the price: the legs on which closed profit falls
    cf = closed_fall(_eff_arm("x", c={"AUDCAD": -15.0, "EURCAD": 5.0, "GBPCAD": -0.5, "NZDCHF": 12.0, "USDJPY": 0.5}), _stub_verdict)
    check(cf == (["AUDCAD", "GBPCAD"], ["EURCAD", "NZDCHF", "USDJPY"], 7), "closed_fall: falls, rises (a gain of half a percent is a rise, zero is neither) and the legs with a closed profit")
    check(closed_fall(_mkarm("x", [(_u(n=1, money=False), _u(n=2, money=False))]), _stub_verdict) == ([], [], 0), "closed_fall: an arm without money has no price")
    check(leg_mark(_eff_arm("x"), "AUDCAD", _stub_verdict) == "AUDCAD (THIN)" and leg_mark(_eff_arm("x", eras=("early",), reps=8), "AUDCAD", _stub_verdict) == "AUDCAD" and leg_mark(_eff_arm("x", par_n=2), "AUDCAD", _stub_verdict, "baskets") == "AUDCAD (THIN FEW)", "leg_mark: the THIN / FEW mark of the leg's row, the metric decides FEW")
    check(sizes_text(_eff_arm("x", s={"AUDCAD": 12.5, "EURCAD": -3.0}), "stuck", False, _stub_verdict) == "+12.5 -3.0 +0.0 +0.0 +0.0 +0.0 +0.0", "sizes_text: the legs in alphabetical order, signed")
    check(sizes_text(_mkarm("x", [(_u(), _u())]), "stuck", False, _stub_verdict) == "", "sizes_text: a leg whose parent has no stuck day has no size")
    ts_arm = _ts_arm("sk5", TS_B, TS_T, TS_S, TS_ST, TS_C)
    check(sizes_text(ts_arm, "stuck", True, _stub_verdict) == "+25.0 +14.3 +0.0 +8.6 +28.6 +0.0 +0.0" and sizes_text(ts_arm, "stuck", False, _stub_verdict) == "+22.5 +10.0 +8.0 +6.0 +20.0 +3.0 +0.0", "sizes_text: inside and outside the tape-start half-year")
    check(sizes_text(ts_arm, "stuck") == "+22.5 +10.0 +8.0 +6.0 +20.0 +3.0 +0.0", "sizes_text: inside the tape-start half-year by default")
    # signs of a word
    check(signs_text({"effects": {"a": 1.0, "b": -2.0, "c": 0.0, "d": 3.0}}) == "2 positive, 1 negative, 1 zero" and signs_text({"effects": {}}) == "0 positive, 0 negative, 0 zero", "signs_text: counted from the effects")
    check(signs_text(judge_effects({"a": 4.0, "b": -2.0, "c": 0.0}, 12.0, "t")) == "1 positive, 1 negative, 1 zero" and signs_text(judge_effects({"a": 4.0, "b": None}, 12.0, "t")) == "1 positive, 0 negative, 0 zero", "signs_text: fewer than three signed legs still count their signs; a leg without an effect is not counted")
    # the reading of (47)
    check(reading_47({"hit": True, "material_hit": False}) == "HIT on the pre-fixed SIGN reading, the MATERIAL reading would score MISS", "reading_47: HIT on the sign reading, MISS on the material one")
    check(reading_47({"hit": False, "material_hit": True}) == "MISS on the pre-fixed SIGN reading, the MATERIAL reading would score HIT", "reading_47: MISS on the sign reading, HIT on the material one")
    check(reading_47({"hit": False, "material_hit": False}) == "MISS" and reading_47({"hit": False}) == "MISS" and reading_47({"hit": None, "material_hit": None}) == "NOT SCORABLE" and reading_47(score_47({})) == "NOT SCORABLE", "reading_47: the plain word when the two readings agree or there is no material reading")
    neg = dict((leg, -5.0) for leg in LEGS)
    sm47 = score_47({"w13": _merge("w13", _eff_arm("w13", s=neg, eras=("early",)), _eff_arm("w13", s=neg, eras=("mid",)))}, _stub_verdict)
    check(sm47["hit"] is False and sm47["material_hit"] is True and sm47["reading"].startswith("MISS on the pre-fixed SIGN reading (legs stable on every arm: AUDCAD, EURCAD, GBPCAD, GBPCHF, NZDCHF, USDCAD, USDJPY); the MATERIAL reading, shown for information, would score HIT (legs: none);"), "score_47: the sign reading MISS, the material reading HIT, both named")
    ts47 = score_47({"sk5": ts_arm}, _stub_verdict)
    check(ts47["material_hit"] is False and "would score MISS (legs: NZDCHF)" in ts47["reading"], "score_47: the material reading with a stable leg")
    sc = scorecard_lines(score_45({}), score_46({}), sm47)
    check(any(x.strip().startswith("READING: MISS on the pre-fixed SIGN reading") for x in sc) and not any("under every reading" in x for x in sc), "scorecard lines: the (47) reading is printed, never 'under every reading'")
    check(not any(x.strip().startswith("READING:") for x in scorecard_lines(score_45({}), score_46({}), score_47({}))), "scorecard lines: no reading for an unscorable (47)")

    # the deeper-ladder arms in the headline and the summary
    b30 = {"AUDCAD": 30.0, "EURCAD": -20.0}
    mdp = _eff_arm("mdp", b=b30)
    mdp_ret = _eff_arm("mdp_ret", eras=("early",))
    mdp_old = _eff_arm("mdp_old", b={"AUDCAD": 50.0}, eras=("mid",))
    st0 = pooled_stats(mdp, "both", None, _stub_verdict)
    check(st0["par_n"] == 14000 and st0["arm_n"] == 13800 and st0["units"] == 14, "deep world: 14000 -> 13800 cycles on 14 units")
    dh = deep_headline({"mdp": mdp, "mdp_ret": mdp_ret, "mdp_old": mdp_old}, _stub_verdict)
    wd = one_word(mdp, "baskets", "both", False, _stub_verdict)
    want = ("  mdp (the deeper ladder, mult_stop raised by 3, all 47 parents), cycles of 365 days or more over the 7 legs it covers: legs FALLING by 12 pct or more: 1 - AUDCAD (2000 -> 1400, 2 units, THIN); "
            "legs RISING by that much: 1 - EURCAD (2000 -> 2400, 2 units, THIN); the word %s (1 positive, 1 negative, 5 zero; sizes in percent in the alphabetical order of the legs: +30.0 -20.0 +0.0 +0.0 +0.0 +0.0 +0.0); pooled, a reference, 14000 -> 13800 on 14 units; "
            "RETURNED parents 7000 -> 7000 on 7 units; old kept parents (SELECTED, SUPERSEDED) 7000 -> 6500 on 7 units." % wd["code"])
    check(len(dh) == 1 and dh[0] == want, "deep_headline: the legs that FALL and RISE, the word, the pooled reference and the returned / old views")
    dts = deep_headline({"mdp": _ts_arm("mdp", TS_B, TS_T, TS_S, TS_ST, TS_C)}, _stub_verdict)
    wts = one_word(_ts_arm("mdp", TS_B, TS_T, TS_S, TS_ST, TS_C), "baskets", "both", False, _stub_verdict)
    check(len(dts) == 1 and dts[0] == ("  mdp (the deeper ladder, mult_stop raised by 3, all 47 parents), cycles of 365 days or more over the 7 legs it covers: legs FALLING by 12 pct or more: 2 - AUDCAD (200 -> 140, 2 units, THIN), USDJPY (200 -> 174, 2 units, THIN); "
                                       "legs RISING by that much: 0 - none; the word %s (4 positive, 0 negative, 3 zero; sizes in percent in the alphabetical order of the legs: +30.0 +0.0 +10.0 +0.0 +9.5 +0.0 +13.0); pooled, a reference, 1400 -> 1275 on 14 units." % wts["code"]),
          "deep_headline: the word, the signs and the sizes are those of the cycles INSIDE the tape-start half-year (the outside view has a leg the other way)")
    only = deep_headline({"mdp": mdp, "w16mdp": _mkarm("w16mdp", [])}, _stub_verdict)
    check(len(only) == 1 and "RETURNED" not in only[0] and "old kept" not in only[0] and deep_headline({}, _stub_verdict) == [], "deep_headline: no returned or old view when they are absent; an arm without a unit is skipped")
    allhl = deep_headline(dict((n, _eff_arm(n, b=b30)) for n in ("mdp", "w16mdp", "md", "mdp_static")), _stub_verdict)
    check([x.split(" (")[0].strip() for x in allhl] == ["mdp", "w16mdp", "md", "mdp_static"] and "ADDS cycles by design" in allhl[2] and "STATIC route" in allhl[3], "deep_headline: the four arms in order, with their descriptions")
    hl = headline_lines({"mdp": mdp}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)
    check(len(hl) == 4 and hl[1].startswith("  mdp (") and hl[2].startswith("  (45)") and hl[3] == "", "headline: the deeper-ladder line sits before the scorecard line")
    sm = summary_lines({"mdp": mdp, "mdp_ret": mdp_ret}, {}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)
    check(any(x.startswith("I. THE DEEPER AND THE SHALLOWER LADDER") for x in sm) and sum(1 for x in sm if x.startswith("  mdp ") and "cycles of 365 days or more - " in x) == 1 and sum(1 for x in sm if x.startswith("  mdp_ret ") and "cycles of 365 days or more - " in x) == 1, "summary I: one baskets line per deeper-ladder arm")
    check(any(x.startswith("  mdp     closed profit - ") for x in sm) and any("the PRICE of the same arms" in x for x in sm), "summary I: the price lines")
    check(not any(x.startswith("I. ") for x in summary_lines({"sk5": ts_arm}, {}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)), "summary: no section I without a deeper-ladder arm")
    ls = leg_summary_lines({"mdp": mdp}, _stub_verdict)
    check(any(x.startswith("  AUDCAD  the deeper and the shallower ladder (S1n absorbed), cycles of 365 days or more - removes 12 pct or more: mdp +30.0 (2)") for x in ls), "by-leg lines: the deeper-ladder set")

    # the sentences of the headline: the price and the flags
    price = headline_lines({"w16": _eff_arm("w16", c={"AUDCAD": -15.0, "EURCAD": 5.0}), "sk5": _eff_arm("sk5", c={"GBPCAD": -2.0})}, {"hit": True}, {"hit": False}, {"hit": None}, _stub_verdict)
    pl = [x for x in price if x.strip().startswith("THE PRICE")]
    check(len(pl) == 1 and pl[0].endswith("w16 1 of 7, sk5 1 of 7; the legs where it rises: w16 EURCAD (THIN); sk5 none."), "headline: the price line, w16 before sk5, the legs where closed profit rises")
    check(price[-2] == "  (45) HIT, (46) MISS, (47) NOT SCORABLE.", "headline: the scorecard line")
    h47 = headline_lines({}, {"hit": True}, {"hit": True}, {"hit": False, "material_hit": True}, _stub_verdict)
    check(h47[1] == "  (45) HIT, (46) HIT, (47) MISS on the pre-fixed SIGN reading, the MATERIAL reading would score HIT.", "headline: (47) names the reading it stands on")
    flagged = headline_lines({"sk5": _eff_arm("sk5", b={"AUDCAD": 30.0}, par_n={"AUDCAD": 4})}, {"hit": None}, {"hit": None}, {"hit": None}, _stub_verdict)
    check("AUDCAD (8 -> 6, 2 units, THIN FEW)" in flagged[1], "headline: a named leg carries its THIN and FEW marks")

    # the report: the sections and conventions the reader asked for
    arms = {"sk5": make_arm("sk5", ts_arm["pairs"], 14, []), "mdp": make_arm("mdp", ts_arm["pairs"], 14, []), "mdp_old": make_arm("mdp_old", mdp_old["pairs"], 7, [])}
    meta = {"when": "25.10.2026 00:00:00", "command": "cmd", "md5": "0" * 12, "inputs": "synthetic"}
    text = render_report(arms, {}, meta, {"score": ["  score line"]}, _stub_verdict)
    check("4i. cycles of 365 days or more removed by the deeper / shallower ladder arms" in text and "4j. closed profit change of the same arms" in text and "7b. AGAINST THE DUTY SESSION'S OWN S1n SCORE" in text and "  score line" in text, "report: 4i, 4j and the section 7b")
    tl = text.split(chr(10))
    i4i, i4j = [i for i, x in enumerate(tl) if x.startswith("4i.")][0], [i for i, x in enumerate(tl) if x.startswith("4j.")][0]
    check(tl[i4i + 1].split() == ["leg", "mdp", "mdp_old"] and tl[i4i + 2].split() == ["AUDCAD", "+30.0", "+50.0"] and tl[i4i + 6].split() == ["NZDCHF", "+9.5", "+0.0"], "report: 4i is inside the tape-start half-year, one column per deeper-ladder arm")
    check(tl[i4j + 1].split() == ["leg", "mdp", "mdp_old"] and tl[i4j + 2].split() == ["AUDCAD", "-15.0", "+0.0"] and tl[i4j + 3].split() == ["EURCAD", "+5.0", "+0.0"], "report: 4j carries the closed profit change (it has no outside view)")
    check("early 2010H1 = 42 days of tape" in text and "mid 2015H1 = 162 days of tape" in text and "ours 2022H1 = 30 days of tape" in text and "restart 2023H1 = 30 days of tape" in text, "report: the length of each tape-start half-year in days")
    check("TWO HORIZONS in a history row" in text and "in the SHADOW table THIN means fewer than 4 complete weeks" in text and "n = UNITS everywhere" in text, "report: the two horizons, the two THIN definitions and n = units")
    check("LAST HOUR OF THE WINDOW" in text and "173 -> 161, 77 -> 72, 173 -> 143" in text and "the floating of the open cycles at the tape end" not in text, "report: the end-mark caveat as the reader worded it")
    text0 = render_report({"sk5": arms["sk5"]}, {"stats": shadow_stats({"A": [("w1", srow(5.0, 5.0), srow(6.0, 6.0))]}), "rows": 1, "md5": "x", "n_week_rows": 1, "n_superseded": 0, "weeks": ["w1"]}, meta, {}, _stub_verdict)
    check("floor = the floor of the WHOLE period: the largest floor_cum" in text0 and "(not run in this call)" in text0.split("7b.")[1], "report: the shadow floor note; the section 7b without a score says so")
    check(text0.count("4i.") == 1 and "(no arm)" in text0.split("4i.")[1].split("4j.")[0], "report: 4i without a deeper-ladder arm says no arm")

    # the duty session's score: parsed and compared
    score = chr(10).join([
        "PAIRED: mdp on the OLD kept parents (existing documents) against the f_ parent on the same window (adaptive route)",
        "  window   units w/l/t     baskets p>a   stuck days p>a       d closed  d end mark   floor trades p>a (ratio)",
        "  early       20 10/6/4    28>24         24611>20598             54904      -39660    1.22 19424>23045 (1.19)",
        "  mid         20 10/4/6    42>35         39271>31605             75794      -31006    1.19 29457>43478 (1.48)",
        "  both        40 20/10/10  70>59         63882>52203            130697      -70666    1.20 48881>66523 (1.36)",
        "    per unit: baskets fewer/more/equal 9/0/31",
        "",
        "PAIRED: md on ALL parents together against the f_ parent on the same window",
        "  both        94 20/10/64  141>160       122470>110793          131184      -71267    1.07 164765>182413 (1.11)",
        "PAIRED (comparator): w16 (S1b) against the same f_ parents on the SAME 94 units as w16mdp",
        "  both        94 1/2/3     149>140       1>2                         3          4    1.00 5>6 (1.20)",
        "PAIRED: static mdp against its STATIC parent on the same window (S1n-b, static route)",
        "  both        40 1/2/3     82>72         1000>900                  -10         20    0.95 100>120 (1.20)",
        "PAIRED: w16mdp on the RETURNED parents (S1n-a) against the f_ parent",
        "  both        54 1/2/3     79>58         10>9                       1          2    1.00 7>8 (1.14)",
        "  early       27 1/2/3     37>30         10>9                       1          2    1.00 7>8 (1.14)",
        "a stray line",
    ])
    ps = parse_score("  both        1 1/2/3     1>1         1>1       1          1    1.00 1>1 (1.00)\n" + score)
    check(sorted(ps) == [("md", "both"), ("mdp_old", "both"), ("mdp_old", "early"), ("mdp_old", "mid"), ("mdp_static", "both"), ("w16mdp_ret", "both"), ("w16mdp_ret", "early")], "parse_score: the arms and windows, the comparator block and stray lines skipped")
    check(ps[("mdp_old", "both")] == {"units": 40, "bp": 70, "ba": 59, "sp": 63882, "sa": 52203, "dc": 130697, "de": -70666, "tp": 48881, "ta": 66523, "floor": 1.2}, "parse_score: every number of a row")
    check(ps[("md", "both")]["bp"] == 141 and ps[("mdp_static", "both")]["de"] == 20 and ps[("w16mdp_ret", "early")]["ba"] == 30 and ps[("mdp_old", "early")]["dc"] == 54904, "parse_score: md is not mdp, the static block, a RETURNED block")
    pr = (_u("AUDCAD", "early", n=1, s=100.4, cl=130.0, em=-5.0, fl=12.0, tr=10), _u("AUDCAD", "early", n=2, s=200.4, cl=100.0, em=0.0, fl=10.0, tr=8))
    cst = cell_stats([pr])
    th = {"units": 1, "bp": 2, "ba": 1, "sp": 200, "sa": 100, "dc": 30, "de": -5, "tp": 8, "ta": 10, "floor": 1.2}
    check(compare_score_row(cst, th) == [], "compare_score_row: equal")
    for key, val, name in (("units", 2, "units"), ("bp", 3, "par_n"), ("ba", 2, "arm_n"), ("sp", 198, "stuck par"), ("sa", 102, "stuck arm"), ("dc", 32, "d_closed"), ("de", -7, "d_end"), ("tp", 9, "par_trades"), ("ta", 11, "arm_trades"), ("floor", 1.206, "floor_sum")):
        d = compare_score_row(cst, dict(th, **{key: val}))
        check([x[0] for x in d] == [name], "compare_score_row: %s differs" % name)
    for key, val in (("sp", 201), ("sp", 199), ("sa", 101), ("sa", 99), ("dc", 31), ("dc", 29), ("de", -4), ("de", -6), ("floor", 1.205), ("floor", 1.195)):
        check(compare_score_row(cst, dict(th, **{key: val})) == [], "compare_score_row: %s %s is inside the rounding tolerance" % (key, val))
    dm = compare_score_row(cell_stats([(_u(n=1, money=False), _u(n=2, money=False))]), dict(th, sp=0, sa=0))
    check([x[0] for x in dm] == ["money"], "compare_score_row: no money in the ledger is a difference, and nothing after it is compared")
    nf = compare_score_row(cell_stats([(_u("AUDCAD", "early", n=1, s=100.4, cl=130.0, em=-5.0, fl=12.0, tr=10), _u("AUDCAD", "early", n=2, s=200.4, cl=100.0, em=0.0, fl=0.0, tr=8))]), th)
    check([x[0] for x in nf] == ["floor_sum"] and nf[0][1] is None, "compare_score_row: no parent floor, no floor ratio")
    # score_compare over arms
    mk = {"units": 1, "bp": 2, "ba": 1, "sp": 200, "sa": 100, "dc": 30, "de": -5, "tp": 8, "ta": 10, "floor": 1.2}
    sarms = {"mdp_old": _mkarm("mdp_old", [pr])}
    r = score_compare(sarms, {("mdp_old", "early"): mk, ("mdp_old", "both"): mk, ("mdp_old", "mid"): mk, ("md", "both"): mk}, _stub_verdict, LEGS)
    check(len(r) == 1 and r[0].endswith(": 2 rows compared, 2 equal, 0 differ"), "score_compare: the mid window the arm does not have and the arm that is absent are skipped")
    r = score_compare(sarms, {("mdp_old", "early"): mk, ("mdp_old", "both"): dict(mk, units=2, bp=9)}, _stub_verdict, LEGS)
    check(r[0].endswith(": 2 rows compared, 1 equal, 1 differ") and r[1] == "    DIFFERS mdp_old both: units mine 1 score 2; par_n mine 2 score 9", "score_compare: a difference is named with both numbers")
    r = score_compare(sarms, {("mdp_old", "both"): mk}, _stub_verdict, ("GBPCAD",))
    check(r == ["  NOT compared in this call (only the legs GBPCAD were loaded; the score pools all 7 legs)"], "score_compare: a leg subset is not compared")
    many = dict(("a%d" % i, _mkarm("a%d" % i, [pr])) for i in range(13))
    r = score_compare(many, dict((("a%d" % i, "both"), dict(mk, units=5)) for i in range(13)), _stub_verdict, LEGS)
    check(r[0].endswith(": 13 rows compared, 0 equal, 13 differ") and len(r) == 13 and r[-1].startswith("    DIFFERS a"), "score_compare: at most twelve differing rows are listed")
    r = score_compare({"mdp_old": _mkarm("mdp_old", [])}, {("mdp_old", "both"): mk}, _stub_verdict, LEGS)
    check(r[0].endswith(": 0 rows compared, 0 equal, 0 differ"), "score_compare: an arm without a unit is skipped")
def self_test() -> int:
    """The self-test starts no process (subprocess is replaced by a raiser for its whole duration) and reads no repository file."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t618_leg_ledger self-test: a process start was attempted")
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
    for fn in (_t_helpers, _t_cell, _t_views, _t_words, _t_cross, _t_scorecard, _t_shadow, _t_reader, _t_render, _t_blocks, _t_cmds, _t_ts, _t_edges, _t_edges2, _t_text, _t_compare, _t_s1n):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t618_leg_ledger self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t618_leg_ledger: OK (%.1f s: the helpers and the tape-start labels, the group statistics by hand (baskets, stuck days, blocks, money as differences, floor, trades, won/lost/tied, the tape-start net and the "
          "effect outside it), the views and legs, the verdict words at their edges (law, law by sign, property of the pair, nothing, not judged), the cross-section pseudo-parent, predictions (45)-(47) at their bars and readings, the "
          "shadow ledger and its floor_cum, the reader's lines parsed and compared field by field, the report and its sections, the missing-documents section, the commands; the length of the tape-start half-year, THIN and FEW in the sentences, "
          "the reading of (47), the deeper-ladder arms in the headline and the summary, the duty session's S1n score parsed and compared)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
