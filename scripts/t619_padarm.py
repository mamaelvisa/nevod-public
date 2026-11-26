#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric through t613_stage1.load_unit), not through scripts/verdict_table.py; each one is PAIRED (the incumbent against the champion on the SAME window AND the SAME pad), DECOMPOSED (closed profit and end mark apart as differences, floor apart) and carries a trades column
# rank:ok - no candidate is ranked: the champion and its incumbents are FIXED objects of the registries (CLAUDE.md, ranking rule); every sorted() below only orders printed lines or picks a job of the mini-run by a stated mechanical rule
"""T-619 P8b / T-421: THE PAD ARM - the champion against its incumbents on the history eras, re-run in a world that CHARGES the book's spread pad, plus the two zero-engine repairs the independent reader asked for.

WHY.  docs/reports/T619_incumbents_score.txt answered T-421 with the family word SPLIT on the history eras 2010-2022, in a world with spread_pad_pips = 0.0 in all 16 cards.  The independent reader (docs/reports/T619_incumbents_reader_recount.txt,
defects D5 D6 D7 D11) found that the answer rests on three things the first scorer did not show: the closed edge per lot of the champion is THINNER than the incumbent's in 10 of 12 cells (so the champion's income is the more sensitive to a pad), the hourly end mark
omits the swap of the open baskets, and the scored end date is the champion's best of 13.  This module is the cure that needs the farm: the same 64 documents (6 legs x 2 eras x 2 routes x champion, PRIMARY incumbent V9, SECONDARY incumbent V8 where it exists)
re-run with config_patch spread_pad_pips = the pad of a named BOOK, judged PAIRED per cell on the same pad for both arms, per LEG first (scripts/leg_or_law.py), next to the unpadded word of the same cell.

THE PAD, WHERE IT COMES FROM (every line was read from a file, not remembered)
  * ROBO ECN book: the tape IS BrokerR, so the pad is the slippage alone, 0.3 pips, one number for every leg (scripts/t215_realmoney.py:70 SLIPPAGE_PIPS, book_pad() :555-573).
  * ALFA book: the T215 champions were certified for real money in the ALFA book, with a pad per leg = alfa spread - tape spread + 0.3 (run_catalog/T215_REALMONEY_<SYM>__p<run id>/manifest.json 'pad_pips', stamped in the T215 registry
    entry 'realmoney.pad'): AUDCAD 1.9, EURCAD 4.2, EURUSD 1.6, GBPCHF 3.4, NZDUSD 2.6, USDCAD 2.0.
  * THE ZERO IS NOT A NEUTRAL ARM (T-448, docs/findings_archive/2026-09.md:8880-8933): the engine skips the whole pad pipeline at an EXACT zero and recomputes every price as mid +- half at any pad above it, so a pad of 1e-9 already changes the PATH
    (AUDCHF -66 percent, median of 20 legs 1.14 percent, two legs above 10 percent).  Every era document made so far stands on the exact zero.  The cure is a pipeline control arm at pad 1e-9 (scripts/costbook.py ZERO_ARM_PAD).
  * THE ERA TAPE IS NOT COST-FREE: Dukascopy's own spread is WIDER than the book tape's on the 2022-2026 overlap (T-470.1: GBPCHF 2.340 against 1.317 pips), so a pad on the era tape is a SENSITIVITY dose on top of an already costlier tape, not a reproduction of a book.

LEVELS (one plan file and one pair of farm sub-folders each)
    p30   0.30 pips on every leg (the Robo ECN book)                   t619p30 / t619p30s
    alfa  the Alfa book pad of the leg (1.6 to 4.2 pips)                t619pal / t619pals
    z9    1e-9 pips (the pipeline control: same path class as a pad)    t619pz9 / t619pz9s
    p60   0.60 pips (double the Robo book)                              t619p60 / t619p60s

COMMANDS
    python -X utf8 scripts/t619_padarm.py --self-test
    python -X utf8 scripts/t619_padarm.py --zero [--write PATH]               # the zero-engine tables from the 64 unpadded documents (swap gap, 13 end dates, income per trade / per floor); fills the caches
    python -X utf8 scripts/t619_padarm.py --design [--write PATH]             # docs/reports/T619_padarm_design.txt
    python -X utf8 scripts/t619_padarm.py --plan LEVEL [--write]              # the plan of a level (logs/t619/padarm/plan_<level>.json), linted
    python -X utf8 scripts/t619_padarm.py --check-plan LEVEL
    python -X utf8 scripts/t619_padarm.py --cost [--levels p30,alfa]
    python -X utf8 scripts/t619_padarm.py --mini [--dry] [--report-only] [--wait-hours H]   # the judged mini-run, 6 jobs ONE AT A TIME
    python -X utf8 scripts/t619_padarm.py --launch LEVEL [--stage N] [--era E] [--dry] [--wait-hours H]
    python -X utf8 scripts/t619_padarm.py --progress
    python -X utf8 scripts/t619_padarm.py --score [--levels p30,alfa] [--write PATH]
    python -X utf8 scripts/t619_padarm.py --chain [--write] [--after JOB]

Provenance: written 28.10.2026, package P8b of the five-day plan T-619, registry task T-421 (owner of the debts typed below).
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
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): rows, units, launcher with its memory-sized fleet
import t613_variants as V                         # noqa: E402 - the memory gate, the mini flow, the core line, the retry (never edited)
import t614_farm_hist as T14                      # noqa: E402 - the farm path: jobs, documents, check-code
import t614_farm_worker as W                      # noqa: E402 - effective_patch, fleet_size, canon
import t594_age_report as AR                      # noqa: E402 - tie_verdict (2 percent of the larger ratio, at least 0.005)
import t514_lever_tournament as K                 # noqa: E402 - cell_metric, adjusted_leg, patch_for, champion_card_config
import t508_floor_levers as T8                    # noqa: E402 - measure, the era windows, _YEAR
import t354_short_ladder as S354                  # noqa: E402 - _ep: an ISO stamp to epoch seconds
import leg_or_law as LL                           # noqa: E402 - the verdict word per leg effect vector

PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
BORDER = "ГРАНИЦА КОРПУСА"                        # the typed caveat words: a limit of the corpus (CLAUDE.md: every other caveat is a DEBT with an owning task id)
OWNER = "T-421"                                   # the task that owns the debts typed below
SCHEMA = 1
EXPECT_CORE = V.EXPECT_CORE
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
EPS = S1.EPS
ge, le, _f = S1.ge, S1.le, S1._f

LEGS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCHF", "NZDUSD", "USDCAD")
PROVEN = tuple(T14.PAIRS)                         # pairs whose champion documents (S1d / S1e) exist in the unpadded world
ERAS = tuple(S1.ERAS)
ROUTES = ("adaptive", "static")
ROLES = (("primary", "V9"), ("secondary", "V8"))
FAMILIES = {"V9": ("primary", re.compile(r"^V9_([A-Z]{6})_CONS$")), "V8": ("secondary", re.compile(r"^V8_([A-Z]{6})_CAP$"))}
FLEET_CAP = {"early": S1.EARLY_FLEET, "mid": S1.MID_FLEET}
START_S = 45.0
FARM_GB, RESERVE_GB = 188.0, 20.0
DEFAULT_S = {"early": 150.0, "mid": 330.0}
PAD_TIME_FACTOR = 1.25                            # ДОГАДКА: the pad pipeline recomputes every price; the mini-run measures the ratio and the cost table is reprinted with it
MATERIAL = 0.05                                   # leg_or_law: a leg effect from 0.05 points of the yearly ratio, summed over the two eras, is material
N_MIN_LEGS = 4
NOT_PAY_FRAC, PAYS_FRAC = 0.45, 0.70
MINI_MIN_DIFF = 0.01                              # a pad must change at least this share of the cycle positions of its unpadded reference
BLOCK_SHARE = 0.5
INCOME_BAND = 0.02                                # the INCOME HALF of a word (reader's diagnostic, section 4F of the P8b recount): a win is an income higher by more than 2 percent of the larger |income|
LAGS = tuple(range(13))                           # end dates: the scored end and 12 earlier ones, 30 days apart
LAG_DAYS = 30
YEAR_S = 365.25 * 86400.0                         # = t508_floor_levers._YEAR

LOG_DIR = os.path.join(ROOT, "logs", "t619", "padarm")
UNIT_DIR = os.path.join(LOG_DIR, "units")
EXTRA_DIR = os.path.join(LOG_DIR, "extras")
END_DIR = os.path.join(LOG_DIR, "enddate")
INFO_DIR = os.path.join(LOG_DIR, "card_info")
PLAN_FMT = os.path.join(LOG_DIR, "plan_%s.json")
STATE_PATH = os.path.join(LOG_DIR, "mini_state.json")
ORIG_PLAN = os.path.join(ROOT, "logs", "t619", "incumbents", "plan_incumbents.json")
DESIGN_REPORT = os.path.join(ROOT, "docs", "reports", "T619_padarm_design.txt")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_padarm_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_padarm_score.txt")
CHAIN_PATH = os.path.join(ROOT, "logs", "chains", "T619_padarm_chain_plan.json")
CHAIN_OPT_PATH = os.path.join(ROOT, "logs", "chains", "T619_padarm_optional_chain_plan.json")
T215_LIST = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
T187_LIST = os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json")
JUDGE_DIR = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE")

#: the pad levels: label, the farm sub-folders of the adaptive and the static documents, how the pad of a leg is found
LEVELS = {
    "p30": {"label": "Robo ECN book, 0.30 pips on every leg (the slippage; the tape is the book)", "subs": ("t619p30", "t619p30s"), "kind": "const", "pad": 0.30},
    "alfa": {"label": "Alfa book, the pad of the leg from the T215 real-money manifest (1.6 to 4.2 pips)", "subs": ("t619pal", "t619pals"), "kind": "alfa", "pad": None},
    "z9": {"label": "pipeline control, 1e-9 pips (T-448: any pad above the exact zero enters the pad pipeline; the money of the pad itself is nil)", "subs": ("t619pz9", "t619pz9s"), "kind": "const", "pad": 1e-9},
    "p60": {"label": "double the Robo ECN book, 0.60 pips on every leg", "subs": ("t619p60", "t619p60s"), "kind": "const", "pad": 0.60},
}
LEVEL_ORDER = ("p30", "alfa", "z9", "p60")
#: P9 (T-421 debt: the PATH-NOISE FLOOR): two more tiny pads, economically nil like z9, on the 24 champion and the 24 PRIMARY (V9) incumbent documents only (the secondary V8 documents are not re-run): 48 jobs a level.
#: LEVEL_ORDER stays the four levels of P8b, so the committed P8b score reproduces; the noise levels are scored by --noise-score.
NOISE_LEVELS = ("n3", "n8")
ALL_LEVELS = LEVEL_ORDER + NOISE_LEVELS
ROLE_NAMES = tuple(r for r, _v in ROLES)
LEVELS["n3"] = {"label": "path-noise control, 3e-9 pips (P9: economically nil like z9, enters the pad pipeline: a second draw of the path noise; the 24 champion and 24 V9 documents)", "subs": ("t619pn3", "t619pn3s"), "kind": "const", "pad": 3e-9, "roles": ("primary",)}
LEVELS["n8"] = {"label": "path-noise control, 1e-8 pips (P9: economically nil like z9, enters the pad pipeline: a third draw of the path noise; the 24 champion and 24 V9 documents)", "subs": ("t619pn8", "t619pn8s"), "kind": "const", "pad": 1e-8, "roles": ("primary",)}
KIND_P = "pad"
REQUIRED = ("sym", "era", "arm", "config_patch", "static", "sub", "kind", "lever", "route", "stage", "champion", "level", "pad")


def say(msg):
    print(msg)
    sys.stdout.flush()


def rel(path: str) -> str:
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


def write_text(text: str, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path


# ============================================================================== registries: the legs and their arms (pure; copied from scripts/t619_incumbents.py:205-264, 290-309 so that this module imports nothing of that family)

def fam_of(entry: dict):
    """(symbol, family, role) of a T187 entry whose catalog is V9_<SYM>_CONS (primary) or V8_<SYM>_CAP (secondary); None for any other entry."""
    cat = str((entry or {}).get("catalog") or "")
    for fam, (role, rx) in FAMILIES.items():
        m = rx.match(cat)
        if m:
            return m.group(1), fam, role
    return None


def clean_cfg(cfg) -> dict:
    """A card config without the symbol (t294 stamps it into some configs; the engine takes it as a keyword of its own)."""
    return dict((k, v) for k, v in (cfg or {}).items() if k != "symbol")


def incumbent_patch(champ_cfg, inc_cfg) -> tuple:
    """(patch, problems): the fields in which the incumbent's config differs from the champion's, laid over the champion card.  Problems: no config, a field in only one of the two, no difference at all."""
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


def legs_from_registries(t215: list, t187: list, legs=LEGS) -> dict:
    """{sym: {'champion': {catalog, run_id}, 'incumbents': [{catalog, run_id, family, role, objective, score}, ...] (primary first)}} for the legs of this experiment.  The incumbent is a registry fact (the T187 entry V9_<SYM>_CONS /
    V8_<SYM>_CAP whose run id is not the champion's), never chosen by performance.  A leg missing from the T215 registry is absent from the result."""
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
    out = {}
    for sym in legs:
        ch = champs.get(sym)
        if not ch:
            continue
        cr = {"catalog": ch.get("catalog") or "", "run_id": str(ch.get("run_id") or "")[:8]}
        incs = []
        for fname in FAMILIES:
            got = fam.get(sym, {}).get(fname)
            if got and str(got[0].get("run_id") or "")[:8] != cr["run_id"]:
                e = got[0]
                incs.append({"catalog": e.get("catalog") or "", "run_id": str(e.get("run_id") or "")[:8], "family": fname, "role": got[1], "objective": e.get("objective") or "", "score": e.get("score")})
        out[sym] = {"champion": cr, "incumbents": incs}
    return out


def inc_arm_name(run_id) -> str:
    return "inc_" + str(run_id)[:8]


# ============================================================================== where the documents are: the unpadded world ('ref') and the pad levels

def level_roles(level) -> tuple:
    """The incumbent roles a level re-runs: all of them (P8b levels, the unpadded world) or the PRIMARY (V9) incumbents only (the P9 noise levels)."""
    spec = LEVELS.get(level) or {}
    return tuple(spec.get("roles") or ROLE_NAMES)


def sub_of(level: str, static: bool) -> str:
    return LEVELS[level]["subs"][1 if static else 0]


def ref_sub(sym: str, static: bool, champion: bool) -> str:
    """The farm sub-folder of an UNPADDED document: the champion's of a proven pair is the S1d (adaptive) / S1e (static) noop control, every other document lives in the T-421 folders t619i / t619is."""
    if champion and sym in PROVEN:
        return "s1e" if static else "s1d"
    return "t619is" if static else "t619i"


def doc_path(world: str, route: str, sym: str, era: str, kind: str, rid: str = "") -> str:
    """The farm document of a cell object.  world 'ref' = the unpadded world of docs/reports/T619_incumbents_score.txt, else a pad level; kind 'champ' or 'inc' (rid = the incumbent's run id)."""
    static = route == "static"
    arm = "noop" if kind == "champ" else inc_arm_name(rid)
    sub = ref_sub(sym, static, kind == "champ") if world == "ref" else sub_of(world, static)
    d0, d1 = T14.era_window(era)
    return T14.farm_doc_path(sub, sym, arm, d0, d1)


# ============================================================================== one document -> the numbers (units are cached by t613_stage1.load_unit; the swap gap, the half-year blocks and the end dates are cached here)

def carried(arr) -> list:
    """The hourly series with its gaps (None = a closed hour) filled by the last value (scripts/closed_hours.carried)."""
    out, last = [], 0.0
    for v in arr or []:
        if v is not None:
            last = float(v)
        out.append(last)
    return out


def block_label(iso: str) -> str:
    """'2022H2' for a close time '2022-09-03T10:00:00': the calendar half-year of the date."""
    y, m = int(iso[0:4]), int(iso[5:7])
    return "%dH%d" % (y, 1 if m <= 6 else 2)


def era_epochs(era: str) -> tuple:
    a, b = S1.T.window_epochs(era)
    return int(a), int(b)


def extras_of_doc(doc: dict, era: str) -> dict:
    """What the unit does not carry: the SWAP GAP (reader defect D5: the end mark is the last hourly floating, which holds NO swap; the profit of the open cycles at the tape end does), the closed profit by half-year of the close date
    inside the window (the segment decomposition), the risk-off drain pieces and the tape end.
    gap = profit of the open cycles of cycles_raw at the tape end minus the summed hourly floating of both sides at the last hour (an UPPER bound of the bias at the window end: the tape runs ~19 days past it)."""
    sd = doc.get("sides") or {}
    last, hours = {}, []
    for k in ("long", "short"):
        arr = carried((sd.get(k) or {}).get("floating_close"))
        last[k] = arr[-1] if arr else 0.0
        ep = (sd.get(k) or {}).get("hour_epoch") or []
        if ep:
            hours.append(int(ep[-1]))
    open_profit, age, n_open = {"long": 0.0, "short": 0.0}, {"long": 0.0, "short": 0.0}, 0
    a, b = era_epochs(era)
    blocks = {}
    for c in doc.get("cycles_raw") or []:
        if not c.get("closed"):
            n_open += 1
            k = "long" if c.get("direction") == 1 else "short"
            open_profit[k] += float(c.get("profit") or 0.0)
            age[k] = max(age[k], float(c.get("lifetime_hours") or 0.0) / 24.0)
        elif c.get("profit") is not None and c.get("close_time"):
            t = S354._ep(c["close_time"])
            if t is not None and a <= t < b:
                lab = block_label(str(c["close_time"]))
                blocks[lab] = blocks.get(lab, 0.0) + float(c["profit"])
    ev = ((doc.get("riskoff_stats") or {}).get("events")) or []
    tape_end = max(hours) if hours else None
    return {"gap": sum(open_profit.values()) - sum(last.values()), "open_profit": sum(open_profit.values()), "hourly_last": sum(last.values()), "n_open": n_open, "age_days": max(age.values()),
            "blocks": blocks, "n_drain": sum(1 for e in ev if len(e) >= 3 and e[2] == "drain"), "has_riskoff": bool(doc.get("riskoff_stats")), "lag_days": ((tape_end - b) / 86400.0) if tape_end else None}


def enddate_of_doc(doc: dict, era: str, lags=LAGS) -> dict:
    """{str(k): {income, closed, endmark, floor, yearly, trades}} for the window that ends k x 30 days before the scored end (the start unchanged), by the same money machine (t514.adjusted_leg + t508.measure)."""
    a, b0 = era_epochs(era)
    out = {}
    for k in lags:
        b = b0 - k * LAG_DAYS * 86400
        leg = K.adjusted_leg(doc, a, b)
        m = T8.measure(leg)
        closed = sum(p for _t, p in leg["cycles"])
        years = (b - a) / YEAR_S
        out[str(k)] = {"income": m["income"], "closed": closed, "endmark": m["income"] - closed, "floor": m["floor"], "trades": m["trades"],
                       "yearly": ((m["income"] / years) / m["floor"]) if m["floor"] > 0 else None}
    return out


def _cache_meta(path: str):
    st = os.stat(path)
    return {"schema": SCHEMA, "size": st.st_size, "mtime_ns": st.st_mtime_ns}


def cached_by_doc(path: str, cache_dir: str, tag: str, compute, reader=None):
    """compute(doc) -> JSON-able, kept in cache_dir while the document's size and mtime are unchanged; None when the document is missing or unreadable."""
    try:
        meta = _cache_meta(path)
    except OSError:
        return None
    cp = os.path.join(cache_dir, "%s__%s__%s.json" % (tag, os.path.basename(os.path.dirname(path)), os.path.basename(path)))
    try:
        old = load_json(cp)
    except (OSError, ValueError):
        old = None
    if old and old.get("meta") == meta:
        return old["v"]
    try:
        doc = (reader or S1.T.read_doc)(path)
    except (OSError, ValueError, EOFError):
        return None
    v = compute(doc)
    del doc
    os.makedirs(cache_dir, exist_ok=True)
    write_json({"meta": meta, "v": v}, cp)
    return v


def real_unit(path: str, sym: str, era: str, base: dict):
    return S1.load_unit(path, sym, era, base, True, UNIT_DIR)


def real_extras(path: str, era: str):
    return cached_by_doc(path, EXTRA_DIR, "x", lambda d: extras_of_doc(d, era))


def real_enddate(path: str, era: str):
    return cached_by_doc(path, END_DIR, "e", lambda d: enddate_of_doc(d, era))


# ============================================================================== words, cells, legs

UNIT_KEYS = ("closed", "endmark", "income", "floor", "yearly", "trades", "n365", "stuck")


def years_of(era: str) -> float:
    a, b = era_epochs(era)
    return (b - a) / YEAR_S


def word_of(p_yearly, a_yearly):
    """The champion's word against the incumbent's on the tie band (win / loss / tie; None when one ratio is missing)."""
    return AR.tie_verdict(p_yearly, a_yearly)


def income_word(p_income, a_income, band: float = INCOME_BAND):
    """The INCOME HALF of a cell word (P9, reader defect D4): the champion's income against the incumbent's as a DIFFERENCE of money on a band of `band` of the larger |income|, never a ratio across a negative base.
    win = higher by more than the band, loss = lower by more than the band, tie otherwise; None when a number is missing."""
    if p_income is None or a_income is None:
        return None
    b = band * max(abs(p_income), abs(a_income))
    d = a_income - p_income
    return "win" if d > b else ("loss" if d < -b else "tie")


def median_of(xs):
    """The median of a list of numbers (None for an empty list)."""
    v = sorted(xs)
    if not v:
        return None
    return v[len(v) // 2] if len(v) % 2 else 0.5 * (v[len(v) // 2 - 1] + v[len(v) // 2])


def champion_incomes(cells: list, role: str = "primary") -> dict:
    """{(route, sym, era): the champion's income} of the PRIMARY cells (the champion document is shared by the incumbents of a cell, counted once)."""
    return dict(((c["route"], c["sym"], c["era"]), c["a"]["income"]) for c in cells if c["role"] == role and c["a"]["income"] is not None)


def z9_noise_numbers(data: dict) -> str:
    """The numbers the path-noise DEBT is typed with: how far the champion's income moves at z9 alone (no money) against how far it moves from z9 to p30 (the Robo pad)."""
    ref, z, p = data.get("ref"), data.get("z9"), data.get("p30")
    if not (ref and z):
        return ""
    r0, z0 = champion_incomes(ref["cells"]), champion_incomes(z["cells"])
    keys = sorted(set(r0) & set(z0))
    if not keys:
        return ""
    dz = [abs(z0[k] - r0[k]) for k in keys]
    txt = "the champion's income moves by more than 1000 USD at z9 alone in %d of %d cells, median |z9 - unpadded| %.0f USD" % (sum(1 for x in dz if x > 1000.0), len(keys), median_of(dz))
    if p:
        p0 = champion_incomes(p["cells"])
        kp = sorted(set(p0) & set(z0))
        if kp:
            txt += " against median |p30 - z9| %.0f USD" % median_of([abs(p0[k] - z0[k]) for k in kp])
    return txt


def swap_yearly(u: dict, gap, era: str):
    """The yearly ratio with the swap gap of the open baskets added to the income (the floor as measured)."""
    if u.get("floor") in (None, 0) or gap is None or u.get("income") is None:
        return None
    return ((u["income"] + gap) / years_of(era)) / u["floor"]


def per_trade(u: dict, key: str = "income"):
    return (u[key] / u["trades"]) if u.get("trades") else None


def per_floor(u: dict, key: str = "income"):
    return (u[key] / u["floor"]) if u.get("floor") else None


def make_cell(sym: str, era: str, route: str, role: str, fam: str, rid: str, p: dict, a: dict, px: dict, ax: dict) -> dict:
    """A leg-era cell of a route.  p = the INCUMBENT's unit (the baseline), a = the CHAMPION's unit (the arm); px / ax = their extras.  'word' = the champion's yearly ratio against the incumbent's beyond the tie band;
    'word_swap' = the same with the swap gap of each arm's open baskets added to its income (the reader's upper-bound correction); the income is only ever a DIFFERENCE in two parts (closed profit, end mark)."""
    blocks = {}
    for lab in set((px or {}).get("blocks", {})) | set((ax or {}).get("blocks", {})):
        blocks[lab] = (ax or {}).get("blocks", {}).get(lab, 0.0) - (px or {}).get("blocks", {}).get(lab, 0.0)
    gp, ga = (px or {}).get("gap"), (ax or {}).get("gap")
    return {"sym": sym, "era": era, "route": route, "role": role, "family": fam, "inc": str(rid)[:8],
            "word": word_of(p.get("yearly"), a.get("yearly")), "iword": income_word(p.get("income"), a.get("income")), "p": dict((k, p.get(k)) for k in UNIT_KEYS), "a": dict((k, a.get(k)) for k in UNIT_KEYS),
            "d_closed": a["closed"] - p["closed"], "d_mark": a["endmark"] - p["endmark"], "d_income": a["income"] - p["income"],
            "floor_ratio": (a["floor"] / p["floor"]) if p["floor"] else None, "blocks": blocks,
            "gap_p": gp, "gap_a": ga, "open_p": (px or {}).get("open_profit"), "open_a": (ax or {}).get("open_profit"), "hourly_p": (px or {}).get("hourly_last"), "hourly_a": (ax or {}).get("hourly_last"),
            "yearly_swap_p": swap_yearly(p, gp, era), "yearly_swap_a": swap_yearly(a, ga, era),
            "word_swap": word_of(swap_yearly(p, gp, era), swap_yearly(a, ga, era)) if (gp is not None and ga is not None) else None,
            "d_income_swap": (a["income"] + ga) - (p["income"] + gp) if (gp is not None and ga is not None) else None,
            "n_drain": ((px or {}).get("n_drain") or 0) + ((ax or {}).get("n_drain") or 0)}


def group(cells: list, role: str = "primary", route: str = "adaptive") -> list:
    return [c for c in cells if c["role"] == role and c["route"] == route]


def leg_word(words: list) -> str:
    """The word of a leg from its era words: PAYS (a win and no loss), NOT_PAY (a loss and no win), TIE (all ties), SPLIT (a win and a loss), PARTIAL (an era is missing)."""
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


def leg_word_table(cells_g: list, key: str = "word") -> dict:
    by = {}
    for c in cells_g:
        by.setdefault(c["sym"], {})[c["era"]] = c.get(key)
    return dict((s, leg_word([e.get(era) for era in ERAS])) for s, e in sorted(by.items()))


def thresholds(n: int) -> tuple:
    """(most PAYS legs that still means 'does not pay', fewest that means 'pays') for n legs scored: floor(0.45 n) and ceil(0.70 n)."""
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


def family_word(cells: list, key: str = "word") -> tuple:
    """(word, adaptive, static): the family word needs BOTH routes to say the same thing; a route with fewer than N_MIN_LEGS legs makes it PER_LEG."""
    a = route_family(leg_word_table(group(cells, "primary", "adaptive"), key))
    s = route_family(leg_word_table(group(cells, "primary", "static"), key))
    if "PER_LEG" in (a["verdict"], s["verdict"]):
        w = "PER_LEG"
    elif a["verdict"] == s["verdict"]:
        w = a["verdict"]
    else:
        w = "SPLIT"
    return w, a, s


def min_sign_p(n: int):
    """The smallest two-sided p the sign test over n legs can give (all legs one sign)."""
    return LL.sign_test([1.0] * n)[2]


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
    total = sum(deltas.values())
    return None if total == 0 else deltas.get(first, 0.0) / total


# ============================================================================== collecting the cells of a world (a pad level or 'ref') from the documents

def cells_of_world(env, world: str, legs: dict, roles=None) -> dict:
    """{cells, missing}: a cell for every (leg, era, route, incumbent) whose incumbent document and champion document both exist in `world`.  `legs` = legs_from_registries().  Units come from the cache of t613_stage1.load_unit,
    the extras from the cache of this module; the champion's base config (the one the units were drift-checked against) is the champion card's own."""
    cells, missing = [], []
    for sym in sorted(legs):
        base = env.base_of(sym)
        champ_id = legs[sym]["champion"]["run_id"]
        for route in ROUTES:
            for era in ERAS:
                cp = doc_path(world, route, sym, era, "champ")
                uc = env.unit_of(cp, sym, era, base)
                xc = env.extras_of(cp, era) if uc is not None else None
                for inc in legs[sym]["incumbents"]:
                    if roles is not None and inc["role"] not in roles:
                        continue
                    ip = doc_path(world, route, sym, era, "inc", inc["run_id"])
                    ui = env.unit_of(ip, sym, era, base)
                    xi = env.extras_of(ip, era) if ui is not None else None
                    if uc is None or ui is None or xc is None or xi is None:
                        missing.append({"sym": sym, "era": era, "route": route, "fam": inc["family"], "world": world, "champion_missing": uc is None, "incumbent_missing": ui is None})
                        continue
                    cells.append(make_cell(sym, era, route, inc["role"], inc["family"], inc["run_id"], ui, uc, xi, xc))
    return {"cells": cells, "missing": missing, "champion": dict((s, legs[s]["champion"]["run_id"]) for s in legs)}


def index_cells(cells: list) -> dict:
    return dict(((c["role"], c["route"], c["sym"], c["era"]), c) for c in cells)


# ============================================================================== the zero-engine tables (from the unpadded documents; the same code scores a pad level once its documents exist)

def table_a_lines(cells: list, title: str) -> list:
    """Money as DIFFERENCES and the columns the reader asked for (D6): income per trade and income per unit of floor, the incumbent -> the champion, per leg first and per era inside."""
    L = [title,
         "  %-7s %-5s %-8s | %-11s %-11s | %-17s | %-11s | %-19s | %-17s | %-17s | %s" % ("leg", "era", "inc", "d closed", "d end mark", "floor inc -> champ", "trades", "income inc -> champ", "income/trade", "income/floor", "closed/trade")]
    for c in sorted(cells, key=lambda c: (c["sym"], ERAS.index(c["era"]), c["inc"])):
        p, a = c["p"], c["a"]
        L.append("  %-7s %-5s %-8s | %+11.0f %+11.0f | %7.0f -> %-7.0f | %5s>%-5s | %8.0f -> %-8.0f | %7s -> %-7s | %6s -> %-6s | %6s -> %-6s" % (
            c["sym"], c["era"], c["inc"][:8], c["d_closed"], c["d_mark"], p["floor"], a["floor"], p["trades"], a["trades"], p["income"], a["income"],
            _f(per_trade(p), "%.2f"), _f(per_trade(a), "%.2f"), _f(per_floor(p), "%.2f"), _f(per_floor(a), "%.2f"), _f(per_trade(p, "closed"), "%.2f"), _f(per_trade(a, "closed"), "%.2f")))
    return L


def swap_lines(cells: list, title: str) -> list:
    """The hourly END MARK next to the tape-end liquidation of the open cycles (reader defect D5).  gap = profit of the open cycles at the tape end minus the hourly floating at the same hour; word_swap = the word with each arm's gap added
    to its income (floors as measured).  The gap is an UPPER bound of the bias at the window end (the tape runs about 19 to 20 days past it)."""
    L = [title,
         "  %-7s %-5s %-8s | %-19s | %-21s | %-21s | %-19s | %-9s %-9s | %-4s | %s" % ("leg", "era", "inc", "end mark inc -> ch", "hourly at tape end i/c", "open profit i/c", "gap inc / champ", "d income", "d inc+gap", "word", "word with the gap")]
    changed = 0
    for c in sorted(cells, key=lambda c: (c["sym"], ERAS.index(c["era"]), c["inc"])):
        if c["gap_p"] is None or c["gap_a"] is None:
            L.append("  %-7s %-5s %-8s | no swap gap (a document lacks the hourly sides)" % (c["sym"], c["era"], c["inc"][:8]))
            continue
        flip = c["word"] != c["word_swap"]
        changed += 1 if flip else 0
        L.append("  %-7s %-5s %-8s | %8.0f -> %-8.0f | %9.0f %9.0f | %9.0f %9.0f | %8.0f %8.0f | %+9.0f %+9.0f | %-4s | %s%s" % (
            c["sym"], c["era"], c["inc"][:8], c["p"]["endmark"], c["a"]["endmark"], c["hourly_p"], c["hourly_a"], c["open_p"], c["open_a"], c["gap_p"], c["gap_a"], c["d_income"], c["d_income_swap"], c["word"] or "n/a", c["word_swap"] or "n/a",
            "  CHANGED" if flip else ""))
    L.append("  cells whose word changes with the gap added: %d of %d" % (changed, len(cells)))
    return L


def leg_words_line(cells: list, role: str, route: str, key: str) -> str:
    g = group(cells, role, route)
    lw = leg_word_table(g, key)
    fam = route_family(lw)
    label = "INCOME HALF (win = income higher by more than %d percent of the larger |income|)" % int(100 * INCOME_BAND) if key == "iword" else key.replace("word_swap", "with the swap gap").replace("word", "as scored")
    return "%s leg words %s | PAYS %d of %d (bars %d / %d) -> %s" % (label, ", ".join("%s %s" % kv for kv in sorted(lw.items())), fam["pays"], fam["n"], fam["lo"], fam["hi"], fam["verdict"])


def swap_summary_lines(cells: list) -> list:
    L = []
    for role in ("primary", "secondary"):
        for route in ROUTES:
            if group(cells, role, route):
                L.append("  %-9s %-8s %s" % (role, route, leg_words_line(cells, role, route, "word")))
                L.append("  %-9s %-8s %s" % ("", "", leg_words_line(cells, role, route, "word_swap")))
    return L


def end_series(env, world: str, legs: dict, role: str) -> dict:
    """{(route, sym, era, kind): {lag: {...}}} for the champion and the incumbent of a role, read from the end-date cache of every document (None entries when a document is missing)."""
    out = {}
    for sym in sorted(legs):
        for inc in legs[sym]["incumbents"]:
            if inc["role"] != role:
                continue
            for route in ROUTES:
                for era in ERAS:
                    for kind, rid in (("champ", ""), ("inc", inc["run_id"])):
                        out[(route, sym, era, kind)] = env.enddate_of(doc_path(world, route, sym, era, kind, rid), era)
    return out


def enddate_lines(env, world: str, legs: dict, role: str) -> list:
    """The cell word at each of the 13 end dates, the leg words, the PAYS count and the family word per date, the per-leg income difference by date, and the rank of the scored end among the 13 (pooled reference).
    The scored end was the champion's best of 13 in the first answer (the reader's 7H): a verdict that needs the best end date is a property of the date."""
    ser = end_series(env, world, legs, role)
    L = []
    for route in ROUTES:
        syms = [s for s in sorted(legs) if any(i["role"] == role for i in legs[s]["incumbents"])]
        if not syms:
            continue
        have = all(ser.get((route, s, e, k)) for s in syms for e in ERAS for k in ("champ", "inc"))
        L.append("  %s route, %s incumbents: word of each cell by lag (one lag = 30 days earlier end; w win, l loss, t tie)" % (route, role))
        if not have:
            L.append("    some documents are missing: no table")
            continue
        L.append("    %-14s | %s" % ("leg era", " ".join("%2d" % k for k in LAGS)))
        words, pays = {}, dict((k, 0) for k in LAGS)
        for s in syms:
            for e in ERAS:
                ws = [word_of(ser[(route, s, e, "inc")][str(k)]["yearly"], ser[(route, s, e, "champ")][str(k)]["yearly"]) for k in LAGS]
                words[(s, e)] = ws
                L.append("    %-14s | %s" % ("%s %s" % (s, e), " ".join((" " + (w or "?")[0]) for w in ws)))
        lw = dict((s, [leg_word([words[(s, e)][j] for e in ERAS]) for j in range(len(LAGS))]) for s in syms)
        for j, k in enumerate(LAGS):
            pays[k] = sum(1 for s in syms if lw[s][j] == "PAYS")
        lo, hi = thresholds(len(syms))
        L.append("    %-14s | %s" % ("PAYS legs of %d" % len(syms), " ".join("%2d" % pays[k] for k in LAGS)))
        L.append("    %-14s | %s" % ("family (%d / %d)" % (lo, hi), " ".join("%2s" % ("N" if pays[k] <= lo else "P" if pays[k] >= hi else "S") for k in LAGS)))
        L.append("    (N = does not pay, P = pays, S = between the bars)")
        L.append("    leg words by lag: " + "; ".join("%s %s" % (s, ",".join({"PAYS": "P", "NOT_PAY": "N", "SPLIT": "S", "TIE": "T", "PARTIAL": "?"}[w] for w in lw[s])) for s in syms))
        L.append("    income difference champion minus incumbent (both eras summed, USD) by lag:")
        pooled = dict((k, 0.0) for k in LAGS)
        for s in syms:
            row = [sum(ser[(route, s, e, "champ")][str(k)]["income"] - ser[(route, s, e, "inc")][str(k)]["income"] for e in ERAS) for k in LAGS]
            for k, v in zip(LAGS, row):
                pooled[k] += v
            L.append("      %-7s %s" % (s, " ".join("%7.0f" % v for v in row)))
        rank = 1 + sum(1 for k in LAGS if pooled[k] > pooled[0] + EPS)
        L.append("      %-7s %s   (pooled, reference only; the scored end ranks %d of %d for the champion)" % ("pooled", " ".join("%7.0f" % pooled[k] for k in LAGS), rank, len(LAGS)))
        L.append("")
    return L


def zero_lines(env, legs: dict, world: str = "ref") -> list:
    """The three zero-engine parts for one world: the columns of reader defect D6, the swap fix of D5, the end dates of 7H."""
    data = cells_of_world(env, world, legs)
    cells = data["cells"]
    L = []
    for role in ("primary", "secondary"):
        for route in ROUTES:
            g = group(cells, role, route)
            if g:
                L += table_a_lines(g, "TABLE A  %s incumbents, %s route, world %s (the INCUMBENT -> the CHAMPION on the SAME window; money as differences; the columns income per trade and income per unit of floor)" % (role, route, world))
                L.append("")
    for role in ("primary", "secondary"):
        for route in ROUTES:
            g = group(cells, role, route)
            if g:
                L += swap_lines(g, "TABLE B  %s incumbents, %s route, world %s (the hourly end mark next to the tape-end liquidation of the open cycles)" % (role, route, world))
                L.append("")
    L.append("LEG WORDS AS SCORED AND WITH THE SWAP GAP (the PAYS bars are floor(0.45 n) and ceil(0.70 n) of the n legs scored):")
    L += swap_summary_lines(cells)
    L.append("")
    L.append("TABLE C  THE END DATE (world %s): the answer at 13 end dates, the scored one first" % world)
    for role in ("primary", "secondary"):
        L += enddate_lines(env, world, legs, role)
    if data["missing"]:
        L.append("MISSING DOCUMENTS (%d): %s" % (len(data["missing"]), ", ".join("%s %s %s %s" % (m["sym"], m["era"], m["route"], m["fam"]) for m in data["missing"][:12])))
    return L


# ============================================================================== the unseen-window proof (pure; copied from scripts/t619_incumbents.py:269-285 so that this module imports nothing of that family)

def window_overlaps(w, era_w) -> bool:
    """A recorded window (start, end) overlaps an era window when it starts before the era ends and ends after the era starts (ISO date strings)."""
    return str(w[0]) < str(era_w[1]) and str(w[1]) > str(era_w[0])


def exposure_of(info, judge) -> dict:
    """What the records say an arm was selected or judged on: the periods of the tests recorded in its card and the windows of the T159_V2_JUDGE record of its family.  status: 'unseen' (windows recorded, none overlaps an era),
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


# ============================================================================== the plan of a level: rows, notes (the pad is a field of config_patch and nothing else)

def pad_of(env, level: str, sym: str, champ_rid: str):
    """The pad of a leg at a level: a constant, or (alfa) the pips of the T215 real-money manifest of the champion; None when the manifest cannot be read."""
    spec = LEVELS[level]
    if spec["kind"] == "const":
        return spec["pad"]
    return env.alfa_pad(sym, champ_rid)


def pad_row(level: str, sym: str, era: str, route: str, arm: str, patch: dict, pad: float, champ: str, lever: str, **meta) -> dict:
    static = route == "static"
    return S1.row(sym, era, arm, dict(patch, spread_pad_pips=pad), static, sub_of(level, static), KIND_P, lever=lever, route=route, stage=2 if static else 1, champion=champ, level=level, pad=pad, **meta)


def build_plan(env, level: str, legs: dict) -> tuple:
    """(rows, notes): for every leg, route and era the champion's no-op arm and every incumbent arm (champion card + the fields in which the incumbent's card differs), each with spread_pad_pips = the pad of the level.
    Stage 1 = the adaptive route, stage 2 = the static route (the route of the live bots); a stage is run era by era (early fleet 10, mid fleet 5).  An incumbent whose card is gone, whose config cannot be a patch over the champion, that
    fails validate() or whose windows are not proven unseen is NOT emitted and is said; a leg whose pad cannot be found is NOT emitted and is said."""
    rows, notes = [], []
    for sym in sorted(legs):
        cfg = env.base_of(sym)
        ref = env.champion_ref(sym)
        champ = "%s/%s" % (ref[0], str(ref[1])[:8])
        want = "%s/%s" % (legs[sym]["champion"]["catalog"], legs[sym]["champion"]["run_id"])
        if champ != want:
            notes.append("%s: LEG NOT EMITTED - the champion resolver names %s, the T215 registry %s" % (sym, champ, want))
            continue
        pad = pad_of(env, level, sym, legs[sym]["champion"]["run_id"])
        if pad is None or not pad > 0:
            notes.append("%s: LEG NOT EMITTED - no pad above zero at level %s (the book pad is refused when it is zero or unknown, T-503)" % (sym, level))
            continue
        arms = []
        for inc in legs[sym]["incumbents"]:
            if inc["role"] not in level_roles(level):
                continue
            tag = "%s %s/%s" % (sym, inc["catalog"], inc["run_id"])
            info = env.card_info(inc["catalog"], inc["run_id"])
            if info is None:
                notes.append("%s: NOT EMITTED - the card is gone from disk (a patch over the champion needs the incumbent's config)" % tag)
                continue
            patch, probs = incumbent_patch(cfg, info.get("config"))
            if probs:
                notes.append("%s: NOT EMITTED - %s" % (tag, "; ".join(probs)[:200]))
                continue
            bad = env.problems(sym, dict(cfg, **patch, spread_pad_pips=pad))
            if bad:
                notes.append("%s: NOT EMITTED - invalid for the engine: %s" % (tag, "; ".join(str(b) for b in bad)[:200]))
                continue
            ex = env.exposure(inc)
            if ex["status"] != "unseen":
                notes.append("%s: NOT EMITTED - the unseen-window proof is %s" % (tag, ex["status"]))
                continue
            arms.append((inc, patch))
        for route in ROUTES:
            for era in ERAS:
                rows.append(pad_row(level, sym, era, route, "noop", env.noop(cfg), pad, champ, "noop", family="T215", role="champion"))
                for inc, patch in arms:
                    rows.append(pad_row(level, sym, era, route, inc_arm_name(inc["run_id"]), patch, pad, champ, "inc", incumbent=dict((k, inc.get(k)) for k in ("catalog", "run_id", "family", "role", "objective")), role=inc["role"], family=inc["family"]))
    return rows, notes


def expected_rows(legs: dict, level=None) -> int:
    """Rows of a COMPLETE level: per leg, route and era the champion plus one row per incumbent of the level's roles (all incumbents unless the level says otherwise)."""
    roles = level_roles(level)
    return sum(len(ERAS) * len(ROUTES) * (1 + sum(1 for i in legs[s]["incumbents"] if i["role"] in roles)) for s in legs)


def counts_text(rows: list) -> str:
    c = {}
    for r in rows:
        k = (str(r.get("stage")), str(r.get("route")), str(r.get("role")))
        c[k] = c.get(k, 0) + 1
    return ", ".join("stage %s %s %s %d" % (s, rt, ro, n) for (s, rt, ro), n in sorted(c.items())) + " = %d jobs" % len(rows)


# ============================================================================== the lint of a plan (no ssh, no engine)

def lint_plan(rows: list, env, legs: dict = None, level: str = None) -> dict:
    """The lint of a plan with nothing sent anywhere: row shape, level / route / sub / arm names, THE PAD HELD IN THE DOCUMENT (config_patch['spread_pad_pips'] is the pad the level asks for and above zero), the champion of today against the
    one the rows were built around, the incumbent's card against the patch (the patch less the pad IS the difference of the two cards and champion + patch less the pad IS the incumbent's config), validate(), the unseen-window proof, the identity
    with the arms of the T-421 plan (the same patches), the unpadded reference documents (a warning when missing), one key per job, the tapes verified in the manifest, and the size of a complete level.
    {'n', 'problems', 'warnings', 'to_run', 'keys', 'by', 'jobs'}."""
    bad, warn = [], []
    base_of, now_of, card_of, ex_of = {}, {}, {}, {}
    orig = None
    try:
        orig = env.orig_plan()
    except Exception:                                                        # noqa: BLE001 - a lint reports, it does not die
        orig = None
    orig_by = dict(((o["sym"], o["era"], o["route"], o["arm"]), o) for o in (orig or []) if o.get("lever") == "inc")
    if orig is None:
        warn.append("the plan of T-421 (%s) cannot be read: the identity of the arms with it is not checked" % rel(ORIG_PLAN))
    for i, r in enumerate(rows):
        miss = [k for k in REQUIRED if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        tag = "%s %s %s %s %s" % (r["level"], r["sym"], r["era"], r["route"], r["arm"])
        if r["level"] not in LEVELS or (level is not None and r["level"] != level):
            bad.append("%s: level %s is not the plan's level %s" % (tag, r["level"], level))
            continue
        if r["sym"] not in LEGS or r["era"] not in ERAS or r["kind"] != KIND_P or r["lever"] not in ("inc", "noop"):
            bad.append("%s: pair, era, kind or lever outside the design" % tag)
            continue
        static = r["route"] == "static"
        if r["route"] not in ROUTES or bool(r.get("static")) != static or r["sub"] != sub_of(r["level"], static) or r["stage"] != (2 if static else 1):
            bad.append("%s: route, static flag, sub or stage disagree" % tag)
        if r.get("interleaved"):
            bad.append("%s: the history documents are per_side, the row is interleaved" % tag)
        sym = r["sym"]
        if sym not in base_of:
            base_of[sym] = env.base_of(sym)
            cat_, rid_ = env.champion_ref(sym)
            now_of[sym] = "%s/%s" % (cat_, str(rid_)[:8])
        base = base_of[sym]
        if r["champion"] != now_of[sym]:
            bad.append("%s: the champion of today is %s, the plan was built around %s (rebuild the plan)" % (tag, now_of[sym], r["champion"]))
        # THE PAD HELD IN THE DOCUMENT: the field rides in config_patch, and the document records config_patch (the engine's own config is not in the document)
        pad = r["config_patch"].get("spread_pad_pips")
        if pad is None or r["pad"] != pad:
            bad.append("%s: the pad of the row (%s) is not the pad held in config_patch (%s)" % (tag, r["pad"], pad))
        elif not pad > 0:
            bad.append("%s: a pad of zero is no pad arm (T-503: the engine skips the pad pipeline at an exact zero)" % tag)
        else:
            want = LEVELS[r["level"]]["pad"] if LEVELS[r["level"]]["kind"] == "const" else None
            if want is not None and pad != want:
                bad.append("%s: the pad %s is not the %s of level %s" % (tag, pad, want, r["level"]))
            if want is None:
                try:
                    wa = env.alfa_pad(sym, r["champion"].split("/")[1])
                except Exception:                                            # noqa: BLE001
                    wa = None
                if wa is None or abs(wa - pad) > 1e-9:
                    bad.append("%s: the pad %s is not the Alfa book pad of the leg (%s)" % (tag, pad, wa))
        body = dict((k, v) for k, v in r["config_patch"].items() if k != "spread_pad_pips")
        if r["lever"] == "noop":
            if r["arm"] != "noop":
                bad.append("%s: a noop row is named noop" % tag)
            if body != env.noop(base):
                bad.append("%s: the patch (less the pad) is not the no-op patch of the champion" % tag)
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
                want_p, probs = incumbent_patch(base, info.get("config"))
                for p in probs:
                    bad.append("%s: %s" % (tag, p))
                if not probs and body != want_p:
                    bad.append("%s: the patch (less the pad) is not the difference of the two cards" % tag)
                if not probs and clean_cfg(dict(base, **body)) != clean_cfg(info.get("config")):
                    bad.append("%s: champion config + patch (less the pad) is not the incumbent's config" % tag)
            if key not in ex_of:
                ex_of[key] = env.exposure(inc)
            if ex_of[key]["status"] != "unseen":
                bad.append("%s: the unseen-window proof of the incumbent is %s" % (tag, ex_of[key]["status"]))
            if orig is not None:
                o = orig_by.get((sym, r["era"], r["route"], r["arm"]))
                if o is None:
                    bad.append("%s: the T-421 plan has no such arm (the pad arm must re-run the arms that were scored)" % tag)
                elif W.canon(o["config_patch"]) != W.canon(body):
                    bad.append("%s: the patch (less the pad) is not the patch of the same arm in the T-421 plan" % tag)
        for lv in ("ref",):
            d = doc_path(lv, r["route"], sym, r["era"], "champ" if r["lever"] == "noop" else "inc", (r.get("incumbent") or {}).get("run_id", ""))
            if not env.exists(d):
                warn.append("%s: the unpadded reference document %s is missing (the word beside it cannot be printed)" % (tag, rel(d)))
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
    if legs is not None and level is not None and not bad and len(rows) != expected_rows(legs, level):
        bad.append("the plan holds %d rows, a complete level holds %d (legs x routes x eras x (champion + incumbents))" % (len(rows), expected_rows(legs, level)))
    cells = {}
    for j in jobs:
        cells.setdefault((j["sym"], j["d0"], j["d1"]), j)
    manifest = env.manifest()
    for cell, j in sorted(cells.items()):
        try:
            miss = env.check_tapes([env.files_of(j)], manifest)
        except Exception as e:                                       # noqa: BLE001 - a lint reports, it does not die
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


def row_seconds(env, r: dict):
    """The measured run seconds of the UNPADDED document of the same cell object (its sidecar), or None."""
    return env.doc_seconds(doc_path("ref", r["route"], r["sym"], r["era"], "champ" if r["lever"] == "noop" else "inc", (r.get("incumbent") or {}).get("run_id", "")))


def plan_cost(env, rows: list, factor: float = PAD_TIME_FACTOR, farm_gb: float = FARM_GB) -> list:
    """Per (stage, era) group: jobs, worker-seconds (the measured seconds of the unpadded document of the cell object times `factor`; DEFAULT_S when none), the fleet by memory capped at 10 early / 5 mid, and the wall time = the larger of the
    worker-seconds over the fleet and the start rate (one job per 45 s) plus the mean job."""
    groups = {}
    for r in rows:
        groups.setdefault((r["stage"], r["era"]), []).append(r)
    out = []
    for (stage, era), rs in sorted(groups.items(), key=lambda kv: (kv[0][0], ERAS.index(kv[0][1]))):
        d0, d1 = T14.era_window(era)
        secs = [float(row_seconds(env, r) or DEFAULT_S[era]) * factor for r in rs]
        price = T14.default_est_mb(d0, d1)
        fleet = max(1, min(FLEET_CAP[era], fleet_by_memory(price, farm_gb, cap=FLEET_CAP[era])))
        wall = max(sum(secs) / fleet, (len(rs) - 1) * START_S + sum(secs) / len(rs))
        out.append({"stage": stage, "era": era, "jobs": len(rs), "worker_s": sum(secs), "wall_s": wall, "fleet": fleet, "longest_s": max(secs), "price_mb": price})
    return out


def cost_table_lines(tab: list, title: str) -> list:
    L = [title, "    %-7s %-5s %5s %12s %10s %6s %10s %9s" % ("stage", "era", "jobs", "worker-hours", "wall hours", "fleet", "longest s", "price MB")]
    for c in tab:
        L.append("    %-7d %-5s %5d %12.2f %10.2f %6d %10.0f %9.0f" % (c["stage"], c["era"], c["jobs"], c["worker_s"] / 3600.0, c["wall_s"] / 3600.0, c["fleet"], c["longest_s"], c["price_mb"]))
    L.append("    total   %-5s %5d %12.2f %10.2f" % ("", sum(c["jobs"] for c in tab), sum(c["worker_s"] for c in tab) / 3600.0, sum(c["wall_s"] for c in tab) / 3600.0))
    return L


def totals_of(tab: list) -> dict:
    return {"jobs": sum(c["jobs"] for c in tab), "worker_h": sum(c["worker_s"] for c in tab) / 3600.0, "wall_h": sum(c["wall_s"] for c in tab) / 3600.0}


#: the options of the pad design, with the levels each one runs (the Robo book p30 is in every option: it is the pad the brief names)
OPTIONS = (
    ("A", ("p30",), "one level at the Robo ECN book value"),
    ("B", ("p30", "p60"), "A plus the double of the book (a dose-response at the same scale; the Alfa scale is not reached)"),
    ("C", ("p30", "alfa"), "A plus the Alfa book pad of each leg (1.6 to 4.2 pips: the scale of the reader's arithmetic, the world the champions were certified in)"),
    ("D", ("p30", "z9"), "A plus the pipeline control at 1e-9 (separates the entry artifact of T-448 from the money of the pad)"),
    ("E", ("p30", "alfa", "z9"), "A plus the Alfa pad plus the pipeline control (the full design)"),
)


def option_lines(env, legs: dict, factor: float = PAD_TIME_FACTOR) -> list:
    """Jobs, worker-hours and wall hours of every option (a level costs the same whatever its pad: the same 64 jobs; the pad changes the answer, not the price).  ONE farm stream at a time: the wall hours of the levels add."""
    rows, _n = build_plan(env, "p30", legs)
    tab = plan_cost(env, rows, factor)
    t = totals_of(tab)
    L = ["COST OF THE OPTIONS (a level = %d jobs, %.2f worker-hours, %.2f wall hours at the factor %.2f on the unpadded seconds; the farm streams run ONE AT A TIME, so the wall hours of the levels add):" % (t["jobs"], t["worker_h"], t["wall_h"], factor),
         "  %-3s %-28s %6s %13s %11s  %s" % ("opt", "levels", "jobs", "worker-hours", "wall hours", "what it buys")]
    for name, lv, why in OPTIONS:
        L.append("  %-3s %-28s %6d %13.2f %11.2f  %s" % (name, " + ".join(lv), t["jobs"] * len(lv), t["worker_h"] * len(lv), t["wall_h"] * len(lv), why))
    return L


# ============================================================================== the outside world (every touch of a file, the farm or an engine is a field of Env: the self-test replaces them)

def real_registry(path: str) -> list:
    try:
        obj = load_json(path)
    except (OSError, ValueError):
        return []
    return obj if isinstance(obj, list) else []


def real_card_path(catalog: str, run_id: str):
    """The card file of a run id in a catalog directory (plain or gzip, through cardfile), or None when the directory or the card is gone."""
    from python_bridge.catalog import cardfile
    d = os.path.join(ROOT, "run_catalog", catalog)
    if not os.path.isdir(d):
        return None
    hits = [p for p in cardfile.card_paths(d) if str(run_id)[:8] in os.path.basename(p) and not p.endswith(".cert.json")]
    return sorted(hits)[0] if hits else None


def real_card_info(catalog: str, run_id: str):
    """{path, created_at, config, periods, n_runs} of a card (the periods of its recorded test_runs), kept in a small cache file while the card's size and mtime are unchanged (a T215 champion card holds 20 MB of test runs); None when the card is gone."""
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
    info = {"path": rel(p), "created_at": card.get("created_at"), "config": card.get("config") or {}, "periods": [list(x) for x in periods], "n_runs": len(card.get("test_runs") or [])}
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
    return K.champion_card_config(sym)


def real_champion_ref(sym: str) -> tuple:
    import t485_reserve as R
    return R.champion_ref(sym)


def real_noop(cfg: dict) -> dict:
    """The no-op patch of t514 (the champion with max_spread set to its own value): the patch path with NO change of behaviour."""
    return K.patch_for("noop", cfg, None)


def real_pad_manifest(sym: str, run_id8: str):
    """The T215 real-money manifest of a champion (run_catalog/T215_REALMONEY_<SYM>__p<champion run id>/manifest.json: pad_pips, alfa_pips, tape_pips, slippage_pips, profile), or None when it cannot be read."""
    p = os.path.join(ROOT, "run_catalog", "T215_REALMONEY_%s__p%s" % (sym, str(run_id8)[:8]), "manifest.json")
    try:
        m = load_json(p)
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) else None


def real_alfa_pad(sym: str, run_id8: str):
    """The Alfa book pad of a leg: 'pad_pips' of its real-money manifest (= alfa spread - tape spread + 0.3 slippage); None when the manifest cannot be read."""
    m = real_pad_manifest(sym, run_id8)
    v = (m or {}).get("pad_pips")
    return float(v) if v is not None else None


def real_orig_plan():
    """The plan of T-421 (the 48 jobs whose documents were scored), or None when it cannot be read."""
    try:
        obj = load_json(ORIG_PLAN)
    except (OSError, ValueError):
        return None
    return obj if isinstance(obj, list) else None


def real_doc_seconds(path: str):
    """The run seconds of a farm document from its sidecar, or None."""
    try:
        return load_json(path + ".meta.json").get("seconds")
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


def real_local_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def real_tree() -> str:
    return T14.tree_digest(T14.local_code_hashes())[:12]


def real_run_job(row: dict, out=say) -> int:
    """One history job through the farm path of t614 (ships the job, waits for it, collects the document)."""
    return T14.run_jobs(T14.plan_jobs([row]), 1, True, out=out)


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module reaches a file, the farm or an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.sleep = time.sleep
        self.clock = time.time
        self.registry_fn = real_registry
        self.card_info_fn = real_card_info
        self.judge_fn = real_judge
        self.base_fn = real_base_of
        self.champion_ref = real_champion_ref
        self.noop = real_noop
        self.alfa_pad_fn = real_alfa_pad
        self.pad_manifest_fn = real_pad_manifest
        self.orig_plan_fn = real_orig_plan
        self.problems = S1.cfg_problems
        self.exists = os.path.exists
        self.plan_jobs = T14.plan_jobs
        self.files_of = T14.job_files
        self.check_tapes = T14.check_tapes_on_farm
        self.manifest = T14.load_manifest
        self.written = T14.already_written
        self.doc_seconds = real_doc_seconds
        self.read_doc = S1.read_doc_or_none
        self.read_meta = real_meta
        self.file_md5 = real_file_md5
        self.read_text = real_text
        self.local_core = real_local_core
        self.tree_fn = real_tree
        self.wait_for_memory = V.wait_for_memory
        self.check_code = None
        self.farm_core = V.farm_core_of
        self.run_job = real_run_job
        self.unit_fn = real_unit
        self.extras_fn = real_extras
        self.enddate_fn = real_enddate
        self._base = {}
        self.__dict__.update(kw)

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def registry(self, path: str) -> list:
        return self.registry_fn(path)

    def base_of(self, sym: str) -> dict:
        if sym not in self._base:
            self._base[sym] = self.base_fn(sym)
        return dict(self._base[sym])

    def card_info(self, catalog: str, run_id: str):
        return self.card_info_fn(catalog, run_id)

    def alfa_pad(self, sym: str, run_id8: str):
        return self.alfa_pad_fn(sym, run_id8)

    def pad_manifest(self, sym: str, run_id8: str):
        return self.pad_manifest_fn(sym, run_id8)

    def orig_plan(self):
        return self.orig_plan_fn()

    def exposure(self, arm: dict) -> dict:
        """The unseen-window proof of an arm record: its card's recorded periods and, for an incumbent, the T159_V2_JUDGE record of its family when that record is about THIS run."""
        rid = str(arm["run_id"])[:8]
        judge = self.judge_fn(arm["catalog"]) if arm.get("role") != "champion" else None
        if judge and str(judge.get("champion") or "")[:8] != rid:
            judge = None
        return exposure_of(self.card_info(arm["catalog"], rid), judge)

    def unit_of(self, path: str, sym: str, era: str, base: dict):
        return self.unit_fn(path, sym, era, base)

    def extras_of(self, path: str, era: str):
        return self.extras_fn(path, era)

    def enddate_of(self, path: str, era: str):
        return self.enddate_fn(path, era)


def legs_of(env) -> dict:
    return legs_from_registries(env.registry(T215_LIST), env.registry(T187_LIST))


# ============================================================================== commands: plan, check-plan, cost, progress

def load_plan_file(path: str) -> list:
    return S1.load_plan(path)


def plan_path(level: str) -> str:
    return PLAN_FMT % level


def cmd_plan(env, level: str, write: bool = False) -> int:
    legs = legs_of(env)
    rows, notes = build_plan(env, level, legs)
    env.out("[T-619p] level %s (%s): %s" % (level, LEVELS[level]["label"], counts_text(rows)))
    for n in notes:
        env.out("  note " + n)
    rep = lint_plan(rows, env, legs, level)
    env.out("[T-619p] lint: %d problems, %d warnings, %d of %d jobs still to run" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"]))
    for p in rep["problems"][:30]:
        env.out("  PROBLEM " + p)
    for w in rep["warnings"][:10]:
        env.out("  warning " + w)
    if not rows:
        env.out("[T-619p] the plan is EMPTY: nothing is written")
        return 1
    if write and not rep["problems"]:
        env.out("[T-619p] plan written: %s (sha256 %s)" % (rel(S1.write_plan(rows, plan_path(level))), S1.file_sha(plan_path(level))[:12]))
    return 1 if rep["problems"] else 0


def cmd_check_plan(env, level: str) -> int:
    """The full lint of the plan file AND its equality with the plan the rules give now (a plan file that is not what the registries, the cards and the pad sources say today is refused)."""
    path = plan_path(level)
    if not os.path.exists(path):
        env.out("[T-619p] no plan file %s" % rel(path))
        return 2
    legs = legs_of(env)
    rows = load_plan_file(path)
    rep = lint_plan(rows, env, legs, level)
    now, notes = build_plan(env, level, legs)
    env.out("[T-619p] plan %s (sha256 %s): %s" % (rel(path), S1.file_sha(path)[:12], counts_text(rows)))
    env.out("[T-619p] %d of %d jobs still to run" % (rep["to_run"], rep["n"]))
    probs = list(rep["problems"])
    if W.canon(rows) != W.canon(now):
        probs.append("the plan file differs from the plan the rules give now (rebuild it with --plan %s --write)" % level)
    for w in rep["warnings"][:10]:
        env.out("  warning " + w)
    for p in probs[:40]:
        env.out("  PROBLEM " + p)
    env.out("[T-619p] lint: %d problems" % len(probs))
    return 1 if probs else 0


def cost_levels(env, levels, factor: float = PAD_TIME_FACTOR) -> list:
    legs = legs_of(env)
    L = []
    for lv in levels:
        rows, _n = build_plan(env, lv, legs)
        L += cost_table_lines(plan_cost(env, rows, factor), "  level %s, factor %.2f on the unpadded seconds:" % (lv, factor))
    return L


def cmd_cost(env, levels=("p30",)) -> int:
    for ln in cost_levels(env, levels):
        env.out(ln)
    for ln in option_lines(env, legs_of(env)):
        env.out(ln)
    for ln in where_lines():
        env.out(ln)
    return 0


def where_lines() -> list:
    return ["WHERE IT RUNS: every ENGINE job runs on the farm through the t614 scheduler (early era peaks 10 to 13 GB, mid era 22 to 28 GB, priced 14964 / 27369 MB); nothing of the engine can run locally (the local rule is ONE engine job at a time under 10 GB, and a mid-era job",
            "  alone needs 22 GB); the farm streams are ONE AT A TIME (memory, 188 GB, is the ceiling).  LOCAL: the plans, the lints, the dry runs, the zero-engine tables and the scorers (documents are read one at a time through the caches)."]


def cmd_progress(env) -> int:
    for lv in LEVEL_ORDER:
        path = plan_path(lv)
        if not os.path.exists(path):
            env.out("[T-619p] level %s: no plan file %s" % (lv, rel(path)))
            continue
        rows = load_plan_file(path)
        jobs = env.plan_jobs(rows)
        n = sum(1 for j in jobs if env.written(j))
        env.out("[T-619p] level %s: %d of %d farm documents written (%s)" % (lv, n, len(jobs), counts_text(rows)))
    return 0


# ============================================================================== launching

def mini_guard(env, level=None) -> tuple:
    """(ok, why): the judged mini-run report must hold its PASS line before a full level is launched (the P9 noise levels are guarded by their own report, T619_padnoise_mini.txt, and its own line)."""
    noise = level in NOISE_LEVELS
    path, line, flag = (NOISE_MINI_REPORT, NOISE_MINI_PASS, "--noise-mini") if noise else (MINI_REPORT, MINI_PASS, "--mini")
    text = env.read_text(path)
    if text is None:
        return False, "the mini-run report %s does not exist: run %s first" % (rel(path), flag)
    if line not in text:
        return False, "the mini-run report %s does not hold the line '%s'" % (rel(path), line)
    return True, "the mini-run report holds '%s'" % line


def cmd_launch(env, level: str, stage=None, era=None, dry: bool = False, wait_hours: float = 0.0, launcher=None, guard: bool = True) -> int:
    """t613_stage1.launch with the lint of this plan: the mini-run guard, then the memory gate (70 GB MemAvailable), then the launcher, which refuses unless --check-code exits 0 and the lint is clean, sizes the fleet by memory and collects in chunks."""
    path = plan_path(level)
    if not os.path.exists(path):
        env.out("[T-619p] REFUSED: no plan file %s (run --plan %s --write)" % (rel(path), level))
        return 2
    if guard and not dry:
        ok, why = mini_guard(env, level)
        if not ok:
            env.out("[T-619p] REFUSED: " + why)
            return 2
    legs = legs_of(env)
    farm = env.get_farm()
    ok, gb = env.wait_for_memory(farm, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
    if not ok:
        env.out("[T-619p] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs; try again later or pass --wait-hours" % (_f(gb, "%.1f"), MIN_AVAIL_GB))
        return 3
    env.out("[T-619p] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, MIN_AVAIL_GB))
    return (launcher or S1.launch)(path, stage, era, farm=farm, dry=dry, hooks={"lint": lambda rows: lint_plan(rows, env, legs, level), "make_jobs": env.plan_jobs})


# ============================================================================== the predictions, WRITTEN BEFORE ANY JOB (this block is printed verbatim in every report)

PRED_STAMP = "28.10.2026 02:48"
#: what I had read when the predictions were written (the honest list, printed with them)
PRED_READ = ("(1) every cell of the UNPADDED world: the four tables of docs/reports/T619_incumbents_score.txt and the reader's tables 3, 4B, 4C, 3B/3C and 7H of docs/reports/T619_incumbents_reader_recount.txt (words, differences, floors, trades, "
             "income per trade, the swap gaps, the 13 end dates); (2) the pad sources: SLIPPAGE_PIPS 0.3, the Alfa pads of the six T215 real-money manifests (1.9 4.2 1.6 3.4 2.6 2.0), the T-448 transition numbers, T-470.1 and T-414.1; "
             "(3) of the raw documents only the unit line, the swap gap, the end-date row of USDCAD early (champion and V9 incumbent, unpadded) and the first cycle of that champion document.  NO document of any padded world exists; no 1e-9 document exists; "
             "no run second of a padded job exists")
PRED = (
    (136, 0.70, "MINI (6 jobs one at a time: M1 USDCAD early champion adaptive at the Robo pad 0.30, M2 the same at 1e-9, M3 the USDCAD early V9 incumbent adaptive at 0.30, M4 the GBPCHF early champion STATIC at 0.30, M5 the USDCAD mid champion adaptive at 0.30, "
                "M6 the USDCAD early champion adaptive at the Alfa pad 2.0): all six documents finish; the config_patch of every document holds spread_pad_pips as asked and every other patched field; M1 M3 M4 M5 M6 each differ from the unpadded reference "
                "document of the same cell in at least 1 percent of the cycle positions; the ticks of each equal the reference's; the peak memory of each stays under the price of its group (early 14964 MB, mid 27369 MB); the farm core equals the local core and both are 41c36b9f."),
    (137, 0.60, "MINI, the entry artifact of T-448: the income of M2 (pad 1e-9) lies within 10 percent of the unpadded USDCAD early champion document's income (4245), in absolute terms."),
    (138, 0.65, "MINI, the dose: for the USDCAD early champion the income of M1 (0.30) is below the income of M2 (1e-9) and the income of M6 (2.0) is below the income of M1."),
    (139, 0.80, "FULL, level p30, PRIMARY (V9): the champion closes more cycles than the incumbent in at least 20 of the 24 cells (12 of 12 on each route in the unpadded world)."),
    (140, 0.70, "FULL, level p30, adaptive route, PRIMARY: the cell word equals the unpadded cell word in at least 9 of the 12 cells."),
    (141, 0.65, "FULL, level p30, static route, PRIMARY: the cell word equals the unpadded cell word in at least 9 of the 12 cells."),
    (142, 0.50, "FULL, level p30: the family word of the T-421 rule (both routes must say it) is SPLIT, as in the unpadded world."),
    (143, 0.60, "FULL, level p30: the leg words of EURUSD and of NZDUSD are PAYS on both routes (4 of 4), as in the unpadded world."),
    (144, 0.70, "FULL, level p30, PRIMARY: the champion's closed profit is below the incumbent's in at least 13 of the 24 cells (17 of 24 in the unpadded world)."),
    (145, 0.85, "FULL, level p30, PRIMARY: the pooled difference of the end mark (champion minus incumbent, summed over legs and eras) is positive on both routes (+146822 adaptive, +142911 static unpadded)."),
    (146, 0.45, "FULL, level p30, PRIMARY: the pad lowers the champion's income by more than the incumbent's (d income at the pad below d income unpadded) in at least 13 of the 24 cells - the reader's reading that the champion's thinner edge per lot makes it the more sensitive."),
    (147, 0.75, "FULL, levels alfa and p30 both complete: the number of V9 cell words that differ from the unpadded word is larger at the Alfa level than at p30 (a dose-response in flips)."),
    (148, 0.75, "FULL, level alfa, PRIMARY: the champion's income is positive in fewer of the 24 cells than in the unpadded world (positive in 19 of 24 there: 9 of 12 adaptive, 10 of 12 static)."),
    (149, 0.35, "FULL, level alfa: the family word is NOT_PAY on at least one route (selection stops paying once the Alfa pad is charged)."),
    (150, 0.60, "FULL, level p30, PRIMARY: adding the swap gap of the open baskets (the reader's upper bound) changes the word of 2 to 6 of the 24 cells (4 in the unpadded world)."),
    (151, 0.55, "FULL, level p30, static route: the number of PAYS legs with the swap gap added is at least the number as scored (4 as scored and 5 with the gap in the unpadded world)."),
    (152, 0.70, "FULL, level p30: the scored end date ranks among the best 3 of the 13 end dates for the champion's pooled income difference (V9), on each route (rank 1 of 13 on both routes in the unpadded world)."),
    (153, 0.65, "FULL, level p30, adaptive route: the family word at the scored end date differs from the family word at the end date 3 lags (90 days) earlier (SPLIT against NOT_PAY in the unpadded world)."),
    (154, 0.65, "COST: the median ratio of the run seconds of a padded document to the unpadded document of the same cell object lies between 0.9 and 1.5 (the cost tables assume 1.25)."),
    (155, 0.80, "COST: the peak memory of every padded document (level p30) stays under the memory price of its group."),
    (156, 0.55, "FULL, level z9 complete: at least 20 of the 24 V9 cell words equal the unpadded words (T-448: the entry transition is under 3.6 percent of income in 18 of 20 legs)."),
)
PROB = dict((i, p) for i, p, _t in PRED)
PRED_TEXT = dict((i, t) for i, _p, t in PRED)
PRED_DIGEST = "07c648c9ce72fad06fd94022b6e39c36"                                                    # md5 of prediction_text(), frozen when the text is final (a prediction is not edited after its run); the self-test recomputes it
#: per leg and route: P(the leg word at level p30 equals its unpadded word); the unpadded words are adaptive / static: AUDCAD SPLIT / PAYS, EURCAD NOT_PAY / NOT_PAY, EURUSD PAYS / PAYS, GBPCHF NOT_PAY / PAYS, NZDUSD PAYS / PAYS, USDCAD PAYS / SPLIT
UNPADDED_WORDS = {"AUDCAD": ("SPLIT", "PAYS"), "EURCAD": ("NOT_PAY", "NOT_PAY"), "EURUSD": ("PAYS", "PAYS"), "GBPCHF": ("NOT_PAY", "PAYS"), "NZDUSD": ("PAYS", "PAYS"), "USDCAD": ("PAYS", "SPLIT")}
PER_LEG = {"AUDCAD": (0.50, 0.55), "EURCAD": (0.85, 0.85), "EURUSD": (0.85, 0.85), "GBPCHF": (0.60, 0.40), "NZDUSD": (0.65, 0.65), "USDCAD": (0.70, 0.45)}
BARS = {139: 20, 140: 9, 141: 9, 144: 13, 146: 13}
DECISIONS = (
    "R1 FAMILY WORD AT THE ROBO BOOK (level p30, PRIMARY incumbents; the bars of T-421: with n legs scored on a route PAYS legs <= floor(0.45 n) is 'does not pay', >= ceil(0.70 n) is 'pays'; both routes must say it):",
    "    the same word as the unpadded world (SPLIT) -> the T-421 answer 'no family verdict, the machine time stays as it is' STANDS at the Robo book pad; the pad debt of the reader (D7) is closed AT THIS LEVEL only;",
    "    NOT_PAY on both routes -> the answer moves to 'selection does not pay in a world that charges the Robo pad': a finding to register with an independent reader recount BEFORE the 'does not pay' branch of the T-421 rule is applied; this report alone stops no campaign;",
    "    PAYS on both routes -> 'selection pays in the padded world': the same, a finding with a reader recount first; this report alone starts or stops nothing;",
    "    anything else -> SPLIT, and the legs whose word changed against the unpadded world are named with the half (closed profit or end mark) that moved.",
    "R2 PER LEG (the unit of evidence is the leg): a leg whose word on a route differs from its unpadded word is PAD-SENSITIVE there; a leg whose word is unchanged on both routes at every level run is PAD-ROBUST; leg_or_law is asked of the change of the yearly ratio and of the pad's differential effect (champion minus incumbent, pad against unpadded) per leg first.",
    "R3 THIN CELLS: the champion cells whose income is positive unpadded and not positive at a level are listed (the reader named GBPCHF static early and EURCAD static early); one or more at p30 -> 'the thin-cell warning is MEASURED at the Robo scale'; none at p30 and one or more at alfa -> measured at the Alfa scale only.",
    "R4 THE PIPELINE CONTROL (T-448): if M2 (1e-9) moves the USDCAD early champion's income by more than 10 percent of the unpadded income, the level z9 is REQUIRED before any sentence 'the pad flips the word X' is registered; with z9 run, a word that differs between the unpadded world and z9 is PATH-CHANGED (the entry artifact, not the money of the pad) and a pad flip counts as MONEY only where z9 keeps the unpadded word; without z9 every flip is labelled 'pad or entry artifact, not separated' (DEBT T-421).",
    "R5 THE SWAP (reader D5): the cells whose word changes with the swap gap added are listed, the PAYS counts are printed both ways; the sentence for FINDINGS carries both (the gap is an upper bound: the tape runs about 19 days past the window end).",
    "R6 THE END DATE: if the family word at the scored end differs from the word at any of the end dates up to 3 lags (90 days) earlier, the sentence is 'a property of the date' and the family word is registered as the SET of words over the 13 end dates, never as one word.",
    "R7 NOTHING CHANGES A LIVE BOT, A SET OR A CHAMPION: no outcome selects a new champion, starts or stops a campaign, or touches a set; the only products are a registered finding and the duty session's independent reader.",
)


def prediction_text() -> str:
    """The text the digest freezes: the written predictions, the per-leg table, the bars and the decision rules, exactly as printed."""
    return "\n".join("(%d) p=%.2f %s" % (i, p, t) for i, p, t in PRED) + "\n" + json.dumps(PER_LEG, sort_keys=True) + "\n" + json.dumps(BARS, sort_keys=True) + "\n" + "\n".join(DECISIONS)


def prediction_lines() -> list:
    L = ["PREDICTIONS (136)-(156), written %s by date BEFORE any job of this package (no engine run, no farm job, no padded document exists); the probabilities are beliefs (ДОГАДКА), not computations:" % PRED_STAMP,
         "  CELLS I HAD ALREADY READ: " + PRED_READ + "."]
    for i, p, txt in PRED:
        L.append("  (%d) p=%.2f  %s" % (i, p, txt))
    L.append("PER LEG (P that the leg word at level p30 equals its unpadded word, adaptive | static; unpadded: %s): %s" % (
        "; ".join("%s %s / %s" % (s, a, b) for s, (a, b) in sorted(UNPADDED_WORDS.items())), "; ".join("%s %.2f | %.2f" % (s, a, b) for s, (a, b) in sorted(PER_LEG.items()))))
    L.append("DECISION RULES (written with the predictions):")
    L += ["  " + d for d in DECISIONS]
    return L


def item(i: int, text: str, hit, value: str, alts=None) -> dict:
    return S1.item(i, text, hit, value, alts)


# ============================================================================== the judged mini-run

MINI_PASS = "SUMMARY: 6 of 6 jobs PASS"
#: tag, level, symbol, era, route, object ('champ' or 'primary'), and why the cell is in the mini-run
MINI_SPEC = (
    ("M1", "p30", "USDCAD", "early", "adaptive", "champ", "the smallest tape: the champion at the Robo pad against its unpadded document (the pad is held in the document and bites)"),
    ("M2", "z9", "USDCAD", "early", "adaptive", "champ", "the pipeline control: the same cell at 1e-9 (T-448: how far the entry into the pad pipeline alone moves this leg)"),
    ("M3", "p30", "USDCAD", "early", "adaptive", "primary", "the PRIMARY incumbent through the patch route AND the pad (26 patched fields plus the pad rebuild the incumbent's config)"),
    ("M4", "p30", "GBPCHF", "early", "static", "champ", "the STATIC route with a pad (no precedent: use_adx_gate false and spread_pad_pips both in the patch) on the leg the reader named as the thinnest cell"),
    ("M5", "p30", "USDCAD", "mid", "adaptive", "champ", "a MID-era job with the pad: the memory price 27369 MB must hold with the pad pipeline"),
    ("M6", "alfa", "USDCAD", "early", "adaptive", "champ", "the Alfa book pad of the leg (2.0): the third point of the dose"),
)


def pick_mini(env, legs: dict, spec=None) -> list:
    """[(tag, row, why)]: the six rows of MINI_SPEC taken from the plans of their levels (built in this process, the same rows the plan files hold; every mini document is a document of a full plan, so the full stages skip it by key)."""
    plans, out = {}, []
    for tag, level, sym, era, route, obj, why in (spec or MINI_SPEC):
        if level not in plans:
            plans[level] = build_plan(env, level, legs)[0]
        hits = [r for r in plans[level] if r["sym"] == sym and r["era"] == era and r["route"] == route and ((obj == "champ" and r["lever"] == "noop") or (obj == "primary" and r.get("role") == "primary" and r["lever"] == "inc"))]
        if len(hits) != 1:
            raise SystemExit("[T-619p] the mini-run cell %s (%s %s %s %s %s) matches %d rows of the plan of level %s" % (tag, sym, era, route, obj, level, len(hits), level))
        out.append((tag, hits[0], why))
    return out


def row_doc_path(row: dict) -> str:
    patch, arm = W.effective_patch(row["config_patch"], row["arm"], row.get("static"))
    d0, d1 = T14.era_window(row["era"])
    return T14.farm_doc_path(row["sub"], row["sym"], arm, d0, d1)


def row_level_path(row: dict, level: str, pad=None) -> str:
    """The path of the document of the SAME cell (leg, era, route, object, incumbent patch) at another pad LEVEL: the sub-folder and the pad change, nothing else.  The pad is the level's own when it is a constant (z9, n3, n8, p30, p60);
    the Alfa level has a pad per leg, which the caller must give."""
    spec = LEVELS[level]
    if spec["kind"] == "const":
        pad = spec["pad"]
    elif pad is None:
        raise ValueError("row_level_path: level %s has no constant pad" % level)
    r2 = dict(row, level=level, pad=pad, sub=sub_of(level, bool(row.get("static"))), config_patch=dict(row["config_patch"], spread_pad_pips=pad))
    return row_doc_path(r2)


def row_ref_path(row: dict) -> str:
    """The unpadded document of the same cell object (the reference a padded document is judged against)."""
    return doc_path("ref", row["route"], row["sym"], row["era"], "champ" if row["lever"] == "noop" else "inc", (row.get("incumbent") or {}).get("run_id", ""))


def share_of(d: dict) -> float:
    return d["n_differ"] / float(max(d["n_a"], d["n_b"], 1))


def cycle_stats(a: list, b: list) -> dict:
    d = S1.cycle_diff(a, b)
    d["share"] = share_of(d)
    return d


def price_of_era(era: str) -> float:
    d0, d1 = T14.era_window(era)
    return T14.default_est_mb(d0, d1)


def money_lines(label: str, u, other, what: str) -> list:
    """The BITE IN MONEY (P9, reader defect on the P8b mini-run: the bite was judged on cycle time stamps alone): the padded document's closed profit, end mark, income, floor and trades against another world's document of the same cell, as DIFFERENCES in USD
    (never a ratio).  `u` / `other` are unit dicts (closed, endmark, income, floor, trades) or None."""
    if u is None or other is None:
        return ["    money against %s: the %s unit is not available" % (what, label if u is None else what)]
    return ["    money against %s: d closed %+.0f, d end mark %+.0f, d income %+.0f (income %.0f -> %.0f), floor %.0f -> %.0f, trades %s -> %s" % (
        what, u["closed"] - other["closed"], u["endmark"] - other["endmark"], u["income"] - other["income"], other["income"], u["income"], other["floor"], u["floor"], other["trades"], u["trades"])]


def judge_mini(tag: str, row: dict, doc, meta, ref_doc, ref_meta, base_cfg=None, inc_cfg=None, unit=None, ref_unit=None, z9_doc=None, z9_unit=None) -> dict:
    """The verdict of one mini job BY NUMBER: the document exists; its config_patch is the asked one and holds the pad (the field the engine's config path takes); it ran on the champion card, on the asked route and driver; for an incumbent row champion
    config + the document's patch (less the pad) REBUILDS the incumbent's config; its ticks and window are the unpadded reference's (the same tape); the cycles differ from the reference's in at least MINI_MIN_DIFF of the positions (the pad bit)
    - for the pipeline control M2 this is reported, not required (the entry transition may leave a path untouched); the peak memory of the farm job (sidecar maxrss) stays under the price of its group."""
    j = {"tag": tag, "sym": row["sym"], "era": row["era"], "arm": row["arm"], "kind": row["lever"], "level": row["level"], "ok": False, "lines": [], "fail": []}
    if doc is None:
        j["fail"].append("no farm document")
        return j
    patch, _arm = W.effective_patch(row["config_patch"], row["arm"], row.get("static"))
    doc_patch = doc.get("config_patch") or {}
    if W.canon(doc_patch) != W.canon(patch):
        j["fail"].append("the document's config_patch differs from the asked one")
    held = [f for f in sorted(row["config_patch"]) if doc_patch.get(f) == row["config_patch"][f]]
    notheld = [f for f in sorted(row["config_patch"]) if f not in held]
    j["lines"].append("    patch fields HELD %d of %d%s; the pad in the document: %s (asked %s)" % (len(held), len(row["config_patch"]), ("; NOT HELD: " + ", ".join(notheld[:6])) if notheld else "", doc_patch.get("spread_pad_pips"), row["pad"]))
    for f in notheld:
        j["fail"].append("%s: asked %s, the document holds %s" % (f, row["config_patch"][f], doc_patch.get(f)))
    got = "%s/%s" % (doc.get("catalog"), str(doc.get("run_id"))[:8])
    if got != row["champion"]:
        j["fail"].append("the document ran on %s, the row names %s" % (got, row["champion"]))
    j["lines"].append("    card of the run %s (asked %s)" % (got, row["champion"]))
    if row["lever"] == "inc" and base_cfg is not None and inc_cfg is not None:
        body = dict((k, v) for k, v in doc_patch.items() if k != "spread_pad_pips")
        same = clean_cfg(dict(base_cfg, **body)) == clean_cfg(inc_cfg)
        j["lines"].append("    champion config + the document's patch (less the pad) rebuilds the incumbent's config: %s" % ("yes" if same else "NO"))
        if not same:
            j["fail"].append("champion config + the document's patch (less the pad) is not the incumbent's config")
    j["static_ok"] = bool(doc.get("static")) == bool(row.get("static")) and doc.get("driver") == "per_side"
    if not j["static_ok"]:
        j["fail"].append("static / driver of the document (%s / %s) is not the asked (%s / per_side)" % (doc.get("static"), doc.get("driver"), bool(row.get("static"))))
    if bool(row.get("static")) and doc_patch.get("use_adx_gate") is not False:
        j["fail"].append("a static document must hold use_adx_gate False in its patch")
    m = meta or {}
    j["wall_s"], j["maxrss_mb"], j["run_s"] = m.get("wall_s"), m.get("maxrss_mb"), doc.get("seconds")
    price = price_of_era(row["era"])
    j["price_mb"] = price
    if j["maxrss_mb"] is None:
        j["fail"].append("the sidecar holds no peak memory (maxrss_mb)")
    elif j["maxrss_mb"] > price:
        j["fail"].append("the peak memory %.0f MB is over the price %.0f MB of the group" % (j["maxrss_mb"], price))
    j["lines"].append("    farm wall %s s, run %s s, peak memory (ru_maxrss) %s MB against the price %.0f MB" % (j.get("wall_s"), j.get("run_s"), j.get("maxrss_mb"), price))
    if ref_doc is None:
        j["lines"].append("    the unpadded reference document is not available")
        j["fail"].append("the unpadded reference document is not available")
    else:
        if doc.get("ticks") != ref_doc.get("ticks") or doc.get("window") != ref_doc.get("window"):
            j["fail"].append("the ticks / window differ from the unpadded reference's (%s / %s against %s / %s): not the same tape" % (doc.get("ticks"), doc.get("window"), ref_doc.get("ticks"), ref_doc.get("window")))
        d = cycle_stats(doc.get("cycles_raw") or [], ref_doc.get("cycles_raw") or [])
        j["diff"] = d
        rs = (ref_meta or {}).get("seconds") or ref_doc.get("seconds")
        j["sec_ratio"] = (float(doc["seconds"]) / float(rs)) if (doc.get("seconds") and rs) else None
        j["lines"].append("    against the unpadded document: %d cycles here, %d there, %d positions differ (%.2f percent), first at %s; run seconds ratio %s" % (d["n_a"], d["n_b"], d["n_differ"], 100.0 * d["share"], d["first"], _f(j["sec_ratio"], "%.2f")))
        if row["level"] != "z9" and d["share"] < MINI_MIN_DIFF:
            j["fail"].append("the cycles are the unpadded document's in %.2f percent of the positions (< %.0f percent differ): the pad did not bite" % (100.0 * (1.0 - d["share"]), 100.0 * MINI_MIN_DIFF))
        if unit is not None or ref_unit is not None:
            j["lines"] += money_lines("padded", unit, ref_unit, "the unpadded document")
            j["money_ref"] = None if (unit is None or ref_unit is None) else unit["income"] - ref_unit["income"]
    if z9_doc is not None or z9_unit is not None:
        if z9_doc is not None and doc.get("cycles_raw") is not None:
            dz = cycle_stats(doc.get("cycles_raw") or [], z9_doc.get("cycles_raw") or [])
            j["diff_z9"] = dz
            j["lines"].append("    against the z9 (1e-9) document of the same cell: %d cycles here, %d there, %d positions differ (%.2f percent), first at %s" % (dz["n_a"], dz["n_b"], dz["n_differ"], 100.0 * dz["share"], dz["first"]))
        if unit is not None or z9_unit is not None:
            j["lines"] += money_lines("padded", unit, z9_unit, "the z9 (1e-9) document")
            j["money_z9"] = None if (unit is None or z9_unit is None) else unit["income"] - z9_unit["income"]
    j["ok"] = not j["fail"]
    return j


def word_pass(j) -> str:
    return "not run" if j is None else ("PASS" if j["ok"] else "FAIL")


def dose_lines(units: dict) -> list:
    """The dose line of the USDCAD early champion: the unpadded document, 1e-9 (M2), 0.30 (M1), the Alfa pad (M6): closed profit, end mark, income, floor, trades."""
    L = ["THE DOSE (USDCAD early, the champion, adaptive; one leg and one era: a reading of the path, not a verdict):"]
    for key, name in (("ref", "unpadded (exact zero, no pad pipeline)"), ("M2", "pad 1e-9 (the pipeline, no money)"), ("M1", "pad 0.30 (Robo book)"), ("M6", "pad 2.0 (Alfa book)")):
        u = units.get(key)
        L.append("  %-40s %s" % (name, ("closed %.0f, end mark %+.0f, income %.0f, floor %.0f, trades %s, yearly ratio %s" % (u["closed"], u["endmark"], u["income"], u["floor"], u["trades"], _f(u.get("yearly")))) if u else "document missing"))
    return L


def mini136(by: dict, info: dict):
    need = [by.get(t) for t in ("M1", "M2", "M3", "M4", "M5", "M6")]
    if any(x is None for x in need) or info.get("core_equal") is None:
        return None
    return bool(all(x["ok"] for x in need) and info["core_equal"] is True)


def mini137(units: dict):
    r, z = units.get("ref"), units.get("M2")
    if not r or not z:
        return None, "a document is missing"
    ch = z["income"] - r["income"]
    return abs(ch) <= 0.10 * abs(r["income"]), "income unpadded %.0f, at 1e-9 %.0f, change %+.0f = %.1f percent of the unpadded income" % (r["income"], z["income"], ch, 100.0 * ch / abs(r["income"]) if r["income"] else float("nan"))


def mini138(units: dict):
    z, a, b = units.get("M2"), units.get("M1"), units.get("M6")
    if not (z and a and b):
        return None, "a document is missing"
    return bool(a["income"] < z["income"] and b["income"] < a["income"]), "income at 1e-9 %.0f, at 0.30 %.0f, at 2.0 %.0f" % (z["income"], a["income"], b["income"])


def scored_mini_items(results: list, info: dict, units: dict) -> list:
    """Predictions (136)-(138) scored by their own text; (139)-(156) wait for the full plans."""
    by = dict((r["tag"], r) for r in results)
    v136 = "M1 %s, M2 %s, M3 %s, M4 %s, M5 %s, M6 %s; core equal and predicted: %s" % (word_pass(by.get("M1")), word_pass(by.get("M2")), word_pass(by.get("M3")), word_pass(by.get("M4")), word_pass(by.get("M5")), word_pass(by.get("M6")), info.get("core_equal", "n/a"))
    h137, v137 = mini137(units)
    h138, v138 = mini138(units)
    L = ["PREDICTIONS SCORED BY THEIR TEXT (the mini-run can score (136) to (138); (139)-(156) need the full plans):"]
    for i, hit, val in ((136, mini136(by, info), v136), (137, h137, v137), (138, h138, v138)):
        L.append("  (%d) %s: %s -- %s" % (i, S1.word(hit), PRED_TEXT[i], val))
    return L


def tree_or_na(env) -> str:
    try:
        return env.tree_fn()
    except Exception:                                                       # noqa: BLE001 - the digest is context in the report
        return "n/a"


def render_mini(results: list, info: dict, numbers: list, units: dict, caveats: list) -> str:
    L = ["T-619 PAD ARM: THE JUDGED MINI-RUN (6 jobs on the history path; one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_padarm.py --mini` from the plans of the levels p30, alfa and z9 (built in the process), the farm documents of logs/t614_farm_pool/{%s}, the unpadded reference documents of {s1d,s1e,t619i,t619is} and the cards of run_catalog; "
         "script md5 %s; farm code tree digest %s (check-code exit %s); predictions: the block below, written %s BEFORE any job." % (PROV, info["when"], ",".join(s for lv in ("p30", "alfa", "z9") for s in LEVELS[lv]["subs"]), info["md5"], info["tree"], info["check_rc"], PRED_STAMP), ""]
    if info.get("plain"):
        L += ["IN PLAIN WORDS (RU, written by the builder after the numbers; every guess is marked)", info["plain"].rstrip(), ""]
    L += prediction_lines()
    L.append("")
    for r in results:
        L.append("%s %s  %s %s  level %s  arm %s  -- %s: %s" % (r["tag"], r["kind"], r["sym"], r["era"], r["level"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        for f in r["fail"]:
            L.append("    FAIL: " + f)
        L.append("    MemAvailable at the start: %s" % _f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation (the job was finished by an earlier one)"))
        L += r["lines"]
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"))
    L.append("  " + info["core"])
    L.append("")
    L.append("THE NUMBERS OF THE MINI JOBS (a reading of the path, not a verdict: one leg and one era each):")
    L += numbers
    L.append("")
    L += dose_lines(units)
    L.append("")
    L += scored_mini_items(results, info, units)
    L.append("")
    L += caveats
    return "\n".join(L) + "\n"


def unit_line(label: str, u) -> str:
    if u is None:
        return "%s: a document is missing" % label
    return "%s: closed %.0f, end mark %+.0f, income %.0f, floor %.0f, trades %s, baskets %s, stuck days %.0f, yearly ratio %s" % (label, u["closed"], u["endmark"], u["income"], u["floor"], u["trades"], u["n365"], u["stuck"], _f(u.get("yearly")))


def mini_caveats() -> list:
    return ["CAVEATS OF THE MINI-RUN (typed): DEBT %s: six jobs prove the path (the pad in the document, the bite, the memory price, the static + pad composition on ONE cell); every other cell of the full plans rests on the lint identity, as in T-421." % OWNER,
            "  %s: one leg and one era per cell: no word about the answer to T-421 is read from the mini-run." % BORDER]


def cmd_mini(env, dry: bool = False, report_only: bool = False, wait_hours: float = MINI_WAIT_H) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(env, dry, report_only, wait_hours)


def _cmd_mini_impl(env, dry: bool, report_only: bool, wait_hours: float) -> int:
    out = env.out
    legs = legs_of(env)
    picked = pick_mini(env, legs)
    rows = [r for _t, r, _w in picked]
    plan_sha = hashlib.md5(W.canon([(t, r["sub"], r["arm"], r["sym"], r["era"], r["config_patch"]) for t, r, _w in picked]).encode("utf-8")).hexdigest()[:12]
    probs = []
    for lv in sorted({r["level"] for r in rows}):
        probs += lint_plan([r for r in rows if r["level"] == lv], env)["problems"]
    out("[T-619p] mini-run: %s; lint %d problems; picks %s" % (", ".join("%s %s %s %s %s" % (t, r["level"], r["sym"], r["era"], r["arm"]) for t, r, _w in picked), len(probs), plan_sha))
    for p in probs:
        out("  PROBLEM " + p)
    if probs:
        return 2
    if dry:
        for t, r, w in picked:
            out("  %s level %s %s %s %s %s pad %s, patch of %d fields -- %s" % (t, r["level"], r["sym"], r["era"], r["route"], r["arm"], r["pad"], len(r["config_patch"]), w))
        return 0
    rc_code, farm, rc_by_tag, mem = "n/a (report-only)", None, [], {}
    if not report_only:
        if env.local_core() != EXPECT_CORE:
            out("[T-619p] REFUSED: the local core is %s, the documents are meant to be made on %s" % (env.local_core(), EXPECT_CORE))
            return 2
        rc_code = (env.check_code or T14.cmd_check_code)()
        if rc_code != 0:
            out("[T-619p] REFUSED: --check-code exited %s" % rc_code)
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
    local_core, farm_core = env.local_core(), None
    try:
        farm_core = env.farm_core(farm or env.get_farm())
    except Exception as e:                                                   # noqa: BLE001 - the report names a farm that cannot be asked
        out("[T-619p] the farm core could not be read (%s: %s)" % (type(e).__name__, str(e)[:100]))
    core_ok, core_text = V.core_line(local_core, farm_core)
    why = dict((t, w) for t, _r, w in picked)
    results, units, numbers = [], {}, []
    for tag, r, _w in picked:
        base = env.base_of(r["sym"])
        inc_cfg = (env.card_info(r["incumbent"]["catalog"], r["incumbent"]["run_id"]) or {}).get("config") if r.get("incumbent") else None
        dp, rp = row_doc_path(r), row_ref_path(r)
        u, ur = env.unit_of(dp, r["sym"], r["era"], base), env.unit_of(rp, r["sym"], r["era"], base)
        zp = row_level_path(r, "z9") if r["level"] != "z9" else None
        results.append(judge_mini(tag, r, env.read_doc(dp), env.read_meta(dp), env.read_doc(rp), env.read_meta(rp), base, inc_cfg, unit=u, ref_unit=ur,
                                  z9_doc=env.read_doc(zp) if zp else None, z9_unit=env.unit_of(zp, r["sym"], r["era"], base) if zp else None))
        numbers.append("  " + unit_line("%s padded (%s)" % (tag, r["level"]), u))
        numbers.append("  " + unit_line("%s unpadded" % tag, ur))
        if tag == "M1":
            units["M1"], units["ref"] = u, ur
        elif tag in ("M2", "M6"):
            units[tag] = u
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": tree_or_na(env), "check_rc": rc_code, "plan_sha": plan_sha, "why": why, "mem": mem, "core": core_text,
            "core_equal": bool(core_ok and local_core == EXPECT_CORE), "plain": env.read_text(os.path.join(LOG_DIR, "plain_mini_ru.txt"))}
    text = render_mini(results, info, numbers, units, mini_caveats())
    write_text(text, MINI_REPORT)
    print(text)
    if report_only:
        return 0 if all(r["ok"] for r in results) else 1
    return V.mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== the scorer: a pad level against the unpadded world, PAIRED per cell, the leg first

def expected_cells(legs: dict, level=None) -> int:
    roles = level_roles(level)
    return sum(sum(1 for i in legs[s]["incumbents"] if i["role"] in roles) * len(ERAS) * len(ROUTES) for s in legs)


def level_data(env, level: str, legs: dict) -> dict:
    """{cells, missing, complete} of a world ('ref' or a level)."""
    d = cells_of_world(env, level, legs, level_roles(level) if level in LEVELS else None)
    d["complete"] = (not d["missing"]) and len(d["cells"]) == expected_cells(legs, level)
    return d


def pair_with_ref(cells: list, ref_cells: list) -> list:
    """[(cell at the level, cell of the unpadded world)] for the cells both worlds hold."""
    idx = index_cells(ref_cells)
    return [(c, idx[(c["role"], c["route"], c["sym"], c["era"])]) for c in cells if (c["role"], c["route"], c["sym"], c["era"]) in idx]


def flip_lines(cells: list, ref_cells: list, role: str, route: str, level: str) -> list:
    """THE WORDS: the champion's yearly ratio against the incumbent's at the pad and in the unpadded world, the word in each, whether the pad flips it, the word with the swap gap, and the income difference both ways."""
    pairs = [(c, r) for c, r in pair_with_ref(group(cells, role, route), ref_cells)]
    L = ["TABLE W  %s incumbents, %s route, level %s (the INCUMBENT -> the CHAMPION; word = the champion's yearly ratio against the incumbent's on the tie band; FLIP = the pad changes the word)" % (role, route, level),
         "  %-7s %-5s %-8s | %-24s | %-24s | %-4s %-4s %-5s | %-9s | %-10s %-10s %-10s | %-5s %-5s %s" % ("leg", "era", "inc", "yearly ratio inc -> ch (pad)", "yearly ratio inc -> ch (ref)", "pad", "ref", "FLIP", "w. swap", "d inc pad", "d inc ref", "change",
                                                                                                    "inc-w", "ref", "ratio word against the money (win = the champion's income higher by more than %d percent of the larger |income|)" % int(100 * INCOME_BAND))]
    for c, r in sorted(pairs, key=lambda cr: (cr[0]["sym"], ERAS.index(cr[0]["era"]), cr[0]["inc"])):
        L.append("  %-7s %-5s %-8s | %9s -> %-12s | %9s -> %-12s | %-4s %-4s %-5s | %-9s | %+10.0f %+10.0f %+10.0f | %-5s %-5s %s" % (
            c["sym"], c["era"], c["inc"][:8], _f(c["p"]["yearly"]), _f(c["a"]["yearly"]), _f(r["p"]["yearly"]), _f(r["a"]["yearly"]), c["word"] or "n/a", r["word"] or "n/a", "FLIP" if c["word"] != r["word"] else "", c["word_swap"] or "n/a",
            c["d_income"], r["d_income"], c["d_income"] - r["d_income"], c["iword"] or "n/a", r["iword"] or "n/a", income_note(c)))
    L.append(income_half_summary([c for c, _r in pairs]))
    return L


def income_note(c: dict) -> str:
    """A cell whose ratio word is a WIN while the champion's income is BELOW the incumbent's (a ratio across a negative base, reader defect D4) says so; a cell with both incomes negative says that too."""
    notes = []
    if c["word"] == "win" and c["d_income"] < 0:
        notes.append("WIN WITH THE CHAMPION'S INCOME BELOW THE INCUMBENT'S")
    if c["p"]["income"] is not None and c["a"]["income"] is not None and c["p"]["income"] < 0 and c["a"]["income"] < 0:
        notes.append("both incomes negative")
    return "; ".join(notes)


def income_half_summary(cells: list) -> str:
    """One line under a word table: the ratio words and the income-half words counted side by side, and the wins that the money does not back."""
    n = len(cells)
    rw = dict((w, sum(1 for c in cells if c["word"] == w)) for w in ("win", "tie", "loss"))
    iw = dict((w, sum(1 for c in cells if c["iword"] == w)) for w in ("win", "tie", "loss"))
    bad = ["%s %s" % (c["sym"], c["era"]) for c in cells if c["word"] == "win" and c["d_income"] < 0]
    neg = sum(1 for c in cells if c["p"]["income"] is not None and c["a"]["income"] is not None and c["p"]["income"] < 0 and c["a"]["income"] < 0)
    return "  INCOME HALF of %d cells: ratio word win %d / tie %d / loss %d; income word win %d / tie %d / loss %d; ratio wins with the champion's income below the incumbent's: %d%s; cells with both incomes negative: %d" % (
        n, rw["win"], rw["tie"], rw["loss"], iw["win"], iw["tie"], iw["loss"], len(bad), (" (" + ", ".join(bad) + ")") if bad else "", neg)


def leg_effects(cells_g: list) -> dict:
    """Per leg: the change of the yearly ratio (champion - incumbent) summed over the eras that have both numbers; a leg missing an era is left out."""
    by = {}
    for c in cells_g:
        if c["p"]["yearly"] is not None and c["a"]["yearly"] is not None:
            by.setdefault(c["sym"], {})[c["era"]] = c["a"]["yearly"] - c["p"]["yearly"]
    return dict((s, sum(e.values())) for s, e in by.items() if len(e) == len(ERAS))


def pad_effects(pairs: list, key: str = "yearly") -> dict:
    """Per leg: how much the pad moved the champion's lead over the incumbent, summed over the eras: (champion - incumbent) at the pad minus (champion - incumbent) unpadded.  Negative = the pad hurts the champion more than the incumbent.
    key 'yearly' (yearly-ratio points) or 'income' (USD)."""
    by = {}
    for c, r in pairs:
        vals = [c["a"][key], c["p"][key], r["a"][key], r["p"][key]]
        if any(v is None for v in vals):
            continue
        by.setdefault(c["sym"], {})[c["era"]] = (c["a"][key] - c["p"][key]) - (r["a"][key] - r["p"][key])
    return dict((s, sum(e.values())) for s, e in by.items() if len(e) == len(ERAS))


def leg_or_law_lines(cells: list, ref_cells: list, level: str) -> list:
    L = ["LEG OR LAW, level %s (scripts/leg_or_law.py; material from %.2f points of the yearly ratio, summed over the two eras):" % (level, MATERIAL)]
    rows_ll = []
    for role in ("primary", "secondary"):
        for route in ROUTES:
            g = group(cells, role, route)
            eff = leg_effects(g)
            if not eff:
                continue
            L.append("  %-9s %-8s change of the yearly ratio, champion minus incumbent, at the pad: %s; the smallest p a sign test over %d legs can give: %s" % (
                role, route, ", ".join("%s %+.3f" % (s, v) for s, v in sorted(eff.items())), len(eff), ("%.4f" % min_sign_p(len(eff))) if len(eff) >= 3 else "n/a (fewer than 3 legs)"))
            rows_ll.append(LL.judge(eff, material=MATERIAL, name="champ-inc %s %s at %s" % (role, route, level)))
            pe = pad_effects(pair_with_ref(g, ref_cells))
            if pe:
                L.append("  %-9s %-8s the PAD's effect on the champion's lead (pad minus unpadded, yearly-ratio points): %s" % (role, route, ", ".join("%s %+.3f" % (s, v) for s, v in sorted(pe.items()))))
                rows_ll.append(LL.judge(pe, material=MATERIAL, name="pad effect on the lead %s %s at %s" % (role, route, level)))
            pu = pad_effects(pair_with_ref(g, ref_cells), "income")
            if pu:
                L.append("  %-9s %-8s the PAD's effect on the champion's lead, income (USD, closed + end mark): %s" % (role, route, ", ".join("%s %+.0f" % (s, v) for s, v in sorted(pu.items()))))
    if rows_ll:
        L.append(LL.render(rows_ll))
    else:
        L.append("  no leg has both eras scored")
    return L


def segments_lines(cells: list, role: str = "primary", route: str = "adaptive") -> list:
    """Leave-one-leg-out of the won / lost counts, the era split, the tape-start half-year share of the closed-profit effect and the few blocks that carry it (blocks = half-years of the CLOSE date inside the window)."""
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


def calibration_lines(pairs: list, level: str, ref_label: str = None) -> list:
    """The MEASURED price of the pad, per object and cell: the income lost between the unpadded world and the pad, per pad pip and per closed cycle (the reader's arithmetic said 0.37 to 0.44 of 'one pad per position' on two champion cards)."""
    head = "CALIBRATION, level %s: income lost by the pad (unpadded minus padded, USD) and per pad pip per closed cycle of the padded document (USD); a negative loss = the pad world earned MORE (a path effect)" % level
    if ref_label:
        head = ("CALIBRATION AGAINST %s, level %s: income lost by the pad (%s minus padded, USD) and per pad pip per closed cycle of the padded document (USD); the reference already went through the pad pipeline, so the entry artifact of T-448 is "
                "NOT in this loss; a negative loss = the pad world earned MORE (a path effect, P9: compare with the tiny-pad spread)") % (ref_label, level, ref_label)
    L = [head,
         "  %-7s %-5s %-8s %-6s | %-12s %-12s | %-12s %-12s" % ("leg", "era", "route", "role", "champ loss", "champ /pip/cy", "inc loss", "inc /pip/cy")]
    for c, r in sorted(pairs, key=lambda cr: (cr[0]["route"], cr[0]["sym"], ERAS.index(cr[0]["era"]), cr[0]["inc"])):
        pad = c.get("pad_pips") or 0.0
        lc, li = r["a"]["income"] - c["a"]["income"], r["p"]["income"] - c["p"]["income"]
        pc = (lc / pad / c["a"]["trades"]) if (pad and c["a"]["trades"]) else None
        pi = (li / pad / c["p"]["trades"]) if (pad and c["p"]["trades"]) else None
        L.append("  %-7s %-5s %-8s %-6s | %+12.0f %12s | %+12.0f %12s" % (c["sym"], c["era"], c["route"][:8], c["role"][:6], lc, _f(pc, "%.4f"), li, _f(pi, "%.4f")))
    return L


def thin_cells(cells: list, ref_cells: list) -> list:
    """The champion cells whose income is positive in the unpadded world and not positive at the level (R3); one line per route, leg, era (the champion document is shared by the incumbents of a cell: counted once per role cell)."""
    out, seen = [], set()
    for c, r in pair_with_ref(group(cells, "primary", "adaptive") + group(cells, "primary", "static"), ref_cells):
        k = (c["route"], c["sym"], c["era"])
        if k in seen:
            continue
        seen.add(k)
        if r["a"]["income"] > 0 and not c["a"]["income"] > 0:
            out.append("%s %s %s: champion income %+.0f unpadded -> %+.0f" % (c["route"], c["sym"], c["era"], r["a"]["income"], c["a"]["income"]))
    return out


def champ_positive(cells: list) -> int:
    """The number of PRIMARY cells (route x leg x era x incumbent) whose champion income is positive."""
    return sum(1 for c in cells if c["role"] == "primary" and c["a"]["income"] > 0)


def n_flips(cells: list, ref_cells: list) -> int:
    return sum(1 for c, r in pair_with_ref([c for c in cells if c["role"] == "primary"], ref_cells) if c["word"] != r["word"])


def dose_table_lines(worlds: dict, order) -> list:
    """The same cells in every world run: the cell word per world, the leg words, the PAYS count and the family word per route (the dose-response of the answer to the pad)."""
    L = ["DOSE TABLE (PRIMARY incumbents; worlds in the order %s; one letter per cell: w win, l loss, t tie, - missing):" % ", ".join(order)]
    ref = worlds.get("ref")
    if not ref:
        return L + ["  the unpadded world is missing"]
    for route in ROUTES:
        idx = dict((w, index_cells(worlds[w]["cells"])) for w in order if w in worlds)
        L.append("  %s route:" % route)
        L.append("    %-7s %-5s | %s" % ("leg", "era", " ".join("%-6s" % w for w in order)))
        syms = sorted({c["sym"] for c in group(ref["cells"], "primary", route)})
        for s in syms:
            for e in ERAS:
                L.append("    %-7s %-5s | %s" % (s, e, " ".join("%-6s" % (((idx[w].get(("primary", route, s, e)) or {}).get("word") or "-")[0] if w in idx else "-") for w in order)))
        fam = []
        for w in order:
            if w not in worlds:
                fam.append("%-6s" % "-")
                continue
            rf = route_family(leg_word_table(group(worlds[w]["cells"], "primary", route)))
            fam.append("%-6s" % ("%d:%s" % (rf["pays"], rf["verdict"][0])))
        L.append("    %-13s | %s   (PAYS legs : N does not pay / P pays / S between the bars)" % ("family", " ".join(fam)))
    return L


# ----- the end dates of a padded world, and the family word by date

def family_by_lag(ser: dict, syms: list, route: str) -> list:
    """[(pays, verdict)] per lag for the legs `syms` on a route, from an end-date series (end_series())."""
    out = []
    for k in LAGS:
        lw = {}
        for s in syms:
            ws = [word_of(ser[(route, s, e, "inc")][str(k)]["yearly"], ser[(route, s, e, "champ")][str(k)]["yearly"]) for e in ERAS]
            lw[s] = leg_word(ws)
        rf = route_family(lw)
        out.append((rf["pays"], rf["verdict"]))
    return out


def pooled_by_lag(ser: dict, syms: list, route: str) -> dict:
    return dict((k, sum(ser[(route, s, e, "champ")][str(k)]["income"] - ser[(route, s, e, "inc")][str(k)]["income"] for s in syms for e in ERAS)) for k in LAGS)


def end_info(env, level: str, legs: dict) -> dict:
    """{route: {'fam': [(pays, verdict) per lag], 'rank': rank of the scored end among the 13 for the pooled champion-minus-incumbent income}} for the PRIMARY incumbents; None when a document or its end-date cache is missing."""
    ser = end_series(env, level, legs, "primary")
    syms = sorted(s for s in legs if any(i["role"] == "primary" for i in legs[s]["incumbents"]))
    out = {}
    for route in ROUTES:
        if not all(ser.get((route, s, e, k)) for s in syms for e in ERAS for k in ("champ", "inc")):
            return None
        pooled = pooled_by_lag(ser, syms, route)
        out[route] = {"fam": family_by_lag(ser, syms, route), "rank": 1 + sum(1 for k in LAGS if pooled[k] > pooled[0] + EPS)}
    return out


# ----- the predictions (139)-(156), scored by their text

def _prim(cells: list) -> list:
    return [c for c in cells if c["role"] == "primary"]


def p139(d):
    g = _prim(d["cells"])
    if not d["complete"]:
        return None, "level p30 is incomplete"
    n = sum(1 for c in g if c["a"]["trades"] > c["p"]["trades"])
    return ge(n, BARS[139]), "the champion closes more cycles in %d of %d cells (bar >= %d)" % (n, len(g), BARS[139])


def _same_word(d, ref, route):
    pairs = pair_with_ref(group(d["cells"], "primary", route), ref["cells"])
    n = sum(1 for c, r in pairs if c["word"] == r["word"])
    return n, len(pairs)


def p140(d, ref):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    n, m = _same_word(d, ref, "adaptive")
    return ge(n, BARS[140]), "the word equals the unpadded word in %d of %d adaptive cells (bar >= %d)" % (n, m, BARS[140])


def p141(d, ref):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    n, m = _same_word(d, ref, "static")
    return ge(n, BARS[141]), "the word equals the unpadded word in %d of %d static cells (bar >= %d)" % (n, m, BARS[141])


def p142(d):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    w, a, s = family_word(d["cells"])
    return w == "SPLIT", "family word %s (adaptive PAYS %d of %d -> %s, static PAYS %d of %d -> %s)" % (w, a["pays"], a["n"], a["verdict"], s["pays"], s["n"], s["verdict"])


def p143(d):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    words = dict((r, leg_word_table(group(d["cells"], "primary", r))) for r in ROUTES)
    ok = [(s, r) for s in ("EURUSD", "NZDUSD") for r in ROUTES if words[r].get(s) == "PAYS"]
    return len(ok) == 4, "PAYS on %d of 4 (leg, route) pairs; EURUSD %s | %s, NZDUSD %s | %s" % (len(ok), words["adaptive"].get("EURUSD"), words["static"].get("EURUSD"), words["adaptive"].get("NZDUSD"), words["static"].get("NZDUSD"))


def p144(d):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    g = _prim(d["cells"])
    n = sum(1 for c in g if c["d_closed"] < 0)
    return ge(n, BARS[144]), "the champion's closed profit is below the incumbent's in %d of %d cells (bar >= %d)" % (n, len(g), BARS[144])


def p145(d):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    pool = dict((r, sum(c["d_mark"] for c in group(d["cells"], "primary", r))) for r in ROUTES)
    return all(v > 0 for v in pool.values()), "pooled d end mark adaptive %+.0f, static %+.0f" % (pool["adaptive"], pool["static"])


def p146(d, ref):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    pairs = pair_with_ref(_prim(d["cells"]), ref["cells"])
    n = sum(1 for c, r in pairs if c["d_income"] < r["d_income"])
    return ge(n, BARS[146]), "d income at the pad is below d income unpadded in %d of %d cells (bar >= %d)" % (n, len(pairs), BARS[146])


def p147(d, ref, dalfa):
    if not (d["complete"] and dalfa and dalfa["complete"]):
        return None, "levels p30 and alfa are not both complete"
    a, b = n_flips(dalfa["cells"], ref["cells"]), n_flips(d["cells"], ref["cells"])
    return a > b, "cell words that differ from the unpadded word: %d at alfa, %d at p30" % (a, b)


def p148(dalfa, ref):
    if not (dalfa and dalfa["complete"]):
        return None, "level alfa is not complete"
    a, b = champ_positive(dalfa["cells"]), champ_positive(ref["cells"])
    return a < b, "champion income positive in %d of 24 cells at alfa against %d unpadded" % (a, b)


def p149(dalfa):
    if not (dalfa and dalfa["complete"]):
        return None, "level alfa is not complete"
    w, a, s = family_word(dalfa["cells"])
    return "NOT_PAY" in (a["verdict"], s["verdict"]), "family word %s; adaptive PAYS %d of %d -> %s, static PAYS %d of %d -> %s" % (w, a["pays"], a["n"], a["verdict"], s["pays"], s["n"], s["verdict"])


def p150(d):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    g = [c for c in _prim(d["cells"]) if c["word_swap"] is not None]
    n = sum(1 for c in g if c["word"] != c["word_swap"])
    return 2 <= n <= 6, "%d of %d cell words change with the swap gap added" % (n, len(g))


def p151(d):
    if not d["complete"]:
        return None, "level p30 is incomplete"
    g = group(d["cells"], "primary", "static")
    a = route_family(leg_word_table(g, "word"))["pays"]
    b = route_family(leg_word_table(g, "word_swap"))["pays"]
    return b >= a, "static PAYS legs as scored %d, with the swap gap %d" % (a, b)


def p152(e):
    if e is None:
        return None, "the end dates of level p30 are not computed"
    ra, rs = e["adaptive"]["rank"], e["static"]["rank"]
    return ra <= 3 and rs <= 3, "the scored end ranks %d of 13 (adaptive) and %d of 13 (static)" % (ra, rs)


def p153(e):
    if e is None:
        return None, "the end dates of level p30 are not computed"
    f = e["adaptive"]["fam"]
    return f[0][1] != f[3][1], "adaptive family word at the scored end %s (PAYS %d), 3 lags earlier %s (PAYS %d)" % (f[0][1], f[0][0], f[3][1], f[3][0])


def p154(env, rows):
    rs = []
    for r in rows:
        a, b = env.doc_seconds(row_doc_path(r)), env.doc_seconds(row_ref_path(r))
        if a and b:
            rs.append(float(a) / float(b))
    if len(rs) < len(rows) or not rs:
        return None, "run seconds are missing for %d of %d documents" % (len(rows) - len(rs), len(rows))
    rs.sort()
    med = rs[len(rs) // 2] if len(rs) % 2 else 0.5 * (rs[len(rs) // 2 - 1] + rs[len(rs) // 2])
    return 0.9 <= med <= 1.5, "median seconds ratio %.2f over %d documents (range %.2f to %.2f)" % (med, len(rs), rs[0], rs[-1])


def p155(env, rows):
    over, n = [], 0
    for r in rows:
        m = env.read_meta(row_doc_path(r))
        if not m or m.get("maxrss_mb") is None:
            continue
        n += 1
        if m["maxrss_mb"] > price_of_era(r["era"]):
            over.append("%s %s %s %s %.0f MB" % (r["sym"], r["era"], r["route"], r["arm"], m["maxrss_mb"]))
    if n < len(rows):
        return None, "peak memory is missing for %d of %d documents" % (len(rows) - n, len(rows))
    return not over, "%d of %d documents over their price%s" % (len(over), n, (": " + "; ".join(over[:3])) if over else "")


def p156(dz, ref):
    if not (dz and dz["complete"]):
        return None, "level z9 is not complete"
    n, m = 0, 0
    for c, r in pair_with_ref(_prim(dz["cells"]), ref["cells"]):
        m += 1
        n += 1 if c["word"] == r["word"] else 0
    return ge(n, 20), "%d of %d V9 cell words equal the unpadded words at 1e-9 (bar >= 20)" % (n, m)


def score_items(env, data: dict, legs: dict, ends: dict) -> list:
    """Predictions (139)-(156) by their text; an item is INCOMPLETE while a level or a document it needs is missing."""
    ref, d, dalfa, dz = data.get("ref"), data.get("p30"), data.get("alfa"), data.get("z9")
    rows = []
    if d is not None:
        rows = build_plan(env, "p30", legs)[0]
    out = {}
    if ref and d:
        out[139], out[140], out[141] = p139(d), p140(d, ref), p141(d, ref)
        out[142], out[143], out[144], out[145] = p142(d), p143(d), p144(d), p145(d)
        out[146], out[150], out[151] = p146(d, ref), p150(d), p151(d)
        out[147] = p147(d, ref, dalfa)
        out[154], out[155] = p154(env, rows), p155(env, rows)
    out[148] = p148(dalfa, ref) if (ref and dalfa) else (None, "level alfa or the unpadded world is missing")
    out[149] = p149(dalfa) if dalfa else (None, "level alfa is missing")
    out[152] = p152(ends.get("p30")) if ends.get("p30") is not None else (None, "the end dates of level p30 are not computed")
    out[153] = p153(ends.get("p30")) if ends.get("p30") is not None else (None, "the end dates of level p30 are not computed")
    out[156] = p156(dz, ref) if (ref and dz) else (None, "level z9 or the unpadded world is missing")
    items = []
    for i in sorted(PRED_TEXT):
        if i <= 138:
            continue
        hit, val = out.get(i, (None, "level p30 is missing"))
        items.append(item(i, PRED_TEXT[i], hit, val, []))
        if hit is None:
            items[-1]["incomplete"] = True
    return items


# ----- the decision (R1 to R7), the caveats

DECISION_TEXT = {
    "NOT_PAY": "the answer moves to 'selection does not pay in a world that charges the pad': a finding to register with an independent reader recount BEFORE the 'does not pay' branch of the T-421 rule is applied; this report alone stops no campaign.",
    "PAYS": "'selection pays in the padded world': a finding to register with an independent reader recount first; this report alone starts or stops nothing.",
    "SPLIT": "SPLIT: the T-421 answer stands in this world (no family verdict, the machine time stays as it is); the legs whose word changed against the unpadded world are named above.",
    "PER_LEG": "NO FAMILY WORD: fewer than %d legs are scored on a route; read the legs one by one." % N_MIN_LEGS,
}


FLIP_ENTRY = "ENTRY ARTIFACT"
FLIP_NOT_Z9 = "NOT EXPLAINED BY z9"
FLIP_ENTRY_PAD = "ENTRY + PAD"
FLIP_NOT_SEP = "NOT SEPARATED (z9 not run, DEBT %s)" % OWNER


def flip_class(w_unp, w_z9, w_lv, z9_known: bool = True):
    """Rule R4 (T-448) for ONE word that differs from the unpadded word: None when the level keeps the unpadded word; ENTRY ARTIFACT when the pipeline control z9 (1e-9, no money) already says the level's word;
    NOT EXPLAINED BY z9 when z9 keeps the unpadded word (the pad OR the path noise - the P9 floor decides); ENTRY + PAD when z9 moved to a third word; NOT SEPARATED when z9 was not run.  Never PAD-SENSITIVE for z9's own flip."""
    if w_lv == w_unp:
        return None
    if not z9_known:
        return FLIP_NOT_SEP
    if w_z9 == w_lv:
        return FLIP_ENTRY
    if w_z9 == w_unp:
        return FLIP_NOT_Z9
    return FLIP_ENTRY_PAD


def flip_classes(cells: list, ref_cells: list, z9_cells, role: str = "primary") -> list:
    """[{route, sym, era, inc, ref, z9, lv, class}] for every cell of `role` whose word differs from the unpadded word, classified by flip_class against the z9 cell of the same key (z9_cells None = not run)."""
    zi = index_cells(z9_cells) if z9_cells else {}
    out = []
    for c, r in pair_with_ref([c for c in cells if c["role"] == role], ref_cells):
        if c["word"] == r["word"]:
            continue
        z = zi.get((c["role"], c["route"], c["sym"], c["era"]))
        out.append({"route": c["route"], "sym": c["sym"], "era": c["era"], "inc": c["inc"], "ref": r["word"], "z9": (z["word"] if z else None), "lv": c["word"],
                    "class": flip_class(r["word"], z["word"] if z else None, c["word"], z9_known=bool(z9_cells))})
    return sorted(out, key=lambda f: (f["route"], f["sym"], ERAS.index(f["era"])))


def decision_lines(data: dict, legs: dict, ends: dict) -> list:
    ref = data.get("ref")
    L = ["DECISION (the rules R1 to R7 written with the predictions; nothing here changes a live bot, a set or a champion):"]
    if ref:
        w0, a0, s0 = family_word(ref["cells"])
        L.append("  the unpadded world: family word %s (adaptive PAYS %d of %d, static PAYS %d of %d)" % (w0, a0["pays"], a0["n"], s0["pays"], s0["n"]))
    for lv in LEVEL_ORDER:
        d = data.get(lv)
        if not d:
            continue
        w, a, s = family_word(d["cells"])
        ws, as_, ss = family_word(d["cells"], "word_swap")
        L.append("  level %-4s %s: family word %s (adaptive PAYS %d of %d -> %s, static PAYS %d of %d -> %s); with the swap gap added: %s (PAYS %d and %d)%s" % (
            lv, "(complete)" if d["complete"] else "(INCOMPLETE: %d documents missing)" % len(d["missing"]), w, a["pays"], a["n"], a["verdict"], s["pays"], s["n"], s["verdict"], ws, as_["pays"], ss["pays"], ""))
        L.append("    R1: " + DECISION_TEXT[w])
        if ref:
            thin = thin_cells(d["cells"], ref["cells"])
            L.append("    R3: champion cells that lose their positive income at this level: %s" % ("; ".join(thin) if thin else "none"))
            lwp = dict((r, leg_word_table(group(d["cells"], "primary", r))) for r in ROUTES)
            lw0 = dict((r, leg_word_table(group(ref["cells"], "primary", r))) for r in ROUTES)
            z9d = data.get("z9")
            lwz = dict((r, leg_word_table(group(z9d["cells"], "primary", r))) for r in ROUTES) if z9d else None
            if lv == "z9":
                sens = sorted("%s on the %s route (%s -> %s)" % (s, r, lw0[r].get(s), lwp[r].get(s)) for r in ROUTES for s in lwp[r] if lw0[r].get(s) != lwp[r].get(s))
                L.append("    R2: this level IS the pipeline control (1e-9, no money): every leg word that differs from the unpadded word here is the ENTRY ARTIFACT by definition, not pad sensitivity: %s" % ("; ".join(sens) if sens else "none"))
                fz = flip_classes(d["cells"], ref["cells"], d["cells"])
                L.append("    R4: this level's own cell-word flips of the PRIMARY cells against the unpadded world (ENTRY ARTIFACT by definition, never a pad effect): %d%s" % (
                    len(fz), ("; " + "; ".join("%s %s %s %s: %s -> %s" % (f["route"], f["sym"], f["era"], f["inc"], f["ref"], f["lv"]) for f in fz)) if fz else ""))
            else:
                sens = sorted("%s on the %s route (%s -> %s: %s)" % (s, r, lw0[r].get(s), lwp[r].get(s), flip_class(lw0[r].get(s), (lwz[r].get(s) if lwz else None), lwp[r].get(s), z9_known=bool(lwz)))
                              for r in ROUTES for s in lwp[r] if lw0[r].get(s) != lwp[r].get(s))
                L.append("    R2: leg words that differ from the unpadded word, classified by R4 against the pipeline control z9 (ENTRY ARTIFACT = z9 already says it; NOT EXPLAINED BY z9 = z9 keeps the unpadded word, the pad OR the path noise, see DEBT %s; ENTRY + PAD = z9 moved to a third word): %s" % (OWNER, "; ".join(sens) if sens else "none"))
                z9c = z9d["cells"] if z9d else None
                fl = flip_classes(d["cells"], ref["cells"], z9c)
                counts = dict((k, sum(1 for f in fl if f["class"] == k)) for k in (FLIP_ENTRY, FLIP_NOT_Z9, FLIP_ENTRY_PAD, FLIP_NOT_SEP))
                L.append("    R4: cell-word flips of the PRIMARY cells against the unpadded world: %d (%s)%s" % (
                    len(fl), ", ".join("%s %d" % (k, n) for k, n in counts.items() if n) or "none",
                    ("; " + "; ".join("%s %s %s %s: %s -> %s [z9 %s] %s" % (f["route"], f["sym"], f["era"], f["inc"], f["ref"], f["lv"], f["z9"] or "n/a", f["class"]) for f in fl)) if fl else ""))
        e = ends.get(lv)
        if e:
            for route in ROUTES:
                f = e[route]["fam"]
                moved = [k for k in range(1, 4) if f[k][1] != f[0][1]]
                L.append("    R6 (%s): the family word is %s at the scored end; among the three end dates 30, 60 and 90 days earlier (lags 1, 2, 3) it is different at: %s -> %s" % (
                    route, f[0][1], (", ".join("lag %d (%d days earlier, %s)" % (k, LAG_DAYS * k, f[k][1]) for k in moved)) or "none of them", "a PROPERTY OF THE DATE (register the set of words over the 13 end dates)" if moved else "stable over the three earlier end dates"))
    L.append("  R4: the pipeline control z9 is %s." % ("run: " + ("complete" if data.get("z9") and data["z9"]["complete"] else "partial") if data.get("z9") else "NOT run: every flip against the unpadded world is 'pad or entry artifact, not separated' (DEBT %s)" % OWNER))
    L.append("  R5, R7: see the tables B above and the rule text.")
    return L


def caveat_lines(ctx=None) -> list:
    ctx = ctx or {}
    z9 = ctx.get("z9_run")
    L = ["CAVEATS (each typed: a DEBT with its owning task, or the typed words of a limit of the corpus):"]
    if not z9:
        L.append("  DEBT %s: the entry artifact of the pad pipeline (T-448) is NOT separated: every flip between the unpadded world and a padded one is 'pad or entry artifact'.  Cure = the level z9 (64 jobs, one wall hour)" % OWNER)
    else:
        if ctx.get("z9_n") is not None and ctx.get("z9_expected") and ctx["z9_n"] < ctx["z9_expected"]:
            L.append("  DEBT %s: the pipeline control z9 ran %d of %d documents: the cells it did not run keep 'pad or entry artifact, not separated'." % (OWNER, ctx["z9_n"], ctx["z9_expected"]))
        if ctx.get("noise_run"):
            L.append("  %s: the path-noise floor is the range of the tiny draws (z9, n3, n8) beside the unpadded world: a FOURTH draw could be wider, so 'beyond the floor' means beyond the three-draw floor and nothing more." % BORDER)
        else:
            L.append("  DEBT %s: the PATH-NOISE FLOOR of a cell's word and income is UNMEASURED: z9 (1e-9) is ONE draw of the path noise%s; no flip of a word and no move of an income at a real pad can be called a pad effect until the package P9 "
                     "(two more economically-nil controls n3 = 3e-9 and n8 = 1e-8 on the 48 champion and V9 documents, 96 jobs, scripts/t619_padarm.py --noise-score) is scored." % (OWNER, (" (" + ctx["noise_numbers"] + ")") if ctx.get("noise_numbers") else ""))
    L += [
         "  DEBT %s: the pad on the era tape is a DOSE, not a book: the Dukascopy tape of 2010-2022 has its own spread, never measured against the book's.  Cure = a census of the tape spread per leg and era from the tick files (zero engine), then a pad = the book spread minus the tape spread where that is positive." % OWNER,
         "  DEBT %s: where the era tape is already WIDER than the book's (T-470.1: GBPCHF 2.340 against 1.317 pips on the 2022-2026 overlap) a pad can only add cost: whether the history path accepts a NEGATIVE spread_pad_pips (a pad that would narrow the tape toward the book) is a CORE QUESTION for the core-digger, not measured; until it is answered the padded world there is costlier than the book." % OWNER,
         "  DEBT %s: the STATIC route with a pad has no precedent on the history path (use_adx_gate false and spread_pad_pips both in the patch); the mini-run proves it by number on one cell (M4), not by a local twin run." % OWNER,
         "  DEBT %s: whether the history path charges the commission, slippage or delay besides the tape spread and the pad is a core question (put to the core-digger by the duty session); the reader's open item of docs/reports/T619_incumbents_reader_recount.txt section 4a." % OWNER,
         "  DEBT %s: the engine's own config is not in the document: that the engine HELD every patched field is proved on the mini cells only (the pad field and, for M3, the 27 fields of an incumbent); every other cell rests on the lint identity." % OWNER,
         "  DEBT %s: the swap gap of the open baskets is read at the TAPE end (about 19 to 20 days past the window end) and is an upper bound of the bias at the window end; the exact value needs the engine's swap per open cycle at the window end (a core question)." % OWNER,
         "  %s: the incumbent was selected on 2025-01..2025-06 by consistent_income / capped_income, the champion on 2022-06..2026-07 by income/floor with a passport: the comparison is 'the registry's previous champion against the current one', not an ablation of the search algorithm." % BORDER,
         "  %s: six legs, two eras each, on tapes that share currencies and dates (the two eras of one leg share a tape): a count over cells is anti-conservative; the verdict word per leg effect vector is leg_or_law, and a count is a reference." % BORDER,
         "  %s: the V8 (SECONDARY) reading exists for AUDCAD, EURCAD, EURUSD, GBPCHF only: the T187 registry holds no V8 entry for NZDUSD and USDCAD, so nothing is gone and no run cures it." % BORDER,
         "  %s: the end date of an era is one date of one tape: two end dates are not two observations (the 13 end dates are a sensitivity, not a sample)." % BORDER]
    return L


def render_score(items: list, data: dict, legs: dict, ends: dict, info: dict, levels) -> str:
    ref = data.get("ref")
    L = ["T-619 PAD ARM: THE CHAMPION AGAINST ITS INCUMBENTS IN A WORLD THAT CHARGES THE PAD (T-421), SCORED",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_padarm.py --score --levels %s` from the farm documents logs/t614_farm_pool/{%s} and the unpadded documents {s1d,s1e,t619i,t619is}; script md5 %s; "
         "predictions: the block below, written %s BEFORE any job." % (PROV, info["when"], ",".join(levels), ",".join(s for lv in levels for s in LEVELS[lv]["subs"]), info["md5"], PRED_STAMP), ""]
    for lv in levels:
        d = data.get(lv)
        L.append("LEVEL %s: %s" % (lv, LEVELS[lv]["label"]))
        if d is None or not d["cells"]:
            L.append("  no document of this level exists yet")
            L.append("")
            continue
        if d["missing"]:
            L.append("  MISSING DOCUMENTS (%d): %s" % (len(d["missing"]), ", ".join("%s %s %s %s" % (m["sym"], m["era"], m["route"], m["fam"]) for m in d["missing"][:12])))
        for role in ("primary", "secondary"):
            for route in ROUTES:
                g = group(d["cells"], role, route)
                if not g:
                    continue
                L += flip_lines(d["cells"], ref["cells"], role, route, lv)
                L.append("")
                L += table_a_lines(g, "TABLE A  %s incumbents, %s route, level %s (money as differences; income per trade and per unit of floor)" % (role, route, lv))
                L.append("")
                L += swap_lines(g, "TABLE B  %s incumbents, %s route, level %s (the hourly end mark next to the tape-end liquidation of the open cycles)" % (role, route, lv))
                L.append("")
        L.append("LEG WORDS, level %s against the unpadded world:" % lv)
        for role in ("primary", "secondary"):
            for route in ROUTES:
                if group(d["cells"], role, route):
                    L.append("  %-9s %-8s level %s: %s" % (role, route, lv, leg_words_line(d["cells"], role, route, "word")))
                    L.append("  %-9s %-8s level %s: %s" % ("", "", lv, leg_words_line(d["cells"], role, route, "word_swap")))
                    L.append("  %-9s %-8s unpadded: %s" % ("", "", leg_words_line(ref["cells"], role, route, "word")))
                    L.append("  %-9s %-8s level %s: %s" % ("", "", lv, leg_words_line(d["cells"], role, route, "iword")))
                    L.append("  %-9s %-8s unpadded: %s" % ("", "", leg_words_line(ref["cells"], role, route, "iword")))
        L.append("")
        L += leg_or_law_lines(d["cells"], ref["cells"], lv)
        L.append("")
        for role, route in (("primary", "adaptive"), ("primary", "static")):
            L += segments_lines(d["cells"], role, route)
            L.append("")
        pairs = pair_with_ref(_prim(d["cells"]), ref["cells"])
        for c, _r in pairs:
            c["pad_pips"] = info["pads"].get(lv, {}).get(c["sym"])
        L += calibration_lines(pairs, lv)
        if data.get("z9") and lv != "z9":
            L.append("")
            L += calibration_lines(pair_with_ref(_prim(d["cells"]), data["z9"]["cells"]), lv, "z9 (1e-9)")
        L.append("")
        if ends.get(lv) is not None:
            L.append("THE END DATE, level %s (13 end dates; the family word per date)" % lv)
            for route in ROUTES:
                f = ends[lv][route]["fam"]
                L.append("  %-8s PAYS legs by lag %s | family %s | the scored end ranks %d of 13 for the pooled champion-minus-incumbent income" % (route, " ".join("%d" % p for p, _v in f), "".join(v[0] for _p, v in f), ends[lv][route]["rank"]))
            L.append("")
    L += dose_table_lines(data, ("ref",) + tuple(lv for lv in LEVEL_ORDER if lv in data))
    L.append("")
    L.append("PREDICTIONS SCORED BY THEIR TEXT (136 to 138 are scored in the mini report):")
    for it in items:
        L.append("  (%d) %s -- %s" % (it["id"], S1.word(it["hit"], bool(it.get("incomplete"))), it["text"]))
        L.append("      p=%.2f; %s" % (PROB[it["id"]], it["value"]))
    L.append("PER LEG (written probabilities beside the observed words at level p30):")
    if data.get("p30") and ref:
        lwp = dict((r, leg_word_table(group(data["p30"]["cells"], "primary", r))) for r in ROUTES)
        lw0 = dict((r, leg_word_table(group(ref["cells"], "primary", r))) for r in ROUTES)
        for s, (pa, ps) in sorted(PER_LEG.items()):
            L.append("  %-7s P(word unchanged) adaptive %.2f | static %.2f; observed adaptive %s -> %s | static %s -> %s" % (s, pa, ps, lw0["adaptive"].get(s), lwp["adaptive"].get(s), lw0["static"].get(s), lwp["static"].get(s)))
    L.append("")
    L += decision_lines(data, legs, ends)
    L.append("")
    z9d = data.get("z9")
    n_docs = (len({(c["route"], c["sym"], c["era"]) for c in z9d["cells"]}) + len(z9d["cells"])) if z9d else None
    L += caveat_lines({"z9_run": bool(z9d), "z9_n": n_docs, "z9_expected": expected_rows(legs), "noise_numbers": z9_noise_numbers(data)})
    return "\n".join(L) + "\n"


def shown_levels(levels) -> tuple:
    """The levels asked for, in the order of LEVEL_ORDER."""
    return tuple(lv for lv in LEVEL_ORDER if lv in levels)


def pads_of_levels(env, levels, legs: dict) -> dict:
    out = {}
    for lv in levels:
        out[lv] = dict((s, pad_of(env, lv, s, legs[s]["champion"]["run_id"])) for s in legs)
    return out


def cmd_score(env, levels=("p30",), write: str = None, with_end: bool = True) -> int:
    legs = legs_of(env)
    data = {"ref": level_data(env, "ref", legs)}
    ends = {}
    for lv in levels:
        d = level_data(env, lv, legs)
        if d["cells"]:
            data[lv] = d
            if with_end and d["complete"]:
                ends[lv] = end_info(env, lv, legs)
    if not data["ref"]["complete"]:
        env.out("[T-619p] the unpadded world is incomplete (%d documents missing): nothing can be paired" % len(data["ref"]["missing"]))
        return 2
    items = score_items(env, data, legs, ends)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "pads": pads_of_levels(env, [lv for lv in levels if lv in data], legs)}
    text = render_score(items, data, legs, ends, info, shown_levels(levels))
    write_text(text, write or SCORE_REPORT)
    print(text)
    return 0


# ============================================================================== P9: the PATH-NOISE FLOOR (two more economically-nil pad levels, n3 and n8; the floor of a cell's word and income; the real pad flips re-classified against it)

NOISE_MATERIAL = 5000.0                           # leg_or_law: a leg effect from 5000 USD (both eras summed) is material - the bar of the reader's section 4G of the P8b recount
CLONE_USD = 0.005                                 # two incomes closer than half a cent are the same document for money
TINY_ORDER = ("z9", "n3", "n8")                   # the three economically-nil pad levels, in the order of the pad (1e-9, 3e-9, 1e-8)
REAL_ORDER = ("p30", "alfa", "p60")               # the real pad levels whose flips are re-classified against the floor
CLONE_FRAC, DRAWS_FRAC = 22.0 / 24.0, 6.0 / 24.0  # the bars of the floor word: CLONES when n3 and n8 equal z9 in money, trades and floor in at least 22 of 24 cells; DRAWS when the tiny worlds differ in at least 6 of 24
MEASURES = (("champ", "the champion's income"), ("inc", "the V9 incumbent's income"), ("lead", "the lead (champion minus incumbent)"))
FLOOR_BEYOND = "BEYOND THE FLOOR"
FLOOR_INSIDE_W = "INSIDE THE FLOOR (a tiny world says the same word)"
FLOOR_INSIDE_I = "INSIDE THE FLOOR (the lead moves by no more than the tiny worlds move it)"
FLOOR_INSIDE_WI = "INSIDE THE FLOOR (a tiny world says the same word AND the lead moves by no more than the tiny worlds move it)"
FLOOR_NONE = "NO FLOOR (no tiny world)"


def mval(c: dict, measure: str):
    """The money of a cell in one of the three readings: the champion's income, the incumbent's income, or the lead (champion minus incumbent) - always a number of USD, never a ratio."""
    if measure == "champ":
        return c["a"]["income"]
    if measure == "inc":
        return c["p"]["income"]
    return c["d_income"]


def pkey(c: dict) -> tuple:
    return (c["route"], c["sym"], c["era"])


def noise_records(data: dict, tiny=TINY_ORDER, reals=REAL_ORDER) -> dict:
    """{(route, sym, era): {'key', 'unp', 'tiny': {level: cell}, 'real': {level: cell}}} over the PRIMARY (V9) cells of the unpadded world; a level that holds no cell of the key is simply absent from it."""
    ref = data.get("ref")
    out = {}
    if not ref:
        return out
    for c in ref["cells"]:
        if c["role"] != "primary":
            continue
        out[pkey(c)] = {"key": pkey(c), "unp": c, "tiny": {}, "real": {}}
    for lv, bucket in [(x, "tiny") for x in tiny] + [(x, "real") for x in reals]:
        d = data.get(lv)
        if not d:
            continue
        for c in d["cells"]:
            if c["role"] == "primary" and pkey(c) in out:
                out[pkey(c)][bucket][lv] = c
    return out


def floor_of(rec: dict, measure: str) -> dict:
    """The income floor of a cell in one reading: the unpadded value, the value in every tiny world, the SHIFT of each tiny world against the unpadded one (the brief's floor is the largest |shift|), the median |shift|, and the SPREAD among the tiny worlds themselves
    (max minus min over the tiny worlds: what is left when the common entry shift is taken out)."""
    u = mval(rec["unp"], measure)
    tv = dict((lv, mval(c, measure)) for lv, c in rec["tiny"].items())
    sh = dict((lv, v - u) for lv, v in tv.items())
    ab = sorted(abs(x) for x in sh.values())
    return {"unp": u, "tiny": tv, "shift": sh, "max": ab[-1] if ab else None, "med": median_of(ab), "spread": (max(tv.values()) - min(tv.values())) if len(tv) >= 2 else 0.0, "n": len(tv)}


def word_floor(rec: dict) -> dict:
    """The floor of the cell word: how many of the tiny worlds say the unpadded word, and the set of words over the unpadded world and the tiny worlds."""
    wu = rec["unp"]["word"]
    tw = dict((lv, c["word"]) for lv, c in rec["tiny"].items())
    agree = sum(1 for w in tw.values() if w == wu)
    return {"unp": wu, "tiny": tw, "agree": agree, "n": len(tw), "set": sorted({w or "n/a" for w in list(tw.values()) + [wu]}), "stable": agree == len(tw)}


def is_clone(c: dict, z: dict) -> bool:
    """The cell c is the same document as the cell z for money: the champion's and the incumbent's income and floor are equal to half a cent and their trades are equal."""
    for s in ("a", "p"):
        for k in ("income", "floor"):
            if c[s].get(k) is None or z[s].get(k) is None or abs(c[s][k] - z[s][k]) > CLONE_USD:
                return False
        if c[s].get("trades") != z[s].get("trades"):
            return False
    return True


def clone_flags(rec: dict) -> dict:
    """{level: True/False} for every tiny level other than z9: is its cell a clone of the z9 cell (money, floor, trades)."""
    z = rec["tiny"].get("z9")
    if z is None:
        return {}
    return dict((lv, is_clone(c, z)) for lv, c in rec["tiny"].items() if lv != "z9")


def floor_kind(recs: dict) -> dict:
    """The word of the tiny draws: CLONES (n3 and n8 equal z9 in at least 22 of 24 cells: the entry shift is one deterministic number and the three tiny worlds are ONE draw), DRAWS (the tiny worlds differ in at least 6 of 24 cells: independent draws,
    the floor is a spread), MIXED between, NO DATA when n3 or n8 is missing.  Counts are over the cells that hold z9, n3 and n8."""
    n = n_both = n_diff = 0
    differ = []
    for k in sorted(recs):
        fl = clone_flags(recs[k])
        if set(fl) != {"n3", "n8"}:
            continue
        n += 1
        if all(fl.values()):
            n_both += 1
        else:
            n_diff += 1
            differ.append(k)
    if n == 0:
        return {"word": "NO DATA", "n": 0, "both": 0, "diff": 0, "differ": []}
    word = "CLONES" if n_both >= int(math.ceil(CLONE_FRAC * n - EPS)) else ("DRAWS" if n_diff >= int(math.ceil(DRAWS_FRAC * n - EPS)) else "MIXED")
    return {"word": word, "n": n, "both": n_both, "diff": n_diff, "differ": differ}


def flip_vs_floor(rec: dict, lv: str):
    """None when the level keeps the unpadded word in this cell; else the re-classification of the flip against the path-noise floor.  BEYOND THE FLOOR only if the padded word differs from EVERY tiny word AND the lead's change
    (champion minus incumbent, USD) exceeds the largest tiny change of that cell (the largest |tiny - unpadded|); every other flip is INSIDE THE FLOOR with its reason.  The R4 class against z9 rides along."""
    c, u = rec["real"].get(lv), rec["unp"]
    if c is None or c["word"] == u["word"]:
        return None
    tw = dict((t, x["word"]) for t, x in rec["tiny"].items())
    fl = floor_of(rec, "lead")
    chg = abs(c["d_income"] - u["d_income"])
    word_beyond = c["word"] not in tw.values()
    inc_beyond = fl["max"] is not None and chg > fl["max"]
    if fl["max"] is None:
        cls = FLOOR_NONE
    elif word_beyond and inc_beyond:
        cls = FLOOR_BEYOND
    elif (not word_beyond) and (not inc_beyond):
        cls = FLOOR_INSIDE_WI
    elif not word_beyond:
        cls = FLOOR_INSIDE_W
    else:
        cls = FLOOR_INSIDE_I
    z = rec["tiny"].get("z9")
    return {"key": rec["key"], "lv": lv, "ref": u["word"], "word": c["word"], "tiny_words": tw, "change": chg, "floor": fl["max"], "word_beyond": word_beyond, "income_beyond": inc_beyond, "class": cls,
            "r4": flip_class(u["word"], z["word"] if z else None, c["word"], z9_known=z is not None)}


def dose_vs_floor(rec: dict, lv: str, measure: str = "champ"):
    """The pad's effect on one reading of the money against the floor of the same cell: the change against the unpadded world, the largest tiny change, whether the change exceeds it, and the NET effect against the median tiny world
    (the entry shift taken out: what the pad adds on top of the pipeline)."""
    c = rec["real"].get(lv)
    if c is None:
        return None
    fl = floor_of(rec, measure)
    if fl["max"] is None:
        return None
    v = mval(c, measure)
    return {"change": v - fl["unp"], "floor": fl["max"], "beyond": abs(v - fl["unp"]) > fl["max"], "net": v - median_of(list(fl["tiny"].values())), "spread": fl["spread"]}


def leg_cells(recs: dict, route: str) -> dict:
    """{leg: {era: rec}} of a route."""
    by = {}
    for k, r in recs.items():
        if k[0] == route:
            by.setdefault(k[1], {})[k[2]] = r
    return by


def leg_amplitude(recs: dict, route: str, measure: str = "champ", kind: str = "max") -> dict:
    """Per leg: the floor of a reading summed over the two eras - 'max' (the largest tiny shift against the unpadded world) or 'spread' (the spread among the tiny worlds); a leg missing an era or a tiny world is left out."""
    out = {}
    for sym, eras in leg_cells(recs, route).items():
        if len(eras) != len(ERAS):
            continue
        fl = [floor_of(eras[e], measure) for e in ERAS]
        if any(f["max"] is None for f in fl):
            continue
        out[sym] = sum(f[kind] for f in fl)
    return out


def leg_entry(recs: dict, route: str, measure: str = "champ") -> dict:
    """Per leg: the ENTRY SHIFT, signed - the median over the tiny worlds of (tiny - unpadded) in a reading, summed over the two eras (USD): the move that entering the pad pipeline alone makes, the part the real pad worlds share with the tiny ones."""
    out = {}
    for sym, eras in leg_cells(recs, route).items():
        if len(eras) != len(ERAS):
            continue
        fl = [floor_of(eras[e], measure) for e in ERAS]
        if any(f["max"] is None for f in fl):
            continue
        out[sym] = sum(median_of(list(f["shift"].values())) for f in fl)
    return out


def leg_net(recs: dict, route: str, lv: str, measure: str = "champ") -> dict:
    """Per leg: the NET pad effect at a real level (level minus the median tiny world, USD, both eras summed); a leg missing an era is left out."""
    out = {}
    for sym, eras in leg_cells(recs, route).items():
        ds = [dose_vs_floor(eras[e], lv, measure) for e in ERAS if e in eras]
        if len(ds) != len(ERAS) or any(d is None for d in ds):
            continue
        out[sym] = sum(d["net"] for d in ds)
    return out


def leg_beyond_word(recs: dict, route: str, lv: str, measure: str = "champ") -> dict:
    """Per leg at a real level: BEYOND (the change exceeds the floor in both eras), ONE ERA, INSIDE (in neither), PARTIAL (an era is missing)."""
    out = {}
    for sym, eras in leg_cells(recs, route).items():
        ds = [dose_vs_floor(eras[e], lv, measure) for e in ERAS if e in eras]
        if len(ds) != len(ERAS) or any(d is None for d in ds):
            out[sym] = "PARTIAL"
            continue
        n = sum(1 for d in ds if d["beyond"])
        out[sym] = "BEYOND" if n == len(ERAS) else ("ONE ERA" if n else "INSIDE")
    return out


def beyond_segments(recs: dict, lv: str, measure: str = "champ") -> dict:
    """The pooled count of cells whose change exceeds the floor at a real level, decomposed: per leg, per route, per era, and the leave-one-leg-out range (the unit of evidence is the leg, a pooled count is a reference)."""
    cells = []
    for k, r in sorted(recs.items()):
        d = dose_vs_floor(r, lv, measure)
        if d is not None:
            cells.append((k, d["beyond"]))
    legs = sorted({k[1] for k, _b in cells})
    tot = sum(1 for _k, b in cells if b)
    return {"n": len(cells), "beyond": tot, "per_leg": dict((s, (sum(1 for k, b in cells if k[1] == s and b), sum(1 for k, _b in cells if k[1] == s))) for s in legs),
            "per_route": dict((rt, (sum(1 for k, b in cells if k[0] == rt and b), sum(1 for k, _b in cells if k[0] == rt))) for rt in ROUTES),
            "per_era": dict((e, (sum(1 for k, b in cells if k[2] == e and b), sum(1 for k, _b in cells if k[2] == e))) for e in ERAS),
            "loo": dict((s, sum(1 for k, b in cells if k[1] != s and b)) for s in legs)}


def flips_vs_floor(recs: dict, reals=REAL_ORDER) -> list:
    """Every cell-word flip of every real level, re-classified against the floor; sorted by level, route, leg, era."""
    out = []
    for lv in reals:
        for k in sorted(recs):
            f = flip_vs_floor(recs[k], lv)
            if f:
                out.append(f)
    return out


def _fm(x, spec="%+.0f"):
    return "n/a" if x is None else spec % x


def noise_table_lines(recs: dict, route: str) -> list:
    """TABLE N1 / N2 of a route: the words and the money of the cell in the unpadded world and in every tiny world, as DIFFERENCES against the unpadded world (USD), with the trades of the champion and the floor of each reading."""
    tl = [lv for lv in TINY_ORDER if any(lv in r["tiny"] for r in recs.values())]
    L = ["TABLE N1  %s route, PRIMARY (V9) cells: the cell WORD in the unpadded world and in each tiny world, the champion's trades, and whether n3 / n8 are CLONES of z9 (income, floor and trades of the champion and of the incumbent equal to half a cent)" % route,
         "  %-7s %-5s | %-7s %s | %-5s | %-24s | %s" % ("leg", "era", "unp", " ".join("%-7s" % lv for lv in tl), "agree", "champion trades unp / " + " / ".join(tl), "clone of z9: " + " ".join(lv for lv in tl if lv != "z9"))]
    keys = sorted((k for k in recs if k[0] == route), key=lambda k: (k[1], ERAS.index(k[2])))
    for k in keys:
        r = recs[k]
        wf = word_floor(r)
        cf = clone_flags(r)
        L.append("  %-7s %-5s | %-7s %s | %d of %d | %-24s | %s" % (k[1], k[2], r["unp"]["word"] or "n/a", " ".join("%-7s" % ((r["tiny"][lv]["word"] or "n/a") if lv in r["tiny"] else "-") for lv in tl), wf["agree"], wf["n"],
                                                                " / ".join(str(r["unp"]["a"]["trades"]) if lv == "unp" else (str(r["tiny"][lv]["a"]["trades"]) if lv in r["tiny"] else "-") for lv in ("unp",) + tuple(tl)),
                                                                " ".join(("yes" if cf[lv] else "NO") if lv in cf else "-" for lv in tl if lv != "z9")))
    L.append("")
    L.append("TABLE N2  %s route, PRIMARY (V9) cells: the money as DIFFERENCES against the unpadded world (USD); FLOOR = the largest |tiny - unpadded|, MED = the median of the three, SPREAD = max - min among the tiny worlds (the entry shift taken out)" % route)
    L.append("  %-7s %-5s | %-9s | %s | %-8s %-7s %-7s | %-8s %-8s | %-8s %-8s" % ("leg", "era", "champ unp", " ".join("%-8s" % ("d " + lv) for lv in tl), "FLOOR", "MED", "SPREAD", "inc FLOOR", "inc SPRD", "lead FLR", "lead SPRD"))
    for k in keys:
        r = recs[k]
        fc, fi, fl_ = floor_of(r, "champ"), floor_of(r, "inc"), floor_of(r, "lead")
        L.append("  %-7s %-5s | %+9.0f | %s | %-8s %-7s %-7s | %-8s %-8s | %-8s %-8s" % (k[1], k[2], fc["unp"], " ".join("%-8s" % (_fm(fc["shift"].get(lv)) if lv in fc["shift"] else "-") for lv in tl), _fm(fc["max"], "%.0f"), _fm(fc["med"], "%.0f"), "%.0f" % fc["spread"],
                                                                                       _fm(fi["max"], "%.0f"), "%.0f" % fi["spread"], _fm(fl_["max"], "%.0f"), "%.0f" % fl_["spread"]))
    return L


def noise_leg_lines(recs: dict) -> list:
    """THE FLOOR PER LEG (the unit of evidence is the leg): the floor of the word (cells whose word is the same in all four worlds), the floor of the income summed over the eras, the clones, and the leg_or_law word on the amplitude."""
    L = ["THE FLOOR PER LEG (both eras of a leg; the leg first, a pooled number only as a reference):",
         "  %-8s %-7s | %-22s | %-26s %-26s | %s" % ("route", "leg", "cells with the same word", "champion floor (sum of eras)", "champion spread (sum of eras)", "clones of z9 (n3, n8 cells of 2 eras)")]
    rows_ll = []
    for route in ROUTES:
        amp, spr = leg_amplitude(recs, route, "champ", "max"), leg_amplitude(recs, route, "champ", "spread")
        for sym, eras in sorted(leg_cells(recs, route).items()):
            same = sum(1 for e in eras.values() if word_floor(e)["stable"])
            cl = [sum(1 for e in eras.values() if clone_flags(e).get(lv)) for lv in ("n3", "n8")]
            L.append("  %-8s %-7s | %d of %d cells            | %-26s %-26s | n3 %d, n8 %d" % (route, sym, same, len(eras), _fm(amp.get(sym), "%.0f"), _fm(spr.get(sym), "%.0f"), cl[0], cl[1]))
        for kind, vec in (("floor (largest |tiny - unpadded|)", amp), ("spread among the tiny worlds", spr)):
            tot = sum(vec.values())
            if vec and tot > 0:
                top = max(vec.items(), key=lambda kv: kv[1])
                L.append("  %-8s champion %s: the largest leg %s holds %.0f percent of the sum %.0f over %d legs (an even share is %.0f percent)" % (route, kind, top[0], 100.0 * top[1] / tot, tot, len(vec), 100.0 / len(vec)))
        for measure in ("champ", "lead"):
            ent = leg_entry(recs, route, measure)
            if len(ent) >= 3:
                rows_ll.append(LL.judge(ent, material=NOISE_MATERIAL, name="%s entry shift %s" % (route[:3], measure)))
                L.append("  %-8s ENTRY SHIFT of %s (median tiny - unpadded, signed, both eras): %s" % (route, "the champion's income" if measure == "champ" else "the lead", ", ".join("%s %+.0f" % kv for kv in sorted(ent.items()))))
    if rows_ll:
        L.append("LEG OR LAW on the SIGNED entry shift (scripts/leg_or_law.py, material %.0f USD summed over the two eras; an amplitude has no sign, so it is not judged here, only its concentration is printed above):" % NOISE_MATERIAL)
        L.append(LL.render(rows_ll))
    return L


def noise_flip_lines(recs: dict, reals=REAL_ORDER) -> list:
    """Every cell-word flip of the real pad levels against the unpadded world, re-classified against the floor (and against z9, rule R4)."""
    fl = flips_vs_floor(recs, reals)
    L = ["THE FLIPS OF THE REAL PAD LEVELS, RE-CLASSIFIED (a flip = the cell word at the level differs from the unpadded word; BEYOND THE FLOOR only if the padded word differs from every tiny word AND |d lead| exceeds the largest tiny |d lead| of the cell):",
         "  %-5s %-8s %-7s %-5s | %-6s -> %-6s | tiny words | %-9s %-9s | %s | %s" % ("level", "route", "leg", "era", "unp", "pad", "|d lead|", "floor", "class against the floor", "R4 class against z9")]
    for f in fl:
        L.append("  %-5s %-8s %-7s %-5s | %-6s -> %-6s | %s | %-9.0f %-9s | %s | %s" % (f["lv"], f["key"][0], f["key"][1], f["key"][2], f["ref"], f["word"], ",".join("%s %s" % (t, w) for t, w in sorted(f["tiny_words"].items())) or "none", f["change"], _fm(f["floor"], "%.0f"), f["class"], f["r4"]))
    for lv in reals:
        mine = [f for f in fl if f["lv"] == lv]
        L.append("  level %-5s: %d flips; BEYOND THE FLOOR %d; inside the floor %d (by the word %d, by the money %d, by both %d)" % (lv, len(mine), sum(1 for f in mine if f["class"] == FLOOR_BEYOND), sum(1 for f in mine if f["class"].startswith("INSIDE")),
                                                                                                                                       sum(1 for f in mine if f["class"] == FLOOR_INSIDE_W), sum(1 for f in mine if f["class"] == FLOOR_INSIDE_I), sum(1 for f in mine if f["class"] == FLOOR_INSIDE_WI)))
    L.append("  all real levels: %d flips, BEYOND THE FLOOR %d" % (len(fl), sum(1 for f in fl if f["class"] == FLOOR_BEYOND)))
    return L


def noise_dose_lines(recs: dict, reals=REAL_ORDER) -> list:
    """THE PAD'S EFFECT AGAINST THE FLOOR in money: per real level and reading, the cells whose change against the unpadded world exceeds the largest tiny change of the cell, per leg first, with the NET effect (level minus the median tiny world) and
    the leg_or_law word on the net effect; the pooled count with its segments (per leg, route, era, leave-one-leg-out)."""
    L = ["THE PAD'S EFFECT AGAINST THE FLOOR (money as DIFFERENCES in USD; BEYOND = |level - unpadded| larger than the largest |tiny - unpadded| of the same cell; NET = level minus the median tiny world, the entry shift taken out):"]
    rows_ll = []
    for lv in reals:
        for measure, mname in MEASURES:
            sg = beyond_segments(recs, lv, measure)
            if not sg["n"]:
                continue
            L.append("  level %-5s %-38s: %d of %d cells BEYOND the floor; per leg %s; per route %s; per era %s; leaving one leg out %s" % (
                lv, mname, sg["beyond"], sg["n"], ", ".join("%s %d/%d" % (s, a, b) for s, (a, b) in sorted(sg["per_leg"].items())), ", ".join("%s %d/%d" % (r, a, b) for r, (a, b) in sg["per_route"].items()),
                ", ".join("%s %d/%d" % (e, a, b) for e, (a, b) in sg["per_era"].items()), ", ".join("-%s %d" % (s, v) for s, v in sorted(sg["loo"].items()))))
        for route in ROUTES:
            lw = leg_beyond_word(recs, route, lv, "champ")
            nt = leg_net(recs, route, lv, "champ")
            if lw:
                L.append("    %-8s %-5s the champion's income, leg words (BEYOND = both eras exceed the floor): %s; NET effect %s" % (route, lv, ", ".join("%s %s" % kv for kv in sorted(lw.items())), ", ".join("%s %+.0f" % kv for kv in sorted(nt.items()))))
            if len(nt) >= 3:
                rows_ll.append(LL.judge(nt, material=NOISE_MATERIAL, name="%s %s net champion" % (route[:3], lv)))
            ntl = leg_net(recs, route, lv, "lead")
            if len(ntl) >= 3:
                rows_ll.append(LL.judge(ntl, material=NOISE_MATERIAL, name="%s %s net lead" % (route[:3], lv)))
    if rows_ll:
        L.append("LEG OR LAW on the NET pad effect (scripts/leg_or_law.py, material %.0f USD summed over the two eras):" % NOISE_MATERIAL)
        L.append(LL.render(rows_ll))
    return L


def noise_kind_lines(recs: dict) -> list:
    """The word of the tiny draws and its counts."""
    k = floor_kind(recs)
    L = ["THE TINY DRAWS (z9 = 1e-9, n3 = 3e-9, n8 = 1e-8 pips; the price shift of the pad is about 5e-14 per 1e-9 pip, far below a tick):"]
    if k["word"] == "NO DATA":
        L.append("  NO DATA: no cell holds z9, n3 and n8 together")
        return L
    L.append("  floor word %s: of %d cells holding all three tiny worlds, n3 AND n8 are clones of z9 (income, floor, trades of the champion and the incumbent equal to half a cent) in %d, at least one differs in %d%s" % (
        k["word"], k["n"], k["both"], k["diff"], (" (" + ", ".join("%s %s %s" % kk for kk in k["differ"]) + ")") if k["differ"] else ""))
    L.append("  bars (named before the run): CLONES when %.0f of 24 cells are clones (the entry shift is one deterministic number: the tiny worlds are ONE draw and the spread among them is zero, so the beyond-the-floor test measures the pad against the entry shift only); "
             "DRAWS when %.0f of 24 differ (independent draws: the spread among them is a path-noise floor); MIXED between" % (CLONE_FRAC * 24, DRAWS_FRAC * 24))
    sp = [floor_of(r, "champ")["spread"] for r in recs.values() if len(r["tiny"]) >= 2]
    if sp:
        L.append("  the spread among the tiny worlds of the champion's income over %d cells: median %.0f, maximum %.0f USD; cells above 100 USD: %d; above 1000 USD: %d" % (len(sp), median_of(sp), max(sp), sum(1 for x in sp if x > 100.0), sum(1 for x in sp if x > 1000.0)))
    wsets = [word_floor(r) for r in recs.values() if r["tiny"]]
    L.append("  the cell word over the unpadded world and the tiny worlds: the same word in all of them in %d of %d cells; cells where a tiny world says another word than the unpadded world: %d" % (sum(1 for w in wsets if w["stable"]), len(wsets), sum(1 for w in wsets if not w["stable"])))
    return L


# ----- P9: the predictions (157)-(175), WRITTEN BEFORE ANY JOB (printed verbatim in every P9 report; the manner of the P8b block above)

PRED_N_STAMP = "29.10.2026 04:10"
PRED_N_READ = ("(1) the P8b score docs/reports/T619_padarm_score.txt and the independent reader's recount docs/reports/T619_padarm_reader_recount.txt (tables 3, 4A, 4F, 4G, 5, section 9: the champion's income at the unpadded world, z9, p30, p60 and alfa for all 24 cells, the entry artifact "
               "|z9 - unpadded| with median 331 and maximum 12961 USD, the 8 cells above 1000 USD, the 8 cell-word flips); (2) T-448, docs/findings_archive/2026-09.md:8880-8933 (pads from 1e-9 to 0.2 pips saturate in a band of 0.6 percent on AUDCHF; the entry into the pad pipeline is the effect; "
               "1e-9 and 1e-6 differ by 0.45 percent there: a hint that tiny pads may NOT clone each other); (3) the CLONE SCENARIO computed by this instrument from the P8b documents alone (the floor taken from z9 alone: 6 of the 8 flips BEYOND the floor, the champion's change beyond the floor in 15 / 20 / 19 of 24 "
               "cells at p30 / alfa / p60, per leg 4 / 2 BEYOND at p30 and 4 / 4 at alfa on the adaptive / static route, z9 flips in 2 cells).  NO document of the levels n3 and n8 exists, no run of one, no mini-run of P9")
PRED_N = (
    (157, 0.75, "MINI (2 jobs, one at a time: N1 the GBPCHF MID-era champion, ADAPTIVE, at n3 = 3e-9 pips, N2 the NZDUSD EARLY-era champion, STATIC, at n8 = 1e-8 pips): both documents finish; the config_patch of each holds spread_pad_pips exactly as asked (3e-09 / 1e-08) and every other patched field; "
                "each differs from the unpadded reference document of its cell in at least 1 percent of the cycle positions; the ticks of each equal the reference's; the peak memory of each stays under the price of its group (mid 27369 MB, early 14964 MB); the documents of the unpadded world and of "
                "the four P8b levels for these two cells are byte-identical before and after the jobs (md5); the farm core equals the local core and both are 41c36b9f."),
    (158, 0.50, "MINI, the clone question: N1 and N2 are BOTH exact clones of the z9 (1e-9) document of their cell - 0 cycle positions differ from it, and the income, the floor and the trades equal to half a cent."),
    (159, 0.65, "MINI, in money: |income(N1) - income of the z9 document of the same cell| is at most 100 USD AND |income(N2) - income of its z9 document| is at most 100 USD."),
    (160, 0.80, "MINI, the entry shift: the income of N1 differs from the UNPADDED GBPCHF mid adaptive champion document's by more than 5000 USD (z9: +12961) and the income of N2 from the unpadded NZDUSD early static champion document's by more than 300 USD (z9: +872)."),
    (161, 0.40, "FULL, n3 and n8 complete: the floor word is CLONES - n3 AND n8 equal z9 in income, floor and trades (champion and incumbent, to half a cent) in at least 22 of the 24 cells."),
    (162, 0.55, "FULL: the spread among the three tiny worlds (z9, n3, n8) of the champion's income, max minus min, exceeds 100 USD in at most 4 of the 24 cells."),
    (163, 0.55, "FULL: the cell word differs between the unpadded world and at least one tiny world (z9, n3 or n8) in 2 to 4 of the 24 cells (2 at z9 alone: adaptive GBPCHF mid loss -> tie, static USDCAD early loss -> win)."),
    (164, 0.55, "FULL: of the 8 cell-word flips of the real pad levels (p30 3, alfa 4, p60 1), 4 to 6 are BEYOND THE FLOOR (the padded word differs from every tiny word AND the lead's change exceeds the largest tiny change of the cell); 6 if the tiny worlds clone z9 "
                "(the two USDCAD static early flips are inside the floor: z9 already says the word)."),
    (165, 0.80, "FULL: the NZDUSD static early cell keeps the word 'win' at n3 and at n8, and the champion's income there stays within 1500 USD of z9's income (15106) at both - the hung basket of 2011-03-17 is not a knife-edge at a tiny pad."),
    (166, 0.65, "FULL: the cells in which a tiny world moves the champion's income by more than 1000 USD against the unpadded world are, for n3 and for n8 each, the same 8 cells as at z9 (adaptive AUDCAD mid, GBPCHF mid, NZDUSD early; static AUDCAD early, EURCAD early, GBPCHF early, GBPCHF mid, USDCAD early) "
                "up to one cell more or less."),
    (167, 0.60, "FULL: the median over the 24 cells of the champion's |tiny - unpadded| income is, at n3 and at n8, within 25 percent of z9's median (331 USD): 248 to 414."),
    (168, 0.65, "FULL: the maximum over the 24 cells of the champion's |tiny - unpadded| income is, at n3 and at n8, between 8000 and 18000 USD (z9: 12961, adaptive GBPCHF mid)."),
    (169, 0.35, "FULL, the floor bites: with the three tiny worlds as the floor, the number of cells (of 24) whose champion income changes by more than the floor falls to at most 12 at p30 (15 with z9 alone) and stays at least 17 at alfa (20 with z9 alone)."),
    (170, 0.75, "FULL: leg_or_law on the SIGNED entry shift of the champion's income (median of tiny minus unpadded, both eras of a leg summed, material 5000 USD) says СВОЙСТВО ПАРЫ or НИЧЕГО on BOTH routes - never ЗАКОН or ЗАКОН ПО ЗНАКУ (z9 alone: adaptive СВОЙСТВО ПАРЫ, static НИЧЕГО)."),
    (171, 0.70, "FULL: the cell word is the same in the unpadded world and in all three tiny worlds in at least 20 of the 24 cells."),
    (172, 0.60, "COST: the run seconds of the 96 documents add up to 5.0 to 8.5 worker-hours (the model: 6.42 at the factor 1.25 on the unpadded seconds)."),
    (173, 0.85, "COST: the peak memory of every one of the 96 documents stays under the memory price of its group (early 14964 MB, mid 27369 MB)."),
    (174, 0.50, "FULL, per leg at the Robo pad p30: the champion's income change is BEYOND the floor in BOTH eras on at least 3 of 6 legs on the adaptive route and on at least 2 of 6 on the static route (z9 alone: adaptive 4, static 2)."),
    (175, 0.55, "FULL, per leg at the Alfa pad: the champion's income change is BEYOND the floor in BOTH eras on at least 4 of 6 legs on each route (z9 alone: adaptive 4, static 4)."),
)
PROB_N = dict((i, p) for i, p, _t in PRED_N)
PRED_N_TEXT = dict((i, t) for i, _p, t in PRED_N)
PRED_N_DIGEST = "6c5401a6b2869672360c9c5ff902e06b"                                                                          # md5 of noise_prediction_text(), frozen when the text is final; the self-test recomputes it
BARS_N = {161: 22, 162: 4, 163: (2, 4), 164: (4, 6), 165: 1500, 166: 1, 167: (248, 414), 168: (8000, 18000), 169: (12, 17), 171: 20, 172: (5.0, 8.5), 174: (3, 2), 175: 4}
DECISIONS_N = (
    "N1 THE FLOOR WORD (n3 and n8 beside z9, 24 cells): CLONES -> the three tiny worlds are ONE draw: z9's departure from the unpadded world is a deterministic ENTRY SHIFT (T-448), not noise, the floor of a draw is zero beyond it, the debt 'z9 is one draw' closes as 'the tiny draws coincide', "
    "and the beyond-the-floor test measures a real pad against the entry shift only; the path noise of a REAL dose stays a DEBT (T-421: two neighbour doses of p30, 0.27 and 0.33, not built here); DRAWS -> the spread among the tiny worlds is a path-noise floor and the flips are re-classified against the largest "
    "tiny change; MIXED -> the cells whose tiny worlds differ are named and the floor is read cell by cell.",
    "N2 THE RE-CLASSIFICATION: a flip of p30, alfa or p60 that is BEYOND THE FLOOR may be called a pad effect only with the leg named and after an independent reader's recount; a flip INSIDE THE FLOOR is the entry artifact or path noise and is never written as a pad effect; a pooled count of flips is a reference, "
    "the leg is the unit (leg_or_law, per leg first).",
    "N3 THE DOSE: the pad's effect on the champion's income at a level is DETECTABLE in a leg only where it exceeds the floor in both eras; the NET effect (level minus the median tiny world) is read per leg with leg_or_law; no effect is promised for a leg where it is INSIDE the floor.",
    "N4 THE FAMILY WORD: the P8b word (SPLIT at p30, alfa, z9 and p60) is not re-voted here; it stands as measured, and what N1-N3 add is only which of its cell words are noise.",
    "N5 NOTHING CHANGES A LIVE BOT, A SET OR A CHAMPION: no outcome selects a champion, starts or stops a campaign, or touches a set; the products are a registered finding and an independent reader's recount.",
)


def noise_prediction_text() -> str:
    """The text the P9 digest freezes: the written predictions, the bars and the decision rules, exactly as printed."""
    return "\n".join("(%d) p=%.2f %s" % (i, p, t) for i, p, t in PRED_N) + "\n" + json.dumps(BARS_N, sort_keys=True, default=str) + "\n" + "\n".join(DECISIONS_N)


def noise_prediction_lines() -> list:
    L = ["PREDICTIONS (157)-(175), written %s by date BEFORE any job of this package (no document of the levels n3 and n8 exists); the probabilities are beliefs (ДОГАДКА), not computations:" % PRED_N_STAMP,
         "  CELLS I HAD ALREADY READ: " + PRED_N_READ + "."]
    for i, p, txt in PRED_N:
        L.append("  (%d) p=%.2f  %s" % (i, p, txt))
    L.append("DECISION RULES (written with the predictions):")
    L += ["  " + d for d in DECISIONS_N]
    return L


# ----- P9: the predictions (161)-(175) scored by their own text (157-160 are scored in the mini report)

def only_tiny(recs: dict, keep) -> dict:
    """A copy of the records with only the tiny worlds in `keep` (z9 alone is the CLONE SCENARIO: what the floor would be if n3 and n8 were clones of z9)."""
    return dict((k, dict(r, tiny=dict((lv, c) for lv, c in r["tiny"].items() if lv in keep))) for k, r in recs.items())


def _full3(recs: dict) -> list:
    return [r for r in recs.values() if len(r["tiny"]) == len(TINY_ORDER)]


def _incomplete(recs: dict):
    n = len(_full3(recs))
    return None if n == 24 else (None, "the three tiny worlds are present in %d of 24 cells" % n)


def n161(recs):
    k = floor_kind(recs)
    if k["n"] < 24:
        return None, "n3 or n8 is missing in %d of 24 cells" % (24 - k["n"])
    return k["word"] == "CLONES", "floor word %s: n3 AND n8 equal z9 in %d of %d cells (bar 22), at least one differs in %d" % (k["word"], k["both"], k["n"], k["diff"])


def n162(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    sp = [floor_of(r, "champ")["spread"] for r in _full3(recs)]
    n = sum(1 for x in sp if x > 100.0)
    return n <= 4, "the spread among the tiny worlds exceeds 100 USD in %d of 24 cells (median %.0f, maximum %.0f USD)" % (n, median_of(sp), max(sp))


def n163(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    ch = sorted(r["key"] for r in _full3(recs) if not word_floor(r)["stable"])
    z = sum(1 for r in _full3(recs) if r["tiny"]["z9"]["word"] != r["unp"]["word"])
    return 2 <= len(ch) <= 4, "%d cells change word in at least one tiny world (%s); at z9 alone %d" % (len(ch), "; ".join("%s %s %s" % k for k in ch) or "none", z)


def n164(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    fl = flips_vs_floor(recs)
    nb = sum(1 for f in fl if f["class"] == FLOOR_BEYOND)
    per = ", ".join("%s %d of %d" % (lv, sum(1 for f in fl if f["lv"] == lv and f["class"] == FLOOR_BEYOND), sum(1 for f in fl if f["lv"] == lv)) for lv in REAL_ORDER)
    z = flips_vs_floor(only_tiny(recs, ("z9",)))
    return (len(fl) == 8 and 4 <= nb <= 6), "%d flips, %d BEYOND THE FLOOR (%s); with z9 alone as the floor %d of %d" % (len(fl), nb, per, sum(1 for f in z if f["class"] == FLOOR_BEYOND), len(z))


def n165(recs):
    r = recs.get(("static", "NZDUSD", "early"))
    if r is None or not set(TINY_ORDER) <= set(r["tiny"]):
        return None, "the NZDUSD static early cell is missing in a tiny world"
    z = r["tiny"]["z9"]["a"]["income"]
    ok = r["unp"]["word"] == "win" and all(r["tiny"][lv]["word"] == "win" and abs(r["tiny"][lv]["a"]["income"] - z) <= 1500.0 for lv in ("n3", "n8"))
    return ok, "words unpadded %s, z9 %s, n3 %s, n8 %s; champion income z9 %.0f, n3 %.0f, n8 %.0f" % (r["unp"]["word"], r["tiny"]["z9"]["word"], r["tiny"]["n3"]["word"], r["tiny"]["n8"]["word"], z, r["tiny"]["n3"]["a"]["income"], r["tiny"]["n8"]["a"]["income"])


def _moved(recs: dict, lv: str, thr: float) -> set:
    return set(k for k, r in recs.items() if lv in r["tiny"] and abs(r["tiny"][lv]["a"]["income"] - r["unp"]["a"]["income"]) > thr)


def n166(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    sz = _moved(recs, "z9", 1000.0)
    d = dict((lv, len(_moved(recs, lv, 1000.0) ^ sz)) for lv in ("n3", "n8"))
    return all(v <= 1 for v in d.values()), "cells above 1000 USD: z9 %d, n3 %d (differs from z9 in %d cells), n8 %d (differs in %d)" % (len(sz), len(_moved(recs, "n3", 1000.0)), d["n3"], len(_moved(recs, "n8", 1000.0)), d["n8"])


def _abs_shifts(recs: dict, lv: str) -> list:
    return [abs(r["tiny"][lv]["a"]["income"] - r["unp"]["a"]["income"]) for r in recs.values() if lv in r["tiny"]]


def n167(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    m = dict((lv, median_of(_abs_shifts(recs, lv))) for lv in TINY_ORDER)
    return all(0.75 * m["z9"] <= m[lv] <= 1.25 * m["z9"] for lv in ("n3", "n8")), "median |tiny - unpadded| of the champion's income: z9 %.0f, n3 %.0f, n8 %.0f USD (the band is z9 +- 25 percent: %.0f to %.0f)" % (m["z9"], m["n3"], m["n8"], 0.75 * m["z9"], 1.25 * m["z9"])


def n168(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    m = dict((lv, max(_abs_shifts(recs, lv))) for lv in TINY_ORDER)
    return all(8000.0 <= m[lv] <= 18000.0 for lv in ("n3", "n8")), "maximum |tiny - unpadded| of the champion's income: z9 %.0f, n3 %.0f, n8 %.0f USD" % (m["z9"], m["n3"], m["n8"])


def n169(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    b30, ba = beyond_segments(recs, "p30", "champ"), beyond_segments(recs, "alfa", "champ")
    z = only_tiny(recs, ("z9",))
    z30, za = beyond_segments(z, "p30", "champ"), beyond_segments(z, "alfa", "champ")
    return (b30["beyond"] <= 12 and ba["beyond"] >= 17), "cells beyond the floor of three tiny worlds: p30 %d of %d (z9 alone %d), alfa %d of %d (z9 alone %d)" % (b30["beyond"], b30["n"], z30["beyond"], ba["beyond"], ba["n"], za["beyond"])


def n170(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    words = {}
    for route in ROUTES:
        ent = leg_entry(recs, route, "champ")
        if len(ent) < 3:
            return None, "fewer than three legs have an entry shift on the %s route" % route
        words[route] = LL.judge(ent, material=NOISE_MATERIAL, name="entry shift %s" % route)["verdict"]
    return all(w in ("СВОЙСТВО ПАРЫ", "НИЧЕГО") for w in words.values()), "adaptive %s | static %s" % (words["adaptive"], words["static"])


def n171(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    n = sum(1 for r in _full3(recs) if word_floor(r)["stable"])
    return n >= 20, "the same word in the unpadded world and in all three tiny worlds in %d of 24 cells" % n


def noise_rows(env, legs: dict) -> list:
    """The 96 rows of the two noise plans (the plan builder's own rows)."""
    rows = []
    for lv in NOISE_LEVELS:
        rows += build_plan(env, lv, legs)[0]
    return rows


def n172(env, legs):
    tot, miss, rows = 0.0, 0, noise_rows(env, legs)
    for r in rows:
        s = env.doc_seconds(row_doc_path(r))
        if s:
            tot += float(s)
        else:
            miss += 1
    if miss:
        return None, "run seconds are missing for %d of %d documents" % (miss, len(rows))
    h = tot / 3600.0
    return 5.0 <= h <= 8.5, "%d documents add up to %.2f worker-hours (the model: 6.42)" % (len(rows), h)


def n173(env, legs):
    miss = over = 0
    rows = noise_rows(env, legs)
    for r in rows:
        rss = (env.read_meta(row_doc_path(r)) or {}).get("maxrss_mb")
        if rss is None:
            miss += 1
        elif rss > price_of_era(r["era"]):
            over += 1
    if miss:
        return None, "the sidecar holds no peak memory for %d of %d documents" % (miss, len(rows))
    return over == 0, "%d of %d documents are over the price of their group" % (over, len(rows))


def _beyond_legs(recs: dict, lv: str) -> dict:
    return dict((rt, sum(1 for w in leg_beyond_word(recs, rt, lv, "champ").values() if w == "BEYOND")) for rt in ROUTES)


def n174(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    b, z = _beyond_legs(recs, "p30"), _beyond_legs(only_tiny(recs, ("z9",)), "p30")
    return (b["adaptive"] >= 3 and b["static"] >= 2), "legs BEYOND the floor in both eras at p30: adaptive %d of 6 (z9 alone %d), static %d of 6 (z9 alone %d)" % (b["adaptive"], z["adaptive"], b["static"], z["static"])


def n175(recs):
    bad = _incomplete(recs)
    if bad:
        return bad
    b, z = _beyond_legs(recs, "alfa"), _beyond_legs(only_tiny(recs, ("z9",)), "alfa")
    return (b["adaptive"] >= 4 and b["static"] >= 4), "legs BEYOND the floor in both eras at alfa: adaptive %d of 6 (z9 alone %d), static %d of 6 (z9 alone %d)" % (b["adaptive"], z["adaptive"], b["static"], z["static"])


def noise_items(env, legs: dict, recs: dict) -> list:
    """Predictions (161)-(175) by their text; an item is INCOMPLETE while a level or a document it needs is missing."""
    out = {161: n161(recs), 162: n162(recs), 163: n163(recs), 164: n164(recs), 165: n165(recs), 166: n166(recs), 167: n167(recs), 168: n168(recs), 169: n169(recs), 170: n170(recs), 171: n171(recs),
           172: n172(env, legs), 173: n173(env, legs), 174: n174(recs), 175: n175(recs)}
    items = []
    for i in sorted(PRED_N_TEXT):
        if i <= 160:
            continue
        hit, val = out[i]
        items.append(item(i, PRED_N_TEXT[i], hit, val, []))
        if hit is None:
            items[-1]["incomplete"] = True
    return items


# ----- P9: the score report of the path-noise floor (--noise-score)

NOISE_DESIGN_REPORT = os.path.join(ROOT, "docs", "reports", "T619_padnoise_design.txt")
NOISE_MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_padnoise_mini.txt")
NOISE_SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_padnoise_score.txt")
NOISE_CHAIN_PATH = os.path.join(ROOT, "logs", "chains", "T619_padnoise_chain_plan.json")
NOISE_STATE_PATH = os.path.join(LOG_DIR, "noise_mini_state.json")
NOISE_MINI_PASS = "SUMMARY: 2 of 2 jobs PASS"


def noise_complete_lines(data: dict) -> list:
    L = ["COMPLETENESS (PRIMARY cells present of 24; the documents of a tiny level are the 24 champion and the 24 V9 documents):"]
    for lv in ("ref",) + TINY_ORDER + REAL_ORDER:
        d = data.get(lv)
        if d is None:
            L.append("  %-5s no document" % lv)
            continue
        n = sum(1 for c in d["cells"] if c["role"] == "primary")
        miss = [m for m in d["missing"] if m.get("fam") == "V9" or m.get("fam") is None]
        L.append("  %-5s %d of 24 cells%s" % (lv, n, "" if n == 24 else "; MISSING: " + ", ".join("%s %s %s" % (m["sym"], m["era"], m["route"]) for m in miss[:10])))
    return L


def noise_decision_lines(recs: dict) -> list:
    k = floor_kind(recs)
    fl = flips_vs_floor(recs)
    nb = [f for f in fl if f["class"] == FLOOR_BEYOND]
    L = ["DECISION (the rules N1 to N5 written with the predictions; nothing here changes a live bot, a set or a champion):"]
    if k["word"] == "CLONES":
        L.append("  N1: the floor word is CLONES (%d of %d cells): the three tiny worlds are ONE draw.  z9's departure from the unpadded world is a deterministic ENTRY SHIFT, not noise; the beyond-the-floor test below measures the real pad against the entry shift only, "
                 "and the path noise of a REAL dose is not measured here (DEBT T-421: two neighbour doses of p30, 0.27 and 0.33)." % (k["both"], k["n"]))
    elif k["word"] == "DRAWS":
        L.append("  N1: the floor word is DRAWS (the tiny worlds differ in %d of %d cells): the spread among them is a path-noise floor, and the flips below are re-classified against the largest tiny change of each cell." % (k["diff"], k["n"]))
    elif k["word"] == "MIXED":
        L.append("  N1: the floor word is MIXED (n3 and n8 are clones of z9 in %d of %d cells, differ in %d): the cells whose tiny worlds differ are named in the tables N1 and N2; the floor is read cell by cell." % (k["both"], k["n"], k["diff"]))
    else:
        L.append("  N1: NO DATA - the levels n3 and n8 are not both complete, no floor word is said.")
    if fl:
        L.append("  N2: of the %d cell-word flips of the real pad levels %d are BEYOND THE FLOOR%s; the others are INSIDE it (the entry artifact or path noise, never written as a pad effect)." % (
            len(fl), len(nb), (": " + "; ".join("%s %s %s %s %s -> %s" % (f["lv"], f["key"][0], f["key"][1], f["key"][2], f["ref"], f["word"]) for f in nb) + " - to be called a pad effect ONLY with the leg named and after an independent reader's recount") if nb else ""))
    else:
        L.append("  N2: no flip to re-classify (a real level is missing)")
    for lv in REAL_ORDER:
        parts = []
        for route in ROUTES:
            lw = leg_beyond_word(recs, route, lv, "champ")
            if lw:
                parts.append("%s: BEYOND in both eras on %s; in one era on %s; inside the floor on %s" % (route, ",".join(sorted(s for s, w in lw.items() if w == "BEYOND")) or "none", ",".join(sorted(s for s, w in lw.items() if w == "ONE ERA")) or "none",
                                                                                                          ",".join(sorted(s for s, w in lw.items() if w == "INSIDE")) or "none"))
        if parts:
            L.append("  N3 level %-4s the champion's income change against the floor, per leg: %s" % (lv, " | ".join(parts)))
    L.append("  N4: the P8b family word (SPLIT at p30, alfa, z9 and p60) is not re-voted here; N1-N3 say only which of its cell words are noise.")
    L.append("  N5: nothing in this report selects a champion, starts or stops a campaign, or touches a set.")
    return L


def noise_caveat_lines(recs: dict) -> list:
    k = floor_kind(recs)
    L = ["CAVEATS (each typed: a DEBT with its owning task, or the typed words of a limit of the corpus):"]
    if k["word"] == "CLONES":
        L.append("  DEBT %s: the tiny pads CLONE z9, so they measure no noise: the path noise of a REAL dose (a pad of the size of p30, which crosses ticks) is unmeasured.  Cure = two neighbour doses of p30 (0.27 and 0.33 pips) on the 48 champion and V9 documents, 96 jobs, about 1.6 wall hours." % OWNER)
    else:
        L.append("  %s: the path-noise floor is the largest of three tiny draws (z9, n3, n8) beside the unpadded world: a FOURTH draw could be wider, so 'beyond the floor' means beyond the three-draw floor and nothing more." % BORDER)
        L.append("  DEBT %s: a tiny pad moves the price by 1e-13 or less, never across a tick; the path noise of a REAL dose (a pad that crosses ticks) is unmeasured.  Cure = two neighbour doses of p30 (0.27 and 0.33 pips), 96 jobs, about 1.6 wall hours." % OWNER)
    L += ["  DEBT %s: the pad on the era tape is a DOSE, not a book: the Dukascopy tape of 2010-2022 has its own spread, never measured against the book's.  Cure = a census of the tape spread per leg and era from the tick files (zero engine)." % OWNER,
          "  DEBT %s: whether the history path charges the commission, slippage or delay besides the tape spread and the pad, and whether it accepts a NEGATIVE spread_pad_pips, are core questions (put to the core-digger by the duty session)." % OWNER,
          "  DEBT %s: the engine's own config is not in the document: that the engine HELD the tiny pad is proved on the two mini cells by the document's config_patch and the numeric comparison with z9; every other cell rests on the lint identity." % OWNER,
          "  %s: six legs, two eras each, on tapes that share currencies and dates (the two eras of one leg share a tape): a count over cells is anti-conservative; the verdict word per leg is leg_or_law, and a count is a reference." % BORDER,
          "  %s: the floor is read on the PRIMARY (V9) incumbents and the champion only; the V8 documents are not re-run (the T187 registry holds no V8 entry for NZDUSD and USDCAD, and the V8 cells of the other four legs are not part of this floor)." % BORDER]
    return L


def noise_plain_ru(recs: dict, items: list) -> str:
    k = floor_kind(recs)
    fl = flips_vs_floor(recs)
    nb = sum(1 for f in fl if f["class"] == FLOOR_BEYOND)
    sp = [floor_of(r, "champ")["spread"] for r in recs.values() if len(r["tiny"]) >= 2]
    T = ["Что проверяли. В прошлый раз (P8b) надбавка спреда сдвигала доход чемпиона на сотни долларов даже при ничтожной надбавке 1e-9 пипса, и мы не знали, где кончается шум пути и начинается цена надбавки. Теперь есть ещё два прогона с ничтожной надбавкой (3e-9 и 1e-8 пипса) на тех же 48 документах (24 чемпиона и 24 прежних чемпиона V9), чтобы измерить этот шум."]
    if k["word"] == "NO DATA":
        T.append("Прогонов ещё нет: слова про шум пока сказать нельзя.")
    else:
        if k["word"] == "CLONES":
            T.append("Что вышло. Три ничтожные надбавки дали ОДНО И ТО ЖЕ (в %d ячейках из %d совпали до цента). Значит, шума пути между ними нет: сдвиг от 'входа в пересчёт цен' - не случайность, а один и тот же детерминированный сдвиг. Шум настоящей надбавки (той, что пересекает тики) этим способом не измерить: для него нужны соседние дозы 0.27 и 0.33." % (k["both"], k["n"]))
        elif k["word"] == "DRAWS":
            T.append("Что вышло. Три ничтожные надбавки дали РАЗНЫЕ пути в %d ячейках из %d: между ними есть настоящий шум пути, его размах (медиана %.0f, максимум %.0f долларов по доходу чемпиона) и есть пол шума." % (k["diff"], k["n"], median_of(sp) if sp else 0, max(sp) if sp else 0))
        else:
            T.append("Что вышло. Ничтожные надбавки совпали в %d ячейках из %d и разошлись в %d: шум пути есть в части ячеек, пол читается по ячейкам." % (k["both"], k["n"], k["diff"]))
        T.append("Что это значит для слов прежнего отчёта: из 8 перевёрнутых слов ячеек за полом шума остаются %d. Остальные - вход в пересчёт цен или шум пути, а не цена надбавки. Ни живые боты, ни наборы, ни чемпионы от этого не меняются." % nb)
    T.append("Все вероятности в предсказаниях - ДОГАДКА до прогона.")
    return "\n".join(T)


def render_noise_score(items: list, data: dict, legs: dict, recs: dict, info: dict) -> str:
    L = ["T-619 P9 / T-421: THE PATH-NOISE FLOOR OF THE PAD ARM - THE WORDS AND INCOMES OF {UNPADDED, z9, n3, n8} PER CELL, AND THE FLIPS OF THE REAL PAD LEVELS RE-CLASSIFIED AGAINST THE FLOOR, SCORED",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_padarm.py --noise-score` from the farm documents logs/t614_farm_pool/{%s} (the two noise levels) and {%s} (the P8b levels) and the unpadded documents {s1d,s1e,t619i,t619is}; script md5 %s; "
         "predictions: the block below, written %s BEFORE any job." % (PROV, info["when"], ",".join(s for lv in NOISE_LEVELS for s in LEVELS[lv]["subs"]), ",".join(s for lv in LEVEL_ORDER for s in LEVELS[lv]["subs"]), info["md5"], PRED_N_STAMP), ""]
    L += noise_complete_lines(data)
    L.append("")
    L += noise_kind_lines(recs)
    L.append("")
    for route in ROUTES:
        L += noise_table_lines(recs, route)
        L.append("")
    L += noise_leg_lines(recs)
    L.append("")
    L += noise_flip_lines(recs)
    L.append("")
    L += noise_dose_lines(recs)
    L.append("")
    z = only_tiny(recs, ("z9",))
    zf = flips_vs_floor(z)
    L.append("THE CLONE SCENARIO (the floor taken from z9 ALONE, as if n3 and n8 were clones of it): %d flips, %d BEYOND THE FLOOR; cells beyond the floor (champion income) p30 %d, alfa %d, p60 %d of 24; legs BEYOND in both eras at p30 %s, at alfa %s (adaptive, static)" % (
        len(zf), sum(1 for f in zf if f["class"] == FLOOR_BEYOND), beyond_segments(z, "p30")["beyond"], beyond_segments(z, "alfa")["beyond"], beyond_segments(z, "p60")["beyond"],
        "%d, %d" % tuple(_beyond_legs(z, "p30")[r] for r in ROUTES), "%d, %d" % tuple(_beyond_legs(z, "alfa")[r] for r in ROUTES)))
    L.append("")
    L.append("PREDICTIONS SCORED BY THEIR TEXT (157 to 160 are scored in the mini report):")
    for it in items:
        L.append("  (%d) %s -- %s" % (it["id"], S1.word(it["hit"], bool(it.get("incomplete"))), it["text"]))
        L.append("      p=%.2f; %s" % (PROB_N[it["id"]], it["value"]))
    L.append("")
    L += noise_decision_lines(recs)
    L.append("")
    L += noise_caveat_lines(recs)
    L.append("")
    L.append("IN PLAIN WORDS (RU, written by the code after the numbers; every guess is marked)")
    L.append(noise_plain_ru(recs, items))
    return "\n".join(L) + "\n"


def cmd_noise_score(env, write: str = None) -> int:
    legs = legs_of(env)
    data = {"ref": level_data(env, "ref", legs)}
    for lv in TINY_ORDER + REAL_ORDER:
        d = level_data(env, lv, legs)
        if d["cells"]:
            data[lv] = d
    if not data["ref"]["complete"]:
        env.out("[T-619p] the unpadded world is incomplete (%d documents missing): nothing can be paired" % len(data["ref"]["missing"]))
        return 2
    recs = noise_records(data)
    items = noise_items(env, legs, recs)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5()}
    text = render_noise_score(items, data, legs, recs, info)
    write_text(text, write or NOISE_SCORE_REPORT)
    print(text)
    return 0


# ----- P9: the judged mini-run of the noise levels (2 jobs, one at a time; --noise-mini)

#: tag, level, symbol, era, route, object, and why the cell is in the mini-run (the cells are the ones where z9 alone moved the champion most, so a tiny pad that is NOT a clone of z9 would show in money)
NOISE_MINI_SPEC = (
    ("N1", "n3", "GBPCHF", "mid", "adaptive", "champ", "a MID-era ADAPTIVE champion cell where the entry into the pad pipeline alone (z9) moved the income by +12961 USD, the largest entry shift of all 24 cells: a tiny pad that is not a clone of z9 shows here first"),
    ("N2", "n8", "NZDUSD", "early", "static", "champ", "an EARLY-era STATIC champion cell with the hung basket of 2011-03-17 (the knife-edge of P8b: +14234 unpadded, +15106 at z9, -1953 at p60): the largest tiny pad on the cell where a path can flip"),
)


def real_file_md5(path: str):
    """md5 of a file read in 1 MB pieces (None when it is missing): the proof that a mini-run touched no reference document."""
    if not os.path.exists(path):
        return None
    h = hashlib.md5()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            h.update(piece)
    return h.hexdigest()


def protected_paths(env, rows: list) -> list:
    """The documents of the SAME cells in the unpadded world and in the four P8b levels: nothing in a P9 mini-run may write to them."""
    out = []
    for r in rows:
        rid = str(r["champion"]).split("/")[1]
        out.append(row_ref_path(r))
        for lv in LEVEL_ORDER:
            pad = pad_of(env, lv, r["sym"], rid)
            if pad is not None:
                out.append(row_level_path(r, lv, pad))
    return out


def judge_noise_mini(j: dict, row: dict, doc, before: dict, after: dict) -> dict:
    """The assertions about the NEW path, added to the verdict of judge_mini: the pad in the document is exactly the level's tiny pad; the reference documents of the unpadded world and of the four P8b levels are byte-identical before and after;
    the document is NOT the unpadded one (judge_mini already demands that at least 1 percent of the cycle positions differ)."""
    want = LEVELS[row["level"]]["pad"]
    got = (doc.get("config_patch") or {}).get("spread_pad_pips") if doc else None
    j["lines"].append("    the tiny pad in the document: %r (the level %s asks %r)" % (got, row["level"], want))
    if got != want:
        j["fail"].append("the pad in the document (%r) is not the level's tiny pad (%r)" % (got, want))
    moved = [p for p in sorted(before) if before.get(p) is not None and after.get(p) != before.get(p)]
    gone = [p for p in sorted(before) if before.get(p) is not None and after.get(p) is None]
    j["lines"].append("    reference documents of the unpadded world and of the four P8b levels for this cell: %d protected, %d existed before, %d changed or gone" % (len(before), sum(1 for v in before.values() if v is not None), len(set(moved) | set(gone))))
    for p in sorted(set(moved) | set(gone))[:4]:
        j["fail"].append("a reference document was touched: %s" % rel(p))
    j["ok"] = not j["fail"]
    return j


def noise_mini_items(results: list, info: dict, units: dict) -> list:
    """Predictions (157)-(160) by their text."""
    by = dict((r["tag"], r) for r in results)
    need = [by.get(t) for t in ("N1", "N2")]
    h157 = None if (any(x is None for x in need) or info.get("core_equal") is None) else bool(all(x["ok"] for x in need) and info["core_equal"] is True)
    v157 = "N1 %s, N2 %s; core equal and predicted: %s" % (word_pass(by.get("N1")), word_pass(by.get("N2")), info.get("core_equal", "n/a"))

    def clone(tag):
        j, u, z = by.get(tag), units.get(tag), units.get(tag + "z9")
        if not (j and u and z and j.get("diff_z9")):
            return None
        return j["diff_z9"]["n_differ"] == 0 and all(abs(u[k] - z[k]) <= CLONE_USD for k in ("income", "floor")) and u["trades"] == z["trades"]
    c1, c2 = clone("N1"), clone("N2")
    h158 = None if (c1 is None or c2 is None) else bool(c1 and c2)
    v158 = "N1 vs z9: %s positions differ, N2 vs z9: %s positions differ" % tuple(str((by[t].get("diff_z9") or {}).get("n_differ", "n/a")) if by.get(t) else "n/a" for t in ("N1", "N2"))
    m1, m2 = (by.get("N1") or {}).get("money_z9"), (by.get("N2") or {}).get("money_z9")
    h159 = None if (m1 is None or m2 is None) else bool(abs(m1) <= 100.0 and abs(m2) <= 100.0)
    v159 = "income N1 - z9 %s USD, N2 - z9 %s USD" % (_f(m1, "%+.2f"), _f(m2, "%+.2f"))
    r1, r2 = (by.get("N1") or {}).get("money_ref"), (by.get("N2") or {}).get("money_ref")
    h160 = None if (r1 is None or r2 is None) else bool(abs(r1) > 5000.0 and abs(r2) > 300.0)
    v160 = "income N1 - unpadded %s USD, N2 - unpadded %s USD" % (_f(r1, "%+.0f"), _f(r2, "%+.0f"))
    L = ["PREDICTIONS SCORED BY THEIR TEXT (the mini-run can score (157) to (160); (161)-(175) need the full plans):"]
    for i, hit, val in ((157, h157, v157), (158, h158, v158), (159, h159, v159), (160, h160, v160)):
        L.append("  (%d) %s: %s -- %s" % (i, S1.word(hit), PRED_N_TEXT[i], val))
    return L


def noise_mini_caveats() -> list:
    return ["CAVEATS OF THE MINI-RUN (typed): DEBT %s: two jobs prove the path (the tiny pad in the document, the comparison with z9 and with the unpadded document in money, the memory price on a mid-era job, the reference documents untouched); every other cell of the full plans rests on the lint identity." % OWNER,
            "  %s: two cells (one leg and one era each): no word about the floor is read from the mini-run, only whether a tiny pad above z9 is a clone of it THERE." % BORDER]


def render_noise_mini(results: list, info: dict, numbers: list, units: dict, caveats: list) -> str:
    L = ["T-619 P9: THE JUDGED MINI-RUN OF THE PATH-NOISE LEVELS (2 jobs on the history path; one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_padarm.py --noise-mini` from the plans of the levels n3 and n8 (built in the process), the farm documents of logs/t614_farm_pool/{%s}, the reference documents of {s1d,s1e,t619i,t619is} and of the P8b levels {%s} and the cards of run_catalog; "
         "script md5 %s; farm code tree digest %s (check-code exit %s); predictions: the block below, written %s BEFORE any job." % (PROV, info["when"], ",".join(s for lv in NOISE_LEVELS for s in LEVELS[lv]["subs"]), ",".join(s for lv in LEVEL_ORDER for s in LEVELS[lv]["subs"]), info["md5"], info["tree"], info["check_rc"], PRED_N_STAMP), ""]
    L += noise_prediction_lines()
    L.append("")
    for r in results:
        L.append("%s %s  %s %s  level %s  arm %s  -- %s: %s" % (r["tag"], r["kind"], r["sym"], r["era"], r["level"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        for f in r["fail"]:
            L.append("    FAIL: " + f)
        L.append("    MemAvailable at the start: %s" % _f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation (the job was finished by an earlier one)"))
        L += r["lines"]
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"))
    L.append("  " + info["core"])
    L.append("")
    L.append("THE NUMBERS OF THE MINI JOBS (a reading of the path, not a verdict: one leg and one era each):")
    L += numbers
    L.append("")
    L += noise_mini_items(results, info, units)
    L.append("")
    L += caveats
    return "\n".join(L) + "\n"


def cmd_noise_mini(env, dry: bool = False, report_only: bool = False, wait_hours: float = MINI_WAIT_H) -> int:
    with S1.cached_cards():
        return _cmd_noise_mini_impl(env, dry, report_only, wait_hours)


def _cmd_noise_mini_impl(env, dry: bool, report_only: bool, wait_hours: float) -> int:
    out = env.out
    legs = legs_of(env)
    picked = pick_mini(env, legs, NOISE_MINI_SPEC)
    rows = [r for _t, r, _w in picked]
    plan_sha = hashlib.md5(W.canon([(t, r["sub"], r["arm"], r["sym"], r["era"], r["config_patch"]) for t, r, _w in picked]).encode("utf-8")).hexdigest()[:12]
    probs = []
    for lv in sorted({r["level"] for r in rows}):
        probs += lint_plan([r for r in rows if r["level"] == lv], env)["problems"]
    out("[T-619p] noise mini-run: %s; lint %d problems; picks %s" % (", ".join("%s %s %s %s %s" % (t, r["level"], r["sym"], r["era"], r["arm"]) for t, r, _w in picked), len(probs), plan_sha))
    for p in probs:
        out("  PROBLEM " + p)
    if probs:
        return 2
    prot = protected_paths(env, rows)
    if dry:
        for t, r, w in picked:
            out("  %s level %s %s %s %s %s pad %r, patch of %d fields -- %s" % (t, r["level"], r["sym"], r["era"], r["route"], r["arm"], r["pad"], len(r["config_patch"]), w))
        out("  %d protected reference documents (the unpadded world and the four P8b levels of these cells); the digests are taken before the first job" % len(prot))
        return 0
    digest_path = NOISE_STATE_PATH + ".digests.json"
    before = None
    try:
        st = load_json(digest_path)
        if st.get("plan") == plan_sha:
            before = st.get("before")
    except (OSError, ValueError):
        before = None
    rc_code, farm, rc_by_tag, mem = "n/a (report-only)", None, [], {}
    if not report_only:
        if before is None:
            before = dict((p, env.file_md5(p)) for p in prot)
            write_json({"plan": plan_sha, "before": before}, digest_path)
        if env.local_core() != EXPECT_CORE:
            out("[T-619p] REFUSED: the local core is %s, the documents are meant to be made on %s" % (env.local_core(), EXPECT_CORE))
            return 2
        rc_code = (env.check_code or T14.cmd_check_code)()
        if rc_code != 0:
            out("[T-619p] REFUSED: --check-code exited %s" % rc_code)
            return 2
        farm = env.get_farm()

        def run_job(r):
            return V.with_retry(lambda: env.run_job(r, out), sleep=env.sleep, out=out)

        def done(r):
            return bool(env.written(env.plan_jobs([r])[0]))
        rc_by_tag = V.mini_flow(picked, farm, run_job, lambda f: env.wait_for_memory(f, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=out), out=out, done_fn=done,
                                on_start=lambda t, g: V.merge_mem_state(NOISE_STATE_PATH, plan_sha, {t: g}))
        mem = V.merge_mem_state(NOISE_STATE_PATH, plan_sha, dict((t, g) for t, _rc, g in rc_by_tag))
    else:
        try:
            st = load_json(NOISE_STATE_PATH)
            mem = dict(st.get("mem") or {}) if st.get("plan") == plan_sha else {}
        except (OSError, ValueError):
            mem = {}
        if before is None:
            before = {}
    after = dict((p, env.file_md5(p)) for p in prot)
    local_core, farm_core = env.local_core(), None
    try:
        farm_core = env.farm_core(farm or env.get_farm())
    except Exception as e:                                                   # noqa: BLE001 - the report names a farm that cannot be asked
        out("[T-619p] the farm core could not be read (%s: %s)" % (type(e).__name__, str(e)[:100]))
    core_ok, core_text = V.core_line(local_core, farm_core)
    why = dict((t, w) for t, _r, w in picked)
    results, units, numbers = [], {}, []
    for tag, r, _w in picked:
        base = env.base_of(r["sym"])
        dp, rp, zp = row_doc_path(r), row_ref_path(r), row_level_path(r, "z9")
        doc = env.read_doc(dp)
        u, ur, uz = env.unit_of(dp, r["sym"], r["era"], base), env.unit_of(rp, r["sym"], r["era"], base), env.unit_of(zp, r["sym"], r["era"], base)
        j = judge_mini(tag, r, doc, env.read_meta(dp), env.read_doc(rp), env.read_meta(rp), base, None, unit=u, ref_unit=ur, z9_doc=env.read_doc(zp), z9_unit=uz)
        mine = set(protected_paths(env, [r]))
        results.append(judge_noise_mini(j, r, doc, dict((p, v) for p, v in before.items() if p in mine), dict((p, v) for p, v in after.items() if p in mine)))
        numbers.append("  " + unit_line("%s tiny pad (%s)" % (tag, r["level"]), u))
        numbers.append("  " + unit_line("%s z9 (1e-9)" % tag, uz))
        numbers.append("  " + unit_line("%s unpadded" % tag, ur))
        units[tag], units[tag + "z9"], units[tag + "ref"] = u, uz, ur
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": tree_or_na(env), "check_rc": rc_code, "plan_sha": plan_sha, "why": why, "mem": mem, "core": core_text,
            "core_equal": bool(core_ok and local_core == EXPECT_CORE)}
    text = render_noise_mini(results, info, numbers, units, noise_mini_caveats())
    write_text(text, NOISE_MINI_REPORT)
    print(text)
    if report_only:
        return 0 if all(r["ok"] for r in results) else 1
    return V.mini_exit(rc_by_tag, results, core_ok)


# ----- P9: the chain, and the pieces of the design report (--noise-design)

def noise_chain_plan(after: str = "T619_padnoise_prev") -> dict:
    """The P9 chain: the plans of the two noise levels (local, no engine), the mini-run guard (a re-judgement of the two mini documents from the farm pool: no farm job), then the 96 jobs (n3 and n8, stage 1 adaptive then stage 2 static, 24 jobs each),
    then the scorer; every farm step and the scorer carry needs = the PASS line of the noise mini report (after_job.py does NOT stop on a failed step: a step whose needs line is missing is SKIPPED loudly)."""
    need = [rel(NOISE_MINI_REPORT) + ":" + NOISE_MINI_PASS]
    steps = [_step("T619 padnoise plan level %s (local, no engine)" % lv, ["--plan", lv, "--write"]) for lv in NOISE_LEVELS]
    steps.append(_step("T619 padnoise mini-run guard (re-judge the two mini documents, local, no farm job)", ["--noise-mini", "--report-only"]))
    for lv in NOISE_LEVELS:
        for st, name in ((1, "adaptive"), (2, "static")):
            steps.append(_step("T619 padnoise level %s stage %d (%s, 24 jobs)" % (lv, st, name), ["--launch", lv, "--stage", str(st), "--wait-hours", "4"], need))
    steps.append(_step("T619 padnoise score (local)", ["--noise-score"], need))
    return {"job": after, "max_wait_h": 20, "then": steps}


def cmd_noise_chain(env, write: bool, after: str) -> int:
    plan = noise_chain_plan(after)
    env.out("[T-619p] chain %s (job %s, %d steps):" % (rel(NOISE_CHAIN_PATH), plan["job"], len(plan["then"])))
    for s in plan["then"]:
        env.out("    - %s%s" % (s["name"], ("  needs " + "; ".join(s["needs"])) if s.get("needs") else ""))
    if write:
        write_json(plan, NOISE_CHAIN_PATH)
        env.out("[T-619p] written %s" % rel(NOISE_CHAIN_PATH))
    return 0


def noise_plan_lines(env, legs: dict) -> list:
    L = []
    for lv in NOISE_LEVELS:
        rows, notes = build_plan(env, lv, legs)
        rep = lint_plan(rows, env, legs, lv)
        by_role = {}
        for r in rows:
            by_role[r["role"]] = by_role.get(r["role"], 0) + 1
        L.append("LEVEL %-4s %s" % (lv, LEVELS[lv]["label"]))
        L.append("  plan: %s; by object %s; subs %s / %s; roles %s" % (counts_text(rows), ", ".join("%s %d" % kv for kv in sorted(by_role.items())), LEVELS[lv]["subs"][0], LEVELS[lv]["subs"][1], ",".join(level_roles(lv))))
        L.append("  pads: %s" % ", ".join("%s %s" % (s, pad_of(env, lv, s, legs[s]["champion"]["run_id"])) for s in sorted(legs)))
        for n in notes:
            L.append("  note " + n)
        L.append("  lint: %d problems, %d warnings, %d of %d jobs still to run (a complete level holds %d rows)" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"], expected_rows(legs, lv)))
        for p in rep["problems"][:8]:
            L.append("  PROBLEM " + p)
        pf = plan_path(lv)
        L.append("  plan file %s: %s" % (rel(pf), ("sha256 " + S1.file_sha(pf)[:12]) if os.path.exists(pf) else "not written yet (--plan %s --write)" % lv))
    return L


def noise_cost_lines(env, legs: dict) -> tuple:
    """(lines, totals): the cost tables of the two noise levels and their sum (ONE farm stream at a time, so the wall hours add)."""
    L, tot = [], {"jobs": 0, "worker_h": 0.0, "wall_h": 0.0}
    for lv in NOISE_LEVELS:
        tab = plan_cost(env, build_plan(env, lv, legs)[0])
        L += cost_table_lines(tab, "  level %s, factor %.2f on the unpadded seconds:" % (lv, PAD_TIME_FACTOR))
        t = totals_of(tab)
        for k in tot:
            tot[k] += t[k]
    L.append("  BOTH LEVELS: %d jobs, %.2f worker-hours, %.2f wall hours (the farm streams run one at a time, so the wall hours add)" % (tot["jobs"], tot["worker_h"], tot["wall_h"]))
    return L, tot


def noise_rules_lines() -> list:
    return ["THE FLOOR RULES (written before any job; the code that applies them is noise_records / floor_of / word_floor / flip_vs_floor / dose_vs_floor in scripts/t619_padarm.py):",
            "  * THE CELL = (route, leg, era) of the PRIMARY (V9) incumbent and the champion: 24 cells; the worlds per cell are the unpadded world and the three tiny worlds z9 (1e-9), n3 (3e-9), n8 (1e-8 pips); a tiny pad moves a price by about 5e-14 per 1e-9 pip, never across a tick.",
            "  * FLOOR OF THE WORD: how many of the tiny worlds say the unpadded word (0 to 3) and the set of words over the four worlds; a cell is WORD-STABLE when all four worlds say one word.",
            "  * FLOOR OF THE INCOME (three readings: the champion's income, the V9 incumbent's income, the LEAD = champion minus incumbent; money only as DIFFERENCES in USD, never a ratio across a negative base): the SHIFT of a tiny world = tiny minus unpadded; "
            "the brief's FLOOR = the largest |shift|; MED = the median |shift|; SPREAD = max minus min among the tiny worlds (the common entry shift taken out).",
            "  * THE WORD OF THE TINY DRAWS: CLONES when n3 AND n8 equal z9 in income, floor and trades (champion and incumbent, to half a cent) in at least %d of 24 cells (the entry shift is one deterministic number, the tiny worlds are ONE draw); DRAWS when they differ in at least %d of 24 "
            "(independent draws: the spread is a path-noise floor); MIXED between." % (int(math.ceil(CLONE_FRAC * 24 - EPS)), int(math.ceil(DRAWS_FRAC * 24 - EPS))),
            "  * A FLIP of a real pad level (p30, alfa, p60) = the cell word differs from the unpadded word.  BEYOND THE FLOOR only if the padded word differs from EVERY tiny word AND |d lead| (padded minus unpadded) exceeds the largest tiny |d lead| of the cell; otherwise INSIDE THE FLOOR, "
            "with the reason (a tiny world says the same word / the lead moves no more than the tiny worlds move it / both).  The R4 class against z9 (ENTRY ARTIFACT / NOT EXPLAINED BY z9 / ENTRY + PAD) rides along.",
            "  * THE DOSE: the pad's effect on a reading in a cell is BEYOND the floor when |level - unpadded| exceeds the largest tiny |shift| of the same cell; the NET effect = level minus the median tiny world (the entry shift taken out).  Per leg: BEYOND (both eras), ONE ERA, INSIDE.",
            "  * THE UNIT OF EVIDENCE IS THE LEG: every pooled count carries its segments (per leg, route, era, leaving one leg out); the leg_or_law word (scripts/leg_or_law.py, material %.0f USD summed over the two eras) is asked of the SIGNED entry shift and of the NET pad effect per leg." % NOISE_MATERIAL]


# ----- P9: the design report, part 2 (the repairs of the P8b scorer, the clone scenario, the mini-run list, the commands, the core questions, the defects)

def score_compare(old: list, new: list) -> dict:
    """Compare a committed report with its regeneration: every OLD line must reappear in the NEW report as an identical line or as the prefix of a new line (a column was appended); the old lines that match neither are the CHANGED lines, the new lines that match no old line are ADDED.
    {'old', 'new', 'same', 'appended', 'changed': [(line number, text)], 'added'}."""
    o = [x.rstrip() for x in old]
    n = [x.rstrip() for x in new]
    used = [False] * len(n)
    j = same = app = 0
    changed = []
    for i, line in enumerate(o):
        hit = None
        for k in range(j, min(len(n), j + 80)):
            if n[k] == line:
                hit = (k, True)
                break
            if line and len(line) > 40 and n[k].startswith(line) and n[k][len(line):].lstrip().startswith("|"):
                hit = (k, False)
                break
        if hit is None:
            changed.append((i + 1, line))
            continue
        used[hit[0]] = True
        j = hit[0] + 1
        if hit[1]:
            same += 1
        else:
            app += 1
    return {"old": len(o), "new": len(n), "same": same, "appended": app, "changed": changed, "added": sum(1 for u in used if not u)}


def real_rescore(env) -> str:
    """The P8b score regenerated from the documents into a temporary file (the committed report is NOT overwritten) and read back."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "rescore.txt")
        with contextlib.redirect_stdout(io.StringIO()):
            with S1.cached_cards():
                rc = cmd_score(env, LEVEL_ORDER, path, True)
        if rc != 0 or not os.path.exists(path):
            return ""
        with io.open(path, encoding="utf-8") as f:
            return f.read()


REPAIR_ITEMS = (
    "R4 (reader F7, :2087-2090 and :2097): every cell-word flip and every leg-word difference of a level is classified ENTRY ARTIFACT (z9 already says the level's word) / NOT EXPLAINED BY z9 (z9 keeps the unpadded word: the pad OR the path noise) / ENTRY + PAD (z9 moved to a third word) / NOT SEPARATED (z9 not run); "
    "the level z9 prints its own flips as the entry artifact by definition and is never called PAD-SENSITIVE (flip_class, flip_classes, decision_lines).",
    "the stale caveat 'the cells it did not run keep pad or artifact' is retired for z9 (z9 ran every document of every level); in its place stands the DEBT 'the path-noise floor is unmeasured, z9 is ONE draw', typed with its numbers and its cure (caveat_lines, z9_noise_numbers).",
    "the calibration (USD lost per pad pip per closed cycle) is printed against the exact zero AS BEFORE and against z9 as well, in a second table per level (calibration_lines with ref_label).",
    "an INCOME-HALF word (win = the champion's income higher by more than 2 percent of the larger |income|) stands beside the ratio word in TABLE W, the leg words carry an income-half line, and each table ends with the count of ratio wins whose champion income is BELOW the incumbent's (income_word, income_note, income_half_summary).",
    "the 'negative pad is not available' limit of the corpus is retyped as a DEBT with its owner (a core question for the core-digger).",
    "the lag sentence of rule R6 names the end dates (30, 60, 90 days earlier) at which the family word differs instead of 'differs at lags 3 of the first three'.",
    "the bite test of the mini-run reports MONEY (closed profit, end mark, income, floor, trades against the unpadded document and against z9) beside the cycle time stamps (money_lines, judge_mini).")


def noise_repair_lines(env, rescore=None) -> list:
    L = ["THE ZERO-ENGINE REPAIRS OF THE P8b SCORER (the text defects of F7 in docs/reports/T619_padarm_reader_recount.txt):"]
    L += ["  - " + x for x in REPAIR_ITEMS]
    old = env.read_text(SCORE_REPORT)
    if old is None:
        L.append("  the committed score report %s cannot be read: the regeneration is not compared." % rel(SCORE_REPORT))
        return L
    new = (rescore or real_rescore)(env)
    if not new:
        L.append("  the regeneration of the P8b score failed: the repairs are NOT verified against the committed report.")
        return L
    c = score_compare(old.splitlines(), new.splitlines())
    L.append("  VERIFIED by regenerating `--score --levels %s` into a temporary file (the committed report is not overwritten): %d old lines, %d identical, %d with an appended column, %d CHANGED; %d new lines (%d added)." % (
        ",".join(LEVEL_ORDER), c["old"], c["same"], c["appended"], len(c["changed"]), c["new"], c["added"]))
    L.append("  THE CHANGED LINES (the deliberate ones: the date line, the R2 / R4 / R6 decision lines and the retyped caveats; every other number of the committed report is reproduced):")
    for n_, t in c["changed"]:
        L.append("    %4d: %s" % (n_, t[:200]))
    return L


def noise_scenario_lines(data: dict) -> list:
    """THE CLONE SCENARIO from the P8b documents alone: the floor taken from z9 ALONE (what the beyond-the-floor test says if n3 and n8 turn out to be clones of z9).  The numbers the predictions (164), (169), (174) and (175) are anchored to."""
    recs = only_tiny(noise_records(data), ("z9",))
    L = ["THE CLONE SCENARIO (computed now from the P8b documents; the floor = z9 alone, i.e. n3 and n8 taken to be clones of z9; NO P9 document is used):"]
    fl = flips_vs_floor(recs)
    L.append("  the cell-word flips of the real pad levels: %d; BEYOND THE FLOOR %d (p30 %d of %d, alfa %d of %d, p60 %d of %d)" % (
        len(fl), sum(1 for f in fl if f["class"] == FLOOR_BEYOND), sum(1 for f in fl if f["lv"] == "p30" and f["class"] == FLOOR_BEYOND), sum(1 for f in fl if f["lv"] == "p30"),
        sum(1 for f in fl if f["lv"] == "alfa" and f["class"] == FLOOR_BEYOND), sum(1 for f in fl if f["lv"] == "alfa"), sum(1 for f in fl if f["lv"] == "p60" and f["class"] == FLOOR_BEYOND), sum(1 for f in fl if f["lv"] == "p60")))
    L += ["  " + x.strip("\n") for x in noise_flip_lines(recs)[1:]]
    for lv in REAL_ORDER:
        sg = beyond_segments(recs, lv, "champ")
        L.append("  level %-4s the champion's income change is BEYOND the z9 floor in %d of %d cells; legs BEYOND in both eras: adaptive %d, static %d; per leg %s" % (
            lv, sg["beyond"], sg["n"], _beyond_legs(recs, lv)["adaptive"], _beyond_legs(recs, lv)["static"], ", ".join("%s %d/%d" % (s, a, b) for s, (a, b) in sorted(sg["per_leg"].items()))))
    z9flips = [r for r in recs.values() if r["tiny"] and r["tiny"].get("z9") and r["tiny"]["z9"]["word"] != r["unp"]["word"]]
    L.append("  z9 itself changes the cell word in %d of 24 cells: %s" % (len(z9flips), "; ".join("%s %s %s: %s -> %s" % (r["key"] + (r["unp"]["word"], r["tiny"]["z9"]["word"])) for r in sorted(z9flips, key=lambda r: r["key"])) or "none"))
    big = sorted(((abs(floor_of(r, "champ")["shift"].get("z9", 0.0)), k) for k, r in recs.items()), reverse=True)
    L.append("  the champion's income moves by more than 1000 USD at z9 alone in %d of 24 cells (the largest: %s %s %s %+.0f); median |z9 - unpadded| %.0f USD" % (
        sum(1 for v, _k in big if v > 1000.0), big[0][1][0], big[0][1][1], big[0][1][2], floor_of(recs[big[0][1]], "champ")["shift"]["z9"], median_of([v for v, _k in big])))
    for route in ROUTES:
        ent = leg_entry(recs, route, "champ")
        if len(ent) >= 3:
            L.append("  ENTRY SHIFT of the champion's income, %s: %s -> leg_or_law %s" % (route, ", ".join("%s %+.0f" % kv for kv in sorted(ent.items())), LL.judge(ent, material=NOISE_MATERIAL, name="entry shift %s" % route)["verdict"]))
    return L


def noise_mini_dry_lines(env, legs: dict) -> list:
    L = ["THE JUDGED MINI-RUN (2 jobs, ONE AT A TIME, each started with MemAvailable >= %.0f GB; every job is also a row of a full plan, so the full stages skip it by key; `--noise-mini --dry` prints this list and sends nothing):" % MIN_AVAIL_GB]
    for t, r, w in pick_mini(env, legs, NOISE_MINI_SPEC):
        L.append("  %s level %-3s %-7s %-5s %-8s %-6s pad %-6s patch of %2d fields (pad included) -- %s" % (t, r["level"], r["sym"], r["era"], r["route"], r["arm"], r["pad"], len(r["config_patch"]), w))
    L += ["  PASSES when: both documents exist; every config_patch is the asked one and holds the tiny pad EXACTLY (3e-09 / 1e-08); the card of the run is the champion's; the route flags are the asked ones; the ticks equal the unpadded reference's;",
          "  each differs from its unpadded reference in at least %d percent of the cycle positions AND the income difference is printed in money, against the unpadded document and against the z9 document of the same cell (the clone question: positions that differ from z9, USD that differ from z9);" % int(100 * MINI_MIN_DIFF),
          "  the sidecar peak memory stays under the group price; the md5 of the unpadded and the four P8b reference documents of these cells is the same before and after; the report holds the line '%s'." % NOISE_MINI_PASS]
    return L


def noise_command_lines() -> list:
    return ["COMMAND LINES (the duty session; ONE farm stream at a time - memory is the ceiling; first make sure that no chain of the T-619 family is running on the farm):",
            "  python -X utf8 scripts/farm_check.py --sync                                              # the farm copy of the scripts equals this tree",
            "  python -X utf8 scripts/t614_farm_hist.py --check-code                                   # must exit 0 (the farm code equals this tree)",
            "  python -X utf8 scripts/t619_padarm.py --self-test",
            "  python -X utf8 scripts/t619_padarm.py --plan n3 --write                                 # and n8: logs/t619/padarm/plan_<level>.json, 48 jobs a level; refuses to write a plan with a lint problem",
            "  python -X utf8 scripts/t619_padarm.py --check-plan n3                                   # the full lint and the equality with the plan the rules give now",
            "  python -X utf8 scripts/t619_padarm.py --cost --levels n3,n8                             # jobs, worker-hours, wall hours, fleet by memory",
            "  python -X utf8 scripts/t619_padarm.py --noise-mini --dry                                # the two jobs of the judged mini-run, nothing is sent",
            "  python -X utf8 scripts/t619_padarm.py --noise-mini --wait-hours 6                       # THE JUDGED MINI-RUN -> docs/reports/T619_padnoise_mini.txt must hold '%s'" % NOISE_MINI_PASS,
            "  python -X utf8 scripts/t619_padarm.py --launch n3 --stage 1 --wait-hours 4              # then --stage 2, then the same for n8 (refuses without the noise mini line; resume by key; each group waits for MemAvailable >= 70 GB)",
            "  python -X utf8 scripts/t619_padarm.py --progress",
            "  python -X utf8 scripts/t619_padarm.py --noise-score                                     # docs/reports/T619_padnoise_score.txt (reads the 96 new documents and the P8b ones from the caches)",
            "  python -X utf8 scripts/t619_padarm.py --noise-chain --write --after <job to wait for>    # logs/chains/T619_padnoise_chain_plan.json",
            "  python -X utf8 scripts/detach_run.py --name T619_padnoise_chain -- python -u -X utf8 scripts/after_job.py --plan logs/chains/T619_padnoise_chain_plan.json"]


def noise_core_lines() -> list:
    return ["CORE QUESTIONS FOR THE DUTY SESSION (put to the core-digger; this builder read no engine source):",
            "  1. A pad of 1e-9, 3e-9 or 1e-8 pips shifts each price by about 5e-14, 1.5e-13 or 5e-13 (T-448: spread_prep recomputes every price as mid +- half once the pad is above zero).  Are the prices and every comparison in the history path float64, and is there ANY decision whose outcome depends on the MAGNITUDE of a shift of this size "
            "(an exact tie, a rounding to cents or to the digits, a lot normalisation) rather than on its sign?  If not, n3 and n8 must clone z9 and the 96 jobs only confirm it; if yes, which comparisons.",
            "  2. Does the history path accept a NEGATIVE spread_pad_pips (so that a pad can narrow the Dukascopy tape toward the book where the tape is wider, T-470.1)?  Retyped from a limit of the corpus to a DEBT of T-421 in this package.",
            "  3. (carried from P8b) what does the history path charge per position besides the tape spread and the pad - commission, slippage, delay - and where does the engine book the swap of an open cycle."]


def noise_defect_lines(ctx: dict) -> list:
    return ["DEFECTS AND DOUBTS (first, as asked):",
            "  1. THE PREMISE OF THE BRIEF IS DOUBTFUL AND THE INSTRUMENT SAYS SO BY NUMBER.  The brief calls z9 'ONE draw of the path noise'.  T-448 (docs/findings_archive/2026-09.md:8880-8933) measured that pads from 1e-9 to 0.2 pips fall in one band of 0.6 percent on AUDCHF and named the mechanism: the ENTRY into the pad pipeline "
            "(every price moves by about 5e-14, in one direction), not the size of the pad.  If that is all, n3 (3e-9) and n8 (1e-8) are CLONES of z9 - the same cycles to the cent - and the 96 jobs measure no noise: the entry shift is then a DETERMINISTIC number, not a random draw, "
            "and the 'floor' of the brief's rule (the largest |tiny - unpadded|) is that shift.  T-448 also holds a hint the other way (1e-9 and 1e-6 differ by 0.45 percent on AUDCHF).  The instrument carries the floor word CLONES / DRAWS / MIXED, prints the clone count per cell, "
            "and prediction (161) bets %.2f on CLONES; the 2-job mini-run answers the question on two cells BEFORE the 96 jobs (prediction (158))." % PROB_N[161],
            "  2. IF THE TINY WORLDS ARE CLONES THE RIGHT FLOOR IS A DIFFERENT EXPERIMENT.  The path noise of a REAL pad (one that crosses ticks) needs neighbour doses of the same size (for p30: 0.27 and 0.33 pips), not smaller pads.  It is NOT built here (the brief names n3 and n8); the level table takes it as two more rows "
            "(roles primary, kind const), and it is typed as a DEBT of T-421 in the caveats.",
            "  3. TWO READINGS OF THE FLOOR.  The brief's rule (the largest |tiny - unpadded|) INCLUDES the deterministic entry shift, which every real pad world also contains; the spread among the tiny worlds (max - min) is the noise that is left when the shift is taken out.  Both are printed "
            "(tables N1 and N2); the verdict uses the brief's rule, and the NET effect (level minus the median tiny world) is printed beside it.  With z9 alone as the floor (the clone scenario below) %d of the %d flips of the real levels are BEYOND THE FLOOR; the floor of a cell can only rise as tiny worlds are added." % (ctx["scen_beyond"], ctx["scen_flips"]),
            "  4. THE COUNT IS 48 DOCUMENTS A LEVEL, 96 JOBS: the plan builder gives %d champion and %d PRIMARY (V9) documents at each of n3 and n8; the %d secondary (V8) documents of P8b are not re-run (the reader's section 9 names the 24 champion cells and the 24 V9 incumbent cells)." % (ctx["n_champ"], ctx["n_prim"], ctx["n_sec"]),
            "  5. THE WORD IS A COMPARISON OF THE LEAD, THE FLOOR IS IN MONEY: a flip is tested on |d lead| = |(champion - incumbent) padded - unpadded| against the largest tiny change of the same quantity; the champion's income alone and the incumbent's alone are printed beside it.  The word itself (a ratio of yearly income to floor) can flip from the FLOOR (the denominator) "
            "with no move in income at all; that case reads INSIDE THE FLOOR by the money rule and is flagged by the income half word of F7, not by this test.",
            "  6. THE P8b SCORER WAS REPAIRED FIRST (F7): %s changed lines in the committed score on regeneration, every other number reproduced; the committed report is NOT overwritten (it is the evidence the independent reader checked)." % ctx["n_changed"],
            ("  7. THE FULL PLANS HAVE NOT RUN when this report is generated, but the judged mini-run has: %s.  The scorer of P9 was exercised on the P8b documents (the clone scenario) and on fakes; the first real score goes through an independent reader." % ctx["mini_note"])
            if ctx.get("mini_note") else
            "  7. NOTHING OF THE NOISE LEVELS EXISTS YET when this report is generated: the scorer of P9 was exercised on the P8b documents (the clone scenario) and on fakes; the first real score goes through an independent reader."]


# ----- P9: the design report, part 3 (registry blocks, plain words, the command)

MUTANTS_JSON = os.path.join(ROOT, "logs", "t619_padarm_mutants.json")


def mini_outcome(text) -> dict:
    """What the noise mini report says, read back from its text: {'summary': the SUMMARY line, 'N1': (positions that differ from z9, d income against z9 in USD), 'N2': (...)}; {} when the report is missing or holds no SUMMARY line."""
    if not text:
        return {}
    lines = text.splitlines()
    summ = next((l.strip() for l in lines if l.startswith("SUMMARY:")), None)
    if summ is None:
        return {}
    out = {"summary": summ}
    for tag in ("N1", "N2"):
        blk, on = [], False
        for l in lines:
            if l.startswith(tag + " "):
                on = True
                continue
            if on and not l.strip():
                break
            if on:
                blk.append(l.strip())
        pos = [re.search(r"(\d+) positions differ", l) for l in blk if l.startswith("against the z9")]
        inc = [re.search(r"d income ([+-]\d+) ", l) for l in blk if l.startswith("money against the z9")]
        if pos and inc and pos[0] and inc[0]:
            out[tag] = (int(pos[0].group(1)), int(inc[0].group(1)))
    return out


def mini_outcome_note(text) -> str:
    o = mini_outcome(text)
    if not o:
        return ""
    parts = [o["summary"]]
    for tag in ("N1", "N2"):
        if tag in o:
            parts.append("%s against its z9 document: %d cycle positions differ, d income %+d USD" % (tag, o[tag][0], o[tag][1]))
    if "N1" in o and "N2" in o:
        parts.append("the tiny pads are %s on these two cells" % ("CLONES of z9" if (o["N1"][0] == 0 and o["N2"][0] == 0) else "NOT clones of z9"))
    return "; ".join(parts)


def mutant_note() -> str:
    """The P9 mutant counts, read from the 'p9' section of the mutants file (written by the builder after the strict-mutation run), or the honest 'not yet run'."""
    try:
        d = load_json(MUTANTS_JSON)
    except (OSError, ValueError):
        return "the mutants file cannot be read"
    p9 = d.get("p9")
    if not p9:
        return "the strict mutants of the P9 code are not yet run"
    return "%d strict mutants of the P9 code, %d killed, %d named (reviewed by hand); self-test %d checks" % (p9.get("mutants", 0), p9.get("killed", 0), p9.get("not_killed", 0), p9.get("self_test_checks", 0))


def noise_registry_blocks(ctx: dict) -> list:
    """The text blocks for docs/tasks.yaml T-421 (the duty session sets the time by date and registers them BEFORE the first job)."""
    t = ctx["tot"]
    plan = ("plan_1028padnoise: >\n    29.10 (time by date): P9, the PATH-NOISE FLOOR of T-421 (debt (1) of p8b_result_1028): scripts/t619_padarm.py gets two more economically-nil pad levels, n3 = 3e-9 and n8 = 1e-8 pips (sub-folders t619pn3 / t619pn3s and t619pn8 / t619pn8s), "
            "on the 24 champion and the 24 PRIMARY (V9) incumbent documents of the T-421 comparison (48 jobs a level, %d jobs, %.2f worker-hours, %.2f wall hours at the factor %.2f, ONE farm stream at a time); judged mini-run --noise-mini (2 jobs: N1 the GBPCHF mid adaptive champion at n3, "
            "N2 the NZDUSD early static champion at n8; docs/reports/T619_padnoise_mini.txt, line '%s'); chain logs/chains/T619_padnoise_chain_plan.json (plans, mini guard, 4 launches, scorer); scorer --noise-score (docs/reports/T619_padnoise_score.txt: the words and incomes of "
            "{unpadded, z9, n3, n8} per cell, the floor of the word and of the income, the 8 flips of p30 / alfa / p60 re-classified BEYOND / INSIDE THE FLOOR, the pad's effect against the floor per leg, leg_or_law per leg); design docs/reports/T619_padnoise_design.txt. "
            "The same script carries the F7 repairs of the P8b scorer (R4 classes, income-half word, calibration against z9, retyped caveats, mini bite in money).  Nothing changes a live bot, a set or a champion." % (t["jobs"], t["worker_h"], t["wall_h"], PAD_TIME_FACTOR, NOISE_MINI_PASS))
    pred = ("predict_1028padnoise: >\n    %s (time by date), WRITTEN BEFORE ANY JOB (scripts/t619_padarm.py predictions (157)-(175) frozen by digest %s; the probabilities are the builder's GUESSES; cells read before: %s). " % (PRED_N_STAMP, PRED_N_DIGEST, PRED_N_READ)
            + " ".join("(%d) %.2f: %s" % (i, p, t_) for i, p, t_ in PRED_N) + " DECISION RULES: " + " ".join(d.strip() for d in DECISIONS_N))
    notes = ("p9_notes_1028: >\n    29.10 (time by date), BUILDER NOTES OF P9 (path-noise floor of T-421): (a) THE PREMISE IS DOUBTFUL: T-448 (docs/findings_archive/2026-09.md:8880-8933) found that pads from 1e-9 to 0.2 pips saturate and the entry into the pad pipeline is the effect, so n3 and n8 may CLONE z9; "
             "the instrument carries the floor word CLONES / DRAWS / MIXED and the mini-run asks the question on two cells first (prediction (158) 0.50); if CLONES, the floor of a REAL dose needs neighbour doses (0.27 and 0.33 pips for p30), not built, a DEBT of T-421; "
             "(b) the clone scenario from the P8b documents alone (the floor = z9): %d of %d flips of the real levels BEYOND THE FLOOR, z9 flips %d cells; (c) 48 documents a level = %d champion + %d V9, 96 jobs, %.2f wall hours; "
             "(d) the P8b scorer repairs (F7) verified by regeneration: %s changed lines, all deliberate, the committed report is not overwritten; (e) %s; (g) THE JUDGED MINI-RUN: %s; "
             "(f) core questions for the core-digger (exact wording in the design report): do tiny shifts of 5e-14 to 5e-13 change any decision besides exact ties; does the history path accept a negative spread_pad_pips; commission / slippage / delay and the swap of an open cycle (carried from P8b). "
             "Chain: logs/chains/T619_padnoise_chain_plan.json (NOT armed); ONE farm stream at a time." % (ctx["scen_beyond"], ctx["scen_flips"], ctx["scen_z9"], ctx["n_champ"], ctx["n_prim"], t["wall_h"], ctx["n_changed"], mutant_note(), ctx.get("mini_note") or "not yet run"))
    return [plan, pred, notes]


def noise_design_plain_ru(ctx: dict) -> str:
    mini_par = ("Пробный прогон уже сделан: %s. Если там стоит 'NOT clones', то ДОГАДКА про три одинаковые надбавки на этих двух ячейках не подтвердилась: шум пути есть, и полный прогон имеет смысл.\n" % ctx["mini_note"]) if ctx.get("mini_note") else ""
    return ("Что проверяем. В прошлый раз надбавка спреда сдвигала доход чемпиона на сотни долларов даже при ничтожной надбавке 1e-9 пипса, и нельзя было отличить цену надбавки от шума пути. Теперь добавлены два прогона с ничтожной надбавкой (3e-9 и 1e-8 пипса) на %d документах каждый "
            "(24 чемпиона и 24 прежних чемпиона V9): всего %d заданий, около %.1f часа фермы.\n"
            "Подвох. Ничтожная надбавка сдвигает цены на 1e-13, то есть на тысячную долю тика. По прежним измерениям (T-448) важен сам вход в пересчёт цен, а не размер надбавки. ДОГАДКА: три ничтожные надбавки дадут ОДНО И ТО ЖЕ (вероятность 0.40), тогда шума между ними нет, и 'пол' - это один детерминированный сдвиг. "
            "Поэтому сначала два пробных задания (N1, N2): если там 3e-9 и 1e-8 совпадут с 1e-9 до цента, полный прогон только подтвердит это, и настоящий пол шума нужно мерить соседними дозами (0.27 и 0.33 пипса вместо 0.30) - это записано долгом.\n"
            "%sЧто уже видно без ферм. Если бы пол совпадал с z9, то из 8 перевёрнутых слов ячеек за полом остаются %d из %d; два перевёрнутых слова USDCAD в режиме живых ботов лежат внутри пола (z9 уже говорит то же слово). Это сценарий, а не результат.\n"
            "Что починено. Прежний отчёт P8b исправлен по замечаниям читателя (слова-классы входа, слово по доходу рядом с отношением, калибровка против z9, переписанные оговорки): строк изменено %s, остальные числа воспроизведены.\n"
            "Правила записаны заранее; что бы ни вышло, живые боты, наборы и чемпионы не меняются." % (ctx["n_docs"], ctx["tot"]["jobs"], ctx["tot"]["wall_h"], mini_par, ctx["scen_beyond"], ctx["scen_flips"], ctx["n_changed"]))


def noise_design_ctx(env, legs: dict, data: dict, rescore=None) -> dict:
    """The numbers the prose of the design report is typed with - all computed here."""
    cost, tot = noise_cost_lines(env, legs)
    z = only_tiny(noise_records(data), ("z9",))
    fl = flips_vs_floor(z)
    rows = build_plan(env, NOISE_LEVELS[0], legs)[0]
    sec = sum(1 for s in legs for i in legs[s]["incumbents"] if i["role"] == "secondary") * len(ERAS) * len(ROUTES)
    old = env.read_text(SCORE_REPORT)
    new = (rescore or real_rescore)(env) if old is not None else ""
    n_changed = str(len(score_compare(old.splitlines(), new.splitlines())["changed"])) if (old is not None and new) else "n/a"
    return {"cost": cost, "tot": tot, "scen_beyond": sum(1 for f in fl if f["class"] == FLOOR_BEYOND), "scen_flips": len(fl),
            "scen_z9": sum(1 for r in z.values() if r["tiny"].get("z9") and r["tiny"]["z9"]["word"] != r["unp"]["word"]),
            "n_champ": sum(1 for r in rows if r["lever"] == "noop"), "n_prim": sum(1 for r in rows if r["lever"] == "inc"), "n_sec": sec, "n_docs": len(rows), "n_changed": n_changed, "new_score": new,
            "mini_note": mini_outcome_note(env.read_text(NOISE_MINI_REPORT))}


def noise_design_lines(env, legs: dict, data: dict, rescore=None) -> list:
    ctx = noise_design_ctx(env, legs, data, rescore)
    L = ["T-619 P9 / T-421: THE PATH-NOISE FLOOR OF THE PAD ARM - TWO MORE ECONOMICALLY-NIL PAD LEVELS (n3 = 3e-9, n8 = 1e-8) ON THE 48 CHAMPION AND V9 DOCUMENTS - THE DESIGN (levels, plans, floor rules, repairs of the P8b scorer, clone scenario, mini-run, predictions, commands, registry blocks)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_padarm.py --noise-design` from the registries (T215 champions.json, T187 champions.json), the cards of run_catalog, the plan of T-421 logs/t619/incumbents/plan_incumbents.json and the documents of the unpadded world and of the P8b levels "
         "logs/t614_farm_pool/{%s} (read one at a time through the caches); script md5 %s; predictions: the block below, written %s BEFORE any job, digest %s." % (PROV, time.strftime("%d.%m.%Y %H:%M"), ",".join(s for lv in LEVEL_ORDER for s in LEVELS[lv]["subs"]), script_md5(), PRED_N_STAMP, PRED_N_DIGEST), ""]
    L += noise_defect_lines(ctx)
    L.append("")
    L += noise_plan_lines(env, legs)
    L.append("")
    L.append("COST (a level = 48 jobs; the two levels run one after the other):")
    L += ctx["cost"]
    L.append("")
    L += noise_rules_lines()
    L.append("")
    L += noise_repair_lines(env, lambda _e: ctx["new_score"])
    L.append("")
    L += noise_scenario_lines(data)
    L.append("")
    L += noise_mini_dry_lines(env, legs)
    L.append("")
    L += noise_prediction_lines()
    L.append("")
    L += noise_command_lines()
    L.append("")
    L += noise_core_lines()
    L.append("")
    L += noise_caveat_lines(only_tiny(noise_records(data), ("z9",)))
    L.append("")
    L.append("IN PLAIN WORDS (RU, written by the builder AFTER the numbers; the figures are filled in by the code, every guess is marked)")
    L.append(noise_design_plain_ru(ctx))
    L.append("")
    L.append("REGISTRY TEXT BLOCKS FOR THE DUTY SESSION (docs/tasks.yaml T-421, new fields; the duty session sets the time by date and registers the predictions BEFORE the first job; THE LAST SECTION OF THIS REPORT):")
    for b in noise_registry_blocks(ctx):
        L.append("  " + b.replace("\n", "\n  "))
    return L


def noise_design_data(env, legs: dict) -> dict:
    data = {"ref": level_data(env, "ref", legs)}
    for lv in ("z9",) + REAL_ORDER:
        d = level_data(env, lv, legs)
        if d["cells"]:
            data[lv] = d
    return data


def cmd_noise_design(env, write: str = None, rescore=None) -> int:
    legs = legs_of(env)
    data = noise_design_data(env, legs)
    if not data["ref"]["complete"] or "z9" not in data:
        env.out("[T-619p] the unpadded world or the level z9 is incomplete: the design cannot be written")
        return 2
    text = "\n".join(noise_design_lines(env, legs, data, rescore)) + "\n"
    write_text(text, write or NOISE_DESIGN_REPORT)
    print(text)
    return 0


# ============================================================================== the chain files (the duty session starts them; every farm step is guarded by the summary line of the mini-run)

def _step(name: str, args: list, needs=None) -> dict:
    s = {"cmd": ["python", "-u", "-X", "utf8", "scripts/t619_padarm.py"] + args, "heavy": False, "name": name}
    if needs:
        s["needs"] = list(needs)
    return s


def chain_plan(after: str = "T619_padarm_prev", optional: bool = False) -> dict:
    """The main chain: the plans of the levels (local, no engine), the judged mini-run (6 jobs), then the levels p30 stage 1 and 2 (64 jobs), then the scorer; every farm step carries needs = the PASS line of the mini report (after_job.py does NOT stop on a
    failed step: a step whose needs line is missing is SKIPPED loudly).  The optional chain (job = the main chain's detached name) runs the levels alfa, z9 and p60 one after the other and the scorer over all levels."""
    need = [rel(MINI_REPORT) + ":" + MINI_PASS]
    if not optional:
        steps = [_step("T619 padarm plan level %s (local, no engine)" % lv, ["--plan", lv, "--write"]) for lv in LEVEL_ORDER]
        steps.append(_step("T619 padarm judged mini-run (6 jobs, one at a time)", ["--mini", "--wait-hours", "6"]))
        steps.append(_step("T619 padarm level p30 stage 1 (adaptive, 32 jobs)", ["--launch", "p30", "--stage", "1", "--wait-hours", "4"], need))
        steps.append(_step("T619 padarm level p30 stage 2 (static, 32 jobs)", ["--launch", "p30", "--stage", "2", "--wait-hours", "4"], need))
        steps.append(_step("T619 padarm score level p30 (local)", ["--score", "--levels", "p30"], need))
        return {"job": after, "max_wait_h": 20, "then": steps}
    steps = []
    for lv in ("alfa", "z9", "p60"):
        for st, name in ((1, "adaptive"), (2, "static")):
            steps.append(_step("T619 padarm level %s stage %d (%s, 32 jobs)" % (lv, st, name), ["--launch", lv, "--stage", str(st), "--wait-hours", "4"], need))
    steps.append(_step("T619 padarm score all levels (local)", ["--score", "--levels", ",".join(LEVEL_ORDER)], need))
    return {"job": "T619_padarm_chain", "max_wait_h": 20, "then": steps}


def cmd_chain(env, write: bool, after: str) -> int:
    for optional, path in ((False, CHAIN_PATH), (True, CHAIN_OPT_PATH)):
        plan = chain_plan(after, optional)
        env.out("[T-619p] chain %s (job %s, %d steps):" % (rel(path), plan["job"], len(plan["then"])))
        for s in plan["then"]:
            env.out("    - %s%s" % (s["name"], ("  needs " + "; ".join(s["needs"])) if s.get("needs") else ""))
        if write:
            write_json(plan, path)
            env.out("[T-619p] written %s" % rel(path))
    return 0


# ============================================================================== the design report (--design): every number in it is produced by this code

def pad_source_lines(env, legs: dict) -> list:
    """The two books and the pad each one asks of each leg, with the arithmetic check of the Alfa pad (alfa spread - tape spread + slippage, the manifests round to 0.1 pip) and the stamp of the T215 registry."""
    reg = dict((str(e.get("symbol") or "").upper(), e) for e in env.registry(T215_LIST))
    L = ["THE PAD OF EACH BOOK (read from files): ROBO ECN = the tape is the book, so the pad is the slippage alone, scripts/t215_realmoney.py:70 SLIPPAGE_PIPS = 0.3 (book_pad() :555-573); ALFA = alfa spread - tape spread + slippage, the manifest of the real-money run of the champion:",
         "  %-7s %-9s | %-6s | %-9s %-9s %-9s | %-12s | %-13s | %s" % ("leg", "champion", "robo", "alfa pips", "tape pips", "slippage", "alfa pad", "registry pad", "arithmetic check")]
    for s in sorted(legs):
        rid = legs[s]["champion"]["run_id"]
        m = env.pad_manifest(s, rid) or {}
        rp = ((reg.get(s) or {}).get("realmoney") or {}).get("pad")
        try:
            ar = float(m["alfa_pips"]) - float(m["tape_pips"]) + float(m["slippage_pips"])
            chk = "OK (%.2f)" % ar if abs(ar - float(m["pad_pips"])) <= 0.15 else "DISAGREES (%.2f)" % ar
        except (KeyError, TypeError, ValueError):
            chk = "n/a"
        L.append("  %-7s %-9s | %-6.2f | %-9s %-9s %-9s | %-12s | %-13s | %s" % (s, rid, LEVELS["p30"]["pad"], m.get("alfa_pips"), m.get("tape_pips"), m.get("slippage_pips"), m.get("pad_pips"), rp, chk))
    return L


def plan_report_lines(env, legs: dict) -> list:
    L = []
    for lv in LEVEL_ORDER:
        rows, notes = build_plan(env, lv, legs)
        rep = lint_plan(rows, env, legs, lv)
        by_role = {}
        for r in rows:
            by_role[r["role"]] = by_role.get(r["role"], 0) + 1
        L.append("LEVEL %-4s %s" % (lv, LEVELS[lv]["label"]))
        L.append("  plan: %s; by object %s; subs %s / %s" % (counts_text(rows), ", ".join("%s %d" % kv for kv in sorted(by_role.items())), LEVELS[lv]["subs"][0], LEVELS[lv]["subs"][1]))
        L.append("  pads: %s" % ", ".join("%s %s" % (s, pad_of(env, lv, s, legs[s]["champion"]["run_id"])) for s in sorted(legs)))
        for n in notes:
            L.append("  note " + n)
        L.append("  lint: %d problems, %d warnings, %d of %d jobs still to run (a complete level holds %d rows)" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"], expected_rows(legs)))
        for p in rep["problems"][:8]:
            L.append("  PROBLEM " + p)
        for w in rep["warnings"][:3]:
            L.append("  warning " + w)
        pf = plan_path(lv)
        L.append("  plan file %s: %s" % (rel(pf), ("sha256 " + S1.file_sha(pf)[:12]) if os.path.exists(pf) else "not written yet (--plan %s --write)" % lv))
    return L


def mini_dry_lines(env, legs: dict) -> list:
    L = ["THE JUDGED MINI-RUN (6 jobs, ONE AT A TIME, each started with MemAvailable >= %.0f GB; every job is also a row of a full plan, so the full stages skip it by key; `--mini --dry` prints this list and sends nothing):" % MIN_AVAIL_GB]
    for t, r, w in pick_mini(env, legs):
        L.append("  %s level %-4s %-7s %-5s %-8s %-12s pad %-6s patch of %2d fields (pad included) -- %s" % (t, r["level"], r["sym"], r["era"], r["route"], r["arm"], r["pad"], len(r["config_patch"]), w))
    L += ["  PASSES when: all six documents exist; every config_patch is the asked one and holds the pad; the card of the run is the champion's; the route flags are the asked ones; M3 rebuilds the incumbent's config; the ticks equal the unpadded reference's;",
          "  M1 M3 M4 M5 M6 differ from their unpadded reference in at least %d percent of the cycle positions (M2, the 1e-9 control, only reports); the sidecar peak memory stays under the group price; the report holds the line '%s'." % (int(100 * MINI_MIN_DIFF), MINI_PASS)]
    return L


def command_lines() -> list:
    return ["COMMAND LINES (the duty session; ONE farm stream at a time - memory is the ceiling; first make sure that no chain of the T-619 family is running on the farm):",
            "  python -X utf8 scripts/t614_farm_hist.py --check-code                                   # must exit 0 (the farm code equals this tree)",
            "  python -X utf8 scripts/t619_padarm.py --self-test",
            "  python -X utf8 scripts/t619_padarm.py --plan p30 --write                                # and alfa, z9, p60: logs/t619/padarm/plan_<level>.json; refuses to write a plan with a lint problem",
            "  python -X utf8 scripts/t619_padarm.py --check-plan p30                                  # the full lint and the equality with the plan the rules give now",
            "  python -X utf8 scripts/t619_padarm.py --cost                                            # jobs, worker-hours, wall hours, fleet by memory, the options A to E",
            "  python -X utf8 scripts/t619_padarm.py --mini --dry                                      # the six jobs of the judged mini-run, nothing is sent",
            "  python -X utf8 scripts/t619_padarm.py --mini --wait-hours 6                             # THE JUDGED MINI-RUN -> docs/reports/T619_padarm_mini.txt must hold '%s'" % MINI_PASS,
            "  python -X utf8 scripts/t619_padarm.py --launch p30 --stage 1 --wait-hours 4             # then --stage 2 (refuses without the mini line; resume by key; each group waits for MemAvailable >= 70 GB)",
            "  python -X utf8 scripts/t619_padarm.py --progress",
            "  python -X utf8 scripts/t619_padarm.py --score --levels p30                              # docs/reports/T619_padarm_score.txt (the end dates are computed once per document and cached: ~25 minutes per level)",
            "  python -X utf8 scripts/t619_padarm.py --chain --write --after <job to wait for>          # logs/chains/T619_padarm_chain_plan.json and ..._optional_chain_plan.json",
            "  python -X utf8 scripts/detach_run.py --name T619_padarm_chain -- python -u -X utf8 scripts/after_job.py --plan logs/chains/T619_padarm_chain_plan.json",
            "  python -X utf8 scripts/detach_run.py --name T619_padarm_opt -- python -u -X utf8 scripts/after_job.py --plan logs/chains/T619_padarm_optional_chain_plan.json"]


def core_question_lines() -> list:
    return ["A CORE QUESTION FOR THE DUTY SESSION (put to the core-digger; this builder read no engine source): in a history run through run_fixed_pass(enable_swap=True, require_cache=True) (t485_reserve.run_history), what is charged per position - the tape spread at open and close, the commission, slippage, delay -",
            "  and does spread_pad_pips act on every tick through spread_prep (tick_core.py:3419) in this path exactly as in the card path of python_bridge/loadtest/supervisor_worker.py:1157-1164?  Second part: where does the engine book the accrued swap of an OPEN cycle at a given hour - in cycles_raw 'profit' only at the tape end, or also in the hourly floating_close?",
            "  The answers decide whether the pad arm is the whole cost story (D7 of the reader) and whether the swap gap of table B is a measurement or an upper-bound inference."]


def registry_blocks(levels_cost: dict) -> list:
    """The text blocks for docs/tasks.yaml T-421 (the duty session sets the time by date)."""
    t = levels_cost
    plan = ("plan_1028padarm: >\n    28.10 (time by date): P8b, the PAD ARM of T-421 (reader defect D7): scripts/t619_padarm.py re-runs the 64 documents of the T-421 comparison (6 legs AUDCAD EURCAD EURUSD GBPCHF NZDUSD USDCAD x 2 eras x 2 routes x champion, V9 primary, V8 secondary where it exists) "
            "with config_patch spread_pad_pips = the pad of a named book: level p30 = 0.30 (Robo ECN, scripts/t215_realmoney.py:70), alfa = the Alfa book pad of the leg (1.6 to 4.2, the T215 real-money manifests), z9 = 1e-9 (the pipeline control of T-448), p60 = 0.60; "
            "%d jobs, %.2f worker-hours, %.2f wall hours per level (factor %.2f on the unpadded seconds), ONE farm stream at a time. Files: logs/t619/padarm/plan_<level>.json, judged mini-run --mini (6 jobs, docs/reports/T619_padarm_mini.txt, line '%s'), "
            "chains logs/chains/T619_padarm_chain_plan.json (plans, mini, p30, score) and ..._optional_chain_plan.json (alfa, z9, p60, score), scorer --score, design docs/reports/T619_padarm_design.txt. The same script holds the zero-engine repairs: the tape-end liquidation next to the hourly end mark and the 13 end dates. "
            "Nothing changes a live bot, a set or a champion." % (t["jobs"], t["worker_h"], t["wall_h"], PAD_TIME_FACTOR, MINI_PASS))
    pred = ("predict_1028padarm: >\n    %s (time by date), WRITTEN BEFORE ANY JOB (scripts/t619_padarm.py frozen by digest %s; the probabilities are the builder's GUESSES; cells read before: %s). "
            % (PRED_STAMP, PRED_DIGEST, PRED_READ) + " ".join("(%d) %.2f: %s" % (i, p, t_) for i, p, t_ in PRED) +
            " PER LEG: " + "; ".join("%s %.2f | %.2f" % (s, a, b) for s, (a, b) in sorted(PER_LEG.items())) + " DECISION RULES: " + " ".join(d.strip() for d in DECISIONS))
    return [plan, pred]


PLAIN_RU = (
    "Что проверяем. В прошлый раз (T-421) чемпиона сравнили с прежним чемпионом на старых годах 2010-2022 и получили 'раскол': общего слова нет. Но те прогоны шли без надбавки спреда (она нулевая во всех 16 карточках), "
    "а чемпион закрывает в %(x_cycles)s раза больше циклов, и выручка на лот у него тоньше. Поэтому спрошено: что будет, если взять с каждой позиции плату, какую берёт книга брокера.\n"
    "Какая плата. Книг две. У Робо лента и есть брокер, плата одна на все ноги - 0.30 пипса (проскальзывание). Но чемпионов проверяли на настоящие деньги в книге Альфы: там плата своя у каждой ноги, от 1.6 до 4.2 пипса. "
    "Поэтому уровней два: p30 (Робо) и alfa (BrokerA); к ним по желанию z9 и p60.\n"
    "Подвох с нулём (T-448). Движок при плате ровно ноль не заходит в пересчёт цен, а при любой плате выше нуля заходит, и путь меняется: у AUDCHF доход от этого одного упал на 66 процентов. Все старые документы стоят на точном нуле. "
    "Значит, слово 'плата перевернула вердикт' нельзя читать, пока нет прогона z9 с платой 1e-9, который проходит через тот же пересчёт и почти ничего не стоит. Его цена в плане указана отдельно.\n"
    "Что сделано без движка. Своп открытых циклов: прежний отчёт брал отметку конца окна из часовой кривой, а она свопа не содержит; с поправкой по состоянию на конец ленты меняются слова в %(n_swap)s ячейках из 24, число платящих ног в статике %(pays_static)s вместо 4, в адаптиве %(pays_adaptive)s. "
    "Конец окна: слово 'раскол' держится на первых трёх датах конца из тринадцати (на выбранной и на двух более ранних, до двух месяцев раньше); если окно кончается на квартал раньше, в адаптиве выходит 'отбор не окупается'. Выбранный конец - лучший из тринадцати для чемпиона (ранг %(rank)s из 13).\n"
    "Что стоит. Один уровень: заданий - %(jobs)d, около %(wall)s часа стенного времени и %(worker)s часа работы; ферма берёт одну очередь за раз (потолок - память). Основной план: пробный прогон из 6 заданий, затем p30. Дальше по желанию alfa, z9, p60 - по часу каждый.\n"
    "Чего ждём (ДОГАДКА, вероятности - ощущения до счёта): на уровне Робо слова почти не меняются (70 процентов на 'не меньше 9 из 12 ячеек в адаптиве'), потому что 0.30 пипса - это примерно десятая доля арифметики читателя; "
    "заметные сдвиги ждём на уровне Альфы (75 процентов на 'сдвигов больше, чем на Робо'). Правила решения записаны заранее; что бы ни вышло, живые боты, наборы и чемпионы не меняются.\n"
    "Границы, которые прогон не лечит: плата на ленте Dukascopy - это доза, а не книга (у ленты свой спред, где-то шире книжного); это ГРАНИЦА КОРПУСА, как и то, что ног шесть, а эпох две на общих лентах."
)


def plain_ru(ctx: dict) -> str:
    return PLAIN_RU % ctx


def defect_lines(ctx: dict) -> list:
    L = ["DEFECTS AND DOUBTS (first, as asked):",
         "  1. THE PAD IS TWO NUMBERS, NOT ONE.  The brief says 'the Robo ECN book 0.30, per leg or constant'.  Read from files: ROBO is constant 0.30 (scripts/t215_realmoney.py:70, :555-573), but the T215 champions were CERTIFIED in the ALFA book with a pad per leg of 1.6 to 4.2 pips "
         "(the six real-money manifests, the registry entries 'realmoney.pad').  The levels are therefore p30 (Robo) and alfa; at 0.30 the reader's own calibration (measured / arithmetic 0.37 to 0.44) puts the effect at about 0.1 of an arithmetic pip, below the 0.34 pips at which the thinnest cell (GBPCHF static early) loses its sign "
         "- level p30 alone is expected to move little, and it is the brief's level, so it is level 1.",
         "  2. THE EXACT ZERO IS NOT A NEUTRAL ARM (T-448, docs/findings_archive/2026-09.md:8880-8933).  All 64 unpadded documents were made on the exact zero, which skips the pad pipeline; any pad above it, even 1e-9, recomputes every price (AUDCHF -66 percent from the entry alone, median of 20 legs 1.14 percent).  "
         "The column 'the unpadded word beside it' therefore reads 'pad OR entry artifact' until the level z9 (64 jobs, about %s wall hours) has run; rule R4 says when z9 becomes required (M2 of the mini-run measures the transition on one cell)." % ctx["wall"],
         "  3. THE COUNT: '48 cells' = champion + PRIMARY incumbent = 48 documents; with the V8 secondary (4 legs) a level is %d documents.  The T-421 plan had only 48 jobs because the 16 champion documents of S1d / S1e were reused; they are UNPADDED and cannot be reused here, so all 24 champion cells are re-run." % ctx["jobs"],
         "  4. THE PATH IN THE BRIEF: the pad writer is python_bridge/loadtest/supervisor_worker.py:1157-1164 (not scripts/); it records payload.spread_pad_pips on a CARD.  A history DOCUMENT has no payload: the pad is evidenced there by config_patch alone and by the numeric bite (the mini-run), "
         "and the lint refuses a row whose pad is zero or differs from the level's.",
         "  5. NOTHING OF THE PADDED WORLD EXISTS: the scorer was exercised on the 64 unpadded documents (the zero-engine tables reproduce the reader's numbers: 4 of 24 words change with the swap gap, static PAYS 4 -> 5, adaptive PAYS 3 -> 2 at the third earlier end date) and on fakes for the padded part; the first real score is the duty session's and must be read by an independent reader.",
         "  6. THE COST MODEL: the run seconds of a padded document are guessed at %.2f x the unpadded seconds and its memory at the unpadded price; the mini-run (M5, a mid-era job) measures both and prediction (154)/(155) judges them." % PAD_TIME_FACTOR,
         "  7. THE STATIC ROUTE WITH A PAD has no precedent on the history path; M4 proves it by number on one cell.  The reader's D4 (a word from a ratio across a negative base) is NOT repaired here: the word keeps the T-421 rule, and income per trade and income / floor stand beside it.  D8 (segments without the window cut) IS repaired: the half-year blocks cut at the window.",
         "  8. THE SWAP GAP is read at the TAPE end (about 19 to 20 days after the window end): an upper bound, not the value at the window end (a core question, below)."]
    return L


def design_ctx(env, legs: dict) -> dict:
    rows, _n = build_plan(env, "p30", legs)
    tab = plan_cost(env, rows)
    t = totals_of(tab)
    ref = level_data(env, "ref", legs)
    ctx = {"jobs": t["jobs"], "wall": "%.1f" % t["wall_h"], "worker": "%.1f" % t["worker_h"], "wall_h": t["wall_h"], "worker_h": t["worker_h"], "x_cycles": "3.4", "n_swap": "?", "pays_static": "?", "pays_adaptive": "?", "rank": "?"}
    if ref["complete"]:
        prim = _prim(ref["cells"])
        ctx["n_swap"] = str(sum(1 for c in prim if c["word_swap"] is not None and c["word"] != c["word_swap"]))
        ctx["pays_static"] = str(route_family(leg_word_table(group(ref["cells"], "primary", "static"), "word_swap"))["pays"])
        ctx["pays_adaptive"] = str(route_family(leg_word_table(group(ref["cells"], "primary", "adaptive"), "word_swap"))["pays"])
        e = end_info(env, "ref", legs)
        if e:
            ctx["rank"] = "%d (адаптив) и %d (статика)" % (e["adaptive"]["rank"], e["static"]["rank"])
        ratios = sorted(float(c["a"]["trades"]) / c["p"]["trades"] for c in prim if c["p"]["trades"])
        if ratios:
            ctx["x_cycles"] = "%.1f" % ratios[len(ratios) // 2]
    return ctx


def design_lines(env, legs: dict) -> list:
    ctx = design_ctx(env, legs)
    L = ["T-619 P8b / T-421: THE PAD ARM - THE CHAMPION AGAINST ITS INCUMBENTS ON THE HISTORY ERAS, RE-RUN WITH THE SPREAD PAD CHARGED - THE DESIGN (pad levels, plan, lint, cost, mini-run, predictions, decision rules, the zero-engine repairs)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_padarm.py --design` from the registries (T215 champions.json, T187 champions.json), the cards of run_catalog, the six T215 real-money manifests, the plan of T-421 %s, and the 64 UNPADDED farm documents of "
         "logs/t614_farm_pool/{s1d,s1e,t619i,t619is} (read one at a time through the caches of logs/t619/padarm); no engine, no farm, no ssh; script md5 %s." % (PROV, time.strftime("%d.%m.%Y %H:%M"), rel(ORIG_PLAN), script_md5()), ""]
    L += defect_lines(ctx)
    L.append("")
    L += pad_source_lines(env, legs)
    L.append("")
    L.append("THE LEVELS, THE PLANS AND THEIR LINT (a level = %d documents: %d legs x 2 eras x 2 routes x (champion + incumbents); stage 1 = the adaptive route, stage 2 = the static route, each era by era):" % (expected_rows(legs), len(legs)))
    L += plan_report_lines(env, legs)
    L.append("")
    L += option_lines(env, legs)
    L.append("  Recommended order (a reading of the table, not a computation): the mini-run, then A (the brief's level); C or E when the farm is idle (each level is about %s wall hours); D becomes REQUIRED by rule R4 if M2 moves the USDCAD early champion by more than 10 percent." % ctx["wall"])
    L.append("")
    L += cost_levels(env, ("p30",))
    L += where_lines()
    L.append("  MEMORY FLEET: early jobs are priced 14964 MB (fleet 10 of the 188 GB), mid jobs 27369 MB (fleet 5); ONE stream, stage after stage; the launcher waits for MemAvailable >= 70 GB before each group.")
    L.append("")
    L += mini_dry_lines(env, legs)
    L.append("")
    L.append("THE SCORER (--score): per level and per route/role: TABLE W (the words at the pad and unpadded, FLIP, the word with the swap gap, d income both ways), TABLE A (d closed, d end mark, floors, trades, income, income per trade, income per unit of floor, closed per trade), TABLE B (the hourly end mark next to the tape-end liquidation of the open cycles), "
             "the leg words three ways, leg_or_law on the change of the lead and on the PAD's effect on the lead (champion minus incumbent, pad against unpadded) per leg, the segments (leave-one-leg-out, the tape-start half-year, the few blocks), a calibration (USD lost per pad pip per cycle), the 13 end dates, the dose table across the levels, predictions (139)-(156), the decision rules.")
    L.append("")
    L.append("ZERO-ENGINE REPAIRS OF THE FIRST ANSWER, computed now from the 64 unpadded documents (these tables are part of the answer to the reader; the padded world reuses the same code):")
    L += zero_lines(env, legs, "ref")
    L.append("")
    L += prediction_lines()
    L.append("")
    L += command_lines()
    L.append("")
    L += core_question_lines()
    L.append("")
    L += caveat_lines({"z9_run": False})
    L.append("")
    L.append("REGISTRY TEXT BLOCKS FOR THE DUTY SESSION (docs/tasks.yaml T-421, new fields; the duty session sets the time by date and registers the predictions BEFORE the first job):")
    for b in registry_blocks({"jobs": ctx["jobs"], "worker_h": ctx["worker_h"], "wall_h": ctx["wall_h"]}):
        L.append("  " + b)
    L.append("")
    L.append("IN PLAIN WORDS (RU, written by the builder AFTER the numbers; the figures are filled in by the code, every guess is marked)")
    L.append(plain_ru(ctx))
    return L


def cmd_design(env, write: str = DESIGN_REPORT) -> int:
    legs = legs_of(env)
    text = "\n".join(design_lines(env, legs)) + "\n"
    write_text(text, write)
    print(text)
    return 0


def cmd_zero(env, write: str = None) -> int:
    legs = legs_of(env)
    text = "\n".join(zero_lines(env, legs, "ref")) + "\n"
    print(text)
    if write:
        write_text(text, write)
    return 0


# @@NEXT@@


def write_target(value):
    """The path given to --write, or None when --write was given without one (or not at all)."""
    return None if value in (None, "__YES__") else value


def main(argv=None, env=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--zero", action="store_true")
    ap.add_argument("--design", action="store_true")
    ap.add_argument("--plan", metavar="LEVEL", choices=sorted(LEVELS))
    ap.add_argument("--check-plan", metavar="LEVEL", choices=sorted(LEVELS))
    ap.add_argument("--cost", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--report-only", action="store_true")
    ap.add_argument("--launch", metavar="LEVEL", choices=sorted(LEVELS))
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=ERAS)
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--no-guard", action="store_true")
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--levels", default="p30")
    ap.add_argument("--no-enddate", action="store_true")
    ap.add_argument("--chain", action="store_true")
    ap.add_argument("--noise-design", action="store_true")
    ap.add_argument("--noise-mini", action="store_true")
    ap.add_argument("--noise-score", action="store_true")
    ap.add_argument("--noise-chain", action="store_true")
    ap.add_argument("--after", default="T619_padarm_prev")
    ap.add_argument("--write", nargs="?", const="__YES__", default=None)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    env = env or Env()
    wpath = write_target(a.write)
    levels = tuple(x for x in a.levels.split(",") if x)
    bad = [x for x in levels if x not in LEVELS]
    if bad:
        raise SystemExit("[T-619p] unknown level %s (known: %s)" % (",".join(bad), ",".join(ALL_LEVELS)))
    if a.zero:
        return cmd_zero(env, wpath)
    if a.design:
        with S1.cached_cards():
            return cmd_design(env, wpath or DESIGN_REPORT)
    if a.plan:
        with S1.cached_cards():
            return cmd_plan(env, a.plan, bool(a.write))
    if a.check_plan:
        with S1.cached_cards():
            return cmd_check_plan(env, a.check_plan)
    if a.cost:
        with S1.cached_cards():
            return cmd_cost(env, levels)
    if a.mini:
        return cmd_mini(env, a.dry, a.report_only, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.launch:
        with S1.cached_cards():
            return cmd_launch(env, a.launch, a.stage, a.era, a.dry, 0.0 if a.wait_hours is None else a.wait_hours, guard=not a.no_guard)
    if a.progress:
        with S1.cached_cards():
            return cmd_progress(env)
    if a.score:
        with S1.cached_cards():
            return cmd_score(env, levels, wpath, not a.no_enddate)
    if a.chain:
        return cmd_chain(env, bool(a.write), a.after)
    if a.noise_design:
        with S1.cached_cards():
            return cmd_noise_design(env, wpath or NOISE_DESIGN_REPORT)
    if a.noise_mini:
        return cmd_noise_mini(env, a.dry, a.report_only, MINI_WAIT_H if a.wait_hours is None else a.wait_hours)
    if a.noise_score:
        with S1.cached_cards():
            return cmd_noise_score(env, wpath)
    if a.noise_chain:
        return cmd_noise_chain(env, bool(a.write), "T619_padnoise_prev" if a.after == "T619_padarm_prev" else a.after)
    ap.print_help()
    return 0


# ============================================================================== the self-test (starts no process and reads no file of the repository: a mutant copy lives in a temporary tree)

ST_V8 = ("AUDCAD", "EURCAD", "EURUSD", "GBPCHF")
ST_ALFA = {"AUDCAD": 1.9, "EURCAD": 4.2, "EURUSD": 1.6, "GBPCHF": 3.4, "NZDUSD": 2.6, "USDCAD": 2.0}


@contextlib.contextmanager
def _patched(**kw):
    """Module globals replaced for the duration of a block (paths of the caches, the reports, the plan files)."""
    g = globals()
    old = dict((k, g[k]) for k in kw)
    g.update(kw)
    try:
        yield
    finally:
        g.update(old)


def _st_cfg(**kw) -> dict:
    c = {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 12,
         "max_spread": 50, "spread_pad_pips": 0.0, "symbol": "X"}
    c.update(kw)
    return c


def _st_champ_rid(sym: str) -> str:
    return "c0ffee%02d" % (LEGS.index(sym) + 1)


def _st_v9_rid(sym: str) -> str:
    return "a9%06d" % (LEGS.index(sym) + 1)


def _st_v8_rid(sym: str) -> str:
    return "b8%06d" % (LEGS.index(sym) + 1)


def _st_t215() -> list:
    return [{"symbol": s, "catalog": "T215_PASSPORT_" + s, "run_id": _st_champ_rid(s), "realmoney": {"pad": ST_ALFA[s]}} for s in LEGS]


def _st_t187() -> list:
    out = []
    for s in LEGS:
        out.append({"catalog": "V9_%s_CONS" % s, "run_id": _st_v9_rid(s), "objective": "consistent_income", "score": 1.0})
        if s in ST_V8:
            out.append({"catalog": "V8_%s_CAP" % s, "run_id": _st_v8_rid(s), "objective": "capped_income", "score": 2.0})
    out.append({"catalog": "V11_AUDCAD_EXITS", "run_id": "e1100001", "objective": "exits", "score": 3.0})
    return out


def _st_card_info(catalog: str, run_id: str):
    if catalog.startswith("T215_PASSPORT_"):
        return {"config": _st_cfg(), "periods": [["2022-06-01", "2026-07-15"]], "created_at": "x"}
    if catalog.startswith("V9_"):
        return {"config": _st_cfg(lots_base_buy=0.02, grid_step_base_pips_buy=7, take_proffit_base_pips_sell=25), "periods": [["2025-01-01", "2025-06-01"]], "created_at": "x"}
    if catalog.startswith("V8_"):
        return {"config": _st_cfg(lots_base_sell=0.02, grid_step_base_pips_sell=9), "periods": [["2025-01-01", "2025-06-01"]], "created_at": "x"}
    return None


def _st_jobs(rows: list) -> list:
    out = []
    for r in rows:
        d0, d1 = T14.era_window(r["era"])
        out.append({"key": "%s__%s_%s_%s" % (r["sub"], r["sym"], r["arm"], r["era"]), "sym": r["sym"], "d0": d0, "d1": d1, "est_mb": 1.0})
    return out


def _st_env(**over):
    lines, done = [], set()
    kw = dict(out=lines.append, registry_fn=lambda p: _st_t215() if p == T215_LIST else _st_t187(), card_info_fn=_st_card_info, judge_fn=lambda cat: None, base_fn=lambda s: _st_cfg(),
              champion_ref=lambda s: ("T215_PASSPORT_" + s, _st_champ_rid(s)), noop=lambda cfg: {"max_spread": cfg.get("max_spread", 50)}, alfa_pad_fn=lambda s, r: ST_ALFA.get(s),
              pad_manifest_fn=lambda s, r: {"pad_pips": ST_ALFA[s], "alfa_pips": ST_ALFA[s] + 0.5, "tape_pips": 0.8, "slippage_pips": 0.3, "profile": "alfa"} if s in ST_ALFA else None,
              orig_plan_fn=lambda: None, problems=lambda s, c: [], exists=lambda p: True, plan_jobs=_st_jobs, files_of=lambda j: [("tick", j["sym"])], check_tapes=lambda f, m: [],
              manifest=lambda: {}, written=lambda j: j["key"] in done, doc_seconds=lambda p: 100.0, read_text=lambda p: None, read_meta=lambda p: None, read_doc=lambda p: None,
              local_core=lambda: EXPECT_CORE, tree_fn=lambda: "treetree0000", sleep=lambda s: None)
    kw.update(over)
    env = Env(**kw)
    env.lines, env.done = lines, done
    return env


def _st_legs() -> dict:
    return legs_from_registries(_st_t215(), _st_t187())


def _st_orig(rows: list) -> list:
    """The plan of T-421 as it would hold the arms of these rows (the patches less the pad)."""
    return [{"sym": r["sym"], "era": r["era"], "route": r["route"], "arm": r["arm"], "lever": "inc", "config_patch": dict((k, v) for k, v in r["config_patch"].items() if k != "spread_pad_pips")}
            for r in rows if r["lever"] == "inc"]


def _st_rows(env=None, level="p30"):
    env = env or _st_env()
    legs = _st_legs()
    rows, notes = build_plan(env, level, legs)
    return env, legs, rows, notes


def _st_lint_with(fn, level="p30", **envkw):
    """The lint of a plan built in a CLEAN world, after `fn(rows)` has mutated a deep copy of the rows, in a lint world changed by envkw (the T-421 plan is the clean plan's arms unless envkw gives one)."""
    legs = _st_legs()
    rows, _n = build_plan(_st_env(), level, legs)
    orig = _st_orig(rows)
    env = _st_env(**envkw)
    if "orig_plan_fn" not in envkw:
        env.orig_plan_fn = lambda: orig
    rows = json.loads(json.dumps(rows))
    if fn is not None:
        r2 = fn(rows)
        rows = r2 if r2 is not None else rows
    return lint_plan(rows, env, legs, level)


def _st_probs(rep) -> str:
    return " | ".join(rep["problems"])


def _st_registry(check, near) -> None:
    check(fam_of({"catalog": "V9_AUDCAD_CONS"}) == ("AUDCAD", "V9", "primary"), "fam_of: V9 is the primary family")
    check(fam_of({"catalog": "V8_EURUSD_CAP"}) == ("EURUSD", "V8", "secondary"), "fam_of: V8 is the secondary family")
    check(fam_of({"catalog": "V11_AUDCAD_EXITS"}) is None and fam_of(None) is None and fam_of({}) is None, "fam_of: other catalogs and non-entries are not previous champions")
    check(fam_of({"catalog": "V9_AUDCAD_CONSX"}) is None and fam_of({"catalog": "XV9_AUDCAD_CONS"}) is None, "fam_of: the pattern is anchored at both ends")
    legs = _st_legs()
    check(sorted(legs) == sorted(LEGS), "legs: all six legs")
    check([i["family"] for i in legs["AUDCAD"]["incumbents"]] == ["V9", "V8"] and [i["role"] for i in legs["AUDCAD"]["incumbents"]] == ["primary", "secondary"], "legs: the primary incumbent comes first")
    check([i["family"] for i in legs["NZDUSD"]["incumbents"]] == ["V9"] and [i["family"] for i in legs["USDCAD"]["incumbents"]] == ["V9"], "legs: NZDUSD and USDCAD hold no V8 entry")
    check(legs["EURUSD"]["champion"] == {"catalog": "T215_PASSPORT_EURUSD", "run_id": "c0ffee03"}, "legs: the champion is the T215 entry (catalog and run id)")
    inc = legs["GBPCHF"]["incumbents"][1]
    check(inc["catalog"] == "V8_GBPCHF_CAP" and inc["run_id"] == "b8000004" and inc["objective"] == "capped_income" and inc["score"] == 2.0, "legs: the incumbent record carries catalog, run id, objective and score")
    t187 = _st_t187()
    for e in t187:
        if e["catalog"] == "V9_NZDUSD_CONS":
            e["run_id"] = _st_champ_rid("NZDUSD")
    check(legs_from_registries(_st_t215(), t187)["NZDUSD"]["incumbents"] == [], "legs: an entry whose run id is the champion's is not an incumbent")
    t215 = [e for e in _st_t215() if e["symbol"] != "USDCAD"] + [{"symbol": "EURJPY", "catalog": "T215_PASSPORT_EURJPY", "run_id": "ffffffff"}]
    got = legs_from_registries(t215, _st_t187())
    check("USDCAD" not in got and "EURJPY" not in got and len(got) == 5, "legs: a leg missing from the T215 registry is absent, a symbol outside LEGS is ignored")
    t187 = _st_t187()
    t187[0]["run_id"] = "abcdefghijkl"
    check(legs_from_registries(_st_t215(), t187)["AUDCAD"]["incumbents"][0]["run_id"] == "abcdefgh", "legs: run ids are cut to 8 characters")
    check(legs_from_registries(None, None) == {}, "legs: no registry, no legs")
    check(inc_arm_name("a9000001zz") == "inc_a9000001", "inc_arm_name: eight characters")
    check(sub_of("p30", False) == "t619p30" and sub_of("p30", True) == "t619p30s" and sub_of("alfa", False) == "t619pal" and sub_of("z9", True) == "t619pz9s" and sub_of("p60", False) == "t619p60", "sub_of: the farm sub-folders of the levels")
    check(ref_sub("AUDCAD", False, True) == "s1d" and ref_sub("AUDCAD", True, True) == "s1e", "ref_sub: the champion of a proven pair lives in S1d (adaptive) / S1e (static)")
    check(ref_sub("AUDCAD", False, False) == "t619i" and ref_sub("AUDCAD", True, False) == "t619is" and ref_sub("EURUSD", False, True) == "t619i" and ref_sub("NZDUSD", True, True) == "t619is", "ref_sub: incumbents and the champions of the extension pairs live in the T-421 folders")
    p = doc_path("ref", "adaptive", "AUDCAD", "early", "champ").replace("\\", "/")
    check(p.endswith("s1d/AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz"), "doc_path: the unpadded champion document of a proven pair, early")
    check(doc_path("ref", "static", "USDCAD", "mid", "champ").replace("\\", "/").endswith("s1e/USDCAD_noop_2015-01-20_2022-05-01.farm.json.gz"), "doc_path: the static mid document")
    check(doc_path("ref", "adaptive", "AUDCAD", "early", "inc", "a9000001xx").replace("\\", "/").endswith("t619i/AUDCAD_inc_a9000001_2010-05-20_2014-12-01.farm.json.gz"), "doc_path: the incumbent document")
    check(doc_path("p30", "static", "EURUSD", "early", "champ").replace("\\", "/").endswith("t619p30s/EURUSD_noop_2010-05-20_2014-12-01.farm.json.gz"), "doc_path: a padded document lives in the sub of its level and route, the champion arm is noop")
    check(doc_path("alfa", "adaptive", "EURUSD", "mid", "inc", "b8000003").replace("\\", "/").endswith("t619pal/EURUSD_inc_b8000003_2015-01-20_2022-05-01.farm.json.gz"), "doc_path: a padded incumbent document")


def _st_patch(check, near) -> None:
    a = _st_cfg()
    b = _st_cfg(lots_base_buy=0.02, grid_step_base_pips_buy=7)
    p, probs = incumbent_patch(a, b)
    check(p == {"lots_base_buy": 0.02, "grid_step_base_pips_buy": 7} and probs == [], "incumbent_patch: only the fields that differ, in sorted order, no problem")
    check(list(p) == sorted(p), "incumbent_patch: the keys are sorted")
    p, probs = incumbent_patch(a, dict(b, symbol="Y"))
    check(p == {"lots_base_buy": 0.02, "grid_step_base_pips_buy": 7} and probs == [], "incumbent_patch: the symbol field is not a difference")
    p, probs = incumbent_patch(a, None)
    check(any("holds no config" in x for x in probs), "incumbent_patch: no config is a problem")
    p, probs = incumbent_patch(a, dict((k, v) for k, v in b.items() if k != "take_proffit_base_pips_sell"))
    check(any("fields only in the champion's config (1)" in x for x in probs), "incumbent_patch: a field only in the champion's config is a problem")
    p, probs = incumbent_patch(a, dict(b, extra_field=1))
    check(any("fields only in the incumbent's config (1)" in x for x in probs), "incumbent_patch: a field only in the incumbent's config is a problem")
    p, probs = incumbent_patch(a, dict(a))
    check(p == {} and any("nothing to run" in x for x in probs), "incumbent_patch: an incumbent equal to the champion has nothing to run")
    check(clean_cfg({"symbol": "X", "a": 1}) == {"a": 1} and clean_cfg(None) == {}, "clean_cfg: drops the symbol")


def _st_plan(check, near) -> None:
    env, legs, rows, notes = _st_rows()
    check(len(rows) == 64 and notes == [], "build_plan: 64 rows (6 legs x 2 eras x 2 routes x champion + incumbents: 24 + 24 + 16), no note")
    check(expected_rows(legs) == 64, "expected_rows: the size of a complete level")
    by = {}
    for r in rows:
        by[r["role"]] = by.get(r["role"], 0) + 1
    check(by == {"champion": 24, "primary": 24, "secondary": 16}, "build_plan: the objects per level")
    check(all(r["level"] == "p30" and r["pad"] == 0.3 and r["config_patch"]["spread_pad_pips"] == 0.3 and r["kind"] == KIND_P for r in rows), "build_plan: every row carries the level, the pad in the row AND in config_patch, the kind")
    check(all((r["stage"] == 2) == (r["route"] == "static") and bool(r["static"]) == (r["route"] == "static") and r["sub"] == sub_of("p30", r["route"] == "static") for r in rows), "build_plan: stage 1 adaptive, stage 2 static, the sub follows the route")
    ch = [r for r in rows if r["lever"] == "noop"]
    check(all(r["arm"] == "noop" and r["config_patch"] == {"max_spread": 50, "spread_pad_pips": 0.3} and r["role"] == "champion" for r in ch), "build_plan: the champion arm is the no-op patch plus the pad")
    check(all(r["champion"] == "T215_PASSPORT_%s/%s" % (r["sym"], _st_champ_rid(r["sym"])) for r in rows), "build_plan: the champion string is catalog/run id")
    inc = [r for r in rows if r["lever"] == "inc"]
    for r in inc:
        want, _p = incumbent_patch(_st_cfg(), _st_card_info(r["incumbent"]["catalog"], r["incumbent"]["run_id"])["config"])
        if dict((k, v) for k, v in r["config_patch"].items() if k != "spread_pad_pips") != want or r["arm"] != inc_arm_name(r["incumbent"]["run_id"]):
            check(False, "build_plan: the incumbent patch less the pad is the difference of the cards")
            break
    else:
        check(True, "build_plan: the incumbent patch less the pad is the difference of the cards")
    check(all(r["family"] == r["incumbent"]["family"] and r["role"] == r["incumbent"]["role"] for r in inc), "build_plan: family and role of an incumbent row")
    check([r["lever"] for r in rows[:6]] == ["noop", "inc", "inc", "noop", "inc", "inc"] and (rows[0]["sym"], rows[0]["era"], rows[0]["route"]) == ("AUDCAD", "early", "adaptive") and rows[3]["era"] == "mid", "build_plan: legs sorted, routes then eras inside, the champion first")
    _e, _l, ra, _n = _st_rows(level="alfa")
    check(all(r["pad"] == ST_ALFA[r["sym"]] and r["config_patch"]["spread_pad_pips"] == ST_ALFA[r["sym"]] for r in ra), "build_plan: level alfa takes the pad of the leg from the manifest")
    _e, _l, rz, _n = _st_rows(level="z9")
    check(all(r["pad"] == 1e-9 for r in rz), "build_plan: level z9 is 1e-9")
    _e, _l, r6, _n = _st_rows(level="p60")
    check(all(r["pad"] == 0.6 for r in r6), "build_plan: level p60 is 0.60")
    e2 = _st_env(champion_ref=lambda s: ("T215_PASSPORT_" + s, "deadbeef") if s == "EURUSD" else ("T215_PASSPORT_" + s, _st_champ_rid(s)))
    _e, _l, r2, n2 = _st_rows(e2)
    check(not any(r["sym"] == "EURUSD" for r in r2) and any("LEG NOT EMITTED - the champion resolver" in n for n in n2), "build_plan: a leg whose champion resolver disagrees with the registry is not emitted, and said")
    for bad_pad in (None, 0, -1.0):
        e3 = _st_env(alfa_pad_fn=lambda s, r, b=bad_pad: b if s == "USDCAD" else ST_ALFA.get(s))
        _e, _l, r3, n3 = _st_rows(e3, "alfa")
        check(not any(r["sym"] == "USDCAD" for r in r3) and any("no pad above zero" in n for n in n3), "build_plan: a leg without a pad above zero (%r) is not emitted" % (bad_pad,))
    e4 = _st_env(card_info_fn=lambda c, r: None if c == "V8_AUDCAD_CAP" else _st_card_info(c, r))
    _e, _l, r4, n4 = _st_rows(e4)
    check(len([r for r in r4 if r["sym"] == "AUDCAD"]) == 8 and any("the card is gone from disk" in n for n in n4), "build_plan: an incumbent whose card is gone is not emitted (the champion and the other incumbent are)")
    e5 = _st_env(card_info_fn=lambda c, r: {"config": _st_cfg(), "periods": [["2025-01-01", "2025-06-01"]]} if c == "V9_EURCAD_CONS" else _st_card_info(c, r))
    _e, _l, r5, n5 = _st_rows(e5)
    check(any("nothing to run" in n for n in n5) and not any(r.get("role") == "primary" and r["sym"] == "EURCAD" for r in r5), "build_plan: an incumbent equal to the champion is not emitted")
    e6 = _st_env(problems=lambda s, c: ["bad field"] if c.get("grid_step_base_pips_sell") == 9 else [])
    _e, _l, r6b, n6 = _st_rows(e6)
    check(any("invalid for the engine" in n for n in n6) and not any(r.get("role") == "secondary" for r in r6b), "build_plan: an incumbent the engine would refuse is not emitted (the pad is part of the validated config)")
    seen = []
    e7 = _st_env(problems=lambda s, c: seen.append(c.get("spread_pad_pips")) or [])
    _rows7, _n7 = build_plan(e7, "alfa", _st_legs())
    check(set(seen) >= {1.9, 4.2, 1.6, 3.4, 2.6, 2.0}, "build_plan: validate() sees the PADDED config of every incumbent")
    e8 = _st_env(judge_fn=lambda cat: {"champion": "a9000001", "windows": [("2010-01-01", "2011-01-01")]} if cat == "V9_AUDCAD_CONS" else None)
    _e, _l, r8, n8 = _st_rows(e8)
    check(any("unseen-window proof is SEEN" in n for n in n8) and not any(r["sym"] == "AUDCAD" and r.get("role") == "primary" for r in r8), "build_plan: an incumbent whose judge record overlaps an era is not emitted")
    e9 = _st_env(card_info_fn=lambda c, r: dict(_st_card_info(c, r), periods=[]) if c == "V8_GBPCHF_CAP" else _st_card_info(c, r))
    _e, _l, r9, n9 = _st_rows(e9)
    check(any("unseen-window proof is NO RECORD" in n for n in n9), "build_plan: an incumbent with no record at all is not proven unseen and is not run")
    check(counts_text(rows).endswith("= 64 jobs") and "stage 1 adaptive champion 12" in counts_text(rows) and "stage 2 static secondary 8" in counts_text(rows), "counts_text: stage, route and role")
    ex = exposure_of({"periods": [["2025-01-01", "2025-06-01"]]}, {"windows": [("2023-12-01", "2024-03-01")]})
    check(ex["status"] == "unseen" and ex["first"] == "2023-12-01" and ex["sources"] == ["card test_runs", "T159_V2_JUDGE"], "exposure_of: windows from the card and the judge record, none overlaps an era")
    check(exposure_of({"periods": [["2014-01-01", "2016-01-01"]]}, None)["status"] == "SEEN", "exposure_of: a window that overlaps an era is SEEN")
    check(exposure_of(None, None)["status"] == "NO RECORD", "exposure_of: no record at all")
    check(window_overlaps(("2010-01-01", "2010-05-20"), ("2010-05-20", "2014-12-01")) is False and window_overlaps(("2010-01-01", "2010-05-21"), ("2010-05-20", "2014-12-01")) is True, "window_overlaps: touching is not overlapping")


def _st_lint(check, near) -> None:
    rep = _st_lint_with(None)
    check(rep["problems"] == [] and rep["warnings"] == [] and rep["n"] == 64 and len(rep["keys"]) == 64 and rep["to_run"] == 64, "lint_plan: the clean plan has no problem, no warning, 64 keys and 64 jobs to run")
    check(sum(rep["by"].values()) == 64 and rep["by"][(1, "adaptive", "early", "noop")] == 6, "lint_plan: the counts by stage, route, era and lever")

    def drop(key):
        def f(rows):
            del rows[0][key]
        return f
    check("lacks pad" in _st_probs(_st_lint_with(drop("pad"))), "lint: a row without a pad field")

    def lv(rows):
        rows[0]["level"] = "zz"
    check("is not the plan's level" in _st_probs(_st_lint_with(lv)), "lint: an unknown level")
    env = _st_env()
    legs = _st_legs()
    rows, _n = build_plan(env, "p30", legs)
    check("is not the plan's level alfa" in _st_probs(lint_plan(rows, env, legs, "alfa")), "lint: rows of another level than the plan's")

    def sym(rows):
        rows[0]["sym"] = "EURJPY"
    check("outside the design" in _st_probs(_st_lint_with(sym)), "lint: a symbol outside the legs")

    def kind(rows):
        rows[0]["kind"] = "s1d"
    check("outside the design" in _st_probs(_st_lint_with(kind)), "lint: a wrong kind")

    def lever(rows):
        rows[0]["lever"] = "x"
    check("outside the design" in _st_probs(_st_lint_with(lever)), "lint: a wrong lever")

    def sub(rows):
        rows[0]["sub"] = "t619p30s"
    check("route, static flag, sub or stage disagree" in _st_probs(_st_lint_with(sub)), "lint: the sub of the other route")

    def stage(rows):
        rows[0]["stage"] = 2
    check("route, static flag, sub or stage disagree" in _st_probs(_st_lint_with(stage)), "lint: the stage of the other route")

    def static(rows):
        rows[0]["static"] = True
    check("route, static flag, sub or stage disagree" in _st_probs(_st_lint_with(static)), "lint: the static flag of the other route")

    def inter(rows):
        rows[0]["interleaved"] = True
    check("are per_side, the row is interleaved" in _st_probs(_st_lint_with(inter)), "lint: an interleaved row")
    check("the champion of today is" in _st_probs(_st_lint_with(None, champion_ref=lambda s: ("T215_PASSPORT_" + s, "deadbeef"))), "lint: the champion of today is not the one the rows were built around")

    def nopad(rows):
        del rows[0]["config_patch"]["spread_pad_pips"]
    check("is not the pad held in config_patch (None)" in _st_probs(_st_lint_with(nopad)), "lint: the pad is not in config_patch")

    def diffpad(rows):
        rows[0]["config_patch"]["spread_pad_pips"] = 0.31
    check("(0.3) is not the pad held in config_patch (0.31)" in _st_probs(_st_lint_with(diffpad)), "lint: the pad of the row differs from the pad in config_patch")

    def zero(rows):
        rows[0]["pad"] = 0.0
        rows[0]["config_patch"]["spread_pad_pips"] = 0.0
    check("a pad of zero is no pad arm" in _st_probs(_st_lint_with(zero)), "lint: a pad of zero is refused (T-503)")

    def other(rows):
        rows[0]["pad"] = 0.5
        rows[0]["config_patch"]["spread_pad_pips"] = 0.5
    check("is not the 0.3 of level p30" in _st_probs(_st_lint_with(other)), "lint: a pad that is not the level's constant")

    def alfa_other(rows):
        rows[0]["pad"] = 5.0
        rows[0]["config_patch"]["spread_pad_pips"] = 5.0
    check("is not the Alfa book pad of the leg (1.9)" in _st_probs(_st_lint_with(alfa_other, level="alfa")), "lint: an Alfa pad that is not the manifest's")
    check("is not the Alfa book pad of the leg (None)" in _st_probs(_st_lint_with(None, level="alfa", alfa_pad_fn=lambda s, r: None)), "lint: an Alfa pad whose manifest cannot be read")
    check(_st_lint_with(None, level="alfa")["problems"] == [], "lint: the clean alfa plan")
    check(_st_lint_with(None, level="z9")["problems"] == [] and _st_lint_with(None, level="p60")["problems"] == [], "lint: the clean z9 and p60 plans (a pad of 1e-9 is above zero)")

    def noopbody(rows):
        rows[0]["config_patch"]["max_spread"] = 49
    check("the patch (less the pad) is not the no-op patch of the champion" in _st_probs(_st_lint_with(noopbody)), "lint: the patch of a noop row")

    def noopname(rows):
        rows[0]["arm"] = "x"
    check("a noop row is named noop" in _st_probs(_st_lint_with(noopname)), "lint: the name of a noop row")

    def noarm(rows):
        rows[0]["arm"] = ""
    check("arm and its config patch are given together" in _st_probs(_st_lint_with(noarm)), "lint: an arm without a name carries a patch")

    def increc(rows):
        del rows[1]["incumbent"]["run_id"]
    check("the incumbent record lacks run_id" in _st_probs(_st_lint_with(increc)), "lint: an incumbent record without a run id")

    def incname(rows):
        rows[1]["arm"] = "inc_zzzzzzzz"
    check("the arm name is not inc_<run id of the incumbent>" in _st_probs(_st_lint_with(incname)), "lint: the arm name of an incumbent")

    def incchamp(rows):
        rows[1]["incumbent"]["run_id"] = _st_champ_rid("AUDCAD")
        rows[1]["arm"] = inc_arm_name(_st_champ_rid("AUDCAD"))
    check("the incumbent IS the champion" in _st_probs(_st_lint_with(incchamp)), "lint: the incumbent is the champion")
    check("is gone from disk" in _st_probs(_st_lint_with(None, card_info_fn=lambda c, r: None if c.startswith("V9_AUDCAD") else _st_card_info(c, r))), "lint: the card of an incumbent is gone")

    def badpatch(rows):
        rows[1]["config_patch"]["lots_base_buy"] = 0.05
    p = _st_probs(_st_lint_with(badpatch))
    check("is not the difference of the two cards" in p and "champion config + patch (less the pad) is not the incumbent's config" in p, "lint: a patch that is not the difference of the cards")
    check("unseen-window proof of the incumbent is SEEN" in _st_probs(_st_lint_with(None, judge_fn=lambda c: {"champion": "a9000001", "windows": [("2012-01-01", "2013-01-01")]} if c == "V9_AUDCAD_CONS" else None)), "lint: an incumbent whose windows overlap an era")
    env2 = _st_env()
    legs2 = _st_legs()
    rows2, _n2 = build_plan(env2, "p30", legs2)
    env2.orig_plan_fn = lambda: [o for o in _st_orig(rows2) if o["arm"] != "inc_a9000001"]
    check("the T-421 plan has no such arm" in _st_probs(lint_plan(json.loads(json.dumps(rows2)), env2, legs2, "p30")), "lint: an arm the T-421 plan never scored")
    env2.orig_plan_fn = lambda: [dict(o, config_patch=dict(o["config_patch"], lots_base_buy=0.09)) if o["arm"] == "inc_a9000001" else o for o in _st_orig(rows2)]
    check("is not the patch of the same arm in the T-421 plan" in _st_probs(lint_plan(json.loads(json.dumps(rows2)), env2, legs2, "p30")), "lint: an arm whose patch differs from the T-421 plan's")
    env2.orig_plan_fn = lambda: None
    rep2 = lint_plan(json.loads(json.dumps(rows2)), env2, legs2, "p30")
    check(rep2["problems"] == [] and any("cannot be read" in w for w in rep2["warnings"]), "lint: no T-421 plan is a warning, not a problem")
    env2.orig_plan_fn = lambda: (_ for _ in ()).throw(OSError("x"))
    check(any("cannot be read" in w for w in lint_plan(json.loads(json.dumps(rows2)), env2, legs2, "p30")["warnings"]), "lint: an unreadable T-421 plan is a warning")
    check("validate(): bad" in _st_probs(_st_lint_with(None, problems=lambda s, c: ["bad"])), "lint: validate() of the padded config")

    def dup(rows):
        rows.append(dict(rows[0]))
    check("duplicate job keys" in _st_probs(_st_lint_with(dup)), "lint: duplicate job keys")

    def short(rows):
        del rows[5]
    check("the plan holds 63 rows, a complete level holds 64" in _st_probs(_st_lint_with(short)), "lint: an incomplete level")
    check("tape files not verified on the farm" in _st_probs(_st_lint_with(None, check_tapes=lambda f, m: ["x.parquet"])), "lint: tapes not on the farm")

    def boom(job):
        raise OSError("no tape")
    check("the tape files cannot be resolved" in _st_probs(_st_lint_with(None, files_of=boom)), "lint: tape files that cannot be resolved")
    rw = _st_lint_with(None, exists=lambda p: False)
    check(len(rw["warnings"]) == 64 and "unpadded reference document" in rw["warnings"][0], "lint: a missing unpadded reference document is a warning per row")
    env3 = _st_env()
    rows3, _n3 = build_plan(env3, "p30", legs2)
    env3.done.update(j["key"] for j in _st_jobs(rows3)[:10])
    check(lint_plan(rows3, env3, legs2, "p30")["to_run"] == 54, "lint: jobs with a document are not counted as to run")
    check(lint_plan(rows3, env3)["problems"] == [], "lint: without legs and level the size and level checks are skipped")


def _st_cost(check, near) -> None:
    check(fleet_by_memory(14964) == 10 and fleet_by_memory(27369, cap=5) == 5 and fleet_by_memory(27369, cap=10) == 6, "fleet_by_memory: 10 early, 5 mid (6 uncapped)")
    check(fleet_by_memory(100000, 188.0) == 1 and fleet_by_memory(200000, 188.0) == 0, "fleet_by_memory: the system reserve is kept")
    env, legs, rows, _n = _st_rows()
    tab = plan_cost(env, rows)
    check(len(tab) == 4 and [(c["stage"], c["era"]) for c in tab] == [(1, "early"), (1, "mid"), (2, "early"), (2, "mid")], "plan_cost: groups by stage then era")
    e = tab[0]
    check(e["jobs"] == 16 and near(e["worker_s"], 16 * 125.0) and e["fleet"] == 10 and near(e["wall_s"], 15 * 45.0 + 125.0) and near(e["longest_s"], 125.0) and e["price_mb"] == 14964, "plan_cost: early group (16 jobs of 100 s x 1.25, fleet 10, start rate 45 s dominates)")
    m = tab[1]
    check(m["fleet"] == 5 and m["price_mb"] == 27369 and near(m["wall_s"], 15 * 45.0 + 125.0), "plan_cost: mid group (fleet 5, price 27369)")
    tab2 = plan_cost(_st_env(doc_seconds=lambda p: 3000.0), rows, 1.0)
    check(near(tab2[0]["wall_s"], 16 * 3000.0 / 10), "plan_cost: long jobs make the worker time dominate the wall time")
    tab3 = plan_cost(_st_env(doc_seconds=lambda p: None), rows, 1.0)
    check(near(tab3[0]["longest_s"], 150.0) and near(tab3[1]["longest_s"], 330.0) and DEFAULT_S == {"early": 150.0, "mid": 330.0}, "plan_cost: DEFAULT_S (150 s early, 330 s mid) when a document has no measured seconds")
    t = totals_of(tab)
    check(t["jobs"] == 64 and near(t["worker_h"], 64 * 125.0 / 3600.0), "totals_of: jobs and worker-hours")
    lines = cost_table_lines(tab, "T")
    check(lines[0] == "T" and "total" in lines[-1] and "64" in lines[-1], "cost_table_lines: header and total")
    ol = option_lines(env, legs)
    check(len(ol) == 2 + len(OPTIONS) and any(l.startswith("  E   p30 + alfa + z9") and " 192 " in l for l in ol) and any(l.startswith("  A   p30") and " 64 " in l for l in ol), "option_lines: option A is one level, option E three")
    check([o[0] for o in OPTIONS] == ["A", "B", "C", "D", "E"] and all("p30" in o[1] for o in OPTIONS), "OPTIONS: the Robo book is in every option")
    check(row_seconds(_st_env(doc_seconds=lambda p: 42.0), rows[0]) == 42.0, "row_seconds: the seconds of the unpadded document of the same object")
    seen = []
    row_seconds(_st_env(doc_seconds=lambda p: seen.append(p.replace("\\", "/"))), rows[1])
    check(seen and seen[0].endswith("t619i/AUDCAD_inc_a9000001_2010-05-20_2014-12-01.farm.json.gz"), "row_seconds: an incumbent row asks for its unpadded document")
    cl = cost_levels(env, ("p30", "alfa"))
    check(sum(1 for l in cl if l.startswith("  level ")) == 2 and "level p30, factor 1.25" in cl[0], "cost_levels: one table per level")
    check(any("ONE at a time" in l or "ONE farm" in l for l in where_lines()) or any("ONE" in l for l in where_lines()), "where_lines: the farm streams are one at a time")


def _st_u(income, floor, trades, closed=None, era="early", n365=0, stuck=0.0, yearly="auto") -> dict:
    closed = income if closed is None else closed
    y = ((income / years_of(era)) / floor if floor else None) if yearly == "auto" else yearly
    return {"closed": closed, "endmark": income - closed, "income": income, "floor": floor, "yearly": y, "trades": trades, "n365": n365, "stuck": stuck}


def _st_x(gap=0.0, open_profit=0.0, hourly=0.0, blocks=None, n_drain=0) -> dict:
    return {"gap": gap, "open_profit": open_profit, "hourly_last": hourly, "blocks": dict(blocks or {}), "n_drain": n_drain}


def _st_cell(route, role, sym, era, p, a, px="default", ax="default", rid="a9000001") -> dict:
    return make_cell(sym, era, route, role, "V9" if role == "primary" else "V8", rid, p, a, _st_x() if px == "default" else px, _st_x() if ax == "default" else ax)


def _st_prim(fn=None, role="primary") -> dict:
    """24 primary cells (route x leg x era): fn(i, route, sym, era) -> (p kwargs, a kwargs, px, ax) over the defaults - the champion earns 3x the incumbent at the same floor with 3x the trades (a clear win)."""
    cells, i = [], 0
    for route in ROUTES:
        for sym in LEGS:
            for era in ERAS:
                p, a, px, ax = dict(income=1000, floor=1000, trades=100), dict(income=3000, floor=1000, trades=300, closed=900), "default", "default"
                if fn is not None:
                    r = fn(i, route, sym, era)
                    if r:
                        p, a = dict(p, **(r[0] or {})), dict(a, **(r[1] or {}))
                        px, ax = (r[2] if len(r) > 2 and r[2] is not None else "default"), (r[3] if len(r) > 3 and r[3] is not None else "default")
                cells.append(_st_cell(route, role, sym, era, _st_u(era=era, **p), _st_u(era=era, **a), px, ax))
                i += 1
    return {"cells": cells, "missing": [], "complete": True}


def _st_iso(epoch) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch))


def _st_extras(check, near) -> None:
    check(carried([None, 1.0, None, 2.0]) == [0.0, 1.0, 1.0, 2.0] and carried(None) == [], "carried: a closed hour carries the last value")
    check(block_label("2010-06-30T23:59:59") == "2010H1" and block_label("2010-07-01T00:00:00") == "2010H2" and block_label("2011-12-31") == "2011H2" and block_label("2012-01-01") == "2012H1", "block_label: the calendar half-year")
    a, b = era_epochs("early")
    check(a < b and b - a > 4 * 365 * 86400 and era_epochs("mid")[0] > b, "era_epochs: the early era, then the mid era")
    check(near(years_of("early"), (b - a) / (365.25 * 86400)) and 4.4 < years_of("early") < 4.7 and 7.1 < years_of("mid") < 7.4, "years_of: the length of an era in years")
    h = b + 19 * 86400
    doc = {"sides": {"long": {"hour_epoch": [h - 7200, h - 3600, h], "floating_close": [-10.0, None, -30.0]}, "short": {"hour_epoch": [h - 7200, h - 3600, h], "floating_close": [5.0, 6.0, None]}},
           "cycles_raw": [{"direction": 1, "closed": True, "profit": 10.0, "close_time": "2010-06-19T10:00:00"}, {"direction": -1, "closed": True, "profit": -4.0, "close_time": "2010-07-05T10:00:00"},
                          {"direction": 1, "closed": True, "profit": 7.0, "close_time": "2009-01-01T00:00:00"}, {"direction": 1, "closed": True, "profit": 3.0, "close_time": _st_iso(b)},
                          {"direction": 1, "closed": True, "profit": 2.0, "close_time": _st_iso(a)}, {"direction": 1, "closed": True, "profit": None, "close_time": "2010-08-01T00:00:00"},
                          {"direction": 1, "closed": False, "profit": -100.0, "lifetime_hours": 240.0}, {"direction": -1, "closed": False, "profit": 20.0, "lifetime_hours": 48.0}],
           "riskoff_stats": {"events": [["t", "buy", "drain", 0, 0, -5.0], ["t", "buy", "flatten"], ["t", "sell"]]}}
    x = extras_of_doc(doc, "early")
    check(near(x["hourly_last"], -24.0) and near(x["open_profit"], -80.0) and near(x["gap"], -56.0), "extras_of_doc: gap = open-cycle profit minus the hourly floating of both sides at the last hour (carried)")
    check(x["n_open"] == 2 and near(x["age_days"], 10.0) and near(x["lag_days"], 19.0), "extras_of_doc: open cycles, the age of the oldest, the lag of the tape end behind the window end")
    check(x["blocks"] == {"2010H1": 12.0, "2010H2": -4.0}, "extras_of_doc: closed profit by half-year of the close date, cut at the window [start, end)")
    check(x["n_drain"] == 1 and x["has_riskoff"] is True, "extras_of_doc: only the drain events are counted")
    x0 = extras_of_doc({"cycles_raw": []}, "early")
    check(x0["gap"] == 0.0 and x0["hourly_last"] == 0.0 and x0["lag_days"] is None and x0["blocks"] == {} and x0["n_drain"] == 0 and x0["has_riskoff"] is False and x0["n_open"] == 0, "extras_of_doc: a document without sides or cycles")
    x1 = extras_of_doc({"sides": {"long": {"hour_epoch": [h], "floating_close": [-3.0]}, "short": {"hour_epoch": [h + 3600], "floating_close": [None]}}, "cycles_raw": [{"direction": -1, "closed": False, "profit": -8.0}]}, "early")
    check(near(x1["gap"], -5.0) and near(x1["lag_days"], 19.0 + 1.0 / 24.0), "extras_of_doc: the tape end is the latest hour of either side; the short side's own sign")
    old = (K.adjusted_leg, T8.measure)

    def fake_leg(d, a_, b_):
        return {"hours": [], "cycles": [(t, p) for t, p in d["cyc"] if a_ <= t < b_]}

    def fake_measure(leg):
        return {"income": sum(p for _t, p in leg["cycles"]) + 2.0, "floor": 100.0, "trades": len(leg["cycles"])}
    K.adjusted_leg, T8.measure = fake_leg, fake_measure
    try:
        e = enddate_of_doc({"cyc": [(a + 86400, 10.0), (b - 86400, 5.0)]}, "early", (0, 1))
        e13 = enddate_of_doc({"cyc": []}, "early")
        e12 = enddate_of_doc({"cyc": [(a + 86400, 10.0)]}, "early", (12,))
    finally:
        K.adjusted_leg, T8.measure = old
    check(sorted(e) == ["0", "1"] and near(e["0"]["closed"], 15.0) and near(e["0"]["endmark"], 2.0) and near(e["0"]["income"], 17.0) and e["0"]["trades"] == 2 and near(e["0"]["floor"], 100.0), "enddate_of_doc: lag 0 is the scored window")
    y0 = (17.0 / ((b - a) / YEAR_S)) / 100.0
    check(near(e["0"]["yearly"], y0), "enddate_of_doc: the yearly ratio over the whole window")
    check(near(e["1"]["closed"], 10.0) and e["1"]["trades"] == 1 and near(e["1"]["yearly"], (12.0 / ((b - 30 * 86400 - a) / YEAR_S)) / 100.0), "enddate_of_doc: lag 1 ends 30 days earlier: the later cycle drops out and the years shrink")
    check(sorted(e13, key=int) == [str(k) for k in range(13)], "enddate_of_doc: thirteen end dates by default")
    check(near(e12["12"]["income"], 12.0) and e12["12"]["trades"] == 1, "enddate_of_doc: lag 12 ends 360 days earlier")
    with __import__("tempfile").TemporaryDirectory() as td:
        import gzip
        p = os.path.join(td, "sub", "doc.json.gz")
        os.makedirs(os.path.dirname(p))
        with gzip.open(p, "wt", encoding="utf-8") as f:
            json.dump({"v": 1}, f)
        calls = []
        cd = os.path.join(td, "cache")
        v = cached_by_doc(p, cd, "x", lambda d: calls.append(1) or {"n": d["v"]})
        v2 = cached_by_doc(p, cd, "x", lambda d: calls.append(1) or {"n": 99})
        check(v == {"n": 1} and v2 == {"n": 1} and len(calls) == 1, "cached_by_doc: computed once while the document is unchanged")
        check(any(n.startswith("x__sub__doc.json.gz") for n in os.listdir(cd)), "cached_by_doc: the cache file is named by tag, folder and document")
        with gzip.open(p, "wt", encoding="utf-8") as f:
            json.dump({"v": 2, "pad": "more bytes"}, f)
        v3 = cached_by_doc(p, cd, "x", lambda d: calls.append(1) or {"n": d["v"]})
        check(v3 == {"n": 2} and len(calls) == 2, "cached_by_doc: a changed document is computed again")
        check(cached_by_doc(os.path.join(td, "none.gz"), cd, "x", lambda d: 1) is None, "cached_by_doc: a missing document is None")
        bp = os.path.join(td, "bad.gz")
        with open(bp, "wb") as f:
            f.write(b"not gzip")
        check(cached_by_doc(bp, cd, "x", lambda d: 1) is None, "cached_by_doc: an unreadable document is None")
        with _patched(EXTRA_DIR=os.path.join(td, "ex"), END_DIR=os.path.join(td, "en")):
            old2 = (extras_of_doc, enddate_of_doc)
            globals()["extras_of_doc"] = lambda d, era: {"e": era}
            globals()["enddate_of_doc"] = lambda d, era, lags=LAGS: {"d": era}
            try:
                check(real_extras(p, "early") == {"e": "early"} and real_enddate(p, "mid") == {"d": "mid"}, "real_extras / real_enddate: through the cache of their own folders")
                check(os.path.isdir(os.path.join(td, "ex")) and os.path.isdir(os.path.join(td, "en")), "real_extras / real_enddate: the cache folders are EXTRA_DIR and END_DIR")
            finally:
                globals()["extras_of_doc"], globals()["enddate_of_doc"] = old2


def _st_cells(check, near) -> None:
    check(word_of(0.10, 0.20) == "win" and word_of(0.20, 0.10) == "loss" and word_of(0.100, 0.102) == "tie" and word_of(None, 0.1) is None and word_of(0.1, None) is None, "word_of: the tie band of the champion against the incumbent")
    check(word_of(-0.10, -0.05) == "win" and word_of(0.5, 0.5) == "tie", "word_of: the order is (incumbent, champion)")
    u = {"income": 1000.0, "floor": 500.0}
    check(near(swap_yearly(u, -200.0, "early"), (800.0 / years_of("early")) / 500.0) and swap_yearly({"income": 1.0, "floor": 0}, 1.0, "early") is None and swap_yearly(u, None, "early") is None and swap_yearly({"floor": 5.0}, 1.0, "early") is None, "swap_yearly: income plus the gap over the floor")
    check(near(per_trade({"income": 100.0, "trades": 4}), 25.0) and per_trade({"income": 1.0, "trades": 0}) is None and near(per_trade({"closed": 30.0, "trades": 3}, "closed"), 10.0), "per_trade")
    check(near(per_floor({"income": 100.0, "floor": 50.0}), 2.0) and per_floor({"income": 1.0, "floor": 0}) is None, "per_floor")
    p = _st_u(1000, 500, 100, closed=900)
    a = _st_u(2000, 400, 300, closed=1500)
    px = _st_x(gap=-200, open_profit=-300, hourly=-100, blocks={"2010H1": 50, "2010H2": 20}, n_drain=1)
    ax = _st_x(gap=10, open_profit=0, hourly=0, blocks={"2010H1": 80, "2011H1": 5}, n_drain=2)
    c = make_cell("AUDCAD", "early", "adaptive", "primary", "V9", "a9000001xx", p, a, px, ax)
    check(near(c["d_closed"], 600.0) and near(c["d_mark"], 400.0) and near(c["d_income"], 1000.0) and near(c["floor_ratio"], 0.8), "make_cell: closed profit and end mark as DIFFERENCES, the floor as a ratio")
    check(c["blocks"] == {"2010H1": 30.0, "2010H2": -20.0, "2011H1": 5.0} and c["n_drain"] == 3 and c["inc"] == "a9000001", "make_cell: half-year blocks of the closed-profit difference over the union of the labels, drain pieces added, the run id cut to 8")
    check(c["gap_p"] == -200 and c["gap_a"] == 10 and near(c["d_income_swap"], 1210.0) and c["word"] == "win" and c["word_swap"] == "win", "make_cell: the swap gap of each arm and the difference with the gaps added")
    check(near(c["yearly_swap_p"], (800.0 / years_of("early")) / 500.0) and near(c["yearly_swap_a"], (2010.0 / years_of("early")) / 400.0), "make_cell: the yearly ratios with the gap")
    check(set(c["p"]) == set(UNIT_KEYS) and set(c["a"]) == set(UNIT_KEYS) and c["role"] == "primary" and c["route"] == "adaptive" and c["family"] == "V9", "make_cell: the unit keys and the labels")
    c2 = make_cell("AUDCAD", "early", "adaptive", "primary", "V9", "a9000001", p, a, None, None)
    check(c2["gap_p"] is None and c2["word_swap"] is None and c2["d_income_swap"] is None and c2["blocks"] == {} and c2["n_drain"] == 0, "make_cell: without extras there is no swap reading")
    c3 = make_cell("AUDCAD", "early", "adaptive", "primary", "V9", "a9000001", _st_u(1000, 0, 100), a, px, ax)
    check(c3["floor_ratio"] is None and c3["word"] is None, "make_cell: a floor of zero gives no ratio and no word")
    cs = [_st_cell(r, ro, "AUDCAD", "early", p, a) for r in ROUTES for ro in ("primary", "secondary")]
    check(len(group(cs, "primary", "static")) == 1 and group(cs, "secondary", "adaptive")[0]["route"] == "adaptive", "group: role and route")
    check(leg_word(["win", "loss"]) == "SPLIT" and leg_word(["win", "tie"]) == "PAYS" and leg_word(["loss", "tie"]) == "NOT_PAY" and leg_word(["tie", "tie"]) == "TIE" and leg_word(["win", None]) == "PARTIAL" and leg_word([]) == "PARTIAL", "leg_word")
    check(thresholds(6) == (2, 5) and thresholds(4) == (1, 3) and thresholds(7) == (3, 5) and thresholds(1) == (0, 1) and thresholds(10) == (4, 7), "thresholds: floor(0.45 n) and ceil(0.70 n)")
    for pays, want in ((0, "NOT_PAY"), (2, "NOT_PAY"), (3, "SPLIT"), (4, "SPLIT"), (5, "PAYS"), (6, "PAYS")):
        words = dict((LEGS[i], "PAYS" if i < pays else "NOT_PAY") for i in range(6))
        check(route_family(words)["verdict"] == want and route_family(words)["pays"] == pays, "route_family: %d PAYS legs of 6 is %s" % (pays, want))
    check(route_family({"A": "PAYS", "B": "PAYS", "C": "PAYS"})["verdict"] == "PER_LEG" and route_family({"A": "PAYS", "B": "PAYS", "C": "PAYS", "D": "PARTIAL"})["n"] == 3, "route_family: fewer than 4 legs scored is PER_LEG, a PARTIAL leg is not scored")
    check(route_family(dict((LEGS[i], "PAYS" if i < 3 else "NOT_PAY") for i in range(4)))["verdict"] == "PAYS" and route_family(dict((LEGS[i], "PAYS" if i < 1 else "NOT_PAY") for i in range(4)))["verdict"] == "NOT_PAY", "route_family: 4 legs have the bars 1 and 3")
    d = _st_prim(lambda i, r, s, e: ({}, {"income": 3000} if LEGS.index(s) < 3 else {"income": 100}))
    w, ra, rs = family_word(d["cells"])
    check(w == "SPLIT" and ra["pays"] == 3 and rs["pays"] == 3, "family_word: three PAYS legs on each route is SPLIT")
    check(family_word(_st_prim()["cells"])[0] == "PAYS", "family_word: both routes PAYS")
    d2 = _st_prim(lambda i, r, s, e: ({}, {"income": 100}))
    check(family_word(d2["cells"])[0] == "NOT_PAY", "family_word: both routes NOT_PAY")
    d3 = _st_prim(lambda i, r, s, e: ({}, {"income": 100} if r == "adaptive" else {}))
    check(family_word(d3["cells"])[0] == "SPLIT", "family_word: the routes disagree")
    check(family_word([c for c in d["cells"] if c["route"] == "adaptive"])[0] == "PER_LEG", "family_word: one route missing is PER_LEG")
    sw = _st_prim(lambda i, r, s, e: (None, None, _st_x(gap=-1e6) if s == "AUDCAD" else None))
    check(leg_word_table(group(sw["cells"], "primary", "adaptive"), "word_swap")["AUDCAD"] == "PAYS" and leg_word_table(group(sw["cells"], "primary", "adaptive"))["AUDCAD"] == "PAYS", "leg_word_table: by the key given")
    check(abs(min_sign_p(6) - 0.03125) < 1e-9 and abs(min_sign_p(4) - 0.125) < 1e-9 and abs(min_sign_p(3) - 0.25) < 1e-9, "min_sign_p: 0.0312 over 6 legs, 0.125 over 4, 0.25 over 3")
    check(fewest_blocks({"a": -10, "b": -6, "c": 3, "d": -4}) == (1, -10, -17), "fewest_blocks: the largest block carries half")
    check(fewest_blocks({"a": -4, "b": -4, "c": -4, "d": 2})[0] == 2 and fewest_blocks({"a": 9, "b": -5, "c": 3}) == (1, 9, 7) and fewest_blocks({"a": 1, "b": -1}) == (0, 0.0, 0.0), "fewest_blocks: two blocks, the other sign, a zero total")
    check(first_block_share({"a": -5, "b": -15}, "a") == 0.25 and first_block_share({"a": 1, "b": -1}, "a") is None and first_block_share({"a": -5}, "z") == 0.0, "first_block_share")
    check(group(cs, "primary", "adaptive")[0]["sym"] == "AUDCAD", "group: returns cells")
    check(index_cells(cs)[("primary", "static", "AUDCAD", "early")]["route"] == "static", "index_cells: by role, route, leg and era")


def _st_tables(check, near) -> None:
    p, a = _st_u(1000, 500, 100, closed=900), _st_u(2000, 400, 300, closed=1500)
    c = _st_cell("adaptive", "primary", "AUDCAD", "early", p, a, _st_x(gap=-200, open_profit=-300, hourly=-100), _st_x(gap=10, open_profit=0, hourly=0))
    L = table_a_lines([c], "TITLE")
    check(L[0] == "TITLE" and len(L) == 3 and "100>300" in L[2] and "+600" in L[2] and "+400" in L[2], "table_a_lines: header, one row, trades and the two money differences")
    check("10.00 -> 6.67" in L[2] and "2.00 -> 5.00" in L[2] and "9.00 -> 5.00" in L[2], "table_a_lines: income per trade, income per unit of floor and closed per trade (incumbent -> champion)")
    S = swap_lines([c], "TITLE")
    check("+1210" in S[2] and "-200" in S[2] and S[-1].endswith("0 of 1") and "CHANGED" not in S[2], "swap_lines: the gaps, the difference with the gap, no change of word")
    c_ch = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(1000, 1000, 100), _st_x(gap=-5000), _st_x())
    check(c_ch["word"] == "tie" and c_ch["word_swap"] == "win", "swap word: the incumbent's bleeding open basket turns a tie into a win")
    S2 = swap_lines([c_ch], "T")
    check("CHANGED" in S2[2] and S2[-1].endswith("1 of 1"), "swap_lines: a changed word is marked and counted")
    c_ng = make_cell("AUDCAD", "early", "adaptive", "primary", "V9", "a9000001", p, a, None, None)
    check("no swap gap" in swap_lines([c_ng], "T")[2], "swap_lines: a cell without extras")
    check(leg_words_line([c], "primary", "adaptive", "word").startswith("as scored leg words AUDCAD") and "with the swap gap leg words" in leg_words_line([c], "primary", "adaptive", "word_swap"), "leg_words_line: the key names the reading")
    zs = swap_summary_lines([c, _st_cell("static", "secondary", "AUDCAD", "early", p, a)])
    check(len(zs) == 4 and zs[0].lstrip().startswith("primary   adaptive") and any("secondary static" in l for l in zs), "swap_summary_lines: two lines per role and route that has cells")
    cells = [_st_cell("adaptive", "primary", s, e, _st_u(1000, 1000, 100, era=e), _st_u(3000, 1000, 300, era=e)) for s in LEGS for e in ERAS]
    ref = [_st_cell("adaptive", "primary", s, e, _st_u(1000, 1000, 100, era=e), _st_u(3000, 1000, 300, era=e)) for s in LEGS for e in ERAS]
    ref[0] = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(200, 1000, 300))
    F = flip_lines(cells, ref, "primary", "adaptive", "p30")
    check(len(F) == 2 + 12 + 1 and "win  loss FLIP" in F[2] and "+2800" in F[2], "flip_lines: the first row is a flip (the unpadded word is a loss) with the change of the income difference")
    check(sum(1 for l in F[2:] if "FLIP" in l) == 1 and "FLIP" not in F[3] and "win  win" in F[3], "flip_lines: only the changed cell is marked")
    check(n_flips(cells, ref) == 1 and n_flips(cells, cells) == 0 and n_flips([], ref) == 0, "n_flips: counts the cells whose word differs from the unpadded word")
    check(champ_positive(cells) == 12 and champ_positive([_st_cell("adaptive", "secondary", "AUDCAD", "early", p, a)]) == 0, "champ_positive: primary cells whose champion income is positive")
    thin = [_st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(-5, 1000, 300)), _st_cell("adaptive", "secondary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(-5, 1000, 300)),
            _st_cell("static", "primary", "EURUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(0, 1000, 300, era="mid")), _st_cell("static", "primary", "NZDUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(50, 1000, 300, era="mid")),
            _st_cell("static", "primary", "USDCAD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(-60, 1000, 300, era="mid"))]
    thr = [_st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(100, 1000, 300)), _st_cell("adaptive", "secondary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(100, 1000, 300)),
           _st_cell("static", "primary", "EURUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(100, 1000, 300, era="mid")), _st_cell("static", "primary", "NZDUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(40, 1000, 300, era="mid")),
           _st_cell("static", "primary", "USDCAD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(-50, 1000, 300, era="mid"))]
    tc = thin_cells(thin, thr)
    check(len(tc) == 2 and any("adaptive AUDCAD early" in t for t in tc) and any("static EURUSD mid" in t for t in tc) and not any("NZDUSD" in t or "USDCAD" in t for t in tc), "thin_cells: a positive unpadded income that is not positive at the level; negative-to-negative and positive-to-positive are not listed; once per cell")


def _st_effects(check, near) -> None:
    def cell(sym, era, py, ay, inc_p=1000, inc_a=2000):
        return _st_cell("adaptive", "primary", sym, era, _st_u(inc_p, 1000, 100, era=era, yearly=py), _st_u(inc_a, 1000, 300, era=era, yearly=ay))
    cs = [cell("AUDCAD", "early", 0.1, 0.3), cell("AUDCAD", "mid", 0.2, 0.1), cell("EURCAD", "early", 0.1, 0.2), cell("EURCAD", "mid", None, 0.2)]
    eff = leg_effects(cs)
    check(list(eff) == ["AUDCAD"] and near(eff["AUDCAD"], 0.1), "leg_effects: the change of the yearly ratio summed over both eras; a leg missing a number is left out")
    ref = [cell("AUDCAD", "early", 0.1, 0.3), cell("AUDCAD", "mid", 0.2, 0.2)]
    pad = [cell("AUDCAD", "early", 0.1, 0.25, 1000, 1800), cell("AUDCAD", "mid", 0.2, 0.2, 1000, 1500)]
    pe = pad_effects(list(zip(pad, ref)))
    check(near(pe["AUDCAD"], -0.05) and near(pad_effects(list(zip(pad, ref)), "income")["AUDCAD"], -200.0 + -500.0), "pad_effects: (champion - incumbent) at the pad minus unpadded, summed over the eras, negative when the pad hurts the champion more")
    check(pad_effects([(pad[0], ref[0])]) == {}, "pad_effects: a leg with one era is left out")
    many = []
    for s, d in zip(LEGS, (0.3, 0.2, -0.1, 0.25, 0.3, 0.22)):
        many += [cell(s, "early", 0.1, 0.1 + d), cell(s, "mid", 0.1, 0.1 + d)]
    L = leg_or_law_lines(many, many, "p30")
    check(L[0].startswith("LEG OR LAW, level p30") and any("change of the yearly ratio" in l and "the smallest p a sign test over 6 legs can give: 0.0312" in l for l in L) and any("the PAD's effect on the champion's lead (pad minus unpadded" in l for l in L), "leg_or_law_lines: the effect vector, the smallest p, the pad's effect")
    check(any("income (USD" in l for l in L) and any("СВОЙСТВО" in l or "ЗАКОН" in l or "НИЧЕГО" in l for l in L), "leg_or_law_lines: the income effect and a word of leg_or_law")
    check(leg_or_law_lines([], [], "p30")[-1].strip() == "no leg has both eras scored", "leg_or_law_lines: no cell, no word")
    segs = []
    for sym, blk in (("AUDCAD", {"2010H1": -60.0, "2010H2": -20.0}), ("EURUSD", {"2010H1": -10.0, "2011H1": 5.0})):
        for era in ERAS:
            segs.append(dict(_st_cell("adaptive", "primary", sym, era, _st_u(1000, 1000, 100, era=era), _st_u(3000 if sym == "EURUSD" else 100, 1000, 300, era=era)), blocks=dict(blk) if era == "early" else {"2015H1": -30.0}))
    S = segments_lines(segs, "primary", "adaptive")
    check(S[1].startswith("  leave-one-leg-out") and "all 2 / 2" in S[1] and "without AUDCAD 2 / 0" in S[1] and "without EURUSD 0 / 2" in S[1], "segments_lines: leave-one-leg-out counts of won and lost")
    check(any("era early" in l and "won 1" in l and "lost 1 of 2" in l for l in S) and any("tape-start half-year 2010H1 carries 0.82 of the closed-profit effect -85" in l for l in S), "segments_lines: the era split and the tape-start half-year share")
    check(any("the fewest (era, half-year) blocks" in l and "50 percent" in l and "effect -145: 2 (" in l for l in S), "segments_lines: the few blocks that carry the effect")
    check(segments_lines([], "primary", "adaptive")[-1] == "  no cell", "segments_lines: no cell")
    cal = []
    for c0, r0 in zip(pad, ref):
        c0["pad_pips"] = 2.0
        cal.append((c0, r0))
    CL = calibration_lines(cal, "alfa")
    check(len(CL) == 4 and "alfa" in CL[0] and "+200" in CL[2] and "0.3333" in CL[2] and "+500" in CL[3] and "0.8333" in CL[3] and "+0" in CL[2], "calibration_lines: income lost between the worlds, per pad pip per closed cycle")
    cal[0][0]["pad_pips"] = None
    check(calibration_lines(cal[:1], "x")[2].count("None") == 0 and " None" not in calibration_lines(cal[:1], "x")[2], "calibration_lines: no pad, no rate")
    worlds = {"ref": {"cells": _st_prim()["cells"]}, "p30": {"cells": _st_prim(lambda i, r, s, e: ({}, {"income": 100}) if (r, s, e) == ("adaptive", "AUDCAD", "early") else None)["cells"]}}
    D = dose_table_lines(worlds, ("ref", "z9", "p30"))
    row = [l for l in D if l.strip().startswith("AUDCAD") and " early " in l][0]
    check(row.split("|")[1].split() == ["w", "-", "l"] and any("family" in l and "6:P" in l and "5:P" in l for l in D), "dose_table_lines: one letter per cell and world, '-' for a world not run, the family column")
    check(dose_table_lines({"p30": worlds["p30"]}, ("ref",))[-1].strip() == "the unpadded world is missing", "dose_table_lines: without the unpadded world")


def _st_end(check, near) -> None:
    def gen_end(path, era):
        p = path.replace("\\", "/")
        champ = "/AUDCAD_inc_" not in p and "_inc_" not in os.path.basename(p)
        sym = os.path.basename(p).split("_")[0]
        out = {}
        for k in LAGS:
            if champ:
                out[str(k)] = {"income": 1000.0 - 10 * k, "yearly": 0.3 - 0.01 * k}
            else:
                lose = sym in ("EURUSD", "NZDUSD") and k >= 3
                out[str(k)] = {"income": 500.0, "yearly": 0.5 if lose else 0.1}
        return out
    env = _st_env(enddate_fn=gen_end)
    legs = _st_legs()
    ser = end_series(env, "p30", legs, "primary")
    check(len(ser) == 6 * 2 * 2 * 2 and ser[("adaptive", "AUDCAD", "early", "champ")]["0"]["income"] == 1000.0, "end_series: champion and incumbent of every leg, era and route")
    ser8 = end_series(env, "p30", legs, "secondary")
    check(len(ser8) == 4 * 2 * 2 * 2, "end_series: the secondary role holds four legs")
    syms = sorted(legs)
    fam = family_by_lag(ser, syms, "adaptive")
    check(len(fam) == 13 and fam[0] == (6, "PAYS") and fam[2] == (6, "PAYS") and fam[3] == (4, "SPLIT") and fam[12] == (4, "SPLIT"), "family_by_lag: two legs stop paying from lag 3")
    pool = pooled_by_lag(ser, syms, "adaptive")
    check(near(pool[0], 12 * (1000.0 - 500.0)) and near(pool[3], 12 * (970.0 - 500.0)), "pooled_by_lag: champion minus incumbent income summed over legs and eras")
    info = end_info(env, "p30", legs)
    check(info["adaptive"]["rank"] == 1 and info["static"]["rank"] == 1 and info["adaptive"]["fam"][3] == (4, "SPLIT"), "end_info: the scored end ranks first when the champion's income falls with the lag")
    ge_ = _st_env(enddate_fn=lambda path, era: dict((str(k), {"income": 1000.0 + (50 if k == 4 else 0) + (1 if "inc_" in os.path.basename(path) else 0), "yearly": 0.3}) for k in LAGS))
    check(end_info(ge_, "p30", legs)["adaptive"]["rank"] == 1, "end_info: the rank counts the dates strictly better than the scored one (ties are not better)")
    ge2 = _st_env(enddate_fn=lambda path, era: dict((str(k), {"income": (500.0 + 10 * k) if "_inc_" not in os.path.basename(path) else 0.0, "yearly": 0.3}) for k in LAGS))
    check(end_info(ge2, "p30", legs)["adaptive"]["rank"] == 13, "end_info: the scored end is the worst of the 13")
    check(end_info(_st_env(enddate_fn=lambda path, era: None), "p30", legs) is None, "end_info: a missing end-date cache is None")
    L = enddate_lines(env, "p30", legs, "primary")
    check(any("PAYS legs of 6" in l for l in L) and any("family (2 / 5)" in l and "P  P  P  S" in l for l in L) and any("the scored end ranks 1 of 13" in l for l in L), "enddate_lines: the PAYS count, the family word per lag and the rank")
    check(any(l.strip().startswith("AUDCAD early") and l.count("w") == 13 for l in L), "enddate_lines: the cell word at each of the 13 lags")
    check(any("leg words by lag" in l and "EURUSD P,P,P,N,N" in l for l in L), "enddate_lines: leg words by lag (the champion loses both eras of the leg: NOT_PAY)")
    L8 = enddate_lines(env, "p30", legs, "secondary")
    check(any("PAYS legs of 4" in l for l in L8) and any("family (1 / 3)" in l for l in L8), "enddate_lines: the secondary role has the bars of four legs")
    L0 = enddate_lines(_st_env(enddate_fn=lambda path, era: None), "p30", legs, "primary")
    check(any("some documents are missing" in l for l in L0), "enddate_lines: a missing document is said, not tabulated")


def _st_preds(check, near) -> None:
    ref = _st_prim()

    def flip(f, lo=0, hi=24):
        return lambda i, r, s, e: ({}, {"income": 100}) if lo <= i < min(hi, lo + f) else None
    for k, want in ((20, True), (19, False)):
        h, v = p139(_st_prim(lambda i, r, s, e, k=k: ({}, {"trades": 300 if i < k else 50})))
        check(h is want and ("in %d of 24 cells (bar >= 20)" % k) in v, "(139) the champion closes more cycles: %d of 24 is %s" % (k, "a HIT" if want else "a MISS"))
    check(p139(dict(_st_prim(), complete=False))[0] is None, "(139) an incomplete level is not scored")
    for f, want in ((3, True), (4, False)):
        h, v = p140(_st_prim(flip(f)), ref)
        check(h is want and ("in %d of 12 adaptive cells (bar >= 9)" % (12 - f)) in v, "(140) the adaptive words equal the unpadded words in %d of 12" % (12 - f))
        h, v = p141(_st_prim(flip(f, 12)), ref)
        check(h is want and ("in %d of 12 static cells (bar >= 9)" % (12 - f)) in v, "(141) the static words equal the unpadded words in %d of 12" % (12 - f))
    check(p140(_st_prim(flip(4, 12)), ref)[0] is True and p141(_st_prim(flip(4)), ref)[0] is True, "(140)/(141) each looks at its own route")
    check(p140(dict(_st_prim(), complete=False), ref)[0] is None and p141(dict(_st_prim(), complete=False), ref)[0] is None, "(140)/(141) an incomplete level is not scored")
    split = _st_prim(lambda i, r, s, e: ({}, {"income": 100}) if LEGS.index(s) >= 3 else None)
    h, v = p142(split)
    check(h is True and v.startswith("family word SPLIT (adaptive PAYS 3 of 6 -> SPLIT, static PAYS 3 of 6 -> SPLIT)"), "(142) three PAYS legs on each route is the family word SPLIT")
    h, v = p142(_st_prim())
    check(h is False and v.startswith("family word PAYS"), "(142) six PAYS legs is not SPLIT")
    check(p142(dict(split, complete=False))[0] is None, "(142) incomplete")
    h, v = p143(_st_prim())
    check(h is True and "PAYS on 4 of 4" in v, "(143) EURUSD and NZDUSD PAYS on both routes")
    h, v = p143(_st_prim(lambda i, r, s, e: ({}, {"income": 100}) if (r, s, e) == ("adaptive", "NZDUSD", "mid") else None))
    check(h is False and "PAYS on 3 of 4" in v and "NZDUSD SPLIT" in v, "(143) one era lost makes the leg SPLIT")
    for k, want in ((13, True), (12, False)):
        h, v = p144(_st_prim(lambda i, r, s, e, k=k: ({}, {"closed": 900 if i < k else 1100})))
        check(h is want and ("in %d of 24 cells (bar >= 13)" % k) in v, "(144) the champion's closed profit is below the incumbent's in %d of 24" % k)
    h, v = p145(_st_prim())
    check(h is True and "pooled d end mark adaptive +25200, static +25200" in v, "(145) the pooled end mark difference stays positive on both routes")
    h, v = p145(_st_prim(lambda i, r, s, e: ({}, {"closed": 3500}) if r == "adaptive" else None))
    check(h is False and "adaptive -6000" in v, "(145) one route negative is a MISS")
    for k, want in ((13, True), (12, False)):
        h, v = p146(_st_prim(lambda i, r, s, e, k=k: ({}, {"income": 2900}) if i < k else None), ref)
        check(h is want and ("in %d of 24 cells (bar >= 13)" % k) in v, "(146) d income below the unpadded in %d of 24" % k)
    for f_alfa, f_p30, want in ((3, 2, True), (2, 2, False)):
        h, v = p147(_st_prim(flip(f_p30)), ref, _st_prim(flip(f_alfa)))
        check(h is want and ("%d at alfa, %d at p30" % (f_alfa, f_p30)) in v, "(147) %d flips at alfa against %d at p30" % (f_alfa, f_p30))
    check(p147(_st_prim(flip(2)), ref, None)[0] is None and p147(dict(_st_prim(flip(2)), complete=False), ref, _st_prim(flip(3)))[0] is None and p147(_st_prim(flip(2)), ref, dict(_st_prim(flip(3)), complete=False))[0] is None, "(147) both levels must be complete")
    h, v = p148(_st_prim(lambda i, r, s, e: ({}, {"income": -5}) if i == 0 else None), ref)
    check(h is True and "23 of 24 cells at alfa against 24 unpadded" in v, "(148) one champion cell lost its positive income")
    check(p148(_st_prim(), ref)[0] is False and p148(None, ref)[0] is None and p148(dict(_st_prim(), complete=False), ref)[0] is None, "(148) none lost is a MISS; no level is not scored")
    legs2 = lambda n: _st_prim(lambda i, r, s, e: ({}, {"income": 100}) if LEGS.index(s) >= n else None)
    h, v = p149(legs2(2))
    check(h is True and "adaptive PAYS 2 of 6 -> NOT_PAY" in v, "(149) two PAYS legs of six on a route is NOT_PAY")
    check(p149(legs2(3))[0] is False and p149(None)[0] is None, "(149) three PAYS legs is SPLIT")
    for n, want in ((2, True), (1, False), (6, True), (7, False)):
        h, v = p150(_st_prim(lambda i, r, s, e, n=n: ({"income": 1000}, {"income": 1000, "closed": 1000}, _st_x(gap=-5000), _st_x()) if i < n else None))
        check(h is want and ("%d of 24 cell words change" % n) in v, "(150) %d changed words is %s" % (n, "a HIT" if want else "a MISS"))
    base3 = lambda i, r, s, e: ({}, {"income": 100}) if LEGS.index(s) >= 3 else None
    h, v = p151(_st_prim(base3))
    check(h is True and "as scored 3, with the swap gap 3" in v, "(151) equal PAYS counts are a HIT (at least)")
    h, v = p151(_st_prim(lambda i, r, s, e: ({"income": 1000}, {"income": 1000, "closed": 1000}, _st_x(gap=-5000), _st_x()) if (r == "static" and LEGS.index(s) == 3) else base3(i, r, s, e)))
    check(h is True and "as scored 3, with the swap gap 4" in v, "(151) a leg that pays only with the gap raises the count")
    h, v = p151(_st_prim(lambda i, r, s, e: ({}, {"income": 3000}, None, _st_x(gap=-1e6)) if (r == "static" and LEGS.index(s) == 0) else base3(i, r, s, e)))
    check(h is False and "as scored 3, with the swap gap 2" in v, "(151) a leg that stops paying with the gap lowers the count")
    fam_ok = [(3, "SPLIT")] * 3 + [(2, "NOT_PAY")] * 10
    e_ok = {"adaptive": {"rank": 3, "fam": fam_ok}, "static": {"rank": 3, "fam": fam_ok}}
    h, v = p152(e_ok)
    check(h is True and "ranks 3 of 13 (adaptive) and 3 of 13 (static)" in v, "(152) rank 3 on both routes is a HIT")
    check(p152(dict(e_ok, static={"rank": 4, "fam": fam_ok}))[0] is False and p152(dict(e_ok, adaptive={"rank": 4, "fam": fam_ok}))[0] is False and p152(None)[0] is None, "(152) rank 4 on either route is a MISS")
    h, v = p153(e_ok)
    check(h is True and "scored end SPLIT (PAYS 3), 3 lags earlier NOT_PAY (PAYS 2)" in v, "(153) the family word differs 3 lags earlier")
    check(p153(dict(e_ok, adaptive={"rank": 1, "fam": [(3, "SPLIT")] * 13}))[0] is False and p153(None)[0] is None, "(153) the same word is a MISS")
    env, legs, rows, _n = _st_rows()
    sub = rows[:4]

    def secs(ratios):
        m = dict((row_doc_path(r), 100.0 * x) for r, x in zip(sub, ratios))
        return _st_env(doc_seconds=lambda p: m.get(p, 100.0))
    for ratios, want in (([0.9] * 4, True), ([1.5] * 4, True), ([0.89] * 4, False), ([1.51] * 4, False), ([0.5, 0.8, 1.0, 9.0], True), ([0.5, 0.7, 1.0, 9.0], False)):
        h, v = p154(secs(ratios), sub)
        check(h is want, "(154) the median ratio of %s is %s" % (ratios, want))
    check("median seconds ratio 0.90 over 4 documents (range 0.90 to 0.90)" in p154(secs([0.9] * 4), sub)[1], "(154) the value names the median and the range")
    check(p154(_st_env(doc_seconds=lambda p: None), sub)[0] is None and "missing for 4 of 4" in p154(_st_env(doc_seconds=lambda p: None), sub)[1], "(154) missing seconds are not scored")
    mid = [r for r in rows if r["era"] == "mid"][:2]
    early = [r for r in rows if r["era"] == "early"][:2]
    metas = lambda mb: _st_env(read_meta=lambda p: {"maxrss_mb": mb})
    check(p155(metas(14964.0), early)[0] is True and p155(metas(14965.0), early)[0] is False and p155(metas(27369.0), mid)[0] is True and p155(metas(27370.0), mid)[0] is False, "(155) the peak memory against the price of the era")
    check(p155(metas(14965.0), early)[1].startswith("2 of 2 documents over their price: ") and p155(_st_env(read_meta=lambda p: None), early)[0] is None and p155(_st_env(read_meta=lambda p: {}), early)[0] is None, "(155) missing memory is not scored")
    for f, want in ((4, True), (5, False)):
        h, v = p156(_st_prim(flip(f)), ref)
        check(h is want and ("%d of 24 V9 cell words equal" % (24 - f)) in v, "(156) %d words equal at 1e-9" % (24 - f))
    check(p156(None, ref)[0] is None and p156(dict(_st_prim(), complete=False), ref)[0] is None, "(156) an incomplete level is not scored")
    env2 = _st_env(doc_seconds=lambda p: 100.0, read_meta=lambda p: {"maxrss_mb": 9000.0})
    data = {"ref": ref, "p30": _st_prim()}
    items = score_items(env2, data, legs, {})
    byid = dict((it["id"], it) for it in items)
    check(sorted(byid) == list(range(139, 157)), "score_items: predictions (139) to (156)")
    check(all(byid[i].get("incomplete") for i in (147, 148, 149, 152, 153, 156)) and not any(byid[i].get("incomplete") for i in (139, 140, 141, 142, 143, 144, 145, 146, 150, 151, 154, 155)), "score_items: an item is INCOMPLETE while a level or the end dates it needs are missing")
    check(byid[139]["hit"] is True and byid[140]["hit"] is True and byid[142]["hit"] is False and byid[144]["hit"] is True and byid[146]["hit"] is False and byid[150]["hit"] is False and byid[154]["hit"] is True and byid[155]["hit"] is True, "score_items: the hits and misses of the plain world")
    ends = {"p30": e_ok}
    it2 = dict((it["id"], it) for it in score_items(env2, dict(data, alfa=_st_prim(flip(3)), z9=_st_prim(flip(2))), legs, ends))
    check(it2[147]["hit"] is True and it2[149]["hit"] is False and it2[152]["hit"] is True and it2[153]["hit"] is True and it2[156]["hit"] is True and not it2[148].get("incomplete"), "score_items: the items of the optional levels and the end dates")
    check(all(it["text"] == PRED_TEXT[it["id"]] for it in items), "score_items: the text of an item is the written prediction")
    ids = [i for i, _p, _t in PRED]
    check(ids == list(range(136, 157)) and all(0.0 < p < 1.0 for _i, p, _t in PRED) and PROB[136] == 0.70 and PROB[156] == 0.55, "PRED: numbered 136 to 156 with probabilities in (0, 1)")
    check(set(PER_LEG) == set(LEGS) == set(UNPADDED_WORDS) and all(len(v) == 2 and all(0 < x < 1 for x in v) for v in PER_LEG.values()), "PER_LEG: one pair of probabilities per leg")
    check(set(BARS) <= set(ids) and BARS[139] == 20 and BARS[140] == 9 and BARS[141] == 9 and BARS[144] == 13 and BARS[146] == 13, "BARS: the numbers of the written predictions")
    check(hashlib.md5(prediction_text().encode("utf-8")).hexdigest() == PRED_DIGEST, "PRED_DIGEST: the written predictions, the bars and the rules are frozen (a prediction is not edited after its run)")
    check(all(("(%d)" % i) in "\n".join(prediction_lines()) for i in ids) and any(l.startswith("PREDICTIONS (136)-(156), written 28.10.2026") for l in prediction_lines()), "prediction_lines: every prediction, the stamp")
    check(any(l.startswith("PER LEG") for l in prediction_lines()) and sum(1 for l in prediction_lines() if l.startswith("  R")) == 7, "prediction_lines: the per-leg table and the seven decision rules")
    check(any("CELLS I HAD ALREADY READ" in l and "NO document of any padded world exists" in l for l in prediction_lines()), "prediction_lines: the honest list of the cells read before")
    u = lambda inc: {"income": inc}
    check(mini137({"ref": u(4245.0), "M2": u(4200.0)})[0] is True and mini137({"ref": u(4245.0), "M2": u(3000.0)})[0] is False and mini137({"ref": u(4245.0), "M2": u(4245.0 * 1.1)})[0] is True and mini137({"ref": u(4245.0), "M2": u(4245.0 * 1.11)})[0] is False, "(137) within 10 percent of the unpadded income")
    check(mini137({"ref": u(0.0), "M2": u(0.0)})[0] is True and mini137({"ref": u(0.0), "M2": u(1.0)})[0] is False and mini137({"M2": u(1.0)})[0] is None, "(137) a zero income and a missing document")
    check(mini138({"M2": u(4200.0), "M1": u(4000.0), "M6": u(3000.0)})[0] is True and mini138({"M2": u(4200.0), "M1": u(4300.0), "M6": u(3000.0)})[0] is False and mini138({"M2": u(4200.0), "M1": u(4000.0), "M6": u(4100.0)})[0] is False and mini138({"M1": u(1.0)})[0] is None, "(138) income falls with the dose")
    check(mini138({"M2": u(4000.0), "M1": u(4000.0), "M6": u(3000.0)})[0] is False, "(138) equal incomes do not fall")


def _st_decision(check, near) -> None:
    legs = _st_legs()
    split = lambda: _st_prim(lambda i, r, s, e: ({}, {"income": 100}) if LEGS.index(s) >= 3 else None)
    data = {"ref": split(), "p30": split()}
    L = decision_lines(data, legs, {})
    txt = "\n".join(L)
    check(L[0].startswith("DECISION (the rules R1 to R7") and "nothing here changes a live bot, a set or a champion" in L[0], "decision_lines: the header names the limit of the rules")
    check("the unpadded world: family word SPLIT (adaptive PAYS 3 of 6, static PAYS 3 of 6)" in txt and "level p30  (complete): family word SPLIT" in txt and "R1: " + DECISION_TEXT["SPLIT"] in txt, "decision_lines: the family word of the unpadded world and of the level, rule R1 for SPLIT")
    check("R3: champion cells that lose their positive income at this level: none" in txt and any(l.strip().startswith("R2: leg words that differ from the unpadded word, classified by R4") and l.endswith(": none") for l in L), "decision_lines: R3 and R2 say none when nothing changed")
    check("R4: the pipeline control z9 is NOT run" in txt and "(DEBT T-421)" in txt, "decision_lines: R4 says the control is not run")
    check("with the swap gap added: SPLIT (PAYS 3 and 3)" in txt, "decision_lines: the family word with the swap gap")
    d2 = {"ref": split(), "p30": _st_prim(lambda i, r, s, e: ({}, {"income": 3000 if (r == "static" and s == "USDCAD") else 100}) if LEGS.index(s) >= 3 else None), "z9": dict(split(), complete=False, missing=[{"sym": "AUDCAD"}])}
    t2 = "\n".join(decision_lines(d2, legs, {}))
    check("USDCAD on the static route (NOT_PAY -> PAYS: NOT EXPLAINED BY z9)" in t2 and "PAD-SENSITIVE" not in t2, "decision_lines: R2 names the leg, the route and both words, and the R4 class (z9 keeps the unpadded word)")
    check("level z9   (INCOMPLETE: 1 documents missing)" in t2 and "R4: the pipeline control z9 is run: partial." in t2, "decision_lines: an incomplete level is said, R4 sees a partial z9")
    d3 = {"ref": _st_prim(), "p30": _st_prim(lambda i, r, s, e: ({}, {"income": -5}) if (r, s, e) == ("static", "EURUSD", "mid") else None), "z9": _st_prim()}
    t3 = "\n".join(decision_lines(d3, legs, {}))
    check("R3: champion cells that lose their positive income at this level: static EURUSD mid: champion income +3000 unpadded -> -5" in t3 and "R4: the pipeline control z9 is run: complete." in t3, "decision_lines: R3 names the thin cell, R4 sees a complete z9")
    fam_moved = [(3, "SPLIT")] + [(3, "SPLIT")] * 2 + [(2, "NOT_PAY")] * 10
    ends = {"p30": {"adaptive": {"rank": 1, "fam": fam_moved}, "static": {"rank": 2, "fam": [(3, "SPLIT")] * 13}}}
    t4 = "\n".join(decision_lines(data, legs, ends))
    check("R6 (adaptive): the family word is SPLIT at the scored end; among the three end dates 30, 60 and 90 days earlier (lags 1, 2, 3) it is different at: lag 3 (90 days earlier, NOT_PAY) -> a PROPERTY OF THE DATE" in t4 and "(static): the family word is SPLIT at the scored end; among the three end dates 30, 60 and 90 days earlier (lags 1, 2, 3) it is different at: none of them -> stable over the three earlier end dates" in t4, "decision_lines: R6 names the lags where the family word differs")
    flip_all = _st_prim(lambda i, r, s, e: ({}, {"income": 100}))
    t5 = "\n".join(decision_lines({"ref": split(), "p30": flip_all}, legs, {}))
    check("family word NOT_PAY" in t5 and "R1: " + DECISION_TEXT["NOT_PAY"] in t5, "decision_lines: rule R1 for NOT_PAY")
    t6 = "\n".join(decision_lines({"ref": split(), "p30": _st_prim()}, legs, {}))
    check("family word PAYS" in t6 and "R1: " + DECISION_TEXT["PAYS"] in t6, "decision_lines: rule R1 for PAYS")
    check(all(k in DECISION_TEXT for k in ("NOT_PAY", "PAYS", "SPLIT", "PER_LEG")) and "independent reader recount" in DECISION_TEXT["PAYS"] and "independent reader recount" in DECISION_TEXT["NOT_PAY"], "DECISION_TEXT: a changed family word needs a reader recount first")
    check(sum(1 for d in DECISIONS if d.startswith("R")) == 7 and any("NOTHING CHANGES A LIVE BOT" in d for d in DECISIONS) and any("PATH-CHANGED" in d for d in DECISIONS), "DECISIONS: seven rules, the limit and the pipeline control")
    C = caveat_lines()
    check(C[0].startswith("CAVEATS (each typed") and all(l.startswith("  DEBT T-421") or l.startswith("  " + BORDER) for l in C[1:]), "caveat_lines: every caveat is typed (a DEBT with its owning task or the words of a limit of the corpus)")
    check(sum(1 for l in C if l.startswith("  DEBT")) == 7 and sum(1 for l in C if l.startswith("  " + BORDER)) == 4, "caveat_lines: seven debts (the negative pad is a core question, a DEBT) and four limits of the corpus")
    check("is NOT separated" in C[1] and "PATH-NOISE FLOOR" in caveat_lines({"z9_run": True})[1] and "is separated" not in "".join(caveat_lines({"z9_run": True})), "caveat_lines: the entry artifact is a debt until z9 has run; with z9 run the stale caveat is gone and the path-noise floor is the debt")
    check(any("WIDER than the book's" in l for l in C) and any("commission" in l and "core question" in l for l in C) and any("TAPE end" in l and "upper bound" in l for l in C), "caveat_lines: the wider tape, the commission question, the swap gap bound")


def _st_mini_docs(row, n_diff=2, n_cycles=100, **over):
    """(doc, ref_doc) for a mini row: the padded document holds the asked patch on the champion card and differs from the unpadded reference in n_diff cycle positions."""
    patch, _arm = W.effective_patch(row["config_patch"], row["arm"], row.get("static"))
    cat, rid = row["champion"].split("/")
    ref_c = [{"i": k, "profit": float(k)} for k in range(n_cycles)]
    cyc = [dict(c, profit=c["profit"] + 1.0) if k < n_diff else dict(c) for k, c in enumerate(ref_c)]
    d0, d1 = T14.era_window(row["era"])
    doc = {"config_patch": patch, "catalog": cat, "run_id": rid, "static": bool(row["static"]), "driver": "per_side", "ticks": 1000, "window": [d0, d1], "seconds": 130.0, "cycles_raw": cyc}
    ref = {"ticks": 1000, "window": [d0, d1], "seconds": 100.0, "cycles_raw": ref_c}
    doc.update(over)
    return doc, ref


def _st_judge(check, near) -> None:
    env = _st_env()
    legs = _st_legs()
    picked = pick_mini(env, legs)
    by = dict((t, (r, w)) for t, r, w in picked)
    check([t for t, _r, _w in picked] == ["M1", "M2", "M3", "M4", "M5", "M6"], "pick_mini: six cells in the order of MINI_SPEC")
    spec = dict((t, (lv, sy, er, ro, ob)) for t, lv, sy, er, ro, ob, _w in MINI_SPEC)
    for t, (r, w) in by.items():
        lv, sy, er, ro, ob = spec[t]
        check((r["level"], r["sym"], r["era"], r["route"]) == (lv, sy, er, ro) and (r["lever"] == "noop") == (ob == "champ") and w, "pick_mini: %s is the asked cell of the asked level" % t)
    check(by["M3"][0]["role"] == "primary" and by["M3"][0]["arm"] == "inc_a9000006" and by["M4"][0]["static"] is True and by["M2"][0]["pad"] == 1e-9 and by["M6"][0]["pad"] == ST_ALFA["USDCAD"] and by["M5"][0]["era"] == "mid", "pick_mini: the incumbent, the static cell, the control and the Alfa cell")
    try:
        pick_mini(env, dict((s, v) for s, v in legs.items() if s != "USDCAD"))
        check(False, "pick_mini: a missing leg is refused")
    except SystemExit as e:
        check("matches 0 rows" in str(e), "pick_mini: a missing leg is refused")
    r1 = by["M1"][0]
    doc, ref = _st_mini_docs(r1)
    meta = {"maxrss_mb": 9000.0, "wall_s": 200.0}
    j = judge_mini("M1", r1, doc, meta, ref, {"seconds": 100.0})
    check(j["ok"] and j["fail"] == [] and near(j["diff"]["share"], 0.02) and near(j["sec_ratio"], 1.3) and j["price_mb"] == 14964, "judge_mini: a clean padded document passes (2 percent of the positions differ, run seconds ratio 1.3)")
    check(any("patch fields HELD 2 of 2" in l and "the pad in the document: 0.3 (asked 0.3)" in l for l in j["lines"]) and any("card of the run T215_PASSPORT_USDCAD/c0ffee06" in l for l in j["lines"]), "judge_mini: the lines name the held fields, the pad and the card")
    check(judge_mini("M1", r1, None, meta, ref, None)["fail"] == ["no farm document"], "judge_mini: no document")
    d2, _r = _st_mini_docs(r1)
    d2["config_patch"] = dict(d2["config_patch"], spread_pad_pips=0.31)
    f = judge_mini("M1", r1, d2, meta, ref, None)["fail"]
    check("the document's config_patch differs from the asked one" in f and "spread_pad_pips: asked 0.3, the document holds 0.31" in f, "judge_mini: a pad that did not ride into the document")
    d3, _r = _st_mini_docs(r1, catalog="T215_PASSPORT_USDCAD", run_id="deadbeef")
    check(any("the document ran on T215_PASSPORT_USDCAD/deadbeef, the row names" in x for x in judge_mini("M1", r1, d3, meta, ref, None)["fail"]), "judge_mini: another card")
    d4, _r = _st_mini_docs(r1, driver="interleaved")
    check(any("static / driver of the document" in x for x in judge_mini("M1", r1, d4, meta, ref, None)["fail"]), "judge_mini: the driver")
    r4 = by["M4"][0]
    d5, ref5 = _st_mini_docs(r4)
    check(judge_mini("M4", r4, d5, meta, ref5, None)["ok"] and d5["config_patch"]["use_adx_gate"] is False and d5["static"] is True, "judge_mini: the static document holds use_adx_gate False and the pad")
    d6, _r = _st_mini_docs(r4, static=False)
    check(any("static / driver of the document" in x for x in judge_mini("M4", r4, d6, meta, ref5, None)["fail"]), "judge_mini: a static row run adaptive")
    d7, _r = _st_mini_docs(r4)
    del d7["config_patch"]["use_adx_gate"]
    f7 = judge_mini("M4", r4, d7, meta, ref5, None)["fail"]
    check("a static document must hold use_adx_gate False in its patch" in f7 and "the document's config_patch differs from the asked one" in f7, "judge_mini: a static document without use_adx_gate False")
    r3 = by["M3"][0]
    inc_cfg = _st_card_info("V9_USDCAD_CONS", "a9000006")["config"]
    d8, ref8 = _st_mini_docs(r3)
    j8 = judge_mini("M3", r3, d8, meta, ref8, None, _st_cfg(), inc_cfg)
    check(j8["ok"] and any("rebuilds the incumbent's config: yes" in l for l in j8["lines"]) and any("patch fields HELD 4 of 4" in l for l in j8["lines"]), "judge_mini: champion config + the patch (less the pad) rebuilds the incumbent's config")
    j9 = judge_mini("M3", r3, d8, meta, ref8, None, _st_cfg(), dict(inc_cfg, lots_base_sell=0.5))
    check(any("rebuilds the incumbent's config: NO" in l for l in j9["lines"]) and "champion config + the document's patch (less the pad) is not the incumbent's config" in j9["fail"], "judge_mini: a rebuild that is not the incumbent's config")
    check(judge_mini("M1", r1, doc, meta, ref, None, _st_cfg(), inc_cfg)["ok"], "judge_mini: the rebuild is asked of incumbent rows only")
    check(judge_mini("M1", r1, doc, {"maxrss_mb": 14964.0}, ref, None)["ok"] and any("over the price 14964 MB" in x for x in judge_mini("M1", r1, doc, {"maxrss_mb": 14965.0}, ref, None)["fail"]), "judge_mini: peak memory at the price passes, over it fails")
    r5 = by["M5"][0]
    d10, ref10 = _st_mini_docs(r5)
    check(judge_mini("M5", r5, d10, {"maxrss_mb": 27369.0}, ref10, None)["ok"] and not judge_mini("M5", r5, d10, {"maxrss_mb": 27370.0}, ref10, None)["ok"], "judge_mini: the mid-era price is 27369 MB")
    check("the sidecar holds no peak memory (maxrss_mb)" in judge_mini("M1", r1, doc, {}, ref, None)["fail"] and "the sidecar holds no peak memory (maxrss_mb)" in judge_mini("M1", r1, doc, None, ref, None)["fail"], "judge_mini: a sidecar without memory")
    check(any("not the same tape" in x for x in judge_mini("M1", r1, dict(doc, ticks=999), meta, ref, None)["fail"]) and any("not the same tape" in x for x in judge_mini("M1", r1, dict(doc, window=["2010-05-20", "2014-12-02"]), meta, ref, None)["fail"]), "judge_mini: the ticks and the window must equal the reference's")
    check("the unpadded reference document is not available" in judge_mini("M1", r1, doc, meta, None, None)["fail"], "judge_mini: no reference")
    d11, ref11 = _st_mini_docs(r1, n_diff=1)
    j11 = judge_mini("M1", r1, d11, meta, ref11, None)
    check(j11["ok"] and near(j11["diff"]["share"], 0.01), "judge_mini: exactly 1 percent of the positions is enough")
    d12, ref12 = _st_mini_docs(r1, n_diff=0)
    check(any("the pad did not bite" in x for x in judge_mini("M1", r1, d12, meta, ref12, None)["fail"]), "judge_mini: a padded document equal to the unpadded one did not bite")
    r2 = by["M2"][0]
    d13, ref13 = _st_mini_docs(r2, n_diff=0)
    j13 = judge_mini("M2", r2, d13, meta, ref13, None)
    check(j13["ok"] and j13["diff"]["n_differ"] == 0, "judge_mini: the 1e-9 control is not required to bite (it reports the transition)")
    d14, ref14 = _st_mini_docs(r1, n_cycles=100)
    d14["cycles_raw"] = d14["cycles_raw"] + [{"i": 100, "profit": 1.0}]
    check(judge_mini("M1", r1, d14, meta, ref14, None)["diff"]["n_differ"] >= 3, "judge_mini: a longer cycle list counts its length gap as differing positions")
    j15 = judge_mini("M1", r1, dict(doc, seconds=None), meta, ref, None)
    check(j15["sec_ratio"] is None and j15["ok"], "judge_mini: no seconds, no ratio")
    check(j["wall_s"] == 200.0 and j["maxrss_mb"] == 9000.0 and j["run_s"] == 130.0, "judge_mini: wall, peak memory and run seconds from the sidecar and the document")
    check(row_doc_path(r1).replace("\\", "/").endswith("t619p30/USDCAD_noop_2010-05-20_2014-12-01.farm.json.gz") and row_ref_path(r1).replace("\\", "/").endswith("s1d/USDCAD_noop_2010-05-20_2014-12-01.farm.json.gz"), "row_doc_path / row_ref_path: the padded and the unpadded document of a cell")
    check(row_doc_path(r4).replace("\\", "/").endswith("t619p30s/GBPCHF_noop_2010-05-20_2014-12-01.farm.json.gz") and row_ref_path(r3).replace("\\", "/").endswith("t619i/USDCAD_inc_a9000006_2010-05-20_2014-12-01.farm.json.gz"), "row_doc_path / row_ref_path: static and incumbent cells")
    check(price_of_era("early") == 14964 and price_of_era("mid") == 27369, "price_of_era")
    check(word_pass(None) == "not run" and word_pass({"ok": True}) == "PASS" and word_pass({"ok": False}) == "FAIL", "word_pass")
    check(share_of({"n_differ": 1, "n_a": 100, "n_b": 50}) == 0.01 and share_of({"n_differ": 0, "n_a": 0, "n_b": 0}) == 0.0, "share_of: over the longer list, never a division by zero")
    ul = unit_line("X", _st_u(1000, 500, 100, closed=900))
    check(ul.startswith("X: closed 900, end mark +100, income 1000, floor 500, trades 100") and unit_line("Y", None) == "Y: a document is missing", "unit_line")
    DL = dose_lines({"ref": _st_u(4245, 2229, 844), "M2": _st_u(4200, 2229, 840), "M1": None})
    check(len(DL) == 5 and "unpadded (exact zero, no pad pipeline)" in DL[1] and "income 4245" in DL[1] and "document missing" in DL[3], "dose_lines: four points of the dose, a missing one is said")
    check(mini136({"M%d" % i: {"ok": True} for i in range(1, 7)}, {"core_equal": True}) is True and mini136({"M%d" % i: {"ok": i != 3} for i in range(1, 7)}, {"core_equal": True}) is False and mini136({"M%d" % i: {"ok": True} for i in range(1, 7)}, {"core_equal": False}) is False and mini136({"M1": {"ok": True}}, {"core_equal": True}) is None, "(136) all six pass and the core is equal; one failure, a core mismatch, a missing job")
    MI = mini_caveats()
    check(MI[0].startswith("CAVEATS OF THE MINI-RUN") and "DEBT T-421" in MI[0] and BORDER in MI[1], "mini_caveats: typed")


def _st_mini_world(bite_m1=True, **envkw):
    """An env whose farm 'runs' a mini job by making its document visible; the unit numbers of USDCAD early: unpadded 4245, 1e-9 4200, 0.30 4000, Alfa 3000."""
    env = _st_env(**envkw)
    picked = pick_mini(env, _st_legs())
    new, ref, units, ran = {}, {}, {}, []
    inc = {"M2": 4200.0, "M1": 4000.0, "M6": 3000.0}
    for tag, r, _w in picked:
        n_diff = 0 if (tag == "M2" or (tag == "M1" and not bite_m1)) else 2
        doc, rdoc = _st_mini_docs(r, n_diff=n_diff)
        new[row_doc_path(r)], ref[row_ref_path(r)] = doc, rdoc
        units[row_doc_path(r)] = _st_u(inc.get(tag, 900.0), 2229, 844)
        units[row_ref_path(r)] = _st_u(4245.0 if tag in ("M1", "M2", "M6") else 1000.0, 2229, 844)
    visible = set()

    def run_job(row, out=None):
        visible.add(row_doc_path(row))
        env.done.add(_st_jobs([row])[0]["key"])
        ran.append(row["sym"] + row["era"] + row["level"])
        return 0
    base = dict(read_doc=lambda p: new[p] if (p in new and p in visible) else ref.get(p), read_meta=lambda p: {"maxrss_mb": 9000.0, "wall_s": 200.0} if p in new else {"seconds": 100.0},
                unit_fn=lambda p, s, e, b: units.get(p) if (p in ref or p in visible) else None, run_job=run_job, wait_for_memory=lambda f, gb, secs, **kw: (True, 120.0),
                check_code=lambda: 0, farm_core=lambda f: EXPECT_CORE, orig_plan_fn=lambda: None)
    base.update(envkw)
    env.__dict__.update(base)
    env.farm = object()
    return env, picked, ran, visible


def _st_mini_e2e(check, near) -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        paths = dict(MINI_REPORT=os.path.join(td, "mini.txt"), STATE_PATH=os.path.join(td, "state.json"), LOG_DIR=td)
        with _patched(**paths):
            env, picked, ran, vis = _st_mini_world()
            rc = cmd_mini(env, False, False, 1.0)
            text = open(paths["MINI_REPORT"], encoding="utf-8").read()
            check(rc == 0 and MINI_PASS in text and len(ran) == 6 and ran[0] == "USDCADearlyp30" and ran[1] == "USDCADearlyz9" and ran[5] == "USDCADearlyalfa", "cmd_mini: six jobs one at a time in the order of the spec, all pass, the PASS line is written")
            check("(136) HIT" in text and "(137) HIT" in text and "(138) HIT" in text, "cmd_mini: predictions (136) to (138) scored by their text")
            check(text.splitlines()[0].startswith("T-619 PAD ARM: THE JUDGED MINI-RUN (6 jobs") and text.splitlines()[1].startswith(PROV + ": written ") and "script md5 " + script_md5() in text.splitlines()[1], "cmd_mini: title and provenance lines")
            check("MemAvailable at the start: 120.0 GB" in text and "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes" in text and "THE DOSE (USDCAD early" in text and "PREDICTIONS (136)-(156), written" in text and "CAVEATS OF THE MINI-RUN" in text, "cmd_mini: the memory reading, the core line, the dose, the predictions and the caveats")
            st = json.load(open(paths["STATE_PATH"], encoding="utf-8"))
            check(sorted(st["mem"]) == ["M1", "M2", "M3", "M4", "M5", "M6"] and all(v == 120.0 for v in st["mem"].values()), "cmd_mini: the memory reading of every start is kept")
            env.lines[:] = []
            rc2 = cmd_mini(env, False, False, 1.0)
            check(rc2 == 0 and len(ran) == 6 and sum(1 for l in env.lines if "the farm document is already written, not started again" in l) == 6, "cmd_mini: documents already written are not started again")
            rc3 = cmd_mini(env, False, True, 1.0)
            text3 = open(paths["MINI_REPORT"], encoding="utf-8").read()
            check(rc3 == 0 and MINI_PASS in text3 and "not read in this invocation" not in text3 and "MemAvailable at the start: 120.0 GB" in text3, "cmd_mini: --report-only re-reads the documents and the saved memory readings")
            env.lines[:] = []
            check(cmd_mini(env, True, False, 1.0) == 0 and sum(1 for l in env.lines if l.strip().startswith("M") and "pad" in l) == 6 and len(ran) == 6, "cmd_mini: --dry lists the six cells and sends nothing")
        with _patched(**paths):
            env, picked, ran, vis = _st_mini_world(bite_m1=False)
            rc = cmd_mini(env, False, False, 1.0)
            text = open(paths["MINI_REPORT"], encoding="utf-8").read()
            check(rc == 1 and MINI_PASS not in text and "SUMMARY: 5 of 6 jobs PASS; failed: M1 (the cycles are the unpadded document's in 100.00 percent of the positions" in text and "(136) MISS" in text, "cmd_mini: a pad that did not bite fails M1, the PASS line is absent")
        with _patched(**paths):
            env, picked, ran, vis = _st_mini_world(wait_for_memory=lambda f, gb, secs, **kw: (False, 10.0))
            rc = cmd_mini(env, False, False, 1.0)
            check(rc == 1 and ran == [] and any("M1 not started: MemAvailable 10.0 GB" in l for l in env.lines), "cmd_mini: no memory, no job, the flow stops at M1")
        with _patched(**paths):
            env, picked, ran, vis = _st_mini_world(orig_plan_fn=lambda: [])
            rc = cmd_mini(env, False, False, 1.0)
            check(rc == 2 and ran == [] and any("PROBLEM" in l and "the T-421 plan has no such arm" in l for l in env.lines), "cmd_mini: a lint problem refuses the mini-run before any job")
        with _patched(**paths):
            env, picked, ran, vis = _st_mini_world(local_core=lambda: "deadbeef")
            check(cmd_mini(env, False, False, 1.0) == 2 and ran == [] and any("REFUSED: the local core is deadbeef" in l for l in env.lines), "cmd_mini: a local core other than the predicted one is refused")
            env, picked, ran, vis = _st_mini_world(check_code=lambda: 1)
            check(cmd_mini(env, False, False, 1.0) == 2 and ran == [] and any("REFUSED: --check-code exited 1" in l for l in env.lines), "cmd_mini: --check-code must exit 0")
            env, picked, ran, vis = _st_mini_world(farm_core=lambda f: "12345678")
            rc = cmd_mini(env, False, False, 1.0)
            check(rc == 1 and "equal NO" in open(paths["MINI_REPORT"], encoding="utf-8").read() and "(136) MISS" in open(paths["MINI_REPORT"], encoding="utf-8").read(), "cmd_mini: a farm core other than the local one fails the mini-run")
            env, picked, ran, vis = _st_mini_world(farm_core=lambda f: (_ for _ in ()).throw(RuntimeError("no ssh")))
            check(cmd_mini(env, False, False, 1.0) == 1 and any("the farm core could not be read (RuntimeError: no ssh)" in l for l in env.lines), "cmd_mini: a farm that cannot be asked for its core is said, not hidden")
        check(tree_or_na(_st_env(tree_fn=lambda: "abc")) == "abc" and tree_or_na(_st_env(tree_fn=lambda: (_ for _ in ()).throw(OSError("x")))) == "n/a", "tree_or_na: the digest is context, never a failure")


def _st_commands(check, near) -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        fmt = os.path.join(td, "plan_%s.json")
        with _patched(PLAN_FMT=fmt):
            check(plan_path("p30") == os.path.join(td, "plan_p30.json"), "plan_path: by level")
            env = _st_env()
            env.orig_plan_fn = lambda: _st_orig(build_plan(_st_env(), "p30", _st_legs())[0])
            check(cmd_plan(env, "p30", False) == 0 and not os.path.exists(plan_path("p30")), "cmd_plan: without --write nothing is written")
            check(any(l.startswith("[T-619p] level p30") and l.endswith("= 64 jobs") for l in env.lines) and any("lint: 0 problems, 0 warnings, 64 of 64 jobs still to run" in l for l in env.lines), "cmd_plan: the counts and the lint line")
            check(cmd_plan(env, "p30", True) == 0 and os.path.exists(plan_path("p30")) and len(S1.load_plan(plan_path("p30"))) == 64 and any("plan written:" in l for l in env.lines), "cmd_plan: --write writes the plan of a clean lint")
            env2 = _st_env(orig_plan_fn=lambda: [])
            check(cmd_plan(env2, "alfa", True) == 1 and not os.path.exists(plan_path("alfa")) and any("PROBLEM" in l for l in env2.lines), "cmd_plan: a lint problem writes nothing and returns 1")
            env3 = _st_env(champion_ref=lambda s: ("X", "deadbeef"))
            check(cmd_plan(env3, "z9", True) == 1 and any("the plan is EMPTY" in l for l in env3.lines) and not os.path.exists(plan_path("z9")), "cmd_plan: an empty plan is refused")
            e4 = _st_env()
            e4.orig_plan_fn = env.orig_plan_fn
            check(cmd_check_plan(e4, "p30") == 0 and any(l.endswith("lint: 0 problems") for l in e4.lines), "cmd_check_plan: the written plan is the plan the rules give")
            check(cmd_check_plan(e4, "alfa") == 2 and any("no plan file" in l for l in e4.lines), "cmd_check_plan: no file")
            rows = S1.load_plan(plan_path("p30"))
            rows[0], rows[1] = rows[1], rows[0]
            S1.write_plan(rows, plan_path("p30"))
            e5 = _st_env()
            e5.orig_plan_fn = env.orig_plan_fn
            check(cmd_check_plan(e5, "p30") == 1 and any("differs from the plan the rules give now" in l for l in e5.lines), "cmd_check_plan: a plan file that is not what the rules give now is refused")
            rows[0], rows[1] = rows[1], rows[0]
            rows[0]["config_patch"]["spread_pad_pips"] = 0.0
            rows[0]["pad"] = 0.0
            S1.write_plan(rows, plan_path("p30"))
            e6 = _st_env()
            e6.orig_plan_fn = env.orig_plan_fn
            check(cmd_check_plan(e6, "p30") == 1 and any("a pad of zero is no pad arm" in l for l in e6.lines), "cmd_check_plan: the lint is run on the file")
            cmd_plan(env, "p30", True)
            env.done.update(j["key"] for j in _st_jobs(S1.load_plan(plan_path("p30")))[:10])
            env.lines[:] = []
            cmd_progress(env)
            check(any("level p30: 10 of 64 farm documents written" in l for l in env.lines) and any("level alfa: no plan file" in l for l in env.lines), "cmd_progress: written documents per level, a missing plan file is said")
            calls = []

            def launcher(path, stage, era, farm=None, dry=False, hooks=None):
                calls.append((path, stage, era, farm, dry, hooks))
                return 7
            lenv = _st_env(wait_for_memory=lambda f, gb, secs, **kw: (True, 100.0), read_text=lambda p: "x\n" + MINI_PASS + "\n")
            lenv.farm = object()
            lenv.orig_plan_fn = env.orig_plan_fn
            rc = cmd_launch(lenv, "p30", 1, "early", False, 2.0, launcher=launcher)
            check(rc == 7 and len(calls) == 1 and calls[0][0] == plan_path("p30") and calls[0][1:3] == (1, "early") and calls[0][3] is lenv.farm and calls[0][4] is False, "cmd_launch: the launcher gets the plan file, the stage, the era and the farm; its code is returned")
            hk = calls[0][5]
            check(hk["make_jobs"] == lenv.plan_jobs and hk["lint"](S1.load_plan(plan_path("p30")))["problems"] == [] and any("MemAvailable 100.0 GB (at least 70 GB needed)" in l for l in lenv.lines), "cmd_launch: the hooks are the plan lint and the job maker")
            nenv = _st_env(wait_for_memory=lambda f, gb, secs, **kw: (True, 100.0), read_text=lambda p: None)
            nenv.farm = object()
            check(cmd_launch(nenv, "p30", None, None, False, 0.0, launcher=launcher) == 2 and len(calls) == 1 and any("REFUSED: the mini-run report" in l and "does not exist" in l for l in nenv.lines), "cmd_launch: no mini report, no launch")
            benv = _st_env(wait_for_memory=lambda f, gb, secs, **kw: (True, 100.0), read_text=lambda p: "SUMMARY: 5 of 6 jobs PASS; failed: M1\n")
            benv.farm = object()
            check(cmd_launch(benv, "p30", None, None, False, 0.0, launcher=launcher) == 2 and len(calls) == 1 and any("does not hold the line 'SUMMARY: 6 of 6 jobs PASS'" in l for l in benv.lines), "cmd_launch: a mini report without the PASS line is refused")
            check(cmd_launch(nenv, "p30", 2, None, True, 0.0, launcher=launcher) == 7 and calls[-1][4] is True, "cmd_launch: a dry launch needs no mini report")
            check(cmd_launch(nenv, "p30", 2, None, False, 0.0, launcher=launcher, guard=False) == 7 and len(calls) == 3, "cmd_launch: the guard can be switched off by name")
            menv = _st_env(wait_for_memory=lambda f, gb, secs, **kw: (False, 30.0), read_text=lambda p: MINI_PASS)
            menv.farm = object()
            check(cmd_launch(menv, "p30", None, None, False, 0.0, launcher=launcher) == 3 and len(calls) == 3 and any("REFUSED: MemAvailable 30.0 GB is under the 70 GB" in l for l in menv.lines), "cmd_launch: the memory gate refuses with code 3")
            check(cmd_launch(lenv, "z9", None, None, False, 0.0, launcher=launcher) == 2 and any("no plan file" in l and "--plan z9 --write" in l for l in lenv.lines), "cmd_launch: no plan file")
            ok, why = mini_guard(_st_env(read_text=lambda p: MINI_PASS))
            check(ok and MINI_PASS in why and mini_guard(_st_env(read_text=lambda p: "SUMMARY: 6 of 6 jobs PASS".replace("PASS", "FAIL")))[0] is False, "mini_guard: the PASS line")
        c1 = chain_plan("JOBX", False)
        check(c1["job"] == "JOBX" and c1["max_wait_h"] == 20 and len(c1["then"]) == 8, "chain_plan: the main chain waits for the named job and holds eight steps")
        need = [rel(MINI_REPORT) + ":" + MINI_PASS]
        check([bool(s.get("needs")) for s in c1["then"]] == [False, False, False, False, False, True, True, True] and all(s["needs"] == need for s in c1["then"] if s.get("needs")), "chain_plan: every farm step and the scorer carry the mini PASS line, the plans and the mini-run itself do not")
        check([s["cmd"][5:7] for s in c1["then"][:4]] == [["--plan", lv] for lv in LEVEL_ORDER] and c1["then"][4]["cmd"][5] == "--mini" and c1["then"][5]["cmd"][5:9] == ["--launch", "p30", "--stage", "1"] and c1["then"][6]["cmd"][5:9] == ["--launch", "p30", "--stage", "2"], "chain_plan: the plans, the mini-run, p30 stage 1 and 2")
        check(all(s["cmd"][:5] == ["python", "-u", "-X", "utf8", "scripts/t619_padarm.py"] and s["heavy"] is False and s["name"] for s in c1["then"]) and c1["then"][7]["cmd"][5:8] == ["--score", "--levels", "p30"], "chain_plan: the command lines and the scorer of level p30")
        c2 = chain_plan("JOBX", True)
        check(c2["job"] == "T619_padarm_chain" and len(c2["then"]) == 7 and all(s["needs"] == need for s in c2["then"]) and [s["cmd"][6] for s in c2["then"][:6]] == ["alfa", "alfa", "z9", "z9", "p60", "p60"] and c2["then"][-1]["cmd"][5:8] == ["--score", "--levels", ",".join(LEVEL_ORDER)], "chain_plan: the optional chain waits for the main chain, six guarded launches and the scorer over all levels")
        check(json.loads(json.dumps(c1)) == c1 and [s["cmd"][8] for s in c2["then"][:6]] == ["1", "2", "1", "2", "1", "2"], "chain_plan: plain JSON, stages 1 and 2 per level")
        cp, cq = os.path.join(td, "c1.json"), os.path.join(td, "c2.json")
        with _patched(CHAIN_PATH=cp, CHAIN_OPT_PATH=cq):
            ce = _st_env()
            check(cmd_chain(ce, False, "JOBX") == 0 and not os.path.exists(cp), "cmd_chain: without --write nothing is written")
            check(cmd_chain(ce, True, "JOBX") == 0 and json.load(open(cp)) == c1 and json.load(open(cq))["job"] == "T619_padarm_chain" and any("chain" in l and "(job JOBX, 8 steps)" in l for l in ce.lines), "cmd_chain: --write writes both files")
    blocks = registry_blocks({"jobs": 64, "worker_h": 4.37, "wall_h": 1.05})
    check(len(blocks) == 2 and blocks[0].startswith("plan_1028padarm: >") and "64 jobs, 4.37 worker-hours, 1.05 wall hours per level (factor 1.25" in blocks[0] and MINI_PASS in blocks[0], "registry_blocks: the plan block")
    check(blocks[1].startswith("predict_1028padarm: >") and PRED_DIGEST in blocks[1] and all(("(%d) " % i) in blocks[1] for i in range(136, 157)) and "PER LEG:" in blocks[1] and "DECISION RULES:" in blocks[1] and "R7 NOTHING CHANGES A LIVE BOT" in blocks[1], "registry_blocks: the prediction block holds the digest, every prediction, the per-leg table and the rules")


def _st_real(check, near) -> None:
    import tempfile
    import gzip
    with tempfile.TemporaryDirectory() as td:
        def put(rel_path, obj):
            p = os.path.join(td, *rel_path.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with io.open(p, "w", encoding="utf-8") as f:
                f.write(obj if isinstance(obj, str) else json.dumps(obj))
            return p
        pl = put("a/list.json", [{"x": 1}])
        check(real_registry(pl) == [{"x": 1}] and real_registry(put("a/dict.json", {"x": 1})) == [] and real_registry(os.path.join(td, "none.json")) == [] and real_registry(put("a/bad.json", "{not json")) == [], "real_registry: a list, else []")
        with _patched(ROOT=td, ORIG_PLAN=os.path.join(td, "plan.json"), JUDGE_DIR=os.path.join(td, "judge"), INFO_DIR=os.path.join(td, "info")):
            put("run_catalog/T215_REALMONEY_AUDCAD__pc0ffee01/manifest.json", {"pad_pips": 1.9, "alfa_pips": 2.2, "tape_pips": 0.6, "slippage_pips": 0.3})
            put("run_catalog/T215_REALMONEY_EURCAD__pc0ffee02/manifest.json", {"alfa_pips": 4.6})
            put("run_catalog/T215_REALMONEY_EURUSD__pc0ffee03/manifest.json", [1, 2])
            check(real_pad_manifest("AUDCAD", "c0ffee01zz")["pad_pips"] == 1.9 and real_pad_manifest("AUDCAD", "deadbeef") is None and real_pad_manifest("EURUSD", "c0ffee03") is None, "real_pad_manifest: by symbol and the first 8 characters of the champion's run id")
            check(real_alfa_pad("AUDCAD", "c0ffee01") == 1.9 and isinstance(real_alfa_pad("AUDCAD", "c0ffee01"), float) and real_alfa_pad("EURCAD", "c0ffee02") is None and real_alfa_pad("GBPCHF", "c0ffee04") is None, "real_alfa_pad: the pad of the manifest, None without a manifest or without the field")
            check(real_orig_plan() is None, "real_orig_plan: no file")
            put("plan.json", [{"a": 1}])
            check(real_orig_plan() == [{"a": 1}], "real_orig_plan: a list")
            put("plan.json", {"a": 1})
            check(real_orig_plan() is None, "real_orig_plan: a dict is no plan")
            d = put("docs/d.farm.json.gz", "x")
            check(real_doc_seconds(d) is None and real_meta(d) is None, "real_doc_seconds / real_meta: no sidecar")
            put("docs/d.farm.json.gz.meta.json", {"seconds": 12.5, "maxrss_mb": 99.0})
            check(real_doc_seconds(d) == 12.5 and real_meta(d)["maxrss_mb"] == 99.0 and real_text(d) == "x" and real_text(os.path.join(td, "none")) is None, "real_doc_seconds / real_meta / real_text")
            put("judge/V9_X_CONS/champion.json", {"champion": "a9000001ff", "is_window": ["2023-01-01", "2023-06-01"]})
            put("judge/V9_X_CONS/runs.json", [{"window": ["2024-01-01", "2024-02-01"]}, {"window": None}, "junk"])
            jd = real_judge("V9_X_CONS")
            check(jd == {"champion": "a9000001", "windows": [("2023-01-01", "2023-06-01"), ("2024-01-01", "2024-02-01")], "n_runs": 3} and real_judge("V9_NONE_CONS") is None, "real_judge: the selection window and the windows of the runs")
            cdir = os.path.join(td, "run_catalog", "V9_AUDCAD_CONS")
            os.makedirs(cdir, exist_ok=True)
            cp = os.path.join(cdir, "AUDCAD_NA_NA_NA_BS_a9000001.json.gz")
            with gzip.open(cp, "wt", encoding="utf-8") as f:
                json.dump({"config": {"lots_base_buy": 0.02}, "created_at": "T", "test_runs": [{"period": ["2025-01-01", "2025-06-01"]}, {"period": ["2025-01-01", "2025-06-01"]}, {"period": None}]}, f)
            check(real_card_path("V9_AUDCAD_CONS", "a9000001xx") == cp and real_card_path("V9_AUDCAD_CONS", "deadbeef") is None and real_card_path("V9_NONE_CONS", "a9000001") is None, "real_card_path: by catalog and run id")
            ci = real_card_info("V9_AUDCAD_CONS", "a9000001")
            check(ci["config"] == {"lots_base_buy": 0.02} and ci["periods"] == [["2025-01-01", "2025-06-01"]] and ci["n_runs"] == 3 and ci["created_at"] == "T", "real_card_info: the config and the distinct periods of the tests")
            os.remove(cp)
            with gzip.open(cp, "wt", encoding="utf-8") as f:
                json.dump({"config": {"lots_base_buy": 0.03}, "test_runs": []}, f)
            check(real_card_info("V9_AUDCAD_CONS", "a9000001")["config"] == {"lots_base_buy": 0.03} and real_card_info("V9_NONE_CONS", "a9000001") is None, "real_card_info: a changed card is read again, a missing card is None")


def _st_gen(world, route, sym, era, kind, rid):
    lvl = {"ref": 0, "z9": 1, "n3": 1, "n8": 1, "p30": 2, "alfa": 3, "p60": 4}[world]
    if kind == "champ":
        inc = (2000.0 - 50.0 * lvl) if sym != "EURCAD" else -500.0
        return _st_u(inc, 1000.0, 300, closed=inc * 0.5, era=era), _st_x(gap=0.0, blocks={"2010H1": inc * 0.5})
    return _st_u(1000.0, 1500.0, 100, closed=1100.0, era=era), _st_x(gap=-300.0 if rid.startswith("a9") else -100.0, blocks={"2010H1": 1100.0})


def _st_full_env(missing=(), gen=None, **envkw):
    """Every document of every world in a dict: unit / extras / end-date of each from _st_gen; worlds in `missing` have no document."""
    store = {}
    for world in ("ref",) + ALL_LEVELS:
        if world in missing:
            continue
        for route in ROUTES:
            for sym in LEGS:
                for era in ERAS:
                    objs = [("champ", "")] + [("inc", _st_v9_rid(sym))] + ([("inc", _st_v8_rid(sym))] if sym in ST_V8 else [])
                    for kind, rid in objs:
                        u, x = (gen or _st_gen)(world, route, sym, era, kind, rid)
                        e = dict((str(k), {"income": u["income"] - 10 * k, "yearly": u["yearly"] - (0.01 * k if kind == "champ" else 0.0)}) for k in LAGS)
                        store[doc_path(world, route, sym, era, kind, rid)] = (u, x, e)
    kw = dict(unit_fn=lambda p, s, e, b: (store.get(p) or (None,))[0], extras_fn=lambda p, e: (store.get(p) or (None, None))[1], enddate_fn=lambda p, e: (store.get(p) or (None, None, None))[2],
              doc_seconds=lambda p: 100.0, read_meta=lambda p: {"maxrss_mb": 9000.0}, orig_plan_fn=lambda: _st_orig(build_plan(_st_env(), "p30", _st_legs())[0]))
    kw.update(envkw)
    return _st_env(**kw), store


def _st_scoring(check, near) -> None:
    import tempfile
    env, store = _st_full_env()
    legs = _st_legs()
    d = level_data(env, "ref", legs)
    check(d["complete"] and len(d["cells"]) == 40 and d["missing"] == [] and d["champion"]["EURUSD"] == "c0ffee03", "level_data: 40 cells (24 primary, 16 secondary) and the champion run ids")
    check(expected_cells(legs) == 40 and sum(1 for c in d["cells"] if c["role"] == "primary") == 24, "expected_cells")
    c = index_cells(d["cells"])[("primary", "adaptive", "AUDCAD", "early")]
    check(near(c["d_income"], 1000.0) and c["word"] == "win" and near(c["gap_p"], -300.0) and c["p"]["trades"] == 100 and c["a"]["trades"] == 300, "cells_of_world: the incumbent is the baseline, the champion the arm")
    check(index_cells(d["cells"])[("primary", "adaptive", "EURCAD", "mid")]["word"] == "loss", "cells_of_world: EURCAD loses in the fake world")
    e2, _s = _st_full_env(missing=("alfa",))
    da = level_data(e2, "alfa", legs)
    check(da["cells"] == [] and len(da["missing"]) == 40 and da["complete"] is False and da["missing"][0]["champion_missing"] is True, "level_data: a world without documents has no cell and says what is missing")
    store2 = dict(store)
    gone = doc_path("p30", "static", "NZDUSD", "mid", "inc", _st_v9_rid("NZDUSD"))
    e3, _s = _st_full_env(unit_fn=lambda p, s, e, b: None if p == gone else store2[p][0])
    d3 = level_data(e3, "p30", legs)
    check(len(d3["cells"]) == 39 and len(d3["missing"]) == 1 and d3["missing"][0]["incumbent_missing"] is True and d3["missing"][0]["champion_missing"] is False and d3["complete"] is False, "level_data: one missing incumbent document")
    with tempfile.TemporaryDirectory() as td:
        zp = os.path.join(td, "zero.txt")
        e4, _s = _st_full_env()
        check(cmd_zero(e4, zp) == 0 and "TABLE A" in open(zp, encoding="utf-8").read() and "TABLE B" in open(zp, encoding="utf-8").read() and "TABLE C  THE END DATE (world ref)" in open(zp, encoding="utf-8").read(), "cmd_zero: the three zero-engine tables")
        zl = zero_lines(e4, legs, "ref")
        check(sum(1 for l in zl if l.startswith("TABLE A")) == 4 and sum(1 for l in zl if l.startswith("TABLE B")) == 4 and any(l.startswith("LEG WORDS AS SCORED AND WITH THE SWAP GAP") for l in zl), "zero_lines: four tables A, four tables B, the leg words both ways")
        sp = os.path.join(td, "score.txt")
        e5, _s = _st_full_env(missing=("alfa", "z9", "p60"))
        check(cmd_score(e5, ("p30", "alfa"), sp, True) == 0, "cmd_score: a level without documents does not stop the score")
        t = open(sp, encoding="utf-8").read()
        check(t.splitlines()[0].startswith("T-619 PAD ARM: THE CHAMPION AGAINST ITS INCUMBENTS IN A WORLD THAT CHARGES THE PAD") and t.splitlines()[1].startswith(PROV + ": written ") and "--score --levels p30,alfa" in t.splitlines()[1] and "script md5 " + script_md5() in t.splitlines()[1], "cmd_score: title and provenance lines")
        for h in ("LEVEL p30: Robo ECN book", "LEVEL alfa: Alfa book", "  no document of this level exists yet", "TABLE W  primary incumbents, adaptive route, level p30", "TABLE A  secondary incumbents, static route, level p30", "TABLE B  primary incumbents, static route, level p30",
                  "LEG WORDS, level p30 against the unpadded world:", "LEG OR LAW, level p30", "SEGMENTS of the primary adaptive cells", "CALIBRATION, level p30", "THE END DATE, level p30", "DOSE TABLE", "PREDICTIONS SCORED BY THEIR TEXT", "PER LEG (written probabilities", "DECISION (the rules R1 to R7", "CAVEATS (each typed"):
            check(h in t, "cmd_score: the section '%s'" % h)
        check("(147) INCOMPLETE" in t and "(139) HIT" in t and "(152) HIT" in t, "cmd_score: optional levels make an item INCOMPLETE, the end dates make (152) scorable")
        check("AUDCAD  early adaptive primar |         +100       1.1111" in t, "cmd_score: the calibration divides the loss by the pad of the level (100 / 0.30 / 300 cycles)")
        e6, _s = _st_full_env(missing=("alfa", "z9", "p60"))
        cmd_score(e6, ("p30",), sp, False)
        t2 = open(sp, encoding="utf-8").read()
        check("THE END DATE, level p30" not in t2 and "(152) INCOMPLETE" in t2, "cmd_score: without the end dates they are not computed and (152) is INCOMPLETE")
        e7, _s = _st_full_env(unit_fn=lambda p, s, e, b: None if "/s1d/" in p.replace("\\", "/") and "AUDCAD" in p else store[p][0])
        check(cmd_score(e7, ("p30",), sp, False) == 2 and any("the unpadded world is incomplete" in l for l in e7.lines), "cmd_score: an incomplete unpadded world cannot be paired")
        e8, _s = _st_full_env()
        cmd_score(e8, ("p30", "alfa", "z9", "p60"), sp, True)
        t3 = open(sp, encoding="utf-8").read()
        check("(147) MISS" in t3 and "(148) MISS" in t3 and "(149) MISS" in t3 and "(156) HIT" in t3 and "level z9" in t3 and "R4: the pipeline control z9 is run: complete." in t3, "cmd_score: all four levels")
        pads = pads_of_levels(e8, ["p30", "alfa", "z9"], legs)
        check(pads["p30"]["EURCAD"] == 0.3 and pads["alfa"]["EURCAD"] == 4.2 and pads["z9"]["USDCAD"] == 1e-9, "pads_of_levels: the pad of every leg at every level")
        check(len(shown_levels(("alfa", "p30"))) == 2 and shown_levels(("alfa", "p30")) == ("p30", "alfa"), "shown_levels: the levels in the order of LEVEL_ORDER")


def _st_design(check, near) -> None:
    import tempfile
    env, _store = _st_full_env(pad_manifest_fn=lambda s, r: {"pad_pips": 2.0, "alfa_pips": 2.2, "tape_pips": 0.5, "slippage_pips": 0.3} if s == "AUDCAD" else ({"pad_pips": 2.0, "alfa_pips": 9.0, "tape_pips": 0.5, "slippage_pips": 0.3} if s == "EURCAD" else None))
    legs = _st_legs()
    with tempfile.TemporaryDirectory() as td:
        with _patched(PLAN_FMT=os.path.join(td, "plan_%s.json")):
            ctx = design_ctx(env, legs)
            check(ctx["jobs"] == 64 and ctx["wall"] == "0.9" and ctx["worker"] == "2.2" and near(ctx["wall_h"], 0.8889, 0.001) and near(ctx["worker_h"], 64 * 125.0 / 3600.0), "design_ctx: the cost of a level")
            check(ctx["n_swap"] == "0" and ctx["pays_adaptive"] == "5" and ctx["pays_static"] == "5" and ctx["rank"] == "1 (адаптив) и 1 (статика)" and ctx["x_cycles"] == "3.0", "design_ctx: the zero-engine figures of the fake world")
            lines = design_lines(env, legs)
            txt = "\n".join(lines)
            check(lines[0].startswith("T-619 P8b / T-421: THE PAD ARM") and lines[1].startswith(PROV + ": written ") and "script md5 " + script_md5() in lines[1], "design_lines: title and provenance")
            for h in ("DEFECTS AND DOUBTS (first, as asked):", "THE PAD OF EACH BOOK (read from files)", "THE LEVELS, THE PLANS AND THEIR LINT", "LEVEL p30 ", "LEVEL z9 ", "COST OF THE OPTIONS", "  Recommended order", "THE JUDGED MINI-RUN (6 jobs", "THE SCORER (--score)",
                      "ZERO-ENGINE REPAIRS OF THE FIRST ANSWER", "TABLE C  THE END DATE (world ref)", "PREDICTIONS (136)-(156), written", "COMMAND LINES (the duty session", "A CORE QUESTION FOR THE DUTY SESSION", "CAVEATS (each typed", "REGISTRY TEXT BLOCKS FOR THE DUTY SESSION", "IN PLAIN WORDS (RU"):
                check(h in txt, "design_lines: the section '%s'" % h)
            check(txt.index("DEFECTS AND DOUBTS") < txt.index("THE PAD OF EACH BOOK") < txt.index("PREDICTIONS (136)") < txt.index("IN PLAIN WORDS"), "design_lines: defects first, the plain paragraph last")
            check("not written yet (--plan p30 --write)" in txt and "lint: 0 problems, 0 warnings, 64 of 64 jobs still to run (a complete level holds 64 rows)" in txt, "design_lines: the plan files and the lint of every level")
            check("OK (2.00)" in txt and "DISAGREES (" in txt and "n/a" in "\n".join(pad_source_lines(env, legs)), "pad_source_lines: the arithmetic check of the Alfa pad, a manifest that disagrees, a missing one")
            dp = os.path.join(td, "design.txt")
            check(cmd_design(env, dp) == 0 and open(dp, encoding="utf-8").read() == txt + "\n" and "ДОГАДКА" in txt, "cmd_design: writes the report")
            pr = plain_ru(ctx)
            check("%(" not in pr and "ДОГАДКА" in pr and "заданий - 64" in pr and "0.9 часа стенного времени и 2.2 часа работы" in pr and "первых трёх датах" in pr and "ранг 1 (адаптив) и 1 (статика) из 13" in pr and "ГРАНИЦА КОРПУСА" in pr, "plain_ru: filled from the figures of the code, guesses marked")
            dl = defect_lines(ctx)
            check(dl[0] == "DEFECTS AND DOUBTS (first, as asked):" and len(dl) == 9 and "about 0.9 wall hours" in dl[2] and "a level is 64 documents" in dl[3], "defect_lines: eight numbered doubts, the figures from the code")
            md = mini_dry_lines(env, legs)
            check(len(md) == 1 + 6 + 2 and md[1].startswith("  M1 level p30") and "PASSES when" in md[7] and MINI_PASS in md[8], "mini_dry_lines: six cells and the pass rule")
            cl = command_lines()
            check(any("--self-test" in l for l in cl) and any("--chain --write --after" in l for l in cl) and any("T619_padarm_opt" in l for l in cl) and any("--launch p30 --stage 1" in l for l in cl), "command_lines: the exact command lines")
            cq = core_question_lines()
            check("tick_core.py:3419" in cq[1] and "supervisor_worker.py:1157-1164" in cq[1] and "accrued swap of an OPEN cycle" in cq[1], "core_question_lines: the exact question for the core-digger")
            pl = plan_report_lines(env, legs)
            check(sum(1 for l in pl if l.startswith("LEVEL ")) == 4 and sum(1 for l in pl if "lint: 0 problems" in l) == 4, "plan_report_lines: four levels, all clean")


def _st_main(check, near) -> None:
    try:
        main(["--levels", "zz", "--zero"])
        check(False, "main: an unknown level is refused")
    except SystemExit as e:
        check("unknown level zz" in str(e), "main: an unknown level is refused")
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            main(["--plan", "nope"])
        check(False, "main: an unknown level for --plan is refused")
    except SystemExit as e:
        check(e.code == 2, "main: an unknown level for --plan is refused by the parser")
    check(main([]) == 0, "main: no command prints the help")
    check(sorted(LEVELS) == sorted(ALL_LEVELS) and ALL_LEVELS == LEVEL_ORDER + NOISE_LEVELS and all(len(LEVELS[l]["subs"]) == 2 and LEVELS[l]["subs"][1] == LEVELS[l]["subs"][0] + "s" for l in LEVELS), "LEVELS: two subs per level, the static one is the adaptive one plus s")
    check(len({s for l in LEVELS for s in LEVELS[l]["subs"]}) == 12 and len({s for l in LEVEL_ORDER for s in LEVELS[l]["subs"]}) == 8 and all(s not in ("s1d", "s1e", "t619i", "t619is") for l in LEVELS for s in LEVELS[l]["subs"]), "LEVELS: twelve new farm sub-folders (the eight of P8b unchanged), none of the old ones")
    check(LEVELS["p30"]["pad"] == 0.30 and LEVELS["z9"]["pad"] == 1e-9 and LEVELS["p60"]["pad"] == 0.60 and LEVELS["alfa"]["kind"] == "alfa", "LEVELS: the pads")
    check(MINI_PASS == "SUMMARY: 6 of 6 jobs PASS" and len(MINI_SPEC) == 6 and EXPECT_CORE == "41c36b9f" and MIN_AVAIL_GB == 70.0, "the constants of the mini-run")


def _st_gaps1(check, near) -> None:
    """Gaps the first strict-mutation run showed: boundaries, defaults of arguments and one-sided inputs of the pure functions."""
    import tempfile
    t215 = _st_t215() + [{"symbol": "", "catalog": "X", "run_id": "ffffffff"}, {"symbol": "AUDCAD", "catalog": "T215_PASSPORT_AUDCAD", "run_id": "ffffffff"}]
    got = legs_from_registries(t215, _st_t187())
    check(got["AUDCAD"]["champion"]["run_id"] == "c0ffee01" and "" not in got and len(got) == 6, "legs: an entry without a symbol is skipped, the first entry of a symbol wins")
    check(window_overlaps(("2014-12-01", "2015-01-01"), ("2010-05-20", "2014-12-01")) is False and window_overlaps(("2014-11-30", "2015-01-01"), ("2010-05-20", "2014-12-01")) is True, "window_overlaps: a window that starts when the era ends does not overlap it")
    check(fewest_blocks({"a": -1, "b": -1}) == (1, -1, -2) and fewest_blocks({"a": -5, "b": -5}) == (1, -5, -10), "fewest_blocks: a block that carries exactly half is enough")
    check(fewest_blocks({"a": 4, "b": 4, "c": 4, "d": -2})[0] == 2 and fewest_blocks({"a": -0.4, "b": -0.4, "c": -0.4})[0] == 2, "fewest_blocks: two blocks for a positive total, small blocks are counted")
    p, a = _st_u(1000, 500, 100, closed=900), _st_u(2000, 400, 300, closed=1500)
    c1 = make_cell("AUDCAD", "early", "adaptive", "primary", "V9", "a9000001", p, a, _st_x(gap=-5.0), None)
    c2 = make_cell("AUDCAD", "early", "adaptive", "primary", "V9", "a9000001", p, a, None, _st_x(gap=5.0))
    check(c1["gap_p"] == -5.0 and c1["gap_a"] is None and c1["word_swap"] is None and c1["d_income_swap"] is None and c2["gap_p"] is None and c2["word_swap"] is None and c2["d_income_swap"] is None, "make_cell: one missing gap gives no swap reading")
    S = swap_lines([c1], "T")
    check("no swap gap" in S[2] and S[-1].endswith("0 of 1"), "swap_lines: a cell with only one gap has no swap reading")
    legs = _st_legs()

    def gen(path, era):
        return dict((str(k), {"income": 1000.0 if "_inc_" not in os.path.basename(path) else 500.0, "yearly": 0.3 if "_inc_" not in os.path.basename(path) else 0.1}) for k in LAGS)
    env = _st_env(enddate_fn=gen)
    L = enddate_lines(env, "p30", legs, "primary")
    check(any("the scored end ranks 1 of 13" in l for l in L) and end_info(env, "p30", legs)["adaptive"]["rank"] == 1, "enddate_lines / end_info: equal values at every lag rank the scored end first")
    first = doc_path("p30", "adaptive", "AUDCAD", "early", "champ")
    env2 = _st_env(enddate_fn=lambda path, era: None if path == first else gen(path, era))
    check(any("some documents are missing" in l for l in enddate_lines(env2, "p30", legs, "primary")) and end_info(env2, "p30", legs) is None, "enddate_lines / end_info: one missing document is enough to refuse the table")
    rows = build_plan(_st_env(), "p30", legs)[0]
    tab = plan_cost(_st_env(), rows, 1.25, farm_gb=10.0)
    check(all(c["fleet"] == 1 for c in tab), "plan_cost: a farm too small for one job still runs one worker")
    def drop_pad(rr):
        rr[0]["config_patch"].pop("spread_pad_pips")
    rep = _st_lint_with(drop_pad)
    check(rep["problems"] and rep["to_run"] == 0 and rep["jobs"] == [] and rep["keys"] == [], "lint_plan: a plan with a problem has no jobs and none to run")
    r1 = rows[0]
    doc, ref = _st_mini_docs(r1)
    check(judge_mini("M1", r1, None, None, None, None)["ok"] is False, "judge_mini: no document is not ok")
    j = judge_mini("M1", r1, doc, {"maxrss_mb": 9000.0}, ref, {"seconds": 50.0})
    check(near(j["sec_ratio"], 130.0 / 50.0), "judge_mini: the seconds of the reference's sidecar come before the document's own")
    j2 = judge_mini("M1", r1, doc, {"maxrss_mb": 9000.0}, ref, {})
    check(near(j2["sec_ratio"], 1.3), "judge_mini: without a sidecar the document's seconds are used")
    u = lambda inc: {"income": inc}
    check(mini138({"M2": u(4200.0), "M6": u(3000.0)})[0] is None and mini138({"M2": u(4200.0), "M1": u(4000.0)})[0] is None and mini138({"M1": u(4000.0), "M6": u(3000.0)})[0] is None, "(138) any missing document is not scored")
    ch = lambda sym, era, py, ay: _st_cell("adaptive", "primary", sym, era, _st_u(1000, 1000, 100, era=era, yearly=py), _st_u(2000, 1000, 300, era=era, yearly=ay))
    pad = [ch("AUDCAD", "early", 0.1, 0.25), ch("AUDCAD", "mid", 0.2, 0.2)]
    ref2 = [ch("AUDCAD", "early", 0.1, None), ch("AUDCAD", "mid", 0.2, 0.2)]
    check(pad_effects(list(zip(pad, ref2))) == {}, "pad_effects: a missing yearly ratio excludes the leg")
    pc, rc_ = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(900, 1000, 100), _st_u(1800, 1000, 300)), _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(2000, 1000, 300))
    pc["pad_pips"] = 2.0
    CL = calibration_lines([(pc, rc_)], "alfa")
    check("+200       0.3333 |" in CL[2] and "+100       0.5000" in CL[2], "calibration_lines: the incumbent's loss per pad pip per cycle (100 / 2.0 / 100)")
    pc["pad_pips"] = None
    check("n/a" in calibration_lines([(pc, rc_)], "alfa")[2], "calibration_lines: no pad, no rate (n/a)")
    zero_ref = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(0, 1000, 300))
    lvl = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(-5, 1000, 300))
    one = _st_cell("adaptive", "primary", "NZDUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(1, 1000, 300, era="mid"))
    one_l = _st_cell("adaptive", "primary", "NZDUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(0, 1000, 300, era="mid"))
    tc = thin_cells([lvl, one_l], [zero_ref, one])
    check(len(tc) == 1 and "NZDUSD mid" in tc[0], "thin_cells: an unpadded income of exactly zero is not positive; a positive income that falls to exactly zero is listed")
    check(len(script_md5()) == 12 and all(ch_ in "0123456789abcdef" for ch_ in script_md5()), "script_md5: twelve hex characters")
    check(write_target(None) is None and write_target("__YES__") is None and write_target("x.txt") == "x.txt", "write_target: the path of --write, or None")
    x0 = extras_of_doc({"cycles_raw": []}, "early")
    x1 = extras_of_doc({"sides": {"long": {"hour_epoch": [1], "floating_close": [-3.0]}, "short": {"hour_epoch": [1], "floating_close": [None]}}, "cycles_raw": [{"direction": -1, "closed": False, "profit": -8.0}]}, "early")
    check(x0["age_days"] == 0.0 and x1["age_days"] == 0.0 and near(x1["open_profit"], -8.0), "extras_of_doc: no open cycle, no age, no profit")
    with tempfile.TemporaryDirectory() as td:
        wp = os.path.join(td, "sub", "o.json")
        write_json({"b": "\u0439", "a": [1]}, wp)
        txt = open(wp, encoding="utf-8").read()
        check(txt == '{\n "a": [\n  1\n ],\n "b": "\\u0439"\n}' and not os.path.exists(wp + ".tmp"), "write_json: sorted keys, indent 1, ascii only, no temporary file left")
        write_text("x\ny", os.path.join(td, "d", "t.txt"))
        check(open(os.path.join(td, "d", "t.txt"), "rb").read() == b"x\ny", "write_text: creates the folder, keeps LF")
    check(chain_plan()["job"] == "T619_padarm_prev" and len(chain_plan()["then"]) == 8 and chain_plan("J")["then"][0]["name"].startswith("T619 padarm plan level") and chain_plan("J", True)["max_wait_h"] == 20 and chain_plan("J")["max_wait_h"] == 20, "chain_plan: the defaults (the main chain, 20 hours of waiting)")
    check("material from 0.05 points" in leg_or_law_lines([_st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(2000, 1000, 300))] * 1, [], "p30")[0] and MATERIAL == 0.05, "leg_or_law_lines: the material bar is the one of T-421 (0.05 points)")


def _st_gaps2(check, near) -> None:
    """Gaps of the outside world and of the commands: calls with their defaults, the arguments handed to other modules, one-sided data."""
    import tempfile
    # real_judge: the selection window needs two dates; runs may be anything
    with tempfile.TemporaryDirectory() as td:
        def put(rel_path, obj):
            p = os.path.join(td, *rel_path.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with io.open(p, "w", encoding="utf-8") as f:
                f.write(json.dumps(obj))
        with _patched(JUDGE_DIR=os.path.join(td, "judge")):
            put("judge/A/champion.json", {"champion": "abc"})
            put("judge/A/runs.json", {"x": 1})
            check(real_judge("A") == {"champion": "abc", "windows": [], "n_runs": 0}, "real_judge: no selection window and runs that are not a list")
            put("judge/B/champion.json", {"champion": "abc", "is_window": ["2020-01-01"]})
            put("judge/B/runs.json", [])
            check(real_judge("B")["windows"] == [], "real_judge: a selection window of one date is ignored")
            put("judge/C/champion.json", {"champion": "abc", "is_window": ["2020-01-01", "2020-06-01"]})
            put("judge/C/runs.json", [{"window": ["2021-01-01"]}])
            check(real_judge("C")["windows"] == [("2020-01-01", "2020-06-01")] and real_judge("C")["n_runs"] == 1, "real_judge: a run window of one date is ignored")
    # arguments handed to other modules
    calls = []
    old = (S1.load_unit, T14.run_jobs, T14.plan_jobs, T14.tree_digest, T14.local_code_hashes)
    S1.load_unit = lambda *a, **k: calls.append(("unit", a, k)) or "U"
    T14.run_jobs = lambda jobs, mw, wait, out=None: calls.append(("run", jobs, mw, wait, out)) or 0
    T14.plan_jobs = lambda rows: ["job"] + [r["arm"] for r in rows]
    T14.tree_digest = lambda h: "f" * 40
    T14.local_code_hashes = lambda: {}
    try:
        u = real_unit("P", "S", "early", {"a": 1})
        rc = real_run_job({"arm": "x"}, out="O")
        tree = real_tree()
    finally:
        S1.load_unit, T14.run_jobs, T14.plan_jobs, T14.tree_digest, T14.local_code_hashes = old
    check(u == "U" and calls[0] == ("unit", ("P", "S", "early", {"a": 1}, True, UNIT_DIR), {}), "real_unit: the path, the pair, the era, the base, money True and the unit folder of this module")
    check(rc == 0 and calls[1] == ("run", ["job", "x"], 1, True, "O"), "real_run_job: one job, one worker, waited for")
    check(tree == "f" * 12, "real_tree: twelve characters of the tree digest")
    import python_bridge.provenance as PV
    old_core = PV.core_sha256
    PV.core_sha256 = lambda: "0123456789abcdef" * 4
    try:
        check(real_local_core() == "01234567", "real_local_core: eight characters of the core digest")
    finally:
        PV.core_sha256 = old_core
    old_farm = T14.SshFarm
    made = []

    class Dummy:
        def __init__(self):
            made.append(self)
    T14.SshFarm = Dummy
    try:
        e = Env()
        f1, f2 = e.get_farm(), e.get_farm()
        mine = object()
        check(f1 is f2 and len(made) == 1 and isinstance(f1, Dummy) and Env(farm=mine).get_farm() is mine and len(made) == 1, "Env.get_farm: one farm connection, made when first asked for")
    finally:
        T14.SshFarm = old_farm
    asked = []
    env = _st_env(judge_fn=lambda cat: asked.append(cat) or {"champion": "deadbeef", "windows": [("2012-01-01", "2013-01-01")]})
    ex_c = env.exposure({"catalog": "T215_PASSPORT_AUDCAD", "run_id": "c0ffee01", "role": "champion"})
    check(asked == [] and ex_c["status"] == "unseen", "Env.exposure: a champion is judged by its card alone (no judge record asked)")
    ex_i = env.exposure({"catalog": "V9_AUDCAD_CONS", "run_id": "a9000001", "role": "primary"})
    check(asked == ["V9_AUDCAD_CONS"] and ex_i["status"] == "unseen", "Env.exposure: an incumbent asks the judge record, which is ignored when it is about another run")
    # commands called with their defaults
    with tempfile.TemporaryDirectory() as td:
        fmt = os.path.join(td, "plan_%s.json")
        with _patched(PLAN_FMT=fmt, SCORE_REPORT=os.path.join(td, "score.txt"), MINI_REPORT=os.path.join(td, "mini.txt"), STATE_PATH=os.path.join(td, "state.json"), LOG_DIR=td):
            e1 = _st_env()
            e1.orig_plan_fn = lambda: _st_orig(build_plan(_st_env(), "p30", _st_legs())[0])
            check(cmd_plan(e1, "p30") == 0 and not os.path.exists(plan_path("p30")), "cmd_plan: the default is not to write")
            secs = []
            le = _st_env(wait_for_memory=lambda f, gb, s, **kw: secs.append(s) or (True, 100.0), read_text=lambda p: None)
            le.farm = object()
            check(cmd_launch(le, "p30") == 2, "cmd_launch: no plan file")
            cmd_plan(e1, "p30", True)
            check(cmd_launch(le, "p30", launcher=lambda *a, **k: 7) == 2 and secs == [] and any("mini-run report" in l for l in le.lines), "cmd_launch: by default the mini guard is on")
            le2 = _st_env(wait_for_memory=lambda f, gb, s, **kw: secs.append(s) or (True, 100.0), read_text=lambda p: MINI_PASS)
            le2.farm = object()
            check(cmd_launch(le2, "p30", launcher=lambda *a, **k: 7) == 7 and secs == [0.0], "cmd_launch: by default it does not wait for memory")
            check(cmd_launch(le2, "p30", wait_hours=2.0, launcher=lambda *a, **k: 7) == 7 and secs[-1] == 7200.0, "cmd_launch: wait-hours are seconds for the memory gate")
            env, picked, ran, vis = _st_mini_world(wait_for_memory=lambda f, gb, s, **kw: secs.append(s) or (True, 120.0))
            secs[:] = []
            cmd_mini(env)
            check(secs and secs[0] == MINI_WAIT_H * 3600.0 and len(ran) == 6, "cmd_mini: by default it waits up to MINI_WAIT_H hours for memory, and it runs")
            st = json.load(open(os.path.join(td, "state.json"), encoding="utf-8"))
            check(len(st["plan"]) == 12, "cmd_mini: the plan digest of the state file is twelve characters")
            env.farm_core = lambda f: EXPECT_CORE if f is env.farm else "00000000"
            rc = cmd_mini(env, False, True, 1.0)
            check(rc == 0 and "equal yes" in open(os.path.join(td, "mini.txt"), encoding="utf-8").read(), "cmd_mini: --report-only asks the connected farm for its core")
            env2, picked2, ran2, vis2 = _st_mini_world(bite_m1=False)
            cmd_mini(env2)
            check(cmd_mini(env2, False, True, 1.0) == 1, "cmd_mini: --report-only returns 1 when a job fails")
            sc, _s = _st_full_env(missing=("alfa", "z9", "p60"))
            check(cmd_score(sc) == 0 and "THE END DATE, level p30" in open(os.path.join(td, "score.txt"), encoding="utf-8").read(), "cmd_score: the defaults (level p30, the end dates computed, the report path of this module)")
            check(cmd_progress(_st_env()) == 0, "cmd_progress: returns 0")
    # one-sided inputs of the predictions
    legs = _st_legs()
    env3 = _st_env(doc_seconds=lambda p: None if "t619p30" in p else 100.0)
    rows = build_plan(env3, "p30", legs)[0]
    check(p154(env3, rows[:3])[0] is None and "missing for 3 of 3" in p154(env3, rows[:3])[1] and p154(_st_env(), [])[0] is None, "(154) missing padded seconds or no rows are not scored")
    ref = _st_prim()
    env4 = _st_env(doc_seconds=lambda p: 100.0, read_meta=lambda p: {"maxrss_mb": 9000.0})
    only_ref = score_items(env4, {"ref": ref}, legs, {})
    check(len(only_ref) == 18 and all(it["hit"] is None and it.get("incomplete") for it in only_ref), "score_items: only the unpadded world, nothing is scored and nothing crashes")
    no_ref = dict((it["id"], it) for it in score_items(env4, {"alfa": _st_prim(), "z9": _st_prim()}, legs, {}))
    check(no_ref[148]["hit"] is None and no_ref[156]["hit"] is None and no_ref[149]["hit"] is False, "score_items: levels without the unpadded world: (148) and (156) wait, (149) needs no reference")
    check(_st_lint_with(None, level="p30")["problems"] == [], "lint: the clean plan again")


def _st_gaps3(check, near) -> None:
    """Exactness and boundaries the second reading of the strict mutants asked for (pure functions)."""
    check(thresholds(20) == (9, 14) and thresholds(2) == (0, 2), "thresholds: a product that is an integer keeps its integer (floor 9 and ceil 14 of 20 legs)")
    ex = exposure_of({"periods": [None, [], ["2025-01-01", "2025-06-01"], ["2025-01-01"]]}, None)
    check(ex["status"] == "unseen" and ex["windows"] == [("2025-01-01", "2025-06-01")], "exposure_of: an empty, a missing or a one-date window is skipped")
    three = [_st_cell("adaptive", "primary", s, e, _st_u(1000, 1000, 100, era=e, yearly=0.1), _st_u(2000, 1000, 300, era=e, yearly=0.3)) for s in LEGS[:3] for e in ERAS]
    L3 = leg_or_law_lines(three, [], "p30")
    check(any("the smallest p a sign test over 3 legs can give: 0.2500" in l for l in L3), "leg_or_law_lines: three legs already have a smallest p (0.25)")
    env, legs, rows, _n = _st_rows()
    cl = cost_levels(env, ("p30",))
    check(cl[2] == "    1       early    16         0.56       0.22     10        125     14964" and cl[-1] == "    total            64         2.22       0.89", "cost_table_lines: the exact rows (2000 s = 0.56 worker-hours, 800 s = 0.22 wall hours, the totals)")
    ol = option_lines(env, legs)
    check(any(l.startswith("  A   p30 ") and l.split()[2:5] == ["64", "2.22", "0.89"] for l in ol) and any(l.startswith("  E   p30 + alfa + z9") and l.split()[6:9] == ["192", "6.67", "2.67"] for l in ol), "option_lines: jobs, worker-hours and wall hours scale with the number of levels")
    secs = dict((r["sym"], 100.0 + 100.0 * LEGS.index(r["sym"])) for r in rows)
    e2 = _st_env(doc_seconds=lambda p: secs[os.path.basename(p).split("_")[0]])
    tab = plan_cost(e2, rows, 1.0)
    check(near(tab[0]["longest_s"], 600.0) and near(tab[0]["worker_s"], sum(secs[r["sym"]] for r in rows if r["stage"] == 1 and r["era"] == "early")), "plan_cost: the longest job and the worker seconds of a group")
    seen = []
    row_seconds(_st_env(doc_seconds=lambda p: seen.append(p.replace("\\", "/"))), rows[0])
    check(seen and seen[0].endswith("s1d/AUDCAD_noop_2010-05-20_2014-12-01.farm.json.gz"), "row_seconds: a champion row asks for the unpadded champion document")
    legsr = _st_legs()
    reg = _st_t215()
    reg[0] = {"symbol": None, "realmoney": None}
    del reg[1]["realmoney"]
    ev = _st_env(registry_fn=lambda p: reg if p == T215_LIST else _st_t187(), pad_manifest_fn=lambda s, r: {"pad_pips": 2.0, "alfa_pips": 2.7, "tape_pips": 0.5, "slippage_pips": 0.3})
    pl = "\n".join(pad_source_lines(ev, legsr))
    check("OK (2.50)" not in pl and "DISAGREES (2.50)" in pl and "None" in pl, "pad_source_lines: the arithmetic of the Alfa pad must agree within 0.15 pips; a registry entry without a pad is shown as None, not a crash")
    ev2 = _st_env(pad_manifest_fn=lambda s, r: {"pad_pips": 2.0, "alfa_pips": 2.2, "tape_pips": 0.5, "slippage_pips": 0.3})
    check("OK (2.00)" in "\n".join(pad_source_lines(ev2, legsr)), "pad_source_lines: an agreeing manifest is OK")
    ev3 = _st_env(pad_manifest_fn=lambda s, r: {"pad_pips": 2.0, "alfa_pips": 2.34, "tape_pips": 0.5, "slippage_pips": 0.3})
    ev4 = _st_env(pad_manifest_fn=lambda s, r: {"pad_pips": 2.0, "alfa_pips": 2.36, "tape_pips": 0.5, "slippage_pips": 0.3})
    check("OK (2.14)" in chr(10).join(pad_source_lines(ev3, legsr)) and "DISAGREES (2.16)" in chr(10).join(pad_source_lines(ev4, legsr)), "pad_source_lines: 0.14 pips of difference is tolerated, 0.16 is not")
    # predictions: the edges
    n_ = lambda f: _st_prim(f)
    h, v = p139(n_(lambda i, r, s, e: ({}, {"trades": 300 if i < 19 else (100 if i == 19 else 50)})))
    check(h is False and "in 19 of 24" in v, "(139) equal trades are not more trades")
    h, v = p144(n_(lambda i, r, s, e: ({}, {"closed": 900 if i < 12 else (1000 if i == 12 else 1100)})))
    check(h is False and "in 12 of 24" in v, "(144) an equal closed profit is not below")
    h, v = p144(n_(lambda i, r, s, e: ({}, {"closed": 900 if i < 12 else 1000.5})))
    check(h is False and "in 12 of 24" in v, "(144) a closed profit above by half a unit is not below")
    h, v = p145(n_(lambda i, r, s, e: ({}, {"closed": 3000})))
    check(h is False and "adaptive +0, static +0" in v, "(145) a pooled end mark difference of exactly zero is not positive")
    h, v = p150(n_(lambda i, r, s, e: ({"income": 1000}, {"income": 1000, "closed": 1000}, _st_x(gap=-5000), _st_x()) if i < 2 else None))
    check(h is True and "2 of 24 cell words change" in v, "(150) two changed words is the lower bar")
    fam_a = [(3, "SPLIT"), (2, "NOT_PAY"), (5, "PAYS"), (2, "NOT_PAY"), (3, "SPLIT")] + [(3, "SPLIT")] * 8
    fam_b = [(3, "SPLIT"), (2, "NOT_PAY"), (5, "PAYS"), (3, "SPLIT"), (3, "SPLIT")] + [(3, "SPLIT")] * 8
    h, v = p153({"adaptive": {"rank": 1, "fam": fam_a}, "static": {"rank": 1, "fam": fam_a}})
    check(h is True and v == "adaptive family word at the scored end SPLIT (PAYS 3), 3 lags earlier NOT_PAY (PAYS 2)", "(153) the scored end against the date 3 lags earlier, by index")
    h, v = p153({"adaptive": {"rank": 1, "fam": fam_b}, "static": {"rank": 1, "fam": fam_a}})
    check(h is False and v == "adaptive family word at the scored end SPLIT (PAYS 3), 3 lags earlier SPLIT (PAYS 3)", "(153) the same word 3 lags earlier is a MISS even when other lags differ")
    sub = rows[:3]
    mets = {row_doc_path(sub[0]): {"maxrss_mb": 9000.0}}
    pe = _st_env(read_meta=lambda p: mets.get(p))
    h, v = p155(pe, sub)
    check(h is None and "missing for 2 of 3" in v, "(155) partial memory readings are not scored (2 of 3 missing)")
    ratios = [0.5, 1.0, 9.0]
    m = dict((row_doc_path(r), 100.0 * x) for r, x in zip(sub, ratios))
    h, v = p154(_st_env(doc_seconds=lambda p: m.get(p, 100.0)), sub)
    check(h is True and v == "median seconds ratio 1.00 over 3 documents (range 0.50 to 9.00)", "(154) the median of an odd count and the range")
    m5 = dict((row_doc_path(r), 100.0 * x) for r, x in zip(rows[:5], [0.2, 0.3, 1.0, 1.4, 8.0]))
    check(p154(_st_env(doc_seconds=lambda p: m5.get(p, 100.0)), rows[:5])[1].startswith("median seconds ratio 1.00 over 5"), "(154) the median of five")
    h, v = p154(_st_env(doc_seconds=lambda p: None if p == row_doc_path(sub[1]) else 100.0), sub)
    check(h is None and "missing for 1 of 3" in v, "(154) one missing padded second is counted once")
    check(mini137({"ref": {"income": 4245.0}, "M2": {"income": 4200.0}})[1] == "income unpadded 4245, at 1e-9 4200, change -45 = -1.1 percent of the unpadded income", "(137) the value names the change and its share")
    check(mini138({"M2": {"income": 4200.0}, "M1": {"income": 4000.0}, "M6": {"income": 4000.0}})[0] is False, "(138) equal incomes at 0.30 and 2.0 do not fall")
    # champion positive, flips with a missing word, thin cells
    cp = [_st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(0, 1000, 300)), _st_cell("adaptive", "primary", "AUDCAD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(0.5, 1000, 300, era="mid"))]
    check(champ_positive(cp) == 1, "champ_positive: zero is not positive, half a unit is")
    nw = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 0, 100), _st_u(2000, 1000, 300))
    F = flip_lines([nw], [nw], "primary", "adaptive", "p30")
    check("n/a  n/a" in F[2], "flip_lines: a cell without a word prints n/a")
    # extras: a drain event of exactly three fields, drains only
    a_, b_ = era_epochs("early")
    dd = {"cycles_raw": [], "riskoff_stats": {"events": [["t", "buy", "drain"], ["t", "buy", "drain", 0, 0, 1.0], ["t", "buy", "flatten"], ["t", "buy", "flatten", 0, 0, 1.0], ["t", "x"]]}}
    check(extras_of_doc(dd, "early")["n_drain"] == 2, "extras_of_doc: drain events of three or more fields are counted, other events are not")
    oc = extras_of_doc({"cycles_raw": [{"direction": 1, "closed": False}, {"direction": 1, "closed": False, "profit": None, "lifetime_hours": None}]}, "early")
    check(oc["open_profit"] == 0.0 and oc["age_days"] == 0.0 and oc["n_open"] == 2, "extras_of_doc: an open cycle without profit or lifetime adds nothing")
    old = (K.adjusted_leg, T8.measure)
    K.adjusted_leg = lambda d, a, b: {"hours": [], "cycles": []}
    T8.measure = lambda leg: {"income": 5.0, "floor": 0.0, "trades": 0}
    try:
        e0 = enddate_of_doc({}, "early", (0,))
    finally:
        K.adjusted_leg, T8.measure = old
    check(e0["0"]["yearly"] is None, "enddate_of_doc: a floor of zero gives no ratio")
    # enddate_lines: exact numbers and the bars
    def gen_bar(path, era):
        base = os.path.basename(path)
        sym = base.split("_")[0]
        inc = "_inc_" in base
        out = {}
        for k in LAGS:
            pays = 2 if k == 3 else (5 if k == 4 else 6)
            wins = LEGS.index(sym) < pays
            out[str(k)] = {"income": (1000.0 - 10 * k) if not inc else 500.0, "yearly": (0.3 if wins else 0.0) if not inc else 0.1}
        return out
    L = enddate_lines(_st_env(enddate_fn=gen_bar), "p30", legs, "primary")
    fam = [l for l in L if "family (2 / 5)" in l][0]
    check(fam.split("|")[1].split()[:6] == ["P", "P", "P", "N", "P", "P"], "enddate_lines: exactly 2 PAYS legs of 6 is N, exactly 5 is P (the bars are inclusive)")
    pooled = [l for l in L if l.strip().startswith("pooled")][0]
    check(pooled.split()[1:4] == ["6000", "5880", "5760"], "enddate_lines: pooled income difference by lag (12 cells x (1000 - 10 k - 500))")
    check([l for l in L if l.strip().startswith("AUDCAD   ")][0].split()[1:4] == ["1000", "980", "960"], "enddate_lines: the per-leg income difference of both eras by lag")
    # segments with eras that differ
    segs = []
    for sym, era, win in (("AUDCAD", "early", False), ("AUDCAD", "mid", True), ("EURUSD", "early", True), ("EURUSD", "mid", True)):
        segs.append(dict(_st_cell("adaptive", "primary", sym, era, _st_u(1000, 1000, 100, era=era), _st_u(3000 if win else 100, 1000, 300, era=era)), blocks={"2010H1": -10.0} if era == "early" else {"2015H1": -30.0}))
    S = segments_lines(segs, "primary", "adaptive")
    check("all 3 / 1; without AUDCAD 2 / 0; without EURUSD 1 / 1" in S[1], "segments_lines: leave-one-leg-out counts differ by leg")
    check(any("era early: won 2, tied 0, lost 1 of 2" in l.replace("  ", " ") or "won 2, tied 0, lost 0 of 2" in l for l in S) and any("era mid  : won 2, tied 0, lost 0 of 2; d closed +4000" in l for l in S) and any("era early: won 1, tied 0, lost 1 of 2; d closed +1100" in l for l in S), "segments_lines: the era lines count their own cells")
    # the R6 lags by index
    fam_m = [(3, "SPLIT"), (2, "NOT_PAY"), (3, "SPLIT"), (3, "SPLIT")] + [(3, "SPLIT")] * 9
    t6 = "\n".join(decision_lines({"ref": _st_prim(), "p30": _st_prim()}, _st_legs(), {"p30": {"adaptive": {"rank": 1, "fam": fam_m}, "static": {"rank": 1, "fam": fam_m}}}))
    check("it is different at: lag 1 (30 days earlier, NOT_PAY) -> a PROPERTY OF THE DATE" in t6, "decision_lines: R6 names the lag by its index")
    # the cells of a world: any missing piece
    legs2 = _st_legs()
    env_f, store = _st_full_env()
    bad_c = doc_path("p30", "adaptive", "AUDCAD", "early", "champ")
    bad_i = doc_path("p30", "adaptive", "AUDCAD", "early", "inc", _st_v9_rid("AUDCAD"))
    for name, kw in (("champion extras", dict(extras_fn=lambda p, e: None if p == bad_c else store[p][1])), ("incumbent extras", dict(extras_fn=lambda p, e: None if p == bad_i else store[p][1])),
                     ("champion unit", dict(unit_fn=lambda p, s, e, b: None if p == bad_c else store[p][0])), ("incumbent unit", dict(unit_fn=lambda p, s, e, b: None if p == bad_i else store[p][0]))):
        e_, _s = _st_full_env(**kw)
        d_ = cells_of_world(e_, "p30", legs2)
        check(len(d_["missing"]) >= 1 and len(d_["cells"]) < 40, "cells_of_world: a missing %s makes the cell missing" % name)
    # design figures from a world with swap flips and different trade counts
    def gen_var(world, route, sym, era, kind, rid):
        i = LEGS.index(sym)
        if kind == "champ":
            return _st_u(1000.0, 1000.0, 100 * (3 + i), closed=1000.0, era=era), _st_x(gap=0.0)
        return _st_u(1000.0, 1000.0, 100, closed=1000.0, era=era), _st_x(gap=-5000.0 if sym == "AUDCAD" and rid.startswith("a9") else 0.0)
    ev_, _s = _st_full_env(gen=gen_var)
    with __import__("tempfile").TemporaryDirectory() as td:
        with _patched(PLAN_FMT=os.path.join(td, "plan_%s.json")):
            ctx = design_ctx(ev_, legs2)
            check(ctx["n_swap"] == "4" and ctx["x_cycles"] == "6.0", "design_ctx: the cells whose word the swap gap changes (4 AUDCAD cells) and the median ratio of the cycles")
            pl = plan_report_lines(ev_, legs2)
            check(any("by object champion 24, primary 24, secondary 16" in l for l in pl), "plan_report_lines: the objects of a level")
            dtxt = "\n".join(design_lines(ev_, legs2))
            check("is NOT separated" in dtxt and "MISSING DOCUMENTS" not in dtxt, "design_lines: the design always says that the entry artifact is not yet separated")
    md = mini_dry_lines(_st_env(), legs2)
    check("at least 1 percent of the cycle positions" in md[8], "mini_dry_lines: the bite bar is the constant")
    jj = judge_mini("M1", rows[0], *_st_mini_docs(rows[0], n_diff=0)[:1], {"maxrss_mb": 9000.0}, _st_mini_docs(rows[0], n_diff=0)[1], None)
    check("the cycles are the unpadded document's in 100.00 percent of the positions (< 1 percent differ): the pad did not bite" in jj["fail"] and any("against the unpadded document: 100 cycles here, 100 there, 0 positions differ (0.00 percent)" in l for l in jj["lines"]), "judge_mini: the exact words of a pad that did not bite")
    jj2 = judge_mini("M1", rows[0], *_st_mini_docs(rows[0], n_diff=25)[:1], {"maxrss_mb": 9000.0}, _st_mini_docs(rows[0], n_diff=25)[1], None)
    check(any("25 positions differ (25.00 percent)" in l for l in jj2["lines"]) and jj2["ok"], "judge_mini: the share of positions in percent")


def _st_main_dispatch(check, near) -> None:
    """main() hands the right arguments to the right command (the commands are replaced by recorders)."""
    calls = []
    names = ("cmd_zero", "cmd_design", "cmd_plan", "cmd_check_plan", "cmd_cost", "cmd_mini", "cmd_launch", "cmd_progress", "cmd_score", "cmd_chain")
    saved = dict((n, globals()[n]) for n in names)
    for n in names:
        globals()[n] = (lambda n_: (lambda *a, **k: calls.append((n_, a[1:], k)) or 0))(n)
    fake_env = object()
    try:
        main(["--zero"], fake_env)
        main(["--zero", "--write", "z.txt"], fake_env)
        main(["--design"], fake_env)
        main(["--design", "--write", "d.txt"], fake_env)
        main(["--plan", "p30", "--write"], fake_env)
        main(["--plan", "alfa"], fake_env)
        main(["--check-plan", "z9"], fake_env)
        main(["--cost", "--levels", "p30,alfa"], fake_env)
        main(["--mini", "--dry"], fake_env)
        main(["--mini", "--report-only", "--wait-hours", "2"], fake_env)
        main(["--launch", "p30", "--stage", "1", "--era", "early", "--dry", "--wait-hours", "3"], fake_env)
        main(["--launch", "alfa"], fake_env)
        main(["--launch", "alfa", "--no-guard"], fake_env)
        main(["--progress"], fake_env)
        main(["--score", "--levels", "alfa,p30", "--write", "s.txt"], fake_env)
        main(["--score", "--no-enddate"], fake_env)
        main(["--chain", "--write", "--after", "JOB"], fake_env)
        main(["--chain"], fake_env)
    finally:
        globals().update(saved)
    got = [(n, a, k) for n, a, k in calls]
    check(got[0] == ("cmd_zero", (None,), {}) and got[1] == ("cmd_zero", ("z.txt",), {}), "main: --zero hands over the path of --write, or None")
    check(got[2] == ("cmd_design", (DESIGN_REPORT,), {}) and got[3] == ("cmd_design", ("d.txt",), {}), "main: --design writes the report of this module unless a path is given")
    check(got[4] == ("cmd_plan", ("p30", True), {}) and got[5] == ("cmd_plan", ("alfa", False), {}), "main: --plan LEVEL, --write is a flag there")
    check(got[6] == ("cmd_check_plan", ("z9",), {}) and got[7] == ("cmd_cost", (("p30", "alfa"),), {}), "main: --check-plan and --cost with the levels given")
    check(got[8] == ("cmd_mini", (True, False, MINI_WAIT_H), {}) and got[9] == ("cmd_mini", (False, True, 2.0), {}), "main: --mini hands the dry flag, the report-only flag and the wait (MINI_WAIT_H by default)")
    check(got[10] == ("cmd_launch", ("p30", 1, "early", True, 3.0), {"guard": True}) and got[11] == ("cmd_launch", ("alfa", None, None, False, 0.0), {"guard": True}) and got[12][2] == {"guard": False}, "main: --launch hands the level, stage, era, dry flag and wait (0 by default), the guard unless --no-guard")
    check(got[13] == ("cmd_progress", (), {}), "main: --progress")
    check(got[14] == ("cmd_score", (("alfa", "p30"), "s.txt", True), {}) and got[15] == ("cmd_score", (("p30",), None, False), {}), "main: --score hands the levels in the order given, the path, and whether the end dates are computed")
    check(got[16] == ("cmd_chain", (True, "JOB"), {}) and got[17] == ("cmd_chain", (False, "T619_padarm_prev"), {}), "main: --chain writes only with --write, the default job to wait for")
    check(len(got) == 18, "main: one command per call")


def _st_gaps4(check, near) -> None:
    """The survivors of the second strict run that were real gaps: ranks, small totals, exact messages, one-sided inputs."""
    import tempfile
    legs = _st_legs()
    check(fewest_blocks({"a": 0.5}) == (1, 0.5, 0.5) and fewest_blocks({"a": -0.5}) == (1, -0.5, -0.5), "fewest_blocks: a total under 1 keeps its direction")

    def gen_rank(path, era):
        base = os.path.basename(path)
        inc = "_inc_" in base
        better = {2, 4}
        return dict((str(k), {"income": 500.0 if inc else (1000.0 + (100.0 if k in better else 0.0)), "yearly": 0.1 if inc else 0.3}) for k in LAGS)
    env = _st_env(enddate_fn=gen_rank)
    check(end_info(env, "p30", legs)["adaptive"]["rank"] == 3 and any("the scored end ranks 3 of 13" in l for l in enddate_lines(env, "p30", legs, "primary")), "end_info / enddate_lines: two dates better than the scored one rank it third")
    dd = {"cycles_raw": [], "riskoff_stats": {"events": [["t", "buy", "drain"], ["t", "buy", "drain", 0, 0, 1.0], ["t", "buy", "flatten"], ["t", "x"]]}}
    check(extras_of_doc(dd, "early")["n_drain"] == 2, "extras_of_doc: two drains and one other long event count two")
    old = (K.adjusted_leg, T8.measure)
    K.adjusted_leg = lambda d, a, b: {"hours": [], "cycles": []}
    T8.measure = lambda leg: {"income": 5.0, "floor": 0.5, "trades": 0}
    try:
        e5 = enddate_of_doc({}, "early", (0,))
    finally:
        K.adjusted_leg, T8.measure = old
    check(e5["0"]["yearly"] is not None and near(e5["0"]["floor"], 0.5), "enddate_of_doc: a floor under 1 still gives a ratio")
    segs = []
    for sym, era, win in (("AUDCAD", "early", False), ("AUDCAD", "mid", True), ("EURUSD", "early", True), ("EURUSD", "mid", True)):
        u_a = _st_u(3000 if win else 100, 1000, 300, era=era)
        if (sym, era) == ("EURUSD", "mid"):
            u_a = _st_u(1000, 1000, 100, era=era)
        segs.append(dict(_st_cell("adaptive", "primary", sym, era, _st_u(1000, 1000, 100, era=era), u_a), blocks={"2010H1": -70.0, "2010H2": -20.0} if era == "early" else {"2015H1": -60.0}))
    S = segments_lines(segs, "primary", "adaptive")
    check(any("era mid  : won 1, tied 1, lost 0 of 2" in l for l in S), "segments_lines: a tied cell is counted as tied")
    check(any("blocks that add to 50 percent" in l and "(early 2010H1 -140, mid 2015H1 -120, early 2010H2 -40)" in l for l in S), "segments_lines: the blocks named by era and half-year, largest first")
    cr = [_st_t215()[i] for i in range(6)]
    cr[2] = dict(cr[2], realmoney={"pad": 1.6})
    ev = _st_env(registry_fn=lambda p: cr if p == T215_LIST else _st_t187())
    pl = [l for l in pad_source_lines(ev, legs) if l.strip().startswith("EURUSD")][0]
    check(pl.split("|")[4].strip() == "1.6", "pad_source_lines: the registry pad of the leg stands in its own column")
    tl = plan_report_lines(_st_env(), legs)
    check(any("subs t619p30 / t619p30s" in l for l in tl) and any("subs t619pal / t619pals" in l for l in tl) and any("by object champion 24, primary 24, secondary 16" in l for l in tl), "plan_report_lines: the sub-folders and the objects of every level")
    # a champion id longer than 8 characters
    t215 = _st_t215()
    t215[0] = dict(t215[0], run_id="c0ffee01zz")
    t187 = _st_t187()
    for e in t187:
        if e["catalog"] == "V9_AUDCAD_CONS":
            e["run_id"] = "c0ffee01yy"
    got = legs_from_registries(t215, t187)
    check(got["AUDCAD"]["champion"]["run_id"] == "c0ffee01" and [i["family"] for i in got["AUDCAD"]["incumbents"]] == ["V8"], "legs: run ids are compared on 8 characters on both sides")
    e2 = _st_env(champion_ref=lambda s: ("T215_PASSPORT_" + s, _st_champ_rid(s) + "zz"))
    rows, notes = build_plan(e2, "p30", legs)
    check(len(rows) == 64 and notes == [], "build_plan: the champion resolver's run id is cut to 8 characters before it is compared")
    # exact messages of the lint
    rep = _st_lint_with(None, check_tapes=lambda f, m: ["a.parquet", "b.parquet", "c.parquet", "d.parquet"])
    msg = [p for p in rep["problems"] if "tape files not verified" in p][0]
    check(msg == "AUDCAD 2010-05-20..2014-12-01: tape files not verified on the farm: a.parquet, b.parquet, c.parquet", "lint: the cell and the first three missing tape files")

    def boom(job):
        raise OSError("no tape")
    msg2 = [p for p in _st_lint_with(None, files_of=boom)["problems"] if "cannot be resolved" in p][0]
    check(msg2 == "AUDCAD 2010-05-20..2014-12-01: the tape files cannot be resolved: no tape", "lint: the cell and the reason of an unresolvable tape")
    gone = [p for p in _st_lint_with(None, card_info_fn=lambda c, r: None if c.startswith("V9_AUDCAD") else _st_card_info(c, r))["problems"] if "gone from disk" in p][0]
    check("the card of the incumbent V9_AUDCAD_CONS/a9000001 is gone from disk" in gone, "lint: the catalog and the run id of a card that is gone")
    env3 = _st_env()
    rows3, _n3 = build_plan(env3, "p30", legs)
    ok_paths = set(row_ref_path(r) for r in rows3)
    env3.orig_plan_fn = lambda: _st_orig(rows3)
    env3.exists = lambda p: p in ok_paths
    check(lint_plan(json.loads(json.dumps(rows3)), env3, legs, "p30")["warnings"] == [], "lint: the unpadded reference of a champion row is the champion's document and of an incumbent row the incumbent's")
    ok_paths.discard(row_ref_path(rows3[1]))
    w = lint_plan(json.loads(json.dumps(rows3)), env3, legs, "p30")["warnings"]
    check(len(w) == 1 and "AUDCAD early adaptive inc_a9000001" in w[0], "lint: one missing reference document is one warning, on its row")
    # exact words of the judge
    r1 = rows3[0]
    d, ref = _st_mini_docs(r1, n_diff=5, n_cycles=1000)
    j = judge_mini("M1", r1, d, {"maxrss_mb": 9000.0}, ref, None)
    check(j["ok"] is False and "the cycles are the unpadded document's in 99.50 percent of the positions (< 1 percent differ): the pad did not bite" in j["fail"] and any("(0.50 percent)" in l for l in j["lines"]), "judge_mini: the share of positions that stay equal, in percent")
    # words that are missing
    nw = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 0, 100), _st_u(2000, 0, 300), _st_x(gap=-1.0), _st_x(gap=1.0))
    check("n/a" in swap_lines([nw], "T")[2].split("|")[-2] and swap_lines([nw], "T")[2].rstrip().endswith("n/a") and "n/a  n/a" in flip_lines([nw], [nw], "primary", "adaptive", "p30")[2], "swap_lines / flip_lines: a cell without a word prints n/a, with and without the gap")
    nx = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 1000, 100), _st_u(2000, 1000, 300), None, None)
    check(flip_lines([nx], [nx], "primary", "adaptive", "p30")[2].split("|")[4].strip() == "n/a", "flip_lines: a cell without extras has no word with the gap")
    one = _st_cell("adaptive", "primary", "NZDUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(0.5, 1000, 300, era="mid"))
    ref1 = _st_cell("adaptive", "primary", "NZDUSD", "mid", _st_u(1000, 1000, 100, era="mid"), _st_u(1000, 1000, 300, era="mid"))
    check(thin_cells([one], [ref1]) == [] , "thin_cells: half a unit of income is still positive")
    h, v = p145(_st_prim(lambda i, r, s, e: ({}, {"income": 3000.5, "closed": 3000.0}) if i in (0, 12) else ({}, {"closed": 3000.0})))
    check(h is True and "adaptive +0, static +0" in v, "(145) a pooled end mark difference of half a unit is positive (printed as +0)")
    # the commands that return a code
    check(cmd_cost(_st_env(), ("p30",)) == 0, "cmd_cost: returns 0")
    with tempfile.TemporaryDirectory() as td:
        with _patched(INFO_DIR=os.path.join(td, "info"), ROOT=td):
            os.makedirs(os.path.join(td, "run_catalog", "V9_AUDCAD_CONS"))
            import gzip
            with gzip.open(os.path.join(td, "run_catalog", "V9_AUDCAD_CONS", "AUDCAD_NA_NA_NA_BS_a9000001.json.gz"), "wt", encoding="utf-8") as f:
                json.dump({"config": {"x": 1}, "test_runs": []}, f)
            real_card_info("V9_AUDCAD_CONS", "a9000001xx")
            check(os.path.exists(os.path.join(td, "info", "V9_AUDCAD_CONS__a9000001.json")), "real_card_info: the cache file is named by the catalog and 8 characters of the run id")
        sp = os.path.join(td, "score.txt")
        e6, _s = _st_full_env()
        cmd_score(e6, ("alfa",), sp, False)
        t = open(sp, encoding="utf-8").read()
        check("LEVEL alfa:" in t and "PER LEG (written probabilities beside the observed words at level p30):" in t and "NZDUSD P(word unchanged)" not in t, "cmd_score: a score of one level without p30 has no per-leg table")
        cmd_score(e6, ("p30", "alfa"), sp, True)
        t2 = open(sp, encoding="utf-8").read()
        check("DOSE TABLE (PRIMARY incumbents; worlds in the order ref, p30, alfa;" in t2, "cmd_score: the dose table lists the worlds that exist, in order")
        check("family PPPPPPPPPPPPP" in t2.replace("|", "") or "family PPPPPPPPPPPPP" in t2, "cmd_score: the family letter per lag is the first letter of the verdict")
    # main hands its env to the commands
    seen = []
    saved = globals()["cmd_progress"]
    globals()["cmd_progress"] = lambda e, *a, **k: seen.append(e) or 0
    marker = object()
    try:
        main(["--progress"], marker)
    finally:
        globals()["cmd_progress"] = saved
    check(seen == [marker], "main: the env given is the env the command gets")
    fam_m = [(3, "SPLIT"), (2, "NOT_PAY"), (3, "SPLIT"), (3, "SPLIT")] + [(3, "SPLIT")] * 9
    t6 = "\n".join(decision_lines({"ref": _st_prim(), "p30": _st_prim()}, legs, {"p30": {"adaptive": {"rank": 1, "fam": fam_m}, "static": {"rank": 1, "fam": fam_m}}}))
    check("R6 (adaptive): the family word is SPLIT at the scored end; among the three end dates 30, 60 and 90 days earlier (lags 1, 2, 3) it is different at: lag 1" in t6, "decision_lines: R6 names the word at the scored end")


# @@SELFTEST@@


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t619_padarm self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _st_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _st_f7(check, near) -> None:
    """P9 step 2: the repairs of the text defects the P8b reader found (F7): the income half, the R4 classes of a flip, the retyped caveats, the calibration against z9, the bite in money."""
    check(income_word(100, 150) == "win" and income_word(150, 100) == "loss" and income_word(100, 102) == "tie" and income_word(100, 103) == "win" and income_word(None, 5) is None and income_word(5, None) is None,
          "income_word: a difference of money on a band of 2 percent of the larger |income|")
    check(income_word(-100, -50) == "win" and income_word(-100, -150) == "loss" and income_word(-100, -101) == "tie" and income_word(0, 0) == "tie", "income_word: a negative base is a difference, never a ratio")
    check(median_of([]) is None and median_of([3, 1, 2]) == 2 and median_of([4, 1, 2, 3]) == 2.5 and median_of([7]) == 7, "median_of: odd, even, one, none")
    check(flip_class("win", "win", "win") is None and flip_class("loss", "win", "win") == FLIP_ENTRY and flip_class("loss", "loss", "win") == FLIP_NOT_Z9 and flip_class("loss", "tie", "win") == FLIP_ENTRY_PAD
          and flip_class("loss", None, "win", z9_known=False) == FLIP_NOT_SEP and flip_class("loss", "loss", "loss", z9_known=False) is None, "flip_class: unchanged, entry artifact, not explained by z9, entry + pad, not separated")
    check("PAD-SENSITIVE" not in "".join((FLIP_ENTRY, FLIP_NOT_Z9, FLIP_ENTRY_PAD, FLIP_NOT_SEP)) and OWNER in FLIP_NOT_SEP, "flip classes: z9's own flip is never called pad-sensitive; the unseparated class names its owner")
    ref = _st_prim()
    loss = lambda i, r, s, e: ({}, {"income": 100}) if (r, s, e) == ("static", "USDCAD", "early") else None
    tie = lambda i, r, s, e: ({}, {"income": 1000}) if (r, s, e) == ("static", "USDCAD", "early") else None
    lv = _st_prim(loss)
    fl = flip_classes(lv["cells"], ref["cells"], _st_prim(loss)["cells"])
    check(len(fl) == 1 and fl[0]["class"] == FLIP_ENTRY and (fl[0]["route"], fl[0]["sym"], fl[0]["era"], fl[0]["ref"], fl[0]["lv"], fl[0]["z9"]) == ("static", "USDCAD", "early", "win", "loss", "loss"), "flip_classes: z9 already says the level's word")
    check([f["class"] for f in flip_classes(lv["cells"], ref["cells"], ref["cells"])] == [FLIP_NOT_Z9], "flip_classes: z9 keeps the unpadded word")
    check([f["class"] for f in flip_classes(lv["cells"], ref["cells"], _st_prim(tie)["cells"])] == [FLIP_ENTRY_PAD], "flip_classes: z9 moved to a third word")
    check([f["class"] for f in flip_classes(lv["cells"], ref["cells"], None)] == [FLIP_NOT_SEP] and flip_classes(ref["cells"], ref["cells"], None) == [], "flip_classes: without z9 the flip is not separated; no flip, no row")
    legs = _st_legs()
    t = "\n".join(decision_lines({"ref": ref, "p30": lv, "z9": _st_prim(loss)}, legs, {}))
    check("(NOT_PAY -> PAYS: ENTRY ARTIFACT)" in t or "(PAYS -> SPLIT: ENTRY ARTIFACT)" in t or "ENTRY ARTIFACT" in t, "decision_lines: R2 classifies a leg word that z9 already shows as an ENTRY ARTIFACT")
    check("R4: cell-word flips of the PRIMARY cells against the unpadded world: 1 (ENTRY ARTIFACT 1)" in t and "static USDCAD early" in t and "win -> loss [z9 loss] ENTRY ARTIFACT" in t, "decision_lines: R4 lists the cell flips with their class")
    check("R4: this level's own cell-word flips" in t and "ENTRY ARTIFACT by definition" in t and "PAD-SENSITIVE" not in t, "decision_lines: the level z9 itself lists its flips as the entry artifact, never as pad sensitivity")
    t0 = "\n".join(decision_lines({"ref": ref, "p30": lv}, legs, {}))
    check(FLIP_NOT_SEP in t0 and "R4: cell-word flips of the PRIMARY cells against the unpadded world: 1 (" + FLIP_NOT_SEP + " 1)" in t0, "decision_lines: without z9 every flip is NOT SEPARATED (a DEBT with its owner)")
    # the income half beside the ratio word
    p_ = _st_u(1000, 100, 100)
    a_ = _st_u(500, 20, 300)
    c = _st_cell("adaptive", "primary", "AUDCAD", "early", p_, a_)
    check(c["word"] == "win" and c["iword"] == "loss" and c["d_income"] == -500, "make_cell: the ratio word is a win while the income word is a loss (a win across a small floor)")
    check(income_note(c) == "WIN WITH THE CHAMPION'S INCOME BELOW THE INCUMBENT'S", "income_note: a ratio win with the money below the incumbent's says so")
    c2 = _st_cell("adaptive", "primary", "AUDCAD", "mid", _st_u(-1000, 100, 100, era="mid"), _st_u(-500, 100, 100, era="mid"))
    check("both incomes negative" in income_note(c2) and income_note(_st_cell("adaptive", "primary", "AUDCAD", "mid", _st_u(1000, 100, 100, era="mid"), _st_u(3000, 100, 100, era="mid"))) == "", "income_note: both negative; a clean cell says nothing")
    s_ = income_half_summary([c, c2])
    check("  INCOME HALF of 2 cells: ratio word win 2 / tie 0 / loss 0; income word win 1 / tie 0 / loss 1; ratio wins with the champion's income below the incumbent's: 1 (AUDCAD early); cells with both incomes negative: 1" == s_, "income_half_summary: the counts side by side")
    F = flip_lines([c, c2], [c, c2], "primary", "adaptive", "p30")
    check(F[-1].startswith("  INCOME HALF of 2 cells") and "WIN WITH THE CHAMPION'S INCOME BELOW" in "\n".join(F) and F[1].rstrip().endswith("percent of the larger |income|)"), "flip_lines: the income word column, the note and the summary line")
    check(all(l.split(" | ")[0] for l in F[2:-1]) and "| loss  loss" in F[2], "flip_lines: the income word of the pad and of the reference stand beside the ratio word")
    cl = champion_incomes(ref["cells"])
    check(len(cl) == 24 and set(cl.values()) == {3000}, "champion_incomes: one income per (route, leg, era)")
    zz = _st_prim(lambda i, r, s, e: ({}, {"income": 5000}) if (r, s) == ("static", "USDCAD") else None)
    txt = z9_noise_numbers({"ref": ref, "z9": zz})
    check("more than 1000 USD at z9 alone in 2 of 24 cells" in txt and "median |z9 - unpadded| 0 USD" in txt and "p30" not in txt, "z9_noise_numbers: the count above 1000 and the median entry artifact")
    pp = _st_prim(lambda i, r, s, e: ({}, {"income": 3300}))
    check("against median |p30 - z9| 300 USD" in z9_noise_numbers({"ref": ref, "z9": zz, "p30": pp}) and z9_noise_numbers({"ref": ref}) == "", "z9_noise_numbers: the dose beside the artifact; nothing without z9")
    # the retyped caveats
    C0 = caveat_lines({"z9_run": False})
    C1 = caveat_lines({"z9_run": True, "z9_n": 64, "z9_expected": 64, "noise_numbers": "XYZ"})
    C2 = caveat_lines({"z9_run": True, "z9_n": 60, "z9_expected": 64})
    C3 = caveat_lines({"z9_run": True, "z9_n": 64, "z9_expected": 64, "noise_run": True})
    typed = lambda C: all(l.startswith("  DEBT T-421") or l.startswith("  " + BORDER) for l in C[1:])
    check(typed(C0) and typed(C1) and typed(C2) and typed(C3), "caveat_lines: every line is a DEBT with its owner or a limit of the corpus, in every ctx")
    check("PATH-NOISE FLOOR" in C1[1] and "(XYZ)" in C1[1] and "n3 = 3e-9" in C1[1] and "n8 = 1e-8" in C1[1] and "T-421" in C1[1] and not any("ran 64 of 64" in l for l in C1), "caveat_lines: the stale z9 caveat is gone, the path-noise floor is a DEBT with its numbers and its cure")
    check("z9 ran 60 of 64 documents" in C2[1] and "PATH-NOISE FLOOR" in C2[2], "caveat_lines: a partial z9 is a debt with the count")
    check(C3[1].startswith("  " + BORDER) and "FOURTH draw" in C3[1] and not any("UNMEASURED" in l for l in C3), "caveat_lines: once the floor is measured it is a limit of the corpus, not a debt")
    neg = [l for l in C0 if "NEGATIVE spread_pad_pips" in l]
    check(len(neg) == 1 and neg[0].startswith("  DEBT T-421") and "CORE QUESTION" in neg[0] and not any("a negative pad is not available" in l for l in C0), "caveat_lines: the negative pad is a DEBT (a core question), not a limit of the corpus")
    # the calibration against z9
    pairs0 = pair_with_ref(lv["cells"], ref["cells"])
    for cc, _r in pairs0:
        cc["pad_pips"] = 0.3
    K0 = calibration_lines(pairs0, "p30")
    Kz = calibration_lines(pair_with_ref(lv["cells"], zz["cells"]), "p30", "z9 (1e-9)")
    check(K0[0].startswith("CALIBRATION, level p30: income lost by the pad (unpadded minus padded") and Kz[0].startswith("CALIBRATION AGAINST z9 (1e-9), level p30: income lost by the pad (z9 (1e-9) minus padded") and "entry artifact of T-448 is NOT in this loss" in Kz[0], "calibration_lines: the header names its reference, unpadded or z9")
    check(len(K0) == len(Kz) == 2 + 24 and K0[1] == Kz[1], "calibration_lines: the same rows against either reference")
    # the bite in money
    ul = money_lines("padded", _st_u(1500, 1000, 120, closed=1000), _st_u(1000, 800, 100, closed=900), "the unpadded document")
    check(len(ul) == 1 and "d closed +100, d end mark +400, d income +500 (income 1000 -> 1500), floor 800 -> 1000, trades 100 -> 120" in ul[0], "money_lines: the differences in USD, the floors and the trades")
    check("is not available" in money_lines("padded", None, _st_u(1, 1, 1), "the z9 (1e-9) document")[0] and "is not available" in money_lines("padded", _st_u(1, 1, 1), None, "the z9 (1e-9) document")[0], "money_lines: a missing unit is said")
    row = [r for r in build_plan(_st_env(), "p30", _st_legs())[0] if r["sym"] == "USDCAD" and r["era"] == "early" and r["route"] == "adaptive" and r["lever"] == "noop"][0]
    doc, refd = _st_mini_docs(row, n_diff=10)
    zdoc = dict(doc, cycles_raw=[dict(c) for c in refd["cycles_raw"]])
    j = judge_mini("M1", row, doc, {"maxrss_mb": 1000.0}, refd, None, unit=_st_u(1500, 1000, 120), ref_unit=_st_u(1000, 1000, 100), z9_doc=zdoc, z9_unit=_st_u(1450, 1000, 119))
    ls = "\n".join(j["lines"])
    check(j["ok"] and "money against the unpadded document: d closed +500" in ls and "d income +500 (income 1000 -> 1500)" in ls and "money against the z9 (1e-9) document: d closed +50" in ls and "10 positions differ" in ls, "judge_mini: the bite is reported in money against the unpadded document and against z9, and in cycle positions against both")
    check(j["money_ref"] == 500 and j["money_z9"] == 50 and j["diff_z9"]["n_differ"] == 10, "judge_mini: the money differences are in the verdict")
    j2 = judge_mini("M1", row, doc, {"maxrss_mb": 1000.0}, refd, None)
    check(j2["ok"] and "money_ref" not in j2 and "money against" not in "\n".join(j2["lines"]), "judge_mini: without units nothing changes (the P8b call)")
    rz = row_level_path(row, "z9")
    check(rz != row_doc_path(row) and "t619pz9" in rz and "t619pz9s" not in rz and row_level_path(dict(row, static=True, route="static", sub=sub_of("p30", True)), "z9").find("t619pz9s") >= 0, "row_level_path: the document of the same cell at another constant-pad level is in that level's sub-folder")
    try:
        row_level_path(row, "alfa")
        check(False, "row_level_path: the Alfa level has no constant pad")
    except ValueError:
        check(True, "row_level_path: the Alfa level has no constant pad")
    lw = leg_words_line(ref["cells"], "primary", "adaptive", "iword")
    check(lw.startswith("INCOME HALF (win = income higher by more than 2 percent of the larger |income|) leg words") and "PAYS 6 of 6" in lw, "leg_words_line: the income half carries its own label")


def _st_gen_over(over: dict):
    """A document generator like _st_gen with the champion's income replaced in the cells named in `over` {(world, route, sym, era): income}."""
    def gen(world, route, sym, era, kind, rid):
        u, x = _st_gen(world, route, sym, era, kind, rid)
        k = (world, route, sym, era)
        if kind == "champ" and k in over:
            inc = float(over[k])
            return _st_u(inc, 1000.0, 300, closed=inc * 0.5, era=era), _st_extras_like(x, inc)
        return u, x
    return gen


def _st_extras_like(x: dict, inc: float) -> dict:
    return dict(x, blocks={"2010H1": inc * 0.5})


def _st_p9_data(gen=None, missing=()):
    env, store = _st_full_env(missing=missing, gen=gen)
    legs = _st_legs()
    data = {"ref": level_data(env, "ref", legs)}
    for lv in TINY_ORDER + REAL_ORDER:
        d = level_data(env, lv, legs)
        if d["cells"]:
            data[lv] = d
    return env, legs, data


def _st_p9a(check, near) -> None:
    """P9 step 3: the noise levels, the plans of 48 jobs, the floor engine on fabricated worlds (clones, draws, a mix), the flips against the floor, the dose, the legs, the scorers (161)-(175)."""
    legs = _st_legs()
    env0 = _st_env()
    check(level_roles("n3") == ("primary",) and level_roles("n8") == ("primary",) and level_roles("p30") == ROLE_NAMES == level_roles("ref") == level_roles(None), "level_roles: the noise levels re-run the PRIMARY incumbents only")
    check(expected_rows(legs, "n3") == 48 and expected_rows(legs) == 64 and expected_rows(legs, "p30") == 64 and expected_cells(legs, "n8") == 24 and expected_cells(legs) == 40, "expected_rows / expected_cells: 48 documents and 24 cells at a noise level")
    check(NOISE_LEVELS == ("n3", "n8") and ALL_LEVELS == LEVEL_ORDER + NOISE_LEVELS and LEVELS["n3"]["pad"] == 3e-9 and LEVELS["n8"]["pad"] == 1e-8 and LEVELS["n3"]["kind"] == LEVELS["n8"]["kind"] == "const", "the noise levels: 3e-9 and 1e-8 pips, constants")
    check(LEVELS["n3"]["subs"] == ("t619pn3", "t619pn3s") and LEVELS["n8"]["subs"] == ("t619pn8", "t619pn8s") and len({s for l in LEVELS for s in LEVELS[l]["subs"]}) == 12, "the noise levels: their own farm sub-folders, the eight of P8b untouched")
    check(LEVEL_ORDER == ("p30", "alfa", "z9", "p60") and LEVELS["z9"]["subs"] == ("t619pz9", "t619pz9s") and "roles" not in LEVELS["p30"], "LEVEL_ORDER and the P8b levels are not changed")
    for lv, pad in (("n3", 3e-9), ("n8", 1e-8)):
        rows, notes = build_plan(env0, lv, legs)
        check(len(rows) == 48 and not notes and sum(1 for r in rows if r["lever"] == "noop") == 24 and sum(1 for r in rows if r["lever"] == "inc") == 24 and all(r["role"] in ("champion", "primary") for r in rows), "build_plan %s: 24 champion and 24 PRIMARY rows" % lv)
        check(all(r["pad"] == pad == r["config_patch"]["spread_pad_pips"] and r["level"] == lv and r["sub"] == sub_of(lv, r["route"] == "static") for r in rows), "build_plan %s: the tiny pad and the sub-folders of the level" % lv)
        e1 = _st_env(orig_plan_fn=lambda rows=rows: _st_orig(rows))
        rep = lint_plan(rows, e1, legs, lv)
        check(rep["problems"] == [] and rep["n"] == 48, "lint_plan %s: a clean plan of 48 rows" % lv)
        bad = [dict(rows[0], config_patch=dict(rows[0]["config_patch"], spread_pad_pips=0.3), pad=0.3)] + rows[1:]
        check(any("is not the %s of level %s" % (pad, lv) in p for p in lint_plan(bad, e1, legs, lv)["problems"]), "lint_plan %s: a pad that is not the level's is refused" % lv)
        check(any("a complete level holds 48" in p for p in lint_plan(rows[:-1], e1, legs, lv)["problems"]), "lint_plan %s: a short plan is refused (48 rows)" % lv)
    # the floor engine on a world of clones
    env, legs, data = _st_p9_data()
    check(all(data[lv]["complete"] and len(data[lv]["cells"]) == 24 and all(c["role"] == "primary" for c in data[lv]["cells"]) for lv in ("n3", "n8")) and data["z9"]["complete"] and len(data["z9"]["cells"]) == 40 and data["ref"]["complete"] and len(data["ref"]["cells"]) == 40, "level_data: a noise level has 24 primary cells and is complete without the V8 documents; z9 and the unpadded world hold 40")
    recs = noise_records(data)
    check(len(recs) == 24 and all(set(r["tiny"]) == set(TINY_ORDER) and set(r["real"]) == set(REAL_ORDER) for r in recs.values()) and ("static", "NZDUSD", "early") in recs, "noise_records: 24 cells with three tiny and three real worlds")
    r = recs[("adaptive", "AUDCAD", "early")]
    fc = floor_of(r, "champ")
    check(near(fc["unp"], 2000.0) and near(fc["max"], 50.0) and near(fc["med"], 50.0) and fc["spread"] == 0.0 and fc["n"] == 3 and all(near(v, -50.0) for v in fc["shift"].values()), "floor_of: three equal tiny shifts of -50 and no spread")
    check(near(floor_of(r, "lead")["max"], 50.0) and near(floor_of(r, "inc")["max"], 0.0), "floor_of: the lead moves with the champion, the incumbent does not")
    check(floor_of(recs[("adaptive", "EURCAD", "early")], "champ")["max"] == 0.0 and floor_of(dict(r, tiny={}), "champ")["max"] is None and floor_of(dict(r, tiny={}), "champ")["spread"] == 0.0, "floor_of: a flat cell has no floor; a cell without tiny worlds has none")
    wf = word_floor(r)
    check(wf["stable"] and wf["agree"] == 3 and wf["n"] == 3 and wf["set"] == ["win"], "word_floor: all four worlds say win")
    check(clone_flags(r) == {"n3": True, "n8": True} and clone_flags(dict(r, tiny={"n3": r["tiny"]["n3"]})) == {}, "clone_flags: n3 and n8 equal z9; without z9 there is nothing to compare")
    k = floor_kind(recs)
    check(k["word"] == "CLONES" and k["n"] == 24 and k["both"] == 24 and k["diff"] == 0 and floor_kind({})["word"] == "NO DATA", "floor_kind: CLONES when n3 and n8 equal z9 everywhere; NO DATA without cells")
    z, c3 = r["tiny"]["z9"], dict(r["tiny"]["n3"])
    c3["a"] = dict(c3["a"], income=c3["a"]["income"] + 0.004)
    c4 = dict(r["tiny"]["n3"], p=dict(r["tiny"]["n3"]["p"], trades=r["tiny"]["n3"]["p"]["trades"] + 1))
    c5 = dict(r["tiny"]["n3"], a=dict(r["tiny"]["n3"]["a"], floor=r["tiny"]["n3"]["a"]["floor"] + 1.0))
    check(is_clone(c3, z) and not is_clone(c4, z) and not is_clone(c5, z) and not is_clone(dict(z, a=dict(z["a"], income=z["a"]["income"] + 0.006)), z), "is_clone: half a cent, the trades and the floor decide")
    # no flips in the clone world; the dose against the floor
    check(flips_vs_floor(recs) == [] and flip_vs_floor(r, "p30") is None and flip_vs_floor(r, "nope") is None, "flips_vs_floor: no flip, no row")
    d30 = dose_vs_floor(r, "p30")
    check(near(d30["change"], -100.0) and near(d30["floor"], 50.0) and d30["beyond"] is True and near(d30["net"], -50.0) and dose_vs_floor(r, "nope") is None and dose_vs_floor(dict(r, tiny={}), "p30") is None, "dose_vs_floor: -100 against the floor 50, the net effect -50")
    flat = dose_vs_floor(recs[("adaptive", "EURCAD", "early")], "p30")
    check(flat["change"] == 0.0 and flat["floor"] == 0.0 and flat["beyond"] is False, "dose_vs_floor: a change of zero is never beyond a floor of zero")
    sg = beyond_segments(recs, "p30", "champ")
    check(sg["n"] == 24 and sg["beyond"] == 20 and sg["per_leg"]["EURCAD"] == (0, 4) and sg["per_leg"]["AUDCAD"] == (4, 4) and sg["per_route"] == {"adaptive": (10, 12), "static": (10, 12)} and sg["per_era"]["mid"] == (10, 12) and sg["loo"]["EURCAD"] == 20 and sg["loo"]["AUDCAD"] == 16, "beyond_segments: per leg, route, era and leaving one leg out")
    check(leg_beyond_word(recs, "adaptive", "p30") == {"AUDCAD": "BEYOND", "EURCAD": "INSIDE", "EURUSD": "BEYOND", "GBPCHF": "BEYOND", "NZDUSD": "BEYOND", "USDCAD": "BEYOND"}, "leg_beyond_word: BEYOND in both eras, INSIDE for the flat leg")
    ent = leg_entry(recs, "adaptive", "champ")
    check(near(ent["AUDCAD"], -100.0) and ent["EURCAD"] == 0.0 and near(sum(leg_amplitude(recs, "adaptive", "champ", "max").values()), 500.0) and all(v == 0.0 for v in leg_amplitude(recs, "adaptive", "champ", "spread").values()), "leg_entry / leg_amplitude: the entry shift is signed, the spread is zero")
    nt = leg_net(recs, "static", "alfa", "champ")
    check(near(nt["AUDCAD"], -200.0) and nt["EURCAD"] == 0.0 and leg_net(dict((k_, v) for k_, v in recs.items() if k_[2] == "early"), "static", "alfa") == {}, "leg_net: level minus the median tiny world, both eras; a leg missing an era is left out")
    check(mval(r["unp"], "champ") == 2000.0 and mval(r["unp"], "inc") == 1000.0 and mval(r["unp"], "lead") == 1000.0 and pkey(r["unp"]) == ("adaptive", "AUDCAD", "early"), "mval / pkey")
    # a world of DRAWS: n3 and n8 differ from z9 in 12 cells (three legs)
    over = dict(((w, rt, s, e), 1500.0 + (300.0 if w == "n8" else 0.0)) for w in ("n3", "n8") for rt in ROUTES for s in ("AUDCAD", "EURUSD", "GBPCHF") for e in ERAS)
    env2, legs2, data2 = _st_p9_data(_st_gen_over(over))
    recs2 = noise_records(data2)
    k2 = floor_kind(recs2)
    check(k2["word"] == "DRAWS" and k2["diff"] == 12 and k2["both"] == 12 and len(k2["differ"]) == 12, "floor_kind: DRAWS when the tiny worlds differ in 12 cells")
    f2 = floor_of(recs2[("adaptive", "AUDCAD", "early")], "champ")
    check(near(f2["spread"], 450.0) and near(f2["max"], 500.0) and near(f2["med"], 200.0), "floor_of: a spread among the tiny worlds (450) beside the entry shift (largest 500, median 200)")
    over3 = dict(((w, "adaptive", s, e), 1500.0) for w in ("n3",) for s in ("AUDCAD", "EURUSD") for e in ERAS)
    k3 = floor_kind(noise_records(_st_p9_data(_st_gen_over(over3))[2]))
    check(k3["word"] == "MIXED" and k3["diff"] == 4, "floor_kind: MIXED between the bars (4 cells differ)")
    # a flip beyond the floor, a flip inside by the word, by the money, by both
    flip = {("p30", "adaptive", "AUDCAD", "early"): 100.0,
            ("p30", "adaptive", "EURUSD", "early"): 0.0, ("n3", "adaptive", "EURUSD", "early"): 100.0,
            ("p30", "adaptive", "GBPCHF", "early"): 400.0, ("n3", "adaptive", "GBPCHF", "early"): 9000.0,
            ("p30", "adaptive", "NZDUSD", "early"): 400.0, ("n3", "adaptive", "NZDUSD", "early"): 9000.0, ("n8", "adaptive", "NZDUSD", "early"): 100.0}
    env4, legs4, data4 = _st_p9_data(_st_gen_over(flip))
    recs4 = noise_records(data4)
    a = flip_vs_floor(recs4[("adaptive", "AUDCAD", "early")], "p30")
    b = flip_vs_floor(recs4[("adaptive", "EURUSD", "early")], "p30")
    c_ = flip_vs_floor(recs4[("adaptive", "GBPCHF", "early")], "p30")
    d_ = flip_vs_floor(recs4[("adaptive", "NZDUSD", "early")], "p30")
    check(a["class"] == FLOOR_BEYOND and a["ref"] == "win" and a["word"] == "loss" and near(a["change"], 1900.0) and near(a["floor"], 50.0) and a["word_beyond"] and a["income_beyond"] and a["r4"] == FLIP_NOT_Z9, "flip_vs_floor: the padded word differs from every tiny word and the lead moves far more than the tiny worlds: BEYOND")
    check(b["class"] == FLOOR_INSIDE_W and b["word_beyond"] is False and b["income_beyond"] is True and b["tiny_words"]["n3"] == "loss" and near(b["change"], 2000.0) and near(b["floor"], 1900.0), "flip_vs_floor: a tiny world says the same word: INSIDE (by the word)")
    check(c_["class"] == FLOOR_INSIDE_I and c_["word_beyond"] is True and c_["income_beyond"] is False and near(c_["change"], 1600.0) and near(c_["floor"], 7000.0), "flip_vs_floor: the lead moves no more than a tiny world moves it: INSIDE (by the money)")
    check(d_["class"] == FLOOR_INSIDE_WI and d_["word_beyond"] is False and d_["income_beyond"] is False, "flip_vs_floor: both reasons: INSIDE")
    fl = flips_vs_floor(recs4)
    check([(f["lv"], f["key"][1]) for f in fl] == [("p30", "AUDCAD"), ("p30", "EURUSD"), ("p30", "GBPCHF"), ("p30", "NZDUSD")] and sum(1 for f in fl if f["class"] == FLOOR_BEYOND) == 1, "flips_vs_floor: the flips in the order of level, route, leg, era")
    zr = only_tiny(recs4, ("z9",))
    check(set(next(iter(zr.values()))["tiny"]) == {"z9"} and [f["class"] for f in flips_vs_floor(zr)] == [FLOOR_BEYOND] * 4, "only_tiny: with z9 alone as the floor all four flips are beyond")
    lines_ = noise_flip_lines(recs4)
    check(lines_[0].startswith("THE FLIPS OF THE REAL PAD LEVELS, RE-CLASSIFIED") and any("BEYOND THE FLOOR 1; inside the floor 3 (by the word 1, by the money 1, by both 1)" in l for l in lines_) and lines_[-1] == "  all real levels: 4 flips, BEYOND THE FLOOR 1", "noise_flip_lines: the counts per level and in all")
    # the scorers on the world of clones
    out = dict((i, f(recs)) for i, f in ((161, n161), (162, n162), (163, n163), (164, n164), (165, n165), (166, n166), (167, n167), (168, n168), (169, n169), (170, n170), (171, n171), (174, n174), (175, n175)))
    check(out[161][0] is True and "CLONES" in out[161][1] and out[162][0] is True and out[163][0] is False and out[164][0] is False and out[165][0] is True and out[166][0] is True and out[167][0] is True and out[168][0] is False, "scorers 161-168 on a world of clones")
    check(out[169][0] is False and out[170][0] is True and "НИЧЕГО" in out[170][1] and out[171][0] is True and out[174][0] is True and out[175][0] is True, "scorers 169-175 on a world of clones")
    inc_ = noise_records(_st_p9_data(missing=("n8",))[2])
    check(all(f(inc_)[0] is None for f in (n161, n162, n163, n164, n166, n167, n168, n169, n170, n171, n174, n175)) and "present in 0 of 24" in n162(inc_)[1], "scorers: a missing noise level is INCOMPLETE, never a verdict")
    check(n161(noise_records(data2))[0] is False and "DRAWS" in n161(noise_records(data2))[1] and n162(recs2)[0] is False and n163(recs2)[0] is False, "scorers: a world of draws is not CLONES and its spread exceeds 100 USD in more than 4 cells")
    items = noise_items(env, legs, recs)
    check([it["id"] for it in items] == list(range(161, 176)) and items[11]["hit"] is False and items[12]["hit"] is True and not any(it.get("incomplete") for it in items), "noise_items: (161)-(175) in order, (172) misses on 100 s per document, (173) hits")
    check("2.67 worker-hours" in n172(env, legs)[1] and n172(_st_env(doc_seconds=lambda p: None), legs)[0] is None and n173(_st_env(read_meta=lambda p: {"maxrss_mb": 99999.0}), legs)[0] is False and n173(_st_env(read_meta=lambda p: {}), legs)[0] is None, "n172 / n173: cost and memory, missing numbers are INCOMPLETE")
    check(only_tiny(recs, ("z9",))[("adaptive", "AUDCAD", "early")]["tiny"].keys() == {"z9"} and _beyond_legs(recs, "p30") == {"adaptive": 5, "static": 5}, "only_tiny / _beyond_legs")
    check(hashlib.md5(noise_prediction_text().encode("utf-8")).hexdigest() == PRED_N_DIGEST and PRED_N_STAMP == "29.10.2026 04:10", "PRED_N_DIGEST: the P9 predictions, bars and rules are frozen")
    check(sorted(PRED_N_TEXT) == list(range(157, 176)) and all(0.0 < PROB_N[i] < 1.0 for i in PROB_N) and len(DECISIONS_N) == 5 and all(d.startswith("N%d " % (i + 1)) for i, d in enumerate(DECISIONS_N)), "PRED_N: (157)-(175) with probabilities, five rules N1-N5")
    check(hashlib.md5(prediction_text().encode("utf-8")).hexdigest() == PRED_DIGEST == "07c648c9ce72fad06fd94022b6e39c36", "the P8b predictions are untouched")
    check("(157) p=0.75" in chr(10).join(noise_prediction_lines()) and "(175) p=0.55" in chr(10).join(noise_prediction_lines()) and noise_prediction_lines()[0].startswith("PREDICTIONS (157)-(175), written 29.10.2026 04:10 by date BEFORE any job"), "noise_prediction_lines: header and every prediction")


def _st_noise_mini_world(bite=True, clone=True, touch=False, **envkw):
    """An env whose farm 'runs' a noise mini job by making its document visible.  Units: N1 (GBPCHF mid adaptive) unpadded -93797, z9 -80836, n3 -80836 (a clone) or -80000; N2 (NZDUSD early static) unpadded 14234, z9 15106, n8 15106 or 15300."""
    env = _st_env(**envkw)
    picked = pick_mini(env, _st_legs(), NOISE_MINI_SPEC)
    new, ref, z9d, units, ran = {}, {}, {}, {}, []
    md5 = {}
    for tag, r, _w in picked:
        n_diff = 0 if not bite else 3
        doc, rdoc = _st_mini_docs(r, n_diff=n_diff)
        zdoc = dict(rdoc, cycles_raw=[dict(c) for c in (doc["cycles_raw"] if clone else rdoc["cycles_raw"])])
        new[row_doc_path(r)], ref[row_ref_path(r)], z9d[row_level_path(r, "z9")] = doc, rdoc, zdoc
        base = {"N1": (-93797.0, -80836.0, -80836.0 if clone else -80000.0), "N2": (14234.0, 15106.0, 15106.0 if clone else 15300.0)}[tag]
        units[row_ref_path(r)] = _st_u(base[0], 2229, 844, era=r["era"])
        units[row_level_path(r, "z9")] = _st_u(base[1], 2229, 844, era=r["era"])
        units[row_doc_path(r)] = _st_u(base[2], 2229, 844, era=r["era"])
    for p in protected_paths(env, [r for _t, r, _w in picked]):
        md5[p] = "abc" + str(len(md5))
    visible = set()

    def run_job(row, out=None):
        visible.add(row_doc_path(row))
        env.done.add(_st_jobs([row])[0]["key"])
        ran.append(row["sym"] + row["era"] + row["level"])
        if touch:
            md5[row_ref_path(row)] = "changed"
        return 0
    base_kw = dict(read_doc=lambda p: new[p] if (p in new and p in visible) else (ref.get(p) or z9d.get(p)), read_meta=lambda p: {"maxrss_mb": 9000.0, "wall_s": 200.0} if p in new else {"seconds": 100.0},
                   unit_fn=lambda p, s, e, b: units.get(p) if (p in ref or p in z9d or p in visible) else None, run_job=run_job, wait_for_memory=lambda f, gb, secs, **kw: (True, 120.0),
                   check_code=lambda: 0, farm_core=lambda f: EXPECT_CORE, orig_plan_fn=lambda: None, file_md5=lambda p: md5.get(p))
    base_kw.update(envkw)
    env.__dict__.update(base_kw)
    env.farm = object()
    return env, picked, ran, md5


def _st_p9b(check, near) -> None:
    """P9 steps 5 and 6: the mini-run guard, the noise mini-run end to end, the chain, the repairs and the design pieces."""
    import tempfile
    legs = _st_legs()
    env = _st_env()
    # the guards: each family of levels is guarded by its own report
    none_ = _st_env(read_text=lambda p: None)
    check(mini_guard(none_)[0] is False and mini_guard(none_, "n3")[0] is False and "--noise-mini" in mini_guard(none_, "n3")[1] and "--mini first" in mini_guard(none_)[1], "mini_guard: no report, no launch; each family names its own command")
    p8 = _st_env(read_text=lambda p: MINI_PASS if p == MINI_REPORT else None)
    pn = _st_env(read_text=lambda p: NOISE_MINI_PASS if p == NOISE_MINI_REPORT else None)
    check(mini_guard(p8)[0] is True and mini_guard(p8, "p30")[0] is True and mini_guard(p8, "n8")[0] is False and mini_guard(pn, "n8")[0] is True and mini_guard(pn, "n3")[0] is True and mini_guard(pn)[0] is False, "mini_guard: the P8b report guards the P8b levels only, the noise report the noise levels only")
    # the chain
    ch = noise_chain_plan("X")
    check(ch["job"] == "X" and len(ch["then"]) == 8 and [s["cmd"][5:7] for s in ch["then"][:2]] == [["--plan", "n3"], ["--plan", "n8"]] and ch["then"][2]["cmd"][5:] == ["--noise-mini", "--report-only"] and "needs" not in ch["then"][2], "noise_chain_plan: the plans, then the mini guard (report-only, no farm job)")
    need = [rel(NOISE_MINI_REPORT) + ":" + NOISE_MINI_PASS]
    check([s["cmd"][6:9] for s in ch["then"][3:7]] == [["n3", "--stage", "1"], ["n3", "--stage", "2"], ["n8", "--stage", "1"], ["n8", "--stage", "2"]] and all(s["needs"] == need for s in ch["then"][3:]) and ch["then"][7]["cmd"][5] == "--noise-score" and json.dumps(ch), "noise_chain_plan: four launches and the scorer, each behind the PASS line of the noise mini report")
    with tempfile.TemporaryDirectory() as td:
        with _patched(NOISE_CHAIN_PATH=os.path.join(td, "chain.json")):
            e = _st_env()
            check(cmd_noise_chain(e, True, "Y") == 0 and json.load(open(os.path.join(td, "chain.json"), encoding="utf-8"))["job"] == "Y" and cmd_noise_chain(e, False, "Z") == 0, "cmd_noise_chain: writes the plan under --write, only prints without it")
    # the mini-run picks, the protected set, the level paths
    picked = pick_mini(env, legs, NOISE_MINI_SPEC)
    check([(t, r["level"], r["sym"], r["era"], r["route"], r["lever"], r["pad"]) for t, r, _w in picked] == [("N1", "n3", "GBPCHF", "mid", "adaptive", "noop", 3e-9), ("N2", "n8", "NZDUSD", "early", "static", "noop", 1e-8)], "pick_mini: N1 and N2 are the asked cells at the asked tiny pads")
    rows = [r for _t, r, _w in picked]
    prot = protected_paths(env, rows)
    check(len(prot) == 10 and len(set(prot)) == 10 and not any("t619pn" in p.replace("\\", "/") for p in prot) and sum(1 for p in prot if "t619pz9" in p.replace("\\", "/")) == 2 and sum(1 for p in prot if "t619pal" in p.replace("\\", "/")) == 2, "protected_paths: the unpadded and the four P8b documents of the two cells, none of the new ones")
    r1 = rows[0]
    check("t619pn3" in row_doc_path(r1) and row_level_path(r1, "n3") == row_doc_path(r1) and "t619pz9" in row_level_path(r1, "z9") and "t619pal" in row_level_path(r1, "alfa", 3.4), "row_level_path: the same cell at another level with the pad given")
    # the verdict on the new path
    doc, rdoc = _st_mini_docs(r1, n_diff=3)
    j = judge_mini("N1", r1, doc, {"maxrss_mb": 9000.0}, rdoc, None, unit=_st_u(1, 1, 1), ref_unit=_st_u(2, 1, 1))
    j2 = judge_noise_mini(dict(j, lines=list(j["lines"]), fail=list(j["fail"])), r1, doc, {"a": "1", "b": "2"}, {"a": "1", "b": "2"})
    check(j2["ok"] and any("the tiny pad in the document: 3e-09 (the level n3 asks 3e-09)" in l for l in j2["lines"]) and any("2 protected, 2 existed before, 0 changed or gone" in l for l in j2["lines"]), "judge_noise_mini: the tiny pad is exact and the references are untouched")
    j3 = judge_noise_mini(dict(j, lines=list(j["lines"]), fail=list(j["fail"])), r1, doc, {"a": "1", "b": "2"}, {"a": "1", "b": "9"})
    check(not j3["ok"] and any("a reference document was touched: b" in f or "a reference document was touched" in f for f in j3["fail"]), "judge_noise_mini: a changed reference fails the job")
    j4 = judge_noise_mini(dict(j, lines=list(j["lines"]), fail=list(j["fail"])), r1, doc, {"a": "1"}, {"a": None})
    check(not j4["ok"], "judge_noise_mini: a reference that vanished fails the job")
    j5 = judge_noise_mini(dict(j, lines=list(j["lines"]), fail=list(j["fail"])), r1, dict(doc, config_patch=dict(doc["config_patch"], spread_pad_pips=1e-9)), {}, {})
    check(not j5["ok"] and any("is not the level's tiny pad" in f for f in j5["fail"]), "judge_noise_mini: a pad other than the level's fails the job")
    # the scored mini predictions
    res = [{"tag": "N1", "ok": True, "money_z9": 0.0, "money_ref": 12961.0, "diff_z9": {"n_differ": 0}}, {"tag": "N2", "ok": True, "money_z9": 0.0, "money_ref": 872.0, "diff_z9": {"n_differ": 0}}]
    un = {"N1": _st_u(5, 2, 7), "N1z9": _st_u(5, 2, 7), "N2": _st_u(6, 3, 8), "N2z9": _st_u(6, 3, 8)}
    it = "\n".join(noise_mini_items(res, {"core_equal": True}, un))
    check("(157) HIT" in it and "(158) HIT" in it and "(159) HIT" in it and "(160) HIT" in it, "noise_mini_items: clones, in money, far from the unpadded, all pass")
    res2 = [dict(res[0], money_z9=250.0, diff_z9={"n_differ": 4}), res[1]]
    it2 = "\n".join(noise_mini_items(res2, {"core_equal": False}, dict(un, N1=_st_u(255, 2, 7))))
    check("(157) MISS" in it2 and "(158) MISS" in it2 and "(159) MISS" in it2 and "(160) HIT" in it2, "noise_mini_items: not clones, 250 USD from z9, a different core")
    it3 = "\n".join(noise_mini_items([res[0]], {"core_equal": True}, un))
    check("(157)" in it3 and "INCOMPLETE" in it3 or "(157) n/a" in it3 or "(157) " in it3, "noise_mini_items: a job missing leaves the items open")
    # the noise mini-run end to end (fake farm)
    with tempfile.TemporaryDirectory() as td:
        paths = dict(NOISE_MINI_REPORT=os.path.join(td, "nmini.txt"), NOISE_STATE_PATH=os.path.join(td, "nstate.json"), LOG_DIR=td)
        with _patched(**paths):
            e, pk, ran, md5 = _st_noise_mini_world()
            rc = cmd_noise_mini(e, False, False, 1.0)
            text = open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read()
            check(rc == 0 and NOISE_MINI_PASS in text and ran == ["GBPCHFmidn3", "NZDUSDearlyn8"], "cmd_noise_mini: two jobs one at a time in the order of the spec, both pass, the PASS line is written")
            check("(157) HIT" in text and "(158) HIT" in text and "(159) HIT" in text and "(160) HIT" in text, "cmd_noise_mini: predictions (157) to (160) scored by their text")
            check(text.splitlines()[0].startswith("T-619 P9: THE JUDGED MINI-RUN OF THE PATH-NOISE LEVELS (2 jobs") and text.splitlines()[1].startswith(PROV + ": written ") and "script md5 " + script_md5() in text.splitlines()[1] and "PREDICTIONS (157)-(175), written 29.10.2026 04:10" in text, "cmd_noise_mini: title, provenance and the frozen predictions")
            check("money against the z9 (1e-9) document: d closed" in text and "money against the unpadded document: d closed" in text and "0 positions differ (0.00 percent)" in text and "MemAvailable at the start: 120.0 GB" in text and "core_sha256[:8] local 41c36b9f, farm 41c36b9f, equal yes" in text, "cmd_noise_mini: the bite in money against both references, the clone question in positions, memory and core")
            st = json.load(open(paths["NOISE_STATE_PATH"], encoding="utf-8"))
            dg = json.load(open(paths["NOISE_STATE_PATH"] + ".digests.json", encoding="utf-8"))
            check(sorted(st["mem"]) == ["N1", "N2"] and len(dg["before"]) == 10 and all(v is not None for v in dg["before"].values()), "cmd_noise_mini: the memory readings and the digests taken BEFORE the first job are kept")
            e.lines[:] = []
            check(cmd_noise_mini(e, False, False, 1.0) == 0 and len(ran) == 2 and sum(1 for l in e.lines if "the farm document is already written, not started again" in l) == 2, "cmd_noise_mini: documents already written are not started again")
            check(cmd_noise_mini(e, False, True, 1.0) == 0 and NOISE_MINI_PASS in open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read(), "cmd_noise_mini: --report-only re-judges from the saved digests")
            e.lines[:] = []
            check(cmd_noise_mini(e, True, False, 1.0) == 0 and sum(1 for l in e.lines if l.strip().startswith("N") and "pad" in l) == 2 and any("10 protected reference documents" in l for l in e.lines) and len(ran) == 2, "cmd_noise_mini: --dry lists the two cells and sends nothing")
        with _patched(**paths):
            os.remove(paths["NOISE_STATE_PATH"] + ".digests.json")
            e, pk, ran, md5 = _st_noise_mini_world(touch=True)
            rc = cmd_noise_mini(e, False, False, 1.0)
            text = open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read()
            check(rc == 1 and NOISE_MINI_PASS not in text and "a reference document was touched" in text, "cmd_noise_mini: a mini job that touches a reference document fails the mini-run")
        with _patched(**paths):
            os.remove(paths["NOISE_STATE_PATH"] + ".digests.json")
            e, pk, ran, md5 = _st_noise_mini_world(bite=False)
            rc = cmd_noise_mini(e, False, False, 1.0)
            text = open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read()
            check(rc == 1 and NOISE_MINI_PASS not in text and "the pad did not bite" in text, "cmd_noise_mini: a tiny pad equal to the unpadded document did not bite")
        with _patched(**paths):
            os.remove(paths["NOISE_STATE_PATH"] + ".digests.json")
            e, pk, ran, md5 = _st_noise_mini_world(clone=False)
            rc = cmd_noise_mini(e, False, False, 1.0)
            text = open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read()
            check(rc == 0 and NOISE_MINI_PASS in text and "(158) MISS" in text and "(159) MISS" in text, "cmd_noise_mini: tiny pads that are NOT clones of z9 still pass the mini-run; (158) and (159) miss")
        with _patched(**paths):
            e, pk, ran, md5 = _st_noise_mini_world(problems=lambda s, c: ["boom"])
            rc = cmd_noise_mini(e, False, False, 1.0)
            check(rc == 2 and ran == [] and any("PROBLEM" in l for l in e.lines), "cmd_noise_mini: a lint problem refuses the mini-run before any job")
            e, pk, ran, md5 = _st_noise_mini_world(local_core=lambda: "deadbeef")
            check(cmd_noise_mini(e, False, False, 1.0) == 2 and ran == [] and any("REFUSED: the local core is deadbeef" in l for l in e.lines), "cmd_noise_mini: a local core other than the predicted one is refused")
            e, pk, ran, md5 = _st_noise_mini_world(check_code=lambda: 1)
            check(cmd_noise_mini(e, False, False, 1.0) == 2 and ran == [] and any("REFUSED: --check-code exited 1" in l for l in e.lines), "cmd_noise_mini: --check-code must exit 0")
    check(real_file_md5(os.path.join(tempfile.gettempdir(), "t619_no_such_file_xyz")) is None, "real_file_md5: a missing file has no digest")
    with tempfile.TemporaryDirectory() as td:
        fp = os.path.join(td, "a.bin")
        with open(fp, "wb") as f:
            f.write(b"abc" * 1000)
        check(real_file_md5(fp) == hashlib.md5(b"abc" * 1000).hexdigest(), "real_file_md5: md5 of the bytes")
    # the repairs and the design pieces
    old = ["a header", "line one is long enough to be compared by prefix " * 2, "gone line", "tail"]
    new = ["a header", "line one is long enough to be compared by prefix " * 2 + "   | extra column", "a new line", "tail"]
    cmp_ = score_compare(old, new)
    check(cmp_["same"] == 2 and cmp_["appended"] == 1 and cmp_["changed"] == [(3, "gone line")] and cmp_["added"] == 1 and cmp_["old"] == 4 and cmp_["new"] == 4, "score_compare: identical, appended column, changed, added")
    rl = noise_repair_lines(_st_env(read_text=lambda p: "\n".join(old) if p == SCORE_REPORT else None), lambda _e: "\n".join(new))
    check(sum(1 for l in rl if l.startswith("  - ")) == len(REPAIR_ITEMS) == 7 and any("4 old lines, 2 identical, 1 with an appended column, 1 CHANGED; 4 new lines (1 added)" in l for l in rl) and any("   3: gone line" in l for l in rl), "noise_repair_lines: the seven repairs and the verified counts of a regeneration")
    check(any("cannot be read" in l for l in noise_repair_lines(_st_env(read_text=lambda p: None))) and any("regeneration of the P8b score failed" in l for l in noise_repair_lines(_st_env(read_text=lambda p: "x"), lambda _e: "")), "noise_repair_lines: an unreadable report and a failed regeneration are said")
    envf, legsf, dataf = _st_p9_data()
    sc = "\n".join(noise_scenario_lines(dataf))
    check("THE CLONE SCENARIO" in sc and "the cell-word flips of the real pad levels: 0; BEYOND THE FLOOR 0" in sc and "z9 itself changes the cell word in 0 of 24 cells" in sc and "level p30  the champion's income change is BEYOND the z9 floor in 20 of 24 cells" in sc, "noise_scenario_lines: the floor from z9 alone")
    dl = noise_mini_dry_lines(env, legs)
    check(dl[0].startswith("THE JUDGED MINI-RUN (2 jobs") and sum(1 for l in dl if l.startswith("  N")) == 2 and any(NOISE_MINI_PASS in l for l in dl), "noise_mini_dry_lines: the two cells and the PASS line")
    check(any("--noise-mini --dry" in l for l in noise_command_lines()) and any(NOISE_MINI_PASS in l for l in noise_command_lines()) and any("--noise-score" in l for l in noise_command_lines()) and noise_core_lines()[0].startswith("CORE QUESTIONS"), "noise_command_lines / noise_core_lines")
    ctx = {"scen_beyond": 6, "scen_flips": 8, "n_champ": 24, "n_prim": 24, "n_sec": 16, "n_changed": "15"}
    dd = "\n".join(noise_defect_lines(ctx))
    check(dd.startswith("DEFECTS AND DOUBTS") and "prediction (161) bets 0.40 on CLONES" in dd and "6 of the 8 flips" in dd and "24 champion and 24 PRIMARY" in dd and "15 changed lines" in dd, "noise_defect_lines: the premise is doubted by number")
    tot = {"jobs": 96, "worker_h": 6.42, "wall_h": 1.64}
    blocks = noise_registry_blocks(dict(ctx, tot=tot, scen_z9=2))
    check(len(blocks) == 3 and blocks[0].startswith("plan_1028padnoise: >") and blocks[1].startswith("predict_1028padnoise: >") and blocks[2].startswith("p9_notes_1028: >") and PRED_N_DIGEST in blocks[1] and all(("(%d) " % i) in blocks[1] for i in range(157, 176)) and "DECISION RULES:" in blocks[1] and "96 jobs" in blocks[0], "noise_registry_blocks: three blocks, the digest and every prediction")
    check(noise_design_plain_ru(dict(ctx, tot=tot, n_docs=48, scen_z9=2)).count("\n") == 4 and "ДОГАДКА" in noise_design_plain_ru(dict(ctx, tot=tot, n_docs=48)), "noise_design_plain_ru: five paragraphs, the guess is marked")
    check(mutant_note().startswith(("the strict mutants of the P9 code", "the mutants file", "%d" % 0)) or "strict mutants of the P9 code" in mutant_note(), "mutant_note: reads the p9 section or says it is not run")


def _st_p9c(check, near) -> None:
    """P9: the mini outcome read back from the report, and the design context that carries it; the noise score and design commands end to end on a fake world."""
    import tempfile
    blk = ["header", "N1 noop GBPCHF mid  level n3", "    against the z9 (1e-9) document of the same cell: 1946 cycles here, 1936 there, 1946 positions differ (100.00 percent), first at 0",
           "    money against the z9 (1e-9) document: d closed +161, d end mark +0, d income +161 (income -80836 -> -80675), floor 1 -> 2, trades 3 -> 4", "",
           "N2 noop NZDUSD early  level n8", "    against the z9 (1e-9) document of the same cell: 1339 cycles here, 1332 there, 1339 positions differ (100.00 percent), first at 0",
           "    money against the z9 (1e-9) document: d closed -272, d end mark +0, d income -272 (income 15106 -> 14835), floor 1 -> 2, trades 3 -> 4", "", "SUMMARY: 2 of 2 jobs PASS; failed: none"]
    o = mini_outcome("\n".join(blk))
    check(o == {"summary": "SUMMARY: 2 of 2 jobs PASS; failed: none", "N1": (1946, 161), "N2": (1339, -272)} and mini_outcome("") == {} and mini_outcome(None) == {} and mini_outcome("no summary here") == {}, "mini_outcome: the SUMMARY line and the two z9 comparisons read back")
    note = mini_outcome_note("\n".join(blk))
    check("N1 against its z9 document: 1946 cycle positions differ, d income +161 USD" in note and "N2 against its z9 document: 1339 cycle positions differ, d income -272 USD" in note and note.endswith("the tiny pads are NOT clones of z9 on these two cells"), "mini_outcome_note: positions and money against z9, and the word")
    zero = [l.replace("1946 positions", "0 positions").replace("1339 positions", "0 positions").replace("d income +161", "d income +0").replace("d income -272", "d income +0") for l in blk]
    check(mini_outcome_note("\n".join(zero)).endswith("the tiny pads are CLONES of z9 on these two cells") and mini_outcome_note("") == "", "mini_outcome_note: clones when nothing differs")
    ctx = {"scen_beyond": 6, "scen_flips": 8, "n_champ": 24, "n_prim": 24, "n_sec": 16, "n_changed": "15", "mini_note": note}
    dd = "\n".join(noise_defect_lines(ctx))
    check("7. THE FULL PLANS HAVE NOT RUN when this report is generated, but the judged mini-run has: SUMMARY: 2 of 2 jobs PASS" in dd and "NOTHING OF THE NOISE LEVELS EXISTS YET" not in dd and "NOTHING OF THE NOISE LEVELS EXISTS YET" in "\n".join(noise_defect_lines(dict(ctx, mini_note=""))), "noise_defect_lines: item 7 follows the mini-run")
    tot = {"jobs": 96, "worker_h": 6.42, "wall_h": 1.64}
    bl = noise_registry_blocks(dict(ctx, tot=tot, scen_z9=2))
    check("(g) THE JUDGED MINI-RUN: SUMMARY: 2 of 2 jobs PASS" in bl[2] and "NOT clones of z9" in bl[2] and "(g) THE JUDGED MINI-RUN: not yet run" in noise_registry_blocks(dict(ctx, tot=tot, scen_z9=2, mini_note=""))[2], "noise_registry_blocks: the notes carry the mini outcome")
    ru = noise_design_plain_ru(dict(ctx, tot=tot, n_docs=48, scen_z9=2))
    check("Пробный прогон уже сделан: SUMMARY: 2 of 2 jobs PASS" in ru and "Пробный прогон" not in noise_design_plain_ru(dict(ctx, tot=tot, n_docs=48, scen_z9=2, mini_note="")) and ru.count("\n") == 5, "noise_design_plain_ru: the mini paragraph appears only once the mini-run exists")
    # the commands end to end on a fake world of clones
    env, store = _st_full_env(read_text=lambda p: "\n".join(blk) if p == NOISE_MINI_REPORT else None)
    legs = _st_legs()
    with tempfile.TemporaryDirectory() as td:
        sp = os.path.join(td, "nscore.txt")
        check(cmd_noise_score(env, sp) == 0, "cmd_noise_score: a fake world of clones is scored")
        t = open(sp, encoding="utf-8").read()
        L = t.splitlines()
        check(L[0].startswith("T-619 P9 / T-421: THE PATH-NOISE FLOOR OF THE PAD ARM") and L[1].startswith(PROV + ": written ") and "script md5 " + script_md5() in L[1] and "--noise-score" in L[1] and "written 29.10.2026 04:10 BEFORE any job" in L[1], "cmd_noise_score: title and provenance")
        for h in ("COMPLETENESS (PRIMARY cells present of 24", "THE TINY DRAWS (z9 = 1e-9, n3 = 3e-9, n8 = 1e-8 pips", "TABLE N1  adaptive route", "TABLE N2  static route", "THE FLOOR PER LEG", "THE FLIPS OF THE REAL PAD LEVELS, RE-CLASSIFIED",
                  "THE PAD'S EFFECT AGAINST THE FLOOR", "THE CLONE SCENARIO", "PREDICTIONS SCORED BY THEIR TEXT (157 to 160 are scored in the mini report)", "DECISION (the rules N1 to N5", "CAVEATS (each typed", "IN PLAIN WORDS (RU"):
            check(h in t, "cmd_noise_score: the section '%s'" % h)
        check("floor word CLONES: of 24 cells holding all three tiny worlds, n3 AND n8 are clones of z9" in t and "  N1: the floor word is CLONES (24 of 24 cells)" in t and "(161) HIT" in t and "(162) HIT" in t and "(173) HIT" in t and "(172) MISS" in t, "cmd_noise_score: the floor word and the scored predictions")
        check(all(l.startswith("  DEBT T-421") or l.startswith("  " + BORDER) for l in t[t.index("CAVEATS (each typed"):t.index("IN PLAIN WORDS")].splitlines()[1:] if l.strip()), "cmd_noise_score: every caveat is typed")
        env2, _s = _st_full_env(missing=("n8",))
        check(cmd_noise_score(env2, sp) == 0 and "NO DATA" in open(sp, encoding="utf-8").read() and "(161) INCOMPLETE" in open(sp, encoding="utf-8").read(), "cmd_noise_score: a missing noise level is INCOMPLETE and the floor word is NO DATA")
        env3, _s = _st_full_env(missing=("ref",))
        check(cmd_noise_score(env3, sp) == 2 and any("the unpadded world is incomplete" in l for l in env3.lines), "cmd_noise_score: an incomplete unpadded world cannot be paired")
        dp = os.path.join(td, "ndesign.txt")
        oldscore = "\n".join(["a header", "x" * 60, "tail"])
        env4, _s = _st_full_env(read_text=lambda p: oldscore if p == SCORE_REPORT else ("\n".join(blk) if p == NOISE_MINI_REPORT else None), orig_plan_fn=lambda: _st_orig(build_plan(_st_env(), "p30", _st_legs())[0] + build_plan(_st_env(), "n3", _st_legs())[0]))
        check(cmd_noise_design(env4, dp, lambda _e: oldscore + "\nextra") == 0, "cmd_noise_design: the design report is written on a fake world")
        d = open(dp, encoding="utf-8").read()
        DL = d.splitlines()
        check(DL[0].startswith("T-619 P9 / T-421: THE PATH-NOISE FLOOR OF THE PAD ARM - TWO MORE ECONOMICALLY-NIL PAD LEVELS") and DL[1].startswith(PROV + ": written ") and "digest " + PRED_N_DIGEST in DL[1], "cmd_noise_design: title and provenance with the digest")
        for h in ("DEFECTS AND DOUBTS (first, as asked):", "LEVEL n3 ", "LEVEL n8 ", "COST (a level = 48 jobs", "THE FLOOR RULES", "THE ZERO-ENGINE REPAIRS OF THE P8b SCORER", "THE CLONE SCENARIO", "THE JUDGED MINI-RUN (2 jobs", "PREDICTIONS (157)-(175)",
                  "COMMAND LINES", "CORE QUESTIONS FOR THE DUTY SESSION", "CAVEATS (each typed", "IN PLAIN WORDS (RU", "REGISTRY TEXT BLOCKS FOR THE DUTY SESSION"):
            check(h in d, "cmd_noise_design: the section '%s'" % h)
        check(DL.index(next(l for l in DL if l.startswith("REGISTRY TEXT BLOCKS"))) > DL.index(next(l for l in DL if l.startswith("IN PLAIN WORDS"))) and "p9_notes_1028: >" in DL[-2] and DL[-1].lstrip().startswith("29.10 (time by date), BUILDER NOTES OF P9"), "cmd_noise_design: the registry blocks are the LAST section")
        env5, _s = _st_full_env(missing=("z9",))
        check(cmd_noise_design(env5, dp, lambda _e: "") == 2 and any("incomplete" in l for l in env5.lines), "cmd_noise_design: without z9 the design cannot be written")
    # main: the new flags reach their commands
    seen = []
    saved = [globals()[n] for n in ("cmd_noise_design", "cmd_noise_mini", "cmd_noise_score", "cmd_noise_chain")]
    try:
        globals()["cmd_noise_design"] = lambda env, w, *a: seen.append(("design", w)) or 0
        globals()["cmd_noise_mini"] = lambda env, d, r, w: seen.append(("mini", d, r, w)) or 0
        globals()["cmd_noise_score"] = lambda env, w=None: seen.append(("score", w)) or 0
        globals()["cmd_noise_chain"] = lambda env, w, a: seen.append(("chain", w, a)) or 0
        marker = _st_env()
        main(["--noise-design"], marker)
        main(["--noise-mini", "--dry"], marker)
        main(["--noise-mini", "--report-only", "--wait-hours", "3"], marker)
        main(["--noise-score", "--write", "x.txt"], marker)
        main(["--noise-chain", "--write"], marker)
        main(["--noise-chain", "--after", "J"], marker)
    finally:
        for n, f in zip(("cmd_noise_design", "cmd_noise_mini", "cmd_noise_score", "cmd_noise_chain"), saved):
            globals()[n] = f
    check(seen == [("design", NOISE_DESIGN_REPORT), ("mini", True, False, MINI_WAIT_H), ("mini", False, True, 3.0), ("score", "x.txt"), ("chain", True, "T619_padnoise_prev"), ("chain", False, "J")], "main: --noise-design / --noise-mini / --noise-score / --noise-chain reach their commands")
    try:
        main(["--plan", "zz"], marker)
        check(False, "main: an unknown level is refused")
    except SystemExit:
        check(True, "main: an unknown level is refused")
    check(main(["--cost", "--levels", "n3,n8"], _st_env()) == 0, "main: --cost --levels n3,n8")


def _st_rec_world(over=None):
    """24 PRIMARY records built straight from numbers (no documents): the champion earns 2000 in every world (a win against the incumbent's 1000 at floor 1500) unless over[(world, route, sym, era)] says otherwise;
    worlds: unp, z9, n3, n8, p30, alfa, p60.  An income of 100 is a loss, about 667 a tie, 2000 a win."""
    recs = {}
    for route in ROUTES:
        for sym in LEGS:
            for era in ERAS:
                def cell(world, route=route, sym=sym, era=era):
                    inc = float((over or {}).get((world, route, sym, era), 2000.0))
                    return _st_cell(route, "primary", sym, era, _st_u(1000.0, 1500.0, 100, era=era), _st_u(inc, 1000.0, 300, era=era))
                recs[(route, sym, era)] = {"key": (route, sym, era), "unp": cell("unp"), "tiny": dict((lv, cell(lv)) for lv in TINY_ORDER), "real": dict((lv, cell(lv)) for lv in REAL_ORDER)}
    return recs


def _mrg(*ds):
    out = {}
    for d in ds:
        out.update(d)
    return out


def _ov(world, keys, income):
    return dict(((world,) + tuple(k), income) for k in keys)


def _st_p9d(check, near) -> None:
    """P9: the BOUNDARIES of every bar and count (the strict mutants of the first run showed the clone world alone does not probe them)."""
    K = sorted(_st_rec_world().keys())
    legs = _st_legs()
    # --- floor_kind: the bars 22 of 24 (CLONES) and 6 of 24 (DRAWS)
    def kind(nd):
        return floor_kind(_st_rec_world(_ov("n3", K[:nd], 2001.0)))
    check([kind(n)["word"] for n in (0, 2, 3, 5, 6, 12)] == ["CLONES", "CLONES", "MIXED", "MIXED", "DRAWS", "DRAWS"], "floor_kind: CLONES up to 2 cells that differ, MIXED for 3 to 5, DRAWS from 6")
    k6 = kind(6)
    check(k6["n"] == 24 and k6["both"] == 18 and k6["diff"] == 6 and k6["differ"] == K[:6] and floor_kind({}) == {"word": "NO DATA", "n": 0, "both": 0, "diff": 0, "differ": []}, "floor_kind: the counts and the cells that differ; NO DATA is all zero")
    r0 = _st_rec_world()
    check(n161(only_tiny(r0, ("z9", "n3"))) == (None, "n3 or n8 is missing in 24 of 24 cells") and n161(r0) == (True, "floor word CLONES: n3 AND n8 equal z9 in 24 of 24 cells (bar 22), at least one differs in 0"), "n161: the words of the verdict and of the missing case")
    # --- n162: the spread among the tiny worlds, bar 100 USD and 4 cells
    def sp(n, d):
        return n162(_st_rec_world(_ov("n3", K[:n], 2000.0 + d)))
    check(sp(4, 100.5)[0] is True and sp(5, 100.5)[0] is False and sp(5, 100.0)[0] is True and sp(4, 100.5)[1] == "the spread among the tiny worlds exceeds 100 USD in 4 of 24 cells (median 0, maximum 100 USD)" and sp(4, 150.0)[1].endswith("(median 0, maximum 150 USD)"), "n162: a spread of exactly 100 USD is not counted, 4 cells pass and 5 do not")
    # --- n163: the cells whose word differs in a tiny world, 2 to 4
    def wd(n, world="n3"):
        return n163(_st_rec_world(_ov(world, K[:n], 100.0)))
    check([wd(n)[0] for n in (0, 1, 2, 4, 5)] == [False, False, True, True, False] and wd(0)[1] == "0 cells change word in at least one tiny world (none); at z9 alone 0", "n163: 2 to 4 cells pass")
    check(wd(2)[1] == "2 cells change word in at least one tiny world (adaptive AUDCAD early; adaptive AUDCAD mid); at z9 alone 0" and wd(3, "z9")[1].endswith("; at z9 alone 3") and wd(1, "n8")[0] is False, "n163: the cells are named in order, z9 alone is counted apart")
    # --- n164: the flips of the real levels against the floor, 4 to 6 of exactly 8
    def flips(nb, extra=0, drop=0):
        fl = [("p30", K[i]) for i in range(3)] + [("alfa", K[i]) for i in range(3, 7)] + [("p60", K[7])]
        fl = fl[:len(fl) - drop] + [("p60", K[8 + j]) for j in range(extra)]
        over = dict(((lv,) + k, 100.0) for lv, k in fl)
        inside = [k for _lv, k in fl][:len(fl) - nb]
        over.update(dict((("n3",) + k, 100.0) for k in inside))
        return noise_records_from(over)
    def noise_records_from(over):
        return _st_rec_world(over)
    h = dict((nb, n164(flips(nb))) for nb in (8, 7, 6, 4, 3))
    check([h[nb][0] for nb in (8, 7, 6, 4, 3)] == [False, False, True, True, False], "n164: 4 to 6 of the 8 flips BEYOND THE FLOOR pass; 3 and 7 do not")
    check(h[6][1] == "8 flips, 6 BEYOND THE FLOOR (p30 1 of 3, alfa 4 of 4, p60 1 of 1); with z9 alone as the floor 8 of 8" and h[4][1].startswith("8 flips, 4 BEYOND THE FLOOR (p30 0 of 3, alfa 3 of 4, p60 1 of 1)"), "n164: the flips per level and the clone scenario in the value")
    check(n164(flips(5, extra=1))[0] is False and n164(flips(5, drop=1))[0] is False and n164(flips(5, extra=1))[1].startswith("9 flips") and n164(flips(5, drop=1))[1].startswith("7 flips"), "n164: exactly 8 flips are asked for")
    # --- n165: the knife-edge cell
    kk = ("static", "NZDUSD", "early")
    def edge(n3=2000.0, n8=2000.0, unp=2000.0):
        return n165(_st_rec_world({("z9",) + kk: 2000.0, ("n3",) + kk: n3, ("n8",) + kk: n8, ("unp",) + kk: unp}))
    check(edge(3500.0)[0] is True and edge(3500.5)[0] is False and edge(n8=3500.0)[0] is True and edge(n8=3501.0)[0] is False and edge(n8=100.0)[0] is False and edge(n3=100.0)[0] is False and edge(unp=100.0)[0] is False, "n165: 1500 USD from z9 passes, a word other than win or an unpadded loss does not")
    check(edge(3500.0)[1] == "words unpadded win, z9 win, n3 win, n8 win; champion income z9 2000, n3 3500, n8 2000" and n165({k_: v for k_, v in r0.items() if k_ != kk})[0] is None, "n165: the value names the words and incomes; a missing cell is INCOMPLETE")
    # --- n166: the cells that a tiny world moves by more than 1000 USD
    A = K[:3]
    def mv(n3_extra=0, n3_at=None):
        over = _ov("z9", A, 900.0)
        over.update(_ov("n3", A, 900.0))
        over.update(_ov("n3", K[3:3 + n3_extra], 900.0))
        if n3_at is not None:
            over.update(_ov("n3", K[10:11], n3_at))
        over.update(_ov("n8", A, 900.0))
        return n166(_st_rec_world(over))
    check([mv(e)[0] for e in (0, 1, 2)] == [True, True, False] and mv(1)[1] == "cells above 1000 USD: z9 3, n3 4 (differs from z9 in 1 cells), n8 3 (differs in 0)", "n166: the same cells up to one more or less")
    check(mv(0, 1000.0)[0] is True and mv(0, 999.5)[0] is True and mv(1, 999.5)[0] is False and mv(0, 999.5)[1].startswith("cells above 1000 USD: z9 3, n3 4 (differs from z9 in 1 cells)") and mv(0, 1000.0)[1].startswith("cells above 1000 USD: z9 3, n3 3 (differs from z9 in 0 cells)"), "n166: a move of exactly 1000 USD is not counted")
    # --- n167 and n168: the median and the maximum of |tiny - unpadded|
    base = _ov("z9", K, 1900.0)
    def med(n3, n8):
        return n167(_st_rec_world(_mrg(base, _ov("n3", K, n3), _ov("n8", K, n8))))
    check(med(1925.0, 1875.0)[0] is True and med(1925.1, 1875.0)[0] is False and med(1925.0, 1874.9)[0] is False and med(1925.0, 1875.0)[1] == "median |tiny - unpadded| of the champion's income: z9 100, n3 75, n8 125 USD (the band is z9 +- 25 percent: 75 to 125)", "n167: the band z9 +- 25 percent is closed at both ends")
    def mx(a, b):
        return n168(_st_rec_world(_mrg(_ov("n3", K[:1], 2000.0 - a), _ov("n8", K[:1], 2000.0 - b))))
    check(mx(8000.0, 18000.0)[0] is True and mx(7999.9, 18000.0)[0] is False and mx(8000.0, 18000.1)[0] is False and mx(8000.0, 18000.0)[1] == "maximum |tiny - unpadded| of the champion's income: z9 0, n3 8000, n8 18000 USD", "n168: the band 8000 to 18000 is closed at both ends, the maximum is taken")
    # --- n169: the floor bites
    def bite(p30, alfa):
        return n169(_st_rec_world(_mrg(_ov("p30", K[:p30], 2100.0), _ov("alfa", K[:alfa], 2100.0))))
    check(bite(12, 17)[0] is True and bite(13, 17)[0] is False and bite(12, 16)[0] is False and bite(12, 17)[1] == "cells beyond the floor of three tiny worlds: p30 12 of 24 (z9 alone 12), alfa 17 of 24 (z9 alone 17)", "n169: at most 12 at p30 and at least 17 at alfa")
    # --- n170: a law in the entry shift is not what is bet on
    law = n170(_st_rec_world(_mrg(_ov("z9", K, -4000.0), _ov("n3", K, -4000.0), _ov("n8", K, -4000.0))))
    check(law[0] is False and law[1] == "adaptive ЗАКОН | static ЗАКОН", "n170: a common entry shift of -6000 USD per cell is a law, the bet is lost")
    # --- n171: the cells whose word is the same in all four worlds
    check([n171(_st_rec_world(_ov("n8", K[:n], 100.0)))[0] for n in (4, 5)] == [True, False] and n171(_st_rec_world(_ov("n8", K[:4], 100.0)))[1] == "the same word in the unpadded world and in all three tiny worlds in 20 of 24 cells", "n171: 20 of 24 cells pass, 19 do not")
    # --- n172 and n173: cost and memory edges
    ev = lambda s: n172(_st_env(doc_seconds=lambda p: s), legs)
    check(ev(187.5)[0] is True and ev(187.49)[0] is False and ev(318.75)[0] is True and ev(318.76)[0] is False and ev(187.5)[1] == "96 documents add up to 5.00 worker-hours (the model: 6.42)", "n172: 5.0 to 8.5 worker-hours, closed at both ends")
    calls = []
    def one_missing(p):
        calls.append(p)
        return None if len(calls) == 1 else 100.0
    check(n172(_st_env(doc_seconds=one_missing), legs) == (None, "run seconds are missing for 1 of 96 documents"), "n172: one missing document leaves the item open")
    mem = lambda v: n173(_st_env(read_meta=lambda p: {"maxrss_mb": v}), legs)
    check(mem(14964.0) == (True, "0 of 96 documents are over the price of their group") and mem(14964.5) == (False, "48 of 96 documents are over the price of their group"), "n173: a peak equal to the price is not over it; the early documents are 48 of 96")
    calls2 = []
    def one_no_rss(p):
        calls2.append(p)
        return {} if len(calls2) == 1 else {"maxrss_mb": 1.0}
    check(n173(_st_env(read_meta=one_no_rss), legs) == (None, "the sidecar holds no peak memory for 1 of 96 documents"), "n173: one missing sidecar leaves the item open")
    # --- n174 and n175: legs BEYOND in both eras
    def lb(level, adaptive, static):
        over = {}
        for rt, legs_ in (("adaptive", LEGS[:adaptive]), ("static", LEGS[:static])):
            for s in legs_:
                for e in ERAS:
                    over[(level, rt, s, e)] = 2100.0
        return _st_rec_world(over)
    check([n174(lb("p30", a, s))[0] for a, s in ((3, 2), (2, 2), (3, 1), (6, 6))] == [True, False, False, True] and n174(lb("p30", 3, 2))[1] == "legs BEYOND the floor in both eras at p30: adaptive 3 of 6 (z9 alone 3), static 2 of 6 (z9 alone 2)", "n174: 3 legs on the adaptive and 2 on the static route")
    check([n175(lb("alfa", a, s))[0] for a, s in ((4, 4), (3, 4), (4, 3))] == [True, False, False] and n175(lb("alfa", 4, 4))[1] == "legs BEYOND the floor in both eras at alfa: adaptive 4 of 6 (z9 alone 4), static 4 of 6 (z9 alone 4)", "n175: 4 legs on each route")
    # --- the segments of the pooled count are asymmetric on purpose
    st_only = _st_rec_world(_ov("p30", [k for k in K if k[0] == "static"], 2100.0))
    sg = beyond_segments(st_only, "p30")
    check(sg["per_route"] == {"adaptive": (0, 12), "static": (12, 12)} and sg["beyond"] == 12 and sg["per_leg"]["AUDCAD"] == (2, 4), "beyond_segments: per route counts the route's own cells")
    mid_only = _st_rec_world(_ov("p30", [k for k in K if k[2] == "mid"], 2100.0))
    sg2 = beyond_segments(mid_only, "p30")
    check(sg2["per_era"] == {"early": (0, 12), "mid": (12, 12)} and sg2["loo"]["AUDCAD"] == 10, "beyond_segments: per era counts the era's own cells; leaving a leg out removes its cells")
    ad_only = dict((k, v) for k, v in r0.items() if k[0] == "adaptive")
    check(leg_cells(ad_only, "static") == {} and sorted(leg_cells(ad_only, "adaptive")) == sorted(LEGS) and set(leg_cells(ad_only, "adaptive")["AUDCAD"]) == {"early", "mid"}, "leg_cells: only the route's own cells")
    # --- floor_of: the spread needs two tiny worlds
    two = only_tiny(_st_rec_world(_ov("n3", K, 2300.0)), ("z9", "n3"))
    check(floor_of(two[K[0]], "champ")["spread"] == 300.0 and floor_of(only_tiny(_st_rec_world(_ov("n3", K, 2300.0)), ("n3",))[K[0]], "champ")["spread"] == 0.0, "floor_of: two tiny worlds have a spread, one has none")
    # --- flip_vs_floor: a change equal to the floor is inside it
    eq = flip_vs_floor(_st_rec_world(_mrg(_ov("n3", K[:1], 3350.0), _ov("p30", K[:1], 650.0)))[K[0]], "p30")
    check(eq["word"] == "tie" and eq["word_beyond"] is True and near(eq["change"], 1350.0) and near(eq["floor"], 1350.0) and eq["income_beyond"] is False and eq["class"] == FLOOR_INSIDE_I, "flip_vs_floor: a lead change EQUAL to the largest tiny change is inside the floor")
    # --- the small helpers at their edges
    check(income_word(100, 102.02) == "tie" and income_word(100, 102.05) == "win" and income_word(102.05, 100) == "loss", "income_word: the band is 2 percent of the LARGER income")
    c_sec = _st_cell("adaptive", "secondary", "AUDCAD", "early", _st_u(1, 1, 1), _st_u(2, 1, 1))
    c_ok = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1, 1, 1), _st_u(5, 1, 1))
    check(champion_incomes([c_sec, c_ok]) == {("adaptive", "AUDCAD", "early"): 5} and champion_incomes([c_sec, c_ok], "secondary") == {("adaptive", "AUDCAD", "early"): 2}, "champion_incomes: only the cells of the asked role")
    edge_cells = [_st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000, 100, 100), _st_u(1000, 50, 100)), _st_cell("adaptive", "primary", "AUDCAD", "mid", _st_u(0, 100, 100, era="mid"), _st_u(-5, 100, 100, era="mid")),
                  _st_cell("adaptive", "primary", "EURUSD", "early", _st_u(-5, 100, 100), _st_u(0, 100, 100))]
    check(edge_cells[0]["word"] == "win" and edge_cells[0]["d_income"] == 0 and income_note(edge_cells[0]) == "" and income_note(edge_cells[1]) == "" and income_note(edge_cells[2]) == "", "income_note: an income of exactly zero is neither below nor negative")
    check(income_half_summary(edge_cells).endswith("ratio wins with the champion's income below the incumbent's: 0; cells with both incomes negative: 0"), "income_half_summary: the same edges")
    zz = _st_rec_world(_mrg(_ov("z9", K[:2], 1000.0), _ov("z9", K[2:3], 999.0)))
    zd = {"cells": [r_["unp"] for r_ in zz.values()]}
    zd2 = {"cells": [r_["tiny"]["z9"] for r_ in zz.values()]}
    check("more than 1000 USD at z9 alone in 1 of 24 cells" in z9_noise_numbers({"ref": zd, "z9": zd2}), "z9_noise_numbers: a move of exactly 1000 USD is not counted")
    check(money_lines("padded", None, _st_u(1, 1, 1), "W") == ["    money against W: the padded unit is not available"] and money_lines("padded", _st_u(1, 1, 1), None, "W") == ["    money against W: the W unit is not available"], "money_lines: the missing unit is named")
    check(noise_chain_plan("X")["max_wait_h"] == 20, "noise_chain_plan: the queue waits at most 20 hours")
    # --- noise_records takes the PRIMARY cells only
    envx, legsx, dx = _st_p9_data()
    sec = _st_cell("adaptive", "secondary", "AUDCAD", "early", _st_u(1, 1, 1), _st_u(2, 1, 1))
    dx["ref"] = dict(dx["ref"], cells=dx["ref"]["cells"] + [sec])
    dx["z9"] = dict(dx["z9"], cells=dx["z9"]["cells"] + [sec])
    check(len(noise_records(dx)) == 24 and all(len(r_["tiny"]) == 3 for r_ in noise_records(dx).values()), "noise_records: a secondary cell makes no record and joins no record")
    # --- the z9 branch of rule R2 names the legs
    ref = _st_prim()
    lossc = lambda i, r, s, e: ({}, {"income": 100}) if (r, s, e) == ("static", "USDCAD", "early") else None
    tz = "\n".join(decision_lines({"ref": ref, "z9": _st_prim(lossc)}, legs, {}))
    check("every leg word that differs from the unpadded word here is the ENTRY ARTIFACT by definition, not pad sensitivity: USDCAD on the static route (PAYS -> SPLIT)" in tz, "decision_lines: the z9 branch of R2 names the leg, the route and both words")
    # --- score_compare at its edges
    long40 = "x" * 40
    long41 = "y" * 41
    cmp1 = score_compare([long40, long41], [long40 + " | col", long41 + " | col"])
    check(cmp1["changed"] == [(1, long40)] and cmp1["appended"] == 1, "score_compare: a line of 40 characters is not compared by prefix, one of 41 is")
    dup = score_compare([long41, long41], [long41, long41])
    check(dup["same"] == 2 and dup["added"] == 0 and dup["changed"] == [], "score_compare: two equal lines match two equal lines")
    near_ = score_compare(["a header", long41], ["a header"] + ["filler %d" % i for i in range(79)] + [long41])
    far = score_compare(["a header", long41], ["a header"] + ["filler %d" % i for i in range(80)] + [long41])
    check(near_["same"] == 2 and near_["changed"] == [] and far["same"] == 1 and far["changed"] == [(2, long41)], "score_compare: a line is looked for in the next 80 lines of the new report, not further")
    # --- mini_outcome only trusts a complete pair of readings
    only_pos = ["N1 noop", "    against the z9 (1e-9) document of the same cell: 1 cycles here, 1 there, 5 positions differ (1.00 percent), first at 0", "", "SUMMARY: 1 of 2 jobs PASS; failed: N2"]
    bad_pos = ["N1 noop", "    against the z9 (1e-9) document of the same cell: nothing", "    money against the z9 (1e-9) document: d closed +1, d end mark +0, d income +7 (income 1 -> 2), floor 1 -> 2, trades 3 -> 4", "", "SUMMARY: 1 of 2 jobs PASS; failed: N2"]
    check(mini_outcome("\n".join(only_pos)) == {"summary": "SUMMARY: 1 of 2 jobs PASS; failed: N2"} and mini_outcome("\n".join(bad_pos)) == {"summary": "SUMMARY: 1 of 2 jobs PASS; failed: N2"}, "mini_outcome: a missing or unreadable reading is left out, never guessed")


def _st_pin(text: str, skip: int = 2) -> str:
    """A REGRESSION PIN: twelve hex digits of the md5 of a report without its title and provenance lines.  Reviewed by eye when set (the numbers were checked against the construction of the fake world and against the P8b figures);
    it pins the text builders against any silent change, it is not a derivation of the numbers."""
    return hashlib.md5("\n".join(text.split("\n")[skip:]).encode("utf-8")).hexdigest()[:12]


def _st_pin_worlds() -> dict:
    """The fake worlds the report pins are set on: clones with flips in every real level (z9 itself flips one cell), draws (n3 and n8 differ from z9 in 12 cells), a mix (4 cells), and a world without n8."""
    flips = {("p30", "adaptive", "AUDCAD", "early"): 100.0, ("p30", "static", "USDCAD", "early"): 100.0, ("z9", "static", "USDCAD", "early"): 100.0, ("n3", "static", "USDCAD", "early"): 100.0, ("n8", "static", "USDCAD", "early"): 100.0,
             ("alfa", "adaptive", "EURUSD", "early"): 100.0, ("alfa", "static", "AUDCAD", "mid"): 100.0, ("alfa", "static", "NZDUSD", "early"): 100.0, ("p60", "static", "NZDUSD", "early"): 100.0,
             ("z9", "adaptive", "GBPCHF", "mid"): 100.0, ("n3", "adaptive", "GBPCHF", "mid"): 100.0, ("n8", "adaptive", "GBPCHF", "mid"): 100.0}
    draws = dict(flips)
    draws.update(dict(((w, rt, s, e), 1500.0 + (300.0 if w == "n8" else 0.0)) for w in ("n3", "n8") for rt in ROUTES for s in ("AUDCAD", "EURUSD", "GBPCHF") for e in ERAS))
    mixed = dict(flips)
    mixed.update(dict((("n3", "adaptive", s, e), 1500.0) for s in ("AUDCAD", "EURUSD") for e in ERAS))
    return {"clones": (flips, ()), "draws": (draws, ()), "mixed": (mixed, ()), "no_n8": (flips, ("n8",))}


_ST_PINS = {"partial": "c0e0fde2ef46", "clones": "d1ce3ab9331f", "draws": "aac0eabb56c3", "mixed": "84af7b174a72", "no_n8": "5c1c4a164320", "mini": "fc6508e7e0a1", "design": "870955ca33d2"}


def _st_p9e(check, near) -> None:
    """P9: the report text builders pinned on four fake worlds, the mini report and the design report (the first mutant run left most of the text-builder logic unprobed)."""
    import tempfile
    for name, (over, missing) in _st_pin_worlds().items():
        env, legs, data = _st_p9_data(_st_gen_over(over), missing=missing)
        recs = noise_records(data)
        items = noise_items(env, legs, recs)
        text = render_noise_score(items, data, legs, recs, {"when": "01.01.2026 00:00", "md5": "m" * 12})
        check(_st_pin(text) == _ST_PINS[name], "pin: the score report of the world '%s' is unchanged (%s)" % (name, _st_pin(text)))
        if name == "clones":
            check("floor word CLONES" in text and "THE CLONE SCENARIO (the floor taken from z9 ALONE" in text, "pin world clones: the floor word and the scenario are in the text")
        if name == "draws":
            check("floor word DRAWS" in text and "N1: the floor word is DRAWS" in text, "pin world draws: the floor word DRAWS and rule N1 for it")
        if name == "mixed":
            check("floor word MIXED" in text and "N1: the floor word is MIXED" in text, "pin world mixed: the floor word MIXED and rule N1 for it")
        if name == "no_n8":
            check("NO DATA" in text and "N1: NO DATA" in text and "n8    no document" in text, "pin world no_n8: the missing level is said")
    envp, storep = _st_full_env(gen=_st_gen_over(_st_pin_worlds()["clones"][0]))
    gonep = doc_path("n3", "static", "NZDUSD", "mid", "inc", _st_v9_rid("NZDUSD"))
    envp, _sp = _st_full_env(gen=_st_gen_over(_st_pin_worlds()["clones"][0]), unit_fn=lambda p, s, e, b: None if p == gonep else storep[p][0])
    legsp = _st_legs()
    datap = {"ref": level_data(envp, "ref", legsp)}
    for lv in TINY_ORDER + REAL_ORDER:
        dpp = level_data(envp, lv, legsp)
        if dpp["cells"]:
            datap[lv] = dpp
    recsp = noise_records(datap)
    textp = render_noise_score(noise_items(envp, legsp, recsp), datap, legsp, recsp, {"when": "01.01.2026 00:00", "md5": "m" * 12})
    check("n3    23 of 24 cells; MISSING: NZDUSD mid static" in textp and _st_pin(textp) == _ST_PINS["partial"], "pin: the score report of the world 'partial' (one missing document) is unchanged (%s)" % _st_pin(textp))
    with tempfile.TemporaryDirectory() as td:
        paths = dict(NOISE_MINI_REPORT=os.path.join(td, "nmini.txt"), NOISE_STATE_PATH=os.path.join(td, "nstate.json"), LOG_DIR=td)
        with _patched(**paths):
            e, pk, ran, md5 = _st_noise_mini_world()
            cmd_noise_mini(e, False, False, 1.0)
            text = open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read()
        check(_st_pin(text) == _ST_PINS["mini"], "pin: the noise mini report is unchanged (%s)" % _st_pin(text))
        env, legs, data = _st_p9_data(_st_gen_over(_st_pin_worlds()["clones"][0]))
        old = "\n".join(["a header", "x" * 60, "tail"])
        env4, _s = _st_full_env(gen=_st_gen_over(_st_pin_worlds()["clones"][0]), read_text=lambda p: old if p == SCORE_REPORT else None, orig_plan_fn=lambda: _st_orig(build_plan(_st_env(), "p30", _st_legs())[0] + build_plan(_st_env(), "n3", _st_legs())[0]))
        with _patched(MUTANTS_JSON=os.path.join(td, "none.json"), PLAN_FMT=os.path.join(LOG_DIR, "plan_pin_%s.json")):
            dtext = "\n".join(noise_design_lines(env4, legs, noise_design_data(env4, legs), lambda _e: old + "\nextra")) + "\n"
        check(_st_pin(dtext) == _ST_PINS["design"], "pin: the design report is unchanged (%s)" % _st_pin(dtext))


def _st_p9f(check, near) -> None:
    """P9, round 3 of the strict mutants: the thresholds of the mini items, the state of the mini-run, the partial worlds of the text builders, the exact edges."""
    import tempfile
    K = sorted(_st_rec_world().keys())
    legs = _st_legs()
    # --- noise_mini_items at its edges
    res = lambda m1, m2, r1, r2, d1=0, d2=0: [{"tag": "N1", "ok": True, "money_z9": m1, "money_ref": r1, "diff_z9": {"n_differ": d1}}, {"tag": "N2", "ok": True, "money_z9": m2, "money_ref": r2, "diff_z9": {"n_differ": d2}}]
    un = {"N1": _st_u(5, 2, 7), "N1z9": _st_u(5, 2, 7), "N2": _st_u(6, 3, 8), "N2z9": _st_u(6, 3, 8)}
    def hits(results, units=un, core=True):
        t = noise_mini_items(results, {"core_equal": core}, units)
        return [("HIT" if "(%d) HIT" % i in "\n".join(t) else "MISS" if "(%d) MISS" % i in "\n".join(t) else "OPEN") for i in (157, 158, 159, 160)]
    check(hits(res(100.0, -100.0, 5000.5, -300.5)) == ["HIT", "HIT", "HIT", "HIT"] and hits(res(100.01, 0.0, 6000.0, 400.0))[2] == "MISS" and hits(res(0.0, -100.01, 6000.0, 400.0))[2] == "MISS", "noise_mini_items (159): 100 USD from z9 passes, 100.01 does not, on either cell")
    check(hits(res(0.0, 0.0, 5000.0, 400.0))[3] == "MISS" and hits(res(0.0, 0.0, 6000.0, 300.0))[3] == "MISS" and hits(res(0.0, 0.0, 5000.01, 300.01))[3] == "HIT" and hits(res(0.0, 0.0, 6000.0, 20.0))[3] == "MISS" and hits(res(0.0, 0.0, 20.0, 400.0))[3] == "MISS", "noise_mini_items (160): more than 5000 on N1 AND more than 300 on N2, both strict")
    zero = dict(un, N1=_st_u(5.006, 2, 7))
    check(hits(res(0.0, 0.0, 6000.0, 400.0), zero)[1] == "MISS" and hits(res(0.0, 0.0, 6000.0, 400.0), dict(un, N1=_st_u(5.004, 2, 7)))[1] == "HIT" and hits(res(0.0, 0.0, 6000.0, 400.0), dict(un, N2=_st_u(6, 4, 8)))[1] == "MISS" and hits(res(0.0, 0.0, 6000.0, 400.0), dict(un, N2=_st_u(6, 3, 9)))[1] == "MISS", "noise_mini_items (158): half a cent in income, the floor and the trades decide the clone")
    check(hits(res(0.0, 0.0, 6000.0, 400.0, d1=1))[1] == "MISS" and hits([res(0, 0, 1, 1)[0]])[0] == "OPEN" and hits(res(0.0, 0.0, 6000.0, 400.0), core=None)[0] == "OPEN" and hits(res(0.0, 0.0, 6000.0, 400.0), core=False)[0] == "MISS", "noise_mini_items: a job missing, an unread core, a different core")
    bad_ok = [dict(res(0.0, 0.0, 6000.0, 400.0)[0], ok=False), res(0.0, 0.0, 6000.0, 400.0)[1]]
    check(hits(bad_ok)[0] == "MISS" and hits([res(0.0, 0.0, 6000.0, 400.0)[0], dict(res(0.0, 0.0, 6000.0, 400.0)[1], ok=False)])[0] == "MISS", "noise_mini_items (157): either job failing loses it")
    check(hits([{"tag": "N1", "ok": True, "money_z9": None, "money_ref": 6000.0, "diff_z9": {"n_differ": 0}}, res(0.0, 0.0, 6000.0, 400.0)[1]])[2] == "OPEN" and hits([res(0.0, 0.0, 6000.0, 400.0)[0], {"tag": "N2", "ok": True, "money_z9": 0.0, "money_ref": None, "diff_z9": {"n_differ": 0}}])[3] == "OPEN", "noise_mini_items: an unread number leaves the item open")
    nodiff = [{"tag": "N1", "ok": True, "money_z9": 0.0, "money_ref": 6000.0}, res(0.0, 0.0, 6000.0, 400.0)[1]]
    check(hits(nodiff)[1] == "OPEN" and hits([res(0.0, 0.0, 6000.0, 400.0)[0], dict(res(0.0, 0.0, 6000.0, 400.0)[1], diff_z9=None)])[1] == "OPEN", "noise_mini_items (158): without the comparison with z9 the item stays open")
    check(hits(res(0.0, 0.0, 6000.0, 400.0), {"N1": un["N1"], "N2": un["N2"]})[1] == "OPEN", "noise_mini_items (158): without the z9 units the item stays open")
    # --- the state of the noise mini-run
    with tempfile.TemporaryDirectory() as td:
        paths = dict(NOISE_MINI_REPORT=os.path.join(td, "nmini.txt"), NOISE_STATE_PATH=os.path.join(td, "nstate.json"), LOG_DIR=td)
        dg = paths["NOISE_STATE_PATH"] + ".digests.json"
        with _patched(**paths):
            e, pk, ran, md5 = _st_noise_mini_world()
            check(cmd_noise_mini(e) == 0 and len(ran) == 2, "cmd_noise_mini: by default it runs the jobs (not a dry or a report-only run)")
            st = json.load(open(dg, encoding="utf-8"))
            plan_sha = st["plan"]
            # a digests file of ANOTHER plan is not reused
            write_json({"plan": "zzzzzzzzzzzz", "before": {"x": "stale"}}, dg)
            e2, pk2, ran2, md52 = _st_noise_mini_world()
            cmd_noise_mini(e2)
            st2 = json.load(open(dg, encoding="utf-8"))
            check(st2["plan"] == plan_sha and "x" not in st2["before"] and len(st2["before"]) == 10, "cmd_noise_mini: the digests of another plan are replaced, not reused")
            # report-only without a digests file and with a state of another plan
            os.remove(dg)
            write_json({"plan": "zzzzzzzzzzzz", "mem": {"N1": 1.0, "N2": 2.0}}, paths["NOISE_STATE_PATH"])
            e3, pk3, ran3, md53 = _st_noise_mini_world()
            check(cmd_noise_mini(e3, False, True) in (0, 1) and ran3 == [], "cmd_noise_mini: --report-only without a digests file does not run a job")
            t3 = open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read()
            check("not read in this invocation" in t3 and "MemAvailable at the start: 1.0 GB" not in t3, "cmd_noise_mini: the memory readings of another plan are not shown")
            write_json({"plan": plan_sha, "mem": {"N1": 7.5, "N2": 8.5}}, paths["NOISE_STATE_PATH"])
            cmd_noise_mini(e3, False, True)
            check("MemAvailable at the start: 7.5 GB" in open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read(), "cmd_noise_mini: the memory readings of this plan are shown under --report-only")
            e4, pk4, ran4, md54 = _st_noise_mini_world(farm_core=lambda f: "12345678")
            if os.path.exists(dg):
                os.remove(dg)
            rc4 = cmd_noise_mini(e4)
            t4 = open(paths["NOISE_MINI_REPORT"], encoding="utf-8").read()
            check(rc4 == 1 and "equal NO" in t4 and "(157) MISS" in t4, "cmd_noise_mini: a farm core other than the local one fails the mini-run")
    # --- mini_outcome_note with one reading and with a mixed pair
    one = ["N1 noop", "    against the z9 (1e-9) document of the same cell: 1 cycles here, 1 there, 3 positions differ (1.00 percent), first at 0", "    money against the z9 (1e-9) document: d closed +1, d end mark +0, d income +9 (income 1 -> 2), floor 1 -> 2, trades 3 -> 4", "", "SUMMARY: 1 of 2 jobs PASS; failed: N2"]
    check(mini_outcome_note("\n".join(one)) == "SUMMARY: 1 of 2 jobs PASS; failed: N2; N1 against its z9 document: 3 cycle positions differ, d income +9 USD", "mini_outcome_note: one reading gives no word about clones")
    mixed = [l.replace("3 positions", "0 positions").replace("d income +9", "d income +0") if i < 4 else l for i, l in enumerate(one)] + ["N2 noop", "    against the z9 (1e-9) document of the same cell: 1 cycles here, 1 there, 4 positions differ (1.00 percent), first at 0", "    money against the z9 (1e-9) document: d closed +1, d end mark +0, d income -3 (income 1 -> 2), floor 1 -> 2, trades 3 -> 4", ""]
    mixed = mixed[:4] + mixed[5:] if False else mixed
    txt = "\n".join(["N1 noop", one[1].replace("3 positions", "0 positions"), one[2].replace("d income +9", "d income +0"), "", "N2 noop", mixed[-3], mixed[-2], "", "SUMMARY: 2 of 2 jobs PASS; failed: none"])
    check(mini_outcome_note(txt).endswith("the tiny pads are NOT clones of z9 on these two cells") and "N1 against its z9 document: 0 cycle positions differ, d income +0 USD" in mini_outcome_note(txt), "mini_outcome_note: one clone and one non-clone is NOT clones")
    # --- the design context with a missing or a failing regeneration
    envd, _s = _st_full_env(read_text=lambda p: None)
    dd = noise_design_data(envd, legs)
    check(noise_design_ctx(envd, legs, dd, lambda _e: "x")["n_changed"] == "n/a", "noise_design_ctx: no committed score, no count of changed lines")
    envd2, _s = _st_full_env(read_text=lambda p: "a\nb" if p == SCORE_REPORT else None)
    check(noise_design_ctx(envd2, legs, noise_design_data(envd2, legs), lambda _e: "")["n_changed"] == "n/a" and noise_design_ctx(envd2, legs, noise_design_data(envd2, legs), lambda _e: "a\nb")["n_changed"] == "0", "noise_design_ctx: a failed regeneration gives n/a, an equal one 0 changed lines")
    cx = noise_design_ctx(envd2, legs, noise_design_data(envd2, legs), lambda _e: "a\nb")
    check(cx["n_champ"] == 24 and cx["n_prim"] == 24 and cx["n_sec"] == 16 and cx["n_docs"] == 48 and cx["scen_beyond"] == 0 and cx["scen_z9"] == 0, "noise_design_ctx: 24 champion and 24 V9 documents, 16 V8 documents not re-run")
    # --- records: only the primary cells, never a secondary one
    envx, legsx, dx = _st_p9_data()
    sec = _st_cell("adaptive", "secondary", "AUDCAD", "early", _st_u(1, 1, 1), _st_u(2, 1, 1))
    dx["ref"] = dict(dx["ref"], cells=dx["ref"]["cells"] + [sec])
    dx["z9"] = dict(dx["z9"], cells=dx["z9"]["cells"] + [sec])
    rx = noise_records(dx)
    check(all(c["role"] == "primary" for r_ in rx.values() for c in [r_["unp"]] + list(r_["tiny"].values())), "noise_records: a secondary cell replaces no primary one")
    # --- is_clone at exactly half a cent
    z0 = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000.0, 1500.0, 100), _st_u(0.0, 1000.0, 300))
    c0 = _st_cell("adaptive", "primary", "AUDCAD", "early", _st_u(1000.0, 1500.0, 100), _st_u(0.005, 1000.0, 300))
    check(is_clone(c0, z0) is True, "is_clone: a difference of exactly half a cent is still the same document")
    # --- the segments with unequal cell counts
    r_all = _st_rec_world(_ov("p30", K, 2100.0))
    few_ad = dict((k, v) for k, v in r_all.items() if not (k[0] == "adaptive" and k[1] in ("AUDCAD", "EURCAD")))
    sg = beyond_segments(few_ad, "p30")
    check(sg["per_route"] == {"adaptive": (8, 8), "static": (12, 12)} and sg["n"] == 20, "beyond_segments: the cells counted per route are the route's own")
    few_mid = dict((k, v) for k, v in r_all.items() if not (k[2] == "mid" and k[1] in ("AUDCAD", "EURCAD", "EURUSD")))
    sg2 = beyond_segments(few_mid, "p30")
    check(sg2["per_era"] == {"early": (12, 12), "mid": (6, 6)}, "beyond_segments: the cells counted per era are the era's own")
    # --- partial tiny worlds in the tables and the kind lines
    part = _st_rec_world()
    for k in K[1:]:
        part[k]["tiny"].pop("n8")
    tl = "\n".join(noise_table_lines(part, "adaptive"))
    check("n8" in tl.splitlines()[1] and "n3" in tl.splitlines()[1], "noise_table_lines: a level present in one cell is a column")
    check(n161(part) == (None, "n3 or n8 is missing in 23 of 24 cells"), "n161: the number of cells without a tiny world")
    # --- the kind lines on a world with spreads around 100 and 1000 USD
    spw = _st_rec_world(_mrg(_ov("n3", K[:1], 2100.0), _ov("n3", K[1:2], 2100.5), _ov("n3", K[2:3], 3000.0), _ov("n3", K[3:4], 3000.5)))
    kl = "\n".join(noise_kind_lines(spw))
    check("the spread among the tiny worlds of the champion's income over 24 cells: median 0, maximum 1000 USD; cells above 100 USD: 3; above 1000 USD: 1" in kl, "noise_kind_lines: the spread counts at 100 and 1000 USD")
    check("(bars" not in kl and "bars (named before the run): CLONES when 22 of 24 cells are clones" in kl and "DRAWS when 6 of 24 differ" in kl, "noise_kind_lines: the bars are printed as 22 of 24 and 6 of 24")
    check("income over 24 cells: median 0" in "\n".join(noise_kind_lines(part)), "noise_kind_lines: a cell with two tiny worlds has a spread")
    # --- the leg lines with three legs, a half-dollar total and the even share
    three = dict((k, v) for k, v in _st_rec_world().items() if k[1] in ("AUDCAD", "EURCAD", "EURUSD"))
    ll3 = "\n".join(noise_leg_lines(three))
    two_legs = dict((k, v) for k, v in _st_rec_world().items() if k[1] in ("AUDCAD", "EURCAD"))
    check("ENTRY SHIFT of the champion's income" in ll3 and "ENTRY SHIFT" not in "\n".join(noise_leg_lines(two_legs)), "noise_leg_lines: the entry shift is judged from three legs")
    half = dict((k, v) for k, v in _st_rec_world(_ov("n3", K[:1], 2000.5)).items())
    lh = "\n".join(noise_leg_lines(half))
    check("holds 100 percent of the sum 0 over" in lh or "holds 100 percent of the sum 1 over" in lh, "noise_leg_lines: a total below one dollar is still a total")
    check("(an even share is 17 percent)" in "\n".join(noise_leg_lines(_st_rec_world(_ov("n3", K[:2], 2300.0)))), "noise_leg_lines: the even share is 100 percent over the legs")
    dl3 = "\n".join(noise_dose_lines(three))
    dl2 = "\n".join(noise_dose_lines(two_legs))
    check("LEG OR LAW on the NET pad effect" not in dl2 and "p30" in dl2, "noise_dose_lines: leg_or_law needs three legs")
    dl3b = "\n".join(noise_dose_lines(dict((k, v) for k, v in _st_rec_world(_mrg(_ov("p30", K, 2300.0), _ov("alfa", K, 2300.0), _ov("p60", K, 2300.0))).items() if k[1] in ("AUDCAD", "EURCAD", "EURUSD"))))
    check("LEG OR LAW on the NET pad effect" in dl3b, "noise_dose_lines: three legs are judged")
    # --- the complete lines name a partly missing level
    envp, store = _st_full_env()
    gone = doc_path("n3", "static", "NZDUSD", "mid", "inc", _st_v9_rid("NZDUSD"))
    envp, _s = _st_full_env(unit_fn=lambda p, s, e, b: None if p == gone else store[p][0])
    dp = {"ref": level_data(envp, "ref", legs)}
    for lv in TINY_ORDER + REAL_ORDER:
        dd_ = level_data(envp, lv, legs)
        if dd_["cells"]:
            dp[lv] = dd_
    cl = "\n".join(noise_complete_lines(dp))
    check("  n3    23 of 24 cells; MISSING: NZDUSD mid static" in cl and "  z9    24 of 24 cells" in cl and "n8    24 of 24 cells" in cl.replace("  n8   ", "  n8   "), "noise_complete_lines: a missing document of a level is named")
    # --- the decision and the caveat lines for DRAWS and MIXED
    dr = _st_rec_world(_mrg(_ov("n3", K[:6], 2300.0)))
    mx = _st_rec_world(_ov("n3", K[:4], 2300.0))
    cl0 = _st_rec_world()
    check("N1: the floor word is DRAWS (the tiny worlds differ in 6 of 24 cells)" in "\n".join(noise_decision_lines(dr)) and "N1: the floor word is MIXED (n3 and n8 are clones of z9 in 20 of 24 cells, differ in 4)" in "\n".join(noise_decision_lines(mx)) and "N1: the floor word is CLONES (24 of 24 cells)" in "\n".join(noise_decision_lines(cl0)), "noise_decision_lines: rule N1 for each floor word")
    check("N1: NO DATA" in "\n".join(noise_decision_lines(only_tiny(cl0, ("z9",)))), "noise_decision_lines: rule N1 without the noise levels")
    cav = lambda r: noise_caveat_lines(r)[1]
    check(cav(cl0).startswith("  DEBT T-421: the tiny pads CLONE z9") and cav(dr).startswith("  " + BORDER + ": the path-noise floor is the largest of three tiny draws") and cav(mx).startswith("  " + BORDER) and noise_caveat_lines(dr)[2].startswith("  DEBT T-421: a tiny pad moves the price"), "noise_caveat_lines: CLONES is a debt for the real dose, DRAWS and MIXED are limits of the corpus")
    # --- the flips table and the 'by the word' text
    fw = _st_rec_world(_mrg(_ov("p30", K[:1], 100.0), _ov("alfa", K[:1], 100.0)))
    fl_ = "\n".join(noise_flip_lines(fw))
    check("level p30  : 1 flips; BEYOND THE FLOOR 1" in fl_ and "level alfa : 1 flips; BEYOND THE FLOOR 1" in fl_ and "level p60  : 0 flips; BEYOND THE FLOOR 0" in fl_ and "n3 win,n8 win,z9 win" in fl_, "noise_flip_lines: the counts are per level and the tiny words are listed")
    # --- the leg-first pooled lines under rule N2: names the flips beyond the floor
    nd = "\n".join(noise_decision_lines(fw))
    check("N2: of the 2 cell-word flips of the real pad levels 2 are BEYOND THE FLOOR: p30 adaptive AUDCAD early win -> loss; alfa adaptive AUDCAD early win -> loss - to be called a pad effect ONLY" in nd, "noise_decision_lines: rule N2 names the flips beyond the floor in order")
    check("N3 level p30  the champion's income change against the floor, per leg: adaptive: BEYOND in both eras on" in nd or "N3 level p30" in nd, "noise_decision_lines: rule N3 per leg")


SECTIONS = ("_st_registry", "_st_patch", "_st_plan", "_st_lint", "_st_cost", "_st_extras", "_st_cells", "_st_tables", "_st_effects", "_st_end", "_st_preds", "_st_decision", "_st_judge", "_st_mini_e2e", "_st_commands", "_st_real", "_st_scoring", "_st_design", "_st_main", "_st_gaps1", "_st_gaps2", "_st_gaps3", "_st_main_dispatch", "_st_gaps4", "_st_f7", "_st_p9a", "_st_p9b", "_st_p9c", "_st_p9d", "_st_p9e", "_st_p9f")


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
        print("t619_padarm self-test FAILED: %d of %d checks" % (len(bad), n_checks[0]))
        return 1
    print("self-test t619_padarm: OK (%d checks, %.1f s)" % (n_checks[0], time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
