#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric) through scripts/t613_stage1.py paired_lines, not from cards, so scripts/verdict_table.py cannot take them; each one is PAIRED (an arm against its parent / the w16 comparator on the SAME window), DECOMPOSED (closed profit and end mark apart, floor apart) and carries a trades column
"""T-616 S1g: THE ONE-SIDE STEP EXPERIMENT - the plan emitter, lint, judged mini-run, launcher and scorer of predictions (24)-(27) of predict_1024side.

The experiment is designed in docs/tasks.yaml T-616 (accept (1), predict_1024side with its decision rules, WRITTEN 09:43 24.10 BEFORE any run; neither is edited here).
This module IMPORTS scripts/t613_stage1.py (the model: plan lint, arm formulas, units and their cache, the launcher with its memory-sized fleet, the paired tables) and scripts/t613_variants.py (the memory gate,
the mini-run flow, the statistics helpers) and edits nothing of them.  It starts no engine locally; the only machine it talks to is the farm, through t614's own SshFarm and the study dispatch of the ours path,
and only in --mini and --launch.

DEFINITIONS (fixed before any S1g outcome existed)
  UNIT       one (pair, era, f_ parent) of the 8 seed-1004 candidates per pair (logs/t509/levp_<SYM>.json parent_of) - 7 pairs x 8 parents x 2 eras = 112 units - or one (pair, era) of a champion.
  STEP ARMS  hs16 = the BASE step x1.6 on the HANGING side of the unit only, ls16 = the same factor on the OTHER side only; take, tiers, lots and ceilings are held.  The scaled value is the formula of S1b w16
             (t613_stage1.scaled: max(2, int(round(v x 1.6))) over the candidate's own config = champion card config + the parent's draw patch), so hs16 and ls16 TOGETHER are exactly w16 (both sides x1.6): the
             union of their scaled fields is checked against the w16 formula by the lint.  Names hs16_<hex>, ls16_<hex> (the hex of the f_ parent), sub s1g, adaptive route (static False, driver per_side).
  THE HANGING-SIDE RULE (written, structural, NO name list)  the stuck days of a unit's PARENT document (logs/t485_hist/pool/<SYM>_f_<hex>_<window>.json.gz; for a champion its own noop document of the era) are
             summed per direction of its cycles_raw: stuck days of a cycle = max(0, lifetime_hours/24 - 180), open cycles at their age at the tape end, direction 1 = buy, -1 = sell (any other direction value is refused).
             The HANGING side is the direction with the LARGER sum.  When both sums are zero, or the two are equal, the unit has no hanging side: it is EXCLUDED (both arms), COUNTED and reported with the buy / sell
             split of the hanging side of the units that remain.  A unit whose arm cannot be built (the side has no step field, the scaled step equals the old one, validate() refuses the config) is excluded the same way.
  CHAMPIONS  S1g also runs the 7 champions: history cells (sub s1gc, farm path, the parent is the S1d noop of the cell, the w16 comparator is the S1d st160) and OUR tape (catalog run_catalog/T616_ONESIDE/<SYM>
             through the farm job server exactly as t613_stage1.cmd_ours_farm does; the champion control rides in the same batch).  The hanging side of a champion on OUR tape is read from its own ours-tape champion
             card by the SAME rule.  FINDING OF THE BUILDER (24.10): on our tape all seven champions carry ZERO stuck days on both sides, so the written rule excludes all seven legs and the plan champs_ours holds no
             leg.  The plan champs_ours_alt (catalog run_catalog/T616_ONESIDE_ALT) is NOT the written rule: it takes the hanging side of a champion from its own two history noop documents summed; it exists so that the
             ours machinery can be judged (the mini-run) and so that the duty session has the option; it is a decision for the duty session, not a default.
  BASKET     a cycle of 365 days or more (an open cycle counts at its age at the tape end); STUCK DAYS = days beyond day 180 (t612 / t594 definitions, through t613_probe.extras_of).
  PAIRED     an arm against its parent AND against the w16 document of the SAME unit: won / lost / tied by the yearly ratio with the project's tie band; income only ever as a DIFFERENCE split into closed profit and
             end mark; the floor is the piggy-bank floor of t508 (a positive ratio, never a ratio across negative medians); a trades column is in every table.
  TWO READINGS  (24), (25) and (26) name 'w16 (17.3 percent)' or 'what w16 loses on the same units': the written bar uses the number of the text, the same item is also read against w16 on the SAME units.
             When the two readings give different words the item is SPLIT and both are printed; the builder does not pick one.
  SEGMENTS   every item is decomposed: leave-one-pair-out (the bar applied to every leave-out), the era split, the buy / sell split of the hanging side, the tape-start half-year share of the baskets and of the
             reduction, and the few pair x era x half-year blocks that carry the reduction.

THE SPLICE (found by the mini-run of 24.10).  On the history path the two sides of a run are separate engines (driver per_side): the real hs16 run of the mini-run equals, cycle for cycle, curve for curve and
number for number (income, floor, yearly ratio, trades), the recombination 'the w16 document on the hanging side + the parent document on the other side' (scripts/t599_side_split.recombine).  So hs16 and ls16 can be
read from the documents that exist, at zero engine time: --splice scores predictions (24)-(27) that way and compares every spliced document with whatever S1g farm document exists.  The plan cands_sample (28 jobs, one
unit with the largest hang per pair and era) widens that check on the farm; the full plan cands (218 jobs) turns the splice into a measurement.  On OUR tape the driver is interleaved and the recombination is NOT equal
to the real run (mini-run, O1 / O2): the ours legs need the farm.

COMMANDS
    python -X utf8 scripts/t616_oneside.py --self-test
    python -X utf8 scripts/t616_oneside.py --plan cands|cands_sample|champs_hist|champs_ours|champs_ours_alt [--write logs/t616/plan_<name>.json]
    python -X utf8 scripts/t616_oneside.py --check-plan logs/t616/plan_<name>.json
    python -X utf8 scripts/t616_oneside.py --mini [--dry] [--wait-hours H]    # the judged mini-run: five jobs ONE AT A TIME, each started only with MemAvailable >= 70 GB; writes docs/reports/T616_oneside_mini.txt
    python -X utf8 scripts/t616_oneside.py --launch PLAN [--stage N] [--era early|mid] [--dry] [--min-gb 70] [--wait-hours 0]    # the duty session's; refuses unless t614 --check-code exits 0
    python -X utf8 scripts/t616_oneside.py --progress
    python -X utf8 scripts/t616_oneside.py --score [--no-money] [--write PATH]    # predictions (24)-(27) HIT / MISS by their text, the paired tables, the segments
    python -X utf8 scripts/t616_oneside.py --splice [--no-money] [--write PATH]   # the same on the SPLICED units (zero engine time), with the splice check against the farm documents that exist

THE MINI-RUN HAS FIVE JOBS: H1 hs16 and H2 ls16 of ONE early unit (farm history path), O0 the champion control, O1 hs16 and O2 ls16 of ONE ours leg of the alt plan (the written ours plan holds no leg).  The champion
control O0 is the fifth job because the T613_S1D cards (the w16 comparator of the ours path) are five days old: O0 must reproduce the T613_S1D champion card cycle for cycle, else the core moved and those cards are not a comparator.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): plans, lint, launcher, units, paired tables
import t613_variants as V                         # noqa: E402 - the memory gate, the mini flow and the statistics helpers (never edited)
T = S1.T                                          # noqa: E402 - t612 helpers: tie_verdict, own_blocks, window_labels, read_doc
T14 = S1.T14                                      # noqa: E402 - the farm path
W = S1.W                                          # noqa: E402
P0 = S1.P0                                        # noqa: E402 - extras_of

PROV = S1.PROV
BORDER = "ГРАНИЦА КОРПУСА"                        # the typed caveat words (CLAUDE.md: a caveat is a DEBT with an owning task id, or this)
OWNER = "T-616"
SIDES = ("buy", "sell")
ARMS = ("hs16", "ls16")
K_ONE = S1.K_W16                                  # the factor of both arms and of the w16 comparator
SUB_C, SUB_H = "s1g", "s1gc"
KIND_C, KIND_H = "s1g", "s1gc"
KIND_O = "s1g_ours"
PLAN_NAMES = ("cands", "cands_sample", "champs_hist", "champs_ours", "champs_ours_alt")
STUDY = "t616_oneside"
LOG_DIR = os.path.join(ROOT, "logs", "t616")
PLAN_PATH = os.path.join(LOG_DIR, "plan_%s.json")
HANG_CACHE = os.path.join(LOG_DIR, "hang_cache.json")
CACHE_SCHEMA = 1
OURS_CATALOG = os.path.join(ROOT, "run_catalog", "T616_ONESIDE")
OURS_CATALOG_ALT = os.path.join(ROOT, "run_catalog", "T616_ONESIDE_ALT")
OLD_OURS_CATALOGS = (os.path.join(ROOT, "run_catalog", "T613_S1D"), os.path.join(ROOT, "run_catalog", "T514_POOL"))
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T616_oneside_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T616_oneside_score.txt")
STATE_PATH = os.path.join(LOG_DIR, "mini_state.json")
EXPECT_CORE = V.EXPECT_CORE                       # core_sha256()[:8] of the engine the prediction names
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
JOB_TRIES = V.JOB_TRIES
MINI_O_SYM = "USDCAD"
OURS_REMOTE_WORKERS = 10                          # = t613_stage1.cmd_ours_farm
OURS_JOB_TIMEOUT = 14400
SETKA_ROOT, SETKA_PY = "/home/worker/setka", "/home/worker/setka/venv/bin/python"

# the scorer: the numbers of predict_1024side (docs/tasks.yaml T-616), word for word
W16_REDUCTION = V.W16_REDUCTION                   # 'w16 (17.3 percent)'
P24_DROP, P24_SHARE = 0.104, 0.60                 # (24) hs16 reduces baskets by at least 10.4 percent, i.e. at least 60 percent of w16's
P25_BELOW, P25_SHARE = 0.087, 0.5                 # (25) ls16 reduces baskets by less than half of w16's reduction, i.e. under 8.7 percent
P26_SHARE = 0.70                                  # (26) hs16 loses closed profit at most 70 percent of what w16 loses on the same units
NEEDS = {24: ("hs16", "parents", "w16"), 25: ("ls16", "parents", "w16"), 26: ("hs16", "parents", "w16"), 27: ("hs16", "parents", "w16")}

say = S1.say
ge, le, _f = S1.ge, S1.le, S1._f


def lt(a, b) -> bool:
    """a is strictly below b (a threshold met to nine digits is NOT below it)."""
    return a < b - S1.EPS


def gt(a, b) -> bool:
    return a > b + S1.EPS


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def rel(path: str) -> str:
    """The path relative to the repository (the path itself when it lies on another drive)."""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def canon(x) -> str:
    return W.canon(x)


# ============================================================================== the hanging-side rule

def side_of_direction(d) -> str:
    """'buy' for direction 1, 'sell' for -1; any other value is REFUSED (a cycle that is neither is not silently put on a side)."""
    if d == 1:
        return "buy"
    if d == -1:
        return "sell"
    raise ValueError("a cycle with direction %r: neither buy (1) nor sell (-1)" % (d,))


def stuck_by_side(cycles) -> dict:
    """{'buy': days, 'sell': days}: stuck days (days beyond day 180 of a cycle's life, open cycles at their age at the tape end) summed per direction of the cycles."""
    out = {"buy": 0.0, "sell": 0.0}
    for c in cycles or []:
        side = side_of_direction(c.get("direction"))
        life = (c.get("lifetime_hours") or 0) / 24.0
        if life > T.STUCK_FROM:
            out[side] += life - T.STUCK_FROM
    return out


def hanging_side(stuck: dict) -> tuple:
    """(side, why): the side with the LARGER stuck days; (None, 'zero') when both are zero, (None, 'tie') when the two are equal and above zero."""
    b, s = stuck["buy"], stuck["sell"]
    if b == s:
        return None, ("zero" if b == 0 else "tie")
    return ("buy" if b > s else "sell"), None


def other_side(side: str) -> str:
    return "sell" if side == "buy" else "buy"


def rule_fp() -> str:
    """md5 of the source of the rule (and of the constants it reads): a cached hang reading is only as good as the code that wrote it."""
    import inspect
    try:
        src = "".join(inspect.getsource(f) for f in (side_of_direction, stuck_by_side, hanging_side))
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr((T.STUCK_FROM, CACHE_SCHEMA))).encode("utf-8")).hexdigest()[:12]


def load_hang_cache(path: str = None) -> dict:
    try:
        with io.open(path or HANG_CACHE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_hang_cache(cache: dict, path: str = None) -> None:
    path = path or HANG_CACHE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cache, f, sort_keys=True, separators=(",", ":"))
    os.replace(tmp, path)


def hang_stats(path: str, cache: dict, reader=None, fp: str = None) -> dict:
    """{'buy', 'sell'} stuck days of the run document at `path`, from `cache` while the document's size and mtime and the rule's fingerprint are unchanged, else read and kept (the caller saves the cache)."""
    fp = fp or rule_fp()
    st = os.stat(path)
    stamp = [st.st_size, st.st_mtime_ns]
    key = rel(path).replace(os.sep, "/")
    hit = cache.get(key)
    if hit and hit.get("stamp") == stamp and hit.get("fp") == fp:
        return dict(hit["stuck"])
    doc = (reader or T.read_doc)(path)
    stuck = stuck_by_side(doc.get("cycles_raw"))
    del doc
    cache[key] = {"stamp": stamp, "fp": fp, "stuck": stuck}
    return dict(stuck)


def sum_stuck(parts: list) -> dict:
    return {"buy": sum(p["buy"] for p in parts), "sell": sum(p["sell"] for p in parts)}


def cand_parent_path(sym: str, era: str, parent: str) -> str:
    return S1.local_ref_path(sym, era, parent, "pool")


def champ_noop_path(sym: str, era: str, exists=os.path.exists) -> str:
    """The champion's own noop document of an era: the S1d farm noop (the control of the SAME machine as the arms) when it is there, else the local t514 noop (bit-identical to it by the S1d parity)."""
    d0, d1 = T14.era_window(era)
    farm = T14.farm_doc_path("s1d", sym, "noop", d0, d1)
    return farm if exists(farm) else S1.local_ref_path(sym, era, "noop", "t514")


# ============================================================================== arms: one side's step against the candidate's own config

def step_field(side: str) -> str:
    return "%s_%s" % (S1.STEP, side)


def side_patch(cfg: dict, side: str, k: float = None) -> dict:
    """The base step of ONE side scaled by the formula of S1b w16 (floor 2 pips); empty when the config carries no step on that side."""
    f = step_field(side)
    return {f: S1.scaled(cfg[f], K_ONE if k is None else k, S1.STEP_FLOOR)} if cfg.get(f) else {}


def one_side_arms(cfg: dict, hang: str) -> dict:
    """{arm: (scaled fields, side scaled)}: hs16 on the hanging side, ls16 on the other.  An empty dict of fields means the arm cannot be built for this config."""
    oth = other_side(hang)
    return {"hs16": (side_patch(cfg, hang), hang), "ls16": (side_patch(cfg, oth), oth)}


def arm_problem(cfg: dict, arms: dict) -> str:
    """Why the unit cannot carry both arms (empty string when it can): a side without a step field, or a scaled step equal to the old one."""
    for arm, (fields, side) in sorted(arms.items()):
        if not fields:
            return "%s: the config carries no step on the %s side" % (arm, side)
        for f, v in fields.items():
            if cfg.get(f) == v:
                return "%s: the scaled %s equals the old value %s" % (arm, f, v)
    return ""


# ============================================================================== plans

def cand_universe(base_of, fresh_of, levp_of):
    """[(sym, parent, hex, cfg, ppatch, fresh)] of the 56 parents in plan order."""
    out = []
    for sym in S1.PAIRS:
        base, fresh, levp = base_of(sym), fresh_of(sym), levp_of(sym)
        for par in S1.levp_parents(levp):
            ppatch = dict(fresh["patch"][par])
            cfg = dict(base)
            cfg.update(ppatch)
            out.append((sym, par, par.split("_", 1)[1], cfg, ppatch, fresh, base))
    return out


def new_report() -> dict:
    return {"units": 0, "excluded": [], "dropped": [], "kept": 0, "hang": {"buy": 0, "sell": 0}, "hang_by_era": {}}


def decide_unit(rep: dict, notes: list, key: tuple, cfg: dict, st: dict, patched_cfg, problems):
    """The decision for ONE unit, shared by the candidates and the champions: (hang, arms) when the unit carries both arms; None when it is EXCLUDED (no hanging side: zero or equal stuck days) or DROPPED
    (an arm cannot be built, or the engine's validate() refuses a patched config), both counted in `rep` and said in `notes`.  key = (pair, era, parent or 'champion'); patched_cfg(fields) = the config the arm runs."""
    tag = "%s %s %s" % key
    rep["units"] += 1
    hang, why = hanging_side(st)
    if hang is None:
        rep["excluded"].append(key + (why, st))
        notes.append("%s: EXCLUDED - %s (stuck days buy %.1f sell %.1f): no hanging side" % (tag, "no stuck day on either side" if why == "zero" else "the two sides carry the same stuck days", st["buy"], st["sell"]))
        return None
    arms = one_side_arms(cfg, hang)
    bad = arm_problem(cfg, arms)
    if not bad:
        for arm, (fields, _side) in sorted(arms.items()):
            msg = problems(key[0], patched_cfg(fields))
            if msg:
                bad = "%s: the patched config is invalid: %s" % (arm, "; ".join(msg)[:200])
                break
    if bad:
        rep["dropped"].append(key + (bad,))
        notes.append("%s: UNIT DROPPED (both arms) - %s" % (tag, bad))
        return None
    rep["kept"] += 1
    rep["hang"][hang] += 1
    rep["hang_by_era"].setdefault(key[1], {"buy": 0, "sell": 0})[hang] += 1
    return hang, arms


def plan_cands(base_of, fresh_of, levp_of, hang_of, problems=S1.cfg_problems) -> tuple:
    """(rows, notes, rep): hs16 / ls16 of the 8 seed-1004 candidates per pair, both eras, adaptive route.  hang_of(sym, era, parent) = the stuck days {'buy', 'sell'} of the parent's own document.
    A unit with no hanging side is EXCLUDED and counted; a unit whose arm cannot be built or whose patched config is invalid is dropped WITH its partner arm (so both arms always hold the same units) and counted."""
    rows, notes, rep = [], [], new_report()
    for sym, par, hexid, cfg, ppatch, fresh, base in cand_universe(base_of, fresh_of, levp_of):
        for era in S1.ERAS:
            st = hang_of(sym, era, par)
            got = decide_unit(rep, notes, (sym, era, par), cfg, st, lambda fields, base=base, ppatch=ppatch: dict(base, **dict(ppatch, **fields)), problems)
            if got is None:
                continue
            hang, arms = got
            for arm in ARMS:
                fields, side = arms[arm]
                rows.append(S1.row(sym, era, "%s_%s" % (arm, hexid), dict(ppatch, **fields), False, SUB_C, KIND_C, parent=par, arm_kind=arm, scaled=fields, side=side, hang=hang,
                                   stuck_buy=st["buy"], stuck_sell=st["sell"], notes=[], champion=S1.cref_text(fresh)))
    return rows, notes, rep


def sample_rows(rows: list) -> list:
    """The VERIFICATION SAMPLE of the candidates plan: from every (pair, era) cell the unit with the largest hang (the larger of its two stuck-day sums; the first in plan order on a tie), both arms, each row tagged
    sample=True.  It is not a selection of results: it is the sample on which a recombination of two documents is most demanding, run on the farm to widen the check of the splice.  Its documents are those of the
    full plan (same names, same windows), so a later run of the full plan skips them by key."""
    best = {}
    for r in rows:
        k = (r["sym"], r["era"])
        size = max(r["stuck_buy"], r["stuck_sell"])
        if k not in best or size > best[k][0]:
            best[k] = (size, r["parent"])
    keep = set((k[0], k[1], v[1]) for k, v in best.items())
    return [dict(r, sample=True) for r in rows if (r["sym"], r["era"], r["parent"]) in keep]


def sample_notes(sam: list) -> list:
    return ["SAMPLE unit %s %s %s: hanging side %s (stuck days buy %.1f sell %.1f)" % (r["sym"], r["era"], r["parent"], r["hang"], r["stuck_buy"], r["stuck_sell"]) for r in sam if r["arm_kind"] == "hs16"]


def plan_champs_hist(base_of, ref_of, hang_of, problems=S1.cfg_problems) -> tuple:
    """(rows, notes, rep): hs16 / ls16 of the 7 champions, both eras, adaptive route, the hanging side from the champion's own noop document of the era (hang_of(sym, era))."""
    rows, notes, rep = [], [], new_report()
    for sym in S1.PAIRS:
        cfg = base_of(sym)
        cat, rid = ref_of(sym)
        for era in S1.ERAS:
            st = hang_of(sym, era)
            got = decide_unit(rep, notes, (sym, era, "champion"), cfg, st, lambda fields, cfg=cfg: dict(cfg, **fields), problems)
            if got is None:
                continue
            hang, arms = got
            for arm in ARMS:
                fields, side = arms[arm]
                rows.append(S1.row(sym, era, arm, fields, False, SUB_H, KIND_H, arm_kind=arm, scaled=fields, side=side, hang=hang, stuck_buy=st["buy"], stuck_sell=st["sell"], notes=[],
                                   champion="%s/%s" % (cat, str(rid)[:8])))
    return rows, notes, rep


def plan_champs_ours(base_of, hang_of, rule: str, catalog: str, problems=S1.cfg_problems) -> tuple:
    """(plan, notes, rep): the OURS plan.  plan = {'kind', 'rule', 'legs': {sym: {...}}, 'excluded': {sym: {...}}}.  The scaled values are the halves of the st160 patch of t613_stage1.plan_s1d_ours (so that
    hs16 + ls16 = the S1d st160 cards, bit for bit in the config), the hanging side comes from hang_of(sym) = the stuck days by the plan's rule ('ours-card' = the written rule on the champion's ours-tape card,
    'history-alt' = the champion's two history noop documents summed: NOT the written rule)."""
    s1d, nts = S1.plan_s1d_ours(base_of, problems)
    notes = list(nts)
    plan = {"kind": KIND_O, "rule": rule, "legs": {}, "excluded": {}}
    rep = new_report()
    for sym in S1.PAIRS:
        rep["units"] += 1
        st = hang_of(sym)
        hang, why = hanging_side(st)
        if hang is None:
            plan["excluded"][sym] = {"why": why, "stuck_buy": st["buy"], "stuck_sell": st["sell"]}
            rep["excluded"].append((sym, "ours", "champion", why, st))
            notes.append("%s ours champion: EXCLUDED - %s (stuck days buy %.1f sell %.1f): no hanging side" % (sym, "no stuck day on either side" if why == "zero" else "the two sides carry the same stuck days", st["buy"], st["sell"]))
            continue
        leg = s1d.get(sym)
        w16 = (leg or {}).get("arms", {}).get("st160") or {}
        arms = {"hs16": ({step_field(hang): w16[step_field(hang)]} if step_field(hang) in w16 else {}, hang),
                "ls16": ({step_field(other_side(hang)): w16[step_field(other_side(hang))]} if step_field(other_side(hang)) in w16 else {}, other_side(hang))}
        bad = "the S1d plan holds no st160 patch for this leg" if not w16 else ""
        if not bad:
            for arm, (fields, side) in sorted(arms.items()):
                if not fields:
                    bad = "%s: the st160 patch carries no step on the %s side" % (arm, side)
                    break
        if not bad:
            for arm, (fields, _side) in sorted(arms.items()):
                msg = problems(sym, dict(base_of(sym), **fields))
                if msg:
                    bad = "%s: the patched config is invalid: %s" % (arm, "; ".join(msg)[:200])
                    break
        if bad:
            plan["excluded"][sym] = {"why": "arm", "detail": bad, "stuck_buy": st["buy"], "stuck_sell": st["sell"]}
            rep["dropped"].append((sym, "ours", "champion", bad))
            notes.append("%s ours champion: LEG DROPPED - %s" % (sym, bad))
            continue
        rep["kept"] += 1
        rep["hang"][hang] += 1
        plan["legs"][sym] = {"window": list(s1d[sym]["window"]), "catalog": rel(os.path.join(catalog, sym)).replace(os.sep, "/"), "study": STUDY, "hang": hang, "stuck_buy": st["buy"], "stuck_sell": st["sell"],
                             "arms": dict((arm, arms[arm][0]) for arm in ARMS), "side": dict((arm, arms[arm][1]) for arm in ARMS), "st160": dict(w16)}
    return plan, notes, rep


def ours_card_path(sym: str, key: str, catalogs=None) -> str:
    """The first existing card of an ours key among the catalogs (card files are .json or .json.gz: read through the catalog's cardfile)."""
    for cat in catalogs or OLD_OURS_CATALOGS:
        for ext in (".json.gz", ".json"):
            q = os.path.join(cat, sym, key + ext)
            if os.path.exists(q):
                return q
    return None


def ours_doc(path: str) -> dict:
    """The run document of a card on OUR tape (t508._doc_of_card over the catalog's cardfile reader); None when the card carries no hourly curves."""
    import t508_floor_levers as T8
    from python_bridge.catalog import cardfile
    return T8._doc_of_card(cardfile.read_json(path), path)


def ours_hang_written(sym: str, doc_of=None, path_of=None) -> dict:
    """The WRITTEN rule on OUR tape: the stuck days by side of the champion's own ours-tape card (the T613_S1D control, else the T514_POOL champion)."""
    p = (path_of or ours_card_path)(sym, "champion")
    if p is None:
        raise SystemExit("[T-616] %s: no champion card on OUR tape in %s" % (sym, ", ".join(rel(c) for c in OLD_OURS_CATALOGS)))
    return stuck_by_side(((doc_of or ours_doc)(p) or {}).get("cycles_raw"))


def history_alt_hang(sym: str, hang_of_champ) -> dict:
    """NOT the written rule: the stuck days of the champion's two history noop documents (early + mid) summed."""
    return sum_stuck([hang_of_champ(sym, era) for era in S1.ERAS])


def build_plan(name: str, cache: dict = None) -> tuple:
    """(plan object, notes, rep) of a plan from the files on disk.  The hang cache is read and saved here."""
    import t485_reserve as R
    import t514_lever_tournament as K
    own_cache = cache is None
    cache = load_hang_cache() if own_cache else cache
    fp = rule_fp()

    def cand_hang(sym, era, par):
        return hang_stats(cand_parent_path(sym, era, par), cache, fp=fp)

    def champ_hang(sym, era):
        return hang_stats(champ_noop_path(sym, era), cache, fp=fp)
    try:
        if name in ("cands", "cands_sample"):
            rows, notes, rep = plan_cands(K.champion_card_config, S1.old_draw, lambda s: json.load(io.open(S1.LEVP_PATH % s, encoding="utf-8")), cand_hang)
            if name == "cands_sample":
                rows = sample_rows(rows)
                notes = notes + sample_notes(rows)
            return rows, notes, rep
        if name == "champs_hist":
            return plan_champs_hist(K.champion_card_config, R.champion_ref, champ_hang)
        if name == "champs_ours":
            return plan_champs_ours(K.champion_card_config, ours_hang_written, "ours-card", OURS_CATALOG)
        if name == "champs_ours_alt":
            return plan_champs_ours(K.champion_card_config, lambda s: history_alt_hang(s, champ_hang), "history-alt", OURS_CATALOG_ALT)
    finally:
        if own_cache:
            save_hang_cache(cache)
    raise SystemExit("[T-616] unknown plan %r (%s)" % (name, " ".join(PLAN_NAMES)))


def n_jobs(plan) -> int:
    return len(plan["legs"]) * len(ARMS) if isinstance(plan, dict) else len(plan)


def split_text(rep: dict) -> str:
    """The buy / sell split of the hanging side of the units that remain, with the era split when the units have eras (history); the ours legs have none."""
    txt = "hanging side of the %d units that remain: buy %d / sell %d" % (rep["kept"], rep["hang"]["buy"], rep["hang"]["sell"])
    if rep["hang_by_era"]:
        txt += " (early %d/%d, mid %d/%d)" % (rep["hang_by_era"].get("early", {}).get("buy", 0), rep["hang_by_era"].get("early", {}).get("sell", 0),
                                              rep["hang_by_era"].get("mid", {}).get("buy", 0), rep["hang_by_era"].get("mid", {}).get("sell", 0))
    return txt


def census_lines(rep: dict, label: str = "units") -> list:
    zero = sum(1 for x in rep["excluded"] if x[3] == "zero")
    tie = sum(1 for x in rep["excluded"] if x[3] == "tie")
    return ["%s: %d considered, %d EXCLUDED by the written rule (%d with no stuck day on either side, %d with equal stuck days), %d dropped with a reason, %d remain" % (
        label, rep["units"], len(rep["excluded"]), zero, tie, len(rep["dropped"]), rep["kept"]),
        split_text(rep)]


def plan_summary(plan) -> str:
    if isinstance(plan, dict):
        return "%s plan (rule %s): %d legs x %d arms = %d farm cards (+ %d champion controls); %d legs excluded" % (plan.get("kind"), plan.get("rule"), len(plan["legs"]), len(ARMS), n_jobs(plan), len(plan["legs"]), len(plan["excluded"]))
    by = {}
    for r in plan:
        k = (r["kind"], r.get("arm_kind") or r["arm"], r["era"])
        by[k] = by.get(k, 0) + 1
    return ", ".join("%s %s %s %d" % (k, a, e, n) for (k, a, e), n in sorted(by.items())) + " = %d jobs" % len(plan)


def write_plan(obj, path: str) -> str:
    return S1.write_plan(obj, path)


def load_any_plan(path: str):
    """A plan file: a list of history rows, or the ours plan (a dict with 'legs')."""
    with io.open(path, encoding="utf-8") as f:
        obj = json.load(f)
    if isinstance(obj, list) or (isinstance(obj, dict) and obj.get("kind") == KIND_O and isinstance(obj.get("legs"), dict)):
        return obj
    raise SystemExit("[T-616] %s is neither a list of jobs nor an ours plan" % path)


def cmd_plan(name: str, write: str, log=say) -> int:
    with S1.cached_cards():
        plan, notes, rep = build_plan(name)
    for n in notes:
        log("[T-616] note: " + n)
    for ln in census_lines(rep, "plan " + name):
        log("[T-616] " + ln)
    path = write_plan(plan, write or PLAN_PATH % name)
    log("[T-616] plan %s: %s -> %s (sha256 %s)" % (name, plan_summary(plan), rel(path), S1.file_sha(path)))
    if isinstance(plan, dict) and not plan["legs"]:
        log("[T-616] the plan holds NO leg: every leg is excluded by the rule (see the notes above); nothing to launch")
    return 0


# ============================================================================== lint (no ssh, no engine)

@contextlib.contextmanager
def extended_subs():
    """The lint of t613_stage1 refuses a sub it does not know; the two subs of S1g are added for the duration of one call."""
    old = S1.SUB
    S1.SUB = dict(old, **{SUB_C: SUB_C, SUB_H: SUB_H})
    try:
        yield
    finally:
        S1.SUB = old


def pairing_problems(rows: list, base_of, fresh_of=None, hang_cand=None, hang_champ=None) -> list:
    """The arm / patch / side pairing of every row, recomputed from the champion card config (and, for the candidates, the parent's draw patch) by the arm formulas, and the hanging side recomputed from the
    parent's own document by the rule: kind, sub, route, name, side, role, scaled fields, patch, stuck days, both arms of every unit, and the union of a unit's two arms against the w16 formula."""
    fresh_of = fresh_of or S1.old_draw
    bad, bases, draws, units = [], {}, {}, {}
    for i, r in enumerate(rows):
        tag = "row %d (%s %s %s)" % (i, r.get("sym"), r.get("era"), r.get("arm"))
        if "sym" not in r:
            continue                                                   # the model's lint reports a row without its fields
        k = r.get("kind")
        if k not in (KIND_C, KIND_H):
            bad.append("%s: kind %r is not an S1g kind" % (tag, k))
            continue
        if r.get("sub") != (SUB_C if k == KIND_C else SUB_H):
            bad.append("%s: sub %r, a %s row lives in sub %s" % (tag, r.get("sub"), k, SUB_C if k == KIND_C else SUB_H))
        if r.get("static") is not False:
            bad.append("%s: an S1g row runs on the ADAPTIVE route (static False)" % tag)
        ak, side, hang = r.get("arm_kind"), r.get("side"), r.get("hang")
        if ak not in ARMS:
            bad.append("%s: arm_kind %r outside %s" % (tag, ak, ARMS))
            continue
        if side not in SIDES or hang not in SIDES:
            bad.append("%s: side %r / hang %r outside %s" % (tag, side, hang, SIDES))
            continue
        if (ak == "hs16") != (side == hang):
            bad.append("%s: %s must scale the %s side, the row scales %s (hanging side %s)" % (tag, ak, hang if ak == "hs16" else other_side(hang), side, hang))
        if r["sym"] not in bases:
            bases[r["sym"]] = base_of(r["sym"])
        base = bases[r["sym"]]
        if k == KIND_C:
            par = r.get("parent")
            if not par or r.get("arm") != "%s_%s" % (ak, str(par).split("_", 1)[1]):
                bad.append("%s: name does not follow arm_kind and parent (%r, %r)" % (tag, ak, par))
                continue
            if r["sym"] not in draws:
                draws[r["sym"]] = fresh_of(r["sym"])["patch"]
            if par not in draws[r["sym"]]:
                bad.append("%s: parent %s is not in the seed-1004 draw of the pair" % (tag, par))
                continue
            ppatch = dict(draws[r["sym"]][par])
            ukey = (k, r["sym"], r["era"], par)
        else:
            if r.get("arm") != ak:
                bad.append("%s: a champion row is named after its arm (%r, %r)" % (tag, ak, r.get("arm")))
                continue
            ppatch = {}
            ukey = (k, r["sym"], r["era"], "champion")
        cfg = dict(base)
        cfg.update(ppatch)
        want = side_patch(cfg, side)
        if not want:
            bad.append("%s: the config carries no step on the %s side" % (tag, side))
        elif r.get("scaled") != want:
            bad.append("%s: scaled %s differs from the formula %s" % (tag, r.get("scaled"), want))
        if dict(ppatch, **want) != r.get("config_patch"):
            bad.append("%s: patch is not the parent's patch plus the scaled field" % tag)
        try:
            st = hang_cand(r["sym"], r["era"], par) if k == KIND_C else hang_champ(r["sym"], r["era"])
        except (OSError, ValueError, EOFError) as e:
            bad.append("%s: the parent document cannot be read for the hanging side (%s)" % (tag, str(e)[:80]))
            st = None
        if st is not None:
            h, why = hanging_side(st)
            if h != hang:
                bad.append("%s: the hanging side recomputed from the parent document is %s, the row says %s" % (tag, h or "none (%s)" % why, hang))
            if abs(st["buy"] - float(r.get("stuck_buy", -1))) > 1e-6 or abs(st["sell"] - float(r.get("stuck_sell", -1))) > 1e-6:
                bad.append("%s: stuck days recorded in the row (%s / %s) differ from the parent document (%.6f / %.6f)" % (tag, r.get("stuck_buy"), r.get("stuck_sell"), st["buy"], st["sell"]))
        u = units.setdefault(ukey, {"cfg": cfg, "arms": {}})
        if ak in u["arms"]:
            bad.append("%s: the unit has two %s rows" % (tag, ak))
        u["arms"][ak] = dict(r.get("scaled") or {})
    for ukey, u in sorted(units.items(), key=lambda kv: str(kv[0])):
        if set(u["arms"]) != set(ARMS):
            bad.append("unit %s %s %s has only %s: both arms or none" % (ukey[1], ukey[2], ukey[3], ", ".join(sorted(u["arms"]))))
            continue
        union = dict(u["arms"]["hs16"])
        union.update(u["arms"]["ls16"])
        if union != S1.geom_patch(u["cfg"], K_ONE):
            bad.append("unit %s %s %s: hs16 and ls16 together %s are not the w16 formula %s" % (ukey[1], ukey[2], ukey[3], union, S1.geom_patch(u["cfg"], K_ONE)))
    return bad


def missing_unit_problems(rows: list, expected: list, partial: bool = False) -> list:
    """The plan against the plan the written rule produces now: a unit or an arm that is in one and not in the other, a row that differs.  A SAMPLE plan (partial=True, rows tagged sample) is compared on its own rows
    only: it may lack rows, it may not hold a row the rule does not produce or a row that differs (the tag itself is not compared)."""
    have = dict((canon([r.get("kind"), r.get("sym"), r.get("era"), r.get("arm")]), dict((a, b) for a, b in r.items() if a != "sample")) for r in rows)
    want = dict((canon([r.get("kind"), r.get("sym"), r.get("era"), r.get("arm")]), r) for r in expected)
    bad = []
    for k in sorted(set(want) - set(have)):
        if partial:
            continue
        bad.append("the rule produces a row the plan lacks: %s" % k)
    for k in sorted(set(have) - set(want)):
        bad.append("the plan holds a row the rule does not produce (an excluded unit?): %s" % k)
    for k in sorted(set(have) & set(want)):
        if canon(have[k]) != canon(want[k]):
            bad.append("the plan row differs from the row the rule produces now: %s" % k)
    return bad


def g_lint(rows: list, fresh_of=None, hang_cand=None, hang_champ=None, expected=None, complete: bool = True, **kw) -> dict:
    """t613_stage1.check_plan (row shape, validate() of every patched config, one key per job, tapes in the manifest, the champion of today, resume state) with the S1g subs admitted, plus the pairing check, the
    rule recomputed from the parent documents, the plan against the rule (a unit missing from the plan; skipped with complete=False, the lint of a handful of rows), and warnings for missing parent / w16 documents."""
    cache = load_hang_cache() if (hang_cand is None or hang_champ is None) else None
    fp = rule_fp()
    hang_cand = hang_cand or (lambda s, e, p: hang_stats(cand_parent_path(s, e, p), cache, fp=fp))
    hang_champ = hang_champ or (lambda s, e: hang_stats(champ_noop_path(s, e), cache, fp=fp))
    with extended_subs():
        rep = S1.check_plan(rows, **kw)
    base_of = kw.get("base_of")
    if base_of is None:
        import t514_lever_tournament as K
        base_of = K.champion_card_config
    try:
        rep["problems"] = list(rep["problems"]) + pairing_problems(rows, base_of, fresh_of, hang_cand, hang_champ)
        if complete:
            if expected is None and rows and not rep["problems"]:
                kinds = {r.get("kind") for r in rows}
                if len(kinds) == 1:
                    expected = build_plan("cands" if KIND_C in kinds else "champs_hist", cache)[0] if cache is not None else None
            if expected is not None:
                rep["problems"] = rep["problems"] + missing_unit_problems(rows, expected, partial=bool(rows) and all(r.get("sample") for r in rows))
    finally:
        if cache is not None:
            save_hang_cache(cache)
    exists = kw.get("exists", os.path.exists)
    n_par = n_w = 0
    for r in rows:
        if r.get("kind") == KIND_C and r.get("parent"):
            if not exists(cand_parent_path(r["sym"], r["era"], r["parent"])):
                n_par += 1
            d0, d1 = T14.era_window(r["era"])
            if r["arm_kind"] == "hs16" and not exists(T14.farm_doc_path("s1b", r["sym"], "w16_" + r["parent"].split("_", 1)[1], d0, d1)):
                n_w += 1
    if n_par:
        rep["warnings"] = list(rep["warnings"]) + ["%d local f_ parent documents missing" % n_par]
    if n_w:
        rep["warnings"] = list(rep["warnings"]) + ["%d S1b w16 comparator documents missing" % n_w]
    return rep


def ours_plan_problems(plan: dict, s1d_plan: dict = None, hang_of=None) -> list:
    """The lint of an ours plan: every leg holds exactly the two arms, each a single step field of the declared side, hs16 on the hanging side, and together they are the S1d st160 patch."""
    bad = []
    if plan.get("kind") != KIND_O:
        bad.append("not an ours plan (kind %r)" % plan.get("kind"))
        return bad
    if plan.get("rule") not in ("ours-card", "history-alt"):
        bad.append("the rule %r is none of ours-card, history-alt" % plan.get("rule"))
    for sym, leg in sorted(plan["legs"].items()):
        tag = "leg %s" % sym
        if sym not in S1.PAIRS:
            bad.append("%s: not one of the seven legs" % tag)
        if set(leg.get("arms", {})) != set(ARMS):
            bad.append("%s: arms %s, expected %s" % (tag, sorted(leg.get("arms", {})), list(ARMS)))
            continue
        hang = leg.get("hang")
        if hang not in SIDES:
            bad.append("%s: hang %r" % (tag, hang))
            continue
        want_side = {"hs16": hang, "ls16": other_side(hang)}
        union = {}
        for arm in ARMS:
            f = leg["arms"][arm]
            if list(f) != [step_field(want_side[arm])]:
                bad.append("%s: %s scales %s, expected only %s" % (tag, arm, sorted(f), step_field(want_side[arm])))
            union.update(f)
        s160 = ((s1d_plan or {}).get(sym) or {}).get("arms", {}).get("st160")
        if s160 is not None and union != dict((k, s160[k]) for k in union if k in s160):
            bad.append("%s: the arms %s are not the halves of the S1d st160 patch %s" % (tag, union, s160))
        if s160 is not None and set(union) != set(s160):
            bad.append("%s: hs16 and ls16 together %s do not cover the st160 fields %s" % (tag, sorted(union), sorted(s160)))
        if hang_of is not None:
            h, _why = hanging_side(hang_of(sym))
            if h != hang:
                bad.append("%s: the hanging side recomputed by the rule (%s) differs from the plan (%s)" % (tag, h, hang))
        if not str(leg.get("catalog", "")).startswith("run_catalog/T616_ONESIDE"):
            bad.append("%s: catalog %r is not a T616 catalog" % (tag, leg.get("catalog")))
    return bad


def cmd_check_plan(path: str, log=say) -> int:
    with S1.cached_cards():
        plan = load_any_plan(path)
        log("[T-616] plan %s (sha256 %s): %s" % (rel(path), S1.file_sha(path)[:12], plan_summary(plan)))
        if isinstance(plan, dict):
            import t514_lever_tournament as K
            s1d, _n = S1.plan_s1d_ours(K.champion_card_config)
            cache = load_hang_cache()
            fp = rule_fp()
            if plan["rule"] == "ours-card":
                hang_of = ours_hang_written
            else:
                hang_of = lambda s: history_alt_hang(s, lambda sy, e: hang_stats(champ_noop_path(sy, e), cache, fp=fp))                    # noqa: E731
            bad = ours_plan_problems(plan, s1d, hang_of)
            save_hang_cache(cache)
            log("[T-616] lint: %d problems" % len(bad))
            for p in bad[:30]:
                log("  PROBLEM " + p)
            return 1 if bad else 0
        rc = S1._cmd_check_plan_impl(path, log, checker=g_lint)
    return rc


def cmd_progress(log=say) -> int:
    with S1.cached_cards():
        for name in PLAN_NAMES:
            p = PLAN_PATH % name
            if not os.path.exists(p):
                log("[T-616] %s: no plan file %s" % (name, rel(p)))
                continue
            plan = load_any_plan(p)
            if isinstance(plan, dict):
                n = 0
                for sym, leg in plan["legs"].items():
                    for key in ("champion",) + ARMS:
                        if os.path.exists(os.path.join(ROOT, leg["catalog"], key + ".json")) or os.path.exists(os.path.join(ROOT, leg["catalog"], key + ".json.gz")):
                            n += 1
                log("[T-616] %s: %d of %d ours cards written (champion controls included) (%s)" % (name, n, len(plan["legs"]) * (1 + len(ARMS)), plan_summary(plan)))
                continue
            jobs = T14.plan_jobs(plan)
            n = sum(1 for j in jobs if T14.already_written(j))
            log("[T-616] %s: %d of %d farm documents written (%s)" % (name, n, len(jobs), plan_summary(plan)))
    return 0


# ============================================================================== the ours path: a copy of t613_stage1.cmd_ours_farm with the arms and the catalog of this module

def ours_keys_cfgs(sym: str, leg: dict, keys: tuple, base_padded: dict, problems=S1.cfg_problems) -> dict:
    """{key: padded config} of the asked keys ('champion', 'hs16', 'ls16'): the champion's padded config, and the arms as t613_stage1.ours_jobs builds them (padded config + the arm's patch, validate() before any submit)."""
    allj = S1.ours_jobs(sym, base_padded, leg["arms"], problems)
    unknown = [k for k in keys if k not in allj]
    if unknown:
        raise SystemExit("[T-616] %s: no such ours job %s (the leg holds %s)" % (sym, unknown, sorted(allj)))
    return dict((k, allj[k]) for k in keys)


def ours_leg_run(sym: str, leg: dict, keys: tuple = ("champion",) + ARMS, remote_max_workers: int = OURS_REMOTE_WORKERS, log=say, hooks=None) -> int:
    """The farm dispatch of the cards `keys` of one ours leg (resumable by card existence and input fingerprint); 0 when no job failed.  Exactly the dispatch of t613_stage1.cmd_ours_farm: warm-up of the cache,
    the book pad and the per-side curves of rm.flags_for('control'), no local fallback, 14400 s per job - with this module's study name and catalog and a worker cap the caller sets."""
    hooks = hooks or {}
    rm_box = []

    def _rm():
        if not rm_box:
            import t215_realmoney as rm
            rm.set_profile("robo")
            rm_box.append(rm)
        return rm_box[0]
    padded = hooks.get("padded") if hooks.get("padded") is not None else dict(_rm().champion_config(sym, "robo"))
    jobs = ours_keys_cfgs(sym, leg, tuple(keys), padded, hooks.get("problems", S1.cfg_problems))
    cat = os.path.join(ROOT, leg["catalog"])
    d0, d1 = leg["window"]
    flags = hooks.get("flags") if hooks.get("flags") is not None else _rm().flags_for("control")
    os.makedirs(cat, exist_ok=True)

    def warm():
        if hooks.get("warm") is not None:
            return hooks["warm"](sym, d0, d1)
        import farm_cache_warm as FW
        ok, lines = FW.warm(sym, d0, d1)
        for ln in lines:
            log("[warm] %s" % ln)
        return ok
    warm()
    if hooks.get("dispatch") is not None:
        res, fail = hooks["dispatch"](STUDY, jobs, sym, d0, d1, flags, cat, remote_max_workers)
    else:
        import t509_rank_transfer as K9
        from python_bridge.fleet_policy import mem_per_worker_for
        from python_bridge.study import dispatch_configs
        res, fail = K9.dispatch_retry(lambda: dispatch_configs(STUDY, jobs, sym, d0, d1, flags, cat, mem_per_worker_mb=mem_per_worker_for(sym, d0, d1), local_per_worker_gb=3.0, local_cap=0,
                                                              job_timeout=OURS_JOB_TIMEOUT, allow_local_fallback=False, remote_max_workers=remote_max_workers), log=log, between=warm)
    if fail:
        log("[T-616] farm refused: %s" % (fail,))
        return 2
    log("[T-616] farm %s: %d cards (%s) in %s" % (sym, len(jobs), ", ".join(sorted(jobs)), rel(cat)))
    return 0


def asked_fingerprint(sym: str, cfg: dict, window, flags) -> str:
    """The input fingerprint a card of this job must carry (study.card_fingerprint, as dispatch_configs records it)."""
    from python_bridge.study import card_fingerprint
    return card_fingerprint(sym, cfg, window[0], window[1], flags)


# ============================================================================== launching

def hist_launcher(plan_path, stage=None, era=None, farm=None, dry=False, hooks=None):
    """t613_stage1.launch with this module's lint (V.cmd_launch hands it the variants' lint, which does not know the S1g kinds)."""
    return S1.launch(plan_path, stage, era, farm=farm, dry=dry, hooks={"lint": g_lint})


def cmd_launch(plan_path: str, stage=None, era=None, dry: bool = False, min_gb: float = MIN_AVAIL_GB, wait_hours: float = 0.0, farm=None, launcher=None, ours_runner=None, check_code=None,
               sleep=time.sleep, clock=time.time, out=say) -> int:
    """A history plan goes through t613_variants.cmd_launch (refuses with exit 3 unless the farm shows `min_gb` GB MemAvailable within `wait_hours`; the launcher itself refuses unless --check-code exits 0,
    the lint is clean, and sizes the fleet by the memory it finds).  An ours plan goes leg by leg: the same check-code, the memory gate before EVERY leg, the champion control and the two arms of the leg in one
    dispatch.  The builder never runs it on a full plan."""
    plan = load_any_plan(plan_path)
    if isinstance(plan, list):
        return V.cmd_launch(plan_path, stage, era, dry, min_gb, wait_hours, farm=farm, launcher=launcher or hist_launcher, sleep=sleep, clock=clock, out=out)
    rc = (check_code or T14.cmd_check_code)()
    if rc != 0:
        out("[T-616] REFUSED: --check-code exited %s (the farm does not run this code, or the parity report does not cover it)" % rc)
        return 2
    bad = ours_plan_problems(plan)
    if bad:
        out("[T-616] REFUSED: the lint of the ours plan found %d problems, first: %s" % (len(bad), bad[0]))
        return 2
    if not plan["legs"]:
        out("[T-616] the ours plan holds no leg: nothing to launch")
        return 0
    farm = farm or T14.SshFarm()
    rc_all = 0
    for sym in [s for s in S1.PAIRS if s in plan["legs"]]:
        ok, gb = V.wait_for_memory(farm, min_gb, wait_hours * 3600.0, sleep=sleep, clock=clock, out=out)
        if not ok:
            out("[T-616] REFUSED before leg %s: MemAvailable %s GB is under the %.0f GB the launch needs" % (sym, _f(gb, "%.1f"), min_gb))
            return 3
        out("[T-616] leg %s (hanging side %s, rule %s): MemAvailable %.1f GB; %s" % (sym, plan["legs"][sym]["hang"], plan["rule"], gb, "DRY, nothing shipped" if dry else "dispatch of champion + hs16 + ls16"))
        if dry:
            continue
        if (ours_runner or ours_leg_run)(sym, plan["legs"][sym]) != 0:
            rc_all = 1
    return rc_all


# ============================================================================== the judged mini-run

MINI_PRED = ("PREDICTION (in this script before the first farm job, written 10:43 24.10 by date): all 5 jobs finish with a document / card; "
             "H1 (hs16) and H2 (ls16) of ONE early candidate unit: every patched field in the document's config_patch equals the asked value, the document's config_patch differs from its local f_ parent's in the ONE "
             "step field of the declared side and in no other field (H1 the hanging side, H2 the other), the cycles of the scaled side differ from the parent in at least one position (the number of cycles of the OTHER side that differ is printed, not judged), the document says static False and "
             "driver per_side, the cycles differ from the twin arm of the unit; "
             "O0 (the champion control of ONE ours leg of the alt plan) reproduces the T613_S1D champion card cycle for cycle with the same input fingerprint (same code, same config, same tape: the T613_S1D cards are then "
             "a comparator); O1 and O2 carry the fingerprint of the asked config (the champion's padded config with exactly the one step field of the declared side changed to the S1d st160 value), differ from O0 in at "
             "least one cycle and from each other; the farm cores of the t614 tree and of the setka tree equal the local core and all are 41c36b9f; wall time per early history job at most 1.5 times 190 s and peak memory "
             "at most 13.1 GB; every job starts with MemAvailable of at least 70 GB.")


def find_rows(rows: list, **sel) -> list:
    return [r for r in rows if all(r.get(k) == v for k, v in sel.items())]


def ours_pseudo_row(sym: str, key: str) -> dict:
    """A mini-run job of the ours path in the shape V.mini_flow prints (kind, sym, era, arm)."""
    return {"kind": KIND_O, "sym": sym, "era": "ours", "arm": key, "key": key}


def pick_mini(plans: dict) -> list:
    """[(tag, row, why)]: H1 / H2 hs16 and ls16 of the first early unit of the cands plan (plan order), O0 / O1 / O2 the champion control, hs16 and ls16 of the leg MINI_O_SYM of the alt plan (the first leg when
    that one is absent).  The written ours plan holds no leg, so the alt plan is what the ours machinery is judged on."""
    cands = plans["cands"]
    h1 = None
    for r in cands:
        if r["era"] == "early" and r.get("arm_kind") == "hs16":
            twin = find_rows(cands, sym=r["sym"], era="early", parent=r["parent"], arm_kind="ls16")
            if twin:
                h1 = (r, twin[0])
                break
    if h1 is None:
        raise SystemExit("[T-616] the mini-run has no early unit holding both hs16 and ls16 in the cands plan")
    alt = plans["champs_ours_alt"]
    legs = alt.get("legs") or {}
    if not legs:
        raise SystemExit("[T-616] the alt ours plan holds no leg: the ours machinery cannot be judged")
    sym = MINI_O_SYM if MINI_O_SYM in legs else [s for s in S1.PAIRS if s in legs][0]
    return [("H1", h1[0], "S1g hs16: the step x1.6 on the HANGING side of the unit only, against the f_ parent (hanging side %s)" % h1[0]["hang"]),
            ("H2", h1[1], "S1g ls16: the step x1.6 on the OTHER side of the same unit (side %s)" % h1[1]["side"]),
            ("O0", ours_pseudo_row(sym, "champion"), "ours champion control of leg %s: must reproduce the T613_S1D champion card" % sym),
            ("O1", ours_pseudo_row(sym, "hs16"), "ours hs16 of leg %s (alt rule: hanging side %s)" % (sym, legs[sym]["hang"])),
            ("O2", ours_pseudo_row(sym, "ls16"), "ours ls16 of leg %s" % sym)]


def changed_fields(a: dict, b: dict) -> list:
    """The patch fields on which two config patches differ (a field missing from one side counts as different from any value)."""
    return sorted(k for k in set(a) | set(b) if (k in a) != (k in b) or a.get(k) != b.get(k))


def cycles_of_side(doc: dict, side: str) -> list:
    d = 1 if side == "buy" else -1
    return [c for c in (doc.get("cycles_raw") or []) if c.get("direction") == d]


def judge_hist(tag: str, r: dict, doc, meta, parent_doc, parent_cfg: dict, other_doc=None, w16_doc=None) -> dict:
    """The verdict of one history mini job BY NUMBER: the model's judge (finished, patched fields held, cycles differ from the parent, route and driver) plus the one-side checks: the document's config_patch differs
    from the PARENT DOCUMENT's in the declared step field and in no other, and the cycles of the scaled side differ from the parent's.  Information: the cycles of the other side, against the w16 document and against the twin arm."""
    j = S1.judge_job(tag, dict(r, scaled=dict(r.get("scaled") or {})), doc, meta, parent_doc, "its local f_ parent", parent_cfg=parent_cfg)
    if doc is None:
        return j
    decl = step_field(r["side"])
    chg = changed_fields((parent_doc or {}).get("config_patch") or {}, doc.get("config_patch") or {}) if parent_doc is not None else None
    if chg is None:
        j["fail"].append("the parent document is not available: the declared side cannot be checked")
    else:
        j["lines"].append("    fields on which the config_patch differs from the parent document's: %s (declared: %s, side %s, hanging side %s)" % (chg, decl, r["side"], r["hang"]))
        if chg != [decl]:
            j["fail"].append("the config_patch differs from the parent's in %s, not in the one declared field %s" % (chg, decl))
    if parent_doc is not None:
        sd = S1.cycle_diff(cycles_of_side(doc, r["side"]), cycles_of_side(parent_doc, r["side"]))
        od = S1.cycle_diff(cycles_of_side(doc, other_side(r["side"])), cycles_of_side(parent_doc, other_side(r["side"])))
        j["side_diff"], j["other_diff"] = sd, od
        j["lines"].append("    cycles of the SCALED side (%s): %d here, %d in the parent, %d positions differ; cycles of the OTHER side (%s): %d here, %d in the parent, %d positions differ" % (
            r["side"], sd["n_a"], sd["n_b"], sd["n_differ"], other_side(r["side"]), od["n_a"], od["n_b"], od["n_differ"]))
        if sd["n_differ"] == 0:
            j["fail"].append("the cycles of the scaled side are the parent's: the declared side did not move")
    for lab, d2 in (("the S1b w16 document of the unit", w16_doc), ("the twin arm of the unit", other_doc)):
        if d2 is not None:
            d = S1.cycle_diff(doc.get("cycles_raw") or [], d2.get("cycles_raw") or [])
            j["lines"].append("    against %s: %d cycles here, %d there, %d positions differ" % (lab, d["n_a"], d["n_b"], d["n_differ"]))
            if d["n_differ"] == 0 and lab.startswith("the twin"):
                j["fail"].append("the two arms of the unit have the same cycles")
    j["ok"] = not j["fail"]
    return j


def card_cycles(card_doc) -> list:
    return list((card_doc or {}).get("cycles_raw") or [])


def judge_ours(tag: str, key: str, sym: str, leg: dict, asked_cfg: dict, padded_cfg: dict, card, expected_fp: str, champ_fp, doc, ref_doc=None, ref_card=None, ref_label: str = "", twin_doc=None) -> dict:
    """The verdict of one ours mini job.  O0 (key 'champion'): same input fingerprint and the same cycles as the reference card (the T613_S1D control).  An arm: the asked config differs from the padded champion in
    exactly the one declared step field, the card carries the fingerprint of the asked config, the cycles differ from the control's, the twin arm's cycles differ from this one's."""
    j = {"tag": tag, "sym": sym, "era": "ours", "arm": key, "kind": KIND_O, "ok": False, "lines": [], "fail": []}
    if card is None:
        j["fail"].append("no card")
        return j
    from python_bridge.catalog.fingerprint import fp_state
    st = fp_state(card, expected_fp)
    j["lines"].append("    input fingerprint of the card against the one of the asked config: %s" % st)
    if st != "match":
        j["fail"].append("the card was not computed from the asked config (fingerprint %s)" % st)
    win = card.get("window")
    if win is not None and list(win) != list(leg["window"]):
        j["fail"].append("the card's window %s is not the leg's %s (the cache edge clamped it?): the fingerprint of the asked config was computed for the leg's window" % (list(win), list(leg["window"])))
    if key == "champion":
        if ref_card is not None:
            same_fp = (ref_card or {}).get("input_fp") == card.get("input_fp")
            j["lines"].append("    input fingerprint against the reference card %s: %s" % (ref_label, "equal" if same_fp else "DIFFERENT"))
            if not same_fp:
                j["fail"].append("the control's input fingerprint differs from the reference card's")
        if ref_doc is not None:
            d = S1.cycle_diff(card_cycles(doc), card_cycles(ref_doc))
            j["diff"] = d
            j["lines"].append("    against %s: %d cycles here, %d there, %d positions differ, first at %s" % (ref_label, d["n_a"], d["n_b"], d["n_differ"], d["first"]))
            if d["n_differ"] != 0:
                j["fail"].append("the control of today differs from %s in %d positions: the code or the tape moved, that card is not a comparator" % (ref_label, d["n_differ"]))
        else:
            j["fail"].append("the reference card %s is not available" % ref_label)
    else:
        decl = step_field(leg["side"][key])
        chg = changed_fields(padded_cfg, asked_cfg)
        j["lines"].append("    fields on which the asked config differs from the padded champion: %s (declared: %s)" % (chg, decl))
        if chg != [decl]:
            j["fail"].append("the asked config differs from the padded champion in %s, not in the one declared field %s" % (chg, decl))
        if champ_fp is not None and card.get("input_fp") == champ_fp:
            j["fail"].append("the arm carries the fingerprint of the champion control")
        if ref_doc is None:
            j["fail"].append("the champion control card is not available")
        else:
            d = S1.cycle_diff(card_cycles(doc), card_cycles(ref_doc))
            j["diff"] = d
            j["lines"].append("    against the champion control (today): %d cycles here, %d there, %d positions differ, first at %s" % (d["n_a"], d["n_b"], d["n_differ"], d["first"]))
            if d["n_differ"] == 0:
                j["fail"].append("the cycles are the control's: the changed path did not fire")
        if twin_doc is not None:
            d = S1.cycle_diff(card_cycles(doc), card_cycles(twin_doc))
            j["lines"].append("    against the twin arm: %d cycles here, %d there, %d positions differ" % (d["n_a"], d["n_b"], d["n_differ"]))
            if d["n_differ"] == 0:
                j["fail"].append("the two arms have the same cycles")
    if doc is not None:
        j["n365"] = sum(1 for c in card_cycles(doc) if (c.get("lifetime_hours") or 0) / 24.0 >= T.HANG_DAYS)
        j["hang_free"] = j["n365"] == 0
    j["ok"] = not j["fail"]
    return j


def setka_core_of(farm) -> str:
    """core_sha256()[:8] of the python_bridge the study dispatch runs on the farm (/home/worker/setka), asked of that tree's own interpreter; None when the answer is not eight hex characters."""
    import re
    rc, o = farm.run("cd %s && %s -c 'from python_bridge import provenance; print(provenance.core_sha256()[:8])'\n" % (SETKA_ROOT, SETKA_PY), 300)
    m = re.findall(r"\b[0-9a-f]{8}\b", o)
    return m[-1] if m else None


def render_mini_g(results: list, info: dict) -> str:
    L = ["T-616 S1g: THE JUDGED MINI-RUN ON THE FARM (five jobs, one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t616_oneside.py --mini` from the farm documents logs/t614_farm_pool/s1g, the local f_ parent and S1b w16 documents of the unit, the ours cards of %s "
         "and the T613_S1D control cards, the plan files logs/t616/plan_{cands,champs_ours_alt}.json (sha256 %s); script md5 %s; farm code tree digest %s (check-code exit %s); prediction: MINI_PRED of the script, written before the first job." % (
             PROV, info["when"], info["ours_cat"], info["plan_sha"], info["md5"], info["tree"], info["check_rc"]),
         "",
         MINI_PRED,
         ""]
    for r in results:
        L.append("%s %s  %s %s  arm %s  -- %s: %s" % (r["tag"], r["kind"], r["sym"], r["era"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        for f in r["fail"]:
            L.append("    FAIL: " + f)
        L.append("    MemAvailable at the start: %s" % (_f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation (the document was written by an earlier one)")))
        if "n365" in r:
            L.append("    baskets of 365 days or more: %d (hang-free %s); farm wall %s s, run %s s, peak memory (ru_maxrss) %s MB" % (r["n365"], "yes" if r["hang_free"] else "no", r.get("wall_s"), r.get("run_s"), r.get("maxrss_mb")))
        L += r["lines"]
        L += r.get("numbers", [])
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"))
    L.append("  jobs with cycles different from the reference: %d of %d; positions that differ: %s" % (
        sum(1 for r in results if r.get("diff") and r["diff"]["n_differ"] > 0), sum(1 for r in results if r.get("diff")), ", ".join("%s %s" % (r["tag"], r["diff"]["n_differ"]) for r in results if r.get("diff"))))
    sd = [(r["tag"], r["side_diff"]["n_differ"], r["other_diff"]["n_differ"]) for r in results if r.get("side_diff")]
    if sd:
        L.append("  history jobs, cycles that differ from the parent on the SCALED side / on the OTHER side: " + ", ".join("%s %d / %d" % x for x in sd))
    sp = [(r["tag"], eq_all(r["splice_eq"])) for r in results if r.get("splice_eq")]
    if sp:
        L.append("  splice check (information, not a criterion: the recombination of two documents that exist against the real one-side run): " + ", ".join("%s %s" % (t, "EQUAL" if ok else "DIFFERENT") for t, ok in sp))
    L.append("  " + info["core"])
    L.append("  " + info["core_setka"])
    walls = [(r["tag"], r.get("wall_s")) for r in results if r.get("wall_s") is not None]
    if walls:
        L.append("  farm wall time per history job (s): " + ", ".join("%s %.0f" % w for w in walls))
    peaks = [(r["tag"], r.get("maxrss_mb")) for r in results if r.get("maxrss_mb") is not None]
    if peaks:
        L.append("  peak memory per history job (MB, ru_maxrss): " + ", ".join("%s %.0f" % w for w in peaks) + "; largest %.0f MB against the T-614 early price of 14964 MB" % max(p for _t, p in peaks))
    L.append("  MemAvailable before each start (GB): " + ", ".join("%s %s" % (t, _f(g, "%.1f", "not started by this invocation")) for t, g in sorted(info["mem"].items())))
    L.append("")
    L += info.get("caveats", [])
    return "\n".join(L) + "\n"


def mini_caveats(alt_legs: int, written_legs: int, written_excluded: int) -> list:
    """The typed caveats of the mini report: a DEBT carries the owning task, a limit of the corpus carries the words."""
    return ["CAVEATS (typed: a DEBT has an owning task id, a limit of the corpus carries the words %s):" % BORDER,
            "  - %s: on OUR tape the WRITTEN hanging-side rule excludes %d of %d legs (the champion carries no stuck day on either side there) and plan champs_ours holds %d legs; no re-run can cure it, the tape has no hang for them." % (
                BORDER, written_excluded, len(S1.PAIRS), written_legs),
            "  - DEBT (owner %s): the ours machinery was judged on the ALT plan (%d legs; the hanging side from the champion's two history noop documents summed), which is NOT the written rule; the duty session decides whether the ours cards of S1g are run on it." % (OWNER, alt_legs),
            "  - %s: the mini-run judges the path of ONE unit and ONE leg; it measures no effect." % BORDER]


def ours_unit(sym: str, name: str, doc: dict, base: dict, money: bool = True) -> dict:
    """The unit of a card on OUR tape (baskets, stuck days, blocks, closed profit; with money the income, floor, yearly ratio and trades of K.cell_metric over the ours window) in the shape of a history unit."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    a, b = T8._ep(S1.OURS_WINDOW[0]), T8._ep(S1.OURS_WINDOW[1])
    x = P0.extras_of(doc, base, (a, b), fields=())
    u = {"sym": sym, "era": "ours", "name": name, "n365": x["n365"], "stuck": x["stuck"], "blocks": x["blocks"], "nolabel": x["nolabel"], "closed": x["closed"], "n_cyc": x["n_cyc"], "kind": KIND_O,
         "stratum": None, "parent": None, "arm_kind": name}
    if money:
        m = K.cell_metric(doc, a, b)
        u.update(income=m["income"], floor=m["floor"], yearly=m["yearly"], trades=m["trades"], endmark=m["income"] - x["closed"])
    return u


def read_card(path: str):
    from python_bridge.catalog import cardfile
    return cardfile.read_json(path)


def cmd_mini(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(dry, wait_hours, log)


def _cmd_mini_impl(dry: bool = False, wait_hours: float = MINI_WAIT_H, log=say) -> int:
    import t514_lever_tournament as K
    import t215_realmoney as rm
    from python_bridge import provenance
    plans = {}
    for name in ("cands", "champs_ours_alt", "champs_ours"):
        p = PLAN_PATH % name
        if not os.path.exists(p):
            raise SystemExit("[T-616] the plan file %s is missing: run --plan %s --write first" % (rel(p), name))
        plans[name] = load_any_plan(p)
    plan_sha = "/".join(S1.file_sha(PLAN_PATH % n)[:8] for n in ("cands", "champs_ours_alt"))
    picked = pick_mini(plans)
    hist_rows = [r for _t, r, _w in picked if r["kind"] == KIND_C]
    rep = g_lint(hist_rows, complete=False)
    leg_sym = [r["sym"] for _t, r, _w in picked if r["kind"] == KIND_O][0]
    leg = plans["champs_ours_alt"]["legs"][leg_sym]
    bad_ours = ours_plan_problems({"kind": KIND_O, "rule": plans["champs_ours_alt"]["rule"], "legs": {leg_sym: leg}, "excluded": {}})
    log("[T-616] mini-run: %d jobs (%s); lint: %d problems on the history rows, %d on the ours leg, plan sha256 %s" % (len(picked), ", ".join(t for t, _r, _w in picked), len(rep["problems"]), len(bad_ours), plan_sha))
    for p in rep["problems"] + bad_ours:
        log("  PROBLEM " + p)
    if rep["problems"] or bad_ours:
        return 2
    if dry:
        for t, r, w in picked:
            log("  %s %s %s %s %s %s" % (t, r["kind"], r["sym"], r["era"], r["arm"], json.dumps(r.get("config_patch") or leg["arms"].get(r["arm"]) or {}, sort_keys=True)[:200]))
        return 0
    rc_code = T14.cmd_check_code()
    if rc_code != 0:
        log("[T-616] REFUSED: --check-code exited %s" % rc_code)
        return 2
    out = log
    farm = T14.SshFarm()

    def run_job(r):
        if r["kind"] == KIND_O:
            return V.with_retry(lambda: ours_leg_run(r["sym"], leg, (r["key"],), remote_max_workers=1, log=out), out=out)
        return V.with_retry(lambda: T14.run_jobs(T14.plan_jobs([r]), 1, True, out=out), out=out)

    def done_fn(r):
        if r["kind"] == KIND_O:
            return ours_card_path(r["sym"], r["key"], (os.path.join(ROOT, os.path.dirname(leg["catalog"])),)) is not None
        return bool(T14.already_written(T14.plan_jobs([r])[0]))
    rc_by_tag = V.mini_flow(picked, farm, run_job, V.mem_gate(MIN_AVAIL_GB, wait_hours * 3600.0, out=out), out=out, done_fn=done_fn,
                            on_start=lambda t, g: V.merge_mem_state(STATE_PATH, plan_sha, {t: g}))
    mem = V.merge_mem_state(STATE_PATH, plan_sha, dict((t, g) for t, _rc, g in rc_by_tag))
    local_core = provenance.core_sha256()[:8]
    core_ok, core_text = V.core_line(local_core, V.farm_core_of(farm))
    sk = setka_core_of(farm)
    core_setka = "core_sha256[:8] of the study-dispatch tree (%s): %s, equal to the local one: %s" % (SETKA_ROOT, sk, "yes" if sk == local_core else "NO")
    core_ok = bool(core_ok and sk == local_core)
    results, why = [], dict((t, w) for t, _r, w in picked)
    base_cache = {}

    def base_of(sym):
        if sym not in base_cache:
            base_cache[sym] = K.champion_card_config(sym)
        return dict(base_cache[sym])
    docs = {}
    for tag, r, _w in picked:
        if r["kind"] != KIND_C:
            continue
        path = S1.farm_path(r)
        docs[tag] = (S1.read_doc_or_none(path), path)
    for tag, r, _w in picked:
        if r["kind"] != KIND_C:
            continue
        doc, path = docs[tag]
        meta = None
        try:
            with io.open(path + ".meta.json", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        pdoc = S1.read_doc_or_none(cand_parent_path(r["sym"], r["era"], r["parent"]))
        parent_cfg = dict(base_of(r["sym"]), **S1.old_draw(r["sym"])["patch"][r["parent"]])
        twin_tag = "H2" if tag == "H1" else "H1"
        d0, d1 = T14.era_window(r["era"])
        wpath = T14.farm_doc_path("s1b", r["sym"], "w16_" + r["parent"].split("_", 1)[1], d0, d1)
        wdoc = S1.read_doc_or_none(wpath)
        j = judge_hist(tag, r, doc, meta, pdoc, parent_cfg, other_doc=docs[twin_tag][0], w16_doc=wdoc)
        if doc is not None and pdoc is not None and wdoc is not None:
            j["splice_eq"] = sides_equal(splice_pair(pdoc, wdoc, r["hang"])[0 if r["arm_kind"] == "hs16" else 1], doc)
            j["lines"].append(splice_check_line("the parent on the other side + the S1b w16 on the %s side against this document" % r["side"], j["splice_eq"]))
        j["numbers"] = []
        if doc is not None:
            j["numbers"].append(V.unit_line("this document", S1.load_unit(path, r["sym"], r["era"], base_of(r["sym"]), True)))
            j["numbers"].append(V.unit_line("its local f_ parent", S1.load_unit(cand_parent_path(r["sym"], r["era"], r["parent"]), r["sym"], r["era"], base_of(r["sym"]), True)))
            j["numbers"].append(V.unit_line("S1b w16 (both sides x1.6)", S1.load_unit(wpath, r["sym"], r["era"], base_of(r["sym"]), True)))
            twin_path = docs[twin_tag][1]
            j["numbers"].append(V.unit_line("the twin arm (%s)" % twin_tag, S1.load_unit(twin_path, r["sym"], r["era"], base_of(r["sym"]), True)))
        results.append(j)
    ours = [(t, r) for t, r, _w in picked if r["kind"] == KIND_O]
    if ours:
        rm.set_profile("robo")
        padded = dict(rm.champion_config(leg_sym, "robo"))
        cfgs = ours_keys_cfgs(leg_sym, leg, ("champion",) + ARMS, padded)
        flags = rm.flags_for("control")
        fps = dict((k, asked_fingerprint(leg_sym, cfgs[k], leg["window"], flags)) for k in cfgs)
        cat = os.path.join(ROOT, leg["catalog"])

        def card_and_doc(key):
            p = None
            for ext in (".json.gz", ".json"):
                if os.path.exists(os.path.join(cat, key + ext)):
                    p = os.path.join(cat, key + ext)
                    break
            if p is None:
                return None, None
            c = read_card(p)
            return c, ours_doc(p)
        cards = dict((k, card_and_doc(k)) for k in ("champion",) + ARMS)
        ref_path = ours_card_path(leg_sym, "champion", (OLD_OURS_CATALOGS[0],))
        ref_card = read_card(ref_path) if ref_path else None
        ref_doc = ours_doc(ref_path) if ref_path else None
        s160_path = ours_card_path(leg_sym, "st160", (OLD_OURS_CATALOGS[0],))
        s160_doc = ours_doc(s160_path) if s160_path else None
        for tag, r in ours:
            key = r["key"]
            c, d = cards[key]
            twin = cards["ls16" if key == "hs16" else "hs16"][1] if key in ARMS else None
            if key == "champion":
                j = judge_ours(tag, key, leg_sym, leg, cfgs[key], padded, c, fps[key], None, d, ref_doc=ref_doc, ref_card=ref_card, ref_label="the T613_S1D champion card")
            else:
                j = judge_ours(tag, key, leg_sym, leg, cfgs[key], padded, c, fps[key], (cards["champion"][0] or {}).get("input_fp"), d, ref_doc=cards["champion"][1], twin_doc=twin)
            if key in ARMS and d is not None and cards["champion"][1] is not None and s160_doc is not None:
                import t599_side_split as SS
                j["splice_eq"] = sides_equal(SS.recombine(cards["champion"][1], s160_doc, (leg["side"][key],)), d)
                j["lines"].append(splice_check_line("the champion control on the other side + the T613_S1D st160 card on the %s side against this card (interleaved driver: the sides share state)" % leg["side"][key], j["splice_eq"]))
            j["numbers"] = []
            if d is not None:
                j["numbers"].append(V.unit_line("this card (OUR tape)", ours_unit(leg_sym, key, d, base_of(leg_sym), True)))
                if key != "champion" and cards["champion"][1] is not None:
                    j["numbers"].append(V.unit_line("the champion control (today)", ours_unit(leg_sym, "champion", cards["champion"][1], base_of(leg_sym), True)))
                if key == "champion" and ref_doc is not None:
                    j["numbers"].append(V.unit_line("the T613_S1D champion card", ours_unit(leg_sym, "champion", ref_doc, base_of(leg_sym), True)))
            results.append(j)
    results.sort(key=lambda j: [t for t, _r, _w in picked].index(j["tag"]))
    for j in results:
        if not core_ok:
            j["fail"].append("the farm core differs from the local core")
            j["ok"] = False
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": T14.tree_digest(T14.local_code_hashes())[:12], "check_rc": rc_code, "plan_sha": plan_sha, "why": why, "mem": mem, "core": core_text,
            "core_setka": core_setka, "ours_cat": rel(os.path.join(ROOT, leg["catalog"])),
            "caveats": mini_caveats(len(plans["champs_ours_alt"]["legs"]), len(plans["champs_ours"]["legs"]), len(plans["champs_ours"]["excluded"]))}
    text = render_mini_g(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return V.mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== statistics (pure functions over units)

def arm_units(units: list, arm: str) -> list:
    return [u for u in units if u.get("arm_kind") == arm]


def block_n(u: dict, label: str) -> int:
    return int((u.get("blocks") or {}).get(label, (0, 0.0))[0])


def tape_start_stats(pairs: list, era: str) -> dict:
    """The baskets (365 days or more) of the parents and of the arms of one era, in all and opened in the TAPE-START half-year of the era's window (T.window_labels): {label, p_first, a_first, p_all, a_all, n}."""
    sel = [p for p in pairs if p[0]["era"] == era]
    lab = T.window_labels(era)[0]
    return {"label": lab, "n": len(sel), "p_first": sum(block_n(p[1], lab) for p in sel), "a_first": sum(block_n(p[0], lab) for p in sel),
            "p_all": sum(p[1]["n365"] for p in sel), "a_all": sum(p[0]["n365"] for p in sel)}


def tape_start_lines(pairs: list) -> list:
    """Per era and in all: the share of the parent's baskets opened in the tape-start half-year, the share of the REDUCTION of baskets carried by it, and the reduction of the baskets opened AFTER it."""
    L, tot = [], {"p_first": 0, "a_first": 0, "p_all": 0, "a_all": 0}
    for era in S1.ERAS:
        s = tape_start_stats(pairs, era)
        if not s["n"]:
            continue
        for k in tot:
            tot[k] += s[k]
        L.append(tape_start_line(era + " " + s["label"], s))
    if len(L) > 1:
        L.append(tape_start_line("both eras (tape-start half-year of each)", tot))
    return ["tape-start half-year share (baskets of the parent opened in the first half-year of the window, and what carries the reduction):"] + ["    " + x for x in L] if L else []


def tape_start_line(label: str, s: dict) -> str:
    red = s["p_all"] - s["a_all"]
    first_red = s["p_first"] - s["a_first"]
    after_p, after_a = s["p_all"] - s["p_first"], s["a_all"] - s["a_first"]
    return "%s: parent baskets opened there %d of %d (share %s); the reduction %d of %d is carried by it (share %s); baskets opened after it %d -> %d (reduction %s)" % (
        label, s["p_first"], s["p_all"], _f(S1.ratio_of(s["p_first"], s["p_all"]), "%.2f"), first_red, red, _f(S1.ratio_of(first_red, red), "%.2f") if red > 0 else "n/a (no reduction)",
        after_p, after_a, _f((after_p - after_a) / float(after_p), "%.3f") if after_p > 0 else "n/a")


def block_contribs(pairs: list) -> dict:
    """{(pair, era, half-year label): baskets of the parent minus baskets of the arm} summed over the units of the block (the t612 episode block = pair x window x half-year of the open date); baskets with no open
    time go to the label 'nolabel'."""
    out = {}
    for a, p in pairs:
        for lab in set(a.get("blocks") or {}) | set(p.get("blocks") or {}):
            k = (a["sym"], a["era"], lab)
            out[k] = out.get(k, 0) + block_n(p, lab) - block_n(a, lab)
        nl = (p.get("nolabel") or (0, 0.0))[0] - (a.get("nolabel") or (0, 0.0))[0]
        if nl:
            k = (a["sym"], a["era"], "nolabel")
            out[k] = out.get(k, 0) + nl
    return dict((k, v) for k, v in out.items() if v)


def top_block_lines(pairs: list, share: float = 0.5, top: int = 5) -> list:
    """How many blocks carry the reduction: the smallest number of pair x era x half-year blocks whose reductions add to at least `share` of the total reduction, and the `top` blocks by their reduction."""
    c = block_contribs(pairs)
    total = sum(c.values())
    if not c:
        return ["blocks: no basket differs between the arms and their parents"]
    gain = sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0])))
    pos = sum(v for _k, v in gain if v > 0)
    lines = ["blocks (pair x era x half-year of the open date): %d blocks differ; total reduction %d (blocks with fewer baskets in the arm add %d, with more %d)" % (
        len(c), total, pos, -sum(v for _k, v in gain if v < 0))]
    if total > 0:
        acc, n = 0, 0
        for _k, v in gain:
            if v <= 0:
                break
            acc += v
            n += 1
            if acc >= share * total - S1.EPS:
                break
        lines.append("    the %d largest blocks add to %d, at least %.0f percent of the total reduction" % (n, acc, 100.0 * share))
    lines.append("    top %d: %s" % (top, ", ".join("%s %s %s %+d" % (k[0], k[1], k[2], v) for k, v in gain[:top])))
    return lines


def hang_split_lines(pairs: list) -> list:
    """The reduction of baskets split by the hanging side of the unit (buy / sell): units, baskets parent -> arm, reduction."""
    L = []
    for h in SIDES:
        sel = [p for p in pairs if p[0].get("hang") == h]
        if not sel:
            L.append("hanging side %s: no unit" % h)
            continue
        r, b, a = V.red_of(sel, "n365")
        L.append("hanging side %s: %d units, baskets %s -> %s, reduction %s" % (h, len(sel), V.num(b), V.num(a), _f(r)))
    return ["buy / sell split of the hanging side: " + "; ".join(L)]


def segment_lines(pairs: list) -> list:
    """The segment decomposition every item prints: the era split, the buy / sell split of the hanging side, the tape-start half-year share and the few blocks that carry the reduction."""
    return [V.by_era_line("basket reduction", pairs, "n365")] + hang_split_lines(pairs) + tape_start_lines(pairs) + top_block_lines(pairs)


def same_margin(tri: list, share: float):
    """reduction of the arm minus share x the reduction of w16, both against the parent on the same units (a DIFFERENCE, never a ratio); None when w16 does not reduce (the reading is then undefined)."""
    st = V.same_stat(tri) if tri else None
    if st is None or not gt(st[1], 0.0):
        return None
    return st[0] - share * st[1]


# ============================================================================== the predictions of predict_1024side, scored by their own text

TEXT = {24: "S1g hs16 reduces baskets of 365 days or more by at least 10.4 percent, i.e. at least 60 percent of w16's 17.3 (pooled over units and both eras, adaptive route, against the f_ parent)",
        25: "S1g ls16 reduces baskets by less than half of w16's reduction, i.e. under 8.7 percent",
        26: "S1g hs16 loses closed profit at most 70 percent of what w16 loses on the same units",
        27: "S1g hs16's trades ratio to the parent is closer to 1.0 than w16's"}


def item_g(i, text, hit, value, alts=None, **facts):
    return V.item_v(i, text, hit, value, alts, **facts)


def split_if_differ(it: dict, text_hit, same_hit) -> dict:
    if text_hit is not None and same_hit is not None and text_hit != same_hit:
        it["split"] = True
        it["alts"].insert(0, "SPLIT: the written bar reads %s, the same-units reading %s - both printed, neither chosen" % (S1.word(text_hit), S1.word(same_hit)))
    return it


def pred24(hs: list, parents: dict, w16: dict) -> dict:
    pm = S1.pair_units(hs, parents)
    if not pm:
        return item_g(24, TEXT[24], None, "no hs16 unit with a parent", [])
    r, b, a = V.red_of(pm, "n365")
    text_hit = None if r is None else ge(r, P24_DROP)
    tri = V.same_unit_triples(pm, w16)
    st = V.same_stat(tri) if tri else None
    m = same_margin(tri, P24_SHARE)
    same_hit = None if m is None else ge(m, 0.0)
    alts = ["baskets %d -> %d on %d units; written bar: reduction >= %.3f (= %.2f x w16's %.3f)" % (b, a, len(pm), P24_DROP, P24_SHARE, W16_REDUCTION)]
    if st is not None:
        alts.append("SAME UNITS (%d units with an S1b w16 document): hs16 reduction %s, w16 reduction %s, hs16 minus %.2f x w16 = %s points (bar >= 0) -> %s" % (
            len(tri), _f(st[0]), _f(st[1]), P24_SHARE, _f(None if m is None else 100.0 * m, "%.1f"), "n/a (w16 does not reduce)" if m is None else ("HIT" if same_hit else "MISS")))
        alts.append(V.loo_line("hs16 minus %.2f x w16 on the same units" % P24_SHARE, V.loo_rows(tri, lambda ps: same_margin(ps, P24_SHARE), lambda v: ge(v, 0.0))))
    else:
        alts.append("SAME UNITS: no S1b w16 document for these parents")
    alts.append(V.loo_line("hs16 reduction against the written %.3f" % P24_DROP, V.loo_rows(pm, lambda ps: V.red_of(ps, "n365")[0], lambda v: ge(v, P24_DROP))))
    alts += segment_lines(pm)
    it = item_g(24, TEXT[24], text_hit, "hs16 reduction %s against the written bar %.3f; on the same units %s" % (_f(r), P24_DROP, "n/a" if st is None else "%s against w16 %s" % (_f(st[0]), _f(st[1]))), alts)
    return split_if_differ(it, text_hit, same_hit)


def pred25(ls: list, parents: dict, w16: dict) -> dict:
    pm = S1.pair_units(ls, parents)
    if not pm:
        return item_g(25, TEXT[25], None, "no ls16 unit with a parent", [])
    r, b, a = V.red_of(pm, "n365")
    text_hit = None if r is None else lt(r, P25_BELOW)
    tri = V.same_unit_triples(pm, w16)
    st = V.same_stat(tri) if tri else None
    m = same_margin(tri, P25_SHARE)
    same_hit = None if m is None else lt(m, 0.0)
    alts = ["baskets %d -> %d on %d units; written bar: reduction < %.3f (= %.1f x w16's %.3f)" % (b, a, len(pm), P25_BELOW, P25_SHARE, W16_REDUCTION)]
    if st is not None:
        alts.append("SAME UNITS (%d units with an S1b w16 document): ls16 reduction %s, w16 reduction %s, ls16 minus %.1f x w16 = %s points (bar < 0) -> %s" % (
            len(tri), _f(st[0]), _f(st[1]), P25_SHARE, _f(None if m is None else 100.0 * m, "%.1f"), "n/a (w16 does not reduce)" if m is None else ("HIT" if same_hit else "MISS")))
        alts.append(V.loo_line("ls16 minus %.1f x w16 on the same units (bar < 0)" % P25_SHARE, V.loo_rows(tri, lambda ps: same_margin(ps, P25_SHARE), lambda v: lt(v, 0.0))))
    else:
        alts.append("SAME UNITS: no S1b w16 document for these parents")
    alts.append(V.loo_line("ls16 reduction against the written %.3f (bar: below)" % P25_BELOW, V.loo_rows(pm, lambda ps: V.red_of(ps, "n365")[0], lambda v: lt(v, P25_BELOW))))
    alts += segment_lines(pm)
    it = item_g(25, TEXT[25], text_hit, "ls16 reduction %s against the written bar %.3f (below); on the same units %s" % (_f(r), P25_BELOW, "n/a" if st is None else "%s against w16 %s" % (_f(st[0]), _f(st[1]))), alts)
    return split_if_differ(it, text_hit, same_hit)


def closed_losses(tri: list) -> tuple:
    """(loss of the arm, loss of w16): closed profit of the parent minus closed profit of the arm / of w16, summed over the same units (positive = a loss)."""
    return sum(t[1]["closed"] - t[0]["closed"] for t in tri), sum(t[1]["closed"] - t[2]["closed"] for t in tri)


def pred26(hs: list, parents: dict, w16: dict) -> dict:
    pm = S1.pair_units(hs, parents)
    tri = V.same_unit_triples(pm, w16)
    if not tri:
        return item_g(26, TEXT[26], None, "no hs16 unit with both a parent and an S1b w16 document", [])
    la, lw = closed_losses(tri)
    hit = None if not gt(lw, 0.0) else le(la, P26_SHARE * lw)
    alts = ["closed profit (cycles closed inside the window), parent minus arm, summed over %d units: hs16 %.0f, w16 %.0f (a positive number is a loss)%s" % (
        len(tri), la, lw, ("; hs16 loses %.1f percent of what w16 loses (bar <= %.0f)" % (100.0 * la / lw, 100.0 * P26_SHARE)) if gt(lw, 0.0) else "; w16 does NOT lose closed profit on these units: the item is not scorable")]
    alts.append("units where closed profit is lower than the parent's: hs16 %d, w16 %d of %d; end mark apart: sum over the units of (arm minus parent) hs16 %s, w16 %s" % (
        sum(1 for t in tri if t[0]["closed"] < t[1]["closed"]), sum(1 for t in tri if t[2]["closed"] < t[1]["closed"]), len(tri),
        ("%.0f" % sum(t[0]["endmark"] - t[1]["endmark"] for t in tri)) if all(t[0].get("endmark") is not None and t[1].get("endmark") is not None for t in tri) else "n/a",
        ("%.0f" % sum(t[2]["endmark"] - t[1]["endmark"] for t in tri)) if all(t[2].get("endmark") is not None and t[1].get("endmark") is not None for t in tri) else "n/a"))
    rows = []
    for sym in sorted({t[0]["sym"] for t in tri}):
        rest = [t for t in tri if t[0]["sym"] != sym]
        if not rest:
            rows.append("%s: no unit left" % sym)
            continue
        a_, w_ = closed_losses(rest)
        rows.append("%s %s" % (sym, "undefined (w16 loses nothing)" if not gt(w_, 0.0) else ("%.0f of %.0f -> %s" % (a_, w_, "HIT" if le(a_, P26_SHARE * w_) else "MISS"))))
    alts.append("leave-one-pair-out (hs16 loss of w16 loss -> the bar): " + "; ".join(rows))
    for era in S1.ERAS:
        sel = [t for t in tri if t[0]["era"] == era]
        if sel:
            a_, w_ = closed_losses(sel)
            alts.append("%s: hs16 loss %.0f, w16 loss %.0f over %d units" % (era, a_, w_, len(sel)))
    for h in SIDES:
        sel = [t for t in tri if t[0].get("hang") == h]
        if sel:
            a_, w_ = closed_losses(sel)
            alts.append("hanging side %s: hs16 loss %.0f, w16 loss %.0f over %d units" % (h, a_, w_, len(sel)))
    return item_g(26, TEXT[26], hit, "hs16 closed-profit loss %.0f, w16 %.0f over %d units%s" % (la, lw, len(tri), ("; share %.2f (bar <= %.2f)" % (la / lw, P26_SHARE)) if gt(lw, 0.0) else ""), alts)


def trades_closeness(tri: list):
    """(ratio of hs16 trades to the parent's, ratio of w16's, |hs16 - 1| , |w16 - 1|) over the same units that carry trades in all three documents; None when there is none or the parents have no trade."""
    t3 = [t for t in tri if all(t[i].get("trades") is not None for i in range(3))]
    pt = sum(t[1]["trades"] for t in t3)
    if not t3 or not pt:
        return None
    ra, rw = sum(t[0]["trades"] for t in t3) / float(pt), sum(t[2]["trades"] for t in t3) / float(pt)
    return ra, rw, abs(ra - 1.0), abs(rw - 1.0), len(t3), pt


def pred27(hs: list, parents: dict, w16: dict) -> dict:
    pm = S1.pair_units(hs, parents)
    tri = V.same_unit_triples(pm, w16)
    if not tri:
        return item_g(27, TEXT[27], None, "no hs16 unit with both a parent and an S1b w16 document", [])
    c = trades_closeness(tri)
    if c is None:
        return item_g(27, TEXT[27], None, "trades not computed (run --score without --no-money) or the parents have no trade", [])
    ra, rw, da, dw, n, pt = c
    alts = ["trades over %d units: parents %d, hs16 ratio %s, w16 ratio %s; distance from 1.0: hs16 %s, w16 %s" % (n, pt, _f(ra), _f(rw), _f(da), _f(dw))]
    rows = []
    for sym in sorted({t[0]["sym"] for t in tri}):
        rest = [t for t in tri if t[0]["sym"] != sym]
        c2 = trades_closeness(rest) if rest else None
        rows.append("%s %s" % (sym, "n/a" if c2 is None else ("%s vs %s -> %s" % (_f(c2[2]), _f(c2[3]), "HIT" if lt(c2[2], c2[3]) else "MISS"))))
    alts.append("leave-one-pair-out (|hs16 - 1| vs |w16 - 1| -> strictly closer): " + "; ".join(rows))
    for era in S1.ERAS:
        sel = [t for t in tri if t[0]["era"] == era]
        c3 = trades_closeness(sel) if sel else None
        if c3:
            alts.append("%s: hs16 ratio %s, w16 ratio %s over %d units" % (era, _f(c3[0]), _f(c3[1]), c3[4]))
    for h in SIDES:
        sel = [t for t in tri if t[0].get("hang") == h]
        c4 = trades_closeness(sel) if sel else None
        if c4:
            alts.append("hanging side %s: hs16 ratio %s, w16 ratio %s over %d units" % (h, _f(c4[0]), _f(c4[1]), c4[4]))
    return item_g(27, TEXT[27], lt(da, dw), "hs16 trades ratio %s (distance %s) against w16 %s (distance %s) over %d units" % (_f(ra), _f(da), _f(rw), _f(dw), n), alts)


def mark_incomplete_g(items: list, missing: dict) -> list:
    """An item whose documents are not all there keeps its numbers and loses its word (the reading so far is printed beside it)."""
    for it in items:
        miss = sum(missing.get(k, 0) for k in NEEDS.get(it["id"], ()))
        if miss > 0:
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (miss, V.word_v(it)))
            it["incomplete"] = True
    return items


def decision_lines_g(items: list) -> list:
    """The decision rules written in predict_1024side, applied to the scored items; a rule whose item is incomplete, split or not scorable is printed as pending."""
    by = dict((i["id"], i) for i in items)

    def h(i):
        it = by.get(i)
        return None if (it is None or it.get("incomplete") or it.get("split")) else it["hit"]
    h24, h26 = h(24), h(26)
    if h24 is False or h26 is False:
        r1 = "does not apply"
    elif h24 and h26:
        r1 = "APPLIES"
    else:
        r1 = "PENDING"
    r2 = "does not apply" if (h24 is False or h26 is True) else ("APPLIES" if (h24 is True and h26 is False) else "PENDING")
    r3 = "PENDING" if h24 is None else ("APPLIES" if h24 is False else "does not apply")
    return ["(24) and (26) hold -> 'step on the hanging side only' is the better lever and becomes the proposal (the price from the ours cards): " + r1,
            "(24) holds, (26) fails -> no price advantage, the one-side lever is only a smaller dose: " + r2,
            "(24) fails -> the hang reduction needs both sides: " + r3,
            "a SEARCH is not designed by any outcome; nothing here changes a live bot or a champion."]


def score_all(data: dict) -> list:
    hs, ls, parents, w16 = arm_units(data["cands"], "hs16"), arm_units(data["cands"], "ls16"), data["parents"], data["w16"]
    items = [pred24(hs, parents, w16), pred25(ls, parents, w16), pred26(hs, parents, w16), pred27(hs, parents, w16)]
    return mark_incomplete_g(items, data.get("missing") or {})


def score_counts(items: list) -> tuple:
    return V.score_counts(items)


def caveat_lines(data: dict) -> list:
    """The typed caveats of the score report."""
    L = ["CAVEATS (typed: a DEBT has an owning task id, a limit of the corpus carries the words %s):" % BORDER,
         "  - %s: the 112 units are 7 pairs x 8 parents x 2 eras of ONE tape per era; the hang of a unit is a few price episodes, so the pooled reduction rests on a handful of blocks (printed under every item)." % BORDER,
         "  - %s: the hanging side is read from the parent's OWN document, so the unit's side is chosen by the very run the arm is compared with; the rule is structural (no name list) but a unit with a large hang on one side is "
         "the unit where the reduction has room to appear." % BORDER]
    if data.get("ours_note"):
        L.append("  - " + data["ours_note"])
    if data.get("splice_checks") is not None:
        n_ok = sum(1 for _r, eq in data["splice_checks"] if eq_all(eq))
        L.append("  - DEBT (owner %s): the splice is exact only while the two sides of a run do not couple (per_side driver, deposit 10 million, no stop-out); it is judged on the %d spliced documents that have a farm document (%d EQUAL), "
                 "the other units are the splice alone until the S1g plans are run or the sample is widened." % (OWNER, len(data["splice_checks"]), n_ok))
        L.append("  - %s: the ours path runs the interleaved driver (flags --interleaved --use-ledger-sweep), where the sides share state: no splice is made for ours, the ours legs need the farm run." % BORDER)
        if data.get("splice_failed"):
            f = data["splice_failed"][0]
            L.append("  - DEBT (owner %s): %d units could not be spliced because a source document is missing (first: %s %s %s)." % (OWNER, len(data["splice_failed"]), f["sym"], f["era"], f.get("parent") or "champion"))
    if data.get("drift"):
        L.append("  - DEBT (owner %s): the plan file differs from the plan the written rule produces now (%d differences, first: %s): re-emit the plan before any word of this report is used." % (OWNER, len(data["drift"]), data["drift"][0]))
    return L


# ============================================================================== the splice: hs16 / ls16 built from the documents that exist (zero engine time)

SPLICE_REPORT = os.path.join(ROOT, "docs", "reports", "T616_oneside_splice.txt")
SPLICE_CACHE = os.path.join(LOG_DIR, "splice_units.json")


def splice_pair(twin: dict, arm: dict, hang: str) -> tuple:
    """(hs16 document, ls16 document): the w16 document on the HANGING side and the parent on the other side / the w16 document on the other side and the parent on the hanging side
    (scripts/t599_side_split.recombine: the per-side curves and the cycles of each direction taken from one document or the other).  Exact only while the two sides of a run do not couple."""
    import t599_side_split as SS
    return SS.recombine(twin, arm, (hang,)), SS.recombine(twin, arm, (other_side(hang),))


def sides_equal(a: dict, b: dict) -> dict:
    """{'cycles': {side: bool}, 'curves': {side: bool}}: the cycles of each direction and the hourly per-side curves of two run documents, equal or not."""
    import t599_side_split as SS
    return {"cycles": dict((s, canon(cycles_of_side(a, s)) == canon(cycles_of_side(b, s))) for s in SIDES),
            "curves": dict((s, (a.get("sides") or {}).get(SS.SIDE_KEY[s]) == (b.get("sides") or {}).get(SS.SIDE_KEY[s])) for s in SIDES)}


def eq_all(eq) -> bool:
    return bool(eq) and all(eq["cycles"].values()) and all(eq["curves"].values())


def splice_check_line(label: str, eq: dict) -> str:
    return "    SPLICE CHECK (information, not a criterion) %s: cycles equal buy %s sell %s; hourly curves equal buy %s sell %s -> %s" % (
        label, "yes" if eq["cycles"]["buy"] else "NO", "yes" if eq["cycles"]["sell"] else "NO", "yes" if eq["curves"]["buy"] else "NO", "yes" if eq["curves"]["sell"] else "NO",
        "EQUAL" if eq_all(eq) else "DIFFERENT")


def splice_sources(row: dict) -> tuple:
    """(twin path, arm path) of the documents a row is recombined from: a candidate from its f_ parent (local pool) and its S1b w16 farm document, a champion cell from the S1d farm noop and the S1d st160."""
    d0, d1 = T14.era_window(row["era"])
    if row["kind"] == KIND_C:
        return cand_parent_path(row["sym"], row["era"], row["parent"]), T14.farm_doc_path("s1b", row["sym"], "w16_" + row["parent"].split("_", 1)[1], d0, d1)
    return champ_noop_path(row["sym"], row["era"]), T14.farm_doc_path("s1d", row["sym"], "st160", d0, d1)


class Splicer:
    """Builds both spliced documents of every unit of the S1g plans once, scores them like a farm document (baskets, stuck days, blocks, closed profit; with money the income, floor, yearly ratio and trades)
    and compares each with the farm document of the same row where that exists.  `load(path)` is the loader of S1.units_of_rows for the S1g paths."""

    def __init__(self, rows, base_of, money, reader=None, unit_fn=None, money_fn=None, farm_doc_of=None, cache=None, stamp_fn=None):
        self.by_unit, self.by_path = {}, {}
        for r in rows:
            self.by_unit.setdefault(self.ukey(r), {})[r["arm_kind"]] = r
            self.by_path[S1.farm_path(r)] = r
        self.base_of, self.money = base_of, money
        self.reader = reader or T.read_doc
        self.unit_fn, self.money_fn = unit_fn or S1.unit_from_doc, money_fn or S1.money_of
        self.farm_doc_of = farm_doc_of or (lambda r: S1.read_doc_or_none(S1.farm_path(r)))
        self.cache = cache if cache is not None else {}
        self.stamp_fn = stamp_fn or self.stamp
        self.done, self.checks, self.failed = {}, [], []

    @staticmethod
    def ukey(r: dict) -> tuple:
        return (r["kind"], r["sym"], r["era"], r.get("parent") or "champion")

    def load(self, path: str):
        r = self.by_path[path]
        k = self.ukey(r)
        if k not in self.done:
            self.done[k] = self.build(k)
        return self.done[k].get(r["arm_kind"])

    def stamp(self, row: dict) -> list:
        out = []
        for p in splice_sources(row):
            st = os.stat(p)
            out.append([st.st_size, st.st_mtime_ns])
        return out

    def cache_key(self, r: dict) -> str:
        return "|".join([r["kind"], r["sym"], r["era"], r["arm"], str(self.money)])

    def meta_of(self, r: dict, stamp: list) -> dict:
        return {"stamp": stamp, "fp": S1.extractor_fp(), "rule": rule_fp(), "hang": r["hang"], "side": r["side"]}

    @staticmethod
    def unit_from_entry(e: dict) -> dict:
        return dict(e["u"], **(e.get("m") or {}), endmark=((e["m"]["income"] - e["u"]["closed"]) if e.get("m") else None))

    def build(self, k: tuple) -> dict:
        rows = self.by_unit[k]
        first = next(iter(rows.values()))
        try:
            stamp = self.stamp_fn(first)
        except OSError:
            self.failed.append(first)
            return {}
        farm = dict((ak, self.farm_doc_of(r)) for ak, r in sorted(rows.items()))
        hits = {}
        for ak, r in rows.items():
            e = self.cache.get(self.cache_key(r))
            if e and e.get("meta") == self.meta_of(r, stamp):
                hits[ak] = e
        if len(hits) == len(rows) and all(fd is None for fd in farm.values()):
            return dict((ak, self.unit_from_entry(e)) for ak, e in hits.items())
        twin_p, arm_p = splice_sources(first)
        try:
            twin, arm = self.reader(twin_p), self.reader(arm_p)
        except (OSError, ValueError, EOFError):
            self.failed.append(first)
            return {}
        docs = dict(zip(ARMS, splice_pair(twin, arm, first["hang"])))
        del twin, arm
        out = {}
        for ak, r in sorted(rows.items()):
            if farm[ak] is not None:
                self.checks.append((r, sides_equal(docs[ak], farm[ak])))
            if ak in hits:
                out[ak] = self.unit_from_entry(hits[ak])
                continue
            u = self.unit_fn(docs[ak], r["sym"], r["era"], self.base_of(r["sym"]))
            m = self.money_fn(docs[ak], r["era"]) if self.money else None
            self.cache[self.cache_key(r)] = {"meta": self.meta_of(r, stamp), "u": u, "m": m}
            out[ak] = self.unit_from_entry(self.cache[self.cache_key(r)])
        return out


def load_splice_cache(path: str = None) -> dict:
    return load_hang_cache(path or SPLICE_CACHE)


def save_splice_cache(cache: dict, path: str = None) -> None:
    save_hang_cache(cache, path or SPLICE_CACHE)


def default_plans() -> dict:
    """The plans the scorer reads: the S1g plans from logs/t616 (emitted from the files when absent), the S1b and S1d plans of the model, the ours plans (None when not written)."""
    plans = {}
    for k in ("cands", "champs_hist"):
        p = PLAN_PATH % k
        plans[k] = S1.load_plan(p) if os.path.exists(p) else build_plan(k)[0]
    for k in ("s1b", "s1d"):
        p = S1.PLAN_PATH % k
        plans[k] = S1.load_plan(p) if os.path.exists(p) else S1.build_plan(k)[0]
    for k in ("champs_ours", "champs_ours_alt"):
        p = PLAN_PATH % k
        plans[k] = load_any_plan(p) if os.path.exists(p) else None
    return plans


def load_splice(money: bool, log=say, plans=None, base_of=None, splicer_kw=None, census=None) -> dict:
    """The data of the scorer with the S1g units SPLICED (no S1g farm document is read as a unit; each is read only for the check).  {as load_g, 'splice_checks', 'splice_failed'}."""
    if base_of is None:
        import t514_lever_tournament as K
        cache = {}

        def base_of(sym):
            if sym not in cache:
                cache[sym] = K.champion_card_config(sym)
            return cache[sym]
    plans = plans if plans is not None else default_plans()
    kw = dict(splicer_kw or {})
    sc = kw.pop("cache", None)
    own_cache = sc is None
    sc = load_splice_cache() if own_cache else sc
    sp = Splicer(list(plans["cands"]) + list(plans["champs_hist"]), base_of, money, cache=sc, **kw)

    def loader(path, sym, era, base, m, cache_dir=None):
        return sp.load(path) if path in sp.by_path else S1.load_unit(path, sym, era, base, m)
    try:
        data = load_g(money, log, plans=plans, base_of=base_of, loader=loader, census=census, ours_loader=lambda p, b, m: [])
    finally:
        if own_cache:
            save_splice_cache(sc)
    data["splice_checks"], data["splice_failed"] = sp.checks, sp.failed
    return data


def splice_check_lines(checks: list) -> list:
    """The judged check of the splice: every spliced document that has a farm document of the S1g plan, compared cycle for cycle and curve for curve."""
    n = len(checks)
    if not n:
        return ["SPLICE CHECK against the farm documents of the S1g plans: no farm document exists yet, the splice stands alone (DEBT, see the caveats)"]
    ok = [r for r, eq in checks if eq_all(eq)]
    bad = [(r, eq) for r, eq in checks if not eq_all(eq)]
    cyc = sum(1 for _r, eq in checks if all(eq["cycles"].values()))
    cur = sum(1 for _r, eq in checks if all(eq["curves"].values()))
    L = ["SPLICE CHECK against the farm documents of the S1g plans: %d spliced documents have a farm document: cycles equal on both sides in %d, hourly curves equal on both sides in %d, EQUAL in all in %d, DIFFERENT in %d" % (n, cyc, cur, len(ok), len(bad))]
    for r, eq in bad[:5]:
        L.append("    DIFFERENT: %s %s %s: cycles %s, curves %s" % (r["sym"], r["era"], r["arm"], eq["cycles"], eq["curves"]))
    L.append("    equal: " + (", ".join("%s %s %s" % (r["sym"], r["era"], r["arm"]) for r in ok[:12]) + (" ..." if len(ok) > 12 else "") if ok else "none"))
    return L


# ============================================================================== loading the documents and the report

def attach_meta(units: list, rows: list) -> list:
    """The side, hanging side and kind of every unit from its plan row (units_of_rows keeps only name / parent / arm_kind)."""
    by = dict(((r["sym"], r["era"], r["arm"]), r) for r in rows)
    for u in units:
        r = by.get((u["sym"], u["era"], u["name"]))
        if r is not None:
            u["side"], u["hang"] = r.get("side"), r.get("hang")
    return units


def load_ours(plans: dict, base_of, money: bool, doc_of=None, path_of=None) -> list:
    """[{rule, sym, hang, units: {key: unit or None}}] of every leg of the two ours plans: the cards of the T616 catalog (champion control, hs16, ls16), the T613_S1D champion and st160 as the old control and the
    w16 comparator.  A leg with no card at all is listed with empty units (it is not run yet)."""
    doc_of = doc_of or ours_doc
    path_of = path_of or ours_card_path
    out = []
    for name in ("champs_ours", "champs_ours_alt"):
        plan = plans.get(name)
        if not plan:
            continue
        for sym in [s for s in S1.PAIRS if s in plan["legs"]]:
            leg = plan["legs"][sym]
            cat = os.path.join(ROOT, leg["catalog"])
            units = {}
            for key in ("champion",) + ARMS:
                p = path_of(sym, key, (os.path.dirname(cat),))
                d = doc_of(p) if p else None
                units[key] = ours_unit(sym, key, d, base_of(sym), money) if d else None
            for key, label in (("champion", "old_champion"), ("st160", "st160")):
                p = path_of(sym, key, (OLD_OURS_CATALOGS[0],))
                d = doc_of(p) if p else None
                units[label] = ours_unit(sym, key, d, base_of(sym), money) if d else None
            out.append({"rule": plan["rule"], "sym": sym, "hang": leg["hang"], "units": units})
    return out


def ours_note(plans: dict) -> str:
    p = plans.get("champs_ours")
    if p is None:
        return "%s: the plan champs_ours is not written" % BORDER
    if not p["legs"]:
        ex = p.get("excluded") or {}
        return ("%s: on OUR tape the WRITTEN hanging-side rule excludes %d of %d legs (%s): the champions carry no stuck day on either side there, so there are no ours cards of S1g under the written rule" % (
            BORDER, len(ex), len(S1.PAIRS), ", ".join("%s %s" % (s, v.get("why")) for s, v in sorted(ex.items())) or "none listed"))
    return "the written ours plan holds %d legs (excluded: %s)" % (len(p["legs"]), ", ".join(sorted(p.get("excluded") or {})) or "none")


def cand_census(rows_on_disk: list):
    """(rep, drift): the census of the written rule over all 112 units, and the differences between the plan on disk and the plan the rule produces now."""
    plan, _notes, rep = build_plan("cands")
    return rep, missing_unit_problems(rows_on_disk, plan)


def load_g(money: bool, log=say, plans=None, base_of=None, loader=None, parent_loader=None, census=None, ours_loader=None) -> dict:
    """The units of the S1g plans, the local f_ parents, the S1b w16 farm documents of the same parents (the same-units comparator), the champions' S1d noop / st160, and the ours cards.
    {'cands', 'parents', 'w16', 'hist', 's1d', 'ours', 'missing', 'census', 'drift', 'plans', 'ours_note'}."""
    if base_of is None:
        import t514_lever_tournament as K
        cache = {}

        def base_of(sym):
            if sym not in cache:
                cache[sym] = K.champion_card_config(sym)
            return cache[sym]
    if plans is None:
        plans = default_plans()
    cu, mc = S1.units_of_rows(plans["cands"], base_of, money, loader=loader, log=log)
    attach_meta(cu, plans["cands"])
    load_parent = parent_loader or S1.load_unit
    parents, wanted = {}, set()
    for r in plans["cands"]:
        k = (r["sym"], r["era"], r["parent"])
        if k in wanted:
            continue
        wanted.add(k)
        pu = load_parent(cand_parent_path(r["sym"], r["era"], r["parent"]), r["sym"], r["era"], base_of(r["sym"]), money)
        if pu is not None:
            parents[k] = pu
    b_rows = [r for r in plans["s1b"] if r.get("arm_kind") == "w16" and (r["sym"], r["era"], r["parent"]) in wanted]
    wu, mw = S1.units_of_rows(b_rows, base_of, money, loader=loader, log=log)
    w16 = dict(((u["sym"], u["era"], u["parent"]), u) for u in wu)
    hu, mh = S1.units_of_rows(plans["champs_hist"], base_of, money, loader=loader, log=log)
    attach_meta(hu, plans["champs_hist"])
    su, ms = S1.units_of_rows([r for r in plans["s1d"] if r["arm"] in ("noop", "st160")], base_of, money, loader=loader, log=log)
    s1d = dict(((u["sym"], u["era"], u["name"]), u) for u in su)
    ours = (ours_loader or load_ours)(plans, base_of, money)
    if census is None:
        census = cand_census(plans["cands"]) if plans.get("cands") else (new_report(), [])
    rep, drift = census
    miss = {"hs16": sum(1 for r in mc if r.get("arm_kind") == "hs16"), "ls16": sum(1 for r in mc if r.get("arm_kind") == "ls16"), "parents": len(wanted) - len(parents), "w16": len(mw)}
    return {"plans": plans, "cands": cu, "parents": parents, "w16": w16, "hist": hu, "s1d": s1d, "ours": ours, "missing": miss, "missing_hist": len(mh), "missing_s1d": len(ms), "census": rep, "drift": drift,
            "ours_note": ours_note(plans)}


def hist_pairs(data: dict, arm: str) -> list:
    """[(champion arm unit, S1d noop of the cell)] for arm in hs16 / ls16 / st160 (the w16 comparator of the champions)."""
    if arm == "st160":
        arms = [u for k, u in data["s1d"].items() if k[2] == "st160"]
    else:
        arms = [u for u in data["hist"] if u.get("arm_kind") == arm]
    out = []
    for u in sorted(arms, key=lambda x: (x["sym"], x["era"])):
        n = data["s1d"].get((u["sym"], u["era"], "noop"))
        if n is not None:
            out.append((u, n))
    return out


def ours_pair_lines(data: dict) -> list:
    """The ours tables: first each arm (and the st160 comparator) pooled over the legs of its plan rule, then one table per leg with its hanging side; the control is the T616 champion card, else the T613_S1D one."""
    per_leg, pooled = [], {}
    for leg in data["ours"]:
        u = leg["units"]
        ctl = u.get("champion") or u.get("old_champion")
        if ctl is None:
            per_leg.append("ours %s (%s rule): no champion card yet" % (leg["sym"], leg["rule"]))
            continue
        for lab in ("hs16", "ls16", "st160"):
            arm = u.get(lab)
            if arm is not None:
                pooled.setdefault((leg["rule"], lab), []).append((arm, ctl))
                per_leg += S1.paired_lines("PAIRED: ours %s, %s against the champion control (%s) on OUR tape; hanging side %s, rule %s; closed profit and end mark apart" % (
                    leg["sym"], lab, "T616 control" if u.get("champion") else "T613_S1D control", leg["hang"], leg["rule"]), [(arm, ctl)])
                per_leg.append("")
    L = []
    for (rule, lab), prs in sorted(pooled.items()):
        L += S1.paired_lines("PAIRED: ours %s against the champion control on OUR tape, %d legs pooled (rule %s); closed profit and end mark apart" % (lab, len(prs), rule), prs)
        L.append("")
    return L + per_leg


def render_score(items: list, data: dict, info: dict) -> str:
    miss = data["missing"]
    splice = info.get("mode") == "splice"
    got = "spliced" if splice else "read"
    if splice:
        title = "T-616 S1g SPLICE (zero engine time): predictions (24)-(27) of predict_1024side read on the RECOMBINATION of the parent document and the w16 document per side - NOT a farm measurement"
        src = ("from the f_ parent documents of logs/t485_hist/pool and the S1b w16 farm documents (candidates), the S1d noop and st160 farm documents (champions on history), each pair recombined per side by "
               "scripts/t599_side_split.recombine (the hanging side of the unit from the w16 document, the other side from the parent), and the plan files logs/t616/plan_<name>.json (sha256 %s)" % info["plan_sha"])
    else:
        title = "T-616 S1g: predictions (24)-(27) of predict_1024side SCORED BY THEIR OWN TEXT, with the paired tables and the segments"
        src = ("from the farm documents of logs/t614_farm_pool/{s1g,s1gc} (and the S1b w16 and the S1d noop / st160 farm documents as the same-units comparators), the local f_ parent documents of logs/t485_hist/pool, "
               "the ours cards of run_catalog/T616_ONESIDE{,_ALT} and the plan files logs/t616/plan_<name>.json (sha256 %s)" % info["plan_sha"])
    L = [title,
         "%s: written %s (by date) by `python -X utf8 scripts/t616_oneside.py %s%s` %s; script md5 %s; prediction: docs/tasks.yaml T-616 predict_1024side (09:43 24.10, written before any run of S1g)." % (
             PROV, info["when"], "--splice" if splice else "--score", info["flags"], src, info["md5"]),
         ""]
    L += census_lines(data["census"], "POPULATION of the written hanging-side rule over the candidates")
    L.append("DOCUMENTS: hs16 %d %s, %d missing; ls16 %d %s, %d missing; f_ parents (local) %d read, %d missing; S1b w16 comparator %d read, %d missing; champions on history: S1g %d %s, %d missing, S1d noop / st160 %d read, %d missing; "
             "ours legs with a plan %d" % (len(arm_units(data["cands"], "hs16")), got, miss["hs16"], len(arm_units(data["cands"], "ls16")), got, miss["ls16"], len(data["parents"]), miss["parents"], len(data["w16"]), miss["w16"],
                                           len(data["hist"]), got, data.get("missing_hist", 0), len(data["s1d"]), data.get("missing_s1d", 0), len(data["ours"])))
    if splice:
        L += splice_check_lines(data.get("splice_checks") or [])
    L.append("A prediction whose documents are not all there is scored on those that are and says how many; one with none is NOT SCORABLE, never a MISS.  SPLIT = the written bar and the same-units reading give different words.")
    L.append("")
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], V.word_v(it), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    n = score_counts(items)
    L += ["", "SCORE: %d HIT, %d MISS, %d incomplete, %d split, %d not scorable of %d items" % (n + (len(items),)), ""]
    L.append("DECISION RULES of predict_1024side:")
    L += ["  " + x for x in decision_lines_g(items)]
    L.append("")
    parents, w16 = data["parents"], data["w16"]
    for arm in ARMS:
        pr = S1.pair_units(arm_units(data["cands"], arm), parents)
        if not pr:
            continue
        L += V.table_lines("PAIRED: %s against its f_ parent on the same window (S1g; %s)" % (arm, "the parent is a LOCAL document, the arm a SPLICED one" if splice else "the parent is a LOCAL document, the arm a farm one: parity proved in T-614 and in the S1d noop check of stage 1"), pr)
        L.append("")
        tri = V.same_unit_triples(pr, w16)
        if tri:
            L += V.table_lines("PAIRED (comparator): w16 (S1b, both sides x1.6) against the same f_ parents on the SAME %d units as %s" % (len(tri), arm), [(t[2], t[1]) for t in tri])
            L.append("")
            L += V.table_lines("PAIRED: %s against w16 on the SAME %d units (the arm over the comparator: what the one side buys or costs against both sides)" % (arm, len(tri)), [(t[0], t[2]) for t in tri])
            L.append("")
    L.append("CHAMPIONS ON HISTORY (information, not part of any word; the parent is the S1d noop of the cell, the comparator the S1d st160):")
    for arm in ("hs16", "ls16", "st160"):
        pr = hist_pairs(data, arm)
        if pr:
            L += V.table_lines("PAIRED: champion %s against the S1d noop on the same window (%d cells)" % (arm, len(pr)), pr)
            L.append("")
    L.append("CHAMPIONS ON OUR TAPE (information; the legs of the plans that were run):")
    ol = ours_pair_lines(data)
    L += ol if ol else ["  no ours card of S1g exists yet. " + data.get("ours_note", "")]
    L.append("")
    L += caveat_lines(data)
    L += info.get("tail", [])
    return "\n".join(L) + "\n"


def cmd_splice(no_money: bool = False, write: str = None, log=say) -> int:
    """The scorer on the SPLICED units (zero engine time): the same items, tables and segments, the splice check against whatever S1g farm documents exist, written to docs/reports/T616_oneside_splice.txt."""
    with S1.cached_cards():
        data = load_splice(not no_money, log)
    items = score_all(data)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": (" --no-money" if no_money else ""), "md5": script_md5(), "mode": "splice",
            "plan_sha": "/".join(S1.file_sha(PLAN_PATH % k)[:8] if os.path.exists(PLAN_PATH % k) else "-" for k in PLAN_NAMES)}
    text = render_score(items, data, info)
    with io.open(write or SPLICE_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


def cmd_score(no_money: bool = False, write: str = None, log=say) -> int:
    with S1.cached_cards():
        data = load_g(not no_money, log)
    items = score_all(data)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": (" --no-money" if no_money else ""), "md5": script_md5(),
            "plan_sha": "/".join(S1.file_sha(PLAN_PATH % k)[:8] if os.path.exists(PLAN_PATH % k) else "-" for k in PLAN_NAMES)}
    text = render_score(items, data, info)
    with io.open(write or SCORE_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data)

_GB = {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 10, "mult_stop_base_buy": 8, "mult_stop_base_sell": 8, "max_spread": 40}


def _tag(sym: str, i: int) -> str:
    return "%s%04d" % (sym[:3].lower(), i)


def _fake_c(n_par: int = 2):
    """(base_of, fresh_of, levp_of) for the 7 pairs with n_par parents each: parent i of a pair is f_<sym3><i:04d>, its draw patch moves the buy step to 20 + 2 i and the buy stop to 4 + i."""
    def base_of(sym):
        return dict(_GB)

    def fresh_of(sym):
        return {"patch": dict(("f_" + _tag(sym, i), {"grid_step_base_pips_buy": 20 + 2 * i, "mult_stop_base_buy": 4 + i}) for i in range(n_par)), "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}

    def levp_of(sym):
        return {"chosen": ["champion"] + ["w13_" + _tag(sym, i) for i in range(n_par)], "parent_of": dict(("w13_" + _tag(sym, i), "f_" + _tag(sym, i)) for i in range(n_par))}
    return base_of, fresh_of, levp_of


def _hang_c(sym: str, era: str, par: str) -> dict:
    """Parent 0 hangs on the BUY side, parent 1 on the SELL side; AUDCAD mid parent 0 has no stuck day at all (zero), EURCAD early parent 1 has equal stuck days (tie)."""
    if sym == "AUDCAD" and era == "mid" and par.endswith("0000"):
        return {"buy": 0.0, "sell": 0.0}
    if sym == "EURCAD" and era == "early" and par.endswith("0001"):
        return {"buy": 7.0, "sell": 7.0}
    return {"buy": 100.0, "sell": 10.0} if par.endswith("0000") else {"buy": 5.0, "sell": 50.0}


def _hang_h(sym: str, era: str) -> dict:
    """Champion cells: buy hangs everywhere except GBPCAD early (zero) and USDJPY mid (sell)."""
    if sym == "GBPCAD" and era == "early":
        return {"buy": 0.0, "sell": 0.0}
    if sym == "USDJPY" and era == "mid":
        return {"buy": 1.0, "sell": 3.0}
    return {"buy": 9.0, "sell": 2.0}


def _no_problems(sym, cfg):
    return []


def _plans_c(n_par: int = 2, problems=_no_problems):
    base_of, fresh_of, levp_of = _fake_c(n_par)
    rows, notes, rep = plan_cands(base_of, fresh_of, levp_of, _hang_c, problems=problems)
    return rows, notes, rep, base_of, fresh_of


def _t_rule(check, near) -> None:
    check(side_of_direction(1) == "buy" and side_of_direction(-1) == "sell", "side_of_direction: 1 is buy, -1 is sell")
    for bad in (0, None, 2, "1", -2, 1.5):
        try:
            side_of_direction(bad)
            check(False, "side_of_direction must refuse %r" % (bad,))
        except ValueError:
            pass
    h = 24.0
    cyc = lambda d, days: {"direction": d, "lifetime_hours": days * h}                                              # noqa: E731
    st = stuck_by_side([cyc(1, 100), cyc(1, 180), cyc(1, 181), cyc(-1, 200), cyc(-1, 400)])
    check(near(st["buy"], 1.0) and near(st["sell"], 20.0 + 220.0), "stuck_by_side: days beyond day 180 per direction, a cycle of exactly 180 days adds nothing, an open cycle counts at its age: %s" % st)
    check(stuck_by_side([]) == {"buy": 0.0, "sell": 0.0} and stuck_by_side(None) == {"buy": 0.0, "sell": 0.0}, "stuck_by_side: no cycles, no stuck days")
    st2 = stuck_by_side([{"direction": 1, "lifetime_hours": None}, {"direction": -1}, {"direction": 1, "lifetime_hours": 181 * h}])
    check(st2 == {"buy": 1.0, "sell": 0.0}, "stuck_by_side: a cycle with no lifetime counts as 0 days: %s" % st2)
    try:
        stuck_by_side([cyc(1, 5), {"direction": 0, "lifetime_hours": 10.0}])
        check(False, "a short cycle of an unknown direction must still be refused")
    except ValueError:
        pass
    check(near(stuck_by_side([cyc(1, 180.0001)])["buy"], 0.0001, 1e-6) and stuck_by_side([cyc(1, 179.9999)])["buy"] == 0.0, "stuck_by_side: the threshold is day 180")
    check(hanging_side({"buy": 10.0, "sell": 5.0}) == ("buy", None) and hanging_side({"buy": 5.0, "sell": 10.0}) == ("sell", None), "hanging_side: the LARGER sum")
    check(hanging_side({"buy": 0.0, "sell": 0.0}) == (None, "zero") and hanging_side({"buy": 3.0, "sell": 3.0}) == (None, "tie"), "hanging_side: zero on both sides and a tie have no hanging side, told apart")
    check(hanging_side({"buy": 0.0, "sell": 1e-9}) == ("sell", None) and hanging_side({"buy": 1e-9, "sell": 0.0}) == ("buy", None), "hanging_side: the smallest positive sum is already a hanging side")
    check(other_side("buy") == "sell" and other_side("sell") == "buy", "other_side")
    check(sum_stuck([{"buy": 1.0, "sell": 2.0}, {"buy": 3.0, "sell": 4.0}]) == {"buy": 4.0, "sell": 6.0}, "sum_stuck")
    fp = rule_fp()
    check(len(fp) == 12 and all(c in "0123456789abcdef" for c in fp) and fp == rule_fp(), "rule_fp: twelve hex characters, stable")


def _t_cache(check, near) -> None:
    with tempfile.TemporaryDirectory() as td:
        doc_path = os.path.join(td, "AUDCAD_f_x_2010-05-20_2014-12-01.json.gz")
        with io.open(doc_path, "w", encoding="utf-8") as f:
            f.write("x")
        calls = []

        def reader(p):
            calls.append(p)
            return {"cycles_raw": [{"direction": 1, "lifetime_hours": 200 * 24.0}, {"direction": -1, "lifetime_hours": 190 * 24.0}]}
        cache = {}
        a = hang_stats(doc_path, cache, reader, "fp1")
        b = hang_stats(doc_path, cache, reader, "fp1")
        check(a == b == {"buy": 20.0, "sell": 10.0} and len(calls) == 1, "hang_stats: a second reading comes from the cache, not from the document: %s" % calls)
        a["buy"] = 999.0
        b["buy"] = 555.0
        check(hang_stats(doc_path, cache, reader, "fp1")["buy"] == 20.0 and len(calls) == 1, "hang_stats: the caller gets a copy (fresh or from the cache), the cache is not changed through it")
        hang_stats(doc_path, cache, reader, "fp2")
        check(len(calls) == 2, "hang_stats: another rule fingerprint reads the document again")
        os.utime(doc_path, ns=(1, 12345))
        hang_stats(doc_path, cache, reader, "fp2")
        check(len(calls) == 3, "hang_stats: a document of another mtime (the same size) is read again")
        with io.open(doc_path, "w", encoding="utf-8") as f:
            f.write("xy")
        os.utime(doc_path, ns=(1, 12345))
        hang_stats(doc_path, cache, reader, "fp2")
        check(len(calls) == 4, "hang_stats: a document of another size (the same mtime) is read again")
        cp = os.path.join(td, "sub", "cache.json")
        save_hang_cache(cache, cp)
        back = load_hang_cache(cp)
        check(back == json.loads(json.dumps(cache)) and len(back) == 1 and list(back.values())[0]["stuck"] == {"buy": 20.0, "sell": 10.0}, "the hang cache is written and read back")
        with io.open(cp, "w", encoding="utf-8") as f:
            f.write("{broken")
        check(load_hang_cache(cp) == {} and load_hang_cache(os.path.join(td, "none.json")) == {}, "a broken or absent cache is an empty one")
        with io.open(cp, "w", encoding="utf-8") as f:
            f.write("[1]")
        check(load_hang_cache(cp) == {}, "a cache that is not a dict is an empty one")
        check(hang_stats(doc_path, {}, lambda p: {"cycles_raw": None})["buy"] == 0.0, "hang_stats: a document with no cycles has no stuck day (default rule fingerprint)")


def _t_arms(check, near) -> None:
    cfg = dict(_GB)
    check(side_patch(cfg, "buy") == {"grid_step_base_pips_buy": 32} and side_patch(cfg, "sell") == {"grid_step_base_pips_sell": 48}, "side_patch: step x1.6 of ONE side (20 -> 32, 30 -> 48)")
    check(side_patch(cfg, "buy", 2.0) == {"grid_step_base_pips_buy": 40} and K_ONE == 1.6, "side_patch: the factor is the argument, default 1.6")
    check(side_patch({"grid_step_base_pips_buy": 2}, "buy", 0.5) == {"grid_step_base_pips_buy": 2} and side_patch({"grid_step_base_pips_buy": 3}, "buy", 0.5) == {"grid_step_base_pips_buy": 2}, "side_patch: the step is never scaled below the 2-pip floor")

    check(side_patch({"grid_step_base_pips_buy": 1}, "buy") == {"grid_step_base_pips_buy": 2} and side_patch({"grid_step_base_pips_buy": 2}, "buy") == {"grid_step_base_pips_buy": 3}
          and side_patch({"grid_step_base_pips_buy": 22}, "buy") == {"grid_step_base_pips_buy": 35} and side_patch({"grid_step_base_pips_buy": 28}, "buy") == {"grid_step_base_pips_buy": 45}, "side_patch: the t514 rounding with the 2-pip floor (1 -> 2, 2 -> 3, 22 -> 35, 28 -> 45)")
    check(side_patch({"grid_step_base_pips_sell": 30}, "buy") == {} and side_patch({"grid_step_base_pips_buy": 0}, "buy") == {} and side_patch({"grid_step_base_pips_buy": None}, "buy") == {}, "side_patch: a side with no step field gives nothing")
    check(side_patch(cfg, "buy") == {k: v for k, v in S1.geom_patch(cfg, 1.6).items() if k.endswith("_buy")}, "side_patch is the buy half of the w16 formula of t613_stage1")
    arms = one_side_arms(cfg, "buy")
    check(arms == {"hs16": ({"grid_step_base_pips_buy": 32}, "buy"), "ls16": ({"grid_step_base_pips_sell": 48}, "sell")}, "one_side_arms: hs16 on the hanging side, ls16 on the other: %s" % arms)
    arms2 = one_side_arms(cfg, "sell")
    check(arms2 == {"hs16": ({"grid_step_base_pips_sell": 48}, "sell"), "ls16": ({"grid_step_base_pips_buy": 32}, "buy")}, "one_side_arms: the hanging side sell")
    union = dict(arms["hs16"][0])
    union.update(arms["ls16"][0])
    check(union == S1.geom_patch(cfg, K_ONE), "hs16 and ls16 together are exactly the w16 formula")
    check(arm_problem(cfg, arms) == "" and "no step on the sell side" in arm_problem({"grid_step_base_pips_buy": 20}, one_side_arms({"grid_step_base_pips_buy": 20}, "buy"))
          and "no step on the buy side" in arm_problem({"grid_step_base_pips_sell": 20}, one_side_arms({"grid_step_base_pips_sell": 20}, "sell")), "arm_problem: a side with no step makes the unit unbuildable and says which arm and side")
    check("equals the old value 20" in arm_problem({"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 48}, {"hs16": ({"grid_step_base_pips_buy": 20}, "buy"), "ls16": ({"grid_step_base_pips_sell": 48}, "sell")}),
          "arm_problem: a scaled step equal to the old one makes the arm change nothing")


def _t_plans(check, near) -> None:
    rows, notes, rep, base_of, fresh_of = _plans_c()
    check(rep["units"] == 28 and len(rep["excluded"]) == 2 and rep["kept"] == 26 and len(rows) == 52 and rep["dropped"] == [], "plan_cands: 7 pairs x 2 parents x 2 eras = 28 units, 2 excluded, 26 kept, 2 arms each = 52 rows: %s" % ((rep["units"], len(rep["excluded"]), rep["kept"], len(rows)),))
    ex = dict(((x[0], x[1], x[2]), x[3]) for x in rep["excluded"])
    check(ex == {("AUDCAD", "mid", "f_aud0000"): "zero", ("EURCAD", "early", "f_eur0001"): "tie"}, "plan_cands: the unit with no stuck day and the unit with a tie are excluded, each with its reason: %s" % ex)
    check(rep["hang"] == {"buy": 13, "sell": 13} and rep["hang_by_era"] == {"early": {"buy": 7, "sell": 6}, "mid": {"buy": 6, "sell": 7}}, "plan_cands: the buy / sell split of the hanging side of the units that remain, in all and by era: %s %s" % (rep["hang"], rep["hang_by_era"]))
    check(any("AUDCAD mid f_aud0000: EXCLUDED - no stuck day on either side" in n for n in notes) and any("EURCAD early f_eur0001: EXCLUDED - the two sides carry the same stuck days" in n for n in notes), "plan_cands: every exclusion is said in the notes")
    aud = [r for r in rows if r["sym"] == "AUDCAD"]
    check([(r["era"], r["arm_kind"]) for r in aud[:4]] == [("early", "hs16"), ("early", "ls16"), ("early", "hs16"), ("early", "ls16")] and [r["parent"] for r in aud[:4]] == ["f_aud0000", "f_aud0000", "f_aud0001", "f_aud0001"]
          and [(r["era"], r["arm_kind"]) for r in aud[4:]] == [("mid", "hs16"), ("mid", "ls16")], "plan_cands: order by pair, parent, era, arm; the excluded unit leaves no row: %s" % [(r["era"], r["arm_kind"], r["parent"]) for r in aud])
    r0 = aud[0]
    check(r0["arm"] == "hs16_aud0000" and r0["config_patch"] == {"grid_step_base_pips_buy": 32, "mult_stop_base_buy": 4} and r0["scaled"] == {"grid_step_base_pips_buy": 32} and r0["side"] == "buy" and r0["hang"] == "buy"
          and r0["stuck_buy"] == 100.0 and r0["stuck_sell"] == 10.0, "plan_cands hs16 row of a buy-hanging parent: the parent's draw patch with the BUY step x1.6 (20 -> 32), nothing else: %s" % r0)
    r1 = aud[1]
    check(r1["arm"] == "ls16_aud0000" and r1["config_patch"] == {"grid_step_base_pips_buy": 20, "mult_stop_base_buy": 4, "grid_step_base_pips_sell": 48} and r1["scaled"] == {"grid_step_base_pips_sell": 48} and r1["side"] == "sell" and r1["hang"] == "buy",
          "plan_cands ls16 row of the same parent: the SELL step x1.6 (30 -> 48): %s" % r1)
    r2 = aud[2]
    check(r2["arm"] == "hs16_aud0001" and r2["config_patch"] == {"grid_step_base_pips_buy": 22, "mult_stop_base_buy": 5, "grid_step_base_pips_sell": 48} and r2["side"] == "sell" and r2["hang"] == "sell",
          "plan_cands hs16 row of a sell-hanging parent scales the SELL step: %s" % r2)
    r3 = aud[3]
    check(r3["arm"] == "ls16_aud0001" and r3["config_patch"] == {"grid_step_base_pips_buy": 35, "mult_stop_base_buy": 5} and r3["scaled"] == {"grid_step_base_pips_buy": 35} and r3["side"] == "buy",
          "plan_cands ls16 row of a sell-hanging parent scales the BUY step of the parent's own config (22 -> 35): %s" % r3)
    check(all(r["sub"] == "s1g" and r["kind"] == "s1g" and r["static"] is False and r["interleaved"] is False and r["champion"] == "CAT/abcd1234" and r["notes"] == [] for r in rows), "plan_cands rows: sub, kind, adaptive route, the champion of the draw")
    check(sum(1 for r in rows if r["arm_kind"] == "hs16") == sum(1 for r in rows if r["arm_kind"] == "ls16") == 26 and sum(1 for r in rows if r["era"] == "early") == 26, "plan_cands: both arms hold the same units")
    # the verification sample
    sam = sample_rows(rows)
    cells = sorted(set((r["sym"], r["era"]) for r in sam))
    check(len(cells) == 14 and len(sam) == 28 and all(r["sample"] is True for r in sam) and all(not r.get("sample") for r in rows), "sample_rows: one unit per (pair, era) cell, both arms, tagged sample, the full plan untouched: %d rows, %d cells" % (len(sam), len(cells)))
    pick = dict(((r["sym"], r["era"]), r["parent"]) for r in sam)
    check(pick[("GBPCAD", "early")] == "f_gbp0000" and pick[("AUDCAD", "mid")] == "f_aud0001" and pick[("EURCAD", "early")] == "f_eur0000" and pick[("USDJPY", "mid")] == "f_usd0000",
          "sample_rows: the unit with the larger hang of the cell (parent 0 hangs by 100 days, parent 1 by 50; the excluded unit cannot be chosen): %s" % sorted(pick.items())[:4])
    tie_rows = [dict(r, stuck_buy=5.0, stuck_sell=5.0) for r in rows if r["sym"] == "AUDCAD" and r["era"] == "early"]
    check(set(r["parent"] for r in sample_rows(tie_rows)) == {"f_aud0000"}, "sample_rows: on a tie the first unit in plan order")
    sell_big = [dict(r, stuck_buy=1.0, stuck_sell=500.0) if r["parent"] == "f_aud0001" else r for r in rows if r["sym"] == "AUDCAD" and r["era"] == "early"]
    check(set(r["parent"] for r in sample_rows(sell_big)) == {"f_aud0001"}, "sample_rows: the larger of the two sums of a unit counts, whichever side it is")
    check(sample_notes(sam)[0] == "SAMPLE unit AUDCAD early f_aud0000: hanging side buy (stuck days buy 100.0 sell 10.0)" and len(sample_notes(sam)) == 14, "sample_notes: one line per unit")
    check(PLAN_NAMES[1] == "cands_sample", "the sample plan is the second plan")
    # a unit whose arm cannot be built is dropped with its partner
    bf = lambda sym: dict((k, v) for k, v in _GB.items() if k != "grid_step_base_pips_sell")                          # noqa: E731
    _b, fresh_of2, levp_of2 = _fake_c()
    rows_ns, notes_ns, rep_ns = plan_cands(bf, fresh_of2, levp_of2, _hang_c)
    check(len(rows_ns) == 0 and len(rep_ns["dropped"]) == 26 and rep_ns["kept"] == 0 and len(rep_ns["excluded"]) == 2 and all("no step on the sell side" in d[3] or "no step on the buy side" in d[3] for d in rep_ns["dropped"]) and any("UNIT DROPPED (both arms)" in n for n in notes_ns),
          "plan_cands: a config with no sell step cannot carry both arms: the unit is dropped WITH its partner, counted and said (the two excluded units are not dropped): %s" % ((len(rows_ns), len(rep_ns["dropped"])),))
    rows_bad, notes_bad, rep_bad = plan_cands(_b, fresh_of2, levp_of2, _hang_c, problems=lambda s, c: ["boom"] if (s == "GBPCAD" and c.get("grid_step_base_pips_sell") == 48) else [])
    check(len(rep_bad["dropped"]) == 4 and len(rows_bad) == 52 - 8 and rep_bad["kept"] == 22 and any("GBPCAD early f_gbp0000: UNIT DROPPED (both arms) - ls16: the patched config is invalid: boom" in n for n in notes_bad)
          and any("GBPCAD mid f_gbp0001: UNIT DROPPED (both arms) - hs16: the patched config is invalid: boom" in n for n in notes_bad) and not [r for r in rows_bad if r["sym"] == "GBPCAD"],
          "plan_cands: a patched config the engine refuses drops the unit with both arms (the sell step 48 is in ls16 of a buy-hanging and in hs16 of a sell-hanging parent): %s" % (rep_bad["dropped"],))
    seen = []
    plan_cands(_b, fresh_of2, levp_of2, _hang_c, problems=lambda s, c: seen.append((s, c.get("grid_step_base_pips_buy"), c.get("grid_step_base_pips_sell"), c.get("max_spread"), c.get("mult_stop_base_buy"))) or [])
    check(seen[0] == ("AUDCAD", 32, 30, 40, 4) and seen[1] == ("AUDCAD", 20, 48, 40, 4) and len(seen) == 26 * 2, "plan_cands: validate() is asked of the champion's config WITH the whole patch of each arm: %s" % seen[:2])
    # champions on history
    hrows, hnotes, hrep = plan_champs_hist(lambda s: dict(_GB), lambda s: ("CAT", "abcd1234ffff"), _hang_h, problems=_no_problems)
    check(hrep["units"] == 14 and len(hrep["excluded"]) == 1 and hrep["kept"] == 13 and len(hrows) == 26 and hrep["hang"] == {"buy": 12, "sell": 1} and hrep["hang_by_era"]["mid"] == {"buy": 6, "sell": 1} and hrep["hang_by_era"]["early"] == {"buy": 6, "sell": 0},
          "plan_champs_hist: 7 pairs x 2 eras = 14 cells, GBPCAD early excluded, 13 x 2 arms = 26 rows: %s" % ((hrep["units"], hrep["kept"], len(hrows), hrep["hang"]),))
    h0 = hrows[0]
    check(h0["sym"] == "AUDCAD" and h0["era"] == "early" and h0["arm"] == "hs16" and h0["arm_kind"] == "hs16" and h0["config_patch"] == {"grid_step_base_pips_buy": 32} and h0["scaled"] == {"grid_step_base_pips_buy": 32} and h0["sub"] == "s1gc" and h0["kind"] == "s1gc"
          and h0["champion"] == "CAT/abcd1234" and h0["static"] is False and h0["hang"] == "buy" and h0["side"] == "buy", "plan_champs_hist: the row is the arm name, the patch is the one scaled field: %s" % h0)
    uj = [r for r in hrows if r["sym"] == "USDJPY" and r["era"] == "mid"]
    check([(r["arm"], r["side"]) for r in uj] == [("hs16", "sell"), ("ls16", "buy")] and uj[0]["config_patch"] == {"grid_step_base_pips_sell": 48} and uj[1]["config_patch"] == {"grid_step_base_pips_buy": 32}, "plan_champs_hist: a sell-hanging cell scales the sell step with hs16: %s" % [(r["arm"], r["config_patch"]) for r in uj])
    check(any("GBPCAD early champion: EXCLUDED" in n for n in hnotes), "plan_champs_hist: the exclusion is said")
    hrows2, _hn2, hrep2 = plan_champs_hist(lambda s: dict(_GB), lambda s: ("CAT", "abcd1234ffff"), _hang_h, problems=lambda s, c: ["boom"] if s == "USDJPY" else [])
    check(sorted((d[0], d[1]) for d in hrep2["dropped"]) == [("USDJPY", "early"), ("USDJPY", "mid")] and len(hrows2) == 22 and hrep2["kept"] == 11 and any("USDJPY mid champion: UNIT DROPPED (both arms) - hs16: the patched config is invalid: boom" in n for n in _hn2),
          "plan_champs_hist: a cell whose patched config the engine refuses is dropped with both arms, counted and said: %s" % (hrep2["dropped"],))
    seen_h = []
    plan_champs_hist(lambda s: dict(_GB), lambda s: ("CAT", "abcd1234ffff"), _hang_h, problems=lambda s, c: seen_h.append((s, c.get("grid_step_base_pips_buy"), c.get("grid_step_base_pips_sell"))) or [])
    check(seen_h[0] == ("AUDCAD", 32, 30) and seen_h[1] == ("AUDCAD", 20, 48) and len(seen_h) == 13 * 2, "plan_champs_hist: validate() is asked of the champion's config WITH the patch of each arm: %s" % seen_h[:2])
    hnost = plan_champs_hist(lambda s: dict((k, v) for k, v in _GB.items() if k != "grid_step_base_pips_sell"), lambda s: ("CAT", "abcd1234ffff"), _hang_h)
    check(len(hnost[0]) == 0 and len(hnost[2]["dropped"]) == 13 and "no step on the sell side" in hnost[2]["dropped"][0][3] or "no step on the buy side" in hnost[2]["dropped"][0][3], "plan_champs_hist: a champion with no sell step cannot carry both arms")
    # champions on OUR tape
    legs_h = lambda sym: {"buy": 0.0, "sell": 0.0} if sym in ("AUDCAD", "EURCAD") else ({"buy": 5.0, "sell": 5.0} if sym == "GBPCAD" else ({"buy": 3.0, "sell": 9.0} if sym == "USDJPY" else {"buy": 9.0, "sell": 3.0}))    # noqa: E731
    plan, pn, prep = plan_champs_ours(lambda s: dict(_GB), legs_h, "ours-card", OURS_CATALOG, problems=_no_problems)
    check(plan["kind"] == "s1g_ours" and plan["rule"] == "ours-card" and sorted(plan["excluded"]) == ["AUDCAD", "EURCAD", "GBPCAD"] and plan["excluded"]["AUDCAD"]["why"] == "zero" and plan["excluded"]["GBPCAD"]["why"] == "tie"
          and sorted(plan["legs"]) == ["GBPCHF", "NZDCHF", "USDCAD", "USDJPY"] and prep["kept"] == 4 and len(prep["excluded"]) == 3 and prep["hang"] == {"buy": 3, "sell": 1} and prep["hang_by_era"] == {}, "plan_champs_ours: zero and tie legs are excluded with their reasons, 4 legs remain: %s %s" % (sorted(plan["legs"]), plan["excluded"]))
    check(any("AUDCAD ours champion: EXCLUDED - no stuck day on either side" in n for n in pn) and any("GBPCAD ours champion: EXCLUDED - the two sides carry the same stuck days" in n for n in pn), "plan_champs_ours: the zero leg and the tie leg are told apart in the notes: %s" % pn[:3])
    leg = plan["legs"]["GBPCHF"]
    check(leg["hang"] == "buy" and leg["arms"] == {"hs16": {"grid_step_base_pips_buy": 32}, "ls16": {"grid_step_base_pips_sell": 48}} and leg["side"] == {"hs16": "buy", "ls16": "sell"} and leg["window"] == list(S1.OURS_WINDOW)
          and leg["catalog"] == "run_catalog/T616_ONESIDE/GBPCHF" and leg["study"] == STUDY and leg["st160"] == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48} and leg["stuck_buy"] == 9.0, "plan_champs_ours: the arms are the halves of the S1d st160 patch: %s" % leg)
    check(plan["legs"]["USDJPY"]["arms"] == {"hs16": {"grid_step_base_pips_sell": 48}, "ls16": {"grid_step_base_pips_buy": 32}} and plan["legs"]["USDJPY"]["side"] == {"hs16": "sell", "ls16": "buy"}, "plan_champs_ours: a sell-hanging leg scales the sell step with hs16")
    plan_a, _na, _ra = plan_champs_ours(lambda s: dict(_GB), legs_h, "history-alt", OURS_CATALOG_ALT, problems=_no_problems)
    check(plan_a["rule"] == "history-alt" and plan_a["legs"]["GBPCHF"]["catalog"] == "run_catalog/T616_ONESIDE_ALT/GBPCHF", "plan_champs_ours: the alt plan has its own catalog")
    plan_i, ni, ri = plan_champs_ours(lambda s: dict(_GB), lambda s: {"buy": 9.0, "sell": 3.0}, "ours-card", OURS_CATALOG, problems=lambda s, c: ["boom"] if (s == "NZDCHF" and c.get("grid_step_base_pips_sell") == 48 and c.get("grid_step_base_pips_buy") == 20) else [])
    check("NZDCHF" in plan_i["excluded"] and plan_i["excluded"]["NZDCHF"]["why"] == "arm" and "ls16: the patched config is invalid: boom" in plan_i["excluded"]["NZDCHF"]["detail"] and len(plan_i["legs"]) == 6 and len(ri["dropped"]) == 1 and any("NZDCHF ours champion: LEG DROPPED" in n for n in ni),
          "plan_champs_ours: an invalid config drops the leg, counted and said")
    plan_s, ns_, rs_ = plan_champs_ours(lambda s: dict(_GB), lambda s: {"buy": 9.0, "sell": 3.0}, "ours-card", OURS_CATALOG, problems=lambda s, c: ["boom"] if (s == "NZDCHF" and c.get("grid_step_base_pips_sell") == 48 and c.get("grid_step_base_pips_buy") == 32) else [])
    check("NZDCHF" in plan_s["excluded"] and plan_s["excluded"]["NZDCHF"]["detail"] == "the S1d plan holds no st160 patch for this leg" and len(plan_s["legs"]) == 6, "plan_champs_ours: a leg whose st160 patch the engine refuses has no patch to halve and is excluded, said so")
    nost = lambda s: dict((k, v) for k, v in _GB.items() if k != "grid_step_base_pips_sell")                          # noqa: E731
    plan_n, nn, rn = plan_champs_ours(nost, lambda s: {"buy": 9.0, "sell": 3.0}, "ours-card", OURS_CATALOG, problems=_no_problems)
    check(not plan_n["legs"] and all(v["why"] == "arm" for v in plan_n["excluded"].values()) and any("the st160 patch carries no step on the sell side" in v["detail"] for v in plan_n["excluded"].values()), "plan_champs_ours: a leg whose st160 patch has no sell step cannot carry ls16")
    check(n_jobs([1, 2, 3]) == 3 and n_jobs(plan) == 8 and n_jobs({"legs": {}}) == 0, "n_jobs: rows, or two arms per ours leg")
    check("1 legs" not in plan_summary(plan) and "4 legs x 2 arms = 8 farm cards (+ 4 champion controls); 3 legs excluded" in plan_summary(plan) and plan_summary(rows[:3]).endswith("= 3 jobs") and "s1g hs16 early" in plan_summary(rows), "plan_summary")
    lines = census_lines(rep, "plan cands")
    check(lines[0].startswith("plan cands: 28 considered, 2 EXCLUDED by the written rule (1 with no stuck day on either side, 1 with equal stuck days), 0 dropped with a reason, 26 remain") and lines[1] == "hanging side of the 26 units that remain: buy 13 / sell 13 (early 7/6, mid 6/7)",
          "census_lines: the counts and the buy / sell split: %s" % lines)
    check("4 dropped with a reason" in census_lines(rep_bad)[0] and "0 dropped with a reason" in lines[0], "census_lines: the dropped units are counted: %s" % census_lines(rep_bad)[0])
    check(split_text(prep) == "hanging side of the 4 units that remain: buy 3 / sell 1", "split_text: no era split for the ours legs: %s" % split_text(prep))
    try:
        build_plan("zzz", {})
        check(False, "an unknown plan name must stop")
    except SystemExit:
        pass
    # build_plan routes to the plan functions with the files of the repository
    g = globals()
    names = ("plan_cands", "plan_champs_hist", "plan_champs_ours", "load_hang_cache", "save_hang_cache", "hang_stats", "ours_hang_written")
    real = dict((n, g[n]) for n in names)
    got, saved = [], []
    import t485_reserve as R2
    import t514_lever_tournament as K2
    try:
        g["plan_cands"] = lambda b, f, lv, h, *a: got.append(("c", b is K2.champion_card_config, f is S1.old_draw, lv("AUDCAD"), h("AUDCAD", "early", "f_x"))) or ("C", ["n"], new_report())
        g["plan_champs_hist"] = lambda b, r, h, *a: got.append(("h", b is K2.champion_card_config, r is R2.champion_ref, h("AUDCAD", "mid"))) or ("H", [], new_report())
        g["plan_champs_ours"] = lambda b, h, rule, cat, *a: got.append(("o", b is K2.champion_card_config, rule, cat, h("AUDCAD"))) or ("O", [], new_report())
        g["hang_stats"] = lambda path, cache, reader=None, fp=None: {"buy": 1.0, "sell": 2.0} if "/pool/" in path.replace("\\", "/") else {"buy": 3.0, "sell": 4.0}
        g["ours_hang_written"] = lambda sym: {"buy": 5.0, "sell": 6.0}
        g["load_hang_cache"] = lambda path=None: {}
        g["save_hang_cache"] = lambda c, path=None: saved.append(1)
        with tempfile.TemporaryDirectory() as td:
            real_levp = S1.LEVP_PATH
            S1.LEVP_PATH = os.path.join(td, "levp_%s.json")
            with io.open(S1.LEVP_PATH % "AUDCAD", "w", encoding="utf-8") as fh:
                json.dump({"chosen": ["champion"], "tag": "L"}, fh)
            try:
                bc, bh, bo, ba = build_plan("cands"), build_plan("champs_hist"), build_plan("champs_ours"), build_plan("champs_ours_alt")
                n_saved = len(saved)
                g["plan_cands"] = lambda b, f, lv, h, *a: ([{"sym": "AUDCAD", "era": "early", "parent": "f_a", "stuck_buy": 1.0, "stuck_sell": 2.0, "arm_kind": "hs16", "hang": "sell", "arm": "hs16_a"},
                                                              {"sym": "AUDCAD", "era": "early", "parent": "f_a", "stuck_buy": 1.0, "stuck_sell": 2.0, "arm_kind": "ls16", "hang": "sell", "arm": "ls16_a"},
                                                              {"sym": "AUDCAD", "era": "early", "parent": "f_b", "stuck_buy": 9.0, "stuck_sell": 1.0, "arm_kind": "hs16", "hang": "buy", "arm": "hs16_b"}], ["n"], new_report())
                bs = build_plan("cands_sample", {})
                build_plan("cands", {})
            finally:
                S1.LEVP_PATH = real_levp
    finally:
        g.update(real)
    check([x[0] for x in (bc, bh, bo, ba)] == ["C", "H", "O", "O"] and bc[1] == ["n"], "build_plan: each name goes to its plan function")
    check(got[0] == ("c", True, True, {"chosen": ["champion"], "tag": "L"}, {"buy": 1.0, "sell": 2.0}) and got[1] == ("h", True, True, {"buy": 3.0, "sell": 4.0}), "build_plan: the candidates come with the seed-1004 draw and the pool documents of the parents, the champions with the resolver and their noop documents: %s" % (got[:2],))
    check(got[2] == ("o", True, "ours-card", OURS_CATALOG, {"buy": 5.0, "sell": 6.0}), "build_plan: the written ours plan reads the champion cards on our tape, its own catalog: %s" % (got[2],))
    check(got[3] == ("o", True, "history-alt", OURS_CATALOG_ALT, {"buy": 6.0, "sell": 8.0}), "build_plan: the alt ours plan sums the two history noop documents, its own catalog (NOT the written rule): %s" % (got[3],))
    check([r["parent"] for r in bs[0]] == ["f_b"] and bs[0][0]["sample"] is True and bs[1][0] == "n" and bs[1][1] == "SAMPLE unit AUDCAD early f_b: hanging side buy (stuck days buy 9.0 sell 1.0)" and len(bs[1]) == 2,
          "build_plan: the sample plan is the candidates plan cut to the unit with the larger hang of the cell, the units named in its notes: %s" % (bs,))
    check(n_saved == 4 and len(saved) == 4, "build_plan: its own hang cache is saved after each plan, a cache handed in is the caller's to save: %s" % saved)


def _t_lint(check, near) -> None:
    rows, _n, rep, base_of, fresh_of = _plans_c()
    hc = lambda s, e: _hang_h(s, e)                                                                                  # noqa: E731
    pp = lambda rs, **kw: pairing_problems(rs, base_of, fresh_of, _hang_c, hc, **kw)                                 # noqa: E731
    check(pp(rows) == [], "pairing: every row of the clean plan passes: %s" % pp(rows)[:2])
    r0 = rows[0]
    has = lambda rs, text: any(text in p for p in pp(rs))                                                            # noqa: E731
    check(has([dict(r0, kind="zzz")], "kind 'zzz' is not an S1g kind") and has([dict(r0, sub="pool")], "sub 'pool', a s1g row lives in sub s1g"), "pairing: kind and sub")
    check(has([dict(r0, static=True)], "ADAPTIVE route") and has([dict(r0, static=None)], "ADAPTIVE route"), "pairing: the adaptive route, exactly False")
    check(has([dict(r0, arm_kind="zzz")], "arm_kind 'zzz' outside") and has([dict(r0, side="left")], "side 'left' / hang 'buy' outside") and has([dict(r0, hang="up")], "hang 'up' outside"), "pairing: arm_kind, side and hang are in their sets")
    check(has([dict(r0, side="sell", scaled={"grid_step_base_pips_sell": 48}, config_patch=dict(r0["config_patch"], grid_step_base_pips_sell=48))], "hs16 must scale the buy side, the row scales sell"), "pairing: hs16 scales the hanging side")
    r1 = rows[1]
    check(has([dict(r1, side="buy", scaled={"grid_step_base_pips_buy": 32})], "ls16 must scale the sell side, the row scales buy"), "pairing: ls16 scales the other side")
    check(has([dict(r0, arm="hs16_other")], "name does not follow arm_kind and parent") and has([dict(r0, parent=None)], "name does not follow"), "pairing: the name is <arm>_<hex of the parent>")
    check(has([dict(r0, parent="f_zzz", arm="hs16_zzz")], "parent f_zzz is not in the seed-1004 draw"), "pairing: a parent that is not in the draw is a problem, not a crash")
    check(has([dict(r0, scaled={"grid_step_base_pips_buy": 33})], "scaled {'grid_step_base_pips_buy': 33} differs from the formula {'grid_step_base_pips_buy': 32}"), "pairing: the scaled field is recomputed from the candidate's own config")
    check(has([dict(r0, scaled={})], "scaled {} differs from the formula"), "pairing: an arm that records no scaled field")
    check(has([dict(r0, config_patch=dict(r0["config_patch"], max_spread=99))], "patch is not the parent's patch plus the scaled field"), "pairing: nothing but the scaled field is added to the parent's patch")
    check(has([dict(r0, stuck_buy=1.0)], "stuck days recorded in the row (1.0 / 10.0) differ from the parent document (100.000000 / 10.000000)") and has([dict(r0, stuck_sell=11.0)], "stuck days recorded"), "pairing: the stuck days of the row are those of the parent document")
    flip = dict(rows[0], hang="sell", side="sell", scaled={"grid_step_base_pips_sell": 48}, config_patch=dict(rows[0]["config_patch"], grid_step_base_pips_sell=48, grid_step_base_pips_buy=20))
    check(has([flip], "the hanging side recomputed from the parent document is buy, the row says sell"), "pairing: the hanging side is recomputed from the parent document by the rule")
    zero = [r for r in rows if r["sym"] == "AUDCAD" and r["era"] == "early" and r["parent"] == "f_aud0000"]
    check(any("recomputed from the parent document is none (zero)" in p for p in pairing_problems([dict(zero[0], sym="AUDCAD", era="mid")], base_of, fresh_of, _hang_c, hc)), "pairing: a row of a unit with no hanging side is a problem")
    check(has(rows[:1], "unit AUDCAD early f_aud0000 has only hs16: both arms or none") and not has(rows[:2], "has only"), "pairing: both arms or none")
    check(has(rows[:2] + [rows[0]], "the unit has two hs16 rows"), "pairing: one row per arm")
    bothbuy = [dict(rows[0]), dict(rows[1], side="buy", scaled={"grid_step_base_pips_buy": 32}, config_patch={"grid_step_base_pips_buy": 32, "mult_stop_base_buy": 4})]
    check(has(bothbuy, "hs16 and ls16 together {'grid_step_base_pips_buy': 32} are not the w16 formula"), "pairing: the two arms of a unit together are the w16 formula")
    boom = lambda s, e, p: (_ for _ in ()).throw(OSError("gone"))                                                  # noqa: E731
    check(any("the parent document cannot be read for the hanging side (gone)" in p for p in pairing_problems(rows[:2], base_of, fresh_of, boom, hc)), "pairing: an unreadable parent document is a problem")
    hr, _hn, _hrep = plan_champs_hist(base_of, lambda s: ("CAT", "abcd1234ffff"), _hang_h)
    pph = lambda rs: pairing_problems(rs, base_of, fresh_of, _hang_c, hc)                                            # noqa: E731
    nost_base = lambda s: dict((k, v) for k, v in _GB.items() if k != "grid_step_base_pips_sell")                  # noqa: E731
    ls_row = [r for r in hr if r["arm_kind"] == "ls16"][0]
    check(any("the config carries no step on the sell side" in p for p in pairing_problems([ls_row], nost_base, fresh_of, _hang_c, hc)), "pairing: an arm on a side the config has no step for is a problem")
    check(pph(hr) == [] and any("a champion row is named after its arm" in p for p in pph([dict(hr[0], arm="hs16_x")])) and any("sub 'pool', a s1gc row lives in sub s1gc" in p for p in pph([dict(hr[0], sub="pool")])),
          "pairing: the champion rows (name is the arm, sub s1gc): %s" % pph(hr)[:2])
    check(any("patch is not the parent's patch plus the scaled field" in p for p in pph([dict(hr[0], config_patch={"grid_step_base_pips_buy": 32, "max_spread": 1})])), "pairing: a champion patch is the scaled field alone")
    # the plan against the rule
    check(missing_unit_problems(rows, rows) == [] and any("the rule produces a row the plan lacks" in p for p in missing_unit_problems(rows[:-1], rows)) and any("the plan holds a row the rule does not produce" in p for p in missing_unit_problems(rows, rows[:-1]))
          and any("differs from the row the rule produces now" in p for p in missing_unit_problems([dict(rows[0], hang="sell")] + rows[1:], rows)), "missing_unit_problems: a unit missing from the plan, a row the rule does not produce, a row that differs")
    # g_lint on top of the model's lint
    jobs_of = lambda rs: [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r in enumerate(rs)]                            # noqa: E731
    man = {"files": {"a.parquet": {"verified": True}}}
    kw = dict(base_of=base_of, make_jobs=jobs_of, files_of=lambda j: [{"rel": "a.parquet"}], manifest=man, written=lambda j: False, problems=_no_problems, exists=lambda p: True, champion_now=lambda s: ("CAT", "abcd1234ffff"))
    out = g_lint(rows, fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=rows, **kw)
    check(out["problems"] == [] and out["warnings"] == [] and out["n"] == 52 and out["to_run"] == 52, "g_lint: a clean plan has no problem and no warning: %s %s" % (out["problems"][:2], out["warnings"]))
    out_h = g_lint(hr, fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=hr, **kw)
    check(out_h["problems"] == [] and out_h["warnings"] == [] and out_h["n"] == 26, "g_lint: a clean champion plan (sub s1gc) has no problem and no warning: %s %s" % (out_h["problems"][:2], out_h["warnings"]))
    check(S1.SUB.get("s1g") is None and S1.SUB.get("s1gc") is None, "the model's SUB is restored after the lint")
    plain = S1.check_plan(rows[:1], **kw)
    check(any("outside the design" in p for p in plain["problems"]), "the model's own lint refuses an S1g sub (that is why the lint of this module admits it)")
    sam = sample_rows(rows)
    out_s = g_lint(sam, fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=rows, **kw)
    check(out_s["problems"] == [] and out_s["n"] == 28, "g_lint: a SAMPLE plan may lack rows of the full plan: %s" % out_s["problems"][:2])
    out_s2 = g_lint([dict(sam[0], hang="sell")] + sam[1:], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=rows, **kw)
    check(any("differs from the row the rule produces now" in p for p in out_s2["problems"]) or any("recomputed from the parent document" in p for p in out_s2["problems"]), "g_lint: a sample row that differs from the rule is still a problem")
    extra = dict(sam[0], arm="hs16_zzz")
    out_s3 = g_lint(sam + [extra], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=rows, **kw)
    check(any("the plan holds a row the rule does not produce" in p for p in out_s3["problems"]), "g_lint: a sample plan may not hold a row the rule does not produce")
    out_s4 = g_lint(sam[:-1] + [dict(sam[-1], sample=None)], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=rows, **kw)
    check(any("the rule produces a row the plan lacks" in p for p in out_s4["problems"]), "g_lint: a plan is a sample only when EVERY row is tagged")
    check(missing_unit_problems(sam, rows, partial=True) == [] and any("the rule produces a row the plan lacks" in p for p in missing_unit_problems(sam, rows)) and missing_unit_problems(rows, rows, partial=True) == [],
          "missing_unit_problems: partial compares a sample on its own rows; the sample tag is not part of the comparison")
    out2 = g_lint(rows[:-1], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=rows, **kw)
    check(any("the rule produces a row the plan lacks" in p for p in out2["problems"]) and any("has only hs16" in p or "has only ls16" in p for p in out2["problems"]), "g_lint: a unit missing from the plan is a problem")
    out3 = g_lint(rows[:-1], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, expected=rows, complete=False, **kw)
    check(not any("the rule produces a row the plan lacks" in p for p in out3["problems"]), "g_lint: complete=False skips the plan-against-rule check (the lint of a handful of rows)")
    out4 = g_lint(rows[:3], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, **dict(kw, exists=lambda p: False))
    check(sorted(out4["warnings"]) == ["2 S1b w16 comparator documents missing", "3 local f_ parent documents missing"], "g_lint: missing parent and w16 documents are warnings with their counts: %s" % out4["warnings"])
    out5 = g_lint(rows[:1], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, **dict(kw, problems=lambda s, c: ["field X must be > 0"]))
    check(any("validate(): field X" in p for p in out5["problems"]), "g_lint carries the model's validate() problems")
    asked_paths = []
    out6 = g_lint(rows[:2], fresh_of=fresh_of, hang_cand=_hang_c, hang_champ=_hang_h, **dict(kw, exists=lambda p: asked_paths.append(p.replace("\\", "/")) or "w16_aud0000" not in p))
    check(out6["warnings"] == ["1 S1b w16 comparator documents missing"] and any(p.endswith("logs/t614_farm_pool/s1b/AUDCAD_w16_aud0000_2010-05-20_2014-12-01.farm.json.gz") for p in asked_paths),
          "g_lint: the w16 comparator is looked for under its own name in sub s1b: %s %s" % (out6["warnings"], asked_paths[-2:]))
    with tempfile.TemporaryDirectory() as td:
        pth = os.path.join(td, "p.json")
        write_plan(rows[:2], pth)
        msgs = []
        rc_ok = S1._cmd_check_plan_impl(pth, msgs.append, checker=lambda r: {"problems": [], "warnings": [], "to_run": 2, "n": 2, "jobs": [{"est_mb": 14964}]})
        check(rc_ok == 0 and any("14964: 1" in m for m in msgs), "the model's --check-plan driver runs with this module's lint as its checker")
        obj = {"kind": "s1g_ours", "rule": "ours-card", "legs": {}, "excluded": {}}
        write_plan(obj, os.path.join(td, "o.json"))
        write_plan({"kind": "x", "legs": {}}, os.path.join(td, "bad.json"))
        write_plan({"a": 1}, os.path.join(td, "bad2.json"))
        write_plan({"kind": "s1g_ours", "rule": "x", "legs": []}, os.path.join(td, "bad3.json"))
        check(load_any_plan(pth) == json.loads(json.dumps(rows[:2])) and load_any_plan(os.path.join(td, "o.json")) == obj, "load_any_plan: a list of jobs or an ours plan")
        for bad_name in ("bad.json", "bad2.json", "bad3.json"):
            try:
                load_any_plan(os.path.join(td, bad_name))
                check(False, "load_any_plan must refuse %s" % bad_name)
            except SystemExit:
                pass


def _t_ours(check, near) -> None:
    legs_h = lambda sym: {"buy": 9.0, "sell": 3.0} if sym != "USDJPY" else {"buy": 3.0, "sell": 9.0}                  # noqa: E731
    plan, _n, _r = plan_champs_ours(lambda s: dict(_GB), legs_h, "ours-card", OURS_CATALOG, problems=_no_problems)
    s1d, _x = S1.plan_s1d_ours(lambda s: dict(_GB), _no_problems)
    check(ours_plan_problems(plan, s1d, legs_h) == [] and ours_plan_problems(plan) == [], "ours_plan_problems: a clean plan has no problem: %s" % ours_plan_problems(plan, s1d, legs_h)[:2])
    pe = lambda p, *a: ours_plan_problems(p, *a)                                                                      # noqa: E731
    mut = lambda f: (lambda p: (f(p), p)[1])(json.loads(json.dumps(plan)))                                            # noqa: E731
    check(any("not an ours plan" in p for p in pe(dict(plan, kind="x"))) and any("the rule 'zzz' is none of" in p for p in pe(dict(plan, rule="zzz"))), "ours plan lint: kind and rule")
    check(any("arms ['hs16'], expected" in p for p in pe(mut(lambda p: p["legs"]["GBPCHF"]["arms"].pop("ls16")))), "ours plan lint: both arms")
    check(any("leg GBPCHF: hang 'x'" in p for p in pe(mut(lambda p: p["legs"]["GBPCHF"].update(hang="x")))), "ours plan lint: the hanging side is a side")
    check(any("hs16 scales ['grid_step_base_pips_sell'], expected only grid_step_base_pips_buy" in p for p in pe(mut(lambda p: p["legs"]["GBPCHF"]["arms"].update(hs16={"grid_step_base_pips_sell": 48})))), "ours plan lint: hs16 scales the hanging side")
    check(any("the arms {'grid_step_base_pips_buy': 33" in p and "are not the halves of the S1d st160 patch" in p for p in pe(mut(lambda p: p["legs"]["GBPCHF"]["arms"].update(hs16={"grid_step_base_pips_buy": 33})), s1d)), "ours plan lint: the arms are the halves of the S1d st160 patch")
    s1d_extra = {"GBPCHF": {"arms": {"st160": {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48, "take_proffit_base_pips_buy": 7}}}}
    check(any("do not cover the st160 fields" in p for p in pe(plan, s1d_extra)), "ours plan lint: hs16 and ls16 together must cover every field of the st160 patch")
    check(any("the hanging side recomputed by the rule (sell) differs from the plan (buy)" in p for p in pe(plan, None, lambda s: {"buy": 1.0, "sell": 5.0})), "ours plan lint: the hanging side is recomputed by the rule")
    check(any("catalog 'run_catalog/X/GBPCHF' is not a T616 catalog" in p for p in pe(mut(lambda p: p["legs"]["GBPCHF"].update(catalog="run_catalog/X/GBPCHF")))) and any("not one of the seven legs" in p for p in pe(mut(lambda p: p["legs"].update(ZZZZZZ=dict(p["legs"]["GBPCHF"]))))),
          "ours plan lint: a T616 catalog, one of the seven legs")
    # the jobs of a leg
    leg = plan["legs"]["GBPCHF"]
    padded = dict(_GB, lots_base_buy=0.01)
    jobs = ours_keys_cfgs("GBPCHF", leg, ("champion", "hs16", "ls16"), padded, _no_problems)
    check(jobs["champion"] == padded and jobs["hs16"] == dict(padded, grid_step_base_pips_buy=32) and jobs["ls16"] == dict(padded, grid_step_base_pips_sell=48), "ours_keys_cfgs: the champion's padded config, and the arm's patch laid over it: %s" % jobs["hs16"])
    check(sorted(ours_keys_cfgs("GBPCHF", leg, ("hs16",), padded, _no_problems)) == ["hs16"], "ours_keys_cfgs: only the keys asked for")
    try:
        ours_keys_cfgs("GBPCHF", leg, ("zzz",), padded, _no_problems)
        check(False, "an unknown ours key must stop")
    except SystemExit as e:
        check("no such ours job ['zzz']" in str(e), "an unknown ours key is said")
    try:
        ours_keys_cfgs("GBPCHF", leg, ("hs16",), padded, lambda s, c: ["bad field"])
        check(False, "an invalid config must stop before any submit")
    except SystemExit as e:
        check("the config is invalid for the engine" in str(e), "an invalid ours config stops the plan")
    with tempfile.TemporaryDirectory() as td:
        lg = dict(leg, catalog=os.path.join(td, "cat", "GBPCHF"))
        calls = {"warm": [], "dispatch": []}
        hooks = {"padded": padded, "problems": _no_problems, "flags": ["f1"], "warm": lambda s, a, b: calls["warm"].append((s, a, b)) or True,
                 "dispatch": lambda *a: calls["dispatch"].append(a) or ({"ok": 1}, {})}
        msgs = []
        rc = ours_leg_run("GBPCHF", lg, ("champion", "hs16"), 1, msgs.append, hooks)
        a = calls["dispatch"][0]
        check(rc == 0 and calls["warm"] == [("GBPCHF", S1.OURS_WINDOW[0], S1.OURS_WINDOW[1])] and a[0] == STUDY == "t616_oneside" and sorted(a[1]) == ["champion", "hs16"] and a[2] == "GBPCHF" and a[3:5] == tuple(S1.OURS_WINDOW)
              and a[5] == ["f1"] and a[6] == os.path.join(td, "cat", "GBPCHF") and a[7] == 1 and os.path.isdir(os.path.join(td, "cat", "GBPCHF")), "ours_leg_run: warm-up, study name, jobs, window, flags, catalog, worker cap: %s" % (a[:3] + a[4:],))
        check(any("2 cards (champion, hs16)" in m for m in msgs) and a[1]["champion"] == padded and a[1]["hs16"] == dict(padded, grid_step_base_pips_buy=32), "ours_leg_run: says what it dispatched; the jobs are the padded champion and the padded champion with the one step: %s" % (a[1],))
        hooks2 = dict(hooks, dispatch=lambda *a: ({}, {"hs16": "boom"}))
        msgs2 = []
        check(ours_leg_run("GBPCHF", lg, ("hs16",), 10, msgs2.append, hooks2) == 2 and any("farm refused" in m for m in msgs2), "ours_leg_run: a refusal of the farm is exit 2")
    check(OURS_REMOTE_WORKERS == 10 and OURS_JOB_TIMEOUT == 14400 and SETKA_ROOT == "/home/worker/setka" and SETKA_PY == "/home/worker/setka/venv/bin/python", "ours constants: the dispatch of t613_stage1.cmd_ours_farm (10 workers, 14400 s)")
    fp1 = asked_fingerprint("GBPCHF", jobs["hs16"], S1.OURS_WINDOW, ["f1"])
    from python_bridge.study import card_fingerprint
    check(fp1 == card_fingerprint("GBPCHF", jobs["hs16"], S1.OURS_WINDOW[0], S1.OURS_WINDOW[1], ["f1"]) and fp1 != asked_fingerprint("GBPCHF", jobs["ls16"], S1.OURS_WINDOW, ["f1"]) and fp1 != asked_fingerprint("GBPCHF", jobs["hs16"], S1.OURS_WINDOW, ["f2"]), "asked_fingerprint: study.card_fingerprint of the job, window and flags")
    # cards on disk
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "AUDCAD"))
        with io.open(os.path.join(td, "AUDCAD", "champion.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        check(ours_card_path("AUDCAD", "champion", (td,)) == os.path.join(td, "AUDCAD", "champion.json") and ours_card_path("AUDCAD", "hs16", (td,)) is None and ours_card_path("EURCAD", "champion", (td,)) is None, "ours_card_path: the first existing card among the catalogs")
        import gzip
        with gzip.open(os.path.join(td, "AUDCAD", "hs16.json.gz"), "wt", encoding="utf-8") as f:
            f.write("{}")
        check(ours_card_path("AUDCAD", "hs16", (td,)).endswith("hs16.json.gz"), "ours_card_path: a .json.gz card is found")
    cyc = lambda d, days: {"direction": d, "lifetime_hours": days * 24.0}                                            # noqa: E731
    check(ours_hang_written("X", doc_of=lambda p: {"cycles_raw": [cyc(1, 200)]}, path_of=lambda s, k: "p") == {"buy": 20.0, "sell": 0.0} and ours_hang_written("X", doc_of=lambda p: None, path_of=lambda s, k: "p") == {"buy": 0.0, "sell": 0.0}, "ours_hang_written: the rule on the champion's own ours-tape card")
    try:
        ours_hang_written("X", doc_of=lambda p: {}, path_of=lambda s, k: None)
        check(False, "no champion card on our tape must stop")
    except SystemExit as e:
        check("no champion card on OUR tape" in str(e), "a missing ours champion card is said")
    check(history_alt_hang("X", lambda s, e: {"buy": 1.0 if e == "early" else 2.0, "sell": 5.0}) == {"buy": 3.0, "sell": 10.0}, "history_alt_hang: the two history noop documents summed (NOT the written rule)")
    check(champ_noop_path("AUDCAD", "early", exists=lambda p: True).replace("\\", "/").endswith("logs/t614_farm_pool/s1d/AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz")
          and champ_noop_path("AUDCAD", "mid", exists=lambda p: False).replace("\\", "/").endswith("logs/t485_hist/t514/AUDCAD_noop_2015-01-20_2022-05-01.json.gz"), "champ_noop_path: the S1d farm noop, else the local t514 noop")
    check(cand_parent_path("AUDCAD", "early", "f_aud0000").replace("\\", "/").endswith("logs/t485_hist/pool/AUDCAD_f_aud0000_2010-05-20_2014-12-01.json.gz"), "cand_parent_path: the pool document of the parent")


class _Farm:
    """A farm that answers MemAvailable from a script (a number of GB per read)."""
    root = "/r"

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def run(self, script, timeout=0):
        self.calls.append(script)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, str):
            return 0, a
        return 0, "MemAvailable:  %d kB" % int(a * 1048576)


def _t_launch(check, near) -> None:
    rows, _n, _r, _b, _f = _plans_c()
    with tempfile.TemporaryDirectory() as td:
        hp = os.path.join(td, "plan_h.json")
        write_plan(rows, hp)
        called = []
        rc = cmd_launch(hp, 1, "early", True, 70.0, 0.0, farm=_Farm([50.0]), launcher=lambda *a, **k: called.append((a, k)) or 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
        check(rc == 3 and called == [], "launch (history): refused with exit 3 under 70 GB, the launcher is not called")
        fm = _Farm([120.0])
        rc = cmd_launch(hp, 2, "mid", True, 70.0, 0.0, farm=fm, launcher=lambda *a, **k: called.append((a, k)) or 7, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
        check(rc == 7 and called[0][0] == (hp, 2, "mid") and called[0][1]["farm"] is fm and called[0][1]["dry"] is True, "launch (history): with the memory there it hands plan, stage, era, farm and dry to the launcher and returns its exit code")
        real, spied = S1.launch, []
        try:
            S1.launch = lambda *a, **k: spied.append((a, k)) or 11
            rc_d = cmd_launch(hp, 1, "mid", False, 70.0, 0.0, farm=_Farm([120.0]), sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
        finally:
            S1.launch = real
        check(rc_d == 11 and len(spied) == 1 and spied[0][0] == (hp, 1, "mid") and spied[0][1]["hooks"] == {"lint": g_lint} and spied[0][1]["dry"] is False,
              "launch (history): by default the launcher is t613_stage1.launch with THIS module's lint (the variants' lint does not know the S1g kinds): %s" % (spied,))
        # ours
        legs_h = lambda sym: {"buy": 9.0, "sell": 3.0}                                                               # noqa: E731
        plan, _pn, _pr = plan_champs_ours(lambda s: dict(_GB), legs_h, "history-alt", OURS_CATALOG_ALT, problems=_no_problems)
        op = os.path.join(td, "plan_o.json")
        write_plan(plan, op)
        ran, msgs = [], []
        mk_runner = lambda rcs: (lambda sym, leg, *a, **k: ran.append(sym) or rcs.pop(0))                          # noqa: E731
        rc = cmd_launch(op, None, None, False, 70.0, 0.0, farm=_Farm([100.0]), ours_runner=mk_runner([0] * 7), check_code=lambda: 0, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
        check(rc == 0 and ran == list(S1.PAIRS) and sum(1 for m in msgs if "dispatch of champion + hs16 + ls16" in m) == 7, "launch (ours): every leg in the order of the seven pairs, one dispatch of champion + hs16 + ls16 each: %s" % ran)
        ran.clear()
        rc = cmd_launch(op, None, None, False, 70.0, 0.0, farm=_Farm([100.0, 50.0]), ours_runner=mk_runner([0] * 7), check_code=lambda: 0, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
        check(rc == 3 and ran == ["AUDCAD"], "launch (ours): the memory gate is asked before EVERY leg: the second refusal stops the launch with exit 3: %s" % ran)
        ran.clear()
        rc = cmd_launch(op, None, None, True, 70.0, 0.0, farm=_Farm([100.0]), ours_runner=mk_runner([0] * 7), check_code=lambda: 0, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
        check(rc == 0 and ran == [], "launch (ours): --dry ships nothing")
        rc = cmd_launch(op, None, None, False, 70.0, 0.0, farm=_Farm([100.0]), ours_runner=mk_runner([0] * 7), check_code=lambda: 1, sleep=lambda s: None, clock=lambda: 0.0, out=msgs.append)
        check(rc == 2 and ran == [] and any("REFUSED: --check-code exited 1" in m for m in msgs), "launch (ours): refused unless --check-code exits 0")
        ran.clear()
        slept, clk = [], iter(range(5000, 500000, 400))
        rc = cmd_launch(op, None, None, False, 70.0, 0.5, farm=_Farm([30.0, 100.0]), ours_runner=mk_runner([0] * 7), check_code=lambda: 0, sleep=slept.append, clock=lambda: next(clk), out=lambda m: None)
        check(rc == 0 and ran == list(S1.PAIRS) and slept == [V.MEM_POLL_S], "launch (ours): --wait-hours is hours (half an hour = 1800 s: the second read 400 s later still happens): %s %s" % (rc, slept))
        ran.clear()
        rc = cmd_launch(op, None, None, False, 70.0, 0.0, farm=_Farm([100.0]), ours_runner=mk_runner([2] + [0] * 6), check_code=lambda: 0, sleep=lambda s: None, clock=lambda: 0.0, out=lambda m: None)
        check(rc == 1 and len(ran) == 7, "launch (ours): a failed leg makes the exit code 1 and the other legs still run")
        bad = json.loads(json.dumps(plan))
        bad["legs"]["AUDCAD"]["arms"].pop("ls16")
        bp = os.path.join(td, "plan_bad.json")
        write_plan(bad, bp)
        ran.clear()
        msgs2 = []
        rc = cmd_launch(bp, None, None, False, 70.0, 0.0, farm=_Farm([100.0]), ours_runner=mk_runner([0] * 7), check_code=lambda: 0, sleep=lambda s: None, clock=lambda: 0.0, out=msgs2.append)
        check(rc == 2 and ran == [] and any("the lint of the ours plan found" in m for m in msgs2), "launch (ours): a plan with a lint problem is refused")
        ep = os.path.join(td, "plan_e.json")
        write_plan({"kind": "s1g_ours", "rule": "ours-card", "legs": {}, "excluded": {"AUDCAD": {"why": "zero"}}}, ep)
        msgs3 = []
        rc = cmd_launch(ep, None, None, False, 70.0, 0.0, farm=_Farm([100.0]), ours_runner=mk_runner([]), check_code=lambda: 0, sleep=lambda s: None, clock=lambda: 0.0, out=msgs3.append)
        check(rc == 0 and any("holds no leg: nothing to launch" in m for m in msgs3), "launch (ours): a plan with no leg launches nothing")
    calls = []
    real_launch = S1.launch
    try:
        S1.launch = lambda *a, **k: calls.append((a, k)) or 5
        check(hist_launcher("p.json", 1, "early", farm="F", dry=True, hooks={"lint": "ignored"}) == 5 and calls[0][1]["hooks"] == {"lint": g_lint} and calls[0][1]["farm"] == "F" and calls[0][0] == ("p.json", 1, "early"), "hist_launcher: S1.launch with this module's lint, whatever hooks it is handed")
    finally:
        S1.launch = real_launch
    check(MIN_AVAIL_GB == 70.0 and MINI_WAIT_H == 6.0 and JOB_TRIES == 2 and EXPECT_CORE == "41c36b9f" and MINI_O_SYM == "USDCAD", "constants: 70 GB, six hours of waiting, two tries, the predicted core, the mini ours leg")


def _t_mini(check, near) -> None:
    rows, _n, _r, base_of, fresh_of = _plans_c()
    legs_h = lambda sym: {"buy": 9.0, "sell": 3.0}                                                                   # noqa: E731
    alt, _an, _ar = plan_champs_ours(lambda s: dict(_GB), legs_h, "history-alt", OURS_CATALOG_ALT, problems=_no_problems)
    pk = pick_mini({"cands": rows, "champs_ours_alt": alt})
    got = dict((t, r) for t, r, _w in pk)
    check([t for t, _r, _w in pk] == ["H1", "H2", "O0", "O1", "O2"] and got["H1"]["arm_kind"] == "hs16" and got["H2"]["arm_kind"] == "ls16" and got["H1"]["parent"] == got["H2"]["parent"] and got["H1"]["era"] == got["H2"]["era"] == "early" and got["H1"]["sym"] == got["H2"]["sym"],
          "pick_mini: five jobs, H1 / H2 the two arms of ONE early unit")
    check(got["H1"]["sym"] == "AUDCAD" and got["H1"]["parent"] == "f_aud0000", "pick_mini: the FIRST early unit in plan order")
    check([got[t]["kind"] for t in ("O0", "O1", "O2")] == ["s1g_ours"] * 3 and [got[t]["arm"] for t in ("O0", "O1", "O2")] == ["champion", "hs16", "ls16"] and got["O0"]["sym"] == "USDCAD" and got["O0"]["era"] == "ours" and got["O1"]["key"] == "hs16",
          "pick_mini: O0 / O1 / O2 are the champion control, hs16 and ls16 of the leg USDCAD of the alt plan: %s" % [got[t] for t in ("O0", "O1", "O2")])
    alt2 = json.loads(json.dumps(alt))
    alt2["legs"].pop("USDCAD")
    got2 = dict((t, r) for t, r, _w in pick_mini({"cands": rows, "champs_ours_alt": alt2}))
    check(got2["O0"]["sym"] == "AUDCAD", "pick_mini: the first leg of the alt plan when USDCAD is not in it")
    for bad_plans, what in (({"cands": [r for r in rows if r["arm_kind"] != "ls16"], "champs_ours_alt": alt}, "holding both hs16 and ls16"), ({"cands": [r for r in rows if r["era"] != "early"], "champs_ours_alt": alt}, "holding both hs16 and ls16"),
                            ({"cands": rows, "champs_ours_alt": {"legs": {}}}, "holds no leg")):
        try:
            pick_mini(bad_plans)
            check(False, "a plan without the jobs must stop the mini-run")
        except SystemExit as e:
            check(what in str(e), "the mini-run says what it cannot find: %s" % e)
    lonely = [r for r in rows if not (r["parent"] == "f_aud0000" and r["era"] == "early" and r["arm_kind"] == "ls16")]
    got3 = dict((t, r) for t, r, _w in pick_mini({"cands": lonely, "champs_ours_alt": alt}))
    check(got3["H1"]["parent"] != "f_aud0000" or got3["H1"]["era"] != "early", "pick_mini: a unit that lacks its twin arm is skipped: %s" % got3["H1"]["parent"])
    check(find_rows(rows, sym="AUDCAD", era="mid", arm_kind="hs16")[0]["era"] == "mid" and len(find_rows(rows, sym="AUDCAD", era="early")) == 4, "find_rows")
    ran = []
    res = V.mini_flow(pk, None, lambda r: ran.append(r["arm"]) or 0, lambda f: (True, 99.0), out=lambda m: None, done_fn=lambda r: r["kind"] == "s1g_ours" and r["arm"] == "champion")
    check(ran == ["hs16_aud0000", "ls16_aud0000", "hs16", "ls16"] and [x[0] for x in res] == ["H1", "H2", "O0", "O1", "O2"] and res[2] == ("O0", 0, None), "the mini flow of t613_variants drives the S1g jobs one after the other; a card already written is not run again: %s" % ran)
    # judge_hist
    day = 24.0
    cy = lambda d, n: {"direction": d, "lifetime_hours": n * day, "x": n}                                              # noqa: E731
    r = dict(rows[0], interleaved=False)
    pdoc = {"config_patch": {"grid_step_base_pips_buy": 20, "mult_stop_base_buy": 4}, "cycles_raw": [cy(1, 10), cy(1, 11), cy(-1, 12), cy(-1, 13)]}
    doc = {"config_patch": dict(r["config_patch"]), "static": False, "driver": "per_side", "seconds": 150.0, "cycles_raw": [cy(1, 10), cy(1, 99), cy(-1, 12), cy(-1, 13)]}
    meta = {"wall_s": 170.0, "maxrss_mb": 9000.0}
    pcfg = dict(_GB, **pdoc["config_patch"])
    j = judge_hist("H1", r, doc, meta, pdoc, pcfg, other_doc={"cycles_raw": [cy(1, 7)]}, w16_doc={"cycles_raw": [cy(1, 8)]})
    check(j["ok"] and j["kind"] == "s1g" and j["side_diff"]["n_differ"] == 1 and j["other_diff"]["n_differ"] == 0 and j["wall_s"] == 170.0 and j["maxrss_mb"] == 9000.0
          and any("fields on which the config_patch differs from the parent document's: ['grid_step_base_pips_buy'] (declared: grid_step_base_pips_buy, side buy, hanging side buy)" in x for x in j["lines"]), "judge_hist: a clean hs16 job passes; the scaled side moved, the other side is the parent's: %s %s" % (j["fail"], j["lines"][:3]))
    check(any("cycles of the SCALED side (buy): 2 here, 2 in the parent, 1 positions differ; cycles of the OTHER side (sell): 2 here, 2 in the parent, 0 positions differ" in x for x in j["lines"]) and sum(1 for x in j["lines"] if "against the S1b w16 document" in x or "against the twin arm" in x) == 2, "judge_hist: the numbers of both sides and the comparisons are printed")
    pd2 = dict(pdoc, config_patch={"grid_step_base_pips_buy": 20, "mult_stop_base_buy": 3})
    j2 = judge_hist("H1", r, doc, meta, pd2, pcfg)
    check(not j2["ok"] and any("differs from the parent's in ['grid_step_base_pips_buy', 'mult_stop_base_buy'], not in the one declared field grid_step_base_pips_buy" in f for f in j2["fail"]), "judge_hist: a patch that differs from the parent's in a second field fails: %s" % j2["fail"])
    j3 = judge_hist("H1", r, dict(doc, cycles_raw=pdoc["cycles_raw"][:1] + [cy(1, 11)] + pdoc["cycles_raw"][2:]), meta, pdoc, pcfg)
    check(not j3["ok"] and any("the cycles of the scaled side are the parent's: the declared side did not move" in f for f in j3["fail"]), "judge_hist: a scaled side with the parent's cycles fails")
    j4 = judge_hist("H1", r, doc, meta, None, pcfg)
    check(not j4["ok"] and any("the parent document is not available: the declared side cannot be checked" in f for f in j4["fail"]), "judge_hist: no parent document, no verdict")
    j5 = judge_hist("H1", r, doc, meta, pdoc, pcfg, other_doc=doc)
    check(not j5["ok"] and any("the two arms of the unit have the same cycles" in f for f in j5["fail"]), "judge_hist: two arms with the same cycles fail")
    j8 = judge_hist("H1", r, doc, meta, pdoc, pcfg, w16_doc=doc)
    check(j8["ok"] and any("against the S1b w16 document of the unit: 4 cycles here, 4 there, 0 positions differ" in x for x in j8["lines"]), "judge_hist: an arm whose cycles equal the w16 document's is no failure (only the twin arm must differ): %s" % j8["fail"])
    j6 = judge_hist("H1", r, None, None, pdoc, pcfg)
    check(not j6["ok"] and j6["fail"] == ["no farm document"] and j6["kind"] == "s1g", "judge_hist: no document is a failure")
    j7 = judge_hist("H1", r, dict(doc, config_patch=dict(doc["config_patch"], grid_step_base_pips_buy=31)), meta, pdoc, pcfg)
    check(not j7["ok"] and any("config_patch differs from the asked one" in f for f in j7["fail"]), "judge_hist: the model's judge still holds the patched fields")
    rs = dict(rows[1], interleaved=False)
    docs = dict(doc, config_patch=dict(rs["config_patch"]), cycles_raw=[cy(1, 10), cy(1, 11), cy(-1, 12), cy(-1, 99)])
    js = judge_hist("H2", rs, docs, meta, pdoc, dict(_GB, **pdoc["config_patch"]))
    check(js["ok"] and js["side_diff"]["n_differ"] == 1 and any("(declared: grid_step_base_pips_sell, side sell, hanging side buy)" in x for x in js["lines"]), "judge_hist: an ls16 job is judged on the OTHER side of the unit: %s" % js["fail"])
    check(changed_fields({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}) == ["b", "c"] and changed_fields({}, {}) == [] and changed_fields({"a": None}, {}) == ["a"] and changed_fields({"a": 1}, {"a": 1}) == [], "changed_fields: values, added and removed fields (a field missing is not the same as None)")
    check([c["x"] for c in cycles_of_side(pdoc, "buy")] == [10, 11] and [c["x"] for c in cycles_of_side(pdoc, "sell")] == [12, 13] and cycles_of_side({}, "buy") == [], "cycles_of_side: direction 1 is buy, -1 sell")
    # judge_ours
    from python_bridge.catalog.fingerprint import FP_KEY
    leg = alt["legs"]["USDCAD"]
    padded = dict(_GB, lots_base_buy=0.01)
    cfgs = dict(champion=padded, hs16=dict(padded, grid_step_base_pips_buy=32), ls16=dict(padded, grid_step_base_pips_sell=48))
    dc = {"cycles_raw": [cy(1, 10), cy(-1, 400)]}
    dref = {"cycles_raw": [cy(1, 10), cy(-1, 400)]}
    card_c = {FP_KEY: "FPC"}
    jo0 = judge_ours("O0", "champion", "USDCAD", leg, padded, padded, card_c, "FPC", None, dc, ref_doc=dref, ref_card={FP_KEY: "FPC"}, ref_label="the T613_S1D champion card")
    jw = judge_ours("O0", "champion", "USDCAD", leg, padded, padded, dict(card_c, window=["2022-06-01", "2026-07-01"]), "FPC", None, dc, ref_doc=dref, ref_card={FP_KEY: "FPC"}, ref_label="the T613_S1D champion card")
    jw_ok = judge_ours("O0", "champion", "USDCAD", leg, padded, padded, dict(card_c, window=list(S1.OURS_WINDOW)), "FPC", None, dc, ref_doc=dref, ref_card={FP_KEY: "FPC"}, ref_label="the T613_S1D champion card")
    check(not jw["ok"] and any("the card's window ['2022-06-01', '2026-07-01'] is not the leg's ['2022-06-01', '2026-07-15']" in f for f in jw["fail"]) and jw_ok["ok"], "judge_ours: a card whose window was clamped is not the asked one; a card that records the leg's window passes")
    check(jo0["ok"] and jo0["diff"]["n_differ"] == 0 and jo0["n365"] == 1 and jo0["hang_free"] is False and jo0["kind"] == "s1g_ours" and jo0["era"] == "ours", "judge_ours: the control that reproduces the T613_S1D card cycle for cycle with the same fingerprint passes: %s" % jo0["fail"])
    jo0b = judge_ours("O0", "champion", "USDCAD", leg, padded, padded, card_c, "FPC", None, dc, ref_doc={"cycles_raw": [cy(1, 10), cy(-1, 401)]}, ref_card={FP_KEY: "FPC"}, ref_label="the T613_S1D champion card")
    check(not jo0b["ok"] and any("differs from the T613_S1D champion card in 1 positions: the code or the tape moved" in f for f in jo0b["fail"]), "judge_ours: a control that differs from the old card means the old card is not a comparator")
    jo0c = judge_ours("O0", "champion", "USDCAD", leg, padded, padded, card_c, "FPC", None, dc, ref_doc=dref, ref_card={FP_KEY: "OTHER"}, ref_label="the T613_S1D champion card")
    check(not jo0c["ok"] and any("input fingerprint differs from the reference card's" in f for f in jo0c["fail"]), "judge_ours: the control's fingerprint must equal the old card's")
    jo0d = judge_ours("O0", "champion", "USDCAD", leg, padded, padded, card_c, "FPC", None, dc, ref_doc=None, ref_card=None, ref_label="the T613_S1D champion card")
    check(not jo0d["ok"] and any("the reference card the T613_S1D champion card is not available" in f for f in jo0d["fail"]), "judge_ours: no reference card, no verdict")
    j365 = judge_ours("O0", "champion", "USDCAD", leg, padded, padded, card_c, "FPC", None, {"cycles_raw": [cy(1, 365), cy(-1, 364.9)]}, ref_doc={"cycles_raw": [cy(1, 365), cy(-1, 364.9)]}, ref_card={FP_KEY: "FPC"}, ref_label="x")
    check(j365["n365"] == 1 and j365["hang_free"] is False, "judge_ours: a cycle of exactly 365 days is a basket, one of 364.9 days is not")
    jo1 = judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, {FP_KEY: "FP1"}, "FP1", "FPC", {"cycles_raw": [cy(1, 12), cy(-1, 400)]}, ref_doc=dc, twin_doc={"cycles_raw": [cy(1, 10), cy(-1, 300)]})
    check(jo1["ok"] and jo1["diff"]["n_differ"] == 1 and any("(declared: grid_step_base_pips_buy)" in x for x in jo1["lines"]) and any("against the twin arm" in x for x in jo1["lines"]), "judge_ours: an hs16 card with the fingerprint of the asked config, one declared field, cycles that differ from the control and the twin passes: %s" % jo1["fail"])
    check(not judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, {FP_KEY: "XX"}, "FP1", "FPC", dc, ref_doc=dc)["ok"] and any("fingerprint mismatch" in f for f in judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, {FP_KEY: "XX"}, "FP1", "FPC", dc, ref_doc=dc)["fail"])
          and any("fingerprint unknown" in f for f in judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, {}, "FP1", "FPC", dc, ref_doc=dc)["fail"]), "judge_ours: a card computed from another input (or with none recorded) fails")
    j_same = judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, {FP_KEY: "FP1"}, "FP1", "FPC", dc, ref_doc=dc)
    check(not j_same["ok"] and any("the cycles are the control's: the changed path did not fire" in f for f in j_same["fail"]), "judge_ours: an arm with the control's cycles did not fire")
    j_two = judge_ours("O1", "hs16", "USDCAD", leg, dict(cfgs["hs16"], grid_step_base_pips_sell=49), padded, {FP_KEY: "FP1"}, "FP1", "FPC", {"cycles_raw": [cy(1, 12)]}, ref_doc=dc)
    check(not j_two["ok"] and any("differs from the padded champion in ['grid_step_base_pips_buy', 'grid_step_base_pips_sell'], not in the one declared field grid_step_base_pips_buy" in f for f in j_two["fail"]), "judge_ours: the asked config must differ from the padded champion in the one declared field")
    j_fp = judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, {FP_KEY: "FPC"}, "FPC", "FPC", {"cycles_raw": [cy(1, 12)]}, ref_doc=dc)
    check(any("the arm carries the fingerprint of the champion control" in f for f in j_fp["fail"]), "judge_ours: an arm with the control's fingerprint fails")
    j_noref = judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, {FP_KEY: "FP1"}, "FP1", "FPC", {"cycles_raw": [cy(1, 12)]}, ref_doc=None)
    check(any("the champion control card is not available" in f for f in j_noref["fail"]), "judge_ours: no control, no verdict")
    j_twin = judge_ours("O2", "ls16", "USDCAD", leg, cfgs["ls16"], padded, {FP_KEY: "FP2"}, "FP2", "FPC", {"cycles_raw": [cy(1, 12)]}, ref_doc=dc, twin_doc={"cycles_raw": [cy(1, 12)]})
    check(any("the two arms have the same cycles" in f for f in j_twin["fail"]) and any("(declared: grid_step_base_pips_sell)" in x for x in j_twin["lines"]), "judge_ours: ls16 is declared on the sell side; identical twins fail")
    check(not judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, None, "FP1", "FPC", None)["ok"] and judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, None, "FP1", "FPC", None)["fail"] == ["no card"], "judge_ours: no card is a failure")
    # setka core
    fcore = _Farm(["warn\n41c36b9f\n"])
    check(setka_core_of(_Farm(["a 41c36b9f\n deadbeef\n"])) == "deadbeef", "setka_core_of: the LAST eight-hex word")
    check(setka_core_of(fcore) == "41c36b9f" and fcore.calls[0].startswith("cd /home/worker/setka && /home/worker/setka/venv/bin/python -c") and "provenance.core_sha256()[:8]" in fcore.calls[0] and setka_core_of(_Farm(["nothing"])) is None and setka_core_of(_Farm(["x123456789y"])) is None,
          "setka_core_of: the last eight-hex word of the answer, asked of the dispatch tree's own interpreter")
    # the report
    info = {"when": "24.10.2026 10:30", "md5": "abc", "tree": "b7af381928b9", "check_rc": 0, "plan_sha": "a/b", "ours_cat": "run_catalog/T616_ONESIDE_ALT/USDCAD", "why": {"H1": "hs16", "O0": "control"}, "mem": {"O0": 91.5, "H1": 100.0},
            "core": "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes, the predicted 41c36b9f: HIT", "core_setka": "core_sha256[:8] of the study-dispatch tree (/home/worker/setka): 41c36b9f, equal to the local one: yes", "caveats": mini_caveats(7, 0, 7)}
    j1 = dict(j, tag="H1", numbers=["    this document: x"], arm="hs16_aud0000")
    j2b = dict(jo0, tag="O0", sym="USDCAD", numbers=[])
    j3b = dict(judge_ours("O1", "hs16", "USDCAD", leg, cfgs["hs16"], padded, None, "FP1", "FPC", None), tag="O1")
    jx = dict(j, tag="H2", arm="ls16_aud0000", maxrss_mb=12000.0, wall_s=190.0, numbers=[])
    txt3 = render_mini_g([j1, jx], info)
    check("; largest 12000 MB against the T-614 early price of 14964 MB" in txt3 and "peak memory per history job (MB, ru_maxrss): H1 9000, H2 12000" in txt3 and "farm wall time per history job (s): H1 170, H2 190" in txt3, "mini report: the largest peak, wall time and peak memory per job")
    txt = render_mini_g([j1, j2b, j3b], info)
    ls = txt.split("\n")
    check(ls[0].startswith("T-616 S1g: THE JUDGED MINI-RUN") and ls[1].startswith(PROV + ": written 24.10.2026 10:30 (by date)") and "PREDICTION" in txt and "H1 s1g" in txt and "PASS" in txt and "FAIL" in txt and "MemAvailable at the start: 100.0 GB" in txt
          and "MemAvailable at the start: 91.5 GB" in txt and "not read in this invocation" in txt, "mini report: title, provenance line second, the prediction, a verdict per job, the memory at each start: %s" % ls[:2])
    check("SUMMARY: 2 of 3 jobs PASS; failed: O1 (no card)" in txt and "jobs with cycles different from the reference: 1 of 2; positions that differ: H1 1, O0 0" in txt, "mini report: the summary counts passes and differing jobs (a job with zero differing cycles does not count as differing): %s" % [x for x in txt.split(chr(10)) if x.startswith(("SUMMARY", "  jobs with"))])
    check("history jobs, cycles that differ from the parent on the SCALED side / on the OTHER side: H1 1 / 0" in txt and "core_sha256[:8] local 41c36b9f" in txt and "study-dispatch tree" in txt and "MemAvailable before each start (GB): H1 100.0, O0 91.5" in txt and "farm wall time per history job (s): H1 170" in txt
          and "peak memory per history job (MB, ru_maxrss): H1 9000" in txt and "this document: x" in txt, "mini report: scaled / other side counts, both cores, memory, wall time, peak memory, the numbers of a job")
    check("CAVEATS (typed" in txt and BORDER in txt and "DEBT (owner T-616)" in txt, "mini report: the typed caveats")
    cav = mini_caveats(7, 0, 7)
    check(len(cav) == 4 and "excludes 7 of 7 legs" in cav[1] and "plan champs_ours holds 0 legs" in cav[1] and "(7 legs;" in cav[2] and cav[3].startswith("  - " + BORDER), "mini_caveats: the counts: %s" % cav)
    cav2 = mini_caveats(5, 3, 4)
    check("excludes 4 of 7 legs" in cav2[1] and "plan champs_ours holds 3 legs" in cav2[1] and "(5 legs;" in cav2[2], "mini_caveats: the counts follow the arguments: %s" % cav2[1:3])
    two = dict(judge_ours("O1", "hs16", "USDCAD", leg, dict(cfgs["hs16"], grid_step_base_pips_sell=49), padded, {FP_KEY: "XX"}, "FP1", "FPC", dc, ref_doc=dc), tag="O2")
    check(len(two["fail"]) >= 3, "the failed job of the next check has several reasons: %s" % two["fail"])
    txt_two = render_mini_g([j1, two], info)
    check("failed: O2 (%s)" % two["fail"][0] in txt_two, "mini report: a failed job is listed with its FIRST reason")
    check("written " in MINI_PRED and " 24.10 by date" in MINI_PRED, "the mini-run prediction is in the script, dated by `date`")
    check("all 5 jobs" in MINI_PRED and "41c36b9f" in MINI_PRED and "70 GB" in MINI_PRED and "13.1 GB" in MINI_PRED and "1.5 times 190 s" in MINI_PRED and "T613_S1D" in MINI_PRED and "static False" in MINI_PRED, "the mini-run prediction names its numbers")


def _ug(sym, era, name, n365=0, stuck=0.0, closed=0.0, parent=None, arm_kind=None, income=None, floor=None, yearly=None, trades=None, blocks=None, hang=None, nolabel=(0, 0.0)):
    u = {"sym": sym, "era": era, "name": name, "n365": n365, "stuck": stuck, "closed": closed, "kind": "x", "stratum": None, "parent": parent, "arm_kind": arm_kind, "n_cyc": 10, "blocks": dict(blocks or {}), "nolabel": list(nolabel)}
    if hang:
        u["hang"] = hang
    if income is not None:
        u.update(income=income, floor=floor, yearly=yearly, trades=trades, endmark=income - closed)
    return u


def _mk(per_sym, money=True, closed=(100.0, 90.0, 80.0, 95.0), trades=(100, 105, 130, 100), n_par=2, block_fn=None, missing=None, closed_of=None, endmarks=(10.0, 10.0, 10.0, 10.0)) -> dict:
    """A synthetic world: per pair (parent n365, hs16 n365, ls16 n365, w16 n365) for each of 2 eras x n_par parents; closed profit, trades and end mark per unit as (parent, hs16, w16, ls16);
    closed_of(sym) gives the closed profits of one pair."""
    cands, parents, w16 = [], {}, {}
    for sym, (pn, hn, ln, wn) in per_sym.items():
        closed_t = closed_of(sym) if closed_of else closed
        for era in S1.ERAS:
            for i in range(n_par):
                par = "f_%s%04d" % (sym[:3].lower(), i)
                hang = "buy" if i % 2 == 0 else "sell"

                def mk(name, n, kind, arm=None):
                    return _ug(sym, era, name, n365=n, closed=closed_t[kind], parent=par, arm_kind=arm, income=(closed_t[kind] + endmarks[kind]) if money else None, floor=100.0, yearly=1.0, trades=trades[kind], hang=hang,
                               blocks=(block_fn(sym, era, name, i) if block_fn else {}))
                parents[(sym, era, par)] = mk(par, pn, 0)
                cands.append(mk("hs16_" + par, hn, 1, "hs16"))
                cands.append(mk("ls16_" + par, ln, 3, "ls16"))
                w16[(sym, era, par)] = mk("w16_" + par, wn, 2, "w16")
    return {"cands": cands, "parents": parents, "w16": w16, "missing": dict({"hs16": 0, "ls16": 0, "parents": 0, "w16": 0}, **(missing or {}))}


def _world4(par, hs, ls, w16, **kw):
    """One pair, 2 eras x 2 parents = 4 units; the totals are given over the 4 units."""
    return _mk({"AUDCAD": (par // 4, hs // 4, ls // 4, w16 // 4)}, **kw)


def _t_stats(check, near) -> None:
    # tape-start half-year share
    pu = lambda sym, era, name, blocks, n: _ug(sym, era, name, n365=n, blocks=blocks)                                # noqa: E731
    p1 = pu("AUDCAD", "early", "p", {"2010H1": [3, 5.0], "2012H2": [2, 5.0]}, 5)
    a1 = pu("AUDCAD", "early", "a", {"2010H1": [1, 1.0], "2012H2": [2, 5.0]}, 3)
    p2 = pu("EURCAD", "mid", "p", {"2015H1": [4, 5.0], "2016H1": [1, 5.0]}, 5)
    a2 = pu("EURCAD", "mid", "a", {"2015H1": [4, 5.0]}, 4)
    pairs = [(a1, p1), (a2, p2)]
    s = tape_start_stats(pairs, "early")
    check(s == {"label": "2010H1", "n": 1, "p_first": 3, "a_first": 1, "p_all": 5, "a_all": 3}, "tape_start_stats: the first half-year of the early window is 2010H1: %s" % s)
    sm = tape_start_stats(pairs, "mid")
    check(sm["label"] == "2015H1" and sm["p_first"] == 4 and sm["a_first"] == 4 and sm["p_all"] == 5 and sm["a_all"] == 4 and tape_start_stats(pairs, "early")["n"] == 1, "tape_start_stats: the mid window starts in 2015H1: %s" % sm)
    ln = tape_start_line("early 2010H1", s)
    check("parent baskets opened there 3 of 5 (share 0.60); the reduction 2 of 2 is carried by it (share 1.00); baskets opened after it 2 -> 2 (reduction 0.000)" in ln, "tape_start_line: %s" % ln)
    ln0 = tape_start_line("x", {"p_first": 1, "a_first": 1, "p_all": 2, "a_all": 2})
    check("(share n/a (no reduction))" in ln0 or "n/a (no reduction)" in ln0, "tape_start_line: no reduction, no share: %s" % ln0)
    ln00 = tape_start_line("x", {"p_first": 2, "a_first": 0, "p_all": 2, "a_all": 0})
    check("baskets opened after it 0 -> 0 (reduction n/a)" in ln00, "tape_start_line: nothing opened after the first half-year: %s" % ln00)
    tl = tape_start_lines(pairs)
    check(tl[0].startswith("tape-start half-year share") and len(tl) == 4 and "early 2010H1" in tl[1] and "mid 2015H1" in tl[2] and "both eras" in tl[3] and "parent baskets opened there 7 of 10 (share 0.70)" in tl[3], "tape_start_lines: per era and in all: %s" % tl)
    check(len(tape_start_lines([(a1, p1)])) == 2 and tape_start_lines([]) == [], "tape_start_lines: one era has no 'both' line, no pairs no lines")
    # blocks
    c = block_contribs(pairs)
    check(c == {("AUDCAD", "early", "2010H1"): 2, ("EURCAD", "mid", "2016H1"): 1}, "block_contribs: baskets of the parent minus the arm per pair x era x half-year, zero blocks left out: %s" % c)
    nl = block_contribs([(_ug("A", "early", "a", blocks={}, nolabel=(0, 0.0)), _ug("A", "early", "p", blocks={}, nolabel=(2, 0.0)))])
    check(nl == {("A", "early", "nolabel"): 2}, "block_contribs: baskets with no open time form their own block")
    tb = top_block_lines(pairs)
    check(tb[0].startswith("blocks (pair x era x half-year of the open date): 2 blocks differ; total reduction 3 (blocks with fewer baskets in the arm add 3, with more 0)") and "the 1 largest blocks add to 2, at least 50 percent of the total reduction" in tb[1]
          and tb[2] == "    top 5: AUDCAD early 2010H1 +2, EURCAD mid 2016H1 +1", "top_block_lines: %s" % tb)
    pu3 = [(pu("S", "early", "a%d" % i, {"2010H1": [0, 0.0]}, 0), pu("S", "early", "p%d" % i, {"2010H1": [1, 0.0]}, 1)) for i in range(2)]
    pu3 = [(dict(a, sym="S%d" % i), dict(p, sym="S%d" % i)) for i, (a, p) in enumerate(pu3)]
    tb3 = top_block_lines(pu3)
    check("the 1 largest blocks add to 1, at least 50 percent of the total reduction" in tb3[1], "top_block_lines: exactly half of the reduction is reached by the first block (the bar is inclusive): %s" % tb3[1])
    tol_pairs = [(pu("S%d" % i, "early", "a", {"2010H1": [0, 0.0]}, 0), pu("S%d" % i, "early", "p", {"2010H1": [v, 0.0]}, v)) for i, v in enumerate([7, 6, 6, 6])]
    ttol = top_block_lines(tol_pairs, share=0.28)
    check("the 1 largest blocks add to 7, at least 28 percent of the total reduction" in ttol[1], "top_block_lines: 28 percent of 25 is 7.000000000000001 in floats: the first block (7) reaches it within the tolerance: %s" % ttol[1])
    neg = top_block_lines([(pu("S", "early", "a", {"2010H1": [3, 0.0]}, 3), pu("S", "early", "p", {"2010H1": [1, 0.0]}, 1))])
    check("total reduction -2 (blocks with fewer baskets in the arm add 0, with more 2)" in neg[0] and len(neg) == 2, "top_block_lines: an arm with MORE baskets has no reduction to carry: %s" % neg)
    check(top_block_lines([(pu("S", "early", "a", {}, 0), pu("S", "early", "p", {}, 0))]) == ["blocks: no basket differs between the arms and their parents"], "top_block_lines: nothing differs")
    many = [(pu("S%d" % i, "early", "a", {"2010H1": [0, 0.0]}, 0), pu("S%d" % i, "early", "p", {"2010H1": [v, 0.0]}, v)) for i, v in enumerate([5, 3, 1, 1, 1, 1, 1])]
    tm = top_block_lines(many)
    check("the 2 largest blocks add to 8, at least 50 percent of the total reduction" in tm[1] and tm[2].startswith("    top 5: S0 early 2010H1 +5, S1 early 2010H1 +3, S2 early 2010H1 +1") and tm[2].count("+") == 5, "top_block_lines: the smallest set reaching half, the top five in order: %s" % tm[1:])
    # the hanging-side split
    hs = lambda hang, n, nn: (dict(_ug("S", "early", "a", n365=nn), hang=hang), _ug("S", "early", "p", n365=n))                # noqa: E731
    hl = hang_split_lines([hs("buy", 10, 6), hs("buy", 10, 8), hs("sell", 10, 10)])
    check(hl == ["buy / sell split of the hanging side: hanging side buy: 2 units, baskets 20 -> 14, reduction 0.300; hanging side sell: 1 units, baskets 10 -> 10, reduction 0.000"], "hang_split_lines: %s" % hl)
    check("hanging side sell: no unit" in hang_split_lines([hs("buy", 10, 6)])[0], "hang_split_lines: a side with no unit is said")
    sl = segment_lines([(a1, p1)])
    check(sl[0].startswith("basket reduction by era: early 0.400 (5 -> 3)") and any(x.startswith("buy / sell split") for x in sl) and any(x.startswith("tape-start") for x in sl) and any(x.startswith("blocks (") for x in sl), "segment_lines: era split, hang split, tape-start share, blocks: %s" % sl[0])
    # same_margin, closed losses, trades closeness
    w = _world4(1000, 820, 900, 700)
    hs_u = [u for u in w["cands"] if u["arm_kind"] == "hs16"]
    pm = S1.pair_units(hs_u, w["parents"])
    tri = V.same_unit_triples(pm, w["w16"])
    check(near(same_margin(tri, 0.6), 0.18 - 0.6 * 0.3) and same_margin([], 0.6) is None, "same_margin: reduction of the arm minus share x the reduction of w16: %s" % same_margin(tri, 0.6))
    w0 = _world4(1000, 820, 900, 1000)
    tri0 = V.same_unit_triples(S1.pair_units([u for u in w0["cands"] if u["arm_kind"] == "hs16"], w0["parents"]), w0["w16"])
    check(same_margin(tri0, 0.6) is None, "same_margin: w16 that does not reduce leaves the reading undefined")
    check(closed_losses(tri) == (4 * (100.0 - 90.0), 4 * (100.0 - 80.0)), "closed_losses: parent minus arm and parent minus w16, summed: %s" % (closed_losses(tri),))
    tc = trades_closeness(tri)
    check(near(tc[0], 1.05) and near(tc[1], 1.30) and near(tc[2], 0.05) and near(tc[3], 0.30) and tc[4] == 4 and tc[5] == 400, "trades_closeness: ratios to the parent, distances from 1.0, units, parent trades: %s" % (tc,))
    wn = _world4(1000, 820, 900, 700, money=False)
    check(trades_closeness(V.same_unit_triples(S1.pair_units([u for u in wn["cands"] if u["arm_kind"] == "hs16"], wn["parents"]), wn["w16"])) is None, "trades_closeness: no trades, no reading")
    check(arm_units(w["cands"], "hs16") == hs_u and len(arm_units(w["cands"], "ls16")) == 4 and block_n({"blocks": {"x": [3, 1.0]}}, "x") == 3 and block_n({"blocks": {}}, "x") == 0 and block_n({}, "x") == 0, "arm_units, block_n")


def _t_score(check, near) -> None:
    def sc(world, i):
        return [it for it in score_all(world) if it["id"] == i][0]
    word = lambda it: V.word_v(it)                                                                                   # noqa: E731
    # (24) the text bar 0.104, inclusive, and the same-units bar 0.6 x w16
    blk = lambda sym, era, name, i: {T.window_labels(era)[0]: [3 if name.startswith("f_") else 1, 1.0]}                                  # noqa: E731
    it = sc(_world4(1000, 896, 900, 840, block_fn=blk), 24)
    check(it["hit"] is True and not it.get("split") and word(it) == "HIT", "(24): exactly 10.4 percent is a HIT (w16 at 16 percent: 0.6 x 16 = 9.6 is below it, so the same-units reading agrees)")
    it10 = sc(_world4(1000, 900, 900, 840), 24)
    check(it10["hit"] is False and word(it10) == "SPLIT" and it10["alts"][0].startswith("SPLIT: the written bar reads MISS, the same-units reading HIT"), "(24): 10.0 percent misses the written 10.4 but clears 0.6 x 16 percent on the same units: SPLIT, written MISS")
    check("hs16 reduction 0.104 against the written bar 0.104" in it["value"] and "on the same units 0.104 against w16 0.160" in it["value"], "(24) value text: %s" % it["value"])
    check(word(sc(_world4(1000, 820, 900, 700), 24)) == "HIT", "(24): hs16 at exactly 0.6 x w16's reduction on the same units (0.18 against 0.18) and above 10.4 percent is a HIT")
    it2 = sc(_world4(1000, 824, 900, 700), 24)
    check(word(it2) == "SPLIT" and it2["alts"][0].startswith("SPLIT: the written bar reads HIT, the same-units reading MISS - both printed, neither chosen"), "(24): 17.6 percent against w16's 30 percent: the text bar says HIT, the same-units bar (18.0) says MISS: SPLIT")
    it3 = sc(_world4(1000, 950, 900, 700), 24)
    check(word(it3) == "MISS" and not it3.get("split"), "(24): 5 percent is a MISS on both readings")
    it4 = sc(_world4(1000, 800, 900, 700), 24)
    check(word(it4) == "HIT" and any("SAME UNITS" in a and "-> HIT" in a for a in it4["alts"]), "(24): the same-units reading is printed beside the written bar")
    it5 = sc(_world4(1000, 800, 900, 1000), 24)
    check(word(it5) == "HIT" and any("n/a (w16 does not reduce)" in a for a in it5["alts"]), "(24): w16 that does not reduce leaves the same-units reading undefined; the written bar decides")
    check(any(a.startswith("leave-one-pair-out hs16 minus 0.60 x w16 on the same units") for a in it["alts"]) and any(a.startswith("leave-one-pair-out hs16 reduction against the written 0.104") for a in it["alts"]) and any(a.startswith("basket reduction by era") for a in it["alts"])
          and any(a.startswith("tape-start half-year share") for a in it["alts"]) and any(a.startswith("blocks (pair") for a in it["alts"]) and any(a.startswith("buy / sell split of the hanging side") for a in it["alts"]), "(24): the segment decomposition is printed under the item")
    empty = {"cands": [], "parents": {}, "w16": {}, "missing": {}}
    check(sc(empty, 24)["hit"] is None and sc(empty, 25)["hit"] is None and sc(empty, 26)["hit"] is None and sc(empty, 27)["hit"] is None and all(word(sc(empty, i)) == "NOT SCORABLE" for i in (24, 25, 26, 27)), "no documents: every item is NOT SCORABLE, never a MISS")
    # (25) strictly under 8.7 percent, strictly under half of w16's
    check(word(sc(_world4(4000, 3800, 3652, 2800), 25)) in ("MISS", "SPLIT") and sc(_world4(4000, 3800, 3652, 2800), 25)["hit"] is False, "(25): exactly 8.7 percent is NOT under 8.7 percent: MISS on the written bar")
    it25 = sc(_world4(4000, 3800, 3656, 2800), 25)
    check(it25["hit"] is True and "ls16 reduction 0.086" in it25["value"], "(25): 8.6 percent is under 8.7 percent")
    it25b = sc(_world4(4000, 3800, 3404, 2800), 25)
    check(word(it25b) == "SPLIT" and it25b["hit"] is False and any("-> HIT" in a and "SAME UNITS" in a for a in it25b["alts"]), "(25): 14.9 percent is above the written 8.7 but under half of w16's 30 percent on the same units: SPLIT")
    it25c = sc(_world4(4000, 3800, 3400, 2800), 25)
    check(any("SAME UNITS" in a and "-> MISS" in a for a in it25c["alts"]), "(25): exactly half of w16's reduction on the same units is NOT under half")
    it25d = sc(_world4(4000, 3800, 4100, 2800), 25)
    check(it25d["hit"] is True, "(25): an ls16 that RAISES the baskets reduces by less than half")
    it25e = sc(_world4(4000, 3800, 3800, 4000), 25)
    check(it25e["hit"] is True and not it25e.get("split") and any("n/a (w16 does not reduce)" in a for a in it25e["alts"]), "(25): w16 that does not reduce leaves the same-units reading undefined")
    # (26)
    check(sc(_world4(1000, 800, 900, 700, closed=(100.0, 86.0, 80.0, 95.0)), 26)["hit"] is True, "(26): hs16 loses exactly 70 percent of what w16 loses (56 of 80): a HIT")
    it26 = sc(_world4(1000, 800, 900, 700, closed=(100.0, 85.0, 80.0, 95.0)), 26)
    check(it26["hit"] is False and "share 0.75 (bar <= 0.70)" in it26["value"], "(26): 60 of 80 is a MISS: %s" % it26["value"])
    it26e = sc(_world4(1000, 800, 900, 700, closed=(0.0, -0.525, -0.75, 0.0)), 26)
    check(it26e["hit"] is True, "(26): 2.1 of 3.0 is 70 percent although 0.7 x 3.0 is 2.0999999999999996 in floats (the bar has a tolerance): %s" % it26e["value"])
    three = {"AUDCAD": (250, 200, 225, 175), "EURCAD": (250, 200, 225, 175), "GBPCAD": (250, 200, 225, 175)}
    it26f = sc(_mk(three, closed=(100.0, 86.0, 80.0, 95.0)), 26)
    check(it26f["hit"] is True and any("AUDCAD 112 of 160 -> HIT" in a and "GBPCAD 112 of 160 -> HIT" in a for a in it26f["alts"]), "(26): leaving one pair out lands exactly on 70 percent (112 of 160): HIT, the bar is inclusive there too: %s" % [a for a in it26f["alts"] if a.startswith("leave-one")])
    it26g = sc(_mk(three, closed_of=lambda sym: (100.0, 90.0, 80.0, 95.0) if sym == "AUDCAD" else (100.0, 90.0, 100.0, 95.0)), 26)
    check(any("AUDCAD undefined (w16 loses nothing)" in a and "EURCAD 80 of 80 -> MISS" in a for a in it26g["alts"]), "(26): the leave-out that removes the only pair where w16 loses is undefined, not a MISS: %s" % [a for a in it26g["alts"] if a.startswith("leave-one")])
    check(any("units where closed profit is lower than the parent's: hs16 4, w16 4 of 4" in a for a in it26["alts"]), "(26): the units with lower closed profit are counted for both arms")
    it26h = sc(_world4(1000, 800, 900, 700, endmarks=(10.0, 14.0, 7.0, 10.0)), 26)
    check(any("(arm minus parent) hs16 16, w16 -12" in a for a in it26h["alts"]), "(26): the end mark is printed apart as a difference arm minus parent: %s" % [a for a in it26h["alts"] if "end mark" in a])
    it26b = sc(_world4(1000, 800, 900, 700, closed=(100.0, 120.0, 80.0, 95.0)), 26)
    check(it26b["hit"] is True, "(26): an hs16 that GAINS closed profit loses less than 70 percent of w16's loss")
    it26c = sc(_world4(1000, 800, 900, 700, closed=(100.0, 90.0, 100.0, 95.0)), 26)
    check(it26c["hit"] is None and "w16 does NOT lose closed profit on these units" in " ".join(it26c["alts"]) and word(it26c) == "NOT SCORABLE", "(26): w16 that loses nothing leaves the item undefined")
    check(any(a.startswith("leave-one-pair-out (hs16 loss of w16 loss") for a in it26["alts"]) and any(a.startswith("early: hs16 loss") for a in it26["alts"]) and any(a.startswith("hanging side buy: hs16 loss") for a in it26["alts"]) and any("units where closed profit is lower than the parent's" in a for a in it26["alts"]), "(26): the segments")
    check(any("end mark apart: sum over the units of (arm minus parent) hs16 0, w16 0" in a for a in it26["alts"]), "(26): the end mark is printed apart (income - closed profit)")
    # (27)
    check(sc(_world4(1000, 800, 900, 700, trades=(100, 105, 130, 100)), 27)["hit"] is True, "(27): 1.05 against 1.30 is closer to 1.0")
    check(sc(_world4(1000, 800, 900, 700, trades=(100, 95, 105, 100)), 27)["hit"] is False, "(27): 0.95 and 1.05 are the same distance from 1.0: not CLOSER (a tie within the tolerance is a MISS)")
    check(sc(_world4(1000, 800, 900, 700, trades=(100, 102, 105, 100)), 27)["hit"] is True and sc(_world4(1000, 800, 900, 700, trades=(100, 108, 105, 100)), 27)["hit"] is False, "(27): strictly closer, either side of 1.0")
    it27t = sc(_world4(1000, 800, 900, 700, trades=(100, 90, 110, 100)), 27)
    check(it27t["hit"] is False, "(27): 0.9 and 1.1 are the same distance from 1.0 up to float noise (0.09999999999999998 against 0.10000000000000009): not CLOSER: %s" % it27t["value"])
    w27 = _world4(1000, 800, 900, 700)
    w27["w16"][("AUDCAD", "early", "f_aud0000")]["trades"] = None
    it27m = sc(w27, 27)
    check("over 3 units" in it27m["value"] and it27m["hit"] is True, "(27): a unit whose w16 document has no trades is left out of the trades reading: %s" % it27m["value"])
    it27z = sc(_world4(1000, 800, 900, 700, trades=(0, 0, 0, 0)), 27)
    check(it27z["hit"] is None and "parents have no trade" in it27z["value"], "(27): parents with no trade at all leave the item undefined")
    it27l = sc(_mk(three, trades=(100, 95, 105, 100)), 27)
    ll = [a for a in it27l["alts"] if a.startswith("leave-one-pair-out")][0]
    check(it27l["hit"] is False and ll.count("-> MISS") == 3 and "-> HIT" not in ll, "(27): equal distances are a MISS in every leave-out as well: %s" % ll)
    it27n = sc(_world4(1000, 800, 900, 700, money=False), 27)
    check(it27n["hit"] is None and "trades not computed" in it27n["value"], "(27): --no-money leaves it NOT SCORABLE")
    check(any(a.startswith("leave-one-pair-out (|hs16 - 1| vs |w16 - 1|") for a in sc(_world4(1000, 800, 900, 700), 27)["alts"]) and any(a.startswith("early: hs16 ratio") for a in sc(_world4(1000, 800, 900, 700), 27)["alts"]), "(27): the segments")
    # leave-one-pair-out flips
    flip = _mk({"AUDCAD": (100, 50, 100, 40), "EURCAD": (100, 100, 100, 90), "GBPCAD": (100, 100, 100, 90)})
    fl = [a for a in sc(flip, 24)["alts"] if a.startswith("leave-one-pair-out hs16 reduction against the written 0.104")][0]
    check(sc(flip, 24)["hit"] is True and "FAILS without AUDCAD" in fl and "bar met in 2 of 3 leave-outs" in fl, "(24): the pair that carries the reduction is named: %s" % fl)
    # incomplete
    inc = _world4(1000, 896, 900, 840, missing={"hs16": 2})
    ii = score_all(inc)
    check(ii[0].get("incomplete") and word(ii[0]) == "INCOMPLETE" and ii[0]["alts"][0] == "INCOMPLETE: 2 documents missing; the reading so far would be HIT" and ii[2].get("incomplete") and ii[3].get("incomplete") and not ii[1].get("incomplete"),
          "an item whose documents are not all there is INCOMPLETE and says what its reading would be: hs16 missing marks (24) (26) (27), not (25)")
    inc2 = score_all(_world4(1000, 896, 900, 840, missing={"w16": 1}))
    check(all(i.get("incomplete") for i in inc2), "a missing w16 document makes every item INCOMPLETE")
    inc3 = score_all(_world4(1000, 896, 900, 840, missing={"parents": 1}))
    check(all(i.get("incomplete") for i in inc3) and score_all(_world4(1000, 896, 900, 840, missing={"ls16": 1}))[1].get("incomplete") and not score_all(_world4(1000, 896, 900, 840, missing={"ls16": 1}))[0].get("incomplete"), "missing parents mark every item, a missing ls16 only (25)")
    check(NEEDS == {24: ("hs16", "parents", "w16"), 25: ("ls16", "parents", "w16"), 26: ("hs16", "parents", "w16"), 27: ("hs16", "parents", "w16")}, "the documents each item reads")
    # decision rules
    def dl(h24, h26, **flags):
        items = [{"id": 24, "hit": h24, "alts": [], "value": ""}, {"id": 26, "hit": h26, "alts": [], "value": ""}]
        for k, v in flags.items():
            items[0 if k == "i24" else 1][v] = True
        return decision_lines_g(items)
    check([x.rsplit(": ", 1)[1] for x in dl(True, True)[:3]] == ["APPLIES", "does not apply", "does not apply"], "decision: (24) and (26) hold -> rule 1")
    check([x.rsplit(": ", 1)[1] for x in dl(True, False)[:3]] == ["does not apply", "APPLIES", "does not apply"], "decision: (24) holds, (26) fails -> rule 2")
    check([x.rsplit(": ", 1)[1] for x in dl(False, True)[:3]] == ["does not apply", "does not apply", "APPLIES"] and [x.rsplit(": ", 1)[1] for x in dl(False, False)[:3]] == ["does not apply", "does not apply", "APPLIES"], "decision: (24) fails -> rule 3, rules 1 and 2 do not apply")
    check([x.rsplit(": ", 1)[1] for x in dl(True, None)[:3]] == ["PENDING", "PENDING", "does not apply"] and [x.rsplit(": ", 1)[1] for x in dl(None, None)[:3]] == ["PENDING", "PENDING", "PENDING"] and [x.rsplit(": ", 1)[1] for x in dl(None, True)[:3]] == ["PENDING", "does not apply", "PENDING"], "decision: an item that is not scorable leaves the rules it decides pending")
    check([x.rsplit(": ", 1)[1] for x in dl(None, False)[:3]] == ["does not apply", "PENDING", "PENDING"], "decision: (26) failing alone settles rule 1 only")
    check([x.rsplit(": ", 1)[1] for x in dl(True, True, i24="incomplete")[:3]] == ["PENDING", "does not apply", "PENDING"] and [x.rsplit(": ", 1)[1] for x in dl(True, True, i24="split")[:3]] == ["PENDING", "does not apply", "PENDING"]
          and [x.rsplit(": ", 1)[1] for x in dl(True, False, i24="incomplete")[:3]] == ["does not apply", "PENDING", "PENDING"], "decision: an incomplete or split item is pending, not a word (rule 2 cannot apply when (26) holds, whatever (24) is)")
    check(decision_lines_g([])[-1] == "a SEARCH is not designed by any outcome; nothing here changes a live bot or a champion." and len(decision_lines_g([])) == 4, "decision: the last written rule is always printed")
    cnt = score_counts([{"hit": True, "id": 1}, {"hit": False, "id": 2}, {"hit": None, "id": 3}, {"hit": True, "id": 4, "incomplete": True}, {"hit": True, "id": 5, "split": True}])
    check(cnt == (1, 1, 1, 1, 1), "score_counts: hit, miss, incomplete, split, not scorable")
    check(TEXT[24].count("10.4 percent") == 1 and "60 percent of w16's 17.3" in TEXT[24] and "8.7 percent" in TEXT[25] and "less than half" in TEXT[25] and "at most 70 percent" in TEXT[26] and "closer to 1.0" in TEXT[27], "the item texts are those of predict_1024side")
    # the report
    w = _world4(1000, 896, 900, 840)
    items = score_all(w)
    data = dict(w, hist=[], s1d={}, ours=[], census=dict(new_report(), units=112, kept=109, hang={"buy": 56, "sell": 53}, hang_by_era={"early": {"buy": 22, "sell": 32}, "mid": {"buy": 34, "sell": 21}}, excluded=[("A", "early", "f_x", "zero", {"buy": 0.0, "sell": 0.0})] * 3),
                missing_hist=0, missing_s1d=0, drift=[], ours_note="note about ours")
    info = {"when": "24.10.2026 12:00", "flags": " --no-money", "md5": "abc", "plan_sha": "a/b/c/d"}
    txt = render_score(items, data, info)
    ls = txt.split("\n")
    check(ls[0].startswith("T-616 S1g: predictions (24)-(27)") and ls[1].startswith(PROV + ": written 24.10.2026 12:00 (by date) by `python -X utf8 scripts/t616_oneside.py --score --no-money`") and "(sha256 a/b/c/d)" in ls[1] and "script md5 abc" in ls[1] and "09:43 24.10" in ls[1], "score report: title, provenance line second with the flags and the plan sha: %s" % ls[1][:120])
    check("POPULATION of the written hanging-side rule over the candidates: 112 considered, 3 EXCLUDED by the written rule (3 with no stuck day on either side, 0 with equal stuck days)" in txt and "hanging side of the 109 units that remain: buy 56 / sell 53 (early 22/32, mid 34/21)" in txt, "score report: the census of the rule (excluded units counted, the buy / sell split)")
    check("DOCUMENTS: hs16 4 read, 0 missing; ls16 4 read, 0 missing; f_ parents (local) 4 read, 0 missing; S1b w16 comparator 4 read, 0 missing" in txt, "score report: the documents")
    w5 = _world4(1000, 896, 900, 840)
    w5["cands"] = [u for u in w5["cands"] if not (u["arm_kind"] == "ls16" and u["era"] == "mid" and u["name"].endswith("0001"))]
    w5["missing"]["ls16"] = 1
    t5 = render_score(score_all(w5), dict(data, cands=w5["cands"], missing=w5["missing"]), info)
    check("DOCUMENTS: hs16 4 read, 0 missing; ls16 3 read, 1 missing; f_ parents (local) 4 read, 0 missing; S1b w16 comparator 4 read, 0 missing" in t5, "score report: the documents of each arm are counted apart: %s" % [x for x in t5.split(chr(10)) if x.startswith("DOCUMENTS")])
    check("(24) HIT:" in txt and "(25) MISS:" in txt and "(26) HIT:" in txt and "(27) HIT:" in txt and "SCORE: 3 HIT, 1 MISS, 0 incomplete, 0 split, 0 not scorable of 4 items" in txt, "score report: every item with its own word, the score line: %s" % [x for x in txt.split(chr(10)) if x.startswith(("(2", "SCORE"))])
    tl = txt.split(chr(10))

    def both_row(title):
        i = [k for k, x in enumerate(tl) if x.startswith(title)][0]
        return tl[i + 4]
    check("1000>896" in both_row("PAIRED: hs16 against its f_ parent") and "1000>840" in both_row("PAIRED (comparator): w16 (S1b, both sides x1.6) against the same f_ parents on the SAME 4 units as hs16") and "840>896" in both_row("PAIRED: hs16 against w16 on the SAME 4 units")
          and "1000>900" in both_row("PAIRED: ls16 against its f_ parent") and "840>900" in both_row("PAIRED: ls16 against w16 on the SAME 4 units"), "score report: baskets run parent -> arm, parent -> w16, w16 -> arm in the three tables")
    check("DECISION RULES of predict_1024side:" in txt and txt.count("PAIRED: hs16 against its f_ parent") == 1 and txt.count("PAIRED: ls16 against its f_ parent") == 1 and "PAIRED (comparator): w16 (S1b, both sides x1.6) against the same f_ parents on the SAME 4 units as hs16" in txt
          and "PAIRED: hs16 against w16 on the SAME 4 units" in txt and "PAIRED: ls16 against w16 on the SAME 4 units" in txt, "score report: every arm is paired to its parent AND to w16 on the same units")
    check("CHAMPIONS ON HISTORY" in txt and "CHAMPIONS ON OUR TAPE" in txt and "no ours card of S1g exists yet. note about ours" in txt and "CAVEATS (typed" in txt and BORDER in txt and "note about ours" in txt, "score report: champions on history and on our tape, typed caveats, the ours note")
    check("trades p>a (ratio)" in txt and "d closed" in txt and "d end mark" in txt and "floor" in txt, "score report: the table columns (closed profit and end mark apart, floor, trades)")
    cv = caveat_lines(dict(data, drift=["row x"], ours_note=""))
    check(any("DEBT (owner T-616): the plan file differs from the plan the written rule produces now (1 differences, first: row x)" in x for x in cv) and len(cv) == 4 and cv[0].startswith("CAVEATS (typed"), "caveat_lines: a plan that drifted from the rule is a DEBT with its owner")
    # champions on history, ours: tables and notes
    hu = lambda sym, era, name, n, arm: dict(_ug(sym, era, name, n365=n, closed=50.0, income=60.0, floor=100.0, yearly=1.0, trades=10, arm_kind=arm), hang="buy")                # noqa: E731
    d2 = dict(data, hist=[hu("AUDCAD", "early", "hs16", 1, "hs16"), hu("AUDCAD", "early", "ls16", 2, "ls16")],
              s1d={("AUDCAD", "early", "noop"): hu("AUDCAD", "early", "noop", 3, None), ("AUDCAD", "early", "st160"): hu("AUDCAD", "early", "st160", 0, None)})
    check([p[0]["name"] for p in hist_pairs(d2, "hs16")] == ["hs16"] and [p[1]["name"] for p in hist_pairs(d2, "hs16")] == ["noop"] and [p[0]["name"] for p in hist_pairs(d2, "st160")] == ["st160"] and hist_pairs(dict(d2, s1d={}), "hs16") == [], "hist_pairs: the champion arm against the S1d noop of its cell, st160 as the comparator")
    t2 = render_score(items, d2, info)
    check("PAIRED: champion hs16 against the S1d noop on the same window (1 cells)" in t2 and "PAIRED: champion ls16 against the S1d noop" in t2 and "PAIRED: champion st160 against the S1d noop" in t2, "score report: the champion tables on history")
    legs = [{"rule": "history-alt", "sym": "USDCAD", "hang": "buy", "units": {"champion": hu("USDCAD", "ours", "champion", 0, "champion"), "hs16": hu("USDCAD", "ours", "hs16", 0, "hs16"), "ls16": None, "old_champion": None, "st160": hu("USDCAD", "ours", "st160", 0, "st160")}},
            {"rule": "history-alt", "sym": "GBPCHF", "hang": "sell", "units": {"champion": None, "hs16": None, "ls16": None, "old_champion": None, "st160": None}}]
    ol = ours_pair_lines(dict(data, ours=legs))
    check(any("PAIRED: ours USDCAD, hs16 against the champion control (T616 control) on OUR tape; hanging side buy, rule history-alt" in x for x in ol) and any("ours USDCAD, st160" in x for x in ol) and not any("ours USDCAD, ls16" in x for x in ol) and any("ours GBPCHF (history-alt rule): no champion card yet" in x for x in ol),
          "ours_pair_lines: an arm against the control, an absent card is skipped, a leg with no card is said")
    both = [{"rule": "history-alt", "sym": "USDCAD", "hang": "buy", "units": {"champion": hu("USDCAD", "ours", "champion", 7, "champion"), "hs16": hu("USDCAD", "ours", "hs16", 0, "hs16"), "ls16": None, "old_champion": hu("USDCAD", "ours", "champion", 9, "champion"), "st160": None}}]
    ob = ours_pair_lines(dict(data, ours=both))
    check(any("(T616 control)" in x for x in ob) and any("baskets p>a" in x for x in ob) and any(" 7>0 " in x for x in ob) and not any(" 9>0 " in x for x in ob), "ours_pair_lines: the T616 control is the baseline when both champions exist: %s" % ob[2:4])
    two_legs = [{"rule": "history-alt", "sym": "USDCAD", "hang": "buy", "units": {"champion": hu("USDCAD", "ours", "champion", 7, "champion"), "hs16": hu("USDCAD", "ours", "hs16", 1, "hs16"), "ls16": None, "old_champion": None, "st160": None}},
                {"rule": "history-alt", "sym": "GBPCHF", "hang": "sell", "units": {"champion": hu("GBPCHF", "ours", "champion", 5, "champion"), "hs16": hu("GBPCHF", "ours", "hs16", 2, "hs16"), "ls16": None, "old_champion": None, "st160": None}},
                {"rule": "ours-card", "sym": "AUDCAD", "hang": "buy", "units": {"champion": hu("AUDCAD", "ours", "champion", 4, "champion"), "hs16": hu("AUDCAD", "ours", "hs16", 4, "hs16"), "ls16": None, "old_champion": None, "st160": None}}]
    ot = ours_pair_lines(dict(data, ours=two_legs))
    pl = [i for i, x in enumerate(ot) if x.startswith("PAIRED: ours hs16 against the champion control on OUR tape, 2 legs pooled (rule history-alt)")]
    check(len(pl) == 1 and " 12>3 " in ot[pl[0] + 4] and any("1 legs pooled (rule ours-card)" in x for x in ot) and pl[0] < min(i for i, x in enumerate(ot) if x.startswith("PAIRED: ours USDCAD, hs16")),
          "ours_pair_lines: the arms pooled over the legs of one plan rule come first (baskets 7 + 5 = 12 -> 1 + 2 = 3), the plan rules are never pooled together, then the per-leg tables: %s" % ot[:6])
    legs2 = [{"rule": "ours-card", "sym": "USDCAD", "hang": "buy", "units": {"champion": None, "hs16": hu("USDCAD", "ours", "hs16", 0, "hs16"), "ls16": None, "old_champion": hu("USDCAD", "ours", "champion", 0, "champion"), "st160": None}}]
    check(any("(T613_S1D control)" in x for x in ours_pair_lines(dict(data, ours=legs2))), "ours_pair_lines: the T613_S1D champion is the control when the T616 one is absent")
    check("on OUR tape the WRITTEN hanging-side rule excludes 7 of 7 legs" in ours_note({"champs_ours": {"legs": {}, "excluded": dict((s, {"why": "zero"}) for s in S1.PAIRS)}}) and "AUDCAD zero" in ours_note({"champs_ours": {"legs": {}, "excluded": {"AUDCAD": {"why": "zero"}}}})
          and "holds 1 legs (excluded: AUDCAD)" in ours_note({"champs_ours": {"legs": {"X": 1}, "excluded": {"AUDCAD": {}}}}) and "not written" in ours_note({"champs_ours": None}) and "not written" in ours_note({}), "ours_note")
    check(ours_note({"champs_ours": {"legs": {}, "excluded": {}}}).count("none listed") == 1, "ours_note: no listed exclusion")


def _t_load(check, near) -> None:
    rows, _n, _r, base_of, fresh_of = _plans_c()
    hrows, _hn, _hr = plan_champs_hist(base_of, lambda s: ("CAT", "abcd1234ffff"), _hang_h)
    s1b = [S1.row(r["sym"], r["era"], "w16_" + r["parent"].split("_", 1)[1], {"p": 1}, False, "s1b", "s1b", parent=r["parent"], arm_kind="w16") for r in rows if r["arm_kind"] == "hs16"]
    s1b += [S1.row("AUDCAD", "early", "w16t_aud0000", {"p": 1}, False, "s1b", "s1b", parent="f_aud0000", arm_kind="w16t"), S1.row("AUDCAD", "early", "w16_zzz", {"p": 1}, False, "s1b", "s1b", parent="f_zzz", arm_kind="w16")]
    s1d = [S1.row(s, e, a, {"p": 1}, False, "s1d", "s1d") for s in S1.PAIRS for e in S1.ERAS for a in ("noop", "st160", "st200")]
    plans = {"cands": rows, "champs_hist": hrows, "s1b": s1b, "s1d": s1d, "champs_ours": {"legs": {}, "excluded": {"AUDCAD": {"why": "zero"}}}, "champs_ours_alt": None}
    absent = set(["AUDCAD_hs16_aud0001_2010-05-20_2014-12-01.farm.json.gz", "AUDCAD_ls16_aud0001_2010-05-20_2014-12-01.farm.json.gz", "AUDCAD_ls16_aud0001_2015-01-20_2022-05-01.farm.json.gz", "AUDCAD_w16_aud0001_2015-01-20_2022-05-01.farm.json.gz"])
    asked = []

    def loader(path, sym, era, base, money, cache_dir=None):
        asked.append((os.path.basename(path), money))
        if os.path.basename(path) in absent:
            return None
        return {"sym": sym, "era": era, "arm": os.path.basename(path), "n365": 1, "stuck": 0.0, "closed": 0.0, "blocks": {}, "nolabel": [0, 0.0], "n_cyc": 1}

    parent_calls = []

    def parent_loader(path, sym, era, base, money):
        parent_calls.append(path)
        return None if os.path.basename(path).startswith("AUDCAD_f_aud0001_2015") else {"sym": sym, "era": era, "arm": "p", "n365": 5, "stuck": 0.0, "closed": 0.0, "blocks": {}, "nolabel": [0, 0.0], "n_cyc": 1}
    data = load_g(True, log=lambda m: None, plans=plans, base_of=base_of, loader=loader, parent_loader=parent_loader, census=(new_report(), ["drift row"]), ours_loader=lambda p, b, m: [])
    check(len(data["cands"]) == 52 - 3 and data["missing"] == {"hs16": 1, "ls16": 2, "parents": 1, "w16": 1} and data["missing_hist"] == 0 and data["missing_s1d"] == 0, "load_g: the units that exist, and what is missing by kind: %s" % (data["missing"],))
    check(all(u.get("hang") in SIDES and u.get("side") in SIDES for u in data["cands"]) and [u["hang"] for u in data["cands"] if u["name"] == "hs16_aud0000"] == ["buy"] and [u["side"] for u in data["cands"] if u["name"] == "ls16_aud0000"] == ["sell"]
          and all(u["arm_kind"] in ARMS for u in data["cands"]), "load_g: every unit carries its hanging side and the side its arm scaled (from the plan row)")
    check(len(data["parents"]) == 26 - 1 and ("AUDCAD", "early", "f_aud0000") in data["parents"] and ("AUDCAD", "mid", "f_aud0001") not in data["parents"], "load_g: one parent per unit, a missing parent is absent")
    check(len(data["w16"]) == 26 - 1 and data["w16"][("AUDCAD", "early", "f_aud0000")]["name"] == "w16_aud0000" and all(k[2].startswith("f_") for k in data["w16"]) and ("AUDCAD", "early", "f_zzz") not in data["w16"], "load_g: the w16 comparator holds only the w16 arm of the units in the plan (not w16t, not a parent outside it)")
    check(len(data["hist"]) == 26 and all(u["arm_kind"] in ARMS and u["hang"] in SIDES for u in data["hist"]) and len(data["s1d"]) == 7 * 2 * 2 and ("GBPCAD", "early", "noop") in data["s1d"] and ("GBPCAD", "early", "st200") not in data["s1d"], "load_g: the champion arms with their side, the S1d noop and st160 (not st200) keyed by cell")
    check(data["drift"] == ["drift row"] and data["census"]["units"] == 0 and data["ours"] == [] and "AUDCAD zero" in data["ours_note"], "load_g: census, drift and the ours note ride along")
    check(all(m for _p, m in asked), "load_g: money is asked for when it is wanted")
    check(len(parent_calls) == 26 and len(set(parent_calls)) == 26, "load_g: each parent document is loaded once, not once per arm: %d" % len(parent_calls))
    g = globals()
    real_build = g["build_plan"]
    rep_c = new_report()
    try:
        g["build_plan"] = lambda name, cache=None: (rows, [], rep_c)
        same = cand_census(rows)
        short = cand_census(rows[:-1])
    finally:
        g["build_plan"] = real_build
    check(same[0] is rep_c and same[1] == [] and short[0] is rep_c and len(short[1]) == 1 and "the rule produces a row the plan lacks" in short[1][0], "cand_census: the census of the rule and the differences between the plan on disk and the plan the rule produces now: %s" % (short[1],))
    asked.clear()
    load_g(False, log=lambda m: None, plans=plans, base_of=base_of, loader=loader, parent_loader=parent_loader, census=(new_report(), []), ours_loader=lambda p, b, m: [])
    check(asked and not any(m for _p, m in asked), "load_g: --no-money asks for no money cell")
    # attach_meta
    us = [{"sym": "AUDCAD", "era": "early", "name": "hs16_aud0000"}, {"sym": "AUDCAD", "era": "early", "name": "zzz"}]
    attach_meta(us, rows)
    check(us[0]["hang"] == "buy" and us[0]["side"] == "buy" and "hang" not in us[1], "attach_meta: units without a row are left alone")
    # ours cards on disk (stubbed)
    legs = {"kind": "s1g_ours", "rule": "history-alt", "legs": {"USDCAD": {"catalog": "run_catalog/T616_ONESIDE_ALT/USDCAD", "hang": "sell"}, "AUDCAD": {"catalog": "run_catalog/T616_ONESIDE_ALT/AUDCAD", "hang": "buy"}}, "excluded": {}}
    d_ok = {"cycles_raw": [{"direction": 1, "lifetime_hours": 10.0, "open_time": "2023-01-02T00:00:00", "close_time": "2023-01-03T00:00:00", "closed": True, "profit": 5.0}]}
    paths = {("AUDCAD", "champion"): "p1", ("AUDCAD", "hs16"): "p2", ("AUDCAD", "st160"): "p3"}
    seen_cats = []

    def path_of(sym, key, cats):
        seen_cats.append((sym, key, [os.path.basename(c) for c in cats]))
        return paths.get((sym, key))
    out = load_ours({"champs_ours": None, "champs_ours_alt": legs}, base_of, False, doc_of=lambda p: d_ok, path_of=path_of)
    check([o["sym"] for o in out] == ["AUDCAD", "USDCAD"] and out[0]["rule"] == "history-alt" and out[0]["hang"] == "buy" and out[1]["hang"] == "sell", "load_ours: the legs of the plan in the order of the seven pairs, with the rule and the hanging side")
    check(out[0]["units"]["champion"]["n_cyc"] == 1 and out[0]["units"]["champion"]["era"] == "ours" and out[0]["units"]["hs16"] is not None and out[0]["units"]["ls16"] is None and out[0]["units"]["st160"] is not None and out[0]["units"]["old_champion"] is not None
          and out[0]["units"]["st160"]["name"] == "st160" and out[1]["units"]["champion"] is None and near(out[0]["units"]["champion"]["closed"], 5.0) and "income" not in out[0]["units"]["champion"], "load_ours: the T616 cards, the T613_S1D champion as the old control and st160 as the w16 comparator; a missing card is None; without money no income")
    check(("AUDCAD", "champion", ["T616_ONESIDE_ALT"]) in seen_cats and ("AUDCAD", "st160", ["T613_S1D"]) in seen_cats and ("AUDCAD", "champion", ["T613_S1D"]) in seen_cats, "load_ours: the T616 catalog of the leg first, then the T613_S1D catalog for the old control and st160: %s" % seen_cats[:4])
    check(load_ours({}, base_of, False) == [] and load_ours({"champs_ours": {"legs": {}, "excluded": {}}}, base_of, False) == [], "load_ours: no plan, no leg")
    u = ours_unit("AUDCAD", "hs16", d_ok, dict(_GB), money=False)
    check(u["sym"] == "AUDCAD" and u["era"] == "ours" and u["name"] == "hs16" and u["arm_kind"] == "hs16" and u["kind"] == "s1g_ours" and u["n365"] == 0 and u["closed"] == 5.0 and u["n_cyc"] == 1 and "income" not in u, "ours_unit: baskets, closed profit inside the ours window, cycles")
    check(ours_unit("A", "x", {"cycles_raw": [{"direction": 1, "lifetime_hours": 400 * 24.0, "open_time": "2022-07-01T00:00:00", "closed": False, "profit": -3.0}]}, dict(_GB), money=False)["n365"] == 1, "ours_unit: an open cycle of 400 days is a basket")


def _t_cmds(check, near) -> None:
    g = globals()
    names = ("cmd_plan", "cmd_check_plan", "cmd_mini", "cmd_launch", "cmd_progress", "cmd_score", "cmd_splice")
    real = dict((n, g[n]) for n in names)
    calls = []
    try:
        for n in names:
            g[n] = (lambda n_: lambda *a: calls.append((n_,) + a) or 0)(n)
        main(["--plan", "cands", "--write", "x.json"])
        main(["--plan", "champs_ours_alt"])
        main(["--check-plan", "p.json"])
        main(["--mini"])
        main(["--mini", "--dry", "--wait-hours", "1.5"])
        main(["--launch", "p.json", "--stage", "2", "--era", "mid", "--dry", "--min-gb", "80", "--wait-hours", "2"])
        main(["--launch", "q.json"])
        main(["--progress"])
        main(["--score", "--no-money", "--write", "w.txt"])
        main(["--score"])
        main(["--splice", "--no-money", "--write", "s.txt"])
        main(["--splice"])
        import contextlib as cl
        with cl.redirect_stdout(io.StringIO()) as buf:
            rc_help = main([])
    finally:
        g.update(real)
    check(calls == [("cmd_plan", "cands", "x.json"), ("cmd_plan", "champs_ours_alt", None), ("cmd_check_plan", "p.json"), ("cmd_mini", False, 6.0), ("cmd_mini", True, 1.5), ("cmd_launch", "p.json", 2, "mid", True, 80.0, 2.0),
                      ("cmd_launch", "q.json", None, None, False, 70.0, 0.0), ("cmd_progress",), ("cmd_score", True, "w.txt"), ("cmd_score", False, None), ("cmd_splice", True, "s.txt"), ("cmd_splice", False, None)], "main: every command gets its arguments (the mini-run waits six hours by default, the launch does not wait): %s" % calls)
    check(rc_help == 0 and "--launch" in buf.getvalue(), "main: no command prints the help")
    # cmd_plan with a stubbed builder
    real_build, real_pp, real_cc = g["build_plan"], g["PLAN_PATH"], S1.cached_cards
    rows, _n, rep, _b, _f = _plans_c()
    try:
        g["build_plan"] = lambda name, cache=None: (rows, ["note A"], rep) if name == "cands" else (({"kind": "s1g_ours", "rule": "history-alt", "legs": {"USDCAD": {"hang": "buy"}}, "excluded": {}}, ["note L"], new_report()) if name == "champs_ours_alt"
                                                                                                 else ({"kind": "s1g_ours", "rule": "ours-card", "legs": {}, "excluded": {"AUDCAD": {"why": "zero"}}}, ["note O"], new_report()))
        S1.cached_cards = contextlib.nullcontext
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "default_%s.json")
            outl = []
            pth = os.path.join(td, "plan_c.json")
            rc = cmd_plan("cands", pth, log=outl.append)
            check(rc == 0 and S1.load_plan(pth) == json.loads(json.dumps(rows)) and "[T-616] note: note A" in outl and any(m.startswith("[T-616] plan cands: 28 considered") for m in outl) and any(m.startswith("[T-616] hanging side of the 26 units") for m in outl)
                  and outl[-1].startswith("[T-616] plan cands: ") and "= 52 jobs" in outl[-1] and S1.file_sha(pth) in outl[-1] and not any("NO leg" in m for m in outl), "cmd_plan: writes the rows, prints the notes, the census and the summary with the sha256: %s" % outl[-1][:100])
            outl2 = []
            cmd_plan("champs_ours", None, log=outl2.append)
            check(os.path.exists(os.path.join(td, "default_champs_ours.json")) and any("the plan holds NO leg" in m for m in outl2) and "0 legs x 2 arms = 0 farm cards" in outl2[-2], "cmd_plan: without --write the plan goes to the default path of its name; a plan with no leg says so: %s" % outl2[-2:])
            outl4 = []
            cmd_plan("champs_ours_alt", None, log=outl4.append)
            check(not any("NO leg" in m for m in outl4) and "1 legs x 2 arms = 2 farm cards (+ 1 champion controls); 0 legs excluded" in outl4[-1], "cmd_plan: a plan with a leg does not claim to hold none: %s" % outl4[-1])
            # cmd_progress
            real_pj, real_aw = T14.plan_jobs, T14.already_written
            try:
                T14.plan_jobs = lambda plan: [{"key": "k%d" % i} for i in range(len(plan))]
                T14.already_written = lambda j: j["key"] in ("k0", "k1")
                write_plan(rows, PLAN_PATH % "cands")
                os.makedirs(os.path.join(td, "o", "AUDCAD"))
                with io.open(os.path.join(td, "o", "AUDCAD", "champion.json"), "w", encoding="utf-8") as f:
                    f.write("{}")
                write_plan({"kind": "s1g_ours", "rule": "history-alt", "legs": {"AUDCAD": {"catalog": os.path.join(td, "o", "AUDCAD"), "hang": "buy", "arms": {}}}, "excluded": {}}, PLAN_PATH % "champs_ours_alt")
                outp = []
                cmd_progress(log=outp.append)
            finally:
                T14.plan_jobs, T14.already_written = real_pj, real_aw
            check("[T-616] cands: 2 of 52 farm documents written" in outp[0] and "cands_sample: no plan file" in outp[1] and "champs_hist: no plan file" in outp[2] and "champs_ours: 0 of 0 ours cards written" in outp[3] and "champs_ours_alt: 1 of 3 ours cards written (champion controls included)" in outp[4], "cmd_progress: documents written per plan, cards per ours plan: %s" % outp)
    finally:
        g["build_plan"], g["PLAN_PATH"], S1.cached_cards = real_build, real_pp, real_cc
    # cmd_score with a stubbed loader
    real_load, real_pp = g["load_g"], g["PLAN_PATH"]
    try:
        w = _world4(1000, 896, 900, 700)
        data = dict(w, hist=[], s1d={}, ours=[], census=new_report(), missing_hist=0, missing_s1d=0, drift=[], ours_note="ours note")
        seen = []
        g["load_g"] = lambda money, log=say: seen.append(money) or data
        S1.cached_cards = contextlib.nullcontext
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "no_%s.json")
            out = os.path.join(td, "score.txt")
            import contextlib as cl
            with cl.redirect_stdout(io.StringIO()) as buf2:
                rc_a = cmd_score(False, out)
                rc_b = cmd_score(True, out)
            with io.open(out, encoding="utf-8") as f:
                txt = f.read()
    finally:
        g["load_g"], g["PLAN_PATH"], S1.cached_cards = real_load, real_pp, real_cc
    check(rc_a == 0 and rc_b == 0 and seen == [True, False], "cmd_score: money is computed unless --no-money: %s" % seen)
    check(txt.split("\n")[1].startswith(PROV + ": written ") and "--score --no-money" in txt.split("\n")[1] and "(sha256 -/-/-/-/-)" in txt.split("\n")[1] and "script md5 %s" % script_md5() in txt.split("\n")[1] and buf2.getvalue().startswith("T-616 S1g"),
          "cmd_score: the report is written to the path given, with the provenance line and the sha of the plan files (none here), and printed")
    # cmd_check_plan routes a history plan to the model's driver with this module's lint
    real_impl = S1._cmd_check_plan_impl
    got = []
    try:
        S1._cmd_check_plan_impl = lambda path, log, checker=None: got.append((path, checker)) or 0
        S1.cached_cards = contextlib.nullcontext
        with tempfile.TemporaryDirectory() as td:
            pth = os.path.join(td, "p.json")
            write_plan(rows[:2], pth)
            msgs = []
            rc = cmd_check_plan(pth, log=msgs.append)
    finally:
        S1._cmd_check_plan_impl, S1.cached_cards = real_impl, real_cc
    check(rc == 0 and got == [(pth, g_lint)] and msgs[0].startswith("[T-616] plan ") and "= 2 jobs" in msgs[0], "cmd_check_plan: a history plan goes to the model's driver with g_lint as its checker: %s" % msgs)


def _t_misc(check, near) -> None:
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(BORDER == "".join(chr(c) for c in (0x413, 0x420, 0x410, 0x41D, 0x418, 0x426, 0x410)) + " " + "".join(chr(c) for c in (0x41A, 0x41E, 0x420, 0x41F, 0x423, 0x421, 0x410)) and OWNER == "T-616", "the typed-caveat words and the owner")
    check(SIDES == ("buy", "sell") and ARMS == ("hs16", "ls16") and K_ONE == 1.6 and SUB_C == "s1g" and SUB_H == "s1gc" and KIND_C == "s1g" and KIND_H == "s1gc" and KIND_O == "s1g_ours" and PLAN_NAMES == ("cands", "cands_sample", "champs_hist", "champs_ours", "champs_ours_alt")
          and STUDY == "t616_oneside" and CACHE_SCHEMA == 1, "the design names are those of the brief")
    check(W16_REDUCTION == 0.173 and P24_DROP == 0.104 and P24_SHARE == 0.60 and P25_BELOW == 0.087 and P25_SHARE == 0.5 and P26_SHARE == 0.70, "the thresholds of the scorer are the numbers of predict_1024side")
    check(near(P24_SHARE * W16_REDUCTION, 0.1038) and abs(P24_SHARE * W16_REDUCTION - P24_DROP) < 0.001 and near(P25_SHARE * W16_REDUCTION, 0.0865) and abs(P25_SHARE * W16_REDUCTION - P25_BELOW) < 0.001, "the written bars are the products of w16's 17.3 percent rounded the way the text rounds them: 0.6 x 0.173 = 0.1038 -> 0.104, 0.5 x 0.173 = 0.0865 -> 0.087")
    norm = lambda p: p.replace("\\", "/")                                                                            # noqa: E731
    check(norm(MINI_REPORT).endswith("docs/reports/T616_oneside_mini.txt") and norm(SCORE_REPORT).endswith("docs/reports/T616_oneside_score.txt") and norm(PLAN_PATH).endswith("logs/t616/plan_%s.json") and norm(HANG_CACHE).endswith("logs/t616/hang_cache.json")
          and norm(OURS_CATALOG).endswith("run_catalog/T616_ONESIDE") and norm(OURS_CATALOG_ALT).endswith("run_catalog/T616_ONESIDE_ALT") and norm(STATE_PATH).endswith("logs/t616/mini_state.json"), "the report, plan, cache and catalog paths")
    check([norm(c).rsplit("/", 1)[1] for c in OLD_OURS_CATALOGS] == ["T613_S1D", "T514_POOL"], "the old ours catalogs: T613_S1D first (the S1d controls and st160), then the T514 pool champion")
    check(len(script_md5()) == 12 and rel(os.path.join(ROOT, "logs", "x.json")).replace("\\", "/") == "logs/x.json" and canon({"b": 1, "a": 2}) == canon({"a": 2, "b": 1}), "script md5, rel, canon")
    check(lt(0.087, 0.087) is False and lt(0.08699999999999997, 0.087) is False and lt(0.0869, 0.087) is True and gt(0.0, 0.0) is False and gt(1e-12, 0.0) is False and gt(0.001, 0.0) is True, "lt / gt: a threshold met to nine digits is not crossed")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t616_oneside self-test: a process start (ssh / engine) was attempted")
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
    n_before = 0
    for fn in (_t_rule, _t_cache, _t_arms, _t_plans, _t_lint, _t_ours, _t_launch, _t_mini, _t_stats, _t_score, _t_load, _t_splice, _t_cmds, _t_misc):
        try:
            fn(check, near)
        except (Exception, SystemExit) as e:                                     # noqa: BLE001 - a crashing section (or a refusal raised inside it) is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
        n_before += 1
    if bad:
        for m in bad:
            print("  - " + m)
        print("t616_oneside self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t616_oneside: OK (%.1f s: the hanging-side rule (stuck days per direction, larger side, zero and tie excluded, an unknown direction refused) and its cache, the one-side arm formulas (union = w16), the four plans "
          "(218 candidate jobs on the real corpus, the 28-job verification sample, champions on history, ours with and without the written rule), the pairing lint and the plan-against-rule check, the splice (recombination of two documents, its check against farm documents, its cache and report), the ours dispatch and launch, the memory-gated mini-run "
          "picker, judges and report, the segment decomposition, every prediction at its boundary with the leave-one-pair-out and the two readings, the decision rules, the loaders and the report)" % (time.time() - t0))
    return 0


def _sdoc(name, buy_float, sell_float, buy_cyc, sell_cyc, patch=None):
    """A synthetic run document with per-side curves on a 3-hour grid and the cycles of each direction."""
    cyc = [{"direction": 1, "lifetime_hours": h, "profit": p, "closed": True, "open_time": "2010-06-01T00:00:00", "close_time": "2010-06-02T00:00:00"} for h, p in buy_cyc]
    cyc += [{"direction": -1, "lifetime_hours": h, "profit": p, "closed": True, "open_time": "2010-06-01T00:00:00", "close_time": "2010-06-02T00:00:00"} for h, p in sell_cyc]
    return {"symbol": "AUDCAD", "window": ["2010-05-20", "2010-06-30"], "arm": name, "config_patch": dict(patch or {}), "leg": {"hours": [[1, 9.0, 0.0]]},
            "sides": {"long": {"hour_epoch": [1, 2, 3], "floating_close": list(buy_float), "margin_close": [0.0, 0.0, 0.0]}, "short": {"hour_epoch": [1, 2, 3], "floating_close": list(sell_float), "margin_close": [0.0, 0.0, 0.0]}},
            "cycles_raw": cyc}


def _t_splice(check, near) -> None:
    twin = _sdoc("f_x", [1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [(10.0, 1.0)], [(20.0, 2.0), (30.0, 3.0)], {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30})
    arm = _sdoc("w16_x", [10.0, 20.0, 30.0], [40.0, 50.0, 60.0], [(11.0, 1.5)], [(21.0, 2.5), (31.0, 3.5)], {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48})
    hs, ls = splice_pair(twin, arm, "buy")
    check(hs["sides"]["long"] == arm["sides"]["long"] and hs["sides"]["short"] == twin["sides"]["short"] and ls["sides"]["long"] == twin["sides"]["long"] and ls["sides"]["short"] == arm["sides"]["short"],
          "splice_pair: hs16 takes the HANGING side from the w16 document and the other side from the parent, ls16 the opposite")
    check([c["lifetime_hours"] for c in cycles_of_side(hs, "buy")] == [11.0] and [c["lifetime_hours"] for c in cycles_of_side(hs, "sell")] == [20.0, 30.0] and [c["lifetime_hours"] for c in cycles_of_side(ls, "buy")] == [10.0]
          and [c["lifetime_hours"] for c in cycles_of_side(ls, "sell")] == [21.0, 31.0], "splice_pair: the cycles of each direction follow their side")
    check(hs["config_patch"] == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 30} and ls["config_patch"] == {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 48} and "leg" not in hs and "leg" not in ls,
          "splice_pair: the patch is the parent's plus the w16 keys of the side taken, the summed leg is dropped (rebuilt from the sides)")
    hs2, ls2 = splice_pair(twin, arm, "sell")
    check(hs2["sides"]["short"] == arm["sides"]["short"] and hs2["sides"]["long"] == twin["sides"]["long"] and ls2["sides"]["long"] == arm["sides"]["long"], "splice_pair: a sell-hanging unit takes the sell side for hs16")
    eq = sides_equal(hs, hs)
    check(eq == {"cycles": {"buy": True, "sell": True}, "curves": {"buy": True, "sell": True}} and eq_all(eq), "sides_equal: a document equals itself on both sides")
    other = json.loads(json.dumps(hs))
    other["cycles_raw"][1]["profit"] = 99.0
    other["sides"]["short"]["floating_close"][0] = -1.0
    e2 = sides_equal(hs, other)
    check(e2["cycles"] == {"buy": True, "sell": False} and e2["curves"] == {"buy": True, "sell": False} and not eq_all(e2), "sides_equal: a different cycle or curve of one side is told apart by side")
    other2 = json.loads(json.dumps(hs))
    other2["cycles_raw"][0]["profit"] = 99.0
    other2["sides"]["long"]["floating_close"][2] = -1.0
    e3 = sides_equal(hs, other2)
    check(e3["cycles"] == {"buy": False, "sell": True} and e3["curves"] == {"buy": False, "sell": True}, "sides_equal: the buy side likewise")
    check(not eq_all(None) and not eq_all({}) and eq_all(eq), "eq_all: nothing is not equal")
    check(not eq_all({"cycles": {"buy": True, "sell": True}, "curves": {"buy": False, "sell": True}}) and not eq_all({"cycles": {"buy": True, "sell": False}, "curves": {"buy": True, "sell": True}})
          and not eq_all({"cycles": {"buy": True, "sell": True}, "curves": {"buy": True, "sell": False}}), "eq_all: one different curve or cycle on one side is enough to be DIFFERENT")
    ln = splice_check_line("x", e2)
    check(ln == "    SPLICE CHECK (information, not a criterion) x: cycles equal buy yes sell NO; hourly curves equal buy yes sell NO -> DIFFERENT" and splice_check_line("y", eq).endswith("-> EQUAL") and "cycles equal buy NO sell yes; hourly curves equal buy NO sell yes" in splice_check_line("z", e3),
          "splice_check_line: the four equalities and the verdict: %s" % ln)
    # the sources of a row
    rows, _n, _r, base_of, fresh_of = _plans_c()
    hr, _hn, _hrep = plan_champs_hist(base_of, lambda s: ("CAT", "abcd1234ffff"), _hang_h)
    tp, ap = splice_sources(rows[0])
    norm = lambda p: p.replace("\\", "/")                                                                            # noqa: E731
    check(norm(tp).endswith("logs/t485_hist/pool/AUDCAD_f_aud0000_2010-05-20_2014-12-01.json.gz") and norm(ap).endswith("logs/t614_farm_pool/s1b/AUDCAD_w16_aud0000_2010-05-20_2014-12-01.farm.json.gz"), "splice_sources: a candidate from its pool parent and its S1b w16 farm document")
    tp2, ap2 = splice_sources(hr[0])
    check("t614_farm_pool/s1d/AUDCAD_noop_2010-05-20_2014-12-01" in norm(tp2) or "t485_hist/t514/AUDCAD_noop_2010-05-20_2014-12-01" in norm(tp2), "splice_sources: a champion cell from its noop")
    check(norm(ap2).endswith("logs/t614_farm_pool/s1d/AUDCAD_st160_2010-05-20_2014-12-01.farm.json.gz"), "splice_sources: a champion cell's comparator is the S1d st160")
    # the Splicer
    docs_by_path = {}
    unit_calls, money_calls, reads = [], [], []

    def reader(p):
        reads.append(p)
        if p not in docs_by_path:
            raise OSError("missing " + p)
        return docs_by_path[p]
    unit_fn = lambda d, sym, era, base: unit_calls.append(d["arm"]) or {"sym": sym, "era": era, "n365": len(d["cycles_raw"]), "stuck": 0.0, "closed": 7.0, "blocks": {}, "nolabel": [0, 0.0], "n_cyc": len(d["cycles_raw"]), "arm": d["arm"]}     # noqa: E731
    money_fn = lambda d, era: money_calls.append((d["arm"], era)) or {"income": 10.0, "floor": 5.0, "yearly": 1.0, "trades": 3}                                                                                                   # noqa: E731
    unit_rows = [r for r in rows if r["sym"] == "AUDCAD" and r["era"] == "early" and r["parent"] == "f_aud0000"]
    check(len(unit_rows) == 2 and unit_rows[0]["hang"] == "buy", "the fixture unit holds both arms of a buy-hanging parent")
    t_path, a_path = splice_sources(unit_rows[0])
    docs_by_path[t_path], docs_by_path[a_path] = twin, arm
    cache = {}
    sp = Splicer(unit_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=cache, stamp_fn=lambda r: [[1, 2], [3, 4]])
    u_hs = sp.load(S1.farm_path(unit_rows[0]))
    u_ls = sp.load(S1.farm_path(unit_rows[1]))
    check(u_hs["n365"] == 3 and u_ls["n365"] == 3 and u_hs["income"] == 10.0 and u_hs["endmark"] == 3.0 and u_hs["floor"] == 5.0 and u_hs["trades"] == 3 and u_hs["closed"] == 7.0 and sorted(unit_calls) == ["w16_x[buy]", "w16_x[sell]"] and len(reads) == 2,
          "Splicer: both documents of a unit are built from ONE reading of the pair and scored (unit and money): %s %s" % (unit_calls, reads))
    check(sorted(money_calls) == [("w16_x[buy]", "early"), ("w16_x[sell]", "early")] and len(cache) == 2 and sp.checks == [] and sp.failed == [], "Splicer: the money cell is computed for the unit's era, the units are cached, no farm document means no check")
    check(u_hs["arm"] == "w16_x[buy]" and u_ls["arm"] == "w16_x[sell]", "Splicer: each arm's unit is scored on its own document (hs16 the arm on the hanging side, ls16 on the other): %s %s" % (u_hs["arm"], u_ls["arm"]))
    # the cache: two eras of one parent, a partial entry, the hanging side and the side in the key
    sell_rows = [r for r in rows if r["sym"] == "AUDCAD" and r["parent"] == "f_aud0001"]
    check(len(sell_rows) == 4 and sell_rows[0]["hang"] == "sell", "the fixture holds a sell-hanging parent in both eras")
    for r in sell_rows:
        tpp, app = splice_sources(r)
        docs_by_path[tpp], docs_by_path[app] = twin, arm
    cache_e = {}
    money_calls.clear()
    sp_e = Splicer(sell_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=cache_e, stamp_fn=lambda r: [[1, 2], [3, 4]])
    for r in sell_rows:
        sp_e.load(S1.farm_path(r))
    check(len(cache_e) == 4 and sorted(set(e for _a, e in money_calls)) == ["early", "mid"], "Splicer: the era is part of the cache key and the money cell is computed for the era of the unit: %d %s" % (len(cache_e), sorted(set(e for _a, e in money_calls))))
    part = dict((k, v) for k, v in cache_e.items() if "hs16" in k)
    reads.clear()
    sp_p = Splicer(sell_rows[:2], base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=part, stamp_fn=lambda r: [[1, 2], [3, 4]])
    u_p = sp_p.load(S1.farm_path(sell_rows[1]))
    check(u_p is not None and u_p["arm"] == "w16_x[buy]" and len(reads) == 2, "Splicer: a unit with only one of its two arms cached is built again, both arms come out: %s %s" % (u_p, reads))
    flipped = [dict(r, hang="buy", side=other_side(r["side"])) for r in sell_rows[:2]]
    reads.clear()
    sp_h = Splicer(flipped, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=dict(cache_e), stamp_fn=lambda r: [[1, 2], [3, 4]])
    sp_h.load(S1.farm_path(flipped[0]))
    check(len(reads) == 2, "Splicer: a cached unit whose hanging side (and sides) changed is built again")
    side_only = [dict(sell_rows[0]), dict(sell_rows[1], side=other_side(sell_rows[1]["side"]))]
    reads.clear()
    sp_s = Splicer(side_only, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=dict(cache_e), stamp_fn=lambda r: [[1, 2], [3, 4]])
    sp_s.load(S1.farm_path(side_only[0]))
    check(len(reads) == 2, "Splicer: a cached unit whose side alone changed is built again")
    hang_only = [dict(r, hang="buy") for r in sell_rows[:2]]
    reads.clear()
    sp_g = Splicer(hang_only, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=dict(cache_e), stamp_fn=lambda r: [[1, 2], [3, 4]])
    sp_g.load(S1.farm_path(hang_only[0]))
    check(len(reads) == 2, "Splicer: a cached unit whose hanging side alone changed is built again")
    reads.clear()
    sp2 = Splicer(unit_rows, base_of, True, reader=reader, unit_fn=lambda *a: 1 / 0, money_fn=lambda *a: 1 / 0, farm_doc_of=lambda r: None, cache=cache, stamp_fn=lambda r: [[1, 2], [3, 4]])
    check(sp2.load(S1.farm_path(unit_rows[0]))["n365"] == 3 and sp2.load(S1.farm_path(unit_rows[1]))["endmark"] == 3.0 and reads == [], "Splicer: a unit in the cache (same sources, same extractor, same rule) is neither read nor computed again")
    sp3 = Splicer(unit_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=cache, stamp_fn=lambda r: [[1, 2], [3, 5]])
    reads.clear()
    sp3.load(S1.farm_path(unit_rows[0]))
    check(len(reads) == 2, "Splicer: a source document of another stamp is read again")
    cache_nm = {}
    sp4 = Splicer(unit_rows, base_of, False, reader=reader, unit_fn=unit_fn, money_fn=lambda *a: 1 / 0, farm_doc_of=lambda r: None, cache=cache_nm, stamp_fn=lambda r: [[1, 2], [3, 4]])
    u_nm = sp4.load(S1.farm_path(unit_rows[0]))
    check("income" not in u_nm and u_nm["endmark"] is None, "Splicer: without money there is no money cell and no end mark: %s" % sorted(u_nm))
    check(not any(k.endswith("|True") for k in cache_nm) and all(k.endswith("|False") for k in cache_nm), "Splicer: the money flag is part of the cache key")
    # the check against farm documents
    real_hs = json.loads(json.dumps(splice_pair(twin, arm, "buy")[0]))
    real_ls = json.loads(json.dumps(splice_pair(twin, arm, "buy")[1]))
    real_ls["cycles_raw"][0]["profit"] = 55.0
    farm = {unit_rows[0]["arm"]: real_hs, unit_rows[1]["arm"]: real_ls}
    sp5 = Splicer(unit_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: farm.get(r["arm"]), cache={}, stamp_fn=lambda r: [[1, 2], [3, 4]])
    sp5.load(S1.farm_path(unit_rows[0]))
    check([(r["arm_kind"], eq_all(eq)) for r, eq in sp5.checks] == [("hs16", True), ("ls16", False)], "Splicer: every spliced document that has a farm document is compared with it: %s" % [(r["arm_kind"], eq_all(eq)) for r, eq in sp5.checks])
    cache_f = {}
    Splicer(unit_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache=cache_f, stamp_fn=lambda r: [[1, 2], [3, 4]]).load(S1.farm_path(unit_rows[0]))
    sp6 = Splicer(unit_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: farm.get(r["arm"]), cache=dict(cache_f), stamp_fn=lambda r: [[1, 2], [3, 4]])
    reads.clear()
    sp6.load(S1.farm_path(unit_rows[0]))
    check(len(reads) == 2 and len(sp6.checks) == 2, "Splicer: a farm document to compare with forces the reading even for a cached unit")
    real_ls_ok = json.loads(json.dumps(splice_pair(twin, arm, "buy")[1]))
    farm_ok = {unit_rows[0]["arm"]: real_hs, unit_rows[1]["arm"]: real_ls_ok}
    sp_ok = Splicer(unit_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: farm_ok.get(r["arm"]), cache={}, stamp_fn=lambda r: [[1, 2], [3, 4]])
    sp_ok.load(S1.farm_path(unit_rows[0]))
    check([(r["arm_kind"], eq_all(eq)) for r, eq in sp_ok.checks] == [("hs16", True), ("ls16", True)], "Splicer: each document is compared with the farm document of ITS OWN arm: %s" % [(r["arm_kind"], eq_all(eq)) for r, eq in sp_ok.checks])
    sp7 = Splicer(unit_rows, base_of, True, reader=lambda p: (_ for _ in ()).throw(OSError("gone")), unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache={}, stamp_fn=lambda r: [[1, 2], [3, 4]])
    check(sp7.load(S1.farm_path(unit_rows[0])) is None and len(sp7.failed) == 1 and sp7.failed[0]["arm_kind"] in ARMS and sp7.load(S1.farm_path(unit_rows[1])) is None and len(sp7.failed) == 1, "Splicer: a missing source document is a failed unit (once), not a crash")
    sp8 = Splicer(unit_rows, base_of, True, reader=reader, unit_fn=unit_fn, money_fn=money_fn, farm_doc_of=lambda r: None, cache={}, stamp_fn=lambda r: (_ for _ in ()).throw(OSError("no stat")))
    check(sp8.load(S1.farm_path(unit_rows[0])) is None and len(sp8.failed) == 1, "Splicer: sources that cannot be stamped are a failed unit")
    check(Splicer.ukey(unit_rows[0]) == ("s1g", "AUDCAD", "early", "f_aud0000") and Splicer.ukey(hr[0]) == ("s1gc", "AUDCAD", "early", "champion"), "Splicer.ukey: a candidate unit by its parent, a champion cell by 'champion'")
    with tempfile.TemporaryDirectory() as td:
        pa, pb = os.path.join(td, "a.json"), os.path.join(td, "b.json")
        for p in (pa, pb):
            with io.open(p, "w", encoding="utf-8") as f:
                f.write("12")
        real_sources = globals()["splice_sources"]
        globals()["splice_sources"] = lambda r: (pa, pb)
        try:
            st = Splicer(unit_rows, base_of, True).stamp(unit_rows[0])
        finally:
            globals()["splice_sources"] = real_sources
        check(len(st) == 2 and st[0][0] == 2 and st[1][0] == 2 and st[0][1] > 0, "Splicer.stamp: size and mtime of the two source documents")
        cp = os.path.join(td, "sub", "c.json")
        save_splice_cache({"k": {"a": 1}}, cp)
        check(load_splice_cache(cp) == {"k": {"a": 1}}, "the splice cache is the hang cache's reader and writer")
    # check lines
    L0 = splice_check_lines([])
    check(len(L0) == 1 and "no farm document exists yet" in L0[0], "splice_check_lines: nothing to compare yet is said")
    ok_r = dict(unit_rows[0])
    bad_r = dict(unit_rows[1])
    L1 = splice_check_lines([(ok_r, eq), (bad_r, e2)])
    check(L1[0].startswith("SPLICE CHECK against the farm documents of the S1g plans: 2 spliced documents have a farm document: cycles equal on both sides in 1, hourly curves equal on both sides in 1, EQUAL in all in 1, DIFFERENT in 1")
          and L1[1].startswith("    DIFFERENT: AUDCAD early ls16_aud0000: cycles") and L1[-1] == "    equal: AUDCAD early hs16_aud0000", "splice_check_lines: the counts, the different ones named, the equal ones listed: %s" % L1)
    cyc_only = {"cycles": {"buy": True, "sell": True}, "curves": {"buy": False, "sell": True}}
    Lc = splice_check_lines([(ok_r, cyc_only)])
    check("cycles equal on both sides in 1, hourly curves equal on both sides in 0, EQUAL in all in 0, DIFFERENT in 1" in Lc[0], "splice_check_lines: the cycles and the curves are counted apart: %s" % Lc[0])
    check(not splice_check_lines([(dict(unit_rows[0], arm="c%d" % i), eq) for i in range(12)])[-1].endswith(" ...") and splice_check_lines([(dict(unit_rows[0], arm="c%d" % i), eq) for i in range(13)])[-1].endswith(" ..."), "splice_check_lines: twelve equal documents are listed whole, thirteen get the marker")
    many = [(dict(unit_rows[0], arm="a%d" % i), eq) for i in range(14)]
    check(splice_check_lines(many)[-1].endswith(" ...") and splice_check_lines(many)[-1].count(",") == 11, "splice_check_lines: at most twelve equal documents are listed")
    check(len([x for x in splice_check_lines([(dict(unit_rows[0], arm="b%d" % i), e2) for i in range(8)]) if x.startswith("    DIFFERENT")]) == 5, "splice_check_lines: at most five different documents are named")
    # load_splice end to end on the fixture world (stubbed documents)
    real_lu, lu_calls = S1.load_unit, []
    S1.load_unit = lambda path, sym, era, base, money=True, *a, **k: lu_calls.append(os.path.basename(path)) or None
    s1b_rows = [S1.row("AUDCAD", "early", "w16_aud0000", {"p": 1}, False, "s1b", "s1b", parent="f_aud0000", arm_kind="w16")]
    s1d_rows = [S1.row("AUDCAD", "early", "noop", {"max_spread": 40}, False, "s1d", "s1d"), S1.row("AUDCAD", "early", "st160", {"grid_step_base_pips_buy": 32}, False, "s1d", "s1d")]
    plans = {"cands": rows, "champs_hist": hr, "s1b": s1b_rows, "s1d": s1d_rows, "champs_ours": None, "champs_ours_alt": None}
    for r in rows + hr:
        tpp, app = splice_sources(r)
        docs_by_path[tpp], docs_by_path[app] = twin, arm
    data = load_splice(True, log=lambda m: None, plans=plans, base_of=base_of, census=(new_report(), []),
                       splicer_kw={"reader": reader, "unit_fn": unit_fn, "money_fn": money_fn, "farm_doc_of": lambda r: None, "cache": {}, "stamp_fn": lambda r: [[1, 2], [3, 4]]})
    check(data["missing"]["w16"] == 1 and data["missing_s1d"] == 2 and len(data["w16"]) == 0 and "AUDCAD_w16_aud0000_2010-05-20_2014-12-01.farm.json.gz" in lu_calls and "AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz" in lu_calls and "AUDCAD_st160_2010-05-20_2014-12-01.farm.json.gz" in lu_calls,
          "load_splice: the comparator documents (S1b w16, S1d noop / st160) are read as real documents through the loader of the model, never spliced: %s %s" % (data["missing"], lu_calls[:4]))
    check(len(data["cands"]) == 52 and len(data["hist"]) == 26 and data["splice_checks"] == [] and data["splice_failed"] == [] and data["missing"]["hs16"] == 0 and all(u["name"].split("_")[0] in ARMS for u in data["cands"]),
          "load_splice: every row of both plans becomes a spliced unit, the data has the shape the scorer reads: %d %d" % (len(data["cands"]), len(data["hist"])))
    check(all(u["hang"] in SIDES and u["side"] in SIDES and u["parent"].startswith("f_") for u in data["cands"]) and data["ours"] == [], "load_splice: units carry their side and hanging side; there is no ours splice")
    farm_one = {rows[0]["arm"] + "|early": json.loads(json.dumps(splice_pair(twin, arm, "buy")[0]))}
    data_c = load_splice(True, log=lambda m: None, plans=plans, base_of=base_of, census=(new_report(), []),
                         splicer_kw={"reader": reader, "unit_fn": unit_fn, "money_fn": money_fn, "farm_doc_of": lambda r: farm_one.get(r["arm"] + "|" + r["era"]) if r["sym"] == "AUDCAD" and r.get("parent") == "f_aud0000" else None, "cache": {}, "stamp_fn": lambda r: [[1, 2], [3, 4]]})
    check(len(data_c["splice_checks"]) == 1 and data_c["splice_checks"][0][0]["arm"] == "hs16_aud0000" and eq_all(data_c["splice_checks"][0][1]), "load_splice: the checks against the farm documents ride along in the data: %s" % len(data_c["splice_checks"]))
    saved_c, real_lc, real_sc = [], globals()["load_splice_cache"], globals()["save_splice_cache"]
    try:
        globals()["load_splice_cache"] = lambda path=None: saved_c.append("load") or {}
        globals()["save_splice_cache"] = lambda cache, path=None: saved_c.append("save:%d" % len(cache))
        load_splice(True, log=lambda m: None, plans=plans, base_of=base_of, census=(new_report(), []), splicer_kw={"reader": reader, "unit_fn": unit_fn, "money_fn": money_fn, "farm_doc_of": lambda r: None, "stamp_fn": lambda r: [[1, 2], [3, 4]]})
        load_splice(True, log=lambda m: None, plans=plans, base_of=base_of, census=(new_report(), []), splicer_kw={"reader": reader, "unit_fn": unit_fn, "money_fn": money_fn, "farm_doc_of": lambda r: None, "cache": {}, "stamp_fn": lambda r: [[1, 2], [3, 4]]})
    finally:
        globals()["load_splice_cache"], globals()["save_splice_cache"] = real_lc, real_sc
    check(saved_c == ["load", "save:78"], "load_splice: its own cache is read and saved (78 spliced units of the fixture), a cache handed in is the caller's: %s" % saved_c)
    S1.load_unit = real_lu
    docs_by_path.pop(splice_sources(rows[0])[1])
    data2 = load_splice(True, log=lambda m: None, plans=plans, base_of=base_of, census=(new_report(), []),
                        splicer_kw={"reader": reader, "unit_fn": unit_fn, "money_fn": money_fn, "farm_doc_of": lambda r: None, "cache": {}, "stamp_fn": lambda r: [[1, 2], [3, 4]]})
    check(len(data2["splice_failed"]) >= 1 and data2["missing"]["hs16"] >= 1 and data2["missing"]["ls16"] >= 1, "load_splice: a unit whose source is missing is counted as missing for both arms: %s" % data2["missing"])
    # the report in splice mode
    items = score_all(_world4(1000, 896, 900, 840))
    w = _world4(1000, 896, 900, 840)
    d_sp = dict(w, hist=[], s1d={}, ours=[], census=new_report(), missing_hist=0, missing_s1d=0, drift=[], ours_note="note", splice_checks=[(ok_r, eq), (bad_r, e2)], splice_failed=[dict(unit_rows[0])])
    info = {"when": "24.10.2026 12:00", "flags": "", "md5": "abc", "plan_sha": "a/b/c/d", "mode": "splice"}
    txt = render_score(items, d_sp, info)
    ls = txt.split("\n")
    check(ls[0].startswith("T-616 S1g SPLICE (zero engine time)") and "NOT a farm measurement" in ls[0] and ls[1].startswith(PROV + ": written 24.10.2026 12:00 (by date) by `python -X utf8 scripts/t616_oneside.py --splice`")
          and "recombined per side by scripts/t599_side_split.recombine" in ls[1] and "(sha256 a/b/c/d)" in ls[1], "splice report: title and provenance say it is a recombination, not a measurement: %s" % ls[1][:160])
    check("DOCUMENTS: hs16 4 spliced, 0 missing; ls16 4 spliced, 0 missing;" in txt and "SPLICE CHECK against the farm documents of the S1g plans: 2 spliced documents" in txt and "(24) HIT:" in txt, "splice report: documents counted as spliced, the splice check, the items")
    check("DEBT (owner T-616): the splice is exact only while the two sides of a run do not couple" in txt and "(1 EQUAL)" in txt and "the ours path runs the interleaved driver" in txt and "1 units could not be spliced because a source document is missing (first: AUDCAD early f_aud0000)" in txt,
          "splice report: the typed caveats (the independence of the sides is a DEBT with its owner, the interleaved ours path a limit)")
    check("PAIRED: hs16 against its f_ parent on the same window (S1g; the parent is a LOCAL document, the arm a SPLICED one)" in txt, "splice report: the arm of a table is said to be spliced")
    plain = render_score(items, dict(d_sp, splice_checks=None), dict(info, mode="score"))
    check("PAIRED: hs16 against its f_ parent on the same window (S1g; the parent is a LOCAL document, the arm a farm one: parity proved in T-614" in plain, "score report: the arm of a table is a farm one")
    check(not any("SPLICE" in x for x in plain.split("\n")) and "a farm measurement" not in plain, "score report: no splice lines in the ordinary report")
    # the command
    g = globals()
    real_load, real_cc = g["load_splice"], S1.cached_cards
    seen = []
    try:
        g["load_splice"] = lambda money, log=say: seen.append(money) or d_sp
        S1.cached_cards = contextlib.nullcontext
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "splice.txt")
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                rc_a = cmd_splice(False, out)
                rc_b = cmd_splice(True, out)
            with io.open(out, encoding="utf-8") as f:
                txt2 = f.read()
    finally:
        g["load_splice"], S1.cached_cards = real_load, real_cc
    check(rc_a == 0 and rc_b == 0 and seen == [True, False] and txt2.split("\n")[0].startswith("T-616 S1g SPLICE") and "--splice --no-money" in txt2.split("\n")[1] and buf.getvalue().startswith("T-616 S1g SPLICE"),
          "cmd_splice: money unless --no-money, the report written to the path given and printed: %s" % seen)
    real_sr = g["SPLICE_REPORT"]
    try:
        g["load_splice"] = lambda money, log=say: d_sp
        S1.cached_cards = contextlib.nullcontext
        with tempfile.TemporaryDirectory() as td:
            g["SPLICE_REPORT"] = os.path.join(td, "default_splice.txt")
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_splice(False, None)
            default_written = os.path.exists(os.path.join(td, "default_splice.txt"))
    finally:
        g["load_splice"], S1.cached_cards, g["SPLICE_REPORT"] = real_load, real_cc, real_sr
    check(default_written, "cmd_splice: without --write the report goes to the splice report path")
    check(norm(SPLICE_REPORT).endswith("docs/reports/T616_oneside_splice.txt") and norm(SPLICE_CACHE).endswith("logs/t616/splice_units.json"), "the splice report and cache paths")
    # default_plans
    real_pp, real_s1pp, real_bp, real_sbp = g["PLAN_PATH"], S1.PLAN_PATH, g["build_plan"], S1.build_plan
    try:
        with tempfile.TemporaryDirectory() as td:
            g["PLAN_PATH"] = os.path.join(td, "t616_%s.json")
            S1.PLAN_PATH = os.path.join(td, "s1_%s.json")
            write_plan([{"x": "cands"}], g["PLAN_PATH"] % "cands")
            write_plan([{"x": "s1b"}], S1.PLAN_PATH % "s1b")
            write_plan({"kind": "s1g_ours", "rule": "ours-card", "legs": {}, "excluded": {}}, g["PLAN_PATH"] % "champs_ours")
            g["build_plan"] = lambda name, cache=None: ([{"built": name}], [], None)
            S1.build_plan = lambda name: ([{"s1built": name}], [])
            dp = default_plans()
    finally:
        g["PLAN_PATH"], S1.PLAN_PATH, g["build_plan"], S1.build_plan = real_pp, real_s1pp, real_bp, real_sbp
    check(dp["cands"] == [{"x": "cands"}] and dp["champs_hist"] == [{"built": "champs_hist"}] and dp["s1b"] == [{"x": "s1b"}] and dp["s1d"] == [{"s1built": "s1d"}] and dp["champs_ours"]["kind"] == "s1g_ours" and dp["champs_ours_alt"] is None,
          "default_plans: a plan file when it exists, the plan emitted from the files otherwise, None for an ours plan not written: %s" % sorted(dp))
    # the mini-run line
    jj = {"tag": "H1", "kind": "s1g", "sym": "AUDCAD", "era": "early", "arm": "hs16_x", "ok": True, "fail": [], "lines": [], "splice_eq": eq}
    jk = {"tag": "O1", "kind": "s1g_ours", "sym": "USDCAD", "era": "ours", "arm": "hs16", "ok": True, "fail": [], "lines": [], "splice_eq": e2}
    inf = {"when": "w", "md5": "m", "tree": "t", "check_rc": 0, "plan_sha": "p", "ours_cat": "c", "why": {}, "mem": {}, "core": "c1", "core_setka": "c2", "caveats": []}
    tx = render_mini_g([jj, jk], inf)
    check("splice check (information, not a criterion: the recombination of two documents that exist against the real one-side run): H1 EQUAL, O1 DIFFERENT" in tx, "mini report: the splice verdict of each job is summarized")
    check("splice check" not in render_mini_g([dict(jj, splice_eq=None)], inf), "mini report: no splice line when nothing was compared")


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", choices=PLAN_NAMES)
    ap.add_argument("--write")
    ap.add_argument("--check-plan", metavar="PLAN")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true", help="with --mini: the selection only; with --launch: check-code, lint, groups and fleet, nothing shipped")
    ap.add_argument("--launch", metavar="PLAN")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=S1.ERAS)
    ap.add_argument("--min-gb", type=float, default=MIN_AVAIL_GB)
    ap.add_argument("--wait-hours", type=float, default=None, help="--launch: wait this long for 70 GB MemAvailable (default 0 = refuse at once); --mini: the same wait before each job (default %.0f)" % MINI_WAIT_H)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--splice", action="store_true", help="the scorer on the spliced units (zero engine time): the arm on the hanging side from the w16 document, the other side from the parent")
    ap.add_argument("--no-money", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan(a.plan, a.write)
    if a.check_plan:
        return cmd_check_plan(a.check_plan)
    if a.mini:
        return cmd_mini(a.dry, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.launch:
        return cmd_launch(a.launch, a.stage, a.era, a.dry, a.min_gb, 0.0 if a.wait_hours is None else a.wait_hours)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(a.no_money, a.write)
    if a.splice:
        return cmd_splice(a.no_money, a.write)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
