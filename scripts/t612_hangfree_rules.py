#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-612 STEP 1: DOES A STRUCTURAL RULE ON THE CONFIGURATION SEPARATE HANG-FREE CANDIDATES FROM HANGING ONES, AND DOES IT HOLD FROM ONE HISTORY ERA TO THE OTHER?
Zero engine time: it reads EXISTING run documents (logs/t485_hist/pool) of the unselected fresh candidates and prints a descriptive report plus the scorer of predict_1018hangfree.

The operator's question (18.10.2026, verbatim): "what if we try to run / pick configurations by the objective function 'minimum life of the grids and no hangs'?"  Step 1 asks only: is there a RULE (never a list of
names) on the configuration that picks hang-free candidates, on a history era it was NOT measured on, in BOTH directions?  The operator's word of 18.10 18:35 AMENDS the decision rule: the turnover clause is
WITHDRAWN - the trades column is printed in every table, but turnover is NOT a gate; step 2 is designed if item (1) of the prediction holds in both directions.

DEFINITIONS - FIXED BEFORE ANY OUTCOME WAS LOOKED AT (nothing below was changed after the first number was printed).
  CANDIDATE   an unselected fresh draw f_<hex> of logs/t509/fresh_<SYM>.json (seed 1004, i.i.d. uniform over the band, no passport gate, no selection of any kind), run on the ADAPTIVE pool route on two history
              windows: early 2010-05-20..2014-12-01 and mid 2015-01-20..2022-05-01.  The population of a pair is the DRAW (100 candidates, 60 for GBPCAD, NZDCHF, USDJPY).  p15_<hex> documents are the SAME candidate
              run again at ceiling 15: they are counted as duplicates and never scored; every other prefix (c_, k.., lc.., ...) is another arm and is left out.  A candidate is never counted twice.
  BASE        the per-side FIRST-KNEE fields grid_step_base_pips_<buy|sell> and take_proffit_base_pips_<buy|sell> of the config = the champion card config of the symbol with the document's own config_patch laid
              over it (the patch lists only the fields that differ from the champion, so an unpatched field is the champion's value).  The tier add-ons (grid_level_base + grid_add_pips_base, the second step tier,
              take_proffit_level1..3_*, their corr and fix_pips) are frozen at the champion's value for every candidate and are LEFT OUT of S and T.  S and T are NOMINAL: the live bots run static, but the pool route
              is adaptive and the engine rescales the base step and take every H1 bar by the volatility ratio (policy.py:62-77), so the written numbers are the geometry asked for, not the one traded.
  S           the geometric mean of the buy and sell base steps (pips): sqrt(step_buy * step_sell).     T = sqrt(take_buy * take_sell).     q = T / S, computed as sqrt((take_buy * take_sell) / (step_buy * step_sell))
              so that two equal rationals give two equal floats (a tie stays a tie).
  HANG-FREE   no cycle of 365 days or more (life = lifetime_hours / 24; the engine ages an open cycle to the tape end, which is checked on documents: an open cycle counts at its age at the tape end).
  RULES       R1 = S at or above the q75 of the pair's draw (q50 as the pre-announced sensitivity); R2 = q at or below the q25 (q50 as the sensitivity); R3 = R1(q75) AND R2(q25).  Inclusive at the threshold.
              Nothing is searched: the quantiles were named in the task before any outcome, and no candidate is ranked by an outcome.  If a quantile is ever varied to look, scripts/rank_signal.py comes first (CLAUDE.md).
  QUANTILE    linear interpolation between order statistics at position p * (n - 1) (numpy's default).  When the threshold equals a data value the candidates tied with it pass, so the number of passers can exceed
              the nominal share; the realised count is printed.
  TRAIN, TEST the quantiles of a rule come from the TRAINING era's cell (the candidates that have a valid document in that era) of the same pair only.  The draw is the same 100 (or 60) candidates in both eras and S and q
              are properties of the CONFIG, so the thresholds - and the passers - do not depend on the era at all; what is trained and what is tested is only the OUTCOME.  This is the honest statement of the
              situation: "early>mid" = thresholds from the early cell, hang-free read on the mid documents; "mid>early" the reverse; the same-era reading is printed as a reference.  A pair that has an early
              era only (EURUSD, GBPNZD, NZDUSD) has no held-out era: its in-sample reading is a reference table and is not scored.
  LIFT        (hang-free share among the passers) / (hang-free share of the whole cell).  POOLED BY PAIR: (sum over pairs of the passers' hang-free count) / (sum over pairs of passers x base rate) - a within-pair
              standardised ratio, so that a pair with a high base rate does not drown the others.
  EPISODE BLOCK  pair x window x half-year of the cycle's open date (t594_ceiling_paired.halfyear): the unit of independence.  The BOOTSTRAP resamples the half-years of a pair-window cell (all the half-years
              of the window, the empty ones too) with replacement; a candidate is hang-free in a replicate iff none of its 365-day baskets sits in a drawn half-year; days beyond day 180 and baskets of 365
              days are summed over the drawn half-years with their multiplicity.  Pooled intervals are printed twice: cells resampled independently (the project's block) and one CALENDAR draw shared by all pairs of
              an era (pairs share the price episodes, so this one is the honest-er interval).
  CONTROL     the RANDOM-SUBSET control: a random subset of the same size from the same cell.  EXACT: the hypergeometric tail (pooled over pairs by convolution).  MONTE CARLO: 1000 draws with a fixed seed.
  COST        the rule-passers against the MEDIAN of the same cell (same pair, same era): trades, income (liquidation), the piggy floor and the yearly ratio; the verdict of the yearly ratio is the project's tie band
              (t594_age_report.tie_verdict: 2% of the larger of the two, at least 0.005); numerator and denominator are printed apart and the half that moved is named.  The stop-out flag is the document's own
              (stop_out.outcome.stopped_out).  Turnover is information, NOT a gate.

SCORER (predict_1018hangfree, six items, written 18:10 18.10 before step 1 ran).  Where the text is ambiguous the MOST LITERAL reading is the primary one and the alternative readings are printed beside it:
  'in both directions' / 'on the held-out era' = each of the two held-out directions (early>mid, mid>early) must satisfy the item; alternatives: B = a pair counts only if BOTH directions satisfy it, C = a thin cell
  (fewer than 5 passers) does not count, A = one direction alone.   Items 4-6 and the amended decision are read on the rule of item (1), R1 at q75 (alternatives print R2 q25 and R3).   (1) the lift of R1 q75 is at
  least 2.0 in at least 5 of the 7 pairs (a pair with no base rate has no lift and does not count).   (2) R2 q25, at least 1.5 in at least 4 pairs.   (3) R3: the lift pooled by pair is at least 2.5 AND more than half
  of the pairs (4 of 7) have fewer than 5 passers.   (4) the median over pairs of (median trades of the passers / median trades of the cell) is at least 1.5.   (5) 'NOT better' = the tie-band verdict of the
  passers' median yearly ratio against the cell median is loss or tie, in at least 4 pairs, AND the passers' median floor is strictly lower than the cell's in at least 5 pairs.   (6) 'the control reproduces less than
  half of the rule's lift' = the median lift of 1000 random subsets of the same size (pooled by pair) over the rule's pooled lift is strictly under 0.5 (alternatives: the 95th percentile instead of the median; the
  excess over 1; the exact pooled tail of the random subsets reaching the rule's count at most 0.05).   The AMENDED decision (operator, 18.10 18:35): step 2 is designed iff item (1) holds in both directions; turnover is
  printed and is NOT a gate.   A corpus with fewer than the seven two-era pairs is reported NOT SCORABLE, never as a MISS.

    python -X utf8 scripts/t612_hangfree_rules.py --self-test
    python -X utf8 scripts/t612_hangfree_rules.py --run [--syms AUDCAD,EURCAD,...] [--eras early,mid] [--write PATH] [--no-cache]
    python -X utf8 scripts/t612_hangfree_rules.py --status [--syms ...]
    python -X utf8 scripts/t612_hangfree_rules.py --validate 24 [--syms ...]     # fresh recomputation of N documents against the caches (the money cells reused from logs/t509)

CACHES.  Per document: logs/t612/<SYM>_<name>_<window>.json, keyed with the md5 of THIS script (any edit recomputes everything), the document's (size, mtime), the champion base and the parameters.  The money
cells (income, piggy floor, trades: 6 s a document to recompute) are read from logs/t509/metrics_fresh_<SYM>.json ONLY when the cell's stamp (size, mtime_ns) equals the document file's AND the cache version
equals t509_rank_transfer.METRIC_V; else computed with t514_lever_tournament.cell_metric and kept in logs/t612/money_<SYM>.json.  `--validate` recomputes a seeded sample of documents from scratch and prints the
largest deviation.  One core, one document at a time, under 2 GB; no tick file, no engine run.
"""
# table:ok - this report is DESCRIPTIVE: a structural-rule measurement (rule-passers against their own cell median, the exact random-subset control, a scorer of written predictions); it is not a lever verdict table
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import os
import re
import statistics
import sys
import tempfile
import time
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SCHEMA = 1
MONEY_V = 1
POOL = os.path.join(ROOT, "logs", "t485_hist", "pool")
CACHE_DIR = os.path.join(ROOT, "logs", "t612")
FRESH_PATH = os.path.join(ROOT, "logs", "t509", "fresh_%s.json")
T509_METRICS = os.path.join(ROOT, "logs", "t509", "metrics_fresh_%s.json")

ERAS = ("early", "mid")
ERA_WINDOW = {"early": ("2010-05-20", "2014-12-01"), "mid": ("2015-01-20", "2022-05-01")}
WINDOW_NAME = {"early": "2010-05-20_2014-12-01", "mid": "2015-01-20_2022-05-01"}
WINDOW_ERA = dict((v, k) for k, v in WINDOW_NAME.items())
PAIRS_BOTH = ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY")
PAIRS_EARLY_ONLY = ("EURUSD", "GBPNZD", "NZDUSD")
ALL_PAIRS = PAIRS_BOTH + PAIRS_EARLY_ONLY

HANG_DAYS = 365.0                  # hang-free = no cycle of at least this many days
STUCK_FROM = 180.0                 # days beyond day 180 (scripts/t594_lever_paired.stuck_days)
SHORT_COVER = 0.95                 # a document whose tape covers less than this share of the nominal window is flagged
THIN_MIN = 5                       # a pair-era cell with fewer rule-passers than this is thin
BOOT_N = 2000
BOOT_SEED = 6121
CTL_N = 1000
CTL_SEED = 6122

STEP_FIELDS = ("grid_step_base_pips_buy", "grid_step_base_pips_sell")
TAKE_FIELDS = ("take_proffit_base_pips_buy", "take_proffit_base_pips_sell")

#: rule -> clauses (field, quantile, operator); R3 is the conjunction of two clauses
RULES = {
    "R1_75": (("S", 0.75, "ge"),),
    "R1_50": (("S", 0.50, "ge"),),
    "R2_25": (("q", 0.25, "le"),),
    "R2_50": (("q", 0.50, "le"),),
    "R3": (("S", 0.75, "ge"), ("q", 0.25, "le")),
}
RULE_TEXT = {
    "R1_75": "R1 q75: S (geometric-mean base step) at or above the q75 of the pair's draw",
    "R1_50": "R1 q50: S at or above the q50 (sensitivity)",
    "R2_25": "R2 q25: q = take/step at or below the q25",
    "R2_50": "R2 q50: q at or below the q50 (sensitivity)",
    "R3": "R3: R1 q75 AND R2 q25",
}
DIRS = ("early>mid", "mid>early")
SAME = ("early>early", "mid>mid")

# the scorer (predict_1018hangfree, written 18:10 18.10 before step 1 ran)
P1_LIFT, P1_PAIRS = 2.0, 5          # (1) R1 q75: lift at least 2.0 in at least 5 of 7 pairs, in both directions
P2_LIFT, P2_PAIRS = 1.5, 4          # (2) R2 q25: lift at least 1.5 in at least 4 of 7 pairs
P3_LIFT, P3_THIN = 2.5, THIN_MIN    # (3) R3: lift at least 2.5, fewer than 5 candidates per pair in more than half of the pairs
P4_TRADES = 1.5                     # (4) the rule-passers trade at least 1.5 times the cell median
P5_NOT_BETTER, P5_FLOOR_LOWER = 4, 5  # (5) yearly ratio NOT better in at least 4 of 7 pairs while the floor is lower in at least 5 of 7
P6_SHARE = 0.5                      # (6) the random-subset control reproduces less than half of the rule's lift
PRIMARY_RULE = "R1_75"              # the rule the decision (items 4-6 and the amended decision) is read on


def _f(v, spec="%.2f", none="n/a"):
    return none if v is None else spec % v


def _med(v):
    v = [x for x in v if x is not None]
    return statistics.median(v) if v else None


# ----------------------------------------------------------------------------------------------------------------
# names, documents on disk
# ----------------------------------------------------------------------------------------------------------------
NAME_RX = re.compile(r"^([A-Z]{6})_([a-z][a-z0-9]*)_([0-9a-f]{8})_(\d{4}-\d\d-\d\d_\d{4}-\d\d-\d\d)\.json\.gz$")


def parse_pool_name(fn: str):
    """{sym, prefix, hex, window} of a pool file name <SYM>_<prefix>_<hex8>_<window>.json.gz, else None."""
    m = NAME_RX.match(os.path.basename(fn))
    if not m:
        return None
    return {"sym": m.group(1), "prefix": m.group(2), "hex": m.group(3), "window": m.group(4)}


def select_documents(filenames) -> tuple:
    """(kept, dups, orphans, other): kept = {(sym, era, hex): file name} of the f_<hex> documents on the two windows; dups = the p15_<hex> files whose f_ twin is in `kept` (the SAME candidate run again, never counted);
    orphans = p15 files with no f_ twin (not a candidate of the draw on their own); other = every other file (another arm, another window, not a pool name)."""
    parsed, other = [], 0
    for fn in filenames:
        p = parse_pool_name(fn)
        if p is None or p["window"] not in WINDOW_ERA:
            other += 1
            continue
        parsed.append((fn, p))
    kept, dups, orphans = {}, [], []
    for fn, p in parsed:
        if p["prefix"] == "f":
            kept[(p["sym"], WINDOW_ERA[p["window"]], p["hex"])] = fn
    for fn, p in parsed:
        if p["prefix"] == "p15":
            (dups if (p["sym"], WINDOW_ERA[p["window"]], p["hex"]) in kept else orphans).append(fn)
        elif p["prefix"] != "f":
            other += 1
    return kept, dups, orphans, other


def load_draw(sym: str, fmt: str = FRESH_PATH) -> dict:
    """The draw of a pair from logs/t509/fresh_<SYM>.json: {names (in the saved order, champion and noop dropped), patch: {name: patch}, champion_ref}."""
    with io.open(fmt % sym, encoding="utf-8") as f:
        c = json.load(f)
    names = [n for n in c["chosen"] if n not in ("champion", "noop")]
    return {"names": names, "patch": c.get("patch") or {}, "champion_ref": c.get("champion_ref") or {}}


def list_docs(syms, eras=ERAS, pool: str = POOL, listing=None, draw_loader=None) -> tuple:
    """(entries, info): one entry per candidate of the draw that has a document on an era; info[(sym, era)] = draw size, documents found, the missing names, the f_ files that are not in the draw (extra),
    the p15 duplicates and the p15 orphans of the pair-era."""
    files = list(listing) if listing is not None else sorted(os.listdir(pool))
    kept, dups, orphans, _other = select_documents(files)
    entries, info = [], {}
    for sym in syms:
        d = (draw_loader or load_draw)(sym)
        hexes = set(n.split("_", 1)[1] for n in d["names"])
        for era in eras:
            inf = {"draw": len(d["names"]), "found": 0, "missing": [], "extra": [], "p15_dup": 0, "p15_orphan": 0}
            for name in d["names"]:
                fn = kept.get((sym, era, name.split("_", 1)[1]))
                if fn is None:
                    inf["missing"].append(name)
                    continue
                entries.append({"sym": sym, "era": era, "name": name, "file": fn, "path": os.path.join(pool, fn), "key": "%s_%s_%s" % (sym, name, WINDOW_NAME[era]),
                                "draw_patch": d["patch"].get(name), "draw_ref": d["champion_ref"]})
                inf["found"] += 1
            inf["extra"] = sorted(hx for (s, e, hx) in kept if s == sym and e == era and hx not in hexes)
            for fn in dups:
                p = parse_pool_name(fn)
                if p["sym"] == sym and WINDOW_ERA[p["window"]] == era:
                    inf["p15_dup"] += 1
            for fn in orphans:
                p = parse_pool_name(fn)
                if p["sym"] == sym and WINDOW_ERA[p["window"]] == era:
                    inf["p15_orphan"] += 1
            info[(sym, era)] = inf
    return entries, info


# ----------------------------------------------------------------------------------------------------------------
# geometry and hang yardsticks of one document
# ----------------------------------------------------------------------------------------------------------------
def geometry(base: dict, patch: dict):
    """{sb, ss, tb, ts, S, T, q} of a candidate: the champion's config with the patch laid over it; None when a base step or take is missing or not positive."""
    cfg = dict(base)
    cfg.update(patch or {})
    vals = [cfg.get(k) for k in STEP_FIELDS + TAKE_FIELDS]
    if any(v is None or not v > 0 for v in vals):
        return None
    sb, ss, tb, ts = (float(v) for v in vals)
    return {"sb": sb, "ss": ss, "tb": tb, "ts": ts, "S": math.sqrt(sb * ss), "T": math.sqrt(tb * ts), "q": math.sqrt((tb * ts) / (sb * ss))}


def block_label(hy) -> str:
    """'2013H2' of (2013, 2)."""
    return "%04dH%d" % (hy[0], hy[1])


def window_labels(era: str) -> list:
    """The half-year labels of every half-year the window touches, the empty ones included."""
    d0, d1 = ERA_WINDOW[era]
    y, h = int(d0[:4]), (1 if int(d0[5:7]) <= 6 else 2)
    y1, h1 = int(d1[:4]), (1 if int(d1[5:7]) <= 6 else 2)
    out = []
    while (y, h) <= (y1, h1):
        out.append(block_label((y, h)))
        y, h = (y, 2) if h == 1 else (y + 1, 1)
    return out


def own_blocks(cycles: list) -> tuple:
    """(blocks, nolabel, life_max): per half-year of the open date [baskets of 365 days or more, days beyond day 180]; the cycles that carry no open time go to `nolabel` (always drawn); only half-years with a hang
    basket or stuck days are listed."""
    import t594_ceiling_paired as P
    blocks, nolabel, life_max = {}, [0, 0.0], 0.0
    for c in cycles:
        life = (c.get("lifetime_hours") or 0) / 24.0
        life_max = max(life_max, life)
        n = 1 if life >= HANG_DAYS else 0
        s = life - STUCK_FROM if life >= STUCK_FROM else 0.0
        if not n and not s:
            continue
        ot = c.get("open_time")
        if not ot:
            nolabel[0] += n
            nolabel[1] += s
            continue
        b = blocks.setdefault(block_label(P.halfyear(ot)), [0, 0.0])
        b[0] += n
        b[1] += s
    return blocks, nolabel, life_max


def _days(s: str) -> float:
    return dt.date.fromisoformat(s[:10]).toordinal() + (int(s[11:13]) * 3600 + int(s[14:16]) * 60 + int(s[17:19])) / 86400.0


def tape_cover(doc: dict, era: str) -> float:
    """The share of the nominal window the tape of the document covers: (last open + life) - window start, over window end - window start (the tape runs a few days past the nominal end, so 1.0 and a little above is normal)."""
    d0, d1 = ERA_WINDOW[era]
    t0 = dt.date.fromisoformat(d0).toordinal()
    t1 = dt.date.fromisoformat(d1).toordinal()
    ends = [_days(c["open_time"]) + (c.get("lifetime_hours") or 0) / 24.0 for c in doc["cycles_raw"] if c.get("open_time")]
    return (max(ends) - t0) / float(t1 - t0) if ends else 0.0


def yardsticks(doc: dict, cfg: dict, sym: str, era: str) -> dict:
    """The hang yardsticks of a run document.  The totals come from the REUSED instruments (t594_geometry_hangs.rows_of_doc, t594_ceiling_paired.unit_counts / long_blocks, t594_lever_paired.stuck_days); the
    per-half-year split is this module's own and is checked to add up to the reused totals - a definition drift is refused, not printed."""
    import t594_ceiling_paired as P
    import t594_geometry_hangs as G
    import t594_lever_paired as L
    rows, _expo = G.rows_of_doc(doc, cfg, sym, "f", WINDOW_NAME[era][:4])
    counts = P.unit_counts(rows, G)
    total_stuck = L.stuck_days(rows, G)
    longb = P.long_blocks(doc, HANG_DAYS)
    blocks, nolabel, life_max = own_blocks(doc["cycles_raw"])
    n365 = sum(b[0] for b in blocks.values()) + nolabel[0]
    stuck = sum(b[1] for b in blocks.values()) + nolabel[1]
    mine = dict((k, b[0]) for k, b in blocks.items() if b[0])
    theirs = dict((block_label(k), v) for k, v in longb.items())
    if n365 != counts["n365"] or abs(stuck - total_stuck) > 1e-6 * max(1.0, abs(total_stuck)) or mine != theirs:
        raise ValueError("definition drift: own split gives %d baskets of 365 days and %.6f stuck days, the instruments %d and %.6f; blocks %r against %r" % (n365, stuck, counts["n365"], total_stuck, mine, theirs))
    return {"n365": n365, "stuck": stuck, "life_max": life_max, "blocks": blocks, "nolabel": nolabel, "n_cycles": len(doc["cycles_raw"]),
            "n_open": sum(1 for c in doc["cycles_raw"] if not c.get("closed")), "n90": counts["n90"]}


def identity_problem(doc: dict, sym: str, era: str, name: str, cur_ref=None):
    """Why a document is not the run it is named after (symbol, window, arm, the champion it was run on), else None.  `cur_ref` = (catalog, run_id8) of today's champion card, the base the unpatched fields are read from."""
    if doc.get("symbol") != sym:
        return "identity: symbol %r" % (doc.get("symbol"),)
    if list(doc.get("window") or []) != list(ERA_WINDOW[era]):
        return "identity: window %r" % (doc.get("window"),)
    if doc.get("arm") != name:
        return "identity: arm %r" % (doc.get("arm"),)
    if cur_ref and (doc.get("catalog"), str(doc.get("run_id"))[:8]) != (cur_ref[0], str(cur_ref[1])[:8]):
        return "identity: the document ran on champion %s/%s, today's card is %s/%s" % (doc.get("catalog"), str(doc.get("run_id"))[:8], cur_ref[0], str(cur_ref[1])[:8])
    return None


# ----------------------------------------------------------------------------------------------------------------
# money cells (income, piggy floor, trades): reused from the T-509 cache only when its stamp matches
# ----------------------------------------------------------------------------------------------------------------
def stamp_of(path: str) -> list:
    st = os.stat(path)
    return [st.st_size, st.st_mtime_ns]


def window_epochs(era: str) -> tuple:
    import t508_floor_levers as T8
    d0, d1 = T8.COMMON_ERA[era]
    return T8._ep(d0), T8._ep(d1)


def fresh_money(doc: dict, era: str) -> dict:
    """The money cell computed from scratch: t514_lever_tournament.cell_metric (the call scripts/t594_lever_paired.real_metric makes)."""
    import t514_lever_tournament as K
    a, b = window_epochs(era)
    m = K.cell_metric(doc, a, b)
    return {"yearly": m["yearly"], "income": m["income"], "floor": m["floor"], "trades": m["trades"]}


def t509_cells(sym: str, path_fmt: str = T509_METRICS) -> dict:
    """The money cells of the T-509 report cache of a pair ({} when the file is missing or of another METRIC_V)."""
    import t509_rank_transfer as T9
    try:
        with io.open(path_fmt % sym, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d.get("cells") or {} if d.get("v") == T9.METRIC_V else {}


class MoneyBook:
    """Money cells of one pair: this module's own store first, then the T-509 cache (both only on an equal stamp), else a fresh computation that is kept.  mode 'fresh' computes everything (the validation)."""

    def __init__(self, sym: str, mode: str = "auto", store_dir: str = CACHE_DIR, t509=None, fresh=None, epochs=None):
        self.sym, self.mode = sym, mode
        self.path = os.path.join(store_dir, "money_%s.json" % sym)
        self.fresh = fresh or fresh_money
        self.epochs = epochs or window_epochs
        self.counts = {"own": 0, "t509": 0, "fresh": 0}
        self.own = {}
        self.t509 = {}
        if mode == "auto":
            self.t509 = t509 if t509 is not None else t509_cells(sym)
            try:
                with io.open(self.path, encoding="utf-8") as f:
                    d = json.load(f)
                if d.get("v") == MONEY_V:
                    self.own = d.get("cells") or {}
            except (OSError, ValueError):
                self.own = {}

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"v": MONEY_V, "cells": self.own}, f)
        os.replace(tmp, self.path)

    def get(self, era: str, name: str, path: str, doc: dict) -> tuple:
        a, b = self.epochs(era)
        key = "%s|%s|%d|%d" % (name, era, a, b)
        st = stamp_of(path)
        hit = self.own.get(key)                      # mode 'fresh' holds both caches empty (see __init__), so the lookups below cannot hit
        if hit is not None and hit.get("stamp") == st:
            self.counts["own"] += 1
            return hit["m"], "own"
        hit = self.t509.get(key)
        if hit is not None and hit.get("stamp") == st:
            self.counts["t509"] += 1
            return dict((k, hit["m"].get(k)) for k in ("yearly", "income", "floor", "trades")), "t509"
        m = self.fresh(doc, era)
        self.counts["fresh"] += 1
        if self.mode == "auto":
            self.own[key] = {"stamp": st, "m": m}
            self.save()
        return m, "fresh"


_BOOKS = {}
_BASES = {}
_REFS = {}


def default_money(sym: str) -> MoneyBook:
    if sym not in _BOOKS:
        _BOOKS[sym] = MoneyBook(sym)
    return _BOOKS[sym]


def default_base(sym: str) -> dict:
    if sym not in _BASES:
        import t514_lever_tournament as K
        _BASES[sym] = K.champion_card_config(sym)
    return _BASES[sym]


def default_ref(sym: str):
    if sym not in _REFS:
        import t485_reserve as R
        _REFS[sym] = R.champion_ref(sym)
    return _REFS[sym]


# ----------------------------------------------------------------------------------------------------------------
# one document -> one unit (cached)
# ----------------------------------------------------------------------------------------------------------------
def code_fingerprint() -> str:
    """The first 12 hex digits of the md5 of this script's bytes: a cached result is only as good as the code that wrote it."""
    try:
        with io.open(os.path.abspath(__file__), "rb") as f:
            return hashlib.md5(f.read()).hexdigest()[:12]
    except OSError:
        return "nocode"


def params_fingerprint() -> str:
    blob = json.dumps([SCHEMA, code_fingerprint(), HANG_DAYS, STUCK_FROM, SHORT_COVER, STEP_FIELDS, TAKE_FIELDS], sort_keys=True)
    return hashlib.md5(blob.encode("ascii")).hexdigest()[:12]


def read_doc(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _stub(entry: dict, why: str) -> dict:
    return {"valid": False, "reason": why, "sym": entry["sym"], "era": entry["era"], "name": entry["name"], "blocks": {}, "nolabel": [0, 0.0]}


def doc_result(entry: dict, cache_dir: str = CACHE_DIR, use_cache: bool = True, write_cache: bool = True, hooks: dict = None) -> dict:
    """The unit of one document: from logs/t612/<key>.json while the source file (size, mtime), the parameters (incl. the md5 of this script) and the champion base are unchanged, else computed and written.  `hooks`
    = {read_doc, base_of, ref_of, money, fp} are injectable (the self-test).  A refused document comes back as {valid: False, reason}."""
    hooks = hooks or {}
    path, sym, era, name = entry["path"], entry["sym"], entry["era"], entry["name"]
    try:
        base = (hooks.get("base_of") or default_base)(sym)
    except Exception as e:                                           # noqa: BLE001 - a symbol with no champion card is a refused document, said in the report
        return _stub(entry, "champion config unavailable: %s" % str(e)[:80])
    st = os.stat(path)
    base_fp = hashlib.md5(json.dumps([base.get(k) for k in STEP_FIELDS + TAKE_FIELDS]).encode("ascii")).hexdigest()[:8]
    meta = {"schema": SCHEMA, "params": hooks.get("fp") or params_fingerprint(), "base": base_fp, "src_size": st.st_size, "src_mtime_ns": st.st_mtime_ns}
    cache = os.path.join(cache_dir, entry["key"] + ".json")
    if use_cache and os.path.exists(cache):
        try:
            with io.open(cache, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
        if old and old.get("meta") == meta:
            return old["unit"]
    try:
        doc = (hooks.get("read_doc") or read_doc)(path)
    except Exception as e:                                           # noqa: BLE001
        return _stub(entry, "unreadable: %s" % str(e)[:80])
    try:
        ref = (hooks["ref_of"] if "ref_of" in hooks else default_ref)(sym)
    except Exception:                                                # noqa: BLE001 - no champion ref: the check is skipped and the unit says so
        ref = None
    try:
        unit = unit_of(doc, entry, base, ref, hooks)
    except ValueError as e:
        raise ValueError("%s: %s" % (entry["key"], e))              # a definition drift stops the pass loudly and names the document (the unit caches keep the work done)
    del doc
    if write_cache:
        os.makedirs(cache_dir, exist_ok=True)
        tmp = cache + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"meta": meta, "unit": unit}, f, separators=(",", ":"))
        os.replace(tmp, cache)
    return unit


def unit_of(doc: dict, entry: dict, base: dict, ref, hooks: dict = None) -> dict:
    hooks = hooks or {}
    sym, era, name = entry["sym"], entry["era"], entry["name"]
    bad = identity_problem(doc, sym, era, name, ref)
    if bad:
        return _stub(entry, bad)
    if not doc.get("cycles_raw"):
        return _stub(entry, "no cycles in the document")
    patch = dict(doc.get("config_patch") or {})
    g = geometry(base, patch)
    if g is None:
        return _stub(entry, "geometry unavailable (a base step or take is missing)")
    cfg = dict(base)
    cfg.update(patch)
    y = yardsticks(doc, cfg, sym, era)
    money, src = (hooks.get("money") or default_money)(sym).get(era, name, entry["path"], doc)
    so = bool(((doc.get("stop_out") or {}).get("outcome") or {}).get("stopped_out"))
    cover = tape_cover(doc, era)
    unit = {"valid": True, "reason": "", "sym": sym, "era": era, "name": name, "S": g["S"], "T": g["T"], "q": g["q"], "sb": g["sb"], "ss": g["ss"], "tb": g["tb"], "ts": g["ts"],
            "n365": y["n365"], "stuck": y["stuck"], "life_max": y["life_max"], "blocks": y["blocks"], "nolabel": y["nolabel"], "n_cycles": y["n_cycles"], "n_open": y["n_open"],
            "trades": money.get("trades"), "income": money.get("income"), "floor": money.get("floor"), "yearly": money.get("yearly"), "money_src": src,
            "stopped": so, "cover": cover, "short": cover < SHORT_COVER, "run_id": str(doc.get("run_id"))[:8],
            "patch_same": (entry.get("draw_patch") is None) or (patch == entry.get("draw_patch"))}
    return unit


# ----------------------------------------------------------------------------------------------------------------
# rules, quantiles, lifts
# ----------------------------------------------------------------------------------------------------------------
def quantile(values, p: float):
    """Linear interpolation between order statistics at position p * (n - 1) (numpy's default); None for an empty list.  A position that falls on a data value returns that value exactly."""
    v = sorted(values)
    n = len(v)
    if n == 0:
        return None
    pos = (n - 1) * p
    i = int(math.floor(pos))
    if i + 1 >= n:
        return v[-1]
    return v[i] + (pos - i) * (v[i + 1] - v[i])


def rule_thresholds(train_units: list, rule: tuple):
    """One threshold per clause from the TRAINING cell; None for an empty training cell."""
    if not train_units:
        return None
    return [quantile([u[fld] for u in train_units], p) for fld, p, _op in rule]


def rule_passes(u: dict, rule: tuple, thr) -> bool:
    """Inclusive at the threshold: 'ge' = at or above, 'le' = at or below; every clause must hold."""
    if thr is None:
        return False
    for (fld, _p, op), t in zip(rule, thr):
        if t is None:
            return False
        if op == "ge" and not u[fld] >= t:
            return False
        if op == "le" and not u[fld] <= t:
            return False
    return True


def hang_free(u: dict) -> bool:
    return u["n365"] == 0


def cell_eval(units: list, mask) -> dict:
    """Counts and lift of the passers of one cell: n, K (hang-free in the cell), base rate, k passers, kh hang-free passers, share, lift (None when the base rate or the passers are missing), thin flag."""
    n = len(units)
    K = sum(1 for u in units if hang_free(u))
    k = sum(1 for m in mask if m)
    kh = sum(1 for u, m in zip(units, mask) if m and hang_free(u))
    base = K / float(n) if n else None
    share = kh / float(k) if k else None
    lift = share / base if (share is not None and base) else None
    return {"n": n, "K": K, "base": base, "k": k, "kh": kh, "share": share, "lift": lift, "thin": k < THIN_MIN}


def pooled_ratio(parts: list):
    """The within-pair standardised pooled ratio: parts = [(values per candidate, passer mask)] one per pair; sum of the passers' values over the sum of (passers x cell mean).  None when the denominator is not positive."""
    num = sum(float(np.asarray(v, dtype=float)[np.asarray(m, dtype=bool)].sum()) for v, m in parts)
    den = sum(float(np.asarray(m, dtype=bool).sum()) * float(np.mean(np.asarray(v, dtype=float))) for v, m in parts if len(v))
    return num / den if den > 0 else None


def hypergeom_pmf(N: int, K: int, k: int) -> list:
    """P(X = x) for x = 0..k: the hang-free count of a uniformly random k-subset of a cell of N candidates with K hang-free (exact, big-integer ratios)."""
    tot = math.comb(N, k)
    return [math.comb(K, x) * math.comb(N - K, k - x) / tot for x in range(k + 1)]


def convolve(a: list, b: list) -> list:
    out = [0.0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[i + j] += x * y
    return out


def tail_ge(pmf: list, x: int) -> float:
    """P(X >= x) of a pmf over 0..len-1."""
    return float(sum(pmf[max(x, 0):]))


def exact_tail(parts: list):
    """P(the pooled count of a random subset reaches the rule's): parts = [(N, K, k, kh)] per pair; the exact convolution of the hypergeometrics, tail at the sum of kh.  None without a pair."""
    parts = [p for p in parts if p[2] > 0]
    if not parts:
        return None
    dist = [1.0]
    for N, K, k, _kh in parts:
        dist = convolve(dist, hypergeom_pmf(N, K, k))
    return tail_ge(dist, sum(p[3] for p in parts))


def tie_verdict(cell_value, pass_value):
    """win / loss / tie of the passers' yearly ratio against the cell's (t594_age_report.tie_verdict: 2% of the larger, at least 0.005); None when one is missing."""
    import t594_age_report as AR
    return AR.tie_verdict(cell_value, pass_value)


def move_word(ratio, band: float = 0.02) -> str:
    if ratio is None:
        return "n/a"
    return "up" if ratio > 1.0 + band else "down" if ratio < 1.0 - band else "flat"


def cost_record(units: list, mask) -> dict:
    """The rule-passers against the MEDIAN of the same cell: trades, income, floor, yearly ratio (verdict by the tie band), the stop-out counts; the half of income/floor that moved is named."""
    pas = [u for u, m in zip(units, mask) if m]

    def med(us, fld):
        return _med([u.get(fld) for u in us])

    def ratio(a, b):
        return a / b if (a is not None and b not in (None, 0)) else None
    r = {"k": len(pas), "n": len(units)}
    for fld in ("trades", "income", "floor", "yearly"):
        r[fld + "_pass"], r[fld + "_cell"] = med(pas, fld), med(units, fld)
        r[fld + "_ratio"] = ratio(r[fld + "_pass"], r[fld + "_cell"])
    r["verdict"] = tie_verdict(r["yearly_cell"], r["yearly_pass"])
    r["income_move"], r["floor_move"] = move_word(r["income_ratio"]), move_word(r["floor_ratio"])
    r["stop_pass"], r["stop_cell"] = sum(1 for u in pas if u.get("stopped")), sum(1 for u in units if u.get("stopped"))
    r["hfstop_pass"] = sum(1 for u in pas if u.get("stopped") and hang_free(u))
    r["hfstop_cell"] = sum(1 for u in units if u.get("stopped") and hang_free(u))
    return r


def flag_agreement(early: list, mid: list) -> dict:
    """The hang-free flag of one pair on the two eras, over the candidates that have a valid document on BOTH: the 2x2 counts, phi, and the lift of 'hang-free on the other era' as a predictor in both directions."""
    me = dict((u["name"], u) for u in early)
    mm = dict((u["name"], u) for u in mid)
    names = sorted(set(me) & set(mm))
    a = [hang_free(me[n]) for n in names]
    b = [hang_free(mm[n]) for n in names]
    n11 = sum(1 for x, y in zip(a, b) if x and y)
    n10 = sum(1 for x, y in zip(a, b) if x and not y)
    n01 = sum(1 for x, y in zip(a, b) if not x and y)
    n00 = sum(1 for x, y in zip(a, b) if not x and not y)
    den = math.sqrt(float((n11 + n10) * (n01 + n00) * (n11 + n01) * (n10 + n00)))
    phi = (n11 * n00 - n10 * n01) / den if den else None
    n = len(names)
    lift_em = ((n11 / float(n11 + n10)) / ((n11 + n01) / float(n))) if (n11 + n10) and (n11 + n01) else None      # P(hang-free on mid | hang-free on early) / P(hang-free on mid)
    lift_me = ((n11 / float(n11 + n01)) / ((n11 + n10) / float(n))) if (n11 + n01) and (n11 + n10) else None
    return {"n": n, "n11": n11, "n10": n10, "n01": n01, "n00": n00, "phi": phi, "lift_em": lift_em, "lift_me": lift_me, "agree": (n11 + n00) / float(n) if n else None}


def flag_pooled(flags: list):
    """The lift of 'hang-free on the other era' pooled by pair: the sum of the candidates hang-free on both eras over the sum of the counts expected if the two flags were independent, (hang-free on one) x
    (hang-free on the other) / n per pair.  The same number in both directions (the 2x2 table is symmetric).  None when nothing is expected."""
    num = sum(f["n11"] for f in flags)
    den = sum((f["n11"] + f["n10"]) * (f["n11"] + f["n01"]) / float(f["n"]) for f in flags if f["n"])
    return num / den if den > 0 else None


def block_inventory(cells: dict, labels_of, passers: dict = None) -> dict:
    """Independent episode blocks behind a figure: cells = {(sym, era): [units]}; labels_of(era) the half-years of the era's window.  universe = pair x window x half-year blocks, hosting = the blocks that hold a
    365-day basket of any candidate, calendar = distinct calendar half-years among the hosting blocks, passers_hosting = the blocks that hold a basket of a rule-passer (passers = {(sym, era): mask})."""
    universe, host, host_p, cal = 0, set(), set(), set()
    for (sym, era), us in cells.items():
        universe += len(set(labels_of(era)) | set(l for u in us for l in u["blocks"]))
        mk = (passers or {}).get((sym, era))
        for i, u in enumerate(us):
            for lab, (n, _s) in u["blocks"].items():
                if n > 0:
                    host.add((sym, era, lab))
                    cal.add(lab)
                    if mk is not None and mk[i]:
                        host_p.add((sym, era, lab))
    return {"universe": universe, "hosting": len(host), "calendar": len(cal), "passers_hosting": len(host_p)}


# ----------------------------------------------------------------------------------------------------------------
# bootstrap over episode blocks, random-subset control
# ----------------------------------------------------------------------------------------------------------------
def era_universe(era: str, units: list) -> list:
    """The half-year labels of an era's blocks: every half-year of the window plus any observed outside it."""
    labs = set(window_labels(era))
    for u in units:
        labs.update(u["blocks"])
    return sorted(labs)


def rep_values(units: list, labels: list, mult) -> dict:
    """Per-replicate per-candidate values from a multiplicity matrix (replicates x blocks): HF (no 365-day basket in the drawn half-years), N365 and STUCK (sums with multiplicity); the nolabel cycles are always in."""
    idx = dict((lab, j) for j, lab in enumerate(labels))
    n, m = len(units), len(labels)
    a, s = np.zeros((n, m)), np.zeros((n, m))
    fa, fs = np.zeros(n), np.zeros(n)
    for i, u in enumerate(units):
        for lab, (c, d) in u["blocks"].items():
            a[i, idx[lab]] = c
            s[i, idx[lab]] = d
        nl = u.get("nolabel") or (0, 0.0)
        fa[i], fs[i] = nl[0], nl[1]
    n365 = mult @ a.T + fa[None, :]
    stuck = mult @ s.T + fs[None, :]
    return {"HF": (n365 == 0), "N365": n365, "STUCK": stuck}


def draw_mult(m: int, n_boot: int, rng) -> np.ndarray:
    """Multiplicities of a bootstrap that draws m blocks with replacement from m blocks, n_boot times: (n_boot, m) integer matrix, rows sum to m."""
    return rng.multinomial(m, np.full(m, 1.0 / m), size=n_boot).astype(float)


def seeded(seed: int, tag: str):
    return np.random.default_rng([seed, zlib.crc32(tag.encode("utf-8"))])


def ratio_reps(reps: list, masks: list) -> np.ndarray:
    """The pooled standardised ratio in every replicate: reps = [(n_boot, n) arrays], masks = [bool arrays]; nan where the denominator is not positive."""
    num = sum(R[:, np.asarray(m, dtype=bool)].sum(axis=1) for R, m in zip(reps, masks))
    den = sum(float(np.asarray(m, dtype=bool).sum()) * R.mean(axis=1) for R, m in zip(reps, masks))
    ok = den > 0
    return np.where(ok, num / np.where(ok, den, 1.0), np.nan)


def interval(vals: np.ndarray) -> tuple:
    """(lo, hi, valid replicates): the 2.5 and 97.5 percent points of the finite replicates; (None, None, 0) when there are none."""
    v = vals[np.isfinite(vals)]
    if not len(v):
        return None, None, 0
    lo, hi = np.percentile(v, [2.5, 97.5])
    return float(lo), float(hi), int(len(v))


def random_subsets(n: int, k: int, n_draw: int, rng) -> np.ndarray:
    """(n_draw, k) indices: each row a uniformly random k-subset of range(n) without replacement."""
    if k <= 0:
        return np.zeros((n_draw, 0), dtype=int)
    if k >= n:
        return np.tile(np.arange(n), (n_draw, 1))
    return np.argpartition(rng.random((n_draw, n)), k - 1, axis=1)[:, :k]


def control_draws(units: list, mask, n_draw: int, rng) -> dict:
    """The random-subset control of one cell: n_draw random subsets of the passers' size; per draw the hang-free count x and the median days beyond day 180."""
    n, k = len(units), int(sum(1 for m in mask if m))
    hf = np.array([1.0 if hang_free(u) else 0.0 for u in units])
    stuck = np.array([u["stuck"] for u in units], dtype=float)
    idx = random_subsets(n, k, n_draw, rng)
    x = hf[idx].sum(axis=1) if k else np.zeros(n_draw)
    med = np.median(stuck[idx], axis=1) if k else np.full(n_draw, np.nan)
    return {"x": x, "stuck_med": med}


# ----------------------------------------------------------------------------------------------------------------
# the analysis
# ----------------------------------------------------------------------------------------------------------------
def group_cells(units: list) -> dict:
    cells = {}
    for u in units:
        if u.get("valid"):
            cells.setdefault((u["sym"], u["era"]), []).append(u)
    for k in cells:
        cells[k].sort(key=lambda u: u["name"])
    return cells


def combos_of(cells: dict) -> tuple:
    """(both, early_only, combos): the pairs with both eras, the pairs with an early era only, and the (train, test, sym) readings."""
    syms = sorted(set(s for s, _e in cells))
    both = [s for s in syms if (s, "early") in cells and (s, "mid") in cells]
    eo = [s for s in syms if (s, "early") in cells and (s, "mid") not in cells]
    combos = []
    for s in both:
        for tr, te in (("early", "mid"), ("mid", "early"), ("early", "early"), ("mid", "mid")):
            combos.append((tr, te, s))
    for s in eo:
        combos.append(("early", "early", s))
    return both, eo, combos


def pair_record(sym: str, train: str, test: str, rule_name: str, cells: dict, boot: dict, n_ctl: int, ctl_seed: int) -> tuple:
    """(record, mask, control draws) of one rule on one pair and direction."""
    rule = RULES[rule_name]
    tu, eu = cells.get((sym, train)), cells[(sym, test)]
    thr = rule_thresholds(tu, rule)
    mask = np.array([rule_passes(u, rule, thr) for u in eu], dtype=bool)
    rec = cell_eval(eu, mask)
    rec.update({"sym": sym, "train": train, "test": test, "rule": rule_name, "thr": thr})
    R = boot[(sym, test)]["cell"]
    hf_r, n365_r, stuck_r = R["HF"].astype(float), R["N365"], R["STUCK"]
    rec["ci"] = interval(ratio_reps([hf_r], [mask]))
    hf = np.array([1.0 if hang_free(u) else 0.0 for u in eu])
    n365 = np.array([float(u["n365"]) for u in eu])
    stuck = np.array([u["stuck"] for u in eu], dtype=float)
    rec["stuck_ratio"] = pooled_ratio([(stuck, mask)])
    rec["stuck_ci"] = interval(ratio_reps([stuck_r], [mask]))
    rec["n365_ratio"] = pooled_ratio([(n365, mask)])
    rec["n365_ci"] = interval(ratio_reps([n365_r], [mask]))
    pas_stuck = [u["stuck"] for u, m in zip(eu, mask) if m]
    rec["stuck_med_pass"], rec["stuck_med_cell"] = _med(pas_stuck), _med([u["stuck"] for u in eu])
    rec["n365_mean_pass"] = float(n365[mask].mean()) if mask.any() else None
    rec["n365_mean_cell"] = float(n365.mean()) if len(n365) else None
    ctl = control_draws(eu, mask, n_ctl, seeded(ctl_seed, "%s|%s>%s|%s" % (sym, train, test, rule_name)))
    rec["exact_p"] = exact_tail([(rec["n"], rec["K"], rec["k"], rec["kh"])]) if rec["k"] else None
    if rec["k"]:
        rec["mc_reach"] = float(np.mean(ctl["x"] >= rec["kh"]))
        base = rec["base"]
        lifts = (ctl["x"] / rec["k"]) / base if base else np.full(n_ctl, np.nan)
        rec["mc_lift"] = (float(np.nanpercentile(lifts, 50)), float(np.nanpercentile(lifts, 95))) if base else (None, None)
        rec["stuck_mc_le"] = float(np.mean(ctl["stuck_med"] <= rec["stuck_med_pass"])) if rec["stuck_med_pass"] is not None else None
    else:
        rec["mc_reach"], rec["mc_lift"], rec["stuck_mc_le"] = None, (None, None), None
    rec["cost"] = cost_record(eu, mask)
    return rec, mask, ctl


def pooled_record(recs: dict, masks: dict, ctls: dict, cells: dict, boot: dict, test: str, n_ctl: int) -> dict:
    """The pooled-by-pair record of one rule and direction over the pairs in `recs` (sym -> pair record)."""
    syms = sorted(recs)
    out = {"syms": syms}
    eu = dict((s, cells[(s, test)]) for s in syms)
    hf = dict((s, np.array([1.0 if hang_free(u) else 0.0 for u in eu[s]])) for s in syms)
    n365 = dict((s, np.array([float(u["n365"]) for u in eu[s]])) for s in syms)
    stuck = dict((s, np.array([u["stuck"] for u in eu[s]], dtype=float)) for s in syms)
    out["lift"] = pooled_ratio([(hf[s], masks[s]) for s in syms])
    out["stuck_ratio"] = pooled_ratio([(stuck[s], masks[s]) for s in syms])
    out["n365_ratio"] = pooled_ratio([(n365[s], masks[s]) for s in syms])
    for tag, mode in (("cell", "cell"), ("joint", "joint")):
        out["ci_" + tag] = interval(ratio_reps([boot[(s, test)][mode]["HF"].astype(float) for s in syms], [masks[s] for s in syms]))
    out["stuck_ci"] = interval(ratio_reps([boot[(s, test)]["cell"]["STUCK"] for s in syms], [masks[s] for s in syms]))
    out["n365_ci"] = interval(ratio_reps([boot[(s, test)]["cell"]["N365"] for s in syms], [masks[s] for s in syms]))
    out["k"] = sum(recs[s]["k"] for s in syms)
    out["kh"] = sum(recs[s]["kh"] for s in syms)
    out["expected"] = sum(recs[s]["k"] * (recs[s]["base"] or 0.0) for s in syms)
    out["exact_p"] = exact_tail([(recs[s]["n"], recs[s]["K"], recs[s]["k"], recs[s]["kh"]) for s in syms])
    live = [s for s in syms if recs[s]["k"] and recs[s]["base"]]
    if live and out["expected"] > 0:
        tot = sum(ctls[s]["x"] for s in live)
        lifts = tot / out["expected"]
        out["mc"] = {"p50": float(np.percentile(lifts, 50)), "p95": float(np.percentile(lifts, 95)), "reach": float(np.mean(tot >= out["kh"]))}
    else:
        out["mc"] = {"p50": None, "p95": None, "reach": None}
    inv_cells = dict(((s, test), cells[(s, test)]) for s in syms)
    out["blocks"] = block_inventory(inv_cells, window_labels, dict(((s, test), masks[s]) for s in syms))
    costs = [recs[s]["cost"] for s in syms]
    out["cost"] = {
        "trades_med": _med([c["trades_ratio"] for c in costs]), "trades_n_ge": sum(1 for c in costs if c["trades_ratio"] is not None and c["trades_ratio"] >= P4_TRADES),
        "income_med": _med([c["income_ratio"] for c in costs]), "floor_med": _med([c["floor_ratio"] for c in costs]),
        "won": sum(1 for c in costs if c["verdict"] == "win"), "lost": sum(1 for c in costs if c["verdict"] == "loss"), "tied": sum(1 for c in costs if c["verdict"] == "tie"),
        "undecided": sum(1 for c in costs if c["verdict"] is None),
        "floor_lower": sum(1 for c in costs if c["floor_ratio"] is not None and c["floor_ratio"] < 1.0),
        "stop_pass": sum(c["stop_pass"] for c in costs), "stop_cell": sum(c["stop_cell"] for c in costs), "k": sum(c["k"] for c in costs), "n": sum(c["n"] for c in costs),
    }
    return out


def analyse(units: list, n_boot: int = BOOT_N, n_ctl: int = CTL_N, boot_seed: int = BOOT_SEED, ctl_seed: int = CTL_SEED, rules=None) -> dict:
    """Everything the report prints, from the valid units.  A['res'][rule][key] = {pairs: {sym: record}, pooled: record} for key in 'early>mid', 'mid>early' (held-out) and the same-era references; A['eo'] holds
    the early-only pairs' in-sample readings; A['flag'] the cross-era agreement of the hang-free flag."""
    rules = rules or list(RULES)
    cells = group_cells(units)
    both, eo, combos = combos_of(cells)
    boot = {}
    for era in ERAS:
        ecells = dict((s, us) for (s, e), us in cells.items() if e == era)
        if not ecells:
            continue
        labels = era_universe(era, [u for us in ecells.values() for u in us])
        m = len(labels)
        joint = draw_mult(m, n_boot, seeded(boot_seed, "joint:" + era))
        for s, us in ecells.items():
            own = draw_mult(m, n_boot, seeded(boot_seed, "cell:%s:%s" % (s, era)))
            boot[(s, era)] = {"cell": rep_values(us, labels, own), "joint": rep_values(us, labels, joint)}
    A = {"cells": cells, "both": both, "early_only": eo, "res": {}, "eo": {}, "flag": {}, "thr": {}, "n_boot": n_boot, "n_ctl": n_ctl}
    for s in both:
        A["flag"][s] = flag_agreement(cells[(s, "early")], cells[(s, "mid")])
    A["flag_pooled"] = flag_pooled([A["flag"][s] for s in both])
    for (s, e), us in cells.items():
        A["thr"][(s, e)] = dict((fld, dict((p, quantile([u[fld] for u in us], p)) for p in (0.25, 0.5, 0.75))) for fld in ("S", "q"))
    for rn in rules:
        A["res"][rn], A["eo"][rn] = {}, {}
        recs, masks, ctls = {}, {}, {}
        for tr, te, s in combos:
            key = "%s>%s" % (tr, te)
            rec, mask, ctl = pair_record(s, tr, te, rn, cells, boot, n_ctl, ctl_seed)
            recs.setdefault(key, {})[s], masks.setdefault(key, {})[s], ctls.setdefault(key, {})[s] = rec, mask, ctl
        for key, rs in recs.items():
            both_rs = dict((s, r) for s, r in rs.items() if s in both)
            eo_rs = dict((s, r) for s, r in rs.items() if s in eo)
            te = key.split(">")[1]
            if both_rs:
                A["res"][rn][key] = {"pairs": both_rs, "pooled": pooled_record(both_rs, masks[key], ctls[key], cells, boot, te, n_ctl)}
            if eo_rs:
                A["eo"][rn][key] = {"pairs": eo_rs, "pooled": pooled_record(eo_rs, masks[key], ctls[key], cells, boot, te, n_ctl)}
    return A


# ----------------------------------------------------------------------------------------------------------------
# the scorer of predict_1018hangfree, from the text of the prediction
# ----------------------------------------------------------------------------------------------------------------
def _pairs_of(A: dict, rule: str, key: str) -> dict:
    return ((A.get("res") or {}).get(rule) or {}).get(key, {}).get("pairs") or {}


def _pooled_of(A: dict, rule: str, key: str) -> dict:
    return ((A.get("res") or {}).get(rule) or {}).get(key, {}).get("pooled") or {}


def _count(pairs: dict, pred) -> int:
    return sum(1 for p in pairs.values() if pred(p))


def _lift_ge(thr):
    return lambda p: p.get("lift") is not None and p["lift"] >= thr


def score(A: dict, n_expected: int = len(PAIRS_BOTH)) -> list:
    """The six items of predict_1018hangfree scored by their own text.  Each item gets a PRIMARY reading (the most literal one; 'in both directions' is read as: each of the two held-out directions must hold) and the
    alternative readings next to it.  Returns a list of {k, text, hit, value, alts: [(label, hit, value)]}; the verdict is None (NOT SCORABLE) when fewer than `n_expected` pairs are present."""
    items = []
    present = len(_pairs_of(A, PRIMARY_RULE, DIRS[0]))

    def add(k, text, hit, value, alts):
        items.append({"k": k, "text": text, "hit": hit, "value": value, "alts": alts})
    if present < n_expected:
        for k in range(1, 7):
            add(k, "item %d" % k, None, "NOT SCORABLE: %d of %d pairs present (the thresholds are counts of the seven pairs)" % (present, n_expected), [])
        return items
    # (1) R1 q75 lifts the hang-free share to at least 2.0 x the base rate in at least 5 of 7 pairs, in both directions
    n1 = dict((d, _count(_pairs_of(A, "R1_75", d), _lift_ge(P1_LIFT))) for d in DIRS)
    both_dirs = sum(1 for s in _pairs_of(A, "R1_75", DIRS[0]) if all(_lift_ge(P1_LIFT)(_pairs_of(A, "R1_75", d).get(s, {})) for d in DIRS))
    nothin = dict((d, _count(_pairs_of(A, "R1_75", d), lambda p: _lift_ge(P1_LIFT)(p) and not p.get("thin"))) for d in DIRS)
    hit1 = all(n1[d] >= P1_PAIRS for d in DIRS)
    add(1, "R1 at the q75 lifts the hang-free share to at least %.1f times the base rate in at least %d of %d pairs, in both directions" % (P1_LIFT, P1_PAIRS, n_expected), hit1,
        "; ".join("%s: %d of %d pairs" % (d, n1[d], n_expected) for d in DIRS),
        [("B: a pair counts only if BOTH directions lift >= %.1f, at least %d such pairs" % (P1_LIFT, P1_PAIRS), both_dirs >= P1_PAIRS, "%d pairs" % both_dirs),
         ("C: a thin cell (fewer than %d passers) does not count" % THIN_MIN, all(nothin[d] >= P1_PAIRS for d in DIRS), "; ".join("%s: %d" % (d, nothin[d]) for d in DIRS))])
    # (2) R2 q25 lifts at least 1.5 times in at least 4 of 7 pairs
    n2 = dict((d, _count(_pairs_of(A, "R2_25", d), _lift_ge(P2_LIFT))) for d in DIRS)
    both2 = sum(1 for s in _pairs_of(A, "R2_25", DIRS[0]) if all(_lift_ge(P2_LIFT)(_pairs_of(A, "R2_25", d).get(s, {})) for d in DIRS))
    add(2, "R2 at the q25 lifts the hang-free share at least %.1f times in at least %d of %d pairs (read on the held-out era, each direction)" % (P2_LIFT, P2_PAIRS, n_expected),
        all(n2[d] >= P2_PAIRS for d in DIRS), "; ".join("%s: %d of %d pairs" % (d, n2[d], n_expected) for d in DIRS),
        [("A: in the early>mid direction alone", n2[DIRS[0]] >= P2_PAIRS, "%d" % n2[DIRS[0]]), ("A: in the mid>early direction alone", n2[DIRS[1]] >= P2_PAIRS, "%d" % n2[DIRS[1]]),
         ("B: a pair counts only if both directions lift", both2 >= P2_PAIRS, "%d pairs" % both2)])
    # (3) R3 lifts at least 2.5 times but leaves fewer than 5 candidates per pair in more than half of the pairs
    pl3 = dict((d, _pooled_of(A, "R3", d).get("lift")) for d in DIRS)
    thin3 = dict((d, _count(_pairs_of(A, "R3", d), lambda p: p.get("k", 0) < P3_THIN)) for d in DIRS)
    maj3 = dict((d, _count(_pairs_of(A, "R3", d), _lift_ge(P3_LIFT))) for d in DIRS)
    hit3 = all(pl3[d] is not None and pl3[d] >= P3_LIFT and thin3[d] * 2 > n_expected for d in DIRS)
    add(3, "R3 lifts at least %.1f times (pooled by pair) but leaves fewer than %d candidates per pair in more than half of the pairs" % (P3_LIFT, P3_THIN), hit3,
        "; ".join("%s: pooled lift %s, %d of %d pairs with fewer than %d passers" % (d, _f(pl3[d]), thin3[d], n_expected, P3_THIN) for d in DIRS),
        [("A: the lift condition read per pair (at least %d of %d pairs lift >= %.1f)" % (P2_PAIRS, n_expected, P3_LIFT), all(maj3[d] >= P2_PAIRS and thin3[d] * 2 > n_expected for d in DIRS),
          "; ".join("%s: %d pairs" % (d, maj3[d]) for d in DIRS))])
    # (4) the rule-passers trade at least 1.5 times the cell median
    t4 = dict((d, _pooled_of(A, PRIMARY_RULE, d).get("cost", {}).get("trades_med")) for d in DIRS)
    c4 = dict((d, _pooled_of(A, PRIMARY_RULE, d).get("cost", {}).get("trades_n_ge")) for d in DIRS)
    alt4 = []
    for rn in ("R2_25", "R3"):
        tt = dict((d, _pooled_of(A, rn, d).get("cost", {}).get("trades_med")) for d in DIRS)
        alt4.append(("rule %s instead of %s" % (rn, PRIMARY_RULE), all(tt[d] is not None and tt[d] >= P4_TRADES for d in DIRS), "; ".join("%s: x%s" % (d, _f(tt[d])) for d in DIRS)))
    alt4.append(("B: at least %d of %d pairs trade >= %.1f times the cell median" % (P2_PAIRS, n_expected, P4_TRADES), all((c4[d] or 0) >= P2_PAIRS for d in DIRS), "; ".join("%s: %s pairs" % (d, c4[d]) for d in DIRS)))
    add(4, "the rule-passers (%s) trade at least %.1f times the cell median (median over pairs of the ratio of medians)" % (PRIMARY_RULE, P4_TRADES), all(t4[d] is not None and t4[d] >= P4_TRADES for d in DIRS),
        "; ".join("%s: x%s" % (d, _f(t4[d])) for d in DIRS), alt4)
    # (5) the yearly ratio of the passers is NOT better than the cell median in at least 4 of 7 pairs while their floor is lower in at least 5 of 7
    nb = dict((d, _count(_pairs_of(A, PRIMARY_RULE, d), lambda p: p.get("cost", {}).get("verdict") != "win")) for d in DIRS)
    fl = dict((d, _count(_pairs_of(A, PRIMARY_RULE, d), lambda p: p.get("cost", {}).get("floor_ratio") is not None and p["cost"]["floor_ratio"] < 1.0)) for d in DIRS)
    alt5 = []
    for rn in ("R2_25", "R3"):
        nb2 = dict((d, _count(_pairs_of(A, rn, d), lambda p: p.get("cost", {}).get("verdict") != "win")) for d in DIRS)
        fl2 = dict((d, _count(_pairs_of(A, rn, d), lambda p: p.get("cost", {}).get("floor_ratio") is not None and p["cost"]["floor_ratio"] < 1.0)) for d in DIRS)
        alt5.append(("rule %s instead of %s" % (rn, PRIMARY_RULE), all(nb2[d] >= P5_NOT_BETTER and fl2[d] >= P5_FLOOR_LOWER for d in DIRS),
                     "; ".join("%s: not better %d, floor lower %d" % (d, nb2[d], fl2[d]) for d in DIRS)))
    add(5, "the yearly ratio of the passers (%s) against the cell median on the held-out era is NOT better in at least %d of %d pairs while their floor is lower in at least %d of %d" % (
        PRIMARY_RULE, P5_NOT_BETTER, n_expected, P5_FLOOR_LOWER, n_expected), all(nb[d] >= P5_NOT_BETTER and fl[d] >= P5_FLOOR_LOWER for d in DIRS),
        "; ".join("%s: not better in %d, floor lower in %d" % (d, nb[d], fl[d]) for d in DIRS), alt5)
    # (6) the random-subset control of the same share reproduces less than half of the rule's lift
    rl = dict((d, _pooled_of(A, PRIMARY_RULE, d).get("lift")) for d in DIRS)
    c50 = dict((d, (_pooled_of(A, PRIMARY_RULE, d).get("mc") or {}).get("p50")) for d in DIRS)
    c95 = dict((d, (_pooled_of(A, PRIMARY_RULE, d).get("mc") or {}).get("p95")) for d in DIRS)
    ep = dict((d, _pooled_of(A, PRIMARY_RULE, d).get("exact_p")) for d in DIRS)

    def share(c, r):
        return c / r if (c is not None and r) else None
    s50 = dict((d, share(c50[d], rl[d])) for d in DIRS)
    s95 = dict((d, share(c95[d], rl[d])) for d in DIRS)
    exc = dict((d, ((c50[d] - 1.0) / (rl[d] - 1.0)) if (c50[d] is not None and rl[d] is not None and rl[d] > 1.0) else None) for d in DIRS)
    add(6, "the random-subset control of the same share (%s) reproduces less than half of the rule's lift (median control lift over the rule's pooled lift)" % PRIMARY_RULE,
        all(s50[d] is not None and s50[d] < P6_SHARE for d in DIRS), "; ".join("%s: control %s / rule %s = %s" % (d, _f(c50[d]), _f(rl[d]), _f(s50[d], "%.2f")) for d in DIRS),
        [("A: the 95th percentile of the random subsets over the rule's lift", all(s95[d] is not None and s95[d] < P6_SHARE for d in DIRS), "; ".join("%s: %s" % (d, _f(s95[d], "%.2f")) for d in DIRS)),
         ("B: the control's EXCESS over 1 against the rule's excess (lift - 1)", all(exc[d] is not None and exc[d] < P6_SHARE for d in DIRS), "; ".join("%s: %s" % (d, _f(exc[d], "%.2f")) for d in DIRS)),
         ("C: the exact pooled tail of the random subsets reaching the rule's count is at most 0.05", all(ep[d] is not None and ep[d] <= 0.05 for d in DIRS), "; ".join("%s: p = %s" % (d, _f(ep[d], "%.3f")) for d in DIRS))])
    return items


def score_lines(items: list) -> list:
    L = []
    for it in items:
        tag = "NOT SCORABLE" if it["hit"] is None else ("HIT " if it["hit"] else "MISS")
        L.append("%s (%d) %s: %s" % (tag, it["k"], it["text"], it["value"]))
        for lab, hit, val in it["alts"]:
            L.append("      alternative reading %s -> %s (%s)" % (lab, "HIT" if hit else "MISS", val))
    return L


def decision_line(items: list, A: dict) -> str:
    """The AMENDED decision rule (the operator's word of 18.10 18:35): design a campaign (step 2) if and only if item (1) holds in both directions; turnover is information, not a gate."""
    it1 = items[0]
    tr = dict((d, _pooled_of(A, PRIMARY_RULE, d).get("cost", {}).get("trades_med")) for d in DIRS)
    info = "information only, NOT a gate: the passers of %s trade x%s the cell median (%s) and x%s (%s)" % (PRIMARY_RULE, _f(tr[DIRS[0]]), DIRS[0], _f(tr[DIRS[1]]), DIRS[1])
    if it1["hit"] is None:
        return "AMENDED DECISION (operator 18.10 18:35, the turnover clause withdrawn): NOT DECIDABLE here (%s); %s" % (it1["value"], info)
    if it1["hit"]:
        return "AMENDED DECISION (operator 18.10 18:35, the turnover clause withdrawn): item (1) HOLDS in both directions -> DESIGN the campaign of step 2 (a design, not a run; farm only inside its budget; the operator's word); %s" % info
    return "AMENDED DECISION (operator 18.10 18:35, the turnover clause withdrawn): item (1) does NOT hold in both directions -> no step 2; the negative result goes to FINDINGS and the passport gate stays as it is; %s" % info


# ----------------------------------------------------------------------------------------------------------------
# collection of the corpus
# ----------------------------------------------------------------------------------------------------------------
def collect(syms, eras=ERAS, use_cache: bool = True, log=print, listing=None, hooks: dict = None, draw_loader=None, pool: str = POOL, cache_dir: str = CACHE_DIR) -> tuple:
    """(units, info, entries): every candidate document of the draw turned into a unit (cached), with the listing info."""
    entries, info = list_docs(syms, eras, pool=pool, listing=listing, draw_loader=draw_loader)
    units, t0 = [], time.time()
    for i, e in enumerate(entries):
        units.append(doc_result(e, cache_dir=cache_dir, use_cache=use_cache, hooks=hooks))
        if (i + 1) % 100 == 0:
            log("[T-612] %d / %d documents, %.0f s" % (i + 1, len(entries), time.time() - t0))
    return units, info, entries


def corpus_rows(units: list, info: dict) -> list:
    """The corpus table rows: per (pair, era) the draw, documents found, valid, refused (with reasons), missing, extra, p15 duplicates, the hang-free count, stop-outs, hang-free-and-stopped, short tapes, patch mismatches."""
    rows = []
    for (sym, era), inf in sorted(info.items()):
        us = [u for u in units if u["sym"] == sym and u["era"] == era]
        ok = [u for u in us if u.get("valid")]
        refused = [(u["name"], u["reason"]) for u in us if not u.get("valid")]
        rows.append({"sym": sym, "era": era, "draw": inf["draw"], "found": inf["found"], "valid": len(ok), "refused": refused, "missing": len(inf["missing"]), "extra": len(inf["extra"]),
                     "p15_dup": inf["p15_dup"], "p15_orphan": inf["p15_orphan"], "hf": sum(1 for u in ok if hang_free(u)), "stopped": sum(1 for u in ok if u["stopped"]),
                     "hf_stopped": sum(1 for u in ok if u["stopped"] and hang_free(u)), "short": sum(1 for u in ok if u["short"]), "patch_diff": sum(1 for u in ok if not u["patch_same"]),
                     "src": dict((s, sum(1 for u in ok if u["money_src"] == s)) for s in ("own", "t509", "fresh"))})
    return rows


# ----------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------
def _ci(c, spec="%.2f"):
    if not c or c[0] is None:
        return "[n/a]"
    return ("[" + spec + ", " + spec + "]") % (c[0], c[1])


def render(A: dict, rows: list, units: list, argv_text: str = "", when: str = None, entries: int = 0) -> str:
    when = when or time.strftime("%d.%m.%Y %H:%M")
    cells = A["cells"]
    L = ["T-612 STEP 1: A STRUCTURAL RULE ON THE CONFIGURATION AGAINST THE HANG-FREE FLAG, BOTH DIRECTIONS BETWEEN THE TWO HISTORY ERAS",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t612_hangfree_rules.py %s` from %d run documents of logs/t485_hist/pool (f_<hex> unselected fresh candidates of logs/t509/fresh_<SYM>.json, "
         "seed 1004), script md5 %s, schema %d; money cells from logs/t509/metrics_fresh_<SYM>.json (stamp-validated, METRIC_V 2) or t514 cell_metric; bootstrap %d replicates (seed %d), random-subset control %d draws (seed %d); "
         "predictions: docs/tasks.yaml T-612 predict_1018hangfree (written 18:10 18.10 before this step ran) as amended by note_1018words (18:35 18.10). ZERO engine time." % (
             when, argv_text or "--run", entries or len(units), code_fingerprint(), SCHEMA, A["n_boot"], BOOT_SEED, A["n_ctl"], CTL_SEED), ""]
    L.append("DEFINITIONS (fixed before any outcome was read; the docstring of the script has them in full): S, T = geometric means of the buy and sell BASE step and take (the first-knee fields; tier add-ons left out, frozen at the champion's")
    L.append("  value for every candidate); q = T/S; HANG-FREE = no cycle of 365 days or more (an open cycle counts at its age at the tape end); R1 = S >= q75 (sensitivity q50); R2 = q <= q25 (sensitivity q50); R3 = R1 q75 AND R2 q25;")
    L.append("  quantiles by linear interpolation, inclusive; thresholds come from the TRAINING era's cell, but S and q are properties of the CONFIG and the draw is the same in both eras, so the thresholds and the passers do NOT depend on the era:")
    L.append("  what is trained and tested is only the OUTCOME ('early>mid' = thresholds from the early cell, hang-free read on the mid documents).  LIFT = hang-free share of the passers / hang-free share of the cell; pooled by pair =")
    L.append("  sum of the passers' hang-free counts / sum over pairs of (passers x base rate).  Nothing is searched: the quantiles were named before any outcome.  S and T are NOMINAL (the pool route is adaptive: the engine rescales")
    L.append("  step and take every H1 bar by the volatility ratio); static twins exist only for EURCAD, USDJPY, GBPCHF and are not used here.")
    L.append("")
    L.append("CORPUS (candidates of the draw -> documents found -> valid; per pair and era)")
    L.append("  %-7s %-5s %5s %6s %6s %5s %7s %5s %4s %9s %8s %6s %5s %8s %s" % ("pair", "era", "draw", "found", "valid", "miss", "refused", "extra", "p15", "hang-free", "stopped", "hf&so", "short", "patch!=", "money src (own/t509/fresh)"))
    for r in rows:
        L.append("  %-7s %-5s %5d %6d %6d %5d %7d %5d %4d %4d %4.0f%% %8d %6d %5d %8d %d/%d/%d" % (
            r["sym"], r["era"], r["draw"], r["found"], r["valid"], r["missing"], len(r["refused"]), r["extra"], r["p15_dup"], r["hf"], 100.0 * r["hf"] / r["valid"] if r["valid"] else 0.0,
            r["stopped"], r["hf_stopped"], r["short"], r["patch_diff"], r["src"]["own"], r["src"]["t509"], r["src"]["fresh"]))
    for r in rows:
        for nm, why in r["refused"][:5]:
            L.append("    refused %s %s %s: %s" % (r["sym"], r["era"], nm, why))
    L.append("  p15 = the ceiling-15 re-runs of the SAME candidate (excluded, never counted twice); extra = f_ files that are not in the draw (excluded); hf&so = hang-free AND stopped out (a hang-free flag bought by dying is")
    L.append("  not hang-freedom); short = tape under %.0f%% of the nominal window; patch!= = the document's config_patch differs from logs/t509/fresh_<SYM>.json (the document is the truth)." % (100 * SHORT_COVER))
    L.append("  Early-only pairs (%s) have no held-out era: they appear only in the in-sample reference table and are NOT scored." % ", ".join(A["early_only"]) if A["early_only"] else "  Every pair present has both eras.")
    L.append("")
    L.append("THRESHOLDS OF THE DRAW (identical for both eras when the candidate sets match; S in pips, q = take/step)")
    L.append("  %-7s %-5s %4s | %8s %8s %8s | %8s %8s %8s" % ("pair", "era", "n", "S q25", "S q50", "S q75", "q q25", "q q50", "q q75"))
    for (s, e) in sorted(cells):
        t = A["thr"][(s, e)]
        L.append("  %-7s %-5s %4d | %8.2f %8.2f %8.2f | %8.3f %8.3f %8.3f" % (s, e, len(cells[(s, e)]), t["S"][0.25], t["S"][0.5], t["S"][0.75], t["q"][0.25], t["q"][0.5], t["q"][0.75]))
    for s in A["both"]:
        ne, nm_ = set(u["name"] for u in cells[(s, "early")]), set(u["name"] for u in cells[(s, "mid")])
        if ne != nm_:
            L.append("  %s: candidate sets DIFFER between the eras (%d only early, %d only mid): the thresholds differ and the training cell is the one named in each direction" % (s, len(ne - nm_), len(nm_ - ne)))
    L.append("")
    L.append("THE HANG-FREE FLAG ON ITS OWN, ACROSS ERAS (candidates with a valid document on both eras; a rule here is 'hang-free on the other era')")
    L.append("  %-7s %4s | %4s %4s %4s %4s | %6s | lift early->mid %-6s lift mid->early" % ("pair", "n", "hf/hf", "hf/-", "-/hf", "-/-", "phi", ""))
    for s in A["both"]:
        f = A["flag"][s]
        L.append("  %-7s %4d | %5d %4d %4d %4d | %6s | %-20s %s" % (s, f["n"], f["n11"], f["n10"], f["n01"], f["n00"], _f(f["phi"], "%+.2f"), _f(f["lift_em"]), _f(f["lift_me"])))
    L.append("  %-7s %4d | %5d %4d %4d %4d | %6s | %s" % ("POOLED", sum(A["flag"][s]["n"] for s in A["both"]), sum(A["flag"][s]["n11"] for s in A["both"]), sum(A["flag"][s]["n10"] for s in A["both"]),
                                                           sum(A["flag"][s]["n01"] for s in A["both"]), sum(A["flag"][s]["n00"] for s in A["both"]), "", "lift pooled by pair (both directions): %s" % _f(A.get("flag_pooled"))))
    L.append("  columns: (hang-free early / hang-free mid): both, early only, mid only, neither.  lift early->mid = P(hang-free on mid | hang-free on early) / P(hang-free on mid).")
    L.append("")
    for rn in A["res"]:
        for key in DIRS:
            blk = A["res"][rn].get(key)
            if not blk:
                continue
            L.extend(rule_table(rn, key, blk))
    for rn in A["res"]:
        for key in SAME:
            blk = A["res"][rn].get(key)
            if blk and rn in ("R1_75", "R2_25", "R3"):
                L.extend(rule_table(rn, key, blk, same=True))
    if any(A["eo"][rn] for rn in A["eo"]):
        L.append("EARLY-ONLY PAIRS, IN-SAMPLE REFERENCE (thresholds and outcome from the same early cell; no held-out era; NOT scored)")
        for rn in A["eo"]:
            for key, blk in A["eo"][rn].items():
                L.append("  %-6s %s" % (rn, "  ".join("%s %d/%d hf of %d pass (base %s, lift %s)" % (s, r["kh"], r["k"], r["n"], _f(r["base"]), _f(r["lift"])) for s, r in sorted(blk["pairs"].items()))))
                p = blk["pooled"]
                L.append("         pooled lift %s %s over %d pairs; exact random-subset tail %s" % (_f(p["lift"]), _ci(p["ci_cell"]), len(p["syms"]), _f(p["exact_p"], "%.3f")))
        L.append("")
    items = score(A)
    L.append("SCORED PREDICTIONS (predict_1018hangfree, by their own text; primary reading = the most literal, 'in both directions' read as: each of the two held-out directions must hold; alternatives printed beside it)")
    L.append("  READINGS: items 4-6 and the decision are read on %s (the rule of item 1); (3) = pooled lift of R3 >= 2.5 AND at least 4 of 7 pairs with fewer than 5 passers; (4) = median over pairs of the ratio of medians of trades;" % PRIMARY_RULE)
    L.append("  (5) 'not better' = the tie-band verdict is loss or tie, 'floor lower' = ratio under 1.0; (6) = median control lift over the rule's pooled lift, strictly under 0.5; alternatives A (one direction), B (a pair must hold in both), C (thin cells out)")
    L.extend(score_lines(items))
    L.append("")
    L.append(decision_line(items, A))
    L.append("")
    L.extend(caveat_lines(A, units))
    return "\n".join(L)


def rule_table(rn: str, key: str, blk: dict, same: bool = False) -> list:
    tr, te = key.split(">")
    L = ["RULE %s - %s | %s | thresholds from the %s cell, outcome read on the %s documents" % (rn, RULE_TEXT[rn], "SAME-ERA REFERENCE (in-sample)" if same else "HELD-OUT", tr, te)]
    L.append("  %-7s %5s %4s %5s %8s | %8s %7s %-15s %4s | %8s | %8s %-13s" % ("pair", "cell", "hf", "pass", "hf/pass", "base", "lift", "block CI 95%", "thin", "exact p", "MC reach", "MC lift p50/p95"))
    for s, r in sorted(blk["pairs"].items()):
        L.append("  %-7s %5d %4d %5d %8s | %8s %7s %-15s %4s | %8s | %8s %s" % (s, r["n"], r["K"], r["k"], "%d/%d" % (r["kh"], r["k"]), _f(r["base"]), _f(r["lift"]), _ci(r["ci"]), "THIN" if r["thin"] else "-",
                                                                           _f(r["exact_p"], "%.3f"), _f(r["mc_reach"], "%.3f"), "%s/%s" % (_f(r["mc_lift"][0]), _f(r["mc_lift"][1]))))
    p = blk["pooled"]
    inv = p["blocks"]
    L.append("  POOLED BY PAIR (%d pair(s)): passers %d, hang-free passers %d, expected at the base rates %.1f | lift %s, block CI (cells independent) %s, (one calendar draw) %s | exact random-subset tail %s | MC reach %s, MC lift p50/p95 %s/%s" % (
        len(p["syms"]), p["k"], p["kh"], p["expected"], _f(p["lift"]), _ci(p["ci_cell"]), _ci(p["ci_joint"]), _f(p["exact_p"], "%.3f"), _f(p["mc"]["reach"], "%.3f"), _f(p["mc"]["p50"]), _f(p["mc"]["p95"])))
    L.append("  independent episode blocks behind the pooled figure: %d pair-window-half-year blocks in the universe, %d host a 365-day basket of some candidate, %d host a basket of a passer, %d distinct calendar half-years host any" % (
        inv["universe"], inv["hosting"], inv["passers_hosting"], inv["calendar"]))
    L.append("  (block CI = percentile interval of the resampled ratio; a resample holds fewer distinct half-years, so its base rate is higher and the interval need not be centred on the point value)")
    L.append("  HANG YARDSTICKS of the passers against the cell (days beyond day 180 and baskets of 365 days or more; lower is better; ratio = passers' mean / cell mean, block CI)")
    L.append("  %-7s | %9s %9s %7s %-15s %9s | %9s %9s %7s %-15s" % ("pair", "stuck med", "cell med", "ratio", "block CI", "MC <= med", "n365 pass", "n365 cell", "ratio", "block CI"))
    for s, r in sorted(blk["pairs"].items()):
        L.append("  %-7s | %9s %9s %7s %-15s %9s | %9s %9s %7s %-15s" % (s, _f(r["stuck_med_pass"], "%.0f"), _f(r["stuck_med_cell"], "%.0f"), _f(r["stuck_ratio"]), _ci(r["stuck_ci"]), _f(r["stuck_mc_le"], "%.3f"),
                                                                           _f(r["n365_mean_pass"], "%.2f"), _f(r["n365_mean_cell"], "%.2f"), _f(r["n365_ratio"]), _ci(r["n365_ci"])))
    L.append("  %-7s | %9s %9s %7s %-15s %9s | %9s %9s %7s %-15s" % ("POOLED", "", "", _f(p["stuck_ratio"]), _ci(p["stuck_ci"]), "", "", "", _f(p["n365_ratio"]), _ci(p["n365_ci"])))
    L.append("  COST of the passers against the median of the same cell (paired by pair-era; trades is a column, not a gate; income = liquidation income; the half of income/floor that moved is named)")
    L.append("  %-7s %4s | %7s %7s %6s | %9s %9s %6s %-5s | %9s %9s %6s %-5s | %9s %9s %-6s | %5s %5s %5s" % (
        "pair", "k", "trd pas", "trd cel", "x", "income p", "income c", "x", "move", "floor p", "floor c", "x", "move", "yearly p", "yearly c", "verdict", "so pa", "so ce", "hf&so"))
    for s, r in sorted(blk["pairs"].items()):
        c = r["cost"]
        L.append("  %-7s %4d | %7s %7s %6s | %9s %9s %6s %-5s | %9s %9s %6s %-5s | %9s %9s %-6s | %2d/%-2d %2d/%-2d %2d/%-2d" % (
            s, c["k"], _f(c["trades_pass"], "%.0f"), _f(c["trades_cell"], "%.0f"), _f(c["trades_ratio"]), _f(c["income_pass"], "%.0f"), _f(c["income_cell"], "%.0f"), _f(c["income_ratio"]), c["income_move"],
            _f(c["floor_pass"], "%.0f"), _f(c["floor_cell"], "%.0f"), _f(c["floor_ratio"]), c["floor_move"], _f(c["yearly_pass"], "%.3f"), _f(c["yearly_cell"], "%.3f"), c["verdict"] or "n/a",
            c["stop_pass"], c["k"], c["stop_cell"], c["n"], c["hfstop_pass"], c["hfstop_cell"]))
    pc = p["cost"]
    L.append("  POOLED: paired yearly-ratio verdict against the cell median: won %d / lost %d / tied %d (undecided %d) of %d pairs | median over pairs: trades x%s, income x%s, floor x%s | floor lower in %d pairs | "
             "%d of %d pairs trade >= %.1f x the cell | stop-outs %d of %d passers against %d of %d candidates in the cells" % (
                 pc["won"], pc["lost"], pc["tied"], pc["undecided"], len(p["syms"]), _f(pc["trades_med"]), _f(pc["income_med"]), _f(pc["floor_med"]), pc["floor_lower"], pc["trades_n_ge"], len(p["syms"]), P4_TRADES,
                 pc["stop_pass"], pc["k"], pc["stop_cell"], pc["n"]))
    L.append("")
    return L


def caveat_lines(A: dict, units: list) -> list:
    inv = block_inventory(A["cells"], window_labels)
    short = sum(1 for u in units if u.get("valid") and u["short"])
    stopped = sum(1 for u in units if u.get("valid") and u["stopped"])
    L = ["CAVEATS (typed: a DEBT is cured by a re-run that is owned by a task; a ГРАНИЦА КОРПУСА no run can cure)",
         "  ГРАНИЦА КОРПУСА: over the %d pair-era cells read here %d pair-window-half-year blocks host a 365-day basket of some candidate and only %d calendar half-years host any (the scout's count: 83 blocks and 21 calendar half-years), so the" % (len(A["cells"]), inv["hosting"], inv["calendar"]),
         "  independent observations behind every lift are the few price episodes, not the candidates; pairs share the episodes (the 'one calendar draw' interval is the honest-er one).  The window of each era is ONE price path.",
         "  ГРАНИЦА КОРПУСА: the pool route is ADAPTIVE (volatility-scaled step and take per H1 bar) and S, T are NOMINAL; the live bots run static (static twins exist for EURCAD, USDJPY, GBPCHF only, not used here; a static re-run of a draw would cure it for a pair but is an engine run, outside step 1, and no task owns it yet).",
         "  ГРАНИЦА КОРПУСА: the real EA is unverified against MT5 for every number here (T-243: no MT5 oracle); the clone models the spread but NOT the slippage (T-155), so the money of a high-turnover candidate is an UPPER estimate -",
         "  turnover is printed everywhere and is not treated as a veto (operator, 18.10 18:35).  Part of the income gain of a hang-free candidate is the end mark of the very baskets the yardstick counts.",
         "  NOTE (neither kind of caveat, a count): %d valid documents carry the short-tape flag and %d the stop-out flag; a hang-free flag bought by an early stop-out or a short tape is not hang-freedom - see the hf&so and short columns of the corpus table." % (short, stopped),
         "  The operator's second point (the profit sits in deep baskets whose threshold is the stop-out) is a request to read RISK: the tables carry the floor and the document's own stop-out flag (stop_out.outcome.stopped_out, at the run's own stop-out level) per rule.",
         "  Thresholds are quantiles of the draw, and a lift is read on 7 pairs: an interval that excludes 1 on a pooled lift says nothing about a single pair; no quantile was searched (R1/R2 at q50 are the pre-announced sensitivities)."]
    return L


# ----------------------------------------------------------------------------------------------------------------
# status, validation, run
# ----------------------------------------------------------------------------------------------------------------
def status(syms, eras=ERAS, cache_dir: str = CACHE_DIR, log=print, pool: str = POOL, listing=None, draw_loader=None) -> dict:
    entries, info = list_docs(syms, eras, pool=pool, listing=listing, draw_loader=draw_loader)
    out = {}
    for e in entries:
        c = os.path.join(cache_dir, e["key"] + ".json")
        hit = False
        if os.path.exists(c):
            try:
                with io.open(c, encoding="utf-8") as f:
                    m = json.load(f).get("meta") or {}
                st = os.stat(e["path"])
                hit = m.get("params") == params_fingerprint() and m.get("src_size") == st.st_size and m.get("src_mtime_ns") == st.st_mtime_ns
            except (OSError, ValueError):
                hit = False
        o = out.setdefault((e["sym"], e["era"]), [0, 0])
        o[0] += 1
        o[1] += 1 if hit else 0
    for k in sorted(out):
        log("[T-612] %s %-5s: %d documents, %d cached for this script" % (k[0], k[1], out[k][0], out[k][1]))
    return out


def validate(n: int, syms, log=print, seed: int = 612, entries=None, hooks: dict = None, fresh_book=None, cache_dir: str = CACHE_DIR) -> int:
    """Recompute a seeded sample of N documents from scratch (yardsticks AND money, the money from t514 cell_metric) and compare with what the caches give (this module's unit cache, the T-509 money cells).
    Returns 0 when every compared number agrees to 1e-9 relative."""
    import random
    if entries is None:
        entries, _info = list_docs(syms)
    rnd = random.Random(seed)
    pick = rnd.sample(entries, min(n, len(entries)))
    worst, bad = 0.0, []
    t0 = time.time()
    for e in pick:
        cached = doc_result(e, cache_dir=cache_dir, hooks=hooks)
        fresh_hooks = dict(hooks or {}, money=fresh_book or (lambda sym: MoneyBook(sym, mode="fresh")))
        fresh = doc_result(e, cache_dir=cache_dir, use_cache=False, write_cache=False, hooks=fresh_hooks)
        diffs = []
        for fld in ("S", "T", "q", "n365", "stuck", "life_max", "trades", "income", "floor", "yearly", "n_cycles", "n_open"):
            a, b = cached.get(fld), fresh.get(fld)
            if a is None and b is None:
                continue
            if a is None or b is None:
                diffs.append((fld, a, b, 1.0))
                continue
            d = abs(a - b) / max(1.0, abs(b))
            worst = max(worst, d)
            if d > 1e-9:
                diffs.append((fld, a, b, d))
        if cached.get("blocks") != fresh.get("blocks"):
            diffs.append(("blocks", None, None, 1.0))
        log("[T-612] validate %s %s %s: money %s -> %s" % (e["sym"], e["era"], e["name"], cached.get("money_src"), "OK" if not diffs else "DIFF %r" % (diffs[:3],)))
        if diffs:
            bad.append((e["key"], diffs[:3]))
    log("[T-612] validate: %d documents recomputed from scratch in %.0f s, largest relative deviation %.3g, %d documents differ" % (len(pick), time.time() - t0, worst, len(bad)))
    return 1 if bad else 0


def run(syms, eras=ERAS, use_cache: bool = True, write: str = None, log=print, n_boot: int = BOOT_N, argv_text: str = "") -> int:
    import t508_floor_levers as T8
    if dict((k, tuple(v)) for k, v in T8.COMMON_ERA.items()) != dict((k, tuple(v)) for k, v in ERA_WINDOW.items()):
        raise SystemExit("[T-612] the eras of t508_floor_levers.COMMON_ERA differ from this module's windows: refusing (a window drift)")
    units, info, entries = collect(syms, eras, use_cache=use_cache, log=log)
    A = analyse(units, n_boot=n_boot)
    text = render(A, corpus_rows(units, info), units, argv_text=argv_text, entries=len(entries))
    if write:
        os.makedirs(os.path.dirname(os.path.abspath(write)), exist_ok=True)
        with io.open(write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
        log("[T-612] report written: %s" % write)
    else:
        print(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--run", action="store_true", help="read the documents (cached in logs/t612), analyse, print or write the report")
    ap.add_argument("--status", action="store_true", help="documents per pair and era and how many are cached for this script")
    ap.add_argument("--validate", type=int, default=0, help="recompute N seeded documents from scratch and compare with the caches")
    ap.add_argument("--syms", default=",".join(ALL_PAIRS))
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--no-cache", action="store_true", help="ignore logs/t612 document caches and recompute (the money cells still come from their stamp-validated stores)")
    ap.add_argument("--boot", type=int, default=BOOT_N, help="bootstrap replicates")
    ap.add_argument("--write", default=None, help="write the report to this path")
    return ap


# ----------------------------------------------------------------------------------------------------------------
# the self-test: a SYNTHETIC corpus whose steps, takes, hangs, trades and stop-outs are known by hand
# ----------------------------------------------------------------------------------------------------------------
def _unit(sym, era, name, S, T, hang=None, trades=100, income=10.0, floor=100.0, yearly=0.1, stopped=False):
    """A synthetic unit: buy = sell = S and T (so S, T are the integers themselves and q = T/S); hang = {half-year label: (baskets of 365 days, days beyond day 180)}."""
    hang = hang or {}
    g = geometry({}, {STEP_FIELDS[0]: S, STEP_FIELDS[1]: S, TAKE_FIELDS[0]: T, TAKE_FIELDS[1]: T})
    return {"valid": True, "reason": "", "sym": sym, "era": era, "name": name, "S": g["S"], "T": g["T"], "q": g["q"], "n365": sum(v[0] for v in hang.values()), "stuck": sum(v[1] for v in hang.values()),
            "life_max": 0.0, "blocks": dict((k, [v[0], v[1]]) for k, v in hang.items()), "nolabel": [0, 0.0], "n_cycles": trades, "n_open": 0, "trades": trades, "income": income, "floor": floor, "yearly": yearly,
            "money_src": "own", "stopped": stopped, "cover": 1.0, "short": False, "run_id": "abcdef12", "patch_same": True}


A_ST = [(10, 5), (20, 40), (30, 15), (40, 8), (50, 10), (60, 30), (70, 14), (80, 80), (90, 9)]     # S, T of candidates c1..c9: q = .5 2 .5 .2 .2 .5 .2 1 .1
A_EARLY = {1: {"2011H1": (1, 100.0)}, 2: {"2011H1": (1, 50.0)}, 5: {"2012H2": (2, 300.0)}, 6: {"2013H1": (1, 10.0)}, 8: {"2011H1": (1, 5.0)}}      # hang-free early: c3 c4 c7 c9
A_MID = {3: {"2016H1": (1, 200.0)}, 4: {"2016H1": (2, 60.0)}, 6: {"2019H2": (1, 1.0)}, 7: {"2016H1": (1, 30.5)}}                                    # hang-free mid: c1 c2 c5 c8 c9
A_TRADES = [100, 200, 300, 400, 500, 600, 700, 800, 900]
A_INCOME = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0]
A_FLOOR = [100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 50.0, 50.0, 50.0]
A_YEARLY = [0.10, 0.12, 0.15, 0.20, 0.25, 0.30, 0.50, 0.60, 0.70]
A_STOP = (2, 9)


def _fixture_a(sym="AAAAAA"):
    out = {"early": [], "mid": []}
    for era, hang in (("early", A_EARLY), ("mid", A_MID)):
        for i, (s, t) in enumerate(A_ST):
            out[era].append(_unit(sym, era, "c%d" % (i + 1), s, t, hang.get(i + 1), A_TRADES[i], A_INCOME[i], A_FLOOR[i], A_YEARLY[i], (i + 1) in A_STOP))
    return out


def _fixture_b(sym="BBBBBB"):
    out = {"early": [], "mid": []}
    for era, hang in (("early", {3: {"2011H1": (1, 9.0)}, 5: {"2012H1": (1, 5.0)}}), ("mid", {2: {"2016H1": (1, 1.0)}})):
        for i in range(5):
            out[era].append(_unit(sym, era, "d%d" % (i + 1), 10 * (i + 1), 10 * (i + 1), hang.get(i + 1), 100 * (i + 1), 10.0 * (i + 1), 100.0, 0.1 * (i + 1)))
    return out


def _fixture_c(sym="CCCCCC"):
    return {"early": [_unit(sym, "early", "x%d" % (i + 1), 10 * (i + 1), 10 * (i + 1), {"2011H1": (1, 1.0)} if i == 4 else None) for i in range(5)],
            "mid": [_unit(sym, "mid", "x%d" % (i + 1), 10 * (i + 1), 10 * (i + 1), {"2016H1": (1, 1.0)} if i == 8 else None) for i in range(9)]}


def _fixture_g(sym):
    """40 candidates per era (S = T = 10 .. 400); candidate i hangs in half-year j of the window when (7 i + 3 j) mod 11 = 0, except every fifth candidate, which never hangs: the replicate lifts take many values."""
    out = []
    for era in ERAS:
        labs = window_labels(era)
        for i in range(40):
            hang = dict((lab, (1, 20.0 + i)) for j, lab in enumerate(labs) if (i * 7 + j * 3) % 11 == 0 and i % 5 != 0)
            out.append(_unit(sym, era, "g%d" % i, 10 * (i + 1), 10 * (i + 1), hang))
    return out


def _fixture_e(sym="EEEEEE"):
    return {"early": [_unit(sym, "early", "e%d" % (i + 1), 10 * (i + 1), 10 * (i + 1), {"2011H1": (1, 1.0)} if i < 2 else None) for i in range(5)]}


def _synth_units():
    units = []
    for fx in (_fixture_a(), _fixture_b(), _fixture_c(), _fixture_e()):
        for us in fx.values():
            units.extend(us)
    return units


def _t_pure(check, near) -> None:
    S = [10, 20, 30, 40, 50, 60, 70, 80, 90]
    check(quantile([1, 2, 3, 4], 0.5) == 2.5 and quantile([1, 2, 3, 4], 0.75) == 3.25 and quantile([1, 2, 3, 4], 0.25) == 1.75, "quantile: linear interpolation at position p * (n - 1)")
    check(quantile([4, 1, 3, 2], 0.5) == 2.5 and quantile([1, 2, 3, 4], 0.0) == 1 and quantile([1, 2, 3, 4], 1.0) == 4, "quantile: unsorted input, the two ends")
    check(quantile([7], 0.75) == 7 and quantile([], 0.5) is None and quantile([5, 5, 5, 5], 0.75) == 5, "quantile: one value, none, all tied")
    check(quantile(S, 0.75) == 70 and quantile(S, 0.25) == 30 and quantile(S, 0.5) == 50, "quantile: a position that falls on a data value returns that value exactly")
    check(quantile(S + [100], 0.75) == 77.5, "quantile: n = 10 interpolates (position 6.75)")
    g = geometry({"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 40, "take_proffit_base_pips_buy": 5, "take_proffit_base_pips_sell": 20}, {})
    check(g["S"] == 20.0 and g["T"] == 10.0 and g["q"] == 0.5, "geometry: S and T are geometric means, q = T/S")
    g2 = geometry({"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 40, "take_proffit_base_pips_buy": 5, "take_proffit_base_pips_sell": 20}, {"grid_step_base_pips_sell": 10})
    check(g2["S"] == 10.0 and g2["sb"] == 10.0 and g2["ss"] == 10.0 and g2["T"] == 10.0 and g2["q"] == 1.0, "geometry: the patch lays over the champion base, the other fields stay the champion's")
    ga = geometry({}, {STEP_FIELDS[0]: 10, STEP_FIELDS[1]: 10, TAKE_FIELDS[0]: 2, TAKE_FIELDS[1]: 2})
    gb = geometry({}, {STEP_FIELDS[0]: 20, STEP_FIELDS[1]: 20, TAKE_FIELDS[0]: 4, TAKE_FIELDS[1]: 4})
    gc = geometry({}, {STEP_FIELDS[0]: 5, STEP_FIELDS[1]: 20, TAKE_FIELDS[0]: 1, TAKE_FIELDS[1]: 4})
    check(ga["q"] == gb["q"] == gc["q"], "geometry: equal rationals T^2/S^2 give EQUAL floats (a tie stays a tie)")
    gd = geometry({}, {STEP_FIELDS[0]: 1, STEP_FIELDS[1]: 2, TAKE_FIELDS[0]: 1, TAKE_FIELDS[1]: 1})
    ge = geometry({}, {STEP_FIELDS[0]: 3, STEP_FIELDS[1]: 6, TAKE_FIELDS[0]: 3, TAKE_FIELDS[1]: 3})
    check(gd["q"] == ge["q"] and gd["S"] != ge["S"], "geometry: a tie of q survives irrational roots (q is one sqrt of an exact ratio, not a quotient of two roots)")
    check(near(gd["S"], math.sqrt(2.0)) and near(gd["T"], 1.0) and near(geometry({}, {STEP_FIELDS[0]: 4, STEP_FIELDS[1]: 9, TAKE_FIELDS[0]: 2, TAKE_FIELDS[1]: 8})["S"], 6.0)
          and near(geometry({}, {STEP_FIELDS[0]: 4, STEP_FIELDS[1]: 9, TAKE_FIELDS[0]: 2, TAKE_FIELDS[1]: 8})["T"], 4.0), "geometry: S and T are GEOMETRIC means (sqrt(4 * 9) = 6, sqrt(2 * 8) = 4), not arithmetic")
    check(geometry({}, {STEP_FIELDS[0]: 10, STEP_FIELDS[1]: 10, TAKE_FIELDS[0]: 2}) is None and geometry({}, {STEP_FIELDS[0]: 10, STEP_FIELDS[1]: 0, TAKE_FIELDS[0]: 2, TAKE_FIELDS[1]: 2}) is None
          and geometry({}, {STEP_FIELDS[0]: 10, STEP_FIELDS[1]: 10, TAKE_FIELDS[0]: -1, TAKE_FIELDS[1]: 2}) is None, "geometry: a missing, zero or negative base field refuses the document")
    # the rules pass at EXACTLY the quantile (fixture A, 9 candidates: positions 2, 4, 6 are data values)
    a = _fixture_a()
    got = dict((rn, sorted(u["name"] for u in a["early"] if rule_passes(u, RULES[rn], rule_thresholds(a["early"], RULES[rn])))) for rn in RULES)
    check(got["R1_75"] == ["c7", "c8", "c9"], "R1 q75: S at or above 70 INCLUDES the candidate exactly at the threshold: %r" % got["R1_75"])
    check(got["R1_50"] == ["c5", "c6", "c7", "c8", "c9"], "R1 q50: S at or above 50 (inclusive): %r" % got["R1_50"])
    check(got["R2_25"] == ["c4", "c5", "c7", "c9"], "R2 q25: q at or below 0.2 INCLUDES the three candidates tied at the threshold: %r" % got["R2_25"])
    check(got["R2_50"] == ["c1", "c3", "c4", "c5", "c6", "c7", "c9"], "R2 q50: q at or below 0.5 (inclusive, ties pass): %r" % got["R2_50"])
    check(got["R3"] == ["c7", "c9"], "R3 is the conjunction of R1 q75 and R2 q25: %r" % got["R3"])
    check(rule_thresholds(a["early"], RULES["R3"]) == [70.0, quantile([u["q"] for u in a["early"]], 0.25)] and rule_thresholds([], RULES["R1_75"]) is None, "rule_thresholds: one threshold per clause, none from an empty training cell")
    check(rule_passes(a["early"][0], RULES["R1_75"], None) is False and rule_passes(a["early"][8], RULES["R1_75"], [None]) is False, "rule_passes: no threshold, no pass")
    # hang-free flag and cell evaluation by hand: early hang-free c3 c4 c7 c9 (K = 4 of 9)
    e = a["early"]
    check([u["name"] for u in e if hang_free(u)] == ["c3", "c4", "c7", "c9"], "hang_free: no 365-day basket")
    ev = cell_eval(e, [rule_passes(u, RULES["R1_75"], rule_thresholds(e, RULES["R1_75"])) for u in e])
    check(ev["n"] == 9 and ev["K"] == 4 and ev["k"] == 3 and ev["kh"] == 2 and near(ev["base"], 4 / 9.0) and near(ev["share"], 2 / 3.0) and near(ev["lift"], 1.5) and ev["thin"] is True, "cell_eval R1 q75 early: 2 of 3 hang-free against 4 of 9 -> lift 1.5, thin: %r" % ev)
    ev3 = cell_eval(e, [u["name"] in ("c7", "c9") for u in e])
    check(near(ev3["lift"], 2.25) and ev3["thin"] is True, "cell_eval R3 early: 2 of 2 against 4 of 9 -> lift 2.25")
    ev5 = cell_eval(e, [u["name"] in ("c3", "c4", "c5", "c6", "c7") for u in e])
    ev4 = cell_eval(e, [u["name"] in ("c3", "c4", "c5", "c6") for u in e])
    check(ev5["k"] == 5 and ev5["thin"] is False and ev4["k"] == 4 and ev4["thin"] is True, "thin cell: exactly 5 passers is NOT thin, 4 is")
    z = cell_eval(e, [False] * 9)
    check(z["k"] == 0 and z["share"] is None and z["lift"] is None, "cell_eval: no passers -> no share, no lift")
    nohf = cell_eval([dict(u, n365=1) for u in e], [True] * 9)
    check(nohf["base"] == 0.0 and nohf["lift"] is None, "cell_eval: a base rate of zero -> the lift is undefined, not a division error")
    # pooled lift by hand: A (kh 2, k 3, base 4/9) + B (kh 1, k 2, base 0.6): 3 / (4/3 + 6/5)
    b = _fixture_b()
    hfa = [1.0 if hang_free(u) else 0.0 for u in e]
    hfb = [1.0 if hang_free(u) else 0.0 for u in b["early"]]
    pl = pooled_ratio([(hfa, [u["name"] in ("c7", "c8", "c9") for u in e]), (hfb, [u["name"] in ("d4", "d5") for u in b["early"]])])
    check(near(pl, 3.0 / (4.0 / 3.0 + 1.2)), "pooled_ratio: sum of passers' hang-free over sum of passers x base rate, by pair (%r)" % pl)
    check(pooled_ratio([([0.0, 0.0], [True, False])]) is None, "pooled_ratio: a zero denominator is None")
    # exact hypergeometric control
    p = hypergeom_pmf(5, 2, 2)
    check([round(x, 12) for x in p] == [0.3, 0.6, 0.1] and near(tail_ge(p, 1), 0.7) and near(tail_ge(p, 2), 0.1) and near(tail_ge(p, 0), 1.0), "hypergeom_pmf(5, 2, 2) = [.3, .6, .1] and its tails")
    check(near(hypergeom_pmf(4, 2, 2)[2], 1 / 6.0) and near(exact_tail([(4, 2, 2, 2)]), 1 / 6.0), "exact_tail: all 2 hang-free of 4 with K = 2 -> 1/6")
    check(near(exact_tail([(5, 2, 2, 2), (4, 2, 2, 2)]), 1 / 60.0) and near(exact_tail([(5, 2, 2, 1), (4, 2, 2, 1)]), 0.65), "exact_tail: pooled over two pairs by convolution (1/60 and 0.65 by hand)")
    check(exact_tail([]) is None and exact_tail([(5, 2, 0, 0)]) is None and near(exact_tail([(5, 2, 5, 2)]), 1.0), "exact_tail: no passers -> None; the whole cell -> 1.0")
    check(near(sum(hypergeom_pmf(30, 7, 12)), 1.0) and hypergeom_pmf(6, 0, 3) == [1.0, 0.0, 0.0, 0.0], "hypergeom_pmf sums to one; no hang-free candidate -> all mass at 0")
    # the tie band of the yearly verdict (the project's: 2% of the larger, at least 0.005)
    check(tie_verdict(1.0, 1.019) == "tie" and tie_verdict(1.0, 1.021) == "win" and tie_verdict(1.0, 0.981) == "tie" and tie_verdict(1.0, 0.97) == "loss", "tie_verdict: the 2% band, both sides")
    check(tie_verdict(0.1, 0.104) == "tie" and tie_verdict(0.1, 0.106) == "win" and tie_verdict(None, 1.0) is None and tie_verdict(1.0, None) is None, "tie_verdict: the 0.005 floor of the band, None for a missing ratio")
    check(move_word(1.03) == "up" and move_word(0.97) == "down" and move_word(1.01) == "flat" and move_word(None) == "n/a", "move_word: the half of income/floor that moved")
    # cost of the passers against the cell median (fixture A early, R1 q75 passers c7 c8 c9)
    mask = [u["name"] in ("c7", "c8", "c9") for u in e]
    c = cost_record(e, mask)
    check(c["k"] == 3 and c["n"] == 9 and c["trades_pass"] == 800 and c["trades_cell"] == 500 and near(c["trades_ratio"], 1.6), "cost: trades 800 against the cell median 500 -> x1.6")
    check(near(c["income_ratio"], 80.0 / 50.0) and near(c["floor_ratio"], 0.5) and c["income_move"] == "up" and c["floor_move"] == "down", "cost: income x1.6 up, floor x0.5 down (numerator and denominator said apart)")
    check(near(c["yearly_pass"], 0.60) and near(c["yearly_cell"], 0.25) and c["verdict"] == "win", "cost: yearly ratio 0.60 against 0.25 -> win by the tie band")
    check(c["stop_pass"] == 1 and c["stop_cell"] == 2 and c["hfstop_pass"] == 1 and c["hfstop_cell"] == 1, "cost: stop-outs among the passers (c9) and the cell (c2, c9); hang-free AND stopped: c9 only")
    c2_ = cost_record(e, [u["name"] in ("c1", "c2", "c9") for u in e])
    check(c2_["stop_pass"] == 2 and c2_["hfstop_pass"] == 1 and c2_["hfstop_cell"] == 1, "cost: passers c1 c2 c9 -> c2 (stopped, hangs) and c9 (stopped, hang-free): 2 stop-outs, 1 hang-free-and-stopped")
    # the hang-free flag across eras (fixture A: n11 = 1 (c9), n10 = 3, n01 = 4, n00 = 1)
    f = flag_agreement(a["early"], a["mid"])
    check((f["n"], f["n11"], f["n10"], f["n01"], f["n00"]) == (9, 1, 3, 4, 1) and near(f["phi"], -0.55) and near(f["lift_em"], 0.45) and near(f["lift_me"], 0.45) and near(f["agree"], 2 / 9.0), "flag_agreement: 2x2 by hand, phi -0.55, lift 0.45 both ways: %r" % f)
    fb = flag_agreement(b["early"], b["mid"])
    check((fb["n"], fb["n11"], fb["n10"], fb["n01"], fb["n00"]) == (5, 2, 1, 2, 0), "flag_agreement B: hang-free early d1 d2 d4, mid d1 d3 d4 d5 -> 2 / 1 / 2 / 0: %r" % fb)
    check(near(flag_pooled([f, fb]), 3.0 / (4.0 * 5.0 / 9.0 + 3.0 * 4.0 / 5.0)) and flag_pooled([]) is None and flag_pooled([dict(f, n11=0, n10=0)]) is None, "flag_pooled: sum of both-hang-free over the sum of the independent expectation (1 + 2) / (20/9 + 12/5)")
    f2 = flag_agreement(a["early"][:5], a["mid"][3:])
    check(f2["n"] == 2, "flag_agreement: only the candidates on BOTH eras (c4, c5)")
    # episode blocks: two documents of one era with the same episode are ONE block; another pair is another block; one calendar half-year
    cells = {("AAAAAA", "early"): a["early"], ("BBBBBB", "early"): b["early"]}
    inv = block_inventory(cells, window_labels)
    check(inv["universe"] == 20 and inv["hosting"] == 5 and inv["calendar"] == 4, "block_inventory: 2 cells x 10 half-years; A hosts 2011H1 (c1 c2 c8 = ONE block), 2012H2, 2013H1; B hosts 2011H1, 2012H1 -> 5 blocks, 4 calendar half-years: %r" % inv)
    inv2 = block_inventory({("AAAAAA", "early"): a["early"][:2]}, window_labels, {("AAAAAA", "early"): [True, False]})
    check(inv2["hosting"] == 1 and inv2["passers_hosting"] == 1 and inv2["calendar"] == 1, "block_inventory: c1 and c2 hang in the same half-year -> ONE block")
    ghost = [dict(a["early"][0], blocks={"2011H1": [0, 10.0]}), dict(a["early"][1], blocks={"2014H9": [1, 5.0]})]
    inv4 = block_inventory({("AAAAAA", "early"): ghost}, window_labels)
    check(inv4["hosting"] == 1 and inv4["calendar"] == 1 and inv4["universe"] == 11, "block_inventory: stuck days without a 365-day basket do not host; a half-year outside the window enlarges the universe: %r" % inv4)
    inv3 = block_inventory({("AAAAAA", "early"): a["early"][:2]}, window_labels, {("AAAAAA", "early"): [False, False]})
    check(inv3["hosting"] == 1 and inv3["passers_hosting"] == 0, "block_inventory: passers' blocks count only the passers")
    check(window_labels("early")[0] == "2010H1" and window_labels("early")[-1] == "2014H2" and len(window_labels("early")) == 10 and window_labels("mid")[0] == "2015H1"
          and window_labels("mid")[-1] == "2022H1" and len(window_labels("mid")) == 15, "window_labels: the half-years the two windows touch")
    check(block_label((2013, 2)) == "2013H2" and era_universe("early", [{"blocks": {"2014H9": [1, 1.0], "2010H1": [1, 1.0]}}])[-1] == "2014H9" and len(era_universe("early", [{"blocks": {"2014H9": [1, 1.0]}}])) == 11,
          "era_universe: the window's half-years plus any observed outside")


def _t_stats(check, near) -> None:
    import random
    rng = seeded(7, "t")
    mult = draw_mult(2, 20000, rng)
    check(mult.shape == (20000, 2) and bool(np.all(mult.sum(axis=1) == 2)), "draw_mult: every replicate draws as many blocks as there are blocks")
    xs = [_unit("S", "early", "X", 10, 10, {"2011H1": (1, 100.0)}), _unit("S", "early", "Y", 10, 10, {"2011H2": (1, 40.0)}), _unit("S", "early", "Z", 10, 10)]
    rv = rep_values(xs, ["2011H1", "2011H2"], mult)
    hf = rv["HF"].mean(axis=0)
    check(abs(hf[0] - 0.25) < 0.02 and abs(hf[1] - 0.25) < 0.02 and hf[2] == 1.0, "bootstrap: a candidate hanging in one of two half-years is hang-free in 1/4 of the replicates (both draws miss it), a candidate with no hang always: %r" % (hf,))
    check(abs(rv["N365"].mean(axis=0)[0] - 1.0) < 0.03 and abs(rv["STUCK"].mean(axis=0)[0] - 100.0) < 3.0 and abs(rv["STUCK"].mean(axis=0)[1] - 40.0) < 1.5, "bootstrap: counts and stuck days are summed over the drawn half-years with their multiplicity")
    one = rep_values(xs, ["2011H1", "2011H2"], np.array([[2.0, 0.0]]))
    check(one["N365"][0].tolist() == [2.0, 0.0, 0.0] and one["STUCK"][0].tolist() == [200.0, 0.0, 0.0] and one["HF"][0].tolist() == [False, True, True], "rep_values by hand: both draws on 2011H1 -> X counted twice, Y and Z hang-free")
    nl = rep_values([dict(_unit("S", "early", "W", 10, 10), nolabel=[2, 30.0])], ["2011H1"], np.array([[1.0]]))
    check(nl["N365"][0, 0] == 2.0 and nl["STUCK"][0, 0] == 30.0 and bool(nl["HF"][0, 0]) is False, "rep_values: cycles without an open time are always in (never hang-free by luck of the draw)")
    d1 = draw_mult(1, 50, seeded(5, "a"))
    check(bool(np.all(d1 == 1.0)), "bootstrap: with ONE block every replicate draws it, so the interval collapses to the point")
    check(np.array_equal(draw_mult(4, 30, seeded(9, "q")), draw_mult(4, 30, seeded(9, "q"))) and not np.array_equal(draw_mult(4, 30, seeded(9, "q")), draw_mult(4, 30, seeded(10, "q"))), "seeded: the same seed and tag reproduce, another seed does not")
    check(not np.array_equal(draw_mult(4, 30, seeded(9, "q")), draw_mult(4, 30, seeded(9, "r"))), "seeded: another tag is another stream")
    R = np.array([[1.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, 0.0]])
    with np.errstate(all="raise"):
        rr = ratio_reps([R], [np.array([True, True, False])])
    check(near(rr[0], 0.75) and near(rr[1], 0.0) and np.isnan(rr[2]), "ratio_reps by hand: replicate 1 -> 1 / (2 x 2/3) = 0.75, replicate 2 -> 0, an all-zero replicate -> nan")
    rr2 = ratio_reps([R, R], [np.array([True, True, False]), np.array([False, False, True])])
    check(near(rr2[0], (1.0 + 1.0) / (2 * (2 / 3.0) + 1 * (2 / 3.0))), "ratio_reps: pooled over two cells (numerators and passers x mean denominators add)")
    iv = interval(np.arange(0.0, 101.0))
    check(iv[0] == 2.5 and iv[1] == 97.5 and iv[2] == 101, "interval: the 2.5 and 97.5 percent points of the finite replicates")
    check(interval(np.array([np.nan, np.nan])) == (None, None, 0) and interval(np.array([np.nan, 1.0, 3.0]))[2] == 2, "interval: nan replicates are dropped and counted")
    # random subsets
    sub = random_subsets(10, 4, 500, seeded(3, "s"))
    check(sub.shape == (500, 4) and sub.min() >= 0 and sub.max() <= 9 and all(len(set(r.tolist())) == 4 for r in sub), "random_subsets: k distinct indices in range on every draw")
    check(np.all(np.sort(random_subsets(5, 5, 3, seeded(3, "s")), axis=1) == np.arange(5)) and random_subsets(5, 0, 7, seeded(3, "s")).shape == (7, 0), "random_subsets: k = n is the whole cell, k = 0 is empty")
    cnt = np.zeros(10)
    for r in random_subsets(10, 4, 4000, seeded(4, "u")):
        cnt[r] += 1
    check(bool(np.all(np.abs(cnt / 4000.0 - 0.4) < 0.05)), "random_subsets: every candidate is drawn with probability k / n")
    # the Monte Carlo control against the exact answer on a tiny population (N = 4, K = 2 hang-free, 2 passers both hang-free: exact 1/6)
    cell = [_unit("S", "early", "n%d" % i, 10, 10, None if i < 2 else {"2011H1": (1, 1.0)}) for i in range(4)]
    cd = control_draws(cell, [True, True, False, False], 6000, seeded(11, "mc"))
    reach = float(np.mean(cd["x"] >= 2))
    check(abs(reach - 1 / 6.0) < 0.03 and abs(float(np.mean(cd["x"])) - 1.0) < 0.05, "control_draws: the Monte Carlo reach of 'both hang-free' is 1/6 as the exact tail says, the mean count is k x base rate (%r)" % reach)
    full = control_draws(cell, [True] * 4, 50, seeded(11, "mc"))
    none = control_draws(cell, [False] * 4, 50, seeded(11, "mc"))
    check(bool(np.all(full["x"] == 2)) and bool(np.all(none["x"] == 0)) and bool(np.all(np.isnan(none["stuck_med"]))), "control_draws: the whole cell always has K hang-free; no passer, no draw")
    check(bool(np.all(np.isclose(full["stuck_med"], np.median([u["stuck"] for u in cell])))), "control_draws: the median stuck days of the whole cell is the cell median")


def _synth_doc(sym="AAAAAA", era="early", name="f_00000001"):
    def cyc(direction, open_time, days, closed, levels=3):
        return {"direction": direction, "levels": levels, "open_time": open_time, "close_time": "2013-12-01T00:00:00" if closed else None, "lifetime_hours": days * 24.0, "profit": 1.0, "closed": closed,
                "close_reason": "tp" if closed else None}
    cycles = [cyc(1, "2012-03-01T00:00:00", 364.99, True),         # stuck 184.99, not a hang
              cyc(-1, "2012-06-30T23:00:00", 365.0, True),         # exactly 365 days: a hang, stuck 185, first half-year
              cyc(1, "2012-07-01T00:00:00", 400.0, False),         # OPEN cycle, aged to the tape end: a hang, stuck 220, second half-year
              cyc(-1, "2012-08-01T00:00:00", 179.99, True),        # nothing
              cyc(1, "2012-09-01T00:00:00", 180.0, True),          # exactly 180 days: stuck 0
              cyc(-1, None, 500.0, True),                          # no open time: nolabel
              cyc(1, "2012-10-01T00:00:00", 10.0, True)]           # a short last cycle: the longest life (500) is not the last one
    return {"symbol": sym, "window": list(ERA_WINDOW[era]), "arm": name, "catalog": "CAT", "run_id": "abcdef12xx", "config_patch": {"grid_step_base_pips_sell": 10}, "cycles_raw": cycles,
            "stop_out": {"outcome": {"stopped_out": True}}}


class _FakeBook:
    def __init__(self):
        self.calls = 0

    def get(self, era, name, path, doc):
        self.calls += 1
        return {"trades": 7, "income": 11.0, "floor": 5.0, "yearly": 0.3}, "own"


_BASE = {"grid_step_base_pips_buy": 10, "grid_step_base_pips_sell": 40, "take_proffit_base_pips_buy": 5, "take_proffit_base_pips_sell": 20}


def _t_docs(check, near) -> None:
    doc = _synth_doc()
    book = _FakeBook()
    entry = {"sym": "AAAAAA", "era": "early", "name": "f_00000001", "path": "x", "key": "k", "draw_patch": {"grid_step_base_pips_sell": 10}}
    u = unit_of(doc, entry, _BASE, ("CAT", "abcdef12"), {"money": lambda s: book})
    check(u["valid"] and u["n365"] == 3 and not hang_free(u), "yardsticks: exactly 365.0 days, an OPEN 400-day cycle and a cycle with no open time are hangs (3): %r" % (u.get("n365"),))
    check(near(u["stuck"], 184.99 + 185.0 + 220.0 + 0.0 + 320.0, 1e-6), "yardsticks: days beyond day 180 (364.99 -> 184.99, 365 -> 185, 400 -> 220, 180 -> 0, 179.99 -> nothing, 500 -> 320): %r" % (u.get("stuck"),))
    check(sorted(u["blocks"]) == ["2012H1", "2012H2"] and u["blocks"]["2012H1"][0] == 1 and near(u["blocks"]["2012H1"][1], 184.99 + 185.0, 1e-6) and u["blocks"]["2012H2"] == [1, 220.0] and u["nolabel"] == [1, 320.0],
          "yardsticks: half-year of the OPEN date (2012-06-30T23 is the first half, 2012-07-01 the second); nolabel apart: %r" % (u.get("blocks"),))
    check(near(u["life_max"], 500.0) and u["n_cycles"] == 7 and u["n_open"] == 1 and u["stopped"] is True, "yardsticks: longest life, cycle count, open cycles, the document's own stop-out flag")
    check(near(u["S"], 10.0) and near(u["T"], 10.0) and near(u["q"], 1.0) and u["trades"] == 7 and near(u["yearly"], 0.3) and u["money_src"] == "own" and book.calls == 1, "unit: geometry from the champion base + patch, money from the book")
    exp_cover = ((dt.date(2012, 7, 1).toordinal() + 400) - dt.date(2010, 5, 20).toordinal()) / float((dt.date(2014, 12, 1) - dt.date(2010, 5, 20)).days)
    check(near(tape_cover(doc, "early"), exp_cover, 1e-9) and u["short"] is True, "tape_cover: last open + life over the nominal window (this document covers 73% of it)")
    def tape_of(days):
        d = dict(doc, cycles_raw=[dict(doc["cycles_raw"][0], open_time="2010-05-20T00:00:00", lifetime_hours=days * 24.0)])
        return unit_of(d, entry, _BASE, None, {"money": lambda s: book})
    lo_, hi_ = tape_of(1573.0), tape_of(1574.0)
    check(lo_["short"] is True and hi_["short"] is False and near(lo_["cover"], 1573.0 / 1656.0, 1e-9), "tape_cover: 94.99% of the window is flagged short, 95.05% is not")
    just = {"symbol": "AAAAAA", "window": list(ERA_WINDOW["early"]), "arm": "f_00000001", "config_patch": {}, "cycles_raw": [dict(doc["cycles_raw"][0], lifetime_hours=364.99 * 24.0)]}
    check(unit_of(just, entry, _BASE, None, {"money": lambda s: book})["n365"] == 0 and unit_of(dict(just, cycles_raw=[dict(doc["cycles_raw"][1])]), entry, _BASE, None, {"money": lambda s: book})["n365"] == 1,
          "hang-free boundary: 364.99 days is hang-free, 365.0 is not")
    import t594_ceiling_paired as _P
    _orig = _P.unit_counts
    _P.unit_counts = lambda rows, G: dict(_orig(rows, G), n365=99)
    try:
        try:
            unit_of(doc, entry, _BASE, None, {"money": lambda s: book})
            drift = False
        except ValueError as exc:
            drift = "definition drift" in str(exc)
    finally:
        _P.unit_counts = _orig
    check(drift, "yardsticks: a total that disagrees with the reused instruments is REFUSED as a definition drift, not printed")
    # identity checks
    check(identity_problem(doc, "AAAAAA", "early", "f_00000001", ("CAT", "abcdef12")) is None and identity_problem(doc, "AAAAAA", "early", "f_00000001") is None, "identity: a matching document passes (and no champion ref skips that check)")
    check("symbol" in identity_problem(dict(doc, symbol="BBBBBB"), "AAAAAA", "early", "f_00000001") and "window" in identity_problem(dict(doc, window=["2015-01-20", "2022-05-01"]), "AAAAAA", "early", "f_00000001")
          and "arm" in identity_problem(dict(doc, arm="f_00000002"), "AAAAAA", "early", "f_00000001") and "champion" in identity_problem(doc, "AAAAAA", "early", "f_00000001", ("CAT", "00000000"))
          and "champion" in identity_problem(dict(doc, catalog="OTHER"), "AAAAAA", "early", "f_00000001", ("CAT", "abcdef12")), "identity: symbol, window, arm and champion mismatches are each refused with their own reason")
    r = unit_of(dict(doc, arm="f_00000009"), entry, _BASE, None, {"money": lambda s: book})
    check(r["valid"] is False and "arm" in r["reason"], "unit_of: a document that is not the run it is named after comes back as a refusal")
    check(unit_of(dict(doc, cycles_raw=[]), entry, _BASE, None, {"money": lambda s: book})["valid"] is False and unit_of(doc, entry, {}, None, {"money": lambda s: book})["valid"] is False,
          "unit_of: no cycles, or no geometry, is a refusal")
    # file names, duplicates, the draw
    names = ["AUDCAD_f_aaaaaaaa_2010-05-20_2014-12-01.json.gz", "AUDCAD_p15_aaaaaaaa_2010-05-20_2014-12-01.json.gz", "AUDCAD_p15_bbbbbbbb_2010-05-20_2014-12-01.json.gz",
             "AUDCAD_c_cccccccc_2010-05-20_2014-12-01.json.gz", "AUDCAD_f_dddddddd_2015-01-20_2022-05-01.json.gz", "AUDCAD_f_eeeeeeee_2008-02-01_2010-05-20.json.gz", "AUDCAD_f_ffffffff_2010-05-20_2014-12-01.json.gz",
             "AUDCAD_k06_aaaaaaaa_2010-05-20_2014-12-01.json.gz", "notes.txt"]
    kept, dups, orph, other = select_documents(names)
    check(sorted(kept) == [("AUDCAD", "early", "aaaaaaaa"), ("AUDCAD", "early", "ffffffff"), ("AUDCAD", "mid", "dddddddd")], "select_documents: only f_ documents on the two windows are candidates: %r" % (sorted(kept),))
    check(dups == ["AUDCAD_p15_aaaaaaaa_2010-05-20_2014-12-01.json.gz"] and orph == ["AUDCAD_p15_bbbbbbbb_2010-05-20_2014-12-01.json.gz"], "select_documents: a p15 re-run of a kept candidate is a duplicate (never counted twice); one without its f_ twin is an orphan")
    check(other == 4, "select_documents: c_ and k06 arms, another window and a non-pool name are 'other' (%d)" % other)
    check(parse_pool_name("AUDCAD_f_aaaaaaaa_2010-05-20_2014-12-01.json.gz") == {"sym": "AUDCAD", "prefix": "f", "hex": "aaaaaaaa", "window": "2010-05-20_2014-12-01"} and parse_pool_name("x.json.gz") is None, "parse_pool_name")
    ents, info = list_docs(["AUDCAD"], listing=names, pool="P", draw_loader=lambda s: {"names": ["f_aaaaaaaa", "f_dddddddd", "f_99999999"], "patch": {"f_aaaaaaaa": {"x": 1}}, "champion_ref": {"run_id": "r"}})
    ie, im = info[("AUDCAD", "early")], info[("AUDCAD", "mid")]
    check([(e["era"], e["name"]) for e in ents] == [("early", "f_aaaaaaaa"), ("mid", "f_dddddddd")] and ents[0]["draw_patch"] == {"x": 1}, "list_docs: the population is the DRAW: candidates with a document on the era")
    check(ie["draw"] == 3 and ie["found"] == 1 and ie["missing"] == ["f_dddddddd", "f_99999999"] and ie["extra"] == ["ffffffff"] and ie["p15_dup"] == 1 and ie["p15_orphan"] == 1, "list_docs: missing, extra (f_ not in the draw) and p15 counts of the early cell: %r" % (ie,))
    check(im["found"] == 1 and im["missing"] == ["f_aaaaaaaa", "f_99999999"] and im["extra"] == [] and im["p15_dup"] == 0, "list_docs: the mid cell")
    # the cache: hit, params change, source change, base change, no-cache
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "AAAAAA_f_00000001_2010-05-20_2014-12-01.json.gz")
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(doc, fh)
        ent = {"sym": "AAAAAA", "era": "early", "name": "f_00000001", "path": path, "key": "AAAAAA_f_00000001_2010-05-20_2014-12-01"}
        calls = {"read": 0}

        def reader(p):
            calls["read"] += 1
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                return json.load(fh)
        book2 = _FakeBook()
        base_box = {"b": dict(_BASE)}
        hooks = {"read_doc": reader, "base_of": lambda s: base_box["b"], "ref_of": lambda s: ("CAT", "abcdef12"), "money": lambda s: book2, "fp": "fpA"}
        u1 = doc_result(ent, cache_dir=td, hooks=hooks)
        check(calls["read"] == 1 and os.path.exists(os.path.join(td, ent["key"] + ".json")) and u1["valid"], "cache: the first call reads the document and writes the unit")
        u2 = doc_result(ent, cache_dir=td, hooks=hooks)
        check(calls["read"] == 1 and u2 == u1, "cache: an unchanged document, parameters and base are served from the cache without reading it")
        doc_result(ent, cache_dir=td, hooks=dict(hooks, fp="fpB"))
        check(calls["read"] == 2, "cache: another parameter fingerprint (any edit of the script) recomputes")
        base_box["b"] = dict(_BASE, grid_step_base_pips_buy=11)
        doc_result(ent, cache_dir=td, hooks=dict(hooks, fp="fpB"))
        check(calls["read"] == 3, "cache: another champion base recomputes")
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(dict(doc, cycles_raw=doc["cycles_raw"][:5]), fh)
        u3 = doc_result(ent, cache_dir=td, hooks=dict(hooks, fp="fpB"))
        check(calls["read"] == 4 and u3["n_cycles"] == 5, "cache: a changed source file (size, mtime) recomputes")
        doc_result(ent, cache_dir=td, hooks=dict(hooks, fp="fpB"), use_cache=False)
        check(calls["read"] == 5, "cache: use_cache=False recomputes")
        _P.unit_counts = lambda rows, G: dict(_orig(rows, G), n365=99)
        try:
            try:
                doc_result(ent, cache_dir=td, hooks=dict(hooks, fp="fpC"))
                named = False
            except ValueError as exc:
                named = ent["key"] in str(exc) and "definition drift" in str(exc)
        finally:
            _P.unit_counts = _orig
        check(named, "doc_result: a definition drift stops the pass and the message names the document")
        bad = os.path.join(td, "BBBBBB_f_00000002_2010-05-20_2014-12-01.json.gz")
        with io.open(bad, "wb") as fh:
            fh.write(b"not a gzip")
        rb = doc_result({"sym": "BBBBBB", "era": "early", "name": "f_00000002", "path": bad, "key": "bad"}, cache_dir=td, hooks=hooks)
        check(rb["valid"] is False and rb["reason"].startswith("unreadable"), "doc_result: an unreadable document is a refusal that says so")
        rn = doc_result({"sym": "AAAAAA", "era": "early", "name": "f_00000001", "path": path, "key": "nb"}, cache_dir=td, hooks=dict(hooks, base_of=lambda s: (_ for _ in ()).throw(KeyError("no card"))))
        check(rn["valid"] is False and "champion config unavailable" in rn["reason"], "doc_result: a symbol with no champion card is a refusal")
        # money book: own store, the T-509 cells only on an EQUAL stamp, fresh otherwise
        st = stamp_of(path)
        t509 = {"n|early|1|2": {"stamp": st, "m": {"yearly": 0.5, "income": 1.0, "floor": 2.0, "trades": 3, "junk": 9}}, "o|early|1|2": {"stamp": [1, 2], "m": {"yearly": 0.9}}}
        fresh_calls = []
        bk = MoneyBook("AAAAAA", store_dir=td, t509=t509, fresh=lambda d, e: (fresh_calls.append(1), {"yearly": 0.1, "income": 4.0, "floor": 5.0, "trades": 6})[1], epochs=lambda e: (1, 2))
        m1, s1 = bk.get("early", "n", path, doc)
        m2, s2 = bk.get("early", "o", path, doc)
        m3, s3 = bk.get("early", "o", path, doc)
        check(s1 == "t509" and m1 == {"yearly": 0.5, "income": 1.0, "floor": 2.0, "trades": 3} and len(fresh_calls) == 0 + 1, "money: a T-509 cell with the document's stamp is reused, only the four fields")
        check(s2 == "fresh" and m2["income"] == 4.0 and s3 == "own" and len(fresh_calls) == 1, "money: a cell with another stamp is NOT reused: computed fresh once, then served from the own store")
        with tempfile.TemporaryDirectory() as td3:
            path2 = os.path.join(td3, "second.json.gz")
            with gzip.open(path2, "wt", encoding="utf-8") as fh:
                json.dump(doc, fh)
            n_fresh = []
            bk5 = MoneyBook("ZZZZZZ", store_dir=td3, t509={}, fresh=lambda d, e: (n_fresh.append(1), {"yearly": 0.2, "income": 2.0, "floor": 2.0, "trades": 2})[1], epochs=lambda e: (1, 2))
            r1 = bk5.get("early", "q", path2, doc)[1]
            r2 = bk5.get("early", "q", path2, doc)[1]
            with gzip.open(path2, "wt", encoding="utf-8") as fh:
                json.dump(dict(doc, cycles_raw=doc["cycles_raw"][:2]), fh)
            r3 = bk5.get("early", "q", path2, doc)[1]
            check((r1, r2, r3) == ("fresh", "own", "fresh") and len(n_fresh) == 2, "money: the own store serves a cell only while the document file is unchanged (%r)" % ((r1, r2, r3),))
        bk2 = MoneyBook("AAAAAA", store_dir=td, t509={}, fresh=lambda d, e: {"yearly": 0.7, "income": 7.0, "floor": 7.0, "trades": 7}, epochs=lambda e: (1, 2))
        check(bk2.get("early", "o", path, doc)[1] == "own", "money: the own store survives a restart")
        bk3 = MoneyBook("AAAAAA", mode="fresh", store_dir=td, t509=t509, fresh=lambda d, e: {"yearly": 0.7, "income": 7.0, "floor": 7.0, "trades": 7}, epochs=lambda e: (1, 2))
        check(bk3.get("early", "n", path, doc)[1] == "fresh" and bk3.get("early", "o", path, doc)[1] == "fresh", "money: mode fresh ignores both caches (the validation)")
        with io.open(os.path.join(td, "money_AAAAAA.json"), "w", encoding="utf-8") as fh:
            json.dump({"v": MONEY_V + 1, "cells": {"o|early|1|2": {"stamp": st, "m": {"yearly": 0.0, "income": 0.0, "floor": 0.0, "trades": 0}}}}, fh)
        bk4 = MoneyBook("AAAAAA", store_dir=td, t509={}, fresh=lambda d, e: {"yearly": 0.7, "income": 7.0, "floor": 7.0, "trades": 7}, epochs=lambda e: (1, 2))
        check(bk4.get("early", "o", path, doc)[1] == "fresh", "money: an own store of another version is ignored")
    with tempfile.TemporaryDirectory() as td2:
        fmt = os.path.join(td2, "m_%s.json")
        import t509_rank_transfer as _T9
        with io.open(fmt % "AAAAAA", "w", encoding="utf-8") as fh:
            json.dump({"v": _T9.METRIC_V, "cells": {"k": {"stamp": [1, 2], "m": {}}}}, fh)
        with io.open(fmt % "BBBBBB", "w", encoding="utf-8") as fh:
            json.dump({"v": _T9.METRIC_V + 1, "cells": {"k": {"stamp": [1, 2], "m": {}}}}, fh)
        check(t509_cells("AAAAAA", fmt) == {"k": {"stamp": [1, 2], "m": {}}} and t509_cells("BBBBBB", fmt) == {} and t509_cells("CCCCCC", fmt) == {}, "t509_cells: the cache of the right METRIC_V, {} for another version or a missing file")
    check(code_fingerprint() == hashlib.md5(io.open(os.path.abspath(__file__), "rb").read()).hexdigest()[:12] and params_fingerprint() == params_fingerprint(), "fingerprints: the code fingerprint is the md5 of this very file")


def _t_analysis(check, near) -> None:
    from math import comb
    units = _synth_units()
    A = analyse(units, n_boot=400, n_ctl=400)
    check(A["both"] == ["AAAAAA", "BBBBBB", "CCCCCC"] and A["early_only"] == ["EEEEEE"], "analyse: pairs with both eras and the early-only pair are told apart")
    ra = A["res"]["R1_75"]
    check(sorted(ra) == ["early>early", "early>mid", "mid>early", "mid>mid"], "analyse: both held-out directions and the two same-era references")
    pe = ra["mid>early"]["pairs"]["AAAAAA"]          # thresholds from mid, outcome read on EARLY: hang-free c3 c4 c7 c9, passers c7 c8 c9
    pm = ra["early>mid"]["pairs"]["AAAAAA"]          # read on MID: hang-free c1 c2 c5 c8 c9
    check((pe["n"], pe["K"], pe["k"], pe["kh"]) == (9, 4, 3, 2) and near(pe["lift"], 1.5), "analyse A mid>early: 2 of 3 passers hang-free, base 4/9 -> lift 1.5: %r" % ((pe["n"], pe["K"], pe["k"], pe["kh"], pe["lift"]),))
    check((pm["n"], pm["K"], pm["k"], pm["kh"]) == (9, 5, 3, 2) and near(pm["lift"], 1.2), "analyse A early>mid: 2 of 3 passers hang-free, base 5/9 -> lift 1.2")
    check(near(pm["exact_p"], 50 / 84.0), "analyse A early>mid: exact random-subset tail P(X >= 2) with N = 9, K = 5, k = 3 is 50/84")
    check(near(pe["exact_p"], (comb(4, 2) * comb(5, 1) + comb(4, 3)) / float(comb(9, 3))), "analyse A mid>early: exact tail with K = 4")
    check(ra["early>mid"]["pairs"]["BBBBBB"]["kh"] == 2 and near(ra["early>mid"]["pairs"]["BBBBBB"]["lift"], 1.25) and near(ra["mid>early"]["pairs"]["BBBBBB"]["lift"], 0.5 / 0.6), "analyse B: R1 q75 passers d4 d5: mid 2 of 2 against 0.8 -> 1.25, early 1 of 2 against 0.6")
    pc, pcm = ra["early>mid"]["pairs"]["CCCCCC"], ra["mid>early"]["pairs"]["CCCCCC"]
    check((pc["n"], pc["k"], pc["kh"]) == (9, 6, 5) and near(pc["lift"], (5 / 6.0) / (8 / 9.0)), "DIRECTION: thresholds come from the TRAINING cell: C early has 5 candidates (q75 = 40), so 6 of the 9 mid candidates pass")
    check((pcm["n"], pcm["k"]) == (5, 0) and pcm["lift"] is None, "DIRECTION: mid>early uses the 9-candidate mid cell (q75 = 70): no early candidate passes")
    # the pooled figure includes C: recompute by hand with C in
    exp_em = (2 + 2 + 5) / (3 * 5 / 9.0 + 2 * 0.8 + 6 * 8 / 9.0)
    exp_me = (2 + 1 + 0) / (3 * 4 / 9.0 + 2 * 0.6 + 0)
    check(near(ra["early>mid"]["pooled"]["lift"], exp_em) and near(ra["mid>early"]["pooled"]["lift"], exp_me), "pooled lift with C: early>mid %.5f, mid>early %.5f (by hand)" % (exp_em, exp_me))
    check("EEEEEE" not in ra["early>mid"]["pairs"] and "EEEEEE" in A["eo"]["R1_75"]["early>early"]["pairs"] and "early>mid" not in A["eo"]["R1_75"], "the early-only pair has an in-sample reference and no held-out reading")
    check(A["res"]["R3"]["early>mid"]["pairs"]["AAAAAA"]["thin"] is True and A["res"]["R1_50"]["early>mid"]["pairs"]["AAAAAA"]["thin"] is False, "thin flag through analyse: R3 passers 2, R1 q50 passers 5")
    check(pm["ci"][0] <= pm["ci"][1] and ra["early>mid"]["pooled"]["ci_cell"][2] > 0 and ra["early>mid"]["pooled"]["ci_joint"][2] > 0, "bootstrap intervals exist and are ordered")
    blk = ra["early>mid"]["pooled"]["blocks"]
    check(blk["universe"] == 3 * 15 and blk["hosting"] == 4 and blk["calendar"] == 2, "pooled blocks (mid cells A B C): 45 half-year blocks; hosting: A 2016H1 and 2019H2, B 2016H1, C 2016H1 = 4 blocks on 2 calendar half-years: %r" % blk)
    cst = pm["cost"]
    check(cst["k"] == 3 and cst["trades_pass"] == 800 and near(cst["trades_ratio"], 1.6) and cst["verdict"] == "win", "cost carried into the pair record")
    pcost = ra["early>mid"]["pooled"]["cost"]
    check(pcost["won"] + pcost["lost"] + pcost["tied"] + pcost["undecided"] == 3 and pcost["k"] == 11, "pooled cost: verdict counts over the three pairs")
    check(A["thr"][("AAAAAA", "early")]["S"][0.75] == 70.0 and near(A["thr"][("AAAAAA", "early")]["q"][0.25], quantile([u["q"] for u in _fixture_a()["early"]], 0.25)) and A["thr"][("CCCCCC", "mid")]["S"][0.75] == 70.0
          and A["thr"][("CCCCCC", "early")]["S"][0.75] == 40.0, "thresholds table: per pair and era")
    # the stuck-days yardstick: A mid>early passers c7 c8 c9: stuck 0 0 0 (early); the cell mean of stuck = (100+50+300+10+5)/9
    check(near(pe["stuck_ratio"], 5.0 / (3 * (465.0 / 9.0))) and pe["stuck_med_pass"] == 0.0 and pe["stuck_med_cell"] == 5.0, "stuck yardstick: passers c7 c8 c9 hold 5 stuck days of the cell's 465 over 9 candidates")
    check(near(pe["n365_ratio"], 1.0 / (3 * 6 / 9.0)) and near(pe["n365_mean_cell"], 6 / 9.0), "baskets-of-365 yardstick: passers hold 1 (c8) of the cell's 6 over 9 candidates")
    fl = A["flag"]["AAAAAA"]
    check(near(fl["phi"], -0.55), "analyse: the hang-free flag across eras is carried")
    rows = corpus_rows(units, {("AAAAAA", "early"): {"draw": 10, "found": 9, "missing": ["f_x"], "extra": [], "p15_dup": 2, "p15_orphan": 0}})
    check(rows[0]["valid"] == 9 and rows[0]["hf"] == 4 and rows[0]["stopped"] == 2 and rows[0]["hf_stopped"] == 1 and rows[0]["missing"] == 1 and rows[0]["p15_dup"] == 2, "corpus_rows: counts by hand (hang-free 4, stopped 2, hang-free and stopped 1)")
    check(len(A["res"]) == len(RULES), "every rule is analysed")
    ug, uh = _fixture_g("GGGGGG"), _fixture_g("G2G2G2")
    one_ = analyse(ug, n_boot=300, n_ctl=20)["res"]["R1_75"]["early>mid"]["pooled"]
    two_ = analyse(ug + uh, n_boot=300, n_ctl=20)["res"]["R1_75"]["early>mid"]["pooled"]
    check(one_["lift"] is not None and near(one_["lift"], two_["lift"]) and one_["ci_joint"] == two_["ci_joint"] and one_["ci_cell"] != two_["ci_cell"],
          "calendar draw: two IDENTICAL pairs share the draw, so their pooled calendar interval equals the single pair's; the independent-cell interval differs: %r %r %r %r" % (one_["ci_joint"], two_["ci_joint"], one_["ci_cell"], two_["ci_cell"]))
    pool_ = ra["early>mid"]["pooled"]
    check(pool_["k"] == 11 and pool_["kh"] == 9 and near(pool_["expected"], 3 * 5 / 9.0 + 2 * 0.8 + 6 * 8 / 9.0), "pooled record: passers, hang-free passers and the expected count at the base rates")
    check(0.55 < pool_["mc"]["p50"] < 1.5 and pool_["mc"]["p95"] >= pool_["mc"]["p50"] and abs(pool_["mc"]["reach"] - pool_["exact_p"]) < 0.12,
          "pooled control: the Monte Carlo median lift of random subsets is about 1 and its reach agrees with the exact convolved tail (%r vs %r)" % (pool_["mc"], pool_["exact_p"]))
    check(0.0 < pm["mc_lift"][0] and pm["mc_lift"][0] <= pm["mc_lift"][1] and abs(pm["mc_reach"] - pm["exact_p"]) < 0.12, "pair control: Monte Carlo reach agrees with the exact tail (%r vs %r)" % (pm["mc_reach"], pm["exact_p"]))
    # EXTREME fixture F: the passers (S >= q75: f8 f9 f10) hang nowhere in n365 but carry 10 stuck days in EVERY half-year, the other seven carry a 365-day basket in EVERY half-year and no stuck days.
    # Every replicate then has the same numbers, so every bootstrap interval collapses onto the point value, which is known by hand.
    funits = []
    for era in ERAS:
        labs = window_labels(era)
        for i in range(10):
            hang = dict((lab, (0, 10.0)) for lab in labs) if i >= 7 else dict((lab, (1, 0.0)) for lab in labs)
            funits.append(_unit("FFFFFF", era, "f%d" % (i + 1), 10 * (i + 1), 10 * (i + 1), hang))
    AF = analyse(funits, n_boot=60, n_ctl=60)
    rf = AF["res"]["R1_75"]["early>mid"]
    pf, gf = rf["pairs"]["FFFFFF"], rf["pooled"]
    check(pf["k"] == 3 and pf["kh"] == 3 and near(pf["lift"], 10 / 3.0), "extreme fixture: the 3 widest steps are all hang-free against 3 of 10 -> lift 10/3")
    check(pf["ci"][:2] == (pf["lift"], pf["lift"]) or (near(pf["ci"][0], 10 / 3.0) and near(pf["ci"][1], 10 / 3.0)), "extreme fixture: the lift interval collapses onto 10/3 (it is built from the hang-free flags of the replicates)")
    check(near(pf["stuck_ratio"], 10 / 3.0) and near(pf["stuck_ci"][0], 10 / 3.0) and near(pf["stuck_ci"][1], 10 / 3.0), "extreme fixture: the stuck-days ratio and its interval are 10/3 (built from the stuck days of the replicates)")
    check(pf["n365_ratio"] == 0.0 and pf["n365_ci"][0] == 0.0 and pf["n365_ci"][1] == 0.0, "extreme fixture: the passers hold no 365-day basket -> ratio 0 and its interval 0 (built from the baskets of the replicates)")
    check(near(gf["ci_cell"][0], 10 / 3.0) and near(gf["ci_joint"][1], 10 / 3.0) and near(gf["stuck_ci"][0], 10 / 3.0) and gf["n365_ci"][1] == 0.0 and near(gf["lift"], 10 / 3.0) and near(gf["stuck_ratio"], 10 / 3.0), "extreme fixture: the pooled record carries the same numbers and intervals")
    check(near(pf["stuck_med_pass"], 150.0) and pf["stuck_med_cell"] == 0.0 and near(pf["n365_mean_cell"], 10.5), "extreme fixture read on mid: stuck 10 x 15 half-years = 150 per passer, the cell median 0, 15 baskets per non-passer -> 10.5 on average")
    pe_ = AF["res"]["R1_75"]["mid>early"]["pairs"]["FFFFFF"]
    check(near(pe_["stuck_med_pass"], 100.0) and near(pe_["n365_mean_cell"], 7.0), "extreme fixture read on early: the early window has 10 half-years -> 100 stuck days per passer, 7 baskets on average")


def _t_run(check, near) -> None:
    with tempfile.TemporaryDirectory() as pool, tempfile.TemporaryDirectory() as cdir:
        for era in ERAS:
            for hx in ("aaaaaaa1", "bbbbbbb2"):
                fn = os.path.join(pool, "AAAAAA_f_%s_%s.json.gz" % (hx, WINDOW_NAME[era]))
                if era == "early" and hx == "bbbbbbb2":
                    with io.open(fn, "wb") as fh:
                        fh.write(b"garbage")
                else:
                    with gzip.open(fn, "wt", encoding="utf-8") as fh:
                        json.dump(_synth_doc("AAAAAA", era, "f_" + hx), fh)
        listing = sorted(os.listdir(pool))
        book = _FakeBook()
        hooks = {"base_of": lambda s: _BASE, "ref_of": lambda s: ("CAT", "abcdef12"), "money": lambda s: book}
        drawl = lambda sym: {"names": ["f_aaaaaaa1", "f_bbbbbbb2", "f_ccccccc3"], "patch": {}, "champion_ref": {}}      # noqa: E731
        units, info, entries = collect(["AAAAAA"], listing=listing, hooks=hooks, draw_loader=drawl, pool=pool, cache_dir=cdir, log=lambda *_a: None)
        check(len(entries) == 4 and len(units) == 4 and sum(1 for u in units if u["valid"]) == 3, "collect: four documents listed, three valid, the garbage one refused")
        rows = dict(((r["sym"], r["era"]), r) for r in corpus_rows(units, info))
        re_, rm_ = rows[("AAAAAA", "early")], rows[("AAAAAA", "mid")]
        check((re_["draw"], re_["found"], re_["valid"], len(re_["refused"]), re_["missing"]) == (3, 2, 1, 1, 1) and re_["refused"][0][1].startswith("unreadable") and (rm_["draw"], rm_["found"], rm_["valid"], len(rm_["refused"]), rm_["missing"]) == (3, 2, 2, 0, 1),
              "corpus_rows: draw 3, found 2, one unreadable on early; mid has both: %r %r" % (re_, rm_))
        check(re_["hf"] == 0 and re_["stopped"] == 1 and rm_["stopped"] == 2 and re_["short"] == 1 and re_["patch_diff"] == 0 and re_["src"]["own"] == 1, "corpus_rows: the synthetic document hangs (hang-free 0), is stopped out and short; money from the book")
        st = status(["AAAAAA"], cache_dir=cdir, pool=pool, listing=listing, draw_loader=drawl, log=lambda *_a: None)
        check(st == {("AAAAAA", "early"): [2, 1], ("AAAAAA", "mid"): [2, 2]}, "status: documents and how many are cached for THIS script (the refused one is not cached): %r" % (st,))
        for hx, field, bogus in (("aaaaaaa1", "params", "stale"), ("bbbbbbb2", "src_size", -1)):
            cf = os.path.join(cdir, "AAAAAA_f_%s_%s.json" % (hx, WINDOW_NAME["mid"]))
            with io.open(cf, encoding="utf-8") as fh:
                dd = json.load(fh)
            dd["meta"][field] = bogus
            with io.open(cf, "w", encoding="utf-8") as fh:
                json.dump(dd, fh)
            st2 = status(["AAAAAA"], cache_dir=cdir, pool=pool, listing=listing, draw_loader=drawl, log=lambda *_a: None)
            check(st2[("AAAAAA", "mid")] == ([2, 1] if field == "params" else [2, 0]), "status: a cache file of another script (params) or another source file (size) does not count: %r" % (st2,))
        calls0 = book.calls
        collect(["AAAAAA"], listing=listing, hooks=hooks, draw_loader=drawl, pool=pool, cache_dir=cdir, log=lambda *_a: None)
        check(book.calls == calls0 + 2, "collect: the second pass recomputes the two mid documents whose cache files were made stale and serves the rest from the cache (%d money lookups)" % (book.calls - calls0))
        # validate: the cached money against a fresh computation
        ents = [e for e in entries if e["era"] == "mid"][:1]
        lines = []
        rc_ok = validate(1, ["AAAAAA"], log=lines.append, entries=ents, hooks=hooks, fresh_book=lambda s: _FakeBook(), cache_dir=cdir)
        check(rc_ok == 0 and any("0 documents differ" in x for x in lines), "validate: a cache that agrees with the fresh computation passes")

        class _Off(_FakeBook):
            def get(self, era, name, path, doc):
                m, src = _FakeBook.get(self, era, name, path, doc)
                return dict(m, income=m["income"] + 0.5), src
        lines2 = []
        rc_bad = validate(1, ["AAAAAA"], log=lines2.append, entries=ents, hooks=hooks, fresh_book=lambda s: _Off(), cache_dir=cdir)
        check(rc_bad == 1 and any("DIFF" in x and "income" in x for x in lines2) and any("1 documents differ" in x for x in lines2), "validate: a money cell that differs from the fresh computation is reported and fails")


def _fakeA():
    A = {"res": {}}
    for rn in RULES:
        A["res"][rn] = {}
        for d in DIRS:
            pairs = dict(("P%d" % i, {"lift": 1.0, "k": 10, "thin": False, "cost": {"trades_ratio": 1.0, "verdict": "win", "floor_ratio": 1.0}}) for i in range(7))
            A["res"][rn][d] = {"pairs": pairs, "pooled": {"lift": 1.0, "exact_p": 0.5, "mc": {"p50": 1.0, "p95": 1.5, "reach": 0.5}, "cost": {"trades_med": 1.0, "trades_n_ge": 0}}}
    return A


def _t_scorer(check, near) -> None:
    def hit(A, k):
        return score(A)[k - 1]["hit"]

    def setl(A, rule, d, idx, **kw):
        for i in idx:
            rec = A["res"][rule][d]["pairs"]["P%d" % i]
            for key, val in kw.items():
                if key in ("trades_ratio", "verdict", "floor_ratio"):
                    rec["cost"][key] = val
                else:
                    rec[key] = val
    A = _fakeA()
    check(all(it["hit"] is False for it in score(A)), "scorer: the all-null corpus misses every item")
    # (1) lift >= 2.0 in >= 5 of 7 pairs, in both directions
    for d in DIRS:
        setl(A, "R1_75", d, range(5), lift=2.0)
    check(hit(A, 1) is True, "item 1: exactly 2.0 in exactly 5 of 7 pairs in both directions is a HIT")
    setl(A, "R1_75", DIRS[1], [4], lift=1.99)
    check(hit(A, 1) is False, "item 1: 1.99 is not 2.0 (4 pairs in one direction -> MISS)")
    setl(A, "R1_75", DIRS[1], [4], lift=2.0)
    setl(A, "R1_75", DIRS[0], [4], lift=None)
    check(hit(A, 1) is False, "item 1: an undefined lift (no base rate) does not count")
    A = _fakeA()
    setl(A, "R1_75", DIRS[0], range(5), lift=2.5)
    setl(A, "R1_75", DIRS[1], range(2, 7), lift=2.5)
    it = score(A)[0]
    check(it["hit"] is True and it["alts"][0][1] is False and "3 pairs" in it["alts"][0][2], "item 1: five pairs per direction but only 3 pairs in BOTH -> primary HIT, alternative B MISS")
    setl(A, "R1_75", DIRS[0], range(5), thin=True)
    check(score(A)[0]["alts"][1][1] is False and score(A)[0]["hit"] is True, "item 1: alternative C drops the thin cells, the primary reading does not")
    # (2) R2 q25 lift >= 1.5 in >= 4 of 7 pairs
    A = _fakeA()
    for d in DIRS:
        setl(A, "R2_25", d, range(4), lift=1.5)
    check(hit(A, 2) is True, "item 2: exactly 1.5 in exactly 4 of 7 pairs, both directions -> HIT")
    setl(A, "R2_25", DIRS[0], [3], lift=1.49)
    it2 = score(A)[1]
    check(it2["hit"] is False and it2["alts"][1][1] is True and it2["alts"][0][1] is False, "item 2: 3 pairs in one direction -> MISS; the other direction alone is a HIT (alternative reading)")
    # (3) R3: pooled lift >= 2.5 and fewer than 5 candidates in more than half of the pairs
    A = _fakeA()
    for d in DIRS:
        A["res"]["R3"][d]["pooled"]["lift"] = 2.5
        setl(A, "R3", d, range(4), k=4)
    check(hit(A, 3) is True, "item 3: pooled 2.5 and 4 of 7 pairs with 4 candidates -> HIT")
    setl(A, "R3", DIRS[0], [3], k=5)
    check(hit(A, 3) is False, "item 3: a pair with exactly 5 candidates is not thin -> 3 of 7 is not more than half -> MISS")
    setl(A, "R3", DIRS[0], [3], k=4)
    A["res"]["R3"][DIRS[1]]["pooled"]["lift"] = 2.49
    check(hit(A, 3) is False, "item 3: pooled lift 2.49 -> MISS")
    # (3) with an even number of pairs: exactly half of them thin is NOT more than half
    E6 = _fakeA()
    for rn in RULES:
        for d in DIRS:
            del E6["res"][rn][d]["pairs"]["P6"]
    for d in DIRS:
        E6["res"]["R3"][d]["pooled"]["lift"] = 2.5
        for i in range(3):
            E6["res"]["R3"][d]["pairs"]["P%d" % i].update({"k": 4, "lift": 2.5})
        E6["res"]["R3"][d]["pairs"]["P3"]["lift"] = 2.5            # four pairs lift 2.5, only three of them are thin
    it3e = score(E6, n_expected=6)[2]
    check(it3e["hit"] is False and it3e["alts"][0][1] is False, "item 3: 3 thin pairs of 6 is exactly half, not more than half -> MISS (primary and alternative A)")
    for d in DIRS:
        E6["res"]["R3"][d]["pairs"]["P3"].update({"k": 4, "lift": 2.5})
    it3f = score(E6, n_expected=6)[2]
    check(it3f["hit"] is True and it3f["alts"][0][1] is True, "item 3: 4 thin pairs of 6 -> HIT (primary and alternative A)")
    # (4) the passers trade at least 1.5 times the cell median
    A = _fakeA()
    for d in DIRS:
        A["res"]["R1_75"][d]["pooled"]["cost"]["trades_med"] = 1.5
    check(hit(A, 4) is True, "item 4: median trades ratio exactly 1.5 in both directions -> HIT")
    A["res"]["R1_75"][DIRS[0]]["pooled"]["cost"]["trades_med"] = 1.49
    check(hit(A, 4) is False, "item 4: 1.49 -> MISS")
    A = _fakeA()
    for d in DIRS:
        A["res"]["R1_75"][d]["pooled"]["cost"]["trades_n_ge"] = 4
        A["res"]["R2_25"][d]["pooled"]["cost"]["trades_med"] = 1.6
    it4 = score(A)[3]
    check(it4["hit"] is False and it4["alts"][0][1] is True and it4["alts"][1][1] is False and it4["alts"][2][1] is True,
          "item 4 alternatives: rule R2 q25 at x1.6 -> HIT, rule R3 at x1.0 -> MISS, 4 pairs at >= 1.5 (read from R1 q75) -> HIT")
    # (5) yearly ratio NOT better in >= 4 of 7 pairs, floor lower in >= 5 of 7
    A = _fakeA()
    for d in DIRS:
        setl(A, "R1_75", d, range(4), verdict="loss")
        setl(A, "R1_75", d, range(5), floor_ratio=0.99)
    check(hit(A, 5) is True, "item 5: 4 pairs not better and 5 pairs with a lower floor in both directions -> HIT")
    setl(A, "R1_75", DIRS[1], [3], verdict="win")
    check(hit(A, 5) is False, "item 5: only 3 pairs not better -> MISS")
    setl(A, "R1_75", DIRS[1], [3], verdict="tie")
    check(hit(A, 5) is True, "item 5: a TIE is 'not better'")
    setl(A, "R1_75", DIRS[1], [4], floor_ratio=1.0)
    check(hit(A, 5) is False, "item 5: a floor ratio of exactly 1.0 is not lower -> 4 of 7 -> MISS")
    A5 = _fakeA()
    for d in DIRS:
        setl(A5, "R2_25", d, range(4), verdict="loss")
        setl(A5, "R2_25", d, range(5), floor_ratio=0.5)
    it5 = score(A5)[4]
    check(it5["hit"] is False and it5["alts"][0][1] is True and it5["alts"][1][1] is False, "item 5 alternatives: rule R2 q25 with 4 pairs not better and 5 lower floors -> HIT; rule R3 -> MISS")
    # (6) the control reproduces less than half of the rule's lift
    A = _fakeA()
    for d in DIRS:
        A["res"]["R1_75"][d]["pooled"].update({"lift": 2.0})
        A["res"]["R1_75"][d]["pooled"]["mc"] = {"p50": 0.99, "p95": 1.5, "reach": 0.01}
    it6 = score(A)[5]
    check(it6["hit"] is True and it6["alts"][0][1] is False, "item 6: control 0.99 over rule 2.0 is under half -> HIT; the 95th-percentile reading (1.5 / 2.0) is a MISS")
    it6b = score(A)[5]
    check(it6b["alts"][1][1] is True and "-0.01" in it6b["alts"][1][2] and it6b["alts"][2][1] is False, "item 6: alternative B (the control's excess over 1 against the rule's) -0.01 is under half; alternative C (exact tail <= 0.05) is a MISS at 0.5")
    for d in DIRS:
        A["res"]["R1_75"][d]["pooled"]["exact_p"] = 0.05
    check(score(A)[5]["alts"][2][1] is True, "item 6: alternative C holds at an exact tail of exactly 0.05")
    A["res"]["R1_75"][DIRS[1]]["pooled"]["mc"]["p50"] = 1.0
    check(hit(A, 6) is False, "item 6: control exactly half of the rule's lift is NOT less than half -> MISS")
    A["res"]["R1_75"][DIRS[1]]["pooled"]["mc"]["p50"] = 0.5
    A["res"]["R1_75"][DIRS[1]]["pooled"]["lift"] = None
    check(hit(A, 6) is False, "item 6: no pooled lift -> MISS, no crash")
    # incomplete corpus
    small = _fakeA()
    for d in DIRS:
        del small["res"]["R1_75"][d]["pairs"]["P6"]
    check(all(it["hit"] is None for it in score(small)) and "NOT SCORABLE" in score_lines(score(small))[0], "scorer: fewer than 7 pairs is NOT SCORABLE, not a MISS")
    # decision line
    A = _fakeA()
    for d in DIRS:
        setl(A, "R1_75", d, range(5), lift=2.0)
    ln = decision_line(score(A), A)
    check("DESIGN" in ln and "NOT a gate" in ln and "turnover clause withdrawn" in ln, "decision: item 1 holding in both directions -> design step 2; turnover is information only")
    ln2 = decision_line(score(_fakeA()), _fakeA())
    check("no step 2" in ln2 and "NOT a gate" in ln2, "decision: item 1 missing -> no step 2, still prints the trades ratio as information")
    lines = score_lines(score(A))
    check(lines[0].startswith("HIT  (1)") and any(x.startswith("MISS (2)") for x in lines) and any("alternative reading" in x for x in lines), "score_lines: HIT/MISS prefix, one line per item, alternatives beside it")
    # the trades gate is NOT in the decision: a huge trades ratio with item 1 holding still says DESIGN
    for d in DIRS:
        A["res"]["R1_75"][d]["pooled"]["cost"]["trades_med"] = 9.0
    check("DESIGN" in decision_line(score(A), A), "decision: the withdrawn turnover clause does not gate step 2 (trades x9.0 still designs)")


def _t_render(check, near) -> None:
    units = _synth_units()
    A = analyse(units, n_boot=200, n_ctl=200)
    rows = corpus_rows(units, dict(((u["sym"], u["era"]), {"draw": 9, "found": 9, "missing": [], "extra": [], "p15_dup": 0, "p15_orphan": 0}) for u in units))
    text = render(A, rows, units, argv_text="--run", when="01.01.2026 00:00", entries=len(units))
    check("ПРОИСХОЖДЕНИЕ: written 01.01.2026 00:00" in text and "script md5 " + code_fingerprint() in text, "report: the ПРОИСХОЖДЕНИЕ line carries the date and the md5 of the script")
    check("RULE R1_75" in text and "HELD-OUT" in text and "SAME-ERA REFERENCE" in text and "EARLY-ONLY PAIRS" in text and "SCORED PREDICTIONS" in text and "AMENDED DECISION" in text, "report: rule tables, held-out and same-era readings, early-only reference, scorer and decision are all there")
    check("NOT SCORABLE" in text and text.count("ГРАНИЦА КОРПУСА") >= 3, "report: a small corpus is NOT SCORABLE; the typed caveats name their kind")
    check("trd pas" in text and "hf&so" in text and "POOLED:" in text and "independent episode blocks" in text, "report: the trades column, the stop-out columns, the pooled line and the block count are printed")
    glyphs = "".join(chr(c) for c in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))       # the typographic minus, multiplication sign, approx, le, ge, plus-minus (built by code: an editor expands escapes)
    lines = text.split("\n")
    i0 = [i for i, ln in enumerate(lines) if ln.startswith("RULE R1_75") and "thresholds from the mid cell, outcome read on the early" in ln][0]
    row = [ln for ln in lines[i0:i0 + 6] if ln.lstrip().startswith("AAAAAA")][0]
    check(re.search(r"2/3 \|\s+0\.44\s+1\.50 ", row) is not None and re.match(r"\s+AAAAAA\s+9\s+4\s+3\s+2/3", row) is not None, "report: the AAAAAA row of R1 q75 read on early shows cell 9, hang-free 4, pass 3, 2/3, base 0.44, lift 1.50: %r" % row)
    j0 = [i for i, ln in enumerate(lines) if ln.startswith("RULE R1_75") and "thresholds from the early cell, outcome read on the mid" in ln][0]
    row2 = [ln for ln in lines[j0:j0 + 6] if ln.lstrip().startswith("AAAAAA")][0]
    check(re.search(r"2/3 \|\s+0\.56\s+1\.20 ", row2) is not None, "report: read on mid the same pair shows base 0.56 and lift 1.20: %r" % row2)
    bad = [ch for ch in text if ch in glyphs]
    src = io.open(os.path.abspath(__file__), encoding="utf-8").read()
    bad_src = [ch for ch in src if ch in glyphs]
    check(not bad and not bad_src, "ASCII-only math: no Unicode minus, multiplication sign, approx, le/ge or plus-minus in the report or in the script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))      # the Russian income/floor phrase table_lint looks for
    check("table:ok" in src.split("from __future__", 1)[0] and phrase not in src and phrase not in text,
          "lint: the `table:ok` comment is near the top and the Russian income/floor phrase is nowhere")
    check(RULE_TEXT.keys() == RULES.keys() and set(PAIRS_BOTH) | set(PAIRS_EARLY_ONLY) == set(ALL_PAIRS) and len(PAIRS_BOTH) == 7, "constants: every rule has its text, seven pairs with both eras")


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def near(a, b, tol=1e-9):
        return a is not None and abs(a - b) <= tol
    t0 = time.time()
    _t_pure(check, near)
    _t_stats(check, near)
    _t_docs(check, near)
    _t_run(check, near)
    _t_analysis(check, near)
    _t_scorer(check, near)
    _t_render(check, near)
    if bad:
        for m in bad:
            print("  - " + m)
        print("t612_hangfree_rules self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t612_hangfree_rules: OK (%.1f s: quantile and the rules at exactly the quantile, the train-cell thresholds in both directions, lifts and pooled lifts by hand, the exact hypergeometric control and its "
          "convolution, the Monte Carlo control against the exact tail, the bootstrap by hand, hang yardsticks of a synthetic document at 180/365 days and the open-cycle aging, duplicates and the draw, the caches and the "
          "money book, the cost against the cell median and the tie band, the scorer at all its boundaries, the report)" % (time.time() - t0))
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    syms = tuple(x for x in a.syms.split(",") if x)
    eras = tuple(x for x in a.eras.split(",") if x)
    if a.self_test:
        return self_test()
    if a.status:
        status(syms, eras)
        return 0
    if a.validate:
        return validate(a.validate, syms)
    if a.run:
        return run(syms, eras, use_cache=not a.no_cache, write=a.write, n_boot=a.boot, argv_text=" ".join(["--run", "--syms", a.syms, "--eras", a.eras] + (["--no-cache"] if a.no_cache else [])))
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
