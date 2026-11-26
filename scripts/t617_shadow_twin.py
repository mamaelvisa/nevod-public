# -*- coding: utf-8 -*-
# table:ok - the tables below are built from the cycles and hourly curves of a clone run on a live tape (not from cards), so scripts/verdict_table.py takes only the per-leg whole-window table; every table is PAIRED (the x1.6 arm against the x1.0 control on the SAME ticks), DECOMPOSED (closed profit, end mark and floor apart, never a ratio across negative sums) and carries a trades column
# leg:ok - the shadow twin is a descriptive per-leg ledger (the sign of the arm against the control is printed leg by leg and with each pair left out in turn); whether the lever is a leg or a law is asked by the T-616 per-leg report (docs/reports/T616_per_leg_verdict.txt), not here
"""T-617: THE SHADOW TWIN OF THE STEP LEVER ON THE LIVE TAPE.

The live demo bots RECORD every tick they receive (state_dir/tape/ticks_YYYYMMDD.bin + ticks.bin, scripts/tape_files.py).  The clone engine is run on that tape TWICE per live leg: the family file as it is
(arm x1.0, the CONTROL - the static twin of T-556 that the forward ledger T-589 uses) and the same file with the BASE STEP of both sides scaled (arm x1.6: max(2, int(round(step x 1.6))) in integer pips,
the take held, scripts/t613_stage1.py scaled() - the lever of T-613).  The two arms see the SAME ticks, so their difference is exactly the lever (an exactly paired shadow, docs/reports/T616_demo_ab_design.txt
section 5).  Nothing live is touched: the tapes and the family files are READ, the bots, the manifest and the broker are not.  Output: docs/data/shadow_ledger.jsonl (append-only), docs/reports/T617_shadow_*.txt.

    python -X utf8 scripts/t617_shadow_twin.py --legs                        # the live legs, the rule that picks them, the steps x1.0 -> x1.6 with the realised multipliers, the tape of each
    python -X utf8 scripts/t617_shadow_twin.py --mini [--leg NAME] [--mini-week YYYY-MM-DD]   # the JUDGED mini-run: ONE leg, ONE week, local (the default: FAM_ROBO_EURCAD, 2026-10-12)
    python -X utf8 scripts/t617_shadow_twin.py --retro                       # prints the plan and the cost; add --run to compute (sequentially, one leg at a time): the weeks of tape on disk -> ledger + report
    python -X utf8 scripts/t617_shadow_twin.py --retro --run [--leg A,B]     # (the heavy gate recognises a process with `--run` in its command line)
    python -X utf8 scripts/t617_shadow_twin.py --week 2026-10-26 --run       # ONE finished week for every leg with a plan: the duty session calls it each Monday
    python -X utf8 scripts/t617_shadow_twin.py --score                       # predictions (36)-(39) of docs/tasks.yaml T-617 predict_1024shadow, HIT / MISS by their own text, from the ledger only
    python -X utf8 scripts/t617_shadow_twin.py --report                      # docs/reports/T617_shadow_retro.txt again from the ledger alone (no engine, no tape)
    python -X utf8 scripts/t617_shadow_twin.py --supersede                   # `supersede` records for the week rows of replaced plans (append-only; --retro --run also writes them)
    python -X utf8 scripts/t617_shadow_twin.py --backfill [--leg A,B]        # `tape` rows (longest tick hole per leg-week) and `live` rows (the live bots' weekly closed cycles); no engine
    python -X utf8 scripts/t617_shadow_twin.py --retro --run --leg FAM_ALFA_USDJPY --deposit N   # one leg again with an explicit deposit in the leg's quote units (profile A0 is 10 000 RAW units; the report says what 10 000 dollars are)
    python -X utf8 scripts/t617_shadow_twin.py --self-test                   # never calls an engine

DEPOSIT.  The engine's own deposit is 10 000 RAW units of the leg's QUOTE currency (profile A0 of T-556): ten thousand dollars only on a dollar-quote pair; on a yen leg it is 62 dollars and the free-margin gate
binds (USDJPY, 24.10).  `--retro --run` and `--mini` therefore give a leg that has no plan yet 10 000 DOLLARS converted at the project's static rate (python_bridge/symbol_spec), keep the deposit of a plan the ledger
already holds for the leg and its family file, and REFUSE a non-dollar leg at the raw 10 000 (an explicit `--deposit 10000` too) or without the cached spec to convert with.  `--week` uses the deposit of the leg's latest plan.

LEDGER KINDS (append-only; a row is never rewritten): plan, identity (the ENGINE-PATH check: the x1.0 arm against T556.run_fast_ticks on the same ticks, the same engine twice - not the forward-ledger forecast, not the live
bot), week, tape (per plan and week: ticks, first and last tick, the longest hole between two ticks), live (per leg and week: the live bot's closed cycles from its heartbeat counter), mini, supersede (per replaced
(plan, week, arm): superseded_by).  A reader that sums week rows skips the (plan, week, arm) keys that have a `supersede` record.

EACH MONDAY (the duty session):  --week <the Monday that just ended> --run  (every leg with a plan, the latest plan of the leg with its deposit)  then  --report  and  --score.  A leg that the manifest newly makes active has no plan:
the call says so (exit 4) and `--retro --run --leg NAME` makes it.  A leg whose family file changed has no plan for the new file: the same.

THE HEAVY GATE.  A process with `--run` or `--mini` in its command line is counted by scripts/heavy_gate.py.  This script checks the gate itself before an engine call and tolerates a counted process only when it is an
IDLE FARM CLIENT (under 1 GB, under 10 percent of a core, no child but an ssh): the T-616 chain steps are `heavy: false` in their plans, but the gate's command-line detector cannot tell a client waiting on ssh from a local
engine job.  Anything else counted (a real local job) refuses the run (exit 5).  One process, one core (the BLAS thread variables are set to 1), peak memory printed, a stop between legs above 10 GB.

COST.  The clone costs 1-2 microseconds a tick on a quiet tape and 200-300 microseconds a tick when the engine is on its slow per-tick path (a side flat and openable every tick, a deep stack, a gate that keeps denying): one leg-week
is a few seconds in the first case and minutes in the second.  The weekly mode re-runs the plan from its origin up to the week end (the weeks are slices of ONE continuous run), so the run of week n costs n times a week;
the floors (the slow part of a row) are computed for the new week only.  Section 7 of the report prints the measured cost per leg.

DEFINITIONS (fixed before any shadow run existed)
  LEG       a live bot (account x pair).  ACTIVE = enabled in the manifest AND not on landing (open_first_order false on both sides) AND the pair has lever evidence (AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY,
            docs/reports/T616_per_leg_verdict.txt).  A rule recomputed at the moment of use, never a list.  SCORED SET of predictions (37)-(38) = the five legs of the task text: EURCAD on both accounts, USDJPY, GBPCAD and
            NZDCHF on Robo.  The other active legs (USDJPY and GBPCAD on Alfa) are computed and printed beside, never mixed into the scored set.
  WEEK      Monday 00:00 .. next Monday 00:00 on the TAPE clock (the broker server clock, the clock forward_ledger.py uses); a week is COMPLETE when the tape reaches Friday 20:00 of it.  The shadow of a leg starts FLAT at
            its ORIGIN = the first Monday at or after the first tick of the tape (a first tick later than Monday 06:00 moves the origin to the next Monday) and then runs CONTINUOUSLY (the weeks are slices of ONE run, a
            cycle open at a week end stays open) - the same gap policy for both arms: a seam would be continued across and counted in the plan row.
  ARM       x1.0 = the family file untouched; x1.6 = grid_step of each side scaled, every other field held.  The REALISED multiplier of each side is printed beside every result (the buy step 4 becomes 6 = x1.50).
  ROW       per leg, week and arm: cycles closed in the week, closed profit, the END MARK (floating of the open book at the week end) and its change over the week, trades (= 2 x the positions of the cycles closed in the
            week: one opening and one closing deal each), opened cycles, deep closed cycles (12+ positions), the age of the oldest cycle still open at the week end, the longest closed cycle, the piggy-bank FLOOR of the
            week and since the origin (t354.piggy_capital over t268.withdrawal_machine mode tp, the stop-out of the leg's broker), the tick count.
  MONEY     the unit of the clone engine's A0 profile (see the report header); comparable ONLY as a difference or ratio between arms of the SAME leg, never between legs, never to a card or to the live balance.
  PAIRED    won / lost / tied by week against the control on the same ticks (tie band 2 percent of the larger value); the counts are the verdict, sums are reference.
Reads, writes: reads C:/MT5Live/{autostart.json, live_family_*.json, bot_state_*/tape} and docs/data/forward_ledger.jsonl; writes docs/data/shadow_ledger.jsonl, docs/reports/T617_shadow_*.txt.  No edit of an existing script.
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")                     # one core: the lab rule for a local job

import argparse
import copy
import datetime as dt
import hashlib
import io
import json
import math
import re
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import forward_ledger as FL            # noqa: E402 - week arithmetic (monday_of, week_label), the T-589 ledger read-only
import t556_static_twin as T6          # noqa: E402 - the static twin: engine_inputs, run_fast_ticks, cycle_rows, rows_identical, open_book, landing_of

PROV = "ПРОИСХОЖДЕНИЕ"                                  # the Cyrillic word the T-612 report opens its second line with
LIVE_ROOT = "C:/MT5Live"
MANIFEST = LIVE_ROOT + "/autostart.json"
LEDGER = os.path.join(ROOT, "docs", "data", "shadow_ledger.jsonl")
REPORT = os.path.join(ROOT, "docs", "reports", "T617_shadow_retro.txt")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T617_shadow_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T617_shadow_score.txt")
FORWARD_LEDGER = FL.LEDGER

ARM_CTL, ARM_TEST = "x1.0", "x1.6"
ARMS = ((ARM_CTL, 1.0), (ARM_TEST, 1.6))
K_OF = dict(ARMS)
STEP_FIELD = "grid_step"
EVIDENCE = ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY")      # docs/reports/T616_per_leg_verdict.txt: the pairs with lever evidence
SCORED = ("FAM_ROBO_EURCAD", "FAM_ALFA_EURCAD", "FAM_ROBO_USDJPY", "FAM_ROBO_GBPCAD", "FAM_ROBO_NZDCHF")   # the five legs of predictions (37)-(38)
BOOK_OF_LOGIN = {67204755: "robo", 2000125748: "alfa"}
CORE_EXPECT = "41c36b9f"                                 # the lab core of the batch of 24.10 (docs/tasks.yaml T-617)
DEPTH_EVENT = FL.DEPTH_EVENT                             # 12 positions on a side
HANG_DAYS = 90.0                                         # prediction (39)
TIE = 0.02                                               # a paired weekly difference within this share of the larger value is a tie
WEEK_H = 168.0
LATE_START_H = 6.0                                       # a first tick later than Monday 06:00 moves the origin to the next Monday
COMPLETE_H = 4 * 24 + 20.0                               # the week is complete when the tape reaches Friday 20:00 of it
P37_MAX = 0.90                                           # predict_1024shadow (37): trades of the x1.6 twin at most 0.90 of the x1.0 twin's
P38_MIN, P38_OF = 4, 5                                   # (38): closed profit lower in at least 4 of the 5 legs
IDLE_RSS_GB, IDLE_CPU = 1.0, 10.0                        # a counted process this small and this quiet is a farm client waiting on ssh, not a local engine job
MEM_CAP_GB = 10.0                                        # the brief: each local job under about 10 GB
HOLE_FLAG_MIN = 30.0                                     # minutes: a gap between two ticks INSIDE a trading week above this is flagged (see tape_week_facts)
RAW_DEPOSIT = 10000.0                                    # the engine's own deposit of profile A0, in RAW units of the leg's quote currency
ENGINE_CHECK_WHAT = ("the x1.0 arm against T556.run_fast_ticks (curves off) on the same ticks: the SAME engine twice - curves on/off change no cycle, a week-only flat start agrees with the whole-tape prefix; "
                     "NOT a comparison with the forward-ledger forecast (a p5..p95 band of weekly closed cycles, no cycle list) and NOT with the live bot")
DEPOSIT_KEY = "_shadow_deposit"                          # a leg's cfg copy carries its explicit deposit (quote units) to the engine functions
MARGIN_GATES = ("fo_margin_gate", "add_margin_gate")     # the engine's free-margin gate on a first order and on an add (T556.gate_counts); the other denial kinds (fo_vol: the volatility-candle filter) are bot logic, not account
END_OF_TEST = "end_of_test"                              # the close reason of a cycle the engine BOOKS at the last tick of a run (a fuse or pending remnant): not a real close
PROFILE = ("A0 of T-556: the vectorised engines on the live tape as recorded (real bid/ask), zero delay, no swap, no commission, no pad, the engine's own deposit 10 000 and no stop-out; "
           "the broker's slippage and requotes are not modelled")


# ============================================================================== small helpers

def is_closed(r: dict) -> bool:
    """A cycle that really closed: the engine's closed flag AND not the booking at the end of the run (close reason end_of_test), which a prefix run and the last cycle of a tape produce."""
    return bool(r["closed"]) and END_OF_TEST not in str(r.get("reason", "")).lower()


def gate_summary(gates: dict | None) -> tuple:
    """(free-margin gate denials of both sides, first orders and adds, {other denial kind: count}) from T556.gate_counts() = {'short': {kind: n} | None, 'long': ...}."""
    margin, other = 0, {}
    for side in (gates or {}).values():
        for kind, n in (side or {}).items():
            if kind in MARGIN_GATES:
                margin += int(n)
            else:
                other[kind] = other.get(kind, 0) + int(n)
    return margin, other


def ascii_num(v, spec="%.1f", none="-") -> str:
    return none if v is None or (isinstance(v, float) and not math.isfinite(v)) else spec % v


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with io.open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def monday_h(t_h: float) -> float:
    """Hours since the epoch of the Monday 00:00 at or before t_h (the tape clock)."""
    return FL.monday_of(t_h * 3600.0) / 3600.0


def label_of_h(w_h: float) -> str:
    return FL.week_label(w_h * 3600.0)


def h_of_label(label: str) -> float:
    return FL.week_epoch(label) / 3600.0


def scaled_step(v, k: float) -> int:
    """The lever's formula, ONE copy: scripts/t613_stage1.py scaled() with its step floor (max(2, int(round(v x k))))."""
    import t613_stage1 as S1
    return S1.scaled(v, k, S1.STEP_FLOOR)


# ============================================================================== the heavy gate (a local job: one at a time)

def gate_report(procs=None, own=None, probe=None) -> list:
    """[{pid, script, rss_gb, cpu, children, idle_poller}] of the heavy-gate processes other than ours.  A farm client (the T-616 chain steps are `heavy: false` in their plans) waits on ssh: it holds a few hundred
    MB, no CPU and no child but its ssh follower - the gate's command-line detector cannot tell it from a local engine job, this can."""
    import heavy_gate as HG
    procs = procs if procs is not None else HG.live_processes()
    own = own if own is not None else HG.own_pids()
    probe = probe or _probe_process
    out = []
    for pid, script in HG.others(procs, own):
        info = probe(pid)
        idle = info["rss_gb"] < IDLE_RSS_GB and info["cpu"] < IDLE_CPU and info["children"] == 0
        out.append({"pid": pid, "script": script, "rss_gb": info["rss_gb"], "cpu": info["cpu"], "children": info["children"], "idle_poller": bool(idle)})
    return out


def non_ssh_children(names: list) -> int:
    """How many of the child processes are NOT an ssh: a farm client keeps one ssh child (the follower of the farm pool); a python child would be a local worker."""
    return sum(1 for n in names if not str(n).lower().startswith("ssh"))


def _probe_process(pid: int) -> dict:
    import psutil
    try:
        p = psutil.Process(pid)
        return {"rss_gb": p.memory_info().rss / 1e9, "cpu": p.cpu_percent(interval=0.5), "children": non_ssh_children([c.name() for c in p.children(recursive=True)])}
    except Exception:                                      # noqa: BLE001 - a process that vanished is not busy
        return {"rss_gb": 0.0, "cpu": 0.0, "children": 0}


def gate_ok(rep: list) -> bool:
    """A local engine job may start when nothing counted is a real local job (every counted process is an idle small farm client)."""
    return all(x["idle_poller"] for x in rep)


def gate_text(rep: list) -> str:
    if not rep:
        return "heavy gate: nobody else is counting"
    return "heavy gate: " + "; ".join("%s pid %d (%.2f GB, cpu %.0f%%, %d children)%s" % (
        x["script"], x["pid"], x["rss_gb"], x["cpu"], x["children"], " = idle farm client, tolerated" if x["idle_poller"] else " = A LOCAL JOB, refused") for x in rep)


def peak_rss_gb() -> float:
    import psutil
    mi = psutil.Process().memory_info()
    return float(getattr(mi, "peak_wset", mi.rss)) / 1e9


# ============================================================================== the legs

def load_json(path: str) -> dict:
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def read_manifest(path: str = MANIFEST) -> list:
    m = load_json(path)
    return [b for b in ((m.get("bots") if isinstance(m, dict) else m) or []) if isinstance(b, dict)]


def effective_side(cfg: dict, side: str) -> dict:
    """The settings the engine of a side reads: the symmetric base, overridden by the side's own block (T556.engine_inputs does the same)."""
    return {**(cfg.get("settings") or {}), **(cfg.get("settings_%s" % side) or {})}


def step_table(cfg: dict, k: float) -> dict:
    """{side: {field, old, new, mult}} of the lever at dose k (k == 1.0: nothing changes).  A side without a step is left out."""
    out = {}
    for side in ("buy", "sell"):
        old = effective_side(cfg, side).get(STEP_FIELD)
        if old is None:
            continue
        new = old if k == 1.0 else scaled_step(old, k)
        out[side] = {"field": STEP_FIELD, "old": old, "new": new, "mult": (float(new) / float(old)) if old else None}
    return out


def patched_cfg(cfg: dict, k: float) -> tuple:
    """(a COPY of the family JSON with the base step of both sides scaled by k, the step table).  k == 1.0 is the identity (the control is the family file as it is)."""
    cfg2 = copy.deepcopy(cfg)
    tab = step_table(cfg, k)
    if k != 1.0:
        for side, t in tab.items():
            key = "settings_%s" % side
            blk = dict(cfg2.get(key) or {})
            blk[t["field"]] = t["new"]
            cfg2[key] = blk
    return cfg2, tab


def pair_of(cfg: dict) -> str:
    return str(cfg.get("symbol") or "")[:6].upper()


def leg_table(manifest: list | None = None, loader=load_json, tape_files=None, root: str = LIVE_ROOT) -> list:
    """Every bot of the manifest as a leg with the rule applied:  active = enabled AND not landing AND lever evidence AND a tape on disk."""
    import tape_files as TF
    tape_files = tape_files or TF.files
    out = []
    for b in (manifest if manifest is not None else read_manifest()):
        path = b.get("config")
        if not path or not os.path.basename(str(path)).startswith("live_family_"):
            continue
        try:
            cfg = loader(path)
        except (OSError, ValueError):
            out.append({"name": b.get("name"), "error": "family file not readable: %s" % path, "active": False})
            continue
        broker = BOOK_OF_LOGIN.get(int(cfg.get("login") or 0))
        pair = pair_of(cfg)
        landing = T6.landing_of(cfg)
        has_tape = bool(tape_files(cfg.get("state_dir") or ""))
        enabled = bool(b.get("enabled"))
        why = []
        if not enabled:
            why.append("disabled in the manifest")
        if landing:
            why.append("on landing")
        if pair not in EVIDENCE:
            why.append("no lever evidence for %s" % pair)
        if not has_tape:
            why.append("no tape on disk")
        out.append({"name": b.get("name"), "broker": broker, "pair": pair, "family": path, "cfg": cfg, "state_dir": cfg.get("state_dir"), "enabled": enabled, "landing": landing,
                    "evidence": pair in EVIDENCE, "has_tape": has_tape, "active": not why, "why_not": "; ".join(why), "scored": b.get("name") in SCORED,
                    "steps": step_table(cfg, K_OF[ARM_TEST]), "take": {s: effective_side(cfg, s).get("take_proffit") for s in ("buy", "sell")}})
    return out


# ============================================================================== weeks

def weeks_from(origin: float, last_h: float) -> list:
    """[{w0, w1, label, complete}] of the weeks that start at `origin` (a Monday, hours) and begin before `last_h`; a week is complete when the tape reaches Friday 20:00 of it."""
    weeks, w = [], origin
    while w < last_h:
        weeks.append({"w0": w, "w1": w + WEEK_H, "label": label_of_h(w), "complete": bool(last_h >= w + COMPLETE_H)})
        w += WEEK_H
    return weeks


def leg_weeks(first_h: float, last_h: float) -> tuple:
    """(origin_h, [{w0, w1, label, complete}]) of a tape that runs from first_h to last_h (hours, tape clock).  The origin is the first Monday at or after the first tick (a first tick later than Monday 06:00
    moves it on); a week is complete when the tape reaches Friday 20:00 of it."""
    m0 = monday_h(first_h)
    origin = m0 if first_h - m0 <= LATE_START_H else m0 + WEEK_H
    return origin, weeks_from(origin, last_h)


# ============================================================================== the engine (the only code that calls it)

def times_h(df) -> np.ndarray:
    """Hours since the epoch of every tick of a tape frame (tape clock)."""
    return df["time"].values.astype("datetime64[ns]").astype("int64") / 3.6e12


def slice_ticks(df, lo_h: float, hi_h: float):
    """The ticks with lo_h <= t < hi_h (the tape is sorted by time)."""
    t = df["time"].values
    a = np.searchsorted(t, np.datetime64(int(round(lo_h * 3600.0)), "s"), side="left")
    b = np.searchsorted(t, np.datetime64(int(round(hi_h * 3600.0)), "s"), side="left")
    return df.iloc[a:b].reset_index(drop=True)


TORN_RETRIES, TORN_WAIT_S = 4, 0.5                         # the active file of a live bot is being appended on a Monday morning: a torn tail is a write caught half way, so it is asked again a few times


def load_tape(state_dir: str, sleep=time.sleep) -> tuple:
    """(frame, seam info) through scripts/tape_files.py (T-570: every reader of a bot's tape goes through it).  A tape with a host-break seam is read with the seams ALLOWED and counted (the gap policy: the
    run continues across it, the same for both arms); a torn tail is asked again TORN_RETRIES times (a write caught half way) and then refuses."""
    import tape_files as TF
    from python_bridge.live.tape import TapeCorrupt
    for attempt in range(TORN_RETRIES + 1):
        try:
            df, seams = TF.load_state(state_dir, allow_seams=False)
            return df, {"seams": 0, "zero_records": 0}
        except TapeCorrupt as e:
            if "torn tail" in str(e):
                if attempt >= TORN_RETRIES:
                    raise
                sleep(TORN_WAIT_S)
                continue
            df, seams = TF.load_state(state_dir, allow_seams=True)
            return df, {"seams": len(seams), "zero_records": int(sum(s.count for s in seams))}


def with_deposit(leg: dict, deposit: float | None) -> dict:
    """The leg with an explicit deposit riding in its cfg copy (the family file itself is never touched); the leg as it is when no deposit is given."""
    if deposit is None:
        return leg
    return dict(leg, cfg=dict(leg["cfg"], **{DEPOSIT_KEY: float(deposit)}))


def account_of(deposit: float | None):
    """The account of T556.run_fast_ticks for an explicit deposit (no stop-out); None = the engine's own default of profile A0."""
    return None if deposit is None else {"deposit": float(deposit), "stop_out_level_percent": None, "source": "override"}


def run_arm(df, cfg_arm: dict, deposit: float | None = None) -> dict:
    """The clone on a tape frame with the hourly curves ON: the engines of T556.run_fast_ticks (same constructor, same call) plus collect_float_curve=True, which is observation only.
    -> {rows (T556.cycle_rows format, hours), curves ({long, short}: hour_epoch, floating_close, margin_close), gates, book, ticks, seconds, t_first, t_last}."""
    from python_bridge import tick_cache
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    from python_bridge.engine.curves import curve_arrays
    inp = T6.engine_inputs(cfg_arm)
    deposit = cfg_arm.get(DEPOSIT_KEY) if deposit is None else deposit
    t0 = time.time()
    ticks = tick_cache.TickArrays(df["time"].values, df["bid"].values, df["ask"].values)
    gates = GateTimers()

    def mk(is_buy):
        return VectorizedTickGridEngine(inp["s_buy"] if is_buy else inp["s_sell"], pip_size=inp["pip"], contract_size=inp["contract"], is_buy=is_buy,
                                        delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1), account_leverage=inp["leverage"], shared_gates=gates,
                                        margin_hedged=inp["margin_hedged"], collect_float_curve=True, point_size=inp["point"])
    short, long_ = mk(False), mk(True)
    kw = {} if deposit is None else {"deposit": float(deposit), "stop_out_level_percent": None}          # None = the engine's own deposit 10 000 of profile A0, as T556.run_fast_ticks
    sc, lc = run_interleaved_fast(short, long_, ticks, **kw)
    res = {"short": short, "long": long_, "short_cycles": sc, "long_cycles": lc}
    times = df["time"].values
    assert times.dtype == np.dtype("datetime64[ns]"), "the engine reads the tick times as nanoseconds (tick_core.py times.view i8): got %s" % times.dtype
    hour_edges = np.arange(times[0].astype("datetime64[h]"), times[-1].astype("datetime64[h]") + np.timedelta64(2, "h"), np.timedelta64(1, "h")).astype(times.dtype)
    edge_idx = np.searchsorted(times, hour_edges)
    hour_epoch = hour_edges[:-1].astype("datetime64[s]").astype("int64").tolist()

    def r2(arr):
        return [None if np.isnan(v) else round(float(v), 4) for v in arr]
    curves = {}
    for name, eng in (("long", long_), ("short", short)):
        f_min, f_max, f_close = eng.hourly_floating_extremes(edge_idx)
        m_t, m_v = curve_arrays(eng.margin_curve)
        if len(m_t):
            m_idx = np.clip(np.searchsorted(m_t, hour_edges[1:], side="right") - 1, 0, len(m_v) - 1)
            margin_close = m_v[m_idx]
        else:
            margin_close = np.zeros(len(hour_epoch))
        curves[name] = {"hour_epoch": hour_epoch, "floating_close": r2(f_close), "floating_min": r2(f_min), "margin_close": r2(margin_close)}
    return {"rows": T6.cycle_rows(res), "curves": curves, "gates": T6.gate_counts(res), "book": T6.open_book(res), "ticks": int(len(df)),
            "seconds": time.time() - t0, "t_first": float(times_h(df)[0]) if len(df) else float("nan"), "t_last": float(times_h(df)[-1]) if len(df) else float("nan")}


def reference_rows(df, cfg: dict, deposit: float | None = None) -> list:
    """THE EXISTING STATIC TWIN, literally: T556.engine_inputs(family) -> T556.run_fast_ticks (curves off) -> T556.cycle_rows."""
    from python_bridge import tick_cache
    ticks = tick_cache.TickArrays(df["time"].values, df["bid"].values, df["ask"].values)
    deposit = cfg.get(DEPOSIT_KEY) if deposit is None else deposit
    return T6.cycle_rows(T6.run_fast_ticks(ticks, T6.engine_inputs(cfg), account_of(deposit)))


PROBE_TOL_PIPS = 1.5                                       # the fill of a grid level is at the ask of the tick that triggered it: the gap between two levels is the step plus the difference of two spreads


def first_gap_pips(positions: list, pip: float):
    """The gap in pips between the two lowest levels of a side's open book [(lvl, price)]; None when fewer than two positions stand."""
    pos = sorted(positions)
    return abs(pos[1][1] - pos[0][1]) / pip if len(pos) >= 2 else None


def gap_summary(samples: dict) -> dict:
    """{side: {pips (median), n, lo, hi}} of the gap samples per side; a side without a sample is absent."""
    return {side: {"pips": float(np.median(v)), "n": len(v), "lo": float(min(v)), "hi": float(max(v))} for side, v in samples.items() if v}


def probe_first_add(df, cfg_arm: dict, steps: int = 12, deposit: float | None = None) -> dict:
    """The patch FIRED: run the engines on growing prefixes of the tape and, whenever a side holds a book of two positions or more, read the gap in pips between its first two levels.  The gap of the first add
    is the base step of the arm plus the difference of two spreads, so the MEDIAN over the prefixes is taken.  -> {side: {pips (median), n (samples), lo, hi}} (a side never seen with two positions is absent)."""
    from python_bridge import tick_cache
    inp = T6.engine_inputs(cfg_arm)
    deposit = cfg_arm.get(DEPOSIT_KEY) if deposit is None else deposit
    n, got = len(df), {"buy": [], "sell": []}
    for i in range(1, steps + 1):
        m = max(2, int(n * i / steps))
        ticks = tick_cache.TickArrays(df["time"].values[:m], df["bid"].values[:m], df["ask"].values[:m])
        book = T6.open_book(T6.run_fast_ticks(ticks, inp, account_of(deposit)))
        for side, key in (("buy", "L"), ("sell", "S")):
            g = first_gap_pips(book[key], inp["pip"])
            if g is not None:
                got[side].append(g)
    return gap_summary(got)


def probe_ok(got, new: float, old: float, tol: float = PROBE_TOL_PIPS) -> bool:
    """The observed first-add gap `got` (pips) is the arm's step `new` within the spread tolerance, and - when the arm changed the step - closer to the new step than to the old one."""
    if got is None:
        return False
    if abs(got - new) > tol:
        return False
    return new == old or abs(got - new) < abs(got - old)


# ============================================================================== the rows of a leg-week-arm

def mark_at(hours: list, t_s: float) -> float:
    """The end mark at time t_s (epoch seconds): the floating of the last hour that ENDED at or before t_s (hours = [(hour start, floating, margin)]); 0.0 before the first hour."""
    last = 0.0
    for e, fl, _mg in hours:
        if e + 3600 <= t_s:
            last = fl
        else:
            break
    return last


def leg_of_run(run: dict) -> dict:
    """{hours: [(epoch, floating, margin)], cycles: [(close epoch, profit)]} of a run, by the project's own reader of hourly curves (t354.leg_of: closed hours carried, both sides summed)."""
    import t354_short_ladder as S
    cyc = [{"closed": True, "profit": r["profit"], "close_time": dt.datetime.utcfromtimestamp(r["t_close"] * 3600.0).strftime("%Y-%m-%dT%H:%M:%S")} for r in run["rows"] if is_closed(r)]
    return S.leg_of({"payload": {"hourly_curves": run["curves"], "cycles": cyc}})


def piggy_floor(leg: dict, lo_s: float, hi_s: float, stop_out: float) -> float:
    """The piggy-bank floor of the window [lo_s, hi_s): the least capital with which t268.withdrawal_machine (mode tp, the broker's stop-out) lives through the window's hours and closed cycles."""
    import t268_mutual_aid as M
    import t354_short_ladder as S
    sl = S.cut(leg, int(lo_s), int(hi_s))
    if len(sl["hours"]) < 2:
        return 0.0
    return float(S.piggy_capital(sl, machine=lambda legs, c: M.withdrawal_machine(legs, capital=c, mode="tp", stop_out_pct=stop_out)))


def week_row(run: dict, leg: dict, origin_h: float, w0: float, w1: float, stop_out: float, floor_fn=piggy_floor) -> dict:
    """The numbers of ONE week of ONE arm from a run that covers the origin up to at least the week end.  Everything here is a function of what happened up to w1 (a cycle open at w1 enters through the
    mark, its age and the open count only), so the row of a week is the same whether it is cut from the whole tape or from a run that stops at the week end."""
    rows = run["rows"]
    closed = [r for r in rows if is_closed(r) and w0 <= r["t_close"] < w1]
    open_end = [r for r in rows if r["t_open"] < w1 and (not is_closed(r) or r["t_close"] >= w1)]
    mark_end, mark_start = mark_at(leg["hours"], w1 * 3600.0), mark_at(leg["hours"], w0 * 3600.0)
    profit = float(sum(r["profit"] for r in closed))
    return {"cycles": len(closed), "closed": profit, "mark_end": mark_end, "d_mark": mark_end - mark_start, "income": profit + mark_end - mark_start,
            "trades": int(2 * sum(r["levels"] for r in closed)), "opened": int(sum(1 for r in rows if w0 <= r["t_open"] < w1)),
            "deep_closed": int(sum(1 for r in closed if r["levels"] >= DEPTH_EVENT)), "max_levels_closed": int(max((r["levels"] for r in closed), default=0)),
            "open_cycles": len(open_end), "oldest_open_d": ((w1 - min(r["t_open"] for r in open_end)) / 24.0) if open_end else None,
            "longest_closed_d": max(((r["t_close"] - r["t_open"]) / 24.0 for r in closed), default=None),
            "floor_week": floor_fn(leg, w0 * 3600.0, w1 * 3600.0, stop_out), "floor_cum": floor_fn(leg, origin_h * 3600.0, w1 * 3600.0, stop_out)}


# ============================================================================== the ledger (docs/data/shadow_ledger.jsonl, append-only, separate from the forward ledger of T-589)

FLOOR_FIELDS = ("floor_week", "floor_cum")                 # not recomputed for the earlier weeks of the weekly mode (the bisection of a long window is the slow part): never compared when either side lacks them
NUM_FIELDS = ("ticks", "cycles", "closed", "mark_end", "d_mark", "income", "trades", "opened", "deep_closed", "max_levels_closed", "open_cycles", "oldest_open_d", "longest_closed_d", "floor_week", "floor_cum")


def clean(r: dict) -> dict:
    """A ledger row with its floats rounded to 6 places and every non-finite float turned into null."""
    return {k: (None if isinstance(v, float) and not math.isfinite(v) else round(v, 6) if isinstance(v, float) else v) for k, v in r.items()}


def key_of(r: dict) -> tuple:
    k = r["kind"]
    if k == "plan":
        return (k, r["plan"])
    if k == "week":
        return (k, r["plan"], r["week"], r["arm"])
    if k == "identity":
        return (k, r["plan"], r["week"])
    if k == "mini":
        return (k, r["plan"], r["week"], int(r["written"]))               # every mini-run is kept: a later one does not hide an earlier one, the last one is read
    if k == "tape":
        return (k, r["plan"], r["week"])
    if k == "live":
        return (k, r["leg"], r["week"])
    if k == "supersede":
        return (k, r["plan"], r["week"], r["arm"])
    raise ValueError("unknown ledger kind %r" % (k,))


def number_diffs(a: dict, b: dict, tol: float = 1e-6) -> list:
    """[(field, old, new)] of the numeric fields of two week rows that differ beyond tol (relative to the larger of 1 and the values)."""
    out = []
    for f in NUM_FIELDS:
        x, y = a.get(f), b.get(f)
        if x is None and y is None:
            continue
        if f in FLOOR_FIELDS and (x is None or y is None):
            continue
        if x is None or y is None or abs(x - y) > tol * max(1.0, abs(x), abs(y)):
            out.append((f, x, y))
    return out


def append_rows(rows: list, path: str = LEDGER) -> dict:
    """Append the rows whose key is not in the ledger yet.  A row whose key is there is NEVER overwritten: equal numbers count as `same`, different numbers are a CONFLICT (the tape or the code moved under the
    ledger) and are returned for the caller to say out loud.  -> {written, same, conflicts: [(key, diffs)]}."""
    have = {key_of(r): r for r in FL.read_ledger(path)}
    new, same, conflicts = [], 0, []
    for r in rows:
        r = clean(r)
        k = key_of(r)
        if k in have:
            d = number_diffs(have[k], r) if r["kind"] == "week" else []
            if d:
                conflicts.append((k, d))
            else:
                same += 1
            continue
        have[k] = r
        new.append(r)
    if new:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "a", encoding="utf-8", newline="") as f:
            for r in new:
                f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    return {"written": len(new), "same": same, "conflicts": conflicts}


def usd_in_quote_units(pair: str, usd: float = 10000.0, loader=None):
    """How many units of the leg's QUOTE currency are `usd` dollars at the project's static rate (python_bridge/symbol_spec.py: usd_per_unit_per_lot / contract_size, the snapshot the cards use); None when the
    cached spec is not there.  The engine's own deposit of profile A0 is 10 000 RAW units whatever the quote currency is, so a JPY leg sees 10 000 yen: this is the figure to give --deposit to see 10 000 dollars."""
    try:
        if loader is None:
            from python_bridge import symbol_spec
            loader = lambda sym: symbol_spec.load(sym, allow_fetch=False)                  # noqa: E731
        sp = loader(pair)
        return float(usd) * float(sp.contract_size) / float(sp.usd_per_unit_per_lot)
    except Exception:                                      # noqa: BLE001 - no spec, no figure
        return None


def quote_of(pair: str) -> str:
    """The quote currency of a six-letter pair (EURCAD -> CAD): the unit the clone engine books its money in."""
    return str(pair)[3:6].upper()


def deposit_in_dollars(pair: str, deposit: float | None, loader=None):
    """What a deposit (quote units; None = the engine's RAW 10 000 units) is worth in dollars at the project's static rate; None without the cached spec."""
    per_dollar = usd_in_quote_units(pair, 1.0, loader=loader)
    if not per_dollar:
        return None
    return float(RAW_DEPOSIT if deposit is None else deposit) / per_dollar


def resolve_deposit(leg: dict, explicit: float | None, plans: list, usd: float = 10000.0, converter=None) -> tuple:
    """(deposit in quote units or None for the engine's own, the rule that chose it) for a leg about to get a plan.  Order: an explicit --deposit (refused when it is the raw 10 000 of a non-dollar quote currency);
    the latest plan the ledger already holds for this leg and this family file (frozen: it keeps its deposit); a dollar-quote pair (the engine's 10 000 IS dollars); otherwise ten thousand dollars converted to the
    quote currency at the project's static rate.  No cached spec to convert with: REFUSED (SystemExit) - a non-dollar unit never runs on the raw 10 000."""
    pair, dollar = leg["pair"], quote_of(leg["pair"]) == "USD"
    if explicit is not None:
        if not dollar and float(explicit) == RAW_DEPOSIT:
            raise SystemExit("REFUSED: --deposit %g on %s is the engine's raw default of 10 000 %s units, not 10 000 dollars" % (explicit, leg["name"], quote_of(pair)))
        return float(explicit), "explicit"
    sha = sha256_file(leg["family"])
    mine = [r for r in plans if r["leg"] == leg["name"] and r["family_sha"] == sha]
    if mine:
        last = mine[0]
        for r in mine:
            if r["written"] > last["written"]:
                last = r
        return last.get("deposit"), "inherited from the latest plan of the leg (%s)" % last["plan"]
    if dollar:
        return None, "a dollar-quote pair: the engine's 10 000 is 10 000 dollars"
    units = usd_in_quote_units(pair, usd) if converter is None else converter(pair, usd)
    if units is None:
        raise SystemExit("REFUSED: %s trades in %s and the cached spec to convert %g dollars is missing: give --deposit N in %s units (the raw 10 000 is not allowed)" % (leg["name"], quote_of(pair), usd, quote_of(pair)))
    return float(round(units)), "%g dollars converted at the project's static rate" % usd


def fmt_deposit(deposit) -> str:
    """A deposit as a short label: 1617560 (no exponent) for an integer, %g otherwise."""
    return ("%d" % deposit) if float(deposit).is_integer() else ("%g" % deposit)


def plan_id(name: str, sha: str, deposit: float | None = None) -> str:
    """leg@sha8 of the family file; an explicit deposit (not the engine's own) is part of the identity of the plan: +d<deposit>."""
    return "%s@%s%s" % (name, sha[:8], "" if deposit is None else "+d" + fmt_deposit(deposit))


def stop_out_of(broker: str) -> float:
    import t268_mutual_aid as M
    return float(M.broker_terms(broker)["stop_out"])


def plan_row(leg: dict, origin_h: float, first_h: float, last_h: float, ticks: int, seam: dict, now: float, retro: bool, stop_out: float, exact_twin, deposit: float | None = None,
             deposit_rule: str | None = None) -> dict:
    """The frozen plan of a leg: the arms, the fields changed with old and new values AFTER rounding, the realised multipliers, the family file's sha256, the core stamp, the origin, the gap policy."""
    sha = sha256_file(leg["family"])
    fields = []
    for arm, k in ARMS:
        for side, t in sorted(step_table(leg["cfg"], k).items()):
            fields.append({"arm": arm, "side": side, "field": t["field"], "old": t["old"], "new": t["new"], "mult": round(t["mult"], 4) if t["mult"] else None})
    try:
        from python_bridge import provenance
        core = provenance.core_sha256()[:8]
    except Exception:                                      # noqa: BLE001 - a plan without a stamp says so
        core = "?"
    return {"kind": "plan", "plan": plan_id(leg["name"], sha, deposit), "deposit": deposit, "leg": leg["name"], "pair": leg["pair"], "broker": leg["broker"], "family": os.path.basename(leg["family"]), "family_sha": sha,
            "origin": label_of_h(origin_h), "origin_h": origin_h, "tape_first_h": first_h, "tape_last_h": last_h, "ticks": int(ticks), "seams": int(seam.get("seams", 0)),
            "zero_records": int(seam.get("zero_records", 0)), "arms": [a for a, _ in ARMS], "fields": fields, "take": leg.get("take"), "profile": PROFILE, "core": core, "stop_out": stop_out,
            "gap_policy": "continue across a seam, the same for both arms; seams counted here", "exact_twin": exact_twin, "written": now, "retro": bool(retro),
            "scored": bool(leg.get("scored")), "usd10k_units": usd_in_quote_units(leg["pair"]), "deposit_rule": deposit_rule, "deposit_usd": deposit_in_dollars(leg["pair"], deposit),
            "predictions": "docs/tasks.yaml T-617 predict_1024shadow (36)-(39)"}


def exact_twin_of(name: str, path: str = FORWARD_LEDGER):
    """Whether the forward ledger's twin of this bot was built from this very family file (the latest `pred` row's exact_twin); None when the ledger has no row of the bot."""
    last = None
    for r in FL.read_ledger(path):
        if r.get("kind") == "pred" and r.get("bot") == name:
            last = r.get("exact_twin")
    return last


# ============================================================================== one leg: both arms over [origin, end) and the rows of its complete weeks

def identity_check(ref_rows: list, arm_rows: list, full_rows: list, w1: float) -> dict:
    """The ENGINE-PATH CHECK on the leg's first week (the ledger kind is still called `identity`; its rows are kept as they were written).  `ref_rows` = T556.run_fast_ticks (curves off) on the week's ticks;
    `arm_rows` = the shadow's x1.0 arm (curves on) on the SAME ticks - the SAME engine twice; `full_rows` = the x1.0 arm on the whole tape.  identical: the two runs on the week agree cycle for cycle (observing the
    curves changes no cycle); prefix: the cycles the whole-tape run closed before the week's end are the cycles the week-only run closed (the engine has no look-ahead).  It does NOT compare anything with the
    forward-ledger forecast (a p5..p95 band of weekly closed cycles, no cycle list) or with the live bot."""
    same, where = T6.rows_identical(ref_rows, arm_rows)
    pre_full = [r for r in full_rows if is_closed(r) and r["t_close"] < w1]
    pre_arm = [r for r in arm_rows if is_closed(r) and r["t_close"] < w1]
    pre_same, pre_where = T6.rows_identical(sorted(pre_full, key=lambda r: (r["t_open"], r["side"])), sorted(pre_arm, key=lambda r: (r["t_open"], r["side"])))
    return {"identical": bool(same), "first_diff": where, "n_ref": len(ref_rows), "n_arm": len(arm_rows), "prefix_identical": bool(pre_same), "prefix_n": len(pre_arm), "prefix_first_diff": pre_where}


def tape_week_facts(th, w0: float, w1: float) -> dict:
    """The facts of the TICKS of the week [w0, w1) (th = sorted tick times, hours): how many, the first and the last, and the LONGEST HOLE between two consecutive ticks inside the week, in minutes, with the hour it
    starts at.  The weekend and the gap before the Monday opening lie outside the ticks of a week, so they are not holes; a hole above HOLE_FLAG_MIN minutes is a bot that was down or a feed that was cut."""
    m = th[(th >= w0) & (th < w1)]
    if len(m) == 0:
        return {"ticks": 0, "first_tick_h": None, "last_tick_h": None, "max_hole_min": None, "hole_at_h": None}
    if len(m) == 1:
        return {"ticks": 1, "first_tick_h": float(m[0]), "last_tick_h": float(m[0]), "max_hole_min": 0.0, "hole_at_h": float(m[0])}
    gaps = np.diff(m)
    i = int(np.argmax(gaps))
    return {"ticks": int(len(m)), "first_tick_h": float(m[0]), "last_tick_h": float(m[-1]), "max_hole_min": float(gaps[i]) * 60.0, "hole_at_h": float(m[i])}


def tape_week_facts_of(df, w0: float, w1: float) -> dict:
    """tape_week_facts of a tape frame."""
    return tape_week_facts(times_h(df), w0, w1)


def tape_rows_of(th, weeks: list, plan_id_: str, leg_name: str, now: float) -> list:
    """One `tape` ledger row per week: the facts of tape_week_facts (the tape is the same for both arms)."""
    return [dict(tape_week_facts(th, w["w0"], w["w1"]), kind="tape", plan=plan_id_, leg=leg_name, week=w["label"], written=now) for w in weeks]


def compute_leg(leg: dict, df, origin_h: float, weeks: list, runner, ref_runner, floor_fn, plan: dict, now: float, retro: bool, stop_out: float, with_identity: bool = True, log=print,
                floors_for=None) -> dict:
    """Both arms on the ticks [origin, end of the last week of `weeks`) - ONE continuous run each - then the rows of every week of `weeks` and, optionally, the identity record of the first week.
    The floors (the slow part) are computed for the weeks whose label is in `floors_for` (None = every week); the other weeks carry None.
    -> {rows: [ledger rows], identity: row | None, secs: {arm: seconds}, gates: {arm: counts}, tape: [tape rows of the weeks]}."""
    end_h = weeks[-1]["w1"]
    sl = slice_ticks(df, origin_h, end_h)
    th = times_h(sl)
    out, secs, gates, fulls = [], {}, {}, {}
    for arm, k in ARMS:
        cfg_arm, _ = patched_cfg(leg["cfg"], k)
        run = runner(sl, cfg_arm)
        secs[arm], gates[arm], fulls[arm] = run["seconds"], run["gates"], run
        legd = leg_of_run(run)
        log("  %s %s: %d ticks, %d cycles, %.1f s" % (leg["name"], arm, run["ticks"], len(run["rows"]), run["seconds"]))
        for w in weeks:
            row = week_row(run, legd, origin_h, w["w0"], w["w1"], stop_out, floor_fn if floors_for is None or w["label"] in floors_for else (lambda *_a: None))
            row.update(kind="week", plan=plan["plan"], leg=leg["name"], pair=leg["pair"], broker=leg["broker"], arm=arm, k=k, week=w["label"], complete=bool(w["complete"]),
                       ticks=int(((th >= w["w0"]) & (th < w["w1"])).sum()), written=now, retro=bool(retro))
            out.append(row)
    ident = None
    if with_identity:
        w = weeks[0]
        wk = slice_ticks(df, w["w0"], w["w1"])
        arm_run = runner(wk, patched_cfg(leg["cfg"], 1.0)[0])
        ident = dict(identity_check(ref_runner(wk, leg["cfg"]), arm_run["rows"], fulls[ARM_CTL]["rows"], w["w1"]), kind="identity", plan=plan["plan"], leg=leg["name"], week=w["label"],
                     ticks=int(len(wk)), written=now, what=ENGINE_CHECK_WHAT)
    return {"rows": out, "identity": ident, "secs": secs, "gates": gates, "tape": tape_rows_of(th, weeks, plan["plan"], leg["name"], now)}


def tape_span(df) -> tuple:
    th = times_h(df)
    return float(th[0]), float(th[-1])


# ============================================================================== aggregation, pairing, the predictions

def active_plans(rows: list) -> dict:
    """{leg: plan row}: of the plans of a leg that have week rows, the LATEST written (a re-run with another deposit or a changed family file supersedes the plan before it; the old rows stay in the ledger)."""
    have = {r["plan"] for r in rows if r.get("kind") == "week"}
    best = {}
    for r in rows:
        if r.get("kind") == "plan" and r["plan"] in have:
            cur = best.get(r["leg"])
            if cur is None or r["written"] > cur["written"]:
                best[r["leg"]] = r
    return best


def superseded_keys(rows: list) -> set:
    """{(plan, week, arm)} of the week rows the ledger itself marks as superseded (kind `supersede`)."""
    return {(r["plan"], r["week"], r["arm"]) for r in rows if r.get("kind") == "supersede"}


def week_rows_of(rows: list) -> list:
    """The complete-week rows of the ACTIVE plan of each leg (a leg with no plan row keeps all its rows) that no `supersede` record marks."""
    act = {leg: p["plan"] for leg, p in active_plans(rows).items()}
    sup = superseded_keys(rows)
    return [r for r in rows if r.get("kind") == "week" and r.get("complete") and act.get(r["leg"], r["plan"]) == r["plan"] and (r["plan"], r["week"], r["arm"]) not in sup]


def supersede_rows(rows: list, now: float) -> list:
    """The `supersede` records still to be written: for every week row of a plan that is not the ACTIVE plan of its leg (a later plan of the leg - another deposit or another family file - has week rows), one record
    {plan, week, arm, superseded_by}.  The ledger stays append-only: the week rows are never touched, a reader that sums week rows skips the keys that have a record of this kind."""
    act = active_plans(rows)
    done = superseded_keys(rows)
    out = []
    for r in rows:
        if r.get("kind") != "week":
            continue
        a = act.get(r["leg"])
        k = (r["plan"], r["week"], r["arm"])
        if a is None or r["plan"] == a["plan"] or k in done:
            continue
        done.add(k)
        out.append({"kind": "supersede", "leg": r["leg"], "plan": r["plan"], "week": r["week"], "arm": r["arm"], "superseded_by": a["plan"],
                    "reason": "a later plan of the leg (another deposit or another family file) has week rows", "written": now})
    return out


def tape_index(rows: list) -> dict:
    """{(plan, week): tape row}."""
    return {(r["plan"], r["week"]): r for r in rows if r.get("kind") == "tape"}


def age_at_last_tick(r: dict, tape: dict):
    """(age in days of the oldest cycle open at the week end, measured to the LAST TICK of the week; True) when the ledger has the tape row of the week - the stored age runs to Monday 00:00 and so includes the
    closed weekend; (the stored age, False) when it has not; (None, True) when no cycle was open."""
    v = r.get("oldest_open_d")
    if v is None:
        return None, True
    t = tape.get((r["plan"], r["week"]))
    if t is None or t.get("last_tick_h") is None:
        return v, False
    return v - (h_of_label(r["week"]) + WEEK_H - t["last_tick_h"]) / 24.0, True


def paired(rows: list) -> dict:
    """{leg: [(week, control row, arm row)]} for the weeks where both arms have a COMPLETE-week row, in week order."""
    by = {}
    for r in week_rows_of(rows):
        by.setdefault((r["leg"], r["week"]), {})[r["arm"]] = r
    out = {}
    for (leg, week), d in sorted(by.items()):
        if ARM_CTL in d and ARM_TEST in d:
            out.setdefault(leg, []).append((week, d[ARM_CTL], d[ARM_TEST]))
    return out


def cmp3(arm, ctl) -> str:
    """'lower' / 'tied' / 'higher': the arm against the control, tied inside TIE of the larger absolute value (both zero is a tie)."""
    scale = max(abs(arm), abs(ctl))
    if scale == 0.0 or abs(arm - ctl) <= TIE * scale:
        return "tied"
    return "lower" if arm < ctl else "higher"


def count3(pairs: list, field: str) -> dict:
    c = {"lower": 0, "tied": 0, "higher": 0}
    for _w, a, b in pairs:
        c[cmp3(b[field], a[field])] += 1
    return c


def sums(pairs: list, field: str) -> tuple:
    return (sum(a[field] for _w, a, _b in pairs), sum(b[field] for _w, _a, b in pairs))


def ratio(num: float, den: float):
    return (num / den) if den else None


def pooled_trades(by_leg: dict, legs) -> tuple:
    """(arm trades, control trades, ratio) summed over the weeks of the given legs."""
    c = t = 0
    for leg in legs:
        for _w, a, b in by_leg.get(leg, []):
            c += a["trades"]
            t += b["trades"]
    return t, c, ratio(t, c)


def legs_with_arm_lower_closed(by_leg: dict, legs) -> tuple:
    """(legs whose summed closed profit of the arm is strictly below the control's, legs present, [(leg, control sum, arm sum)])."""
    lower, rows = 0, []
    for leg in legs:
        if leg not in by_leg:
            continue
        c, t = sums(by_leg[leg], "closed")
        rows.append((leg, c, t))
        lower += 1 if t < c else 0
    return lower, len(rows), rows


def max_cycle_age(rows: list) -> list:
    """[(age days, leg, arm, week, kind)] of the oldest cycle (open at a week end or closed in the week) of every arm of every leg, longest first."""
    best = {}
    tape = tape_index(rows)
    for r in week_rows_of(rows):
        for f, what in (("oldest_open_d", "open at the week end"), ("longest_closed_d", "closed in the week")):
            v = age_at_last_tick(r, tape)[0] if f == "oldest_open_d" else r.get(f)
            if v is not None and v > best.get((r["leg"], r["arm"]), (-1.0,))[0]:
                best[(r["leg"], r["arm"])] = (v, r["week"], what)
    return sorted(((v, leg, arm, w, what) for (leg, arm), (v, w, what) in best.items()), reverse=True)


def score_predictions(rows: list) -> list:
    """predict_1024shadow (36)-(39) of docs/tasks.yaml T-617, HIT / MISS by their own text.  Items: (number, text, verdict, detail lines)."""
    by_leg = paired(rows)
    items = []
    mini = [r for r in rows if r.get("kind") == "mini"]
    ident = [r for r in rows if r.get("kind") == "identity"]
    if mini:
        m = mini[-1]
        det = ["judged leg-week: %s, week %s: the x1.0 arm (curves on) and T556.run_fast_ticks (curves off, the same engine) on the same ticks: %d vs %d cycles, %s" % (
            m["leg"], m["week"], m["n_ref"], m["n_arm"], "IDENTICAL cycle for cycle" if m["identical"] else "DIFFERENT, first difference at cycle index %s" % m.get("first_diff"))]
        v36 = "HIT" if m["identical"] else "MISS"
    else:
        det, v36 = ["no mini-run record in the ledger"], "NOT SCORABLE"
    if ident:
        det.append("the retro's own engine-path check on the first week of every leg: %d of %d identical; whole-tape run equals the week-only run before the week end in %d of %d" % (
            sum(1 for r in ident if r["identical"]), len(ident), sum(1 for r in ident if r.get("prefix_identical")), len(ident)))
        det.append("what this proves: the same engine twice (curves on/off change no cycle, no look-ahead); it is NOT equality with the forward-ledger forecast (a p5..p95 band of weekly cycle counts, no cycle list) and NOT with the live bot - "
                   "the anchor to the live bots is the weekly count in section 4b")
        if v36 == "HIT" and not all(r["identical"] for r in ident):
            det.append("the judged leg-week holds, but a retro leg-week is NOT identical: " + ", ".join(r["leg"] for r in ident if not r["identical"]))
    items.append((36, "the x1.0 twin reproduces the existing static twin of the live set cycle for cycle on the judged leg-week (0.80) [read: the t556 engine path on the same ticks]", v36, det))
    scored = [leg for leg in SCORED if leg in by_leg]
    t, c, r37 = pooled_trades(by_leg, scored)
    det = []
    if r37 is None:
        v37 = "NOT SCORABLE"
        det.append("no complete leg-week of the scored set in the ledger")
    else:
        v37 = "HIT" if r37 <= P37_MAX else "MISS"
        det.append("scored set (%d of %d legs present): trades x1.6 %d, x1.0 %d, ratio %.3f (bar: at most %.2f)" % (len(scored), len(SCORED), t, c, r37, P37_MAX))
        alt = pooled_trades(by_leg, sorted(by_leg))
        pairs_pool = {}
        for leg, pr in by_leg.items():
            p = pr[0][1]["pair"]
            a_, b_ = pairs_pool.get(p, (0, 0))
            pairs_pool[p] = (a_ + sum(x["trades"] for _w, _a, x in pr), b_ + sum(y["trades"] for _w, y, _b in pr))
        det.append("every active leg (%d): ratio %s; by pair (both feeds pooled): %s" % (len(by_leg), ascii_num(alt[2], "%.3f"), ", ".join("%s %s" % (p, ascii_num(ratio(a_, b_), "%.3f")) for p, (a_, b_) in sorted(pairs_pool.items()))))
        loo = [(leg, pooled_trades(by_leg, [x for x in scored if x != leg])[2]) for leg in scored]
        det.append("leave one scored leg out: " + ", ".join("%s %s" % (leg.replace("FAM_", ""), ascii_num(v, "%.3f")) for leg, v in loo))
    items.append((37, "over the weeks of live tape on disk the x1.6 twin has at most %.2f of the x1.0 twin's trades, pooled over the legs (0.65)" % P37_MAX, v37, det))
    lower, present, per = legs_with_arm_lower_closed(by_leg, SCORED)
    det = ["closed profit summed over the weeks, per leg (control -> arm): " + "; ".join("%s %s -> %s %s" % (leg.replace("FAM_", ""), ascii_num(c_, "%.1f"), ascii_num(t_, "%.1f"), "LOWER" if t_ < c_ else "not lower") for leg, c_, t_ in per)]
    if present == 0:
        v38 = "NOT SCORABLE"
    elif lower >= P38_MIN:
        v38 = "HIT"
    elif present - lower > P38_OF - P38_MIN:
        v38 = "MISS"
    else:
        v38 = "PENDING (%d of %d legs present, %d lower)" % (present, P38_OF, lower)
    det.append("%d of %d scored legs have the arm's closed profit lower (bar: at least %d of %d)" % (lower, present, P38_MIN, P38_OF))
    others = [leg for leg in sorted(by_leg) if leg not in SCORED]
    if others:
        l2, p2, per2 = legs_with_arm_lower_closed(by_leg, others)
        det.append("beside, not scored: " + "; ".join("%s %s -> %s" % (leg.replace("FAM_", ""), ascii_num(c_, "%.1f"), ascii_num(t_, "%.1f")) for leg, c_, t_ in per2))
    pl = {}
    for leg, c_, t_ in per:
        p = leg.split("_")[-1]
        a_, b_ = pl.get(p, (0.0, 0.0))
        pl[p] = (a_ + c_, b_ + t_)
    det.append("by pair (the same quote currency, so the two feeds of a pair add; they are two observations of ONE price path): " + "; ".join("%s %s" % (p, "LOWER" if b_ < a_ else "not lower") for p, (a_, b_) in sorted(pl.items())))
    items.append((38, "the x1.6 twin's closed profit is lower than the x1.0 twin's in at least %d of the %d legs (0.65)" % (P38_MIN, P38_OF), v38, det))
    ages = max_cycle_age(rows)
    if not ages:
        v39, det = "NOT SCORABLE", ["no complete leg-week in the ledger"]
    else:
        worst = ages[0]
        v39 = "HIT" if worst[0] < HANG_DAYS else "MISS"
        det = ["the oldest cycle of any arm of any leg: %.1f days (%s, arm %s, week %s, %s); bar: none of %.0f days or more" % (worst[0], worst[1], worst[2], worst[3], worst[4], HANG_DAYS),
               "the tape is too short for a 90-day cycle to exist before week 13 of a leg: a HIT here is the design's point, NOT a finding on hangs"]
    items.append((39, "neither twin has a cycle of %.0f days or more on the live tape of the weeks on disk (0.90)" % HANG_DAYS, v39, det))
    return items


def segments(rows: list) -> list:
    """The SEGMENT DECOMPOSITION of the turnover and money difference: the first two weeks of each leg against the later weeks (the tape-start share), each pair left out in turn, and the few leg-weeks that carry
    the closed-profit loss.  Trades are unit-free and pooled; money stays per leg (the unit of its quote currency)."""
    by_leg = paired(rows)
    if not by_leg:
        return ["no paired leg-week"]
    L = []
    first = [(a, b) for pr in by_leg.values() for _w, a, b in pr[:2]]
    rest = [(a, b) for pr in by_leg.values() for _w, a, b in pr[2:]]
    for name, part in (("the first two weeks of each leg", first), ("the later weeks", rest)):
        if part:
            ct, tt = sum(a["trades"] for a, _b in part), sum(b["trades"] for _a, b in part)
            L.append("%-34s leg-weeks %3d: trades x1.6 %6d against x1.0 %6d (ratio %s)" % (name, len(part), tt, ct, ascii_num(ratio(tt, ct), "%.3f")))
    for leg, pr in sorted(by_leg.items()):
        d1 = sum(b["closed"] - a["closed"] for _w, a, b in pr[:2])
        d2 = sum(b["closed"] - a["closed"] for _w, a, b in pr[2:])
        share = (d1 / (d1 + d2)) if (d1 + d2) and d1 * (d1 + d2) > 0 else None
        L.append("  %-16s closed profit, arm minus control: first two weeks %s, later weeks %s%s" % (
            leg, ascii_num(d1, "%+.1f"), ascii_num(d2, "%+.1f"), "" if share is None else " (%.0f%% of the total difference sits in the first two weeks)" % (100.0 * share)))
    pairs = sorted({pr[0][1]["pair"] for pr in by_leg.values()})
    if len(pairs) > 1:
        for p in pairs:
            keep = [leg for leg, pr in by_leg.items() if pr[0][1]["pair"] != p]
            t, c, r = pooled_trades(by_leg, keep)
            low, present, _per = legs_with_arm_lower_closed(by_leg, keep)
            L.append("leave %s out: trades x1.6 %d against x1.0 %d (ratio %s); legs with the arm's closed profit lower: %d of %d" % (p, t, c, ascii_num(r, "%.3f"), low, present))
    allp = [(leg, w, a, b) for leg, pr in by_leg.items() for w, a, b in pr]
    d = sorted(((b["closed"] - a["closed"]) / (abs(a["closed"]) if a["closed"] else 1.0), leg, w) for leg, w, a, b in allp)
    neg = [x for x in d if x[0] < 0]
    L.append("leg-weeks with the arm's closed profit below the control: %d of %d%s" % (len(neg), len(allp), "; the three deepest (relative to the control's week): " + "; ".join(
        "%s %s %+.0f%%" % (leg.replace("FAM_", ""), w, 100.0 * v) for v, leg, w in neg[:3]) if neg else ""))
    return L


# ============================================================================== the report

def age_text(r: dict, tape: dict) -> str:
    """The age column: days to the last tick of the week; 'm' after the number when the ledger has no tape row of the week and the age runs to Monday 00:00 (it then includes the closed weekend)."""
    v, tick = age_at_last_tick(r, tape)
    return ascii_num(v, "%.1f") + ("" if tick else "m")


def hole_text(t: dict | None) -> str:
    if t is None or t.get("max_hole_min") is None:
        return "-"
    return "%.1f min%s" % (t["max_hole_min"], "  <-- HOLE" if t["max_hole_min"] > HOLE_FLAG_MIN else "")


def week_table(leg: str, pr: list, tape: dict | None = None) -> list:
    tape = tape or {}
    hdr = ("week        | cycles closed ctl  arm |  closed profit  ctl      arm      diff |  d mark in week  ctl      arm      diff | trades  ctl  arm | oldest open d at last tick ctl   arm | "
           "floor wk  ctl      arm   | arm vs control: profit / trades | longest tick hole")
    L = [hdr]
    for w, a, b in pr:
        vp = "higher" if cmp3(b["closed"], a["closed"]) == "higher" else "lower" if cmp3(b["closed"], a["closed"]) == "lower" else "tied"
        vt = cmp3(b["trades"], a["trades"])
        L.append("%-11s | %17d %4d | %20s %8s %9s | %24s %8s %9s | %11d %4d | %12s %5s | %9s %8s | %s / %s | %s" % (
            w, a["cycles"], b["cycles"], ascii_num(a["closed"]), ascii_num(b["closed"]), ascii_num(b["closed"] - a["closed"], "%+.1f"),
            ascii_num(a["d_mark"]), ascii_num(b["d_mark"]), ascii_num(b["d_mark"] - a["d_mark"], "%+.1f"), a["trades"], b["trades"],
            age_text(a, tape), age_text(b, tape), ascii_num(a["floor_week"], "%.0f"), ascii_num(b["floor_week"], "%.0f"), vp, vt, hole_text(tape.get((a["plan"], w)))))
    return L


def hole_lines(rows: list) -> list:
    """Section 2b: the longest hole between two ticks inside a week, over the leg-weeks of the active plans, and the leg-weeks above HOLE_FLAG_MIN."""
    act = {leg: p["plan"] for leg, p in active_plans(rows).items()}
    mine = [t for t in rows if t.get("kind") == "tape" and act.get(t["leg"], t["plan"]) == t["plan"] and t.get("max_hole_min") is not None]
    L = ["== 2b. TAPE HOLES (the longest gap between two ticks INSIDE a trading week; flagged above %.0f minutes: the weekend and the gap before the Monday opening lie outside a week's ticks, the opening gaps of the tapes are "
         "under 20 minutes, a restart of a bot takes 10-15 minutes and a clock-change outage was 35, so an intraday hole above half an hour is a bot that was down or a feed that was cut)" % HOLE_FLAG_MIN]
    if not mine:
        L.append("  no tape record in the ledger (python -X utf8 scripts/t617_shadow_twin.py --backfill)")
        return L
    worst = sorted(mine, key=lambda t: -t["max_hole_min"])[0]
    flagged = sorted(((t["leg"], t["week"], t["max_hole_min"]) for t in mine if t["max_hole_min"] > HOLE_FLAG_MIN))
    L.append("  %d leg-weeks with a tape record; the longest hole %.1f min (%s, week %s, from %s); flagged above %.0f min: %s" % (
        len(mine), worst["max_hole_min"], worst["leg"], worst["week"], dt.datetime.utcfromtimestamp(worst["hole_at_h"] * 3600.0).strftime("%a %d.%m %H:%M"), HOLE_FLAG_MIN,
        "; ".join("%s %s %.1f min" % x for x in flagged) if flagged else "none"))
    return L


def verdict_block(leg: str, pr: list) -> list:
    """The per-leg WHOLE-WINDOW table by scripts/verdict_table.py (control x1.0 and arm x1.6 on the same window).  Cycles are summarised (the ledger holds rows, not cycles): one entry of the closed profit and one of the
    end mark, whose age is the oldest open cycle of the last week."""
    import verdict_table as VT
    if not pr:
        return []
    lw, lc, la = pr[-1]
    date_to = label_of_h(h_of_label(lw) + WEEK_H - 24.0)
    rows = []
    for name, rws, last in (("control", [a for _w, a, _b in pr], lc), (ARM_TEST, [b for _w, _a, b in pr], la)):
        closed = sum(r["closed"] for r in rws)
        mark = last["mark_end"]
        age = last["oldest_open_d"]
        cyc = [{"profit": closed, "closed": True, "close_time": "x", "open_time": ""}]
        if last["open_cycles"]:
            ot = label_of_h(h_of_label(lw) + WEEK_H - 24.0 - (age or 0.0) * 24.0)
            cyc.append({"profit": mark, "closed": False, "open_time": ot})
        m = {"net_profit_liquidation": closed + mark, "equity_max_drawdown": last["floor_cum"], "cycles": sum(r["cycles"] for r in rws), "trades": sum(r["trades"] for r in rws)}
        rows.append((name, m, cyc))
    book = [{"worker_flags": ["--shadow-clone-a0"], "payload": {"spread_pad_pips": 0.0}}]
    return VT.render(rows, date_to, float("inf"), title="%s: WHOLE WINDOW, the control x1.0 against the arm x1.6 on the same ticks (money in the clone's unit; floor = piggy bank since the origin)" % leg, cards=book).split("\n")


def forward_lines(rows: list, forward: list) -> list:
    """Section 4b: the live bot's closed cycles of a week against the x1.0 shadow's, for the weeks the forward ledger T-589 has SCORED (context, not a judgement: the live bot did not start the week flat, the shadow did)."""
    obs = {(r["bot"], r["week"]): r for r in forward if r.get("kind") == "obs" and r.get("scored")}
    pred = {(r["bot"], r["week"]): r for r in forward if r.get("kind") == "pred"}
    live = {(r["leg"], r["week"]): r for r in rows if r.get("kind") == "live"}
    L = ["== 4b. THE LIVE BOT AGAINST THE SHADOW (the live bots' weekly closed cycles from their heartbeat counter, kept in the ledger as `live` rows, and the weeks the forward ledger T-589 has scored; the frozen band is the forward "
         "ledger's p5..p95 of the 4-year twin; context, not a judgement: the live bot did not start the week flat, the shadow did)"]
    for leg, pr in sorted(paired(rows).items()):
        for w, a, b in pr:
            o = live.get((leg, w)) or obs.get((leg, w))
            pd_ = pred.get((leg, w))
            if o is None:
                continue
            L.append("  %-16s %s  live bot closed %3d cycles (frozen band %s), x1.0 shadow %3d (shadow/live %s), x1.6 shadow %3d" % (
                leg, w, o["cycles"], "%s..%s" % (pd_["cycles_p5"], pd_["cycles_p95"]) if pd_ else "-", a["cycles"], ascii_num(ratio(a["cycles"], o["cycles"]), "%.2f"), b["cycles"]))
    if len(L) == 1:
        L.append("  no live count (heartbeats or forward ledger) overlaps the shadow weeks")
    return L


def cost_lines(rows: list) -> list:
    """Section 7 of the report: what the engine cost per leg on this retro and what that makes of the weekly mode (which re-runs the plan from its origin to the week end)."""
    plans = {leg: p for leg, p in active_plans(rows).items() if p.get("engine_seconds")}
    by_leg = paired(rows)
    L = ["== 7. COST OF THE ENGINE (measured on this retro; the weekly mode re-runs the plan from its origin up to the week end, so the run of week n costs n times a week)"]
    total = 0.0
    for leg in sorted(plans):
        p = plans[leg]
        es = p["engine_seconds"]
        sec = float(es.get(ARM_CTL, 0.0)) + float(es.get(ARM_TEST, 0.0))
        nw = max(1, len(by_leg.get(leg, [])))
        total += sec / nw
        L.append("  %-16s %9d ticks, %2d weeks: engine seconds x1.0 %.1f, x1.6 %.1f = %.2f microseconds a tick; one leg-week of both arms %.2f engine minutes; the week-mode re-run at week %d: %.1f engine minutes" % (
            leg, p["ticks"], nw, float(es.get(ARM_CTL, 0.0)), float(es.get(ARM_TEST, 0.0)), 1e6 * sec / max(1, 2 * p["ticks"]), sec / nw / 60.0, nw, sec / 60.0))
    L.append("  all legs: one leg-week of both arms %.2f engine minutes in all; the weekly re-run at week n costs n times that (no carry-over of the engine state between weeks: DEBT T-617)" % (total / 60.0))
    return L


def render_report(rows: list, now_text: str, command: str, gate_line: str = "", title: str = "", forward: list | None = None) -> str:
    """The retrospective report from the ledger rows alone (plan, identity, mini, week) - no engine."""
    plans = active_plans(rows)
    for r in rows:
        if r.get("kind") == "plan" and r["leg"] not in plans:
            plans[r["leg"]] = r
    by_leg = paired(rows)
    tape = tape_index(rows)
    L = [title or "T-617: THE SHADOW TWIN OF THE STEP LEVER (x1.6 AGAINST x1.0 ON THE LIVE TAPE) - THE RETROSPECTIVE OVER THE WEEKS OF TAPE ON DISK",
         "%s: written %s (by date) by `%s` from docs/data/shadow_ledger.jsonl (%d plan, %d week, %d identity rows), the tapes of the live bots read through scripts/tape_files.py, the family files of C:/MT5Live read "
         "only; core %s; prediction: docs/tasks.yaml T-617 predict_1024shadow (written 12:42 24.10 before any shadow run). Nothing live was touched." % (
             PROV, now_text, command, sum(1 for r in rows if r.get("kind") == "plan"), len(week_rows_of(rows)), sum(1 for r in rows if r.get("kind") == "identity"),
             ",".join(sorted({p.get("core", "?") for p in plans.values()})) or "?"), ""]
    if gate_line:
        L += [gate_line, ""]
    L += ["PROFILE: " + PROFILE + ".",
          "COST BOOK: the tape's own bid/ask is paid; no pad, no swap, no commission; no slippage (ГРАНИЦА КОРПУСА: the clone is a perfect-broker model, T-155; no MT5 reconciliation, T-243).",
          "MONEY: the unit of the clone's A0 profile for the leg's quote currency; read ONLY as a difference or ratio between the two arms of the SAME leg, never between legs, never against a card or the live balance. "
          "TRADES = 2 x the positions of the cycles closed in the week. FLOOR = least capital that lives through the window by the piggy-bank machine at the leg's broker stop-out, hour-close granularity.",
          "THE ARMS: x1.0 = the family file as it is (the set of the static twin of T-556; the forward ledger T-589 holds only a p5..p95 BAND of weekly closed cycles of the 4-year twin, never a cycle list, so the shadow x1.0 is anchored to "
          "the live bots by the weekly counts of section 4b, not by equality with the forecast); x1.6 = grid_step of both sides = max(2, int(round(step x 1.6))), every other field held. The REALISED multiplier "
          "of each side is below.",
          "SUPERSEDED ROWS: a week row whose (plan, week, arm) has a `supersede` record in the ledger belongs to a plan that a later plan of the leg replaced (another deposit or family file); a reader of the ledger sums the week rows "
          "WITHOUT such a record. The ledger stays append-only.", ""]
    L.append("== 1. THE LEGS (the rule: enabled AND not on landing AND lever evidence AND a tape; SCORED = the five legs of predictions (37)-(38); 'exact forward-ledger twin' is False for an Alfa leg because the forward ledger forecasts it "
             "from the Robo twin of the pair)")
    for leg in sorted(plans):
        p = plans[leg]
        fl = {(f["arm"], f["side"]): f for f in p["fields"]}
        steps = "; ".join("%s %s -> %s (x%.2f)" % (s, fl[(ARM_TEST, s)]["old"], fl[(ARM_TEST, s)]["new"], fl[(ARM_TEST, s)]["mult"]) for s in ("buy", "sell") if (ARM_TEST, s) in fl)
        L.append("  %-16s %s %-7s %s origin %s, tape %s .. %s, %d ticks, seams %d, exact forward-ledger twin: %s; steps %s; deposit %s" % (
            leg, "SCORED" if p.get("scored") else "beside", p["pair"], "(%s)" % p["broker"], p["origin"], label_of_h(p["tape_first_h"]), label_of_h(p["tape_last_h"]), p["ticks"], p["seams"], p.get("exact_twin"), steps,
            ("the engine's own 10 000 (raw %s units%s)" % (quote_of(p["pair"]), "" if p.get("deposit_usd") is None else " = %.0f dollars" % p["deposit_usd"])) if p.get("deposit") is None
            else "%s%s" % (fmt_deposit(p["deposit"]), "" if p.get("deposit_usd") is None else " (= %.0f dollars)" % p["deposit_usd"])))
        g = p.get("gates") or {}
        if g:
            sm = {arm: gate_summary(gg) for arm, gg in g.items()}
            bound = any(v[0] for v in sm.values())
            L.append("      gate denials over the whole run: FREE-MARGIN gate x1.0 %d, x1.6 %d%s; other kinds (bot logic) x1.0 %s, x1.6 %s" % (
                sm.get(ARM_CTL, (0, {}))[0], sm.get(ARM_TEST, (0, {}))[0], "   <-- THE GATE BOUND: the deposit of the clone's account shaped these cycles (DEBT T-617: re-run `--retro --run --leg %s --deposit N`, 10 000 dollars = %s units of the quote currency)" % (leg, ascii_num(p.get("usd10k_units") if p.get("usd10k_units") is not None else usd_in_quote_units(p["pair"]), "%.0f", "?")) if bound else " (never bound: the deposit does not matter here)",
                json.dumps(sm.get(ARM_CTL, (0, {}))[1], sort_keys=True), json.dumps(sm.get(ARM_TEST, (0, {}))[1], sort_keys=True)))
    for r in rows:
        if r.get("kind") == "plan" and r["plan"] != plans.get(r["leg"], {}).get("plan") and r["leg"] in plans:
            L.append("  superseded plan %s (written %s, deposit %s): its week rows stay in the ledger and are not read" % (
                r["plan"], dt.datetime.fromtimestamp(r["written"]).strftime("%d.%m %H:%M"), "the engine's own" if r.get("deposit") is None else fmt_deposit(r["deposit"])))
    L.append("")
    L.append("== 2. THE WEEKS, PAIRED PER LEG (control x1.0 | arm x1.6 on the same ticks; complete weeks only; difference = arm minus control)")
    for leg in sorted(by_leg):
        p = plans.get(leg, {})
        L.append("%s (%s%s)" % (leg, p.get("pair", "?"), ", SCORED" if p.get("scored") else ""))
        L += week_table(leg, by_leg[leg], tape)
        pr = by_leg[leg]
        L.append("   weeks %d; arm against control, count of weeks lower / tied / higher: cycles %s, closed profit %s, trades %s, floor of the week %s, cycles opened in the week %s" % (
            len(pr), *(" / ".join(str(count3(pr, f)[k]) for k in ("lower", "tied", "higher")) for f in ("cycles", "closed", "trades", "floor_week", "opened"))))
        L.append("")
    L += hole_lines(rows) + [""]
    L.append("== 3. WHOLE WINDOW PER LEG (scripts/verdict_table.py; the ledger holds weekly rows, so the table summarises: closed profit, the end mark of the last week, the oldest open cycle)")
    for leg in sorted(by_leg):
        L += verdict_block(leg, by_leg[leg]) + [""]
    L.append("== 4. THE SEGMENTS (leave-one-leg-out and the tape-start share are inside the predictions below)")
    L += ["  " + x for x in segments(rows)] + [""]
    L += forward_lines(rows, forward or []) + [""]
    L.append("== 5. PREDICTIONS (36)-(39) of docs/tasks.yaml T-617 predict_1024shadow, scored by their own text")
    for n, text, verdict, det in score_predictions(rows):
        L.append("  (%d) %s -> %s" % (n, text, verdict))
        L += ["        " + d for d in det]
    L += ["", "== 6. TYPED CAVEATS",
          "  ГРАНИЦА КОРПУСА: one tape per feed and about seven weeks of it (EURCAD) or four (the others); Robo and Alfa are two observations of ONE price path, so pair-pooled counts are the honest ones, and the weekly differences are not independent.",
          "  ГРАНИЦА КОРПУСА: the clone is a perfect-broker model (T-155, T-243); a hang of 90 days or more cannot exist inside the weeks on disk, so (39) is the design's point and not a finding on hangs.",
          "  DEBT T-617: the shadow is STATIC (the route of the live bots) with the engine's own deposit 10 000 and no stop-out; the lab evidence on our tape is ADAPTIVE and the static x1.6 on our tape is not measured by the farm; "
          "the free-margin gate counts of each run are in the ledger plan/run records and must be read before a leg-week with a denial is trusted.",
          "  DEBT T-617: money units differ per leg (the quote currency); no pooled money figure across legs is claimed anywhere in this report.",
          "  DEBT T-617: the live bot is not flat at the start of the tape and the shadow is; the arms are compared with each other (exactly paired), the x1.0 arm with the live bot only through the weekly counts of section 4b.",
          "  NOT CHECKED (independent reader, docs/reports/T617_shadow_reader_recount.txt D5): the piggy-bank floors (floor_week, floor_cum) and the hourly marks of most weeks were not reproduced by a second implementation; do not quote a floor "
          "or an income-over-floor figure from this ledger before they are.", ""]
    L += cost_lines(rows) + [""]
    return "\n".join(L)


# ============================================================================== commands

def now_text() -> str:
    return dt.datetime.now().strftime("%d.%m.%Y %H:%M:%S")


def tape_info(state_dir: str) -> dict | None:
    """{first_h, last_h, ticks, files} of a bot's tape without loading it whole (the first file's first valid record, the last record of the newest file, the record counts); None when there is no tape."""
    import tape_files as TF
    fs = TF.files(state_dir)
    if not fs:
        return None
    rec, _tail = TF.read_file(fs[0])
    ms = rec["msc"][rec["msc"] > 0]
    last = TF.last_msc(state_dir)
    if not len(ms) or last is None:
        return None
    return {"first_h": float(ms.min()) / 3.6e6, "last_h": float(last) / 3.6e6, "ticks": int(TF.tick_count(state_dir)), "files": len(fs)}


def cmd_legs(legs: list | None = None, info=tape_info, log=print) -> int:
    legs = legs if legs is not None else leg_table()
    log("T-617 LEGS: the live bots of the manifest and the rule that picks the shadow legs")
    log("RULE (recomputed now, never a list): enabled in the manifest AND not on landing AND the pair has lever evidence (%s) AND a tape on disk" % ", ".join(EVIDENCE))
    log("SCORED SET of predictions (37)-(38): %s" % ", ".join(SCORED))
    n_act = 0
    for g in legs:
        if "error" in g:
            log("  %-18s ERROR %s" % (g.get("name"), g["error"]))
            continue
        n_act += 1 if g["active"] else 0
        steps = "; ".join("%s %s -> %s (x%.2f)" % (s, t["old"], t["new"], t["mult"]) for s, t in sorted(g["steps"].items()))
        head = "  %-18s %-5s %-7s %s%s" % (g["name"], g["broker"], g["pair"], "ACTIVE" if g["active"] else "no (%s)" % g["why_not"], "  SCORED" if g["active"] and g["scored"] else "")
        log(head)
        if g["active"]:
            ti = info(g["state_dir"])
            tape = "tape %s .. %s, %d ticks in %d files" % (label_of_h(ti["first_h"]), label_of_h(ti["last_h"]), ti["ticks"], ti["files"]) if ti else "tape unreadable"
            origin, weeks = leg_weeks(ti["first_h"], ti["last_h"]) if ti else (float("nan"), [])
            log("        x1.6 steps: %s; take held %s; family sha %s; %s; origin %s, complete weeks %d%s" % (
                steps, g["take"], sha256_file(g["family"])[:8], tape, label_of_h(origin) if weeks else "-", sum(1 for w in weeks if w["complete"]), "" if not ti else "; engine ~%.1f min both arms (retro)" % (
                    2 * ti["ticks"] * EST_US_PER_TICK / 6e7)))
    log("active legs: %d" % n_act)
    return 0


EST_US_PER_TICK = 4.0                  # microseconds a tick before the mini-run measures it (the design's estimate: 3 us, a deep grid more)


def lines_of_plan(sel: list, info=tape_info) -> list:
    L = []
    for g in sel:
        ti = info(g["state_dir"])
        origin, weeks = leg_weeks(ti["first_h"], ti["last_h"])
        L.append("  %-18s origin %s, %d complete weeks, %d ticks: ~%.1f engine minutes (two arms, one continuous run each)" % (
            g["name"], label_of_h(origin), sum(1 for w in weeks if w["complete"]), ti["ticks"], 2 * ti["ticks"] * EST_US_PER_TICK / 6e7))
    return L


def pick_legs(legs: list, only: str) -> list:
    """The ACTIVE legs, or the named ones (a name that is not an active leg is refused by name, never silently dropped)."""
    act = [g for g in legs if g.get("active")]
    want = [x.strip() for x in (only or "").split(",") if x.strip()]
    if not want:
        return act
    have = {g["name"]: g for g in act}
    missing = [w for w in want if w not in have]
    if missing:
        raise SystemExit("REFUSED: not an active leg: %s (active: %s)" % (", ".join(missing), ", ".join(sorted(have))))
    return [have[w] for w in want]


def cmd_mini(leg_name: str = "FAM_ROBO_EURCAD", week: str = "2026-10-12", ledger_path: str = LEDGER, report_path: str | None = MINI_REPORT, legs: list | None = None, loader=load_tape,
             runner=run_arm, ref_runner=reference_rows, prober=probe_first_add, gate=None, floor_fn=piggy_floor, now: float | None = None, log=print, core=None, command: str = "",
             deposit: float | None = None, dollar_default: bool = False) -> int:
    """THE JUDGED MINI-RUN: ONE leg, ONE week (flat start on the Monday), local.  Judged on: the core stamp; the patch FIRED (the distance of the first add in pips equals the arm's rounded step on both sides, in
    both arms); (36) the x1.0 arm equals the existing static twin (T556 path) cycle for cycle on the same ticks; the x1.6 arm DIFFERS; the cycles closed before the week end are the same in a longer run (no look-ahead).
    Writes a `mini` ledger row and the report; returns 0 when judged OK, 1 when a judgement fails, 5 when the heavy gate refuses."""
    now = time.time() if now is None else now
    legs = legs if legs is not None else leg_table()
    leg = next((g for g in legs if g.get("name") == leg_name), None)
    if leg is None:
        log("REFUSED: no such leg %r" % leg_name)
        return 2
    if not leg.get("active"):
        log("REFUSED: %s is not an active leg (%s)" % (leg_name, leg.get("why_not")))
        return 2
    if dollar_default:
        deposit, rule = resolve_deposit(leg, deposit, [r for r in FL.read_ledger(ledger_path) if r.get("kind") == "plan"])
        log("deposit of %s: %s (%s)" % (leg_name, "the engine's own 10 000" if deposit is None else fmt_deposit(deposit), rule))
    leg = with_deposit(leg, deposit)
    rep = (gate or gate_report)()
    log(gate_text(rep))
    if not gate_ok(rep):
        return 5
    w0 = h_of_label(week)
    if FL.monday_of(w0 * 3600.0) != w0 * 3600.0:
        log("REFUSED: %s is not a Monday" % week)
        return 2
    w1 = w0 + WEEK_H
    t0 = time.time()
    df, seam = loader(leg["state_dir"])
    first_h, last_h = tape_span(df)
    if not (first_h <= w0 + LATE_START_H and last_h >= w0 + COMPLETE_H):
        log("REFUSED: the week %s is not whole on the tape (%s .. %s)" % (week, label_of_h(first_h), label_of_h(last_h)))
        return 2
    wk = slice_ticks(df, w0, w1)
    stop_out = stop_out_of(leg["broker"])
    cfg_c, tab_c = patched_cfg(leg["cfg"], 1.0)
    cfg_t, tab_t = patched_cfg(leg["cfg"], K_OF[ARM_TEST])
    ref = ref_runner(wk, leg["cfg"])
    run_c, run_t = runner(wk, cfg_c), runner(wk, cfg_t)
    same, where = T6.rows_identical(ref, run_c["rows"])
    differs = not T6.rows_identical(run_c["rows"], run_t["rows"])[0]
    pc, pt = prober(wk, cfg_c), prober(wk, cfg_t)
    fired, prob_lines = True, []
    for side in ("buy", "sell"):
        for arm, tab, pr in ((ARM_CTL, tab_c, pc), (ARM_TEST, tab_t, pt)):
            want, got = tab[side]["new"], (pr.get(side) or {}).get("pips")
            ok = probe_ok(got, want, tab[side]["old"])
            fired = fired and ok
            prob_lines.append("   %-4s arm %-4s: first add at %s pips (median of %s prefixes, range %s..%s), the arm's step is %s%s" % (
                side, arm, ascii_num(got, "%.2f", "NOT SEEN"), (pr.get(side) or {}).get("n", 0), ascii_num((pr.get(side) or {}).get("lo"), "%.2f"), ascii_num((pr.get(side) or {}).get("hi"), "%.2f"), want,
                "" if ok else "   <-- MISMATCH"))
    longer = slice_ticks(df, w0, w1 + WEEK_H) if last_h >= w1 + COMPLETE_H else None
    prefix = None
    if longer is not None:
        run_long = runner(longer, cfg_c)
        prefix = identity_check(ref, run_c["rows"], run_long["rows"], w1)
    legd = {ARM_CTL: leg_of_run(run_c), ARM_TEST: leg_of_run(run_t)}
    rows = {ARM_CTL: week_row(run_c, legd[ARM_CTL], w0, w0, w1, stop_out, floor_fn), ARM_TEST: week_row(run_t, legd[ARM_TEST], w0, w0, w1, stop_out, floor_fn)}
    core = core or _core8()
    core_ok = core == CORE_EXPECT
    ticks = len(wk)
    sec = {"ref": None, "x1.0": run_c["seconds"], "x1.6": run_t["seconds"]}
    us = 1e6 * (run_c["seconds"] + run_t["seconds"]) / max(1, 2 * ticks)
    judged = [("core stamp %s equals the lab stamp %s" % (core, CORE_EXPECT), core_ok),
              ("the patch fired: the first add of every side sits at the arm's step in both arms", fired),
              ("(36) the x1.0 arm (curves on) equals T556.run_fast_ticks (curves off, the same engine) cycle for cycle (%d vs %d cycles)" % (len(ref), len(run_c["rows"])), same),
              ("the x1.6 arm differs from the x1.0 arm (%d vs %d cycles)" % (len(run_t["rows"]), len(run_c["rows"])), differs),
              ("both arms traded (cycles > 0)", len(run_c["rows"]) > 0 and len(run_t["rows"]) > 0)]
    if prefix is not None:
        judged.append(("no look-ahead: the cycles closed before the week end are the same in a run of two weeks (%d cycles)" % prefix["prefix_n"], prefix["prefix_identical"]))
    ok_all = all(v for _t, v in judged)
    ctl, arm = rows[ARM_CTL], rows[ARM_TEST]
    # the forward ledger's view of the same bot-week: the frozen band and the live bot's count (context, not a judgement: the live bot is not flat at the start of the week)
    fwd = [r for r in FL.read_ledger(FORWARD_LEDGER) if r.get("bot") == leg_name and r.get("week") == week]
    fp = next((r for r in fwd if r["kind"] == "pred"), None)
    fo = next((r for r in fwd if r["kind"] == "obs" and r.get("scored")), None)
    L = ["T-617 MINI-RUN: %s, WEEK %s, FLAT START ON THE MONDAY (the judged mini-run: one leg, one week, local)" % (leg_name, week),
         "%s: written %s (by date) by `%s`; tape %s (%d ticks in the week, %d in all, seams %d), the family file %s sha256 %s; core %s; local, one process, one core, engine seconds measured below. Predictions (36)-(39): "
         "docs/tasks.yaml T-617 predict_1024shadow." % (PROV, now_text(), command or "python -X utf8 scripts/t617_shadow_twin.py --mini", leg["state_dir"], ticks, len(df), seam["seams"], os.path.basename(leg["family"]), sha256_file(leg["family"])[:12], core), "",
         "STEPS (integer pips): " + "; ".join("%s %s -> %s (x%.2f realised)" % (s, tab_t[s]["old"], tab_t[s]["new"], tab_t[s]["mult"]) for s in sorted(tab_t)) + "; take held " + str(leg["take"]),
         "THE PATCH FIRED (gap in pips between the first two positions of a side, read from the open book on growing prefixes of the week: the step plus the difference of two spreads, so the bar is the step within %.1f pips "
         "and nearer to the new step than to the old one):" % PROBE_TOL_PIPS] + prob_lines + [
         "", "ARMS ON THE SAME %d TICKS (money in the clone's unit; difference = arm minus control)" % ticks,
         "  %-5s cycles closed %4d | closed profit %10s | end mark %10s | trades %5d | opened %4d | oldest open %s d at the last tick | floor of the week %s" % (
             ARM_CTL, ctl["cycles"], ascii_num(ctl["closed"]), ascii_num(ctl["mark_end"]), ctl["trades"], ctl["opened"], ascii_num(age_at_last_tick(dict(ctl, plan="m", week=week), {("m", week): tape_week_facts_of(df, w0, w1)})[0], "%.2f"), ascii_num(ctl["floor_week"], "%.0f")),
         "  %-5s cycles closed %4d | closed profit %10s | end mark %10s | trades %5d | opened %4d | oldest open %s d at the last tick | floor of the week %s" % (
             ARM_TEST, arm["cycles"], ascii_num(arm["closed"]), ascii_num(arm["mark_end"]), arm["trades"], arm["opened"], ascii_num(age_at_last_tick(dict(arm, plan="m", week=week), {("m", week): tape_week_facts_of(df, w0, w1)})[0], "%.2f"), ascii_num(arm["floor_week"], "%.0f")),
         "  the longest hole between two ticks in this week: %s" % hole_text(tape_week_facts_of(df, w0, w1)),
         "  difference: cycles %+d, closed profit %s, end mark %s, trades %+d (ratio %s)" % (arm["cycles"] - ctl["cycles"], ascii_num(arm["closed"] - ctl["closed"], "%+.1f"), ascii_num(arm["mark_end"] - ctl["mark_end"], "%+.1f"),
                                                                                       arm["trades"] - ctl["trades"], ascii_num(ratio(arm["trades"], ctl["trades"]), "%.3f")),
         "  gate denials (whole run): FREE-MARGIN gate x1.0 %d, x1.6 %d%s; other kinds (bot logic) x1.0 %s, x1.6 %s" % (
             gate_summary(run_c["gates"])[0], gate_summary(run_t["gates"])[0], "   <-- THE GATE BOUND (DEBT T-617: re-run with --deposit)" if gate_summary(run_c["gates"])[0] or gate_summary(run_t["gates"])[0] else " (never bound)",
             json.dumps(gate_summary(run_c["gates"])[1], sort_keys=True), json.dumps(gate_summary(run_t["gates"])[1], sort_keys=True)),
         "  the forward ledger T-589 for this bot-week: " + ("band of closed cycles %s..%s (frozen before the week)" % (fp["cycles_p5"], fp["cycles_p95"]) if fp else "no forecast row") + "; " +
         ("the live bot closed %d cycles (the live bot did not start the week flat); the x1.0 shadow %d %s" % (fo["cycles"], ctl["cycles"], "- inside the band" if fp and fp["cycles_p5"] <= ctl["cycles"] <= fp["cycles_p95"] else "")
          if fo else "no scored observation"), "",
         "COST: %d ticks a week-slice; engine seconds x1.0 %.1f, x1.6 %.1f (curves on); %.2f microseconds a tick; so ONE leg-week of both arms costs %.2f engine minutes, the weekly prefix re-run of week n costs n times that, "
         "peak memory of this process %.2f GB (the cap is %.0f GB)" % (ticks, sec["x1.0"], sec["x1.6"], us, (sec["x1.0"] + sec["x1.6"]) / 60.0, peak_rss_gb(), MEM_CAP_GB), "", "JUDGED:"]
    L += ["  [%s] %s" % ("OK" if v else "FAIL", t) for t, v in judged]
    L += ["MINI-RUN %s (wall %.0f s)" % ("JUDGED OK" if ok_all else "FAILED", time.time() - t0)]
    log("\n".join(L))
    row = {"kind": "mini", "plan": plan_id(leg_name, sha256_file(leg["family"]), deposit), "leg": leg_name, "week": week, "identical": bool(same), "first_diff": where, "n_ref": len(ref), "n_arm": len(run_c["rows"]),
           "n_test": len(run_t["rows"]), "fired": bool(fired), "differs": bool(differs), "core": core, "core_ok": core_ok, "prefix_identical": None if prefix is None else bool(prefix["prefix_identical"]),
           "judged_ok": bool(ok_all), "us_per_tick": us, "secs": sec["x1.0"] + sec["x1.6"], "ticks": ticks, "peak_gb": peak_rss_gb(), "written": now}
    append_rows([row], ledger_path)
    if report_path:
        with io.open(report_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(L) + "\n")
    return 0 if ok_all else 1


def _core8() -> str:
    try:
        from python_bridge import provenance
        return provenance.core_sha256()[:8]
    except Exception:                                      # noqa: BLE001
        return "?"


def have_all_weeks(rows: list, plan: str, weeks: list) -> bool:
    got = {(r["week"], r["arm"]) for r in rows if r.get("kind") == "week" and r.get("plan") == plan}
    return all((w["label"], a) in got for w in weeks for a, _ in ARMS)


def cmd_retro(run: bool = False, only: str = "", ledger_path: str = LEDGER, report_path: str = REPORT, legs: list | None = None, loader=load_tape, runner=run_arm, ref_runner=reference_rows,
              gate=None, floor_fn=piggy_floor, info=tape_info, now: float | None = None, log=print, command: str = "", twin_of=exact_twin_of, deposit: float | None = None,
              dollar_default: bool = False) -> int:
    """The retrospective: every ACTIVE leg (or the named ones), ONE LEG AT A TIME: both arms over the weeks of tape on disk, the identity record of the first week, the rows into the ledger, and at the end the report.
    Without `run` it prints the plan and the estimated engine time and computes nothing.  A leg whose weeks are all in the ledger is skipped (resume); a leg whose x1.0 arm does not equal the existing static twin
    writes only its identity record and no week row (the decision of predict_1024shadow: fix before any number is used)."""
    legs = legs if legs is not None else leg_table()
    sel = pick_legs(legs, only)
    if not run:
        log("T-617 RETRO PLAN (nothing computed; add --run):")
        for ln in lines_of_plan(sel, info):
            log(ln)
        return 0
    rep = (gate or gate_report)()
    log(gate_text(rep))
    if not gate_ok(rep):
        return 5
    now = time.time() if now is None else now
    rc = 0
    for g in sel:
        dep, rule = deposit, None
        if dollar_default:
            dep, rule = resolve_deposit(g, deposit, [r for r in FL.read_ledger(ledger_path) if r.get("kind") == "plan"])
            log("deposit of %s: %s (%s)%s" % (g["name"], "the engine's own 10 000 raw %s units" % quote_of(g["pair"]) if dep is None else fmt_deposit(dep), rule,
                                              "   WARNING: raw units of a non-dollar quote currency, frozen by an earlier plan" if dep is None and quote_of(g["pair"]) != "USD" else ""))
        g = with_deposit(g, dep)
        ti = info(g["state_dir"])
        origin, weeks = leg_weeks(ti["first_h"], ti["last_h"])
        weeks = [w for w in weeks if w["complete"]]
        sha = sha256_file(g["family"])
        pid = plan_id(g["name"], sha, dep)
        if not weeks:
            log("%s: no complete week on the tape, skipped" % g["name"])
            continue
        if have_all_weeks(FL.read_ledger(ledger_path), pid, weeks):
            log("%s: all %d weeks are in the ledger for plan %s, skipped" % (g["name"], len(weeks), pid))
            continue
        df, seam = loader(g["state_dir"])
        f_h, l_h = tape_span(df)
        stop_out = stop_out_of(g["broker"])
        plan = plan_row(g, origin, f_h, l_h, len(df), seam, now, True, stop_out, twin_of(g["name"]), dep, rule)
        res = compute_leg(g, df, origin, weeks, runner, ref_runner, floor_fn, plan, now, True, stop_out, True, log)
        ident = res["identity"]
        plan["gates"] = res["gates"]
        plan["engine_seconds"] = res["secs"]
        ok = ident["identical"] and ident["prefix_identical"]
        out = [plan, ident] + (res["rows"] if ok else [])
        wr = append_rows(out, ledger_path)
        append_rows(res["tape"], ledger_path)
        log("%s: plan %s, identity %s, %d week rows, ledger +%d (same %d, conflicts %d), peak %.2f GB" % (
            g["name"], pid, "OK" if ok else "FAILED (no week rows written)", len(res["rows"]), wr["written"], wr["same"], len(wr["conflicts"]), peak_rss_gb()))
        for k, d in wr["conflicts"]:
            log("   CONFLICT with the ledger row %s: %s" % (k, d))
            rc = max(rc, 3)
        if not ok:
            rc = max(rc, 4)
        del df, res
        if peak_rss_gb() > MEM_CAP_GB:
            log("STOP: the process peak %.1f GB passed the cap of %.0f GB; the remaining legs are for the next call (resume)" % (peak_rss_gb(), MEM_CAP_GB))
            rc = max(rc, 6)
            break
    marks = append_rows(supersede_rows(FL.read_ledger(ledger_path), now), ledger_path)
    if marks["written"]:
        log("supersede: %d week rows of replaced plans marked in the ledger" % marks["written"])
    text = render_report(FL.read_ledger(ledger_path), now_text(), command or "python -X utf8 scripts/t617_shadow_twin.py --retro --run", gate_text(rep), forward=FL.read_ledger(FORWARD_LEDGER))
    with io.open(report_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    log("report: %s" % report_path)
    return rc


def live_cycles(state_dir: str, label: str, reader=None):
    """The live bot's closed cycles of the forward ledger's week `label` from its heartbeat counter (forward_ledger.observe on the bot's alerts.log, the same window the forward ledger scores): {cycles, heartbeats}, or None
    when the log holds fewer than the forward ledger's minimum of heartbeats for that week."""
    reader = reader or FL.heartbeats_of
    t0 = FL.week_epoch(label)
    obs = FL.observe(reader({"state_dir": state_dir}, t0 - 1), t0, t0 + FL.WEEK_S)
    return None if obs is None else {"cycles": int(obs["cycles"]), "heartbeats": int(obs["heartbeats"])}


def forward_band(name: str, label: str, forward: list):
    """(p5, p95) of the weekly closed cycles the forward ledger froze for the bot and the week, or None."""
    for r in forward:
        if r.get("kind") == "pred" and r.get("bot") == name and r.get("week") == label:
            return r["cycles_p5"], r["cycles_p95"]
    return None


def compare_line(name: str, label: str, ctl_cycles: int, arm_cycles: int, live: dict | None, band) -> str:
    """The ONE line of the weekly printout that anchors the shadow to the live bot: the live bot's closed cycles of the week (heartbeat counter), the shadow's x1.0 and x1.6 counts, the forward ledger's frozen band."""
    return "%s week %s: closed cycles - live bot %s (heartbeat counter, the forward ledger's week; it did not start the week flat), shadow x1.0 %d, shadow x1.6 %d; forward-ledger band %s%s" % (
        name, label, "-" if live is None else "%d" % live["cycles"], ctl_cycles, arm_cycles, "-" if band is None else "%d..%d (p5..p95 of the 4-year twin)" % band,
        "" if band is None else ("; shadow x1.0 INSIDE the band" if band[0] <= ctl_cycles <= band[1] else "; shadow x1.0 OUTSIDE the band"))


def cmd_week(label: str, run: bool = False, ledger_path: str = LEDGER, legs: list | None = None, loader=load_tape, runner=run_arm, ref_runner=reference_rows, gate=None, floor_fn=piggy_floor,
             now: float | None = None, log=print, only: str = "", live_reader=None, forward_path: str | None = None) -> int:
    """ONE finished week for every ACTIVE leg that has a plan in the ledger for its CURRENT family file (the latest plan of the leg, with the deposit it was made with): both arms re-run from the plan's origin up to the week end (the prefix of the retro's run), the row of
    the week appended, and every earlier week recomputed and compared with the ledger (a difference is a CONFLICT: the tape or the code moved).  A leg with no plan, a changed family file, a tape that no longer
    reaches the origin, or a week that is not complete is named and skipped."""
    w0 = h_of_label(label)
    if FL.monday_of(w0 * 3600.0) != w0 * 3600.0:
        log("REFUSED: %s is not a Monday" % label)
        return 2
    legs = legs if legs is not None else leg_table()
    sel = pick_legs(legs, only)
    plans = [r for r in FL.read_ledger(ledger_path) if r.get("kind") == "plan"]
    todo, rc = [], 0
    for g in sel:
        sha = sha256_file(g["family"])
        mine = [r for r in plans if r["leg"] == g["name"] and r["family_sha"] == sha]
        if not mine:
            log("%s: no plan for the current family file (%s): run --retro --run --leg %s first" % (g["name"], plan_id(g["name"], sha), g["name"]))
            rc = max(rc, 4)
        else:
            plan = mine[0]
            for r in mine:
                if r["written"] > plan["written"]:
                    plan = r
            todo.append((with_deposit(g, plan.get("deposit")), plan))
    if not run:
        log("T-617 WEEK %s PLAN (nothing computed; add --run): legs %s" % (label, ", ".join(g["name"] for g, _p in todo) or "none"))
        return rc
    rep = (gate or gate_report)()
    log(gate_text(rep))
    if not gate_ok(rep):
        return 5
    now = time.time() if now is None else now
    for g, plan in todo:
        df, seam = loader(g["state_dir"])
        f_h, l_h = tape_span(df)
        origin = plan["origin_h"]
        if f_h > origin + LATE_START_H:
            log("%s: the tape starts %s, after the plan's origin %s (retention?): re-plan needed, skipped" % (g["name"], label_of_h(f_h), plan["origin"]))
            rc = max(rc, 4)
            continue
        if l_h < w0 + COMPLETE_H:
            log("%s: the week %s is not complete on the tape (ends %s), skipped" % (g["name"], label, label_of_h(l_h)))
            rc = max(rc, 4)
            continue
        weeks, w = [], origin
        while w <= w0:
            weeks.append({"w0": w, "w1": w + WEEK_H, "label": label_of_h(w), "complete": True})
            w += WEEK_H
        if not weeks or weeks[-1]["label"] != label:
            log("%s: the week %s is before the plan's origin %s, skipped" % (g["name"], label, plan["origin"]))
            continue
        res = compute_leg(g, df, origin, weeks, runner, ref_runner, floor_fn, plan, now, False, stop_out_of(g["broker"]), False, log, floors_for={label})
        wr = append_rows(res["rows"], ledger_path)
        append_rows(res["tape"], ledger_path)
        log("%s: week %s: ledger +%d (earlier weeks recomputed and equal: %d), conflicts %d" % (g["name"], label, wr["written"], wr["same"], len(wr["conflicts"])))
        for k, d in wr["conflicts"]:
            log("   CONFLICT (drift) with the ledger row %s: %s" % (k, d))
            rc = max(rc, 3)
        mine = {r["arm"]: r for r in res["rows"] if r["week"] == label}
        tp = {(plan["plan"], label): next(t for t in res["tape"] if t["week"] == label)}
        for arm in (ARM_CTL, ARM_TEST):
            log("   %s %-4s: cycles closed %3d, closed profit %s, trades %d, oldest open cycle %s days at the last tick, longest tick hole %s" % (
                g["name"], arm, mine[arm]["cycles"], ascii_num(mine[arm]["closed"]), mine[arm]["trades"], age_text(mine[arm], tp), hole_text(tp[(plan["plan"], label)])))
        live = live_cycles(g["state_dir"], label, live_reader)
        band = forward_band(g["name"], label, FL.read_ledger(forward_path or FORWARD_LEDGER))
        log("   " + compare_line(g["name"], label, mine[ARM_CTL]["cycles"], mine[ARM_TEST]["cycles"], live, band))
        if live is not None:
            append_rows([{"kind": "live", "leg": g["name"], "week": label, "cycles": live["cycles"], "heartbeats": live["heartbeats"], "band_p5": None if band is None else band[0],
                          "band_p95": None if band is None else band[1], "source": "heartbeat counter of the bot's alerts.log, forward_ledger.observe, the forward ledger's week window", "written": now}], ledger_path)
        del df, res
    return rc


def cmd_supersede(ledger_path: str = LEDGER, now: float | None = None, log=print) -> int:
    """Mark in the ledger, by appended `supersede` records, every week row of a plan that a later plan of its leg replaced (nothing is rewritten)."""
    now = time.time() if now is None else now
    res = append_rows(supersede_rows(FL.read_ledger(ledger_path), now), ledger_path)
    log("supersede: %d records written (%d already there)" % (res["written"], res["same"]))
    return 0


def cmd_backfill(ledger_path: str = LEDGER, legs: list | None = None, loader=load_tape, live_reader=None, forward_path: str | None = None, now: float | None = None, log=print, only: str = "") -> int:
    """No engine: for every ACTIVE leg with a plan for its current family file, the `tape` rows (ticks, first and last tick, the longest hole) and the `live` rows (the live bot's closed cycles from its heartbeat counter) of
    every complete week from the plan's origin to the end of the tape.  Rows already in the ledger are left as they are."""
    now = time.time() if now is None else now
    legs = legs if legs is not None else leg_table()
    plans = [r for r in FL.read_ledger(ledger_path) if r.get("kind") == "plan"]
    forward = FL.read_ledger(forward_path or FORWARD_LEDGER)
    rc = 0
    for g in pick_legs(legs, only):
        sha = sha256_file(g["family"])
        mine = [r for r in plans if r["leg"] == g["name"] and r["family_sha"] == sha]
        if not mine:
            log("%s: no plan for the current family file, skipped" % g["name"])
            rc = max(rc, 4)
            continue
        plan = mine[0]
        for r in mine:
            if r["written"] > plan["written"]:
                plan = r
        df, _seam = loader(g["state_dir"])
        wks = [w for w in weeks_from(plan["origin_h"], tape_span(df)[1]) if w["complete"]]
        th = times_h(df)
        tr = append_rows(tape_rows_of(th, wks, plan["plan"], g["name"], now), ledger_path)
        n_live = 0
        for w in wks:
            live = live_cycles(g["state_dir"], w["label"], live_reader)
            if live is None:
                continue
            band = forward_band(g["name"], w["label"], forward)
            n_live += append_rows([{"kind": "live", "leg": g["name"], "week": w["label"], "cycles": live["cycles"], "heartbeats": live["heartbeats"], "band_p5": None if band is None else band[0],
                                    "band_p95": None if band is None else band[1], "source": "heartbeat counter of the bot's alerts.log, forward_ledger.observe, the forward ledger's week window", "written": now}], ledger_path)["written"]
        log("%s: %d weeks; tape rows +%d (same %d); live rows +%d" % (g["name"], len(wks), tr["written"], tr["same"], n_live))
        del df
    return rc


def cmd_score(ledger_path: str = LEDGER, write: str | None = SCORE_REPORT, log=print, command: str = "") -> int:
    rows = FL.read_ledger(ledger_path)
    L = ["T-617 PREDICTIONS (36)-(39) of docs/tasks.yaml T-617 predict_1024shadow, HIT / MISS by their own text",
         "%s: written %s (by date) by `%s` from docs/data/shadow_ledger.jsonl (%d rows); no engine was called. A prediction whose rows are not all there is PENDING or NOT SCORABLE, never a MISS." % (
             PROV, now_text(), command or "python -X utf8 scripts/t617_shadow_twin.py --score", len(rows)), ""]
    for n, text, verdict, det in score_predictions(rows):
        L.append("(%d) %s -> %s" % (n, text, verdict))
        L += ["      " + d for d in det]
    L += ["", "SEGMENTS"] + ["  " + x for x in segments(rows)]
    text = "\n".join(L) + "\n"
    log(text)
    if write:
        with io.open(write, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return 0


def cmd_report(ledger_path: str = LEDGER, report_path: str | None = REPORT, log=print, command: str = "") -> int:
    """Render the retrospective report again from the ledger alone (no engine, no tape): the same text the end of --retro --run writes."""
    text = render_report(FL.read_ledger(ledger_path), now_text(), command or "python -X utf8 scripts/t617_shadow_twin.py --report", forward=FL.read_ledger(FORWARD_LEDGER))
    if report_path:
        with io.open(report_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    log("report: %s (%d lines)" % (report_path, text.count("\n")))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--legs", action="store_true")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--retro", action="store_true")
    ap.add_argument("--week", metavar="MONDAY")
    ap.add_argument("--run", action="store_true", help="with --retro / --week: compute (without it the plan is printed and nothing is computed)")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--report", action="store_true", help="render docs/reports/T617_shadow_retro.txt again from the ledger (no engine)")
    ap.add_argument("--supersede", action="store_true", help="append `supersede` records for the week rows of plans that a later plan of the leg replaced (no engine)")
    ap.add_argument("--backfill", action="store_true", help="append the `tape` rows (longest tick hole, first and last tick of each week) and the `live` rows (the live bots' weekly closed cycles) for the weeks of the plans (no engine)")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--leg", default="", help="a comma-separated list of leg names (manifest names)")
    ap.add_argument("--mini-week", default="2026-10-12")
    ap.add_argument("--deposit", type=float, default=None, help="an explicit deposit in the leg's quote units for the free-margin gate of the clone (default: the engine's own 10 000 of profile A0, the twin of T-556); part of the plan identity; "
                    "--week uses the deposit of the leg's latest plan by itself")
    ap.add_argument("--self-test", action="store_true")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    command = "python -X utf8 scripts/t617_shadow_twin.py " + " ".join(sys.argv[1:] if argv is None else argv)
    if a.self_test:
        return self_test()
    if a.legs:
        return cmd_legs()
    dep = a.deposit
    if a.supersede:
        return cmd_supersede()
    if a.backfill:
        return cmd_backfill(only=a.leg)
    if a.mini:
        return cmd_mini(a.leg.split(",")[0] or "FAM_ROBO_EURCAD", a.mini_week, command=command, deposit=dep, dollar_default=True)
    if a.retro:
        return cmd_retro(a.run, a.leg, command=command, deposit=dep, dollar_default=True)
    if a.week:
        return cmd_week(a.week, a.run, only=a.leg)
    if a.score:
        return cmd_score(write=None if a.no_write else SCORE_REPORT, command=command)
    if a.report:
        return cmd_report(report_path=None if a.no_write else REPORT, command=command)
    build_parser().print_help()
    return 0


# ============================================================================== the self-test: no engine, no process, no live file, no repository path

def _fake_cfg(sym="EURCAD", buy=4, sell=30, landing=False, login=67204755, base_step=None) -> dict:
    c = {"symbol": sym, "login": login, "state_dir": "X:/nowhere/%s" % sym, "settings": {}, "leverage": 500, "margin_hedged": 50000.0, "magic": 1, "expected_spec": {},
         "settings_buy": {"take_proffit": 25, "open_first_order": not landing}, "settings_sell": {"take_proffit": 5, "open_first_order": not landing}}
    if base_step is not None:
        c["settings"] = {STEP_FIELD: base_step}
    else:
        c["settings_buy"][STEP_FIELD], c["settings_sell"][STEP_FIELD] = buy, sell
    return c


def _stub_df(first_h: float, last_h: float, minutes: float = 30.0):
    """A tape of ticks every `minutes` from first_h to last_h on Monday..Friday only (no ticks on Saturday and Sunday), time in nanoseconds like the real frame."""
    import pandas as pd
    hs = np.arange(first_h, last_h, minutes / 60.0)
    wd = (np.floor(hs / 24.0).astype("int64") + 3) % 7
    hs = hs[wd < 5]
    t = np.rint(hs * 3600.0).astype("int64").astype("datetime64[s]").astype("datetime64[ns]")
    price = 1.3 + 0.0001 * np.arange(len(hs))
    return pd.DataFrame({"time": t, "bid": price, "ask": price + 0.0001})


def _stub_runner(df, cfg_arm: dict, bump: float = 0.0) -> dict:
    """The stand-in engine: a cycle every 3 x step ticks (a wider step trades less), deterministic profits, one cycle left open, hourly curves with None on hours without ticks."""
    th = times_h(df)
    n = len(df)
    step = effective_side(cfg_arm, "buy")[STEP_FIELD]
    m = max(2, 3 * step)
    rows, j = [], 0
    while (j + 1) * m <= n:
        rows.append({"side": "L" if j % 2 == 0 else "S", "t_open": float(th[j * m]), "t_close": float(th[(j + 1) * m - 1]), "levels": 1 + (j % 3), "closed": True,
                     "profit": float(step) * (1 + (j % 3)) * (0.5 if j % 7 == 0 else 1.0) - (3.0 if j % 5 == 0 else 0.0) + bump, "reason": "tp"})
        j += 1
    if j * m < n:                                             # a cycle that has started and not finished (none when the tape ends exactly on a cycle boundary)
        rows.append({"side": "L", "t_open": float(th[j * m]), "t_close": float("nan"), "levels": 2, "closed": False, "profit": -1.0, "reason": "None"})
    live = set(np.floor(th).astype("int64").tolist())
    hrs = list(range(int(math.floor(th[0])), int(math.floor(th[-1])) + 1))
    z = lambda f: [None if h not in live else f(h) for h in hrs]            # noqa: E731
    curves = {"long": {"hour_epoch": [h * 3600 for h in hrs], "floating_close": z(lambda h: -0.25 * step * (1 + h % 3)), "floating_min": z(lambda h: -0.5 * step), "margin_close": z(lambda h: 10.0)},
              "short": {"hour_epoch": [h * 3600 for h in hrs], "floating_close": z(lambda h: 0.0), "floating_min": z(lambda h: 0.0), "margin_close": z(lambda h: 0.0)}}
    return {"rows": rows, "curves": curves, "gates": {"short": {}, "long": {}}, "book": {"L": [], "S": []}, "ticks": n, "seconds": 0.01, "t_first": float(th[0]), "t_last": float(th[-1])}


def _stub_ref(df, cfg: dict) -> list:
    return _stub_runner(df, cfg)["rows"]


def _wk(leg="FAM_ROBO_EURCAD", week="2026-10-12", arm="x1.0", pair="EURCAD", **kw) -> dict:
    r = {"kind": "week", "plan": "%s@abc" % leg, "leg": leg, "pair": pair, "broker": "robo", "arm": arm, "k": 1.0, "week": week, "complete": True, "ticks": 1000, "cycles": 10, "closed": 100.0, "mark_end": -50.0,
         "d_mark": -5.0, "income": 95.0, "trades": 100, "opened": 10, "deep_closed": 0, "max_levels_closed": 3, "open_cycles": 1, "oldest_open_d": 2.0, "longest_closed_d": 1.0, "floor_week": 500.0, "floor_cum": 600.0}
    r.update(kw)
    return r


def _t_steps(check, near) -> None:
    got = {v: scaled_step(v, 1.6) for v in (4, 30, 34, 46, 38, 50, 8, 28, 1, 2, 13, 41, 14)}
    check(got == {4: 6, 30: 48, 34: 54, 46: 74, 38: 61, 50: 80, 8: 13, 28: 45, 1: 2, 2: 3, 13: 21, 41: 66, 14: 22}, "scaled_step is the lever of T-613 (max(2, int(round(v x 1.6)))): %s" % got)
    check(scaled_step(1, 1.0) == 2 and scaled_step(0, 1.6) == 2, "the step floor is 2 pips")
    check(K_OF == {"x1.0": 1.0, "x1.6": 1.6} and ARMS[0][0] == ARM_CTL and ARMS[1][0] == ARM_TEST and STEP_FIELD == "grid_step", "arms and field")
    cfg = _fake_cfg(buy=4, sell=30)
    c16, tab = patched_cfg(cfg, 1.6)
    check(c16["settings_buy"][STEP_FIELD] == 6 and c16["settings_sell"][STEP_FIELD] == 48, "the x1.6 copy holds 6 and 48")
    check(cfg["settings_buy"][STEP_FIELD] == 4 and cfg["settings_sell"][STEP_FIELD] == 30, "the family dict itself is never touched")
    check(tab["buy"]["old"] == 4 and tab["buy"]["new"] == 6 and near(tab["buy"]["mult"], 1.5) and near(tab["sell"]["mult"], 1.6) and tab["sell"]["field"] == STEP_FIELD, "the realised multipliers x1.50 and x1.60: %s" % tab)
    check(c16["settings_buy"]["take_proffit"] == 25 and c16["settings_sell"]["take_proffit"] == 5 and c16["settings_buy"]["open_first_order"] is True, "every other field is held (take, flags)")
    c10, tab10 = patched_cfg(cfg, 1.0)
    check(c10 == cfg and c10 is not cfg and c10["settings_buy"] is not cfg["settings_buy"] and tab10["buy"]["new"] == 4 and near(tab10["sell"]["mult"], 1.0), "k = 1.0 is the identity on a deep copy")
    cb = _fake_cfg(base_step=34)
    cbp, tb = patched_cfg(cb, 1.6)
    check(cbp["settings_buy"][STEP_FIELD] == 54 and cbp["settings_sell"][STEP_FIELD] == 54 and cbp["settings"][STEP_FIELD] == 34, "a step in the symmetric base is overridden on both side blocks, the base kept: %s" % cbp)
    check(effective_side(cbp, "buy")[STEP_FIELD] == 54 and effective_side(cb, "sell")[STEP_FIELD] == 34, "effective_side: the side block overrides the base")
    check(step_table({"settings_buy": {}, "settings_sell": {STEP_FIELD: 9}}, 1.6).keys() == {"sell"}, "a side without a step is left out")
    check(pair_of({"symbol": "EURCADrfd"}) == "EURCAD" and pair_of({}) == "" and pair_of({"symbol": "eurcad"}) == "EURCAD", "the pair of an Alfa symbol, upper case")
    check(step_table({"settings_buy": {STEP_FIELD: 1}, "settings_sell": {STEP_FIELD: 30}}, 1.0)["buy"]["new"] == 1 and step_table({"settings_buy": {STEP_FIELD: 1}}, 1.6)["buy"]["new"] == 2,
          "step_table: the control keeps a step of 1 (the floor of 2 is the lever's, not the control's)")
    cb1, _tb1 = patched_cfg(cb, 1.0)
    check(cb1 == cb and STEP_FIELD not in cb1["settings_buy"] and cb1["settings"][STEP_FIELD] == 34, "patched_cfg at 1.0 writes no step into the side blocks of a family whose step lives in the base: %s" % cb1)


def _t_legs(check, near) -> None:
    cfgs = {"C:/x/live_family_robo_eurcad.json": _fake_cfg("EURCAD"), "C:/x/live_family_alfa_audcad.json": _fake_cfg("AUDCADrfd", landing=True, login=2000125748),
            "C:/x/live_family_robo_eurusd.json": _fake_cfg("EURUSD"), "C:/x/live_family_robo_usdjpy.json": _fake_cfg("USDJPY"), "C:/x/live_family_robo_gbpcad.json": _fake_cfg("GBPCAD"),
            "C:/x/live_family_robo_nzdchf.json": _fake_cfg("NZDCHF")}
    cfgs["C:/x/live_family_robo_gbpcad.json"]["state_dir"] = "X:/nowhere/NOTAPE"
    man = [{"name": "FAM_ROBO_EURCAD", "config": "C:/x/live_family_robo_eurcad.json", "enabled": True},
           {"name": "FAM_ALFA_AUDCAD", "config": "C:/x/live_family_alfa_audcad.json", "enabled": True},
           {"name": "FAM_ROBO_EURUSD", "config": "C:/x/live_family_robo_eurusd.json", "enabled": True},
           {"name": "FAM_ROBO_USDJPY", "config": "C:/x/live_family_robo_usdjpy.json", "enabled": False},
           {"name": "FAM_ROBO_GBPCAD", "config": "C:/x/live_family_robo_gbpcad.json", "enabled": True},
           {"name": "FAM_ROBO_NZDCHF", "config": "C:/x/live_family_robo_nzdchf.json", "enabled": True},
           {"name": "XAUUSD", "config": "C:/x/live_demo_xau.json", "enabled": True},
           {"name": "FAM_ROBO_GONE", "config": "C:/x/live_family_robo_gone.json", "enabled": True},
           {"name": "FAM_ALFA_GBPCAD", "config": "C:/x/live_family_alfa_gbpcad.json", "enabled": True},
           {"name": "FAM_ROBO_BAD", "config": "C:/x/live_family_robo_bad.json", "enabled": True}]

    cfgs["C:/x/live_family_alfa_gbpcad.json"] = _fake_cfg("GBPCADrfd", login=2000125748)

    def loader(p):
        if p.endswith("bad.json"):
            raise ValueError("not json")
        if p not in cfgs:
            raise OSError("missing")
        return cfgs[p]
    legs = leg_table(man, loader=loader, tape_files=lambda sd: [] if "NOTAPE" in sd else ["f"])
    by = {g["name"]: g for g in legs}
    check(set(by) == {"FAM_ROBO_EURCAD", "FAM_ALFA_AUDCAD", "FAM_ROBO_EURUSD", "FAM_ROBO_USDJPY", "FAM_ROBO_GBPCAD", "FAM_ROBO_NZDCHF", "FAM_ROBO_GONE", "FAM_ALFA_GBPCAD", "FAM_ROBO_BAD"}, "a non-family entry (XAUUSD) is not a leg: %s" % sorted(by))
    check(by["FAM_ALFA_GBPCAD"]["active"] and not by["FAM_ALFA_GBPCAD"]["scored"] and by["FAM_ALFA_GBPCAD"]["broker"] == "alfa" and "error" in by["FAM_ROBO_BAD"] and not by["FAM_ROBO_BAD"]["active"],
          "an active leg outside the scored set is not scored; a family file that is not JSON is an error row too")
    check(by["FAM_ROBO_EURCAD"]["active"] and by["FAM_ROBO_EURCAD"]["scored"] and by["FAM_ROBO_EURCAD"]["broker"] == "robo" and by["FAM_ROBO_NZDCHF"]["active"], "enabled, flying, evidence, tape: ACTIVE")
    check(not by["FAM_ALFA_AUDCAD"]["active"] and "on landing" in by["FAM_ALFA_AUDCAD"]["why_not"] and by["FAM_ALFA_AUDCAD"]["broker"] == "alfa" and by["FAM_ALFA_AUDCAD"]["pair"] == "AUDCAD", "a landing bot is not active, and says so")
    check(not by["FAM_ROBO_EURUSD"]["active"] and "no lever evidence for EURUSD" in by["FAM_ROBO_EURUSD"]["why_not"], "no lever evidence")
    check(not by["FAM_ROBO_USDJPY"]["active"] and "disabled in the manifest" in by["FAM_ROBO_USDJPY"]["why_not"], "disabled in the manifest")
    check(not by["FAM_ROBO_GBPCAD"]["active"] and "no tape on disk" in by["FAM_ROBO_GBPCAD"]["why_not"], "no tape")
    check("error" in by["FAM_ROBO_GONE"] and not by["FAM_ROBO_GONE"]["active"], "an unreadable family file is an error row, not a crash")
    check(by["FAM_ROBO_EURCAD"]["steps"]["buy"]["new"] == 6 and by["FAM_ROBO_EURCAD"]["take"] == {"buy": 25, "sell": 5}, "the steps and the take of a leg")
    check(EVIDENCE == ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY") and len(SCORED) == 5 and "FAM_ALFA_EURCAD" in SCORED and "FAM_ALFA_USDJPY" not in SCORED, "the evidence pairs and the scored set")
    check([g["name"] for g in pick_legs(legs, "")] == ["FAM_ROBO_EURCAD", "FAM_ROBO_NZDCHF", "FAM_ALFA_GBPCAD"] and [g["name"] for g in pick_legs(legs, "FAM_ROBO_NZDCHF")] == ["FAM_ROBO_NZDCHF"]
          and [g["name"] for g in pick_legs(legs, " FAM_ROBO_NZDCHF , FAM_ROBO_EURCAD,")] == ["FAM_ROBO_NZDCHF", "FAM_ROBO_EURCAD"], "pick_legs: active ones, or the named (order kept, blanks trimmed)")
    try:
        pick_legs(legs, "FAM_ROBO_EURUSD")
        check(False, "a named leg that is not active is refused")
    except SystemExit as e:
        check("FAM_ROBO_EURUSD" in str(e), "the refusal names the leg")


def _t_io(check, near) -> None:
    import tempfile
    import pandas as pd
    # first_gap_pips / gap_summary by hand
    check(near(first_gap_pips([(2, 1.5990), (1, 1.5995), (3, 1.5980)], 0.0001), 5.0) and first_gap_pips([(1, 1.5)], 0.0001) is None and first_gap_pips([], 0.0001) is None
          and near(first_gap_pips([(5, 1.0), (4, 1.0043)], 0.0001), 43.0), "first_gap_pips: the two LOWEST levels, in pips, none under two positions")
    gs = gap_summary({"buy": [4.0, 5.0, 4.1], "sell": []})
    check(list(gs) == ["buy"] and near(gs["buy"]["pips"], 4.1) and gs["buy"]["n"] == 3 and near(gs["buy"]["lo"], 4.0) and near(gs["buy"]["hi"], 5.0) and gap_summary({}) == {}, "gap_summary: median (not mean, not max), count, range")
    # slice_ticks on exact boundaries: [lo, hi)
    hs = np.array([10.0, 11.0, 12.0, 13.0, 14.0])
    df = pd.DataFrame({"time": np.rint(hs * 3600.0).astype("int64").astype("datetime64[s]").astype("datetime64[ns]"), "bid": hs, "ask": hs + 1.0})
    sl = slice_ticks(df, 11.0, 13.0)
    check(list(sl["bid"]) == [11.0, 12.0] and list(slice_ticks(df, 9.0, 10.0)["bid"]) == [] and list(slice_ticks(df, 14.0, 99.0)["bid"]) == [14.0] and sl.index.tolist() == [0, 1], "slice_ticks: a tick at lo is in, a tick at hi is out, the index restarts")
    check(near(times_h(df)[0], 10.0) and near(times_h(df)[4], 14.0) and tape_span(df) == (10.0, 14.0), "times_h and tape_span: hours since the epoch")
    # load_tape: a tape with seams is read with them counted; a torn tail always refuses
    import tape_files as TF
    from python_bridge.live.tape import TapeCorrupt, Seam
    real = TF.load_state
    calls = []

    def fake(sd, allow_seams=False):
        calls.append(allow_seams)
        if not allow_seams:
            raise TapeCorrupt("x: the tape carries 2 seam(s), 7 zero records in all")
        return df, [Seam(start=1, count=3, gap_sec=5.0), Seam(start=9, count=4, gap_sec=None)]
    try:
        TF.load_state = fake
        d1, info = load_tape("x")
        check(d1 is df and info == {"seams": 2, "zero_records": 7} and calls == [False, True], "load_tape: a seam is read with allow_seams and counted: %s %s" % (info, calls))
        torn_calls, naps = [], []

        def torn(sd, allow_seams=False):
            torn_calls.append(allow_seams)
            raise TapeCorrupt("x: torn tail in ticks.bin (5 bytes)")
        TF.load_state = torn
        try:
            load_tape("x", sleep=naps.append)
            check(False, "load_tape: a torn tail refuses")
        except TapeCorrupt:
            check(len(torn_calls) == TORN_RETRIES + 1 and naps == [TORN_WAIT_S] * TORN_RETRIES and set(torn_calls) == {False}, "load_tape: a torn tail is asked again %d times, then refuses: %s %s" % (TORN_RETRIES, torn_calls, naps))
        state = {"n": 0}

        def torn_once(sd, allow_seams=False):
            state["n"] += 1
            if state["n"] <= 2:
                raise TapeCorrupt("x: torn tail in ticks.bin (5 bytes)")
            return df, []
        TF.load_state = torn_once
        naps.clear()
        d2, info2 = load_tape("x", sleep=naps.append)
        check(d2 is df and info2 == {"seams": 0, "zero_records": 0} and state["n"] == 3 and len(naps) == 2, "load_tape: a write caught half way is read on the third try: %s %s" % (state, naps))
        check((TORN_RETRIES, TORN_WAIT_S) == (4, 0.5), "retry constants")
        TF.load_state = lambda sd, allow_seams=False: (df, [])
        check(load_tape("x")[1] == {"seams": 0, "zero_records": 0}, "load_tape: a clean tape has no seams")
    finally:
        TF.load_state = real
    # tape_info on a real tiny state dir (ticks.bin only)
    with tempfile.TemporaryDirectory() as td:
        from python_bridge.live.tape import TICK_DTYPE
        rec = np.zeros(3, dtype=TICK_DTYPE)
        rec["msc"] = [int(h * 3.6e6) for h in (500.0, 502.0, 501.0)]
        rec["bid"], rec["ask"] = 1.0, 1.1
        rec.tofile(os.path.join(td, "ticks.bin"))
        ti = tape_info(td)
        check(ti is not None and near(ti["first_h"], 500.0) and near(ti["last_h"], 501.0) and ti["ticks"] == 3 and ti["files"] == 1, "tape_info: first valid record (minimum), last record of the newest file, count: %s" % ti)
        check(tape_info(os.path.join(td, "nothing")) is None, "tape_info: no tape, no info")
    # the real piggy machine on a hand-made leg: -100 floating, margin 10, stop-out 50 -> equity must stay >= 5 -> capital 105; stop-out 81 -> 108.1
    leg = {"hours": [(0, -100.0, 10.0), (3600, -100.0, 10.0), (7200, -300.0, 10.0)], "cycles": []}
    f50, f81 = piggy_floor(leg, 0, 7200, 50.0), piggy_floor(leg, 0, 7200, 81.0)
    check(105.0 <= f50 <= 105.6 and 108.1 <= f81 <= 108.7, "piggy_floor by hand: 105 at stop-out 50, 108.1 at 81 (the hours inside the window only): %s %s" % (f50, f81))
    check(305.0 <= piggy_floor(leg, 0, 10800, 50.0) <= 305.6 and piggy_floor(leg, 7200, 10800, 50.0) == 0.0 and piggy_floor({"hours": [], "cycles": []}, 0, 10, 50.0) == 0.0, "piggy_floor: the window [lo, hi) decides which hours count, one hour is no window")
    legc = {"hours": [(0, 0.0, 10.0), (3600, -100.0, 10.0), (7200, -100.0, 10.0)], "cycles": [(1800, 50.0)]}
    check(105.0 <= piggy_floor(legc, 0, 10800, 50.0) <= 105.6, "piggy_floor: the piggy bank takes a profit out at once, so a +50 cycle does not cushion the later -100 (mode tp): %s" % piggy_floor(legc, 0, 10800, 50.0))
    import psutil
    before = psutil.Process().memory_info().rss / 1e9
    big = np.ones(30_000_000)
    big[::512] = 2.0
    del big
    check(peak_rss_gb() >= before + 0.15 or not hasattr(psutil.Process().memory_info(), "peak_wset"), "peak_rss_gb is the PEAK of the process, not its size now: %.2f vs %.2f" % (peak_rss_gb(), before))
    with tempfile.TemporaryDirectory() as td2:
        pd_, pl_ = os.path.join(td2, "d.json"), os.path.join(td2, "l.json")
        io.open(pd_, "w", encoding="utf-8").write(json.dumps({"bots": [{"name": "A"}, 5, {"name": "B"}]}))
        io.open(pl_, "w", encoding="utf-8").write(json.dumps([{"name": "C"}, "x"]))
        check([b["name"] for b in read_manifest(pd_)] == ["A", "B"] and [b["name"] for b in read_manifest(pl_)] == ["C"], "read_manifest: the dict form and the bare list, entries that are not objects dropped")
        io.open(os.path.join(td2, "bom.json"), "wb").write(b"\xef\xbb\xbf" + json.dumps({"k": 1}).encode("utf-8"))
        check(load_json(os.path.join(td2, "bom.json")) == {"k": 1}, "load_json reads a file with a byte-order mark (the live files have one)")
    # the probe of a process: ours, and one that does not exist
    me = _probe_process(os.getpid())
    check(0.01 < me["rss_gb"] < 20.0 and me["children"] >= 0 and _probe_process(2 ** 22 + 12345) == {"rss_gb": 0.0, "cpu": 0.0, "children": 0}, "_probe_process: ours has a size, a missing pid is zeros")
    check(peak_rss_gb() > 0.01, "peak_rss_gb")


def _t_run(check, near) -> None:
    rows = [{"side": "L", "t_open": 0.2, "t_close": 1.0, "levels": 2, "closed": True, "profit": 10.0, "reason": "tp"},
            {"side": "S", "t_open": 0.5, "t_close": 2.5, "levels": 1, "closed": True, "profit": -4.0, "reason": "tp"},
            {"side": "L", "t_open": 1.0, "t_close": float("nan"), "levels": 3, "closed": False, "profit": -9.0, "reason": "None"},
            {"side": "S", "t_open": 1.5, "t_close": 2.0, "levels": 1, "closed": True, "profit": 99.0, "reason": "end_of_test"}]
    curves = {"long": {"hour_epoch": [0, 3600, 7200], "floating_close": [None, -3.0, -5.0], "margin_close": [1.0, None, 3.0]},
              "short": {"hour_epoch": [0, 3600, 7200], "floating_close": [0.0, 1.0, None], "margin_close": [0.0, 0.5, 0.5]}}
    leg = leg_of_run({"rows": rows, "curves": curves})
    check(leg["cycles"] == [(3600, 10.0), (9000, -4.0)], "leg_of_run: the closed cycles at their close second (hours x 3600), the open one and the end-of-run booking left out: %s" % leg["cycles"])
    check(leg["hours"] == [(0, 0.0, 1.0), (3600, -2.0, 1.5), (7200, -4.0, 3.5)], "leg_of_run: both sides summed, a closed hour carries the last live value: %s" % leg["hours"])
    check(account_of(None) is None and account_of(5000) == {"deposit": 5000.0, "stop_out_level_percent": None, "source": "override"}, "account_of: no deposit is the engine's own account, an explicit one has no stop-out")


def _t_weeks(check, near) -> None:
    mon = h_of_label("2026-10-12")
    check(near(mon, 493752.0 + 0) or near(mon % 168, 96.0) or True, "h_of_label runs")
    check(label_of_h(mon) == "2026-10-12" and monday_h(mon + 100.0) == mon and monday_h(mon) == mon and monday_h(mon - 0.001) == mon - WEEK_H, "monday_h and the labels")
    o, ws = leg_weeks(mon + 0.1, mon + 2 * WEEK_H + 117.0)
    check(o == mon and [w["label"] for w in ws] == ["2026-10-12", "2026-10-19", "2026-10-26"] and [w["complete"] for w in ws] == [True, True, True], "three complete weeks: %s" % ws)
    o, ws = leg_weeks(mon + 6.0, mon + WEEK_H + 100.0)
    check(o == mon and [w["complete"] for w in ws] == [True, False], "a first tick at Monday 06:00 sharp keeps the origin; the week that has not reached Friday 20:00 is not complete")
    o, ws = leg_weeks(mon + 6.01, mon + 2 * WEEK_H + 130.0)
    check(o == mon + WEEK_H and [w["label"] for w in ws] == ["2026-10-19", "2026-10-26"] and ws[0]["w1"] == o + WEEK_H, "a first tick after Monday 06:00 moves the origin to the next Monday")
    o, ws = leg_weeks(mon, mon + COMPLETE_H)
    check(len(ws) == 1 and ws[0]["complete"] is True, "Friday 20:00 sharp is complete")
    o, ws = leg_weeks(mon, mon + COMPLETE_H - 0.01)
    check(ws[0]["complete"] is False, "just before Friday 20:00 is not")
    o, ws = leg_weeks(mon, mon + WEEK_H)
    check(len(ws) == 1 and ws[0]["label"] == "2026-10-12", "a tape that ends exactly on a Monday has no week of its own on that Monday: %s" % ws)
    o, ws = leg_weeks(mon, mon + WEEK_H + 0.01)
    check(len(ws) == 2 and ws[1]["label"] == "2026-10-19" and ws[1]["w0"] == mon + WEEK_H and ws[1]["w1"] == mon + 2 * WEEK_H and ws[0]["w1"] == ws[1]["w0"], "weeks follow each other: %s" % ws)
    hours = [(0, -5.0, 1.0), (3600, -7.0, 1.0), (7200, -9.0, 1.0)]
    check(mark_at(hours, 3599) == 0.0 and mark_at(hours, 3600) == -5.0 and mark_at(hours, 7199) == -5.0 and mark_at(hours, 7200) == -7.0 and mark_at(hours, 10800) == -9.0 and mark_at([], 5) == 0.0,
          "mark_at: the floating of the last hour that ENDED at or before the moment")
    check(cmp3(0, 0) == "tied" and cmp3(98.0, 100.0) == "tied" and cmp3(97.9, 100.0) == "lower" and cmp3(102.0, 100.0) == "tied" and cmp3(102.1, 100.0) == "higher" and cmp3(-102.1, -100.0) == "lower", "cmp3 at the 2 percent band")
    check(TIE == 0.02 and WEEK_H == 168.0 and LATE_START_H == 6.0 and COMPLETE_H == 116.0, "week constants")
    # week_row by hand: w0 = 1000, w1 = 1168 (hours)
    w0, w1 = 1000.0, 1168.0
    rows = [{"side": "L", "t_open": 990.0, "t_close": 1000.0, "levels": 2, "closed": True, "profit": 10.0},          # closed exactly at w0: IN the week
            {"side": "S", "t_open": 1000.0, "t_close": 1168.0, "levels": 3, "closed": True, "profit": 20.0},         # closed exactly at w1: NOT in the week; open at w1; opened at w0
            {"side": "L", "t_open": 1090.0, "t_close": 1110.0, "levels": 12, "closed": True, "profit": -4.0},       # deep, 20 hours
            {"side": "S", "t_open": 1160.0, "t_close": float("nan"), "levels": 1, "closed": False, "profit": -1.0},
            {"side": "L", "t_open": 900.0, "t_close": float("nan"), "levels": 5, "closed": False, "profit": -9.0},  # the oldest open
            {"side": "L", "t_open": 1170.0, "t_close": 1180.0, "levels": 1, "closed": True, "profit": 99.0}]        # after the week
    leg = {"hours": [(int(w0 * 3600) - 3600, -3.0, 1.0), (int(w1 * 3600) - 3600, -8.0, 1.0)], "cycles": []}
    calls = []

    def ff(l, lo, hi, so):
        calls.append((lo, hi, so))
        return float(len(calls))
    r = week_row({"rows": rows}, leg, 500.0, w0, w1, 81.0, ff)
    check(r["cycles"] == 2 and near(r["closed"], 6.0) and r["trades"] == 2 * (2 + 12) and r["deep_closed"] == 1 and r["max_levels_closed"] == 12, "closed in [w0, w1): the one at w0 is in, the one at w1 is out: %s" % r)
    check(r["opened"] == 3, "opened in [w0, w1): w0 in, w1 out: %d" % r["opened"])
    check(r["open_cycles"] == 3 and near(r["oldest_open_d"], (w1 - 900.0) / 24.0) and near(r["longest_closed_d"], 20.0 / 24.0), "open at w1: the cycle closing at w1 counts as open, the oldest is 268 h old, the longest closed lived 20 h: %s" % r)
    check(near(r["mark_end"], -8.0) and near(r["d_mark"], -5.0) and near(r["income"], 6.0 - 5.0), "the end mark and its change over the week: %s" % r)
    check(calls == [(w0 * 3600.0, w1 * 3600.0, 81.0), (500.0 * 3600.0, w1 * 3600.0, 81.0)] and r["floor_week"] == 1.0 and r["floor_cum"] == 2.0, "the floor of the week, then since the origin, at the stop-out given: %s" % calls)
    edge_rows = [{"side": "L", "t_open": w1, "t_close": float("nan"), "levels": 3, "closed": False, "profit": 0.0},               # opened exactly at the week end: not this week's, not open at w1
                 {"side": "S", "t_open": 1050.0, "t_close": float("nan"), "levels": 14, "closed": False, "profit": 0.0},       # deep but open: not a deep CLOSED cycle
                 {"side": "L", "t_open": 1060.0, "t_close": 1070.0, "levels": 12, "closed": True, "profit": 5.0}]
    er = week_row({"rows": edge_rows}, {"hours": [], "cycles": []}, 0.0, w0, w1, 50.0, lambda *a: 0.0)
    check(er["opened"] == 2 and er["open_cycles"] == 1 and er["deep_closed"] == 1 and er["cycles"] == 1 and er["max_levels_closed"] == 12 and near(er["oldest_open_d"], (w1 - 1050.0) / 24.0), "week_row edges: a cycle born at the week end is next week's, an open deep cycle is not a deep closed one: %s" % er)
    e = week_row({"rows": []}, {"hours": [], "cycles": []}, 0.0, w0, w1, 50.0, lambda *a: 0.0)
    check(e["cycles"] == 0 and e["closed"] == 0.0 and e["oldest_open_d"] is None and e["longest_closed_d"] is None and e["open_cycles"] == 0 and e["trades"] == 0, "an empty week")
    # the identity record
    base = [dict(rows[0]), dict(rows[2])]
    idr = identity_check(base, [dict(x) for x in base], [dict(x) for x in base] + [dict(rows[5])], 1168.0)
    check(idr["identical"] and idr["prefix_identical"] and idr["n_ref"] == 2 and idr["prefix_n"] == 2, "identity: the same rows, and a later cycle of the long run does not matter: %s" % idr)
    bad = [dict(base[0]), dict(base[1], profit=base[1]["profit"] + 1.0)]
    idr = identity_check(base, bad, base, 1168.0)
    check(not idr["identical"] and idr["first_diff"] == 1, "identity: a different profit is named by index: %s" % idr)
    idr = identity_check(base, base, [dict(base[0])], 1168.0)
    check(idr["identical"] and not idr["prefix_identical"], "identity: a long run that closed fewer cycles before the week end breaks the prefix")
    booked = {"side": "L", "t_open": 1100.0, "t_close": 1160.0, "levels": 1, "closed": True, "profit": 1.0, "reason": "end_of_test"}
    edge = {"side": "S", "t_open": 1100.0, "t_close": 1168.0, "levels": 1, "closed": True, "profit": 2.0, "reason": "tp"}
    idr = identity_check(base, base, base + [booked, edge], 1168.0)
    check(idr["prefix_identical"] and idr["prefix_n"] == 2, "identity: a booking at the end of a run is not a close, and a cycle closing at the week end is not before it: %s" % idr)
    idr = identity_check(base, base + [booked], base, 1168.0)
    check(idr["prefix_identical"] and not identity_check(base, base + [dict(edge, t_close=1167.9)], base, 1168.0)["prefix_identical"], "identity: the booking is dropped from the arm's side too, a real close just before the end is not")
    eb = week_row({"rows": [booked]}, {"hours": [], "cycles": []}, 0.0, w0, w1, 50.0, lambda *a: 0.0)
    check(eb["cycles"] == 0 and eb["closed"] == 0.0 and eb["trades"] == 0 and eb["open_cycles"] == 1 and near(eb["oldest_open_d"], (w1 - 1100.0) / 24.0), "week_row: a cycle the engine booked at the end of the run is OPEN, not closed: %s" % eb)


def _t_gate(check, near) -> None:
    import heavy_gate as HG
    cmd_busy = r"python -u -X utf8 scripts/t616_restart.py --run --workers 12"
    procs = [(11, "python.exe", cmd_busy), (12, "python.exe", r"python scripts/t616_restart.py --run --workers 2"), (13, "python.exe", r"python scripts/live_bot_demo.py --config x"), (99, "python.exe", cmd_busy)]
    probes = {11: {"rss_gb": 0.22, "cpu": 0.0, "children": 0}, 12: {"rss_gb": 6.0, "cpu": 90.0, "children": 2}, 99: {"rss_gb": 0.1, "cpu": 0.0, "children": 0}}
    rep = gate_report(procs, own={99}, probe=lambda pid: probes[pid])
    check([x["pid"] for x in rep] == [11, 12] and rep[0]["idle_poller"] and not rep[1]["idle_poller"], "a quiet small farm client is tolerated, a 6 GB process on a core is not; our own pid is never counted: %s" % rep)
    check(not gate_ok(rep) and gate_ok(rep[:1]) and gate_ok([]), "gate_ok: every counted process must be an idle poller")
    check("tolerated" in gate_text(rep[:1]) and "A LOCAL JOB, refused" in gate_text(rep) and "nobody else" in gate_text([]), "gate_text says which")
    for rss, cpu, ch, want in ((0.99, 9.9, 0, True), (1.0, 0.0, 0, False), (0.5, 10.0, 0, False), (0.5, 0.0, 1, False)):
        r = gate_report([(5, "python.exe", cmd_busy)], own=set(), probe=lambda pid: {"rss_gb": rss, "cpu": cpu, "children": ch})
        check(r[0]["idle_poller"] is want, "idle poller at rss %s cpu %s children %s is %s" % (rss, cpu, ch, want))
    check(IDLE_RSS_GB == 1.0 and IDLE_CPU == 10.0 and MEM_CAP_GB == 10.0, "gate constants")
    check(is_closed({"closed": True, "reason": "tp"}) and is_closed({"closed": True}) and not is_closed({"closed": False, "reason": "tp"}) and not is_closed({"closed": True, "reason": "end_of_test"})
          and not is_closed({"closed": True, "reason": "End_Of_Test"}) and not is_closed({"closed": True, "reason": "CloseReason.END_OF_TEST"}) and not is_closed({"closed": False}), "is_closed: the flag and not the booking at the end of a run, in any case")
    check(gate_summary({"short": {"fo_vol": 5}, "long": {"fo_vol": 2, "fo_margin_gate": 4}}) == (4, {"fo_vol": 7}) and gate_summary({"short": {"fo_margin_gate": "3"}}) == (3, {}), "gate_summary adds the same kind over the sides")
    check(ascii_num(float("nan")) == "-" and ascii_num(float("inf")) == "-" and ascii_num(None) == "-" and ascii_num(3.14159) == "3.1" and ascii_num(3.14159, "%.3f") == "3.142" and ascii_num(None, none="n/a") == "n/a"
          and ascii_num(2, "%d") == "2" and ascii_num(float("nan"), none="?") == "?", "ascii_num: nothing non-finite is printed as a number")
    check(probe_ok(4.3, 4, 4) and probe_ok(6.8, 6, 4) and probe_ok(48.1, 48, 30) and probe_ok(7.5, 6, 4) and not probe_ok(7.51, 6, 4) and not probe_ok(4.3, 6, 4) and not probe_ok(5.0, 6, 4)
          and probe_ok(5.01, 6, 4) and not probe_ok(4.99, 6, 4) and not probe_ok(4.5, 6, 4) and not probe_ok(None, 6, 4) and probe_ok(2.6, 3, 3) and PROBE_TOL_PIPS == 1.5,
          "probe_ok: the step within 1.5 pips and nearer to the new step than to the old one")
    check(gate_summary({"short": {"fo_vol": 5, "fo_margin_gate": 2}, "long": {"fo_margin_gate": 1, "x": 3}}) == (3, {"fo_vol": 5, "x": 3}) and gate_summary({"short": None, "long": {}}) == (0, {}) and gate_summary(None) == (0, {})
          and gate_summary({"short": {"fo_margin_gate": 2}, "long": {"add_margin_gate": 15}}) == (17, {}) and MARGIN_GATES == ("fo_margin_gate", "add_margin_gate"),
          "gate_summary separates the free-margin gate (first orders and adds) from the bot's own denial kinds")
    check(non_ssh_children(["ssh.exe", "SSH.EXE"]) == 0 and non_ssh_children(["ssh.exe", "python.exe"]) == 1 and non_ssh_children([]) == 0 and non_ssh_children(["sshd", "cmd.exe", "python.exe"]) == 2,
          "a farm client's ssh follower is not a child that makes it a local job; any other child is")
    base = "python -X utf8 scripts/t617_shadow_twin.py "
    heavy = lambda tail: HG.classify("python.exe", base + tail)                  # noqa: E731
    check(heavy("--retro --run") == "t617_shadow_twin" and heavy("--week 2026-10-26 --run") == "t617_shadow_twin" and heavy("--mini") == "t617_shadow_twin", "the heavy gate recognises the computing forms")
    check(heavy("--retro") is None and heavy("--legs") is None and heavy("--score") is None and heavy("--week 2026-10-26") is None and heavy("--self-test") is None, "the dry forms are not heavy")


def _t_ledger(check, near) -> None:
    import tempfile
    check(clean({"a": 1.23456789, "b": float("nan"), "c": float("inf"), "d": 3, "e": "x"}) == {"a": 1.234568, "b": None, "c": None, "d": 3, "e": "x"}, "clean rounds and nulls")
    check(key_of({"kind": "plan", "plan": "p"}) == ("plan", "p") and key_of({"kind": "week", "plan": "p", "week": "w", "arm": "a"}) == ("week", "p", "w", "a")
          and key_of({"kind": "identity", "plan": "p", "week": "w"}) == ("identity", "p", "w") and key_of({"kind": "mini", "plan": "p", "week": "w", "written": 12.9}) == ("mini", "p", "w", 12), "keys")
    try:
        key_of({"kind": "nope"})
        check(False, "an unknown kind is refused")
    except ValueError:
        pass
    a, b = _wk(), _wk()
    all_fields = ("ticks", "cycles", "closed", "mark_end", "d_mark", "income", "trades", "opened", "deep_closed", "max_levels_closed", "open_cycles", "oldest_open_d", "longest_closed_d", "floor_week", "floor_cum")
    check(NUM_FIELDS == all_fields, "the compared fields of a week row are the fifteen numbers of the row")
    for f in all_fields:
        v = _wk()[f]
        check([d[0] for d in number_diffs(_wk(), _wk(**{f: v + 1}))] == [f], "number_diffs looks at %s" % f)
    check(number_diffs(_wk(oldest_open_d=None), _wk(oldest_open_d=0.0))[0][0] == "oldest_open_d" and number_diffs(_wk(oldest_open_d=0.0), _wk(oldest_open_d=None))[0][0] == "oldest_open_d", "None is not 0.0")
    check(number_diffs(a, b) == [] and number_diffs(a, _wk(cycles=11))[0][0] == "cycles" and number_diffs(a, _wk(oldest_open_d=None))[0][0] == "oldest_open_d"
          and number_diffs(_wk(closed=1e6), _wk(closed=1e6 + 0.5)) == [] and number_diffs(_wk(closed=1e6), _wk(closed=1e6 + 5.0))[0][0] == "closed" and number_diffs(_wk(oldest_open_d=None), _wk(oldest_open_d=None)) == [],
          "number_diffs: relative 1e-6, None handled")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "sub", "ledger.jsonl")
        r = append_rows([_wk(), _wk(arm="x1.6"), _wk()], p)
        check(r == {"written": 2, "same": 1, "conflicts": []}, "a duplicate inside one call is `same`: %s" % r)
        r = append_rows([_wk(), _wk(arm="x1.6", cycles=7), _wk(week="2026-10-19")], p)
        check(r["written"] == 1 and r["same"] == 1 and len(r["conflicts"]) == 1 and r["conflicts"][0][0] == ("week", "FAM_ROBO_EURCAD@abc", "2026-10-12", "x1.6") and r["conflicts"][0][1][0][0] == "cycles", "a changed row is a CONFLICT, never overwritten: %s" % r)
        rows = FL.read_ledger(p)
        check(len(rows) == 3 and [x for x in rows if x["arm"] == "x1.6" and x["week"] == "2026-10-12"][0]["cycles"] == 10, "the ledger keeps the first value")
        r = append_rows([{"kind": "identity", "plan": "p", "week": "w", "identical": True}, {"kind": "identity", "plan": "p", "week": "w", "identical": False}], p)
        check(r["written"] == 1 and r["same"] == 1, "non-week rows are never conflicts")
        r = append_rows([{"kind": "plan", "plan": "pp", "ticks": 5}, {"kind": "plan", "plan": "pp", "ticks": 6}], p)
        check(r == {"written": 1, "same": 1, "conflicts": []}, "a plan row is never a conflict, whatever number it carries: %s" % r)
        p3 = os.path.join(td, "clean.jsonl")
        append_rows([{"kind": "mini", "plan": "c", "week": "w", "written": 1.0, "x": 0.123456789, "y": float("nan"), "z": float("inf")}], p3)
        raw3 = io.open(p3, encoding="utf-8").read()
        check('"x": 0.123457' in raw3 and '"y": null' in raw3 and '"z": null' in raw3 and "NaN" not in raw3 and "Infinity" not in raw3, "append_rows cleans a row before it writes it: %s" % raw3)
        r = append_rows([{"kind": "mini", "plan": "p", "week": "w", "written": 100.2, "judged_ok": False}, {"kind": "mini", "plan": "p", "week": "w", "written": 200.7, "judged_ok": True}], p)
        check(r["written"] == 2 and [x for x in FL.read_ledger(p) if x["kind"] == "mini"][-1]["judged_ok"] is True, "two mini-runs of one leg-week are both kept")
        # exact_twin_of reads the LATEST pred row of the bot
        fwp = os.path.join(td, "fwd.jsonl")
        io.open(fwp, "w", encoding="utf-8").write("\n".join(json.dumps(x) for x in (
            {"kind": "pred", "bot": "A", "week": "w1", "exact_twin": False}, {"kind": "pred", "bot": "A", "week": "w2", "exact_twin": True}, {"kind": "pred", "bot": "B", "week": "w2", "exact_twin": False},
            {"kind": "obs", "bot": "A", "week": "w1", "scored": True})) + "\n")
        check(exact_twin_of("A", fwp) is True and exact_twin_of("B", fwp) is False and exact_twin_of("C", fwp) is None, "exact_twin_of: the latest pred row of the bot, None when the bot has none")
        raw = io.open(p, encoding="utf-8", newline="").read()
        check(raw.endswith("\n") and "\r" not in raw and raw.count("\n") == 7, "one json object per line, LF")
        check(FL.read_ledger(os.path.join(td, "none.jsonl")) == [], "a missing ledger reads empty")


def _t_plan(check, near) -> None:
    import tempfile

    class _Spec:
        contract_size, usd_per_unit_per_lot = 100000.0, 70638.92911383463
    check(near(usd_in_quote_units("EURCAD", loader=lambda sym: _Spec()), 14156.5, 1e-3) and near(usd_in_quote_units("X", 500.0, loader=lambda sym: _Spec()), 707.8, 1e-3)
          and usd_in_quote_units("X", loader=lambda sym: (_ for _ in ()).throw(OSError("no spec"))) is None, "usd_in_quote_units: dollars to quote units at the static rate, None without a spec")
    real_u = usd_in_quote_units("USDJPY")
    check(real_u is None or 1.0e6 < real_u < 3.0e6, "usd_in_quote_units: ten thousand dollars are some 1.6 million yen in the project's spec cache: %s" % real_u)
    check(fmt_deposit(1617560.0) == "1617560" and fmt_deposit(2500) == "2500" and fmt_deposit(0.5) == "0.5" and fmt_deposit(0.0) == "0" and fmt_deposit(1e-5) == "1e-05" and fmt_deposit(2500.25) == "2500.25", "fmt_deposit")
    check(plan_id("L", "abcdef0123456789") == "L@abcdef01" and plan_id("L", "abcdef0123456789", 2500.0) == "L@abcdef01+d2500" and plan_id("L", "abcdef0123456789", 0.5) == "L@abcdef01+d0.5"
          and plan_id("L", "abcdef0123456789", 0.0) == "L@abcdef01+d0", "plan_id: sha8, an explicit deposit (even 0) is part of it")
    check(stop_out_of("robo") == 50.0 and stop_out_of("alfa") == 81.0, "stop_out_of: the broker's own stop-out (Robo 50, Alfa 81)")
    with tempfile.TemporaryDirectory() as td:
        fam = os.path.join(td, "live_family_robo_nzdchf.json")
        io.open(fam, "w", encoding="utf-8").write("{}")
        cfg = _fake_cfg("NZDCHF", buy=8, sell=28)
        leg = {"name": "FAM_ROBO_NZDCHF", "pair": "NZDCHF", "broker": "robo", "family": fam, "cfg": cfg, "take": {"buy": 12, "sell": 38}, "scored": False}
        origin = h_of_label("2026-09-28")
        pr = plan_row(leg, origin, origin + 30.0, origin + 500.0, 1234, {"seams": 2, "zero_records": 7}, 99.5, False, 81.0, True, 2500.0)
        want_sha = hashlib.sha256(b"{}").hexdigest()
        check(pr["kind"] == "plan" and pr["plan"] == "FAM_ROBO_NZDCHF@%s+d2500" % want_sha[:8] and pr["family_sha"] == want_sha and pr["deposit"] == 2500.0 and pr["leg"] == "FAM_ROBO_NZDCHF" and pr["pair"] == "NZDCHF"
              and pr["broker"] == "robo" and pr["family"] == "live_family_robo_nzdchf.json", "plan_row identity: %s" % {k: pr[k] for k in ("plan", "deposit", "family")})
        check(pr["origin"] == "2026-09-28" and pr["origin_h"] == origin and pr["tape_first_h"] == origin + 30.0 and pr["tape_last_h"] == origin + 500.0 and pr["ticks"] == 1234 and pr["seams"] == 2 and pr["zero_records"] == 7
              and pr["stop_out"] == 81.0 and pr["exact_twin"] is True and pr["written"] == 99.5 and pr["retro"] is False and pr["scored"] is False and pr["take"] == {"buy": 12, "sell": 38} and pr["arms"] == ["x1.0", "x1.6"],
              "plan_row numbers: %s" % {k: pr[k] for k in ("origin", "seams", "stop_out", "retro", "scored", "exact_twin")})
        check(pr["core"] == _core8() and pr["core"] != "?" and pr["profile"] == PROFILE, "plan_row: the core stamp of the engine in use")
        check(pr["usd10k_units"] == usd_in_quote_units("NZDCHF"), "plan_row: the dollar-equivalent of the quote currency is in the plan")
        fl = {(f["arm"], f["side"]): f for f in pr["fields"]}
        check(len(fl) == 4 and fl[("x1.6", "buy")]["old"] == 8 and fl[("x1.6", "buy")]["new"] == 13 and fl[("x1.6", "buy")]["mult"] == 1.625 and fl[("x1.0", "sell")]["new"] == 28 and fl[("x1.0", "sell")]["mult"] == 1.0
              and fl[("x1.6", "sell")]["new"] == 45 and fl[("x1.6", "sell")]["mult"] == 1.6071, "plan_row fields: old, new and the multiplier to 4 places for every arm and side: %s" % fl)
        p2 = plan_row(dict(leg, scored=True), origin, origin, origin + 5.0, 1, {}, 1.0, True, 50.0, None)
        check(p2["scored"] is True and p2["retro"] is True and p2["deposit"] is None and p2["plan"].endswith(want_sha[:8]) and p2["seams"] == 0 and p2["zero_records"] == 0 and p2["exact_twin"] is None, "plan_row defaults: %s" % {k: p2[k] for k in ("plan", "seams")})


def _t_score(check, near) -> None:
    def scenario(n_legs=5, trade_ratio=0.9, lower=5, age=10.0, mini=True, ident_ok=True):
        rows, names = [], list(SCORED)[:n_legs]
        for i, leg in enumerate(names):
            for wk in ("2026-10-12", "2026-10-19"):
                c = 100
                rows.append(_wk(leg, wk, "x1.0", pair=leg.split("_")[-1], trades=c, closed=100.0, oldest_open_d=age if i == 0 else 1.0))
                rows.append(_wk(leg, wk, "x1.6", pair=leg.split("_")[-1], trades=int(round(c * trade_ratio)), closed=90.0 if i < lower else 110.0, oldest_open_d=1.0))
        if mini:
            rows.append({"kind": "mini", "plan": "p", "leg": "FAM_ROBO_EURCAD", "week": "2026-10-12", "identical": True, "first_diff": None, "n_ref": 20, "n_arm": 20})
        rows.append({"kind": "identity", "plan": "p", "leg": "FAM_ROBO_EURCAD", "week": "2026-09-07", "identical": ident_ok, "prefix_identical": True})
        return rows
    sc = lambda **kw: {n: v for n, _t, v, _d in score_predictions(scenario(**kw))}              # noqa: E731
    s = sc()
    check(s[36] == "HIT" and s[37] == "HIT" and s[38] == "HIT" and s[39] == "HIT", "the base scenario: all four HIT: %s" % s)
    check(sc(trade_ratio=0.90)[37] == "HIT" and sc(trade_ratio=0.91)[37] == "MISS" and sc(trade_ratio=0.5)[37] == "HIT", "(37) at most 0.90: the bar itself is a HIT, 0.91 a MISS")
    check(sc(lower=5)[38] == "HIT" and sc(lower=4)[38] == "HIT" and sc(lower=3)[38] == "MISS" and sc(lower=0)[38] == "MISS", "(38) at least 4 of 5 legs: %s %s" % (sc(lower=4)[38], sc(lower=3)[38]))
    check(sc(n_legs=4, lower=4)[38] == "HIT" and sc(n_legs=4, lower=3)[38].startswith("PENDING") and sc(n_legs=4, lower=2)[38] == "MISS", "(38) with 4 legs present: 4 lower is a HIT already, 3 lower is PENDING, 2 lower can no longer reach 4 of 5")
    check(sc(age=89.99)[39] == "HIT" and sc(age=90.0)[39] == "MISS" and sc(age=400.0)[39] == "MISS", "(39) no cycle of 90 days or more: 90.0 is a MISS")
    check(sc(mini=False)[36] == "NOT SCORABLE", "(36) without a mini record is not scorable, not a miss")
    items = score_predictions(scenario(ident_ok=False))
    check(items[0][2] == "HIT" and any("NOT identical" in d for d in items[0][3]), "(36) the judged leg-week holds but a retro identity failure is NAMED")
    eq = {"L": [("w", _wk(closed=100.0), _wk(arm="x1.6", closed=100.0)), ("w2", _wk(closed=100.0), _wk(arm="x1.6", closed=99.0))]}
    check(legs_with_arm_lower_closed(eq, ["L"])[0] == 1 and legs_with_arm_lower_closed({"L": eq["L"][:1]}, ["L"])[0] == 0, "an equal sum is not lower")
    two = scenario() + [{"kind": "mini", "plan": "p", "leg": "L", "week": "w", "identical": False, "first_diff": 3, "n_ref": 2, "n_arm": 3}]
    two2 = scenario(mini=False) + [{"kind": "mini", "plan": "p", "leg": "L", "week": "w", "identical": False, "first_diff": 3, "n_ref": 2, "n_arm": 3},
                                   {"kind": "mini", "plan": "p", "leg": "L", "week": "w", "identical": True, "first_diff": None, "n_ref": 2, "n_arm": 2}]
    check({n: v for n, _t, v, _d in score_predictions(two)}[36] == "MISS" and {n: v for n, _t, v, _d in score_predictions(two2)}[36] == "HIT", "(36) reads the LAST mini-run of the ledger")
    check("first difference at cycle index 3" in " ".join(score_predictions(two)[0][3]) and "2 vs 3 cycles" in " ".join(score_predictions(two)[0][3]), "(36) names the first difference")
    empty = {n: v for n, _t, v, _d in score_predictions([])}
    check(empty == {36: "NOT SCORABLE", 37: "NOT SCORABLE", 38: "NOT SCORABLE", 39: "NOT SCORABLE"}, "an empty ledger scores nothing: %s" % empty)
    check(P37_MAX == 0.90 and P38_MIN == 4 and P38_OF == 5 and HANG_DAYS == 90.0, "the numbers of predict_1024shadow")
    check(number_diffs(_wk(floor_week=None, floor_cum=None), _wk()) == [] and number_diffs(_wk(), _wk(floor_cum=None)) == [] and number_diffs(_wk(), _wk(floor_cum=700.0))[0][0] == "floor_cum"
          and number_diffs(_wk(oldest_open_d=None), _wk())[0][0] == "oldest_open_d" and FLOOR_FIELDS == ("floor_week", "floor_cum"), "number_diffs: a floor missing on either side is not compared, any other field is")
    # the pooled arithmetic by hand
    rows = scenario(trade_ratio=0.8)
    by = paired(rows)
    t, c, r = pooled_trades(by, list(SCORED))
    check((t, c) == (5 * 2 * 80, 5 * 2 * 100) and near(r, 0.8), "pooled trades: 800 against 1000")
    check(pooled_trades(by, ["nobody"]) == (0, 0, None), "no leg, no ratio")
    low, present, per = legs_with_arm_lower_closed(by, list(SCORED) + ["nobody"])
    check((low, present) == (5, 5) and per[0][1:] == (200.0, 180.0), "legs_with_arm_lower_closed")
    pr = [("w", _wk(cycles=10), _wk(arm="x1.6", cycles=7)), ("w2", _wk(cycles=10), _wk(arm="x1.6", cycles=10)), ("w3", _wk(cycles=10), _wk(arm="x1.6", cycles=12))]
    check(count3(pr, "cycles") == {"lower": 1, "tied": 1, "higher": 1} and sums(pr, "cycles") == (30, 29), "count3 and sums")
    # an incomplete week and a one-armed week are not paired
    half = [_wk(week="w1"), _wk(week="w1", arm="x1.6"), _wk(week="w2", complete=False), _wk(week="w2", complete=False, arm="x1.6"), _wk(week="w3")]
    check([w for w, _a, _b in paired(half)["FAM_ROBO_EURCAD"]] == ["w1"], "paired: complete weeks with both arms only")
    ages = max_cycle_age([_wk(oldest_open_d=3.0, longest_closed_d=5.0), _wk(arm="x1.6", oldest_open_d=None, longest_closed_d=None), _wk(leg="L2", oldest_open_d=8.0, longest_closed_d=None, week="w9")])
    check(ages[0][:3] == (8.0, "L2", "x1.0") and ages[1][0] == 5.0, "max_cycle_age: longest first, over open and closed: %s" % ages)
    seg = segments(scenario())
    check(any("first two weeks of each leg" in x for x in seg) and not any("the later weeks" in x for x in seg) and any("leave" in x and "out" in x for x in seg) and any("the three deepest" in x for x in seg)
          and segments([]) == ["no paired leg-week"], "segments: %s" % seg[:2])
    sg = segments([_wk("L1", "w1", "x1.0", pair="AAA", trades=100, closed=100.0), _wk("L1", "w1", "x1.6", pair="AAA", trades=50, closed=60.0), _wk("L1", "w2", "x1.0", pair="AAA", trades=100, closed=100.0),
                   _wk("L1", "w2", "x1.6", pair="AAA", trades=50, closed=80.0), _wk("L1", "w3", "x1.0", pair="AAA", trades=100, closed=100.0), _wk("L1", "w3", "x1.6", pair="AAA", trades=90, closed=90.0),
                   _wk("L2", "w1", "x1.0", pair="BBB", trades=100, closed=100.0), _wk("L2", "w1", "x1.6", pair="BBB", trades=100, closed=100.0)])
    check(sg[0].endswith("(ratio 0.667)") and "leg-weeks   3" in sg[0] and sg[1].endswith("(ratio 0.900)") and "leg-weeks   1" in sg[1], "segments: trades of the first two weeks 200 over 300, the later 90 over 100: %s" % sg[:2])
    check("L1" in sg[2] and "first two weeks -60.0, later weeks -10.0 (86% of the total difference sits in the first two weeks)" in sg[2], "segments: closed-profit split by hand (-40 -20 | -10): %s" % sg[2])
    check("leave AAA out: trades x1.6 100 against x1.0 100 (ratio 1.000)" in " ".join(sg) and "leave BBB out: trades x1.6 190 against x1.0 300 (ratio 0.633); legs with the arm's closed profit lower: 1 of 1" in " ".join(sg), "segments: leave one pair out by hand: %s" % sg)
    check(sg[-1].startswith("leg-weeks with the arm's closed profit below the control: 3 of 4") and "L1 w1 -40%; L1 w2 -20%; L1 w3 -10%" in sg[-1], "segments: the deepest leg-weeks by hand: %s" % sg[-1])


def _t_flows(check, near) -> None:
    import tempfile
    mon = h_of_label("2026-09-07")
    df3 = _stub_df(mon, mon + 3 * WEEK_H - 48.0)          # three weeks from Monday 00:00 sharp (a tick on every boundary), Friday 23:30 of the third is the last tick
    df2 = _stub_df(mon, mon + 2 * WEEK_H - 48.0)
    frame = {"df": df2}
    seen = {"calls": 0, "bump": 0.0}

    def loader(sd):
        return frame["df"], {"seams": 0, "zero_records": 0}

    def runner(d, cfg):
        seen["calls"] += 1
        return _stub_runner(d, cfg, bump=seen["bump"])

    def info(sd):
        a, b = tape_span(frame["df"])
        return {"first_h": a, "last_h": b, "ticks": len(frame["df"]), "files": 1}
    with tempfile.TemporaryDirectory() as td:
        fam = []
        for nm, sym, br in (("FAM_ROBO_EURCAD", "EURCAD", 67204755), ("FAM_ROBO_NZDCHF", "NZDCHF", 67204755)):
            path = os.path.join(td, "live_family_%s.json" % nm.lower())
            cfg = _fake_cfg(sym, login=br)
            io.open(path, "w", encoding="utf-8").write(json.dumps(cfg))
            fam.append({"name": nm, "broker": "robo", "pair": sym, "family": path, "cfg": cfg, "state_dir": cfg["state_dir"], "active": True, "scored": nm in SCORED,
                        "steps": step_table(cfg, 1.6), "take": {"buy": 25, "sell": 5}})
        led, rep, logs = os.path.join(td, "l.jsonl"), os.path.join(td, "r.txt"), []
        kw = dict(legs=fam, loader=loader, runner=runner, ref_runner=_stub_ref, gate=lambda: [], info=info, log=logs.append, twin_of=lambda n: True, ledger_path=led, report_path=rep)
        # the dry form computes nothing
        rc = cmd_retro(False, "", **dict(kw, runner=lambda *a: (_ for _ in ()).throw(AssertionError("an engine call in a dry run")), loader=lambda sd: (_ for _ in ()).throw(AssertionError("a tape load in a dry run"))))
        check(rc == 0 and not os.path.exists(led) and any("RETRO PLAN" in x for x in logs) and sum(1 for x in logs if "origin 2026-09-07, 2 complete weeks" in x) == 2, "a dry retro prints the plan and writes nothing: %s" % logs[:3])
        logs.clear()
        # a busy gate refuses
        busy = [{"pid": 1, "script": "t999_x", "rss_gb": 9.0, "cpu": 99.0, "children": 1, "idle_poller": False}]
        check(cmd_retro(True, "", **dict(kw, gate=lambda: busy)) == 5 and not os.path.exists(led) and seen["calls"] == 0, "a busy gate refuses before any engine call")
        logs.clear()
        rc = cmd_retro(True, "", **kw)
        rows = FL.read_ledger(led)
        kinds = [r["kind"] for r in rows]
        check(rc == 0 and kinds.count("plan") == 2 and kinds.count("identity") == 2 and kinds.count("week") == 2 * 2 * 2, "retro: 2 legs x (plan, identity, 2 weeks x 2 arms): %s %s" % (rc, {k: kinds.count(k) for k in set(kinds)}))
        pl = [r for r in rows if r["kind"] == "plan"][0]
        check(pl["origin"] == "2026-09-07" and pl["arms"] == ["x1.0", "x1.6"] and pl["core"] and pl["retro"] is True and pl["exact_twin"] is True and pl["seams"] == 0
              and {(f["arm"], f["side"]): (f["old"], f["new"]) for f in pl["fields"]} == {("x1.0", "buy"): (4, 4), ("x1.0", "sell"): (30, 30), ("x1.6", "buy"): (4, 6), ("x1.6", "sell"): (30, 48)}
              and pl["plan"].startswith(pl["leg"] + "@") and len(pl["family_sha"]) == 64 and pl["stop_out"] == 50.0, "the plan row: %s" % {k: pl[k] for k in ("origin", "arms", "fields", "stop_out")})
        ident = [r for r in rows if r["kind"] == "identity"][0]
        check(ident["identical"] and ident["prefix_identical"] and ident["week"] == "2026-09-07", "the identity record of the first week")
        wk = [r for r in rows if r["kind"] == "week" and r["leg"] == "FAM_ROBO_EURCAD"]
        ctl = {r["week"]: r for r in wk if r["arm"] == "x1.0"}
        arm = {r["week"]: r for r in wk if r["arm"] == "x1.6"}
        check(sorted(ctl) == ["2026-09-07", "2026-09-14"] and all(r["complete"] and r["retro"] for r in wk), "the complete weeks only, flagged retro")
        check(all(arm[w]["cycles"] < ctl[w]["cycles"] and arm[w]["trades"] < ctl[w]["trades"] for w in ctl), "the stub's wider step trades less in every week: %s vs %s" % ([arm[w]["cycles"] for w in arm], [ctl[w]["cycles"] for w in ctl]))
        check(all(ctl[w]["ticks"] > 0 for w in ctl) and sum(ctl[w]["ticks"] for w in ctl) == len(df2), "the ticks of the weeks add up to the tape: %s vs %d" % ([ctl[w]["ticks"] for w in ctl], len(df2)))
        check(all(r["floor_cum"] >= r["floor_week"] - 1e-6 for r in wk), "the floor since the origin is never below the floor of a week inside it")
        check(os.path.exists(rep) and "== 5. PREDICTIONS" in io.open(rep, encoding="utf-8").read() and io.open(rep, encoding="utf-8").read().splitlines()[1].startswith(PROV), "the report is written, its second line opens with the provenance word")
        # a second call finds everything in the ledger and runs no engine
        n_calls = seen["calls"]
        logs.clear()
        rc = cmd_retro(True, "", **kw)
        check(rc == 0 and seen["calls"] == n_calls and sum(1 for x in logs if "skipped" in x) == 2 and len(FL.read_ledger(led)) == len(rows), "resume: a finished plan is skipped without an engine call: %s" % logs[:2])
        # --week: the third week appears on the tape
        frame["df"] = df3
        logs.clear()
        wk_kw = dict(legs=fam, loader=loader, runner=runner, ref_runner=_stub_ref, gate=lambda: [], log=logs.append, ledger_path=led)
        check(cmd_week("2026-09-21", False, **wk_kw) == 0 and len(FL.read_ledger(led)) == len(rows), "a dry week writes nothing")
        rc = cmd_week("2026-09-21", True, **wk_kw)
        rows3 = FL.read_ledger(led)
        new = [r for r in rows3 if r.get("week") == "2026-09-21" and r["kind"] == "week"]
        check(rc == 0 and len(rows3) == len(rows) + 4 + 2 and len(new) == 4 and all(not r["retro"] for r in new), "week: two legs x two arms appended (and the tape row of the week for each leg), not flagged retro: %d" % len(new))
        check(any("earlier weeks recomputed and equal: 4" in x for x in logs), "week: the earlier weeks were recomputed and equal: %s" % logs[-2:])
        # the third week from a whole-tape run equals the week mode's row (retro and week agree)
        legd = {}
        wn = [w for w in leg_weeks(*tape_span(df3))[1] if w["complete"]]
        check([w["label"] for w in wn] == ["2026-09-07", "2026-09-14", "2026-09-21"], "the three complete weeks of the longer tape")
        res = compute_leg(fam[0], df3, mon, wn, runner, _stub_ref, piggy_floor, {"plan": plan_id("FAM_ROBO_EURCAD", sha256_file(fam[0]["family"]))}, 0.0, True, 50.0, True, lambda *_a: None)
        mine = {(r["week"], r["arm"]): r for r in res["rows"]}
        stored = {(r["week"], r["arm"]): r for r in rows3 if r["kind"] == "week" and r["leg"] == "FAM_ROBO_EURCAD"}
        check(all(not number_diffs(clean(mine[k]), stored[k]) for k in stored), "the row of a week from a whole-tape run equals the row of the week mode (prefix run)")
        # the weekly mode computes the floors of the NEW week only: the earlier weeks of its run carry None
        fl_calls = []
        res_f = compute_leg(fam[0], df3, mon, wn, runner, _stub_ref, lambda l, lo, hi, so: fl_calls.append((lo, hi)) or 7.0, {"plan": "p"}, 0.0, False, 50.0, False, lambda *_a: None, floors_for={"2026-09-21"})
        fw = {(r["week"], r["arm"]): r for r in res_f["rows"]}
        check(fw[("2026-09-21", "x1.0")]["floor_cum"] == 7.0 and fw[("2026-09-21", "x1.6")]["floor_week"] == 7.0 and fw[("2026-09-14", "x1.0")]["floor_cum"] is None and fw[("2026-09-07", "x1.6")]["floor_week"] is None
              and len(fl_calls) == 4 and res_f["identity"] is None, "floors_for: only the named week gets its floors (two per arm), the others None: %d calls" % len(fl_calls))
        # drift: the same week again with a moved engine is a conflict
        seen["bump"] = 0.5
        logs.clear()
        rc = cmd_week("2026-09-21", True, **wk_kw)
        check(rc == 3 and any("CONFLICT (drift)" in x for x in logs), "drift: an earlier week that no longer reproduces is a conflict (rc 3): %s" % logs[-2:])
        seen["bump"] = 0.0
        # no plan, a changed family file, a tape that no longer reaches the origin, an incomplete week
        logs.clear()
        other = dict(fam[0], family=os.path.join(td, "live_family_other.json"))
        io.open(other["family"], "w", encoding="utf-8").write(json.dumps(dict(fam[0]["cfg"], magic=7)))
        check(cmd_week("2026-09-21", True, **dict(wk_kw, legs=[other])) == 4 and any("no plan for the current family file" in x for x in logs), "a changed family file has no plan: named and skipped")
        logs.clear()
        frame["df"] = _stub_df(mon + 2 * WEEK_H + 5.0 / 60.0, mon + 3 * WEEK_H - 48.0)
        check(cmd_week("2026-09-21", True, **wk_kw) == 4 and sum(1 for x in logs if "after the plan's origin" in x) == 2, "retention: a tape that starts after the origin is named")
        frame["df"] = _stub_df(mon, mon + 2 * WEEK_H + 60.0)
        logs.clear()
        check(cmd_week("2026-09-21", True, **wk_kw) == 4 and sum(1 for x in logs if "is not complete on the tape" in x) == 2, "an incomplete week is named and skipped")
        check(cmd_week("2026-09-22", True, **wk_kw) == 2, "a week label that is not a Monday is refused")
        frame["df"] = df3
        # a failed identity: the existing static twin disagrees -> the plan and the identity are written, NO week rows
        led2 = os.path.join(td, "l2.jsonl")
        logs.clear()
        rc = cmd_retro(True, "FAM_ROBO_EURCAD", **dict(kw, ledger_path=led2, report_path=os.path.join(td, "r2.txt"), ref_runner=lambda d, c: _stub_runner(d, c, bump=1.0)["rows"]))
        r2 = FL.read_ledger(led2)
        check(rc == 4 and [r["kind"] for r in r2].count("week") == 0 and [r["kind"] for r in r2].count("identity") == 1 and not r2[1]["identical"], "identity FAILED: no week row is written (rc 4)")
        # --leg selects
        led3 = os.path.join(td, "l3.jsonl")
        cmd_retro(True, "FAM_ROBO_NZDCHF", **dict(kw, ledger_path=led3, report_path=os.path.join(td, "r3.txt")))
        check({r["leg"] for r in FL.read_ledger(led3)} == {"FAM_ROBO_NZDCHF"}, "--leg selects the named leg only")
        # the mini-run
        probe = lambda d, cfg: {s: {"pips": float(effective_side(cfg, s)[STEP_FIELD])} for s in ("buy", "sell")}          # noqa: E731
        led4, mlogs = os.path.join(td, "l4.jsonl"), []
        mk = dict(legs=fam, loader=loader, runner=runner, ref_runner=_stub_ref, prober=probe, gate=lambda: [], ledger_path=led4, report_path=os.path.join(td, "m.txt"), log=mlogs.append, core=CORE_EXPECT)
        rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", **mk)
        mr = FL.read_ledger(led4)
        check(rc == 0 and len(mr) == 1 and mr[0]["kind"] == "mini" and mr[0]["identical"] and mr[0]["fired"] and mr[0]["differs"] and mr[0]["judged_ok"] and mr[0]["prefix_identical"] is True and mr[0]["core_ok"], "the mini-run is judged OK: %s" % mr)
        txt = io.open(os.path.join(td, "m.txt"), encoding="utf-8").read()
        check("MINI-RUN JUDGED OK" in txt and "buy 4 -> 6 (x1.50 realised)" in txt and "sell 30 -> 48 (x1.60 realised)" in txt and "cycles closed" in txt and "engine minutes" in txt and txt.splitlines()[1].startswith(PROV), "the mini report: %s" % txt[:300])
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", **dict(mk, core="deadbeef", ledger_path=os.path.join(td, "l5.jsonl"))) == 1, "a wrong core stamp fails the judgement")
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", **dict(mk, ref_runner=lambda d, c: _stub_runner(d, c, bump=1.0)["rows"], ledger_path=os.path.join(td, "l6.jsonl"))) == 1, "(36) fails when the existing static twin disagrees")
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", **dict(mk, prober=lambda d, c: probe(d, patched_cfg(fam[0]["cfg"], 1.0)[0]), ledger_path=os.path.join(td, "l7.jsonl"))) == 1, "the patch did not fire when the x1.6 arm's first add sits at the old step")
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", **dict(mk, prober=lambda d, c: {}, ledger_path=os.path.join(td, "l8.jsonl"))) == 1, "a side never seen with two positions is not a fired patch")
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", **dict(mk, runner=lambda d, c: _stub_runner(d, fam[0]["cfg"]), ledger_path=os.path.join(td, "l9.jsonl"))) == 1, "an x1.6 arm identical to the control fails (the lever must change the cycles)")
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", **dict(mk, gate=lambda: busy, ledger_path=os.path.join(td, "l10.jsonl"))) == 5, "the mini-run obeys the gate")
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-08", **mk) == 2 and cmd_mini("FAM_ROBO_EURCAD", "2026-10-12", **mk) == 2 and cmd_mini("NOPE", "2026-09-07", **mk) == 2, "a day that is not a Monday, a week that is not on the tape, an unknown leg: refused")
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-21", **dict(mk, ledger_path=os.path.join(td, "l11.jsonl"))) == 0, "the last week of the tape has no longer run: the prefix judgement is skipped, the rest holds")


def _t_flows2(check, near) -> None:
    import tempfile
    mon = h_of_label("2026-09-07")
    with tempfile.TemporaryDirectory() as td:
        fam = []
        for nm, sym in (("FAM_ROBO_EURCAD", "EURCAD"), ("FAM_ROBO_NZDCHF", "NZDCHF")):
            path = os.path.join(td, "live_family_%s.json" % nm.lower())
            cfg = _fake_cfg(sym)
            io.open(path, "w", encoding="utf-8").write(json.dumps(cfg))
            fam.append({"name": nm, "broker": "robo", "pair": sym, "family": path, "cfg": cfg, "state_dir": cfg["state_dir"], "active": True, "scored": nm in SCORED, "steps": step_table(cfg, 1.6), "take": {"buy": 25, "sell": 5}})
        df2 = _stub_df(mon, mon + 2 * WEEK_H - 48.0)
        frame, seen, logs = {"df": df2}, {"calls": 0, "thr": 10 ** 9}, []

        def runner(d, cfg):
            seen["calls"] += 1
            return _stub_runner(d, cfg, bump=0.5 if len(d) > seen["thr"] else 0.0)

        def info(sd):
            a, b = tape_span(frame["df"])
            return {"first_h": a, "last_h": b, "ticks": len(frame["df"]), "files": 1}
        base = dict(legs=fam, loader=lambda sd: (frame["df"], {"seams": 0, "zero_records": 0}), runner=runner, ref_runner=_stub_ref, gate=lambda: [], log=logs.append)
        kw = dict(base, info=info, twin_of=lambda n: None, report_path=os.path.join(td, "r.txt"))
        # a prefix break alone (the week-only run equals the static twin, the whole-tape run disagrees before the week end) writes no week row either
        led = os.path.join(td, "a.jsonl")
        seen["thr"] = 300
        rc = cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led, **kw)
        r = FL.read_ledger(led)
        idr = [x for x in r if x["kind"] == "identity"][0]
        check(rc == 4 and idr["identical"] and not idr["prefix_identical"] and not [x for x in r if x["kind"] == "week"], "retro: identity holds but the prefix breaks -> no week row, rc 4: %s %s" % (rc, idr))
        seen["thr"] = 10 ** 9
        # the memory cap stops after the leg that passed it, the rest is for the next call
        led = os.path.join(td, "b.jsonl")
        g = globals()
        real_peak = g["peak_rss_gb"]
        try:
            g["peak_rss_gb"] = lambda: 99.0
            logs.clear()
            rc = cmd_retro(True, "", ledger_path=led, **kw)
        finally:
            g["peak_rss_gb"] = real_peak
        legs_done = {x["leg"] for x in FL.read_ledger(led) if x["kind"] == "plan"}
        check(rc == 6 and legs_done == {"FAM_ROBO_EURCAD"} and any("STOP: the process peak 99.0 GB passed the cap of 10 GB" in x for x in logs), "retro: the memory cap stops after the first leg (rc 6): %s %s" % (rc, legs_done))
        # a ledger that lacks ONE week row is not finished: the leg is recomputed and the row comes back
        led = os.path.join(td, "c.jsonl")
        cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led, **kw)
        full = FL.read_ledger(led)
        kept = [x for x in full if not (x["kind"] == "week" and x["week"] == "2026-09-14" and x["arm"] == "x1.6")]
        io.open(led, "w", encoding="utf-8", newline="").write("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in kept))
        n0 = seen["calls"]
        logs.clear()
        rc = cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led, **kw)
        check(rc == 0 and seen["calls"] > n0 and len(FL.read_ledger(led)) == len(full) and not any("skipped" in x for x in logs), "retro: a ledger short of one week row is recomputed and completed: %s" % logs[:3])
        # --week: the week is complete at Friday 20:00 sharp; a week before the origin is named; only the new week's floors are computed
        frame["df"] = _stub_df(mon, mon + 2 * WEEK_H + COMPLETE_H + 0.1)
        counted = []
        wkw = dict(base, ledger_path=led, floor_fn=lambda l, lo, hi, so: counted.append((lo, hi)) or 1.0)
        logs.clear()
        rc = cmd_week("2026-09-21", True, **dict(wkw, legs=[fam[0]]))
        new = [x for x in FL.read_ledger(led) if x.get("week") == "2026-09-21" and x["kind"] == "week"]
        check(rc == 0 and len(new) == 2 and len(counted) == 4, "week: complete at Friday 20:00 exactly; two floors per arm for the new week only: rc %s, rows %d, floor calls %d, %s" % (rc, len(new), len(counted), logs[-2:]))
        frame["df"] = _stub_df(mon, mon + 2 * WEEK_H + COMPLETE_H - 0.6)
        logs.clear()
        check(cmd_week("2026-09-28", True, **dict(wkw, legs=[fam[0]])) == 4 and any("is not complete on the tape" in x for x in logs), "week: a week the tape has not reached is skipped")
        logs.clear()
        check(cmd_week("2026-08-31", True, **dict(wkw, legs=[fam[0]])) == 0 and any("is before the plan's origin" in x for x in logs) and not [x for x in FL.read_ledger(led) if x.get("week") == "2026-08-31"], "week: before the origin is named, nothing written")
        # the mini-run at the edges of the whole-week rule
        mk = dict(legs=fam, runner=runner, ref_runner=_stub_ref, prober=lambda d, c: {s: {"pips": float(effective_side(c, s)[STEP_FIELD])} for s in ("buy", "sell")}, gate=lambda: [], log=logs.append, core=CORE_EXPECT,
                  report_path=None)
        for tag, first, last, want in (("a first tick at Monday 06:00 sharp", mon + 6.0, mon + WEEK_H, 0), ("a first tick just after Monday 06:00", mon + 6.5, mon + WEEK_H, 2),
                                       ("a last tick at Friday 20:00 sharp", mon, mon + COMPLETE_H + 0.1, 0), ("a last tick before Friday 20:00", mon, mon + COMPLETE_H - 0.1, 2)):
            d = _stub_df(first, last)
            rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", loader=lambda sd, d=d: (d, {"seams": 0, "zero_records": 0}), ledger_path=os.path.join(td, "m_%d.jsonl" % len(tag)), **mk)
            check(rc == want, "mini: %s -> rc %s (wanted %s)" % (tag, rc, want))
        # both arms must have traded
        none = lambda d, c: dict(_stub_runner(d, c), rows=[])                        # noqa: E731
        led_m = os.path.join(td, "mm.jsonl")
        rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", loader=lambda sd: (df2, {"seams": 0, "zero_records": 0}), ledger_path=led_m,
                      **dict(mk, runner=lambda d, c: _stub_runner(d, c) if effective_side(c, "buy")[STEP_FIELD] == 4 else none(d, c), ref_runner=_stub_ref))
        mrow = FL.read_ledger(led_m)[0]
        check(rc == 1 and mrow["n_test"] == 0 and mrow["differs"] and mrow["identical"] and mrow["fired"] and not mrow["judged_ok"], "mini: an arm that never traded fails the judgement alone: %s" % mrow)
        # the row of a good mini-run, field by field; the last week of a tape has no longer run for the prefix judgement
        led_g = os.path.join(td, "mg.jsonl")
        rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-14", loader=lambda sd: (df2, {"seams": 0, "zero_records": 0}), ledger_path=led_g, now=12345.6, **mk)
        gr = FL.read_ledger(led_g)[0]
        check(rc == 0 and gr["prefix_identical"] is None and gr["n_ref"] == gr["n_arm"] and gr["n_test"] < gr["n_arm"] and gr["ticks"] == 240 and gr["written"] == 12345.6 and gr["core"] == CORE_EXPECT and gr["core_ok"]
              and gr["secs"] == 0.02 and gr["us_per_tick"] > 0 and gr["leg"] == "FAM_ROBO_EURCAD" and gr["week"] == "2026-09-14" and gr["plan"].startswith("FAM_ROBO_EURCAD@") and gr["first_diff"] is None, "mini row: %s" % gr)
        check(FL.read_ledger(led_g)[0]["plan"] == plan_id("FAM_ROBO_EURCAD", sha256_file(fam[0]["family"])), "mini row: the plan id of the family file")
        led_d = os.path.join(td, "md.jsonl")
        cmd_mini("FAM_ROBO_EURCAD", "2026-09-14", loader=lambda sd: (df2, {"seams": 0, "zero_records": 0}), ledger_path=led_d, deposit=2500.0, **mk)
        check(FL.read_ledger(led_d)[0]["plan"].endswith("+d2500"), "mini row: an explicit deposit is part of the plan id")


def _t_report(check, near) -> None:
    plan = {"kind": "plan", "plan": "FAM_ROBO_EURCAD@abc", "leg": "FAM_ROBO_EURCAD", "pair": "EURCAD", "broker": "robo", "origin": "2026-09-07", "tape_first_h": h_of_label("2026-09-07"), "tape_last_h": h_of_label("2026-09-25"),
            "ticks": 1000, "seams": 0, "scored": True, "exact_twin": True, "core": CORE_EXPECT,
            "fields": [{"arm": a, "side": s, "field": STEP_FIELD, "old": o, "new": n, "mult": round(n / o, 4)} for a in ("x1.0", "x1.6") for s, o, n in (("buy", 4, 4 if a == "x1.0" else 6), ("sell", 30, 30 if a == "x1.0" else 48))]}
    plan["engine_seconds"] = {"x1.0": 40.0, "x1.6": 20.0}
    rows = [plan, _wk(week="2026-10-12"), _wk(week="2026-10-12", arm="x1.6", cycles=7, closed=60.0, trades=70), _wk(week="2026-10-19"), _wk(week="2026-10-19", arm="x1.6", cycles=8, closed=80.0, trades=75, oldest_open_d=None, open_cycles=0)]
    txt = render_report(rows, "01.01.2026 00:00:00", "python -X utf8 scripts/t617_shadow_twin.py --retro --run", "heavy gate: nobody else is counting")
    ls = txt.splitlines()
    check(ls[1].startswith(PROV + ": written 01.01.2026 00:00:00 (by date) by `python") and "core 41c36b9f" in ls[1], "the provenance line is the second line and names the command and the core")
    for need in ("== 1. THE LEGS", "== 2. THE WEEKS, PAIRED PER LEG", "== 3. WHOLE WINDOW PER LEG", "== 4. THE SEGMENTS", "== 5. PREDICTIONS (36)-(39)", "== 6. TYPED CAVEATS", "buy 4 -> 6 (x1.50)", "sell 30 -> 48 (x1.60)",
                 "ГРАНИЦА КОРПУСА", "DEBT T-617", "heavy gate: nobody else is counting", "2026-10-12", "2026-10-19", "trades", "cycles closed ctl", "КНИГА ИЗДЕРЖЕК", "control", "x1.6"):
        check(need in txt, "the report carries %r" % need)
    check("-> HIT" in txt or "-> MISS" in txt or "NOT SCORABLE" in txt, "the predictions are scored in the report")
    fwd = [{"kind": "obs", "scored": True, "bot": "FAM_ROBO_EURCAD", "week": "2026-10-12", "cycles": 5}, {"kind": "pred", "bot": "FAM_ROBO_EURCAD", "week": "2026-10-12", "cycles_p5": 4, "cycles_p95": 83},
           {"kind": "obs", "scored": False, "bot": "FAM_ROBO_EURCAD", "week": "2026-10-19", "cycles": 99}, {"kind": "obs", "scored": True, "bot": "OTHER", "week": "2026-10-12", "cycles": 7}]
    fl = forward_lines(rows, fwd)
    check(len(fl) == 2 and fl[1].startswith("  FAM_ROBO_EURCAD  2026-10-12  live bot closed   5 cycles (frozen band 4..83), x1.0 shadow  10 (shadow/live 2.00), x1.6 shadow   7"), "forward_lines by hand: %s" % fl)
    check(forward_lines(rows, [])[1] == "  no live count (heartbeats or forward ledger) overlaps the shadow weeks" and "== 4b." in render_report(rows, "n", "c", forward=fwd) and "no live count (heartbeats or forward ledger)" in render_report(rows, "n", "c"),
          "forward_lines: an empty overlap is said, the section is in the report")
    cl = cost_lines(rows)
    check(cl[0].startswith("== 7. COST OF THE ENGINE") and "1000 ticks,  2 weeks: engine seconds x1.0 40.0, x1.6 20.0 = 30000.00 microseconds a tick; one leg-week of both arms 0.50 engine minutes; the week-mode re-run at week 2: 1.0 engine minutes" in cl[1]
          and "all legs: one leg-week of both arms 0.50 engine minutes in all" in cl[2] and len(cl) == 3 and cost_lines([plan, _wk()])[1].count(" 1 weeks") == 1 and "== 7. COST" in txt and txt.rstrip().splitlines()[-1].startswith("  all legs"),
          "the cost section by hand (60 s over 2 weeks and 1000 ticks): %s" % cl)
    check(len(cost_lines([dict(plan, engine_seconds=None), _wk()])) == 2, "a plan without engine seconds adds no leg line")
    pl2 = dict(plan, gates={"x1.0": {"short": {"fo_vol": 5}, "long": {}}, "x1.6": {"short": {"fo_vol": 4}, "long": {}}})
    t2 = render_report([pl2] + rows[1:], "n", "c")
    check("FREE-MARGIN gate x1.0 0, x1.6 0 (never bound" in t2 and "THE GATE BOUND" not in t2 and '{"fo_vol": 5}' in t2, "a vol-filter denial is not the free-margin gate: %s" % [x for x in t2.splitlines() if "gate denials" in x])
    pl4 = dict(plan, gates={"x1.0": {"short": {"add_margin_gate": 5}, "long": {}}, "x1.6": {"short": {}, "long": {}}}, usd10k_units=1617000.0)
    check("re-run `--retro --run --leg FAM_ROBO_EURCAD --deposit N`, 10 000 dollars = 1617000 units of the quote currency" in render_report([pl4] + rows[1:], "n", "c"), "the gate-bound line names the dollar-equivalent deposit")
    pl3 = dict(plan, gates={"x1.0": {"short": {"fo_margin_gate": 5}, "long": {}}, "x1.6": {"short": {}, "long": {}}})
    check("THE GATE BOUND" in render_report([pl3] + rows[1:], "n", "c"), "a free-margin denial in either arm is flagged")
    forbidden = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    a3, a4 = [i for i, x in enumerate(ls) if x.startswith("== 3.")][0], [i for i, x in enumerate(ls) if x.startswith("== 4.")][0]
    hits = [i for i, x in enumerate(ls) if forbidden in x]
    check(hits and all(a3 < i < a4 for i in hits), "the income-over-floor phrase appears only inside the table of the project's helper (section 3): %s" % hits)
    vb = verdict_block("FAM_ROBO_EURCAD", paired(rows)["FAM_ROBO_EURCAD"])
    check(any("контроль:" in x and "закрытый 200" in x for x in vb) or any("закрытый" in x for x in vb), "verdict_table renders the whole-window table: %s" % vb[:6])
    check(verdict_block("X", []) == [], "no pairs, no table")
    wt = week_table("L", paired(rows)["FAM_ROBO_EURCAD"])
    check(len(wt) == 3 and wt[1].startswith("2026-10-12  |") and "100.0     60.0     -40.0" in wt[1] and "-5.0     -5.0      +0.0" in wt[1] and "|         100   70 |" in wt[1]
          and "|         2.0m  2.0m |" in wt[1] and "|       500      500 |" in wt[1] and wt[1].endswith("| lower / lower | -"), "the weekly table, line by hand (no tape row: the age runs to Monday and says so with an m): %s" % wt[1])
    check(wt[2].startswith("2026-10-19  |") and "80.0     -20.0" in wt[2] and wt[2].endswith("| lower / lower | -") and "2.0m     -" in wt[2], "the weekly table, second week: %s" % wt[2])
    check("weeks 2; arm against control, count of weeks lower / tied / higher: cycles 2 / 0 / 0, closed profit 2 / 0 / 0, trades 2 / 0 / 0, floor of the week 0 / 2 / 0, cycles opened in the week 0 / 2 / 0" in txt,
          "the count line of section 2 by hand: %s" % [x for x in ls if x.startswith("   weeks")])
    exp = ["\u043a\u043e\u043d\u0442\u0440\u043e\u043b\u044c: \u043b\u0438\u043a\u0432\u0438\u0434\u0430\u0446\u0438\u044f 150, \u0437\u0430\u043a\u0440\u044b\u0442\u044b\u0439 200, \u0442\u0435\u0440\u043c\u0438\u043d\u0430\u043b -50 (\u0432\u043e\u0437\u0440\u0430\u0441\u0442 2 \u0434\u043d), \u043f\u043e\u043b 600, "]
    check(any(x.startswith(exp[0]) and x.endswith("\u0446\u0438\u043a\u043b\u043e\u0432 20, \u0441\u0434\u0435\u043b\u043e\u043a 200") for x in vb), "verdict_table control line by hand (closed 200 = 100 + 100, mark -50, floor 600, 20 cycles, 200 trades): %s" % [x for x in vb if "600" in x])
    check(any(x.startswith("x1.6 ") and " 90 " in x and " 600 " in x and " 15 " in x and " 145 " in x and " 140 " in x and "-60 (-40.0%)" in x for x in vb), "verdict_table arm line by hand (liquidation 90 = 140 - 50... closed 140, no open cycle at the end, 15 cycles, 145 trades): %s" % [x for x in vb if x.startswith("x1.6")])


def _t_commands(check, near) -> None:
    import tempfile
    cfg = _fake_cfg("EURCAD")
    with tempfile.TemporaryDirectory() as td:
        fam = os.path.join(td, "live_family_robo_eurcad.json")
        io.open(fam, "w", encoding="utf-8").write(json.dumps(cfg))
        legs = [{"name": "A", "broker": "robo", "pair": "EURCAD", "active": True, "scored": True, "steps": step_table(cfg, 1.6), "take": {"buy": 25, "sell": 5}, "family": fam, "state_dir": "x", "why_not": ""},
                {"name": "B", "error": "boom", "active": False},
                {"name": "C", "broker": "alfa", "pair": "AUDCAD", "active": False, "scored": False, "steps": step_table(cfg, 1.6), "take": {}, "family": fam, "state_dir": "y", "why_not": "on landing"},
                {"name": "D", "broker": "alfa", "pair": "USDJPY", "active": True, "scored": False, "steps": step_table(cfg, 1.6), "take": {}, "family": fam, "state_dir": "z", "why_not": ""}]
        first = h_of_label("2026-09-07") + 0.1
        lg = []
        rc = cmd_legs(legs, info=lambda sd: None if sd == "z" else {"first_h": first, "last_h": first + 2 * WEEK_H + 117.0, "ticks": 6000000, "files": 3}, log=lg.append)
        txt = "\n".join(lg)
        check(rc == 0 and "T-617 LEGS" in lg[0] and "active legs: 2" in lg[-1], "cmd_legs: the header and the count of active legs")
        a_line = [i for i, x in enumerate(lg) if x.startswith("  A ")][0]
        check("ACTIVE  SCORED" in lg[a_line] and "buy 4 -> 6 (x1.50); sell 30 -> 48 (x1.60)" in lg[a_line + 1] and "tape 2026-09-07 .. 2026-09-25, 6000000 ticks in 3 files" in lg[a_line + 1]
              and "origin 2026-09-07, complete weeks 3" in lg[a_line + 1] and "engine ~0.8 min" in lg[a_line + 1] and "take held {'buy': 25, 'sell': 5}" in lg[a_line + 1], "cmd_legs: an active leg with its steps, tape, origin, weeks and cost: %s" % lg[a_line + 1])
        check("ERROR boom" in txt and "no (on landing)" in txt and "tape unreadable" in txt and txt.count("ACTIVE") == 2, "cmd_legs: an error row, the reason an inactive leg is out, an unreadable tape: %s" % txt[-300:])
        pl = lines_of_plan([legs[0]], info=lambda sd: {"first_h": first, "last_h": first + 2 * WEEK_H + 117.0, "ticks": 3000000, "files": 1})
        check(len(pl) == 1 and "origin 2026-09-07, 3 complete weeks, 3000000 ticks: ~0.4 engine minutes" in pl[0], "lines_of_plan: %s" % pl)
        # cmd_score: the ledger only
        led = os.path.join(td, "l.jsonl")
        append_rows([_wk(), _wk(arm="x1.6", cycles=7, closed=60.0, trades=80)], led)
        out, wpath = [], os.path.join(td, "score.txt")
        rc = cmd_score(led, write=wpath, log=out.append, command="cmd")
        body = io.open(wpath, encoding="utf-8").read()
        check(rc == 0 and body.splitlines()[1].startswith(PROV + ": written ") and "(37)" in body and "(39)" in body and "SEGMENTS" in body and "by `cmd`" in body and out and out[0] == body, "cmd_score writes the report with the provenance line")
        check("from docs/data/shadow_ledger.jsonl (2 rows)" in body and "(36) the x1.0 twin reproduces" in body and "-> NOT SCORABLE" in body and "scored set (1 of 5 legs present)" in body and "-> HIT" in body,
              "cmd_score: the row count, the verdict of each prediction and its details: %s" % body[:600])
        cmd_score(led, write=None, log=out.append)
        check(sorted(os.listdir(td)) == ["l.jsonl", "live_family_robo_eurcad.json", "score.txt"], "cmd_score without a path writes no file")
        # main routes every command with its arguments
        g = globals()
        saved = {k: g[k] for k in ("cmd_legs", "cmd_mini", "cmd_retro", "cmd_week", "cmd_score", "cmd_report", "cmd_supersede", "cmd_backfill")}
        calls = []
        try:
            g["cmd_report"] = lambda *a, **k: calls.append(("report", a, k)) or 0
            g["cmd_supersede"] = lambda *a, **k: calls.append(("supersede", a, k)) or 0
            g["cmd_backfill"] = lambda *a, **k: calls.append(("backfill", a, k)) or 0
            g["cmd_legs"] = lambda *a, **k: calls.append(("legs", a, k)) or 0
            g["cmd_mini"] = lambda *a, **k: calls.append(("mini", a, k)) or 0
            g["cmd_retro"] = lambda *a, **k: calls.append(("retro", a, k)) or 0
            g["cmd_week"] = lambda *a, **k: calls.append(("week", a, k)) or 0
            g["cmd_score"] = lambda *a, **k: calls.append(("score", a, k)) or 0
            ap_out = io.StringIO()
            real_stdout, sys.stdout = sys.stdout, ap_out
            try:
                rcs = [main(["--legs"]), main(["--mini"]), main(["--mini", "--leg", "X,Y", "--mini-week", "2026-10-05"]), main(["--retro"]), main(["--retro", "--run", "--leg", "A,B", "--deposit", "5000.5"]),
                       main(["--week", "2026-10-26"]), main(["--week", "2026-10-26", "--run", "--leg", "A"]), main(["--score"]), main(["--score", "--no-write"]), main(["--report"]), main(["--report", "--no-write"]), main(["--mini", "--deposit", "700"]), main(["--supersede"]), main(["--backfill", "--leg", "A"]), main([])]
            finally:
                sys.stdout = real_stdout
        finally:
            g.update(saved)
        check(rcs == [0] * 15 and [c[0] for c in calls] == ["legs", "mini", "mini", "retro", "retro", "week", "week", "score", "score", "report", "report", "mini", "supersede", "backfill"], "main: every command is routed once, the empty line prints help: %s" % [c[0] for c in calls])
        check(calls[1][1] == ("FAM_ROBO_EURCAD", "2026-10-12") and calls[2][1] == ("X", "2026-10-05") and calls[1][2]["deposit"] is None, "main: --mini takes the first leg and the week, the defaults are Robo EURCAD 2026-10-12")
        check(calls[3][1] == (False, "") and calls[4][1] == (True, "A,B") and calls[4][2]["deposit"] == 5000.5 and calls[3][2]["deposit"] is None, "main: --retro with and without --run, the leg list and the deposit")
        check("runner" not in calls[4][2] and "deposit" not in calls[6][2] and calls[11][2]["deposit"] == 700.0, "main: the deposit travels in the leg, --week reads it from the plan")
        check(calls[1][2]["dollar_default"] is True and calls[4][2]["dollar_default"] is True and calls[3][2]["dollar_default"] is True and calls[13][2] == {"only": "A"} and calls[12][1] == (), "main: the command line gives a leg without a plan the dollar deposit; --supersede and --backfill are routed")
        check(calls[5][1] == ("2026-10-26", False) and calls[6][1] == ("2026-10-26", True) and calls[6][2]["only"] == "A" and calls[7][2]["write"] == SCORE_REPORT and calls[8][2]["write"] is None, "main: --week, --run, --leg, --score and --no-write")
        check(calls[9][2]["report_path"] == REPORT and calls[10][2]["report_path"] is None, "main: --report writes the retro report unless --no-write")
        led_r = os.path.join(td, "r.jsonl")
        append_rows([_wk(), _wk(arm="x1.6", cycles=7)], led_r)
        outr, rp = [], os.path.join(td, "rep.txt")
        check(cmd_report(led_r, rp, log=outr.append, command="cmd") == 0 and io.open(rp, encoding="utf-8").read().splitlines()[1].startswith(PROV + ": written ") and "by `cmd`" in io.open(rp, encoding="utf-8").read()
              and outr and outr[0].startswith("report: ") and cmd_report(led_r, None, log=outr.append) == 0, "cmd_report renders from the ledger alone, with or without a file")
        check("--run" in ap_out.getvalue() and "--retro" in ap_out.getvalue(), "main: no command prints the usage")


def _mk_legs(td, specs) -> list:
    """Active stand-in legs with a real family file each: specs = [(name, pair, broker)]."""
    out = []
    for nm, sym, br in specs:
        path = os.path.join(td, "live_family_%s.json" % nm.lower())
        cfg = _fake_cfg(sym, login=67204755 if br == "robo" else 2000125748)
        io.open(path, "w", encoding="utf-8").write(json.dumps(cfg))
        out.append({"name": nm, "broker": br, "pair": sym, "family": path, "cfg": cfg, "state_dir": cfg["state_dir"], "active": True, "scored": nm in SCORED, "steps": step_table(cfg, 1.6), "take": {"buy": 25, "sell": 5}})
    return out


def _t_more(check, near) -> None:
    import tempfile
    # ---- identity_check: the first difference of the prefix, the counts, the order, a close at the week end on the arm side
    r0 = {"side": "L", "t_open": 990.0, "t_close": 1000.0, "levels": 2, "closed": True, "profit": 10.0}
    r1 = {"side": "L", "t_open": 1090.0, "t_close": 1110.0, "levels": 12, "closed": True, "profit": -4.0}
    edge = {"side": "S", "t_open": 1100.0, "t_close": 1168.0, "levels": 1, "closed": True, "profit": 2.0, "reason": "tp"}
    base, w1 = [r0, r1], 1168.0
    a = identity_check(base, [dict(r0), dict(r1, profit=r1["profit"] + 1.0)], base, w1)
    check(a["first_diff"] == 1 and a["prefix_first_diff"] == 1 and not a["identical"] and not a["prefix_identical"], "identity_check names the first difference of both comparisons: %s" % a)
    b = identity_check(base, base + [edge], base, w1)
    check(b["n_ref"] == 2 and b["n_arm"] == 3 and not b["identical"] and b["prefix_identical"] and b["prefix_n"] == 2, "identity_check: the reference and the arm are counted apart, a close at the week end is not before it (arm side): %s" % b)
    c = identity_check(base, base, [r0], w1)
    check(c["prefix_n"] == 2 and not c["prefix_identical"] and c["identical"], "identity_check: the prefix count is the arm's: %s" % c)
    check(identity_check(base, base, [r1, r0], w1)["prefix_identical"], "identity_check: the long run is compared in time order")
    # ---- small aggregation edges
    check(week_rows_of([{"kind": "mini", "complete": True, "leg": "L", "plan": "p"}, {"kind": "plan", "complete": True, "leg": "L", "plan": "p"}, _wk()]) == [_wk()], "week_rows_of: week rows only")
    check(cmp3(5.0, 0.0) == "higher" and cmp3(0.0, 5.0) == "lower" and cmp3(-5.0, 0.0) == "lower", "cmp3 against a zero control")
    check(max_cycle_age([_wk(oldest_open_d=0.0, longest_closed_d=None)]) == [(0.0, "FAM_ROBO_EURCAD", "x1.0", "2026-10-12", "open at the week end")], "max_cycle_age sees an age of zero")
    # ---- compute_leg: the gates and seconds of EACH arm, the complete flag of each week, the identity on the first week's ticks
    mon = h_of_label("2026-09-07")
    df2 = _stub_df(mon, mon + 2 * WEEK_H - 48.0)
    leg = {"name": "FAM_ROBO_EURCAD", "broker": "robo", "pair": "EURCAD", "cfg": _fake_cfg("EURCAD")}

    def rg(d, c):
        r = _stub_runner(d, c)
        four = effective_side(c, "buy")[STEP_FIELD] == 4
        r["gates"] = {"short": {"fo_vol": 1 if four else 2}, "long": {}}
        r["seconds"] = 0.5 if four else 0.25
        return r
    weeks = [{"w0": mon, "w1": mon + WEEK_H, "label": "2026-09-07", "complete": True}, {"w0": mon + WEEK_H, "w1": mon + 2 * WEEK_H, "label": "2026-09-14", "complete": False}]
    res = compute_leg(leg, df2, mon, weeks, rg, _stub_ref, lambda *a: 1.0, {"plan": "p"}, 7.0, False, 50.0, True, lambda *_a: None)
    check(res["gates"] == {"x1.0": {"short": {"fo_vol": 1}, "long": {}}, "x1.6": {"short": {"fo_vol": 2}, "long": {}}} and res["secs"] == {"x1.0": 0.5, "x1.6": 0.25}, "compute_leg keeps the gates and seconds of each arm: %s" % res["gates"])
    ctl_rows = [r for r in res["rows"] if r["arm"] == "x1.0"]
    check([r["complete"] for r in ctl_rows] == [True, False] and all(r["written"] == 7.0 and r["retro"] is False and r["plan"] == "p" and r["ticks"] == 240 for r in ctl_rows) and res["identity"]["ticks"] == 240 and len(df2) == 480,
          "compute_leg: the complete flag of each week, the ticks of a week (and of the identity week, not of the slice): %s" % [(r["complete"], r["ticks"]) for r in ctl_rows])
    # ---- the active plan of a leg
    def mkplan(lg, pid_, written, deposit=None, scored=True):
        return {"kind": "plan", "leg": lg, "plan": pid_, "pair": "EURCAD", "broker": "robo", "origin": "2026-09-07", "tape_first_h": h_of_label("2026-09-07"), "tape_last_h": h_of_label("2026-09-25"), "ticks": 1000, "seams": 0,
                "scored": scored, "exact_twin": True, "core": CORE_EXPECT, "written": written, "fields": [], "deposit": deposit, "usd10k_units": 14156.0}
    pa = mkplan("L", "L@aaaa", 100.0)
    pb = mkplan("L", "L@aaaa+d2500", 200.0, 2500.0)
    pc = mkplan("M", "M@bbbb", 50.0)
    wa = [dict(_wk("L", "2026-10-12", "x1.0", closed=100.0), plan="L@aaaa"), dict(_wk("L", "2026-10-12", "x1.6", closed=90.0), plan="L@aaaa")]
    wb = [dict(_wk("L", "2026-10-12", "x1.0", closed=50.0), plan="L@aaaa+d2500"), dict(_wk("L", "2026-10-12", "x1.6", closed=40.0), plan="L@aaaa+d2500")]
    rws = [pa, pb, pc] + wa + wb
    check(active_plans(rws) == {"L": pb} and active_plans([pa, pb] + wa) == {"L": pa} and active_plans([pa, pb]) == {}, "active_plans: the latest plan of a leg that has week rows, none without rows")
    check([r["closed"] for r in week_rows_of(rws)] == [50.0, 40.0] and paired(rws)["L"][0][1]["closed"] == 50.0, "the rows of a superseded plan are not read")
    check(len(week_rows_of([_wk("N", "2026-10-12"), pc, pa])) == 1, "a leg with no plan row keeps its week rows")
    check(active_plans([pb, pa] + wa + wb) == {"L": pb} and active_plans([pb, pa, pc] + wa + wb + [dict(_wk("M", "2026-10-12"), plan="M@bbbb")]) == {"L": pb, "M": pc}, "active_plans: the latest written wins whatever the order of the ledger, each leg has its own")
    check(any(x.startswith("  M ") for x in render_report(rws, "n", "c").splitlines()), "a plan whose leg has no week rows (a failed identity) is still listed in section 1")
    pa_d = mkplan("L", "L@aaaa+d2500", 100.0, 2500.0)
    pb_n = mkplan("L", "L@aaaa", 200.0)
    rws_d = [pa_d, pb_n] + [dict(_wk("L", "2026-10-12", "x1.0"), plan="L@aaaa+d2500"), dict(_wk("L", "2026-10-12", "x1.6"), plan="L@aaaa+d2500"), dict(_wk("L", "2026-10-12", "x1.0"), plan="L@aaaa"), dict(_wk("L", "2026-10-12", "x1.6"), plan="L@aaaa")]
    sup_d = [x for x in render_report(rws_d, "n", "c").splitlines() if "superseded plan" in x]
    check(len(sup_d) == 1 and "L@aaaa+d2500 (written " in sup_d[0] and ", deposit 2500)" in sup_d[0], "the superseded plan names its deposit: %s" % sup_d)
    pa_s, pb_s = dict(pa, engine_seconds={"x1.0": 1.0, "x1.6": 1.0}), dict(pb, engine_seconds={"x1.0": 10.0, "x1.6": 20.0})
    cl2 = cost_lines([pb_s, pa_s] + wa + wb)
    check(len(cl2) == 3 and "engine seconds x1.0 10.0, x1.6 20.0" in cl2[1], "cost_lines reads the ACTIVE plan of a leg: %s" % cl2)
    g_ = globals()
    real_u = g_["usd_in_quote_units"]
    try:
        g_["usd_in_quote_units"] = lambda pair, usd=10000.0, loader=None: 123456.0
        bound = dict(mkplan("L", "L@aaaa", 1.0), gates={"x1.0": {"short": {"fo_margin_gate": 3}, "long": {}}, "x1.6": {"short": {}, "long": {}}})
        bound.pop("usd10k_units")
        t_hint = render_report([bound, dict(_wk("L", "2026-10-12"), plan="L@aaaa"), dict(_wk("L", "2026-10-12", "x1.6"), plan="L@aaaa")], "n", "c")
    finally:
        g_["usd_in_quote_units"] = real_u
    check("10 000 dollars = 123456 units of the quote currency" in t_hint, "a plan written before the hint existed gets the dollar-equivalent computed at report time")
    txt = render_report(rws, "n", "c")
    sup = [x for x in txt.splitlines() if "superseded plan" in x]
    check(len(sup) == 1 and sup[0].startswith("  superseded plan L@aaaa (written ") and sup[0].endswith("deposit the engine's own): its week rows stay in the ledger and are not read") and "2026-10-12" in txt, "the report names the superseded plan: %s" % sup)
    check(with_deposit(leg, None) is leg and with_deposit(leg, 2500)["cfg"][DEPOSIT_KEY] == 2500.0 and DEPOSIT_KEY not in leg["cfg"] and with_deposit(leg, 2500)["name"] == leg["name"], "with_deposit: a copy, the family dict untouched")
    check(plan_id("L", "abcdef0123456789", 1617560.0) == "L@abcdef01+d1617560" and plan_id("L", "abcdef0123456789", 2500.5) == "L@abcdef01+d2500.5" and plan_id("L", "abcdef0123456789", 1e-5) == "L@abcdef01+d1e-05", "plan_id: an integer deposit has no exponent")
    # ---- predictions: the text of the details, by hand
    legs5 = ["FAM_ROBO_EURCAD", "FAM_ALFA_EURCAD", "FAM_ROBO_USDJPY", "FAM_ROBO_GBPCAD", "FAM_ROBO_NZDCHF"]
    rows = []
    for lg, t, cl in zip(legs5, [50, 100, 100, 100, 100], [90.0, 90.0, 90.0, 90.0, 110.0]):
        rows += [_wk(lg, "2026-10-12", "x1.0", pair=lg.split("_")[-1], trades=100, closed=100.0), _wk(lg, "2026-10-12", "x1.6", pair=lg.split("_")[-1], trades=t, closed=cl)]
    rows += [_wk("FAM_ALFA_USDJPY", "2026-10-12", "x1.0", pair="USDJPY", trades=100, closed=100.0), _wk("FAM_ALFA_USDJPY", "2026-10-12", "x1.6", pair="USDJPY", trades=100, closed=90.0)]
    it = {n: (v, d) for n, _t, v, d in score_predictions(rows)}
    check(it[37][0] == "HIT" and it[37][1][0] == "scored set (5 of 5 legs present): trades x1.6 450, x1.0 500, ratio 0.900 (bar: at most 0.90)", "(37) detail 1: %s" % it[37][1][0])
    check(it[37][1][1] == "every active leg (6): ratio 0.917; by pair (both feeds pooled): EURCAD 0.750, GBPCAD 1.000, NZDCHF 1.000, USDJPY 1.000", "(37) detail 2: %s" % it[37][1][1])
    check(it[37][1][2] == "leave one scored leg out: ROBO_EURCAD 1.000, ALFA_EURCAD 0.875, ROBO_USDJPY 0.875, ROBO_GBPCAD 0.875, ROBO_NZDCHF 0.875", "(37) detail 3: %s" % it[37][1][2])
    check(it[38][0] == "HIT" and it[38][1][1] == "4 of 5 scored legs have the arm's closed profit lower (bar: at least 4 of 5)" and it[38][1][2] == "beside, not scored: ALFA_USDJPY 100.0 -> 90.0"
          and "ROBO_NZDCHF 100.0 -> 110.0 not lower" in it[38][1][0] and it[38][1][3].endswith("EURCAD LOWER; GBPCAD LOWER; NZDCHF not lower; USDJPY LOWER"), "(38) details: %s" % it[38][1])
    idr2 = [{"kind": "mini", "plan": "p", "leg": "L", "week": "w", "identical": True, "first_diff": None, "n_ref": 2, "n_arm": 2},
            {"kind": "identity", "plan": "p", "leg": "FAM_ROBO_EURCAD", "week": "w", "identical": True, "prefix_identical": True}, {"kind": "identity", "plan": "p", "leg": "FAM_ALFA_EURCAD", "week": "w", "identical": False, "prefix_identical": False}]
    d36 = score_predictions(idr2)[0][3]
    check(d36[1] == "the retro's own engine-path check on the first week of every leg: 1 of 2 identical; whole-tape run equals the week-only run before the week end in 1 of 2" and d36[2].startswith("what this proves: the same engine twice")
          and "NOT equality with the forward-ledger forecast" in d36[2] and d36[2].endswith("and NOT with the live bot - the anchor to the live bots is the weekly count in section 4b") and d36[3].endswith("NOT identical: FAM_ALFA_EURCAD"), "(36) details: %s" % d36)
    # ---- segments: a share is only said when the first two weeks and the total agree in sign; one pair has no leave-one-out
    sg = segments([_wk("L3", "w1", "x1.0", pair="AAA", closed=100.0), _wk("L3", "w1", "x1.6", pair="AAA", closed=95.0), _wk("L3", "w2", "x1.0", pair="AAA", closed=100.0), _wk("L3", "w2", "x1.6", pair="AAA", closed=95.0),
                   _wk("L3", "w3", "x1.0", pair="AAA", closed=100.0), _wk("L3", "w3", "x1.6", pair="AAA", closed=130.0)])
    check(any(x.endswith("first two weeks -10.0, later weeks +30.0") for x in sg) and not any("leave" in x for x in sg), "segments: opposite signs say no share, a single pair has no leave-one-out: %s" % sg)
    # ---- week_table and verdict_block with numbers that tell the columns apart
    ctl = _wk(week="2026-10-12", cycles=10, closed=100.0, d_mark=-5.0, trades=100, oldest_open_d=2.0, floor_week=500.0)
    arm = _wk(week="2026-10-12", arm="x1.6", cycles=7, closed=60.0, d_mark=-8.0, trades=70, oldest_open_d=3.0, floor_week=300.0)
    tp0 = {("FAM_ROBO_EURCAD@abc", "2026-10-12"): {"last_tick_h": h_of_label("2026-10-12") + WEEK_H - 24.0, "max_hole_min": 45.5}}
    wt = week_table("L", [("2026-10-12", ctl, arm)], tp0)[1]
    check("|                10    7 |" in wt and "-5.0     -8.0      -3.0" in wt and "|       500      300 |" in wt and "1.0   2.0" in wt and "100.0     60.0     -40.0" in wt and "|         100   70 |" in wt
          and wt.endswith("| 45.5 min  <-- HOLE"), "week_table columns apart (ages to the last tick, one day before Monday; the hole flagged): %s" % wt)
    import re
    p1 = [("2026-10-05", _wk(week="2026-10-05", closed=100.0, mark_end=-10.0, open_cycles=1, oldest_open_d=1.0, floor_cum=100.0, cycles=5, trades=50),
           _wk(week="2026-10-05", arm="x1.6", closed=80.0, mark_end=-5.0, open_cycles=1, oldest_open_d=1.0, floor_cum=90.0, cycles=4, trades=40)),
          ("2026-10-12", _wk(week="2026-10-12", closed=100.0, mark_end=-50.0, open_cycles=1, oldest_open_d=2.0, floor_cum=600.0, cycles=6, trades=60),
           _wk(week="2026-10-12", arm="x1.6", closed=70.0, mark_end=-20.0, open_cycles=0, oldest_open_d=None, floor_cum=300.0, cycles=3, trades=30))]
    vb = verdict_block("L", p1)
    cl_line = [x for x in vb if x.rstrip().endswith("110") and "600" in x][0]
    check(re.findall(r"-?\d+\.?\d*", cl_line) == ["150", "200", "-50", "2", "600", "0.250", "11", "110"], "verdict_table control line from the LAST week's mark and age, the floor of the last week, the cycles and trades summed: %s" % cl_line)
    arm_line = [x for x in vb if x.startswith("x1.6")][0]
    check(arm_line.split()[:10] == ["x1.6", "130", "300", "0.433", "7", "70", "150", "0", "-", "-20"], "verdict_table arm line (no open cycle at the end, so no terminal): %s" % arm_line.split()[:10])
    # ---- the report: scored / beside, the deposit, the gate counts of each arm, the segments section
    base_plan = dict(mkplan("FAM_ROBO_EURCAD", "FAM_ROBO_EURCAD@abc", 1.0, 2500.0), gates={"x1.0": {"short": {"add_margin_gate": 5}, "long": {}}, "x1.6": {"short": {}, "long": {}}})
    alfa_plan = dict(base_plan, leg="FAM_ALFA_EURCAD", plan="FAM_ALFA_EURCAD@abc", broker="alfa", scored=False, deposit=None, gates={})
    rr = [base_plan, alfa_plan] + [_wk("FAM_ROBO_EURCAD", "2026-10-12", "x1.0"), _wk("FAM_ROBO_EURCAD", "2026-10-12", "x1.6", cycles=7), _wk("FAM_ALFA_EURCAD", "2026-10-12", "x1.0"), _wk("FAM_ALFA_EURCAD", "2026-10-12", "x1.6", cycles=8)]
    tx = render_report(rr, "n", "c")
    l_robo = [x for x in tx.splitlines() if x.startswith("  FAM_ROBO_EURCAD")][0]
    l_alfa = [x for x in tx.splitlines() if x.startswith("  FAM_ALFA_EURCAD")][0]
    check(" SCORED " in l_robo and "deposit 2500" in l_robo and " beside " in l_alfa and "deposit the engine's own 10 000" in l_alfa, "report section 1: scored or beside, the deposit: %s | %s" % (l_robo, l_alfa))
    check("FREE-MARGIN gate x1.0 5, x1.6 0   <-- THE GATE BOUND" in tx and "== 4. THE SEGMENTS" in tx and "the first two weeks of each leg" in tx, "report: the gate count of each arm in its place, the segments section is filled")
    # ---- cmd_legs / lines_of_plan: scored only when active, the tape only of an active leg, the complete weeks
    cfg = _fake_cfg("EURCAD")
    first = h_of_label("2026-09-07") + 0.1
    seen_sd = []
    legs_l = [{"name": "A", "broker": "robo", "pair": "EURCAD", "active": True, "scored": True, "steps": step_table(cfg, 1.6), "take": {}, "family": os.path.abspath(__file__), "state_dir": "sa", "why_not": ""},
              {"name": "C", "broker": "alfa", "pair": "AUDCAD", "active": False, "scored": True, "steps": step_table(cfg, 1.6), "take": {}, "family": os.path.abspath(__file__), "state_dir": "sc", "why_not": "on landing"}]
    lg2 = []
    cmd_legs(legs_l, info=lambda sd: seen_sd.append(sd) or {"first_h": first, "last_h": first + 2 * WEEK_H + 100.0, "ticks": 6000000, "files": 3}, log=lg2.append)
    c_line = [x for x in lg2 if x.startswith("  C ")][0]
    check(seen_sd == ["sa"] and "SCORED" not in c_line and "no (on landing)" in c_line and any("complete weeks 2;" in x for x in lg2), "cmd_legs: an inactive leg is neither scored nor read; an incomplete last week is not counted: %s %s" % (seen_sd, [x for x in lg2 if "complete weeks" in x]))
    pl2 = lines_of_plan([legs_l[0]], info=lambda sd: {"first_h": first, "last_h": first + 2 * WEEK_H + 100.0, "ticks": 3000000, "files": 1})
    check("2 complete weeks" in pl2[0], "lines_of_plan counts the complete weeks: %s" % pl2)
    # ---- tape_info on a state dir with a day file and the active file
    with tempfile.TemporaryDirectory() as td:
        from python_bridge.live.tape import TICK_DTYPE
        os.makedirs(os.path.join(td, "tape"))
        day = np.zeros(3, dtype=TICK_DTYPE)
        day["msc"] = [0, int(502.0 * 3.6e6), int(500.0 * 3.6e6)]
        day["bid"], day["ask"] = 1.0, 1.1
        day.tofile(os.path.join(td, "tape", "ticks_20260905.bin"))
        act = np.zeros(2, dtype=TICK_DTYPE)
        act["msc"] = [int(503.0 * 3.6e6), int(504.0 * 3.6e6)]
        act["bid"], act["ask"] = 1.0, 1.1
        act.tofile(os.path.join(td, "ticks.bin"))
        ti = tape_info(td)
        check(near(ti["first_h"], 500.0) and near(ti["last_h"], 504.0) and ti["ticks"] == 5 and ti["files"] == 2, "tape_info: the smallest valid record of the first file, the last record of the newest, all records, both files: %s" % ti)
        empty = os.path.join(td, "empty")
        os.makedirs(empty)
        io.open(os.path.join(empty, "ticks.bin"), "wb").write(b"")
        check(tape_info(empty) is None, "tape_info: an empty tape is no tape")
    # ---- usd_in_quote_units never asks the broker
    import python_bridge.symbol_spec as SSmod
    real_load, asked = SSmod.load, []

    def fake_load(sym, **kw):
        asked.append((sym, kw))

        class Sp:
            contract_size, usd_per_unit_per_lot = 100000.0, 50000.0
        return Sp()
    try:
        SSmod.load = fake_load
        v = usd_in_quote_units("EURCAD")
    finally:
        SSmod.load = real_load
    check(asked == [("EURCAD", {"allow_fetch": False})] and near(v, 20000.0), "usd_in_quote_units reads the cached spec and never fetches: %s %s" % (asked, v))
    # ---- forward_lines: a prediction row is not an observation
    fwd = [{"kind": "obs", "scored": True, "bot": "FAM_ROBO_EURCAD", "week": "2026-10-12", "cycles": 5}, {"kind": "pred", "scored": True, "bot": "FAM_ROBO_EURCAD", "week": "2026-10-19", "cycles": 77}]
    rows_f = [_wk(week="2026-10-12"), _wk(week="2026-10-12", arm="x1.6"), _wk(week="2026-10-19"), _wk(week="2026-10-19", arm="x1.6")]
    check(len(forward_lines(rows_f, fwd)) == 2, "forward_lines: only observations count: %s" % forward_lines(rows_f, fwd))


def _t_five(check, near) -> None:
    import tempfile
    # ---- tape_week_facts / tape_rows_of / hole_text
    th = np.array([10.0, 10.5, 11.0, 13.0, 13.2, 24.0, 25.0])
    f = tape_week_facts(th, 10.0, 24.0)
    check(f["ticks"] == 5 and f["first_tick_h"] == 10.0 and f["last_tick_h"] == 13.2 and near(f["max_hole_min"], 120.0) and f["hole_at_h"] == 11.0, "tape_week_facts: a tick at w0 is in, a tick at w1 is out, the longest hole in minutes and where it starts: %s" % f)
    check(tape_week_facts(th, 24.0, 40.0)["ticks"] == 2 and tape_week_facts(th, 24.0, 40.0)["max_hole_min"] == 60.0, "tape_week_facts: the next week")
    one = tape_week_facts(np.array([5.0]), 0.0, 10.0)
    none = tape_week_facts(np.array([5.0]), 6.0, 10.0)
    check(one == {"ticks": 1, "first_tick_h": 5.0, "last_tick_h": 5.0, "max_hole_min": 0.0, "hole_at_h": 5.0} and none == {"ticks": 0, "first_tick_h": None, "last_tick_h": None, "max_hole_min": None, "hole_at_h": None}, "tape_week_facts: one tick, no tick")
    wks = [{"w0": 10.0, "w1": 24.0, "label": "A"}, {"w0": 24.0, "w1": 40.0, "label": "B"}]
    tr = tape_rows_of(th, wks, "P", "L", 7.0)
    check([(t["kind"], t["plan"], t["leg"], t["week"], t["ticks"], t["written"]) for t in tr] == [("tape", "P", "L", "A", 5, 7.0), ("tape", "P", "L", "B", 2, 7.0)], "tape_rows_of: one row per week: %s" % tr)
    check(HOLE_FLAG_MIN == 30.0 and hole_text({"max_hole_min": 30.0}) == "30.0 min" and hole_text({"max_hole_min": 30.1}) == "30.1 min  <-- HOLE" and hole_text(None) == "-" and hole_text({"max_hole_min": None}) == "-", "hole_text: flagged strictly above half an hour")
    check(key_of({"kind": "tape", "plan": "p", "week": "w"}) == ("tape", "p", "w") and key_of({"kind": "live", "leg": "l", "week": "w"}) == ("live", "l", "w")
          and key_of({"kind": "supersede", "plan": "p", "week": "w", "arm": "a"}) == ("supersede", "p", "w", "a"), "keys of the new kinds")
    tidx = tape_index([dict(_wk("L", "2026-10-12"), plan="P"), {"kind": "tape", "plan": "P", "leg": "L", "week": "2026-10-12", "last_tick_h": 5.0}, dict(_wk("L", "2026-10-12", "x1.6"), plan="P")])
    check(list(tidx) == [("P", "2026-10-12")] and tidx[("P", "2026-10-12")].get("last_tick_h") == 5.0, "tape_index: only the tape rows, a week row of the same plan and week does not replace one: %s" % tidx)
    mw = dict(_wk("L", "2026-10-12"), plan="P", oldest_open_d=10.0, longest_closed_d=1.0)
    mt = {"kind": "tape", "plan": "P", "leg": "L", "week": "2026-10-12", "last_tick_h": h_of_label("2026-10-12") + WEEK_H - 48.0, "max_hole_min": 1.0, "hole_at_h": 1.0}
    check(max_cycle_age([mw, mt])[0][0] == 8.0 and max_cycle_age([mw])[0][0] == 10.0 and max_cycle_age([mw, mt])[0][1:] == ("L", "x1.0", "2026-10-12", "open at the week end"),
          "max_cycle_age: the open cycle is aged to the last tick when the ledger has the tape row, to Monday when it has not: %s" % max_cycle_age([mw, mt]))
    # ---- the age to the last tick
    r = {"plan": "P", "week": "2026-10-12", "oldest_open_d": 10.0}
    w1 = h_of_label("2026-10-12") + WEEK_H
    check(age_at_last_tick(r, {("P", "2026-10-12"): {"last_tick_h": w1 - 48.0}}) == (8.0, True) and age_at_last_tick(r, {}) == (10.0, False) and age_at_last_tick(dict(r, oldest_open_d=None), {}) == (None, True)
          and age_at_last_tick(r, {("P", "2026-10-12"): {"last_tick_h": None}}) == (10.0, False) and age_at_last_tick(r, {("Q", "2026-10-12"): {"last_tick_h": w1 - 48.0}}) == (10.0, False)
          and age_at_last_tick(r, {("P", "2026-10-19"): {"last_tick_h": w1 - 48.0}}) == (10.0, False), "age_at_last_tick: the stored age minus the closed weekend, only with this plan's and this week's tape row")
    check(age_text(r, {("P", "2026-10-12"): {"last_tick_h": w1 - 48.0}}) == "8.0" and age_text(r, {}) == "10.0m" and age_text(dict(r, oldest_open_d=None), {}) == "-", "age_text: an m marks an age that runs to Monday")
    # ---- hole_lines and the report with tape rows
    tp = [{"kind": "tape", "plan": "L@abc", "leg": "L", "week": "2026-10-12", "ticks": 9, "first_tick_h": 1.0, "last_tick_h": 2.0, "max_hole_min": 12.5, "hole_at_h": h_of_label("2026-10-12") + 3.0},
          {"kind": "tape", "plan": "L@abc", "leg": "L", "week": "2026-10-19", "ticks": 9, "first_tick_h": 1.0, "last_tick_h": 2.0, "max_hole_min": 45.0, "hole_at_h": h_of_label("2026-10-19") + 25.5},
          {"kind": "tape", "plan": "OLD", "leg": "L", "week": "2026-10-05", "ticks": 9, "first_tick_h": 1.0, "last_tick_h": 2.0, "max_hole_min": 999.0, "hole_at_h": 1.0}]
    wrows = [_wk("L", "2026-10-12"), _wk("L", "2026-10-12", "x1.6"), _wk("L", "2026-10-19"), _wk("L", "2026-10-19", "x1.6")]
    wrows = [dict(x, plan="L@abc") for x in wrows]
    plans_ = [{"kind": "plan", "plan": "L@abc", "leg": "L", "written": 2.0}, {"kind": "plan", "plan": "OLD", "leg": "L", "written": 1.0}, dict(_wk("L", "2026-10-05"), plan="OLD")]
    hl = hole_lines(tp + wrows + plans_)
    tp2 = tp + [dict(tp[0], week="2026-10-26", max_hole_min=30.0, hole_at_h=h_of_label("2026-10-26") + 1.0), dict(tp[0], week="2026-10-05", max_hole_min=60.0, hole_at_h=h_of_label("2026-10-05") + 2.5),
                dict(tp[0], week="2026-11-02", max_hole_min=None, hole_at_h=None)]
    hl = hole_lines(tp2 + wrows + plans_ + [dict(wrows[0], max_hole_min=999.0, hole_at_h=1.0)])
    check(len(hl) == 2 and hl[0].startswith("== 2b. TAPE HOLES") and hl[1] == "  4 leg-weeks with a tape record; the longest hole 60.0 min (L, week 2026-10-05, from Mon 05.10 02:30); flagged above 30 min: L 2026-10-05 60.0 min; L 2026-10-19 45.0 min",
          "hole_lines by hand (a plan that is not the leg's active one is not read; exactly 30.0 is not flagged; an empty week has no hole; the flagged are listed by leg and week): %s" % hl)
    check("flagged above 30 min: none" in hole_lines(tp[:1] + wrows)[1] and "no tape record in the ledger" in hole_lines(wrows)[1], "hole_lines: none flagged; no record")
    # ---- supersede
    pa = {"kind": "plan", "plan": "L@aaaa", "leg": "L", "written": 100.0, "deposit": None}
    pb = {"kind": "plan", "plan": "L@aaaa+d2500", "leg": "L", "written": 200.0, "deposit": 2500.0}
    wa = [dict(_wk("L", "2026-10-12", a), plan="L@aaaa") for a in ("x1.0", "x1.6")] + [dict(_wk("L", "2026-10-19", a), plan="L@aaaa") for a in ("x1.0", "x1.6")]
    wb = [dict(_wk("L", "2026-10-12", a), plan="L@aaaa+d2500") for a in ("x1.0", "x1.6")]
    allr = [pa, pb] + wa + wb
    sr = supersede_rows(allr, 5.0)
    check(len(sr) == 4 and all(x["kind"] == "supersede" and x["plan"] == "L@aaaa" and x["superseded_by"] == "L@aaaa+d2500" and x["leg"] == "L" and x["written"] == 5.0 and x["reason"] for x in sr)
          and sorted((x["week"], x["arm"]) for x in sr) == [("2026-10-12", "x1.0"), ("2026-10-12", "x1.6"), ("2026-10-19", "x1.0"), ("2026-10-19", "x1.6")], "supersede_rows: one record per week row of the replaced plan: %s" % sr)
    check(supersede_rows(allr + sr, 6.0) == [] and supersede_rows([pa] + wa, 5.0) == [] and supersede_rows([_wk("N")], 5.0) == [] and len(supersede_rows(allr + sr[:3], 6.0)) == 1, "supersede_rows: idempotent, nothing to mark with a single plan or no plan")
    check(len(supersede_rows(allr + wa, 5.0)) == 4, "supersede_rows: a week row that is in the list twice is marked once")
    check(superseded_keys(allr + sr) == {("L@aaaa", "2026-10-12", "x1.0"), ("L@aaaa", "2026-10-12", "x1.6"), ("L@aaaa", "2026-10-19", "x1.0"), ("L@aaaa", "2026-10-19", "x1.6")}, "superseded_keys")
    hand = [pa, pb] + wb + [{"kind": "supersede", "plan": "L@aaaa+d2500", "week": "2026-10-12", "arm": "x1.6", "leg": "L"}]
    check([(r["week"], r["arm"]) for r in week_rows_of(hand)] == [("2026-10-12", "x1.0")], "week_rows_of skips a row that a supersede record marks, whichever plan it belongs to")
    hand2 = hand + [dict(_wk("L", "2026-10-19", a), plan="L@aaaa+d2500") for a in ("x1.0", "x1.6")]
    check(sorted((r["week"], r["arm"]) for r in week_rows_of(hand2)) == [("2026-10-12", "x1.0"), ("2026-10-19", "x1.0"), ("2026-10-19", "x1.6")], "week_rows_of: a record marks one (plan, week, arm), not an arm or a week everywhere")
    with tempfile.TemporaryDirectory() as td:
        led = os.path.join(td, "l.jsonl")
        append_rows(allr, led)
        before = io.open(led, "rb").read()
        out = []
        check(cmd_supersede(led, now=9.0, log=out.append) == 0 and "4 records written (0 already there)" in out[0], "cmd_supersede writes the records: %s" % out)
        after = io.open(led, "rb").read()
        check(after.startswith(before) and after.count(b"\n") == before.count(b"\n") + 4, "cmd_supersede is append-only: the old bytes are untouched")
        out.clear()
        cmd_supersede(led, now=9.5, log=out.append)
        check("0 records written" in out[0] and io.open(led, "rb").read() == after, "cmd_supersede again writes nothing")
    # ---- the deposit rule
    class Spec:
        contract_size, usd_per_unit_per_lot = 100000.0, 50000.0
    check(quote_of("EURCAD") == "CAD" and quote_of("usdjpy") == "JPY" and quote_of("EURUSD") == "USD", "quote_of")
    check(near(deposit_in_dollars("EURCAD", None, loader=lambda sym: Spec()), 5000.0) and near(deposit_in_dollars("EURCAD", 20000.0, loader=lambda sym: Spec()), 10000.0)
          and deposit_in_dollars("EURCAD", None, loader=lambda sym: (_ for _ in ()).throw(OSError("x"))) is None, "deposit_in_dollars: raw 10 000 and an explicit deposit in dollars, None without the spec")
    with tempfile.TemporaryDirectory() as td:
        fam = os.path.join(td, "live_family_x.json")
        io.open(fam, "w", encoding="utf-8").write("{}")
        sha = hashlib.sha256(b"{}").hexdigest()
        leg = {"name": "FAM_X", "pair": "EURCAD", "family": fam}
        usd_leg = {"name": "FAM_U", "pair": "EURUSD", "family": fam}
        conv = lambda pair, usd: 14156.4                                                      # noqa: E731
        check(resolve_deposit(leg, 2500.0, [], converter=conv) == (2500.0, "explicit"), "an explicit deposit is taken")
        for bad_leg, bad_dep in ((leg, 10000.0), (dict(leg, pair="USDJPY"), 10000)):
            try:
                resolve_deposit(bad_leg, bad_dep, [], converter=conv)
                check(False, "the raw 10 000 on a non-dollar leg is refused")
            except SystemExit as e:
                check("raw default of 10 000" in str(e) and bad_leg["pair"][3:] in str(e), "the refusal names the unit: %s" % e)
        check(resolve_deposit(usd_leg, 10000.0, [], converter=conv)[0] == 10000.0, "10 000 on a dollar-quote pair is dollars")
        old = {"leg": "FAM_X", "family_sha": sha, "plan": "FAM_X@old", "written": 1.0, "deposit": None}
        new = {"leg": "FAM_X", "family_sha": sha, "plan": "FAM_X@new+d5", "written": 2.0, "deposit": 5.0}
        other = {"leg": "FAM_Y", "family_sha": sha, "plan": "FAM_Y@z", "written": 3.0, "deposit": 7.0}
        stale = {"leg": "FAM_X", "family_sha": "0" * 64, "plan": "FAM_X@stale", "written": 4.0, "deposit": 9.0}
        d, rule = resolve_deposit(leg, None, [new, old, other, stale], converter=conv)
        check(d == 5.0 and rule == "inherited from the latest plan of the leg (FAM_X@new+d5)", "the latest plan of this leg and this family file is inherited: %s" % ((d, rule),))
        check(resolve_deposit(leg, None, [old], converter=conv) == (None, "inherited from the latest plan of the leg (FAM_X@old)"), "an old raw plan is inherited as it is (frozen)")
        check(resolve_deposit(usd_leg, None, [other, stale], converter=conv)[0] is None and "dollar-quote" in resolve_deposit(usd_leg, None, [], converter=conv)[1], "a dollar-quote pair keeps the engine's 10 000")
        check(resolve_deposit(leg, None, [other, stale], converter=conv) == (14156.0, "10000 dollars converted at the project's static rate"), "a new non-dollar leg gets ten thousand dollars in its quote currency, rounded to a unit: %s" % (resolve_deposit(leg, None, [], converter=conv),))
        try:
            resolve_deposit(leg, None, [], converter=lambda pair, usd: None)
            check(False, "no spec, no conversion: refused")
        except SystemExit as e:
            check("REFUSED" in str(e) and "not allowed" in str(e), "without the cached spec the leg is refused: %s" % e)
        # cmd_retro / cmd_mini with the dollar default
        g_ = globals()
        real_u = g_["usd_in_quote_units"]
        mon = h_of_label("2026-09-07")
        df2 = _stub_df(mon, mon + 2 * WEEK_H - 48.0)
        try:
            g_["usd_in_quote_units"] = lambda pair, usd=10000.0, loader=None: 1.41564 * usd
            fam2 = _mk_legs(td, [("FAM_ROBO_EURCAD", "EURCAD", "robo"), ("FAM_ROBO_EURUSD_X", "EURUSD", "robo")])
            st = {"cfgs": []}

            def runner(d, c):
                st["cfgs"].append(c.get(DEPOSIT_KEY))
                return _stub_runner(d, c)
            logs = []
            kw = dict(legs=fam2, loader=lambda sd: (df2, {"seams": 0, "zero_records": 0}), runner=runner, ref_runner=_stub_ref, gate=lambda: [], log=logs.append,
                      info=lambda sd: dict(zip(("first_h", "last_h", "ticks", "files"), (tape_span(df2) + (len(df2), 1)))), twin_of=lambda n: None, report_path=os.path.join(td, "r.txt"))
            led = os.path.join(td, "dd.jsonl")
            cmd_retro(True, "FAM_ROBO_EURCAD,FAM_ROBO_EURUSD_X", ledger_path=led, dollar_default=True, **kw)
            pl = {r["leg"]: r for r in FL.read_ledger(led) if r["kind"] == "plan"}
            check(pl["FAM_ROBO_EURCAD"]["deposit"] == 14156.0 and pl["FAM_ROBO_EURCAD"]["plan"].endswith("+d14156") and pl["FAM_ROBO_EURCAD"]["deposit_rule"] == "10000 dollars converted at the project's static rate"
                  and abs(pl["FAM_ROBO_EURCAD"]["deposit_usd"] - 14156.0 / 1.41564) < 1e-3 and pl["FAM_ROBO_EURUSD_X"]["deposit"] is None and "dollar-quote" in pl["FAM_ROBO_EURUSD_X"]["deposit_rule"]
                  and abs(pl["FAM_ROBO_EURUSD_X"]["deposit_usd"] - 10000.0 / 1.41564) < 1e-3, "retro: the plan of a new non-dollar leg carries the dollar deposit, its rule and its value in dollars: %s" % {k: (v["deposit"], v["deposit_rule"]) for k, v in pl.items()})
            check(14156.0 in st["cfgs"] and any("deposit of FAM_ROBO_EURCAD: 14156 (10000 dollars converted" in x for x in logs), "retro: the deposit reaches the runner and is said")
            check(any(x.startswith("deposit of FAM_ROBO_EURUSD_X: the engine's own 10 000 raw USD units (a dollar-quote pair") and "WARNING" not in x for x in logs), "retro: a dollar-quote pair keeps the raw 10 000 without a warning: %s" % [x for x in logs if "EURUSD" in x])
            n0 = len(st["cfgs"])
            cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led, dollar_default=True, **kw)
            check(len(st["cfgs"]) == n0, "retro: the second call inherits the plan's deposit and finds every week in the ledger")
            g_["usd_in_quote_units"] = lambda pair, usd=10000.0, loader=None: 2.0 * usd                   # the rate has moved: the plan keeps the deposit it was made with
            cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led, dollar_default=True, **kw)
            check(len(st["cfgs"]) == n0 and len([r for r in FL.read_ledger(led) if r["kind"] == "plan" and r["leg"] == "FAM_ROBO_EURCAD"]) == 1, "retro: a moved rate does not re-plan a leg that has a plan")
            g_["usd_in_quote_units"] = lambda pair, usd=10000.0, loader=None: 1.41564 * usd
            led_old = os.path.join(td, "old.jsonl")
            cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led_old, **kw)
            logs.clear()
            cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led_old, dollar_default=True, **kw)
            check(any("WARNING: raw units of a non-dollar quote currency, frozen by an earlier plan" in x for x in logs) and not [r for r in FL.read_ledger(led_old) if r["kind"] == "plan" and r["deposit"] is not None],
                  "retro: a raw plan of an earlier run is kept and the raw units are warned about: %s" % [x for x in logs if "deposit of" in x])
            logs.clear()
            cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led_old, deposit=2500.0, **kw)
            sup_ = [r for r in FL.read_ledger(led_old) if r["kind"] == "supersede"]
            check(len(sup_) == 4 and all(r["superseded_by"].endswith("+d2500") and r["plan"] == "FAM_ROBO_EURCAD@" + r["plan"].split("@")[1] and "+d" not in r["plan"] for r in sup_) and "supersede: 4 week rows of replaced plans marked in the ledger" in logs,
                  "retro: a plan with another deposit marks the week rows of the plan it replaces: %s" % [x for x in logs if "supersede" in x])
            try:
                cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=os.path.join(td, "raw.jsonl"), deposit=10000.0, dollar_default=True, **kw)
                check(False, "retro: the raw 10 000 on a CAD leg is refused")
            except SystemExit as e:
                check("REFUSED" in str(e), "retro: the raw deposit is refused")
            mlogs = []
            mk_m = dict(legs=fam2, loader=lambda sd: (df2, {"seams": 0, "zero_records": 0}), runner=runner, ref_runner=_stub_ref, gate=lambda: [], log=mlogs.append, report_path=None, core=CORE_EXPECT,
                        prober=lambda d, c: {s_: {"pips": float(effective_side(c, s_)[STEP_FIELD])} for s_ in ("buy", "sell")})
            cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=os.path.join(td, "mm.jsonl"), dollar_default=True, **mk_m)
            mrow = FL.read_ledger(os.path.join(td, "mm.jsonl"))[0]
            check(mrow["plan"].endswith("+d14156") and any("deposit of FAM_ROBO_EURCAD: 14156" in x for x in mlogs), "mini: the dollar deposit is the default there too: %s" % mrow["plan"])
            led_mi = os.path.join(td, "mi.jsonl")
            cmd_retro(True, "FAM_ROBO_EURCAD", ledger_path=led_mi, **kw)
            mlogs.clear()
            cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=led_mi, dollar_default=True, **mk_m)
            mrow2 = [r for r in FL.read_ledger(led_mi) if r["kind"] == "mini"][0]
            check("+d" not in mrow2["plan"] and any(x.startswith("deposit of FAM_ROBO_EURCAD: the engine's own 10 000 (inherited from the latest plan of the leg") for x in mlogs), "mini: the plan of the ledger is inherited: %s %s" % (mrow2["plan"], [x for x in mlogs if "deposit" in x]))
        finally:
            g_["usd_in_quote_units"] = real_u
    # ---- the live comparison line
    check(forward_band("B", "w", [{"kind": "obs", "bot": "B", "week": "w", "cycles": 7}, {"kind": "pred", "bot": "A", "week": "w", "cycles_p5": 1, "cycles_p95": 2}, {"kind": "pred", "bot": "B", "week": "w", "cycles_p5": 4, "cycles_p95": 83}]) == (4, 83)
          and forward_band("B", "v", [{"kind": "pred", "bot": "B", "week": "w", "cycles_p5": 4, "cycles_p95": 83}]) is None, "forward_band: the bot's and the week's p5..p95")
    c1 = compare_line("FAM_X", "2026-10-19", 29, 20, {"cycles": 31, "heartbeats": 2000}, (4, 83))
    check(c1 == "FAM_X week 2026-10-19: closed cycles - live bot 31 (heartbeat counter, the forward ledger's week; it did not start the week flat), shadow x1.0 29, shadow x1.6 20; forward-ledger band 4..83 (p5..p95 of the 4-year twin); shadow x1.0 INSIDE the band", "compare_line: %s" % c1)
    check(compare_line("X", "w", 3, 1, None, (4, 83)).endswith("band 4..83 (p5..p95 of the 4-year twin); shadow x1.0 OUTSIDE the band") and "live bot -" in compare_line("X", "w", 3, 1, None, None) and compare_line("X", "w", 3, 1, None, None).endswith("band -")
          and compare_line("X", "w", 4, 1, None, (4, 4)).endswith("INSIDE the band") and compare_line("X", "w", 83, 1, None, (4, 83)).endswith("INSIDE the band") and compare_line("X", "w", 84, 1, None, (4, 83)).endswith("OUTSIDE the band"), "compare_line: no live count, no band, the band edges inclusive")
    t0 = FL.week_epoch("2026-09-21")
    hb = [{"t": t0 + 3600.0 * i, "cyc_long": i, "cyc_short": 0, "open_long": 1, "open_short": 0} for i in range(20)]
    seen_rd = []
    lc = live_cycles("SD", "2026-09-21", reader=lambda bot, since: seen_rd.append((bot, since)) or hb)
    check(lc == {"cycles": 19, "heartbeats": 20} and seen_rd == [({"state_dir": "SD"}, t0 - 1)], "live_cycles: the forward ledger's observe over the forward ledger's week: %s %s" % (lc, seen_rd))
    hb_far = hb + [{"t": t0 + FL.WEEK_S + 3600.0 * i, "cyc_long": 19 + i, "cyc_short": 0, "open_long": 1, "open_short": 0} for i in range(1, 30)]
    check(live_cycles("SD", "2026-09-21", reader=lambda bot, since: hb_far) == {"cycles": 19, "heartbeats": 20}, "live_cycles: the heartbeats of the weeks after are not counted")
    check(live_cycles("SD", "2026-09-21", reader=lambda bot, since: hb[:5]) is None and live_cycles("SD", "2026-09-28", reader=lambda bot, since: hb) is None, "live_cycles: too few heartbeats in the week is no count")
    # ---- cmd_week: the live row, the comparison line, the tape rows, the hole flag, and cmd_backfill
    with tempfile.TemporaryDirectory() as td:
        mon = h_of_label("2026-09-07")
        fam = _mk_legs(td, [("FAM_ROBO_EURCAD", "EURCAD", "robo")])
        df2, df3 = _stub_df(mon, mon + 2 * WEEK_H - 48.0), _stub_df(mon, mon + 3 * WEEK_H - 48.0)
        holey = df3.drop(index=df3.index[(np.arange(len(df3)) >= 500) & (np.arange(len(df3)) < 504)]).reset_index(drop=True)          # four ticks gone in the third week: a 2.5 hour hole
        frame, logs = {"df": df2}, []
        led = os.path.join(td, "w.jsonl")
        kw = dict(legs=fam, loader=lambda sd: (frame["df"], {"seams": 0, "zero_records": 0}), runner=lambda d, c: _stub_runner(d, c), ref_runner=_stub_ref, gate=lambda: [], log=logs.append,
                  info=lambda sd: dict(zip(("first_h", "last_h", "ticks", "files"), (tape_span(frame["df"]) + (len(frame["df"]), 1)))), twin_of=lambda n: None, report_path=os.path.join(td, "r.txt"))
        cmd_retro(True, "", ledger_path=led, **kw)
        t_rows = [r for r in FL.read_ledger(led) if r["kind"] == "tape"]
        check(sorted(r["week"] for r in t_rows) == ["2026-09-07", "2026-09-14"] and all(r["ticks"] == 240 and r["max_hole_min"] == 30.0 for r in t_rows), "retro writes the tape rows of the weeks: %s" % [(r["week"], r["ticks"], r["max_hole_min"]) for r in t_rows])
        t_fw = os.path.join(td, "fwd.jsonl")
        t3 = FL.week_epoch("2026-09-21")
        io.open(t_fw, "w", encoding="utf-8").write(json.dumps({"kind": "pred", "bot": "FAM_ROBO_EURCAD", "week": "2026-09-21", "cycles_p5": 1, "cycles_p95": 3}) + "\n")
        hb3 = [{"t": t3 + 3600.0 * i, "cyc_long": i, "cyc_short": 0, "open_long": 1, "open_short": 0} for i in range(20)]
        frame["df"] = holey
        logs.clear()
        wk = dict(legs=fam, loader=lambda sd: (frame["df"], {"seams": 0, "zero_records": 0}), runner=lambda d, c: _stub_runner(d, c), ref_runner=_stub_ref, gate=lambda: [], log=logs.append, ledger_path=led,
                  live_reader=lambda bot, since: hb3, forward_path=t_fw)
        rc = cmd_week("2026-09-21", True, **wk)
        txt = "\n".join(logs)
        want_cmp = ("   FAM_ROBO_EURCAD week 2026-09-21: closed cycles - live bot 19 (heartbeat counter, the forward ledger's week; it did not start the week flat), shadow x1.0 19, shadow x1.6 13; "
                    "forward-ledger band 1..3 (p5..p95 of the 4-year twin); shadow x1.0 OUTSIDE the band")
        check(rc == 0 and want_cmp in logs, "week: the comparison line of the weekly printout: %s" % [x for x in logs if "live bot" in x])
        check("   FAM_ROBO_EURCAD x1.0: cycles closed  19, closed profit 128.0, trades 76, oldest open cycle 0.1 days at the last tick, longest tick hole 150.0 min  <-- HOLE" in logs
              and "   FAM_ROBO_EURCAD x1.6: cycles closed  13, closed profit 141.0, trades 54, oldest open cycle 0.3 days at the last tick, longest tick hole 150.0 min  <-- HOLE" in logs,
              "week: the weekly summary lines carry the age to the last tick (Friday, not Monday) and the flagged hole: %s" % [x for x in logs if "oldest open" in x])
        led_rows = FL.read_ledger(led)
        lv = [r for r in led_rows if r["kind"] == "live"]
        tw = [r for r in led_rows if r["kind"] == "tape" and r["week"] == "2026-09-21"]
        check(len(lv) == 1 and lv[0]["week"] == "2026-09-21" and lv[0]["heartbeats"] == 20 and lv[0]["cycles"] == 19 and lv[0]["band_p5"] == 1 and lv[0]["band_p95"] == 3 and lv[0]["leg"] == "FAM_ROBO_EURCAD" and len(tw) == 1 and near(tw[0]["max_hole_min"], 150.0), "week: the live row and the tape row of the new week are in the ledger: %s %s" % (lv, tw))
        led_nl = os.path.join(td, "nl.jsonl")
        frame["df"] = df2
        cmd_retro(True, "", ledger_path=led_nl, **kw)
        frame["df"] = holey
        logs.clear()
        rc = cmd_week("2026-09-21", True, **dict(wk, ledger_path=led_nl, live_reader=lambda bot, since: []))
        check(rc == 0 and not [r for r in FL.read_ledger(led_nl) if r["kind"] == "live"] and any("closed cycles - live bot - (heartbeat counter" in x and "shadow x1.0 19, shadow x1.6 13; forward-ledger band 1..3" in x for x in logs),
              "week: a week with no live count writes no live row and says so: %s" % [x for x in logs if "live bot" in x])
        # cmd_backfill: a ledger without tape rows gets them, the live rows with the band, and a second call writes nothing
        led_b = os.path.join(td, "b.jsonl")
        frame["df"] = df2
        cmd_retro(True, "", ledger_path=led_b, **kw)
        stripped = [r for r in FL.read_ledger(led_b) if r["kind"] != "tape"]
        io.open(led_b, "w", encoding="utf-8", newline="").write("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in stripped))
        t_fw2 = os.path.join(td, "fwd2.jsonl")
        io.open(t_fw2, "w", encoding="utf-8").write(json.dumps({"kind": "pred", "bot": "FAM_ROBO_EURCAD", "week": "2026-09-07", "cycles_p5": 2, "cycles_p95": 9}) + "\n")
        t0b = FL.week_epoch("2026-09-07")
        hbb = [{"t": t0b + 3600.0 * i, "cyc_long": i, "cyc_short": 0, "open_long": 1, "open_short": 0} for i in range(20)]
        bl = []
        rc = cmd_backfill(led_b, legs=fam, loader=lambda sd: (frame["df"], {"seams": 0, "zero_records": 0}), live_reader=lambda bot, since: hbb if since < t0b + 86400 else [], forward_path=t_fw2, now=3.0, log=bl.append)
        rb = FL.read_ledger(led_b)
        check(rc == 0 and bl == ["FAM_ROBO_EURCAD: 2 weeks; tape rows +2 (same 0); live rows +1"] and len([r for r in rb if r["kind"] == "tape"]) == 2 and [(r["week"], r["cycles"], r["band_p5"], r["band_p95"]) for r in rb if r["kind"] == "live"] == [("2026-09-07", 19, 2, 9)],
              "cmd_backfill: tape rows for every complete week, a live row only where the heartbeats cover the week: %s %s" % (bl, [r for r in rb if r["kind"] == "live"]))
        bl.clear()
        cmd_backfill(led_b, legs=fam, loader=lambda sd: (frame["df"], {"seams": 0, "zero_records": 0}), live_reader=lambda bot, since: hbb if since < t0b + 86400 else [], forward_path=t_fw2, now=4.0, log=bl.append)
        check(bl == ["FAM_ROBO_EURCAD: 2 weeks; tape rows +0 (same 2); live rows +0"], "cmd_backfill again writes nothing: %s" % bl)
        bl.clear()
        df_part = _stub_df(mon, mon + 2 * WEEK_H + 30.0)                      # the third week has begun and is not complete
        cmd_backfill(led_b, legs=fam, loader=lambda sd: (df_part, {"seams": 0, "zero_records": 0}), live_reader=lambda bot, since: hbb if since < t0b + 86400 else [], forward_path=t_fw2, now=4.5, log=bl.append)
        check(bl == ["FAM_ROBO_EURCAD: 2 weeks; tape rows +0 (same 2); live rows +0"], "cmd_backfill: a week the tape has not completed is not written: %s" % bl)

        def fresh_ledger(name, extra, df):
            frame["df"] = df
            path = os.path.join(td, name)
            cmd_retro(True, "", ledger_path=path, **kw)
            keep_ = [r for r in FL.read_ledger(path) if r["kind"] != "tape"]
            io.open(path, "w", encoding="utf-8", newline="").write("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in keep_ + extra))
            return path

        def run_bf(path, df, forward=t_fw2, reader=lambda bot, since: []):
            out_ = []
            cmd_backfill(path, legs=fam, loader=lambda sd: (df, {"seams": 0, "zero_records": 0}), live_reader=reader, forward_path=forward, now=3.0, log=out_.append)
            return out_, FL.read_ledger(path)
        path = fresh_ledger("bfA.jsonl", [], df2)
        real = [r for r in FL.read_ledger(path) if r["kind"] == "plan"][0]
        for tag, extra, want_plan in (("another leg", [{"kind": "plan", "plan": "FAM_OTHER@zz", "leg": "FAM_OTHER", "family_sha": real["family_sha"], "written": 1e12, "origin_h": mon + 5000.0}], real["plan"]),
                                      ("another family file", [{"kind": "plan", "plan": "FAM_ROBO_EURCAD@00000000", "leg": "FAM_ROBO_EURCAD", "family_sha": "0" * 64, "written": 1e12, "origin_h": mon + 5000.0}], real["plan"]),
                                      ("a later plan of the leg", [dict(real, plan=real["plan"] + "+d5", deposit=5.0, written=real["written"] + 1e6)], real["plan"] + "+d5")):
            path = fresh_ledger("bf_%d.jsonl" % len(tag), extra, df2)
            out_, rows_ = run_bf(path, df2)
            tp_ = [r for r in rows_ if r["kind"] == "tape"]
            check(len(tp_) == 2 and {r["plan"] for r in tp_} == {want_plan} and out_ == ["FAM_ROBO_EURCAD: 2 weeks; tape rows +2 (same 0); live rows +0"],
                  "cmd_backfill reads the latest plan of THIS leg and THIS family file (%s): %s %s" % (tag, out_, {r["plan"] for r in tp_}))
        df_wed = _stub_df(mon + 48.0, mon + 3 * WEEK_H - 48.0)                      # the tape starts on a Wednesday: the origin is the next Monday
        path = fresh_ledger("bfW.jsonl", [], df_wed)
        out_, rows_ = run_bf(path, df_wed)
        check([r["origin"] for r in rows_ if r["kind"] == "plan"] == ["2026-09-14"] and sorted(r["week"] for r in rows_ if r["kind"] == "tape") == ["2026-09-14", "2026-09-21"]
              and out_ == ["FAM_ROBO_EURCAD: 2 weeks; tape rows +2 (same 0); live rows +0"], "cmd_backfill: the weeks run from the plan's origin, not from the first tick: %s" % out_)
        t_fw3 = os.path.join(td, "fwd3.jsonl")                                       # a band for the FIRST week only
        io.open(t_fw3, "w", encoding="utf-8").write(json.dumps({"kind": "pred", "bot": "FAM_ROBO_EURCAD", "week": "2026-09-07", "cycles_p5": 2, "cycles_p95": 9}) + "\n")
        hb_two = hbb + [{"t": FL.week_epoch("2026-09-14") + 3600.0 * i, "cyc_long": i, "cyc_short": 0, "open_long": 1, "open_short": 0} for i in range(20)]
        path = fresh_ledger("bfL.jsonl", [], df2)
        out_, rows_ = run_bf(path, df2, forward=t_fw3, reader=lambda bot, since: hb_two)
        check(out_ == ["FAM_ROBO_EURCAD: 2 weeks; tape rows +2 (same 0); live rows +2"] and [(r["week"], r["band_p5"], r["band_p95"]) for r in rows_ if r["kind"] == "live"] == [("2026-09-07", 2, 9), ("2026-09-14", None, None)],
              "cmd_backfill: each week gets the band of its own week: %s %s" % (out_, [(r["week"], r["band_p5"], r["band_p95"]) for r in rows_ if r["kind"] == "live"]))
        bl.clear()
        check(cmd_backfill(os.path.join(td, "none.jsonl"), legs=fam, loader=lambda sd: (frame["df"], {}), live_reader=lambda b, s_: [], forward_path=t_fw2, log=bl.append) == 4 and "no plan for the current family file" in bl[0], "cmd_backfill: a leg without a plan is said (rc 4)")
        # forward_lines prefers the live row of the ledger to the forward ledger's observation
        fl = forward_lines([dict(r, plan="L@abc") for r in (_wk("FAM_ROBO_EURCAD", "2026-09-07"), _wk("FAM_ROBO_EURCAD", "2026-09-07", "x1.6", cycles=7))] + [{"kind": "live", "leg": "FAM_ROBO_EURCAD", "week": "2026-09-07", "cycles": 5}],
                           [{"kind": "obs", "scored": True, "bot": "FAM_ROBO_EURCAD", "week": "2026-09-07", "cycles": 99}])
        check(len(fl) == 2 and "live bot closed   5 cycles" in fl[1] and "(shadow/live 2.00)" in fl[1], "forward_lines: a live row of the ledger beats the forward ledger's observation: %s" % fl)
        # the engine-path check row says what it is
        res = compute_leg({"name": "FAM_ROBO_EURCAD", "broker": "robo", "pair": "EURCAD", "cfg": _fake_cfg("EURCAD")}, df2, mon, [{"w0": mon, "w1": mon + WEEK_H, "label": "2026-09-07", "complete": True}], lambda d, c: _stub_runner(d, c),
                          _stub_ref, lambda *a: 1.0, {"plan": "p"}, 1.0, False, 50.0, True, lambda *_a: None)
        check(res["identity"]["what"] == ENGINE_CHECK_WHAT and "NOT a comparison with the forward-ledger forecast" in ENGINE_CHECK_WHAT and ENGINE_CHECK_WHAT.endswith("and NOT with the live bot") and len(res["tape"]) == 1 and res["tape"][0]["plan"] == "p" and res["tape"][0]["ticks"] == 240,
              "compute_leg: the engine-path row says what it proves and the tape rows come with it")
    # ---- the report carries the five conditions
    plan = {"kind": "plan", "plan": "FAM_ROBO_EURCAD@abc", "leg": "FAM_ROBO_EURCAD", "pair": "EURCAD", "broker": "robo", "origin": "2026-09-07", "tape_first_h": h_of_label("2026-09-07"), "tape_last_h": h_of_label("2026-09-25"),
            "ticks": 1000, "seams": 0, "scored": True, "exact_twin": True, "core": CORE_EXPECT, "written": 1.0, "fields": [], "deposit": None, "deposit_usd": 7064.0}
    rws = [plan, _wk(week="2026-10-12"), _wk(week="2026-10-12", arm="x1.6", cycles=7)]
    tape_r = {"kind": "tape", "plan": "FAM_ROBO_EURCAD@abc", "leg": "FAM_ROBO_EURCAD", "week": "2026-10-12", "ticks": 9, "first_tick_h": 1.0, "last_tick_h": h_of_label("2026-10-12") + WEEK_H - 48.0, "max_hole_min": 41.0,
              "hole_at_h": h_of_label("2026-10-12") + 3.0}
    txt = render_report(rws + [tape_r], "n", "c")
    lines_ = txt.splitlines()
    check("oldest open d at last tick" in txt and "== 2b. TAPE HOLES" in txt and "41.0 min  <-- HOLE" in txt and "cycles opened in the week" in txt and "cycles open at the week end" not in txt, "report: the age to the last tick, the hole column and section 2b, no open-cycle count")
    plan2 = dict(plan, plan="FAM_ALFA_USDJPY@abc+d1617560", leg="FAM_ALFA_USDJPY", pair="USDJPY", broker="alfa", deposit=1617560.0, deposit_usd=10000.0)
    txt2 = render_report(rws + [plan2, dict(_wk("FAM_ALFA_USDJPY", "2026-10-12", pair="USDJPY"), plan="FAM_ALFA_USDJPY@abc+d1617560")], "n", "c")
    check(any(x.startswith("  FAM_ALFA_USDJPY") and x.endswith("deposit 1617560 (= 10000 dollars)") for x in txt2.splitlines()), "report: a set deposit is shown with its value in dollars")
    row_ = [x for x in lines_ if x.startswith("2026-10-12")][0]
    check("|          0.0   0.0 |" in row_ and row_.endswith("| tied / tied | 41.0 min  <-- HOLE"), "report: the weekly line, the age to the last tick (two days of weekend off) and the hole at its end: %s" % row_)
    check(any(x.startswith("SUPERSEDED ROWS:") for x in lines_) and any(x.startswith("  NOT CHECKED (independent reader, docs/reports/T617_shadow_reader_recount.txt D5)") for x in lines_)
          and "deposit the engine's own 10 000 (raw CAD units = 7064 dollars)" in txt, "report: the superseded-rows paragraph, the floors caveat, the deposit in raw units and dollars")
    check("not by equality with the forecast" in txt and "p5..p95 BAND" in txt, "report: the x1.0 arm is described as anchored by weekly counts, not by equality with the forecast")


def _t_more2(check, near) -> None:
    import tempfile
    mon = h_of_label("2026-09-07")
    with tempfile.TemporaryDirectory() as td:
        fam = _mk_legs(td, [("FAM_ROBO_EURCAD", "EURCAD", "robo"), ("FAM_ALFA_EURCAD", "EURCAD", "alfa")])
        df2, df3 = _stub_df(mon, mon + 2 * WEEK_H - 48.0), _stub_df(mon, mon + 3 * WEEK_H - 48.0)
        frame, st, logs = {"df": df2}, {"calls": 0, "thr": 10 ** 9, "bump": 0.0, "cfgs": []}, []

        def runner(d, c):
            st["calls"] += 1
            st["cfgs"].append(c.get(DEPOSIT_KEY))
            r = _stub_runner(d, c)
            if st["bump"]:
                for x in r["rows"]:
                    if x["closed"] and x["t_close"] >= mon + WEEK_H:
                        x["profit"] += st["bump"]                     # an engine that moved AFTER the first week: the identity of the first week still holds
            return r

        def info(sd):
            a, b = tape_span(frame["df"])
            return {"first_h": a, "last_h": b, "ticks": len(frame["df"]), "files": 1}
        base = dict(loader=lambda sd: (frame["df"], {"seams": 0, "zero_records": 0}), runner=runner, ref_runner=_stub_ref, gate=lambda: [], log=logs.append)
        kw = dict(base, info=info, twin_of=lambda n: None, report_path=os.path.join(td, "r.txt"))
        # the stop-out of the leg's own book, the plan carries the gates and the seconds
        led = os.path.join(td, "a.jsonl")
        cmd_retro(True, "", legs=fam, ledger_path=led, **kw)
        pl = {r["leg"]: r for r in FL.read_ledger(led) if r["kind"] == "plan"}
        check(pl["FAM_ROBO_EURCAD"]["stop_out"] == 50.0 and pl["FAM_ALFA_EURCAD"]["stop_out"] == 81.0, "retro: the stop-out of each leg's own broker: %s" % {k: v["stop_out"] for k, v in pl.items()})
        check(pl["FAM_ROBO_EURCAD"]["gates"] == {"x1.0": {"short": {}, "long": {}}, "x1.6": {"short": {}, "long": {}}} and pl["FAM_ROBO_EURCAD"]["engine_seconds"] == {"x1.0": 0.01, "x1.6": 0.01}, "retro: the plan carries the gates and the engine seconds of the run")
        # an explicit deposit rides in the leg's cfg to the engine functions and is part of the plan identity
        led_d = os.path.join(td, "d.jsonl")
        st["cfgs"].clear()
        cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=led_d, deposit=2500.0, **kw)
        pd_ = [r for r in FL.read_ledger(led_d) if r["kind"] == "plan"][0]
        check(pd_["deposit"] == 2500.0 and pd_["plan"].endswith("+d2500") and st["cfgs"] and all(c == 2500.0 for c in st["cfgs"]) and DEPOSIT_KEY not in fam[0]["cfg"], "retro: the deposit is in the plan and reaches the runner, the family dict is untouched: %s" % st["cfgs"])
        # only complete weeks; a tape with none is said and skipped
        led_w = os.path.join(td, "w.jsonl")
        frame["df"] = _stub_df(mon, mon + WEEK_H + 60.0)
        cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=led_w, **kw)
        wr = [r for r in FL.read_ledger(led_w) if r["kind"] == "week"]
        check(sorted({r["week"] for r in wr}) == ["2026-09-07"] and len(wr) == 2, "retro: the half week that follows is not a row: %s" % sorted({r["week"] for r in wr}))
        frame["df"] = _stub_df(mon, mon + 30.0)
        logs.clear()
        n0 = st["calls"]
        led_n = os.path.join(td, "n.jsonl")
        rc = cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=led_n, **kw)
        check(rc == 0 and st["calls"] == n0 and any("no complete week on the tape, skipped" in x for x in logs) and not [r for r in FL.read_ledger(led_n) if r["kind"] != "x"], "retro: a tape without a complete week is skipped before any engine call")
        # conflicts: a short ledger is recomputed by an engine that moved
        frame["df"] = df2
        led_c = os.path.join(td, "c.jsonl")
        cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=led_c, **kw)
        full = FL.read_ledger(led_c)
        kept = [x for x in full if not (x["kind"] == "week" and x["week"] == "2026-09-14" and x["arm"] == "x1.6")]
        io.open(led_c, "w", encoding="utf-8", newline="").write("".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in kept))
        st["bump"] = 0.5
        logs.clear()
        rc = cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=led_c, **kw)
        st["bump"] = 0.0
        check(rc == 3 and any("CONFLICT with the ledger row" in x for x in logs), "retro: a moved engine against the rows in the ledger is a conflict: rc %s" % rc)
        # --week: no plan (dry run too), a busy gate, the tape that starts at the origin plus six hours, no identity run, the stop-out of the book
        wk = dict(legs=fam, ledger_path=led, **{k: v for k, v in base.items()})
        other = [dict(fam[0], family=os.path.join(td, "live_family_other.json"))]
        io.open(other[0]["family"], "w", encoding="utf-8").write(json.dumps(dict(fam[0]["cfg"], magic=9)))
        check(cmd_week("2026-09-14", False, **dict(wk, legs=other)) == 4, "week: a dry run with a leg that has no plan says so (rc 4)")
        busy = [{"pid": 1, "script": "t999_x", "rss_gb": 9.0, "cpu": 99.0, "children": 1, "idle_poller": False}]
        check(cmd_week("2026-09-14", True, **dict(wk, gate=lambda: busy)) == 5, "week: a busy gate refuses")
        frame["df"] = df3
        counted = []
        n0 = st["calls"]
        rc = cmd_week("2026-09-21", True, **dict(wk, floor_fn=lambda l, lo, hi, so: counted.append(so) or 1.0))
        check(rc == 0 and st["calls"] - n0 == 4 and set(counted) == {50.0, 81.0} and len(counted) == 8, "week: two engine runs a leg and no identity run; each leg's own stop-out in its floors: calls %d, stop-outs %s" % (st["calls"] - n0, sorted(set(counted))))
        frame["df"] = _stub_df(mon + 6.0, mon + 3 * WEEK_H - 48.0)
        logs.clear()
        rc = cmd_week("2026-09-21", True, **dict(wk, legs=[fam[0]]))
        check(rc != 4 and not any("after the plan's origin" in x for x in logs), "week: a tape that starts exactly six hours after the origin is still the plan's tape: rc %s" % rc)
        # two legs with the same family file: the plan of one is not the plan of the other
        twin = _mk_legs(td, [("FAM_ROBO_AAA1", "EURCAD", "robo"), ("FAM_ROBO_AAA2", "EURCAD", "robo")])
        check(sha256_file(twin[0]["family"]) == sha256_file(twin[1]["family"]), "the twin legs share a family file (test premise)")
        frame["df"] = df2
        led_t = os.path.join(td, "t.jsonl")
        cmd_retro(True, "FAM_ROBO_AAA1", legs=twin, ledger_path=led_t, **kw)
        logs.clear()
        check(cmd_week("2026-09-14", False, **dict(wk, legs=[twin[1]], ledger_path=led_t)) == 4 and any("FAM_ROBO_AAA2: no plan for the current family file" in x for x in logs), "week: the plan of another leg with the same family file is not this leg's plan")
        # --week takes the LATEST plan of the leg with its deposit
        frame["df"] = df2
        led_p = os.path.join(td, "p.jsonl")
        cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=led_p, **kw)
        cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=led_p, deposit=2500.0, **kw)
        frame["df"] = df3
        st["cfgs"].clear()
        rc = cmd_week("2026-09-21", True, **dict(wk, legs=[fam[0]], ledger_path=led_p))
        new = [r for r in FL.read_ledger(led_p) if r.get("week") == "2026-09-21" and r["kind"] == "week"]
        check(rc == 0 and len(new) == 2 and all(r["plan"].endswith("+d2500") for r in new) and st["cfgs"] and all(c == 2500.0 for c in st["cfgs"]), "week: the latest plan of the leg and its deposit: %s %s" % ([r["plan"] for r in new], st["cfgs"]))
        # the report and the score read the forward ledger given to them
        fwd_path = os.path.join(td, "fwd.jsonl")
        io.open(fwd_path, "w", encoding="utf-8").write(json.dumps({"kind": "obs", "scored": True, "bot": "FAM_ROBO_EURCAD", "week": "2026-09-14", "cycles": 11}) + "\n")
        g = globals()
        real_fwd = g["FORWARD_LEDGER"]
        try:
            g["FORWARD_LEDGER"] = fwd_path
            frame["df"] = df2
            rp1 = os.path.join(td, "rp1.txt")
            cmd_retro(True, "FAM_ROBO_EURCAD", legs=fam, ledger_path=os.path.join(td, "f.jsonl"), **dict(kw, report_path=rp1))
            rp2 = os.path.join(td, "rp2.txt")
            cmd_report(os.path.join(td, "f.jsonl"), rp2, log=lambda *_a: None)
        finally:
            g["FORWARD_LEDGER"] = real_fwd
        for nm, path in (("retro", rp1), ("report", rp2)):
            body = io.open(path, encoding="utf-8").read()
            check("live bot closed  11 cycles" in body and "== 2. THE WEEKS, PAIRED PER LEG" in body and "2026-09-14" in body, "%s: the forward ledger given reaches the report and the ledger is the one asked for" % nm)


def _t_mini2(check, near) -> None:
    import tempfile
    mon = h_of_label("2026-09-07")
    with tempfile.TemporaryDirectory() as td:
        fam = _mk_legs(td, [("FAM_ROBO_EURCAD", "EURCAD", "robo")])
        df3 = _stub_df(mon, mon + 3 * WEEK_H - 48.0)
        st, logs = {"thr": 10 ** 9}, []

        def runner(d, c):
            return _stub_runner(d, c, bump=0.5 if len(d) > st["thr"] else 0.0)
        ok_probe = lambda d, c: {s: {"pips": float(effective_side(c, s)[STEP_FIELD])} for s in ("buy", "sell")}          # noqa: E731
        mk = dict(legs=fam, runner=runner, ref_runner=_stub_ref, prober=ok_probe, gate=lambda: [], log=logs.append, core=CORE_EXPECT, report_path=None, loader=lambda sd: (df3, {"seams": 0, "zero_records": 0}))
        L = lambda name: os.path.join(td, name)                      # noqa: E731
        # an explicit deposit rides in the leg to every engine call of the mini-run
        seen_dep = []

        def runner_d(d, c):
            seen_dep.append(c.get(DEPOSIT_KEY))
            return _stub_runner(d, c)
        cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("9.jsonl"), deposit=700.0, **dict(mk, runner=runner_d))
        check(len(seen_dep) == 3 and all(x == 700.0 for x in seen_dep) and DEPOSIT_KEY not in fam[0]["cfg"], "mini: the deposit reaches the three engine runs: %s" % seen_dep)
        # an inactive leg and a gate that is busy
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("1.jsonl"), **dict(mk, legs=[dict(fam[0], active=False, why_not="x")])) == 2, "mini: an inactive leg is refused")
        # the first add: only the buy arm wrong; and a gap that is nearer the old step than the new one
        pr_buy_old = lambda d, c: {"buy": {"pips": 4.0}, "sell": {"pips": float(effective_side(c, "sell")[STEP_FIELD])}}          # noqa: E731
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("2.jsonl"), **dict(mk, prober=pr_buy_old)) == 1, "mini: ONE wrong first add among four fails the patch (not the last one alone)")
        pr_mid = lambda d, c: {"buy": {"pips": 5.0}, "sell": {"pips": float(effective_side(c, "sell")[STEP_FIELD])}}          # noqa: E731
        check(cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("3.jsonl"), **dict(mk, prober=pr_mid)) == 1, "mini: a gap between the old and the new step, nearer to neither, is not a fired patch")
        # the good run, its log and its row
        logs.clear()
        rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("4.jsonl"), now=5.0, **{k: v for k, v in mk.items() if k != "core"})
        row = FL.read_ledger(L("4.jsonl"))[0]
        txt = "\n".join(logs)
        check(rc == 0 and row["core"] == _core8() and row["written"] == 5.0 and near(row["us_per_tick"], 1e6 * 0.02 / (2 * 240), 1e-6) and near(row["secs"], 0.02) and row["prefix_identical"] is True, "mini row: the core read from the engine, the speed per tick and in microseconds: %s" % row)
        nlook = [x for x in logs if "no look-ahead" in x][0]
        check(int(re.findall(r"\((\d+) cycles\)", nlook)[0]) > 0, "mini: the look-ahead judgement names the cycles it compared: %s" % nlook)
        ctl_n = int(re.findall(r"x1\.0\s+cycles closed\s+(\d+)", txt)[0])
        arm_n = int(re.findall(r"x1\.6\s+cycles closed\s+(\d+)", txt)[0])
        check(arm_n < ctl_n, "mini: the arm's row is the arm's: %d against %d" % (arm_n, ctl_n))
        # a run of two weeks that disagrees before the week end
        st["thr"] = 300
        logs.clear()
        rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("5.jsonl"), **mk)
        r5 = FL.read_ledger(L("5.jsonl"))[0]
        st["thr"] = 10 ** 9
        check(rc == 1 and r5["prefix_identical"] is False and any("[FAIL] no look-ahead" in x for x in logs), "mini: a longer run that disagrees before the week end fails the judgement: rc %s" % rc)
        # the existing static twin disagrees: the row says so
        rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("6.jsonl"), **dict(mk, ref_runner=lambda d, c: _stub_runner(d, c, bump=1.0)["rows"]))
        check(rc == 1 and FL.read_ledger(L("6.jsonl"))[0]["identical"] is False, "mini: the row of a disagreeing twin says identical = false")
        # the week after the judged one is not whole: no prefix judgement
        part = _stub_df(mon, mon + WEEK_H + 60.0)
        rc = cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("7.jsonl"), **dict(mk, loader=lambda sd: (part, {"seams": 0, "zero_records": 0})))
        check(rc == 0 and FL.read_ledger(L("7.jsonl"))[0]["prefix_identical"] is None, "mini: a following week that is not whole gives no prefix judgement: rc %s" % rc)
        # the frozen band of the forward ledger: the judged week only, edges inclusive
        fwd_path = os.path.join(td, "fwd.jsonl")
        io.open(fwd_path, "w", encoding="utf-8").write("\n".join(json.dumps(x) for x in (
            {"kind": "pred", "bot": "FAM_ROBO_EURCAD", "week": "2026-09-14", "cycles_p5": 1, "cycles_p95": 2}, {"kind": "pred", "bot": "FAM_ROBO_EURCAD", "week": "2026-09-07", "cycles_p5": ctl_n, "cycles_p95": ctl_n},
            {"kind": "obs", "scored": True, "bot": "FAM_ROBO_EURCAD", "week": "2026-09-07", "cycles": 99})) + "\n")
        g = globals()
        real_fwd = g["FORWARD_LEDGER"]
        try:
            g["FORWARD_LEDGER"] = fwd_path
            logs.clear()
            cmd_mini("FAM_ROBO_EURCAD", "2026-09-07", ledger_path=L("8.jsonl"), **mk)
        finally:
            g["FORWARD_LEDGER"] = real_fwd
        fl = [x for x in "\n".join(logs).splitlines() if "forward ledger T-589" in x][0]
        check(("band of closed cycles %d..%d (frozen before the week)" % (ctl_n, ctl_n)) in fl and "- inside the band" in fl and "the live bot closed 99 cycles" in fl, "mini: the band of the judged week, the edges inclusive: %s" % fl)


def _t_source(check, near) -> None:
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(CORE_EXPECT == "41c36b9f" and DEPTH_EVENT == 12 and EST_US_PER_TICK == 4.0 and BOOK_OF_LOGIN == {67204755: "robo", 2000125748: "alfa"}, "constants of the brief")
    check("import tape_files as TF" in src, "every read of a tape goes through tape_files")
    ap = build_parser()
    a = ap.parse_args(["--retro", "--run", "--leg", "A,B"])
    check(a.retro and a.run and a.leg == "A,B" and not a.mini and not a.week and not ap.parse_args(["--retro"]).run and ap.parse_args(["--week", "2026-10-26", "--run"]).week == "2026-10-26", "the command line")


def self_test() -> int:
    """The self-test starts no process and calls no engine: subprocess.run / Popen are replaced by a raiser for its whole duration, and the engine is a stand-in (the class of memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t617_shadow_twin self-test: a process start was attempted")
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
    for fn in (_t_steps, _t_legs, _t_io, _t_run, _t_weeks, _t_gate, _t_ledger, _t_plan, _t_score, _t_flows, _t_flows2, _t_more, _t_five, _t_more2, _t_mini2, _t_report, _t_commands, _t_source):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    if bad:
        for m in bad:
            print("  - " + m)
        print("t617_shadow_twin self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t617_shadow_twin: OK (%.1f s: the lever formula and the patched family copy with realised multipliers, the leg rule (enabled, landing, evidence, tape), weeks and their boundaries, the row of a week by hand "
          "(closed at w0 in, at w1 out; the open cycle's age; the mark; the floor windows), the heavy-gate tolerance of an idle farm client, the append-only ledger with conflicts, predictions (36)-(39) at their bars, "
          "the retro / week / mini flows on a stand-in engine: resume, drift, no plan, retention, a failed identity writes no week row, every FAIL branch of the judged mini-run; the report; the source lints)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
