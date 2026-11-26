#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# table:ok - the paired tables below are built from hourly legs of run documents (t514.cell_metric), not from cards, so scripts/verdict_table.py cannot take them; each one is PAIRED (an arm against its parent on the same window), DECOMPOSED (closed profit and end mark apart, floor apart) and carries a trades column
"""T-613 STAGE 1: THE PLAN EMITTER, THE JUDGED MINI-RUN, THE LAUNCHER AND THE SCORER of the R1 wide-step campaign, history eras on the FARM through scripts/t614_farm_hist.py.

The stage is designed in docs/tasks.yaml T-613 (accept (2), note_1019, scored_1019probe, predict_1019s1: the predictions and their decision rules were WRITTEN before any stage-1 run and are not edited here).
This module BUILDS the jobs, JUDGES a mini-run, LAUNCHES the fleet (only when the duty session calls it) and SCORES predictions (1)-(11) of predict_1019s1 by their own text.  It starts no engine locally; the
only machine it talks to is the farm, through t614's own SshFarm, and only in --mini and --launch.

DEFINITIONS (fixed before any stage-1 outcome existed)
  PAIRS, ERAS    the seven pairs with documents in both eras (AUDCAD EURCAD GBPCAD GBPCHF NZDCHF USDCAD USDJPY); early 2010-05-20..2014-12-01, mid 2015-01-20..2022-05-01 (t614 windows).
  S              the geometric mean of the buy and sell BASE step, exactly t612_hangfree_rules.geometry (champion card config with the candidate's patch laid over it).
  S1a  FRESH DRAW seed 1019.  Per pair the draw is scripts/t509_rank_transfer.fresh_draw (the champion of today as baseline, the same fields, bands and take floor as seed 1004) read as ONE uniform stream of
        names in draw order (a prefix of a longer draw is the shorter draw).  CONTROLS = the first 12 names of the stream (the unconditioned draw).  The R1 STRATUM = the first 8 names, in stream order and
        from stream position 13 on (so a candidate is never both), of each dose band of S: band1 [q75,q85), band2 [q85,q95), band3 [q95,max], the quantiles being those of the S distribution of the SEED-1004
        draw of the pair (logs/t509/fresh_<SYM>.json, all of its candidates; quantile = t612.quantile, linear interpolation); a band is half open at its upper edge and the lowest edge is inclusive.  The stream is
        drawn longer (600, 1200, ... up to 9600 names) until every band holds 8.  A candidate whose name is also in the seed-1004 draw is skipped from the R1 stratum and listed (an identical config is not fresh).
        36 candidates a pair, 7 x 36 x 2 eras = 504 jobs, adaptive route (static False, driver per_side), sub-directory s1a (documents logs/t614_farm_pool/s1a/<SYM>_f_<hex>_<window>.farm.json.gz; the
        seed-1004 documents live in logs/t485_hist/pool: another tree, and the key of a job starts with 's1a__').
  S1b  PAIRED DOSE ARMS on the 8 existing candidates per pair (logs/t509/levp_<SYM>.json parent_of; parents f_<hex> exist in logs/t485_hist/pool for both eras).  The patch is computed against the candidate's OWN config
        (champion card config + the parent's patch from logs/t509/fresh_<SYM>.json) with the SAME formula as t514_lever_tournament.GEOM_SCALE / patch_for('st130') used by t594_lever_paired for w13 and q70:
        max(floor, int(round(value x k))), floors 2 pips (step) and 5 pips (take).  w16 = step x1.6 on both sides, take held; w16t = step AND take x1.6, q = take/step held up to the rounding; md = mult_stop_base lowered
        by 3 on both sides, never below 1, a side whose value is 0 ('uncapped natively', python_bridge/engine/settings.py:141) or 1 is LEFT AS IT IS and the arm of a candidate that changes on neither side is not emitted.
        Names w16_<hex>, w16t_<hex>, md_<hex> (the arm tag and the hex of the f_ parent), sub s1b.  Every patched config goes through SupervisorConfig.validate() (t514.config_problems); every note (a side left
        as it is, a repair, a dropped arm) is printed and stored in the row.  There is no coupled field to repair for these three arms (the tier fields are knee counts, not pips); the check is the validate().
  S1c  STATIC TWINS (the route of the live bots) of every S1a candidate: static True (use_adx_gate False is added by the farm worker exactly as run_history does), same arm name f_<hex>, sub s1c.  Rows carry
        stage 1 for EURCAD, USDJPY, GBPCHF and stage 2 for the rest: the farm queue sorts job files by key, so the ORDER of a plan cannot be set in the plan, only by launching stages one after the other.
  S1d  DOSE LADDER ON THE 7 CHAMPIONS (resolver t485_reserve.champion_ref = champions.effective): history cells on the farm, arms noop (the t514 no-op patch), st160 (step x1.6 both sides, take held) and st200 (x2.0),
        sub s1d, 7 x 3 x 2 = 42 jobs.  st130 is NOT recomputed: its documents logs/t485_hist/t514/<SYM>_st130_<window>.json.gz exist and are read.  The noop is run on the farm so that the arms are compared with a control of
        the SAME machine; the local noop documents of t514 are the parity reference of that control (the farm noop must be bit-identical to the local one, section by section).  OURS (2022-06-01..2026-07-15) goes through
        t514's --farm machinery, which cannot take st160 / st200 without an edit (GEOM_SCALE knows only tp70 and st130): this module writes the job plan (--plan s1d_ours) and carries the dispatch (--ours-farm LEG)
        as a copy of t514.farm_ours with arms and catalog of its own (run_catalog/T613_S1D).  The builder did NOT launch it.
  BASKET     a cycle of 365 days or more (an open cycle counts at its age at the tape end); HANG-FREE = no basket; STUCK DAYS = days beyond day 180 (t612 / t594 definitions, through t613_probe.extras_of).
  RELATIVE RATE of a group = observed baskets over the count expected at the pair-era base rate of the CONTROLS of the same draw (sum of baskets of the group over the sum, over its members, of the control mean
        baskets per candidate of the member's pair-era).  A pair-era whose controls have no basket contributes nothing and is listed.
  PAIRED     an arm against its parent / control on the SAME window: won / lost / tied by the yearly ratio with the project's tie band (t594_age_report.tie_verdict); income is only ever a DIFFERENCE, split into
        closed profit (cycles closed inside the window) and end mark (income minus closed profit); the floor is the piggy-bank floor of t508 (a ratio, always positive); a trades column is in every table.
  BLOCKS     episode blocks = pair x window x half-year of the open date (t612): the bootstrap resamples the half-years of every pair-era cell ('cell') or one calendar draw shared by all pairs of an era ('calendar').

COMMANDS
    python -X utf8 scripts/t613_stage1.py --self-test
    python -X utf8 scripts/t613_stage1.py --draw [--syms A,B]                  # writes logs/t613/fresh1019_<SYM>.json (deterministic; refuses to overwrite a DIFFERENT draw; never touches logs/t509)
    python -X utf8 scripts/t613_stage1.py --plan s1a|s1b|s1c|s1d|s1d_ours --write logs/t613/plan_<name>.json
    python -X utf8 scripts/t613_stage1.py --check-plan logs/t613/plan_s1a.json # lint: keys, arm/patch pairing, validate(), the champion of today against the one the rows were built around, tapes in the manifest, local reference documents, resume state
    python -X utf8 scripts/t613_stage1.py --mini [--dry]                       # the judged mini-run: 7 jobs of the 7 kinds + 4 parity jobs on the pairs the T-614 proof did not cover; writes docs/reports/T613_stage1_mini.txt
    python -X utf8 scripts/t613_stage1.py --launch PLAN [--stage N] [--era early|mid] [--dry]   # check-code must exit 0, the plan sha is printed, the lint must be clean; per group (stage, era) ships the jobs, starts the
                                                                                          # memory-admission scheduler and collects the results in chunks of 12 (t614's own --wait would hold every result of a
                                                                                          # plan in memory at once: 500 results are tens of GB); --dry stops after the fleet is chosen, nothing is shipped
    python -X utf8 scripts/t613_stage1.py --progress                           # documents written per plan
    python -X utf8 scripts/t613_stage1.py --score [--no-money] [--write PATH]  # predictions (1)-(11) of predict_1019s1 HIT / MISS by their text, the paired tables
    python -X utf8 scripts/t613_stage1.py --ours-farm LEG                      # S1d on OUR tape (copy of t514.farm_ours); NOT run by the builder

THE MINI-RUN OF 19.10 (docs/reports/T613_stage1_mini.txt) FOUND TWO THINGS THAT ARE IN THIS CODE.  (1) The md arm of USDCAD f_dfe84a2d reproduced its parent cycle for cycle: mult_stop freezes only the GROWTH of the lot factor (python_bridge/lot_tiers.py
lot_factor), so with a flat factor, or with the lot cap already binding below the lowered stop, the ladder does not change; plan_s1b now drops such an arm (the lot of every knee is compared by t363_geometry.ladder, as t594_lever_paired does
for the lot family), 29 of the 55 md arms.  (2) The farm scheduler starts one job per 45 s (t614_farm_worker.RAMP_S): a job of D seconds keeps D/45 workers busy, so an early job (about 150 s) fills 3 to 4 workers and the fleet of 10 is never reached;
the stage is bound by the start rate (about 80 jobs an hour), not by the fleet.

PROVENANCE OF THE CONSTANTS: the draw (seed 1019, 12 controls, 3 bands of 8, quantiles 0.75 / 0.85 / 0.95 of seed 1004) and the arms (w16, w16t, md, st160, st200) are the builder brief of the duty session (19.10.2026)
as written into docs/tasks.yaml T-613 predict_1019s1; the thresholds of the scorer are the text of predict_1019s1 (1) 1.5 in both eras; (2) 15 percent; (3) 5 of 7 pairs; (4) 1.3; (5) more than half; (6) 15 percent and
more than half; (7) smaller, 3 points; (8) more than half; (9) 12 and 20 percent; (10) 4 of 7; (11) 1.0; the bootstrap size 2000 and seeds 6141 / 6142 were chosen when this module was written, before the first number.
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

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t612_hangfree_rules as T                # noqa: E402 - corpus helpers, quantile, geometry, bootstrap machinery (never edited)
import t613_probe as P0                        # noqa: E402 - extras_of: baskets, stuck days, blocks, closed profit from a run document (never edited)
import t614_farm_hist as T14                   # noqa: E402 - the farm path: plan_jobs, run_jobs, collect, check-code (never edited)
import t614_farm_worker as W                   # noqa: E402 - effective_patch, fleet_size

SCHEMA = 1
PROV = T14.PROV                                # the Cyrillic word the T-612 report opens its second line with
LOG_DIR = os.path.join(ROOT, "logs", "t613")
DRAW_PATH = os.path.join(LOG_DIR, "fresh1019_%s.json")
PLAN_PATH = os.path.join(LOG_DIR, "plan_%s.json")
UNIT_DIR = os.path.join(LOG_DIR, "s1_units")
OLD_DRAW_PATH = os.path.join(ROOT, "logs", "t509", "fresh_%s.json")
LEVP_PATH = os.path.join(ROOT, "logs", "t509", "levp_%s.json")
MINI_REPORT = os.path.join(ROOT, "docs", "reports", "T613_stage1_mini.txt")
SCORE_REPORT = os.path.join(ROOT, "docs", "reports", "T613_stage1_score.txt")
OURS_CATALOG = os.path.join(ROOT, "run_catalog", "T613_S1D")
OURS_WINDOW = ("2022-06-01", "2026-07-15")

PAIRS = tuple(T.PAIRS_BOTH) + ("EURUSD", "NZDUSD")
ERAS = tuple(T.ERAS)
SEED, OLD_SEED = 1019, 1004
Q_EDGES = (0.75, 0.85, 0.95)
BAND_LABELS = ("r1_band1", "r1_band2", "r1_band3")
STRATA = ("control",) + BAND_LABELS
N_CTRL, PER_BAND = 12, 8
STREAM_N0, STREAM_NMAX = 600, 9600
SUB = {"s1a": "s1a", "s1b": "s1b", "s1c": "s1c", "s1d": "s1d", "par": "par", "s3": "s3"}
FIRST_STATIC = ("EURCAD", "USDJPY", "GBPCHF")          # the brief: static twins of these pairs first
STEP, TAKE, STOP = "grid_step_base_pips", "take_proffit_base_pips", "mult_stop_base"
STEP_FLOOR, TAKE_FLOOR = 2, 5                          # t514.GEOM_SCALE floors
K_W16 = 1.6
DEPTH_DROP = 3
S1B_ARMS = ("w16", "w16t", "md")
S1D_ARMS = ("noop", "st160", "st200")
ST_K = {"st130": 1.3, "st160": 1.6, "st200": 2.0}
BOOT_N, BOOT_SEED = 2000, 6141
EARLY_FLEET, MID_FLEET = 10, 5                         # T-614: fleet by memory at the 15.0 / 27.4 GB prices on 183 GB with the 20 GB reserve
MAX_POLL_FAILS = 10                                    # consecutive failed polls (ssh down) before the launcher stops waiting; the farm goes on, a second --launch resumes
COLLECT_CHUNK = 12                                     # results pulled, turned into documents and dropped per call (collect() keeps every result of a call in memory)
PLAN_KINDS = ("s1a", "s1b", "s1c", "s1d")

# the scorer: the numbers of predict_1019s1 (docs/tasks.yaml T-613), word for word
P1_LIFT = 1.5
P2_FALL = 0.15
P3_PAIRS = 5
P4_LIFT = 1.3
P6_DROP, P6_WIN = 0.15, 0.5
P7_POINTS = 0.03
P9_ST160, P9_ST200 = 0.12, 0.20
P10_LEGS = 4
P11_RATIO = 1.0


def say(msg):
    print(msg)
    sys.stdout.flush()


EPS = 1e-9                                             # a threshold met to nine digits is met (1 - 0.8 is 0.19999999999999996 in floating point)


def ge(a, b) -> bool:
    return a >= b - EPS


def le(a, b) -> bool:
    return a <= b + EPS


def _f(v, spec="%.3f", none="n/a"):
    return none if v is None else spec % v


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ============================================================================== the draw: seed 1019, R1 stratum in three dose bands, 12 controls

def thresholds(old_S: list) -> dict:
    """The dose edges: the 0.75 / 0.85 / 0.95 quantiles of the S values of the seed-1004 draw (t612.quantile)."""
    if not old_S:
        raise ValueError("no S values of the seed-1004 draw")
    q = [T.quantile(old_S, p) for p in Q_EDGES]
    return {"q75": q[0], "q85": q[1], "q95": q[2], "n_old": len(old_S), "max_old": max(old_S)}


def band_of(S, thr: dict):
    """The dose band of an S value: [q75,q85) band1, [q85,q95) band2, [q95,max] band3 (inclusive lower edges, open top); None below q75."""
    if S >= thr["q95"]:
        return "r1_band3"
    if S >= thr["q85"]:
        return "r1_band2"
    if S >= thr["q75"]:
        return "r1_band1"
    return None


class NotEnough(Exception):
    pass


def select_strata(stream: list, S_of: dict, thr: dict, exclude=(), n_ctrl: int = N_CTRL, per_band: int = PER_BAND) -> tuple:
    """({stratum: [names]}, skipped): controls = the first n_ctrl names of the stream; each band = the first per_band names, in stream order and from position n_ctrl on, that fall in the band and are not in `exclude`
    (the names of the seed-1004 draw: skipped and listed).  NotEnough when the stream is too short for a band."""
    if len(stream) < n_ctrl:
        raise NotEnough("the stream holds %d names, fewer than the %d controls" % (len(stream), n_ctrl))
    exclude = set(exclude)
    out = {"control": list(stream[:n_ctrl])}
    for b in BAND_LABELS:
        out[b] = []
    skipped = []
    for nm in stream[n_ctrl:]:
        b = band_of(S_of[nm], thr)
        if b is None:
            continue
        if nm in exclude:
            skipped.append(nm)
            continue
        if len(out[b]) < per_band:
            out[b].append(nm)
        if all(len(out[x]) >= per_band for x in BAND_LABELS):
            break
    short = [b for b in BAND_LABELS if len(out[b]) < per_band]
    if short:
        raise NotEnough("the stream of %d names holds fewer than %d candidates in %s" % (len(stream), per_band, ", ".join(short)))
    return out, skipped


def champ_inputs(sym: str) -> tuple:
    """(champion card config, book pad, champion padded config, (catalog, run_id8)) - the preamble of t509.fresh_pick."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    import t485_reserve as R
    rm.set_profile("robo")
    champ = dict(cardfile.read_json(str(cardfile.resolve(rm.champion_of(sym)["source"])))["config"])
    return champ, rm.book_pad(sym, "robo"), rm.champion_config(sym, "robo"), R.champion_ref(sym)


def old_draw(sym: str, fmt: str = OLD_DRAW_PATH) -> dict:
    with io.open(fmt % sym, encoding="utf-8") as f:
        return json.load(f)


def draw_pair(sym: str, base: dict, old: dict, fresh_doc_fn, ref: tuple, n0: int = STREAM_N0, nmax: int = STREAM_NMAX, log=say) -> dict:
    """The draw document of a pair: fresh_doc_fn(n) is t509.fresh_doc(...) at seed 1019 for a stream of n names.  The champion of today must be the one the seed-1004 draw was made around."""
    want = old.get("champion_ref") or {}
    if (want.get("catalog"), str(want.get("run_id"))[:8]) != (ref[0], str(ref[1])[:8]):
        raise SystemExit("[T-613] %s: the champion of today is %s/%s, the seed-1004 draw was made around %s/%s - the dose edges would not mean the same thing" % (
            sym, ref[0], str(ref[1])[:8], want.get("catalog"), str(want.get("run_id"))[:8]))
    old_names = [n for n in old["chosen"] if n not in ("champion", "noop")]
    old_S = [T.geometry(base, old["patch"][n])["S"] for n in old_names]
    thr = thresholds(old_S)
    n = n0
    while True:
        full = fresh_doc_fn(n)
        names = [x for x in full["chosen"] if x != "champion"]
        S_of = {}
        for nm in names:
            g = T.geometry(base, full["patch"][nm])
            if g is None:
                raise SystemExit("[T-613] %s %s: no geometry (a base step or take is missing)" % (sym, nm))
            S_of[nm] = g["S"]
        try:
            strata, skipped = select_strata(names, S_of, thr, exclude=old_names)
            break
        except NotEnough as e:
            log("[T-613] %s: %s - drawing a longer stream" % (sym, e))
            if n * 2 > nmax:
                raise SystemExit("[T-613] %s: even %d names do not fill the bands (%s)" % (sym, n, e))
            n *= 2
    chosen = [nm for st in STRATA for nm in strata[st]]
    collisions = sorted(set(chosen) & set(old_names))
    doc = {k: full[k] for k in ("symbol", "source", "seed", "tp_floor", "fields", "bounds", "coupled_caps", "champion_ref", "gate_applied", "champion", "champion_padded")}
    doc.update({"n": len(chosen), "draw": dict(full["draw"], stream=n),
                "note": "T-613 stage 1 draw, seed %d: %d candidates = %d controls (the first %d names of the unconditioned stream) + %d R1 candidates in three dose bands of %d (S at or above the q75 of the seed-%d draw); "
                        "no passport gate, no selection of any kind" % (SEED, len(chosen), N_CTRL, N_CTRL, 3 * PER_BAND, PER_BAND, OLD_SEED),
                "chosen": ["champion"] + chosen, "patch": {nm: full["patch"][nm] for nm in chosen}, "padded": {nm: full["padded"][nm] for nm in chosen},
                "stratum": {nm: st for st in STRATA for nm in strata[st]}, "strata": {st: list(strata[st]) for st in STRATA},
                "thresholds": thr, "S": {nm: S_of[nm] for nm in chosen}, "skipped_collisions": skipped, "collisions_with_old": collisions,
                "old_seed": OLD_SEED, "stream_names": n})
    return doc


def same_draw(a: dict, b: dict) -> list:
    """The keys in which two draw documents differ (the identity of a draw)."""
    return [k for k in ("seed", "tp_floor", "fields", "champion_ref", "thresholds", "strata", "patch") if a.get(k) != b.get(k)]


def write_draw(doc: dict, path: str) -> str:
    """Write the draw; an existing file of ANOTHER draw is refused and left as it is; the same draw is rewritten byte for byte."""
    try:
        with io.open(path, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if isinstance(old, dict):
        gap = same_draw(old, doc)
        if gap:
            raise SystemExit("[T-613] %s already holds ANOTHER draw (differs in: %s) - it is not overwritten; move it aside by hand" % (os.path.basename(path), ", ".join(gap)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(doc, f, ensure_ascii=False, sort_keys=True, indent=1)
    os.replace(tmp, path)
    return path


def cmd_draw(syms, log=say) -> int:
    import t509_rank_transfer as T9
    for sym in syms:
        champ, pad, champ_padded, ref = champ_inputs(sym)
        base = T.default_base(sym)
        old = old_draw(sym)
        doc = draw_pair(sym, base, old, lambda n, sym=sym, champ=champ, pad=pad, cp=champ_padded, ref=ref: T9.fresh_doc(sym, champ, pad, cp, ref, n, SEED, T9.FRESH_TP_FLOOR), ref, log=log)
        path = write_draw(doc, DRAW_PATH % sym)
        thr = doc["thresholds"]
        cnt = dict((b, len(doc["strata"][b])) for b in STRATA)
        log("[T-613] %s: stream %d names, q75 %.3f q85 %.3f q95 %.3f (seed-1004 n %d, max %.3f), strata %s, collisions with seed 1004: %s, skipped in the R1 draw: %s -> %s" % (
            sym, doc["stream_names"], thr["q75"], thr["q85"], thr["q95"], thr["n_old"], thr["max_old"], cnt, doc["collisions_with_old"] or "none", doc["skipped_collisions"] or "none", os.path.relpath(path, ROOT)))
    return 0


def load_draw(sym: str, fmt: str = DRAW_PATH) -> dict:
    with io.open(fmt % sym, encoding="utf-8") as f:
        return json.load(f)


# ============================================================================== arms: the patch of a dose arm against the candidate's own config

def scaled(v, k: float, lo: int) -> int:
    """max(lo, int(round(v x k))): the formula of t514_lever_tournament.GEOM_SCALE / patch_for (st130, tp70)."""
    return max(lo, int(round(float(v) * k)))


def geom_patch(cfg: dict, k_step=None, k_take=None) -> dict:
    """The base step (floor 2 pips) and/or base take (floor 5 pips) of both sides scaled; a side the config does not carry is left out."""
    out = {}
    for side in ("buy", "sell"):
        if k_step and cfg.get("%s_%s" % (STEP, side)):
            out["%s_%s" % (STEP, side)] = scaled(cfg["%s_%s" % (STEP, side)], k_step, STEP_FLOOR)
        if k_take and cfg.get("%s_%s" % (TAKE, side)):
            out["%s_%s" % (TAKE, side)] = scaled(cfg["%s_%s" % (TAKE, side)], k_take, TAKE_FLOOR)
    return out


def depth_patch(cfg: dict, drop: int = DEPTH_DROP) -> tuple:
    """(patch, notes): mult_stop_base lowered by `drop` on both sides, never below 1.  A side at 0 ('uncapped natively') or at 1 stays as it is - lowering would turn 'uncapped' into 'frozen at knee 1' or change nothing."""
    out, notes = {}, []
    for side in ("buy", "sell"):
        f = "%s_%s" % (STOP, side)
        v = int(cfg.get(f) or 0)
        if v == 0:
            notes.append("%s is 0 (uncapped natively): left as it is" % f)
        elif v == 1:
            notes.append("%s is 1: nothing below it, left as it is" % f)
        else:
            out[f] = max(1, v - drop)
    return out, notes


def arm_patch(cfg: dict, arm: str) -> tuple:
    """(extra patch over `cfg`, notes) of a stage-1 arm: w16, w16t, md (S1b) and st130 / st160 / st200 (S1d, ST_K).  An empty patch means the arm changes nothing for this config."""
    if arm == "w16":
        return geom_patch(cfg, K_W16), []
    if arm == "w16t":
        return geom_patch(cfg, K_W16, K_W16), []
    if arm == "md":
        return depth_patch(cfg)
    if arm in ST_K:
        return geom_patch(cfg, ST_K[arm]), []
    raise ValueError("unknown arm %r" % (arm,))


def cfg_problems(sym: str, cfg: dict) -> list:
    """validate() messages of the config the run would build (t514.config_problems, the engine's own check, asked before any run)."""
    import t514_lever_tournament as K
    return K.config_problems(sym, cfg)


# ============================================================================== plans

def cref_text(doc) -> str:
    """'catalog/run_id8' of the champion a draw document was made around, '' when it records none."""
    ref = (doc or {}).get("champion_ref") or {}
    return ("%s/%s" % (ref.get("catalog"), str(ref.get("run_id"))[:8])) if ref else ""


def row(sym, era, arm, patch, static, sub, kind, **meta) -> dict:
    r = {"sym": sym, "era": era, "arm": arm, "config_patch": dict(patch), "static": bool(static), "interleaved": False, "sub": sub, "kind": kind}
    r.update(meta)
    return r


def plan_s1a(draws: dict) -> list:
    rows = []
    for sym in PAIRS:
        d = draws[sym]
        for era in ERAS:
            for st in STRATA:
                for nm in d["strata"][st]:
                    rows.append(row(sym, era, nm, d["patch"][nm], False, SUB["s1a"], "s1a", stratum=st, seed=SEED, S=d["S"][nm], champion=cref_text(d)))
    return rows


def plan_s1c(draws: dict) -> list:
    rows = []
    for sym in PAIRS:
        d = draws[sym]
        for era in ERAS:
            for st in STRATA:
                for nm in d["strata"][st]:
                    rows.append(row(sym, era, nm, d["patch"][nm], True, SUB["s1c"], "s1c", stratum=st, seed=SEED, S=d["S"][nm], stage=1 if sym in FIRST_STATIC else 2, champion=cref_text(d)))
    rows.sort(key=lambda r: (r["stage"], FIRST_STATIC.index(r["sym"]) if r["sym"] in FIRST_STATIC else 0, r["sym"], r["era"]))
    return rows


def levp_parents(levp: dict) -> list:
    """The f_ parents of the lever twins of a levp document, in chosen order, each once."""
    out = []
    for nm in levp["chosen"]:
        if nm == "champion":
            continue
        p = (levp.get("parent_of") or {}).get(nm) or ("f_" + nm.split("_", 1)[1])
        if p not in out:
            out.append(p)
    return out


def ladder_lots(cfg: dict, side: str) -> list:
    """The lot of every knee 1..max_open_orders of one side, by the engine's own formula (t363_geometry.ladder: the multiplier chain, the coefficient cap, the rounding)."""
    import t363_geometry as T3
    return T3.ladder(T3.eng_of(cfg, side))["lots"]


def ladder_same_cfg(cfg0: dict, cfg1: dict) -> bool:
    """True when two configs build the same lot ladder on both sides: a run of the second must then reproduce the first cycle for cycle (the lot arms of t594_lever_paired are skipped by the same test)."""
    return all(ladder_lots(cfg0, side) == ladder_lots(cfg1, side) for side in ("buy", "sell"))


def plan_s1b(base_of, fresh_of, levp_of, problems=cfg_problems, ladder_same_fn=None) -> tuple:
    """(rows, notes): w16 / w16t / md of the 8 existing candidates per pair, both eras.  base_of(sym) = the champion's card config, fresh_of(sym) = the seed-1004 draw document, levp_of(sym) = the levp document.
    The md arm of a candidate whose lot ladder stays as it is (the lot cap already binds below the lowered stop: found by the mini-run of 19.10, M5 reproduced its parent cycle for cycle) is not emitted and is said."""
    ladder_same_fn = ladder_same_fn or ladder_same_cfg
    rows, notes = [], []
    for sym in PAIRS:
        base, fresh, levp = base_of(sym), fresh_of(sym), levp_of(sym)
        for par in levp_parents(levp):
            ppatch = dict(fresh["patch"][par])
            cfg = dict(base)
            cfg.update(ppatch)
            for arm in S1B_ARMS:
                extra, nts = arm_patch(cfg, arm)
                nm = "%s_%s" % (arm, par.split("_", 1)[1])
                if not extra:
                    notes.append("%s %s: NOT EMITTED - the arm changes nothing (%s)" % (sym, nm, "; ".join(nts) or "no field to scale"))
                    continue
                if arm == "md" and ladder_same_fn(cfg, dict(cfg, **extra)):
                    notes.append("%s %s: NOT EMITTED - the lot ladder stays the candidate's own (the lot cap binds below the lowered stop): the run would repeat its parent cycle for cycle" % (sym, nm))
                    continue
                patch = dict(ppatch)
                patch.update(extra)
                bad = problems(sym, dict(base, **patch))
                if bad:
                    notes.append("%s %s: NOT EMITTED - the scaled config is invalid: %s" % (sym, nm, "; ".join(bad)[:200]))
                    continue
                for n in nts:
                    notes.append("%s %s: %s" % (sym, nm, n))
                for era in ERAS:
                    rows.append(row(sym, era, nm, patch, False, SUB["s1b"], "s1b", parent=par, arm_kind=arm, scaled=extra, notes=nts, champion=cref_text(fresh)))
    return rows, notes


def plan_s1d(base_of, ref_of, problems=cfg_problems) -> tuple:
    """(rows, notes): noop / st160 / st200 of the champions, both eras, adaptive route (the driver of the local t514 documents: per_side)."""
    import t514_lever_tournament as K
    rows, notes = [], []
    for sym in PAIRS:
        cfg = base_of(sym)
        for arm in S1D_ARMS:
            patch = K.patch_for("noop", cfg, None) if arm == "noop" else arm_patch(cfg, arm)[0]
            if not patch:
                notes.append("%s %s: NOT EMITTED - the arm changes nothing" % (sym, arm))
                continue
            bad = problems(sym, dict(cfg, **patch))
            if bad:
                notes.append("%s %s: NOT EMITTED - invalid: %s" % (sym, arm, "; ".join(bad)[:200]))
                continue
            for era in ERAS:
                rows.append(row(sym, era, arm, patch, False, SUB["s1d"], "s1d", champion="%s/%s" % ref_of(sym)))
    return rows, notes


def plan_s1d_ours(base_of, problems=cfg_problems) -> tuple:
    """The farm job plan of S1D on OUR tape: per leg the arms st160 / st200 (and the champion control) as patches over the champion; the dispatch is --ours-farm."""
    out, notes = {}, []
    for sym in PAIRS:
        cfg = base_of(sym)
        arms = {}
        for arm in ("st160", "st200"):
            patch = arm_patch(cfg, arm)[0]
            bad = problems(sym, dict(cfg, **patch))
            if bad or not patch:
                notes.append("%s %s: NOT EMITTED - %s" % (sym, arm, "; ".join(bad)[:200] if bad else "changes nothing"))
                continue
            arms[arm] = patch
        out[sym] = {"window": list(OURS_WINDOW), "catalog": os.path.relpath(os.path.join(OURS_CATALOG, sym), ROOT).replace(os.sep, "/"), "study": "t613_s1d", "arms": arms}
    return out, notes


def write_plan(obj, path: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=True, indent=1, sort_keys=True)
    os.replace(tmp, path)
    return path


def file_sha(path: str) -> str:
    with open(path, "rb") as f:
        return sha_bytes(f.read())


def load_plan(path: str) -> list:
    with io.open(path, encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, list):
        raise SystemExit("[T-613] %s is not a plan (a list of jobs)" % path)
    return obj


def build_plan(name: str, log=say) -> tuple:
    """(plan object, notes) for s1a / s1b / s1c / s1d / s1d_ours from the files on disk."""
    import t485_reserve as R
    import t514_lever_tournament as K
    if name in ("s1a", "s1c"):
        draws = dict((s, load_draw(s)) for s in PAIRS)
        return (plan_s1a(draws) if name == "s1a" else plan_s1c(draws)), []
    base_of = K.champion_card_config
    if name == "s1b":
        return plan_s1b(base_of, old_draw, lambda s: json.load(io.open(LEVP_PATH % s, encoding="utf-8")))
    if name == "s1d":
        return plan_s1d(base_of, R.champion_ref)
    if name == "s1d_ours":
        return plan_s1d_ours(base_of)
    raise SystemExit("[T-613] unknown plan %r (s1a s1b s1c s1d s1d_ours)" % name)


def plan_summary(rows: list) -> str:
    by = {}
    for r in rows:
        by.setdefault((r["kind"], r["era"]), 0)
        by[(r["kind"], r["era"])] += 1
    return ", ".join("%s %s %d" % (k, e, n) for (k, e), n in sorted(by.items())) + " = %d jobs" % len(rows)


def cmd_plan(name: str, write: str, log=say) -> int:
    obj, notes = build_plan(name)
    for n in notes:
        log("[T-613] note: " + n)
    if name == "s1d_ours":
        path = write_plan(obj, write or PLAN_PATH % name)
        log("[T-613] plan %s: %d legs, arms %s -> %s (sha256 %s)" % (name, len(obj), sorted({a for v in obj.values() for a in v["arms"]}), os.path.relpath(path, ROOT), file_sha(path)[:12]))
        return 0
    path = write_plan(obj, write or PLAN_PATH % name)
    log("[T-613] plan %s: %s -> %s (sha256 %s)" % (name, plan_summary(obj), os.path.relpath(path, ROOT), file_sha(path)))
    return 0


# ============================================================================== lint of a plan (no ssh, no engine)

@contextlib.contextmanager
def cached_cards():
    """Memoises t614.card_of and t514.champion_card_config for the duration of a command: a champion card is read and digested in about a second, and the lint and the launcher ask for it once per JOB
    (504 jobs = a quarter of an hour).  Both are restored on exit; the answers are the same objects, which no caller changes except for the idempotent 'catalog' key t614.run_jobs sets."""
    import t514_lever_tournament as K
    o_card, o_cfg = T14.card_of, K.champion_card_config
    c_card, c_cfg = {}, {}

    def card_of(catalog, run_id):
        k = (catalog, str(run_id)[:8])
        if k not in c_card:
            c_card[k] = o_card(catalog, run_id)
        return c_card[k]

    def champion_card_config(sym):
        if sym not in c_cfg:
            c_cfg[sym] = o_cfg(sym)
        return dict(c_cfg[sym])
    T14.card_of, K.champion_card_config = card_of, champion_card_config
    try:
        yield
    finally:
        T14.card_of, K.champion_card_config = o_card, o_cfg


def _canon(x) -> str:
    return W.canon(x)


def local_ref_path(sym: str, era: str, arm: str, sub: str) -> str:
    """The local document of t485_reserve.hist_path for (pair, era, arm, sub): pool/<SYM>_<f_hex>_<window>, t514/<SYM>_<noop|st130>_<window>."""
    import t485_reserve as R
    d0, d1 = T14.era_window(era)
    return R.hist_path(sym, d0, d1, arm=arm, sub=sub)


def local_ref_of(r: dict):
    """The local document a plan row is judged against, or None: an S1b arm against its f_ parent in logs/t485_hist/pool, an S1d arm against the local noop of t514."""
    if r["kind"] == "s1b":
        return local_ref_path(r["sym"], r["era"], r["parent"], "pool")
    if r["kind"] == "s1d":
        return local_ref_path(r["sym"], r["era"], "noop", "t514")
    return None


def check_plan(rows: list, base_of=None, make_jobs=None, files_of=None, manifest=None, written=None, problems=cfg_problems, exists=os.path.exists, champion_now=None) -> dict:
    """The lint of a plan, with nothing sent anywhere: row shape, arm and patch together, one key per job, validate() of every patched config, the tapes of every (pair, era) cell verified in the manifest
    of t614, the local reference documents, the resume state.  {'n', 'problems', 'warnings', 'to_run', 'keys', 'by'}."""
    import t514_lever_tournament as K
    base_of = base_of or K.champion_card_config
    make_jobs = make_jobs or T14.plan_jobs
    files_of = files_of or T14.job_files
    manifest = manifest if manifest is not None else T14.load_manifest()
    written = written or T14.already_written
    if champion_now is None:
        import t485_reserve as R
        champion_now = R.champion_ref
    bad, warn = [], []
    bases, nows, no_record = {}, {}, 0
    for i, r in enumerate(rows):
        miss = [k for k in ("sym", "era", "arm", "config_patch", "sub", "kind") if k not in r]
        if miss:
            bad.append("row %d lacks %s" % (i, ",".join(miss)))
            continue
        if r["era"] not in ERAS or r["sym"] not in PAIRS or r["sub"] not in SUB.values():
            bad.append("row %d (%s %s %s): pair, era or sub outside the design" % (i, r["sym"], r["era"], r["sub"]))
        try:
            patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        except ValueError as e:
            bad.append("row %d (%s %s): %s" % (i, r["sym"], r["arm"], e))
            continue
        base = bases.setdefault(r["sym"], base_of(r["sym"]))
        if r["sym"] not in nows:
            cat_, rid_ = champion_now(r["sym"])
            nows[r["sym"]] = "%s/%s" % (cat_, str(rid_)[:8])
        if not r.get("champion"):
            no_record += 1
        elif r["champion"] != nows[r["sym"]]:
            bad.append("%s %s %s: the champion of today is %s, the plan was built around %s (rebuild the plan)" % (r["sym"], r["era"], arm, nows[r["sym"]], r["champion"]))
        for p in problems(r["sym"], dict(base, **patch)):
            bad.append("%s %s %s: validate(): %s" % (r["sym"], r["era"], arm, p[:160]))
    jobs = make_jobs(rows) if not bad else []
    keys = [j["key"] for j in jobs]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    if dup:
        bad.append("%d duplicate job keys, first: %s" % (len(dup), dup[0]))
    cells, no_tape = {}, set()
    for j in jobs:
        cells.setdefault((j["sym"], j["d0"], j["d1"]), j)
    for cell, j in sorted(cells.items()):
        try:
            miss = T14.check_tapes_on_farm([files_of(j)], manifest)
        except Exception as e:                                   # noqa: BLE001 - a lint reports, it does not die
            bad.append("%s %s..%s: the tape files cannot be resolved: %s" % (cell[0], cell[1], cell[2], str(e)[:120]))
            continue
        if miss:
            no_tape.add(cell)
            bad.append("%s %s..%s: tape files not verified on the farm: %s" % (cell[0], cell[1], cell[2], ", ".join(miss[:3])))
    nref = 0
    for r in rows:
        ref = local_ref_of(r) if "kind" in r and "sym" in r and "era" in r else None
        if ref is not None and not exists(ref):
            nref += 1
            if nref <= 3:
                warn.append("local reference document missing: %s" % os.path.relpath(ref, ROOT))
    if nref:
        warn.append("%d local reference documents missing in all" % nref)
    if no_record:
        warn.append("%d rows record no champion: the plan was built before the champion was written into the rows" % no_record)
    to_run = sum(1 for j in jobs if not written(j)) if jobs else 0
    by = {}
    for r in rows:
        by[(r.get("kind"), r.get("era"))] = by.get((r.get("kind"), r.get("era")), 0) + 1
    return {"n": len(rows), "problems": bad, "warnings": warn, "to_run": to_run, "keys": keys, "by": by, "jobs": jobs}


def cmd_check_plan(path: str, log=say) -> int:
    with cached_cards():
        return _cmd_check_plan_impl(path, log)


def _cmd_check_plan_impl(path: str, log=say, checker=None) -> int:
    rows = load_plan(path)
    rep = (checker or check_plan)(rows)
    log("[T-613] plan %s (sha256 %s): %s" % (os.path.relpath(path, ROOT), file_sha(path)[:12], plan_summary(rows)))
    log("[T-613] lint: %d problems, %d warnings, %d of %d jobs still to run (the rest have a farm document)" % (len(rep["problems"]), len(rep["warnings"]), rep["to_run"], rep["n"]))
    for p in rep["problems"][:30]:
        log("  PROBLEM " + p)
    for w in rep["warnings"][:10]:
        log("  warning " + w)
    est = {}
    for j in rep["jobs"]:
        est[j["est_mb"]] = est.get(j["est_mb"], 0) + 1
    log("[T-613] memory prices of the jobs (MB: count): %s" % ", ".join("%d: %d" % kv for kv in sorted(est.items())))
    return 1 if rep["problems"] else 0


# ============================================================================== launching: stages, fleet by memory, collection in chunks

def split_groups(rows: list, stage=None, era=None) -> list:
    """[(stage, era, rows)] in the order of launch: stage ascending, within a stage the early era first (10 workers) then the mid era (5 workers); a row without a stage is stage 1."""
    groups = {}
    for r in rows:
        st = int(r.get("stage", 1))
        if stage is not None and st != int(stage):
            continue
        if era is not None and r["era"] != era:
            continue
        groups.setdefault((st, 0 if r["era"] == "early" else 1), []).append(r)
    return [(st, ERAS[e], groups[(st, e)]) for (st, e) in sorted(groups)]


def poll_script(root: str) -> str:
    return T14.cr_free("cd %s/out 2>/dev/null && ls | grep -E '\\.(meta|failed)\\.json$'\ncat sched_state.json 2>/dev/null\n" % root)


def parse_poll(text: str) -> tuple:
    """(names of finished/failed files, the scheduler state dict or None) from the output of poll_script."""
    names, state = set(), None
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith("{") and '"running"' in ln:
            try:
                state = json.loads(ln)
            except ValueError:
                pass
        elif ln.endswith(".meta.json") or ln.endswith(".failed.json"):
            names.add(ln)
    return names, state


def drive(farm, keys, collect_fn, restart_fn=None, poll_s: float = 300.0, chunk: int = COLLECT_CHUNK, sleep=time.sleep, out=say, limit_s: float = 60 * 3600.0, clock=time.time) -> dict:
    """Wait for `keys` on the farm and collect the finished ones in chunks of `chunk` (T14.collect keeps every result of one call in memory: never all of a plan at once).  collect_fn(keys_set, problems_dict).
    A scheduler whose state file stops changing for three polls while keys are outstanding is restarted through restart_fn(outstanding keys).  {'got', 'bad', 'failed', 'unfinished'}."""
    want = list(keys)
    got, bad, failed = set(), {}, set()
    t0, last_time, same, restarts, fails = clock(), None, 0, 0, 0
    while True:
        try:
            rc, o = farm.run(poll_script(farm.root), 180)
        except Exception as e:                                       # noqa: BLE001 - a dropped ssh connection must not end a night's run: the scheduler on the farm goes on, the next poll asks again
            fails += 1
            out("drive: the poll failed (%s: %s), attempt %d of %d" % (type(e).__name__, str(e)[:100], fails, MAX_POLL_FAILS))
            if fails >= MAX_POLL_FAILS:
                break
            sleep(poll_s)
            continue
        fails = 0
        names, state = parse_poll(o)
        done = {k for k in want if k + ".meta.json" in names}
        failed = {k for k in want if k + ".failed.json" in names}
        ready = sorted(done - got - set(bad))
        outstanding = [k for k in want if k not in got and k not in bad and k not in failed]
        waiting = [k for k in outstanding if k not in done]
        out("drive: %d/%d collected, %d finished not yet collected, %d failed, %d outstanding; scheduler %s" % (
            len(got), len(want), len(ready), len(failed), len(waiting), ("running %d pending %s MemAvailable %s MB" % (len(state["running"]), state.get("pending"), state.get("avail_mb"))) if state else "state unreadable"))
        if ready and (len(ready) >= chunk or not waiting or same >= 2):
            collect_error = False
            for i in range(0, len(ready), chunk):
                ks = set(ready[i:i + chunk])
                pr = {}
                try:
                    collect_fn(ks, pr)
                except Exception as e:                               # noqa: BLE001 - the results stay on the farm; the chunk is asked for again after the pause
                    out("drive: collecting %d results failed (%s: %s) - they stay outstanding" % (len(ks), type(e).__name__, str(e)[:100]))
                    collect_error = True
                    continue
                for k in ks:
                    if k in pr:
                        bad[k] = pr[k]
                    else:
                        got.add(k)
            continue_now = not collect_error
        else:
            continue_now = False
        outstanding = [k for k in want if k not in got and k not in bad and k not in failed]
        if not outstanding:
            break
        if clock() - t0 > limit_s:
            out("drive: gave up after %.0f s with %d outstanding" % (clock() - t0, len(outstanding)))
            break
        tm = (state or {}).get("time")
        same = same + 1 if (tm is not None and tm == last_time) else 0
        last_time = tm
        if same >= 3 and waiting and restart_fn is not None and restarts < 3:
            restarts += 1
            out("drive: the scheduler state did not change for %d polls with %d jobs outstanding - restarting it (restart %d)" % (same, len(waiting), restarts))
            restart_fn(waiting)
            same = 0
        if not continue_now:
            sleep(poll_s)
    return {"got": got, "bad": bad, "failed": failed, "unfinished": [k for k in want if k not in got and k not in bad and k not in failed]}


def fleet_for(era: str, farm=None) -> int:
    """Workers for a group: the memory arithmetic of t614 on the farm's MemAvailable now (price = default_est_mb of the era), capped at 10 early / 5 mid; when the farm cannot be asked, the cap."""
    cap = EARLY_FLEET if era == "early" else MID_FLEET
    if farm is None:
        return cap
    rc, o = farm.run("grep MemAvailable /proc/meminfo\n", 120)
    try:
        avail = float(o.split()[1]) / 1024.0
    except (IndexError, ValueError):
        return cap
    d0, d1 = T14.era_window(era)
    return max(1, min(cap, W.fleet_size(avail, T14.default_est_mb(d0, d1))))


def launch(plan_path: str, stage=None, era=None, farm=None, check_code=None, out=say, sleep=time.sleep, poll_s: float = 300.0, runner=None, hooks=None, dry: bool = False) -> int:
    with cached_cards():
        return _launch_impl(plan_path, stage, era, farm, check_code, out, sleep, poll_s, runner, hooks or {}, dry)


def _launch_impl(plan_path, stage, era, farm, check_code, out, sleep, poll_s, runner, hooks, dry=False) -> int:
    """Refuses unless `t614_farm_hist.py --check-code` exits 0; prints the plan sha; then for every group (stage, era) ships its jobs, starts the memory-admission scheduler and drives the collection."""
    sha = file_sha(plan_path)
    out("[T-613] launch: plan %s sha256 %s" % (os.path.relpath(plan_path, ROOT) if plan_path.startswith(ROOT) else plan_path, sha))
    rc = (check_code or T14.cmd_check_code)()
    if rc != 0:
        out("[T-613] REFUSED: --check-code exited %s (the farm does not run this code, or the parity report does not cover it)" % rc)
        return 2
    rows = load_plan(plan_path)
    rep = hooks.get("lint", check_plan)(rows)
    if rep["problems"]:
        out("[T-613] REFUSED: the lint found %d problems, first: %s" % (len(rep["problems"]), rep["problems"][0]))
        return 2
    farm = farm or T14.SshFarm()
    rc_all = 0
    for st, er, grp in split_groups(rows, stage, era):
        jobs = hooks.get("make_jobs", T14.plan_jobs)(grp)
        todo = [j for j in jobs if not hooks.get("written", T14.already_written)(j)]
        out("[T-613] group stage %s era %s: %d jobs, %d to run" % (st, er, len(jobs), len(todo)))
        if not todo:
            continue
        mw = fleet_for(er, farm)
        out("[T-613] fleet %d workers (memory arithmetic of t614, price %d MB per job)" % (mw, todo[0]["est_mb"]))
        if dry:
            out("[T-613] DRY: would ship %d job files and start the scheduler with %d workers; nothing was sent" % (len(todo), mw))
            continue
        run = runner or (lambda js, w: T14.run_jobs(js, w, False, out=out))
        run(todo, mw)
        keys = [j["key"] for j in todo]
        res = drive(farm, keys, hooks.get("collector") or (lambda ks, pr: T14.collect(farm, keys=ks, out=out, problems=pr)), restart_fn=lambda waiting, mw=mw, todo=todo: run([j for j in todo if j["key"] in set(waiting)], mw),
                    poll_s=poll_s, sleep=sleep, out=out)
        for k in sorted(res["failed"]):
            out(T14.failure_line(farm, k))
        for k, why in sorted(res["bad"].items()):
            out("FAILED %s (%s)" % (k, why))
        absent = [j["key"] for j in todo if j["key"] in res["got"] and not hooks.get("verify", T14.already_written)(j)]
        if absent:
            out("[T-613] group stage %s era %s: %d collected jobs have no local farm document, first: %s" % (st, er, len(absent), absent[0]))
            rc_all = 1
        if res["failed"] or res["bad"] or res["unfinished"]:
            out("[T-613] group stage %s era %s: %d failed, %d bad results, %d unfinished" % (st, er, len(res["failed"]), len(res["bad"]), len(res["unfinished"])))
            rc_all = 1
    return rc_all


def cmd_progress(log=say) -> int:
    with cached_cards():
        return _cmd_progress_impl(log)


def _cmd_progress_impl(log=say) -> int:
    for name in PLAN_KINDS:
        p = PLAN_PATH % name
        if not os.path.exists(p):
            log("[T-613] %s: no plan file %s" % (name, os.path.relpath(p, ROOT)))
            continue
        rows = load_plan(p)
        jobs = T14.plan_jobs(rows)
        n = sum(1 for j in jobs if T14.already_written(j))
        log("[T-613] %s: %d of %d farm documents written (%s)" % (name, n, len(jobs), plan_summary(rows)))
    return 0


# ============================================================================== the judged mini-run

#: (tag, plan kind, selector over the plan rows, why).  Written BEFORE the first farm job of the stage: one job of every kind, early era except the S1d cell (mid, to meet the 27 GB price once).
MINI_SPEC = (
    ("M1", "s1a", {"sym": "EURCAD", "era": "early", "stratum": "r1_band3"}, "S1a R1 candidate of the highest dose band (adaptive route)"),
    ("M2", "s1a", {"sym": "GBPCHF", "era": "early", "stratum": "control"}, "S1a uniform control (adaptive route)"),
    ("M3", "s1b", {"sym": "AUDCAD", "era": "early", "arm_kind": "w16"}, "S1b w16: step x1.6, take held"),
    ("M4", "s1b", {"sym": "GBPCAD", "era": "early", "arm_kind": "w16t"}, "S1b w16t: step and take x1.6"),
    ("M5", "s1b", {"sym": "USDCAD", "era": "early", "arm_kind": "md"}, "S1b md: mult_stop lowered by 3"),
    ("M6", "s1c", {"twin_of": "M1"}, "S1c static twin of M1 (route of the live bots)"),
    ("M7", "s1d", {"sym": "GBPCHF", "era": "mid", "arm": "st160"}, "S1d champion with the step x1.6, a MID window (the 27 GB price)"),
)
#: parity jobs on the pairs the T-614 proof did not cover (it covers USDJPY and AUDCAD, plus NZDCHF early): the f_ parent of an S1b cell re-run on the farm against its local document, bit for bit
PARITY_SPEC = (("P1", "EURCAD", "early"), ("P2", "GBPCAD", "early"), ("P3", "GBPCHF", "early"), ("P4", "USDCAD", "early"), ("P5", "GBPCHF", "mid"))
MINI_PRED = ("PREDICTION (in this script before the first farm job): all 12 jobs finish with a document; every patched field in a document's config_patch equals the asked value; every arm document (M1-M7) differs from its "
             "reference in at least one cycle (M1, M2 against the champion's local noop, M3-M5 against the local f_ parent, M6 against the farm document of M1, M7 against the local noop); the five parity documents are "
             "bit-identical to their local twins (EURCAD, GBPCAD, GBPCHF, USDCAD early, GBPCHF mid); wall time per early job at most 1.5 times 190 s and per mid job at most 1.5 times 300 s; peak memory of an early job "
             "at most 13.1 GB and of a mid job at most 24 GB.")


def pick_rows(plans: dict, spec=MINI_SPEC) -> list:
    """[(tag, row, why)] of the mini-run from the plan rows of every kind: the first row of the kind that matches the selector, in plan order; M6 takes the static twin of the candidate of the row it names."""
    out = []
    by_tag = {}
    for tag, kind, sel, why in spec:
        rows = plans[kind]
        if "twin_of" in sel:
            src = by_tag[sel["twin_of"]]
            m = [r for r in rows if r["sym"] == src["sym"] and r["era"] == src["era"] and r["arm"] == src["arm"]]
        else:
            m = [r for r in rows if all(r.get(k) == v for k, v in sel.items())]
        if not m:
            raise SystemExit("[T-613] the mini-run has no %s row for %s" % (tag, sel))
        by_tag[tag] = m[0]
        out.append((tag, m[0], why))
    return out


def parity_rows(levp_of, local_doc_of, ref_of, spec=PARITY_SPEC) -> list:
    """[(tag, row, why, local path)]: the first f_ parent of the pair's levp document (early era) re-run on the farm, or the champion's local noop (mid era), exactly as the local document says (arm, patch, driver, static)."""
    out = []
    for tag, sym, era in spec:
        if era == "early":
            arm = levp_parents(levp_of(sym))[0]
            path = local_ref_path(sym, era, arm, "pool")
        else:
            arm = "noop"
            path = local_ref_path(sym, era, arm, "t514")
        doc = local_doc_of(path)
        ref = ref_of(sym)
        if (doc.get("catalog"), str(doc.get("run_id"))[:8]) != (ref[0], str(ref[1])[:8]):
            raise SystemExit("[T-613] parity %s: the local document %s ran on %s/%s, the champion of today is %s/%s" % (tag, os.path.basename(path), doc.get("catalog"), doc.get("run_id"), ref[0], ref[1]))
        r = row(sym, era, doc["arm"], doc.get("config_patch") or {}, doc.get("static"), SUB["par"], "par", tag=tag)
        r["interleaved"] = doc.get("driver") == "interleaved"
        out.append((tag, r, "farm re-run of the local document %s" % os.path.basename(path), path))
    return out


def cycle_diff(a: list, b: list) -> dict:
    """Cycles of two documents compared by position (canonical JSON): {n_a, n_b, first (index or None), n_differ (positions that differ plus the length gap)}."""
    n = min(len(a), len(b))
    nd = sum(1 for i in range(n) if _canon(a[i]) != _canon(b[i])) + abs(len(a) - len(b))
    return {"n_a": len(a), "n_b": len(b), "first": T14.first_diff_index(a, b), "n_differ": nd}


def held_fields(doc_patch: dict, row_: dict, parent_cfg) -> list:
    """[(field, parent value, asked, in the document, ratio)] for the fields an arm scaled; `asked` is the value the plan wrote, `in the document` the value its config_patch holds."""
    out = []
    for f, asked in sorted((row_.get("scaled") or {}).items()):
        pv = (parent_cfg or {}).get(f)
        dv = doc_patch.get(f)
        out.append((f, pv, asked, dv, (float(dv) / float(pv)) if (pv and dv is not None) else None))
    return out


def judge_job(tag: str, r: dict, doc, meta, ref_doc, ref_label: str, parent_cfg=None, parity=None) -> dict:
    """The verdict of one mini job BY NUMBER: finished, patched fields held, cycles that differ from the reference, the hang-free flag, wall time and peak memory; a parity job: bit-identical or the first differing cycle."""
    j = {"tag": tag, "sym": r["sym"], "era": r["era"], "arm": r["arm"], "kind": r["kind"], "ok": False, "lines": [], "fail": []}
    if doc is None:
        j["fail"].append("no farm document")
        return j
    patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
    held = _canon(doc.get("config_patch") or {}) == _canon(patch)
    if not held:
        j["fail"].append("the document's config_patch differs from the asked one")
    for f, pv, asked, dv, ratio in held_fields(doc.get("config_patch") or {}, r, parent_cfg):
        okf = dv == asked
        if not okf:
            j["fail"].append("%s: asked %s, the document holds %s" % (f, asked, dv))
        j["lines"].append("    field %-34s parent %-6s asked %-6s document %-6s ratio %s %s" % (f, pv, asked, dv, _f(ratio, "%.3f"), "HELD" if okf else "NOT HELD"))
    j["n365"] = sum(1 for c in doc.get("cycles_raw") or [] if (c.get("lifetime_hours") or 0) / 24.0 >= T.HANG_DAYS)
    j["hang_free"] = j["n365"] == 0
    m = meta or {}
    j["wall_s"], j["maxrss_mb"], j["run_s"] = m.get("wall_s"), m.get("maxrss_mb"), doc.get("seconds")
    j["static_ok"] = bool(doc.get("static")) == bool(r.get("static")) and (doc.get("driver") == ("interleaved" if r.get("interleaved") else "per_side"))
    if not j["static_ok"]:
        j["fail"].append("static / driver of the document (%s / %s) is not the asked (%s / %s)" % (doc.get("static"), doc.get("driver"), bool(r.get("static")), "interleaved" if r.get("interleaved") else "per_side"))
    if parity is not None:
        c = parity
        j["identical"] = bool(c["identical"])
        j["lines"].append("    parity with the local document: %s; cycles local %d / farm %d; whole-document digest local %s / farm %s" % (
            "BIT-IDENTICAL" if c["identical"] else "DIFFERENT", c["n_cycles"][0], c["n_cycles"][1], c["whole"]["local"], c["whole"]["farm"]))
        if not c["identical"]:
            fc = c.get("first_cycle")
            j["fail"].append("not bit-identical to the local document" + ((" (first differing cycle %d)" % fc["index"]) if fc else ""))
    elif ref_doc is not None:
        d = cycle_diff(doc.get("cycles_raw") or [], ref_doc.get("cycles_raw") or [])
        j["diff"] = d
        j["lines"].append("    against %s: %d cycles here, %d there, %d positions differ, first at %s" % (ref_label, d["n_a"], d["n_b"], d["n_differ"], d["first"]))
        if d["n_differ"] == 0:
            j["fail"].append("the cycles are the reference's: the changed path did not fire")
    else:
        j["lines"].append("    reference %s: not available" % ref_label)
        j["fail"].append("the reference document is not available")
    j["ok"] = not j["fail"]
    return j


def max_running(lines) -> int:
    """The largest number of jobs the scheduler showed running in the wait lines of t614 ('running N (').  0 when none was shown."""
    best = 0
    for ln in lines:
        m = re.search(r"running (\d+) \(", ln)
        if m:
            best = max(best, int(m.group(1)))
    return best


def render_mini(results: list, info: dict) -> str:
    L = ["T-613 STAGE 1: THE JUDGED MINI-RUN ON THE FARM (one job of every kind, plus parity jobs on the pairs the T-614 proof did not cover)",
         "%s: written %s (by date) by `python -X utf8 scripts/t613_stage1.py --mini` from the farm documents logs/t614_farm_pool/{s1a,s1b,s1c,s1d,par}, the local documents of logs/t485_hist (pool, t514) and the draw files "
         "logs/t613/fresh1019_<SYM>.json; script md5 %s; farm code tree digest %s (check-code exit %s); plan files sha256 %s; prediction: MINI_PRED of the script, written before the first job." % (
             PROV, info["when"], info["md5"], info["tree"], info["check_rc"], info["plan_sha"]),
         "",
         MINI_PRED,
         ""]
    for r in results:
        L.append("%s %s  %s %s  arm %s  -- %s: %s" % (r["tag"], r["kind"], r["sym"], r["era"], r["arm"], info["why"].get(r["tag"], ""), "PASS" if r["ok"] else "FAIL"))
        if r["fail"]:
            for f in r["fail"]:
                L.append("    FAIL: " + f)
        if "n365" in r:
            L.append("    baskets of 365 days or more: %d (hang-free %s); farm wall %s s, run %s s, peak memory (ru_maxrss) %s MB" % (r["n365"], "yes" if r["hang_free"] else "no", r.get("wall_s"), r.get("run_s"), r.get("maxrss_mb")))
        L += r["lines"]
        L.append("")
    n_ok = sum(1 for r in results if r["ok"])
    L.append("SUMMARY: %d of %d jobs PASS; failed: %s" % (n_ok, len(results), ", ".join("%s (%s)" % (r["tag"], r["fail"][0]) for r in results if not r["ok"]) or "none"))
    arms = [r for r in results if r["kind"] != "par"]
    par = [r for r in results if r["kind"] == "par"]
    L.append("  arm jobs with cycles different from the reference: %d of %d; positions that differ: %s" % (
        sum(1 for r in arms if r.get("diff") and r["diff"]["n_differ"] > 0), len(arms), ", ".join("%s %s" % (r["tag"], r["diff"]["n_differ"]) for r in arms if r.get("diff"))))
    L.append("  parity jobs bit-identical to the local document: %d of %d (%s)" % (sum(1 for r in par if r.get("identical")), len(par), ", ".join("%s %s" % (r["tag"], "yes" if r.get("identical") else "NO") for r in par)))
    walls = [(r["tag"], r["era"], r.get("wall_s")) for r in results if r.get("wall_s") is not None]
    if walls:
        L.append("  farm wall time per job (s): " + ", ".join("%s %s %.0f" % w for w in walls))
    peaks = [(r["tag"], r["era"], r.get("maxrss_mb")) for r in results if r.get("maxrss_mb") is not None]
    if peaks:
        L.append("  peak memory per job (MB, ru_maxrss): " + ", ".join("%s %s %.0f" % w for w in peaks))
        early = [p for _t, e, p in peaks if e == "early"]
        mid = [p for _t, e, p in peaks if e == "mid"]
        L.append("  largest early peak %s MB against the T-614 price of 14964 MB; largest mid peak %s MB against 27369 MB" % (_f(max(early) if early else None, "%.0f"), _f(max(mid) if mid else None, "%.0f")))
    L.append("  most jobs the scheduler showed running at once: %d (the ramp is one start per 45 s, so a job of D seconds keeps about D/45 workers busy: the fleet cap above that is idle)" % info["max_running"])
    L.append("  tape files: the sidecar of every farm document lists the files the farm resolved (logs/t614_farm_pool/<sub>/*.meta.json, key 'chosen'); the parity documents being bit-identical proves they are the local run's")
    return "\n".join(L) + "\n"


def script_md5() -> str:
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:12]


def read_doc_or_none(path):
    try:
        return T.read_doc(path)
    except (OSError, ValueError, EOFError):
        return None


def cmd_mini(dry: bool = False, log=say) -> int:
    with cached_cards():
        return _cmd_mini_impl(dry, log)


def _cmd_mini_impl(dry: bool = False, log=say) -> int:
    import t485_reserve as R
    import t514_lever_tournament as K
    plans = {}
    for kind in PLAN_KINDS:
        p = PLAN_PATH % kind
        if not os.path.exists(p):
            raise SystemExit("[T-613] the plan file %s is missing: run --plan %s --write first" % (os.path.relpath(p, ROOT), kind))
        plans[kind] = load_plan(p)
    plan_sha = "/".join(file_sha(PLAN_PATH % k)[:8] for k in PLAN_KINDS)
    picked = pick_rows(plans)
    par = parity_rows(lambda s: json.load(io.open(LEVP_PATH % s, encoding="utf-8")), read_doc_or_none_strict, R.champion_ref)
    all_rows = [r for _t, r, _w in picked] + [r for _t, r, _w, _p in par]
    tags = [t for t, _r, _w in picked] + [t for t, _r, _w, _p in par]
    rep = check_plan(all_rows)
    log("[T-613] mini-run: %d jobs (%s); lint: %d problems, plan sha256 %s" % (len(all_rows), ", ".join(tags), len(rep["problems"]), plan_sha))
    for p in rep["problems"]:
        log("  PROBLEM " + p)
    if rep["problems"]:
        return 2
    if dry:
        for t, r, w in picked:
            log("  %s %s %s %s %s patch %s" % (t, r["kind"], r["sym"], r["era"], r["arm"], json.dumps(r["config_patch"], sort_keys=True)[:200]))
        return 0
    lines = []

    def out(msg):
        lines.append(msg)
        log(msg)
    rc_code = T14.cmd_check_code()
    if rc_code != 0:
        log("[T-613] REFUSED: --check-code exited %s" % rc_code)
        return 2
    jobs = T14.plan_jobs(all_rows)
    rc_run = T14.run_jobs(jobs, 6, True, out=out)
    results, why = [], {}
    docs = {}
    by_tag = dict(zip(tags, all_rows))
    for tag, r, w in picked:
        why[tag] = w
    for tag, r, w, p in par:
        why[tag] = w
    for tag, r in zip(tags, all_rows):
        patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
        d0, d1 = T14.era_window(r["era"])
        path = T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1)
        doc = read_doc_or_none(path)
        meta = None
        try:
            with io.open(path + ".meta.json", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            pass
        docs[tag] = doc
        cfg = K.champion_card_config(r["sym"])
        parent_cfg = dict(cfg)
        if r["kind"] == "s1b":
            parent_cfg.update(old_draw(r["sym"])["patch"][r["parent"]])
        elif r["kind"] in ("s1a", "s1c", "s1d"):
            parent_cfg = dict(cfg)
        pc = None
        ref_doc, ref_label = None, ""
        if r["kind"] == "par":
            loc = [p for t, rr, w, p in par if t == tag][0]
            ldoc = read_doc_or_none(loc)
            pc = T14.compare_docs(ldoc, doc) if (ldoc is not None and doc is not None) else {"identical": False, "n_cycles": (0, 0), "whole": {"local": "-", "farm": "-"}, "first_cycle": None}
        elif r["kind"] in ("s1a",):
            ref_label = "the champion's local noop"
            ref_doc = read_doc_or_none(local_ref_path(r["sym"], r["era"], "noop", "t514"))
        elif r["kind"] == "s1b":
            ref_label = "its local f_ parent"
            ref_doc = read_doc_or_none(local_ref_path(r["sym"], r["era"], r["parent"], "pool"))
        elif r["kind"] == "s1d":
            ref_label = "the champion's local noop"
            ref_doc = read_doc_or_none(local_ref_path(r["sym"], r["era"], "noop", "t514"))
        elif r["kind"] == "s1c":
            ref_label = "the farm document of M1 (the adaptive route)"
            ref_doc = docs.get("M1")
        results.append(judge_job(tag, r, doc, meta, ref_doc, ref_label, parent_cfg=parent_cfg, parity=pc))
    state_path = os.path.join(LOG_DIR, "mini_state.json")
    try:
        with io.open(state_path, encoding="utf-8") as f:
            prev = json.load(f).get("max_running", 0)
    except (OSError, ValueError):
        prev = 0
    seen = max(max_running(lines), prev)                                # a re-run that finds every document written shows no wait lines: the largest fleet ever seen is kept
    os.makedirs(LOG_DIR, exist_ok=True)
    with io.open(state_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"max_running": seen}, f)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "md5": script_md5(), "tree": T14.tree_digest(T14.local_code_hashes())[:12], "check_rc": rc_code, "plan_sha": plan_sha, "why": why, "max_running": seen}
    text = render_mini(results, info)
    with io.open(MINI_REPORT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return mini_exit(rc_run, results)


def mini_exit(rc_run: int, results: list) -> int:
    """0 only when the farm run ended well and every judged job passed."""
    return 0 if (rc_run == 0 and all(r["ok"] for r in results)) else 1


def read_doc_or_none_strict(path):
    doc = read_doc_or_none(path)
    if doc is None:
        raise SystemExit("[T-613] the local document %s cannot be read" % path)
    return doc


# ============================================================================== units: one run document -> the numbers the scorer needs (cached)

def extractor_fp() -> str:
    """md5 of the source of the extraction (this module's unit builder and the probe's extractor): a cached unit is only as good as the code that wrote it."""
    import inspect
    try:
        src = inspect.getsource(unit_from_doc) + P0.extractor_fp()
    except (OSError, TypeError):
        src = "nosource"
    return hashlib.md5((src + repr((SCHEMA, T.HANG_DAYS, T.STUCK_FROM))).encode("utf-8")).hexdigest()[:12]


def money_of(doc: dict, era: str) -> dict:
    """{income, floor, yearly, trades} of a run document over the era's common window (t514.cell_metric, the call t594_lever_paired.real_metric makes)."""
    import t514_lever_tournament as K
    a, b = T.window_epochs(era)
    m = K.cell_metric(doc, a, b)
    return {"income": m["income"], "floor": m["floor"], "yearly": m["yearly"], "trades": m["trades"]}


def unit_from_doc(doc: dict, sym: str, era: str, base: dict, ab=None, drift_check: bool = True) -> dict:
    """Baskets, stuck days, episode blocks, closed profit, geometry and the machine's numbers of a run document.  The additive totals are checked against the reused instruments (t612.yardsticks): a drift is refused."""
    ab = ab if ab is not None else T.window_epochs(era)
    x = P0.extras_of(doc, base, ab, fields=())
    g = x["geom"]
    if drift_check:
        cfg = dict(base)
        cfg.update(doc.get("config_patch") or {})
        y = T.yardsticks(doc, cfg, sym, era)
        if y["n365"] != x["n365"] or abs(y["stuck"] - x["stuck"]) > 1e-6 * max(1.0, abs(x["stuck"])):
            raise ValueError("definition drift in %s %s %s: yardsticks %r / %r, extras %r / %r" % (sym, era, doc.get("arm"), y["n365"], y["stuck"], x["n365"], x["stuck"]))
    return {"sym": sym, "era": era, "arm": doc.get("arm"), "n365": x["n365"], "stuck": x["stuck"], "blocks": x["blocks"], "nolabel": x["nolabel"], "closed": x["closed"], "n_cyc": x["n_cyc"],
            "S": g["S"] if g else None, "T": g["T"] if g else None, "ticks": doc.get("ticks"), "seconds": doc.get("seconds"), "peak_memory_mb": doc.get("peak_memory_mb"),
            "driver": doc.get("driver"), "static": doc.get("static"), "patch": doc.get("config_patch") or {}, "life_max": x["life_max"]}


def unit_cache_path(path: str, cache_dir: str = UNIT_DIR) -> str:
    return os.path.join(cache_dir, "%s__%s.json" % (os.path.basename(os.path.dirname(path)), os.path.basename(path)))


def load_unit(path: str, sym: str, era: str, base: dict, money: bool = True, cache_dir: str = UNIT_DIR, reader=None, fp=None, money_fn=None, unit_fn=None):
    """The unit of one document from its cache (valid while the document's size and mtime, the extractor md5 and the champion base are unchanged), else computed and kept.  With money the income / floor /
    yearly / trades cell is added (2 s a document) and kept; None when the document cannot be read."""
    reader = reader or T.read_doc
    try:
        st = os.stat(path)
    except OSError:
        return None
    meta = {"schema": SCHEMA, "fp": fp or extractor_fp(), "size": st.st_size, "mtime_ns": st.st_mtime_ns, "base": hashlib.md5(json.dumps(base, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:10]}
    cp = unit_cache_path(path, cache_dir)
    old = None
    if os.path.exists(cp):
        try:
            with io.open(cp, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
    if old and old.get("meta") == meta and (not money or old.get("m")):
        return dict(old["u"], **(old.get("m") or {}), endmark=((old["m"]["income"] - old["u"]["closed"]) if old.get("m") else None))
    try:
        doc = reader(path)
    except (OSError, ValueError, EOFError):
        return None
    u = old["u"] if (old and old.get("meta") == meta) else (unit_fn or unit_from_doc)(doc, sym, era, base)
    m = (old or {}).get("m") if (old and old.get("meta") == meta) else None
    if money and not m:
        m = (money_fn or money_of)(doc, era)
    del doc
    os.makedirs(cache_dir, exist_ok=True)
    tmp = cp + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"meta": meta, "u": u, "m": m}, f, separators=(",", ":"))
    os.replace(tmp, cp)
    return dict(u, **(m or {}), endmark=((m["income"] - u["closed"]) if m else None))


def farm_path(r: dict) -> str:
    """The farm document of a plan row."""
    patch, arm = W.effective_patch(r["config_patch"], r["arm"], r.get("static"))
    d0, d1 = T14.era_window(r["era"])
    return T14.farm_doc_path(r["sub"], r["sym"], arm, d0, d1)


def units_of_rows(rows: list, base_of, money: bool, cache_dir: str = UNIT_DIR, loader=None, log=say) -> tuple:
    """([unit + the row's metadata], [missing rows]) for a plan: the farm document of every row through load_unit."""
    loader = loader or load_unit
    out, miss = [], []
    t0 = time.time()
    for i, r in enumerate(rows):
        u = loader(farm_path(r), r["sym"], r["era"], base_of(r["sym"]), money, cache_dir)
        if u is None:
            miss.append(r)
            continue
        u = dict(u, kind=r["kind"], name=r["arm"], stratum=r.get("stratum"), parent=r.get("parent"), arm_kind=r.get("arm_kind"))
        out.append(u)
        if (i + 1) % 100 == 0:
            log("[T-613] %d / %d documents read, %.0f s" % (i + 1, len(rows), time.time() - t0))
    return out, miss


# ============================================================================== statistics (pure)

def hf(u) -> bool:
    return u["n365"] == 0


def share(units: list):
    return (sum(1 for u in units if hf(u)) / float(len(units))) if units else None


def ratio_of(a, b):
    return a / b if (a is not None and b not in (None, 0, 0.0)) else None


def cells_of(units: list) -> dict:
    """{(sym, era): [units]}."""
    out = {}
    for u in units:
        out.setdefault((u["sym"], u["era"]), []).append(u)
    return out


def ctrl_means(units: list) -> dict:
    """{(sym, era): mean baskets per candidate of the CONTROLS of the pair-era}: the base rate of the relative rate."""
    cs = cells_of([u for u in units if u.get("stratum") == "control"])
    return dict((k, sum(u["n365"] for u in v) / float(len(v))) for k, v in cs.items() if v)


def rel_rate_group(group: list, means: dict):
    """Observed baskets of the group over the count expected at the controls' pair-era mean of each member (P0.rel_rate); None when nothing is expected."""
    return P0.rel_rate([(u["n365"], means.get((u["sym"], u["era"]), 0.0)) for u in group])


def zero_cells(means: dict, era: str) -> list:
    return sorted(s for (s, e), m in means.items() if e == era and m == 0)


def lift_pooled(group: list, ctrl: list):
    """Hang-free share of the group over that of the controls, both pooled over the pairs (the literal reading of the prediction); None when the controls have no hang-free candidate."""
    return ratio_of(share(group), share(ctrl))


def lift_by_pair(group: list, ctrl: list):
    """The pair-standardised form (T-612): hang-free passers over (members x the controls' hang-free share of the same pair), summed over pairs; None when nothing is expected."""
    num = den = 0.0
    gc, cc = cells_of(group), cells_of(ctrl)
    for k, us in gc.items():
        c = cc.get(k)
        if not c:
            continue
        num += sum(1 for u in us if hf(u))
        den += len(us) * share(c)
    return num / den if den > 0 else None


def binom_pmf(n: int, p: float) -> list:
    return [math.comb(n, k) * (p ** k) * ((1.0 - p) ** (n - k)) for k in range(n + 1)]


def two_sided_inside(pmf: list, x: int, alpha: float = 0.05) -> bool:
    """x lies inside the central (1 - alpha) interval of a discrete distribution: P(X <= x) and P(X >= x) both above alpha / 2."""
    lo = sum(pmf[:x + 1])
    hi = sum(pmf[x:])
    return lo > alpha / 2.0 and hi > alpha / 2.0


def control_noise(ctrl_by_cell: dict, old_rates: dict) -> dict:
    """Prediction (3): the new controls against the old base rates.  ctrl_by_cell {(sym, era): [units]}, old_rates {(sym, era): (hang-free count, n)} of the seed-1004 cells.  Per pair, the controls of both eras pooled:
    the hang-free count against the sum of two binomials at the old rates (primary); per pair-era against one binomial (alternative).  {pair: {x, n, inside, cells: {era: (x, n, p0, inside)}}}."""
    out = {}
    for sym in sorted({s for s, _e in ctrl_by_cell}):
        if any((sym, era) not in old_rates or old_rates[(sym, era)][1] <= 0 or not ctrl_by_cell.get((sym, era)) for era in ERAS):
            continue                                               # no old cell to compare with, or no control in an era: the pair is not assessed (the item says how many were)
        pmf = [1.0]
        x = n = 0
        cells = {}
        for era in ERAS:
            us = ctrl_by_cell.get((sym, era)) or []
            k, nn = old_rates[(sym, era)]
            p0 = k / float(nn)
            xe = sum(1 for u in us if hf(u))
            pe = binom_pmf(len(us), p0)
            cells[era] = (xe, len(us), p0, two_sided_inside(pe, xe) if us else None)
            pmf = T.convolve(pmf, pe)
            x += xe
            n += len(us)
        out[sym] = {"x": x, "n": n, "inside": two_sided_inside(pmf, x), "cells": cells}
    return out


def monotone_down(series: list) -> bool:
    return all(a is not None and b is not None and b <= a + 1e-12 for a, b in zip(series, series[1:])) and all(v is not None for v in series)


# ---- the block bootstrap (episode blocks as in T-612)

class Boot:
    """One shared resample of the half-year blocks per pair-era cell ('cell') or per era ('calendar': one draw of the calendar half-years shared by all pairs).  sum(sym, units, what) is the vector over
    replicates of the sum of HF / N365 / STUCK over `units` of the cell, so every statistic of one replicate sees the same blocks."""

    def __init__(self, era: str, units_by_sym: dict, n_boot: int = BOOT_N, seed: int = BOOT_SEED, mode: str = "cell"):
        self.era, self.mode, self.n_boot = era, mode, n_boot
        self.labels, self.mult = {}, {}
        if mode == "calendar":
            allu = [u for us in units_by_sym.values() for u in us]
            lab = T.era_universe(era, allu)
            m = T.draw_mult(len(lab), n_boot, T.seeded(seed, "calendar|" + era))
            for sym in units_by_sym:
                self.labels[sym], self.mult[sym] = lab, m
        else:
            for sym, us in units_by_sym.items():
                lab = T.era_universe(era, us)
                self.labels[sym] = lab
                self.mult[sym] = T.draw_mult(len(lab), n_boot, T.seeded(seed, "cell|%s|%s" % (era, sym)))

    def sum(self, sym: str, units: list, what: str) -> np.ndarray:
        if not units:
            return np.zeros(self.n_boot)
        v = T.rep_values(units, self.labels[sym], self.mult[sym])[what]
        return np.asarray(v, dtype=float).sum(axis=1)


def band(vals, point, spec: str = "%.2f") -> str:
    lo, hi, n = T.interval(np.asarray(vals, dtype=float))
    return "%s [%s, %s]" % (_f(point, spec), _f(lo, spec), _f(hi, spec)) if n else "%s [no valid replicate]" % _f(point, spec)


def ratio_vec(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(b > 0, a / np.where(b > 0, b, 1.0), np.nan)


# ============================================================================== the predictions of predict_1019s1, scored by their own text

def item(i, text, hit, value, alts=None):
    return {"id": i, "text": text, "hit": hit, "value": value, "alts": list(alts or [])}


def word(h, incomplete: bool = False) -> str:
    if incomplete:
        return "INCOMPLETE"
    return "NOT SCORABLE" if h is None else ("HIT" if h else "MISS")


#: the plan kinds whose documents an item reads: while one of them is missing a document the item is INCOMPLETE (its numbers are printed, its word is not HIT or MISS)
NEEDS = {1: ("s1a",), 2: ("s1a",), 3: ("s1a",), 4: ("s1c",), 5: ("s1a", "s1c"), 6: ("s1b",), 7: ("s1b",), 8: ("s1b",), 9: ("s1d",), 10: (), 11: ("s1d",)}


def mark_incomplete(items: list, missing: dict) -> list:
    """An item whose documents are not all there keeps its numbers but loses its word: the reading so far is printed beside the word it would have (a half-finished campaign is not a MISS)."""
    for it in items:
        miss = sum(missing.get(k, 0) for k in NEEDS.get(it["id"], ()))
        if miss > 0:
            it["alts"].insert(0, "INCOMPLETE: %d documents missing; the reading so far would be %s" % (miss, word(it["hit"])))
            it["incomplete"] = True
    return items


def tri_all(vals: list):
    """True when all hold, False when any fails, None when nothing fails and some are unknown."""
    if any(v is False for v in vals):
        return False
    if any(v is None for v in vals):
        return None
    return True


def by_sym(units: list) -> dict:
    out = {}
    for u in units:
        out.setdefault(u["sym"], []).append(u)
    return out


def strata_split(units: list, era: str) -> tuple:
    """(R1 stratum, controls, {band: units}) of the units of one era."""
    us = [u for u in units if u["era"] == era]
    return [u for u in us if u.get("stratum") in BAND_LABELS], [u for u in us if u.get("stratum") == "control"], dict((b, [u for u in us if u.get("stratum") == b]) for b in BAND_LABELS)


def boot_lift(boot: Boot, group: list, ctrl: list) -> np.ndarray:
    """Replicates of the pooled hang-free share of `group` over that of `ctrl`."""
    gs, cs = by_sym(group), by_sym(ctrl)
    num = sum(boot.sum(s, us, "HF") for s, us in gs.items()) / float(max(1, len(group)))
    den = sum(boot.sum(s, us, "HF") for s, us in cs.items()) / float(max(1, len(ctrl)))
    return ratio_vec(num, den)


def boot_for(era: str, units: list, mode: str, n_boot: int = BOOT_N, seed: int = BOOT_SEED) -> Boot:
    return Boot(era, by_sym([u for u in units if u["era"] == era]), n_boot, seed, mode)


def pred_lift(i: int, text: str, units: list, thr: float, n_boot: int) -> dict:
    """Predictions (1) and (4): the hang-free share of the R1 stratum over that of the controls, at least `thr` in BOTH eras."""
    pts, alts, hits = {}, [], []
    for era in ERAS:
        r1, ct, _b = strata_split(units, era)
        p = lift_pooled(r1, ct)
        pts[era] = p
        hits.append(None if p is None else ge(p, thr))
        iv = []
        if n_boot:
            for mode in ("cell", "calendar"):
                bt = boot_for(era, r1 + ct, mode, n_boot)
                iv.append("%s %s" % (mode, band(boot_lift(bt, r1, ct), p)))
        alts.append("%s: R1 share %s (%d), controls %s (%d), lift %s%s; pair-standardised lift %s" % (
            era, _f(share(r1)), len(r1), _f(share(ct)), len(ct), _f(p, "%.2f"), (" 95% blocks: " + "; ".join(iv)) if iv else "", _f(lift_by_pair(r1, ct), "%.2f")))
    return item(i, text, tri_all(hits), "lift early %s mid %s (bar %.2f)" % (_f(pts["early"], "%.2f"), _f(pts["mid"], "%.2f"), thr), alts)


def pred2(s1a: list, n_boot: int) -> dict:
    means = ctrl_means(s1a)
    hits_mono, falls, alts, vals = [], [], [], []
    for era in ERAS:
        _r1, _ct, bands = strata_split(s1a, era)
        rr = [rel_rate_group(bands[b], means) for b in BAND_LABELS]
        mono = monotone_down(rr)
        fall = ge((rr[0] - rr[2]) / rr[0], P2_FALL) if (rr[0] not in (None, 0) and rr[2] is not None) else None
        hits_mono.append(mono if all(v is not None for v in rr) else None)
        falls.append(fall)
        iv = ""
        if n_boot:
            ct = by_sym([u for u in s1a if u["era"] == era and u.get("stratum") == "control"])
            ivs = []
            for mode in ("cell", "calendar"):
                bt = boot_for(era, [u for u in s1a if u["era"] == era], mode, n_boot)
                rv = []
                for b in (BAND_LABELS[0], BAND_LABELS[2]):
                    g = by_sym(bands[b])
                    num = sum(bt.sum(s, us, "N365") for s, us in g.items())
                    exp = sum(len(us) * (bt.sum(s, ct.get(s, []), "N365") / float(max(1, len(ct.get(s, []))))) for s, us in g.items())
                    rv.append(ratio_vec(num, exp))
                ivs.append("%s band3/band1 %s" % (mode, band(ratio_vec(rv[1], rv[0]), ratio_of(rr[2], rr[0]))))
            iv = "; 95% blocks: " + "; ".join(ivs)
        alts.append("%s: relative rates band1 %s band2 %s band3 %s (non-increasing: %s; band3 over band1 %s, a fall of 15 percent needs <= %.2f)%s; pairs with no control basket: %s" % (
            era, _f(rr[0]), _f(rr[1]), _f(rr[2]), mono, _f(ratio_of(rr[2], rr[0])), 1.0 - P2_FALL, iv, ",".join(zero_cells(means, era)) or "none"))
        vals.append(rr)
    hit = tri_all([tri_all(hits_mono), (None if all(f is None for f in falls) else any(f for f in falls if f is not None))])
    return item(2, "the relative rate of baskets is non-increasing across the three bands in both eras and falls by at least 15 percent from band1 to band3 in at least one era",
                hit, "non-increasing early/mid %s/%s; fall >= 15 percent early/mid %s/%s" % (hits_mono[0], hits_mono[1], falls[0], falls[1]), alts)


def pred3(s1a: list, old_rates: dict) -> dict:
    ctrl = cells_of([u for u in s1a if u.get("stratum") == "control"])
    if not ctrl or not old_rates:
        return item(3, "the new controls reproduce the old base rates within the binomial noise in 5 of 7 pairs", None, "no controls or no old base rates", [])
    res = control_noise(ctrl, old_rates)
    inside = sum(1 for v in res.values() if v["inside"])
    cellin = sum(1 for v in res.values() for e in ERAS if v["cells"][e][3])
    ncell = sum(1 for v in res.values() for e in ERAS if v["cells"][e][3] is not None)
    alts = ["%s: controls hang-free %d of %d, old base rates early %.3f mid %.3f -> %s; per pair-era %s" % (
        s, v["x"], v["n"], v["cells"]["early"][2], v["cells"]["mid"][2], "inside" if v["inside"] else "OUTSIDE",
        ", ".join("%s %d/%d %s" % (e, v["cells"][e][0], v["cells"][e][1], "in" if v["cells"][e][3] else "OUT") for e in ERAS)) for s, v in sorted(res.items())]
    alts.append("alternative reading: pair-eras inside their own binomial band: %d of %d" % (cellin, ncell))
    return item(3, "the new controls reproduce the old base rates of the seed-1004 cells within the binomial noise (a pooled hang-free share inside the old cells' range by pair, 5 of 7 pairs)",
                inside >= P3_PAIRS, "%d of %d pairs inside (bar %d)" % (inside, len(res), P3_PAIRS), alts)


def pred5(s1a: list, s1c: list) -> dict:
    a = dict(((u["sym"], u["era"], u["name"]), u) for u in s1a)
    n = ge = gt = 0
    for u in s1c:
        o = a.get((u["sym"], u["era"], u["name"]))
        if o is None:
            continue
        n += 1
        ge += 1 if u["n365"] >= o["n365"] else 0
        gt += 1 if u["n365"] > o["n365"] else 0
    if not n:
        return item(5, "the static twin has at least as many baskets as its adaptive parent in more than half of the units", None, "no unit has both documents", [])
    return item(5, "the static twin has at least as many baskets as its adaptive parent in more than half of the units", ge > n / 2.0,
                "static >= adaptive in %d of %d units (%.1f percent)" % (ge, n, 100.0 * ge / n), ["strictly more baskets in %d of %d units (%.1f percent); equal in %d (zero in both for most)" % (gt, n, 100.0 * gt / n, ge - gt)])


def pair_units(arm_units: list, parents: dict) -> list:
    """[(arm unit, parent unit)] for the arm units whose parent (sym, era, f_ name) is in `parents`."""
    out = []
    for u in arm_units:
        p = parents.get((u["sym"], u["era"], u["parent"]))
        if p is not None:
            out.append((u, p))
    return out


def sums(pairs: list, key: str):
    return sum(a[key] for a, _b in pairs), sum(b[key] for _a, b in pairs)


def boot_pairs_ratio(pairs: list, mode: str, n_boot: int, what: str = "N365"):
    """Replicates of (sum of `what` of the arms) / (sum of the parents') over the pairs, one shared resample per cell."""
    out = None
    for era in ERAS:
        us = [x for pr in pairs for x in pr if x["era"] == era]
        if not us:
            continue
        bt = Boot(era, by_sym(us), n_boot, BOOT_SEED, mode)
        ga, gb = by_sym([a for a, _b in pairs if a["era"] == era]), by_sym([b for a, b in pairs if a["era"] == era])
        na = sum(bt.sum(s, v, what) for s, v in ga.items())
        nb = sum(bt.sum(s, v, what) for s, v in gb.items())
        out = (na, nb) if out is None else (out[0] + na, out[1] + nb)
    return None if out is None else ratio_vec(out[0], out[1])


def pred67(s1b: list, parents: dict, n_boot: int) -> tuple:
    pw = pair_units([u for u in s1b if u["arm_kind"] == "w16"], parents)
    pt = pair_units([u for u in s1b if u["arm_kind"] == "w16t"], parents)
    pm = pair_units([u for u in s1b if u["arm_kind"] == "md"], parents)
    out = []
    # (6)
    if pw:
        a, b = sums(pw, "n365")
        r = ratio_of(a, b)
        down = sum(1 for x, y in pw if x["closed"] < y["closed"])
        iv = "; 95%% blocks: %s" % "; ".join("%s %s" % (m, band(boot_pairs_ratio(pw, m, n_boot), r, "%.3f")) for m in ("cell", "calendar")) if n_boot else ""
        out.append(item(6, "w16 (step x1.6, take held): baskets down by at least 15 percent pooled and closed profit down in more than half of the units",
                        (ge((b - a) / float(b), P6_DROP) and (down > len(pw) / 2.0)) if b else None,
                        "baskets %d -> %d (ratio %s, bar <= %.2f); closed profit down in %d of %d units (%.1f percent)" % (b, a, _f(r), 1.0 - P6_DROP, down, len(pw), 100.0 * down / len(pw)),
                        ["pooled over %d units; stuck days %.0f -> %.0f%s" % (len(pw), sums(pw, "stuck")[1], sums(pw, "stuck")[0], iv)]))
    else:
        out.append(item(6, "w16 baskets down by 15 percent and closed profit down in more than half of the units", None, "no w16 unit with a parent", []))
    # (7)
    com = set((x["sym"], x["era"], x["parent"]) for x, _y in pw) & set((x["sym"], x["era"], x["parent"]) for x, _y in pt)
    pw2 = [(x, y) for x, y in pw if (x["sym"], x["era"], x["parent"]) in com]
    pt2 = [(x, y) for x, y in pt if (x["sym"], x["era"], x["parent"]) in com]
    if com:
        rw, rt = ratio_of(*sums(pw2, "n365")), ratio_of(*sums(pt2, "n365"))
        redw, redt = (1.0 - rw) if rw is not None else None, (1.0 - rt) if rt is not None else None
        if redw is not None and redt is not None:
            same = le(abs(redt - redw), P7_POINTS)
            out.append(item(7, "w16t (step and take x1.6, q held): the reduction of baskets is SMALLER than w16's (equal within 3 points means the corpus is one axis, q)", redt < redw,
                            "reduction w16t %.3f, w16 %.3f on the %d common units; w16 reduces %.1f points more; within 3 points (one axis): %s" % (redt, redw, len(com), 100.0 * (redw - redt), same),
                            ["baskets: parents %d, w16 %d, w16t %d" % (sums(pw2, "n365")[1], sums(pw2, "n365")[0], sums(pt2, "n365")[0])]))
        else:
            out.append(item(7, "w16t reduction smaller than w16's", None, "a ratio is undefined (no parent basket)", []))
    else:
        out.append(item(7, "w16t reduction smaller than w16's", None, "no unit has both arms with a parent", []))
    # (8)
    if pm:
        up = sum(1 for x, y in pm if x["n365"] > y["n365"])
        upe = sum(1 for x, y in pm if x["n365"] >= y["n365"])
        out.append(item(8, "md (mult_stop lowered by 3): baskets up in more than half of the units", up > len(pm) / 2.0,
                        "more baskets than the parent in %d of %d units (%.1f percent)" % (up, len(pm), 100.0 * up / len(pm)),
                        ["at least as many in %d units (%.1f percent); baskets %d -> %d" % (upe, 100.0 * upe / len(pm), sums(pm, "n365")[1], sums(pm, "n365")[0])]))
    else:
        out.append(item(8, "md baskets up in more than half of the units", None, "no md unit with a parent", []))
    return out, pw, pt, pm


def pred9_11(s1d: list, local: dict, n_boot: int) -> tuple:
    """(9) days beyond day 180 pooled over the history cells and (11) the trades ratio.  s1d = farm units (arm noop / st160 / st200 in 'name'), local = {(sym, era, arm): unit} (st130 and the local noop)."""
    farm = dict(((u["sym"], u["era"], u["name"]), u) for u in s1d)
    cells = sorted({(u["sym"], u["era"]) for u in s1d if u["name"] == "noop"})
    full = [c for c in cells if all((c[0], c[1], a) in farm for a in ("noop", "st160", "st200")) and (c[0], c[1], "st130") in local]
    if not full:
        return item(9, "st160 at least 12 percent and st200 at least 20 percent fewer days beyond day 180 than the noop, monotone", None, "no history cell with noop, st130, st160 and st200", []), \
            item(11, "the trades ratio of the step arms is at most 1.0", None, "no complete history cell", [])
    unit = lambda c, a: farm[(c[0], c[1], a)] if a != "st130" else local[(c[0], c[1], "st130")]       # noqa: E731
    st = dict((a, sum(unit(c, a)["stuck"] for c in full)) for a in ("noop", "st130", "st160", "st200"))
    n365 = dict((a, sum(unit(c, a)["n365"] for c in full)) for a in ("noop", "st130", "st160", "st200"))
    red = dict((a, ((st["noop"] - st[a]) / st["noop"]) if st["noop"] > 0 else None) for a in ("st130", "st160", "st200"))
    mono = st["noop"] >= st["st130"] >= st["st160"] >= st["st200"]
    h9 = (ge(red["st160"], P9_ST160) and ge(red["st200"], P9_ST200) and mono) if st["noop"] > 0 else None
    leg = ["stuck days: noop %.0f, st130 %.0f, st160 %.0f, st200 %.0f; baskets noop %d st130 %d st160 %d st200 %d; %d of %d history cells complete" % (
        st["noop"], st["st130"], st["st160"], st["st200"], n365["noop"], n365["st130"], n365["st160"], n365["st200"], len(full), len(cells))]
    it9 = item(9, "days beyond day 180 pooled over the history cells: st160 at least 12 percent lower and st200 at least 20 percent lower than the noop, monotone in the step",
               h9, "reduction st130 %s, st160 %s (bar %.2f), st200 %s (bar %.2f); monotone %s" % (_f(red["st130"]), _f(red["st160"]), P9_ST160, _f(red["st200"]), P9_ST200, mono), leg)
    have = [c for c in full if all(unit(c, a).get("trades") is not None for a in ("noop", "st130", "st160", "st200"))]
    if not have:
        it11 = item(11, "the trades ratio of the step arms is at most 1.0", None, "trades not computed (run --score without --no-money)", [])
    else:
        tr = dict((a, sum(unit(c, a)["trades"] for c in have)) for a in ("noop", "st130", "st160", "st200"))
        rat = dict((a, ratio_of(tr[a], tr["noop"])) for a in ("st130", "st160", "st200"))
        it11 = item(11, "the trades ratio of the step arms is at most 1.0", all(v is not None and le(v, P11_RATIO) for v in rat.values()),
                    "trades noop %d, ratios st130 %s st160 %s st200 %s (bar <= %.1f), %d cells" % (tr["noop"], _f(rat["st130"]), _f(rat["st160"]), _f(rat["st200"]), P11_RATIO, len(have)), [])
    return it9, it11


def pred10(ours: dict) -> dict:
    """(10) on OURS the yearly ratio of st200 is a LOSS or TIE against the noop in at least 4 of 7 legs.  ours = {sym: {'champion': metric, 'st200': metric}}."""
    txt = "on OURS the yearly ratio of st200 is a LOSS or TIE against the noop in at least 4 of 7 legs"
    legs = [s for s in PAIRS if ours.get(s) and ours[s].get("champion") and ours[s].get("st200")]
    if len(legs) < len(PAIRS):
        return item(10, txt, None, "NOT RUN: %d of 7 legs have the st200 card on OUR tape (the farm run is the duty session's; see --plan s1d_ours)" % len(legs), [])
    import t514_lever_tournament as K
    v = [K.verdict(ours[s]["champion"]["yearly"], ours[s]["st200"]["yearly"]) for s in legs]
    lt = sum(1 for x in v if x in ("loss", "tie"))
    return item(10, txt, lt >= P10_LEGS, "loss or tie in %d of %d legs (bar %d): %s" % (lt, len(legs), P10_LEGS, ", ".join("%s %s" % (s, x) for s, x in zip(legs, v))), [])


def decision_lines(items: list) -> list:
    """The decision rules written in predict_1019s1, applied to the scored items (a rule whose item is not scorable is printed as pending)."""
    h = dict((i["id"], (None if i.get("incomplete") else i["hit"])) for i in items)
    L = []
    L.append("(1) fails in either era -> the R1 association was a property of the seed-1004 draw: stages 1b-2 are cut: " + ("PENDING (1 not scorable)" if h.get(1) is None else ("APPLIES" if h[1] is False else "does not apply (1 holds)")))
    L.append("(1) holds and (4) fails -> R1 is an adaptive-route fact only: no lever for live sets: " + ("PENDING" if h.get(1) is None or h.get(4) is None else ("APPLIES" if (h[1] and h[4] is False) else "does not apply")))
    L.append("(7) equals (6) within 3 points -> restate the rule on q = take/step and drop S as the axis: see the item (7) line (within 3 points: yes / no)")
    L.append("(9) and (10) both hold -> the PRODUCT is a dose lever for champions with its price in the current regime (a proposal for new sets, the operator's word needed): " + (
        "PENDING" if h.get(9) is None or h.get(10) is None else ("APPLIES" if (h[9] and h[10]) else "does not apply")))
    L.append("no stage 3 either way.")
    return L


# ============================================================================== paired tables (PAIRED, DECOMPOSED, with trades) and the report

def paired_stats(pairs: list) -> dict:
    """An arm against its parent on the SAME window over a list of (arm unit, parent unit): won / lost / tied by the yearly ratio (project tie band), baskets, stuck days, the change of income as a DIFFERENCE in its two
    parts (closed profit, end mark), the floor ratio and the trades ratio of the sums.  Money columns are None when a unit has no money cell."""
    n = len(pairs)
    out = {"n": n, "baskets": (sum(b["n365"] for _a, b in pairs), sum(a["n365"] for a, _b in pairs)), "stuck": (sum(b["stuck"] for _a, b in pairs), sum(a["stuck"] for a, _b in pairs)),
           "d_closed": sum(a["closed"] - b["closed"] for a, b in pairs)}
    if n and all(a.get("income") is not None and b.get("income") is not None for a, b in pairs):
        v = [T.tie_verdict(b["yearly"], a["yearly"]) for a, b in pairs]
        out.update({"won": v.count("win"), "lost": v.count("loss"), "tied": v.count("tie"),
                    "d_end": sum(a["endmark"] - b["endmark"] for a, b in pairs),
                    "floor_ratio": ratio_of(sum(a["floor"] for a, _b in pairs), sum(b["floor"] for _a, b in pairs)),
                    "trades": (sum(b["trades"] for _a, b in pairs), sum(a["trades"] for a, _b in pairs))})
    else:
        out.update({"won": None, "lost": None, "tied": None, "d_end": None, "floor_ratio": None, "trades": None})
    return out


def paired_lines(title: str, pairs: list) -> list:
    """The paired table: one row per era and one for both; columns are the verdict count, baskets and stuck days (parent > arm), the change of income as closed profit and end mark apart, the floor ratio, the trades."""
    L = [title,
         "  %-8s %5s %-9s %-13s %-17s %11s %11s %7s %-15s" % ("window", "units", "w/l/t", "baskets p>a", "stuck days p>a", "d closed", "d end mark", "floor", "trades p>a (ratio)")]
    for lab, sel in (("early", [p for p in pairs if p[0]["era"] == "early"]), ("mid", [p for p in pairs if p[0]["era"] == "mid"]), ("both", pairs)):
        if not sel:
            L.append("  %-8s %5d (none)" % (lab, 0))
            continue
        s = paired_stats(sel)
        wlt = "%d/%d/%d" % (s["won"], s["lost"], s["tied"]) if s["won"] is not None else "-"
        tr = ("%d>%d (%s)" % (s["trades"][0], s["trades"][1], _f(ratio_of(s["trades"][1], s["trades"][0]), "%.2f"))) if s["trades"] else "-"
        L.append("  %-8s %5d %-9s %-13s %-17s %11.0f %11s %7s %-15s" % (lab, s["n"], wlt, "%d>%d" % s["baskets"], "%.0f>%.0f" % s["stuck"], s["d_closed"],
                                                                    "%.0f" % s["d_end"] if s["d_end"] is not None else "-", _f(s["floor_ratio"], "%.2f"), tr))
    return L


def old_base_rates(log=say, entries=None, extras_fn=None) -> dict:
    """{(sym, era): (hang-free count, candidates)} of the seed-1004 cells, from the existing documents of logs/t485_hist/pool through the probe's cached extras (no money, no engine)."""
    if entries is None:
        entries, _info = T.list_docs(PAIRS, ERAS)
    extras_fn = extras_fn or (lambda e: P0.doc_extras(e, T.default_base(e["sym"])))
    cnt = {}
    for e in entries:
        x = extras_fn(e)
        k = (e["sym"], e["era"])
        a, b = cnt.get(k, (0, 0))
        cnt[k] = (a + (1 if x["n365"] == 0 else 0), b + 1)
    return cnt


def s1d_parity(rows: list, base_of, log=say) -> list:
    """The farm noop of every champion cell against the local t514 noop document, section by section (t614.compare_docs): [(sym, era, identical or None when a document is missing)]."""
    out = []
    for r in rows:
        if r["kind"] != "s1d" or r["arm"] != "noop":
            continue
        fd = read_doc_or_none(farm_path(r))
        ld = read_doc_or_none(local_ref_path(r["sym"], r["era"], "noop", "t514"))
        out.append((r["sym"], r["era"], None if (fd is None or ld is None) else bool(T14.compare_docs(ld, fd)["identical"])))
    return out


def read_sidecar(r: dict):
    """The .meta.json next to the farm document of a plan row, or None."""
    try:
        with io.open(farm_path(r) + ".meta.json", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def throughput_lines(rows: list, meta_of=None) -> list:
    """The farm higher-throughput check that rides on S1a: wall time and peak memory of the early S1a jobs from their sidecars, against the single-job reference of the T-614 queue proof (148 s)."""
    walls, runs, peaks = [], [], []
    for r in rows:
        if r["kind"] != "s1a" or r["era"] != "early":
            continue
        m = (meta_of or read_sidecar)(r)
        if m is None:
            continue
        if m.get("wall_s") is not None:
            walls.append(float(m["wall_s"]))
        if m.get("seconds") is not None:
            runs.append(float(m["seconds"]))
        if m.get("maxrss_mb") is not None:
            peaks.append(float(m["maxrss_mb"]))
    if not runs:
        return ["throughput check (T-614 debt): no S1a early sidecar found"]
    med = sorted(runs)[len(runs) // 2]
    return ["throughput check (T-614 debt, rides on S1a): %d early jobs, run time median %.0f s, max %.0f s (single-job reference 148 s: bar 1.5 x = 222 s -> %s); wall time incl. start-up median %.0f s; peak memory median %.0f MB, max %.0f MB" % (
        len(runs), med, max(runs), "HIT" if med <= 1.5 * 148.0 else "MISS", sorted(walls)[len(walls) // 2] if walls else float("nan"), sorted(peaks)[len(peaks) // 2] if peaks else float("nan"), max(peaks) if peaks else float("nan"))]


def ours_metrics(sym: str, log=say) -> dict:
    """{'champion', 'st130', 'st160', 'st200'} -> cell_metric of the card on OUR tape (T514_POOL for the champion and st130, run_catalog/T613_S1D for the others); an arm without a card is absent."""
    import t508_floor_levers as T8
    import t514_lever_tournament as K
    from python_bridge.catalog import cardfile
    a, b = T8._ep(OURS_WINDOW[0]), T8._ep(OURS_WINDOW[1])
    out = {}
    places = (("champion", K.FARM_CATALOG, "champion"), ("st130", K.FARM_CATALOG, "st130"), ("st160", OURS_CATALOG, "st160"), ("st200", OURS_CATALOG, "st200"), ("champion", OURS_CATALOG, "champion"))
    for arm, cat, nm in places:
        for ext in (".json.gz", ".json"):
            q = os.path.join(cat, sym, nm + ext)
            if os.path.exists(q):
                doc = T8._doc_of_card(cardfile.read_json(q), q)
                if doc:
                    out[arm] = K.cell_metric(doc, a, b)
                break
    return out


def load_all(money: bool, log=say) -> dict:
    import t514_lever_tournament as K
    cache = {}

    def base_of(sym):
        if sym not in cache:
            cache[sym] = K.champion_card_config(sym)
        return cache[sym]
    plans = {}
    for k in PLAN_KINDS:
        p = PLAN_PATH % k
        plans[k] = load_plan(p) if os.path.exists(p) else build_plan(k)[0]
    data = {"plans": plans, "missing": {}}
    s1a, ma = units_of_rows(plans["s1a"], base_of, money, log=log)
    s1c, mc = units_of_rows(plans["s1c"], base_of, money, log=log)
    s1b, mb = units_of_rows(plans["s1b"], base_of, money, log=log)
    s1d, md_ = units_of_rows(plans["s1d"], base_of, money, log=log)
    data.update({"s1a": s1a, "s1c": s1c, "s1b": s1b, "s1d": s1d})
    data["missing"] = {"s1a": len(ma), "s1c": len(mc), "s1b": len(mb), "s1d": len(md_)}
    parents, seen = {}, set()
    for u in s1b:
        k = (u["sym"], u["era"], u["parent"])
        if k in seen:
            continue
        seen.add(k)
        pu = load_unit(local_ref_path(u["sym"], u["era"], u["parent"], "pool"), u["sym"], u["era"], base_of(u["sym"]), money)
        if pu is not None:
            parents[k] = pu
    data["parents"] = parents
    local = {}
    for sym in PAIRS:
        for era in ERAS:
            for arm in ("st130", "noop"):
                u = load_unit(local_ref_path(sym, era, arm, "t514"), sym, era, base_of(sym), money)
                if u is not None:
                    local[(sym, era, arm)] = u
    data["local"] = local
    try:
        data["old_rates"] = old_base_rates(log)
    except Exception as e:                                        # noqa: BLE001 - the item says it cannot be scored
        log("[T-613] the old base rates cannot be read: %s" % e)
        data["old_rates"] = {}
    data["ours"] = dict((s, ours_metrics(s)) for s in PAIRS)
    return data


def score_all(data: dict, n_boot: int = BOOT_N) -> list:
    items = []
    s1a, s1c = data["s1a"], data["s1c"]
    items.append(pred_lift(1, "the hang-free share of the pooled R1 stratum is at least 1.5 times that of the pooled new controls in BOTH eras", s1a, P1_LIFT, n_boot))
    items.append(pred2(s1a, n_boot))
    items.append(pred3(s1a, data["old_rates"]))
    items.append(pred_lift(4, "static twins: the R1 stratum keeps a lift of at least 1.3 over the static controls in both eras", s1c, P4_LIFT, n_boot))
    items.append(pred5(s1a, s1c))
    i67, pw, pt, pm = pred67(data["s1b"], data["parents"], n_boot)
    items += i67
    it9, it11 = pred9_11(data["s1d"], data["local"], n_boot)
    items.append(it9)
    items.append(pred10(data["ours"]))
    items.append(it11)
    data["_pairs"] = {"w16": pw, "w16t": pt, "md": pm}
    return mark_incomplete(items, data.get("missing") or {})


def render_score(items: list, data: dict, info: dict) -> str:
    L = ["T-613 STAGE 1: predictions (1)-(11) of predict_1019s1 SCORED BY THEIR OWN TEXT, with the paired tables",
         "%s: written %s (by date) by `python -X utf8 scripts/t613_stage1.py --score%s` from the farm documents of logs/t614_farm_pool/{s1a,s1b,s1c,s1d}, the local documents of logs/t485_hist (pool: the f_ parents of S1b, t514: noop and st130 of S1d) "
         "and the plan files logs/t613/plan_<kind>.json (sha256 %s); script md5 %s; bootstrap %d replicates, seed %d, episode blocks (pair x window x half-year); prediction: docs/tasks.yaml T-613 predict_1019s1 (09:30 19.10, written before any stage-1 run)." % (
             PROV, info["when"], info["flags"], info["plan_sha"], info["md5"], info["n_boot"], BOOT_SEED),
         "",
         "DOCUMENTS: " + "; ".join("%s %d read, %d missing" % (k, len(data[k]), data["missing"][k]) for k in PLAN_KINDS) + "; S1b parents (local) %d, S1d local %d, farm noop against the local noop: %s" % (
             len(data["parents"]), len(data["local"]), info["parity"]),
         "A prediction whose documents are not all there is scored on those that are and says how many; one with none is NOT SCORABLE, never a MISS.", ""]
    n_hit = sum(1 for i in items if i["hit"] is True and not i.get("incomplete"))
    n_miss = sum(1 for i in items if i["hit"] is False and not i.get("incomplete"))
    for it in items:
        L.append("(%d) %s: %s" % (it["id"], word(it["hit"], it.get("incomplete", False)), it["text"]))
        L.append("      %s" % it["value"])
        for a in it["alts"]:
            L.append("      " + a)
    L += ["", "SCORE: %d HIT, %d MISS, %d incomplete, %d not scorable of %d items" % (n_hit, n_miss, sum(1 for i in items if i.get("incomplete")), sum(1 for i in items if i["hit"] is None and not i.get("incomplete")), len(items)), ""]
    L.append("DECISION RULES of predict_1019s1:")
    L += ["  " + x for x in decision_lines(items)]
    L.append("")
    pr = data.get("_pairs") or {}
    if data["s1b"]:
        for arm in S1B_ARMS:
            if pr.get(arm):
                L += paired_lines("PAIRED: %s against its f_ parent on the same window (S1b; the parent is a LOCAL document, the arm a farm one: parity proved for the pairs of the mini-run and the S1d noop, see DOCUMENTS)" % arm, pr[arm])
                L.append("")
    a = dict(((u["sym"], u["era"], u["name"]), u) for u in data["s1a"])
    st = [(u, a[(u["sym"], u["era"], u["name"])]) for u in data["s1c"] if (u["sym"], u["era"], u["name"]) in a]
    if st:
        L += paired_lines("PAIRED: the static twin (route of the live bots) against its adaptive parent on the same window (S1c against S1a)", st)
        L.append("")
    farm = dict(((u["sym"], u["era"], u["name"]), u) for u in data["s1d"])
    for arm in ("st130", "st160", "st200"):
        prs = []
        for (s, e, n), u in sorted(farm.items()):
            if n == "noop":
                o = data["local"].get((s, e, "st130")) if arm == "st130" else farm.get((s, e, arm))
                if o is not None:
                    prs.append((o, u))
        if prs:
            L += paired_lines("PAIRED: champion %s against the farm noop on the same window (S1d, history cells)" % arm, prs)
            L.append("")
    L += info.get("tail", [])
    return "\n".join(L) + "\n"


def cmd_score(no_money: bool = False, write: str = None, n_boot: int = BOOT_N, log=say) -> int:
    data = load_all(not no_money, log)
    items = score_all(data, n_boot)
    rows = [r for k in PLAN_KINDS for r in data["plans"][k]]
    par = s1d_parity(data["plans"]["s1d"], None)
    n_id = sum(1 for _s, _e, v in par if v)
    info = {"when": time.strftime("%d.%m.%Y %H:%M"), "flags": (" --no-money" if no_money else ""), "md5": script_md5(), "n_boot": n_boot,
            "plan_sha": "/".join(file_sha(PLAN_PATH % k)[:8] if os.path.exists(PLAN_PATH % k) else "-" for k in PLAN_KINDS),
            "parity": "%d of %d cells bit-identical (%s)" % (n_id, len(par), ", ".join("%s %s %s" % (s, e, "yes" if v else ("NO" if v is False else "n/a")) for s, e, v in par)) if par else "no farm noop yet",
            "tail": throughput_lines(rows)}
    text = render_score(items, data, info)
    path = write or SCORE_REPORT
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(text)
    return 0


# ============================================================================== S1d on OUR tape: the copy of t514.farm_ours with the arms and the catalog of this module (NOT RUN by the builder)

def ours_jobs(sym: str, base_padded: dict, patches: dict, problems=cfg_problems) -> dict:
    """{'champion': padded champion config, arm: padded config + the arm's patch}: the jobs of the farm dispatch, as t514.farm_ours builds them (the patch is added to the padded config).  An invalid config stops the plan."""
    jobs = {"champion": dict(base_padded)}
    for arm, patch in sorted(patches.items()):
        cfg = dict(base_padded)
        cfg.update(patch)
        bad = problems(sym, cfg)
        if bad:
            raise SystemExit("[T-613] %s ours %s: the config is invalid for the engine, the job is not submitted: %s" % (sym, arm, "; ".join(bad)[:400]))
        jobs[arm] = cfg
    return jobs


def cmd_ours_farm(sym: str, log=say) -> int:
    """A COPY of t514_lever_tournament.farm_ours (same dispatch, same book pad and per-side curves, one world) for the arms st160 / st200 and a champion control of its own, cards into run_catalog/T613_S1D/<SYM>.
    NOT RUN BY THE BUILDER: the duty session launches it after the reader has read this file, and runs it on ONE leg first (the mini-run of the dispatch)."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    import t509_rank_transfer as K9
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    plan, notes = plan_s1d_ours(lambda s: T.default_base(s))
    if sym not in plan:
        raise SystemExit("[T-613] %s is not one of the seven legs" % sym)
    rm.set_profile("robo")
    jobs = ours_jobs(sym, dict(rm.champion_config(sym, "robo")), plan[sym]["arms"])
    cat = os.path.join(OURS_CATALOG, sym)
    os.makedirs(cat, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, OURS_WINDOW[0], OURS_WINDOW[1])
        for ln in lines:
            log("[warm] %s" % ln)
    warm()
    res, fail = K9.dispatch_retry(lambda: dispatch_configs("t613_s1d", jobs, sym, OURS_WINDOW[0], OURS_WINDOW[1], rm.flags_for("control"), cat, mem_per_worker_mb=mem_per_worker_for(sym, OURS_WINDOW[0], OURS_WINDOW[1]),
                                                          local_per_worker_gb=3.0, local_cap=0, job_timeout=14400, allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)
    if fail:
        log("[T-613] farm refused: %s" % fail)
        return 2
    log("[T-613] farm %s: %d cards in %s" % (sym, len(jobs), cat))
    return 0


# ============================================================================== self-test (synthetic: no ssh, no engine, no repository data)

def _u(sym, era, name, n365=0, stuck=0.0, closed=0.0, stratum=None, parent=None, arm_kind=None, income=None, floor=None, yearly=None, trades=None, kind="x", blocks=None, **kw):
    u = {"sym": sym, "era": era, "name": name, "n365": n365, "stuck": stuck, "blocks": dict(blocks or {}), "nolabel": [0, 0.0], "closed": closed, "kind": kind, "stratum": stratum, "parent": parent, "arm_kind": arm_kind}
    if income is not None:
        u.update(income=income, floor=floor, yearly=yearly, trades=trades, endmark=income - closed)
    u.update(kw)
    return u


def _fx_stream(n: int, offset: int = 0) -> tuple:
    """A synthetic stream: names s000..; the first 12 are in band1's range (to prove a control is never an R1 candidate); then the pattern band1 / band2 / band3 / none repeats.  Steps are integers, S = the step (both sides)."""
    names, patch = [], {}
    steps = {"b1": 80, "b2": 90, "b3": 99, "no": 10}
    pat = ("b1", "b2", "b3", "no")
    for i in range(n):
        nm = "s%03d" % (offset + i)
        v = 80 if i < N_CTRL else steps[pat[(i - N_CTRL) % 4]]
        names.append(nm)
        patch[nm] = {"grid_step_base_pips_buy": v, "grid_step_base_pips_sell": v}
    return names, patch


_FBASE = {"grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 30, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 10, "mult_stop_base_buy": 8, "mult_stop_base_sell": 8}


def _t_draw(check, near) -> None:
    old_S = [float(i) for i in range(1, 101)]
    thr = thresholds(old_S)
    check(near(thr["q75"], 75.25) and near(thr["q85"], 85.15) and near(thr["q95"], 95.05) and thr["n_old"] == 100 and thr["max_old"] == 100.0, "dose edges: the 0.75 / 0.85 / 0.95 quantiles of the seed-1004 S values (linear interpolation): %s" % thr)
    try:
        thresholds([])
        check(False, "no S values of the old draw must be refused")
    except ValueError:
        pass
    check(band_of(75.249, thr) is None and band_of(75.25, thr) == "r1_band1" and band_of(85.149, thr) == "r1_band1" and band_of(85.15, thr) == "r1_band2"
          and band_of(95.049, thr) == "r1_band2" and band_of(95.05, thr) == "r1_band3" and band_of(1000.0, thr) == "r1_band3" and band_of(0.0, thr) is None,
          "bands: below q75 none, the lower edges inclusive, [q95, max] open at the top")
    check(band_of(thr["q75"], thr) == "r1_band1" and band_of(thr["q85"], thr) == "r1_band2" and band_of(thr["q95"], thr) == "r1_band3", "bands: S exactly at an edge belongs to the upper band")
    names, patch = _fx_stream(48)
    S_of = dict((n, float(patch[n]["grid_step_base_pips_buy"])) for n in names)
    st, skipped = select_strata(names, S_of, thr)
    check(st["control"] == names[:12] and skipped == [], "controls are the first 12 names of the stream, even though every one of them sits in band1's range")
    check(st["r1_band1"] == [names[i] for i in range(12, 44, 4)] and st["r1_band2"] == [names[i] for i in range(13, 44, 4)] and st["r1_band3"] == [names[i] for i in range(14, 44, 4)],
          "each band holds the first 8 names in stream order from position 13 on: %s" % st["r1_band1"])
    check(not (set(st["control"]) & set(st["r1_band1"] + st["r1_band2"] + st["r1_band3"])) and all(len(st[b]) == 8 for b in BAND_LABELS), "a candidate is never both a control and an R1 candidate; 8 per band")
    st2, sk2 = select_strata(names, S_of, thr, exclude={names[12], names[13]})
    check(sk2 == [names[12], names[13]] and names[12] not in st2["r1_band1"] and names[13] not in st2["r1_band2"] and st2["r1_band1"][0] == names[16], "a name of the seed-1004 draw is skipped and listed, the next one in the band takes its place")
    st3, sk3 = select_strata(names, S_of, thr, exclude={names[0]})
    check(st3["control"] == names[:12] and sk3 == [], "a control that is also in the old draw stays a control (the controls are the unconditioned stream); the caller lists it as a collision")
    try:
        select_strata(names[:20], S_of, thr)
        check(False, "a stream too short for band1 must raise NotEnough")
    except NotEnough as e:
        check("r1_band1" in str(e) and "20" in str(e), "NotEnough names the band and the stream length: %s" % e)
    try:
        select_strata(names[:11], S_of, thr)
        check(False, "a stream shorter than the controls must raise")
    except NotEnough as e:
        check("fewer than the 12 controls" in str(e), "NotEnough for the controls")
    ex_names = ["x%02d" % i for i in range(12 + 10 + 8 + 8)]
    ex_S = dict((n, 10.0) for n in ex_names)
    for n in ex_names[12:22]:
        ex_S[n] = 80.0
    for n in ex_names[22:30]:
        ex_S[n] = 90.0
    for n in ex_names[30:38]:
        ex_S[n] = 99.0
    st5, _ = select_strata(ex_names, ex_S, thr)
    check(st5["r1_band1"] == ex_names[12:20] and len(st5["r1_band2"]) == 8 and len(st5["r1_band3"]) == 8, "a band that fills first stops at 8 (ten band1 candidates come first, the first eight are taken): %s" % st5["r1_band1"])
    st4, _ = select_strata(names[:43], S_of, thr)
    check(len(st4["r1_band3"]) == 8 and st4["r1_band3"][-1] == names[42], "exactly enough names (the last band3 candidate at position 43) is enough")
    try:
        select_strata(names[:42], S_of, thr)
        check(False, "one name short of band3 must raise")
    except NotEnough as e:
        check("r1_band3" in str(e), "one name short of the last band raises")
    # draw_pair with a fake fresh_doc: the stream grows until the bands fill; the prefix property holds in the fake as in t509
    old_names = ["o%03d" % i for i in range(100)]
    old = {"champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}, "chosen": ["champion"] + old_names, "patch": dict((o, {"grid_step_base_pips_buy": i + 1, "grid_step_base_pips_sell": i + 1}) for i, o in enumerate(old_names))}
    calls = []

    def fdoc(n):
        calls.append(n)
        nm, pt = _fx_stream(n)
        return {"symbol": "AAAAAA", "source": "fresh", "seed": SEED, "tp_floor": 5, "fields": ["f"], "bounds": {}, "coupled_caps": {}, "champion_ref": {"catalog": "CAT", "run_id": "abcd1234"}, "gate_applied": False,
                "champion": "champion", "champion_padded": {"x": 1}, "draw": {"indices": n, "tries": n, "invalid": 0}, "chosen": ["champion"] + nm, "patch": pt, "padded": dict((x, {"p": 1}) for x in nm)}
    doc = draw_pair("AAAAAA", _FBASE, old, fdoc, ("CAT", "abcd1234"), n0=20, nmax=200, log=lambda m: None)
    check(calls == [20, 40, 80], "the stream is doubled until every band holds 8: %s" % calls)
    check(doc["stream_names"] == 80 and len(doc["chosen"]) == 37 and doc["chosen"][0] == "champion" and doc["n"] == 36 and doc["strata"]["control"] == _fx_stream(12)[0], "the draw holds the champion, 12 controls and 24 R1 candidates")
    check(set(doc["stratum"].values()) == set(STRATA) and len(doc["stratum"]) == 36 and set(doc["patch"]) == set(doc["chosen"][1:]) and set(doc["padded"]) == set(doc["patch"]), "stratum, patch and padded cover exactly the 36 chosen")
    check(near(doc["thresholds"]["q75"], 75.25) and doc["old_seed"] == OLD_SEED and doc["seed"] == SEED and all(near(doc["S"][n], doc["patch"][n]["grid_step_base_pips_buy"]) for n in doc["S"]), "thresholds, seeds and S are recorded")
    check(doc["collisions_with_old"] == [] and doc["skipped_collisions"] == [], "no collision with the old draw here")
    old2 = dict(old, chosen=old["chosen"] + ["s000", "s012"], patch=dict(old["patch"], s000={"grid_step_base_pips_buy": 5, "grid_step_base_pips_sell": 5}, s012={"grid_step_base_pips_buy": 5, "grid_step_base_pips_sell": 5}))
    d2 = draw_pair("AAAAAA", _FBASE, old2, fdoc, ("CAT", "abcd1234"), n0=80, nmax=200, log=lambda m: None)
    check(d2["collisions_with_old"] == ["s000"] and d2["skipped_collisions"] == ["s012"] and "s012" not in d2["stratum"] and d2["strata"]["control"][0] == "s000",
          "a control equal to an old candidate (s000) stays a control and is listed as a collision; an R1 candidate equal to an old one (s012) is skipped: %s %s" % (d2["collisions_with_old"], d2["skipped_collisions"]))
    d3 = draw_pair("AAAAAA", _FBASE, dict(old, chosen=old["chosen"] + ["s016"], patch=dict(old["patch"], s016={"grid_step_base_pips_buy": 5, "grid_step_base_pips_sell": 5})), fdoc, ("CAT", "abcd1234"), n0=80, nmax=200, log=lambda m: None)
    check(d3["skipped_collisions"] == ["s016"] and "s016" not in d3["stratum"] and d3["collisions_with_old"] == [], "an R1 candidate that equals an old one is skipped and listed, not chosen")
    try:
        draw_pair("AAAAAA", _FBASE, old, fdoc, ("OTHER", "abcd1234"), n0=80, log=lambda m: None)
        check(False, "a champion other than the one the old draw was made around must stop the draw")
    except SystemExit as e:
        check("champion of today" in str(e), "the champion check names itself")
    try:
        draw_pair("AAAAAA", _FBASE, old, fdoc, ("CAT", "abcd1234"), n0=20, nmax=30, log=lambda m: None)
        check(False, "a stream that never fills the bands within nmax must stop")
    except SystemExit as e:
        check("do not fill the bands" in str(e), "nmax stops the doubling")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "d.json")
        write_draw(doc, p)
        b1 = open(p, "rb").read()
        write_draw(doc, p)
        check(open(p, "rb").read() == b1, "the same draw is rewritten byte for byte")
        other = dict(doc, strata=dict(doc["strata"], control=list(reversed(doc["strata"]["control"]))))
        try:
            write_draw(other, p)
            check(False, "another draw must be refused")
        except SystemExit as e:
            check("ANOTHER draw" in str(e) and "strata" in str(e) and open(p, "rb").read() == b1, "another draw is refused, named by the differing key, and the file is untouched")
        for key, val in (("seed", 1), ("thresholds", {"q75": 1}), ("champion_ref", {"catalog": "X"}), ("tp_floor", 2), ("fields", ["z"]), ("patch", {})):
            try:
                write_draw(dict(doc, **{key: val}), p)
                check(False, "a draw differing in %s must be refused" % key)
            except SystemExit:
                pass
        check(same_draw(doc, dict(doc)) == [] and same_draw(doc, dict(doc, seed=3)) == ["seed"], "same_draw names the keys that differ")
        check(near(json.load(io.open(p, encoding="utf-8"))["thresholds"]["q85"], 85.15), "the file holds the draw document")


def _t_arms(check, near) -> None:
    import t514_lever_tournament as K
    check(scaled(10, 1.3, 2) == 13 and scaled(2, 1.6, 2) == 3 and scaled(5, 1.6, 5) == 8 and scaled(3, 0.4, 2) == 2 and scaled(25, 1.3, 2) == 32 and scaled(3, 0.1, 5) == 5, "scaled: round, floor, half to even (25 x 1.3 = 32.5 -> 32 as Python rounds)")
    cfg = {"grid_step_base_pips_buy": 25, "grid_step_base_pips_sell": 10, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 7, "mult_stop_base_buy": 10, "mult_stop_base_sell": 0}
    check(geom_patch(cfg, 1.3) == K.patch_for("st130", cfg, None) == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 13}, "geom_patch(1.3) is t514's own patch_for('st130') on the same config: %s" % geom_patch(cfg, 1.3))
    check(geom_patch(cfg, None, 0.7) == K.patch_for("tp70", cfg, None), "geom_patch(take 0.7) is t514's patch_for('tp70')")
    check(geom_patch({"take_proffit_base_pips_buy": 2}, None, 1.6) == {"take_proffit_base_pips_buy": 5} and geom_patch({"grid_step_base_pips_buy": 1}, 1.2) == {"grid_step_base_pips_buy": 2}, "floors: a take never below 5 pips, a step never below 2")
    check(OURS_WINDOW == ("2022-06-01", "2026-07-15") and tuple(OURS_WINDOW) == tuple(K.OURS), "the OUR-tape window is t514's own")
    check(geom_patch(cfg, 1.6) == {"grid_step_base_pips_buy": 40, "grid_step_base_pips_sell": 16} and geom_patch(cfg, 2.0) == {"grid_step_base_pips_buy": 50, "grid_step_base_pips_sell": 20}, "step x1.6 and x2.0, the take held")
    check(geom_patch(cfg, 1.6, 1.6) == {"grid_step_base_pips_buy": 40, "grid_step_base_pips_sell": 16, "take_proffit_base_pips_buy": 16, "take_proffit_base_pips_sell": 11}, "step and take x1.6")
    check(geom_patch({"grid_step_base_pips_buy": 25}, 1.6) == {"grid_step_base_pips_buy": 40}, "a side the config does not carry is left out")
    q0 = math.sqrt(12.0 * 8.0 / (30.0 * 20.0))
    pt = geom_patch({"grid_step_base_pips_buy": 30, "grid_step_base_pips_sell": 20, "take_proffit_base_pips_buy": 12, "take_proffit_base_pips_sell": 8}, 1.6, 1.6)
    q1 = math.sqrt(pt["take_proffit_base_pips_buy"] * pt["take_proffit_base_pips_sell"] / float(pt["grid_step_base_pips_buy"] * pt["grid_step_base_pips_sell"]))
    check(pt == {"grid_step_base_pips_buy": 48, "grid_step_base_pips_sell": 32, "take_proffit_base_pips_buy": 19, "take_proffit_base_pips_sell": 13} and abs(q1 / q0 - 1.0) < 0.02, "w16t holds q = take/step up to the rounding (ratio %.4f)" % (q1 / q0))
    check(depth_patch(cfg) == ({"mult_stop_base_buy": 7}, ["mult_stop_base_sell is 0 (uncapped natively): left as it is"]), "md: 10 -> 7, a side at 0 (uncapped) is left as it is and said")
    p1, n1 = depth_patch({"mult_stop_base_buy": 1, "mult_stop_base_sell": 1})
    check(p1 == {} and len(n1) == 2, "md: both sides at 1: nothing to lower")
    check(depth_patch({"mult_stop_base_buy": 2, "mult_stop_base_sell": 3})[0] == {"mult_stop_base_buy": 1, "mult_stop_base_sell": 1} and depth_patch({"mult_stop_base_buy": 4, "mult_stop_base_sell": 15})[0] == {"mult_stop_base_buy": 1, "mult_stop_base_sell": 12},
          "md: never below 1 (2 -> 1, 3 -> 1), 15 -> 12")
    check(depth_patch({"mult_stop_base_buy": None, "mult_stop_base_sell": 5})[0] == {"mult_stop_base_sell": 2}, "md: a missing value counts as 0 (uncapped)")
    check(arm_patch(cfg, "w16")[0] == geom_patch(cfg, 1.6) and arm_patch(cfg, "w16t")[0] == geom_patch(cfg, 1.6, 1.6) and arm_patch(cfg, "md") == depth_patch(cfg)
          and arm_patch(cfg, "st130")[0] == geom_patch(cfg, 1.3) and arm_patch(cfg, "st160")[0] == geom_patch(cfg, 1.6) and arm_patch(cfg, "st200")[0] == geom_patch(cfg, 2.0), "arm_patch dispatches the arms to their formulas")
    try:
        arm_patch(cfg, "w99")
        check(False, "an unknown arm must raise")
    except ValueError:
        pass
    check(K_W16 == 1.6 and DEPTH_DROP == 3 and ST_K == {"st130": 1.3, "st160": 1.6, "st200": 2.0} and STEP_FLOOR == 2 and TAKE_FLOOR == 5 and K.GEOM_SCALE["st130"] == ("grid_step_base_pips", 1.3, 2) and K.GEOM_SCALE["tp70"][2] == TAKE_FLOOR,
          "the constants of the arms agree with t514's GEOM_SCALE floors")


def _fake_draws() -> dict:
    out = {}
    for sym in PAIRS:
        strata = dict((st, ["%s_%s_%d" % (sym[:3], st[:6], i) for i in range(N_CTRL if st == "control" else PER_BAND)]) for st in STRATA)
        names = [n for st in STRATA for n in strata[st]]
        out[sym] = {"strata": strata, "patch": dict((n, {"grid_step_base_pips_buy": 30 + i}) for i, n in enumerate(names)), "S": dict((n, 30.0 + i) for i, n in enumerate(names)), "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}
    return out


def _t_plans(check, near) -> None:
    dr = _fake_draws()
    a = plan_s1a(dr)
    check(cref_text({"champion_ref": {"catalog": "C", "run_id": "abcdef1234"}}) == "C/abcdef12" and cref_text({}) == "" and cref_text(None) == "", "cref_text: catalog / first eight of the run id, nothing when none is recorded")
    check(all(r["champion"] == "CAT/abcd1234" for r in plan_s1a(_fake_draws())) and all(r["champion"] == "CAT/abcd1234" for r in plan_s1c(_fake_draws())), "S1a and S1c rows record the champion of the draw")
    check(len(a) == 504 and sum(1 for r in a if r["era"] == "early") == 252 and all(r["static"] is False and r["interleaved"] is False and r["sub"] == "s1a" and r["kind"] == "s1a" for r in a), "S1a: 7 x 36 x 2 = 504 adaptive jobs in sub s1a")
    check(sum(1 for r in a if r["stratum"] == "control") == 7 * 12 * 2 and sum(1 for r in a if r["stratum"] in BAND_LABELS) == 7 * 24 * 2 and all(r["seed"] == SEED for r in a), "S1a: 12 controls and 24 R1 jobs a pair-era, seed recorded")
    c = plan_s1c(dr)
    check(len(c) == 504 and all(r["static"] is True and r["sub"] == "s1c" for r in c), "S1c: a static twin of every S1a job, sub s1c")
    check([r["sym"] for r in c if r["era"] == "early" and r["stage"] == 1 and r["stratum"] == "control" and r["arm"].endswith("_0")] == ["EURCAD", "USDJPY", "GBPCHF"], "S1c: stage 1 is EURCAD, USDJPY, GBPCHF in that order")
    check(c[0]["stage"] == 1 and c[0]["sym"] == "EURCAD" and all(r["stage"] == 2 for r in c[3 * 72:]) and sorted({r["sym"] for r in c if r["stage"] == 1}) == sorted(FIRST_STATIC), "S1c: the three first pairs fill the first 216 rows, the other four are stage 2")
    check(set((r["sym"], r["era"], r["arm"]) for r in a) == set((r["sym"], r["era"], r["arm"]) for r in c), "S1c twins are exactly the S1a candidates")
    base = dict(_FBASE, max_spread=40)
    fresh = {"patch": {"f_aaaaaaaa": {"grid_step_base_pips_buy": 30}, "f_bbbbbbbb": {"mult_stop_base_buy": 1, "mult_stop_base_sell": 1}}, "champion_ref": {"catalog": "CAT", "run_id": "abcd1234ffff"}}
    levp = {"chosen": ["champion", "q70_aaaaaaaa", "w13_aaaaaaaa", "q70_bbbbbbbb", "w13_bbbbbbbb"], "parent_of": {"q70_aaaaaaaa": "f_aaaaaaaa", "w13_aaaaaaaa": "f_aaaaaaaa", "q70_bbbbbbbb": "f_bbbbbbbb", "w13_bbbbbbbb": "f_bbbbbbbb"}}
    check(levp_parents(levp) == ["f_aaaaaaaa", "f_bbbbbbbb"] and levp_parents({"chosen": ["champion", "w13_cccccccc"], "parent_of": {}}) == ["f_cccccccc"], "levp parents: each once, in chosen order, f_<hex> by default")
    seen = []

    def prob(sym, cfg):
        seen.append(cfg)
        return ["boom"] if cfg["grid_step_base_pips_buy"] == 48 else []
    rows, notes = plan_s1b(lambda s: dict(base), lambda s: fresh, lambda s: levp, problems=prob, ladder_same_fn=lambda c0, c1: False)
    names = sorted({r["arm"] for r in rows})
    check(names == ["md_aaaaaaaa", "w16_bbbbbbbb", "w16t_bbbbbbbb"], "S1b: aaaa loses w16 and w16t (invalid), bbbb loses md (nothing to lower): %s" % names)
    check(len(rows) == 3 * 7 * 2 and all(r["sub"] == "s1b" and r["static"] is False and r["champion"] == "CAT/abcd1234" for r in rows), "S1b: 3 arm-candidates x 7 pairs x 2 eras, each row records the champion of the seed-1004 draw")
    ra = [r for r in rows if r["arm"] == "md_aaaaaaaa"][0]
    check(ra["config_patch"] == {"grid_step_base_pips_buy": 30, "mult_stop_base_buy": 5, "mult_stop_base_sell": 5} and ra["scaled"] == {"mult_stop_base_buy": 5, "mult_stop_base_sell": 5} and ra["parent"] == "f_aaaaaaaa" and ra["arm_kind"] == "md",
          "S1b md row: the parent's patch plus the lowered stops (8 - 3 = 5), the parent and the arm recorded: %s" % ra["config_patch"])
    rw = [r for r in rows if r["arm"] == "w16_bbbbbbbb"][0]
    check(rw["config_patch"] == {"mult_stop_base_buy": 1, "mult_stop_base_sell": 1, "grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48} and rw["scaled"] == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48},
          "S1b w16 row is computed against the candidate's OWN config (champion 20 / 30 -> 32 / 48), take untouched: %s" % rw["config_patch"])
    check(any("md_bbbbbbbb: NOT EMITTED" in n for n in notes) and any("w16_aaaaaaaa: NOT EMITTED" in n and "invalid" in n for n in notes) and any("w16t_aaaaaaaa: NOT EMITTED" in n for n in notes), "every dropped arm is said in the notes")
    rows2, notes2 = plan_s1b(lambda s: dict(base), lambda s: fresh, lambda s: levp, problems=lambda s, c: [], ladder_same_fn=lambda c0, c1: True)
    check(sorted({r["arm"] for r in rows2}) == ["w16_aaaaaaaa", "w16_bbbbbbbb", "w16t_aaaaaaaa", "w16t_bbbbbbbb"] and any("md_aaaaaaaa: NOT EMITTED - the lot ladder stays" in n for n in notes2),
          "S1b: an md arm whose lot ladder does not change is not emitted and is said; the step arms are never asked about the ladder: %s" % sorted({r["arm"] for r in rows2}))
    lad = {"lots_base_buy": 0.01, "lots_base_sell": 0.01, "multi_lots_factor_base_buy": 1.5, "multi_lots_factor_base_sell": 1.5, "mult_start_base_buy": 2, "mult_start_base_sell": 2, "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
           "mult_stop_base_buy": 9, "mult_stop_base_sell": 9, "max_lot_base_buy": 3.0, "max_lot_base_sell": 3.0, "grid_step_base_pips_buy": 20, "grid_step_base_pips_sell": 20, "take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 10}
    for _b in ("grid_add_pips_base", "grid_level_base", "grid_level2_start_base", "grid_level2_add_pips_base", "grid_level3_base", "grid_level3_add_pips_base", "grid_stop_base", "multi_lots_level3_base", "multi_lots_level3_corr_base",
               "mult4_base", "mult4_add_base", "take_proffit_level1_base", "take_proffit_level1_corr_base", "take_proffit_level2_base", "take_proffit_level2_corr_base", "take_proffit_level3_base", "take_proffit_level3_fix_pips_base"):
        lad[_b + "_buy"] = lad[_b + "_sell"] = 0
    lad.update(multi_lots_level2_start_base_buy=4, multi_lots_level2_start_base_sell=4, multi_lots_level2_corr_base_buy=0.2, multi_lots_level2_corr_base_sell=0.2)
    unc = dict(lad, max_lot_base_buy=0, max_lot_base_sell=0)
    lo = dict(lad, mult_stop_base_buy=6, mult_stop_base_sell=6)
    check(ladder_same_cfg(lad, lo) and not ladder_same_cfg(unc, dict(unc, mult_stop_base_buy=6, mult_stop_base_sell=6)) and not ladder_same_cfg(unc, dict(unc, mult_stop_base_sell=6)) and ladder_same_cfg(unc, dict(unc)),
          "ladder_same_cfg: with the lot cap binding at knee 3 a stop lowered from 9 to 6 changes nothing; with no cap the same change moves the lots of the knees above the stop (the factor grows by 0.2 per knee from knee 4): %s %s" % (ladder_lots(unc, "buy")[6:9], ladder_lots(dict(unc, mult_stop_base_buy=6), "buy")[6:9]))
    check(ladder_lots(lad, "buy")[0] == 0.01 and len(ladder_lots(lad, "buy")) == 15 and ladder_lots(lad, "buy")[-1] == 0.03 and ladder_lots(unc, "buy")[-1] > 0.03, "ladder_lots: 15 knees, the cap of 3 first lots (0.03) at the end, no cap beyond it")
    d, dn = plan_s1d(lambda s: dict(base), lambda s: ("CAT", "abcd1234"), problems=lambda s, c: [])
    check(len(d) == 7 * 3 * 2 and dn == [] and all(r["sub"] == "s1d" and r["champion"] == "CAT/abcd1234" for r in d), "S1d: 7 pairs x (noop, st160, st200) x 2 eras = 42 jobs")
    d2, dn2 = plan_s1d(lambda s: dict(base), lambda s: ("CAT", "abcd1234"), problems=lambda s, c: ["bad"] if c.get("grid_step_base_pips_buy") == 32 else [])
    check(sorted({r["arm"] for r in d2}) == ["noop", "st200"] and len(dn2) == 7 and all("st160: NOT EMITTED - invalid" in n for n in dn2), "S1d: an arm whose config the engine refuses is not emitted and is said: %s" % dn2[:1])
    pn = dict(((r["arm"], r["era"]), r["config_patch"]) for r in d if r["sym"] == "AUDCAD")
    check(pn[("noop", "early")] == {"max_spread": 40} and pn[("st160", "mid")] == {"grid_step_base_pips_buy": 32, "grid_step_base_pips_sell": 48} and pn[("st200", "early")] == {"grid_step_base_pips_buy": 40, "grid_step_base_pips_sell": 60},
          "S1d patches: the t514 no-op, step x1.6 and x2.0 of the champion's own config (20 / 30): %s" % pn)
    o, on = plan_s1d_ours(lambda s: dict(base), problems=lambda s, c: [])
    check(sorted(o) == sorted(PAIRS) and sorted(o["AUDCAD"]["arms"]) == ["st160", "st200"] and o["AUDCAD"]["window"] == list(OURS_WINDOW) and o["AUDCAD"]["catalog"] == "run_catalog/T613_S1D/AUDCAD" and o["AUDCAD"]["study"] == "t613_s1d" and on == [],
          "S1d ours plan: per leg the two arms, the OUR window, the catalog and study of this module")
    o2, on2 = plan_s1d_ours(lambda s: dict(base), problems=lambda s, c: ["bad"])
    check(all(v["arms"] == {} for v in o2.values()) and len(on2) == 14, "S1d ours: an invalid arm is not emitted and is said")
    j = ours_jobs("AUDCAD", {"a": 1, "grid_step_base_pips_buy": 20}, {"st160": {"grid_step_base_pips_buy": 32}}, problems=lambda s, c: [])
    check(j == {"champion": {"a": 1, "grid_step_base_pips_buy": 20}, "st160": {"a": 1, "grid_step_base_pips_buy": 32}}, "ours jobs: the padded champion and the padded champion plus the patch, as t514.farm_ours builds them")
    try:
        ours_jobs("AUDCAD", {"a": 1}, {"st160": {"x": 1}}, problems=lambda s, c: ["no"])
        check(False, "an invalid ours config must stop the plan")
    except SystemExit:
        pass
    try:
        build_plan("zzz")
        check(False, "an unknown plan name must stop")
    except SystemExit:
        pass
    check(plan_summary(a[:2] + c[:1]).endswith("= 3 jobs") and "s1a early 2" in plan_summary(a[:2] + c[:1]), "plan_summary counts by kind and era")


def _t_lint(check, near) -> None:
    good = row("AUDCAD", "early", "f_aaaaaaaa", {"grid_step_base_pips_buy": 30}, False, "s1a", "s1a", stratum="control", champion="CAT/abcd1234")
    jobs_of = lambda rows: [{"key": "k%d" % i, "sym": r["sym"], "d0": "2010-05-20", "d1": "2014-12-01", "est_mb": 14964} for i, r in enumerate(rows)]       # noqa: E731
    man = {"files": {"a.parquet": {"verified": True}}}
    kw = dict(base_of=lambda s: dict(_FBASE), make_jobs=jobs_of, files_of=lambda j: [{"rel": "a.parquet"}], manifest=man, written=lambda j: False, problems=lambda s, c: [], exists=lambda p: True, champion_now=lambda s: ("CAT", "abcd1234ffff"))
    nochamp = check_plan([{k: v for k, v in good.items() if k != "champion"}], **kw)
    check(nochamp["problems"] == [] and any("1 rows record no champion" in w for w in nochamp["warnings"]), "a row that records no champion is a warning, not a problem: %s" % nochamp["warnings"])
    drift = check_plan([good], **dict(kw, champion_now=lambda s: ("CAT", "ffff0000")))["problems"]
    check(len(drift) == 1 and "the champion of today is CAT/ffff0000, the plan was built around CAT/abcd1234" in drift[0], "a champion that changed since the plan was built is a problem: %s" % drift)
    check(check_plan([good], **dict(kw, champion_now=lambda s: ("CAT", "abcd1234")))["problems"] == [] and check_plan([good], **dict(kw, champion_now=lambda s: ("CAT", "abcd1234deadbeef")))["problems"] == [],
          "the run id is compared by its first eight characters")
    rep = check_plan([good, dict(good, era="mid")], **kw)
    check(rep["problems"] == [] and rep["warnings"] == [] and rep["to_run"] == 2 and rep["n"] == 2 and rep["by"] == {("s1a", "early"): 1, ("s1a", "mid"): 1}, "a clean plan: no problem, 2 jobs to run, counted by kind and era: %s" % rep["problems"])
    check(check_plan([good], **dict(kw, written=lambda j: True))["to_run"] == 0, "jobs with a farm document are not 'to run'")
    bad = check_plan([{k: v for k, v in good.items() if k != "kind"}], **kw)["problems"]
    check(len(bad) == 1 and "lacks kind" in bad[0], "a row without a field is a problem: %s" % bad)
    check("outside the design" in check_plan([dict(good, sym="EURUSD")], **kw)["problems"][0] and "outside the design" in check_plan([dict(good, sub="pool")], **kw)["problems"][0] and "outside the design" in check_plan([dict(good, era="ours")], **kw)["problems"][0],
          "a pair, a sub or an era outside the design is a problem")
    check("together" in check_plan([dict(good, config_patch={})], **kw)["problems"][0] and "together" in check_plan([dict(good, arm="")], **kw)["problems"][0], "an arm without a patch (and a patch without an arm) is a problem")
    pr = check_plan([good], **dict(kw, problems=lambda s, c: ["field X must be > 0"]))["problems"]
    check(len(pr) == 1 and "validate(): field X" in pr[0], "a config the engine refuses is a problem: %s" % pr)
    pv = lambda s_, c: ["step 30"] if c.get("grid_step_base_pips_buy") == 30 else []                     # noqa: E731
    check(len(check_plan([good], **dict(kw, problems=pv))["problems"]) == 1 and check_plan([dict(good, config_patch={"grid_step_base_pips_buy": 31})], **dict(kw, problems=pv))["problems"] == [],
          "the lint validates the config WITH the row's patch (a patch that makes the config invalid is a problem, another one is not)")
    with tempfile.TemporaryDirectory() as td2:
        pp2 = os.path.join(td2, "p.json")
        write_plan([good], pp2)
        msgs2 = []
        rep_ok = {"problems": [], "warnings": [], "to_run": 1, "n": 1, "jobs": [{"est_mb": 14964}]}
        rc_ok = _cmd_check_plan_impl(pp2, msgs2.append, checker=lambda rows: rep_ok)
        rc_bad = _cmd_check_plan_impl(pp2, msgs2.append, checker=lambda rows: dict(rep_ok, problems=["P1"]))
        check(rc_ok == 0 and rc_bad == 1 and any("PROBLEM P1" in m for m in msgs2) and any("14964: 1" in m for m in msgs2), "--check-plan exits 1 on a problem, 0 on a clean plan, and prints the problems and the memory prices")
    dup = check_plan([good, good], **dict(kw, make_jobs=lambda rows: [{"key": "same", "sym": "AUDCAD", "d0": "a", "d1": "b", "est_mb": 1}, {"key": "same", "sym": "AUDCAD", "d0": "a", "d1": "b", "est_mb": 1}]))["problems"]
    check(len(dup) == 1 and "duplicate job keys" in dup[0], "duplicate keys are a problem: %s" % dup)
    nt = check_plan([good], **dict(kw, manifest={"files": {"a.parquet": {"verified": False}}}))["problems"]
    check(len(nt) == 1 and "not verified" in nt[0], "tapes that the manifest does not hold verified are a problem: %s" % nt)
    check("cannot be resolved" in check_plan([good], **dict(kw, files_of=lambda j: (_ for _ in ()).throw(FileNotFoundError("no tape"))))["problems"][0], "a cell whose tape cannot be resolved is a problem, not a crash")
    wr = check_plan([row("AUDCAD", "early", "w16_aaaaaaaa", {"a": 1}, False, "s1b", "s1b", parent="f_aaaaaaaa", champion="CAT/abcd1234")], **dict(kw, exists=lambda p: False))["warnings"]
    check(len(wr) == 2 and "local reference document missing" in wr[0] and "1 local reference documents missing" in wr[1], "a missing local reference document is a warning with its count: %s" % wr)
    check(local_ref_of(good) is None and local_ref_of(dict(good, kind="s1b", parent="f_x")).endswith("AUDCAD_f_x_2010-05-20_2014-12-01.json.gz") and local_ref_of(dict(good, kind="s1d", arm="st160")).replace("\\", "/").endswith("t514/AUDCAD_noop_2010-05-20_2014-12-01.json.gz"),
          "local references: none for S1a / S1c, the f_ parent in pool for S1b, the t514 noop for S1d")
    import t514_lever_tournament as K
    calls = []
    o1, o2 = T14.card_of, K.champion_card_config
    st1 = lambda c, r: calls.append(("card", c, r)) or {"doc": 1}                      # noqa: E731
    st2 = lambda s: calls.append(("cfg", s)) or {"x": 1, "sym": s}                      # noqa: E731
    T14.card_of, K.champion_card_config = st1, st2
    try:
        with cached_cards():
            a1, b1 = T14.card_of("C", "abcd1234ffff"), T14.card_of("C", "abcd1234")
            T14.card_of("C", "ffff0000")
            c1 = K.champion_card_config("AAAAAA")
            c1["x"] = 2
            e1 = K.champion_card_config("AAAAAA")
            g1 = K.champion_card_config("BBBBBB")
            inside = T14.card_of is not st1 and K.champion_card_config is not st2
        check(len(calls) == 4 and a1 is b1 and e1 == {"x": 1, "sym": "AAAAAA"} and g1["sym"] == "BBBBBB" and inside, "cached_cards: a card is read once per (catalog, run id 8) and a config once per pair, the config comes back as a copy: %s" % calls)
        check(T14.card_of is st1 and K.champion_card_config is st2, "cached_cards restores the originals on exit")
    finally:
        T14.card_of, K.champion_card_config = o1, o2


class _FakeFarm:
    """A farm that answers from a script: poll outputs in order (the last one repeats), a MemAvailable line for the fleet question."""
    root = "/r"

    def __init__(self, polls, mem="MemAvailable:  187821056 kB", boom=0):
        self.polls, self.mem, self.calls, self.boom = list(polls), mem, [], boom

    def run(self, script, timeout=0):
        self.calls.append(script)
        if "MemAvailable" in script:
            return 0, self.mem
        if self.boom > 0:
            self.boom -= 1
            raise OSError("ssh: connection reset")
        return 0, (self.polls.pop(0) if len(self.polls) > 1 else self.polls[0])


def _poll(done=(), failed=(), tm="t1", running=1, pending=0):
    lines = ["%s.meta.json" % k for k in done] + ["%s.failed.json" % k for k in failed]
    lines.append(json.dumps({"time": tm, "running": dict(("r%d" % i, {}) for i in range(running)), "pending": pending, "avail_mb": 100000}))
    return "\n".join(lines) + "\n"


def _t_launch(check, near) -> None:
    rows = [row("AUDCAD", "mid", "a", {"x": 1}, False, "s1a", "s1a", stage=1), row("AUDCAD", "early", "b", {"x": 1}, False, "s1a", "s1a", stage=1), row("EURCAD", "early", "c", {"x": 1}, False, "s1c", "s1c", stage=2),
            row("EURCAD", "mid", "d", {"x": 1}, False, "s1c", "s1c"), row("USDJPY", "early", "e", {"x": 1}, False, "s1c", "s1c", stage=2)]
    g = split_groups(rows)
    check([(s, e, [r["arm"] for r in rs]) for s, e, rs in g] == [(1, "early", ["b"]), (1, "mid", ["a", "d"]), (2, "early", ["c", "e"])], "groups: stage ascending, the early era (10 workers) before the mid era (5), a row without a stage is stage 1: %s" % [(s, e) for s, e, _r in g])
    check([(s, e) for s, e, _r in split_groups(rows, stage=2)] == [(2, "early")] and [(s, e) for s, e, _r in split_groups(rows, era="mid")] == [(1, "mid")] and split_groups(rows, stage=3) == [], "groups: --stage and --era filter")
    names, state = parse_poll("junk\nk1.meta.json\nk2.failed.json\nk3.result.pkl.gz\n" + json.dumps({"time": "T", "running": {}, "pending": 3}) + "\n{not json \"running\"\n")
    check(names == {"k1.meta.json", "k2.failed.json"} and state == {"time": "T", "running": {}, "pending": 3}, "parse_poll keeps meta and failure names and the scheduler state, nothing else")
    n2, s2 = parse_poll(json.dumps({"other": 1}) + chr(10) + json.dumps({"time": "T2", "running": {"a": {}}}) + chr(10))
    check(s2 == {"time": "T2", "running": {"a": {}}} and n2 == set(), "parse_poll: the scheduler state is the line that has a 'running' key, whatever else it holds")
    check(parse_poll("")[1] is None and "sched_state.json" in poll_script("/r") and "\r" not in poll_script("/r") and "/r/out" in poll_script("/r"), "the poll script reads the out directory and the state file")
    chunks, sleeps = [], []

    def coll(ks, pr):
        chunks.append(sorted(ks))
        if "k3" in ks:
            pr["k3"] = "sha mismatch"
    farm = _FakeFarm([_poll(tm="t1"), _poll(done=["k0", "k1"], tm="t2"), _poll(done=["k0", "k1", "k2", "k3", "k4"], failed=["k5"], tm="t3")])
    res = drive(farm, ["k0", "k1", "k2", "k3", "k4", "k5"], coll, poll_s=1, chunk=2, sleep=sleeps.append, out=lambda m: None)
    check(chunks == [["k0", "k1"], ["k2", "k3"], ["k4"]], "drive: finished jobs are collected in chunks of the given size, never all at once: %s" % chunks)
    check(res["got"] == {"k0", "k1", "k2", "k4"} and res["bad"] == {"k3": "sha mismatch"} and res["failed"] == {"k5"} and res["unfinished"] == [] and len(sleeps) == 1, "drive: collected, bad (named), failed on the farm; nothing unfinished; one sleep: %s %s" % (res, sleeps))
    chunks2, polls2 = [], []
    farm = _FakeFarm([_poll(done=["a"], tm="t1")])
    res = drive(farm, ["a", "b"], lambda ks, pr: (chunks2.append(sorted(ks)), polls2.append(len(farm.calls))), poll_s=1, chunk=5, sleep=lambda s: None, out=lambda m: None, limit_s=12, clock=iter(range(0, 1000)).__next__)
    check(chunks2 == [["a"]] and polls2 == [4] and res["got"] == {"a"} and res["unfinished"] == ["b"], "drive: a partial batch is collected once the scheduler state has stopped changing for two polls; the job that never finishes is reported unfinished: %s %s" % (chunks2, res))
    import itertools
    rest = []
    farm = _FakeFarm([_poll(tm="t1", running=0, pending=1)])
    clk = itertools.count(0, 100)
    res = drive(farm, ["k0"], lambda ks, pr: None, restart_fn=lambda w: rest.append((len(farm.calls), w)), poll_s=1, chunk=12, sleep=lambda s: None, out=lambda m: None, limit_s=450, clock=lambda: next(clk))
    check(rest == [(4, ["k0"])] and res["unfinished"] == ["k0"], "drive: a scheduler state that does not change for three polls while a job waits is restarted once (and the job is reported unfinished when the limit comes): %s" % rest)
    sl = []
    fb = _FakeFarm([_poll(done=["k0"])], boom=2)
    rb = drive(fb, ["k0"], lambda ks, pr: None, poll_s=7, chunk=12, sleep=sl.append, out=lambda m: None)
    check(rb["got"] == {"k0"} and sl == [7, 7] and len(fb.calls) == 3, "drive: a poll that fails on a dropped connection is asked again after the pause, twice here, and the run goes on: %s %s" % (rb, sl))
    fd = _FakeFarm([_poll(done=["k0"])], boom=99)
    rd = drive(fd, ["k0"], lambda ks, pr: None, poll_s=1, chunk=12, sleep=lambda s: None, out=lambda m: None)
    check(rd["unfinished"] == ["k0"] and len(fd.calls) == 10 and MAX_POLL_FAILS == 10, "drive: ten polls in a row that fail end the wait with the job unfinished, not a crash: %d calls" % len(fd.calls))
    cc = []

    def flaky(ks, pr):
        cc.append(sorted(ks))
        if len(cc) == 1:
            raise OSError("tar: connection reset")
    sl2 = []
    rf = drive(_FakeFarm([_poll(done=["k0", "k1"])]), ["k0", "k1"], flaky, poll_s=5, chunk=12, sleep=sl2.append, out=lambda m: None)
    check(rf["got"] == {"k0", "k1"} and cc == [["k0", "k1"], ["k0", "k1"]] and sl2 == [5], "drive: a collection that fails stays outstanding, is asked again after one pause and then succeeds: %s %s" % (cc, sl2))
    rest2 = []
    clk2 = itertools.count(0, 100)
    drive(_FakeFarm([_poll(tm="t1", running=0, pending=1)]), ["k0"], lambda ks, pr: None, restart_fn=rest2.append, poll_s=1, chunk=12, sleep=lambda s: None, out=lambda m: None, limit_s=3000, clock=lambda: next(clk2))
    check(len(rest2) == 3, "drive: at most three restarts of a scheduler that does not move: %d" % len(rest2))
    farm = _FakeFarm([_poll(done=["k0"])])
    drive(farm, ["k0"], lambda ks, pr: None, poll_s=1, chunk=12, sleep=lambda s: None, out=lambda m: None)
    check(all("MemAvailable" not in c for c in farm.calls) and "cd /r/out" in farm.calls[0], "drive asks the farm for the out directory only")
    check(fleet_for("early", _FakeFarm([""])) == 10 and fleet_for("mid", _FakeFarm([""])) == 5 and fleet_for("early", None) == EARLY_FLEET and fleet_for("mid", None) == MID_FLEET, "fleet: 183 GB gives the caps (10 early, 5 mid), no farm gives the caps")
    check(fleet_for("early", _FakeFarm([""], mem="MemAvailable:  61440000 kB")) == 2 and fleet_for("mid", _FakeFarm([""], mem="MemAvailable:  30720000 kB")) == 1 and fleet_for("early", _FakeFarm([""], mem="MemAvailable:  1024 kB")) == 1
          and fleet_for("early", _FakeFarm([""], mem="garbage")) == 10, "fleet: less memory, fewer workers (60000 MB -> 2 early; 30000 MB -> 1 mid), at least 1; unreadable -> the cap")
    check(fleet_for("mid", _FakeFarm([""], mem="MemAvailable:  63488000 kB")) == 1 and fleet_for("early", _FakeFarm([""], mem="MemAvailable:  63488000 kB")) == 2, "fleet: at 62000 MB a mid worker (27369 MB) fits once and an early worker (14964 MB) twice")
    with tempfile.TemporaryDirectory() as td:
        pp = os.path.join(td, "plan.json")
        write_plan(rows, pp)
        check(len(file_sha(pp)) == 64 and load_plan(pp) == json.loads(json.dumps(rows)), "plan files round-trip and have a sha256")
        msgs, ran = [], []
        hooks = {"lint": lambda r: {"problems": []}, "make_jobs": lambda grp: [{"key": "k_" + r["arm"], "est_mb": 14964} for r in grp], "written": lambda j: False, "collector": lambda ks, pr: None, "verify": lambda j: True}
        farm = _FakeFarm([_poll(done=["k_b", "k_a", "k_d", "k_c", "k_e"])])
        rc = launch(pp, farm=farm, check_code=lambda: 1, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: ran.append((len(j), w)), hooks=hooks)
        check(rc == 2 and ran == [] and farm.calls == [] and any("REFUSED" in m and "check-code" in m for m in msgs) and any(file_sha(pp) in m for m in msgs), "launch: refuses when --check-code does not exit 0, ships nothing, and has printed the plan sha256: %s" % msgs)
        msgs.clear()
        rc = launch(pp, farm=farm, check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: ran.append((len(j), w)), hooks=dict(hooks, lint=lambda r: {"problems": ["row 3 is broken"]}))
        check(rc == 2 and ran == [] and any("REFUSED" in m and "row 3 is broken" in m for m in msgs), "launch: refuses on a lint problem")
        msgs.clear()
        rc = launch(pp, farm=farm, check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: ran.append((len(j), w)), hooks=hooks)
        check(rc == 0 and ran == [(1, 10), (2, 5), (2, 10)], "launch: a fleet of 10 for each early group and 5 for the mid group, the groups in stage order: %s" % ran)
        ran.clear()
        launch(pp, stage=2, farm=farm, check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: ran.append((len(j), w)), hooks=hooks)
        check(ran == [(2, 10)], "launch --stage 2 runs only stage 2")
        ran.clear()
        launch(pp, farm=farm, check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: ran.append((len(j), w)), hooks=dict(hooks, written=lambda j: True))
        check(ran == [], "launch: jobs with a farm document are not shipped again")
        msgs.clear()
        rcv = launch(pp, farm=_FakeFarm([_poll(done=["k_b", "k_a", "k_d", "k_c", "k_e"])]), check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: None, hooks=dict(hooks, verify=lambda j: j["key"] != "k_d"))
        check(rcv == 1 and any("1 collected jobs have no local farm document, first: k_d" in m for m in msgs), "launch: a collected job whose document is not on disk makes the exit code 1: %s" % [m for m in msgs if "no local" in m])
        msgs.clear()
        ran.clear()
        rcd = launch(pp, farm=farm, check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: ran.append((len(j), w)), hooks=hooks, dry=True)
        check(rcd == 0 and ran == [] and sum(1 for m in msgs if "DRY: would ship" in m) == 3 and not any("drive:" in m for m in msgs), "launch --dry: check-code, lint, groups and fleet are reported and nothing is shipped or collected: %s" % msgs)
        msgs.clear()
        farm4 = _FakeFarm([_poll(done=["k_b"]), _poll(done=["k_d", "k_a"]), _poll(done=["k_c", "k_e"])])
        rc4 = launch(pp, farm=farm4, check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: None, hooks=dict(hooks, collector=lambda ks, pr: pr.update(dict((k, "sha mismatch") for k in ks if k == "k_d"))))
        check(rc4 == 1 and any(m == "FAILED k_d (sha mismatch)" for m in msgs), "launch: a result that fails its sha256 is printed with its key and makes the exit code 1: %s" % [m for m in msgs if "FAILED" in m])
        msgs.clear()
        farm3 = _FakeFarm([_poll(done=["k_b"]), _poll(done=["k_d"], failed=["k_a"]), _poll(done=["k_c", "k_e"])])
        rc = launch(pp, farm=farm3, check_code=lambda: 0, out=msgs.append, sleep=lambda s: None, runner=lambda j, w: None, hooks=dict(hooks, verify=lambda j: j["key"] != "k_a"))
        check(not any("no local farm document" in m for m in msgs), "launch: a job that failed on the farm has no document and is not reported twice as a collected job without one: %s" % [m for m in msgs if "no local" in m])
        check(rc == 1 and any(m.startswith("FAILED k_a") for m in msgs) and any("1 failed" in m for m in msgs), "launch: a job that failed on the farm makes the exit code 1 and is printed: %s" % [m for m in msgs if "FAILED" in m or "failed" in m])
    check(COLLECT_CHUNK <= 20 and EARLY_FLEET == 10 and MID_FLEET == 5, "constants: results are collected in small chunks, fleets as T-614 priced them")


def _t_mini(check, near) -> None:
    mk = lambda sym, era, arm, kind, sub, static=False, **m: row(sym, era, arm, {"p": 1}, static, sub, kind, **m)               # noqa: E731
    plans = {"s1a": [mk("EURCAD", "early", "f_1", "s1a", "s1a", stratum="r1_band2"), mk("EURCAD", "early", "f_2", "s1a", "s1a", stratum="r1_band3"), mk("EURCAD", "early", "f_3", "s1a", "s1a", stratum="r1_band3"),
                     mk("GBPCHF", "early", "f_4", "s1a", "s1a", stratum="control")],
             "s1c": [mk("EURCAD", "early", "f_3", "s1c", "s1c", True), mk("EURCAD", "early", "f_2", "s1c", "s1c", True)],
             "s1b": [mk("AUDCAD", "early", "w16_a", "s1b", "s1b", arm_kind="w16"), mk("GBPCAD", "early", "w16t_b", "s1b", "s1b", arm_kind="w16t"), mk("USDCAD", "early", "md_c", "s1b", "s1b", arm_kind="md")],
             "s1d": [mk("GBPCHF", "early", "st160", "s1d", "s1d"), mk("GBPCHF", "mid", "st160", "s1d", "s1d")]}
    pk = pick_rows(plans)
    got = dict((t, r) for t, r, _w in pk)
    check([t for t, _r, _w in pk] == ["M1", "M2", "M3", "M4", "M5", "M6", "M7"], "the mini-run has seven jobs M1..M7")
    check(got["M1"]["arm"] == "f_2" and got["M2"]["arm"] == "f_4" and got["M3"]["arm"] == "w16_a" and got["M4"]["arm"] == "w16t_b" and got["M5"]["arm"] == "md_c" and got["M7"]["era"] == "mid", "the first row that matches each selector, in plan order")
    check(got["M6"]["kind"] == "s1c" and got["M6"]["arm"] == "f_2" and got["M6"]["static"] is True and got["M6"]["sym"] == got["M1"]["sym"] and got["M6"]["era"] == got["M1"]["era"], "M6 is the static twin of the candidate of M1")
    try:
        pick_rows(dict(plans, s1b=[r for r in plans["s1b"] if r["arm_kind"] != "md"]))
        check(False, "a plan without the md arm must stop the mini-run")
    except SystemExit as e:
        check("M5" in str(e), "the mini-run says which job it cannot find")
    levp = lambda s: {"chosen": ["champion", "w13_aaaaaaaa", "w13_bbbbbbbb"], "parent_of": {"w13_aaaaaaaa": "f_aaaaaaaa", "w13_bbbbbbbb": "f_bbbbbbbb"}}          # noqa: E731
    docs = {}

    def ldoc(path):
        docs[os.path.basename(path)] = 1
        return {"catalog": "CAT", "run_id": "abcd1234ffff", "arm": "noop" if "noop" in path else "f_aaaaaaaa", "config_patch": {"a": 1}, "static": False, "driver": "per_side"}
    pr = parity_rows(levp, ldoc, lambda s: ("CAT", "abcd1234"))
    check([t for t, _r, _w, _p in pr] == ["P1", "P2", "P3", "P4", "P5"] and [r["era"] for _t, r, _w, _p in pr] == ["early"] * 4 + ["mid"] and all(r["sub"] == "par" and r["kind"] == "par" and r["static"] is False and r["interleaved"] is False for _t, r, _w, _p in pr),
          "parity jobs: four early f_ parents and one mid noop, sub par")
    check([r["arm"] for _t, r, _w, _p in pr] == ["f_aaaaaaaa"] * 4 + ["noop"] and [os.path.basename(p) for _t, _r, _w, p in pr][0] == "EURCAD_f_aaaaaaaa_2010-05-20_2014-12-01.json.gz" and os.path.basename(pr[4][3]) == "GBPCHF_noop_2015-01-20_2022-05-01.json.gz",
          "parity jobs re-run exactly the local document: its arm and patch, the f_ parent of the first levp candidate / the t514 noop")
    check(os.path.basename(os.path.dirname(pr[4][3])) == "t514" and os.path.basename(os.path.dirname(pr[0][3])) == "pool", "parity jobs: the early document is read from pool, the mid noop from t514")
    try:
        parity_rows(levp, ldoc, lambda s: ("CAT", "ffff0000"))
        check(False, "a local document of another champion is not a parity triple")
    except SystemExit as e:
        check("champion of today" in str(e), "parity refuses a document made on another champion")
    pr2 = parity_rows(levp, lambda p: dict(ldoc(p), driver="interleaved", static=True), lambda s: ("CAT", "abcd1234"))
    check(pr2[0][1]["interleaved"] is True and pr2[0][1]["static"] is True, "the driver and the static flag come from the local document")
    a = [{"x": 1}, {"x": 2}, {"x": 3}]
    check(cycle_diff(a, a) == {"n_a": 3, "n_b": 3, "first": None, "n_differ": 0} and cycle_diff(a, [{"x": 1}, {"x": 9}, {"x": 3}]) == {"n_a": 3, "n_b": 3, "first": 1, "n_differ": 1}
          and cycle_diff(a, a[:2]) == {"n_a": 3, "n_b": 2, "first": 2, "n_differ": 1} and cycle_diff([{"x": 1.0}], [{"x": 1}])["n_differ"] == 1, "cycle_diff: positions that differ plus the length gap, the first index, canonical JSON (1.0 is not 1)")
    check(held_fields({"a": 62}, {"scaled": {"a": 62, "b": 50}}, {"a": 39, "b": 31}) == [("a", 39, 62, 62, 62 / 39.0), ("b", 31, 50, None, None)], "held_fields: parent, asked, document, ratio")
    day = 24.0
    cyc = lambda h: {"lifetime_hours": h, "x": h}                                                                                   # noqa: E731
    doc = {"config_patch": {"a": 62, "b": 1}, "static": False, "driver": "per_side", "seconds": 150.0, "cycles_raw": [cyc(10 * day), cyc(365 * day), cyc(364.9 * day)]}
    ref = {"cycles_raw": [cyc(10 * day), cyc(5 * day), cyc(364.9 * day)]}
    r = row("AUDCAD", "early", "w16_x", {"a": 62, "b": 1}, False, "s1b", "s1b", scaled={"a": 62})
    j = judge_job("M3", r, doc, {"wall_s": 170.0, "maxrss_mb": 10000.0}, ref, "its local f_ parent", parent_cfg={"a": 39})
    check(j["ok"] and j["n365"] == 1 and j["hang_free"] is False and j["diff"]["n_differ"] == 1 and j["wall_s"] == 170.0 and j["maxrss_mb"] == 10000.0 and any("HELD" in x for x in j["lines"]), "judge: a good arm job passes with its numbers: %s" % j["fail"])
    check(not judge_job("M3", r, None, None, ref, "x")["ok"] and "no farm document" in judge_job("M3", r, None, None, ref, "x")["fail"][0], "judge: no document fails")
    jb = judge_job("M3", r, dict(doc, config_patch={"a": 62, "b": 2}), None, ref, "x", parent_cfg={"a": 39})
    check(not jb["ok"] and any("config_patch differs" in f for f in jb["fail"]), "judge: a patch that differs from the asked one fails")
    jc = judge_job("M3", r, dict(doc, config_patch={"a": 61, "b": 1}), None, ref, "x", parent_cfg={"a": 39})
    check(any("asked 62, the document holds 61" in f for f in jc["fail"]) and any("NOT HELD" in x for x in jc["lines"]), "judge: a scaled field that is not the asked value is named")
    jd = judge_job("M3", r, dict(doc, cycles_raw=ref["cycles_raw"]), None, ref, "x", parent_cfg={"a": 39})
    check(not jd["ok"] and any("did not fire" in f for f in jd["fail"]) and jd["diff"]["n_differ"] == 0, "judge: cycles identical to the reference mean the changed path did not fire")
    je = judge_job("M3", r, dict(doc, static=True), None, ref, "x", parent_cfg={"a": 39})
    check(not je["ok"] and any("static / driver" in f for f in je["fail"]), "judge: the static flag and the driver of the document must be the asked ones")
    jf = judge_job("M3", r, doc, None, None, "x", parent_cfg={"a": 39})
    check(not jf["ok"] and any("reference document is not available" in f for f in jf["fail"]), "judge: no reference, no verdict")
    rp = row("EURCAD", "early", "f_a", {"p": 1}, False, "par", "par")
    dpar = dict(doc, config_patch={"p": 1})
    ident = {"identical": True, "n_cycles": (2, 2), "whole": {"local": "aa", "farm": "aa"}, "first_cycle": None}
    jp = judge_job("P1", rp, dpar, None, None, "", parity=ident)
    check(jp["ok"] and jp["identical"] is True and any("BIT-IDENTICAL" in x for x in jp["lines"]), "judge: a parity job that is bit-identical passes")
    jq = judge_job("P1", rp, dpar, None, None, "", parity=dict(ident, identical=False, first_cycle={"index": 7}))
    check(not jq["ok"] and jq["identical"] is False and any("first differing cycle 7" in f for f in jq["fail"]), "judge: a parity job that differs fails and names the first differing cycle")
    check(mini_exit(0, [{"ok": True}]) == 0 and mini_exit(1, [{"ok": True}]) == 1 and mini_exit(0, [{"ok": True}, {"ok": False}]) == 1, "mini exit: 0 only when the run ended well and every job passed")
    check(max_running(["wait: 0/12 done; running 1 (a 0s rss 0), pending 11", "wait: ...; running 4 (a, b, c, d), pending 8", "wait: running 3 (x)", "running 9 jobs total", "no number here"]) == 4 and max_running([]) == 0, "max_running reads the largest scheduler line")
    info = {"when": "19.10.2026 10:00", "md5": "abc", "tree": "b7af381928b9", "check_rc": 0, "plan_sha": "a/b", "why": {"M3": "S1b w16", "P1": "parity"}, "max_running": 4}
    ok2 = dict(j, tag="M3", kind="s1b")
    pj = dict(jp, tag="P1", kind="par", era="early")
    txt = render_mini([ok2, dict(jb, tag="M4", kind="s1b"), pj], info)
    ls = txt.split("\n")
    check(ls[1].startswith(PROV + ": written 19.10.2026 10:00 (by date)") and "PREDICTION" in txt and "M3 s1b" in txt and "PASS" in txt and "FAIL" in txt, "mini report: provenance line second, the prediction, a verdict per job")
    check("SUMMARY: 2 of 3 jobs PASS; failed: M4" in txt and "arm jobs with cycles different from the reference: 2 of 2" in txt and "parity jobs bit-identical to the local document: 1 of 1" in txt and "most jobs the scheduler showed running at once: 4" in txt, "mini report: the summary counts")
    check("peak memory per job (MB, ru_maxrss): M3" in txt and "wall time per job (s): M3" in txt.replace("farm wall time", "wall time"), "mini report: wall time and peak memory per job")
    check(len(MINI_SPEC) == 7 and len(PARITY_SPEC) == 5 and "PREDICTION" in MINI_PRED, "the mini-run is seven jobs and five parity jobs, with a prediction written in the script")


def _grp(sym, era, stratum, n, hf_count, n365_other=1, prefix=None, **kw):
    """n units of one stratum of a pair-era, `hf_count` of them hang-free, the others with `n365_other` baskets."""
    pre = prefix or ("%s_%s_%s" % (sym[:3], era[:1], stratum[:6]))
    return [_u(sym, era, "%s%d" % (pre, i), n365=0 if i < hf_count else n365_other, stratum=stratum, **kw) for i in range(n)]


def _r1(sym, era, hf_count, **kw):
    """24 R1 units, 8 per band, `hf_count` hang-free in all (the first ones, so band1 is the richest)."""
    out = []
    left = hf_count
    for b in BAND_LABELS:
        k = min(left, PER_BAND)
        out += _grp(sym, era, b, PER_BAND, k, **kw)
        left -= k
    return out


def _t_units(check, near) -> None:
    import calendar
    ab = (calendar.timegm((2010, 5, 20, 0, 0, 0)), calendar.timegm((2014, 12, 1, 0, 0, 0)))
    doc = dict(P0._synth_doc(), seconds=12.5, ticks=999, peak_memory_mb=77.0, driver="per_side", static=False)
    u = unit_from_doc(doc, "AAAAAA", "early", P0._SBASE, ab=ab, drift_check=False)
    check(u["n365"] == 3 and near(u["stuck"], 760.0) and near(u["closed"], 29.0) and u["n_cyc"] == 7 and near(u["S"], math.sqrt(30.0 * 40.0)) and u["ticks"] == 999 and u["seconds"] == 12.5 and u["driver"] == "per_side" and u["patch"] == {"grid_step_base_pips_buy": 30},
          "unit_from_doc: baskets, stuck days, closed profit and geometry of the synthetic document (hand-counted in the probe's test): %s" % {k: u[k] for k in ("n365", "stuck", "closed", "S")})
    check(u["blocks"] == {"2010H2": [1, 320.0], "2011H1": [1, 220.0]} and u["nolabel"] == [1, 220.0], "unit_from_doc: baskets by the half-year of their open date")
    real = T.yardsticks
    try:
        T.yardsticks = lambda d, c, s, e: {"n365": 3, "stuck": 760.0}
        check(unit_from_doc(doc, "AAAAAA", "early", P0._SBASE, ab=ab)["n365"] == 3, "the drift check passes when the reused instrument agrees")
        T.yardsticks = lambda d, c, s, e: {"n365": 2, "stuck": 760.0}
        try:
            unit_from_doc(doc, "AAAAAA", "early", P0._SBASE, ab=ab)
            check(False, "a drift in the number of baskets must be refused")
        except ValueError as e:
            check("definition drift" in str(e), "drift is named")
        T.yardsticks = lambda d, c, s, e: {"n365": 3, "stuck": 700.0}
        try:
            unit_from_doc(doc, "AAAAAA", "early", P0._SBASE, ab=ab)
            check(False, "a drift in the stuck days must be refused")
        except ValueError:
            pass
    finally:
        T.yardsticks = real
    with tempfile.TemporaryDirectory() as td:
        sub = os.path.join(td, "pool")
        os.makedirs(sub)
        path = os.path.join(sub, "AAAAAA_f_00000001_2010-05-20_2014-12-01.json.gz")
        with open(path, "wb") as f:
            f.write(b"x")
        cdir = os.path.join(td, "cache")
        reads, mons = [], []
        rd = lambda p: reads.append(p) or doc                                                          # noqa: E731
        unit_fn = lambda d, s, e, b: unit_from_doc(d, s, e, b, ab=ab, drift_check=False)                # noqa: E731
        mf = lambda d, e: mons.append(e) or {"income": 40.0, "floor": 100.0, "yearly": 0.1, "trades": 11}   # noqa: E731
        kw = dict(cache_dir=cdir, reader=rd, fp="fp1", money_fn=mf, unit_fn=unit_fn)
        a = load_unit(path, "AAAAAA", "early", P0._SBASE, False, **kw)
        b = load_unit(path, "AAAAAA", "early", P0._SBASE, False, **kw)
        check(len(reads) == 1 and a == b and a["n365"] == 3 and "income" not in a, "load_unit: the second call is served from the cache; no money unless asked")
        c = load_unit(path, "AAAAAA", "early", P0._SBASE, True, **kw)
        check(len(reads) == 2 and len(mons) == 1 and c["income"] == 40.0 and near(c["endmark"], 40.0 - 29.0) and c["trades"] == 11 and c["n365"] == 3, "load_unit: money is added when asked (end mark = income - closed profit) and kept")
        d = load_unit(path, "AAAAAA", "early", P0._SBASE, True, **kw)
        check(len(reads) == 2 and len(mons) == 1 and d == c, "load_unit: a unit with its money is served from the cache")
        st0 = os.stat(path)
        with open(path, "wb") as f:
            f.write(b"xy")
        os.utime(path, ns=(st0.st_atime_ns, st0.st_mtime_ns))
        load_unit(path, "AAAAAA", "early", P0._SBASE, False, **kw)
        check(len(reads) == 3, "load_unit: a document of another size (the same modification time) recomputes")
        load_unit(path, "AAAAAA", "early", P0._SBASE, False, **dict(kw, fp="fp2"))
        check(len(reads) == 4, "load_unit: a changed extractor fingerprint recomputes")
        load_unit(path, "AAAAAA", "early", dict(P0._SBASE, grid_step_base_pips_buy=11.0), False, **dict(kw, fp="fp2"))
        check(len(reads) == 5, "load_unit: a changed champion base recomputes")
        check(load_unit(os.path.join(sub, "nothing.json.gz"), "AAAAAA", "early", P0._SBASE, False, **kw) is None, "load_unit: a missing document is None")
        bad = lambda p: (_ for _ in ()).throw(EOFError("truncated"))                                    # noqa: E731
        with open(path, "wb") as f:
            f.write(b"xyz")
        check(load_unit(path, "AAAAAA", "early", P0._SBASE, False, **dict(kw, reader=bad)) is None, "load_unit: an unreadable document is None, not a crash")
        check(unit_cache_path("/a/b/pool/X.json.gz", "/c") == os.path.join("/c", "pool__X.json.gz.json"), "the cache file is named after the directory and the document")
    check(len(extractor_fp()) == 12, "extractor fingerprint")
    r = row("AUDCAD", "early", "f_x", {"a": 1}, True, "s1c", "s1c")
    check(farm_path(r).replace("\\", "/").endswith("/s1c/AUDCAD_f_x_2010-05-20_2014-12-01.farm.json.gz") and farm_path(dict(r, era="mid", static=False)).replace("\\", "/").endswith("/s1c/AUDCAD_f_x_2015-01-20_2022-05-01.farm.json.gz"),
          "farm_path: logs/t614_farm_pool/<sub>/<SYM>_<arm>_<window>.farm.json.gz")
    calls = []
    out, miss = units_of_rows([dict(r, stratum="control"), dict(r, sym="EURCAD")], lambda s: {"k": s}, False, loader=lambda p, s, e, b, m, c: (calls.append((s, b, m)) or ({"sym": s, "era": e, "n365": 1} if s == "AUDCAD" else None)), log=lambda m: None)
    check(len(out) == 1 and out[0]["kind"] == "s1c" and out[0]["name"] == "f_x" and out[0]["stratum"] == "control" and len(miss) == 1 and miss[0]["sym"] == "EURCAD" and calls[0] == ("AUDCAD", {"k": "AUDCAD"}, False), "units_of_rows: the row's metadata on the unit, a missing document listed")


def _t_stats(check, near) -> None:
    check(ge(1 - 0.8, 0.2) and le(0.1 + 0.2, 0.3) and not ge(0.19, 0.2) and not le(0.31, 0.3) and ge(0.2, 0.2) and le(0.3, 0.3), "ge / le: a threshold met to nine digits is met, a miss of 0.01 is a miss")
    ex = {"e1": 0, "e2": 3, "e3": 0, "e4": 0}
    obr = old_base_rates(entries=[{"sym": "A", "era": "early", "k": "e1"}, {"sym": "A", "era": "early", "k": "e2"}, {"sym": "A", "era": "mid", "k": "e3"}, {"sym": "B", "era": "early", "k": "e4"}], extras_fn=lambda e: {"n365": ex[e["k"]]})
    check(obr == {("A", "early"): (1, 2), ("A", "mid"): (1, 1), ("B", "early"): (1, 1)}, "old base rates: hang-free count and candidates by pair-era: %s" % obr)
    A = _grp("AAAAAA", "early", "control", 4, 1)
    check(share(A) == 0.25 and share([]) is None and hf(A[0]) and not hf(A[1]) and ratio_of(1, 4) == 0.25 and ratio_of(1, 0) is None and ratio_of(None, 4) is None, "hang-free share and safe ratios")
    g = _grp("AAAAAA", "early", "r1_band1", 6, 3) + _grp("BBBBBB", "early", "r1_band1", 6, 1)
    c = _grp("AAAAAA", "early", "control", 4, 2) + _grp("BBBBBB", "early", "control", 4, 1)
    check(near(lift_pooled(g, c), (4 / 12.0) / (3 / 8.0)) and near(lift_by_pair(g, c), 4.0 / (6 * 0.5 + 6 * 0.25)), "lift: pooled shares (4/12 over 3/8) and the pair-standardised form (4 over 6 x 0.5 + 6 x 0.25)")
    check(lift_pooled(g, _grp("AAAAAA", "early", "control", 4, 0)) is None and lift_by_pair(g, _grp("AAAAAA", "early", "control", 4, 0)) is None, "controls without a hang-free candidate: no lift (undefined, not infinite)")
    cm = ctrl_means(c + g)
    check(cm == {("AAAAAA", "early"): 0.5, ("BBBBBB", "early"): 0.75}, "control means: baskets per control candidate of the pair-era (the others are not controls): %s" % cm)
    check(near(rel_rate_group(g, cm), (3 * 1 + 5 * 1) / (6 * 0.5 + 6 * 0.75)) and zero_cells({("A", "early"): 0.0, ("B", "early"): 1.0, ("C", "mid"): 0.0}, "early") == ["A"], "relative rate: observed baskets over the count expected at the control mean; pairs with no control basket are listed")
    check(rel_rate_group([_u("ZZZZZZ", "early", "x", n365=2)], cm) is None, "a group whose pair-era has no control mean has nothing expected")
    pm = binom_pmf(12, 0.5)
    check(near(sum(pm), 1.0) and near(pm[0], 1 / 4096.0) and near(pm[6], 924 / 4096.0), "binomial pmf")
    check(not two_sided_inside(pm, 2) and two_sided_inside(pm, 3) and two_sided_inside(pm, 9) and not two_sided_inside(pm, 10) and not two_sided_inside(pm, 0) and not two_sided_inside(pm, 12), "central 95 percent band of Binomial(12, 0.5): 3..9 inside (P(X<=2) = 0.0193, P(X<=3) = 0.0730)")
    p01 = binom_pmf(12, 0.1)
    check(two_sided_inside(p01, 4) and not two_sided_inside(p01, 5) and two_sided_inside(p01, 0), "Binomial(12, 0.1): 4 is still inside (P(X>=4) = 0.0256), 5 is not")
    check(not monotone_down([None]) and not monotone_down([3, None]), "non-increasing: a series with a missing value is not monotone, even a series of one")
    check(monotone_down([3, 2, 2, 1]) and not monotone_down([3, 4, 1]) and not monotone_down([3, None, 1]) and monotone_down([1.0, 1.0, 1.0]), "non-increasing: equal steps allowed, a rise or a missing value fails")
    # the bootstrap: one shared resample per cell, replicates that average to the point value
    u1 = _u("AAAAAA", "early", "u1", n365=1, blocks={"2011H1": [1, 100.0]})
    u2 = _u("AAAAAA", "early", "u2")
    u3 = _u("BBBBBB", "early", "u3", n365=1, blocks={"2011H1": [1, 100.0]})
    bt = Boot("early", {"AAAAAA": [u1, u2], "BBBBBB": [u3]}, 400, 1, "cell")
    n1 = bt.sum("AAAAAA", [u1], "N365")
    check(n1.shape == (400,) and 0.8 < n1.mean() < 1.2 and bt.sum("AAAAAA", [u2], "HF").min() == 1.0 and bt.sum("AAAAAA", [], "N365").shape == (400,) and bt.sum("AAAAAA", [], "N365").sum() == 0,
          "bootstrap: the replicates of a candidate's baskets average to its count; a candidate without baskets is hang-free in every replicate; an empty group sums to zero")
    hf1 = bt.sum("AAAAAA", [u1], "HF")
    check(set(np.unique(hf1)) <= {0.0, 1.0} and 0.0 < hf1.mean() < 1.0 and np.array_equal((hf1 == 0), (n1 > 0)), "bootstrap: a candidate is hang-free in a replicate exactly when none of its baskets sits in a drawn half-year")
    bt2 = Boot("early", {"AAAAAA": [u1, u2], "BBBBBB": [u3]}, 400, 1, "cell")
    check(np.array_equal(bt.sum("AAAAAA", [u1], "N365"), bt2.sum("AAAAAA", [u1], "N365")), "bootstrap: the same seed gives the same replicates")
    cal = Boot("early", {"AAAAAA": [u1, u2], "BBBBBB": [u3]}, 400, 1, "calendar")
    check(cal.mult["AAAAAA"] is cal.mult["BBBBBB"] and np.array_equal(cal.sum("AAAAAA", [u1], "HF"), cal.sum("BBBBBB", [u3], "HF")), "calendar bootstrap: one draw of the half-years shared by all pairs (two pairs with a basket in the same half-year are hang-free together)")
    check(not np.array_equal(bt.sum("AAAAAA", [u1], "HF"), bt.sum("BBBBBB", [u3], "HF")), "cell bootstrap: pairs are resampled independently")
    v = ratio_vec(np.array([1.0, 2.0, 3.0]), np.array([2.0, 0.0, 6.0]))
    check(near(v[0], 0.5) and np.isnan(v[1]) and near(v[2], 0.5), "ratio_vec: nan where the denominator is not positive")
    lo_hi = [float(x) for x in re.findall(r"[0-9.]+", band(np.array([1.0, 2.0, 3.0, 4.0]), 2.5))[1:]]
    check(len(lo_hi) == 2 and lo_hi[0] < lo_hi[1], "band: the interval is printed low then high")
    check(band(np.array([1.0, 2.0, 3.0, 4.0]), 2.5).startswith("2.50 [") and "no valid replicate" in band(np.array([np.nan]), 2.5), "band: the point and its 95 percent interval")
    # paired tables
    arm_u = [_u("A", "early", "a1", n365=2, stuck=10.0, closed=6.0, income=7.0, floor=50.0, yearly=0.20, trades=90), _u("A", "early", "a2", n365=1, stuck=30.0, closed=0.0, income=-2.0, floor=40.0, yearly=0.12, trades=130),
             _u("A", "early", "a3", n365=0, stuck=0.0, closed=3.0, income=4.0, floor=45.0, yearly=0.05, trades=105), _u("A", "mid", "a4", n365=0, stuck=0.0, closed=2.0, income=3.0, floor=30.0, yearly=0.101, trades=100)]
    par_u = [_u("A", "early", "p1", n365=3, stuck=40.0, closed=4.0, income=6.0, floor=60.0, yearly=0.10, trades=100), _u("A", "early", "p2", n365=1, stuck=20.0, closed=1.0, income=2.0, floor=40.0, yearly=0.10, trades=100),
             _u("A", "early", "p3", n365=1, stuck=20.0, closed=1.0, income=2.0, floor=45.0, yearly=0.10, trades=100), _u("A", "mid", "p4", n365=0, stuck=0.0, closed=2.0, income=3.0, floor=30.0, yearly=0.100, trades=100)]
    ps = paired_stats(list(zip(arm_u, par_u)))
    check((ps["won"], ps["lost"], ps["tied"]) == (2, 1, 1) and ps["baskets"] == (5, 3) and ps["stuck"] == (80.0, 40.0) and near(ps["d_closed"], (6 - 4) + (0 - 1) + (3 - 1) + 0) and near(ps["d_end"], -1 - 3 + 0 + 0)
          and near(ps["floor_ratio"], 165 / 175.0) and ps["trades"] == (400, 425) and ps["n"] == 4,
          "paired_stats: won / lost / tied by the tie band (0.20 and 0.12 against 0.10 win, 0.05 loses, 0.101 against 0.100 ties), baskets and stuck days as (parent, arm), income only as a DIFFERENCE in closed profit (+3) and end mark (-4), floor ratio, trades (parent, arm): %s" % ps)
    nm = paired_stats([(_u("A", "early", "a", n365=1), _u("A", "early", "p", n365=2))])
    check(nm["won"] is None and nm["floor_ratio"] is None and nm["trades"] is None and nm["baskets"] == (2, 1), "paired_stats: without money cells only the cheap columns are given")
    pl = paired_lines("TITLE", list(zip(arm_u, par_u)))
    check(pl[0] == "TITLE" and any(x.strip().startswith("early") and "2/1/0" in x for x in pl) and any(x.strip().startswith("mid") and "0/0/1" in x for x in pl) and any(x.strip().startswith("both") and "2/1/1" in x and "400>425 (1.06)" in x for x in pl), "paired_lines: a row per era and one for both, with the w/l/t and the trades ratio: %s" % pl)
    check(any("(none)" in x for x in paired_lines("T", [(arm_u[0], par_u[0])])), "paired_lines: an empty window is said")
    pe = paired_lines("T", [(arm_u[3], par_u[3])])
    check(any(x.strip().startswith("mid") and "0/0/1" in x for x in pe) and any(x.strip().startswith("early") and "(none)" in x for x in pe), "paired_lines: the early window is the early one")


def _t_preds(check, near) -> None:
    def s1a(early_hf, mid_hf, early_ctl, mid_ctl):
        return _r1("AAAAAA", "early", early_hf) + _grp("AAAAAA", "early", "control", 12, early_ctl) + _r1("AAAAAA", "mid", mid_hf) + _grp("AAAAAA", "mid", "control", 12, mid_ctl)
    it = pred_lift(1, "t", s1a(9, 12, 3, 3), P1_LIFT, 0)
    check(it["hit"] is True and "early 1.50 mid 2.00" in it["value"], "(1) boundary: R1 share 9/24 over control share 3/12 is exactly 1.5 and counts (at least): %s" % it["value"])
    check(pred_lift(1, "t", s1a(9, 6, 3, 3), P1_LIFT, 0)["hit"] is False, "(1) fails when one era is under 1.5 (mid 0.25 / 0.25 = 1.0)")
    check(pred_lift(1, "t", s1a(8, 12, 3, 3), P1_LIFT, 0)["hit"] is False, "(1) fails just under the bar (8/24 over 3/12 = 1.33)")
    check(pred_lift(1, "t", s1a(9, 12, 0, 3), P1_LIFT, 0)["hit"] is None, "(1) is not scorable when the controls of an era have no hang-free candidate")
    ib = pred_lift(1, "t", s1a(9, 12, 3, 3), P1_LIFT, 40)
    check(ib["hit"] is True and any("95% blocks: cell " in a and "; calendar " in a for a in ib["alts"]), "(1) prints the block-bootstrap intervals of both kinds")
    check(pred_lift(4, "t", s1a(9, 12, 3, 3), P4_LIFT, 0)["hit"] is True and pred_lift(4, "t", s1a(9, 12, 3, 3), 1.6, 0)["hit"] is False, "(4) is the same measure with its own bar")

    def bands(early, mid, mean=10):
        """controls with `mean` baskets each; per band 8 units with the given total baskets (a tuple of three totals)."""
        out = []
        for era, tot in (("early", early), ("mid", mid)):
            out += [_u("AAAAAA", era, "c%d%s" % (i, era), n365=mean, stratum="control") for i in range(12)]
            for b, t in zip(BAND_LABELS, tot):
                q, rem = divmod(t, 8)
                out += [_u("AAAAAA", era, "%s%d%s" % (b, i, era), n365=q + (1 if i < rem else 0), stratum=b) for i in range(8)]
        return out
    it2 = pred2(bands((80, 76, 68), (80, 80, 80)), 0)
    check(it2["hit"] is True and "fall >= 15 percent early/mid True/False" in it2["value"], "(2) boundary: band3 at exactly 0.85 of band1 counts as a fall of 15 percent: %s" % it2["value"])
    check(pred2(bands((80, 76, 69), (80, 80, 80)), 0)["hit"] is False, "(2) fails when no era falls by 15 percent (0.8625)")
    check(pred2(bands((80, 88, 68), (80, 80, 80)), 0)["hit"] is False, "(2) fails when the rate rises between two bands")
    check(pred2(bands((80, 76, 68), (80, 80, 81)), 0)["hit"] is False, "(2) fails when the mid era is not non-increasing")
    check(pred2(bands((80, 76, 68), (80, 80, 80)), 30)["hit"] is True and any("band3/band1" in a for a in pred2(bands((80, 76, 68), (80, 80, 80)), 30)["alts"]), "(2) prints the bootstrap interval of band3 over band1")
    # (3) the control noise
    def ctl_units(inside_pairs):
        out = []
        for i, sym in enumerate(PAIRS):
            ok = i < inside_pairs
            out += _grp(sym, "early", "control", 12, 6 if ok else 12) + _grp(sym, "mid", "control", 12, 1)
        return out
    old = dict(((sym, era), (50, 100) if era == "early" else (10, 100)) for sym in PAIRS for era in ERAS)
    i3 = pred3(ctl_units(5), old)
    check(i3["hit"] is True and "5 of 7 pairs inside" in i3["value"] and sum(1 for a in i3["alts"] if "OUTSIDE" in a) == 2, "(3) 5 of 7 pairs inside the binomial noise is the bar: %s" % i3["value"])
    check(pred3(ctl_units(4), old)["hit"] is False and pred3(ctl_units(7), old)["hit"] is True, "(3) 4 of 7 fails, 7 of 7 holds")
    check(pred3([], old)["hit"] is None and pred3(ctl_units(7), {})["hit"] is None, "(3) without controls or old base rates is not scorable")
    half = _grp("AUDCAD", "early", "control", 12, 6)
    check(pred3(half, old)["hit"] is False and "0 of 0 pairs inside" in pred3(half, old)["value"], "(3) a pair with controls in one era only is not assessed")
    cn = control_noise(cells_of(_grp("AAAAAA", "early", "control", 12, 6) + _grp("AAAAAA", "mid", "control", 12, 5)), {("AAAAAA", "early"): (50, 100), ("AAAAAA", "mid"): (10, 100)})
    cn3 = control_noise(cells_of(_grp("AUDCAD", "early", "control", 12, 6) + _grp("AUDCAD", "mid", "control", 12, 1)), {("AUDCAD", "early"): (0, 0), ("AUDCAD", "mid"): (10, 100)})
    check(cn3 == {}, "(3) an old cell with no candidates cannot give a base rate: the pair is not assessed (and nothing divides by zero)")
    cn2 = control_noise(cells_of(_grp("AUDCAD", "early", "control", 12, 6) + _grp("AUDCAD", "mid", "control", 12, 1) + _grp("EURCAD", "early", "control", 12, 6) + _grp("EURCAD", "mid", "control", 12, 1)),
                        {("AUDCAD", "early"): (50, 100), ("AUDCAD", "mid"): (10, 100), ("EURCAD", "early"): (50, 100)})
    check(sorted(cn2) == ["AUDCAD"] and cn2["AUDCAD"]["inside"], "(3) a pair with an old cell missing is not assessed, the others are")
    check(cn["AAAAAA"]["cells"]["mid"][3] is False and cn["AAAAAA"]["cells"]["early"][3] is True, "(3) per pair-era: 5 hang-free of 12 at an old rate of 0.10 is outside its own binomial band")
    # (5)
    def sa(pairs_ge):
        a = [_u("AAAAAA", "early", "c%d" % i, n365=2) for i in range(10)]
        s = [_u("AAAAAA", "early", "c%d" % i, n365=(2 if i < 3 else 3 if i < pairs_ge else 1)) for i in range(10)]
        return a, s
    a, s = sa(6)
    i5 = pred5(a, s)
    check(i5["hit"] is True and "6 of 10 units (60.0 percent)" in i5["value"] and "strictly more baskets in 3 of 10" in i5["alts"][0], "(5) static at least as many baskets as adaptive in 6 of 10 units is more than half: %s" % i5["value"])
    a, s = sa(5)
    check(pred5(a, s)["hit"] is False and pred5([], [])["hit"] is None, "(5) exactly half is not more than half; no unit with both documents is not scorable")
    # (6) (7) (8)
    def b_arms(w_tot, t_tot, md_up, n=10, per=4):
        """n candidates, parents with 4 baskets each (sum 40) and closed profit 10; w16 has w_tot baskets in all, w16t t_tot, md has more baskets in md_up units."""
        parents, arms = {}, []
        for i in range(n):
            parents[("AAAAAA", "early", "f_%d" % i)] = _u("AAAAAA", "early", "f_%d" % i, n365=per, stuck=100.0, closed=10.0)
        for kind, tot in (("w16", w_tot), ("w16t", t_tot)):
            q, rem = divmod(tot, n)
            for i in range(n):
                arms.append(_u("AAAAAA", "early", "%s_%d" % (kind, i), n365=q + (1 if i < rem else 0), closed=9.0 if i < 6 else 11.0, parent="f_%d" % i, arm_kind=kind))
        for i in range(n):
            arms.append(_u("AAAAAA", "early", "md_%d" % i, n365=per + 1 if i < md_up else per, parent="f_%d" % i, arm_kind="md"))
        return arms, parents
    arms, par = b_arms(34, 36, 6)
    its, pw, pt, pm = pred67(arms, par, 0)
    check(its[0]["hit"] is True and "baskets 40 -> 34 (ratio 0.850" in its[0]["value"] and "6 of 10 units" in its[0]["value"], "(6) boundary: 34 baskets of 40 is exactly a fall of 15 percent and counts; closed profit down in 6 of 10 units is more than half: %s" % its[0]["value"])
    check(its[1]["hit"] is True and "reduction w16t 0.100, w16 0.150" in its[1]["value"] and "within 3 points (one axis): False" in its[1]["value"], "(7) w16t reduces less (0.10 against 0.15), not within 3 points: %s" % its[1]["value"])
    check(its[2]["hit"] is True and "6 of 10 units" in its[2]["value"] and len(pw) == len(pt) == len(pm) == 10, "(8) md has more baskets in 6 of 10 units")
    arms2, par2 = b_arms(35, 33, 5)
    its2, *_r = pred67(arms2, par2, 0)
    check(its2[0]["hit"] is False and its2[1]["hit"] is False and its2[2]["hit"] is False, "(6) 35 of 40 is a fall of 12.5 percent only; (7) w16t reducing MORE than w16 fails; (8) exactly half of the units is not more than half")
    arms3, par3 = b_arms(34, 33, 6)
    its3, *_r = pred67(arms3, par3, 0)
    check(its3[1]["hit"] is False and "within 3 points (one axis): True" in its3[1]["value"], "(7) w16t reducing a little more than w16 (0.175 against 0.15) fails and is flagged as within 3 points")
    arms8, par8 = b_arms(85, 82, 6, per=10)
    i8 = pred67(arms8, par8, 0)[0][1]
    check(i8["hit"] is False and "within 3 points (one axis): True" in i8["value"] and "reduction w16t 0.180, w16 0.150" in i8["value"], "(7) a difference of exactly 3 points is within 3 points: %s" % i8["value"])
    arms9 = [u for u in arms if not (u["arm_kind"] == "w16t" and u["parent"] == "f_9")]
    i9 = pred67(arms9, par, 0)[0][1]
    check("on the 9 common units" in i9["value"], "(7) is read on the candidates that have BOTH arms: %s" % i9["value"])
    arms4, par4 = b_arms(34, 36, 6)
    arms4 = [dict(u, closed=11.0) if u["arm_kind"] == "w16" else u for u in arms4]
    check(pred67(arms4, par4, 0)[0][0]["hit"] is False, "(6) needs the closed profit to fall in more than half of the units too")
    arms6 = [dict(u, closed=(9.0 if i < 5 else 11.0)) if u["arm_kind"] == "w16" else u for i, u in enumerate(arms)]
    check(pred67(arms6, par, 0)[0][0]["hit"] is False, "(6) closed profit down in exactly half of the units is not more than half")
    arms7, par7 = b_arms(34, 34, 6)
    i7 = pred67(arms7, par7, 0)[0][1]
    check(i7["hit"] is False and "within 3 points (one axis): True" in i7["value"], "(7) equal reductions are not a SMALLER reduction (and the corpus is one axis): %s" % i7["value"])
    its5, *_r = pred67(arms, {}, 0)
    check(all(i["hit"] is None for i in its5), "(6)-(8) without parents are not scorable")
    # (9) (11)
    def cells(stuck, trades):
        farm, local = [], {}
        for era in ERAS:
            for arm in ("noop", "st160", "st200"):
                farm.append(_u("AAAAAA", era, arm, stuck=stuck[arm] / 2.0, n365=1, trades=trades[arm] // 2, income=1.0, floor=1.0, yearly=0.1))
            local[("AAAAAA", era, "st130")] = _u("AAAAAA", era, "st130", stuck=stuck["st130"] / 2.0, n365=1, trades=trades["st130"] // 2, income=1.0, floor=1.0, yearly=0.1)
        return farm, local
    stuck = {"noop": 200.0, "st130": 180.0, "st160": 176.0, "st200": 160.0}
    trades = {"noop": 1000, "st130": 900, "st160": 800, "st200": 1000}
    it9, it11 = pred9_11(*cells(stuck, trades), 0)
    check(it9["hit"] is True and "st160 0.120" in it9["value"] and "st200 0.200" in it9["value"], "(9) boundary: st160 12 percent and st200 20 percent lower days beyond day 180 count: %s" % it9["value"])
    check(it11["hit"] is True and "st200 1.000" in it11["value"], "(11) boundary: a trades ratio of exactly 1.0 counts (at most 1.0): %s" % it11["value"])
    it9b, it11b = pred9_11(*cells(dict(stuck, st160=177.0), dict(trades, st200=1010)), 0)
    check(it9b["hit"] is False and it11b["hit"] is False, "(9) st160 at 11.5 percent fails; (11) a ratio of 1.01 fails")
    it9c, _x = pred9_11(*cells(dict(stuck, st160=150.0, st200=155.0), trades), 0)
    check(it9c["hit"] is False and "monotone False" in it9c["value"], "(9) needs the reductions to be monotone in the step (st160 150, st200 155 is not)")
    it9d, it11d = pred9_11([], {}, 0)
    check(it9d["hit"] is None and it11d["hit"] is None, "(9) and (11) without a complete cell are not scorable")
    f1, l1 = cells(dict(stuck, st160=174.0, st200=170.0), trades)
    check(pred9_11(f1, l1, 0)[0]["hit"] is False, "(9) st200 at 15 percent does not meet its own bar of 20 percent (st160 at 13 percent meets 12)")
    f0, l0 = cells(stuck, trades)
    check(pred9_11(f0, {}, 0)[0]["hit"] is None, "(9) needs the st130 document of the cell too")
    for u_ in f0:
        u_["trades"] = None
    for k in l0:
        l0[k]["trades"] = None
    check(pred9_11(f0, l0, 0)[1]["hit"] is None and pred9_11(f0, l0, 0)[0]["hit"] is True, "(11) without trades cells (--no-money) is not scorable while (9) still is")
    # (10)
    def ours(n_loss):
        out = {}
        for i, sym in enumerate(PAIRS):
            out[sym] = {"champion": {"yearly": 0.20}, "st200": {"yearly": 0.10 if i < n_loss else 0.30}}
        return out
    check(pred10(ours(4))["hit"] is True and pred10(ours(3))["hit"] is False and pred10(ours(7))["hit"] is True, "(10) st200 a loss (or tie) against the champion in 4 of 7 legs is the bar")
    o3 = ours(3)
    o3[PAIRS[3]]["st200"]["yearly"] = 0.2005
    check(pred10(o3)["hit"] is True, "(10) a tie counts with the losses (0.2005 against 0.20 is inside the tie band)")
    o0 = ours(7)
    del o0[PAIRS[0]]["st200"]
    check(pred10(o0)["hit"] is None and "NOT RUN" in pred10(o0)["value"] and pred10({})["hit"] is None, "(10) is NOT RUN while a leg has no st200 card on our tape")
    dl = decision_lines([item(1, "", False, ""), item(4, "", True, ""), item(9, "", True, ""), item(10, "", True, "")])
    check(dl[0].endswith("APPLIES") and dl[1].endswith("does not apply") and dl[3].endswith("APPLIES"), "decision rules: (1) fails -> stages 1b-2 cut; (9) and (10) both hold -> the dose lever")
    dl2 = decision_lines([item(1, "", True, ""), item(4, "", False, ""), item(9, "", None, ""), item(10, "", True, "")])
    check(dl2[0].endswith("does not apply (1 holds)") and dl2[1].endswith("APPLIES") and dl2[3].endswith("PENDING"), "decision rules: (1) holds and (4) fails -> an adaptive-route fact only; (9) not scorable -> pending")
    check(decision_lines([])[0].endswith("PENDING (1 not scorable)"), "decision rules: nothing scored is pending")
    dl3 = decision_lines([item(1, "", True, ""), item(4, "", None, ""), item(9, "", True, ""), item(10, "", False, "")])
    check(dl3[1].endswith("PENDING") and dl3[3].endswith("does not apply"), "decision rules: (4) not scorable leaves its rule pending; (9) true with (10) false does not give the dose lever")
    check(word(True) == "HIT" and word(False) == "MISS" and word(None) == "NOT SCORABLE" and tri_all([True, True]) is True and tri_all([True, None]) is None and tri_all([None, False]) is False, "words and three-valued all")
    lines = throughput_lines([r_ for r_ in [row("A", "early", "f_%d" % i, {"a": 1}, False, "s1a", "s1a") for i in range(3)]], meta_of=lambda r_: {"wall_s": 200.0, "seconds": 100.0 + 48.0 * (int(r_["arm"][-1])), "maxrss_mb": 9000.0 + int(r_["arm"][-1])})
    check("median 148 s" in lines[0] and "HIT" in lines[0] and "max 196 s" in lines[0], "throughput: median run time 148 s is inside 1.5 x the single-job reference (222 s): %s" % lines[0])
    lines2 = throughput_lines([row("A", "early", "f_%d" % i, {"a": 1}, False, "s1a", "s1a") for i in range(3)], meta_of=lambda r_: {"wall_s": 400.0, "seconds": 250.0 + int(r_["arm"][-1]), "maxrss_mb": 1.0})
    check("MISS" in lines2[0] and "no S1a early sidecar" in throughput_lines([], meta_of=lambda r_: None)[0], "throughput: a median over 222 s is a MISS; no sidecar is said")


def _t_score(check, near) -> None:
    """A whole synthetic score: every prediction scored and rendered, the tables present."""
    s1a = _r1("AUDCAD", "early", 9) + _grp("AUDCAD", "early", "control", 12, 3) + _r1("AUDCAD", "mid", 12) + _grp("AUDCAD", "mid", "control", 12, 3)
    s1c = [dict(u, kind="s1c") for u in s1a]
    arm = _u("AUDCAD", "early", "w16_f1", n365=1, closed=1.0, parent="f_1", arm_kind="w16", income=5.0, floor=40.0, yearly=0.2, trades=90)
    par = {("AUDCAD", "early", "f_1"): _u("AUDCAD", "early", "f_1", n365=3, closed=2.0, income=4.0, floor=50.0, yearly=0.1, trades=100)}
    d = {"plans": dict((k, []) for k in PLAN_KINDS), "missing": dict((k, 0) for k in PLAN_KINDS), "s1a": s1a, "s1c": s1c, "s1b": [arm], "s1d": [], "parents": par, "local": {},
         "old_rates": dict(((s, e), (10, 100)) for s in PAIRS for e in ERAS), "ours": {}}
    items = score_all(d, 0)
    check([i["id"] for i in items] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11], "score_all returns predictions (1)-(11) in order")
    check(items[0]["hit"] is True and items[3]["hit"] is True and items[8]["hit"] is None and items[9]["hit"] is None and items[10]["hit"] is None, "a prediction with no documents is NOT SCORABLE, not a MISS")
    txt = render_score(items, d, {"when": "19.10.2026 11:00", "flags": " --no-money", "md5": "abc", "plan_sha": "a/b/c/d", "n_boot": 0, "parity": "no farm noop yet", "tail": ["TAIL"]})
    ls = txt.split("\n")
    check(ls[0].startswith("T-613 STAGE 1") and ls[1].startswith(PROV + ": written 19.10.2026 11:00 (by date)") and "predict_1019s1" in ls[1] and "(1) HIT" in txt and "(9) NOT SCORABLE" in txt and "(11) NOT SCORABLE" in txt, "the score report: provenance, a word per prediction")
    check("SCORE: " in txt and "DECISION RULES of predict_1019s1:" in txt and "PAIRED: w16 against its f_ parent" in txt and "PAIRED: the static twin" in txt and txt.rstrip().endswith("TAIL"), "the score report: the score line, the decision rules, the paired tables, the tail")
    n_h = sum(1 for i in items if i["hit"] is True)
    n_m = sum(1 for i in items if i["hit"] is False)
    check(("SCORE: %d HIT, %d MISS, 0 incomplete, %d not scorable of 11 items" % (n_h, n_m, 11 - n_h - n_m)) in txt, "the score line counts HIT, MISS and the rest in that order: %s" % [x for x in ls if x.startswith("SCORE")])
    miss_d = dict(d, missing=dict(d["missing"], s1a=5))
    items_m = score_all(miss_d, 0)
    check(items_m[0].get("incomplete") and items_m[0]["alts"][0].startswith("INCOMPLETE: 5 documents missing; the reading so far would be HIT") and not items_m[3].get("incomplete") and items_m[4].get("incomplete") and items_m[5].get("incomplete") is None,
          "an item whose documents are not all there is INCOMPLETE and says what the reading so far would be (1, 2, 3, 5 read S1a; 4 reads S1c only): %s" % [i["id"] for i in items_m if i.get("incomplete")])
    txt_m = render_score(items_m, miss_d, {"when": "x", "flags": "", "md5": "abc", "plan_sha": "a", "n_boot": 0, "parity": "p", "tail": []})
    score_line = txt_m.split("SCORE: ")[1].split("\n")[0]
    check("(1) INCOMPLETE:" in txt_m and "(4) HIT:" in txt_m and "incomplete" in score_line, "the report prints INCOMPLETE as the word and counts it apart: %s" % score_line)
    n_hit_m = sum(1 for i in items_m if i["hit"] is True and not i.get("incomplete"))
    n_inc_m = sum(1 for i in items_m if i.get("incomplete"))
    check(("SCORE: %d HIT, " % n_hit_m) in txt_m and (", %d incomplete, " % n_inc_m) in txt_m and n_inc_m == 4, "the score line does not count an incomplete item as a HIT: %s" % score_line)
    items_c = score_all(dict(d, missing=dict(d["missing"], s1c=3)), 0)
    check([i["id"] for i in items_c if i.get("incomplete")] == [4, 5], "missing S1c documents make (4) and (5) incomplete and nothing else: %s" % [i["id"] for i in items_c if i.get("incomplete")])
    items_d = score_all(dict(d, missing=dict(d["missing"], s1d=2)), 0)
    check([i["id"] for i in items_d if i.get("incomplete")] == [9, 11], "missing S1d documents make (9) and (11) incomplete and nothing else: %s" % [i["id"] for i in items_d if i.get("incomplete")])
    items_b = score_all(dict(d, missing=dict(d["missing"], s1b=2)), 0)
    check([i["id"] for i in items_b if i.get("incomplete")] == [6, 7, 8], "missing S1b documents make (6), (7) and (8) incomplete")
    dl_m = decision_lines(items_m)
    check(dl_m[0].endswith("PENDING (1 not scorable)"), "the decision rules do not decide on an incomplete item")
    check("DOCUMENTS: s1a 72 read, 0 missing" in txt, "the report counts the documents it read: %s" % [x for x in ls if x.startswith("DOCUMENTS")])


def self_test() -> int:
    """The self-test starts no process: subprocess.run / Popen are replaced by a raiser for its whole duration, so no mutant of this script can reach ssh or an engine run (the class of memory nevod-mutants-run-the-real-thing)."""
    import subprocess
    real = (subprocess.run, subprocess.Popen)

    def _no_process(*_a, **_k):
        raise AssertionError("t613_stage1 self-test: a process start (ssh / engine) was attempted")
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
    for fn in (_t_draw, _t_arms, _t_plans, _t_lint, _t_launch, _t_mini, _t_units, _t_stats, _t_preds, _t_score):
        try:
            fn(check, near)
        except Exception as e:                                                   # noqa: BLE001 - a crashing section is a failed check with its name, the rest still run
            import traceback
            bad.append("section %s crashed: %s: %s | %s" % (fn.__name__, type(e).__name__, e, traceback.format_exc().strip().splitlines()[-3:]))
    glyphs = "".join(chr(g) for g in (0x2212, 0xD7, 0x2248, 0x2264, 0x2265, 0xB1))
    with io.open(os.path.abspath(__file__), encoding="utf-8") as fh:
        src = fh.read()
    check(not [ch for ch in src if ch in glyphs], "ASCII-only math: no typographic minus, multiplication sign, approx, le/ge or plus-minus in this script")
    phrase = "".join(chr(c) for c in (0x434, 0x43E, 0x445, 0x43E, 0x434)) + "/" + "".join(chr(c) for c in (0x43F, 0x43E, 0x43B))
    check(phrase not in src, "lint: the Russian income/floor phrase is nowhere")
    check("table:ok" in src.split("from __future__", 1)[0], "lint: the table:ok comment sits near the top")
    check(PROV == "".join(chr(c) for c in (0x41F, 0x420, 0x41E, 0x418, 0x421, 0x425, 0x41E, 0x416, 0x414, 0x415, 0x41D, 0x418, 0x415)), "the provenance word is the T-612 report's")
    check(SEED == 1019 and OLD_SEED == 1004 and Q_EDGES == (0.75, 0.85, 0.95) and N_CTRL == 12 and PER_BAND == 8 and PAIRS == ("AUDCAD", "EURCAD", "GBPCAD", "GBPCHF", "NZDCHF", "USDCAD", "USDJPY") and ERAS == ("early", "mid"),
          "the design constants are those of the brief")
    check(P1_LIFT == 1.5 and P2_FALL == 0.15 and P3_PAIRS == 5 and P4_LIFT == 1.3 and P6_DROP == 0.15 and P6_WIN == 0.5 and P7_POINTS == 0.03 and P9_ST160 == 0.12 and P9_ST200 == 0.20 and P10_LEGS == 4 and P11_RATIO == 1.0,
          "the thresholds of the scorer are the numbers of predict_1019s1")
    if bad:
        for m in bad:
            print("  - " + m)
        print("t613_stage1 self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t613_stage1: OK (%.1f s: the draw (dose edges, bands, controls apart from R1, collisions, stream doubling, refusal to overwrite another draw), the arm formulas against t514's own, the four plans, the lint, "
          "the launcher (groups, fleet, chunked collection, restart, refusals), the mini-run judge, units and their cache, the bootstrap, every prediction at its boundary, the tables and the report)" % (time.time() - t0))
    return 0



# ============================================================================== main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--draw", action="store_true")
    ap.add_argument("--syms", default=",".join(PAIRS))
    ap.add_argument("--plan", choices=("s1a", "s1b", "s1c", "s1d", "s1d_ours"))
    ap.add_argument("--write")
    ap.add_argument("--check-plan", metavar="PLAN")
    ap.add_argument("--mini", action="store_true")
    ap.add_argument("--dry", action="store_true", help="with --mini: the selection only; with --launch: check-code, lint, groups and fleet, nothing shipped")
    ap.add_argument("--launch", metavar="PLAN")
    ap.add_argument("--stage", type=int)
    ap.add_argument("--era", choices=ERAS)
    ap.add_argument("--progress", action="store_true")
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--no-money", action="store_true")
    ap.add_argument("--boot", type=int, default=BOOT_N)
    ap.add_argument("--ours-farm", metavar="LEG")
    a = ap.parse_args(argv)
    syms = tuple(s.strip().upper() for s in a.syms.split(",") if s.strip())
    if a.self_test:
        return self_test()
    if a.draw:
        return cmd_draw(syms)
    if a.plan:
        return cmd_plan(a.plan, a.write)
    if a.check_plan:
        return cmd_check_plan(a.check_plan)
    if a.mini:
        return cmd_mini(a.dry)
    if a.launch:
        return launch(a.launch, a.stage, a.era, dry=a.dry)
    if a.progress:
        return cmd_progress()
    if a.score:
        return cmd_score(a.no_money, a.write, a.boot)
    if a.ours_farm:
        return cmd_ours_farm(a.ours_farm.upper())
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
