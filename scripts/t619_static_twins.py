#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from run documents (t513-style units through t613_stage1.load_unit with this module's own money function), not through scripts/verdict_table.py; each one is PAIRED (an arm against its control of the SAME route and window), DECOMPOSED (closed profit, drain pieces and end mark apart as differences, floor apart as a ratio of two positive floors) and carries a trades column
# rank:ok - no candidate is ranked: the picks of the mini-run are mechanical rules on counts (largest cycle difference of the adaptive twin, largest basket count deeper than the old stop) that choose WHICH job proves the path first, never a performance ranking; every other sorted() orders printed lines
"""T-619 P8a: THE STATIC TWINS OF THE ADAPTIVE-ONLY LEVER VERDICTS - plans, lint, cost, judged mini-run, launchers, scorers and the guarded chain.

WHY (docs/tasks.yaml T-619 p6b_result_1027, p3_result_1027, p2_result_1026; CLAUDE.md 'the unit of evidence is the LEG').  The live bots run the STATIC route (--static-mode, use_adx_gate False).  On 27.10 three adaptive results
changed on the static route (the step lever removes MORE hangs, the lot cap loses in 4 of 10 cells instead of 8, the gate 'off' loses 8 of 14 cells).  Two verdict families still owe their static twin:
  A  (owner T-594)  the 71 STAGE-1 ARM DOCUMENTS of T-594 / T-608 (cap 13, cap2 14, cap3 14, gF 14, gH 14, pause 1, tpause 1; 7 pairs x early / mid history eras; logs/t485_hist/t514) re-run on the STATIC route on the farm
                    history path, each against the static noop control of the SAME cell run in the same launch (14 controls); judged PAIRED per cell with the yearly-ratio tie band 0.02, money as DIFFERENCES (closed profit, the drain
                    pieces of the riskoff arms and the end mark apart), floor, trades, baskets of 365 days or more, stuck days, per LEG first (scripts/leg_or_law.py), the adaptive word of the same cell beside the static word.
                    AMENDMENT 28.10 (mini-run 1, M2): the engine REFUSES the static twin of the 28 gF / gH documents (they carry riskoff windows: run_fixed_pass, force_static would switch them off without a word); plan arms is
                    therefore 14 static controls + 43 arms (cap 13, cap2 14, cap3 14, pause 1, tpause 1) = 57 jobs, and the T-594 gate verdicts are adaptive-only by construction (a limit of the corpus, said in every report).
  B  (owner T-616)  the MID ERA (2015-01-20..2022-05-01) of the S1n complement: the 9 dropped parents (adaptive route) and the 36 static-flat parents (static route) of plan s1n_cure, 45 arm rows with their same-launch parents.
                    The early-era identities (T-619.9: 9 of 9 and 36 of 36) confirmed the lot ARITHMETIC, because the rows were chosen where the changed path is unreachable.  INFORMATIVE is therefore defined here on the FIRST CHANGED
                    KNEE (the shallowest knee at which the arm's lot ladder differs from the parent's, at the static factor or at any factor of the adaptive envelope), not on baskets deeper than the old stop; the scorer prints how many
                    rows are informative on it.  For the candidate set as the rules give it that number is 0 BY CONSTRUCTION (the ladder is the same at every tested factor): the mid era then tests the determinism of the engine and the
                    claim that the stop field changes nothing but the lot ladder on a LONGER history (more and deeper baskets), and it says so.

DEFINITIONS (fixed before any outcome existed)
  ROUTE       STATIC = static True in the row (the farm worker adds use_adx_gate False and --static-mode, exactly as run_history does); ADAPTIVE = static False.  The farm document name carries NO route, so a static and an adaptive
              document of one arm never share a sub-directory here: A uses sub t619sa (static only), B uses t619sb (adaptive) and t619sc (static).
  CONTROL     A: the static noop of the SAME cell on the document's own champion card, run in this launch (the S1e static noop documents of 12 of the 14 cells are the SECOND column: a core-drift check, and the NZDUSD cells have none).
  IDENTICAL   two documents are identical when their cycle lists are equal position by position (canonical JSON of every cycle row); cycles present in one list only are counted as a multiset difference (a moved cycle is ONE cycle
              in the list of the old and ONE in the list of the new document, so the number of cycles that differ is the larger of the two counts, never their sum).
  BASKET      a cycle of 365 days or more (an open cycle counts at its age at the tape end); STUCK DAYS = days beyond day 180 (t612 definitions).
  MONEY       income = closed profit + DRAIN + end mark.  CLOSED = the profit of the cycles closed inside the window; DRAIN = the realized pieces of a riskoff drain (gH) booked on a cycle that is still open at the window end
              (zero for every other arm); END MARK = the floating result at the last hour of the window (the 'terminal' of t508_floor_levers.measure).  The earlier scorers computed 'end mark' as income minus closed profit, which for gH
              holds the drain pieces (p1_result_1026 owed fix); here the three are apart.  The floor is the piggy-bank floor of t508 (a positive number; a ratio of two floors, never a ratio across negative medians).
  VERDICT     scripts/t594_age_report.py tie_verdict of the yearly ratio (income per year per unit of floor) of the arm against the control of its own route and window, tie band 0.02 of the larger ratio, at least 0.005.
  INFORMATIVE a row is informative on the FIRST CHANGED KNEE when the arm's lot ladder differs from the parent's at some knee k1 (static: the config's own factor; adaptive: any factor of the envelope the engine can put in force)
              AND at least one basket of the parent document opened knee k1 on a side whose ladder differs there.  A row whose ladder never differs has no first changed knee and is NOT informative.
  UNIT        THE LEG (CLAUDE.md 24.10): every table is per leg first and per era inside; a pooled count is a reference; the arms of one cell share ONE price path, the legs of one era share currencies: a sign test over cells is
              anti-conservative and says so.  Segments of every effect claim: the tape-start half-year share, leave-one-pair-out, the few blocks that carry it.

COMMANDS (exit codes: 0 ok, 2 lint / farm refusal / failed judge, 3 memory gate, 4 code gate)
    python -X utf8 scripts/t619_static_twins.py --self-test
    python -X utf8 scripts/t619_static_twins.py --plan arms|mid [--write]            # emit (logs/t619/twins/plan_*.json), print sizes, notes and the lint; --write writes the file only if the lint is clean
    python -X utf8 scripts/t619_static_twins.py --check-plan arms|mid                # the full lint and the equality with the plan the rules give now (no ssh)
    python -X utf8 scripts/t619_static_twins.py --cost                               # jobs, worker-hours, wall hours, memory fleet per stage and era
    python -X utf8 scripts/t619_static_twins.py --mini [--dry] [--wait-hours H]      # the judged mini-run: 7 jobs ONE AT A TIME -> docs/reports/T619_static_twins_mini.txt (SUMMARY: 7 of 7 jobs PASS)
    python -X utf8 scripts/t619_static_twins.py --launch arms|mid [--stage N] [--era early|mid] [--dry] [--wait-hours H]
    python -X utf8 scripts/t619_static_twins.py --progress
    python -X utf8 scripts/t619_static_twins.py --score arms|mid [--out PATH]        # per-leg tables, predictions by their text, segments, typed caveats
    python -X utf8 scripts/t619_static_twins.py --chain [--write]                    # logs/chains/T619_static_twins_chain_plan.json (+ the optional chain)
    python -X utf8 scripts/t619_static_twins.py --design [--out PATH]                # docs/reports/T619_static_twins_design.txt

Provenance: written 28.10.2026, package P8a of the five-day plan T-619; this module imports ONLY stable lower layers (t613_stage1, t613_variants, t614_farm_hist, t514_lever_tournament, t508_floor_levers,
t594_age_report, leg_or_law, t363_geometry) and COPIES the helpers it needs from the T-619 instruments of 25-27.10 (each copy names its source line), because those instruments are edited by another builder.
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

import t613_stage1 as S1                          # noqa: E402 - the model (never edited): rows, plan lint, units and their cache, the launcher with its memory-sized fleet
import t613_variants as V                         # noqa: E402 - the memory gate, the mini flow, the core line, the retry, the raised-stop formula (never edited)
import t514_lever_tournament as K                 # noqa: E402 - the arm definitions, adjusted_leg, the champion card config (never edited)
import t508_floor_levers as T508                  # noqa: E402 - the piggy-bank machine (measure) (never edited)
import t594_age_report as AR                      # noqa: E402 - tie_verdict (never edited)
import leg_or_law as LL                           # noqa: E402 - the word per leg effect vector (never edited)

T, T14, W = S1.T, S1.T14, S1.W
PROV = S1.PROV                                    # the Cyrillic word the T-612 report opens its second line with
BORDER = "ГРАНИЦА КОРПУСА"                        # the typed caveat words (CLAUDE.md: a caveat is a DEBT with an owning task id, or these)
SCHEMA = 1
OWNER = "T-619"
DEBT_OWNER = {"arms": "T-594", "mid": "T-616"}
EXPECT_CORE = V.EXPECT_CORE                       # core_sha256()[:8] of the engine the documents are meant to be made on
MIN_AVAIL_GB = V.MIN_AVAIL_GB
MINI_WAIT_H = V.MINI_WAIT_H
ERAS = tuple(S1.ERAS)
SIDES = ("buy", "sell")
STOP = S1.STOP                                    # mult_stop_base
canon = W.canon
ge, le, _f = S1.ge, S1.le, S1._f
EPS = S1.EPS
TIE = AR.TIE                                      # 0.02

PLAN_NAMES = ("arms", "mid")
LOG_DIR = os.path.join(ROOT, "logs", "t619", "twins")
PLAN_PATH = {"arms": os.path.join(LOG_DIR, "plan_arms.json"), "mid": os.path.join(LOG_DIR, "plan_mid.json")}
UNIT_DIR = os.path.join(LOG_DIR, "units")
REFUSED_PATH = os.path.join(LOG_DIR, "refused_arms.json")      # the documented refusals of plan arms (the 28 gate documents the engine refuses to run on the static route): written with the plan, read by the scorer and the design
STATE_PATH = os.path.join(LOG_DIR, "mini_state.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T619_static_twins_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T619_static_twins_score_%s.txt")
DESIGN_REPORT = os.path.join(ROOT, "docs", "reports", "T619_static_twins_design.txt")
CHAIN_FILES = {"main": os.path.join(ROOT, "logs", "chains", "T619_static_twins_chain_plan.json"), "optional": os.path.join(ROOT, "logs", "chains", "T619_static_twins_optional_chain_plan.json")}
T514_DIR = os.path.join(ROOT, "logs", "t485_hist", "t514")
S1N_PLAN = os.path.join(ROOT, "logs", "t619", "plan_s1n_cure.json")
DEBTS2_PLAN = os.path.join(ROOT, "logs", "t619", "debts2", "plan_hist.json")

SUB_A, KIND_A = "t619sa", "tw1"                   # the static twins of the 43 arms that have one and their 14 controls (farm documents logs/t614_farm_pool/t619sa)
SUB_B1, SUB_B2, KIND_B = "t619sb", "t619sc", "tw2"      # B: adaptive parents + arms (t619sb), static parents + arms (t619sc): one sub per route, a farm document name carries no route
SUBS = (SUB_A, SUB_B1, SUB_B2)
SUB_ADAPTIVE_TWIN = "t514"                        # the adaptive farm re-runs of the 85 documents (T-619 t594_docs, core 41c36b9f): the adaptive column of A
SUB_S1E = "s1e"                                   # the static champion noop documents of the history eras (12 of the 14 cells)

A_LEGS = ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF", "EURCAD", "GBPCAD", "NZDCHF")      # t514_lever_tournament.LEGS, the seven legs of T-508 / T-590 (NZDUSD is NOT a pair of T-613)
A_ARMS = ("cap", "cap2", "cap3", "gF", "gH", "pause", "tpause")
A_CONTROL = "noop"
#: AMENDMENT of 28.10 (mini-run 1, M2): the ENGINE REFUSES the static twin of an arm that carries riskoff windows (run_fixed_pass: force_static=True would switch the windows off without a word), so the 28 documents of gF and gH
#: have NO static twin on the history path; they stay in the saved index (their adaptive column is a fact to compare with) and are listed as documented refusals, never as launched rows
A_REFUSED_ARMS = ("gF", "gH")
A_STATIC_ARMS = ("cap", "cap2", "cap3", "pause", "tpause")      # the arms that have a static twin: 43 documents
A_BY_ARM = {"cap": 13, "cap2": 14, "cap3": 14, "pause": 1, "tpause": 1}
A_REFUSED_BY_ARM = {"gF": 14, "gH": 14}
A_EXPECT = {"arm": 43, "control": 14}
A_WORD_ARMS = ("cap", "cap2", "cap3")      # the arms with a static cell in every leg-era (pause / tpause have ONE cell: no leg word); gF / gH have no static twin
FAMILY = {"cap": "ladder", "cap2": "ladder", "cap3": "ladder", "gF": "riskoff", "gH": "riskoff", "pause": "pause", "tpause": "pause"}
STAGE_A = {"tw_ctl": 1, "tw_arm": 2}
STAGE_NAME_A = {1: "A the 14 static noop controls (7 pairs x early / mid)", 2: "A the 43 static arm documents (cap, cap2, cap3, pause, tpause)"}

B_LEGS = tuple(S1.PAIRS)                          # AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY
B_EXPECT = {"dropped": 9, "flat": 36}             # the counts of T-616 (corrected drop rule 9, old static rule 36); the 9 are a subset of the 36
B_ERA = "mid"
STAGE_B = {"mid_a_ctl": 1, "mid_a_arm": 1, "mid_s_arm": 2, "mid_s_ctl_own": 2, "mid_s_ctl_chk": 3}
STAGE_NAME_B = {1: "B the 9 adaptive mdp arms of the dropped parents + their 9 adaptive farm parents (mid)", 2: "B the 36 static mdp arms + the 10 static parents no farm document serves (mid)",
                3: "B (check) the 26 static parents an s19 farm document serves, re-run in this launch (mid)"}
HIST_REQUIRED = ("sym", "era", "arm", "config_patch", "static", "interleaved", "sub", "kind", "part", "stage", "champion", "catalog", "run_id")
BAR_PCT = 12.0                                    # the 'material' effect of a leg in percent of the control's baskets (the project's bar of T-618)
BAR_RATIO = 0.05                                  # the 'material' effect of a leg in yearly-ratio units (income per year per unit of floor): about 5 to 10 percent of a champion's ratio
NEW_PAIR_ARMS_NOTE = "NZDUSD has no S1e static noop: its two static controls are the first static history runs of that champion"

START_S = 45.0                                    # the farm scheduler starts one history job per 45 s (t614_farm_worker.RAMP_S)
FARM_GB, RESERVE_GB, SLOT_CAP = 188.0, 20.0, 10
FLEET_CAP = {"early": S1.EARLY_FLEET, "mid": S1.MID_FLEET}
DEFAULT_S = {"early": 150.0, "mid": 330.0}        # worker seconds of a history job when no sidecar measured it
MINI_N = 7
MINI_TAGS = tuple("M%d" % i for i in range(1, MINI_N + 1))
MINI_MIN_DIFF = 0.01                              # a changed path must differ from its reference in at least this share of the cycle positions
MINI_H = 0.7                                      # the judged mini-run: 7 jobs one at a time (five early 110-170 s and the NZDUSD pause 735 s, two mid ~240 s: 35 minutes measured in run 1) plus the ssh, warm-up and memory-gate overhead


def say(msg):
    print(msg)
    sys.stdout.flush()


def rel(path: str) -> str:
    """The path relative to the repository with forward slashes (the path itself when it lies on another drive)."""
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
    """Copy of t619_small_debts.num (:154)."""
    return "n/a" if x is None else ("%d" % x if float(x) == int(x) else "%.1f" % x)


def pct(x, nd: int = 1) -> str:
    return "n/a" if x is None else ("%." + str(nd) + "f") % (100.0 * x)


def champ_text(cat, rid) -> str:
    return "%s/%s" % (cat, str(rid)[:8])


def mdp_name(par: str) -> str:
    """'f_a9af7bff' -> 'mdp_a9af7bff': the arm name of the raised-stop arm of a parent (as the plan s1n_cure spells it; copy of t619_debts2.mdp_name :270)."""
    return "mdp_%s" % par.split("_", 1)[1]


def cycles_of(doc) -> list:
    return list((doc or {}).get("cycles_raw") or [])


def compare_cycles(old: list, new: list) -> dict:
    """Two cycle lists: position by position (identical = every cycle row equal) and as multisets (the cycles present in one list and not in the other).  Copy of t619_small_debts.compare_cycles (:180) with ONE
    change that answers an owed fix (p1_result_1026): 'n_moved' is the number of cycles that differ = the LARGER of the two multiset counts (a moved cycle is one cycle only-old and one only-new, never two)."""
    ca, cb = collections.Counter(canon(c) for c in old), collections.Counter(canon(c) for c in new)
    ro, rn = dict((canon(c), c) for c in old), dict((canon(c), c) for c in new)
    only_old = [ro[k] for k, n in sorted((ca - cb).items()) for _ in range(n)]
    only_new = [rn[k] for k, n in sorted((cb - ca).items()) for _ in range(n)]
    pos = S1.cycle_diff(old, new)
    return {"n_old": len(old), "n_new": len(new), "only_old": only_old, "only_new": only_new, "n_only_old": len(only_old), "n_only_new": len(only_new), "n_moved": max(len(only_old), len(only_new)),
            "n_differ": pos["n_differ"], "first": pos["first"], "identical": pos["n_differ"] == 0 and len(old) == len(new)}


def share_differ(c: dict):
    """The share of the cycle positions that differ between two documents (the larger list is the denominator); None when both are empty."""
    n = max(c["n_old"], c["n_new"])
    return (c["n_differ"] / float(n)) if n else None


@contextlib.contextmanager
def widened(subs=(), pairs=(), eras=()):
    """The lint of t613_stage1 refuses a sub, a pair or an era it does not know; the ones of these plans are added to the module for the duration of one call and put back (copy of t619_small_debts.widened :215)."""
    old = (S1.SUB, S1.PAIRS, S1.ERAS)
    S1.SUB = dict(old[0], **dict((s, s) for s in subs))
    S1.PAIRS = tuple(old[1]) + tuple(p for p in pairs if p not in old[1])
    S1.ERAS = tuple(old[2]) + tuple(e for e in eras if e not in old[2])
    try:
        yield
    finally:
        S1.SUB, S1.PAIRS, S1.ERAS = old


def rows_equal(a: list, b: list) -> list:
    """The problems of two plans that must be the same: rows only in one, rows that differ (compared as canonical JSON).  Copy of t619_small_debts.rows_equal (:231)."""
    def key(r):
        return (r.get("kind"), r.get("sym"), r.get("era"), r.get("sub"), r.get("arm"))
    ka, kb = dict((key(r), r) for r in a), dict((key(r), r) for r in b)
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


# ============================================================================== the lot-ladder arithmetic (copies of t616_dropfix, with the source lines named)

#: the names of the two bounds of the adaptive factor, joined from a prefix and a suffix on purpose (t616_dropfix.py:144-147): scripts/fields_glossary.py counts a module as a READER of every config field whose name
#: occurs in it as text
F_PREFIX = "multi_lots_factor_"
F_MIN, F_MAX = F_PREFIX + "min", F_PREFIX + "max"
V_STEP = 0.01                                     # the grid of vol_ratio the corrected rule walks (t616_dropfix.py:100)
LOT_FIELDS = ("lots", "multi_lots_level1", "multi_lots_level2", "multi_lots_level2_corr", "multi_lots_level3", "multi_lots_level3_corr", "mult4", "mult4_add", "mult_stop", "max_lot", "max_open_orders")      # :193
_DEFAULTS = {}
_LADDER_CACHE = {}


def sup_defaults() -> dict:
    """{field: default} of SupervisorConfig (copy of t616_dropfix.sup_defaults :151): the bounds of the adaptive factor are read from the class the engine's own policy reads, not typed here."""
    if not _DEFAULTS:
        import dataclasses
        from python_bridge.config import SupervisorConfig
        _DEFAULTS.update((f.name, f.default) for f in dataclasses.fields(SupervisorConfig) if f.default is not dataclasses.MISSING)
    return _DEFAULTS


def bound(cfg: dict, name: str):
    """The field of the card config when it carries one (not None), else the SupervisorConfig default (t616_dropfix.bound :160)."""
    v = (cfg or {}).get(name)
    return sup_defaults()[name] if v is None else v


def factor_envelope(f0: float, vmin: float = 0.5, vmax: float = 3.0, fmin: float = 1.0, fmax: float = 3.0, probe: bool = False, pcm: float = 0.5, step: float = V_STEP) -> list:
    """The sorted distinct factors the adaptive route can put in force for a base factor f0 (copy of t616_dropfix.factor_envelope :166): clamp(f0 / sqrt(vol_ratio), fmin, fmax) rounded to 3 decimals over the vol_ratio
    grid vmin..vmax; with the probe on the cut factor clamp(f x pcm, fmin, fmax) is a second member."""
    n = max(1, int(round((vmax - vmin) / step)))
    out = set()
    for i in range(n + 1):
        v = vmin + (vmax - vmin) * i / n
        f = min(fmax, max(fmin, f0 / math.sqrt(v)))
        out.add(round(f, 3))
        if probe:
            out.add(round(min(fmax, max(fmin, f * pcm)), 3))
    return sorted(out)


def base_factor(cfg: dict, side: str) -> float:
    return float(cfg.get("multi_lots_factor_base_%s" % side) or 1.0)


def envelope_of(cfg: dict, side: str, step: float = V_STEP) -> list:
    """The factors of one side's envelope (copy of t616_dropfix.envelope_of :185)."""
    return factor_envelope(base_factor(cfg, side), float(bound(cfg, "vol_ratio_min")), float(bound(cfg, "vol_ratio_max")), float(bound(cfg, F_MIN)), float(bound(cfg, F_MAX)),
                           bool(bound(cfg, "use_probe")), float(bound(cfg, "probe_cut_multiplier")), step)


def lots_of(eng: dict, f: float) -> list:
    """The lot list of a side's engine fields with the multiplier factor replaced by f (copy of t616_dropfix.lots_of :200): the engine's own chain through t363_geometry.ladder, memoised."""
    import t363_geometry as T3
    key = tuple(eng.get(k) for k in LOT_FIELDS) + (f,)
    got = _LADDER_CACHE.get(key)
    if got is None:
        full = dict(eng)
        full["multi_lots_factor"] = f
        got = _LADDER_CACHE[key] = T3.ladder(full)["lots"]
    return list(got)


def eng_of(cfg: dict, side: str) -> dict:
    import t363_geometry as T3
    return T3.eng_of(cfg, side)


def first_diff_knee(a: list, b: list):
    """The 1-based index of the first knee at which two lot lists differ, None when they are equal."""
    return next((i + 1 for i in range(min(len(a), len(b))) if a[i] != b[i]), None) if a != b else None


def static_knees(cfg0: dict, cfg1: dict) -> dict:
    """{side: first knee whose lot differs at the config's OWN static factor, or None}: the necessary condition of any difference on the static route."""
    return dict((s, first_diff_knee(S1.ladder_lots(cfg0, s), S1.ladder_lots(cfg1, s))) for s in SIDES)


def adaptive_knees(cfg0: dict, cfg1: dict, step: float = V_STEP) -> dict:
    """{side: the SHALLOWEST knee that differs at any factor of the union of the two envelopes, or None}: the necessary condition of any difference on the adaptive route (strength() of t616_dropfix :250)."""
    out = {}
    for s in SIDES:
        e0, e1 = eng_of(cfg0, s), eng_of(cfg1, s)
        best = None
        facs = sorted(set(envelope_of(cfg0, s, step)) | set(envelope_of(cfg1, s, step)))
        if tuple(e0.get(k) for k in LOT_FIELDS) != tuple(e1.get(k) for k in LOT_FIELDS):
            for f in facs:
                k = first_diff_knee(lots_of(e0, f), lots_of(e1, f))
                if k is not None and (best is None or k < best):
                    best = k
        out[s] = best
    return out


def same_everywhere(cfg0: dict, cfg1: dict, step: float = V_STEP) -> bool:
    """THE CORRECTED DROP RULE (t616_dropfix.same_everywhere :222): the lot ladder of the two configs is equal on both sides at every factor of the adaptive envelope."""
    return all(k is None for k in adaptive_knees(cfg0, cfg1, step).values())


def static_same(cfg0: dict, cfg1: dict) -> bool:
    """THE OLD RULE (t613_stage1.ladder_same_cfg): the ladder at the config's own static factor only."""
    return S1.ladder_same_cfg(cfg0, cfg1)


def arm_cfgs(base: dict, ppatch: dict, scaled: dict) -> tuple:
    """(the parent's config, the config with only the stop fields of the arm applied) - copy of t616_dropfix.arm_cfgs (:340): the pair the lot ladder is compared on (a step field changes no lot)."""
    cfg = dict(base)
    cfg.update(ppatch)
    return cfg, dict(cfg, **dict((f, v) for f, v in scaled.items() if f.startswith(STOP)))


def stops_of(cfg: dict, scaled: dict) -> dict:
    """{direction: the lower of the old and the new stop} of the sides an arm changes (direction 1 = buy, -1 = sell); a stop of 0 means 'uncapped' (copy of t616_dropfix.stops_of :747)."""
    out = {}
    for f, new in (scaled or {}).items():
        if f.startswith(STOP + "_"):
            vals = [v for v in (int(cfg.get(f) or 0), int(new)) if v]
            if vals:
                out[1 if f.endswith("_buy") else -1] = min(vals)
    return out


def deep_count(doc: dict, cfg: dict, scaled: dict) -> int:
    """Cycles of a document deeper than the stop the arm changes (copy of t616_dropfix.deep_count :759): the EARLIER exposure, kept for continuity with the early-era tables."""
    lim = stops_of(cfg, scaled)
    return sum(1 for c in cycles_of(doc) if c.get("direction") in lim and int(c.get("levels") or 0) > lim[c["direction"]])


def knee_exposure(doc: dict, knees: dict) -> int:
    """Baskets of a document that opened the first changed knee of their side (knees = {side: first knee whose lot differs}, a side with None has no changed knee): the only baskets in which the arm CAN differ
    from its parent.  0 with every knee None is the arithmetic identity of the candidate set, and is reported as 'no changed knee', not as a test of the ladder."""
    n = 0
    for c in cycles_of(doc):
        k = (knees or {}).get("buy" if c.get("direction") == 1 else "sell")
        if k is not None and int(c.get("levels") or 0) >= k:
            n += 1
    return n


def knee_text(knees: dict) -> str:
    return ", ".join("%s %s" % (s, "none" if knees.get(s) is None else "knee %d" % knees[s]) for s in SIDES)


# ============================================================================== the outside world (the self-test replaces every one of these)

def real_base_champion(sym: str) -> dict:
    """The config of the champion of TODAY (t514.champion_card_config)."""
    return K.champion_card_config(sym)


def real_card_config(catalog: str, run_id: str) -> dict:
    """The config of the champion card a document ran on (the card named by catalog and run id), not the champion of today."""
    return dict(T14.card_of(catalog, run_id)["doc"].get("config", {}))


def real_champion_ref(sym: str) -> tuple:
    import t485_reserve as R
    cat, rid = R.champion_ref(sym)
    return cat, str(rid)[:8]


def real_meta(path: str):
    """The sidecar of a farm document, or None."""
    try:
        return load_json(path + ".meta.json")
    except (OSError, ValueError):
        return None


def real_sidecar_seconds(sub: str, sym: str, arm: str, era: str):
    """The run seconds of a farm document from its sidecar (copy of t619_clean_pairs.real_doc_seconds :951), or None."""
    d0, d1 = T14.era_window(era)
    m = real_meta(T14.farm_doc_path(sub, sym, arm, d0, d1))
    return None if not m else m.get("seconds")


def real_local_core() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def real_tree() -> str:
    return T14.tree_digest(T14.local_code_hashes())[:12]


def real_run_jobs(jobs: list, out=say) -> int:
    """Farm jobs of the history path of t614 (ships them, waits, collects), one worker; the mini-run starts ONE job at a time."""
    return T14.run_jobs(jobs, 1, True, out=out)


def real_early_members() -> tuple:
    """({(sym, parent)} of the dropped parents, {(sym, parent)} of the static-flat parents) as the EARLY-era plans ran them: plan s1n_cure (A1 / A2 picks) plus the complement plan of the debts package; (set(), set())
    when the plan files are not on disk (they are logs, not repository files: the cross-check is then skipped and said)."""
    drop, flat = set(), set()
    if os.path.exists(S1N_PLAN):
        for r in S1.load_plan(S1N_PLAN):
            if r.get("arm_kind") == "mdp" and r.get("part") == "drop":
                drop.add((r["sym"], r["parent"]))
            if r.get("arm_kind") == "mdp" and r.get("part") == "flat":
                flat.add((r["sym"], r["parent"]))
    if os.path.exists(DEBTS2_PLAN):
        for r in S1.load_plan(DEBTS2_PLAN):
            if r.get("part") == "d1a_arm":
                drop.add((r["sym"], r["parent"]))
            if r.get("part") == "d1b_arm":
                flat.add((r["sym"], r["parent"]))
    return drop, flat


def real_unit(path: str, sym: str, era: str, base: dict):
    """The unit (baskets, stuck days, closed profit, drain, end mark, income, floor, trades) of a run document from its cache, None when the document is not there."""
    return load_unit(path, sym, era, base) if os.path.exists(path) else None


class Env:
    """The outside world of the commands.  The self-test replaces the fields; nothing else in this module reaches a file, the farm or an engine."""

    def __init__(self, **kw):
        self.out = say
        self.farm = None
        self.sleep = time.sleep
        self.clock = time.time
        self.index_fn = None                                 # [(sym, era, arm, path)] of the saved t514 documents (default: a_index)
        self.base_fn = real_base_champion
        self.card_cfg_fn = real_card_config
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
        self.size_of = os.path.getsize
        self.wait_for_memory = V.wait_for_memory
        self.check_code = None
        self.farm_core = V.farm_core_of
        self.local_core = real_local_core
        self.tree_fn = real_tree
        self.run_jobs = real_run_jobs
        self.sidecar_seconds = real_sidecar_seconds
        self.early_members_fn = real_early_members
        self.unit_of = real_unit
        self.served_static_fn = None                         # (sym, parent) -> 's19' / 's1n' / 'local' / None
        self.__dict__.update(kw)
        self._card = {}

    def get_farm(self):
        if self.farm is None:
            self.farm = T14.SshFarm()
        return self.farm

    def base(self, sym: str) -> dict:
        return dict(self.base_fn(sym))

    def card_cfg(self, catalog: str, run_id: str) -> dict:
        k = (catalog, str(run_id)[:8])
        if k not in self._card:
            self._card[k] = self.card_cfg_fn(catalog, run_id)
        return dict(self._card[k])

    def row_base(self, r: dict) -> dict:
        """The config the row's document ran on: the card named by the row (A rows carry the saved document's own card), else the champion of today."""
        if r.get("catalog") and r.get("run_id"):
            return self.card_cfg(r["catalog"], r["run_id"])
        return self.base(r["sym"])

    def champion_ref(self, sym: str) -> tuple:
        return self.champion_ref_fn(sym)

    def manifest(self):
        return self.manifest_fn()

    def index_a(self) -> list:
        return (self.index_fn or a_index)()

    def served_static(self, sym: str, par: str):
        """'s19' / 's1n' when a farm static document of the MID era answers the parent, 'local' when only logs/t485_hist/static does, else None."""
        if self.served_static_fn is not None:
            return self.served_static_fn(sym, par)
        import t485_reserve as R
        d0, d1 = T14.era_window(B_ERA)
        for sub in ("s19", "s1n"):
            if self.exists(T14.farm_doc_path(sub, sym, par, d0, d1)):
                return sub
        return "local" if self.exists(R.hist_path(sym, d0, d1, arm=par, sub="static")) else None


# ============================================================================== PLAN A: the static twins of the 71 arm documents and their 14 controls

def a_index(hist_dir: str = T514_DIR, listdir=os.listdir) -> list:
    """[(sym, era, arm, path)] of the saved documents of the cap family, gF, gH, pause, tpause and the noop controls of the seven legs, both eras: the files that exist (copy of t619_small_debts.b_index :488)."""
    names = set(listdir(hist_dir))
    out = []
    for sym in A_LEGS:
        for era in ERAS:
            d0, d1 = T14.era_window(era)
            for arm in A_ARMS + (A_CONTROL,):
                fn = "%s_%s_%s_%s.json.gz" % (sym, arm, d0, d1)
                if fn in names:
                    out.append((sym, era, arm, os.path.join(hist_dir, fn)))
    return out


def a_row(sym: str, era: str, arm: str, path: str, doc: dict, s1e_exists: bool = False, size=None) -> dict:
    """The farm row that reproduces a saved t514 document on the STATIC route: its own champion card, arm, patch and deposit (nothing from the champion of today), static True, the per-side driver, swap as saved.
    The adaptive farm re-run of the same document (sub t514) is recorded as 'twin', the S1e static noop (12 of 14 cells) as the second reference of a control."""
    cat, rid = doc["catalog"], str(doc["run_id"])[:8]
    control = arm == A_CONTROL
    part = "tw_ctl" if control else "tw_arm"
    meta = dict(interleaved=doc.get("driver") == "interleaved", swap=doc.get("swap") or "on", catalog=cat, run_id=rid, deposit=doc.get("deposit") or T14.HIST_DEPOSIT, role="control" if control else "arm", part=part,
                family=("control" if control else FAMILY[arm]), stage=STAGE_A[part], champion=champ_text(cat, rid), old=rel(path), old_bytes=size, old_cycles=len(cycles_of(doc)), old_ticks=doc.get("ticks"),
                twin={"sub": SUB_ADAPTIVE_TWIN, "arm": arm})
    if control:
        meta["s1e"] = {"sub": SUB_S1E, "arm": "noop"} if s1e_exists else None
    else:
        meta["control"] = {"sub": SUB_A, "arm": A_CONTROL}
    return S1.row(sym, era, arm, dict(doc.get("config_patch") or {}), True, SUB_A, KIND_A, **meta)


def plan_arms(index: list, doc_of, s1e_of=lambda sym, era: False, size_of=lambda p: None, with_refused: bool = False) -> tuple:
    """(rows, notes, info): one STATIC row per saved document that HAS a static twin: the 14 noop controls are stage 1, the 43 arm documents stage 2.  The 28 documents of the arms the engine refuses to run on the static
    route (A_REFUSED_ARMS: they carry riskoff windows) are NOT rows: they are listed in info['refused'] and in a note.  doc_of(path) -> the document, s1e_of(sym, era) -> whether an S1e static noop exists.
    `with_refused` is for the self-test of the scorers only: it plans the refused documents as rows as well (never used by a command)."""
    rows, notes, cats, refused = [], [], {}, []
    for sym, era, arm, path in index:
        doc = doc_of(path)
        if doc is None:
            raise SystemExit("[T-619st] the saved document %s cannot be read" % rel(path))
        if arm in A_REFUSED_ARMS and not with_refused:
            refused.append({"sym": sym, "era": era, "arm": arm, "old": rel(path), "old_cycles": len(cycles_of(doc)), "catalog": doc["catalog"], "run_id": str(doc["run_id"])[:8]})
            continue
        row = a_row(sym, era, arm, path, doc, bool(s1e_of(sym, era)), size_of(path))
        rows.append(row)
        cats.setdefault(sym, set()).add(row["champion"])
    for sym, s in sorted(cats.items()):
        if len(s) > 1:
            notes.append("%s: the documents ran on %d different champions %s" % (sym, len(s), sorted(s)))
    if refused:
        notes.append("%d documents (%s) have NO static twin: the engine refuses a static twin of an arm that carries riskoff windows (run_fixed_pass, force_static; mini-run 1 of 28.10, M2); they are documented, not launched" % (
            len(refused), ", ".join("%s %d" % kv for kv in sorted(collections.Counter(x["arm"] for x in refused).items()))))
    no_s1e = sorted(set((r["sym"], r["era"]) for r in rows if r["part"] == "tw_ctl" and not r.get("s1e")))
    if no_s1e:
        notes.append("no S1e static noop for %s: %s" % (", ".join("%s %s" % c for c in no_s1e), NEW_PAIR_ARMS_NOTE))
    rows.sort(key=lambda r: (r["stage"], r["era"] != "early", r["sym"], r["arm"]))
    info = {"arms": sum(1 for r in rows if r["role"] == "arm"), "controls": sum(1 for r in rows if r["role"] == "control"), "by_arm": dict(sorted(collections.Counter(r["arm"] for r in rows).items())),
            "by_era": dict(sorted(collections.Counter(r["era"] for r in rows).items())), "champions": dict((s, sorted(v)) for s, v in sorted(cats.items())), "without_s1e": [list(c) for c in no_s1e], "refused": refused}
    return rows, notes, info


def build_arms(env: Env, with_refused: bool = False) -> tuple:
    """(rows, notes, info) of plan arms from the files on disk (info['refused'] lists the documents that have no static twin; `with_refused` is for the self-test of the scorers)."""
    return plan_arms(env.index_a(), env.read_doc, lambda sym, era: env.exists(T14.farm_doc_path(SUB_S1E, sym, "noop", *T14.era_window(era))), env.size_of, with_refused)


# ============================================================================== PLAN B: the mid era of the S1n complement

def b_candidates(base_of, fresh_of, levp_of, new_fn=None, old_fn=None) -> dict:
    """{'dropped': [...], 'flat': [...]}: every parent whose mdp arm (the raised stop of V.depth_raise_patch) the CORRECTED rule drops ('dropped') and every parent the OLD static rule calls flat ('flat'); the same
    population t619_small_debts.cure_candidates reads from the drop table, rebuilt here from the rules.  Each entry: sym, par, ppatch, cfg, base, dep (the raised stops), notes, knees (the first changed knee per side at
    the static factor and over the adaptive envelope: None everywhere for a candidate of these sets, by construction)."""
    new_fn, old_fn = new_fn or same_everywhere, old_fn or static_same
    out = {"dropped": [], "flat": []}
    for sym in B_LEGS:
        base, fresh, levp = base_of(sym), fresh_of(sym), levp_of(sym)
        for par in S1.levp_parents(levp):
            ppatch = dict(fresh["patch"][par])
            cfg = dict(base)
            cfg.update(ppatch)
            dep, notes = V.depth_raise_patch(cfg)
            if not dep:
                continue
            c0, c1 = arm_cfgs(base, ppatch, dep)
            ent = {"sym": sym, "par": par, "ppatch": ppatch, "cfg": cfg, "base": base, "dep": dep, "notes": notes, "fresh": fresh,
                   "knees": {"static": static_knees(c0, c1), "adaptive": adaptive_knees(c0, c1)}}
            if new_fn(c0, c1):
                out["dropped"].append(ent)
            if old_fn(c0, c1):
                out["flat"].append(ent)
    return out


def b_row(c: dict, role: str, static: bool, champ: tuple, served: str = None, ref: dict = None, ref2: dict = None) -> dict:
    """The farm row of a B candidate `c`: role 'ctl' = the parent run in THIS launch (adaptive in sub t619sb, static in t619sc), role 'arm' = its mdp arm.  Mid era only.  Static parents: stage 2 where only a LOCAL
    static document exists ('own'), stage 3 where an s19 / s1n farm document already serves (the same-launch check)."""
    sym, par = c["sym"], c["par"]
    sub = SUB_B2 if static else SUB_B1
    if role == "ctl":
        part = ("mid_s_ctl_chk" if served in ("s19", "s1n") else "mid_s_ctl_own") if static else "mid_a_ctl"
    else:
        part = "mid_s_arm" if static else "mid_a_arm"
    meta = dict(catalog=champ[0], run_id=str(champ[1])[:8], champion=champ_text(*champ), stage=STAGE_B[part], part=part, parent=par, route="static" if static else "adaptive",
                knees=c["knees"]["static" if static else "adaptive"], served=served)
    if role == "ctl":
        return S1.row(sym, B_ERA, par, dict(c["ppatch"]), static, sub, KIND_B, arm_kind="par", ref2=ref2, **meta)
    patch = dict(c["ppatch"])
    patch.update(c["dep"])
    return S1.row(sym, B_ERA, mdp_name(par), patch, static, sub, KIND_B, arm_kind="mdp", scaled=dict(c["dep"]), notes=list(c["notes"]), ref=ref, ref2=ref2, **meta)


def plan_mid(cands: dict, champ_of, served_of, problems) -> tuple:
    """(rows, notes, info) of plan mid.  Adaptive: the 9 dropped parents, a farm parent row and an mdp arm each (stage 1).  Static: the 36 static-flat parents, an mdp arm each (stage 2) and a parent row each in this launch -
    stage 2 where only a LOCAL static document serves the parent (the second reference), stage 3 where an s19 / s1n farm document serves it (that document is the second reference)."""
    rows, notes = [], []
    for c in cands["dropped"]:
        champ = champ_of(c["sym"])
        rows.append(b_row(c, "ctl", False, champ))
        rows.append(b_row(c, "arm", False, champ, ref={"sub": SUB_B1, "arm": c["par"]}))
        bad = problems(c["sym"], dict(c["base"], **rows[-1]["config_patch"]))
        if bad:
            raise SystemExit("[T-619st] %s %s: the adaptive mdp config is invalid for the engine: %s" % (c["sym"], c["par"], "; ".join(bad)[:300]))
        notes.append("B adaptive %s %s: dropped by the corrected rule; first changed knee %s (adaptive envelope); %s" % (c["sym"], c["par"], knee_text(c["knees"]["adaptive"]), "; ".join(c["notes"]) or "both stops raised"))
    for c in cands["flat"]:
        champ = champ_of(c["sym"])
        src = served_of(c["sym"], c["par"])
        ref2 = {"sub": src, "arm": c["par"]} if src in ("s19", "s1n") else ({"sub": "static", "arm": c["par"], "local": True} if src == "local" else None)
        rows.append(b_row(c, "ctl", True, champ, served=src, ref=None, ref2=ref2))
        rows.append(b_row(c, "arm", True, champ, served=src, ref={"sub": SUB_B2, "arm": c["par"]}, ref2=ref2))
        bad = problems(c["sym"], dict(c["base"], **rows[-1]["config_patch"], use_adx_gate=False))
        if bad:
            raise SystemExit("[T-619st] %s %s: the static mdp config is invalid for the engine: %s" % (c["sym"], c["par"], "; ".join(bad)[:300]))
        notes.append("B static %s %s: static-flat by the old rule; first changed knee %s (static factor); parent served by %s; %s" % (c["sym"], c["par"], knee_text(c["knees"]["static"]), src or "NOWHERE (own farm row)", "; ".join(c["notes"]) or "both stops raised"))
    rows.sort(key=lambda r: (r["stage"], r["sym"], r["part"], r["arm"]))
    info = {"n_dropped": len(cands["dropped"]), "n_flat": len(cands["flat"]), "by_leg_dropped": dict(sorted(collections.Counter(c["sym"] for c in cands["dropped"]).items())),
            "by_leg_flat": dict(sorted(collections.Counter(c["sym"] for c in cands["flat"]).items())), "served": dict(sorted(collections.Counter((served_of(c["sym"], c["par"]) or "none") for c in cands["flat"]).items())),
            "counts": part_counts(rows)}
    return rows, notes, info


def build_mid(env: Env) -> tuple:
    """(rows, notes, info) of plan mid from the rules and the files on disk."""
    cands = b_candidates(env.base, env.fresh_of, env.levp_of)
    return plan_mid(cands, env.champion_ref, env.served_static, env.problems)


def part_counts(rows: list) -> dict:
    return dict(sorted(collections.Counter(r.get("part") for r in rows).items()))


def plan_summary(rows: list) -> str:
    by = collections.Counter((r.get("stage"), r.get("part"), r.get("era")) for r in rows)
    return ", ".join("stage %s %s %s %d" % (s, p, e, n) for (s, p, e), n in sorted(by.items(), key=str)) + " = %d jobs" % len(rows)


def jobs_of(rows: list) -> list:
    """The farm jobs of the rows: every row names its OWN card (catalog, run id), deposit, route flags and swap switch, and the memory price of its window (copy of t619_debts2.jobs_of :391)."""
    jobs = []
    for r in rows:
        d0, d1 = T14.era_window(r["era"])
        jobs.append(T14.make_job(r["sym"], d0, d1, arm=r["arm"], config_patch=r["config_patch"], static=bool(r.get("static")), interleaved=bool(r.get("interleaved")), swap=r.get("swap", "on"), sub=r["sub"],
                                 catalog=r["catalog"], run_id=r["run_id"], est_mb=r.get("est_mb") or T14.default_est_mb(d0, d1), deposit=r.get("deposit") or T14.HIST_DEPOSIT))
    return jobs


def farm_doc(r: dict) -> str:
    """The path of the farm document a row writes."""
    return S1.farm_path(r)


# ============================================================================== the lints (no ssh, no engine)

def a_allowed_keys(arm: str) -> set:
    """The config fields the patch of an arm may hold (t514_lever_tournament.patch_for): the depth arms lower the knee cap and bring the stop and tier fields above it down; the gate arms set the riskoff fields; the pauses
    set their window list; the noop sets a field to its own value."""
    if arm == A_CONTROL:
        return {"max_spread"}
    if arm in K.DEPTH:
        return set(f + s for f in ("max_open_orders_base",) + tuple(K.STOP_FIELDS) + tuple(K.TIER_FIELDS) for s in ("_buy", "_sell"))
    if arm == "pause":
        return {"new_position_pauses"}
    if arm == "tpause":
        return {"trade_pauses"}
    return set()


def a_required_keys(arm: str) -> set:
    """The fields a patch MUST hold: the windows of a pause / gate arm, the no-op field of a control.  A depth arm lowers the cap of the sides that have one - which side is a property of the champion; lint_arms asks for at least one."""
    if arm in K.DEPTH:
        return set()
    return {"pause": {"new_position_pauses"}, "tpause": {"trade_pauses"}, A_CONTROL: {"max_spread"}}.get(arm, set())


def lint_arms(rows: list, env: Env, complete: bool = True) -> dict:
    """The lint of plan arms with nothing sent anywhere.  Row shape; kind, sub, part, stage and role together; a static per-side row on the document's own card; the patch keys of every arm within the family's own fields
    (and use_adx_gate NEVER in a row: the farm worker adds it); one control per cell and one control reference per arm; the counts of the reader (43 arms by name + 14 controls; the 28 gate documents have no static twin); one champion per leg; the saved document and
    its adaptive farm twin on disk; validate() of every patched config with use_adx_gate False (t613_stage1.check_plan); with `complete` the plan against the plan the saved documents give now.
    {'n', 'problems', 'warnings', 'to_run', 'keys', 'by', 'jobs'}."""
    bad, warn = [], []
    names = set((r.get("sym"), r.get("era"), r.get("arm")) for r in rows)
    champ = {}
    for i, r in enumerate(rows):
        miss = [k for k in HIST_REQUIRED if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        tag = "%s %s %s" % (r["sym"], r["era"], r["arm"])
        control = r["arm"] == A_CONTROL
        if r["kind"] != KIND_A or r["sub"] != SUB_A or r["era"] not in ERAS or r["sym"] not in A_LEGS:
            bad.append("%s: kind %r, sub %r, era %r, pair are not those of the static twins" % (tag, r["kind"], r["sub"], r["era"]))
        if not r["static"] or r["interleaved"] or (r.get("swap") or "on") != "on":
            bad.append("%s: a row is static, per-side, swap on (the route the live bots trade)" % tag)
        if (r["part"], r["stage"]) != (("tw_ctl", 1) if control else ("tw_arm", 2)) or r.get("role") != ("control" if control else "arm"):
            bad.append("%s: part %r, stage %r and role %r do not match the arm" % (tag, r["part"], r["stage"], r.get("role")))
        if r["arm"] in A_REFUSED_ARMS:
            bad.append("%s: the engine REFUSES the static twin of an arm that carries riskoff windows (mini-run 1 of 28.10, M2): this arm has no row in the plan" % tag)
            continue
        if not control and r["arm"] not in A_STATIC_ARMS:
            bad.append("%s: an arm outside the stage-1 family" % tag)
        if "use_adx_gate" in r["config_patch"]:
            bad.append("%s: use_adx_gate is in the row's patch; the static twin gets it from the farm worker, the patch is the saved document's" % tag)
        extra = set(r["config_patch"]) - a_allowed_keys(r["arm"])
        if extra:
            bad.append("%s: patch fields %s are not fields this arm sets" % (tag, sorted(extra)))
        lacks = a_required_keys(r["arm"]) - set(r["config_patch"])
        if lacks:
            bad.append("%s: the patch lacks %s" % (tag, sorted(lacks)))
        if r["arm"] in K.DEPTH and not any(k.startswith("max_open_orders_base_") for k in r["config_patch"]):
            bad.append("%s: a depth arm lowers max_open_orders on a side" % tag)
        if r["champion"] != champ_text(r["catalog"], r["run_id"]):
            bad.append("%s: the champion text %r is not catalog/run id of the row" % (tag, r["champion"]))
        champ.setdefault(r["sym"], set()).add((r["catalog"], str(r["run_id"])[:8]))
        if not control:
            ctl = r.get("control") or {}
            if ctl != {"sub": SUB_A, "arm": A_CONTROL} or (r["sym"], r["era"], A_CONTROL) not in names:
                bad.append("%s: the control reference is not the noop row of the same cell" % tag)
        if r.get("twin") != {"sub": SUB_ADAPTIVE_TWIN, "arm": r["arm"]}:
            bad.append("%s: the adaptive twin reference is not %s/%s" % (tag, SUB_ADAPTIVE_TWIN, r["arm"]))
        else:
            d0, d1 = T14.era_window(r["era"])
            if not env.exists(T14.farm_doc_path(SUB_ADAPTIVE_TWIN, r["sym"], r["arm"], d0, d1)):
                warn.append("%s: the adaptive farm re-run %s/%s is missing (the adaptive column of the scorer)" % (tag, SUB_ADAPTIVE_TWIN, r["arm"]))
        if r.get("old") and not env.exists(os.path.join(ROOT, r["old"])):
            bad.append("%s: the saved document %s is gone" % (tag, r["old"]))
    for sym, s in sorted(champ.items()):
        if len(s) > 1:
            bad.append("%s: the saved documents ran on %d different champions %s" % (sym, len(s), sorted(s)))
    cells = collections.Counter((r["sym"], r["era"]) for r in rows if r.get("arm") == A_CONTROL)
    for cell in sorted(set((r["sym"], r["era"]) for r in rows)):
        if cells.get(cell, 0) != 1:
            bad.append("%s %s: %d controls in the plan, exactly one is needed" % (cell[0], cell[1], cells.get(cell, 0)))
    for sym, s in sorted(champ.items()):
        if len(s) == 1:
            cat, rid = next(iter(s))
            try:
                today = env.champion_ref(sym)
            except Exception as e:                                          # noqa: BLE001 - a lint reports
                today = None
                warn.append("%s: the champion of today cannot be read (%s)" % (sym, str(e)[:80]))
            if today is not None and (today[0], str(today[1])[:8]) != (cat, rid):
                warn.append("%s: the champion of today is %s, the saved documents (and so this plan) ran on %s: the twins keep the documents' own card" % (sym, champ_text(*today), champ_text(cat, rid)))
    if complete:
        got = collections.Counter(r["arm"] for r in rows if r.get("role") == "arm")
        for arm, want in sorted(A_BY_ARM.items()):
            if got.get(arm, 0) != want:
                bad.append("the plan holds %d %s arms, the reader's count is %d" % (got.get(arm, 0), arm, want))
        if sum(got.values()) != A_EXPECT["arm"] or sum(1 for r in rows if r.get("role") == "control") != A_EXPECT["control"]:
            bad.append("the plan holds %d arm and %d control rows, the reader's counts are %d and %d" % (sum(got.values()), sum(1 for r in rows if r.get("role") == "control"), A_EXPECT["arm"], A_EXPECT["control"]))
    with widened(subs=(SUB_A,), pairs=A_LEGS):
        rep = S1.check_plan(rows, base_of=lambda sym: env.row_base(next(r for r in rows if r["sym"] == sym)), make_jobs=jobs_of, files_of=env.files_of, manifest=env.manifest(), written=env.written,
                            problems=env.problems, exists=env.exists, champion_now=lambda sym: sorted(champ[sym])[0])
    bad += list(rep["problems"])
    warn += list(rep["warnings"])
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": rep["to_run"], "keys": rep["keys"], "by": rep["by"], "jobs": rep["jobs"]}


def lint_mid(rows: list, env: Env, complete: bool = True) -> dict:
    """The lint of plan mid with nothing sent anywhere.  Row shape; route and sub together (adaptive t619sb, static t619sc); the mid era only; per part the arm / patch pairing recomputed from the champion card and the
    parent's draw patch (the mdp formula of V.depth_raise_patch); the rule of each population (an adaptive arm must be a parent the CORRECTED rule drops, a static arm one the OLD rule calls flat); the first changed knee
    recorded in the row equals the one the ladder gives (None everywhere for these populations: said as a note); the parent row an arm names is in the plan; the membership against the early-era plans when their files
    exist; with `complete` the counts of T-616 (9 and 36) and t613_stage1.check_plan (validate(), keys, the champion of today, the tapes in the manifest)."""
    bad, warn, notes = [], [], []
    names = set((r.get("sym"), r.get("sub"), r.get("arm")) for r in rows)
    bases, draws = {}, {}
    for i, r in enumerate(rows):
        miss = [k for k in HIST_REQUIRED if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        part, sym = r["part"], r["sym"]
        tag = "%s %s %s" % (part, sym, r["arm"])
        static = part.startswith("mid_s")
        if part not in STAGE_B or r["stage"] != STAGE_B[part] or r["kind"] != KIND_B or r["era"] != B_ERA or sym not in B_LEGS:
            bad.append("%s: part, stage, kind, era or pair is not that of plan mid" % tag)
            continue
        if bool(r["static"]) != static or r["sub"] != (SUB_B2 if static else SUB_B1) or r["interleaved"] or (r.get("swap") or "on") != "on" or r.get("route") != ("static" if static else "adaptive"):
            bad.append("%s: route, static flag and sub disagree (adaptive rows t619sb, static rows t619sc, per-side, swap on)" % tag)
        if "use_adx_gate" in r["config_patch"]:
            bad.append("%s: use_adx_gate is in the row's patch" % tag)
        if sym not in bases:
            bases[sym] = env.base(sym)
            draws[sym] = env.fresh_of(sym)["patch"]
        base = bases[sym]
        par = r.get("parent")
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
        c0, c1 = arm_cfgs(base, ppatch, r.get("scaled") or {})
        if static and not static_same(c0, c1):
            bad.append("%s: the ladder at the static factor CHANGES: it is not a static-flat parent" % tag)
        if not static and not same_everywhere(c0, c1):
            bad.append("%s: the corrected rule KEEPS this arm (the ladder differs at a factor of the envelope): it is not a dropped parent" % tag)
        k_now = static_knees(c0, c1) if static else adaptive_knees(c0, c1)
        if r.get("knees") != k_now:
            bad.append("%s: the first changed knee in the row %s is not the one the ladder gives now %s" % (tag, r.get("knees"), k_now))
        ref = r.get("ref") or {}
        if (sym, ref.get("sub"), ref.get("arm")) not in names or ref.get("sub") != r["sub"] or ref.get("arm") != par:
            bad.append("%s: the parent row named as the reference is not in the plan" % tag)
    if rows:
        notes.append("first changed knee: %d of %d arm rows have one (the candidate set is the set whose ladder never changes, so informative rows on the first changed knee: %d)" % (
            sum(1 for r in rows if r.get("arm_kind") == "mdp" and any(v is not None for v in (r.get("knees") or {}).values())), sum(1 for r in rows if r.get("arm_kind") == "mdp"),
            sum(1 for r in rows if r.get("arm_kind") == "mdp" and any(v is not None for v in (r.get("knees") or {}).values()))))
    if complete:
        got = part_counts(rows)
        n_ctl = got.get("mid_s_ctl_own", 0) + got.get("mid_s_ctl_chk", 0)
        if got.get("mid_a_arm", 0) != B_EXPECT["dropped"] or got.get("mid_a_ctl", 0) != B_EXPECT["dropped"] or got.get("mid_s_arm", 0) != B_EXPECT["flat"] or n_ctl != B_EXPECT["flat"]:
            bad.append("the plan holds adaptive %d arms / %d parents and static %d arms / %d parents; the counts of T-616 are %d and %d" % (
                got.get("mid_a_arm", 0), got.get("mid_a_ctl", 0), got.get("mid_s_arm", 0), n_ctl, B_EXPECT["dropped"], B_EXPECT["flat"]))
        members = env.early_members_fn()
        mine = (set((r["sym"], r["parent"]) for r in rows if r["part"] == "mid_a_arm"), set((r["sym"], r["parent"]) for r in rows if r["part"] == "mid_s_arm"))
        if members[0] or members[1]:
            if mine[0] != members[0] or mine[1] != members[1]:
                bad.append("the parents of the mid plan are not the parents of the early plans (dropped: %d here, %d early; flat: %d here, %d early)" % (len(mine[0]), len(members[0]), len(mine[1]), len(members[1])))
        else:
            warn.append("the early-era plan files are not on disk: the membership cross-check was skipped")
    with widened(subs=(SUB_B1, SUB_B2)):
        rep = S1.check_plan(rows, base_of=env.base, make_jobs=jobs_of, files_of=env.files_of, manifest=env.manifest(), written=env.written, problems=env.problems, exists=env.exists, champion_now=env.champion_ref)
    bad += list(rep["problems"])
    warn += list(rep["warnings"])
    return {"n": len(rows), "problems": bad, "warnings": warn, "notes": notes, "to_run": rep["to_run"], "keys": rep["keys"], "by": rep["by"], "jobs": rep["jobs"]}


def lint_of(name: str, rows: list, env: Env, complete: bool = True) -> dict:
    return lint_arms(rows, env, complete) if name == "arms" else lint_mid(rows, env, complete)


# ---------------------------------------------------------------------------------------------- cost: jobs, worker-hours, wall hours, fleet by memory

def fleet_by_memory(price_mb: float, farm_gb: float = FARM_GB, cap: int = SLOT_CAP) -> int:
    """Workers that fit the farm: (memory - the system's reserve) / the price of one job, at most `cap` (copy of t619_debts2.fleet_by_memory :515)."""
    return W.fleet_size(farm_gb * 1024.0, price_mb, reserve_mb=RESERVE_GB * 1024.0, cap=cap)


def a_seconds(env: Env, r: dict):
    """The run seconds of an A row: the sidecar of its adaptive twin document times the static / adaptive ratio of the noop of the cell (S1e against t514; 1.0 where there is no S1e noop), None without a sidecar."""
    s = env.sidecar_seconds(SUB_ADAPTIVE_TWIN, r["sym"], r["arm"], r["era"])
    if s is None:
        return None
    ra = env.sidecar_seconds(SUB_ADAPTIVE_TWIN, r["sym"], A_CONTROL, r["era"])
    rs = env.sidecar_seconds(SUB_S1E, r["sym"], "noop", r["era"])
    return float(s) * ((float(rs) / float(ra)) if (rs and ra) else 1.0)


def b_seconds(env: Env, r: dict):
    """The run seconds of a B row: static rows - the sidecar of the s19 / s1n farm document of the parent; adaptive rows have no farm sidecar of the mid era (None: the default)."""
    if not r.get("static"):
        return None
    for sub in ("s19", "s1n"):
        s = env.sidecar_seconds(sub, r["sym"], r.get("parent") or r["arm"], r["era"])
        if s is not None:
            return float(s)
    return None


def row_seconds(env: Env, r: dict):
    return a_seconds(env, r) if r.get("kind") == KIND_A else b_seconds(env, r)


def plan_cost(rows: list, seconds_fn, farm_gb: float = FARM_GB) -> list:
    """Per (stage, era) group: jobs, worker-seconds (the measured seconds of a sidecar; DEFAULT_S when none), the fleet by memory capped at 10 early / 5 mid, and the wall time = the larger of the worker-seconds over the
    fleet and the start rate (one job per 45 s) plus the mean job (copy of t619_debts2.hist_cost :520)."""
    groups = {}
    for r in rows:
        groups.setdefault((r["kind"], r["stage"], r["era"]), []).append(r)
    out = []
    for (kind, stage, era), rs in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], ERAS.index(kv[0][2]))):
        d0, d1 = T14.era_window(era)
        secs = [float(seconds_fn(r) or DEFAULT_S[era]) for r in rs]
        price = T14.default_est_mb(d0, d1)
        fleet = max(1, min(FLEET_CAP[era], fleet_by_memory(price, farm_gb, cap=FLEET_CAP[era])))
        wall = max(sum(secs) / fleet, (len(rs) - 1) * START_S + sum(secs) / len(secs), max(secs))              # the longest job is a floor: one slow job (a pause arm of NZDUSD ran 2842 s and 5240 s) ends the stage
        out.append({"kind": kind, "stage": stage, "era": era, "jobs": len(rs), "worker_s": sum(secs), "wall_s": wall, "fleet": fleet, "longest_s": max(secs), "price_mb": price, "peak_gb": price / 1024.0})
    return out


def stage_name(kind: str, stage: int) -> str:
    return (STAGE_NAME_A if kind == KIND_A else STAGE_NAME_B).get(stage, "")


def cost_lines(tabs: dict) -> list:
    """The cost tables: jobs, worker-hours, wall hours and the fleet by memory, per stage and era, with the totals."""
    L = ["COST (estimates from measured run seconds of the sidecars; the farm streams run ONE AT A TIME because memory is the ceiling; %.0f GB less the %.0f GB system reserve; one history start per %.0f s):" % (FARM_GB, RESERVE_GB, START_S)]
    for name in PLAN_NAMES:
        tab = tabs.get(name)
        if not tab:
            continue
        L.append("  plan %s, the history path of t614_farm_hist (early fleet <= %d, mid fleet <= %d):" % (name, S1.EARLY_FLEET, S1.MID_FLEET))
        L.append("    %-6s %-5s %5s %12s %10s %6s %10s %9s  %s" % ("stage", "era", "jobs", "worker-hours", "wall hours", "fleet", "longest s", "price MB", "what"))
        for c in tab:
            L.append("    %-6d %-5s %5d %12.2f %10.2f %6d %10.0f %9.0f  %s" % (c["stage"], c["era"], c["jobs"], c["worker_s"] / 3600.0, c["wall_s"] / 3600.0, c["fleet"], c["longest_s"], c["price_mb"], stage_name(c["kind"], c["stage"])))
        L.append("    total  %-5s %5d %12.2f %10.2f" % ("", sum(c["jobs"] for c in tab), sum(c["worker_s"] for c in tab) / 3600.0, sum(c["wall_s"] for c in tab) / 3600.0))
    return L


def where_lines() -> list:
    return ["WHERE IT RUNS: every ENGINE job runs on the farm through the t614 history scheduler (early era peaks 8 to 13 GB, mid era 12 to 28 GB, priced 14964 / 27369 MB); nothing of the engine runs locally.",
            "  The farm streams are ONE AT A TIME (memory, 188 GB, is the ceiling): the chain runs the mini-run, then stage after stage.  LOCAL: the plans, the lints, the dry runs and the scorers (documents are read through the unit cache)."]


def chain_hours(tabs: dict) -> dict:
    """Wall hours of the stages the main chain runs and of the optional one (the same-launch check of the 26 s19-served static parents, stage 3 of plan mid)."""
    h = lambda tab, f: sum(c["wall_s"] for c in tab if f(c)) / 3600.0               # noqa: E731
    a = h(tabs.get("arms", []), lambda c: True)
    b_main = h(tabs.get("mid", []), lambda c: c["stage"] in (1, 2))
    b_opt = h(tabs.get("mid", []), lambda c: c["stage"] == 3)
    return {"arms": a, "mid_main": b_main, "mid_opt": b_opt, "main": MINI_H + a + b_main, "optional": b_opt}


# ============================================================================== commands: plan, check-plan, cost, progress

def build_obj(env: Env, name: str) -> tuple:
    if name == "arms":
        return build_arms(env)
    if name == "mid":
        return build_mid(env)
    raise SystemExit("[T-619st] unknown plan %r (%s)" % (name, " ".join(PLAN_NAMES)))


def cmd_plan(env: Env, name: str, write: bool = False) -> int:
    with S1.cached_cards():
        rows, notes, info = build_obj(env, name)
        for n in notes[:12]:
            env.out("[T-619st] note: " + n[:400])
        if len(notes) > 12:
            env.out("[T-619st] note: ... and %d more notes (the plan rows carry the per-parent notes)" % (len(notes) - 12))
        env.out("[T-619st] plan %s: %s" % (name, plan_summary(rows)))
        env.out("[T-619st] info: " + json.dumps(dict((k, v) for k, v in info.items() if k != "refused"), sort_keys=True, default=str)[:1500] + ("; refused (no static twin): %d" % len(info["refused"]) if "refused" in info else ""))
        rep = lint_of(name, rows, env)
        env.out("[T-619st] lint: %d problems, %d warnings, %d of %d jobs still to run" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"]))
        for p in rep["problems"][:30]:
            env.out("  PROBLEM " + p)
        for w in rep["warnings"][:10]:
            env.out("  warning " + w)
        for n in (rep.get("notes") or [])[:5]:
            env.out("  note " + n)
        if write and not rep["problems"]:
            path = write_json(rows, PLAN_PATH[name])
            env.out("[T-619st] plan written: %s (sha256 %s)" % (rel(path), S1.file_sha(path)[:12]))
            if name == "arms":
                env.out("[T-619st] documented refusals written: %s (%d documents)" % (rel(write_json(info["refused"], REFUSED_PATH)), len(info["refused"])))
        return 2 if rep["problems"] else 0


def cmd_check_plan(env: Env, name: str) -> int:
    path = PLAN_PATH[name]
    if not os.path.exists(path):
        env.out("[T-619st] the plan file %s is missing: run --plan %s --write first" % (rel(path), name))
        return 2
    with S1.cached_cards():
        rows = S1.load_plan(path)
        rep = lint_of(name, rows, env)
        want, _n, _i = build_obj(env, name)
        rep["problems"] = list(rep["problems"]) + rows_equal(rows, want)
    env.out("[T-619st] plan %s (sha256 %s): %s" % (rel(path), S1.file_sha(path)[:12], plan_summary(rows)))
    env.out("[T-619st] lint: %d problems, %d warnings, %d of %d jobs still to run" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"]))
    for p in rep["problems"][:40]:
        env.out("  PROBLEM " + p)
    for w in rep["warnings"][:10]:
        env.out("  warning " + w)
    for n in (rep.get("notes") or [])[:5]:
        env.out("  note " + n)
    return 2 if rep["problems"] else 0


def cost_tables(env: Env, plans: dict) -> dict:
    return dict((n, plan_cost(rows, lambda r: row_seconds(env, r))) for n, rows in plans.items() if rows)


def cmd_cost(env: Env) -> int:
    plans = {}
    for name in PLAN_NAMES:
        p = PLAN_PATH[name]
        if os.path.exists(p):
            plans[name] = S1.load_plan(p)
        else:
            with S1.cached_cards():
                plans[name] = build_obj(env, name)[0]
            env.out("[T-619st] cost: no plan file %s, the plan is built in memory" % rel(p))
    tabs = cost_tables(env, plans)
    for ln in cost_lines(tabs) + where_lines():
        env.out(ln)
    ch = chain_hours(tabs)
    env.out("CHAIN WALL TIME (estimate, hours): main chain = mini-run %.1f + plan arms %.2f + plan mid stages 1-2 %.2f = %.1f; optional chain = plan mid stage 3 (the same-launch check) %.2f" % (MINI_H, ch["arms"], ch["mid_main"], ch["main"], ch["optional"]))
    return 0


def cmd_progress(env: Env) -> int:
    for name in PLAN_NAMES:
        p = PLAN_PATH[name]
        if not os.path.exists(p):
            env.out("[T-619st] no plan file %s" % rel(p))
            continue
        rows = S1.load_plan(p)
        jobs = jobs_of(rows)
        done = collections.Counter(r["stage"] for r, j in zip(rows, jobs) if env.written(j))
        tot = collections.Counter(r["stage"] for r in rows)
        env.out("[T-619st] %s: %s" % (name, "; ".join("stage %d %d of %d documents written" % (s, done.get(s, 0), tot[s]) for s in sorted(tot))))
    return 0


# ============================================================================== launching

def gates(env: Env) -> int:
    """0 when the local core is the predicted one and the farm code equals this tree; else 4."""
    core = env.local_core()
    if core != EXPECT_CORE:
        env.out("[T-619st] REFUSED: the local core is %s, the prediction names %s" % (core, EXPECT_CORE))
        return 4
    rc = (env.check_code or T14.cmd_check_code)()
    if rc != 0:
        env.out("[T-619st] REFUSED: --check-code of t614_farm_hist exited %s (the farm code differs from this tree)" % rc)
        return 4
    return 0


def cmd_launch(env: Env, name: str, stage=None, era=None, dry: bool = False, wait_hours: float = 0.0, launcher=None) -> int:
    """t613_stage1.launch with the lint of the plan and its own job maker: the memory gate first (70 GB MemAvailable), then the launcher, which refuses unless --check-code exits 0 and the lint is clean, sizes the fleet
    by memory and collects in chunks."""
    path = PLAN_PATH[name]
    if not os.path.exists(path):
        env.out("[T-619st] the plan file %s is missing: run --plan %s --write first" % (rel(path), name))
        return 2
    farm = env.get_farm()
    ok, gb = env.wait_for_memory(farm, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out)
    if not ok:
        env.out("[T-619st] REFUSED: MemAvailable %s GB is under the %.0f GB the launch needs; try again later or pass --wait-hours" % (_f(gb, "%.1f"), MIN_AVAIL_GB))
        return 3
    env.out("[T-619st] MemAvailable %.1f GB (at least %.0f GB needed): going on to the launcher" % (gb, MIN_AVAIL_GB))
    with widened(subs=SUBS, pairs=A_LEGS):
        return (launcher or S1.launch)(path, stage, era, farm=farm, dry=dry, hooks={"lint": lambda rows: lint_of(name, rows, env, complete=False), "make_jobs": jobs_of})


# ============================================================================== units: one run document -> the numbers the scorers need (cached)

def money_of_doc(doc: dict, era: str) -> dict:
    """{income, floor, yearly, trades, closed_m, terminal, years, fires} of a run document over the era's common window: the piggy machine of t508_floor_levers on the hourly leg that t514.adjusted_leg builds
    (the drain pieces of a riskoff arm booked at their own time).  closed_m = the closed part of the machine (cycle profits plus the drain pieces), terminal = the floating result at the LAST hour = the end mark;
    income = closed_m + terminal.  The earlier scorers took 'end mark' as income minus the closed profit of the cycles, which for gH holds the drain pieces of cycles still open at the window end (owed fix of
    p1_result_1026); here the cycle-closed profit comes from the extractor, the drain is closed_m minus it, and the end mark is the terminal itself."""
    a, b = T.window_epochs(era)
    m = T508.measure(K.adjusted_leg(doc, a, b))
    years = (b - a) / T508._YEAR
    st = doc.get("riskoff_stats") or {}
    fires = (sum((st.get("fired_flatten") or {}).values()) + sum((st.get("fired_drain") or {}).values())) if st else None
    return {"income": m["income"], "floor": m["floor"], "yearly": ((m["income"] / years) / m["floor"]) if m["floor"] > 0 else None, "trades": m["trades"], "closed_m": m["closed"], "terminal": m["terminal"],
            "years": years, "fires": fires}


def unit_fp() -> str:
    """md5 of the source of this module's money function and of the extractor: a cached unit is only as good as the code that wrote it."""
    import inspect
    try:
        src = inspect.getsource(money_of_doc) + S1.extractor_fp()
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr(SCHEMA)).encode("utf-8")).hexdigest()[:12]


def load_unit(path: str, sym: str, era: str, base: dict, cache_dir: str = None):
    """The unit of one document from its cache (t613_stage1.load_unit with this module's money function): baskets, stuck days, blocks, closed (cycle-closed profit), drain (the realized pieces of a riskoff drain
    on a cycle open at the window end), endmark (the terminal floating), income, floor, yearly, trades.  None when the document cannot be read."""
    u = S1.load_unit(path, sym, era, base, True, cache_dir or UNIT_DIR, fp=unit_fp(), money_fn=money_of_doc)
    if u is None:
        return None
    u = dict(u)
    u["endmark"] = u["terminal"]
    u["drain"] = u["closed_m"] - u["closed"]
    return u


def block_n(u: dict, label: str) -> int:
    """Baskets of 365 days or more that OPENED in the half-year `label` (copy of t616_oneside.block_n :1262)."""
    return int((u.get("blocks") or {}).get(label, (0, 0.0))[0])


def sign_p(k: int, n: int) -> float:
    """Two-sided exact binomial p of k successes in n fair trials (anti-conservative over cells that share a tape: said wherever it is printed)."""
    if n <= 0:
        return float("nan")
    k = max(k, n - k)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k, n + 1)) / (2.0 ** n))


def money_diff(arm: dict, ctl: dict) -> dict:
    """The change of an arm against its control as DIFFERENCES: closed profit, drain pieces, end mark, income (their sum), the floor as a ratio of two positive floors, the trades as a ratio, baskets and stuck days."""
    fr = (arm["floor"] / ctl["floor"]) if (arm.get("floor") and ctl.get("floor")) else None
    tr = (float(arm["trades"]) / float(ctl["trades"])) if ctl.get("trades") else None
    return {"d_closed": arm["closed"] - ctl["closed"], "d_drain": arm["drain"] - ctl["drain"], "d_end": arm["endmark"] - ctl["endmark"], "d_income": arm["income"] - ctl["income"], "floor_x": fr, "trades_x": tr,
            "trades_ctl": ctl["trades"], "trades_arm": arm["trades"], "n365_ctl": ctl["n365"], "n365_arm": arm["n365"], "stuck_ctl": ctl["stuck"], "stuck_arm": arm["stuck"], "r_ctl": ctl["yearly"], "r_arm": arm["yearly"],
            "word": AR.tie_verdict(ctl["yearly"], arm["yearly"])}


def cell_edge(r_ctl, r_arm):
    """(arm - control) in tie bands: beyond +-1 a win or a loss (the 'edge' column of t608_rerun_compare); None when a ratio is missing."""
    if r_ctl is None or r_arm is None:
        return None
    return (r_arm - r_ctl) / max(TIE * max(abs(r_ctl), abs(r_arm)), 0.005)


# ============================================================================== PLAN A scorer: records, tables, per-leg words

def a_rows_by_cell(rows: list) -> dict:
    """{(sym, era): {'ctl': row, 'arms': {arm: row}}}."""
    out = {}
    for r in rows:
        c = out.setdefault((r["sym"], r["era"]), {"ctl": None, "arms": {}})
        if r["arm"] == A_CONTROL:
            c["ctl"] = r
        else:
            c["arms"][r["arm"]] = r
    return out


def adaptive_path(r: dict) -> str:
    """The farm document of the adaptive twin of an A row (sub t514)."""
    d0, d1 = T14.era_window(r["era"])
    return T14.farm_doc_path(SUB_ADAPTIVE_TWIN, r["sym"], r["arm"], d0, d1)


def load_arms_data(env: Env, rows: list, log=say, refused=None) -> dict:
    """Everything the scorer of plan arms reads: per row the static unit, the adaptive twin unit and, for a control, the S1e unit; plus the cycle comparisons the tables need.  A unit that is not on disk is None and is
    counted (the scorer prints INCOMPLETE rather than a word)."""
    data = {"rows": rows, "su": {}, "au": {}, "e1": {}, "cmp_route": {}, "cmp_e1": {}, "missing": collections.Counter(), "refused": list(refused or []), "refused_au": {}}
    t0 = time.time()
    for i, r in enumerate(rows):
        k = (r["sym"], r["era"], r["arm"])
        base = env.row_base(r)
        su = env.unit_of(farm_doc(r), r["sym"], r["era"], base) if env.exists(farm_doc(r)) else None
        au = env.unit_of(adaptive_path(r), r["sym"], r["era"], base) if env.exists(adaptive_path(r)) else None
        if su is None:
            data["missing"]["static"] += 1
        if au is None:
            data["missing"]["adaptive"] += 1
        data["su"][k], data["au"][k] = su, au
        if r["arm"] == A_CONTROL:
            d0, d1 = T14.era_window(r["era"])
            p = T14.farm_doc_path(SUB_S1E, r["sym"], "noop", d0, d1)
            e1 = env.unit_of(p, r["sym"], r["era"], base) if env.exists(p) else None
            data["e1"][k] = e1
            if su is not None and e1 is not None:
                data["cmp_e1"][k] = compare_cycles(cycles_of(env.read_doc(p)), cycles_of(env.read_doc(farm_doc(r))))
            if su is not None and au is not None:
                data["cmp_route"][k] = compare_cycles(cycles_of(env.read_doc(adaptive_path(r))), cycles_of(env.read_doc(farm_doc(r))))
        if (i + 1) % 20 == 0:
            log("[T-619st] %d / %d documents read, %.0f s" % (i + 1, len(rows), time.time() - t0))
    for x in data["refused"]:
        p = adaptive_path(x)
        if env.exists(p):
            data["refused_au"][(x["sym"], x["era"], x["arm"])] = env.unit_of(p, x["sym"], x["era"], env.card_cfg(x["catalog"], x["run_id"]))
    return data


def a_records(data: dict) -> list:
    """One record per ARM document: the static difference against the static control, the adaptive difference against the adaptive control (None where a document is missing), the words and their agreement."""
    recs = []
    for (sym, era), cell in sorted(a_rows_by_cell(data["rows"]).items()):
        ck = (sym, era, A_CONTROL)
        sc, ac = data["su"].get(ck), data["au"].get(ck)
        for arm in A_ARMS:
            if arm not in cell["arms"]:
                continue
            k = (sym, era, arm)
            sa, aa = data["su"].get(k), data["au"].get(k)
            st = money_diff(sa, sc) if (sa is not None and sc is not None) else None
            ad = money_diff(aa, ac) if (aa is not None and ac is not None) else None
            recs.append({"sym": sym, "era": era, "arm": arm, "family": FAMILY[arm], "static": st, "adaptive": ad, "s_arm": sa, "s_ctl": sc, "a_arm": aa, "a_ctl": ac,
                         "agree": (None if (st is None or ad is None or st["word"] is None or ad["word"] is None) else st["word"] == ad["word"])})
    return recs


def word_counts(recs: list, route: str, arm: str = None) -> dict:
    c = collections.Counter(r[route]["word"] for r in recs if r[route] is not None and (arm is None or r["arm"] == arm) and r[route]["word"] is not None)
    return {"win": c.get("win", 0), "loss": c.get("loss", 0), "tie": c.get("tie", 0), "n": sum(c.values())}


def discordant(recs: list, arm: str = None) -> dict:
    """The cells where the static and the adaptive word differ: how many, and in how many of them the static route is the better word (win > tie > loss).  The two routes of one cell share a tape and a control path: the
    sign test over them is anti-conservative."""
    order = {"loss": 0, "tie": 1, "win": 2}
    both = [r for r in recs if r["static"] is not None and r["adaptive"] is not None and r["static"]["word"] and r["adaptive"]["word"] and (arm is None or r["arm"] == arm)]
    diff = [r for r in both if r["static"]["word"] != r["adaptive"]["word"]]
    better = sum(1 for r in diff if order[r["static"]["word"]] > order[r["adaptive"]["word"]])
    return {"n": len(both), "discordant": len(diff), "static_better": better, "static_worse": len(diff) - better, "p": sign_p(better, len(diff)), "cells": [(r["sym"], r["era"], r["arm"], r["adaptive"]["word"], r["static"]["word"]) for r in diff]}


def pooled_pct(recs: list, route: str, arm: str, sym: str = None, key_ctl: str = "n365_ctl", key_arm: str = "n365_arm"):
    """The change in percent of a count (baskets by default) pooled over the cells of an arm (and a leg): (arm - control) / control; None when the control has none."""
    sel = [r[route] for r in recs if r[route] is not None and r["arm"] == arm and (sym is None or r["sym"] == sym)]
    c = sum(x[key_ctl] for x in sel)
    return (100.0 * (sum(x[key_arm] for x in sel) - c) / c) if c > 0 else None


def mean_dratio(recs: list, route: str, arm: str, sym: str):
    """The mean over the cells of a leg of (yearly ratio of the arm - yearly ratio of the control): income per year per unit of floor, a difference, never a percent of a possibly small parent."""
    v = [x["r_arm"] - x["r_ctl"] for x in (r[route] for r in recs if r[route] is not None and r["arm"] == arm and r["sym"] == sym) if x["r_arm"] is not None and x["r_ctl"] is not None]
    return (sum(v) / len(v)) if v else None


def leg_word(effects: dict, material: float, name: str) -> dict:
    """scripts/leg_or_law.py judge over the legs with a defined effect; word None when fewer than 3 legs have one (the tool would print a verdict on two points).  n = 5 legs can never reach ЗАКОН (the tool's own
    boundary), 7 can."""
    legs = dict((k, v) for k, v in effects.items() if v is not None)
    if len(legs) < 3:
        return {"word": None, "line": "%s: NOT JUDGED (%d legs of defined effect, fewer than 3)" % (name, len(legs)), "r": None}
    r = LL.judge(legs, material=material, name=name)
    v = r["verdict"]
    word = "SIGN" if v.startswith("ЗАКОН ПО ЗНАКУ") else "LAW" if v.startswith("ЗАКОН") else "PAIR" if v.startswith("СВОЙСТВО ПАРЫ") else "NONE" if v.startswith("НИЧЕГО") else "NOLAW"
    line = "%s | material %s | legs %d signed %d positive %d | p_sign %s | top %s %+.3f share %.2f (uniform %.2f) concentrated %s | p without top %s survives %s | WORD: %s" % (
        name, material, r["n_legs"], r["n_signed"], r["pos"], "n/a" if r["p_sign"] != r["p_sign"] else "%.4f" % r["p_sign"], r["top_leg"], r["top_effect"], r["share_top"], r["uniform"], r["concentrated"],
        "-" if r["p_without_top"] != r["p_without_top"] else "%.4f" % r["p_without_top"], r["survives_drop"], word)
    return {"word": word, "line": line, "r": r}


def tape_share(pairs: list) -> tuple:
    """(net baskets removed inside the tape-start half-year of each era, net removed in all, share or None when nothing is removed net); pairs = [(arm unit, control unit)]."""
    first = total = 0
    for era in ERAS:
        sel = [p for p in pairs if p[0]["era"] == era]
        if not sel:
            continue
        lab = T.window_labels(era)[0]
        first += sum(block_n(p[1], lab) - block_n(p[0], lab) for p in sel)
        total += sum(p[1]["n365"] - p[0]["n365"] for p in sel)
    return first, total, ((first / float(total)) if total > 0 else None)


def block_deltas(pairs: list) -> list:
    """[(net baskets removed, (pair, era, half-year))] over the blocks of the pairs, the largest removal first: which few blocks carry an effect."""
    acc = collections.Counter()
    for a, c in pairs:
        labels = set((a.get("blocks") or {})) | set((c.get("blocks") or {}))
        for lab in labels:
            acc[(a["sym"], a["era"], lab)] += block_n(c, lab) - block_n(a, lab)
    return sorted(((v, k) for k, v in acc.items() if v != 0), key=lambda t: (-abs(t[0]), t[1]))


def arm_pairs(recs: list, route: str, arm: str, sym: str = None) -> list:
    """[(arm unit, control unit)] of an arm on a route, for the segment decomposition."""
    key = ("s_arm", "s_ctl") if route == "static" else ("a_arm", "a_ctl")
    return [(r[key[0]], r[key[1]]) for r in recs if r["arm"] == arm and r[route] is not None and (sym is None or r["sym"] == sym)]


def leave_one_out(recs: list, route: str, arm: str) -> list:
    """[(leg left out, net baskets removed by the arm without that leg, cells)]: the effect on the baskets of 365 days or more without each leg in turn."""
    out = []
    for leg in A_LEGS:
        pairs = [p for p in arm_pairs(recs, route, arm) if p[0]["sym"] != leg]
        out.append((leg, sum(p[1]["n365"] - p[0]["n365"] for p in pairs), len(pairs)))
    return out


# ============================================================================== the predictions, WRITTEN BEFORE ANY JOB OF THIS PACKAGE (this block is printed verbatim in every report)

PRED_STAMP = "03:56 28.10.2026"
#: what I had read when the predictions were written (the honest list, printed with them)
PRED_READ = ("(1) the HEADERS of the 71 + 14 saved documents of logs/t485_hist/t514 (champion card, cycle counts, patch keys) and of the 12 S1e static noop documents (card, static True, cycle counts: the static noop holds more cycles than the "
             "adaptive one in 11 of the 12 cells, USDCAD early holds fewer: 795 against 844); (2) the ADAPTIVE column in full: the farm re-runs of all 85 documents (logs/t614_farm_pool/t514, core 41c36b9f): the word of every cell, the money as differences with the drain "
             "split, floor, trades, baskets of 365 days or more and stuck days, and the per-leg words of scripts/leg_or_law.py (adaptive: cap 7 won / 5 tied / 1 lost of 13, cap2 10 / 3 / 1, cap3 9 / 2 / 3, gF 3 / 1 / 10, gH 1 / 3 / 10, pause and "
             "tpause lost; d yearly ratio per leg: cap2, cap3 and gF are LAW on 7 of 7 legs, cap NONE, gH PAIR; the adaptive controls hold 18 baskets in 14 cells); (3) for plan mid: the membership of the 9 dropped and 36 static-flat parents from the "
             "rules and from the early plans, the first changed knee of every row (none on either side in all 45: the ladder never changes), the early-era result T-619.9 (9 of 9 and 36 of 36 identical), which static parent documents of the mid era "
             "exist (26 s19 farm documents, 10 local static documents of EURCAD and USDJPY) - existence only; (4) the sidecars of the S1e, t514 and s19 documents (seconds, peak memory: the static noop is NOT slower than the adaptive one); "
             "(5) the registry results p2_result_1026, p3_result_1027 and p6b_result_1027 (static step arms remove MORE hangs, the lot cap on the static twin loses 4 of 10 against 8, the gate 'off' loses 8 of 14 on the static route).  NOT READ: any "
             "static ARM document of the 71, any static document body of the 14 controls, the static controls' baskets and yearly ratios, any mid-era B document (arm or parent) body, the exposure of the mid parents.")
PRED = (
    (116, 0.75, "MINI (7 jobs one at a time): every job finishes; every config_patch is the asked one with use_adx_gate False added; static True, driver per_side, swap on; every document stands on its own champion card and tape (tick count "
                "equal to the saved document's); the farm core equals the local core and both are 41c36b9f; the static noop of EURCAD early reproduces the S1e static noop cycle for cycle; the static controls of EURCAD and NZDUSD early differ "
                "from the adaptive controls (the route fired); the static gH arm of EURCAD early differs from its static control and its riskoff stats show at least one fire."),
    (117, 0.85, "A: the static noop controls reproduce the S1e static noop documents cycle for cycle in at least 11 of the 12 cells that have one."),
    (118, 0.65, "A: the 14 static controls hold more baskets of 365 days or more than the 14 adaptive controls (18) pooled, and more in at least 4 of the 7 legs."),
    (119, 0.70, "A: the route changes the PARENT: the yearly ratio of the static control differs from the adaptive control's by more than the tie band (tie_verdict not 'tie') in at least 8 of the 14 cells."),
    (120, 0.50, "A: the static word of an arm cell equals the adaptive word in at least 45 of the 71 cells."),
    (121, 0.60, "A: the ladder-cap arms (cap, cap2, cap3) WIN the static yearly-ratio verdict in at least 20 of their 41 cells (adaptive: 26 of 41)."),
    (122, 0.65, "A: the gate arms LOSE on the static route in at least 8 of 14 cells for gF AND at least 8 of 14 for gH (adaptive: 10 and 10)."),
    (123, 0.70, "A: the change of the yearly ratio (arm minus control, mean of the leg's cells) is positive in at least 5 of 7 legs for cap2 AND for cap3 on the static route (adaptive: 7 and 7)."),
    (124, 0.80, "A: the change of the yearly ratio of gF is negative in at least 5 of 7 legs on the static route (adaptive: 7 of 7)."),
    (125, 0.70, "A: the piggy-bank floor of the gate arms is below the control's (floor ratio under 0.999) in at least 20 of the 28 gF + gH cells on the static route (adaptive: 23)."),
    (126, 0.75, "A: the floor of the ladder-cap arms is below the control's in at least 33 of the 41 cells on the static route (adaptive: 37)."),
    (127, 0.60, "A: on the static route the gF arms hold at most half of their controls' baskets of 365 days or more pooled over the 14 cells AND the gH arms hold fewer than their controls (adaptive: 5 and 14 against 18)."),
    (128, 0.70, "A: the stuck days of cap3 pooled over its 14 cells exceed the controls' on the static route (adaptive: 14960 against 11105)."),
    (129, 0.95, "A: the DRAIN column of the money decomposition is non-zero in at least one gH cell and exactly zero in every cell of every other arm (the end-mark defect of the earlier scorers cannot recur)."),
    (130, 0.65, "A: pause AND tpause (NZDUSD early, the only cells of these arms) LOSE the static verdict, as on the adaptive route."),
    (131, 0.55, "A: among the three arms whose adaptive per-leg word of the yearly-ratio change is LAW (cap2, cap3, gF) at most 2 keep the word LAW or SIGN on the static route (the transfer count; adaptive 3 of 3)."),
    (132, 0.93, "B: all 9 adaptive mdp arms of the dropped parents are identical to their same-launch farm parent on the mid era (9 of 9)."),
    (133, 0.85, "B: at least 35 of the 36 static mdp arms are identical to their static parent of the same launch on the mid era."),
    (134, 0.70, "B: all 36 static mdp arms are identical to their static parent of the same launch (36 of 36)."),
    (135, 0.85, "B (only if the optional stage 3 runs): at least 25 of the 26 static parents an s19 farm document serves reproduce that document cycle for cycle in this launch."),
    (136, 0.70, "B: at least 9 of the 10 static parents that only a LOCAL static document serves (EURCAD, USDJPY) equal that document cycle for cycle."),
    (137, 0.80, "B: at least 30 of the 45 arm rows have a basket deeper than the old stop in their parent's mid document (the earlier exposure; the early rows ranged 1 to 1214)."),
    (138, 0.99, "B: the number of rows INFORMATIVE on the first changed knee is 0 of 45 (the ladder never changes for these populations: an arithmetic check of the plan, printed beside the identities)."),
    (139, 0.97, "B: every arm row whose cycles are identical to its parent's has the same income and the same floor (money follows cycles)."),
    (140, 0.80, "A: the net baskets of 365 days or more that gF removes on the static route stay positive when each leg is left out in turn (no single leg carries the removal), provided gF removes baskets at all."),
)
PROB = dict((i, p) for i, p, _t in PRED)
PRED_TEXT = dict((i, t) for i, _p, t in PRED)
PRED_DIGEST = "907adda12fec5fe9e97d92266d5fe69e"                         # md5 of prediction_text(), frozen when the text was final (a prediction is not edited after its run); the self-test recomputes it
P117_MIN, P118_LEGS, P119_MIN, P120_MIN, P121_MIN, P122_MIN, P123_LEGS, P124_LEGS, P125_MIN, P126_MIN = 11, 4, 8, 45, 20, 8, 5, 5, 20, 33
P127_SHARE, P131_MAX, P132_ALL, P133_MIN, P134_ALL, P135_MIN, P136_MIN, P137_MIN, P138_ROWS = 0.5, 2, 9, 35, 36, 25, 9, 30, 0
ADAPTIVE_CONTROL_BASKETS = 18                    # the adaptive controls' baskets in the 14 cells (read before the predictions)
#: per arm, A: P(the static word of the cell equals the adaptive word), a guess; the table is printed with the predictions
PER_ARM_A = {"cap": 0.60, "cap2": 0.60, "cap3": 0.55, "gF": 0.75, "gH": 0.70, "pause": 0.65, "tpause": 0.65}
#: per leg, A: P(the static gF verdict of the leg's cells is a loss in both eras) - the live legs' own guess
PER_LEG_GF = {"USDJPY": 0.70, "USDCAD": 0.50, "NZDUSD": 0.80, "GBPCHF": 0.70, "EURCAD": 0.60, "GBPCAD": 0.45, "NZDCHF": 0.75}
DECISIONS = (
    "A (the verdict families of T-594 / T-608 on the LIVE route): the adaptive verdicts TRANSFER when (120) holds (45 or more of 71 words equal) AND the transfer count (131) is 3 (cap2, cap3 and gF keep a LAW or SIGN word on the static route): the "
    "per-leg statements of the cap and gate family are restated with the static numbers beside the adaptive ones and nothing else changes.  They do NOT transfer when fewer than 45 words agree OR two or more of the three words change: then every "
    "leg statement on the ladder-cap and gate arms owes its static restatement before any proposal, and the adaptive table of T-594 / T-608 is labelled 'adaptive route' wherever it is quoted.  Between (one word changes, agreement 45 or more) the "
    "changed word is NAMED by leg and the rest stands.  A word that changed in a cell is judged against the route-to-route difference of the SAME cell's parent (119: the static control is another parent) and against the discordant pairs (a sign "
    "test over cells that share a tape is anti-conservative: it is printed as a reference, never as a verdict) before it is read as a property of a route.  Per leg first: a pooled count is a reference.  A search is not designed by any outcome; "
    "nothing here changes a live bot, a set or a champion.",
    "B (the mid era of the S1n complement): all 9 + 36 arms identical to their same-launch parent and the informative count 0 of 45 (138) -> the identity is MEASURED on the mid era as it was on the early era (9 of 9, 36 of 36) and, because the rows "
    "were chosen where the changed path is unreachable, it confirms the lot ARITHMETIC and the engine's determinism on a longer history, NOT the ladder: the sentence 'the corrected drop rule dropped parents that would not move' stands as an "
    "arithmetic statement with 45 measured identities on two eras.  A row that differs -> a COUNTEREXAMPLE, listed by leg with its differing cycles by side and depth; the invariance sentence is withdrawn for it and for its leg until the "
    "core-digger names the mechanism (the stop field would then act on something besides the lot ladder).  A row identical to its same-launch parent and different from its second reference (an s19 or a local static document) is CORE DRIFT of the "
    "second reference, named, not a counterexample.  An identical row whose income or floor differs from its parent's (139) is a defect of the unit extractor or of the engine's money path, named before anything else is read.  The positive "
    "control of the instrument is D1c of T-619.9 (every sell basket of 11 levels or more differs, 7 of 7 on the mid era).",
)


def prediction_text() -> str:
    """The text the digest freezes: the written predictions, the per-arm and per-leg tables, the bars and the decision rules, exactly as printed."""
    bars = json.dumps([P117_MIN, P118_LEGS, P119_MIN, P120_MIN, P121_MIN, P122_MIN, P123_LEGS, P124_LEGS, P125_MIN, P126_MIN, P127_SHARE, P131_MAX, P132_ALL, P133_MIN, P134_ALL, P135_MIN, P136_MIN, P137_MIN, P138_ROWS, ADAPTIVE_CONTROL_BASKETS])
    return ("\n".join("(%d) p=%.2f %s" % (i, p, t) for i, p, t in PRED) + "\n" + json.dumps(PER_ARM_A, sort_keys=True) + "\n" + json.dumps(PER_LEG_GF, sort_keys=True) + "\n" + bars + "\n" + "\n".join(DECISIONS))


def prediction_lines() -> list:
    L = ["PREDICTIONS (116)-(140), written %s by date BEFORE any job of this package (no document of a row of these plans exists); the probabilities are beliefs (ДОГАДКА), not computations:" % PRED_STAMP,
         "  CELLS I HAD ALREADY READ: " + PRED_READ]
    for i, p, txt in PRED:
        L.append("  (%d) p=%.2f  %s" % (i, p, txt))
    L.append("PER ARM, A (P that the static word of the cell equals the adaptive word): " + "; ".join("%s %.2f" % kv for kv in PER_ARM_A.items()))
    L.append("PER LEG, A (P that the static gF verdict is a loss in BOTH eras of the leg): " + "; ".join("%s %.2f" % kv for kv in PER_LEG_GF.items()))
    L.append("DECISION RULES (written with the predictions):")
    L += ["  " + d for d in DECISIONS]
    return L


# ============================================================================== THE AMENDMENT of 28.10.2026 (AFTER mini-run 1, BEFORE the full plans): the engine refuses the static gF / gH twin

#: The block above (116)-(140) is NOT edited: its digest stays.  This block is written after the first mini-run of the chain (09:08-09:43 on 28.10, 6 of 7 PASS) and says what that run changed.
AMEND_STAMP = "11:38 28.10.2026"
AMEND_FACTS = ("MINI-RUN 1 (docs/reports/T619_static_twins_mini_run1.txt, the chain log logs/T619_static_twins_chain.log): M1 EURCAD early static noop PASS (identical to the S1e static noop, 9338 cycles against 5933 of the adaptive noop); "
               "M2 EURCAD early static gH FAILED: the farm worker died with ValueError 'run_fixed_pass: force_static=True (the static twin) would switch off, without a word, riskoff_windows (buy)=[...]' - the ENGINE REFUSES BY DESIGN a "
               "static twin of an arm that carries riskoff windows, so the 28 documents of gF (14) and gH (14) have NO static twin on the history path (the live static bots do not run the windows at all); M3 GBPCHF early cap3 PASS "
               "(2908 cycles against 2011 of its adaptive twin); M4 NZDUSD early static noop PASS (1337 cycles against 1231 of the adaptive noop: the first static history run of that champion works); M5 NZDUSD early static pause PASS "
               "(921 cycles against 1337 of the static control, 735 s, not the 2842 s of the adaptive twin); M6 and M7 NZDCHF mid PASS (the static mdp arm equals its static parent of this launch, 2740 cycles, 0 positions differ, and the parent equals its "
               "s19 document: 1 of 36 and 1 of 26 cells of (133) (134) (135) are READ); farm core 41c36b9f equal to the local one; peak memory 17.2 GB at mid.")
AMEND_LIMIT = ("ГРАНИЦА КОРПУСА (typed): the T-594 / T-608 gate verdicts (gF, gH: the riskoff windows of the T-511 alarm) are ADAPTIVE-ONLY BY CONSTRUCTION on the history path: the engine does not run them on the static route, and the live static bots "
               "do not run the windows at all, so those verdicts say NOTHING about the live route; no run can cure it (a static riskoff would be a different lever, not a twin).")
AMEND_NOT_SCORABLE = (120, 122, 124, 125, 127, 129, 131, 140)      # the items that need a static gF / gH document, or the 71-document denominator: NOT SCORABLE as written
AMEND_PRED = (
    (141, 0.50, "A (replaces (120)): the static word of an arm cell equals the adaptive word in at least 28 of the 43 cells that have a static twin (the bar 45 of 71 scaled to 43)."),
    (142, 0.88, "MINI (replaces (116) after run 1): the amended mini-run - M2 is now the static cap2 arm of the early cell with the largest relative change of saved cycles outside the pair of M3, no riskoff fire is demanded - finishes with all 7 jobs PASS "
                "(the other six jobs passed in run 1)."),
    (143, 0.80, "A: the static tpause job (trade_pauses, NZDUSD early) finishes with a document, i.e. the engine does not refuse its windows as it refuses the riskoff windows (the static pause did not refuse its new_position_pauses)."),
)
AMEND_BAR_141 = 28
AMEND_DECISIONS = (
    "AMENDMENT RULES: plan arms is 14 static controls + 43 arms (cap 13, cap2 14, cap3 14, pause 1, tpause 1) = 57 jobs; the 28 gate documents are documented refusals and are NOT launched. (116) as written is a MISS (M2 refused, 6 of 7); (142) replaces it. "
    "(120) is replaced by (141). (122) (124) (125) (127) (129) (131) (140) are NOT SCORABLE because they need a static gF / gH document that cannot exist; they are printed as NOT SCORABLE, never as HIT or MISS. The decision rule A of the original block is read "
    "on the cap family and the pauses only: the adaptive verdicts of cap, cap2, cap3 TRANSFER to the live route when (141) holds AND cap2 and cap3 keep a LAW or SIGN word of the yearly-ratio change on the static route; they do NOT transfer when fewer than 28 of 43 "
    "words agree OR cap2 and cap3 both lose their word; one lost word is NAMED by leg. The gate verdicts get no static restatement (" + "ГРАНИЦА КОРПУСА" + " above). If the static tpause job is refused by the engine, its document is missing, (143) is a MISS and the "
    "pause family keeps the single static cell of pause. Nothing changes a live bot, a set or a champion.",
)


def amendment_text() -> str:
    """The text the amendment digest freezes (separately from the digest of the original block)."""
    return ("\n".join("(%d) p=%.2f %s" % (i, p, t) for i, p, t in AMEND_PRED) + "\n" + json.dumps(list(AMEND_NOT_SCORABLE)) + "\n" + str(AMEND_BAR_141) + "\n" + AMEND_FACTS + "\n" + AMEND_LIMIT + "\n" + "\n".join(AMEND_DECISIONS))


AMEND_DIGEST = "14748a3bef1db5bc26c2a9a190b191e6"
PROB.update(dict((i, p) for i, p, _t in AMEND_PRED))
PRED_TEXT.update(dict((i, t) for i, _p, t in AMEND_PRED))


def amendment_lines() -> list:
    L = ["AMENDMENT of %s by date (AFTER the first mini-run of the chain, BEFORE the full plans; the block above is not edited, digest %s; this block's digest %s):" % (AMEND_STAMP, PRED_DIGEST[:8], AMEND_DIGEST[:8]),
         "  FACTS: " + AMEND_FACTS, "  " + AMEND_LIMIT,
         "  NOT SCORABLE as written (printed as such, never HIT or MISS): " + ", ".join("(%d)" % i for i in AMEND_NOT_SCORABLE) + "; (116) as written is a MISS at run 1 (6 of 7)."]
    for i, p, txt in AMEND_PRED:
        L.append("  (%d) p=%.2f  %s" % (i, p, txt))
    L += ["  " + d for d in AMEND_DECISIONS]
    return L


def item(i: int, hit, value: str, alts=None) -> dict:
    return {"id": i, "text": PRED_TEXT[i], "p": PROB[i], "hit": hit, "value": value, "alts": list(alts or [])}


def word_of_hit(it: dict) -> str:
    if it.get("incomplete"):
        return "INCOMPLETE"
    return "NOT SCORABLE" if it["hit"] is None else ("HIT" if it["hit"] else "MISS")


# ============================================================================== the items of plan arms, scored by their own text

def route_ctl_pairs(data: dict) -> list:
    """[(sym, era, static control unit, adaptive control unit)] of the cells that have both controls."""
    out = []
    for (sym, era), cell in sorted(a_rows_by_cell(data["rows"]).items()):
        ck = (sym, era, A_CONTROL)
        if data["su"].get(ck) is not None and data["au"].get(ck) is not None:
            out.append((sym, era, data["su"][ck], data["au"][ck]))
    return out


def leg_effects(recs: list, route: str, arm: str, kind: str) -> dict:
    """{leg: effect} of an arm on a route: kind 'ratio' = the mean change of the yearly ratio over the leg's cells; kind 'stuck' = the change in percent of the pooled stuck days."""
    if kind == "ratio":
        return dict((s, mean_dratio(recs, route, arm, s)) for s in A_LEGS)
    return dict((s, pooled_pct(recs, route, arm, s, "stuck_ctl", "stuck_arm")) for s in A_LEGS)


def n_pos(eff: dict) -> int:
    return sum(1 for v in eff.values() if v is not None and v > 0)


def n_neg(eff: dict) -> int:
    return sum(1 for v in eff.values() if v is not None and v < 0)


def floor_below(recs: list, arms: tuple) -> tuple:
    sel = [r["static"] for r in recs if r["arm"] in arms and r["static"] is not None and r["static"]["floor_x"] is not None]
    return sum(1 for x in sel if x["floor_x"] < 0.999), len(sel)


def a_items(data: dict, recs: list, amended: bool = True) -> list:
    """Predictions (117)-(131), (140) and the amendment items (141), (143) at their bars, each judged by its own text.  With `amended` (the default of every command) the items that need a static gF / gH document or the
    71-document denominator (AMEND_NOT_SCORABLE) are printed NOT SCORABLE, never HIT or MISS: the engine refuses the static twin of the riskoff arms.  The self-test turns the override off to pin the thresholds of the logic itself.
    An item whose documents are not all there keeps its numbers and loses its word (mark_incomplete)."""
    items = []
    # (117) the static controls against the S1e static noop documents
    cmp1 = data["cmp_e1"]
    ident = sum(1 for c in cmp1.values() if c["identical"])
    differ = ["%s %s: %d positions, %d moved" % (k[0], k[1], c["n_differ"], c["n_moved"]) for k, c in sorted(cmp1.items()) if not c["identical"]]
    items.append(item(117, (ident >= P117_MIN) if cmp1 else None, "%d of %d identical to the S1e static noop" % (ident, len(cmp1)), differ))
    # (118) / (119) the route changes the parent
    pairs = route_ctl_pairs(data)
    s_sum, a_sum = sum(p[2]["n365"] for p in pairs), sum(p[3]["n365"] for p in pairs)
    legs_more = [s for s in A_LEGS if sum(p[2]["n365"] for p in pairs if p[0] == s) > sum(p[3]["n365"] for p in pairs if p[0] == s)]
    per_leg = ["%s %d -> %d" % (s, sum(p[3]["n365"] for p in pairs if p[0] == s), sum(p[2]["n365"] for p in pairs if p[0] == s)) for s in A_LEGS]
    items.append(item(118, (s_sum > a_sum and len(legs_more) >= P118_LEGS) if pairs else None, "static controls hold %d baskets against the adaptive controls' %d (%d cells); more in %d legs: %s" % (s_sum, a_sum, len(pairs), len(legs_more), ", ".join(legs_more) or "none"),
                      ["per leg (adaptive -> static): " + "; ".join(per_leg), "adaptive controls' baskets read before the predictions: %d" % ADAPTIVE_CONTROL_BASKETS]))
    moved = [(p[0], p[1], AR.tie_verdict(p[3]["yearly"], p[2]["yearly"]), p[3]["yearly"], p[2]["yearly"]) for p in pairs]
    n_moved = sum(1 for m in moved if m[2] is not None and m[2] != "tie")
    items.append(item(119, (n_moved >= P119_MIN) if pairs else None, "%d of %d cells: the static control's yearly ratio is outside the tie band of the adaptive control's" % (n_moved, len(pairs)),
                      ["%s %s: adaptive control %s, static control %s (%s)" % (m[0], m[1], _f(m[3]), _f(m[4]), m[2]) for m in moved]))
    # (120) the words
    both = [r for r in recs if r["agree"] is not None]
    agree = sum(1 for r in both if r["agree"])
    per = ["%s %d of %d" % (a, sum(1 for r in both if r["arm"] == a and r["agree"]), sum(1 for r in both if r["arm"] == a)) for a in A_ARMS if any(r["arm"] == a for r in both)]
    items.append(item(120, (agree >= P120_MIN) if both else None, "%d of %d static words equal the adaptive word" % (agree, len(both)), ["per arm: " + "; ".join(per)]))
    # (121) the ladder-cap arms
    wc = word_counts(recs, "static")
    cap = {"win": 0, "loss": 0, "tie": 0, "n": 0}
    for a in ("cap", "cap2", "cap3"):
        w = word_counts(recs, "static", a)
        for k in cap:
            cap[k] += w[k]
    items.append(item(121, (cap["win"] >= P121_MIN) if cap["n"] else None, "cap family static: %d won / %d tied / %d lost of %d" % (cap["win"], cap["tie"], cap["loss"], cap["n"]),
                      ["%s static %s, adaptive %s" % (a, _wc(word_counts(recs, "static", a)), _wc(word_counts(recs, "adaptive", a))) for a in ("cap", "cap2", "cap3")]))
    # (122) the gate arms
    wf, wh = word_counts(recs, "static", "gF"), word_counts(recs, "static", "gH")
    items.append(item(122, (wf["loss"] >= P122_MIN and wh["loss"] >= P122_MIN) if (wf["n"] and wh["n"]) else None, "gF static %s; gH static %s" % (_wc(wf), _wc(wh)),
                      ["gF adaptive %s; gH adaptive %s" % (_wc(word_counts(recs, "adaptive", "gF")), _wc(word_counts(recs, "adaptive", "gH")))]))
    # (123) (124) the signs per leg
    e2, e3, ef = leg_effects(recs, "static", "cap2", "ratio"), leg_effects(recs, "static", "cap3", "ratio"), leg_effects(recs, "static", "gF", "ratio")
    items.append(item(123, (n_pos(e2) >= P123_LEGS and n_pos(e3) >= P123_LEGS) if (any(v is not None for v in e2.values()) and any(v is not None for v in e3.values())) else None,
                      "cap2: %d of 7 legs positive, cap3: %d of 7" % (n_pos(e2), n_pos(e3)), ["cap2 " + _effs(e2), "cap3 " + _effs(e3)]))
    items.append(item(124, (n_neg(ef) >= P124_LEGS) if any(v is not None for v in ef.values()) else None, "gF: %d of 7 legs negative" % n_neg(ef), ["gF " + _effs(ef)]))
    # (125) (126) the floors
    g_b, g_n = floor_below(recs, ("gF", "gH"))
    c_b, c_n = floor_below(recs, ("cap", "cap2", "cap3"))
    items.append(item(125, (g_b >= P125_MIN) if g_n else None, "gate arms: floor below the control's in %d of %d cells" % (g_b, g_n)))
    items.append(item(126, (c_b >= P126_MIN) if c_n else None, "ladder-cap arms: floor below the control's in %d of %d cells" % (c_b, c_n)))
    # (127) the baskets of the gate arms
    def basket_sum(arm):
        x = [r["static"] for r in recs if r["arm"] == arm and r["static"] is not None]
        return sum(v["n365_ctl"] for v in x), sum(v["n365_arm"] for v in x), len(x)
    fc, fa, fn_ = basket_sum("gF")
    hc, ha, hn = basket_sum("gH")
    items.append(item(127, ((fa <= P127_SHARE * fc) and (ha < hc)) if (fn_ and hn) else None, "gF arms hold %d of the controls' %d baskets, gH arms %d of %d" % (fa, fc, ha, hc), ["cells: gF %d, gH %d" % (fn_, hn)]))
    # (128) stuck days of cap3
    x = [r["static"] for r in recs if r["arm"] == "cap3" and r["static"] is not None]
    sc, sa = sum(v["stuck_ctl"] for v in x), sum(v["stuck_arm"] for v in x)
    items.append(item(128, (sa > sc) if x else None, "cap3 static stuck days %.0f against the controls' %.0f (%d cells)" % (sa, sc, len(x))))
    # (129) the drain column
    drains = [(r["arm"], r["sym"], r["era"], r["static"]["d_drain"]) for r in recs if r["static"] is not None]
    gh_nz = [d for d in drains if d[0] == "gH" and abs(d[3]) > 1e-6]
    other_nz = [d for d in drains if d[0] != "gH" and abs(d[3]) > 1e-6]
    items.append(item(129, (len(gh_nz) >= 1 and not other_nz) if drains else None, "non-zero drain in %d gH cells and in %d cells of other arms" % (len(gh_nz), len(other_nz)),
                      ["other arms with a drain: " + ", ".join("%s %s %s %.1f" % d for d in other_nz[:5])] if other_nz else []))
    # (130) pause, tpause
    wp, wt = word_counts(recs, "static", "pause"), word_counts(recs, "static", "tpause")
    items.append(item(130, (wp["loss"] == 1 and wt["loss"] == 1) if (wp["n"] and wt["n"]) else None, "pause static %s; tpause static %s" % (_wc(wp), _wc(wt))))
    # (131) the transfer count
    words = {}
    for a in ("cap2", "cap3", "gF"):
        words[a] = (leg_word(leg_effects(recs, "static", a, "ratio"), BAR_RATIO, a + " static d_ratio")["word"], leg_word(leg_effects(recs, "adaptive", a, "ratio"), BAR_RATIO, a + " adaptive d_ratio")["word"])
    keep = sum(1 for a, (ws, _wa) in words.items() if ws in ("LAW", "SIGN"))
    items.append(item(131, (keep <= P131_MAX) if all(ws is not None for ws, _wa in words.values()) else None, "%d of 3 keep LAW or SIGN on the static route" % keep, ["%s: static %s, adaptive %s" % (a, ws, wa) for a, (ws, wa) in words.items()]))
    # (140) the gF removal, leave-one-leg-out
    net = sum(p[1]["n365"] - p[0]["n365"] for p in arm_pairs(recs, "static", "gF"))
    loo = leave_one_out(recs, "static", "gF")
    items.append(item(140, (all(v > 0 for _l, v, _n in loo)) if net > 0 else None, "gF net baskets removed %d; without each leg: %s" % (net, "; ".join("%s %d" % (l, v) for l, v, _n in loo)),
                      [] if net > 0 else ["gF removes no baskets on the static route: the item is NOT SCORABLE (its condition 'provided gF removes baskets at all' is not met)"]))
    items.append(item(141, (agree >= AMEND_BAR_141) if both else None, "%d of %d static words equal the adaptive word (cells that have a static twin)" % (agree, len(both)), ["per arm: " + "; ".join(per)] if per else []))
    tp = [r for r in recs if r["arm"] == "tpause"]
    items.append(item(143, (tp[0]["static"] is not None) if tp else None, "the static tpause document %s" % ("is there" if (tp and tp[0]["static"] is not None) else "is missing (the engine may have refused its windows)"), []))
    if amended:
        for it in items:
            if it["id"] in AMEND_NOT_SCORABLE:
                it["hit"] = None
                it["value"] = "NOT SCORABLE (amendment of %s): the engine refuses the static twin of gF / gH, so there is no document to read%s" % (AMEND_STAMP, "; the bar of 45 of 71 is replaced by (141)" if it["id"] == 120 else "")
                it["alts"] = []
                it["amended"] = True
    return sorted(items, key=lambda it: it["id"])


def _wc(w: dict) -> str:
    return "%d won / %d tied / %d lost of %d" % (w["win"], w["tie"], w["loss"], w["n"])


def _effs(eff: dict) -> str:
    return ", ".join("%s %s" % (s, "n/a" if v is None else "%+.3f" % v) for s, v in eff.items())


def mark_incomplete(items: list, n_missing: int) -> list:
    """An item whose documents are not all there keeps its numbers and loses its word (a half-finished campaign is not a MISS)."""
    if n_missing > 0:
        for it in items:
            if it.get("amended"):
                continue
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (n_missing, word_of_hit(it)))
            it["incomplete"] = True
    return items


# ============================================================================== the tables and the report of plan arms

def _m(x, nd=0) -> str:
    return "n/a" if x is None else ("%+." + str(nd) + "f") % x


def a_table_lines(recs: list) -> list:
    """Per arm, per leg and era: the STATIC word and money (differences against the static control of the cell) beside the ADAPTIVE word and its change of income; floor and trades as ratios; baskets and stuck days
    control -> arm.  Legs are listed in the order of the plan (never ranked); the unit of evidence is the cell."""
    L = []
    for arm in A_ARMS:
        sel = [r for r in recs if r["arm"] == arm]
        if not sel:
            continue
        L.append("ARM %s (%s): static against its static control | adaptive against its adaptive control" % (arm, FAMILY[arm]))
        L.append("  %-7s %-5s | %-4s %6s %6s %8s %8s %8s %9s %6s %6s %7s %13s | %-4s %6s %8s %6s" % ("leg", "era", "word", "r ctl", "r arm", "d closed", "d drain", "d end", "d income", "floor", "trades", "n365", "stuck c->a", "word", "r arm", "d income", "floor"))
        for r in sel:
            s, a = r["static"], r["adaptive"]
            if s is None:
                L.append("  %-7s %-5s | no static document yet" % (r["sym"], r["era"]))
                continue
            L.append("  %-7s %-5s | %-4s %6s %6s %8s %8s %8s %9s %6s %6s %3d->%-3d %6.0f->%-6.0f | %-4s %6s %8s %6s" % (
                r["sym"], r["era"], s["word"], _f(s["r_ctl"]), _f(s["r_arm"]), _m(s["d_closed"]), _m(s["d_drain"]), _m(s["d_end"]), _m(s["d_income"]), _f(s["floor_x"]), _f(s["trades_x"]), s["n365_ctl"], s["n365_arm"],
                s["stuck_ctl"], s["stuck_arm"], a["word"] if a else "-", _f(a["r_arm"]) if a else "-", _m(a["d_income"]) if a else "-", _f(a["floor_x"]) if a else "-"))
        ws, wa = word_counts(recs, "static", arm), word_counts(recs, "adaptive", arm)
        dc = discordant(recs, arm)
        L.append("  %s: static %s | adaptive %s | words differ in %d of %d cells (static the better word in %d, worse in %d; sign test p %s over cells that share a tape: a reference, anti-conservative)" % (
            arm, _wc(ws), _wc(wa), dc["discordant"], dc["n"], dc["static_better"], dc["static_worse"], _f(dc["p"], "%.3f")))
        L.append("")
    return L


def a_route_lines(data: dict) -> list:
    """The route-to-route difference of the PARENT: the static control against the adaptive control of the same cell (a word that changed between routes is first compared with this)."""
    L = ["ROUTE-TO-ROUTE DIFFERENCE OF THE CONTROL (the parent of every arm of the cell): adaptive control -> static control",
         "  %-7s %-5s %8s %8s %8s %8s %9s %7s %13s %-5s" % ("leg", "era", "r adapt", "r stat", "floor x", "trades x", "n365 a->s", "cycles", "stuck a->s", "tie?")]
    for sym, era, s, a in route_ctl_pairs(data):
        L.append("  %-7s %-5s %8s %8s %8s %8s %4d->%-4d %7s %6.0f->%-6.0f %-5s" % (sym, era, _f(a["yearly"]), _f(s["yearly"]), _f(s["floor"] / a["floor"] if a["floor"] else None), _f(float(s["trades"]) / a["trades"] if a["trades"] else None),
                                                                                a["n365"], s["n365"], "%d->%d" % (a["n_cyc"], s["n_cyc"]), a["stuck"], s["stuck"], AR.tie_verdict(a["yearly"], s["yearly"])))
    return L


def a_leg_lines(recs: list) -> list:
    """PER LEG, first: the word of scripts/leg_or_law.py for the change of the yearly ratio (material BAR_RATIO) and for the change of the stuck days in percent (material BAR_PCT), static beside adaptive.  Seven legs can reach
    LAW, five never can (the tool's boundary); a word on a unit of one pair and era that share a tape is a reference to the cell table above."""
    L = ["PER-LEG WORDS (scripts/leg_or_law.py; effect of a leg = the mean change of the yearly ratio over its cells | the change of its pooled stuck days in percent; the LEG is the unit)"]
    for arm in A_WORD_ARMS:
        for kind, mat, lab in (("ratio", BAR_RATIO, "d yearly ratio"), ("stuck", BAR_PCT, "stuck days pct")):
            es, ea = leg_effects(recs, "static", arm, kind), leg_effects(recs, "adaptive", arm, kind)
            L.append("  %s %s static : %s" % (arm, lab, _effs(es)))
            L.append("  %s %s adaptive: %s" % (arm, lab, _effs(ea)))
            L.append("    static  -> " + leg_word(es, mat, "%s static %s" % (arm, lab))["line"])
            L.append("    adaptive-> " + leg_word(ea, mat, "%s adaptive %s" % (arm, lab))["line"])
    return L


def a_segment_lines(recs: list) -> list:
    """SEGMENTS of the claim 'the arm removes baskets of 365 days or more' (static route): the net removal, the tape-start half-year share, leave-one-pair-out, the few blocks that carry it."""
    L = ["SEGMENT DECOMPOSITION (static route; net baskets of 365 days or more removed by the arm = control minus arm, pooled over the arm's cells)"]
    for arm in A_WORD_ARMS:
        pairs = arm_pairs(recs, "static", arm)
        if not pairs:
            continue
        first, total, share = tape_share(pairs)
        loo = leave_one_out(recs, "static", arm)
        top = block_deltas(pairs)[:3]
        L.append("  %s: net removed %d in %d cells; inside the tape-start half-years %d (share %s); without a leg: %s; top blocks: %s" % (
            arm, total, len(pairs), first, _f(share), "; ".join("%s %d" % (l, v) for l, v, _n in loo), "; ".join("%s %s %s %+d" % (k[0], k[1], k[2], v) for v, k in top) or "none"))
    return L


def refused_records(data: dict) -> list:
    """Adaptive records of the documented refusals (the gate arms): the adaptive arm against the adaptive control of the cell; the static side is None by construction."""
    out = []
    for x in data.get("refused") or []:
        a = (data.get("refused_au") or {}).get((x["sym"], x["era"], x["arm"]))
        c = data["au"].get((x["sym"], x["era"], A_CONTROL))
        if a is not None and c is not None:
            out.append({"sym": x["sym"], "era": x["era"], "arm": x["arm"], "static": None, "adaptive": money_diff(a, c)})
    return out


def refused_lines(data: dict) -> list:
    """The documented refusals: what the engine refuses, the typed limit, and the adaptive column of the refused documents as a fact to compare with."""
    ref = data.get("refused") or []
    L = ["ARMS WITHOUT A STATIC TWIN (documented refusals, NOT launched): the engine refuses the static twin of an arm that carries riskoff windows (run_fixed_pass, force_static; mini-run 1 of 28.10, M2): %d documents" % len(ref), "  " + AMEND_LIMIT]
    recs = refused_records(data)
    for arm in A_REFUSED_ARMS:
        xs = [r["adaptive"] for r in recs if r["arm"] == arm]
        if not xs:
            continue
        L.append("  %s adaptive (the only column that exists): %s; floor below the control in %d of %d cells; baskets %d -> %d; stuck days %.0f -> %.0f" % (
            arm, _wc(word_counts(recs, "adaptive", arm)), sum(1 for x in xs if x["floor_x"] is not None and x["floor_x"] < 0.999), len(xs), sum(x["n365_ctl"] for x in xs), sum(x["n365_arm"] for x in xs),
            sum(x["stuck_ctl"] for x in xs), sum(x["stuck_arm"] for x in xs)))
    return L


def caveats_arms() -> list:
    return ["TYPED CAVEATS:",
            "  - " + AMEND_LIMIT,
            "  - DEBT (owner T-594): the gate windows of pause / tpause / gF / gH are the OLD windows (copied intervals of the pre-T-521 rule, the documents' own patches); a verdict on the arms as today's code builds them is a different experiment.",
            "  - DEBT (owner T-619): the scorers of plan arms and plan mid were exercised on fakes before the first real score; the first real score must be read by an independent reader before any summary.",
            "  - DEBT (owner T-619): no local engine twin of a STATIC arm of this family; the farm path was proven on static parents and on static step arms of one unit (T-619.9 D4), not on a riskoff or a ladder-cap arm.",
            "  - DEBT (owner T-243): no MT5 oracle for any number here (the tester was removed; the clone reproduces its own documents).",
            "  - %s: the 43 static arm documents are 14 leg-era cells on 7 price paths; the arms of one cell share ONE tape and the 7 legs share currencies: a count over arms or cells, and every sign test printed here, is anti-conservative." % BORDER,
            "  - %s: the champions are tuned on OUR tape (2022-2026), not on 2010-2022: the history cells are out of sample for them, and the static noop of each is one more parent whose hangs are what they are." % BORDER,
            "  - DEBT (owner T-619): the trades column of gH counts the drain events as cycles of their own (t514.adjusted_leg), so it is not the number of cycle rows of the document; a column of document cycle rows beside it is owed to this scorer (closed profit, drain pieces and end mark are apart, income is their sum)."]


def plain_arms(recs: list, items: list) -> list:
    n = len([r for r in recs if r["static"] is not None])
    hit = sum(1 for it in items if it["hit"] is True and not it.get("incomplete"))
    L = ["  Живые боты торгуют в статике, а слово по рукам стадии 1 (потолок лестницы, ворота риска, паузы) было сказано на адаптивном маршруте. Здесь те же %d документов рук пересчитаны статикой и сравнены с статическим контролем той же ячейки." % n,
         "  Сначала смотрится сам контроль: статический родитель - другой родитель, у него другие висяки и другое годовое отношение, и слово руки меняется вместе с ним. Потом слово руки по ячейкам и по ногам, и только в конце общий счёт.",
         "  Оправдались %d из %d пунктов предсказаний этого пакета (116 и далее); каждый пункт и его исход напечатаны выше." % (hit, len(items)),
         "  ДОГАДКА: самое вероятное - потолок лестницы останется дешёвым способом снизить пол и на статике, ворота риска останутся платой, а слово изменится в половине ячеек из-за смены родителя. Это ставка, а не вычисление."]
    return L


def render_arms(data: dict, recs: list, items: list, info: dict) -> str:
    L = ["T-619 P8a ARMS: THE 43 STAGE-1 ARM DOCUMENTS OF T-594 / T-608 THAT HAVE A STATIC TWIN, ON THE STATIC (LIVE) ROUTE, history eras, against the static noop of the same cell (owner T-594; the 28 gate documents are refused by the engine)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_static_twins.py --score arms` from the farm documents logs/t614_farm_pool/{%s} (static), logs/t614_farm_pool/%s (adaptive twin, core 41c36b9f) and %s (S1e static noop), "
         "plan file logs/t619/twins/plan_arms.json (sha256 %s); script md5 %s; no engine run by the scorer." % (PROV, info["when"], SUB_A, SUB_ADAPTIVE_TWIN, SUB_S1E, info["plan_sha"], info["md5"]),
         "",
         "POPULATION. %d static documents of %d rows present (%d missing), adaptive twins missing %d; arms cap 13, cap2 14, cap3 14, pause 1, tpause 1 over 7 legs x early / mid (gF and gH: no static twin).  THE UNIT OF EVIDENCE IS THE LEG-ERA CELL (14 cells, 7 price paths)." % (
             sum(1 for v in data["su"].values() if v is not None), len(data["rows"]), data["missing"]["static"], data["missing"]["adaptive"]),
         "WORD = tie_verdict of the yearly ratio (income per year per unit of floor) of the arm against the control of its OWN route, tie band 0.02 of the larger ratio, at least 0.005.  Money as DIFFERENCES: closed profit, drain pieces (gH), end mark apart.", ""]
    L += prediction_lines()
    L += amendment_lines()
    L.append("")
    L.append("PREDICTIONS (117)-(131), (140) and the amendment items (141), (143), scored by their text (the items the amendment made NOT SCORABLE are marked):")
    for it in items:
        L.append("  (%d) %s p=%.2f: %s -- %s" % (it["id"], word_of_hit(it), it["p"], it["text"], it["value"]))
        for a in it["alts"]:
            L.append("       " + a)
    L.append("")
    L += a_route_lines(data)
    L.append("")
    L += a_leg_lines(recs)
    L.append("")
    L += a_table_lines(recs)
    L += a_segment_lines(recs)
    L.append("")
    L += refused_lines(data)
    L.append("")
    L += caveats_arms()
    L.append("")
    L.append("PLAIN LANGUAGE (for the operator; every guess is marked ДОГАДКА):")
    L += plain_arms(recs, items)
    return "\n".join(L) + "\n"


def score_arms(env: Env, log=say) -> str:
    rows = S1.load_plan(PLAN_PATH["arms"])
    refused = load_json(REFUSED_PATH) if os.path.exists(REFUSED_PATH) else []
    with S1.cached_cards():
        data = load_arms_data(env, rows, log, refused)
    recs = a_records(data)
    items = mark_incomplete(a_items(data, recs), data["missing"]["static"])
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "plan_sha": S1.file_sha(PLAN_PATH["arms"])[:12]}
    return render_arms(data, recs, items, info)


# ============================================================================== plan mid: the records, the items and the report

def b_second_path(env: Env, r: dict):
    """The second reference of a B row: the s19 / s1n farm document or the local static document of a static parent, the local adaptive pool document of an adaptive one; None when the row names none."""
    d0, d1 = T14.era_window(r["era"])
    par = r.get("parent") or r["arm"]
    if r.get("route") == "adaptive":
        return S1.local_ref_path(r["sym"], r["era"], par, "pool")
    ref2 = r.get("ref2") or {}
    if ref2.get("local"):
        import t485_reserve as R
        return R.hist_path(r["sym"], d0, d1, arm=par, sub="static")
    if ref2.get("sub"):
        return T14.farm_doc_path(ref2["sub"], r["sym"], par, d0, d1)
    return None


def depth_sides(cmp_: dict) -> list:
    """[(side, levels)] of the cycles that differ (the ones present in one document only), as a sorted list of text for a counterexample line."""
    c = collections.Counter(("buy" if x.get("direction") == 1 else "sell", int(x.get("levels") or 0)) for x in (cmp_["only_old"] + cmp_["only_new"]))
    return ["%s %d levels x%d" % (s, lv, n) for (s, lv), n in sorted(c.items())]


def b_records(env: Env, rows: list, log=say) -> dict:
    """{'arms': [record per arm row], 'checks': [record per parent row against its second reference]}.  A record of an arm: the cycles against the parent of THIS launch (the parent row's farm document; for a static row
    whose own parent run is not there the s19 / s1n document is the parent and the record says 'earlier launch'), against the second reference, the earlier exposure (baskets deeper than the old stop in the parent's
    document), the exposure on the FIRST CHANGED KNEE and the informative flag, and whether income and floor follow the cycles."""
    by = dict(((r["sym"], r["sub"], r["arm"]), r) for r in rows)
    out = {"arms": [], "checks": []}
    draws = {}
    for r in rows:
        if r["arm_kind"] != "mdp":
            continue
        sym, par = r["sym"], r["parent"]
        if sym not in draws:
            draws[sym] = env.fresh_of(sym)["patch"]
        base = env.base(sym)
        cfg = dict(base)
        cfg.update(draws[sym][par])
        prow = by.get((sym, r["sub"], par))
        apath, ppath = farm_doc(r), farm_doc(prow) if prow else None
        launch = "same launch"
        if (ppath is None or not env.exists(ppath)) and r.get("ref2") and r["ref2"].get("sub") in ("s19", "s1n"):
            d0, d1 = T14.era_window(r["era"])
            ppath, launch = T14.farm_doc_path(r["ref2"]["sub"], sym, par, d0, d1), "earlier launch (%s)" % r["ref2"]["sub"]
        rec = {"sym": sym, "parent": par, "arm": r["arm"], "route": r["route"], "part": r["part"], "have": False, "launch": launch, "knees": r.get("knees"), "scaled": r.get("scaled")}
        if env.exists(apath) and ppath and env.exists(ppath):
            adoc, pdoc = env.read_doc(apath), env.read_doc(ppath)
            c = compare_cycles(cycles_of(pdoc), cycles_of(adoc))
            rec.update(have=True, cmp=c, identical=c["identical"], n_moved=c["n_moved"], where=depth_sides(c) if not c["identical"] else [],
                       exposure_stop=deep_count(pdoc, cfg, r.get("scaled") or {}), exposure_k1=knee_exposure(pdoc, r.get("knees") or {}))
            rec["informative"] = any(v is not None for v in (r.get("knees") or {}).values()) and rec["exposure_k1"] > 0
            ua, up = env.unit_of(apath, sym, r["era"], base), env.unit_of(ppath, sym, r["era"], base)
            rec["money_equal"] = None if (ua is None or up is None) else (abs(ua["income"] - up["income"]) <= 1e-6 * max(1.0, abs(up["income"])) and abs(ua["floor"] - up["floor"]) <= 1e-6 * max(1.0, abs(up["floor"])))
            sp = b_second_path(env, r)
            if sp and env.exists(sp):
                c2 = compare_cycles(cycles_of(env.read_doc(sp)), cycles_of(pdoc))
                rec["second"] = {"identical": c2["identical"], "n_moved": c2["n_moved"], "path": rel(sp)}
            del adoc, pdoc
        out["arms"].append(rec)
    for r in rows:
        if r["arm_kind"] != "par" or not r["part"].startswith("mid_s_ctl"):
            continue
        sp = b_second_path(env, r)
        pp = farm_doc(r)
        rec = {"sym": r["sym"], "parent": r["arm"], "part": r["part"], "have": False}
        if sp and env.exists(sp) and env.exists(pp):
            c = compare_cycles(cycles_of(env.read_doc(sp)), cycles_of(env.read_doc(pp)))
            rec.update(have=True, identical=c["identical"], n_moved=c["n_moved"], path=rel(sp))
        out["checks"].append(rec)
    return out


def b_items(recs: dict) -> list:
    arms = [x for x in recs["arms"] if x["have"]]
    ad, st = [x for x in arms if x["route"] == "adaptive"], [x for x in arms if x["route"] == "static"]
    ident = lambda xs: sum(1 for x in xs if x["identical"])                                  # noqa: E731
    items = [item(132, (ident(ad) >= P132_ALL) if len(ad) == P132_ALL else None, "%d of %d adaptive arms identical to the parent of the same launch" % (ident(ad), len(ad)), ["differing: " + "; ".join("%s %s (%s)" % (x["sym"], x["arm"], ", ".join(x["where"][:3])) for x in ad if not x["identical"])] if ident(ad) < len(ad) else []),
             item(133, (ident(st) >= P133_MIN) if len(st) == 36 else None, "%d of %d static arms identical to the static parent" % (ident(st), len(st)), ["differing: " + "; ".join("%s %s (%s)" % (x["sym"], x["arm"], ", ".join(x["where"][:3])) for x in st if not x["identical"])] if ident(st) < len(st) else []),
             item(134, (ident(st) == P134_ALL) if len(st) == 36 else None, "%d of %d static arms identical" % (ident(st), len(st)))]
    chk = [x for x in recs["checks"] if x["part"] == "mid_s_ctl_chk" and x["have"]]
    own = [x for x in recs["checks"] if x["part"] == "mid_s_ctl_own" and x["have"]]
    items.append(item(135, (sum(1 for x in chk if x["identical"]) >= P135_MIN) if chk else None, "%d of %d s19-served static parents reproduced in this launch" % (sum(1 for x in chk if x["identical"]), len(chk)),
                      ["the optional stage 3 was not run: no check parent exists"] if not chk else []))
    items.append(item(136, (sum(1 for x in own if x["identical"]) >= P136_MIN) if len(own) == 10 else None, "%d of %d local-only static parents equal their local static document" % (sum(1 for x in own if x["identical"]), len(own)),
                      ["differing: " + "; ".join("%s %s (%d cycles)" % (x["sym"], x["parent"], x["n_moved"]) for x in own if not x["identical"])] if own and not all(x["identical"] for x in own) else []))
    items.append(item(137, (sum(1 for x in arms if x["exposure_stop"] >= 1) >= P137_MIN) if len(arms) == 45 else None, "%d of %d arm rows have a basket deeper than the old stop in the parent's mid document (largest %s)" % (
        sum(1 for x in arms if x["exposure_stop"] >= 1), len(arms), max([x["exposure_stop"] for x in arms] or [0]))))
    n_inf = sum(1 for x in arms if x["informative"])
    items.append(item(138, (n_inf == P138_ROWS) if len(arms) == 45 else None, "%d of %d rows informative on the first changed knee; rows with a first changed knee: %d" % (n_inf, len(arms), sum(1 for x in arms if any(v is not None for v in (x.get("knees") or {}).values())))))
    me = [x for x in arms if x["identical"] and x.get("money_equal") is not None]
    items.append(item(139, all(x["money_equal"] for x in me) if me else None, "%d of %d identical rows have equal income and floor" % (sum(1 for x in me if x["money_equal"]), len(me))))
    return items


def b_tables(recs: dict) -> list:
    L = ["PER LEG (arm rows against the parent of the same launch; second = the second reference; the earlier exposure = baskets deeper than the old stop in the parent's mid document; informative = on the FIRST CHANGED KNEE)",
         "  %-7s %-8s %5s %10s %10s %12s %10s %12s" % ("leg", "route", "arms", "identical", "id second", "exposure sum", "exp max", "informative")]
    for sym in B_LEGS:
        for route in ("adaptive", "static"):
            xs = [x for x in recs["arms"] if x["sym"] == sym and x["route"] == route and x["have"]]
            if not xs:
                continue
            sec = [x for x in xs if x.get("second")]
            L.append("  %-7s %-8s %5d %10d %5d of %-2d %12d %10d %12d" % (sym, route, len(xs), sum(1 for x in xs if x["identical"]), sum(1 for x in sec if x["second"]["identical"]), len(sec),
                                                                           sum(x["exposure_stop"] for x in xs), max(x["exposure_stop"] for x in xs), sum(1 for x in xs if x["informative"])))
    cx = [x for x in recs["arms"] if x["have"] and not x["identical"]]
    L.append("COUNTEREXAMPLES (arm differs from the parent of its launch): %s" % ("none" if not cx else ""))
    for x in cx:
        L.append("  %s %s %s: %d cycles moved (%s); exposure on the old stop %d" % (x["route"], x["sym"], x["arm"], x["n_moved"], ", ".join(x["where"][:4]), x["exposure_stop"]))
    drift = [x for x in recs["arms"] if x["have"] and x["identical"] and x.get("second") and not x["second"]["identical"]]
    L.append("CORE DRIFT OF THE SECOND REFERENCE (arm identical to its parent of this launch, the second reference differs): %s" % ("none" if not drift else ", ".join("%s %s (%d cycles)" % (x["sym"], x["arm"], x["second"]["n_moved"]) for x in drift)))
    return L


def caveats_mid() -> list:
    return ["TYPED CAVEATS:",
            "  - %s: the rows are a SELECTED population - the parents whose raised stop leaves the lot ladder unchanged at every tested factor (the corrected rule) or at the static factor (the old rule); no basket can differ unless the engine reacts to the stop field "
            "by something besides the lot ladder, so the identity confirms the lot ARITHMETIC and the engine's determinism on the long history; it is not a test of the ladder (the positive control is D1c of T-619.9)." % BORDER,
            "  - DEBT (owner T-619): the scorer of plan mid was exercised on fakes before the first real score; an independent reader must read the first real score before any summary.",
            "  - DEBT (owner T-243): no MT5 oracle for any number here (the tester was removed; the clone reproduces its own documents).",
            "  - %s: the parents of one leg and era share ONE tape (the mid rows are 7 price paths); a count over parents is anti-conservative." % BORDER]


def plain_mid(recs: dict, items: list) -> list:
    arms = [x for x in recs["arms"] if x["have"]]
    n_id = sum(1 for x in arms if x["identical"])
    return ["  На средней эпохе (2015-2022) проверено %d рук 'поднятого стопа' у родителей, для которых лестница лотов не меняется: %d совпали с родителем цикл в цикл." % (len(arms), n_id),
            "  Это не проверка лестницы: ни у одной из 45 рук нет колена, где лестница меняется (информативных 0 из 45 по определению набора). Это проверка арифметики и того, что движок на длинной истории не реагирует на поле стопа ничем, кроме лестницы лотов.",
            "  ДОГАДКА: все 45 совпадут, как совпали 41 из 41 на ранней эпохе. Это ставка, а не вычисление."]


def render_mid(recs: dict, items: list, info: dict) -> str:
    L = ["T-619 P8a MID: THE MID ERA (2015-01-20..2022-05-01) OF THE S1n COMPLEMENT - 9 dropped parents (adaptive route) and 36 static-flat parents (static route), arm against the parent of the SAME launch (owner T-616)",
         "%s: written %s (by date) by `python -X utf8 scripts/t619_static_twins.py --score mid` from the farm documents logs/t614_farm_pool/{%s,%s}, the s19 and s1n farm documents and the local documents of logs/t485_hist/{pool,static}, plan file "
         "logs/t619/twins/plan_mid.json (sha256 %s); script md5 %s; no engine run by the scorer." % (PROV, info["when"], SUB_B1, SUB_B2, info["plan_sha"], info["md5"]),
         "",
         "POPULATION. %d arm rows present of 45; %d parent checks present. A SELECTED population (said in the first line of the result): the parents the rules call flat; the complement is the set of parents whose arm CAN differ (the S1f population), which has documents." % (
             len([x for x in recs["arms"] if x["have"]]), len([x for x in recs["checks"] if x["have"]])), ""]
    L += prediction_lines()
    L.append("")
    L.append("PREDICTIONS (132)-(139), scored by their text:")
    for it in items:
        L.append("  (%d) %s p=%.2f: %s -- %s" % (it["id"], word_of_hit(it), it["p"], it["text"], it["value"]))
        for a in it["alts"]:
            L.append("       " + a)
    L.append("")
    L += b_tables(recs)
    L.append("")
    L += caveats_mid()
    L.append("")
    L.append("PLAIN LANGUAGE (for the operator; every guess is marked ДОГАДКА):")
    L += plain_mid(recs, items)
    return "\n".join(L) + "\n"


def score_mid(env: Env, log=say) -> str:
    rows = S1.load_plan(PLAN_PATH["mid"])
    with S1.cached_cards():
        recs = b_records(env, rows, log)
    n_miss = sum(1 for x in recs["arms"] if not x["have"])
    items = b_items(recs)
    for it in items:
        if it["id"] in (132, 133, 134, 137, 138, 139) and n_miss:
            it["alts"].insert(0, "INCOMPLETE: %d arm rows without both documents; the reading so far would be %s" % (n_miss, word_of_hit(it)))
            it["incomplete"] = True
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "plan_sha": S1.file_sha(PLAN_PATH["mid"])[:12]}
    return render_mid(recs, items, info)


# ============================================================================== the judged mini-run: pickers, judge, flow

MINI_PRED = ("PREDICTION OF THE MINI-RUN (AMENDED after run 1 of 28.10, prediction (142); run 1 had M2 = the static gH arm, which the engine refuses): all 7 jobs finish; every config_patch is the asked one with use_adx_gate False added; the static / driver / swap switches "
             "are the asked ones (static True, per_side, swap on); every document stands on its own champion card and tape (tick count equal to the saved document's); the farm core_sha256[:8] equals the local one and both are 41c36b9f; "
             "M1 (the static noop of EURCAD early) and M4 (the static noop of NZDUSD early) differ from the ADAPTIVE noop of the same cell in at least 1 percent of the cycle positions (the static route fired); M2 is a static cap2 arm "
             "(no riskoff window, no fire is demanded); every job starts with MemAvailable of at least 70 GB.  M1 against the S1e static noop, the arms against their controls and M6 against M7 are RESULTS, printed, not part of the pipeline "
             "verdict.  The numbered predictions (117)-(140) are the results of the full plans, judged by their text.")
MINI_WHAT = {"M1": "A: the static noop control of the early cell with the most saved cycles among the S1e-served cells; against the ADAPTIVE noop (must differ) and the S1e static noop (result)",
             "M2": "A: the static cap2 arm of the early cell with the largest relative change of saved cycles outside the pair of M3 (a ladder-cap arm of another pair; the gate arms have no static twin), against its adaptive twin",
             "M3": "A: the ladder-cap arm (cap, cap2, cap3) of an early cell with the largest relative change of saved cycles against its control, against its adaptive twin",
             "M4": "A: the static noop of NZDUSD early - the first static history run of that champion, no S1e document - against the ADAPTIVE noop (must differ)",
             "M5": "A: the static pause arm of NZDUSD early (the only cell of pause / tpause), against M4",
             "M6": "B: the static mdp arm of the pair whose static parent has the smallest measured peak memory (mid era, ~17 GB), against M7",
             "M7": "B: the static parent of M6 in this launch (stage 3 of plan mid), against its s19 farm document or local static document"}


def ctl_row(rows: list, r: dict):
    return next((x for x in rows if x["sym"] == r["sym"] and x["era"] == r["era"] and x["arm"] == A_CONTROL), None)


def pick_mini(arms_rows: list, mid_rows: list, peak_of) -> list:
    """[(tag, row, why)] of the mini-run: seven rows chosen by MECHANICAL rules on counts (most saved cycles, largest relative change of saved cycles, smallest measured peak), never by a performance number.
    peak_of(row) -> the measured peak memory of the farm document that serves the row's parent (None when unknown)."""
    ctl = [r for r in arms_rows if r["part"] == "tw_ctl" and r["era"] == "early" and r.get("s1e")]
    if not ctl:
        raise SystemExit("[T-619st] the plan holds no early control with an S1e static noop")
    m1 = max(ctl, key=lambda r: (r["old_cycles"], -arms_rows.index(r)))                      # rank:ok - the cell with the most cycles: a mechanics check
    cand = []
    for r in arms_rows:
        if r["part"] == "tw_arm" and r["era"] == "early" and r["arm"] in K.DEPTH:
            c = ctl_row(arms_rows, r)
            if c and c["old_cycles"]:
                cand.append((abs(r["old_cycles"] - c["old_cycles"]) / float(c["old_cycles"]), -arms_rows.index(r), r))
    if not cand:
        raise SystemExit("[T-619st] the plan holds no early ladder-cap arm")
    m3 = max(cand, key=lambda t: (t[0], t[1]))[2]                                           # rank:ok - the largest relative change of saved cycles: the arm that surely acts
    cand2 = [t_ for t_ in cand if t_[2]["arm"] == "cap2" and t_[2]["sym"] != m3["sym"]]
    if not cand2:
        raise SystemExit("[T-619st] the plan holds no early cap2 arm outside the pair of %s" % m3["sym"])
    m2 = max(cand2, key=lambda t: (t[0], t[1]))[2]                                          # rank:ok - the largest relative change of saved cycles among the cap2 arms of the other pairs
    m4 = next((r for r in arms_rows if (r["sym"], r["era"], r["arm"]) == ("NZDUSD", "early", A_CONTROL)), None)
    m5 = next((r for r in arms_rows if (r["sym"], r["era"], r["arm"]) == ("NZDUSD", "early", "pause")), None)
    if m4 is None or m5 is None:
        raise SystemExit("[T-619st] the plan holds no NZDUSD early control or pause arm")
    st = [r for r in mid_rows if r["part"] == "mid_s_arm"]
    if not st:
        raise SystemExit("[T-619st] plan mid holds no static arm")
    m6 = min(st, key=lambda r: ((peak_of(r) if peak_of(r) is not None else 1e9), mid_rows.index(r)))      # rank:ok - the smallest measured memory peak: the cheapest mid job proves the path first
    m7 = next((r for r in mid_rows if r["part"].startswith("mid_s_ctl") and r["sym"] == m6["sym"] and r["arm"] == m6["parent"]), None)
    if m7 is None:
        raise SystemExit("[T-619st] the static parent row of %s %s is not in plan mid" % (m6["sym"], m6["arm"]))
    return [("M1", m1, MINI_WHAT["M1"] + " (%s %s, %s saved cycles)" % (m1["sym"], m1["era"], m1["old_cycles"])), ("M2", m2, MINI_WHAT["M2"]),
            ("M3", m3, MINI_WHAT["M3"] + " (%s %s %s)" % (m3["sym"], m3["era"], m3["arm"])), ("M4", m4, MINI_WHAT["M4"]), ("M5", m5, MINI_WHAT["M5"]),
            ("M6", m6, MINI_WHAT["M6"] + " (%s %s)" % (m6["sym"], m6["arm"])), ("M7", m7, MINI_WHAT["M7"])]


def judge_mini(tag: str, row: dict, doc, meta, ref_doc, ref_label: str, must_differ: bool = False, extra_ref=None, extra_label: str = "") -> dict:
    """The verdict of ONE farm document BY NUMBER.  PIPELINE (ok / fail): the document exists, its config_patch is the asked one (use_adx_gate False added), static / driver / swap are the asked ones, the champion card and the
    tape (tick count) are the row's, and, where the route must show, the cycles differ from the reference in at least MINI_MIN_DIFF of the positions.  RESULT (printed, not a failure): the
    cycle lists against the reference and against the second reference."""
    j = {"tag": tag, "kind": row.get("kind"), "part": row.get("part"), "sym": row["sym"], "era": row["era"], "arm": row["arm"], "ok": False, "fail": [], "lines": [], "cmp": None, "identical": None, "ref": ref_label,
         "wall_s": None, "maxrss_mb": None, "n_cycles": None}
    if doc is None:
        j["fail"].append("no farm document")
        return j
    patch, _arm = W.effective_patch(row["config_patch"], row["arm"], row.get("static"))
    if canon(doc.get("config_patch") or {}) != canon(patch):
        j["fail"].append("the document's config_patch differs from the asked one")
    if row.get("static") and (doc.get("config_patch") or {}).get("use_adx_gate") is not False:
        j["fail"].append("use_adx_gate is not False in the static document")
    want_drv = "interleaved" if row.get("interleaved") else "per_side"
    if bool(doc.get("static")) != bool(row.get("static")) or (doc.get("driver") or "per_side") != want_drv or (doc.get("swap") or "on") != row.get("swap", "on"):
        j["fail"].append("static / driver / swap of the document (%s / %s / %s) are not the asked (%s / %s / %s)" % (doc.get("static"), doc.get("driver"), doc.get("swap"), bool(row.get("static")), want_drv, row.get("swap", "on")))
    if row.get("catalog") and (doc.get("catalog") != row["catalog"] or str(doc.get("run_id"))[:8] != str(row.get("run_id"))[:8]):
        j["fail"].append("the document ran on %s/%s, the row names %s/%s" % (doc.get("catalog"), str(doc.get("run_id"))[:8], row["catalog"], str(row["run_id"])[:8]))
    if row.get("old_ticks") is not None and doc.get("ticks") != row["old_ticks"]:
        j["fail"].append("the tape differs: %s ticks against %s in the saved document" % (doc.get("ticks"), row["old_ticks"]))
    cy = cycles_of(doc)
    j["n_cycles"] = len(cy)
    m = meta or {}
    j["wall_s"], j["maxrss_mb"] = m.get("wall_s"), m.get("maxrss_mb")
    if ref_doc is None:
        j["fail"].append("the reference document is not available (%s)" % ref_label)
    else:
        c = compare_cycles(cycles_of(ref_doc), cy)
        j["cmp"], j["identical"] = c, c["identical"]
        j["lines"].append("    against %s: %d cycles there, %d here, %d positions differ, %d moved, first at %s" % (ref_label, c["n_old"], c["n_new"], c["n_differ"], c["n_moved"], c["first"]))
        if must_differ and (share_differ(c) or 0.0) < MINI_MIN_DIFF:
            j["fail"].append("the cycles differ from the reference in %s of the positions (bar %.2f): the changed path did not fire" % (_f(share_differ(c), "%.4f"), MINI_MIN_DIFF))
    if extra_ref is not None:
        c2 = compare_cycles(cycles_of(extra_ref), cy)
        j["cmp2"] = c2
        j["lines"].append("    against %s: %s (%d positions differ, %d moved)" % (extra_label, "IDENTICAL" if c2["identical"] else "DIFFERENT", c2["n_differ"], c2["n_moved"]))
    j["ok"] = not j["fail"]
    return j


def mini_need() -> str:
    """The 'needs' condition of every step after the mini-run: after_job.py does NOT stop on a failed step, so each farm step is skipped, loudly, unless the mini-report holds the summary line of a clean run."""
    return "docs/reports/T619_static_twins_mini.txt:SUMMARY: %d of %d jobs PASS" % (MINI_N, MINI_N)


def mini_job_done(env: Env, r: dict) -> bool:
    return bool(env.written(jobs_of([r])[0]))


def mini_ref(env: Env, tag: str, r: dict, docs: dict) -> tuple:
    """(reference document, label, extra document, extra label, must_differ) of a mini job."""
    if tag in ("M1", "M4"):
        d0, d1 = T14.era_window(r["era"])
        ref = env.read_doc(T14.farm_doc_path(SUB_ADAPTIVE_TWIN, r["sym"], r["arm"], d0, d1))
        extra = env.read_doc(T14.farm_doc_path(SUB_S1E, r["sym"], "noop", d0, d1)) if (tag == "M1" and r.get("s1e")) else None
        return ref, "the ADAPTIVE noop of the cell (farm re-run, sub %s)" % SUB_ADAPTIVE_TWIN, extra, "the S1e static noop", True
    if tag == "M5":
        return docs.get("M4"), "the static control (M4)", None, "", False
    if tag in ("M2", "M3"):
        d0, d1 = T14.era_window(r["era"])
        return env.read_doc(T14.farm_doc_path(SUB_ADAPTIVE_TWIN, r["sym"], r["arm"], d0, d1)), "its adaptive twin (farm re-run)", None, "", False
    if tag == "M6":
        return docs.get("M7"), "the static parent of this launch (M7)", None, "", False
    sp = b_second_path(env, r)
    return (env.read_doc(sp) if sp and env.exists(sp) else None), "the second reference (%s)" % (rel(sp) if sp else "none"), None, "", False


def render_mini(results: list, info: dict) -> str:
    L = ["T-619 P8a STATIC TWINS: THE JUDGED MINI-RUN ON THE FARM (seven jobs, one at a time, each started with MemAvailable of at least %.0f GB)" % MIN_AVAIL_GB,
         "%s: written %s (by date) by `python -X utf8 scripts/t619_static_twins.py --mini` from the farm documents logs/t614_farm_pool/{%s,%s,%s}, the adaptive twins in %s and the S1e static noop documents, the plan files "
         "logs/t619/twins/plan_{arms,mid}.json (sha256 %s); script md5 %s; farm code tree digest %s (check-code exit %s); prediction: MINI_PRED of the script, written before the first job." % (
             PROV, info["when"], SUB_A, SUB_B1, SUB_B2, SUB_ADAPTIVE_TWIN, info["plan_sha"], info["md5"], info["tree"], info["check_rc"]),
         "", MINI_PRED, ""]
    for r in results:
        L.append("%s %s  %s %s  arm %s  -- %s: %s" % (r["tag"], r["part"], r["sym"], r["era"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        for f in r["fail"]:
            L.append("    FAIL: " + f)
        L.append("    MemAvailable at the start: %s" % _f(info["mem"].get(r["tag"]), "%.1f GB", "not read in this invocation (the job was finished by an earlier one)"))
        L.append("    farm wall %s s, peak memory (ru_maxrss) %s MB, %s cycles" % (r.get("wall_s"), r.get("maxrss_mb"), r.get("n_cycles")))
        L += r["lines"]
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    failed = ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"
    if info.get("needle_ok", True):
        L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), failed))
    else:
        L.append("SUMMARY: not a clean mini-run (%s); %d of %d jobs judged ok; failed: %s" % (info.get("not_clean", "see the core line"), n_ok, len(results), failed))
    L.append("  " + info["core"])
    L.append("  farm wall time per job (s): " + ", ".join("%s %.0f" % (r["tag"], float(r["wall_s"])) for r in results if r.get("wall_s") is not None))
    L.append("  peak memory per job (MB): " + ", ".join("%s %.0f" % (r["tag"], float(r["maxrss_mb"])) for r in results if r.get("maxrss_mb") is not None))
    L.append("")
    L.append("PLAIN LANGUAGE (for the operator; every guess is marked ДОГАДКА):")
    L.append("  Прогнано %d проб на ферме по одной; проверку трубы прошли %d из %d. Это проверка, что задания считают то, что заказано (статический режим, нужная правка, ядро 41c36b9f, лимит памяти), а не ответ на вопросы пакета." % (len(results), n_ok, len(results)))
    L.append("  ДОГАДКА: если все семь проб прошли, полные планы можно пускать цепочкой; если нет, цепочка сама остановится (проверка 'needs'), и это надо разбирать до запуска.")
    return "\n".join(L) + "\n"


def mini_exit(rc_by_tag: list, results: list, core_ok: bool) -> int:
    """0 only when every job ran (rc 0), every judged job passed and the farm core is the local one."""
    return 0 if (rc_by_tag and all(rc == 0 for _t, rc, _g in rc_by_tag) and len(rc_by_tag) == len(results) and all(r["ok"] for r in results) and core_ok) else 1


def peak_of_factory(env: Env):
    """peak_of(row): the measured peak memory (MB) of the s19 / s1n farm document of the row's parent."""
    def peak_of(r):
        d0, d1 = T14.era_window(r["era"])
        for sub in ("s19", "s1n"):
            m = env.read_meta(T14.farm_doc_path(sub, r["sym"], r.get("parent") or r["arm"], d0, d1))
            if m and m.get("maxrss_mb") is not None:
                return float(m["maxrss_mb"])
        return None
    return peak_of


def cmd_mini(env: Env, dry: bool = False, wait_hours: float = MINI_WAIT_H, report_only: bool = False) -> int:
    with S1.cached_cards():
        return _cmd_mini_impl(env, dry, wait_hours, report_only)


def _cmd_mini_impl(env: Env, dry: bool, wait_hours: float, report_only: bool) -> int:
    for n in PLAN_NAMES:
        if not os.path.exists(PLAN_PATH[n]):
            env.out("[T-619st] the plan file %s is missing: run --plan %s --write first" % (rel(PLAN_PATH[n]), n))
            return 2
    arms_rows, mid_rows = S1.load_plan(PLAN_PATH["arms"]), S1.load_plan(PLAN_PATH["mid"])
    picked = pick_mini(arms_rows, mid_rows, peak_of_factory(env))
    rep, rep_b = lint_arms(arms_rows, env), lint_mid(mid_rows, env)
    sha = "%s/%s" % (S1.file_sha(PLAN_PATH["arms"])[:8], S1.file_sha(PLAN_PATH["mid"])[:8])
    env.out("[T-619st] mini-run: %d jobs (%s); lint arms: %d problems, mid: %d problems; plan sha256 %s" % (len(picked), ", ".join(t for t, _r, _w in picked), len(rep["problems"]), len(rep_b["problems"]), sha))
    for p in rep["problems"][:20] + rep_b["problems"][:20]:
        env.out("  PROBLEM " + p)
    if rep["problems"] or rep_b["problems"]:
        return 2
    if dry:
        for tag, r, why in picked:
            env.out("  %s %s %s %s %s patch %s" % (tag, r["part"], r["sym"], r["era"], r["arm"], json.dumps(r["config_patch"], sort_keys=True)[:160]))
            env.out("      proves: " + why)
            env.out("      state: %s" % ("DONE (document on disk)" if mini_job_done(env, r) else "to run"))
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
        by_id = dict((id(r), t) for t, r, _w in picked)

        def run_job(r):
            return V.with_retry(lambda: env.run_jobs(jobs_of([r]), env.out), sleep=env.sleep, out=env.out)
        rc_by_tag = V.mini_flow([(t, r, w) for t, r, w in picked], farm, run_job, lambda f: env.wait_for_memory(f, MIN_AVAIL_GB, wait_hours * 3600.0, sleep=env.sleep, clock=env.clock, out=env.out), out=env.out,
                                done_fn=lambda r: mini_job_done(env, r), on_start=lambda t, g: V.merge_mem_state(STATE_PATH, key, {t: g}))
        mem = V.merge_mem_state(STATE_PATH, key, dict((t, g) for t, _rc, g in rc_by_tag))
    else:
        try:
            mem = V.merge_mem_state(STATE_PATH, key, {})
        except OSError:
            mem = {}
        rc_by_tag = [(t, 0, None) for t, _r, _w in picked]
    docs = dict((t, env.read_doc(farm_doc(r))) for t, r, _w in picked)
    results = []
    for tag, r, why in picked:
        ref, label, extra, elabel, must = mini_ref(env, tag, r, docs)
        j = judge_mini(tag, r, docs[tag], env.read_meta(farm_doc(r)), ref, label, must_differ=must, extra_ref=extra, extra_label=elabel)
        results.append(j)
    farm_core = env.farm_core(env.get_farm()) if not report_only else None
    core_ok, core_text = V.core_line(core_local, farm_core) if not report_only else (True, "core_sha256[:8] local %s (report-only: the farm was not asked)" % core_local)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": env.tree_fn(), "check_rc": check_rc, "plan_sha": sha, "why": dict((t, w) for t, _r, w in picked), "mem": mem, "core": core_text,
            "needle_ok": bool(core_ok) and not report_only, "not_clean": "report-only reading, the farm was not asked" if report_only else "farm core differs from the local core"}
    text = render_mini(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    return mini_exit(rc_by_tag, results, core_ok)


# ============================================================================== the chain files (the duty session's queue)

def chain_plans() -> dict:
    py = ["python", "-u", "-X", "utf8", "scripts/t619_static_twins.py"]
    need = [mini_need()]

    def step(name, args, heavy=False, guarded=True):
        d = {"name": name, "cmd": py + args, "heavy": heavy}
        if guarded:
            d["needs"] = list(need)
        return d
    main = {"job": "T619_static_twins_prev", "max_wait_h": 1, "then": [
        step("T619 static twins judged mini-run (7 jobs, one at a time)", ["--mini", "--wait-hours", "6"], guarded=False),
        step("T619 static twins A the 14 static noop controls (7 early, 7 mid)", ["--launch", "arms", "--stage", "1", "--wait-hours", "4"]),
        step("T619 static twins A the 43 static arm documents (cap, cap2, cap3, pause, tpause; the 28 gF/gH are refused by the engine)", ["--launch", "arms", "--stage", "2", "--wait-hours", "4"]),
        step("T619 static twins B mid era, 9 adaptive mdp arms + 9 adaptive farm parents", ["--launch", "mid", "--stage", "1", "--wait-hours", "4"]),
        step("T619 static twins B mid era, 36 static mdp arms + 10 static parents no farm document serves", ["--launch", "mid", "--stage", "2", "--wait-hours", "4"])]}
    optional = {"job": "T619_static_twins_chain", "max_wait_h": 20, "then": [
        step("T619 static twins B mid era, the 26 s19-served static parents re-run in this launch (same-launch check)", ["--launch", "mid", "--stage", "3", "--wait-hours", "4"])]}
    return {"main": main, "optional": optional}


def cmd_chain(env: Env, write: bool = False) -> int:
    for k, plan in sorted(chain_plans().items()):
        env.out("[T-619st] chain %s (%s):" % (k, rel(CHAIN_FILES[k])))
        env.out(json.dumps(plan, indent=1, sort_keys=False))
        if write:
            write_json(plan, CHAIN_FILES[k])
            env.out("[T-619st] written %s" % rel(CHAIN_FILES[k]))
    return 0


def command_lines() -> list:
    return ["python -X utf8 scripts/t619_static_twins.py --self-test",
            "python -X utf8 scripts/t619_static_twins.py --plan arms --write      # and mid (zero engine; the lint of the plan follows, the file is written only if it is clean)",
            "python -X utf8 scripts/t619_static_twins.py --check-plan arms         # the full lint and the equality with the plan the saved documents give now (no ssh)",
            "python -X utf8 scripts/t619_static_twins.py --cost",
            "python -X utf8 scripts/t619_static_twins.py --mini --dry             # the picks and what each proves, no ssh",
            "python -X utf8 scripts/t619_static_twins.py --mini --wait-hours 6    # the judged mini-run, 7 jobs one at a time -> docs/reports/T619_static_twins_mini.txt (SUMMARY: 7 of 7 jobs PASS)",
            "python -X utf8 scripts/farm_check.py --sync                          # before any launch (the duty session's standing check)",
            "python -X utf8 scripts/t619_static_twins.py --launch arms --stage 1 --wait-hours 4     # the 14 static controls",
            "python -X utf8 scripts/t619_static_twins.py --launch arms --stage 2 --wait-hours 4     # the 71 static arms",
            "python -X utf8 scripts/t619_static_twins.py --launch mid --stage 1 --wait-hours 4      # 9 adaptive arms + 9 adaptive parents, mid era",
            "python -X utf8 scripts/t619_static_twins.py --launch mid --stage 2 --wait-hours 4      # 36 static arms + 10 static parents, mid era",
            "python -X utf8 scripts/t619_static_twins.py --launch mid --stage 3 --wait-hours 4      # optional: the 26 s19-served parents re-run (same-launch check)",
            "python -X utf8 scripts/t619_static_twins.py --score arms              # after the documents are there -> docs/reports/T619_static_twins_score_arms.txt",
            "python -X utf8 scripts/t619_static_twins.py --score mid               # -> docs/reports/T619_static_twins_score_mid.txt",
            "python -X utf8 scripts/detach_run.py --name T619_static_twins_chain -- python -u -X utf8 scripts/after_job.py --plan logs/chains/T619_static_twins_chain_plan.json"]


def registry_blocks(stamp: str) -> dict:
    """The text blocks the duty session appends to docs/tasks.yaml (English; the time by date is theirs)."""
    pred = " ".join("(%d) %.2f: %s" % (i, p, t) for i, p, t in PRED)
    return {
        "predict_1028twins": "%s (time by date), WRITTEN BEFORE THE FULL PLANS RUN (scripts/t619_static_twins.py; the builder froze the block in the script, digest %s, before its first job; probabilities are the builder's GUESSES; the cells read before are named "
                             "in the script and in docs/reports/T619_static_twins_design.txt). Plans: arms (85 farm jobs: 14 static controls + 71 static arm documents of the stage-1 arms of T-594 / T-608, history eras), mid (90 farm jobs: the mid era of the S1n "
                             "complement, 9 adaptive arms + 9 parents, 36 static arms + 36 parents, 26 of the parents optional). %s DECISION RULES: %s DEBTS: owners T-594 (arms), T-616 (mid)." % (stamp, PRED_DIGEST[:8], pred, " ".join(DECISIONS)),
        "amend_1028twins": "%s (time by date), AMENDMENT AFTER THE FIRST MINI-RUN OF THE CHAIN AND BEFORE THE FULL PLANS (scripts/t619_static_twins.py; digest of this amendment %s, the digest %s of the original block predict_1028twins is unchanged). FACTS: %s %s "
                           "NOT SCORABLE as written: %s; (116) as written is a MISS at run 1 (6 of 7 jobs). PLAN NOW: arms = 14 static controls + 43 arms (cap 13, cap2 14, cap3 14, pause 1, tpause 1) = 57 jobs (the 28 gF / gH documents are documented refusals in logs/t619/twins/refused_arms.json, "
                           "NOT launched), mid = 90 jobs unchanged; the mini-run is amended (M2 = a static cap2 arm of another pair than M3) and its report of run 1 is kept as docs/reports/T619_static_twins_mini_run1.txt. NEW PREDICTIONS: %s %s "
                           "DEBTS: owner T-619: the static twin of tpause is UNVERIFIED (not in the mini-run); owner T-594: the old gate windows." % (AMEND_STAMP, AMEND_DIGEST[:8], PRED_DIGEST[:8], AMEND_FACTS, AMEND_LIMIT, ", ".join("(%d)" % i for i in AMEND_NOT_SCORABLE),
                                                                                                  " ".join("(%d) %.2f: %s" % (i, p, t) for i, p, t in AMEND_PRED), " ".join(AMEND_DECISIONS)),
        "plan_1028twins": "28.10 (time by date): P8a plans for the static twins: python -X utf8 scripts/t619_static_twins.py --plan arms|mid --write (files logs/t619/twins/plan_*.json), judged mini-run --mini (7 jobs, docs/reports/T619_static_twins_mini.txt, summary line "
                          "'SUMMARY: 7 of 7 jobs PASS'), chains logs/chains/T619_static_twins_chain_plan.json and ..._optional_chain_plan.json (every farm step guarded by that summary line), scorers --score arms|mid, design docs/reports/T619_static_twins_design.txt.  "
                          "ONE farm stream at a time.  Nothing changes a live bot, a set or a champion."}


# ============================================================================== the design report

def design_data(env: Env) -> dict:
    """Everything the design report prints, read from the plan files and the documents on disk (no engine, no farm)."""
    d = {"arms": S1.load_plan(PLAN_PATH["arms"]), "mid": S1.load_plan(PLAN_PATH["mid"])}
    d["mini"] = pick_mini(d["arms"], d["mid"], peak_of_factory(env))
    d["cost"] = cost_tables(env, {"arms": d["arms"], "mid": d["mid"]})
    d["adaptive"] = {}
    d["refused"] = load_json(REFUSED_PATH) if os.path.exists(REFUSED_PATH) else build_arms(env)[2]["refused"]
    with S1.cached_cards():
        for r in d["arms"]:
            p = adaptive_path(r)
            if env.exists(p):
                d["adaptive"][(r["sym"], r["era"], r["arm"])] = env.unit_of(p, r["sym"], r["era"], env.row_base(r))
        for x in d["refused"]:
            p = adaptive_path(x)
            if env.exists(p):
                d["adaptive"][(x["sym"], x["era"], x["arm"])] = env.unit_of(p, x["sym"], x["era"], env.card_cfg(x["catalog"], x["run_id"]))
    return d


def adaptive_fact_recs(d: dict) -> list:
    recs = []
    for (sym, era, arm), u in sorted(d["adaptive"].items()):
        c = d["adaptive"].get((sym, era, A_CONTROL))
        if arm != A_CONTROL and u is not None and c is not None:
            recs.append({"sym": sym, "era": era, "arm": arm, "static": None, "adaptive": money_diff(u, c)})
    return recs


def defect_lines(d: dict) -> list:
    n_inf = sum(1 for r in d["mid"] if r["arm_kind"] == "mdp" and any(v is not None for v in (r.get("knees") or {}).values()))
    return ["DEFECTS AND DOUBTS (first, as asked):",
            "  1. B CANNOT BE INFORMATIVE ON THE FIRST CHANGED KNEE: %d of the 45 arm rows have a knee at which the arm's lot ladder differs from the parent's (static factor for the 36, any factor of the adaptive envelope for the 9). The candidate set IS the set whose ladder never "
            "changes, so the mid era can only confirm the lot arithmetic and the engine's determinism on the long history.  The scorer prints the count and the earlier exposure (baskets deeper than the old stop) beside it; the positive control of the instrument is D1c of T-619.9." % n_inf,
            "  2. THE BRIEF NAMES EIGHT PAIRS FOR SEVEN: the 71 documents are the seven legs of T-508 (USDJPY USDCAD NZDUSD GBPCHF EURCAD GBPCAD NZDCHF); AUDCAD has no stage-1 arm document. AUDCAD appears only in plan mid (5 static-flat parents).",
            "  3. NZDUSD HAS NO S1e STATIC NOOP: its two static controls are the first static history runs of that champion; the mini-run (M4, M5) proves the route by number before the plan runs; 12 of the 14 controls have an S1e document as a second column.",
            "  4. THE COMPARATOR IS THE SAME-LAUNCH CONTROL, NOT THE S1e DOCUMENT: 14 static controls are run in this launch (a comparator that came from another launch is a reference, not an opponent); the S1e documents are the core-drift check (117).",
            "  5. THE END MARK IS NOT THE EARLIER SCORERS' END MARK: income = closed + drain + end mark, with the end mark the terminal floating of the machine and the drain the realized pieces of a riskoff drain on cycles open at the window end (t619_small_debts B2 held the drain in 'd end mark'); tables of this package cannot be set beside the B2 table column by column.",
            "  6. THE GATE WINDOWS ARE THE OLD WINDOWS: pause / tpause / gF / gH carry the copied intervals of the pre-T-521 rule inside the saved patches; the static twin is a twin of THAT arm (typed DEBT of T-594).",
            "  7. USDCAD EARLY HAS NO ladder-cap arm (the cap does not bind there): cap 13, not 14; pause and tpause exist for NZDUSD early only (one cell each: no leg word).",
            "  8. A 'SAME-LAUNCH' PARENT IN PLAN MID NEEDS THE OPTIONAL STAGE 3: without it 26 of the 36 static arms are compared with an s19 farm document of an earlier launch (core 41c36b9f, farm host the same); the score says which, row by row.",
            "  9. heavy_gate.py counts scripts/t619_static_twins.py with --mini as a heavy driver (pattern tNNN_*.py --mini): the mini-run computes on the farm only, but it waits for / is waited for by a neighbouring heavy driver.",
            "  10. THE SCORERS WERE EXERCISED ON FAKES AND ON ONE REAL READ: the 85 adaptive twin documents were read through the unit loader (the adaptive column of the report); no static document exists yet; the first real score must be read by an independent reader (DEBT T-619).",
            "  11. THE TRADES COLUMN OF gH counts the drain events as cycles of their own (t514.adjusted_leg); the document's cycle rows are the other count; both are in the unit.",
            "  12. THE TWO PAUSE ARMS ARE SLOW: the adaptive twins of NZDUSD early pause and tpause ran 2842 s and 5240 s (an early job is 120 to 190 s); the static pause took 735 s in the mini-run (M5), the static tpause may take much longer. Stage 2 of plan arms is bound by the longest job: the cost table takes it as a floor of the wall time.",
            "  13. THE MINI-RUN FOUND ITS OWN DEFECT BEFORE IT RAN: the self-test showed that the parent rows of plan mid carried no second reference, so M7 would have had none and failed its judge, and the chain guard (7 of 7 PASS) would have kept the whole chain from starting; fixed (b_row passes ref2 to a parent row), plan mid re-written.",
            "  14. THE ENGINE REFUSES THE STATIC gF / gH TWIN (found by mini-run 1, M2, after this report was first written): run_fixed_pass raises ValueError when force_static=True would switch off riskoff windows, so the 28 gate documents have no static twin; plan arms is 14 controls + 43 arms = 57 jobs, the gate verdicts of T-594 are adaptive-only by construction (a typed limit of the corpus), and 8 of the 25 predictions became NOT SCORABLE (see the AMENDMENT). The tpause arm carries trade_pauses, not riskoff windows, but its static twin is UNVERIFIED (DEBT T-619): the mini-run does not run it; if the engine refuses it, one job fails and (143) is a MISS."]


def a_lines_design(d: dict) -> list:
    rows = d["arms"]
    by = collections.Counter((r["sym"], r["era"]) for r in rows if r["role"] == "arm")
    L = ["A (owner T-594): the stage-1 arm documents that have a static twin (43 of 71), on the STATIC route",
         "  rows: %d static noop controls (stage 1) + %d static arm documents (stage 2) = %d jobs; arms %s" % (
             sum(1 for r in rows if r["role"] == "control"), sum(1 for r in rows if r["role"] == "arm"), len(rows), ", ".join("%s %d" % kv for kv in sorted(collections.Counter(r["arm"] for r in rows if r["role"] == "arm").items()))),
         "  documented refusals (NO static twin, NOT launched): %d documents of the gate arms %s - the engine refuses a static twin of an arm that carries riskoff windows (mini-run 1 of 28.10, M2)" % (
             len(d.get("refused") or []), ", ".join("%s %d" % kv for kv in sorted(collections.Counter(x["arm"] for x in (d.get("refused") or [])).items())) or "none"),
         "  PER LEG (arms early | mid): " + "; ".join("%s %d | %d" % (s, by.get((s, "early"), 0), by.get((s, "mid"), 0)) for s in A_LEGS),
         "  champion cards (the documents' own): " + "; ".join("%s %s" % (s, sorted(set(r["champion"] for r in rows if r["sym"] == s))[0]) for s in A_LEGS),
         "  S1e static noop second column: %d of 14 cells (%s)" % (sum(1 for r in rows if r["role"] == "control" and r.get("s1e")), "no S1e document: " + ", ".join("%s %s" % (r["sym"], r["era"]) for r in rows if r["role"] == "control" and not r.get("s1e"))),
         "  FACTS TO COMPARE WITH (the ADAPTIVE column, farm re-runs of the same documents on core 41c36b9f, read before the predictions):"]
    recs = adaptive_fact_recs(d)
    for arm in A_ARMS:
        if any(r["arm"] == arm for r in recs):
            ws = word_counts(recs, "adaptive", arm)
            L.append("    %-7s adaptive %s; floor below the control in %d of %d cells; baskets %d -> %d; stuck days %.0f -> %.0f" % (
                arm, _wc(ws), sum(1 for r in recs if r["arm"] == arm and r["adaptive"]["floor_x"] is not None and r["adaptive"]["floor_x"] < 0.999), ws["n"],
                sum(r["adaptive"]["n365_ctl"] for r in recs if r["arm"] == arm), sum(r["adaptive"]["n365_arm"] for r in recs if r["arm"] == arm),
                sum(r["adaptive"]["stuck_ctl"] for r in recs if r["arm"] == arm), sum(r["adaptive"]["stuck_arm"] for r in recs if r["arm"] == arm)))
    for arm in ("cap2", "cap3", "gF", "gH"):
        L.append("    %s" % leg_word(leg_effects(recs, "adaptive", arm, "ratio"), BAR_RATIO, arm + " adaptive d yearly ratio")["line"])
    return L


def b_lines_design(d: dict) -> list:
    rows = d["mid"]
    c = part_counts(rows)
    by = collections.defaultdict(collections.Counter)
    for r in rows:
        if r["arm_kind"] == "mdp":
            by[r["sym"]][r["route"]] += 1
    L = ["B (owner T-616): the mid era of the S1n complement",
         "  rows: adaptive %d mdp arms + %d farm parents (stage 1); static %d mdp arms + %d own parents (stage 2: parents only a LOCAL static document serves) + %d same-launch check parents (stage 3, optional) = %d jobs" % (
             c.get("mid_a_arm", 0), c.get("mid_a_ctl", 0), c.get("mid_s_arm", 0), c.get("mid_s_ctl_own", 0), c.get("mid_s_ctl_chk", 0), len(rows)),
         "  PER LEG (adaptive arms | static arms): " + "; ".join("%s %d | %d" % (s, by[s]["adaptive"], by[s]["static"]) for s in B_LEGS),
         "  first changed knee: none of the 45 rows has one (ladder equal at the static factor for 36, at every factor of the envelope for 9)",
         "  the dropped parents are a SUBSET of the static-flat ones (9 of 36): their static twin is in the static arms."]
    return L


def mini_lines_design(d: dict) -> list:
    L = ["THE JUDGED MINI-RUN (dry description; the real one is `--mini`): 7 jobs ONE AT A TIME, each started with MemAvailable of at least %.0f GB; each of them is also a job of the full plans (resume by key), so nothing is run twice:" % MIN_AVAIL_GB]
    for tag, r, why in d["mini"]:
        L.append("  %s  %-8s %-7s %-5s %-14s %s" % (tag, r["part"], r["sym"], r["era"], r["arm"], why))
    L.append("  judged by number: " + MINI_PRED)
    return L


def design_lines(d: dict) -> list:
    tabs = d["cost"]
    L = []
    L += defect_lines(d)
    L.append("")
    L += a_lines_design(d)
    L.append("")
    L += b_lines_design(d)
    L.append("")
    L += mini_lines_design(d)
    L.append("")
    L += cost_lines(tabs) + where_lines()
    ch = chain_hours(tabs)
    L.append("CHAIN WALL TIME (estimate, hours): main chain = mini-run %.1f + arms %.2f + mid stages 1-2 %.2f = %.1f; optional chain = mid stage 3 %.2f" % (MINI_H, ch["arms"], ch["mid_main"], ch["main"], ch["optional"]))
    L.append("")
    L += prediction_lines()
    L += amendment_lines()
    L.append("")
    L.append("COMMAND LINES (exact):")
    L += ["  " + c for c in command_lines()]
    L.append("CHAIN (logs/chains/T619_static_twins_chain_plan.json, written by `--chain --write`; every farm step carries needs = %s):" % mini_need())
    for k, plan in sorted(chain_plans().items()):
        L.append("  chain %s (job %s, max_wait_h %s):" % (k, plan["job"], plan["max_wait_h"]))
        for s in plan["then"]:
            L.append("    - %s: %s%s%s" % (s["name"], " ".join(s["cmd"]), "  [heavy]" if s["heavy"] else "", "  needs " + s["needs"][0] if s.get("needs") else ""))
    L.append("")
    L += caveats_arms()
    L += [x for x in caveats_mid()[1:]]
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
    tabs = d["cost"]
    ch = chain_hours(tabs)
    n_a = len(d["arms"])
    n_b = len(d["mid"])
    return ["  Живые боты торгуют в статике, а вывод по рукам стадии 1 (потолок лестницы, ворота риска, паузы) и по 'брошенным' родителям S1n был сделан на адаптивном маршруте. Здесь планы, которые это исправляют. Пробный прогон на ферме уже был: шесть проб из семи прошли, а седьмая показала, что движок отказывается считать статический двойник руки с окнами риска (gF, gH, 28 документов); план пересобран без них.",
            "  Первый пакет (A): %d заданий на ферме - 14 статических контролей (по одному на ногу и эпоху) и 43 статических двойника рук (потолок лестницы cap, cap2, cap3 и две паузы); 28 документов ворот риска статического двойника не имеют. Каждая рука сравнивается со статическим контролем своей же ячейки, а рядом печатается адаптивное слово той же ячейки. Сначала смотрится, насколько сам контроль другой на статике, потому что слово руки меняется вместе с родителем." % n_a,
            "  Второй пакет (B): %d заданий на средней эпохе 2015-2022 для 9 'брошенных' и 36 'плоских' родителей. Предупреждение: информативных рук на первом изменившемся колене там 0 из 45 по определению набора - лестница лотов у них не меняется, поэтому прогон проверит арифметику и детерминизм движка на длинной истории, а не саму лестницу." % n_b,
            "  Стоимость: примерно %.1f часа стены основной цепочки (пробный прогон, A, B этапы 1-2) и %.1f часа необязательного этапа 3; по одному потоку за раз, память фермы - потолок." % (ch["main"], ch["optional"]),
            "  Ни один исход не меняет живых ботов, наборов и чемпионов: это измерения, а не решения; поиск по их итогам не назначается.",
            "  ДОГАДКА: самое вероятное - слова про ворота риска остаются только адаптивными (на живом маршруте окон нет и не будет), потолок лестницы останется дешёвым способом снизить пол и на статике, слово руки совпадёт с адаптивным примерно в половине ячеек, а все 45 рук на средней эпохе совпадут с родителями. Это ставки, а не вычисления."]


def cmd_design(env: Env, write: str = DESIGN_REPORT) -> int:
    with S1.cached_cards():
        d = design_data(env)
        body = design_lines(d)
    head = ["T-619 P8a STATIC TWINS: THE 71 STAGE-1 ARM DOCUMENTS OF T-594 / T-608 ON THE STATIC (LIVE) ROUTE AND THE MID ERA OF THE S1n COMPLEMENT - DESIGN",
            "%s: written %s (by date) by `python -X utf8 scripts/t619_static_twins.py --design` from the plan files logs/t619/twins/plan_{arms,mid}.json (sha256 %s), the documents logs/t485_hist/t514 and logs/t614_farm_pool/{t514,s1e,s19} named in the sections; "
            "script md5 %s; no engine run, no farm job, no ssh." % (PROV, time.strftime("%d.%m.%Y %H:%M"), "/".join(S1.file_sha(PLAN_PATH[n])[:8] for n in PLAN_NAMES), script_md5()), ""]
    text = "\n".join(head + body) + "\n"
    with io.open(write, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    env.out("[T-619st] design written to %s" % rel(write))
    return 0


# ============================================================================== scoring commands and main

def cmd_score(env: Env, name: str, write: str = None) -> int:
    text = score_arms(env) if name == "arms" else score_mid(env)
    path = write or (SCORE_REPORT % name)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    env.out(text)
    env.out("[T-619st] score written to %s" % rel(path))
    return 0


def make_parser() -> argparse.ArgumentParser:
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
    ap.add_argument("--wait-hours", type=float, default=None)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", choices=PLAN_NAMES)
    ap.add_argument("--chain", action="store_true")
    ap.add_argument("--design", action="store_true")
    return ap


def main(argv=None) -> int:
    ap = make_parser()
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    env = Env()
    wait = a.wait_hours
    if a.plan:
        return cmd_plan(env, a.plan, a.write)
    if a.check_plan:
        return cmd_check_plan(env, a.check_plan)
    if a.cost:
        return cmd_cost(env)
    if a.mini:
        return cmd_mini(env, a.dry, MINI_WAIT_H if wait is None else wait, a.report_only)
    if a.launch:
        return cmd_launch(env, a.launch, a.stage, a.era, a.dry, 0.0 if wait is None else wait)
    if a.progress:
        return cmd_progress(env)
    if a.score:
        return cmd_score(env, a.score, a.out)
    if a.chain:
        return cmd_chain(env, a.write)
    if a.design:
        return cmd_design(env, a.out or DESIGN_REPORT)
    ap.print_help()
    return 0


# ============================================================================== self-test (starts no process, reads no repository file of its own, calls no engine and no farm)

import tempfile                                                                        # noqa: E402

_THIS = sys.modules[__name__]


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
    keys = ("PLAN_PATH", "MINI_REPORT", "STATE_PATH", "UNIT_DIR", "DESIGN_REPORT", "CHAIN_FILES", "SCORE_REPORT", "REFUSED_PATH")
    old = dict((k, g[k]) for k in keys)
    g.update(PLAN_PATH={"arms": os.path.join(td, "plan_arms.json"), "mid": os.path.join(td, "plan_mid.json")}, MINI_REPORT=os.path.join(td, "mini.txt"), STATE_PATH=os.path.join(td, "state.json"),
             UNIT_DIR=os.path.join(td, "units"), DESIGN_REPORT=os.path.join(td, "design.txt"), CHAIN_FILES={"main": os.path.join(td, "main_chain.json"), "optional": os.path.join(td, "opt_chain.json")},
             SCORE_REPORT=os.path.join(td, "score_%s.txt"), REFUSED_PATH=os.path.join(td, "refused_arms.json"))
    try:
        yield
    finally:
        g.update(old)


_CHAMP = ("CAT_X", "abcd1234ef56")
_ST_STEP = {"f_aaaa0001": 21, "f_aaaa0002": 22, "f_bbbb0003": 23, "f_cccc0004": 24}          # the draw patch of a toy parent: its grid step marks it for the toy rules
_CARD = {"name": "card.json.gz", "sha": "0" * 64, "doc": {"config": {}}}


def _st_cfg(**over) -> dict:
    c = {"mult_stop_base_buy": 5, "mult_stop_base_sell": 9, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15, "grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "max_lot_base_buy": 12.0,
         "max_lot_base_sell": 10.0, "use_adx_gate": True, "use_probe": False}
    c.update(over)
    return c


def _st_cy(direction=1, levels=3, open_time="2010-06-01T00:00:00", closed=True, profit=1.0, close_time="2010-06-02T00:00:00", life=24.0) -> dict:
    return {"direction": direction, "levels": levels, "open_time": open_time, "close_time": close_time, "closed": closed, "profit": profit, "lifetime_hours": life}


def _st_doc(cycles, patch=None, static=False, swap="on", arm="x", driver="per_side", ticks=1000, **kw) -> dict:
    d = {"symbol": "EURCAD", "window": ["2010-05-20", "2014-12-01"], "catalog": _CHAMP[0], "run_id": _CHAMP[1], "arm": arm, "config_patch": dict(patch or {}), "static": static, "driver": driver, "swap": swap, "ticks": ticks,
         "cycles_raw": list(cycles), "deposit": 1.0e7, "seconds": 140.0, "peak_memory_mb": 9500.0}
    d.update(kw)
    return d


def _st_patch(arm: str) -> dict:
    """The patch an arm of the saved documents holds (fields within a_allowed_keys)."""
    if arm == A_CONTROL:
        return {"max_spread": 50}
    if arm in K.DEPTH:
        return {"max_open_orders_base_buy": 14, "max_open_orders_base_sell": 14}
    if arm in ("gF", "gH"):
        return {"riskoff_windows": [["2010-06-01 00:00", "2010-06-05 00:00"]], "riskoff_book_lots_base_buy": 0.64, "riskoff_book_lots_base_sell": 0.64, "riskoff_keep_lots_base_buy": 0.0, "riskoff_keep_lots_base_sell": 0.0}
    if arm == "pause":
        return {"new_position_pauses": [["2010-06-01 00:00", "2010-06-05 00:00"]]}
    return {"trade_pauses": [["2010-06-01 00:00", "2010-06-05 00:00"]]}


def _st_arm_cells() -> list:
    """[(sym, era, arm)] with the structure of the 85 saved documents: 14 controls, cap 13 (not USDCAD early), cap2 / cap3 / gF / gH 14, pause and tpause for NZDUSD early only."""
    out = []
    for sym in A_LEGS:
        for era in ERAS:
            out.append((sym, era, A_CONTROL))
            for arm in A_ARMS:
                if arm in ("pause", "tpause"):
                    if (sym, era) == ("NZDUSD", "early"):
                        out.append((sym, era, arm))
                elif arm == "cap" and (sym, era) == ("USDCAD", "early"):
                    continue
                else:
                    out.append((sym, era, arm))
    return out


def _st_arm_docs(cells=None) -> tuple:
    """(index, docs): the saved documents of the cells with fake paths; the cycle count of an arm differs from its control's by the arm's position, so the mini-run pickers have something to choose."""
    cells = cells or _st_arm_cells()
    index, docs = [], {}
    for i, (sym, era, arm) in enumerate(cells):
        path = "/fake/t514/%s_%s_%s.json.gz" % (sym, arm, era)
        n = 40 + (3 * i) % 17
        docs[path] = _st_doc([_st_cy(1, 3 + j % 5) for j in range(n)], patch=_st_patch(arm), arm=arm, symbol=sym, catalog="CAT_" + sym, run_id="%08x" % (7 + len(sym)), ticks=5000 + len(sym))
        index.append((sym, era, arm, path))
    return index, docs


def _st_env(**over):
    index, docs = over.pop("arm_world", None) or _st_arm_docs()
    cands = over.pop("cands", None)
    kw = dict(out=lambda m: None, index_fn=lambda: index, base_fn=lambda sym: _st_cfg(), card_cfg_fn=lambda c, r: _st_cfg(), champion_ref_fn=lambda sym: ("CAT_" + sym, "%08x" % (7 + len(sym))),
              fresh_of=lambda sym: {"patch": dict((p, {"grid_step_base_pips_buy": _ST_STEP[p]}) for p in (cands or {}).get(sym, []))}, levp_of=lambda sym: {"chosen": ["champion"] + ["L_" + p.split("_", 1)[1] for p in (cands or {}).get(sym, [])]},
              problems=lambda sym, cfg: [], exists=lambda p: True, files_of=lambda j: [], manifest_fn=lambda: {"files": {}}, written=lambda j: None, read_doc=lambda p: docs.get(p), read_meta=lambda p: None,
              size_of=lambda p: 1234, early_members_fn=lambda: (set(), set()), sidecar_seconds=lambda sub, sym, arm, era: 100.0, served_static_fn=lambda sym, par: "local" if sym in ("EURCAD", "USDJPY") else "s19",
              unit_of=lambda p, sym, era, base: None, sleep=lambda s: None, clock=lambda: 0.0, local_core=lambda: EXPECT_CORE, tree_fn=lambda: "treedigest12")
    kw.update(over)
    e = Env(**kw)
    e._docs = docs
    return e


@contextlib.contextmanager
def _st_world():
    """The patches every plan test needs: the card reader of the farm path, the toy ladder, the depth formula."""
    with _st_patched(T14, card_of=lambda c, r: dict(_CARD), job_files=lambda j, man=None: []), _st_patched(S1, ladder_lots=_st_ladder), _st_patched(V, depth_raise_patch=_st_depth),             _st_patched(_THIS, adaptive_knees=_st_adaptive_knees):
        yield


def _st_adaptive_knees(cfg0, cfg1, step=V_STEP):
    """The toy envelope: one factor, so the shallowest changed knee is the static one."""
    return dict((s, first_diff_knee(_st_ladder(cfg0, s), _st_ladder(cfg1, s))) for s in SIDES)


def _st_ladder(cfg, side):
    """A toy lot ladder: grows by 0.5 a knee, and no lot exceeds the side's max_lot_base."""
    cap_lot = float(cfg.get("max_lot_base_%s" % side) or 1e9)
    k = 0.5 if (side == "buy" and cfg.get("cap")) else 1.0
    return [min(1.0 + 0.5 * i * k, cap_lot) for i in range(15)]


def _st_depth(cfg, up=3):
    return {"mult_stop_base_buy": int(cfg["mult_stop_base_buy"]) + up}, []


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


def _st_consts(check, near) -> None:
    ids = [i for i, _p, _t in PRED]
    check(ids == list(range(116, 141)), "PRED: the ids run (116)..(140) without a gap")
    check(all(0.0 < p < 1.0 for _i, p, _t in PRED), "PRED: every probability is a guess strictly between 0 and 1")
    check(len(set(t for _i, _p, t in PRED)) == len(PRED), "PRED: no two predictions share a text")
    check(PRED_DIGEST == hashlib.md5(prediction_text().encode("utf-8")).hexdigest(), "PRED: the digest of the frozen text equals the md5 of prediction_text()")
    check(len(DECISIONS) == 2 and all(d.strip() for d in DECISIONS), "DECISIONS: two rules (A, B), none empty")
    check(MINI_N == 7 and MINI_TAGS == tuple("M%d" % i for i in range(1, 8)) and set(MINI_WHAT) == set(MINI_TAGS), "the mini-run has seven tagged jobs and a sentence for each")
    check(mini_need() == "docs/reports/T619_static_twins_mini.txt:SUMMARY: 7 of 7 jobs PASS", "the needs guard names the summary line of a clean mini-run")
    check(len(set(SUBS)) == 3 and not set(SUBS) & {"t514", "s1e", "s19", "s1n", "s1nc", "t590h", "t619da", "t619db", "t619dc", "t619d2", "t619g", "t619gs", "t619i", "t619is", "t619d4"}, "the three subs are new: no collision with an earlier plan's folder")
    check(SUB_B1 != SUB_B2 and KIND_A != KIND_B, "the adaptive and the static rows of plan mid live in different subs (a farm document name carries no route)")
    check(sum(A_BY_ARM.values()) == A_EXPECT["arm"] == 43 and A_EXPECT["control"] == 14 and set(A_BY_ARM) == set(A_STATIC_ARMS) and set(A_STATIC_ARMS) | set(A_REFUSED_ARMS) == set(A_ARMS) and not set(A_STATIC_ARMS) & set(A_REFUSED_ARMS)
          and A_REFUSED_ARMS == ("gF", "gH") and A_REFUSED_BY_ARM == {"gF": 14, "gH": 14} and A_BY_ARM == {"cap": 13, "cap2": 14, "cap3": 14, "pause": 1, "tpause": 1}, "the counts: cap 13, cap2 14, cap3 14, pause 1, tpause 1 = 43 static arms, 28 refused gate documents, 14 controls")
    check(B_EXPECT == {"dropped": 9, "flat": 36} and B_ERA == "mid" and set(A_LEGS) == set(K.LEGS) and "AUDCAD" in B_LEGS and "AUDCAD" not in A_LEGS and "NZDUSD" in A_LEGS and "NZDUSD" not in B_LEGS,
          "the populations: 9 and 36 parents on the mid era; seven T-508 legs for A (NZDUSD in, AUDCAD out), the seven T-613 pairs for B")
    check(set(A_WORD_ARMS) == {"cap", "cap2", "cap3"} and set(FAMILY) == set(A_ARMS), "the arms with a static per-leg word are the three that have a cell in every leg-era")
    check(P117_MIN == 11 and P118_LEGS == 4 and P119_MIN == 8 and P120_MIN == 45 and P121_MIN == 20 and P122_MIN == 8 and P123_LEGS == 5 and P124_LEGS == 5 and P125_MIN == 20 and P126_MIN == 33, "the bars of the A items are those of the written text")
    check(P127_SHARE == 0.5 and P131_MAX == 2 and P132_ALL == 9 and P133_MIN == 35 and P134_ALL == 36 and P135_MIN == 25 and P136_MIN == 9 and P137_MIN == 30 and P138_ROWS == 0 and ADAPTIVE_CONTROL_BASKETS == 18, "the bars of the other items are those of the written text")
    check(all(("(%d)" % i) in "\n".join(prediction_lines()) for i in ids), "prediction_lines prints every prediction")
    check(BORDER == "ГРАНИЦА КОРПУСА" and PROV == "ПРОИСХОЖДЕНИЕ", "the typed caveat words and the provenance word are the project's")
    check(START_S == 45.0 and DEFAULT_S == {"early": 150.0, "mid": 330.0} and MINI_MIN_DIFF == 0.01 and TIE == 0.02 and BAR_PCT == 12.0 and BAR_RATIO == 0.05 and MINI_H == 0.7, "the estimates and bars are pinned by their literals")
    check(set(PER_ARM_A) == set(A_ARMS) and set(PER_LEG_GF) == set(A_LEGS), "the per-arm and per-leg tables cover the arms and the seven legs")
    check(REFUSED_PATH == os.path.join(LOG_DIR, "refused_arms.json"), "the documented refusals live next to the plan files")
    check(AMEND_DIGEST == hashlib.md5(amendment_text().encode("utf-8")).hexdigest() and PRED_DIGEST == hashlib.md5(prediction_text().encode("utf-8")).hexdigest() and AMEND_DIGEST != PRED_DIGEST, "the digest of the ORIGINAL block and the digest of the AMENDMENT are frozen separately and both are recomputed here")
    check(PRED_DIGEST == "907adda12fec5fe9e97d92266d5fe69e", "the original block is the one written at 03:56: its digest did not move with the amendment")
    check([i for i, _p, _t in AMEND_PRED] == [141, 142, 143] and all(0.0 < p_ < 1.0 for _i, p_, _t in AMEND_PRED) and all(PROB[i] == p_ and PRED_TEXT[i] == t_ for i, p_, t_ in AMEND_PRED), "AMEND_PRED: ids 141-143, guesses between 0 and 1, registered with the item machinery")
    check(AMEND_NOT_SCORABLE == (120, 122, 124, 125, 127, 129, 131, 140) and all(i in ids for i in AMEND_NOT_SCORABLE) and AMEND_BAR_141 == 28, "the NOT SCORABLE list names only original ids, and the replaced bar is 28 of 43 (45 of 71 scaled)")
    al = chr(10).join(amendment_lines())
    check(al.startswith("AMENDMENT of") and "M2 EURCAD early static gH FAILED" in al and "ValueError" in al and BORDER in al and "ADAPTIVE-ONLY BY CONSTRUCTION" in al and "(116) as written is a MISS at run 1 (6 of 7)" in al and "(141)" in al and "(143)" in al and AMEND_DIGEST[:8] in al and PRED_DIGEST[:8] in al,
          "amendment_lines: the facts of run 1, the typed limit, the NOT SCORABLE list, the new predictions and both digests")
    check(not [ch for ch in al if ord(ch) in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)], "the amendment holds no non-ASCII math glyph")
    check(STAGE_A == {"tw_ctl": 1, "tw_arm": 2} and STAGE_B == {"mid_a_ctl": 1, "mid_a_arm": 1, "mid_s_arm": 2, "mid_s_ctl_own": 2, "mid_s_ctl_chk": 3}, "stages: controls before arms; the optional same-launch check is stage 3")


def _st_helpers(check, near) -> None:
    check(champ_text("C", "abcdef123456") == "C/abcdef12", "champ_text cuts the run id to 8 characters")
    check(mdp_name("f_abcd1234") == "mdp_abcd1234", "mdp_name drops the f_ prefix")
    check(num(3.0) == "3" and num(2.5) == "2.5" and num(None) == "n/a" and pct(0.5) == "50.0" and pct(None) == "n/a", "num and pct format as the project's helpers do")
    check(rel(os.path.join(ROOT, "scripts", "x.py")) == "scripts/x.py", "rel: a path inside the repository is relative with forward slashes")
    with tempfile.TemporaryDirectory() as td:
        p = write_json({"b": 1, "a": [1, 2]}, os.path.join(td, "sub", "x.json"))
        check(load_json(p) == {"a": [1, 2], "b": 1}, "write_json / load_json round-trip, creating the directory")
    a, b = [_st_cy(1, 3, profit=1.0), _st_cy(-1, 4, profit=2.0)], [_st_cy(1, 3, profit=1.0), _st_cy(-1, 4, profit=2.5)]
    c = compare_cycles(a, a)
    check(c["identical"] and c["n_differ"] == 0 and c["n_moved"] == 0 and c["n_only_old"] == 0, "compare_cycles: equal lists are identical")
    c = compare_cycles(a, b)
    check(not c["identical"] and c["n_differ"] == 1 and c["n_only_old"] == 1 and c["n_only_new"] == 1 and c["n_moved"] == 1 and c["first"] == 1, "compare_cycles: a moved cycle is ONE cycle that differs (n_moved 1, not 2), found at its index")
    c = compare_cycles(a, a[:1])
    check(not c["identical"] and c["n_differ"] == 1 and c["n_moved"] == 1 and c["n_only_old"] == 1 and c["n_only_new"] == 0, "compare_cycles: a missing cycle counts once (the length gap)")
    check(not compare_cycles(a, list(reversed(a)))["identical"] and compare_cycles(a, list(reversed(a)))["n_moved"] == 0, "compare_cycles: the same cycles in another order are not identical by position, and no cycle is only in one list")
    check(share_differ(compare_cycles(a, b)) == 0.5 and share_differ(compare_cycles([], [])) is None, "share_differ: positions that differ over the larger list; None for two empty lists")
    check(near(sign_p(3, 3), 0.25) and near(sign_p(2, 4), 1.0) and sign_p(0, 0) != sign_p(0, 0), "sign_p: the two-sided exact binomial at its edges (3 of 3 -> 0.25, an even split -> 1, n = 0 -> nan)")
    check(first_diff_knee([1, 2, 3], [1, 2, 4]) == 3 and first_diff_knee([1, 2], [1, 2]) is None and first_diff_knee([1, 5], [9, 5]) == 1, "first_diff_knee: 1-based index of the first difference, None when equal")
    check(near(cell_edge(1.0, 1.04), 0.04 / 0.0208) and cell_edge(None, 1.0) is None and near(cell_edge(0.0, 0.005), 1.0) and near(cell_edge(1.0, 0.9), -0.1 / 0.02), "cell_edge: the difference in tie bands (2 percent of the larger, at least 0.005)")
    env = factor_envelope(2.0)
    check(env == sorted(set(env)) and env[0] == round(2.0 / math.sqrt(3.0), 3) and env[-1] == round(min(3.0, 2.0 / math.sqrt(0.5)), 3), "factor_envelope: from f0/sqrt(vmax) to the clamp of f0/sqrt(vmin), sorted and distinct")
    check(factor_envelope(1.0)[0] == 1.0 and factor_envelope(1.0, probe=True)[0] == 1.0 and len(factor_envelope(2.0, probe=True)) >= len(factor_envelope(2.0)), "factor_envelope: the floor fmin clamps from below; the probe adds the cut factor")
    with _st_world():
        k = static_knees(_st_cfg(), _st_cfg(cap=1))
        check(k == {"buy": 2, "sell": None}, "static_knees: the first knee where the lots differ (1-based) and None where they never do")
        check(static_same(_st_cfg(), _st_cfg()) is True and static_same(_st_cfg(), _st_cfg(cap=1)) is False, "static_same: True for equal ladders, False when a knee differs")
    check(arm_cfgs({"a": 1, "mult_stop_base_buy": 5}, {"b": 2}, {"mult_stop_base_buy": 8, "grid_step_base_pips_buy": 9}) == ({"a": 1, "mult_stop_base_buy": 5, "b": 2}, {"a": 1, "mult_stop_base_buy": 8, "b": 2}),
          "arm_cfgs: only the stop fields of the arm are laid over the parent (a step field changes no lot)")
    check(stops_of({"mult_stop_base_buy": 5, "mult_stop_base_sell": 0}, {"mult_stop_base_buy": 8, "mult_stop_base_sell": 6}) == {1: 5, -1: 6}, "stops_of: the lower of the old and new stop; a stop of 0 (uncapped) is no limit")
    doc = {"cycles_raw": [_st_cy(1, 5), _st_cy(1, 6), _st_cy(-1, 9), _st_cy(1, 4)]}
    check(deep_count(doc, {"mult_stop_base_buy": 5}, {"mult_stop_base_buy": 8}) == 1, "deep_count: baskets deeper than the lower of the old and new stop, on the changed side only")
    check(knee_exposure(doc, {"buy": 6, "sell": None}) == 1 and knee_exposure(doc, {"buy": 5, "sell": 9}) == 3 and knee_exposure(doc, {"buy": None, "sell": None}) == 0, "knee_exposure: baskets that opened the first changed knee of their side; none with no changed knee")
    check(knee_text({"buy": 2, "sell": None}) == "buy knee 2, sell none", "knee_text names a side without a changed knee")
    check(rows_equal([{"kind": "k", "sym": "A", "era": "e", "sub": "s", "arm": "a", "x": 1}], [{"kind": "k", "sym": "A", "era": "e", "sub": "s", "arm": "a", "x": 2}])[0].endswith("differs from the rebuilt one in x")
          and len(rows_equal([], [{"kind": "k", "sym": "A", "era": "e", "sub": "s", "arm": "a"}])) == 1, "rows_equal names the field that differs and the row that is missing")
    old = (S1.SUB, S1.PAIRS, S1.ERAS)
    with widened(subs=("zz",), pairs=("NZDUSD",)):
        check("zz" in S1.SUB.values() and "NZDUSD" in S1.PAIRS, "widened adds the sub and the pair for the duration of a block")
    check((S1.SUB, S1.PAIRS, S1.ERAS) == old, "widened puts the module back")


def _st_plan_arms(check, near) -> None:
    with _st_world():
        env = _st_env()
        rows, notes, info = build_arms(env)
        check(len(rows) == 57 and info["arms"] == 43 and info["controls"] == 14 and info["by_arm"] == {"cap": 13, "cap2": 14, "cap3": 14, "noop": 14, "pause": 1, "tpause": 1}, "build_arms: 57 rows, 43 arms by name, 14 controls: %s" % info["by_arm"])
        check(all(r["static"] and not r["interleaved"] and r["swap"] == "on" and r["sub"] == SUB_A and r["kind"] == KIND_A and r["era"] in ERAS for r in rows), "every row is static, per-side, swap on, sub t619sa, kind tw1")
        check([r["stage"] for r in rows] == sorted(r["stage"] for r in rows) and {r["stage"] for r in rows if r["role"] == "control"} == {1} and {r["stage"] for r in rows if r["role"] == "arm"} == {2}, "the controls are stage 1 and come first, the arms stage 2")
        c = next(r for r in rows if r["arm"] == "noop")
        check(c["config_patch"] == {"max_spread": 50} and c["part"] == "tw_ctl" and c["role"] == "control" and c["family"] == "control" and "use_adx_gate" not in c["config_patch"], "a control carries the saved no-op patch and NOT use_adx_gate (the farm worker adds it)")
        a = next(r for r in rows if r["arm"] == "cap2")
        check(a["part"] == "tw_arm" and a["family"] == "ladder" and a["control"] == {"sub": SUB_A, "arm": A_CONTROL} and a["twin"] == {"sub": SUB_ADAPTIVE_TWIN, "arm": "cap2"} and a["config_patch"] == _st_patch("cap2"), "an arm carries the saved patch, its control reference and its adaptive twin reference")
        check(all(r["catalog"] == "CAT_" + r["sym"] and r["champion"] == champ_text(r["catalog"], r["run_id"]) and r["deposit"] == 1.0e7 for r in rows), "every row names the saved document's OWN card and deposit")
        check(all("fake" in r["old"] and r["old_cycles"] >= 40 and r["old_ticks"] > 5000 and r["old_bytes"] == 1234 for r in rows), "the saved document, its cycle count, ticks and size are recorded in the row")
        check(all(r["s1e"] == {"sub": SUB_S1E, "arm": "noop"} for r in rows if r["role"] == "control") and all("s1e" not in r for r in rows if r["role"] == "arm"), "a control names the S1e static noop as its second reference when the file exists")
        check(info["refused"] and len(info["refused"]) == 28 and collections.Counter(x["arm"] for x in info["refused"]) == {"gF": 14, "gH": 14} and all(set(x) == {"sym", "era", "arm", "old", "old_cycles", "catalog", "run_id"} for x in info["refused"]) and len(info["refused"][0]["run_id"]) == 8,
              "build_arms: the 28 gate documents are listed as documented refusals, with their saved path, cycles and card, and are NOT rows")
        check(not any(r["arm"] in A_REFUSED_ARMS for r in rows) and any("28 documents (gF 14, gH 14) have NO static twin" in n and "mini-run 1 of 28.10" in n for n in notes), "build_arms: no gate row, and a note says why")
        rows_f, notes_f, info_f = build_arms(env, True)
        check(len(rows_f) == 85 and info_f["refused"] == [] and info_f["arms"] == 71 and not any("NO static twin" in n for n in notes_f), "build_arms with_refused (self-test only): the old 85-row plan, nothing refused")
        env2 = _st_env(exists=lambda p: "s1e" not in p)
        r2, n2, i2 = build_arms(env2)
        check(all(r["s1e"] is None for r in r2 if r["role"] == "control") and len(i2["without_s1e"]) == 14 and any("no S1e static noop" in n for n in n2), "no S1e document: the second reference is None and the note says which cells")
        idx, docs = _st_arm_docs()
        idx_two = [i for i in idx if i[0] in ("EURCAD", "NZDUSD")]
        r3, n3, i3 = plan_arms(idx_two, docs.get, lambda s, e: s == "EURCAD", lambda p: None)
        check(i3["without_s1e"] == [["NZDUSD", "early"], ["NZDUSD", "mid"]] and any("NZDUSD" in n and "first static history runs" in n for n in n3), "NZDUSD has no S1e noop: both cells are named with the first-run note")
        try:
            plan_arms(idx_two, lambda p: None)
            check(False, "plan_arms refuses an unreadable saved document")
        except SystemExit:
            check(True, "plan_arms refuses an unreadable saved document")
        d2 = dict(docs)
        k0 = idx[1][3]
        d2[k0] = dict(docs[k0], catalog="OTHER")
        r4, n4, _i4 = plan_arms(idx, d2.get)
        check(any("different champions" in n for n in n4), "two champions in the documents of a leg are said")
        listing = lambda d: ["EURCAD_cap_2010-05-20_2014-12-01.json.gz", "EURCAD_noop_2010-05-20_2014-12-01.json.gz", "EURCAD_cap7_2010-05-20_2014-12-01.json.gz", "x.txt", "NZDUSD_gH_2015-01-20_2022-05-01.json.gz"]      # noqa: E731
        ix = a_index("/h", listing)
        check([(s, e, a_) for s, e, a_, _p in ix] == [("EURCAD", "early", "cap"), ("EURCAD", "early", "noop"), ("NZDUSD", "mid", "gH")] or sorted((s, e, a_) for s, e, a_, _p in ix) == sorted([("EURCAD", "early", "cap"), ("EURCAD", "early", "noop"), ("NZDUSD", "mid", "gH")]),
              "a_index lists the saved files of the family and the control, not cap7 or stray files")
        jobs = jobs_of(rows)
        check(len(jobs) == 57 and len({j["key"] for j in jobs}) == 57 and all(j["static"] and j["catalog"] == r["catalog"] for j, r in zip(jobs, rows)), "jobs_of: one job per row, one key per job, static, the row's card")
        check(plan_summary(rows).endswith("= 57 jobs") and "stage 2 tw_arm mid 21" in plan_summary(rows) and "stage 2 tw_arm early 22" in plan_summary(rows) and "stage 1 tw_ctl early 7" in plan_summary(rows), "plan_summary counts stage, part and era: %s" % plan_summary(rows))


def _st_cands() -> dict:
    """Candidates by leg: two parents on AUDCAD (one dropped), one on EURCAD, one on USDJPY."""
    return {"AUDCAD": ["f_aaaa0001", "f_aaaa0002"], "EURCAD": ["f_bbbb0003"], "USDJPY": ["f_cccc0004"]}


def _st_rules():
    """The toy drop rules: the corrected rule drops the parents with grid step 21 and 24, the old rule calls every parent flat."""
    return (lambda c0, c1: c0["grid_step_base_pips_buy"] in (21, 24)), (lambda c0, c1: True)


def _st_plan_mid(check, near) -> None:
    with _st_world():
        env = _st_env(cands=_st_cands())
        new_fn, old_fn = _st_rules()
        cands = b_candidates(env.base_fn, env.fresh_of, env.levp_of, new_fn, old_fn)
        check([c["par"] for c in cands["dropped"]] == ["f_aaaa0001", "f_cccc0004"] and len(cands["flat"]) == 4, "b_candidates: the corrected rule's dropped parents are a subset of the old rule's flat ones: %s" % [c["par"] for c in cands["dropped"]])
        c0 = cands["dropped"][0]
        check(c0["dep"] == {"mult_stop_base_buy": 8} and c0["ppatch"] == {"grid_step_base_pips_buy": 21} and set(c0["knees"]) == {"static", "adaptive"}, "a candidate carries the draw patch, the raised stop and the first changed knee under both rules")
        champ_of = lambda sym: ("CAT_" + sym, "%08x" % (7 + len(sym)))                            # noqa: E731
        served = lambda sym, par: "local" if sym in ("EURCAD", "USDJPY") else "s19"               # noqa: E731
        rows, notes, info = plan_mid(cands, champ_of, served, lambda sym, cfg: [])
        c = part_counts(rows)
        check(c == {"mid_a_arm": 2, "mid_a_ctl": 2, "mid_s_arm": 4, "mid_s_ctl_chk": 2, "mid_s_ctl_own": 2}, "plan_mid: adaptive arm + parent per dropped parent, static arm + parent per flat parent: %s" % c)
        check(all(r["era"] == "mid" for r in rows) and all((r["sub"], r["static"], r["route"]) == ((SUB_B2, True, "static") if r["part"].startswith("mid_s") else (SUB_B1, False, "adaptive")) for r in rows), "adaptive rows live in t619sb, static rows in t619sc, all on the mid era")
        check([r["stage"] for r in rows] == sorted(r["stage"] for r in rows) and {r["part"]: r["stage"] for r in rows} == STAGE_B, "rows are sorted by stage; the stages are those of STAGE_B")
        a = next(r for r in rows if r["part"] == "mid_a_arm")
        check(a["arm"] == "mdp_aaaa0001" and a["parent"] == "f_aaaa0001" and a["config_patch"] == {"grid_step_base_pips_buy": 21, "mult_stop_base_buy": 8} and a["scaled"] == {"mult_stop_base_buy": 8} and a["ref"] == {"sub": SUB_B1, "arm": "f_aaaa0001"},
              "an arm carries the parent's draw patch plus the raised stop, named mdp_<hex>, and names its parent row")
        p = next(r for r in rows if r["part"] == "mid_a_ctl")
        check(p["arm"] == p["parent"] and p["config_patch"] == {"grid_step_base_pips_buy": 21} and p["arm_kind"] == "par" and not p["static"], "a farm parent row is the parent's draw patch under its own name")
        own = [r for r in rows if r["part"] == "mid_s_ctl_own"]
        chk = [r for r in rows if r["part"] == "mid_s_ctl_chk"]
        check({r["sym"] for r in own} == {"EURCAD", "USDJPY"} and {r["sym"] for r in chk} == {"AUDCAD"} and all(r["served"] == "s19" for r in chk) and all(r["served"] == "local" for r in own), "a parent only a LOCAL document serves is stage 2; one an s19 document serves is the stage-3 check")
        sa = next(r for r in rows if r["part"] == "mid_s_arm" and r["sym"] == "EURCAD")
        check(sa["ref"] == {"sub": SUB_B2, "arm": "f_bbbb0003"} and sa["ref2"] == {"sub": "static", "arm": "f_bbbb0003", "local": True}, "a static arm names its same-launch parent and, as the second reference, the local static document")
        sb = next(r for r in rows if r["part"] == "mid_s_arm" and r["sym"] == "AUDCAD")
        check(sb["ref2"] == {"sub": "s19", "arm": sb["parent"]}, "an s19-served parent is the second reference of its arm")
        check(info["n_dropped"] == 2 and info["n_flat"] == 4 and info["served"] == {"local": 2, "s19": 2} and info["counts"] == c, "the info counts the populations and where the parents are served")
        try:
            plan_mid(cands, champ_of, served, lambda sym, cfg: ["bad"])
            check(False, "plan_mid refuses an invalid config")
        except SystemExit:
            check(True, "plan_mid refuses an invalid config")
        r1, _n1, i1 = plan_mid({"dropped": [], "flat": cands["flat"]}, champ_of, lambda s, p_: None, lambda sym, cfg: [])
        check(len([r for r in r1 if r["part"] == "mid_s_ctl_own"]) == 4 and i1["served"] == {"none": 4}, "a parent served nowhere gets an own farm row")
        jobs = jobs_of(rows)
        check(len({j["key"] for j in jobs}) == len(rows) and all(j["static"] == bool(r["static"]) for j, r in zip(jobs, rows)), "jobs_of: one key per job, the static flag follows the row")


def _st_arm_rows(env=None, full=False):
    """(env, rows) of plan arms: the 57 rows a command plans, or with `full` the 85 rows of the old plan (the gate arms included) for the self-test of the scorers."""
    env = env or _st_env()
    rows, notes, info = build_arms(env, full)
    return env, rows


def _st_lint_arms(check, near) -> None:
    with _st_world():
        env, rows = _st_arm_rows()
        rep = lint_arms(rows, env)
        check(rep["problems"] == [] and rep["n"] == 57 and rep["to_run"] == 57 and len(rep["keys"]) == 57 and len(set(rep["keys"])) == 57, "lint_arms: a clean full-size plan has no problem and one key per job: %s" % rep["problems"][:3])
        check(lint_arms(rows[:5], env, complete=False)["problems"] == [], "a partial plan is linted on its own rows (no count demanded)")
        cases = [
            ("a missing field", [dict((k, v) for k, v in rows[0].items() if k != "part")] + rows[1:], "lacks part"),
            ("a wrong kind", _st_mut(rows, lambda r: True, kind="zz"), "are not those of the static twins"),
            ("a wrong sub", _st_mut(rows, lambda r: True, sub="s1e"), "are not those of the static twins"),
            ("an adaptive row", _st_mut(rows, lambda r: True, static=False), "static, per-side, swap on"),
            ("an interleaved row", _st_mut(rows, lambda r: True, interleaved=True), "static, per-side, swap on"),
            ("swap off", _st_mut(rows, lambda r: True, swap="off"), "static, per-side, swap on"),
            ("a stage that disagrees", _st_mut(rows, lambda r: r["arm"] == "cap", stage=1), "do not match the arm"),
            ("a role that disagrees", _st_mut(rows, lambda r: r["arm"] == "noop", role="arm"), "do not match the arm"),
            ("an arm outside the family", _st_mut(rows, lambda r: r["arm"] == "cap", arm="cap7"), "outside the stage-1 family"),
            ("use_adx_gate in a patch", _st_mut(rows, lambda r: r["arm"] == "cap2", config_patch=dict(_st_patch("cap2"), use_adx_gate=False)), "use_adx_gate is in the row's patch"),
            ("a foreign patch field", _st_mut(rows, lambda r: r["arm"] == "pause", config_patch={"new_position_pauses": [], "mult_stop_base_buy": 3}), "are not fields this arm sets"),
            ("a gate arm is refused", rows + [dict(next(x for x in _st_arm_rows(full=True)[1] if x["arm"] == "gH"), arm="gH")], "the engine REFUSES the static twin of an arm that carries riskoff windows"),
            ("a control without its field", _st_mut(rows, lambda r: r["arm"] == "noop", config_patch={}), "the patch lacks"),
            ("a depth arm without a cap", _st_mut(rows, lambda r: r["arm"] == "cap2", config_patch={"mult_stop_base_buy": 3}), "lowers max_open_orders"),
            ("a champion text that is not the card", _st_mut(rows, lambda r: r["arm"] == "cap", champion="X/y"), "champion text"),
            ("a wrong control reference", _st_mut(rows, lambda r: r["arm"] == "cap", control={"sub": "t514", "arm": "noop"}), "control reference"),
            ("a wrong twin reference", _st_mut(rows, lambda r: r["arm"] == "cap2", twin={"sub": "s1e", "arm": "cap2"}), "adaptive twin reference"),
            ("a card that differs inside a leg", _st_mut(rows, lambda r: r["sym"] == "EURCAD" and r["arm"] == "cap", catalog="OTHER"), "different champions"),
            ("a cell without a control", [r for r in rows if not (r["sym"] == "EURCAD" and r["era"] == "early" and r["arm"] == "noop")], "0 controls"),
            ("two controls in a cell", rows + [dict(next(r for r in rows if r["sym"] == "EURCAD" and r["era"] == "early" and r["arm"] == "noop"), arm="noop")], "2 controls"),
            ("an arm missing from the count", [r for r in rows if not (r["sym"] == "GBPCHF" and r["era"] == "mid" and r["arm"] == "cap2")], "the plan holds 13 cap2 arms"),
        ]
        for label, bad_rows, text in cases:
            rep = lint_arms(bad_rows, env)
            check(_st_has(rep, text), "lint_arms catches %s (%r in %s)" % (label, text, rep["problems"][:2]))
        rep = lint_arms(rows, _st_env(exists=lambda p: "fake" not in p.replace("\\", "/")))
        check(_st_has(rep, "is gone"), "lint_arms: a saved document that is gone is a problem")
        rep = lint_arms(rows, _st_env(exists=lambda p: "t514" not in p.replace("\\", "/") or "fake" in p.replace("\\", "/")))
        check(rep["problems"] == [] and any("adaptive farm re-run" in w for w in rep["warnings"]), "lint_arms: a missing adaptive twin is a WARNING (the adaptive column), not a problem")
        rep = lint_arms(rows, _st_env(problems=lambda sym, cfg: ["bad field"]))
        check(_st_has(rep, "validate()"), "lint_arms: validate() of the patched config (use_adx_gate False) comes through t613_stage1.check_plan")
        seen = []
        env_v = _st_env(problems=lambda sym, cfg: seen.append(cfg.get("use_adx_gate")) or [])
        lint_arms(rows[:3], env_v, complete=False)
        check(seen and all(v is False for v in seen), "the config validated for a static row carries use_adx_gate False")
        rep = lint_arms(rows, _st_env(champion_ref_fn=lambda sym: ("OTHER", "ffffffff")))
        check(rep["problems"] == [] and any("champion of today" in w for w in rep["warnings"]), "lint_arms: a champion that moved since the documents is a WARNING (the twins keep the documents' card)")
        env_w = _st_env(written=lambda j: "/x")
        check(lint_arms(rows, env_w)["to_run"] == 0, "lint_arms: documents already written are not jobs still to run")
        check(lint_of("arms", rows, env)["n"] == 57 and lint_of("mid", [], env, complete=False)["n"] == 0, "lint_of dispatches on the plan name")


def _st_mid_rows(env=None):
    env = env or _st_env(cands=_st_cands())
    new_fn, old_fn = _st_rules()
    cands = b_candidates(env.base_fn, env.fresh_of, env.levp_of, new_fn, old_fn)
    rows, _n, _i = plan_mid(cands, env.champion_ref, env.served_static, env.problems)
    return env, rows


@contextlib.contextmanager
def _st_rules_on(small=True):
    """The toy rules for lint_mid and, for the small world, the counts of the small plan (2 dropped, 4 flat)."""
    with _st_patched(_THIS, same_everywhere=lambda a, b, step=V_STEP: a.get("grid_step_base_pips_buy") in (21, 24), static_same=lambda a, b: True), _st_patched(_THIS, B_EXPECT={"dropped": 2, "flat": 4} if small else B_EXPECT):
        yield


def _st_lint_mid(check, near) -> None:
    with _st_world(), _st_rules_on():
        env, rows = _st_mid_rows()
        rep = lint_mid(rows, env, complete=False)
        check(rep["problems"] == [] and rep["n"] == 12 and len(rep["keys"]) == 12 and any("0 of 6" in n for n in rep["notes"]), "lint_mid: a clean plan has no problem and says that no row has a first changed knee: %s %s" % (rep["problems"][:3], rep["notes"]))
        rc = lint_mid(rows, env, complete=True)
        check(rc["problems"] == [] and any("not on disk" in w for w in rc["warnings"]), "lint_mid complete: the counts of the small world hold: %s" % rc["problems"][:2])
        with _st_patched(_THIS, B_EXPECT={"dropped": 9, "flat": 36}):
            check(_st_has(lint_mid(rows, env, complete=True), "the counts of T-616 are 9 and 36"), "lint_mid complete: the counts of T-616 (9 and 36) are demanded")
        cases = [
            ("a missing field", [dict((k, v) for k, v in rows[0].items() if k != "part")] + rows[1:], "lacks part"),
            ("a wrong part", _st_mut(rows, lambda r: r["part"] == "mid_a_arm", part="mid_s_arm"), "part, stage, kind, era or pair"),
            ("a wrong stage", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", stage=1), "part, stage, kind, era or pair"),
            ("the early era", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", era="early"), "part, stage, kind, era or pair"),
            ("a static flag against the sub", _st_mut(rows, lambda r: r["part"] == "mid_a_arm", static=True), "route, static flag and sub disagree"),
            ("a sub against the route", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", sub=SUB_B1), "route, static flag and sub disagree"),
            ("use_adx_gate in a patch", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", config_patch={"grid_step_base_pips_buy": 22, "mult_stop_base_buy": 8, "use_adx_gate": False}), "use_adx_gate is in the row's patch"),
            ("a parent outside the draw", _st_mut(rows, lambda r: r["part"] == "mid_a_arm", parent="f_zzzz9999"), "is not in the seed-1004 draw"),
            ("a parent row with a foreign patch", _st_mut(rows, lambda r: r["part"] == "mid_a_ctl", config_patch={"grid_step_base_pips_buy": 1}), "a parent row carries the parent's draw patch"),
            ("a wrong arm name", _st_mut(rows, lambda r: r["part"] == "mid_a_arm", arm="mdp_bad"), "the name is not mdp_"),
            ("a scaled field that differs", _st_mut(rows, lambda r: r["part"] == "mid_a_arm", scaled={"mult_stop_base_buy": 99}), "differ from the mdp formula"),
            ("a recorded knee that differs", _st_mut(rows, lambda r: r["part"] == "mid_a_arm", knees={"buy": 3, "sell": None}), "first changed knee in the row"),
            ("a missing parent reference", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", ref={"sub": SUB_B2, "arm": "f_nothere"}), "named as the reference is not in the plan"),
        ]
        for label, bad_rows, text in cases:
            check(_st_has(lint_mid(bad_rows, env, complete=False), text), "lint_mid catches %s (%r)" % (label, text))
        with _st_patched(_THIS, same_everywhere=lambda a, b, step=V_STEP: False):
            check(_st_has(lint_mid(rows, env, complete=False), "the corrected rule KEEPS this arm"), "lint_mid: an adaptive arm the corrected rule keeps is not a dropped parent")
        with _st_patched(_THIS, static_same=lambda a, b: False):
            check(_st_has(lint_mid(rows, env, complete=False), "the ladder at the static factor CHANGES"), "lint_mid: a static arm whose ladder changes is not static-flat")
        e2 = _st_env(cands=_st_cands(), early_members_fn=lambda: ({("AUDCAD", "f_aaaa0001"), ("USDJPY", "f_cccc0004")}, {("AUDCAD", "f_aaaa0001"), ("AUDCAD", "f_aaaa0002"), ("EURCAD", "f_bbbb0003"), ("USDJPY", "f_cccc0004")}))
        check(lint_mid(rows, e2, complete=True)["problems"] == [], "lint_mid complete: the parents of the early plans are the parents of the mid plan")
        e3 = _st_env(cands=_st_cands(), early_members_fn=lambda: ({("AUDCAD", "f_aaaa0001")}, {("AUDCAD", "f_aaaa0001")}))
        check(_st_has(lint_mid(rows, e3, complete=True), "are not the parents of the early plans"), "lint_mid complete: a membership that differs from the early plans is a problem")
        check(any("early-era plan files are not on disk" in w for w in lint_mid(rows, env, complete=True)["warnings"]), "lint_mid complete: no early plan files is a WARNING, said")
        check(_st_has(lint_mid(rows, _st_env(cands=_st_cands(), problems=lambda sym, cfg: ["bad"]), complete=False), "validate()"), "lint_mid: validate() comes through t613_stage1.check_plan")


def _st_cost(check, near) -> None:
    check(fleet_by_memory(14964) == 10 and fleet_by_memory(27369, cap=5) == 5 and fleet_by_memory(27369) == 6 and fleet_by_memory(200000) == 0, "fleet_by_memory: 10 early, 5 mid (cap), 6 mid uncapped, 0 when one job does not fit")
    with _st_world():
        env, rows = _st_arm_rows()
        tab = plan_cost(rows, lambda r: 100.0)
        e1 = next(c for c in tab if c["stage"] == 1 and c["era"] == "early")
        check(e1["jobs"] == 7 and near(e1["worker_s"], 700.0) and e1["fleet"] == 10 and near(e1["wall_s"], max(70.0, 6 * 45.0 + 100.0, 100.0)) and e1["price_mb"] == 14964, "plan_cost: 7 early controls of 100 s -> 700 worker-seconds, fleet 10, wall = the start rate (6 x 45 + 100 s)")
        m2 = next(c for c in tab if c["stage"] == 2 and c["era"] == "mid")
        check(m2["jobs"] == 21 and m2["fleet"] == 5 and m2["price_mb"] == 27369 and near(m2["wall_s"], max(2100.0 / 5, 20 * 45.0 + 100.0)), "plan_cost: 21 mid arms -> fleet 5, mid price 27369")
        tab2 = plan_cost(rows[:7], lambda r: 5000.0 if r["sym"] == "EURCAD" else 10.0)
        check(near(tab2[0]["wall_s"], 5000.0) and tab2[0]["longest_s"] == 5000.0, "plan_cost: the longest job is a floor of the wall time (one slow pause arm ends the stage)")
        tab3 = plan_cost(rows[:3], lambda r: None)
        check(near(tab3[0]["worker_s"], 3 * DEFAULT_S["early"]), "plan_cost: a row without a sidecar costs the default seconds of its era")
        check(next(c for c in plan_cost([r for r in rows if r["era"] == "mid"][:2], lambda r: 1.0) if True)["era"] == "mid", "plan_cost groups by stage and era, early before mid")
        lines = cost_lines({"arms": tab})
        check(lines[0].startswith("COST") and any("total" in ln and "57" in ln for ln in lines) and any("A the 43 static arm documents" in ln for ln in lines), "cost_lines prints the header, the stage names and the totals")
        ch = chain_hours({"arms": tab, "mid": [{"stage": 1, "wall_s": 3600.0}, {"stage": 2, "wall_s": 3600.0}, {"stage": 3, "wall_s": 1800.0}]})
        check(near(ch["mid_main"], 2.0) and near(ch["mid_opt"], 0.5) and near(ch["main"], MINI_H + ch["arms"] + 2.0), "chain_hours: stages 1-2 of plan mid are the main chain, stage 3 the optional one")
        sec = {"t514": {("EURCAD", "cap2", "early"): 200.0, ("EURCAD", "noop", "early"): 100.0}, "s1e": {("EURCAD", "noop", "early"): 50.0}}
        e = _st_env(sidecar_seconds=lambda sub, sym, arm, era: sec.get(sub, {}).get((sym, arm, era)))
        r = next(r for r in rows if r["sym"] == "EURCAD" and r["era"] == "early" and r["arm"] == "cap2")
        check(near(a_seconds(e, r), 100.0) and a_seconds(e, dict(r, arm="cap")) is None, "a_seconds: the adaptive twin's seconds times the static / adaptive ratio of the cell's noop; None without a sidecar")
        e_no = _st_env(sidecar_seconds=lambda sub, sym, arm, era: {"t514": 200.0}.get(sub) if arm == "cap2" else None)
        check(near(a_seconds(e_no, r), 200.0), "a_seconds: ratio 1.0 where the cell has no S1e noop")
        e_s = _st_env(sidecar_seconds=lambda sub, sym, arm, era: 321.0 if sub == "s19" else None)
        check(b_seconds(e_s, {"static": True, "sym": "A", "parent": "f_x", "arm": "mdp_x", "era": "mid"}) == 321.0 and b_seconds(e_s, {"static": False, "sym": "A", "parent": "f_x", "arm": "mdp_x", "era": "mid"}) is None
              and b_seconds(_st_env(sidecar_seconds=lambda *a: None), {"static": True, "sym": "A", "parent": "f_x", "arm": "mdp_x", "era": "mid"}) is None, "b_seconds: static rows read the s19 sidecar of the parent, adaptive rows have none")
        check(row_seconds(e, r) == a_seconds(e, r) and row_seconds(e_s, {"kind": KIND_B, "static": True, "sym": "A", "parent": "f_x", "arm": "mdp_x", "era": "mid"}) == 321.0, "row_seconds dispatches on the kind of the row")
        outs = []
        e_c = _st_env(out=outs.append)
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            write_json(rows, PLAN_PATH["arms"])
            write_json(_st_mid_rows(_st_env(cands=_st_cands()))[1], PLAN_PATH["mid"])
            check(cmd_cost(e_c) == 0 and any("CHAIN WALL TIME" in o for o in outs) and any("plan arms" in o for o in outs), "cmd_cost prints the tables and the chain wall time from the plan files")
            outs.clear()
            check(cmd_progress(e_c) == 0 and any("stage 1 0 of 14" in o for o in outs) and any("stage 3 0 of 2" in o for o in outs), "cmd_progress counts the documents written per stage: %s" % outs[:2])
            outs.clear()
            check(cmd_progress(_st_env(out=outs.append, written=lambda j: "/x")) == 0 and any("stage 2 43 of 43" in o for o in outs), "cmd_progress: a written document counts")


def _st_commands(check, near) -> None:
    with _st_world(), _st_rules_on():
        outs = []
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env = _st_env(out=outs.append)
            check(cmd_plan(env, "arms", False) == 0 and not os.path.exists(PLAN_PATH["arms"]) and any("plan arms: " in o for o in outs) and any("lint: 0 problems" in o for o in outs), "cmd_plan without --write prints the plan and the lint and writes nothing")
            check(cmd_plan(env, "arms", True) == 0 and len(S1.load_plan(PLAN_PATH["arms"])) == 57 and any("plan written" in o for o in outs) and any("documented refusals written" in o and "28 documents" in o for o in outs) and len(load_json(REFUSED_PATH)) == 28, "cmd_plan --write writes the 57 rows of a clean plan and the 28 documented refusals")
            envb = _st_env(out=outs.append, problems=lambda sym, cfg: ["bad"])
            os.remove(PLAN_PATH["arms"])
            check(cmd_plan(envb, "arms", True) == 2 and not os.path.exists(PLAN_PATH["arms"]) and any("PROBLEM" in o for o in outs), "cmd_plan --write refuses a plan whose lint finds a problem and writes no file")
            envm = _st_env(out=outs.append, cands=_st_cands())
            check(cmd_check_plan(env, "arms") == 2 and any("is missing" in o for o in outs), "cmd_check_plan: no plan file -> exit 2 with the command to run")
            cmd_plan(env, "arms", True)
            outs.clear()
            check(cmd_check_plan(env, "arms") == 0 and any("lint: 0 problems" in o for o in outs), "cmd_check_plan: the written plan is clean and equals the plan the documents give now")
            rows = S1.load_plan(PLAN_PATH["arms"])
            rows2 = _st_mut(rows, lambda r: r["arm"] == "cap2", config_patch=dict(_st_patch("cap2"), max_open_orders_base_buy=13))
            write_json(rows2, PLAN_PATH["arms"])
            outs.clear()
            check(cmd_check_plan(env, "arms") == 2 and any("differs from the rebuilt one in config_patch" in o for o in outs), "cmd_check_plan: a plan that differs from the one the rules give now is refused, the field named")
            write_json(_st_mid_rows(envm)[1], PLAN_PATH["mid"])
            outs.clear()
            check(cmd_check_plan(envm, "mid") == 0, "cmd_check_plan: plan mid of the small world is clean")
    check(len(build_obj(_st_env(), "arms")[0]) == 57, "build_obj builds plan arms")
    try:
        build_obj(_st_env(), "nope")
        check(False, "build_obj refuses an unknown plan")
    except SystemExit:
        check(True, "build_obj refuses an unknown plan")


def _st_launch(check, near) -> None:
    with _st_world():
        outs, calls = [], []
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env = _st_env(out=outs.append)
            check(cmd_launch(env, "arms") == 2 and any("is missing" in o for o in outs), "cmd_launch: no plan file -> exit 2")
            rows = build_arms(env)[0]
            write_json(rows, PLAN_PATH["arms"])

            def launcher(path, stage, era, farm=None, dry=False, hooks=None):
                calls.append({"path": path, "stage": stage, "era": era, "farm": farm, "dry": dry, "hooks": hooks, "sub": "t619sa" in S1.SUB.values(), "pair": "NZDUSD" in S1.PAIRS})
                return 0
            farm = object()
            env_no = _st_env(out=outs.append, farm=farm, wait_for_memory=lambda f, g, s, sleep=None, clock=None, out=None: (False, 12.0))
            check(cmd_launch(env_no, "arms", 2, "early", False, 1.0, launcher) == 3 and not calls and any("REFUSED: MemAvailable 12.0 GB" in o for o in outs), "cmd_launch: under 70 GB MemAvailable -> exit 3, the launcher is not called")
            seen = []
            env_ok = _st_env(out=outs.append, farm=farm, wait_for_memory=lambda f, g, s, sleep=None, clock=None, out=None: (seen.append((g, s)) or True, 99.5))
            check(cmd_launch(env_ok, "arms", 2, "early", True, 2.0, launcher) == 0 and len(calls) == 1, "cmd_launch: with the memory the launcher runs")
            c = calls[0]
            check(c["path"] == PLAN_PATH["arms"] and c["stage"] == 2 and c["era"] == "early" and c["dry"] is True and c["farm"] is farm and seen == [(MIN_AVAIL_GB, 7200.0)], "cmd_launch hands the plan, stage, era, dry flag and the farm to the launcher and waits wait-hours for 70 GB")
            check(c["sub"] and c["pair"], "cmd_launch widens the lint's sub and pair lists for the duration of the launch")
            check(c["hooks"]["make_jobs"] is jobs_of and c["hooks"]["lint"](rows)["n"] == 57 and (S1.SUB.get("s1a") == "s1a" and "t619sa" not in S1.SUB.values()), "the launcher's lint hook is this module's lint; the lists are put back afterwards")


def _st_row(arms_rows, sym, era, arm):
    return next(r for r in arms_rows if (r["sym"], r["era"], r["arm"]) == (sym, era, arm))


def _st_good_doc(row, cycles=None, **kw):
    patch, _a = W.effective_patch(row["config_patch"], row["arm"], row["static"])
    d = _st_doc(cycles if cycles is not None else [_st_cy(1, 3 + k % 5, profit=float(k)) for k in range(30)], patch=patch, static=row["static"], arm=row["arm"], ticks=row.get("old_ticks", 1000), catalog=row["catalog"], run_id=row["run_id"], **kw)
    return d


def _st_judge(check, near) -> None:
    with _st_world():
        env, rows = _st_arm_rows()
        r = _st_row(rows, "EURCAD", "early", "noop")
        ref = _st_doc([_st_cy(1, 3 + k % 5, profit=float(k)) for k in range(30)])
        good = _st_good_doc(r, cycles=[_st_cy(1, 3 + k % 5, profit=float(k)) for k in range(30)] + [_st_cy(-1, 9)] * 5)
        j = judge_mini("M1", r, good, {"wall_s": 99.0, "maxrss_mb": 9100.0}, ref, "the adaptive noop", must_differ=True)
        check(j["ok"] and j["fail"] == [] and j["wall_s"] == 99.0 and j["maxrss_mb"] == 9100.0 and j["n_cycles"] == 35 and j["cmp"]["n_differ"] == 5, "judge_mini: a good document passes, the sidecar numbers and the cycle comparison are carried")
        check(not judge_mini("M1", r, None, None, ref, "x")["ok"] and judge_mini("M1", r, None, None, ref, "x")["fail"] == ["no farm document"], "judge_mini: no document -> FAIL 'no farm document'")
        bad_patch = dict(good, config_patch={"max_spread": 51, "use_adx_gate": False})
        check(any("config_patch differs" in f for f in judge_mini("M1", r, bad_patch, None, ref, "x")["fail"]), "judge_mini: a patch that is not the asked one fails")
        no_gate = dict(good, config_patch={"max_spread": 50})
        jj = judge_mini("M1", r, no_gate, None, ref, "x")
        check(any("config_patch differs" in f for f in jj["fail"]), "judge_mini: a static document without use_adx_gate False is not the asked patch")
        gate_true = dict(good, config_patch={"max_spread": 50, "use_adx_gate": True})
        check(any("use_adx_gate is not False" in f for f in judge_mini("M1", r, gate_true, None, ref, "x")["fail"]), "judge_mini: use_adx_gate True in a static document fails by name")
        check(any("static / driver / swap" in f for f in judge_mini("M1", r, dict(good, static=False), None, ref, "x")["fail"]), "judge_mini: static False fails")
        check(any("static / driver / swap" in f for f in judge_mini("M1", r, dict(good, driver="interleaved"), None, ref, "x")["fail"]), "judge_mini: a wrong driver fails")
        check(any("static / driver / swap" in f for f in judge_mini("M1", r, dict(good, swap="off"), None, ref, "x")["fail"]), "judge_mini: swap off fails")
        check(any("ran on" in f for f in judge_mini("M1", r, dict(good, catalog="OTHER"), None, ref, "x")["fail"]), "judge_mini: another champion card fails")
        check(any("the tape differs" in f for f in judge_mini("M1", r, dict(good, ticks=1), None, ref, "x")["fail"]), "judge_mini: a tick count that is not the saved document's fails")
        check(not any("the tape differs" in f for f in judge_mini("M1", dict(r, old_ticks=None), dict(good, ticks=1), None, ref, "x")["fail"]), "judge_mini: no recorded ticks, no tape check")
        check(any("reference document is not available" in f for f in judge_mini("M1", r, good, None, None, "the adaptive noop")["fail"]), "judge_mini: no reference -> FAIL")
        same = _st_good_doc(r, cycles=list(ref["cycles_raw"]))
        check(any("changed path did not fire" in f for f in judge_mini("M1", r, same, None, ref, "x", must_differ=True)["fail"]) and judge_mini("M1", r, same, None, ref, "x", must_differ=False)["ok"] and judge_mini("M1", r, same, None, ref, "x")["identical"], "judge_mini: identical to the reference fails only where the route must show")
        cyc100 = [_st_cy(1, 3, profit=float(k)) for k in range(100)]
        one = [dict(c) for c in cyc100]
        one[50] = _st_cy(1, 7, profit=-3.0)
        check(judge_mini("M1", r, _st_good_doc(r, cycles=one), None, _st_doc(cyc100), "x", must_differ=True)["ok"], "judge_mini: 1 of 100 positions differing meets the bar of 0.01")
        cyc101 = cyc100 + [_st_cy(1, 3, profit=100.0)]
        one101 = [dict(c) for c in cyc101]
        one101[50] = _st_cy(1, 7, profit=-3.0)
        check(not judge_mini("M1", r, _st_good_doc(r, cycles=one101), None, _st_doc(cyc101), "x", must_differ=True)["ok"], "judge_mini: 1 of 101 positions (0.0099) is under the bar")
        g = _st_row(rows, "EURCAD", "early", "cap2")
        jg = judge_mini("M2", g, _st_good_doc(g), None, ref, "its adaptive twin")
        check(jg["ok"] and "fires" not in jg, "judge_mini: a cap2 arm as M2 passes on the pipeline checks alone")
        check(judge_mini("M2", g, _st_good_doc(g, riskoff_stats={"fired_flatten": {}, "fired_drain": {}}), None, ref, "x")["ok"], "judge_mini: no riskoff fire is demanded of any job (the gate arms have no static twin)")
        je = judge_mini("M1", r, good, None, ref, "x", extra_ref=ref, extra_label="the S1e noop")
        check(any("against the S1e noop: DIFFERENT" in ln for ln in je["lines"]) and je["cmp2"]["n_differ"] == 5, "judge_mini: the second reference is a printed RESULT, never a failure")
        check(mini_exit([("M1", 0, 80.0)], [{"ok": True}], True) == 0 and mini_exit([("M1", 1, 80.0)], [{"ok": True}], True) == 1 and mini_exit([("M1", 0, 80.0)], [{"ok": False}], True) == 1
              and mini_exit([("M1", 0, 80.0)], [{"ok": True}], False) == 1 and mini_exit([], [], True) == 1 and mini_exit([("M1", 0, 1.0), ("M2", None, 1.0)], [{"ok": True}], True) == 1, "mini_exit: 0 only when every job ran, every judge passed and the cores agree")


def _st_picks(check, near) -> None:
    with _st_world(), _st_rules_on():
        env, arms = _st_arm_rows()
        _e, mid = _st_mid_rows(_st_env(cands=_st_cands()))
        peaks = {}
        for r in mid:
            if r["part"] == "mid_s_arm":
                peaks[(r["sym"], r["arm"])] = 20000.0 + 100.0 * len(peaks)
        peak_of = lambda r: peaks.get((r["sym"], r["arm"]))                                              # noqa: E731
        picked = pick_mini(arms, mid, peak_of)
        tags = [t for t, _r, _w in picked]
        check(tags == list(MINI_TAGS) and len({id(r) for _t, r, _w in picked}) == 7, "pick_mini: seven distinct rows tagged M1..M7")
        by = dict((t, r) for t, r, _w in picked)
        early_ctl = [r for r in arms if r["part"] == "tw_ctl" and r["era"] == "early" and r.get("s1e")]
        top = max(r["old_cycles"] for r in early_ctl)
        check(by["M1"]["old_cycles"] == top and by["M1"]["part"] == "tw_ctl" and by["M1"]["era"] == "early", "pick_mini M1: the early control with the most saved cycles among those with an S1e document")
        rel_ch = lambda r: abs(r["old_cycles"] - _st_row(arms, r["sym"], r["era"], A_CONTROL)["old_cycles"]) / float(_st_row(arms, r["sym"], r["era"], A_CONTROL)["old_cycles"])      # noqa: E731
        dep = [r for r in arms if r["part"] == "tw_arm" and r["era"] == "early" and r["arm"] in K.DEPTH]
        check(by["M3"]["arm"] in K.DEPTH and by["M3"]["era"] == "early" and near(rel_ch(by["M3"]), max(rel_ch(r) for r in dep)), "pick_mini M3: the early ladder-cap arm with the largest relative change of saved cycles")
        cap2s = [r for r in arms if r["part"] == "tw_arm" and r["era"] == "early" and r["arm"] == "cap2" and r["sym"] != by["M3"]["sym"]]
        check(by["M2"]["arm"] == "cap2" and by["M2"]["era"] == "early" and by["M2"]["part"] == "tw_arm" and by["M2"]["sym"] != by["M3"]["sym"] and near(rel_ch(by["M2"]), max(rel_ch(r) for r in cap2s)), "pick_mini M2: the early cap2 arm of ANOTHER pair than M3 with the largest relative change of saved cycles")
        check((by["M4"]["sym"], by["M4"]["era"], by["M4"]["arm"]) == ("NZDUSD", "early", "noop") and (by["M5"]["sym"], by["M5"]["era"], by["M5"]["arm"]) == ("NZDUSD", "early", "pause"), "pick_mini M4 / M5: the NZDUSD early control and its pause arm")
        sm = min(peaks.values())
        check(by["M6"]["part"] == "mid_s_arm" and peaks[(by["M6"]["sym"], by["M6"]["arm"])] == sm and by["M7"]["part"].startswith("mid_s_ctl") and (by["M7"]["sym"], by["M7"]["arm"]) == (by["M6"]["sym"], by["M6"]["parent"]), "pick_mini M6 / M7: the static arm of the smallest measured peak and its parent row")
        check(all(w for _t, _r, w in picked) and picked[0][2].endswith("saved cycles)") and "M3" in MINI_WHAT, "every pick says what it proves")
        tie = pick_mini(arms, mid, lambda r: 1.0)
        check(tie[5][1] is next(r for r in mid if r["part"] == "mid_s_arm"), "pick_mini M6: a tie in the peak goes to the first static arm in plan order")
        nopk = pick_mini(arms, mid, lambda r: None)
        check(nopk[5][1] is next(r for r in mid if r["part"] == "mid_s_arm"), "pick_mini M6: arms with no measured peak are ranked last, the first in plan order is taken")
        tie1 = pick_mini([dict(r, old_cycles=100) if r["part"] == "tw_ctl" else r for r in arms], mid, peak_of)
        first = next(r for r in arms if r["part"] == "tw_ctl" and r["era"] == "early" and r.get("s1e"))
        check(tie1[0][1]["sym"] == first["sym"], "pick_mini M1: equal cycle counts -> the first control in plan order")
        for label, a_, m_, text in (("no S1e control", [dict(r, s1e=None) for r in arms], mid, "no early control with an S1e"), ("no cap2 arm outside the pair of M3", [r for r in arms if r["arm"] != "cap2"], mid, "no early cap2 arm outside the pair"),
                                    ("no ladder arm", [r for r in arms if r["arm"] not in K.DEPTH], mid, "no early ladder-cap arm"), ("no NZDUSD pause", [r for r in arms if r["arm"] != "pause"], mid, "no NZDUSD early control or pause"),
                                    ("no static mid arm", arms, [r for r in mid if r["part"] != "mid_s_arm"], "holds no static arm"), ("no parent row", arms, [r for r in mid if not r["part"].startswith("mid_s_ctl")], "is not in plan mid")):
            try:
                pick_mini(a_, m_, peak_of)
                check(False, "pick_mini refuses %s" % label)
            except SystemExit as e:
                check(text in str(e), "pick_mini refuses %s (%s)" % (label, e))
        check(peak_of_factory(_st_env(read_meta=lambda p: {"maxrss_mb": 17000.0} if "s19" in p else None))({"sym": "A", "parent": "f_x", "arm": "mdp_x", "era": "mid"}) == 17000.0
              and peak_of_factory(_st_env(read_meta=lambda p: None))({"sym": "A", "parent": "f_x", "arm": "mdp_x", "era": "mid"}) is None, "peak_of_factory reads the s19 sidecar of the parent, None without one")


_ST_BASE = [_st_cy(1, 3 + k % 5, profit=float(k)) for k in range(120)]
_ST_STATIC = _ST_BASE + [_st_cy(-1, 9, profit=-1.0 * k) for k in range(15)]


def _st_mini_world(td, **over):
    """(env, store, calls): a fake farm.  The store holds the adaptive twins and the S1e documents of the plan; run_jobs writes a document per job (a static noop with 15 more cycles than the adaptive one, an arm with 3 more,
    no riskoff stats: the gate arms have no static twin) and records every call."""
    outs, calls = [], []
    store = {}
    env = _st_env(out=outs.append, cands=_st_cands())
    _e, arms = _st_arm_rows(env)
    _e2, mid = _st_mid_rows(env)
    write_json(arms, PLAN_PATH["arms"])
    write_json(mid, PLAN_PATH["mid"])
    for r in arms:
        d0, d1 = T14.era_window(r["era"])
        store[T14.farm_doc_path(SUB_ADAPTIVE_TWIN, r["sym"], r["arm"], d0, d1)] = _st_doc(list(_ST_BASE), arm=r["arm"])
        if r["role"] == "control" and r.get("s1e"):
            store[T14.farm_doc_path(SUB_S1E, r["sym"], "noop", d0, d1)] = _st_doc(list(_ST_STATIC), arm="noop", static=True)

    def key(j):
        patch, arm = W.effective_patch(j["config_patch"], j["arm"], j["static"])
        return T14.farm_doc_path(j["sub"], j["sym"], arm, j["d0"], j["d1"])

    def make(j):
        patch, arm = W.effective_patch(j["config_patch"], j["arm"], j["static"])
        cy = list(_ST_STATIC) if j["arm"] in ("noop", "") or j["arm"].startswith(("f_", "mdp_")) else list(_ST_STATIC) + [_st_cy(1, 12, profit=5.0)] * 3
        d = _st_doc(cy, patch=patch, static=j["static"], arm=arm, ticks=5000 + len(j["sym"]), catalog=j["catalog"], run_id=j["run_id"])
        return d

    def run_jobs(jobs, out):
        calls.append([j["key"] for j in jobs])
        for j in jobs:
            store[key(j)] = make(j)
        return 0
    mem_calls = []
    kw = dict(out=outs.append, farm=object(), read_doc=lambda p: store.get(p), read_meta=lambda p: {"wall_s": 120.0, "maxrss_mb": 9000.0} if p in store else None, run_jobs=run_jobs,
              written=lambda j: key(j) if key(j) in store else None, wait_for_memory=lambda f, g, s, sleep=None, clock=None, out=None: (mem_calls.append(g) or True, 100.0), check_code=lambda: 0, farm_core=lambda f: EXPECT_CORE,
              local_core=lambda: EXPECT_CORE, tree_fn=lambda: "treedigest12", cands=_st_cands(), exists=lambda p: True)
    kw.update(over)
    env = _st_env(**kw)
    picked = pick_mini(arms, mid, peak_of_factory(env))
    m7 = dict((t, r) for t, r, _w in picked)["M7"]
    sp = b_second_path(env, m7)
    store[sp] = _st_doc(list(_ST_STATIC), static=True)
    return env, store, calls, outs, mem_calls


def _st_mini(check, near) -> None:
    with _st_world(), _st_rules_on():
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env, store, calls, outs, mem_calls = _st_mini_world(td)
            rc = cmd_mini(env, False, 6.0)
            text = open(MINI_REPORT, encoding="utf-8").read()
            check(rc == 0 and "SUMMARY: 7 of 7 jobs PASS; failed: none" in text, "cmd_mini: a clean run -> exit 0 and the summary line the chain guard looks for: %s" % [ln for ln in text.splitlines() if ln.startswith("SUMMARY")])
            check(len(calls) == 7 and all(len(c) == 1 for c in calls) and len(mem_calls) == 7 and all(g == MIN_AVAIL_GB for g in mem_calls), "cmd_mini: seven jobs, ONE at a time, each after a memory reading against 70 GB")
            check(text.splitlines()[1].startswith(PROV + ": written") and "script md5" in text.splitlines()[1] and MINI_PRED in text and "PLAIN LANGUAGE" in text and "ДОГАДКА" in text, "the report starts with the title and the provenance line, quotes the prediction and ends with the plain paragraph")
            check(all(("M%d " % i) in text for i in range(1, 8)) and text.count(": PASS") == 7, "all seven jobs are in the report, each PASS")
            check("against the S1e static noop: IDENTICAL" in text and "against the ADAPTIVE noop of the cell" in text and "riskoff fires" not in text, "the results are printed: the S1e comparison, the route comparison; no riskoff line (no gate arm in the mini-run)")
            st = json.load(open(STATE_PATH, encoding="utf-8"))
            check(set(st["mem"]) == set(MINI_TAGS) and st["plan"].startswith("mini/"), "the memory readings of all seven starts are kept under the plan key")
            check("core_sha256[:8] local 41c36b9f, farm 41c36b9f" in text and "HIT" in text, "the core line names both cores and the predicted one")
            n = len(calls)
            outs.clear()
            check(cmd_mini(env, False, 6.0) == 0 and len(calls) == n and sum(1 for o in outs if "already written" in o) == 7, "cmd_mini: a second invocation starts nothing (resume by key) and still passes")
            outs.clear()
            check(cmd_mini(env, True) == 0 and sum(1 for o in outs if "state: DONE" in o) == 7 and any("proves:" in o for o in outs), "cmd_mini --dry: the picks, what each proves and that each is DONE")
            # a wrong farm core
            env_c, _s, _c, _o, _m = _st_mini_world(td, farm_core=lambda f: "deadbeef")
            rc = cmd_mini(env_c, False, 6.0)
            t2 = open(MINI_REPORT, encoding="utf-8").read()
            check(rc == 1 and "SUMMARY: not a clean mini-run (farm core differs from the local core)" in t2, "cmd_mini: a farm core that is not the local one -> exit 1 and no clean summary")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env_g, _s, calls, outs, _m = _st_mini_world(td, local_core=lambda: "00000000")
            check(cmd_mini(env_g, False, 1.0) == 4 and calls == [] and any("REFUSED: the local core is 00000000" in o for o in outs), "cmd_mini: a local core that is not the predicted one -> exit 4 before any job")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env_k, _s, calls, outs, _m = _st_mini_world(td, check_code=lambda: 3)
            check(cmd_mini(env_k, False, 1.0) == 4 and calls == [] and any("--check-code of t614_farm_hist exited 3" in o for o in outs), "cmd_mini: the farm code differing from this tree -> exit 4 before any job")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            seq = []
            env_m, _s, calls, outs, _m = _st_mini_world(td, wait_for_memory=lambda f, g, s, sleep=None, clock=None, out=None: (len(seq.append(1) or seq) < 2, 12.0 if len(seq) >= 2 else 99.0))
            rc = cmd_mini(env_m, False, 0.0)
            t3 = open(MINI_REPORT, encoding="utf-8").read()
            check(rc == 1 and len(calls) == 1 and "SUMMARY: 1 of 7 jobs PASS" in t3 and "M2 not started: MemAvailable 12.0 GB" in "\n".join(outs), "cmd_mini: the farm without 70 GB stops the flow after the first job; the report says 1 of 7 and the chain guard will not see 7 of 7")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env_r, _s, calls, outs, _m = _st_mini_world(td, local_core=lambda: "00000000", check_code=lambda: 9, farm_core=lambda f: (_ for _ in ()).throw(AssertionError("the farm was asked")))
            rc = cmd_mini(env_r, False, 0.0, True)
            check(calls == [] and rc == 1, "cmd_mini --report-only starts nothing and never asks the farm (the report is not a clean one)")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env_f, store, calls, outs, _m = _st_mini_world(td)
            arms = S1.load_plan(PLAN_PATH["arms"])
            m1 = dict((t, r) for t, r, _w in pick_mini(arms, S1.load_plan(PLAN_PATH["mid"]), lambda r: None))["M1"]
            d0, d1 = T14.era_window(m1["era"])
            store[T14.farm_doc_path(SUB_ADAPTIVE_TWIN, m1["sym"], "noop", d0, d1)] = _st_doc(list(_ST_STATIC))
            rc = cmd_mini(env_f, False, 6.0)
            t4 = open(MINI_REPORT, encoding="utf-8").read()
            check(rc == 1 and "SUMMARY: 6 of 7 jobs PASS" in t4 and "M1 (" in t4.split("SUMMARY")[1].split("\n")[0], "cmd_mini: a static noop identical to the adaptive noop FAILS M1 (the route did not fire) and the summary names it")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env_x = _st_env(out=lambda m: None)
            check(cmd_mini(env_x, False, 1.0) == 2, "cmd_mini: no plan files -> exit 2")
            env_l, _s, calls, outs, _m = _st_mini_world(td, problems=lambda sym, cfg: ["bad"])
            check(cmd_mini(env_l, False, 1.0) == 2 and calls == [] and any("PROBLEM" in o for o in outs), "cmd_mini: a lint problem -> exit 2 before any job")
        res = [{"tag": "M1", "part": "tw_ctl", "sym": "A", "era": "early", "arm": "noop", "ok": True, "fail": [], "lines": [], "wall_s": 100.0, "maxrss_mb": 9000.0, "n_cycles": 5},
               {"tag": "M2", "part": "tw_arm", "sym": "A", "era": "early", "arm": "cap2", "ok": False, "fail": ["x broke"], "lines": ["    line"], "wall_s": None, "maxrss_mb": None, "n_cycles": 4}]
        txt = render_mini(res, {"when": "t", "md5": "m", "tree": "tr", "check_rc": 0, "plan_sha": "p", "why": {"M1": "w1", "M2": "w2"}, "mem": {"M1": 99.5}, "core": "core line", "needle_ok": True})
        check("SUMMARY: 1 of 2 jobs PASS; failed: M2 (x broke)" in txt and "FAIL: x broke" in txt and "99.5 GB" in txt and "not read in this invocation" in txt and "farm wall time per job (s): M1 100" in txt, "render_mini: the summary lists the failed job with its first reason; a job finished by an earlier invocation says so")
        txt2 = render_mini(res[:1], {"when": "t", "md5": "m", "tree": "tr", "check_rc": None, "plan_sha": "p", "why": {}, "mem": {}, "core": "c", "needle_ok": False, "not_clean": "report-only reading"})
        check("SUMMARY: not a clean mini-run (report-only reading); 1 of 1 jobs judged ok" in txt2, "render_mini: a report-only or core-mismatch run never prints the clean summary line")


def _st_units(check, near) -> None:
    fake = {"income": 130.0, "floor": 50.0, "trades": 7, "closed": 100.0, "terminal": 30.0}
    with _st_patched(T, window_epochs=lambda era: (0, int(2 * T508._YEAR))), _st_patched(K, adjusted_leg=lambda doc, a, b: {"hours": [], "cycles": []}), _st_patched(T508, measure=lambda leg: dict(fake)):
        m = money_of_doc({"riskoff_stats": {"fired_flatten": {"a": 1}, "fired_drain": {"b": 2}}}, "early")
        check(near(m["yearly"], 1.3) and m["income"] == 130.0 and m["closed_m"] == 100.0 and m["terminal"] == 30.0 and m["trades"] == 7 and near(m["years"], 2.0) and m["fires"] == 3, "money_of_doc: income = closed + terminal, yearly = income per year per floor, fires over both kinds")
        check(money_of_doc({}, "early")["fires"] is None, "money_of_doc: a document without riskoff stats has no fire count")
        fake["floor"] = 0.0
        check(money_of_doc({}, "early")["yearly"] is None, "money_of_doc: a zero floor gives no yearly ratio (never a division)")
        fake["floor"] = 50.0
    seen = {}

    def fake_load(path, sym, era, base, money, cache_dir, **kw):
        seen.update(path=path, money=money, cache_dir=cache_dir, kw=kw)
        return None if path == "none" else {"closed": 100.0, "terminal": 30.0, "closed_m": 90.0, "income": 120.0, "n365": 1}
    with _st_patched(S1, load_unit=fake_load):
        u = load_unit("p", "EURCAD", "early", {}, "/cache")
        check(u["endmark"] == 30.0 and u["drain"] == -10.0 and seen["money"] is True and seen["cache_dir"] == "/cache" and seen["kw"]["money_fn"] is money_of_doc and len(seen["kw"]["fp"]) == 12, "load_unit: the end mark is the terminal, the drain is closed_m minus the cycle-closed profit, the cache and the money function are this module's")
        check(load_unit("none", "EURCAD", "early", {}) is None, "load_unit: a document that cannot be read gives None")
        load_unit("p", "EURCAD", "early", {})
        check(seen["cache_dir"] == UNIT_DIR, "load_unit: the default cache is the module's own directory")
    check(len(unit_fp()) == 12, "unit_fp is 12 hex characters")
    check(block_n({"blocks": {"2010H1": [3, 100.0]}}, "2010H1") == 3 and block_n({"blocks": {}}, "2010H1") == 0 and block_n({}, "x") == 0, "block_n reads the baskets that opened in a half-year, 0 where there is none")
    c = _st_unit("A", "early", yearly=0.10, closed=800.0, drain=0.0, endmark=200.0, income=1000.0, floor=100.0, trades=50, n365=2, stuck=100.0)
    a = _st_unit("A", "early", yearly=0.20, closed=700.0, drain=-50.0, endmark=450.0, income=1100.0, floor=80.0, trades=75, n365=1, stuck=60.0)
    d = money_diff(a, c)
    check(d["d_closed"] == -100.0 and d["d_drain"] == -50.0 and d["d_end"] == 250.0 and d["d_income"] == 100.0 and near(d["floor_x"], 0.8) and near(d["trades_x"], 1.5) and d["word"] == "win"
          and d["n365_ctl"] == 2 and d["n365_arm"] == 1 and d["stuck_ctl"] == 100.0 and d["stuck_arm"] == 60.0, "money_diff: closed, drain and end mark as differences that sum to the income difference, floor and trades as ratios, the word")
    check(d["d_closed"] + d["d_drain"] + d["d_end"] == d["d_income"], "money_diff: the three parts add up to the change of income")
    check(money_diff(c, a)["word"] == "loss" and money_diff(c, dict(c))["word"] == "tie", "money_diff: the mirror is a loss, an equal arm a tie")
    check(money_diff(a, dict(c, floor=0.0))["floor_x"] is None and money_diff(a, dict(c, trades=0))["trades_x"] is None, "money_diff: a zero floor or zero trades gives no ratio")
    check(money_diff(dict(a, yearly=None), c)["word"] is None, "money_diff: no yearly ratio, no word")


def _st_unit(sym, era, **kw) -> dict:
    u = {"sym": sym, "era": era, "yearly": 0.10, "income": 1000.0, "closed": 800.0, "drain": 0.0, "endmark": 200.0, "floor": 100.0, "trades": 50, "n365": 2, "stuck": 100.0, "blocks": {}, "n_cyc": 60}
    u.update(kw)
    return u


_ST_ROWS = {}


def _st_scene(s_arm=None, a_arm=None, s_ctl=None, a_ctl=None, cmp_e1=None, missing=0, full=True) -> dict:
    """Synthetic documents for the rows: base units with overrides per (sym, era, arm) (a callable returning a dict, None for the base unit).  By default the 85 rows of the OLD plan (the gate arms included: they pin the
    thresholds of the logic that scores gF / gH items); with `full=False` the 57 rows a command really plans (14 controls + 43 arms that have a static twin)."""
    if "rows" not in _ST_ROWS:
        _ST_ROWS["rows"] = _st_arm_rows(full=True)[1]
    if not full and "rows57" not in _ST_ROWS:
        _ST_ROWS["rows57"] = _st_arm_rows(full=False)[1]
    rows = _ST_ROWS["rows"] if full else _ST_ROWS["rows57"]
    data = {"rows": rows, "su": {}, "au": {}, "e1": {}, "cmp_e1": cmp_e1 if cmp_e1 is not None else {}, "cmp_route": {}, "missing": collections.Counter({"static": missing})}
    for r in rows:
        k = (r["sym"], r["era"], r["arm"])
        ctl = r["arm"] == A_CONTROL
        fs, fa = (s_ctl, a_ctl) if ctl else (s_arm, a_arm)
        data["su"][k] = _st_unit(r["sym"], r["era"], **((fs(r["sym"], r["era"], r["arm"]) if fs else None) or {}))
        data["au"][k] = _st_unit(r["sym"], r["era"], **((fa(r["sym"], r["era"], r["arm"]) if fa else None) or {}))
    return data


def _st_items(**kw) -> dict:
    data = _st_scene(**kw)
    recs = a_records(data)
    return dict((it["id"], it) for it in a_items(data, recs, amended=False))


def _st_items57(**kw) -> dict:
    """The A items on the 57-row plan exactly as a command scores them (the amendment of 28.10 in force: the items that need a gF / gH document are NOT SCORABLE)."""
    data = _st_scene(full=False, **kw)
    return dict((it["id"], it) for it in a_items(data, a_records(data)))


_W, _L, _T = {"yearly": 0.20}, {"yearly": 0.05}, {}


def _st_nth(arm_set, n, first, rest):
    """An override: the first n cells of the arms in `arm_set` (plan order) get `first`, the others `rest`."""
    if "rows" not in _ST_ROWS:                                                  # a section may ask for an override before it builds its first scene
        _ST_ROWS["rows"] = _st_arm_rows(full=True)[1]
    rows = _ST_ROWS["rows"]
    order = [(r["sym"], r["era"], r["arm"]) for r in rows if r["arm"] in arm_set]
    idx = dict((k, i) for i, k in enumerate(order))
    return lambda sym, era, arm: (first if idx[(sym, era, arm)] < n else rest) if (sym, era, arm) in idx else rest


def _st_records(check, near) -> None:
    with _st_world():
        it = _st_items()
        check(sorted(it) == sorted([117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 140, 141, 143]) and all(v["p"] == PROB[i] and v["text"] == PRED_TEXT[i] for i, v in it.items()), "a_items scores exactly the A items (the 16 of the original block and the amendment items (141), (143)), each with its written probability and text")
        s = _st_scene()
        recs = a_records(s)
        check(len(recs) == 71 and all(r["static"]["word"] == "tie" and r["agree"] is True for r in recs), "a_records: 71 arm records, equal units -> ties that agree")
        check(a_records(dict(s, su=dict((k, (None if k[2] == "cap" else v)) for k, v in s["su"].items())))[0]["static"] is None, "a_records: a missing static document gives no static record (None), not a crash")
        # (117) the S1e controls
        ks = [(sym, era, A_CONTROL) for sym in A_LEGS if sym != "NZDUSD" for era in ERAS]
        mk = lambda n: dict((k, {"identical": i < n, "n_differ": 0 if i < n else 3, "n_moved": 0 if i < n else 3}) for i, k in enumerate(ks))          # noqa: E731
        check(_st_items(cmp_e1=mk(11))[117]["hit"] is True and _st_items(cmp_e1=mk(10))[117]["hit"] is False and _st_items(cmp_e1={})[117]["hit"] is None, "(117): 11 of 12 identical hits, 10 misses, none is NOT SCORABLE")
        check(_st_items(cmp_e1=mk(11))[117]["alts"] != [] and "12" in _st_items(cmp_e1=mk(11))[117]["value"], "(117): the differing cells are listed")
        # (118) static controls hold more baskets
        def ctl_n(legs_more, sub_leg=None):
            def f(sym, era, arm):
                if sym in legs_more:
                    return {"n365": 3}
                if sym == sub_leg:
                    return {"n365": 0}
                return {"n365": 2}
            return f
        a1 = lambda sym, era, arm: {"n365": 2}                                                                                    # noqa: E731
        legs4 = ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF")
        check(_st_items(s_ctl=ctl_n(legs4), a_ctl=a1)[118]["hit"] is True, "(118): static controls above the adaptive ones in 4 legs and in total -> HIT")
        check(_st_items(s_ctl=ctl_n(legs4[:3]), a_ctl=lambda sym, era, arm: {"n365": 2})[118]["hit"] is False, "(118): 3 legs above -> MISS")
        check(_st_items(s_ctl=lambda sym, era, arm: {"n365": 3 if sym in legs4 else 0}, a_ctl=lambda sym, era, arm: {"n365": 2})[118]["hit"] is False, "(118): 4 legs above but the pooled total not above (24 against 28) -> MISS")
        # (119) the route changes the parent
        nm = lambda n: (lambda sym, era, arm: {"yearly": 0.30} if _st_ctl_index(sym, era) < n else None)                          # noqa: E731
        check(_st_items(s_ctl=nm(8))[119]["hit"] is True and _st_items(s_ctl=nm(7))[119]["hit"] is False, "(119): 8 of 14 control ratios outside the tie band hits, 7 misses")
        check(_st_items(s_ctl=lambda sym, era, arm: {"yearly": 0.1004})[119]["hit"] is False, "(119): a ratio inside the band (0.1004 against 0.10) is a tie, not a change of the parent")
        # (120) the words
        arms = tuple(A_ARMS)
        check(_st_items(s_arm=_st_nth(arms, 26, _W, _T))[120]["hit"] is True and _st_items(s_arm=_st_nth(arms, 27, _W, _T))[120]["hit"] is False, "(120): 45 of 71 equal words hit, 44 miss")
        # (121) the ladder-cap arms win
        capset = ("cap", "cap2", "cap3")
        check(_st_items(s_arm=_st_nth(capset, 20, _W, _T))[121]["hit"] is True and _st_items(s_arm=_st_nth(capset, 19, _W, _T))[121]["hit"] is False, "(121): 20 of 41 cap wins hit, 19 miss")
        # (122) the gate arms lose
        def gate(nf, nh):
            f, h = _st_nth(("gF",), nf, _L, _T), _st_nth(("gH",), nh, _L, _T)
            return lambda sym, era, arm: f(sym, era, arm) if arm == "gF" else h(sym, era, arm) if arm == "gH" else None
        check(_st_items(s_arm=gate(8, 8))[122]["hit"] is True and _st_items(s_arm=gate(8, 7))[122]["hit"] is False and _st_items(s_arm=gate(7, 8))[122]["hit"] is False, "(122): 8 and 8 gate losses hit, 8 and 7 or 7 and 8 miss")
        # (123) (124) the signs per leg
        def legs_up(arm_name, n_up, up=0.06, down=-0.06):
            return lambda sym, era, arm: ({"yearly": 0.10 + (up if A_LEGS.index(sym) < n_up else down)} if arm == arm_name else None)
        both = lambda n2, n3: (lambda sym, era, arm: legs_up("cap2", n2)(sym, era, arm) or legs_up("cap3", n3)(sym, era, arm))      # noqa: E731
        check(_st_items(s_arm=both(5, 5))[123]["hit"] is True and _st_items(s_arm=both(5, 4))[123]["hit"] is False and _st_items(s_arm=both(4, 5))[123]["hit"] is False, "(123): cap2 and cap3 positive in 5 of 7 legs hit, 4 in one of them misses")
        check(_st_items(s_arm=legs_up("gF", 2))[124]["hit"] is True and _st_items(s_arm=legs_up("gF", 3))[124]["hit"] is False, "(124): gF negative in 5 of 7 legs hits (2 up), 4 (3 up) misses")
        # (125) (126) the floors
        fl = lambda arm_set, n: _st_nth(arm_set, n, {"floor": 90.0}, {"floor": 100.0})                                          # noqa: E731
        check(_st_items(s_arm=fl(("gF", "gH"), 20))[125]["hit"] is True and _st_items(s_arm=fl(("gF", "gH"), 19))[125]["hit"] is False, "(125): the gate floor below the control's in 20 of 28 cells hits, 19 misses")
        check(_st_items(s_arm=fl(capset, 33))[126]["hit"] is True and _st_items(s_arm=fl(capset, 32))[126]["hit"] is False, "(126): the cap floor below the control's in 33 of 41 cells hits, 32 misses")
        check(_st_items(s_arm=lambda sym, era, arm: {"floor": 99.95})[126]["hit"] is False, "(126): a floor ratio of 0.9995 is not below 0.999")
        # (127) the baskets of the gate arms
        def baskets(nf, nh):
            return lambda sym, era, arm: {"n365": nf} if arm == "gF" else {"n365": nh} if arm == "gH" else None
        check(_st_items(s_arm=baskets(1, 1))[127]["hit"] is True and _st_items(s_arm=baskets(2, 1))[127]["hit"] is False and _st_items(s_arm=baskets(1, 2))[127]["hit"] is False, "(127): gF at half the controls' baskets and gH below hit; gF at the controls' or gH level miss")
        # (128) the stuck days of cap3
        check(_st_items(s_arm=lambda sym, era, arm: {"stuck": 100.5} if arm == "cap3" else None)[128]["hit"] is True and _st_items(s_arm=lambda sym, era, arm: {"stuck": 100.0} if arm == "cap3" else None)[128]["hit"] is False, "(128): cap3 stuck days above the control's hit, equal miss")
        # (129) the drain column
        check(_st_items(s_arm=lambda sym, era, arm: {"drain": -5.0} if arm == "gH" else None)[129]["hit"] is True, "(129): a drain in gH cells only hits")
        check(_st_items(s_arm=lambda sym, era, arm: {"drain": -5.0} if arm in ("gH", "cap") else None)[129]["hit"] is False and _st_items()[129]["hit"] is False, "(129): a drain in another arm, or none in gH, misses")
        # (130) pause and tpause
        check(_st_items(s_arm=lambda sym, era, arm: _L if arm in ("pause", "tpause") else None)[130]["hit"] is True and _st_items(s_arm=lambda sym, era, arm: _L if arm == "pause" else None)[130]["hit"] is False, "(130): both pauses lose hits, one tie misses")
        # (131) the transfer count of the per-leg words
        def three(n_law):
            names = ("cap2", "cap3", "gF")[:n_law]
            return lambda sym, era, arm: {"yearly": 0.10 + 0.04} if arm in names else {"yearly": 0.10 + (0.04 if A_LEGS.index(sym) % 2 else -0.04)} if arm in ("cap2", "cap3", "gF") else None
        check(_st_items(s_arm=three(2))[131]["hit"] is True and _st_items(s_arm=three(3))[131]["hit"] is False, "(131): two arms keeping LAW or SIGN hits (at most 2), three misses")
        # (140) the gF removal without any one leg
        def removal(syms):
            return lambda sym, era, arm: {"n365": 1} if (arm == "gF" and sym in syms and era == "early") else None
        check(_st_items(s_arm=removal(("EURCAD", "GBPCAD")))[140]["hit"] is True and _st_items(s_arm=removal(("EURCAD",)))[140]["hit"] is False and _st_items()[140]["hit"] is None, "(140): removal in two legs survives each leg-out (HIT), in one leg does not (MISS), none is NOT SCORABLE")
        # the amendment of 28.10: the 57-row plan, the items (141) (143) and the NOT SCORABLE override
        s57 = _st_scene(full=False)
        r57 = a_records(s57)
        check(len(r57) == 43 and not any(r["arm"] in A_REFUSED_ARMS for r in r57) and collections.Counter(r["arm"] for r in r57) == A_BY_ARM, "a_records on the 57-row plan: 43 arm records (cap 13, cap2 14, cap3 14, pause 1, tpause 1), no gF / gH record")
        i57 = _st_items57()
        check(all(i57[i]["hit"] is None and i57[i].get("amended") is True and i57[i]["alts"] == [] and i57[i]["value"].startswith("NOT SCORABLE (amendment of %s)" % AMEND_STAMP) for i in AMEND_NOT_SCORABLE)
              and "(141)" in i57[120]["value"] and not any("(141)" in i57[i]["value"] for i in AMEND_NOT_SCORABLE if i != 120), "amended a_items: the 8 items that need a gF / gH document (or the 71 denominator) are NOT SCORABLE, flagged, and only (120) points at (141)")
        un = a_items(s57, r57, amended=False)
        check(next(x for x in un if x["id"] == 120)["hit"] is False and next(x for x in un if x["id"] == 125)["hit"] is None, "the override is what makes (120) NOT SCORABLE: read unamended on 43 records it would be a MISS (43 words of 43 are below the bar of 45)")
        check(not any(i57[i].get("amended") for i in i57 if i not in AMEND_NOT_SCORABLE) and i57[141]["hit"] is True and i57[143]["hit"] is True and i57[121]["hit"] is False and i57[126]["hit"] is False, "amended a_items: the other items keep their word (equal units: (141) HIT, (143) HIT, the cap wins and floors MISS)")
        # (141) the replaced bar: 28 of the 43 cells that have a static twin
        check(_st_items57(s_arm=_st_nth(A_STATIC_ARMS, 15, _W, _T))[141]["hit"] is True and _st_items57(s_arm=_st_nth(A_STATIC_ARMS, 16, _W, _T))[141]["hit"] is False, "(141): 28 of 43 equal words hit, 27 miss")
        check("28 of 43" in _st_items57(s_arm=_st_nth(A_STATIC_ARMS, 15, _W, _T))[141]["value"] and "(cells that have a static twin)" in i57[141]["value"], "(141): the value names the agreeing count over the 43 cells")
        # (143) the static tpause document exists
        s_tp = _st_none_arm(_st_scene(full=False), "tpause")
        i_tp = dict((x["id"], x) for x in a_items(s_tp, a_records(s_tp)))
        check(i_tp[143]["hit"] is False and "is missing" in i_tp[143]["value"], "(143): a static tpause document that is missing (the engine refused its windows) is a MISS")
        s_np = _st_scene(full=False)
        i_np = dict((x["id"], x) for x in a_items(s_np, [r for r in a_records(s_np) if r["arm"] != "tpause"]))
        check(i_np[143]["hit"] is None, "(143): with no tpause record at all the item is NOT SCORABLE")
        # the incomplete mark
        items = a_items(_st_scene(), recs, amended=False)
        marked = mark_incomplete(items, 3)
        check(all(i.get("incomplete") and i["alts"][0].startswith("INCOMPLETE: 3 documents missing") and word_of_hit(i) == "INCOMPLETE" for i in marked), "mark_incomplete: an item without all its documents keeps its numbers and loses its word")
        check(not any(i.get("incomplete") for i in mark_incomplete(a_items(_st_scene(), recs, amended=False), 0)), "mark_incomplete: nothing missing, nothing marked")


def _st_ctl_index(sym, era):
    cells = [(s, e) for s in A_LEGS for e in ERAS]
    return cells.index((sym, era))


def _st_stats(check, near) -> None:
    with _st_world():
        s = _st_scene(s_arm=_st_nth(("cap",), 5, _W, _L), a_arm=_st_nth(("cap",), 3, _W, _T))
        recs = a_records(s)
        check(word_counts(recs, "static", "cap") == {"win": 5, "loss": 8, "tie": 0, "n": 13} and word_counts(recs, "adaptive", "cap") == {"win": 3, "loss": 0, "tie": 10, "n": 13}, "word_counts: per arm and route")
        check(word_counts(recs, "static")["n"] == 71 and word_counts(a_records(dict(s, su={})), "static")["n"] == 0, "word_counts: all arms; no static document, no word")
        dc = discordant(recs, "cap")
        check(dc["n"] == 13 and dc["discordant"] == 10 and dc["static_better"] == 2 and dc["static_worse"] == 8 and near(dc["p"], sign_p(2, 10)) and len(dc["cells"]) == 10, "discordant: the cells where the words differ (3 equal wins are not), the direction (win > tie > loss) and the sign test")
        dc2 = discordant(a_records(_st_scene()), "gF")
        check(dc2["discordant"] == 0 and dc2["static_better"] == 0 and dc2["p"] != dc2["p"], "discordant: no discordant cell, the sign test is nan, not a number")
        s2 = _st_scene(s_arm=lambda sym, era, arm: {"n365": 1, "stuck": 50.0} if arm == "gF" else None)
        r2 = a_records(s2)
        check(near(pooled_pct(r2, "static", "gF"), -50.0) and near(pooled_pct(r2, "static", "gF", "EURCAD"), -50.0) and near(pooled_pct(r2, "static", "gF", None, "stuck_ctl", "stuck_arm"), -50.0), "pooled_pct: the change of a count in percent of the control's, pooled over cells and legs")
        check(pooled_pct(_st_records_zero(), "static", "cap") is None, "pooled_pct: a control with none of the counted thing gives None, not a percent of zero")
        r3 = a_records(_st_scene(s_arm=lambda sym, era, arm: {"yearly": 0.12} if arm == "gF" and era == "early" else {"yearly": 0.08} if arm == "gF" else None))
        check(near(mean_dratio(r3, "static", "gF", "EURCAD"), 0.0) and mean_dratio(r3, "static", "cap", "EURCAD") == 0.0 and mean_dratio(r3, "static", "pause", "EURCAD") is None, "mean_dratio: the mean over the leg's cells of arm minus control; None where the leg has no cell")
        w = leg_word({s_: 0.04 for s_ in A_LEGS}, BAR_RATIO, "t")
        check(w["word"] == "LAW" and "WORD: LAW" in w["line"], "leg_word: seven legs of one sign and a spread effect -> LAW")
        check(leg_word({"A": 0.1, "B": 0.1}, 0.05, "t")["word"] is None and "NOT JUDGED" in leg_word({"A": 0.1}, 0.05, "t")["line"], "leg_word: fewer than three legs are not judged")
        check(leg_word({s_: (0.04 if i % 2 else -0.04) for i, s_ in enumerate(A_LEGS)}, BAR_RATIO, "t")["word"] == "NONE" and leg_word({s_: (0.08 if i % 2 else -0.08) for i, s_ in enumerate(A_LEGS)}, BAR_RATIO, "t")["word"] == "PAIR", "leg_word: no sign and nothing material -> NONE; a material leg without a sign -> PAIR")
        check(leg_word({s_: (0.04 if s_ != "USDJPY" else 0.4) for s_ in A_LEGS}, BAR_RATIO, "t")["word"] == "SIGN", "leg_word: one sign, the size carried by one leg -> SIGN")
        check(leg_word({"A": None, "B": None, "C": 0.1, "D": None}, 0.05, "t")["word"] is None, "leg_word: legs without an effect are dropped before the count")
        a = _st_unit("EURCAD", "early", n365=1, blocks={"2010H1": [3, 0.0], "2011H1": [1, 0.0]})
        c = _st_unit("EURCAD", "early", n365=4, blocks={"2010H1": [1, 0.0], "2011H1": [1, 0.0], "2012H1": [2, 0.0]})
        c2 = _st_unit("EURCAD", "mid", n365=3, blocks={})
        a2 = _st_unit("EURCAD", "mid", n365=3, blocks={})
        with _st_patched(T, window_labels=lambda era: ["2010H1", "2011H1"] if era == "early" else ["2015H1"]):
            first, total, share = tape_share([(a, c), (a2, c2)])
            check(first == -2 and total == 3 and near(share, -2 / 3.0), "tape_share: net baskets removed inside the tape-start half-year of each era (here the arm has MORE there: negative), the total, the share: %s" % ((first, total, share),))
            check(tape_share([(c, a)])[2] is None and tape_share([(a2, c2)])[2] is None, "tape_share: nothing removed net (the arm has more baskets, or the same) -> no share")
        bd = block_deltas([(a, c)])
        check(set(bd) == {(-2, ("EURCAD", "early", "2010H1")), (2, ("EURCAD", "early", "2012H1"))} and len(bd) == 2, "block_deltas: the blocks that carry a change (the zero block 2011H1 is left out), the largest absolute change first")
        recs_l = a_records(_st_scene(s_arm=lambda sym, era, arm: {"n365": 1} if arm == "gF" and sym in ("EURCAD", "GBPCAD") else None))
        loo = leave_one_out(recs_l, "static", "gF")
        lo = dict((l_, (v, n)) for l_, v, n in loo)
        check(lo["EURCAD"] == (2, 12) and lo["USDJPY"] == (4, 12) and len(loo) == 7, "leave_one_out: the net removal and the cell count without each leg in turn")
        check(len(arm_pairs(recs_l, "static", "gF")) == 14 and len(arm_pairs(recs_l, "static", "gF", "EURCAD")) == 2 and arm_pairs(recs_l, "adaptive", "gF")[0][0]["sym"] == "EURCAD" and arm_pairs(recs_l, "static", "gF", "EURCAD")[0][0]["n365"] == 1, "arm_pairs: the (arm, control) units of an arm, a route and a leg")
        check(route_ctl_pairs(_st_scene())[0][:2] == ("EURCAD", "early") and len(route_ctl_pairs(_st_scene())) == 14, "route_ctl_pairs: the cells that have both controls")
        check(n_pos({"a": 1, "b": -1, "c": None, "d": 0}) == 1 and n_neg({"a": 1, "b": -1, "c": None, "d": 0}) == 1, "n_pos / n_neg count signs and skip None and zero")
        check(floor_below(recs, ("cap",)) == (0, 13) and floor_below(a_records(_st_scene(s_arm=lambda sym, era, arm: {"floor": 50.0} if arm == "cap" else None)), ("cap",)) == (13, 13), "floor_below counts floor ratios under 0.999")
        check(_wc({"win": 1, "tie": 2, "loss": 3, "n": 6}) == "1 won / 2 tied / 3 lost of 6" and _effs({"A": 0.05, "B": None}) == "A +0.050, B n/a" and _m(12.4) == "+12" and _m(None) == "n/a", "the small formatters")


def _st_records_zero():
    s = _st_scene(s_ctl=lambda sym, era, arm: {"n365": 0, "stuck": 0.0}, s_arm=lambda sym, era, arm: {"n365": 0, "stuck": 0.0})
    return a_records(s)


def _st_render_arms(check, near) -> None:
    with _st_world():
        _r57, _n57, info57 = build_arms(_st_env())
        refused = info57["refused"]
        s = _st_scene(full=False, s_arm=_st_nth(("cap", "cap2", "cap3"), 41, _L, _T), s_ctl=lambda sym, era, arm: {"n365": 2})
        s["cmp_e1"] = {(sym, era, A_CONTROL): {"identical": True, "n_differ": 0, "n_moved": 0} for sym in A_LEGS if sym != "NZDUSD" for era in ERAS}
        s["refused"] = refused
        s["refused_au"] = dict(((x["sym"], x["era"], x["arm"]), _st_unit(x["sym"], x["era"], yearly=0.14, floor=80.0, n365=1)) for x in refused)
        recs = a_records(s)
        items = mark_incomplete(a_items(s, recs), 0)
        info = {"when": "28.10.2026 12:00", "md5": "abc123abc123", "plan_sha": "0123456789ab"}
        text = render_arms(s, recs, items, info)
        lines = text.splitlines()
        check(lines[0].startswith("T-619 P8a ARMS") and lines[1].startswith(PROV + ": written 28.10.2026 12:00") and "script md5 abc123abc123" in lines[1] and "no engine run by the scorer" in lines[1], "render_arms: title line, then the provenance line with the date, command, inputs and md5")
        check("POPULATION. 57 static documents of 57 rows present (0 missing)" in text and "(gF and gH: no static twin)" in text and "THE UNIT OF EVIDENCE IS THE LEG-ERA CELL" in text, "render_arms: the population line (57 rows, no static gate twin) and the unit of evidence")
        check("PREDICTIONS (116)-(140)" in text and ("AMENDMENT of %s by date" % AMEND_STAMP) in text and "PREDICTIONS (117)-(131), (140) and the amendment items (141), (143), scored by their text" in text and all(("(%d) " % i.get("id")) in text for i in items), "render_arms: the written predictions, the amendment block and the scored items")
        check(sum(1 for ln in lines if ln.startswith("  (1") and " p=" in ln and any(w_ in ln for w_ in (" HIT p=", " MISS p=", " NOT SCORABLE p="))) == 18 and sum(1 for ln in lines if ln.startswith("  (1") and " NOT SCORABLE p=" in ln) == len(AMEND_NOT_SCORABLE),
              "render_arms: every one of the 18 items carries its word and its probability, and exactly the 8 items of the amendment are NOT SCORABLE")
        check("ARM cap (ladder)" in text and "ARM pause (pause)" in text and "ARM gF" not in text and "ARM gH" not in text and "d drain" in text and "ROUTE-TO-ROUTE DIFFERENCE OF THE CONTROL" in text and "PER-LEG WORDS" in text and "SEGMENT DECOMPOSITION" in text,
              "render_arms: per arm tables with the drain column for the arms that have a static twin and NO gF / gH table, the route table, the per-leg words and the segments")
        ref_ln = [ln for ln in lines if ln.startswith("ARMS WITHOUT A STATIC TWIN (documented refusals, NOT launched)")]
        check(len(ref_ln) == 1 and ref_ln[0].endswith(": 28 documents") and sum(1 for ln in lines if ln.startswith("  gF adaptive (the only column that exists)") or ln.startswith("  gH adaptive (the only column that exists)")) == 2
              and "baskets 14 -> 14" not in text and text.count(AMEND_LIMIT) >= 2, "render_arms: the 28 documented refusals are listed with the typed limit and their adaptive column, never as a static table")
        check("TYPED CAVEATS:" in text and BORDER in text and "DEBT (owner T-594)" in text and "DEBT (owner T-619)" in text and "DEBT (owner T-243)" in text and "PLAIN LANGUAGE" in text and "ДОГАДКА" in text, "render_arms: typed caveats (DEBT with an owner, or the words of the corpus) and the plain paragraph with its guess marked")
        check(not [ch for ch in text if ord(ch) in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)], "render_arms: no non-ASCII math glyph in the report")
        first_arm = [ln for ln in lines if ln.startswith("  EURCAD  early") and "|" in ln][0]
        check("loss" in first_arm or "tie" in first_arm, "a table row carries the static word")
        s_miss = _st_scene(full=False)
        s_miss["su"][("EURCAD", "early", "cap")] = None
        recs_m = a_records(s_miss)
        tl = "\n".join(a_table_lines(recs_m))
        check("EURCAD  early | no static document yet" in tl, "a_table_lines: a missing static document is said, not skipped")
        check(any(ln.startswith("  cap: static") for ln in a_table_lines(recs)), "a_table_lines: the per-arm word counts and the discordant pairs under each table")
        outs = []
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            rows = _ST_ROWS["rows57"]
            write_json(rows, PLAN_PATH["arms"])
            write_json(refused, REFUSED_PATH)

            def unit_of(p, sym, era, base):
                return _st_unit(sym, era) if "t619sa" in p.replace("\\", "/") or "t514" in p.replace("\\", "/") else None
            env = _st_env(out=outs.append, unit_of=unit_of, exists=lambda p: True, read_doc=lambda p: _st_doc([_st_cy()]))
            txt = score_arms(env, lambda m: None)
            check(txt.splitlines()[0].startswith("T-619 P8a ARMS") and "57 static documents of 57 rows present (0 missing)" in txt and "(117)" in txt, "score_arms: the whole path from the plan file through the loader to the report")
            check("ARMS WITHOUT A STATIC TWIN (documented refusals, NOT launched): the engine refuses the static twin of an arm that carries riskoff windows (run_fixed_pass, force_static; mini-run 1 of 28.10, M2): 28 documents" in txt and "  gF adaptive (the only column that exists)" in txt and "ARM gF" not in txt,
                  "score_arms: the 28 documented refusals are read from the refusals file next to the plan and printed with their adaptive column, no static gate table")
            check(cmd_score(env, "arms") == 0 and os.path.exists(SCORE_REPORT % "arms") and open(SCORE_REPORT % "arms", encoding="utf-8").read().startswith("T-619 P8a ARMS"), "cmd_score arms writes docs/reports/T619_static_twins_score_arms.txt (moved to the temp dir here)")
            env_none = _st_env(out=outs.append, unit_of=lambda p, sym, era, base: None, exists=lambda p: False)
            tx = score_arms(env_none, lambda m: None)
            check("POPULATION. 0 static documents of 57 rows present (57 missing)" in tx, "score_arms with no document: the population line says 57 missing, no crash")
            check(" INCOMPLETE p=" in tx and tx.count(" NOT SCORABLE p=") == len(AMEND_NOT_SCORABLE), "score_arms with no document: the items are INCOMPLETE, except the 8 the amendment made NOT SCORABLE (they stay NOT SCORABLE)")
        d = load_arms_data(_st_env(unit_of=lambda p, sym, era, base: _st_unit(sym, era), exists=lambda p: not ("s1e" in p.replace(chr(92), "/") and "NZDUSD" in p), read_doc=lambda p: _st_doc([_st_cy()])), _ST_ROWS["rows57"], lambda m: None, refused)
        check(len(d["su"]) == 57 and len(d["cmp_e1"]) == 12 and len(d["cmp_route"]) == 14 and d["missing"]["static"] == 0 and all(c["identical"] for c in d["cmp_e1"].values()), "load_arms_data: 57 units, 12 S1e comparisons (NZDUSD has none), 14 route comparisons of the controls")
        check(len(d["refused"]) == 28 and len(d["refused_au"]) == 28 and not any(k[2] in A_REFUSED_ARMS for k in d["su"]) and collections.Counter(k[2] for k in d["refused_au"]) == {"gF": 14, "gH": 14}, "load_arms_data: the 28 refused documents are carried with their adaptive units, and no static unit of a gate arm is read")
        d2 = load_arms_data(_st_env(unit_of=lambda p, sym, era, base: None, exists=lambda p: False), _ST_ROWS["rows57"], lambda m: None)
        check(d2["missing"]["static"] == 57 and d2["missing"]["adaptive"] == 57 and d2["cmp_e1"] == {} and d2["refused"] == [] and d2["refused_au"] == {}, "load_arms_data: no document -> every unit missing and counted, no refusal carried")


def _st_brec(route="static", identical=True, expo=3, inf=False, money=True, sym="AUDCAD", second=None, part=None, have=True, where=None):
    return {"sym": sym, "parent": "f_x", "arm": "mdp_x", "route": route, "part": part or ("mid_s_arm" if route == "static" else "mid_a_arm"), "have": have, "launch": "same launch", "knees": {"buy": None, "sell": None}, "scaled": {},
            "identical": identical, "n_moved": 0 if identical else 2, "where": where or ([] if identical else ["buy 9 levels x2"]), "exposure_stop": expo, "exposure_k1": 0, "informative": inf, "money_equal": money,
            "second": second, "cmp": {}}


def _st_bchk(part, identical=True, have=True):
    return {"sym": "AUDCAD", "parent": "f_x", "part": part, "have": have, "identical": identical, "n_moved": 0 if identical else 3, "path": "x"}


def _st_bset(n_ad=9, n_st=36, ad_id=9, st_id=36, expo_n=45, inf=0, chk=(26, 26), own=(10, 10), money_bad=0):
    arms = [_st_brec("adaptive", identical=i < ad_id, expo=3) for i in range(n_ad)]
    arms += [_st_brec("static", identical=i < st_id, expo=3) for i in range(n_st)]
    for i, a in enumerate(arms):
        a["exposure_stop"] = 2 if i < expo_n else 0
        a["informative"] = i < inf
    for i in range(money_bad):
        arms[i]["money_equal"] = False
    checks = [_st_bchk("mid_s_ctl_chk", identical=i < chk[0]) for i in range(chk[1])] + [_st_bchk("mid_s_ctl_own", identical=i < own[0]) for i in range(own[1])]
    return {"arms": arms, "checks": checks}


def _st_bitems(**kw) -> dict:
    return dict((it["id"], it) for it in b_items(_st_bset(**kw)))


def _st_score_mid(check, near) -> None:
    base = _st_bitems()
    check(sorted(base) == [132, 133, 134, 135, 136, 137, 138, 139] and all(base[i]["hit"] is True for i in base), "b_items: the clean set (9 + 36 identical, 26 + 10 checks identical, exposure everywhere, 0 informative) hits all eight items")
    check(_st_bitems(ad_id=8)[132]["hit"] is False and _st_bitems(n_ad=8, ad_id=8)[132]["hit"] is None, "(132): 9 of 9 hits, 8 of 9 misses, fewer than 9 records is NOT SCORABLE")
    check(_st_bitems(st_id=35)[133]["hit"] is True and _st_bitems(st_id=35)[134]["hit"] is False and _st_bitems(st_id=34)[133]["hit"] is False and _st_bitems(n_st=35, st_id=35)[133]["hit"] is None, "(133) (134): 35 of 36 hits the first and misses the second, 34 misses both, an incomplete set is NOT SCORABLE")
    check(_st_bitems(chk=(25, 26))[135]["hit"] is True and _st_bitems(chk=(24, 26))[135]["hit"] is False and _st_bitems(chk=(0, 0))[135]["hit"] is None and _st_bitems(chk=(0, 0))[135]["alts"], "(135): 25 of 26 hits, 24 misses, no stage-3 documents is NOT SCORABLE and says why")
    check(_st_bitems(own=(9, 10))[136]["hit"] is True and _st_bitems(own=(8, 10))[136]["hit"] is False and _st_bitems(own=(5, 5))[136]["hit"] is None, "(136): 9 of 10 hits, 8 misses, fewer than 10 local-served parents is NOT SCORABLE")
    check(_st_bitems(expo_n=30)[137]["hit"] is True and _st_bitems(expo_n=29)[137]["hit"] is False and _st_bitems(n_st=35)[137]["hit"] is None, "(137): 30 of 45 rows with exposure hits, 29 misses")
    check(_st_bitems(inf=0)[138]["hit"] is True and _st_bitems(inf=1)[138]["hit"] is False and "rows informative" in _st_bitems()[138]["value"], "(138): 0 of 45 informative on the first changed knee hits, one informative row misses")
    check(_st_bitems(money_bad=1)[139]["hit"] is False and _st_bitems()[139]["hit"] is True, "(139): one identical row whose money differs misses")
    s = _st_bset(st_id=34)
    for a in s["arms"]:
        if a["route"] == "static" and not a["identical"]:
            a["second"] = {"identical": False, "n_moved": 4, "path": "p"}
    s["arms"][0]["second"] = {"identical": False, "n_moved": 7, "path": "p"}
    tl = "\n".join(b_tables(s))
    check("COUNTEREXAMPLES (arm differs from the parent of its launch):" in tl and "buy 9 levels x2" in tl and "CORE DRIFT OF THE SECOND REFERENCE" in tl and "AUDCAD mdp_x (7 cycles)" in tl and "PER LEG" in tl and "exposure" in tl, "b_tables: per-leg lines, the counterexamples with their side and depth, the core drift of the second reference")
    check("none" in "\n".join(b_tables(_st_bset())).split("COUNTEREXAMPLES")[1].split("\n")[0], "b_tables: no counterexample says none")
    info = {"when": "28.10.2026 12:00", "md5": "abc123abc123", "plan_sha": "0123456789ab"}
    text = render_mid(_st_bset(), b_items(_st_bset()), info)
    lines = text.splitlines()
    check(lines[0].startswith("T-619 P8a MID") and lines[1].startswith(PROV + ": written 28.10.2026 12:00") and "script md5 abc123abc123" in lines[1] and "SELECTED population" in text, "render_mid: title, provenance, and the first line says the population is a SELECTED one")
    check("PREDICTIONS (132)-(139), scored by their text:" in text and "TYPED CAVEATS:" in text and BORDER in text and "DEBT (owner T-619)" in text and "DEBT (owner T-243)" in text and "ДОГАДКА" in text and "informative" in text.lower(), "render_mid: the items, typed caveats and the plain paragraph")
    check(not [ch for ch in text if ord(ch) in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)], "render_mid: no non-ASCII math glyph")
    check(sum(1 for ln in lines for i in range(132, 140) if ln.startswith("  (%d) " % i) and any(w_ in ln for w_ in (" HIT p=", " MISS p=", " NOT SCORABLE p=", " INCOMPLETE p="))) == 8, "render_mid: every one of the 8 items carries its word and probability")
    with _st_world(), _st_rules_on():
        env, rows = _st_mid_rows()
        store = {}
        for r in rows:
            if r["arm_kind"] == "mdp":
                prow = next(x for x in rows if (x["sym"], x["sub"], x["arm"]) == (r["sym"], r["sub"], r["parent"]))
                parent_cy = [_st_cy(1, 6, profit=1.0), _st_cy(1, 3, profit=2.0), _st_cy(-1, 9, profit=3.0)]
                store[farm_doc(prow)] = _st_doc(list(parent_cy))
                same = r["sym"] != "USDJPY"
                store[farm_doc(r)] = _st_doc(list(parent_cy) if same else parent_cy + [_st_cy(1, 8, profit=9.0)])
        # the second references: an s19 / local static / local adaptive document for every parent
        env2 = _st_env(cands=_st_cands(), read_doc=lambda p: store.get(p), exists=lambda p: p in store or "fake" in p, unit_of=lambda p, sym, era, base: _st_unit(sym, era))
        for r in rows:
            if r["arm_kind"] == "par":
                sp = b_second_path(env2, r)
                if sp:
                    store[sp] = _st_doc([_st_cy(1, 6, profit=1.0), _st_cy(1, 3, profit=2.0), _st_cy(-1, 9, profit=3.0)])
        recs = b_records(env2, rows, lambda m: None)
        arms = recs["arms"]
        check(len(arms) == 6 and all(a["have"] for a in arms) and len(recs["checks"]) == 4, "b_records: 6 arm records (2 adaptive, 4 static) and 4 parent checks")
        jp = [a for a in arms if a["sym"] == "USDJPY"][0]
        check(not jp["identical"] and jp["n_moved"] == 1 and any("buy 8 levels" in w for w in jp["where"]) and all(a["identical"] for a in arms if a["sym"] != "USDJPY"), "b_records: the arm that differs is found, with the side and depth of the cycle that moved")
        check(all(a["exposure_stop"] == 1 for a in arms) and all(not a["informative"] for a in arms) and all(a["money_equal"] for a in arms), "b_records: the earlier exposure counts the baskets deeper than the old stop (one), no row is informative on a first changed knee that does not exist, money follows")
        check(all(a["second"]["identical"] for a in arms if a.get("second")) is True and sum(1 for a in arms if a.get("second")) == 6, "b_records: the second reference is compared for every arm row")
        check(all(c["identical"] for c in recs["checks"]) and {c["part"] for c in recs["checks"]} == {"mid_s_ctl_own", "mid_s_ctl_chk"}, "b_records: the static parents of this launch against their second references")
        kn = [dict(r, knees={"buy": 4, "sell": None}) if r["arm_kind"] == "mdp" and r["part"] == "mid_s_arm" else r for r in rows]
        recs_k = b_records(env2, kn, lambda m: None)
        check(all(a["informative"] and a["exposure_k1"] >= 1 for a in recs_k["arms"] if a["route"] == "static") and not any(a["informative"] for a in recs_k["arms"] if a["route"] == "adaptive"), "b_records: a row with a first changed knee that a basket opened IS informative; the adaptive rows with none are not")
        store2 = dict(store)
        pr = next(r for r in rows if r["part"] == "mid_s_ctl_chk")
        env3 = _st_env(cands=_st_cands(), read_doc=lambda p: store2.get(p), exists=lambda p: p in store2 or "fake" in p, unit_of=lambda p, sym, era, base: _st_unit(sym, era))
        del store2[farm_doc(pr)]
        recs3 = b_records(env3, rows, lambda m: None)
        fb = [a for a in recs3["arms"] if a["parent"] == pr["arm"] and a["part"] == "mid_s_arm"][0]
        check(fb["launch"].startswith("earlier launch (s19)") and fb["have"], "b_records: without the same-launch parent the s19 document is the parent and the record says 'earlier launch'")
        store2.pop(farm_doc(next(r for r in rows if r["part"] == "mid_s_arm" and r["sym"] == "USDJPY")))
        recs4 = b_records(env3, rows, lambda m: None)
        check(any(not a["have"] for a in recs4["arms"]), "b_records: an arm document that is not there gives have False")
        env_u = _st_env(cands=_st_cands(), read_doc=lambda p: store.get(p), exists=lambda p: p in store or "fake" in p, unit_of=lambda p, sym, era, base: _st_unit(sym, era, income=1.0 if "t619sc" in p.replace(chr(92), "/") and "mdp" in p else 2.0))
        check(any(a["money_equal"] is False for a in b_records(env_u, rows, lambda m: None)["arms"] if a["identical"]), "b_records: an identical row whose income differs is flagged (money_equal False)")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            write_json(rows, PLAN_PATH["mid"])
            txt = score_mid(env2, lambda m: None)
            check(txt.splitlines()[0].startswith("T-619 P8a MID") and "6 arm rows present of 45" in txt and " NOT SCORABLE p=" in txt, "score_mid: the whole path from the plan file to the report; with fewer than 45 rows the size items are NOT SCORABLE")
            check(cmd_score(env2, "mid") == 0 and open(SCORE_REPORT % "mid", encoding="utf-8").read().startswith("T-619 P8a MID"), "cmd_score mid writes docs/reports/T619_static_twins_score_mid.txt (moved to the temp dir here)")
    check(depth_sides({"only_old": [_st_cy(1, 9), _st_cy(1, 9)], "only_new": [_st_cy(-1, 4)]}) == ["buy 9 levels x2", "sell 4 levels x1"], "depth_sides: side and depth of the cycles that moved, counted")
    check(b_second_path(_st_env(), {"route": "adaptive", "sym": "AUDCAD", "era": "mid", "parent": "f_x", "arm": "f_x"}).replace(chr(92), "/").endswith("AUDCAD_f_x_2015-01-20_2022-05-01.json.gz") and b_second_path(_st_env(), {"route": "static", "sym": "A", "era": "mid", "arm": "f_x", "ref2": None}) is None
          and "s19" in b_second_path(_st_env(), {"route": "static", "sym": "A", "era": "mid", "arm": "f_x", "ref2": {"sub": "s19", "arm": "f_x"}}).replace(chr(92), "/"), "b_second_path: the local pool document for an adaptive row, the s19 document or None for a static one")
    check(plain_mid(_st_bset(), b_items(_st_bset()))[0].count("45") >= 1 and "ДОГАДКА" in plain_mid(_st_bset(), [])[-1], "plain_mid names the 45 rows and marks its guess")


def _st_chain(check, near) -> None:
    ch = chain_plans()
    main, opt = ch["main"], ch["optional"]
    check(main["job"] == "T619_static_twins_prev" and main["max_wait_h"] == 1 and opt["job"] == "T619_static_twins_chain" and opt["max_wait_h"] == 20, "chain_plans: the main chain waits an hour for a marker, the optional one outlasts a long job")
    first, rest = main["then"][0], main["then"][1:]
    check("--mini" in first["cmd"] and "needs" not in first and all(s.get("needs") == [mini_need()] for s in rest + opt["then"]), "chain_plans: the mini-run is unguarded, EVERY farm step after it carries the needs guard on the summary line")
    check(len(rest) == 4 and [s["cmd"][-6:] for s in rest] == [["--launch", "arms", "--stage", "1", "--wait-hours", "4"], ["--launch", "arms", "--stage", "2", "--wait-hours", "4"], ["--launch", "mid", "--stage", "1", "--wait-hours", "4"], ["--launch", "mid", "--stage", "2", "--wait-hours", "4"]], "chain_plans: arms stage 1 (controls), arms stage 2, mid stage 1, mid stage 2, in that order")
    check(len(opt["then"]) == 1 and opt["then"][0]["cmd"][-6:] == ["--launch", "mid", "--stage", "3", "--wait-hours", "4"], "chain_plans: the optional chain is the same-launch check, stage 3 of plan mid")
    check(all(s["cmd"][:5] == ["python", "-u", "-X", "utf8", "scripts/t619_static_twins.py"] and s["heavy"] is False and s["name"].startswith("T619 static twins") for s in main["then"] + opt["then"]), "chain_plans: every step runs this script, none is marked heavy (the farm is the machine)")
    needle = mini_need().split(":", 1)[1]
    ok7 = [{"tag": "M%d" % i, "part": "p", "sym": "A", "era": "early", "arm": "x", "ok": True, "fail": [], "lines": [], "wall_s": 1.0, "maxrss_mb": 1.0, "n_cycles": 1} for i in range(1, 8)]
    txt = render_mini(ok7, {"when": "t", "md5": "m", "tree": "tr", "check_rc": 0, "plan_sha": "p", "why": {}, "mem": {}, "core": "c", "needle_ok": True})
    check(needle in txt and needle not in render_mini(ok7[:6], {"when": "t", "md5": "m", "tree": "tr", "check_rc": 0, "plan_sha": "p", "why": {}, "mem": {}, "core": "c", "needle_ok": True}), "the guard text IS the line a clean mini-report holds, and 6 of 6 is not it")
    with tempfile.TemporaryDirectory() as td, _st_paths(td):
        outs = []
        env = _st_env(out=outs.append)
        check(cmd_chain(env, False) == 0 and not os.path.exists(CHAIN_FILES["main"]), "cmd_chain without --write prints and writes nothing")
        check(cmd_chain(env, True) == 0 and load_json(CHAIN_FILES["main"]) == json.loads(json.dumps(main)) and load_json(CHAIN_FILES["optional"])["job"] == "T619_static_twins_chain", "cmd_chain --write writes both files, round-trip equal")
    check(mini_need().startswith("docs/reports/T619_static_twins_mini.txt:") and os.path.basename(MINI_REPORT) == "T619_static_twins_mini.txt", "the guard names the mini-report file the script writes")


def _st_commands_text(check, near) -> None:
    cl = command_lines()
    mine = [ln for ln in cl if ln.startswith("python -X utf8 scripts/t619_static_twins.py")]
    check(len(mine) >= 13 and any("--self-test" in ln for ln in mine) and any("--mini --dry" in ln for ln in mine) and any("--mini --wait-hours" in ln for ln in mine), "command_lines: the self-test, the dry mini-run and the mini-run are there")
    ap = make_parser()
    ok = 0
    for ln in mine:
        args = ln.split("#")[0].split()[4:]
        try:
            ap.parse_args(args)
            ok += 1
        except SystemExit:
            check(False, "command line does not parse: %s" % ln)
    check(ok == len(mine), "every printed command line of this script parses with its own argument parser")
    check(any("farm_check.py --sync" in ln for ln in cl) and any("detach_run.py" in ln and "T619_static_twins_chain_plan.json" in ln for ln in cl), "command_lines: the standing farm check and the detached chain")
    rb = registry_blocks(PRED_STAMP)
    check(set(rb) == {"predict_1028twins", "amend_1028twins", "plan_1028twins"} and PRED_DIGEST[:8] in rb["predict_1028twins"] and "(116)" in rb["predict_1028twins"] and "(140)" in rb["predict_1028twins"] and DECISIONS[0] in rb["predict_1028twins"]
          and AMEND_DIGEST[:8] not in rb["predict_1028twins"] and "(141)" not in rb["predict_1028twins"], "registry_blocks: the original prediction block carries the digest, all the numbers and the decision rules, and is not edited by the amendment")
    am = rb["amend_1028twins"]
    check(AMEND_DIGEST[:8] in am and PRED_DIGEST[:8] in am and AMEND_STAMP in am and "57 jobs" in am and "14 static controls + 43 arms (cap 13, cap2 14, cap3 14, pause 1, tpause 1)" in am and "refused_arms.json" in am and AMEND_LIMIT in am and AMEND_FACTS in am
          and all(("(%d)" % i) in am for i in AMEND_NOT_SCORABLE) and all(("(%d) %.2f" % (i, pp)) in am for i, pp, _t in AMEND_PRED) and AMEND_DECISIONS[0] in am and "UNVERIFIED" in am and "DEBTS: owner T-619" in am and "owner T-594" in am,
          "registry_blocks: the amendment block carries both digests, the 57-job plan, the refusals file, the typed limit, the NOT SCORABLE list, the new predictions, the decision rules and its debts")
    check("--plan arms|mid --write" in rb["plan_1028twins"] and "SUMMARY: 7 of 7 jobs PASS" in rb["plan_1028twins"] and "T619_static_twins_chain_plan.json" in rb["plan_1028twins"] and "ONE farm stream at a time" in rb["plan_1028twins"], "registry_blocks: the plan block names the commands, the guard line and the one-stream rule")
    check(not [ch for ch in "\n".join(rb.values()) if ord(ch) in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)], "registry_blocks: ASCII math only")
    pl = prediction_lines()
    check(pl[0].startswith("PREDICTIONS (116)-(140), written 03:56 28.10.2026 by date BEFORE any job") and "ДОГАДКА" in pl[0] and any(ln.startswith("DECISION RULES") for ln in pl) and any(ln.startswith("PER ARM, A") for ln in pl), "prediction_lines: the stamp, the guess marker, the per-arm table and the decision rules")
    check(not [ch for ch in "\n".join(pl + list(DECISIONS)) if ord(ch) in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)], "the prediction block holds no non-ASCII math glyph")


def _st_design(check, near) -> None:
    with _st_world(), _st_rules_on():
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            outs = []
            env = _st_env(out=outs.append, cands=_st_cands(), unit_of=lambda p, sym, era, base: _st_unit(sym, era, yearly=0.12 if "gF" in p else 0.10), exists=lambda p: True)
            arms = _st_arm_rows(env)[1]
            mid = _st_mid_rows(env)[1]
            write_json(arms, PLAN_PATH["arms"])
            write_json(mid, PLAN_PATH["mid"])
            check(cmd_design(env, DESIGN_REPORT) == 0, "cmd_design runs on the plan files")
            text = open(DESIGN_REPORT, encoding="utf-8").read()
            lines = text.splitlines()
            check(lines[0].startswith("T-619 P8a STATIC TWINS") and lines[1].startswith(PROV + ": written") and "no engine run, no farm job, no ssh" in lines[1], "design: the title line and the provenance line")
            order = [text.index(k) for k in ("DEFECTS AND DOUBTS (first, as asked):", "A (owner T-594)", "B (owner T-616)", "THE JUDGED MINI-RUN", "COST (estimates", "CHAIN WALL TIME", "PREDICTIONS (116)-(140)", "COMMAND LINES (exact):", "CHAIN (logs/chains", "TYPED CAVEATS:", "TEXT BLOCKS FOR THE DUTY SESSION", "PLAIN LANGUAGE")]
            check(order == sorted(order), "design: the sections come in the order defects, A, B, mini-run, cost, predictions, commands, chain, caveats, registry blocks, plain language")
            check("0 of the 45 arm rows have a knee" in text or "0 of the 45" in text, "design: the first defect says that no row is informative on the first changed knee")
            check("FACTS TO COMPARE WITH" in text and "adaptive" in text and "d yearly ratio" in text, "design: the adaptive facts are printed from the documents")
            check("M1  tw_ctl" in text and "M7  mid_s_ctl" in text, "design: the seven picks of the mini-run are described")
            check(not [ch for ch in text if ord(ch) in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1)], "design: no non-ASCII math glyph in the whole report")
            check("DEBT (owner T-594)" in text and "DEBT (owner T-619)" in text and "DEBT (owner T-243)" in text and BORDER in text, "design: typed caveats of both packages")
            check("ДОГАДКА" in text.split("PLAIN LANGUAGE")[1], "design: the plain paragraph marks its guess")
            check(("AMENDMENT of %s by date" % AMEND_STAMP) in text and "  amend_1028twins: >" in text and "  predict_1028twins: >" in text and "  plan_1028twins: >" in text and text.index("AMENDMENT of") > text.index("PREDICTIONS (116)-(140)") and text.index("  amend_1028twins: >") > text.index("TEXT BLOCKS FOR THE DUTY SESSION")
                  and "ARMS WITHOUT A STATIC TWIN" not in text and "documented refusals (NO static twin, NOT launched): 28 documents of the gate arms gF 14, gH 14" in text, "design: the amendment and the three registry blocks are printed, and the 28 refusals are listed as documented, not launched")
            d = design_data(env)
            check(len(d["arms"]) == 57 and len(d["mid"]) == 12 and len(d["mini"]) == 7 and set(d["cost"]) == {"arms", "mid"} and len(d["refused"]) == 28 and len(d["adaptive"]) == 85 and sum(1 for k in d["adaptive"] if k[2] in A_REFUSED_ARMS) == 28,
                  "design_data: both plans (57 rows of arms, no gate row), the mini picks, the costs, the 28 documented refusals and the 85 adaptive units (57 rows + the 28 refused documents' adaptive column)")
            recs = adaptive_fact_recs(d)
            check(len(recs) == 71 and all(r["adaptive"] is not None for r in recs) and sum(1 for r in recs if r["arm"] in A_REFUSED_ARMS) == 28, "adaptive_fact_recs: one record per saved arm cell from the adaptive units, the 28 refused gate documents included (their adaptive column is the fact to compare with)")
            check(len(defect_lines(d)) == 15 and defect_lines(d)[0].startswith("DEFECTS AND DOUBTS") and any("PAUSE ARMS ARE SLOW" in ln for ln in defect_lines(d)) and any("FOUND ITS OWN DEFECT" in ln for ln in defect_lines(d))
                  and sum(1 for ln in defect_lines(d) if ln.startswith("  14. THE ENGINE REFUSES THE STATIC gF / gH TWIN") and "57 jobs" in ln and "UNVERIFIED" in ln) == 1,
                  "defect_lines: the header and the 14 numbered doubts, the pause arms, the defect the self-test found and the refusal of the static gate twin found by mini-run 1")
            check(len(plain_ru(d)) == 6 and "ДОГАДКА" in plain_ru(d)[-1], "plain_ru: the paragraphs and the guess marker")


def _st_env_misc(check, near) -> None:
    e = Env()
    check(e.index_fn is None and e.base_fn is real_base_champion and e.card_cfg_fn is real_card_config and e.sidecar_seconds is real_sidecar_seconds and e.unit_of is real_unit and e.early_members_fn is real_early_members and e.read_doc == S1.read_doc_or_none, "Env: the defaults are this module's real accessors")
    seen = []
    e2 = _st_env(card_cfg_fn=lambda c, r: seen.append((c, r)) or {"x": 1}, base_fn=lambda sym: {"b": sym})
    check(e2.row_base({"catalog": "C", "run_id": "abcdef123"}) == {"x": 1} and e2.row_base({"catalog": "C", "run_id": "abcdef123"}) == {"x": 1} and len(seen) == 1 and e2.row_base({"sym": "EURCAD"}) == {"b": "EURCAD"}, "Env.row_base: the card named by the row (read once), else the champion of today")
    d = e2.card_cfg("C", "abcdef123")
    d["x"] = 2
    check(e2.card_cfg("C", "abcdef123") == {"x": 1}, "Env.card_cfg hands out copies: a caller cannot change the memo")
    check(e2.base("A") == {"b": "A"} and e2.manifest() == {"files": {}} and e2.champion_ref("EURCAD")[0] == "CAT_EURCAD", "Env.base, manifest and champion_ref delegate to the injected functions")
    farm = object()
    check(_st_env(farm=farm).get_farm() is farm, "Env.get_farm returns the farm it was given (no ssh)")
    e4 = Env(exists=lambda p: "/s19/" in p.replace(chr(92), "/"))
    e5 = Env(exists=lambda p: "/s1n/" in p.replace(chr(92), "/"))
    e7 = Env(exists=lambda p: False)
    check(e4.served_static("AUDCAD", "f_x") == "s19" and e5.served_static("AUDCAD", "f_x") == "s1n" and e7.served_static("AUDCAD", "f_x") is None, "Env.served_static: the s19 farm document first, then s1n, none when nothing exists")
    check(Env(exists=lambda p: "static" in os.path.basename(os.path.dirname(p))).served_static("EURCAD", "f_x") == "local", "Env.served_static: only the local static document -> 'local'")
    with tempfile.TemporaryDirectory() as td:
        sidecar = os.path.join(td, "doc.farm.json.gz")
        write_json({"seconds": 12.5}, sidecar + ".meta.json")
        check(real_meta(sidecar) == {"seconds": 12.5} and real_meta(os.path.join(td, "none")) is None, "real_meta reads the sidecar, None when there is none")
        p1, p2 = os.path.join(td, "s1n.json"), os.path.join(td, "d2.json")
        write_json([{"arm_kind": "mdp", "part": "drop", "sym": "A", "parent": "f_1"}, {"arm_kind": "mdp", "part": "flat", "sym": "B", "parent": "f_2"}, {"arm_kind": "par", "part": "flat", "sym": "C", "parent": "f_3"}], p1)
        write_json([{"part": "d1a_arm", "sym": "D", "parent": "f_4"}, {"part": "d1b_arm", "sym": "E", "parent": "f_5"}, {"part": "d1b_ctl", "sym": "F", "parent": "f_6"}], p2)
        with _st_patched(_THIS, S1N_PLAN=p1, DEBTS2_PLAN=p2):
            check(real_early_members() == ({("A", "f_1"), ("D", "f_4")}, {("B", "f_2"), ("E", "f_5")}), "real_early_members: the parents of the early plans from the two plan files (arms only)")
        with _st_patched(_THIS, S1N_PLAN=os.path.join(td, "x"), DEBTS2_PLAN=os.path.join(td, "y")):
            check(real_early_members() == (set(), set()), "real_early_members: no plan files, empty sets (the lint warns)")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = main([])
    check(rc == 0 and "--plan" in buf.getvalue() and "--score" in buf.getvalue(), "main without a command prints the help and exits 0")
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            make_parser().parse_args(["--plan", "nope"])
            check(False, "the parser refuses an unknown plan")
        except SystemExit:
            check(True, "the parser refuses an unknown plan")
    a = make_parser().parse_args(["--launch", "mid", "--stage", "3", "--era", "mid", "--dry", "--wait-hours", "2.5"])
    check(a.launch == "mid" and a.stage == 3 and a.era == "mid" and a.dry and a.wait_hours == 2.5 and not a.mini, "the parser reads a launch with its stage, era, dry flag and wait")
    buf2 = io.StringIO()
    with contextlib.redirect_stdout(buf2):
        rc = main(["--chain"])
    check(rc == 0 and "T619_static_twins_prev" in buf2.getvalue(), "main --chain prints the chain plans")



def _st_toy_lots(eng, f):
    cap = float(eng.get("max_lot") or 99.0)
    return [min(1.0 + i * f, cap) for i in range(6)]


def _st_kill_a(check, near) -> None:
    """Checks added after the first strict mutation run: each pins a behaviour a surviving mutant had changed."""
    with tempfile.TemporaryDirectory() as td:
        p = write_json({"k": chr(0x416)}, os.path.join(td, "x.json"))
        raw = open(p, "rb").read().decode("ascii")
        check(chr(92) + "u0416" in raw, "write_json: the file is ASCII (a non-ASCII character is escaped)")
    a = [_st_cy(1, 3), _st_cy(-1, 4)]
    check(share_differ(compare_cycles(a, a[:1])) == 0.5, "share_differ: the larger list is the denominator")
    with widened(eras=("late",)):
        inside = "late" in S1.ERAS
    check(inside and "late" not in S1.ERAS, "widened adds an era for a block and puts it back")
    toy_eng = lambda cfg, s: dict((k, cfg.get("%s_%s" % (k, s))) for k in LOT_FIELDS)               # noqa: E731
    with _st_patched(_THIS, eng_of=toy_eng, lots_of=_st_toy_lots, envelope_of=lambda cfg, s, step=V_STEP: [1.0, 2.0]):
        c0, c1 = {"max_lot_buy": 3}, {"max_lot_buy": 5}
        check(adaptive_knees(c0, c1) == {"buy": 3, "sell": None}, "adaptive_knees: the SHALLOWEST knee over the factors of the envelope (4 at f=1, 3 at f=2 -> 3), None for a side whose lot fields are equal")
        check(adaptive_knees(c0, dict(c0)) == {"buy": None, "sell": None} and same_everywhere(c0, dict(c0)) is True, "adaptive_knees / same_everywhere: equal configs never differ")
        check(same_everywhere(c0, c1) is False and same_everywhere({"max_lot_sell": 3}, {"max_lot_sell": 5}) is False, "same_everywhere: ONE side that differs at some factor is enough to keep the arm")
    seen = []
    with _st_patched(T14, run_jobs=lambda jobs, n, wait, out=None: seen.append((n, wait)) or 0):
        check(real_run_jobs(["j"]) == 0 and seen == [(1, True)], "real_run_jobs: one worker, waiting (the mini-run starts ONE job at a time)")
    import python_bridge.provenance as prov
    with _st_patched(prov, core_sha256=lambda: "0123456789abcdef"):
        check(real_local_core() == "01234567", "real_local_core: the first eight characters of core_sha256")
    e = _st_env(card_cfg_fn=lambda c, r: {"x": 1}, base_fn=lambda s: {"b": s})
    check(e.row_base({"catalog": "C", "sym": "A"}) == {"b": "A"} and e.row_base({"run_id": "r", "sym": "A"}) == {"b": "A"} and e.row_base({"catalog": "C", "run_id": "r", "sym": "A"}) == {"x": 1}, "Env.row_base: a card needs BOTH the catalog and the run id")
    d = _st_doc([_st_cy()], patch={"max_spread": 50}, swap="off", catalog="C", run_id="abcdef123456")
    d["deposit"] = 5.0
    r = a_row("A", "early", A_CONTROL, "/p", d)
    r2 = a_row("A", "early", A_CONTROL, "/p", dict(d, swap=None, deposit=None, driver="interleaved"))
    check(r["swap"] == "off" and r["deposit"] == 5.0 and r["run_id"] == "abcdef12" and r2["swap"] == "on" and r2["deposit"] == T14.HIST_DEPOSIT and r2["interleaved"] is True, "a_row keeps the saved swap and deposit, defaults 'on' and the history deposit, and the driver")
    with _st_world():
        env, rows = _st_arm_rows()
        row = dict(rows[0], est_mb=999, deposit=5.0)
        j = jobs_of([row])[0]
        row2 = dict((k, v) for k, v in rows[0].items() if k not in ("deposit", "est_mb"))
        j2 = jobs_of([row2])[0]
        check(j["est_mb"] == 999 and j["deposit"] == 5.0 and j2["deposit"] == T14.HIST_DEPOSIT and j2["est_mb"] == T14.default_est_mb(*T14.era_window(row2["era"])), "jobs_of: a row's own memory price and deposit, the era's price and the history deposit by default")
        def boom(sym):
            raise ValueError("no champion")
        rep = lint_arms(rows, _st_env(champion_ref_fn=boom))
        check(rep["problems"] == [] and any("cannot be read" in w for w in rep["warnings"]), "lint_arms: a champion of today that cannot be read is a warning, not a crash")
        rep = lint_arms([r_ for r_ in rows if not (r_["sym"] == "GBPCHF" and r_["era"] == "mid" and r_["arm"] == "cap2")], env)
        check(_st_has(rep, "the plan holds 42 arm and 14 control rows, the reader's counts are 43 and 14"), "lint_arms: the total of arm and control rows is checked on its own: %s" % rep["problems"][:2])
        got = []
        lint_arms(rows, _st_env(card_cfg_fn=lambda c, r_: dict(_st_cfg(), cat=c), problems=lambda sym, cfg: got.append((sym, cfg.get("cat"))) or []))
        check(got and all(cat == "CAT_" + sym for sym, cat in got), "lint_arms: the config validated for a leg is built on THAT leg's card")
        seen_asked = []
        e_s = _st_env(sidecar_seconds=lambda sub, sym, arm, era: seen_asked.append(arm) or 1.0)
        b_seconds(e_s, {"static": True, "sym": "A", "parent": "f_x", "arm": "mdp_x", "era": "mid"})
        b_seconds(e_s, {"static": True, "sym": "A", "arm": "f_y", "era": "mid"})
        check(seen_asked == ["f_x", "f_y"], "b_seconds asks the sidecar of the PARENT, or of the arm of a parent row")
        tab = plan_cost(rows, lambda r_: 100.0)
        check([(c["stage"], c["era"]) for c in tab] == [(1, "early"), (1, "mid"), (2, "early"), (2, "mid")] and near(tab[0]["peak_gb"], 14964 / 1024.0), "plan_cost: groups ordered by stage, then era; the peak in GB")
        ln = [x for x in cost_lines({"arms": tab}) if x.startswith("    1      early")]
        check(ln and "0.19" in ln[0] and "0.10" in ln[0], "cost_lines: 7 jobs of 100 s are 0.19 worker-hours and 370 s = 0.10 wall hours: %s" % ln)
        ch = chain_hours({"arms": tab, "mid": []})
        check(near(ch["arms"], sum(c["wall_s"] for c in tab) / 3600.0) and ch["arms"] > 0, "chain_hours: the hours of plan arms are the sum of all its stages")
    check(sign_p(1, 1) == 1.0, "sign_p: one trial is a trial, not an empty set")


def _st_kill_b(check, near) -> None:
    with _st_world(), _st_rules_on():
        env = _st_env(cands=_st_cands())
        seen = []
        _e, rows = _st_mid_rows(_st_env(cands=_st_cands(), problems=lambda sym, cfg: seen.append((sym, cfg.get("mult_stop_base_buy"), cfg.get("use_adx_gate"))) or []))
        check(seen and all(v[1] == 8 for v in seen) and any(v[2] is False for v in seen) and any(v[2] is not False for v in seen), "plan_mid validates the ARM's config (raised stop), static ones with use_adx_gate False")
        notes = plan_mid(b_candidates(env.base_fn, env.fresh_of, env.levp_of, *_st_rules()), env.champion_ref, env.served_static, env.problems)[1]
        check(any("both stops raised" in n for n in notes), "plan_mid: a candidate without repair notes says 'both stops raised'")
        with _st_patched(V, depth_raise_patch=lambda cfg, up=3: ({"mult_stop_base_buy": 8}, ["mult_stop_base_buy raised 5 -> 8"])):
            notes2 = plan_mid(b_candidates(env.base_fn, env.fresh_of, env.levp_of, *_st_rules()), env.champion_ref, env.served_static, env.problems)[1]
        check(all("raised 5 -> 8" in n and "both stops raised" not in n for n in notes2), "plan_mid: the repair notes of the formula are carried into the plan notes")
        env, rows = _st_mid_rows()
        iso = [("interleaved only", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", interleaved=True)), ("swap off only", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", swap="off")),
               ("a wrong route label only", _st_mut(rows, lambda r: r["part"] == "mid_s_arm", route="adaptive"))]
        for label, bad in iso:
            check(_st_has(lint_mid(bad, env, complete=False), "route, static flag and sub disagree"), "lint_mid catches %s" % label)
        st_arm = next(r for r in rows if r["part"] == "mid_s_arm" and r["parent"] == "f_aaaa0001")
        refs = [("a reference in another sub", {"sub": SUB_B1, "arm": "f_aaaa0001"}), ("a reference to another parent", {"sub": SUB_B2, "arm": "f_aaaa0002"})]
        for label, ref in refs:
            bad = _st_mut(rows, lambda r: r is not None and r["part"] == "mid_s_arm" and r["parent"] == "f_aaaa0001", ref=ref)
            check(_st_has(lint_mid(bad, env, complete=False), "named as the reference is not in the plan"), "lint_mid catches %s that exists in the plan" % label)
        rows_k = [dict(r, knees={"buy": 3, "sell": None}) if (r["part"] in ("mid_a_arm", "mid_s_arm") and r["sym"] == "AUDCAD") else r for r in rows]
        rep = lint_mid(rows_k, env, complete=False)
        check(any("3 of 6 arm rows have one" in n and "informative rows on the first changed knee: 3" in n for n in rep["notes"]), "lint_mid: the note counts the rows that have a first changed knee: %s" % rep["notes"])
        cases = [("no adaptive parent rows", [r for r in rows if r["part"] != "mid_a_ctl"], "adaptive 2 arms / 0 parents"), ("one adaptive arm short", [r for r in rows if r is not next(x for x in rows if x["part"] == "mid_a_arm")], "adaptive 1 arms / 2 parents"),
                 ("one static arm short", [r for r in rows if r is not next(x for x in rows if x["part"] == "mid_s_arm")], "static 3 arms / 4 parents"),
                 ("one static parent short", [r for r in rows if r is not next(x for x in rows if x["part"] == "mid_s_ctl_own")], "static 4 arms / 3 parents")]
        for label, bad_rows, text in cases:
            check(_st_has(lint_mid(bad_rows, env, complete=True), text), "lint_mid complete counts each part on its own (%s): %s" % (label, text))
        mine0 = {("AUDCAD", "f_aaaa0001"), ("USDJPY", "f_cccc0004")}
        mine1 = {("AUDCAD", "f_aaaa0001"), ("AUDCAD", "f_aaaa0002"), ("EURCAD", "f_bbbb0003"), ("USDJPY", "f_cccc0004")}
        for label, members in (("the dropped set differs", (mine0 - {("USDJPY", "f_cccc0004")}, mine1)), ("the flat set differs", (mine0, mine1 - {("EURCAD", "f_bbbb0003")})), ("only the flat set is known", (set(), mine1))):
            rep = lint_mid(rows, _st_env(cands=_st_cands(), early_members_fn=lambda m=members: m), complete=True)
            check(_st_has(rep, "are not the parents of the early plans"), "lint_mid complete: %s -> a problem" % label)
        rep = lint_mid(rows, _st_env(cands=_st_cands(), early_members_fn=lambda: (mine0 - {("USDJPY", "f_cccc0004")}, mine1)), complete=True)
        check(_st_has(rep, "(dropped: 2 here, 1 early; flat: 4 here, 4 early)"), "lint_mid complete: the message gives both sets' sizes")
        outs = []
        notes = ["n%d" % i for i in range(14)]
        notes[0] = "x" * 500
        fake_rep = {"problems": ["p%d" % i for i in range(35)], "warnings": ["w%d" % i for i in range(13)], "notes": ["q%d" % i for i in range(8)], "to_run": 0, "n": 0}
        with _st_patched(_THIS, build_obj=lambda env_, name_: ([], notes, {}), lint_of=lambda name_, rows_, env_, complete=True: fake_rep):
            rc = cmd_plan(_st_env(out=outs.append), "arms")
        check(rc == 2 and sum(1 for o in outs if o.startswith("[T-619st] note: n") or o.startswith("[T-619st] note: x")) == 12 and any("and 2 more notes" in o for o in outs) and any(len(o) == len("[T-619st] note: ") + 400 for o in outs)
              and sum(1 for o in outs if o.startswith("  PROBLEM")) == 30 and sum(1 for o in outs if o.startswith("  warning")) == 10 and sum(1 for o in outs if o.startswith("  note")) == 5, "cmd_plan: prints at most 12 notes (400 characters each, the rest counted), 30 problems, 10 warnings, 5 lint notes")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            cmd_plan(_st_env(out=lambda m: None), "arms")
            check(not os.path.exists(PLAN_PATH["arms"]), "cmd_plan: no --write, no file (the default of the argument is False)")
            outs = []
            cmd_cost(_st_env(out=outs.append))
            check(any("no plan file" in o for o in outs) and any("COST (estimates" in o for o in outs), "cmd_cost: without plan files the plans are built in memory and costed")
        outs = []
        jp = judge_mini("M1", _st_row(_st_arm_rows()[1], "EURCAD", "early", "noop"), None, None, None, "x")
        check(jp["fail"] == ["no farm document"], "judge_mini: no document is the first and only failure")
        env, rows = _st_arm_rows()
        r = _st_row(rows, "EURCAD", "early", "noop")
        longid = _st_good_doc(r)
        longid["run_id"] = r["run_id"] + "ffff"
        check(not any("ran on" in f for f in judge_mini("M1", r, longid, None, _st_doc(list(_ST_BASE)), "x")["fail"]), "judge_mini: a run id longer than eight characters matches by its first eight")
        bad_card = judge_mini("M1", r, dict(_st_good_doc(r), catalog="OTHER"), None, _st_doc(list(_ST_BASE)), "x")
        check(any("OTHER/" + _st_good_doc(r)["run_id"][:8] in f and r["catalog"] + "/" + r["run_id"][:8] in f for f in bad_card["fail"]), "judge_mini: the card mismatch names both cards with their 8-character ids")
        g = _st_row(rows, "EURCAD", "early", "cap2")
        gd = _st_good_doc(g)
        same = judge_mini("M2", g, gd, None, _st_doc(cycles_of(gd)), "x")
        check(same["ok"] and same["identical"] is True and same["fail"] == [], "judge_mini: M2 (the amended pick, a cap2 arm) passes on the pipeline checks when it equals its reference: no demand to differ, no riskoff fire demanded")
        check(any("static / driver / swap" in f for f in judge_mini("M2", g, dict(gd, static=False), None, _st_doc(cycles_of(gd)), "x")["fail"]) and not judge_mini("M2", g, dict(gd, static=False), None, _st_doc(cycles_of(gd)), "x")["ok"], "judge_mini: a non-static document fails the pipeline check of M2")
        docs = {"M1": {"d": 1}, "M4": {"d": 4}, "M7": {"d": 7}}
        envm = _st_env(read_doc=lambda p: {"path": p})
        r1 = dict(r, s1e={"sub": SUB_S1E, "arm": "noop"})
        ref, label, extra, elabel, must = mini_ref(envm, "M1", r1, docs)
        check(ref["path"].replace(chr(92), "/").endswith("/t514/EURCAD_noop_2010-05-20_2014-12-01.farm.json.gz") and extra["path"].replace(chr(92), "/").endswith("/s1e/EURCAD_noop_2010-05-20_2014-12-01.farm.json.gz") and must is True and "ADAPTIVE" in label, "mini_ref M1: the adaptive noop twin (the route must show) and the S1e document as the second reference")
        check(mini_ref(envm, "M1", dict(r, s1e=None), docs)[2] is None and mini_ref(envm, "M4", r1, docs)[2] is None and mini_ref(envm, "M4", r1, docs)[4] is True, "mini_ref: only M1 reads the S1e document; M4 must differ from the adaptive noop")
        g2 = _st_row(rows, "EURCAD", "early", "cap2")
        m2 = mini_ref(envm, "M2", g2, docs)
        check(m2[0]["path"].replace(chr(92), "/").endswith("/t514/EURCAD_cap2_2010-05-20_2014-12-01.farm.json.gz") and "adaptive twin" in m2[1] and "(M1)" not in m2[1] and m2[2] is None and m2[4] is False and mini_ref(envm, "M5", r, docs)[0] == {"d": 4} and "(M4)" in mini_ref(envm, "M5", r, docs)[1] and mini_ref(envm, "M5", r, docs)[4] is False,
              "mini_ref: M2 (the amended pick, a cap2 arm) against its own adaptive twin with no demand to differ, M5 against M4 (the static control)")
        m3 = mini_ref(envm, "M3", r, docs)
        check(m3[0]["path"].replace(chr(92), "/").endswith("/t514/EURCAD_noop_2010-05-20_2014-12-01.farm.json.gz") and m3[4] is False and "adaptive twin" in m3[1], "mini_ref M3: its adaptive twin, no demand to differ")
        check(mini_ref(envm, "M6", r, docs)[0] == {"d": 7} and "(M7)" in mini_ref(envm, "M6", r, docs)[1], "mini_ref M6: against the parent of this launch")
        m7 = mini_ref(_st_env(read_doc=lambda p: {"path": p}, exists=lambda p: True), "M7", {"route": "static", "sym": "A", "era": "mid", "arm": "f_x", "ref2": {"sub": "s19", "arm": "f_x"}}, docs)
        check("s19" in m7[0]["path"] and m7[1].startswith("the second reference (") and m7[4] is False and mini_ref(_st_env(exists=lambda p: False), "M7", {"route": "static", "sym": "A", "era": "mid", "arm": "f_x", "ref2": None}, docs)[0] is None, "mini_ref M7: the second reference, None when there is none")
        outs = []
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            cmd_chain(_st_env(out=outs.append))
            txt = "\n".join(outs)
            check(txt.index('"name"') < txt.index('"cmd"') and not os.path.exists(CHAIN_FILES["main"]), "cmd_chain: no write by default, the keys of a step in their written order")


def _st_items_data(data) -> dict:
    return dict((it["id"], it) for it in a_items(data, a_records(data), amended=False))


def _st_none_arm(data, arm):
    for k in list(data["su"]):
        if k[2] == arm:
            data["su"][k] = None
    return data


def _st_kill_c(check, near) -> None:
    check(FARM_GB == 188.0 and RESERVE_GB == 20.0 and SLOT_CAP == 10, "the farm's memory, the system reserve and the slot cap are pinned")
    check(stage_name(KIND_B, 1).startswith("B the 9 adaptive") and stage_name(KIND_B, 2).startswith("B the 36 static") and stage_name(KIND_B, 3).startswith("B (check)") and stage_name(KIND_A, 1).startswith("A the 14") and stage_name(KIND_A, 3) == "", "stage_name: the words of the stages")
    with _st_world():
        logs = []
        d = load_arms_data(_st_env(unit_of=lambda p, sym, era, base: _st_unit(sym, era), exists=lambda p: True, read_doc=lambda p: _st_doc([_st_cy()])), _ST_ROWS["rows"], logs.append)
        check(len(logs) == 4 and logs[0].startswith("[T-619st] 20 / 85 documents read") and logs[3].startswith("[T-619st] 80 / 85"), "load_arms_data: a progress line every 20 documents")
        def unit_no_ad(p, sym, era, base):
            return None if (sym == "EURCAD" and era == "early" and "t514" in p.replace(chr(92), "/") and "noop" in p) else _st_unit(sym, era)
        d2 = load_arms_data(_st_env(unit_of=unit_no_ad, exists=lambda p: True, read_doc=lambda p: _st_doc([_st_cy()])), _ST_ROWS["rows"], lambda m: None)
        check(("EURCAD", "early", A_CONTROL) not in d2["cmp_route"] and len(d2["cmp_route"]) == 13 and d2["missing"]["adaptive"] == 1, "load_arms_data: the route comparison of a control needs BOTH units")
        s = _st_scene()
        s["au"][("EURCAD", "early", A_CONTROL)] = None
        rs = a_records(s)
        eur = [r for r in rs if r["sym"] == "EURCAD" and r["era"] == "early"]
        check(eur and all(r["adaptive"] is None and r["static"] is not None and r["agree"] is None for r in eur), "a_records: no adaptive control, no adaptive record (and no crash)")
        check(len(route_ctl_pairs(s)) == 13, "route_ctl_pairs: a cell without one of the two controls is left out")
        rt = a_records(_st_scene(s_arm=lambda sym, era, arm: _T if arm == "gF" else None, a_arm=lambda sym, era, arm: _L if arm == "gF" else None))
        dd = discordant(rt, "gF")
        check(dd["discordant"] == 14 and dd["static_better"] == 14 and dd["static_worse"] == 0, "discordant: a static tie against an adaptive loss is the better word (loss < tie < win)")
        ones = a_records(_st_scene(s_arm=lambda sym, era, arm: {"n365": 1} if (arm == "gF" and sym == "EURCAD") else None))
        check(near(pooled_pct(ones, "static", "gF", "EURCAD"), -50.0) and near(pooled_pct(ones, "static", "gF", "GBPCAD"), 0.0) , "pooled_pct: a leg's own cells")
        check(leg_word({"A": 0.1, "B": 0.1, "C": 0.1}, 0.05, "t")["word"] is not None and "p_sign n/a" in leg_word({"A": 0.1, "B": 0.0, "C": 0.0}, 0.05, "t")["line"], "leg_word: three legs are judged; a sign test on fewer than three signed legs prints n/a")
        a = _st_unit("EURCAD", "early", n365=1, blocks={"2010H1": [3, 0.0], "2013H1": [1, 0.0]})
        c = _st_unit("EURCAD", "early", n365=4, blocks={"2010H1": [1, 0.0]})
        check(set(block_deltas([(a, c)])) == {(-2, ("EURCAD", "early", "2010H1")), (-1, ("EURCAD", "early", "2013H1"))}, "block_deltas: a half-year only the arm has is a block too")
        # the items, round two
        t118 = _st_items(s_ctl=lambda sym, era, arm: {"n365": 2}, a_ctl=lambda sym, era, arm: {"n365": 2})[118]
        check("more in 0 legs: none" in t118["value"] and any(x.startswith("per leg (adaptive -> static): USDJPY 4 -> 4") for x in t118["alts"]), "(118): the value names the legs that hold more ('none' when there is none) and the alts print the per-leg counts")
        legs4 = ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF")
        eq = _st_items(s_ctl=lambda sym, era, arm: {"n365": 3 if sym in legs4 else (0 if sym in ("EURCAD", "GBPCAD") else 2)}, a_ctl=lambda sym, era, arm: {"n365": 2})[118]
        check(eq["hit"] is False and "28" in eq["value"], "(118): four legs above and the SAME total (28 against 28) is a MISS: the total must be strictly above")
        up = _st_items(s_ctl=lambda sym, era, arm: {"n365": 3 if sym == "USDJPY" else 2}, a_ctl=lambda sym, era, arm: {"n365": 2})[118]
        check(any("USDJPY 4 -> 6" in x for x in up["alts"]), "(118): the per-leg alt shows adaptive -> static: USDJPY 4 -> 6")
        t119 = _st_items(s_ctl=lambda sym, era, arm: {"yearly": 0.30})[119]
        check(any("EURCAD early: adaptive control 0.100, static control 0.300 (win)" in x for x in t119["alts"]), "(119): the alt lines name the cell, both ratios and the word")
        t120 = _st_items()[120]
        check(any(x.startswith("per arm: cap 13 of 13; cap2 14 of 14") and "tpause 1 of 1" in x for x in t120["alts"]) and t120["value"] == "71 of 71 static words equal the adaptive word", "(120): the per-arm agreement is printed")
        t121 = _st_items(s_arm=_st_nth(("cap", "cap2", "cap3"), 20, _W, _T))[121]
        check(t121["value"] == "cap family static: 20 won / 21 tied / 0 lost of 41", "(121): the value counts won, tied and lost of the 41 cells: %s" % t121["value"])
        check(_st_items_data(_st_none_arm(_st_scene(), "gH"))[122]["hit"] is None and _st_items_data(_st_none_arm(_st_scene(), "gF"))[122]["hit"] is None, "(122): with one of the two gate arms missing the item is NOT SCORABLE")
        check(_st_items_data(_st_none_arm(_st_scene(s_arm=both_cap_up()), "cap3"))[123]["hit"] is None and _st_items_data(_st_none_arm(_st_scene(s_arm=both_cap_up()), "cap2"))[123]["hit"] is None, "(123): with cap2 or cap3 missing the item is NOT SCORABLE")
        check(_st_items_data(_st_none_arm(_st_scene(), "gH"))[127]["hit"] is None and _st_items_data(_st_none_arm(_st_scene(), "gF"))[127]["hit"] is None, "(127): with one of the two gate arms missing the item is NOT SCORABLE")
        one_gh = _st_items(s_arm=lambda sym, era, arm: {"drain": -5.0} if (arm == "gH" and sym == "EURCAD" and era == "early") else None)[129]
        check(one_gh["hit"] is True and "1 gH cells" in one_gh["value"], "(129): ONE gH cell with a drain is enough")
        check(_st_items()[140]["alts"] != [] and "NOT SCORABLE" in _st_items()[140]["alts"][0], "(140): no removal -> the alt says the condition is not met")
        check(not any(i.get("incomplete") for i in mark_incomplete(a_items(_st_scene(), a_records(_st_scene()), amended=False), 0)) and all(i.get("incomplete") for i in mark_incomplete(a_items(_st_scene(), a_records(_st_scene()), amended=False), 1)), "mark_incomplete: ONE missing document marks the items")
        tl = a_table_lines(a_records(_st_scene()))
        start = tl.index("ARM pause (pause): static against its static control | adaptive against its adaptive control")
        rows_pause = []
        for x in tl[start + 2:]:
            if not x.strip():
                break
            rows_pause.append(x)
        check(len(rows_pause) == 2 and rows_pause[0].startswith("  NZDUSD  early"), "a_table_lines: under 'ARM pause' only the one pause cell and its word line")
        s5 = _st_scene(s_arm=lambda sym, era, arm: {"n365": 1} if arm == "cap2" else None)
        for k in [kk for kk in s5["su"] if kk[2] == "cap2"]:
            s5["su"][k]["blocks"] = {"B%d" % i: [i, 0.0] for i in range(5)}
        for k in [kk for kk in s5["su"] if kk[2] == A_CONTROL]:
            s5["su"][k]["blocks"] = {}
        seg = a_segment_lines(a_records(s5))
        gf = [x for x in seg if x.startswith("  cap2:")]
        check(len(gf) == 1 and gf[0].split("top blocks: ")[1].split("; ") == ["EURCAD early B4 -4", "EURCAD mid B4 -4", "GBPCAD early B4 -4"] and not any(x.startswith("  gF:") or x.startswith("  gH:") for x in seg), "a_segment_lines: at most the three largest blocks (56 blocks changed, exactly three printed), and no segment line for a gate arm")
        pa = plain_arms(a_records(_st_scene()), [{"hit": True, "id": 1}, {"hit": True, "id": 2}, {"hit": True, "id": 3}, {"hit": False, "id": 4}, {"hit": True, "id": 5, "incomplete": True}])
        check(any("Оправдались 3 из 5" in x for x in pa), "plain_arms counts the hits that are not incomplete")
        # plan_arms / pick_mini robustness
        env, rows = _st_arm_rows()
        _e, mid = _st_mid_rows(_st_env(cands=_st_cands()))
        m3 = pick_mini(rows, mid, lambda r: None)[2][1]
        no_ctl = [r for r in rows if not (r["sym"] == m3["sym"] and r["era"] == m3["era"] and r["arm"] == A_CONTROL)]
        pk = pick_mini(no_ctl, mid, lambda r: None)
        check(len(pk) == 7 and (pk[2][1]["sym"], pk[2][1]["era"]) != (m3["sym"], m3["era"]), "pick_mini: an arm whose cell has no control row is left out of the ladder-arm choice")
        zero = [dict(r, old_cycles=0) if (r["part"] == "tw_ctl" and r["sym"] == m3["sym"] and r["era"] == m3["era"]) else r for r in rows]
        pz = pick_mini(zero, mid, lambda r: None)
        check((pz[2][1]["sym"], pz[2][1]["era"]) != (m3["sym"], m3["era"]), "pick_mini: a control with no cycles cannot give a relative change, its cell is left out")


def both_cap_up():
    return lambda sym, era, arm: {"yearly": 0.16} if arm in ("cap2", "cap3") else None


def _st_kill_d(check, near) -> None:
    with _st_world(), _st_rules_on():
        # b_records and b_items details
        env, rows = _st_mid_rows()
        store = {}
        for r in rows:
            if r["arm_kind"] == "mdp":
                prow = next(x for x in rows if (x["sym"], x["sub"], x["arm"]) == (r["sym"], r["sub"], r["parent"]))
                cy = [_st_cy(1, 6, profit=1.0), _st_cy(1, 3, profit=2.0)]
                store[farm_doc(prow)] = _st_doc(list(cy))
                store[farm_doc(r)] = _st_doc(list(cy))
        e2 = _st_env(cands=_st_cands(), read_doc=lambda p: store.get(p), exists=lambda p: p in store or "fake" in p, unit_of=lambda p, sym, era, base: _st_unit(sym, era))
        kn = [dict(r, knees={"buy": 12, "sell": None}) if r["arm_kind"] == "mdp" else r for r in rows]
        rk = b_records(e2, kn, lambda m: None)
        check(all(not a["informative"] and a["exposure_k1"] == 0 for a in rk["arms"]), "b_records: a first changed knee that no basket reached is NOT informative (knee 12, deepest basket 6)")
        e3 = _st_env(cands=_st_cands(), read_doc=lambda p: store.get(p), exists=lambda p: p in store or "fake" in p, unit_of=lambda p, sym, era, base: None if "mdp" not in p else _st_unit(sym, era))
        check(all(a["money_equal"] is None for a in b_records(e3, rows, lambda m: None)["arms"]), "b_records: a unit that is not there gives money_equal None, not a crash")
        r1 = b_records(e2, rows, lambda m: None)
        check(all(c["have"] is False for c in r1["checks"]), "b_records: no second reference document, no check")
        for r in rows:
            if r["arm_kind"] == "par":
                sp = b_second_path(e2, r)
                if sp:
                    store[sp] = _st_doc([_st_cy(1, 6, profit=1.0), _st_cy(1, 3, profit=2.0)])
        r2 = b_records(e2, rows, lambda m: None)
        check(all(c["have"] is True and c["identical"] for c in r2["checks"]) and len(r2["checks"]) == 4, "b_records: a check is a record with have True")
        pr = next(r for r in rows if r["part"] == "mid_s_ctl_own")
        del store[farm_doc(pr)]
        r3 = b_records(e2, rows, lambda m: None)
        check(sum(1 for c in r3["checks"] if not c["have"]) == 1, "b_records: a missing parent of this launch gives a check with have False although the second reference exists")
        nr = [dict(r, ref2=None) if r["part"] == "mid_s_arm" else r for r in rows]
        nr_arm = next(r for r in nr if r["part"] == "mid_s_arm" and r["parent"] == pr["arm"])
        r4 = b_records(e2, nr, lambda m: None)
        a4 = [a for a in r4["arms"] if a["parent"] == pr["arm"] and a["part"] == "mid_s_arm"][0]
        check(a4["have"] is False and a4["launch"] == "same launch", "b_records: no parent document and no second reference -> have False, nothing invented")
        base = b_items(_st_bset())
        by = dict((i["id"], i) for i in base)
        check(by[132]["alts"] == [] and by[133]["alts"] == [] and by[136]["alts"] == [], "b_items: nothing differs -> no 'differing' alt")
        check(by[135]["value"] == "26 of 26 s19-served static parents reproduced in this launch" and by[137]["value"].endswith("(largest 2)") and by[137]["value"].startswith("45 of 45 arm rows have a basket deeper than the old stop in the parent's mid document"), "b_items: the values state the counts and the largest exposure")
        s_k = _st_bset()
        s_k["arms"][0]["knees"] = {"buy": 3, "sell": None}
        s_k["arms"][1]["knees"] = {"buy": None, "sell": 4}
        v138 = dict((i["id"], i) for i in b_items(s_k))[138]["value"]
        check(v138 == "0 of 45 rows informative on the first changed knee; rows with a first changed knee: 2", "(138): rows with a first changed knee are counted: %s" % v138)
        s_m = _st_bset(st_id=35)
        bad = next(a for a in s_m["arms"] if a["route"] == "static" and not a["identical"])
        bad["money_equal"] = False
        check(dict((i["id"], i) for i in b_items(s_m))[139]["hit"] is True, "(139): only IDENTICAL rows are asked whether the money follows")
        s_o = _st_bset(own=(9, 10))
        check(dict((i["id"], i) for i in b_items(s_o))[136]["alts"] and "differing:" in dict((i["id"], i) for i in b_items(s_o))[136]["alts"][0], "(136): the differing local-served parent is named")
        s_a = _st_bset(ad_id=8)
        check("differing:" in dict((i["id"], i) for i in b_items(s_a))[132]["alts"][0], "(132): the differing adaptive arm is named")
        tb = _st_bset()
        tb["arms"][0].update(sym="EURCAD", route="adaptive")
        tb["arms"][1].update(sym="GBPCAD", route="static", have=False)
        lines = b_tables(tb)
        eu = [x for x in lines if x.startswith("  EURCAD  adaptive")]
        check(len(eu) == 1 and eu[0].split()[2] == "1" and eu[0].split()[3] == "1", "b_tables: one line per leg and route with the number of arms and of identical ones: %s" % eu)
        check(not [x for x in lines if x.startswith("  GBPCAD  static")] and any(x.startswith("  AUDCAD  static") for x in lines), "b_tables: a leg whose arms have no documents is not listed")
        env_m, rows_m = _st_mid_rows()
        store_m = {}
        for r in rows_m:
            if r["arm_kind"] == "mdp":
                prow = next(x for x in rows_m if (x["sym"], x["sub"], x["arm"]) == (r["sym"], r["sub"], r["parent"]))
                store_m[farm_doc(prow)] = _st_doc([_st_cy(1, 6)])
                if r["sym"] != "USDJPY":
                    store_m[farm_doc(r)] = _st_doc([_st_cy(1, 6)])
        e5 = _st_env(cands=_st_cands(), read_doc=lambda p: store_m.get(p), exists=lambda p: p in store_m or "fake" in p, unit_of=lambda p, sym, era, base: _st_unit(sym, era))
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            write_json(rows_m, PLAN_PATH["mid"])
            txt = score_mid(e5, lambda m: None)
        line135 = [x for x in txt.splitlines() if x.startswith("  (135)") and "p=0.85:" in x][0]
        line132 = [x for x in txt.splitlines() if x.startswith("  (132)") and "p=0.93:" in x][0]
        check("INCOMPLETE: 2 arm rows without both documents" in txt and " INCOMPLETE p=" in line132 and " INCOMPLETE p=" not in line135, "score_mid: the size items are INCOMPLETE with the number of missing arm rows, the check items are not")
        # the report after a clean run, report-only
    with _st_world(), _st_rules_on():
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            envr, store, calls, outs, mem_calls = _st_mini_world(td)
            cmd_mini(envr, False, 6.0)
            rc = cmd_mini(envr, False, 6.0, True)
            t = open(MINI_REPORT, encoding="utf-8").read()
            check(rc == 0 and "SUMMARY: not a clean mini-run (report-only reading, the farm was not asked); 7 of 7 jobs judged ok" in t, "cmd_mini --report-only after a clean run: exit 0, but never the clean summary line")
        # the design details
        arms = _st_arm_rows()[1]
        mid = _st_mid_rows()[1]
        refused = build_arms(_st_env())[2]["refused"]
        ad = {}
        for r in arms:
            ad[(r["sym"], r["era"], r["arm"])] = _st_unit(r["sym"], r["era"])
        for x in refused:
            ad[(x["sym"], x["era"], x["arm"])] = _st_unit(x["sym"], x["era"])
        d = {"arms": arms, "mid": mid, "adaptive": ad, "refused": refused, "cost": {"arms": [], "mid": []}, "mini": []}
        a_l = a_lines_design(d)
        check(a_l[1].startswith("  rows: 14 static noop controls (stage 1) + 43 static arm documents (stage 2) = 57 jobs; arms cap 13, cap2 14, cap3 14, pause 1, tpause 1") and "gF" not in a_l[1] and "gH" not in a_l[1], "a_lines_design: the rows by role and arm (no gate arm among the jobs): %s" % a_l[1])
        check(a_l[2].startswith("  documented refusals (NO static twin, NOT launched): 28 documents of the gate arms gF 14, gH 14 - the engine refuses a static twin of an arm that carries riskoff windows (mini-run 1 of 28.10, M2)")
              and a_lines_design(dict(d, refused=[]))[2].startswith("  documented refusals (NO static twin, NOT launched): 0 documents of the gate arms none - "), "a_lines_design: the 28 documented refusals are counted by arm, and none is said as none")
        check(any(x.startswith("    cap     adaptive 0 won / 13 tied / 0 lost of 13; floor below the control in 0 of 13 cells; baskets 26 -> 26; stuck days 1300 -> 1300") for x in a_l), "a_lines_design: the adaptive facts of an arm from the units")
        check(a_l[3].startswith("  PER LEG (arms early | mid): USDJPY 3 | 3; USDCAD 2 | 3; NZDUSD 5 | 3"), "a_lines_design: the per-leg counts (57 rows: no gate arm in any leg): %s" % a_l[3])
        b_l = b_lines_design(d)
        check("adaptive 2 mdp arms + 2 farm parents (stage 1); static 4 mdp arms + 2 own parents (stage 2: parents only a LOCAL static document serves) + 2 same-launch check parents (stage 3, optional) = 12 jobs" in b_l[1], "b_lines_design: the rows by part: %s" % b_l[1])
        d_mid = dict(d, mid=[dict(r, knees={"buy": 3, "sell": None}) if r["part"] == "mid_a_arm" else r for r in mid])
        check("2 of the 45 arm rows have a knee" in defect_lines(d_mid)[1], "defect_lines: the count of rows with a first changed knee")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            write_json(arms, PLAN_PATH["arms"])
            write_json(mid, PLAN_PATH["mid"])
            env = _st_env(out=lambda m: None, cands=_st_cands(), unit_of=lambda p, sym, era, base: _st_unit(sym, era), exists=lambda p: True)
            cmd_design(env, DESIGN_REPORT)
            text = open(DESIGN_REPORT, encoding="utf-8").read()
        check("the rows are a SELECTED population" in text, "design: the first caveat of the mid package is in the report")


def _st_kill_e(check, near) -> None:
    """Third batch: the survivors of the second mutation run that a test could still pin."""
    with _st_world(), _st_rules_on():
        env = _st_env(cands=_st_cands())
        new_fn, old_fn = _st_rules()
        cands = b_candidates(env.base_fn, env.fresh_of, env.levp_of, new_fn, old_fn)
        champ_of = lambda sym: ("CAT_" + sym, "%08x" % (7 + len(sym)))                            # noqa: E731
        rows, notes, _i = plan_mid(cands, champ_of, lambda s, p_: None, lambda sym, cfg: [])
        check(all(r["catalog"] == "CAT_" + r["sym"] and r["run_id"] == "%08x" % (7 + len(r["sym"])) and r["champion"] == champ_text(r["catalog"], r["run_id"]) for r in rows), "plan_mid: every row names the champion's catalog and its 8-character run id")
        check(any("parent served by NOWHERE (own farm row)" in n for n in notes), "plan_mid: a parent served nowhere says so in its note")
        env, rows = _st_mid_rows()
        rows_p = [dict(r, knees={"buy": 3, "sell": None}) if r["arm_kind"] == "par" else r for r in rows]
        check(any("0 of 6 arm rows have one" in n for n in lint_mid(rows_p, env, complete=False)["notes"]), "lint_mid: only the ARM rows are counted for a first changed knee, parent rows are not")
        for label, drop_part, text in (("no adaptive arm rows", "mid_a_arm", "adaptive 0 arms / 2 parents"), ("no static arm rows", "mid_s_arm", "static 0 arms / 4 parents")):
            check(_st_has(lint_mid([r for r in rows if r["part"] != drop_part], env, complete=True), text), "lint_mid complete: %s -> %s" % (label, text))
        none_ctl = [r for r in rows if not r["part"].startswith("mid_s_ctl")]
        check(_st_has(lint_mid(none_ctl, env, complete=True), "static 4 arms / 0 parents"), "lint_mid complete: no static parent rows at all -> 'static 4 arms / 0 parents'")
        outs = []
        with _st_patched(_THIS, build_obj=lambda env_, name_: ([], ["n%d" % i for i in range(12)], {}), lint_of=lambda name_, rows_, env_, complete=True: {"problems": [], "warnings": [], "to_run": 0, "n": 0}):
            cmd_plan(_st_env(out=outs.append), "arms")
        check(sum(1 for o in outs if o.startswith("[T-619st] note:")) == 12 and not any("more notes" in o for o in outs), "cmd_plan: exactly 12 notes are all printed, no 'more notes' line")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            outs = []
            cmd_cost(_st_env(out=outs.append))
            check(any("plan arms, the history path" in o for o in outs) and any(o.startswith("    total") for o in outs), "cmd_cost: without plan files the tables of the plans built in memory are printed")
        # the per-arm agreement alt with ONE arm present
        s = _st_scene()
        for k in list(s["su"]):
            if k[2] not in ("cap", A_CONTROL):
                s["su"][k] = None
        t120 = _st_items_data(s)[120]
        check(any(x == "per arm: cap 13 of 13" for x in t120["alts"]), "(120): the per-arm alt lists only the arms that have a record: %s" % t120["alts"])
        # a mix of missing and present legs must still be scored
        s2 = _st_scene(s_arm=both_cap_up())
        for k in list(s2["su"]):
            if k[2] == "cap3" and k[0] == "GBPCHF":
                s2["su"][k] = None
            if k[2] == "cap2" and k[0] == "USDJPY":
                s2["su"][k] = None
        check(_st_items_data(s2)[123]["hit"] is True, "(123): one leg without a cap2 / cap3 document does not make the item NOT SCORABLE (6 legs positive)")
        # the exposure value of (137) with a spread of exposures
        st = _st_bset()
        for i, a in enumerate(st["arms"]):
            a["exposure_stop"] = 5 if i == 1 else 1 if i == 0 else 0
        v137 = dict((i["id"], i) for i in b_items(st))[137]
        check(v137["value"].startswith("2 of 45 arm rows have a basket deeper than the old stop in the parent's mid document") and v137["value"].endswith("(largest 5)") and v137["hit"] is False, "(137): the count of rows with exposure 1 or more and the largest exposure: %s" % v137["value"])
        check(by_id_incomplete(), "score_mid marks the size items (132, 133, 134, 137, 138, 139) INCOMPLETE and no other")
        # mini_ref with a missing second reference but an existing probe
        m7 = mini_ref(_st_env(read_doc=lambda p: {"path": p}, exists=lambda p: True), "M7", {"route": "static", "sym": "A", "era": "mid", "arm": "f_x", "ref2": None}, {})
        check(m7[0] is None and m7[1] == "the second reference (none)", "mini_ref M7: no second reference named -> None, whatever the file system says")
        # the design with a few arms only, and an exact per-leg line
        arms = _st_arm_rows()[1]
        mid = _st_mid_rows()[1]
        refused = build_arms(_st_env())[2]["refused"]
        ad = {}
        for r in arms:
            ad[(r["sym"], r["era"], r["arm"])] = _st_unit(r["sym"], r["era"], floor=100.0)
        for x in refused:
            ad[(x["sym"], x["era"], x["arm"])] = _st_unit(x["sym"], x["era"], floor=90.0 if x["arm"] == "gF" else 100.0)
        d = {"arms": arms, "mid": mid, "adaptive": ad, "refused": refused, "cost": {"arms": [], "mid": []}, "mini": []}
        al = a_lines_design(d)
        check(al[3] == "  PER LEG (arms early | mid): USDJPY 3 | 3; USDCAD 2 | 3; NZDUSD 5 | 3; GBPCHF 3 | 3; EURCAD 3 | 3; GBPCAD 3 | 3; NZDCHF 3 | 3", "a_lines_design: the arms per leg and era: %s" % al[3])
        check(any(x.startswith("    cap     adaptive 0 won / 13 tied / 0 lost of 13; floor below the control in 0 of 13 cells") for x in al) and any(x.startswith("    gF      adaptive 0 won / 14 tied / 0 lost of 14; floor below the control in 14 of 14 cells") for x in al), "a_lines_design: the floor count of an arm is its own (cap 0 of 13, gF 14 of 14)")
        only_gf = dict(d, adaptive=dict((k, v) for k, v in ad.items() if k[2] in ("gF", A_CONTROL)))
        al2 = a_lines_design(only_gf)
        check(any(x.startswith("    gF ") for x in al2) and not any(x.startswith("    cap ") for x in al2), "a_lines_design: an arm with no adaptive record has no line")
        bl = b_lines_design(dict(d, mid=[r for r in mid if not r["part"].startswith("mid_a")]))
        check("adaptive 0 mdp arms + 0 farm parents (stage 1)" in bl[1], "b_lines_design: a missing part counts as 0: %s" % bl[1])


def by_id_incomplete():
    with _st_world(), _st_rules_on():
        env_m, rows_m = _st_mid_rows()
        store_m = {}
        for r in rows_m:
            if r["arm_kind"] == "mdp":
                prow = next(x for x in rows_m if (x["sym"], x["sub"], x["arm"]) == (r["sym"], r["sub"], r["parent"]))
                store_m[farm_doc(prow)] = _st_doc([_st_cy(1, 6)])
                if r["sym"] != "USDJPY":
                    store_m[farm_doc(r)] = _st_doc([_st_cy(1, 6)])
        e5 = _st_env(cands=_st_cands(), read_doc=lambda p: store_m.get(p), exists=lambda p: p in store_m or "fake" in p, unit_of=lambda p, sym, era, base: _st_unit(sym, era))
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            write_json(rows_m, PLAN_PATH["mid"])
            txt = score_mid(e5, lambda m: None)
        words = {}
        for ln in txt.splitlines():
            for i in range(132, 140):
                if ln.startswith("  (%d) " % i) and ("p=" + ("%.2f" % PROB[i]) + ":") in ln:
                    words[i] = ln.split()[1]
        return [i for i, w in sorted(words.items()) if w == "INCOMPLETE"] == [132, 133, 134, 137, 138, 139]


def _st_kill_f(check, near) -> None:
    """Fourth batch: survivors of the fresh sample of the third mutation run."""
    saved = dict(_DEFAULTS)
    try:
        _DEFAULTS.clear()
        _DEFAULTS.update({"vol_ratio_min": 0.5})
        check(bound({"vol_ratio_min": 0.7}, "vol_ratio_min") == 0.7 and bound({}, "vol_ratio_min") == 0.5 and bound(None, "vol_ratio_min") == 0.5, "bound: the card's own field, else the SupervisorConfig default, also for a missing config")
    finally:
        _DEFAULTS.clear()
        _DEFAULTS.update(saved)
    plain = factor_envelope(2.0)
    withp = factor_envelope(2.0, probe=True)
    check(max(factor_envelope(5.0)) == 3.0 and 3.0 not in withp and len(withp) > len(plain) and set(plain) <= set(withp), "factor_envelope: the default ceiling is 3.0; the probe adds the cut factors (halves, never the ceiling) to every member")
    check(first_diff_knee([1, 2, 3], [1, 2]) is None, "first_diff_knee: lists of unequal length are compared on their common part")
    toy_eng = lambda cfg, s: dict((k, cfg.get("%s_%s" % (k, s))) for k in LOT_FIELDS)               # noqa: E731
    with _st_patched(_THIS, eng_of=toy_eng, lots_of=_st_toy_lots, envelope_of=lambda cfg, s, step=V_STEP: [2.0, 0.1]):
        check(adaptive_knees({"max_lot_buy": 3}, {"max_lot_buy": 5}) == {"buy": 3, "sell": None}, "adaptive_knees: a factor at which nothing differs after one that differs does not undo the knee")
    check(knee_exposure({"cycles_raw": [{"direction": 1}]}, {"buy": 1}) == 0, "knee_exposure: a cycle with no level count is at level 0")
    calls = []
    e = _st_env(card_cfg_fn=lambda c, r: calls.append(r) or {"x": 1})
    e.card_cfg("C", "abcdefgh1")
    e.card_cfg("C", "abcdefgh2")
    check(len(calls) == 1, "Env.card_cfg: a card is identified by its catalog and the first eight characters of the run id")
    d = _st_doc([_st_cy()], patch={"max_spread": 50}, catalog="C", run_id="abcdef123456")
    check(a_row("A", "early", A_CONTROL, "/p", d)["s1e"] is None and a_row("A", "early", A_CONTROL, "/p", d, True)["s1e"] == {"sub": SUB_S1E, "arm": "noop"} and "s1e" not in a_row("A", "early", "cap", "/p", d), "a_row: a control names the S1e noop only when told that it exists")
    with _st_world():
        env, rows = _st_arm_rows()
        rep = lint_arms([r for r in rows if not (r["sym"] == "EURCAD" and r["era"] == "early" and r["arm"] == A_CONTROL)], env)
        check(_st_has(rep, "EURCAD early: 0 controls in the plan, exactly one is needed"), "lint_arms: the message names the cell and the number of controls found")
        check(_st_has(lint_of("arms", [r for r in rows if r["arm"] != "cap2"], env), "the plan holds 0 cap2 arms, the reader's count is 14"), "lint_of: the default is the COMPLETE lint with the counts")
        with _st_rules_on():
            envm, rowsm = _st_mid_rows()
            check(_st_has(lint_of("mid", rowsm[:-1], envm), "the counts of T-616"), "lint_of mid: the default is the complete lint")
            check(_st_has(lint_mid(rowsm[:-1], envm), "the counts of T-616"), "lint_mid: the default is the complete lint")
        with _st_patched(_THIS, static_same=lambda a, b: a == b, same_everywhere=lambda a, b, step=V_STEP: a == b):
            envm2, rowsm2 = _st_mid_rows(_st_env(cands=_st_cands()))
            rep = lint_mid(rowsm2, envm2, complete=False)
            check(_st_has(rep, "the ladder at the static factor CHANGES") and _st_has(rep, "the corrected rule KEEPS this arm"), "lint_mid: the rule is asked with the arm's real raised stop (a ladder that depends on the stop is a change)")
        e_ratio = _st_env(sidecar_seconds=lambda sub, sym, arm, era: {"t514": 200.0 if arm == "cap2" else 100.0}.get(sub))
        r = _st_row(rows, "EURCAD", "early", "cap2")
        check(near(a_seconds(e_ratio, r), 200.0), "a_seconds: an S1e noop that is missing (None) gives ratio 1.0 even when the adaptive noop has a sidecar")
        outs, waits = [], []
        farm = object()
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            write_json(rows, PLAN_PATH["arms"])
            env_w = _st_env(out=outs.append, farm=farm, wait_for_memory=lambda f, g, s, sleep=None, clock=None, out=None: (waits.append((g, s)) or True, 99.0))
            cmd_launch(env_w, "arms", None, None, True, launcher=lambda *a, **k: 0)
            check(waits == [(MIN_AVAIL_GB, 0.0)], "cmd_launch: by default the memory is read once and not waited for")
            seen = []
            cmd_launch(env_w, "arms", launcher=lambda path, stage, era, farm=None, dry=False, hooks=None: seen.append(dry) or 0)
            check(seen == [False], "cmd_launch: not a dry run by default")
    with _st_patched(T508, measure=lambda leg: {"income": 1.0, "floor": 0.5, "trades": 1, "closed": 0.5, "terminal": 0.5}), _st_patched(T, window_epochs=lambda era: (0, int(T508._YEAR))), _st_patched(K, adjusted_leg=lambda doc, a, b: {}):
        check(near(money_of_doc({}, "early")["yearly"], 2.0), "money_of_doc: a floor between 0 and 1 still gives a ratio")
    one = a_records(_st_scene(s_ctl=lambda sym, era, arm: {"n365": 1}, s_arm=lambda sym, era, arm: {"n365": 0} if arm == "gF" else None))
    check(near(pooled_pct(one, "static", "gF"), -100.0), "pooled_pct: a control with ONE basket is a basis (-100 percent when the arm has none)")
    r_none = a_records(_st_scene(s_arm=lambda sym, era, arm: {"yearly": None} if (arm == "gF" and sym == "EURCAD" and era == "early") else {"yearly": 0.14} if arm == "gF" else None))
    check(near(mean_dratio(r_none, "static", "gF", "EURCAD"), 0.04) and near(mean_dratio(r_none, "static", "gF", "GBPCAD"), 0.04), "mean_dratio: a cell without a ratio is left out of the mean, not a crash")
    ks = [(sym, era, A_CONTROL) for sym in A_LEGS if sym != "NZDUSD" for era in ERAS]
    cm = dict((k, {"identical": i < 10, "n_differ": 3, "n_moved": 3}) for i, k in enumerate(ks))
    i117 = _st_items(cmp_e1=cm)[117]
    check(any(re.fullmatch(r"[A-Z]+ (early|mid): 3 positions, 3 moved", x) for x in i117["alts"]), "(117): a differing control is listed with its leg, era and counts: %s" % i117["alts"][:2])
    sx = _st_scene(s_arm=lambda sym, era, arm: {"yearly": 0.14} if arm == "gF" else None)
    for k in list(sx["su"]):
        if k[2] == "gF" and k[0] in ("USDJPY", "USDCAD", "NZDUSD", "GBPCHF", "EURCAD"):
            sx["su"][k] = None
    check(_st_items_data(sx)[124]["hit"] is False, "(124): two legs with a gF document are scored (not NOT SCORABLE)")
    sy = _st_none_arm(_st_scene(), "tpause")
    check(_st_items_data(sy)[130]["hit"] is None, "(130): with tpause missing the item is NOT SCORABLE")
    sz = _st_scene(s_arm=lambda sym, era, arm: {"yearly": 0.14} if arm in ("cap2", "cap3", "gF") else None)
    for k in list(sz["su"]):
        if k[2] == "gF" and k[0] not in ("USDJPY", "USDCAD"):
            sz["su"][k] = None
    check(_st_items_data(sz)[131]["hit"] is None, "(131): a transfer count needs a word for each of the three arms (gF has only two legs here)")
    seg = a_segment_lines(a_records(_st_scene()))
    check(any(x.startswith("  cap2:") and x.endswith("top blocks: none") for x in seg) and sum(1 for x in seg if x.endswith("top blocks: none")) == 3, "a_segment_lines: no block with a change says 'none' (cap, cap2 and cap3 each)")
    bs = _st_bset(money_bad=2)
    check(dict((i["id"], i) for i in b_items(bs))[139]["value"] == "43 of 45 identical rows have equal income and floor", "(139): the value counts the rows whose money follows the cycles")
    bt = _st_bset()
    for a in bt["arms"]:
        a["second"] = {"identical": True, "n_moved": 0, "path": "p"}
    bt["arms"][14]["second"]["identical"] = False
    ln = [x for x in b_tables(bt) if x.startswith("  AUDCAD  static")][0]
    check(ln.split()[2:4] == ["36", "36"] and "35 of 36" in ln, "b_tables: arms, identical to the parent, and identical to the second reference of how many: %s" % ln)
    check(mini_exit([("M1", 0, 1.0), ("M2", 1, 1.0)], [{"ok": True}, {"ok": True}], True) == 1, "mini_exit: ONE job that did not exit 0 makes the run not clean")
    with _st_world(), _st_rules_on():
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env1, store, calls1, outs1, _m = _st_mini_world(td)
            check(cmd_mini(env1) == 0 and len(calls1) == 7, "cmd_mini: by default the jobs RUN (dry is a flag)")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env2, _s, calls2, outs2, _m = _st_mini_world(td, problems=lambda sym, cfg: ["bad"] if sym == "AUDCAD" else [])
            check(cmd_mini(env2, False, 1.0) == 2 and calls2 == [] and any("PROBLEM" in o for o in outs2), "cmd_mini: a lint problem in plan mid ALONE stops the mini-run")
        with tempfile.TemporaryDirectory() as td, _st_paths(td):
            env3, _s, calls3, outs3, _m = _st_mini_world(td, problems=lambda sym, cfg: ["bad"] if sym == "NZDUSD" else [])
            check(cmd_mini(env3, False, 1.0) == 2 and calls3 == [], "cmd_mini: a lint problem in plan arms ALONE stops the mini-run")


def _st_toy_lots2(eng, f):
    return [1.0 + i * (float(eng.get("max_lot") or 0.0) if f < 1.5 else 0.0) for i in range(6)]


def _st_kill_g(check, near) -> None:
    """Fifth batch: the last survivors that a test could still pin, and the dispatch of main."""
    toy_eng = lambda cfg, s: dict((k, cfg.get("%s_%s" % (k, s))) for k in LOT_FIELDS)               # noqa: E731
    with _st_patched(_THIS, eng_of=toy_eng, lots_of=_st_toy_lots2, envelope_of=lambda cfg, s, step=V_STEP: [1.0, 2.0]):
        check(adaptive_knees({"max_lot_buy": 3}, {"max_lot_buy": 5}) == {"buy": 2, "sell": None}, "adaptive_knees: a larger factor at which nothing differs does not undo the knee found at a smaller one (the factors are walked in ascending order)")
    one = a_records(_st_scene(s_ctl=lambda sym, era, arm: {"n365": 1}, s_arm=lambda sym, era, arm: {"n365": 0} if arm == "pause" else None))
    check(near(pooled_pct(one, "static", "pause"), -100.0), "pooled_pct: a single cell whose control holds ONE basket is a basis")
    with _st_world(), _st_rules_on():
        arms = _st_arm_rows()[1]
        mid = _st_mid_rows()[1]
        d = {"arms": arms, "mid": [r for r in mid if not r["part"].startswith("mid_s")], "adaptive": {}, "cost": {"arms": [], "mid": []}, "mini": []}
        bl = b_lines_design(d)
        check("static 0 mdp arms + 0 own parents (stage 2: parents only a LOCAL static document serves) + 0 same-launch check parents (stage 3, optional) = 4 jobs" in bl[1], "b_lines_design: absent static parts count as 0: %s" % bl[1])
    rec = {}

    def rec_fn(name):
        def f(*a, **k):
            rec[name] = (a[1:], k)
            return 0
        return f
    names = ("cmd_plan", "cmd_check_plan", "cmd_cost", "cmd_mini", "cmd_launch", "cmd_progress", "cmd_score", "cmd_chain", "cmd_design")
    with _st_patched(_THIS, **dict((n, rec_fn(n)) for n in names)):
        check(main(["--plan", "arms", "--write"]) == 0 and rec["cmd_plan"][0] == ("arms", True), "main: --plan arms --write -> cmd_plan(env, 'arms', True)")
        check(main(["--plan", "mid"]) == 0 and rec["cmd_plan"][0] == ("mid", False), "main: --plan without --write does not write")
        check(main(["--check-plan", "mid"]) == 0 and rec["cmd_check_plan"][0] == ("mid",), "main: --check-plan mid")
        check(main(["--cost"]) == 0 and "cmd_cost" in rec, "main: --cost")
        main(["--mini"])
        check(rec["cmd_mini"][0] == (False, MINI_WAIT_H, False), "main: --mini waits MINI_WAIT_H hours by default and is not a dry or report-only run")
        main(["--mini", "--dry", "--report-only", "--wait-hours", "2.5"])
        check(rec["cmd_mini"][0] == (True, 2.5, True), "main: --mini --dry --report-only --wait-hours 2.5")
        main(["--launch", "mid", "--stage", "3", "--era", "mid", "--dry"])
        check(rec["cmd_launch"][0] == ("mid", 3, "mid", True, 0.0), "main: --launch passes the plan, stage, era, dry and a default wait of 0 hours")
        main(["--launch", "arms", "--wait-hours", "4"])
        check(rec["cmd_launch"][0] == ("arms", None, None, False, 4.0), "main: --launch --wait-hours 4")
        check(main(["--progress"]) == 0 and "cmd_progress" in rec, "main: --progress")
        main(["--score", "arms"])
        check(rec["cmd_score"][0] == ("arms", None), "main: --score arms without --out")
        main(["--score", "mid", "--out", "/x.txt"])
        check(rec["cmd_score"][0] == ("mid", "/x.txt"), "main: --score mid --out PATH")
        main(["--chain", "--write"])
        check(rec["cmd_chain"][0] == (True,), "main: --chain --write")
        main(["--design", "--out", "/y.txt"])
        check(rec["cmd_design"][0] == ("/y.txt",), "main: --design --out PATH")
        main(["--design"])
        check(rec["cmd_design"][0] == (DESIGN_REPORT,), "main: --design without --out writes the default report")
    st = []
    with _st_patched(_THIS, self_test=lambda: st.append(1) or 0):
        check(main(["--self-test"]) == 0 and st == [1], "main: --self-test runs the self-test")


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t619_static_twins self-test: a process start (ssh / engine) was attempted")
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
        print("t619_static_twins self-test FAILED: %d of %d checks" % (len(bad), n_checks[0]))
        return 1
    print("self-test t619_static_twins: OK (%d checks, %.1f s)" % (n_checks[0], time.time() - t0))
    return 0


SECTIONS = ("_st_consts", "_st_helpers", "_st_plan_arms", "_st_plan_mid", "_st_lint_arms", "_st_lint_mid", "_st_cost", "_st_commands", "_st_launch", "_st_judge", "_st_picks", "_st_mini", "_st_units", "_st_records", "_st_stats", "_st_render_arms", "_st_score_mid", "_st_chain", "_st_commands_text", "_st_design", "_st_env_misc", "_st_kill_a", "_st_kill_b", "_st_kill_c", "_st_kill_d", "_st_kill_e", "_st_kill_f", "_st_kill_g")


if __name__ == "__main__":
    sys.exit(main())
