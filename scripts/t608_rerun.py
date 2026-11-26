#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the comparison tables below are PAIRED (an arm against the control of the SAME core and leg, and against its own old card), decomposed (income and floor apart, the yearly ratio last) and carry a trades column; they are built from the hourly legs of the cards (t514.cell_metric), not from cards of a verdict_table, so scripts/verdict_table.py cannot take them
"""T-608: THE STAGE-1 ARMS RE-RUN ON THE CURRENT CORE (the debt behind the caveat 'the arms ran on three cores' of T-606).

WHAT IT DOES.  Re-runs the cap family, pause, tpause, gF and gH (46 arm-leg cards) and the 7 champion control cards = 53 cards on the farm, OUR tape 2022-06-01..2026-07-15, into a NEW catalog
run_catalog/T608_RERUN/<SYM> (the old cards live in run_catalog/T514_POOL and are never touched), then compares every new card with the old card of the same arm and leg and the new arm with the NEW control.
The dispatch is a COPY of scripts/t514_lever_tournament.farm_ours (same book pad, same per-side curves, same flags, same farm job server, memory-priced), as scripts/t613_stage1.cmd_ours_farm is; no existing
script or python_bridge file is edited.

THE TWO TRAPS THIS TOOL IS BUILT AROUND (both found by reading, 19.10.2026).
  1. THE STUDY CARD KEY HAS NO CORE IN IT.  input_fp = config + window + worker flags (python_bridge/study.py card_fingerprint, catalog/fingerprint.py); a re-run under the old catalog dir and key is answered
     'match' by _resume_refusal and nothing is computed.  Here: a NEW catalog dir, a guard that refuses to resume a card of ANOTHER core found in it (a copy of an old card would be 'matched' silently), and the judge
     asserts of every new card core_sha256[:8] == the local core and a captured_at younger than the run.
  2. THE GATE WINDOWS OF TODAY ARE NOT THE WINDOWS OF THE OLD CARDS.  pause, tpause, gF and gH take their windows from scripts/lever_gate.py; T-521 (commit 56776651, 02.10 13:56, AFTER the cards were written)
     made lever_gate.intervals CAUSAL, so today's windows differ (EURCAD 35 against 31).  A re-run on today's windows would change the core AND the lever and attribute the change to the core.  The old
     function is copied here as intervals_1002 (scripts/lever_gate.py at commit d2c5773f), and EVERY job is checked against the old card by input_fp before anything is shipped: the config of a job equals the
     config of its old card to the hash (56 of 56 cards, 19.10.2026), or the job is refused.

COMMANDS
    python -X utf8 scripts/t608_rerun.py --self-test
    python -X utf8 scripts/t608_rerun.py --plan                            # the 53 cards per wave, the fingerprint parity with the old cards, the identity of the 3 excluded cells, the new-catalog state
    python -X utf8 scripts/t608_rerun.py --mini [--dry] [--judge-only]     # the judged mini-run: gH on EURCAD, ONE card, against the old card; writes docs/reports/T608_rerun_mini.txt
    python -X utf8 scripts/t608_rerun.py --run 1|2|3 [--par 2] [--dry]     # one wave: a leg per child process, each child one farm dispatch; resumes by key; verifies every card at the end
    python -X utf8 scripts/t608_rerun.py --compare [--write PATH]          # all new cards against the old ones and the new control: verdicts moved, d income, d floor, cycles differing
    python -X utf8 scripts/t608_rerun.py --joint [--report] [--books lab,alfa]   # scripts/t604_joint_arms.py on the new catalog (tag _t608): the joint rows

WAVES.  1 = champion (the control), cap, gF, gH; 2 = pause, cap2, cap3; 3 = tpause (the slow one: 1640..6181 s a card originally).  USDCAD cap, gF and gH are NOT run: their old cards are the control's run
cycle for cycle and curve for curve (--plan proves it again); 25 + 21 + 7 = 53 cards.

Nothing here changes a live bot, a champion or python_bridge.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t514_lever_tournament as T14                # noqa: E402 - arm patches, the window, the verdict, the cell metric (never edited)

PROV = "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415))      # the word the T-612 report opens its second line with
STUDY = "t608_rerun"
OUT_CATALOG = os.path.join(ROOT, "run_catalog", "T608_RERUN")
OLD_CATALOG = os.path.join(ROOT, "run_catalog", "T514_POOL")
OLD_JOINT = os.path.join(ROOT, "logs", "t604", "lab_s1.json")
LOG_DIR = os.path.join(ROOT, "logs", "t608")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T608_rerun_mini.txt")
COMPARE_REPORT = os.path.join(ROOT, "docs", "reports", "T608_rerun_compare.txt")
JOINT_REPORT = os.path.join(ROOT, "docs", "reports", "T608_joint.txt")
JOINT_TAG = "_t608"
CORE_TASK = "41c36b9f"                             # the core the task was written for (commit 22d4f45c, 18.10 13:04)
OURS = tuple(T14.OURS)
LEGS = tuple(sorted(T14.LEGS))
CONTROL = "champion"
WAVES = {1: (CONTROL, "cap", "gF", "gH"), 2: ("pause", "cap2", "cap3"), 3: ("tpause",)}
SAME_AS_CONTROL = (("USDCAD", "cap"), ("USDCAD", "gF"), ("USDCAD", "gH"))
ARMS = tuple(a for w in sorted(WAVES) for a in WAVES[w] if a != CONTROL)
GATE_ARMS = ("gF", "gH", "pause", "tpause")
MINI_CELL = ("EURCAD", "gH")
SECONDS_DAY = 86400
SLACK_S = 600.0                                    # clock skew allowed between this machine and the farm in the freshness test
# the prediction of the mini-run (docs/tasks.yaml T-608 read_1019core, written BEFORE the run; not edited here)
P_CYCLES, P_DPROFIT, P_DINCOME = 4, 1.0, 1.0
MISS_CYCLES, MISS_DINCOME = 20, 5.0
P_MOVED_MAX = 2                                    # the whole re-run: the yearly-ratio verdict unchanged in at least 44 of 46 cells
CYC_KEYS = ("direction", "levels", "open_time", "close_time", "closed", "close_reason")
TOL_PROFIT = 1e-9


# ============================================================================== the cells

def cells(wave: int | None = None) -> list:
    """[(wave, sym, arm)] of the re-run: wave order, arm order of WAVES, legs sorted; the three cells that are the control's run are not in it."""
    out = []
    for w in sorted(WAVES):
        if wave is not None and w != wave:
            continue
        for arm in WAVES[w]:
            for sym in LEGS:
                if (sym, arm) in SAME_AS_CONTROL:
                    continue
                out.append((w, sym, arm))
    return out


def arms_of(sym: str, wave: int) -> list:
    return [a for (_w, s, a) in cells(wave) if s == sym]


# ============================================================================== the gate windows of the OLD cards

def intervals_1002(days: np.ndarray, votes: np.ndarray, min_votes: int, merge_gap: int) -> list:
    """scripts/lever_gate.intervals as it was at commit d2c5773f (02.10.2026 01:02), the function in force when the pause / tpause / gF / gH cards were written (T-521 made it causal at 13:56): every pair of on-days not more
    than merge_gap calendar days apart is ONE run, so a trading day that voted off between two on-days is gated on the strength of the LATER one.  Kept as it was so that the windows of a job equal the windows of its old card;
    the input_fp of the old card is the oracle (the config hash includes the windows): 56 of 56 old cards reproduced on 19.10."""
    on = np.flatnonzero(votes >= min_votes)
    out: list = []
    for i in on.tolist():
        d = int(days[i])
        if out and d - out[-1][2] <= merge_gap:
            out[-1][1] = (d + 1) * SECONDS_DAY
            out[-1][2] = d
        else:
            out.append([d * SECONDS_DAY, (d + 1) * SECONDS_DAY, d])
    return [[a, b] for a, b, _d in out]


def gate_windows(sym: str) -> list:
    """The alarm windows of a leg on OUR tape under the OLD interval rule, as t514.windows_for formats them (the votes and the clip are today's; only the merge rule is the old one)."""
    import lever_gate as G
    import t510_regime_markers as M
    a, b = T14.era_epochs("ours")
    days, votes = G.gate_days(sym, M.tape_of("ours"))
    if days is None:
        return []
    return T14.to_windows(G.clip(intervals_1002(days, votes, G.MIN_VOTES, G.MERGE_GAP_DAYS), a, b))


def gate_windows_current(sym: str) -> list:
    """What t514.windows_for gives today (the causal rule): printed by --plan beside the old rule, never used by a job."""
    return T14.windows_for(sym, "ours")["gate"]


# ============================================================================== the jobs

def real_world(sym: str) -> dict:
    """{base, gate, flags} of a leg: the padded champion config of the Robo book, the old-rule gate windows, the worker flags of t514.farm_ours."""
    import t215_realmoney as rm
    rm.set_profile("robo")
    return {"base": dict(rm.champion_config(sym, "robo")), "gate": gate_windows(sym), "flags": rm.flags_for("control")}


def job_config(sym: str, arm: str, base: dict, gate: list) -> dict:
    """The job of a card: the padded champion config, plus the arm's patch (t514.patch_for, the farm adds the patch to the padded config)."""
    cfg = dict(base)
    if arm != CONTROL:
        cfg.update(T14.patch_for(arm, base, {"gate": gate, "rand": [], "book": []}))
    return cfg


def real_fp(sym: str, cfg: dict, flags: list) -> str:
    from python_bridge.study import card_fingerprint
    return card_fingerprint(sym, cfg, OURS[0], OURS[1], flags)


def card_file(directory: str, sym: str, arm: str):
    for ext in (".json", ".json.gz"):
        q = os.path.join(directory, sym, arm + ext)
        if os.path.exists(q):
            return q
    return None


def read_card(path: str):
    from python_bridge.catalog import cardfile
    return cardfile.read_json(path)


def core8_of(card: dict) -> str:
    return str((((card or {}).get("payload") or {}).get("provenance") or {}).get("core_sha256") or "")[:8]


def captured_of(card: dict):
    s = (((card or {}).get("payload") or {}).get("provenance") or {}).get("captured_at")
    try:
        return dt.datetime.fromisoformat(str(s)).timestamp()
    except (TypeError, ValueError):
        return None


def old_info(sym: str, arm: str, reader=read_card, directory: str = OLD_CATALOG):
    """What the old card says about its input and its run: {input_fp, core8, seconds, peak_mb}, or None without a card."""
    q = card_file(directory, sym, arm)
    if q is None:
        return None
    c = reader(q)
    pl = (c.get("payload") or {})
    return {"input_fp": c.get("input_fp"), "core8": core8_of(c), "seconds": pl.get("total_seconds"), "peak_mb": pl.get("peak_memory_mb"), "path": q}


def parity(sym: str, arms: list, world: dict, old_fn=old_info, fp_fn=real_fp) -> list:
    """For each arm: the fingerprint of the job against the input_fp of the old card.  ok is True only when both exist and are equal."""
    out = []
    for arm in arms:
        cfg = job_config(sym, arm, world["base"], world["gate"])
        fp = fp_fn(sym, cfg, world["flags"])
        old = old_fn(sym, arm)
        out.append({"sym": sym, "arm": arm, "fp": fp, "old_fp": (old or {}).get("input_fp"), "ok": bool(old) and old.get("input_fp") is not None and old["input_fp"] == fp})
    return out


def stale_cards(directory: str, sym: str, arms: list, core8: str, reader=read_card) -> list:
    """Cards already lying in the new catalog under one of these keys whose core is NOT the expected one: [(arm, core8)].  Such a card would be 'matched' by the resume and silently kept."""
    out = []
    for arm in arms:
        q = card_file(directory, sym, arm)
        if q is None:
            continue
        c = core8_of(reader(q))
        if c != core8:
            out.append((arm, c or "-"))
    return out


def fresh(card: dict, since, slack: float = SLACK_S):
    """None when no start time is given, else whether the card was captured after `since` (epoch seconds, minus the clock slack)."""
    if since is None:
        return None
    cap = captured_of(card)
    return cap is not None and cap >= since - slack


# ============================================================================== cycles

def cycle_diff(old: list, new: list, tol: float = TOL_PROFIT) -> dict:
    """The cycles of two cards of the SAME window.  A cycle is matched by (direction, open_time); a matched pair DIFFERS when a field of CYC_KEYS differs or the profit differs by more than tol; a cycle with no
    twin of its open time is unmatched.  differing = the old cycles that were not reproduced as they were = unmatched old + differing pairs (the core-digger's '2 of 5280' on EURCAD: the basket that closed 17.6 s
    earlier and the cycle that opened at its close).  max_dprofit is over the matched pairs; dprofit_sum over all cycles."""
    pool: dict = {}
    for j, c in enumerate(new):
        pool.setdefault((c.get("direction"), c.get("open_time")), []).append(j)
    differing, only_old, pairs_diff, max_d, first = 0, 0, 0, 0.0, None
    taken = set()
    for i, c in enumerate(old):
        lst = pool.get((c.get("direction"), c.get("open_time")))
        if not lst:
            only_old += 1
            differing += 1
            if first is None:
                first = (i, c, None)
            continue
        j = lst.pop(0)
        taken.add(j)
        n = new[j]
        dp = abs(float(n.get("profit") or 0.0) - float(c.get("profit") or 0.0))
        max_d = max(max_d, dp)
        if dp > tol or any(c.get(k) != n.get(k) for k in CYC_KEYS):
            pairs_diff += 1
            differing += 1
            if first is None:
                first = (i, c, n)
    only_new = len(new) - len(taken)
    return {"n_old": len(old), "n_new": len(new), "differing": differing, "only_old": only_old, "only_new": only_new, "pairs_diff": pairs_diff, "max_dprofit": max_d,
            "dprofit_sum": sum(float(c.get("profit") or 0.0) for c in new) - sum(float(c.get("profit") or 0.0) for c in old), "first": first}


# ============================================================================== the metric and the judge of a pair

def real_metric(card: dict) -> dict:
    """{income, floor, yearly, trades, years}: the cell metric of t514 (the piggy-bank floor of t508 on the hourly curves, income = closed + the floating at the end), the one T-606 used."""
    import t508_floor_levers as F
    doc = F._doc_of_card(card, "")
    if doc is None:
        raise SystemExit("[T-608] a card without hourly curves cannot be measured")
    a, b = F._ep(OURS[0]), F._ep(OURS[1])
    m = T14.cell_metric(doc, a, b)
    return {k: m[k] for k in ("income", "floor", "yearly", "trades", "years")}


def riskoff_view(card: dict) -> dict:
    st = ((card or {}).get("payload") or {}).get("riskoff_stats") or {}
    return {"drain": dict(st.get("fired_drain") or {}), "flatten": dict(st.get("fired_flatten") or {}), "lots": st.get("drained_lots"), "events": len(st.get("events") or []), "events_list": list(st.get("events") or [])}


def judge_pair(old: dict, new: dict, expect8: str, since, metric_fn=real_metric) -> dict:
    """Every number of the mini-run: identity (core, freshness, input_fp, tape), the cycles, the money, the lever's own counters."""
    po, pn = (old.get("payload") or {}), (new.get("payload") or {})
    co = str((po.get("provenance") or {}).get("core_sha256") or "")
    cn = str((pn.get("provenance") or {}).get("core_sha256") or "")
    j = {"old_core": co[:8], "new_core": cn[:8], "old_core_full": co, "new_core_full": cn, "core_ok": bool(cn) and cn[:8] == expect8, "core_changed": bool(co) and bool(cn) and co != cn,
         "captured_at": (pn.get("provenance") or {}).get("captured_at"), "host": (pn.get("provenance") or {}).get("host"), "fresh": fresh(new, since),
         "fp_equal": new.get("input_fp") is not None and new.get("input_fp") == old.get("input_fp"), "fp": str(new.get("input_fp") or "")[:12],
         "ticks": (po.get("tick_count"), pn.get("tick_count")), "tape_equal": po.get("tick_cache_sha256") is not None and po.get("tick_cache_sha256") == pn.get("tick_cache_sha256"),
         "seconds": (po.get("total_seconds"), pn.get("total_seconds")), "peak_mb": (po.get("peak_memory_mb"), pn.get("peak_memory_mb")),
         "curves_equal": po.get("hourly_curves") is not None and po.get("hourly_curves") == pn.get("hourly_curves")}
    j["cycles"] = cycle_diff(po.get("cycles") or [], pn.get("cycles") or [])
    mo, mn = metric_fn(old), metric_fn(new)
    j["old_m"], j["new_m"] = mo, mn
    j["d_income"] = mn["income"] - mo["income"]
    j["d_floor"] = mn["floor"] - mo["floor"]
    ro, rn = riskoff_view(old), riskoff_view(new)
    j["riskoff"] = {"old": {k: v for k, v in ro.items() if k != "events_list"}, "new": {k: v for k, v in rn.items() if k != "events_list"}, "events_equal": ro["events_list"] == rn["events_list"]}
    return j


def score_mini(j: dict, expect8: str) -> dict:
    """The prediction of the mini-run by number: at most 4 cycles differ, max |d profit| under 1.0, |d income| under 1.0, input_fp equal, core == expect8.  MISS is named: more than 20 cycles or |d income| at least 5."""
    n = j["cycles"]["differing"]
    items = [(1, "cycles differing at most %d" % P_CYCLES, n <= P_CYCLES, "%d of %d" % (n, j["cycles"]["n_old"])),
             (2, "max |d profit| under %g" % P_DPROFIT, j["cycles"]["max_dprofit"] < P_DPROFIT, "%.4f" % j["cycles"]["max_dprofit"]),
             (3, "|d income| under %g" % P_DINCOME, abs(j["d_income"]) < P_DINCOME, "%.4f" % abs(j["d_income"])),
             (4, "input_fp equal to the old card's", bool(j["fp_equal"]), "yes" if j["fp_equal"] else "NO"),
             (5, "core_sha256[:8] = %s" % expect8, bool(j["core_ok"]), j["new_core"] or "-")]
    named_miss = n > MISS_CYCLES or abs(j["d_income"]) >= MISS_DINCOME
    hit = all(x[2] for x in items)
    return {"items": items, "named_miss": named_miss, "verdict": "HIT" if hit else ("MISS" if named_miss else "PARTIAL"), "n_hit": sum(1 for x in items if x[2])}


def reading_mini(j: dict) -> str:
    """What the mini-run says about the changed path (the question of the judged mini-run: did it fire, is there a number that could only appear if it did)."""
    cd = j["cycles"]
    if cd["differing"] == 0 and cd["only_new"] == 0 and abs(j["d_income"]) < 1e-9 and j["curves_equal"] and j["core_changed"]:
        return ("The new card is cycle for cycle and curve for curve the old one on a DIFFERENT core: the unit most exposed to R1, R2 and R3 (29 drains, gate windows, interleaved walk) shows NO footprint of the three "
                "cores' difference.  The finding for this unit is 'bit-identical'; the changed path did not visibly fire here.")
    if not j["core_changed"]:
        return "The new card carries the SAME core as the old one: nothing was learnt about the core (the run was not on a new core)."
    if cd["differing"] == 0 and cd["only_new"] == 0 and not j["curves_equal"]:
        return "The cycles are identical but the hourly curves differ: the floating or the margin of an open basket moved with the core (d income %.4f)." % j["d_income"]
    first = cd["first"]
    f = ""
    if first:
        f = " First differing cycle: old index %d (%s, %s knees, opened %s) %s." % (first[0], "buy" if first[1].get("direction") == 1 else "sell", first[1].get("levels"), str(first[1].get("open_time"))[:23],
                                                                              "has no twin by open time in the new card" if first[2] is None else
                                                                              "closes %s on the old core, %s on the new, profit %.3f against %.3f" % (str(first[1].get("close_time"))[:23], str(first[2].get("close_time"))[:23],
                                                                                                                                                  float(first[1].get("profit") or 0.0), float(first[2].get("profit") or 0.0)))
    return "The cores' difference IS visible on this unit: %d cycles differ, d income %.4f.%s" % (cd["differing"], j["d_income"], f)


def prov_line(command: str, sources: str) -> str:
    return "%s: written %s (by date) by `%s` from %s" % (PROV, time.strftime("%d.%m.%Y %H:%M"), command, sources)


def render_mini(j: dict, sc: dict, sym: str, arm: str, expect8: str, command: str = "python -X utf8 scripts/t608_rerun.py --mini", extra: list | None = None) -> str:
    cd = j["cycles"]
    L = ["T-608 MINI-RUN: %s ON %s RE-RUN ON THE CURRENT CORE %s AGAINST THE CARD OF %s (the judged mini-run, one unit)" % (arm, sym, j["new_core"] or "?", j["old_core"] or "?"),
         prov_line(command, "the new card run_catalog/T608_RERUN/%s/%s.json (farm job server, study %s, a copy of t514.farm_ours) and the old card run_catalog/T514_POOL/%s/%s.json; "
                   "the metric is t514.cell_metric on the hourly legs (income = closed + the floating at the end, floor = the piggy-bank machine, lab view).  No engine ran on this machine." % (sym, arm, STUDY, sym, arm)),
         "",
         "IDENTITY (is the new card a computation on the new core, of the same input?)",
         "  core_sha256  new %s (%s)  old %s (%s)  different cores: %s  new core = the local core %s: %s" % (j["new_core"], j["new_core_full"][:16] + "...", j["old_core"], j["old_core_full"][:16] + "...", "yes" if j["core_changed"] else "NO", expect8,
                                                                                                           "yes" if j["core_ok"] else "NO"),
         "  captured_at  %s on host %s; captured after the start of the run: %s" % (j["captured_at"], j["host"], {True: "yes", False: "NO - the card is OLD (a resume answered 'match')", None: "not tested (judge-only: the card was there before this run)"}[j["fresh"]]),
         "  input_fp     new %s...  equal to the old card's: %s  (the config, the gate windows, the window and the worker flags are the old card's)" % (j["fp"], "yes" if j["fp_equal"] else "NO"),
         "  tape         ticks old %s new %s; tick_cache_sha256 equal: %s" % (j["ticks"][0], j["ticks"][1], "yes" if j["tape_equal"] else "NO"),
         "  run          engine total seconds old %s new %s; peak memory MB old %s new %s" % (j["seconds"][0], j["seconds"][1], j["peak_mb"][0], j["peak_mb"][1]),
         "",
         "PRECONDITIONS OF ALL 53 JOBS (the same check as --plan)"] + list(extra or ["  (not computed)"]) + [
         "",
         "CYCLES",
         "  old %d cycles, new %d; differing (old cycles not reproduced as they were) %d = unmatched by open time %d + matched but different %d; new cycles without an old twin %d" % (cd["n_old"], cd["n_new"], cd["differing"], cd["only_old"], cd["pairs_diff"], cd["only_new"]),
         "  max |d profit| over matched pairs %.6f; sum of profits new minus old %.6f" % (cd["max_dprofit"], cd["dprofit_sum"]),
         "  hourly curves (both sides: hour, floating min / max / close, margin) equal to the old card's: %s" % ("yes" if j["curves_equal"] else "NO"),
         "MONEY (lab view; numerator and denominator apart)",
         "  income   old %.4f  new %.4f  d %.4f" % (j["old_m"]["income"], j["new_m"]["income"], j["d_income"]),
         "  floor    old %.4f  new %.4f  d %.4f" % (j["old_m"]["floor"], j["new_m"]["floor"], j["d_floor"]),
         "  trades   old %s  new %s;  yearly ratio old %.6f  new %.6f" % (j["old_m"]["trades"], j["new_m"]["trades"], j["old_m"]["yearly"], j["new_m"]["yearly"]),
         "THE LEVER'S OWN COUNTERS (riskoff_stats)",
         "  old: %s" % json.dumps(j["riskoff"]["old"], sort_keys=True),
         "  new: %s" % json.dumps(j["riskoff"]["new"], sort_keys=True),
         "  the events lists are equal: %s" % ("yes" if j["riskoff"]["events_equal"] else "NO"),
         "",
         "PREDICTION (docs/tasks.yaml T-608 read_1019core, written before the run): at most %d of 5141 cycles differ, max |d profit| under %g, |d income| under %g, input_fp equal, core %s; the miss is more than %d cycles or |d income| at least %g" %
         (P_CYCLES, P_DPROFIT, P_DINCOME, expect8, MISS_CYCLES, MISS_DINCOME)]
    for i, text, ok, detail in sc["items"]:
        L.append("  (%d) %s: %s (%s)" % (i, text, "HIT" if ok else "MISS", detail))
    L += ["  SCORE: %d of %d HIT; the named miss (more than %d cycles or |d income| at least %g) %s; VERDICT %s" % (sc["n_hit"], len(sc["items"]), MISS_CYCLES, MISS_DINCOME, "FIRED" if sc["named_miss"] else "did not fire", sc["verdict"]),
          "",
          "READING: " + reading_mini(j),
          "NOT ESTABLISHED: one unit, one leg; the lever-specific code is untouched by the core difference by the core-digger's reading (docs/reports/T608_core_diff.txt), so this unit measures only the shared walk (R1, R2) and R3 on gH; the other 45 cards are the wave runs.",
          ]
    return "\n".join(L) + "\n"


# ============================================================================== the dispatch (a copy of t514.farm_ours)

def farm_dispatch(sym: str, jobs: dict, cat: str, log=print):
    """A COPY of t514_lever_tournament.farm_ours' dispatch (warm-up, dispatch_configs with the same arguments, the retry of t509): same book pad and per-side curves (they are in the padded config), same flags, same farm
    job server (memory-priced by mem_per_worker_for), local fallback disabled.  Returns (results, failures)."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K9
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")

    def warm():
        ok, lines = FW.warm(sym, OURS[0], OURS[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    return K9.dispatch_retry(lambda: dispatch_configs(STUDY, jobs, sym, OURS[0], OURS[1], rm.flags_for("control"), cat, mem_per_worker_mb=mem_per_worker_for(sym, OURS[0], OURS[1]),
                                                      local_per_worker_gb=3.0, local_cap=0, job_timeout=14400, allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)


def live_core8() -> str:
    from python_bridge import provenance
    return provenance.core_sha256()[:8]


def core_gate(accept: str | None, live: str, log=print) -> int:
    """0 when the local core is the one the task was written for (or the operator accepted the live one by name); else 6."""
    if live == CORE_TASK or (accept and accept == live):
        return 0
    log("[T-608] the local core is %s, the task was written for %s: a re-run on another core is another experiment.  Pass --accept-core %s if that is intended." % (live, CORE_TASK, live))
    return 6


def leg_run(sym: str, wave: int, accept: str | None = None, arms: list | None = None, dry: bool = False, log=print, world_fn=real_world, dispatch=farm_dispatch, reader=read_card, live_fn=live_core8,
            directory: str = OUT_CATALOG, now=time.time) -> int:
    """One farm dispatch for one leg and one wave (or the given arms).  Order: core gate, jobs, fingerprint parity with the OLD cards (any mismatch refuses), the stale-card guard of the new catalog, the dispatch,
    then every requested card must exist with the expected core and (if it was computed by this call) a captured_at younger than the call.  Exit: 0 ok, 2 farm refused, 4 a card failed the judge, 5 parity, 6 core, 7 stale."""
    live = live_fn()
    rc = core_gate(accept, live, log)
    if rc:
        return rc
    arms = list(arms) if arms is not None else arms_of(sym, wave)
    if not arms:
        log("[T-608] %s wave %s: no cards" % (sym, wave))
        return 0
    world = world_fn(sym)
    par = parity(sym, arms, world)
    bad = [p for p in par if not p["ok"]]
    if bad:
        for p in bad:
            log("[T-608] %s %s: the job does NOT reproduce the old card's input_fp (job %s..., old %s) - refused: it would change the config, not only the core" % (sym, p["arm"], p["fp"][:12], str(p["old_fp"])[:12]))
        return 5
    st = stale_cards(directory, sym, arms, live, reader)
    if st:
        log("[T-608] %s: cards of ANOTHER core lie in the new catalog and would be resumed silently: %s - move them away" % (sym, ", ".join("%s (%s)" % x for x in st)))
        return 7
    jobs = {arm: job_config(sym, arm, world["base"], world["gate"]) for arm in arms}
    cat = os.path.join(directory, sym)
    pre = {arm for arm in arms if card_file(directory, sym, arm)}
    log("[T-608] %s wave %s: %d jobs (%s); %d already in the new catalog (resumed)%s" % (sym, wave, len(jobs), ", ".join(arms), len(pre), " - DRY, nothing shipped" if dry else ""))
    if dry:
        return 0
    os.makedirs(cat, exist_ok=True)
    started = now()
    res, fail = dispatch(sym, {a: jobs[a] for a in arms if a not in pre}, cat, log) if len(pre) < len(arms) else ({}, {})
    if fail:
        log("[T-608] %s: farm refused: %s" % (sym, "; ".join("%s: %s" % (k, str(v).strip().splitlines()[-1][:160] if str(v).strip() else "?") for k, v in sorted(fail.items()))))
        return 2
    problems = 0
    for arm in arms:
        q = card_file(directory, sym, arm)
        if q is None:
            log("[T-608] %s %s: NO CARD after the dispatch" % (sym, arm))
            problems += 1
            continue
        c = reader(q)
        if core8_of(c) != live:
            log("[T-608] %s %s: the card carries core %s, expected %s" % (sym, arm, core8_of(c) or "-", live))
            problems += 1
        if arm not in pre and fresh(c, started) is not True:
            log("[T-608] %s %s: the card was NOT captured during this call (captured_at %s)" % (sym, arm, (c.get("payload") or {}).get("provenance", {}).get("captured_at")))
            problems += 1
        if c.get("input_fp") != par[arms.index(arm)]["fp"]:
            log("[T-608] %s %s: the card's input_fp is not the job's" % (sym, arm))
            problems += 1
    log("[T-608] %s wave %s: %d cards checked, %d problems" % (sym, wave, len(arms), problems))
    return 4 if problems else 0


def run_wave(wave: int, par: int, accept: str | None, dry: bool = False, log=print, starter=None, poll: float = 20.0, sleep=time.sleep, live_fn=live_core8) -> int:
    """One wave: a child process per leg (`--leg-run SYM --wave W`), at most `par` at a time; a child that fails is logged and the others go on (the dispatch resumes by key, so a second call finishes the rest).
    Exit 0 when every child exited 0, else 3."""
    rc = core_gate(accept, live_fn(), log)
    if rc:
        return rc
    todo = sorted({s for (_w, s, _a) in cells(wave)})
    if not todo:
        log("[T-608] wave %s is empty" % wave)
        return 0
    os.makedirs(LOG_DIR, exist_ok=True)

    def default_start(sym):
        cmd = [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--leg-run", sym, "--wave", str(wave)] + (["--accept-core", accept] if accept else []) + (["--dry"] if dry else [])
        return subprocess.Popen(cmd, cwd=ROOT, stdout=open(os.path.join(LOG_DIR, "run_w%d_%s.log" % (wave, sym)), "a", encoding="utf-8"), stderr=subprocess.STDOUT)
    start = starter or default_start
    live, failed, done = [], [], []
    log("[T-608] wave %d: legs %s, %d cards, %d at a time%s" % (wave, ", ".join(todo), len(cells(wave)), par, " (DRY)" if dry else ""))
    while todo or live:
        for p, s in list(live):
            r = p.poll()
            if r is not None:
                live.remove((p, s))
                (failed if r else done).append((s, r))
                log("[T-608] %s: child exited %s" % (s, r))
        while todo and len(live) < par:
            s = todo.pop(0)
            live.append((start(s), s))
            log("[T-608] %s: started" % s)
        if todo or live:
            sleep(poll)
    log("[T-608] wave %d: %d legs done, %d failed %s" % (wave, len(done), len(failed), failed))
    return 3 if failed else 0


# ============================================================================== --plan and the state of the new catalog

def state_of(directory: str, sym: str, arm: str, core8: str, reader=read_card) -> str:
    q = card_file(directory, sym, arm)
    if q is None:
        return "-"
    c = core8_of(reader(q))
    return "present core %s%s" % (c or "-", "" if c == core8 else " STALE")


def same_as_control(sym: str, arm: str, reader=read_card, directory: str = OLD_CATALOG) -> bool:
    """The old card of `arm` equals the old control card of the leg in cycles and in hourly curves."""
    qa, qc = card_file(directory, sym, arm), card_file(directory, sym, CONTROL)
    if qa is None or qc is None:
        return False
    a, c = reader(qa).get("payload") or {}, reader(qc).get("payload") or {}
    return a.get("cycles") == c.get("cycles") and a.get("hourly_curves") == c.get("hourly_curves")


def plan_rows(world_fn=real_world, old_fn=old_info, fp_fn=real_fp, directory: str = OUT_CATALOG, core8: str = CORE_TASK, reader=read_card) -> dict:
    rows, windows = [], {}
    by_leg = {}
    for w, sym, arm in cells():
        by_leg.setdefault(sym, []).append((w, arm))
    for sym in LEGS:
        world = world_fn(sym)
        arms = [a for _w, a in by_leg.get(sym, [])]
        par = {p["arm"]: p for p in parity(sym, arms, world, old_fn, fp_fn)}
        windows[sym] = len(world["gate"])
        for w, arm in by_leg.get(sym, []):
            o = old_fn(sym, arm) or {}
            rows.append({"wave": w, "sym": sym, "arm": arm, "fp_ok": par[arm]["ok"], "old_core": o.get("core8"), "old_seconds": o.get("seconds"), "old_peak_mb": o.get("peak_mb"),
                         "new": state_of(directory, sym, arm, core8, reader)})
    return {"rows": rows, "windows": windows}


def parity_lines(plan: dict, current_windows: dict | None = None) -> list:
    """The two facts every wave stands on: the jobs reproduce the input_fp of their old cards, and the gate windows are those of the old rule (not of today's causal one)."""
    rows = plan["rows"]
    n_ok = sum(1 for r in rows if r["fp_ok"])
    return ["FINGERPRINT PARITY: %d of %d jobs reproduce the input_fp of their old card (config, gate windows, window, flags); a job that does not is refused by --mini and --run" % (n_ok, len(rows)),
            "GATE WINDOWS (pause, tpause, gF, gH): the OLD rule (lever_gate at d2c5773f, kept as intervals_1002) gives %s windows a leg; today's causal rule (T-521) %s" % (
                ", ".join("%s %d" % (s, n) for s, n in sorted(plan["windows"].items())), ", ".join("%s %d" % (s, n) for s, n in sorted((current_windows or {}).items())) if current_windows else "not computed")]


def render_plan(plan: dict, live: str, same: dict, current_windows: dict | None = None) -> str:
    rows = plan["rows"]
    L = ["T-608 PLAN: the stage-1 arms re-run on the current core, %d cards in %d waves (catalog run_catalog/T608_RERUN, study %s)" % (len(rows), len(WAVES), STUDY),
         "local core %s; the task was written for %s%s" % (live, CORE_TASK, "" if live == CORE_TASK else "  - THE CORE MOVED: --mini and --run refuse without --accept-core %s" % live)]
    for w in sorted(WAVES):
        rs = [r for r in rows if r["wave"] == w]
        sec = sum(float(r["old_seconds"] or 0.0) for r in rs)
        L += ["", "WAVE %d: %s - %d cards, original engine seconds %d (sum), largest peak %.1f GB" % (w, ", ".join(WAVES[w]), len(rs), sec, max([float(r["old_peak_mb"] or 0.0) for r in rs] + [0.0]) / 1024.0),
              "  arm       leg      fingerprint = old card's   old core   old seconds  old peak MB   new catalog"]
        for r in rs:
            L.append("  %-9s %-8s %-26s %-10s %11s %12s   %s" % (r["arm"], r["sym"], "yes" if r["fp_ok"] else "NO - REFUSED", r["old_core"] or "-", "%d" % r["old_seconds"] if r["old_seconds"] else "-",
                                                                "%d" % r["old_peak_mb"] if r["old_peak_mb"] else "-", r["new"]))
    L += [""] + parity_lines(plan, current_windows)
    L += ["", "EXCLUDED CELLS (the old card IS the control's run): " + "; ".join("%s %s: cycles and hourly curves equal to the old control card: %s" % (s, a, "YES" if same.get((s, a)) else "NO - THE CELL MUST BE RUN") for s, a in SAME_AS_CONTROL)]
    per = {}
    for r in rows:
        per[r["arm"]] = per.get(r["arm"], 0) + 1
    L.append("COUNTS: " + ", ".join("%s %d" % (a, per.get(a, 0)) for a in (CONTROL,) + ARMS) + "; arms %d, control %d, total %d" % (sum(v for k, v in per.items() if k != CONTROL), per.get(CONTROL, 0), len(rows)))
    return "\n".join(L) + "\n"


def cmd_plan(log=print) -> int:
    live = live_core8()
    plan = plan_rows()
    cur = {}
    for sym in LEGS:
        cur[sym] = len(gate_windows_current(sym))
    same = {(s, a): same_as_control(s, a) for s, a in SAME_AS_CONTROL}
    txt = render_plan(plan, live, same, cur)
    log(txt)
    bad = [r for r in plan["rows"] if not r["fp_ok"]]
    return 5 if bad or not all(same.values()) else 0


# ============================================================================== --mini

def parse_since(text: str | None):
    """Epoch seconds of an ISO time given with --since (a naive time is this machine's local time, as the clock of the report is), or None."""
    if not text:
        return None
    return dt.datetime.fromisoformat(text).timestamp()


def cmd_mini(accept: str | None, dry: bool, judge_only: bool, since_text: str | None = None, log=print) -> int:
    sym, arm = MINI_CELL
    live = live_core8()
    rc = core_gate(accept, live, log)
    if rc:
        return rc
    old_path = card_file(OLD_CATALOG, sym, arm)
    if old_path is None:
        log("[T-608] no old card for %s %s" % (sym, arm))
        return 1
    started = time.time()
    pre = card_file(OUT_CATALOG, sym, arm) is not None
    if not judge_only:
        rc = leg_run(sym, 1, accept, arms=[arm], dry=dry, log=log)
        if rc or dry:
            return rc
    new_path = card_file(OUT_CATALOG, sym, arm)
    if new_path is None:
        log("[T-608] no new card for %s %s (judge-only on an empty catalog)" % (sym, arm))
        return 1
    new, old = read_card(new_path), read_card(old_path)
    since = parse_since(since_text) if judge_only else (None if pre else started)
    j = judge_pair(old, new, live, since)
    sc = score_mini(j, live)
    pre_lines = ["  " + x for x in parity_lines(plan_rows(), {s: len(gate_windows_current(s)) for s in LEGS})]
    txt = render_mini(j, sc, sym, arm, live, "python -X utf8 scripts/t608_rerun.py --mini" + (" --judge-only" + (" --since %s" % since_text if since_text else "") if judge_only else ""), pre_lines)
    log(txt)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(txt)
    log("[T-608] written %s" % MINI_REPORT)
    return 0 if sc["verdict"] != "MISS" and j["core_ok"] else 4


# ============================================================================== --compare

def load_old_joint(path: str = OLD_JOINT):
    """{(arm, sym): single_v} of the T-606 joint file (lab view) and its control rows {sym: yearly}, or None when the file is not there."""
    try:
        with io.open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    out = {}
    for arm, a in (d.get("arms") or {}).items():
        for r in a.get("rows") or []:
            if r.get("card") and not r.get("same"):
                out[(arm, r["sym"])] = r.get("single_v")
    return {"verdict": out, "ctl": {s: (v or {}).get("yearly") for s, v in (d.get("single0") or {}).items()}}


def compare_rows(core8: str, reader=read_card, metric_fn=real_metric, out_dir: str = OUT_CATALOG, old_dir: str = OLD_CATALOG, log=print) -> list:
    """One row per card that exists in the new catalog: identity, cycles against the old card, metrics of the new and the old card, and of the NEW and OLD control of the leg (the arm rows carry them)."""
    rows = []
    for sym in LEGS:
        qn_c, qo_c = card_file(out_dir, sym, CONTROL), card_file(old_dir, sym, CONTROL)
        ctl_new = ctl_old = None
        if qn_c and qo_c:
            cn, co = reader(qn_c), reader(qo_c)
            ctl_new, ctl_old = metric_fn(cn), metric_fn(co)
            rows.append({"sym": sym, "arm": CONTROL, "core": core8_of(cn), "core_ok": core8_of(cn) == core8, "cyc": cycle_diff((co.get("payload") or {}).get("cycles") or [], (cn.get("payload") or {}).get("cycles") or []),
                         "new": ctl_new, "old": ctl_old, "ctl_new": None, "ctl_old": None, "fp_equal": cn.get("input_fp") == co.get("input_fp")})
            del cn, co
        for arm in ARMS:
            if (sym, arm) in SAME_AS_CONTROL:
                continue
            qn, qo = card_file(out_dir, sym, arm), card_file(old_dir, sym, arm)
            if not qn or not qo:
                continue
            cn, co = reader(qn), reader(qo)
            rows.append({"sym": sym, "arm": arm, "core": core8_of(cn), "core_ok": core8_of(cn) == core8, "cyc": cycle_diff((co.get("payload") or {}).get("cycles") or [], (cn.get("payload") or {}).get("cycles") or []),
                         "new": metric_fn(cn), "old": metric_fn(co), "ctl_new": ctl_new, "ctl_old": ctl_old, "fp_equal": cn.get("input_fp") == co.get("input_fp")})
            del cn, co
        log("[T-608] %s: compared" % sym)
    return rows


def band_edge(r0, r1, tie: float = T14.TIE):
    """(r1 - r0) in units of the tie band max(tie x the larger, 0.005): beyond +1 a win, beyond -1 a loss, in between a tie (the same arithmetic as t514.verdict)."""
    if r0 is None or r1 is None or r0 != r0 or r1 != r1:
        return None
    return (r1 - r0) / max(tie * max(abs(r0), abs(r1)), 0.005)


def judge_rows(rows: list, old_joint) -> dict:
    """The verdict of every arm card against the NEW control and against the OLD control (recomputed), next to the verdict printed in the T-606 joint file; the cells whose verdict moved."""
    out = []
    for r in rows:
        if r["arm"] == CONTROL:
            continue
        v_new = T14.verdict(r["ctl_new"]["yearly"], r["new"]["yearly"]) if r["ctl_new"] else None
        v_old_re = T14.verdict(r["ctl_old"]["yearly"], r["old"]["yearly"]) if r["ctl_old"] else None
        v_old = (old_joint or {}).get("verdict", {}).get((r["arm"], r["sym"]), v_old_re) if old_joint else v_old_re
        e_new = band_edge(r["ctl_new"]["yearly"], r["new"]["yearly"]) if r["ctl_new"] else None
        e_old = band_edge(r["ctl_old"]["yearly"], r["old"]["yearly"]) if r["ctl_old"] else None
        out.append({"sym": r["sym"], "arm": r["arm"], "v_old": v_old, "v_old_re": v_old_re, "v_new": v_new, "moved": v_new is not None and v_old is not None and v_new != v_old,
                    "file_disagrees": bool(old_joint) and v_old_re is not None and v_old is not None and v_old != v_old_re, "e_old": e_old, "e_new": e_new,
                    "d_income": r["new"]["income"] - r["old"]["income"], "floor_x": (r["new"]["floor"] / r["old"]["floor"]) if r["old"]["floor"] else None, "trades": r["new"]["trades"], "ctl_trades": (r["ctl_new"] or {}).get("trades"),
                    "differing": r["cyc"]["differing"], "n_old": r["cyc"]["n_old"], "core_ok": r["core_ok"], "fp_equal": r["fp_equal"]})
    n = len(out)
    comparable = [x for x in out if x["v_new"] is not None and x["v_old"] is not None]
    moved = [x for x in comparable if x["moved"]]
    per = {}
    for x in comparable:
        a = per.setdefault(x["arm"], {"n": 0, "old": {"win": 0, "loss": 0, "tie": 0}, "new": {"win": 0, "loss": 0, "tie": 0}, "moved": 0})
        a["n"] += 1
        a["old"][x["v_old"]] += 1
        a["new"][x["v_new"]] += 1
        a["moved"] += 1 if x["moved"] else 0
    return {"cells": out, "n": n, "comparable": len(comparable), "moved": moved, "per_arm": per, "disagree": [x for x in out if x["file_disagrees"]],
            "predict": "INCOMPLETE (%d of 46 cells comparable)" % len(comparable) if len(comparable) < 46 else ("HIT" if len(moved) <= P_MOVED_MAX else "MISS")}


def render_compare(rows: list, jd: dict, old_joint_found: bool, core8: str) -> str:
    L = ["T-608 COMPARE: the stage-1 arms on the core %s against the old cards (T514_POOL) and against the NEW control, our tape 2022-06-01..2026-07-15" % core8,
         prov_line("python -X utf8 scripts/t608_rerun.py --compare", "the cards of run_catalog/T608_RERUN (new) and run_catalog/T514_POOL (old); the metric is t514.cell_metric (lab view); the old verdict is %s; the tie band is t514.verdict's (2 percent of the larger ratio, at least 0.005)" %
                   ("the single-leg verdict printed in logs/t604/lab_s1.json, the file behind docs/reports/T606_stage1_joint.txt" if old_joint_found else "RECOMPUTED from the old cards (logs/t604/lab_s1.json not found)")),
         ""]
    ctl = [r for r in rows if r["arm"] == CONTROL]
    L += ["THE CONTROL (champion): new core against the old control, cycle for cycle",
          "leg      core ok  input_fp equal  cycles differing  d income  d floor  trades new/old  yearly new / old"]
    for r in ctl:
        L.append("%-8s %-8s %-15s %7d of %-6d %9.2f %8.2f  %6d/%-6d  %.4f / %.4f" % (r["sym"], "yes" if r["core_ok"] else "NO", "yes" if r["fp_equal"] else "NO", r["cyc"]["differing"], r["cyc"]["n_old"], r["new"]["income"] - r["old"]["income"],
                                                                                    r["new"]["floor"] - r["old"]["floor"], r["new"]["trades"], r["old"]["trades"], r["new"]["yearly"], r["old"]["yearly"]))
    L += ["", "THE ARMS (verdict = t514 verdict of the yearly ratio, win / loss / tie, the arm against the control of ITS core; edge = (arm - control) in tie bands, beyond +-1 a win or a loss)",
          "arm      leg      old v  new v  moved  edge old  edge new  d income   floor x  trades arm/ctl  cycles differing  core ok  fp equal"]
    for x in sorted(jd["cells"], key=lambda c: (ARMS.index(c["arm"]), c["sym"])):
        L.append("%-8s %-8s %-6s %-6s %-6s %8s %9s %9.1f %9s  %6s/%-6s  %7d of %-6d %-8s %s" % (x["arm"], x["sym"], x["v_old"] or "-", x["v_new"] or "-", "MOVED" if x["moved"] else "-",
                                                                                           "%.2f" % x["e_old"] if x["e_old"] is not None else "-", "%.2f" % x["e_new"] if x["e_new"] is not None else "-", x["d_income"],
                                                                                           "%.4f" % x["floor_x"] if x["floor_x"] is not None else "-", x["trades"], x["ctl_trades"] if x["ctl_trades"] is not None else "-",
                                                                                           x["differing"], x["n_old"], "yes" if x["core_ok"] else "NO", "yes" if x["fp_equal"] else "NO"))
    L += ["", "PER ARM (cells compared; old won/lost/tied; new won/lost/tied; moved)"]
    for arm in ARMS:
        a = jd["per_arm"].get(arm)
        if a:
            L.append("  %-8s %2d   old %d/%d/%d   new %d/%d/%d   moved %d" % (arm, a["n"], a["old"]["win"], a["old"]["loss"], a["old"]["tie"], a["new"]["win"], a["new"]["loss"], a["new"]["tie"], a["moved"]))
    L += ["", "SUMMARY: %d arm cells compared (%d with a card, the rest lack a new control or a card); verdicts MOVED in %d: %s" % (jd["comparable"], jd["n"], len(jd["moved"]),
                                                                                                        ", ".join("%s %s %s->%s" % (x["arm"], x["sym"], x["v_old"], x["v_new"]) for x in jd["moved"]) or "none"),
          "PREDICTION (T-608 read_1019core): the verdict unchanged in at least 44 of 46 cells -> %s%s" % (jd["predict"], "" if jd["predict"].startswith("INCOMPLETE") else " (moved %d)" % len(jd["moved"])),
          "The second prediction (the joint rows of scripts/t604_joint_arms.py move by less than one tie band, cap's WIN stays) is scored on the joint rows: run --joint, then --joint --report."]
    if jd["disagree"]:
        L.append("NOTE: the old verdict recomputed from the old cards disagrees with the T-606 file on %d cells: %s" % (len(jd["disagree"]), ", ".join("%s %s (file %s, recomputed %s)" % (x["arm"], x["sym"], x["v_old"], x["v_old_re"]) for x in jd["disagree"])))
    L += ["", "NEXT: python -X utf8 scripts/t608_rerun.py --joint --books lab,alfa            (scripts/t604_joint_arms.py --compute on the new catalog, tag %s; about 10 minutes a view)" % JOINT_TAG,
          "      python -X utf8 scripts/t608_rerun.py --joint --report --books lab,alfa    (writes docs/reports/T608_joint.txt)"]
    return "\n".join(L) + "\n"


def cmd_compare(write: str | None, log=print) -> int:
    live = live_core8()
    rows = compare_rows(live)
    if not rows:
        log("[T-608] no new cards in %s yet" % OUT_CATALOG)
        return 1
    oj = load_old_joint()
    jd = judge_rows(rows, oj)
    txt = render_compare(rows, jd, oj is not None, live)
    log(txt)
    if write:
        with io.open(write, "w", encoding="utf-8", newline="\n") as f:
            f.write(txt)
        log("[T-608] written %s" % write)
    return 0


# ============================================================================== --joint (scripts/t604_joint_arms.py on the new catalog)

def cmd_joint(books: str, report: bool, write: str | None, arms: str, j=None, log=print) -> int:
    """scripts/t604_joint_arms.py reads its cards from t514.FARM_CATALOG; that module attribute is pointed at the new catalog for the call and restored (no file is edited).  Without --report: --compute with the tag _t608."""
    if j is None:
        import t604_joint_arms as j
    saved = j.T.FARM_CATALOG
    j.T.FARM_CATALOG = OUT_CATALOG
    try:
        argv = ["--books", books, "--arms", arms, "--tag", JOINT_TAG]
        if report:
            argv = ["--report"] + argv + ["--write", write or JOINT_REPORT, "--title", "T-608: THE JOINT ROWS OF THE STAGE-1 ARMS RE-RUN ON THE CURRENT CORE (cap, cap2, cap3, gF, gH, pause, tpause)"]
        else:
            argv = ["--compute"] + argv
        log("[T-608] scripts/t604_joint_arms.py %s  (catalog %s)" % (" ".join(argv), OUT_CATALOG))
        return j.main(argv)
    finally:
        j.T.FARM_CATALOG = saved


# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data)

def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (memory nevod-mutants-run-the-real-thing)."""
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t608_rerun self-test: a process start (ssh / engine) was attempted")
    subprocess.run = subprocess.Popen = _no_process
    try:
        return _self_test_body()
    finally:
        subprocess.run, subprocess.Popen = real


def _cyc(i, direction=1, levels=3, profit=1.0, close="X", closed=True, reason="tp", open_=None):
    return {"direction": direction, "levels": levels, "open_time": open_ if open_ is not None else "2022-01-%02dT00:00:00" % (i + 1), "close_time": close if close != "X" else "2022-01-%02dT01:00:00" % (i + 1),
            "profit": profit, "closed": closed, "close_reason": reason, "lot_seconds": 1.0}


def _card(core="a" * 8, fp="fp1", cycles=None, captured="2026-10-19T10:00:00+00:00", tick=100, tape="t", drains=None, events=None, curves="same"):
    return {"input_fp": fp, "payload": {"hourly_curves": curves if curves != "same" else {"long": {"hour_epoch": [1, 2]}}, "cycles": cycles if cycles is not None else [_cyc(i) for i in range(10)], "tick_count": tick, "tick_cache_sha256": tape, "total_seconds": 10.0, "peak_memory_mb": 1000.0,
                                         "provenance": {"core_sha256": core + "0" * 56, "captured_at": captured, "host": "580"}, "riskoff_stats": {"fired_drain": drains or {"buy": 2, "sell": 1}, "fired_flatten": {}, "drained_lots": 1.5, "events": events or [["e1"]]}}}


def _metric_stub(table):
    return lambda card: table[id(card)]


def _self_test_body() -> int:
    import gzip
    import tempfile
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)
    t0 = time.time()

    # ---- the cells: 53 = 25 + 21 + 7, the three excluded cells, arm order
    allc = cells()
    check(len(allc) == 53 and len(set((s, a) for _w, s, a in allc)) == 53, "53 distinct cards: %d" % len(allc))
    check([len(cells(w)) for w in (1, 2, 3)] == [25, 21, 7], "waves 25 / 21 / 7: %s" % [len(cells(w)) for w in (1, 2, 3)])
    check(len([c for c in allc if c[2] != CONTROL]) == 46 and len([c for c in allc if c[2] == CONTROL]) == 7, "46 arm cards and 7 control cards")
    per = {}
    for _w, _s, a in allc:
        per[a] = per.get(a, 0) + 1
    check(per == {"champion": 7, "cap": 6, "gF": 6, "gH": 6, "pause": 7, "cap2": 7, "cap3": 7, "tpause": 7}, "per arm counts 6 / 6 / 6 / 7 / 7 / 7 / 7 and 7 controls: %s" % per)
    check(all(("USDCAD", a) not in [(s, x) for _w, s, x in allc] for a in ("cap", "gF", "gH")) and ("USDCAD", "champion") in [(s, x) for _w, s, x in allc], "USDCAD cap, gF, gH are excluded, its control is not")
    check([a for a in WAVES[1]] == ["champion", "cap", "gF", "gH"] and WAVES[2] == ("pause", "cap2", "cap3") and WAVES[3] == ("tpause",), "the waves are the brief's")
    check(arms_of("USDCAD", 1) == ["champion"] and arms_of("EURCAD", 1) == ["champion", "cap", "gF", "gH"] and arms_of("EURCAD", 3) == ["tpause"], "arms_of a leg and a wave")
    check(LEGS == tuple(sorted(T14.LEGS)) and len(LEGS) == 7 and CORE_TASK == "41c36b9f" and MINI_CELL == ("EURCAD", "gH"), "the legs, the core of the task and the mini-run cell")
    check(OUT_CATALOG != OLD_CATALOG and OUT_CATALOG.endswith("T608_RERUN") and OLD_CATALOG.endswith("T514_POOL"), "the new catalog is not the old one")

    # ---- the old interval rule (copy of lever_gate at d2c5773f) against the causal one
    days = np.array([100, 101, 102, 105], dtype=np.int64)               # 102 -> 105: a weekend gap of 3 calendar days
    votes = np.array([3, 0, 3, 3], dtype=int)
    iv = intervals_1002(days, votes, 3, 3)
    check(iv == [[100 * SECONDS_DAY, 106 * SECONDS_DAY]], "old rule: on-days not more than the merge gap apart are ONE run, the off day 101 between them is gated and so is the weekend: %s" % iv)
    iv1 = intervals_1002(np.array([100, 101, 102]), np.array([3, 0, 3]), 3, 1)
    check(iv1 == [[100 * SECONDS_DAY, 101 * SECONDS_DAY], [102 * SECONDS_DAY, 103 * SECONDS_DAY]], "old rule: two on-days two calendar days apart are two runs at merge gap 1: %s" % iv1)
    iv2 = intervals_1002(np.array([100, 101, 102]), np.array([3, 0, 3]), 3, 2)
    check(iv2 == [[100 * SECONDS_DAY, 103 * SECONDS_DAY]], "old rule: Mon on, Tue off, Wed on is ONE run at merge gap 2 (the later on-day gates the off day - the non-causal reading T-521 removed): %s" % iv2)
    check(intervals_1002(np.array([1, 2]), np.array([0, 0]), 3, 3) == [] and intervals_1002(np.array([5]), np.array([3]), 3, 3) == [[5 * SECONDS_DAY, 6 * SECONDS_DAY]], "old rule: no on-day, a single on-day")
    check(intervals_1002(np.array([10, 14]), np.array([3, 3]), 3, 3) == [[10 * SECONDS_DAY, 11 * SECONDS_DAY], [14 * SECONDS_DAY, 15 * SECONDS_DAY]], "old rule: on-days more than merge_gap apart are two runs")

    # ---- the jobs: the patch of an arm is t514's own and sits on the padded champion config
    base = {"max_open_orders_base_buy": 14, "max_open_orders_base_sell": 14, "mult_start_base_buy": 3, "mult_start_base_sell": 3, "lots_base_buy": 0.01, "lots_base_sell": 0.01, "spread_pad_pips": 0.3, "new_position_pauses": [], "trade_pauses": []}
    gate = [["2023-01-01 00:00", "2023-01-05 00:00"]]
    check(job_config("X", CONTROL, base, gate) == base and job_config("X", CONTROL, base, gate) is not base, "the control job is the padded config, copied")
    cj = job_config("X", "cap", base, gate)
    check(cj["max_open_orders_base_buy"] == 13 and cj["max_open_orders_base_sell"] == 13 and cj["spread_pad_pips"] == 0.3, "cap lowers both ceilings by one and keeps the pad: %s" % cj)
    check(job_config("X", "cap3", base, gate)["max_open_orders_base_buy"] == 11, "cap3 lowers by three")
    check(job_config("X", "pause", base, gate)["new_position_pauses"] == gate and job_config("X", "tpause", base, gate)["trade_pauses"] == gate and job_config("X", "tpause", base, gate)["new_position_pauses"] == [], "pause and tpause carry the gate windows")
    gh = job_config("X", "gH", base, gate)
    check(gh["riskoff_windows"] == gate and gh["riskoff_book_lots_base_buy"] == 0.64 and gh["riskoff_keep_lots_base_buy"] == 0.32, "gH: windows, book 64 units, keep 32 units: %s" % {k: v for k, v in gh.items() if k.startswith("riskoff")})
    gf = job_config("X", "gF", base, gate)
    check(gf["riskoff_windows"] == gate and gf["riskoff_keep_lots_base_buy"] == 0.0, "gF: keep 0")

    # ---- the fingerprint parity: refused when the old card is missing, has no fp, or another one
    fpf = lambda sym, cfg, flags: "fp:%s:%s" % (sym, cfg.get("max_open_orders_base_buy"))          # noqa: E731
    world = {"base": base, "gate": gate, "flags": []}
    olds = {("X", "cap"): {"input_fp": "fp:X:13"}, ("X", "cap2"): {"input_fp": "fp:X:99"}, ("X", "cap3"): {"input_fp": None}}
    pr = parity("X", ["cap", "cap2", "cap3", "pause"], world, lambda s, a: olds.get((s, a)), fpf)
    check([p["ok"] for p in pr] == [True, False, False, False], "parity: equal ok, another fp no, no fp no, no card no: %s" % [p["ok"] for p in pr])

    # ---- card_file and old_info on a real directory
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "S"))
        a_card = {"input_fp": "FPA", "payload": {"total_seconds": 7.0, "peak_memory_mb": 9.0, "provenance": {"core_sha256": "7b37ae32" + "0" * 56}}}
        with io.open(os.path.join(td, "S", "a.json"), "w", encoding="utf-8") as f:
            json.dump(a_card, f)
        with gzip.open(os.path.join(td, "S", "a.json.gz"), "wt", encoding="utf-8") as f:
            json.dump({"input_fp": "GZ"}, f)
        with gzip.open(os.path.join(td, "S", "b.json.gz"), "wt", encoding="utf-8") as f:
            json.dump({"input_fp": "GZB"}, f)
        rdj = lambda pth: json.load(io.open(pth, encoding="utf-8"))          # noqa: E731
        check(card_file(td, "S", "a").endswith("a.json") and card_file(td, "S", "b").endswith("b.json.gz") and card_file(td, "S", "c") is None and card_file(td, "Z", "a") is None, "card_file: the plain card first, the gz card second, none otherwise")
        oi = old_info("S", "a", rdj, td)
        check(oi == {"input_fp": "FPA", "core8": "7b37ae32", "seconds": 7.0, "peak_mb": 9.0, "path": os.path.join(td, "S", "a.json")} and old_info("S", "c", rdj, td) is None, "old_info: the fingerprint, the core, the seconds and the peak of the old card; None without a card")

    # ---- the stale-card guard and the freshness test
    cards = {"/c/X/cap.json": _card(core="41c36b9f"), "/c/X/gH.json": _card(core="7b37ae32"), "/c/X/pause.json": {}}
    exists = {("X", "cap"): "/c/X/cap.json", ("X", "gH"): "/c/X/gH.json", ("X", "pause"): "/c/X/pause.json"}
    real_cf = card_file
    globals()["card_file"] = lambda d, s, a: exists.get((s, a))
    try:
        check(stale_cards("/c", "X", ["cap", "gH", "pause", "cap2"], "41c36b9f", lambda p: cards[p]) == [("gH", "7b37ae32"), ("pause", "-")], "the guard names the card of another core and a card without a core stamp, and only those")
        check(state_of("/c", "X", "cap", "41c36b9f", lambda p: cards[p]) == "present core 41c36b9f" and state_of("/c", "X", "gH", "41c36b9f", lambda p: cards[p]).endswith("STALE") and state_of("/c", "X", "cap2", "41c36b9f") == "-", "state_of")
    finally:
        globals()["card_file"] = real_cf
    c10 = _card(captured="2026-10-19T10:00:00+00:00")
    t_ep = dt.datetime.fromisoformat("2026-10-19T10:00:00+00:00").timestamp()
    check(fresh(c10, None) is None and fresh(c10, t_ep + 100) is True and fresh(c10, t_ep + SLACK_S) is True and fresh(c10, t_ep + SLACK_S + 1) is False and fresh(_card(captured="oops"), t_ep) is False, "freshness: none without a start, the slack, the edge, a bad stamp is not fresh")
    check(core8_of(_card(core="41c36b9f")) == "41c36b9f" and core8_of({}) == "" and captured_of({}) is None, "core8_of and captured_of")

    # ---- the cycle comparison, by hand
    old = [_cyc(0), _cyc(1, profit=126.554, close="2022-01-02T09:00:00"), _cyc(2, open_="2022-01-02T09:00:00"), _cyc(3), _cyc(4, profit=5.0)]
    new = [_cyc(0), _cyc(1, profit=127.027, close="2022-01-02T09:00:17"), _cyc(2, open_="2022-01-02T09:00:17"), _cyc(3), _cyc(4, profit=5.0)]
    cd = cycle_diff(old, new)
    check(cd["differing"] == 2 and cd["only_old"] == 1 and cd["only_new"] == 1 and cd["pairs_diff"] == 1 and abs(cd["max_dprofit"] - 0.473) < 1e-9 and cd["n_old"] == 5 and cd["n_new"] == 5, "the EURCAD shape (a close 17 s later and the cycle that opened at it): 2 differ: %s" % {k: v for k, v in cd.items() if k != "first"})
    check(cd["first"][0] == 1 and cd["first"][2]["profit"] == 127.027 and abs(cd["dprofit_sum"] - 0.473) < 1e-9, "the first differing cycle is named by index with both cycles; the profit sum moves by the same amount")
    same = cycle_diff(old, [dict(c) for c in old])
    check(same["differing"] == 0 and same["max_dprofit"] == 0.0 and same["first"] is None and same["only_new"] == 0, "equal lists: nothing differs")
    check(cycle_diff(old, old[:-1])["differing"] == 1 and cycle_diff(old, old[:-1])["only_old"] == 1, "a cycle missing in the new list is counted once")
    check(cycle_diff(old, old + [_cyc(9)])["only_new"] == 1 and cycle_diff(old, old + [_cyc(9)])["differing"] == 0, "a cycle only in the new list is counted apart and is not a differing OLD cycle")
    tiny = [dict(c) for c in old]
    tiny[4]["profit"] = 5.0 + 5e-10
    check(cycle_diff(old, tiny)["differing"] == 0, "a profit difference under 1e-9 is float noise")
    tiny[4]["profit"] = 5.0 + 5e-9
    check(cycle_diff(old, tiny)["differing"] == 1, "a profit difference over 1e-9 differs")
    rs = [dict(c) for c in old]
    rs[3]["close_reason"] = "riskoff"
    rl = [dict(c) for c in old]
    rl[3]["levels"] = 4
    check(cycle_diff(old, rs)["differing"] == 1 and cycle_diff(old, rl)["differing"] == 1, "a changed close reason or knee count differs")
    lo = [dict(c) for c in old]
    lo[4]["profit"] = 5.0 - 0.5
    check(cycle_diff(old, lo)["differing"] == 1 and abs(cycle_diff(old, lo)["max_dprofit"] - 0.5) < 1e-9 and abs(cycle_diff(old, lo)["dprofit_sum"] + 0.5) < 1e-9, "a profit LOWER than the old one differs too: max |d profit| is an absolute value, the sum keeps the sign")
    cl = [dict(c) for c in old]
    cl[3]["closed"] = False
    ct = [dict(c) for c in old]
    ct[3]["close_time"] = "2022-01-04T01:00:01"
    check(cycle_diff(old, cl)["differing"] == 1 and cycle_diff(old, ct)["differing"] == 1 and cycle_diff(old, ct)["max_dprofit"] == 0.0, "a changed closed flag or close time alone differs, with no profit difference")
    twins = [_cyc(0), _cyc(0)]
    check(cycle_diff(twins, twins)["differing"] == 0 and cycle_diff(twins, twins[:1])["differing"] == 1, "two cycles with one open time are paired in order")
    sw = [dict(c) for c in old]
    sw[0]["direction"] = -1
    check(cycle_diff(old, sw)["differing"] == 1, "the direction is part of the match key")

    # ---- the judge of a pair and the prediction at its boundaries
    m_old = {"income": 100.0, "floor": 50.0, "yearly": 0.5, "trades": 10, "years": 4.0}
    m_new = dict(m_old)
    co, cn = _card(core="7b37ae32", fp="F"), _card(core="41c36b9f", fp="F", cycles=[dict(c) for c in _card()["payload"]["cycles"]])
    j = judge_pair(co, cn, "41c36b9f", 0.0, _metric_stub({id(co): m_old, id(cn): m_new}))
    check(j["core_ok"] and j["core_changed"] and j["fp_equal"] and j["tape_equal"] and j["fresh"] is True and j["cycles"]["differing"] == 0 and j["d_income"] == 0.0 and j["d_floor"] == 0.0 and j["riskoff"]["events_equal"], "judge_pair: every identity and money field: %s" % {k: v for k, v in j.items() if k not in ("cycles", "riskoff", "old_m", "new_m")})
    sc = score_mini(j, "41c36b9f")
    check(sc["verdict"] == "HIT" and sc["n_hit"] == 5 and not sc["named_miss"], "all five clauses hold: HIT")
    check(judge_pair(co, _card(core="7b37ae32"), "41c36b9f", None, lambda c: m_old)["core_ok"] is False, "the core of the new card must be the expected one")
    check(judge_pair(co, _card(core="7b37ae32"), "41c36b9f", None, lambda c: m_old)["core_changed"] is False, "the same core on both cards is reported as not changed")
    jt = judge_pair(co, _card(core="41c36b9f", fp="F", tick=200), "41c36b9f", None, lambda c: m_old)
    check(jt["ticks"] == (100, 200) and jt["seconds"] == (10.0, 10.0) and jt["peak_mb"] == (1000.0, 1000.0), "judge_pair: the ticks are (old, new)")
    j_bad_core = judge_pair(co, _card(core="7b37ae32", fp="F"), "41c36b9f", None, lambda c: m_old)
    check(score_mini(j_bad_core, "41c36b9f")["items"][4][2] is False and score_mini(j_bad_core, "41c36b9f")["items"][3][2] is True and score_mini(j_bad_core, "41c36b9f")["verdict"] == "PARTIAL", "clause 5 fails alone when the new card is on another core")
    plus_one = judge_pair(co, _card(core="41c36b9f", fp="F", cycles=[dict(c) for c in _card()["payload"]["cycles"]] + [_cyc(20)]), "41c36b9f", None, lambda c: m_old)
    check(j["curves_equal"] is True and judge_pair(co, _card(core="41c36b9f", fp="F", curves={"long": {"hour_epoch": [1, 3]}}), "41c36b9f", None, lambda c: m_old)["curves_equal"] is False
          and judge_pair(_card(curves=None), _card(curves=None), "41c36b9f", None, lambda c: m_old)["curves_equal"] is False, "curves_equal: equal curves yes, another curve no, absent curves no")
    j_curve = judge_pair(co, _card(core="41c36b9f", fp="F", curves={"long": {"hour_epoch": [1, 3]}}), "41c36b9f", None, lambda c: m_old)
    check("bit-identical" not in reading_mini(j_curve) and "hourly curves differ" in reading_mini(j_curve) and "curve for curve" in reading_mini(j) and "equal to the old card's: NO" in render_mini(j_curve, score_mini(j_curve, "41c36b9f"), "EURCAD", "gH", "41c36b9f"),
          "identical cycles with other curves are not bit-identical and the report says so")
    check(parse_since(None) is None and parse_since("") is None and abs(parse_since("2026-10-19T13:00:00+03:00") - dt.datetime(2026, 10, 19, 10, 0, tzinfo=dt.timezone.utc).timestamp()) < 1e-6
          and parse_since("2026-10-19T13:00") == dt.datetime(2026, 10, 19, 13, 0).timestamp(), "parse_since: none, an offset time, a local time")
    check("--judge-only --since 2026-10-19T13:00" in render_mini(j, sc, "EURCAD", "gH", "41c36b9f", "python -X utf8 scripts/t608_rerun.py --mini --judge-only --since 2026-10-19T13:00"), "the report names the command it was written by")
    both = judge_pair(co, _card(core="41c36b9f", fp="F", curves={"long": {"hour_epoch": [1, 3]}}, cycles=[dict(c) for c in _card()["payload"]["cycles"]] + [_cyc(20)]), "41c36b9f", None, lambda c: m_old)
    check("IS visible" in reading_mini(both) and "hourly curves differ" not in reading_mini(both), "an extra cycle together with other curves is the general 'visible' reading")
    check(plus_one["cycles"]["differing"] == 0 and plus_one["cycles"]["only_new"] == 1 and "bit-identical" not in reading_mini(plus_one) and "IS visible" in reading_mini(plus_one), "a new card with an extra cycle is not reported as bit-identical")
    m_other = {"income": 100.4, "floor": 50.5, "yearly": 0.55, "trades": 12, "years": 4.0}
    jd2 = judge_pair(co, cn, "41c36b9f", None, _metric_stub({id(co): m_old, id(cn): m_other}))
    check(abs(jd2["d_income"] - 0.4) < 1e-9 and abs(jd2["d_floor"] - 0.5) < 1e-9 and jd2["old_m"] is m_old and jd2["new_m"] is m_other and jd2["fresh"] is None, "judge_pair: d income and d floor are new minus old, both metrics are kept, no start time is no freshness verdict")
    check(judge_pair(_card(tape=None), _card(tape=None), "x", None, lambda c: m_old)["tape_equal"] is False and judge_pair(co, _card(core="41c36b9f", tape="other"), "x", None, lambda c: m_old)["tape_equal"] is False, "an absent or different tape stamp is not an equal tape")
    rv = riskoff_view(_card(drains={"buy": 3}, events=[["a"], ["b"]]))
    check(rv["drain"] == {"buy": 3} and rv["events"] == 2 and rv["lots"] == 1.5 and riskoff_view({}) == {"drain": {}, "flatten": {}, "lots": None, "events": 0, "events_list": []}, "riskoff_view: the lever's counters, empty for a card without them")
    ev_diff = judge_pair(co, _card(core="41c36b9f", events=[["other"]]), "41c36b9f", None, lambda c: m_old)
    check(ev_diff["riskoff"]["events_equal"] is False, "different drain events are reported as different")
    j_fp = judge_pair(co, _card(core="41c36b9f", fp="OTHER"), "41c36b9f", None, lambda c: m_old)
    check(j_fp["fp_equal"] is False and score_mini(j_fp, "41c36b9f")["verdict"] == "PARTIAL" and score_mini(j_fp, "41c36b9f")["items"][3][2] is False, "another input_fp breaks clause 4 and nothing else")
    old_fresh = judge_pair(co, _card(core="41c36b9f", fp="F", captured="2026-10-02T03:00:00+00:00"), "41c36b9f", t_ep, lambda c: m_old)
    check(old_fresh["fresh"] is False, "a card captured days before the run is not fresh (a resume answered 'match')")

    def base_j(n, dp, dinc):
        k = dict(j)
        k["cycles"] = dict(j["cycles"], differing=n, max_dprofit=dp)
        k["d_income"] = dinc
        return k
    check(score_mini(base_j(4, 0.99, 0.99), "41c36b9f")["verdict"] == "HIT", "4 cycles, 0.99, 0.99: HIT")
    check(score_mini(base_j(5, 0.0, 0.0), "41c36b9f")["verdict"] == "PARTIAL" and score_mini(base_j(5, 0.0, 0.0), "41c36b9f")["items"][0][2] is False, "5 cycles: clause 1 fails, not a named miss")
    check(score_mini(base_j(20, 0.0, 0.0), "41c36b9f")["named_miss"] is False and score_mini(base_j(21, 0.0, 0.0), "41c36b9f")["named_miss"] is True and score_mini(base_j(21, 0.0, 0.0), "41c36b9f")["verdict"] == "MISS", "the named miss is MORE than 20 cycles")
    check(score_mini(base_j(0, 0.99, 0.0), "41c36b9f")["items"][1][2] is True and score_mini(base_j(0, 1.0, 0.0), "41c36b9f")["items"][1][2] is False, "max |d profit| under 1.0 is strict")
    check(score_mini(base_j(0, 0.0, 0.999), "41c36b9f")["items"][2][2] is True and score_mini(base_j(0, 0.0, -1.0), "41c36b9f")["items"][2][2] is False and score_mini(base_j(0, 0.0, -0.5), "41c36b9f")["items"][2][2] is True, "|d income| under 1.0, by the absolute value")
    check(score_mini(base_j(0, 0.0, 4.99), "41c36b9f")["named_miss"] is False and score_mini(base_j(0, 0.0, 5.0), "41c36b9f")["named_miss"] is True and score_mini(base_j(0, 0.0, -5.0), "41c36b9f")["named_miss"] is True, "the named miss is |d income| at least 5, both signs")
    txt = render_mini(j, sc, "EURCAD", "gH", "41c36b9f")
    lines = txt.split("\n")
    check(lines[1].startswith(PROV + ": written ") and "VERDICT HIT" in txt and "(3) |d income| under 1: HIT" in txt and "bit-identical" in txt, "the mini report: provenance on line 2, the score and the reading: %s" % lines[:2])
    check("NO - the card is OLD" not in txt, "a fresh card is not reported as old")
    j_old = dict(j, fresh=False)
    check("NO - the card is OLD" in render_mini(j_old, sc, "EURCAD", "gH", "41c36b9f"), "the report says so when the card is old")
    j_diff = dict(j, cycles=cycle_diff(old, new))
    check("IS visible" in reading_mini(j_diff) and "old index 1" in reading_mini(j_diff), "the reading names the first differing cycle when the cores differ visibly")
    prof_only = [dict(c) for c in old]
    prof_only[4]["profit"] = 5.7
    j_prof = dict(j, cycles=cycle_diff(old, prof_only))
    check(j_prof["cycles"]["differing"] == 1 and j_prof["cycles"]["only_new"] == 0 and "bit-identical" not in reading_mini(j_prof) and "IS visible" in reading_mini(j_prof), "one cycle with another profit is visible even when nothing else moved")
    check("bit-identical" not in reading_mini(dict(j, d_income=0.5)) and "IS visible" in reading_mini(dict(j, d_income=0.5)) and "bit-identical" in reading_mini(dict(j, d_income=5e-10)), "an income difference makes the cores visible; float noise under 1e-9 does not")
    check("(buy, 3 knees" in reading_mini(j_diff), "the reading names the side of the first differing cycle (direction 1 is a buy)")
    old_sell = [dict(c, direction=-1) for c in old]
    new_sell = [dict(c, direction=-1) for c in new]
    check("(sell, 3 knees" in reading_mini(dict(j, cycles=cycle_diff(old_sell, new_sell))), "and a sell for direction -1")
    check("SAME core" in reading_mini(dict(j, core_changed=False)), "the reading says nothing was learnt when the core did not change")

    # ---- the leg run with a stub dispatch: parity, stale guard, the judge after the dispatch, the exit codes
    msgs = []
    log = msgs.append
    stub_cards = {}
    plain_world = lambda sym: {"base": base, "gate": gate, "flags": []}          # noqa: E731
    state = {"computed": []}

    def stub_dispatch(sym, jobs, cat, lg):
        state["computed"] = sorted(jobs)
        return {}, {}
    # a patched universe: files are the dict stub_cards; fingerprint and old card come from the tables below
    olds2 = {("X", a): {"input_fp": fpf("X", job_config("X", a, base, gate), [])} for a in ("cap", "cap2", "pause")}
    saved = (globals()["parity"], globals()["card_file"], globals()["stale_cards"])
    fnow = [t_ep + 5000.0]
    try:
        globals()["parity"] = lambda sym, arms, w, old_fn=None, fp_fn=None: saved[0](sym, arms, w, lambda s, a: olds2.get((s, a)), fpf)
        globals()["card_file"] = lambda d, s, a: ("/new/%s/%s.json" % (s, a)) if ("/new/%s/%s.json" % (s, a)) in stub_cards else None
        rd = lambda p: stub_cards[p]          # noqa: E731
        rc = leg_run("X", 1, None, arms=["cap", "cap2"], log=log, world_fn=plain_world, dispatch=stub_dispatch, reader=rd, live_fn=lambda: "41c36b9f", directory="/new", now=lambda: t_ep + 100.0)
        check(rc == 4 and state["computed"] == ["cap", "cap2"] and any("NO CARD" in m for m in msgs), "a dispatch that writes no card is exit 4 with the arms named: rc %s %s" % (rc, msgs[-3:]))

        def writing_dispatch(core, fp_override=None, cap_at="2026-10-19T10:30:00+00:00"):
            def d(sym, jobs, cat, lg):
                state["computed"] = sorted(jobs)
                for a in jobs:
                    stub_cards["/new/%s/%s.json" % (sym, a)] = _card(core=core, fp=fp_override or fpf(sym, jobs[a], []), captured=cap_at)
                return {a: {} for a in jobs}, {}
            return d
        msgs.clear()
        stub_cards.clear()
        check(leg_run("X", 1, None, arms=[], log=log, world_fn=plain_world, dispatch=stub_dispatch, reader=rd, live_fn=lambda: "41c36b9f", directory="/new") == 0 and any("no cards" in m for m in msgs), "a leg with no cards in the wave is exit 0, nothing to do")
        msgs.clear()
        rc = leg_run("X", 1, None, arms=["cap", "cap2"], log=log, world_fn=plain_world, dispatch=writing_dispatch("41c36b9f"), reader=rd, live_fn=lambda: "41c36b9f", directory="/new", now=lambda: t_ep + 100.0)
        check(rc == 0 and state["computed"] == ["cap", "cap2"], "cards of the expected core, fresh, with the job's input_fp: exit 0: rc %s %s" % (rc, msgs[-2:]))
        msgs.clear()
        rc = leg_run("X", 1, None, arms=["cap", "cap2", "pause"], log=log, world_fn=plain_world, dispatch=writing_dispatch("41c36b9f"), reader=rd, live_fn=lambda: "41c36b9f", directory="/new", now=lambda: t_ep + 100.0)
        check(rc == 0 and state["computed"] == ["pause"] and any("2 already" in m for m in msgs), "a resumed leg ships only the missing key: %s %s" % (state["computed"], msgs[:2]))
        stub_cards.clear()
        msgs.clear()
        rc = leg_run("X", 1, None, arms=["cap"], log=log, world_fn=plain_world, dispatch=writing_dispatch("7b37ae32"), reader=rd, live_fn=lambda: "41c36b9f", directory="/new", now=lambda: t_ep + 100.0)
        check(rc == 4 and any("carries core 7b37ae32" in m for m in msgs), "a card of the OLD core after the dispatch is exit 4: %s" % msgs[-2:])
        stub_cards.clear()
        msgs.clear()
        rc = leg_run("X", 1, None, arms=["cap"], log=log, world_fn=plain_world, dispatch=writing_dispatch("41c36b9f", cap_at="2026-10-02T03:00:00+00:00"), reader=rd, live_fn=lambda: "41c36b9f", directory="/new", now=lambda: t_ep + 100.0)
        check(rc == 4 and any("NOT captured during this call" in m for m in msgs), "an OLD card (captured days earlier) after the dispatch is exit 4: %s" % msgs[-2:])
        stub_cards.clear()
        msgs.clear()
        rc = leg_run("X", 1, None, arms=["cap"], log=log, world_fn=plain_world, dispatch=writing_dispatch("41c36b9f", fp_override="OTHER"), reader=rd, live_fn=lambda: "41c36b9f", directory="/new", now=lambda: t_ep + 100.0)
        check(rc == 4 and any("not the job's" in m for m in msgs), "a card with another input_fp is exit 4")
        stub_cards.clear()
        msgs.clear()
        state["computed"] = ["untouched"]
        stub_cards["/new/X/cap.json"] = _card(core="41c36b9f", fp=fpf("X", job_config("X", "cap", base, gate), []), captured="2026-10-02T03:00:00+00:00")
        rc = leg_run("X", 1, None, arms=["cap"], log=log, world_fn=plain_world, dispatch=stub_dispatch, reader=rd, live_fn=lambda: "41c36b9f", directory="/new", now=lambda: t_ep + 100.0)
        check(rc == 0 and state["computed"] == ["untouched"] and any("1 already" in m for m in msgs), "a card already in the new catalog (right core and fingerprint) is resumed: nothing dispatched, no freshness demanded: rc %s %s" % (rc, msgs[-2:]))
        stub_cards["/new/X/cap.json"] = _card(core="7b37ae32")
        msgs.clear()
        state["computed"] = ["untouched"]
        rc = leg_run("X", 1, None, arms=["cap"], log=log, world_fn=plain_world, dispatch=stub_dispatch, reader=rd, live_fn=lambda: "41c36b9f", directory="/new")
        check(rc == 7 and state["computed"] == ["untouched"] and any("ANOTHER core" in m for m in msgs), "a card of another core already in the new catalog is exit 7 and nothing is dispatched")
        stub_cards.clear()
        msgs.clear()
        rc = leg_run("X", 1, None, arms=["cap", "tpause"], log=log, world_fn=plain_world, dispatch=stub_dispatch, reader=rd, live_fn=lambda: "41c36b9f", directory="/new")
        check(rc == 5 and state["computed"] == ["untouched"] and any("tpause" in m and "does NOT reproduce" in m for m in msgs), "a job whose fingerprint is not the old card's is exit 5 and nothing is dispatched: %s" % msgs[-2:])
        msgs.clear()
        rc = leg_run("X", 1, None, arms=["cap"], log=log, world_fn=plain_world, dispatch=stub_dispatch, reader=rd, live_fn=lambda: "deadbeef", directory="/new")
        check(rc == 6 and any("Pass --accept-core" in m for m in msgs), "a moved core is exit 6")
        msgs.clear()
        rc = leg_run("X", 1, "deadbeef", arms=["cap"], dry=True, log=log, world_fn=plain_world, dispatch=stub_dispatch, reader=rd, live_fn=lambda: "deadbeef", directory="/new")
        check(rc == 0 and state["computed"] == ["untouched"] and any("DRY" in m for m in msgs), "the named live core is accepted; --dry ships nothing")
        rc = leg_run("X", 1, None, arms=["cap"], log=log, world_fn=plain_world, dispatch=lambda *a: ({}, {"cap": "farm said no\nsecond line"}), reader=rd, live_fn=lambda: "41c36b9f", directory="/new")
        check(rc == 2 and any("second line" in m for m in msgs), "a farm refusal is exit 2 with the last line of the reason")
    finally:
        globals()["parity"], globals()["card_file"], globals()["stale_cards"] = saved
    check(core_gate(None, "41c36b9f", log) == 0 and core_gate(None, "abcd1234", log) == 6 and core_gate("abcd1234", "abcd1234", log) == 0 and core_gate("other", "abcd1234", log) == 6, "core_gate: the task core, a moved core, the accepted core, a wrong acceptance")

    # ---- the wave runner with stub children
    class Child:
        def __init__(self, polls, rc):
            self.polls, self.rc = polls, rc

        def poll(self):
            self.polls -= 1
            return self.rc if self.polls < 0 else None
    started, live_now, peak = [], [0], [0]

    def starter(sym):
        started.append(sym)
        return Child(2, 1 if sym == "NZDCHF" else 0)
    msgs.clear()
    rcw = run_wave(1, 3, None, log=log, starter=starter, poll=0.0, sleep=lambda s: None, live_fn=lambda: "41c36b9f")
    check(rcw == 3 and sorted(started) == list(LEGS) and any("1 failed" in m for m in msgs), "a failing child makes the wave exit 3 and the others still run: %s %s" % (rcw, msgs[-1:]))
    started.clear()
    rcw = run_wave(2, 2, None, log=log, starter=lambda s: (started.append(s), Child(1, 0))[1], poll=0.0, sleep=lambda s: None, live_fn=lambda: "41c36b9f")
    check(rcw == 0 and started == list(LEGS), "a clean wave exits 0 and starts the legs in order: %s" % started)
    started.clear()
    check(run_wave(1, 2, None, log=log, starter=starter, poll=0.0, sleep=lambda s: None, live_fn=lambda: "other") == 6 and started == [], "a moved core stops the wave before any child")
    conc = {"n": 0, "max": 0}

    class Counting(Child):
        def poll(self):
            r = Child.poll(self)
            if r is not None and not getattr(self, "closed", False):
                self.closed = True
                conc["n"] -= 1
            return r

    def starter2(sym):
        conc["n"] += 1
        conc["max"] = max(conc["max"], conc["n"])
        return Counting(2, 0)
    run_wave(3, 2, None, log=log, starter=starter2, poll=0.0, sleep=lambda s: None, live_fn=lambda: "41c36b9f")
    check(conc["max"] == 2, "at most `par` children at a time: %s" % conc["max"])

    # ---- the verdicts: moved cells, the tie band, the summary, the prediction
    check(abs(band_edge(1.0, 1.0 / 0.96) - 2.0) < 1e-9 and abs(band_edge(1.0, 1.0) - 0.0) < 1e-9 and abs(band_edge(0.01, 0.015) - 1.0) < 1e-9 and abs(band_edge(1.0, 1.0 / 0.96) + band_edge(1.0 / 0.96, 1.0) - 0.0) < 1e-9 and band_edge(None, 1.0) is None and band_edge(float("nan"), 1.0) is None, "band_edge: a gap of two bands is 2.0, the band floor is 0.005, the sign flips with the order, an undefined ratio is None")
    check(T14.verdict(1.0, 1.04) == "win" and T14.verdict(1.0, 1.0199) == "tie" and T14.verdict(1.04, 1.0) == "loss", "t514.verdict is the project's band")

    def mrow(sym, arm, new_y, old_y, cn_y=1.0, co_y=1.0, differing=0, trades=100):
        mk = lambda y, tr: {"income": y * 100.0, "floor": 100.0, "yearly": y, "trades": tr, "years": 1.0}          # noqa: E731
        return {"sym": sym, "arm": arm, "core": "41c36b9f", "core_ok": True, "cyc": {"differing": differing, "n_old": 100}, "new": mk(new_y, trades), "old": mk(old_y, trades), "ctl_new": mk(cn_y, 90), "ctl_old": mk(co_y, 90), "fp_equal": True}
    rows = [mrow("A", "cap", 1.04, 1.04), mrow("B", "cap", 1.01, 1.04), mrow("C", "cap", 0.9, 0.9, differing=3), mrow("A", "gH", 1.0, 0.95, cn_y=1.0, co_y=1.0), mrow("B", "gH", 1.0, 1.0)]
    rows.append({"sym": "A", "arm": CONTROL, "core": "41c36b9f", "core_ok": True, "cyc": {"differing": 0, "n_old": 100}, "new": rows[0]["ctl_new"], "old": rows[0]["ctl_old"], "ctl_new": None, "ctl_old": None, "fp_equal": True})
    oj = {"verdict": {("cap", "A"): "win", ("cap", "B"): "win", ("cap", "C"): "loss", ("gH", "A"): "loss", ("gH", "B"): "tie"}, "ctl": {}}
    jd = judge_rows(rows, oj)
    mv = sorted((x["arm"], x["sym"], x["v_old"], x["v_new"]) for x in jd["moved"])
    check(jd["n"] == 5 and jd["comparable"] == 5 and mv == [("cap", "B", "win", "tie"), ("gH", "A", "loss", "tie")], "judge_rows: the two moved cells are named with both verdicts: %s" % mv)
    check(jd["per_arm"]["cap"]["old"] == {"win": 2, "loss": 1, "tie": 0} and jd["per_arm"]["cap"]["new"] == {"win": 1, "loss": 1, "tie": 1} and jd["per_arm"]["cap"]["moved"] == 1 and jd["per_arm"]["gH"]["moved"] == 1, "judge_rows: the per-arm counts")
    check(jd["predict"].startswith("INCOMPLETE (5 of 46"), "fewer than 46 comparable cells: the prediction is INCOMPLETE, never a HIT: %s" % jd["predict"])
    many = [mrow("S%d" % i, "cap", 1.0, 1.0) for i in range(46)]
    jm = judge_rows(many, {"verdict": {("cap", "S%d" % i): "tie" for i in range(46)}, "ctl": {}})
    check(jm["predict"] == "HIT" and len(jm["moved"]) == 0, "46 cells, none moved: HIT")
    vd2 = {("cap", "S%d" % i): "tie" for i in range(46)}
    vd2.update({("cap", "S0"): "win", ("cap", "S1"): "win"})
    jm2 = judge_rows(many, {"verdict": vd2})
    check(jm2["predict"] == "HIT" and len(jm2["moved"]) == 2, "2 moved of 46: still the prediction (at least 44 unchanged)")
    vd3 = dict(vd2)
    vd3[("cap", "S2")] = "win"
    jm3 = judge_rows(many, {"verdict": vd3})
    check(jm3["predict"] == "MISS" and len(jm3["moved"]) == 3, "3 moved of 46: MISS")
    j45 = judge_rows(many[:45], {"verdict": {("cap", "S%d" % i): "tie" for i in range(45)}})
    check(j45["predict"].startswith("INCOMPLETE (45 of 46"), "45 comparable cells of 46 are not enough for the prediction")
    xr = mrow("A", "cap", 1.0, 1.0, trades=120)
    xr["new"] = {"income": 200.0, "floor": 120.0, "yearly": 1.0, "trades": 120, "years": 1.0}
    xr["old"] = {"income": 100.0, "floor": 100.0, "yearly": 1.0, "trades": 100, "years": 1.0}
    xc = judge_rows([xr], None)["cells"][0]
    check(abs(xc["d_income"] - 100.0) < 1e-9 and abs(xc["floor_x"] - 1.2) < 1e-9 and xc["trades"] == 120 and xc["ctl_trades"] == 90, "judge_rows: d income is new minus old, the floor ratio is new over old, the trades are the new card's and the control's")
    jr = judge_rows(rows, None)
    check(jr["cells"][0]["v_old"] == jr["cells"][0]["v_old_re"] and not jr["disagree"], "without the joint file the old verdict is recomputed from the old cards")
    jx = judge_rows([mrow("A", "cap", 1.04, 1.04)], {"verdict": {("cap", "A"): "loss"}})
    check(len(jx["disagree"]) == 1 and jx["cells"][0]["v_old"] == "loss" and jx["cells"][0]["v_old_re"] == "win", "when the file and the recomputed old verdict disagree the file is shown and the case is listed")
    nc = judge_rows([dict(mrow("A", "cap", 1.0, 1.0), ctl_new=None)], oj)
    check(nc["comparable"] == 0 and nc["cells"][0]["v_new"] is None and nc["cells"][0]["moved"] is False, "an arm without a new control is not comparable and not moved")
    rt = render_compare(rows, jd, True, "41c36b9f")
    check(rt.split("\n")[1].startswith(PROV + ": written ") and "MOVED" in rt and "trades arm/ctl" in rt and "--joint --report" in rt and "cap B win->tie" in rt and "moved 1" in rt, "the compare report: provenance, the MOVED mark, the trades column, the joint command")
    check("RECOMPUTED from the old cards" in render_compare(rows, jd, False, "41c36b9f"), "the report says when the old verdict was recomputed")

    # ---- compare_rows on injected cards: the control, an arm, the excluded cell, a leg without a new card
    cmp_files = {("/n", "EURCAD", "champion"): "n_ctl", ("/o", "EURCAD", "champion"): "o_ctl", ("/n", "EURCAD", "cap"): "n_cap", ("/o", "EURCAD", "cap"): "o_cap", ("/n", "USDCAD", "cap"): "n_ucap", ("/o", "USDCAD", "cap"): "o_ucap",
                 ("/n", "GBPCAD", "gH"): "n_gh", ("/o", "GBPCAD", "gH"): "o_gh",
                 ("/n", "NZDCHF", "pause"): "n_only", ("/o", "NZDCHF", "cap2"): "o_only", ("/n", "GBPCHF", "champion"): "n_ctl2", ("/o", "GBPCHF", "champion"): "o_ctl2"}
    cmp_cards = {"n_ctl": _card(core="41c36b9f", fp="A"), "o_ctl": _card(core="f67f2dbb", fp="A"), "n_cap": _card(core="41c36b9f", fp="B", cycles=[_cyc(i, profit=9.0 if i == 1 else 1.0) for i in range(10)]), "o_cap": _card(core="37803b01", fp="B"),
                 "n_ucap": _card(core="41c36b9f"), "o_ucap": _card(core="37803b01"), "n_gh": _card(core="41c36b9f", fp="C"), "o_gh": _card(core="7b37ae32", fp="D"),
                 "n_only": _card(core="41c36b9f"), "o_only": _card(core="37803b01"), "n_ctl2": _card(core="41c36b9f", fp="X"), "o_ctl2": _card(core="f67f2dbb", fp="Y")}
    cmp_metric = {"n_ctl": {"income": 10.0, "floor": 5.0, "yearly": 0.5, "trades": 8, "years": 1.0}, "o_ctl": {"income": 10.0, "floor": 5.0, "yearly": 0.5, "trades": 8, "years": 1.0},
                  "n_cap": {"income": 12.0, "floor": 5.0, "yearly": 0.6, "trades": 9, "years": 1.0}, "o_cap": {"income": 11.0, "floor": 5.0, "yearly": 0.55, "trades": 9, "years": 1.0},
                  "n_gh": {"income": 1.0, "floor": 1.0, "yearly": 1.0, "trades": 1, "years": 1.0}, "o_gh": {"income": 1.0, "floor": 1.0, "yearly": 1.0, "trades": 1, "years": 1.0},
                  "n_ctl2": {"income": 2.0, "floor": 1.0, "yearly": 2.0, "trades": 2, "years": 1.0}, "o_ctl2": {"income": 2.0, "floor": 1.0, "yearly": 2.0, "trades": 2, "years": 1.0}}
    name_of = {id(v): k for k, v in cmp_cards.items()}
    saved_cf = globals()["card_file"]
    globals()["card_file"] = lambda d, sy, ar: cmp_files.get((d, sy, ar))
    try:
        crow = compare_rows("41c36b9f", reader=lambda pth: cmp_cards[pth], metric_fn=lambda c: cmp_metric[name_of[id(c)]], out_dir="/n", old_dir="/o", log=lambda m: None)
    except KeyError:
        crow = None
    finally:
        globals()["card_file"] = saved_cf
    check(crow is not None, "compare_rows runs on injected cards")
    if crow is not None:
        got = {(r["sym"], r["arm"]): r for r in crow}
        check(sorted(got) == [("EURCAD", "cap"), ("EURCAD", "champion"), ("GBPCAD", "gH"), ("GBPCHF", "champion")], "compare_rows: the control, the arm and the gH card of a leg WITHOUT a new control; the excluded USDCAD cap is skipped; a card present in only one catalog is not compared: %s" % sorted(got))
        check(got[("GBPCHF", "champion")]["fp_equal"] is False and got[("EURCAD", "champion")]["fp_equal"] is True and got[("EURCAD", "champion")]["core"] == "41c36b9f", "compare_rows: the control row shows whether its input_fp is the old control's")
        cr = got[("EURCAD", "cap")]
        check(cr["core"] == "41c36b9f" and cr["core_ok"] is True and cr["fp_equal"] is True and cr["cyc"]["differing"] == 1 and abs(cr["cyc"]["max_dprofit"] - 8.0) < 1e-9 and cr["cyc"]["n_new"] == 10 and cr["cyc"]["n_old"] == 10 and cr["ctl_new"]["yearly"] == 0.5 and cr["ctl_old"]["trades"] == 8
              and cr["new"]["income"] == 12.0 and cr["old"]["income"] == 11.0, "compare_rows: the arm row carries its identity, its cycles against the old card and the controls of both cores: %s" % {k: v for k, v in cr.items() if k != "cyc"})
        cc = got[("EURCAD", "champion")]
        check(cc["ctl_new"] is None and cc["core_ok"] is True and cc["cyc"]["differing"] == 0, "compare_rows: the control row has no control of its own")
        cg = got[("GBPCAD", "gH")]
        check(cg["ctl_new"] is None and cg["fp_equal"] is False and judge_rows([cg], None)["comparable"] == 0, "compare_rows: an arm of a leg without a control is carried with no control and is not comparable; a different input_fp is shown")

    # ---- the old joint file
    with tempfile.TemporaryDirectory() as td:
        pj = os.path.join(td, "lab.json")
        with io.open(pj, "w", encoding="utf-8") as f:
            json.dump({"single0": {"A": {"yearly": 1.5}}, "arms": {"cap": {"rows": [{"sym": "A", "card": True, "same": False, "single_v": "win"}, {"sym": "U", "card": True, "same": True, "single_v": "tie"}, {"sym": "N", "card": False}]}}}, f)
        ojf = load_old_joint(pj)
        check(ojf["verdict"] == {("cap", "A"): "win"} and ojf["ctl"] == {"A": 1.5} and load_old_joint(os.path.join(td, "none.json")) is None, "load_old_joint: only cells with a card that is not the control's")

    # ---- --plan
    plan = plan_rows(lambda s: {"base": base, "gate": gate, "flags": []}, lambda s, a: {"input_fp": fpf(s, job_config(s, a, base, gate), []), "core8": "7b37ae32", "seconds": 600.0, "peak_mb": 12000.0}, fpf, "/none", "41c36b9f", lambda p: _card())
    check(len(plan["rows"]) == 53 and all(r["fp_ok"] for r in plan["rows"]) and plan["windows"]["EURCAD"] == 1, "plan rows: 53, all fingerprints ok")
    pt = render_plan(plan, "41c36b9f", {k: True for k in SAME_AS_CONTROL}, {"EURCAD": 5})
    check("WAVE 1: champion, cap, gF, gH - 25 cards" in pt and "WAVE 2: pause, cap2, cap3 - 21 cards" in pt and "WAVE 3: tpause - 7 cards" in pt and "FINGERPRINT PARITY: 53 of 53" in pt and "COUNTS: champion 7, cap 6, gF 6, gH 6, pause 7, cap2 7, cap3 7, tpause 7; arms 46, control 7, total 53" in pt,
          "the plan text: waves, parity and counts")
    pl = parity_lines(plan, {"EURCAD": 5})
    check(len(pl) == 2 and pl[0].startswith("FINGERPRINT PARITY: 53 of 53") and "EURCAD 1" in pl[1] and "causal rule (T-521) EURCAD 5" in pl[1] and "not computed" in parity_lines(plan, None)[1], "parity_lines: the count of parity and both window counts")
    mini_txt = render_mini(j, sc, "EURCAD", "gH", "41c36b9f", extra=["  " + x for x in pl])
    check("PRECONDITIONS OF ALL 53 JOBS" in mini_txt and "  FINGERPRINT PARITY: 53 of 53" in mini_txt and "(not computed)" in render_mini(j, sc, "EURCAD", "gH", "41c36b9f"), "the mini report carries the preconditions, or says they were not computed")
    check("THE CORE MOVED" in render_plan(plan, "abcd1234", {}, None) and "YES" in pt and "NO - THE CELL MUST BE RUN" in render_plan(plan, "41c36b9f", {k: False for k in SAME_AS_CONTROL}, None), "the plan says when the core moved or an excluded cell is not the control's run")
    bad_plan = plan_rows(lambda s: {"base": base, "gate": gate, "flags": []}, lambda s, a: {"input_fp": "WRONG", "core8": "x", "seconds": 1.0, "peak_mb": 1.0}, fpf, "/none", "41c36b9f", lambda p: _card())
    check(not any(r["fp_ok"] for r in bad_plan["rows"]) and "NO - REFUSED" in render_plan(bad_plan, "41c36b9f", {}, None) and "FINGERPRINT PARITY: 0 of 53" in render_plan(bad_plan, "41c36b9f", {}, None), "a wrong old fingerprint is shown as REFUSED and counted")
    saved_cf = globals()["card_file"]
    globals()["card_file"] = lambda d, s, a: "/p/%s_%s" % (s, a)
    try:
        cs = {"/p/U_cap": {"payload": {"cycles": [1], "hourly_curves": {"a": 1}}}, "/p/U_champion": {"payload": {"cycles": [1], "hourly_curves": {"a": 1}}}}
        check(same_as_control("U", "cap", lambda p: cs[p], "/d") is True, "same_as_control: equal cycles and curves")
        cs["/p/U_cap"] = {"payload": {"cycles": [1], "hourly_curves": {"a": 2}}}
        check(same_as_control("U", "cap", lambda p: cs[p], "/d") is False, "same_as_control: another curve is not the control's run")
        cs["/p/U_cap"] = {"payload": {"cycles": [2], "hourly_curves": {"a": 1}}}
        check(same_as_control("U", "cap", lambda p: cs[p], "/d") is False, "same_as_control: another cycle list is not the control's run")
    finally:
        globals()["card_file"] = saved_cf

    # ---- --joint: the t604 catalog is pointed at the new one for the call and put back
    class FakeT:
        FARM_CATALOG = "/old/catalog"

    class FakeJ:
        T = FakeT
        seen = []

        @staticmethod
        def main(argv):
            FakeJ.seen.append((list(argv), FakeT.FARM_CATALOG))
            return 0
    check(cmd_joint("lab,alfa", False, None, "cap,gH", FakeJ, log) == 0 and FakeJ.seen[0] == (["--compute", "--books", "lab,alfa", "--arms", "cap,gH", "--tag", JOINT_TAG], OUT_CATALOG) and FakeT.FARM_CATALOG == "/old/catalog", "--joint computes on the new catalog and restores the old one")
    cmd_joint("lab", True, "/x/y.txt", "cap", FakeJ, log)
    check(FakeJ.seen[1][0][:1] == ["--report"] and "--write" in FakeJ.seen[1][0] and FakeJ.seen[1][0][FakeJ.seen[1][0].index("--write") + 1] == "/x/y.txt" and "--tag" in FakeJ.seen[1][0] and "T-608" in FakeJ.seen[1][0][FakeJ.seen[1][0].index("--title") + 1], "--joint --report passes the tag, the target and a title")

    class Boom:
        T = FakeT

        @staticmethod
        def main(argv):
            raise RuntimeError("boom")
    try:
        cmd_joint("lab", False, None, "cap", Boom, log)
    except RuntimeError:
        pass
    check(FakeT.FARM_CATALOG == "/old/catalog", "--joint restores the catalog also when t604 raises")

    # ---- source lint
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(P_CYCLES == 4 and P_DPROFIT == 1.0 and P_DINCOME == 1.0 and MISS_CYCLES == 20 and MISS_DINCOME == 5.0 and P_MOVED_MAX == 2, "the thresholds are the numbers written in T-608 read_1019core")
    check(STUDY == "t608_rerun" and JOINT_TAG == "_t608" and SLACK_S == 600.0, "the study name, the joint tag and the clock slack")
    if bad:
        for m in bad:
            print("  - " + m)
        print("t608_rerun self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t608_rerun: OK (%.1f s: the 53 cells per wave and the three excluded, the old gate rule, the jobs against t514's patches, the fingerprint parity, the stale-card guard, freshness, the cycle comparison by hand, "
          "the mini-run judge and its prediction at every boundary, the leg run with a stub dispatch (every exit code), the wave runner, the verdicts moved and the prediction, the plan, --joint)" % (time.time() - t0))
    return 0


# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--judge-only", action="store_true", help="with --mini: judge the card already in the new catalog, ship nothing")
    ap.add_argument("--since", metavar="YYYY-MM-DDTHH:MM", help="with --mini --judge-only: the card must have been captured after this time (local time unless an offset is given)")
    ap.add_argument("--run", type=int, choices=sorted(WAVES), metavar="WAVE")
    ap.add_argument("--par", type=int, default=2, help="legs at a time (a child process each)")
    ap.add_argument("--leg-run", metavar="SYM", help="internal: one farm dispatch for one leg and --wave")
    ap.add_argument("--wave", type=int, choices=sorted(WAVES))
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--accept-core", metavar="HEX8")
    ap.add_argument("--compare", action="store_true")
    ap.add_argument("--write", metavar="PATH")
    ap.add_argument("--joint", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--books", default="lab,alfa")
    ap.add_argument("--arms", default=",".join(ARMS))
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.plan:
        return cmd_plan()
    if a.mini:
        return cmd_mini(a.accept_core, a.dry, a.judge_only, a.since)
    if a.leg_run:
        if not a.wave:
            raise SystemExit("--leg-run needs --wave")
        return leg_run(a.leg_run.upper(), a.wave, a.accept_core, dry=a.dry)
    if a.run:
        return run_wave(a.run, max(1, a.par), a.accept_core, a.dry)
    if a.compare:
        return cmd_compare(a.write)
    if a.joint:
        return cmd_joint(a.books, a.report, a.write, a.arms)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
