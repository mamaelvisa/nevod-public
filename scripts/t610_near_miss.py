#!/usr/bin/env python3
"""T-610: THE NEAR-MISS STATISTIC OF HANGS - how often, inside a long-lived grid cycle (a HANG), the price comes close to the basket's take and leaves again, and what closing the 1-2 worst orders
at that moment would have cost against waiting.  Read off EXISTING run documents (the static twins of logs/t485_hist), no engine run, no tick file.

The operator's question (18.10.2026, verbatim): how often in a hang does the price approach the TP but not reach it and go away again, and is there a potential for a mechanism that closes 1-2 losing orders
at such a moment to close the stale grid.  The data scout's prototype (session scratchpad proto3.py) reproduced the first numbers on one document; this module is the instrument built from the DEFINITIONS, not a copy.

WHAT A DOCUMENT GIVES (static twins: schedule off, nominal step and take exact).  Per side the hour curves hour_epoch (the hour START), floating_close (at the last tick of the hour), margin_close (booked at the
ORDER OPEN prices, so constant while a basket stands); cycles_raw (direction, open/close time, FINAL level count, profit, close_reason).  Not stored: lots, prices, the intrahour best floating.  Hence a RECONSTRUCTION:

  * the config of a document = the champion card + the document's own config_patch (the patch inside the document is the truth, T-594 round 2); ladders (lots, steps, take by knee) from
    t599_side_split.lot_ladder / step_ladder and t594_tiers.effective_take_pips - exact only for static twins;
  * a hour-end sample belongs to a cycle iff open <= hour_start + 3600 < close (the hour that CONTAINS the close shows the successor basket: never used; the convention of t605_cross_gate.mask_range);
    hours with floating None (no ticks) and PLACEHOLDER rows (floating exactly 0.0 while the margin is held) are skipped, never read as zero (closed_hours.py, memory notes);
  * lots: mu_c = (largest margin of the cycle) / C[K], K = the recorded final level count, C = cumulative lots of the side ladder; L_i = margin_i / mu_c SNAPPED to the nearest C[k] when within 3 percent
    (the share snapped is reported; an unsnapped hour keeps the raw ratio and is kept out of the rescue ledger);
  * PV, account units per lot per pip, is the value IMPLIED by the document: the median of profit / (C[levels] x tau(levels)) over TP-closed cycles shorter than one day.  The July-2026 spec snapshot does NOT fit
    a 2010-2014 window (the quote-to-account conversion is fixed at the window start, scout V3).  The prototype used the buy side only because its take is constant; here the rule is "the sides whose take is
    constant over the ladder, else both sides", with tau >= 10 pips (a small take makes the ratio noisy) - the same number on the prototype document, a defined rule elsewhere;
  * b_i = floating_close_i / (L_i x PV) is the floating per lot in pips (distance to the break-even = -b_i); d_i = tau(k_i) - b_i is the DISTANCE TO THE TAKE in pips (0 at the take; slightly negative only at
    hour-ends labelled 00, the daily trade-closed window 23:55-00:05 in which the engine cannot close); D_i = running maximum of d over the cycle's live hour-ends (causal); the share of the way back is 1 - d/D.

DEFINITIONS (every number of the report).
  HANG(N)        life >= N days, life = close - open, or (last hour_epoch + 3600) - open for a cycle still open on the tape (CENSORED: the report counts them apart).
  hang phase     the live hour-ends of a cycle with age >= A days (A = 30 default, 90 sensitivity); an hour-end exactly A days after the open is IN the phase.
  APPROACH(beta) inside the hang phase a maximal run of live hour-ends that starts at the first one with d <= beta and ends at the first LATER one with d >= LEAVE x beta (departure; LEAVE = 2, 3 as sensitivity) or
                 at the cycle's end.  Two approaches need a departure between them (d between beta and LEAVE x beta keeps the same run).  Absolute beta in 5/10/20/30/50/100 pips; relative f in 5/10/20
                 percent of D (d <= f x D, leave at LEAVE x f x D).  MISS = the run ended by a departure; HIT = it ran into the TP close; CENSORED = it ran into the tape end of an open cycle; OTHER = the
                 cycle closed for a reason other than 'tp'.
  FAILED(7 d)    the cycle does not close within 7 days after the closest hour-end of the run: days from the closest hour-end to the close > 7 (closed cycle); an OPEN cycle is FAILED when the tape still ran
                 7 days or more past the closest hour-end without a close, else CENSORED (unknown).  Shares are failed / (failed + ok): censored events are left out of both and counted.
  rescue ledger  at the closest hour-end (k filled orders, lots l_j, adverse offsets o_1 = 0, o_j = sum of the nominal steps 2..j): obar = sum l_j o_j / L, u = b - obar, the order j closed now realises
                 PnL_j = PV x l_j x (u + o_j); the m worst (m = 1, 2) are the m lowest PnL_j; R_m = minus the sum of their PnL over those in loss; the remainder (k - m orders) has b' = (F - sum PnL_S) / (PV L') and
                 d'_m = tau(k - m) - b' (STATED: the take of the remainder is the tier take for k - m orders).  N = F_now - W is the price-plus-carry value of closing the WHOLE basket now against waiting
                 (the scout's ledger; N > 0 means closing was better), W = C[final levels] x PV x tau(final levels) + rate x (mean lots after) x PV x (calendar days to the close) for a cycle that later closes
                 at its take; for a cycle still open W is its end-mark floating (CENSORED, favours waiting).  rate = the symbol's swap points x point / pip per lot per calendar day, from
                 tick_cache/<SYM>/spec.json (positive = the side earns the swap).  N_m (MY ADDITION, labelled so) is the PARTIAL variant: when d'_m <= 0 the remainder closes at once and N_m = N; else only the m
                 orders are closed now and the remainder is assumed to close when the original did: N_m = sum over S of (PnL_now - PnL_at_close) - (their swap).  Price and carry ONLY: no spread or slippage of the
                 close, no income of the freed side, no floor, no effect on the chain after (T-343.4): a retrospective ledger, not a counterfactual.
  episode block  pair x window x half-year of the open date (t594_ceiling_paired.halfyear / block_ratio): the unit of independence.  Twins of one window share ONE price path, so the same episode sits in many
                 documents; counts are printed with the number of blocks beside them and the intervals are bootstrap over blocks.

CHANGES AGAINST THE SCOUT'S PROTOTYPE (each with its reason; the prototype document reproduces to the last digit, see --check-prototype).  (1) The pip value rule above: the prototype read the buy side only by an accident of
its loop (`len(pvs) < 20`).  (2) FAILED(7 d) of an OPEN cycle is decided only when the tape ran 7 days past the hour-end (the prototype called every wait under 7 days 'not failed', which scores a cycle that the end of the tape
simply cut off as a success); the shares are failed / (failed + ok), the censored are counted apart.  (3) A VALIDITY GATE refuses a document whose reconstruction does not hold (a pip value from fewer than 20 short TP cycles or a
loose one, fewer than 95 percent of the live hours snapped, more than 0.1 percent of them above the take outside the trade-closed hour) instead of printing numbers from it; refused documents are listed with their reasons.  (4) An
event whose closest hour is an unsnapped lot reading keeps its place in the counts and has no ledger.  (5) N_1 / N_2, the partial variants, are new.  (6) Every count carries the number of episode blocks it comes from and the
shares carry a bootstrap interval over blocks.  (7) The H1 pass.

THE HOUR-END BIAS.  A basket can touch a band and leave inside one hour, so every tight-band count read at hour ends is a LOWER BOUND.  `--h1` removes it with the H1 bid bars (High/Low of the hour) after a one-line
alignment check (the bar High of the hour of every buy TP close must reach the TP price).  Where the check cannot be made the result says UNVERIFIED.

    python -X utf8 scripts/t610_near_miss.py --self-test
    python -X utf8 scripts/t610_near_miss.py --check-prototype                      # the identity on EURCAD f_13b857df early (skipped with a note when the document is absent)
    python -X utf8 scripts/t610_near_miss.py --run --syms EURCAD,USDJPY,GBPCHF --eras early,mid --classes fresh --write docs/reports/T610_near_miss.txt
    python -X utf8 scripts/t610_near_miss.py --status --syms EURCAD,USDJPY
    python -X utf8 scripts/t610_near_miss.py --run --h1 --syms EURCAD --eras early --write PATH   # + the H1-bar check and the exact approach counts (bars only, no tick file)

Read before a full pass.  The static directory holds f_<hex> documents only for EURCAD and USDJPY (24 candidates a window); GBPCHF has only the ceiling arms p06..p15, so `--classes fresh,ceiling` is what brings GBPCHF in (the p15_<hex>
re-runs of a candidate whose f_<hex> parent is in the selection are skipped as the same candidate again; `--keep-p15-dups` keeps them).  The roll_static documents (the champions' twins, era 'roll': their overlapping windows
share one block key) are a class of their own (`--classes roll`): run them as a separate report, the report scores the predictions over everything it was given.  `--n-per 8` keeps the first 8 fresh candidates of a pair in the order of
logs/t509/fresh_<SYM>.json (the project's frame of the other twin programmes), the default takes every f_ document found.  One document takes 1-2 s and 150-200 MB (+1 s for the H1 pass); a full pass is minutes on one core; per-document results are cached in
logs/t610 under a key that includes the md5 of this script, so any edit of the script recomputes everything.  The positive-carry side of prediction (6) is read from the spec: USDJPY buy and GBPCHF buy earn the swap.
"""
# table:ok - this report is DESCRIPTIVE: counts of approaches with their episode blocks, a retrospective close-now-versus-wait ledger per event and the scorer of predict_1018nearmiss; it is not a paired lever verdict table
from __future__ import annotations

import argparse
import calendar
import gzip
import hashlib
import io
import json
import math
import os
import re
import statistics
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SCHEMA = 4
SIDES = ("buy", "sell")
SIDE_KEY = {"buy": "long", "sell": "short"}
STATIC_DIR = os.path.join(ROOT, "logs", "t485_hist", "static")
ROLL_DIR = os.path.join(ROOT, "logs", "t485_hist", "roll_static")
CACHE_DIR = os.path.join(ROOT, "logs", "t610")
SPEC_PATH = os.path.join(ROOT, "tick_cache", "%s", "spec.json")
FRESH_PATH = os.path.join(ROOT, "logs", "t509", "fresh_%s.json")
PROTO_DOC = os.path.join(STATIC_DIR, "EURCAD_f_13b857df_2010-05-20_2014-12-01.json.gz")
ERA_WINDOW = {"early": "2010-05-20_2014-12-01", "mid": "2015-01-20_2022-05-01"}
WINDOW_ERA = dict((v, k) for k, v in ERA_WINDOW.items())
CLASSES = ("fresh", "ceiling", "roll")

HANG_AGES = (30, 90)                       # the hang phase starts at this age in days (30 default, 90 sensitivity)
ABS_BANDS = (5, 10, 20, 30, 50, 100)       # pips to the take
REL_FRACS = (0.05, 0.10, 0.20)             # shares of the largest distance so far
LEAVE_MULTS = (2, 3)                       # departure at LEAVE x the band (2 default, 3 sensitivity)
FAIL_DAYS = 7.0                            # FAILED(W): no close within W days after the closest hour-end
SNAP_TOL = 0.03                            # a lot ratio within this share of a ladder step is snapped
PV_MAX_LIFE_DAYS = 1.0                     # the pip value is read off TP cycles shorter than this
PV_MIN_TAU = 10.0                          # ... with a take of at least this many pips
PV_MIN_N = 20                              # ... and at least this many of them
PV_MAX_MAD = 0.10                          # validity: median absolute deviation of the implied pip values over their median
SNAP_MIN_SHARE = 0.95                      # validity: share of live hours snapped to the ladder
BREACH_TOL = 2.0                           # pips below the take that a live hour-end may sit (not at an hour-end labelled 00) before it counts as a breach
BREACH_MAX_SHARE = 0.001                   # validity: breaches over live hours
LE_THRESH = tuple(sorted(set(ABS_BANDS) | {200}))  # hours-in-band thresholds, pips: every band and 200
SHARE_LEVELS = (0.5, 0.8, 0.9, 0.95)       # share of the way back
HIST_LO, HIST_HI = -100, 6000              # the histogram of d (pips, 1-pip bins) is clipped to this range
NB_LO, NB_HI = -1000, 8000                 # ... and that of the distance to the break-even
CARRY_MIN_DAYS = 30.0                      # carry check: TP-closed cycles of at least this many days
CARRY_BAND = 0.10                          # ... reproduced within this share
RES_ROWS = ("buy", "sell")


# ----------------------------------------------------------------------------------------------------------------
# small pure helpers
# ----------------------------------------------------------------------------------------------------------------
def epoch_of(stamp):
    """Epoch seconds (float) of an ISO stamp 'YYYY-MM-DDTHH:MM:SS[.ffffff...]' read as the document's own clock (the hour_epoch grid uses the same basis); None for None."""
    if stamp is None:
        return None
    s = str(stamp)
    base = calendar.timegm((int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]), int(s[17:19]), 0, 0, 0))
    digits = "".join(ch for ch in (s[20:] if len(s) > 19 and s[19] == "." else "") if ch.isdigit())[:9]
    return float(base) + (int(digits) / float(10 ** len(digits)) if digits else 0.0)


def halfyear_of(stamp) -> tuple:
    """(year, 1 or 2): the half-year block of an ISO open time (the episode unit; t594_ceiling_paired.halfyear)."""
    import t594_ceiling_paired as CP
    return CP.halfyear(stamp)


def make_ladder(lots, steps, take) -> dict:
    """A side ladder from arrays: lots[j-1] = lot of knee j, steps[j-2] = pips to open knee j (j >= 2), take[k-1] = tau(k).  cum = cumulative lots, offs[j-1] = adverse pips of knee j from the first order."""
    lots = [float(x) for x in lots]
    if len(steps) != len(lots) - 1 or len(take) != len(lots):
        raise ValueError("ladder arrays disagree: %d lots, %d steps, %d takes" % (len(lots), len(steps), len(take)))
    cum, s = [], 0.0
    for x in lots:
        s += x
        cum.append(round(s, 9))
    offs, o = [0.0], 0.0
    for st in steps:
        o += float(st)
        offs.append(o)
    return {"lots": lots, "cum": cum, "offs": offs, "take": [float(x) for x in take]}


def ladder_of_cfg(cfg: dict, side: str) -> dict:
    """The ladder of one side of a config: lots as the engine rounds them (t599_side_split.lot_ladder), nominal steps (step_ladder), the tier take by knee count (t594_tiers.effective_take_pips)."""
    import t594_tiers as TI
    import t599_side_split as SS
    lots = [float(x) for x in SS.lot_ladder(cfg, side)]
    st = SS.step_ladder(cfg, side)
    return make_ladder(lots, [st[j] for j in range(2, len(lots) + 1)], [TI.effective_take_pips(cfg, side, k) for k in range(1, len(lots) + 1)])


def geom_fingerprint(geom: dict) -> str:
    return hashlib.md5(json.dumps(geom, sort_keys=True).encode("ascii")).hexdigest()[:12]


def carry_rates(spec: dict) -> dict:
    """{'buy': pips, 'sell': pips} earned per lot per calendar day by each side (negative = costs): the spec's swap points x point / pip.  Only swap_mode 1 (points) is understood; the pip is ten points on
    3- and 5-digit symbols.  A triple-swap day is not modelled: over a week it averages to one per calendar day."""
    if int(spec.get("swap_mode", 1)) != 1:
        raise ValueError("swap_mode %r is not 'in points'" % (spec.get("swap_mode"),))
    point, digits = float(spec["point"]), int(spec["digits"])
    pip = point * 10.0 if digits in (3, 5) else point
    return {"buy": float(spec["swap_long"]) * point / pip, "sell": float(spec["swap_short"]) * point / pip}


def snap_lots(lraw, cum, tol: float = SNAP_TOL):
    """(k, L, good, dev) per raw lot ratio: k = the 1-based ladder step nearest in ratio, dev = lraw / C[k] - 1, good = |dev| <= tol, L = C[k] when good else the raw value."""
    lraw = np.asarray(lraw, dtype=float)
    cum = np.asarray(cum, dtype=float)
    ratio = lraw[:, None] / cum[None, :]
    kk = np.argmin(np.abs(np.log(ratio)), axis=1)
    dev = ratio[np.arange(len(lraw)), kk] - 1.0
    good = np.abs(dev) <= tol
    return kk + 1, np.where(good, cum[kk], lraw), good, dev


def classify_outcome(closed: bool, days, remaining, window: float = FAIL_DAYS) -> str:
    """'failed' | 'ok' | 'censored': did the cycle close within `window` days of the closest hour-end?  A closed cycle is FAILED when it took MORE than the window; an open one when the tape still ran at least
    the window past the hour-end with no close; else the answer is not known."""
    if closed:
        return "failed" if days > window else "ok"
    return "failed" if remaining >= window else "censored"


# ----------------------------------------------------------------------------------------------------------------
# pip value, hour samples, lots
# ----------------------------------------------------------------------------------------------------------------
def parse_cycles(doc: dict, tape_end: float) -> list:
    """The cycles of a document: side, open / close epoch, closed flag (a close time is required), reason, final levels, profit, life in days (to the tape end when open), the open stamp."""
    out = []
    for i, c in enumerate(doc.get("cycles_raw") or []):
        o = epoch_of(c.get("open_time"))
        if o is None:
            continue
        closed = bool(c.get("closed")) and c.get("close_time") is not None
        cl = epoch_of(c["close_time"]) if closed else None
        out.append({"i": i, "side": "buy" if c.get("direction") == 1 else "sell", "o": o, "cl": cl, "closed": closed, "reason": c.get("close_reason"),
                    "levels": int(c.get("levels") or 0), "profit": c.get("profit"), "life": ((cl if closed else tape_end) - o) / 86400.0, "open_iso": str(c["open_time"])})
    return out


def implied_pv(cycles: list, geom: dict, min_n: int = PV_MIN_N, max_life_days: float = PV_MAX_LIFE_DAYS, min_tau: float = PV_MIN_TAU) -> dict:
    """The pip value the DOCUMENT implies: median of profit / (C[levels] x tau(levels)) over TP-closed cycles shorter than `max_life_days` with tau >= `min_tau`.  Sides whose take is constant over the
    whole ladder are preferred (their ratio does not depend on how deep the tiers went); when they give fewer than `min_n` cycles, or no side has a constant take, both sides are used.
    {'value', 'n', 'mad_rel', 'method', 'all_value', 'all_n'}; 'value' is None when fewer than `min_n` cycles qualify."""
    const = [s for s in SIDES if len(set(geom[s]["take"])) == 1]

    def collect(sides):
        r = []
        for c in cycles:
            if c["side"] not in sides or not c["closed"] or c["reason"] != "tp" or not c["life"] < max_life_days or c["levels"] < 1 or c["profit"] is None:
                continue
            lad = geom[c["side"]]
            k = min(c["levels"], len(lad["cum"]))
            tau = lad["take"][k - 1]
            if tau < min_tau:
                continue
            r.append(float(c["profit"]) / (lad["cum"][k - 1] * tau))
        return r
    both = collect(SIDES)
    pick = collect(const) if const else []
    method = "side(s) with a constant take: " + "+".join(const)
    if len(pick) < min_n:
        pick, method = both, "both sides"
    out = {"value": None, "n": len(pick), "mad_rel": None, "method": method, "all_value": statistics.median(both) if both else None, "all_n": len(both)}
    if len(pick) >= min_n:
        med = statistics.median(pick)
        out["value"] = med
        out["mad_rel"] = statistics.median([abs(x - med) for x in pick]) / abs(med) if med else None
    return out


def side_arrays(sd: dict, n: int) -> dict:
    """Float arrays of one side's curves over n hours: 'fl' floating_close (nan = no tick), 'mgc' margin with no-tick hours carried (0 before the first value), 'ok' = a live reading: floating present,
    not a PLACEHOLDER (exactly 0.0 while the margin is held), and a margin held."""
    def col(name):
        v = sd.get(name) or []
        a = np.full(n, np.nan)
        m = min(n, len(v))
        if m:
            a[:m] = [np.nan if x is None else x for x in v[:m]]
        return a
    fl, mg = col("floating_close"), col("margin_close")
    pos = np.where(~np.isnan(mg), np.arange(n), -1)
    pos = np.maximum.accumulate(pos) if n else pos
    mgc = np.where(pos >= 0, mg[np.maximum(pos, 0)], 0.0) if n else mg
    placeholder = (fl == 0.0) & (np.nan_to_num(mg) > 0)
    ok = ~np.isnan(fl) & ~placeholder & (mgc > 0)
    return {"fl": fl, "mgc": mgc, "ok": ok}


def cycle_series(arr: dict, eps, ladder: dict, pv: float, o: float, cl, levels: int, tol: float = SNAP_TOL):
    """The live hour-end samples of one cycle, or None.  Sample j belongs iff open <= hour_start_j + 3600 < close (the hour of the close is the successor's).  Lots by the per-cycle calibration
    (mu = largest margin / C[K]); returns arrays t (hour-end epoch), idx, fl, L, k, good, b (floating per lot, pips), d (distance to the take), D (running maximum of d)."""
    n = len(eps)
    lo = int(np.searchsorted(eps, o - 3600, side="left"))
    hi = n if cl is None else int(np.searchsorted(eps, cl - 3600, side="left"))
    hi = max(lo, hi)
    if hi <= lo:
        return None
    seg = arr["mgc"][lo:hi]
    if not seg.max() > 0:
        return None
    cum = np.asarray(ladder["cum"], dtype=float)
    K = min(max(int(levels), 1), len(cum))
    mu = float(seg.max()) / cum[K - 1]
    idx = np.flatnonzero(arr["ok"][lo:hi]) + lo
    if idx.size == 0:
        return None
    k, L, good, _dev = snap_lots(arr["mgc"][idx] / mu, cum, tol)
    fl = arr["fl"][idx]
    b = fl / (L * pv)
    d = np.asarray(ladder["take"], dtype=float)[k - 1] - b
    return {"t": eps[idx].astype(float) + 3600.0, "idx": idx, "fl": fl, "L": L, "k": k, "good": good, "b": b, "d": d, "D": np.maximum.accumulate(d), "mu": mu}


# ----------------------------------------------------------------------------------------------------------------
# approaches
# ----------------------------------------------------------------------------------------------------------------
def abs_runs(d, first: int, beta: float, leave: float) -> list:
    """[(start, end or None, closest)]: maximal runs of samples (index >= first) that start at the first d <= beta and end at the first later d >= leave (end = that index; the departure sample is not part of the
    run); a run still going at the end of the series has end None.  `closest` = index of the smallest d of the run (the first one on a tie)."""
    runs, start, best = [], None, None
    for i in range(first, len(d)):
        v = d[i]
        if start is None:
            if v <= beta:
                start, best = i, i
        elif v >= leave:
            runs.append((start, i, best))
            start = None
        elif v < d[best]:
            best = i
    if start is not None:
        runs.append((start, None, best))
    return runs


def rel_runs(d, D, first: int, f: float, leave_f: float) -> list:
    """The same runs for the RELATIVE band: start at d <= f x D, leave at d >= leave_f x D, D = the running maximum of d so far (causal); samples with D <= 0 are skipped."""
    runs, start, best = [], None, None
    for i in range(first, len(d)):
        if not D[i] > 0:
            continue
        v = d[i]
        if start is None:
            if v <= f * D[i]:
                start, best = i, i
        elif v >= leave_f * D[i]:
            runs.append((start, i, best))
            start = None
        elif v < d[best]:
            best = i
    if start is not None:
        runs.append((start, None, best))
    return runs


def ekey(kind: str, band, mult: int) -> str:
    """The key of an event list: 'abs:20:2' (20 pips, leave at 2x) or 'rel:0.1:2'."""
    return "%s:%s:%d" % (kind, "%g" % band, mult)


# ----------------------------------------------------------------------------------------------------------------
# the rescue ledger
# ----------------------------------------------------------------------------------------------------------------
def rescue_ledger(k: int, b: float, ladder: dict, pv: float) -> dict:
    """The orders of a basket of k knees whose floating per lot is b pips: F = PV L b, the realised loss R_m of closing the m = 1, 2 worst orders (those with the lowest PnL_j = PV l_j (u + o_j),
    u = b - obar) and the distance d'_m of the remainder (k - m orders) to ITS take, tau(k - m).  None entries when the basket has no more than m orders."""
    lots, offs, take = ladder["lots"][:k], ladder["offs"][:k], ladder["take"]
    L = sum(lots)
    obar = sum(l * o for l, o in zip(lots, offs)) / L
    u = b - obar
    pnl = [pv * l * (u + o) for l, o in zip(lots, offs)]
    F = pv * L * b
    order = sorted(range(k), key=lambda j: (pnl[j], j))          # rank:ok - the orders of ONE basket ordered by their profit, arithmetic of the rescue; no candidate, config or leg is selected by it
    out = {"k": k, "L": L, "obar": obar, "F": F, "pnl": pnl, "order": order}
    for m in (1, 2):
        if k <= m:
            out["R%d" % m], out["dp%d" % m] = None, None
            continue
        S = order[:m]
        Lrem = L - sum(lots[j] for j in S)
        brem = (F - sum(pnl[j] for j in S)) / (pv * Lrem)
        out["R%d" % m] = -sum(pnl[j] for j in S if pnl[j] < 0)
        out["dp%d" % m] = take[k - m - 1] - brem
    return out


def close_vs_wait(led: dict, ladder: dict, pv: float, rate: float, w_price: float, b_end: float, k_end: int, days: float, mean_lots: float) -> dict:
    """N = F_now - W (whole basket closed now against waiting: W = w_price + the forward swap rate x mean lots x PV x days) and the PARTIAL variants N_1, N_2 (see the module docstring); b_end and k_end
    are the floating per lot and the knee count at the end of the wait (the take for a TP close, the end mark for an open cycle)."""
    F = led["F"]
    fwd = rate * mean_lots * pv * days
    N = F - (w_price + fwd)
    out = {"W_price": w_price, "fwd": fwd, "W": w_price + fwd, "N": N}
    lots, offs = ladder["lots"], ladder["offs"]
    kt = max(led["k"], int(k_end))
    Lt = sum(lots[:kt])
    obar_t = sum(l * o for l, o in zip(lots[:kt], offs[:kt])) / Lt
    ut = b_end - obar_t
    for m in (1, 2):
        dp = led["dp%d" % m]
        if dp is None:
            out["N%d" % m] = None
        elif dp <= 0:
            out["N%d" % m] = N
        else:
            S = led["order"][:m]
            dprice = sum(led["pnl"][j] - pv * lots[j] * (ut + offs[j]) for j in S)
            swap_s = rate * pv * sum(lots[j] for j in S) * days
            out["N%d" % m] = dprice - swap_s
    return out


def make_event(run: tuple, c: dict, ser: dict, ladder: dict, pv: float, rate: float, tape_end: float) -> dict:
    """One approach with its outcome and its ledger (at the closest hour-end)."""
    start, end, ib = run
    t_best = float(ser["t"][ib])
    d_arr = ser["d"]
    if end is not None:
        how = "miss"
    elif c["closed"]:
        how = "hit" if c["reason"] == "tp" else "other"
    else:
        how = "censored"
    days = (c["cl"] - t_best) / 86400.0 if c["closed"] else None
    rem = None if c["closed"] else (tape_end - t_best) / 86400.0
    ev = {"t": t_best, "n": int((end if end is not None else len(d_arr)) - start), "d": float(d_arr[ib]), "D": float(ser["D"][ib]), "k": int(ser["k"][ib]), "L": float(ser["L"][ib]),
          "b": float(ser["b"][ib]), "end": how, "days": days, "rem": rem, "f7": classify_outcome(c["closed"], days, rem),
          "dmax_after": float(d_arr[ib + 1:].max()) if ib + 1 < len(d_arr) else None, "led": None}
    if not bool(ser["good"][ib]):
        ev["unsnapped"] = True
        return ev
    led = rescue_ledger(int(ser["k"][ib]), float(ser["b"][ib]), ladder, pv)
    row = {"F": led["F"], "R1": led["R1"], "R2": led["R2"], "dp1": led["dp1"], "dp2": led["dp2"], "worst1": led["order"][0] + 1, "worst2": [j + 1 for j in led["order"][:2]],
           "short": pv * led["L"] * ev["d"], "obar": led["obar"], "N": None, "N1": None, "N2": None, "W": None, "fwd": None, "cens": not c["closed"]}
    later = ser["L"][ib + 1:]
    mean_lots = float(later.mean()) if later.size else led["L"]
    if c["closed"] and c["reason"] == "tp":
        kf = min(max(c["levels"], 1), len(ladder["cum"]))
        cw = close_vs_wait(led, ladder, pv, rate, ladder["cum"][kf - 1] * pv * ladder["take"][kf - 1], ladder["take"][kf - 1], kf, days, mean_lots)
    elif not c["closed"]:
        cw = close_vs_wait(led, ladder, pv, rate, float(ser["fl"][-1]), float(ser["b"][-1]), int(ser["k"][-1]), rem, mean_lots)
    else:
        cw = None
    if cw is not None:
        row.update({"N": cw["N"], "N1": cw["N1"], "N2": cw["N2"], "W": cw["W"], "fwd": cw["fwd"]})
    ev["led"] = row
    return ev


def _hist_add(hist: dict, values, lo: int, hi: int) -> None:
    if len(values) == 0:
        return
    bins = np.clip(np.floor(values).astype(np.int64), lo, hi)
    u, cnt = np.unique(bins, return_counts=True)
    for a, c in zip(u.tolist(), cnt.tolist()):
        hist[str(a)] = hist.get(str(a), 0) + c


def hang_row(c: dict, ser: dict, ladder: dict, pv: float, rate: float, tape_end: float, ages=HANG_AGES, abs_bands=ABS_BANDS, rel_fracs=REL_FRACS, mults=LEAVE_MULTS) -> tuple:
    """(row, d_hist, nb_hist): the hang-phase facts of one long cycle for every age: live hang hours, hours within each band, hours by share of the way back, and the event lists keyed by ekey()."""
    t, d, D = ser["t"], ser["d"], ser["D"]
    dl, Dl = d.tolist(), D.tolist()
    row = {"side": c["side"], "open_t": c["o"], "close_t": c["cl"], "life": c["life"], "closed": c["closed"], "reason": c["reason"], "levels": c["levels"], "hy": list(halfyear_of(c["open_iso"])),
           "n": int(len(t)), "A": {}}
    dh, nh = {}, {}
    for A in ages:
        first = int(np.searchsorted(t, c["o"] + A * 86400.0, side="left"))
        dd, DD = d[first:], D[first:]
        pos = DD > 0
        share = 1.0 - dd / np.where(pos, DD, 1.0)
        info = {"first": first, "n": int(len(dd)), "unsnap": int(np.count_nonzero(~ser["good"][first:])), "le": dict((str(x), int(np.count_nonzero(dd <= x))) for x in LE_THRESH), "n_rel": int(np.count_nonzero(pos)),
                "share": dict((str(x), int(np.count_nonzero(pos & (share >= x)))) for x in SHARE_LEVELS), "events": {}}
        if len(dd):
            dh[A] = {}
            nh[A] = {}
            _hist_add(dh[A], dd, HIST_LO, HIST_HI)
            _hist_add(nh[A], -ser["b"][first:], NB_LO, NB_HI)
            for mult in mults:
                for beta in abs_bands:
                    info["events"][ekey("abs", beta, mult)] = [make_event(r, c, ser, ladder, pv, rate, tape_end) for r in abs_runs(dl, first, beta, mult * beta)] if float(dd.min()) <= beta else []
                for f in rel_fracs:
                    info["events"][ekey("rel", f, mult)] = [make_event(r, c, ser, ladder, pv, rate, tape_end) for r in rel_runs(dl, Dl, first, f, mult * f)]
        row["A"][str(A)] = info
    return row, dh, nh


def judge_validity(pv: dict, n_samples: int, n_snapped: int, n_breach: int, min_pv_n: int = PV_MIN_N) -> dict:
    """The structural gate of a reconstruction (the scout's checks V1 / V3 / V5): enough short TP cycles for a pip value and a tight one, nearly every live hour snapped to the ladder, no live hour-end above the
    take outside the trade-closed hour.  {'ok', 'reasons'}."""
    why = []
    if pv["value"] is None or pv["n"] < min_pv_n:
        why.append("pip value: %d short TP cycles (< %d)" % (pv["n"], min_pv_n))
    elif pv["mad_rel"] is None or pv["mad_rel"] > PV_MAX_MAD:
        why.append("pip value dispersion %s (> %.2f)" % ("n/a" if pv["mad_rel"] is None else "%.3f" % pv["mad_rel"], PV_MAX_MAD))
    if n_samples == 0:
        why.append("no live hour sample")
    else:
        if n_snapped < SNAP_MIN_SHARE * n_samples:
            why.append("snapped share %.4f (< %.2f)" % (n_snapped / float(n_samples), SNAP_MIN_SHARE))
        if n_breach > BREACH_MAX_SHARE * n_samples:
            why.append("%d breaches of the take outside hour-end 00 (> %.1f percent)" % (n_breach, 100 * BREACH_MAX_SHARE))
    return {"ok": not why, "reasons": why}


def analyse_document(doc: dict, geom: dict, rates: dict, min_pv_n: int = PV_MIN_N, ages=HANG_AGES, abs_bands=ABS_BANDS, rel_fracs=REL_FRACS, mults=LEAVE_MULTS) -> dict:
    """The per-document result (JSON-able): pip value, validity numbers, the pre-close distances, the carry check, the distance histograms and one row per hang cycle (life >= the smallest age)."""
    sd = doc["sides"]
    eps = np.asarray(sd["long"].get("hour_epoch") or sd["short"].get("hour_epoch") or [], dtype=np.int64)
    n = len(eps)
    tape_end = float(eps[-1]) + 3600.0 if n else 0.0
    cycles = parse_cycles(doc, tape_end)
    pvi = implied_pv(cycles, geom, min_pv_n)
    res = {"pv": pvi, "tape_end": tape_end, "n_hours": n, "cycles": {"total": len(cycles), "open": sum(1 for c in cycles if not c["closed"]),
           "hang": dict((str(N), sum(1 for c in cycles if c["life"] >= N)) for N in (30, 90, 180, 365)), "hang_open": sum(1 for c in cycles if not c["closed"] and c["life"] >= 30)},
           "samples": 0, "snapped": 0, "unsnapped": 0, "hang_cycle_samples": 0, "min_d": None, "breach": 0, "breach00": 0, "worst_breach": None, "pre_close": {"buy": [], "sell": []},
           "carry": [], "hist": {"d": {}, "nb": {}}, "hang": [], "valid": None}
    if pvi["value"] is None:
        res["valid"] = judge_validity(pvi, 0, 0, 0, min_pv_n)
        return res
    pv = pvi["value"]
    arr = dict((s, side_arrays(sd[SIDE_KEY[s]], n)) for s in SIDES)
    min_age = min(ages)
    min_d = math.inf
    for c in cycles:
        s = c["side"]
        lad = geom[s]
        ser = cycle_series(arr[s], eps, lad, pv, c["o"], c["cl"], c["levels"])
        if ser is None:
            continue
        m = len(ser["t"])
        res["samples"] += m
        ng = int(np.count_nonzero(ser["good"]))
        res["snapped"] += ng
        res["unsnapped"] += m - ng
        min_d = min(min_d, float(ser["d"].min()))
        low = ser["d"] < -BREACH_TOL
        if low.any():
            at00 = (ser["t"] % 86400.0) == 0.0
            res["breach"] += int(np.count_nonzero(low & ~at00))
            res["breach00"] += int(np.count_nonzero(low & at00))
            wb = float(ser["d"][low & ~at00].min()) if (low & ~at00).any() else None
            if wb is not None and (res["worst_breach"] is None or wb < res["worst_breach"]):
                res["worst_breach"] = wb
        if c["closed"] and c["reason"] == "tp":
            res["pre_close"][s].append(round(float(ser["d"][-1]), 3))
            if c["life"] >= CARRY_MIN_DAYS and c["profit"] is not None:
                kf = min(max(c["levels"], 1), len(lad["cum"]))
                resid = float(c["profit"]) - lad["cum"][kf - 1] * pv * lad["take"][kf - 1]
                pred = rates[s] * float(ser["L"].mean()) * pv * c["life"]
                res["carry"].append({"side": s, "life": round(c["life"], 1), "resid": round(resid, 2), "pred": round(pred, 2), "ratio": (resid / pred) if pred else None})
        if c["life"] >= min_age:
            res["hang_cycle_samples"] += m
            row, dh, nh = hang_row(c, ser, lad, pv, rates[s], tape_end, ages, abs_bands, rel_fracs, mults)
            res["hang"].append(row)
            for A, h in dh.items():
                for key, v in h.items():
                    res["hist"]["d"].setdefault(str(A), {})[key] = res["hist"]["d"].get(str(A), {}).get(key, 0) + v
            for A, h in nh.items():
                for key, v in h.items():
                    res["hist"]["nb"].setdefault(str(A), {})[key] = res["hist"]["nb"].get(str(A), {}).get(key, 0) + v
    res["min_d"] = None if min_d == math.inf else min_d
    res["valid"] = judge_validity(pvi, res["samples"], res["snapped"], res["breach"], min_pv_n)
    return res


# ----------------------------------------------------------------------------------------------------------------
# documents: names, config, cache
# ----------------------------------------------------------------------------------------------------------------
NAME_RX = re.compile(r"^([A-Z]{6})_(.+)_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)\.json\.gz$")


def doc_class(arm: str) -> str:
    """'fresh' (f_<hex>: an unselected random candidate), 'ceiling' (p<CC>_<hex>: the paired ceiling arms, p15 = the parent re-run), 'roll' (the champion's static twin), else 'other'."""
    if re.match(r"^f_[0-9a-f]{8}$", arm):
        return "fresh"
    if re.match(r"^p\d\d_[0-9a-f]{8}$", arm):
        return "ceiling"
    if arm == "static":
        return "roll"
    return "other"


def list_docs(syms=None, eras=None, classes=("fresh",), n_per: int = 0, keep_dups: bool = False, static_dir: str = STATIC_DIR, roll_dir: str = ROLL_DIR, fresh_order=None) -> tuple:
    """([doc entries], [skipped notes]): entries {'path','file','sym','arm','cls','era','window','key'}.  `eras` filters the static windows (roll documents have their own windows, era 'roll').  `n_per` > 0 keeps
    only the first n_per fresh candidates of a pair in the order of logs/t509/fresh_<SYM>.json.  A p15_<hex> document is the PARENT f_<hex> run again and is skipped (listed) when the parent's document is
    there, unless `keep_dups`.  `fresh_order(sym)` -> [names] is injectable."""
    out, notes = [], []
    sources = []
    if "fresh" in classes or "ceiling" in classes:
        sources.append(static_dir)
    if "roll" in classes:
        sources.append(roll_dir)
    seen = set()
    for dr in sources:
        if not os.path.isdir(dr):
            notes.append("directory missing: %s" % dr)
            continue
        for f in sorted(os.listdir(dr)):
            m = NAME_RX.match(f)
            if not m:
                continue
            sym, arm, d0, d1 = m.groups()
            cls = doc_class(arm)
            if cls not in classes or (syms and sym not in syms):
                continue
            window = "%s_%s" % (d0, d1)
            era = "roll" if cls == "roll" else WINDOW_ERA.get(window)
            if era is None or (cls != "roll" and eras and era not in eras):
                if era is None:
                    notes.append("%s: window %s is not a history era" % (f, window))
                continue
            out.append({"path": os.path.join(dr, f), "file": f, "sym": sym, "arm": arm, "cls": cls, "era": era, "window": window, "key": ("roll_" if cls == "roll" else "") + f[:-len(".json.gz")]})
            seen.add((sym, arm, window))
    if not keep_dups:
        keep = []
        for e in out:
            if re.match(r"^p15_[0-9a-f]{8}$", e["arm"]) and (e["sym"], "f_" + e["arm"][4:], e["window"]) in seen:
                notes.append("%s: skipped, the parent f_%s run is in the corpus (the same candidate again)" % (e["file"], e["arm"][4:]))
                continue
            keep.append(e)
        out = keep
    for sym in (syms or ()):
        if not any(e["sym"] == sym for e in out):
            notes.append("%s: no document of the classes %s in the selection" % (sym, ",".join(classes)))
    if n_per and n_per > 0:
        order = {}
        keep = []
        for e in out:
            if e["cls"] != "fresh":
                keep.append(e)
                continue
            if e["sym"] not in order:
                if fresh_order is not None:
                    names = fresh_order(e["sym"])
                else:
                    with io.open(FRESH_PATH % e["sym"], encoding="utf-8") as fh:
                        names = [x for x in json.load(fh)["chosen"] if x not in ("champion", "noop")]
                order[e["sym"]] = names[:n_per]
            if e["arm"] in order[e["sym"]]:
                keep.append(e)
        out = keep
    return out, notes


_CHAMP: dict = {}


def champion_cfg(sym: str) -> dict:
    """The champion card's config of a symbol (champions.effective + python_bridge.catalog.cardfile; cards are gzip JSON)."""
    if sym not in _CHAMP:
        from champions import effective
        from python_bridge.catalog import cardfile
        ch = effective(sym, t215=os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json"), t187=os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json"), root=ROOT)
        _CHAMP[sym] = dict(cardfile.read_json(str(cardfile.resolve(ch["source"])))["config"])
    return dict(_CHAMP[sym])


def read_doc(path: str) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def read_spec(sym: str) -> dict:
    with io.open(SPEC_PATH % sym, encoding="utf-8") as f:
        return json.load(f)


def code_fingerprint() -> str:
    """The first 12 hex digits of the md5 of this script's own bytes: a cached result is only as good as the code that wrote it, so any edit of the file invalidates every cache file (a rerun is minutes)."""
    try:
        with io.open(os.path.abspath(__file__), "rb") as f:
            return hashlib.md5(f.read()).hexdigest()[:12]
    except OSError:
        return "nocode"


def params_fingerprint() -> str:
    """The analysis parameters and the code a cached result depends on; a change invalidates every cache file."""
    blob = json.dumps([SCHEMA, code_fingerprint(), HANG_AGES, ABS_BANDS, REL_FRACS, LEAVE_MULTS, FAIL_DAYS, SNAP_TOL, PV_MAX_LIFE_DAYS, PV_MIN_TAU, PV_MIN_N, PV_MAX_MAD, SNAP_MIN_SHARE, BREACH_TOL, BREACH_MAX_SHARE,
                       LE_THRESH, SHARE_LEVELS, HIST_LO, HIST_HI, NB_LO, NB_HI, CARRY_MIN_DAYS])
    return hashlib.md5(blob.encode("ascii")).hexdigest()[:12]


def doc_result(entry: dict, cache_dir: str = CACHE_DIR, use_cache: bool = True, write_cache: bool = True, hooks: dict = None, log=print) -> dict:
    """The result of one document: from logs/t610/<key>.json when its source file (size, mtime), parameters and geometry are unchanged, else computed and written.  `hooks` = {'read_doc','cfg','spec'} are
    injectable (the self-test); the result carries the entry's meta (sym, arm, class, era, window, name)."""
    hooks = hooks or {}
    path = entry["path"]
    st = os.stat(path)
    cache = os.path.join(cache_dir, entry["key"] + ".json")
    sym = entry["sym"]
    try:
        cfg = (hooks.get("cfg") or champion_cfg)(sym)
    except Exception as e:                                      # noqa: BLE001 - a symbol with no champion card is a refused document, said in the report
        return _stub(entry, "champion config unavailable: %s" % (str(e)[:80],))
    min_pv_n = int(hooks.get("min_pv_n", PV_MIN_N))
    meta = {"schema": SCHEMA, "params": params_fingerprint(), "min_pv_n": min_pv_n, "src_size": st.st_size, "src_mtime_ns": st.st_mtime_ns}
    if use_cache and os.path.exists(cache):
        try:
            with io.open(cache, encoding="utf-8") as f:
                old = json.load(f)
        except (OSError, ValueError):
            old = None
        # the geometry depends on the champion card AND the document's own patch: the patch is stored beside the result, so a changed champion card shows as a changed geometry fingerprint
        if old and old.get("patch") is not None and all(old.get("meta", {}).get(k) == v for k, v in meta.items()):
            gcfg = dict(cfg)
            gcfg.update(old["patch"])
            if geom_fingerprint(dict((s, ladder_of_cfg(gcfg, s)) for s in SIDES)) == old.get("geom_fp"):
                return old["result"]
    doc = (hooks.get("read_doc") or read_doc)(path)
    patch = dict(doc.get("config_patch") or {})
    gcfg = dict(cfg)
    gcfg.update(patch)
    geom = dict((s, ladder_of_cfg(gcfg, s)) for s in SIDES)
    spec = (hooks.get("spec") or read_spec)(sym)
    rates = carry_rates(spec)
    res = analyse_document(doc, geom, rates, min_pv_n)
    res.update({"name": entry["key"], "file": entry["file"], "sym": sym, "arm": entry["arm"], "cls": entry["cls"], "era": entry["era"], "window": entry["window"], "rates": rates,
                "geom": dict((s, {"n": len(geom[s]["lots"]), "take_const": len(set(geom[s]["take"])) == 1, "take": [geom[s]["take"][0], geom[s]["take"][-1]], "cum": geom[s]["cum"][-1]}) for s in SIDES),
                "ticks": doc.get("ticks"), "window_doc": doc.get("window")})
    del doc
    if write_cache:
        os.makedirs(cache_dir, exist_ok=True)
        tmp = cache + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"meta": meta, "geom_fp": geom_fingerprint(geom), "patch": patch, "result": res}, f, separators=(",", ":"))
        os.replace(tmp, cache)
    return res


def _stub(entry: dict, why: str) -> dict:
    return {"name": entry["key"], "file": entry["file"], "sym": entry["sym"], "arm": entry["arm"], "cls": entry["cls"], "era": entry["era"], "window": entry["window"], "valid": {"ok": False, "reasons": [why]},
            "hang": [], "cycles": {"total": 0, "open": 0, "hang": {}, "hang_open": 0}, "samples": 0, "pv": {"value": None, "n": 0, "mad_rel": None, "method": "", "all_value": None, "all_n": 0},
            "rates": {"buy": 0.0, "sell": 0.0}, "pre_close": {"buy": [], "sell": []}, "carry": [], "hist": {"d": {}, "nb": {}}, "snapped": 0, "unsnapped": 0, "hang_cycle_samples": 0, "min_d": None,
            "breach": 0, "breach00": 0, "worst_breach": None, "tape_end": 0.0, "n_hours": 0}


# ----------------------------------------------------------------------------------------------------------------
# aggregation
# ----------------------------------------------------------------------------------------------------------------
def era_key(res: dict) -> str:
    return res.get("era") or "?"


def iter_rows(results, age: int = 30):
    """(res, row, info) for every hang cycle of the valid results that has a hang phase at `age`."""
    for r in results:
        if not r["valid"]["ok"]:
            continue
        for row in r["hang"]:
            info = row["A"].get(str(age))
            if info is not None:
                yield r, row, info


def iter_events(results, age: int, key: str):
    """(res, row, event) for every event of the list `key` at hang age `age`."""
    for r, row, info in iter_rows(results, age):
        for ev in info["events"].get(key, ()):
            yield r, row, ev


def share_blocks(items, fn) -> dict:
    """Ratio of sums over episode blocks.  `items` = (res, row, payload); fn(res, row, payload) -> (numerator, denominator).  Blocks = pair x window x half-year of the cycle's open date
    (t594_ceiling_paired.block_ratio); documents of one window and pair that hold the same half-year fall into ONE block.  {'num','den','point','lo','hi','blocks','docs'}."""
    import t594_ceiling_paired as CP
    units = {}
    num = den = 0
    for res, row, pay in items:
        a, b = fn(res, row, pay)
        u = units.setdefault(res["name"], {"sym": res["sym"], "era": era_key(res), "ceiling": 0, "x": ({}, {})})
        hy = tuple(row["hy"])
        u["x"][0][hy] = u["x"][0].get(hy, 0) + a
        u["x"][1][hy] = u["x"][1].get(hy, 0) + b
        num += a
        den += b
    point, lo, hi, nb = CP.block_ratio(list(units.values()), (0,), "x")
    return {"num": num, "den": den, "point": point, "lo": lo, "hi": hi, "blocks": nb, "docs": len(units)}


def block_count(items, fn) -> int:
    """The number of distinct episode blocks (pair, window, half-year) in which fn(res, row, payload) is positive."""
    seen = set()
    for res, row, pay in items:
        if fn(res, row, pay) > 0:
            seen.add((res["sym"], era_key(res), tuple(row["hy"])))
    return len(seen)


def hist_quantiles(hist: dict, qs) -> list:
    """Quantiles of a 1-pip-bin histogram {bin lower edge: count}, linear inside a bin."""
    if not hist:
        return [None for _ in qs]
    keys = sorted(int(k) for k in hist)
    tot = sum(hist.values())
    out = []
    for q in qs:
        target = q * tot
        cum = 0
        val = float(keys[-1] + 1)
        for k in keys:
            c = hist[str(k)]
            if cum + c >= target:
                val = k + ((target - cum) / c if c else 0.0)
                break
            cum += c
        out.append(val)
    return out


def merge_hist(results, which: str, age: int) -> dict:
    out = {}
    for r in results:
        if not r["valid"]["ok"]:
            continue
        for k, v in (r["hist"][which].get(str(age)) or {}).items():
            out[k] = out.get(k, 0) + v
    return out


def event_stats(evs: list) -> dict:
    """Counts of a list of (res, row, ev): approaches, how they ended, FAILED(7 d) and the ledger."""
    s = {"n": len(evs), "miss": 0, "hit": 0, "censored": 0, "other": 0, "failed": 0, "ok": 0, "cens7": 0, "unsnapped": 0, "led": 0, "npos": 0, "nsum": 0.0, "r1": 0.0, "r2": 0.0, "dp1": 0, "dp2": 0, "cyc": set(), "cyc_miss": set()}
    for res, row, ev in evs:
        s[ev["end"]] += 1
        s[{"failed": "failed", "ok": "ok", "censored": "cens7"}[ev["f7"]]] += 1
        cid = (res["name"], row["side"], row["open_t"])
        s["cyc"].add(cid)
        s["unsnapped"] += 1 if ev.get("unsnapped") else 0
        if ev["end"] == "miss":
            s["cyc_miss"].add(cid)
        led = ev.get("led")
        if led and led["N"] is not None:
            s["led"] += 1
            s["npos"] += 1 if led["N"] > 0 else 0
            s["nsum"] += led["N"]
            s["r1"] += led["R1"] or 0.0
            s["r2"] += led["R2"] or 0.0
            s["dp1"] += 1 if (led["dp1"] is not None and led["dp1"] <= 0) else 0
            s["dp2"] += 1 if (led["dp2"] is not None and led["dp2"] <= 0) else 0
    return s


def trim_top(values, n: int) -> float:
    """The sum of `values` without its n largest."""
    v = sorted(values, reverse=True)
    return float(sum(v[n:]))


def pair_trim_sums(evs: list, n: int = 3) -> tuple:
    """(sum of N, sum of N without the n largest events of EACH pair, the same without the n largest episode BLOCKS of each pair) over (res, row, ev) with a ledger value."""
    by_pair, by_block = {}, {}
    total = 0.0
    for res, row, ev in evs:
        led = ev.get("led")
        if not led or led["N"] is None:
            continue
        total += led["N"]
        by_pair.setdefault(res["sym"], []).append(led["N"])
        bk = by_block.setdefault(res["sym"], {})
        key = (era_key(res), tuple(row["hy"]))
        bk[key] = bk.get(key, 0.0) + led["N"]
    trimmed = sum(trim_top(v, n) for v in by_pair.values())
    trimmed_blocks = sum(trim_top(list(bk.values()), n) for bk in by_block.values())
    return total, trimmed, trimmed_blocks


# ----------------------------------------------------------------------------------------------------------------
# the predictions of predict_1018nearmiss, scored by their own text
# ----------------------------------------------------------------------------------------------------------------
def score_predictions(s: dict) -> list:
    """'HIT  (n) text: value' | 'MISS (n) ...' | 'NONE (n) ... no data' for the seven items of docs/tasks.yaml T-610 predict_1018nearmiss.  `s` holds integers (no float compare at a boundary where an integer
    one is exact): h100 / hang_hours; f20_fail / f20_dec; f10_fail / f10_dec; rel_pos / rel_n; sum_trim (a float); pos_pos / pos_n; h1_exact / h1_hour."""
    out = []

    def item(k, text, ok, val):
        out.append("%s (%d) %s: %s" % ("NONE" if ok is None else "HIT " if ok else "MISS", k, text, val))

    def pct(a, b):
        return "n/a" if not b else "%.1f%% (%d of %d)" % (100.0 * a / b, a, b)
    n = s.get("hang_hours") or 0
    item(1, "hang-phase hours within 100 pips of the take are at most 3 percent of the live hang hours", None if not n else 100 * s["h100"] <= 3 * n, pct(s.get("h100", 0), n))
    n = s.get("f20_dec") or 0
    item(2, "of the approaches within 20 pips (absolute, hour-end) at least 85 percent end in a close within 7 days (FAILED(7 d) at most 15 percent)", None if not n else 100 * s["f20_fail"] <= 15 * n, "FAILED " + pct(s.get("f20_fail", 0), n))
    n = s.get("f10_dec") or 0
    item(3, "between 20 and 60 percent of the relative-10-percent approaches are FAILED(7 d)", None if not n else (5 * s["f10_fail"] >= n and 5 * s["f10_fail"] <= 3 * n), "FAILED " + pct(s.get("f10_fail", 0), n))
    n = s.get("rel_n") or 0
    item(4, "closing now beats waiting in at most 35 percent of the relative-10-percent events (whole-basket ledger N > 0)", None if not n else 100 * s["rel_pos"] <= 35 * n, "N > 0 in " + pct(s.get("rel_pos", 0), n))
    if s.get("sum_trim") is None:
        item(5, "the corpus sum of the closing-now-minus-waiting ledger, without its largest three events per pair, is at most 0", None, "n/a")
    else:
        item(5, "the corpus sum of the closing-now-minus-waiting ledger, without its largest three events per pair, is at most 0", s["sum_trim"] <= 0, "sum without the top three per pair %.1f (full sum %s)" % (s["sum_trim"], "n/a" if s.get("sum_all") is None else "%.1f" % s["sum_all"]))
    n = s.get("pos_n") or 0
    item(6, "on a positive-carry side closing now beats waiting in under 20 percent of the events", None if not n else 5 * s["pos_pos"] < n, "N > 0 in " + pct(s.get("pos_pos", 0), n))
    n = s.get("h1_hour") or 0
    item(7, "with exact intrahour extremes (H1 bars) the number of approaches within 20 pips is at least 3 times the hour-end count", None if not n or s.get("h1_exact") is None else s["h1_exact"] >= 3 * n,
         (s.get("h1_note") or "n/a (the H1 pass was not run)") if not n or s.get("h1_exact") is None else "%d exact against %d at hour ends (x%.2f)" % (s["h1_exact"], n, s["h1_exact"] / float(n)))
    return out


# ----------------------------------------------------------------------------------------------------------------
# the H1-bar pass (bars only: no tick file): alignment check and the exact intrahour approach counts
# ----------------------------------------------------------------------------------------------------------------
BARS_DIR = r"<DATA>\tick_cache_duka_hist"
BAR_RX = re.compile(r"^([A-Z]{6})_H1_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_[0-9a-f]{16}_rates\.parquet$")
H1_SHIFTS = (-2, -1, 0, 1, 2)              # hours by which the bar labels are shifted against hour_epoch in the alignment test
H1_TOL_PIPS = 0.5                          # a buy TP close passes when the bar High is at least the TP price minus this
H1_PASS_SHARE = 0.95                       # the unshifted check must pass for this share of the closes (the exceptions, 0.3-1.5 percent of them in the documents read, are closes whose TP price my derivation misplaces: a knee or a pending rung, a wide rollover spread) ...
H1_RIVAL_SHARE = 0.90                      # ... and every shifted reading must stay below this, else the check does not separate the alignment from a coincidence
H1_BANDS = (5, 10, 20, 30, 50, 100)
ALIGN_MIN_AGE_H = 2.0                      # the last live sample before a close must be at least this many hours after the open: the floating of the OPENING hour is not settled (a basket that opens seconds before an hour end shows the previous basket's state there)


def find_bar_file(sym: str, t0: float, t1: float, listing=None, bars_dir: str = BARS_DIR):
    """The smallest H1 bar file of `sym` whose date range [d0, d1 + 1 day] covers [t0, t1] (epoch seconds); None.  `listing` = [(file name, size)] is injectable."""
    if listing is None:
        listing = [(f, os.path.getsize(os.path.join(bars_dir, f))) for f in sorted(os.listdir(bars_dir))] if os.path.isdir(bars_dir) else []
    best = None
    for name, size in listing:
        m = BAR_RX.match(name)
        if not m or m.group(1) != sym:
            continue
        a = calendar.timegm(time.strptime(m.group(2), "%Y-%m-%d"))
        b = calendar.timegm(time.strptime(m.group(3), "%Y-%m-%d")) + 86400
        if a <= t0 and t1 <= b and (best is None or size < best[0]):
            best = (size, name)
    return None if best is None else os.path.join(bars_dir, best[1])


def bars_info(path: str) -> dict:
    """{'path','size','columns','rows'} of a bar file from its parquet footer only (no data is read)."""
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    return {"path": path, "size": os.path.getsize(path), "columns": [f.name for f in pf.schema_arrow], "rows": pf.metadata.num_rows}


def load_bars(path: str) -> dict:
    """The hourly bid bars as numpy arrays {'t','high','low','close','spread'} (epoch of the hour START, the document's own basis - the alignment test below decides whether that holds)."""
    import pandas as pd
    df = pd.read_parquet(path, columns=["time", "high", "low", "close", "spread"])
    t = df["time"].to_numpy().astype(np.int64)
    order = np.argsort(t, kind="stable")
    return {"t": t[order], "high": df["high"].to_numpy(float)[order], "low": df["low"].to_numpy(float)[order], "close": df["close"].to_numpy(float)[order], "spread": df["spread"].to_numpy(float)[order]}


def bar_rows(bars: dict, epochs) -> tuple:
    """(positions, found): index of the bar labelled each epoch and a mask of the epochs that have a bar."""
    e = np.asarray(epochs, dtype=np.int64)
    pos = np.searchsorted(bars["t"], e)
    pos = np.minimum(pos, len(bars["t"]) - 1)
    return pos, bars["t"][pos] == e


def alignment_case(c: dict, ser: dict, kf: int):
    """(e_prev, d_prev, t_close) for the alignment test, or None.  A case is a BUY cycle closed at its take whose last live sample is a settled one (at least ALIGN_MIN_AGE_H hours after the open) and shows the cycle's FINAL knee count
    (kf), so that no knee was opened after it and the TP price still stands where that sample says: TP price = the bar close of the sample's hour + its distance d_prev."""
    if c["side"] != "buy" or not c["closed"] or c["reason"] != "tp" or int(ser["k"][-1]) != kf:
        return None
    if float(ser["t"][-1]) - c["o"] < ALIGN_MIN_AGE_H * 3600.0:
        return None
    return (int(ser["t"][-1]) - 3600, float(ser["d"][-1]), float(c["cl"]))


def alignment_check(cases: list, bars: dict, pip: float, shifts=H1_SHIFTS, tol_pips: float = H1_TOL_PIPS) -> dict:
    """{shift: {'n','pass','worst'}}: for every buy TP close the bid must have reached the TP price inside the hour that contains the close.  A case = (e_prev, d_prev, t_close): the hour START of the last live
    sample before the close, its distance d_prev (pips) to the take, the close time.  TP price = bar close of the hour e_prev + d_prev x pip (valid while the basket is unchanged); the test is
    High(hour of the close) >= TP price - tol, both bar labels moved by `shift` hours; the shift-0 line is the claim, the others show it is not a coincidence.  'worst' = the largest shortfall in pips."""
    out = {}
    for sh in shifts:
        n = ok = 0
        worst = 0.0
        for e_prev, d_prev, t_close in cases:
            hc = int(t_close // 3600 * 3600)
            pos, found = bar_rows(bars, [e_prev + 3600 * sh, hc + 3600 * sh])
            if not (found[0] and found[1]):
                continue
            n += 1
            gap = (bars["close"][pos[0]] + d_prev * pip - bars["high"][pos[1]]) / pip
            ok += 1 if gap <= tol_pips else 0
            worst = max(worst, gap)
        out[str(sh)] = {"n": n, "pass": ok, "worst": worst}
    return out


def alignment_verdict(align: dict) -> tuple:
    """(verdict, why): 'VERIFIED' when the unshifted check passes for >= H1_PASS_SHARE of its cases and every shifted reading stays below H1_RIVAL_SHARE; else 'UNVERIFIED' with the reason."""
    z = align.get("0")
    if not z or z["n"] == 0:
        return "UNVERIFIED", "no buy TP close could be tested"
    share = z["pass"] / float(z["n"])
    if share < H1_PASS_SHARE:
        return "UNVERIFIED", "the unshifted check passes %.3f (< %.2f) of %d closes" % (share, H1_PASS_SHARE, z["n"])
    rivals = [(k, v["pass"] / float(v["n"])) for k, v in align.items() if k != "0" and v["n"]]
    bad = [k for k, s in rivals if s >= H1_RIVAL_SHARE]
    if bad:
        return "UNVERIFIED", "shift %s passes as well (>= %.2f): the test does not separate the alignment" % (",".join(bad), H1_RIVAL_SHARE)
    return "VERIFIED", "unshifted %.3f of %d closes; shifted readings at most %.3f" % (share, z["n"], max([s for _k, s in rivals] or [0.0]))


def best_distance(side: str, d, high, low, close, pip: float, spread_pips: float = 0.0):
    """The best (smallest) distance to the take inside each hour: d minus the favourable excursion beyond the hour-end mark.  A buy basket is marked and closed on the BID: the excursion is High - Close.  A sell
    basket is marked on the ASK = bid + spread: the excursion is (Close - Low) in bid terms when the spread at the low equals the spread at the close (ASSUMED); `spread_pips` > 0 takes that many pips off the sell
    excursion (the pessimistic sensitivity: the whole spread added at the low and none at the close)."""
    d = np.asarray(d, dtype=float)
    if side == "buy":
        fav = (np.asarray(high) - np.asarray(close)) / pip
    else:
        fav = np.maximum((np.asarray(close) - np.asarray(low)) / pip - spread_pips, 0.0)
    return d - np.maximum(fav, 0.0)


def h1_document(doc: dict, geom: dict, pv: float, bars: dict, pip: float, point: float, age: int = 30, bands=H1_BANDS, mult: int = 2) -> dict:
    """The H1 pass over one document: the alignment cases (buy TP closes), and for every band the approach counts at hour ends against the exact hour extremes (constant spread for sells; and the pessimistic
    spread reading), hang phase at `age` days.  Samples whose hour has no bar keep their hour-end value and are counted as 'missing'."""
    sd = doc["sides"]
    eps = np.asarray(sd["long"].get("hour_epoch") or sd["short"].get("hour_epoch") or [], dtype=np.int64)
    tape_end = float(eps[-1]) + 3600.0
    cycles = parse_cycles(doc, tape_end)
    arr = dict((s, side_arrays(sd[SIDE_KEY[s]], len(eps))) for s in SIDES)
    cases, missing, samples = [], 0, 0
    acc = dict((b, {"hour": 0, "exact": 0, "sens": 0, "hour_miss": 0, "exact_miss": 0, "sens_miss": 0, "hour_hrs": 0, "exact_hrs": 0, "sens_hrs": 0}) for b in bands)
    for c in cycles:
        s = c["side"]
        lad = geom[s]
        if not (c["life"] >= age or (s == "buy" and c["closed"] and c["reason"] == "tp")):
            continue
        ser = cycle_series(arr[s], eps, lad, pv, c["o"], c["cl"], c["levels"])
        if ser is None:
            continue
        kf = min(max(c["levels"], 1), len(lad["cum"]))
        case = alignment_case(c, ser, kf)
        if case is not None:
            cases.append(case)
        if c["life"] < age:
            continue
        first = int(np.searchsorted(ser["t"], c["o"] + age * 86400.0, side="left"))
        pos, found = bar_rows(bars, ser["t"] - 3600.0)
        samples += int(len(found))
        missing += int(np.count_nonzero(~found))
        hi, lo, cl = bars["high"][pos], bars["low"][pos], bars["close"][pos]
        spr = bars["spread"][pos] * point / pip
        dex = np.where(found, best_distance(s, ser["d"], hi, lo, cl, pip, 0.0), ser["d"])
        dse = np.where(found, best_distance(s, ser["d"], hi, lo, cl, pip, spr), ser["d"])
        for b in bands:
            for tag, series in (("hour", ser["d"]), ("exact", dex), ("sens", dse)):
                lst = series.tolist()
                runs = abs_runs(lst, first, b, mult * b)
                acc[b][tag] += len(runs)
                acc[b][tag + "_miss"] += sum(1 for r in runs if r[1] is not None)
                acc[b][tag + "_hrs"] += int(np.count_nonzero(series[first:] <= b))
    return {"align": alignment_check(cases, bars, pip), "cases": len(cases), "missing": missing, "samples": samples, "bands": dict((str(b), v) for b, v in acc.items())}


def h1_summary(per_doc: list) -> dict:
    """Pooled H1 result over documents ({'name','sym','era','verdict','h1'}): the alignment per shift, the approach counts of the VERIFIED documents, 'hour20' / 'exact20' for prediction 7."""
    out = {"docs": len(per_doc), "verified": 0, "unverified": [], "align": {}, "bands": {}, "missing": 0, "samples": 0}
    for p in per_doc:
        for sh, v in p["h1"]["align"].items():
            a = out["align"].setdefault(sh, {"n": 0, "pass": 0, "worst": 0.0})
            a["n"] += v["n"]
            a["pass"] += v["pass"]
            a["worst"] = max(a["worst"], v["worst"])
        if p["verdict"] != "VERIFIED":
            out["unverified"].append((p["name"], p["why"]))
            continue
        out["verified"] += 1
        out["missing"] += p["h1"]["missing"]
        out["samples"] += p["h1"]["samples"]
        for b, v in p["h1"]["bands"].items():
            acc = out["bands"].setdefault(b, dict((k, 0) for k in v))
            for k in v:
                acc[k] += v[k]
    if "20" in out["bands"]:
        out["hour20"], out["exact20"] = out["bands"]["20"]["hour"], out["bands"]["20"]["exact"]
    return out


def h1_lines(h1: dict) -> list:
    L = ["5. THE H1-BAR PASS (bid bars of the hour; no tick file): the hour-end bias removed to the resolution of one hour"]
    if not h1 or not h1.get("verified"):
        L.append("  UNVERIFIED: no document passed the alignment check%s" % ("; " + "; ".join("%s: %s" % x for x in h1["unverified"][:4]) if h1 and h1.get("unverified") else ""))
        return L
    L.append("  alignment of the bar labels with hour_epoch, buy TP closes whose last live hour-end is at least " + ("%g" % ALIGN_MIN_AGE_H) + " hours after the open (the bar High of the hour of the close must reach the TP price - 0.5 pip), by shift of both bar labels: " +
             "; ".join("%+d h: %d of %d (%.1f%%, worst shortfall %.2f pips)" % (int(k), v["pass"], v["n"], 100.0 * v["pass"] / max(v["n"], 1), v["worst"]) for k, v in sorted(h1["align"].items(), key=lambda kv: int(kv[0]))))
    L.append("  documents: %d verified, %d not (%s); hang-phase samples without a bar: %d of %d" % (h1["verified"], len(h1["unverified"]), "; ".join("%s: %s" % x for x in h1["unverified"][:3]) or "-", h1["missing"], h1["samples"]))
    L.append("  hang phase (age >= 30 days), departure at 2 x the band; HOUR-END = the series of the run documents, EXACT = the best distance of each hour (buy: High - Close on the bid; sell: Close - Low, constant spread ASSUMED), "
             "SPREAD-PESSIMISTIC = the sell excursion reduced by the bar's spread:")
    L.append("  %-10s | approaches: hour-end / exact / spread-pess. | misses: hour-end / exact / spread-pess. | hours in band: hour-end / exact | exact over hour-end approaches" % "band")
    for b in sorted(h1["bands"], key=int):
        v = h1["bands"][b]
        L.append("  <= %-6s | %9d / %6d / %6d             | %8d / %6d / %6d              | %9d / %6d              | %s" % (b + " pips", v["hour"], v["exact"], v["sens"], v["hour_miss"], v["exact_miss"], v["sens_miss"], v["hour_hrs"], v["exact_hrs"],
                                                                                          "n/a" if not v["hour"] else "x%.2f" % (v["exact"] / float(v["hour"]))))
    L.append("  The closing hour of a TP-closed cycle is left out of both series (its floating belongs to the successor basket), so the approaches that end in a HIT are counted alike. EXACT is exact to the HOUR: hours in band and the closest distance can only "
             "rise, but the number of APPROACHES can fall, because a best-of-hour series keeps a run alive through hours whose hour-end value had left the band (neighbouring runs fuse); the sell side assumes the spread at the low equals the spread at the close.")
    return L


# ----------------------------------------------------------------------------------------------------------------
# the report
# ----------------------------------------------------------------------------------------------------------------
def fmt_ci(sb: dict, pct: bool = True) -> str:
    if not sb["den"]:
        return "n/a"
    if pct:
        return "%.1f%% [%.1f, %.1f] (%d of %d, %d blocks, %d docs)" % (100 * sb["num"] / sb["den"], 100 * sb["lo"], 100 * sb["hi"], sb["num"], sb["den"], sb["blocks"], sb["docs"])
    return "%.3f [%.3f, %.3f] (%d blocks)" % (sb["point"], sb["lo"], sb["hi"], sb["blocks"])


def frame_summary(results, h1: dict = None) -> dict:
    """The numbers the seven predictions are written in, over `results` (A = 30, leave at 2x)."""
    rows = list(iter_rows(results, 30))
    hang_hours = sum(info["n"] for _r, _w, info in rows)
    h100 = sum(info["le"]["100"] for _r, _w, info in rows)
    a20 = list(iter_events(results, 30, ekey("abs", 20, 2)))
    r10 = list(iter_events(results, 30, ekey("rel", 0.1, 2)))
    s20, s10 = event_stats(a20), event_stats(r10)
    tot, trimmed, trimmed_b = pair_trim_sums(r10, 3)
    pos = [(r, w, e) for r, w, e in r10 if r["rates"][w["side"]] > 0]
    spos = event_stats(pos)
    return {"hang_hours": hang_hours, "h100": h100, "f20_fail": s20["failed"], "f20_dec": s20["failed"] + s20["ok"], "f10_fail": s10["failed"], "f10_dec": s10["failed"] + s10["ok"],
            "rel_pos": s10["npos"], "rel_n": s10["led"], "sum_all": tot if s10["led"] else None, "sum_trim": trimmed if s10["led"] else None, "sum_trim_blocks": trimmed_b if s10["led"] else None,
            "pos_pos": spos["npos"], "pos_n": spos["led"], "h1_exact": (h1 or {}).get("exact20"), "h1_hour": (h1 or {}).get("hour20"),
            "h1_note": None if h1 is None else "" if h1.get("verified") else "UNVERIFIED: no document passed the alignment check of the bar labels"}


def render(results: list, notes: list = None, when: str = None, argv_text: str = "", h1: dict = None) -> str:
    """The report text (ASCII, plus the ПРОИСХОЖДЕНИЕ marker the project's audits look for)."""
    when = when or time.strftime("%d.%m.%Y %H:%M")
    ok = [r for r in results if r["valid"]["ok"]]
    bad = [r for r in results if not r["valid"]["ok"]]
    L = ["T-610: THE NEAR-MISS STATISTIC OF HANGS (how often the price comes close to the take inside a long-lived grid cycle and leaves again) ON THE STATIC TWINS",
         "ПРОИСХОЖДЕНИЕ: written %s (by date) by `python -X utf8 scripts/t610_near_miss.py %s` from %d run documents (%d accepted by the reconstruction gate, %d refused) of logs/t485_hist (static twins: schedule off, nominal step and take exact; "
         "classes %s; per-document results cached in logs/t610); the seven predictions scored at the end are those of docs/tasks.yaml T-610 predict_1018nearmiss, written 18.10 17:10 before the instrument existed. "
         "DESCRIPTIVE: nothing here is a lever verdict, nothing changes a bot, a champion or python_bridge." % (when, argv_text or "--run", len(results), len(ok), len(bad), ",".join(sorted(set(r["cls"] for r in results))) or "-"), ""]
    L.append("LOWER BOUND: every tight-band count below (bands of 5-30 pips) is read at HOUR ENDS; a basket can touch a band and leave inside one hour, so those counts are lower bounds. DEBT, owner T-610 (accept item 3): "
             "removed or bounded by the H1-bar pass (`--h1`) - %s." % ("its result is in the section below" if h1 else "that pass was NOT part of this run, the bound stands"))
    L.append("")
    # ---- corpus
    L.append("1. CORPUS (documents, episode blocks, reconstruction)")
    keys = sorted(set((r["sym"], r["cls"], r["era"]) for r in results))
    L.append("  %-7s %-8s %-6s | docs ok/refused | cycles | hang>=30/90/180/365 d (open at tape end) | blocks with a hang | live hours | snapped | pip value (n, mad) | breaches" % ("pair", "class", "era"))
    for sym, cls, era in keys:
        sub = [r for r in results if (r["sym"], r["cls"], r["era"]) == (sym, cls, era)]
        sk = [r for r in sub if r["valid"]["ok"]]
        hang = [sum(r["cycles"]["hang"].get(str(N), 0) for r in sk) for N in (30, 90, 180, 365)]
        blocks = set((r["sym"], era, tuple(w["hy"])) for r in sk for w in r["hang"])
        samples = sum(r["samples"] for r in sk)
        snapped = sum(r["snapped"] for r in sk)
        pvs = sorted(r["pv"]["value"] for r in sk if r["pv"]["value"])
        mads = [r["pv"]["mad_rel"] for r in sk if r["pv"]["mad_rel"] is not None]
        L.append("  %-7s %-8s %-6s | %4d / %-4d     | %7d | %s (%d) | %3d | %10d | %s | %s (%d, %s) | %d (+%d at hour-end 00)" % (
            sym, cls, era, len(sk), len(sub) - len(sk), sum(r["cycles"]["total"] for r in sk), "/".join(str(x) for x in hang), sum(r["cycles"]["hang_open"] for r in sk), len(blocks), samples,
            "n/a" if not samples else "%.2f%%" % (100.0 * snapped / samples), "n/a" if not pvs else "%.2f-%.2f" % (pvs[0], pvs[-1]), sum(r["pv"]["n"] for r in sk),
            "n/a" if not mads else "%.3f" % max(mads), sum(r["breach"] for r in sk), sum(r["breach00"] for r in sk)))
    if bad:
        L.append("  REFUSED documents (the reconstruction does not hold; they are NOT in any count): " + "; ".join("%s: %s" % (r["name"], " / ".join(r["valid"]["reasons"])) for r in bad[:12]) + (" ..." if len(bad) > 12 else ""))
    for n in (notes or [])[:6]:
        L.append("  note: " + n)
    if len(notes or []) > 6:
        L.append("  note: ... %d more notes" % (len(notes) - 6))
    cc = [(r["sym"], c) for r in ok for c in r["carry"] if c["ratio"] is not None]
    if cc:
        L.append("  CARRY CHECK (TP-closed cycles of >= %d days: recorded profit - tp money against the forward swap of the spec rate): " % CARRY_MIN_DAYS + "; ".join(
            "%s %d cycles, median ratio %.2f, within +-%d%%: %d" % (sym, len(v), statistics.median([c["ratio"] for c in v]), 100 * CARRY_BAND, sum(1 for c in v if abs(c["ratio"] - 1) <= CARRY_BAND))
            for sym in sorted(set(x[0] for x in cc)) for v in [[c for s2, c in cc if s2 == sym]]))
    L.append("  swap rate (pips per lot per calendar day, spec): " + "; ".join("%s buy %+.2f sell %+.2f" % (sym, rr["buy"], rr["sell"]) for sym in sorted(set(r["sym"] for r in ok)) for rr in [next(r for r in ok if r["sym"] == sym)["rates"]]))
    L.append("")
    # ---- census
    L.append("2. HANG CENSUS (hang phase = live hour-ends at age >= 30 days)")
    L.append("  %-7s | hang cycles (blocks) | open (censored) | hang-phase hours | distance to the take, pips: p1 p5 p10 p25 median | share of hang hours within 30 / 50 / 100 / 200 pips | median distance to the break-even" % "pair")
    for sym in sorted(set(r["sym"] for r in ok)):
        sub = [r for r in ok if r["sym"] == sym]
        rows = list(iter_rows(sub, 30))
        hh = sum(i["n"] for _r, _w, i in rows)
        h = merge_hist(sub, "d", 30)
        q = hist_quantiles(h, (0.01, 0.05, 0.10, 0.25, 0.50))
        nq = hist_quantiles(merge_hist(sub, "nb", 30), (0.5,))
        sh = ["n/a" if not hh else "%.2f%%" % (100.0 * sum(i["le"][str(x)] for _r, _w, i in rows) / hh) for x in (30, 50, 100, 200)]
        L.append("  %-7s | %6d (%3d)         | %4d            | %9d        | %s | %s | %s" % (sym, len(rows), block_count(rows, lambda r, w, i: 1), sum(1 for _r, w, _i in rows if not w["closed"]), hh,
                                                                                " ".join("n/a" if v is None else "%5.0f" % v for v in q), " / ".join(sh), "n/a" if nq[0] is None else "%.0f" % nq[0]))
    rows = list(iter_rows(ok, 30))
    nrel = sum(i["n_rel"] for _r, _w, i in rows)
    uh = sum(i.get("unsnap", 0) for _r, _w, i in rows)
    ev_u = [event_stats(list(iter_events(ok, 30, ekey(k, b, 2))))["unsnapped"] for k, b in (("abs", 20), ("rel", 0.1))]
    L.append("  lot readings off the ladder (not snapped within %d%%): %d of %d hang-phase hours; approaches whose closest hour is such a reading (kept in the counts, left out of the ledger): %d at 20 pips, %d at relative 10 percent. "
             "The ladder fits the hang phase because a long basket sits at its deepest knee, where the lot is calibrated; unsnapped hours are the early knees of long ladders, where the margin booked at the order prices drifts with the quote." % (
                 round(100 * SNAP_TOL), uh, sum(i["n"] for _r, _w, i in rows), ev_u[0], ev_u[1]))
    L.append("  share of the way back (1 - d / largest d so far) >= 0.5 / 0.8 / 0.9 / 0.95 over all hang hours: " + " / ".join("%.2f%%" % (100.0 * sum(i["share"][str(x)] for _r, _w, i in rows) / nrel) if nrel else "n/a" for x in SHARE_LEVELS))
    L.append("")
    # ---- approach tables
    def table(age, mult, title):
        L.append(title)
        L.append("  %-12s | hang hours in band (blocks) | approaches (blocks) | MISS / HIT / censored / other | FAILED(7 d) of decided: share [95%% block interval] | cycles with an approach / with a miss" % "band")
        rws = list(iter_rows(ok, age))
        for kind, bands in (("abs", ABS_BANDS), ("rel", REL_FRACS)):
            for bnd in bands:
                key = ekey(kind, bnd, mult)
                evs = list(iter_events(ok, age, key))
                st = event_stats(evs)
                if kind == "abs":
                    hrs = sum(i["le"][str(bnd)] for _r, _w, i in rws)
                    hb = block_count(rws, lambda r, w, i, b=bnd: i["le"][str(b)])
                    hs = "%7d (%d)" % (hrs, hb)
                    label = "<= %g pips" % bnd
                else:
                    hs = "      -"
                    label = "<= %g%% of D" % (100 * bnd)
                sb = share_blocks(evs, lambda r, w, e: (1 if e["f7"] == "failed" else 0, 1 if e["f7"] in ("failed", "ok") else 0))
                L.append("  %-12s | %-27s | %6d (%d)         | %4d / %3d / %3d / %3d         | %-60s | %d / %d" % (
                    label, hs, st["n"], block_count(evs, lambda r, w, e: 1), st["miss"], st["hit"], st["censored"], st["other"], fmt_ci(sb), len(st["cyc"]), len(st["cyc_miss"])))
        L.append("")
    table(30, 2, "3. APPROACHES, hang phase at age >= 30 days, departure at 2 x the band (the headline definition; tight bands are LOWER BOUNDS)")
    table(30, 3, "3b. the same, departure at 3 x the band (sensitivity)")
    table(90, 2, "3c. the same, hang phase at age >= 90 days, departure at 2 x the band (sensitivity)")
    # ---- ledger
    L.append("4. RESCUE LEDGER at the closest hour-end of each approach (age >= 30 days, leave at 2 x; price + carry only; N = whole basket closed now minus waiting, N > 0 = closing was better)")
    L.append("  %-14s %-7s | events with N | N > 0: share [95%% block interval] | sum N | sum N without the largest event | without the largest three | sum R1 / sum R2 | d'1 <= 0 / d'2 <= 0 | partial N1 > 0 / N2 > 0" % ("band", "pair"))
    for label, key in (("<= 20 pips", ekey("abs", 20, 2)), ("<= 50 pips", ekey("abs", 50, 2)), ("<= 100 pips", ekey("abs", 100, 2)), ("<= 10% of D", ekey("rel", 0.1, 2))):
        for sym in sorted(set(r["sym"] for r in ok)) + ["ALL"]:
            sub = ok if sym == "ALL" else [r for r in ok if r["sym"] == sym]
            evs = list(iter_events(sub, 30, key))
            st = event_stats(evs)
            if not st["led"]:
                continue
            vals = [e["led"]["N"] for _r, _w, e in evs if e.get("led") and e["led"]["N"] is not None]
            sb = share_blocks([x for x in evs if x[2].get("led") and x[2]["led"]["N"] is not None], lambda r, w, e: (1 if e["led"]["N"] > 0 else 0, 1))
            n1 = sum(1 for _r, _w, e in evs if e.get("led") and e["led"]["N1"] is not None and e["led"]["N1"] > 0)
            n2 = sum(1 for _r, _w, e in evs if e.get("led") and e["led"]["N2"] is not None and e["led"]["N2"] > 0)
            L.append("  %-14s %-7s | %6d        | %-62s | %9.0f | %9.0f | %9.0f | %8.0f / %-8.0f | %d / %d | %d / %d" % (
                label, sym, st["led"], fmt_ci(sb), st["nsum"], trim_top(vals, 1), trim_top(vals, 3), st["r1"], st["r2"], st["dp1"], st["dp2"], n1, n2))
    L.append("  carry sign of each side (spec): " + "; ".join("%s %s%s" % (sym, "buy %+.2f" % rr["buy"], " sell %+.2f" % rr["sell"]) for sym in sorted(set(r["sym"] for r in ok)) for rr in [next(r for r in ok if r["sym"] == sym)["rates"]]))
    L.append("  Events on a CENSORED cycle (still open at the tape end) wait to an end-mark that favours waiting; the unit of the ledger is the account unit of the document (cent accounts: 100 units = 1 USD).")
    L.append("")
    # ---- H1
    if h1:
        L.extend(h1_lines(h1))
        L.append("")
    # ---- predictions
    fr = frame_summary(ok, h1)
    L.append("6. THE SEVEN PREDICTIONS OF predict_1018nearmiss, scored by their own text (frame: the accepted documents of this run, hang age 30 days, departure at 2 x; the ledger items on the relative-10-percent events; classes %s)" % (",".join(sorted(set(r["cls"] for r in ok))) or "-"))
    L.extend("  " + x for x in score_predictions(fr))
    if fr.get("sum_trim_blocks") is not None:
        L.append("  (5) stricter reading, informational: the sum without the three largest episode BLOCKS per pair is %.1f" % fr["sum_trim_blocks"])
    sbs = [("(1) hours within 100 pips", share_blocks(((r, w, i) for r, w, i in iter_rows(ok, 30)), lambda r, w, i: (i["le"]["100"], i["n"]))),
           ("(2) abs-20 FAILED", share_blocks(iter_events(ok, 30, ekey("abs", 20, 2)), lambda r, w, e: (1 if e["f7"] == "failed" else 0, 1 if e["f7"] in ("failed", "ok") else 0))),
           ("(3) rel-10 FAILED", share_blocks(iter_events(ok, 30, ekey("rel", 0.1, 2)), lambda r, w, e: (1 if e["f7"] == "failed" else 0, 1 if e["f7"] in ("failed", "ok") else 0))),
           ("(4) rel-10 N > 0", share_blocks([x for x in iter_events(ok, 30, ekey("rel", 0.1, 2)) if x[2].get("led") and x[2]["led"]["N"] is not None], lambda r, w, e: (1 if e["led"]["N"] > 0 else 0, 1)))]
    L.append("  block intervals: " + "; ".join("%s %s" % (n, fmt_ci(sb)) for n, sb in sbs))
    L.append("  MISS READING: (1) above 3% says hangs hover near the take more than assumed; (2) FAILED above 15% says a tight-band rescue has victims to rescue; (4) above 35% or (5) positive without the tail says the ledger may carry a lever; (7) below 3 times says the hour-end lower bound was not far off.")
    L.append("")
    L.append("7. TYPED CAVEATS")
    L.append("  ГРАНИЦА КОРПУСА - one price path per window: the twins of one window and pair share it, so the same episodes sit in many documents (7-14 hang cycles per document, a few of them year-long); the counts are descriptive and the intervals are over episode blocks (pair x window x half-year), not documents.")
    L.append("  ГРАНИЦА КОРПУСА - the ledger is retrospective, not a counterfactual: closing a basket rewrites the chain after it (T-343.4); price and carry only (no spread or slippage of the close, no income of the freed side, no floor, no trade count); the real EA has no such rule, every result is a clone-only number (T-243: no MT5 oracle).")
    if h1 and h1.get("verified"):
        L.append("  DEBT, owner T-610 (accept item 3): the H1 pass (section 5) bounds the hour-end bias to the resolution of ONE HOUR on %d accepted documents; the order of events inside an hour needs a tick replay (the engine probe of the decision gate); "
                 "the forward swap uses the July-2026 spec rates (the carry check above prints how far they reproduce the recorded profits)." % h1["verified"])
    else:
        L.append("  DEBT, owner T-610 (accept item 3): the tight-band counts at hour ends are lower bounds until the H1-bar pass (`--h1`) has been run on the whole corpus; the forward swap uses the July-2026 spec rates (the carry check above prints how far they reproduce the recorded profits).")
    return "\n".join(L)


# ----------------------------------------------------------------------------------------------------------------
# the run: documents -> results (cached) -> report; the H1 pass over the same documents
# ----------------------------------------------------------------------------------------------------------------
def _peak_mb() -> float:
    try:
        import psutil
        mi = psutil.Process().memory_info()
        return float(getattr(mi, "peak_wset", mi.rss)) / 1048576.0
    except Exception:                                           # noqa: BLE001 - a missing meter must not stop a run
        return float("nan")


def h1_for_entry(e: dict, res: dict, bars_cache: dict, log=print, hooks: dict = None) -> dict:
    """The H1 pass of one accepted document: bars chosen by the tape's span, the alignment verdict, the approach counts.  A document with no covering bar file is UNVERIFIED (said, not guessed)."""
    hooks = hooks or {}
    doc = (hooks.get("read_doc") or read_doc)(e["path"])
    sym = e["sym"]
    cfg = (hooks.get("cfg") or champion_cfg)(sym)
    cfg.update(doc.get("config_patch") or {})
    geom = dict((s, ladder_of_cfg(cfg, s)) for s in SIDES)
    sd = doc["sides"]
    eps = sd["long"].get("hour_epoch") or sd["short"].get("hour_epoch") or []
    t0, t1 = float(eps[0]), float(eps[-1]) + 3600.0
    path = (hooks.get("find_bars") or find_bar_file)(sym, t0, t1)
    base = {"name": e["key"], "sym": sym, "era": e["era"]}
    if path is None:
        return dict(base, verdict="UNVERIFIED", why="no H1 bar file covers the tape", h1={"align": {}, "cases": 0, "missing": 0, "samples": 0, "bands": {}})
    if path not in bars_cache:
        info = bars_info(path)
        log("[T-610] H1 bars: %s | %d bytes | columns %s | %d rows" % (info["path"], info["size"], ",".join(info["columns"]), info["rows"]))
        bars_cache[path] = load_bars(path)
    spec = (hooks.get("spec") or read_spec)(sym)
    point = float(spec["point"])
    pip = point * 10.0 if int(spec["digits"]) in (3, 5) else point
    h = h1_document(doc, geom, res["pv"]["value"], bars_cache[path], pip, point)
    verdict, why = alignment_verdict(h["align"])
    return dict(base, verdict=verdict, why=why, h1=h, bars=os.path.basename(path))


def h1_run(entries: list, results: list, cache_dir: str = CACHE_DIR, use_cache: bool = True, log=print, hooks: dict = None) -> dict:
    """The H1 pass over the accepted documents (per-document results cached in logs/t610/h1_<key>.json); returns the pooled summary of h1_summary() plus the cross-check against the main results."""
    per, bars_cache, mism = [], {}, 0
    for e, r in zip(entries, results):
        if not r["valid"]["ok"]:
            continue
        st = os.stat(e["path"])
        cache = os.path.join(cache_dir, "h1_" + e["key"] + ".json")
        meta = {"schema": SCHEMA, "params": params_fingerprint(), "src_size": st.st_size, "src_mtime_ns": st.st_mtime_ns, "pv": r["pv"]["value"], "bands": list(H1_BANDS)}
        p = None
        if use_cache and os.path.exists(cache):
            try:
                with io.open(cache, encoding="utf-8") as f:
                    old = json.load(f)
                if old.get("meta") == meta:
                    p = old["result"]
            except (OSError, ValueError):
                p = None
        if p is None:
            t1 = time.time()
            try:
                p = h1_for_entry(e, r, bars_cache, log, hooks)
                os.makedirs(cache_dir, exist_ok=True)
                with io.open(cache + ".tmp", "w", encoding="utf-8", newline="\n") as f:
                    json.dump({"meta": meta, "result": p}, f, separators=(",", ":"))
                os.replace(cache + ".tmp", cache)
            except Exception as ex:                             # noqa: BLE001 - said in the report as UNVERIFIED, not cached
                p = {"name": e["key"], "sym": e["sym"], "era": e["era"], "verdict": "UNVERIFIED", "why": "H1 pass failed: %s: %s" % (type(ex).__name__, str(ex)[:100]),
                     "h1": {"align": {}, "cases": 0, "missing": 0, "samples": 0, "bands": {}}}
            log("[T-610] H1 %s: %s (%.1f s)" % (e["key"], p["verdict"], time.time() - t1))
        main_counts = dict((b, sum(len(info["events"].get(ekey("abs", int(b), 2), ())) for _r, _w, info in iter_rows([r], 30))) for b in p["h1"]["bands"])
        if p["verdict"] == "VERIFIED":
            mism += sum(1 for b, n in main_counts.items() if p["h1"]["bands"][b]["hour"] != n)
        per.append(p)
    out = h1_summary(per)
    out["crosscheck_mismatch"] = mism
    return out


def run(syms, eras, classes, n_per: int = 0, keep_dups: bool = False, cache_dir: str = CACHE_DIR, use_cache: bool = True, do_h1: bool = False, log=print, hooks: dict = None, lister=None) -> tuple:
    """(entries, results, notes, h1): every document of the selection analysed (or read from its cache), in file order."""
    ents, notes = (lister or list_docs)(syms=syms, eras=eras, classes=classes, n_per=n_per, keep_dups=keep_dups)
    results, t0 = [], time.time()
    for i, e in enumerate(ents, 1):
        t1 = time.time()
        try:
            r = doc_result(e, cache_dir, use_cache, True, hooks, log)
        except Exception as ex:                                 # noqa: BLE001 - one odd document must not end a long pass: it is REFUSED in the report, with its reason
            r = _stub(e, "analysis failed: %s: %s" % (type(ex).__name__, str(ex)[:100]))
        results.append(r)
        log("[T-610] %3d/%d %-62s %-8s %5.1f s | peak %5.0f MB | elapsed %5.0f s%s" % (i, len(ents), e["key"][:62], "accepted" if r["valid"]["ok"] else "REFUSED", time.time() - t1, _peak_mb(), time.time() - t0,
                                                                                    "" if r["valid"]["ok"] else " | " + "; ".join(r["valid"]["reasons"])))
    h1 = h1_run(ents, results, cache_dir, use_cache, log, hooks) if do_h1 else None
    return ents, results, notes, h1


def status(syms, eras, classes, n_per: int = 0, keep_dups: bool = False, cache_dir: str = CACHE_DIR, log=print, lister=None) -> dict:
    """Counts of the selected documents by (pair, class, era): listed, cached with a current source and parameters (the geometry is re-checked when the document is read), refused by the gate."""
    ents, notes = (lister or list_docs)(syms=syms, eras=eras, classes=classes, n_per=n_per, keep_dups=keep_dups)
    tab, fp = {}, params_fingerprint()
    for e in ents:
        c = tab.setdefault((e["sym"], e["cls"], e["era"]), {"docs": 0, "cached": 0, "refused": 0})
        c["docs"] += 1
        cache = os.path.join(cache_dir, e["key"] + ".json")
        if os.path.exists(cache):
            try:
                with io.open(cache, encoding="utf-8") as f:
                    old = json.load(f)
                st = os.stat(e["path"])
                m = old.get("meta", {})
                if m.get("schema") == SCHEMA and m.get("params") == fp and m.get("src_size") == st.st_size and m.get("src_mtime_ns") == st.st_mtime_ns:
                    c["cached"] += 1
                    c["refused"] += 0 if old["result"]["valid"]["ok"] else 1
            except (OSError, ValueError, KeyError):
                pass
    for (sym, cls, era), c in sorted(tab.items()):
        log("[T-610] status %-7s %-8s %-6s: %3d documents, %3d cached, %d refused by the gate" % (sym, cls, era, c["docs"], c["cached"], c["refused"]))
    log("[T-610] status: %d documents in the selection, %d cached, %d notes" % (len(ents), sum(c["cached"] for c in tab.values()), len(notes)))
    return tab


# ----------------------------------------------------------------------------------------------------------------
# the identity on the prototype document
# ----------------------------------------------------------------------------------------------------------------
def _days_buckets(evs: list) -> tuple:
    """(within 1 day, 1-7 days, over 7 days) of the wait from the closest hour-end to the close (an open cycle: to the tape end)."""
    v = [(e["days"] if e["days"] is not None else e["rem"]) for _r, _w, e in evs]
    return sum(1 for x in v if x <= 1), sum(1 for x in v if 1 < x <= 7), sum(1 for x in v if x > 7)


def prototype_numbers(r: dict) -> dict:
    """The scout's headline numbers read off one result."""
    rows = list(iter_rows([r], 30))
    hh = sum(i["n"] for _r, _w, i in rows)
    q = hist_quantiles(merge_hist([r], "d", 30), (0.01, 0.05, 0.10, 0.25, 0.50))
    out = {"cycles": r["cycles"]["total"], "open": r["cycles"]["open"], "samples": r["samples"], "h30": r["cycles"]["hang"]["30"], "h90": r["cycles"]["hang"]["90"], "h180": r["cycles"]["hang"]["180"],
           "h365": r["cycles"]["hang"]["365"], "h_open": r["cycles"]["hang_open"], "hang_cycle_samples": r["hang_cycle_samples"], "hang_hours": hh, "pv": r["pv"]["value"], "pv_n": r["pv"]["n"],
           "nb_median": hist_quantiles(merge_hist([r], "nb", 30), (0.5,))[0], "snapped_pct": 100.0 * r["snapped"] / r["samples"], "breach": r["breach"]}
    for nm, v in zip(("d_p1", "d_p5", "d_p10", "d_p25", "d_p50"), q):
        out[nm] = v
    for x in (30, 50, 100, 200):
        out["share_le%d" % x] = 100.0 * sum(i["le"][str(x)] for _r, _w, i in rows) / hh
    for x, nm in zip(SHARE_LEVELS, ("s50", "s80", "s90", "s95")):
        out[nm] = sum(i["share"][str(x)] for _r, _w, i in rows)
    for kind, bands in (("abs", (5, 10, 20, 30, 50, 100)), ("rel", REL_FRACS)):
        for b in bands:
            for mult in (2, 3):
                st = event_stats(list(iter_events([r], 30, ekey(kind, b, mult))))
                tag = "%s%g_x%d" % (kind, b, mult)
                out[tag + "_app"], out[tag + "_miss"], out[tag + "_cyc"], out[tag + "_cycmiss"] = st["n"], st["miss"], len(st["cyc"]), len(st["cyc_miss"])
                if kind == "abs":
                    out[tag + "_hours"] = sum(i["le"][str(b)] for _r, _w, i in rows)
    for tag, key in (("abs20", ekey("abs", 20, 2)), ("rel10", ekey("rel", 0.1, 2)), ("abs10", ekey("abs", 10, 2))):
        evs = list(iter_events([r], 30, key))
        st = event_stats(evs)
        out[tag + "_led"], out[tag + "_npos"], out[tag + "_sumN"], out[tag + "_R1"], out[tag + "_R2"], out[tag + "_dp1"], out[tag + "_dp2"] = st["led"], st["npos"], st["nsum"], st["r1"], st["r2"], st["dp1"], st["dp2"]
        out[tag + "_d1"], out[tag + "_d17"], out[tag + "_d7"] = _days_buckets(evs)
        out[tag + "_failed"] = st["failed"]
    ev10 = [e for _r, _w, e in iter_events([r], 30, ekey("abs", 10, 2))]
    if ev10 and ev10[0].get("led"):
        led = ev10[0]["led"]
        out["ev10_F"], out["ev10_short"], out["ev10_R1"], out["ev10_R2"], out["ev10_dp1"], out["ev10_N"] = led["F"], led["short"], led["R1"], led["R2"], led["dp1"], led["N"]
    st90 = event_stats(list(iter_events([r], 90, ekey("rel", 0.1, 2))))
    out["rel10_a90_n"], out["rel10_a90_npos"], out["rel10_a90_sumN"] = st90["n"], st90["npos"], st90["nsum"]
    st90a = event_stats(list(iter_events([r], 90, ekey("abs", 20, 2))))
    out["abs20_a90_hours"], out["abs20_a90_app"], out["abs20_a90_miss"] = sum(i["le"]["20"] for _r, _w, i in iter_rows([r], 90)), st90a["n"], st90a["miss"]
    for s, nm in (("buy", "pre_buy"), ("sell", "pre_sell")):
        v = sorted(r["pre_close"][s])
        out[nm + "_n"] = len(v)
        if v:
            qq = np.percentile(np.asarray(v), [5, 50])
            out[nm + "_p5"], out[nm + "_p50"] = float(qq[0]), float(qq[1])
    return out


# (key, label, the scout's value, tolerance, note)
PROTOTYPE_FACTS = [
    ("cycles", "cycle rows", 592, 0, ""), ("open", "cycles open at the tape end", 2, 0, ""), ("samples", "live hour-end samples (both sides)", 56330, 0, ""),
    ("h30", "hang cycles, life >= 30 d", 9, 0, ""), ("h90", ">= 90 d", 4, 0, ""), ("h180", ">= 180 d", 4, 0, ""), ("h365", ">= 365 d", 3, 0, ""), ("h_open", "hang cycles still open (censored)", 2, 0, ""),
    ("hang_cycle_samples", "live hour-ends held by the hang cycles (whole life)", 43977, 0, ""), ("hang_hours", "hang-phase hours (age >= 30 d)", 39391, 0, ""),
    ("pv", "pip value, units per lot-pip", 9.6341, 0.00005, "the scout's rule (buy side only, its take is constant) and this one (sides with a constant take) coincide here"), ("pv_n", "short TP cycles behind the pip value", 313, 0, ""),
    ("snapped_pct", "share of live hours snapped to a ladder step, percent (the scout: buy 99.96, sell 99.95)", 99.96, 0.01, "the scout printed it per side, this is the pooled share"),
    ("breach", "live hour-ends above the take outside hour-end 00", 0, 0, ""),
    ("nb_median", "median distance to the break-even, pips", 873, 1.0, "1-pip histogram bins, linear inside a bin"),
    ("d_p1", "distance to the take p1, pips", 95, 1.0, "histogram"), ("d_p5", "p5", 240, 1.0, "histogram"), ("d_p10", "p10", 342, 1.0, "histogram"), ("d_p25", "p25", 561, 1.0, "histogram"), ("d_p50", "median", 886, 1.0, "histogram"),
    ("share_le30", "share of hang hours within 30 pips, percent", 0.09, 0.005, ""), ("share_le50", "within 50", 0.30, 0.005, ""), ("share_le100", "within 100", 1.10, 0.005, ""), ("share_le200", "within 200", 3.40, 0.005, ""),
    ("abs5_x2_hours", "hours in band <= 5", 0, 0, ""), ("abs10_x2_hours", "hours in band <= 10", 1, 0, ""), ("abs20_x2_hours", "hours in band <= 20", 14, 0, ""),
    ("abs5_x2_app", "approaches <= 5 (leave 2x)", 0, 0, ""), ("abs10_x2_app", "approaches <= 10", 1, 0, ""), ("abs20_x2_app", "approaches <= 20", 9, 0, ""),
    ("abs5_x2_miss", "misses <= 5", 0, 0, ""), ("abs10_x2_miss", "misses <= 10", 1, 0, ""), ("abs20_x2_miss", "misses <= 20", 7, 0, ""),
    ("abs20_x2_cyc", "cycles with an approach <= 20", 5, 0, ""), ("abs20_x2_cycmiss", "cycles with a miss <= 20", 4, 0, ""),
    ("abs20_x3_app", "approaches <= 20, leave at 3x", 8, 0, ""), ("abs20_x3_miss", "misses <= 20, leave at 3x", 4, 0, ""),
    ("abs30_x2_hours", "hours <= 30", 36, 0, ""), ("abs30_x2_app", "approaches <= 30", 9, 0, ""), ("abs30_x2_miss", "misses <= 30", 4, 0, ""), ("abs30_x2_cyc", "cycles <= 30", 5, 0, ""),
    ("abs50_x2_hours", "hours <= 50", 119, 0, ""), ("abs50_x2_app", "approaches <= 50", 9, 0, ""), ("abs50_x2_miss", "misses <= 50", 2, 0, ""), ("abs50_x2_cyc", "cycles <= 50", 7, 0, ""),
    ("abs100_x2_hours", "hours <= 100", 434, 0, ""), ("abs100_x2_app", "approaches <= 100", 13, 0, ""), ("abs100_x2_miss", "misses <= 100", 6, 0, ""), ("abs100_x2_cyc", "cycles <= 100", 8, 0, ""),
    ("abs20_a90_hours", "age >= 90 d: hours <= 20", 5, 0, ""), ("abs20_a90_app", "age >= 90 d: approaches <= 20", 1, 0, ""), ("abs20_a90_miss", "age >= 90 d: misses <= 20", 1, 0, ""),
    ("rel0.05_x2_app", "relative 5 percent: approaches", 10, 0, ""), ("rel0.05_x2_miss", "misses", 6, 0, ""), ("rel0.05_x2_cyc", "cycles", 5, 0, ""),
    ("rel0.1_x2_app", "relative 10 percent: approaches", 14, 0, ""), ("rel0.1_x2_miss", "misses", 7, 0, ""), ("rel0.1_x2_cyc", "cycles", 7, 0, ""),
    ("rel0.2_x2_app", "relative 20 percent: approaches", 12, 0, ""), ("rel0.2_x2_miss", "misses", 5, 0, ""), ("rel0.2_x2_cyc", "cycles", 7, 0, ""),
    ("s50", "hours with share of the way back >= 0.5", 9015, 0, ""), ("s80", ">= 0.8", 2665, 0, ""), ("s90", ">= 0.9", 527, 0, ""), ("s95", ">= 0.95", 111, 0, ""),
    ("pre_buy_n", "buy TP closes with a live pre-close sample", 387, 0, ""), ("pre_buy_p5", "buy: d at the last hour-end before the close, p5", 5.2, 0.06, ""), ("pre_buy_p50", "median", 22.7, 0.06, ""),
    ("pre_sell_n", "sell TP closes with a live pre-close sample", 130, 0, ""), ("pre_sell_p5", "sell: p5", 4.3, 0.06, ""), ("pre_sell_p50", "median", 16.9, 0.06, ""),
    ("abs20_led", "ledger events <= 20", 9, 0, ""), ("abs20_npos", "closing now beat waiting", 0, 0, ""), ("abs20_sumN", "sum of N, units", -363, 0.6, "the scout printed it rounded"),
    ("abs20_R1", "sum of R1", 264, 0.6, ""), ("abs20_R2", "sum of R2", 508, 0.6, ""), ("abs20_dp1", "d'1 <= 0", 2, 0, ""), ("abs20_dp2", "d'2 <= 0", 9, 0, ""),
    ("abs20_d1", "<= 20: closed within 1 day of the closest hour", 4, 0, ""), ("abs20_d17", "in 1-7 days", 5, 0, ""), ("abs20_d7", "over 7 days", 0, 0, ""),
    ("rel10_led", "ledger events relative 10 percent", 14, 0, ""), ("rel10_npos", "closing now beat waiting", 2, 0, ""), ("rel10_sumN", "sum of N", -552, 0.6, ""), ("rel10_R1", "sum of R1", 1305, 0.6, ""),
    ("rel10_R2", "sum of R2", 2578, 0.6, ""), ("rel10_d1", "relative 10: within 1 day", 5, 0, ""), ("rel10_d17", "1-7 days", 4, 0, ""), ("rel10_d7", "over 7 days", 5, 0, ""), ("rel10_failed", "FAILED(7 d)", 5, 0, ""),
    ("rel10_a90_n", "relative 10, age >= 90 d: events", 7, 0, ""), ("rel10_a90_npos", "closing now better", 2, 0, ""), ("rel10_a90_sumN", "sum of N", -189, 0.6, ""),
    ("ev10_F", "the one event <= 10 pips: F_now", 81.7, 0.06, ""), ("ev10_short", "shortfall against the take", 29.3, 0.06, ""), ("ev10_R1", "R1", 30.0, 0.06, ""), ("ev10_R2", "R2", 57.9, 0.06, ""),
    ("ev10_dp1", "d'1", -1.4, 0.06, ""), ("ev10_N", "N", -28.8, 0.06, ""),
]


def check_prototype(path: str = PROTO_DOC, log=print, hooks: dict = None) -> int:
    """The identity on the data scout's document: every number the scout quoted, the instrument's value, the difference and the note.  0 when every row is within its tolerance; 2 when the document is absent (skipped)."""
    if not os.path.exists(path):
        log("[T-610] --check-prototype SKIPPED: %s is absent (the identity needs the real document)" % path)
        return 2
    sym = "EURCAD"
    e = {"path": path, "file": os.path.basename(path), "sym": sym, "arm": "f_13b857df", "cls": "fresh", "era": "early", "window": ERA_WINDOW["early"], "key": os.path.basename(path)[:-len(".json.gz")]}
    t0 = time.time()
    r = doc_result(e, use_cache=False, write_cache=False, hooks=hooks)
    log("[T-610] prototype document analysed in %.1f s, peak %.0f MB; pip value %.4f from %d short TP cycles (%s); all-sides value %.4f (%d cycles)" % (
        time.time() - t0, _peak_mb(), r["pv"]["value"], r["pv"]["n"], r["pv"]["method"], r["pv"]["all_value"], r["pv"]["all_n"]))
    num = prototype_numbers(r)
    bad = 0
    log("%-72s | %12s | %12s | %9s | %s" % ("quantity", "scout", "instrument", "diff", "note"))
    for key, label, want, tol, note in PROTOTYPE_FACTS:
        got = num.get(key)
        if got is None:
            log("%-72s | %12s | %12s | %9s | MISSING" % (label[:72], want, "n/a", "-"))
            bad += 1
            continue
        diff = got - want
        within = abs(diff) <= tol + 1e-9
        bad += 0 if within else 1
        log("%-72s | %12s | %12s | %9s | %s" % (label[:72], ("%g" % want), ("%.4f" % got if isinstance(got, float) else "%d" % got), ("%+.4f" % diff if isinstance(got, float) else "%+d" % diff), ("OK " if within else "OUT ") + note))
    # the config the twin ran: champion card + the document's patch against the T-601 unit config built from the candidate file
    try:
        import t601_arms as A
        with io.open(FRESH_PATH % sym, encoding="utf-8") as f:
            patch = json.load(f)["patch"]["f_13b857df"]
        doc = read_doc(path)
        cfg = champion_cfg(sym)
        cfg.update(doc.get("config_patch") or {})
        same = cfg == A.unit_config(sym, patch)
        log("config check: champion card + the document's config_patch %s t601_arms.unit_config(champion + the f_13b857df patch of logs/t509/fresh_EURCAD.json + use_adx_gate False)" % ("EQUALS" if same else "DIFFERS FROM"))
        bad += 0 if same else 1
    except Exception as ex:                                     # noqa: BLE001
        log("config check skipped (%s)" % (str(ex)[:100],))
    log("IDENTITY: %d of %d rows within tolerance%s" % (len(PROTOTYPE_FACTS) - bad, len(PROTOTYPE_FACTS), "" if not bad else "; %d rows OUT or MISSING" % bad))
    return 0 if not bad else 1


# ----------------------------------------------------------------------------------------------------------------
# self-test: a SYNTHETIC document whose basket is known by hand, and the pure functions on boundary values
# ----------------------------------------------------------------------------------------------------------------
_EP0 = 1299974400                 # 2011-03-13 00:00 (a multiple of 86400: the hour-end of sample i is labelled 00 when (i + 1) % 24 == 0)
_PVS = 10.0                       # account units per lot-pip of the synthetic document
_N_H = 1500
_CFG = {   # BUY: lots 0.02 0.02 0.04 0.08 0.16 (cum 0.02 0.04 0.08 0.16 0.32), steps 10 12 14 16 (offsets 0 10 22 36 52), take 20 20 18 16 14; SELL: three knees of 0.01, steps 8 8, constant take 25
    "max_open_orders_base_buy": 5, "lots_base_buy": 0.02, "mult_start_base_buy": 3, "multi_lots_factor_base_buy": 2.0, "mult_stop_base_buy": 0, "max_lot_base_buy": 0.0,
    "grid_step_base_pips_buy": 10, "grid_add_pips_base_buy": 2, "grid_level_base_buy": 3, "grid_level2_start_base_buy": 0, "take_proffit_base_pips_buy": 20, "take_proffit_level1_base_buy": 3,
    "take_proffit_level1_corr_base_buy": -2,
    "max_open_orders_base_sell": 3, "lots_base_sell": 0.01, "mult_start_base_sell": 0, "max_lot_base_sell": 0.0, "grid_step_base_pips_sell": 8, "grid_add_pips_base_sell": 0, "grid_level_base_sell": 0,
    "grid_level2_start_base_sell": 0, "take_proffit_base_pips_sell": 25, "take_proffit_level1_base_sell": 0}
_B_HANG = {729: 500.0, 730: 18.0, 734: 35.0, 735: 12.0, 736: 41.0, 738: 29.0, 739: 15.0, 740: 19.0, 741: 45.0, 900: 70.0, 901: 60.0, 902: 75.0, 1098: 60.0, 1099: 17.0, 1100: 8.0}
_S_HANG = {1210: 40.0, 1211: 22.0, 1212: 90.0, 1213: 130.0, 1330: 45.0, 1331: 40.0, 1332: 130.0, 1340: 45.0, 1341: 38.0, 1342: 140.0,
           1490: 45.0, 1491: 29.0, 1492: 26.0, 1493: 22.0, 1494: 19.0, 1495: 18.0, 1496: 17.0, 1497: 16.0, 1498: 15.0, 1499: 14.0}
_B_CLOSE = _EP0 + 1101.5 * 3600   # the buy basket closes at its take half an hour into hour 1101: that hour belongs to the successor basket


def _iso(ep: float) -> str:
    sec = int(ep // 1)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(sec)) + ".%06d" % int(round((ep - sec) * 1e6))


def _synth_doc() -> dict:
    """The synthetic document (1500 hours).  BUY basket B1 (hang): opens exactly on an hour boundary (hour 9 ends there), grows to 5 knees by hour 50, deep (d ~ 300-500) with a peak of 800 at hour 400, a
    no-tick gap, a placeholder hour and approaches in the hang phase as listed in _B_HANG; it closes at its take 30 minutes into hour 1101, whose floating belongs to the successor B2.  SELL basket S1 opens
    mid-hour on day 20 and is still open at the tape end (censored); its approaches are in _S_HANG.  Sell short TP cycles carry the pip value (10.0) and decoys (a 2-day cycle, a non-TP close); three buy decoys
    with an absurd ratio test the side choice."""
    n = _N_H
    C_b, T_b = [0.02, 0.04, 0.08, 0.16, 0.32], [20, 20, 18, 16, 14]
    C_s, T_s = [0.01, 0.02, 0.03], [25, 25, 25]
    sides = dict((k, {"hour_epoch": [_EP0 + 3600 * i for i in range(n)], "floating_close": [None] * n, "floating_min": [None] * n, "margin_close": [0.0] * n}) for k in ("long", "short"))

    def put(key, i, d, k, C, T, mu, noise=1.0, fl=True):
        if fl:
            sides[key]["floating_close"][i] = _PVS * C[k - 1] * (T[k - 1] - d)
            sides[key]["floating_min"][i] = sides[key]["floating_close"][i]
        sides[key]["margin_close"][i] = mu * C[k - 1] * noise
    for i in range(10, 1101):                                    # B1
        k = 1 if i < 20 else 2 if i < 30 else 3 if i < 40 else 4 if i < 50 else 5
        d = _B_HANG.get(i, 500.0 + (i % 7) if i >= 729 else 300.0 + (i % 7))
        if i == 400:
            d = 800.0
        if i in (311, 335):                                      # hour-ends 312 and 336 hours after the start: labelled 00 (the daily trade-closed window)
            d = -5.0
        if i == 312:
            d = -7.0
        noise = 1.06 if i == 45 else 1.029 if i == 46 else 1.0
        put("long", i, d, k, C_b, T_b, 1000.0, noise, fl=not (i in (100, 101, 102, 731, 732, 733, 737)))
        if i == 737:
            sides["long"]["floating_close"][i] = 0.0             # a PLACEHOLDER: floating exactly 0.0 while the margin is held
            sides["long"]["floating_min"][i] = 0.0
    for i in range(1101, n):                                     # B2, the successor: its first hour is the hour that contains B1's close
        put("long", i, 15.0 if i == 1101 else 250.0, 1, C_b, T_b, 1000.0)
    for i in range(480, n):                                      # S1
        k = 1 if i < 501 else 2 if i < 521 else 3
        put("short", i, _S_HANG.get(i, 514.0), k, C_s, T_s, 5000.0)
    cyc = []

    def add(direction, o, c, levels, profit, reason="tp", closed=True):
        cyc.append({"direction": direction, "levels": levels, "open_time": _iso(o), "close_time": _iso(c) if closed else None, "lifetime_hours": ((c if closed else _EP0 + n * 3600) - o) / 3600.0,
                    "profit": profit, "closed": closed, "close_reason": reason if closed else None})
    for j, o in enumerate((_EP0 + 2 * 3600 + 600, _EP0 + 2 * 3600 + 1800, _EP0 + 2 * 3600 + 2400)):     # buy decoys: ratio 30 at the first knee
        add(1, o, o + 3600, 1, 30.0 * 0.02 * 20)
    add(1, _EP0 + 10 * 3600, _B_CLOSE, 5, 40.0)
    add(1, _B_CLOSE, 0, 1, 0.0, closed=False)
    for j, (lv, ratio) in enumerate(((1, 10.0), (2, 10.0), (3, 10.5), (1, 9.9), (2, 10.0))):         # sell short TP cycles: profit = ratio x C x take
        o = _EP0 + (3 + 4 * j) * 3600 + 300
        add(-1, o, o + 2 * 3600, lv, ratio * C_s[lv - 1] * 25.0)
    add(-1, _EP0 + 300 * 3600, _EP0 + 348 * 3600, 1, 7.5)                                            # a 2-day TP cycle at ratio 30: not 'shorter than a day'
    add(-1, _EP0 + 360 * 3600, _EP0 + 361 * 3600, 1, -4.0, reason="riskoff")                         # not a TP close
    add(-1, _EP0 + 400 * 3600, _EP0 + 424 * 3600, 1, 7.5)                                            # a TP cycle of EXACTLY one day at ratio 30: 'shorter than a day' leaves it out
    add(-1, _EP0 + 480.5 * 3600, 0, 3, 0.0, closed=False)                                            # S1
    return {"symbol": "SYN", "window": ["2011-03-13", "2011-05-15"], "config_patch": {}, "sides": sides, "cycles_raw": cyc}


def _synth_geom() -> dict:
    return dict((s, ladder_of_cfg(_CFG, s)) for s in SIDES)


def _t_pure(check, near) -> None:
    # ---- time and ladders
    check(epoch_of("2011-03-13T00:00:00") == 1299974400.0 and near(epoch_of("2011-03-13T00:00:01.500000000"), 1299974401.5) and epoch_of(None) is None and near(epoch_of("2010-05-20T00:05:00.753000000"), 1274313600 + 300.753),
          "epoch_of reads the document's stamps (whole seconds, nine fractional digits, None)")
    check(halfyear_of("2011-06-30T23:59:59") == (2011, 1) and halfyear_of("2011-07-01T00:00:00") == (2011, 2) and halfyear_of("2012-01-01T00:00:00") == (2012, 1), "the half-year block of an open stamp")
    lad = make_ladder([1, 2, 1], [5, 7], [3, 2, 1])
    check(lad["cum"] == [1.0, 3.0, 4.0] and lad["offs"] == [0.0, 5.0, 12.0] and lad["take"] == [3.0, 2.0, 1.0], "make_ladder: cumulative lots, adverse offsets, take: %r" % (lad,))
    try:
        make_ladder([1, 2], [5, 7], [3, 2])
        check(False, "make_ladder refuses arrays of the wrong length")
    except ValueError:
        pass
    g = _synth_geom()
    check(g["buy"]["lots"] == [0.02, 0.02, 0.04, 0.08, 0.16] and g["buy"]["cum"] == [0.02, 0.04, 0.08, 0.16, 0.32] and g["buy"]["offs"] == [0, 10, 22, 36, 52] and g["buy"]["take"] == [20, 20, 18, 16, 14],
          "ladder_of_cfg(buy) is the hand ladder: %r" % (g["buy"],))
    check(g["sell"]["lots"] == [0.01, 0.01, 0.01] and g["sell"]["offs"] == [0, 8, 16] and g["sell"]["take"] == [25, 25, 25], "ladder_of_cfg(sell) is the hand ladder: %r" % (g["sell"],))
    check(geom_fingerprint(g) == geom_fingerprint(_synth_geom()) and geom_fingerprint(g) != geom_fingerprint(dict(g, buy=make_ladder([1, 1], [5], [3, 3]))), "the geometry fingerprint tells two ladders apart")
    spec = {"swap_mode": 1, "point": 1e-05, "digits": 5, "swap_long": -6.2, "swap_short": -4.5}
    r = carry_rates(spec)
    check(near(r["buy"], -0.62) and near(r["sell"], -0.45), "carry_rates: 5-digit pair, ten points a pip: %r" % (r,))
    r = carry_rates({"swap_mode": 1, "point": 0.001, "digits": 3, "swap_long": 7.0, "swap_short": -22.3})
    check(near(r["buy"], 0.7) and near(r["sell"], -2.23), "carry_rates: a JPY pair earns on the long side: %r" % (r,))
    r = carry_rates({"swap_mode": 1, "point": 0.0001, "digits": 4, "swap_long": 3.0, "swap_short": -1.0})
    check(near(r["buy"], 3.0) and near(r["sell"], -1.0), "carry_rates: a 4-digit pair has pip = point: %r" % (r,))
    try:
        carry_rates(dict(spec, swap_mode=2))
        check(False, "carry_rates refuses a swap mode that is not points")
    except ValueError:
        pass
    # ---- snapping, boundaries on exactly representable numbers
    k, L, good, dev = snap_lots([1.0, 2.125, 2.2, 3.1, 4.0], [1.0, 2.0, 4.0], tol=0.0625)
    check(list(k) == [1, 2, 2, 3, 3] and list(good) == [True, True, False, False, True] and near(float(L[2]), 2.2) and near(float(L[1]), 2.0) and near(float(L[3]), 3.1), "snap_lots: %r %r %r" % (list(k), list(good), list(L)))
    k, L, good, dev = snap_lots([1.029, 1.031], [1.0])
    check(list(good) == [True, False], "snap_lots: the default tolerance is 3 percent: 2.9 snaps, 3.1 does not")
    # ---- FAILED(7 d) at the boundary, closed and open cycles
    check([classify_outcome(True, x, None) for x in (6.99, 7.0, 7.01)] == ["ok", "ok", "failed"], "FAILED(7 d), closed: 6.99 and 7.0 days are in time, 7.01 is not")
    check([classify_outcome(False, None, x) for x in (6.99, 7.0, 7.01)] == ["censored", "failed", "failed"], "FAILED(7 d), open: the tape must have run the full 7 days past the hour-end")
    # ---- approach runs: hysteresis, boundaries, first, unresolved end
    d = [500.0, 18.0, 35.0, 12.0, 41.0, 30.0, 15.0, 19.0, 45.0, 60.0]
    check(abs_runs(d, 0, 20.0, 40.0) == [(1, 4, 3), (6, 8, 6)], "abs_runs: two approaches, each ended by a departure, closest hour of each: %r" % (abs_runs(d, 0, 20.0, 40.0),))
    check(abs_runs([18.0, 35.0, 18.0, 45.0], 0, 20.0, 40.0) == [(0, 3, 0)], "abs_runs: d between the band and the departure level keeps ONE approach, the tie keeps the first closest hour")
    check(abs_runs([20.0, 41.0], 0, 20.0, 40.0) == [(0, 1, 0)] and abs_runs([19.0, 40.0], 0, 20.0, 40.0) == [(0, 1, 0)], "abs_runs: d == band enters, d == departure level leaves")
    check(abs_runs([19.0, 39.0, 40.0, 19.0], 0, 20.0, 40.0) == [(0, 2, 0), (3, None, 3)], "abs_runs: a run still going at the end has no end")
    check(abs_runs([5.0, 5.0, 30.0, 5.0], 2, 10.0, 20.0) == [(3, None, 3)], "abs_runs: samples before `first` (the hang phase) are not read")
    check(abs_runs([10.0, 50.0], 0, 10.0, 20.0) == [(0, 1, 0)] and abs_runs([50.0, 60.0], 0, 10.0, 20.0) == [], "abs_runs: departure on the next hour, and no approach at all")
    check(rel_runs([100.0, 50.0, 120.0, 150.0], [100.0, 100.0, 150.0, 150.0], 0, 0.5, 1.0) == [(1, 3, 1)], "rel_runs: d == f x D enters, the departure level follows the CURRENT D (120 < 150 stays, 150 leaves): %r" % (rel_runs([100.0, 50.0, 120.0, 150.0], [100.0, 100.0, 150.0, 150.0], 0, 0.5, 1.0),))
    check(rel_runs([10.0, 4.0, 3.0], [10.0, 10.0, 10.0], 0, 0.5, 1.0) == [(1, None, 2)] and rel_runs([0.0, 0.0], [0.0, 0.0], 0, 0.5, 1.0) == [], "rel_runs: unresolved run; D <= 0 is skipped")
    check(ekey("abs", 20, 2) == "abs:20:2" and ekey("rel", 0.1, 3) == "rel:0.1:3", "ekey")
    # ---- the ledger by hand (k = 5, b = 6 pips: d = 8; days 10; mean lots 0.32; pip value 10)
    led = rescue_ledger(5, 6.0, g["buy"], _PVS)
    check(near(led["obar"], 38.375) and near(led["F"], 19.2) and all(near(a, b, 1e-9) for a, b in zip(led["pnl"], [-6.475, -4.475, -4.15, 2.9, 31.4])), "ledger: obar, F and the PnL of each order: %r" % (led,))
    check(near(led["R1"], 6.475) and near(led["R2"], 10.95) and near(led["dp1"], 7.441667, 1e-5) and near(led["dp2"], 7.232143, 1e-5) and led["order"][:2] == [0, 1], "ledger: R1, R2, d'1, d'2, the two worst: %r" % (led,))
    cw = close_vs_wait(led, g["buy"], _PVS, -0.62, 44.8, 14.0, 5, 10.0, 0.32)
    check(near(cw["N"], -5.76) and near(cw["fwd"], -19.84) and near(cw["W"], 24.96) and near(cw["N1"], -0.36) and near(cw["N2"], -0.72), "close_vs_wait, negative carry, 10 days: %r" % (cw,))
    check(near(close_vs_wait(led, g["buy"], _PVS, 0.5, 44.8, 14.0, 5, 10.0, 0.32)["N"], -41.6), "close_vs_wait, positive carry: waiting earns the swap, N = -41.6")
    check(near(close_vs_wait(led, g["buy"], _PVS, -0.62, 44.8, 14.0, 5, 100.0, 0.32)["N"], 172.8), "close_vs_wait, negative carry and a 100-day wait: closing now is better, N = +172.8")
    led2 = rescue_ledger(5, 13.5, g["buy"], _PVS)
    cw2 = close_vs_wait(led2, g["buy"], _PVS, -0.62, 44.8, 14.0, 5, 10.0, 0.32)
    check(led2["dp1"] <= 0 and near(cw2["N1"], cw2["N"]) and near(cw2["N"], 18.24), "a remainder with d' <= 0 closes at once: the partial variant equals the whole close (N = 18.24): %r" % (cw2,))
    led3 = rescue_ledger(3, 11.0, g["sell"], _PVS)
    check(near(led3["R1"], 0.0) and near(led3["R2"], 0.0) and near(led3["dp1"], 10.0) and near(led3["dp2"], 6.0), "orders in profit are no loss: R1 = R2 = 0 on a basket whose every order is up: %r" % (led3,))
    l1, l2 = rescue_ledger(2, 5.0, g["buy"], _PVS), rescue_ledger(1, 5.0, g["buy"], _PVS)
    check(l1["R1"] is not None and l1["R2"] is None and l2["R1"] is None and l2["dp1"] is None, "a basket of m orders or fewer has no m-order rescue")
    # ---- one event by hand: FAILED(7 d) at 6.99 / 7.0 / 7.01 days, an unsnapped closest hour, a non-TP close, an open cycle
    ser = {"t": np.array([1000.0, 2000.0, 3000.0]), "d": np.array([50.0, 10.0, 60.0]), "D": np.array([50.0, 50.0, 60.0]), "k": np.array([5, 5, 5]), "L": np.array([0.32, 0.32, 0.32]),
           "b": np.array([-36.0, 4.0, -46.0]), "fl": np.array([-115.2, 12.8, -147.2]), "good": np.array([True, True, True])}
    base = {"closed": True, "reason": "tp", "levels": 5, "side": "buy", "cl": None}
    evs = [make_event((1, 2, 1), dict(base, cl=2000.0 + x * 86400.0), ser, g["buy"], _PVS, -0.62, 1e9) for x in (6.99, 7.0, 7.01)]
    check([e["f7"] for e in evs] == ["ok", "ok", "failed"] and [e["end"] for e in evs] == ["miss"] * 3 and near(evs[2]["days"], 7.01, 1e-9), "make_event: FAILED(7 d) is days > 7 from the closest hour-end: %r" % ([e["f7"] for e in evs],))
    e = make_event((1, None, 1), dict(base, cl=3000.0 + 3600.0), ser, g["buy"], _PVS, -0.62, 1e9)
    check(e["end"] == "hit" and e["n"] == 2 and e["k"] == 5 and near(e["d"], 10.0) and near(e["D"], 50.0) and near(e["dmax_after"], 60.0) and near(e["led"]["F"], 12.8) and near(e["b"], 4.0), "make_event: a run into the TP close is a HIT of two hours: %r" % (e,))
    e = make_event((1, None, 1), dict(base, reason="riskoff", cl=5000.0), ser, g["buy"], _PVS, -0.62, 1e9)
    check(e["end"] == "other" and e["led"]["N"] is None and e["led"]["R1"] is not None, "make_event: a cycle closed for another reason has no wait value (N None) but still a rescue cost")
    e = make_event((1, 2, 2), dict(base, cl=4000.0), dict(ser, good=np.array([True, True, False])), g["buy"], _PVS, -0.62, 1e9)
    check(e["unsnapped"] and e["led"] is None and e["end"] == "miss", "make_event: an unsnapped closest hour carries no ledger")
    op = dict(base, closed=False, reason=None, cl=None)
    e7 = make_event((1, 2, 1), op, ser, g["buy"], _PVS, -0.62, 2000.0 + 7.0 * 86400.0)
    e6 = make_event((1, 2, 1), op, ser, g["buy"], _PVS, -0.62, 2000.0 + 6.99 * 86400.0)
    check(e7["f7"] == "failed" and e6["f7"] == "censored" and e7["led"]["cens"] and e7["days"] is None and near(e7["rem"], 7.0), "make_event: an open cycle with exactly 7 days of tape past the hour-end is FAILED, with 6.99 it is censored")
    eo = make_event((1, None, 1), op, ser, g["buy"], _PVS, -0.62, 3000.0)
    check(eo["end"] == "censored" and near(eo["led"]["fwd"], -1.984 * 1000.0 / 86400.0, 1e-9) and near(eo["led"]["N"], 160.0 + 1.984 * 1000.0 / 86400.0, 1e-9),
          "make_event: an open cycle waits to its end-mark floating (-147.2 at the last live sample): N = 12.8 + 147.2 + the forward swap of 1000 seconds: %r" % (eo["led"],))
    # ---- the pip value from short TP cycles
    doc = _synth_doc()
    cycles = parse_cycles(doc, _EP0 + _N_H * 3600.0)
    pvi = implied_pv(cycles, g, min_n=5)
    check(near(pvi["value"], 10.0, 1e-9) and pvi["n"] == 5 and "sell" in pvi["method"], "implied_pv: the sell side (constant take) gives 10.0 from its 5 short TP cycles; the 2-day, the non-TP and the open cycles are left out: %r" % (pvi,))
    pvb = implied_pv(cycles, g, min_n=6)
    check(pvb["n"] == 8 and near(pvb["value"], 10.25, 1e-9) and "both" in pvb["method"], "implied_pv falls back to both sides when the constant-take side has too few cycles: %r" % (pvb,))
    check(implied_pv(cycles, g, min_n=9)["value"] is None, "implied_pv: no value below the minimum count")
    check(near(pvi["mad_rel"], 0.0, 1e-9) and near(pvi["all_value"], 10.25, 1e-9) and pvi["all_n"] == 8, "implied_pv reports the all-sides value beside the chosen one: the median, not the mean (10.08), of 9.9 10 10 10 10.5")
    # ---- hour readings: None, placeholder, carried margin
    a = side_arrays({"floating_close": [None, -5.0, 0.0, 2.0, 0.0, 3.0], "margin_close": [0.0, 10.0, 10.0, None, 0.0, 10.0]}, 6)
    check(list(a["ok"]) == [False, True, False, True, False, True] and list(a["mgc"]) == [0.0, 10.0, 10.0, 10.0, 0.0, 10.0],
          "side_arrays: None and a 0.0 held at margin are skipped, a margin None is carried, a 0.0 with no margin is not a reading: ok=%r mgc=%r" % (list(a["ok"]), list(a["mgc"])))
    a = side_arrays({"floating_close": [1.0, 0.0], "margin_close": [10.0, None]}, 2)
    check(list(a["ok"]) == [True, True], "side_arrays: a floating of 0.0 is a placeholder only while the margin is HELD (a margin None is not held): %r" % (list(a["ok"]),))
    a = side_arrays({"floating_close": [1.0], "margin_close": [5.0]}, 3)
    check(list(a["ok"]) == [True, False, False] and list(a["mgc"]) == [5.0, 5.0, 5.0], "side_arrays: a short column is padded with no-tick hours")
    # ---- statistics helpers
    h = {"10": 2, "11": 2}
    check(hist_quantiles(h, (0.5, 0.25, 1.0)) == [11.0, 10.5, 12.0] and hist_quantiles({}, (0.5,)) == [None], "hist_quantiles: linear inside a 1-pip bin: %r" % (hist_quantiles(h, (0.5, 0.25, 1.0)),))
    check(trim_top([5, 1, 9, 3], 0) == 18.0 and trim_top([5, 1, 9, 3], 1) == 9.0 and trim_top([5, 1, 9, 3], 3) == 1.0 and trim_top([5, 1], 3) == 0.0, "trim_top: the sum without the n largest")
    ok_pv = {"value": 10.0, "n": 30, "mad_rel": 0.10}
    check(judge_validity(ok_pv, 1000, 950, 1)["ok"], "the gate accepts snapped share 0.95 and one breach in 1000 (the limits are inclusive)")
    check(not judge_validity(ok_pv, 1000, 949, 1)["ok"] and not judge_validity(ok_pv, 1000, 950, 2)["ok"], "the gate refuses snapped share 0.949 and two breaches in 1000")
    check(not judge_validity(dict(ok_pv, mad_rel=0.11), 1000, 1000, 0)["ok"] and not judge_validity(dict(ok_pv, n=19), 1000, 1000, 0)["ok"] and not judge_validity(dict(ok_pv, value=None), 1000, 1000, 0)["ok"], "the gate refuses a loose or thin pip value")
    check(not judge_validity(ok_pv, 0, 0, 0)["ok"], "the gate refuses a document with no live hour")
    # ---- the scorer at its boundaries (integers: no float compare at a limit)
    full = {"hang_hours": 100, "h100": 3, "f20_fail": 15, "f20_dec": 100, "f10_fail": 20, "f10_dec": 100, "rel_pos": 35, "rel_n": 100, "sum_trim": 0.0, "sum_all": 5.0, "pos_pos": 19, "pos_n": 100, "h1_exact": 30, "h1_hour": 10}
    line = lambda s, i: score_predictions(s)[i - 1][:4]          # noqa: E731
    check(all(line(full, i) == "HIT " for i in range(1, 8)), "scorer: every item sits exactly on its limit and HITs: %r" % ([x[:20] for x in score_predictions(full)],))
    miss = dict(full, h100=4, f20_fail=16, f10_fail=19, rel_pos=36, sum_trim=0.01, pos_pos=20, h1_exact=29)
    check(all(line(miss, i) == "MISS" for i in (1, 2, 3, 4, 5, 6, 7)), "scorer: one step past each limit MISSes: %r" % ([x[:20] for x in score_predictions(miss)],))
    check(line(dict(full, f10_fail=60), 3) == "HIT " and line(dict(full, f10_fail=61), 3) == "MISS" and line(dict(full, f10_fail=20), 3) == "HIT ", "scorer (3): the share of FAILED is a band from 20 to 60 percent, both ends inside")
    check(line(dict(full, pos_pos=0), 6) == "HIT " and line(dict(full, pos_pos=20), 6) == "MISS" and line(dict(full, pos_pos=19), 6) == "HIT ", "scorer (6): under 20 percent is strict")
    none = score_predictions({"hang_hours": 0, "f20_dec": 0, "f10_dec": 0, "rel_n": 0, "sum_trim": None, "pos_n": 0, "h1_hour": 0})
    check(all(x.startswith("NONE") for x in none) and len(none) == 7, "scorer: no data is NONE, never a HIT")
    check("3.0% (3 of 100)" in score_predictions(full)[0] and "FAILED 15.0% (15 of 100)" in score_predictions(full)[1], "scorer prints the number beside the verdict")


def _t_blocks(check, near) -> None:
    def res(name, sym, era, hys, day=0):
        rows = [{"side": "buy", "open_t": 1000.0 + i, "hy": list(hy), "closed": True, "reason": "tp", "n": 10, "A": {"30": {"n": 10, "le": {"100": 1 + i}, "events": {}}}} for i, hy in enumerate(hys)]
        return {"name": name, "sym": sym, "era": era, "valid": {"ok": True}, "hang": rows, "rates": {"buy": -1.0, "sell": -1.0}}
    one = lambda r, w, i: (i["le"]["100"], i["n"])                  # noqa: E731
    # two documents of ONE window and pair that hold the same half-year are ONE block; another half-year, another window or another pair is another block
    a, b = res("d1", "AAA", "early", [(2011, 1)]), res("d2", "AAA", "early", [(2011, 1)])
    sb = share_blocks(list(iter_rows([a, b], 30)), one)
    check(sb["blocks"] == 1 and sb["docs"] == 2 and sb["num"] == 2 and sb["den"] == 20 and near(sb["point"], 0.1), "two documents of one era with the same episode are ONE block: %r" % (sb,))
    c = res("d3", "AAA", "early", [(2011, 2)])
    check(share_blocks(list(iter_rows([a, b, c], 30)), one)["blocks"] == 2, "another half-year is another block")
    check(share_blocks(list(iter_rows([a, res("d4", "AAA", "mid", [(2011, 1)])], 30)), one)["blocks"] == 2 and share_blocks(list(iter_rows([a, res("d5", "BBB", "early", [(2011, 1)])], 30)), one)["blocks"] == 2,
          "another window or another pair is another block")
    check(block_count(list(iter_rows([a, b, c], 30)), lambda r, w, i: i["le"]["100"]) == 2 and block_count(list(iter_rows([a, b, c], 30)), lambda r, w, i: 0) == 0, "block_count counts distinct blocks with a positive value")
    check(block_count(list(iter_rows([a, res("d5", "BBB", "early", [(2011, 1)])], 30)), lambda r, w, i: 1) == 2 and block_count(list(iter_rows([a, res("d4", "AAA", "mid", [(2011, 1)])], 30)), lambda r, w, i: 1) == 2, "block_count: another pair or another window is another block")
    refused = dict(a, valid={"ok": False, "reasons": ["x"]})
    check(len(list(iter_rows([refused, b], 30))) == 1 and len(list(iter_rows([a], 90))) == 0, "iter_rows leaves out refused documents and ages with no hang phase")

    def ev(n, name="d1", sym="AAA", hy=(2011, 1), era="early"):
        return ({"name": name, "sym": sym, "era": era}, {"hy": list(hy)}, {"led": {"N": n}})
    evs = [ev(10.0), ev(5.0), ev(4.0), ev(3.0), ev(-1.0), ev(100.0, sym="BBB", hy=(2012, 2)), ev(2.0, sym="BBB", hy=(2012, 1)), ev(1.0, sym="BBB", hy=(2012, 1)), ev(0.5, sym="BBB", hy=(2013, 1)), ev(0.25, sym="BBB", hy=(2013, 2))]
    tot, trim, trim_b = pair_trim_sums(evs, 3)
    # AAA: events 10 5 4 3 -1 (one block of sum 21): without the top three events 3 - 1 = 2, without the top three blocks 0.  BBB: 100 2 1 0.5 0.25 (blocks 100, 3, 0.5, 0.25): 0.75 and 0.25.
    check(near(tot, 124.75) and near(trim, 2.75) and near(trim_b, 0.25), "pair_trim_sums: total, without the top three events of each pair, without the top three blocks of each pair: %r" % ((tot, trim, trim_b),))
    check(pair_trim_sums([(r, w, {"led": None}) for r, w, _e in evs[:2]], 3) == (0.0, 0.0, 0.0), "pair_trim_sums leaves out events with no ledger value")


def _t_edges(check, near) -> None:
    """Boundaries that the synthetic document does not reach: the age of a hang cycle, a stamp with no close time, the hour that ends exactly at an open or a close, a take of exactly the minimum, a remainder that is exactly at its take,
    a share of the way back exactly on its level, counts at exactly zero, the weights of a partial ledger."""
    g = _synth_geom()
    rates = {"buy": -0.62, "sell": -0.45}

    def mini(life_s):                                            # one sell basket of the given life (first knee only, far from the take) and one short TP cycle for the pip value
        n = int(life_s // 3600) + 100
        sd = dict((k, {"hour_epoch": [_EP0 + 3600 * i for i in range(n)], "floating_close": [None] * n, "floating_min": [None] * n, "margin_close": [0.0] * n}) for k in ("long", "short"))
        o = _EP0 + 1800
        for i in range(0, int((life_s + 1800) // 3600)):
            sd["short"]["floating_close"][i] = _PVS * 0.01 * (25 - 100.0)
            sd["short"]["floating_min"][i] = sd["short"]["floating_close"][i]
            sd["short"]["margin_close"][i] = 50.0
        o2 = _EP0 + (n - 5) * 3600
        cyc = [{"direction": -1, "levels": 1, "open_time": _iso(o), "close_time": _iso(o + life_s), "lifetime_hours": life_s / 3600.0, "profit": 0.0, "closed": True, "close_reason": "tp"},
               {"direction": -1, "levels": 1, "open_time": _iso(o2), "close_time": _iso(o2 + 3600), "lifetime_hours": 1.0, "profit": 2.5, "closed": True, "close_reason": "tp"}]
        return {"symbol": "SYN", "config_patch": {}, "sides": sd, "cycles_raw": cyc}
    for N in (30, 90, 180, 365):
        on, under = analyse_document(mini(N * 86400), g, rates, min_pv_n=1), analyse_document(mini(N * 86400 - 1), g, rates, min_pv_n=1)
        check(on["cycles"]["hang"][str(N)] == 1 and under["cycles"]["hang"][str(N)] == 0, "hang(%d): a cycle of exactly %d days is a hang cycle, one second less is not: %r %r" % (N, N, on["cycles"]["hang"], under["cycles"]["hang"]))
    on, under = analyse_document(mini(30 * 86400), g, rates, min_pv_n=1), analyse_document(mini(30 * 86400 - 1), g, rates, min_pv_n=1)
    check(len(on["hang"]) == 1 and on["hang"][0]["A"]["30"]["n"] == 0 and under["hang"] == [], "a cycle of exactly 30 days gets a hang row (it has no hang PHASE: its last hour-end is 29.98 days old), one second less gets none")
    doc = {"cycles_raw": [{"direction": 1, "open_time": "2011-03-13T00:00:00", "closed": True, "close_time": None, "levels": 2, "profit": 1.0, "close_reason": "tp"}]}
    pc = parse_cycles(doc, _EP0 + 86400.0)
    check(len(pc) == 1 and not pc[0]["closed"] and pc[0]["cl"] is None and near(pc[0]["life"], 1.0), "parse_cycles: a closed flag without a close time is an open cycle, its life runs to the tape end")
    # the hour that ends exactly at the open belongs to the cycle, the hour that ends exactly at the close does not
    eps = np.asarray([0, 3600, 7200, 10800, 14400], dtype=np.int64)
    arr = {"fl": np.asarray([1.0, 2.0, 3.0, 4.0, 5.0]), "mgc": np.full(5, 10.0), "ok": np.ones(5, dtype=bool)}
    one = make_ladder([1.0], [], [10.0])
    ser = cycle_series(arr, eps, one, 1.0, 3600.0, 10800.0, 1)
    check(list(ser["idx"]) == [0, 1] and list(ser["t"]) == [3600.0, 7200.0], "cycle_series: open at 3600 and close at 10800: the hour that ends at the open is in, the hour that ends at the close is out: %r" % (list(ser["idx"]),))
    ser = cycle_series(arr, eps, one, 1.0, 5000.0, None, 1)
    check(list(ser["idx"]) == [1, 2, 3, 4], "cycle_series: an open cycle runs to the last hour")
    # the pip value: a take of exactly the minimum counts
    geom2 = {"buy": make_ladder([1.0, 1.0], [5], [10.0, 10.0]), "sell": make_ladder([1.0, 1.0], [5], [10.0, 10.0])}
    cyc2 = [{"side": "buy", "closed": True, "reason": "tp", "life": 0.1, "levels": 1, "profit": 20.0}, {"side": "sell", "closed": True, "reason": "tp", "life": 0.1, "levels": 1, "profit": 10.0}]
    p2 = implied_pv(cyc2, geom2, min_n=2)
    check(p2["n"] == 2 and near(p2["value"], 1.5), "implied_pv: a take of exactly 10 pips is used, the pip value is the median 1.5: %r" % (p2,))
    # a remainder exactly at its take closes at once: the partial variant is the whole close
    lad2 = make_ladder([1.0, 1.0], [10], [5.0, 5.0])
    led = rescue_ledger(2, 0.0, lad2, 1.0)
    cw = close_vs_wait(led, lad2, 1.0, -0.5, 3.0, 5.0, 2, 4.0, 2.0)
    check(led["dp1"] == 0.0 and near(cw["N"], 1.0) and near(cw["N1"], 1.0) and cw["N2"] is None, "close_vs_wait: d' = 0 exactly is 'closes at once' (N1 = N = 1.0): %r" % (cw,))
    # a hang row by hand: d = 800 400 160 80 40 20 (the running maximum is 800), shares 0 .5 .8 .9 .95 .975 sit exactly on their levels
    t = np.asarray([100.0, 200.0, 300.0, 400.0, 500.0, 600.0])
    d = np.asarray([800.0, 400.0, 160.0, 80.0, 40.0, 20.0])
    ser = {"t": t, "d": d, "D": np.maximum.accumulate(d), "k": np.asarray([5] * 6), "L": np.full(6, 0.32), "b": 14.0 - d, "fl": (14.0 - d) * 0.32 * _PVS, "good": np.ones(6, dtype=bool), "idx": np.arange(6)}
    c = {"side": "buy", "o": 0.0, "cl": 700.0, "life": 700.0 / 86400.0, "closed": True, "reason": "tp", "levels": 5, "open_iso": "2011-03-13T00:00:00"}
    row, dh, nh = hang_row(c, ser, g["buy"], _PVS, -0.62, 1e6, ages=(0,), abs_bands=(20,), rel_fracs=(0.5,), mults=(2,))
    inf = row["A"]["0"]
    check([inf["le"][str(x)] for x in LE_THRESH] == [0, 0, 1, 1, 2, 3, 4] and [inf["share"][str(x)] for x in SHARE_LEVELS] == [5, 4, 3, 2] and inf["n"] == 6 and inf["n_rel"] == 6 and inf["unsnap"] == 0,
          "hang_row: d on a threshold counts (<=, >=): %r %r" % (inf["le"], inf["share"]))
    check([e["end"] for e in inf["events"]["abs:20:2"]] == ["hit"] and [e["end"] for e in inf["events"]["rel:0.5:2"]] == ["hit"] and sum(dh[0].values()) == 6,
          "hang_row: d == 20 exactly enters the 20-pip band and its event list is not skipped: %r" % (inf["events"]["abs:20:2"],))
    row2, _a, _b = hang_row(c, dict(ser, good=np.asarray([True, True, True, False, True, True])), g["buy"], _PVS, -0.62, 1e6, ages=(0,), abs_bands=(20,), rel_fracs=(), mults=(2,))
    check(row2["A"]["0"]["unsnap"] == 1, "hang_row counts the hang-phase hours on an unsnapped lot reading")
    # the histogram: counts add up over calls, values are clipped to the range, an empty series changes nothing
    hh = {}
    _hist_add(hh, np.asarray([1.2, 1.7, 3.0]), -100, 6000)
    _hist_add(hh, np.asarray([1.5, -500.0, 99999.0]), -100, 6000)
    _hist_add(hh, np.asarray([]), -100, 6000)
    check(hh == {"1": 3, "3": 1, "-100": 1, "6000": 1}, "_hist_add: counts add, values are clipped to the range: %r" % (hh,))
    # hours whose running maximum is not positive are not part of the share of the way back
    d3 = np.asarray([-5.0, -3.0, 10.0])
    ser3 = {"t": np.asarray([100.0, 200.0, 300.0]), "d": d3, "D": np.maximum.accumulate(d3), "k": np.asarray([5, 5, 5]), "L": np.full(3, 0.32), "b": 14.0 - d3, "fl": (14.0 - d3) * 0.32 * _PVS, "good": np.ones(3, dtype=bool), "idx": np.arange(3)}
    row3, _a3, _b3 = hang_row(c, ser3, g["buy"], _PVS, -0.62, 1e6, ages=(0,), abs_bands=(20,), rel_fracs=(), mults=(2,))
    inf3 = row3["A"]["0"]
    check(inf3["n"] == 3 and inf3["n_rel"] == 1 and [inf3["share"][str(x)] for x in SHARE_LEVELS] == [0, 0, 0, 0], "hang_row: hours with D <= 0 have no share of the way back: %r" % (inf3,))
    # event_stats: d' exactly 0 counts, N exactly 0 does not beat waiting
    evs = [({"name": "x"}, {"side": "buy", "open_t": 1.0}, {"end": "miss", "f7": "ok", "led": {"N": 0.0, "R1": 1.0, "R2": 2.0, "dp1": 0.0, "dp2": -0.5}}),
           ({"name": "x"}, {"side": "buy", "open_t": 2.0}, {"end": "hit", "f7": "failed", "unsnapped": True, "led": {"N": 2.0, "R1": None, "R2": None, "dp1": None, "dp2": 0.5}})]
    st = event_stats(evs)
    check(st["n"] == 2 and st["led"] == 2 and st["npos"] == 1 and near(st["nsum"], 2.0) and st["dp1"] == 1 and st["dp2"] == 1 and st["unsnapped"] == 1 and near(st["r1"], 1.0) and near(st["r2"], 2.0) and st["miss"] == 1 and st["hit"] == 1,
          "event_stats at the boundaries: %r" % ({k: v for k, v in st.items() if k not in ("cyc", "cyc_miss")},))
    # make_event: the mean lots AFTER the event weigh the forward swap; the wait is for the FINAL level count of the cycle, not the knee count at the event
    ser = {"t": np.asarray([1000.0, 2000.0, 3000.0, 4000.0]), "d": np.asarray([50.0, 10.0, 60.0, 70.0]), "D": np.asarray([50.0, 50.0, 60.0, 70.0]), "k": np.asarray([5, 5, 5, 5]), "L": np.asarray([0.32, 0.32, 0.16, 0.08]),
           "b": np.asarray([-36.0, 4.0, -46.0, -56.0]), "fl": np.asarray([-115.2, 12.8, -73.6, -44.8]), "good": np.ones(4, dtype=bool)}
    cl = dict(closed=True, reason="tp", levels=5, side="buy", cl=2000.0 + 10 * 86400.0)
    e = make_event((1, 2, 1), cl, ser, g["buy"], _PVS, -0.62, 1e9)
    check(near(e["led"]["fwd"], -7.44, 1e-9) and near(e["led"]["N"], -24.56, 1e-9) and near(e["led"]["W"], 44.8 - 7.44, 1e-9), "make_event: the swap is weighed by the mean of the lots after the event (0.12): %r" % (e["led"],))
    ser3 = dict(ser, k=np.asarray([3, 3, 3, 3]), L=np.full(4, 0.08), b=np.asarray([-36.0, 4.0, -46.0, -56.0]))
    e = make_event((1, 2, 1), cl, ser3, g["buy"], _PVS, -0.62, 1e9)
    check(e["k"] == 3 and near(e["led"]["W"] - e["led"]["fwd"], 44.8, 1e-9), "make_event: waiting is valued at the cycle's FINAL knee count (5), not at the knee count of the event (3): %r" % (e["led"],))
    # which closes enter the alignment test: a buy basket closed at its take, a settled last sample (2 hours or more after the open), the final knee count
    sr = {"t": np.asarray([3600.0 * 10, 3600.0 * 11]), "k": np.asarray([5, 5]), "d": np.asarray([30.0, 8.0])}
    cb = {"side": "buy", "closed": True, "reason": "tp", "o": 3600.0 * 9, "cl": 3600.0 * 11.5}
    check(alignment_case(cb, sr, 5) == (3600 * 10, 8.0, 3600.0 * 11.5), "alignment_case: a settled last sample of a buy TP close is a case: %r" % (alignment_case(cb, sr, 5),))
    check(alignment_case(dict(cb, o=3600.0 * 9 + 1), sr, 5) is None and alignment_case(cb, sr, 4) is None, "alignment_case: a last sample 1 second short of 2 hours after the open, or a knee opened after it, is no case")
    check(alignment_case(dict(cb, side="sell"), sr, 5) is None and alignment_case(dict(cb, reason="riskoff"), sr, 5) is None and alignment_case(dict(cb, closed=False), sr, 5) is None, "alignment_case: only a buy basket closed at its take")
    # the alignment test: a shortfall of exactly the tolerance passes
    flat = {"t": np.asarray([0, 3600, 7200], dtype=np.int64), "high": np.asarray([10.0, 10.0, 10.5]), "low": np.asarray([10.0, 10.0, 10.0]), "close": np.asarray([10.0, 10.0, 10.0]), "spread": np.zeros(3)}
    al = alignment_check([(0, 1.0, 7210.0)], flat, 1.0, shifts=(0,), tol_pips=0.5)
    check(al["0"]["n"] == 1 and al["0"]["pass"] == 1 and near(al["0"]["worst"], 0.5), "alignment_check: a shortfall of exactly the tolerance (0.5 pip) passes: %r" % (al,))
    al = alignment_check([(0, 1.0, 7210.0)], flat, 1.0, shifts=(0,), tol_pips=0.4)
    check(al["0"]["pass"] == 0, "alignment_check: 0.5 pip short with a tolerance of 0.4 fails")
    check(alignment_check([(0, 1.0, 7210.0)], flat, 1.0, shifts=(0,))["0"]["pass"] == 1 and alignment_check([(0, 1.1, 7210.0)], flat, 1.0, shifts=(0,))["0"]["pass"] == 0 and sorted(alignment_check([(0, 1.0, 7210.0)], flat, 1.0), key=int) == ["-2", "-1", "0", "1", "2"],
          "alignment_check: the default tolerance is half a pip and the default shifts are -2..+2")
    # bar files: the span may touch the file's dates exactly
    lst = [("EURCAD_H1_2010-05-03_2014-12-23_52965de9d68f1385_rates.parquet", 5)]
    a0, a1 = float(epoch_of("2010-05-03T00:00:00")), float(epoch_of("2014-12-24T00:00:00"))
    check(find_bar_file("EURCAD", a0, a1, listing=lst, bars_dir="B") is not None and find_bar_file("EURCAD", a0 - 1, a1, listing=lst, bars_dir="B") is None and find_bar_file("EURCAD", a0, a1 + 1, listing=lst, bars_dir="B") is None,
          "find_bar_file: the first and the last second of the file's days are covered, the second beyond is not")


def _t_synth(check, near) -> dict:
    """The synthetic document through analyse_document; every expected number below was worked out by hand from the construction in _synth_doc (comments say how)."""
    g = _synth_geom()
    rates = {"buy": -0.62, "sell": -0.45}
    res = analyse_document(_synth_doc(), g, rates, min_pv_n=5)
    check(res["valid"]["ok"] and near(res["pv"]["value"], 10.0, 1e-9) and res["pv"]["n"] == 5, "synthetic document: accepted, pip value 10.0 from the five sell short TP cycles: %r %r" % (res["valid"], res["pv"]))
    c = res["cycles"]
    check(c["total"] == 14 and c["open"] == 2 and c["hang"] == {"30": 2, "90": 0, "180": 0, "365": 0} and c["hang_open"] == 1, "cycle counts: 14 cycles, 2 open (B2, S1), 2 of >= 30 days (B1, S1; S1 is open): %r" % (c,))
    # samples: B1 hours 10..1100 are 1091 minus the no-tick gaps (100-102, 731-733) and the placeholder 737 = 1084; B2 hours 1101..1499 = 399 (hour 1101 holds B1's close and is B2's); S1 hours 480..1499 = 1020
    check(res["samples"] == 2503 and res["hang_cycle_samples"] == 2104, "live samples: 1084 + 399 + 1020 = 2503, the two hang cycles hold 1084 + 1020 = 2104: %d %d" % (res["samples"], res["hang_cycle_samples"]))
    check(res["unsnapped"] == 1 and res["snapped"] == 2502, "snap: the +6 percent margin at hour 45 is not snapped, the +2.9 percent one at hour 46 is: %d unsnapped" % res["unsnapped"])
    check(res["breach"] == 1 and res["breach00"] == 2 and near(res["min_d"], -7.0, 1e-6) and near(res["worst_breach"], -7.0, 1e-6),
          "validation: d = -5 at hours 311 and 335 (hour-ends labelled 00) is no breach, d = -7 at hour 312 is: %r %r" % (res["breach"], res["breach00"]))
    check(len(res["pre_close"]["buy"]) == 1 and near(res["pre_close"]["buy"][0], 8.0, 1e-6) and res["pre_close"]["sell"] == [],
          "the last live hour before the TP close is hour 1100 (d = 8); the hour that CONTAINS the close shows the successor and is not B1's: %r" % (res["pre_close"],))
    check(len(res["carry"]) == 1 and res["carry"][0]["side"] == "buy" and near(res["carry"][0]["resid"], -4.8, 0.005) and near(res["carry"][0]["pred"], -87.69, 0.01) and near(res["carry"][0]["ratio"], 0.05474, 1e-4),
          "carry check: B1 is the only TP-closed cycle of >= 30 days: profit 40 - tp money 44.8 = -4.8 against -0.62 x mean lots 0.311 x 10 x 45.48 days = -87.69: %r" % (res["carry"],))
    rows = dict((r["side"], r) for r in res["hang"])
    b1, s1 = rows["buy"], rows["sell"]
    check(len(res["hang"]) == 2 and b1["n"] == 1084 and s1["n"] == 1020 and b1["hy"] == [2011, 1] and s1["hy"] == [2011, 1] and b1["closed"] and not s1["closed"], "two hang rows with their episode block (2011, first half)")
    # hang phase: B1 opens exactly on an hour boundary (hour 9 ends there), so the hour-end of sample 729 is exactly 30 days old and IS in the phase; sample 728 is not.  S1 opens mid-hour 480: first hang sample 1200.
    a30 = b1["A"]["30"]
    check(a30["n"] == 368 and s1["A"]["30"]["n"] == 300, "hang phase at 30 days: B1 samples 729..1100 minus the gap and the placeholder = 368, S1 samples 1200..1499 = 300: %d %d" % (a30["n"], s1["A"]["30"]["n"]))
    check(a30["first"] == 716 and s1["A"]["30"]["first"] == 720, "the hang phase starts at the sample that is EXACTLY 30 days old (B1: hours 10..728 are 719 hours less the 3 no-tick ones = 716 samples before it; S1: 720): %d %d" % (a30["first"], s1["A"]["30"]["first"]))
    check(b1["A"]["90"]["n"] == 0 and s1["A"]["90"]["n"] == 0 and b1["A"]["90"]["events"] == {}, "no cycle is 90 days old: the 90-day hang phase is empty")
    synres = dict(res, name="syn", sym="SYN", era="early")
    rws = list(iter_rows([synres], 30))
    tot = lambda thr: sum(i["le"][str(thr)] for _r, _w, i in rws)       # noqa: E731
    check([tot(t) for t in LE_THRESH] == [0, 1, 12, 17, 26, 31, 34], "hours in band (5 10 20 30 50 100 200 pips) by hand from the injected d values, none from the no-tick gap or the placeholder: %r" % ([tot(t) for t in LE_THRESH],))
    check([sum(i["share"][str(x)] for _r, _w, i in rws) for x in SHARE_LEVELS] == [34, 31, 30, 16], "hours by share of the way back (D = 800 on B1, 514 on S1): %r" % ([sum(i["share"][str(x)] for _r, _w, i in rws) for x in SHARE_LEVELS],))
    h = merge_hist([synres], "d", 30)
    q = hist_quantiles(h, (0.5,))[0]
    nbq = hist_quantiles(merge_hist([synres], "nb", 30), (0.5,))[0]
    check(sum(h.values()) == 668 and sum(merge_hist([synres], "nb", 30).values()) == 668 and 499.0 < q < 507.0 and 485.0 < nbq < 493.0, "distance histograms: 668 hang hours; the median distance to the take sits in the 500-506 filler of B1, to the break-even (d - 14) in 486-492: %s %s" % (q, nbq))

    def evs(key, age=30):
        return [(w["side"], e) for _r, w, e in iter_events([synres], age, key)]
    a20 = evs(ekey("abs", 20, 2))
    check([(s, e["end"]) for s, e in a20] == [("buy", "miss"), ("buy", "miss"), ("buy", "hit"), ("sell", "censored")], "abs 20 pips: B1 two misses and the HIT into the close, S1 one approach unresolved at the tape end: %r" % ([(s, e["end"]) for s, e in a20],))
    check([round(e["d"], 3) for s, e in a20] == [12.0, 15.0, 8.0, 14.0] and [e["k"] for s, e in a20] == [5, 5, 5, 3], "closest hour-end and knee count of each approach: %r" % ([(round(e["d"], 3), e["k"]) for s, e in a20],))
    check([e["f7"] for s, e in a20] == ["failed", "failed", "ok", "censored"], "FAILED(7 d): the two misses are 15.2 and 15.1 days from their close, the HIT is 30 minutes, the open S1 has 0 days of tape left: %r" % ([e["f7"] for s, e in a20],))
    check(near(a20[0][1]["days"], 365.5 / 24.0, 1e-6) and near(a20[1][1]["days"], 15.0625, 1e-6) and near(a20[2][1]["days"], 0.5 / 24.0, 1e-6) and a20[3][1]["days"] is None and near(a20[3][1]["rem"], 0.0, 1e-9), "days to the close from the closest hour-end")
    L0 = a20[0][1]["led"]
    check(near(L0["F"], 6.4) and near(L0["R1"], 7.275) and near(L0["R2"], 13.025) and L0["worst1"] == 1 and L0["worst2"] == [1, 3] and near(L0["dp1"], 11.441667, 1e-5) and near(L0["dp2"], 10.528846, 1e-5),
          "ledger of the first miss (k = 5, b = 2): the two worst orders are knees 1 and 3: %r" % (L0,))
    check(near(L0["N"], -8.185333, 1e-4) and near(L0["fwd"], -30.214667, 1e-4) and near(L0["W"], 14.585333, 1e-4) and near(L0["N1"], -0.511583, 1e-4) and near(L0["N2"], -1.53475, 1e-4) and not L0["cens"],
          "close-now-minus-wait of the first miss at the buy carry -0.62: %r" % (L0,))
    check(near(a20[1][1]["led"]["N"], -18.116, 1e-3) and near(a20[2][1]["led"]["N"], -25.558667, 1e-4), "N of the second miss and of the HIT by hand: %r %r" % (a20[1][1]["led"]["N"], a20[2][1]["led"]["N"]))
    L3 = a20[3][1]["led"]
    check(near(L3["F"], 3.3) and near(L3["R1"], 0.0) and near(L3["N"], 0.0) and L3["cens"] and near(L3["dp1"], 10.0), "the censored S1 approach: every order is up (R1 = 0), the end-mark is the closest hour itself (N = 0): %r" % (L3,))
    for key, want in ((ekey("abs", 5, 2), []), (ekey("abs", 10, 2), ["hit"]), (ekey("abs", 30, 2), ["miss", "hit", "miss", "censored"]), (ekey("abs", 50, 2), ["miss", "hit", "miss", "miss", "miss", "censored"]),
                      (ekey("abs", 100, 2), ["miss", "miss", "hit", "miss", "miss", "miss", "censored"]), (ekey("abs", 20, 3), ["miss", "hit", "censored"]),
                      (ekey("rel", 0.1, 2), ["miss", "miss", "hit", "miss", "miss", "miss", "censored"])):
        got = [e["end"] for s, e in evs(key)]
        check(got == want, "%s: events %r, wanted %r" % (key, got, want))
    check([e["f7"] for s, e in evs(ekey("abs", 50, 2))] == ["failed", "ok", "failed", "failed", "censored", "censored"], "abs 50 FAILED(7 d): S1 waits of 12.0 and exactly 7.0 days of tape are FAILED, 6.58 days and 0 days are censored: %r" % ([e["f7"] for s, e in evs(ekey("abs", 50, 2))],))
    sf = event_stats(list(iter_events([synres], 30, ekey("abs", 50, 2))))
    check(sf["failed"] == 3 and sf["ok"] == 1 and sf["cens7"] == 2 and sf["miss"] == 4 and sf["hit"] == 1 and sf["censored"] == 1, "event_stats counts: %r" % ({k: v for k, v in sf.items() if k != 'cyc' and k != 'cyc_miss'},))
    # the relative band follows the running maximum: one approach spans all of B1's first group although two absolute ones do
    r10 = evs(ekey("rel", 0.1, 2))
    check(near(r10[0][1]["D"], 800.0, 1e-6) and near(r10[3][1]["D"], 514.0, 1e-6) and len([1 for s, e in r10 if s == "buy"]) == 3 and len([1 for s, e in evs(ekey("abs", 20, 2)) if s == "buy"]) == 3,
          "relative 10 percent: D = 800 on B1 and 514 on S1")
    check([e["n"] for s, e in r10] == [8, 3, 3, 3, 2, 2, 10], "relative 10 percent: the hours of each run (the departure is at 2 x the share: S1's 90 stays inside a band of 51 pips, 130 leaves): %r" % ([e["n"] for s, e in r10],))
    check(r10[1][1]["end"] == "miss" and near(r10[1][1]["d"], 60.0, 1e-6) and r10[0][1]["n"] == 8 and r10[1][1]["n"] == 3 and r10[2][1]["n"] == 3,
          "relative band: the first B1 approach is ONE run of the eight live hours 730..741 (the no-tick gap and the placeholder are not hours of it), the next is the 70-60-75 dip, the last the three hours into the close: %r" % ([e["n"] for s, e in r10],))
    # the second analysis: the same document at a POSITIVE carry on the buy side: waiting earns the swap, N falls by the swap difference
    res2 = analyse_document(_synth_doc(), g, {"buy": 0.5, "sell": 0.1}, min_pv_n=5)
    n2 = [e for _r, w, e in iter_events([dict(res2, name="syn", sym="SYN", era="early")], 30, ekey("abs", 20, 2))][0]["led"]
    check(near(n2["N"], -62.766667, 1e-4) and near(n2["fwd"], 24.366667, 1e-4), "positive carry (+0.5 pips a lot-day): the first miss N = -62.77, waiting earns 24.37: %r" % (n2,))
    # ages: a hang phase of 90 days needs a cycle that old; with ages (30,) there is no '90' entry at all
    res3 = analyse_document(_synth_doc(), g, rates, min_pv_n=5, ages=(30,), abs_bands=(20,), rel_fracs=(), mults=(2,))
    check(list(res3["hang"][0]["A"].keys()) == ["30"] and list(res3["hang"][0]["A"]["30"]["events"].keys()) == ["abs:20:2"], "analyse_document honours its age, band and departure lists")
    # the prototype table reads every key off this result
    pn = prototype_numbers(synres)
    miss = [k for k, _l, _w, _t, _n in PROTOTYPE_FACTS if k not in pn and not k.startswith("pre_sell_p")]          # the synthetic document has no TP-closed sell basket with samples
    check(not miss, "prototype_numbers produces every key of PROTOTYPE_FACTS: missing %r" % (miss,))
    return res


def _bars_for_synth(bump_buy: bool = True) -> dict:
    """Flat bars (high = low = close = 1.0) for the 1500 hours of the synthetic document, with the buy bar of the closing hour reaching the take and two exact-extreme bumps."""
    n = _N_H
    t = np.asarray([_EP0 + 3600 * i for i in range(n)], dtype=np.int64)
    bars = {"t": t, "high": np.ones(n), "low": np.ones(n), "close": np.ones(n), "spread": np.zeros(n)}
    bars["high"][1101] = 1.0 + 9e-4                      # the hour of B1's close: the bid reached the take (8 pips above the close of hour 1100) with a pip to spare
    if bump_buy:
        bars["high"][800] = 1.0 + 495e-4                 # hour 800 (d = 502 at the hour-end): the bid rose 495 pips inside the hour -> best d = 7
        bars["low"][1250] = 1.0 - 500e-4                 # S1 hour 1250 (d = 514): the ask fell 500 pips inside the hour (constant spread) -> best d = 14
        bars["spread"][1250] = 100.0                     # ... but a spread of 100 points = 10 pips at the low takes 10 off: best d = 24
    return bars


def _t_h1(check, near, res) -> None:
    g = _synth_geom()
    pip, point = 1e-4, 1e-5
    bars = _bars_for_synth()
    # ---- bar file choice, the alignment test, the verdict, the best distance
    lst = [("EURCAD_H1_2010-05-03_2015-02-23_2b321643a9dc5fec_rates.parquet", 1009762), ("EURCAD_H1_2010-05-03_2014-07-17_56efc07a5b2358ac_rates.parquet", 897103),
           ("EURCAD_H1_2015-01-03_2022-05-23_3efc5ef0288077bd_rates.parquet", 1387421), ("EURCAD_H1_2010-05-03_2014-12-23_52965de9d68f1385_rates.parquet", 983417), ("GBPCHF_H1_2010-05-03_2014-12-23_b293d26e7e5ec84d_rates.parquet", 937735),
           ("EURCAD_D1_2010-05-03_2015-02-23_2b321643a9dc5fec_rates.parquet", 5)]
    t0, t1 = float(epoch_of("2010-05-20T00:00:00")), float(epoch_of("2014-12-19T10:00:00"))
    pick = find_bar_file("EURCAD", t0, t1, listing=lst, bars_dir="B")
    check(pick == os.path.join("B", "EURCAD_H1_2010-05-03_2014-12-23_52965de9d68f1385_rates.parquet"), "find_bar_file: the SMALLEST H1 file of the symbol that covers the tape: %r" % (pick,))
    check(find_bar_file("EURCAD", float(epoch_of("2015-01-20T00:00:00")), float(epoch_of("2022-05-10T00:00:00")), listing=lst, bars_dir="B").endswith("EURCAD_H1_2015-01-03_2022-05-23_3efc5ef0288077bd_rates.parquet"), "find_bar_file: the later era")
    check(find_bar_file("EURCAD", t0, float(epoch_of("2016-01-01T00:00:00")), listing=lst, bars_dir="B") is None and find_bar_file("USDJPY", t0, t1, listing=lst, bars_dir="B") is None, "find_bar_file: none when no file covers the span or the symbol has none")
    case = [(_EP0 + 1100 * 3600, 8.0, _B_CLOSE)]
    al = alignment_check(case, bars, pip)
    check(al["0"]["n"] == 1 and al["0"]["pass"] == 1 and all(al[s]["pass"] == 0 and al[s]["n"] == 1 for s in ("-2", "-1", "1", "2")) and near(al["1"]["worst"], 8.0, 1e-6), "alignment_check: the unshifted hour reaches the TP price, every shifted reading does not: %r" % (al,))
    check(alignment_verdict(al)[0] == "VERIFIED", "alignment_verdict: VERIFIED when the unshifted check passes and the shifted ones do not")
    both = _bars_for_synth()
    both["high"][1100] = 1.0 + 9e-4
    check(alignment_verdict(alignment_check(case, both, pip))[0] == "UNVERIFIED" and "shift -1" in alignment_verdict(alignment_check(case, both, pip))[1], "alignment_verdict: UNVERIFIED when a shifted reading passes as well (the test would not separate the alignment)")
    check(alignment_verdict({"0": {"n": 100, "pass": 95, "worst": 0.0}, "-1": {"n": 100, "pass": 89, "worst": 3.0}})[0] == "VERIFIED" and alignment_verdict({"0": {"n": 100, "pass": 94, "worst": 0.0}})[0] == "UNVERIFIED" and
          alignment_verdict({"0": {"n": 100, "pass": 100, "worst": 0.0}, "1": {"n": 100, "pass": 90, "worst": 3.0}})[0] == "UNVERIFIED" and alignment_verdict({})[0] == "UNVERIFIED", "alignment_verdict: 95 of 100 is the limit, 90 of 100 on a shifted reading is the rival limit, no case is UNVERIFIED")
    check(near(float(best_distance("buy", [10.0], [1.0030], [1.0], [1.0020], pip)[0]), 0.0, 1e-6) and near(float(best_distance("sell", [10.0], [1.0], [1.0010], [1.0020], pip)[0]), 0.0, 1e-6) and
          near(float(best_distance("sell", [10.0], [1.0], [1.0010], [1.0020], pip, 3.0)[0]), 3.0, 1e-6) and near(float(best_distance("sell", [10.0], [1.0], [1.0010], [1.0020], pip, 15.0)[0]), 10.0, 1e-6) and
          near(float(best_distance("buy", [10.0], [1.0010], [1.0], [1.0020], pip)[0]), 10.0, 1e-6), "best_distance: buy High - Close, sell Close - Low less the spread, never a negative excursion")
    # ---- the pass over the synthetic document: exact counts beside the hour-end counts, by hand (the bumps add one exact approach at hour 800 and one at S1 hour 1250)
    out = h1_document(_synth_doc(), g, _PVS, bars, pip, point)
    b = out["bands"]
    check(out["cases"] == 1 and alignment_verdict(out["align"])[0] == "VERIFIED" and out["missing"] == 0, "h1_document: one buy TP close tested and aligned")
    check((b["20"]["hour"], b["20"]["exact"], b["20"]["sens"]) == (4, 6, 5) and (b["20"]["hour_miss"], b["20"]["exact_miss"], b["20"]["sens_miss"]) == (2, 4, 3), "h1_document abs 20: approaches hour-end / exact / spread-pessimistic = 4 / 6 / 5, misses 2 / 4 / 3: %r" % (b["20"],))
    check((b["20"]["hour_hrs"], b["20"]["exact_hrs"], b["20"]["sens_hrs"]) == (12, 14, 13) and (b["10"]["hour"], b["10"]["exact"]) == (1, 2) and (b["5"]["hour"], b["5"]["exact"]) == (0, 0), "h1_document hours in band and the other bands: %r %r" % (b["20"], b["10"]))
    flat = h1_document(_synth_doc(), g, _PVS, _bars_for_synth(False), pip, point)
    check(flat["bands"]["20"]["hour"] == flat["bands"]["20"]["exact"] == 4 and flat["bands"]["50"]["hour"] == flat["bands"]["50"]["exact"], "flat bars add nothing: exact = hour-end")
    short = dict(bars, t=bars["t"][:1000], high=bars["high"][:1000], low=bars["low"][:1000], close=bars["close"][:1000], spread=bars["spread"][:1000])
    sh = h1_document(_synth_doc(), g, _PVS, short, pip, point)
    check(sh["missing"] == 601 and sh["samples"] == 2104 and sh["bands"]["20"]["exact"] == 5 and sh["bands"]["20"]["sens"] == 5 and sh["bands"]["20"]["hour"] == 4,
          "hours with no bar keep their hour-end value and are counted (B1 hours 1000..1100 = 101, S1 hours 1000..1499 = 500): the S1 bump at hour 1250 is lost, the B1 one at hour 800 stays: %r %r" % (sh["missing"], sh["bands"]["20"]))
    check(alignment_verdict(sh["align"])[0] == "UNVERIFIED" and sh["cases"] == 1 and sh["align"]["0"]["n"] == 0, "no bar for the hour of the close: the alignment cannot be tested, UNVERIFIED")
    # ---- pooled
    per = [{"name": "a", "sym": "S", "era": "early", "verdict": "VERIFIED", "why": "", "h1": out}, {"name": "b", "sym": "S", "era": "mid", "verdict": "UNVERIFIED", "why": "no H1 bar file covers the tape", "h1": dict(out, bands={})}]
    sm = h1_summary(per)
    check(sm["verified"] == 1 and sm["unverified"] == [("b", "no H1 bar file covers the tape")] and sm["hour20"] == 4 and sm["exact20"] == 6 and sm["align"]["0"]["n"] == 2, "h1_summary pools the VERIFIED documents only (the alignment lines pool all): %r" % ({k: v for k, v in sm.items() if k != 'bands'},))
    txt = "\n".join(h1_lines(sm))
    check("alignment" in txt and "x1.50" in txt and "<= 20" in txt and "1 verified, 1 not" in txt, "h1_lines prints the alignment, the counts and the ratio: %s" % txt[:200])
    check(h1_lines({"verified": 0, "unverified": [("b", "why")]})[1].startswith("  UNVERIFIED"), "h1_lines says UNVERIFIED when no document passed")


def _t_files(check, near, res) -> None:
    import contextlib
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        sd, rd, cd = os.path.join(td, "static"), os.path.join(td, "roll"), os.path.join(td, "cache")
        os.makedirs(sd)
        os.makedirs(rd)
        names = ["EURCAD_f_13b857df_2010-05-20_2014-12-01", "EURCAD_f_13b857df_2015-01-20_2022-05-01", "EURCAD_f_aaaaaaaa_2010-05-20_2014-12-01", "EURCAD_p15_13b857df_2010-05-20_2014-12-01",
                 "EURCAD_p06_13b857df_2010-05-20_2014-12-01", "GBPCHF_p15_1f3040c6_2010-05-20_2014-12-01", "USDJPY_f_0bb69b8f_2010-05-20_2014-12-01", "EURCAD_c_12345678_2010-05-20_2014-12-01",
                 "EURCAD_f_bbbbbbbb_2000-01-01_2001-01-01"]
        for nm in names:
            io.open(os.path.join(sd, nm + ".json.gz"), "wb").close()
        io.open(os.path.join(sd, "notes.txt"), "wb").close()
        io.open(os.path.join(rd, "EURCAD_static_2011-01-20_2015-02-25.json.gz"), "wb").close()
        kw = dict(static_dir=sd, roll_dir=rd)
        e, notes = list_docs(classes=("fresh",), **kw)
        check(sorted(x["key"] for x in e) == ["EURCAD_f_13b857df_2010-05-20_2014-12-01", "EURCAD_f_13b857df_2015-01-20_2022-05-01", "EURCAD_f_aaaaaaaa_2010-05-20_2014-12-01", "USDJPY_f_0bb69b8f_2010-05-20_2014-12-01"] and
              any("2000-01-01" in n for n in notes), "list_docs, fresh class: the f_<hex> documents of the two eras; a window that is no era is noted: %r %r" % ([x["key"] for x in e], notes))
        e, notes = list_docs(classes=("fresh", "ceiling"), **kw)
        keys = sorted(x["key"] for x in e)
        check("EURCAD_p15_13b857df_2010-05-20_2014-12-01" not in keys and "EURCAD_p06_13b857df_2010-05-20_2014-12-01" in keys and "GBPCHF_p15_1f3040c6_2010-05-20_2014-12-01" in keys and len(keys) == 6 and any("p15_13b857df" in n and "parent" in n for n in notes),
              "list_docs: a p15 re-run is skipped (and noted) when its f parent is there, kept when it is not: %r" % (keys,))
        e, _n = list_docs(classes=("fresh", "ceiling"), keep_dups=True, **kw)
        check(len(e) == 7, "list_docs: keep_dups keeps the p15 re-run")
        e, nts = list_docs(classes=("fresh",), syms=("EURCAD", "GBPCHF"), **kw)
        check(len(e) == 3 and any(n.startswith("GBPCHF: no document of the classes fresh") for n in nts) and not any(n.startswith("EURCAD: no document") for n in nts), "list_docs: a requested pair with no document of the classes is said: %r" % (nts,))
        e, _n = list_docs(classes=("fresh",), eras=("early",), syms=("EURCAD",), **kw)
        check(sorted(x["arm"] for x in e) == ["f_13b857df", "f_aaaaaaaa"] and all(x["era"] == "early" and x["cls"] == "fresh" for x in e), "list_docs: the era and pair filters")
        e, _n = list_docs(classes=("fresh",), n_per=1, fresh_order=lambda s: {"EURCAD": ["f_13b857df", "f_aaaaaaaa"], "USDJPY": ["f_0bb69b8f"]}[s], **kw)
        check(sorted(x["key"] for x in e) == ["EURCAD_f_13b857df_2010-05-20_2014-12-01", "EURCAD_f_13b857df_2015-01-20_2022-05-01", "USDJPY_f_0bb69b8f_2010-05-20_2014-12-01"], "list_docs: n_per keeps the first candidates of the saved order")
        e, _n = list_docs(classes=("roll",), **kw)
        check(len(e) == 1 and e[0]["era"] == "roll" and e[0]["key"] == "roll_EURCAD_static_2011-01-20_2015-02-25" and e[0]["cls"] == "roll", "list_docs: the champion's roll_static twin has era 'roll' (overlapping windows share one block key) and its own cache key")
        check(doc_class("f_0bb69b8f") == "fresh" and doc_class("p06_13b857df") == "ceiling" and doc_class("static") == "roll" and doc_class("c_12345678") == "other" and doc_class("f_xyz") == "other", "doc_class")
        # ---- the per-document cache
        gz = os.path.join(sd, "SYN.json.gz")
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            json.dump(_synth_doc(), f)
        entry = {"path": gz, "file": "SYN.json.gz", "sym": "SYN", "arm": "f_00000000", "cls": "fresh", "era": "early", "window": "2010-05-20_2014-12-01", "key": "SYN_f_00000000_2010-05-20_2014-12-01"}
        calls = []
        cfg = dict(_CFG)
        hooks = {"read_doc": lambda p: calls.append(p) or read_doc(p), "cfg": lambda sym: dict(cfg), "spec": lambda sym: {"swap_mode": 1, "point": 1e-05, "digits": 5, "swap_long": -6.2, "swap_short": -4.5}, "min_pv_n": 5}
        r1 = doc_result(entry, cd, True, True, hooks)
        check(len(calls) == 1 and r1["valid"]["ok"] and r1["sym"] == "SYN" and r1["cls"] == "fresh" and r1["name"] == entry["key"] and near(r1["rates"]["buy"], -0.62) and os.path.exists(os.path.join(cd, entry["key"] + ".json")),
              "doc_result computes and writes logs/t610/<key>.json: %d calls" % len(calls))
        r2 = doc_result(entry, cd, True, True, hooks)
        check(len(calls) == 1 and r2["samples"] == r1["samples"] and r2["hang"][0]["A"]["30"]["n"] == r1["hang"][0]["A"]["30"]["n"], "doc_result: a second call is served from the cache, the document is not read again")
        r3 = doc_result(entry, cd, False, False, hooks)
        check(len(calls) == 2 and r3["samples"] == r1["samples"], "doc_result: use_cache False recomputes")
        cfg["take_proffit_base_pips_sell"] = 24
        r4 = doc_result(entry, cd, True, True, hooks)
        check(len(calls) == 3 and r4["geom"]["sell"]["take"][0] == 24, "doc_result: a changed champion take is a changed geometry fingerprint: the cache is not used")
        cfg["take_proffit_base_pips_sell"] = 25
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            json.dump(dict(_synth_doc(), window=["x", "y"]), f)
        n_before = len(calls)
        doc_result(entry, cd, True, True, hooks)
        check(len(calls) == n_before + 1, "doc_result: a changed source file (size or mtime) is not served from the cache")
        bad_h = dict(hooks, cfg=lambda sym: (_ for _ in ()).throw(KeyError("no card")))
        rb = doc_result(entry, cd, False, False, bad_h)
        check(not rb["valid"]["ok"] and "champion config" in rb["valid"]["reasons"][0], "doc_result: a symbol with no champion card is refused with its reason, not a crash")
        # ---- run and status with an injected selection
        logs = []
        lister = lambda **kw: ([entry], ["a note"])             # noqa: E731
        ents, results, notes, h1 = run(("SYN",), ("early",), ("fresh",), cache_dir=cd, hooks=hooks, lister=lister, log=logs.append)
        check(len(ents) == 1 and len(results) == 1 and notes == ["a note"] and h1 is None and "accepted" in logs[0], "run: one document, accepted, no H1 pass unless asked: %r" % (logs,))
        boom = dict(hooks, read_doc=lambda p: (_ for _ in ()).throw(ValueError("boom")))
        _e, rb2, _n, _h = run(("SYN",), ("early",), ("fresh",), cache_dir=os.path.join(td, "c3"), use_cache=False, hooks=boom, lister=lister, log=logs.append)
        check(len(rb2) == 1 and not rb2[0]["valid"]["ok"] and rb2[0]["valid"]["reasons"][0].startswith("analysis failed: ValueError: boom") and "REFUSED" in logs[-1], "run: a document that cannot be analysed is REFUSED with its reason and the pass goes on: %r" % (logs[-1],))
        st = status(("SYN",), ("early",), ("fresh",), cache_dir=cd, log=logs.append, lister=lister)
        check(st[("SYN", "fresh", "early")] == {"docs": 1, "cached": 1, "refused": 0}, "status: one document, cached, not refused: %r" % (st,))
        st2 = status(("SYN",), ("early",), ("fresh",), cache_dir=os.path.join(td, "nowhere"), log=logs.append, lister=lister)
        check(st2[("SYN", "fresh", "early")]["cached"] == 0, "status: nothing cached in an empty directory")
        size0 = os.path.getsize(gz)
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            json.dump(dict(_synth_doc(), window=["x", "y"]), f)
        st3 = status(("SYN",), ("early",), ("fresh",), cache_dir=cd, log=logs.append, lister=lister)
        check(os.path.getsize(gz) == size0 and st3[("SYN", "fresh", "early")]["cached"] == 0, "status: the same document written again (same size, newer mtime) is not counted as cached: %d %d" % (size0, os.path.getsize(gz)))
        doc_result(entry, cd, True, True, hooks)
        m0 = os.stat(gz).st_mtime_ns
        with gzip.open(gz, "wt", encoding="utf-8") as f:
            json.dump(dict(_synth_doc(), window=[(i * 7919) % 10007 for i in range(400)]), f)
        os.utime(gz, ns=(m0, m0))
        st4 = status(("SYN",), ("early",), ("fresh",), cache_dir=cd, log=logs.append, lister=lister)
        check(os.stat(gz).st_mtime_ns == m0 and os.path.getsize(gz) != size0 and st4[("SYN", "fresh", "early")]["cached"] == 0, "status: a different size under the old mtime is not counted as cached")
        n_before = len(calls)
        doc_result(entry, cd, True, True, hooks)
        check(len(calls) == n_before + 1, "doc_result: a different size under the old mtime is recomputed")
        os.utime(gz, ns=(m0, m0))
        doc_result(entry, cd, True, True, hooks)
        check(len(calls) == n_before + 1, "doc_result: unchanged size and mtime are served from the cache")
        # ---- the H1 pass over a document, bars and spec injected
        hh = dict(hooks, find_bars=lambda sym, a, b: "BARFILE", spec=lambda sym: {"swap_mode": 1, "point": 1e-05, "digits": 5, "swap_long": -6.2, "swap_short": -4.5})
        with contextlib.redirect_stdout(io.StringIO()):
            import unittest.mock as mock
            with mock.patch(__name__ + ".bars_info", lambda p: {"path": p, "size": 1, "columns": ["time"], "rows": 1}), mock.patch(__name__ + ".load_bars", lambda p: _bars_for_synth()):
                _e, _r, _n, h1x = run(("SYN",), ("early",), ("fresh",), cache_dir=cd, hooks=hh, lister=lister, log=logs.append, do_h1=True)
        check(h1x is not None and h1x["verified"] == 1 and h1x["hour20"] == 4 and h1x["exact20"] == 6 and h1x["crosscheck_mismatch"] == 0 and os.path.exists(os.path.join(cd, "h1_" + entry["key"] + ".json")),
              "run(do_h1): the H1 pass verifies the alignment, counts 4 approaches at hour ends against 6 exact, agrees with the main result, and caches: %r" % ({k: v for k, v in (h1x or {}).items() if k in ('verified', 'hour20', 'exact20', 'crosscheck_mismatch', 'unverified')},))
        hb = dict(hh, find_bars=lambda sym, a, b: (_ for _ in ()).throw(RuntimeError("no disk")))
        with mock.patch(__name__ + ".bars_info", lambda p: {"path": p, "size": 1, "columns": ["time"], "rows": 1}):
            h1b = h1_run([entry], [r1], cache_dir=os.path.join(td, "c4"), use_cache=False, hooks=hb, log=logs.append)
        check(h1b["verified"] == 0 and h1b["unverified"][0][1].startswith("H1 pass failed: RuntimeError: no disk") and not os.path.exists(os.path.join(td, "c4", "h1_" + entry["key"] + ".json")), "h1_run: a failed H1 pass is UNVERIFIED with its reason and is not cached")
        hn = dict(hh, find_bars=lambda sym, a, b: None)
        with mock.patch(__name__ + ".bars_info", lambda p: {"path": p, "size": 1, "columns": ["time"], "rows": 1}):
            h1n = h1_run([entry], [r1], cache_dir=os.path.join(td, "c2"), use_cache=False, hooks=hn, log=logs.append)
        check(h1n["verified"] == 0 and h1n["unverified"][0][1] == "no H1 bar file covers the tape", "h1_run: no bar file is UNVERIFIED, said")
    # ---- the report on the synthetic result
    syn = dict(res, name="SYN_f_00000000_2010-05-20_2014-12-01", file="SYN.json.gz", sym="SYN", arm="f_00000000", cls="fresh", era="early", window="2010-05-20_2014-12-01", rates={"buy": -0.62, "sell": -0.45})
    text = render([syn], notes=["a note"], when="18.10.2026 17:30", argv_text="--run --syms SYN")
    check(text.splitlines()[1].startswith("ПРОИСХОЖДЕНИЕ: written 18.10.2026 17:30 (by date) by `python -X utf8 scripts/t610_near_miss.py --run --syms SYN`"), "the report starts with the ПРОИСХОЖДЕНИЕ line")
    for must in ("LOWER BOUND", "predict_1018nearmiss", "ГРАНИЦА КОРПУСА", "DEBT, owner T-610", "note: a note", "abs", "<= 20 pips", "<= 10% of D", "HIT ", "MISS", "NONE (7)", "(1) hang-phase hours"):
        check(must in text, "the report contains %r" % must)
    check(all(ord(ch) < 128 for ch in text.replace("ПРОИСХОЖДЕНИЕ", "").replace("ГРАНИЦА КОРПУСА", "")), "the report is ASCII apart from the two typed markers")
    check("доход" not in text, "the report prints no verdict-table phrase")
    text2 = render([syn], when="x", h1={"docs": 1, "verified": 1, "unverified": [], "align": {"0": {"n": 1, "pass": 1, "worst": 0.0}}, "bands": {"20": {"hour": 4, "exact": 6, "sens": 5, "hour_miss": 2, "exact_miss": 4, "sens_miss": 3, "hour_hrs": 12, "exact_hrs": 14, "sens_hrs": 13}}, "missing": 0, "samples": 100, "hour20": 4, "exact20": 6})
    check(score_predictions({"h1_hour": 0, "h1_exact": None, "h1_note": "UNVERIFIED: no document passed the alignment check of the bar labels"})[6].endswith("alignment check of the bar labels") and
          score_predictions({"h1_hour": 0})[6].endswith("(the H1 pass was not run)"), "score item 7 says whether the H1 pass was not run or could not be verified")
    h1u = {"docs": 1, "verified": 0, "unverified": [("b", "no H1 bar file covers the tape")], "align": {}, "bands": {}, "missing": 0, "samples": 0}
    note_ok = frame_summary([syn], h1u)["h1_note"]
    check(note_ok.startswith("UNVERIFIED") and frame_summary([syn], {"verified": 1})["h1_note"] == "" and frame_summary([syn])["h1_note"] is None, "frame_summary: the H1 note is None (not run), empty (verified) or UNVERIFIED: %r" % (note_ok,))
    text3 = render([syn], when="x", h1=h1u)
    check("  NONE (7)" in text3 and "alignment check of the bar labels" in text3 and "  UNVERIFIED: no document passed the alignment check" in text3, "the report says UNVERIFIED for item 7 when no document passed the alignment check")
    check("bounds the hour-end bias to the resolution of ONE HOUR on 1 accepted documents" in text2 and "until the H1-bar pass (`--h1`) has been run" in text and "until the H1-bar pass (`--h1`) has been run" in text3,
          "the H1 debt line follows what was run")
    check("5. THE H1-BAR PASS" in text2 and "x1.50" in text2 and any(x.startswith("  HIT  (7)") or x.startswith("  MISS (7)") for x in text2.splitlines()), "the report carries the H1 section and scores item 7 from it")
    fr = frame_summary([syn])
    ns = sorted(e["led"]["N"] for _r, _w, e in iter_events([syn], 30, ekey("rel", 0.1, 2)))
    check(fr["hang_hours"] == 668 and fr["h100"] == 31 and fr["f20_fail"] == 2 and fr["f20_dec"] == 3 and fr["rel_n"] == 7 and fr["rel_pos"] == 0 and fr["pos_n"] == 0 and len(ns) == 7 and near(fr["sum_all"], sum(ns)) and
          near(fr["sum_trim"], sum(ns[:-3])) and ns[-1] == 0.0 and ns[0] < -150.0, "frame_summary: the numbers of the predictions on the synthetic document: %r" % ({k: v for k, v in fr.items()},))
    check(frame_summary([dict(syn, name="zero", rates={"buy": 0.0, "sell": 0.0})])["pos_n"] == 0, "frame_summary: a side with no swap is not a positive-carry side")
    syn2 = dict(syn, name="other", rates={"buy": 0.5, "sell": 0.1})
    fr2 = frame_summary([syn2])
    check(fr2["pos_n"] == 7, "frame_summary: events on a positive-carry side are those of rates > 0 (both sides here): %r" % (fr2["pos_n"],))
    check(check_prototype(os.path.join("no_such_dir", "x.json.gz"), log=lambda *_: None) == 2, "check_prototype is skipped (2) when the document is absent")
    a = build_parser().parse_args(["--run", "--syms", "A,B", "--classes", "fresh,ceiling", "--h1", "--n-per", "8", "--write", "x.txt", "--keep-p15-dups", "--no-cache"])
    check(a.run and a.h1 and a.n_per == 8 and a.syms == "A,B" and a.classes == "fresh,ceiling" and a.write == "x.txt" and a.keep_p15_dups and a.no_cache and a.eras == "early,mid", "the command line")
    try:
        main(["--classes", "bogus"])
        check(False, "main refuses an unknown class")
    except SystemExit:
        pass


def self_test() -> int:
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def near(a, b, tol=1e-6):
        return a is not None and abs(a - b) <= tol
    t0 = time.time()
    _t_pure(check, near)
    _t_blocks(check, near)
    _t_edges(check, near)
    res = _t_synth(check, near)
    _t_h1(check, near, res)
    _t_files(check, near, res)
    if bad:
        for m in bad:
            print("  - " + m)
        print("t610_near_miss self-test FAILED: %d checks" % len(bad))
        return 1
    print("self-test t610_near_miss: OK (%.1f s: ladders and carry from a config, snap and FAILED(7 d) boundaries, approach hysteresis, ledger by hand on k = 5 and the censored sell basket, pip value and side choice, "
          "no-tick and placeholder hours, the hour of the close, hang-phase boundary at exactly 30 days, 8 event lists of the synthetic document by hand, positive carry, episode blocks, the scorer at its limits, "
          "the H1 alignment and exact counts, the cache and its invalidation, the report)" % (time.time() - t0))
    return 0


# ----------------------------------------------------------------------------------------------------------------
# command line
# ----------------------------------------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--check-prototype", action="store_true", help="the identity on EURCAD f_13b857df early (skipped with a note when the document is absent)")
    ap.add_argument("--run", action="store_true", help="analyse the selected documents (per-document results cached in logs/t610) and write the report")
    ap.add_argument("--status", action="store_true", help="how many of the selected documents are cached / refused")
    ap.add_argument("--h1", action="store_true", help="add the H1-bar pass (alignment check and exact intrahour approach counts) to the run (implies --run)")
    ap.add_argument("--syms", default="EURCAD,USDJPY,GBPCHF")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--classes", default="fresh", help="fresh (unselected f_<hex> candidates), ceiling (p06..p15 arms), roll (the champions' static twins)")
    ap.add_argument("--n-per", type=int, default=0, help="keep only the first N fresh candidates of a pair in the order of logs/t509/fresh_<SYM>.json (0 = every f_ document found)")
    ap.add_argument("--keep-p15-dups", action="store_true", help="keep the p15_<hex> re-runs whose f_<hex> parent is in the corpus (default: skipped, they are the same candidate again)")
    ap.add_argument("--no-cache", action="store_true", help="ignore logs/t610 and recompute")
    ap.add_argument("--write", default=None, help="write the report to this path")
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    syms = tuple(x for x in a.syms.split(",") if x)
    eras = tuple(x for x in a.eras.split(",") if x)
    classes = tuple(x for x in a.classes.split(",") if x)
    for c in classes:
        if c not in CLASSES:
            raise SystemExit("[T-610] class %r not known (%s)" % (c, ",".join(CLASSES)))
    if a.self_test:
        return self_test()
    if a.check_prototype:
        return check_prototype()
    if a.status:
        status(syms, eras, classes, a.n_per, a.keep_p15_dups)
        return 0
    if a.run or a.h1:
        _ents, results, notes, h1 = run(syms, eras, classes, a.n_per, a.keep_p15_dups, use_cache=not a.no_cache, do_h1=a.h1)
        text = render(results, notes, argv_text=" ".join(["--run", "--syms", a.syms, "--eras", a.eras, "--classes", a.classes] + (["--h1"] if a.h1 else []) + (["--n-per", str(a.n_per)] if a.n_per else [])), h1=h1)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
            print("[T-610] report written: %s" % a.write)
        else:
            print(text)
        return 0
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
