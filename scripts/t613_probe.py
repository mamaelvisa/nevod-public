#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""T-613 STAGE 0: THE R1 WIDE-STEP REGION - DOSE, SEPARATION OF STEP FROM TAKE, FIELD SCAN, RANK PRE-CHECK, OBJECTIVE ANATOMY, PAIRED VERSUS CROSS-SECTION, WHERE THE EXCESS SITS.
Zero engine time: it reads EXISTING run documents of logs/t485_hist/pool and prints a descriptive report plus the scorer of predict_1018probe (docs/tasks.yaml T-613).  The items P1..P7, their thresholds and the
decision rules were written in the task BEFORE any number existed; this module implements them literally and prints alternative readings beside every primary reading whose text is ambiguous.

REUSED, NOT COPIED: scripts/t612_hangfree_rules.py (imported as T; never edited): the corpus loader (list_docs / select_documents / parse_pool_name), the per-document unit cache (doc_result: n365, stuck days,
half-year blocks, money cells income / floor / yearly / trades from the stamp-validated logs/t509/metrics_fresh_<SYM>.json), quantile, rule_thresholds / rule_passes (R1 q75), cell_eval, cost_record, tie_verdict,
flag_agreement / flag_pooled, the block-bootstrap machinery (era_universe, rep_values, draw_mult, seeded, interval) and the exact small-sample helpers.  scripts/rank_signal.py (check / signal, mode 'warn') is the
rank pre-check of P4.  This module's OWN per-document extras (cycle-lifetime quantiles, shares above 30 / 90 days, the first 365-day basket's half-year, closed profit in the window, the 16 draw fields) are cached in
logs/t613/<SYM>_<name>_<window>.json, valid while the document stamp (size, mtime_ns), the champion base and the md5 of the EXTRACTION code (extras_of, half_of, _ep) are unchanged.

DEFINITIONS (all as T-612 unless said)
  CANDIDATE  an unselected fresh draw f_<hex> (logs/t509/fresh_<SYM>.json, seed 1004) run on the adaptive pool route on two history windows: early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01.  Seven pairs have
             both eras (AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY); EURUSD GBPNZD NZDUSD are early-only: reference rows only, never in a pooled figure that needs two eras.
  S, T, q    geometric mean of the buy and sell BASE step (S) and base take (T); q = T/S (T-612 geometry()).  hang-free = no cycle of 365 days or more (an open cycle counts at its age at the tape end).
  n365       cycles of 365 days or more in a document, open ones at their age;  STUCK DAYS = days beyond day 180 (t594_lever_paired.stuck_days, through the t612 unit).
  LIFETIME   quantiles over ALL cycles of the document, in days (hours / 24), linear interpolation (t612.quantile); the share of cycles above 30 / 90 days is strict (> 30, > 90).
  RELATIVE RATE of a group G pooled by pair = (sum of n365 over G) / (sum over the candidates of G of THEIR PAIR'S mean n365 per candidate in that era): observed over the count expected at the pair's own base rate.
             A pair whose mean n365 is 0 in an era contributes nothing (0 over 0) and is LISTED.  A ratio of two relative rates is a LIFT RATIO.  The same form is used for stuck days.
  QUINTILE / TERCILE  rank based inside each pair's cell of an era, ties broken by candidate name, sizes equal up to 1 (position * k // n).
  INCOME     liquidation income of the t612 money cell (= closed profit + end mark).  CLOSED PROFIT here = the sum of the profit of cycles closed inside the era's window [a, b) (the t508 / t514 definition: close
             epoch in the window, exact seconds); END MARK = income - closed profit (the floating result of the baskets still open at the tape end; the same quantity as t594_lever_paired.real_metric 'terminal',
             which this module does not recompute because it needs the hourly curves: 6 s a document).  Income is always a DIFFERENCE (group median minus cell median, median over pairs), never a ratio across
             negative medians; FLOOR (always positive) is a ratio; trades a ratio; the yearly ratio is judged by the project's tie band (t594_age_report.tie_verdict) through t612.cost_record.
  STOP-OUT   0 BY CONSTRUCTION at the documents' deposit of 10,000,000 units: it is not risk information and is not reported; the floor is printed as a share of the deposit.

ITEMS (literal from docs/tasks.yaml T-613 design_1018 and the builder brief)
  P1 DOSE-RESPONSE    quintiles of S, of T, of q per pair and era, pooled by pair: hang-free share, relative rate of n365 and of stuck days, median and p95 lifetime (median over candidates of each candidate's
                      median / p95), share of cycles above 30 and 90 days, income difference (closed and end mark apart), floor ratio, yearly ratio verdicts, trades ratio.  Monotonicity: violations among the 4
                      steps (a step against the expected direction: S down, T up, q up; ties are not violations), Q5/Q1 and Q1/Q5 of the relative rate; the step at which the yearly ratio starts to fall.
  P2 S FROM T FROM q  3x3 table S tercile x T tercile pooled by pair (relative rate, cell sizes), S effect = rate(S top)/rate(S bottom) inside each T tercile, T effect inside each S tercile, a Mantel-Haenszel
                      rate ratio (strata = pairs; adjusted: strata = pair x the other tercile) with a block-bootstrap interval, rho(S, q) per pair.
  P3 DRAW-FIELD SCAN  the 16 draw fields without S, T, q and their per-side members: the 12 per-side fields AND the 6 side aggregates (geometric mean when the field is strictly positive in the whole corpus,
                      arithmetic mean otherwise) = family size 18 (alternatives 12 and 6 printed); per-pair Spearman rho with n365, Fisher z weighted by n - 3, p by a pair-stratified permutation test
                      (2000 shuffles within the pair, fixed seed), Holm at 0.05 in the TRAIN era, then the same sign with raw p < 0.05 in the OTHER era, both directions.  Output: rule SHAPES.
  P4 RANK PRE-CHECK   inside the R1 q75 passers (and the whole cell for reference): scripts/rank_signal.py between the eras on the SAME candidates, per pair and direction, for yearly ratio, floor, stuck days, n365 and
                      p95 lifetime.  Spearman rho is symmetric: the two directions differ in spread, drift and ratio only (the spread is that of the selection era).
  P5 OBJECTIVE ANATOMY cross-era agreement of five definitions of 'no hangs / short life': the flag (phi per pair, pooled by Fisher z; pooled lift t612.flag_pooled), n365, stuck days, p95 lifetime, share of cycles
                      above 90 days (Spearman rho per pair pooled by Fisher z; lift of 'better half on the other era' = candidates at or below the era's median on both, over the independence expectation).
  P6 PAIRED v CROSS   (a) the w13_ twins against their f_ parents (the pairing of t594_lever_paired.compare: levp_<SYM>.json parent_of; its BASE is the p15_ twin where one exists, here the f_ parent is primary and
                      the p15_ basis the alternative): ratio of sums of n365 per cell, slope = ln(ratio pooled) / log2(1.3); (b) Poisson regression of n365 on log2(S), common slope, intercept per pair x era
                      stratum (conditional likelihood), block-bootstrap interval; reference the pool's published fit 0.80 per doubling (T-594.2, ln 0.8 = -0.223).
  P7 WHERE THE EXCESS SITS the T-612 R1_75 pooled lift recomputed, leave-one-pair-out, without the pairs whose base rate is under 3 percent, without the largest blocks (two, and five; EPISODE blocks = pair x
                      half-year as in T-612 and the reader's recount are primary, CALENDAR half-years of all pairs together the alternative; ranked by the baskets hosted by all candidates of the cell), the share of the excess
                      per pair, era and half-year block under BOTH datings: FIRST-BASKET (a hanging candidate sits in the half-year of its first 365-day basket) and ALL-BASKETS (every 365-day basket sits in its own
                      open half-year; hang ratio = passers' baskets over the expected at the cell rate).

    python -X utf8 scripts/t613_probe.py --self-test
    python -X utf8 scripts/t613_probe.py --run [--syms AUDCAD,...] [--eras early,mid] --write docs/reports/T613_probe.txt
    python -X utf8 scripts/t613_probe.py --status [--syms ...]

PROVENANCE OF THE CONSTANTS: thresholds of the scorer = docs/tasks.yaml T-613 predict_1018probe as the builder brief restated them (P1 at most 1 violation and Q5/Q1 <= 0.6; P2 3 of 3 / 2 of 3; P3 at most 2 survivors and
no lot-factor field; P4 rho <= 0.4 on 5 of 7 pairs in both directions for yearly ratio and n365; P5 flag lowest, two highest in {stuck days, p95}, none above 0.4; P6 ratio 0.5..2.0; P7 1.5 and 1.3); the rank pre-check
thresholds are rank_signal's own (RHO_MIN 0.4, RATIO_MAX 1.0); the 3 percent base-rate drop is the written criterion of the task; THIN_MIN 5, HANG_DAYS 365, STUCK_FROM 180, the windows and the pairs come from
t612; the bootstrap and permutation seeds (6131, 6132) and sizes (2000) were chosen when this module was written, before the first number, and mirror t612's (6121, 2000).
"""
# table:ok - this report is DESCRIPTIVE: a dose-response / separation / scan measurement on one corpus with a scorer of written predictions; it is not a lever verdict table (the paired w13_ block of P6 is a ratio of sums with its trades-free count of baskets, printed as such)
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import inspect
import io
import json
import math
import os
import re
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import rank_signal as RS                       # noqa: E402 - the pre-check of CLAUDE.md, used as is (check / signal)
import t612_hangfree_rules as T                # noqa: E402 - the sibling instrument: corpus, units, quantiles, bootstrap blocks (never edited here)

SCHEMA = 1
CACHE_DIR = os.path.join(ROOT, "logs", "t613")
LEVP_PATH = os.path.join(ROOT, "logs", "t509", "levp_%s.json")
TASKS_YAML = os.path.join(ROOT, "docs", "tasks.yaml")
TASK_ID = "T-613"
PRED_FIELD = "predict_1018probe"

ERAS = T.ERAS
DIRS = T.DIRS                                  # ('early>mid', 'mid>early'): thresholds / passers from the first era, outcome read on the second
PAIRS_BOTH = T.PAIRS_BOTH
PAIRS_EARLY_ONLY = T.PAIRS_EARLY_ONLY
ALL_PAIRS = T.ALL_PAIRS
THIN_MIN = T.THIN_MIN
RULE = T.RULES[T.PRIMARY_RULE]                 # R1 q75: S at or above the q75 of the pair's draw (inclusive)

QUINTS, TERCS = 5, 3
BOOT_N, BOOT_SEED = 2000, 6131
PERM_N, PERM_SEED = 2000, 6132
HOLM_ALPHA, RAW_ALPHA = 0.05, 0.05
RHO_RANK = RS.RHO_MIN                          # 0.4: rank_signal's own bar
BASE_RATE_DROP = 0.03                          # the written drop criterion of the task: base rate under 3 percent in the outcome era
STEP_DOSE = 1.3                                # the w13_ twins scale the step by 1.3
PUBLISHED_SLOPE = math.log(0.8)                # T-594.2: 0.80 per doubling of the step, ln 0.8 = -0.223
T612_LIFT = {"early>mid": 2.37, "mid>early": 1.85}   # docs/reports/T612_hangfree_rules.txt: R1_75 pooled lift, outcome mid / outcome early (reference only)

# the scorer (docs/tasks.yaml T-613 predict_1018probe as restated in the builder brief)
P1_VIOL, P1_RATIO = 1, 0.6
P2_S_N, P2_T_N = 3, 2
P3_MAX = 2
P4_PAIRS = 5
P5_RHO = 0.4
P6_LO, P6_HI = 0.5, 2.0
P7_PAIR_LIFT, P7_BLOCK_LIFT = 1.5, 1.3

LOT_PREFIX = "multi_lots_factor"
SKIP_BASES = ("grid_step_base_pips", "take_proffit_base_pips")     # S and T and their per-side members: not scanned in P3
P4_METRICS = (("yearly", "yearly ratio"), ("floor", "floor"), ("stuck", "stuck days"), ("n365", "n365"), ("life_p95", "p95 lifetime"))
P5_DEFS = (("flag", "hang-free flag"), ("n365", "n365"), ("stuck", "stuck days"), ("life_p95", "p95 lifetime"), ("share90", "share of cycles > 90 d"))


def _f(v, spec="%.2f", none="n/a"):
    return none if v is None else spec % v


def _med(v):
    return T._med(v)


# ----------------------------------------------------------------------------------------------------------------
# extraction of one document: lifetimes, the first 365-day basket, closed profit, the draw fields
# ----------------------------------------------------------------------------------------------------------------
def fresh_fields() -> tuple:
    """The 16 draw fields in the order of t509_rank_transfer.FRESH_FIELDS (imported, not redefined)."""
    import t509_rank_transfer as T9
    return tuple(T9.FRESH_FIELDS)


def _ep(s):
    """UTC epoch seconds of 'YYYY-MM-DD[T ]HH:MM:SS...' (the convention of t354_short_ladder._ep); None when unreadable."""
    try:
        return int(dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


def half_of(open_time) -> str:
    """'2011H2' of an ISO open time (t594_ceiling_paired.halfyear through t612.block_label)."""
    import t594_ceiling_paired as P
    return T.block_label(P.halfyear(open_time))


def extras_of(doc: dict, base: dict, ab: tuple, fields: tuple = None) -> dict:
    """Everything this module needs from one run document that the t612 unit does not hold.  ab = (a, b) the window's epochs.  Cycle record: direction, open_time, close_time, closed, profit, levels, lifetime_hours."""
    cycles = doc.get("cycles_raw") or []
    blocks, nolabel, life_max = T.own_blocks(cycles)
    lifes = [(c.get("lifetime_hours") or 0) / 24.0 for c in cycles]
    first = None
    for c, life in zip(cycles, lifes):
        if life >= T.HANG_DAYS and c.get("open_time"):
            ot = str(c["open_time"])
            if first is None or ot < first:
                first = ot
    a, b = ab
    closed = 0.0
    for c in cycles:
        if c.get("closed") and c.get("profit") is not None and c.get("close_time"):
            t = _ep(c["close_time"])
            if t is not None and a <= t < b:
                closed += float(c["profit"])
    patch = dict(doc.get("config_patch") or {})
    cfg = dict(base)
    cfg.update(patch)
    fl = fields if fields is not None else fresh_fields()
    return {"n_cyc": len(lifes), "n30": sum(1 for x in lifes if x > 30.0), "n90": sum(1 for x in lifes if x > 90.0),
            "life_med": T.quantile(lifes, 0.5), "life_p95": T.quantile(lifes, 0.95), "life_max": life_max,
            "n365": sum(v[0] for v in blocks.values()) + nolabel[0], "stuck": sum(v[1] for v in blocks.values()) + nolabel[1],
            "blocks": blocks, "nolabel": list(nolabel), "first_block": half_of(first) if first else None,
            "closed": closed, "fields": dict((f, cfg.get(f)) for f in fl), "deposit": doc.get("deposit"), "geom": T.geometry(base, patch)}


def extractor_fp() -> str:
    """md5 of the source text of the extraction code: a cached extra is only as good as the code that wrote it (an edit of the ANALYSIS does not recompute the corpus)."""
    try:
        src = "".join(inspect.getsource(f) for f in (extras_of, half_of, _ep))
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr((SCHEMA, T.HANG_DAYS))).encode("utf-8")).hexdigest()[:12]


def doc_extras(entry: dict, base: dict, cache_dir: str = CACHE_DIR, hooks: dict = None, fields: tuple = None) -> dict:
    """The extras of one document, from logs/t613/<key>.json while its stamp (document size and mtime_ns, extractor md5, champion base and field list) is unchanged.  hooks = {read_doc, ab, fp} for the self-test."""
    hooks = hooks or {}
    st = os.stat(entry["path"])
    fl = fields if fields is not None else fresh_fields()
    base_fp = hashlib.md5(json.dumps([base.get(k) for k in fl], sort_keys=True).encode("ascii")).hexdigest()[:8]
    meta = {"schema": SCHEMA, "fp": hooks.get("fp") or extractor_fp(), "base": base_fp, "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    cache = os.path.join(cache_dir, entry["key"] + ".json")
    if os.path.exists(cache):
        try:
            with io.open(cache, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
        if old and old.get("meta") == meta:
            return old["x"]
    doc = (hooks.get("read_doc") or T.read_doc)(entry["path"])
    ab = hooks["ab"] if "ab" in hooks else T.window_epochs(entry["era"])
    x = extras_of(doc, base, ab, fl)
    del doc
    os.makedirs(cache_dir, exist_ok=True)
    tmp = cache + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"meta": meta, "x": x}, f, separators=(",", ":"))
    os.replace(tmp, cache)
    return x


def merge_unit(u: dict, x: dict) -> dict:
    """The t612 unit plus this module's extras.  A definition drift between the two extractions (n365, stuck days) is refused, not printed."""
    if u["n365"] != x["n365"] or abs(u["stuck"] - x["stuck"]) > 1e-6 * max(1.0, abs(u["stuck"])):
        raise ValueError("definition drift in %s %s %s: t612 n365 %r stuck %r, extras n365 %r stuck %r" % (u["sym"], u["era"], u["name"], u["n365"], u["stuck"], x["n365"], x["stuck"]))
    v = dict(u)
    for k in ("n_cyc", "n30", "n90", "life_med", "life_p95", "first_block", "closed", "fields", "deposit"):
        v[k] = x[k]
    v["endmark"] = (u["income"] - x["closed"]) if u.get("income") is not None else None
    v["share90"] = (x["n90"] / float(x["n_cyc"])) if x["n_cyc"] else None
    return v


def load_corpus(syms, eras=ERAS, log=print, pool: str = T.POOL, cache_dir: str = CACHE_DIR) -> dict:
    """The f_ candidates of the draw as merged units: {units, cells {(sym, era): [units sorted by name]}, info, refused, entries}."""
    entries, info = T.list_docs(syms, eras, pool=pool)
    units, refused, t0 = [], [], time.time()
    for i, e in enumerate(entries):
        u = T.doc_result(e)
        if not u.get("valid"):
            refused.append((e["key"], u.get("reason")))
            continue
        x = doc_extras(e, T.default_base(e["sym"]), cache_dir=cache_dir)
        units.append(merge_unit(u, x))
        if (i + 1) % 200 == 0:
            log("[T-613] %d / %d documents, %.0f s" % (i + 1, len(entries), time.time() - t0))
    return {"units": units, "cells": T.group_cells(units), "info": info, "refused": refused, "entries": entries}


# ----------------------------------------------------------------------------------------------------------------
# lever twins and their parents (P6)
# ----------------------------------------------------------------------------------------------------------------
def twin_pairs(sym: str, era: str, listing, levp: dict) -> tuple:
    """(pairs, missing): the w13_ / q70_ twins of levp_<SYM>.json (chosen, parent_of: the pairing of t594_lever_paired.compare) that have a document on the era; pairs = [{name, arm, parent, twin_file, parent_file,
    p15_file}], parent_file / p15_file None when the document is not in the listing.  missing = twins whose document is not in the listing."""
    names = set(listing)
    win = T.WINDOW_NAME[era]
    pairs, missing = [], []
    for nm in levp.get("chosen") or []:
        if nm == "champion" or "_" not in nm:
            continue
        arm = nm.split("_", 1)[0]
        par = (levp.get("parent_of") or {}).get(nm) or ("f_" + nm.split("_", 1)[1])
        tf = "%s_%s_%s.json.gz" % (sym, nm, win)
        if tf not in names:
            missing.append(nm)
            continue
        pf = "%s_%s_%s.json.gz" % (sym, par, win)
        qf = "%s_p15_%s_%s.json.gz" % (sym, par.split("_", 1)[1], win)
        pairs.append({"name": nm, "arm": arm, "parent": par, "twin_file": tf, "parent_file": pf if pf in names else None, "p15_file": qf if qf in names else None})
    return pairs, missing


def light_unit(sym: str, era: str, name: str, path: str, cache_dir: str = CACHE_DIR) -> dict:
    """n365 and S of any pool document (twin or parent), through the extras cache."""
    key = "%s_%s_%s" % (sym, name, T.WINDOW_NAME[era])
    x = doc_extras({"path": path, "key": key, "era": era}, T.default_base(sym), cache_dir=cache_dir)
    g = x["geom"]
    return {"sym": sym, "era": era, "name": name, "n365": x["n365"], "S": g["S"] if g else None, "T": g["T"] if g else None}


def load_twins(syms, eras=ERAS, pool: str = T.POOL, log=print, cache_dir: str = CACHE_DIR) -> dict:
    """The twin pairs of the lever legs: {pairs: [{sym, era, name, arm, twin, parent|None, p15|None}], missing: [(sym, era, name)]}."""
    listing = sorted(os.listdir(pool))
    out, missing = [], []
    for sym in syms:
        try:
            with io.open(LEVP_PATH % sym, encoding="utf-8") as f:
                levp = json.load(f)
        except (OSError, ValueError):
            continue
        for era in eras:
            prs, miss = twin_pairs(sym, era, listing, levp)
            missing += [(sym, era, m) for m in miss]
            for p in prs:
                row = {"sym": sym, "era": era, "name": p["name"], "arm": p["arm"], "parent_name": p["parent"],
                       "twin": light_unit(sym, era, p["name"], os.path.join(pool, p["twin_file"]), cache_dir),
                       "parent": light_unit(sym, era, p["parent"], os.path.join(pool, p["parent_file"]), cache_dir) if p["parent_file"] else None,
                       "p15": light_unit(sym, era, "p15_" + p["parent"].split("_", 1)[1], os.path.join(pool, p["p15_file"]), cache_dir) if p["p15_file"] else None}
                out.append(row)
    return {"pairs": out, "missing": missing}


# ----------------------------------------------------------------------------------------------------------------
# small statistics
# ----------------------------------------------------------------------------------------------------------------
def bin_ids(keyed: list, k: int) -> list:
    """Rank based bins of k classes: keyed = [(value, name)] per candidate; the bin of the candidate at sorted position p of n is p * k // n (sizes equal up to 1, ties broken by name)."""
    n = len(keyed)
    order = sorted(range(n), key=lambda i: keyed[i])
    out = [0] * n
    for pos, i in enumerate(order):
        out[i] = pos * k // n
    return out


def avg_ranks(v) -> list:
    """Average ranks (0-based): tied values share the mean of the positions they occupy (the convention of rank_signal._rank)."""
    n = len(v)
    order = sorted(range(n), key=lambda i: v[i])
    out = [0.0] * n
    k = 0
    while k < n:
        j = k
        while j + 1 < n and v[order[j + 1]] == v[order[k]]:
            j += 1
        for m in range(k, j + 1):
            out[order[m]] = (k + j) / 2.0
        k = j + 1
    return out


def spearman_or_none(a, b):
    """Spearman rho by average ranks; None when n < 3 or either column is constant (rank_signal.spearman returns 0.0 there, which would read as 'no relation' instead of 'undefined')."""
    n = len(a)
    if n < 3 or n != len(b):
        return None
    ra, rb = avg_ranks(list(a)), avg_ranks(list(b))
    ma, mb = sum(ra) / n, sum(rb) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = sum((x - ma) ** 2 for x in ra)
    db = sum((y - mb) ** 2 for y in rb)
    return num / math.sqrt(da * db) if da > 0 and db > 0 else None


def fisher_pool(items: list) -> tuple:
    """(rho, used): the correlations of pairs combined by Fisher z weighted by n - 3; items = [(r, n)]; a pair with r None or n <= 3 is not used.  (None, 0) when nothing is usable."""
    num = den = 0.0
    used = 0
    for r, n in items:
        if r is None or n is None or n <= 3:
            continue
        z = math.atanh(max(min(r, 1.0 - 1e-9), -1.0 + 1e-9))
        num += (n - 3) * z
        den += (n - 3)
        used += 1
    return (math.tanh(num / den), used) if den > 0 else (None, 0)


def holm(ps: list, alpha: float = HOLM_ALPHA) -> list:
    """Holm step-down: the sorted p-values are compared with alpha / (m - rank); the first failure stops the procedure.  Returns the rejection flags in the input order."""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    rej = [False] * m
    for rank, i in enumerate(order):
        if ps[i] <= alpha / (m - rank):
            rej[i] = True
        else:
            break
    return rej


def rel_rate(items: list):
    """Relative rate pooled by pair: items = [(count, pair mean per candidate)]; (sum of counts) / (sum of pair means) - the observed count over the count expected at each candidate's own pair rate.  None when the
    expectation is not positive."""
    den = sum(m for _c, m in items)
    return sum(c for c, _m in items) / den if den > 0 else None


def ratio_of(a, b):
    return a / b if (a is not None and b not in (None, 0, 0.0)) else None


def cell_means(cells: dict, key: str) -> dict:
    """{(sym, era): mean of u[key] over the cell}."""
    return dict((k, sum(u[key] for u in us) / float(len(us))) for k, us in cells.items() if us)


def zero_pairs(means: dict, era: str) -> list:
    """The pairs whose mean is 0 in the era (they contribute nothing to a relative rate and are listed)."""
    return sorted(s for (s, e), m in means.items() if e == era and m == 0)


def violations(series: list, direction: str):
    """Number of steps against the expected direction among the consecutive pairs of a series ('down' expects falling: a step up is a violation; 'up' the mirror); ties are not violations; None when a value is missing."""
    if any(v is None for v in series):
        return None
    if direction == "down":
        return sum(1 for a, b in zip(series, series[1:]) if b > a)
    return sum(1 for a, b in zip(series, series[1:]) if b < a)


def fall_step(series: list):
    """The first step k -> k+1 (as 'Q2>Q3' style labels from 1) at which the series falls (strictly); None when it never does or a value is missing."""
    for i in range(len(series) - 1):
        a, b = series[i], series[i + 1]
        if a is None or b is None:
            return None
        if b < a:
            return "Q%d>Q%d" % (i + 1, i + 2)
    return None


def needed(k: int, base, thr: float):
    """The smallest hang-free passer count that reaches a lift of `thr` for k passers at the cell's base rate; None without a base rate."""
    if base is None or base <= 0 or k <= 0:
        return None
    return int(math.ceil(thr * k * base - 1e-9))


# ----------------------------------------------------------------------------------------------------------------
# groups: counts, relative rates, costs (P1, P2)
# ----------------------------------------------------------------------------------------------------------------
def cost_block(units: list, mask) -> dict:
    """The members of a group against the MEDIAN of their cell (one pair, one era): t612.cost_record for trades / floor / yearly ratio, income as a DIFFERENCE split into closed profit and end mark."""
    c = T.cost_record(units, mask)
    pas = [u for u, m in zip(units, mask) if m]

    def md(fld, us):
        return _med([u.get(fld) for u in us])

    def diff(a, b):
        return a - b if (a is not None and b is not None) else None
    return {"k": c["k"], "income_diff": diff(c["income_pass"], c["income_cell"]), "closed_diff": diff(md("closed", pas), md("closed", units)),
            "end_diff": diff(md("endmark", pas), md("endmark", units)), "floor_ratio": c["floor_ratio"], "trades_ratio": c["trades_ratio"], "verdict": c["verdict"],
            "yearly_pass": c["yearly_pass"], "yearly_cell": c["yearly_cell"], "floor_pass": c["floor_pass"], "dep": _med([u.get("deposit") for u in units if u.get("deposit")])}


def cost_pool(blocks: list) -> dict:
    """Medians over the pairs that have members (income and its two parts as differences, floor and trades as ratios), the verdict counts of the yearly ratio, the floor as a share of the deposit."""
    b = [x for x in blocks if x["k"]]
    fs = [x["floor_pass"] / x["dep"] for x in b if x["floor_pass"] is not None and x["dep"]]
    return {"pairs": len(b), "income_diff": _med([x["income_diff"] for x in b]), "closed_diff": _med([x["closed_diff"] for x in b]), "end_diff": _med([x["end_diff"] for x in b]),
            "floor_ratio": _med([x["floor_ratio"] for x in b]), "trades_ratio": _med([x["trades_ratio"] for x in b]), "yearly_pass": _med([x["yearly_pass"] for x in b]),
            "won": sum(1 for x in b if x["verdict"] == "win"), "lost": sum(1 for x in b if x["verdict"] == "loss"), "tied": sum(1 for x in b if x["verdict"] == "tie"),
            "floor_share": _med(fs)}


def group_rate_stats(cells: dict, era: str, masks: dict, means: dict) -> dict:
    """Counts of a group (the members of `masks` = {sym: bool list over the pair's cell}) pooled by pair: size, per-pair sizes, thin flag (fewer than 5 candidates), hang-free share, relative rates of n365 and of stuck days."""
    sel, sizes = [], {}
    for sym in sorted(masks):
        us = cells[(sym, era)]
        pas = [u for u, m in zip(us, masks[sym]) if m]
        sizes[sym] = len(pas)
        sel += pas
    n = len(sel)
    return {"n": n, "sizes": sizes, "thin": n < THIN_MIN, "thin_pairs": sorted(s for s, v in sizes.items() if v < THIN_MIN),
            "hf": (sum(1 for u in sel if u["n365"] == 0) / float(n)) if n else None,
            "rr_n365": rel_rate([(u["n365"], means["n365"][(u["sym"], era)]) for u in sel]), "rr_stuck": rel_rate([(u["stuck"], means["stuck"][(u["sym"], era)]) for u in sel]),
            "raw_n365": (sum(u["n365"] for u in sel) / float(n)) if n else None, "sel": sel}


def group_stats(cells: dict, era: str, masks: dict, means: dict) -> dict:
    """group_rate_stats plus the lifetime columns and the cost block of the group against its cells."""
    r = group_rate_stats(cells, era, masks, means)
    sel = r.pop("sel")
    r["life_med"], r["life_p95"] = _med([u["life_med"] for u in sel]), _med([u["life_p95"] for u in sel])
    tot = sum(u["n_cyc"] for u in sel)
    r["share30"] = (sum(u["n30"] for u in sel) / float(tot)) if tot else None
    r["share90"] = (sum(u["n90"] for u in sel) / float(tot)) if tot else None
    r["cost"] = cost_pool([cost_block(cells[(s, era)], masks[s]) for s in sorted(masks)])
    return r


def make_means(cells: dict) -> dict:
    return {"n365": cell_means(cells, "n365"), "stuck": cell_means(cells, "stuck")}


def p1_era(cells: dict, era: str, syms, means: dict):
    """Quintiles of S, T and q inside each pair's cell of the era, pooled by pair.  Monotonicity is read on the relative rate of n365."""
    out = {}
    for var in ("S", "T", "q"):
        ids = {}
        for sym in syms:
            us = cells.get((sym, era))
            if us:
                ids[sym] = bin_ids([(u[var], u["name"]) for u in us], QUINTS)
        if not ids:
            return None
        rows = [group_stats(cells, era, dict((s, [i == k for i in ids[s]]) for s in ids), means) for k in range(QUINTS)]
        rr = [r["rr_n365"] for r in rows]
        direction = "down" if var == "S" else "up"
        raw = [r["raw_n365"] for r in rows]
        out[var] = {"rows": rows, "direction": direction, "viol": violations(rr, direction), "q5q1": ratio_of(rr[-1], rr[0]), "q1q5": ratio_of(rr[0], rr[-1]),
                    "viol_raw": violations(raw, direction), "q5q1_raw": ratio_of(raw[-1], raw[0]), "fall": fall_step([r["cost"]["yearly_pass"] for r in rows])}
    return out


# ----------------------------------------------------------------------------------------------------------------
# P2: S from T from q
# ----------------------------------------------------------------------------------------------------------------
def mh_value(y_by_sym: dict, strata: list):
    """Mantel-Haenszel rate ratio (exposed over unexposed) over strata = [(sym, exposed mask, unexposed mask)]: sum(a * n0 / (n1 + n0)) / sum(b * n1 / (n1 + n0)), a and b the counts of the exposed and unexposed,
    n1 and n0 their candidate numbers.  y_by_sym[sym] is an array (B, n) of counts (B = 1 for the point value).  Returns an array (B,), nan where the denominator is not positive."""
    num = den = 0.0
    B = None
    for sym, top, bot in strata:
        n1, n0 = int(np.sum(top)), int(np.sum(bot))
        Y = y_by_sym[sym]
        B = Y.shape[0]
        if n1 == 0 or n0 == 0:
            continue
        a, b = Y[:, np.asarray(top, dtype=bool)].sum(axis=1), Y[:, np.asarray(bot, dtype=bool)].sum(axis=1)
        num = num + a * n0 / float(n1 + n0)
        den = den + b * n1 / float(n1 + n0)
    if B is None:
        return np.array([np.nan])
    if np.isscalar(den):
        return np.full(B, np.nan)
    ok = den > 0
    return np.where(ok, num / np.where(ok, den, 1.0), np.nan)


def boot_summary(vals: np.ndarray, point) -> dict:
    """Interval of the finite replicates, their MEDIAN (the statistic is biased under block resampling, so the interval is not an interval for the point value), and the share of replicates above the point."""
    v = np.asarray(vals, dtype=float)
    v = v[np.isfinite(v)]
    if not len(v):
        return {"lo": None, "hi": None, "med": None, "n": 0, "above": None}
    lo, hi = np.percentile(v, [2.5, 97.5])
    return {"lo": float(lo), "hi": float(hi), "med": float(np.median(v)), "n": int(len(v)), "above": (float(np.mean(v > point)) if point is not None else None)}


def stratum_ratio(Y, top, bot):
    """(a / n1) / (b / n0) of one stratum (counts per candidate); None when undefined."""
    n1, n0 = int(np.sum(top)), int(np.sum(bot))
    if n1 == 0 or n0 == 0:
        return None
    a, b = float(Y[:, np.asarray(top, dtype=bool)].sum()), float(Y[:, np.asarray(bot, dtype=bool)].sum())
    return (a / n1) / (b / n0) if b > 0 else None


def p2_era(cells: dict, era: str, syms, means: dict, boot: dict = None, mode: str = "cell"):
    """The 3x3 table S tercile x T tercile pooled by pair, the S effect inside each T tercile, the T effect inside each S tercile, Mantel-Haenszel ratios (pair strata; adjusted: pair x the other tercile) with
    block-bootstrap summaries, rho(S, q) per pair, the stratum counts."""
    ids, sy = {}, [s for s in syms if cells.get((s, era))]
    if not sy:
        return None
    for sym in sy:
        us = cells[(sym, era)]
        ids[sym] = (np.array(bin_ids([(u["S"], u["name"]) for u in us], TERCS)), np.array(bin_ids([(u["T"], u["name"]) for u in us], TERCS)))
    grid = [[group_rate_stats(cells, era, dict((s, (ids[s][0] == i) & (ids[s][1] == j)) for s in sy), means) for j in range(TERCS)] for i in range(TERCS)]
    for row in grid:
        for g in row:
            g.pop("sel")
    s_eff = [ratio_of(grid[TERCS - 1][j]["rr_n365"], grid[0][j]["rr_n365"]) for j in range(TERCS)]
    t_eff = [ratio_of(grid[i][TERCS - 1]["rr_n365"], grid[i][0]["rr_n365"]) for i in range(TERCS)]
    ys = dict((s, np.array([[float(u["n365"]) for u in cells[(s, era)]]])) for s in sy)
    by = dict((s, boot[(s, era)][mode]) for s in sy) if boot else None
    top = TERCS - 1

    def strata(effect: str, adjust: bool) -> list:
        out = []
        for s in sy:
            a, b = (ids[s][0], ids[s][1]) if effect == "S" else (ids[s][1], ids[s][0])      # a = the exposure variable, b = the other one
            if not adjust:
                out.append((s, a == top, a == 0))
            else:
                for j in range(TERCS):
                    out.append((s, (a == top) & (b == j), (a == 0) & (b == j)))
        return out
    mh = {}
    for eff in ("S", "T"):
        for adj in (False, True):
            st = strata(eff, adj)
            pt = float(mh_value(ys, st)[0])
            pt = pt if pt == pt else None
            mh[(eff, adj)] = {"point": pt, "boot": boot_summary(mh_value(by, st), pt) if by else None, "nstrata": len(st)}
    adj_s = [stratum_ratio(ys[s], t, b) for s, t, b in strata("S", True)]
    adj_t = [stratum_ratio(ys[s], t, b) for s, t, b in strata("T", True)]
    rho = dict((s, spearman_or_none([u["S"] for u in cells[(s, era)]], [u["q"] for u in cells[(s, era)]])) for s in sy)
    return {"grid": grid, "s_eff": s_eff, "t_eff": t_eff, "s_lt1": sum(1 for e in s_eff if e is not None and e < 1.0), "s_n": sum(1 for e in s_eff if e is not None),
            "t_gt1": sum(1 for e in t_eff if e is not None and e > 1.0), "t_n": sum(1 for e in t_eff if e is not None), "mh": mh,
            "adj_s_lt1": sum(1 for e in adj_s if e is not None and e < 1.0), "adj_s_n": sum(1 for e in adj_s if e is not None),
            "adj_t_gt1": sum(1 for e in adj_t if e is not None and e > 1.0), "adj_t_n": sum(1 for e in adj_t if e is not None), "rho_sq": rho}


# ----------------------------------------------------------------------------------------------------------------
# P3: the scan of the draw fields
# ----------------------------------------------------------------------------------------------------------------
def field_defs(units: list, fields: tuple) -> list:
    """The scanned fields: every per-side draw field except S and T members (12) and the six side aggregates, the geometric mean when the field is strictly positive on every candidate and side of the corpus, the
    arithmetic mean otherwise.  [{label, kind, get(u)}]."""
    bases = []
    for f in fields:
        b = f.rsplit("_", 1)[0]
        if b not in bases:
            bases.append(b)
    defs = []
    for f in fields:
        if f.rsplit("_", 1)[0] in SKIP_BASES:
            continue
        defs.append({"label": f, "kind": "side", "get": (lambda u, f=f: u["fields"].get(f))})
    for b in bases:
        if b in SKIP_BASES:
            continue
        vals = [u["fields"].get(b + "_" + s) for u in units for s in ("buy", "sell")]
        positive = bool(vals) and all(v is not None and v > 0 for v in vals)

        def get(u, b=b, positive=positive):
            x, y = u["fields"].get(b + "_buy"), u["fields"].get(b + "_sell")
            if x is None or y is None:
                return None
            return math.sqrt(x * y) if positive else (x + y) / 2.0
        defs.append({"label": b + "_mean", "kind": "geo" if positive else "arith", "get": get})
    return defs


def _prep_pair(xs: list, ys: list):
    """(centred ranks of x, centred ranks of y, norm, n) of one pair, None when n < 4 or a column is constant."""
    if len(xs) < 4:
        return None
    rx, ry = np.array(avg_ranks(xs)), np.array(avg_ranks(ys))
    rxc, ryc = rx - rx.mean(), ry - ry.mean()
    d = math.sqrt(float((rxc ** 2).sum()) * float((ryc ** 2).sum()))
    return (rxc, ryc, d, len(xs)) if d > 0 else None


def perm_p(prep: list, rng, perm_n: int = PERM_N):
    """(combined rho, p): the pair-stratified permutation test of the Fisher-z combined rank correlation - the ranks of x are shuffled WITHIN each pair, never across pairs.  p = (1 + shuffles at least as extreme)
    / (shuffles + 1), two-sided.  (None, None) without a usable pair."""
    if not prep:
        return None, None
    w = sum(n - 3 for _a, _b, _d, n in prep)
    obs = 0.0
    for rxc, ryc, d, n in prep:
        obs += (n - 3) * math.atanh(max(min(float(rxc @ ryc) / d, 1 - 1e-9), -1 + 1e-9))
    obs /= w
    pz = np.zeros(perm_n)
    for rxc, ryc, d, n in prep:
        P = np.argsort(rng.random((perm_n, n)), axis=1)
        r = (rxc[P] @ ryc) / d
        pz += (n - 3) * np.arctanh(np.clip(r, -1 + 1e-9, 1 - 1e-9))
    pz /= w
    p = (1.0 + float(np.sum(np.abs(pz) >= abs(obs) - 1e-12))) / (perm_n + 1.0)
    return math.tanh(obs), p


def scan_field(cells: dict, era: str, syms, get, tag: str, perm_n: int = PERM_N) -> dict:
    """One field in one era: per-pair Spearman rho with n365, the Fisher-z combined rho, and the permutation p."""
    prep, per = [], {}
    for sym in sorted(syms):
        us = cells.get((sym, era))
        if not us:
            continue
        xs, ys = [], []
        for u in us:
            v = get(u)
            if v is not None:
                xs.append(float(v))
                ys.append(float(u["n365"]))
        per[sym] = (spearman_or_none(xs, ys), len(xs))
        pr = _prep_pair(xs, ys)
        if pr:
            prep.append(pr)
    rho, used = fisher_pool(list(per.values()))
    _r, p = perm_p(prep, T.seeded(PERM_SEED, "p3|%s|%s" % (era, tag)), perm_n)
    return {"rho": rho, "p": p, "used": used, "per_pair": per}


def tercile_contrast(cells: dict, era: str, syms, get, means: dict) -> dict:
    """Relative rate of n365 in the top and bottom tercile of a field (within each pair) and their ratio: the SHAPE of a surviving field."""
    ids = {}
    for sym in syms:
        us = cells.get((sym, era))
        if us and all(get(u) is not None for u in us):
            ids[sym] = np.array(bin_ids([(get(u), u["name"]) for u in us], TERCS))
    if not ids:
        return {"top": None, "bottom": None, "ratio": None}
    top = group_rate_stats(cells, era, dict((s, ids[s] == TERCS - 1) for s in ids), means)["rr_n365"]
    bot = group_rate_stats(cells, era, dict((s, ids[s] == 0) for s in ids), means)["rr_n365"]
    return {"top": top, "bottom": bot, "ratio": ratio_of(top, bot)}


def p3_scan(cells: dict, syms, defs: list, means: dict, perm_n: int = PERM_N) -> dict:
    """Both eras, every field; then per direction (train, other) the Holm survivors: Holm at 0.05 over the family in the TRAIN era, the same sign of rho and raw p < 0.05 in the OTHER era.  Three family readings:
    all (side fields + aggregates), side (12), agg (6).  Union and per-direction lists; lot-factor survivors named."""
    scan = dict((era, dict((d["label"], scan_field(cells, era, syms, d["get"], d["label"], perm_n)) for d in defs)) for era in ERAS)
    fams = {"all": [d["label"] for d in defs], "side": [d["label"] for d in defs if d["kind"] == "side"], "agg": [d["label"] for d in defs if d["kind"] != "side"]}
    dirs = {}
    for d in DIRS:
        tr, te = d.split(">")
        dirs[d] = {}
        for fam, labs in fams.items():
            ps = [(scan[tr][l]["p"] if scan[tr][l]["p"] is not None else 1.0) for l in labs]
            rej = holm(ps)
            surv = []
            for l, r in zip(labs, rej):
                a, b = scan[tr][l], scan[te][l]
                if r and a["rho"] is not None and b["rho"] is not None and a["rho"] * b["rho"] > 0 and b["p"] is not None and b["p"] < RAW_ALPHA:
                    surv.append(l)
            dirs[d][fam] = {"holm": [l for l, r in zip(labs, rej) if r], "surv": surv}
    union = sorted(set(l for d in DIRS for l in dirs[d]["all"]["surv"]))
    shapes = {}
    for l in union:
        g = next(x["get"] for x in defs if x["label"] == l)
        shapes[l] = dict((era, tercile_contrast(cells, era, syms, g, means)) for era in ERAS)
    return {"scan": scan, "dirs": dirs, "union": union, "lot": [l for l in union if l.startswith(LOT_PREFIX)], "family": dict((k, len(v)) for k, v in fams.items()), "shapes": shapes,
            "labels": fams["all"], "perm_n": perm_n}


# ----------------------------------------------------------------------------------------------------------------
# P4: the rank pre-check inside R1
# ----------------------------------------------------------------------------------------------------------------
def quiet_check(a: list, b: list, name: str) -> dict:
    """rank_signal.check in mode 'warn' with its console line captured (the line is the pre-check's verdict text; the numbers are in the returned dict)."""
    with contextlib.redirect_stdout(io.StringIO()):
        return RS.check(a, b, name, mode="warn")


def p4_direction(cells: dict, syms, tr: str, te: str, passers: bool = True) -> dict:
    """The pre-check of every metric on the SAME candidates of each pair between two eras: the R1 q75 passers (threshold from the TRAIN cell), or the whole cell.  a = the metric on the selection era (tr), b = on the
    judging era (te); per pair the rank_signal record (rho, spread, drift, ratio, verdict, allowed), 'const' when either column is constant."""
    out = dict((m, {}) for m, _l in P4_METRICS)
    for sym in sorted(syms):
        tu, eu = cells.get((sym, tr)), cells.get((sym, te))
        if not tu or not eu:
            continue
        thr = T.rule_thresholds(tu, RULE)
        e_by = dict((u["name"], u) for u in eu)
        pairs = [(u, e_by[u["name"]]) for u in tu if u["name"] in e_by and (not passers or T.rule_passes(u, RULE, thr))]
        for m, _l in P4_METRICS:
            ab = [(ua[m], ub[m]) for ua, ub in pairs if ua.get(m) is not None and ub.get(m) is not None]
            a, b = [x for x, _y in ab], [y for _x, y in ab]
            r = dict(quiet_check(a, b, "%s %s %s>%s" % (sym, m, tr, te)))
            r["const"] = len(set(a)) <= 1 or len(set(b)) <= 1
            out[m][sym] = r
    return out


def p4_summary(res: dict) -> dict:
    """Per metric: pairs with rho at most 0.4 (the count the prediction reads), pairs with a rho at all, pairs the pre-check does not allow ranking on (rho <= 0.4 or drift/spread >= 1), constant-column pairs."""
    out = {}
    for m, per in res.items():
        decided = [r for r in per.values() if "rho" in r]
        out[m] = {"n_le": sum(1 for r in decided if r["rho"] <= RHO_RANK), "n_dec": len(decided), "n_notrank": sum(1 for r in decided if not r["allowed"]),
                  "n_const": sum(1 for r in decided if r["const"]), "n_le_nonconst": sum(1 for r in decided if r["rho"] <= RHO_RANK and not r["const"]), "pairs": len(per)}
    return out


# ----------------------------------------------------------------------------------------------------------------
# P5: objective anatomy
# ----------------------------------------------------------------------------------------------------------------
def p5_anatomy(cells: dict, syms) -> dict:
    """Cross-era agreement of the five definitions on the candidates that have a valid document in BOTH eras, pooled by Fisher z (phi of the flag; Spearman rho of the four continuous ones) and as a lift of
    'better half on the other era' (value at or below the era's median on both; the flag's lift is t612.flag_pooled)."""
    both = [s for s in sorted(syms) if cells.get((s, "early")) and cells.get((s, "mid"))]
    out = {"pairs": both}
    flags = [T.flag_agreement(cells[(s, "early")], cells[(s, "mid")]) for s in both]
    out["flag"] = {"rho": fisher_pool([(f["phi"], f["n"]) for f in flags])[0], "lift": T.flag_pooled(flags), "per_pair": dict((s, (f["phi"], f["n"])) for s, f in zip(both, flags))}
    for key, _label in P5_DEFS[1:]:
        per, counts = {}, []
        for s in both:
            e = dict((u["name"], u) for u in cells[(s, "early")])
            m = dict((u["name"], u) for u in cells[(s, "mid")])
            names = sorted(n for n in set(e) & set(m) if e[n].get(key) is not None and m[n].get(key) is not None)
            a, b = [e[n][key] for n in names], [m[n][key] for n in names]
            per[s] = (spearman_or_none(a, b), len(names))
            if names:
                ma, mb = _med(a), _med(b)
                ga, gb = [x <= ma for x in a], [y <= mb for y in b]
                counts.append({"n": len(names), "n11": sum(1 for x, y in zip(ga, gb) if x and y), "n10": sum(1 for x, y in zip(ga, gb) if x and not y), "n01": sum(1 for x, y in zip(ga, gb) if not x and y)})
        out[key] = {"rho": fisher_pool(list(per.values()))[0], "lift": T.flag_pooled(counts), "per_pair": per}
    return out


# ----------------------------------------------------------------------------------------------------------------
# P6: paired versus cross-section
# ----------------------------------------------------------------------------------------------------------------
def p6_paired(rows: list, syms=None, arm: str = "w13", basis: str = "parent") -> dict:
    """The twins of `arm` against their parents (basis 'parent' = the f_ document, 'p15' = the ceiling-15 re-run where it exists, else the parent: t594_lever_paired.compare's own base).  Per cell (leg x window) the
    sums of n365; pooled = sum of the twins' counts over the sum of the parents' counts; slope = ln(pooled ratio) / log2(1.3), and the realised dose (mean log2 of the step ratio of the twins) beside it.  Twins
    without a parent document are LISTED and left out."""
    cells, orphans, doses = {}, [], []
    for r in rows:
        if r["arm"] != arm or (syms is not None and r["sym"] not in syms):
            continue
        par = r["parent"]
        if basis == "p15" and r.get("p15") is not None:
            par = r["p15"]
        if par is None:
            orphans.append((r["sym"], r["era"], r["name"]))
            continue
        c = cells.setdefault((r["sym"], r["era"]), {"tw": 0, "par": 0, "n": 0})
        c["tw"] += r["twin"]["n365"]
        c["par"] += par["n365"]
        c["n"] += 1
        if r["twin"]["S"] and r["parent"] is not None and r["parent"]["S"]:
            doses.append(math.log2(r["twin"]["S"] / r["parent"]["S"]))
    tw, pa = sum(c["tw"] for c in cells.values()), sum(c["par"] for c in cells.values())
    ratio = (tw / float(pa)) if pa > 0 else None
    ln_r = math.log(ratio) if (ratio is not None and ratio > 0) else None
    real = (sum(doses) / len(doses)) if doses else None
    return {"cells": cells, "orphans": orphans, "tw": tw, "par": pa, "ratio": ratio, "slope": (ln_r / math.log2(STEP_DOSE)) if ln_r is not None else None,
            "dose": real, "slope_real": (ln_r / real) if (ln_r is not None and real) else None, "n": sum(c["n"] for c in cells.values())}


def poisson_beta(Y: np.ndarray, x: np.ndarray, groups: list, iters: int = 60) -> np.ndarray:
    """The common log-link slope of a Poisson regression with an intercept per stratum, from the CONDITIONAL likelihood (given the stratum totals the counts are multinomial with p_i proportional to exp(beta x_i)):
    Newton's method on every row of Y (B, n) at once.  nan where the slope is not identified (no information) or diverges (all the counts at one end of x)."""
    B = Y.shape[0]
    beta = np.zeros(B)
    info = np.zeros(B)
    for _ in range(iters):
        U, info = np.zeros(B), np.zeros(B)
        for g in groups:
            xg, Yg = x[g], Y[:, g]
            N = Yg.sum(axis=1)
            e = np.exp(beta[:, None] * xg[None, :] - np.max(beta[:, None] * xg[None, :], axis=1, keepdims=True))
            p = e / e.sum(axis=1, keepdims=True)
            m1 = p @ xg
            m2 = p @ (xg ** 2)
            U += Yg @ xg - N * m1
            info += N * (m2 - m1 ** 2)
        step = np.where(info > 1e-12, U / np.where(info > 1e-12, info, 1.0), 0.0)
        step = np.clip(step, -3.0, 3.0)
        beta = beta + step
        if np.max(np.abs(step)) < 1e-11:
            break
    return np.where((info > 1e-9) & (np.abs(beta) < 15.0), beta, np.nan)


def p15_identity(rows: list) -> tuple:
    """(rows with both a parent and a p15 re-run, of which n365 differs): the p15 re-runs are the same candidate at ceiling 15, which is the champion's own ceiling, so they may be the parent's twin run."""
    both = [r for r in rows if r.get("parent") is not None and r.get("p15") is not None]
    return len(both), sum(1 for r in both if r["parent"]["n365"] != r["p15"]["n365"])


def p6_cross(cells: dict, syms, boot: dict = None, mode: str = "cell") -> dict:
    """Poisson regression of n365 on log2(S), a common slope and an intercept per pair x era stratum, over the candidates of the cells; the block-bootstrap summary from the replicate count matrices."""
    keys, xs, ys, groups, off = [], [], [], [], 0
    for sym in sorted(syms):
        for era in ERAS:
            us = cells.get((sym, era))
            if not us:
                continue
            keys.append((sym, era))
            xs += [math.log2(u["S"]) for u in us]
            ys += [float(u["n365"]) for u in us]
            groups.append(np.arange(off, off + len(us)))
            off += len(us)
    if not keys:
        return {"beta": None, "boot": None, "strata": 0}
    x = np.array(xs)
    beta = float(poisson_beta(np.array([ys]), x, groups)[0])
    beta = beta if beta == beta else None
    bs = None
    if boot:
        Yb = np.hstack([boot[k][mode] for k in keys])
        bs = boot_summary(poisson_beta(Yb, x, groups), beta)
    return {"beta": beta, "boot": bs, "strata": len(keys), "n": len(xs)}


def p6_compare(paired: dict, cross: dict) -> dict:
    """The ratio of the paired slope to the cross-section slope (both per doubling of the step, on the log scale of n365); None when either is missing or the cross-section slope is 0."""
    a, b = paired.get("slope"), cross.get("beta")
    return {"ratio": (a / b) if (a is not None and b not in (None, 0.0)) else None}


# ----------------------------------------------------------------------------------------------------------------
# P7: where the excess sits
# ----------------------------------------------------------------------------------------------------------------
def r1_masks(cells: dict, syms, tr: str, te: str) -> dict:
    """{sym: pass flags over the OUTCOME era's cell}: R1 q75 with the threshold from the TRAIN era's cell (inclusive)."""
    out = {}
    for sym in syms:
        tu, eu = cells.get((sym, tr)), cells.get((sym, te))
        if tu and eu:
            thr = T.rule_thresholds(tu, RULE)
            out[sym] = [T.rule_passes(u, RULE, thr) for u in eu]
    return out


def lift_with_flags(cells: dict, masks: dict, syms, era: str, flag) -> tuple:
    """(pooled lift, parts): sum of the passers' flagged counts over the sum of passers x the cell's flagged share, by pair (t612.pooled_ratio's form with a replaceable flag).  None when nothing is expected."""
    num = den = 0.0
    parts = {}
    for sym in syms:
        us, mk = cells.get((sym, era)), masks.get(sym)
        if not us or mk is None:
            continue
        n = len(us)
        K = sum(1 for u in us if flag(u))
        k = sum(1 for m in mk if m)
        kh = sum(1 for u, m in zip(us, mk) if m and flag(u))
        parts[sym] = {"n": n, "K": K, "k": k, "kh": kh, "base": K / float(n), "expected": k * K / float(n), "excess": kh - k * K / float(n)}
        num += kh
        den += k * K / float(n)
    return (num / den if den > 0 else None), parts


def hang_free_without(removed) -> object:
    """A hang-free flag that ignores the 365-day baskets opened in the removed half-years (baskets without an open time always count)."""
    rm = set(removed)

    def f(u):
        return sum(v[0] for lab, v in u["blocks"].items() if lab not in rm) + (u.get("nolabel") or [0, 0.0])[0] == 0
    return f


def hosting(cells: dict, syms, era: str, masks: dict = None) -> dict:
    """{half-year: 365-day baskets opened in it}, over all candidates of the cells (or only the passers of `masks`)."""
    out = {}
    for sym in syms:
        us = cells.get((sym, era))
        if not us:
            continue
        mk = (masks or {}).get(sym)
        for i, u in enumerate(us):
            if masks is not None and not (mk is not None and mk[i]):
                continue
            for lab, v in u["blocks"].items():
                if v[0] > 0:
                    out[lab] = out.get(lab, 0) + v[0]
    return out


def top_labels(counts: dict, m: int) -> list:
    """The m labels with the most baskets, ties by label."""
    return [k for k, _v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:m]]


def global_top(cells: dict, syms, m: int) -> dict:
    """The m largest (era, half-year) blocks across BOTH eras by hosted baskets: {era: [labels]}."""
    allc = {}
    for era in ERAS:
        for lab, c in hosting(cells, syms, era).items():
            allc[(era, lab)] = c
    top = [k for k, _v in sorted(allc.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1]))[:m]]
    return dict((era, [lab for e, lab in top if e == era]) for era in ERAS)


def hang_free_without_ep(removed) -> object:
    """A hang-free flag that ignores the 365-day baskets opened in the removed EPISODE blocks, removed = {(pair, half-year)}: the block unit of t612 (pair x window x half-year)."""
    rm = set(removed)

    def f(u):
        return sum(v[0] for lab, v in u["blocks"].items() if (u["sym"], lab) not in rm) + (u.get("nolabel") or [0, 0.0])[0] == 0
    return f


def hosting_ep(cells: dict, syms, era: str, masks: dict = None) -> dict:
    """{(pair, half-year): 365-day baskets opened in it} over the candidates of the cells (or only the passers of `masks`): the EPISODE blocks."""
    out = {}
    for sym in syms:
        us = cells.get((sym, era))
        if not us:
            continue
        mk = (masks or {}).get(sym)
        for i, u in enumerate(us):
            if masks is not None and not (mk is not None and mk[i]):
                continue
            for lab, v in u["blocks"].items():
                if v[0] > 0:
                    out[(sym, lab)] = out.get((sym, lab), 0) + v[0]
    return out


def episode_excess(cells: dict, masks: dict, syms, era: str) -> dict:
    """{(pair, half-year): expected - observed hanging passers} under FIRST-BASKET dating: a hanging candidate adds the passer share of its cell and a hanging passer takes 1 away; the table adds up to the
    excess of hang-free passers (kh - expected).  'Largest' episode block = the one that carries the most of the excess (the ranking of the independent reader's recount)."""
    out = {}
    for sym in syms:
        us, mk = cells.get((sym, era)), masks.get(sym)
        if not us or mk is None:
            continue
        share = sum(1 for m in mk if m) / float(len(us))
        for u, m in zip(us, mk):
            if u["n365"] > 0:
                key = (sym, u.get("first_block") or "(none)")
                out[key] = out.get(key, 0.0) + share - (1.0 if m else 0.0)
    return out


def top_excess(table: dict, m: int) -> list:
    """The m episode blocks (pair, half-year) with the largest excess, ties by key; the unlabelled bucket cannot be removed and is skipped."""
    return [k for k, _v in sorted(((k, v) for k, v in table.items() if k[1] != "(none)"), key=lambda kv: (-kv[1], kv[0]))[:m]]


def global_top_of(table: dict, m: int) -> dict:
    """The m largest episode blocks across both eras from a table {(era, pair, half-year): excess}: {era: [(pair, half-year)]}."""
    top = [k for k, _v in sorted(((k, v) for k, v in table.items() if k[2] != "(none)"), key=lambda kv: (-kv[1], kv[0]))[:m]]
    return dict((era, [(sym, lab) for e, sym, lab in top if e == era]) for era in ERAS)


def dating(cells: dict, masks: dict, syms, era: str) -> dict:
    """The excess of hang-free passers over the cell rate under BOTH datings.  FIRST-BASKET: each hanging candidate sits in the half-year of its first 365-day basket; per half-year [expected hanging passers at the
    cell's passer share, observed hanging passers].  ALL-BASKETS: every 365-day basket sits in its own open half-year; [expected passers' baskets, observed passers' baskets].  Unlabelled baskets form '(none)'."""
    first, allb = {}, {}
    for sym in syms:
        us, mk = cells.get((sym, era)), masks.get(sym)
        if not us or mk is None:
            continue
        share = sum(1 for m in mk if m) / float(len(us))
        for u, m in zip(us, mk):
            if u["n365"] > 0:
                f = first.setdefault(u.get("first_block") or "(none)", [0.0, 0])
                f[0] += share
                f[1] += 1 if m else 0
            for lab, v in u["blocks"].items():
                if v[0] > 0:
                    a = allb.setdefault(lab, [0.0, 0])
                    a[0] += v[0] * share
                    a[1] += v[0] if m else 0
            nl = (u.get("nolabel") or [0, 0.0])[0]
            if nl:
                a = allb.setdefault("(none)", [0.0, 0])
                a[0] += nl * share
                a[1] += nl if m else 0
    ex_first = dict((k, v[0] - v[1]) for k, v in first.items())
    de_all = dict((k, v[0] - v[1]) for k, v in allb.items())
    tf, ta = sum(ex_first.values()), sum(de_all.values())
    start = T.window_labels(era)[0]
    return {"first": first, "all": allb, "excess_first": ex_first, "deficit_all": de_all, "total_first": tf, "total_all": ta, "start": start,
            "start_share_first": (ex_first.get(start, 0.0) / tf) if tf else None, "start_share_all": (de_all.get(start, 0.0) / ta) if ta else None,
            "ratio_all": (sum(v[1] for v in allb.values()) / sum(v[0] for v in allb.values())) if allb and sum(v[0] for v in allb.values()) > 0 else None,
            "fewer": sum(1 for v in allb.values() if v[1] < v[0] - 1e-12), "blocks": len([1 for k in allb if k != "(none)"])}


def p7_direction(cells: dict, syms, tr: str, te: str, ep_table: dict = None) -> dict:
    """R1_75 trained on `tr`, outcome read on `te` (the same candidates): the pooled lift, the per-pair excess and its share, leave-one-pair-out, without the pair that contributes most, without the pairs whose
    base rate is under 3 percent, without the largest blocks and the datings.  PRIMARY blocks = EPISODE blocks (pair x half-year, the unit of t612 and of the independent reader) ranked by their share of the
    excess (first-basket dating): the two largest within the era, the two largest across both eras (ep_table = {(era, pair, half-year): excess} of both directions; without it the era's own), the five
    largest within the era.  ALTERNATIVES: episode blocks ranked by the baskets they host, and CALENDAR half-years (all pairs together) ranked by the baskets they host."""
    masks = r1_masks(cells, syms, tr, te)
    sy = sorted(masks)
    full, parts = lift_with_flags(cells, masks, sy, te, T.hang_free)
    tot_ex = sum(p["excess"] for p in parts.values())
    share = dict((s, (parts[s]["excess"] / tot_ex) if tot_ex else None) for s in sy)
    top = max(sy, key=lambda s: (parts[s]["excess"], s)) if sy else None
    loo = dict((s, lift_with_flags(cells, masks, [x for x in sy if x != s], te, T.hang_free)[0]) for s in sy)
    low = [s for s in sy if parts[s]["base"] < BASE_RATE_DROP]
    own = episode_excess(cells, masks, sy, te)
    table = ep_table if ep_table is not None else dict(((te,) + k, v) for k, v in own.items())
    sets = {"within2": top_excess(own, 2), "within5": top_excess(own, 5), "global2": global_top_of(table, 2)[te]}
    wo = dict((k, lift_with_flags(cells, masks, sy, te, hang_free_without_ep(v))[0]) for k, v in sets.items())
    host = hosting(cells, sy, te)
    host_ep = hosting_ep(cells, sy, te)
    alt_sets = {"ep_hosted2": top_labels(host_ep, 2), "cal_within2": top_labels(host, 2), "cal_within5": top_labels(host, 5), "cal_global2": global_top(cells, sy, 2)[te]}
    alt_wo = dict((k, lift_with_flags(cells, masks, sy, te, hang_free_without_ep(v) if k == "ep_hosted2" else hang_free_without(v))[0]) for k, v in alt_sets.items())
    return {"train": tr, "test": te, "masks": masks, "full": full, "parts": parts, "excess": tot_ex, "share": share, "top_pair": top, "loo": loo,
            "no_top": loo.get(top) if top else None, "low_base": low, "no_low": lift_with_flags(cells, masks, [s for s in sy if s not in low], te, T.hang_free)[0] if low else full,
            "sets": sets, "no_blocks": wo, "alt_sets": alt_sets, "alt_no_blocks": alt_wo, "ep_excess": own, "hosting": host, "hosting_ep": host_ep, "dating": dating(cells, masks, sy, te),
            "ref": T612_LIFT.get("%s>%s" % (tr, te))}


def segment_reading(d: dict) -> str:
    """One sentence, from the numbers: which segment carries the excess.  A segment carries it when its share is at least one half."""
    top = d["top_pair"]
    pair_share = d["share"].get(top) if top else None
    dt_ = d["dating"]
    bits = []
    if pair_share is not None and pair_share >= 0.5:
        bits.append("the single pair %s carries %.0f%% of the excess" % (top, 100 * pair_share))
    elif top:
        bits.append("no single pair carries half of the excess (the largest, %s, carries %s)" % (top, _f(None if pair_share is None else 100 * pair_share, "%.0f%%")))
    sf, sa = dt_["start_share_first"], dt_["start_share_all"]
    if sf is not None and sf >= 0.5:
        bits.append("the tape-start half-year %s carries %.0f%% of it under FIRST-BASKET dating" % (dt_["start"], 100 * sf))
    else:
        bits.append("the tape-start half-year %s carries %s under first-basket dating" % (dt_["start"], _f(None if sf is None else 100 * sf, "%.0f%%")))
    if sa is not None and sa >= 0.5:
        bits.append("and %.0f%% under ALL-BASKETS dating" % (100 * sa))
    else:
        bits.append("and %s under all-baskets dating" % _f(None if sa is None else 100 * sa, "%.0f%%"))
    return "; ".join(bits)


# ----------------------------------------------------------------------------------------------------------------
# the analysis of the whole corpus
# ----------------------------------------------------------------------------------------------------------------
def build_boot(cells: dict, n_boot: int = BOOT_N, seed: int = BOOT_SEED) -> dict:
    """Block-bootstrap count matrices (episode blocks = half-years of the window, as t612): boot[(sym, era)] = {'cell': N365 (n_boot, n) with the cell's own draw of half-years, 'joint': with ONE calendar draw
    shared by all the pairs of the era}.  Only the 365-day basket counts are kept."""
    boot = {}
    for era in ERAS:
        ec = dict((s, us) for (s, e), us in cells.items() if e == era)
        if not ec:
            continue
        labels = T.era_universe(era, [u for us in ec.values() for u in us])
        m = len(labels)
        joint = T.draw_mult(m, n_boot, T.seeded(seed, "joint:" + era))
        for s, us in sorted(ec.items()):
            own = T.draw_mult(m, n_boot, T.seeded(seed, "cell:%s:%s" % (s, era)))
            boot[(s, era)] = {"cell": T.rep_values(us, labels, own)["N365"], "joint": T.rep_values(us, labels, joint)["N365"]}
    return boot


def analyse(corpus: dict, twins: dict, n_boot: int = BOOT_N, perm_n: int = PERM_N, fields: tuple = None, log=print) -> dict:
    """Everything the report prints.  R['both'] = the pairs with both eras (the pooled figures), R['eo'] = the early-only pairs (reference rows)."""
    cells = corpus["cells"]
    syms = sorted(set(s for s, _e in cells))
    both = [s for s in syms if (s, "early") in cells and (s, "mid") in cells]
    eo = [s for s in syms if (s, "early") in cells and (s, "mid") not in cells]
    means = make_means(cells)
    t0 = time.time()
    boot = build_boot(cells, n_boot)
    log("[T-613] bootstrap matrices %.0f s" % (time.time() - t0))
    R = {"cells": cells, "both": both, "eo": eo, "means": means, "n_boot": n_boot, "perm_n": perm_n, "scorable": len(both) == len(PAIRS_BOTH)}
    R["p1"] = dict((era, p1_era(cells, era, both, means)) for era in ERAS)
    R["p1_eo"] = p1_era(cells, "early", eo, means) if eo else None
    R["p2"] = dict((era, p2_era(cells, era, both, means, boot, "cell")) for era in ERAS)
    R["p2j"] = dict((era, p2_era(cells, era, both, means, boot, "joint")) for era in ERAS)
    fl = fields if fields is not None else fresh_fields()
    defs = field_defs(corpus["units"], fl)
    t0 = time.time()
    R["p3"] = p3_scan(cells, both, defs, means, perm_n)
    log("[T-613] field scan %.0f s" % (time.time() - t0))
    R["p4"] = {"iso": {}, "cell": {}, "iso_sum": {}, "cell_sum": {}}
    for d in DIRS:
        tr, te = d.split(">")
        R["p4"]["iso"][d] = p4_direction(cells, both, tr, te, True)
        R["p4"]["cell"][d] = p4_direction(cells, both, tr, te, False)
        R["p4"]["iso_sum"][d] = p4_summary(R["p4"]["iso"][d])
        R["p4"]["cell_sum"][d] = p4_summary(R["p4"]["cell"][d])
    R["p5"] = p5_anatomy(cells, both)
    rows = twins["pairs"] if twins else []
    pa = p6_paired(rows, both)
    cr = p6_cross(cells, both, boot, "cell")
    crj = p6_cross(cells, both, boot, "joint")
    R["p6"] = {"paired": pa, "paired_all": p6_paired(rows, None), "paired_p15": p6_paired(rows, both, basis="p15"), "cross": cr, "cross_joint": crj, "cross_all": p6_cross(cells, syms),
               "ratio": p6_compare(pa, cr)["ratio"], "ratio_real": (p6_compare({"slope": pa["slope_real"]}, cr)["ratio"]), "ratio_p15": p6_compare(p6_paired(rows, both, basis="p15"), cr)["ratio"],
               "ratio_all": p6_compare(p6_paired(rows, None), p6_cross(cells, syms))["ratio"], "missing": (twins or {}).get("missing", []), "n_rows": len(rows),
               "p15_same": p15_identity(rows)}
    ep_table = {}
    for d in DIRS:
        tr, te = d.split(">")
        for k, v in episode_excess(cells, r1_masks(cells, both, tr, te), both, te).items():
            ep_table[(te,) + k] = v
    R["p7"] = dict((d, p7_direction(cells, both, d.split(">")[0], d.split(">")[1], ep_table)) for d in DIRS)
    return R


# ----------------------------------------------------------------------------------------------------------------
# tasks.yaml: the written decision rules, read from the field
# ----------------------------------------------------------------------------------------------------------------
def read_task_field(text: str, task_id: str, field: str):
    """The folded-scalar value of `field` of task `task_id` in the text of docs/tasks.yaml (lines of a '>' block joined by single spaces); None when the task or the field is missing.  A line-based reader: the
    registry is large and a full YAML parse is not needed for one field."""
    lines = text.split("\n")
    start = None
    for i, ln in enumerate(lines):
        if ln.strip() == "- id: %s" % task_id:
            start = i
            break
    if start is None:
        return None
    i = start + 1
    while i < len(lines) and not lines[i].startswith("  - id:"):
        if lines[i].startswith("    %s:" % field):
            tail = lines[i].split(":", 1)[1].strip()
            out = [] if tail in (">", "|", ">-", "|-") else [tail]
            j = i + 1
            while j < len(lines) and (lines[j].startswith("      ") or not lines[j].strip()):
                if lines[j].strip():
                    out.append(lines[j].strip())
                j += 1
            return " ".join(out)
        i += 1
    return None


def written_decision(path: str = TASKS_YAML, task_id: str = TASK_ID, field: str = PRED_FIELD):
    """(probabilities, decision rules): the two closing sentences of the prediction field, verbatim from the registry; (None, None) when it cannot be read."""
    try:
        with io.open(path, encoding="utf-8") as f:
            txt = read_task_field(f.read(), task_id, field)
    except OSError:
        return None, None
    if not txt:
        return None, None
    i, j = txt.find("Probabilities written now:"), txt.find("DECISION RULES written now:")
    if j < 0:
        return None, None
    return (txt[i:j].strip() if 0 <= i < j else None), txt[j:].strip()


# ----------------------------------------------------------------------------------------------------------------
# the scorer of predict_1018probe
# ----------------------------------------------------------------------------------------------------------------
def tri_all(vals: list):
    """Three-valued AND: False if any value is False, None if any is None (not scorable), else True."""
    if any(v is False for v in vals):
        return False
    if any(v is None for v in vals):
        return None
    return True


def _item(i: str, text: str, hit, value: str, alts: list) -> dict:
    return {"id": i, "text": text, "hit": hit, "value": value, "alts": alts}


def _word(h) -> str:
    return "NOT SCORABLE" if h is None else ("HIT" if h else "MISS")


def score_predictions(R: dict) -> list:
    """The seven items of predict_1018probe, each HIT / MISS with the numbers behind it and the alternative readings beside the primary one."""
    items = []
    # P1: in BOTH eras the S-quintile relative rate of n365 has at most 1 violation among the 4 steps AND Q5/Q1 <= 0.6
    oks, vals, raw_oks = [], [], []
    for era in ERAS:
        s = ((R.get("p1") or {}).get(era) or {}).get("S")
        if not s or s["viol"] is None or s["q5q1"] is None:
            oks.append(None)
            raw_oks.append(None)
            vals.append("%s n/a" % era)
            continue
        oks.append(s["viol"] <= P1_VIOL and s["q5q1"] <= P1_RATIO)
        raw_oks.append(None if (s["viol_raw"] is None or s["q5q1_raw"] is None) else (s["viol_raw"] <= P1_VIOL and s["q5q1_raw"] <= P1_RATIO))
        vals.append("%s: %d violations, Q5/Q1 %s" % (era, s["viol"], _f(s["q5q1"], "%.3f")))
    items.append(_item("P1", "S-quintile relative rate of n365: at most %d violation(s) in both eras and Q5/Q1 <= %.1f in both" % (P1_VIOL, P1_RATIO), tri_all(oks), "; ".join(vals),
                       ["raw baskets per candidate instead of the pair-normalised rate: %s" % _word(tri_all(raw_oks))]))
    # P2: the S effect < 1 in 3 of 3 T terciles in both eras AND the T effect > 1 in at least 2 of 3 S terciles in both eras
    oks, vals, mh_oks = [], [], []
    for era in ERAS:
        p = (R.get("p2") or {}).get(era)
        if not p:
            oks.append(None)
            mh_oks.append(None)
            vals.append("%s n/a" % era)
            continue
        oks.append(p["s_n"] >= P2_S_N and p["s_lt1"] >= P2_S_N and p["t_gt1"] >= P2_T_N)
        ms, mt = p["mh"][("S", True)]["point"], p["mh"][("T", True)]["point"]
        mh_oks.append(None if (ms is None or mt is None) else (ms < 1.0 and mt > 1.0))
        vals.append("%s: S effect < 1 in %d of %d T terciles, T effect > 1 in %d of %d S terciles" % (era, p["s_lt1"], p["s_n"], p["t_gt1"], p["t_n"]))
    items.append(_item("P2", "the S effect < 1 in 3 of 3 T terciles and the T effect > 1 in at least 2 of 3 S terciles, in both eras", tri_all(oks), "; ".join(vals),
                       ["one-number reading: the adjusted Mantel-Haenszel S ratio < 1 and T ratio > 1 in both eras: %s" % _word(tri_all(mh_oks))]))
    # P3: after Holm at most 2 fields survive (either direction) and none is a lot-factor field
    p3 = R.get("p3")
    if p3:
        n_u = len(p3["union"])
        hit = n_u <= P3_MAX and not p3["lot"]
        per = dict((d, len(p3["dirs"][d]["all"]["surv"])) for d in DIRS)
        alts = ["largest survivor list of one direction (not the union): %d -> %s" % (max(per.values()), _word(max(per.values()) <= P3_MAX and not p3["lot"]))]
        for fam in ("side", "agg"):
            u = sorted(set(l for d in DIRS for l in p3["dirs"][d][fam]["surv"]))
            alts.append("Holm over the %s family only (%d fields): %d survivors -> %s" % (fam, p3["family"][fam], len(u), _word(len(u) <= P3_MAX and not any(l.startswith(LOT_PREFIX) for l in u))))
        items.append(_item("P3", "after Holm at most %d draw fields survive in either direction and none is a lot-factor field" % P3_MAX, hit,
                           "%d survivors in the union of the two directions (%s); lot-factor survivors: %s; family size %d" % (n_u, ", ".join(p3["union"]) or "none", ", ".join(p3["lot"]) or "none", p3["family"]["all"]), alts))
    else:
        items.append(_item("P3", "after Holm at most 2 draw fields survive", None, "no scan", []))
    # P4: for the yearly ratio AND n365 the rank correlation <= 0.4 on at least 5 of 7 pairs in BOTH directions
    p4 = R.get("p4")
    if p4 and p4["iso_sum"]:
        oks, vals, alt_oks = [], [], []
        for m in ("yearly", "n365"):
            for d in DIRS:
                s = p4["iso_sum"][d][m]
                oks.append(s["n_le"] >= P4_PAIRS)
                alt_oks.append(s["n_notrank"] >= P4_PAIRS)
                vals.append("%s %s: rho <= %.1f on %d of %d pairs" % (m, d, RHO_RANK, s["n_le"], s["pairs"]))
        items.append(_item("P4", "inside the R1 passers the rank correlation between eras is at most %.1f on at least %d of 7 pairs for the yearly ratio and for n365, in both directions" % (RHO_RANK, P4_PAIRS),
                           tri_all(oks), "; ".join(vals), ["pairs on which rank_signal does not allow ranking (rho <= 0.4 OR drift/spread >= 1): %s" % _word(tri_all(alt_oks))]))
    else:
        items.append(_item("P4", "rank correlation at most 0.4 on at least 5 of 7 pairs", None, "no pre-check", []))
    # P5: the flag has the lowest cross-era agreement of the five AND the two highest are {stuck days, p95 lifetime} AND no continuous rho above 0.4
    p5 = R.get("p5")
    if p5 and p5.get("flag") and p5["flag"]["rho"] is not None and all(p5[k]["rho"] is not None for k, _l in P5_DEFS[1:]):
        rho = dict((k, p5[k]["rho"]) for k, _l in P5_DEFS)
        low = sorted(rho, key=lambda k: (rho[k], k))
        flag_low = low[0] == "flag" and rho["flag"] < rho[low[1]]
        top2 = set(sorted(rho, key=lambda k: (-rho[k], k))[:2])
        top_ok = top2 == {"stuck", "life_p95"}
        cont_ok = all(rho[k] <= P5_RHO for k, _l in P5_DEFS[1:])
        hit = flag_low and top_ok and cont_ok
        lift = dict((k, p5[k]["lift"]) for k, _l in P5_DEFS)
        if all(v is not None for v in lift.values()):
            ll = sorted(lift, key=lambda k: (lift[k], k))
            alt = "ordering by the pooled lift instead of rho: flag lowest %s, two highest %s -> %s" % ("yes" if (ll[0] == "flag" and lift["flag"] < lift[ll[1]]) else "no",
                                                                                                    "/".join(sorted(sorted(lift, key=lambda k: (-lift[k], k))[:2])),
                                                                                                    _word(ll[0] == "flag" and lift["flag"] < lift[ll[1]] and set(sorted(lift, key=lambda k: (-lift[k], k))[:2]) == {"stuck", "life_p95"} and cont_ok))
        else:
            alt = "lifts not all defined"
        items.append(_item("P5", "the flag has the lowest cross-era agreement of the five, the two highest are stuck days and p95 lifetime, no continuous rho above %.1f" % P5_RHO, hit,
                           "pooled rho: " + ", ".join("%s %s" % (k, _f(rho[k], "%+.3f")) for k, _l in P5_DEFS) + "; flag lowest %s, two highest {%s}, continuous all <= %.1f: %s" % (
                               "yes" if flag_low else "no", ", ".join(sorted(top2)), P5_RHO, "yes" if cont_ok else "no"), [alt]))
    else:
        items.append(_item("P5", "flag lowest of five", None, "agreement not defined", []))
    # P6: the ratio of the paired slope to the cross-section slope lies between 0.5 and 2.0
    p6 = R.get("p6")
    if p6:
        r = p6.get("ratio")
        pa, cr = p6["paired"], p6["cross"]
        alts = []
        for tag, key in (("realised dose of the twins instead of log2(1.3)", "ratio_real"), ("p15 twins as the parents' basis (t594_lever_paired.compare's own base)", "ratio_p15"), ("all ten legs", "ratio_all")):
            v = p6.get(key)
            alts.append("%s: ratio %s -> %s" % (tag, _f(v, "%.3f"), _word(None if v is None else P6_LO <= v <= P6_HI)))
        items.append(_item("P6", "the ratio of the paired slope to the cross-section slope is between %.1f and %.1f" % (P6_LO, P6_HI), None if r is None else (P6_LO <= r <= P6_HI),
                           "paired slope %s per doubling (twin count %s over parent count %s), cross-section log-link slope %s, ratio %s" % (_f(pa["slope"], "%+.3f"), pa["tw"], pa["par"], _f(cr["beta"], "%+.3f"), _f(r, "%.3f")), alts))
    else:
        items.append(_item("P6", "paired v cross-section slope", None, "no twins", []))
    # P7: without the single most contributing pair the lift is at least 1.5 in BOTH directions AND without the two largest half-year blocks above 1.3 in both
    p7 = R.get("p7")
    if p7:
        a_ok, b_ok, g_ok, h_ok, cal_ok, vals = [], [], [], [], [], []
        for d in DIRS:
            x = p7[d]
            a_ok.append(None if x["no_top"] is None else x["no_top"] >= P7_PAIR_LIFT)
            for lst, v in ((b_ok, x["no_blocks"].get("within2")), (g_ok, x["no_blocks"].get("global2")), (h_ok, x.get("alt_no_blocks", {}).get("ep_hosted2")), (cal_ok, x.get("alt_no_blocks", {}).get("cal_within2"))):
                lst.append(None if v is None else v > P7_BLOCK_LIFT)
            vals.append("%s: lift %s, without %s %s, without the two largest episode blocks of the era %s" % (d, _f(x["full"], "%.2f"), x["top_pair"], _f(x["no_top"], "%.2f"), _f(x["no_blocks"].get("within2"), "%.2f")))
        hit = tri_all(a_ok + b_ok)
        items.append(_item("P7", "the lift without the pair that contributes most is at least %.1f in both directions and without the two largest episode blocks (pair x half-year, by their share of the excess, ranked within the era) above %.1f in both" % (P7_PAIR_LIFT, P7_BLOCK_LIFT),
                           hit, "; ".join(vals), ["episode blocks ranked across both eras (global): %s" % _word(tri_all(a_ok + g_ok)), "episode blocks ranked by the baskets they host: %s" % _word(tri_all(a_ok + h_ok)),
                                                    "CALENDAR half-years (all pairs together), ranked by the baskets they host within the era: %s" % _word(tri_all(a_ok + cal_ok))]))
    else:
        items.append(_item("P7", "lift without the top pair and blocks", None, "no direction", []))
    if not R.get("scorable", True):
        for it in items:
            it["alts"].append("corpus has fewer than the seven two-era pairs: the primary reading is computed on what exists and is NOT a score")
    return items


def rules_applied(items: list, R: dict) -> list:
    """The decision rules of predict_1018probe applied mechanically to the scores (the text of the rules is printed verbatim beside them)."""
    hit = dict((it["id"], it["hit"]) for it in items)
    out = []
    out.append("rule 1 (P4 holds = no rankable metric): P4 is %s -> %s" % (_word(hit["P4"]), "stage 3 is NOT designed; the product is the region plus a dose lever" if hit["P4"] else "stage 3 is not excluded by this rule" if hit["P4"] is False else "undecided"))
    q4q5 = []
    for era in ERAS:
        s = ((R.get("p1") or {}).get(era) or {}).get("S")
        if s and s.get("rows"):
            q4q5.append("%s Q4 %s / Q5 %s" % (era, _f(s["rows"][3]["rr_n365"], "%.3f"), _f(s["rows"][4]["rr_n365"], "%.3f")))
    out.append("rule 2 (a plateau beyond the fourth quintile moves the dose bands down): no plateau threshold is written, so no verdict here; relative rate of n365 in the S quintiles: " + "; ".join(q4q5))
    out.append("rule 3 (P2 fails = one axis): P2 is %s -> %s" % (_word(hit["P2"]), "stage 1b drops the w16t arm" if hit["P2"] is False else "w16t arm kept" if hit["P2"] else "undecided"))
    p7 = R.get("p7") or {}
    low = dict((d, p7[d]["low_base"]) for d in p7)
    out.append("rule 4 (P7 fails = a segment effect): P7 is %s -> %s; pairs with a base rate under 3 percent in the outcome era: %s" % (
        _word(hit["P7"]), "stage 1 is cut to the pairs and eras NOT dropped by that written criterion, and the operator is told the rule is a segment effect" if hit["P7"] is False else "no cut" if hit["P7"] else "undecided",
        "; ".join("%s: %s" % (d, ", ".join(low[d]) or "none") for d in DIRS if d in low)))
    return out


# ----------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------
def script_md5() -> str:
    try:
        with io.open(os.path.abspath(__file__), "rb") as f:
            return hashlib.md5(f.read()).hexdigest()[:12]
    except OSError:
        return "nocode"


def _pc(v, spec="%.0f%%"):
    return "n/a" if v is None else spec % (100.0 * v)


def _sg(v, spec="%+.0f"):
    return "n/a" if v is None else spec % v


def _bs(b, spec="%.2f") -> str:
    """A block-bootstrap summary printed with the MEDIAN resample beside the interval: the statistic is biased under block resampling, so the interval is not an interval for the point value."""
    if not b or not b.get("n"):
        return "interval n/a"
    return "[%s, %s] median resample %s, %d valid resamples (not an interval for the point value)" % (_f(b["lo"], spec), _f(b["hi"], spec), _f(b["med"], spec), b["n"])


def p1_lines(res: dict, era: str, var: str, title: str) -> list:
    s = res[var]
    L = ["  %s quintiles, era %s (Q1 = lowest %s of each pair's draw; pooled by pair)" % (title, era, var)]
    cols = (("Q", 3), ("n", 5), ("hf", 5), ("rr365", 6), ("rrStuck", 7), ("medLife", 7), ("p95Life", 7), (">30d", 6), (">90d", 6), ("dIncome", 9), ("dClosed", 9), ("dEnd", 9), ("floor", 7), ("trades", 7), ("w/l/t", 8), ("fl/dep", 7))
    L.append("    " + " ".join(n.rjust(w) for n, w in cols))
    for k, g in enumerate(s["rows"]):
        c = g["cost"]
        vals = ["Q%d" % (k + 1), "%d%s" % (g["n"], "*" if g["thin"] else ""), _pc(g["hf"]), _f(g["rr_n365"]), _f(g["rr_stuck"]), _f(g["life_med"], "%.1f"), _f(g["life_p95"], "%.1f"),
                _pc(g["share30"], "%.1f%%"), _pc(g["share90"], "%.1f%%"), _sg(c["income_diff"]), _sg(c["closed_diff"]), _sg(c["end_diff"]),
                ("x" + _f(c["floor_ratio"])) if c["floor_ratio"] is not None else "n/a", ("x" + _f(c["trades_ratio"])) if c["trades_ratio"] is not None else "n/a",
                "%d/%d/%d" % (c["won"], c["lost"], c["tied"]), _pc(c["floor_share"], "%.2f%%")]
        L.append("    " + " ".join(v.rjust(w) for v, (_n, w) in zip(vals, cols)))
    rr = [g["rr_n365"] for g in s["rows"]]
    L.append("    relative rate of n365 by quintile: %s; steps against the expected direction ('%s'): %s of 4; Q5/Q1 %s, Q1/Q5 %s; the yearly ratio (median over pairs) first falls at %s" % (
        " ".join(_f(x, "%.3f") for x in rr), s["direction"], "n/a" if s["viol"] is None else s["viol"], _f(s["q5q1"], "%.3f"), _f(s["q1q5"], "%.3f"), s["fall"] or "no step"))
    L.append("    alternative reading (raw baskets per candidate, not pair-normalised): %s; violations %s, Q5/Q1 %s" % (" ".join(_f(g["raw_n365"], "%.3f") for g in s["rows"]), "n/a" if s["viol_raw"] is None else s["viol_raw"], _f(s["q5q1_raw"], "%.3f")))
    L.append("    pairs per quintile (smallest pair group %d candidates); * = fewer than %d candidates in the pooled group" % (min(min(g["sizes"].values()) for g in s["rows"] if g["sizes"]), THIN_MIN))
    return L


def p2_lines(p: dict, pj: dict, era: str) -> list:
    L = ["  era %s: 3x3 table S tercile (rows) x T tercile (columns), pooled by pair: candidates / relative rate of n365 (smallest pair group in brackets)" % era]
    for i in range(TERCS):
        cells_ = []
        for j in range(TERCS):
            g = p["grid"][i][j]
            cells_.append("%3d / %5s [%d]%s" % (g["n"], _f(g["rr_n365"], "%.2f"), min(g["sizes"].values()) if g["sizes"] else 0, "*" if g["thin"] else " "))
        L.append("    S%d   %s" % (i + 1, "   ".join(cells_)))
    L.append("    S effect = rate(S top)/rate(S bottom) inside each T tercile: %s  -> below 1 in %d of %d" % (" ".join(_f(e, "%.2f") for e in p["s_eff"]), p["s_lt1"], p["s_n"]))
    L.append("    T effect = rate(T top)/rate(T bottom) inside each S tercile: %s  -> above 1 in %d of %d" % (" ".join(_f(e, "%.2f") for e in p["t_eff"]), p["t_gt1"], p["t_n"]))
    for eff, word in (("S", "S top over bottom"), ("T", "T top over bottom")):
        for adj, tag in ((False, "pair strata (marginal)"), (True, "pair x other-tercile strata (adjusted)")):
            m, mj = p["mh"][(eff, adj)], pj["mh"][(eff, adj)]
            L.append("    Mantel-Haenszel %s, %s: %s (%d strata); cell blocks %s; calendar blocks (one draw for all pairs) %s" % (word, tag, _f(m["point"], "%.3f"), m["nstrata"], _bs(m["boot"], "%.2f"), _bs(mj["boot"], "%.2f")))
    L.append("    strata of pair x other tercile: S effect below 1 in %d of %d; T effect above 1 in %d of %d" % (p["adj_s_lt1"], p["adj_s_n"], p["adj_t_gt1"], p["adj_t_n"]))
    L.append("    rho(S, q) per pair: " + "  ".join("%s %s" % (s, _f(r, "%+.2f")) for s, r in sorted(p["rho_sq"].items())) + "   (R1 and R2 are one axis when this is strongly negative)")
    ms, mt = p["mh"][("S", False)]["point"], p["mh"][("T", False)]["point"]
    as_, at = p["mh"][("S", True)]["point"], p["mh"][("T", True)]["point"]
    L.append("    WHICH EFFECT SURVIVES THE OTHER: S effect marginal %s, adjusted for T %s (%s); T effect marginal %s, adjusted for S %s (%s)" % (
        _f(ms, "%.2f"), _f(as_, "%.2f"), "keeps its sign" if (as_ is not None and as_ < 1.0) else "does NOT keep its sign", _f(mt, "%.2f"), _f(at, "%.2f"), "keeps its sign" if (at is not None and at > 1.0) else "does NOT keep its sign"))
    return L


def p3_lines(p3: dict) -> list:
    L = ["  family: %d fields scanned (%d per-side fields + %d side aggregates; geometric mean for a strictly positive field, arithmetic mean otherwise); permutation test %d shuffles within each pair, seed %d; Holm at %.2f in the train era, then the same sign with raw p < %.2f in the other era" % (
        p3["family"]["all"], p3["family"]["side"], p3["family"]["agg"], p3["perm_n"], PERM_SEED, HOLM_ALPHA, RAW_ALPHA)]
    L.append("    %-34s %-5s | %8s %8s %5s | %8s %8s %5s" % ("field", "kind", "rho early", "p", "pairs", "rho mid", "p", "pairs"))
    kind = dict()
    for lab in p3["labels"]:
        kind[lab] = "side" if not lab.endswith("_mean") else "agg"
    for lab in p3["labels"]:
        a, b = p3["scan"]["early"][lab], p3["scan"]["mid"][lab]
        L.append("    %-34s %-5s | %9s %8s %5d | %8s %8s %5d" % (lab, kind[lab], _f(a["rho"], "%+.3f"), _f(a["p"], "%.4f"), a["used"], _f(b["rho"], "%+.3f"), _f(b["p"], "%.4f"), b["used"]))
    for d in DIRS:
        tr, te = d.split(">")
        for fam in ("all", "side", "agg"):
            x = p3["dirs"][d][fam]
            L.append("    %s, family %s (%d): Holm-significant in the train era %s: %s; survive (same sign, raw p < %.2f in %s): %s" % (
                d, fam, p3["family"][fam], tr, ", ".join(x["holm"]) or "none", RAW_ALPHA, te, ", ".join(x["surv"]) or "none"))
    L.append("  union of survivors over the two directions (primary family): %s; lot-factor survivors: %s" % (", ".join(p3["union"]) or "none", ", ".join(p3["lot"]) or "none"))
    if p3["union"]:
        L.append("  RULE SHAPES for the next draw (never names to keep; relative rate of n365 in the top over the bottom tercile of the field within each pair):")
        for lab in p3["union"]:
            sh = p3["shapes"][lab]
            rho_e, rho_m = p3["scan"]["early"][lab]["rho"], p3["scan"]["mid"][lab]["rho"]
            L.append("    %s: rho early %s, mid %s -> a HIGHER value goes with %s baskets of 365 days; top/bottom tercile contrast early %s (%s / %s), mid %s (%s / %s)" % (
                lab, _f(rho_e, "%+.3f"), _f(rho_m, "%+.3f"), "MORE" if (rho_e or 0) > 0 else "FEWER", _f(sh["early"]["ratio"], "%.2f"), _f(sh["early"]["top"], "%.2f"), _f(sh["early"]["bottom"], "%.2f"),
                _f(sh["mid"]["ratio"], "%.2f"), _f(sh["mid"]["top"], "%.2f"), _f(sh["mid"]["bottom"], "%.2f")))
    else:
        L.append("  no field survives in either direction: there is no rule shape to carry to the next draw from this scan")
    return L


def p4_lines(p4: dict, key: str, title: str) -> list:
    L = ["  %s" % title]
    for m, label in P4_METRICS:
        s = dict((d, p4[key + "_sum"][d][m]) for d in DIRS)
        L.append("    %-14s rho <= %.1f on %d of %d pairs (early>mid) and %d of %d (mid>early); ranking not allowed by rank_signal on %d and %d pairs; constant-column pairs %d and %d" % (
            label, RHO_RANK, s[DIRS[0]]["n_le"], s[DIRS[0]]["n_dec"], s[DIRS[1]]["n_le"], s[DIRS[1]]["n_dec"], s[DIRS[0]]["n_notrank"], s[DIRS[1]]["n_notrank"], s[DIRS[0]]["n_const"], s[DIRS[1]]["n_const"]))
        for sym in sorted(p4[key][DIRS[0]][m]):
            a, b = p4[key][DIRS[0]][m][sym], p4[key][DIRS[1]][m].get(sym, {})
            L.append("        %-7s n %3s  rho %s  spread %s drift %s drift/spread %s (e>m) / %s (m>e)  allowed %s / %s%s" % (
                sym, a.get("n", "-"), _f(a.get("rho"), "%+.3f"), _f(a.get("spread"), "%.3f"), _f(a.get("drift"), "%.3f"), _f(a.get("ratio"), "%.2f"), _f(b.get("ratio"), "%.2f"),
                "yes" if a.get("allowed") else "no", "yes" if b.get("allowed") else "no", "  (a constant column)" if a.get("const") else ""))
    return L


def p5_lines(p5: dict) -> list:
    L = ["  candidates with a valid document in BOTH eras; pooled by Fisher z weighted by n - 3 (flag: phi); lift = 'better half on the other era' (value at or below the era's median on both) over its independence expectation"]
    L.append("    %-24s %10s %8s  per pair (rho, n)" % ("definition", "pooled rho", "lift"))
    for k, label in P5_DEFS:
        x = p5[k]
        L.append("    %-24s %10s %8s  %s" % (label, _f(x["rho"], "%+.3f"), _f(x["lift"], "%.2f"), "  ".join("%s %s (%d)" % (s, _f(r, "%+.2f"), n) for s, (r, n) in sorted(x["per_pair"].items()))))
    rho = dict((k, p5[k]["rho"]) for k, _l in P5_DEFS if p5[k]["rho"] is not None)
    if len(rho) == len(P5_DEFS):
        L.append("    order by pooled rho (lowest first): " + " < ".join(k for k in sorted(rho, key=lambda k: (rho[k], k))))
    return L


def p6_lines(p6: dict) -> list:
    pa, cr = p6["paired"], p6["cross"]
    L = ["  (a) PAIRED: the w13_ twins (step x1.3, both sides) against their f_ parents on the same candidates; the pairing is t594_lever_paired.compare's (levp_<SYM>.json parent_of); the parent here is the f_ document (the twins' own config has no ceiling patch)"]
    L.append("    %-7s %-5s %5s %8s %8s %7s" % ("leg", "era", "twins", "twin n365", "par n365", "ratio"))
    for (s, e), c in sorted(pa["cells"].items()):
        L.append("    %-7s %-5s %5d %9d %8d %7s" % (s, e, c["n"], c["tw"], c["par"], _f(ratio_of(c["tw"], c["par"]), "%.2f")))
    L.append("    pooled over the %d cells: twins %d / parents %d = %s; slope = ln(ratio) / log2(%.1f) = %s per doubling of the step; realised mean log2 of the step ratio %s -> slope %s" % (
        len(pa["cells"]), pa["tw"], pa["par"], _f(pa["ratio"], "%.3f"), STEP_DOSE, _f(pa["slope"], "%+.3f"), _f(pa["dose"], "%.3f"), _f(pa["slope_real"], "%+.3f")))
    L.append("    twins without a parent document (left out, listed): %s; twins missing from the pool: %s" % (", ".join("%s/%s/%s" % o for o in pa["orphans"]) or "none", ", ".join("%s/%s/%s" % m for m in p6["missing"]) or "none"))
    pp = p6["paired_p15"]
    L.append("    alternative basis (the p15_ re-run where one exists, else the parent - t594_lever_paired.compare's own base): twins %d / base %d = %s, slope %s" % (pp["tw"], pp["par"], _f(pp["ratio"], "%.3f"), _f(pp["slope"], "%+.3f")))
    pl = p6["paired_all"]
    L.append("    all ten legs (the early-only legs included): twins %d / parents %d = %s, slope %s; twins without a parent document in this set (left out): %d (%s)" % (
        pl["tw"], pl["par"], _f(pl["ratio"], "%.3f"), _f(pl["slope"], "%+.3f"), len(pl["orphans"]), ", ".join(sorted(set("%s/%s" % (a, b) for a, b, _c in pl["orphans"]))) or "none"))
    both, differ = p6.get("p15_same", (0, 0))
    L.append("    p15_ re-runs (the champion's own ceiling is 15): %d twins have both a parent and a p15 document, n365 differs in %d of them - %s" % (
        both, differ, "the p15 basis changes nothing here" if differ == 0 else "the p15 basis is a different run"))
    L.append("  (b) CROSS-SECTION: Poisson regression of n365 on log2(S), %d pair x era strata (%s candidates), a common slope and an intercept per stratum" % (cr["strata"], cr.get("n", "n/a")))
    L.append("    log-link slope per doubling of the step %s (rate ratio %s); cell blocks %s" % (_f(cr["beta"], "%+.3f"), _f(None if cr["beta"] is None else math.exp(cr["beta"]), "%.3f"), _bs(cr["boot"], "%+.3f")))
    L.append("    calendar blocks (one draw for all pairs of an era): slope %s; %s" % (_f(p6["cross_joint"]["beta"], "%+.3f"), _bs(p6["cross_joint"]["boot"], "%+.3f")))
    L.append("    all ten legs: slope %s; the pool's published fit (T-594.2) for reference: 0.80 per doubling of the step, slope ln 0.8 = %+.3f" % (_f(p6["cross_all"]["beta"], "%+.3f"), PUBLISHED_SLOPE))
    L.append("  RATIO paired slope / cross-section slope = %s (band %.1f..%.1f); alternatives: realised dose %s, p15 basis %s, all ten legs %s" % (
        _f(p6["ratio"], "%.3f"), P6_LO, P6_HI, _f(p6["ratio_real"], "%.3f"), _f(p6["ratio_p15"], "%.3f"), _f(p6["ratio_all"], "%.3f")))
    return L


def p7_lines(d: dict) -> list:
    tr, te = d["train"], d["test"]
    L = ["  direction %s-trained / read-out on era %s of the same candidates: R1_75 pooled lift %s (the T-612 report printed %s: %s)" % (
        tr, te, _f(d["full"], "%.3f"), _f(d["ref"], "%.2f"), "reproduced" if (d["full"] is not None and d["ref"] is not None and abs(d["full"] - d["ref"]) < 0.006) else "DIFFERS")]
    L.append("    %-7s %4s %4s %7s %4s %4s %9s %8s %7s %7s %9s %9s" % ("pair", "n", "K", "base", "k", "kh", "expected", "excess", "share", "lift", "need@1.5", "need@2.0"))
    for s in sorted(d["parts"]):
        p = d["parts"][s]
        L.append("    %-7s %4d %4d %7s %4d %4d %9.2f %+8.2f %7s %7s %9s %9s" % (s, p["n"], p["K"], _pc(p["base"], "%.1f%%"), p["k"], p["kh"], p["expected"], p["excess"], _pc(d["share"][s], "%.0f%%"),
                                                                           _f(ratio_of(p["kh"], p["expected"]) if p["expected"] > 0 else None, "%.2f"), _f(needed(p["k"], p["base"], 1.5), "%d"), _f(needed(p["k"], p["base"], 2.0), "%d")))
    L.append("    (the pair count at a lift threshold measures the granularity of the base rates: a pair whose base rate is 0 has no lift; need@x = hang-free passers needed to reach lift x)")
    L.append("    leave-one-pair-out: " + "; ".join("without %s %s" % (s, _f(v, "%.2f")) for s, v in sorted(d["loo"].items())))
    L.append("    without the pair that contributes most (%s, %s of the excess): lift %s" % (d["top_pair"], _pc(d["share"].get(d["top_pair"]), "%.0f%%"), _f(d["no_top"], "%.3f")))
    L.append("    without the pairs whose base rate is under %.0f%% in era %s (%s): lift %s" % (100 * BASE_RATE_DROP, te, ", ".join(d["low_base"]) or "none", _f(d["no_low"], "%.3f")))
    lab = lambda k: "%s %s" % k if isinstance(k, tuple) else k                    # noqa: E731
    for key, text in (("within2", "the two largest EPISODE blocks (pair x half-year, the block unit of T-612) by their share of the excess, WITHIN the era (primary)"),
                      ("global2", "the two largest episode blocks by their share of the excess, ranked across BOTH eras"), ("within5", "the five largest episode blocks by their share of the excess within the era")):
        L.append("    without %s [%s]: lift %s" % (text, ", ".join(lab(k) for k in d["sets"][key]) or "none in this era", _f(d["no_blocks"][key], "%.3f")))
    for key, text in (("ep_hosted2", "alternative ranking: the two episode blocks that HOST the most baskets"), ("cal_within2", "alternative granularity: the two CALENDAR half-years (all pairs together) that host the most baskets"),
                      ("cal_global2", "the two calendar half-years that host the most baskets, ranked across both eras"), ("cal_within5", "the five calendar half-years that host the most baskets")):
        L.append("    without %s [%s]: lift %s" % (text, ", ".join(lab(k) for k in d["alt_sets"][key]) or "none in this era", _f(d["alt_no_blocks"][key], "%.3f")))
    dt_ = d["dating"]
    L.append("    DATING of the excess (era %s; tape-start half-year %s). FIRST-BASKET: a hanging candidate sits in the half-year of its first 365-day basket; ALL-BASKETS: every basket sits in its own open half-year" % (te, dt_["start"]))
    L.append("      %-10s %9s | %9s %9s %7s %8s | %9s %9s %8s" % ("half-year", "cell bsk", "exp bsk", "obs bsk", "ratio", "deficit%", "exp hang", "obs hang", "excess%"))
    labs = sorted(set(dt_["first"]) | set(dt_["all"]) | set(d["hosting"]))
    for lab in labs:
        a = dt_["all"].get(lab, [0.0, 0])
        f = dt_["first"].get(lab, [0.0, 0])
        L.append("      %-10s %9d | %9.2f %9d %7s %8s | %9.2f %9d %8s" % (lab, d["hosting"].get(lab, 0), a[0], a[1], _f(ratio_of(a[1], a[0]) if a[0] > 0 else None, "%.2f"),
                                                                       _pc(dt_["deficit_all"].get(lab, 0.0) / dt_["total_all"] if dt_["total_all"] else None, "%.0f%%"), f[0], f[1],
                                                                       _pc(dt_["excess_first"].get(lab, 0.0) / dt_["total_first"] if dt_["total_first"] else None, "%.0f%%")))
    L.append("    all-baskets ratio (passers' baskets over expected at the cell rate), all half-years: %s; fewer than expected in %d of %d half-years" % (_f(dt_["ratio_all"], "%.3f"), dt_["fewer"], dt_["blocks"]))
    L.append("    SHARE OF THE EXCESS IN THE TAPE-START HALF-YEAR %s: first-basket dating %s, all-baskets dating %s" % (dt_["start"], _pc(dt_["start_share_first"], "%.0f%%"), _pc(dt_["start_share_all"], "%.0f%%")))
    L.append("    SEGMENT READING: " + segment_reading(d))
    return L


def render(R: dict, corpus: dict, twins: dict, items: list, argv_text: str = "", when: str = None, entries: int = 0) -> str:
    when = when or time.strftime("%d.%m.%Y %H:%M")
    cells = R["cells"]
    L = ["T-613 STAGE 0: THE R1 WIDE-STEP REGION - DOSE, SEPARATION OF STEP FROM TAKE, DRAW-FIELD SCAN, RANK PRE-CHECK, OBJECTIVE ANATOMY, PAIRED VERSUS CROSS-SECTION, WHERE THE EXCESS SITS",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t613_probe.py %s` from %d run documents of logs/t485_hist/pool (f_<hex> unselected fresh candidates of logs/t509/fresh_<SYM>.json, seed 1004, "
         "plus %d lever-twin documents w13_/q70_ with their f_ parents and p15_ re-runs, pairing logs/t509/levp_<SYM>.json), script md5 %s, schema %d; units from scripts/t612_hangfree_rules.py (cached in logs/t612), "
         "extras cached in logs/t613; money cells from logs/t509/metrics_fresh_<SYM>.json (stamp-validated); bootstrap %d replicates (seed %d), permutation test %d shuffles (seed %d); predictions: docs/tasks.yaml T-613 "
         "predict_1018probe (written 20:42 18.10 before this stage ran). ZERO engine time." % (when, argv_text or "--run", entries or len(corpus["units"]), len((twins or {}).get("pairs", [])), script_md5(), SCHEMA,
                                                                                               R["n_boot"], BOOT_SEED, R["perm_n"], PERM_SEED), ""]
    flag_lift = (R["p5"] or {}).get("flag", {}).get("lift")
    maxfl = max([u["floor"] / u["deposit"] for u in corpus["units"] if u.get("floor") is not None and u.get("deposit")] or [0.0])
    L += ["READ FIRST (bound by the independent reader of T-612, docs/reports/T612_reader_recount.txt sections 7-8):",
          "  (1) The two eras are NOT independent confirmations: they are two read-outs on two price paths of the SAME candidates, and the hang-free flag agrees across the eras with a pooled lift of only %s. A read-out on era X of the same candidates"
          " is not held-out data; nothing here is trained on one era and tested on the other except where a pre-check says so." % _f(flag_lift, "%.2f"),
          "  (2) The stop-out flag is 0 BY CONSTRUCTION at the documents' deposit of 10,000,000 units (the largest floor of the corpus is %s of the deposit): it carries no risk information and is not reported; risk is the floor column only." % _pc(maxfl, "%.2f%%"),
          "  (3) Income is a DIFFERENCE (group median minus cell median, median over pairs), split into CLOSED PROFIT (cycles closed in the window) and END MARK (income - closed profit: the floating result of the baskets still open at the tape end); the floor is a ratio.",
          "  (4) Block intervals are printed with the MEDIAN of the resamples: the statistics are biased under block resampling, so an interval is not an interval for the point value.",
          "  (5) A count of pairs at a lift threshold is printed only with each pair's base rate and the hang-free count needed to reach the threshold (P7).",
          "  (6) R1 (wide step) and R2 (small take over step) are one axis: rho(S, q) is printed per pair in P2.",
          "  (7) CAVEATS, typed (CLAUDE.md): ГРАНИЦА КОРПУСА - seven pairs, one draw of seed 1004, two eras of the same candidates, no run can add independent yearly observations; ГРАНИЦА КОРПУСА - S and T are NOMINAL, the pool route is adaptive "
          "(the engine rescales step and take every H1 bar), the live bots run static; DEBT (T-613 stage 1c, static twins of S1a for EURCAD, USDJPY, GBPCHF) - the static route is not measured here.", ""]
    L.append("CORPUS (valid documents per pair and era; hang-free = no cycle of 365 days or more)")
    L.append("  %-7s %-5s %6s %9s %8s %9s  %s" % ("pair", "era", "valid", "hang-free", "base", "mean n365", "refused / note"))
    for (s, e) in sorted(cells):
        us = cells[(s, e)]
        hf = sum(1 for u in us if u["n365"] == 0)
        mean = R["means"]["n365"][(s, e)]
        ref = [(k, w) for k, w in corpus["refused"] if k.startswith(s + "_") and T.WINDOW_NAME[e] in k]
        note = []
        if mean == 0:
            note.append("MEAN n365 = 0: contributes nothing to a relative rate")
        if s in R["eo"]:
            note.append("early-only: reference rows, never in a pooled figure")
        if ref:
            note.append("%d refused" % len(ref))
        L.append("  %-7s %-5s %6d %9d %7.1f%% %9.3f  %s" % (s, e, len(us), hf, 100.0 * hf / len(us), mean, "; ".join(note)))
    L.append("  pooled figures use the %d pairs with both eras: %s" % (len(R["both"]), ", ".join(R["both"])))
    L.append("  zero-mean pairs per era (listed): " + "; ".join("%s: %s" % (e, ", ".join(zero_pairs(R["means"]["n365"], e)) or "none") for e in ERAS))
    L.append("")
    L.append("======================================================================================")
    L.append("P1 DOSE-RESPONSE (pooled by pair; rr365 = relative rate of baskets of 365 days or more, rrStuck = of days beyond day 180; lifetimes in days; dIncome / dClosed / dEndMark = group median minus cell median, median over pairs;")
    L.append("   floor and trades = ratio of the group median to the cell median, median over pairs; w/l/t = pairs on which the yearly ratio wins/loses/ties against the cell by the tie band; fl/dep = floor as a share of the deposit)")
    L.append("======================================================================================")
    for era in ERAS:
        if R["p1"][era]:
            for var, title in (("S", "step S"), ("T", "take T"), ("q", "ratio q = T/S")):
                L += p1_lines(R["p1"][era], era, var, title)
                L.append("")
    if R["p1_eo"]:
        L.append("  REFERENCE ONLY, early-only pairs (%s):" % ", ".join(R["eo"]))
        L += p1_lines(R["p1_eo"], "early", "S", "step S")
        L.append("")
    L.append("======================================================================================")
    L.append("P2 SEPARATE S FROM T FROM q")
    L.append("======================================================================================")
    for era in ERAS:
        if R["p2"][era]:
            L += p2_lines(R["p2"][era], R["p2j"][era], era)
            L.append("")
    L.append("======================================================================================")
    L.append("P3 DRAW-FIELD SCAN (field against n365 per candidate, pair-stratified)")
    L.append("======================================================================================")
    L += p3_lines(R["p3"])
    L.append("")
    L.append("======================================================================================")
    L.append("P4 RANK PRE-CHECK (scripts/rank_signal.py, mode warn): metric on the first era against the SAME candidates on the second; rho <= %.1f or drift/spread >= %.1f = ranking not allowed" % (RS.RHO_MIN, RS.RATIO_MAX))
    L.append("======================================================================================")
    L.append("  Spearman rho is symmetric: the two directions share rho and differ in spread (taken on the selection era), drift/spread and the verdict.")
    L += p4_lines(R["p4"], "iso", "INSIDE R1 q75 (the set a search would select FROM; structural gate only)")
    L.append("")
    L += p4_lines(R["p4"], "cell", "WHOLE CELL (reference)")
    L.append("")
    L.append("======================================================================================")
    L.append("P5 OBJECTIVE ANATOMY (cross-era agreement of five definitions of 'no hangs / short life')")
    L.append("======================================================================================")
    L += p5_lines(R["p5"])
    L.append("")
    L.append("======================================================================================")
    L.append("P6 PAIRED VERSUS CROSS-SECTION (the step dose per doubling, on the log scale of n365)")
    L.append("======================================================================================")
    L += p6_lines(R["p6"])
    L.append("")
    L.append("======================================================================================")
    L.append("P7 WHERE THE EXCESS SITS (R1_75 pooled lift; excess = observed minus expected hang-free passers at the cell rate)")
    L.append("======================================================================================")
    ex = dict((d, R["p7"][d]["excess"]) for d in DIRS)
    tot = sum(abs(v) for v in ex.values())
    for d in DIRS:
        L += p7_lines(R["p7"][d])
        L.append("")
    L.append("  excess per outcome era: " + "; ".join("%s %+.2f (%s of the two)" % (R["p7"][d]["test"], ex[d], _pc(abs(ex[d]) / tot if tot else None, "%.0f%%")) for d in DIRS))
    L.append("")
    L.append("======================================================================================")
    L.append("SCORES of predict_1018probe (HIT / MISS with the numbers; alternative readings beside the primary one)")
    L.append("======================================================================================")
    if not R["scorable"]:
        L.append("  NOT A SCORE: the corpus holds %d of the %d two-era pairs; the lines below are computed on what exists." % (len(R["both"]), len(PAIRS_BOTH)))
    for it in items:
        L.append("  %s  %s  - %s" % (it["id"], _word(it["hit"]), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      alternative: %s" % a)
    hits = sum(1 for it in items if it["hit"])
    L.append("  %d of %d HIT" % (hits, len(items)))
    L.append("")
    prob, rules = written_decision()
    if prob:
        L.append("WRITTEN IN THE PREDICTION (verbatim from docs/tasks.yaml %s %s):" % (TASK_ID, PRED_FIELD))
        L.append("  " + prob)
    L.append("  " + (rules or "DECISION RULES: the field could not be read from docs/tasks.yaml"))
    L.append("THE RULES APPLIED MECHANICALLY TO THE SCORES ABOVE:")
    for ln in rules_applied(items, R):
        L.append("  " + ln)
    return "\n".join(L)


# ----------------------------------------------------------------------------------------------------------------
# run, status, command line
# ----------------------------------------------------------------------------------------------------------------
def run(syms, write: str = None, log=print, n_boot: int = BOOT_N, perm_n: int = PERM_N, argv_text: str = "") -> int:
    import t508_floor_levers as T8
    if dict((k, tuple(v)) for k, v in T8.COMMON_ERA.items()) != dict((k, tuple(v)) for k, v in T.ERA_WINDOW.items()):
        raise SystemExit("[T-613] the eras of t508_floor_levers.COMMON_ERA differ from t612's windows: refusing (a window drift)")
    t0 = time.time()
    corpus = load_corpus(syms, ERAS, log)
    twins = load_twins(syms, ERAS, log=log)
    log("[T-613] corpus %d units, %d twin rows, %.0f s" % (len(corpus["units"]), len(twins["pairs"]), time.time() - t0))
    R = analyse(corpus, twins, n_boot=n_boot, perm_n=perm_n, log=log)
    items = score_predictions(R)
    text = render(R, corpus, twins, items, argv_text=argv_text, entries=len(corpus["entries"]))
    if write:
        os.makedirs(os.path.dirname(os.path.abspath(write)), exist_ok=True)
        with io.open(write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
        log("[T-613] report written: %s (%.0f s)" % (write, time.time() - t0))
    else:
        print(text)
    return 0


def status(syms, log=print, pool: str = T.POOL, cache_dir: str = CACHE_DIR) -> dict:
    """Documents per pair and era, how many carry a valid extras cache for the current extraction code, and the twin counts."""
    entries, _info = T.list_docs(syms, ERAS, pool=pool)
    fp = extractor_fp()
    out = {}
    for e in entries:
        k = (e["sym"], e["era"])
        out.setdefault(k, [0, 0])
        out[k][0] += 1
        cache = os.path.join(cache_dir, e["key"] + ".json")
        try:
            with io.open(cache, encoding="utf-8") as f:
                m = json.load(f).get("meta") or {}
            st = os.stat(e["path"])
            if m.get("fp") == fp and m.get("size") == st.st_size and m.get("mtime_ns") == st.st_mtime_ns:
                out[k][1] += 1
        except (OSError, ValueError):
            pass
    for (s, e), (n, c) in sorted(out.items()):
        log("[T-613] %s %-5s: %d documents, %d cached for this extraction code" % (s, e, n, c))
    return out


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--run", action="store_true", help="read the documents (extras cached in logs/t613), analyse, print or write the report")
    ap.add_argument("--status", action="store_true", help="documents per pair and era and how many are cached for this extraction code")
    ap.add_argument("--syms", default=",".join(ALL_PAIRS))
    ap.add_argument("--boot", type=int, default=BOOT_N, help="bootstrap replicates")
    ap.add_argument("--perm", type=int, default=PERM_N, help="permutation shuffles of the field scan")
    ap.add_argument("--write", default=None, help="write the report to this path")
    return ap


# ----------------------------------------------------------------------------------------------------------------
# the self-test: SYNTHETIC corpora small enough to be worked by hand
# ----------------------------------------------------------------------------------------------------------------
def _mk(sym, era, name, S, Tk=10.0, blocks=None, first=None, **kw) -> dict:
    """A synthetic unit.  blocks = {half-year: [baskets of 365 days, stuck days]}; every other column has a plain default."""
    blocks = dict(blocks or {})
    u = {"valid": True, "sym": sym, "era": era, "name": name, "S": float(S), "T": float(Tk), "q": float(Tk) / float(S), "n365": sum(v[0] for v in blocks.values()),
         "stuck": float(sum(v[1] for v in blocks.values())), "blocks": blocks, "nolabel": [0, 0.0], "first_block": first if first else (sorted(blocks)[0] if blocks else None),
         "life_med": 5.0, "life_p95": 20.0, "n30": 1, "n90": 0, "n_cyc": 10, "share90": 0.0, "income": 10.0, "closed": 8.0, "endmark": 2.0, "floor": 100.0, "yearly": 0.1,
         "trades": 100, "deposit": 1e7, "fields": {}, "stopped": False}
    u.update(kw)
    return u


def _bl(n, label="2011H1"):
    return {label: [n, 100.0 * n]} if n else {}


def _fx_one() -> list:
    """Three pairs of 20 candidates (S = 1..20), the same in both eras.  R1 q75 passers: c16..c20.  AAAAAA: the five passers are the only hang-free candidates (lift 4); BBBBBB and CCCCCC: one hang-free passer
    each at a base rate of 4 in 20 (lift 1).  Pooled lift = 7 / 3.25; ONE pair carries the whole excess."""
    hf = {"AAAAAA": set(range(16, 21)), "BBBBBB": {1, 5, 9, 20}, "CCCCCC": {2, 6, 10, 17}}
    out = []
    for era in ERAS:
        for sym, h in sorted(hf.items()):
            for i in range(1, 21):
                out.append(_mk(sym, era, "c%02d" % i, i, blocks={} if i in h else _bl(1)))
    return out


def _fx_blocks() -> list:
    """One pair of 10 candidates, S = 1..10, read-out on the early era: passers c8..c10 (all hang-free).  c1..c4 hang once in 2010H1, c5 once and c6 twice in 2011H2, c7 in 2010H1 and 2012H1 (first basket 2010H1)."""
    b = {1: {"2010H1": [1, 10.0]}, 2: {"2010H1": [1, 10.0]}, 3: {"2010H1": [1, 10.0]}, 4: {"2010H1": [1, 10.0]}, 5: {"2011H2": [1, 10.0]}, 6: {"2011H2": [2, 20.0]},
         7: {"2010H1": [1, 10.0], "2012H1": [1, 10.0]}}
    out = []
    for era in ERAS:
        for i in range(1, 11):
            out.append(_mk("DDDDDD", era, "c%02d" % i, i, blocks=b.get(i, {}) if era == "early" else {}))
    return out


def _synth_doc() -> dict:
    """A run document with seven cycles whose lifetimes, open dates, profits and close dates are known by hand."""
    def cyc(op, days, closed=True, profit=None, close=None, direction=1, with_open=True):
        c = {"direction": direction, "levels": 3, "lifetime_hours": days * 24.0, "closed": closed, "profit": profit, "close_time": close}
        if with_open:
            c["open_time"] = op
        return c
    return {"symbol": "AAAAAA", "window": ["2010-05-20", "2014-12-01"], "arm": "f_00000001", "deposit": 1e7, "config_patch": {"grid_step_base_pips_buy": 30},
            "cycles_raw": [cyc("2010-06-01T00:00:00.100", 10, profit=5.0, close="2010-06-11T00:00:00"), cyc("2010-08-01T00:00:00", 40, profit=7.0, close="2010-09-10T00:00:00"),
                           cyc("2011-02-01T00:00:00", 100, profit=-3.0, close="2011-05-12T00:00:00"), cyc("2011-03-01T00:00:00", 400, closed=False),
                           cyc("2010-12-15T00:00:00", 500, profit=20.0, close="2012-04-28T00:00:00"), cyc("2014-11-20T00:00:00", 15, profit=100.0, close="2014-12-05T00:00:00"),
                           cyc(None, 400, closed=False, with_open=False)]}


_SBASE = {"grid_step_base_pips_buy": 10.0, "grid_step_base_pips_sell": 40.0, "take_proffit_base_pips_buy": 5.0, "take_proffit_base_pips_sell": 20.0, "mult_stop_base_buy": 7}


def _t_pure(check, near) -> None:
    # bins: sizes equal up to 1, ties broken by name
    check(bin_ids([(float(i), "n") for i in range(1, 8)], 5) == [0, 0, 1, 2, 2, 3, 4], "bins of 7 into 5: sizes 2,1,2,1,1")
    check(bin_ids([(float(i), "n") for i in range(10)], 5) == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4], "bins of 10 into 5: two each")
    check(bin_ids([(5.0, "b"), (5.0, "a"), (5.0, "c")], 3) == [1, 0, 2], "equal values: the bin follows the NAME")
    check(bin_ids([(9.0, "a"), (1.0, "b"), (5.0, "c"), (3.0, "d"), (7.0, "e"), (2.0, "f")], 3) == [2, 0, 1, 1, 2, 0], "terciles of 6 follow the value")
    check(avg_ranks([7, 3, 7, 1]) == [2.5, 1.0, 2.5, 0.0], "average ranks of ties")
    check(near(spearman_or_none([1, 2, 3, 4], [10, 20, 30, 40]), 1.0), "spearman of a monotone pair is 1")
    check(near(spearman_or_none([1, 2, 3, 4], [40, 30, 20, 10]), -1.0), "spearman of a reversed pair is -1")
    check(spearman_or_none([1, 1, 1, 1], [1, 2, 3, 4]) is None, "a constant column has no spearman (None, not 0)")
    check(spearman_or_none([1, 2], [1, 2]) is None, "n < 3 has no spearman")
    check(near(spearman_or_none([1, 2, 3, 4, 5, 6], [1, 1, 2, 2, 3, 3]), 16.0 / math.sqrt(17.5 * 16.0), 1e-9), "ties get average ranks (rho of 1..6 against 1 1 2 2 3 3)")
    r, used = fisher_pool([(0.5, 13), (0.5, 13)])
    check(near(r, 0.5, 1e-9) and used == 2, "two equal correlations pool to themselves")
    r, used = fisher_pool([(0.0, 13), (0.8, 103)])
    check(near(r, math.tanh(100.0 * math.atanh(0.8) / 110.0), 1e-9), "Fisher z weighted by n - 3: weights 10 and 100")
    r, used = fisher_pool([(None, 50), (0.9, 3), (0.3, 20)])
    check(near(r, 0.3, 1e-9) and used == 1, "a pair with r None or n <= 3 is not used")
    check(fisher_pool([(None, 10)]) == (None, 0), "nothing usable gives None")
    # Holm
    check(holm([0.001, 0.02, 0.03]) == [True, True, True], "Holm accepts 0.001 0.02 0.03 at 0.05 (thresholds .0167 .025 .05)")
    check(holm([0.01, 0.02, 0.2]) == [True, True, False], "Holm stops at the first failure")
    check(holm([0.03, 0.04, 0.05]) == [False, False, False], "Holm: 0.03 > 0.05/3 stops at once")
    check(holm([0.05]) == [True], "Holm: p = alpha is rejected (<=)")
    check(holm([0.2, 0.001, 0.02]) == [False, True, True], "Holm keeps the input order")
    check(holm([0.016, 0.9, 0.0001, 0.026]) == [True, False, True, False], "Holm: 0.026 > 0.05/2 fails after two rejections")
    # relative rate
    check(near(rel_rate([(3, 0.5), (1, 0.5), (2, 1.0)]), 3.0), "relative rate = observed / expected at the pair rates")
    check(near(rel_rate([(0, 0.0), (2, 1.0)]), 2.0), "a pair with mean 0 contributes nothing")
    check(rel_rate([(0, 0.0), (0, 0.0)]) is None, "all pairs at mean 0: no rate")
    check(ratio_of(3.0, 2.0) == 1.5 and ratio_of(1.0, 0) is None and ratio_of(None, 1.0) is None, "ratio_of guards")
    check(violations([5, 4, 4, 3, 1], "down") == 0 and violations([5, 4, 4.5, 3, 1], "down") == 1, "a step up is a violation of 'down'; a tie is not")
    check(violations([1, 2, 2, 3, 4], "up") == 0 and violations([1, 2, 1.5, 3, 4], "up") == 1 and violations([1, None, 3], "up") is None, "'up' mirrors")
    check(fall_step([0.3, 0.2, 0.25]) == "Q1>Q2" and fall_step([0.1, 0.2, 0.2, 0.19]) == "Q3>Q4" and fall_step([0.1, 0.2, 0.3]) is None and fall_step([0.1, None]) is None, "first falling step")
    check(needed(5, 0.25, 1.5) == 2 and needed(5, 0.25, 2.0) == 3 and needed(4, 0.5, 2.0) == 4 and needed(5, None, 2.0) is None and needed(0, 0.5, 2.0) is None, "hang-free count needed for a lift")
    check(near(needed(10, 0.3, 1.0), 3), "needed at lift 1 equals the expectation when it is an integer")
    ranks = hosting({("X", "early"): [_mk("X", "early", "a", 1, blocks={"2011H1": [2, 0.0]}), _mk("X", "early", "b", 2, blocks={"2011H1": [1, 0.0], "2012H1": [3, 0.0]})]}, ["X"], "early")
    check(ranks == {"2011H1": 3, "2012H1": 3}, "hosting counts the baskets of all candidates")
    check(top_labels({"b": 3, "a": 3, "c": 5, "d": 1}, 2) == ["c", "a"], "largest blocks: ties by label")
    check(top_labels({"b": 3, "a": 3, "c": 5}, 5) == ["c", "a", "b"], "fewer blocks than asked")
    check(hang_free_without(["2011H1"])(_mk("X", "early", "a", 1, blocks={"2011H1": [2, 0.0]})) and not hang_free_without(["2012H1"])(_mk("X", "early", "a", 1, blocks={"2011H1": [2, 0.0]})),
          "a candidate is hang-free without a block only when every basket sits in a removed block")
    u = _mk("X", "early", "a", 1, blocks={"2011H1": [1, 0.0]})
    u["nolabel"] = [1, 0.0]
    check(not hang_free_without(["2011H1"])(u), "an unlabelled basket always counts")


def _t_extract(check, near) -> None:
    import calendar
    import shutil
    import tempfile
    doc = _synth_doc()
    ab = (calendar.timegm((2010, 5, 20, 0, 0, 0)), calendar.timegm((2014, 12, 1, 0, 0, 0)))
    check(_ep("2010-05-20T00:00:00.123") == ab[0] and _ep("2014-12-01 00:00:00") == ab[1] and _ep("garbage") is None and _ep(None) is None, "epoch of an ISO stamp, None when unreadable")
    check(half_of("2011-06-30T23:00:00") == "2011H1" and half_of("2011-07-01T00:00:00") == "2011H2", "half-year labels")
    x = extras_of(doc, _SBASE, ab, ("grid_step_base_pips_buy", "mult_stop_base_buy"))
    check(x["n_cyc"] == 7 and x["n30"] == 5 and x["n90"] == 4, "cycles above 30 / 90 days are strict (lifetimes 10 15 40 100 400 400 500)")
    check(near(x["life_med"], 100.0) and near(x["life_p95"], 470.0), "lifetime median and p95 by linear interpolation")
    check(x["n365"] == 3 and near(x["stuck"], 760.0), "n365 and stuck days, the unlabelled basket included")
    check(x["blocks"] == {"2010H2": [1, 320.0], "2011H1": [1, 220.0]} and x["nolabel"] == [1, 220.0], "baskets by the half-year of their open date")
    check(x["first_block"] == "2010H2", "the first 365-day basket is the EARLIEST open date (2010-12-15), not the first in the list")
    check(near(x["closed"], 29.0), "closed profit only inside the window: 5 + 7 - 3 + 20, the 100 closed after the window end left out")
    check(x["fields"] == {"grid_step_base_pips_buy": 30, "mult_stop_base_buy": 7}, "draw fields: the patch over the champion's value")
    check(x["deposit"] == 1e7 and near(x["geom"]["S"], math.sqrt(30.0 * 40.0)), "deposit and geometry (patch over base)")
    db_ = {"symbol": "AAAAAA", "window": ["2010-05-20", "2014-12-01"], "arm": "f_00000001", "deposit": 1e7, "config_patch": {},
           "cycles_raw": [{"direction": 1, "levels": 1, "lifetime_hours": h * 24.0, "closed": True, "profit": 1.0, "close_time": "2011-03-01T00:00:00", "open_time": "2011-01-01T00:00:00"} for h in (30, 90, 31, 91, 365)]
                      + [{"direction": 1, "levels": 1, "lifetime_hours": 24.0, "closed": True, "profit": 10.0, "close_time": "2010-05-20T00:00:00", "open_time": "2010-05-19T00:00:00"},
                         {"direction": 1, "levels": 1, "lifetime_hours": 24.0, "closed": True, "profit": 100.0, "close_time": "2014-12-01T00:00:00", "open_time": "2014-11-30T00:00:00"}]}
    xb = extras_of(db_, _SBASE, ab, ("grid_step_base_pips_buy",))
    check(near(xb["closed"], 15.0), "closed profit: a cycle closed exactly at the window start counts (5 x 1 + 10), one closed exactly at the window end does not")
    check(xb["n30"] == 4 and xb["n90"] == 2 and xb["n365"] == 1 and xb["first_block"] == "2011H1", "30 and 90 days are NOT above 30 / 90; a cycle of exactly 365 days is a hang and dates the first basket")
    d2 = _synth_doc()
    d2["cycles_raw"] = [c for c in d2["cycles_raw"] if c.get("open_time") and c["lifetime_hours"] < 24 * 300]
    x2 = extras_of(d2, _SBASE, ab, ("grid_step_base_pips_buy",))
    check(x2["first_block"] is None and x2["n365"] == 0, "no hang: no first block")
    # the cache: hit, stamp invalidation, extractor fingerprint
    td = tempfile.mkdtemp(prefix="t613st_")
    try:
        src = os.path.join(td, "doc.json.gz")
        with open(src, "wb") as f:
            f.write(b"x")
        calls = []

        def rd(path):
            calls.append(path)
            return _synth_doc()
        entry = {"path": src, "key": "AAAAAA_f_00000001_2010-05-20_2014-12-01", "era": "early"}
        hooks = {"read_doc": rd, "ab": ab, "fp": "fp1"}
        flds = ("grid_step_base_pips_buy",)
        a = doc_extras(entry, _SBASE, cache_dir=td, hooks=hooks, fields=flds)
        b = doc_extras(entry, _SBASE, cache_dir=td, hooks=hooks, fields=flds)
        check(len(calls) == 1 and a == b, "the second call is served from the cache")
        with open(src, "wb") as f:
            f.write(b"xy")
        doc_extras(entry, _SBASE, cache_dir=td, hooks=hooks, fields=flds)
        check(len(calls) == 2, "a changed document stamp recomputes")
        doc_extras(entry, _SBASE, cache_dir=td, hooks=dict(hooks, fp="fp2"), fields=flds)
        check(len(calls) == 3, "a changed extractor fingerprint recomputes")
        doc_extras(entry, dict(_SBASE, grid_step_base_pips_buy=11.0), cache_dir=td, hooks=dict(hooks, fp="fp2"), fields=flds)
        check(len(calls) == 4, "a changed champion base recomputes")
        check(len(extractor_fp()) == 12, "extractor fingerprint")
    finally:
        shutil.rmtree(td, ignore_errors=True)
    # the merge with a t612 unit
    base_u = {"sym": "AAAAAA", "era": "early", "name": "f_00000001", "n365": 3, "stuck": 760.0, "income": 40.0}
    m = merge_unit(base_u, x)
    check(near(m["endmark"], 40.0 - 29.0) and near(m["share90"], 4 / 7.0) and m["first_block"] == "2010H2" and m["n_cyc"] == 7, "merged unit: end mark = income - closed, share of cycles above 90 days")
    try:
        merge_unit(dict(base_u, n365=2), x)
        check(False, "a drift in n365 between the two extractions is refused")
    except ValueError:
        check(True, "drift refused")
    try:
        merge_unit(dict(base_u, stuck=700.0), x)
        check(False, "a drift in stuck days between the two extractions is refused")
    except ValueError:
        check(True, "stuck drift refused")
    check(merge_unit(dict(base_u, income=None), x)["endmark"] is None, "no income: no end mark")
    # the twins and their parents
    listing = ["AAAAAA_w13_aaaaaaaa_2010-05-20_2014-12-01.json.gz", "AAAAAA_f_aaaaaaaa_2010-05-20_2014-12-01.json.gz", "AAAAAA_p15_aaaaaaaa_2010-05-20_2014-12-01.json.gz",
               "AAAAAA_w13_bbbbbbbb_2010-05-20_2014-12-01.json.gz", "AAAAAA_q70_cccccccc_2015-01-20_2022-05-01.json.gz", "AAAAAA_f_cccccccc_2015-01-20_2022-05-01.json.gz"]
    levp = {"chosen": ["champion", "w13_aaaaaaaa", "w13_bbbbbbbb", "q70_aaaaaaaa", "q70_cccccccc"],
            "parent_of": {"w13_aaaaaaaa": "f_aaaaaaaa", "w13_bbbbbbbb": "f_bbbbbbbb", "q70_aaaaaaaa": "f_aaaaaaaa", "q70_cccccccc": "f_cccccccc"}}
    prs, miss = twin_pairs("AAAAAA", "early", listing, levp)
    by = dict((p["name"], p) for p in prs)
    check(sorted(by) == ["w13_aaaaaaaa", "w13_bbbbbbbb"] and miss == ["q70_aaaaaaaa", "q70_cccccccc"], "twins found on the era; a twin without a document is listed as missing")
    check(by["w13_aaaaaaaa"]["parent_file"] and by["w13_aaaaaaaa"]["p15_file"] and by["w13_aaaaaaaa"]["arm"] == "w13", "the parent and the p15 re-run are found")
    check(by["w13_bbbbbbbb"]["parent_file"] is None and by["w13_bbbbbbbb"]["p15_file"] is None, "a twin WITHOUT a parent document has no parent file")
    prs2, miss2 = twin_pairs("AAAAAA", "mid", listing, levp)
    check([p["name"] for p in prs2] == ["q70_cccccccc"] and prs2[0]["parent_file"] is not None and len(miss2) == 3, "the other window has its own twins")
    prs3, _m3 = twin_pairs("AAAAAA", "early", listing, {"chosen": ["w13_aaaaaaaa"], "parent_of": {}})
    check(prs3[0]["parent"] == "f_aaaaaaaa", "without parent_of the parent is f_<hex>")


def _t_groups(check, near) -> None:
    # cost block: income as a difference split in closed profit and end mark, floor as a ratio
    us = [_mk("X", "early", "a", 1, income=10.0, closed=8.0, endmark=2.0, floor=100.0, trades=10, yearly=0.10),
          _mk("X", "early", "b", 2, income=20.0, closed=15.0, endmark=5.0, floor=200.0, trades=20, yearly=0.20),
          _mk("X", "early", "c", 3, income=30.0, closed=25.0, endmark=9.0, floor=300.0, trades=60, yearly=0.40)]
    cb = cost_block(us, [False, True, True])
    check(near(cb["income_diff"], 5.0) and near(cb["closed_diff"], 5.0) and near(cb["end_diff"], 2.0), "income difference 25 - 20, closed 20 - 15, end mark 7 - 5")
    check(near(cb["floor_ratio"], 250.0 / 200.0) and near(cb["trades_ratio"], 40.0 / 20.0) and cb["verdict"] == "win" and cb["k"] == 2, "floor and trades ratios of the medians, the yearly verdict by the tie band")
    check(near(cb["dep"], 1e7) and near(cb["floor_pass"], 250.0), "floor of the group and the deposit")
    cb0 = cost_block(us, [False, False, False])
    check(cb0["k"] == 0 and cb0["income_diff"] is None and cb0["verdict"] is None, "an empty group has no costs")
    cp = cost_pool([cost_block(us, [False, True, True]), cost_block(us, [False, True, True]), cost_block(us, [True, False, False]), cost_block(us, [False, False, False])])
    check(cp["pairs"] == 3 and cp["won"] == 2 and cp["lost"] == 1 and cp["tied"] == 0 and near(cp["floor_share"], _med([250.0 / 1e7, 250.0 / 1e7, 100.0 / 1e7])) and near(cp["income_diff"], _med([5.0, 5.0, -10.0])) and near(cp["end_diff"], _med([2.0, 2.0, -3.0])),
          "pool: medians over the pairs that have members, verdict counts (2 wins, 1 loss), floor as a share of the deposit")
    # group stats on one pair
    us2 = [_mk("PPPPPP", "early", "c%02d" % i, i, blocks=_bl(n), life_med=float(i), life_p95=float(2 * i), n30=i, n90=i // 2, n_cyc=10) for i, n in zip(range(1, 11), [4, 4, 3, 3, 2, 2, 1, 1, 0, 0])]
    cells = T.group_cells(us2)
    means = make_means(cells)
    check(near(means["n365"][("PPPPPP", "early")], 2.0), "pair mean n365")
    g = group_stats(cells, "early", {"PPPPPP": [i < 2 for i in range(10)]}, means)
    check(g["n"] == 2 and near(g["rr_n365"], 8.0 / 4.0) and near(g["hf"], 0.0) and near(g["life_med"], 1.5) and near(g["life_p95"], 3.0), "Q1: rate 8 over 2 x 2, no hang-free, medians of the candidate medians")
    check(near(g["share30"], (1 + 2) / 20.0) and near(g["share90"], 1 / 20.0), "share of cycles above 30 days is pooled over cycles")
    g2 = group_stats(cells, "early", {"PPPPPP": [i >= 8 for i in range(10)]}, means)
    check(near(g2["rr_n365"], 0.0) and near(g2["hf"], 1.0) and g2["thin"] and g2["thin_pairs"] == ["PPPPPP"], "Q5: no baskets, all hang-free, thin (2 candidates)")
    g5 = group_stats(cells, "early", {"PPPPPP": [i < 5 for i in range(10)]}, means)
    g4_ = group_stats(cells, "early", {"PPPPPP": [i < 4 for i in range(10)]}, means)
    check(g5["n"] == 5 and not g5["thin"] and g5["thin_pairs"] == [] and g4_["thin"] and g4_["thin_pairs"] == ["PPPPPP"], "a group of 5 candidates is not thin, a group of 4 is")
    uy = [_mk("PPPPPP", "early", "c%02d" % i, i, yearly=y) for i, y in zip(range(1, 11), [0.1, 0.1, 0.2, 0.2, 0.3, 0.3, 0.25, 0.25, 0.1, 0.1])]
    cy = T.group_cells(uy)
    sy_ = p1_era(cy, "early", ["PPPPPP"], make_means(cy))["S"]
    check([round(r["cost"]["yearly_pass"], 3) for r in sy_["rows"]] == [0.1, 0.2, 0.3, 0.25, 0.1] and sy_["fall"] == "Q3>Q4", "the yearly ratio (median of the quintile) first falls from Q3 to Q4")
    # a pair with mean n365 = 0 contributes nothing and is listed
    us3 = us2 + [_mk("ZZZZZZ", "early", "c%02d" % i, i) for i in range(1, 11)]
    cells3 = T.group_cells(us3)
    means3 = make_means(cells3)
    g3 = group_stats(cells3, "early", {"PPPPPP": [i < 2 for i in range(10)], "ZZZZZZ": [i < 2 for i in range(10)]}, means3)
    check(near(g3["rr_n365"], 8.0 / 4.0) and zero_pairs(means3["n365"], "early") == ["ZZZZZZ"] and g3["n"] == 4, "a zero-mean pair adds candidates but no rate; it is listed")
    g4 = group_stats(cells3, "early", {"ZZZZZZ": [True] * 10}, means3)
    check(g4["rr_n365"] is None and near(g4["hf"], 1.0), "a group of zero-mean pairs only: no relative rate, hang-free share 1")
    # P1 quintiles of S: monotone, then with one violation
    p1 = p1_era(cells, "early", ["PPPPPP"], means)
    s = p1["S"]
    check([round(r["rr_n365"], 6) for r in s["rows"]] == [2.0, 1.5, 1.0, 0.5, 0.0] and s["viol"] == 0 and near(s["q5q1"], 0.0) and s["q1q5"] is None and s["direction"] == "down", "S quintiles: rates 2.0 1.5 1.0 0.5 0, no violation, Q5/Q1 0")
    check([r["n"] for r in s["rows"]] == [2] * 5 and all(r["thin"] for r in s["rows"]), "quintile sizes and the thin flag")
    us4 = [_mk("PPPPPP", "early", "c%02d" % i, i, blocks=_bl(n)) for i, n in zip(range(1, 11), [4, 4, 3, 3, 2, 2, 3, 3, 0, 0])]
    c4 = T.group_cells(us4)
    s4 = p1_era(c4, "early", ["PPPPPP"], make_means(c4))["S"]
    check(s4["viol"] == 1 and near(s4["rows"][3]["rr_n365"], 6.0 / (2 * 2.4)) and near(s4["q5q1"], 0.0), "one step up (Q3 -> Q4) is one violation; the rates use the pair mean 2.4")
    us5 = [_mk("PPPPPP", "early", "c%02d" % i, 5.0, Tk=float(i), blocks=_bl(n)) for i, n in zip(range(1, 11), [0, 0, 1, 1, 2, 2, 3, 3, 4, 4])]
    c5 = T.group_cells(us5)
    t5 = p1_era(c5, "early", ["PPPPPP"], make_means(c5))["T"]
    check(t5["direction"] == "up" and t5["viol"] == 0 and near(t5["q1q5"], 0.0) and [round(r["rr_n365"], 6) for r in t5["rows"]] == [0.0, 0.5, 1.0, 1.5, 2.0], "T quintiles read 'up': a rising series has no violation")
    check(p1_era(cells, "mid", ["PPPPPP"], means) is None, "no pair with the era: no quintiles")


def _t_p2(check, near) -> None:
    # the 3 x 3 fixture: candidate i has S tercile i // 3 and T tercile i % 3, one candidate in every cell; n365 = 6 - 2 s + t
    us = []
    for i in range(9):
        s_t, t_t = i // 3, i % 3
        us.append(_mk("QQQQQQ", "early", "c%d" % i, i + 1, Tk=float(t_t * 10 + i + 1), blocks=_bl(6 - 2 * s_t + t_t)))
    cells = T.group_cells(us)
    means = make_means(cells)
    p = p2_era(cells, "early", ["QQQQQQ"], means)
    check([[g["n"] for g in row] for row in p["grid"]] == [[1] * 3] * 3 and all(g["thin"] for row in p["grid"] for g in row), "every cell of the 3 x 3 grid holds one candidate (thin)")
    check(near(p["grid"][2][0]["rr_n365"], 2 / 5.0) and near(p["grid"][0][2]["rr_n365"], 8 / 5.0), "cell rates are n365 over the pair mean 5")
    check([round(e, 4) for e in p["s_eff"]] == [round(1 / 3.0, 4), round(3 / 7.0, 4), 0.5] and p["s_lt1"] == 3 and p["s_n"] == 3, "S effect inside each T tercile: 2/6 3/7 4/8, below 1 in 3 of 3")
    check([round(e, 4) for e in p["t_eff"]] == [round(8 / 6.0, 4), 1.5, 2.0] and p["t_gt1"] == 3 and p["t_n"] == 3, "T effect inside each S tercile: 8/6 6/4 4/2, above 1 in 3 of 3")
    check(near(p["mh"][("S", False)]["point"], 9.0 / 21.0) and near(p["mh"][("S", True)]["point"], 9.0 / 21.0), "Mantel-Haenszel S ratio by hand: 9 over 21")
    check(near(p["mh"][("T", False)]["point"], 1.5) and near(p["mh"][("T", True)]["point"], 18.0 / 12.0), "Mantel-Haenszel T ratio by hand: 18 over 12")
    check(p["mh"][("S", False)]["nstrata"] == 1 and p["mh"][("S", True)]["nstrata"] == 3 and p["adj_s_n"] == 3 and p["adj_s_lt1"] == 3 and p["adj_t_gt1"] == 3, "strata: pairs, and pair x the other tercile")
    # the crossing against the non-crossing: a T effect that is only the S effect in disguise vanishes after adjustment
    mv = mh_value({"A": np.array([[3.0, 3.0, 3.0]]), "B": np.array([[2.0, 2.0, 0.0, 1.0]])}, [("A", np.array([1, 1, 0], bool), np.array([0, 0, 1], bool)), ("B", np.array([1, 0, 0, 0], bool), np.array([0, 1, 1, 1], bool))])
    check(near(mv[0], 3.5 / 2.75), "Mantel-Haenszel over two strata by hand: (2 + 1.5) / (2 + .75)")
    check(near(mh_value({"A": np.array([[2.0, 4.0]])}, [("A", np.array([1, 0], bool), np.array([0, 1], bool))])[0], 0.5), "one stratum: (2 x 1 / 2) / (4 x 1 / 2) = 0.5")
    check(np.isnan(mh_value({"A": np.array([[2.0, 0.0]])}, [("A", np.array([1, 0], bool), np.array([0, 1], bool))])[0]), "an empty denominator gives nan")
    check(np.isnan(mh_value({"A": np.array([[2.0, 1.0]])}, [("A", np.array([1, 1], bool), np.array([0, 0], bool))])[0]), "a stratum without an unexposed side is skipped")
    check(stratum_ratio(np.array([[4.0, 2.0, 1.0]]), np.array([1, 0, 0], bool), np.array([0, 1, 1], bool)) == (4.0 / 1) / (3.0 / 2) and stratum_ratio(np.array([[1.0, 0.0]]), np.array([1, 0], bool), np.array([0, 1], bool)) is None, "stratum ratio per candidate; undefined without baskets")
    # rho(S, q): T constant makes q fall as S rises
    us2 = [_mk("RRRRRR", "early", "c%d" % i, i + 1, Tk=12.0) for i in range(4)]
    c2 = T.group_cells(us2)
    p2 = p2_era(c2, "early", ["RRRRRR"], make_means(c2))
    check(near(p2["rho_sq"]["RRRRRR"], -1.0), "rho(S, q) = -1 when the take is fixed")
    check(p2_era(cells, "mid", ["QQQQQQ"], means) is None, "no pair with the era")
    # block bootstrap: all baskets sit in ONE half-year, so every replicate scales every candidate by the same multiplicity
    boot = build_boot(cells, 40, 77)
    arr = boot[("QQQQQQ", "early")]["cell"]
    mult = [float(arr[r, 0]) / us[0]["n365"] for r in range(40)]
    check(arr.shape == (40, 9) and all(abs(arr[r, i] - mult[r] * us[i]["n365"]) < 1e-9 for r in range(40) for i in range(9)), "bootstrap: one block, one multiplicity for all candidates")
    b2 = build_boot(cells, 40, 77)
    b3 = build_boot(cells, 40, 78)
    check(np.array_equal(b2[("QQQQQQ", "early")]["cell"], arr) and not np.array_equal(b3[("QQQQQQ", "early")]["cell"], arr), "the bootstrap is seeded")
    pb = p2_era(cells, "early", ["QQQQQQ"], means, boot, "cell")
    bs = pb["mh"][("S", False)]["boot"]
    check(0 < bs["n"] <= 40 and near(bs["med"], 9.0 / 21.0, 1e-9) and near(bs["lo"], 9.0 / 21.0, 1e-9) and near(bs["hi"], 9.0 / 21.0, 1e-9), "with ONE block every resample that draws it has the point ratio (9/21); the others are nan and dropped; the median resample is reported")
    sm = boot_summary(np.array([1.0, 2.0, 3.0, 4.0, np.nan]), 1.5)
    check(sm["n"] == 4 and near(sm["med"], 2.5) and near(sm["above"], 0.75) and boot_summary(np.array([np.nan]), 1.0)["n"] == 0, "bootstrap summary: finite replicates, median, share above the point")


def _brute_perm(cells, era, syms, lab, perm_n):
    """An independent recomputation of the pair-stratified permutation test: the same shuffles (one block of uniform draws per pair, in pair order), the correlation of every shuffled column computed by explicit
    ranks, the Fisher z combined with weights n - 3 by an explicit loop."""
    rng = T.seeded(PERM_SEED, "p3|%s|%s" % (era, lab))
    data = []
    for sym in sorted(syms):
        us = cells[(sym, era)]
        data.append(([float(u["fields"][lab]) for u in us], [float(u["n365"]) for u in us]))
    w_tot = sum(len(x) - 3 for x, _y in data)
    obs = sum((len(x) - 3) * math.atanh(spearman_or_none(x, y)) for x, y in data) / w_tot
    perms = [np.argsort(rng.random((perm_n, len(x))), axis=1) for x, _y in data]
    hits = 0
    for b in range(perm_n):
        z = 0.0
        for (x, y), P in zip(data, perms):
            z += (len(x) - 3) * math.atanh(spearman_or_none([x[j] for j in P[b]], y))
        if abs(z / w_tot) >= abs(obs) - 1e-12:
            hits += 1
    return math.tanh(obs), (1.0 + hits) / (perm_n + 1.0)


def _t_p3(check, near) -> None:
    us = []
    noise = {"AAAAAA": [5, 2, 9, 0, 7, 3, 11, 1, 8, 4, 10, 6], "BBBBBB": [5, 2, 9, 0, 7, 3, 11, 1, 8, 4, 10, 6]}
    for era in ERAS:
        for sym in ("AAAAAA", "BBBBBB"):
            for i in range(12):
                off = 100 if sym == "BBBBBB" else 0
                f = {"multi_lots_factor_base_buy": float(i + off), "grid_x": float(i + off) * (1 if era == "early" else -1), "noise": float(noise[sym][i]) + (100 if sym == "BBBBBB" else 0),
                     "decay": float(i + off) if era == "early" else float(noise[sym][i] + off),
                     "late": float(noise[sym][i] + off) if era == "early" else float(i + off)}
                us.append(_mk(sym, era, "c%02d" % i, i + 1, blocks=_bl(i // 2), fields=f))
    cells = T.group_cells(us)
    means = make_means(cells)
    sy = ["AAAAAA", "BBBBBB"]
    good = scan_field(cells, "early", sy, lambda u: u["fields"]["multi_lots_factor_base_buy"], "t", 499)
    check(good["used"] == 2 and good["rho"] > 0.9 and good["p"] < 0.01, "a field that tracks n365 inside both pairs: rho high, permutation p small")
    # the pair offset alone must not make a field significant: x = pair offset + noise, y = pair offset (stratification)
    ys = {"AAAAAA": [(i * 7) % 5 for i in range(12)], "BBBBBB": [6 + (i * 7) % 5 for i in range(12)]}
    us3 = []
    for sym, off in (("AAAAAA", 0), ("BBBBBB", 50)):
        for i in range(12):
            us3.append(_mk(sym, "early", "c%02d" % i, i + 1, blocks=_bl(ys[sym][i]), fields={"x": float(off + noise[sym][i])}))
    c3 = T.group_cells(us3)
    within = [spearman_or_none([u["fields"]["x"] for u in c3[(s, "early")]], [u["n365"] for u in c3[(s, "early")]]) for s in sy]
    pooled_all = spearman_or_none([u["fields"]["x"] for s in sy for u in c3[(s, "early")]], [u["n365"] for s in sy for u in c3[(s, "early")]])
    check(all(abs(w) < 0.4 for w in within) and pooled_all > 0.6, "the fixture: weak association inside each pair, strong across the pooled candidates (the pair offset)")
    conf = scan_field(c3, "early", sy, lambda u: u["fields"]["x"], "c", 999)
    check(conf["p"] > 0.1, "permutation WITHIN the pairs: the offset between pairs does not count (p %.3f)" % conf["p"])
    pf = scan_field(cells, "early", sy, lambda u: u["fields"]["multi_lots_factor_base_buy"], "t", 99)
    check(near(pf["p"], 0.01, 1e-12), "a perfect rank correlation that no shuffle reaches: p = (1 + 0) / (99 + 1)")
    for lab in ("decay", "noise"):
        for era in ERAS:
            got = scan_field(cells, era, sy, lambda u, lab=lab: u["fields"][lab], lab, 60)
            brute = _brute_perm(cells, era, sy, lab, 60)
            check(near(got["p"], brute[1], 1e-12) and near(got["rho"], brute[0], 1e-9), "permutation p of %s in %s equals an explicit recomputation with the same shuffles (%.4f)" % (lab, era, got["p"]))
    cst = scan_field(cells, "early", sy, lambda u: 1.0, "k", 99)
    check(cst["rho"] is None and cst["p"] is None and cst["used"] == 0, "a constant field has no rho and no p")
    check(perm_p([], T.seeded(1, "e"), 10) == (None, None), "no usable pair: (None, None)")
    # field definitions and the scan across the two directions
    from_t509 = fresh_fields()
    fu = [_mk("A", "early", "a", 1, fields=dict((f, 2.0) for f in from_t509)), _mk("A", "early", "b", 2, fields=dict((f, 3.0) for f in from_t509))]
    fu[0]["fields"]["mult_stop_base_buy"] = 0.0
    fd = field_defs(fu, from_t509)
    kinds = dict((d["label"], d["kind"]) for d in fd)
    check(len(fd) == 18 and sum(1 for d in fd if d["kind"] == "side") == 12 and not any(d["label"].startswith(("grid_step_base_pips", "take_proffit_base_pips")) for d in fd), "18 fields: 12 per side and 6 aggregates, S and T members left out")
    check(kinds["mult_stop_base_mean"] == "arith" and kinds["multi_lots_factor_base_mean"] == "geo" and kinds["grid_level2_start_base_mean"] == "geo", "aggregate kind: arithmetic when a value is not strictly positive in the corpus")
    g = dict((d["label"], d) for d in fd)
    uu = _mk("A", "early", "x", 1, fields=dict((f, 1.0) for f in from_t509))
    uu["fields"]["multi_lots_factor_base_buy"], uu["fields"]["multi_lots_factor_base_sell"] = 2.0, 8.0
    uu["fields"]["mult_stop_base_buy"], uu["fields"]["mult_stop_base_sell"] = 2.0, 8.0
    check(near(g["multi_lots_factor_base_mean"]["get"](uu), 4.0) and near(g["mult_stop_base_mean"]["get"](uu), 5.0), "geometric mean sqrt(2 x 8) = 4; arithmetic mean (2 + 8) / 2 = 5")
    uu["fields"]["multi_lots_factor_base_sell"] = None
    check(g["multi_lots_factor_base_mean"]["get"](uu) is None, "a missing side gives no aggregate")
    defs = [{"label": "multi_lots_factor_base_buy", "kind": "side", "get": lambda u: u["fields"]["multi_lots_factor_base_buy"]},
            {"label": "grid_x", "kind": "side", "get": lambda u: u["fields"]["grid_x"]},
            {"label": "noise", "kind": "side", "get": lambda u: u["fields"]["noise"]},
            {"label": "decay", "kind": "side", "get": lambda u: u["fields"]["decay"]},
            {"label": "late", "kind": "side", "get": lambda u: u["fields"]["late"]}]
    p3 = p3_scan(cells, sy, defs, means, 499)
    check(p3["family"] == {"all": 5, "side": 5, "agg": 0} and p3["perm_n"] == 499, "family sizes")
    check(sorted(p3["dirs"]["early>mid"]["all"]["holm"]) == ["decay", "grid_x", "multi_lots_factor_base_buy"], "Holm in the train era: the three strong fields, not the noise field")
    check(sorted(p3["dirs"]["mid>early"]["all"]["holm"]) == ["grid_x", "late", "multi_lots_factor_base_buy"], "Holm in the other train era: a strong NEGATIVE rho counts (two-sided), a weak one does not")
    check(p3["dirs"]["mid>early"]["all"]["surv"] == ["multi_lots_factor_base_buy"] and "late" not in p3["dirs"]["early>mid"]["all"]["surv"], "a field strong only in the OTHER era is not a survivor (no Holm significance in the train era)")
    check(p3["dirs"]["early>mid"]["all"]["surv"] == ["multi_lots_factor_base_buy"], "survivor needs the SAME sign and raw p < 0.05 in the other era: the field that flips sign and the field that fades (same sign, p 0.09) do not survive")
    dk = p3["scan"]["mid"]["decay"]
    check(dk["rho"] > 0 and 0.05 < dk["p"] < 0.2, "the fading field keeps its sign in the other era with p %.3f" % dk["p"])
    check(p3["dirs"]["mid>early"]["all"]["surv"] == ["multi_lots_factor_base_buy"] and p3["union"] == ["multi_lots_factor_base_buy"], "both directions agree; the union")
    check(p3["lot"] == ["multi_lots_factor_base_buy"] and "multi_lots_factor_base_buy" in p3["shapes"], "a lot-factor survivor is named, with its tercile shape")
    sh = p3["shapes"]["multi_lots_factor_base_buy"]["early"]
    check(sh["top"] is not None and sh["ratio"] > 1.5, "tercile contrast: the top tercile has the higher rate")
    nz = p3["scan"]["early"]["noise"]
    check(nz["p"] > 0.05, "the noise field is not significant (p %.3f)" % nz["p"])
    pr = _prep_pair([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
    check(pr is None, "a pair of 3 candidates cannot be tested")
    check(quiet_check([1.0, 2.0, 3.0, 4.0, 5.0], [1.0, 2.0, 3.0, 4.0, 5.0], "t")["allowed"] is True, "the rank pre-check is quiet and returns the record")


def _t_p4p5(check, near) -> None:
    def pair_units(sym, era, fn):
        return [_mk(sym, era, "c%02d" % i, i, blocks=_bl(fn(i)["n365"]), yearly=fn(i)["yearly"], floor=fn(i)["floor"], life_p95=fn(i)["p95"], stuck=float(fn(i)["stuck"])) for i in range(1, 21)]
    # early: yearly rises with the index, n365 mixed; mid: yearly tracks it exactly, n365 reversed
    ea = pair_units("PPPPPP", "early", lambda i: {"n365": (i * 3) % 4, "yearly": 0.01 * i, "floor": 100.0 + i, "p95": 10.0 + i, "stuck": i})
    mi = pair_units("PPPPPP", "mid", lambda i: {"n365": 4 - (i * 3) % 4 if (i * 3) % 4 else 0, "yearly": 0.01 * i + (0.0001 if i % 2 else -0.0001), "floor": 100.0 + 2 * i, "p95": 10.0 + i, "stuck": i})
    for u in mi:
        u["stuck"] = float(u["stuck"])
    cells = T.group_cells(ea + mi)
    r = p4_direction(cells, ["PPPPPP"], "early", "mid", True)
    y = r["yearly"]["PPPPPP"]
    check(y["n"] == 5 and y["rho"] > 0.8 and y["allowed"] is True and y["const"] is False, "R1 passers are c16..c20 (S >= 15.25): yearly ratio transfers, ranking allowed")
    check(r["floor"]["PPPPPP"]["n"] == 5, "five passers measured")
    check(near(r["floor"]["PPPPPP"]["spread"], 2.0, 1e-9) and near(p4_direction(cells, ["PPPPPP"], "mid", "early", True)["floor"]["PPPPPP"]["spread"], 4.0, 1e-9), "the spread is that of the SELECTION era (a = first era): 2 early, 4 mid")
    cl = p4_direction(cells, ["PPPPPP"], "early", "mid", False)
    check(cl["yearly"]["PPPPPP"]["n"] == 20, "the whole cell for reference")
    sm = p4_summary(r)
    check(sm["yearly"] == {"n_le": 0, "n_dec": 1, "n_notrank": 0, "n_const": 0, "n_le_nonconst": 0, "pairs": 1}, "summary of an allowed metric: no pair at rho <= 0.4")
    # a constant metric: rank_signal reads rho 0, the record is flagged const and counted in n_le but not in n_le_nonconst
    for u in mi:
        u["life_p95"] = 7.0
    cells2 = T.group_cells(ea + mi)
    r2 = p4_direction(cells2, ["PPPPPP"], "early", "mid", True)
    s2 = p4_summary(r2)["life_p95"]
    check(r2["life_p95"]["PPPPPP"]["const"] is True and s2["n_le"] == 1 and s2["n_le_nonconst"] == 0 and s2["n_notrank"] == 1 and s2["n_const"] == 1, "a constant column: rho 0 (<= 0.4), flagged as constant, ranking not allowed")
    # reversed order: antisignal
    for u in mi:
        u["yearly"] = -u["yearly"]
    r3 = p4_direction(T.group_cells(ea + mi), ["PPPPPP"], "early", "mid", True)
    check(r3["yearly"]["PPPPPP"]["rho"] < -0.8 and p4_summary(r3)["yearly"]["n_le"] == 1, "an anti-signal is counted among the pairs with rho <= 0.4")
    # one passer missing on the judging era: the pairing is by name on the TRAIN cell's passers
    cut = [u for u in mi if u["name"] != "c20"]
    r4 = p4_direction(T.group_cells(ea + cut), ["PPPPPP"], "early", "mid", True)
    check(r4["floor"]["PPPPPP"]["n"] == 4, "the same candidates only: a passer without a judging document is left out")
    # P5: distinct n365, stuck reversed, p95 the same, two pairs
    us = []
    for sym in ("AAAAAA", "BBBBBB"):
        for era in ERAS:
            for i in range(8):
                us.append(_mk(sym, era, "c%d" % i, i + 1, blocks=_bl(i), life_p95=float(10 + i), share90=float((i * 5) % 8) if era == "early" else float((i * 3 + 2) % 8)))
                us[-1]["stuck"] = float(i) if era == "early" else float(7 - i)
    cl5 = T.group_cells(us)
    p5 = p5_anatomy(cl5, ["AAAAAA", "BBBBBB"])
    check(p5["pairs"] == ["AAAAAA", "BBBBBB"] and p5["flag"]["rho"] > 0.999 and near(p5["flag"]["lift"], 8.0), "flag: one hang-free candidate in both eras, phi 1, lift 1 over (1 x 1 / 8) per pair = 8")
    check(p5["n365"]["rho"] > 0.999 and near(p5["n365"]["lift"], 2.0), "n365 identical in both eras: rho 1, 'better half on the other era' lift 4 / 2 = 2")
    check(p5["stuck"]["rho"] < -0.999 and near(p5["stuck"]["lift"], 0.0), "stuck days reversed: rho -1, lift 0")
    check(p5["life_p95"]["rho"] > 0.999 and p5["share90"]["rho"] is not None and abs(p5["share90"]["rho"]) < 0.999, "p95 identical, the scrambled share is not")
    check(p5_anatomy(T.group_cells(us), ["AAAAAA", "ZZZZZZ"])["pairs"] == ["AAAAAA"], "only pairs with both eras")
    tie = [_mk("TTTTTT", era, "c%d" % i, i + 1, blocks=_bl(n)) for era in ERAS for i, n in enumerate([1, 2, 2, 3])]
    pt = p5_anatomy(T.group_cells(tie), ["TTTTTT"])
    check(near(pt["n365"]["lift"], 3.0 / (3 * 3 / 4.0)), "'better half' is at or BELOW the median: ties at the median count, lift 3 / (3 x 3 / 4)")
    tie2 = [_mk("TTTTTT", "early", "c%d" % i, i + 1, blocks=_bl(n)) for i, n in enumerate([1, 2, 2, 3])] + [_mk("TTTTTT", "mid", "c%d" % i, i + 1, blocks=_bl(n)) for i, n in enumerate([1, 2, 2])]
    pt2 = p5_anatomy(T.group_cells(tie2), ["TTTTTT"])
    check(pt2["n365"]["per_pair"]["TTTTTT"][1] == 3 and pt2["flag"]["per_pair"]["TTTTTT"][1] == 3, "only candidates with a document in BOTH eras are compared")


def _t_p6(check, near) -> None:
    def row(sym, era, name, tw, pa, p15=None, S_tw=13.0, S_pa=10.0, arm="w13"):
        return {"sym": sym, "era": era, "name": name, "arm": arm, "twin": {"n365": tw, "S": S_tw}, "parent": None if pa is None else {"n365": pa, "S": S_pa}, "p15": None if p15 is None else {"n365": p15, "S": S_pa}}
    rows = [row("AAAAAA", "early", "w13_1", 2, 4), row("AAAAAA", "early", "w13_2", 1, 2), row("AAAAAA", "early", "w13_3", 3, 2), row("AAAAAA", "mid", "w13_4", 1, 4),
            row("AAAAAA", "mid", "w13_5", 5, None), row("BBBBBB", "early", "w13_6", 9, 9), row("AAAAAA", "early", "q70_7", 99, 1, arm="q70")]
    pa = p6_paired(rows, ["AAAAAA"])
    check(pa["tw"] == 7 and pa["par"] == 12 and near(pa["ratio"], 7 / 12.0), "pooled ratio = sum of the twins' counts over the sum of the parents' counts (7 / 12), the other arm and other leg left out")
    cell_ratios = [c["tw"] / float(c["par"]) for c in pa["cells"].values()]
    check(len(pa["cells"]) == 2 and abs(sum(cell_ratios) / 2 - 7 / 12.0) > 0.05, "the pooled ratio is NOT the mean of the cell ratios (6/8 and 1/4)")
    check(pa["orphans"] == [("AAAAAA", "mid", "w13_5")] and pa["n"] == 4, "a twin without a parent is listed and left out of the sums")
    check(near(pa["slope"], math.log(7 / 12.0) / math.log2(1.3)), "slope = ln(ratio) / log2(1.3)")
    check(near(pa["dose"], math.log2(1.3)) and near(pa["slope_real"], math.log(7 / 12.0) / math.log2(1.3)), "realised dose = mean log2 of the step ratio")
    pl = p6_paired(rows, None)
    check(pl["tw"] == 16 and pl["par"] == 21, "all legs: the early-only leg joins")
    rows2 = [row("AAAAAA", "early", "w13_1", 2, 4, p15=8)]
    pp = p6_paired(rows2, ["AAAAAA"], basis="p15")
    check(pp["par"] == 8 and p6_paired(rows2, ["AAAAAA"])["par"] == 4, "basis p15 uses the ceiling-15 re-run where one exists")
    check(p15_identity(rows2) == (1, 1) and p15_identity([row("AAAAAA", "early", "w13_1", 2, 4, p15=4), row("AAAAAA", "early", "w13_2", 2, None, p15=4)]) == (1, 0), "p15 identity: rows with both documents, and how many differ in n365")
    pq = p6_paired(rows, ["AAAAAA"], arm="q70")
    check(pq["tw"] == 99 and pq["par"] == 1, "the arm is selectable")
    check(p6_paired([], ["AAAAAA"])["ratio"] is None and p6_paired([row("AAAAAA", "early", "w13_1", 0, 0)], None)["slope"] is None, "no parents counts: no ratio")
    check(p6_paired([row("AAAAAA", "early", "w13_1", 0, 4)], None)["slope"] is None, "a twin count of 0: ln undefined, no slope")
    # Poisson: one stratum, counts 40 and 20 at x = 0 and 1: beta = ln 0.5
    Y = np.array([[40.0, 20.0], [10.0, 40.0]])
    x = np.array([0.0, 1.0])
    b = poisson_beta(Y, x, [np.array([0, 1])])
    check(near(b[0], math.log(0.5), 1e-8) and near(b[1], math.log(4.0), 1e-8), "conditional Poisson slope of two points: ln(20/40) and ln(40/10)")
    Y2 = np.array([[40.0, 20.0, 400.0, 200.0, 5.0, 9.0]])
    x2 = np.array([0.0, 1.0, 0.0, 1.0, 1.0, 1.0])
    b2 = poisson_beta(Y2, x2, [np.array([0, 1]), np.array([2, 3]), np.array([4, 5])])
    check(near(b2[0], math.log(0.5), 1e-8), "the intercept per stratum does not matter and a stratum with constant x adds nothing")
    Y3 = np.array([[30.0, 10.0, 12.0, 8.0, 9.0, 3.0]])
    x3 = np.array([0.0, 1.0, 2.0, 0.0, 1.0, 2.0])
    b3 = poisson_beta(Y3, x3, [np.array([0, 1, 2]), np.array([3, 4, 5])])[0]
    # score equation by hand: sum of y x = sum over strata of N * (sum p x)
    def score(beta):
        tot = 0.0
        for idx in ([0, 1, 2], [3, 4, 5]):
            w = np.exp(beta * x3[idx])
            p = w / w.sum()
            tot += Y3[0, idx] @ x3[idx] - Y3[0, idx].sum() * (p @ x3[idx])
        return tot
    check(abs(score(b3)) < 1e-8 and b3 < 0, "the Newton solution solves the score equation of two strata with three points")
    check(np.isnan(poisson_beta(np.array([[3.0, 4.0]]), np.array([1.0, 1.0]), [np.array([0, 1])])[0]), "no variation in x: not identified (nan)")
    check(np.isnan(poisson_beta(np.array([[0.0, 10.0]]), x, [np.array([0, 1])])[0]), "all the counts at one end: the slope diverges (nan)")
    check(np.isnan(poisson_beta(np.array([[1.0, 3.0e7]]), x, [np.array([0, 1])])[0]) and near(poisson_beta(np.array([[1.0, 3.0e5]]), x, [np.array([0, 1])])[0], math.log(3.0e5), 1e-6), "a slope beyond 15 per doubling is not reported (3e7 against 1 is nan, 3e5 against 1 is ln 3e5)")
    us = [_mk("AAAAAA", "early", "c1", 1.0, blocks=_bl(40)), _mk("AAAAAA", "early", "c2", 2.0, blocks=_bl(20))]
    cr = p6_cross(T.group_cells(us), ["AAAAAA"])
    check(near(cr["beta"], math.log(0.5), 1e-8) and cr["strata"] == 1 and cr["boot"] is None, "cross-section on log2(S): the slope per doubling")
    check(p6_cross({}, ["AAAAAA"])["beta"] is None, "no cells, no slope")
    check(near(p6_compare({"slope": -0.5}, {"beta": -0.25})["ratio"], 2.0) and p6_compare({"slope": -0.5}, {"beta": 0.0})["ratio"] is None and p6_compare({"slope": None}, {"beta": -1.0})["ratio"] is None, "ratio of slopes, guarded")


def _t_p7(check, near) -> None:
    # fixture ONE: a single pair carries the whole excess
    cells = T.group_cells(_fx_one())
    sy = ["AAAAAA", "BBBBBB", "CCCCCC"]
    mk = r1_masks(cells, sy, "early", "mid")
    check(mk["AAAAAA"] == [i >= 15 for i in range(20)], "R1 q75 passers are c16..c20 (S >= 15.25), inclusive threshold, outcome era's cell")
    d = p7_direction(cells, sy, "early", "mid")
    pa = d["parts"]["AAAAAA"]
    check(d["sets"]["within2"] == [("AAAAAA", "2011H1"), ("BBBBBB", "2011H1")] and d["sets"]["global2"] == d["sets"]["within2"], "fixture ONE: A carries an excess of 3.75, B and C of 0 (ties by key)")
    check(pa["k"] == 5 and pa["kh"] == 5 and pa["K"] == 5 and near(pa["base"], 0.25) and near(pa["expected"], 1.25) and near(pa["excess"], 3.75), "pair A: 5 passers, 5 hang-free, base 5 / 20, expected 1.25, excess 3.75")
    check(near(d["full"], 7.0 / 3.25), "pooled lift = (5 + 1 + 1) / (1.25 + 1 + 1)")
    hfv = [np.array([1.0 if u["n365"] == 0 else 0.0 for u in cells[(s, "mid")]]) for s in sy]
    check(near(d["full"], T.pooled_ratio([(hfv[i], np.array(mk[s])) for i, s in enumerate(sy)])), "the same figure as t612.pooled_ratio")
    check(d["top_pair"] == "AAAAAA" and near(d["share"]["AAAAAA"], 1.0) and near(d["share"]["BBBBBB"], 0.0) and near(d["excess"], 3.75), "the excess of the corpus sits in one pair: share 100 percent")
    check(near(d["loo"]["AAAAAA"], 1.0) and near(d["loo"]["BBBBBB"], 6.0 / 2.25) and near(d["loo"]["CCCCCC"], 6.0 / 2.25), "leave-one-pair-out by hand: 1.0 without A, 2.667 without B or C")
    check(near(d["no_top"], 1.0), "without the pair that contributes most the lift is 1")
    check(d["low_base"] == [] and near(d["no_low"], d["full"]), "no pair under 3 percent: nothing dropped")
    check(d["ref"] == T612_LIFT["early>mid"] and d["train"] == "early" and d["test"] == "mid", "the T-612 reference figure of this direction")
    # an empty hang-free cell (base rate 0) and a pair whose mean n365 is 0 do not break the pooled figure
    zero = [_mk("ZZZZZZ", era, "c%02d" % i, i, blocks=_bl(1)) for era in ERAS for i in range(1, 21)]
    cz = T.group_cells(_fx_one() + zero)
    dz = p7_direction(cz, sy + ["ZZZZZZ"], "early", "mid")
    check(dz["low_base"] == ["ZZZZZZ"] and near(dz["full"], d["full"]) and near(dz["no_low"], d["full"]) and dz["parts"]["ZZZZZZ"]["base"] == 0.0, "an empty hang-free cell: base 0, no lift of its own, listed as under 3 percent")
    check(needed(5, 0.0, 2.0) is None, "no hang-free count reaches a lift in a cell without hang-free candidates")
    # a base rate of 1 in 40 (2.5 percent) is dropped, 3 in 100 (3 percent) is not
    c3 = []
    for era in ERAS:
        for i in range(1, 41):
            c3.append(_mk("YYYYYY", era, "c%02d" % i, i, blocks={} if i == 40 else _bl(1)))
        for i in range(1, 101):
            c3.append(_mk("XXXXXX", era, "c%03d" % i, i, blocks={} if i in (1, 2, 3) else _bl(1)))
    d3 = p7_direction(T.group_cells(c3), ["XXXXXX", "YYYYYY"], "early", "mid")
    check(d3["low_base"] == ["YYYYYY"], "base rate 2.5 percent is under the 3 percent criterion; exactly 3 percent is not")
    # fixture BLOCKS, read-out on the early era
    fb = _fx_blocks()
    for u in fb:
        if u["era"] == "mid" and u["name"] == "c01":
            u.update(_mk("DDDDDD", "mid", "c01", 1, blocks={"2015H1": [9, 0.0]}))
    cb = T.group_cells(fb)
    db = p7_direction(cb, ["DDDDDD"], "mid", "early")
    check(near(db["full"], 3.0 / 0.9), "full lift 3 / (3 x 0.3)")
    check(db["hosting"] == {"2010H1": 5, "2011H2": 3, "2012H1": 1} and db["alt_sets"]["cal_within2"] == ["2010H1", "2011H2"] and db["alt_sets"]["cal_within5"] == ["2010H1", "2011H2", "2012H1"], "hosted baskets and the largest calendar half-years of the era")
    check(db["hosting_ep"] == {("DDDDDD", "2010H1"): 5, ("DDDDDD", "2011H2"): 3, ("DDDDDD", "2012H1"): 1} and db["alt_sets"]["ep_hosted2"] == [("DDDDDD", "2010H1"), ("DDDDDD", "2011H2")], "episode blocks (pair x half-year) by the baskets they host")
    check(set(db["ep_excess"]) == {("DDDDDD", "2010H1"), ("DDDDDD", "2011H2")} and near(db["ep_excess"][("DDDDDD", "2010H1")], 1.5) and near(db["ep_excess"][("DDDDDD", "2011H2")], 0.6) and near(sum(db["ep_excess"].values()), db["excess"]),
          "episode excess: 5 hanging candidates x 0.3 in 2010H1, 2 x 0.3 in 2011H2; it adds up to the excess 3 - 0.9")
    check(db["sets"]["within2"] == [("DDDDDD", "2010H1"), ("DDDDDD", "2011H2")] and db["sets"]["within5"] == db["sets"]["within2"] and db["sets"]["global2"] == db["sets"]["within2"], "the largest episode blocks by their share of the excess (without a two-era table the global ranking is the era's own)")
    check(near(db["no_blocks"]["within2"], 3.0 / (3 * 0.9)) and near(db["no_blocks"]["within5"], 3.0 / (3 * 0.9)) and near(db["alt_no_blocks"]["cal_within5"], 1.0), "without the two largest blocks c7 still hangs (2012H1): K = 9, lift 1.111; the calendar five remove 2012H1 as well: 1.0")
    check(near(db["alt_no_blocks"]["ep_hosted2"], 3.0 / (3 * 0.9)) and near(db["alt_no_blocks"]["cal_within2"], 3.0 / (3 * 0.9)), "one pair: hosted-ranked episode blocks and calendar half-years remove the same")
    tab = {("early", "DDDDDD", "2010H1"): 1.5, ("early", "DDDDDD", "2011H2"): 0.6, ("mid", "DDDDDD", "2015H1"): 5.0}
    dg = p7_direction(cb, ["DDDDDD"], "mid", "early", tab)
    check(dg["sets"]["global2"] == [("DDDDDD", "2010H1")] and near(dg["no_blocks"]["global2"], 3.0 / (3 * 0.7)) and dg["sets"]["within2"] == db["sets"]["within2"], "ranked across both eras the mid block (5.0) takes a place: only 2010H1 is removed here, lift 1.4286; within the era nothing changes")
    check(dg["alt_sets"]["cal_global2"] == ["2010H1"] and near(dg["alt_no_blocks"]["cal_global2"], 3.0 / (3 * 0.7)), "calendar half-years ranked across both eras by hosted baskets (the mid block hosts 9)")
    ux = [_mk("XXXXXX", "early", "a%d" % i, i + 1, blocks=_bl(1, "2011H1")) for i in range(4)] + [_mk("YYYYYY", "early", "b%d" % i, i + 1, blocks=_bl(1, "2011H1" if i < 3 else "2012H1")) for i in range(6)]
    cx = T.group_cells(ux)
    hx = hosting_ep(cx, ["XXXXXX", "YYYYYY"], "early")
    check(hx == {("XXXXXX", "2011H1"): 4, ("YYYYYY", "2011H1"): 3, ("YYYYYY", "2012H1"): 3} and hosting(cx, ["XXXXXX", "YYYYYY"], "early") == {"2011H1": 7, "2012H1": 3}, "episode blocks keep the pairs apart, calendar half-years add them")
    check(top_labels(hx, 2) == [("XXXXXX", "2011H1"), ("YYYYYY", "2011H1")] and top_labels(hosting(cx, ["XXXXXX", "YYYYYY"], "early"), 2) == ["2011H1", "2012H1"], "the two largest differ between the two granularities")
    ux0 = _mk("XXXXXX", "early", "z", 1, blocks=_bl(1, "2011H1"))
    check(hang_free_without_ep([("XXXXXX", "2011H1")])(ux0) and not hang_free_without_ep([("YYYYYY", "2011H1")])(ux0), "an episode block removal touches only its own pair")
    # ranking by hosted baskets and by the share of the excess differ: one hanger with 5 baskets in 2011H1 against three hangers with 1 basket each in 2012H1
    ur = [_mk("PPPPPP", "early", "c%02d" % i, i, blocks={1: _bl(5, "2011H1"), 2: _bl(1, "2012H1"), 3: _bl(1, "2012H1"), 4: _bl(1, "2012H1")}.get(i, {})) for i in range(1, 11)]
    cr_ = T.group_cells(ur)
    mr = r1_masks(cr_, ["PPPPPP"], "early", "early")
    exr = episode_excess(cr_, mr, ["PPPPPP"], "early")
    check(set(exr) == {("PPPPPP", "2011H1"), ("PPPPPP", "2012H1")} and near(exr[("PPPPPP", "2011H1")], 0.3) and near(exr[("PPPPPP", "2012H1")], 0.9), "episode excess = hangers x passer share (a hanging passer takes one away)")
    check(top_excess(exr, 1) == [("PPPPPP", "2012H1")] and top_labels(hosting_ep(cr_, ["PPPPPP"], "early"), 1) == [("PPPPPP", "2011H1")], "the block with the most excess is not the block that hosts the most baskets")
    check(top_excess({("P", "(none)"): 9.0, ("P", "2011H1"): 1.0, ("P", "2012H1"): 1.0}, 2) == [("P", "2011H1"), ("P", "2012H1")] and global_top_of({("early", "P", "(none)"): 9.0, ("mid", "P", "2015H1"): 2.0, ("early", "Q", "2011H1"): 1.0}, 2) == {"early": [("Q", "2011H1")], "mid": [("P", "2015H1")]},
          "the unlabelled bucket cannot be removed; ties by key; the global table is split by era")
    check(global_top_of({("early", "P", "2010H1"): 3.0, ("mid", "P", "2015H1"): 3.0, ("mid", "Q", "2016H1"): 3.0}, 2) == {"early": [("P", "2010H1")], "mid": [("P", "2015H1")]}, "ties across eras break by (era, pair, half-year)")
    dt_ = db["dating"]
    check(near(dt_["first"]["2010H1"][0], 1.5) and dt_["first"]["2010H1"][1] == 0 and near(dt_["first"]["2011H2"][0], 0.6), "FIRST-BASKET: five hanging candidates (c7 included) start in 2010H1, expected 5 x 0.3 = 1.5")
    check(near(dt_["total_first"], 2.1) and near(dt_["total_first"], db["excess"]) and near(dt_["total_all"], 2.7), "the first-basket excess adds up to the corpus excess 3 - 0.9; the all-baskets deficit is 9 baskets x 0.3")
    check(dt_["start"] == "2010H1" and near(dt_["start_share_first"], 1.5 / 2.1) and near(dt_["start_share_all"], 1.5 / 2.7), "tape-start share: 71 percent under first-basket dating, 56 percent under all-baskets dating (c7's second basket sits elsewhere)")
    check(near(dt_["ratio_all"], 0.0) and dt_["fewer"] == 3 and dt_["blocks"] == 3, "all-baskets: the passers hold none of the expected baskets, fewer in 3 of 3 half-years")
    seg = segment_reading(db)
    check("single pair DDDDDD carries 100%" in seg and "71%" in seg and "FIRST-BASKET" in seg and "56%" in seg, "the segment reading names the pair and both datings")
    st = segment_reading({"top_pair": "A", "share": {"A": 0.5}, "dating": {"start": "2010H1", "start_share_first": 0.5, "start_share_all": 0.49}})
    check("single pair A carries 50%" in st and "carries 50% of it under FIRST-BASKET" in st and "and 49% under all-baskets dating" in st, "the 50 percent boundary is inclusive for the pair and for the first-basket dating")
    st2 = segment_reading({"top_pair": "A", "share": {"A": 0.49}, "dating": {"start": "2010H1", "start_share_first": 0.49, "start_share_all": 0.5}})
    check("no single pair carries half" in st2 and "carries 49% under first-basket dating" in st2 and "and 50% under ALL-BASKETS dating" in st2, "below one half no pair carries it; the all-baskets dating at one half is named")
    seg1 = segment_reading(d)
    check("single pair AAAAAA carries 100%" in seg1, "fixture ONE: the reading names the pair")
    # a tiny fixture where the passers hold MORE than their share of the baskets
    tn = []
    for era in ERAS:
        for i, bl in zip(range(1, 5), [_bl(1, "2010H1"), _bl(1, "2010H1"), {}, _bl(1, "2010H1")]):
            tn.append(_mk("EEEEEE", era, "c%d" % i, i, blocks=bl))
    dtn = p7_direction(T.group_cells(tn), ["EEEEEE"], "mid", "early")
    x = dtn["dating"]
    check(near(x["all"]["2010H1"][0], 0.75) and x["all"]["2010H1"][1] == 1 and near(x["ratio_all"], 1.0 / 0.75), "all-baskets ratio 1 / 0.75 when the one passer hangs")
    check(near(x["total_first"], -0.25) and near(x["total_first"], dtn["excess"]) and near(x["start_share_first"], 1.0) and x["fewer"] == 0, "a negative excess adds up and no half-year has fewer baskets than expected")
    check(dtn["parts"]["EEEEEE"]["kh"] == 0 and near(dtn["parts"]["EEEEEE"]["expected"], 0.25), "no hang-free passer: lift 0 against an expectation of 0.25")
    lf, _p = lift_with_flags(T.group_cells(tn), {"EEEEEE": [False, False, False, False]}, ["EEEEEE"], "early", T.hang_free)
    check(lf is None, "no passers: nothing expected, no lift")


def _t_yaml(check, near) -> None:
    import tempfile
    txt = "\n".join(["  - id: T-001", "    title: x", "    predict_a: >", "      first line", "      second line", "", "      third para", "    other: 1",
                     "  - id: T-613", "    title: y", "    predict_1018probe: >", "      aaa Probabilities written now: P1 0.55, P2 0.50. DECISION RULES written now: if P4 holds", "      then X.", "",
                     "    note: z", "  - id: T-614", "    predict_1018probe: no"])
    check(read_task_field(txt, "T-613", "predict_1018probe") == "aaa Probabilities written now: P1 0.55, P2 0.50. DECISION RULES written now: if P4 holds then X.", "a folded field of the right task, joined by spaces")
    check(read_task_field(txt, "T-001", "predict_a") == "first line second line third para", "another task's field of the same name is never taken; a blank line inside the block is skipped")
    check(read_task_field(txt, "T-614", "predict_1018probe") == "no", "an inline value")
    check(read_task_field(txt, "T-001", "predict_1018probe") is None, "a field of a LATER task is never read for an earlier one")
    check(read_task_field(txt, "T-999", "x") is None and read_task_field(txt, "T-613", "nope") is None, "missing task or field gives None")
    fd, path = tempfile.mkstemp(suffix=".yaml", prefix="t613y_")
    os.close(fd)
    try:
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt + "\n")
        prob, rules = written_decision(path, "T-613", "predict_1018probe")
        check(prob == "Probabilities written now: P1 0.55, P2 0.50." and rules == "DECISION RULES written now: if P4 holds then X.", "the probabilities and the decision rules are cut from the field verbatim")
        check(written_decision(path, "T-001", "predict_a") == (None, None) and written_decision(path + ".none") == (None, None), "no decision rules in the field, or no file: (None, None)")
    finally:
        os.remove(path)


def _hit(items, i):
    return next(x for x in items if x["id"] == i)["hit"]


def _t_scorer(check, near) -> None:
    def p1(v1, r1, v2, r2):
        return {"early": {"S": {"viol": v1, "q5q1": r1, "viol_raw": v1, "q5q1_raw": r1}}, "mid": {"S": {"viol": v2, "q5q1": r2, "viol_raw": v2, "q5q1_raw": r2}}}
    check(_hit(score_predictions({"p1": p1(1, 0.6, 0, 0.1)}), "P1") is True, "P1: one violation and Q5/Q1 exactly 0.6 is a HIT")
    check(_hit(score_predictions({"p1": p1(2, 0.3, 0, 0.1)}), "P1") is False, "P1: two violations in one era is a MISS")
    check(_hit(score_predictions({"p1": p1(0, 0.61, 0, 0.1)}), "P1") is False, "P1: Q5/Q1 0.61 is a MISS")
    check(_hit(score_predictions({"p1": p1(0, 0.1, 0, 0.7)}), "P1") is False, "P1: BOTH eras must satisfy it")
    check(_hit(score_predictions({"p1": {"early": {"S": {"viol": 0, "q5q1": 0.1, "viol_raw": 0, "q5q1_raw": 0.1}}, "mid": None}}), "P1") is None, "P1: a missing era is NOT SCORABLE, not a MISS")
    check(_hit(score_predictions({"p1": {"early": {"S": {"viol": None, "q5q1": None, "viol_raw": None, "q5q1_raw": None}}, "mid": {"S": {"viol": 0, "q5q1": 0.1, "viol_raw": 0, "q5q1_raw": 0.1}}}}), "P1") is None, "P1: undefined Q5/Q1 is NOT SCORABLE")

    def p2(sl, sn, tg, tn_):
        return {"s_lt1": sl, "s_n": sn, "t_gt1": tg, "t_n": tn_, "mh": {("S", True): {"point": 0.5}, ("T", True): {"point": 1.5}}}
    check(_hit(score_predictions({"p2": {"early": p2(3, 3, 2, 3), "mid": p2(3, 3, 3, 3)}}), "P2") is True, "P2: 3 of 3 and 2 of 3 is a HIT")
    check(_hit(score_predictions({"p2": {"early": p2(2, 3, 3, 3), "mid": p2(3, 3, 3, 3)}}), "P2") is False, "P2: the S effect below 1 in only 2 of 3 is a MISS")
    check(_hit(score_predictions({"p2": {"early": p2(3, 3, 1, 3), "mid": p2(3, 3, 3, 3)}}), "P2") is False, "P2: the T effect above 1 in only 1 of 3 is a MISS")
    check(_hit(score_predictions({"p2": {"early": p2(2, 2, 3, 3), "mid": p2(3, 3, 3, 3)}}), "P2") is False, "P2: 2 of 2 defined strata is not 3 of 3")
    check(_hit(score_predictions({"p2": {"early": p2(3, 3, 3, 3), "mid": p2(3, 3, 2, 3)}}), "P2") is True, "P2: the second era at 2 of 3 for T is still a HIT")

    def p3(union, lot, extra=None):
        return {"union": union, "lot": lot, "dirs": dict((d, {"all": {"surv": list(union)}, "side": {"surv": list(union)}, "agg": {"surv": []}}) for d in DIRS), "family": {"all": 18, "side": 12, "agg": 6}}
    check(_hit(score_predictions({"p3": p3(["a", "b"], [])}), "P3") is True, "P3: two survivors and no lot-factor field is a HIT")
    check(_hit(score_predictions({"p3": p3(["a", "b", "c"], [])}), "P3") is False, "P3: three survivors is a MISS")
    check(_hit(score_predictions({"p3": p3(["multi_lots_factor_base_buy"], ["multi_lots_factor_base_buy"])}), "P3") is False, "P3: one survivor that is a lot-factor field is a MISS")
    check(_hit(score_predictions({"p3": p3([], [])}), "P3") is True, "P3: no survivor is a HIT")

    def p4(n):
        return {"iso_sum": dict((d, dict((m, {"n_le": n[(d, m)], "n_notrank": 7, "pairs": 7}) for m in ("yearly", "n365"))) for d in DIRS)}
    full = dict(((d, m), 5) for d in DIRS for m in ("yearly", "n365"))
    check(_hit(score_predictions({"p4": p4(full)}), "P4") is True, "P4: 5 of 7 pairs for both metrics in both directions is a HIT")
    for key in full:
        low = dict(full)
        low[key] = 4
        check(_hit(score_predictions({"p4": p4(low)}), "P4") is False, "P4: 4 pairs for %s %s is a MISS" % (key[1], key[0]))

    def p5(rho, lift=None):
        lift = lift or dict((k, 1.0 + 0.1 * i) for i, k in enumerate(rho))
        return dict((k, {"rho": rho[k], "lift": lift[k]}) for k in rho)
    base = {"flag": 0.05, "n365": 0.2, "stuck": 0.4, "life_p95": 0.35, "share90": 0.15}
    check(_hit(score_predictions({"p5": p5(base)}), "P5") is True, "P5: flag lowest, {stuck, p95} the two highest, none above 0.4 (0.4 itself allowed)")
    check(_hit(score_predictions({"p5": p5(dict(base, stuck=0.41))}), "P5") is False, "P5: a continuous rho of 0.41 is a MISS")
    check(_hit(score_predictions({"p5": p5(dict(base, share90=0.02))}), "P5") is False, "P5: another definition below the flag is a MISS")
    check(_hit(score_predictions({"p5": p5(dict(base, share90=0.05))}), "P5") is False, "P5: a tie with the flag is not 'lowest'")
    check(_hit(score_predictions({"p5": p5(dict(base, n365=0.38))}), "P5") is False, "P5: the two highest must be stuck days and p95 (n365 0.38 beats p95 0.35)")
    check(_hit(score_predictions({"p5": p5(dict(base, flag=None))}), "P5") is None, "P5: an undefined agreement is NOT SCORABLE")

    def p6(r):
        return {"ratio": r, "paired": {"slope": -0.2, "tw": 5, "par": 8}, "cross": {"beta": -0.2}, "ratio_real": r, "ratio_p15": r, "ratio_all": r}
    check(_hit(score_predictions({"p6": p6(0.5)}), "P6") is True and _hit(score_predictions({"p6": p6(2.0)}), "P6") is True, "P6: the ratio of slopes at 0.5 and at 2.0 is a HIT")
    check(_hit(score_predictions({"p6": p6(0.49)}), "P6") is False and _hit(score_predictions({"p6": p6(2.01)}), "P6") is False, "P6: 0.49 and 2.01 are MISSES")
    check(_hit(score_predictions({"p6": p6(-1.0)}), "P6") is False and _hit(score_predictions({"p6": p6(None)}), "P6") is None, "P6: slopes of opposite signs are a MISS; no ratio is NOT SCORABLE")

    def p7(nt, nb, g=2.0, q=2.0):
        return dict((d, {"no_top": nt[d], "full": 2.0, "top_pair": "X", "no_blocks": {"within2": nb[d], "global2": g}, "alt_no_blocks": {"ep_hosted2": q, "cal_within2": q}}) for d in DIRS)
    ok = dict((d, 1.5) for d in DIRS)
    okb = dict((d, 1.31) for d in DIRS)
    check(_hit(score_predictions({"p7": p7(ok, okb)}), "P7") is True, "P7: 1.5 without the top pair and 1.31 without the blocks is a HIT")
    check(_hit(score_predictions({"p7": p7(dict(ok, **{DIRS[1]: 1.49}), okb)}), "P7") is False, "P7: 1.49 without the top pair in one direction is a MISS")
    check(_hit(score_predictions({"p7": p7(ok, dict(okb, **{DIRS[0]: 1.3}))}), "P7") is False, "P7: exactly 1.3 without the blocks is not 'above 1.3'")
    check(_hit(score_predictions({"p7": p7(ok, dict(okb, **{DIRS[1]: 1.29}), g=2.0)}), "P7") is False, "P7: the primary reading is the within-era ranking (the global one is only an alternative)")
    alts = next(x for x in score_predictions({"p7": p7(ok, dict(okb, **{DIRS[1]: 1.29}), g=2.0)}) if x["id"] == "P7")["alts"]
    check(any("global" in a and "HIT" in a for a in alts), "P7: the global ranking is printed beside it")
    its = score_predictions({})
    check(len(its) == 7 and all(x["hit"] is None for x in its), "an empty corpus scores nothing: seven NOT SCORABLE")
    check(any("NOT A SCORE" in a or "fewer than the seven" in a for x in score_predictions({"scorable": False}) for a in x["alts"]), "a corpus without the seven pairs says it is not a score")
    # the decision rules applied to the scores
    rp = rules_applied(score_predictions({"p4": p4(full)}), {"p1": None, "p7": {}})
    check("stage 3 is NOT designed" in rp[0] and "no plateau threshold" in rp[1], "rule 1 fires on P4 HIT; rule 2 states that no plateau threshold was written")
    rp2 = rules_applied(score_predictions({"p2": {"early": p2(2, 3, 3, 3), "mid": p2(3, 3, 3, 3)}}), {"p1": None, "p7": {}})
    check("w16t arm" in rp2[2] and "drops" in rp2[2], "rule 3 fires on P2 MISS")
    rp3 = rules_applied(score_predictions({"p7": p7(ok, dict(okb, **{DIRS[0]: 1.0}))}), {"p1": None, "p7": {DIRS[0]: {"low_base": ["USDJPY"]}, DIRS[1]: {"low_base": []}}})
    check("segment effect" in rp3[3] and "USDJPY" in rp3[3], "rule 4 fires on P7 MISS and lists the low-base pairs")


def _fx_smoke() -> tuple:
    """Two pairs x two eras x 24 candidates with all 16 draw fields, hang baskets in the windows' half-years and a few lever twins: enough for every analysis path to run."""
    fl = fresh_fields()
    units = []
    for si, sym in enumerate(("AAAAAA", "BBBBBB")):
        for era in ERAS:
            labs = ["2011H1", "2012H2", "2013H1"] if era == "early" else ["2016H1", "2018H2", "2020H1"]
            for i in range(24):
                S = 1 + i
                Tk = 3 + (i * 7 + si * 5) % 24
                n = max(0, 3 - (i * 3) // 24 + (1 if (i * 5 + si) % 4 == 0 else 0)) if i % 3 else 0
                bl = {}
                if n:
                    bl = {labs[i % 3]: [n, 50.0 * n]}
                f = dict((name, float(1 + (i * (k + 3) + si) % 11)) for k, name in enumerate(fl))
                units.append(_mk(sym, era, "c%02d" % i, S, Tk=Tk, blocks=bl, fields=f, life_med=float(5 + i), life_p95=float(30 + 3 * i), n30=i % 5, n90=i % 3, n_cyc=12 + i % 4,
                                 share90=(i % 3) / float(12 + i % 4), income=float(10 + i), closed=float(8 + i), endmark=2.0, floor=float(100 + 5 * i), yearly=0.05 + 0.002 * i, trades=100 + i))
    corpus = {"units": units, "cells": T.group_cells(units), "info": {}, "refused": [("AAAAAA_f_deadbeef_2010-05-20_2014-12-01", "a refused document")], "entries": []}
    rows = []
    for i in range(6):
        rows.append({"sym": "AAAAAA" if i < 4 else "BBBBBB", "era": "early" if i % 2 else "mid", "name": "w13_%08x" % i, "arm": "w13", "twin": {"n365": 1 + i % 3, "S": 13.0},
                     "parent": {"n365": 2 + i % 2, "S": 10.0} if i != 5 else None, "p15": None})
    return corpus, {"pairs": rows, "missing": [("AAAAAA", "early", "w13_missing")]}


def _t_smoke(check, near) -> None:
    corpus, twins = _fx_smoke()
    R = analyse(corpus, twins, n_boot=30, perm_n=60, log=lambda *_a: None)
    check(R["both"] == ["AAAAAA", "BBBBBB"] and R["eo"] == [] and R["scorable"] is False, "two two-era pairs: pooled figures use them, the corpus is not scorable")
    check(R["p1"]["early"]["S"]["rows"][0]["n"] == 10 and R["p3"]["family"]["all"] == 18, "quintiles of 2 x 24 candidates (4 or 5 per pair); the scan family is 18")
    items = score_predictions(R)
    check(len(items) == 7, "seven items are scored on any corpus")
    text = render(R, corpus, twins, items, argv_text="--run --syms AAAAAA,BBBBBB", when="01.01.2026 00:00", entries=96)
    check(text.splitlines()[0].startswith("T-613 STAGE 0") and text.splitlines()[1].startswith("ПРОИСХОЖДЕНИЕ: written 01.01.2026 00:00"), "the title and the PROISKHOZHDENIE line open the report")
    for needle in ("P1 DOSE-RESPONSE", "P2 SEPARATE S FROM T FROM q", "P3 DRAW-FIELD SCAN", "P4 RANK PRE-CHECK", "P5 OBJECTIVE ANATOMY", "P6 PAIRED VERSUS CROSS-SECTION", "P7 WHERE THE EXCESS SITS",
                   "SCORES of predict_1018probe", "SHARE OF THE EXCESS IN THE TAPE-START HALF-YEAR", "FIRST-BASKET", "ALL-BASKETS", "median resample", "NOT A SCORE", "not an interval for the point value",
                   "0 BY CONSTRUCTION", "ГРАНИЦА КОРПУСА", "WHICH EFFECT SURVIVES THE OTHER", "need@1.5", "DECISION RULES"):
        check(needle in text, "the report carries %r" % needle)
    check("RULE SHAPES" in text or "no rule shape" in text, "the scan prints the shapes of its survivors or says there are none")
    bad = sorted(set(c for c in text if ord(c) > 127 and not 0x400 <= ord(c) < 0x500))
    check(not bad, "no non-ASCII glyph but Cyrillic letters in the report: %r" % bad)
    check(all(chr(c) not in text for c in (0x2212, 0xd7, 0x2248, 0x2264, 0x2265, 0xb1)), "no typographic minus, multiplication sign, approx, le, ge or plus-minus")
    check(not [ln for ln in text.splitlines() if "nan" in ln.split() or "NaN" in ln], "no bare nan in the report")
    check(not re.search("[0-9]\\s*[" + chr(0x2010) + "-" + chr(0x2015) + "]\\s*[0-9]", text), "no typographic dash between digits")


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def near(a, b, tol=1e-9):
        return a is not None and abs(a - b) <= tol
    t0 = time.time()
    for fn in (_t_pure, _t_extract, _t_groups, _t_p2, _t_p3, _t_p4p5, _t_p6, _t_p7, _t_yaml, _t_scorer, _t_smoke):
        try:
            fn(check, near)
        except Exception as e:                                           # noqa: BLE001 - a crash of a test group is a failed check, named
            import traceback
            bad.append("%s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t613_probe self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t613_probe: OK (%.1f s: bins and ties, Fisher pooling, Holm at its boundaries, relative rates with a zero-mean pair, the extraction of a synthetic document by hand (lifetime quantiles, first basket, closed profit "
          "in the window, fields), the extras cache stamps, twins with and without parents, the cost block as a difference split in closed profit and end mark, quintiles and terciles, the 3 x 3 table and Mantel-Haenszel by hand, "
          "the within-pair permutation test against a pair offset, the Poisson slope by its score equation, the paired ratio of sums, the pair that carries the whole lift, leave-one-pair-out, the blocks and both datings by hand, "
          "the written decision rules read from a registry text, the scorer at every boundary, an end-to-end report on a synthetic corpus)" % (time.time() - t0))
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    syms = tuple(x for x in a.syms.split(",") if x)
    if a.self_test:
        return self_test()
    if a.status:
        status(syms)
        return 0
    if a.run:
        return run(syms, write=a.write, n_boot=a.boot, perm_n=a.perm, argv_text=" ".join(["--run", "--syms", a.syms] + (["--write", a.write] if a.write else [])))
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
